"""Explicit, remote-only full-chain acceptance with a private RTMP receiver.

Requires already provisioned Avatar-Mini/Qwen3-TTS runtimes and a local GGUF
model plus llama-server binary. Uses real production engines, director, TTS,
audio pipe and NVENC. Only the RTMP destination is replaced in this test harness
with an owned loopback receiver; production destination validation is unchanged.
Never allocates or releases a GPU. Never run from unit tests or CI.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def colabone_private_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def colabone_stop_owned_process(proc):
    if proc is None:
        return
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=5)


async def colabone_drive_session(port, token, seconds, events, report):
    import websockets
    from common.live_studio import unpack_colabone_live_frame
    questions = ["请用三句话介绍今天的直播安排。/no_think",
                 "观众问如何选择适合自己的产品，请简短回答。/no_think",
                 "请感谢观众并介绍一个日常生活小技巧。/no_think"]
    started = time.monotonic()
    sent = 0
    turn_active = False
    next_question = 1.0
    report.update(turns_completed=0, pcm_bytes=0, received_video_packets=0, errors=[])
    async with websockets.connect(f"ws://127.0.0.1:{port}/_colabone_live/ws", proxy=None,
                                  compression=None, max_size=32*1024**2) as ws:
        await ws.send(json.dumps({"type": "auth", "token": token, "supports_fmp4": False}))
        auth = json.loads(await ws.recv())
        if auth.get("type") != "auth_ok":
            raise RuntimeError("Private live authentication failed")
        while time.monotonic() - started < seconds:
            elapsed = time.monotonic() - started
            if not turn_active and elapsed >= next_question:
                await ws.send(json.dumps({"type": "text_input", "text": questions[sent % len(questions)]}))
                sent += 1
                turn_active = True
                next_question = elapsed + 10
            try:
                payload = await asyncio.wait_for(ws.recv(), timeout=1)
            except asyncio.TimeoutError:
                continue
            if isinstance(payload, bytes):
                kind, epoch, pts, raw = unpack_colabone_live_frame(payload)
                if kind == 3:
                    report["pcm_bytes"] += len(raw)
                elif kind in (2, 4):
                    report["received_video_packets"] += 1
                continue
            event = json.loads(payload)
            # Do not persist authentication tokens or generated transcripts.
            if event.get("type") in ("telemetry", "state", "turn_end", "error"):
                events.write(json.dumps({"wall_s": elapsed, "event": event}, ensure_ascii=False) + "\n")
                events.flush()
            if event.get("type") == "turn_end":
                report["turns_completed"] += 1
                turn_active = False
                next_question = elapsed + 1
            elif event.get("type") == "error":
                report["errors"].append(event)
                raise RuntimeError("Live chain reported an error; see events.jsonl")
        report["wall_seconds"] = time.monotonic() - started


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Provisioned Live Studio runtime root")
    parser.add_argument("--portrait", type=Path, required=True)
    parser.add_argument("--description-file", type=Path, required=True)
    parser.add_argument("--llama-server", type=Path, required=True)
    parser.add_argument("--llm-model", type=Path, required=True)
    parser.add_argument("--resolution", choices=("480x864", "512x896"), default="480x864")
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "linux" or not 30 <= args.seconds <= 3600:
        parser.error("Run explicitly on remote Linux for 30 to 3600 seconds per resolution")
    for path in (args.portrait, args.description_file, args.llama_server, args.llm_model):
        if not path.is_file():
            parser.error(f"Required file does not exist: {path}")
    # Never replace an existing production interaction server.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 8081))
    args.output.mkdir(parents=True, exist_ok=False)
    from common.live_studio import ColabOneLiveSessionConfig
    from server.live_studio import ColabOneLiveStudioManager
    from server.live_server import ColabOneLiveVideoEncoder, ColabOneLiveServerRunner, create_colabone_live_app, constant_time_token_verifier
    from server.live_worker_tts import ColabOneMockStreamingTtsEngine
    width, height = map(int, args.resolution.split("x"))
    gpu = subprocess.check_output(["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"], text=True).strip().splitlines()
    if len(gpu) != 1 or "RTX PRO 6000" not in gpu[0] or int(gpu[0].split(",")[1]) < 90000:
        raise RuntimeError("Acceptance requires exactly one 96 GB G4 GPU")
    if int(gpu[0].split(",")[2]) < 60000:
        raise RuntimeError("Not enough free VRAM; existing services were left untouched")
    if ColabOneLiveVideoEncoder.probe_encoder() != "h264_nvenc":
        raise RuntimeError("G4 NVENC acceptance requires a working h264_nvenc encoder")
    rtmp_port, live_port = colabone_private_port(), colabone_private_port()
    while live_port == rtmp_port:
        live_port = colabone_private_port()
    private_url = f"rtmp://127.0.0.1:{rtmp_port}/live/colabone"
    sentinel = "rtmp://benchmark.invalid/live/colabone"
    frame_times, frame_pts = [], []
    class ColabOnePrivateAcceptanceEncoder(ColabOneLiveVideoEncoder):
        def start_ffmpeg(self, **_kwargs):
            return super().start_ffmpeg(validate_dns=False)
        @staticmethod
        def build_ffmpeg_command(*values, **kwargs):
            command = ColabOneLiveVideoEncoder.build_ffmpeg_command(*values, **kwargs)
            if command[-1] != sentinel:
                raise RuntimeError("Unexpected acceptance output destination")
            command[-1] = private_url
            return command
        def encode_frame(self, frame):
            result = super().encode_frame(frame)
            frame_times.append(time.monotonic())
            frame_pts.append(frame.pts_ms)
            return result
    manager = ColabOneLiveStudioManager(args.root, Path(__file__).resolve().parents[1] / "catalog")
    report = {"resolution": args.resolution, "fps_target": 24, "gpu": gpu,
              "llm_model": args.llm_model.name, "llm_bytes": args.llm_model.stat().st_size,
              "tts": "qwen3_tts", "visual": "avatar_mini", "encoder": "h264_nvenc",
              "destination": "private loopback RTMP receiver", "gpu_release_called": False,
              "seconds_requested": args.seconds, "ok": False}
    runner = visual = tts = encoder = llm = receiver = None
    logs = []
    monitor_stop = threading.Event()
    gpu_samples = []
    def monitor_gpu():
        while not monitor_stop.is_set():
            try:
                raw = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used,utilization.gpu,power.draw",
                    "--format=csv,noheader,nounits"], text=True, timeout=5).strip()
                memory, utilization, power = map(float, raw.split(","))
                gpu_samples.append({"time": time.monotonic(), "memory_mib": memory,
                                    "utilization": utilization, "power_w": power})
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                report["gpu_monitor_error"] = type(exc).__name__
                return
            monitor_stop.wait(2)
    monitor = threading.Thread(target=monitor_gpu, daemon=True)
    def spawn(command, name):
        log = (args.output / name).open("wb")
        logs.append(log)
        return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log,
                                stderr=subprocess.STDOUT, start_new_session=True)
    try:
        monitor.start()
        llm = spawn([str(args.llama_server.resolve()), "-m", str(args.llm_model.resolve()),
                     "-ngl", "999", "-c", "4096", "-np", "1", "-t", "4",
                     "--host", "127.0.0.1", "--port", "8081"], "llm.log")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + 300
        while True:
            if llm.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError("Real GGUF interaction model failed to start")
            try:
                with opener.open("http://127.0.0.1:8081/health", timeout=2) as response:
                    if response.status == 200: break
            except OSError:
                pass
            time.sleep(.5)
        tts = manager._build_tts_engine("qwen3_tts", synthetic=False, hf_token="")
        if isinstance(tts, ColabOneMockStreamingTtsEngine):
            raise RuntimeError("Mock TTS is forbidden in live acceptance")
        tts.load()
        description = args.description_file.read_text(encoding="utf-8").strip()
        visual = manager._build_visual_engine("avatar_mini", synthetic=False,
            resolution=args.resolution, fps=24, portrait_path=args.portrait.resolve(),
            avatar_dir=None, avatar_mini_description=description)
        visual.load()
        receiver = spawn(["ffmpeg", "-hide_banner", "-loglevel", "warning", "-listen", "1",
                          "-i", private_url, "-c", "copy", "-f", "matroska",
                          str((args.output / "received.mkv").resolve())], "receiver.log")
        # Receiver readiness cannot be TCP-probed: it consumes one RTMP session.
        time.sleep(.5)
        if receiver.poll() is not None:
            raise RuntimeError("Private receiver failed to bind")
        encoder = ColabOnePrivateAcceptanceEncoder(width=width, height=height, fps=24,
            mode="h264_nvenc", enable_ffmpeg=True, rtmp_url=sentinel)
        token = secrets.token_urlsafe(32)
        cfg = ColabOneLiveSessionConfig(visual_engine="avatar_mini", target_fps=24,
            resolution=args.resolution, avatar_mini_description=description)
        app = create_colabone_live_app(verify_token=constant_time_token_verifier(token),
            session_config=cfg, tts_engine=tts, visual_engine=visual, encoder=encoder,
            avatar={"persona_prompt": "你是直播主持人，用简短自然的中文回答，不要输出思考过程。/no_think"},
            frame_pump_enabled=True)
        runner = ColabOneLiveServerRunner(app, port=live_port)
        runner.start()
        with (args.output / "events.jsonl").open("w", encoding="utf-8") as events:
            asyncio.run(colabone_drive_session(live_port, token, args.seconds, events, report))
        report["ok"] = report["turns_completed"] >= 3 and report["pcm_bytes"] > 0
    finally:
        cleanup_errors = []
        for obj, method in ((runner, "stop"), (encoder, "close"), (visual, "unload"), (tts, "unload")):
            if obj is not None:
                try: getattr(obj, method)()
                except Exception as exc: cleanup_errors.append(type(exc).__name__)
        for proc in (llm, receiver):
            try: colabone_stop_owned_process(proc)
            except Exception as exc: cleanup_errors.append(type(exc).__name__)
        monitor_stop.set()
        monitor.join(timeout=6)
        for log in logs: log.close()
        if cleanup_errors:
            report.update(cleanup_errors=cleanup_errors, ok=False)
        if gpu_samples:
            report["peak_gpu_memory_mib"] = max(s["memory_mib"] for s in gpu_samples)
            (args.output / "gpu.json").write_text(json.dumps(gpu_samples), encoding="utf-8")
        if "gpu_monitor_error" in report:
            report["ok"] = False
        recording = args.output / "received.mkv"
        try:
            probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                "-show_format", "-of", "json", str(recording)], text=True, timeout=30))
            streams = probe["streams"]
            report["recording"] = {"bytes": recording.stat().st_size,
                "seconds": float(probe["format"]["duration"]),
                "streams": [{key: stream.get(key) for key in ("codec_name", "codec_type", "width", "height", "avg_frame_rate", "sample_rate")}
                            for stream in streams]}
            if not (any(s.get("codec_name") == "h264" and s.get("width") == width and s.get("height") == height for s in streams)
                    and any(s.get("codec_name") == "aac" for s in streams)):
                report["ok"] = False
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            report.update(recording_error=type(exc).__name__, ok=False)
        if len(frame_times) > 1:
            gaps = [b-a for a, b in zip(frame_times, frame_times[1:])]
            report.update(encoded_frames=len(frame_times),
                delivered_fps=(len(frame_times)-1)/(frame_times[-1]-frame_times[0]),
                max_delivery_gap_s=max(gaps),
                backwards_pts=sum(b < a for a, b in zip(frame_pts, frame_pts[1:])))
            report["realtime_candidate"] = (report["ok"] and report["delivered_fps"] >= 23.8
                and report["max_delivery_gap_s"] <= 1 and report["backwards_pts"] == 0)
        (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
