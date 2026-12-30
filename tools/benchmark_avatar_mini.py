"""Explicit live acceptance client for an isolated SGLang Avatar-Mini server.

Run on the GPU host so Internet transport does not distort model throughput.
Requires msgspec, websockets, Pillow and ffmpeg only during explicit live runs.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
from pathlib import Path
import subprocess
import time


def colabone_percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lo = math.floor(position)
    hi = math.ceil(position)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (position - lo)


def colabone_benchmark_summary(chunks: list[dict], *, requested_chunks: int,
                              warmup_chunks: int, paced: bool, error: str = "") -> dict:
    steady = [c for c in chunks if c["index"] >= warmup_chunks]
    elapsed = steady[-1]["received_s"] - steady[0]["received_s"] if len(steady) > 1 else 0
    fps = 12 * (len(steady) - 1) / elapsed if elapsed > 0 else None
    delays = [c["received_s"] - c["sent_s"] for c in steady]
    gaps = [b["received_s"] - a["received_s"] for a, b in zip(steady, steady[1:])]
    stats = [c["stats"].get("scheduler_forward_ms", 0) / 1000 for c in steady if c.get("stats")]
    drift = delays[-1] - delays[0] if len(delays) > 1 else None
    complete = (requested_chunks > 0 and len(chunks) == requested_chunks and not error
                and [c["index"] for c in chunks] == list(range(requested_chunks)))
    return {"requested_chunks": requested_chunks, "received_chunks": len(chunks),
            "video_seconds": sum(c["frames"] for c in chunks) / 24,
            "steady_fps": fps, "steady_rtf": 24 / fps if fps else None,
            "first_chunk_s": chunks[0]["received_s"] if chunks else None,
            "chunk_latency_p50_s": colabone_percentile(delays, .5),
            "chunk_latency_p95_s": colabone_percentile(delays, .95),
            "chunk_gap_p95_s": colabone_percentile(gaps, .95),
            "chunk_gap_max_s": max(gaps, default=None),
            "compute_p50_s": colabone_percentile(stats, .5),
            "compute_p95_s": colabone_percentile(stats, .95),
            "latency_growth_s": drift, "error": error,
            "completed": complete,
            "paced": paced,
            # Delivery timing alone cannot establish identity/scene stability.
            "visual_stability": "not_assessed",
            "stable_delivery": (paced and complete
                                and len(steady) >= 100 and drift is not None and drift < .5
                                and fps is not None and fps >= 23.5
                                and bool(gaps) and max(gaps) <= 1.0
                                and colabone_percentile(gaps, .95) <= .55)}


async def colabone_run_benchmark(args) -> dict:
    import msgspec
    import websockets
    from PIL import Image
    for key in ("seconds", "timeout", "frame_interval", "max_lag_growth"):
        value = getattr(args, key, 60 if key == "frame_interval" else None)
        if value is None or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key} must be finite and positive")
    if args.warmup_chunks < 0 or args.sample_seconds <= 0:
        raise ValueError("warmup_chunks must be nonnegative and sample_seconds positive")
    width, height = map(int, args.resolution.split("x"))
    conditions = json.loads(args.conditions_file.read_text(encoding="utf-8")) if getattr(args, "conditions_file", None) else {}
    if not isinstance(conditions, dict):
        raise ValueError("conditions file must contain a JSON object")
    conditions["size"] = args.resolution
    prompt = args.prompt_file.read_text(encoding="utf-8") if getattr(args, "prompt_file", None) else args.prompt
    if not prompt.strip():
        raise ValueError("prompt must not be empty")
    seed = getattr(args, "seed", 42)
    frame_interval = max(1, round(getattr(args, "frame_interval", 60) * 2))
    chunks_count = math.ceil(args.seconds * 2)
    if width % 32 or height % 32 or chunks_count <= 0:
        raise ValueError("positive duration and dimensions divisible by 32 are required")
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(args.audio),
                                   "-f", "s16le", "-ac", "1", "-ar", "24000", "pipe:1"], timeout=args.timeout)
    if not pcm:
        raise ValueError("audio is empty")
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        raise ValueError("output directory must be empty to preserve previous measurements")
    events_file = (args.output / "events.jsonl").open("w", encoding="utf-8")
    chunks: dict[int, dict] = {}
    sent: dict[int, float] = {}
    stats: dict[int, dict] = {}
    start = time.monotonic()
    error = ""
    video = None
    encoder_log = (args.output / "encoder.log").open("wb")
    video_command = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                              "-s", args.resolution, "-r", "24", "-i", "pipe:0", "-an",
                              "-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ull",
                     "-pix_fmt", "yuv420p", str(args.output / "sample.mp4")]
    saved_frames = 0
    sender = None
    gpu_samples = []
    async def sample_gpu():
        import pynvml
        pynvml.nvmlInit()
        try:
            handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            while True:
                memory = pynvml.nvmlDeviceGetMemoryInfo(handle)
                gpu_samples.append({"time_s": time.monotonic() - start,
                                    "used_mib": memory.used / 1024**2,
                                    "utilization_pct": pynvml.nvmlDeviceGetUtilizationRates(handle).gpu})
                await asyncio.sleep(1)
        finally:
            pynvml.nvmlShutdown()
    monitor = asyncio.create_task(sample_gpu())
    try:
        video = await asyncio.create_subprocess_exec(*video_command, stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.DEVNULL, stderr=encoder_log)
        async with websockets.connect(args.url, proxy=None, max_size=256 * 1024**2,
                                       compression=None, open_timeout=30, ping_timeout=180) as ws:
            await ws.send(msgspec.msgpack.encode({"type": "init", "prompt": prompt,
                "first_frame": args.portrait.read_bytes(), "seed": seed, "quality": args.quality,
                "condition_inputs": conditions, "max_chunks": chunks_count,
                "realtime_output_format": "raw"}))

            async def send_audio():
                for index in range(chunks_count):
                    if not args.unpaced:
                        await asyncio.sleep(max(0, start + index * .5 - time.monotonic()))
                    begin = (index * 24000) % len(pcm)
                    audio = pcm[begin:begin + 24000]
                    if len(audio) < 24000:
                        missing = 24000 - len(audio)
                        audio += (pcm * ((missing + len(pcm) - 1) // len(pcm)))[:missing]
                    sent[index] = time.monotonic() - start
                    await ws.send(msgspec.msgpack.encode({"type": "event", "kind": "audio",
                                                          "event_id": index, "payload": {"pcm": audio}}))
                await ws.send(msgspec.msgpack.encode({"type": "event", "kind": "end"}))

            sender = asyncio.create_task(send_audio())
            while len(chunks) < chunks_count:
                if monitor.done():
                    monitor.result()
                if sender.done():
                    sender.result()
                wire = await asyncio.wait_for(ws.recv(), timeout=args.timeout)
                message = msgspec.msgpack.decode(wire)
                kind = message.get("type")
                if kind == "error":
                    raise RuntimeError(str(message.get("content", message)))
                if kind == "chunk_stats":
                    stats[int(message["chunk_index"])] = message
                    continue
                if kind not in ("frame_batch_header", "frame_batch"):
                    events_file.write(json.dumps({"time_s": time.monotonic() - start,
                                                  "event": message}, default=str) + "\n")
                    continue
                payload = (await asyncio.wait_for(ws.recv(), timeout=args.timeout)
                           if kind == "frame_batch_header" else message["payload"])
                if message.get("encoding") != "raw" or message.get("format") != "rgb24":
                    raise ValueError("expected lossless raw RGB transport")
                frames = int(message["num_frames"])
                frame_size = width * height * 3
                if len(payload) != frames * frame_size:
                    raise ValueError("server output resolution or frame count differs from request")
                index = int(message["chunk_index"])
                if index != len(chunks) or index not in sent or index >= chunks_count:
                    raise ValueError("missing, duplicate, unsent or out-of-order Avatar chunk")
                if frames != (13 if index == 0 else 12):
                    raise ValueError("unexpected frames per Avatar chunk")
                entry = {"index": index, "frames": frames, "sent_s": sent[index]}
                entry["received_s"] = time.monotonic() - start
                entry["sha256"] = hashlib.sha256(payload).hexdigest()
                # Keep NVENC active for the entire run, including sustained tests.
                video.stdin.write(payload)
                await asyncio.wait_for(video.stdin.drain(), timeout=args.timeout)
                chunks[index] = entry
                saved_frames += frames
                if index in (0, 10, 30) or index % frame_interval == 0 or index == chunks_count - 1:
                    Image.frombytes("RGB", (width, height), payload[:frame_size]).save(args.output / f"frame-{index}.jpg")
                events_file.write(json.dumps(entry) + "\n")
                events_file.flush()
                if index % 20 == 0:
                    print(json.dumps({"resolution": args.resolution, "quality": args.quality,
                                      "chunk": index, "lag_s": entry["received_s"] - entry["sent_s"]}), flush=True)
                if not args.unpaced and index > args.warmup_chunks:
                    baseline = chunks.get(args.warmup_chunks)
                    if baseline and (entry["received_s"] - entry["sent_s"]
                                     - baseline["received_s"] + baseline["sent_s"]) > args.max_lag_growth:
                        raise RuntimeError("playback latency keeps growing beyond the configured limit")
            await sender
    except (Exception, asyncio.CancelledError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        if sender is not None:
            if not sender.done():
                sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
        if video is not None:
            # Kill first on a failed write; closing a full pipe before terminating
            # a stuck encoder can itself block forever.
            if error and video.returncode is None:
                video.kill()
            video.stdin.close()
            try:
                await asyncio.wait_for(video.wait(), timeout=30)
            except asyncio.TimeoutError:
                video.kill()
                await video.wait()
                error = error or "NVENC sample encoding timed out"
            if video.returncode and not error:
                error = f"NVENC sample encoding failed: {video.returncode}"
        encoder_log.close()
        events_file.close()
        if not monitor.done():
            monitor.cancel()
        monitor_result = (await asyncio.gather(monitor, return_exceptions=True))[0]
        if isinstance(monitor_result, Exception) and not error:
            error = f"GPU monitoring failed: {type(monitor_result).__name__}: {monitor_result}"
    ordered = [dict(chunks[index], stats=stats.get(index, {})) for index in sorted(chunks)]
    result = colabone_benchmark_summary(ordered, requested_chunks=chunks_count,
                warmup_chunks=args.warmup_chunks, paced=not args.unpaced, error=error)
    result.update(resolution=args.resolution, quality=args.quality, fps_target=24,
                  seed=seed, prompt=prompt, condition_inputs=conditions,
                  encoded_frames=saved_frames,
                  portrait_sha256=hashlib.sha256(args.portrait.read_bytes()).hexdigest(),
                  audio_sha256=hashlib.sha256(pcm).hexdigest(), chunks=ordered,
                  sampled_peak_vram_mib=max((s["used_mib"] for s in gpu_samples), default=None),
                  gpu_samples=gpu_samples)
    # Persist the measurement before optional preview rendering.
    (args.output / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if saved_frames and video is not None and video.returncode == 0:
        try:
            await asyncio.to_thread(subprocess.run, ["ffmpeg", "-y", "-v", "error", "-i", str(args.output / "sample.mp4"),
                        "-stream_loop", "-1", "-i", str(args.audio), "-map", "0:v:0", "-map", "1:a:0",
                        "-c:v", "copy", "-c:a", "aac", "-af", "aresample=24000,adelay=1000S:all=1",
                        "-ar", "24000", "-t", str(min(args.sample_seconds, saved_frames / 24)),
                        str(args.output / "preview.mp4")], check=True, timeout=args.timeout)
        except (subprocess.SubprocessError, OSError) as exc:
            result["preview_error"] = f"{type(exc).__name__}: {exc}"
    (args.output / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("chunks", "gpu_samples")}), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="ws://127.0.0.1:30009/v1/realtime_video/generate")
    parser.add_argument("--portrait", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--resolution", choices=("512x896", "480x864"), required=True)
    parser.add_argument("--quality", choices=("lossless", "high", "exact"), default="high")
    parser.add_argument("--seconds", type=float, default=600)
    parser.add_argument("--sample-seconds", type=int, default=20)
    parser.add_argument("--warmup-chunks", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--max-lag-growth", type=float, default=10)
    parser.add_argument("--unpaced", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prompt", default="A person speaks naturally to the camera, with subtle head movements and expressive facial gestures.")
    parser.add_argument("--prompt-file", type=Path)
    parser.add_argument("--conditions-file", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--frame-interval", type=float, default=60, help="Seconds between diagnostic stills")
    args = parser.parse_args()
    result = asyncio.run(colabone_run_benchmark(args))
    raise SystemExit(0 if result["completed"] else 1)


if __name__ == "__main__":
    main()
