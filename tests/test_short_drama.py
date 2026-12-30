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
    ColabOneShortDramaRunner, colabone_h3_graph, colabone_h3_models, colabone_h3_progress,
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
    for quality, steps, height in (("draft", 16, 480), ("final", 25, 768)):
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


def test_h3_same_actor_views_are_numbered_after_the_keyframes_and_scene():
    media = ["input_id:" + str(i) * 32 for i in range(1, 10)]
    raw = scene(
        start_keyframe=media[0], end_keyframe=media[1], scene_image=media[2], cast_images=media[3:],
        cast_image_names=["performer 10", "performer 2", "performer 1"] * 2,
        cast_image_views=["portrait", "", "frontal portrait", "right profile portrait", "full body", "rear"],
        visual_prompt="Performer 1 passes a key to performer 10. Performer 2 catches sight of the key.",
        sfx_prompt="A metallic click.",
        dialogues=[
            {"speaker_name": "performer 1", "text_primary": "钥匙给你。"},
            {"speaker_name": "performer 10", "text_primary": "Why?", "language": "en"},
            {"speaker_name": "performer 1", "text_primary": "快！"},
        ],
    )
    spec, _ = colabone_short_drama_request(request([raw], "final"))
    shot = spec.shots[0]
    graph = colabone_h3_graph(spec, shot, colabone_h3_models(81920), shot.media(), ref_image_size="max")
    inputs = graph["5"]["inputs"]
    assert inputs["ref_image_size"] == "max"
    for i, key in enumerate(media):
        src = inputs[f"ref_images.ref_image_{i}"]
        assert graph[src[0]]["inputs"]["image"] == key
        if i < 2:
            assert graph[str(20 + i)]["inputs"]["image"] == src
    prompt = inputs["prompt"]
    assert [section.split(":")[0] for section in prompt.split("\n\n")] == [
        "subject_definitions", "summary", "retention_analysis", "detailed_description",
        "overall_soundscape", "non_diegetic_music",
    ]
    assert "[keyframe completion + reference generation]" in prompt
    assert "<Picture 1> establishes the first frame" in prompt
    assert "<Picture 2> establishes the last frame" in prompt
    assert "<Picture 3> establishes the composition" in prompt
    assert "<Picture 4> (portrait), <Picture 7> (right profile portrait)" in prompt
    assert "<Picture 5>, <Picture 8> (full body)" in prompt
    assert "<Picture 6> (frontal portrait), <Picture 9> (rear)" in prompt
    assert "<Picture 10>" not in prompt
    assert "<Subject 3> passes a key to <Subject 1>. <Subject 2> catches sight of the key." in prompt
    assert prompt.count("<Subject 3> (S1)") == 2 and "(S3)" not in prompt
    assert "<Subject 1> (S2) speaks, <d>[English] Why?</d>" in prompt
    assert prompt.count("<d>[Chinese] 钥匙给你。</d>") == 1
    assert "overall_soundscape: A metallic click." in prompt


@pytest.mark.parametrize("views", [["frontal", "left"], ["x" * 81], ["<Subject 2>"], ["folder/actor.png"]])
def test_cast_view_hints_cannot_drift_from_the_corresponding_photos(views):
    raw = scene(cast_images=["input_id:" + "a" * 32], cast_image_names=["夏"], cast_image_views=views)
    with pytest.raises(ValueError, match="定妆角度"):
        colabone_short_drama_request(request([raw]))


def test_text_only_uses_base_checkpoint_and_readable_sound_schedule():
    from server.short_drama import _variant

    for quality, lines, steps in [
        ("draft", [], 8), ("draft", [{"speaker_name": "A", "text_primary": "早。"}], 12),
        ("final", [], 20),
    ]:
        spec, _ = colabone_short_drama_request(request([scene(dialogues=lines)], quality))
        shot = spec.shots[0]
        assert _variant(shot) == "fl2va"
        graph = colabone_h3_graph(spec, shot, colabone_h3_models(81920, _variant(shot)), [])
        assert graph["5"]["class_type"] == "MiniMaxH3ImageToVideo"
        prompt = graph["5"]["inputs"]["prompt"]
        assert prompt.startswith("integrated_multimodal_description: [Shot 1]")
        assert "<Picture" not in prompt and "<Subject" not in prompt and "retention_analysis" not in prompt
        assert graph["8"]["inputs"]["steps"] == steps


