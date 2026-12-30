"""Tests for queue-aware global LRU workflow disk reclaim and verified Drive sync barrier."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from common.comfyui import ComfyCatalog, WorkflowRunRequest
from server.avatar_engines import ColabOneAvatarEngineManager
from server.disk_reclaim import (
    ColabOneDiskKeepSet,
    colabone_estimate_reclaimable_workflow_bytes,
    colabone_reclaim_workflow_disk,
)
from server.drive import COLABONE_DRIVE_REMOTE, COLABONE_DRIVE_SPEC, ColabOneDrive
from server.runtime import ColabOneRuntime

ROOT = Path(__file__).resolve().parents[1]
PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _BarrierFakeDrive:
    def __init__(self, connected: bool = True):
        self.mode = "rclone_sync" if connected else "disabled"
        self.error = ""
        self.mount_point = Path("/tmp/colabone-fake-drive")
        self.export_calls: list[dict] = []
        self.fail_times = 0
        self.fail_always = False
        self.export_hook = None
        self.unmount_calls = 0

    def available(self) -> bool:
        return self.mode != "disabled"

    def configured(self) -> bool:
        return self.mode != "disabled"

    def _has_rclone_config(self) -> bool:
        return self.mode != "disabled"

    def is_colab_drivefs_mounted(self) -> bool:
        return False

    def status(self) -> dict:
        return {
            "mode": self.mode,
            "connected": self.available(),
            "error": self.error,
        }

    def pull_workspace(self, dst: Path, **kwargs) -> bool:
        return False

    def push_workspace(self, src: Path, **kwargs) -> bool:
        return True

    def remove_remote_workflow(self, wid: str) -> None:
        return None

    def remove_remote_comfy_output(self, oid: str, ext: str) -> None:
        return None

    def unmount(self) -> None:
        self.unmount_calls += 1

    def export_output_file(
        self,
        src: Path,
        *,
        filename: str,
        output_id: str,
        extension: str,
        expected_sha256: str = "",
        expected_size: int = 0,
    ) -> dict:
        self.export_calls.append({"output_id": output_id, "filename": filename})
        if callable(self.export_hook):
            self.export_hook(output_id=output_id, filename=filename)
        if self.fail_always:
            raise RuntimeError("模拟云盘写入超时")
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("瞬时云盘网络抖动")
        return {
            "ok": True,
            "already_exists": False,
            "verified": True,
            "filename": filename,
            "remote_folder": "ColabOne_Drive/outputs",
            "drive_path": f"My Drive/ColabOne_Drive/outputs/{filename}",
            "drive_file_id": f"gdrive-id-{output_id[:8]}",
            "drive_web_view_link": f"https://drive.google.com/file/d/gdrive-id-{output_id[:8]}/view",
            "size": src.stat().st_size,
            "mode": self.mode,
        }


def _wait_until(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return bool(predicate())


def _make_runtime(tmp_path: Path, drive=None) -> ColabOneRuntime:
    rt = ColabOneRuntime(
        tmp_path / "rt",
        ROOT / "catalog",
        http=MagicMock(),
        drive=drive or _BarrierFakeDrive(connected=True),
    )
    rt._workflow_drive_sync_retry_delays = (0.02, 0.02)
    return rt


def _save_host_output(rt: ColabOneRuntime, task, workflow_id: str, filename: str) -> dict:
    rec = rt.comfy.store.save_output(
        raw=PNG_BYTES,
        workflow_id=workflow_id,
        workflow_name="Test Workflow",
        filename=filename,
        elapsed=1.0,
        prompt_id=f"p-{filename}",
        task_id=task.id,
    )
    with task.lock:
        task.outputs.append(rec)
    return rec


def test_global_lru_disk_reclaim_respects_tiers_queue_and_protected_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Verify two-tier queue-aware LRU reclaim across all 7 pools while strictly protecting:
    - active workflow models
    - queued workflow models in Tier 2 (evicted only if Tier 0+1 aren't enough)
    - Public API LLM weights (runtime.models_dir)
    - user-placed checkpoints (not in verified.json)
    - custom nodes, isolated venvs, audio uploads, and user outputs.
    """
    rt = _make_runtime(tmp_path, _BarrierFakeDrive(connected=False))
    monkeypatch.setattr(rt, "gpu_info", lambda: {"name": "NVIDIA RTX PRO 6000", "total_mib": 98304})

    # Simulate ComfyUI running so free_memory(unload_models=True) is verified.
    free_calls: list[dict] = []
    monkeypatch.setattr(rt.comfy, "is_running", lambda: True)
    monkeypatch.setattr(
        rt.comfy,
        "free_memory",
        lambda unload_models=True, release_tts_warm=True: (
            free_calls.append({"unload_models": unload_models, "release_tts_warm": release_tts_warm})
            or {"ok": True}
        ),
    )

    packs = rt.comfy.packs
    diff_dir = packs.models_dir / "diffusion_models"
    diff_dir.mkdir(parents=True, exist_ok=True)

    # 1. Protected assets that MUST NEVER be touched:
    llm_model = rt.models_dir / "qwen3-32b" / "weights.gguf"
    llm_model.parent.mkdir(parents=True, exist_ok=True)
    llm_model.write_bytes(b"L" * 8192)

    user_ckpt = diff_dir / "user_manual_checkpoint.safetensors"
    user_ckpt.write_bytes(b"U" * 8192)

    custom_node_file = rt.comfy.install_dir / "custom_nodes" / "ComfyUI-WanVideoWrapper" / "nodes.py"
    custom_node_file.parent.mkdir(parents=True, exist_ok=True)
    custom_node_file.write_text("# custom node", encoding="utf-8")

    ae_venv_py = rt.comfy.audio_extract.env_mgr.venvs_root / "audio_sep" / "bin" / "python"
    ae_venv_py.parent.mkdir(parents=True, exist_ok=True)
    ae_venv_py.write_text("#!/bin/sh\n", encoding="utf-8")

    ae_upload = rt.comfy.audio_extract.env_mgr.uploads_dir / "user_interview.wav"
    ae_upload.parent.mkdir(parents=True, exist_ok=True)
    ae_upload.write_bytes(b"WAV" * 1024)

    user_output = rt.comfy.store.outputs_dir / "0123456789abcdef0123456789abcdef.png"
    user_output.write_bytes(PNG_BYTES)

    # 2. Tier 0: stale partial download
    stale_part = diff_dir / "aborted_download.safetensors.part"
    stale_part.write_bytes(b"P" * 4096)
    os.utime(stale_part, (9000, 9000))

    # 3. Tier 1: Truly idle models across pools with controlled LRU timestamps
    idle_comfy = diff_dir / "old_workflow_a.safetensors"
    idle_comfy.write_bytes(b"A" * 4096)
    packs._record_verified(diff_dir, idle_comfy.name, "1" * 64)
    os.utime(idle_comfy, (2000, 2000))

    av_mgr = ColabOneAvatarEngineManager(rt.root)
    rt.comfy.avatar_engines = av_mgr
    longcat_dir = av_mgr.weights_dir / "longcat16_avatar"
    longcat_dir.mkdir(parents=True, exist_ok=True)
    longcat_bin = longcat_dir / "dit.safetensors"
    longcat_bin.write_bytes(b"C" * 4096)
    os.utime(longcat_bin, (1000, 1000))
    os.utime(longcat_dir, (1000, 1000))

    sfx_dir = rt.comfy.anime_drama.sfx.models_dir / "hunyuan_foley"
    sfx_dir.mkdir(parents=True, exist_ok=True)
    sfx_bin = sfx_dir / "foley.pth"
    sfx_bin.write_bytes(b"S" * 4096)
    os.utime(sfx_bin, (3000, 3000))
    os.utime(sfx_dir, (3000, 3000))

    ae_grp_dir = rt.comfy.audio_extract.env_mgr.group_dir("audio_sep_roformer")
    ae_grp_dir.mkdir(parents=True, exist_ok=True)
    ae_bin = ae_grp_dir / "roformer.ckpt"
    ae_bin.write_bytes(b"R" * 4096)
    os.utime(ae_bin, (4000, 4000))
    os.utime(ae_grp_dir, (4000, 4000))

    live_comp_dir = rt.root / "cache" / "live-studio" / "soulx_flashhead"
    live_comp_dir.mkdir(parents=True, exist_ok=True)
    live_bin = live_comp_dir / "model.bin"
    live_bin.write_bytes(b"V" * 4096)
    os.utime(live_bin, (5000, 5000))
    os.utime(live_comp_dir, (5000, 5000))

    # 4. Tier 2: Model needed by a workflow waiting in the queue (even though its mtime is ancient!)
    queued_comfy = diff_dir / "queued_workflow_c.safetensors"
    queued_comfy.write_bytes(b"Q" * 4096)
    packs._record_verified(diff_dir, queued_comfy.name, "2" * 64)
    os.utime(queued_comfy, (500, 500))  # Older than everything in Tier 1, yet Tier 2 MUST be spared!

    # 5. Active workflow B model (NEVER evicted)
    active_comfy = diff_dir / "active_workflow_b.safetensors"
    active_comfy.write_bytes(b"B" * 4096)
    packs._record_verified(diff_dir, active_comfy.name, "3" * 64)
    os.utime(active_comfy, (100, 100))

    rt.comfy._native_active_pack_id = "digital-human-longcat16"
    packs.active_pack_id = "old-pack"

    # Verify reclaimable byte estimator excludes protected assets and active_keep
    est = colabone_estimate_reclaimable_workflow_bytes(
        rt, active_keep=ColabOneDiskKeepSet(comfy_model_paths={active_comfy})
    )
    assert est == 7 * 4096  # stale_part + idle_comfy + longcat + sfx + ae + live + queued_comfy

    # Mock disk_usage so free space crosses 100 GiB once stale_part + longcat + idle_comfy are gone
    # (before touching sfx, ae, live, or Tier 2 queued_comfy!).
    def fake_disk_usage(_p):
        freed_items = sum(
            1 for p in (stale_part, longcat_dir, idle_comfy) if not p.exists()
        )
        free_gib = 50 + freed_items * 20  # 50 -> 70 -> 90 -> 110 GiB
        return SimpleNamespace(
            total=200 * 1024**3,
            used=(200 - free_gib) * 1024**3,
            free=free_gib * 1024**3,
        )

    monkeypatch.setattr(shutil, "disk_usage", fake_disk_usage)
    notes: list[str] = []
    fake_task = SimpleNamespace(note=lambda m, lvl="info": notes.append(m))

    res = colabone_reclaim_workflow_disk(
        rt,
        105 * 1024**3,
        active_keep=ColabOneDiskKeepSet(comfy_model_paths={active_comfy}),
        preferred_keep=ColabOneDiskKeepSet(comfy_model_paths={queued_comfy}),
        task=fake_task,
    )

    assert res["freed_bytes"] == 60 * 1024**3
    # Tier 0 stale_part + oldest Tier 1 items (longcat t=1000, idle_comfy t=2000) evicted
    assert not stale_part.exists()
    assert not longcat_dir.exists()
    assert not idle_comfy.exists()
    # Newer Tier 1 items (t=3000..5000) AND Tier 2 queued_comfy (t=500!) preserved because budget met!
    assert sfx_dir.exists()
    assert ae_grp_dir.exists()
    assert live_comp_dir.exists()
    assert queued_comfy.exists()
    # Active & protected assets completely untouched
    assert active_comfy.exists()
    assert llm_model.exists()
    assert user_ckpt.exists()
    assert custom_node_file.exists()
    assert ae_venv_py.exists()
    assert ae_upload.exists()
    assert user_output.exists()
    # ComfyUI unloaded VRAM/file handles once before removing comfy_pack weight
    assert free_calls == [{"unload_models": True, "release_tts_warm": False}]
    # Stale active pack flags cleared
    assert packs.active_pack_id == ""
    assert rt.comfy._native_active_pack_id == ""
    assert any("已按需自动清理空闲工作流模型缓存" in n for n in notes)

    # Now require even MORE space so Tier 1 drains completely AND Tier 2 queued_comfy is evicted as fallback,
    # while active_comfy and all protected non-workflow assets STILL survive!
    def fake_tight_disk(_p):
        gone = sum(
            1 for p in (sfx_dir, ae_grp_dir, live_comp_dir, queued_comfy) if not p.exists()
        )
        free_gib = 50 + gone * 30
        return SimpleNamespace(
            total=200 * 1024**3,
            used=(200 - free_gib) * 1024**3,
            free=free_gib * 1024**3,
        )

    monkeypatch.setattr(shutil, "disk_usage", fake_tight_disk)
    res2 = colabone_reclaim_workflow_disk(
        rt,
        160 * 1024**3,
        active_keep=ColabOneDiskKeepSet(comfy_model_paths={active_comfy}),
        preferred_keep=ColabOneDiskKeepSet(comfy_model_paths={queued_comfy}),
        task=fake_task,
    )
    assert res2["freed_bytes"] == 120 * 1024**3
    assert not sfx_dir.exists()
    assert not ae_grp_dir.exists()
    assert not live_comp_dir.exists()
    assert not queued_comfy.exists()
    # Active & protected non-workflow assets STILL untouched
    assert active_comfy.exists()
    assert llm_model.exists()
    assert user_ckpt.exists()
    assert custom_node_file.exists()
    assert ae_venv_py.exists()
    assert ae_upload.exists()
    assert user_output.exists()


