"""End-to-end offline delivery. Only the actual GPU and the paid service are replaced."""

import base64
import io
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from common.comfyui import ComfyCatalog, WorkflowRunRequest, colabone_short_drama_request
from conftest import wait_task
from server.app import create_colabone_app
from server.comfyui import ColabOneComfyWorkflowStore
from server.runtime import ColabOneTask
from server.short_drama import ColabOneShortDramaRunner


def _payload(shot, delivery="", **settings):
    episode = dict(project_id="edit", title="归途", quality="final", shots=[shot], delivery=delivery,
                   h3_confirmed=delivery == "h3_1080")
    episode.update(settings)
    payload = {"workflow_id": "short-drama-h3", "overrides": {"pipeline.episode_json": json.dumps(episode)}}
    if delivery == "h3_1080":
        payload.update(minimax_api_key="private-test-fixture", minimax_region="global")
    return payload


_SHOT = dict(shot_id="s1", seed=19, duration_seconds=1, visual_prompt="A rainy station.")


@pytest.mark.parametrize("delivery,settings,changes", [
    ("sr1080", {"quality": "draft"}, {}), ("h3_1080", {"h3_confirmed": False}, {}),
    ("h3_1080", {}, {"minimax_api_key": ""}), ("h3_1080", {}, {"skip_auto_release": True}),
    ("h3_1080", {}, {"minimax_region": "invalid"}), ("sr1080", {"h3_confirmed": True}, {}),
    ("", {}, {"minimax_api_key": "private-test-fixture"}), ("unknown", {}, {}),
    ("h3_1080", {}, {"workflow_id": "unrelated"}), ("h3_1080", {"h3_confirmed": 1}, {}),
])
def test_unsupported_or_unconfirmed_hd_rejected(delivery, settings, changes):
    with pytest.raises(ValueError) as exc:
        colabone_short_drama_request(WorkflowRunRequest(**{**_payload(_SHOT, delivery, **settings), **changes}))
    assert "private-test-fixture" not in str(exc.value)


def test_paid_workflow_keeps_secret_on_wire_only(runtime, monkeypatch):
    catalog = ComfyCatalog.model_validate_json((Path(__file__).parents[1] / "catalog/comfyui.json").read_bytes())
    template = next(t for t in catalog.templates if t.id == "short-drama-h3")
    runtime.comfy.store.builtins[template.id] = template.model_dump()
    payload = _payload(_SHOT, "h3_1080")
    key = payload["minimax_api_key"]
    seen = []

    def run(task, workflow, request):
        seen.append((request.minimax_api_key == key, request.minimax_region))
        assert key not in repr(request) and key not in request.model_dump_json()
        raise RuntimeError("offline test " + key)

    monkeypatch.setattr(runtime.comfy.short_drama, "run", run)
    token = "offline-test-control-token-32chars"
    with TestClient(create_colabone_app(runtime, token)) as client:
        response = client.post("/api/v1/comfyui/run", headers={"Authorization": "Bearer " + token}, json=payload)
        assert response.status_code == 200 and key not in response.text
        task = wait_task(runtime, response.json())
        assert seen == [(True, "global")]
        assert task.state == "failed" and task.error == "offline test ***"
        assert "1080P" in task.summary and key not in task.summary


def _run(*args):
    return subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], stdin=subprocess.DEVNULL)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")
