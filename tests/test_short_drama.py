import base64
import io
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from common.comfyui import (
    ComfyModelRef, WorkflowRunRequest, colabone_short_drama_request,
)
from server.comfyui import ColabOneComfyWorkflowStore
from server.runtime import ColabOneTask
from server.short_drama import (
    ColabOneShortDramaRunner, colabone_h3_graph, colabone_h3_models,
)


def request(shots, quality="draft", refs=None, aspect="9:16"):
    return WorkflowRunRequest(
        workflow_id="short-drama-h3",
        overrides={"pipeline.episode_json": json.dumps({
            "project_id": "test", "title": "归途", "aspect_ratio": aspect,
            "quality": quality, "shots": shots,
        })},
        inputs=refs or {},
    )


def scene(n=1, **fields):
    return {
        "shot_id": f"s{n}", "visual_prompt": "雨后车站", "seed": n,
        "duration_seconds": 5, **fields,
    }


@pytest.mark.parametrize("memory", [22528, 48000, 81920, 98304])
def test_model_manifest_and_joint_av_graph(memory):
    models = colabone_h3_models(memory)
    for ref in models:
        ComfyModelRef.model_validate(ref)
    assert len(models) == 4 and "ref2va" in models[0]["path"]
    assert ("bf16" in models[0]["path"]) == (memory >= 71680)
    ids = [f"{i:032x}" for i in range(9)]
    shot = scene(
        scene_image="input:pipeline.ref", cast_images=[f"input_id:{x}" for x in ids[1:]],
        cast_image_names=["小夏", "小安"] * 4, camera_motion="缓推", continuity="右手持伞",
        dialogues=[{"speaker_name": "小夏", "text_primary": "好久不见。", "emotion_prompt": "轻声"}],
    )
    for quality, steps, height in (("draft", 8, 480), ("final", 20, 768)):
        spec, media = colabone_short_drama_request(request([shot], quality, {"pipeline.ref": ids[0]}))
        assert media == set(ids)
        graph = colabone_h3_graph(spec, spec.shots[0], models, ids)
        node = graph["5"]["inputs"]
        assert node["width"] == height and node["length"] == 124
        assert graph["8"]["inputs"]["steps"] == steps
        assert graph["6"]["inputs"]["noise_seed"] == 1
        assert all(text in node["prompt"] for text in ("<Picture 9>", "小夏", "好久不见。", "缓推", "右手持伞"))
        assert "<Subject 1> is 小夏, the same individual in <Picture 2>, <Picture 4>" in node["prompt"]
        assert "<Subject 1> (S1) speaks (轻声), <d>[Chinese] 好久不见。</d>" in node["prompt"]
        assert node["ref_images.ref_image_8"] == ["38", 0]
        assert graph["10"]["inputs"]["latent_image"] == ["5", 1]
        assert graph["11"]["inputs"]["samples"] == graph["12"]["inputs"]["samples"]
        assert graph["13"]["inputs"]["audio"] == ["12", 0]
        assert graph["14"]["class_type"] == "SaveVideo"


def test_episode_rejects_invalid_or_unuploaded_media():
    for shots in [
        [scene(), scene()],
        [scene(kind="card")],
        [scene(kind="card", start_keyframe="input_id:" + "a"*32, end_keyframe="input_id:" + "b"*32)],
        [scene(end_keyframe="file:///tmp/image.png")],
        [scene(offscreen=True, cast_images=["input_id:" + "a"*32], cast_image_names=["甲"])],
        [scene(scene_image="input:missing")],
        [scene(start_keyframe="file:///tmp/image.png")],
        [scene(cast_images=["input_id:" + "a" * 32])],
        [scene(start_keyframe="input:missing.ref")],
        [scene(start_keyframe="input_id:" + "a" * 32, cast_images=["input_id:" + "b" * 32] * 9,
               cast_image_names=["a"] * 9)],
        [scene(duration_seconds=16)],
    ]:
        with pytest.raises(ValueError):
            colabone_short_drama_request(request(shots))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