def test_ref_size_uses_available_headroom_without_changing_image_count():
    from server.short_drama import _reference_size, _steps

    raw = scene(cast_images=["input_id:" + str(i) * 32 for i in range(9)], cast_image_names=["夏"] * 9)
    spec, _ = colabone_short_drama_request(request([raw]))
    shot = spec.shots[0]
    assert _steps("draft", shot) == 12
    pixels = [1024 * 1536] * 9
    assert _reference_size("final", shot, 81920, pixels) == "max"
    assert _reference_size("final", shot, 22528, pixels) == "match"
    assert _reference_size("draft", shot, 81920, pixels) == "match"
    assert _reference_size("final", shot, 81920, [2048 * 2048] * 9) == "match"
    assert _reference_size("final", shot.model_copy(update={"duration_seconds": 15}), 81920, pixels) == "match"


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


def test_drama_progress_weights_sampler_separately_from_many_image_loaders():
    event = {"node_title": "MiniMaxH3ReferenceToVideo", "phase": "executing", "fraction": .96,
             "step": 1, "max_steps": 1}
    ref = colabone_h3_progress(event)
    assert ref["step"] is None and ref["node_title"] == "处理参考画面"
    sampler = {**event, "node_title": "SamplerCustomAdvanced"}
    loading = colabone_h3_progress(sampler)
    steps = [colabone_h3_progress({**sampler, "phase": "sampling", "step": i, "max_steps": 8})
             for i in range(1, 9)]
    assert ref["fraction"] < loading["fraction"] < steps[0]["fraction"] < .3
    assert all(a["fraction"] < b["fraction"] for a, b in zip(steps, steps[1:]))
    assert steps[-1]["fraction"] < colabone_h3_progress({"node_title": "VAEDecode"})["fraction"] < 1
    assert colabone_h3_progress({"phase": "done"})["fraction"] == 1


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
        assert task.message == "480P 短剧制作完成 · 共 3 镜 · 仅原声"
        rendered = store.outputs_dir / (out[0]["id"]+".mp4")
        check = subprocess.run([
            "ffmpeg", "-i", str(rendered), "-map", "0:v:0", "-map", "0:a:0",
            "-vf", "select='eq(n,0)+eq(n,24)+eq(n,48)',showinfo",
            "-f", "null", "-",
        ], check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        assert "480x832" in check.stderr and "Duration: 00:00:04.00" in check.stderr
        assert [float(line.split("pts_time:")[1].split()[0])
                for line in check.stderr.splitlines() if "pts_time:" in line] == [0, 1, 2]
        pcm = subprocess.check_output([
            "ffmpeg", "-loglevel", "error", "-i", str(rendered), "-map", "0:a:0",
            "-ar", "48000", "-ac", "1", "-f", "s16le", "-",
        ], stdin=subprocess.DEVNULL)
        assert abs(len(pcm) // 2 - 4 * 48000) <= 1024
        shots[-1].update(seed=55, take=2)
    assert calls == [1, 3, 55]
    assert len(prepared[0]) == 5  # Both diffusion models, one text encoder and two VAEs.
    assert len(prepared[1]) == 4 and "fl2va" in prepared[1][0]
    assert not any("ref2va" in path for path in prepared[1])


def test_render_order_batches_only_pending_shots_and_uses_first_requested_variant():
    from server.short_drama import _render_order

    # Slots 1 and 4 are a cache hit and a title card.
    assert _render_order(7, {0: "fl2va", 2: "ref2va", 3: "fl2va", 5: "ref2va", 6: "fl2va"}) == [
        0, 1, 3, 6, 4, 2, 5,
    ]
    assert _render_order(3, {}) == [0, 1, 2]
    assert _render_order(3, {1: "ref2va", 2: "ref2va"}) == [0, 1, 2]
    pending = {n: "fl2va" if n in (2, 5, 12) else "ref2va" for n in range(17)}
    order = _render_order(17, pending)
    assert sorted(order) == list(range(17))
    assert [pending[i] for i in order] == ["ref2va"] * 14 + ["fl2va"] * 3


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
def test_checkpoint_batches_keep_original_edit_order_and_progress(tmp_path):
    store = ColabOneComfyWorkflowStore(tmp_path)
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="white").save(buf, "PNG")
    uid = store.save_input("face.png", base64.b64encode(buf.getvalue()).decode())["id"]
    calls = []

    def execute(task, wf, graph, *, output_dir, segment_label, progress_range, **kwargs):
        seed = graph["6"]["inputs"]["noise_seed"]
        calls.append((seed, segment_label, progress_range))
        source = output_dir / "take-source.mp4"
        color = {1: "black", 2: "white", 3: "gray"}[seed]
        # Simulate the exact padded frame count returned by the H3 graph.
        duration = graph["5"]["inputs"]["length"] / 24
        subprocess.run([
            "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"color={color}:s=96x64:r=24",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(duration),
            "-c:v", "libx264", "-c:a", "aac", str(source),
        ], check=True, stdin=subprocess.DEVNULL)
        return [{"path": str(source)}]

    runner = ColabOneShortDramaRunner(SimpleNamespace(
        store=store, runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 81920}),
        ensure_template_ready=lambda *args, **kwargs: None,
        _upload_input_file=lambda name, path: name, _execute_single_prompt=execute,
    ))
    cast = dict(cast_images=["input:pipeline.face"], cast_image_names=["安"])
    req = request([scene(1, duration_seconds=1, **cast), scene(2, duration_seconds=2),
                   scene(3, duration_seconds=1, **cast)], refs={"pipeline.face": uid})
    for _ in range(2):
        out = runner.run(ColabOneTask("comfyui_run"), {"id": req.workflow_id, "name": "短剧片场"}, req)
        film = store.outputs_dir / (out[0]["id"] + ".mp4")
        frames = subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", str(film), "-vf", "scale=1:1",
            "-pix_fmt", "gray", "-f", "rawvideo", "-",
        ], stdin=subprocess.DEVNULL)
        assert len(frames) == 96
        assert max(frames[:24]) < 10
        assert min(frames[24:72]) > 245
        assert all(120 <= level <= 136 for level in frames[72:])
    assert [n for n, _, _ in calls] == [1, 3, 2]
    assert "进度 2/3 · 第 3 镜" in calls[1][1]
    assert calls[0][2][1] < calls[1][2][0] < calls[1][2][1] < calls[2][2][0]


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


