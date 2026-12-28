"""Offline checks of real edit boundaries. H3 sampling alone is replaced."""

import base64
import io
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from PIL import Image

from common.comfyui import WorkflowRunRequest, colabone_short_drama_request
from server.comfyui import ColabOneComfyWorkflowStore
from server.runtime import ColabOneTask
from server.short_drama import (
    ColabOneShortDramaRunner, _closing_frame, colabone_h3_graph, colabone_h3_models,
)


def _shot(n, **changes):
    return {
        "shot_id": f"shot{n}", "seed": n, "duration_seconds": 1, "visual_prompt": "两人坐在车内",
        "scene": "内景 车内 夜", "cast_images": ["input:pipeline.actor"], "cast_image_names": ["顾"],
        **changes,
    }


def _request(shots, uid="a" * 32, **options):
    episode = {"project_id": "chapter1", "title": "雨夜", "shots": shots, "quality": "draft", **options}
    return WorkflowRunRequest(workflow_id="short-drama-h3", inputs={"pipeline.actor": uid},
                              overrides={"pipeline.episode_json": json.dumps(episode)})


@pytest.mark.parametrize("before,after", [
    (None, {}),
    ({}, {"continue_previous": "true"}),
    ({}, {"start_keyframe": "input:pipeline.actor"}),
    ({}, {"cast_images": ["input:pipeline.actor"] * 9, "cast_image_names": ["顾"] * 9}),
    ({}, {"cast_images": [], "cast_image_names": []}),
    ({}, {"kind": "cutaway"}),
    ({"kind": "cutaway"}, {}),
    ({"kind": "card", "cast_images": [], "cast_image_names": [], "start_keyframe": "input:pipeline.actor"}, {}),
    ({"cast_images": [], "cast_image_names": []}, {}),
    ({"cast_image_names": ["沈"]}, {}),
    ({"scene": "外景 雨夜"}, {}),
])
def test_continuation_never_silently_resets_or_uses_an_invalid_predecessor(before, after):
    shots = [] if before is None else [_shot(1, **before)]
    shots.append(_shot(2, **{"continue_previous": True, **after}))
    with pytest.raises(ValueError):
        colabone_short_drama_request(_request(shots))


def test_continuation_is_local_to_colab_and_prepends_actual_guide_before_all_other_images():
    ref = "input:pipeline.actor"
    shots = [_shot(1), _shot(2, kind="reaction", continue_previous=True, end_keyframe=ref,
                             scene_image=ref, cast_images=[ref] * 6, cast_image_names=["顾"] * 6,
                             duration_seconds=2, motion_sheets=[ref] * 2)]
    with pytest.raises(ValueError, match="接续上镜"):
        colabone_short_drama_request(_request([shots[0], _shot(2, continue_previous=True)],
                                             quality="final", delivery="h3_1080", h3_confirmed=True))
    spec, media = colabone_short_drama_request(_request(shots))
    assert media == {"a" * 32}
    shot = spec.shots[1]
    models = colabone_h3_models(81920)
    with pytest.raises(ValueError, match="数量不一致"):
        colabone_h3_graph(spec, shot, models, shot.media(), motion_video="motion.mp4")
    graph = colabone_h3_graph(spec, shot, models, ["previous.png", "end.png", "scene.png"] + ["cast.png"] * 6,
                              motion_video="motion.mp4")
    inputs = graph["5"]["inputs"]
    assert "never reset" in inputs["prompt"].lower()
    assert "<Picture 2> establishes the last frame" in inputs["prompt"]
    assert "<Picture 3> establishes the composition" in inputs["prompt"]
    assert "in <Picture 4>" in inputs["prompt"] and "<Picture 9>" in inputs["prompt"]
    assert inputs["ref_videos.ref_video_0"] == ["18", 0]
    for i, (frame, name) in enumerate([(0, "previous.png"), (shot.native_frames() - 1, "end.png")]):
        guide = graph[str(20 + i)]
        assert guide["class_type"] == "MiniMaxH3AddGuide"
        assert guide["inputs"]["frame_idx"] == frame
        src = guide["inputs"]["image"]
        assert src == inputs[f"ref_images.ref_image_{i}"] and graph[src[0]]["inputs"]["image"] == name