@pytest.mark.parametrize("delivery,aspect", [("sr1080", "16:9"), ("h3_1080", "9:16")])
def test_hd_delivers_exact_timeline_and_approved_audio(tmp_path, monkeypatch, delivery, aspect):
    store = ColabOneComfyWorkflowStore(tmp_path)
    buf = io.BytesIO()
    Image.new("RGB", (320, 320), color="green").save(buf, "PNG")
    uid = store.save_input("ref.png", base64.b64encode(buf.getvalue()).decode())["id"]
    ref = "input_id:" + uid
    s1 = dict(_SHOT, cast_images=[ref], cast_image_names=["林"])
    card = dict(_SHOT, shot_id="title", kind="card", start_keyframe=ref)
    s2 = dict(_SHOT, shot_id="s2", end_keyframe=ref)
    shots = [s1, card, s2, dict(s1, shot_id="repeat")]
    calls, events = [], []
    hd_size = (1920, 1080) if aspect == "16:9" else (1080, 1920)

    def execute(task, workflow, graph, *, output_dir, **kw):
        meta = graph["5"]["inputs"]
        calls.append((meta["length"], meta["prompt"], "15" in graph))
        src = output_dir / "video.mp4"
        _run("-f", "lavfi", "-i", "color=green:s=96x64:r=24", "-f", "lavfi", "-i",
             "sine=frequency=" + ("270" if min(meta["width"], meta["height"]) == 480 else "880"),
             "-t", str(meta["length"] / 24), "-c:v", "libx264", "-c:a", "aac", str(src))
        return [{"path": str(src)}]

    def stage(name, data):
        (tmp_path / name).write_bytes(data)
        return name

    def enhance(task, comfy, ffmpeg, src, dst, *, frames, width, height, **kw):
        assert (width, height) == hd_size and frames == 24
        events.append("super")
        _run("-i", str(src), "-vf", f"scale={width}:{height}", "-an", "-c:v", "libx264", str(dst))

    def paid(task, ffmpeg, src, dst, *, frames, width, height, references, prompt, pending, **kw):
        assert (width, height) == (768, 1344) and frames == 107
        assert len(calls) == 4 and prompt in [entry[1] for entry in calls[-2:]]
        assert kw["api_key"] == "private-test-fixture" and kw["region"] == "global"
        assert all(p.is_file() for _, p in references)
        events.append([role for role, p in references])
        pending.write_text("offline")
        _run("-i", str(src), "-an", "-c:v", "copy", str(dst))

    monkeypatch.setattr("server.short_drama.colabone_drama_super_resolve", enhance)
    monkeypatch.setattr("server.short_drama.colabone_drama_regenerate", paid)
    runner = ColabOneShortDramaRunner(SimpleNamespace(
        store=store, runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 81920}),
        _execute_single_prompt=execute, ensure_template_ready=lambda *a, **kw: None,
        _stage_input_file=stage, io_in_dir=tmp_path, _upload_input_file=lambda name, path: name,
        is_running=lambda: True, free_memory=lambda **kw: events.append("release"),
    ))

    def render(quality, mode=""):
        req = WorkflowRunRequest(**_payload(s1, mode, quality=quality, shots=shots,
                                            aspect_ratio=aspect, reuse_draft_audio=quality == "final"))
        record, = runner.run(ColabOneTask("comfyui_run"), {"id": req.workflow_id, "name": "短剧片场"}, req)
        file = str(store.outputs_dir / (record["id"] + ".mp4"))
        if mode:
            assert "1080P" in record["filename"] and record["run_config"]["delivery"] == mode
            assert req.minimax_api_key == "" or req.minimax_api_key not in json.dumps(record)
            report = _run("-i", file, "-an", "-c:v", "wrapped_avframe", "-f", "framecrc", "-").decode()
            assert "#dimensions 0: %dx%d" % hd_size in report and "#tb 0: 1/24" in report
            assert [int(r.split(",")[2]) for r in report.splitlines() if r.startswith("0,")] == list(range(96))
        return _run("-i", file, "-map", "0:a:0", "-f", "s16le", "-")

    approved = render("draft")
    if delivery == "sr1080":
        assert render("final") == approved
    for _ in range(2):
        assert render("final", delivery) == approved
        assert len(calls) == 4
    if delivery == "sr1080":
        assert events == ["release", "super", "super"]
    else:
        assert events == [["reference_image", "reference_audio"], ["last_frame"]]
        assert [call[2] for call in calls] == [False, False, True, False]
        assert not list((tmp_path / "short-drama-clips").glob("*.pending.json"))