@pytest.mark.parametrize("fit", [True, False])
def test_legacy_text_only_take_is_eligible_for_audio_only(tmp_path, fit):
    from server.short_drama import (
        COLABONE_H3_REVISION, _approved_draft, _cached_clip, _legacy_prompt, _take_key, _variant,
    )

    spec, _ = colabone_short_drama_request(request([scene()], "final"))
    shot = spec.shots[0]
    memory = 81920
    models = colabone_h3_models(memory, _variant(shot))
    old = [
        COLABONE_H3_REVISION, spec.project_id, "draft", spec.aspect_ratio,
        [m["sha256"] for m in colabone_h3_models(memory, "ref2va")],
        _legacy_prompt(spec, shot), "shot", 1, 1, 5, False, False, False, [],
    ]
    if fit:
        old.append({"fit_frames": 124})
    saved = _cached_clip(tmp_path, old)
    saved.write_bytes(b"approved")
    assert _approved_draft(tmp_path, spec, shot, models, [], memory) == saved
    current = _cached_clip(tmp_path, _take_key(spec, shot, models, [], "draft"))
    assert not current.exists()
    current.write_bytes(b"latest")
    assert _approved_draft(tmp_path, spec, shot, models, [], memory) == current
    shot.seed = 2
    assert _approved_draft(tmp_path, spec, shot, models, [], memory) is None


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
    instruction, body = params["prompt"].split("\n\n", 1)
    assert body.startswith("integrated_multimodal_description: [Shot 1]")
    assert "retention_analysis" not in body
    if "start_keyframe" in slots:
        assert "0.00" in instruction and "Begin precisely at <Picture 1>" in body
    if "end_keyframe" in slots:
        assert "3.04" in instruction and f"Converge continuously on <Picture {len(slots)}>" in body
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
    refs = graph["5"]["inputs"]
    assert graph[refs[f"ref_images.ref_image_{len(slots)}"][0]]["inputs"]["image"] == "actor.png"
    assert f"<Subject 1> is 林安, the same individual in <Picture {len(slots) + 1}>" in refs["prompt"]
    previous = ["5", 0]
    for i, slot in enumerate(slots):
        guide = graph[str(20 + i)]
        assert guide["class_type"] == "MiniMaxH3AddGuide"
        assert guide["inputs"]["positive"] == previous
        assert guide["inputs"]["frame_idx"] == (0 if slot == "start_keyframe" else 72)
        assert graph[guide["inputs"]["image"][0]]["inputs"]["image"] == names[i]
        assert refs[f"ref_images.ref_image_{i}"] == guide["inputs"]["image"]
        previous = [str(20 + i), 0]
    assert graph["9"]["inputs"]["conditioning"] == previous


