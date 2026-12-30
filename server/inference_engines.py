"""Multi-engine remote LLM inference adapters (Seppia, Strata, SGLang, enhanced llama.cpp)."""

from __future__ import annotations

import errno
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Mapping
from urllib.parse import quote

import requests

from common.files import atomic_json, colabone_sanitized_subprocess_env
from common.inference_engine import (
    compute_cap_tuple,
    infer_colabone_model_profile,
    normalize_colabone_compute_cap,
)
from server.download import (
    ColabOneDownloadItem,
    ColabOneTransfer,
    DEFAULT_MAX_CONCURRENT_FILES,
    _abort_response,
    download_files_parallel,
)

_COLABONE_DRAFTER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")


def _run_cancellable_subprocess(
    cmd: list[str],
    *,
    task: Any,
    timeout: float,
    timeout_error: str,
    env: Mapping[str, str] | None = None,
) -> tuple[int, str]:
    """Run a subprocess with live task cancellation support and bounded wait."""
    popen_kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
        "text": True,
        "errors": "replace",
        "env": dict(env) if env is not None else None,
    }
    if os.name == "posix":
        popen_kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **popen_kwargs)
    chunks: list[str] = []

    def _drain() -> None:
        assert proc.stdout is not None
        try:
            for chunk in iter(lambda: proc.stdout.read(4096), ""):
                chunks.append(chunk)
        except Exception:
            pass
        finally:
            try:
                proc.stdout.close()
            except Exception:
                pass

    reader = threading.Thread(target=_drain, daemon=True)
    reader.start()

    def _signal_proc_group(force: bool = False) -> None:
        pid = getattr(proc, "pid", None)
        own_pgrp = os.getpgrp() if hasattr(os, "getpgrp") else None
        can_killpg = (
            os.name == "posix"
            and isinstance(pid, int)
            and not isinstance(pid, bool)
            and pid > 0
            and hasattr(os, "killpg")
            and pid != own_pgrp
        )
        leader_alive = proc.poll() is None
        skip_pg = False
        if not leader_alive and can_killpg:
            try:
                os.kill(pid, 0)
                skip_pg = True
            except ProcessLookupError:
                skip_pg = False
            except OSError:
                skip_pg = True
        sig = signal.SIGKILL if force else signal.SIGTERM
        if can_killpg and not skip_pg:
            try:
                os.killpg(pid, sig)
                return
            except OSError:
                pass
        if leader_alive:
            try:
                if force:
                    proc.kill()
                else:
                    proc.terminate()
            except OSError:
                pass

    def _terminate_proc() -> None:
        _signal_proc_group(force=False)

    task_lock = getattr(task, "lock", None)
    if task_lock is not None:
        with task_lock:
            prev_cancel_hook = getattr(task, "cancel_hook", None)
            task.cancel_hook = _terminate_proc
    else:
        prev_cancel_hook = getattr(task, "cancel_hook", None)
        task.cancel_hook = _terminate_proc

    deadline = time.monotonic() + max(1.0, float(timeout))
    try:
        while proc.poll() is None:
            task.check()
            if time.monotonic() >= deadline:
                _signal_proc_group(force=False)
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    _signal_proc_group(force=True)
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
                raise RuntimeError(timeout_error)
            if task.cancel.wait(0.25):
                _signal_proc_group(force=False)
                task.check()
        rc = proc.wait()
        reader.join(timeout=5)
        return rc, "".join(chunks)
    finally:
        if proc.poll() is None:
            _signal_proc_group(force=False)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _signal_proc_group(force=True)
                try:
                    proc.wait(timeout=5)
                except Exception:
                    pass
        else:
            _signal_proc_group(force=True)
        if task_lock is not None:
            with task_lock:
                if getattr(task, "cancel_hook", None) is _terminate_proc:
                    task.cancel_hook = prev_cancel_hook
        elif getattr(task, "cancel_hook", None) is _terminate_proc:
            task.cancel_hook = prev_cancel_hook


@dataclass(frozen=True)
class ColabOneEngineLaunchPlan:
    engine_id: str
    engine_version: str
    label: str
    args: list[str]
    env: dict[str, str]
    effective_ctx: int
    speculative_mode: str = "off"
    drafter_id: str = ""
    kv_cache_mode: str = "q8_0"
    moe_cache_mib: int = 0
    parallel_slots: int = 1
    kv_pool_tokens: int = 0
    ubatch_size: int = 0
    needs_hybrid: bool = False
    health_url: str = "http://127.0.0.1:8081/health"
    startup_timeout_seconds: int = 600
    extra: dict[str, Any] = field(default_factory=dict)


