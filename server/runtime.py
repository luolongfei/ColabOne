"""Remote-only model cache, task supervisor and llama.cpp engine.
CUDA deployment adapted from colab-gpu-llm-service (MIT; see third_party).
"""

from __future__ import annotations

import ctypes
import errno
import gc
import hashlib
import inspect
import json
import mmap
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import uuid
import copy
import weakref
from collections import deque
from contextlib import nullcontext
from functools import wraps
from http.cookiejar import DefaultCookiePolicy
from pathlib import Path
from urllib.parse import quote

import requests

from common.comfyui import (
    ComfyTtsPreviewPrefetchRequest,
    ComfyTtsPreviewRequest,
    WorkflowOutputRecord,
    WorkflowRunRequest,
    WorkflowTemplate,
    apply_workflow_overrides,
    colabone_anime_storyboard_input_ids,
    colabone_short_drama_request,
    extract_workflow_fields,
    validate_colabone_hf_token,
)
from common.files import (
    COLABONE_SENSITIVE_SUBPROCESS_ENV_KEYS,
    atomic_json,
    colabone_sanitized_subprocess_env,
    colabone_service_revision,
)
from common.live_studio import (
    ColabOneLiveAvatarManifest,
    validate_colabone_live_relative_path,
)
from common.location import infer_location_from_endpoint, probe_vm_location
from common.hub import classify_auxiliary_gguf, is_auxiliary_gguf
from common.inference_engine import (
    estimate_colabone_kv_mib,
    recommend_colabone_inference_plan,
)
from common.models import (
    ModelSpec,
    resolve_colabone_api_model_id,
    validate_colabone_api_model_id,
)
from server.drive import ColabOneDrive
from server.inference_engines import (
    ColabOneLlamaCppAdapter,
    ColabOneSGLangAdapter,
    ColabOneSeppiaAdapter,
    ColabOneStrataAdapter,
    prepare_colabone_drafter,
)
from server.telemetry import ColabOneResourceSampler
from server.download import (
    ColabOneDownloadItem,
    ColabOneTransfer,
    DEFAULT_MAX_CONCURRENT_FILES,
    download_files_parallel,
    parallel_file,
    cached_bytes,
    metadata_path,
    ColabOneRangeUnsupportedError,
    CHUNK,
    _abort_response,
)


_UNSET = object()

_COLABONE_PAGE_CACHE_MIN_FILE_BYTES = 16 * 1024 * 1024
_COLABONE_PAGE_CACHE_WINDOW_BYTES = 64 * 1024 * 1024
_COLABONE_PAGE_CACHE_READ_CHUNK_BYTES = 8 * 1024 * 1024
_COLABONE_PAGE_CACHE_WILLNEED_BYTES = 32 * 1024 * 1024
_COLABONE_PAGE_CACHE_MERGE_GAP_BYTES = 256 * 1024
_COLABONE_PAGE_CACHE_MAX_SECONDS = 240.0
_MINCORE_LSB_TABLE = bytes(b & 1 for b in range(256))
_LINUX_MINCORE_LOCK = threading.Lock()
_LINUX_MINCORE_BINDING: object = _UNSET

_WARMUP_SEED_BLOCKS: tuple[str, ...] = (
    (
        "Section {idx} [Systems Architecture]: "
        "Distributed inference gateways balance prompt prefill latency, KV-cache residency, "
        "and speculative verification throughput across heterogeneous CUDA compute capabilities "
        "(sm_75, sm_80, sm_86, sm_89, sm_90, sm_120). Memory-mapped weight shards avoid duplicate "
        "heap allocations while sequential OS page-cache warming prevents random disk page faults."
    ),
    (
        "第 {idx} 节【推理调度说明】：大模型对外 API 在完成远端权重装载后，需要预先激活大批量预填充"
        "计算核、多专家路由路径与多步解码状态机，确保首条真实长上下文请求直接以热缓存状态运行，"
        "避免出现首字耗时异常飙升与吞吐抖动。"
    ),
    (
        "Section {idx} [Code & Schema]: "
        "```python\n"
        "def compute_budget_{idx}(ctx_tokens: int, reserved: int = 2048) -> dict[str, int]:\n"
        "    usable = max(256, ctx_tokens - reserved)\n"
        "    return {{\"usable\": usable, \"chunks\": (usable + 511) // 512, \"tag\": {idx}}}\n"
        "```\n"
        "JSON sample: {{\"id\": \"req_{idx}\", \"stream\": true, \"metrics\": [{idx}, 0.985, \"ok\"]}}"
    ),
    (
        "Section {idx} [Diagnostics & Math]: "
        "Throughput T = N_tokens / (t_total - t_ttft); when N_prompt = 12483 and bandwidth B = 1.8 TB/s, "
        "active MoE expert routing selects top-k=8 of 256 experts per transformer block. "
        "CLI flags: --ctx-size 65536 --batch-size 2048 --ubatch-size 1024 --flash-attn on."
    ),
)


def _colabone_get_linux_mincore() -> tuple[object, int, int] | None:
    """Lazily bind 64-bit Linux libc mmap/munmap/mincore for exact page-cache residency checks."""
    global _LINUX_MINCORE_BINDING
    if _LINUX_MINCORE_BINDING is not _UNSET:
        return _LINUX_MINCORE_BINDING  # type: ignore[return-value]
    with _LINUX_MINCORE_LOCK:
        if _LINUX_MINCORE_BINDING is not _UNSET:
            return _LINUX_MINCORE_BINDING  # type: ignore[return-value]
        if not sys.platform.startswith("linux") or ctypes.sizeof(ctypes.c_void_p) != 8:
            _LINUX_MINCORE_BINDING = None
            return None
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            libc.mmap.argtypes = [
                ctypes.c_void_p,
                ctypes.c_size_t,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_longlong,
            ]
            libc.mmap.restype = ctypes.c_void_p
            libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            libc.munmap.restype = ctypes.c_int
            libc.mincore.argtypes = [
                ctypes.c_void_p,
                ctypes.c_size_t,
                ctypes.POINTER(ctypes.c_ubyte),
            ]
            libc.mincore.restype = ctypes.c_int
            page_size = int(os.sysconf("SC_PAGE_SIZE"))
            if page_size <= 0:
                _LINUX_MINCORE_BINDING = None
                return None
            map_failed = int(ctypes.c_void_p(-1).value or 0)
            _LINUX_MINCORE_BINDING = (libc, page_size, map_failed)
            return _LINUX_MINCORE_BINDING  # type: ignore[return-value]
        except Exception:
            _LINUX_MINCORE_BINDING = None
            return None


def _colabone_fadvise(fd: int, offset: int, length: int, advice_name: str) -> None:
    if length <= 0:
        return
    fadvise = getattr(os, "posix_fadvise", None)
    advice = getattr(os, advice_name, None)
    if fadvise is None or advice is None:
        return
    try:
        fadvise(fd, offset, length, advice)
    except OSError:
        pass


def _colabone_merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not intervals:
        return []
    ordered = sorted((s, e) for s, e in intervals if e > s)
    if not ordered:
        return []
    merged: list[tuple[int, int]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _colabone_read_proc_mapped_ranges(
    pid: int,
    paths: list[Path],
    *,
    root_resolved: Path,
    proc_maps_path: Path | None = None,
) -> dict[Path, list[tuple[int, int]]] | None:
    """Parse Linux `/proc/<pid>/maps` to find exact file byte intervals still mapped by `pid`."""
    if not paths:
        return {}
    if proc_maps_path is None:
        if not sys.platform.startswith("linux"):
            return None
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            return None
        proc_maps_path = Path(f"/proc/{pid}/maps")
    try:
        raw_maps = proc_maps_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    by_dev_ino: dict[tuple[int, int, int], list[tuple[Path, int]]] = {}
    by_resolved_str: dict[str, list[tuple[Path, int]]] = {}
    result: dict[Path, list[tuple[int, int]]] = {}
    has_dev_macros = hasattr(os, "major") and hasattr(os, "minor")
    for p in paths:
        try:
            if p.is_symlink():
                continue
            resolved = p.resolve()
            if not resolved.is_relative_to(root_resolved):
                continue
            st = os.stat(resolved)
            if not stat.S_ISREG(st.st_mode):
                continue
            fsize = int(st.st_size)
        except OSError:
            continue
        result[p] = []
        if has_dev_macros and st.st_ino > 0:
            key = (int(os.major(st.st_dev)), int(os.minor(st.st_dev)), int(st.st_ino))
            by_dev_ino.setdefault(key, []).append((p, fsize))
        by_resolved_str.setdefault(str(resolved), []).append((p, fsize))

    if not result:
        return {}

    for line in raw_maps.splitlines():
        parts = line.split(None, 5)
        if len(parts) < 5:
            continue
        addr_part, _perms, off_part, dev_part, ino_part = parts[:5]
        pathname = parts[5].strip() if len(parts) >= 6 else ""
        if "-" not in addr_part or ":" not in dev_part:
            continue
        try:
            start_s, end_s = addr_part.split("-", 1)
            vma_len = int(end_s, 16) - int(start_s, 16)
            if vma_len <= 0:
                continue
            file_off = int(off_part, 16)
            maj_s, min_s = dev_part.split(":", 1)
            dev_maj = int(maj_s, 16)
            dev_min = int(min_s, 16)
            inode = int(ino_part, 10)
        except ValueError:
            continue
        matched = by_dev_ino.get((dev_maj, dev_min, inode)) if inode > 0 else None
        if not matched and pathname and not pathname.endswith(" (deleted)"):
            matched = by_resolved_str.get(pathname)
        if not matched:
            continue
        for target_p, fsize in matched:
            rng_start = max(0, min(fsize, file_off))
            rng_end = max(rng_start, min(fsize, file_off + vma_len))
            if rng_end > rng_start:
                result[target_p].append((rng_start, rng_end))

    for p in list(result.keys()):
        result[p] = _colabone_merge_intervals(result[p])
    return result


def _colabone_evict_unmapped_file_pages(
    pid: int,
    paths: list[Path],
    *,
    root_resolved: Path,
    proc_maps_path: Path | None = None,
) -> tuple[int, int, dict[Path, list[tuple[int, int]]] | None]:
    """Reclaim OS page cache for file ranges already `munmap()`-ed by the inference engine.

    During GPU upload, llama.cpp reads all backbone shards through `mmap(MAP_POPULATE)` and
    then calls `munmap()` on GPU-only ranges without advising the OS page cache. Evicting
    strictly unmapped ranges with `POSIX_FADV_DONTNEED` frees tens of GiB of dead host page
    cache without touching a single mapped CPU-offloaded weight page.
    """
    mapped_map = _colabone_read_proc_mapped_ranges(
        pid, paths, root_resolved=root_resolved, proc_maps_path=proc_maps_path
    )
    if mapped_map is None:
        return 0, -1, None
    # Safety gate: if `pid` holds ZERO mappings across all target backbone files (e.g., a
    # Python wrapper process like Strata's `serve.server`, `--no-mmap`, or an engine using
    # `pread`/pinned host RAM), NEVER issue POSIX_FADV_DONTNEED or mark shards as unmapped.
    total_mapped_bytes = sum(
        e - s for intervals in mapped_map.values() for s, e in intervals if e > s
    )
    if total_mapped_bytes <= 0:
        return 0, -1, None
    try:
        page_size = int(os.sysconf("SC_PAGE_SIZE"))
        if page_size <= 0:
            page_size = 4096
    except (AttributeError, ValueError, OSError):
        page_size = 4096

    open_flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
    )
    evicted_bytes = 0
    for p, mapped in mapped_map.items():
        fd = -1
        try:
            if p.is_symlink():
                continue
            if not p.resolve().is_relative_to(root_resolved):
                continue
            fd = os.open(str(p), open_flags)
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                continue
            fsize = int(st.st_size)
            if fsize <= 0:
                continue
            gaps: list[tuple[int, int]] = []
            cursor = 0
            for m_start, m_end in mapped:
                if m_start > cursor:
                    gaps.append((cursor, m_start))
                cursor = max(cursor, m_end)
            if cursor < fsize:
                gaps.append((cursor, fsize))
            for g_start, g_end in gaps:
                # Align strictly inward to page boundaries so mapped neighbor pages are never touched.
                a_start = (
                    ((g_start + page_size - 1) // page_size) * page_size
                    if g_start > 0
                    else 0
                )
                a_end = fsize if g_end >= fsize else (g_end // page_size) * page_size
                if a_end > a_start:
                    _colabone_fadvise(fd, a_start, a_end - a_start, "POSIX_FADV_DONTNEED")
                    evicted_bytes += a_end - a_start
        except OSError:
            continue
        finally:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
    return evicted_bytes, total_mapped_bytes, mapped_map


def _colabone_probe_mapped_cold_bytes(
    mapped_map: dict[Path, list[tuple[int, int]]],
    *,
    root_resolved: Path,
    task=None,
    proc=None,
) -> int | None:
    """Measure how many bytes across still-mapped backbone intervals are currently cold (evicted)."""
    binding = _colabone_get_linux_mincore()
    if binding is None:
        return None
    libc, page_size, map_failed = binding
    window_bytes = max(
        page_size,
        (_COLABONE_PAGE_CACHE_WINDOW_BYTES // page_size) * page_size,
    )
    open_flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
    )
    total_cold = 0
    for p, intervals in mapped_map.items():
        if not intervals:
            continue
        fd = -1
        try:
            if p.is_symlink() or not p.resolve().is_relative_to(root_resolved):
                continue
            fd = os.open(str(p), open_flags)
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                continue
            fsize = int(st.st_size)
            for raw_start, raw_end in intervals:
                off = (raw_start // page_size) * page_size
                limit = min(fsize, raw_end)
                while off < limit:
                    if task is not None:
                        task.check()
                    if proc is not None and proc.poll() is not None:
                        return None
                    win_len = min(window_bytes, limit - off)
                    if win_len <= 0:
                        break
                    ptr = libc.mmap(None, win_len, mmap.PROT_READ, mmap.MAP_SHARED, fd, off)
                    if not ptr or int(ptr) == map_failed:
                        return None
                    try:
                        n_pages = (win_len + page_size - 1) // page_size
                        vec = (ctypes.c_ubyte * n_pages)()
                        if libc.mincore(ctypes.c_void_p(ptr), win_len, vec) != 0:
                            return None
                        cold_pages = bytes(vec).translate(_MINCORE_LSB_TABLE).count(0)
                        total_cold += min(win_len, cold_pages * page_size)
                    finally:
                        libc.munmap(ctypes.c_void_p(ptr), win_len)
                    off += win_len
        except ColabOneCancelledError:
            raise
        except OSError:
            continue
        finally:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
    return total_cold


def _colabone_probe_cold_file_spans(
    fd: int,
    file_size: int,
    *,
    task=None,
    proc=None,
) -> tuple[int, list[tuple[int, int]]] | None:
    """Return `(cold_bytes, coalesced_spans)` for pages not resident in Linux OS page cache.

    Uses 64 MiB aligned sliding windows so even 100+ GiB model files take <20 ms and ~16 KiB RAM.
    Returns `None` when `mincore` is unavailable so callers can safely fall back.
    """
    if file_size <= 0:
        return 0, []
    binding = _colabone_get_linux_mincore()
    if binding is None:
        return None
    libc, page_size, map_failed = binding
    window_bytes = max(
        page_size,
        (_COLABONE_PAGE_CACHE_WINDOW_BYTES // page_size) * page_size,
    )
    merge_gap = _COLABONE_PAGE_CACHE_MERGE_GAP_BYTES
    spans: list[tuple[int, int]] = []
    cold_bytes = 0
    offset = 0
    try:
        while offset < file_size:
            if task is not None:
                task.check()
            if proc is not None and proc.poll() is not None:
                return 0, []
            win_len = min(window_bytes, file_size - offset)
            ptr = libc.mmap(None, win_len, mmap.PROT_READ, mmap.MAP_SHARED, fd, offset)
            if not ptr or int(ptr) == map_failed:
                return None
            try:
                n_pages = (win_len + page_size - 1) // page_size
                vec = (ctypes.c_ubyte * n_pages)()
                rc = libc.mincore(ctypes.c_void_p(ptr), win_len, vec)
                if rc != 0:
                    return None
                norm = bytes(vec).translate(_MINCORE_LSB_TABLE)
            finally:
                libc.munmap(ctypes.c_void_p(ptr), win_len)

            cold_pages = norm.count(0)
            if cold_pages == 0:
                offset += win_len
                continue
            if cold_pages == n_pages:
                span_start = offset
                span_end = offset + win_len
                cold_bytes += win_len
                if spans and span_start - (spans[-1][0] + spans[-1][1]) <= merge_gap:
                    prev_start, _prev_len = spans[-1]
                    spans[-1] = (prev_start, span_end - prev_start)
                else:
                    spans.append((span_start, win_len))
                offset += win_len
                continue

            pos = 0
            while pos < n_pages:
                zero_idx = norm.find(0, pos)
                if zero_idx < 0:
                    break
                one_idx = norm.find(1, zero_idx + 1)
                run_end = n_pages if one_idx < 0 else one_idx
                rel_start = zero_idx * page_size
                rel_end = min(win_len, run_end * page_size)
                if rel_end > rel_start:
                    span_start = offset + rel_start
                    span_len = rel_end - rel_start
                    cold_bytes += span_len
                    if spans and span_start - (spans[-1][0] + spans[-1][1]) <= merge_gap:
                        prev_start, _prev_len = spans[-1]
                        spans[-1] = (prev_start, (span_start + span_len) - prev_start)
                    else:
                        spans.append((span_start, span_len))
                pos = run_end
            offset += win_len
    except ColabOneCancelledError:
        raise
    except Exception:
        return None
    return cold_bytes, spans


def _colabone_estimate_warmup_tokens(text: str) -> int:
    if not text:
        return 0
    if text.isascii():
        return max(1, (len(text) * 29 + 99) // 100)
    n_chars = len(text)
    extra_bytes = len(text.encode("utf-8")) - n_chars
    return max(1, int(n_chars * 0.29 + extra_bytes * 0.46 + 0.99))


def _colabone_build_warmup_messages(target_tokens: int) -> tuple[list[dict[str, str]], int]:
    """Build a diverse multi-domain user-only prefill prompt to warm batched prefill, MoE routing, and PLE.

    Uses a single `user` role message (no `system` role) so strict Jinja chat templates
    that reject system roles (e.g. Gemma/Mistral variants) still execute the full prefill warmup.
    """
    goal = max(32, int(target_tokens))
    header = "Warmup context for technical summarization (answer briefly in plain text):"
    tail = "\n\nSummarize the key topics above in one short sentence."
    parts: list[str] = [header]
    est = _colabone_estimate_warmup_tokens(header) + _colabone_estimate_warmup_tokens(tail) + 12
    idx = 1
    while est < goal and idx <= 64:
        block = _WARMUP_SEED_BLOCKS[(idx - 1) % len(_WARMUP_SEED_BLOCKS)].format(idx=idx)
        parts.append(block)
        est += _colabone_estimate_warmup_tokens(block) + 2
        idx += 1
    user_content = "\n\n".join(parts) + tail
    return ([{"role": "user", "content": user_content}], est)

_SENSITIVE_SUBPROCESS_ENV_KEYS = COLABONE_SENSITIVE_SUBPROCESS_ENV_KEYS


def _sanitized_subprocess_env() -> dict[str, str]:
    return colabone_sanitized_subprocess_env()


def _create_http_session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    session.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
    return session


def _close_http_session(session: requests.Session) -> None:
    try:
        session.close()
    except Exception:
        pass

_BEARER_SECRET_RE = re.compile(r"(?i)\bBearer\s+[^\s'\"`,;}\]]+")
_HF_TOKEN_RE = re.compile(r"\bhf_[A-Za-z0-9_-]{4,}\b")
_COLABONE_API_KEY_RE = re.compile(r"\bco_[A-Za-z0-9_-]{20,}")
_OPENAI_API_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9._-]{10,}")
_JWT_TOKEN_RE = re.compile(r"eyJ[A-Za-z0-9_+/=-]{20,}(?:\.[A-Za-z0-9_+/=-]+)*")
_GOOGLE_ACCESS_TOKEN_RE = re.compile(r"\bya29\.[A-Za-z0-9._-]+")
_GOOGLE_REFRESH_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])1//[A-Za-z0-9._-]+")
_GOOGLE_CLIENT_SECRET_RE = re.compile(r"\bGOCSPX-[A-Za-z0-9._-]+")
_RTMP_USERINFO_RE = re.compile(r"(?i)\b(rtmps?://)([^/\s@'\"`]+)@")
_RTMP_STREAM_KEY_RE = re.compile(
    r"(?i)\b(rtmps?://[^/\s'\"`]+/[^/\s'\"`]+/)([^\s'\"`,;}\]]+)"
)
_RTMP_QUERY_SECRET_RE = re.compile(
    r"(?i)\b(rtmps?://[^/\s'\"`]+/[^?\s'\"`]+\?)([^\s'\"`,;}\]]+)"
)
_LIVE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$", re.ASCII)
_HF_NON_SECRET_IDENTIFIERS = frozenset(
    {
        "hf_token",
        "hf_hub",
        "hf_home",
        "hf_cache",
        "hf_transfer",
        "hf_endpoint",
        "hf_xet",
    }
)


def _validate_hf_token(token: str) -> str:
    if token is None or token == "":
        return ""
    if not isinstance(token, str):
        raise ValueError("hf_token 格式不合法")
    return validate_colabone_hf_token(token)


def _scrub_hf_match(match: re.Match[str]) -> str:
    tok = match.group(0)
    if tok.lower() in _HF_NON_SECRET_IDENTIFIERS:
        return tok
    return "***"


def _scrub_secret_text(text: str, *secrets: str) -> str:
    result = str(text or "")
    if not result:
        return ""
    candidates: list[str] = []
    for secret in secrets:
        if not isinstance(secret, str):
            continue
        stripped = secret.strip()
        if not stripped:
            continue
        for variant in (secret, stripped, repr(secret)[1:-1], repr(stripped)[1:-1]):
            if variant and variant not in candidates:
                candidates.append(variant)
    for cand in sorted(candidates, key=len, reverse=True):
        if cand in result:
            result = result.replace(cand, "***")
    result = _BEARER_SECRET_RE.sub("Bearer ***", result)
    result = _HF_TOKEN_RE.sub(_scrub_hf_match, result)
    result = _COLABONE_API_KEY_RE.sub("***", result)
    result = _OPENAI_API_KEY_RE.sub("***", result)
    result = _JWT_TOKEN_RE.sub("***", result)
    result = _GOOGLE_ACCESS_TOKEN_RE.sub("***", result)
    result = _GOOGLE_REFRESH_TOKEN_RE.sub("***", result)
    result = _GOOGLE_CLIENT_SECRET_RE.sub("***", result)
    result = _RTMP_USERINFO_RE.sub(r"\1***@", result)
    result = _RTMP_STREAM_KEY_RE.sub(r"\1***", result)
    result = _RTMP_QUERY_SECRET_RE.sub(r"\1***", result)
    return result


class _TrackedRLock:
    """Reentrant lock that tracks whether the current thread holds it."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._local = threading.local()

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        ok = (
            self._lock.acquire(blocking, timeout)
            if timeout != -1
            else self._lock.acquire(blocking)
        )
        if ok:
            self._local.depth = getattr(self._local, "depth", 0) + 1
        return ok

    def release(self) -> None:
        self._local.depth = max(0, getattr(self._local, "depth", 0) - 1)
        self._lock.release()

    def held_by_current_thread(self) -> bool:
        return getattr(self._local, "depth", 0) > 0

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False


def synchronized(fn):
    @wraps(fn)
    def wrapped(self, *args, **kwargs):
        with self.lock:
            return fn(self, *args, **kwargs)

    return wrapped


class ColabOneConflictError(RuntimeError):
    pass


class ColabOneCancelledError(RuntimeError):
    pass


COLABONE_WORKFLOW_QUEUE_MAX_PENDING = 10
COLABONE_PUBLIC_API_TASK_KINDS = frozenset(
    {
        "public_chat",
        "public_responses",
        "public_messages",
        "public_compact",
    }
)
_WORKFLOW_TASK_ID_RE = re.compile(r"^[a-f0-9]{32}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]+")

_FASHION_MODEL_INPUT_KEYS = frozenset(
    {
        "1.image",
        "pipeline.model_photo_2",
        "pipeline.model_photo_3",
        "pipeline.model_photo_4",
        "pipeline.model_photo_5",
        "pipeline.model_photo_6",
        "pipeline.model_extra_photo_1",
        "pipeline.model_extra_photo_2",
    }
)
_FASHION_GARMENT_INPUT_KEYS = frozenset(
    {
        "2.image",
        "pipeline.garment_photo_2",
        "pipeline.garment_photo_3",
        "pipeline.garment_photo_4",
        "pipeline.garment_photo_5",
        "pipeline.garment_photo_6",
        "pipeline.garment_detail_photo",
        "pipeline.garment_back_photo",
    }
)
_FASHION_SHOT_PACK_COUNTS = {
    "hero_1": 1,
    "core_4": 4,
    "kids_4": 4,
    "full_6": 6,
}
_SUMMARY_NON_PROMPT_KEYS = frozenset(
    {
        "model",
        "model_name",
        "precision",
        "quantization",
        "device",
        "load_device",
        "base_precision",
        "attention_mode",
        "sampler_name",
        "scheduler",
        "filename_prefix",
    }
)


def _clean_single_line(text: str) -> str:
    no_ctrl = _CONTROL_CHARS_RE.sub(" ", str(text or ""))
    return re.sub(r"\s+", " ", no_ctrl).strip()


def _trim_single_line(text: str, max_chars: int) -> str:
    cleaned = _clean_single_line(text)
    if not cleaned:
        return ""
    if len(cleaned) > max_chars:
        return cleaned[:max_chars].rstrip() + "…"
    return cleaned


def _count_fashion_poses(overrides: dict, inputs: dict) -> int:
    raw_pose_shots = overrides.get("pipeline.pose_shots")
    if raw_pose_shots:
        try:
            from server.fashion_tryon import plan_colabone_fashion_shots

            dummy_inputs = {
                str(k): (str(v), Path(str(v)))
                for k, v in (inputs or {}).items()
                if isinstance(k, str) and isinstance(v, str) and v.strip()
            }
            shots = plan_colabone_fashion_shots(overrides, dummy_inputs)
            if shots:
                return len(shots)
        except Exception:
            parsed = raw_pose_shots
            if isinstance(parsed, str):
                try:
                    parsed = json.loads(parsed.strip())
                except Exception:
                    parsed = None
            if isinstance(parsed, list):
                valid = [item for item in parsed[:12] if isinstance(item, dict)]
                if valid:
                    return len(valid)

    for custom_key in ("pipeline.custom_pose_prompts", "pipeline.custom_poses"):
        raw_custom = overrides.get(custom_key)
        if isinstance(raw_custom, str) and raw_custom.strip():
            lines = [ln.strip() for ln in raw_custom.splitlines() if ln.strip()]
            if lines:
                return min(12, len(lines))
        elif isinstance(raw_custom, list):
            items = [str(x).strip() for x in raw_custom if str(x).strip()]
            if items:
                return min(12, len(items))

    pack = str(
        overrides.get("pipeline.shot_pack")
        or overrides.get("pipeline.pose_preset")
        or "full_6"
    ).strip().lower()
    if pack in _FASHION_SHOT_PACK_COUNTS:
        return _FASHION_SHOT_PACK_COUNTS[pack]
    if pack == "custom":
        count = 0
        for idx in range(1, 7):
            val = overrides.get(f"pipeline.pose_{idx}_enabled", True)
            if isinstance(val, str):
                enabled = val.strip().lower() not in ("false", "0", "no", "off")
            else:
                enabled = bool(val)
            if enabled:
                count += 1
        return count
    return 6


def _build_workflow_task_summary(
    wf: dict | WorkflowTemplate | None, req: WorkflowRunRequest
) -> str:
    wf_dict = (
        wf.model_dump()
        if hasattr(wf, "model_dump")
        else (wf if isinstance(wf, dict) else {})
    )
    pipeline = wf_dict.get("pipeline")
    if hasattr(pipeline, "model_dump"):
        pipeline = pipeline.model_dump()
    pipeline_kind = (
        str(pipeline.get("kind") or "").strip().lower()
        if isinstance(pipeline, dict)
        else ""
    )
    overrides = dict(getattr(req, "overrides", None) or {})
    inputs = dict(getattr(req, "inputs", None) or {})
    token_secret = str(getattr(req, "hf_token", "") or "")

    summary = ""
    if pipeline_kind == "fashion_tryon":
        garment_count = sum(
            1
            for k, v in inputs.items()
            if k in _FASHION_GARMENT_INPUT_KEYS and isinstance(v, str) and v.strip()
        )
        model_count = sum(
            1
            for k, v in inputs.items()
            if k in _FASHION_MODEL_INPUT_KEYS and isinstance(v, str) and v.strip()
        )
        pose_count = _count_fashion_poses(overrides, inputs)
        parts: list[str] = []
        if garment_count > 0:
            parts.append(f"服装 {garment_count} 张")
        if model_count > 0:
            parts.append(f"模特 {model_count} 张")
        if pose_count > 0:
            parts.append(f"{pose_count} 姿势")
        summary = " · ".join(parts)
    elif pipeline_kind == "short_drama":
        episode, _ = colabone_short_drama_request(req)
        quality = {"sr1080": "1080P 正式版 · Colab 超分", "h3_1080": "1080P 正式版 · MiniMax 再生成"}.get(
            episode.delivery, "480P 初剪" if episode.quality == "draft" else "768P 正式版",
        )
        summary = f"{quality} · {len(episode.shots)} 镜 · {sum(s.duration_seconds for s in episode.shots)} 秒"
        if episode.score:
            summary += " · 自动配乐" if episode.score.mode == "auto" else " · 仅原声"
            if episode.score.remix_only:
                summary += " · 仅混音"
        elif len(episode.shots) > 1:
            summary += " · 未指定配乐，仅原声"
    elif pipeline_kind == "digital_human":
        audio_source = str(overrides.get("pipeline.audio_source") or "").strip().lower()
        if audio_source == "audio":
            summary = "上传音频"
        else:
            raw_script = _scrub_secret_text(
                str(overrides.get("pipeline.script_text") or ""), token_secret
            )
            script_snippet = _trim_single_line(raw_script, 24)
            if script_snippet:
                summary = script_snippet
            elif isinstance(inputs.get("2.audio"), str) and inputs["2.audio"].strip():
                summary = "上传音频"
            elif inputs:
                summary = f"已选 {len(inputs)} 个素材"
    elif pipeline_kind == "audio_extract":
        scene_labels = {
            "cinema_drama": "影视/访谈",
            "anime_voice": "动漫角色",
            "music_mv": "音乐 6 轨",
            "universal_prompt": "万能抠音",
        }
        scene = scene_labels.get(
            str(overrides.get("pipeline.scene_mode") or "").strip(), "声音提取"
        )
        fname = _trim_single_line(
            str(overrides.get("pipeline.media_filename") or "").strip(), 22
        )
        prompt_snip = _trim_single_line(
            _scrub_secret_text(str(overrides.get("pipeline.text_prompt") or ""), token_secret),
            20,
        )
        parts = [p for p in (scene, fname, prompt_snip) if p]
        summary = " · ".join(parts)
    else:
        raw_fields = wf_dict.get("fields") or []
        if not raw_fields and isinstance(wf_dict.get("workflow"), dict):
            try:
                raw_fields = [
                    f.model_dump() for f in extract_workflow_fields(wf_dict["workflow"])
                ]
            except Exception:
                raw_fields = []
        norm_fields = [
            (f.model_dump() if hasattr(f, "model_dump") else dict(f))
            for f in raw_fields
            if isinstance(f, dict) or hasattr(f, "model_dump")
        ]

        def _is_negative_field(key: str, input_name: str, label: str) -> bool:
            low_k = key.lower()
            low_n = input_name.lower()
            low_l = label.lower()
            return (
                "negative" in low_k
                or "negative" in low_n
                or "negative" in low_l
                or "反向" in label
                or "负向" in label
            )

        matched_text = ""
        preferred_candidates: list[str] = []
        fallback_candidates: list[str] = []
        for fld in norm_fields:
            fkey = str(fld.get("key") or "").strip()
            ftype = str(fld.get("field_type") or "").strip().lower()
            fname = str(fld.get("input_name") or "").strip()
            flabel = str(fld.get("label") or "").strip()
            if ftype not in ("textarea", "text") or not fkey:
                continue
            if _is_negative_field(fkey, fname, flabel):
                continue
            raw_val = overrides.get(fkey)
            if not isinstance(raw_val, str):
                continue
            if not _clean_single_line(raw_val):
                continue
            scrubbed_val = _clean_single_line(_scrub_secret_text(raw_val, token_secret))
            if not scrubbed_val:
                continue
            fname_l = fname.lower()
            if ftype == "textarea" or any(
                tok in fname_l for tok in ("positive", "prompt", "text")
            ):
                preferred_candidates.append(scrubbed_val)
            else:
                fallback_candidates.append(scrubbed_val)

        if preferred_candidates:
            matched_text = preferred_candidates[0]
        elif fallback_candidates:
            matched_text = fallback_candidates[0]
        else:
            for k, val in overrides.items():
                if not isinstance(val, str):
                    continue
                input_name = k.split(".", 1)[1] if "." in k else k
                if _is_negative_field(k, input_name, ""):
                    continue
                if input_name.lower() in _SUMMARY_NON_PROMPT_KEYS:
                    continue
                if not _clean_single_line(val):
                    continue
                scrubbed_val = _clean_single_line(_scrub_secret_text(val, token_secret))
                if scrubbed_val:
                    matched_text = scrubbed_val
                    break

        if matched_text:
            summary = _trim_single_line(matched_text, 28)
        elif inputs:
            summary = f"已选 {len(inputs)} 个素材"

    if not summary:
        return ""
    scrubbed = _scrub_secret_text(summary, token_secret)
    scrubbed = _clean_single_line(scrubbed)
    if len(scrubbed) > 120:
        scrubbed = scrubbed[:119].rstrip() + "…"
    return scrubbed


class ColabOneTask:
    def __init__(
        self,
        kind,
        model_id="",
        initial_state="running",
        workflow_name="",
        summary="",
        guest_share=False,
    ):
        self.id = uuid.uuid4().hex
        self.kind, self.model_id = kind, model_id
        self.state, self.progress, self.error = initial_state, 0, ""
        self.message = ""
        self.workflow_name = str(workflow_name or "")
        self.summary = str(summary or "")
        self.guest_share = bool(guest_share)
        self.cancel = threading.Event()
        self.cancel_hook = None
        self.events = []
        self.lock = threading.RLock()
        self.created_at = time.time()
        self._started_monotonic = time.monotonic()
        self.started_at: float | None = (
            self.created_at if initial_state == "running" else None
        )
        self._run_started_monotonic: float | None = (
            self._started_monotonic if initial_state == "running" else None
        )
        self.finished_at: float | None = None
        self.elapsed_seconds: float | None = None
        self.transfer = None
        self.logs = []
        self.log_seq = 0
        self.outputs = []
        self.skip_auto_release = bool(guest_share)
        self.drive_sync_warning = ""

    def mark_running(self) -> None:
        with self.lock:
            self.state = "running"
            self.started_at = time.time()
            self._run_started_monotonic = time.monotonic()
            self.elapsed_seconds = None

    def note(self, message, level="info"):
        with self.lock:
            self.log_seq += 1
            self.logs.append(
                {
                    "seq": self.log_seq,
                    "time": time.time(),
                    "message": message,
                    "level": level,
                }
            )
            self.logs = self.logs[-100:]

    def emit(self, event, data):
        with self.lock:
            self.events.append(
                {"seq": len(self.events) + 1, "event": event, "data": data}
            )

    def update(
        self,
        progress=_UNSET,
        message=_UNSET,
        transfer=_UNSET,
        *,
        kind=_UNSET,
        monotonic_progress: bool = False,
    ):
        with self.lock:
            if progress is not _UNSET and progress is not None:
                if not monotonic_progress or progress > self.progress:
                    self.progress = progress
            if message is not _UNSET and message is not None:
                self.message = message
            if transfer is not _UNSET:
                self.transfer = transfer
            if kind is not _UNSET and kind is not None:
                self.kind = kind

    def request_cancel(self):
        self.cancel.set()
        with self.lock:
            hook = self.cancel_hook
        if hook:
            try:
                hook()
            except Exception:
                pass  # The generation loop may have just finished.

    def check(self):
        if self.cancel.is_set():
            raise ColabOneCancelledError("操作已取消")

    def _done_payload_locked(self, transfer_snap=None) -> dict:
        payload = {
            k: getattr(self, k)
            for k in (
                "id",
                "kind",
                "model_id",
                "state",
                "progress",
                "error",
                "message",
                "created_at",
                "finished_at",
                "elapsed_seconds",
            )
        }
        if self.started_at is not None:
            payload["started_at"] = self.started_at
        if self.workflow_name:
            payload["workflow_name"] = self.workflow_name
        if self.summary:
            payload["summary"] = self.summary
        if self.guest_share:
            payload["guest_share"] = True
        if self.drive_sync_warning:
            payload["drive_sync_warning"] = self.drive_sync_warning
        payload["logs"] = list(self.logs)
        if transfer_snap is not None:
            payload["download"] = transfer_snap
        return payload

    def snapshot(self, queue_position: int = 0):
        transfer_ref = self.transfer
        if transfer_ref is not None:
            poll_fn = getattr(transfer_ref, "poll", None)
            if callable(poll_fn):
                try:
                    poll_fn()
                except Exception:
                    pass
        with self.lock:
            value = {
                k: getattr(self, k)
                for k in (
                    "id",
                    "kind",
                    "model_id",
                    "state",
                    "progress",
                    "error",
                    "message",
                    "created_at",
                )
            }
            if self.state == "queued":
                value["elapsed_seconds"] = 0.0
            else:
                base_mono = (
                    self._run_started_monotonic
                    if self._run_started_monotonic is not None
                    else self._started_monotonic
                )
                value["elapsed_seconds"] = (
                    self.elapsed_seconds
                    if self.elapsed_seconds is not None
                    else round(max(0.0, time.monotonic() - base_mono), 3)
                )
            if self.started_at is not None:
                value["started_at"] = self.started_at
            if self.finished_at is not None:
                value["finished_at"] = self.finished_at
            if self.workflow_name:
                value["workflow_name"] = self.workflow_name
            if self.summary:
                value["summary"] = self.summary
            if self.state == "queued" and queue_position > 0:
                value["queue_position"] = int(queue_position)
            if self.guest_share:
                value["guest_share"] = True
            if self.drive_sync_warning:
                value["drive_sync_warning"] = self.drive_sync_warning
            value["logs"] = list(self.logs)
            transfer = self.transfer
        if transfer:
            value["download"] = transfer.snapshot()
        return value


class ColabOneRuntime:
    def __init__(self, root: Path, catalog: Path, http=None, drive=None):
        self.root, self.catalog = root, catalog
        self.root.mkdir(parents=True, exist_ok=True)
        self.models_dir = root / "models"
        self.models_dir.mkdir(exist_ok=True)
        self.lock = _TrackedRLock()
        self._engine_lifecycle_lock = threading.RLock()
        self._comfy_lifecycle_lock = threading.Lock()
        self._live_lifecycle_lock = threading.RLock()
        self.sync_lock = threading.Lock()
        self.release_lock = threading.Lock()
        self._reset_lock = threading.Lock()
        self.quiescing = False
        self.resetting = False
        self.auto_releasing = False
        self.release_prepared = False
        self._workflow_auto_release: dict[str, object] = {
            "enabled": False,
            "state": "idle",
            "task_id": "",
            "error": "",
            "message": "",
            "exported": [],
            "updated_at": 0.0,
        }
        self._pending_workflow_auto_release = False
        self._workflow_auto_release_grace_seconds = 3.0
        self._workflow_queue: list[dict[str, object]] = []
        self._workflow_worker_active = False
        self._comfy_stopping = False
        self._active_workflow_task_id = ""
        self._active_workflow_req = None
        self._active_workflow_input_ids: set[str] = set()
        self._disk_reclaim_lock = threading.RLock()
        self._unassign_lock = threading.Lock()
        self._unassigned = False
        self._live_starting = False
        self._engine_starting = False
        self.http = http or _create_http_session()
        self.http.trust_env = False
        if isinstance(self.http, requests.Session):
            self.http.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
        self._http_local = threading.local()
        self._warmup_local = threading.local()
        self._http_sessions_lock = threading.Lock()
        self._http_sessions: weakref.WeakSet[requests.Session] = weakref.WeakSet()
        self._http_finalizers: weakref.WeakKeyDictionary[
            requests.Session, weakref.finalize
        ] = weakref.WeakKeyDictionary()
        self.drive = drive or ColabOneDrive(root, catalog, http=self.http)
        self._dirty_seq: dict[str, int] = {}
        self._seq_counter = 0
        self._reconciled_tombstones: set[tuple[str, str, int]] = set()
        self._local_api_id_overrides: set[str] = set()
        self._comfy_output_export_lock = threading.RLock()
        self._manual_export_active = 0
        self._manual_export_idle = threading.Event()
        self._manual_export_idle.set()
        self._auto_export_queue: deque[str] = deque()
        self._auto_export_queued_ids: set[str] = set()
        self._auto_export_active = False
        self._auto_export_idle = threading.Event()
        self._auto_export_idle.set()
        self._auto_export_cancel = threading.Event()
        self._auto_export_release_wait_seconds = 15.0
        self._workflow_drive_sync_retry_delays: tuple[float, ...] = (0.3, 0.7)
        self._auto_export_backend_by_id: dict[str, tuple[str, str]] = {}
        self.drive_restored = False
        self._drive_restored_backend: tuple[str, str] | None = None
        self.service_revision = colabone_service_revision(
            Path(__file__).resolve().parents[1]
        )
        self.runtime_id = os.environ.get("COLABONE_RUNTIME_ID", uuid.uuid4().hex)
        self.location = infer_location_from_endpoint(self.runtime_id)
        if (root / "location.json").is_file():
            try:
                cached_loc = json.loads(
                    (root / "location.json").read_text(encoding="utf-8")
                )
                if isinstance(cached_loc, dict) and cached_loc.get("country"):
                    self.location = cached_loc
            except (OSError, ValueError):
                pass
        self.models = {
            m.id: m
            for m in map(
                ModelSpec.model_validate,
                json.loads((catalog / "presets.json").read_text(encoding="utf-8")),
            )
        }
        self._preset_api_ids = {mid: m.api_id for mid, m in self.models.items()}
        self.tasks: dict[str, ColabOneTask] = {}
        self.loaded = None
        self.active_options = {}
        self.active_llm_engine: dict[str, object] = {}
        self.proc = None
        self.chat_transport = None
        self.telemetry = ColabOneResourceSampler()
        self._telemetry_thread: threading.Thread | None = None
        self.last_active = time.time()
        self.idle_minutes = 30
        self.idle_countdown_seconds = 60
        self.release_mode = "idle"
        self.activity_until = 0.0
        self.deadline = 0.0
        self.release_reason = ""
        self.release_triggered_at = 0.0
        self.stopping = threading.Event()
        from server.public_api import ColabOnePublicGateway
        from server.comfyui import ColabOneComfyManager
        from server.live_studio import ColabOneLiveStudioManager

        self.public_api = ColabOnePublicGateway(self)
        self.comfy = ColabOneComfyManager(self)
        self.comfy.store.protected_inputs_provider = self._protected_workflow_input_ids
        self.comfy.store.protected_workflows_provider = self._protected_workflow_ids
        self.live = ColabOneLiveStudioManager(self.root, self.catalog, runtime=self)
        if (root / "models.json").exists():
            try:
                raw_models = json.loads(
                    (root / "models.json").read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                raw_models = []
            if isinstance(raw_models, list):
                for value in raw_models:
                    try:
                        model = ModelSpec.model_validate(value)
                    except ValueError:
                        continue
                    if (
                        not model.api_id
                        and model.id in self._preset_api_ids
                        and self._preset_api_ids[model.id]
                    ):
                        model = model.model_copy(
                            update={"api_id": self._preset_api_ids[model.id]}
                        )
                    elif model.api_id and model.api_id != self._preset_api_ids.get(
                        model.id, ""
                    ):
                        self._local_api_id_overrides.add(model.id)
                    self.models[model.id] = model
                self._mark_dirty("models")

    def _http_session(self):
        """Return a thread-local requests.Session for real HTTP usage, preserving test mocks."""
        if not isinstance(self.http, requests.Session):
            return self.http
        session = getattr(self._http_local, "session", None)
        if session is None:
            session = _create_http_session()
            self._http_local.session = session
            fin: weakref.finalize | None = None
            try:
                fin = weakref.finalize(
                    threading.current_thread(), _close_http_session, session
                )
            except TypeError:
                fin = None
            with self._http_sessions_lock:
                self._http_sessions.add(session)
                if fin is not None:
                    self._http_finalizers[session] = fin
        return session

    def close_http_sessions(self) -> None:
        with self._http_sessions_lock:
            sessions = list(self._http_sessions)
            finalizers = [self._http_finalizers.pop(s, None) for s in sessions]
            self._http_sessions.clear()
            self._http_finalizers.clear()
        self._http_local = threading.local()
        for fin in finalizers:
            if fin is not None:
                fin.detach()
        for session in sessions:
            _close_http_session(session)
        if isinstance(self.http, requests.Session):
            _close_http_session(self.http)
        close_drive = getattr(self.drive, "close_http_sessions", None)
        if callable(close_drive):
            close_drive()

    def _mark_dirty(self, key: str):
        with self.lock:
            self._seq_counter += 1
            self._dirty_seq[key] = self._seq_counter

    def _refresh_comfy_queue_if_needed(self) -> None:
        held_fn = getattr(self.lock, "held_by_current_thread", None)
        if callable(held_fn) and held_fn():
            return
        if self.comfy.is_running():
            try:
                self.comfy.queue_counts()
            except Exception:
                pass

    def _protected_workflow_input_ids(self) -> set[str]:
        with self.lock:
            protected: set[str] = set(self._active_workflow_input_ids)
            for item in self._workflow_queue:
                for ident in item.get("input_ids") or ():
                    if isinstance(ident, str) and ident:
                        protected.add(ident)
            return protected

    def _protected_workflow_ids(self) -> set[str]:
        with self.lock:
            protected: set[str] = set()
            for item in self._workflow_queue:
                if not isinstance(item, dict):
                    continue
                req = item.get("req")
                wf_id = getattr(req, "workflow_id", "") if req is not None else ""
                if isinstance(wf_id, str) and wf_id.strip():
                    protected.add(wf_id.strip())
                task = item.get("task")
                if (
                    task is not None
                    and isinstance(task.model_id, str)
                    and task.model_id.strip()
                ):
                    protected.add(task.model_id.strip())
            active_tid = self._active_workflow_task_id
            if active_tid:
                active_task = self.tasks.get(active_tid)
                if (
                    active_task is not None
                    and isinstance(active_task.model_id, str)
                    and active_task.model_id.strip()
                ):
                    protected.add(active_task.model_id.strip())
            for existing in self.tasks.values():
                if existing.kind != "comfyui_run":
                    continue
                with existing.lock:
                    st = existing.state
                    mid = existing.model_id
                if st in ("running", "queued") and isinstance(mid, str) and mid.strip():
                    protected.add(mid.strip())
            return protected

    def busy(
        self,
        *,
        _use_cached_queue: bool = False,
        _ignore_live_starting: bool = False,
        _ignore_task_id: str | None = None,
        _ignore_task_ids: set[str] | frozenset[str] | None = None,
    ):
        held_fn = getattr(self.lock, "held_by_current_thread", None)
        already_locked = bool(held_fn()) if callable(held_fn) else False
        ignored_ids = set(_ignore_task_ids) if _ignore_task_ids else set()
        if _ignore_task_id is not None:
            ignored_ids.add(_ignore_task_id)
        with self.lock:
            if self.resetting:
                return True
            if self._live_starting and not _ignore_live_starting:
                return True
            if any(
                not ignored_ids
                or (
                    isinstance(item, dict)
                    and item.get("task") is not None
                    and item["task"].id not in ignored_ids
                )
                for item in self._workflow_queue
            ):
                return True
            tasks = list(self.tasks.values())
        for t in tasks:
            if t.id in ignored_ids:
                continue
            with t.lock:
                st = t.state
            if st in ("running", "queued"):
                return True
        if self.comfy.is_running():
            try:
                if _use_cached_queue or already_locked:
                    cached_fn = getattr(self.comfy, "queue_counts_cached", None)
                    counts = (
                        cached_fn()
                        if callable(cached_fn)
                        else self.comfy.queue_counts()
                    )
                else:
                    counts = self.comfy.queue_counts()
                if sum(counts) > 0:
                    return True
            except Exception:
                pass
        return False

    def has_exclusive_busy(
        self,
        *,
        _use_cached_queue: bool = False,
        _ignore_live_starting: bool = False,
    ) -> bool:
        """Return True when any non-Public-API exclusive GPU/lifecycle work is active."""
        with self.lock:
            public_ids = {
                t.id
                for t in self.tasks.values()
                if t.kind in COLABONE_PUBLIC_API_TASK_KINDS
            }
        return self.busy(
            _use_cached_queue=_use_cached_queue,
            _ignore_live_starting=_ignore_live_starting,
            _ignore_task_ids=public_ids,
        )

    def _live_has_active_clients(self) -> bool:
        live = getattr(self, "live", None)
        if live is None:
            return False
        try:
            count_fn = getattr(live, "active_client_count", None)
            if callable(count_fn):
                return int(count_fn() or 0) > 0
            return bool(live.is_running())
        except Exception:
            return False

    def _has_active_auto_drive_exports(self) -> bool:
        with self.lock:
            return bool(self._auto_export_active or self._auto_export_queue)

    @synchronized
    def touch(self, hold_seconds=0):
        if self.quiescing:
            raise ColabOneConflictError("实例正在释放，无法延长闲置时间")
        self.last_active = time.time()
        self.activity_until = max(
            self.activity_until, self.last_active + hold_seconds
        )
        return self.idle_status(_use_cached_queue=True)

    def idle_status(self, now=None, *, _use_cached_queue: bool = False):
        now = time.time() if now is None else now
        active = (
            self.busy(_use_cached_queue=_use_cached_queue)
            or self._live_has_active_clients()
            or self._has_active_auto_drive_exports()
            or now < self.activity_until
        )
        elapsed = (
            0 if active else max(0, now - max(self.last_active, self.activity_until))
        )
        mode = getattr(self, "release_mode", "idle")
        if mode not in ("idle", "never", "cu_limit"):
            mode = "never" if self.idle_minutes <= 0 else "idle"
        if self.idle_minutes <= 0 or mode in ("never", "cu_limit"):
            return {
                "phase": "disabled",
                "remaining_seconds": 0,
                "countdown_seconds": self.idle_countdown_seconds,
                "idle_seconds": elapsed,
                "server_time": now,
                "release_mode": mode if mode in ("never", "cu_limit") else "never",
            }
        total = self.idle_minutes * 60
        warn_window = min(self.idle_countdown_seconds, total)
        remaining = max(0, total - elapsed)
        return {
            "phase": "active"
            if active
            else "countdown"
            if remaining <= warn_window
            else "watching",
            "remaining_seconds": remaining,
            "countdown_seconds": warn_window,
            "idle_seconds": elapsed,
            "server_time": now,
            "release_mode": "idle",
        }

    def claim_auto_release(self, now=None):
        self._refresh_comfy_queue_if_needed()
        with self.lock:
            now = time.time() if now is None else now
            if self.auto_releasing:
                return True
            if self.quiescing or self.resetting:
                return False
            budget_due = bool(self.deadline > 0 and now >= self.deadline)
            idle = self.idle_status(now)
            if budget_due or (
                idle["phase"] == "countdown" and idle["remaining_seconds"] <= 0
            ):
                self.release_reason = "deadline" if budget_due else "idle"
                self.release_triggered_at = now
                self.colabone_log_release("triggered", idle_seconds=idle["idle_seconds"])
                self.quiescing = True
                self.auto_releasing = True
                return True
            return False

    def colabone_log_release(self, event: str, **fields) -> None:
        # Call sites supply fixed diagnostic scalars only; never config bodies,
        # runtime addresses, tokens, exception messages, or task contents.
        record = {
            "event": event,
            "server_time": time.time(),
            "reason": self.release_reason,
            "triggered_at": self.release_triggered_at,
            "mode": self.release_mode,
            "deadline": self.deadline,
            "idle_minutes": self.idle_minutes,
            **fields,
        }
        try:
            print("COLABONE_RELEASE=" + json.dumps(record, separators=(",", ":")), flush=True)
        except (OSError, ValueError):
            pass  # Diagnostics must never interrupt release protection.

    def status(
        self,
        *,
        fast: bool = False,
        _live_avatars: list[dict] | None = None,
        _live_driving_motions: list[dict] | None = None,
    ):
        dead_proc = None
        with self.lock:
            if (
                self.proc
                and not self._engine_starting
                and self.proc.poll() is not None
            ):
                dead_proc = self.proc
                self.proc, self.loaded = None, None
                self.active_options = {}
                self.active_llm_engine = {}
            telemetry_alive = (
                self._telemetry_thread is not None
                and self._telemetry_thread.is_alive()
            )
            loaded = self.loaded
            active_options = self.active_options.copy()
            active_llm_engine = copy.deepcopy(self.active_llm_engine)
            location = copy.deepcopy(self.location)
            idle_minutes = self.idle_minutes
            release_mode = getattr(self, "release_mode", "idle")
            deadline = self.deadline
            release_reason = self.release_reason
            release_triggered_at = self.release_triggered_at
        if dead_proc is not None:
            self._terminate_engine_proc(dead_proc)
        try:
            comfy_status = dict(self.comfy.status(fast=fast) if fast else self.comfy.status())
        except TypeError:
            comfy_status = dict(self.comfy.status())
        comfy_running = bool(comfy_status.get("running"))
        live_kwargs: dict[str, object] = {}
        if fast:
            live_kwargs["fast"] = True
        if _live_avatars is not None:
            live_kwargs["avatar_count"] = len(_live_avatars)
        if _live_driving_motions is not None:
            live_kwargs["driving_motion_count"] = len(_live_driving_motions)
        try:
            live_status = dict(
                self.live.status(**live_kwargs) if live_kwargs else self.live.status()
            )
        except TypeError:
            live_status = dict(self.live.status())
        live_running = bool(live_status.get("running"))
        if loaded and live_running:
            active_engine = "llama+live_studio"
        elif live_running:
            active_engine = "live_studio"
        elif loaded:
            active_engine = "llama"
        elif comfy_running:
            active_engine = "comfyui"
        else:
            active_engine = None
        cached = None
        if telemetry_alive:
            cached = self.telemetry.latest(max_age=2.5)
            if cached is None:
                # Background telemetry thread is alive (may be waiting briefly on
                # nvidia-smi or /content writeback); reuse its last sample instead
                # of piling a redundant blocking nvidia-smi onto the HTTP thread.
                cached = self.telemetry.latest(max_age=30.0)
        elif fast:
            cached = self.telemetry.latest(max_age=30.0)
        if cached is not None:
            resources = cached
            gpu = cached["gpu"]
        else:
            gpu = self.gpu_info()
            resources = self.telemetry.sample(self.root, gpu_override=gpu)
        with self.lock:
            quiescing = self.quiescing
            resetting = self.resetting
            dirty_count = len(self._dirty_seq)
            auto_release_snap = copy.deepcopy(self._workflow_auto_release)
            queue_positions = {
                item["task"].id: idx
                for idx, item in enumerate(self._workflow_queue, 1)
                if isinstance(item, dict) and item.get("task") is not None
            }
            workflow_queue_pending = len(self._workflow_queue)
            task_entries = [
                (t, queue_positions.get(t.id, 0))
                for t in self.tasks.values()
            ]
        task_snapshots = [
            t.snapshot(queue_position=qpos)
            for t, qpos in task_entries
        ]
        comfy_status["auto_release"] = auto_release_snap
        comfy_status["workflow_queue_limit"] = COLABONE_WORKFLOW_QUEUE_MAX_PENDING
        comfy_status["workflow_queue_pending"] = workflow_queue_pending
        idle = self.idle_status(_use_cached_queue=True)
        try:
            drive_status = (
                self.drive.status(dirty_count, fast=True)
                if fast
                else self.drive.status(dirty_count)
            )
        except TypeError:
            drive_status = self.drive.status(dirty_count)
        return {
            "protocol": 7,
            "service_revision": self.service_revision,
            "service_supervision": True,
            "api_model_aliases": True,
            "public_api": self.public_api.snapshot(),
            "capabilities": [
                "public_api",
                "public_api_compaction_v2",
                "public_api_reasoning_policy",
                "public_api_reasoning_policy_v2",
                "comfyui",
                "comfyui_hf_token",
                "comfyui_drive_export",
                "comfyui_tts_preview",
                "comfyui_longcat_native",
                "comfyui_workflow_auto_release",
                "comfyui_live_studio",
                "comfyui_fashion_tryon",
                "comfyui_fashion_pose_studio",
                "comfyui_fashion_pose_3d",
                "comfyui_fashion_model_gen",
                "comfyui_fashion_model_gen_task_id",
                "comfyui_share_guard",
                "idle_release_modes",
                "comfyui_workflow_queue",
                "comfyui_anime_drama",
                "comfyui_short_drama_h3",
                "comfyui_short_drama_frames",
                "comfyui_short_drama_audio_guide",
                "comfyui_short_drama_views",
                "comfyui_short_drama_line_cue",
                "comfyui_short_drama_narration",
                "comfyui_short_drama_readings",
                "comfyui_short_drama_1080p",
                "comfyui_short_drama_score",
                "comfyui_short_drama_motion",
                "comfyui_short_drama_continuation",
                "comfyui_short_drama_subtitles",
                "comfyui_anime_gen",
                "comfyui_anime_gen_task_id",
                "comfyui_audio_extract",
                "comfyui_audio_extract_task_id",
                "llm_multi_engine",
                "llm_multi_concurrency",
                "llm_strata_engine",
                "llm_seal3_kv",
                "runtime_reset",
            ],
            "comfyui": comfy_status,
            "live_studio": live_status,
            "active_engine": active_engine,
            "llm_engine": active_llm_engine or None,
            "idle": idle,
            "id": self.runtime_id,
            "state": "releasing" if quiescing else "ready",
            "resetting": bool(resetting),
            "gpu": gpu,
            "resources": resources,
            "location": location,
            "loaded_model": loaded,
            "active_options": active_options,
            "disk_free": resources["disk"]["free_bytes"],
            "idle_remaining": idle["remaining_seconds"],
            "idle_minutes": idle_minutes,
            "release_mode": release_mode,
            "tasks": task_snapshots,
            "drive": drive_status,
            "deadline": deadline,
            "release_reason": release_reason,
            "release_triggered_at": release_triggered_at,
        }

    def detect_location(self) -> dict | None:
        detected = probe_vm_location(self._http_session())
        if not detected:
            return self.location
        with self.lock:
            existing_zone = (self.location or {}).get("zone") or ""
            existing_country = (self.location or {}).get("country") or ""
            if (
                existing_zone
                and not detected.get("zone")
                and existing_country == detected.get("country")
            ):
                detected["zone"] = existing_zone
            self.location = detected
            try:
                atomic_json(self.root / "location.json", detected, sync=False)
            except OSError:
                pass
            return copy.deepcopy(self.location)

    @staticmethod
    def gpu_info():
        return ColabOneResourceSampler.gpu_info()

    def installed(self, model):
        directory = self.models_dir / model.id
        try:
            receipt = json.loads(
                (directory / "verified.json").read_text(encoding="utf-8")
            )
            return all(
                (
                    (f.path in receipt and not f.sha256)
                    or receipt.get(f.path) == f.sha256
                )
                and (directory / f.path).stat().st_size == f.size
                for f in model.files
            )
        except (OSError, ValueError):
            return False

    def _partial_cached_bytes(self, model) -> int:
        directory = self.models_dir / model.id
        if not directory.exists():
            return 0
        total = 0
        for f in model.files:
            target = directory / f.path
            try:
                if target.exists() and target.stat().st_size == f.size:
                    total += f.size
                    continue
            except OSError:
                pass
            partial = target.with_name(target.name + ".part")
            try:
                total += min(f.size, cached_bytes(partial, f.size, f.sha256))
            except OSError:
                pass
        return total

    def list_models(self):
        with self.lock:
            models_snapshot = list(self.models.values())
            loaded_id = self.loaded
        out = []
        for m in models_snapshot:
            size = sum(f.size for f in m.files)
            downloaded = self.installed(m)
            out.append(
                m.model_dump()
                | {
                    "api_id": resolve_colabone_api_model_id(m),
                    "downloaded": downloaded,
                    "loaded": loaded_id == m.id,
                    "size": size,
                    "cached_bytes": size if downloaded else self._partial_cached_bytes(m),
                }
            )
        return out

    def add_model(self, spec):
        m = ModelSpec.model_validate(spec)
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            existing = self.models.get(m.id)
            if existing and existing != m:
                if (
                    existing.files != m.files
                    or getattr(existing, "kind", "chat") != getattr(m, "kind", "chat")
                ):
                    raise ColabOneConflictError("同名模型配置不同，请使用新模型 ID")
            if not m.api_id and existing and existing.api_id:
                m = m.model_copy(update={"api_id": existing.api_id})
            elif m.api_id and m.api_id != self._preset_api_ids.get(m.id, ""):
                self._local_api_id_overrides.add(m.id)
            self.models[m.id] = m
            atomic_json(
                self.root / "models.json",
                [x.model_dump() for x in self.models.values()],
                sync=False,
            )
            self._mark_dirty("models")
        return m.model_dump() | {"api_id": resolve_colabone_api_model_id(m)}

    def update_model_api_id(self, model_id: str, api_id: str):
        clean_api_id = validate_colabone_api_model_id(api_id, allow_empty=True)
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            existing = self.models.get(model_id)
            if existing is None:
                raise KeyError(model_id)
            target_api_id = (
                clean_api_id
                if clean_api_id
                else self._preset_api_ids.get(model_id, "")
            )
            updated = existing.model_copy(update={"api_id": target_api_id})
            self.models[model_id] = updated
            self._local_api_id_overrides.add(model_id)
            atomic_json(
                self.root / "models.json",
                [x.model_dump() for x in self.models.values()],
                sync=False,
            )
            self._mark_dirty("models")
        return updated.model_dump() | {"api_id": resolve_colabone_api_model_id(updated)}

    def submit(
        self,
        kind,
        model_id,
        fn,
        *,
        wait_for_public_api=False,
        initial_state="running",
    ):
        self._refresh_comfy_queue_if_needed()
        is_public_api_task = kind in COLABONE_PUBLIC_API_TASK_KINDS
        notify_public_scheduler = False
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            public_tasks = []
            if is_public_api_task:
                if self.has_exclusive_busy():
                    raise ColabOneConflictError("请等待当前任务完成，或先停止它")
            else:
                all_public_tasks = (
                    [
                        task
                        for task in self.tasks.values()
                        if task.kind in COLABONE_PUBLIC_API_TASK_KINDS
                        and task.state in ("running", "queued")
                    ]
                    if wait_for_public_api
                    else []
                )
                public_tasks = list(all_public_tasks)
                # Reserve the next exclusive GPU operation atomically. Already-running
                # API requests drain cleanly while queued-only waiters abort immediately
                # and new API requests see this exclusive task as busy.
                can_wait = bool(all_public_tasks) and not self.busy(
                    _ignore_task_ids={task.id for task in all_public_tasks}
                )
                if self.busy() and not can_wait:
                    raise ColabOneConflictError("请等待当前任务完成，或先停止它")
                if all_public_tasks:
                    notify_public_scheduler = True
            # Evict oldest finished tasks once history exceeds 50 entries.
            finished_ids = [
                tid
                for tid, existing in self.tasks.items()
                if existing.state not in ("running", "queued")
            ]
            while len(finished_ids) >= 50:
                self.tasks.pop(finished_ids.pop(0), None)
            t = ColabOneTask(kind, model_id, initial_state=initial_state)
            if public_tasks:
                t.update(message="正在等待当前 API 请求完成，随后应用所选模型配置")
            self.tasks[t.id] = t
            self.last_active = time.time()

        if notify_public_scheduler:
            notify_fn = getattr(getattr(self, "public_api", None), "notify_scheduler", None)
            if callable(notify_fn):
                notify_fn()

        def run():
            final_state = "failed"
            final_progress = None
            final_error = ""
            try:
                for previous in public_tasks:
                    while True:
                        t.check()
                        if self.quiescing or self.resetting or self.stopping.is_set():
                            raise ColabOneCancelledError("操作已取消")
                        with previous.lock:
                            if previous.state not in ("running", "queued"):
                                break
                        t.cancel.wait(0.05)
                t.check()
                if public_tasks:
                    t.update(message="正在应用所选模型配置")
                fn(t)
                t.check()
                final_state = "completed"
                final_progress = 1
            except ColabOneCancelledError:
                final_state = "cancelled"
            except Exception as exc:
                final_state = "failed"
                raw_err = _scrub_secret_text(str(exc) or type(exc).__name__)
                if len(raw_err) > 500:
                    final_error = f"{raw_err[:140]} ... {raw_err[-355:]}"
                else:
                    final_error = raw_err
            finally:
                with self.lock:
                    self.last_active = time.time()
                with t.lock:
                    transfer = t.transfer
                transfer_snap = None
                if transfer is not None:
                    transfer_lock = getattr(transfer, "lock", None)
                    if transfer_lock is not None:
                        with transfer_lock:
                            transfer.phase = final_state
                    else:
                        transfer.phase = final_state
                    transfer_snap = transfer.snapshot()
                with t.lock:
                    if final_error:
                        t.error = final_error
                    if final_progress is not None:
                        t.progress = final_progress
                    t.finished_at = time.time()
                    base_mono = (
                        t._run_started_monotonic
                        if t._run_started_monotonic is not None
                        else t._started_monotonic
                    )
                    t.elapsed_seconds = round(
                        max(0.0, time.monotonic() - base_mono), 3
                    )
                    t.state = final_state
                    if transfer is not None:
                        t.note(
                            {
                                "completed": "下载完成，全部文件 SHA-256 校验通过",
                                "cancelled": "下载已取消，保留完成的分块以便续传",
                                "failed": "下载失败：" + t.error,
                            }.get(t.state, t.state)
                        )
                    done_payload = t._done_payload_locked(transfer_snap)
                    t.emit("done", done_payload)
                if (
                    kind == "comfyui_run"
                    and final_state != "completed"
                    and not getattr(t, "skip_auto_release", False)
                ):
                    with self.lock:
                        bound_tid = self._workflow_auto_release.get("task_id")
                        if bound_tid == t.id or (
                            bound_tid == ""
                            and (
                                self._pending_workflow_auto_release
                                or self._workflow_auto_release.get("enabled")
                            )
                        ):
                            cur_ar_state = str(
                                self._workflow_auto_release.get("state") or ""
                            )
                            if (
                                self._pending_workflow_auto_release
                                or self._workflow_auto_release.get("enabled")
                                or cur_ar_state in ("armed", "syncing", "releasing")
                            ):
                                self._pending_workflow_auto_release = False
                                self._workflow_auto_release["enabled"] = False
                                self._workflow_auto_release["state"] = "skipped"
                                self._workflow_auto_release["error"] = ""
                                self._workflow_auto_release["message"] = (
                                    "工作流已取消，已保留当前实例"
                                    if final_state == "cancelled"
                                    else "工作流未成功完成，已保留当前实例"
                                )
                                self._workflow_auto_release["updated_at"] = time.time()

        threading.Thread(target=run, daemon=True).start()
        return t.snapshot()

    def cancel_task(self, task_id: str) -> dict:
        notify_public = False
        with self.lock:
            task = self.tasks.get(task_id)
            if task is None:
                raise KeyError(task_id)
            is_public_api = task.kind in COLABONE_PUBLIC_API_TASK_KINDS
            with task.lock:
                if task.state == "queued" and not is_public_api:
                    self._workflow_queue = [
                        item
                        for item in self._workflow_queue
                        if not (isinstance(item, dict) and item.get("task") is task)
                    ]
                    task.cancel.set()
                    task.state = "cancelled"
                    task.finished_at = time.time()
                    task.elapsed_seconds = 0.0
                    task.message = "已移出等待队列"
                    done_payload = task._done_payload_locked()
                    task.emit("done", done_payload)
                    return task.snapshot()
            notify_public = is_public_api
        task.request_cancel()
        if notify_public:
            notify_fn = getattr(getattr(self, "public_api", None), "notify_scheduler", None)
            if callable(notify_fn):
                notify_fn()
        return task.snapshot()

    def _cancel_workflow_queue_locked(
        self, target_ids: set[str] | None = None
    ) -> list[str]:
        cancelled_ids: list[str] = []
        now = time.time()
        remaining: list[dict[str, object]] = []
        for item in self._workflow_queue:
            task = item.get("task") if isinstance(item, dict) else None
            if task is None:
                continue
            if target_ids is not None and task.id not in target_ids:
                remaining.append(item)
                continue
            with task.lock:
                if task.state != "queued":
                    continue
                task.cancel.set()
                task.state = "cancelled"
                task.finished_at = now
                task.elapsed_seconds = 0.0
                task.message = "已移出等待队列"
                done_payload = task._done_payload_locked()
                task.emit("done", done_payload)
                cancelled_ids.append(task.id)
        self._workflow_queue = remaining
        return cancelled_ids

    def clear_comfyui_workflow_queue(
        self, task_ids: list[str] | None = None
    ) -> dict:
        target_ids: set[str] | None = None
        if task_ids is not None:
            if not isinstance(task_ids, (list, tuple)):
                raise ValueError("任务编号列表格式不合法")
            if len(task_ids) > 32:
                raise ValueError("单次最多移出 32 个排队任务")
            target_ids = set()
            for raw_id in task_ids:
                if not isinstance(raw_id, str) or not _WORKFLOW_TASK_ID_RE.fullmatch(
                    raw_id
                ):
                    raise ValueError("任务编号格式不合法")
                target_ids.add(raw_id)
        with self.lock:
            cancelled_ids = self._cancel_workflow_queue_locked(target_ids=target_ids)
        return {"ok": True, "cancelled_ids": cancelled_ids}

    def download(self, model_id, token="", threads=16, load=False, options=None):
        if threads not in (16, 32):
            raise ValueError("下载线程数请选择 16 或 32")
        clean_token = _validate_hf_token(token)
        self._refresh_comfy_queue_if_needed()
        with self.lock:
            model = self.models[model_id]
            load_spec = model
            if load and options:
                if model.kind != "chat":
                    raise ValueError("上下文参数仅用于聊天模型")
                load_spec = ModelSpec.model_validate(model.model_dump() | options)
            already = self.installed(model)
            initial_kind = "load" if (load and already) else "download"

            def pipeline(t):
                try:
                    if not self.installed(model):
                        self._download(t, model, clean_token, threads)
                        if load and t.transfer:
                            transfer_lock = getattr(t.transfer, "lock", None)
                            if transfer_lock is not None:
                                with transfer_lock:
                                    t.transfer.phase = "completed"
                            else:
                                t.transfer.phase = "completed"
                            t.note("下载完成，全部文件 SHA-256 校验通过")
                            t.update(transfer=None)
                    if load:
                        t.check()
                        t.update(
                            kind="load",
                            progress=0.95,
                            message="正在将模型装载到远端 GPU 显存",
                        )
                        if clean_token:
                            self._load(t, load_spec, hf_token=clean_token)
                        else:
                            self._load(t, load_spec)
                except ColabOneCancelledError:
                    raise
                except Exception as exc:
                    scrubbed = _scrub_secret_text(
                        str(exc) or type(exc).__name__, token, clean_token
                    )
                    if scrubbed != str(exc):
                        raise RuntimeError(scrubbed) from None
                    raise

            return self.submit(initial_kind, model_id, pipeline, wait_for_public_api=True)

    def _download(self, task, model, token, threads=16):
        clean_token = _validate_hf_token(token)
        directory = self.models_dir / model.id
        directory.mkdir(exist_ok=True)
        total = sum(f.size for f in model.files)
        transfer = ColabOneTransfer(total, threads)
        transfer.count = len(model.files)
        task.update(transfer=transfer)
        task.note(
            f"准备下载 {model.name}：{len(model.files)} 个文件，共 {total / 1024**3:.2f} GiB，{threads} 线程，目标为远端 GPU 磁盘"
        )
        remaining = max(0, total - self._partial_cached_bytes(model))
        free = shutil.disk_usage(directory).free
        task.note(
            f"远端可用磁盘 {free / 1024**3:.1f} GiB，本次预计新增 {remaining / 1024**3:.1f} GiB"
        )
        if free < remaining + 512 * 1024**2:
            raise RuntimeError("远端磁盘空间不足，请删除其他已下载模型")

        receipt_path = directory / "verified.json"
        if receipt_path.is_symlink():
            raise ValueError("verified.json 不能是符号链接")
        existing_receipt: dict[str, str] = {}
        if receipt_path.exists():
            try:
                loaded_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
                if isinstance(loaded_receipt, dict):
                    existing_receipt = {
                        str(k): str(v) for k, v in loaded_receipt.items()
                    }
            except (OSError, ValueError):
                existing_receipt = {}

        receipt: dict[str, str] = {}
        receipt_lock = threading.Lock()
        done = 0
        skipped_files = 0
        pending_items: list[ColabOneDownloadItem] = []
        headers = {"Authorization": f"Bearer {clean_token}"} if clean_token else {}
        stats = task.transfer

        for index, file in enumerate(model.files, 1):
            task.check()
            target = directory / file.path
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_name(target.name + ".part")
            if target.is_dir() and not target.is_symlink():
                raise ValueError(f"模型目标路径已存在同名目录：{file.path}")
            if (
                target.exists()
                and not target.is_symlink()
                and target.is_file()
                and target.stat().st_size == file.size
            ):
                already_verified = (
                    (file.path in existing_receipt and not file.sha256)
                    or existing_receipt.get(file.path) == file.sha256
                )
                if not already_verified:
                    if not file.sha256:
                        already_verified = True
                    else:
                        with stats.lock:
                            stats.file, stats.index = file.path, index
                        already_verified = self.sha256(target, task) == file.sha256
                if already_verified:
                    with receipt_lock:
                        receipt[file.path] = file.sha256
                    done += file.size
                    skipped_files += 1
                    with stats.lock:
                        stats.downloaded = done
                        stats.resumed += file.size
                        stats.completed_files = skipped_files
                    if total > 0:
                        task.update(progress=done / total)
                    task.note(
                        f"文件 {index}/{len(model.files)} 已存在且校验通过，跳过：{file.path}"
                    )
                    continue
                target.unlink()
                task.note("发现未通过校验的文件，重新下载", "warning")
            elif target.exists() or target.is_symlink():
                target.unlink()
                task.note("发现未通过校验的文件，重新下载", "warning")

            url = f"https://huggingface.co/{file.repo}/resolve/{file.revision}/{quote(file.path)}"

            def _make_on_verified(rel_path: str, digest: str):
                def _record():
                    with receipt_lock:
                        receipt[rel_path] = digest
                        atomic_json(receipt_path, dict(receipt))

                return _record

            pending_items.append(
                ColabOneDownloadItem(
                    url=url,
                    headers=dict(headers),
                    partial=partial,
                    target=target,
                    size=file.size,
                    sha256=file.sha256,
                    display_name=file.path,
                    index=index,
                    file_count=len(model.files),
                    on_verified=_make_on_verified(file.path, file.sha256),
                )
            )

        if receipt and receipt != existing_receipt:
            with receipt_lock:
                atomic_json(receipt_path, dict(receipt))

        if pending_items:
            with stats.lock:
                stats.file = pending_items[0].display_name
                stats.index = pending_items[0].index
            # An invalid existing final file must not exempt this transfer from disk checks.
            required = sum(
                max(0, it.size - cached_bytes(it.partial, it.size, it.sha256))
                for it in pending_items
            )
            if shutil.disk_usage(directory).free < required + 512 * 1024**2:
                raise RuntimeError("远端磁盘空间不足，请删除其他已下载模型")

            custom_get = (
                None if isinstance(self.http, requests.Session) else self.http.get
            )
            download_files_parallel(
                pending_items,
                task,
                done_initial=done,
                completed_initial_files=skipped_files,
                threads=threads,
                max_concurrent_files=DEFAULT_MAX_CONCURRENT_FILES,
                get=custom_get,
                enable_xet=True,
                file_label="文件",
                abort_response_fn=lambda resp: _abort_response(resp),
            )

        with task.transfer.lock:
            task.transfer.downloaded = total
            task.transfer.completed_files = len(model.files)
            task.transfer.active_files = 0
            task.transfer.active_filenames = []
            task.transfer.verifying_files = 0
            elapsed = max(time.monotonic() - task.transfer.started, 0.1)
            received_bytes = task.transfer.received
            resumed_bytes = task.transfer.resumed
            backend_name = task.transfer.backend
        backend_suffix = (
            "（Xet 加速）"
            if backend_name == "xet"
            else ("（Xet + HTTP 并行）" if backend_name == "mixed" else "")
        )
        task.note(
            f"全部文件已验证：{total / 1024**3:.2f} GiB，用时 {elapsed:.1f} 秒，平均传输 {received_bytes / elapsed / 1024**2:.1f} MiB/s；复用 {resumed_bytes / 1024**2:.1f} MiB{backend_suffix}"
        )
        atomic_json(receipt_path, receipt)

    def _download_single(self, url, headers, partial, file, task, done):
        if partial.is_symlink():
            raise ValueError("下载临时文件不能是符号链接")
        offset = partial.stat().st_size if partial.exists() else 0
        if offset > file.size:
            partial.unlink()
            offset = 0
        stats = task.transfer
        with stats.lock:
            stats.downloaded = done + offset
            stats.resumed += offset
            stats.phase = "downloading"
        if offset == file.size:
            return
        max_attempts = 3
        max_requests = max(16, min(256, (file.size // (1024 * 1024)) + 16))
        active_lock = threading.Lock()
        active_response = [None]

        def _cancel_active_response():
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
            error_attempts = 0
            short_attempts = 0
            total_requests = 0
            while offset < file.size:
                if total_requests >= max_requests:
                    raise RuntimeError("单连接分段续传次数超限，已保留已完成部分以便续传")
                total_requests += 1
                task.check()
                if partial.is_symlink():
                    raise ValueError("下载临时文件不能是符号链接")
                req_headers = dict(headers)
                req_headers["Accept-Encoding"] = "identity"
                if offset:
                    req_headers["Range"] = f"bytes={offset}-"
                before_offset = offset
                response_status = 0
                with stats.lock:
                    stats.active = 1
                try:
                    with self._http_session().get(
                        url, headers=req_headers, stream=True, timeout=(10, 30)
                    ) as response:
                        with active_lock:
                            active_response[0] = response
                        if task.cancel.is_set():
                            _cancel_active_response()
                            task.check()
                        response_status = response.status_code
                        if response_status == 416 and offset > 0:
                            error_attempts += 1
                            with stats.lock:
                                stats.resumed = max(0, stats.resumed - offset)
                                stats.downloaded = done
                            partial.unlink(missing_ok=True)
                            offset = 0
                            if error_attempts >= max_attempts:
                                raise RuntimeError("单连接下载失败（HTTP 416）")
                            continue
                        response.raise_for_status()
                        if offset and response_status != 206:
                            with stats.lock:
                                stats.resumed = max(0, stats.resumed - offset)
                            offset = 0
                        if response_status == 206:
                            cr = response.headers.get("Content-Range", "").strip()
                            if not cr.startswith(f"bytes {offset}-") or (
                                "/" in cr and not cr.endswith(f"/{file.size}")
                            ):
                                raise RuntimeError("下载范围响应不匹配，请重试")
                        if partial.is_symlink():
                            raise ValueError("下载临时文件不能是符号链接")
                        with partial.open("ab" if offset else "wb") as stream:
                            try:
                                for block in response.iter_content(1024**2):
                                    task.check()
                                    if not block:
                                        continue
                                    if offset + len(block) > file.size:
                                        raise RuntimeError("远端文件大于清单声明的大小")
                                    stream.write(block)
                                    offset += len(block)
                                    stats.wire(len(block))
                                    now = time.monotonic()
                                    should_report = False
                                    with stats.lock:
                                        stats.downloaded = done + offset
                                        total_bytes = stats.total
                                        cur_downloaded = stats.downloaded
                                        if now - stats.last_report >= 5:
                                            stats.last_report = now
                                            should_report = True
                                    task.update(progress=(done + offset) / total_bytes)
                                    if should_report:
                                        view = stats.snapshot()
                                        task.note(
                                            f"进度 {100 * cur_downloaded / total_bytes:.1f}% · {cur_downloaded / 1024**3:.2f}/{total_bytes / 1024**3:.2f} GiB · {view['speed_bps'] / 1024**2:.1f} MiB/s · 单连接"
                                        )
                            finally:
                                stream.flush()
                                try:
                                    os.fsync(stream.fileno())
                                except OSError:
                                    pass
                    if offset >= file.size:
                        return
                    if offset > before_offset:
                        error_attempts = 0
                        if response_status == 206:
                            # Valid 206 sub-range continuation; immediately request next range.
                            continue
                        short_attempts += 1
                        if short_attempts >= max_attempts:
                            raise RuntimeError("单连接下载提前中断，已保留已完成部分以便续传")
                        task.note(
                            f"单连接传输提前结束，正在从 {offset}/{file.size} 字节续传（重试 {short_attempts}/{max_attempts - 1}）",
                            "warning",
                        )
                        if task.cancel.wait(min(1.0, 0.25 * short_attempts)):
                            task.check()
                        continue
                    error_attempts += 1
                    if error_attempts >= max_attempts:
                        raise RuntimeError("单连接下载未完成，已保留已完成部分以便续传")
                    task.note(
                        f"单连接下载未取得进展，重试 {error_attempts}/{max_attempts - 1}",
                        "warning",
                    )
                    if task.cancel.wait(min(2.0, 0.5 * error_attempts)):
                        task.check()
                except requests.HTTPError as exc:
                    task.check()
                    status_code = getattr(
                        getattr(exc, "response", None), "status_code", None
                    )
                    error_attempts += 1
                    if (
                        status_code not in (429, 500, 502, 503, 504)
                        or error_attempts >= max_attempts
                    ):
                        if status_code in (401, 403):
                            raise RuntimeError(
                                f"单连接下载鉴权失败（HTTP {status_code}），请在设置中检查 Hugging Face Token"
                            ) from None
                        raise RuntimeError(
                            f"单连接下载失败（HTTP {status_code or type(exc).__name__}）"
                        ) from None
                    task.note(
                        f"单连接下载重试 {error_attempts}/{max_attempts - 1}（HTTP {status_code}）",
                        "warning",
                    )
                    if task.cancel.wait(2 ** (error_attempts - 1)):
                        task.check()
                except requests.RequestException as exc:
                    task.check()
                    error_attempts += 1
                    if (
                        isinstance(
                            exc,
                            (
                                requests.exceptions.InvalidHeader,
                                requests.exceptions.InvalidURL,
                            ),
                        )
                        or error_attempts >= max_attempts
                    ):
                        raise RuntimeError(
                            f"单连接下载失败（{type(exc).__name__}）"
                        ) from None
                    task.note(
                        f"单连接下载重试 {error_attempts}/{max_attempts - 1}（{type(exc).__name__}）",
                        "warning",
                    )
                    if task.cancel.wait(2 ** (error_attempts - 1)):
                        task.check()
                except Exception:
                    if task.cancel.is_set():
                        task.check()
                    raise
                finally:
                    with active_lock:
                        active_response[0] = None
                    with stats.lock:
                        stats.active = 0
        finally:
            if task_lock is not None:
                with task_lock:
                    if getattr(task, "cancel_hook", None) is _cancel_active_response:
                        task.cancel_hook = prev_cancel_hook
            elif getattr(task, "cancel_hook", None) is _cancel_active_response:
                task.cancel_hook = prev_cancel_hook

    @staticmethod
    def sha256(path, task=None):
        h = hashlib.sha256()
        with path.open("rb") as f:
            while chunk := f.read(8 * 1024**2):
                if task:
                    task.check()
                h.update(chunk)
        return h.hexdigest()

    def prepare_engine(self, task):
        config = json.loads((self.catalog / "engine.json").read_text(encoding="utf-8"))
        root = self.root / "engine" / config["tag"]
        binaries = (
            list(root.rglob("llama-server")) if (root / ".complete").exists() else []
        )
        if binaries:
            task.note("复用远端已安装的 CUDA 推理引擎")
            return binaries[0]
        root.mkdir(parents=True, exist_ok=True)
        task.note("首次加载，准备远端 CUDA 推理引擎 " + config["tag"])
        active_lock = threading.Lock()
        active_response = [None]

        def _cancel_active_response():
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
            for i, asset in enumerate(config["assets"]):
                task.check()
                task.note(f"下载引擎组件 {i + 1}/{len(config['assets'])}")
                task.update(message="安装远端 CUDA 推理引擎")
                target = root / f"asset-{i}.tar.gz"
                asset_started = time.monotonic()
                downloaded_bytes = 0
                try:
                    with self._http_session().get(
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
                                    raise RuntimeError("推理引擎下载超时，请稍后重试")
                                if not chunk:
                                    continue
                                downloaded_bytes += len(chunk)
                                if downloaded_bytes > max_asset_bytes:
                                    raise RuntimeError("推理引擎安装包大小异常")
                                out.write(chunk)
                            out.flush()
                            try:
                                os.fsync(out.fileno())
                            except OSError:
                                pass
                    if not asset["sha256"] or self.sha256(target, task) != asset["sha256"]:
                        raise RuntimeError("推理引擎 SHA-256 校验失败")
                    task.note(f"引擎组件 {i + 1} 校验通过，正在解压")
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
        binaries = list(root.rglob("llama-server"))
        if not binaries:
            raise RuntimeError("推理引擎包中没有 llama-server")
        (root / ".complete").touch()
        task.note("远端 CUDA 推理引擎安装完成")
        return binaries[0]

    @staticmethod
    def _model_vram_mib(model: ModelSpec | None) -> int:
        if model is None:
            return 0
        min_vram = int(getattr(model, "min_vram_mib", 0) or 0)
        if min_vram > 0:
            return min_vram
        files = getattr(model, "files", None) or []
        total_bytes = sum(int(getattr(f, "size", 0) or 0) for f in files)
        return max(0, total_bytes // (1024 * 1024))

    def _loaded_model_vram_mib(self) -> int:
        with self.lock:
            loaded_id = self.loaded
            model = self.models.get(loaded_id) if loaded_id else None
        return self._model_vram_mib(model)

    _AUX_KIND_ZH_LABELS = {
        "vision": "视觉组件 mmproj",
        "drafter": "投机草稿模型",
        "lora": "LoRA 适配器",
        "table": "独立词表",
        "patch": "权重补丁",
        "imatrix": "量化校准矩阵",
        "tokenizer": "分词词表",
    }

    @classmethod
    def _assert_not_auxiliary_gguf_model(cls, m) -> None:
        if getattr(m, "format", "gguf") != "gguf":
            return
        files = list(getattr(m, "files", None) or [])
        primary_file = next(
            (f for f in files if getattr(f, "role", "model") in ("", "model")),
            files[0] if files else None,
        )
        if primary_file is None or not is_auxiliary_gguf(primary_file.path):
            return
        aux_kind = classify_auxiliary_gguf(primary_file.path)
        kind_label = cls._AUX_KIND_ZH_LABELS.get(aux_kind, aux_kind or "辅助权重")
        raise ColabOneConflictError(
            f"该文件（{Path(primary_file.path).name}）属于辅助权重（{kind_label}），不能作为主模型单独装载，请在模型列表中移除并改选完整主模型权重"
        )

    def load(self, model_id, options=None):
        self._refresh_comfy_queue_if_needed()
        with self.lock:
            m = self.models[model_id]
            if options:
                if m.kind != "chat":
                    raise ValueError("上下文参数仅用于聊天模型")
                m = ModelSpec.model_validate(m.model_dump() | options)
            self._assert_not_auxiliary_gguf_model(m)
            if not self.installed(m):
                raise ColabOneConflictError("请先下载模型到当前远端实例")
            model_vram_mib = self._model_vram_mib(m)

        # Preflight Live Studio co-location outside self.lock to avoid disk I/O or nvidia-smi under lock.
        if self.live.is_running():
            live_st = self.live.status()
            current_live_cfg = live_st.get("active_config") or {}
            gpu = self.gpu_info()
            vram = self.live.check_vram(
                current_live_cfg,
                gpu,
                loaded_model_vram_mib=model_vram_mib,
            )
            can_colocate = bool(vram.get("ok") and vram.get("can_co_locate_llm"))
            if isinstance(live_st, dict) and "active_clients" in live_st:
                has_clients = int(live_st.get("active_clients") or 0) > 0
            else:
                has_clients = self._live_has_active_clients()
            if not can_colocate and has_clients:
                raise ColabOneConflictError(
                    "实时直播正在推流，当前显存不足以同时装载该模型，请先停止直播或选择更小模型"
                )

        return self.submit("load", model_id, lambda t: self._load(t, m), wait_for_public_api=True)

    @staticmethod
    def _is_benign_engine_log_line(line: str) -> bool:
        low = line.lower()
        return (
            "llama.cpp/pull/25655" in low
            or "no api key is set and cors allows all origins" in low
        )

    COLABONE_FATAL_ENGINE_LOAD_MARKERS = (
        "unknown model architecture",
        "unknown pre-tokenizer type",
        "unknown tokenizer",
        "not a gguf file",
        "invalid magic",
        "gguf_init_from_file: failed to open",
        "failed to open gguf",
        "missing tensor",
    )

    @classmethod
    def _summarize_engine_error(
        cls, log_text: str, returncode: int | None = None
    ) -> str:
        lines = [
            ln.strip()
            for ln in (log_text or "").splitlines()
            if ln.strip() and not cls._is_benign_engine_log_line(ln)
        ]
        key_markers = (
            " E ",
            "error:",
            "failed to",
            "cudamalloc failed",
            "cuda error",
            "out of memory",
            "common_fit_params:",
            "does not support",
            "does not divide",
            "unknown model architecture",
            "not a gguf",
            "invalid magic",
            "missing tensor",
            "ggml_backend",
            "ggml_assert",
            "terminate called",
            "what():",
            "assertion",
            "segmentation fault",
            "aborted",
            "strata serve:",
            "strata generate:",
            "verify:",
            "directfile:",
            "no vram is left",
            "not enough ram",
            "has no gpu kernels",
            "no gpu kernels",
            "unknown option",
            "unrecognized option",
            "cannot open ",
        )
        important: list[str] = []
        for ln in lines:
            low = ln.lower()
            if any(
                marker in ln or marker in low
                for marker in key_markers + cls.COLABONE_FATAL_ENGINE_LOAD_MARKERS
            ):
                if not important or important[-1] != ln:
                    important.append(ln)
        # The final messages only describe teardown. Keep the actual loader
        # failure, even when auto-fit and server cleanup repeat generic errors.
        causes = [
            ln for ln in important
            if any(marker in ln.lower() for marker in cls.COLABONE_FATAL_ENGINE_LOAD_MARKERS)
        ]
        if not causes:
            wrappers = (
                "llama_model_load_from_file_impl: failed to load model",
                "common_init_: failed to load model",
                "load_model: failed to load model",
                "exiting due to model loading error",
                "common_fit_params: encountered an error while trying to fit params to free device memory: failed to load model",
                'file "',
                "raise enginedied",
                "enginedied:",
                "the engine exited before it was ready",
                "the engine process ended:",
                "the engine log's last lines:",
                "traceback (most recent call last):",
            )
            causes = [ln for ln in important if not any(w in ln.lower() for w in wrappers)]
        selected = causes[-4:] or important[-4:] or lines[-4:]
        # Ignore timestamps when deduplicating the same error from fit/load.
        unique: dict[str, str] = {}
        for ln in selected:
            key = re.sub(r"^\d[\d.:]*\s+[A-Z]\s+", "", ln)
            unique.setdefault(key, ln)
        selected = list(unique.values())
        summary = " | ".join(selected)
        if len(summary) > 420:
            summary = summary[:417].rstrip() + "..."
        if returncode in (-9, 137):
            oom_hint = "推理进程被系统终止（可能因系统内存不足 OOM）"
            return f"{oom_hint}：{summary}" if summary else oom_hint
        return summary

    @classmethod
    def _is_fatal_non_retryable_load_error(cls, log_text: str) -> bool:
        low = (log_text or "").lower()
        # Auto-fit wraps tokenizer/architecture failures too; its presence is
        # not evidence of memory pressure. Resource failures remain retryable
        # unless an independent, definitive model-format failure is present.
        return any(
            tok in low for tok in cls.COLABONE_FATAL_ENGINE_LOAD_MARKERS
        )

    @staticmethod
    def _plan_context_length(args: list[str], default_ctx: int) -> int:
        try:
            idx = args.index("--ctx-size")
            return int(args[idx + 1])
        except (ValueError, IndexError):
            return default_ctx

    def host_memory_mib(self) -> int:
        info = ColabOneResourceSampler.memory_info()
        avail = int(info.get("available_bytes") or 0)
        return avail // (1024 * 1024)

    def _build_llama_load_plans(
        self, engine: Path, m: ModelSpec, model_path: Path, gpu: dict
    ) -> tuple[bool, list[tuple[str, list[str]]]]:
        """Build ordered scenario-based llama-server launch plans.

        Verified against llama.cpp (b12977) `common/fit.cpp`:
        - `common_fit_params()` aborts immediately if `n_gpu_layers != -1`
          (`auto`) OR if `tensor_buft_overrides` is non-empty (`-ot`,
          `--n-cpu-moe`, `--cpu-moe`).
        - Large PLE tensors (`per_layer_token_embd` > 4 GiB) are handled
          natively by `--lazy-mode auto` (CPU mmap lazy read) before tensor
          overrides run, while `--fit on` natively balances MoE experts and
          dense layers across VRAM and Host RAM.
        - MLA architectures (DeepSeek / GLM-5 / Kimi) reject asymmetric K/V
          cache types (`type_k != type_v`).
        - Hybrid recurrent/SWA models (e.g. Qwen3.8-Flash-Next Gated DeltaNet)
          benefit from finer context checkpoints (`--checkpoint-min-step` scaled
          to cover the full context within 32 checkpoints) and larger host RAM
          prompt cache (`--cache-ram 16384` only when available RAM headroom
          *after* CPU-offloaded weights is >= 48 GiB). High-VRAM hybrid MoE runs
          also use `-ub 1024` on Plan 1 to halve CPU-resident expert scans.
        """
        model_bytes = sum(f.size for f in m.files)
        model_mib = model_bytes / (1024 * 1024)
        gpu_total_mib = int(gpu.get("total_mib") or 0)
        gpu_free_mib = max(0, gpu_total_mib - int(gpu.get("used_mib") or 0))
        host_avail_mib = self.host_memory_mib()
        needs_hybrid = bool(m.cpu_moe_layers) or (
            model_mib > 0 and (model_mib * 1.08 + 1024) > gpu_free_mib
        )
        identity_text = " ".join(
            [
                m.id,
                m.name,
                m.description,
                *(f.repo for f in m.files),
                *(f.path for f in m.files),
            ]
        ).lower()
        is_mla_arch = any(
            tok in identity_text
            for tok in ("deepseek", "glm-5", "glm5", "kimi", "mla")
        )
        is_ple_hybrid = needs_hybrid and (
            any(
                tok in identity_text
                for tok in (
                    "qwen4",
                    "qwen-4",
                    "qwen_4",
                    "flash-next",
                    "flash_next",
                    "deepseek-v4",
                    "deepseek_v4",
                    "deepseek4",
                    "gemma-4",
                    "gemma4",
                )
            )
            or bool(
                re.search(r"(?:^|[^a-z0-9])(?:engram|ple)(?:$|[^a-z0-9])", identity_text)
            )
        )
        # Exclude random hf-<16-hex> custom import IDs from architecture token matching so
        # hex substrings like "a3b" or "a6b" never falsely classify dense models as MoE.
        arch_parts = [
            m.name,
            m.description,
            *(f.repo for f in m.files),
            *(f.path for f in m.files),
        ]
        if not m.id.lower().startswith("hf-"):
            arch_parts.insert(0, m.id)
        arch_text = " ".join(arch_parts).lower()
        is_moe_arch = (
            bool(m.cpu_moe_layers)
            or bool(re.search(r"(?:^|[^a-z0-9])(moe|a\d+b)(?:[^a-z0-9]|$)", arch_text))
            or any(
                tok in arch_text
                for tok in (
                    "qwen4",
                    "qwen-4",
                    "qwen_4",
                    "flash-next",
                    "flash_next",
                    "qwen3-next",
                    "qwen3_next",
                    "qwen3.8",
                    "mixtral",
                    "deepseek-v3",
                    "deepseek_v3",
                    "deepseek-v4",
                    "deepseek_v4",
                    "deepseek4",
                    "glm-4.5",
                    "glm-5",
                    "glm5",
                    "kimi-k2",
                    "kimi_k2",
                )
            )
        )
        llama_rec = recommend_colabone_inference_plan(
            m,
            gpu,
            host_ram_avail_mib=host_avail_mib,
            context_length=m.context_length,
            requested_engine="llama_cpp",
            requested_speculative=getattr(m, "speculative_mode", "auto"),
            requested_kv_cache=getattr(m, "kv_cache_mode", "auto"),
            requested_parallel_slots=getattr(m, "parallel_slots", 0),
        )
        use_native_mtp = llama_rec.get("speculative_mode") == "mtp"
        llama_tuning = llama_rec.get("tuning") or {}
        mtp_draft_n = int(llama_tuning.get("llama_mtp_draft_n") or 3)
        effective_parallel = max(
            1, min(32, int(llama_rec.get("parallel_slots") or 1))
        )
        primary_kv_pool_ctx = (
            max(m.context_length, int(llama_rec.get("kv_pool_tokens") or m.context_length))
            if not needs_hybrid
            else m.context_length
        )
        moe_cache_mib = (
            int(llama_rec.get("moe_cache_mib") or 0)
            if (needs_hybrid and is_moe_arch)
            else 0
        )
        req_kv_mode = str(getattr(m, "kv_cache_mode", "auto") or "auto").strip().lower()
        rec_llama_kv = str(llama_rec.get("kv_cache_mode") or "q8_0").strip().lower()
        primary_kv_type = "q8_0"
        if req_kv_mode == "bf16":
            primary_kv_type = "f16"
        elif (
            req_kv_mode in ("q4_0", "seal3", "seal2")
            or (req_kv_mode == "auto" and rec_llama_kv == "q4_0")
        ):
            # llama.cpp supports symmetric q4_0/q4_0 across both GQA and MLA/DeepSeek-V4.1
            # (only asymmetric type_k != type_v is disallowed on MLA/dsv4, guarded in Scenario 2).
            primary_kv_type = "q4_0"
        # Reserve headroom for CUDA 12.8 / cuBLAS / Blackwell runtime workspace.
        if gpu_total_mib >= 75000:
            primary_margin_mib, wide_margin_mib = 2048, 4096
        elif gpu_total_mib >= 36000:
            primary_margin_mib, wide_margin_mib = 1536, 2560
        else:
            primary_margin_mib, wide_margin_mib = 1024, 1536

        # Size host RAM prompt cache strictly from headroom remaining AFTER estimated
        # CPU-offloaded model weights + Engram/PLE tables (accounting for KV & MoE cache
        # carved out of VRAM) so lazy cache growth never evicts hot weights or triggers OOM.
        eff_kv_mib = int((llama_rec.get("memory") or {}).get("kv_cache_mib") or 0)
        est_gpu_static_mib = max(
            0, gpu_free_mib - eff_kv_mib - moe_cache_mib - primary_margin_mib - 1024
        )
        est_cpu_model_mib = max(0, int(model_mib - est_gpu_static_mib))
        ram_headroom_mib = (
            host_avail_mib - est_cpu_model_mib if host_avail_mib > 0 else 0
        )
        if ram_headroom_mib >= 48 * 1024:
            tuned_cache_ram_mib: int | None = 16384
        elif needs_hybrid and host_avail_mib > 0 and ram_headroom_mib < 12 * 1024:
            tuned_cache_ram_mib = 2048
        elif needs_hybrid and host_avail_mib > 0 and ram_headroom_mib < 24 * 1024:
            tuned_cache_ram_mib = 4096
        else:
            tuned_cache_ram_mib = None

        # Keep checkpoints fine enough to capture static system+tool prefixes while covering
        # the full context window within llama-server's default 32 checkpoints; avoid extra
        # checkpoint churn when host RAM headroom is tight.
        def compute_checkpoint_step(ctx: int) -> int | None:
            if ctx < 8192:
                return None
            if host_avail_mib > 0 and ram_headroom_mib < 16 * 1024:
                return None
            return max(2048, ctx // 32)

        # Tune prefill batch/ubatch per GPU tier:
        # - 80-96 GiB full-VRAM runs with >=8 GiB headroom use -b 4096 -ub 2048 (capped to 512 at >=4 slots).
        # - 24-40 GiB full-VRAM runs with >=4 GiB headroom use -b 2048 -ub 1024 (capped to 512 at >=4 slots).
        # - 80-96 GiB hybrid MoE runs ALWAYS keep -b 2048 -ub 1024 even at >=4 slots because halving ubatch
        #   doubles full CPU-RAM expert scans and cuts prefill throughput in half.
        # - T4 16 GiB & tight-VRAM runs keep lean defaults to preserve VRAM headroom.
        tuned_batch_size = int(llama_tuning.get("llama_batch_size") or 0)
        tuned_ubatch_size = int(llama_tuning.get("llama_ubatch_size") or 0)
        if tuned_batch_size > 0 and tuned_ubatch_size > 0:
            primary_batch_size: int | None = tuned_batch_size
            primary_ubatch_size: int | None = tuned_ubatch_size
        elif (
            needs_hybrid
            and is_moe_arch
            and gpu_total_mib >= 75000
            and m.context_length >= 8192
        ):
            primary_batch_size = 2048
            primary_ubatch_size = 1024
        else:
            primary_batch_size = None
            primary_ubatch_size = None
        is_full_vram_llama = bool(llama_rec.get("full_vram", not needs_hybrid))
        if (
            is_full_vram_llama
            and effective_parallel >= 4
            and primary_ubatch_size is not None
            and primary_ubatch_size > 512
        ):
            primary_ubatch_size = 512

        def make_fit_cmd(
            *,
            ctx_size: int = m.context_length,
            kv_k: str | None = "q8_0",
            kv_v: str | None = "q8_0",
            flash_attn: str | None = "on",
            kv_unified: bool = True,
            fit_target_mib: int | None = primary_margin_mib,
            batch_size: int | None = None,
            ubatch_size: int | None = None,
            cache_ram_mib: int | None = tuned_cache_ram_mib,
            use_checkpoint_tuning: bool = True,
            enable_mtp: bool = False,
            enable_moe_cache: bool = False,
            enable_lazy_ple: bool = False,
            parallel_slots: int = effective_parallel,
        ) -> list[str]:
            cmd = [
                str(engine),
                "--host",
                "127.0.0.1",
                "--port",
                "8081",
                "--model",
                str(model_path),
                "--alias",
                m.id,
                "--ctx-size",
                str(ctx_size),
                "--n-gpu-layers",
                "auto",
                "--fit",
                "on",
            ]
            if fit_target_mib is not None:
                cmd.extend(["--fit-target", str(fit_target_mib)])
            if flash_attn:
                cmd.extend(["--flash-attn", flash_attn])
            if kv_k and kv_v:
                cmd.extend(["--cache-type-k", kv_k, "--cache-type-v", kv_v])
            if kv_unified:
                cmd.append("--kv-unified")
            if batch_size and ubatch_size:
                cmd.extend(
                    ["--batch-size", str(batch_size), "--ubatch-size", str(ubatch_size)]
                )
            if cache_ram_mib:
                cmd.extend(["--cache-ram", str(cache_ram_mib)])
            if enable_lazy_ple:
                cmd.extend(["--load-mode", "mmap", "--lazy-mode", "on"])
            if enable_moe_cache and moe_cache_mib > 0:
                cmd.extend(
                    [
                        "--moe-cache-mib",
                        str(moe_cache_mib),
                        "--moe-cache-cpu-share",
                        "0.05",
                    ]
                )
            if enable_mtp:
                cmd.extend(["--spec-type", "draft-mtp", "--spec-draft-n-max", str(mtp_draft_n)])
            cms = compute_checkpoint_step(ctx_size) if use_checkpoint_tuning else None
            if cms:
                cmd.extend(["--checkpoint-min-step", str(cms)])
            cmd.extend(["--parallel", str(max(1, int(parallel_slots))), "--jinja"])
            return cmd

        plans: list[tuple[str, list[str]]] = []

        # Scenario 1: Primary optimal auto-fit (100% GPU residency when fitting in
        # VRAM; native MoE/dense VRAM+RAM fit + PR #29887 MoE LRU cache + native MTP + lazy-mmap PLE).
        primary_tags: list[str] = ["--fit on", f"KV {primary_kv_type}"]
        if effective_parallel > 1:
            primary_tags.append(f"{effective_parallel} 并发")
        if use_native_mtp:
            primary_tags.append(f"MTP×{mtp_draft_n}")
        if moe_cache_mib > 0:
            primary_tags.append(f"MoE 缓存 {moe_cache_mib} MiB")
        tag_str = " · ".join(primary_tags)
        if is_ple_hybrid:
            primary_label = f"GPU 显存 + 内存 PLE 协同装配（{tag_str}）"
        elif needs_hybrid:
            primary_label = f"GPU 显存 + 系统内存智能混合装配（{tag_str}）"
        else:
            primary_label = f"全量 GPU 驻留（FlashAttn · {tag_str}）"
        plans.append(
            (
                primary_label,
                make_fit_cmd(
                    ctx_size=primary_kv_pool_ctx,
                    kv_k=primary_kv_type,
                    kv_v=primary_kv_type,
                    batch_size=primary_batch_size,
                    ubatch_size=primary_ubatch_size,
                    enable_mtp=use_native_mtp,
                    enable_moe_cache=moe_cache_mib > 0,
                    enable_lazy_ple=is_ple_hybrid,
                    parallel_slots=effective_parallel,
                ),
            )
        )

        fallback_parallel = min(effective_parallel, 4)
        conservative_parallel = min(effective_parallel, 2)

        # Scenario 2: Tight-VRAM KV compression + wider CUDA workspace margin.
        # Skip asymmetric KV on MLA models where llama.cpp requires type_k == type_v.
        if not is_mla_arch:
            plans.append(
                (
                    "GPU + 内存智能混合装配（--fit on · 非对称 KV q4_0/q8_0）",
                    make_fit_cmd(
                        kv_k="q4_0",
                        kv_v="q8_0",
                        fit_target_mib=wide_margin_mib,
                        enable_moe_cache=moe_cache_mib > 0,
                        enable_lazy_ple=is_ple_hybrid,
                        parallel_slots=fallback_parallel,
                    ),
                )
            )
        plans.append(
            (
                "GPU + 内存智能混合装配（--fit on · 紧凑 KV q4_0）",
                make_fit_cmd(
                    kv_k="q4_0",
                    kv_v="q4_0",
                    fit_target_mib=wide_margin_mib,
                    enable_lazy_ple=is_ple_hybrid,
                    parallel_slots=fallback_parallel,
                ),
            )
        )

        # Scenario 3: Architecture-compatible native f16 KV + auto FlashAttn with
        # --fit on (full-context compatibility plan omitting optional cache/checkpoint tuning).
        plans.append(
            (
                "GPU + 内存标准 KV 兼容装配（--fit on · KV f16）",
                make_fit_cmd(
                    kv_k=None,
                    kv_v=None,
                    flash_attn="auto",
                    fit_target_mib=wide_margin_mib,
                    cache_ram_mib=None,
                    use_checkpoint_tuning=False,
                    parallel_slots=fallback_parallel,
                ),
            )
        )

        # Scenario 4: Adaptive 4K context downscale when user requested >4K context
        # on constrained hardware where full-context KV still exceeds free VRAM.
        if m.context_length > 4096:
            plans.append(
                (
                    "GPU + 内存保守上下文装配（--fit on · 4K · KV q4_0）",
                    make_fit_cmd(
                        ctx_size=4096,
                        kv_k="q4_0",
                        kv_v="q4_0",
                        fit_target_mib=wide_margin_mib,
                        cache_ram_mib=None,
                        use_checkpoint_tuning=False,
                        parallel_slots=conservative_parallel,
                    ),
                )
            )

        # Scenario 5: Preset manual MoE expert CPU offload fallback (explicit
        # --fit off so --n-cpu-moe never conflicts with common_fit_params).
        if m.cpu_moe_layers:
            manual_moe_cmd = [
                str(engine),
                "--host",
                "127.0.0.1",
                "--port",
                "8081",
                "--model",
                str(model_path),
                "--alias",
                m.id,
                "--ctx-size",
                str(m.context_length),
                "--n-gpu-layers",
                "all",
                "--fit",
                "off",
                "--flash-attn",
                "auto",
                "--n-cpu-moe",
                str(m.cpu_moe_layers),
            ]
            if tuned_cache_ram_mib:
                manual_moe_cmd.extend(["--cache-ram", str(tuned_cache_ram_mib)])
            if moe_cache_mib > 0:
                manual_moe_cmd.extend(
                    [
                        "--moe-cache-mib",
                        str(moe_cache_mib),
                        "--moe-cache-cpu-share",
                        "0.05",
                    ]
                )
            manual_cms = compute_checkpoint_step(m.context_length)
            if manual_cms:
                manual_moe_cmd.extend(["--checkpoint-min-step", str(manual_cms)])
            if conservative_parallel > 1:
                manual_moe_cmd.append("--kv-unified")
            manual_moe_cmd.extend(["--parallel", str(conservative_parallel), "--jinja"])
            plans.append(
                (
                    f"GPU + 内存 MoE 手动卸载回退（--fit off · {m.cpu_moe_layers} 层专家内存卸载）",
                    manual_moe_cmd,
                )
            )

        # Scenario 6: Minimal compatibility mode (omits KV quant / FA / unified-KV /
        # cache tuning while retaining --n-gpu-layers auto + --fit on and bounded 4K ctx
        # so even models rejecting optional tuning flags can load).
        compat_ctx = min(m.context_length, 4096)
        plans.append(
            (
                "兼容模式装载",
                make_fit_cmd(
                    ctx_size=compat_ctx,
                    kv_k=None,
                    kv_v=None,
                    flash_attn=None,
                    kv_unified=False,
                    fit_target_mib=None,
                    cache_ram_mib=None,
                    use_checkpoint_tuning=False,
                    parallel_slots=1,
                ),
            )
        )
        return needs_hybrid, plans

    def _load(self, task, m, hf_token: str = ""):
        self._assert_not_auxiliary_gguf_model(m)
        if callable(
            getattr(self.comfy.tts, "cancel_prefetch_and_release_warm_worker", None)
        ):
            self.comfy.tts.cancel_prefetch_and_release_warm_worker("llm_load")
        keep_live_studio = False
        with self._live_lifecycle_lock:
            if self.live.is_running():
                live_st = self.live.status()
                current_live_cfg = live_st.get("active_config") or {}
                vram = self.live.check_vram(
                    current_live_cfg,
                    self.gpu_info(),
                    loaded_model_vram_mib=self._model_vram_mib(m),
                )
                if bool(vram.get("ok") and vram.get("can_co_locate_llm")):
                    keep_live_studio = True
                    task.note("当前显存充足，保留实时直播服务并协同装载对话模型")
                else:
                    if isinstance(live_st, dict) and "active_clients" in live_st:
                        has_clients = int(live_st.get("active_clients") or 0) > 0
                    else:
                        has_clients = self._live_has_active_clients()
                    if has_clients:
                        raise ColabOneConflictError(
                            "实时直播正在推流，当前显存不足以同时装载该模型，请先停止直播或选择更小模型"
                        )
                    task.note("当前显存不足以与实时直播共存，正在停止实时直播服务以释放显存")
                    self.live.stop()
        if keep_live_studio:
            if self.comfy.is_running() or self.comfy.proc is not None:
                task.note("正在停止 ComfyUI 服务以释放显存")
                self._stop_comfy_process_only()
        else:
            with self._comfy_lifecycle_lock:
                if self.comfy.is_running():
                    task.note("正在停止 ComfyUI 服务以释放显存")
                self.comfy.stop_server()
        if self.loaded or self.proc:
            prev_id = self.loaded
            if prev_id == m.id:
                task.note(f"正在重新装载 {m.name}，先卸载当前已装载模型以释放显存")
            elif prev_id:
                prev_model = self.models.get(prev_id)
                prev_label = prev_model.name if prev_model else prev_id
                task.note(f"正在卸载当前模型 {prev_label} 以释放显存")
            self._stop_engine()
        task.note(f"准备加载 {m.name}，上下文 {m.context_length} tokens")
        gpu = self.gpu_info()
        if not gpu["total_mib"]:
            raise RuntimeError("未检测到可用远端 GPU")
        if gpu["total_mib"] < m.min_vram_mib:
            raise RuntimeError(f"模型需要至少 {m.min_vram_mib} MiB 显存")
        model_gib = sum(f.size for f in m.files) / (1024**3)
        task.note(
            f"远端设备 {gpu.get('name', 'GPU')}，显存 {gpu['total_mib'] / 1024:.1f} GiB"
            + (f"，模型权重 {model_gib:.1f} GiB" if model_gib >= 0.5 else "")
        )
        file = next(f for f in m.files if f.role == "model")
        model_path = self.models_dir / m.id / file.path
        base_env = _sanitized_subprocess_env()
        engine_base = self.root / "engine"
        jit_cache_root = engine_base / "jit-cache"
        cuda_cache_dir = jit_cache_root / "cuda"
        try:
            cuda_cache_dir.mkdir(parents=True, exist_ok=True)
            base_env.setdefault("CUDA_CACHE_DISABLE", "0")
            base_env.setdefault("CUDA_CACHE_MAXSIZE", str(2 * 1024**3))
            base_env.setdefault("CUDA_CACHE_PATH", str(cuda_cache_dir))
        except OSError:
            pass
        try:
            disk_free_mib = shutil.disk_usage(self.root).free // (1024 * 1024)
        except OSError:
            disk_free_mib = 0
        recommendation = recommend_colabone_inference_plan(
            m,
            gpu,
            host_ram_avail_mib=self.host_memory_mib(),
            disk_free_mib=disk_free_mib,
            context_length=m.context_length,
            requested_engine=getattr(m, "engine", "auto"),
            requested_speculative=getattr(m, "speculative_mode", "auto"),
            requested_kv_cache=getattr(m, "kv_cache_mode", "auto"),
            requested_parallel_slots=getattr(m, "parallel_slots", 0),
        )
        if not any(
            bool(c.get("available"))
            for c in (recommendation.get("candidates") or [])
            if isinstance(c, dict)
        ):
            raise RuntimeError(
                str(recommendation.get("reason") or "当前远端 GPU 不支持该模型格式或量化版本")
            )
        if recommendation.get("override_rejected_reason"):
            task.note(
                f"手动指定引擎不适用于当前环境（{recommendation['override_rejected_reason']}），已自动切换至 {recommendation['engine_label']}",
                "warning",
            )
        tps_suffix = (
            f"；预计速度 {recommendation['estimated_tps']}"
            if recommendation.get("estimated_tps")
            else ""
        )
        task.note(
            f"硬件自适应推荐引擎：{recommendation['engine_label']}（{recommendation['reason']}{tps_suffix}）"
        )
        for warn in recommendation.get("warnings") or []:
            msg = str(warn.get("message") or "").strip() if isinstance(warn, dict) else ""
            if msg:
                task.note(f"性能风险提示：{msg}", "warning")

        engine_chain: list[str] = [str(recommendation["effective_engine"])]
        for fb in recommendation.get("fallback_engines") or []:
            if fb not in engine_chain:
                engine_chain.append(str(fb))

        log = self.root / "engine.log"
        last_error = "模型加载失败"
        fallback_reason = ""

        def _read_log_file(path: Path) -> str:
            max_bytes = 32768
            log_fd = -1
            try:
                if path.is_symlink():
                    return ""
                log_fd = os.open(
                    str(path),
                    os.O_RDONLY
                    | getattr(os, "O_NOFOLLOW", 0)
                    | getattr(os, "O_BINARY", 0),
                )
                st = os.fstat(log_fd)
                if not stat.S_ISREG(st.st_mode):
                    return ""
                truncated = False
                if st.st_size > max_bytes:
                    os.lseek(log_fd, -max_bytes, os.SEEK_END)
                    truncated = True
                with os.fdopen(log_fd, "rb") as lf:
                    log_fd = -1
                    raw = lf.read(max_bytes)
                if truncated and raw:
                    idx = 0
                    n = len(raw)
                    while idx < n and (raw[idx] & 0xC0) == 0x80:
                        idx += 1
                    if idx:
                        raw = raw[idx:]
                return raw.decode("utf-8", errors="replace")
            except OSError:
                return ""
            finally:
                if log_fd >= 0:
                    try:
                        os.close(log_fd)
                    except OSError:
                        pass

        def _read_engine_log(aux_log: str | Path | None = None) -> str:
            parts: list[str] = []
            primary_text = _read_log_file(log)
            if primary_text.strip():
                parts.append(primary_text.strip())
            if aux_log:
                aux_path = Path(aux_log)
                if aux_path != log:
                    aux_text = _read_log_file(aux_path)
                    if aux_text.strip():
                        parts.append(aux_text.strip())
            return "\n".join(parts)

        def _format_load_stage_message(
            engine_name: str,
            hybrid: bool,
            engine_index: int,
            plan_index: int,
            plan_total: int,
            elapsed_seconds: int = 0,
        ) -> str:
            if engine_index > 0 or plan_index > 0:
                if elapsed_seconds >= 10:
                    return f"通过 {engine_name} 降级装载（方案 {plan_index + 1}/{plan_total} · 已耗时 {elapsed_seconds} 秒）"
                return f"通过 {engine_name} 降级装载（方案 {plan_index + 1}/{plan_total}）"
            if hybrid:
                if elapsed_seconds >= 10:
                    return f"通过 {engine_name} 混合装载到显存与内存（已耗时 {elapsed_seconds} 秒）"
                return f"通过 {engine_name} 混合装载到显存与内存"
            if elapsed_seconds >= 10:
                return f"通过 {engine_name} 加载到远端显存（已耗时 {elapsed_seconds} 秒）"
            return f"通过 {engine_name} 加载到远端显存"

        engine_names = {
            "seppia": "Seppia",
            "strata": "Strata",
            "sglang": "SGLang",
            "llama_cpp": "llama.cpp",
        }
        for eng_idx, engine_id in enumerate(engine_chain):
            task.check()
            eng_label = engine_names.get(engine_id, engine_id)
            eng_rec = (
                recommendation
                if eng_idx == 0
                else recommend_colabone_inference_plan(
                    m,
                    gpu,
                    host_ram_avail_mib=self.host_memory_mib(),
                    disk_free_mib=disk_free_mib,
                    context_length=m.context_length,
                    requested_engine=engine_id,
                    requested_speculative=getattr(m, "speculative_mode", "auto"),
                    requested_kv_cache=getattr(m, "kv_cache_mode", "auto"),
                    requested_parallel_slots=getattr(m, "parallel_slots", 0),
                )
            )
            try:
                drafter_dir = None
                if eng_rec.get("speculative_mode") == "dflash2" and eng_rec.get("drafter_id"):
                    try:
                        drafter_dir = prepare_colabone_drafter(
                            self,
                            task,
                            str(eng_rec["drafter_id"]),
                            hf_token=hf_token,
                        )
                    except ColabOneCancelledError:
                        raise
                    except Exception as dr_exc:
                        task.note(
                            f"DFlash2 草稿模型准备失败（{dr_exc}），将自动降级为内置 MTP 或普通解码",
                            "warning",
                        )
                        drafter_dir = None

                if engine_id == "seppia":
                    binary, eng_ver = ColabOneSeppiaAdapter.prepare(self, task)
                    task.check()
                    plans = ColabOneSeppiaAdapter.build_launch_plans(
                        binary,
                        eng_ver,
                        m,
                        model_path,
                        gpu,
                        eng_rec,
                        drafter_dir=drafter_dir,
                        base_env=base_env,
                        engine_base=engine_base,
                    )
                    needs_hybrid = any(p.needs_hybrid for p in plans)
                elif engine_id == "strata":
                    arch_family = str((eng_rec.get("model_profile") or {}).get("arch_family") or "qwen4-35b-a3b")
                    control_root, engine_bin, eng_ver, shape = ColabOneStrataAdapter.prepare(
                        self, task, arch_family=arch_family
                    )
                    task.check()
                    workspace = ColabOneStrataAdapter.prepare_gguf_workspace(
                        self, task, control_root, m, model_path, shape
                    )
                    task.check()
                    plans = ColabOneStrataAdapter.build_launch_plans(
                        self,
                        control_root,
                        engine_bin,
                        eng_ver,
                        shape,
                        m,
                        workspace,
                        gpu,
                        eng_rec,
                        base_env=base_env,
                        engine_base=engine_base,
                        task=task,
                    )
                    needs_hybrid = any(p.needs_hybrid for p in plans)
                elif engine_id == "sglang":
                    py_bin, eng_ver = ColabOneSGLangAdapter.prepare(self, task)
                    task.check()
                    sglang_env = dict(base_env)
                    try:
                        fi_cache = jit_cache_root / "flashinfer"
                        tr_cache = jit_cache_root / "triton"
                        fi_cache.mkdir(parents=True, exist_ok=True)
                        tr_cache.mkdir(parents=True, exist_ok=True)
                        sglang_env.setdefault("FLASHINFER_CACHE_DIR", str(fi_cache))
                        sglang_env.setdefault("TRITON_CACHE_DIR", str(tr_cache))
                    except OSError:
                        pass
                    plans = ColabOneSGLangAdapter.build_launch_plans(
                        py_bin,
                        eng_ver,
                        m,
                        model_path,
                        gpu,
                        eng_rec,
                        drafter_dir=drafter_dir,
                        base_env=sglang_env,
                    )
                    needs_hybrid = False
                else:
                    binary, eng_ver = ColabOneLlamaCppAdapter.prepare(self, task)
                    task.check()
                    needs_hybrid, plans = ColabOneLlamaCppAdapter.build_launch_plans(
                        self,
                        binary,
                        eng_ver,
                        m,
                        model_path,
                        gpu,
                        eng_rec,
                        base_env=base_env,
                        engine_base=engine_base,
                    )
                    if needs_hybrid:
                        task.note(
                            "模型体积大于当前显存，已自动启用 GPU 显存 + 系统内存混合装载（--fit on），溢出权重将自动分配至内存"
                        )
            except ColabOneCancelledError:
                raise
            except Exception as prep_exc:
                last_error = f"{eng_label} 引擎准备失败：{prep_exc}"
                if eng_idx + 1 < len(engine_chain):
                    next_label = engine_names.get(
                        engine_chain[eng_idx + 1], engine_chain[eng_idx + 1]
                    )
                    piece = str(prep_exc)
                    fallback_reason = (
                        f"{fallback_reason}；{eng_label}：{piece}"
                        if fallback_reason
                        else piece
                    )
                    task.note(
                        f"{eng_label} 准备失败（{prep_exc}），正在自动回退至 {next_label}…",
                        "warning",
                    )
                    continue
                raise

            engine_fatal = False
            skip_direct_ple_plans = False
            for attempt_idx, plan in enumerate(plans):
                task.check()
                if (
                    skip_direct_ple_plans
                    and engine_id == "strata"
                    and plan.extra.get("ple_io") == "direct"
                ):
                    if any(
                        p.extra.get("ple_io") != "direct"
                        for p in plans[attempt_idx + 1 :]
                    ):
                        continue
                    break
                plan_label = plan.label
                args = plan.args
                effective_ctx = plan.effective_ctx
                aux_log = str(plan.extra.get("engine_stderr_log") or "").strip()
                task.note(f"启动 {eng_label}：{plan_label}")
                task.update(
                    message=_format_load_stage_message(
                        eng_label,
                        plan.needs_hybrid,
                        eng_idx,
                        attempt_idx,
                        len(plans),
                        0,
                    )
                )
                if log.is_symlink():
                    raise ValueError("推理引擎日志文件不能是符号链接")
                log_flags = (
                    os.O_WRONLY
                    | os.O_CREAT
                    | os.O_TRUNC
                    | getattr(os, "O_NOFOLLOW", 0)
                )
                if aux_log:
                    aux_path = Path(aux_log)
                    aux_path.parent.mkdir(parents=True, exist_ok=True)
                    if aux_path.is_symlink():
                        raise ValueError("推理引擎日志文件不能是符号链接")
                    aux_fd = -1
                    try:
                        aux_fd = os.open(aux_path, log_flags, 0o600)
                        aux_st = os.fstat(aux_fd)
                        if not stat.S_ISREG(aux_st.st_mode):
                            raise ValueError("推理引擎日志路径必须是普通文件")
                        if hasattr(os, "fchmod"):
                            os.fchmod(aux_fd, 0o600)
                    except OSError as exc:
                        if exc.errno == errno.ELOOP:
                            raise ValueError("推理引擎日志文件不能是符号链接") from None
                        raise
                    finally:
                        if aux_fd >= 0:
                            try:
                                os.close(aux_fd)
                            except OSError:
                                pass
                try:
                    log_fd = os.open(log, log_flags, 0o600)
                except OSError as exc:
                    if exc.errno == errno.ELOOP:
                        raise ValueError("推理引擎日志文件不能是符号链接") from None
                    raise
                try:
                    st = os.fstat(log_fd)
                    if not stat.S_ISREG(st.st_mode):
                        raise ValueError("推理引擎日志路径必须是普通文件")
                    if hasattr(os, "fchmod"):
                        os.fchmod(log_fd, 0o600)
                    log_stream = os.fdopen(log_fd, "wb")
                except BaseException:
                    os.close(log_fd)
                    raise
                with log_stream as stream:
                    proc = self._start_engine(
                        task,
                        args,
                        env=plan.env,
                        stdout=stream,
                        stderr=subprocess.STDOUT,
                        stdin=subprocess.DEVNULL,
                    )
                raw_log = ""
                attempt_detail = ""
                try:
                    load_started = time.monotonic()
                    load_last_note = load_started
                    deadline = load_started + plan.startup_timeout_seconds
                    exited_early = False
                    while time.monotonic() < deadline:
                        task.check()
                        if proc.poll() is not None:
                            exited_early = True
                            raw_log = _read_engine_log(aux_log)
                            attempt_detail = self._summarize_engine_error(
                                raw_log, proc.returncode
                            )
                            last_error = (
                                f"模型加载失败（推理进程已退出，退出码 {proc.returncode}）"
                                + (f"：{attempt_detail}" if attempt_detail else "")
                            )
                            break
                        try:
                            health_resp = self._http_session().get(
                                plan.health_url, timeout=2
                            )
                            is_ready = health_resp.status_code == 200
                            if is_ready and plan.engine_id == "strata":
                                try:
                                    health_payload = health_resp.json()
                                except (ValueError, AttributeError):
                                    health_payload = None
                                if (
                                    isinstance(health_payload, dict)
                                    and health_payload.get("loaded") is False
                                ):
                                    is_ready = False
                            if is_ready:
                                task.note(
                                    f"模型权重已就绪（{plan_label}，耗时 {time.monotonic() - load_started:.1f} 秒）"
                                )
                                self._prewarm_model_page_cache(
                                    task, proc, m, model_path, plan, eng_rec
                                )
                                if proc.poll() is not None:
                                    exited_early = True
                                    raw_log = _read_engine_log(aux_log)
                                    attempt_detail = self._summarize_engine_error(
                                        raw_log, proc.returncode
                                    )
                                    last_error = (
                                        f"模型预热失败（推理进程已退出，退出码 {proc.returncode}）"
                                        + (f"：{attempt_detail}" if attempt_detail else "")
                                    )
                                    break
                                warmup_local = getattr(self, "_warmup_local", None)
                                if warmup_local is None:
                                    warmup_local = threading.local()
                                    self._warmup_local = warmup_local
                                warmup_local.context = {
                                    "engine_id": plan.engine_id,
                                    "engine_label": eng_label,
                                    "effective_ctx": effective_ctx,
                                    "gpu_total_mib": int(gpu.get("total_mib") or 0),
                                    "needs_hybrid": bool(plan.needs_hybrid),
                                    "speculative_mode": str(plan.speculative_mode or "off"),
                                }
                                try:
                                    warmup_fatal = self._warmup_llama(task, proc, m.id)
                                finally:
                                    warmup_local.context = None
                                if proc.poll() is not None:
                                    exited_early = True
                                    raw_log = _read_engine_log(aux_log)
                                    attempt_detail = self._summarize_engine_error(
                                        raw_log, proc.returncode
                                    )
                                    last_error = (
                                        f"模型预热失败（推理进程已退出，退出码 {proc.returncode}）"
                                        + (f"：{attempt_detail}" if attempt_detail else "")
                                    )
                                    break
                                if warmup_fatal:
                                    exited_early = True
                                    raw_log = _read_engine_log(aux_log)
                                    attempt_detail = (
                                        self._summarize_engine_error(raw_log)
                                        or warmup_fatal
                                    )
                                    last_error = f"模型预热失败：{attempt_detail}"
                                    break
                                if effective_ctx != m.context_length:
                                    task.note(
                                        f"当前显存紧张，上下文已自动调整为 {effective_ctx} tokens 以完成装载",
                                        "warning",
                                    )
                                llm_engine_meta = {
                                    "id": plan.engine_id,
                                    "label": eng_label,
                                    "version": plan.engine_version,
                                    "plan_label": plan.label,
                                    "speculative_mode": plan.speculative_mode,
                                    "drafter_id": plan.drafter_id,
                                    "kv_cache_mode": plan.kv_cache_mode,
                                    "moe_cache_mib": plan.moe_cache_mib,
                                    "parallel_slots": max(1, int(getattr(plan, "parallel_slots", 1) or 1)),
                                    "recommended_parallel_slots": max(
                                        1,
                                        int(
                                            eng_rec.get("recommended_parallel_slots")
                                            or getattr(plan, "parallel_slots", 1)
                                            or 1
                                        ),
                                    ),
                                    "kv_pool_tokens": int(
                                        getattr(plan, "kv_pool_tokens", 0) or effective_ctx
                                    ),
                                    "kv_per_slot_dedicated": bool(
                                        (getattr(plan, "extra", None) or {}).get(
                                            "kv_per_slot_dedicated", False
                                        )
                                    ),
                                    "ubatch_size": int(getattr(plan, "ubatch_size", 0) or 0),
                                    "attention_backend": str(
                                        plan.extra.get("attention_backend") or ""
                                    ),
                                    "recommended_engine": recommendation["recommended_engine"],
                                    "fallback_reason": fallback_reason,
                                    "estimated_tps": eng_rec.get("estimated_tps", ""),
                                    "speed_tier": eng_rec.get("speed_tier", ""),
                                    "precision_note": eng_rec.get("precision_note", ""),
                                    "reason": eng_rec.get("reason", ""),
                                    "full_vram": not plan.needs_hybrid,
                                }
                                self._engine_ready(
                                    task,
                                    proc,
                                    m.id,
                                    {
                                        "context_length": effective_ctx,
                                        "temperature": m.temperature,
                                        "engine": getattr(m, "engine", "auto"),
                                        "speculative_mode": getattr(
                                            m, "speculative_mode", "auto"
                                        ),
                                        "kv_cache_mode": getattr(
                                            m, "kv_cache_mode", "auto"
                                        ),
                                        "parallel_slots": int(
                                            getattr(m, "parallel_slots", 0) or 0
                                        ),
                                    },
                                    llm_engine=llm_engine_meta,
                                )
                                task.note(f"模型加载成功，远端 {eng_label} 推理服务已就绪")
                                return
                        except requests.RequestException:
                            pass
                        now = time.monotonic()
                        if now - load_last_note >= 10:
                            load_last_note = now
                            elapsed_s = int(now - load_started)
                            task.note(
                                f"正在载入模型权重（已耗时 {elapsed_s} 秒）"
                            )
                            task.update(
                                message=_format_load_stage_message(
                                    eng_label,
                                    plan.needs_hybrid,
                                    eng_idx,
                                    attempt_idx,
                                    len(plans),
                                    elapsed_s,
                                )
                            )
                        if task.cancel.wait(1):
                            task.check()
                    if not exited_early:
                        raw_log = _read_engine_log(aux_log)
                        attempt_detail = "启动超时"
                        last_error = "模型加载超过超时上限"
                except BaseException:
                    self._stop_engine(proc)
                    raise
                self._stop_engine(proc)
                if (
                    engine_id == "strata"
                    and plan.extra.get("ple_io") == "direct"
                    and (
                        "directfile: cannot open" in raw_log.lower()
                        or "with o_direct" in raw_log.lower()
                    )
                ):
                    skip_direct_ple_plans = True
                is_fatal_this_engine = (
                    ColabOneSeppiaAdapter.is_fatal_error(raw_log)
                    if engine_id == "seppia"
                    else (
                        ColabOneStrataAdapter.is_fatal_error(raw_log)
                        if engine_id == "strata"
                        else (
                            ColabOneSGLangAdapter.is_fatal_error(raw_log)
                            if engine_id == "sglang"
                            else self._is_fatal_non_retryable_load_error(raw_log)
                        )
                    )
                )
                if is_fatal_this_engine:
                    engine_fatal = True
                    break
                if attempt_idx + 1 < len(plans):
                    if attempt_detail:
                        task.note(
                            f"方案「{plan_label}」未启动成功（{attempt_detail}），自动尝试下一降级装载方案…",
                            "warning",
                        )
                    else:
                        task.note(
                            f"方案「{plan_label}」未启动成功，自动尝试下一降级装载方案…",
                            "warning",
                        )
            if eng_idx + 1 < len(engine_chain):
                next_label = engine_names.get(
                    engine_chain[eng_idx + 1], engine_chain[eng_idx + 1]
                )
                piece = attempt_detail or last_error
                fallback_reason = (
                    f"{fallback_reason}；{eng_label}：{piece}"
                    if fallback_reason
                    else piece
                )
                task.note(
                    f"{eng_label} 未能完成装载（{piece}），自动无缝回退至 {next_label}…",
                    "warning",
                )
                continue
            if engine_fatal:
                break
        raise RuntimeError(last_error)

    def _collect_page_cache_prewarm_targets(
        self,
        model: ModelSpec,
        model_path: Path,
        plan: Any,
        eng_rec: dict,
    ) -> tuple[list[Path], list[Path]]:
        """Return prioritized `(backbone_paths, ple_paths)` whose mmap pages may sit cold on disk."""
        engine_id = str(getattr(plan, "engine_id", "") or "").lower()
        if engine_id == "sglang":
            return [], []

        profile = eng_rec.get("model_profile") if isinstance(eng_rec, dict) else None
        if not isinstance(profile, dict):
            profile = {}
        ple_bytes = int(profile.get("ple_bytes") or 0)
        is_exl3 = bool(profile.get("is_exl3", False))
        needs_hybrid = bool(getattr(plan, "needs_hybrid", False))
        plan_extra = getattr(plan, "extra", None) or {}

        if engine_id == "strata":
            ple_io = str(plan_extra.get("ple_io") or "auto").strip().lower()
            mmap_experts = bool(plan_extra.get("mmap_experts", False))
            if not mmap_experts and needs_hybrid:
                raw_aux_log = str(plan_extra.get("engine_stderr_log") or "").strip()
                if raw_aux_log:
                    aux_fd = -1
                    try:
                        aux_p = Path(raw_aux_log)
                        if not aux_p.is_symlink():
                            aux_res = aux_p.resolve()
                            if aux_res.is_relative_to(self.root.resolve()):
                                aux_fd = os.open(
                                    str(aux_p),
                                    os.O_RDONLY
                                    | getattr(os, "O_NOFOLLOW", 0)
                                    | getattr(os, "O_BINARY", 0),
                                )
                                aux_st = os.fstat(aux_fd)
                                if stat.S_ISREG(aux_st.st_mode):
                                    if aux_st.st_size > 32768:
                                        os.lseek(aux_fd, -32768, os.SEEK_END)
                                    with os.fdopen(aux_fd, "rb") as lf:
                                        aux_fd = -1
                                        aux_tail = lf.read(32768).decode(
                                            "utf-8", errors="ignore"
                                        ).lower()
                                    if any(
                                        tok in aux_tail
                                        for tok in (
                                            "mmap-experts",
                                            "fileexpertsource",
                                            "mmap fallback",
                                            "switching to mmap",
                                        )
                                    ):
                                        mmap_experts = True
                    except OSError:
                        pass
                    finally:
                        if aux_fd >= 0:
                            try:
                                os.close(aux_fd)
                            except OSError:
                                pass
            backbone_paths: list[Path] = []
            ple_paths: list[Path] = []
            # Only pre-warm Strata trunk shards when Strata is actually reading experts via mmap
            # (RAM-arena mode already copies trunk experts into anonymous RAM during startup).
            if mmap_experts:
                for raw_p in plan_extra.get("trunk_paths") or ():
                    if isinstance(raw_p, str) and raw_p:
                        backbone_paths.append(Path(raw_p))
            raw_ple = str(plan_extra.get("ple_shard_path") or "").strip()
            if raw_ple and ple_io != "direct":
                ple_paths.append(Path(raw_ple))
            return backbone_paths, ple_paths

        if not needs_hybrid and ple_bytes <= 0:
            return [], []

        model_dir = self.models_dir / model.id
        weight_paths: list[Path] = []
        seen_resolved: set[Path] = set()
        for f in getattr(model, "files", None) or ():
            role = str(getattr(f, "role", "model") or "model")
            if role not in ("model", "shard"):
                continue
            cand = model_dir / f.path
            if cand.is_symlink() or not cand.is_file():
                continue
            try:
                resolved = cand.resolve()
            except OSError:
                continue
            if resolved in seen_resolved:
                continue
            seen_resolved.add(resolved)
            weight_paths.append(cand)
        if not weight_paths and model_path.is_file() and not model_path.is_symlink():
            weight_paths.append(model_path)
        if not weight_paths:
            return [], []

        ple_set: set[Path] = set()
        fmt = str(profile.get("format") or getattr(model, "format", "gguf") or "gguf").lower()
        if fmt == "gguf":
            ple_shard = ColabOneStrataAdapter._find_ple_shard(model_path)
            if ple_shard is not None:
                try:
                    ple_set.add(ple_shard.resolve())
                except OSError:
                    pass
        if not ple_set and ple_bytes > 0:
            named_hits: list[Path] = []
            for cand in weight_paths:
                low_name = cand.name.lower()
                if re.search(r"(?:^|[^a-z0-9])(?:engram|ngram|ple)(?:$|[^a-z0-9])", low_name):
                    try:
                        named_hits.append(cand.resolve())
                    except OSError:
                        pass
            # Only classify by filename token when a strict subset of shards carry the table marker
            # (avoids misclassifying all shards of models like DeepSeek-V4.1-...-Engram-00001..00007).
            if 0 < len(named_hits) < len(weight_paths):
                ple_set.update(named_hits)
        if not ple_set and ple_bytes > 0 and fmt == "gguf" and len(weight_paths) >= 3:
            # Multi-shard Engram/PLE outlier detection matching common/inference_engine.py:
            # the dedicated lookup table shard is significantly larger than median MoE shards.
            sized: list[tuple[int, Path]] = []
            for cand in weight_paths:
                try:
                    sz = int(cand.stat().st_size)
                    if sz >= 1024**3:
                        sized.append((sz, cand.resolve()))
                except OSError:
                    continue
            if len(sized) >= 3:
                sized.sort(key=lambda it: it[0])
                max_sz, max_p = sized[-1]
                med_sz = sized[len(sized) // 2][0]
                total_sz = sum(s for s, _ in sized)
                if max_sz >= 50 * 1024**3 and max_sz >= med_sz * 1.25 and max_sz < int(total_sz * 0.60):
                    ple_set.add(max_p)
        if not ple_set and ple_bytes > 0 and fmt == "gguf" and len(weight_paths) == 2:
            # 2-shard PLE fallback (e.g. Qwen4 shard 2) when header probe did not tag it.
            try:
                ple_set.add(weight_paths[-1].resolve())
            except OSError:
                pass

        backbone_paths = []
        ple_paths = []
        for cand in weight_paths:
            try:
                res = cand.resolve()
            except OSError:
                continue
            if res in ple_set:
                ple_paths.append(cand)
            else:
                backbone_paths.append(cand)

        if not needs_hybrid:
            # Full-VRAM backbone: only host-mapped PLE/Engram shards need page-cache pre-warming.
            if ple_paths:
                return [], ple_paths
            # EXL3 Safetensors and single-file Engram/PLE GGUFs embed host-RAM tables inside the
            # weight file(s); when mincore is available, GPU tensors already read at startup are
            # skipped automatically and only cold host-table spans are pre-warmed.
            if (
                ple_bytes > 0
                and (is_exl3 or len(weight_paths) == 1)
                and _colabone_get_linux_mincore() is not None
            ):
                return [], weight_paths
            return [], []
        return backbone_paths, ple_paths

    def _promote_active_backbone_pages(
        self,
        task,
        proc,
        model_id: str,
        plan: Any,
    ) -> bool:
        """Run a compact 192-token pass so Linux promotes live CPU-offloaded MoE weights
        from `Inactive(file)` into `Active(file)` before streaming large Engram/PLE tables.

        Any interleaved GPU-copied tensor pages still mapped in the same shard remain untouched
        in `Inactive(file)` and become the first target of kernel reclaim instead of live CPU MoE.
        """
        if not isinstance(self.http, requests.Session):
            return False
        if proc.poll() is not None or not model_id:
            return False
        engine_id = str(getattr(plan, "engine_id", "") or "").strip().lower()
        effective_ctx = int(getattr(plan, "effective_ctx", 8192) or 8192)
        target_tokens = max(32, min(192, max(32, effective_ctx // 4)))
        messages, _ = _colabone_build_warmup_messages(target_tokens)
        payload: dict[str, object] = {
            "model": model_id,
            "messages": messages,
            "max_tokens": 2,
            "stream": False,
        }
        if engine_id in ("", "llama_cpp"):
            payload["cache_prompt"] = False

        task.note("宿主机内存余量较紧，先激活 CPU 常驻主干权重以防预热驱逐")
        session = _create_http_session()
        done = threading.Event()
        ok_box = [False]
        resp_box: list[object] = [None]
        lock = threading.Lock()
        aborted = [False]

        def _abort() -> None:
            with lock:
                aborted[0] = True
                r = resp_box[0]
                resp_box[0] = None
            if r is not None:
                try:
                    _abort_response(r)
                    r.close()
                except Exception:
                    pass
            try:
                session.close()
            except Exception:
                pass

        def _run() -> None:
            try:
                resp = session.post(
                    "http://127.0.0.1:8081/v1/chat/completions",
                    json=payload,
                    timeout=(5, 45),
                    stream=True,
                )
                with lock:
                    if aborted[0]:
                        _abort_response(resp)
                        resp.close()
                        return
                    resp_box[0] = resp
                if getattr(resp, "status_code", None) == 200:
                    seen = 0
                    for chunk in resp.iter_content(chunk_size=4096):
                        if not chunk:
                            continue
                        seen += len(chunk)
                        if seen >= 65536:
                            break
                    ok_box[0] = True
            except Exception:
                pass
            finally:
                _abort()
                done.set()

        threading.Thread(target=_run, daemon=True).start()
        deadline = time.monotonic() + 50.0
        try:
            while not done.is_set() and time.monotonic() < deadline:
                task.check()
                if proc.poll() is not None:
                    _abort()
                    return False
                done.wait(0.25)
        except BaseException:
            _abort()
            raise
        if not done.is_set():
            _abort()
        return ok_box[0]

    def _prewarm_model_page_cache(
        self,
        task,
        proc,
        model: ModelSpec,
        model_path: Path,
        plan: Any,
        eng_rec: dict,
    ) -> int:
        """Sequentially pre-fault cold mmap weight pages into Linux page cache during load.

        Reclaims dead GPU-uploaded backbone ranges already `munmap()`-ed by the engine,
        protects live CPU-offloaded MoE weights from page-cache eviction (never trusting
        Linux `MemAvailable` alone, which double-counts clean page cache), promotes active
        CPU weights when RAM is tight, and scales timeout for large Engram/PLE tables.
        """
        if proc.poll() is not None:
            return 0
        backbone_paths, ple_paths = self._collect_page_cache_prewarm_targets(
            model, model_path, plan, eng_rec
        )
        if not backbone_paths and not ple_paths:
            return 0

        host_avail_mib = int(self.host_memory_mib() or 0)
        if host_avail_mib <= 0:
            return 0
        reserve_mib = max(4096, min(12288, int(host_avail_mib * 0.08)))
        cache_budget_mib = host_avail_mib - reserve_mib
        if cache_budget_mib < 1024:
            return 0
        cache_budget_bytes = cache_budget_mib * 1024 * 1024
        reserve_bytes = reserve_mib * 1024 * 1024

        open_flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_BINARY", 0)
        )
        try:
            root_resolved = self.root.resolve()
        except OSError:
            return 0
        engine_id = str(getattr(plan, "engine_id", "") or "").lower()
        needs_hybrid = bool(getattr(plan, "needs_hybrid", False))
        strata_mmap_experts = bool((getattr(plan, "extra", None) or {}).get("mmap_experts", False))

        # Step 1: For llama.cpp (where `proc.pid` directly owns the mmap'd shards and
        # unmaps GPU-uploaded ranges via `unmap_fragment`), reclaim dead GPU-copied
        # backbone file pages before sizing and streaming PLE/Engram tables.
        proc_pid = getattr(proc, "pid", None)
        evicted_dead_bytes = 0
        mapped_backbone_bytes = -1
        mapped_backbone_map: dict[Path, list[tuple[int, int]]] | None = None
        if (
            engine_id == "llama_cpp"
            and backbone_paths
            and isinstance(proc_pid, int)
            and not isinstance(proc_pid, bool)
            and proc_pid > 0
        ):
            evicted_dead_bytes, mapped_backbone_bytes, mapped_backbone_map = (
                _colabone_evict_unmapped_file_pages(
                    proc_pid, backbone_paths, root_resolved=root_resolved
                )
            )
            if evicted_dead_bytes >= 1024**3:
                task.note(
                    f"已回收 {evicted_dead_bytes / (1024**3):.1f} GiB 已入显存的冗余主干文件缓存，为后续预热释放系统内存"
                )
            if evicted_dead_bytes > 0:
                refreshed_avail = int(self.host_memory_mib() or 0)
                if refreshed_avail > 0:
                    host_avail_mib = refreshed_avail
                    reserve_mib = max(4096, min(12288, int(host_avail_mib * 0.08)))
                    cache_budget_mib = host_avail_mib - reserve_mib
                    if cache_budget_mib < 1024:
                        return 0
                    cache_budget_bytes = cache_budget_mib * 1024 * 1024
                    reserve_bytes = reserve_mib * 1024 * 1024

        def _probe_group(
            paths: list[Path],
            *,
            is_backbone: bool,
            mapped_filter: dict[Path, list[tuple[int, int]]] | None = None,
        ) -> list[tuple[Path, int, int, list[tuple[int, int]]]]:
            entries: list[tuple[Path, int, int, list[tuple[int, int]]]] = []
            seen: set[Path] = set()
            for p in paths:
                task.check()
                if proc.poll() is not None:
                    return []
                try:
                    if p.is_symlink():
                        continue
                    resolved = p.resolve()
                except OSError:
                    continue
                if not resolved.is_relative_to(root_resolved):
                    continue
                if resolved in seen:
                    continue
                seen.add(resolved)
                # If /proc/<pid>/maps proved this backbone shard is 100% unmapped (uploaded to GPU),
                # never waste RAM re-reading it back into host page cache.
                if is_backbone and mapped_filter is not None and p in mapped_filter and not mapped_filter[p]:
                    continue
                fd = -1
                try:
                    fd = os.open(str(p), open_flags)
                    st = os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode):
                        continue
                    fsize = int(st.st_size)
                    if fsize < _COLABONE_PAGE_CACHE_MIN_FILE_BYTES:
                        continue
                    probed = _colabone_probe_cold_file_spans(
                        fd, fsize, task=task, proc=proc
                    )
                    if probed is None:
                        if engine_id == "strata" and is_backbone and not strata_mmap_experts:
                            continue
                        if is_backbone and mapped_filter is not None and p in mapped_filter:
                            m_spans = [
                                (m_s, m_e - m_s)
                                for m_s, m_e in mapped_filter[p]
                                if m_e > m_s
                            ]
                            m_bytes = sum(sl for _, sl in m_spans)
                            if m_bytes >= _COLABONE_PAGE_CACHE_MIN_FILE_BYTES and m_spans:
                                entries.append((p, fsize, m_bytes, m_spans))
                        else:
                            entries.append((p, fsize, fsize, [(0, fsize)]))
                    else:
                        cold_bytes, spans = probed
                        if is_backbone and mapped_filter is not None and p in mapped_filter:
                            # Intersect cold spans strictly with ranges still mapped by the engine.
                            mapped_ranges = mapped_filter[p]
                            clipped: list[tuple[int, int]] = []
                            for sp_start, sp_len in spans:
                                sp_end = sp_start + sp_len
                                for m_start, m_end in mapped_ranges:
                                    ov_s = max(sp_start, m_start)
                                    ov_e = min(sp_end, m_end)
                                    if ov_e > ov_s:
                                        clipped.append((ov_s, ov_e - ov_s))
                            spans = clipped
                            cold_bytes = sum(slen for _, slen in spans)
                        read_bytes = sum(slen for _, slen in spans)
                        if (
                            cold_bytes >= _COLABONE_PAGE_CACHE_MIN_FILE_BYTES
                            and read_bytes > 0
                            and spans
                        ):
                            entries.append((p, fsize, read_bytes, spans))
                except ColabOneCancelledError:
                    raise
                except OSError:
                    continue
                finally:
                    if fd >= 0:
                        try:
                            os.close(fd)
                        except OSError:
                            pass
            return entries

        backbone_entries = _probe_group(
            backbone_paths, is_backbone=True, mapped_filter=mapped_backbone_map
        )
        if proc.poll() is not None:
            return 0
        ple_entries = _probe_group(ple_paths, is_backbone=False)
        if proc.poll() is not None:
            return 0
        if not backbone_entries and not ple_entries:
            return 0

        total_cold_backbone = sum(e[2] for e in backbone_entries)
        total_cold_ple = sum(e[2] for e in ple_entries)
        total_cold_all = total_cold_backbone + total_cold_ple
        if total_cold_all < _COLABONE_PAGE_CACHE_MIN_FILE_BYTES:
            return 0

        # Step 2: Estimate live CPU-offloaded backbone already resident in Linux page cache.
        # Linux `MemAvailable` includes clean file-backed page cache, so blindly streaming PLE
        # up to `MemAvailable - reserve` evicts active CPU MoE weights and causes severe thrashing.
        protected_backbone_bytes = 0
        if needs_hybrid and backbone_paths and ple_entries:
            profile = eng_rec.get("model_profile") if isinstance(eng_rec, dict) else {}
            mem_est = eng_rec.get("memory") if isinstance(eng_rec, dict) else {}
            primary_bytes = int((profile or {}).get("primary_bytes") or 0)
            if primary_bytes > 0:
                plan_ctx = int(getattr(plan, "effective_ctx", 0) or 0)
                plan_kv = str(getattr(plan, "kv_cache_mode", "") or "").strip().lower()
                plan_parallel = max(1, int(getattr(plan, "parallel_slots", 1) or 1))
                plan_dedicated = bool(
                    (getattr(plan, "extra", None) or {}).get(
                        "kv_per_slot_dedicated",
                        engine_id == "llama_cpp"
                        and str((profile or {}).get("arch_family") or "") == "deepseek-v4",
                    )
                )
                if plan_ctx > 0 and plan_kv and isinstance(profile, dict) and profile.get("arch_family"):
                    kv_est_mib = estimate_colabone_kv_mib(profile, plan_ctx, plan_kv) * (
                        plan_parallel if plan_dedicated else 1
                    )
                else:
                    kv_est_mib = int((mem_est or {}).get("kv_cache_mib") or 0)
                moe_cache_est_mib = int(getattr(plan, "moe_cache_mib", 0) or 0)
                overhead_est_mib = int((mem_est or {}).get("runtime_overhead_mib") or 1536)
                gpu_snap = {}
                try:
                    gpu_snap = self.gpu_info() or {}
                except Exception:
                    gpu_snap = {}
                gpu_total_mib = int(gpu_snap.get("total_mib") or 0)
                gpu_used_mib = int(gpu_snap.get("used_mib") or 0)
                if gpu_total_mib > 0 and gpu_used_mib > 0:
                    est_gpu_static_mib = max(
                        0, gpu_used_mib - kv_est_mib - moe_cache_est_mib - overhead_est_mib
                    )
                else:
                    gpu_est_free = int(((eng_rec.get("gpu") or {}).get("vram_free_mib") or 0)) if isinstance(eng_rec, dict) else 0
                    est_gpu_static_mib = (
                        max(0, gpu_est_free - kv_est_mib - moe_cache_est_mib - overhead_est_mib - 2048)
                        if gpu_est_free > 0
                        else 0
                    )
                est_cpu_bytes = max(0, primary_bytes - est_gpu_static_mib * 1024 * 1024)
                if mapped_backbone_bytes > 0:
                    est_cpu_bytes = min(est_cpu_bytes, mapped_backbone_bytes)
                # Exclude cold backbone bytes already accounted for in `total_cold_backbone`.
                protected_backbone_bytes = max(0, est_cpu_bytes - total_cold_backbone)
            elif mapped_backbone_bytes > 0:
                protected_backbone_bytes = max(0, mapped_backbone_bytes - total_cold_backbone)

        # Reserve space for both cold backbone (if any) and already-hot CPU backbone before PLE.
        ple_budget_bytes = max(
            0, cache_budget_bytes - total_cold_backbone - protected_backbone_bytes
        )

        # Clip an entry's span list to at most `byte_limit` bytes (prefix warm when RAM is tight).
        def _clip_entry(
            item: tuple[Path, int, int, list[tuple[int, int]]], byte_limit: int
        ) -> tuple[Path, int, int, list[tuple[int, int]]] | None:
            if byte_limit < _COLABONE_PAGE_CACHE_MIN_FILE_BYTES:
                return None
            p, fsize, cold_b, spans = item
            if cold_b <= byte_limit:
                return item
            clipped_spans: list[tuple[int, int]] = []
            rem_b = byte_limit
            for s_off, s_len in spans:
                if rem_b <= 0:
                    break
                take = min(s_len, rem_b)
                if take > 0:
                    clipped_spans.append((s_off, take))
                    rem_b -= take
            taken = sum(sl for _, sl in clipped_spans)
            if taken < _COLABONE_PAGE_CACHE_MIN_FILE_BYTES:
                return None
            return (p, fsize, taken, clipped_spans)

        selected: list[tuple[Path, int, int, list[tuple[int, int]]]] = []
        selected_is_ple: list[bool] = []
        if total_cold_backbone <= cache_budget_bytes:
            for item in backbone_entries:
                selected.append(item)
                selected_is_ple.append(False)
            rem_ple = ple_budget_bytes
            for item in ple_entries:
                if rem_ple < _COLABONE_PAGE_CACHE_MIN_FILE_BYTES:
                    break
                if item[2] <= rem_ple:
                    selected.append(item)
                    selected_is_ple.append(True)
                    rem_ple -= item[2]
                elif rem_ple >= 1024**3:
                    clipped = _clip_entry(item, rem_ple)
                    if clipped is not None:
                        selected.append(clipped)
                        selected_is_ple.append(True)
                        rem_ple -= clipped[2]
                        break
        else:
            # When even cold backbone shards exceed available host RAM page-cache budget
            # (e.g. a 35+ GiB model on a 12 GiB T4), only warm shards that fit cleanly without
            # evicting earlier pages; skip completely if nothing fits.
            rem = cache_budget_bytes
            for item in backbone_entries:
                if item[2] <= rem:
                    selected.append(item)
                    selected_is_ple.append(False)
                    rem -= item[2]

        target_cold_bytes = sum(e[2] for e in selected)
        if not selected or target_cold_bytes < _COLABONE_PAGE_CACHE_MIN_FILE_BYTES:
            if total_cold_ple >= _COLABONE_PAGE_CACHE_MIN_FILE_BYTES and protected_backbone_bytes > 0:
                task.note(
                    f"宿主机内存扣除常驻主干权重（约 {protected_backbone_bytes / (1024**3):.1f} GiB）后余量不足，已跳过 Engram/PLE 预读以避免驱逐主干权重",
                    "warning",
                )
            return 0

        selected_ple_bytes = sum(
            e[2] for e, is_ple in zip(selected, selected_is_ple) if is_ple
        )
        if (
            selected_ple_bytes > 0
            and selected_ple_bytes < total_cold_ple
            and protected_backbone_bytes > 0
        ):
            task.note(
                f"宿主机内存需保留约 {protected_backbone_bytes / (1024**3):.1f} GiB 给常驻主干权重，本次将安全预读 {selected_ple_bytes / (1024**3):.1f} / {total_cold_ple / (1024**3):.1f} GiB 词表分片",
                "warning",
            )

        total_gib = target_cold_bytes / (1024**3)
        task.note(
            f"检测到 {total_gib:.1f} GiB 权重分片尚未进入系统内存缓存，正在顺序预读以避免首条消息卡顿"
        )
        task.update(message="正在预热模型权重至内存缓存")

        base_max_s = float(_COLABONE_PAGE_CACHE_MAX_SECONDS)
        if base_max_s >= 240.0:
            effective_max_s = max(
                base_max_s,
                min(600.0, target_cold_bytes / (180.0 * 1024 * 1024) + 60.0),
            )
        else:
            effective_max_s = base_max_s

        buf = bytearray(_COLABONE_PAGE_CACHE_READ_CHUNK_BYTES)
        mv = memoryview(buf)
        warmed_bytes = 0
        backbone_warmed_bytes = 0
        started = time.monotonic()
        last_ui = started
        last_mem_check_bytes = 0
        last_backbone_check_bytes = 0
        ple_phase_prepared = False
        target_mapped_hot_floor: int | None = None
        stopped_reason = ""
        effective_budget_bytes = min(cache_budget_bytes, target_cold_bytes)

        for (path, fsize, _cold_bytes, spans), is_ple in zip(selected, selected_is_ple):
            if stopped_reason or proc.poll() is not None:
                break
            if is_ple and not ple_phase_prepared:
                ple_phase_prepared = True
                last_backbone_check_bytes = warmed_bytes
                # Step 3 (right before PLE, after any cold backbone shards are already warm):
                # If streaming PLE exceeds truly free RAM (`MemFree`), run a tiny promotion pass
                # so Linux marks live CPU MoE pages active before reclaiming interleaved GPU pages.
                mem_details = ColabOneResourceSampler.memory_details()
                mem_details_trusted = (
                    mem_details["total_bytes"] > 0
                    and abs(
                        (mem_details["available_bytes"] // (1024 * 1024)) - host_avail_mib
                    )
                    <= max(8192, int(host_avail_mib * 0.25))
                )
                if (
                    needs_hybrid
                    and backbone_paths
                    and selected_ple_bytes >= 1024**3
                    and mem_details_trusted
                    and selected_ple_bytes > max(0, mem_details["free_bytes"] - reserve_bytes)
                ):
                    promo_t0 = time.monotonic()
                    self._promote_active_backbone_pages(
                        task, proc, str(getattr(model, "id", "") or ""), plan
                    )
                    effective_max_s += max(0.0, time.monotonic() - promo_t0)
                    if proc.poll() is not None:
                        return warmed_bytes
                if (
                    needs_hybrid
                    and mapped_backbone_map
                    and mapped_backbone_bytes > 0
                    and mem_details_trusted
                ):
                    init_bb_cold = _colabone_probe_mapped_cold_bytes(
                        mapped_backbone_map,
                        root_resolved=root_resolved,
                        task=task,
                        proc=proc,
                    )
                    if init_bb_cold is not None:
                        init_mapped_hot = max(0, mapped_backbone_bytes - init_bb_cold)
                        # Allow Linux to reclaim dead interleaved GPU pages (init_mapped_hot
                        # above `protected_backbone_bytes + backbone_warmed_bytes`) freely,
                        # and stop only if hot mapped backbone dips below live CPU weights.
                        live_target_hot = (
                            min(init_mapped_hot, protected_backbone_bytes + backbone_warmed_bytes)
                            if (protected_backbone_bytes + backbone_warmed_bytes) > 0
                            else init_mapped_hot
                        )
                        evict_tolerance = min(
                            512 * 1024 * 1024,
                            max(64 * 1024, live_target_hot // 20),
                        )
                        if live_target_hot > evict_tolerance:
                            target_mapped_hot_floor = live_target_hot - evict_tolerance
            fd = -1
            try:
                fd = os.open(str(path), open_flags)
                st = os.fstat(fd)
                if not stat.S_ISREG(st.st_mode):
                    continue
                _colabone_fadvise(fd, 0, min(fsize, int(st.st_size)), "POSIX_FADV_SEQUENTIAL")
                with os.fdopen(fd, "rb", buffering=0) as fh:
                    fd = -1
                    raw_fd = fh.fileno()
                    for span_start, span_len in spans:
                        if stopped_reason or proc.poll() is not None:
                            break
                        span_end = min(int(st.st_size), span_start + span_len)
                        pos = span_start
                        willneed_cursor = span_start
                        if pos >= span_end:
                            continue
                        fh.seek(pos)
                        while pos < span_end:
                            task.check()
                            if proc.poll() is not None:
                                return warmed_bytes
                            if time.monotonic() - started >= effective_max_s:
                                stopped_reason = "timeout"
                                break
                            if warmed_bytes >= effective_budget_bytes:
                                stopped_reason = "budget"
                                break
                            if willneed_cursor < pos + _COLABONE_PAGE_CACHE_WILLNEED_BYTES:
                                ahead_start = max(pos, willneed_cursor)
                                ahead_len = min(
                                    _COLABONE_PAGE_CACHE_WILLNEED_BYTES,
                                    span_end - ahead_start,
                                )
                                if ahead_len > 0:
                                    _colabone_fadvise(
                                        raw_fd,
                                        ahead_start,
                                        ahead_len,
                                        "POSIX_FADV_WILLNEED",
                                    )
                                    willneed_cursor = ahead_start + ahead_len
                            step = min(
                                _COLABONE_PAGE_CACHE_READ_CHUNK_BYTES,
                                span_end - pos,
                                effective_budget_bytes - warmed_bytes,
                            )
                            if step <= 0:
                                stopped_reason = "budget"
                                break
                            got = fh.readinto(mv[:step])
                            if not got:
                                break
                            pos += got
                            warmed_bytes += got
                            if not is_ple:
                                backbone_warmed_bytes += got
                            if warmed_bytes - last_mem_check_bytes >= 512 * 1024 * 1024:
                                last_mem_check_bytes = warmed_bytes
                                cur_avail = int(self.host_memory_mib() or 0)
                                if cur_avail > 0 and cur_avail < reserve_mib:
                                    stopped_reason = "ram_low"
                                    break
                            if (
                                is_ple
                                and target_mapped_hot_floor is not None
                                and mapped_backbone_map
                                and mapped_backbone_bytes > 0
                                and warmed_bytes - last_backbone_check_bytes >= 4 * 1024**3
                            ):
                                last_backbone_check_bytes = warmed_bytes
                                cur_mem = ColabOneResourceSampler.memory_details()
                                if cur_mem["total_bytes"] > 0 and cur_mem["free_bytes"] < 2 * 1024**3:
                                    cur_bb_cold = _colabone_probe_mapped_cold_bytes(
                                        mapped_backbone_map,
                                        root_resolved=root_resolved,
                                        task=task,
                                        proc=proc,
                                    )
                                    if (
                                        cur_bb_cold is not None
                                        and max(0, mapped_backbone_bytes - cur_bb_cold)
                                        < target_mapped_hot_floor
                                    ):
                                        stopped_reason = "backbone_pressure"
                                        break
                            now = time.monotonic()
                            if now - last_ui >= 2.0:
                                last_ui = now
                                disp_gib = min(warmed_bytes, target_cold_bytes) / (1024**3)
                                task.update(
                                    message=(
                                        f"正在预热模型权重至内存缓存（"
                                        f"{disp_gib:.1f} / {total_gib:.1f} GiB）"
                                    )
                                )
            except ColabOneCancelledError:
                raise
            except OSError:
                continue
            finally:
                if fd >= 0:
                    try:
                        os.close(fd)
                    except OSError:
                        pass

        if proc.poll() is not None:
            return warmed_bytes
        done_gib = warmed_bytes / (1024**3)
        elapsed = time.monotonic() - started
        if stopped_reason == "backbone_pressure":
            task.note(
                f"检测到主干权重缓存面临回收压力，已及时停止词表预读以保护推理速度（已预读 {done_gib:.1f} GiB）",
                "warning",
            )
        elif stopped_reason == "ram_low":
            task.note(
                f"系统可用内存余量趋紧，已安全停止权重缓存预读（已预读 {done_gib:.1f} GiB）",
                "warning",
            )
        elif stopped_reason == "timeout":
            task.note(
                f"权重内存缓存预读达到时间上限，已预读 {done_gib:.1f} GiB，继续执行内核预热",
                "warning",
            )
        elif warmed_bytes > 0:
            task.note(
                f"模型权重内存缓存预热完成（已预读 {done_gib:.1f} GiB，耗时 {elapsed:.1f} 秒）"
            )
        return warmed_bytes

    def _warmup_llama(self, task, proc, model_id: str) -> str:
        """Run realistic prefill + multi-step decode warmup during deployment so CUDA PTX JIT,
        batched prefill kernels, MoE expert caches, elastic KV VMM, and FlashInfer cascade JIT
        all complete before the API becomes ready.

        Returns a non-empty fatal reason if warmup hit a GPU/memory runtime error
        while the process stayed alive so `_load()` can retry a safer fallback plan.
        """
        use_dedicated_session = isinstance(self.http, requests.Session)
        post = None if use_dedicated_session else getattr(self.http, "post", None)
        if not use_dedicated_session and not callable(post):
            return ""

        ctx = getattr(getattr(self, "_warmup_local", None), "context", None)
        if not isinstance(ctx, dict):
            ctx = {}
        engine_id = str(ctx.get("engine_id") or "").strip().lower()
        effective_ctx = int(ctx.get("effective_ctx") or 8192)
        gpu_total_mib = int(ctx.get("gpu_total_mib") or 0)

        if effective_ctx <= 2048:
            target_tokens, max_tokens = 128, 4
        elif engine_id == "sglang" or (gpu_total_mib >= 36000 and effective_ctx >= 8192):
            target_tokens, max_tokens = 1024, 8
        elif gpu_total_mib >= 20000 and effective_ctx >= 4096:
            target_tokens, max_tokens = 512, 8
        else:
            target_tokens, max_tokens = 256, 4
        target_tokens = max(32, min(target_tokens, max(32, effective_ctx // 4)))

        warmup_messages, _est_tokens = _colabone_build_warmup_messages(target_tokens)
        primary_payload: dict[str, object] = {
            "model": model_id,
            "messages": warmup_messages,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if engine_id in ("", "llama_cpp"):
            primary_payload["cache_prompt"] = False
        minimal_payload: dict[str, object] = {
            "model": model_id,
            "messages": [{"role": "user", "content": "."}],
            "max_tokens": 1,
            "stream": False,
        }

        warmup_started = time.monotonic()
        warmup_deadline = warmup_started + 305.0
        last_heartbeat = warmup_started
        task.update(message="正在预热 GPU 推理内核")
        task.note("正在预热远端 CUDA 推理内核，避免首次 API 调用超时")

        fatal_tokens = (
            "out of memory",
            "cudamalloc",
            "cuda error",
            "failed to alloc",
            "engine stopped unexpectedly",
            "engine is not running",
            "enginedied",
            "directfile",
            "no vram",
            "not enough ram",
        )

        def _is_fatal_body(body_text: str) -> bool:
            low = body_text.lower()
            return any(tok in low for tok in fatal_tokens)

        def _fire_once(
            payload: dict[str, object],
        ) -> tuple[str, int | None, str, Exception | None]:
            nonlocal last_heartbeat
            remaining = warmup_deadline - time.monotonic()
            if remaining <= 7.0:
                return ("timeout", None, "", None)
            # Keep urllib3 read timeout strictly shorter than wait_end so the socket closes
            # cleanly on read timeout before the outer wait loop exits.
            req_timeout = max(2.0, min(295.0, remaining - 5.0))
            done = threading.Event()
            outcome: dict[str, object] = {"status": None, "body": "", "exc": None}
            session_box: list[requests.Session | None] = [None]
            resp_box: list[object] = [None]
            aborted_flag: list[bool] = [False]
            session_lock = threading.Lock()

            def _abort_session() -> None:
                with session_lock:
                    aborted_flag[0] = True
                    resp_obj = resp_box[0]
                    resp_box[0] = None
                    sess = session_box[0]
                    session_box[0] = None
                if resp_obj is not None:
                    try:
                        _abort_response(resp_obj)
                    except Exception:
                        pass
                    try:
                        close_resp = getattr(resp_obj, "close", None)
                        if callable(close_resp):
                            close_resp()
                    except Exception:
                        pass
                if sess is not None:
                    try:
                        sess.close()
                    except Exception:
                        pass

            def _run() -> None:
                session = None
                try:
                    with session_lock:
                        if aborted_flag[0]:
                            return
                    if use_dedicated_session:
                        session = _create_http_session()
                        with session_lock:
                            if aborted_flag[0]:
                                try:
                                    session.close()
                                except Exception:
                                    pass
                                return
                            session_box[0] = session
                        resp = session.post(
                            "http://127.0.0.1:8081/v1/chat/completions",
                            json=payload,
                            timeout=(5, req_timeout),
                            stream=True,
                        )
                        with session_lock:
                            if aborted_flag[0]:
                                try:
                                    _abort_response(resp)
                                    resp.close()
                                except Exception:
                                    pass
                                return
                            resp_box[0] = resp
                        status = getattr(resp, "status_code", None)
                        if isinstance(status, int):
                            outcome["status"] = status
                        raw_chunks: list[bytes] = []
                        read_bytes = 0
                        for chunk in resp.iter_content(chunk_size=2048):
                            if not chunk:
                                continue
                            raw_chunks.append(chunk)
                            read_bytes += len(chunk)
                            if read_bytes >= 8192:
                                break
                        outcome["body"] = b"".join(raw_chunks).decode(
                            "utf-8", errors="replace"
                        )[:500]
                    else:
                        assert callable(post)
                        resp = post(
                            "http://127.0.0.1:8081/v1/chat/completions",
                            json=payload,
                            timeout=(5, req_timeout),
                        )
                        status = getattr(resp, "status_code", None)
                        if isinstance(status, int):
                            outcome["status"] = status
                        text = getattr(resp, "text", "")
                        if isinstance(text, str):
                            outcome["body"] = text[:500]
                except Exception as exc:
                    outcome["exc"] = exc
                finally:
                    _abort_session()
                    done.set()

            threading.Thread(target=_run, daemon=True).start()
            wait_end = min(warmup_deadline, time.monotonic() + req_timeout + 5.0)
            try:
                while not done.is_set() and time.monotonic() < wait_end:
                    task.check()
                    if proc.poll() is not None:
                        _abort_session()
                        return ("exited", None, "", None)
                    now = time.monotonic()
                    if now - last_heartbeat >= 10.0:
                        last_heartbeat = now
                        task.update(
                            message=f"正在预热 GPU 推理内核（已耗时 {int(now - warmup_started)} 秒）"
                        )
                    done.wait(0.25)
            except BaseException:
                _abort_session()
                raise

            if not done.is_set():
                _abort_session()
                return ("timeout", None, "", None)
            if outcome["exc"] is not None:
                exc_obj = outcome["exc"]
                assert isinstance(exc_obj, Exception)
                return ("exc", None, "", exc_obj)
            status_val = outcome["status"]
            return (
                "ok",
                status_val if isinstance(status_val, int) else None,
                str(outcome["body"] or ""),
                None,
            )

        current_payload = primary_payload
        stripped_cache_prompt = False
        used_minimal_fallback = False
        max_transient_retries = 15
        max_conn_retries = 6
        retry_delay_s = float(getattr(self, "_warmup_retry_delay_seconds", 1.0))
        transient_retries = 0
        conn_retries = 0
        pass1_ok = False
        last_status: int | None = None

        while True:
            task.check()
            if proc.poll() is not None:
                return ""
            kind, status, body, exc = _fire_once(current_payload)
            if kind == "exited" or proc.poll() is not None:
                return ""
            if kind == "timeout":
                task.note("CUDA 推理内核预热超时，推理服务将继续就绪", "warning")
                return ""
            if kind == "exc":
                # Give a crashing engine a brief moment to terminate so proc.poll() catches it.
                grace_end = time.monotonic() + 0.25
                while proc.poll() is None and time.monotonic() < grace_end:
                    time.sleep(0.05)
                if proc.poll() is not None:
                    return ""
                if (
                    isinstance(exc, requests.ConnectionError)
                    and conn_retries < max_conn_retries
                    and time.monotonic() + max(7.5, retry_delay_s + 7.5) < warmup_deadline
                ):
                    conn_retries += 1
                    if retry_delay_s > 0 and task.cancel.wait(retry_delay_s):
                        task.check()
                    continue
                if isinstance(exc, requests.Timeout):
                    task.note("CUDA 推理内核预热超时，推理服务将继续就绪", "warning")
                    return ""
                task.note(
                    f"推理内核预热未正常完成（{type(exc).__name__}），推理服务将继续就绪",
                    "warning",
                )
                return ""

            last_status = status
            if isinstance(status, int) and status >= 500 and _is_fatal_body(body):
                return body.strip()[:300] or f"HTTP {status}"
            if (
                isinstance(status, int)
                and status in (429, 503)
                and transient_retries < max_transient_retries
                and time.monotonic() + max(7.5, retry_delay_s + 7.5) < warmup_deadline
            ):
                transient_retries += 1
                if retry_delay_s > 0 and task.cancel.wait(retry_delay_s):
                    task.check()
                continue
            if (
                isinstance(status, int)
                and status in (400, 422)
                and "cache_prompt" in current_payload
                and not stripped_cache_prompt
                and time.monotonic() + 10.0 < warmup_deadline
            ):
                stripped_cache_prompt = True
                current_payload = {
                    k: v for k, v in current_payload.items() if k != "cache_prompt"
                }
                continue
            if (
                isinstance(status, int)
                and status in (400, 422)
                and not used_minimal_fallback
                and time.monotonic() + 10.0 < warmup_deadline
            ):
                used_minimal_fallback = True
                current_payload = minimal_payload
                continue
            if status is None or status == 200:
                pass1_ok = True
                break
            task.note(
                f"推理内核预热返回 HTTP {status}，推理服务将继续就绪",
                "warning",
            )
            return ""

        # SGLang + FlashInfer compiles RadixAttention prefix-hit cascade/merge_state JIT
        # kernels lazily on the first shared-prefix request; warm that path before ready.
        if (
            pass1_ok
            and engine_id == "sglang"
            and not used_minimal_fallback
            and last_status == 200
            and proc.poll() is None
            and warmup_deadline - time.monotonic() >= 15.0
        ):
            task.note("正在预热前缀缓存合并内核（RadixAttention / FlashInfer）")
            pass2_payload: dict[str, object] = {
                "model": model_id,
                "messages": [
                    *warmup_messages,
                    {"role": "assistant", "content": "Acknowledged."},
                    {
                        "role": "user",
                        "content": "List three concise technical keywords from section 1.",
                    },
                ],
                "max_tokens": 4,
                "stream": False,
            }
            kind2, status2, body2, exc2 = _fire_once(pass2_payload)
            if kind2 == "exited" or proc.poll() is not None:
                return ""
            if kind2 == "exc":
                grace_end = time.monotonic() + 0.25
                while proc.poll() is None and time.monotonic() < grace_end:
                    time.sleep(0.05)
                if proc.poll() is not None:
                    return ""
                if isinstance(exc2, requests.Timeout):
                    task.note("CUDA 推理内核预热超时，推理服务将继续就绪", "warning")
                    return ""
                task.note(
                    f"推理内核预热未正常完成（{type(exc2).__name__}），推理服务将继续就绪",
                    "warning",
                )
                return ""
            if kind2 == "timeout":
                task.note("CUDA 推理内核预热超时，推理服务将继续就绪", "warning")
                return ""
            if kind2 == "ok" and isinstance(status2, int) and status2 >= 500 and _is_fatal_body(body2):
                return body2.strip()[:300] or f"HTTP {status2}"
            if kind2 == "ok" and isinstance(status2, int) and status2 != 200:
                task.note(
                    f"推理内核预热返回 HTTP {status2}，推理服务将继续就绪",
                    "warning",
                )
                return ""

        if proc.poll() is None:
            task.note(
                f"CUDA 推理内核预热完成（耗时 {time.monotonic() - warmup_started:.1f} 秒）"
            )
        return ""

    def _start_engine(self, task, args, **kwargs):
        with self._engine_lifecycle_lock:
            with self.lock:
                task.check()
                if self.quiescing or self.resetting or self.stopping.is_set():
                    raise ColabOneCancelledError("实例正在停止，已取消模型加载")
            self._stop_engine()
            with self.lock:
                task.check()
                if self.quiescing or self.resetting or self.stopping.is_set():
                    raise ColabOneCancelledError("实例正在停止，已取消模型加载")
                popen_kwargs = dict(kwargs)
                if os.name != "nt" and "start_new_session" not in popen_kwargs:
                    popen_kwargs["start_new_session"] = True
                self.proc = subprocess.Popen(args, **popen_kwargs)
                self._engine_starting = True
                return self.proc

    @synchronized
    def _engine_ready(self, task, proc, model_id, options=None, llm_engine=None):
        task.check()
        if self.quiescing or self.resetting or self.stopping.is_set():
            raise ColabOneCancelledError("实例正在停止，已取消模型加载")
        if self.proc is not proc or proc.poll() is not None:
            raise RuntimeError("推理进程已退出，模型未加载成功，请查看运行日志")
        self._engine_starting = False
        self.loaded, self.active_options = model_id, options or {}
        self.active_llm_engine = dict(llm_engine) if isinstance(llm_engine, dict) else {}

    @staticmethod
    def _terminate_engine_proc(proc) -> None:
        if not proc:
            return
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
        if can_killpg and leader_alive and hasattr(os, "getpgid"):
            try:
                can_killpg = os.getpgid(pid) == pid
            except OSError:
                can_killpg = False
        skip_pg = False
        if not leader_alive and can_killpg:
            # If the reaped leader PID is live in the PID table, it was recycled
            # by another process; never signal a recycled PID's process group.
            try:
                os.kill(pid, 0)
                skip_pg = True
            except ProcessLookupError:
                skip_pg = False
            except OSError:
                skip_pg = True
        effective_killpg = can_killpg and not skip_pg
        if effective_killpg:
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                if leader_alive:
                    try:
                        proc.terminate()
                    except OSError:
                        pass
        elif leader_alive:
            try:
                proc.terminate()
            except OSError:
                pass
        if leader_alive:
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                if effective_killpg:
                    try:
                        os.killpg(pid, signal.SIGKILL)
                    except OSError:
                        pass
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        if effective_killpg:
            # Ensure any child CUDA workers in the engine's process group also exit.
            pg_deadline = time.monotonic() + 3.0
            while time.monotonic() < pg_deadline:
                try:
                    os.killpg(pid, 0)
                except ProcessLookupError:
                    break
                except OSError:
                    break
                time.sleep(0.1)
            else:
                try:
                    os.killpg(pid, signal.SIGKILL)
                except OSError:
                    pass

    def _stop_engine(self, proc=None):
        with self._engine_lifecycle_lock:
            with self.lock:
                cur_proc = self.proc
                self.proc, self.loaded = None, None
                self._engine_starting = False
                self.active_options = {}
                self.active_llm_engine = {}
            self._terminate_engine_proc(cur_proc)
            if proc is not None and proc is not cur_proc:
                self._terminate_engine_proc(proc)

    def unload(self):
        self._refresh_comfy_queue_if_needed()
        with self._engine_lifecycle_lock:
            with self.lock:
                if self.quiescing or self.stopping.is_set():
                    raise ColabOneConflictError("实例正在准备释放")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                if self.busy():
                    raise ColabOneConflictError("请先停止当前任务")
                proc = self.proc
                self.proc, self.loaded = None, None
                self._engine_starting = False
                self.active_options = {}
                self.active_llm_engine = {}
                comfy_running = self.comfy.is_running()
            self._terminate_engine_proc(proc)
        if callable(
            getattr(self.comfy.tts, "cancel_prefetch_and_release_warm_worker", None)
        ):
            self.comfy.tts.cancel_prefetch_and_release_warm_worker("runtime_unload")
        if comfy_running:
            self.comfy.free_memory(unload_models=True)
        with self.lock:
            self.last_active = time.time()

    def _stop_live_for_exclusive_gpu(self, reason: str, *, task=None) -> None:
        _ = reason
        with self._live_lifecycle_lock:
            if self._live_has_active_clients():
                raise ColabOneConflictError(
                    "实时演播正在推流，请先停止实时演播后再执行此操作"
                )
            if self.live.is_running():
                if task is not None and callable(getattr(task, "note", None)):
                    task.note("正在停止实时演播服务以释放显存")
                self.live.stop()

    def start_comfyui(self):
        self._refresh_comfy_queue_if_needed()
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if self.busy():
                raise ColabOneConflictError("请等待当前任务完成，或先停止它")
        self._stop_live_for_exclusive_gpu("comfyui_start")
        with self._comfy_lifecycle_lock:
            if callable(
                getattr(self.comfy.tts, "cancel_prefetch_and_release_warm_worker", None)
            ):
                self.comfy.tts.cancel_prefetch_and_release_warm_worker("comfyui_run")
            self._refresh_comfy_queue_if_needed()

            def _start_comfy(task):
                self._stop_live_for_exclusive_gpu("comfyui_start", task=task)
                return self.comfy.start_server(task)

            with self.lock:
                if self.quiescing or self.stopping.is_set():
                    raise ColabOneConflictError("实例正在准备释放")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                return self.submit("comfyui_start", "", _start_comfy)

    def stop_comfyui(self):
        def _is_task_running(task) -> bool:
            t_lock = getattr(task, "lock", None)
            if t_lock is not None:
                with t_lock:
                    return task.state in ("running", "queued")
            return task.state in ("running", "queued")

        with self._comfy_lifecycle_lock:
            with self.lock:
                prev_comfy_stopping = self._comfy_stopping
                self._comfy_stopping = True
            try:
                self.clear_comfyui_workflow_queue()
                if self.live.is_running():
                    self._stop_comfy_process_locked()
                    with self.lock:
                        self.last_active = time.time()
                    return
                with self.lock:
                    comfy_tasks = [
                        t
                        for t in self.tasks.values()
                        if _is_task_running(t)
                        and t.kind
                        in (
                            "comfyui_start",
                            "comfyui_run",
                            "comfyui_tts_preview",
                            "comfyui_fashion_model_gen",
                            "comfyui_anime_gen",
                            "comfyui_audio_extract",
                            "live_build_pack",
                        )
                    ]
                for t in comfy_tasks:
                    try:
                        t.request_cancel()
                    except Exception:
                        pass
                self.comfy.stop_server()
                deadline = time.monotonic() + 10
                while any(_is_task_running(t) for t in comfy_tasks):
                    if time.monotonic() >= deadline:
                        break
                    time.sleep(0.05)
                if comfy_tasks and self.comfy.is_running():
                    if self.live.is_running():
                        self._stop_comfy_process_locked()
                    else:
                        self.comfy.stop_server()
                if any(_is_task_running(t) for t in comfy_tasks):
                    raise ColabOneConflictError("ComfyUI 任务仍在停止，请稍后重试")
                with self.lock:
                    self.last_active = time.time()
            finally:
                with self.lock:
                    self._comfy_stopping = prev_comfy_stopping

    def free_comfyui(self):
        with self._comfy_lifecycle_lock:
            if callable(
                getattr(self.comfy.tts, "cancel_prefetch_and_release_warm_worker", None)
            ):
                self.comfy.tts.cancel_prefetch_and_release_warm_worker("comfyui_run")
            self._refresh_comfy_queue_if_needed()
            with self.lock:
                if self.quiescing or self.stopping.is_set():
                    raise ColabOneConflictError("实例正在准备释放")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                if self.busy():
                    raise ColabOneConflictError("请先等待当前任务完成，或先停止它")
            result = self.comfy.free_memory(unload_models=True)
            with self.lock:
                self.last_active = time.time()
            return result if result is not None else {"ok": True}

    def workflow_auto_release_status(self) -> dict:
        with self.lock:
            return copy.deepcopy(self._workflow_auto_release)

    def set_comfyui_auto_release(self, enabled: bool) -> dict:
        if not isinstance(enabled, bool):
            raise ValueError("自动释放开关参数不合法")
        with self.lock:
            if enabled:
                if self.quiescing or self.stopping.is_set():
                    raise ColabOneConflictError("实例正在准备释放")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                if not self.drive.available():
                    raise ValueError(
                        "当前实例尚未连接 Google 云盘，请先完成云盘授权与挂载"
                    )
                running_tid = ""
                for existing in self.tasks.values():
                    with existing.lock:
                        if (
                            existing.state == "running"
                            and existing.kind == "comfyui_run"
                            and not getattr(existing, "skip_auto_release", False)
                        ):
                            running_tid = existing.id
                            break
                cur_state = str(self._workflow_auto_release.get("state") or "idle")
                if cur_state not in ("syncing", "releasing", "released"):
                    self._workflow_auto_release["state"] = "armed"
                    self._workflow_auto_release["error"] = ""
                    self._workflow_auto_release["message"] = ""
                    self._workflow_auto_release["exported"] = []
                self._workflow_auto_release["enabled"] = True
                if running_tid:
                    self._workflow_auto_release["task_id"] = running_tid
                elif cur_state not in ("syncing", "releasing", "released"):
                    self._workflow_auto_release["task_id"] = ""
                self._workflow_auto_release["updated_at"] = time.time()
            else:
                cur_state = str(self._workflow_auto_release.get("state") or "idle")
                if self.quiescing or self.auto_releasing or cur_state == "released":
                    raise ColabOneConflictError("实例正在释放，无法取消自动收尾")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                self._workflow_auto_release["enabled"] = False
                self._pending_workflow_auto_release = False
                if cur_state == "releasing":
                    has_exported = bool(self._workflow_auto_release.get("exported"))
                    self._workflow_auto_release["state"] = "idle"
                    self._workflow_auto_release["task_id"] = ""
                    self._workflow_auto_release["error"] = ""
                    self._workflow_auto_release["message"] = (
                        "输出作品已同步至 Google 云盘，已按设置取消自动释放"
                        if has_exported
                        else "已按设置取消自动释放，当前实例已保留"
                    )
                elif cur_state != "syncing" or not self._workflow_worker_active:
                    self._workflow_auto_release["state"] = "idle"
                    self._workflow_auto_release["task_id"] = ""
                    self._workflow_auto_release["error"] = ""
                    self._workflow_auto_release["message"] = (
                        "已按设置取消自动释放，当前实例已保留"
                        if cur_state == "syncing"
                        else ""
                    )
                self._workflow_auto_release["updated_at"] = time.time()
            return copy.deepcopy(self._workflow_auto_release)

    def _clear_disarmed_syncing_locked(self) -> None:
        if (
            not self._workflow_auto_release.get("enabled")
            and str(self._workflow_auto_release.get("state") or "") == "syncing"
        ):
            self._pending_workflow_auto_release = False
            self._workflow_auto_release["state"] = "idle"
            self._workflow_auto_release["task_id"] = ""
            self._workflow_auto_release["error"] = ""
            self._workflow_auto_release["message"] = (
                "已按设置取消自动释放，当前实例已保留"
            )
            self._workflow_auto_release["updated_at"] = time.time()

    def _is_batch_export_aborted(self, cancel_task=None) -> bool:
        if cancel_task is not None and cancel_task.cancel.is_set():
            return True
        if self.stopping.is_set():
            return True
        with self.lock:
            return bool(self.quiescing or self.resetting or self._comfy_stopping)

    def _abort_workflow_auto_release(
        self,
        task,
        *,
        state: str,
        error: str = "",
        message: str = "",
        note_level: str = "warning",
    ) -> None:
        with self.lock:
            self._pending_workflow_auto_release = False
            self._workflow_auto_release["enabled"] = False
            self._workflow_auto_release["state"] = state
            self._workflow_auto_release["error"] = error
            self._workflow_auto_release["message"] = message
            self._workflow_auto_release["updated_at"] = time.time()
        note_text = error or message
        if note_text and task is not None:
            task.note(note_text, note_level)

    def _is_host_auto_release_active_locked(self) -> bool:
        return bool(
            self._workflow_auto_release.get("enabled")
            or self._pending_workflow_auto_release
            or str(self._workflow_auto_release.get("state") or "")
            in ("armed", "syncing", "releasing")
        )

    def _has_non_workflow_blocker_locked(self) -> bool:
        if self._live_starting:
            return True
        for existing in self.tasks.values():
            with existing.lock:
                st = existing.state
                kind = existing.kind
            if st in ("running", "queued") and kind != "comfyui_run":
                return True
        return False

    def _has_canvas_queue_busy_locked(self) -> bool:
        if self._workflow_worker_active:
            return False
        for existing in self.tasks.values():
            with existing.lock:
                if existing.kind == "comfyui_run" and existing.state == "running":
                    return True
        if self.comfy.is_running():
            try:
                cached_fn = getattr(self.comfy, "queue_counts_cached", None)
                counts = (
                    cached_fn()
                    if callable(cached_fn)
                    else self.comfy.queue_counts()
                )
                if sum(counts) > 0:
                    return True
            except Exception:
                pass
        return False

    def _lookup_comfy_workflow(self, workflow_id: str) -> dict:
        if hasattr(self.comfy.store, "get_workflow"):
            wf = self.comfy.store.get_workflow(workflow_id)
            if wf is None:
                raise KeyError("工作流不存在")
            return wf
        for item in self.comfy.store.list_workflows():
            if isinstance(item, dict) and item.get("id") == workflow_id:
                return item
        raise KeyError("工作流不存在")

    def _evict_finished_tasks_locked(self) -> None:
        finished_ids = [
            tid
            for tid, existing in self.tasks.items()
            if existing.state not in ("running", "queued")
        ]
        while len(finished_ids) >= 50:
            self.tasks.pop(finished_ids.pop(0), None)

    def _finalize_task_locked(
        self,
        task: ColabOneTask,
        *,
        final_state: str,
        final_progress: float | None = None,
        final_error: str = "",
    ) -> None:
        self.last_active = time.time()
        with task.lock:
            if final_error:
                task.error = final_error
            if final_progress is not None:
                task.progress = final_progress
            task.finished_at = time.time()
            base_mono = (
                task._run_started_monotonic
                if task._run_started_monotonic is not None
                else task._started_monotonic
            )
            task.elapsed_seconds = round(max(0.0, time.monotonic() - base_mono), 3)
            task.state = final_state
            done_payload = task._done_payload_locked()
            task.emit("done", done_payload)

    def _export_outputs_for_auto_release(
        self,
        task,
        outputs: list[dict],
        exported_output_ids: set[str],
        exported_records: list[dict],
        *,
        cancel_task=None,
        update_task_status: bool = True,
    ) -> str:
        pending = [
            dict(o)
            for o in outputs
            if isinstance(o, dict)
            and str(o.get("id") or "")
            and str(o.get("id") or "") not in exported_output_ids
        ]
        if not pending:
            return "ok"

        if self._is_batch_export_aborted(cancel_task):
            return "cancelled"

        with self.lock:
            if not self._workflow_auto_release.get("enabled"):
                return "disarmed"
            if task is not None:
                self._workflow_auto_release["task_id"] = task.id
            self._workflow_auto_release["state"] = "syncing"
            self._workflow_auto_release["error"] = ""
            self._workflow_auto_release["exported"] = list(exported_records)
            self._workflow_auto_release["message"] = (
                "工作流已完成，正在同步并导出作品到 Google 云盘…"
                if update_task_status
                else "正在将已生成的输出作品同步并导出到 Google 云盘…"
            )
            self._workflow_auto_release["updated_at"] = time.time()

        if task is not None:
            if update_task_status and cancel_task is task:
                task.update(
                    progress=0.98,
                    message="工作流已完成，正在同步并导出作品到 Google 云盘…",
                    monotonic_progress=True,
                )
            task.note(
                "工作流已完成，开始将输出作品同步并导出到 Google 云盘"
                if update_task_status
                else "开始将已生成的输出作品同步并导出到 Google 云盘"
            )
        try:
            self.touch(hold_seconds=300)
        except Exception:
            pass

        if self._is_batch_export_aborted(cancel_task):
            return "cancelled"

        if not self.drive.available():
            self._abort_workflow_auto_release(
                task,
                state="failed",
                error="Google 云盘连接已断开，未能同步输出作品，已保留当前实例",
                note_level="error",
            )
            with self.lock:
                self._workflow_auto_release["exported"] = list(exported_records)
            return "failed"

        total_outputs = len(pending)
        for idx, item in enumerate(pending, 1):
            if self._is_batch_export_aborted(cancel_task):
                return "cancelled"
            with self.lock:
                still_enabled = bool(self._workflow_auto_release.get("enabled"))
            if not still_enabled:
                with self.lock:
                    self._pending_workflow_auto_release = False
                    self._workflow_auto_release["state"] = "idle"
                    self._workflow_auto_release["task_id"] = ""
                    self._workflow_auto_release["error"] = ""
                    self._workflow_auto_release["exported"] = list(exported_records)
                    self._workflow_auto_release["message"] = (
                        "已按设置取消自动释放，当前实例已保留"
                    )
                    self._workflow_auto_release["updated_at"] = time.time()
                if task is not None:
                    task.note("已按设置取消自动释放，当前实例已保留")
                return "disarmed"
            oid = str(item.get("id") or "")
            fname = str(item.get("filename") or oid)
            if task is not None and update_task_status and cancel_task is task:
                task.update(
                    message=f"正在导出作品到 Google 云盘 ({idx}/{total_outputs}) · {fname}"
                )
            with self.lock:
                self._workflow_auto_release["message"] = (
                    f"正在导出作品到 Google 云盘 ({idx}/{total_outputs}) · {fname}"
                )
                self._workflow_auto_release["updated_at"] = time.time()
                self._discard_pending_auto_export_locked(oid)
            try:
                res = self.export_comfy_output_to_drive(oid, reuse_exported=True)
            except Exception as exc:
                if self._is_batch_export_aborted(cancel_task):
                    return "cancelled"
                self._abort_workflow_auto_release(
                    task,
                    state="failed",
                    error=f"作品导出到 Google 云盘失败（{_scrub_secret_text(str(exc) or type(exc).__name__)}），已保留当前实例",
                    note_level="error",
                )
                with self.lock:
                    self._workflow_auto_release["exported"] = list(exported_records)
                return "failed"
            exported_output_ids.add(oid)
            exported_records.append(res)
            with self.lock:
                self._workflow_auto_release["exported"] = list(exported_records)
                self._workflow_auto_release["updated_at"] = time.time()

        if self._is_batch_export_aborted(cancel_task):
            return "cancelled"
        with self.lock:
            if not self._workflow_auto_release.get("enabled"):
                self._pending_workflow_auto_release = False
                self._workflow_auto_release["state"] = "idle"
                self._workflow_auto_release["task_id"] = ""
                self._workflow_auto_release["error"] = ""
                self._workflow_auto_release["exported"] = list(exported_records)
                self._workflow_auto_release["message"] = (
                    "已按设置取消自动释放，当前实例已保留"
                )
                self._workflow_auto_release["updated_at"] = time.time()
                if task is not None:
                    task.note("已按设置取消自动释放，当前实例已保留")
                return "disarmed"
        return "ok"

    def _finalize_workflow_batch_auto_release(
        self,
        note_task,
        batch_host_outputs: list[dict],
        exported_output_ids: set[str],
        exported_records: list[dict],
        *,
        cancel_task=None,
        batch_had_completed_host_task: bool = False,
    ) -> str:
        if self._is_batch_export_aborted(cancel_task):
            return "cancelled"
        with self.lock:
            if not self._workflow_auto_release.get("enabled"):
                return "disarmed"

        if not batch_host_outputs and batch_had_completed_host_task:
            self._abort_workflow_auto_release(
                note_task,
                state="failed",
                error="本次工作流未产生可同步的输出作品，已保留当前实例",
                note_level="error",
            )
            return "failed"

        if batch_host_outputs:
            export_res = self._export_outputs_for_auto_release(
                note_task,
                batch_host_outputs,
                exported_output_ids,
                exported_records,
                cancel_task=cancel_task,
            )
            if export_res != "ok":
                return export_res

        if self._is_batch_export_aborted(cancel_task):
            return "cancelled"
        with self.lock:
            if not self._workflow_auto_release.get("enabled"):
                self._pending_workflow_auto_release = False
                self._workflow_auto_release["state"] = "idle"
                self._workflow_auto_release["task_id"] = ""
                self._workflow_auto_release["error"] = ""
                self._workflow_auto_release["exported"] = list(exported_records)
                self._workflow_auto_release["message"] = (
                    "已按设置取消自动释放，当前实例已保留"
                )
                self._workflow_auto_release["updated_at"] = time.time()
                if note_task is not None:
                    note_task.note("已按设置取消自动释放，当前实例已保留")
                return "disarmed"
            self._workflow_auto_release["state"] = "syncing"
            self._workflow_auto_release["error"] = ""
            self._workflow_auto_release["exported"] = list(exported_records)
            self._workflow_auto_release["message"] = "正在同步工作区记录到 Google 云盘…"
            self._workflow_auto_release["updated_at"] = time.time()

        if note_task is not None and cancel_task is note_task:
            note_task.update(
                progress=0.98,
                message="正在同步工作区记录到 Google 云盘…",
                monotonic_progress=True,
            )
        try:
            self.touch(hold_seconds=300)
        except Exception:
            pass

        if self._is_batch_export_aborted(cancel_task):
            return "cancelled"

        if batch_host_outputs:
            try:
                with self.sync_lock:
                    if self._is_batch_export_aborted(cancel_task):
                        return "cancelled"
                    if not self.drive.available():
                        self._abort_workflow_auto_release(
                            note_task,
                            state="failed",
                            error="Google 云盘连接已断开，工作区同步未完成，已保留当前实例",
                            note_level="error",
                        )
                        with self.lock:
                            self._workflow_auto_release["exported"] = list(
                                exported_records
                            )
                        return "failed"
                    if not self.drive_restored:
                        if not self._restore_from_drive():
                            self._abort_workflow_auto_release(
                                note_task,
                                state="failed",
                                error="Google 云盘历史数据恢复未完成，已取消自动释放并保留当前实例",
                                note_level="error",
                            )
                            with self.lock:
                                self._workflow_auto_release["exported"] = list(
                                    exported_records
                                )
                            return "failed"
                    if not self._sync_to_drive():
                        self._abort_workflow_auto_release(
                            note_task,
                            state="failed",
                            error="工作区同步到 Google 云盘失败，已保留当前实例",
                            note_level="error",
                        )
                        with self.lock:
                            self._workflow_auto_release["exported"] = list(
                                exported_records
                            )
                        return "failed"
            except Exception as exc:
                if self._is_batch_export_aborted(cancel_task):
                    return "cancelled"
                self._abort_workflow_auto_release(
                    note_task,
                    state="failed",
                    error=f"工作区同步到 Google 云盘失败（{_scrub_secret_text(str(exc) or type(exc).__name__)}），已保留当前实例",
                    note_level="error",
                )
                with self.lock:
                    self._workflow_auto_release["exported"] = list(exported_records)
                return "failed"

            output_dirty_keys = {f"comfy_output:{o['id']}" for o in batch_host_outputs}
            with self.lock:
                still_dirty = output_dirty_keys.intersection(self._dirty_seq.keys())
                if still_dirty:
                    self._pending_workflow_auto_release = False
                    self._workflow_auto_release["enabled"] = False
                    self._workflow_auto_release["state"] = "failed"
                    self._workflow_auto_release["error"] = (
                        "仍有输出作品尚未完成云盘同步，已保留当前实例"
                    )
                    self._workflow_auto_release["message"] = ""
                    self._workflow_auto_release["exported"] = list(exported_records)
                    self._workflow_auto_release["updated_at"] = time.time()
                    if note_task is not None:
                        note_task.note(
                            "仍有输出作品尚未完成云盘同步，已保留当前实例", "error"
                        )
                    return "failed"
        else:
            # Zero host outputs produced in an all-failed batch:
            # best-effort workspace sync, then proceed to auto-release to avoid burning CU overnight.
            try:
                with self.sync_lock:
                    if self._is_batch_export_aborted(cancel_task):
                        return "cancelled"
                    if self.drive.available():
                        if not self.drive_restored:
                            self._restore_from_drive()
                        if self.drive_restored:
                            self._sync_to_drive()
            except Exception:
                pass

        if self._is_batch_export_aborted(cancel_task):
            return "cancelled"
        with self.lock:
            if not self._workflow_auto_release.get("enabled"):
                has_exported = bool(exported_records)
                self._pending_workflow_auto_release = False
                self._workflow_auto_release["state"] = "idle"
                self._workflow_auto_release["task_id"] = ""
                self._workflow_auto_release["error"] = ""
                self._workflow_auto_release["exported"] = list(exported_records)
                disarm_msg = (
                    "输出作品已同步至 Google 云盘，已按设置取消自动释放"
                    if has_exported
                    else "已按设置取消自动释放，当前实例已保留"
                )
                self._workflow_auto_release["message"] = disarm_msg
                self._workflow_auto_release["updated_at"] = time.time()
                if note_task is not None:
                    note_task.note(disarm_msg)
                return "disarmed"
        return "ready"

    def _finalize_comfyui_workflow_auto_release(self, task) -> None:
        with self.lock:
            bound_tid = str(self._workflow_auto_release.get("task_id") or "")
            if not self._workflow_auto_release.get("enabled") or bound_tid not in (
                "",
                task.id,
            ):
                return
        with task.lock:
            outputs = [
                dict(o) for o in task.outputs if isinstance(o, dict) and o.get("id")
            ]
        exported_ids: set[str] = set()
        exported_records: list[dict] = []
        outcome = self._finalize_workflow_batch_auto_release(
            task,
            outputs,
            exported_ids,
            exported_records,
            cancel_task=task,
            batch_had_completed_host_task=True,
        )
        if outcome == "ready":
            with self.lock:
                bound_tid = str(self._workflow_auto_release.get("task_id") or "")
                if self._workflow_auto_release.get("enabled") and bound_tid in (
                    "",
                    task.id,
                ):
                    self._workflow_auto_release["task_id"] = task.id
                    self._workflow_auto_release["state"] = "releasing"
                    self._workflow_auto_release["error"] = ""
                    self._workflow_auto_release["exported"] = list(exported_records)
                    self._workflow_auto_release["message"] = (
                        "输出作品已同步至 Google 云盘，正在安全释放实例…"
                        if exported_records
                        else "工作流队列已结束，正在安全释放实例…"
                    )
                    self._workflow_auto_release["updated_at"] = time.time()
                    self._pending_workflow_auto_release = True
        elif outcome == "cancelled":
            self._abort_workflow_auto_release(
                task,
                state="skipped",
                message="已取消自动同步释放，已保留当前实例",
                note_level="warning",
            )

    def _pop_next_workflow_locked(self) -> dict | None:
        if not self._workflow_queue:
            return None
        next_item = self._workflow_queue.pop(0)
        next_task: ColabOneTask = next_item["task"]
        next_task.mark_running()
        with next_task.lock:
            next_task.message = ""
        self._active_workflow_task_id = next_task.id
        self._active_workflow_input_ids = set(next_item.get("input_ids") or ())
        if (
            not next_item.get("skip_auto_release", False)
            and self._workflow_auto_release.get("enabled")
        ):
            self._workflow_auto_release["task_id"] = next_task.id
        return next_item

    def snapshot_active_workflow_keep_set(self):
        """Infer model weights needed by the currently executing workflow (if any)."""
        from server.disk_reclaim import (
            ColabOneDiskKeepSet,
            colabone_infer_workflow_keep_set,
        )

        keep = ColabOneDiskKeepSet()
        with self.lock:
            req = self._active_workflow_req
        if req is None:
            return keep
        wf_id = str(getattr(req, "workflow_id", "") or "").strip()
        if not wf_id:
            return keep
        try:
            wf = self.comfy.store.get_workflow(wf_id)
        except Exception:
            return keep
        try:
            keep.update(colabone_infer_workflow_keep_set(self.comfy, wf, req))
        except Exception:
            pass
        return keep

    def _free_vram_for_audio_extract(self) -> None:
        """Stop any loaded LLM and release ComfyUI GPU memory before audio_extract GPU workers."""
        self._stop_engine()
        if callable(
            getattr(self.comfy.tts, "cancel_prefetch_and_release_warm_worker", None)
        ):
            try:
                self.comfy.tts.cancel_prefetch_and_release_warm_worker(
                    "comfyui_audio_extract"
                )
            except Exception:
                pass
        if self.comfy.is_running():
            try:
                self.comfy.free_memory(unload_models=True, release_tts_warm=True)
            except Exception:
                pass
            from server.comfyui import _terminate_process_group

            with self.comfy.lock:
                proc = self.comfy.proc
            try:
                if proc is not None:
                    _terminate_process_group(proc, timeout=5.0)
            finally:
                with self.comfy.lock:
                    if self.comfy.proc is proc:
                        self.comfy.proc = None
                        self.comfy.state = "stopped"
                        self.comfy.error = ""
                        self.comfy._queue_cache = (0, 0)
                        self.comfy._queue_checked_at = -10.0
                        self.comfy._loaded_pack_signature = ""
                        self.comfy._native_active_pack_id = ""

    def snapshot_pending_workflow_keep_set(self):
        """Infer the union of model weights needed by workflows currently waiting in the queue."""
        from server.disk_reclaim import (
            ColabOneDiskKeepSet,
            colabone_infer_workflow_keep_set,
        )

        keep = ColabOneDiskKeepSet()
        with self.lock:
            queued_items = [
                item.get("req")
                for item in self._workflow_queue
                if item.get("req") is not None
            ]
        if not queued_items:
            return keep
        for req in queued_items:
            wf_id = str(getattr(req, "workflow_id", "") or "").strip()
            if not wf_id:
                continue
            try:
                wf = self.comfy.store.get_workflow(wf_id)
            except Exception:
                continue
            try:
                keep.update(colabone_infer_workflow_keep_set(self.comfy, wf, req))
            except Exception:
                continue
        return keep

    def _invalidate_reclaimable_disk_cache(self) -> None:
        inv_fn = getattr(self.comfy, "_invalidate_reclaimable_disk_cache", None)
        if callable(inv_fn):
            try:
                inv_fn()
            except Exception:
                pass

    def reclaim_workflow_disk_caches(
        self,
        required_free_bytes: int,
        *,
        active_keep=None,
        preferred_keep=None,
        task=None,
        usage_path: Path | None = None,
    ) -> dict:
        """On-demand queue-aware global LRU disk reclaim across idle workflow/TTS/Live caches."""
        from server.disk_reclaim import colabone_reclaim_workflow_disk

        return colabone_reclaim_workflow_disk(
            self,
            required_free_bytes,
            active_keep=active_keep,
            preferred_keep=preferred_keep,
            task=task,
            usage_path=usage_path,
        )

    def _wait_for_pending_auto_drive_exports_before_workflow(self, task) -> None:
        """Ensure in-flight background Drive uploads from an earlier host task finish before starting the next host workflow."""
        if not self._has_active_auto_drive_exports():
            return
        task.update(message="正在等待上一任务作品同步至 Google 云盘…")
        task.note("正在等待上一任务作品完成 Google 云盘同步与校验")
        while not self._auto_export_idle.wait(timeout=0.1):
            task.check()
            with self.lock:
                if (
                    self.quiescing
                    or self.resetting
                    or self.stopping.is_set()
                    or self._comfy_stopping
                ):
                    raise ColabOneCancelledError("实例正在停止，已取消工作流执行")
        task.update(message="")

    def _sync_workflow_outputs_to_drive_verified(
        self,
        task,
        outputs: list[dict],
        exported_output_ids: set[str],
        exported_records: list[dict],
        *,
        update_task_status: bool = True,
        raw_token_secret: str = "",
        token_secret: str = "",
    ) -> None:
        """Synchronously export and verify a completed host workflow's outputs to Google Drive with retries.

        Called before transitioning to the next queued workflow so finished outputs are safely
        backed up in Google Drive before subsequent workflows download or evict models.
        If all retries fail, remote output files are preserved intact and an explicit warning is surfaced.
        """
        pending = [
            dict(o)
            for o in outputs
            if isinstance(o, dict)
            and str(o.get("id") or "")
            and str(o.get("id") or "") not in exported_output_ids
        ]
        if not pending:
            return
        if not self._drive_ready_for_auto_export():
            return

        retry_delays = tuple(
            max(0.0, float(d))
            for d in (getattr(self, "_workflow_drive_sync_retry_delays", (0.3, 0.7)) or ())
        )
        max_attempts = 1 + len(retry_delays)

        if task is not None:
            if update_task_status:
                task.update(
                    progress=0.98,
                    message="工作流已完成，正在同步并校验作品至 Google 云盘…",
                    monotonic_progress=True,
                )
            task.note("工作流已完成，正在将输出作品同步并校验写入 Google 云盘")
        try:
            self.touch(hold_seconds=300)
        except Exception:
            pass

        total_outputs = len(pending)
        synced_count = 0
        failed_items: list[tuple[str, str]] = []

        for idx, item in enumerate(pending, 1):
            if (
                (task is not None and task.cancel.is_set())
                or self.stopping.is_set()
                or self.quiescing
                or self.resetting
            ):
                break
            oid = str(item.get("id") or "")
            fname = str(item.get("filename") or oid)
            if task is not None and update_task_status:
                task.update(
                    message=f"正在同步作品至 Google 云盘 ({idx}/{total_outputs}) · {fname}"
                )
            with self.lock:
                self._discard_pending_auto_export_locked(oid)

            last_err = ""
            exported_res: dict | None = None
            for attempt in range(max_attempts):
                if (
                    (task is not None and task.cancel.is_set())
                    or self.stopping.is_set()
                    or self.quiescing
                    or self.resetting
                ):
                    break
                try:
                    exported_res = self.export_comfy_output_to_drive(
                        oid, reuse_exported=True
                    )
                    last_err = ""
                    break
                except Exception as exc:
                    last_err = _scrub_secret_text(
                        str(exc) or type(exc).__name__,
                        raw_token_secret,
                        token_secret,
                    )
                    if attempt + 1 < max_attempts:
                        if task is not None:
                            task.note(
                                f"作品「{fname}」同步至 Google 云盘失败（{last_err}），"
                                f"正在进行第 {attempt + 2}/{max_attempts} 次重试…",
                                "warning",
                            )
                        delay = retry_delays[attempt]
                        if delay > 0:
                            deadline = time.monotonic() + delay
                            while time.monotonic() < deadline:
                                if (
                                    (task is not None and task.cancel.is_set())
                                    or self.stopping.is_set()
                                    or self.quiescing
                                    or self.resetting
                                ):
                                    break
                                time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
            if exported_res is not None:
                synced_count += 1
                exported_output_ids.add(oid)
                exported_records.append(exported_res)
            elif last_err:
                failed_items.append((fname, last_err))

        if failed_items:
            first_err = failed_items[0][1]
            warn_msg = (
                f"有 {len(failed_items)} 件作品同步至 Google 云盘失败（{first_err}），"
                f"已保留在远端实例，请稍后手动导出或检查云盘连接"
            )
            if task is not None:
                with task.lock:
                    task.drive_sync_warning = warn_msg
                task.note(warn_msg, "warning")
        elif synced_count > 0 and task is not None:
            task.note(f"已将 {synced_count} 件输出作品同步并校验写入 Google 云盘")

    def _run_workflow_worker(self, first_item: dict) -> None:
        current: dict | None = first_item
        batch_had_completed_host_task = False
        batch_had_failed_host_task = False
        batch_had_cancelled_host_task = False
        batch_had_non_cancelled_host_task = False
        batch_host_outputs: list[dict] = []
        batch_host_output_ids: set[str] = set()
        batch_exported_output_ids: set[str] = set()
        batch_exported_records: list[dict] = []
        last_host_task: ColabOneTask | None = None
        should_trigger_auto_release = False
        release_task_id = ""
        worker_released = False

        def _release_worker_locked() -> None:
            nonlocal worker_released
            self._workflow_worker_active = False
            self._active_workflow_task_id = ""
            self._active_workflow_req = None
            self._active_workflow_input_ids = set()
            worker_released = True

        def _record_host_outcome(state_value: str) -> None:
            nonlocal batch_had_completed_host_task
            nonlocal batch_had_failed_host_task
            nonlocal batch_had_cancelled_host_task
            nonlocal batch_had_non_cancelled_host_task
            if state_value == "completed":
                batch_had_completed_host_task = True
                batch_had_non_cancelled_host_task = True
            elif state_value == "failed":
                batch_had_failed_host_task = True
                batch_had_non_cancelled_host_task = True
            elif state_value == "cancelled":
                batch_had_cancelled_host_task = True

        try:
            while current is not None:
                task: ColabOneTask = current["task"]
                req: WorkflowRunRequest = current["req"]
                raw_token_secret = str(current.get("raw_token_secret") or "")
                token_secret = str(getattr(req, "hf_token", "") or "")
                skip_auto_release = bool(current.get("skip_auto_release", False))
                if not skip_auto_release:
                    last_host_task = task

                final_state = "failed"
                final_progress: float | None = None
                final_error = ""
                per_task_export_cancelled = False

                try:
                    task.check()
                    with self.lock:
                        self._active_workflow_req = req
                        stopping_now = bool(
                            self.quiescing
                            or self.resetting
                            or self.stopping.is_set()
                            or self._comfy_stopping
                        )
                    if stopping_now:
                        raise ColabOneCancelledError("实例正在停止，已取消工作流执行")
                    if not skip_auto_release:
                        self._wait_for_pending_auto_drive_exports_before_workflow(task)
                    self._stop_live_for_exclusive_gpu("comfyui_run", task=task)
                    try:
                        cur_wf = self.comfy.store.get_workflow(req.workflow_id)
                    except Exception:
                        cur_wf = None
                    if (
                        isinstance(cur_wf, dict)
                        and (cur_wf.get("pipeline") or {}).get("kind") == "audio_extract"
                    ):
                        self._free_vram_for_audio_extract()
                    self.comfy.run_workflow(task, req)
                    task.check()
                    final_state = "completed"
                    final_progress = 1
                except ColabOneCancelledError:
                    final_state = "cancelled"
                except Exception as exc:
                    final_state = "failed"
                    raw_msg = str(exc) or type(exc).__name__
                    scrubbed = _scrub_secret_text(
                        raw_msg, raw_token_secret, token_secret, getattr(req, "minimax_api_key", "")
                    )
                    if len(scrubbed) > 500:
                        final_error = f"{scrubbed[:140]} ... {scrubbed[-355:]}"
                    else:
                        final_error = scrubbed
                finally:
                    with self.lock:
                        if self._active_workflow_req is req:
                            self._active_workflow_req = None

                # Unconditionally harvest outputs for non-guest tasks, even if run_workflow()
                # raised an Exception or ColabOneCancelledError after saving partial outputs.
                if not skip_auto_release:
                    with task.lock:
                        task_outputs = [
                            dict(o)
                            for o in task.outputs
                            if isinstance(o, dict) and o.get("id")
                        ]
                    newly_harvested: list[dict] = []
                    for rec in task_outputs:
                        oid = str(rec.get("id") or "")
                        if oid and oid not in batch_host_output_ids:
                            batch_host_output_ids.add(oid)
                            batch_host_outputs.append(rec)
                            newly_harvested.append(rec)

                    if final_state != "cancelled" and newly_harvested:
                        with self.lock:
                            ar_enabled = bool(self._workflow_auto_release.get("enabled"))
                            has_next_queued = bool(self._workflow_queue)
                        if ar_enabled:
                            try:
                                export_outcome = self._export_outputs_for_auto_release(
                                    task,
                                    newly_harvested,
                                    batch_exported_output_ids,
                                    batch_exported_records,
                                    cancel_task=task,
                                    update_task_status=(final_state == "completed"),
                                )
                            except Exception as exc:
                                scrubbed_exp = _scrub_secret_text(
                                    str(exc) or type(exc).__name__,
                                    raw_token_secret,
                                    token_secret,
                                )
                                self._abort_workflow_auto_release(
                                    task,
                                    state="failed",
                                    error=f"作品导出到 Google 云盘失败（{scrubbed_exp}），已保留当前实例",
                                    note_level="error",
                                )
                                export_outcome = "failed"
                            if export_outcome == "cancelled":
                                per_task_export_cancelled = True
                                if final_state == "completed":
                                    final_state = "cancelled"
                                    final_progress = None
                            elif final_state == "completed" and task.cancel.is_set():
                                per_task_export_cancelled = True
                                final_state = "cancelled"
                                final_progress = None
                        elif has_next_queued and self._drive_ready_for_auto_export():
                            self._sync_workflow_outputs_to_drive_verified(
                                task,
                                newly_harvested,
                                batch_exported_output_ids,
                                batch_exported_records,
                                update_task_status=(final_state == "completed"),
                                raw_token_secret=raw_token_secret,
                                token_secret=token_secret,
                            )
                        else:
                            self._enqueue_auto_drive_exports(
                                [str(o.get("id") or "") for o in newly_harvested]
                            )

                need_batch_finalize = False
                effective_completed = batch_had_completed_host_task or (
                    not skip_auto_release and final_state == "completed"
                )
                effective_non_cancelled = batch_had_non_cancelled_host_task or (
                    not skip_auto_release and final_state in ("completed", "failed")
                )
                effective_cancelled = batch_had_cancelled_host_task or (
                    not skip_auto_release and final_state == "cancelled"
                )

                with self.lock:
                    if (
                        self._comfy_stopping
                        or self.quiescing
                        or self.resetting
                        or self.stopping.is_set()
                    ):
                        self._cancel_workflow_queue_locked()
                        self._clear_disarmed_syncing_locked()
                        if self._is_host_auto_release_active_locked():
                            self._pending_workflow_auto_release = False
                            self._workflow_auto_release["enabled"] = False
                            self._workflow_auto_release["state"] = "skipped"
                            self._workflow_auto_release["error"] = ""
                            self._workflow_auto_release["message"] = (
                                "工作流已取消，已保留当前实例"
                                if final_state == "cancelled"
                                else "ComfyUI 已停止，已保留当前实例"
                            )
                            self._workflow_auto_release["updated_at"] = time.time()
                        if not skip_auto_release:
                            _record_host_outcome(final_state)
                        self._finalize_task_locked(
                            task,
                            final_state=final_state,
                            final_progress=final_progress,
                            final_error=final_error,
                        )
                        _release_worker_locked()
                        current = None
                        break

                    if self._workflow_queue:
                        if (
                            self._workflow_auto_release.get("enabled")
                            and str(self._workflow_auto_release.get("state") or "")
                            == "syncing"
                        ):
                            self._workflow_auto_release["state"] = "armed"
                            self._workflow_auto_release["message"] = ""
                            self._workflow_auto_release["updated_at"] = time.time()
                        else:
                            self._clear_disarmed_syncing_locked()
                        if not skip_auto_release:
                            _record_host_outcome(final_state)
                        self._finalize_task_locked(
                            task,
                            final_state=final_state,
                            final_progress=final_progress,
                            final_error=final_error,
                        )
                        current = self._pop_next_workflow_locked()
                        continue

                    if final_state == "cancelled" and not skip_auto_release:
                        if self._is_host_auto_release_active_locked():
                            self._pending_workflow_auto_release = False
                            self._workflow_auto_release["enabled"] = False
                            self._workflow_auto_release["state"] = "skipped"
                            self._workflow_auto_release["error"] = ""
                            self._workflow_auto_release["message"] = (
                                "工作流已取消，已保留当前实例"
                            )
                            self._workflow_auto_release["updated_at"] = time.time()
                        else:
                            self._clear_disarmed_syncing_locked()
                        _record_host_outcome("cancelled")
                        self._finalize_task_locked(task, final_state="cancelled")
                        _release_worker_locked()
                        current = None
                        break

                    if not effective_non_cancelled:
                        if effective_cancelled and self._workflow_auto_release.get(
                            "enabled"
                        ):
                            self._pending_workflow_auto_release = False
                            self._workflow_auto_release["enabled"] = False
                            self._workflow_auto_release["state"] = "skipped"
                            self._workflow_auto_release["error"] = ""
                            self._workflow_auto_release["message"] = (
                                "工作流已取消，已保留当前实例"
                            )
                            self._workflow_auto_release["updated_at"] = time.time()
                        else:
                            self._clear_disarmed_syncing_locked()
                        if not skip_auto_release:
                            _record_host_outcome(final_state)
                        self._finalize_task_locked(
                            task,
                            final_state=final_state,
                            final_progress=final_progress,
                            final_error=final_error,
                        )
                        _release_worker_locked()
                        current = None
                        break

                    if per_task_export_cancelled:
                        if self._is_host_auto_release_active_locked():
                            self._pending_workflow_auto_release = False
                            self._workflow_auto_release["enabled"] = False
                            self._workflow_auto_release["state"] = "skipped"
                            self._workflow_auto_release["error"] = ""
                            self._workflow_auto_release["exported"] = list(
                                batch_exported_records
                            )
                            self._workflow_auto_release["message"] = (
                                "已取消自动同步释放，已保留当前实例"
                            )
                            self._workflow_auto_release["updated_at"] = time.time()
                        else:
                            self._clear_disarmed_syncing_locked()
                        if not skip_auto_release:
                            _record_host_outcome(final_state)
                        self._finalize_task_locked(
                            task,
                            final_state=final_state,
                            final_progress=final_progress,
                            final_error=final_error,
                        )
                        _release_worker_locked()
                        current = None
                        break

                    if not self._workflow_auto_release.get("enabled"):
                        self._clear_disarmed_syncing_locked()
                        if not skip_auto_release:
                            _record_host_outcome(final_state)
                        self._finalize_task_locked(
                            task,
                            final_state=final_state,
                            final_progress=final_progress,
                            final_error=final_error,
                        )
                        _release_worker_locked()
                        current = None
                        break

                    need_batch_finalize = True

                if need_batch_finalize:
                    note_task = task if not skip_auto_release else last_host_task
                    cancel_watch_task = (
                        task
                        if (final_state == "completed" and not skip_auto_release)
                        else None
                    )
                    try:
                        outcome = self._finalize_workflow_batch_auto_release(
                            note_task,
                            batch_host_outputs,
                            batch_exported_output_ids,
                            batch_exported_records,
                            cancel_task=cancel_watch_task,
                            batch_had_completed_host_task=effective_completed,
                        )
                    except Exception as exc:
                        scrubbed_fin = _scrub_secret_text(
                            str(exc) or type(exc).__name__,
                            raw_token_secret,
                            token_secret,
                        )
                        self._abort_workflow_auto_release(
                            note_task,
                            state="failed",
                            error=f"自动同步释放收尾异常（{scrubbed_fin}），已保留当前实例",
                            note_level="error",
                        )
                        outcome = "failed"

                    if outcome == "cancelled" and cancel_watch_task is not None:
                        final_state = "cancelled"
                        final_progress = None

                    with self.lock:
                        if (
                            self._comfy_stopping
                            or self.quiescing
                            or self.resetting
                            or self.stopping.is_set()
                        ):
                            self._cancel_workflow_queue_locked()
                            self._clear_disarmed_syncing_locked()
                            if self._is_host_auto_release_active_locked():
                                self._pending_workflow_auto_release = False
                                self._workflow_auto_release["enabled"] = False
                                self._workflow_auto_release["state"] = "skipped"
                                self._workflow_auto_release["error"] = ""
                                self._workflow_auto_release["exported"] = list(
                                    batch_exported_records
                                )
                                self._workflow_auto_release["message"] = (
                                    "已取消自动同步释放，已保留当前实例"
                                )
                                self._workflow_auto_release["updated_at"] = time.time()
                            if not skip_auto_release:
                                _record_host_outcome(final_state)
                            self._finalize_task_locked(
                                task,
                                final_state=final_state,
                                final_progress=final_progress,
                                final_error=final_error,
                            )
                            _release_worker_locked()
                            current = None
                            break

                        if self._workflow_queue:
                            if self._workflow_auto_release.get("enabled"):
                                self._workflow_auto_release["state"] = "armed"
                                self._workflow_auto_release["exported"] = list(
                                    batch_exported_records
                                )
                                self._workflow_auto_release["message"] = ""
                                self._workflow_auto_release["updated_at"] = time.time()
                            else:
                                self._clear_disarmed_syncing_locked()
                            if not skip_auto_release:
                                _record_host_outcome(final_state)
                            self._finalize_task_locked(
                                task,
                                final_state=final_state,
                                final_progress=final_progress,
                                final_error=final_error,
                            )
                            current = self._pop_next_workflow_locked()
                            continue

                        if outcome == "cancelled" or (
                            cancel_watch_task is not None
                            and cancel_watch_task.cancel.is_set()
                        ):
                            if cancel_watch_task is not None:
                                final_state = "cancelled"
                                final_progress = None
                            self._pending_workflow_auto_release = False
                            self._workflow_auto_release["enabled"] = False
                            self._workflow_auto_release["state"] = "skipped"
                            self._workflow_auto_release["error"] = ""
                            self._workflow_auto_release["exported"] = list(
                                batch_exported_records
                            )
                            self._workflow_auto_release["message"] = (
                                "已取消自动同步释放，已保留当前实例"
                            )
                            self._workflow_auto_release["updated_at"] = time.time()
                            if note_task is not None:
                                note_task.note(
                                    "已取消自动同步释放，已保留当前实例", "warning"
                                )
                            if not skip_auto_release:
                                _record_host_outcome(final_state)
                            self._finalize_task_locked(
                                task,
                                final_state=final_state,
                                final_progress=final_progress,
                                final_error=final_error,
                            )
                            _release_worker_locked()
                            current = None
                            break

                        if outcome == "ready" and self._workflow_auto_release.get(
                            "enabled"
                        ):
                            release_task_id = (
                                last_host_task.id
                                if last_host_task is not None
                                else task.id
                            )
                            has_exported = bool(batch_exported_records)
                            self._workflow_auto_release["task_id"] = release_task_id
                            self._workflow_auto_release["state"] = "releasing"
                            self._workflow_auto_release["error"] = ""
                            self._workflow_auto_release["exported"] = list(
                                batch_exported_records
                            )
                            self._workflow_auto_release["message"] = (
                                "输出作品已同步至 Google 云盘，正在安全释放实例…"
                                if has_exported
                                else "工作流队列已结束，正在安全释放实例…"
                            )
                            self._workflow_auto_release["updated_at"] = time.time()
                            self._pending_workflow_auto_release = True
                            should_trigger_auto_release = True
                            if note_task is not None:
                                if final_state == "completed" and note_task is task:
                                    task.update(
                                        progress=0.99,
                                        message=(
                                            "输出作品已同步至 Google 云盘，即将自动释放实例…"
                                            if has_exported
                                            else "工作流队列已结束，即将自动释放实例…"
                                        ),
                                        monotonic_progress=True,
                                    )
                                note_task.note(
                                    "全部输出作品已同步并导出至 Google 云盘，即将自动安全释放 GPU 实例"
                                    if has_exported
                                    else "工作流队列已结束，即将自动安全释放 GPU 实例"
                                )
                        elif outcome == "ready" and not self._workflow_auto_release.get(
                            "enabled"
                        ):
                            self._pending_workflow_auto_release = False
                            if (
                                str(self._workflow_auto_release.get("state") or "")
                                != "failed"
                            ):
                                has_exported = bool(batch_exported_records)
                                self._workflow_auto_release["state"] = "idle"
                                self._workflow_auto_release["task_id"] = ""
                                self._workflow_auto_release["error"] = ""
                                self._workflow_auto_release["exported"] = list(
                                    batch_exported_records
                                )
                                self._workflow_auto_release["message"] = (
                                    "输出作品已同步至 Google 云盘，已按设置取消自动释放"
                                    if has_exported
                                    else "已按设置取消自动释放，当前实例已保留"
                                )
                                self._workflow_auto_release["updated_at"] = time.time()
                        else:
                            self._clear_disarmed_syncing_locked()

                        if not skip_auto_release:
                            _record_host_outcome(final_state)
                        self._finalize_task_locked(
                            task,
                            final_state=final_state,
                            final_progress=final_progress,
                            final_error=final_error,
                        )
                        _release_worker_locked()
                        current = None
                        break
        finally:
            if not worker_released:
                with self.lock:
                    if current is not None:
                        cur_task = current.get("task")
                        if cur_task is not None:
                            with cur_task.lock:
                                still_active = cur_task.state in ("running", "queued")
                            if still_active:
                                self._finalize_task_locked(
                                    cur_task,
                                    final_state="failed",
                                    final_error="工作流队列执行异常，任务已中止",
                                )
                    self._clear_disarmed_syncing_locked()
                    if self._workflow_queue:
                        if (
                            self._comfy_stopping
                            or self.quiescing
                            or self.resetting
                            or self.stopping.is_set()
                        ):
                            self._cancel_workflow_queue_locked()
                            _release_worker_locked()
                        else:
                            replacement_item = self._pop_next_workflow_locked()
                            if replacement_item is not None:
                                self._workflow_worker_active = True
                                try:
                                    threading.Thread(
                                        target=self._run_workflow_worker,
                                        args=(replacement_item,),
                                        daemon=True,
                                    ).start()
                                except Exception:
                                    rep_task = replacement_item.get("task")
                                    if rep_task is not None:
                                        self._finalize_task_locked(
                                            rep_task,
                                            final_state="failed",
                                            final_error="无法重启工作流队列执行线程",
                                        )
                                    self._cancel_workflow_queue_locked()
                                    _release_worker_locked()
                            else:
                                _release_worker_locked()
                    elif self._workflow_worker_active:
                        _release_worker_locked()

        if should_trigger_auto_release:
            threading.Thread(
                target=self._execute_pending_workflow_auto_release,
                args=(release_task_id,),
                daemon=True,
            ).start()

    def _trigger_remote_unassign(self) -> bool:
        with self._unassign_lock:
            if self._unassigned:
                return True
            addr = os.environ.get("TBE_RUNTIME_ADDR", "")
            if not addr:
                self.colabone_log_release("unassign_unavailable")
                return False
            for attempt in range(3):
                try:
                    self.colabone_log_release("unassign_attempt", attempt=attempt + 1)
                    self._http_session().post(
                        f"http://{addr}/unassign", data=b"", timeout=10
                    ).raise_for_status()
                    self._unassigned = True
                    self.colabone_log_release("unassign_succeeded", attempt=attempt + 1)
                    return True
                except requests.RequestException as exc:
                    self.colabone_log_release("unassign_failed", attempt=attempt + 1, error_type=type(exc).__name__)
                    if attempt < 2 and not self.stopping.is_set():
                        time.sleep(1.0)
            return False

    def _execute_pending_workflow_auto_release(self, task_id: str) -> None:
        grace = max(0.0, float(self._workflow_auto_release_grace_seconds))
        deadline = time.monotonic() + grace
        while time.monotonic() < deadline:
            if self.stopping.is_set():
                return
            with self.lock:
                if (
                    not self._pending_workflow_auto_release
                    or not self._workflow_auto_release.get("enabled")
                ):
                    return
            time.sleep(min(0.1, max(0.0, deadline - time.monotonic())))

        self._refresh_comfy_queue_if_needed()
        with self.lock:
            if (
                self.stopping.is_set()
                or not self._pending_workflow_auto_release
                or not self._workflow_auto_release.get("enabled")
                or self._workflow_auto_release.get("task_id") not in ("", task_id)
            ):
                return
            if self.busy():
                self._pending_workflow_auto_release = False
                self._workflow_auto_release["enabled"] = False
                self._workflow_auto_release["state"] = "skipped"
                self._workflow_auto_release["message"] = (
                    "检测到新任务正在运行，已取消自动释放实例"
                )
                self._workflow_auto_release["updated_at"] = time.time()
                return
            if self._live_has_active_clients() or self.live.is_running():
                self._pending_workflow_auto_release = False
                self._workflow_auto_release["enabled"] = False
                self._workflow_auto_release["state"] = "skipped"
                self._workflow_auto_release["message"] = (
                    "检测到实时演播正在运行，已取消自动释放实例"
                )
                self._workflow_auto_release["updated_at"] = time.time()
                return
            self._pending_workflow_auto_release = False
            self.auto_releasing = True
            self.quiescing = True
            self.release_reason = "workflow_sync"
            self.release_triggered_at = time.time()
            self.colabone_log_release("triggered")

        if not self.release_prepared:
            try:
                self.prepare_release(auto=True)
            except Exception:
                try:
                    with self.sync_lock:
                        self.drive.unmount()
                except Exception:
                    pass
        has_remote_addr = bool(os.environ.get("TBE_RUNTIME_ADDR", ""))
        unassigned = self._trigger_remote_unassign()
        with self.lock:
            has_exported = bool(self._workflow_auto_release.get("exported"))
            self._workflow_auto_release["enabled"] = False
            if has_remote_addr and not unassigned:
                self._workflow_auto_release["state"] = "releasing"
                self._workflow_auto_release["message"] = (
                    "输出作品已同步至 Google 云盘，正在重试释放实例…"
                    if has_exported
                    else "工作流队列已结束，正在重试释放实例…"
                )
            else:
                self._workflow_auto_release["state"] = "released"
                self._workflow_auto_release["message"] = (
                    "输出作品已同步至 Google 云盘，实例已完成自动释放"
                    if has_exported
                    else "工作流队列已结束，实例已完成自动释放"
                )
            self._workflow_auto_release["updated_at"] = time.time()

    def _enqueue_workflow_locked(
        self,
        *,
        req: WorkflowRunRequest,
        raw_token_secret: str,
        skip_auto_release: bool,
        want_auto_release: bool,
        workflow_name: str,
        summary: str,
        input_ids: tuple[str, ...],
    ) -> dict:
        if len(self._workflow_queue) >= COLABONE_WORKFLOW_QUEUE_MAX_PENDING:
            raise ColabOneConflictError(
                f"工作流等待队列已满（最多 {COLABONE_WORKFLOW_QUEUE_MAX_PENDING} 项），请等待部分任务完成或移出后再提交"
            )
        if not skip_auto_release and want_auto_release:
            if not self.drive.available():
                raise ValueError(
                    "当前实例尚未连接 Google 云盘，请先完成云盘授权与挂载"
                )
            cur_ar_state = str(self._workflow_auto_release.get("state") or "idle")
            was_enabled = bool(self._workflow_auto_release.get("enabled"))
            self._pending_workflow_auto_release = False
            self._workflow_auto_release["enabled"] = True
            if not was_enabled and cur_ar_state not in (
                "syncing",
                "releasing",
                "released",
            ):
                self._workflow_auto_release["state"] = "armed"
                self._workflow_auto_release["error"] = ""
                self._workflow_auto_release["message"] = ""
                self._workflow_auto_release["exported"] = []
            elif cur_ar_state in ("idle", "failed", "skipped"):
                self._workflow_auto_release["state"] = "armed"
                self._workflow_auto_release["error"] = ""
                self._workflow_auto_release["message"] = ""
            self._workflow_auto_release["updated_at"] = time.time()

        self._evict_finished_tasks_locked()
        task = ColabOneTask(
            "comfyui_run",
            req.workflow_id,
            initial_state="queued",
            workflow_name=workflow_name,
            summary=summary,
            guest_share=skip_auto_release,
        )
        task.skip_auto_release = skip_auto_release
        task.message = "排队等待执行"
        self.tasks[task.id] = task
        self._workflow_queue.append(
            {
                "task": task,
                "req": req,
                "raw_token_secret": raw_token_secret,
                "skip_auto_release": skip_auto_release,
                "input_ids": input_ids,
            }
        )
        self.last_active = time.time()
        return task.snapshot(queue_position=len(self._workflow_queue))

    def run_fashion_model_generation(
        self, payload: dict, *, cancel_event: threading.Event | None = None,
    ) -> dict:
        """Reserve the shared GPU and expose synchronous generation as a cancellable task."""
        task_id = payload.get("task_id")
        if task_id is not None and (
            not isinstance(task_id, str) or not _WORKFLOW_TASK_ID_RE.fullmatch(task_id)
        ):
            raise ValueError("模特生成任务编号格式不合法")
        self._refresh_comfy_queue_if_needed()
        with self.lock:
            if task_id is not None and task_id in self.tasks:
                raise ColabOneConflictError("模特生成任务编号已存在")
            if self.quiescing or self.stopping.is_set() or self._comfy_stopping:
                raise ColabOneConflictError("实例或 ComfyUI 引擎正在停止")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if self.busy():
                raise ColabOneConflictError("请等待当前任务完成，或先停止它")
        self._stop_live_for_exclusive_gpu("comfyui_fashion_model_gen")
        with self._comfy_lifecycle_lock:
            self._refresh_comfy_queue_if_needed()
            with self.lock:
                if task_id is not None and task_id in self.tasks:
                    raise ColabOneConflictError("模特生成任务编号已存在")
                if self.quiescing or self.stopping.is_set() or self._comfy_stopping:
                    raise ColabOneConflictError("实例或 ComfyUI 引擎正在停止")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                if self.busy():
                    raise ColabOneConflictError("请等待当前任务完成，或先停止它")
                task = ColabOneTask(
                    "comfyui_fashion_model_gen", str(payload.get("engine") or "colab_qwen21"),
                    workflow_name="AI 模特生成",
                    guest_share=task_id is not None,
                )
                if task_id is not None:
                    task.id = task_id
                if cancel_event is not None:
                    task.cancel = cancel_event
                task.check()
                self._evict_finished_tasks_locked()
                self.tasks[task.id] = task
                self.last_active = time.time()

        final_state, final_error = "failed", ""
        bind_fn = getattr(cancel_event, "bind_task", None)
        if callable(bind_fn):
            bind_fn(task)
        try:
            self.comfy.tts.cancel_prefetch_and_release_warm_worker("comfyui_fashion_model_gen")
            result = self.comfy.fashion_model_gen.generate(payload, task=task)
            task.check()
            final_state = "completed"
            return {**result, "task_id": task.id}
        except ColabOneCancelledError:
            final_state = "cancelled"
            raise
        except Exception as exc:
            final_error = _scrub_secret_text(str(exc) or type(exc).__name__, payload.get("hf_token", ""))[:500]
            if isinstance(exc, ValueError):
                raise ValueError(final_error) from None
            raise RuntimeError(final_error) from None
        finally:
            with self.lock:
                self._finalize_task_locked(
                    task, final_state=final_state,
                    final_progress=1.0 if final_state == "completed" else None,
                    final_error=final_error,
                )

    def run_anime_gpu_action(
        self, action: str, payload: dict, *, cancel_event: threading.Event | None = None,
    ) -> dict:
        """Reserve the shared GPU and run an interactive 2D anime cast/keyframe/edit GPU action."""
        action_key = str(action or "").strip().lower()
        labels = {
            "cast_generate": "2D 动漫定妆照生成",
            "keyframe_generate": "2D 分镜关键帧生成",
            "keyframe_edit": "2D 分镜局部精修",
        }
        if action_key not in labels:
            raise ValueError(f"不支持的动漫远端动作：{action_key}")
        task_id = payload.get("task_id")
        if task_id is not None and (
            not isinstance(task_id, str) or not _WORKFLOW_TASK_ID_RE.fullmatch(task_id)
        ):
            raise ValueError("动漫生成任务编号格式不合法")
        self._refresh_comfy_queue_if_needed()
        with self.lock:
            if task_id is not None and task_id in self.tasks:
                raise ColabOneConflictError("动漫生成任务编号已存在")
            if self.quiescing or self.stopping.is_set() or self._comfy_stopping:
                raise ColabOneConflictError("实例或 ComfyUI 引擎正在停止")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if self.busy():
                raise ColabOneConflictError("请等待当前任务完成，或先停止它")
        self._stop_live_for_exclusive_gpu("comfyui_anime_gen")
        with self._comfy_lifecycle_lock:
            self._refresh_comfy_queue_if_needed()
            with self.lock:
                if task_id is not None and task_id in self.tasks:
                    raise ColabOneConflictError("动漫生成任务编号已存在")
                if self.quiescing or self.stopping.is_set() or self._comfy_stopping:
                    raise ColabOneConflictError("实例或 ComfyUI 引擎正在停止")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                if self.busy():
                    raise ColabOneConflictError("请等待当前任务完成，或先停止它")
                task = ColabOneTask(
                    "comfyui_anime_gen",
                    action_key,
                    workflow_name=labels[action_key],
                    guest_share=task_id is not None,
                )
                if task_id is not None:
                    task.id = task_id
                if cancel_event is not None:
                    task.cancel = cancel_event
                task.check()
                self._evict_finished_tasks_locked()
                self.tasks[task.id] = task
                self.last_active = time.time()

        final_state, final_error = "failed", ""
        bind_fn = getattr(cancel_event, "bind_task", None)
        if callable(bind_fn):
            bind_fn(task)
        try:
            self.comfy.tts.cancel_prefetch_and_release_warm_worker("comfyui_anime_gen")
            if action_key == "cast_generate":
                result = self.comfy.anime_drama.generate_cast_views(task, payload)
            elif action_key == "keyframe_generate":
                result = self.comfy.anime_drama.generate_shot_keyframe(task, payload)
            else:
                result = self.comfy.anime_drama.edit_shot_keyframe(task, payload)
            task.check()
            final_state = "completed"
            return {**result, "task_id": task.id}
        except ColabOneCancelledError:
            final_state = "cancelled"
            raise
        except Exception as exc:
            final_error = _scrub_secret_text(str(exc) or type(exc).__name__, payload.get("hf_token", ""))[:500]
            if isinstance(exc, ValueError):
                raise ValueError(final_error) from None
            raise RuntimeError(final_error) from None
        finally:
            with self.lock:
                self._finalize_task_locked(
                    task,
                    final_state=final_state,
                    final_progress=1.0 if final_state == "completed" else None,
                    final_error=final_error,
                )

    def get_anime_cache_status(self) -> dict:
        self.touch()
        return self.comfy.anime_drama.inspect_model_cache()

    def clear_anime_cache(self, payload: dict | None = None) -> dict:
        self.touch()
        with self.lock:
            if self.busy():
                raise ColabOneConflictError("任务运行期间无法清理远端模型缓存，请等待当前任务完成")
        body = payload if isinstance(payload, dict) else {}
        groups = body.get("groups") or body.get("engine_groups") or []
        if not isinstance(groups, list):
            raise ValueError("groups 必须为引擎组名称列表")
        return self.comfy.anime_drama.clear_model_cache([str(g) for g in groups])

    def audio_extract_upload_init(self, payload: dict) -> dict:
        from common.comfyui import ColabOneAudioExtractUploadInitRequest

        self.touch()
        req = ColabOneAudioExtractUploadInitRequest.model_validate(payload or {})
        return self.comfy.audio_extract.init_chunk_upload(req)

    def audio_extract_upload_chunk(self, payload: dict) -> dict:
        from common.comfyui import ColabOneAudioExtractUploadChunkRequest

        self.touch()
        req = ColabOneAudioExtractUploadChunkRequest.model_validate(payload or {})
        return self.comfy.audio_extract.append_chunk_upload(req)

    def audio_extract_upload_finish(self, payload: dict) -> dict:
        from common.comfyui import ColabOneAudioExtractUploadFinishRequest

        self.touch()
        req = ColabOneAudioExtractUploadFinishRequest.model_validate(payload or {})
        return self.comfy.audio_extract.finish_chunk_upload(req)

    def run_audio_extract_action(
        self, action: str, payload: dict, *, cancel_event: threading.Event | None = None,
    ) -> dict:
        """Run an interactive audio extraction probe (keyframes + face cards) or SAM 3 mask preview."""
        from common.comfyui import (
            ColabOneAudioExtractProbeRequest,
            ColabOneAudioExtractSam3PreviewRequest,
        )

        action_key = str(action or "").strip().lower()
        labels = {
            "probe": "媒体解析与人物头像检测",
            "sam3_preview": "Meta SAM 3 视频帧掩码预览",
        }
        if action_key not in labels:
            raise ValueError(f"不支持的声音提取远端动作：{action_key}")
        body = dict(payload or {})
        raw_tid = body.get("task_id")
        task_id: str | None = None
        if raw_tid is not None and str(raw_tid).strip() != "":
            if not isinstance(raw_tid, str) or not _WORKFLOW_TASK_ID_RE.fullmatch(raw_tid):
                raise ValueError("声音提取任务编号格式不合法")
            task_id = raw_tid
        self._refresh_comfy_queue_if_needed()
        with self.lock:
            if task_id is not None and task_id in self.tasks:
                raise ColabOneConflictError("声音提取任务编号已存在")
            if self.quiescing or self.stopping.is_set() or self._comfy_stopping:
                raise ColabOneConflictError("实例或 ComfyUI 引擎正在停止")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if action_key == "sam3_preview" and self.busy():
                raise ColabOneConflictError("请等待当前任务完成，或先停止它")
        if action_key == "sam3_preview":
            self._stop_live_for_exclusive_gpu("comfyui_audio_extract")
        with self._comfy_lifecycle_lock:
            self._refresh_comfy_queue_if_needed()
            with self.lock:
                if task_id is not None and task_id in self.tasks:
                    raise ColabOneConflictError("声音提取任务编号已存在")
                if self.quiescing or self.stopping.is_set() or self._comfy_stopping:
                    raise ColabOneConflictError("实例或 ComfyUI 引擎正在停止")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                if action_key == "sam3_preview" and self.busy():
                    raise ColabOneConflictError("请等待当前任务完成，或先停止它")
                task = ColabOneTask(
                    "comfyui_audio_extract",
                    action_key,
                    workflow_name=labels[action_key],
                    guest_share=task_id is not None,
                )
                if task_id is not None:
                    task.id = task_id
                if cancel_event is not None:
                    task.cancel = cancel_event
                task.check()
                self._evict_finished_tasks_locked()
                self.tasks[task.id] = task
                self.last_active = time.time()

        final_state, final_error = "failed", ""
        if action_key == "sam3_preview":
            with task.lock:
                task.cancel_hook = lambda: self.comfy.audio_extract.env_mgr.cancel_task_workers(task.id)
        bind_fn = getattr(cancel_event, "bind_task", None)
        if callable(bind_fn):
            bind_fn(task)
        try:
            if action_key == "sam3_preview":
                self._free_vram_for_audio_extract()
                req_sam = ColabOneAudioExtractSam3PreviewRequest.model_validate(body)
                if not req_sam.task_id:
                    req_sam = req_sam.model_copy(update={"task_id": task.id})
                result = self.comfy.audio_extract.preview_sam3_mask(
                    req_sam,
                    is_cancelled=lambda: task.cancel.is_set(),
                    on_progress=lambda p, m: task.update(progress=max(0.0, min(0.99, p / 100.0)), message=m),
                )
            else:
                req_probe = ColabOneAudioExtractProbeRequest.model_validate(body)
                result = self.comfy.audio_extract.probe_media(req_probe)
            task.check()
            final_state = "completed"
            return {**result, "task_id": task.id}
        except ColabOneCancelledError:
            final_state = "cancelled"
            raise
        except Exception as exc:
            final_error = _scrub_secret_text(str(exc) or type(exc).__name__, body.get("hf_token", ""))[:500]
            if isinstance(exc, ValueError):
                raise ValueError(final_error) from None
            raise RuntimeError(final_error) from None
        finally:
            with task.lock:
                task.cancel_hook = None
            with self.lock:
                self._finalize_task_locked(
                    task,
                    final_state=final_state,
                    final_progress=1.0 if final_state == "completed" else None,
                    final_error=final_error,
                )

    def get_audio_extract_cache_status(self) -> dict:
        self.touch()
        return self.comfy.audio_extract.inspect_model_cache()

    def clear_audio_extract_cache(self, payload: dict | None = None) -> dict:
        self.touch()
        with self.lock:
            if self.busy():
                raise ColabOneConflictError("任务运行期间无法清理远端声音提取模型缓存，请等待当前任务完成")
        body = payload if isinstance(payload, dict) else {}
        groups = body.get("groups") or []
        if not isinstance(groups, list):
            raise ValueError("groups 必须为缓存组名称列表")
        return self.comfy.audio_extract.clear_model_cache([str(g) for g in groups])

    def run_comfyui_workflow(self, request_data: dict | WorkflowRunRequest):
        raw_token_secret = (
            request_data.get("hf_token", "")
            if isinstance(request_data, dict)
            and isinstance(request_data.get("hf_token"), str)
            else ""
        )
        try:
            req = (
                request_data
                if isinstance(request_data, WorkflowRunRequest)
                else WorkflowRunRequest.model_validate(request_data)
            )
        except Exception as exc:
            raw_msg = str(exc) or type(exc).__name__
            key = request_data.get("minimax_api_key") if isinstance(request_data, dict) else ""
            scrubbed = _scrub_secret_text(raw_msg, raw_token_secret, key)
            if scrubbed != raw_msg:
                raise ValueError(scrubbed) from None
            raise
        skip_auto_release = bool(getattr(req, "skip_auto_release", False))
        want_auto_release = (
            False
            if skip_auto_release
            else bool(getattr(req, "auto_release_after_sync", False))
        )
        input_ids = tuple(
            sorted(
                {
                    str(asset_id).strip()
                    for asset_id in (req.inputs or {}).values()
                    if isinstance(asset_id, str) and asset_id.strip()
                }
            )
        )

        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if self._comfy_stopping:
                raise ColabOneConflictError("ComfyUI 引擎正在停止，请稍后再试")
            if skip_auto_release and self._is_host_auto_release_active_locked():
                raise ColabOneConflictError(
                    "宿主机已开启任务完成后自动释放算力，暂不可新入队"
                )
            if self._has_non_workflow_blocker_locked():
                raise ColabOneConflictError("请等待当前任务完成，或先停止它")

        wf = self._lookup_comfy_workflow(req.workflow_id)
        if (wf.get("pipeline") or {}).get("kind") == "anime_drama":
            input_ids = tuple(sorted(set(input_ids) | colabone_anime_storyboard_input_ids(req)))
        elif (wf.get("pipeline") or {}).get("kind") == "short_drama":
            _, media_ids = colabone_short_drama_request(req)
            input_ids = tuple(sorted(set(input_ids) | media_ids))
        workflow_name = str(wf.get("name") or req.workflow_id).strip()[:160]
        summary = _build_workflow_task_summary(wf, req)

        def _verify_and_touch_inputs() -> None:
            for asset_id in input_ids:
                self.comfy.store.input_file(asset_id)
            touch_fn = getattr(self.comfy.store, "touch_inputs", None)
            if callable(touch_fn) and input_ids:
                touch_fn(input_ids)

        store_lock = getattr(self.comfy.store, "lock", None)

        # Fast-path enqueue if a workflow worker is already active (avoid blocking on _comfy_lifecycle_lock).
        with store_lock if store_lock is not None else nullcontext():
            wf = self._lookup_comfy_workflow(req.workflow_id)
            workflow_name = str(wf.get("name") or req.workflow_id).strip()[:160]
            summary = _build_workflow_task_summary(wf, req)
            _verify_and_touch_inputs()
            with self.lock:
                if self.quiescing or self.stopping.is_set():
                    raise ColabOneConflictError("实例正在准备释放")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                if self._comfy_stopping:
                    raise ColabOneConflictError("ComfyUI 引擎正在停止，请稍后再试")
                if skip_auto_release and self._is_host_auto_release_active_locked():
                    raise ColabOneConflictError(
                        "宿主机已开启任务完成后自动释放算力，暂不可新入队"
                    )
                if self._has_non_workflow_blocker_locked():
                    raise ColabOneConflictError("请等待当前任务完成，或先停止它")
                if self._workflow_worker_active:
                    return self._enqueue_workflow_locked(
                        req=req,
                        raw_token_secret=raw_token_secret,
                        skip_auto_release=skip_auto_release,
                        want_auto_release=want_auto_release,
                        workflow_name=workflow_name,
                        summary=summary,
                        input_ids=input_ids,
                    )

        self._refresh_comfy_queue_if_needed()
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if self._comfy_stopping:
                raise ColabOneConflictError("ComfyUI 引擎正在停止，请稍后再试")
            if skip_auto_release and self._is_host_auto_release_active_locked():
                raise ColabOneConflictError(
                    "宿主机已开启任务完成后自动释放算力，暂不可新入队"
                )
            if (
                self._has_non_workflow_blocker_locked()
                or self._has_canvas_queue_busy_locked()
            ):
                raise ColabOneConflictError("请等待当前任务完成，或先停止它")

        self._stop_live_for_exclusive_gpu("comfyui_run")
        with self._comfy_lifecycle_lock:
            if callable(
                getattr(self.comfy.tts, "cancel_prefetch_and_release_warm_worker", None)
            ):
                self.comfy.tts.cancel_prefetch_and_release_warm_worker("comfyui_run")
            self._refresh_comfy_queue_if_needed()
            with store_lock if store_lock is not None else nullcontext():
                wf = self._lookup_comfy_workflow(req.workflow_id)
                workflow_name = str(wf.get("name") or req.workflow_id).strip()[:160]
                summary = _build_workflow_task_summary(wf, req)
                _verify_and_touch_inputs()
                with self.lock:
                    if self.quiescing or self.stopping.is_set():
                        raise ColabOneConflictError("实例正在准备释放")
                    if self.resetting:
                        raise ColabOneConflictError("实例正在重置，请稍候")
                    if self._comfy_stopping:
                        raise ColabOneConflictError("ComfyUI 引擎正在停止，请稍后再试")
                    if skip_auto_release and self._is_host_auto_release_active_locked():
                        raise ColabOneConflictError(
                            "宿主机已开启任务完成后自动释放算力，暂不可新入队"
                        )
                    if self._has_non_workflow_blocker_locked():
                        raise ColabOneConflictError("请等待当前任务完成，或先停止它")
                    if self._workflow_worker_active:
                        return self._enqueue_workflow_locked(
                            req=req,
                            raw_token_secret=raw_token_secret,
                            skip_auto_release=skip_auto_release,
                            want_auto_release=want_auto_release,
                            workflow_name=workflow_name,
                            summary=summary,
                            input_ids=input_ids,
                        )
                    if self._has_canvas_queue_busy_locked():
                        raise ColabOneConflictError("请等待当前任务完成，或先停止它")

                    prev_auto_release = copy.deepcopy(self._workflow_auto_release)
                    prev_pending_auto_release = self._pending_workflow_auto_release
                    if not skip_auto_release:
                        if prev_pending_auto_release:
                            self._pending_workflow_auto_release = False
                        arm_requested = want_auto_release or bool(
                            self._workflow_auto_release.get("enabled")
                        )
                        if arm_requested:
                            if not self.drive.available():
                                if prev_pending_auto_release and not want_auto_release:
                                    self._workflow_auto_release["enabled"] = False
                                    self._workflow_auto_release["state"] = "idle"
                                    self._workflow_auto_release["task_id"] = ""
                                    self._workflow_auto_release["error"] = ""
                                    self._workflow_auto_release["message"] = ""
                                    self._workflow_auto_release["exported"] = []
                                    self._workflow_auto_release["updated_at"] = (
                                        time.time()
                                    )
                                else:
                                    self._pending_workflow_auto_release = (
                                        prev_pending_auto_release
                                    )
                                    raise ValueError(
                                        "当前实例尚未连接 Google 云盘，请先完成云盘授权与挂载"
                                    )
                            else:
                                self._pending_workflow_auto_release = False
                                self._workflow_auto_release["enabled"] = True
                                self._workflow_auto_release["state"] = "armed"
                                self._workflow_auto_release["task_id"] = ""
                                self._workflow_auto_release["error"] = ""
                                self._workflow_auto_release["message"] = ""
                                self._workflow_auto_release["exported"] = []
                                self._workflow_auto_release["updated_at"] = time.time()
                        elif str(self._workflow_auto_release.get("state") or "") in (
                            "failed",
                            "skipped",
                            "releasing",
                            "syncing",
                        ):
                            self._pending_workflow_auto_release = False
                            self._workflow_auto_release["state"] = "idle"
                            self._workflow_auto_release["task_id"] = ""
                            self._workflow_auto_release["error"] = ""
                            self._workflow_auto_release["message"] = ""
                            self._workflow_auto_release["exported"] = []
                            self._workflow_auto_release["updated_at"] = time.time()

                    self._evict_finished_tasks_locked()
                    task = ColabOneTask(
                        "comfyui_run",
                        req.workflow_id,
                        initial_state="running",
                        workflow_name=workflow_name,
                        summary=summary,
                        guest_share=skip_auto_release,
                    )
                    task.skip_auto_release = skip_auto_release
                    if (
                        not skip_auto_release
                        and self._workflow_auto_release.get("enabled")
                    ):
                        self._workflow_auto_release["task_id"] = task.id
                    self.tasks[task.id] = task
                    self._workflow_worker_active = True
                    self._active_workflow_task_id = task.id
                    self._active_workflow_input_ids = set(input_ids)
                    self.last_active = time.time()
                    first_item = {
                        "task": task,
                        "req": req,
                        "raw_token_secret": raw_token_secret,
                        "skip_auto_release": skip_auto_release,
                        "input_ids": input_ids,
                    }
                    try:
                        threading.Thread(
                            target=self._run_workflow_worker,
                            args=(first_item,),
                            daemon=True,
                        ).start()
                    except Exception:
                        self.tasks.pop(task.id, None)
                        self._workflow_worker_active = False
                        self._active_workflow_task_id = ""
                        self._active_workflow_input_ids = set()
                        if not skip_auto_release:
                            self._workflow_auto_release = prev_auto_release
                            self._pending_workflow_auto_release = (
                                prev_pending_auto_release
                            )
                        raise
                    return task.snapshot()

    def preview_comfyui_tts(
        self, request_data: dict | ComfyTtsPreviewRequest
    ) -> dict:
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")

        raw_token_secret = (
            request_data.get("hf_token", "")
            if isinstance(request_data, dict)
            and isinstance(request_data.get("hf_token"), str)
            else ""
        )
        token_secret = ""
        try:
            req = (
                request_data
                if isinstance(request_data, ComfyTtsPreviewRequest)
                else ComfyTtsPreviewRequest.model_validate(request_data)
            )
            token_secret = getattr(req, "hf_token", "") or ""
            resolved = self.comfy._resolve_preview_inputs(req)
        except Exception as exc:
            raw_msg = str(exc) or type(exc).__name__
            scrubbed = _scrub_secret_text(raw_msg, raw_token_secret, token_secret)
            if scrubbed != raw_msg:
                raise ValueError(scrubbed) from None
            raise

        def _finalize_cache_hit(cached_item: dict) -> dict:
            with self.lock:
                if self.quiescing or self.stopping.is_set():
                    raise ColabOneConflictError("实例正在准备释放")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                self.touch()
            if int(cached_item.get("size") or 0) > 512 * 1024:
                trimmed = dict(cached_item)
                trimmed.pop("data", None)
                return trimmed
            return cached_item

        def _lookup_cached_preview(preview_id: str) -> dict | None:
            getter = self.comfy.tts.get_cached_preview
            accepts_max_inline = False
            try:
                sig = inspect.signature(getter)
                param = sig.parameters.get("max_inline_bytes")
                accepts_max_inline = (
                    param is not None
                    and param.kind
                    in (
                        inspect.Parameter.POSITIONAL_OR_KEYWORD,
                        inspect.Parameter.KEYWORD_ONLY,
                    )
                ) or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD
                    for p in sig.parameters.values()
                )
            except (TypeError, ValueError):
                accepts_max_inline = False
            if accepts_max_inline:
                return getter(preview_id, max_inline_bytes=512 * 1024)
            return getter(preview_id)

        cached = _lookup_cached_preview(resolved["preview_id"])
        if cached is not None:
            return _finalize_cache_hit(cached)

        self._refresh_comfy_queue_if_needed()
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if self.busy():
                raise ColabOneConflictError("请等待当前任务完成，或先停止它")
        self._stop_live_for_exclusive_gpu("comfyui_tts_preview")

        with self._comfy_lifecycle_lock:
            self._refresh_comfy_queue_if_needed()
            cached = _lookup_cached_preview(resolved["preview_id"])
            if cached is not None:
                return _finalize_cache_hit(cached)
            with self.lock:
                if self.quiescing or self.stopping.is_set():
                    raise ColabOneConflictError("实例正在准备释放")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                if self.busy():
                    raise ColabOneConflictError("请等待当前任务完成，或先停止它")

                def _execute(task):
                    try:
                        self._stop_live_for_exclusive_gpu(
                            "comfyui_tts_preview", task=task
                        )
                        return self.comfy.run_tts_preview(task, req)
                    except ColabOneCancelledError:
                        raise
                    except Exception as exc:
                        raw_msg = str(exc) or type(exc).__name__
                        scrubbed = _scrub_secret_text(
                            raw_msg, raw_token_secret, token_secret
                        )
                        if scrubbed != raw_msg:
                            raise RuntimeError(scrubbed) from None
                        raise

                task = self.submit(
                    "comfyui_tts_preview",
                    resolved["engine_id"],
                    _execute,
                )

        return {
            "cached": False,
            "preview_id": resolved["preview_id"],
            "engine_id": resolved["engine_id"],
            "voice_preset": resolved["effective_voice_preset"],
            "sample_rate": resolved["sample_rate"],
            "text": resolved["resolved_text"],
            "task": task,
        }

    def prefetch_comfyui_tts_previews(
        self, request_data: dict | ComfyTtsPreviewPrefetchRequest
    ) -> dict:
        comfy_queue_busy = False
        if self.comfy.is_running():
            try:
                comfy_queue_busy = sum(self.comfy.queue_counts()) > 0
            except Exception:
                comfy_queue_busy = False
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            non_preview_busy = any(
                t.state in ("running", "queued") and t.kind != "comfyui_tts_preview"
                for t in self.tasks.values()
            )
            llm_active = bool(
                self.loaded
                or self._engine_starting
                or (self.proc is not None and self.proc.poll() is None)
            )
            if (
                non_preview_busy
                or llm_active
                or comfy_queue_busy
                or bool(self._workflow_queue)
            ):
                return {
                    "active": False,
                    "job_id": "",
                    "engine_id": str(
                        request_data.get("engine_id", "")
                        if isinstance(request_data, dict)
                        else getattr(request_data, "engine_id", "")
                    ),
                    "state": "skipped_busy",
                    "total": 0,
                    "completed": 0,
                    "failed": 0,
                    "ready_items": [],
                }
        self._stop_live_for_exclusive_gpu("comfyui_tts_preview_prefetch")
        return self.comfy.prefetch_tts_previews(request_data)

    def cancel_comfyui_tts_preview_prefetch(self) -> dict:
        return self.comfy.cancel_tts_preview_prefetch()

    def _stop_comfy_process_locked(self) -> None:
        """Stop offline ComfyUI (:8188) while keeping the canvas proxy/tunnel alive.

        Caller must hold self._comfy_lifecycle_lock.
        """
        from server.comfyui import _terminate_process_group

        def _is_task_running(task) -> bool:
            t_lock = getattr(task, "lock", None)
            if t_lock is not None:
                with t_lock:
                    return task.state in ("running", "queued")
            return task.state in ("running", "queued")

        def _kill_proc() -> None:
            with self.comfy.lock:
                proc = self.comfy.proc
            try:
                if proc is not None:
                    _terminate_process_group(proc, timeout=5.0)
            finally:
                with self.comfy.lock:
                    self.comfy.proc = None
                    self.comfy.state = "stopped"
                    self.comfy.error = ""
                    self.comfy._queue_cache = (0, 0)
                    self.comfy._queue_checked_at = -10.0
                    self.comfy._loaded_pack_signature = ""
                    self.comfy._native_active_pack_id = ""

        with self.lock:
            prev_comfy_stopping = self._comfy_stopping
            self._comfy_stopping = True
        try:
            self.clear_comfyui_workflow_queue()
            with self.lock:
                comfy_tasks = [
                    t
                    for t in self.tasks.values()
                    if _is_task_running(t)
                    and t.kind
                    in (
                        "comfyui_start",
                        "comfyui_run",
                        "comfyui_tts_preview",
                        "comfyui_fashion_model_gen",
                        "comfyui_anime_gen",
                        "comfyui_audio_extract",
                        "live_build_pack",
                    )
                ]
            for t in comfy_tasks:
                try:
                    t.request_cancel()
                except Exception:
                    pass
            if callable(
                getattr(self.comfy.tts, "cancel_prefetch_and_release_warm_worker", None)
            ):
                self.comfy.tts.cancel_prefetch_and_release_warm_worker("live_studio_start")
            _kill_proc()
            deadline = time.monotonic() + 10
            while any(_is_task_running(t) for t in comfy_tasks):
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
            if comfy_tasks and (self.comfy.is_running() or self.comfy.proc is not None):
                _kill_proc()
            if any(_is_task_running(t) for t in comfy_tasks):
                raise ColabOneConflictError("ComfyUI 任务仍在停止，请稍后重试")
        finally:
            with self.lock:
                self._comfy_stopping = prev_comfy_stopping

    def _stop_comfy_process_only(self) -> None:
        """Stop offline ComfyUI (:8188) while keeping the canvas proxy/tunnel alive."""
        with self._comfy_lifecycle_lock:
            self._stop_comfy_process_locked()

    @staticmethod
    def _extract_live_secrets(payload: dict) -> list[str]:
        nested = payload.get("config") or payload.get("session") or {}
        sources = [
            payload,
            nested if isinstance(nested, dict) else {},
            payload.get("external_llm") if isinstance(payload.get("external_llm"), dict) else {},
            nested.get("external_llm")
            if isinstance(nested, dict) and isinstance(nested.get("external_llm"), dict)
            else {},
            payload.get("canvas_config") if isinstance(payload.get("canvas_config"), dict) else {},
        ]
        secrets_out: list[str] = []
        for src in sources:
            for key in (
                "api_key",
                "external_llm_api_key",
                "hf_token",
                "tunnel_token",
                "rtmp_url",
            ):
                val = src.get(key)
                if isinstance(val, str) and val.strip():
                    secrets_out.append(val)
        return secrets_out

    @staticmethod
    def _format_live_vram_error(vram: dict) -> str:
        if not isinstance(vram, dict):
            return "当前 GPU 显存不足以启动实时演播"
        req_mib = int(vram.get("total_required_mib") or 0)
        avail_mib = int(vram.get("available_mib") or 0)
        warnings = [
            str(w).strip() for w in (vram.get("warnings") or []) if str(w).strip()
        ]
        recs = [
            str(r).strip()
            for r in (vram.get("recommendations") or [])
            if str(r).strip()
        ]
        explicit = str(vram.get("reason") or vram.get("message") or "").strip()
        parts: list[str] = []
        if explicit:
            parts.append(explicit)
        elif req_mib > 0 or avail_mib > 0:
            parts.append(f"显存预检未通过（需 {req_mib} MiB，可用 {avail_mib} MiB）")
        else:
            parts.append("当前 GPU 显存不足以启动实时演播")
        if warnings:
            parts.append("；".join(warnings))
        if recs:
            parts.append("建议：" + "；".join(recs))
        return "。".join(p.rstrip("。；;") for p in parts if p)

    def live_check_vram(self, config: dict) -> dict:
        payload = (
            config.model_dump()
            if hasattr(config, "model_dump")
            else dict(config or {})
        )
        loaded_vram = self._loaded_model_vram_mib()
        return self.live.check_vram(
            payload, self.gpu_info(), loaded_model_vram_mib=loaded_vram
        )

    def start_live_studio(self, config: dict) -> dict:
        self._refresh_comfy_queue_if_needed()
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if self.busy():
                raise ColabOneConflictError("请先等待当前任务完成或停止后再启动实时演播")

        payload = (
            config.model_dump()
            if hasattr(config, "model_dump")
            else dict(config or {})
        )
        cfg_view = (
            payload.get("config")
            if isinstance(payload.get("config"), dict)
            else (
                payload.get("session")
                if isinstance(payload.get("session"), dict)
                else payload
            )
        )
        raw_secrets = self._extract_live_secrets(payload)
        llm_mode = str(cfg_view.get("llm_mode") or "local_gguf").strip().lower()
        tts_engine = str(cfg_view.get("tts_engine") or "qwen3_tts").strip() or "qwen3_tts"
        canvas_config = payload.get("canvas_config")

        # 1. Fail-fast VRAM & input preflight synchronously BEFORE submitting async task.
        try:
            gpu = self.gpu_info()
            loaded_vram_mib = self._loaded_model_vram_mib()
            if llm_mode == "local_gguf":
                vram = self.live.check_vram(
                    payload, gpu, loaded_model_vram_mib=loaded_vram_mib
                )
                if not vram.get("ok"):
                    raise ValueError(self._format_live_vram_error(vram))
            else:
                vram_solo = self.live.check_vram(
                    payload, gpu, loaded_model_vram_mib=0
                )
                if not vram_solo.get("ok"):
                    raise ValueError(self._format_live_vram_error(vram_solo))
            portrait_input_id = str(cfg_view.get("portrait_input_id") or "").strip()
            if (
                portrait_input_id
                and callable(getattr(self.live, "_resolve_portrait_input_path", None))
                and self.live._resolve_portrait_input_path(portrait_input_id) is None
            ):
                raise ValueError("人像输入文件不存在或已失效，请重新上传")
            avatar_id = str(cfg_view.get("avatar_id") or "").strip()
            if avatar_id and callable(getattr(self.live, "get_avatar", None)):
                self.live.get_avatar(avatar_id)
        except ColabOneConflictError:
            raise
        except ValueError as exc:
            raw_msg = str(exc) or type(exc).__name__
            scrubbed = _scrub_secret_text(raw_msg, *raw_secrets)
            if scrubbed != raw_msg:
                raise ValueError(scrubbed) from None
            raise
        except KeyError:
            raise
        except Exception as exc:
            raw_msg = str(exc) or type(exc).__name__
            scrubbed = _scrub_secret_text(raw_msg, *raw_secrets)
            if scrubbed != raw_msg:
                raise RuntimeError(scrubbed) from None
            raise

        def _execute(task: ColabOneTask) -> None:
            task.update(progress=0.02, message="正在检查并准备实时演播依赖环境...")
            if callable(getattr(self.live, "mark_starting", None)):
                self.live.mark_starting()
            try:
                task.check()
                with self.lock:
                    if self.quiescing or self.resetting or self.stopping.is_set():
                        raise ColabOneCancelledError("实例正在准备释放")

                # 2. Stop offline ComfyUI (process + tasks + warm TTS) BEFORE acquiring
                #    _live_lifecycle_lock so _live_lifecycle_lock and _comfy_lifecycle_lock
                #    are never held simultaneously.
                with self.lock:
                    has_comfy_task = any(
                        t.state in ("running", "queued")
                        and t.kind
                        in (
                            "comfyui_start",
                            "comfyui_run",
                            "comfyui_tts_preview",
                            "comfyui_fashion_model_gen",
                            "comfyui_anime_gen",
                            "comfyui_audio_extract",
                            "live_build_pack",
                        )
                        for t in self.tasks.values()
                    )
                if (
                    self.comfy.is_running()
                    or self.comfy.proc is not None
                    or has_comfy_task
                ):
                    task.update(
                        progress=0.04,
                        message="正在停止离线 ComfyUI 以释放显存...",
                        monotonic_progress=True,
                    )
                    self._stop_comfy_process_only()
                elif callable(
                    getattr(self.comfy.tts, "cancel_prefetch_and_release_warm_worker", None)
                ):
                    self.comfy.tts.cancel_prefetch_and_release_warm_worker(
                        "live_studio_start"
                    )

                task.check()
                with self.lock:
                    if self.quiescing or self.resetting or self.stopping.is_set():
                        raise ColabOneCancelledError("实例正在准备释放")

                # 3. Auto-provision missing streaming TTS venv/weights and best-effort ASR
                #    OUTSIDE _live_lifecycle_lock so cancellation and prepare_release never block.
                ensure_fn = getattr(self.live, "ensure_session_dependencies", None)
                if callable(ensure_fn):
                    ensure_fn(task, payload)

                task.check()

                # 4. Acquire _live_lifecycle_lock to re-evaluate VRAM/LLM state and start Live Studio.
                with self._live_lifecycle_lock:
                    task.check()
                    with self.lock:
                        if self.quiescing or self.resetting or self.stopping.is_set():
                            raise ColabOneCancelledError("实例正在准备释放")
                        if self.busy(_ignore_live_starting=True, _ignore_task_id=task.id):
                            raise ColabOneConflictError(
                                "请先等待当前任务完成或停止后再启动实时演播"
                            )
                        llm_active = bool(self.loaded or self.proc)
                    gpu_now = self.gpu_info()
                    loaded_vram_mib = self._loaded_model_vram_mib()
                    need_unload_llm = False
                    if llm_mode == "local_gguf":
                        vram_now = self.live.check_vram(
                            payload, gpu_now, loaded_model_vram_mib=loaded_vram_mib
                        )
                        if not vram_now.get("ok"):
                            raise ValueError(self._format_live_vram_error(vram_now))
                    else:
                        vram_solo_now = self.live.check_vram(
                            payload, gpu_now, loaded_model_vram_mib=0
                        )
                        if not vram_solo_now.get("ok"):
                            raise ValueError(self._format_live_vram_error(vram_solo_now))
                        if llm_active:
                            vram_with_llm_now = self.live.check_vram(
                                payload, gpu_now, loaded_model_vram_mib=loaded_vram_mib
                            )
                            if not (
                                vram_with_llm_now.get("ok")
                                and vram_with_llm_now.get("can_co_locate_llm")
                            ):
                                need_unload_llm = True
                    if need_unload_llm:
                        task.update(
                            progress=0.89,
                            message="正在卸载本地大语言模型以腾出直播显存...",
                            monotonic_progress=True,
                        )
                        self._stop_engine()
                        loaded_vram_mib = 0
                        gpu_now = self.gpu_info()

                    task.check()
                    started_canvas_here = False
                    if (
                        isinstance(canvas_config, dict)
                        and canvas_config
                        and not self.comfy.canvas.enabled
                    ):
                        task.update(
                            progress=0.89,
                            message="正在拉起 ComfyUI 固定隧道...",
                            monotonic_progress=True,
                        )
                        self.comfy.canvas.start(canvas_config)
                        started_canvas_here = True

                    live_started_here = False
                    try:
                        start_kwargs: dict[str, object] = {
                            "gpu_info": gpu_now,
                            "loaded_model_vram_mib": loaded_vram_mib,
                            "on_activity": self.touch,
                        }
                        try:
                            sig = inspect.signature(self.live.start)
                            has_varkw = any(
                                p.kind == inspect.Parameter.VAR_KEYWORD
                                for p in sig.parameters.values()
                            )
                            if has_varkw or "task" in sig.parameters:
                                start_kwargs["task"] = task
                            if has_varkw or "auto_provision" in sig.parameters:
                                start_kwargs["auto_provision"] = False
                            if has_varkw or "prewarm_tts" in sig.parameters:
                                start_kwargs["prewarm_tts"] = True
                        except (TypeError, ValueError):
                            pass

                        self.live.start(payload, **start_kwargs)
                        live_started_here = True
                        task.check()
                        with self.lock:
                            if self.quiescing or self.resetting or self.stopping.is_set():
                                raise ColabOneCancelledError("实例正在准备释放")
                    except BaseException:
                        if live_started_here:
                            try:
                                self.live.stop()
                            except Exception:
                                pass
                        if started_canvas_here:
                            try:
                                self.comfy.canvas.stop()
                            except Exception:
                                pass
                        raise
                task.check()
                try:
                    self.touch()
                except ColabOneConflictError:
                    with self._live_lifecycle_lock:
                        try:
                            self.live.stop()
                        except Exception:
                            pass
                    raise ColabOneCancelledError("实例正在准备释放") from None
                task.check()
                task.update(progress=1.0, message="实时演播服务已就绪", transfer=None)
            except ColabOneCancelledError:
                task.update(transfer=None)
                with self._live_lifecycle_lock:
                    if callable(getattr(self.live, "mark_stopped_clean", None)):
                        self.live.mark_stopped_clean()
                raise
            except Exception as exc:
                task.update(transfer=None)
                raw_msg = str(exc) or type(exc).__name__
                scrubbed = _scrub_secret_text(raw_msg, *raw_secrets)
                if callable(getattr(self.live, "mark_start_error", None)):
                    self.live.mark_start_error(scrubbed)
                if isinstance(exc, ValueError):
                    raise ValueError(scrubbed) from None
                if isinstance(exc, ColabOneConflictError):
                    raise ColabOneConflictError(scrubbed) from None
                raise RuntimeError(scrubbed) from None

        return self.submit("live_start", tts_engine, _execute)

    def stop_live_studio(self) -> dict:
        with self.lock:
            starting_tasks = [
                t
                for t in self.tasks.values()
                if t.state == "running" and t.kind == "live_start"
            ]
        for task in starting_tasks:
            task.request_cancel()
        if starting_tasks:
            deadline = time.monotonic() + 10.0
            while any(t.state == "running" for t in starting_tasks):
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
        with self._live_lifecycle_lock:
            result = self.live.stop()
        with self.lock:
            self.last_active = time.time()
        return result

    def live_session_token(self) -> dict:
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
        self.touch()
        canvas_base_url = self.comfy.canvas.public_origin()
        return self.live.issue_session_token(canvas_base_url=canvas_base_url)

    def live_companion_ticket(self) -> dict:
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
        self.touch()
        canvas_base_url = self.comfy.canvas.public_origin()
        return self.live.issue_companion_ticket(canvas_base_url=canvas_base_url)

    def live_companion_disconnect(self) -> dict:
        self.touch()
        return self.live.revoke_companion()

    def live_test_external_llm(self, config: dict) -> dict:
        self.touch()
        payload = (
            config.model_dump()
            if hasattr(config, "model_dump")
            else dict(config or {})
        )
        raw_secrets = self._extract_live_secrets(payload)
        try:
            return self.live.test_external_llm(payload)
        except ValueError as exc:
            raw_msg = str(exc) or type(exc).__name__
            scrubbed = _scrub_secret_text(raw_msg, *raw_secrets)
            if scrubbed != raw_msg:
                raise ValueError(scrubbed) from None
            raise
        except Exception as exc:
            raw_msg = str(exc) or type(exc).__name__
            scrubbed = _scrub_secret_text(raw_msg, *raw_secrets)
            if scrubbed != raw_msg:
                raise RuntimeError(scrubbed) from None
            raise

    def save_live_avatar(self, payload: dict) -> dict:
        self.touch()
        data = (
            payload.model_dump()
            if hasattr(payload, "model_dump")
            else dict(payload or {})
        )
        saved = self.live.save_avatar(data)
        saved_id = str(saved.get("id") or "").strip() if isinstance(saved, dict) else ""
        if saved_id:
            self._forget_reconciled_tombstone("live_avatar", saved_id)
        self._mark_dirty("live-avatars")
        return saved

    def _forget_reconciled_tombstone(self, kind: str, item_id: str) -> None:
        with self.lock:
            self._reconciled_tombstones = {
                entry
                for entry in self._reconciled_tombstones
                if not (entry[0] == kind and entry[1] == item_id)
            }

    def _record_reconciled_tombstone_paths(
        self, kind: str, item_id: str, paths: list[Path]
    ) -> None:
        max_mtime_ns: int | None = None
        for p in paths:
            try:
                if p.is_symlink() or not p.exists():
                    continue
                mtime_ns = p.stat().st_mtime_ns
                if max_mtime_ns is None or mtime_ns > max_mtime_ns:
                    max_mtime_ns = mtime_ns
            except OSError:
                continue
        if max_mtime_ns is not None:
            with self.lock:
                self._reconciled_tombstones.add((kind, item_id, max_mtime_ns))

    def _on_workflow_saved(self, workflow_id: str) -> None:
        self._forget_reconciled_tombstone("workflow", workflow_id)
        self._mark_dirty("workflow:" + workflow_id)

    def _on_workflow_deleted(self, workflow_id: str) -> None:
        self._forget_reconciled_tombstone("workflow", workflow_id)
        if not self.sync_lock.acquire(timeout=2.0):
            return
        try:
            wf_dir = self.root / "workflows"
            live_path = wf_dir / f"{workflow_id}.json"
            trash_dir = wf_dir / ".trash"
            trash_path = trash_dir / f"{workflow_id}.json"
            if (
                live_path.exists()
                or trash_dir.is_symlink()
                or not trash_dir.is_dir()
                or trash_path.is_symlink()
                or not trash_path.exists()
            ):
                return
            ok = self.drive.remove_remote_workflow(workflow_id)
            if ok:
                self._record_reconciled_tombstone_paths(
                    "workflow",
                    workflow_id,
                    [trash_path],
                )
        finally:
            self.sync_lock.release()

    def _on_comfy_output_deleted(self, identity: str, ext: str) -> None:
        with self.lock:
            self._discard_pending_auto_export_locked(identity)
            self._auto_export_backend_by_id.pop(identity, None)
        self._forget_reconciled_tombstone("comfy_output", identity)
        if not self.sync_lock.acquire(timeout=2.0):
            return
        try:
            out_dir = self.root / "comfyui-outputs"
            out_trash = out_dir / ".trash"
            trash_paths = [
                out_trash / f"{identity}.{ext}",
                out_trash / f"{identity}.json",
            ]
            if (
                (out_dir / f"{identity}.json").exists()
                or (out_dir / f"{identity}.{ext}").exists()
                or out_trash.is_symlink()
                or not out_trash.is_dir()
                or not any(
                    not p.is_symlink() and p.exists() for p in trash_paths
                )
            ):
                return
            ok = self.drive.remove_remote_comfy_output(identity, ext)
            if ok:
                self._record_reconciled_tombstone_paths(
                    "comfy_output",
                    identity,
                    trash_paths,
                )
        finally:
            self.sync_lock.release()

    def delete_live_avatar(self, avatar_id: str) -> None:
        avatar_id = str(avatar_id).strip()
        self.touch()
        self.live.delete_avatar(avatar_id)
        self._forget_reconciled_tombstone("live_avatar", avatar_id)
        if self.sync_lock.acquire(timeout=2.0):
            try:
                base_dir = self.root / "live-avatars"
                live_path = base_dir / avatar_id
                trash_dir = base_dir / ".trash"
                trash_path = trash_dir / avatar_id
                if (
                    not live_path.exists()
                    and not trash_dir.is_symlink()
                    and trash_dir.is_dir()
                    and not trash_path.is_symlink()
                    and trash_path.exists()
                ):
                    ok = self.drive.trash_live_avatar(avatar_id)
                    if ok:
                        self._record_reconciled_tombstone_paths(
                            "live_avatar",
                            avatar_id,
                            [trash_path],
                        )
            finally:
                self.sync_lock.release()
        self._mark_dirty("live-avatars")

    def upload_live_avatar_clip(self, avatar_id: str, payload: dict) -> dict:
        self.touch()
        data = (
            payload.model_dump()
            if hasattr(payload, "model_dump")
            else dict(payload or {})
        )
        result = self.live.upload_avatar_clip(avatar_id, data)
        self._mark_dirty("live-avatars")
        return result

    def upload_live_driving_motion(self, payload: dict) -> dict:
        self.touch()
        data = (
            payload.model_dump()
            if hasattr(payload, "model_dump")
            else dict(payload or {})
        )
        result = self.live.upload_driving_motion(data)
        saved_id = str(result.get("id") or "").strip() if isinstance(result, dict) else ""
        if saved_id:
            self._forget_reconciled_tombstone("live_driving_motion", saved_id)
        self._mark_dirty("live-driving-motions")
        return result

    def delete_live_driving_motion(self, motion_id: str) -> None:
        motion_id = str(motion_id).strip()
        self.touch()
        self.live.delete_driving_motion(motion_id)
        self._forget_reconciled_tombstone("live_driving_motion", motion_id)
        if self.sync_lock.acquire(timeout=2.0):
            try:
                base_dir = self.root / "live-driving-motions"
                live_path = base_dir / motion_id
                trash_dir = base_dir / ".trash"
                trash_path = trash_dir / motion_id
                if (
                    not live_path.exists()
                    and not trash_dir.is_symlink()
                    and trash_dir.is_dir()
                    and not trash_path.is_symlink()
                    and trash_path.exists()
                ):
                    ok = self.drive.trash_live_driving_motion(motion_id)
                    if ok:
                        self._record_reconciled_tombstone_paths(
                            "live_driving_motion",
                            motion_id,
                            [trash_path],
                        )
            finally:
                self.sync_lock.release()
        self._mark_dirty("live-driving-motions")

    def build_live_avatar_pack(self, payload: dict) -> dict:
        data = (
            payload.model_dump()
            if hasattr(payload, "model_dump")
            else dict(payload or {})
        )
        raw_secrets = self._extract_live_secrets(data)
        avatar_id = str(data.get("avatar_id") or "")

        self._refresh_comfy_queue_if_needed()
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if self.busy():
                raise ColabOneConflictError("请等待当前任务完成，或先停止它")
        self._stop_live_for_exclusive_gpu("live_build_pack")

        def _execute(task):
            def _comfy_clip_runner(
                *,
                action_id: str,
                action_meta: dict | None = None,
                avatar_dir: Path | None = None,
                portrait_path: Path | None = None,
                target_clip_path: Path | None = None,
                resolution: str = "",
                fps: int | None = None,
                task=task,
                hf_token: str = "",
                request=None,
                **_extra,
            ):
                active_task = task
                if active_task is not None and callable(
                    getattr(active_task, "check", None)
                ):
                    active_task.check()
                eff_resolution = (
                    str(resolution or getattr(request, "resolution", "") or "720x1280")
                )
                eff_fps = int(
                    fps if fps is not None else (getattr(request, "fps", None) or 25)
                )
                eff_hf_token = str(
                    hf_token or getattr(request, "hf_token", "") or ""
                )
                if portrait_path is not None:
                    p_path = Path(portrait_path)
                    if p_path.is_symlink() or not p_path.is_file():
                        raise ValueError("离线构建主播动作包需要先上传有效的人像图片")
                else:
                    raise ValueError("离线构建主播动作包需要先上传有效的人像图片")

                direct_gen = getattr(self.comfy, "generate_live_action_clip", None)
                if callable(direct_gen):
                    return direct_gen(
                        action_id=action_id,
                        action_meta=action_meta or {},
                        avatar_dir=avatar_dir,
                        portrait_path=p_path,
                        target_clip_path=target_clip_path,
                        resolution=eff_resolution,
                        fps=eff_fps,
                        task=active_task,
                        hf_token=eff_hf_token,
                    )

                wf_id = ""
                wf = None
                for candidate_wf_id in ("live-avatar-motion", "live_avatar_motion"):
                    try:
                        cand_wf = self.comfy.store.get_workflow(candidate_wf_id)
                        if cand_wf is not None:
                            wf_id = candidate_wf_id
                            wf = cand_wf
                            break
                    except KeyError:
                        continue
                if not wf_id or not isinstance(wf, dict):
                    raise RuntimeError(
                        "尚未配置离线动作生成工作流（live-avatar-motion），无法通过 ComfyUI 自动生成动作片段；"
                        "请先在 ComfyUI 导入动作生成工作流，或直接上传录制好的 MP4 动作片段"
                    )

                import base64

                portrait_b64 = base64.b64encode(p_path.read_bytes()).decode("ascii")
                saved_in = self.comfy.store.save_input(p_path.name, portrait_b64)
                saved_in_id = str(saved_in.get("id") or "")
                uploaded_io_in_name = ""
                io_out_cleanup_items: list[tuple[str, str]] = []
                pre_existing_io_out: dict[str, tuple[int, int]] = {}
                prompt_started_ns = time.time_ns()
                try:
                    raw_fields = wf.get("fields") or []
                    if not raw_fields and isinstance(wf.get("workflow"), dict):
                        raw_fields = [
                            f.model_dump()
                            for f in extract_workflow_fields(wf["workflow"])
                        ]
                    norm_fields: list[dict] = [
                        (f.model_dump() if hasattr(f, "model_dump") else dict(f))
                        for f in raw_fields
                        if isinstance(f, dict) or hasattr(f, "model_dump")
                    ]

                    portrait_key = ""
                    prompt_key = ""
                    width_key = ""
                    height_key = ""
                    resolution_key = ""
                    fps_key = ""
                    action_id_key = ""

                    for fld in norm_fields:
                        fkey = str(fld.get("key") or "").strip()
                        ftype = str(fld.get("field_type") or "").strip().lower()
                        fname_l = str(fld.get("input_name") or "").strip().lower()
                        flabel_l = str(fld.get("label") or "").strip().lower()
                        if "." not in fkey:
                            continue
                        if ftype == "image":
                            if not portrait_key or "portrait" in fname_l:
                                portrait_key = fkey
                        elif ftype in ("textarea", "text"):
                            is_neg = (
                                "negative" in fname_l
                                or "negative" in flabel_l
                                or "反向" in flabel_l
                                or "负向" in flabel_l
                            )
                            if fname_l in ("action_id", "action") and not action_id_key:
                                action_id_key = fkey
                            elif fname_l == "resolution" and not resolution_key:
                                resolution_key = fkey
                            elif not is_neg and not prompt_key:
                                prompt_key = fkey
                        elif ftype in ("integer", "number"):
                            if fname_l == "width" and not width_key:
                                width_key = fkey
                            elif fname_l == "height" and not height_key:
                                height_key = fkey
                            elif fname_l in ("fps", "frame_rate") and not fps_key:
                                fps_key = fkey
                        elif ftype == "select":
                            if fname_l == "resolution" and not resolution_key:
                                resolution_key = fkey
                            elif fname_l in ("action_id", "action") and not action_id_key:
                                action_id_key = fkey

                    meta_dict = action_meta or {}
                    prompt_text = str(
                        meta_dict.get("prompt_hint")
                        or meta_dict.get("label")
                        or action_id
                    )
                    overrides: dict[str, object] = {}
                    if prompt_key:
                        overrides[prompt_key] = prompt_text
                    if action_id_key:
                        overrides[action_id_key] = action_id
                    if resolution_key:
                        overrides[resolution_key] = eff_resolution
                    if fps_key:
                        overrides[fps_key] = eff_fps
                    res_parts = eff_resolution.lower().split("x", 1)
                    if (
                        len(res_parts) == 2
                        and res_parts[0].strip().isdigit()
                        and res_parts[1].strip().isdigit()
                    ):
                        eff_w = int(res_parts[0].strip())
                        eff_h = int(res_parts[1].strip())
                        if width_key:
                            overrides[width_key] = eff_w
                        if height_key:
                            overrides[height_key] = eff_h

                    self.comfy.ensure_template_ready(
                        active_task, wf, hf_token=eff_hf_token
                    )
                    if active_task is not None and callable(
                        getattr(active_task, "check", None)
                    ):
                        active_task.check()

                    media_map: dict[str, str] = {}
                    if portrait_key and saved_in_id:
                        in_fname, in_fpath = self.comfy.store.input_file(saved_in_id)
                        uploaded_io_in_name = self.comfy._upload_input_file(
                            in_fname, in_fpath
                        )
                        media_map[portrait_key] = uploaded_io_in_name

                    prompt_payload = apply_workflow_overrides(
                        wf["workflow"], overrides, media_map
                    )
                    from common.live_studio import COLABONE_LIVE_CLIP_EXTENSIONS

                    io_out_dir_pre = getattr(self.comfy, "io_out_dir", None)
                    if io_out_dir_pre is not None:
                        try:
                            io_out_root_pre = Path(io_out_dir_pre)
                            if io_out_root_pre.is_dir() and not io_out_root_pre.is_symlink():
                                for walk_root, walk_dirs, walk_files in os.walk(
                                    io_out_root_pre, followlinks=False
                                ):
                                    walk_root_p = Path(walk_root)
                                    walk_dirs[:] = [
                                        d
                                        for d in walk_dirs
                                        if not (walk_root_p / d).is_symlink()
                                    ]
                                    for wname in walk_files:
                                        wpath = walk_root_p / wname
                                        try:
                                            if wpath.is_symlink():
                                                continue
                                            wst = wpath.stat()
                                            rel_key = wpath.relative_to(
                                                io_out_root_pre
                                            ).as_posix()
                                            pre_existing_io_out[rel_key] = (
                                                wst.st_mtime_ns,
                                                wst.st_size,
                                            )
                                        except OSError:
                                            continue
                        except OSError:
                            pass
                    prompt_started_ns = time.time_ns()

                    with tempfile.TemporaryDirectory(
                        prefix="colabone-live-clip-"
                    ) as tmp_out_dir:
                        raw_outputs = self.comfy._execute_single_prompt(
                            active_task,
                            wf,
                            prompt_payload,
                            save_to_store=False,
                            output_dir=Path(tmp_out_dir),
                        )
                        out_list = (
                            raw_outputs
                            if isinstance(raw_outputs, list)
                            else (
                                raw_outputs.get("outputs", [])
                                if isinstance(raw_outputs, dict)
                                else []
                            )
                        )
                        for rec in out_list:
                            if not isinstance(rec, dict):
                                continue
                            rec_fname = str(rec.get("filename") or "").strip()
                            rec_type = str(rec.get("type") or "output").strip().lower()
                            if rec_fname and rec_type == "output":
                                io_out_cleanup_items.append(
                                    (str(rec.get("subfolder") or ""), rec_fname)
                                )
                        duration_s = float(
                            meta_dict.get("default_duration_seconds") or 4.0
                        )
                        for rec in out_list:
                            if not isinstance(rec, dict):
                                continue
                            raw_path = rec.get("path")
                            ext = ""
                            for cand_ext in (
                                Path(str(rec.get("filename") or "")).suffix,
                                Path(str(raw_path or "")).suffix,
                                str(rec.get("extension") or ""),
                            ):
                                norm_ext = cand_ext.lstrip(".").lower()
                                if norm_ext in COLABONE_LIVE_CLIP_EXTENSIONS:
                                    ext = norm_ext
                                    break
                            if not ext:
                                continue
                            if raw_path:
                                out_path = Path(raw_path)
                            elif rec.get("id"):
                                out_path = (
                                    self.comfy.store.outputs_dir
                                    / f"{rec['id']}.{ext}"
                                )
                            else:
                                continue
                            if out_path.is_file() and not out_path.is_symlink():
                                if target_clip_path is not None:
                                    t_path = Path(target_clip_path)
                                    if t_path.is_symlink():
                                        raise ValueError("动作片段输出路径不能是符号链接")
                                    t_path.parent.mkdir(parents=True, exist_ok=True)
                                    shutil.copy2(out_path, t_path)
                                    return {
                                        "path": t_path,
                                        "extension": ext,
                                        "duration_seconds": duration_s,
                                    }
                                return {
                                    "bytes": out_path.read_bytes(),
                                    "extension": ext,
                                    "duration_seconds": duration_s,
                                }
                    raise RuntimeError(
                        f"离线动作生成工作流 {wf_id} 未产出可用的视频动作片段（{action_id}）"
                    )
                finally:
                    if saved_in_id:
                        store_lock = getattr(self.comfy.store, "lock", None)
                        try:
                            with (
                                store_lock
                                if store_lock is not None
                                else nullcontext()
                            ):
                                entry = getattr(
                                    self.comfy.store, "inputs_index", {}
                                ).pop(saved_in_id, None)
                                in_path = (
                                    Path(entry["path"])
                                    if isinstance(entry, dict) and entry.get("path")
                                    else (
                                        self.comfy.store.inputs_dir
                                        / str(saved_in.get("filename") or "")
                                    )
                                )
                                if (
                                    in_path.name
                                    and in_path.parent == self.comfy.store.inputs_dir
                                    and not in_path.is_symlink()
                                ):
                                    in_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                    io_in_dir = getattr(self.comfy, "io_in_dir", None)
                    if uploaded_io_in_name and io_in_dir is not None:
                        try:
                            io_in_root = Path(io_in_dir)
                            if io_in_root.is_dir() and not io_in_root.is_symlink():
                                io_in_resolved = io_in_root.resolve()
                                cand_in = io_in_root / uploaded_io_in_name
                                if (
                                    not cand_in.is_symlink()
                                    and cand_in.is_file()
                                    and io_in_resolved in cand_in.resolve().parents
                                ):
                                    cand_in.unlink(missing_ok=True)
                        except OSError:
                            pass
                    io_out_dir = getattr(self.comfy, "io_out_dir", None)
                    if io_out_cleanup_items and io_out_dir is not None:
                        try:
                            io_out_root = Path(io_out_dir)
                            io_out_valid = (
                                io_out_root.is_dir() and not io_out_root.is_symlink()
                            )
                            io_out_resolved = (
                                io_out_root.resolve() if io_out_valid else None
                            )
                        except OSError:
                            io_out_valid = False
                            io_out_resolved = None
                        if io_out_valid and io_out_resolved is not None:
                            seen_out_rels: set[str] = set()
                            for raw_sub, raw_fname in io_out_cleanup_items:
                                if (
                                    not isinstance(raw_fname, str)
                                    or not raw_fname
                                    or raw_fname in (".", "..")
                                    or "/" in raw_fname
                                    or "\\" in raw_fname
                                    or "\x00" in raw_fname
                                ):
                                    continue
                                sub_parts: list[str] = []
                                if raw_sub:
                                    if (
                                        not isinstance(raw_sub, str)
                                        or "\\" in raw_sub
                                        or "\x00" in raw_sub
                                        or raw_sub.startswith("/")
                                        or raw_sub.endswith("/")
                                    ):
                                        continue
                                    sub_parts = raw_sub.split("/")
                                    if any(
                                        not seg or seg in (".", "..")
                                        for seg in sub_parts
                                    ):
                                        continue
                                rel_parts = (*sub_parts, raw_fname)
                                rel_key = "/".join(rel_parts)
                                if rel_key in seen_out_rels:
                                    continue
                                seen_out_rels.add(rel_key)
                                cand_out = io_out_root.joinpath(*rel_parts)
                                try:
                                    if cand_out.is_symlink():
                                        continue
                                    cur_parent = cand_out.parent
                                    has_symlink_parent = False
                                    while (
                                        cur_parent != io_out_root
                                        and cur_parent != cur_parent.parent
                                    ):
                                        if cur_parent.is_symlink():
                                            has_symlink_parent = True
                                            break
                                        cur_parent = cur_parent.parent
                                    if has_symlink_parent:
                                        continue
                                    if not cand_out.is_file():
                                        continue
                                    if io_out_resolved not in cand_out.resolve().parents:
                                        continue
                                    cand_stat = cand_out.stat()
                                    prev_meta = pre_existing_io_out.get(rel_key)
                                    if prev_meta is not None:
                                        if (
                                            cand_stat.st_mtime_ns,
                                            cand_stat.st_size,
                                        ) == prev_meta:
                                            continue
                                        if cand_stat.st_mtime_ns < (
                                            prompt_started_ns - 50_000_000
                                        ):
                                            continue
                                    cand_out.unlink(missing_ok=True)
                                except OSError:
                                    continue

            try:
                self._stop_live_for_exclusive_gpu("live_build_pack", task=task)
                task.check()
                result = self.live.build_avatar_pack(
                    task, data, comfy_runner=_comfy_clip_runner
                )
                self._mark_dirty("live-avatars")
                return result
            except ColabOneCancelledError:
                raise
            except ValueError as exc:
                raw_msg = str(exc) or type(exc).__name__
                scrubbed = _scrub_secret_text(raw_msg, *raw_secrets)
                if scrubbed != raw_msg:
                    raise ValueError(scrubbed) from None
                raise
            except Exception as exc:
                raw_msg = str(exc) or type(exc).__name__
                scrubbed = _scrub_secret_text(raw_msg, *raw_secrets)
                if scrubbed != raw_msg:
                    raise RuntimeError(scrubbed) from None
                raise

        with self._comfy_lifecycle_lock:
            if callable(
                getattr(self.comfy.tts, "cancel_prefetch_and_release_warm_worker", None)
            ):
                self.comfy.tts.cancel_prefetch_and_release_warm_worker("live_build_pack")
            self._refresh_comfy_queue_if_needed()
            with self.lock:
                if self.quiescing or self.stopping.is_set():
                    raise ColabOneConflictError("实例正在准备释放")
                if self.resetting:
                    raise ColabOneConflictError("实例正在重置，请稍候")
                if self.busy():
                    raise ColabOneConflictError("请等待当前任务完成，或先停止它")
                return self.submit("live_build_pack", avatar_id, _execute)

    def delete(self, model_id):
        self._refresh_comfy_queue_if_needed()
        trash_dir: Path | None = None
        strata_trash_dir: Path | None = None
        strata_cfg_files: list[Path] = []
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if self.busy() or self.loaded == model_id:
                raise ColabOneConflictError("请先停止任务并卸载此模型")
            # model_id comes from the validated catalog; callers cannot choose a path.
            m = self.models[model_id]
            target = self.models_dir / m.id
            if target.is_symlink():
                target.unlink(missing_ok=True)
            elif target.exists():
                candidate = (
                    self.models_dir / f".deleting-{m.id}-{uuid.uuid4().hex[:8]}"
                )
                try:
                    os.replace(target, candidate)
                    trash_dir = candidate
                except FileNotFoundError:
                    trash_dir = None
            strata_prep_root = self.root / "engine" / "strata-prep"
            strata_prep = strata_prep_root / m.id
            if strata_prep.is_symlink():
                strata_prep.unlink(missing_ok=True)
            elif strata_prep.exists():
                strata_candidate = (
                    strata_prep_root / f".deleting-{m.id}-{uuid.uuid4().hex[:8]}"
                )
                try:
                    os.replace(strata_prep, strata_candidate)
                    strata_trash_dir = strata_candidate
                except FileNotFoundError:
                    strata_trash_dir = None
            strata_cfg_root = self.root / "engine" / "strata-configs"
            if strata_cfg_root.is_dir() and not strata_cfg_root.is_symlink():
                for cfg_p in strata_cfg_root.glob(f"strata-{m.id}-plan*.json"):
                    if not cfg_p.is_symlink() and cfg_p.is_file():
                        strata_cfg_files.append(cfg_p)
            strata_log_root = self.root / "engine" / "strata-logs"
            if strata_log_root.is_dir() and not strata_log_root.is_symlink():
                for log_p in strata_log_root.glob(f"strata-{m.id}-plan*.log"):
                    if not log_p.is_symlink() and log_p.is_file():
                        strata_cfg_files.append(log_p)
        if trash_dir is not None:
            shutil.rmtree(trash_dir, ignore_errors=True)
        if strata_trash_dir is not None:
            shutil.rmtree(strata_trash_dir, ignore_errors=True)
        for cfg_p in strata_cfg_files:
            try:
                cfg_p.unlink(missing_ok=True)
            except OSError:
                pass

    def _current_drive_backend_identity(self) -> tuple[str, str]:
        mode = str(getattr(self.drive, "mode", "disabled") or "disabled")
        folder = (
            "ColabOne_Drive_Mount"
            if mode == "colab_drivefs"
            else "ColabOne_Drive"
        )
        return (mode, folder)

    def _headless_drive_marker_path(self) -> Path:
        return self.root / ".colabone_headless_drive_active"

    def _write_headless_drive_marker(self) -> None:
        marker = self._headless_drive_marker_path()
        try:
            if marker.is_symlink():
                return
            fd = os.open(
                marker,
                os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
            try:
                st = os.fstat(fd)
                if not stat.S_ISREG(st.st_mode):
                    return
                if hasattr(os, "fchmod"):
                    os.fchmod(fd, 0o600)
                os.write(fd, b"1\n")
            finally:
                os.close(fd)
        except OSError:
            pass

    def _clear_headless_drive_marker(self) -> None:
        marker = self._headless_drive_marker_path()
        try:
            if marker.is_file() and not marker.is_symlink():
                marker.unlink()
        except OSError:
            pass

    def _connect_drive_locked(self) -> tuple[str, str]:
        prev_backend = getattr(self, "_drive_restored_backend", None)
        self.drive.connect()
        new_backend = self._current_drive_backend_identity()
        if prev_backend is not None and new_backend != prev_backend:
            self.drive_restored = False
            self._drive_restored_backend = None
            with self.lock:
                self._reconciled_tombstones.clear()
                self._auto_export_backend_by_id.clear()
            invalidate_space = getattr(self.drive, "invalidate_space_cache", None)
            if callable(invalidate_space):
                invalidate_space()
        if self.drive.available():
            self._clear_headless_drive_marker()
        return new_backend

    def connect_drive(self) -> dict:
        with self.sync_lock:
            is_drivefs = getattr(self.drive, "is_colab_drivefs_mounted", lambda: False)()
            if (
                self.drive.available()
                and self.drive_restored
                and (not is_drivefs or self.drive.mode == "colab_drivefs")
            ):
                self._clear_headless_drive_marker()
                if self._dirty_seq or self._has_pending_drive_tombstones():
                    self._sync_to_drive()
                return self.drive.status(len(self._dirty_seq))
            new_backend = self._connect_drive_locked()
            restored = self._restore_from_drive()
            if restored:
                self._drive_restored_backend = new_backend
                if self._dirty_seq or self._has_pending_drive_tombstones():
                    self._sync_to_drive()
            return self.drive.status(len(self._dirty_seq))

    def sync_drive(self) -> dict:
        with self.sync_lock:
            if not self.drive.available():
                if self.drive.configured():
                    self._connect_drive_locked()
                else:
                    raise RuntimeError("当前实例尚未配置 Google 云盘凭据")
            if not self.drive_restored:
                if not self._restore_from_drive():
                    return {"ok": False, **self.drive.status(len(self._dirty_seq))}
            ok = self._sync_to_drive()
            return {"ok": ok, **self.drive.status(len(self._dirty_seq))}

    def _discard_pending_auto_export_locked(self, output_id: str) -> None:
        if output_id not in self._auto_export_queued_ids:
            return
        self._auto_export_queued_ids.discard(output_id)
        self._auto_export_queue = deque(
            oid for oid in self._auto_export_queue if oid != output_id
        )

    def _is_guest_output(
        self, output_id: str, *, check_active_task: bool = False
    ) -> bool:
        with self.comfy.store.lock:
            item = self.comfy.store.outputs.get(output_id)
            if not isinstance(item, dict):
                return False
            task_id = str(item.get("task_id") or "").strip()
        with self.lock:
            if task_id:
                task = self.tasks.get(task_id)
                if task is not None and (
                    getattr(task, "skip_auto_release", False)
                    or getattr(task, "guest_share", False)
                ):
                    return True
            elif check_active_task:
                active_tid = self._active_workflow_task_id
                if active_tid:
                    task = self.tasks.get(active_tid)
                    if task is not None and (
                        getattr(task, "skip_auto_release", False)
                        or getattr(task, "guest_share", False)
                    ):
                        return True
        return False

    def _is_output_exported_on_current_drive(self, output_id: str) -> bool:
        backend_id = self._current_drive_backend_identity()
        with self.comfy.store.lock:
            item = self.comfy.store.outputs.get(output_id)
            if not isinstance(item, dict) or not item.get("drive_exported"):
                return False
            if not str(item.get("drive_path") or "").strip():
                return False
        with self.lock:
            return self._auto_export_backend_by_id.get(output_id) == backend_id

    def _on_comfy_output_saved(self, output_id: str) -> None:
        self._mark_dirty("comfy_output:" + output_id)
        self._enqueue_auto_drive_exports([output_id], check_active_task=True)

    def _drive_ready_for_auto_export(self) -> bool:
        if not self.drive.available():
            return False
        mode = str(getattr(self.drive, "mode", "disabled") or "disabled")
        if mode == "disabled":
            return False
        if (
            getattr(type(self.drive), "export_output_file", None)
            is ColabOneDrive.export_output_file
        ):
            if mode == "colab_drivefs":
                return bool(self.drive.is_colab_drivefs_mounted())
            return bool(self.drive._has_rclone_config())
        return True

    def _enqueue_auto_drive_exports(
        self, output_ids: list[str], *, check_active_task: bool = False
    ) -> None:
        clean_ids = [
            oid
            for oid in output_ids
            if isinstance(oid, str) and re.fullmatch(r"[a-f0-9]{32}", oid)
        ]
        if not clean_ids:
            return
        if not self._drive_ready_for_auto_export():
            return

        eligible: list[str] = []
        for oid in clean_ids:
            if self._is_guest_output(oid, check_active_task=check_active_task):
                continue
            if self._is_output_exported_on_current_drive(oid):
                continue
            eligible.append(oid)
        if not eligible:
            return

        start_worker = False
        with self.lock:
            if (
                self.quiescing
                or self.resetting
                or self.stopping.is_set()
                or self._workflow_auto_release.get("enabled")
            ):
                return
            for oid in eligible:
                if oid not in self._auto_export_queued_ids:
                    self._auto_export_queued_ids.add(oid)
                    self._auto_export_queue.append(oid)
            if self._auto_export_queue and not self._auto_export_active:
                self._auto_export_cancel.clear()
                self._auto_export_idle.clear()
                self._auto_export_active = True
                start_worker = True

        if start_worker:
            try:
                threading.Thread(
                    target=self._run_auto_drive_export_worker,
                    daemon=True,
                ).start()
            except RuntimeError:
                with self.lock:
                    self._auto_export_active = False
                    self._auto_export_idle.set()

    def _drain_auto_drive_exports_for_release(self, *, auto: bool) -> None:
        timeout = max(
            0.0, float(getattr(self, "_auto_export_release_wait_seconds", 15.0))
        )
        if self._auto_export_idle.wait(timeout=timeout):
            return
        if not auto:
            # Keep the worker and remaining queue intact so the user's pending
            # uploads finish while Drive remains mounted; caller can retry or
            # opt into force release.
            raise RuntimeError("作品正在同步至 Google 云盘，请稍后重试或选择强制释放")
        self._auto_export_cancel.set()
        with self.lock:
            self._auto_export_queue.clear()
            self._auto_export_queued_ids.clear()
        self._auto_export_idle.wait(timeout=min(0.5, max(0.05, timeout)))

    def _run_auto_drive_export_worker(self) -> None:
        released = False
        try:
            while True:
                with self.lock:
                    if self._auto_export_cancel.is_set() or self.stopping.is_set():
                        self._auto_export_queue.clear()
                        self._auto_export_queued_ids.clear()
                        self._auto_export_active = False
                        self._auto_export_idle.set()
                        released = True
                        return
                    if not self._auto_export_queue:
                        self._auto_export_active = False
                        self._auto_export_idle.set()
                        released = True
                        return
                    oid = self._auto_export_queue.popleft()
                    self._auto_export_queued_ids.discard(oid)
                self._auto_export_single_output(oid)
                with self.lock:
                    if not self.quiescing and not self.stopping.is_set():
                        self.last_active = max(self.last_active, time.time())
        finally:
            if not released:
                with self.lock:
                    self._auto_export_active = False
                    self._auto_export_idle.set()

    def _auto_export_single_output(self, output_id: str) -> None:
        if self._auto_export_cancel.is_set() or self.stopping.is_set():
            return
        if self._is_guest_output(output_id):
            return
        if not self._drive_ready_for_auto_export():
            return
        retry_delays = tuple(
            max(0.0, float(d))
            for d in (getattr(self, "_workflow_drive_sync_retry_delays", (0.3, 0.7)) or ())
        )
        max_attempts = 1 + len(retry_delays)
        last_err = ""
        for attempt in range(max_attempts):
            if self._auto_export_cancel.is_set() or self.stopping.is_set():
                return
            try:
                self._export_comfy_output_to_drive_core(
                    output_id, reuse_exported=True, auto_mode=True
                )
                return
            except Exception as exc:
                last_err = _scrub_secret_text(str(exc) or type(exc).__name__)
                if attempt + 1 < max_attempts:
                    delay = retry_delays[attempt]
                    if delay > 0 and self._auto_export_cancel.wait(timeout=delay):
                        return
        if not last_err or self._auto_export_cancel.is_set() or self.stopping.is_set():
            return
        fname = output_id
        task_id = ""
        with self.comfy.store.lock:
            item = self.comfy.store.outputs.get(output_id)
            if isinstance(item, dict):
                fname = str(item.get("filename") or output_id)
                task_id = str(item.get("task_id") or "").strip()
        warn_msg = (
            f"作品「{fname}」自动同步至 Google 云盘失败（{last_err}），"
            f"已保留在远端实例，请稍后手动导出或检查云盘连接"
        )
        if task_id:
            with self.lock:
                origin_task = self.tasks.get(task_id)
            if origin_task is not None:
                with origin_task.lock:
                    if not origin_task.drive_sync_warning:
                        origin_task.drive_sync_warning = warn_msg
                origin_task.note(warn_msg, "warning")

    def _export_comfy_output_to_drive_core(
        self,
        output_id: str,
        *,
        reuse_exported: bool,
        auto_mode: bool,
    ) -> dict | None:
        with self._comfy_output_export_lock:
            if auto_mode:
                if (
                    self._auto_export_cancel.is_set()
                    or self.stopping.is_set()
                    or self.resetting
                ):
                    return None
                if not self._drive_ready_for_auto_export():
                    return None
            else:
                with self.lock:
                    if self.quiescing or self.stopping.is_set():
                        raise ColabOneConflictError("实例正在准备释放")
                    if self.resetting:
                        raise ColabOneConflictError("实例正在重置，请稍候")
                if not self.drive.available():
                    raise ValueError("当前实例尚未连接 Google 云盘，请先完成云盘授权与挂载")
            current_mode = str(getattr(self.drive, "mode", "disabled") or "disabled")

            with self.comfy.store.lock:
                item = self.comfy.store.outputs.get(output_id)
                if not isinstance(item, dict):
                    if auto_mode:
                        return None
                    raise KeyError(output_id)
                ext = item["extension"]
                filename = item["filename"]
                sha256 = item["sha256"]
                size = int(item["size"])
                task_id = str(item.get("task_id") or "").strip()
                item_exported = bool(item.get("drive_exported"))
                item_drive_path = str(item.get("drive_path") or "").strip()
                item_drive_folder = str(item.get("drive_folder") or "").strip()
                item_drive_file_id = str(item.get("drive_file_id") or "").strip()
                item_drive_link = str(item.get("drive_web_view_link") or "").strip()
                item_drive_mode = str(item.get("drive_mode") or "").strip()
                src_path = self.comfy.store.outputs_dir / f"{output_id}.{ext}"
                if src_path.is_symlink():
                    if auto_mode:
                        return None
                    raise ValueError("作品不能是符号链接")
                if not src_path.is_file():
                    if auto_mode:
                        return None
                    raise KeyError(output_id)

            backend_id = self._current_drive_backend_identity()
            if reuse_exported and item_exported and item_drive_path:
                with self.lock:
                    exported_backend = self._auto_export_backend_by_id.get(output_id)
                if exported_backend == backend_id:
                    exported_name = item_drive_path.rsplit("/", 1)[-1].strip() or filename
                    default_folder = f"{backend_id[1]}/outputs"
                    cached_payload: dict = {
                        "id": output_id,
                        "ok": True,
                        "already_exists": True,
                        "filename": exported_name,
                        "remote_folder": item_drive_folder or default_folder,
                        "drive_path": item_drive_path,
                        "size": size,
                        "mode": item_drive_mode or current_mode,
                    }
                    if item_drive_file_id:
                        cached_payload["drive_file_id"] = item_drive_file_id
                    if item_drive_link:
                        cached_payload["drive_web_view_link"] = item_drive_link
                    if task_id:
                        cached_payload["task_id"] = task_id
                    return cached_payload

            try:
                result = self.drive.export_output_file(
                    src_path,
                    filename=filename,
                    output_id=output_id,
                    extension=ext,
                    expected_sha256=sha256,
                    expected_size=size,
                )
            except FileNotFoundError:
                if auto_mode:
                    return None
                raise KeyError(output_id) from None

            with self.lock:
                skip_meta_mutation = bool(
                    self.resetting
                    or self.stopping.is_set()
                    or self.release_prepared
                    or (not auto_mode and self.quiescing)
                )
            if not skip_meta_mutation:
                updated_rec = self.comfy.store.mark_output_drive_exported(
                    output_id,
                    drive_path=str(result.get("drive_path") or ""),
                    drive_folder=str(result.get("remote_folder") or ""),
                    drive_file_id=str(result.get("drive_file_id") or ""),
                    drive_web_view_link=str(result.get("drive_web_view_link") or ""),
                    drive_mode=str(result.get("mode") or current_mode),
                )
                if updated_rec is not None:
                    with self.lock:
                        if not (
                            self.resetting
                            or self.stopping.is_set()
                            or self.release_prepared
                            or (not auto_mode and self.quiescing)
                        ):
                            self._auto_export_backend_by_id[output_id] = backend_id
                            if len(self._auto_export_backend_by_id) > 2000:
                                oldest_key = next(iter(self._auto_export_backend_by_id))
                                if oldest_key != output_id:
                                    self._auto_export_backend_by_id.pop(oldest_key, None)
                            self._mark_dirty("comfy_output:" + output_id)

            payload = {"id": output_id, **result}
            if task_id:
                payload["task_id"] = task_id
            return payload

    def export_comfy_output_to_drive(
        self, output_id: str, *, reuse_exported: bool = False
    ) -> dict:
        if not isinstance(output_id, str) or not re.fullmatch(r"[a-f0-9]{32}", output_id):
            raise ValueError("产物编号不合法")
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            self._manual_export_active += 1
            self._manual_export_idle.clear()
        try:
            self.touch(hold_seconds=210)
            with self.comfy.store.lock:
                item = self.comfy.store.outputs[output_id]
                ext = item["extension"]
                src_path = self.comfy.store.outputs_dir / f"{output_id}.{ext}"
                if src_path.is_symlink():
                    raise ValueError("作品不能是符号链接")
                if not src_path.is_file():
                    raise KeyError(output_id)

            if not self.drive.available():
                if self.drive.configured():
                    self.connect_drive()
            if not self.drive.available():
                raise ValueError("当前实例尚未连接 Google 云盘，请先完成云盘授权与挂载")

            payload = self._export_comfy_output_to_drive_core(
                output_id, reuse_exported=reuse_exported, auto_mode=False
            )
            self.touch()
            return payload or {"id": output_id, "ok": False}
        finally:
            with self.lock:
                self._manual_export_active = max(0, self._manual_export_active - 1)
                if self._manual_export_active == 0:
                    self._manual_export_idle.set()

    def _restore_from_drive(self) -> bool:
        stage_dir = Path(tempfile.mkdtemp(prefix=".drive-pull-", dir=self.root))
        try:
            pull_fn = self.drive.pull_workspace
            if getattr(pull_fn, "__func__", None) is ColabOneDrive.pull_workspace:
                pulled = pull_fn(stage_dir, skip_existing_local_outputs=True)
            else:
                pulled = pull_fn(stage_dir)
            if not pulled:
                return False
            pulled_models = []
            if (stage_dir / "models.json").is_file():
                try:
                    raw_pulled = json.loads(
                        (stage_dir / "models.json").read_text(encoding="utf-8")
                    )
                except (OSError, ValueError):
                    raw_pulled = []
                if isinstance(raw_pulled, list):
                    for raw_model in raw_pulled:
                        try:
                            pulled_models.append(ModelSpec.model_validate(raw_model))
                        except ValueError:
                            continue
            with self.lock:
                local_changed = False
                for m in pulled_models:
                    if m.id not in self.models:
                        self.models[m.id] = m
                        local_changed = True
                    elif (
                        m.id not in self._local_api_id_overrides
                        and m.api_id
                        and m.files == self.models[m.id].files
                        and getattr(m, "kind", "chat")
                        == getattr(self.models[m.id], "kind", "chat")
                        and self.models[m.id].api_id != m.api_id
                    ):
                        self.models[m.id] = self.models[m.id].model_copy(
                            update={"api_id": m.api_id}
                        )
                        local_changed = True
                if local_changed:
                    atomic_json(
                        self.root / "models.json",
                        [x.model_dump() for x in self.models.values()],
                    )
            with self.comfy.store.lock:
                workflows_stage = stage_dir / "workflows"
                if workflows_stage.is_dir():
                    dst_workflows = self.root / "workflows"
                    local_wf_trash = dst_workflows / ".trash"
                    if not dst_workflows.is_symlink():
                        dst_workflows.mkdir(parents=True, exist_ok=True)
                        for wf_path in workflows_stage.glob("*.json"):
                            try:
                                if wf_path.is_symlink() or not wf_path.is_file():
                                    continue
                                raw_wf = json.loads(wf_path.read_text(encoding="utf-8"))
                                if not isinstance(raw_wf, dict):
                                    continue
                                raw_wf["source"] = "custom"
                                remote_data = WorkflowTemplate.model_validate(
                                    raw_wf
                                ).model_dump()
                                if (
                                    remote_data["id"] != wf_path.stem
                                    or remote_data["id"] in self.comfy.store.builtins
                                ):
                                    continue
                                dst_wf = dst_workflows / wf_path.name
                                if dst_wf.is_symlink():
                                    continue
                                if (
                                    not dst_wf.exists()
                                    and local_wf_trash.is_dir()
                                    and not local_wf_trash.is_symlink()
                                    and (local_wf_trash / wf_path.name).exists()
                                ):
                                    continue
                                if dst_wf.is_file():
                                    local_data = json.loads(
                                        dst_wf.read_text(encoding="utf-8")
                                    )
                                    if local_data.get(
                                        "updated_at", 0
                                    ) >= remote_data.get("updated_at", 0):
                                        continue
                                atomic_json(dst_wf, remote_data)
                            except (OSError, ValueError, KeyError):
                                continue
                outputs_stage = stage_dir / "comfyui-outputs"
                if outputs_stage.is_dir():
                    dst_outputs = self.root / "comfyui-outputs"
                    local_out_trash = dst_outputs / ".trash"
                    if not dst_outputs.is_symlink():
                        dst_outputs.mkdir(parents=True, exist_ok=True)
                        for meta_path in outputs_stage.glob("*.json"):
                            try:
                                if meta_path.is_symlink() or not meta_path.is_file():
                                    continue
                                rec = WorkflowOutputRecord.model_validate_json(
                                    meta_path.read_text(encoding="utf-8")
                                ).model_dump()
                                ident = rec["id"]
                                ext = rec["extension"]
                                asset_src = outputs_stage / f"{ident}.{ext}"
                                dst_asset = dst_outputs / asset_src.name
                                dst_meta = dst_outputs / meta_path.name
                                has_staged_asset = (
                                    asset_src.is_file()
                                    and not asset_src.is_symlink()
                                    and asset_src.stat().st_size == rec["size"]
                                )
                                has_local_asset = (
                                    dst_asset.is_file()
                                    and not dst_asset.is_symlink()
                                    and dst_asset.stat().st_size == rec["size"]
                                )
                                if ident != meta_path.stem or (
                                    not has_staged_asset and not has_local_asset
                                ):
                                    continue
                                if (
                                    local_out_trash.is_dir()
                                    and not local_out_trash.is_symlink()
                                    and (
                                        (local_out_trash / meta_path.name).exists()
                                        or (local_out_trash / asset_src.name).exists()
                                    )
                                ):
                                    continue
                                if (
                                    has_staged_asset
                                    and not dst_asset.exists()
                                    and not dst_asset.is_symlink()
                                ):
                                    try:
                                        os.replace(asset_src, dst_asset)
                                    except OSError as exc:
                                        if exc.errno == errno.EXDEV:
                                            shutil.copy2(asset_src, dst_asset)
                                        else:
                                            raise
                                if not dst_meta.exists() and not dst_meta.is_symlink():
                                    atomic_json(dst_meta, rec)
                            except (OSError, ValueError, KeyError):
                                continue
                self.comfy.store.reload_from_disk()
            self._merge_live_avatars_stage(stage_dir / "live-avatars")
            self._merge_live_driving_motions_stage(stage_dir / "live-driving-motions")
            self.drive_restored = True
            self._drive_restored_backend = self._current_drive_backend_identity()
            return True
        finally:
            shutil.rmtree(stage_dir, ignore_errors=True)

    def _merge_live_avatars_stage(self, avatars_stage: Path) -> None:
        if not avatars_stage.is_dir() or avatars_stage.is_symlink():
            return
        dst_root = self.root / "live-avatars"
        if dst_root.is_symlink():
            return
        dst_root.mkdir(parents=True, exist_ok=True)
        local_trash = dst_root / ".trash"

        def _is_skip(name: str) -> bool:
            return name.startswith(".") or ".part" in name or ".tmp" in name

        def _copy_if_newer_file(src_file: Path, dst_file: Path) -> None:
            if src_file.is_symlink() or not src_file.is_file() or dst_file.is_symlink():
                return
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            if dst_file.is_file():
                try:
                    if dst_file.stat().st_mtime >= src_file.stat().st_mtime:
                        return
                except OSError:
                    pass
            tmp = dst_file.parent / f".co-restore-{uuid.uuid4().hex[:8]}.tmp"
            try:
                shutil.copy2(src_file, tmp)
                os.replace(tmp, dst_file)
            except OSError:
                tmp.unlink(missing_ok=True)

        def _merge_asset_files(
            src_dir: Path, dst_dir: Path, depth: int = 5, *, is_avatar_root: bool = False
        ) -> None:
            if depth < 0 or src_dir.is_symlink() or dst_dir.is_symlink():
                return
            dst_dir.mkdir(parents=True, exist_ok=True)
            for child in src_dir.iterdir():
                if _is_skip(child.name) or child.is_symlink():
                    continue
                if is_avatar_root and child.name in ("manifest.json", "assets_meta.json"):
                    continue
                target = dst_dir / child.name
                if child.is_dir():
                    if depth > 0:
                        _merge_asset_files(child, target, depth - 1)
                elif child.is_file():
                    _copy_if_newer_file(child, target)

        with self._live_lifecycle_lock:
            for item in avatars_stage.iterdir():
                if _is_skip(item.name) or item.is_symlink() or not item.is_dir():
                    continue
                if not _LIVE_ID_RE.fullmatch(item.name):
                    continue
                if (
                    local_trash.is_dir()
                    and not local_trash.is_symlink()
                    and (local_trash / item.name).exists()
                ):
                    continue

                # Validate staged manifest.json before touching local avatar files.
                staged_manifest_path = item / "manifest.json"
                if (
                    staged_manifest_path.is_symlink()
                    or not staged_manifest_path.is_file()
                ):
                    continue
                try:
                    raw_manifest = json.loads(
                        staged_manifest_path.read_text(encoding="utf-8")
                    )
                    validated_manifest = ColabOneLiveAvatarManifest.model_validate(
                        raw_manifest
                    ).model_dump()
                except (OSError, ValueError, TypeError):
                    continue
                if validated_manifest.get("id") != item.name:
                    continue

                with self.live.lock:
                    if (
                        local_trash.is_dir()
                        and not local_trash.is_symlink()
                        and (local_trash / item.name).exists()
                    ):
                        continue
                    dst_dir = dst_root / item.name
                    if dst_dir.is_symlink():
                        continue
                    dst_dir.mkdir(parents=True, exist_ok=True)

                    # 1. Copy binary/media assets first so manifest never references missing files.
                    _merge_asset_files(item, dst_dir, is_avatar_root=True)

                    # 2. Merge assets_meta.json per-entry by entry updated_at.
                    staged_meta_path = item / "assets_meta.json"
                    dst_meta_path = dst_dir / "assets_meta.json"
                    if (
                        staged_meta_path.is_file()
                        and not staged_meta_path.is_symlink()
                        and not dst_meta_path.is_symlink()
                    ):
                        try:
                            remote_meta = json.loads(
                                staged_meta_path.read_text(encoding="utf-8")
                            )
                        except (OSError, ValueError):
                            remote_meta = None
                        if isinstance(remote_meta, dict):
                            local_meta: dict = {}
                            if dst_meta_path.is_file():
                                try:
                                    parsed_local = json.loads(
                                        dst_meta_path.read_text(encoding="utf-8")
                                    )
                                    if isinstance(parsed_local, dict):
                                        local_meta = dict(parsed_local)
                                except (OSError, ValueError):
                                    local_meta = {}
                            merged_meta = dict(local_meta)
                            meta_changed = not dst_meta_path.is_file()
                            for rel_key, remote_entry in remote_meta.items():
                                if not isinstance(rel_key, str) or not isinstance(
                                    remote_entry, dict
                                ):
                                    continue
                                try:
                                    safe_rel = validate_colabone_live_relative_path(
                                        rel_key, "素材路径"
                                    )
                                except ValueError:
                                    continue
                                if not safe_rel:
                                    continue
                                existing_entry = merged_meta.get(safe_rel)
                                if not isinstance(existing_entry, dict):
                                    merged_meta[safe_rel] = remote_entry
                                    meta_changed = True
                                else:
                                    try:
                                        local_ts = float(
                                            existing_entry.get("updated_at") or 0.0
                                        )
                                    except (ValueError, TypeError):
                                        local_ts = 0.0
                                    try:
                                        remote_ts = float(
                                            remote_entry.get("updated_at") or 0.0
                                        )
                                    except (ValueError, TypeError):
                                        remote_ts = 0.0
                                    if remote_ts > local_ts:
                                        merged_meta[safe_rel] = remote_entry
                                        meta_changed = True
                            if meta_changed:
                                try:
                                    atomic_json(dst_meta_path, merged_meta)
                                except OSError:
                                    pass

                    # 3. Atomically write validated manifest.json if missing or newer.
                    dst_manifest_path = dst_dir / "manifest.json"
                    if not dst_manifest_path.is_symlink():
                        should_write_manifest = True
                        if dst_manifest_path.is_file():
                            try:
                                local_manifest = json.loads(
                                    dst_manifest_path.read_text(encoding="utf-8")
                                )
                                if isinstance(local_manifest, dict) and float(
                                    local_manifest.get("updated_at") or 0.0
                                ) >= float(validated_manifest.get("updated_at") or 0.0):
                                    should_write_manifest = False
                            except (OSError, ValueError, TypeError):
                                should_write_manifest = True
                        if should_write_manifest:
                            try:
                                atomic_json(dst_manifest_path, validated_manifest)
                            except OSError:
                                pass

            reload_fn = getattr(self.live, "reload_from_disk", None) or getattr(
                self.live, "reload_avatars", None
            )
            if callable(reload_fn):
                try:
                    reload_fn()
                except Exception:
                    pass

    def _merge_live_driving_motions_stage(self, motions_stage: Path) -> None:
        if not motions_stage.is_dir() or motions_stage.is_symlink():
            return
        dst_root = self.root / "live-driving-motions"
        if dst_root.is_symlink():
            return
        dst_root.mkdir(parents=True, exist_ok=True)
        local_trash = dst_root / ".trash"

        def _is_skip(name: str) -> bool:
            return name.startswith(".") or ".part" in name or ".tmp" in name

        def _copy_if_newer_file(src_file: Path, dst_file: Path) -> None:
            if src_file.is_symlink() or not src_file.is_file() or dst_file.is_symlink():
                return
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            if dst_file.is_file():
                try:
                    if dst_file.stat().st_mtime >= src_file.stat().st_mtime:
                        return
                except OSError:
                    pass
            tmp = dst_file.parent / f".co-restore-{uuid.uuid4().hex[:8]}.tmp"
            try:
                shutil.copy2(src_file, tmp)
                os.replace(tmp, dst_file)
            except OSError:
                tmp.unlink(missing_ok=True)

        with self._live_lifecycle_lock:
            for item in motions_stage.iterdir():
                if _is_skip(item.name) or item.is_symlink() or not item.is_dir():
                    continue
                if not _LIVE_ID_RE.fullmatch(item.name):
                    continue
                if (
                    local_trash.is_dir()
                    and not local_trash.is_symlink()
                    and (local_trash / item.name).exists()
                ):
                    continue

                staged_meta_path = item / "meta.json"
                if staged_meta_path.is_symlink() or not staged_meta_path.is_file():
                    continue
                try:
                    raw_meta = json.loads(staged_meta_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if not isinstance(raw_meta, dict) or raw_meta.get("id") != item.name:
                    continue
                label = str(raw_meta.get("label") or "").strip()
                if not label:
                    continue
                try:
                    clip_rel = validate_colabone_live_relative_path(
                        str(raw_meta.get("clip_path") or ""), "驱动视频路径"
                    )
                    bgm_rel = validate_colabone_live_relative_path(
                        str(raw_meta.get("bgm_path") or ""), "驱动背景音乐路径"
                    )
                except ValueError:
                    continue
                if not clip_rel:
                    continue
                staged_clip = item / clip_rel
                if staged_clip.is_symlink() or not staged_clip.is_file():
                    continue
                raw_meta["clip_path"] = clip_rel
                raw_meta["bgm_path"] = bgm_rel

                with self.live.lock:
                    if (
                        local_trash.is_dir()
                        and not local_trash.is_symlink()
                        and (local_trash / item.name).exists()
                    ):
                        continue
                    dst_dir = dst_root / item.name
                    if dst_dir.is_symlink():
                        continue
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    for child in item.iterdir():
                        if _is_skip(child.name) or child.is_symlink():
                            continue
                        if child.name == "meta.json":
                            continue
                        if child.is_file():
                            _copy_if_newer_file(child, dst_dir / child.name)
                    dst_meta_path = dst_dir / "meta.json"
                    if not dst_meta_path.is_symlink():
                        should_write_meta = True
                        if dst_meta_path.is_file():
                            try:
                                local_meta = json.loads(
                                    dst_meta_path.read_text(encoding="utf-8")
                                )
                                if isinstance(local_meta, dict) and float(
                                    local_meta.get("updated_at") or 0.0
                                ) >= float(raw_meta.get("updated_at") or 0.0):
                                    should_write_meta = False
                            except (OSError, ValueError, TypeError):
                                should_write_meta = True
                        if should_write_meta:
                            try:
                                atomic_json(dst_meta_path, raw_meta)
                            except OSError:
                                pass

    def _collect_pending_drive_tombstones(self) -> list[tuple[str, str, str, int]]:
        """Collect unreconciled local .trash/ tombstones as (kind, item_id, extra, mtime_ns)."""
        with self.lock:
            reconciled = set(self._reconciled_tombstones)
        pending: list[tuple[str, str, str, int]] = []

        wf_dir = self.root / "workflows"
        wf_trash = wf_dir / ".trash"
        if wf_trash.is_dir() and not wf_trash.is_symlink():
            for p in wf_trash.glob("*.json"):
                try:
                    if p.is_symlink() or not p.is_file():
                        continue
                    wid = p.stem
                    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", wid):
                        continue
                    if (wf_dir / p.name).exists():
                        continue
                    mtime_ns = p.stat().st_mtime_ns
                    if ("workflow", wid, mtime_ns) not in reconciled:
                        pending.append(("workflow", wid, "", mtime_ns))
                except OSError:
                    continue

        out_dir = self.root / "comfyui-outputs"
        out_trash = out_dir / ".trash"
        if out_trash.is_dir() and not out_trash.is_symlink():
            grouped_exts: dict[str, tuple[str, int]] = {}
            for p in out_trash.iterdir():
                try:
                    if p.is_symlink() or not p.is_file():
                        continue
                    name = p.name
                    if "." not in name:
                        continue
                    oid, ext = name.rsplit(".", 1)
                    ext = ext.lower()
                    if not re.fullmatch(r"[a-f0-9]{32}", oid) or not re.fullmatch(
                        r"[a-z0-9]{1,10}", ext
                    ):
                        continue
                    if (out_dir / f"{oid}.json").exists() or (
                        ext != "json" and (out_dir / f"{oid}.{ext}").exists()
                    ):
                        continue
                    mtime_ns = p.stat().st_mtime_ns
                    prev = grouped_exts.get(oid)
                    if prev is None:
                        grouped_exts[oid] = (ext, mtime_ns)
                    elif prev[0] == "json" and ext != "json":
                        grouped_exts[oid] = (ext, max(prev[1], mtime_ns))
                    else:
                        grouped_exts[oid] = (prev[0], max(prev[1], mtime_ns))
                except OSError:
                    continue
            for oid, (ext, mtime_ns) in grouped_exts.items():
                if ext == "json":
                    try:
                        meta_raw = json.loads(
                            (out_trash / f"{oid}.json").read_text(encoding="utf-8")
                        )
                        if isinstance(meta_raw, dict):
                            cand_ext = str(meta_raw.get("extension") or "").lstrip(".").lower()
                            if re.fullmatch(r"[a-z0-9]{1,10}", cand_ext):
                                ext = cand_ext
                    except (OSError, ValueError):
                        pass
                if (out_dir / f"{oid}.json").exists() or (
                    ext and ext != "json" and (out_dir / f"{oid}.{ext}").exists()
                ):
                    continue
                if ("comfy_output", oid, mtime_ns) not in reconciled:
                    pending.append(("comfy_output", oid, ext, mtime_ns))

        for kind, folder in (
            ("live_avatar", "live-avatars"),
            ("live_driving_motion", "live-driving-motions"),
        ):
            base_dir = self.root / folder
            trash_dir = base_dir / ".trash"
            if trash_dir.is_dir() and not trash_dir.is_symlink():
                for p in trash_dir.iterdir():
                    try:
                        if p.is_symlink() or p.name.startswith("."):
                            continue
                        item_id = p.name
                        if not _LIVE_ID_RE.fullmatch(item_id):
                            continue
                        if (base_dir / item_id).exists():
                            continue
                        mtime_ns = p.stat().st_mtime_ns
                        if (kind, item_id, mtime_ns) not in reconciled:
                            pending.append((kind, item_id, "", mtime_ns))
                    except OSError:
                        continue

        return pending

    def _has_pending_drive_tombstones(self) -> bool:
        return bool(self._collect_pending_drive_tombstones())

    def _reconcile_drive_tombstones(self) -> bool:
        pending = self._collect_pending_drive_tombstones()
        if not pending:
            return True
        all_ok = True
        for kind, item_id, extra, mtime_ns in pending:
            recreated = False
            try:
                if kind == "workflow":
                    wf_dir = self.root / "workflows"
                    wf_trash = wf_dir / ".trash"
                    wf_tombstone = wf_trash / f"{item_id}.json"
                    wf_live = wf_dir / f"{item_id}.json"
                    if (
                        wf_live.exists()
                        or wf_trash.is_symlink()
                        or wf_tombstone.is_symlink()
                        or not wf_tombstone.exists()
                    ):
                        continue
                    res = self.drive.remove_remote_workflow(item_id)
                    if wf_live.exists():
                        recreated = True
                elif kind == "comfy_output":
                    out_dir = self.root / "comfyui-outputs"
                    out_trash = out_dir / ".trash"
                    has_live = (out_dir / f"{item_id}.json").exists() or (
                        bool(extra)
                        and extra != "json"
                        and (out_dir / f"{item_id}.{extra}").exists()
                    )
                    has_tombstone = (
                        not out_trash.is_symlink()
                        and out_trash.is_dir()
                        and (
                            (
                                (out_trash / f"{item_id}.json").exists()
                                and not (out_trash / f"{item_id}.json").is_symlink()
                            )
                            or (
                                bool(extra)
                                and extra != "json"
                                and (out_trash / f"{item_id}.{extra}").exists()
                                and not (out_trash / f"{item_id}.{extra}").is_symlink()
                            )
                        )
                    )
                    if has_live or not has_tombstone:
                        continue
                    res = self.drive.remove_remote_comfy_output(item_id, extra)
                    if (out_dir / f"{item_id}.json").exists() or (
                        bool(extra)
                        and extra != "json"
                        and (out_dir / f"{item_id}.{extra}").exists()
                    ):
                        recreated = True
                elif kind == "live_avatar":
                    av_dir = self.root / "live-avatars"
                    av_trash = av_dir / ".trash"
                    av_tombstone = av_trash / item_id
                    av_live = av_dir / item_id
                    if (
                        av_live.exists()
                        or av_trash.is_symlink()
                        or av_tombstone.is_symlink()
                        or not av_tombstone.exists()
                    ):
                        continue
                    res = self.drive.trash_live_avatar(item_id)
                    if av_live.exists():
                        recreated = True
                elif kind == "live_driving_motion":
                    mo_dir = self.root / "live-driving-motions"
                    mo_trash = mo_dir / ".trash"
                    mo_tombstone = mo_trash / item_id
                    mo_live = mo_dir / item_id
                    if (
                        mo_live.exists()
                        or mo_trash.is_symlink()
                        or mo_tombstone.is_symlink()
                        or not mo_tombstone.exists()
                    ):
                        continue
                    res = self.drive.trash_live_driving_motion(item_id)
                    if mo_live.exists():
                        recreated = True
                else:
                    res = True
            except Exception:
                res = False
            if recreated:
                dirty_key = (
                    f"workflow:{item_id}"
                    if kind == "workflow"
                    else (
                        f"comfy_output:{item_id}"
                        if kind == "comfy_output"
                        else (
                            "live-avatars"
                            if kind == "live_avatar"
                            else "live-driving-motions"
                        )
                    )
                )
                self._mark_dirty(dirty_key)
                all_ok = False
            elif res is False:
                all_ok = False
            else:
                with self.lock:
                    self._reconciled_tombstones.add((kind, item_id, mtime_ns))
        return all_ok

    def _sync_to_drive(self) -> bool:
        if not self.drive.available():
            if not getattr(self.drive, "error", ""):
                self.drive.error = "Google 云盘连接已断开，请重新挂载后再试"
            return False
        with self.lock:
            snapshot = dict(self._dirty_seq)
        tombstones = self._collect_pending_drive_tombstones()
        if not snapshot and not tombstones:
            return True
        if snapshot:
            if not self.drive.push_workspace():
                return False
        tombstones_ok = self._reconcile_drive_tombstones()
        if not tombstones_ok:
            if not getattr(self.drive, "error", ""):
                self.drive.error = "清理 Google 云盘已删除项失败，请稍后重试"
            return False
        with self.lock:
            for k, seq in snapshot.items():
                if self._dirty_seq.get(k) == seq:
                    self._dirty_seq.pop(k, None)
        return True

    def _is_colab_vm_environment(self) -> bool:
        """Return True only when operating on a real Colab VM root (/content/...)."""
        if os.name == "nt":
            return False
        try:
            root_abs = os.path.abspath(str(self.root))
        except OSError:
            return False
        return root_abs.startswith("/content/")

    def _collect_reset_disk_targets(self) -> list[tuple[str, Path, bool]]:
        """Return ``(category, path, recreate_empty_dir)`` tuples for full instance reset.

        Never includes control-plane files, Drive credentials/mounts, models.json,
        workflows, live-avatars manifests, or live-driving-motions.
        """
        targets: list[tuple[str, Path, bool]] = [
            ("llm_models", self.models_dir, True),
            ("llm_drafters", self.root / "drafters", False),
            ("llm_engines", self.root / "engine", False),
            ("llm_engines", self.root / "engine.log", False),
            ("comfyui_models", self.root / "comfyui-models", True),
            ("comfyui_engine", self.root / "comfyui", False),
            ("comfyui_engine", self.root / "comfyui-packs", False),
            ("comfyui_engine", self.root / "comfyui.log", False),
            ("comfyui_engine", self.root / "comfyui-install.log", False),
            ("comfyui_engine", self.root / "comfyui-sageattention-build.log", False),
            ("comfyui_engine", self.root / "extra_model_paths.yaml", False),
            ("comfyui_scratch", self.root / "comfyui-inputs", True),
            ("comfyui_scratch", self.root / "comfyui-io-in", True),
            ("comfyui_scratch", self.root / "comfyui-io-out", True),
            ("comfyui_scratch", self.root / "comfyui-work", False),
            ("wheel_cache", self.root / "wheel-cache", False),
            ("wheel_cache", self.root / "wheel-build", False),
            ("tts_engines", self.root / "tts-engines", False),
            ("tts_engines", self.root / "tts-envs", False),
            ("avatar_engines", self.root / "avatar_native", False),
            ("avatar_engines", self.root / "avatar-engines", False),
            ("anime_sfx", self.root / "anime-sfx", False),
            ("media_cache", self.root / "cache", False),
            ("live_studio", self.root / "live-cache", False),
            ("live_studio", self.root / "live-envs", False),
            ("live_studio", self.root / "engines", False),
        ]

        # Ephemeral GPU caches nested inside preserved live-avatars directories.
        avatars_root = self.root / "live-avatars"
        if avatars_root.is_dir() and not avatars_root.is_symlink():
            try:
                for av_dir in avatars_root.iterdir():
                    if av_dir.is_symlink() or not av_dir.is_dir() or av_dir.name == ".trash":
                        continue
                    for cache_name in (".musetalk_cache", ".trt_cache"):
                        cand = av_dir / cache_name
                        if cand.exists() and not cand.is_symlink():
                            targets.append(("live_studio", cand, False))
            except OSError:
                pass

        # Leftover root-level staging/deleting scratch directories and per-pack logs.
        try:
            for entry in self.root.iterdir():
                if entry.is_symlink():
                    continue
                if entry.name.startswith((".deleting-", ".drive-pull-")):
                    targets.append(("scratch", entry, False))
                elif entry.name.startswith("comfyui-pack-") and entry.name.endswith(".log"):
                    targets.append(("comfyui_engine", entry, False))
        except OSError:
            pass

        # Real Colab VM host temp/cache directories created during model/engine setup.
        if self._is_colab_vm_environment():
            tmp_dir = Path("/tmp")
            if tmp_dir.is_dir():
                try:
                    for entry in tmp_dir.iterdir():
                        if entry.is_symlink():
                            continue
                        if entry.name.startswith(("colabone-", "co_ae_", "torchinductor_")):
                            targets.append(("temp_cache", entry, False))
                except OSError:
                    pass
            try:
                home_cache = Path.home() / ".cache"
            except (OSError, RuntimeError):
                home_cache = None
            if home_cache is not None and home_cache.is_dir() and not home_cache.is_symlink():
                for sub_name in ("huggingface", "pip", "torch", "uv"):
                    cand = home_cache / sub_name
                    if cand.exists() and not cand.is_symlink():
                        targets.append(("temp_cache", cand, False))

        return targets

    @staticmethod
    def _safe_reset_path_bytes(path: Path) -> int:
        from server.disk_reclaim import _safe_dir_stats

        size_bytes, _ = _safe_dir_stats(path)
        return max(0, int(size_bytes))

    @staticmethod
    def _rmtree_safe(target: Path) -> None:
        """Remove a directory tree, retrying chmod on read-only entries without following symlinks."""
        def _fix_readonly(func, failed_path, _exc) -> None:
            p = Path(failed_path)
            if p.is_symlink():
                return
            try:
                parent = p.parent
                if not parent.is_symlink() and parent.is_dir():
                    os.chmod(parent, os.stat(parent).st_mode | 0o700)
                os.chmod(p, os.stat(p).st_mode | 0o700)
                func(failed_path)
            except OSError:
                pass

        try:
            shutil.rmtree(target, onexc=_fix_readonly)
        except TypeError:
            shutil.rmtree(target, onerror=_fix_readonly)
        except OSError:
            shutil.rmtree(target, ignore_errors=True)

    @classmethod
    def _safe_remove_reset_path(cls, path: Path, *, recreate_dir: bool = False) -> bool:
        """Remove a file or directory safely without following symlinks."""
        if path.is_symlink():
            try:
                path.unlink(missing_ok=True)
                if recreate_dir:
                    path.mkdir(parents=True, exist_ok=True)
                return True
            except OSError:
                return False
        if not path.exists():
            if recreate_dir:
                try:
                    path.mkdir(parents=True, exist_ok=True)
                except OSError:
                    pass
            return False
        if path.is_file():
            try:
                if not os.access(path, os.W_OK):
                    os.chmod(path, os.stat(path).st_mode | 0o600)
                path.unlink(missing_ok=True)
                return not path.exists()
            except OSError:
                return False
        if not path.is_dir():
            return False

        removed_any = False
        if recreate_dir:
            try:
                entries = list(path.iterdir())
            except OSError:
                entries = []
            for child in entries:
                if child.is_symlink() or child.is_file():
                    try:
                        if not child.is_symlink() and not os.access(child, os.W_OK):
                            os.chmod(child, os.stat(child).st_mode | 0o600)
                        child.unlink(missing_ok=True)
                        if not child.exists() and not child.is_symlink():
                            removed_any = True
                    except OSError:
                        pass
                elif child.is_dir():
                    trash = path / f".deleting-reset-{uuid.uuid4().hex[:8]}"
                    try:
                        os.replace(child, trash)
                        cls._rmtree_safe(trash)
                        removed_any = True
                    except OSError:
                        cls._rmtree_safe(child)
                        if not child.exists():
                            removed_any = True
            path.mkdir(parents=True, exist_ok=True)
            return removed_any

        trash = path.parent / f".deleting-reset-{path.name}-{uuid.uuid4().hex[:8]}"
        try:
            os.replace(path, trash)
            cls._rmtree_safe(trash)
            return True
        except OSError:
            cls._rmtree_safe(path)
            return not path.exists()

    def _clear_runtime_outputs_without_tombstone(self) -> int:
        """Delete VM-local ComfyUI outputs without creating Drive .trash tombstones."""
        self._auto_export_cancel.set()
        with self.lock:
            self._auto_export_queue.clear()
            self._auto_export_queued_ids.clear()
        idle_now = self._auto_export_idle.wait(timeout=5.0)
        self._manual_export_idle.wait(timeout=5.0)
        if idle_now:
            self._auto_export_cancel.clear()

        cleared = 0
        out_dir = self.comfy.store.outputs_dir
        with self._comfy_output_export_lock:
            with self.comfy.store.lock:
                before_count = len(self.comfy.store.outputs)
                if out_dir.is_dir() and not out_dir.is_symlink():
                    try:
                        entries = list(out_dir.iterdir())
                    except OSError:
                        entries = []
                    for entry in entries:
                        if entry.name == ".trash":
                            continue
                        if entry.is_symlink() or entry.is_file():
                            try:
                                if not entry.is_symlink() and not os.access(entry, os.W_OK):
                                    os.chmod(entry, os.stat(entry).st_mode | 0o600)
                                entry.unlink(missing_ok=True)
                            except OSError:
                                pass
                        elif entry.is_dir():
                            self._rmtree_safe(entry)
                self.comfy.store.reload_from_disk()
                cleared = max(0, before_count - len(self.comfy.store.outputs))

            with self.lock:
                for key in [k for k in self._dirty_seq if k.startswith("comfy_output:")]:
                    self._dirty_seq.pop(key, None)
                self._auto_export_backend_by_id.clear()
        return cleared

    def _release_in_process_ml_handles(self) -> None:
        """Best-effort release of any optional in-process ML handles held by server.app."""
        try:
            guard = getattr(getattr(self.comfy, "fashion_tryon", None), "hand_guard", None)
            if guard is not None:
                for attr in (
                    "_detector_fn",
                    "_face_detector_fn",
                    "_pose_detector_fn",
                    "_landmarker",
                    "_face_landmarker",
                    "_pose_landmarker",
                ):
                    handle = getattr(guard, attr, None)
                    if handle is not None:
                        close_fn = getattr(handle, "close", None)
                        if callable(close_fn):
                            try:
                                close_fn()
                            except Exception:
                                pass
                        try:
                            setattr(guard, attr, None)
                        except Exception:
                            pass
        except Exception:
            pass
        try:
            torch_mod = sys.modules.get("torch")
            if torch_mod is not None:
                cuda_mod = getattr(torch_mod, "cuda", None)
                is_init = getattr(cuda_mod, "is_initialized", None)
                empty_cache = getattr(cuda_mod, "empty_cache", None)
                if callable(is_init) and callable(empty_cache) and is_init():
                    empty_cache()
        except Exception:
            pass
        gc.collect()

    @staticmethod
    def _read_proc_state_and_starttime(pid_val: int) -> tuple[str, str]:
        stat_text = Path(f"/proc/{pid_val}/stat").read_text(
            encoding="utf-8", errors="replace"
        )
        rparen = stat_text.rfind(")")
        if rparen < 0:
            raise OSError("unexpected /proc stat format")
        fields = stat_text[rparen + 2 :].split()
        if len(fields) <= 19:
            raise OSError("unexpected /proc stat fields")
        return fields[0], fields[19]

    @classmethod
    def _pid_matches_alive(cls, pid_val: int, orig_starttime: str) -> bool:
        try:
            state, start_ticks = cls._read_proc_state_and_starttime(pid_val)
            return state != "Z" and start_ticks == orig_starttime
        except OSError:
            return False

    def _sweep_orphan_gpu_processes(self) -> int:
        """Terminate any lingering ColabOne-owned GPU compute processes on a Colab VM."""
        if not self._is_colab_vm_environment():
            return 0
        try:
            res = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-compute-apps=pid",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return 0
        if res.returncode != 0:
            return 0

        my_pid = os.getpid()
        parent_pid = os.getppid()
        root_str = os.path.abspath(str(self.root))
        root_bytes = root_str.encode("utf-8", errors="ignore")
        root_pattern = (
            re.compile(re.escape(root_bytes) + rb"(?:[/\x00=:]|$)")
            if root_bytes
            else None
        )
        targets: list[tuple[int, str]] = []
        seen_pids: set[int] = set()
        for raw_line in (res.stdout or "").splitlines():
            clean = raw_line.strip()
            if not clean.isdigit():
                continue
            pid = int(clean)
            if pid <= 1 or pid == my_pid or pid == parent_pid or pid in seen_pids:
                continue
            seen_pids.add(pid)
            try:
                state, start_ticks = self._read_proc_state_and_starttime(pid)
                if state == "Z":
                    continue
            except OSError:
                continue
            try:
                cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
            except OSError:
                cmdline = b""
            try:
                cwd_str = os.readlink(f"/proc/{pid}/cwd")
            except OSError:
                cwd_str = ""
            try:
                environ = Path(f"/proc/{pid}/environ").read_bytes()
            except OSError:
                environ = b""
            owned = (
                (root_pattern is not None and bool(root_pattern.search(cmdline)))
                or (root_pattern is not None and bool(root_pattern.search(environ)))
                or (
                    cwd_str
                    and (cwd_str == root_str or cwd_str.startswith(root_str + "/"))
                )
            )
            if owned:
                targets.append((pid, start_ticks))

        if not targets:
            return 0

        for pid, start_ticks in targets:
            if self._pid_matches_alive(pid, start_ticks):
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if not any(
                self._pid_matches_alive(pid, start_ticks)
                for pid, start_ticks in targets
            ):
                break
            time.sleep(0.1)
        for pid, start_ticks in targets:
            if self._pid_matches_alive(pid, start_ticks):
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
        return len(targets)

    def _reset_subsystems_in_memory(self) -> None:
        """Reset cached in-memory subsystem flags after deep disk cleanup."""
        try:
            with self.comfy.lock:
                self.comfy.state = "stopped"
                self.comfy.error = ""
                self.comfy._loaded_pack_signature = ""
                self.comfy._native_active_pack_id = ""
                self.comfy._queue_cache = (0, 0)
                self.comfy._queue_checked_at = -10.0
                self.comfy.avatar_engines = None
        except Exception:
            pass
        try:
            packs = getattr(self.comfy, "packs", None)
            if packs is not None:
                packs_lock = getattr(packs, "lock", None)
                ctx = packs_lock if packs_lock is not None else nullcontext()
                with ctx:
                    packs.active_pack_id = ""
                    if hasattr(packs, "active_pack_signature"):
                        packs.active_pack_signature = ""
                    if hasattr(packs, "_pending_pip_restart"):
                        packs._pending_pip_restart = False
                clear_restart = getattr(packs, "clear_pending_pip_restart", None)
                if callable(clear_restart):
                    clear_restart()
        except Exception:
            pass
        try:
            tts = getattr(self.comfy, "tts", None)
            if tts is not None:
                tts_lock = getattr(tts, "_lock", None)
                ctx = tts_lock if tts_lock is not None else nullcontext()
                with ctx:
                    checked_envs = getattr(tts, "_checked_envs", None)
                    if isinstance(checked_envs, dict):
                        checked_envs.clear()
        except Exception:
            pass
        try:
            dh = getattr(self.comfy, "digital_human", None)
            if dh is not None and hasattr(dh, "_avatar_engines"):
                dh._avatar_engines = None
        except Exception:
            pass
        try:
            ae = getattr(self.comfy, "audio_extract", None)
            if ae is not None:
                ae_lock = getattr(ae, "_upload_lock", None) or getattr(ae, "_lock", None)
                ctx = ae_lock if ae_lock is not None else nullcontext()
                with ctx:
                    if isinstance(getattr(ae, "_active_uploads", None), dict):
                        ae._active_uploads.clear()
                    if isinstance(getattr(ae, "_completed_uploads", None), dict):
                        ae._completed_uploads.clear()
                    if isinstance(getattr(ae, "_probe_cache", None), dict):
                        ae._probe_cache.clear()
        except Exception:
            pass
        try:
            pub = getattr(self, "public_api", None)
            if pub is not None:
                pub_lock = getattr(pub, "lock", None)
                ctx = pub_lock if pub_lock is not None else nullcontext()
                with ctx:
                    for attr in (
                        "request_history",
                        "logs",
                        "responses",
                        "compaction_cache",
                        "compaction_records",
                        "_unsupported_native_dialects",
                    ):
                        coll = getattr(pub, attr, None)
                        if hasattr(coll, "clear"):
                            coll.clear()
                    if isinstance(getattr(pub, "compaction_stats", None), dict):
                        pub.compaction_stats.update(
                            {"total": 0, "cache_hits": 0, "saved_tokens_total": 0}
                        )
                    pub.completed = 0
                    pub.failed = 0
                    pub.total = 0
                    pub.last_request = 0
                    pub.error = ""
                sched_cond = getattr(pub, "_sched_cond", None)
                if sched_cond is not None:
                    with sched_cond:
                        active_slots = getattr(pub, "_active_slots", None)
                        if isinstance(active_slots, dict):
                            active_slots.clear()
                        wait_queue = getattr(pub, "_wait_queue", None)
                        if hasattr(wait_queue, "clear"):
                            wait_queue.clear()
                        if hasattr(pub, "_sched_gen"):
                            pub._sched_gen = int(getattr(pub, "_sched_gen", 0) or 0) + 1
                        sched_cond.notify_all()
        except Exception:
            pass
        try:
            live = getattr(self, "live", None)
            if live is not None:
                live_lock = getattr(live, "lock", None)
                ctx = live_lock if live_lock is not None else nullcontext()
                with ctx:
                    if hasattr(live, "_error"):
                        live._error = ""
                    if isinstance(getattr(live, "_tokens", None), dict):
                        live._tokens.clear()
                    if isinstance(getattr(live, "_companion_tickets", None), dict):
                        live._companion_tickets.clear()
                    if hasattr(live, "_last_auto_provision"):
                        live._last_auto_provision = False
                    if hasattr(live, "_vram_budget"):
                        live._vram_budget = None
        except Exception:
            pass
        try:
            self.comfy._invalidate_reclaimable_disk_cache()
        except Exception:
            pass
        try:
            self.comfy.store.reload_from_disk()
        except Exception:
            pass

    def preview_reset(self) -> dict:
        """Inspect current GPU/memory/disk/outputs state before resetting this runtime."""
        self._refresh_comfy_queue_if_needed()
        with self.lock:
            if self.quiescing or self.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if self.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            loaded_model = self.loaded
            loaded_model_name = (
                self.models[loaded_model].name
                if loaded_model and loaded_model in self.models
                else (loaded_model or "")
            )
            dirty_count = len(self._dirty_seq)
            tasks = list(self.tasks.values())
            queued_tasks_count = len(self._workflow_queue)
            auto_export_pending = bool(self._auto_export_active or self._auto_export_queue)

        running_tasks_count = 0
        for t in tasks:
            with t.lock:
                st = t.state
            if st == "running":
                running_tasks_count += 1
            elif st == "queued":
                queued_tasks_count = max(queued_tasks_count, 1)

        pub_snap = self.public_api.snapshot()
        comfy_snap = dict(self.comfy.status())
        live_snap = dict(self.live.status())
        comfy_running = bool(comfy_snap.get("running"))
        live_running = bool(live_snap.get("running"))
        if loaded_model and live_running:
            active_engine = "llama+live_studio"
        elif live_running:
            active_engine = "live_studio"
        elif loaded_model:
            active_engine = "llama"
        elif comfy_running:
            active_engine = "comfyui"
        else:
            active_engine = None

        gpu = self.gpu_info()
        try:
            disk_usage = shutil.disk_usage(self.root)
            disk_free_bytes = int(disk_usage.free)
            disk_total_bytes = int(disk_usage.total)
        except OSError:
            disk_free_bytes = 0
            disk_total_bytes = 0

        models_list = self.list_models()
        downloaded_models_count = sum(
            1
            for item in models_list
            if bool(item.get("downloaded")) or int(item.get("cached_bytes") or 0) > 0
        )
        downloaded_models_bytes = self._safe_reset_path_bytes(self.models_dir)

        seen_paths: set[Path] = set()
        reclaimable_disk_bytes = 0
        for _cat, target_path, _recreate in self._collect_reset_disk_targets():
            try:
                key_p = target_path.resolve(strict=False)
            except OSError:
                key_p = target_path
            if key_p in seen_paths:
                continue
            seen_paths.add(key_p)
            reclaimable_disk_bytes += self._safe_reset_path_bytes(target_path)

        outputs = self.comfy.store.list_outputs()
        outputs_count = len(outputs)
        outputs_bytes = sum(max(0, int(item.get("size") or 0)) for item in outputs)
        unsaved_outputs = [
            item
            for item in outputs
            if not bool(item.get("drive_exported"))
            and not str(item.get("drive_file_id") or "").strip()
        ]
        unsaved_outputs_count = len(unsaved_outputs)
        unsaved_outputs_bytes = sum(
            max(0, int(item.get("size") or 0)) for item in unsaved_outputs
        )

        drive_snap = self.drive.status(dirty_count)
        return {
            "runtime_id": self.runtime_id,
            "gpu": gpu,
            "loaded_model": loaded_model,
            "loaded_model_name": loaded_model_name,
            "active_engine": active_engine,
            "public_api_enabled": bool(pub_snap.get("enabled")),
            "comfyui_running": comfy_running,
            "comfyui_installed": bool(comfy_snap.get("installed")),
            "comfyui_canvas_enabled": bool((comfy_snap.get("canvas") or {}).get("enabled")),
            "live_studio_running": live_running,
            "live_has_active_clients": self._live_has_active_clients(),
            "running_tasks_count": running_tasks_count,
            "queued_tasks_count": queued_tasks_count,
            "downloaded_models_count": downloaded_models_count,
            "downloaded_models_bytes": downloaded_models_bytes,
            "reclaimable_disk_bytes": reclaimable_disk_bytes,
            "disk_free_bytes": disk_free_bytes,
            "disk_total_bytes": disk_total_bytes,
            "outputs_count": outputs_count,
            "outputs_bytes": outputs_bytes,
            "unsaved_outputs_count": unsaved_outputs_count,
            "unsaved_outputs_bytes": unsaved_outputs_bytes,
            "drive_connected": bool(drive_snap.get("connected")),
            "drive_pending": int(drive_snap.get("pending") or 0),
            "drive_mode": str(drive_snap.get("mode") or "disabled"),
            "auto_export_pending": auto_export_pending,
        }

    def reset_instance(self, *, keep_outputs: bool = False) -> dict:
        """Reset this GPU instance in place without releasing the Colab VM lease.

        Stops all inference/workflow/live/API services, frees VRAM & RAM, and wipes
        downloaded models, engines, isolated virtualenvs, and temporary caches.
        Never creates Google Drive `.trash` tombstones or modifies cloud files.
        """
        if not self._reset_lock.acquire(blocking=False):
            raise ColabOneConflictError("实例正在重置，请稍候")

        warnings: list[str] = []
        cleaned_categories: list[str] = []
        cleaned_set: set[str] = set()
        cleared_outputs_count = 0
        swept_gpu_pids = 0

        try:
            with self.lock:
                if self.quiescing or self.stopping.is_set():
                    raise ColabOneConflictError("实例正在准备释放")
                self.resetting = True
                self._pending_workflow_auto_release = False
                self._workflow_auto_release["enabled"] = False
                self._workflow_auto_release["state"] = "idle"
                self._workflow_auto_release["task_id"] = ""
                self._workflow_auto_release["error"] = ""
                self._workflow_auto_release["message"] = ""
                self._workflow_auto_release["updated_at"] = time.time()
                tasks = list(self.tasks.values())

            gpu_before = self.gpu_info()
            vram_before_mib = max(0, int(gpu_before.get("used_mib") or 0))
            try:
                disk_free_before_bytes = int(shutil.disk_usage(self.root).free)
            except OSError:
                disk_free_before_bytes = 0

            # 1. Stop public API gateway & tunnel.
            try:
                self.public_api.stop()
            except Exception as exc:
                warnings.append(f"停止对外 API 时出现异常：{type(exc).__name__}")

            # 2. Drain queued workflows & cancel all running/queued tasks.
            try:
                self.clear_comfyui_workflow_queue()
            except Exception as exc:
                warnings.append(f"清空工作流队列时出现异常：{type(exc).__name__}")

            for task in tasks:
                with task.lock:
                    st = task.state
                if st in ("running", "queued"):
                    try:
                        task.request_cancel()
                    except Exception:
                        pass

            # 3. Stop Live Studio & ComfyUI (includes canvas tunnel, TTS warm worker, audio extract workers).
            def _stop_live_serialized() -> None:
                with self._live_lifecycle_lock:
                    self.live.stop()

            def _stop_comfy_serialized() -> None:
                with self._comfy_lifecycle_lock:
                    self.comfy.stop_server()

            for label, fn in (
                ("停止实时演播", _stop_live_serialized),
                ("停止 ComfyUI", _stop_comfy_serialized),
            ):
                try:
                    fn()
                except Exception as exc:
                    warnings.append(f"{label}时出现异常：{type(exc).__name__}")

            # Wait for cancelled tasks to terminate cleanly before wiping disk paths.
            def _is_task_active(t) -> bool:
                with t.lock:
                    return t.state in ("running", "queued")

            deadline = time.monotonic() + 15.0
            while any(_is_task_active(t) for t in tasks):
                if time.monotonic() >= deadline:
                    warnings.append("部分远端任务停止超时，已强制继续清理")
                    break
                time.sleep(0.1)

            # Second pass to guarantee no late-spawning service survived task teardown.
            for label, fn in (
                ("停止实时演播", _stop_live_serialized),
                ("停止 ComfyUI", _stop_comfy_serialized),
                ("停止推理引擎", self._stop_engine),
            ):
                try:
                    fn()
                except Exception as exc:
                    warnings.append(f"{label}时出现异常：{type(exc).__name__}")

            # 4. Release any in-process ML handles & sweep orphan ColabOne GPU processes.
            self._release_in_process_ml_handles()
            swept_gpu_pids = self._sweep_orphan_gpu_processes()

            # 5 & 6. Serialize disk cleanup against Drive output export & sync_lock so no
            # concurrent background push/pull or manual Drive upload can read files while removed.
            self._manual_export_idle.wait(timeout=10.0)
            cleaned_bytes = 0
            with self._comfy_output_export_lock, self.sync_lock:
                for category, target_path, recreate_dir in self._collect_reset_disk_targets():
                    target_bytes = self._safe_reset_path_bytes(target_path)
                    if self._safe_remove_reset_path(target_path, recreate_dir=recreate_dir):
                        cleaned_bytes += target_bytes
                        if category not in cleaned_set:
                            cleaned_set.add(category)
                            cleaned_categories.append(category)

                # Optionally clear VM-local ComfyUI outputs without creating Drive tombstones.
                if not keep_outputs:
                    outputs_bytes_before = sum(
                        max(0, int(item.get("size") or 0))
                        for item in self.comfy.store.list_outputs()
                    )
                    cleared_outputs_count = self._clear_runtime_outputs_without_tombstone()
                    if cleared_outputs_count > 0:
                        cleaned_bytes += outputs_bytes_before
                        if "comfyui_outputs" not in cleaned_set:
                            cleaned_set.add("comfyui_outputs")
                            cleaned_categories.append("comfyui_outputs")

                # 7. Reset in-memory runtime & subsystem state.
                self._reset_subsystems_in_memory()
            with self.lock:
                self.loaded = None
                self._engine_starting = False
                self.active_options = {}
                self.active_llm_engine = {}
                self.tasks.clear()
                self._active_workflow_task_id = ""
                self._active_workflow_req = None
                self._active_workflow_input_ids.clear()
                self.last_active = time.time()

            # 8. Sample fresh GPU & disk telemetry immediately.
            gpu_after = self.gpu_info()
            vram_after_mib = max(0, int(gpu_after.get("used_mib") or 0))
            try:
                self.telemetry.sample(self.root, gpu_override=gpu_after)
            except Exception:
                pass
            try:
                disk_free_after_bytes = int(shutil.disk_usage(self.root).free)
            except OSError:
                disk_free_after_bytes = disk_free_before_bytes

            actual_disk_delta = max(0, disk_free_after_bytes - disk_free_before_bytes)
            effective_disk_freed = max(actual_disk_delta, cleaned_bytes)

            return {
                "ok": True,
                "runtime_id": self.runtime_id,
                "keep_outputs": bool(keep_outputs),
                "cleared_outputs_count": int(cleared_outputs_count),
                "swept_gpu_processes": int(swept_gpu_pids),
                "vram_before_mib": vram_before_mib,
                "vram_after_mib": vram_after_mib,
                "vram_freed_mib": max(0, vram_before_mib - vram_after_mib),
                "disk_free_before_bytes": disk_free_before_bytes,
                "disk_free_after_bytes": disk_free_after_bytes,
                "disk_freed_bytes": effective_disk_freed,
                "cleaned_bytes": cleaned_bytes,
                "cleaned_categories": cleaned_categories,
                "warnings": warnings,
            }
        finally:
            with self.lock:
                self.resetting = False
            self._reset_lock.release()

    def prepare_release(self, *, auto: bool = False):
        with self.release_lock:
            with self.lock:
                if self.release_prepared:
                    return {"ok": True}
                if not auto and self.resetting:
                    raise RuntimeError("实例正在重置，请等待重置完成后再释放")
                if not self.auto_releasing:
                    self.release_reason = "client_auto" if auto else "client_manual"
                    self.release_triggered_at = time.time()
                self.colabone_log_release("prepare", auto=auto)
                self.quiescing = True
                tasks = list(self.tasks.values())

            def _stop_live_serialized():
                with self._live_lifecycle_lock:
                    self.live.stop()

            def _stop_comfy_serialized():
                with self._comfy_lifecycle_lock:
                    self.comfy.stop_server()

            if auto:
                for step in (
                    self.public_api.stop,
                    self.clear_comfyui_workflow_queue,
                    lambda: [
                        task.request_cancel()
                        for task in tasks
                        if task.state in ("running", "queued")
                    ],
                    _stop_live_serialized,
                    _stop_comfy_serialized,
                ):
                    try:
                        step()
                    except Exception:
                        pass
                deadline = time.monotonic() + 15
                while any(t.state in ("running", "queued") for t in tasks):
                    if time.monotonic() >= deadline:
                        break
                    time.sleep(0.1)
                for step in (_stop_live_serialized, _stop_comfy_serialized, self._stop_engine):
                    try:
                        step()
                    except Exception:
                        pass
                try:
                    self._drain_auto_drive_exports_for_release(auto=True)
                except Exception:
                    pass
                self._manual_export_idle.wait(
                    timeout=max(0.0, float(self._auto_export_release_wait_seconds))
                )
                with self._comfy_output_export_lock, self.sync_lock:
                    try:
                        if self.drive.available():
                            if not self.drive_restored:
                                self._restore_from_drive()
                            if self.drive_restored and (
                                self._dirty_seq or self._has_pending_drive_tombstones()
                            ):
                                self._sync_to_drive()
                    except Exception:
                        pass
                    finally:
                        try:
                            self.drive.unmount()
                        except Exception:
                            pass
                        self._clear_headless_drive_marker()
                with self.lock:
                    self.release_prepared = True
                return {"ok": True}
            try:
                prepare_started = time.monotonic()
                prepare_budget = float(
                    getattr(self, "_graceful_release_budget_seconds", 23.0)
                )

                def _check_prepare_budget() -> None:
                    if (
                        prepare_budget > 0
                        and (time.monotonic() - prepare_started) >= prepare_budget
                    ):
                        raise RuntimeError(
                            f"优雅释放已超过 {max(1, int(round(prepare_budget)))} 秒仍未完成远端收尾与云盘同步"
                        )

                self.public_api.stop()
                self.clear_comfyui_workflow_queue()
                for task in tasks:
                    if task.state in ("running", "queued"):
                        task.request_cancel()
                _stop_live_serialized()
                _stop_comfy_serialized()
                deadline = time.monotonic() + 15
                while any(t.state in ("running", "queued") for t in tasks):
                    if time.monotonic() >= deadline:
                        raise RuntimeError("任务仍在停止，请稍后重试释放")
                    time.sleep(0.1)
                _stop_live_serialized()
                _stop_comfy_serialized()
                self._stop_engine()
                self._drain_auto_drive_exports_for_release(auto=False)
                manual_wait = (
                    max(0.1, prepare_budget - (time.monotonic() - prepare_started))
                    if prepare_budget > 0
                    else 15.0
                )
                if not self._manual_export_idle.wait(timeout=manual_wait):
                    raise RuntimeError("作品正在导出到 Google 云盘，请稍候再释放")
                _check_prepare_budget()
                with self._comfy_output_export_lock, self.sync_lock:
                    if self.drive.available():
                        if not self.drive_restored and not self._restore_from_drive():
                            raise RuntimeError(
                                "云盘历史数据恢复未完成，为避免覆盖请重试或选择强制释放"
                            )
                        if (
                            self._dirty_seq or self._has_pending_drive_tombstones()
                        ) and not self._sync_to_drive():
                            raise RuntimeError(
                                "云盘同步尚未完成，请重试或选择强制释放"
                            )
                        _check_prepare_budget()
                        self.drive.unmount()
                    else:
                        _check_prepare_budget()
                    self._clear_headless_drive_marker()
                with self.lock:
                    self.release_prepared = True
                return {"ok": True}
            except Exception:
                with self.lock:
                    if not self.auto_releasing:
                        self.quiescing = False
                raise

    def start_background(self):
        # Prime baseline CPU and disk I/O counters immediately so the first
        # status snapshot reports live rates instead of 0%.
        try:
            self.telemetry.sample(self.root, gpu_override=self.gpu_info())
        except Exception:
            pass

        if isinstance(self.stopping, threading.Event) and (
            self._telemetry_thread is None or not self._telemetry_thread.is_alive()
        ):
            def telemetry_loop():
                while not self.stopping.wait(1.0):
                    try:
                        self.telemetry.sample(self.root, gpu_override=self.gpu_info())
                    except Exception:
                        pass

            t = threading.Thread(target=telemetry_loop, daemon=True)
            t.start()
            self._telemetry_thread = t

        def loop():
            # Attach immediately if Colab DriveFS is already mounted on disk, or if a
            # prior server instance exited during hot-upgrade with headless rclone active.
            headless_marker = self._headless_drive_marker_path()
            should_auto_reconnect_headless = False
            try:
                should_auto_reconnect_headless = (
                    headless_marker.is_file()
                    and not headless_marker.is_symlink()
                    and self.drive.configured()
                )
            except OSError:
                should_auto_reconnect_headless = False
            if not self.drive.configured():
                self._clear_headless_drive_marker()
            elif (
                (
                    getattr(self.drive, "is_colab_drivefs_mounted", lambda: False)()
                    or should_auto_reconnect_headless
                )
                and not self.drive.available()
            ):
                try:
                    self.connect_drive()
                except Exception:
                    pass
            while not self.stopping.wait(5):
                if not isinstance(self.stopping, threading.Event):
                    try:
                        self.telemetry.sample(self.root, gpu_override=self.gpu_info())
                    except Exception:
                        pass
                try:
                    if (
                        not self.quiescing
                        and not self.resetting
                        and self.drive.available()
                        and (self._dirty_seq or self._has_pending_drive_tombstones())
                    ):
                        with self.sync_lock:
                            if not self.drive_restored:
                                self._restore_from_drive()
                            if self.drive_restored:
                                self._sync_to_drive()
                except Exception:
                    pass
                if (
                    self.busy()
                    or self._live_has_active_clients()
                    or self._has_active_auto_drive_exports()
                ):
                    self.last_active = time.time()
                if self.claim_auto_release():
                    if not self.release_prepared:
                        try:
                            self.prepare_release(auto=True)
                        except Exception:
                            try:
                                with self.sync_lock:
                                    self.drive.unmount()
                            except Exception:
                                pass
                    self.quiescing = True
                    if self._trigger_remote_unassign():
                        with self.lock:
                            if self._workflow_auto_release.get("state") == "releasing":
                                has_exported = bool(
                                    self._workflow_auto_release.get("exported")
                                )
                                self._workflow_auto_release["enabled"] = False
                                self._workflow_auto_release["state"] = "released"
                                self._workflow_auto_release["message"] = (
                                    "输出作品已同步至 Google 云盘，实例已完成自动释放"
                                    if has_exported
                                    else "工作流队列已结束，实例已完成自动释放"
                                )
                                self._workflow_auto_release["updated_at"] = time.time()
                        return

        threading.Thread(target=loop, daemon=True).start()