@pytest.mark.parametrize("seconds,reference", [(1, False), (3, True), (4, True)])
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
def test_native_end_frame_survives_edit(tmp_path, seconds, reference):
    from server.short_drama import _edit_clip, _frames
    ref = "input_id:" + "e"*32
    media = dict(cast_images=[ref], cast_image_names=["夏"]) if reference else dict(end_keyframe=ref)
    spec, _ = colabone_short_drama_request(request([scene(duration_seconds=seconds, **media)]))
    shot = spec.shots[0]
    n = _frames(shot)
    assert seconds * 24 <= n < seconds * 24 + 17
    src, dst = tmp_path / "raw.mp4", tmp_path / "edit.mp4"
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
        f"color=black:s=48x80:r=24,drawbox=color=white:t=fill:enable='eq(n,{n-1})'",
        "-f", "lavfi", "-i", f"sine=frequency=570:r=48000,volume='if(gte(t,{n/24-0.25}),1,0)':eval=frame", "-t", str(n/24),
        "-c:v", "libx264", "-c:a", "aac", str(src),
    ], check=True, stdin=subprocess.DEVNULL)
    _edit_clip(ColabOneTask("comfyui_run"), "ffmpeg", src, dst, spec, shot)
    frames = subprocess.check_output([
        "ffmpeg", "-loglevel", "error", "-i", str(dst), "-vf", "scale=1:1",
        "-pix_fmt", "gray", "-f", "rawvideo", "-",
    ], stdin=subprocess.DEVNULL)
    assert len(frames) == seconds * 24 and frames[-1] > 245 and max(frames[:-1]) < 10
    tail = subprocess.check_output([
        "ffmpeg", "-v", "error", "-ss", str(seconds - 0.2), "-i", str(dst),
        "-map", "0:a:0", "-ac", "1", "-f", "u8", "-",
    ], stdin=subprocess.DEVNULL)
    assert max(tail) > 132



def test_offscreen_speech_has_no_visible_role_references():
    raw = scene(
        offscreen=True, end_keyframe="input_id:" + "f" * 32,
        dialogues=[{"speaker_name": "小夏", "text_primary": "等一下。"}],
    )
    spec, _ = colabone_short_drama_request(request([raw]))
    graph = colabone_h3_graph(spec, spec.shots[0], colabone_h3_models(22528, "fl2va"), ["last.png"])
    prompt = graph["5"]["inputs"]["prompt"]
    assert "says in an off-screen voiceover: <d>[Chinese] 等一下。</d> while all visible lips remain closed." in prompt
    assert "first_frame" not in graph["5"]["inputs"]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
