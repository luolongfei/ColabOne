"""Offline contracts for the Colab super-resolution graph and its video boundary."""

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from common.comfyui import ComfyModelRef
from server import short_drama_sr as sr
from server.runtime import ColabOneCancelledError, ColabOneTask


def test_sr_reuses_verified_safetensors_and_tiled_model_before_center_crop():
    catalog = json.loads((Path(__file__).parents[1] / "catalog/comfyui.json").read_text())
    template = next(t for t in catalog["templates"] if t["id"] == "digital-human-infinitetalk")
    assert sr._MODEL in template["models"]
    ref = ComfyModelRef.model_validate(sr._MODEL)
    assert ref.sha256 in sr.COLABONE_DRAMA_SR_REVISION
    graph = sr._graph("take.mp4", "scratch/part", 48, 18, 1080, 1920)
    assert graph["1"]["class_type"] == "UpscaleModelLoader"
    assert graph["1"]["inputs"] == {"model_name": ref.path}
    assert graph["2"]["class_type"] == "LoadVideo"
    assert graph["3"]["class_type"] == "Video Slice"
    assert graph["3"]["inputs"] == {
        "video": ["2", 0], "start_time": 2, "duration": 0.75, "strict_duration": True,
    }
    assert graph["4"]["inputs"]["video"] == ["3", 0]
    assert graph["5"]["class_type"] == "ImageUpscaleWithModel"
    assert graph["5"]["inputs"] == {"image": ["4", 0], "upscale_model": ["1", 0]}
    assert graph["6"]["inputs"] == {
        "image": ["5", 0], "upscale_method": "lanczos", "crop": "center", "width": 1080, "height": 1920,
    }
    assert graph["7"]["inputs"] == {"images": ["6", 0], "fps": 24, "bit_depth": 8, "chroma_subsampling": "420"}
    assert graph["8"]["inputs"]["video"] == ["7", 0]
    assert graph["8"]["inputs"]["format.codec"] == "h264"


@pytest.fixture
def runtime(tmp_path):
    src = tmp_path / "take.mp4"
    src.write_bytes(b"source")
    incoming, outgoing = tmp_path / "input", tmp_path / "output"
    incoming.mkdir()
    outgoing.mkdir()
    prepared = []

    def ensure(task, pack, **kwargs):
        assert pack["models"] == [sr._MODEL] and not pack["custom_nodes"]
        assert kwargs == {"hf_token": "offline", "progress_range": (task.progress, task.progress)}
        prepared.append(pack)

    comfy = SimpleNamespace(
        io_in_dir=incoming, io_out_dir=outgoing, prepared=prepared,
        is_running=lambda: True, packs=SimpleNamespace(is_model_verified=lambda ref: bool(prepared)),
        ensure_template_ready=ensure,
    )
    task = ColabOneTask("comfyui_run")
    task.progress = 0.73
    yield task, comfy, src, tmp_path / "master.mp4"
    assert not list(incoming.iterdir()) and not list(outgoing.iterdir())
    assert not list(tmp_path.glob("drama-sr-*"))


@pytest.mark.parametrize("fault", ["oom", "no_output", "cancel"])
def test_sr_never_substitutes_source_preview_or_plain_resize_on_failure(runtime, fault):
    task, comfy, src, dst = runtime
    dst.write_bytes(b"previous")

    def execute(task, pack, graph, **kwargs):
        name = graph["2"]["inputs"]["file"]
        assert (comfy.io_in_dir / name).read_bytes() == src.read_bytes()
        (comfy.io_out_dir / graph["8"]["inputs"]["filename_prefix"]).write_bytes(b"partial")
        if fault == "oom":
            raise RuntimeError("GPU OOM")
        if fault == "cancel":
            task.cancel.set()
        return [{"type": "input", "path": str(comfy.io_in_dir / name)}]

    comfy._execute_single_prompt = execute
    error = ColabOneCancelledError if fault == "cancel" else RuntimeError
    reason = {"oom": "GPU OOM", "no_output": "未返回有效画面", "cancel": "已取消"}[fault]
    with pytest.raises(error, match=reason):
        sr.colabone_drama_super_resolve(task, comfy, "ffmpeg", src, dst, frames=48, width=1920, height=1080,
                                       hf_token="offline")
    assert dst.read_bytes() == b"previous" and src.read_bytes() == b"source"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
