"""Colab-only, tiled 2x super-resolution of an approved H3 take at its original cadence."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any

from server.digital_human import DEFAULT_AI_UPSCALE_MODEL, _run_ffmpeg_command

# Reuse the verified digital-human model in the shared ComfyUI models directory.
# The catalog parity test prevents the two pipelines from requesting different bytes.
_MODEL = {
    "repo": "Phips/2xNomosUni_span_multijpg",
    "revision": "ed6111c4cabdaf42b75e6535600d5370cce9e4e2",
    "path": DEFAULT_AI_UPSCALE_MODEL,
    "target_dir": "upscale_models",
    "size": 4461056,
    "sha256": "bee2a9c082f2b8f6e7f5db504b36593c24a1a959511f587114c399ca58b9c92c",
}
COLABONE_DRAMA_SR_REVISION = "span2x-lanczos-24p-v1-" + _MODEL["sha256"]
_FPS = 24
_BATCH = 24


def _graph(source: str, prefix: str, start: int, count: int, width: int, height: int) -> dict:
    graph = {}

    def node(key, kind, title, **inputs):
        graph[key] = {"class_type": kind, "_meta": {"title": title}, "inputs": inputs}
        return [key, 0]

    # Stable loader identity lets ComfyUI reuse its managed model across batches
    # and shots. ImageUpscaleWithModel uses overlapping tiles and retries smaller
    # tiles on GPU memory pressure. Slice the lazy video BEFORE decoding pixels.
    model = node("1", "UpscaleModelLoader", "加载超分模型", model_name=_MODEL["path"])
    video = node("2", "LoadVideo", "读取原片", file=source)
    segment = node("3", "Video Slice", "提取画面", video=video, start_time=start / _FPS,
                   duration=count / _FPS, strict_duration=True)
    frames = node("4", "GetVideoComponents", "解码画面", video=segment)
    enlarged = node("5", "ImageUpscaleWithModel", "逐帧智能超分", image=frames, upscale_model=model)
    # 1344x768 is 7:4. Crop the small excess at both edges of the 2x image
    # before downsampling, so faces and circles retain their proportions.
    pixels = node("6", "ImageScale", "居中裁切至 1080P", image=enlarged, width=width,
                  height=height, upscale_method="lanczos", crop="center")
    movie = node("7", "CreateVideo", "按原帧率合成", images=pixels, fps=float(_FPS),
                 bit_depth=8, chroma_subsampling="420")
    node("8", "SaveVideo", "编码 1080P 画面", video=movie, filename_prefix=prefix,
         format="mp4", **{"format.codec": "h264", "format.codec.encoding": "re-encode",
                         "format.codec.encoding.crf": 16.0})
    return graph


def _check_video(task: Any, ffmpeg: str, path: Path, frames: int, width: int, height: int) -> None:
    # Use the installed FFmpeg alone. framecrc with wrapped AVFrames reports
    # decoded presentation times without writing/copying gigabytes of raw video.
    # Passthrough and strict pixel format forbid repair by duplication/conversion.
    log = path.with_suffix(".frames")
    decode = [
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
        "-c:v", "h264", "-i", str(path), "-map", "0:v:0", "-an",
    ]
    report = ["-c:v", "wrapped_avframe", "-pix_fmt", "+yuv420p", "-f", "framecrc", "-"]
    try:
        _run_ffmpeg_command([*decode, "-fps_mode", "passthrough", *report], task, log)
    except RuntimeError as exc:
        # Older Colab images predate fps_mode. Only retry an option error,
        # never a decode error or cancellation.
        if "Unrecognized option 'fps_mode'" not in str(exc):
            raise
        task.check()
        _run_ffmpeg_command([*decode, "-vsync", "0", *report], task, log)
    lines = log.read_text(encoding="utf-8").splitlines()
    if f"#dimensions 0: {width}x{height}" not in lines or f"#tb 0: 1/{_FPS}" not in lines:
        raise RuntimeError(f"超分输出规格异常，应为 {width}×{height}，每秒 {_FPS} 帧")
    timestamps = [int(row.split(",")[2]) for row in lines if row.startswith("0,")]
    if timestamps != list(range(frames)):
        raise RuntimeError(f"超分视频缺帧或时间戳不连续，预期 {frames} 帧，收到 {len(timestamps)} 帧")


def colabone_drama_super_resolve(
    task: Any, comfy: Any, ffmpeg: str, src: Path, dst: Path, *,
    frames: int, width: int, height: int, hf_token: str = "",
) -> None:
    """Produce silent H.264 for remux with the take's untouched audio by the caller."""
    task.check()
    if (width, height) not in ((1920, 1080), (1080, 1920)) or frames <= 0:
        raise ValueError("1080P 超分需要有效的横屏或竖屏画面及正数帧数")
    if src.resolve() == dst.resolve():
        raise ValueError("超分输出不能覆盖原片")

    pack = {
        "id": "short-drama-sr1080", "name": "短剧片场 · 1080P 超分",
        "models": [dict(_MODEL)], "custom_nodes": [], "node_patches": [], "pip_packages": [],
        "min_vram_mib": 4096, "min_disk_mib": 512,
    }
    progress = float(task.progress)
    if not comfy.is_running() or not comfy.packs.is_model_verified(_MODEL):
        comfy.ensure_template_ready(task, pack, hf_token=hf_token, progress_range=(progress, progress))
    task.check()

    # Both directories belong to the same remote runtime. Isolate native
    # SaveVideo outputs as well as downloaded previews, even on cancellation.
    with (
        tempfile.TemporaryDirectory(dir=dst.parent, prefix="drama-sr-") as tmp,
        tempfile.TemporaryDirectory(dir=comfy.io_out_dir, prefix="drama-sr-") as out,
        tempfile.NamedTemporaryFile(dir=comfy.io_in_dir, prefix="drama-sr-", suffix=".mp4") as staged,
    ):
        work = Path(tmp)
        with src.open("rb") as stream:
            shutil.copyfileobj(stream, staged)
        staged.flush()
        manifest = work / "timeline.txt"
        entries = []
        batches = (frames + _BATCH - 1) // _BATCH
        for i, start in enumerate(range(0, frames, _BATCH)):
            task.check()
            count = min(frames - start, _BATCH)
            prefix = f"{Path(out).name}/part{i}"
            graph = _graph(Path(staged.name).name, prefix, start, count, width, height)
            with tempfile.TemporaryDirectory(dir=work) as downloads:
                outputs = comfy._execute_single_prompt(
                    task, pack, graph, save_to_store=False, output_dir=Path(downloads),
                    segment_label=f"1080P 超分 {i + 1}/{batches}", progress_range=(progress, progress),
                )
                task.check()
                # LoadVideo may also return its input as an MP4 preview.
                clips = [Path(item["path"]) for item in outputs if item.get("type") == "output"
                         and str(item.get("path", "")).lower().endswith(".mp4")]
                if (len(clips) != 1 or clips[0].is_symlink() or not clips[0].is_file()
                        or clips[0].resolve().parent != Path(downloads).resolve() or not clips[0].stat().st_size):
                    raise RuntimeError(f"1080P 超分第 {i + 1} 段未返回有效画面")
                part = work / f"part{i}.mp4"
                clips[0].replace(part)
                entries.append(f"file '{part.name}'\nduration {count / _FPS:.9f}\n")
        manifest.write_text("".join(entries), encoding="utf-8")
        joined = work / "joined.mp4"
        # Each batch has already been encoded once. Preserve its H.264 packets.
        _run_ffmpeg_command([
            ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
            "-f", "concat", "-safe", "1", "-i", str(manifest), "-map", "0:v:0",
            "-an", "-map_metadata", "-1", "-c:v", "copy", "-movflags", "+faststart", str(joined),
        ], task, work / "join.log")
        _check_video(task, ffmpeg, joined, frames, width, height)
        task.check()
        joined.replace(dst)