def test_final_conditions_on_matching_draft_and_keeps_approved_sound(tmp_path):
    """Use different sounds for the two passes to catch accidental final re-voicing."""
    store = ColabOneComfyWorkflowStore(tmp_path)
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="green").save(buf, "PNG")
    uid = store.save_input("frame.png", base64.b64encode(buf.getvalue()).decode())["id"]
    inputs = tmp_path / "staged"
    inputs.mkdir()
    calls = []

    def stage(filename, data):
        (inputs / filename).write_bytes(data)
        return filename

    def execute(task, wf, graph, *, output_dir, **kwargs):
        final = graph["5"]["inputs"]["width"] == 768
        calls.append(final)
        assert graph["5"]["inputs"]["ref_image_size"] == ("max" if final else "match")
        assert graph["8"]["inputs"]["steps"] == (25 if final else 12)
        if final:
            assert graph["9"]["inputs"]["conditioning"] == ["16", 0]
            assert graph["16"]["inputs"]["positive"] == ["21", 0]
            assert graph["16"]["inputs"]["audio"] == ["15", 0]
            assert graph["16"]["inputs"]["audio_vae"] == ["4", 0]
            path = inputs / graph["15"]["inputs"]["audio"]
            assert path.read_bytes().startswith(b"RIFF")
        src = output_dir / "video.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=green:s=48x80:r=24",
            "-f", "lavfi", "-i", "sine=frequency=" + ("990" if final else "230"),
            "-t", "1.5", "-c:v", "libx264", "-c:a", "aac", str(src),
        ], check=True, stdin=subprocess.DEVNULL)
        return [{"path": str(src)}]

    runner = ColabOneShortDramaRunner(SimpleNamespace(
        store=store, runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 81920}),
        ensure_template_ready=lambda *a, **kw: None, _stage_input_file=stage, io_in_dir=inputs,
        _upload_input_file=lambda name, path: name, _execute_single_prompt=execute,
    ))
    ref = "input_id:" + uid
    shot = scene(duration_seconds=1, start_keyframe=ref, end_keyframe=ref, cast_images=[ref], cast_image_names=["夏"])

    def render(quality):
        req = request([shot], quality)
        if quality == "final":
            spec = json.loads(req.overrides["pipeline.episode_json"])
            req.overrides["pipeline.episode_json"] = json.dumps(dict(spec, reuse_draft_audio=True))
        record, = runner.run(ColabOneTask("comfyui_run"), {"id": req.workflow_id, "name": "短剧片场"}, req)
        return subprocess.check_output([
            "ffmpeg", "-nostdin", "-v", "error", "-i", str(store.outputs_dir / (record["id"] + ".mp4")),
            "-map", "0:a:0", "-f", "s16le", "-",
        ], stdin=subprocess.DEVNULL)

    initial = render("draft")
    assert render("final") == initial
    assert render("final") == initial and not list(inputs.iterdir())
    shot["seed"] += 1
    with pytest.raises(ValueError, match="初剪原声"):
        render("final")
    assert calls == [False, True]


@pytest.mark.parametrize("use_ref", [True, False])
@pytest.mark.parametrize("cue", ["start", "after", ""])
def test_dialogue_onset_precedes_reaction_only_for_opening_cue(use_ref, cue):
    pictures = ["input_id:" + "f" * 32] if use_ref else []
    shot = scene(
        line_cue=cue,
        visual_prompt="Both duck for cover.",
        cast_images=pictures,
        cast_image_names=["performer 1"] if use_ref else [],
        dialogues=[
            {"speaker_name": "performer 1", "text_primary": "阿夏，趴下！"},
            {"speaker_name": "performer 2", "text_primary": "知道了！"},
        ],
    )
    spec, _ = colabone_short_drama_request(request([shot]))
    variant = "ref2va" if use_ref else "fl2va"
    graph = colabone_h3_graph(spec, spec.shots[0], colabone_h3_models(81920, variant), pictures)
    prompt = graph["5"]["inputs"]["prompt"]
    assert (prompt.index("阿夏，趴下！") < prompt.index("Both duck")) == (cue == "start")
    assert ("As the main movement settles" in prompt) == (cue == "after")
    assert prompt.count("阿夏，趴下！") == 1
    assert prompt.count("知道了！") == 1
    assert prompt.index("阿夏，趴下！") < prompt.index("知道了！")
    assert prompt.index("Both duck") < prompt.index("知道了！")
    if use_ref:
        assert "<Subject 1> (S1) speaks" in prompt


def test_line_cue_requires_spoken_dialogue_and_known_cue():
    for cue in ("start", "after", "other"):
        with pytest.raises(ValueError):
            colabone_short_drama_request(request([scene(line_cue=cue)]))