@pytest.mark.parametrize("width,height", [(1080, 1920), (1920, 1080)])
def test_sr_real_mp4_batch_timeline_format_order_no_audio_and_reuse(runtime, width, height):
    task, comfy, src, dst = runtime
    starts = []

    def execute(task, pack, graph, output_dir, **kwargs):
        assert kwargs["save_to_store"] is False and kwargs["progress_range"] == (0.73, 0.73)
        assert graph["6"]["inputs"]["width"] == width and graph["6"]["inputs"]["height"] == height
        section = graph["3"]["inputs"]
        starts.append(section["start_time"])
        color = "red" if section["start_time"] == 0 else "blue"
        clip = output_dir / "video.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"color={color}:s={width}x{height}:r=24",
            "-f", "lavfi", "-i", "anullsrc", "-t", str(section["duration"]),
            "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(clip),
        ], check=True)
        return [{"type": "input", "path": str(src)}, {"type": "output", "path": str(clip)}]

    comfy._execute_single_prompt = execute
    for frames in [30, 6]:
        sr.colabone_drama_super_resolve(task, comfy, "ffmpeg", src, dst, frames=frames, width=width,
                                       height=height, hf_token="offline")
        movie = subprocess.run([
            "ffmpeg", "-nostdin", "-hide_banner", "-i", str(dst), "-vf", "scale=1:1",
            "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ], check=True, capture_output=True)
        assert b"Audio:" not in movie.stderr
        assert b"Video: h264" in movie.stderr and b"yuv420p" in movie.stderr
        assert f"{width}x{height}".encode() in movie.stderr and len(movie.stdout) == 3 * frames
        assert [r > b for r, b in zip(movie.stdout[::3], movie.stdout[2::3])] == [i < 24 for i in range(frames)]
    assert starts == [0, 1, 0] and len(comfy.prepared) == 1
    assert src.read_bytes() == b"source"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
def test_sr_rejects_truncated_video_without_replacing_existing_output(runtime):
    task, comfy, src, dst = runtime
    dst.write_bytes(b"unchanged")

    def execute(task, pack, graph, output_dir, **kwargs):
        clip = output_dir / "incomplete.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=1920x1080:r=24",
            "-frames:v", "3", "-c:v", "libx264", str(clip),
        ], check=True)
        return [{"type": "output", "path": str(clip)}]

    comfy._execute_single_prompt = execute
    with pytest.raises(RuntimeError, match="预期 6 帧，收到 3 帧"):
        sr.colabone_drama_super_resolve(task, comfy, "ffmpeg", src, dst, frames=6, width=1920, height=1080,
                                       hf_token="offline")
    assert dst.read_bytes() == b"unchanged"


def test_sr_legacy_ffmpeg_passthrough_still_rejects_discontinuous_pts(monkeypatch, tmp_path):
    attempts = []

    def run(args, task, log):
        attempts.append(args)
        if "-fps_mode" in args:
            raise RuntimeError("Unrecognized option 'fps_mode'.")
        assert args[args.index("-vsync") + 1] == "0"
        log.write_text("#tb 0: 1/24\n#dimensions 0: 1920x1080\n0, 0, 0, 1\n0, 2, 2, 1\n")

    monkeypatch.setattr(sr, "_run_ffmpeg_command", run)
    with pytest.raises(RuntimeError, match="时间戳不连续"):
        sr._check_video(ColabOneTask("comfyui_run"), "ffmpeg", tmp_path / "test.mp4", 2, 1920, 1080)
    assert len(attempts) == 2