def test_fashion_tryon_auto_reclaims_idle_digital_human_weights_on_142gib_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Reproduce the user's screenshot scenario (82.1 GiB free vs 141.9 GiB required on RTX PRO 6000):
    Fashion Try-On ensure_ready auto-reclaims idle LongCat/Anime weights and passes preflight!
    """
    rt = _make_runtime(tmp_path, _BarrierFakeDrive(connected=False))
    monkeypatch.setattr(rt, "gpu_info", lambda: {"name": "NVIDIA RTX PRO 6000 Blackwell", "total_mib": 98304})

    # Seed idle LongCat avatar weights (pretending Digital Human ran earlier and took 90 GiB)
    av_mgr = ColabOneAvatarEngineManager(rt.root)
    rt.comfy.avatar_engines = av_mgr
    longcat_dir = av_mgr.weights_dir / "longcat16_avatar"
    longcat_dir.mkdir(parents=True, exist_ok=True)
    (longcat_dir / "weights.safetensors").write_bytes(b"D" * 4096)

    raw = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    catalog = ComfyCatalog.model_validate(raw)
    wf = next(t.model_dump() for t in catalog.templates if t.id == "fashion-tryon-h3")

    def fake_disk(_p):
        # 82.1 GiB free while LongCat occupies disk -> 172.1 GiB free once LongCat is evicted!
        free = int((82.1 if longcat_dir.exists() else 172.1) * 1024**3)
        return SimpleNamespace(total=235 * 1024**3, used=235 * 1024**3 - free, free=free)

    monkeypatch.setattr(shutil, "disk_usage", fake_disk)
    monkeypatch.setattr(rt.comfy, "is_running", lambda: True)
    monkeypatch.setattr(rt.comfy, "free_memory", lambda **kw: {"ok": True})
    monkeypatch.setattr(rt.comfy.packs, "ensure_pack", lambda *a, **kw: False)

    notes: list[str] = []
    task = SimpleNamespace(
        id="fashion-reclaim-1",
        progress=0.0,
        outputs=[],
        lock=None,
        check=lambda: None,
        note=lambda msg, level="info": notes.append(str(msg)),
    )

    precision, _ = rt.comfy.fashion_tryon.ensure_ready(task, wf, overrides={})
    assert precision == "bf16"
    assert not longcat_dir.exists()
    assert any("已按需自动清理空闲工作流模型缓存" in n for n in notes)


def test_queue_transition_waits_for_verified_drive_sync_retries_and_warns_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Verify A4:
    1. Queue [A, B]: B does NOT start until A's outputs are synced & verified to Google Drive.
    2. Transient Drive failure retries automatically and succeeds before starting B.
    3. Permanent Drive failure preserves A's remote output file, sets drive_sync_warning, and proceeds to B.
    """
    # Case 1 & 2: Gate + transient retry succeeds before Task B begins.
    drive = _BarrierFakeDrive(connected=True)
    drive.fail_times = 2  # Fail twice, succeed on 3rd attempt
    rt = _make_runtime(tmp_path / "retry_ok", drive)
    wf_id = rt.comfy.store.list_workflows()[0]["id"]

    timeline: list[str] = []
    a_started = threading.Event()
    release_a = threading.Event()

    def run_ab(task, req):
        idx = 1 if len(timeline) == 0 else 2
        if idx == 1:
            timeline.append("A_start")
            a_started.set()
            assert release_a.wait(timeout=4.0)
            rec = _save_host_output(rt, task, req.workflow_id, "wf_a_result.png")
            timeline.append("A_produced")
            return [rec]
        # When B starts, A's output MUST ALREADY be verified/exported on Google Drive!
        a_outputs = [o for o in rt.comfy.store.list_outputs() if o["filename"] == "wf_a_result.png"]
        assert len(a_outputs) == 1
        assert a_outputs[0]["drive_exported"] is True
        timeline.append("B_start")
        return [_save_host_output(rt, task, req.workflow_id, "wf_b_result.png")]

    monkeypatch.setattr(rt.comfy, "run_workflow", run_ab)

    s_a = rt.run_comfyui_workflow({"workflow_id": wf_id})
    assert a_started.wait(timeout=3.0)
    s_b = rt.run_comfyui_workflow({"workflow_id": wf_id})
    release_a.set()

    assert _wait_until(lambda: rt.tasks[s_a["id"]].state == "completed")
    assert _wait_until(lambda: rt.tasks[s_b["id"]].state == "completed")
    assert _wait_until(lambda: not rt._has_active_auto_drive_exports())

    assert timeline == ["A_start", "A_produced", "B_start"]
    assert rt.tasks[s_a["id"]].drive_sync_warning == ""
    a_logs = [entry["message"] for entry in rt.tasks[s_a["id"]].logs]
    assert any("重试" in m for m in a_logs)
    assert any("同步并校验写入 Google 云盘" in m for m in a_logs)

    # Case 3: Permanent Drive failure preserves remote output, sets explicit warning, and runs B.
    drive_fail = _BarrierFakeDrive(connected=True)
    drive_fail.fail_always = True
    rt2 = _make_runtime(tmp_path / "perm_fail", drive_fail)
    wf_id2 = rt2.comfy.store.list_workflows()[0]["id"]

    a2_started = threading.Event()
    release_a2 = threading.Event()
    ran_ids: list[str] = []

    def run_fail_ab(task, req):
        ran_ids.append(task.id)
        if len(ran_ids) == 1:
            a2_started.set()
            assert release_a2.wait(timeout=4.0)
            return [_save_host_output(rt2, task, req.workflow_id, "keep_me_remote.png")]
        return [_save_host_output(rt2, task, req.workflow_id, "second_wf.png")]

    monkeypatch.setattr(rt2.comfy, "run_workflow", run_fail_ab)

    s_a2 = rt2.run_comfyui_workflow({"workflow_id": wf_id2})
    assert a2_started.wait(timeout=3.0)
    s_b2 = rt2.run_comfyui_workflow({"workflow_id": wf_id2})
    release_a2.set()

    assert _wait_until(lambda: rt2.tasks[s_a2["id"]].state == "completed")
    assert _wait_until(lambda: rt2.tasks[s_b2["id"]].state == "completed")
    assert _wait_until(lambda: not rt2._has_active_auto_drive_exports())

    assert ran_ids == [s_a2["id"], s_b2["id"]]
    # Task A has explicit drive_sync_warning in snapshot, AND remote file stays intact on disk!
    snap_a2 = rt2.tasks[s_a2["id"]].snapshot()
    assert "同步至 Google 云盘失败" in snap_a2.get("drive_sync_warning", "")
    assert "已保留在远端实例" in snap_a2.get("drive_sync_warning", "")
    kept = [o for o in rt2.comfy.store.list_outputs() if o["filename"] == "keep_me_remote.png"]
    assert len(kept) == 1
    assert (rt2.comfy.store.outputs_dir / f"{kept[0]['id']}.png").is_file()
    assert kept[0]["drive_exported"] is False