def test_motion_uses_video_slot_alongside_all_pictures_and_audio():
    from server.short_drama import _variant

    pictures = ["input_id:" + str(i) * 32 for i in range(9)]
    sheets = ["input:pipeline.motion"] + ["input_id:" + c * 32 for c in "bcd"]
    shot = scene(start_keyframe=pictures[0], end_keyframe=pictures[1], cast_images=pictures[2:],
                 cast_image_names=["夏"] * 7, motion_sheets=sheets)
    spec, ids = colabone_short_drama_request(request([shot], refs={"pipeline.motion": "a" * 32}))
    s = spec.shots[0]
    assert len(ids) == 13 and s.media() == pictures
    with pytest.raises(ValueError, match="运动参考"):
        colabone_h3_graph(spec, s, colabone_h3_models(81920), pictures)
    graph = colabone_h3_graph(spec, s, colabone_h3_models(81920), pictures,
                               motion_video="motion.mp4", audio_guide="track.wav")
    params = graph["5"]["inputs"]
    assert params["length"] == 124 and graph["6"]["inputs"]["noise_seed"] == shot["seed"]
    assert params["ref_videos.ref_video_0"] == ["18", 0]
    assert graph["18"] == {"class_type": "GetVideoComponents", "inputs": {"video": ["17", 0]}}
    assert graph["17"] == {"class_type": "LoadVideo", "inputs": {"file": "motion.mp4"}}
    assert not any("ref_video_audio" in k for k in params)
    assert params["ref_images.ref_image_8"] == ["38", 0]
    assert graph["16"]["inputs"]["positive"] == ["21", 0]
    assert graph["16"]["inputs"]["audio"] == ["15", 0]
    assert "<Video 1>" in params["prompt"] and "<Picture 9>" in params["prompt"]
    for phrase in ("contact order and camera path", "Never copy simplified mannequin hands",
                   "one thumb and four distinct fingers", "without passing through another hand",
                   "held object continuous through occlusion", "receiving grip before release"):
        assert phrase in params["prompt"]
    only, _ = colabone_short_drama_request(request([scene(motion_sheets=["input_id:" + "e"*32]*4)]))
    assert _variant(only.shots[0]) == "ref2va"
    with pytest.raises(ValueError, match="独立运动参考"):
        type(spec).model_validate({**spec.model_dump(), "quality": "final", "delivery": "h3_1080", "h3_confirmed": True})


def test_hand_direction_is_bound_to_rehearsed_performances_and_their_cache(tmp_path):
    from server.short_drama import _approved_draft, _cached_clip, _prompt, _take_key

    sheets = ["input_id:" + c * 32 for c in "abcd"]
    spec, _ = colabone_short_drama_request(request([scene(motion_sheets=sheets)]))
    shot = spec.shots[0]
    models = colabone_h3_models(81920)
    prompt = _prompt(spec, shot)
    assert "Never copy simplified mannequin hands" in prompt
    for updates in ({"kind": "cutaway"}, {"motion_sheets": []}):
        other = _prompt(spec, shot.model_copy(update=updates))
        assert "mannequin hands" not in other and "receiving grip" not in other
    # A previous rehearsal with the same media but no hand instructions
    # must not count as a reviewed draft for the new performance.
    key = _take_key(spec, shot, models, sheets, "draft")
    assert key[5] == prompt
    old = list(key)
    start = prompt.index(" Never copy simplified")
    old[5] = prompt[:start] + prompt[prompt.index("\n", start):]
    previous = _cached_clip(tmp_path, old)
    previous.write_bytes(b"old")
    assert _approved_draft(tmp_path, spec, shot, models, sheets, 81920) is None
    current = _cached_clip(tmp_path, key)
    current.write_bytes(b"new")
    assert _approved_draft(tmp_path, spec, shot, models, sheets, 81920) == current


@pytest.mark.parametrize("seconds,ref,count", [
    (1, "input_id:" + "a"*32, 2), (15, "input_id:" + "a"*32, 10),
    (5, "input_id:" + "a"*32, 3), (5, "file:///input.mp4", 4), (5, "input:no_such_slot", 4),
    (5, " ", 4), (5, "data:video/mp4;base64,AAAA", 4),
])
def test_motion_rejects_incomplete_or_external_media(seconds, ref, count):
    with pytest.raises(ValueError):
        colabone_short_drama_request(request([scene(duration_seconds=seconds, motion_sheets=[ref]*count)]))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
