"""Offline tests for remote ComfyUI FIFO workflow queue, batch auto-release, and protected LRU input cleanup."""

from __future__ import annotations

import base64
import json
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

import server.comfyui as comfy_mod
from common.comfyui import WorkflowRunRequest
from server.app import create_colabone_app
from server.comfyui import ColabOneComfyWorkflowStore
from server.runtime import (
    COLABONE_WORKFLOW_QUEUE_MAX_PENDING,
    ColabOneConflictError,
    ColabOneRuntime,
    _build_workflow_task_summary,
)

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "colabone-workflow-queue-test-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01\xf6\x178U"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


class FakeDrive:
    def __init__(self, connected: bool = True):
        self.connected = connected
        self.mode = "mount" if connected else "disabled"
        self.error = ""
        self.export_calls: list[dict] = []
        self.push_calls = 0
        self.pull_calls = 0
        self.unmount_calls = 0
        self.fail_export = False
        self.fail_export_ids: set[str] = set()
        self.fail_push = False
        self.on_push = None

    def available(self) -> bool:
        return self.connected

    def configured(self) -> bool:
        return self.connected

    def is_colab_drivefs_mounted(self) -> bool:
        return False

    def connect(self) -> dict:
        if not self.connected:
            raise RuntimeError("未检测到云盘凭据配置")
        return self.status()

    def pull_workspace(self, dest_dir: Path | None = None) -> bool:
        self.pull_calls += 1
        return self.connected

    def push_workspace(self) -> bool:
        self.push_calls += 1
        if callable(self.on_push):
            self.on_push()
        if not self.connected or self.fail_push:
            self.error = "Google 云盘同步失败"
            return False
        self.error = ""
        return True

    def export_output_file(
        self,
        src_path: Path,
        *,
        filename: str,
        output_id: str,
        extension: str,
        expected_sha256: str = "",
        expected_size: int | None = None,
    ) -> dict:
        if not self.connected:
            raise ValueError("当前实例尚未连接 Google 云盘，请先完成云盘授权与挂载")
        if self.fail_export or output_id in self.fail_export_ids:
            raise RuntimeError("模拟云盘写入超时")
        self.export_calls.append(
            {
                "src_path": str(src_path),
                "filename": filename,
                "output_id": output_id,
                "extension": extension,
            }
        )
        return {
            "ok": True,
            "already_exists": False,
            "filename": filename,
            "remote_folder": "ColabOne_Drive/outputs",
            "drive_path": f"My Drive/ColabOne_Drive/outputs/{filename}",
            "drive_file_id": f"gdrive-id-{output_id[:8]}",
            "drive_web_view_link": f"https://drive.google.com/file/d/gdrive-id-{output_id[:8]}/view",
            "size": Path(src_path).stat().st_size,
            "mode": self.mode,
        }

    def unmount(self) -> None:
        self.unmount_calls += 1
        self.connected = False
        self.mode = "disabled"

    def remove_remote_workflow(self, workflow_id: str) -> bool:
        return True

    def status(self, pending: int = 0) -> dict:
        return {
            "connected": self.connected,
            "configured": self.connected,
            "mode": self.mode if self.connected else "disabled",
            "mount_path": "/content/drive/MyDrive" if self.connected else "",
            "remote_folder": "ColabOne_Drive",
            "pending": pending,
            "error": self.error,
            "total_bytes": 100 * 1024**3 if self.connected else None,
            "free_bytes": 50 * 1024**3 if self.connected else None,
        }


def _make_runtime(tmp_path: Path, drive: FakeDrive | None = None) -> ColabOneRuntime:
    http = Mock()
    resp = Mock()
    resp.raise_for_status = Mock()
    http.post.return_value = resp
    drv = drive if drive is not None else FakeDrive(connected=True)
    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog", http=http, drive=drv)
    rt.drive_restored = True
    rt._workflow_auto_release_grace_seconds = 0.0
    rt.gpu_info = lambda: {"name": "Tesla T4", "total_mib": 15360, "used_mib": 256}
    return rt


def _wait_until(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.015)
    return predicate()


def _save_custom_prompt_workflow(rt: ColabOneRuntime, wf_id: str, name: str) -> dict:
    return rt.comfy.store.save_workflow(
        {
            "id": wf_id,
            "name": name,
            "workflow": {
                "1": {
                    "class_type": "LoadImage",
                    "_meta": {"title": "输入图"},
                    "inputs": {"image": "in.png"},
                },
                "2": {
                    "class_type": "CLIPTextEncode",
                    "_meta": {"title": "Positive Prompt"},
                    "inputs": {"text": "default positive"},
                },
                "3": {
                    "class_type": "CLIPTextEncode",
                    "_meta": {"title": "Negative Prompt"},
                    "inputs": {"text": "blurry, ugly"},
                },
            },
        }
    )


def _record_output(rt: ColabOneRuntime, task, wf_id: str, filename: str) -> dict:
    rec = rt.comfy.store.save_output(
        raw=PNG_BYTES,
        workflow_id=wf_id,
        workflow_name=wf_id,
        filename=filename,
        elapsed=1.0,
        prompt_id="prompt-" + filename,
        task_id=task.id,
    )
    with task.lock:
        task.outputs.append(rec)
    return rec


def test_fifo_queue_order_metadata_and_summaries(tmp_path, monkeypatch):
    rt = _make_runtime(tmp_path)
    wf_custom = _save_custom_prompt_workflow(rt, "wf-custom-q", "自定义生图")
    in1 = rt.comfy.store.save_input("model.png", base64.b64encode(PNG_BYTES).decode())
    in2 = rt.comfy.store.save_input("garment1.png", base64.b64encode(PNG_BYTES).decode())
    in3 = rt.comfy.store.save_input("garment2.png", base64.b64encode(PNG_BYTES).decode())

    started_order: list[str] = []
    finished_order: list[str] = []
    first_started = threading.Event()
    release_first = threading.Event()

    def fake_run_workflow(task, req):
        started_order.append(task.id)
        if len(started_order) == 1:
            first_started.set()
            assert release_first.wait(timeout=4.0)
        else:
            time.sleep(0.03)
        rec = _record_output(rt, task, req.workflow_id, f"out_{len(started_order)}.png")
        finished_order.append(task.id)
        return [rec]

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run_workflow)

    snap1 = rt.run_comfyui_workflow(
        {
            "workflow_id": "fashion-tryon-h3",
            "inputs": {
                "1.image": in1["id"],
                "2.image": in2["id"],
                "pipeline.garment_photo_2": in3["id"],
            },
            "overrides": {"pipeline.shot_pack": "core_4"},
        }
    )
    assert first_started.wait(timeout=3.0)
    assert snap1["state"] == "running"
    assert snap1["workflow_name"] == "AI 模特换装棚拍"
    assert snap1["summary"] == "服装 2 张 · 模特 1 张 · 4 姿势"
    assert "started_at" in snap1
    assert "queue_position" not in snap1

    snap2 = rt.run_comfyui_workflow(
        {
            "workflow_id": "digital-human-longcat",
            "inputs": {"1.image": in1["id"]},
            "overrides": {
                "pipeline.audio_source": "tts",
                "pipeline.script_text": "大家好，欢迎来到今天的深度科技节目，我们一起来聊聊最新进展。",
            },
        }
    )
    snap3 = rt.run_comfyui_workflow(
        {
            "workflow_id": wf_custom["id"],
            "overrides": {
                "3.text": "negative prompt should be ignored",
                "2.text": "A cinematic portrait in soft golden hour sunlight with film grain",
            },
        }
    )

    assert snap2["state"] == "queued"
    assert snap2["queue_position"] == 1
    assert snap2["elapsed_seconds"] == 0.0
    assert "started_at" not in snap2
    assert snap2["summary"].startswith("大家好，欢迎来到今天的深度科技节目")
    assert snap2["summary"].endswith("…")

    assert snap3["state"] == "queued"
    assert snap3["queue_position"] == 2
    assert snap3["elapsed_seconds"] == 0.0
    assert "started_at" not in snap3
    assert snap3["workflow_name"] == "自定义生图"
    assert snap3["summary"].startswith("A cinematic portrait in soft")
    assert snap3["summary"].endswith("…")

    st = rt.status()
    assert "comfyui_workflow_queue" in st["capabilities"]
    assert st["comfyui"]["workflow_queue_limit"] == COLABONE_WORKFLOW_QUEUE_MAX_PENDING
    assert st["comfyui"]["workflow_queue_pending"] == 2
    by_id = {t["id"]: t for t in st["tasks"]}
    assert by_id[snap2["id"]]["queue_position"] == 1
    assert by_id[snap2["id"]]["elapsed_seconds"] == 0.0
    assert by_id[snap3["id"]]["queue_position"] == 2
    assert by_id[snap3["id"]]["elapsed_seconds"] == 0.0

    # Wait briefly before releasing task 1 so task 2's queue wait is visibly larger than its run duration.
    time.sleep(0.12)
    release_first.set()

    assert _wait_until(lambda: rt.tasks[snap3["id"]].state == "completed")
    assert started_order == [snap1["id"], snap2["id"], snap3["id"]]
    assert finished_order == [snap1["id"], snap2["id"], snap3["id"]]

    t2_snap = rt.tasks[snap2["id"]].snapshot()
    assert t2_snap["started_at"] >= t2_snap["created_at"] + 0.05
    assert t2_snap["elapsed_seconds"] < (t2_snap["finished_at"] - t2_snap["created_at"])

    # Verify summary helper edge cases (audio mode, secret scrubbing, custom poses, input count fallback).
    wf_dh = rt.comfy.store.get_workflow("digital-human-longcat")
    audio_summary = _build_workflow_task_summary(
        wf_dh,
        WorkflowRunRequest(
            workflow_id="digital-human-longcat",
            overrides={"pipeline.audio_source": "audio"},
        ),
    )
    assert audio_summary == "上传音频"

    wf_ft = rt.comfy.store.get_workflow("fashion-tryon-h3")
    custom_pose_summary = _build_workflow_task_summary(
        wf_ft,
        WorkflowRunRequest(
            workflow_id="fashion-tryon-h3",
            inputs={"2.image": in2["id"]},
            overrides={"pipeline.custom_pose_prompts": "正面站姿\n侧面微笑\n背面转身"},
        ),
    )
    assert custom_pose_summary == "服装 1 张 · 3 姿势"

    secret_summary = _build_workflow_task_summary(
        wf_custom,
        WorkflowRunRequest(
            workflow_id=wf_custom["id"],
            overrides={"2.text": "Use token hf_SecretToken123456 here"},
            hf_token="hf_SecretToken123456",
        ),
    )
    assert "hf_SecretToken123456" not in secret_summary
    assert "***" in secret_summary

    inputs_only_summary = _build_workflow_task_summary(
        wf_custom,
        WorkflowRunRequest(
            workflow_id=wf_custom["id"],
            inputs={"1.image": in1["id"]},
        ),
    )
    assert inputs_only_summary == "已选 1 个素材"