def _fixture(path, frames=43):
    # One-second H3 output has 39 frames. Its last frame is blue. Actual
    # container has extra green frames outside the cut. Neither the first
    # frame (red) nor the trailing padding can be used as the next opening.
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=64x96:r=24",
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
        "-vf", "drawbox=c=blue:t=fill:enable='eq(n,38)',drawbox=c=green:t=fill:enable='gt(n,38)'",
        "-t", str(frames / 24), "-c:v", "libx264", "-c:a", "aac", str(path),
    ], check=True, stdin=subprocess.DEVNULL)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
def test_edited_frame_dependency_chain_retake_remix_and_approved_audio(tmp_path):
    store = ColabOneComfyWorkflowStore(tmp_path)
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), "white").save(buf, "PNG")
    uid = store.save_input("ref.png", base64.b64encode(buf.getvalue()).decode())["id"]
    fixture = tmp_path / "sample.mp4"
    _fixture(fixture)
    staged = tmp_path / "stage"
    staged.mkdir()
    calls = []
    cancel = False

    def stage(filename, data):
        (staged / filename).write_bytes(data)
        return filename

    def execute(task, wf, graph, *, output_dir, **kwargs):
        seed = graph["6"]["inputs"]["noise_seed"]
        calls.append(seed)
        if seed in (2, 3):
            assert graph["20"]["inputs"]["frame_idx"] == 0
            image = staged / graph["30"]["inputs"]["image"]
            with Image.open(image) as still:
                assert still.size == (graph["5"]["inputs"]["width"], graph["5"]["inputs"]["height"])
                assert still.getpixel((20, 20))[2] > 240
            if cancel:
                raise RuntimeError("cancelled")
            if "16" in graph:
                assert graph["16"]["inputs"]["positive"] == ["20", 0]
        else:
            assert "20" not in graph
        return [{"path": shutil.copyfile(fixture, output_dir / "sample.mp4")}]

    runner = ColabOneShortDramaRunner(SimpleNamespace(
        store=store, runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 81920}),
        ensure_template_ready=lambda *a, **kw: None, _stage_input_file=stage, io_in_dir=staged,
        _upload_input_file=lambda name, path: name, _execute_single_prompt=execute,
    ))
    shots = [_shot(1), _shot(2, continue_previous=True), _shot(3, continue_previous=True), _shot(4)]

    def render(**options):
        req = _request(shots, uid, **options)
        runner.run(ColabOneTask("comfyui_run"), {"id": req.workflow_id, "name": "短剧片场"}, req)
        assert not list(staged.iterdir())

    render()
    assert calls == [1, 2, 3, 4]
    calls.clear()
    render(score={"mode": "off", "remix_only": True})
    render(subtitles={"mode": "off", "repackage_only": True})
    assert not calls
    render(quality="final", reuse_draft_audio=True)
    render(quality="final", reuse_draft_audio=True)
    assert calls == [1, 2, 3, 4]
    calls.clear()
    shots[0]["seed"] = 11
    with pytest.raises(ValueError, match="无法单独混音"):
        render(score={"mode": "off", "remix_only": True})
    assert not calls
    render()
    assert calls == [11, 2, 3]  # Ends at the first independent shot.
    calls.clear()
    shots[1]["take"] = 2
    cancel = True
    with pytest.raises(RuntimeError, match="cancelled"):
        render()
    assert calls == [2] and not list(staged.iterdir())


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
def test_no_fallback_to_stale_frame_when_previous_clip_missing_or_short(tmp_path):
    take = SimpleNamespace(base=tmp_path / "sample.mp4", shot=SimpleNamespace(duration_seconds=1))
    task = ColabOneTask("comfyui_run")
    with pytest.raises(ValueError, match="失效"):
        _closing_frame(task, "ffmpeg", take, tmp_path)
    (tmp_path / "closing.png").write_bytes(b"stale")
    _fixture(take.base, 10)
    with pytest.raises(ValueError, match="帧数不完整"):
        _closing_frame(task, "ffmpeg", take, tmp_path)