def test_motion_tiles_native_timing_cache_and_cleanup(tmp_path):
    store = ColabOneComfyWorkflowStore(tmp_path)
    def upload(color):
        data = io.BytesIO()
        Image.new("RGB", (1920, 3456), color).save(data, "PNG")
        return "input_id:" + store.save_input("page.png", base64.b64encode(data.getvalue()).decode())["id"]

    first, last = upload("red"), upload("blue")
    inputs = tmp_path / "stage"
    inputs.mkdir()
    def stage(name, data):
        (inputs / name).write_bytes(data)
        return name

    seen = []
    def execute(task, wf, graph, *, output_dir, **kw):
        assert graph[kw["output_node_id"]]["class_type"] == "SaveVideo"
        video = inputs / graph["17"]["inputs"]["file"]
        assert video.is_file()
        frames = subprocess.check_output([
            "ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-vf", "fps=24,scale=1:1",
            "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ])
        assert len(frames) == 124*3 and frames[0] > 200
        seen.append(frames[-3:])
        if len(seen) == 2:
            raise ValueError("sampling cancelled")
        src = output_dir / "joint.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-f", "lavfi", "-i", "anullsrc=r=48000",
            "-shortest", "-c:v", "copy", "-c:a", "aac", str(src),
        ], check=True)
        return [{"path": str(src)}]

    runner = ColabOneShortDramaRunner(SimpleNamespace(
        store=store, runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 81920}),
        ensure_template_ready=lambda *a, **kw: None, _stage_input_file=stage, io_in_dir=inputs,
        _execute_single_prompt=execute,
    ))
    def run(sheets, aspect="9:16"):
        req = request([scene(motion_sheets=sheets)], aspect=aspect)
        runner.run(ColabOneTask("comfyui_run"), {"id": req.workflow_id, "name": "短剧片场"}, req)
        assert not list(inputs.iterdir())

    with pytest.raises(ValueError, match="画幅"):
        run([first]*4, "16:9")
    run([first, first, first, last])
    run([first, first, first, upload("blue")])
    assert len(seen) == 1 and seen[0][2] > 200
    with pytest.raises(ValueError, match="sampling cancelled"):
        run([first, first, last, first])
    assert len(seen) == 2 and seen[1][0] > 200 and not list(inputs.iterdir())


@pytest.mark.parametrize("saved", [True, False])
def test_short_drama_reads_saved_video_only(runtime, tmp_path, monkeypatch, saved):
    from unittest.mock import Mock
    from server import comfyui

    # LoadVideo surfaces the silent input before the sampled audiovisual output.
    outputs = {
        "17": {"images": [{"filename": "rehearsal.mp4", "type": "input"}]},
        "18": {"videos": [{"filename": "other.mp4", "type": "output"}]},
        "14": {"images": [{"filename": "preview.mp4", "type": "temp"}]},
    }
    if saved:
        outputs["14"]["images"].append({"filename": "film.mp4", "type": "output"})
    http = Mock()
    http.post.return_value.status_code = 200
    http.post.return_value.json.return_value = {"prompt_id": "handoff"}
    http.get.return_value.json.return_value = {"handoff": {"outputs": outputs}}
    monkeypatch.setattr(runtime, "http", http)
    monkeypatch.setattr(comfyui, "ColabOneComfyWsMonitor", Mock())
    manager = comfyui.ColabOneComfyManager(runtime)
    fetch = Mock()
    monkeypatch.setattr(manager, "_fetch_output_to_path", fetch)
    results = manager._execute_single_prompt(
        ColabOneTask("comfyui_run"), {"id": "short-drama-h3", "name": "短剧片场"},
        {"17": {"class_type": "LoadVideo"}, "14": {"class_type": "SaveVideo"}},
        save_to_store=False, output_dir=tmp_path, output_node_id="14",
    )
    expected = ["film.mp4"] if saved else []
    assert [item["filename"] for item in results] == expected
    assert [call.args[1] for call in fetch.call_args_list] == expected