def test_queue_max_pending_cap_enforced(tmp_path, monkeypatch):
    rt = _make_runtime(tmp_path)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]
    first_started = threading.Event()
    release_first = threading.Event()

    def slow_workflow(task, req):
        first_started.set()
        release_first.wait(timeout=4.0)
        return []

    monkeypatch.setattr(rt.comfy, "run_workflow", slow_workflow)

    running = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert first_started.wait(timeout=3.0)
    try:
        queued_snaps = []
        for idx in range(COLABONE_WORKFLOW_QUEUE_MAX_PENDING):
            snap = rt.run_comfyui_workflow({"workflow_id": wf_id})
            assert snap["state"] == "queued"
            assert snap["queue_position"] == idx + 1
            queued_snaps.append(snap)

        with pytest.raises(ColabOneConflictError, match=f"最多 {COLABONE_WORKFLOW_QUEUE_MAX_PENDING} 项"):
            rt.run_comfyui_workflow({"workflow_id": wf_id})
    finally:
        rt.clear_comfyui_workflow_queue()
        release_first.set()
        assert _wait_until(lambda: rt.tasks[running["id"]].state == "completed")


def test_cancel_queued_item_shifts_positions_without_interrupting_running(
    tmp_path, monkeypatch
):
    rt = _make_runtime(tmp_path)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]
    first_started = threading.Event()
    release_first = threading.Event()
    executed: list[str] = []

    def fake_run(task, req):
        executed.append(task.id)
        if len(executed) == 1:
            first_started.set()
            release_first.wait(timeout=4.0)
        return []

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    app = create_colabone_app(rt, TOKEN, background=False)
    with TestClient(app) as client:
        s1 = rt.run_comfyui_workflow({"workflow_id": wf_id})
        assert first_started.wait(timeout=3.0)
        s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})
        s3 = rt.run_comfyui_workflow({"workflow_id": wf_id})

        resp = client.delete(f"/api/v1/tasks/{s2['id']}", headers=AUTH)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["ok"] is True
        assert body["task"]["state"] == "cancelled"
        assert body["task"]["elapsed_seconds"] == 0.0
        assert body["task"]["message"] == "已移出等待队列"

        # Running task must still be running, and s3 must shift to queue_position == 1.
        st = client.get("/api/v1/status", headers=AUTH).json()
        by_id = {t["id"]: t for t in st["tasks"]}
        assert by_id[s1["id"]]["state"] == "running"
        assert by_id[s2["id"]]["state"] == "cancelled"
        assert by_id[s3["id"]]["state"] == "queued"
        assert by_id[s3["id"]]["queue_position"] == 1
        assert st["comfyui"]["workflow_queue_pending"] == 1

        # Cancelled queued task must have emitted a "done" event.
        poll = client.get(f"/api/v1/tasks/{s2['id']}/poll", headers=AUTH).json()
        assert poll["state"] == "cancelled"
        assert any(ev["event"] == "done" for ev in poll["events"])

        release_first.set()
        assert _wait_until(lambda: rt.tasks[s3["id"]].state == "completed")
        assert executed == [s1["id"], s3["id"]]


def test_cancel_running_item_advances_to_next_queued_item(tmp_path, monkeypatch):
    rt = _make_runtime(tmp_path)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]
    first_started = threading.Event()
    executed: list[str] = []

    def fake_run(task, req):
        executed.append(task.id)
        if len(executed) == 1:
            first_started.set()
            while True:
                task.check()
                time.sleep(0.01)
        return [_record_output(rt, task, req.workflow_id, "second_after_cancel.png")]

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    s1 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert first_started.wait(timeout=3.0)
    s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})

    rt.cancel_task(s1["id"])
    assert _wait_until(lambda: rt.tasks[s1["id"]].state == "cancelled")
    assert _wait_until(lambda: rt.tasks[s2["id"]].state == "completed")
    assert executed == [s1["id"], s2["id"]]


def test_clear_queue_endpoint_clears_pending_while_keeping_running(
    tmp_path, monkeypatch
):
    rt = _make_runtime(tmp_path)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]
    first_started = threading.Event()
    release_first = threading.Event()
    executed: list[str] = []

    def fake_run(task, req):
        executed.append(task.id)
        first_started.set()
        release_first.wait(timeout=4.0)
        return []

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    app = create_colabone_app(rt, TOKEN, background=False)
    with TestClient(app) as client:
        s1 = rt.run_comfyui_workflow({"workflow_id": wf_id})
        assert first_started.wait(timeout=3.0)
        s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})
        s3 = rt.run_comfyui_workflow({"workflow_id": wf_id})

        clear_resp = client.post("/api/v1/comfyui/queue/clear", headers=AUTH)
        assert clear_resp.status_code == 200, clear_resp.text
        body = clear_resp.json()
        assert body["ok"] is True
        assert body["cancelled_ids"] == [s2["id"], s3["id"]]

        assert rt.tasks[s1["id"]].state == "running"
        assert rt.tasks[s2["id"]].state == "cancelled"
        assert rt.tasks[s3["id"]].state == "cancelled"
        assert rt.status()["comfyui"]["workflow_queue_pending"] == 0

        release_first.set()
        assert _wait_until(lambda: rt.tasks[s1["id"]].state == "completed")
        assert executed == [s1["id"]]


def test_exclusive_non_workflow_blocker_and_busy_with_queued_items(
    tmp_path, monkeypatch
):
    rt = _make_runtime(tmp_path)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    # 1) Exclusive download task blocks run_comfyui_workflow.
    dl_started = threading.Event()
    dl_release = threading.Event()

    def fake_dl(task):
        dl_started.set()
        dl_release.wait(timeout=4.0)

    dl = rt.submit("download", "test-model", fake_dl)
    assert dl_started.wait(timeout=3.0)
    try:
        with pytest.raises(ColabOneConflictError, match="等待当前任务完成"):
            rt.run_comfyui_workflow({"workflow_id": wf_id})
    finally:
        dl_release.set()
        assert _wait_until(lambda: rt.tasks[dl["id"]].state == "completed")

    # 2) busy() returns True when queued items exist, even ignoring the running task id.
    wf_started = threading.Event()
    wf_release = threading.Event()

    def slow_wf(task, req):
        wf_started.set()
        wf_release.wait(timeout=4.0)
        return []

    monkeypatch.setattr(rt.comfy, "run_workflow", slow_wf)

    s1 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert wf_started.wait(timeout=3.0)
    s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    try:
        assert rt.busy() is True
        assert rt.busy(_ignore_task_id=s1["id"]) is True
    finally:
        rt.clear_comfyui_workflow_queue()
        wf_release.set()
        assert _wait_until(lambda: rt.tasks[s1["id"]].state == "completed")
        assert rt.tasks[s2["id"]].state == "cancelled"
        assert rt.busy() is False


def test_batch_auto_release_drains_queue_and_exports_all_outputs(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    first_started = threading.Event()
    release_first = threading.Event()
    second_started = threading.Event()
    release_second = threading.Event()
    call_num = 0

    def fake_run(task, req):
        nonlocal call_num
        call_num += 1
        idx = call_num
        if idx == 1:
            first_started.set()
            assert release_first.wait(timeout=4.0)
        elif idx == 2:
            second_started.set()
            assert release_second.wait(timeout=4.0)
        return [_record_output(rt, task, req.workflow_id, f"batch_{idx}.png")]

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    s1 = rt.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert first_started.wait(timeout=3.0)
    s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})

    # Release task 1: must NOT release instance while task 2 is queued and running.
    release_first.set()
    assert _wait_until(lambda: rt.tasks[s1["id"]].state == "completed")
    assert second_started.wait(timeout=3.0)
    assert rt.release_prepared is False
    assert rt.quiescing is False
    assert drive.unmount_calls == 0
    assert rt.http.post.call_count == 0
    assert len(drive.export_calls) == 1
    assert rt.workflow_auto_release_status()["state"] == "armed"

    # Release task 2: now queue is empty, exports task 2 output, syncs, and releases!
    release_second.set()
    assert _wait_until(lambda: rt.tasks[s2["id"]].state == "completed")
    assert _wait_until(lambda: rt.workflow_auto_release_status()["state"] == "released")
    ar = rt.workflow_auto_release_status()
    assert ar["enabled"] is False
    assert len(ar["exported"]) == 2
    assert {e["filename"] for e in ar["exported"]} == {"batch_1.png", "batch_2.png"}
    assert len(drive.export_calls) == 2
    assert drive.push_calls >= 1
    assert drive.unmount_calls == 1
    assert rt.release_prepared is True
    rt.http.post.assert_called_once_with(
        "http://127.0.0.1:9999/unassign", data=b"", timeout=10
    )


