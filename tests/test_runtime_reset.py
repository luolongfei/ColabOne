"""Offline tests for in-place GPU instance reset preview and execution."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from server.app import create_colabone_app
from server.runtime import ColabOneConflictError, ColabOneRuntime, ColabOneTask

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "catalog"
TOKEN = "colabone-reset-test-token-0123456789abcdef"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _seed_output(runtime: ColabOneRuntime, output_id: str, *, drive_exported: bool) -> Path:
    out_dir = runtime.comfy.store.outputs_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    asset = out_dir / f"{output_id}.png"
    raw = b"\x89PNG\r\n\x1a\n" + b"0" * 1024
    asset.write_bytes(raw)
    meta = {
        "id": output_id,
        "workflow_id": "wf_test",
        "workflow_name": "测试工作流",
        "kind": "image",
        "filename": f"{output_id}.png",
        "extension": "png",
        "mime": "image/png",
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "created_at": 1700000000.0,
        "elapsed": 1.2,
        "drive_exported": drive_exported,
        "drive_file_id": "drive-file-123" if drive_exported else "",
    }
    (out_dir / f"{output_id}.json").write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8"
    )
    runtime.comfy.store.reload_from_disk()
    return asset


def test_reset_preview_reports_vram_disk_models_and_unsaved_outputs(tmp_path, monkeypatch):
    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    monkeypatch.setattr(
        rt,
        "gpu_info",
        lambda: {"name": "NVIDIA H100 80GB HBM3", "total_mib": 81559, "used_mib": 42000},
    )

    first_model_id = next(iter(rt.models))
    model_dir = rt.models_dir / first_model_id
    model_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / "model.gguf").write_bytes(b"a" * 4096)
    (rt.root / "drafters" / "dflash2").mkdir(parents=True, exist_ok=True)
    (rt.root / "drafters" / "dflash2" / "weights.bin").write_bytes(b"b" * 2048)
    (rt.root / "engine" / "strata-prep" / first_model_id).mkdir(parents=True, exist_ok=True)
    (rt.root / "engine" / "strata-prep" / first_model_id / "trunk40.gguf").write_bytes(b"c" * 8192)
    (rt.root / "comfyui-models" / "checkpoints").mkdir(parents=True, exist_ok=True)
    (rt.root / "comfyui-models" / "checkpoints" / "demo.safetensors").write_bytes(b"d" * 3072)

    rt.loaded = first_model_id
    _seed_output(rt, "1" * 32, drive_exported=True)
    _seed_output(rt, "2" * 32, drive_exported=False)

    app = create_colabone_app(rt, TOKEN, background=False)
    client = TestClient(app)

    assert client.get("/api/v1/reset/preview").status_code == 401

    status_resp = client.get("/api/v1/status", headers=AUTH)
    assert status_resp.status_code == 200
    assert "runtime_reset" in status_resp.json()["capabilities"]

    resp = client.get("/api/v1/reset/preview", headers=AUTH)
    assert resp.status_code == 200
    data = resp.json()
    assert data["runtime_id"] == rt.runtime_id
    assert data["gpu"]["used_mib"] == 42000
    assert data["loaded_model"] == first_model_id
    assert data["active_engine"] == "llama"
    assert data["downloaded_models_bytes"] >= 4096
    assert data["reclaimable_disk_bytes"] >= (4096 + 2048 + 8192 + 3072)
    assert data["outputs_count"] == 2
    assert data["unsaved_outputs_count"] == 1
    assert data["outputs_bytes"] > 0
    assert data["unsaved_outputs_bytes"] > 0


def test_reset_instance_deep_cleans_and_preserves_control_and_drive_without_tombstones(
    tmp_path, monkeypatch
):
    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    vram_state = {"used_mib": 39000}
    monkeypatch.setattr(
        rt,
        "gpu_info",
        lambda: {
            "name": "NVIDIA A100-SXM4-80GB",
            "total_mib": 81920,
            "used_mib": vram_state["used_mib"],
        },
    )

    stopped = {"public_api": 0, "live": 0, "comfy": 0, "engine": 0}
    monkeypatch.setattr(
        rt.public_api, "stop", lambda: stopped.__setitem__("public_api", stopped["public_api"] + 1)
    )
    monkeypatch.setattr(
        rt.live, "stop", lambda: stopped.__setitem__("live", stopped["live"] + 1)
    )
    monkeypatch.setattr(
        rt.comfy, "stop_server", lambda: stopped.__setitem__("comfy", stopped["comfy"] + 1)
    )

    def _fake_stop_engine():
        stopped["engine"] += 1
        rt.proc = None
        rt.loaded = None
        rt.active_options = {}
        rt.active_llm_engine = {}
        vram_state["used_mib"] = 0

    monkeypatch.setattr(rt, "_stop_engine", _fake_stop_engine)

    # Create heavy model, engine, venv, and cache directories.
    first_model_id = next(iter(rt.models))
    (rt.models_dir / first_model_id).mkdir(parents=True, exist_ok=True)
    (rt.models_dir / first_model_id / "weights.gguf").write_bytes(b"m" * 4096)
    (rt.root / "drafters" / "dflash").mkdir(parents=True, exist_ok=True)
    (rt.root / "drafters" / "dflash" / "draft.bin").write_bytes(b"d" * 1024)
    (rt.root / "engine" / "strata-prep" / first_model_id).mkdir(parents=True, exist_ok=True)
    (rt.root / "engine" / "strata-prep" / first_model_id / "trunk40.gguf").write_bytes(b"e" * 2048)
    (rt.root / "engine" / "b13132").mkdir(parents=True, exist_ok=True)
    (rt.root / "engine" / "b13132" / "llama-server").write_bytes(b"bin")
    (rt.root / "comfyui" / "custom_nodes").mkdir(parents=True, exist_ok=True)
    (rt.root / "comfyui" / "main.py").write_text("print('ok')", encoding="utf-8")
    (rt.root / "comfyui-packs" / "p1").mkdir(parents=True, exist_ok=True)
    (rt.root / "comfyui-packs" / "p1" / "node.py").write_text("x=1", encoding="utf-8")
    (rt.root / "comfyui-pack-demo.log").write_text("pack log\n", encoding="utf-8")
    (rt.root / "comfyui-models" / "checkpoints").mkdir(parents=True, exist_ok=True)
    (rt.root / "comfyui-models" / "checkpoints" / "a.safetensors").write_bytes(b"s" * 2048)
    (rt.root / "wheel-cache").mkdir(parents=True, exist_ok=True)
    (rt.root / "wheel-cache" / "sage.whl").write_bytes(b"w" * 512)
    (rt.root / "tts-engines" / "_hf_cache" / "models--demo").mkdir(parents=True, exist_ok=True)
    (rt.root / "tts-engines" / "_hf_cache" / "models--demo" / "w.bin").write_bytes(b"t" * 1024)
    (rt.root / "avatar_native" / "weights" / "seedvr2").mkdir(parents=True, exist_ok=True)
    (rt.root / "avatar_native" / "weights" / "seedvr2" / "m.bin").write_bytes(b"v" * 1024)
    (rt.root / "anime-sfx" / "venvs" / "foley").mkdir(parents=True, exist_ok=True)
    (rt.root / "anime-sfx" / "venvs" / "foley" / "pyvenv.cfg").write_text("home=/usr", encoding="utf-8")
    (rt.root / "cache" / "audio-extract" / "models").mkdir(parents=True, exist_ok=True)
    (rt.root / "cache" / "audio-extract" / "models" / "sep.bin").write_bytes(b"a" * 512)
    (rt.root / "live-envs" / "avatar_mini").mkdir(parents=True, exist_ok=True)
    (rt.root / "live-envs" / "avatar_mini" / "pyvenv.cfg").write_text("home=/usr", encoding="utf-8")

    # Symlink outside root must never have its target deleted.
    outside_dir = tmp_path / "outside_safe"
    outside_dir.mkdir()
    outside_file = outside_dir / "keep_me.txt"
    outside_file.write_text("do not delete", encoding="utf-8")
    os.symlink(outside_dir, rt.root / "models" / "sneaky_link")

    # Preserved control, Drive auth, workspace metadata, and avatar manifests.
    (rt.root / ".rclone.conf").write_text("[colabone_gdrive]\n", encoding="utf-8")
    (rt.root / "location.json").write_text('{"country":"US"}', encoding="utf-8")
    (rt.root / "models.json").write_text("[]", encoding="utf-8")
    (rt.root / "workflows" / "custom1.json").write_text('{"id":"custom1"}', encoding="utf-8")
    (rt.root / "live-avatars" / "av1").mkdir(parents=True, exist_ok=True)
    (rt.root / "live-avatars" / "av1" / "manifest.json").write_text('{"id":"av1"}', encoding="utf-8")
    (rt.root / "live-avatars" / "av1" / ".trt_cache").mkdir(parents=True, exist_ok=True)
    (rt.root / "live-avatars" / "av1" / ".trt_cache" / "plan.trt").write_bytes(b"trt")
    (rt.root / "live-driving-motions" / "m1").mkdir(parents=True, exist_ok=True)
    (rt.root / "live-driving-motions" / "m1" / "clip.mp4").write_bytes(b"mp4")

    # Outputs + armed auto-release + active task.
    out_id_1 = "a" * 32
    out_id_2 = "b" * 32
    _seed_output(rt, out_id_1, drive_exported=True)
    _seed_output(rt, out_id_2, drive_exported=False)
    rt._mark_dirty("comfy_output:" + out_id_2)

    rt.loaded = first_model_id
    rt._workflow_auto_release["enabled"] = True
    rt._workflow_auto_release["state"] = "armed"
    rt._pending_workflow_auto_release = True
    running_task = ColabOneTask("download", first_model_id)
    running_task.cancel_hook = lambda: setattr(running_task, "state", "cancelled")
    rt.tasks[running_task.id] = running_task

    app = create_colabone_app(rt, TOKEN, background=False)
    client = TestClient(app)

    resp = client.post("/api/v1/reset", headers=AUTH, json={"keep_outputs": False})
    assert resp.status_code == 200
    result = resp.json()

    assert result["ok"] is True
    assert result["keep_outputs"] is False
    assert result["cleared_outputs_count"] == 2
    assert result["vram_before_mib"] == 39000
    assert result["vram_after_mib"] == 0
    assert result["vram_freed_mib"] == 39000
    assert result["disk_freed_bytes"] > 0
    assert "llm_models" in result["cleaned_categories"]
    assert "llm_engines" in result["cleaned_categories"]
    assert "comfyui_engine" in result["cleaned_categories"]
    assert "comfyui_outputs" in result["cleaned_categories"]

    # Subsystems stopped, auto-release disarmed, in-memory state cleared.
    assert stopped["public_api"] >= 1
    assert stopped["live"] >= 1
    assert stopped["comfy"] >= 1
    assert stopped["engine"] >= 1
    assert rt.loaded is None
    assert rt.tasks == {}
    assert rt._workflow_auto_release["enabled"] is False
    assert rt._pending_workflow_auto_release is False

    # Heavy directories wiped, safe empty dirs recreated.
    assert rt.models_dir.is_dir() and list(rt.models_dir.iterdir()) == []
    assert not (rt.root / "drafters").exists()
    assert not (rt.root / "engine").exists()
    assert not (rt.root / "comfyui").exists()
    assert not (rt.root / "comfyui-packs").exists()
    assert not (rt.root / "comfyui-pack-demo.log").exists()
    assert not (rt.root / "wheel-cache").exists()
    assert not (rt.root / "tts-engines").exists()
    assert not (rt.root / "avatar_native").exists()
    assert not (rt.root / "anime-sfx").exists()
    assert not (rt.root / "cache").exists()
    assert not (rt.root / "live-envs").exists()
    assert not (rt.root / "live-avatars" / "av1" / ".trt_cache").exists()

    # Symlink target outside root MUST remain untouched!
    assert outside_file.read_text(encoding="utf-8") == "do not delete"

    # Preserved metadata & Drive auth remain intact.
    assert (rt.root / ".rclone.conf").is_file()
    assert (rt.root / "location.json").is_file()
    assert (rt.root / "models.json").is_file()
    assert (rt.root / "workflows" / "custom1.json").is_file()
    assert (rt.root / "live-avatars" / "av1" / "manifest.json").is_file()
    assert (rt.root / "live-driving-motions" / "m1" / "clip.mp4").is_file()

    # Outputs cleared WITHOUT generating Drive .trash tombstones or dirty output keys!
    assert rt.comfy.store.list_outputs() == []
    assert not (rt.comfy.store.outputs_dir / ".trash").exists()
    assert not any(k.startswith("comfy_output:") for k in rt._dirty_seq)


def test_reset_instance_keep_outputs_true_preserves_vm_outputs(tmp_path, monkeypatch):
    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    monkeypatch.setattr(
        rt,
        "gpu_info",
        lambda: {"name": "Tesla T4", "total_mib": 15360, "used_mib": 0},
    )
    first_model_id = next(iter(rt.models))
    (rt.models_dir / first_model_id).mkdir(parents=True, exist_ok=True)
    (rt.models_dir / first_model_id / "model.gguf").write_bytes(b"x" * 2048)

    out_asset = _seed_output(rt, "c" * 32, drive_exported=False)
    app = create_colabone_app(rt, TOKEN, background=False)
    client = TestClient(app)

    resp = client.post("/api/v1/reset", headers=AUTH, json={"keep_outputs": True})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["keep_outputs"] is True
    assert body["cleared_outputs_count"] == 0
    assert list(rt.models_dir.iterdir()) == []
    assert out_asset.is_file()
    assert len(rt.comfy.store.list_outputs()) == 1


def test_reset_blocks_concurrent_operations_while_service_health_stays_ok(
    tmp_path, monkeypatch
):
    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    monkeypatch.setattr(
        rt,
        "gpu_info",
        lambda: {"name": "Tesla T4", "total_mib": 15360, "used_mib": 0},
    )
    app = create_colabone_app(rt, TOKEN, background=False)
    client = TestClient(app)

    # Simulate an in-progress reset holding the lock + flag.
    assert rt._reset_lock.acquire(blocking=False)
    rt.resetting = True
    try:
        health = client.get("/api/v1/service-health", headers=AUTH)
        assert health.status_code == 200
        assert health.json()["stopping"] is False
        assert health.json()["releasing"] is False

        status = client.get("/api/v1/status", headers=AUTH)
        assert status.status_code == 200
        assert status.json()["resetting"] is True

        assert client.post("/api/v1/reset", headers=AUTH, json={}).status_code == 409
        assert client.get("/api/v1/reset/preview", headers=AUTH).status_code == 409
        assert client.post("/api/v1/unload", headers=AUTH).status_code == 409
        assert client.post("/api/v1/comfyui/start", headers=AUTH).status_code == 409
        assert client.post("/api/v1/public-api/stop", headers=AUTH).status_code == 409
        assert client.post("/api/v1/drive/sync", headers=AUTH).status_code == 409
        assert (
            client.post(
                "/api/v1/comfyui/inputs",
                headers=AUTH,
                json={"filename": "a.png", "data": "AAAA"},
            ).status_code
            == 409
        )
        assert (
            client.post("/api/v1/comfyui/tts-preview/prefetch/cancel", headers=AUTH).status_code
            == 409
        )
        assert (
            client.post(
                "/api/v1/comfyui/fashion/inspect-hands",
                headers=AUTH,
                json={"data": "A" * 32},
            ).status_code
            == 409
        )
        assert client.delete(f"/api/v1/comfyui/outputs/{'f' * 32}", headers=AUTH).status_code == 409
        assert client.post("/api/v1/live/stop", headers=AUTH).status_code == 409
        assert client.post("/api/v1/activity", headers=AUTH, json={"hold_seconds": 0}).status_code == 200
        assert rt.claim_auto_release() is False
        with pytest.raises(ColabOneConflictError):
            rt.free_comfyui()
        with pytest.raises(ColabOneConflictError):
            rt.set_comfyui_auto_release(True)
        with pytest.raises(ColabOneConflictError):
            rt.set_comfyui_auto_release(False)
    finally:
        rt.resetting = False
        rt._reset_lock.release()


def test_reset_removes_readonly_files_and_clears_subsystem_caches(tmp_path, monkeypatch):
    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    monkeypatch.setattr(
        rt,
        "gpu_info",
        lambda: {"name": "Tesla T4", "total_mib": 15360, "used_mib": 0},
    )

    # Seed read-only git pack files inside comfyui/ and a read-only output file.
    ro_dir = rt.root / "comfyui" / ".git" / "objects" / "pack"
    ro_dir.mkdir(parents=True, exist_ok=True)
    ro_pack = ro_dir / "pack-demo.idx"
    ro_pack.write_bytes(b"pack" * 64)
    os.chmod(ro_pack, 0o444)
    os.chmod(ro_dir, 0o555)

    ro_output = _seed_output(rt, "d" * 32, drive_exported=False)
    os.chmod(ro_output, 0o444)

    # Seed stale in-memory subsystem caches that must be cleared on reset.
    rt.comfy.state = "error"
    rt.comfy.error = "previous failure"
    rt.comfy.packs.active_pack_id = "pack-1"
    rt.comfy.packs.active_pack_signature = "sig-1"
    rt.comfy.packs._pending_pip_restart = True
    rt.comfy.tts._checked_envs["qwen3_tts"] = (1.0, True)
    rt.comfy.audio_extract._completed_uploads["up-1"] = {"id": "up-1"}
    rt.comfy.audio_extract._probe_cache["probe-1"] = {"duration_sec": 3.0}
    rt.public_api.total = 7
    rt.public_api.completed = 6
    rt.public_api.failed = 1
    rt.public_api.error = "stale error"
    rt.public_api._sched_cond = None
    rt.public_api.request_history.append({"id": "req-1"})
    rt.public_api._unsupported_native_dialects.add("responses")
    rt.live._error = "stale live error"
    rt.live._tokens["tok-1"] = {"exp": 9999999999}
    rt.live._last_auto_provision = True
    rt.live._vram_budget = {"est": 1234}

    try:
        res = rt.reset_instance(keep_outputs=False)
    finally:
        # Ensure pytest tmp_path cleanup never fails if anything unexpectedly remained read-only.
        if ro_dir.exists():
            os.chmod(ro_dir, 0o700)
        if ro_pack.exists():
            os.chmod(ro_pack, 0o600)

    assert res["ok"] is True
    assert res["cleared_outputs_count"] == 1
    assert not (rt.root / "comfyui").exists()
    assert not ro_output.exists()
    assert rt.comfy.state == "stopped"
    assert rt.comfy.error == ""
    assert rt.comfy.packs.active_pack_id == ""
    assert rt.comfy.packs.active_pack_signature == ""
    assert rt.comfy.packs._pending_pip_restart is False
    assert rt.comfy.tts._checked_envs == {}
    assert rt.comfy.audio_extract._completed_uploads == {}
    assert rt.comfy.audio_extract._probe_cache == {}
    assert rt.public_api.total == 0
    assert rt.public_api.completed == 0
    assert rt.public_api.failed == 0
    assert rt.public_api.error == ""
    assert list(rt.public_api.request_history) == []
    assert len(rt.public_api._unsupported_native_dialects) == 0
    assert rt.live._error == ""
    assert rt.live._tokens == {}
    assert rt.live._last_auto_provision is False
    assert rt.live._vram_budget is None


def test_sweep_orphan_gpu_processes_respects_root_boundary_and_starttime(tmp_path, monkeypatch):
    rt = ColabOneRuntime(tmp_path / "colabone", CATALOG)
    root_abs = os.path.abspath(str(rt.root))
    monkeypatch.setattr(rt, "_is_colab_vm_environment", lambda: True)

    fake_proc = {
        41001: {
            "stat": "41001 (python (worker)) S 1 41001 41001 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 11111 0 0",
            "cmdline": f"{root_abs}/live-envs/demo/bin/python\x00app.py\x00".encode(),
            "cwd": "/tmp",
            "environ": b"HOME=/root\x00",
        },
        41002: {
            "stat": "41002 (python3) S 1 41002 41002 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 22222 0 0",
            "cmdline": f"{root_abs}-other/bin/python\x00app.py\x00".encode(),
            "cwd": f"{root_abs}-other",
            "environ": f"WORKDIR={root_abs}-other\x00".encode(),
        },
        41003: {
            "stat": "41003 (llama-server) S 1 41003 41003 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 33333 0 0",
            "cmdline": b"/usr/bin/llama-server\x00",
            "cwd": root_abs + "/engine",
            "environ": b"",
        },
    }

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            returncode=0,
            stdout=f"{os.getpid()}\n{os.getppid()}\n41001\n41002\n41003\n",
        ),
    )

    orig_read_text = Path.read_text
    orig_read_bytes = Path.read_bytes

    def _fake_read_text(self, *args, **kwargs):
        s = str(self)
        if s.startswith("/proc/") and s.endswith("/stat"):
            pid = int(s.split("/")[2])
            if pid in fake_proc:
                return fake_proc[pid]["stat"]
            raise OSError("missing")
        return orig_read_text(self, *args, **kwargs)

    def _fake_read_bytes(self):
        s = str(self)
        if s.startswith("/proc/"):
            parts = s.split("/")
            pid = int(parts[2])
            if pid in fake_proc:
                return fake_proc[pid][parts[3]]
            raise OSError("missing")
        return orig_read_bytes(self)

    orig_readlink = os.readlink

    def _fake_readlink(p, *args, **kwargs):
        s = str(p)
        if s.startswith("/proc/") and s.endswith("/cwd"):
            pid = int(s.split("/")[2])
            if pid in fake_proc:
                return fake_proc[pid]["cwd"]
            raise OSError("missing")
        return orig_readlink(p, *args, **kwargs)

    killed: list[tuple[int, int]] = []

    def _fake_kill(pid: int, sig: int):
        killed.append((pid, sig))
        fake_proc.pop(pid, None)

    monkeypatch.setattr(Path, "read_text", _fake_read_text)
    monkeypatch.setattr(Path, "read_bytes", _fake_read_bytes)
    monkeypatch.setattr(os, "readlink", _fake_readlink)
    monkeypatch.setattr(os, "kill", _fake_kill)

    swept = rt._sweep_orphan_gpu_processes()
    assert swept == 2
    killed_pids = {pid for pid, _sig in killed}
    assert killed_pids == {41001, 41003}
    assert 41002 not in killed_pids


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group semantics")
def test_start_and_terminate_engine_kills_entire_process_group(tmp_path):
    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    child_pid_file = tmp_path / "grandchild.pid"
    script = (
        "import pathlib, subprocess, sys, time\n"
        f"gc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(child_pid_file)!r}).write_text(str(gc.pid), encoding='utf-8')\n"
        "time.sleep(60)\n"
    )
    task = SimpleNamespace(check=lambda: None)
    proc = rt._start_engine(
        task,
        [sys.executable, "-c", script],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 5.0
        while not child_pid_file.is_file() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert child_pid_file.is_file()
        grandchild_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
        assert os.getpgid(proc.pid) == proc.pid
        assert os.getpgid(grandchild_pid) == proc.pid

        rt._stop_engine()

        wait_dead = time.monotonic() + 5.0
        while time.monotonic() < wait_dead:
            try:
                os.kill(grandchild_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        with pytest.raises(ProcessLookupError):
            os.kill(grandchild_pid, 0)
    finally:
        rt._stop_engine()


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group semantics")
def test_terminate_engine_reaps_surviving_grandchild_after_leader_exits_and_status_respects_starting(
    tmp_path,
):
    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    child_pid_file = tmp_path / "orphan_worker.pid"
    script = (
        "import pathlib, subprocess, sys, time\n"
        f"gc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(child_pid_file)!r}).write_text(str(gc.pid), encoding='utf-8')\n"
        "sys.exit(1)\n"
    )
    task = SimpleNamespace(check=lambda: None)
    proc = rt._start_engine(
        task,
        [sys.executable, "-c", script],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )
    try:
        # Wait for the leader to spawn the grandchild and exit, then reap the leader via poll().
        deadline = time.monotonic() + 5.0
        while (not child_pid_file.is_file() or proc.poll() is None) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert child_pid_file.is_file()
        assert proc.poll() is not None
        grandchild_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
        # Grandchild is still alive in the leader's process group even though leader exited.
        os.kill(grandchild_pid, 0)

        # While _engine_starting is True (during _load()), status() must NOT clear self.proc.
        rt.status(fast=True)
        assert rt.proc is proc

        # _stop_engine(proc) must still kill the orphaned grandchild via process group.
        rt._stop_engine(proc)

        wait_dead = time.monotonic() + 5.0
        while time.monotonic() < wait_dead:
            try:
                os.kill(grandchild_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        with pytest.raises(ProcessLookupError):
            os.kill(grandchild_pid, 0)
    finally:
        rt._stop_engine(proc)


def test_quiescing_blocks_mutating_model_endpoints(tmp_path):
    from server.runtime import ColabOneConflictError

    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    model_id = next(iter(rt.models))
    spec = rt.models[model_id].model_dump()
    rt.quiescing = True

    with pytest.raises(ColabOneConflictError):
        rt.add_model(spec)
    with pytest.raises(ColabOneConflictError):
        rt.update_model_api_id(model_id, "custom-api-id")
    with pytest.raises(ColabOneConflictError):
        rt.unload()
    with pytest.raises(ColabOneConflictError):
        rt.delete(model_id)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group semantics")
def test_terminate_engine_sigkills_sigterm_ignoring_grandchild_after_leader_exits(tmp_path):
    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    child_pid_file = tmp_path / "stubborn_grandchild.pid"
    grandchild_code = (
        "import signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "time.sleep(60)\n"
    )
    script = (
        "import pathlib, subprocess, sys, time\n"
        f"gc = subprocess.Popen([sys.executable, '-c', {grandchild_code!r}])\n"
        f"pathlib.Path({str(child_pid_file)!r}).write_text(str(gc.pid), encoding='utf-8')\n"
        "time.sleep(60)\n"
    )
    task = SimpleNamespace(check=lambda: None)
    proc = rt._start_engine(
        task,
        [sys.executable, "-c", script],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )
    grandchild_pid = 0
    try:
        deadline = time.monotonic() + 5.0
        while not child_pid_file.is_file() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert child_pid_file.is_file()
        grandchild_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
        # Give grandchild a brief moment to install SIG_IGN handler for SIGTERM.
        time.sleep(0.2)
        assert os.getpgid(grandchild_pid) == proc.pid

        rt._stop_engine()

        wait_dead = time.monotonic() + 5.0
        while time.monotonic() < wait_dead:
            try:
                os.kill(grandchild_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        with pytest.raises(ProcessLookupError):
            os.kill(grandchild_pid, 0)
    finally:
        rt._stop_engine()


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group semantics")
def test_terminate_engine_reaps_surviving_grandchild_after_leader_exits_and_status_respects_starting(
    tmp_path,
):
    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    child_pid_file = tmp_path / "orphan_worker.pid"
    script = (
        "import pathlib, subprocess, sys, time\n"
        f"gc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(child_pid_file)!r}).write_text(str(gc.pid), encoding='utf-8')\n"
        "sys.exit(1)\n"
    )
    task = SimpleNamespace(check=lambda: None)
    proc = rt._start_engine(
        task,
        [sys.executable, "-c", script],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )
    try:
        # Wait for the leader to spawn the grandchild and exit, then reap the leader via poll().
        deadline = time.monotonic() + 5.0
        while (not child_pid_file.is_file() or proc.poll() is None) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert child_pid_file.is_file()
        assert proc.poll() is not None
        grandchild_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
        # Grandchild is still alive in the leader's process group even though leader exited.
        os.kill(grandchild_pid, 0)

        # While _engine_starting is True (during _load()), status() must NOT clear self.proc.
        rt.status(fast=True)
        assert rt.proc is proc

        # _stop_engine(proc) must still kill the orphaned grandchild via process group.
        rt._stop_engine(proc)

        wait_dead = time.monotonic() + 5.0
        while time.monotonic() < wait_dead:
            try:
                os.kill(grandchild_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        with pytest.raises(ProcessLookupError):
            os.kill(grandchild_pid, 0)
    finally:
        rt._stop_engine(proc)


def test_quiescing_blocks_mutating_model_endpoints(tmp_path):
    from server.runtime import ColabOneConflictError

    rt = ColabOneRuntime(tmp_path / "remote", CATALOG)
    model_id = next(iter(rt.models))
    spec = rt.models[model_id].model_dump()
    rt.quiescing = True

    with pytest.raises(ColabOneConflictError):
        rt.add_model(spec)
    with pytest.raises(ColabOneConflictError):
        rt.update_model_api_id(model_id, "custom-api-id")
    with pytest.raises(ColabOneConflictError):
        rt.unload()
    with pytest.raises(ColabOneConflictError):
        rt.delete(model_id)
        if grandchild_pid > 0:
            try:
                os.kill(grandchild_pid, 9)
            except OSError:
                pass