def load_colabone_engine_catalog(catalog_dir: Path) -> dict[str, Any]:
    """Load catalog/engine.json with full backward compatibility for minimal fixtures."""
    raw = json.loads((catalog_dir / "engine.json").read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise RuntimeError("catalog/engine.json 格式无效")
    engines = dict(raw.get("engines") or {})
    if "llama_cpp" not in engines:
        engines["llama_cpp"] = {
            "id": "llama_cpp",
            "name": "llama.cpp",
            "tag": str(raw.get("tag") or "b13747"),
            "license": "MIT",
            "commercial_ok": True,
            "supported_formats": ["gguf"],
            "assets": list(raw.get("assets") or []),
        }
    drafters = {
        str(item["id"]): item
        for item in (raw.get("drafters") or [])
        if isinstance(item, dict) and item.get("id")
    }
    return {
        "tag": str(raw.get("tag") or engines["llama_cpp"].get("tag") or ""),
        "assets": list(raw.get("assets") or engines["llama_cpp"].get("assets") or []),
        "engines": engines,
        "drafters": drafters,
    }


def _download_verified_tarballs(
    runtime: Any,
    task: Any,
    *,
    root: Path,
    assets: list[dict[str, Any]],
    engine_label: str,
    tag: str,
) -> None:
    """Download, SHA-256 verify, and extract pinned tar.gz release assets safely."""
    root.mkdir(parents=True, exist_ok=True)
    task.note(f"首次加载，准备远端 {engine_label} 推理引擎 {tag}")
    active_lock = threading.Lock()
    active_response: list[Any] = [None]

    def _cancel_active_response() -> None:
        with active_lock:
            resp = active_response[0]
        if resp is not None:
            _abort_response(resp)
            try:
                resp.close()
            except Exception:
                pass

    task_lock = getattr(task, "lock", None)
    if task_lock is not None:
        with task_lock:
            prev_cancel_hook = getattr(task, "cancel_hook", None)
            task.cancel_hook = _cancel_active_response
    else:
        prev_cancel_hook = getattr(task, "cancel_hook", None)
        task.cancel_hook = _cancel_active_response

    try:
        max_asset_bytes = 2 * 1024**3
        max_asset_seconds = 600.0
        for i, asset in enumerate(assets):
            task.check()
            task.note(f"下载 {engine_label} 引擎组件 {i + 1}/{len(assets)}")
            task.update(message=f"安装远端 {engine_label} 推理引擎")
            target = root / f"asset-{i}.tar.gz"
            asset_started = time.monotonic()
            downloaded_bytes = 0
            try:
                with runtime._http_session().get(
                    asset["url"], stream=True, timeout=(15, 60)
                ) as r:
                    with active_lock:
                        active_response[0] = r
                    if task.cancel.is_set():
                        _cancel_active_response()
                        task.check()
                    r.raise_for_status()
                    with target.open("wb") as out:
                        for chunk in r.iter_content(1024**2):
                            task.check()
                            if time.monotonic() - asset_started > max_asset_seconds:
                                raise RuntimeError(f"{engine_label} 引擎下载超时，请稍后重试")
                            if not chunk:
                                continue
                            downloaded_bytes += len(chunk)
                            if downloaded_bytes > max_asset_bytes:
                                raise RuntimeError(f"{engine_label} 引擎安装包大小异常")
                            out.write(chunk)
                        out.flush()
                        try:
                            os.fsync(out.fileno())
                        except OSError:
                            pass
                expected = str(asset.get("sha256") or "").lower()
                if not expected or runtime.sha256(target, task) != expected:
                    raise RuntimeError(f"{engine_label} 引擎 SHA-256 校验失败")
                task.note(f"{engine_label} 引擎组件 {i + 1} 校验通过，正在解压")
                with tarfile.open(target) as archive:
                    archive.extractall(root, filter="data")
            except Exception:
                if task.cancel.is_set():
                    task.check()
                raise
            finally:
                with active_lock:
                    active_response[0] = None
                target.unlink(missing_ok=True)
    finally:
        if task_lock is not None:
            with task_lock:
                if getattr(task, "cancel_hook", None) is _cancel_active_response:
                    task.cancel_hook = prev_cancel_hook
        elif getattr(task, "cancel_hook", None) is _cancel_active_response:
            task.cancel_hook = prev_cancel_hook


def prepare_colabone_drafter(
    runtime: Any,
    task: Any,
    drafter_id: str,
    hf_token: str = "",
) -> Path | None:
    """Download and verify a pinned speculative drafter checkpoint (e.g. DFlash2)."""
    if not drafter_id:
        return None
    if not _COLABONE_DRAFTER_ID_RE.fullmatch(str(drafter_id)):
        raise ValueError("草稿模型 ID 不合法")
    catalog = load_colabone_engine_catalog(runtime.catalog)
    spec = catalog["drafters"].get(drafter_id)
    if not isinstance(spec, dict):
        return None
    files = list(spec.get("files") or [])
    if not files:
        return None

    drafters_root = (runtime.root / "drafters").resolve()
    drafters_root.mkdir(parents=True, exist_ok=True)
    raw_drafter_dir = drafters_root / drafter_id
    if raw_drafter_dir.is_symlink():
        raise ValueError("草稿模型目录不能是符号链接")
    drafter_dir = raw_drafter_dir.resolve()
    if not drafter_dir.is_relative_to(drafters_root) or drafter_dir == drafters_root:
        raise ValueError("草稿模型目录路径不合法")
    drafter_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = drafter_dir / "verified.json"
    if receipt_path.is_symlink():
        raise ValueError("verified.json 不能是符号链接")
    existing_receipt: dict[str, str] = {}
    if receipt_path.is_file():
        try:
            loaded = json.loads(receipt_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing_receipt = {str(k): str(v) for k, v in loaded.items()}
        except (OSError, ValueError):
            existing_receipt = {}

    receipt: dict[str, str] = {}
    receipt_lock = threading.Lock()
    pending: list[ColabOneDownloadItem] = []
    done_initial = 0
    headers = {"Authorization": f"Bearer {hf_token.strip()}"} if (hf_token or "").strip() else {}

    for idx, entry in enumerate(files, 1):
        task.check()
        rel_path = str(entry["path"])
        rel_posix = PurePosixPath(rel_path)
        if (
            not rel_path
            or rel_posix.is_absolute()
            or ".." in rel_posix.parts
            or "." in rel_posix.parts
            or ":" in rel_path
            or "\\" in rel_path
            or "\x00" in rel_path
            or len(rel_path) > 512
        ):
            raise ValueError("草稿模型文件路径不合法")
        expected_size = int(entry["size"])
        expected_sha = str(entry.get("sha256") or "").lower()
        parent = drafter_dir
        for part in rel_posix.parts[:-1]:
            parent = parent / part
            if parent.is_symlink():
                raise ValueError("草稿模型目录不能是符号链接")
            parent.mkdir(exist_ok=True)
        raw_target = drafter_dir / rel_path
        if raw_target.is_symlink():
            raise ValueError("草稿模型文件路径不能是符号链接")
        target = raw_target.resolve()
        if not target.is_relative_to(drafter_dir):
            raise ValueError("草稿模型文件路径超出安全目录范围")
        if (
            target.exists()
            and not target.is_symlink()
            and target.is_file()
            and target.stat().st_size == expected_size
        ):
            verified = (
                existing_receipt.get(rel_path) == expected_sha
                if expected_sha
                else rel_path in existing_receipt
            )
            if not verified and expected_sha:
                verified = runtime.sha256(target, task) == expected_sha
            if verified:
                receipt[rel_path] = expected_sha
                done_initial += expected_size
                continue
            target.unlink(missing_ok=True)

        repo = str(entry.get("repo") or spec.get("repo") or "")
        rev = str(entry.get("revision") or spec.get("revision") or "")
        url = f"https://huggingface.co/{repo}/resolve/{rev}/{quote(rel_path)}"

        def _make_record(p: str, digest: str):
            def _rec():
                with receipt_lock:
                    receipt[p] = digest
                    atomic_json(receipt_path, dict(receipt))

            return _rec

        pending.append(
            ColabOneDownloadItem(
                url=url,
                headers=dict(headers),
                partial=target.with_name(target.name + ".part"),
                target=target,
                size=expected_size,
                sha256=expected_sha,
                display_name=f"{drafter_id}/{rel_path}",
                index=idx,
                file_count=len(files),
                on_verified=_make_record(rel_path, expected_sha),
            )
        )

    if not pending:
        task.note(f"复用已缓存的 DFlash2 投机草稿模型：{drafter_id}")
        atomic_json(receipt_path, receipt)
        return drafter_dir

    total_need = sum(it.size for it in pending)
    if shutil.disk_usage(drafter_dir).free < total_need + 256 * 1024**2:
        task.note("远端磁盘余量不足以下载 DFlash2 草稿模型，将自动降级为内置 MTP 或普通解码", "warning")
        return None

    task.note(f"正在下载并校验配套 DFlash2 草稿模型（{total_need / 1024**2:.0f} MiB）：{drafter_id}")
    task.update(message="下载 DFlash2 投机草稿权重")
    custom_get = None if isinstance(runtime.http, requests.Session) else runtime.http.get
    prev_transfer = getattr(task, "transfer", None)
    transfer = ColabOneTransfer(done_initial + total_need, 16)
    transfer.count = len(files)
    transfer.downloaded = done_initial
    transfer.completed_files = len(files) - len(pending)
    task.update(transfer=transfer)
    try:
        download_files_parallel(
            pending,
            task,
            done_initial=done_initial,
            completed_initial_files=len(files) - len(pending),
            threads=16,
            max_concurrent_files=DEFAULT_MAX_CONCURRENT_FILES,
            get=custom_get,
            enable_xet=True,
            file_label="草稿文件",
            abort_response_fn=lambda resp: _abort_response(resp),
        )
    finally:
        task.update(transfer=prev_transfer)
    atomic_json(receipt_path, receipt)
    task.note(f"DFlash2 投机草稿模型已就绪：{drafter_id}")
    return drafter_dir


def _build_env_with_lib_dirs(base_env: dict[str, str], binary: Path, engine_base: Path) -> dict[str, str]:
    env = dict(base_env)
    try:
        rel = binary.resolve().relative_to(engine_base.resolve())
        lib_search_root = (
            engine_base / rel.parts[0] if len(rel.parts) >= 2 else binary.parent
        )
    except ValueError:
        lib_search_root = binary.parent
    lib_dirs = (
        {str(p.parent) for p in lib_search_root.rglob("*.so*")}
        if lib_search_root.is_dir()
        else set()
    )
    ld_parts = sorted(lib_dirs)
    if env.get("LD_LIBRARY_PATH"):
        ld_parts.append(env["LD_LIBRARY_PATH"])
    if ld_parts:
        env["LD_LIBRARY_PATH"] = ":".join(ld_parts)
    return env


class ColabOneSeppiaAdapter:
    """Adapter for sfumato-ai/seppia bare-metal C++20/CUDA inference engine."""

    engine_id = "seppia"

    FATAL_MARKERS = (
        "unsupported model",
        "unsupported architecture",
        "unsupported gguf",
        "unsupported sm",
        "no kernel image is available",
        "cuda driver version is insufficient",
        "unknown tensor",
        "invalid gguf",
    )

    @classmethod
    def prepare(cls, runtime: Any, task: Any) -> tuple[Path, str]:
        catalog = load_colabone_engine_catalog(runtime.catalog)
        spec = catalog["engines"].get("seppia")
        if not isinstance(spec, dict) or not spec.get("assets"):
            raise RuntimeError("catalog/engine.json 缺少 Seppia 引擎配置")
        tag = str(spec.get("tag") or "v0.8.6")
        root = runtime.root / "engine" / f"seppia-{tag}"
        binaries = (
            [p for p in root.rglob("seppia") if p.is_file() and not p.is_symlink()]
            if (root / ".complete").exists()
            else []
        )
        if binaries:
            binaries[0].chmod(binaries[0].stat().st_mode | 0o111)
            task.note(f"复用远端已安装的 Seppia 极速引擎 {tag}")
            return binaries[0], tag
        _download_verified_tarballs(
            runtime,
            task,
            root=root,
            assets=list(spec["assets"]),
            engine_label="Seppia",
            tag=tag,
        )
        binaries = [p for p in root.rglob("seppia") if p.is_file() and not p.is_symlink()]
        if not binaries:
            raise RuntimeError("Seppia 引擎安装包中未找到 seppia 可执行文件")
        binaries[0].chmod(binaries[0].stat().st_mode | 0o111)
        (root / ".complete").write_text(tag, encoding="utf-8")
        task.note(f"Seppia 极速引擎 {tag} 安装完成")
        return binaries[0], tag

    @classmethod
    def _map_kv_quant(cls, kv_mode: str) -> str:
        return {
            "bf16": "bf16",
            "q8_0": "int8",
            "seal4": "seal4",
            "seal3": "seal3",
            "seal2": "seal2",
            "q4_0": "seal4",
        }.get(kv_mode, "int8")

    @classmethod
    def build_launch_plans(
        cls,
        binary: Path,
        engine_version: str,
        model: Any,
        model_path: Path,
        gpu: Mapping[str, Any],
        recommendation: Mapping[str, Any],
        *,
        drafter_dir: Path | None,
        base_env: dict[str, str],
        engine_base: Path,
    ) -> list[ColabOneEngineLaunchPlan]:
        env = _build_env_with_lib_dirs(base_env, binary, engine_base)
        profile = infer_colabone_model_profile(model)
        target_arg = (
            str(model_path.parent) if profile["format"] == "safetensors" else str(model_path)
        )
        ctx = int(model.context_length)
        temp = float(model.temperature)
        rec_spec = str(recommendation.get("speculative_mode") or "off")
        rec_kv = str(recommendation.get("kv_cache_mode") or "q8_0")
        drafter_id = str(recommendation.get("drafter_id") or "")
        full_vram = bool(recommendation.get("full_vram", False))
        tuning = recommendation.get("tuning") or {}
        embed_host_flag = "on" if bool(tuning.get("seppia_embed_host", True)) else "off"

        def _make_cmd(
            *,
            drafter: str,
            kv_mode: str,
            ctx_size: int,
            use_drafter_path: bool = False,
            embed_host: str = embed_host_flag,
            max_batch: int | None = None,
        ) -> list[str]:
            cmd = [
                str(binary),
                "serve",
                target_arg,
                "--host",
                "127.0.0.1",
                "--port",
                "8081",
                "--model-id",
                model.id,
                "--ctx",
                str(ctx_size),
                "--quant",
                f"kv={cls._map_kv_quant(kv_mode)}",
                "--embed-host",
                embed_host,
                "--kv-grow",
                "on",
                "--vram-budget",
                "auto",
                "--moe-host-mb",
                "auto",
                "--vision",
                "off",
                "--temperature",
                f"{temp:.2f}",
                "--no-banner",
                "--drafter",
                drafter,
            ]
            if max_batch is not None and max_batch > 0:
                cmd.extend(["--max-batch", str(max_batch)])
            if use_drafter_path and drafter_dir is not None:
                cmd.extend(["--drafter-path", str(drafter_dir)])
            return cmd

        effective_parallel = max(1, min(64, int(recommendation.get("parallel_slots") or 1)))
        parallel_suffix = f" · {effective_parallel} 并发" if effective_parallel > 1 else ""
        plans: list[ColabOneEngineLaunchPlan] = []
        primary_drafter = "none"
        use_dflash_path = False
        if rec_spec == "dflash2" and drafter_dir is not None:
            primary_drafter = "dflash2"
            use_dflash_path = True
        elif rec_spec in ("dflash2", "mtp") and profile["arch_family"] == "inkling-2-mini":
            primary_drafter = "hybrid"
        elif rec_spec in ("dflash2", "mtp") and profile["has_native_mtp"]:
            primary_drafter = "mtp"

        cache_tag = "全显存常驻" if full_vram else "热专家显存 LRU 槽池"
        kv_label = cls._map_kv_quant(rec_kv)
        spec_label = (
            "DFlash2"
            if primary_drafter == "dflash2"
            else (
                "Hybrid 投机"
                if primary_drafter == "hybrid"
                else ("原生 MTP" if primary_drafter == "mtp" else "无投机")
            )
        )
        plans.append(
            ColabOneEngineLaunchPlan(
                engine_id=cls.engine_id,
                engine_version=engine_version,
                label=f"Seppia 极速装载（{cache_tag} · {spec_label} · KV {kv_label}{parallel_suffix} · 0-VRAM PLE）",
                args=_make_cmd(
                    drafter=primary_drafter,
                    kv_mode=rec_kv,
                    ctx_size=ctx,
                    use_drafter_path=use_dflash_path,
                    max_batch=effective_parallel,
                ),
                env=env,
                effective_ctx=ctx,
                speculative_mode="off" if primary_drafter == "none" else primary_drafter,
                drafter_id=drafter_id if primary_drafter == "dflash2" else "",
                kv_cache_mode=rec_kv,
                parallel_slots=effective_parallel,
                kv_pool_tokens=ctx,
                needs_hybrid=not full_vram,
            )
        )

        # Plan 2: Smooth SealKV 3-bit intermediate step (large-context-first precision ladder;
        # force `--embed-host on` to reclaim ~970 MiB VRAM if Plan 1 hit memory pressure).
        if rec_kv not in ("seal3", "seal2"):
            plans.append(
                ColabOneEngineLaunchPlan(
                    engine_id=cls.engine_id,
                    engine_version=engine_version,
                    label=f"Seppia SealKV 均衡装载（{spec_label} · KV seal3{parallel_suffix} · 0-VRAM PLE）",
                    args=_make_cmd(
                        drafter=primary_drafter,
                        kv_mode="seal3",
                        ctx_size=ctx,
                        use_drafter_path=use_dflash_path,
                        embed_host="on",
                        max_batch=effective_parallel,
                    ),
                    env=env,
                    effective_ctx=ctx,
                    speculative_mode="off" if primary_drafter == "none" else primary_drafter,
                    drafter_id=drafter_id if primary_drafter == "dflash2" else "",
                    kv_cache_mode="seal3",
                    parallel_slots=effective_parallel,
                    kv_pool_tokens=ctx,
                    needs_hybrid=not full_vram,
                )
            )

        # Plan 3: Tighter SealKV compression (seal2) while preserving high weight precision + speculative decoding.
        if rec_kv != "seal2":
            plans.append(
                ColabOneEngineLaunchPlan(
                    engine_id=cls.engine_id,
                    engine_version=engine_version,
                    label=f"Seppia SealKV 紧凑装载（{spec_label} · KV seal2{parallel_suffix} · 0-VRAM PLE）",
                    args=_make_cmd(
                        drafter=primary_drafter,
                        kv_mode="seal2",
                        ctx_size=ctx,
                        use_drafter_path=use_dflash_path,
                        embed_host="on",
                        max_batch=effective_parallel,
                    ),
                    env=env,
                    effective_ctx=ctx,
                    speculative_mode="off" if primary_drafter == "none" else primary_drafter,
                    drafter_id=drafter_id if primary_drafter == "dflash2" else "",
                    kv_cache_mode="seal2",
                    parallel_slots=effective_parallel,
                    kv_pool_tokens=ctx,
                    needs_hybrid=not full_vram,
                )
            )

        # Plan 4: Native MTP fallback if external DFlash2 drafter fails or disagrees with fine-tuned weights.
        if primary_drafter == "dflash2" and profile["has_native_mtp"]:
            fallback_batch = min(effective_parallel, 4)
            plans.append(
                ColabOneEngineLaunchPlan(
                    engine_id=cls.engine_id,
                    engine_version=engine_version,
                    label="Seppia 原生 MTP 兜底装载（KV seal2 · 0-VRAM PLE）",
                    args=_make_cmd(
                        drafter="mtp",
                        kv_mode="seal2",
                        ctx_size=ctx,
                        use_drafter_path=False,
                        embed_host="on",
                        max_batch=fallback_batch,
                    ),
                    env=env,
                    effective_ctx=ctx,
                    speculative_mode="mtp",
                    drafter_id="",
                    kv_cache_mode="seal2",
                    parallel_slots=fallback_batch,
                    kv_pool_tokens=ctx,
                    needs_hybrid=not full_vram,
                )
            )

        # Plan 5: Plain decode safety net (also covers binaries without --max-batch).
        if primary_drafter != "none" or ctx > 32768 or embed_host_flag == "off" or effective_parallel > 1:
            safe_ctx = min(ctx, 32768)
            plans.append(
                ColabOneEngineLaunchPlan(
                    engine_id=cls.engine_id,
                    engine_version=engine_version,
                    label=f"Seppia 标准解码兜底（无投机 · {safe_ctx // 1024}K · KV seal2）",
                    args=_make_cmd(
                        drafter="none",
                        kv_mode="seal2",
                        ctx_size=safe_ctx,
                        use_drafter_path=False,
                        embed_host="on",
                        max_batch=None,
                    ),
                    env=env,
                    effective_ctx=safe_ctx,
                    speculative_mode="off",
                    drafter_id="",
                    kv_cache_mode="seal2",
                    parallel_slots=1,
                    kv_pool_tokens=safe_ctx,
                    needs_hybrid=not full_vram,
                )
            )
        return plans

    @classmethod
    def is_fatal_error(cls, log_text: str) -> bool:
        low = (log_text or "").lower()
        return any(tok in low for tok in cls.FATAL_MARKERS)


class ColabOneStrataAdapter:
    """Adapter for Niko1221/Strata (MIT) CUDA engine with --ple-io direct zero-RAM PLE."""

    engine_id = "strata"

    FATAL_MARKERS = (
        "unsupported model",
        "unsupported architecture",
        "unsupported gguf",
        "no kernel image is available",
        "cuda driver version is insufficient",
        "unknown tensor",
        "invalid gguf",
        "cannot open model",
        "no module named 'serve'",
        "has no gpu kernels for",
        "no gpu kernels for",
        "profile for a different artifact",
        "needs the profile-filled vram expert tier",
        "the pack has no blk.1.ple_",
        "native ple key is absent",
        "is not stored as f16",
        "unknown option",
        "unrecognized option",
        "unsupported or truncated tensor",
        "unsupported native",
        "missing model shards",
        "--native requires --ple-gguf",
    )

    _ARCH_BY_SHAPE = {
        "q4_lite": "qwen4exp_q4_lite",
        "qwen38": "qwen3.8",
        "inkling2": "inkling2_loop",
    }

    _DEFAULT_SHAPE_GEOMETRY = {
        "q4_lite": (40, 256),
        "qwen38": (48, 512),
    }

    _STRATA_KV_BYTES_PER_TOK = {
        "fp16": 20480 + 1280,
        "int8": 10560 + 1280,
        "fp8": 10560 + 1280,
        "k8v4": 8160 + 1280,
        "q4_0": 5760 + 1280,
    }

    @classmethod
    def shape_for_family(cls, arch_family: str) -> str:
        fam = str(arch_family or "").strip().lower()
        if fam in ("qwen4-35b-a3b", "qwen4"):
            return "q4_lite"
        if fam == "inkling-2-mini":
            return "inkling2"
        return "qwen38"

    @classmethod
    def _find_control_root(cls, root: Path) -> Path | None:
        if not root.is_dir():
            return None
        for server_py in sorted(root.rglob("serve/server.py")):
            if server_py.is_file() and not server_py.is_symlink():
                return server_py.parent.parent
        for entry_py in sorted(root.rglob("strata.py")):
            if entry_py.is_file() and not entry_py.is_symlink():
                return entry_py.parent
        return None

    @classmethod
    def _find_engine_binary(cls, root: Path, shape: str = "q4_lite") -> Path | None:
        if not root.is_dir():
            return None
        # Only match the GGUF-capable `strata` binary for q4_lite/qwen38; `strata-q4-lite` is the
        # standalone `.strata` binary that exits with code 2 on `--pack` / `--native` GGUF arguments.
        # For `inkling2`, match the dedicated `strata-inkling` binary first.
        candidate_names = (
            ("strata-inkling", "strata", "strata-engine")
            if shape == "inkling2"
            else ("strata", "strata-engine")
        )
        for candidate_name in candidate_names:
            matches = sorted(
                p
                for p in root.rglob(candidate_name)
                if p.is_file() and not p.is_symlink()
            )
            if matches:
                return matches[0]
        return None

    @classmethod
    def _python_executable(cls, control_root: Path) -> str:
        """Prefer the self-contained Python bundled inside strata-control when present."""
        for base in (control_root, control_root.parent):
            for rel in ("python/bin/python3", "python/bin/python"):
                cand = base / rel
                if cand.is_file() and not cand.is_symlink():
                    try:
                        cand.chmod(cand.stat().st_mode | 0o111)
                    except OSError:
                        pass
                    return str(cand)
        return sys.executable

    @classmethod
    def prepare(
        cls,
        runtime: Any,
        task: Any,
        arch_family: str = "qwen4-35b-a3b",
    ) -> tuple[Path, Path, str, str]:
        catalog = load_colabone_engine_catalog(runtime.catalog)
        spec = catalog["engines"].get("strata")
        if not isinstance(spec, dict) or not spec.get("assets"):
            raise RuntimeError("catalog/engine.json 缺少 Strata 引擎配置")
        tag = str(spec.get("tag") or "v0.2.44")
        shape = cls.shape_for_family(arch_family)
        shape_assets_map = spec.get("shape_assets") or {}
        shape_assets = list(shape_assets_map.get(shape) or [])
        if not shape_assets:
            raise RuntimeError(f"catalog/engine.json 缺少 Strata {shape} 架构包配置")

        control_dir = runtime.root / "engine" / f"strata-control-{tag}"
        control_root = (
            cls._find_control_root(control_dir)
            if (control_dir / ".complete").exists()
            else None
        )
        if control_root is None:
            _download_verified_tarballs(
                runtime,
                task,
                root=control_dir,
                assets=list(spec["assets"]),
                engine_label="Strata Control",
                tag=tag,
            )
            control_root = cls._find_control_root(control_dir)
            if control_root is None:
                raise RuntimeError("Strata Control 安装包中未找到服务入口")
            (control_dir / ".complete").write_text(tag, encoding="utf-8")
            task.note(f"Strata Control {tag} 安装完成")
        else:
            task.note(f"复用远端已安装的 Strata Control {tag}")

        shape_dir = runtime.root / "engine" / f"strata-{shape}-{tag}"
        engine_bin = (
            cls._find_engine_binary(shape_dir, shape=shape)
            if (shape_dir / ".complete").exists()
            else None
        )
        if engine_bin is None:
            _download_verified_tarballs(
                runtime,
                task,
                root=shape_dir,
                assets=shape_assets,
                engine_label=f"Strata ({shape})",
                tag=tag,
            )
            engine_bin = cls._find_engine_binary(shape_dir, shape=shape)
            if engine_bin is None:
                raise RuntimeError(f"Strata ({shape}) 安装包中未找到可执行文件")
            engine_bin.chmod(engine_bin.stat().st_mode | 0o111)
            (shape_dir / ".complete").write_text(tag, encoding="utf-8")
            task.note(f"Strata ({shape}) {tag} 引擎安装完成")
        else:
            engine_bin.chmod(engine_bin.stat().st_mode | 0o111)
            task.note(f"复用远端已安装的 Strata ({shape}) {tag} 引擎")
        return control_root, engine_bin, tag, shape

    @classmethod
    def _inspect_gguf_header(cls, path: Path) -> dict[str, Any] | None:
        """Fast bounded pure-Python GGUF v2/v3 header reader for geometry & PLE tensor discovery."""
        if not path.is_file() or path.is_symlink():
            return None
        scalar_fmt = {
            0: ("<B", 1),
            1: ("<b", 1),
            2: ("<H", 2),
            3: ("<h", 2),
            4: ("<I", 4),
            5: ("<i", 4),
            6: ("<f", 4),
            7: ("<?", 1),
            10: ("<Q", 8),
            11: ("<q", 8),
            12: ("<d", 8),
        }
        try:
            file_size = path.stat().st_size
            if file_size < 24:
                return None
            with path.open("rb") as fh:
                magic = fh.read(4)
                if magic != b"GGUF":
                    return None
                hdr = fh.read(20)
                if len(hdr) != 20:
                    return None
                version, tensor_count, kv_count = struct.unpack("<IQQ", hdr)
                if version not in (2, 3) or tensor_count > 200_000 or kv_count > 200_000:
                    return None

                def _read_u64() -> int:
                    raw = fh.read(8)
                    if len(raw) != 8:
                        raise ValueError("eof")
                    return int(struct.unpack("<Q", raw)[0])

                def _read_u32() -> int:
                    raw = fh.read(4)
                    if len(raw) != 4:
                        raise ValueError("eof")
                    return int(struct.unpack("<I", raw)[0])

                def _read_str(max_len: int = 4096) -> str:
                    slen = _read_u64()
                    if slen > max_len or fh.tell() + slen > file_size:
                        raise ValueError("string out of bounds")
                    raw = fh.read(slen)
                    if len(raw) != slen:
                        raise ValueError("eof")
                    return raw.decode("utf-8", errors="replace")

                def _skip_value(vtype: int, depth: int = 0) -> None:
                    if depth > 4:
                        raise ValueError("nested array depth")
                    if vtype in scalar_fmt:
                        _, sz = scalar_fmt[vtype]
                        if fh.tell() + sz > file_size:
                            raise ValueError("eof")
                        fh.seek(sz, os.SEEK_CUR)
                        return
                    if vtype == 8:
                        slen = _read_u64()
                        if slen > 32 * 1024 * 1024 or fh.tell() + slen > file_size:
                            raise ValueError("string out of bounds")
                        fh.seek(slen, os.SEEK_CUR)
                        return
                    if vtype == 9:
                        elem_type = _read_u32()
                        count = _read_u64()
                        if count > 2_000_000:
                            raise ValueError("array too large")
                        if elem_type in scalar_fmt:
                            _, sz = scalar_fmt[elem_type]
                            skip = count * sz
                            if fh.tell() + skip > file_size:
                                raise ValueError("eof")
                            fh.seek(skip, os.SEEK_CUR)
                            return
                        for _ in range(count):
                            _skip_value(elem_type, depth + 1)
                        return
                    raise ValueError(f"unknown gguf type {vtype}")

                arch = ""
                by_prefix: dict[str, dict[str, int]] = {}
                for _ in range(kv_count):
                    key = _read_str(4096)
                    vtype = _read_u32()
                    if key == "general.architecture" and vtype == 8:
                        arch = _read_str(256)
                    elif (
                        key.endswith(".block_count")
                        or key.endswith(".expert_count")
                        or key.endswith(".nextn_predict_layers")
                    ) and vtype in (0, 1, 2, 3, 4, 5, 10, 11):
                        fmt, sz = scalar_fmt[vtype]
                        raw = fh.read(sz)
                        if len(raw) != sz:
                            raise ValueError("eof")
                        val = int(struct.unpack(fmt, raw)[0])
                        prefix, field = key.rsplit(".", 1)
                        by_prefix.setdefault(prefix, {})[field] = val
                    else:
                        _skip_value(vtype)

                def _pick_metric(field: str) -> int | None:
                    if arch and field in by_prefix.get(arch, {}):
                        return by_prefix[arch][field]
                    non_aux_prefixes = ("clip.", "vision.", "audio.", "mmproj.")
                    for pref, mapping in by_prefix.items():
                        low_p = pref.lower()
                        if low_p in ("clip", "vision", "audio", "mmproj") or low_p.startswith(
                            non_aux_prefixes
                        ):
                            continue
                        if field in mapping:
                            return mapping[field]
                    return None

                block_count = _pick_metric("block_count")
                expert_count = _pick_metric("expert_count")
                nextn_layers = _pick_metric("nextn_predict_layers")

                has_ple = False
                for _ in range(tensor_count):
                    tname = _read_str(4096)
                    if tname == "per_layer_token_embd.weight":
                        has_ple = True
                        break
                    n_dims = _read_u32()
                    if n_dims > 16:
                        raise ValueError("bad n_dims")
                    skip = n_dims * 8 + 4 + 8
                    if fh.tell() + skip > file_size:
                        raise ValueError("eof")
                    fh.seek(skip, os.SEEK_CUR)

                return {
                    "arch": arch,
                    "block_count": block_count,
                    "nextn_predict_layers": nextn_layers,
                    "expert_count": expert_count,
                    "has_ple": has_ple,
                }
        except (OSError, struct.error, ValueError):
            return None

    @classmethod
    def _sibling_gguf_shards(cls, model_path: Path) -> list[Path]:
        m = re.fullmatch(r"(.+)([-_])(\d{5})-of-(\d{5})\.gguf", model_path.name, re.I)
        if not m:
            return [model_path] if (model_path.is_file() and not model_path.is_symlink()) else []
        total = int(m.group(4))
        if total <= 1 or total > 64:
            return [model_path] if (model_path.is_file() and not model_path.is_symlink()) else []
        shards: list[Path] = []
        for idx in range(1, total + 1):
            cand = model_path.with_name(f"{m.group(1)}{m.group(2)}{idx:05d}-of-{total:05d}.gguf")
            if cand.is_file() and not cand.is_symlink():
                shards.append(cand)
        return shards or ([model_path] if (model_path.is_file() and not model_path.is_symlink()) else [])

    @classmethod
    def _find_ple_shard(cls, model_path: Path) -> Path | None:
        """Locate the exact GGUF shard holding `per_layer_token_embd.weight` (supports 1, 2, or N shards)."""
        shards = cls._sibling_gguf_shards(model_path)
        if shards:
            # Check trailing shards first: shard 2..N have minimal metadata so inspection takes <1 ms.
            ordered = [s for s in shards if s != model_path] + (
                [model_path] if model_path in shards else []
            )
            parsed_any = False
            for cand in ordered:
                info = cls._inspect_gguf_header(cand)
                if info is not None:
                    parsed_any = True
                    if info.get("has_ple"):
                        return cand
            if parsed_any:
                return None
        # Fallback for minimal non-binary fixtures: 2-shard naming convention.
        m = re.fullmatch(r"(.+)([-_])00001-of-(\d{5})\.gguf", model_path.name, re.I)
        if not m or m.group(3) != "00002":
            return None
        candidate = model_path.with_name(f"{m.group(1)}{m.group(2)}00002-of-00002.gguf")
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
        return None

    @classmethod
    def _validate_strp_profile(cls, path: Path, n_layer: int, n_expert: int) -> bool:
        if not path.is_file() or path.is_symlink() or n_layer <= 0 or n_expert <= 0:
            return False
        want_slots = n_layer * n_expert
        expected_len = 24 + want_slots * 8
        try:
            if path.stat().st_size != expected_len:
                return False
            with path.open("rb") as fh:
                hdr = fh.read(24)
            if len(hdr) != 24:
                return False
            magic, ver, nl, ne, slots, n_ranked = struct.unpack("<4s5I", hdr)
            return (
                magic == b"STRP"
                and ver == 1
                and nl == n_layer
                and ne == n_expert
                and slots == want_slots
                and n_ranked == want_slots
            )
        except (OSError, struct.error):
            return False

    @classmethod
    def _write_uniform_strp_profile(cls, dest: Path, n_layer: int, n_expert: int) -> Path:
        """Write a valid STRP v1 uniform expert-cache ranking (expert-major across layers)."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink():
            raise ValueError("Strata 专家画像路径不能是符号链接")
        ranked = [(layer, expert) for expert in range(n_expert) for layer in range(n_layer)]
        table = [[-1] * n_expert for _ in range(n_layer)]
        for slot, (layer, expert) in enumerate(ranked):
            table[layer][expert] = slot
        buf = bytearray(b"STRP" + struct.pack("<5I", 1, n_layer, n_expert, len(ranked), len(ranked)))
        for layer, expert in ranked:
            buf.extend(struct.pack("<HH", layer, expert))
        row_fmt = f"<{n_expert}i"
        for layer in range(n_layer):
            buf.extend(struct.pack(row_fmt, *table[layer]))
        tmp = dest.with_name(f"{dest.name}.tmp-{os.getpid()}-{threading.get_ident()}")
        tmp.unlink(missing_ok=True)
        flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_BINARY", 0)
        )
        fd = -1
        try:
            fd = os.open(str(tmp), flags, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fd = -1
                fh.write(buf)
            os.replace(tmp, dest)
        except BaseException:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
            tmp.unlink(missing_ok=True)
            raise
        return dest

    @classmethod
    def _ensure_expert_profile(
        cls,
        control_root: Path,
        prep_root: Path,
        trunk_path: Path,
        shape: str,
    ) -> Path | None:
        """Return a geometry-verified STRP v1 expert profile required by Strata partial-VRAM serving."""
        if shape == "inkling2":
            return None
        default_geom = cls._DEFAULT_SHAPE_GEOMETRY.get(shape, (40, 256))
        n_layer, n_expert = default_geom
        info = cls._inspect_gguf_header(trunk_path)
        if info is not None:
            raw_blocks = info.get("block_count")
            n_mtp = info.get("nextn_predict_layers") or 0
            raw_experts = info.get("expert_count")
            gguf_arch = str(info.get("arch") or "").strip().lower()
            # Only Qwen4 (`qwen4exp` / `q4_lite`) embeds MTP inside `block_count` (41 = 40 + 1);
            # Qwen3.8 (`qwen35moe`/`qwen3next`) keeps MTP separate so `block_count` is already trunk layers.
            subtract_mtp = shape == "q4_lite" or gguf_arch == "qwen4exp"
            if isinstance(raw_blocks, int) and raw_blocks > 0:
                n_layer = (
                    raw_blocks - int(n_mtp)
                    if subtract_mtp and isinstance(n_mtp, int) and 0 < n_mtp < raw_blocks
                    else raw_blocks
                )
            if isinstance(raw_experts, int) and raw_experts > 0:
                n_expert = raw_experts

        bundled_candidates = (
            ("qwen4_strp_ranks.bin",)
            if shape == "q4_lite"
            else ("expert-profile.bin", "expert-profile-coder.bin")
        )
        data_dir = control_root / "data"
        for name in bundled_candidates:
            cand = data_dir / name
            if cls._validate_strp_profile(cand, n_layer, n_expert):
                return cand

        out = prep_root / f"expert-profile-{n_layer}x{n_expert}.bin"
        if cls._validate_strp_profile(out, n_layer, n_expert):
            return out
        return cls._write_uniform_strp_profile(out, n_layer, n_expert)

    @classmethod
    def _supports_direct_io(cls, path: Path | None) -> bool:
        """Pre-flight check whether the backing filesystem accepts O_DIRECT reads on `path`."""
        o_direct = getattr(os, "O_DIRECT", 0)
        if not o_direct or path is None or path.is_symlink() or not path.is_file():
            return True
        flags = os.O_RDONLY | o_direct | getattr(os, "O_NOFOLLOW", 0)
        fd = -1
        try:
            fd = os.open(str(path), flags)
            return True
        except OSError as exc:
            unsupported = {
                errno.EINVAL,
                errno.EOPNOTSUPP,
                getattr(errno, "ENOTSUP", errno.EOPNOTSUPP),
                errno.EPERM,
            }
            if exc.errno in unsupported:
                return False
            return True
        finally:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass

    @classmethod
    def _kv_resident_tokens(
        cls,
        *,
        gpu_total_mib: int,
        host_ram_avail_mib: int,
        ctx: int,
        kv_strata: str,
        full_vram: bool,
    ) -> int | None:
        """Compute Strata `--kv-resident` window (min 20480) to keep long-context KV from starving VRAM experts."""
        if ctx < 65536 or gpu_total_mib <= 0 or host_ram_avail_mib < 16384:
            return None
        bytes_per_tok = cls._STRATA_KV_BYTES_PER_TOK.get(kv_strata, 11840)
        kv_ram_mib = (ctx * bytes_per_tok) / (1024.0 * 1024.0)
        if kv_ram_mib + 6144.0 >= host_ram_avail_mib:
            return None
        if gpu_total_mib <= 25088:
            return 32768
        if (not full_vram and ctx >= 65536) or ctx >= 131072:
            return 32768
        return None

    @classmethod
    def _ram_expert_flags(
        cls,
        *,
        trunk_bytes: int,
        host_ram_avail_mib: int,
        kv_ram_mib: float,
    ) -> list[str]:
        """Bound Strata's host-RAM expert arena so it never stalls or OOMs on constrained hosts."""
        if host_ram_avail_mib <= 0 or trunk_bytes <= 0:
            return ["--ram-keep-gib", "4"] if host_ram_avail_mib > 0 else []
        trunk_mib = trunk_bytes / (1024.0 * 1024.0)
        avail_for_experts_mib = host_ram_avail_mib - kv_ram_mib - 6144.0
        if trunk_mib <= max(0.0, avail_for_experts_mib):
            # Keep 4 GiB live headroom so Strata auto-switches off the full arena if host RAM tightens.
            return ["--ram-keep-gib", "4"]
        budget_gib = int(avail_for_experts_mib // 1024.0)
        if budget_gib >= 8:
            return ["--mmap-experts", "--resident-budget-gib", str(budget_gib)]
        return ["--mmap-experts"]

    @classmethod
    def _find_tool(cls, control_root: Path, rel_name: str) -> Path | None:
        direct = control_root / "tools" / rel_name
        if direct.is_file() and not direct.is_symlink():
            return direct
        for hit in sorted(control_root.rglob(rel_name)):
            if hit.is_file() and not hit.is_symlink():
                return hit
        return None

    @classmethod
    def prepare_gguf_workspace(
        cls,
        runtime: Any,
        task: Any,
        control_root: Path,
        model: Any,
        model_path: Path,
        shape: str,
    ) -> dict[str, Path | None]:
        """Prepare cached Strata trunk/pack/profile view for GGUF models without mutating source shards."""
        prep_root = runtime.root / "engine" / "strata-prep" / model.id
        prep_root.mkdir(parents=True, exist_ok=True)
        src_size = 0
        try:
            src_stat = model_path.stat()
            src_size = int(src_stat.st_size)
            source_sig = f"{model_path.name}:{src_size}:{int(src_stat.st_mtime)}"
        except OSError:
            source_sig = model_path.name

        py_exe = cls._python_executable(control_root)
        using_bundled_py = py_exe != sys.executable
        prep_env = colabone_sanitized_subprocess_env(
            strip_keys=(
                ("PYTHONHOME", "VIRTUAL_ENV", "PYTHONUSERBASE", "PYTHONPATH")
                if using_bundled_py
                else ("PYTHONHOME",)
            )
        )
        if using_bundled_py:
            prep_env["PYTHONPATH"] = str(control_root)
        else:
            py_parts = [str(control_root)]
            if prep_env.get("PYTHONPATH"):
                py_parts.append(prep_env["PYTHONPATH"])
            prep_env["PYTHONPATH"] = ":".join(py_parts)

        # Inkling-2-Mini runs directly on `strata-inkling --native <gguf>` without split/iq_pack/STRP profile.
        if shape == "inkling2":
            tokenizer_dir: Path | None = None
            cand_tok = prep_root / "tokenizer"
            if (cand_tok / "vocab.json").is_file() or (cand_tok / "tokenizer.json").is_file():
                tokenizer_dir = cand_tok
            else:
                model_dir = model_path.parent
                if (model_dir / "tokenizer.json").is_file() and (model_dir / "chat_template.jinja").is_file():
                    ink_tok_tool = cls._find_tool(control_root, "inkling_tokenizer.py")
                    if ink_tok_tool is not None:
                        try:
                            rc, _out = _run_cancellable_subprocess(
                                [
                                    py_exe,
                                    "-c",
                                    (
                                        "import pathlib, sys; "
                                        "sys.path.insert(0, str(pathlib.Path(sys.argv[1]).parent)); "
                                        "import inkling_tokenizer; "
                                        "inkling_tokenizer.convert_files(pathlib.Path(sys.argv[2]), "
                                        "pathlib.Path(sys.argv[3]), pathlib.Path(sys.argv[4]))"
                                    ),
                                    str(ink_tok_tool),
                                    str(model_dir / "tokenizer.json"),
                                    str(model_dir / "chat_template.jinja"),
                                    str(cand_tok),
                                ],
                                task=task,
                                timeout=60,
                                timeout_error="Strata Inkling 分词器构建超时",
                                env=prep_env,
                            )
                            if rc == 0 and (cand_tok / "vocab.json").is_file():
                                tokenizer_dir = cand_tok
                        except Exception:
                            tokenizer_dir = None
            return {
                "trunk": model_path,
                "ple_shard": None,
                "pack": None,
                "tokenizer": tokenizer_dir,
                "expert_profile": None,
            }

        ple_shard = cls._find_ple_shard(model_path) if shape in ("q4_lite", "qwen38") else None
        trunk_path = model_path
        if shape == "q4_lite":
            split_tool = cls._find_tool(control_root, "qwen4_split_gguf.py")
            if split_tool is not None:
                candidate_trunk = prep_root / "trunk40.gguf"
                trunk_stamp = prep_root / "trunk40.stamp.json"
                reuse_trunk = False
                if candidate_trunk.is_file() and trunk_stamp.is_file():
                    try:
                        reuse_trunk = (
                            json.loads(trunk_stamp.read_text(encoding="utf-8")).get("source")
                            == source_sig
                        )
                    except (OSError, ValueError):
                        reuse_trunk = False
                if not reuse_trunk:
                    if src_size > 0:
                        try:
                            free_bytes = shutil.disk_usage(prep_root).free
                        except OSError:
                            free_bytes = 0
                        required_bytes = src_size + 2 * 1024**3
                        if free_bytes > 0 and free_bytes < required_bytes:
                            raise RuntimeError(
                                "远端磁盘剩余空间不足以构建 Strata 主干视图，将自动回退至 llama.cpp"
                            )
                    tmp_trunk = prep_root / "trunk40.tmp.gguf"
                    tmp_trunk.unlink(missing_ok=True)
                    task.note("首次使用 Strata，正在切分 Qwen4 主干视图（一次性缓存）…")
                    task.update(message="切分 Strata 主干视图（一次性缓存）")
                    try:
                        rc, out = _run_cancellable_subprocess(
                            [
                                py_exe,
                                str(split_tool),
                                "--gguf",
                                str(model_path),
                                "--out",
                                str(tmp_trunk),
                            ],
                            task=task,
                            timeout=900,
                            timeout_error="Strata 主干视图切分超时",
                            env=prep_env,
                        )
                        if rc != 0:
                            tail = (out or "").strip()[-300:]
                            raise RuntimeError(f"Strata 主干切分失败（退出码 {rc}）：{tail}")
                        os.replace(tmp_trunk, candidate_trunk)
                    except BaseException:
                        tmp_trunk.unlink(missing_ok=True)
                        raise
                    atomic_json(trunk_stamp, {"source": source_sig})
                trunk_path = candidate_trunk

        pack_dir: Path | None = None
        tokenizer_dir = None
        pack_tool = cls._find_tool(control_root, "iq_pack.py")
        if pack_tool is not None:
            candidate_pack = prep_root / "pack"
            pack_stamp = prep_root / "pack.stamp.json"
            reuse_pack = False
            if (candidate_pack / "native_experts.txt").is_file() and pack_stamp.is_file():
                try:
                    reuse_pack = (
                        json.loads(pack_stamp.read_text(encoding="utf-8")).get("source")
                        == source_sig
                    )
                except (OSError, ValueError):
                    reuse_pack = False
            if not reuse_pack:
                shutil.rmtree(candidate_pack, ignore_errors=True)
                pack_stamp.unlink(missing_ok=True)
                task.note("正在构建 Strata 专家索引与分词器缓存（一次性）…")
                task.update(message="构建 Strata 专家索引与分词器")
                try:
                    rc, out = _run_cancellable_subprocess(
                        [
                            py_exe,
                            str(pack_tool),
                            "--gguf",
                            str(trunk_path),
                            "--out",
                            str(candidate_pack),
                            "--compat-bf16",
                        ],
                        task=task,
                        timeout=600,
                        timeout_error="Strata 专家索引构建超时",
                        env=prep_env,
                    )
                    if rc != 0:
                        tail = (out or "").strip()[-300:]
                        raise RuntimeError(f"Strata 专家索引构建失败（退出码 {rc}）：{tail}")
                except BaseException:
                    shutil.rmtree(candidate_pack, ignore_errors=True)
                    raise
                atomic_json(pack_stamp, {"source": source_sig})
            pack_dir = candidate_pack
            tok_cand = candidate_pack / "tokenizer"
            if tok_cand.is_dir():
                tokenizer_dir = tok_cand

        expert_profile = cls._ensure_expert_profile(control_root, prep_root, trunk_path, shape)

        return {
            "trunk": trunk_path,
            "ple_shard": ple_shard,
            "pack": pack_dir,
            "tokenizer": tokenizer_dir,
            "expert_profile": expert_profile,
        }

    @classmethod
    def _map_kv_quant(cls, kv_mode: str, shape: str = "q4_lite") -> str:
        # Real `strata` GGUF `--kv` choices: int8, fp16, k8v4, fp8, q4_0.
        # Real `strata-inkling` CUDA `--kv` choices: fp16, fp8, k8v8, k8v4 (no int8/q4_0).
        if shape == "inkling2":
            return {
                "bf16": "fp16",
                "q8_0": "fp8",
                "seal4": "k8v4",
                "seal3": "k8v4",
                "seal2": "k8v4",
                "q4_0": "k8v4",
            }.get(kv_mode, "fp8")
        return {
            "bf16": "fp16",
            "q8_0": "int8",
            "seal4": "k8v4",
            "seal3": "q4_0",
            "seal2": "q4_0",
            "q4_0": "q4_0",
        }.get(kv_mode, "int8")

    @classmethod
    def build_launch_plans(
        cls,
        runtime: Any,
        control_root: Path,
        engine_bin: Path,
        engine_version: str,
        shape: str,
        model: Any,
        workspace: Mapping[str, Path | None],
        gpu: Mapping[str, Any],
        recommendation: Mapping[str, Any],
        *,
        base_env: dict[str, str],
        engine_base: Path,
        task: Any = None,
    ) -> list[ColabOneEngineLaunchPlan]:
        py_exe = cls._python_executable(control_root)
        using_bundled_py = py_exe != sys.executable
        env = _build_env_with_lib_dirs(base_env, engine_bin, engine_base)
        if using_bundled_py:
            for k in ("PYTHONHOME", "VIRTUAL_ENV", "PYTHONUSERBASE"):
                env.pop(k, None)
            env["PYTHONPATH"] = str(control_root)
        else:
            py_parts = [str(control_root)]
            if env.get("PYTHONPATH"):
                py_parts.append(env["PYTHONPATH"])
            env["PYTHONPATH"] = ":".join(py_parts)
        env.setdefault("STRATA_ARENA_RAM_WAIT_S", "10")

        ctx = int(model.context_length)
        rec_kv = str(recommendation.get("kv_cache_mode") or "q8_0")
        full_vram = bool(recommendation.get("full_vram", False))
        tuning = recommendation.get("tuning") or {}
        ple_io = str(tuning.get("strata_ple_io") or "auto").strip().lower()
        if ple_io not in ("direct", "auto", "ram", "mmap"):
            ple_io = "auto"

        trunk = workspace.get("trunk")
        if trunk is None:
            raise RuntimeError("Strata 缺少主干模型路径")
        ple_shard = workspace.get("ple_shard")
        pack_dir = workspace.get("pack")
        tokenizer_dir = workspace.get("tokenizer")
        expert_profile = workspace.get("expert_profile")
        if expert_profile is None and shape in ("q4_lite", "qwen38"):
            prep_root = runtime.root / "engine" / "strata-prep" / model.id
            expert_profile = cls._ensure_expert_profile(control_root, prep_root, trunk, shape)

        if ple_shard is not None and ple_io == "direct" and not cls._supports_direct_io(ple_shard):
            ple_io = "mmap"
            if task is not None:
                task.note(
                    "当前文件系统不支持 O_DIRECT 直读，Strata PLE 自动切换为 mmap 映射模式",
                    "warning",
                )

        gpu_total_mib = int(gpu.get("total_mib") or 0)
        rec_gpu = recommendation.get("gpu") or {}
        mem_info = recommendation.get("memory") or {}
        host_ram_avail_mib = 0
        if isinstance(rec_gpu, Mapping) and int(rec_gpu.get("host_ram_avail_mib") or 0) > 0:
            host_ram_avail_mib = int(rec_gpu["host_ram_avail_mib"])
        elif isinstance(mem_info, Mapping) and int(mem_info.get("host_ram_avail_mib") or 0) > 0:
            host_ram_avail_mib = int(mem_info["host_ram_avail_mib"])
        elif callable(getattr(runtime, "host_memory_mib", None)):
            try:
                host_ram_avail_mib = int(runtime.host_memory_mib() or 0)
            except Exception:
                host_ram_avail_mib = 0

        trunk_siblings = cls._sibling_gguf_shards(trunk)
        is_multi_shard_trunk = len(trunk_siblings) > 1
        trunk_bytes = 0
        trunk_shard_paths: list[str] = []
        try:
            ple_resolved = ple_shard.resolve() if ple_shard is not None else None
        except OSError:
            ple_resolved = ple_shard
        for shard_p in trunk_siblings:
            try:
                if ple_resolved is not None and len(trunk_siblings) > 1:
                    try:
                        if shard_p.resolve() == ple_resolved:
                            continue
                    except OSError:
                        if shard_p == ple_shard:
                            continue
                if shard_p.is_file() and not shard_p.is_symlink():
                    trunk_bytes += int(shard_p.stat().st_size)
                    trunk_shard_paths.append(str(shard_p))
            except OSError:
                continue
        if trunk_bytes < 1024 * 1024:
            est_active_mib = (
                float(mem_info.get("active_weight_mib") or 0)
                if isinstance(mem_info, Mapping)
                else 0.0
            )
            if est_active_mib > 0:
                trunk_bytes = int(est_active_mib * 1024 * 1024)

        arch_tag = cls._ARCH_BY_SHAPE.get(shape, "qwen4exp_q4_lite")
        cfg_dir = runtime.root / "engine" / "strata-configs"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        log_dir = runtime.root / "engine" / "strata-logs"
        log_dir.mkdir(parents=True, exist_ok=True)

        def _make_plan_cmd(
            *,
            plan_idx: int,
            kv_strata: str,
            ctx_size: int,
            vram_reserve_mib: int,
            ple_io_mode: str,
            enable_kv_resident: bool = True,
        ) -> tuple[list[str], Path, bool]:
            engine_log_path = log_dir / f"strata-{model.id}-plan{plan_idx}.log"
            engine_args: list[str] = []
            if shape == "inkling2":
                engine_args.extend(
                    [
                        "--native",
                        str(trunk),
                        "--max-context",
                        str(ctx_size),
                        "--kv",
                        kv_strata,
                        "--draft",
                        "off",
                    ]
                )
            else:
                if pack_dir is not None:
                    engine_args.extend(["--pack", str(pack_dir)])
                engine_args.extend(["--native", str(trunk)])
                # Single-shard trunk views (q4_lite trunk40.gguf) require --native-dense-gguf;
                # multi-shard qwen38 GGUFs discover sibling shards natively from --native.
                if shape == "q4_lite" or not is_multi_shard_trunk:
                    engine_args.extend(["--native-dense-gguf", str(trunk)])
                if ple_shard is not None:
                    engine_args.extend(["--ple-gguf", str(ple_shard)])
                    if ple_io_mode in ("direct", "mmap", "ram"):
                        engine_args.extend(["--ple-io", ple_io_mode])
                if expert_profile is not None:
                    engine_args.extend(["--expert-profile", str(expert_profile)])
                kv_res = (
                    cls._kv_resident_tokens(
                        gpu_total_mib=gpu_total_mib,
                        host_ram_avail_mib=host_ram_avail_mib,
                        ctx=ctx_size,
                        kv_strata=kv_strata,
                        full_vram=full_vram,
                    )
                    if enable_kv_resident
                    else None
                )
                kv_ram_mib = (
                    (ctx_size * cls._STRATA_KV_BYTES_PER_TOK.get(kv_strata, 11840)) / (1024.0 * 1024.0)
                    if kv_res is not None
                    else 0.0
                )
                ram_flags = cls._ram_expert_flags(
                    trunk_bytes=trunk_bytes,
                    host_ram_avail_mib=host_ram_avail_mib,
                    kv_ram_mib=kv_ram_mib,
                )
                engine_args.extend(
                    [
                        "--expert-cache",
                        "auto",
                        "--prefill",
                        "4096",
                        "--vram-reserve-mib",
                        str(vram_reserve_mib),
                        "--kv",
                        kv_strata,
                        "--max-context",
                        str(ctx_size),
                    ]
                )
                if kv_res is not None:
                    engine_args.extend(["--kv-resident", str(kv_res)])
                if ram_flags:
                    engine_args.extend(ram_flags)
                # Native pack requires `--spec >= 2` even for plain decode without an MTP sidecar.
                engine_args.extend(["--spec", "2"])

            cfg_obj: dict[str, Any] = {
                "exe": str(engine_bin),
                "backend": "cuda",
                "lib_dirs": [str(engine_bin.parent)],
                "arch": arch_tag,
                "model_name": model.id,
                "host": "127.0.0.1",
                "log": str(engine_log_path),
                "sampling": {
                    "temperature": round(float(getattr(model, "temperature", 0.7)), 3),
                },
                "args": engine_args,
            }
            if shape == "inkling2":
                cfg_obj["drafting"] = "off"
            if tokenizer_dir is not None:
                cfg_obj["tokenizer"] = str(tokenizer_dir)
            cfg_path = cfg_dir / f"strata-{model.id}-plan{plan_idx}.json"
            atomic_json(cfg_path, cfg_obj)
            cmd = [
                py_exe,
                "-m",
                "serve.server",
                "--engine",
                "strata",
                "--config",
                str(cfg_path),
                "--host",
                "127.0.0.1",
                "--port",
                "8081",
                "--no-api-key",
                "--offline",
            ]
            if tokenizer_dir is not None:
                cmd.extend(["--tokenizer", str(tokenizer_dir)])
            return cmd, engine_log_path, ("--mmap-experts" in engine_args)

        primary_kv = cls._map_kv_quant(rec_kv, shape=shape)
        ple_tag = "零内存 PLE 直读" if (ple_shard is not None and ple_io == "direct") else "自适应 PLE"
        ple_shard_str = str(ple_shard) if ple_shard is not None else ""
        plans: list[ColabOneEngineLaunchPlan] = []
        cmd1, log1, mmap1 = _make_plan_cmd(
            plan_idx=1,
            kv_strata=primary_kv,
            ctx_size=ctx,
            vram_reserve_mib=512,
            ple_io_mode=ple_io,
            enable_kv_resident=True,
        )
        plans.append(
            ColabOneEngineLaunchPlan(
                engine_id=cls.engine_id,
                engine_version=engine_version,
                label=f"Strata 装载（{ple_tag} · KV {primary_kv} · 热专家缓存）",
                args=cmd1,
                env=env,
                effective_ctx=ctx,
                speculative_mode="off",
                kv_cache_mode=rec_kv,
                needs_hybrid=not full_vram,
                extra={
                    "attention_backend": "strata_cuda",
                    "ple_io": ple_io,
                    "engine_stderr_log": str(log1),
                    "mmap_experts": mmap1,
                    "ple_shard_path": ple_shard_str,
                    "trunk_paths": list(trunk_shard_paths),
                },
            )
        )

        # Plan 2: Tighter KV without pinned-RAM KV streaming (recovers cleanly from RLIMIT_MEMLOCK or VRAM pressure).
        if shape == "inkling2":
            tight_kv = "k8v4" if primary_kv != "k8v4" else "fp8"
            tight_kv_mode = "seal4" if tight_kv == "k8v4" else "q8_0"
            ctx_p2 = min(ctx, 131072) if primary_kv == "k8v4" else ctx
        else:
            tight_kv = "q4_0"
            tight_kv_mode = "q4_0"
            ctx_p2 = min(ctx, 131072) if primary_kv == "q4_0" else ctx
        cmd2, log2, mmap2 = _make_plan_cmd(
            plan_idx=2,
            kv_strata=tight_kv,
            ctx_size=ctx_p2,
            vram_reserve_mib=1024,
            ple_io_mode=ple_io,
            enable_kv_resident=False,
        )
        plans.append(
            ColabOneEngineLaunchPlan(
                engine_id=cls.engine_id,
                engine_version=engine_version,
                label=f"Strata 紧凑装载（{ple_tag} · KV {tight_kv}）",
                args=cmd2,
                env=env,
                effective_ctx=ctx_p2,
                speculative_mode="off",
                kv_cache_mode=tight_kv_mode,
                needs_hybrid=not full_vram,
                extra={
                    "attention_backend": "strata_cuda",
                    "ple_io": ple_io,
                    "engine_stderr_log": str(log2),
                    "mmap_experts": mmap2,
                    "ple_shard_path": ple_shard_str,
                    "trunk_paths": list(trunk_shard_paths),
                },
            )
        )

        # Plan 3: Compatibility fallback with bounded 32K context, standard 8-bit KV, and
        # mmap PLE fallback only when host RAM can safely hold mmap (preserving direct on tight-RAM hosts like T4).
        safe_ctx = min(ctx, 32768)
        compat_kv = "fp8" if shape == "inkling2" else "int8"
        compat_ple_io = (
            "mmap"
            if (ple_io == "direct" and host_ram_avail_mib >= 24576)
            else ple_io
        )
        cmd3, log3, mmap3 = _make_plan_cmd(
            plan_idx=3,
            kv_strata=compat_kv,
            ctx_size=safe_ctx,
            vram_reserve_mib=1024,
            ple_io_mode=compat_ple_io,
            enable_kv_resident=False,
        )
        plans.append(
            ColabOneEngineLaunchPlan(
                engine_id=cls.engine_id,
                engine_version=engine_version,
                label=f"Strata 稳定兼容装载（{max(1, (safe_ctx + 512) // 1024)}K · KV {compat_kv}）",
                args=cmd3,
                env=env,
                effective_ctx=safe_ctx,
                speculative_mode="off",
                kv_cache_mode="q8_0",
                needs_hybrid=not full_vram,
                extra={
                    "attention_backend": "strata_cuda",
                    "ple_io": compat_ple_io,
                    "engine_stderr_log": str(log3),
                    "mmap_experts": mmap3,
                    "ple_shard_path": ple_shard_str,
                    "trunk_paths": list(trunk_shard_paths),
                },
            )
        )
        return plans

    @classmethod
    def is_fatal_error(cls, log_text: str) -> bool:
        low = (log_text or "").lower()
        return any(tok in low for tok in cls.FATAL_MARKERS)


class ColabOneSGLangAdapter:
    """Adapter for SGLang production serving (RadixAttention + DFlash2 + Continuous Batching)."""

    engine_id = "sglang"

    FATAL_MARKERS = (
        "unsupported model",
        "not a valid model",
        "unrecognized model",
        "module 'sglang' not found",
        "no module named 'sglang'",
    )

    @classmethod
    def prepare(cls, runtime: Any, task: Any) -> tuple[Path, str]:
        catalog = load_colabone_engine_catalog(runtime.catalog)
        spec = catalog["engines"].get("sglang") or {}
        tag = str(spec.get("tag") or "1.0.1")
        pip_packages = list(spec.get("pip_packages") or [f"sglang=={tag}"])
        env_dir = runtime.root / "engine" / f"sglang-{tag}"
        py_bin = env_dir / "bin" / "python"
        if (env_dir / ".complete").exists() and py_bin.is_file():
            task.note(f"复用远端已安装的 SGLang {tag} 独立环境")
            return py_bin, tag

        task.note(f"首次装载，准备远端 SGLang {tag} 隔离运行环境（复用宿主机 PyTorch/CUDA）")
        task.update(message=f"安装远端 SGLang {tag} 推理环境")
        env_dir.mkdir(parents=True, exist_ok=True)

        clean_env = colabone_sanitized_subprocess_env(strip_prefixes=("PIP_",))
        # Build isolated venv reusing system PyTorch/CUDA without polluting the control service.
        if not py_bin.is_file():
            subprocess.run(
                [sys.executable, "-m", "venv", "--without-pip", str(env_dir)],
                check=True,
                capture_output=True,
                text=True,
                timeout=120,
                env=clean_env,
            )
        site_candidates = sorted((env_dir / "lib").glob("python*/site-packages"))
        if not site_candidates:
            raise RuntimeError("SGLang 虚拟环境缺少 site-packages 目录")
        child_site = site_candidates[0]

        from server.tts_environment import (
            colabone_collect_shared_torch,
            colabone_link_shared_torch,
            colabone_seed_pip,
        )

        shared = colabone_collect_shared_torch(required=False)
        if shared:
            colabone_link_shared_torch(child_site, shared)
        colabone_seed_pip(child_site)

        task.check()
        task.note(f"正在安装 SGLang 依赖：{', '.join(pip_packages)}")
        constraints_path: Path | None = None
        try:
            pip_cmd = [
                str(py_bin),
                "-m",
                "pip",
                "install",
                "--no-input",
                "--disable-pip-version-check",
                "--upgrade-strategy",
                "only-if-needed",
            ]
            if shared:
                fd, tmp_name = tempfile.mkstemp(
                    prefix="colabone-sglang-constraints-", suffix=".txt"
                )
                constraints_path = Path(tmp_name)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as cf:
                        for dist in shared:
                            cf.write(f"{dist.name}=={dist.version}\n")
                except BaseException:
                    constraints_path.unlink(missing_ok=True)
                    raise
                pip_cmd.extend(["-c", str(constraints_path)])
            pip_cmd.extend(pip_packages)
            rc, pip_out = _run_cancellable_subprocess(
                pip_cmd,
                task=task,
                timeout=900,
                timeout_error="SGLang 环境安装超时，请稍后重试",
                env=clean_env,
            )
            if rc != 0:
                err_tail = (pip_out or "").strip()[-400:]
                raise RuntimeError(f"SGLang 环境安装失败（退出码 {rc}）：{err_tail}")
        finally:
            if constraints_path is not None:
                constraints_path.unlink(missing_ok=True)

        check_rc, check_out = _run_cancellable_subprocess(
            [
                str(py_bin),
                "-c",
                "import sglang, sglang.srt.entrypoints.http_server; print(sglang.__version__)",
            ],
            task=task,
            timeout=30,
            timeout_error="SGLang 导入自检超时",
            env=clean_env,
        )
        if check_rc != 0:
            err_tail = (check_out or "").strip()[-240:]
            raise RuntimeError(
                f"SGLang 安装完成但导入自检失败：{err_tail}"
                if err_tail
                else "SGLang 安装完成但导入自检失败"
            )

        (env_dir / ".complete").write_text(tag, encoding="utf-8")
        task.note(f"SGLang {tag} 隔离推理环境准备完成")
        return py_bin, tag

    @classmethod
    def _parsers_for_family(cls, arch_family: str) -> tuple[str, str]:
        if arch_family in ("qwen4-35b-a3b", "qwen4"):
            return ("qwen4", "qwen4")
        if arch_family in ("qwen3.8", "qwen"):
            return ("qwen3", "qwen25")
        if arch_family in ("deepseek-v3", "deepseek-v4"):
            return ("deepseek-r1", "deepseekv3")
        return ("", "")

    @classmethod
    def build_launch_plans(
        cls,
        python_bin: Path,
        engine_version: str,
        model: Any,
        model_path: Path,
        gpu: Mapping[str, Any],
        recommendation: Mapping[str, Any],
        *,
        drafter_dir: Path | None,
        base_env: dict[str, str],
    ) -> list[ColabOneEngineLaunchPlan]:
        env = dict(base_env)
        env.setdefault("TOKENIZERS_PARALLELISM", "false")
        profile = infer_colabone_model_profile(model)
        model_dir = model_path.parent
        has_custom_py = any(model_dir.glob("*.py"))
        ctx = int(model.context_length)
        rec_spec = str(recommendation.get("speculative_mode") or "off")
        rec_kv = str(recommendation.get("kv_cache_mode") or "bf16")
        drafter_id = str(recommendation.get("drafter_id") or "")
        cap = normalize_colabone_compute_cap(gpu.get("compute_cap"), str(gpu.get("name") or ""))
        supports_fp8_kv = compute_cap_tuple(cap) >= (8, 9)
        tuning = recommendation.get("tuning") or {}
        attn_backend = str(tuning.get("attention_backend") or ("fa3" if compute_cap_tuple(cap) == (9, 0) else "flashinfer"))
        primary_mem_frac = float(tuning.get("sglang_mem_fraction") or 0.86)
        chunked_prefill = int(tuning.get("sglang_chunked_prefill") or 8192)
        reasoning_parser, tool_parser = cls._parsers_for_family(profile["arch_family"])

        def _make_cmd(
            *,
            mem_fraction: float,
            spec_mode: str,
            kv_mode: str,
            ctx_size: int,
            use_block_verify: bool = True,
            attention_backend: str = attn_backend,
            sampling_backend: str = "",
            include_parsers: bool = True,
            max_running_requests: int | None = None,
        ) -> list[str]:
            cmd = [
                str(python_bin),
                "-m",
                "sglang.launch_server",
                "--model-path",
                str(model_dir),
                "--served-model-name",
                model.id,
                "--host",
                "127.0.0.1",
                "--port",
                "8081",
                "--context-length",
                str(ctx_size),
                "--mem-fraction-static",
                f"{mem_fraction:.2f}",
                "--chunked-prefill-size",
                str(chunked_prefill),
            ]
            if max_running_requests is not None and max_running_requests > 0:
                cmd.extend(["--max-running-requests", str(max_running_requests)])
            if attention_backend:
                cmd.extend(["--attention-backend", attention_backend])
            if sampling_backend:
                cmd.extend(["--sampling-backend", sampling_backend])
            if kv_mode == "q8_0" and supports_fp8_kv:
                cmd.extend(["--kv-cache-dtype", "fp8_e4m3"])
            if include_parsers and reasoning_parser:
                cmd.extend(["--reasoning-parser", reasoning_parser])
            if include_parsers and tool_parser:
                cmd.extend(["--tool-call-parser", tool_parser])
            if has_custom_py:
                cmd.append("--trust-remote-code")
            if spec_mode == "dflash2" and drafter_dir is not None:
                cmd.extend(
                    [
                        "--speculative-algorithm",
                        "DFLASH",
                        "--speculative-draft-model-path",
                        str(drafter_dir),
                        "--speculative-dflash-block-size",
                        "8",
                        "--speculative-draft-kv-cache-dtype",
                        "bf16",
                    ]
                )
                if use_block_verify:
                    cmd.append("--speculative-use-block-verification")
            elif spec_mode == "mtp" and profile["has_native_mtp"]:
                cmd.extend(
                    [
                        "--speculative-algorithm",
                        "NEXTN",
                        "--speculative-num-steps",
                        "3",
                        "--speculative-eagle-topk",
                        "1",
                        "--speculative-num-draft-tokens",
                        "4",
                    ]
                )
            return cmd

        primary_spec = "off"
        if rec_spec == "dflash2" and drafter_dir is not None:
            primary_spec = "dflash2"
        elif rec_spec in ("dflash2", "mtp") and profile["has_native_mtp"]:
            primary_spec = "mtp"

        effective_parallel = max(1, min(64, int(recommendation.get("parallel_slots") or 8)))
        parallel_suffix = f" · {effective_parallel} 并发" if effective_parallel > 1 else ""
        plans: list[ColabOneEngineLaunchPlan] = []
        spec_tag = (
            "DFlash2 块验证"
            if primary_spec == "dflash2"
            else ("NEXTN 原生 MTP" if primary_spec == "mtp" else "标准解码")
        )
        kv_tag = "FP8 KV" if (rec_kv == "q8_0" and supports_fp8_kv) else "BF16 高精度 KV"
        backend_tag = "FA3" if attn_backend == "fa3" else "FlashInfer"

        plans.append(
            ColabOneEngineLaunchPlan(
                engine_id=cls.engine_id,
                engine_version=engine_version,
                label=f"SGLang RadixAttention 装载（{backend_tag} · {spec_tag} · {kv_tag}{parallel_suffix} · 连续批处理）",
                args=_make_cmd(
                    mem_fraction=primary_mem_frac,
                    spec_mode=primary_spec,
                    kv_mode=rec_kv,
                    ctx_size=ctx,
                    use_block_verify=True,
                    max_running_requests=effective_parallel,
                ),
                env=env,
                effective_ctx=ctx,
                speculative_mode=primary_spec,
                drafter_id=drafter_id if primary_spec == "dflash2" else "",
                kv_cache_mode=rec_kv,
                parallel_slots=effective_parallel,
                kv_pool_tokens=ctx,
                needs_hybrid=False,
                startup_timeout_seconds=900,
                extra={"attention_backend": attn_backend},
            )
        )

        # Plan 2: Tighter static memory fraction (and drop block-verify / optional FA3 fallback for resilience).
        tight_kv = "q8_0" if supports_fp8_kv else "bf16"
        tight_mem = max(0.75, round(primary_mem_frac - 0.08, 2))
        tight_parallel = min(effective_parallel, 16)
        plans.append(
            ColabOneEngineLaunchPlan(
                engine_id=cls.engine_id,
                engine_version=engine_version,
                label=f"SGLang 紧凑显存装载（mem={tight_mem:.2f} · {spec_tag}）",
                args=_make_cmd(
                    mem_fraction=tight_mem,
                    spec_mode=primary_spec,
                    kv_mode=tight_kv,
                    ctx_size=ctx,
                    use_block_verify=False,
                    attention_backend="",
                    max_running_requests=tight_parallel,
                ),
                env=env,
                effective_ctx=ctx,
                speculative_mode=primary_spec,
                drafter_id=drafter_id if primary_spec == "dflash2" else "",
                kv_cache_mode=tight_kv,
                parallel_slots=tight_parallel,
                kv_pool_tokens=ctx,
                needs_hybrid=False,
                startup_timeout_seconds=900,
            )
        )

        # Plan 3: Universal Triton + PyTorch sampling safety fallback without speculative decoding or custom parsers.
        safe_ctx = min(ctx, 32768)
        safe_parallel = min(effective_parallel, 4)
        plans.append(
            ColabOneEngineLaunchPlan(
                engine_id=cls.engine_id,
                engine_version=engine_version,
                label=f"SGLang 通用兼容兜底装载（{safe_ctx // 1024}K · Triton · 无投机）",
                args=_make_cmd(
                    mem_fraction=0.80,
                    spec_mode="off",
                    kv_mode=tight_kv,
                    ctx_size=safe_ctx,
                    use_block_verify=False,
                    attention_backend="triton",
                    sampling_backend="pytorch",
                    include_parsers=False,
                    max_running_requests=None,
                ),
                env=env,
                effective_ctx=safe_ctx,
                speculative_mode="off",
                drafter_id="",
                kv_cache_mode=tight_kv,
                parallel_slots=safe_parallel,
                kv_pool_tokens=safe_ctx,
                needs_hybrid=False,
                startup_timeout_seconds=900,
                extra={"attention_backend": "triton"},
            )
        )
        return plans

    @classmethod
    def is_fatal_error(cls, log_text: str) -> bool:
        low = (log_text or "").lower()
        return any(tok in low for tok in cls.FATAL_MARKERS)


class ColabOneLlamaCppAdapter:
    """Enhanced llama.cpp adapter with Native MTP, PR #29887 MoE LRU cache, and Qwen4 PLE."""

    engine_id = "llama_cpp"

    @classmethod
    def prepare(cls, runtime: Any, task: Any) -> tuple[Path, str]:
        catalog = load_colabone_engine_catalog(runtime.catalog)
        tag = str(catalog["engines"]["llama_cpp"].get("tag") or catalog["tag"] or "b13747")
        binary = runtime.prepare_engine(task)
        return binary, tag

    @classmethod
    def build_launch_plans(
        cls,
        runtime: Any,
        binary: Path,
        engine_version: str,
        model: Any,
        model_path: Path,
        gpu: Mapping[str, Any],
        recommendation: Mapping[str, Any],
        *,
        base_env: dict[str, str],
        engine_base: Path,
    ) -> tuple[bool, list[ColabOneEngineLaunchPlan]]:
        env = _build_env_with_lib_dirs(base_env, binary, engine_base)
        needs_hybrid, raw_plans = runtime._build_llama_load_plans(
            binary, model, model_path, dict(gpu)
        )
        rec_tuning = recommendation.get("tuning") if isinstance(recommendation, Mapping) else {}
        kv_per_slot_dedicated = bool(
            (rec_tuning or {}).get("llama_kv_per_slot_dedicated", False)
        )
        plans: list[ColabOneEngineLaunchPlan] = []
        for label, args in raw_plans:
            plan_ctx = runtime._plan_context_length(args, model.context_length)
            eff_ctx = min(int(model.context_length), int(plan_ctx)) if plan_ctx > 0 else int(model.context_length)
            spec_mode = "mtp" if "--spec-type" in args and "draft-mtp" in args else "off"
            moe_cache = 0
            if "--moe-cache-mib" in args:
                try:
                    moe_cache = int(args[args.index("--moe-cache-mib") + 1])
                except (ValueError, IndexError):
                    moe_cache = 0
            parallel_slots = 1
            if "--parallel" in args:
                try:
                    parallel_slots = max(1, int(args[args.index("--parallel") + 1]))
                except (ValueError, IndexError):
                    parallel_slots = 1
            ubatch_size = 0
            if "--ubatch-size" in args:
                try:
                    ubatch_size = max(0, int(args[args.index("--ubatch-size") + 1]))
                except (ValueError, IndexError):
                    ubatch_size = 0
            kv_mode = "bf16"
            if "--cache-type-k" in args:
                try:
                    raw_kv = str(args[args.index("--cache-type-k") + 1]).strip().lower()
                    kv_mode = "bf16" if raw_kv in ("f16", "fp16", "") else raw_kv
                except IndexError:
                    kv_mode = "q8_0"
            plans.append(
                ColabOneEngineLaunchPlan(
                    engine_id=cls.engine_id,
                    engine_version=engine_version,
                    label=label,
                    args=args,
                    env=env,
                    effective_ctx=eff_ctx,
                    speculative_mode=spec_mode,
                    drafter_id="",
                    kv_cache_mode=kv_mode,
                    moe_cache_mib=moe_cache,
                    parallel_slots=parallel_slots,
                    kv_pool_tokens=plan_ctx,
                    ubatch_size=ubatch_size,
                    needs_hybrid=needs_hybrid,
                    extra={"kv_per_slot_dedicated": kv_per_slot_dedicated},
                )
            )
        return needs_hybrid, plans