def test_batch_auto_release_mid_batch_failure_exports_successes_and_releases(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    first_started = threading.Event()
    release_first = threading.Event()
    call_num = 0

    def fake_run(task, req):
        nonlocal call_num
        call_num += 1
        idx = call_num
        if idx == 1:
            first_started.set()
            assert release_first.wait(timeout=4.0)
            return [_record_output(rt, task, req.workflow_id, "ok_1.png")]
        if idx == 2:
            raise RuntimeError("CUDA OOM on task 2")
        return [_record_output(rt, task, req.workflow_id, "ok_3.png")]

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    s1 = rt.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert first_started.wait(timeout=3.0)
    s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    s3 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    release_first.set()

    assert _wait_until(lambda: rt.tasks[s3["id"]].state == "completed")
    assert _wait_until(lambda: rt.workflow_auto_release_status()["state"] == "released")
    assert rt.tasks[s1["id"]].state == "completed"
    assert rt.tasks[s2["id"]].state == "failed"
    assert "CUDA OOM on task 2" in rt.tasks[s2["id"]].error
    assert rt.tasks[s3["id"]].state == "completed"

    ar = rt.workflow_auto_release_status()
    assert len(ar["exported"]) == 2
    assert {e["filename"] for e in ar["exported"]} == {"ok_1.png", "ok_3.png"}
    assert len(drive.export_calls) == 2
    assert drive.unmount_calls == 1
    assert rt.release_prepared is True
    rt.http.post.assert_called_once_with(
        "http://127.0.0.1:9999/unassign", data=b"", timeout=10
    )


def test_batch_auto_release_when_all_tasks_fail_still_releases(tmp_path, monkeypatch):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    first_started = threading.Event()
    release_first = threading.Event()
    call_num = 0

    def always_fail(task, req):
        nonlocal call_num
        call_num += 1
        if call_num == 1:
            first_started.set()
            assert release_first.wait(timeout=4.0)
        raise RuntimeError(f"boom {call_num}")

    monkeypatch.setattr(rt.comfy, "run_workflow", always_fail)

    s1 = rt.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert first_started.wait(timeout=3.0)
    s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    release_first.set()

    assert _wait_until(lambda: rt.tasks[s1["id"]].state == "failed")
    assert _wait_until(lambda: rt.tasks[s2["id"]].state == "failed")
    assert _wait_until(lambda: rt.workflow_auto_release_status()["state"] == "released")
    assert rt.release_prepared is True
    assert drive.export_calls == []
    assert drive.unmount_calls == 1
    rt.http.post.assert_called_once_with(
        "http://127.0.0.1:9999/unassign", data=b"", timeout=10
    )


def test_batch_auto_release_drive_export_failure_keeps_instance_and_runs_next_task(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    drive = FakeDrive(connected=True)
    drive.fail_export = True
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    first_started = threading.Event()
    release_first = threading.Event()
    executed: list[str] = []

    def ok_workflow(task, req):
        executed.append(task.id)
        if len(executed) == 1:
            first_started.set()
            assert release_first.wait(timeout=4.0)
        return [_record_output(rt, task, req.workflow_id, f"exp_{len(executed)}.png")]

    monkeypatch.setattr(rt.comfy, "run_workflow", ok_workflow)

    s1 = rt.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert first_started.wait(timeout=3.0)
    s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    release_first.set()

    assert _wait_until(lambda: rt.tasks[s1["id"]].state == "completed")
    assert _wait_until(lambda: rt.tasks[s2["id"]].state == "completed")
    assert executed == [s1["id"], s2["id"]]

    ar = rt.workflow_auto_release_status()
    assert ar["enabled"] is False
    assert ar["state"] == "failed"
    assert "模拟云盘写入超时" in ar["error"]
    assert rt.release_prepared is False
    assert drive.unmount_calls == 0
    assert rt.http.post.call_count == 0


def test_guest_blocked_when_auto_release_armed_while_already_queued_guest_finishes(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    first_started = threading.Event()
    release_first = threading.Event()
    guest_started = threading.Event()
    release_guest = threading.Event()
    executed: list[str] = []

    def fake_run(task, req):
        executed.append(task.id)
        if len(executed) == 1:
            first_started.set()
            assert release_first.wait(timeout=4.0)
            return [_record_output(rt, task, req.workflow_id, "host_1.png")]
        guest_started.set()
        assert release_guest.wait(timeout=4.0)
        return [_record_output(rt, task, req.workflow_id, "guest_2.png")]

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    # Host starts task 1 WITHOUT auto-release armed yet.
    s_host = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert first_started.wait(timeout=3.0)

    # Guest enqueues task 2 before host arms auto-release -> allowed!
    s_guest = rt.run_comfyui_workflow({"workflow_id": wf_id, "skip_auto_release": True})
    assert s_guest["state"] == "queued"
    assert s_guest["guest_share"] is True

    # Host now arms auto-release mid-batch.
    armed = rt.set_comfyui_auto_release(True)
    assert armed["enabled"] is True
    assert armed["state"] == "armed"

    # A NEW guest submission must now be rejected.
    with pytest.raises(
        ColabOneConflictError, match="宿主机已开启任务完成后自动释放算力，暂不可新入队"
    ):
        rt.run_comfyui_workflow({"workflow_id": wf_id, "skip_auto_release": True})

    # Release host task 1 -> already-queued guest task 2 MUST run before releasing!
    release_first.set()
    assert _wait_until(lambda: rt.tasks[s_host["id"]].state == "completed")
    assert guest_started.wait(timeout=3.0)
    assert rt.release_prepared is False
    assert drive.unmount_calls == 0

    # Release guest task 2 -> queue is now empty, host finishes syncing and auto-releases!
    release_guest.set()
    assert _wait_until(lambda: rt.tasks[s_guest["id"]].state == "completed")
    assert _wait_until(lambda: rt.workflow_auto_release_status()["state"] == "released")
    assert executed == [s_host["id"], s_guest["id"]]
    # Only host's output is exported to host's Drive.
    assert [e["filename"] for e in drive.export_calls] == ["host_1.png"]
    assert rt.release_prepared is True
    rt.http.post.assert_called_once_with(
        "http://127.0.0.1:9999/unassign", data=b"", timeout=10
    )


def test_mid_batch_arming_exports_earlier_outputs_and_new_item_during_sync_defers_release(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    # Start with Drive disconnected during task 1 so late_1.png is unexported when task 1 completes,
    # then connect Drive and arm auto-release mid-batch to verify earlier unexported outputs are still exported.
    drive = FakeDrive(connected=False)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    t1_started = threading.Event()
    t1_release = threading.Event()
    t2_started = threading.Event()
    t2_release = threading.Event()
    injected_t3: list[dict] = []
    call_num = 0

    def fake_run(task, req):
        nonlocal call_num
        call_num += 1
        idx = call_num
        if idx == 1:
            t1_started.set()
            assert t1_release.wait(timeout=4.0)
        elif idx == 2:
            t2_started.set()
            assert t2_release.wait(timeout=4.0)
        return [_record_output(rt, task, req.workflow_id, f"late_{idx}.png")]

    def enqueue_during_first_push():
        if not injected_t3:
            injected_t3.append(rt.run_comfyui_workflow({"workflow_id": wf_id}))

    drive.on_push = enqueue_during_first_push
    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    # Start task 1 and queue task 2 WITHOUT Drive connected or auto-release armed initially.
    s1 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert t1_started.wait(timeout=3.0)
    s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})

    # Finish task 1 while Drive is disconnected and auto-release is OFF.
    t1_release.set()
    assert _wait_until(lambda: rt.tasks[s1["id"]].state == "completed")
    assert t2_started.wait(timeout=3.0)
    assert drive.export_calls == []

    # Now connect Drive and arm auto-release while task 2 is running.
    drive.connected = True
    drive.mode = "mount"
    rt.set_comfyui_auto_release(True)
    t2_release.set()

    # During end-of-batch push_workspace after task 2, task 3 arrives!
    # Worker must defer release, run task 3, export all 3 outputs, and then release.
    assert _wait_until(lambda: len(injected_t3) == 1)
    s3 = injected_t3[0]
    assert _wait_until(lambda: rt.tasks[s3["id"]].state == "completed")
    assert _wait_until(lambda: rt.workflow_auto_release_status()["state"] == "released")
    assert {e["filename"] for e in drive.export_calls} == {
        "late_1.png",
        "late_2.png",
        "late_3.png",
    }
    assert rt.release_prepared is True


def test_host_submission_during_grace_window_cancels_pending_release(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    rt._workflow_auto_release_grace_seconds = 1.2
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    t2_started = threading.Event()
    t2_release = threading.Event()
    count = 0

    def fake_run(task, req):
        nonlocal count
        count += 1
        if count == 2:
            t2_started.set()
            assert t2_release.wait(timeout=4.0)
        return [_record_output(rt, task, req.workflow_id, f"grace_{count}.png")]

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    s1 = rt.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert _wait_until(
        lambda: rt.tasks[s1["id"]].state == "completed"
        and rt.workflow_auto_release_status()["state"] == "releasing"
    )
    assert rt._pending_workflow_auto_release is True
    assert rt.quiescing is False

    # Host submits a new workflow during grace window: disarms pending release and runs task 2.
    s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert t2_started.wait(timeout=3.0)
    assert rt._pending_workflow_auto_release is False
    assert rt.quiescing is False
    assert rt.workflow_auto_release_status()["state"] == "armed"

    # Disarm auto-release before task 2 finishes so instance remains alive.
    rt.set_comfyui_auto_release(False)
    t2_release.set()
    assert _wait_until(lambda: rt.tasks[s2["id"]].state == "completed")
    time.sleep(0.15)
    assert rt.release_prepared is False
    assert drive.unmount_calls == 0
    assert rt.http.post.call_count == 0


def test_protected_lru_input_cleanup_preserves_running_and_queued_inputs(
    tmp_path, monkeypatch
):
    # Use WAV uploads (stored verbatim without PNG re-encoding) so byte sizes are exact.
    chunk_300 = base64.b64encode(b"RIFF" + b"\x00" * 296).decode("ascii")  # 300 bytes
    monkeypatch.setattr(comfy_mod, "MAX_TOTAL_INPUT_BYTES", 700)

    # 1) Direct store LRU eviction test with protected_inputs_provider + touch_inputs.
    protected_ids: set[str] = set()
    store = ColabOneComfyWorkflowStore(
        tmp_path / "store_unit",
        protected_inputs_provider=lambda: set(protected_ids),
    )

    a = store.save_input("a.wav", chunk_300)
    b = store.save_input("b.wav", chunk_300)
    # Make 'a' newer than 'b' via touch_inputs so 'b' is evicted first.
    store.inputs_index[a["id"]]["last_used"] = 100.0
    store.inputs_index[b["id"]]["last_used"] = 200.0
    store.touch_inputs([a["id"]])
    assert store.inputs_index[a["id"]]["last_used"] > store.inputs_index[b["id"]]["last_used"]

    # Adding 'c' (300 bytes) pushes total 600 + 300 = 900 > 700, so oldest unprotected 'b' is evicted.
    c = store.save_input("c.wav", chunk_300)
    assert (store.inputs_dir / f"{a['id']}.wav").is_file()
    assert not (store.inputs_dir / f"{b['id']}.wav").exists()
    assert (store.inputs_dir / f"{c['id']}.wav").is_file()

    # Now protect BOTH 'a' and 'c' (600 bytes total); adding 'd' (300 bytes) cannot evict either and must raise.
    protected_ids.update({a["id"], c["id"]})
    with pytest.raises(ValueError, match="512 MB 上限"):
        store.save_input("d.wav", chunk_300)
    assert (store.inputs_dir / f"{a['id']}.wav").is_file()
    assert (store.inputs_dir / f"{c['id']}.wav").is_file()

    # 2) End-to-end protection wired through ColabOneRuntime for running + queued workflow inputs!
    rt = _make_runtime(tmp_path / "rt_lru")
    wf_id = "digital-human-longcat"
    first_started = threading.Event()
    release_first = threading.Event()

    def hold_first(task, req):
        if not first_started.is_set():
            first_started.set()
            release_first.wait(timeout=4.0)
        return []

    monkeypatch.setattr(rt.comfy, "run_workflow", hold_first)

    # Set limit to 950 bytes so at most 3 x 300-byte files fit at once.
    monkeypatch.setattr(comfy_mod, "MAX_TOTAL_INPUT_BYTES", 950)
    old_unprotected = rt.comfy.store.save_input("old.wav", chunk_300)
    running_in = rt.comfy.store.save_input("run.wav", chunk_300)
    queued_in = rt.comfy.store.save_input("queued.wav", chunk_300)
    # Give running_in and queued_in artificially OLD timestamps to prove protection overrides LRU age.
    rt.comfy.store.inputs_index[running_in["id"]]["last_used"] = 1.0
    rt.comfy.store.inputs_index[queued_in["id"]]["last_used"] = 2.0
    rt.comfy.store.inputs_index[old_unprotected["id"]]["last_used"] = 100.0

    s1 = rt.run_comfyui_workflow(
        {
            "workflow_id": wf_id,
            "inputs": {"2.audio": running_in["id"]},
            "overrides": {"pipeline.audio_source": "audio"},
        }
    )
    assert first_started.wait(timeout=3.0)
    s2 = rt.run_comfyui_workflow(
        {
            "workflow_id": wf_id,
            "inputs": {"2.audio": queued_in["id"]},
            "overrides": {"pipeline.audio_source": "audio"},
        }
    )

    try:
        # Force old_unprotected to appear newer than running_in and queued_in again.
        rt.comfy.store.inputs_index[running_in["id"]]["last_used"] = 1.0
        rt.comfy.store.inputs_index[queued_in["id"]]["last_used"] = 2.0
        rt.comfy.store.inputs_index[old_unprotected["id"]]["last_used"] = 9999999999.0

        # Upload a 4th 300-byte file: total 1200 > 950.
        # Even though running_in and queued_in have older last_used, ONLY old_unprotected may be evicted!
        fresh = rt.comfy.store.save_input("fresh.wav", chunk_300)
        assert not (rt.comfy.store.inputs_dir / f"{old_unprotected['id']}.wav").exists()
        assert (rt.comfy.store.inputs_dir / f"{running_in['id']}.wav").is_file()
        assert (rt.comfy.store.inputs_dir / f"{queued_in['id']}.wav").is_file()
        assert (rt.comfy.store.inputs_dir / f"{fresh['id']}.wav").is_file()
    finally:
        release_first.set()
        assert _wait_until(lambda: rt.tasks[s2["id"]].state == "completed")
        assert rt.tasks[s1["id"]].state == "completed"


def test_anime_direct_media_ids_are_verified_and_protected_while_queued(tmp_path, monkeypatch):
    rt = _make_runtime(tmp_path)
    rt.gpu_info = lambda: {"name": "Offline GPU", "total_mib": 98304, "used_mib": 256}
    started = threading.Event()
    release = threading.Event()

    def hold(task, req):
        started.set()
        release.wait(timeout=10)
        return []

    monkeypatch.setattr(rt.comfy, "run_workflow", hold)
    monkeypatch.setattr(comfy_mod, "MAX_TOTAL_INPUT_BYTES", 950)
    running = rt.comfy.store.save_input("running.wav", base64.b64encode(b"a" * 300).decode())
    queued = rt.comfy.store.save_input("queued.wav", base64.b64encode(b"b" * 300).decode())
    unused = rt.comfy.store.save_input("unused.wav", base64.b64encode(b"c" * 300).decode())

    def request(identity):
        return {"workflow_id": "anime-drama-2d", "overrides": {
            "pipeline.work_mode": "storyboard",
            "pipeline.episode_json": json.dumps({"shots": [{
                "shot_id": "shot_1", "custom_sfx_audio": f"input_id:{identity}",
            }]}),
        }}

    try:
        with pytest.raises(ValueError, match="输入文件已失效"):
            rt.run_comfyui_workflow(request("0" * 32))
        first = rt.run_comfyui_workflow(request(running["id"]))
        assert started.wait(timeout=3)
        second = rt.run_comfyui_workflow(request(queued["id"]))
        assert second["state"] == "queued"
        rt.comfy.store.inputs_index[running["id"]]["last_used"] = 1
        rt.comfy.store.inputs_index[queued["id"]]["last_used"] = 2
        rt.comfy.store.inputs_index[unused["id"]]["last_used"] = 9999999999
        rt.comfy.store.save_input("fresh.wav", base64.b64encode(b"d" * 300).decode())
        assert rt.comfy.store.input_file(running["id"])[1].is_file()
        assert rt.comfy.store.input_file(queued["id"])[1].is_file()
        with pytest.raises(ValueError, match="输入文件已失效"):
            rt.comfy.store.input_file(unused["id"])
    finally:
        release.set()
    assert _wait_until(lambda: rt.tasks[second["id"]].state == "completed")
    assert rt.tasks[first["id"]].state == "completed"


def test_cancel_running_auto_release_keeps_armed_with_queue_and_aborts_when_empty(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")

    # Case A: Cancel running task #1 while task #2 is queued -> keeps auto_release armed and releases after #2.
    drive_a = FakeDrive(connected=True)
    rt_a = _make_runtime(tmp_path / "cancel_with_queue", drive_a)
    wf_id = rt_a.comfy.store.list_workflows()[0]["id"]
    first_started = threading.Event()
    call_idx = 0

    def run_a(task, req):
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            first_started.set()
            while True:
                task.check()
                time.sleep(0.01)
        return [_record_output(rt_a, task, req.workflow_id, "after_cancel_ok.png")]

    monkeypatch.setattr(rt_a.comfy, "run_workflow", run_a)
    s1 = rt_a.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert first_started.wait(timeout=3.0)
    s2 = rt_a.run_comfyui_workflow({"workflow_id": wf_id})
    rt_a.cancel_task(s1["id"])
    assert _wait_until(lambda: rt_a.tasks[s1["id"]].state == "cancelled")
    assert _wait_until(lambda: rt_a.tasks[s2["id"]].state == "completed")
    assert _wait_until(
        lambda: rt_a.workflow_auto_release_status()["state"] == "released"
    )
    assert [e["filename"] for e in drive_a.export_calls] == ["after_cancel_ok.png"]
    assert rt_a.release_prepared is True

    # Case B: Cancel the final running host task with empty queue -> aborts auto_release ("skipped").
    drive_b = FakeDrive(connected=True)
    rt_b = _make_runtime(tmp_path / "cancel_empty_queue", drive_b)
    started_b = threading.Event()

    def run_b(task, req):
        started_b.set()
        while True:
            task.check()
            time.sleep(0.01)

    monkeypatch.setattr(rt_b.comfy, "run_workflow", run_b)
    sb = rt_b.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert started_b.wait(timeout=3.0)
    rt_b.cancel_task(sb["id"])
    assert _wait_until(lambda: rt_b.tasks[sb["id"]].state == "cancelled")
    ar_b = rt_b.workflow_auto_release_status()
    assert ar_b["enabled"] is False
    assert ar_b["state"] == "skipped"
    assert "工作流已取消" in ar_b["message"]
    assert rt_b.release_prepared is False
    assert drive_b.unmount_calls == 0


def test_invalid_input_rejected_and_stop_comfyui_and_prepare_release_cancel_queued(
    tmp_path, monkeypatch
):
    rt = _make_runtime(tmp_path)
    wf_id = "digital-human-longcat"

    # Non-existent input ID must fail fast before creating any task.
    with pytest.raises(ValueError, match="输入文件已失效"):
        rt.run_comfyui_workflow(
            {
                "workflow_id": wf_id,
                "inputs": {"1.image": "0" * 32},
            }
        )
    assert not rt.tasks

    # stop_comfyui cancels both running and queued workflow tasks cleanly.
    started = threading.Event()

    def wait_cancel(task, req):
        started.set()
        while True:
            task.check()
            time.sleep(0.01)

    monkeypatch.setattr(rt.comfy, "run_workflow", wait_cancel)
    s1 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert started.wait(timeout=3.0)
    s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert rt.tasks[s2["id"]].state == "queued"

    rt.stop_comfyui()
    assert rt.tasks[s2["id"]].state == "cancelled"
    assert rt.tasks[s1["id"]].state == "cancelled"
    assert rt.status()["comfyui"]["workflow_queue_pending"] == 0

    # prepare_release also cancels running and queued workflow tasks cleanly.
    started.clear()
    s3 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert started.wait(timeout=3.0)
    s4 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert rt.tasks[s4["id"]].state == "queued"

    res = rt.prepare_release(auto=False)
    assert res == {"ok": True}
    assert rt.tasks[s4["id"]].state == "cancelled"
    assert rt.tasks[s3["id"]].state == "cancelled"
    assert rt.status()["comfyui"]["workflow_queue_pending"] == 0


def test_partial_outputs_from_failed_and_cancelled_multi_output_workflows_exported_before_release(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")

    # Case A: Single multi-output workflow saves 2 outputs then fails on shot 3.
    drive_a = FakeDrive(connected=True)
    rt_a = _make_runtime(tmp_path / "partial_fail", drive_a)
    wf_id = rt_a.comfy.store.list_workflows()[0]["id"]

    def fail_after_two_outputs(task, req):
        _record_output(rt_a, task, req.workflow_id, "partial_1.png")
        _record_output(rt_a, task, req.workflow_id, "partial_2.png")
        raise RuntimeError("CUDA OOM on shot 3")

    monkeypatch.setattr(rt_a.comfy, "run_workflow", fail_after_two_outputs)
    snap_a = rt_a.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert _wait_until(lambda: rt_a.tasks[snap_a["id"]].state == "failed")
    assert _wait_until(
        lambda: rt_a.workflow_auto_release_status()["state"] == "released"
    )
    ar_a = rt_a.workflow_auto_release_status()
    assert {e["filename"] for e in ar_a["exported"]} == {"partial_1.png", "partial_2.png"}
    assert all(e.get("task_id") == snap_a["id"] for e in ar_a["exported"])
    assert {e["filename"] for e in drive_a.export_calls} == {
        "partial_1.png",
        "partial_2.png",
    }
    assert ar_a["message"] == "输出作品已同步至 Google 云盘，实例已完成自动释放"
    assert rt_a.release_prepared is True

    # Case B: Task 1 saves a partial output before cancellation while task 2 is queued.
    drive_b = FakeDrive(connected=True)
    rt_b = _make_runtime(tmp_path / "partial_cancel", drive_b)
    t1_ready = threading.Event()
    call_idx = 0

    def cancel_after_partial(task, req):
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            _record_output(rt_b, task, req.workflow_id, "partial_before_cancel.png")
            t1_ready.set()
            while True:
                task.check()
                time.sleep(0.01)
        return [_record_output(rt_b, task, req.workflow_id, "second_task.png")]

    monkeypatch.setattr(rt_b.comfy, "run_workflow", cancel_after_partial)
    sb1 = rt_b.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert t1_ready.wait(timeout=3.0)
    sb2 = rt_b.run_comfyui_workflow({"workflow_id": wf_id})
    rt_b.cancel_task(sb1["id"])

    assert _wait_until(lambda: rt_b.tasks[sb1["id"]].state == "cancelled")
    assert _wait_until(lambda: rt_b.tasks[sb2["id"]].state == "completed")
    assert _wait_until(
        lambda: rt_b.workflow_auto_release_status()["state"] == "released"
    )
    assert {e["filename"] for e in drive_b.export_calls} == {
        "partial_before_cancel.png",
        "second_task.png",
    }
    assert rt_b.release_prepared is True


def test_disarm_auto_release_race_after_export_never_wedges_syncing(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")

    # Case A: Disarm races right after _export_outputs_for_auto_release returns "ok" with empty queue.
    drive_a = FakeDrive(connected=True)
    rt_a = _make_runtime(tmp_path / "race_empty", drive_a)
    wf_id = rt_a.comfy.store.list_workflows()[0]["id"]
    orig_export_a = rt_a._export_outputs_for_auto_release

    def export_then_disarm_a(*args, **kwargs):
        res = orig_export_a(*args, **kwargs)
        # Simulate set_comfyui_auto_release(False) racing right after export returns "ok" while state == "syncing".
        rt_a.set_comfyui_auto_release(False)
        return res

    monkeypatch.setattr(
        rt_a.comfy,
        "run_workflow",
        lambda task, req: [_record_output(rt_a, task, req.workflow_id, "race_a.png")],
    )
    monkeypatch.setattr(rt_a, "_export_outputs_for_auto_release", export_then_disarm_a)
    sa = rt_a.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert _wait_until(lambda: rt_a.tasks[sa["id"]].state == "completed")
    assert _wait_until(lambda: not rt_a._workflow_worker_active)
    ar_a = rt_a.workflow_auto_release_status()
    assert ar_a["enabled"] is False
    assert ar_a["state"] == "idle"
    assert ar_a["task_id"] == ""
    assert ar_a["message"] == "已按设置取消自动释放，当前实例已保留"
    assert rt_a.release_prepared is False
    assert drive_a.unmount_calls == 0

    # Case B: Disarm races right after export returns "ok" when a second task is queued.
    drive_b = FakeDrive(connected=True)
    rt_b = _make_runtime(tmp_path / "race_queued", drive_b)
    t1_started = threading.Event()
    t1_release = threading.Event()
    t2_started = threading.Event()
    t2_release = threading.Event()
    orig_export_b = rt_b._export_outputs_for_auto_release
    idx_b = 0

    def run_b(task, req):
        nonlocal idx_b
        idx_b += 1
        if idx_b == 1:
            t1_started.set()
            assert t1_release.wait(timeout=4.0)
            return [_record_output(rt_b, task, req.workflow_id, "race_b1.png")]
        t2_started.set()
        assert t2_release.wait(timeout=4.0)
        return [_record_output(rt_b, task, req.workflow_id, "race_b2.png")]

    def export_then_disarm_b(*args, **kwargs):
        res = orig_export_b(*args, **kwargs)
        rt_b.set_comfyui_auto_release(False)
        return res

    monkeypatch.setattr(rt_b.comfy, "run_workflow", run_b)
    monkeypatch.setattr(rt_b, "_export_outputs_for_auto_release", export_then_disarm_b)
    sb1 = rt_b.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert t1_started.wait(timeout=3.0)
    sb2 = rt_b.run_comfyui_workflow({"workflow_id": wf_id})
    t1_release.set()
    assert t2_started.wait(timeout=3.0)
    # While task 2 is running, auto_release must already be idle (not wedged in syncing).
    ar_b_mid = rt_b.workflow_auto_release_status()
    assert ar_b_mid["enabled"] is False
    assert ar_b_mid["state"] == "idle"
    assert ar_b_mid["task_id"] == ""
    t2_release.set()
    assert _wait_until(lambda: rt_b.tasks[sb2["id"]].state == "completed")
    assert rt_b.tasks[sb1["id"]].state == "completed"
    assert rt_b.release_prepared is False

    # Case C: Post-finalize queue-arrived transition when disarm raced during finalize.
    drive_c = FakeDrive(connected=True)
    rt_c = _make_runtime(tmp_path / "race_post_finalize_queue", drive_c)
    t2c_started = threading.Event()
    t2c_release = threading.Event()
    injected_c2: list[dict] = []
    idx_c = 0

    def run_c(task, req):
        nonlocal idx_c
        idx_c += 1
        if idx_c == 1:
            return [_record_output(rt_c, task, req.workflow_id, "race_c1.png")]
        t2c_started.set()
        assert t2c_release.wait(timeout=4.0)
        return [_record_output(rt_c, task, req.workflow_id, "race_c2.png")]

    orig_fin_c = rt_c._finalize_workflow_batch_auto_release

    def finalize_then_disarm_and_enqueue(*args, **kwargs):
        res = orig_fin_c(*args, **kwargs)
        if not injected_c2:
            with rt_c.lock:
                rt_c._workflow_auto_release["state"] = "syncing"
            rt_c.set_comfyui_auto_release(False)
            injected_c2.append(rt_c.run_comfyui_workflow({"workflow_id": wf_id}))
        return res

    monkeypatch.setattr(rt_c.comfy, "run_workflow", run_c)
    monkeypatch.setattr(
        rt_c, "_finalize_workflow_batch_auto_release", finalize_then_disarm_and_enqueue
    )
    sc1 = rt_c.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert t2c_started.wait(timeout=3.0)
    ar_c_mid = rt_c.workflow_auto_release_status()
    assert ar_c_mid["enabled"] is False
    assert ar_c_mid["state"] == "idle"
    assert ar_c_mid["task_id"] == ""
    t2c_release.set()
    assert _wait_until(lambda: rt_c.tasks[injected_c2[0]["id"]].state == "completed")
    assert rt_c.tasks[sc1["id"]].state == "completed"
    assert rt_c.release_prepared is False

    # Case D: Inactive worker + stale "syncing" cleared by set_comfyui_auto_release(False) and fresh run.
    with rt_a.lock:
        rt_a._workflow_auto_release["state"] = "syncing"
        rt_a._workflow_auto_release["enabled"] = False
        rt_a._workflow_auto_release["task_id"] = "stale"
    cleared = rt_a.set_comfyui_auto_release(False)
    assert cleared["state"] == "idle"
    assert cleared["task_id"] == ""

    with rt_a.lock:
        rt_a._workflow_auto_release["state"] = "syncing"
        rt_a._workflow_auto_release["enabled"] = False
        rt_a._workflow_auto_release["task_id"] = "stale2"
    sc = rt_a.run_comfyui_workflow({"workflow_id": wf_id})
    assert _wait_until(lambda: rt_a.tasks[sc["id"]].state == "completed")
    assert rt_a.workflow_auto_release_status()["state"] == "idle"


def test_stop_comfyui_blocks_fast_and_slow_enqueue_and_stops_worker_advance(
    tmp_path, monkeypatch
):
    rt = _make_runtime(tmp_path)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]
    started = threading.Event()
    in_stop_server = threading.Event()
    release_stop_server = threading.Event()
    executed: list[str] = []

    def wait_cancel(task, req):
        executed.append(task.id)
        started.set()
        while True:
            task.check()
            time.sleep(0.01)

    orig_stop_server = rt.comfy.stop_server

    def slow_stop_server():
        in_stop_server.set()
        assert release_stop_server.wait(timeout=4.0)
        return orig_stop_server()

    monkeypatch.setattr(rt.comfy, "run_workflow", wait_cancel)
    monkeypatch.setattr(rt.comfy, "stop_server", slow_stop_server)

    s1 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert started.wait(timeout=3.0)

    stop_err: list[Exception] = []

    def do_stop():
        try:
            rt.stop_comfyui()
        except Exception as exc:
            stop_err.append(exc)

    stop_thread = threading.Thread(target=do_stop, daemon=True)
    stop_thread.start()
    assert in_stop_server.wait(timeout=3.0)

    # While stop_comfyui() is stopping ComfyUI, fast-path enqueue MUST be rejected with 409 conflict.
    with pytest.raises(ColabOneConflictError, match="ComfyUI 引擎正在停止"):
        rt.run_comfyui_workflow({"workflow_id": wf_id})

    release_stop_server.set()
    stop_thread.join(timeout=4.0)
    assert not stop_err
    assert rt._comfy_stopping is False
    assert rt.tasks[s1["id"]].state == "cancelled"
    assert executed == [s1["id"]]

    # Slow path also rejects while _comfy_stopping is True.
    with rt.lock:
        rt._comfy_stopping = True
    try:
        with pytest.raises(ColabOneConflictError, match="ComfyUI 引擎正在停止"):
            rt.run_comfyui_workflow({"workflow_id": wf_id})
    finally:
        with rt.lock:
            rt._comfy_stopping = False


def test_finalize_exception_guarded_and_worker_finally_recovers_queue(
    tmp_path, monkeypatch
):
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    # Case A: Uncaught exception inside _finalize_workflow_batch_auto_release must not wedge task or orphan queue.
    injected_s2: list[dict] = []
    finalize_once = {"raised": False}

    def run_ok(task, req):
        return [_record_output(rt, task, req.workflow_id, f"out_{task.id[:6]}.png")]

    def exploding_finalize(*args, **kwargs):
        if not finalize_once["raised"]:
            finalize_once["raised"] = True
            injected_s2.append(rt.run_comfyui_workflow({"workflow_id": wf_id}))
            raise RuntimeError("unexpected crash with hf_CrashSecret123456")
        return "ready"

    monkeypatch.setattr(rt.comfy, "run_workflow", run_ok)
    monkeypatch.setattr(rt, "_finalize_workflow_batch_auto_release", exploding_finalize)

    s1 = rt.run_comfyui_workflow(
        {
            "workflow_id": wf_id,
            "auto_release_after_sync": True,
            "hf_token": "hf_CrashSecret123456",
        }
    )
    assert _wait_until(lambda: rt.tasks[s1["id"]].state == "completed")
    assert len(injected_s2) == 1
    s2 = injected_s2[0]
    assert _wait_until(lambda: rt.tasks[s2["id"]].state == "completed")
    assert _wait_until(lambda: not rt._workflow_worker_active)
    ar = rt.workflow_auto_release_status()
    assert ar["state"] == "failed"
    assert ar["enabled"] is False
    assert "hf_CrashSecret123456" not in ar["error"]
    assert "***" in ar["error"]

    # Case B: Unexpected outer exception inside worker triggers finally: task finalized as failed & replacement worker drains queue.
    rt2 = _make_runtime(tmp_path / "finally_recover", FakeDrive(connected=True))
    t1_started = threading.Event()
    t1_release = threading.Event()
    ran_ids: list[str] = []

    def run_two(task, req):
        ran_ids.append(task.id)
        if len(ran_ids) == 1:
            t1_started.set()
            assert t1_release.wait(timeout=4.0)
        return []

    orig_finalize_task = rt2._finalize_task_locked
    boom_once = {"done": False}

    def flaky_finalize_task(task, *args, **kwargs):
        if not boom_once["done"]:
            boom_once["done"] = True
            raise RuntimeError("simulated outer loop crash")
        return orig_finalize_task(task, *args, **kwargs)

    caught_thread_exc: list[BaseException] = []
    monkeypatch.setattr(
        threading, "excepthook", lambda args: caught_thread_exc.append(args.exc_value)
    )
    monkeypatch.setattr(rt2.comfy, "run_workflow", run_two)
    monkeypatch.setattr(rt2, "_finalize_task_locked", flaky_finalize_task)

    r1 = rt2.run_comfyui_workflow({"workflow_id": wf_id})
    assert t1_started.wait(timeout=3.0)
    r2 = rt2.run_comfyui_workflow({"workflow_id": wf_id})
    t1_release.set()

    assert _wait_until(lambda: rt2.tasks[r1["id"]].state == "failed")
    assert _wait_until(lambda: rt2.tasks[r2["id"]].state == "completed")
    assert _wait_until(lambda: not rt2._workflow_worker_active)
    assert ran_ids == [r1["id"], r2["id"]]
    assert any("simulated outer loop crash" in str(e) for e in caught_thread_exc)


def test_host_cancels_sole_task_while_guest_queued_does_not_release_vm(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    host_started = threading.Event()
    guest_started = threading.Event()
    executed: list[str] = []

    def fake_run(task, req):
        executed.append(task.id)
        if len(executed) == 1:
            host_started.set()
            while True:
                task.check()
                time.sleep(0.01)
        guest_started.set()
        return [_record_output(rt, task, req.workflow_id, "guest_only.png")]

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    s_host = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert host_started.wait(timeout=3.0)
    s_guest = rt.run_comfyui_workflow({"workflow_id": wf_id, "skip_auto_release": True})
    assert s_guest["state"] == "queued"

    # Host arms auto-release, then cancels their ONLY host task while guest is queued.
    rt.set_comfyui_auto_release(True)
    rt.cancel_task(s_host["id"])

    assert _wait_until(lambda: rt.tasks[s_host["id"]].state == "cancelled")
    assert guest_started.wait(timeout=3.0)
    assert _wait_until(lambda: rt.tasks[s_guest["id"]].state == "completed")
    assert _wait_until(lambda: not rt._workflow_worker_active)

    ar = rt.workflow_auto_release_status()
    assert ar["enabled"] is False
    assert ar["state"] == "skipped"
    assert ar["message"] == "工作流已取消，已保留当前实例"
    assert rt.release_prepared is False
    assert drive.export_calls == []
    assert drive.unmount_calls == 0
    assert rt.http.post.call_count == 0


def test_summary_scrubs_secrets_before_truncation_and_strips_control_chars(tmp_path):
    rt = _make_runtime(tmp_path)
    wf_custom = _save_custom_prompt_workflow(rt, "wf-sec-trim", "安全截断测试")
    wf_dh = rt.comfy.store.get_workflow("digital-human-longcat")

    # Secret crossing the 28-char boundary in generic workflow prompt: must NOT leak prefix chars.
    secret_co = "co_0123456789abcdefghijSecretTail"
    prompt_cross = "Portrait model using " + secret_co + " end"
    summary_custom = _build_workflow_task_summary(
        wf_custom,
        WorkflowRunRequest(
            workflow_id=wf_custom["id"],
            overrides={"2.text": prompt_cross},
        ),
    )
    assert "co_0" not in summary_custom
    assert secret_co[:6] not in summary_custom
    assert "***" in summary_custom

    # Secret crossing the 24-char boundary in digital_human script_text: must NOT leak prefix chars.
    secret_hf = "hf_BoundarySecretToken987654321"
    script_cross = "欢迎来到今天的直播间，凭据是 " + secret_hf + " 谢谢"
    summary_dh = _build_workflow_task_summary(
        wf_dh,
        WorkflowRunRequest(
            workflow_id="digital-human-longcat",
            overrides={
                "pipeline.audio_source": "tts",
                "pipeline.script_text": script_cross,
            },
            hf_token=secret_hf,
        ),
    )
    assert "hf_B" not in summary_dh
    assert "***" in summary_dh

    # Control characters (C0, DEL, C1) must be stripped and whitespace collapsed.
    ctrl_prompt = "Hello\x00\x07\x1b[31m\x7f\x85\x9bWorld\r\n\tNext"
    summary_ctrl = _build_workflow_task_summary(
        wf_custom,
        WorkflowRunRequest(
            workflow_id=wf_custom["id"],
            overrides={"2.text": ctrl_prompt},
        ),
    )
    assert summary_ctrl == "Hello [31m World Next"
    assert all(
        not (0x00 <= ord(ch) <= 0x1F or 0x7F <= ord(ch) <= 0x9F)
        for ch in summary_ctrl
    )


def test_save_input_fail_closed_and_non_destructive_lru_eviction(tmp_path, monkeypatch):
    chunk_400 = base64.b64encode(b"RIFF" + b"\x00" * 396).decode("ascii")  # 400 bytes
    chunk_200 = base64.b64encode(b"RIFF" + b"\x00" * 196).decode("ascii")  # 200 bytes
    monkeypatch.setattr(comfy_mod, "MAX_TOTAL_INPUT_BYTES", 700)

    # 1) Non-destructive pre-check: protected (400B) + unprotected (200B), new upload (400B)
    #    cannot fit even if 200B is evicted (400 + 400 = 800 > 700), so 200B MUST NOT be deleted!
    protected_ids: set[str] = set()
    store = ColabOneComfyWorkflowStore(
        tmp_path / "non_destructive",
        protected_inputs_provider=lambda: set(protected_ids),
    )
    p_file = store.save_input("prot.wav", chunk_400)
    u_file = store.save_input("unprot.wav", chunk_200)
    protected_ids.add(p_file["id"])

    with pytest.raises(ValueError, match="512 MB 上限"):
        store.save_input("too_big.wav", chunk_400)
    assert (store.inputs_dir / f"{p_file['id']}.wav").is_file()
    assert (store.inputs_dir / f"{u_file['id']}.wav").is_file()
    assert u_file["id"] in store.inputs_index

    # 2) Fail-closed protection: if protected_inputs_provider raises, NOTHING may be evicted.
    def broken_provider():
        raise RuntimeError("provider failure")

    store.protected_inputs_provider = broken_provider
    with pytest.raises(ValueError, match="512 MB 上限"):
        store.save_input("fail_closed.wav", chunk_200)
    assert (store.inputs_dir / f"{p_file['id']}.wav").is_file()
    assert (store.inputs_dir / f"{u_file['id']}.wav").is_file()


def test_delete_workflow_protected_while_running_or_queued_and_deleted_wf_error(
    tmp_path, monkeypatch
):
    rt = _make_runtime(tmp_path)
    wf1 = _save_custom_prompt_workflow(rt, "wf-prot-run", "运行中模板")
    wf2 = _save_custom_prompt_workflow(rt, "wf-prot-queue", "排队中模板")

    first_started = threading.Event()
    release_first = threading.Event()
    calls = 0

    def fake_run(task, req):
        nonlocal calls
        calls += 1
        if calls == 1:
            first_started.set()
            assert release_first.wait(timeout=4.0)
        return []

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    app = create_colabone_app(rt, TOKEN, background=False)
    with TestClient(app) as client:
        s1 = rt.run_comfyui_workflow({"workflow_id": wf1["id"]})
        assert first_started.wait(timeout=3.0)
        s2 = rt.run_comfyui_workflow({"workflow_id": wf2["id"]})

        # Deleting either the running workflow or the queued workflow must return HTTP 409!
        del_run = client.delete(f"/api/v1/comfyui/workflows/{wf1['id']}", headers=AUTH)
        assert del_run.status_code == 409
        assert "正在运行或排队中" in del_run.json()["detail"]

        del_q = client.delete(f"/api/v1/comfyui/workflows/{wf2['id']}", headers=AUTH)
        assert del_q.status_code == 409
        assert "正在运行或排队中" in del_q.json()["detail"]

        release_first.set()
        assert _wait_until(lambda: rt.tasks[s1["id"]].state == "completed")
        assert _wait_until(lambda: rt.tasks[s2["id"]].state == "completed")

        # Fail-closed check when protected_workflows_provider raises.
        orig_provider = rt.comfy.store.protected_workflows_provider
        rt.comfy.store.protected_workflows_provider = lambda: (_ for _ in ()).throw(
            RuntimeError("provider down")
        )
        try:
            del_err = client.delete(
                f"/api/v1/comfyui/workflows/{wf1['id']}", headers=AUTH
            )
            assert del_err.status_code == 409
        finally:
            rt.comfy.store.protected_workflows_provider = orig_provider

        # Once idle, both custom workflows can be deleted cleanly.
        assert (
            client.delete(
                f"/api/v1/comfyui/workflows/{wf1['id']}", headers=AUTH
            ).status_code
            == 200
        )
        assert (
            client.delete(
                f"/api/v1/comfyui/workflows/{wf2['id']}", headers=AUTH
            ).status_code
            == 200
        )

    # Direct comfy.run_workflow on a deleted workflow raises RuntimeError (not raw KeyError).
    rt_raw = _make_runtime(tmp_path / "missing_wf")
    with pytest.raises(RuntimeError, match="工作流已被删除或不存在"):
        rt_raw.comfy.run_workflow(
            Mock(), WorkflowRunRequest(workflow_id="wf-already-deleted")
        )


def test_batch_drive_export_respects_quiescing_and_stopping(tmp_path, monkeypatch):
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    first_export_started = threading.Event()
    allow_first_export = threading.Event()
    orig_export = drive.export_output_file

    def slow_export(*args, **kwargs):
        if len(drive.export_calls) == 0:
            first_export_started.set()
            assert allow_first_export.wait(timeout=4.0)
        return orig_export(*args, **kwargs)

    def produce_three(task, req):
        return [
            _record_output(rt, task, req.workflow_id, "q1.png"),
            _record_output(rt, task, req.workflow_id, "q2.png"),
            _record_output(rt, task, req.workflow_id, "q3.png"),
        ]

    monkeypatch.setattr(drive, "export_output_file", slow_export)
    monkeypatch.setattr(rt.comfy, "run_workflow", produce_three)

    s1 = rt.run_comfyui_workflow(
        {"workflow_id": wf_id, "auto_release_after_sync": True}
    )
    assert first_export_started.wait(timeout=3.0)

    # Trigger manual prepare_release(auto=False) while export #1 is in flight:
    # must abort remaining exports promptly without stalling!
    release_res: list[dict] = []

    def run_release():
        release_res.append(rt.prepare_release(auto=False))

    rel_thread = threading.Thread(target=run_release, daemon=True)
    rel_thread.start()
    assert _wait_until(lambda: rt.quiescing)
    allow_first_export.set()
    rel_thread.join(timeout=3.0)
    assert not rel_thread.is_alive()
    assert release_res == [{"ok": True}]
    assert len(drive.export_calls) == 1
    assert rt.tasks[s1["id"]].state == "cancelled"

    # Also verify self.stopping immediately aborts _export_outputs_for_auto_release.
    rt2 = _make_runtime(tmp_path / "stopping_export", FakeDrive(connected=True))
    rt2.set_comfyui_auto_release(True)
    rt2.stopping.set()
    outcome = rt2._export_outputs_for_auto_release(
        None, [{"id": "a" * 32, "filename": "x.png"}], set(), []
    )
    assert outcome == "cancelled"


def test_scoped_clear_workflow_queue_and_export_preserves_task_id(
    tmp_path, monkeypatch
):
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]
    first_started = threading.Event()
    release_first = threading.Event()
    executed: list[str] = []

    def fake_run(task, req):
        executed.append(task.id)
        if len(executed) == 1:
            first_started.set()
            assert release_first.wait(timeout=4.0)
        return [_record_output(rt, task, req.workflow_id, f"scoped_{len(executed)}.png")]

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    app = create_colabone_app(rt, TOKEN, background=False)
    with TestClient(app) as client:
        s1 = rt.run_comfyui_workflow({"workflow_id": wf_id})
        assert first_started.wait(timeout=3.0)
        s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})
        s3 = rt.run_comfyui_workflow({"workflow_id": wf_id})
        s4 = rt.run_comfyui_workflow({"workflow_id": wf_id})

        # Explicit empty list cancels nothing.
        r_empty = client.post(
            "/api/v1/comfyui/queue/clear", json={"task_ids": []}, headers=AUTH
        )
        assert r_empty.status_code == 200
        assert r_empty.json() == {"ok": True, "cancelled_ids": []}
        assert rt.status()["comfyui"]["workflow_queue_pending"] == 3

        # Invalid task_id or >32 IDs rejected with 400.
        assert (
            client.post(
                "/api/v1/comfyui/queue/clear",
                json={"task_ids": ["not-a-32-hex-id"]},
                headers=AUTH,
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/v1/comfyui/queue/clear",
                json={"task_ids": [f"{i:032x}" for i in range(33)]},
                headers=AUTH,
            ).status_code
            == 400
        )

        # Scoped clear targeting running s1 + queued s3 must ONLY cancel queued s3, preserving s2 and s4 in order!
        r_scoped = client.post(
            "/api/v1/comfyui/queue/clear",
            json={"task_ids": [s1["id"], s3["id"]]},
            headers=AUTH,
        )
        assert r_scoped.status_code == 200, r_scoped.text
        assert r_scoped.json() == {"ok": True, "cancelled_ids": [s3["id"]]}

        st = client.get("/api/v1/status", headers=AUTH).json()
        by_id = {t["id"]: t for t in st["tasks"]}
        assert by_id[s1["id"]]["state"] == "running"
        assert by_id[s2["id"]]["state"] == "queued"
        assert by_id[s2["id"]]["queue_position"] == 1
        assert by_id[s3["id"]]["state"] == "cancelled"
        assert by_id[s4["id"]]["state"] == "queued"
        assert by_id[s4["id"]]["queue_position"] == 2
        assert st["comfyui"]["workflow_queue_pending"] == 2
        assert (
            sum(1 for t in st["tasks"] if t["state"] == "queued")
            == st["comfyui"]["workflow_queue_pending"]
        )

        # Empty JSON object {} clears all remaining queued items while leaving running s1 intact.
        r_all = client.post("/api/v1/comfyui/queue/clear", json={}, headers=AUTH)
        assert r_all.status_code == 200
        assert r_all.json() == {"ok": True, "cancelled_ids": [s2["id"], s4["id"]]}
        assert rt.tasks[s1["id"]].state == "running"

        release_first.set()
        assert _wait_until(lambda: rt.tasks[s1["id"]].state == "completed")
        assert executed == [s1["id"]]

        # Verify export_comfy_output_to_drive preserves originating task_id.
        saved_out = rt.comfy.store.list_outputs()[0]
        assert saved_out["task_id"] == s1["id"]
        exp_resp = client.post(
            f"/api/v1/comfyui/outputs/{saved_out['id']}/export-drive", headers=AUTH
        )
        assert exp_resp.status_code == 200, exp_resp.text
        assert exp_resp.json()["task_id"] == s1["id"]


def test_worker_normal_exit_never_clobbers_successor_worker_or_spawns_concurrent_workers(
    tmp_path, monkeypatch
):
    rt = _make_runtime(tmp_path)
    wf_id = "digital-human-longcat"
    wav_b64 = base64.b64encode(b"RIFF" + b"\x00" * 64).decode("ascii")
    in1 = rt.comfy.store.save_input("w1.wav", wav_b64)
    in2 = rt.comfy.store.save_input("w2.wav", wav_b64)

    # Wrap rt.lock so that right after Worker #1 releases self.lock after normal exit
    # (having set _workflow_worker_active = False), we pause Worker #1 right before its
    # `finally:` block, start successor Worker #2 + enqueue task #3, and then let Worker #1
    # run `finally:` to prove it neither clobbers Worker #2 state nor spawns Worker #3.
    real_lock = rt.lock
    worker1_tid: list[int] = []
    worker1_paused = threading.Event()
    resume_worker1 = threading.Event()
    pause_armed = False

    class _RaceLockProxy:
        def __enter__(self):
            return real_lock.__enter__()

        def __exit__(self, exc_type, exc_val, exc_tb):
            should_pause = (
                pause_armed
                and worker1_tid
                and threading.get_ident() == worker1_tid[0]
                and not rt._workflow_worker_active
                and not worker1_paused.is_set()
            )
            res = real_lock.__exit__(exc_type, exc_val, exc_tb)
            if should_pause:
                worker1_paused.set()
                resume_worker1.wait(timeout=4.0)
            return res

    rt.lock = _RaceLockProxy()

    active_count = 0
    max_concurrent = 0
    count_lock = threading.Lock()
    executed: list[str] = []
    t2_started = threading.Event()
    release_t2 = threading.Event()

    def fake_run(task, req):
        nonlocal active_count, max_concurrent, pause_armed
        with count_lock:
            active_count += 1
            max_concurrent = max(max_concurrent, active_count)
            idx = len(executed) + 1
            executed.append(task.id)
        try:
            if idx == 1:
                worker1_tid.append(threading.get_ident())
                pause_armed = True
            elif idx == 2:
                t2_started.set()
                assert release_t2.wait(timeout=4.0)
            return []
        finally:
            with count_lock:
                active_count -= 1

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    # Start task #1 on Worker #1 and wait until Worker #1 exits `with self.lock:` right before `finally:`.
    s1 = rt.run_comfyui_workflow(
        {
            "workflow_id": wf_id,
            "inputs": {"2.audio": in1["id"]},
            "overrides": {"pipeline.audio_source": "audio"},
        }
    )
    assert worker1_paused.wait(timeout=3.0)
    assert rt.tasks[s1["id"]].state == "completed"

    # While Worker #1 is paused right before `finally:`, submit task #2 (starts successor Worker #2)
    # and task #3 (enqueued behind Worker #2).
    s2 = rt.run_comfyui_workflow(
        {
            "workflow_id": wf_id,
            "inputs": {"2.audio": in2["id"]},
            "overrides": {"pipeline.audio_source": "audio"},
        }
    )
    assert t2_started.wait(timeout=3.0)
    s3 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert rt.tasks[s3["id"]].state == "queued"

    # Now let Worker #1 execute its `finally:` block while Worker #2 is actively running and #3 is queued.
    resume_worker1.set()
    time.sleep(0.15)

    # Worker #1's `finally:` must NOT have clobbered Worker #2's active flag/inputs or started Worker #3!
    with rt.lock:
        assert rt._workflow_worker_active is True
        assert rt._active_workflow_task_id == s2["id"]
        assert in2["id"] in rt._active_workflow_input_ids
    assert rt.tasks[s3["id"]].state == "queued"
    assert max_concurrent == 1

    # Release task #2; Worker #2 drains task #3 serially.
    release_t2.set()
    assert _wait_until(lambda: rt.tasks[s3["id"]].state == "completed")
    assert executed == [s1["id"], s2["id"], s3["id"]]
    assert max_concurrent == 1
    with rt.lock:
        assert rt._workflow_worker_active is False
        assert rt._active_workflow_task_id == ""
        assert rt._active_workflow_input_ids == set()


def test_connected_drive_auto_exports_host_outputs_and_isolates_guests(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    def run_host_and_guest(task, req):
        name = "guest_private.png" if task.guest_share else "host_auto.png"
        return [_record_output(rt, task, req.workflow_id, name)]

    monkeypatch.setattr(rt.comfy, "run_workflow", run_host_and_guest)

    # 1) Host task WITHOUT auto_release armed must auto-export to Google Drive
    #    and persist drive_exported metadata into the store and JSON file.
    s_host = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert _wait_until(lambda: rt.tasks[s_host["id"]].state == "completed")
    assert _wait_until(
        lambda: len(drive.export_calls) == 1
        and drive.export_calls[0]["filename"] == "host_auto.png"
    )
    host_oid = drive.export_calls[0]["output_id"]
    assert _wait_until(
        lambda: bool(rt.comfy.store.outputs.get(host_oid, {}).get("drive_exported"))
    )
    stored = rt.comfy.store.outputs[host_oid]
    assert stored["drive_exported"] is True
    assert stored["drive_path"] == "My Drive/ColabOne_Drive/outputs/host_auto.png"
    assert stored["drive_folder"] == "ColabOne_Drive/outputs"
    assert stored["drive_file_id"].startswith("gdrive-id-")
    assert "drive.google.com/file/d/" in stored["drive_web_view_link"]
    meta_on_disk = json.loads(
        (rt.comfy.store.outputs_dir / f"{host_oid}.json").read_text(encoding="utf-8")
    )
    assert meta_on_disk["drive_exported"] is True
    assert meta_on_disk["drive_path"] == stored["drive_path"]

    # 2) Guest share run (skip_auto_release=True) must NOT auto-export to host Drive.
    s_guest = rt.run_comfyui_workflow({"workflow_id": wf_id, "skip_auto_release": True})
    assert _wait_until(lambda: rt.tasks[s_guest["id"]].state == "completed")
    time.sleep(0.1)
    assert len(drive.export_calls) == 1
    guest_outputs = [
        o for o in rt.comfy.store.list_outputs() if o["filename"] == "guest_private.png"
    ]
    assert len(guest_outputs) == 1
    assert guest_outputs[0]["drive_exported"] is False

    # 3) Transient auto-export failure must NOT fail the workflow task or poison auto_release,
    #    and manual retry succeeds afterwards.
    drive.fail_export = True
    s_fail_exp = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert _wait_until(lambda: rt.tasks[s_fail_exp["id"]].state == "completed")
    assert _wait_until(lambda: not rt._auto_export_active)
    assert rt.workflow_auto_release_status()["state"] == "idle"
    retry_candidates = [
        o
        for o in rt.comfy.store.list_outputs()
        if o["filename"] == "host_auto.png" and o["id"] != host_oid
    ]
    assert len(retry_candidates) == 1
    assert retry_candidates[0]["drive_exported"] is False

    drive.fail_export = False
    retry_res = rt.export_comfy_output_to_drive(retry_candidates[0]["id"])
    assert retry_res["ok"] is True
    assert rt.comfy.store.outputs[retry_candidates[0]["id"]]["drive_exported"] is True


def test_mid_batch_arming_reuses_already_auto_exported_output_without_duplicate(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    t1_started = threading.Event()
    t1_release = threading.Event()
    t2_started = threading.Event()
    t2_release = threading.Event()
    call_num = 0

    def fake_run(task, req):
        nonlocal call_num
        call_num += 1
        idx = call_num
        if idx == 1:
            t1_started.set()
            assert t1_release.wait(timeout=4.0)
        elif idx == 2:
            t2_started.set()
            assert t2_release.wait(timeout=4.0)
        return [_record_output(rt, task, req.workflow_id, f"reuse_{idx}.png")]

    monkeypatch.setattr(rt.comfy, "run_workflow", fake_run)

    s1 = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert t1_started.wait(timeout=3.0)
    s2 = rt.run_comfyui_workflow({"workflow_id": wf_id})

    # Task 1 completes while Drive is connected and auto-release is OFF:
    # reuse_1.png is auto-exported immediately.
    t1_release.set()
    assert _wait_until(lambda: rt.tasks[s1["id"]].state == "completed")
    assert t2_started.wait(timeout=3.0)
    assert _wait_until(
        lambda: len(drive.export_calls) == 1
        and drive.export_calls[0]["filename"] == "reuse_1.png"
        and rt.comfy.store.outputs[drive.export_calls[0]["output_id"]]["drive_exported"]
    )

    # Now arm auto-release during task 2: reuse_1.png must NOT be uploaded twice,
    # yet both reuse_1.png and reuse_2.png are recorded in auto_release.exported.
    rt.set_comfyui_auto_release(True)
    t2_release.set()
    assert _wait_until(lambda: rt.tasks[s2["id"]].state == "completed")
    assert _wait_until(lambda: rt.workflow_auto_release_status()["state"] == "released")
    ar = rt.workflow_auto_release_status()
    assert {e["filename"] for e in ar["exported"]} == {"reuse_1.png", "reuse_2.png"}
    assert [e["filename"] for e in drive.export_calls] == ["reuse_1.png", "reuse_2.png"]


def test_auto_drive_export_delays_idle_release_and_coordinates_with_prepare_release(
    tmp_path, monkeypatch
):
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    rt.idle_minutes = 1
    rt._auto_export_release_wait_seconds = 0.2
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    first_export_started = threading.Event()
    release_first_export = threading.Event()
    orig_export = drive.export_output_file

    def gated_export(*args, **kwargs):
        if kwargs.get("filename") == "slow_1.png":
            first_export_started.set()
            assert release_first_export.wait(timeout=5.0)
        return orig_export(*args, **kwargs)

    monkeypatch.setattr(drive, "export_output_file", gated_export)

    def produce_two(task, req):
        return [
            _record_output(rt, task, req.workflow_id, "slow_1.png"),
            _record_output(rt, task, req.workflow_id, "slow_2.png"),
        ]

    monkeypatch.setattr(rt.comfy, "run_workflow", produce_two)

    snap = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert _wait_until(lambda: rt.tasks[snap["id"]].state == "completed")
    assert first_export_started.wait(timeout=3.0)

    # 1) While background auto-export is running/queued, GPU busy() stays False
    #    (does not block new tasks), yet idle_status stays "active" and
    #    claim_auto_release refuses to release!
    assert rt.busy() is False
    far_future = time.time() + 3600.0
    assert rt.idle_status(now=far_future)["phase"] == "active"
    assert rt.claim_auto_release(now=far_future) is False
    assert rt.quiescing is False

    # 2) Manual prepare_release(auto=False) times out cleanly when uploads are still active,
    #    keeps Drive mounted, rolls back quiescing, and preserves remaining queued items!
    with pytest.raises(RuntimeError, match="作品正在同步至 Google 云盘"):
        rt.prepare_release(auto=False)
    assert rt.quiescing is False
    assert rt.release_prepared is False
    assert drive.unmount_calls == 0

    # 3) Once upload #1 completes, queued upload #2 also completes cleanly, idle leaves "active",
    #    and manual prepare_release(auto=False) succeeds!
    release_first_export.set()
    assert _wait_until(lambda: not rt._has_active_auto_drive_exports())
    assert [e["filename"] for e in drive.export_calls] == ["slow_1.png", "slow_2.png"]
    assert rt.idle_status(now=far_future)["phase"] == "countdown"
    assert rt.prepare_release(auto=False) == {"ok": True}
    assert drive.unmount_calls == 1

    # 4) Auto/forced prepare_release(auto=True) waits up to its bounded window, cancels remaining
    #    queued items if stalled, and completes release without hanging.
    drive2 = FakeDrive(connected=True)
    rt2 = _make_runtime(tmp_path / "auto_cancel", drive2)
    rt2._auto_export_release_wait_seconds = 0.15
    stalled_started = threading.Event()
    unblock_stalled = threading.Event()
    orig_export2 = drive2.export_output_file
    attempted_exports: list[str] = []

    def stalled_export(*args, **kwargs):
        fname = str(kwargs.get("filename") or "")
        attempted_exports.append(fname)
        if fname == "stall_1.png":
            stalled_started.set()
            unblock_stalled.wait(timeout=5.0)
        return orig_export2(*args, **kwargs)

    monkeypatch.setattr(drive2, "export_output_file", stalled_export)
    monkeypatch.setattr(
        rt2.comfy,
        "run_workflow",
        lambda task, req: [
            _record_output(rt2, task, req.workflow_id, "stall_1.png"),
            _record_output(rt2, task, req.workflow_id, "stall_2.png"),
        ],
    )
    snap2 = rt2.run_comfyui_workflow({"workflow_id": wf_id})
    assert _wait_until(lambda: rt2.tasks[snap2["id"]].state == "completed")
    assert stalled_started.wait(timeout=3.0)
    try:
        assert rt2.prepare_release(auto=True) == {"ok": True}
        assert drive2.unmount_calls == 1
        assert rt2._auto_export_cancel.is_set()
    finally:
        unblock_stalled.set()
        assert _wait_until(lambda: not rt2._has_active_auto_drive_exports())
    assert attempted_exports == ["stall_1.png"]


def test_queued_legacy_host_output_still_auto_exports_while_guest_task_runs(
    tmp_path, monkeypatch
):
    """A host output saved without task_id must not be falsely skipped as a guest
    output if a guest task becomes _active_workflow_task_id while it waits in the
    background auto-export queue."""
    drive = FakeDrive(connected=True)
    rt = _make_runtime(tmp_path, drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    first_started = threading.Event()
    release_first = threading.Event()
    guest_started = threading.Event()
    release_guest = threading.Event()
    orig_export = drive.export_output_file

    def gated_export(*args, **kwargs):
        if kwargs.get("filename") == "host_legacy_1.png":
            first_started.set()
            assert release_first.wait(timeout=5.0)
        return orig_export(*args, **kwargs)

    monkeypatch.setattr(drive, "export_output_file", gated_export)

    def run_wf(task, req):
        if task.guest_share:
            guest_started.set()
            assert release_guest.wait(timeout=5.0)
            # Legacy guest save without task_id must STILL be isolated!
            rec_g = rt.comfy.store.save_output(
                raw=PNG_BYTES,
                workflow_id=req.workflow_id,
                workflow_name="Guest WF",
                filename="guest_legacy.png",
                elapsed=1.0,
                prompt_id="pg",
            )
            with task.lock:
                task.outputs.append(rec_g)
            return [rec_g]
        r1 = rt.comfy.store.save_output(
            raw=PNG_BYTES,
            workflow_id=req.workflow_id,
            workflow_name="Host WF",
            filename="host_legacy_1.png",
            elapsed=1.0,
            prompt_id="ph1",
        )
        r2 = rt.comfy.store.save_output(
            raw=PNG_BYTES,
            workflow_id=req.workflow_id,
            workflow_name="Host WF",
            filename="host_legacy_2.png",
            elapsed=1.0,
            prompt_id="ph2",
        )
        with task.lock:
            task.outputs.extend([r1, r2])
        return [r1, r2]

    monkeypatch.setattr(rt.comfy, "run_workflow", run_wf)

    s_host = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert _wait_until(lambda: rt.tasks[s_host["id"]].state == "completed")
    assert first_started.wait(timeout=3.0)

    # Start a guest task while host_legacy_2.png is still queued behind host_legacy_1.png!
    s_guest = rt.run_comfyui_workflow({"workflow_id": wf_id, "skip_auto_release": True})
    assert guest_started.wait(timeout=3.0)

    # Release host_legacy_1.png while guest task is active; host_legacy_2.png MUST export!
    release_first.set()
    assert _wait_until(lambda: not rt._has_active_auto_drive_exports())
    release_guest.set()
    assert _wait_until(lambda: rt.tasks[s_guest["id"]].state == "completed")
    time.sleep(0.05)

    assert [e["filename"] for e in drive.export_calls] == [
        "host_legacy_1.png",
        "host_legacy_2.png",
    ]