def test_drivefs_and_rclone_export_verify_written_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Verify server/drive.py detects silent corruption/mismatch after writing to DriveFS or rclone."""
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    root = tmp_path / "data"
    root.mkdir()
    mount_root = tmp_path / "drive_mnt"
    mydrive = mount_root / "MyDrive"
    mydrive.mkdir(parents=True)

    drive = ColabOneDrive(root, catalog, mount_root=mount_root)
    drive.mode = "colab_drivefs"
    monkeypatch.setattr(drive, "is_colab_drivefs_mounted", lambda: True)

    src = root / "render.png"
    src.write_bytes(PNG_BYTES)
    sha = hashlib.sha256(PNG_BYTES).hexdigest()
    oid = "abcd1234" + "0" * 24

    # 1. DriveFS happy path sets verified=True
    ok_res = drive.export_output_file(
        src,
        filename="render.png",
        output_id=oid,
        extension="png",
        expected_sha256=sha,
        expected_size=len(PNG_BYTES),
    )
    assert ok_res["ok"] is True
    assert ok_res["verified"] is True

    # 2. DriveFS silent truncation/corruption raises and cleans up corrupt file
    def corrupt_copy(_src: Path, dst: Path) -> None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(b"CORRUPT")

    monkeypatch.setattr("server.drive._copy_file_stream", corrupt_copy)
    with pytest.raises(RuntimeError, match="写入 Google 云盘后校验不一致"):
        drive.export_output_file(
            src,
            filename="corrupt.png",
            output_id="abcd1234" + "1" * 24,
            extension="png",
            expected_sha256=sha,
            expected_size=len(PNG_BYTES),
        )
    assert not (mydrive / "ColabOne_Drive_Mount" / "outputs" / "corrupt.png").exists()

    # 3. rclone post-upload lsjson mismatch raises
    (root / ".rclone.conf").write_text(f"[{COLABONE_DRIVE_REMOTE}]\ntype = drive\n", encoding="utf-8")
    drive.mode = "rclone_sync"
    fake_bin = tmp_path / "rclone"
    monkeypatch.setattr("server.drive.ensure_rclone_binary", lambda *a, **k: fake_bin)
    step = {"ls": 0}

    def fake_rclone(cmd, **kwargs):
        if "lsjson" in cmd:
            step["ls"] += 1
            if step["ls"] == 1:
                return SimpleNamespace(returncode=3, stdout="", stderr="not found")
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({
                    "Name": "bad_remote.png",
                    "Size": len(PNG_BYTES),
                    "IsDir": False,
                    "Hashes": {"SHA-256": "f" * 64},
                }),
                stderr="",
            )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("server.drive.subprocess.run", fake_rclone)
    with pytest.raises(RuntimeError, match="写入 Google 云盘后校验不一致"):
        drive.export_output_file(
            src,
            filename="bad_remote.png",
            output_id="abcd1234" + "2" * 24,
            extension="png",
            expected_sha256=sha,
            expected_size=len(PNG_BYTES),
        )


def test_disk_reclaim_protects_active_workflow_live_starting_and_short_drama_aux_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Verify A07-4 hardening:
    - active workflow's inferred keep set is automatically protected even if sub-stage passes empty keep
    - Pool 7 protects Live Studio weights while _live_starting or live_start task is active
    - short_drama keep set includes acestep_15_turbo_aio and 2x-SPAN in addition to H3 models.
    """
    from server.disk_reclaim import colabone_infer_workflow_keep_set

    rt = _make_runtime(tmp_path, _BarrierFakeDrive(connected=False))
    monkeypatch.setattr(rt, "gpu_info", lambda: {"name": "NVIDIA RTX PRO 6000", "total_mib": 98304})

    # 1. short_drama keep set must include acestep_15_turbo_aio and 2x-SPAN.
    sd_wf = {
        "id": "preset-short-drama",
        "pipeline": {"kind": "short_drama"},
    }
    sd_req = WorkflowRunRequest(workflow_id="preset-short-drama")
    sd_keep = colabone_infer_workflow_keep_set(rt.comfy, sd_wf, sd_req)
    sd_names = {p.name for p in sd_keep.comfy_model_paths}
    assert "ace_step_1.5_turbo_aio.safetensors" in sd_names
    assert "2xNomosUni_span_multijpg.safetensors" in sd_names

    # 2. Active workflow models + live_starting Pool 7 weights must survive narrow reclaim calls.
    packs = rt.comfy.packs
    ckpt_dir = packs.models_dir / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    sd_music_file = ckpt_dir / "ace_step_1.5_turbo_aio.safetensors"
    sd_music_file.write_bytes(b"M" * 4096)
    idle_file = ckpt_dir / "unrelated_idle_model.safetensors"
    idle_file.write_bytes(b"I" * 4096)
    (ckpt_dir / "verified.json").write_text(
        json.dumps(
            {
                "ace_step_1.5_turbo_aio.safetensors": "a" * 64,
                "unrelated_idle_model.safetensors": "b" * 64,
            }
        ),
        encoding="utf-8",
    )

    live_vis_dir = rt.root / "cache" / "live-studio" / "flashhead_lite"
    live_vis_dir.mkdir(parents=True, exist_ok=True)
    (live_vis_dir / "weights.bin").write_bytes(b"V" * 4096)

    monkeypatch.setattr(rt.comfy.store, "get_workflow", lambda _wid: sd_wf)
    rt._active_workflow_req = sd_req
    rt._live_starting = True

    free_state = {"free": 100}

    def fake_disk_usage(_path):
        return SimpleNamespace(total=10_000, used=10_000 - free_state["free"], free=free_state["free"])

    monkeypatch.setattr("server.disk_reclaim.shutil.disk_usage", fake_disk_usage)

    res = colabone_reclaim_workflow_disk(
        rt,
        required_free_bytes=5000,
        active_keep=ColabOneDiskKeepSet(),  # narrow/empty sub-stage keep
    )

    assert not idle_file.exists()
    assert sd_music_file.exists()
    assert (live_vis_dir / "weights.bin").exists()
    assert "comfy_pack" in res["pools"]
    assert "live_studio" not in res["pools"]