@pytest.mark.parametrize("delivery", ["", "sr1080", "h3_1080"])
def test_final_preflights_every_uncached_shot_even_without_draft_audio(tmp_path, monkeypatch, delivery):
    """A stale shot anywhere in a cut must stop all sampling, downloads and paid calls."""
    from server.short_drama import _cached_clip, _take_key, _variant
    monkeypatch.setattr(shutil, "which", lambda _name: "ffmpeg")
    runner = ColabOneShortDramaRunner(SimpleNamespace(
        runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 81920}),
        ensure_template_ready=lambda *_a, **_kw: pytest.fail("started GPU work before draft preflight"),
    ))
    req = request([scene(), scene(2)], "final")
    data = json.loads(req.overrides["pipeline.episode_json"])
    data.update(delivery=delivery, h3_confirmed=delivery == "h3_1080")
    if delivery == "h3_1080":
        req.minimax_region = "global"
        req.minimax_api_key = "offline-test"
    req.overrides["pipeline.episode_json"] = json.dumps(data)
    wf = {"id": req.workflow_id, "name": "短剧片场"}
    task = ColabOneTask("comfyui_run")
    with pytest.raises(ValueError, match="第 1 镜.*480P 初剪"):
        runner.run(task, wf, req)
    # One valid draft, and one nonempty but stale take in the same project.
    spec, _ = colabone_short_drama_request(request([scene(), scene(2, seed=33)]))
    for shot in spec.shots:
        models = colabone_h3_models(81920, _variant(shot))
        path = _cached_clip(tmp_path / "short-drama-clips", _take_key(spec, shot, models, [], "draft"))
        path.write_bytes(b"draft")
    with pytest.raises(ValueError, match="第 2 镜.*480P 初剪"):
        runner.run(task, wf, req)


@pytest.mark.parametrize("with_card", [True, False])
def test_sr1080_concat_reencodes_only_when_mixed_with_title_card(tmp_path, monkeypatch, with_card):
    """sr1080 (SaveVideo PyAV) + card (_edit_clip -preset fast) must re-encode on concat to prevent avcC mismatch."""
    import base64
    from PIL import Image
    from server.comfyui import ColabOneComfyWorkflowStore
    from server.short_drama import _cached_clip, _take_key, _variant
    from server.short_drama_sr import COLABONE_DRAMA_SR_REVISION

    store = ColabOneComfyWorkflowStore(tmp_path, builtin_templates=[])
    card_path = tmp_path / "card.png"
    Image.new("RGB", (64, 64), (20, 20, 20)).save(card_path)
    card_rec = store.save_input("card.png", base64.b64encode(card_path.read_bytes()).decode("ascii"))

    shots = []
    if with_card:
        shots.append({
            "shot_id": "card1",
            "kind": "card",
            "take": 1,
            "seed": 1,
            "duration_seconds": 2,
            "visual_prompt": "开场卡",
            "start_keyframe": f"input_id:{card_rec['id']}",
            "dialogues": [],
        })
    shots.append(scene())
    req = request(shots, "final")
    ep_data = json.loads(req.overrides["pipeline.episode_json"])
    ep_data["delivery"] = "sr1080"
    req.overrides["pipeline.episode_json"] = json.dumps(ep_data, ensure_ascii=False)

    # Pre-populate the sr1080 cache entry for the video shot so only final concat runs.
    spec, _ = colabone_short_drama_request(req)
    cache = tmp_path / "short-drama-clips"
    cache.mkdir(parents=True, exist_ok=True)
    for shot in spec.shots:
        if shot.kind != "card":
            models = colabone_h3_models(81920, _variant(shot))
            base = _cached_clip(cache, _take_key(spec, shot, models, [], "final"))
            sr_clip = _cached_clip(cache, [COLABONE_DRAMA_SR_REVISION, base.name])
            sr_clip.write_bytes(b"sr-clip")

    ffmpeg_cmds: list[list[str]] = []

    def fake_ffmpeg(cmd, _task, _log):
        ffmpeg_cmds.append(list(cmd))
        Path(cmd[-1]).write_bytes(b"mp4")

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)
    monkeypatch.setattr("server.short_drama._run_ffmpeg_command", fake_ffmpeg)

    runner = ColabOneShortDramaRunner(SimpleNamespace(
        store=store,
        runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 81920}),
        is_running=lambda: False,
        free_memory=lambda **_kw: None,
        ensure_template_ready=lambda *_a, **_kw: None,
    ))
    runner.run(ColabOneTask("comfyui_run"), {"id": req.workflow_id, "name": "短剧片场"}, req)

    concat_cmd = next(c for c in ffmpeg_cmds if "-f" in c and "concat" in c)
    cv_idx = concat_cmd.index("-c:v")
    if with_card:
        assert concat_cmd[cv_idx + 1] == "libx264"
    else:
        assert concat_cmd[cv_idx + 1] == "copy"