def test_real_assembly_cache_and_retake(tmp_path):
    # No model download or external APIs. Only replace the GPU sampler.
    store = ColabOneComfyWorkflowStore(tmp_path)
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=(80, 40, 20)).save(buf, "PNG")
    image = base64.b64encode(buf.getvalue()).decode()
    calls = []
    prepared = []
    clip = tmp_path / "fixture.mp4"
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=blue:s=96x64:r=24",
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "3",
        "-c:v", "libx264", "-c:a", "aac", str(clip),
    ], check=True, stdin=subprocess.DEVNULL)

    def execute(task, wf, graph, *, output_dir, **kwargs):
        calls.append(graph["6"]["inputs"]["noise_seed"])
        src = output_dir / "raw.mp4"
        shutil.copyfile(clip, src)
        return [{"path": str(src)}]

    runner = ColabOneShortDramaRunner(SimpleNamespace(
        store=store, runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 98304}),
        ensure_template_ready=lambda task, pack, **kw: prepared.append([m["path"] for m in pack["models"]]),
        _upload_input_file=lambda name, path: name,
        _execute_single_prompt=execute,
    ))
    shots = [
        scene(1, duration_seconds=1, start_keyframe="input:pipeline.image", cast_images=["input:pipeline.image"], cast_image_names=["夏"]),
        scene(2, duration_seconds=1, kind="card", start_keyframe="input:pipeline.image", visual_prompt="一年后"),
        scene(3, duration_seconds=2, kind="cutaway", end_keyframe="input:pipeline.image"),
    ]
    for i in range(2):
        task = ColabOneTask("comfyui_run")
        uid = store.save_input("image.png", image)["id"]
        req = request(shots, refs={"pipeline.image": uid})
        out = runner.run(task, {"id": req.workflow_id, "name": "短剧片场"}, req)
        assert task.outputs == out and out[0]["task_id"] == task.id
        rendered = store.outputs_dir / (out[0]["id"]+".mp4")
        check = subprocess.run([
            "ffmpeg", "-i", str(rendered), "-map", "0:v:0", "-map", "0:a:0",
            "-f", "null", "-",
        ], check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        assert "480x832" in check.stderr and "Duration: 00:00:04." in check.stderr
        shots[-1].update(seed=55, take=2)
    assert calls == [1, 3, 55]
    assert len(prepared[0]) == 5  # Both diffusion models, one text encoder and two VAEs.
    assert len(prepared[1]) == 4 and "fl2va" in prepared[1][0]
    assert not any("ref2va" in path for path in prepared[1])


def test_builtin_drama_dispatches_through_queue_and_pins_direct_media(runtime, monkeypatch):
    from common.comfyui import ComfyCatalog
    from conftest import wait_task

    path = Path(__file__).resolve().parents[1] / "catalog" / "comfyui.json"
    catalog = ComfyCatalog.model_validate_json(path.read_text(encoding="utf-8"))
    template = next(item for item in catalog.templates if item.id == "short-drama-h3")
    runtime.comfy.store.builtins[template.id] = template.model_dump()
    image = io.BytesIO()
    Image.new("RGB", (32, 32), color=(80, 40, 20)).save(image, "PNG")
    uid = runtime.comfy.store.save_input("ref.png", base64.b64encode(image.getvalue()).decode())["id"]
    shots = [scene(cast_images=["input_id:" + uid], cast_image_names=["林安"])]
    recorded = []

    def fake_run(task, workflow, req):
        recorded.append((workflow["id"], set(runtime._active_workflow_input_ids)))
        return []

    monkeypatch.setattr(runtime.comfy.short_drama, "run", fake_run)
    task = wait_task(runtime, runtime.run_comfyui_workflow(request(shots)))
    assert task.state == "completed", task.error
    assert "480P 初剪" in task.summary
    assert recorded == [(template.id, {uid})]


def test_clip_cache_only_reclaims_generated_takes(tmp_path):
    from server.short_drama import _trim_cache

    take = tmp_path / ("a" * 64 + ".mp4")
    other = tmp_path / "original.mp4"
    for path in (take, other):
        path.write_bytes(b"movie")
    _trim_cache(tmp_path, limit=1)
    assert other.read_bytes() == b"movie"
    assert not take.exists()


@pytest.mark.parametrize("slots", [("start_keyframe",), ("end_keyframe",), ("start_keyframe", "end_keyframe")])
@pytest.mark.parametrize("quality", ["draft", "final"])
def test_native_keyframes_and_mixed_guides(slots, quality):
    keys = {k: "input_id:" + str(i + 1)*32 for i, k in enumerate(slots)}
    raw = scene(duration_seconds=3, **keys)
    spec, ids = colabone_short_drama_request(request([raw], quality))
    assert ids == {v[9:] for v in keys.values()}
    from server.short_drama import _variant
    shot = spec.shots[0]
    assert _variant(shot) == "fl2va"
    models = colabone_h3_models(98304, _variant(shot))
    for m in models:
        ComfyModelRef.model_validate(m)
    names = [k + ".png" for k in slots]
    graph = colabone_h3_graph(spec, shot, models, names)
    assert "fl2va_pruned_bf16" in graph["1"]["inputs"]["unet_name"]
    assert graph["5"]["class_type"] == "MiniMaxH3ImageToVideo"
    params = graph["5"]["inputs"]
    for slot, field in [("start_keyframe", "first_frame"), ("end_keyframe", "last_frame")]:
        if slot in slots:
            assert graph[params[field][0]]["inputs"]["image"] == slot + ".png"
        else:
            assert field not in params

    raw.update(cast_images=["input_id:" + "e"*32], cast_image_names=["林安"])
    spec, ids = colabone_short_drama_request(request([raw], quality))
    assert "e"*32 in ids
    shot = spec.shots[0]
    assert _variant(shot) == "ref2va"
    graph = colabone_h3_graph(spec, shot, colabone_h3_models(22528), [*names, "actor.png"])
    assert graph["5"]["class_type"] == "MiniMaxH3ReferenceToVideo"
    assert graph[graph["5"]["inputs"]["ref_images.ref_image_0"][0]]["inputs"]["image"] == "actor.png"
    previous = ["5", 0]
    for i, slot in enumerate(slots):
        guide = graph[str(20 + i)]
        assert guide["class_type"] == "MiniMaxH3AddGuide"
        assert guide["inputs"]["positive"] == previous
        assert guide["inputs"]["frame_idx"] == (0 if slot == "start_keyframe" else 71)
        assert graph[guide["inputs"]["image"][0]]["inputs"]["image"] == names[i]
        previous = [str(20 + i), 0]
    assert graph["9"]["inputs"]["conditioning"] == previous


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
def test_native_end_frame_survives_edit(tmp_path):
    from server.short_drama import _edit_clip, _frames
    spec, _ = colabone_short_drama_request(request([scene(duration_seconds=1, end_keyframe="input_id:" + "e"*32)]))
    shot = spec.shots[0]
    n = _frames(shot)
    src, dst = tmp_path / "raw.mp4", tmp_path / "edit.mp4"
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
        f"color=black:s=48x80:r=24,drawbox=color=white:t=fill:enable='eq(n,{n-1})'",
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(n/24),
        "-c:v", "libx264", "-c:a", "aac", str(src),
    ], check=True, stdin=subprocess.DEVNULL)
    _edit_clip(ColabOneTask("comfyui_run"), "ffmpeg", src, dst, spec, shot)
    frames = subprocess.check_output([
        "ffmpeg", "-loglevel", "error", "-i", str(dst), "-vf", "scale=1:1",
        "-pix_fmt", "gray", "-f", "rawvideo", "-",
    ], stdin=subprocess.DEVNULL)
    assert len(frames) == 24 and frames[-1] > 245 and max(frames[:-1]) < 10



def test_offscreen_speech_has_no_visible_role_references():
    raw = scene(
        offscreen=True, end_keyframe="input_id:" + "f" * 32,
        dialogues=[{"speaker_name": "小夏", "text_primary": "等一下。"}],
    )
    spec, _ = colabone_short_drama_request(request([raw]))
    graph = colabone_h3_graph(spec, spec.shots[0], colabone_h3_models(22528, "fl2va"), ["last.png"])
    assert "speaks off screen" in graph["5"]["inputs"]["prompt"]
    assert "等一下。" in graph["5"]["inputs"]["prompt"]
    assert "first_frame" not in graph["5"]["inputs"]
