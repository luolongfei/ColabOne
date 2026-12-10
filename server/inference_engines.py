"""Multi-engine remote LLM inference adapters (Seppia, SGLang, enhanced llama.cpp)."""

from __future__ import annotations

import json
import os
import re
import shutil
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

from common.files import atomic_json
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
) -> tuple[int, str]:
    """Run a subprocess with live task cancellation support and bounded wait."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        errors="replace",
    )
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

    def _terminate_proc() -> None:
        if proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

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
                _terminate_proc()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
                raise RuntimeError(timeout_error)
            if task.cancel.wait(0.25):
                _terminate_proc()
                task.check()
        rc = proc.wait()
        reader.join(timeout=5)
        return rc, "".join(chunks)
    finally:
        if proc.poll() is None:
            _terminate_proc()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                    proc.wait(timeout=5)
                except Exception:
                    pass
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
            "tag": str(raw.get("tag") or "b13132"),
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
        tag = str(spec.get("tag") or "v0.6.4")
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

        def _make_cmd(
            *,
            drafter: str,
            kv_mode: str,
            ctx_size: int,
            use_drafter_path: bool = False,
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
                "on",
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
            if use_drafter_path and drafter_dir is not None:
                cmd.extend(["--drafter-path", str(drafter_dir)])
            return cmd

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
                label=f"Seppia 极速装载（{cache_tag} · {spec_label} · KV {kv_label} · 0-VRAM PLE）",
                args=_make_cmd(
                    drafter=primary_drafter,
                    kv_mode=rec_kv,
                    ctx_size=ctx,
                    use_drafter_path=use_dflash_path,
                ),
                env=env,
                effective_ctx=ctx,
                speculative_mode="off" if primary_drafter == "none" else primary_drafter,
                drafter_id=drafter_id if primary_drafter == "dflash2" else "",
                kv_cache_mode=rec_kv,
                needs_hybrid=not full_vram,
            )
        )

        # Plan 2: Tighter SealKV compression (seal2) while preserving high weight precision + speculative decoding.
        if rec_kv != "seal2":
            plans.append(
                ColabOneEngineLaunchPlan(
                    engine_id=cls.engine_id,
                    engine_version=engine_version,
                    label=f"Seppia SealKV 紧凑装载（{spec_label} · KV seal2 · 0-VRAM PLE）",
                    args=_make_cmd(
                        drafter=primary_drafter,
                        kv_mode="seal2",
                        ctx_size=ctx,
                        use_drafter_path=use_dflash_path,
                    ),
                    env=env,
                    effective_ctx=ctx,
                    speculative_mode="off" if primary_drafter == "none" else primary_drafter,
                    drafter_id=drafter_id if primary_drafter == "dflash2" else "",
                    kv_cache_mode="seal2",
                    needs_hybrid=not full_vram,
                )
            )

        # Plan 3: Native MTP fallback if external DFlash2 drafter fails or disagrees with fine-tuned weights.
        if primary_drafter == "dflash2" and profile["has_native_mtp"]:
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
                    ),
                    env=env,
                    effective_ctx=ctx,
                    speculative_mode="mtp",
                    drafter_id="",
                    kv_cache_mode="seal2",
                    needs_hybrid=not full_vram,
                )
            )

        # Plan 4: Plain decode safety net.
        if primary_drafter != "none":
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
                    ),
                    env=env,
                    effective_ctx=safe_ctx,
                    speculative_mode="off",
                    drafter_id="",
                    kv_cache_mode="seal2",
                    needs_hybrid=not full_vram,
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
        tag = str(spec.get("tag") or "1.0.0")
        pip_packages = list(spec.get("pip_packages") or [f"sglang=={tag}"])
        env_dir = runtime.root / "engine" / f"sglang-{tag}"
        py_bin = env_dir / "bin" / "python"
        if (env_dir / ".complete").exists() and py_bin.is_file():
            task.note(f"复用远端已安装的 SGLang {tag} 独立环境")
            return py_bin, tag

        task.note(f"首次装载，准备远端 SGLang {tag} 隔离运行环境（复用宿主机 PyTorch/CUDA）")
        task.update(message=f"安装远端 SGLang {tag} 推理环境")
        env_dir.mkdir(parents=True, exist_ok=True)

        # Build isolated venv reusing system PyTorch/CUDA without polluting the control service.
        if not py_bin.is_file():
            subprocess.run(
                [sys.executable, "-m", "venv", "--without-pip", str(env_dir)],
                check=True,
                capture_output=True,
                text=True,
                timeout=120,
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
                label=f"SGLang RadixAttention 装载（{backend_tag} · {spec_tag} · {kv_tag} · 连续批处理）",
                args=_make_cmd(
                    mem_fraction=primary_mem_frac,
                    spec_mode=primary_spec,
                    kv_mode=rec_kv,
                    ctx_size=ctx,
                    use_block_verify=True,
                ),
                env=env,
                effective_ctx=ctx,
                speculative_mode=primary_spec,
                drafter_id=drafter_id if primary_spec == "dflash2" else "",
                kv_cache_mode=rec_kv,
                needs_hybrid=False,
                startup_timeout_seconds=900,
                extra={"attention_backend": attn_backend},
            )
        )

        # Plan 2: Tighter static memory fraction (and drop block-verify / optional FA3 fallback for resilience).
        tight_kv = "q8_0" if supports_fp8_kv else "bf16"
        tight_mem = max(0.75, round(primary_mem_frac - 0.08, 2))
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
                ),
                env=env,
                effective_ctx=ctx,
                speculative_mode=primary_spec,
                drafter_id=drafter_id if primary_spec == "dflash2" else "",
                kv_cache_mode=tight_kv,
                needs_hybrid=False,
                startup_timeout_seconds=900,
            )
        )

        # Plan 3: Universal Triton + PyTorch sampling safety fallback without speculative decoding or custom parsers.
        safe_ctx = min(ctx, 32768)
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
                ),
                env=env,
                effective_ctx=safe_ctx,
                speculative_mode="off",
                drafter_id="",
                kv_cache_mode=tight_kv,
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
        tag = str(catalog["engines"]["llama_cpp"].get("tag") or catalog["tag"] or "b13132")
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
        plans: list[ColabOneEngineLaunchPlan] = []
        for label, args in raw_plans:
            eff_ctx = runtime._plan_context_length(args, model.context_length)
            spec_mode = "mtp" if "--spec-type" in args and "draft-mtp" in args else "off"
            moe_cache = 0
            if "--moe-cache-mib" in args:
                try:
                    moe_cache = int(args[args.index("--moe-cache-mib") + 1])
                except (ValueError, IndexError):
                    moe_cache = 0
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
                    needs_hybrid=needs_hybrid,
                )
            )
        return needs_hybrid, plans
