"""Remote multi-file parallel range and Xet downloader, adapted from colab-gpu-llm-service (MIT).

Provides:
- Balanced multi-file concurrency sharing a bounded connection pool (16/32 threads)
- Online streaming prefix SHA-256 hashing from hot page cache (eliminates post-download cold reads)
- Batched throttled fsync durability journaling (only fsynced ranges are recorded for resumption)
- Auth-safe CDN 302 redirect pre-resolution and expiry re-resolution
- Optional Hugging Face Xet (`hf_xet`) Rust CAS acceleration with automatic HTTP range fallback
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
from http.cookiejar import DefaultCookiePolicy
import json
import math
import os
from pathlib import Path, PurePosixPath
import random
import re
import socket
import threading
import time
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter

from common.files import atomic_json

CHUNK = 64 * 1024**2
ITER_CHUNK_BYTES = 256 * 1024
HASH_READ_BYTES = 8 * 1024**2
MAX_RETRY_AFTER_SECONDS = 60.0
JOURNAL_FLUSH_INTERVAL_SECONDS = 3.0
JOURNAL_FLUSH_MAX_PENDING_CHUNKS = 16
DEFAULT_MAX_CONCURRENT_FILES = 4

_XET_HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_TRUTHY_ENV_VALUES = frozenset({"1", "true", "yes", "on"})
_SENSITIVE_REDIRECT_HEADERS = frozenset(
    {"authorization", "cookie", "proxy-authorization"}
)
_XET_INCOMPATIBLE_ENV_KEYS = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "REQUESTS_CA_BUNDLE",
    "SSL_CERT_FILE",
    "CURL_CA_BUNDLE",
)
_XET_ENDPOINT_DEFAULT_PORTS = {"http": 80, "https": 443}
_REDACT_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_REDACT_HF_TOKEN_RE = re.compile(
    r"\bhf_(?!(?:token|hub|home|cache|transfer|endpoint|xet)(?:_|\b))[A-Za-z0-9_-]{6,}\b"
)
_REPROBE_COOLDOWN_SECONDS = 30.0
_MAX_REPROBES_PER_FILE = 5


class ColabOneRangeUnsupportedError(RuntimeError):
    pass


@dataclass(frozen=True)
class ColabOneXetTarget:
    file_hash: str
    refresh_route: str


@dataclass(frozen=True)
class ColabOneXetConnectionInfo:
    endpoint: str
    access_token: str
    expiration_unix_epoch: int


@dataclass
class ColabOneResolvedSource:
    original_url: str
    original_headers: dict[str, str]
    direct_url: str
    direct_headers: dict[str, str]
    xet: ColabOneXetTarget | None = None


@dataclass
class ColabOneDownloadItem:
    url: str
    headers: dict[str, str]
    partial: Path
    target: Path
    size: int
    sha256: str
    display_name: str
    index: int
    file_count: int
    on_verified: Callable[[], None] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _map_progress(fraction: float, progress_range: tuple[float, float] | None) -> float:
    clamped = max(0.0, min(1.0, float(fraction)))
    if progress_range is None:
        return clamped
    lo = max(0.0, min(1.0, float(progress_range[0])))
    hi = max(lo, min(1.0, float(progress_range[1])))
    return lo + (hi - lo) * clamped


def _set_task_progress(task, value: float, *, reset: bool = False) -> None:
    numeric = float(value)
    if not math.isfinite(numeric):
        return
    clamped = max(0.0, min(1.0, numeric))
    task_lock = getattr(task, "lock", None)
    if task_lock is not None:
        with task_lock:
            current = getattr(task, "progress", 0.0)
            if (
                reset
                or not isinstance(current, (int, float))
                or isinstance(current, bool)
                or not math.isfinite(current)
                or clamped > current
            ):
                task.progress = clamped
    else:
        current = getattr(task, "progress", 0.0)
        if (
            reset
            or not isinstance(current, (int, float))
            or isinstance(current, bool)
            or not math.isfinite(current)
            or clamped > current
        ):
            task.progress = clamped


def _set_task_message(task, message: str) -> None:
    update_fn = getattr(task, "update", None)
    if callable(update_fn):
        update_fn(message=message)
        return
    task_lock = getattr(task, "lock", None)
    if task_lock is not None:
        with task_lock:
            task.message = message
    else:
        task.message = message


def _is_task_cancelled(task) -> bool:
    cancel_ev = getattr(task, "cancel", None)
    return bool(cancel_ev is not None and cancel_ev.is_set())


def _install_task_cancel_hook(task, hook: Callable[[], None]):
    task_lock = getattr(task, "lock", None)
    if task_lock is not None:
        with task_lock:
            prev = getattr(task, "cancel_hook", None)
            task.cancel_hook = hook
            return prev
    prev = getattr(task, "cancel_hook", None)
    task.cancel_hook = hook
    return prev


def _restore_task_cancel_hook(task, hook: Callable[[], None], prev) -> None:
    task_lock = getattr(task, "lock", None)
    if task_lock is not None:
        with task_lock:
            if getattr(task, "cancel_hook", None) is hook:
                task.cancel_hook = prev
    elif getattr(task, "cancel_hook", None) is hook:
        task.cancel_hook = prev


def parse_retry_after(
    response, fallback: float, max_delay: float = MAX_RETRY_AFTER_SECONDS
) -> float:
    """Parse an HTTP Retry-After header (seconds or HTTP-date), falling back safely."""
    headers = getattr(response, "headers", None)
    if headers is None or not hasattr(headers, "get"):
        return max(0.0, float(fallback))
    raw = headers.get("Retry-After")
    if raw is None:
        return max(0.0, float(fallback))
    text = str(raw).strip()
    if not text:
        return max(0.0, float(fallback))
    try:
        seconds = float(text)
        if math.isfinite(seconds):
            return max(0.0, min(max_delay, seconds))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, min(max_delay, delta))
    except (TypeError, ValueError, OverflowError):
        return max(0.0, float(fallback))


def _abort_response(response) -> None:
    """Best-effort immediate shutdown of an in-flight response socket."""
    raw = getattr(response, "raw", None)
    if raw is None:
        return
    conn = getattr(raw, "_connection", None)
    sock = getattr(conn, "sock", None)
    if sock is None:
        fp = getattr(raw, "_fp", None)
        sock = getattr(getattr(getattr(fp, "fp", None), "raw", None), "_sock", None)
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except Exception:
            pass


def _same_origin(url_a: str, url_b: str) -> bool:
    pa = urlparse(url_a)
    pb = urlparse(url_b)
    scheme_a = (pa.scheme or "").lower()
    scheme_b = (pb.scheme or "").lower()
    if not scheme_a or scheme_a != scheme_b:
        return False
    host_a = (pa.hostname or "").lower()
    host_b = (pb.hostname or "").lower()
    if not host_a or host_a != host_b:
        return False
    port_a = pa.port or _XET_ENDPOINT_DEFAULT_PORTS.get(scheme_a)
    port_b = pb.port or _XET_ENDPOINT_DEFAULT_PORTS.get(scheme_b)
    return port_a == port_b


def _strip_sensitive_headers(headers: dict[str, str]) -> dict[str, str]:
    return {
        k: v
        for k, v in headers.items()
        if str(k).lower() not in _SENSITIVE_REDIRECT_HEADERS
    }


def _new_download_session(pool_size: int = 32) -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    session.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
    adapter = HTTPAdapter(
        pool_connections=max(8, min(64, pool_size)),
        pool_maxsize=max(8, min(128, pool_size + 4)),
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def _pwrite_all(
    fd: int,
    data: bytes | bytearray | memoryview,
    offset: int,
    fallback_lock: threading.Lock | None = None,
) -> None:
    view = memoryview(data)
    total = len(view)
    if total == 0:
        return
    if hasattr(os, "pwrite"):
        written = 0
        while written < total:
            n = os.pwrite(fd, view[written:], offset + written)
            if n <= 0:
                raise OSError("pwrite returned 0 bytes")
            written += n
        return
    if fallback_lock is not None:
        with fallback_lock:
            os.lseek(fd, offset, os.SEEK_SET)
            written = 0
            while written < total:
                n = os.write(fd, view[written:])
                if n <= 0:
                    raise OSError("write returned 0 bytes")
                written += n
    else:
        os.lseek(fd, offset, os.SEEK_SET)
        written = 0
        while written < total:
            n = os.write(fd, view[written:])
            if n <= 0:
                raise OSError("write returned 0 bytes")
            written += n


def _pread_exact(fd: int, length: int, offset: int) -> bytes:
    if length <= 0:
        return b""
    if hasattr(os, "pread"):
        parts: list[bytes] = []
        remaining = length
        pos = offset
        while remaining > 0:
            chunk = os.pread(fd, remaining, pos)
            if not chunk:
                break
            parts.append(chunk)
            got = len(chunk)
            remaining -= got
            pos += got
        if len(parts) == 1:
            return parts[0]
        return b"".join(parts)
    os.lseek(fd, offset, os.SEEK_SET)
    parts = []
    remaining = length
    while remaining > 0:
        chunk = os.read(fd, remaining)
        if not chunk:
            break
        parts.append(chunk)
        remaining -= len(chunk)
    return parts[0] if len(parts) == 1 else b"".join(parts)


def _hint_evict_page_cache(fd: int, offset: int, length: int) -> None:
    if length < 16 * 1024**2:
        return
    fadvise = getattr(os, "posix_fadvise", None)
    dontneed = getattr(os, "POSIX_FADV_DONTNEED", None)
    if fadvise is None or dontneed is None:
        return
    try:
        fadvise(fd, offset, length, dontneed)
    except OSError:
        pass


def _hint_sequential_read(fd: int, offset: int, length: int) -> None:
    if length < 16 * 1024**2:
        return
    fadvise = getattr(os, "posix_fadvise", None)
    sequential = getattr(os, "POSIX_FADV_SEQUENTIAL", None)
    if fadvise is None or sequential is None:
        return
    try:
        fadvise(fd, offset, length, sequential)
    except OSError:
        pass


def _fsync_file_path(path: Path) -> None:
    open_flags = os.O_RDWR | getattr(os, "O_BINARY", 0)
    fd = os.open(path, open_flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _is_env_truthy(name: str, env: dict[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    raw = source.get(name, "")
    return str(raw).strip().lower() in _TRUTHY_ENV_VALUES


def _has_xet_incompatible_env(env: dict[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    if _is_env_truthy("COLABONE_DISABLE_XET", source) or _is_env_truthy(
        "HF_HUB_DISABLE_XET", source
    ):
        return True
    for key in _XET_INCOMPATIBLE_ENV_KEYS:
        if str(source.get(key) or source.get(key.lower()) or "").strip():
            return True
    return False


def _import_hf_xet():
    try:
        import hf_xet  # type: ignore[import-not-found]
    except Exception:
        return None
    if not all(
        hasattr(hf_xet, attr) for attr in ("XetSession", "XetConfig", "XetFileInfo")
    ):
        return None
    return hf_xet


def is_xet_available(env: dict[str, str] | None = None) -> bool:
    if _has_xet_incompatible_env(env):
        return False
    return _import_hf_xet() is not None


def _detect_system_ram_bytes() -> int:
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        return int(parts[1]) * 1024
    except (OSError, ValueError):
        pass
    return 16 * 1024**3


def _build_xet_config(hf_xet_mod, threads: int, max_concurrent_files: int):
    ram_bytes = _detect_system_ram_bytes()
    clamped_threads = max(4, min(64, int(threads)))
    clamped_files = max(1, min(4, int(max_concurrent_files)))
    if ram_bytes <= 18 * 1024**3:
        # Colab T4 (12.7 GiB RAM): keep buffers well below 1.5 GiB while allowing high concurrency.
        buf_size = 512 * 1024**2
        per_file = 256 * 1024**2
        buf_limit = 1024 * 1024**2
        prefetch = 384 * 1024**2
        min_fetch = 512 * 1024**2
        ac_max = 64
        ac_init = 16
    elif ram_bytes <= 48 * 1024**3:
        buf_size = 1024 * 1024**2
        per_file = 384 * 1024**2
        buf_limit = 2048 * 1024**2
        prefetch = 768 * 1024**2
        min_fetch = 512 * 1024**2
        ac_max = max(64, clamped_threads * 2)
        ac_init = max(16, min(clamped_threads, 24))
    else:
        # Colab L4 / A100 / H100 / RTX PRO 6000 (>= 50 GiB RAM): saturate multi-Gbps links
        # while capping reconstruction write buffers so disk flushes stream steadily instead
        # of accumulating 3 GiB dirty-page bursts that stall progress updates and loopback RPCs.
        buf_size = 1024 * 1024**2
        per_file = 256 * 1024**2
        buf_limit = 1536 * 1024**2
        prefetch = 256 * 1024**2
        min_fetch = 256 * 1024**2
        ac_max = max(64, min(124, clamped_threads * 3))
        ac_init = max(16, min(clamped_threads, 32))

    cfg = hf_xet_mod.XetConfig()
    updates = {
        "telemetry.enabled": False,
        "chunk_cache.size_bytes": 0,
        "data.max_concurrent_file_downloads": clamped_files,
        "client.ac_min_download_concurrency": 4,
        "client.ac_max_download_concurrency": ac_max,
        "client.ac_initial_download_concurrency": ac_init,
        "reconstruction.download_buffer_size": buf_size,
        "reconstruction.download_buffer_perfile_size": per_file,
        "reconstruction.download_buffer_limit": buf_limit,
        "reconstruction.min_prefetch_buffer": prefetch,
        "reconstruction.min_reconstruction_fetch_size": min_fetch,
        "reconstruction.use_vectored_write": True,
    }
    try:
        return cfg.with_config(updates)
    except Exception:
        # Apply supported keys individually for forward compatibility across hf-xet versions.
        for key, value in updates.items():
            try:
                cfg = cfg.with_config(key, value)
            except Exception:
                pass
        return cfg


def _parse_xet_target_from_response(
    response, original_url: str
) -> ColabOneXetTarget | None:
    headers = getattr(response, "headers", None)
    if headers is None or not hasattr(headers, "get"):
        return None
    file_hash = str(headers.get("X-Xet-Hash") or "").strip()
    if not _XET_HASH_RE.fullmatch(file_hash):
        return None
    refresh_route = ""
    links = getattr(response, "links", None)
    if isinstance(links, dict):
        xet_link = links.get("xet-auth")
        if isinstance(xet_link, dict):
            refresh_route = str(xet_link.get("url") or "").strip()
    if not refresh_route:
        refresh_route = str(headers.get("X-Xet-Refresh-Route") or "").strip()
    if not refresh_route:
        return None
    resolved_refresh = urljoin(original_url, refresh_route)
    if not _same_origin(resolved_refresh, original_url):
        return None
    return ColabOneXetTarget(file_hash=file_hash, refresh_route=resolved_refresh)


def _probe_download_source(
    session: requests.Session,
    url: str,
    headers: dict[str, str],
    *,
    allow_xet: bool = True,
    register_response: Callable[[int, object], None] | None = None,
    unregister_response: Callable[[int], None] | None = None,
) -> ColabOneResolvedSource:
    base = ColabOneResolvedSource(
        original_url=url,
        original_headers=dict(headers),
        direct_url=url,
        direct_headers=dict(headers),
        xet=None,
    )
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        return base
    req_headers = dict(headers)
    req_headers["Accept-Encoding"] = "identity"
    try:
        with session.head(
            url, headers=req_headers, allow_redirects=False, timeout=(10, 15)
        ) as resp:
            resp_key = id(resp)
            if register_response is not None:
                register_response(resp_key, resp)
            try:
                status = getattr(resp, "status_code", 0)
                if status in (401, 403):
                    host = (parsed.hostname or "").lower()
                    if host == "huggingface.co" or host.endswith(".huggingface.co"):
                        raise RuntimeError(
                            f"模型下载鉴权失败（HTTP {status}），请在设置中配置有效的 Hugging Face Token"
                        )
                    return base
                if status in (404, 410):
                    raise RuntimeError(f"远端模型文件不存在或已失效（HTTP {status}）")
                if status in (405, 501) or status >= 500:
                    return base
                xet_target = (
                    _parse_xet_target_from_response(resp, url) if allow_xet else None
                )
                direct_url = url
                direct_headers = dict(headers)
                if 300 <= status < 400:
                    location = str(resp.headers.get("Location") or "").strip()
                    if location:
                        candidate = urljoin(url, location)
                        cand_scheme = urlparse(candidate).scheme.lower()
                        if cand_scheme == "https" or cand_scheme == parsed.scheme.lower():
                            direct_url = candidate
                            if not _same_origin(candidate, url):
                                direct_headers = _strip_sensitive_headers(headers)
                return ColabOneResolvedSource(
                    original_url=url,
                    original_headers=dict(headers),
                    direct_url=direct_url,
                    direct_headers=direct_headers,
                    xet=xet_target,
                )
            finally:
                if unregister_response is not None:
                    unregister_response(resp_key)
    except RuntimeError:
        raise
    except Exception:
        return base


def _fetch_xet_connection_info(
    session: requests.Session,
    refresh_route: str,
    headers: dict[str, str],
) -> ColabOneXetConnectionInfo:
    req_headers = dict(headers)
    req_headers["Accept-Encoding"] = "identity"
    with session.get(refresh_route, headers=req_headers, timeout=(10, 15)) as resp:
        status = getattr(resp, "status_code", 0)
        if status in (401, 403):
            raise RuntimeError(
                f"模型下载鉴权失败（HTTP {status}），请在设置中配置有效的 Hugging Face Token"
            )
        resp.raise_for_status()
        endpoint = str(resp.headers.get("X-Xet-Cas-Url") or "").strip()
        access_token = str(resp.headers.get("X-Xet-Access-Token") or "").strip()
        exp_raw = str(resp.headers.get("X-Xet-Token-Expiration") or "").strip()
        if not (endpoint and access_token and exp_raw):
            try:
                body = resp.json()
            except ValueError:
                body = {}
            if isinstance(body, dict):
                endpoint = endpoint or str(body.get("casUrl") or "").strip()
                access_token = access_token or str(body.get("accessToken") or "").strip()
                if not exp_raw and body.get("exp") is not None:
                    exp_raw = str(body.get("exp")).strip()
        if not (endpoint and access_token and exp_raw):
            raise ValueError("Xet 令牌接口未返回完整的连接凭据")
        parsed_ep = urlparse(endpoint)
        scheme = parsed_ep.scheme.lower()
        host = (parsed_ep.hostname or "").lower()
        if scheme != "https" and not (
            scheme == "http" and host in ("127.0.0.1", "localhost", "::1")
        ):
            raise ValueError("Xet CAS 端点协议不安全")
        expiration = int(float(exp_raw))
        return ColabOneXetConnectionInfo(
            endpoint=endpoint,
            access_token=access_token,
            expiration_unix_epoch=expiration,
        )


def _format_exception_label(exc: BaseException) -> str:
    msg = str(exc).strip()
    if msg:
        msg = _REDACT_BEARER_RE.sub("Bearer ***", msg)
        msg = _REDACT_HF_TOKEN_RE.sub("***", msg)
        return f"{type(exc).__name__}: {msg[:160]}"
    return type(exc).__name__


_XET_POLL_STALE_SECONDS = 0.35
_XET_POLL_MIN_INTERVAL_SECONDS = 0.2


class ColabOneTransfer:
    def __init__(
        self,
        total,
        threads,
        progress_range: tuple[float, float] | None = None,
    ):
        self.lock = threading.RLock()
        self.started = time.monotonic()
        self.total, self.threads = total, threads
        self.progress_range = progress_range
        self.downloaded = self.resumed = self.received = 0
        self.disk_flushed = 0
        self.active = 0
        self.phase, self.file = "connecting", ""
        self.index, self.count = 0, 0
        self.active_files = 0
        self.active_filenames: list[str] = []
        self.completed_files = 0
        self.verifying_files = 0
        self.backend = ""
        self.samples = deque([(self.started, 0)], maxlen=16384)
        self.disk_samples = deque([(self.started, 0)], maxlen=4096)
        self._poll_hook: Callable[[], None] | None = None
        self._poll_guard = threading.Lock()
        self.last_report = self.started

    def set_poll_hook(self, hook: Callable[[], None] | None) -> None:
        with self.lock:
            self._poll_hook = hook

    def poll(self) -> None:
        with self.lock:
            hook = self._poll_hook
        if hook is not None and self._poll_guard.acquire(blocking=False):
            try:
                hook()
            except Exception:
                pass
            finally:
                self._poll_guard.release()

    def start_transfer_window(self) -> None:
        with self.lock:
            now = time.monotonic()
            if self.received == 0:
                self.samples.clear()
                self.samples.append((now, 0))
            if self.disk_flushed == 0:
                self.disk_samples.clear()
                self.disk_samples.append((now, 0))

    def wire(self, size):
        with self.lock:
            self.received += size
            now = time.monotonic()
            self.samples.append((now, self.received))
            while len(self.samples) > 2 and self.samples[1][0] < now - 5:
                self.samples.popleft()

    def record_disk_flush(self, size: int) -> None:
        delta = int(size)
        if delta <= 0:
            return
        with self.lock:
            self.disk_flushed += delta
            now = time.monotonic()
            self.disk_samples.append((now, self.disk_flushed))
            while len(self.disk_samples) > 2 and self.disk_samples[1][0] < now - 5:
                self.disk_samples.popleft()

    def snapshot(self):
        self.poll()
        with self.lock:
            now = time.monotonic()
            while len(self.samples) > 1 and self.samples[1][0] < now - 5:
                self.samples.popleft()
            while len(self.disk_samples) > 1 and self.disk_samples[1][0] < now - 5:
                self.disk_samples.popleft()
            t0, b0 = self.samples[0]
            transferring = self.phase == "downloading" or self.active > 0
            wire_speed = (
                (self.received - b0) / max(now - t0, 0.1)
                if transferring and now - self.samples[-1][0] < 5
                else 0
            )
            disk_speed = 0
            if (
                transferring
                and self.disk_flushed > 0
                and now - self.disk_samples[-1][0] < 5
            ):
                dt0, db0 = self.disk_samples[0]
                disk_speed = (self.disk_flushed - db0) / max(now - dt0, 0.1)
            speed = max(wire_speed, disk_speed) if transferring else 0
            return {
                "downloaded_bytes": self.downloaded,
                "total_bytes": self.total,
                "speed_bps": speed,
                "eta_seconds": max(0, self.total - self.downloaded) / speed
                if speed
                else None,
                "elapsed_seconds": now - self.started,
                "resumed_bytes": self.resumed,
                "threads": self.threads,
                "connections": self.active,
                "phase": self.phase,
                "filename": self.file,
                "file_index": self.index,
                "file_count": self.count,
                "active_files": self.active_files,
                "active_filenames": list(self.active_filenames),
                "completed_files": self.completed_files,
                "verifying_files": self.verifying_files,
                "backend": self.backend,
            }


class ColabOneChunkJournal:
    """Batched durability journal: only fsynced completed ranges are persisted."""

    def __init__(
        self,
        meta_path: Path,
        identity: dict[str, Any],
        initial_completed: set[int],
        *,
        fd: int | None = None,
        flush_interval: float = JOURNAL_FLUSH_INTERVAL_SECONDS,
        max_pending: int = JOURNAL_FLUSH_MAX_PENDING_CHUNKS,
    ):
        self.meta_path = meta_path
        self.identity = dict(identity)
        self._fd = fd
        self._flush_interval = max(0.05, float(flush_interval))
        self._max_pending = max(1, int(max_pending))
        self._state_lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self._synced: set[int] = set(initial_completed)
        self._pending: set[int] = set()
        self._last_flush = time.monotonic()
        self._persist_locked(sorted(self._synced))

    def set_fd(self, fd: int | None) -> None:
        with self._flush_lock:
            self._fd = fd

    def _persist_locked(self, completed_sorted: list[int]) -> None:
        atomic_json(self.meta_path, self.identity | {"completed": completed_sorted})

    def record_written(self, index: int) -> None:
        sync_first = False
        trigger_async = False
        with self._state_lock:
            if index in self._synced or index in self._pending:
                return
            self._pending.add(index)
            now = time.monotonic()
            if not self._synced:
                # First completed chunk flushes immediately so quick cancellation can resume.
                sync_first = True
            elif (
                len(self._pending) >= self._max_pending
                or (now - self._last_flush) >= self._flush_interval
            ):
                trigger_async = True
        if sync_first:
            self.flush(force=False)
        elif trigger_async:
            # Never stall active download worker threads behind cloud-disk os.fsync().
            if self._flush_lock.acquire(blocking=False):
                def _bg_flush():
                    try:
                        self._flush_while_holding_lock()
                    except OSError:
                        pass
                    finally:
                        self._flush_lock.release()

                try:
                    threading.Thread(
                        target=_bg_flush,
                        name="colabone-journal-flush",
                        daemon=True,
                    ).start()
                except BaseException:
                    self._flush_lock.release()
                    raise

    def _flush_while_holding_lock(self) -> None:
        with self._state_lock:
            if not self._pending:
                return
            batch = set(self._pending)
        if self._fd is not None:
            os.fsync(self._fd)
        with self._state_lock:
            self._synced.update(batch)
            self._pending.difference_update(batch)
            completed_sorted = sorted(self._synced)
            self._last_flush = time.monotonic()
        self._persist_locked(completed_sorted)

    def flush(self, *, force: bool = True) -> None:
        acquired = self._flush_lock.acquire(blocking=force)
        if not acquired:
            return
        try:
            self._flush_while_holding_lock()
        finally:
            self._flush_lock.release()

    def completed_snapshot(self) -> set[int]:
        with self._state_lock:
            return set(self._synced) | set(self._pending)


class ColabOnePrefixHasher:
    """Computes full-file SHA-256 incrementally over contiguous completed prefix chunks.

    Because chunks are dispatched in ascending index order, each chunk is hashed within
    milliseconds of being written while still hot in the OS page cache, avoiding cold
    full-disk re-reads after multi-gigabyte transfers finish.
    """

    def __init__(
        self,
        path: Path,
        size: int,
        chunk: int,
        initial_ready: set[int],
        task,
        abort_event: threading.Event | None = None,
        *,
        initial_prefix_bytes: int = 0,
        byte_mode: bool = False,
    ):
        self.path = path
        self.size = int(size)
        self.chunk = int(chunk)
        self.total_chunks = math.ceil(self.size / self.chunk) if self.size > 0 else 0
        self._task = task
        self._abort_event = abort_event
        self._initial_prefix_bytes = max(0, min(self.size, int(initial_prefix_bytes)))
        self._hasher = hashlib.sha256()
        self._cond = threading.Condition()
        self._ready: set[int] = set(initial_ready)
        self._next_idx = 0
        self._stream_byte_limit = self._initial_prefix_bytes
        self._stream_mode = bool(byte_mode) or (
            self._initial_prefix_bytes > 0 and not initial_ready
        )
        self._hashed_bytes = 0
        self._closed = False
        self._aborted = False
        self._error: BaseException | None = None
        self._thread = threading.Thread(
            target=self._run,
            name=f"colabone-prefix-sha256-{path.name[:24]}",
            daemon=True,
        )

    def start(self) -> "ColabOnePrefixHasher":
        self._thread.start()
        return self

    def mark_ready(self, chunk_index: int) -> None:
        with self._cond:
            self._ready.add(chunk_index)
            if chunk_index == self._next_idx:
                self._cond.notify()

    def advance_bytes(self, byte_limit: int) -> None:
        """Advance available contiguous byte prefix for sequential streaming writes."""
        clamped = max(0, min(self.size, int(byte_limit)))
        with self._cond:
            if clamped > self._stream_byte_limit:
                self._stream_byte_limit = clamped
                self._cond.notify()

    def abort(self) -> None:
        with self._cond:
            self._aborted = True
            self._cond.notify_all()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _should_stop(self) -> bool:
        if self._aborted or _is_task_cancelled(self._task):
            return True
        if self._abort_event is not None and self._abort_event.is_set():
            return True
        return False

    def _run(self) -> None:
        fd: int | None = None
        try:
            if self.size == 0:
                return
            if self._stream_mode:
                self._run_byte_mode()
                return
            while True:
                with self._cond:
                    while (
                        self._next_idx < self.total_chunks
                        and self._next_idx not in self._ready
                        and not self._aborted
                        and not self._closed
                    ):
                        if self._should_stop():
                            return
                        self._cond.wait(timeout=0.1)
                    if self._should_stop():
                        return
                    if self._next_idx >= self.total_chunks:
                        return
                    if self._next_idx not in self._ready:
                        # Closed before all chunks were marked ready.
                        return
                    idx = self._next_idx
                if fd is None:
                    fd = os.open(
                        self.path, os.O_RDONLY | getattr(os, "O_BINARY", 0)
                    )
                start = idx * self.chunk
                length = min(self.chunk, self.size - start)
                pos = start
                remaining = length
                while remaining > 0:
                    if self._should_stop():
                        return
                    self._task.check()
                    step = min(HASH_READ_BYTES, remaining)
                    data = _pread_exact(fd, step, pos)
                    if len(data) != step:
                        raise RuntimeError("流式校验读取分块不完整")
                    self._hasher.update(data)
                    pos += step
                    remaining -= step
                _hint_evict_page_cache(fd, start, length)
                with self._cond:
                    self._next_idx += 1
                    self._hashed_bytes = min(self.size, self._next_idx * self.chunk)
        except BaseException as exc:
            with self._cond:
                self._error = exc
                self._cond.notify_all()
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def _run_byte_mode(self) -> None:
        fd: int | None = None
        try:
            while self._hashed_bytes < self.size:
                with self._cond:
                    while (
                        self._hashed_bytes >= self._stream_byte_limit
                        and not self._aborted
                        and not self._closed
                    ):
                        if self._should_stop():
                            return
                        self._cond.wait(timeout=0.1)
                    if self._should_stop():
                        return
                    target_limit = self._stream_byte_limit
                    if self._hashed_bytes >= target_limit:
                        return
                if fd is None:
                    fd = os.open(
                        self.path, os.O_RDONLY | getattr(os, "O_BINARY", 0)
                    )
                while self._hashed_bytes < target_limit:
                    if self._should_stop():
                        return
                    self._task.check()
                    step = min(HASH_READ_BYTES, target_limit - self._hashed_bytes)
                    data = _pread_exact(fd, step, self._hashed_bytes)
                    if len(data) != step:
                        raise RuntimeError("流式校验读取文件前缀不完整")
                    self._hasher.update(data)
                    prev = self._hashed_bytes
                    self._hashed_bytes += step
                    if (self._hashed_bytes // self.chunk) > (prev // self.chunk):
                        evict_start = (prev // self.chunk) * self.chunk
                        _hint_evict_page_cache(
                            fd, evict_start, min(self.chunk, self.size - evict_start)
                        )
        except BaseException as exc:
            with self._cond:
                self._error = exc
                self._cond.notify_all()
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def finish(self) -> str:
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        while self._thread.is_alive():
            self._task.check()
            self._thread.join(timeout=0.1)
        self._task.check()
        if self._error is not None:
            raise self._error
        if self.size > 0 and self._hashed_bytes != self.size:
            raise RuntimeError("流式校验未覆盖全部文件字节")
        return self._hasher.hexdigest()


def metadata_path(partial):
    return partial.with_name(partial.name + ".ranges.json")


def resume_state(partial, size, digest, chunk=CHUNK):
    meta = metadata_path(partial)
    identity = {"size": size, "sha256": digest, "chunk": chunk}
    if partial.is_symlink() or meta.is_symlink():
        return identity, set()
    length = partial.stat().st_size if partial.exists() else 0
    if meta.exists():
        try:
            value = json.loads(meta.read_text(encoding="utf-8"))
            if any(value.get(k) != v for k, v in identity.items()):
                return identity, set()
            finished = {
                i
                for i in value.get("completed", [])
                if type(i) is int
                and 0 <= i < math.ceil(size / chunk)
                and min((i + 1) * chunk, size) <= length
            }
            return identity, finished
        except (ValueError, TypeError, OSError):
            return identity, set()
    # Compatibility with old sequential .part files: keep complete prefix ranges.
    if length > size:
        return identity, set()
    return identity, {
        i
        for i in range(math.ceil(size / chunk))
        if min((i + 1) * chunk, size) <= length
    }


def cached_bytes(partial, size, digest, chunk=CHUNK):
    meta = metadata_path(partial)
    if partial.is_symlink() or meta.is_symlink():
        return 0
    if not meta.exists():
        if not partial.exists():
            return 0
        length = partial.stat().st_size
        if length > size:
            return 0
        return length
    _, finished = resume_state(partial, size, digest, chunk)
    return sum(min(chunk, size - i * chunk) for i in finished)


def _contiguous_prefix_offset(
    partial: Path, size: int, digest: str, chunk: int = CHUNK
) -> tuple[bool, int]:
    """Return (xet_eligible, resume_offset) for a partial file.

    Returns (True, offset) if the file is fresh or has a clean contiguous prefix.
    Returns (False, 0) if the file already has non-contiguous sparse chunks from
    a prior HTTP range download so HTTP range mode can finish only missing holes.
    """
    meta = metadata_path(partial)
    if partial.is_symlink() or meta.is_symlink():
        return False, 0
    if not meta.exists():
        if not partial.exists():
            return True, 0
        length = partial.stat().st_size
        if length > size:
            return True, 0
        if size > chunk and length < size:
            # Align legacy sequential .part files to complete chunk boundaries so
            # Xet and HTTP range backends agree on exact resumed bytes.
            return True, (length // chunk) * chunk
        return True, length
    _, finished = resume_state(partial, size, digest, chunk)
    if not finished:
        return True, 0
    if finished == set(range(len(finished))):
        return True, min(size, len(finished) * chunk)
    return False, 0


def _sha256_file_range(
    path: Path,
    length: int,
    task=None,
    abort_event: threading.Event | None = None,
) -> hashlib._Hash:
    hasher = hashlib.sha256()
    if length <= 0:
        return hasher
    remaining = length
    hashed = 0
    evict_cursor = 0
    with path.open("rb") as handle:
        fd = handle.fileno()
        _hint_sequential_read(fd, 0, length)
        while remaining > 0:
            if task is not None and callable(getattr(task, "check", None)):
                task.check()
            if abort_event is not None and abort_event.is_set():
                raise RuntimeError("其他文件下载失败，已暂停下载")
            block = handle.read(min(HASH_READ_BYTES, remaining))
            if not block:
                raise RuntimeError("校验时读取部分文件不完整")
            hasher.update(block)
            got = len(block)
            remaining -= got
            hashed += got
            if hashed - evict_cursor >= CHUNK:
                _hint_evict_page_cache(fd, evict_cursor, hashed - evict_cursor)
                evict_cursor = hashed
        if hashed > evict_cursor:
            _hint_evict_page_cache(fd, evict_cursor, hashed - evict_cursor)
    return hasher


def _download_single_stream(
    url: str,
    headers: dict[str, str],
    partial: Path,
    size: int,
    task,
    *,
    get=None,
    session_getter: Callable[[], requests.Session] | None = None,
    on_progress: Callable[[int], None],
    on_reset_resumed: Callable[[int], None] | None = None,
    register_response: Callable[[int, object], None] | None = None,
    unregister_response: Callable[[int], None] | None = None,
    reprobe_fn: Callable[[str], tuple[str, dict[str, str]] | None] | None = None,
    abort_event: threading.Event | None = None,
    attempts: int = 3,
    retry_delay: float = 0.5,
) -> str:
    """Single-connection resumable stream download with inline SHA-256 computation."""
    if partial.is_symlink():
        raise ValueError(f"下载临时文件不能是符号链接：{partial.name}")
    partial.parent.mkdir(parents=True, exist_ok=True)
    meta = metadata_path(partial)
    if meta.is_symlink():
        raise ValueError(f"下载元数据文件不能是符号链接：{meta.name}")
    if meta.exists():
        if partial.exists() and not partial.is_dir():
            partial.unlink(missing_ok=True)
        meta.unlink(missing_ok=True)
    offset = partial.stat().st_size if partial.exists() else 0
    if offset > size:
        partial.unlink()
        offset = 0

    def check():
        task.check()
        if abort_event is not None and abort_event.is_set():
            raise RuntimeError("其他文件下载失败，已暂停下载")

    on_progress(offset)
    if offset == size:
        if size == 0 and not partial.exists():
            partial.open("wb").close()
        return _sha256_file_range(partial, size, task, abort_event=abort_event).hexdigest()

    hasher = _sha256_file_range(partial, offset, task) if offset > 0 else hashlib.sha256()
    max_requests = max(16, min(256, (size // (1024 * 1024)) + 16))
    error_attempts = 0
    short_attempts = 0
    total_requests = 0
    stats = task.transfer
    active_url = url
    active_headers = dict(headers)

    while offset < size:
        if total_requests >= max_requests:
            raise RuntimeError("单连接分段续传次数超限，已保留已完成部分以便续传")
        total_requests += 1
        check()
        if partial.is_symlink():
            raise ValueError(f"下载临时文件不能是符号链接：{partial.name}")
        req_headers = dict(active_headers)
        req_headers["Accept-Encoding"] = "identity"
        if offset:
            req_headers["Range"] = f"bytes={offset}-"
        before_offset = offset
        response_status = 0
        if get is not None:
            fetch = get
        elif session_getter is not None:
            fetch = session_getter().get
        else:
            raise RuntimeError("缺少 HTTP 下载客户端")
        with stats.lock:
            stats.active += 1
        try:
            with fetch(
                active_url, headers=req_headers, stream=True, timeout=(10, 30)
            ) as response:
                resp_key = id(response)
                if register_response is not None:
                    register_response(resp_key, response)
                try:
                    check()
                    response_status = response.status_code
                    if response_status in (401, 403, 410) and reprobe_fn is not None:
                        refreshed = reprobe_fn(active_url)
                        if refreshed is not None:
                            active_url, active_headers = refreshed
                            continue
                    if response_status == 416 and offset > 0:
                        error_attempts += 1
                        if on_reset_resumed is not None:
                            on_reset_resumed(offset)
                        partial.unlink(missing_ok=True)
                        offset = 0
                        hasher = hashlib.sha256()
                        on_progress(0)
                        if error_attempts >= attempts:
                            raise RuntimeError("单连接下载失败（HTTP 416）")
                        continue
                    response.raise_for_status()
                    if offset and response_status != 206:
                        if on_reset_resumed is not None:
                            on_reset_resumed(offset)
                        offset = 0
                        hasher = hashlib.sha256()
                        on_progress(0)
                    if response_status == 206:
                        cr = response.headers.get("Content-Range", "").strip()
                        if not cr.startswith(f"bytes {offset}-") or (
                            "/" in cr and not cr.endswith(f"/{size}")
                        ):
                            raise RuntimeError("下载范围响应不匹配，请重试")
                    if partial.is_symlink():
                        raise ValueError(f"下载临时文件不能是符号链接：{partial.name}")
                    with partial.open("ab" if offset else "wb") as stream:
                        try:
                            for block in response.iter_content(1024**2):
                                check()
                                if not block:
                                    continue
                                if offset + len(block) > size:
                                    raise RuntimeError("远端文件大于清单声明的大小")
                                stream.write(block)
                                hasher.update(block)
                                offset += len(block)
                                stats.wire(len(block))
                                on_progress(offset)
                        finally:
                            stream.flush()
                            try:
                                os.fsync(stream.fileno())
                            except OSError:
                                pass
                finally:
                    if unregister_response is not None:
                        unregister_response(resp_key)
            if offset >= size:
                return hasher.hexdigest()
            if offset > before_offset:
                error_attempts = 0
                if response_status == 206:
                    continue
                short_attempts += 1
                if short_attempts >= attempts:
                    raise RuntimeError("单连接下载提前中断，已保留已完成部分以便续传")
                task.note(
                    f"单连接传输提前结束，正在从 {offset}/{size} 字节续传（重试 {short_attempts}/{attempts - 1}）",
                    "warning",
                )
                wait_until = time.monotonic() + min(1.0, 0.25 * short_attempts)
                while time.monotonic() < wait_until:
                    check()
                    if task.cancel.wait(min(0.1, max(0.0, wait_until - time.monotonic()))):
                        task.check()
                continue
            error_attempts += 1
            if error_attempts >= attempts:
                raise RuntimeError("单连接下载未完成，已保留已完成部分以便续传")
            task.note(
                f"单连接下载未取得进展，重试 {error_attempts}/{attempts - 1}",
                "warning",
            )
            wait_until = time.monotonic() + min(2.0, retry_delay * error_attempts)
            while time.monotonic() < wait_until:
                check()
                if task.cancel.wait(min(0.1, max(0.0, wait_until - time.monotonic()))):
                    task.check()
        except requests.HTTPError as exc:
            check()
            response_obj = getattr(exc, "response", None)
            status_code = getattr(response_obj, "status_code", None)
            if status_code in (401, 403, 410) and reprobe_fn is not None:
                refreshed = reprobe_fn(active_url)
                if refreshed is not None:
                    active_url, active_headers = refreshed
                    continue
            if status_code in (401, 403):
                raise RuntimeError(
                    f"单连接下载鉴权失败（HTTP {status_code}），请在设置中检查 Hugging Face Token"
                ) from None
            error_attempts += 1
            if (
                status_code not in (408, 429, 500, 502, 503, 504)
                or error_attempts >= attempts
            ):
                raise RuntimeError(
                    f"单连接下载失败（HTTP {status_code or type(exc).__name__}），已保留已完成部分以便续传"
                ) from None
            delay = (
                parse_retry_after(response_obj, retry_delay * (2 ** (error_attempts - 1)))
                if status_code == 429
                else retry_delay * (2 ** (error_attempts - 1))
            )
            task.note(
                f"单连接下载重试 {error_attempts}/{attempts - 1}（HTTP {status_code or type(exc).__name__}）",
                "warning",
            )
            wait_until = time.monotonic() + delay
            while time.monotonic() < wait_until:
                check()
                if task.cancel.wait(min(0.1, max(0.0, wait_until - time.monotonic()))):
                    task.check()
        except requests.exceptions.InvalidHeader:
            raise RuntimeError(
                "单连接下载请求头无效，请在设置中检查 Hugging Face Token 是否包含非法字符"
            ) from None
        except RuntimeError:
            raise
        except Exception as exc:
            check()
            error_attempts += 1
            if error_attempts >= attempts:
                raise RuntimeError(
                    f"单连接下载失败（{type(exc).__name__}），已保留已完成部分以便续传"
                ) from None
            task.note(
                f"单连接下载重试 {error_attempts}/{attempts - 1}（{type(exc).__name__}）",
                "warning",
            )
            wait_until = time.monotonic() + min(2.0, retry_delay * error_attempts)
            while time.monotonic() < wait_until:
                check()
                if task.cancel.wait(min(0.1, max(0.0, wait_until - time.monotonic()))):
                    task.check()
        finally:
            with stats.lock:
                stats.active -= 1
    return hasher.hexdigest()


def parallel_file(
    url,
    headers,
    partial,
    size,
    digest,
    task,
    done,
    threads=16,
    chunk=CHUNK,
    get=None,
    attempts=4,
    retry_delay=1,
    progress_range: tuple[float, float] | None = None,
    prefix_hasher: ColabOnePrefixHasher | None = None,
):
    """Download a single file in parallel fixed-size ranges.

    Uses positional writes (`os.pwrite`) and batched fsync durability journaling so
    high concurrency never stalls behind per-chunk whole-file fsync storms.
    """
    stats = task.transfer
    active_range = (
        progress_range
        if progress_range is not None
        else getattr(stats, "progress_range", None)
    )
    meta = metadata_path(partial)
    if partial.is_symlink():
        raise ValueError(f"下载临时文件不能是符号链接：{partial.name}")
    if meta.is_symlink():
        raise ValueError(f"下载元数据文件不能是符号链接：{meta.name}")
    identity, finished = resume_state(partial, size, digest, chunk)
    lock = threading.RLock()
    pwrite_fallback_lock = threading.Lock()
    abort = threading.Event()
    total_chunks = math.ceil(size / chunk) if size > 0 else 0
    lengths = {i: min(chunk, size - i * chunk) for i in range(total_chunks)}
    positions = {i: lengths[i] if i in finished else 0 for i in lengths}
    completed_bytes = sum(positions.values())
    with stats.lock:
        stats.resumed += completed_bytes
        stats.downloaded = done + completed_bytes
        initial_total = stats.total
    if initial_total > 0 and (done + completed_bytes) > 0:
        _set_task_progress(
            task, _map_progress((done + completed_bytes) / initial_total, active_range)
        )
    task.note(
        f"分块下载：{len(lengths)} 块，每块最多 {chunk // 1024**2} MiB，并发上限 {threads}；复用 {completed_bytes / 1024**2:.1f} MiB"
    )
    partial.parent.mkdir(parents=True, exist_ok=True)
    # Persist range metadata BEFORE creating/truncating the sparse partial file so
    # sparse file length is never mistaken for sequentially downloaded data.
    journal = ColabOneChunkJournal(meta, identity, finished, fd=None)
    open_flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
    write_fd = os.open(partial, open_flags, 0o666)
    local = threading.local()
    sessions: list[requests.Session] = []
    active_responses: dict[int, object] = {}

    def abort_active_responses() -> None:
        with lock:
            open_responses = list(active_responses.values())
        for resp in open_responses:
            _abort_response(resp)

    def close_sessions() -> None:
        with lock:
            open_sessions = list(sessions)
            sessions.clear()
        for session in open_sessions:
            try:
                session.close()
            except Exception:
                pass

    def check():
        task.check()
        if abort.is_set():
            raise RuntimeError("其他分块失败，已暂停下载")

    def update(index, amount):
        should_report = False
        with lock:
            positions[index] = amount
            downloaded = done + sum(positions.values())
            with stats.lock:
                stats.downloaded = downloaded
                stats.phase = "downloading"
                total_bytes = stats.total
                now = time.monotonic()
                if now - stats.last_report >= 5:
                    stats.last_report = now
                    should_report = True
        if total_bytes > 0:
            _set_task_progress(
                task, _map_progress(downloaded / total_bytes, active_range)
            )
        if should_report:
            view = stats.snapshot()
            task.note(
                f"进度 {100 * downloaded / max(1, total_bytes):.1f}% · "
                f"{downloaded / 1024**3:.2f}/{total_bytes / 1024**3:.2f} GiB · "
                f"{view['speed_bps'] / 1024**2:.1f} MiB/s · {view['connections']} 个连接"
            )

    def worker(index):
        start, end = index * chunk, min((index + 1) * chunk, size) - 1
        expected = end - start + 1
        if get is None:
            if not hasattr(local, "session"):
                local.session = _new_download_session(pool_size=threads)
                with lock:
                    sessions.append(local.session)
            fetch = local.session.get
        else:
            fetch = get
        for attempt in range(attempts):
            check()
            update(index, 0)
            with stats.lock:
                stats.active += 1
            try:
                with fetch(
                    url,
                    headers=dict(
                        headers,
                        Range=f"bytes={start}-{end}",
                        **{"Accept-Encoding": "identity"},
                    ),
                    stream=True,
                    timeout=(10, 10),
                ) as response:
                    resp_key = id(response)
                    with lock:
                        active_responses[resp_key] = response
                    try:
                        check()
                        response.raise_for_status()
                        if response.status_code == 200:
                            raise ColabOneRangeUnsupportedError(
                                "下载源不支持分段请求，切换为单连接"
                            )
                        if (
                            response.status_code != 206
                            or response.headers.get("Content-Range", "").strip()
                            != f"bytes {start}-{end}/{size}"
                        ):
                            raise RuntimeError("分块范围与清单不一致")
                        written = 0
                        for block in response.iter_content(ITER_CHUNK_BYTES):
                            check()
                            if not block:
                                continue
                            if written + len(block) > expected:
                                raise RuntimeError("分块返回了超出范围的数据")
                            _pwrite_all(
                                write_fd,
                                block,
                                start + written,
                                fallback_lock=pwrite_fallback_lock,
                            )
                            written += len(block)
                            stats.wire(len(block))
                            update(index, written)
                        if written != expected:
                            raise RuntimeError("分块传输未完成")
                    finally:
                        with lock:
                            active_responses.pop(resp_key, None)
                if journal is not None:
                    journal.record_written(index)
                if prefix_hasher is not None:
                    prefix_hasher.mark_ready(index)
                return
            except ColabOneRangeUnsupportedError:
                raise
            except requests.HTTPError as exc:
                check()
                response_obj = getattr(exc, "response", None)
                status_code = getattr(response_obj, "status_code", None)
                if status_code in (401, 403):
                    raise RuntimeError(
                        f"模型下载鉴权失败（HTTP {status_code}），请在设置中配置有效的 Hugging Face Token"
                    ) from None
                if (
                    status_code in (404, 410)
                    or (
                        status_code is not None
                        and 400 <= status_code < 500
                        and status_code not in (408, 429)
                    )
                    or attempt + 1 >= attempts
                ):
                    raise RuntimeError(
                        f"分块 {index + 1}/{len(lengths)} 下载失败（HTTP {status_code or type(exc).__name__}），已保留完成的分块，可重试续传"
                    ) from None
                if status_code == 429:
                    retry_after = parse_retry_after(
                        response_obj, retry_delay * (2**attempt)
                    )
                    jitter = random.uniform(0.0, min(1.0, retry_after * 0.25))
                    delay = retry_after + jitter
                else:
                    delay = retry_delay * (2**attempt)
                task.note(
                    f"分块 {index + 1}/{len(lengths)} 重试 {attempt + 1}/{attempts - 1}（HTTP {status_code or type(exc).__name__}）",
                    "warning",
                )
                wait_until = time.monotonic() + delay
                while time.monotonic() < wait_until:
                    check()
                    if task.cancel.wait(
                        min(0.1, max(0.0, wait_until - time.monotonic()))
                    ):
                        task.check()
            except Exception as exc:
                check()
                if attempt + 1 >= attempts:
                    raise RuntimeError(
                        f"分块 {index + 1}/{len(lengths)} 下载失败（{type(exc).__name__}），已保留完成的分块，可重试续传"
                    ) from None
                task.note(
                    f"分块 {index + 1}/{len(lengths)} 重试 {attempt + 1}/{attempts - 1}（{type(exc).__name__}）",
                    "warning",
                )
                wait_until = time.monotonic() + retry_delay * 2**attempt
                while time.monotonic() < wait_until:
                    check()
                    if task.cancel.wait(
                        min(0.1, max(0.0, wait_until - time.monotonic()))
                    ):
                        task.check()
            finally:
                with stats.lock:
                    stats.active -= 1

    cancel_event = getattr(task, "cancel", None)
    executor = ThreadPoolExecutor(max_workers=threads)
    pending: set = set()
    try:
        os.ftruncate(write_fd, size)
        journal.set_fd(write_fd)
        pending = {executor.submit(worker, i) for i in lengths if i not in finished}
        try:
            while pending:
                if cancel_event is not None and cancel_event.is_set():
                    abort.set()
                    for future in pending:
                        future.cancel()
                    abort_active_responses()
                    task.check()
                done_futures, pending = wait(
                    pending, timeout=0.1, return_when=FIRST_COMPLETED
                )
                if cancel_event is not None and cancel_event.is_set():
                    abort.set()
                    for future in pending:
                        future.cancel()
                    abort_active_responses()
                    task.check()
                for future in done_futures:
                    future.result()
        except BaseException:
            abort.set()
            for future in pending:
                future.cancel()
            abort_active_responses()
            raise
    finally:
        abort_active_responses()
        executor.shutdown(wait=True)
        try:
            if journal is not None:
                journal.flush(force=True)
                journal.set_fd(None)
            else:
                os.fsync(write_fd)
        except OSError:
            pass
        try:
            os.close(write_fd)
        except OSError:
            pass
        close_sessions()


class _HttpActiveFile:
    """Per-file runtime state inside the balanced multi-file HTTP range pool."""

    def __init__(
        self,
        item: ColabOneDownloadItem,
        source: ColabOneResolvedSource,
        *,
        chunk: int,
        task,
        abort_event: threading.Event,
        is_single: bool,
    ):
        self.item = item
        self.source = source
        self.chunk = chunk
        self.task = task
        self.is_single = is_single
        self.lock = threading.RLock()
        self.reprobe_lock = threading.Lock()
        self.pwrite_fallback_lock = threading.Lock()
        self.file_abort = threading.Event()
        self.range_fallback_triggered = False
        self.reprobe_count = 0
        self.last_reprobe_at = 0.0
        self.in_flight = 0
        self.single_dispatched = False
        self.finalizing = False
        self.active_responses: dict[int, object] = {}
        self.write_fd: int | None = None
        self.journal: ColabOneChunkJournal | None = None
        self.prefix_hasher: ColabOnePrefixHasher | None = None
        self.pending_chunks: deque[int] = deque()
        self.lengths: dict[int, int] = {}
        self.positions: dict[int, int] = {}
        self.initial_resumed = 0
        self.single_digest: str | None = None

        if not is_single:
            identity, finished = resume_state(
                item.partial, item.size, item.sha256, chunk
            )
            total_chunks = math.ceil(item.size / chunk) if item.size > 0 else 0
            self.lengths = {
                i: min(chunk, item.size - i * chunk) for i in range(total_chunks)
            }
            self.positions = {
                i: self.lengths[i] if i in finished else 0 for i in self.lengths
            }
            self.initial_resumed = sum(self.positions.values())
            item.partial.parent.mkdir(parents=True, exist_ok=True)
            # Persist range metadata BEFORE creating/truncating the sparse partial file.
            self.journal = ColabOneChunkJournal(
                metadata_path(item.partial), identity, finished, fd=None
            )
            open_flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
            self.write_fd = os.open(item.partial, open_flags, 0o666)
            os.ftruncate(self.write_fd, item.size)
            self.journal.set_fd(self.write_fd)
            self.prefix_hasher = ColabOnePrefixHasher(
                item.partial,
                item.size,
                chunk,
                finished,
                task,
                abort_event,
            ).start()
            self.pending_chunks = deque(i for i in self.lengths if i not in finished)
        else:
            if item.partial.is_symlink():
                raise ValueError(f"下载临时文件不能是符号链接：{item.partial.name}")
            item.partial.parent.mkdir(parents=True, exist_ok=True)
            meta = metadata_path(item.partial)
            if meta.is_symlink():
                raise ValueError(f"下载元数据文件不能是符号链接：{meta.name}")
            if meta.exists():
                if item.partial.exists() and not item.partial.is_dir():
                    item.partial.unlink(missing_ok=True)
                meta.unlink(missing_ok=True)
            elif item.partial.exists():
                cur_len = item.partial.stat().st_size
                if cur_len <= item.size:
                    self.initial_resumed = cur_len

    def has_dispatchable_work(self) -> bool:
        with self.lock:
            if self.finalizing or self.file_abort.is_set():
                return False
            if self.is_single:
                return not self.single_dispatched
            return bool(self.pending_chunks)

    def current_downloaded(self) -> int:
        with self.lock:
            return sum(self.positions.values())

    def abort_responses(
        self, abort_fn: Callable[[object], None] | None = None
    ) -> None:
        with self.lock:
            resps = list(self.active_responses.values())
        ab = abort_fn if abort_fn is not None else _abort_response
        for resp in resps:
            try:
                ab(resp)
            except Exception:
                pass
            close_fn = getattr(resp, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass

    def close_io(
        self,
        *,
        flush_journal: bool = True,
        fsync_data: bool | None = None,
        abort_hasher: bool = False,
    ) -> None:
        if abort_hasher and self.prefix_hasher is not None:
            self.prefix_hasher.abort()
        if flush_journal and self.journal is not None:
            try:
                self.journal.flush(force=True)
            except OSError:
                pass
        should_fsync = flush_journal if fsync_data is None else bool(fsync_data)
        if self.write_fd is not None:
            fd = self.write_fd
            self.write_fd = None
            if self.journal is not None:
                self.journal.set_fd(None)
            try:
                if should_fsync:
                    os.fsync(fd)
            except OSError:
                pass
            try:
                os.close(fd)
            except OSError:
                pass


def download_files_parallel(
    items: list[ColabOneDownloadItem],
    task,
    *,
    done_initial: int = 0,
    completed_initial_files: int = 0,
    threads: int = 16,
    max_concurrent_files: int = DEFAULT_MAX_CONCURRENT_FILES,
    chunk: int = CHUNK,
    get=None,
    attempts: int = 4,
    retry_delay: float = 1.0,
    progress_range: tuple[float, float] | None = None,
    enable_xet: bool = True,
    file_label: str = "文件",
    single_message_fn: Callable[[ColabOneDownloadItem], str] | None = None,
    verify_error_fn: Callable[[ColabOneDownloadItem], str] | None = None,
    abort_response_fn: Callable[[object], None] | None = None,
) -> None:
    """Download and verify multiple model files with balanced concurrency and online SHA-256.

    - Uses Hugging Face Xet (`hf_xet`) Rust CAS streams when supported and available,
      automatically falling back to the balanced multi-file HTTP range pool on any
      non-auth/non-cancel Xet error while retaining completed 64 MiB prefix blocks.
    - Runs 2-4 files concurrently sharing the bounded `threads` (16/32) pool, defeating
      per-file CDN throttling and eliminating tail-latency and verification stalls.
    - Computes SHA-256 online during streaming / from hot page cache prefix chunks and
      finalizes completed files asynchronously while remaining files download at full speed.
    """
    if not items:
        return

    stats: ColabOneTransfer = task.transfer
    active_range = (
        progress_range
        if progress_range is not None
        else getattr(stats, "progress_range", None)
    )
    clamped_threads = max(1, int(threads))
    clamped_max_files = max(1, min(4, int(max_concurrent_files), len(items)))

    coord_lock = threading.RLock()
    global_abort = threading.Event()
    file_downloaded: dict[int, int] = {}
    file_last_ui_sync: dict[int, float] = {}
    group_in_flight_bytes: dict[tuple[str, str], int] = {}
    active_downloading: dict[int, ColabOneDownloadItem] = {}
    active_verifying: dict[int, ColabOneDownloadItem] = {}
    completed_files = max(0, int(completed_initial_files))
    used_backends: set[str] = set()
    cancel_callbacks: list[Callable[[], None]] = []

    def _register_cancel_cb(cb: Callable[[], None]) -> None:
        with coord_lock:
            cancel_callbacks.append(cb)

    def _run_cancel_cbs() -> None:
        global_abort.set()
        with coord_lock:
            cbs = list(cancel_callbacks)
        for cb in cbs:
            try:
                cb()
            except Exception:
                pass

    prev_cancel_hook = _install_task_cancel_hook(task, _run_cancel_cbs)

    def _format_parallel_message(sorted_active: list[ColabOneDownloadItem]) -> str:
        names = [
            PurePosixPath(it.display_name).name or it.display_name
            for it in sorted_active
        ]
        if len(names) == 2:
            return f"并行下载 2 个文件 · {names[0]}、{names[1]}"
        return f"并行下载 {len(names)} 个文件 · {names[0]}、{names[1]} 等"

    def _sync_transfer_locked(*, update_message: bool = True) -> tuple[int, int, bool]:
        base_downloaded = done_initial + sum(file_downloaded.values())
        should_report = False
        sorted_active = sorted(active_downloading.values(), key=lambda it: it.index)
        raw_in_flight = sum(group_in_flight_bytes.values())
        if sorted_active and raw_in_flight > 0:
            active_remaining = sum(
                max(0, it.size - file_downloaded.get(it.index, 0))
                for it in sorted_active
            )
            in_flight_extra = min(raw_in_flight, max(0, active_remaining - 1))
        else:
            in_flight_extra = 0
        downloaded = base_downloaded + in_flight_extra
        with stats.lock:
            prev_phase = stats.phase
            stats.downloaded = downloaded
            stats.active_files = len(sorted_active)
            stats.active_filenames = [it.display_name for it in sorted_active]
            stats.verifying_files = len(active_verifying)
            stats.completed_files = completed_files
            if len(used_backends) > 1:
                stats.backend = "mixed"
            elif len(used_backends) == 1:
                stats.backend = next(iter(used_backends))
            if sorted_active:
                stats.phase = "downloading"
                if prev_phase != "downloading" and stats.received == 0:
                    stats.start_transfer_window()
                primary = sorted_active[0]
                stats.file = primary.display_name
                stats.index = primary.index
            elif active_verifying:
                stats.phase = "verifying"
                primary = min(active_verifying.values(), key=lambda it: it.index)
                stats.file = primary.display_name
                stats.index = primary.index
            total_bytes = stats.total
            now = time.monotonic()
            if sorted_active and now - stats.last_report >= 5:
                stats.last_report = now
                should_report = True
        msg_to_set: str | None = None
        if update_message:
            if len(sorted_active) > 1:
                msg_to_set = _format_parallel_message(sorted_active)
            elif len(sorted_active) == 1:
                only = sorted_active[0]
                msg_to_set = (
                    single_message_fn(only)
                    if single_message_fn is not None
                    else only.display_name
                )
            elif active_verifying:
                primary = min(active_verifying.values(), key=lambda it: it.index)
                msg_to_set = f"校验 SHA-256 · {primary.display_name}"
        if msg_to_set is not None:
            _set_task_message(task, msg_to_set)
        return downloaded, total_bytes, should_report

    def _report_progress_if_due(downloaded: int, total_bytes: int, should_report: bool) -> None:
        if total_bytes > 0:
            _set_task_progress(
                task, _map_progress(downloaded / total_bytes, active_range)
            )
        if should_report:
            view = stats.snapshot()
            active_f = int(view.get("active_files") or 0)
            backend_tag = (
                " · Xet"
                if view.get("backend") == "xet"
                else (" · Xet+HTTP" if view.get("backend") == "mixed" else "")
            )
            file_suffix = f" · 并行 {active_f} 个文件" if active_f > 1 else ""
            task.note(
                f"进度 {100 * downloaded / max(1, total_bytes):.1f}% · "
                f"{downloaded / 1024**3:.2f}/{total_bytes / 1024**3:.2f} GiB · "
                f"{view['speed_bps'] / 1024**2:.1f} MiB/s · {view['connections']} 个连接{file_suffix}{backend_tag}"
            )

    def _update_file_bytes(
        item: ColabOneDownloadItem, amount: int, *, force: bool = False
    ) -> None:
        clamped = max(0, min(item.size, int(amount)))
        now = time.monotonic()
        if (
            not force
            and clamped > 0
            and clamped < item.size
            and (now - file_last_ui_sync.get(item.index, 0.0)) < 0.08
        ):
            return
        with coord_lock:
            file_last_ui_sync[item.index] = now
            file_downloaded[item.index] = clamped
            downloaded, total_bytes, should_report = _sync_transfer_locked(
                update_message=False
            )
        _report_progress_if_due(downloaded, total_bytes, should_report)

    def _update_many_file_bytes(
        updates: dict[int, tuple[ColabOneDownloadItem, int]],
        *,
        only_active: bool = False,
        queued_pool: dict[int, ColabOneDownloadItem] | None = None,
        group_in_flight: tuple[tuple[str, str], int] | None = None,
        group_poll_effective: tuple[tuple[str, str], list[int], int] | None = None,
        skip_groups: set[tuple[str, str]] | None = None,
        max_active: int | None = None,
    ) -> None:
        if not updates and group_in_flight is None and group_poll_effective is None:
            return
        now = time.monotonic()
        active_progress_indices = {
            u_idx for u_idx, (_u_item, u_amt) in updates.items() if int(u_amt) > 0
        }
        with coord_lock:
            applied = False
            promoted = False
            if group_in_flight is not None:
                g_key, g_bytes = group_in_flight
                if skip_groups is None or g_key not in skip_groups:
                    clamped_g = max(0, int(g_bytes))
                    if group_in_flight_bytes.get(g_key, 0) != clamped_g:
                        if clamped_g > 0:
                            group_in_flight_bytes[g_key] = clamped_g
                        else:
                            group_in_flight_bytes.pop(g_key, None)
                        applied = True
            if group_poll_effective is not None:
                g_key, g_indices, g_effective = group_poll_effective
                if skip_groups is None or g_key not in skip_groups:
                    g_file_sum = sum(file_downloaded.get(i, 0) for i in g_indices)
                    clamped_g = max(0, int(g_effective) - g_file_sum)
                    if group_in_flight_bytes.get(g_key, 0) != clamped_g:
                        if clamped_g > 0:
                            group_in_flight_bytes[g_key] = clamped_g
                        else:
                            group_in_flight_bytes.pop(g_key, None)
                        applied = True
            for idx, (item, amount) in updates.items():
                clamped = max(0, min(item.size, int(amount)))
                if only_active and idx not in active_downloading:
                    if queued_pool is not None and idx in queued_pool:
                        if clamped <= 0:
                            continue
                        if (
                            max_active is not None
                            and len(active_downloading) >= max_active
                        ):
                            demote_idx = None
                            for cand_idx in sorted(active_downloading, reverse=True):
                                if (
                                    cand_idx not in updates
                                    and file_downloaded.get(cand_idx, 0) == 0
                                ):
                                    demote_idx = cand_idx
                                    break
                            if demote_idx is None:
                                for cand_idx in sorted(
                                    active_downloading, reverse=True
                                ):
                                    if (
                                        cand_idx not in active_progress_indices
                                        and file_downloaded.get(cand_idx, 0) == 0
                                    ):
                                        demote_idx = cand_idx
                                        break
                            if demote_idx is not None:
                                queued_pool[demote_idx] = active_downloading.pop(
                                    demote_idx
                                )
                        queued_pool.pop(idx, None)
                        active_downloading[idx] = item
                        promoted = True
                    else:
                        continue
                file_last_ui_sync[idx] = now
                if file_downloaded.get(idx) != clamped:
                    file_downloaded[idx] = clamped
                    applied = True
            if not applied and not promoted:
                return
            downloaded, total_bytes, should_report = _sync_transfer_locked(
                update_message=promoted
            )
        _report_progress_if_due(downloaded, total_bytes, should_report)

    def _mark_downloading(item: ColabOneDownloadItem) -> None:
        with coord_lock:
            active_verifying.pop(item.index, None)
            active_downloading[item.index] = item
            downloaded, total_bytes, should_report = _sync_transfer_locked(
                update_message=True
            )
        _report_progress_if_due(downloaded, total_bytes, should_report)

    def _mark_verifying(item: ColabOneDownloadItem) -> None:
        with coord_lock:
            active_downloading.pop(item.index, None)
            active_verifying[item.index] = item
            downloaded, total_bytes, _ = _sync_transfer_locked(update_message=True)
        if total_bytes > 0:
            _set_task_progress(
                task, _map_progress(downloaded / total_bytes, active_range)
            )

    def _mark_completed(item: ColabOneDownloadItem) -> None:
        nonlocal completed_files
        with coord_lock:
            active_downloading.pop(item.index, None)
            active_verifying.pop(item.index, None)
            file_downloaded[item.index] = item.size
            completed_files += 1
            downloaded, total_bytes, _ = _sync_transfer_locked(update_message=True)
        if total_bytes > 0:
            _set_task_progress(
                task, _map_progress(downloaded / total_bytes, active_range)
            )

    def _finalize_verified_file(
        item: ColabOneDownloadItem, computed_sha256: str
    ) -> None:
        task.check()
        if (
            not item.partial.exists()
            or item.partial.is_symlink()
            or item.partial.stat().st_size != item.size
            or (bool(item.sha256) and computed_sha256.lower() != item.sha256.lower())
        ):
            if item.partial.exists() and not item.partial.is_dir():
                item.partial.unlink(missing_ok=True)
            metadata_path(item.partial).unlink(missing_ok=True)
            err_msg = (
                verify_error_fn(item)
                if verify_error_fn is not None
                else "文件校验失败，请重新下载"
            )
            raise RuntimeError(err_msg)
        if item.target.is_symlink() or item.target.is_dir():
            raise ValueError(f"下载目标路径不合法：{item.target.name}")
        os.replace(item.partial, item.target)
        metadata_path(item.partial).unlink(missing_ok=True)
        if item.on_verified is not None:
            item.on_verified()
        _mark_completed(item)
        task.note(
            f"{file_label} {item.index}/{item.file_count} 校验通过，已保存到远端：{item.display_name}"
        )

    def _prepare_initial_resume() -> dict[int, tuple[bool, int]]:
        resume_info: dict[int, tuple[bool, int]] = {}
        total_resumed = 0
        for item in items:
            if item.partial.is_symlink():
                raise ValueError(f"下载临时文件不能是符号链接：{item.partial.name}")
            if metadata_path(item.partial).is_symlink():
                raise ValueError(
                    f"下载元数据文件不能是符号链接：{metadata_path(item.partial).name}"
                )
            xet_ok, prefix_offset = _contiguous_prefix_offset(
                item.partial, item.size, item.sha256, chunk
            )
            if item.size > chunk:
                meta = metadata_path(item.partial)
                if (
                    not meta.exists()
                    and item.partial.exists()
                    and item.partial.stat().st_size == item.size
                ):
                    resumed = item.size
                else:
                    _, finished = resume_state(
                        item.partial, item.size, item.sha256, chunk
                    )
                    resumed = sum(min(chunk, item.size - i * chunk) for i in finished)
            else:
                resumed = prefix_offset
            file_downloaded[item.index] = resumed
            total_resumed += resumed
            resume_info[item.index] = (xet_ok, prefix_offset)
        if total_resumed > 0:
            with stats.lock:
                stats.resumed += total_resumed
                stats.downloaded = done_initial + total_resumed
                total_bytes = stats.total
            if total_bytes > 0:
                _set_task_progress(
                    task,
                    _map_progress((done_initial + total_resumed) / total_bytes, active_range),
                )
        return resume_info

    def _run_xet_batch(
        xet_pairs: list[tuple[ColabOneDownloadItem, ColabOneResolvedSource, int]],
        xet_threads: int,
    ) -> list[tuple[ColabOneDownloadItem, ColabOneResolvedSource]]:
        """Download Xet-capable files concurrently via hf_xet with inline SHA-256."""
        fallback: list[tuple[ColabOneDownloadItem, ColabOneResolvedSource]] = []
        hf_xet_mod = _import_hf_xet()
        if hf_xet_mod is None:
            return [(it, src) for it, src, _ in xet_pairs]

        # Group by (refresh_route, Authorization header) to fetch one CAS token per repo revision.
        groups: dict[
            tuple[str, str],
            list[tuple[ColabOneDownloadItem, ColabOneResolvedSource, int]],
        ] = {}
        for item, src, resume_offset in xet_pairs:
            assert src.xet is not None
            auth_val = str(
                src.original_headers.get("Authorization")
                or src.original_headers.get("authorization")
                or ""
            )
            groups.setdefault((src.xet.refresh_route, auth_val), []).append(
                (item, src, resume_offset)
            )

        probe_session = _new_download_session(pool_size=max(4, len(groups)))
        conn_by_key: dict[tuple[str, str], ColabOneXetConnectionInfo] = {}
        runnable: list[
            tuple[
                tuple[str, str],
                ColabOneDownloadItem,
                ColabOneResolvedSource,
                int,
            ]
        ] = []
        try:
            for key, entries in groups.items():
                task.check()
                refresh_route = key[0]
                sample_headers = entries[0][1].original_headers
                try:
                    conn_by_key[key] = _fetch_xet_connection_info(
                        probe_session, refresh_route, sample_headers
                    )
                    for item, src, resume_offset in entries:
                        runnable.append((key, item, src, resume_offset))
                except RuntimeError as exc:
                    if "鉴权失败" in str(exc):
                        raise
                    task.note(
                        f"Xet 凭据获取失败，自动回退 HTTP 多文件分块下载（{_format_exception_label(exc)}）",
                        "warning",
                    )
                    for item, src, _ in entries:
                        fallback.append((item, src))
                except Exception as exc:
                    task.note(
                        f"Xet 凭据获取失败，自动回退 HTTP 多文件分块下载（{_format_exception_label(exc)}）",
                        "warning",
                    )
                    for item, src, _ in entries:
                        fallback.append((item, src))
        finally:
            probe_session.close()

        if not runnable:
            return fallback

        xet_max_files = max(1, min(clamped_max_files, len(runnable)))
        task.note(
            f"启用 Hugging Face Xet 加速：并行下载 {len(runnable)} 个文件（同时活跃最多 {xet_max_files} 个，并发上限 {xet_threads}）"
        )
        with coord_lock:
            used_backends.add("xet")

        try:
            xet_cfg = _build_xet_config(hf_xet_mod, xet_threads, xet_max_files)
            xet_session = hf_xet_mod.XetSession(config=xet_cfg)
        except Exception as exc:
            task.note(
                f"Xet 会话初始化失败，自动回退 HTTP 多文件分块下载（{_format_exception_label(exc)}）",
                "warning",
            )
            return fallback + [(it, src) for _, it, src, _ in runnable]

        stream_groups: dict[tuple[str, str], Any] = {}
        file_groups: dict[tuple[str, str], Any] = {}
        active_streams_lock = threading.Lock()
        active_streams: list[Any] = []
        active_xet_workers = [0]
        reported_xet_conns = [0]

        def _sync_xet_connections(delta_workers: int) -> None:
            with active_streams_lock:
                active_xet_workers[0] = max(0, active_xet_workers[0] + delta_workers)
                desired = xet_threads if active_xet_workers[0] > 0 else 0
                diff = desired - reported_xet_conns[0]
                reported_xet_conns[0] = desired
            if diff != 0:
                with stats.lock:
                    stats.active = max(0, stats.active + diff)

        def _reset_xet_connections() -> None:
            with active_streams_lock:
                active_xet_workers[0] = 0
                diff = -reported_xet_conns[0]
                reported_xet_conns[0] = 0
            if diff != 0:
                with stats.lock:
                    stats.active = max(0, stats.active + diff)

        def _abort_xet() -> None:
            with active_streams_lock:
                streams_copy = list(active_streams)
                groups_copy = list(stream_groups.values()) + list(file_groups.values())
            for st in streams_copy:
                try:
                    st.cancel()
                except Exception:
                    pass
            for grp in groups_copy:
                try:
                    grp.abort()
                except Exception:
                    pass

        _register_cancel_cb(_abort_xet)

        fallback_lock = threading.Lock()
        supports_file_group = callable(
            getattr(xet_session, "new_file_download_group", None)
        )
        direct_rows = [
            row
            for row in runnable
            if supports_file_group and row[3] == 0 and row[1].size > 0
        ]
        stream_rows = [
            row
            for row in runnable
            if not (supports_file_group and row[3] == 0 and row[1].size > 0)
        ]

        try:
            # 1. Fast path for fresh files: Rust-native XetFileDownloadGroup (direct out-of-order
            #    vectored writes, zero Python GIL byte copies, zero head-of-line blocking).
            if direct_rows:
                direct_by_key: dict[
                    tuple[str, str],
                    list[tuple[ColabOneDownloadItem, ColabOneResolvedSource]],
                ] = {}
                for key, item, src, _ in direct_rows:
                    direct_by_key.setdefault(key, []).append((item, src))

                direct_handle_specs: list[
                    tuple[
                        Any,
                        ColabOneDownloadItem,
                        ColabOneResolvedSource,
                        str,
                        str,
                        dict[str, ColabOneDownloadItem],
                        dict[str, ColabOneDownloadItem],
                        threading.Lock,
                        threading.Thread,
                    ]
                ] = []
                group_wait_threads: list[threading.Thread] = []
                group_wait_errors: list[tuple[tuple[str, str], BaseException]] = []
                queued_direct_items: dict[int, ColabOneDownloadItem] = {}
                direct_started_items: list[ColabOneDownloadItem] = []
                direct_completed_indices: set[int] = set()
                finished_direct_groups: set[tuple[str, str]] = set()
                poll_group_hooks: list[
                    tuple[
                        tuple[str, str],
                        Any,
                        Callable[..., None],
                        list[float],
                        list[float],
                    ]
                ] = []
                direct_aborted = False
                verify_pool: ThreadPoolExecutor | None = None
                pending_verify: set[Any] = set()

                def _poll_direct_xet_groups() -> None:
                    if global_abort.is_set() or _is_task_cancelled(task):
                        return
                    now_mono = time.monotonic()
                    for g_key, g_obj, cb_fn, last_cb_ref, last_poll_ref in list(
                        poll_group_hooks
                    ):
                        if g_key in finished_direct_groups:
                            continue
                        if now_mono - last_cb_ref[0] < _XET_POLL_STALE_SECONDS:
                            continue
                        if now_mono - last_poll_ref[0] < _XET_POLL_MIN_INTERVAL_SECONDS:
                            continue
                        prog_fn = getattr(g_obj, "progress", None)
                        if not callable(prog_fn):
                            continue
                        last_poll_ref[0] = now_mono
                        try:
                            grp_rep = prog_fn()
                        except Exception:
                            continue
                        if grp_rep is not None:
                            cb_fn(grp_rep, None, from_poll=True)

                def _promote_queued_direct() -> None:
                    with coord_lock:
                        changed = False
                        while (
                            len(active_downloading) < xet_max_files
                            and queued_direct_items
                        ):
                            next_idx = min(queued_direct_items)
                            q_item = queued_direct_items.pop(next_idx)
                            active_downloading[next_idx] = q_item
                            changed = True
                        if not changed:
                            return
                        downloaded, total_bytes, should_report = _sync_transfer_locked(
                            update_message=True
                        )
                    _report_progress_if_due(downloaded, total_bytes, should_report)

                try:
                    for key, key_entries in direct_by_key.items():
                        task.check()
                        if global_abort.is_set():
                            break
                        conn_info = conn_by_key[key]
                        refresh_route = key[0]
                        sample_headers = groups[key][0][1].original_headers
                        task_id_to_item: dict[str, ColabOneDownloadItem] = {}
                        path_to_item: dict[str, ColabOneDownloadItem] = {}
                        prog_lock = threading.Lock()
                        last_total_completed = [0]
                        last_disk_completed = [0]
                        last_in_flight = [0]
                        last_cb_mono = [time.monotonic()]
                        last_poll_mono = [0.0]

                        group_total_bytes = sum(it.size for it, _ in key_entries)
                        group_item_indices = [it.index for it, _ in key_entries]

                        def _make_progress_cb(
                            id_map: dict[str, ColabOneDownloadItem],
                            path_map: dict[str, ColabOneDownloadItem],
                            last_ref: list[int],
                            last_disk_ref: list[int],
                            last_lead_ref: list[int],
                            last_cb_ref: list[float],
                            cb_lock: threading.Lock,
                            g_key: tuple[str, str],
                            g_total: int,
                            g_indices: list[int],
                        ):
                            def _on_xet_progress(
                                grp_rep, item_reps, *, from_poll: bool = False
                            ) -> None:
                                if global_abort.is_set() or _is_task_cancelled(task):
                                    return
                                if g_key in finished_direct_groups:
                                    return
                                try:
                                    total_done = max(
                                        0,
                                        int(
                                            getattr(
                                                grp_rep, "total_bytes_completed", 0
                                            )
                                            or 0
                                        ),
                                    )
                                    total_transfer_done = max(
                                        0,
                                        int(
                                            getattr(
                                                grp_rep,
                                                "total_transfer_bytes_completed",
                                                0,
                                            )
                                            or 0
                                        ),
                                    )
                                    rep_total_bytes = max(
                                        g_total,
                                        int(
                                            getattr(grp_rep, "total_bytes", 0) or 0
                                        ),
                                    )
                                    # hf_xet populates total_transfer_bytes incrementally per
                                    # reconstruction fetch batch (e.g. 256 MiB on a 55 GiB file),
                                    # so NEVER scale by rep_total_bytes / total_transfer_bytes.
                                    # Use raw wire bytes directly, clamped below rep_total_bytes
                                    # so 100% is only reached when reconstructed bytes hit disk.
                                    if total_transfer_done > 0 and rep_total_bytes > 0:
                                        est_done = min(
                                            max(0, rep_total_bytes - 1),
                                            total_transfer_done,
                                        )
                                    else:
                                        est_done = 0
                                    effective_done = max(total_done, est_done)
                                    in_flight_lead = max(0, effective_done - total_done)
                                    with cb_lock:
                                        if not from_poll:
                                            last_cb_ref[0] = time.monotonic()
                                        delta = max(0, effective_done - last_ref[0])
                                        if effective_done > last_ref[0]:
                                            last_ref[0] = effective_done
                                        effective_hwm = last_ref[0]
                                        disk_delta = max(
                                            0, total_done - last_disk_ref[0]
                                        )
                                        if total_done > last_disk_ref[0]:
                                            last_disk_ref[0] = total_done
                                        prev_lead = last_lead_ref[0]
                                        if from_poll:
                                            if effective_hwm > 0:
                                                last_lead_ref[0] = max(
                                                    last_lead_ref[0],
                                                    in_flight_lead,
                                                    1,
                                                )
                                        else:
                                            last_lead_ref[0] = in_flight_lead
                                        id_snapshot = dict(id_map)
                                        path_snapshot = dict(path_map)
                                    if delta > 0:
                                        stats.wire(delta)
                                    if disk_delta > 0:
                                        stats.record_disk_flush(disk_delta)
                                    if from_poll:
                                        if (
                                            delta > 0
                                            or disk_delta > 0
                                            or effective_hwm > 0
                                        ):
                                            _update_many_file_bytes(
                                                {},
                                                only_active=True,
                                                group_poll_effective=(
                                                    g_key,
                                                    g_indices,
                                                    effective_hwm,
                                                ),
                                                skip_groups=finished_direct_groups,
                                            )
                                        return
                                    batch_updates: dict[
                                        int, tuple[ColabOneDownloadItem, int]
                                    ] = {}
                                    if isinstance(item_reps, dict):
                                        for tid, rep in item_reps.items():
                                            it = id_snapshot.get(str(tid))
                                            if it is None:
                                                rep_name = getattr(
                                                    rep, "item_name", None
                                                )
                                                if (
                                                    isinstance(rep_name, str)
                                                    and rep_name
                                                ):
                                                    it = path_snapshot.get(rep_name)
                                            if it is None:
                                                continue
                                            b_done = max(
                                                0,
                                                int(
                                                    getattr(rep, "bytes_completed", 0)
                                                    or 0
                                                ),
                                            )
                                            batch_updates[it.index] = (it, b_done)
                                    if (
                                        batch_updates
                                        or in_flight_lead > 0
                                        or prev_lead > 0
                                    ):
                                        _update_many_file_bytes(
                                            batch_updates,
                                            only_active=True,
                                            queued_pool=queued_direct_items,
                                            group_in_flight=(g_key, in_flight_lead),
                                            skip_groups=finished_direct_groups,
                                            max_active=xet_max_files,
                                        )
                                except Exception:
                                    pass

                            return _on_xet_progress

                        try:
                            progress_cb = _make_progress_cb(
                                task_id_to_item,
                                path_to_item,
                                last_total_completed,
                                last_disk_completed,
                                last_in_flight,
                                last_cb_mono,
                                prog_lock,
                                key,
                                group_total_bytes,
                                group_item_indices,
                            )
                            fgrp = xet_session.new_file_download_group(
                                endpoint=conn_info.endpoint,
                                token=conn_info.access_token,
                                token_expiry_unix_secs=conn_info.expiration_unix_epoch,
                                token_refresh_url=refresh_route,
                                token_refresh_headers=dict(sample_headers),
                                custom_headers=_strip_sensitive_headers(sample_headers),
                                progress_callback=progress_cb,
                                progress_interval_ms=150,
                            )
                            poll_group_hooks.append(
                                (key, fgrp, progress_cb, last_cb_mono, last_poll_mono)
                            )
                            stats.set_poll_hook(_poll_direct_xet_groups)
                            with active_streams_lock:
                                file_groups[key] = fgrp
                            if _is_task_cancelled(task) or global_abort.is_set():
                                _abort_xet()
                                task.check()
                                break
                            key_specs_raw: list[
                                tuple[
                                    Any,
                                    ColabOneDownloadItem,
                                    ColabOneResolvedSource,
                                    str,
                                    str,
                                ]
                            ] = []
                            for item, src in key_entries:
                                assert src.xet is not None
                                item.partial.parent.mkdir(parents=True, exist_ok=True)
                                direct_started_items.append(item)
                                if item.partial.exists() and not item.partial.is_dir():
                                    item.partial.unlink(missing_ok=True)
                                # Persist an empty completed range journal BEFORE starting
                                # out-of-order vectored writes so a crash or kill can never
                                # mistake a sparse partial file for a valid sequential prefix.
                                atomic_json(
                                    metadata_path(item.partial),
                                    {
                                        "size": item.size,
                                        "sha256": item.sha256,
                                        "chunk": chunk,
                                        "completed": [],
                                    },
                                )
                                resolved_partial = str(item.partial.resolve())
                                with prog_lock:
                                    path_to_item[resolved_partial] = item
                                handle = fgrp.start_download_file(
                                    hf_xet_mod.XetFileInfo(
                                        src.xet.file_hash, item.size
                                    ),
                                    resolved_partial,
                                )
                                raw_tid = getattr(handle, "task_id", None)
                                tid_val = raw_tid() if callable(raw_tid) else raw_tid
                                tid_str = str(tid_val) if tid_val is not None else ""
                                if tid_str:
                                    with prog_lock:
                                        task_id_to_item[tid_str] = item
                                with coord_lock:
                                    if len(active_downloading) < xet_max_files:
                                        active_downloading[item.index] = item
                                        _sync_transfer_locked(update_message=True)
                                    else:
                                        queued_direct_items[item.index] = item
                                task.note(
                                    f"{file_label} {item.index}/{item.file_count} · {item.display_name} · {item.size / 1024**3:.2f} GiB（Xet）"
                                )
                                key_specs_raw.append(
                                    (handle, item, src, tid_str, resolved_partial)
                                )

                            _sync_xet_connections(1)

                            def _run_wait_group(g_obj=fgrp, g_key=key) -> None:
                                try:
                                    g_obj.wait_to_finish()
                                except BaseException as exc:
                                    group_wait_errors.append((g_key, exc))
                                finally:
                                    with coord_lock:
                                        finished_direct_groups.add(g_key)
                                        group_in_flight_bytes.pop(g_key, None)
                                    _sync_xet_connections(-1)

                            wt = threading.Thread(
                                target=_run_wait_group,
                                name="colabone-xet-file-group",
                                daemon=True,
                            )
                            try:
                                wt.start()
                            except BaseException:
                                _sync_xet_connections(-1)
                                raise
                            group_wait_threads.append(wt)
                            for (
                                handle,
                                item,
                                src,
                                tid_str,
                                resolved_partial,
                            ) in key_specs_raw:
                                direct_handle_specs.append(
                                    (
                                        handle,
                                        item,
                                        src,
                                        tid_str,
                                        resolved_partial,
                                        task_id_to_item,
                                        path_to_item,
                                        prog_lock,
                                        wt,
                                    )
                                )
                        except Exception as exc:
                            with coord_lock:
                                finished_direct_groups.add(key)
                                group_in_flight_bytes.pop(key, None)
                            with active_streams_lock:
                                failed_grp = file_groups.pop(key, None)
                            if failed_grp is not None:
                                try:
                                    failed_grp.abort()
                                except Exception:
                                    pass
                            if (
                                _is_task_cancelled(task)
                                or type(exc).__name__ == "ColabOneCancelledError"
                            ):
                                raise
                            task.note(
                                f"Xet 连接组建立失败，自动回退 HTTP 多文件分块下载（{_format_exception_label(exc)}）",
                                "warning",
                            )
                            with fallback_lock:
                                for item, src in key_entries:
                                    if item.partial.exists() and not item.partial.is_dir():
                                        item.partial.unlink(missing_ok=True)
                                    metadata_path(item.partial).unlink(missing_ok=True)
                                    with coord_lock:
                                        active_downloading.pop(item.index, None)
                                        queued_direct_items.pop(item.index, None)
                                        _sync_transfer_locked(update_message=True)
                                    fallback.append((item, src))
                            _promote_queued_direct()

                    if direct_handle_specs and not global_abort.is_set():
                        def _detach_spec(
                            tid_str: str,
                            resolved_partial: str,
                            id_map: dict[str, ColabOneDownloadItem],
                            path_map: dict[str, ColabOneDownloadItem],
                            cb_lock: threading.Lock,
                        ) -> None:
                            with cb_lock:
                                if tid_str:
                                    id_map.pop(tid_str, None)
                                path_map.pop(resolved_partial, None)

                        def _handle_direct_error(
                            item: ColabOneDownloadItem,
                            src: ColabOneResolvedSource,
                            tid_str: str,
                            resolved_partial: str,
                            id_map: dict[str, ColabOneDownloadItem],
                            path_map: dict[str, ColabOneDownloadItem],
                            cb_lock: threading.Lock,
                            exc: BaseException,
                        ) -> None:
                            _detach_spec(
                                tid_str, resolved_partial, id_map, path_map, cb_lock
                            )
                            if (
                                _is_task_cancelled(task)
                                or type(exc).__name__ == "ColabOneCancelledError"
                            ):
                                raise exc
                            xet_auth_cls = getattr(
                                hf_xet_mod, "XetAuthenticationError", None
                            )
                            if xet_auth_cls is not None and isinstance(
                                exc, xet_auth_cls
                            ):
                                raise RuntimeError(
                                    "模型下载鉴权失败（Xet 认证被拒），请在设置中检查 Hugging Face Token"
                                ) from None
                            if global_abort.is_set():
                                return
                            # Direct out-of-order writes have no range bitmap; clear partial before HTTP fallback.
                            if item.partial.exists() and not item.partial.is_dir():
                                item.partial.unlink(missing_ok=True)
                            metadata_path(item.partial).unlink(missing_ok=True)
                            with coord_lock:
                                active_downloading.pop(item.index, None)
                                queued_direct_items.pop(item.index, None)
                                active_verifying.pop(item.index, None)
                                file_downloaded[item.index] = 0
                                _sync_transfer_locked(update_message=True)
                            _promote_queued_direct()
                            task.note(
                                f"Xet 加速传输异常，自动回退 HTTP 多文件分块续传（{_format_exception_label(exc)}）：{item.display_name}",
                                "warning",
                            )
                            with fallback_lock:
                                fallback.append((item, src))

                        def _verify_and_finalize_direct(
                            item: ColabOneDownloadItem,
                            src: ColabOneResolvedSource,
                            tid_str: str,
                            resolved_partial: str,
                            id_map: dict[str, ColabOneDownloadItem],
                            path_map: dict[str, ColabOneDownloadItem],
                            cb_lock: threading.Lock,
                        ) -> None:
                            computed_sha256 = ""
                            xet_file_verified = False
                            try:
                                _detach_spec(
                                    tid_str,
                                    resolved_partial,
                                    id_map,
                                    path_map,
                                    cb_lock,
                                )
                                task.check()
                                if global_abort.is_set():
                                    return
                                with coord_lock:
                                    queued_direct_items.pop(item.index, None)
                                _update_file_bytes(item, item.size, force=True)
                                _mark_verifying(item)
                                _promote_queued_direct()
                                task.note(
                                    f"{file_label} {item.index}/{item.file_count} 传输完成，正在校验 SHA-256"
                                )
                                if (
                                    not item.partial.exists()
                                    or item.partial.is_symlink()
                                    or item.partial.stat().st_size != item.size
                                ):
                                    raise RuntimeError("Xet 写入文件大小与清单不一致")
                                computed_sha256 = _sha256_file_range(
                                    item.partial,
                                    item.size,
                                    task,
                                    abort_event=global_abort,
                                ).hexdigest()
                                if (
                                    item.sha256
                                    and computed_sha256.lower()
                                    != item.sha256.lower()
                                ):
                                    if (
                                        item.partial.exists()
                                        and not item.partial.is_dir()
                                    ):
                                        item.partial.unlink(missing_ok=True)
                                    metadata_path(item.partial).unlink(missing_ok=True)
                                    with coord_lock:
                                        file_downloaded[item.index] = 0
                                        active_verifying.pop(item.index, None)
                                        _sync_transfer_locked(update_message=True)
                                    task.note(
                                        f"Xet 传输校验不匹配，自动切换 HTTP 分块重新下载：{item.display_name}",
                                        "warning",
                                    )
                                    with fallback_lock:
                                        fallback.append((item, src))
                                    return
                                _fsync_file_path(item.partial)
                                xet_file_verified = True
                            except BaseException as exc:
                                _handle_direct_error(
                                    item,
                                    src,
                                    tid_str,
                                    resolved_partial,
                                    id_map,
                                    path_map,
                                    cb_lock,
                                    exc,
                                )
                                return

                            if xet_file_verified:
                                _finalize_verified_file(item, computed_sha256)
                                with coord_lock:
                                    direct_completed_indices.add(item.index)

                        use_try_result = all(
                            callable(getattr(spec[0], "try_result", None))
                            for spec in direct_handle_specs
                        )
                        if use_try_result:
                            verify_pool = ThreadPoolExecutor(
                                max_workers=max(2, xet_max_files)
                            )
                            remaining_specs = list(direct_handle_specs)
                            cancel_ev = getattr(task, "cancel", None)
                            while remaining_specs or pending_verify:
                                if _is_task_cancelled(task):
                                    _abort_xet()
                                    for fut in pending_verify:
                                        fut.cancel()
                                    task.check()
                                if global_abort.is_set():
                                    _abort_xet()
                                    for fut in pending_verify:
                                        fut.cancel()
                                    break
                                progressed_any = False
                                next_remaining = []
                                for spec in remaining_specs:
                                    (
                                        handle,
                                        item,
                                        src,
                                        tid_str,
                                        resolved_partial,
                                        id_map,
                                        path_map,
                                        cb_lock,
                                        spec_wt,
                                    ) = spec
                                    try:
                                        res = handle.try_result()
                                        if res is None and not spec_wt.is_alive():
                                            handle.result()
                                            res = True
                                    except BaseException as exc:
                                        progressed_any = True
                                        _handle_direct_error(
                                            item,
                                            src,
                                            tid_str,
                                            resolved_partial,
                                            id_map,
                                            path_map,
                                            cb_lock,
                                            exc,
                                        )
                                        continue
                                    if res is not None:
                                        progressed_any = True
                                        pending_verify.add(
                                            verify_pool.submit(
                                                _verify_and_finalize_direct,
                                                item,
                                                src,
                                                tid_str,
                                                resolved_partial,
                                                id_map,
                                                path_map,
                                                cb_lock,
                                            )
                                        )
                                    else:
                                        next_remaining.append(spec)
                                remaining_specs = next_remaining
                                if pending_verify:
                                    done_futs, pending_verify = wait(
                                        pending_verify,
                                        timeout=0.0
                                        if progressed_any
                                        else (0.05 if remaining_specs else 0.1),
                                        return_when=FIRST_COMPLETED,
                                    )
                                    if _is_task_cancelled(task):
                                        _abort_xet()
                                        for fut in pending_verify:
                                            fut.cancel()
                                        task.check()
                                    for fut in done_futs:
                                        fut.result()
                                elif remaining_specs and not progressed_any:
                                    if cancel_ev is not None:
                                        if cancel_ev.wait(0.05):
                                            _abort_xet()
                                            task.check()
                                    else:
                                        time.sleep(0.05)
                        else:
                            def _blocking_watch_direct(spec) -> None:
                                (
                                    handle,
                                    item,
                                    src,
                                    tid_str,
                                    resolved_partial,
                                    id_map,
                                    path_map,
                                    cb_lock,
                                    _spec_wt,
                                ) = spec
                                try:
                                    handle.result()
                                except BaseException as exc:
                                    _handle_direct_error(
                                        item,
                                        src,
                                        tid_str,
                                        resolved_partial,
                                        id_map,
                                        path_map,
                                        cb_lock,
                                        exc,
                                    )
                                    return
                                _verify_and_finalize_direct(
                                    item,
                                    src,
                                    tid_str,
                                    resolved_partial,
                                    id_map,
                                    path_map,
                                    cb_lock,
                                )

                            verify_pool = ThreadPoolExecutor(
                                max_workers=max(2, len(direct_handle_specs))
                            )
                            pending_verify = {
                                verify_pool.submit(_blocking_watch_direct, spec)
                                for spec in direct_handle_specs
                            }
                            while pending_verify:
                                if _is_task_cancelled(task):
                                    _abort_xet()
                                    for fut in pending_verify:
                                        fut.cancel()
                                    task.check()
                                if global_abort.is_set():
                                    _abort_xet()
                                    for fut in pending_verify:
                                        fut.cancel()
                                    break
                                done_futs, pending_verify = wait(
                                    pending_verify,
                                    timeout=0.1,
                                    return_when=FIRST_COMPLETED,
                                )
                                if _is_task_cancelled(task):
                                    _abort_xet()
                                    for fut in pending_verify:
                                        fut.cancel()
                                    task.check()
                                for fut in done_futs:
                                    fut.result()
                except BaseException:
                    direct_aborted = True
                    _abort_xet()
                    for fut in pending_verify:
                        fut.cancel()
                    raise
                finally:
                    stats.set_poll_hook(None)
                    if (
                        direct_aborted
                        or _is_task_cancelled(task)
                        or global_abort.is_set()
                    ):
                        _abort_xet()
                    if verify_pool is not None:
                        verify_pool.shutdown(wait=True)
                    for wt in group_wait_threads:
                        wt.join(timeout=10.0)
                    with coord_lock:
                        group_in_flight_bytes.clear()
                    if (
                        direct_aborted
                        or _is_task_cancelled(task)
                        or global_abort.is_set()
                    ):
                        # Reclaim unresumable sparse partial files after Rust writers stop.
                        for item in direct_started_items:
                            if item.index in direct_completed_indices:
                                continue
                            if item.partial.exists() and not item.partial.is_dir():
                                try:
                                    item.partial.unlink(missing_ok=True)
                                except OSError:
                                    pass
                            try:
                                metadata_path(item.partial).unlink(missing_ok=True)
                            except OSError:
                                pass
                    if _is_task_cancelled(task):
                        task.check()

            # 2. Stream path for resumed files (resume_offset > 0) or sessions without
            #    new_file_download_group.
            if stream_rows and not global_abort.is_set():
                stream_keys = {row[0] for row in stream_rows}
                for key in stream_keys:
                    task.check()
                    if global_abort.is_set():
                        return fallback
                    conn_info = conn_by_key[key]
                    refresh_route = key[0]
                    sample_headers = groups[key][0][1].original_headers
                    try:
                        new_grp = xet_session.new_download_stream_group(
                            endpoint=conn_info.endpoint,
                            token=conn_info.access_token,
                            token_expiry_unix_secs=conn_info.expiration_unix_epoch,
                            token_refresh_url=refresh_route,
                            token_refresh_headers=dict(sample_headers),
                            custom_headers=_strip_sensitive_headers(sample_headers),
                        )
                        with active_streams_lock:
                            stream_groups[key] = new_grp
                        if _is_task_cancelled(task) or global_abort.is_set():
                            _abort_xet()
                            task.check()
                            return fallback
                    except Exception as exc:
                        if _is_task_cancelled(task) or type(exc).__name__ == "ColabOneCancelledError":
                            raise
                        task.note(
                            f"Xet 连接组建立失败，自动回退 HTTP 多文件分块下载（{_format_exception_label(exc)}）",
                            "warning",
                        )
                        for k, item, src, _ in list(stream_rows):
                            if k == key:
                                fallback.append((item, src))
                        stream_rows = [row for row in stream_rows if row[0] != key]

            if not stream_rows or global_abort.is_set():
                return fallback

            def _download_one_xet(
                key: tuple[str, str],
                item: ColabOneDownloadItem,
                src: ColabOneResolvedSource,
                resume_offset: int,
            ) -> None:
                task.check()
                if global_abort.is_set():
                    return
                assert src.xet is not None
                grp = stream_groups[key]
                item.partial.parent.mkdir(parents=True, exist_ok=True)
                _mark_downloading(item)
                task.note(
                    f"{file_label} {item.index}/{item.file_count} · {item.display_name} · {item.size / 1024**3:.2f} GiB（Xet）"
                )
                aligned_resume = (
                    (resume_offset // chunk) * chunk
                    if item.size > chunk and resume_offset > 0
                    else resume_offset
                )
                if aligned_resume > item.size:
                    aligned_resume = 0
                initial_completed_chunks = (
                    set(range(aligned_resume // chunk))
                    if item.size > chunk and aligned_resume > 0
                    else set()
                )
                open_flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
                fd: int | None = None
                journal: ColabOneChunkJournal | None = None
                prefix_hasher: ColabOnePrefixHasher | None = None
                stream = None
                inline_hasher = hashlib.sha256() if aligned_resume == 0 else None
                xet_transfer_verified = False
                computed_sha256 = ""
                _sync_xet_connections(1)
                try:
                    if item.size > chunk:
                        journal = ColabOneChunkJournal(
                            metadata_path(item.partial),
                            {"size": item.size, "sha256": item.sha256, "chunk": chunk},
                            initial_completed_chunks,
                            fd=None,
                        )
                    fd = os.open(item.partial, open_flags, 0o666)
                    if aligned_resume == 0:
                        os.ftruncate(fd, 0)
                    else:
                        cur_stat_size = os.fstat(fd).st_size
                        if cur_stat_size > aligned_resume:
                            os.ftruncate(fd, aligned_resume)
                    if journal is not None:
                        journal.set_fd(fd)
                    if aligned_resume > 0:
                        prefix_hasher = ColabOnePrefixHasher(
                            item.partial,
                            item.size,
                            chunk,
                            set(),
                            task,
                            global_abort,
                            initial_prefix_bytes=aligned_resume,
                            byte_mode=True,
                        ).start()

                    file_info = hf_xet_mod.XetFileInfo(src.xet.file_hash, item.size)
                    stream_kwargs: dict[str, Any] = {}
                    if aligned_resume > 0:
                        stream_kwargs["start"] = aligned_resume
                    stream = grp.download_stream(file_info, **stream_kwargs)
                    with active_streams_lock:
                        active_streams.append(stream)

                    written = aligned_resume
                    next_chunk_idx = aligned_resume // chunk if item.size > chunk else 0
                    pwrite_lock = threading.Lock()
                    for data in stream:
                        task.check()
                        if global_abort.is_set():
                            raise RuntimeError("其他文件下载失败，已暂停下载")
                        if not data:
                            continue
                        if written + len(data) > item.size:
                            raise RuntimeError("Xet 返回了超出清单大小的数据")
                        _pwrite_all(fd, data, written, fallback_lock=pwrite_lock)
                        if inline_hasher is not None:
                            inline_hasher.update(data)
                        written += len(data)
                        if prefix_hasher is not None:
                            prefix_hasher.advance_bytes(written)
                        stats.wire(len(data))
                        _update_file_bytes(item, written)
                        if journal is not None:
                            while (
                                next_chunk_idx * chunk + min(chunk, item.size - next_chunk_idx * chunk)
                                <= written
                                and next_chunk_idx * chunk < item.size
                            ):
                                journal.record_written(next_chunk_idx)
                                next_chunk_idx += 1

                    if written != item.size:
                        raise RuntimeError(
                            f"Xet 流传输提前结束（{written}/{item.size} 字节）"
                        )

                    _update_file_bytes(item, item.size, force=True)
                    _mark_verifying(item)
                    # File is complete: fsync data blocks directly and skip redundant
                    # final .ranges.json rewrite right before unlinking it.
                    if journal is not None:
                        journal.set_fd(None)
                    os.fsync(fd)
                    os.close(fd)
                    fd = None

                    computed_sha256 = (
                        inline_hasher.hexdigest()
                        if inline_hasher is not None
                        else prefix_hasher.finish()  # type: ignore[union-attr]
                    )
                    if item.sha256 and computed_sha256.lower() != item.sha256.lower():
                        # Corrupt Xet reconstruction: discard partial and allow HTTP range fallback once.
                        if item.partial.exists() and not item.partial.is_dir():
                            item.partial.unlink(missing_ok=True)
                        metadata_path(item.partial).unlink(missing_ok=True)
                        with coord_lock:
                            file_downloaded[item.index] = 0
                            active_verifying.pop(item.index, None)
                            _sync_transfer_locked(update_message=True)
                        task.note(
                            f"Xet 传输校验不匹配，自动切换 HTTP 分块重新下载：{item.display_name}",
                            "warning",
                        )
                        with fallback_lock:
                            fallback.append((item, src))
                        return

                    xet_transfer_verified = True
                except BaseException as exc:
                    if _is_task_cancelled(task) or type(exc).__name__ == "ColabOneCancelledError":
                        raise
                    xet_auth_cls = getattr(hf_xet_mod, "XetAuthenticationError", None)
                    if xet_auth_cls is not None and isinstance(exc, xet_auth_cls):
                        raise RuntimeError(
                            "模型下载鉴权失败（Xet 认证被拒），请在设置中检查 Hugging Face Token"
                        ) from None
                    if global_abort.is_set():
                        return
                    if prefix_hasher is not None:
                        prefix_hasher.abort()
                    if journal is not None:
                        try:
                            journal.flush(force=True)
                        except OSError:
                            pass
                        journal.set_fd(None)
                    if fd is not None:
                        try:
                            os.fsync(fd)
                        except OSError:
                            pass
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                        fd = None
                    # Refresh tracked downloaded bytes to what was safely persisted on disk.
                    persisted = (
                        cached_bytes(item.partial, item.size, item.sha256, chunk)
                        if item.size > chunk
                        else (
                            item.partial.stat().st_size
                            if item.partial.exists()
                            and item.partial.stat().st_size <= item.size
                            else 0
                        )
                    )
                    with coord_lock:
                        active_downloading.pop(item.index, None)
                        active_verifying.pop(item.index, None)
                        file_downloaded[item.index] = persisted
                        _sync_transfer_locked(update_message=True)
                    task.note(
                        f"Xet 加速传输异常，自动回退 HTTP 多文件分块续传（{_format_exception_label(exc)}）：{item.display_name}",
                        "warning",
                    )
                    with fallback_lock:
                        fallback.append((item, src))
                    return
                finally:
                    _sync_xet_connections(-1)
                    if stream is not None:
                        with active_streams_lock:
                            try:
                                active_streams.remove(stream)
                            except ValueError:
                                pass
                    if prefix_hasher is not None:
                        prefix_hasher.abort()
                    if fd is not None:
                        try:
                            if journal is not None:
                                journal.flush(force=True)
                                journal.set_fd(None)
                            os.fsync(fd)
                        except OSError:
                            pass
                        try:
                            os.close(fd)
                        except OSError:
                            pass

                if xet_transfer_verified:
                    _finalize_verified_file(item, computed_sha256)

            xet_pool = ThreadPoolExecutor(
                max_workers=max(1, min(xet_max_files, len(stream_rows)))
            )
            pending_xet = {
                xet_pool.submit(_download_one_xet, key, item, src, resume_offset)
                for key, item, src, resume_offset in stream_rows
            }
            try:
                while pending_xet:
                    if _is_task_cancelled(task):
                        _abort_xet()
                        for fut in pending_xet:
                            fut.cancel()
                        task.check()
                    if global_abort.is_set():
                        _abort_xet()
                        for fut in pending_xet:
                            fut.cancel()
                        break
                    done_futs, pending_xet = wait(
                        pending_xet, timeout=0.1, return_when=FIRST_COMPLETED
                    )
                    for fut in done_futs:
                        fut.result()
            except BaseException:
                _abort_xet()
                for fut in pending_xet:
                    fut.cancel()
                raise
            finally:
                xet_pool.shutdown(wait=True)
                for grp in stream_groups.values():
                    try:
                        if _is_task_cancelled(task) or global_abort.is_set():
                            grp.abort()
                        else:
                            grp.finish()
                    except Exception:
                        pass
        finally:
            _reset_xet_connections()

        return fallback

    def _run_http_balanced_pool(
        http_pairs: list[tuple[ColabOneDownloadItem, ColabOneResolvedSource]],
        pool_threads: int,
    ) -> None:
        if not http_pairs:
            return
        with coord_lock:
            used_backends.add("http")

        max_window = max(1, min(clamped_max_files, len(http_pairs)))
        pool_lock = threading.RLock()
        local = threading.local()
        sessions: list[requests.Session] = []
        active_states: list[_HttpActiveFile] = []
        opened_states: set[_HttpActiveFile] = set()
        queued_pairs: deque[tuple[ColabOneDownloadItem, ColabOneResolvedSource]] = deque(
            http_pairs
        )

        def _get_thread_session() -> requests.Session:
            if not hasattr(local, "session"):
                local.session = _new_download_session(pool_size=pool_threads)
                with pool_lock:
                    sessions.append(local.session)
            return local.session

        def _abort_all_http() -> None:
            with pool_lock:
                states_copy = list(active_states)
            for st in states_copy:
                st.file_abort.set()
                st.abort_responses(abort_response_fn)

        _register_cancel_cb(_abort_all_http)

        def _close_all_sessions() -> None:
            with pool_lock:
                open_sessions = list(sessions)
                sessions.clear()
            for sess in open_sessions:
                try:
                    sess.close()
                except Exception:
                    pass

        def _check_file(st: _HttpActiveFile) -> None:
            task.check()
            if global_abort.is_set():
                raise RuntimeError("其他文件下载失败，已暂停下载")
            if st.file_abort.is_set():
                if st.range_fallback_triggered:
                    raise ColabOneRangeUnsupportedError(
                        "下载源不支持分段请求，切换为单连接"
                    )
                raise RuntimeError("当前文件下载已中止")

        def _reprobe_direct_url(st: _HttpActiveFile, failed_url: str) -> bool:
            if get is not None or st.source.original_url == failed_url:
                return False
            with st.reprobe_lock:
                # If another concurrent worker already refreshed the signed CDN URL,
                # retry immediately using the updated URL without re-probing.
                if st.source.direct_url != failed_url:
                    return True
                now = time.monotonic()
                if st.reprobe_count >= _MAX_REPROBES_PER_FILE:
                    return False
                if (
                    st.reprobe_count > 0
                    and (now - st.last_reprobe_at) < _REPROBE_COOLDOWN_SECONDS
                ):
                    return False
                st.reprobe_count += 1
                st.last_reprobe_at = now
                refreshed = _probe_download_source(
                    _get_thread_session(),
                    st.source.original_url,
                    st.source.original_headers,
                    allow_xet=False,
                )
                st.source = refreshed
                return True

        def _chunk_worker(st: _HttpActiveFile, chunk_idx: int) -> tuple[_HttpActiveFile, str]:
            item = st.item
            start = chunk_idx * chunk
            end = min((chunk_idx + 1) * chunk, item.size) - 1
            expected = end - start + 1
            for attempt in range(attempts):
                try:
                    _check_file(st)
                except ColabOneRangeUnsupportedError:
                    return st, "range_unsupported"
                with st.lock:
                    st.positions[chunk_idx] = 0
                    cur_file_done = sum(st.positions.values())
                _update_file_bytes(item, cur_file_done)
                fetch = get if get is not None else _get_thread_session().get
                url = st.source.direct_url
                req_headers = dict(
                    st.source.direct_headers,
                    Range=f"bytes={start}-{end}",
                    **{"Accept-Encoding": "identity"},
                )
                with stats.lock:
                    stats.active += 1
                try:
                    with fetch(
                        url,
                        headers=req_headers,
                        stream=True,
                        timeout=(10, 10),
                    ) as response:
                        resp_key = id(response)
                        with st.lock:
                            st.active_responses[resp_key] = response
                        try:
                            _check_file(st)
                            if (
                                response.status_code in (401, 403, 410)
                                and url != st.source.original_url
                                and _reprobe_direct_url(st, url)
                            ):
                                continue
                            response.raise_for_status()
                            if response.status_code == 200:
                                raise ColabOneRangeUnsupportedError(
                                    "下载源不支持分段请求，切换为单连接"
                                )
                            if (
                                response.status_code != 206
                                or response.headers.get("Content-Range", "").strip()
                                != f"bytes {start}-{end}/{item.size}"
                            ):
                                raise RuntimeError("分块范围与清单不一致")
                            written = 0
                            for block in response.iter_content(ITER_CHUNK_BYTES):
                                _check_file(st)
                                if not block:
                                    continue
                                if written + len(block) > expected:
                                    raise RuntimeError("分块返回了超出范围的数据")
                                assert st.write_fd is not None
                                _pwrite_all(
                                    st.write_fd,
                                    block,
                                    start + written,
                                    fallback_lock=st.pwrite_fallback_lock,
                                )
                                written += len(block)
                                stats.wire(len(block))
                                with st.lock:
                                    st.positions[chunk_idx] = written
                                    cur_file_done = sum(st.positions.values())
                                _update_file_bytes(item, cur_file_done)
                            if written != expected:
                                raise RuntimeError("分块传输未完成")
                            with st.lock:
                                cur_file_done = sum(st.positions.values())
                            _update_file_bytes(item, cur_file_done, force=True)
                        finally:
                            with st.lock:
                                st.active_responses.pop(resp_key, None)
                    if st.journal is not None:
                        st.journal.record_written(chunk_idx)
                    if st.prefix_hasher is not None:
                        st.prefix_hasher.mark_ready(chunk_idx)
                    return st, "ok"
                except ColabOneRangeUnsupportedError:
                    return st, "range_unsupported"
                except requests.HTTPError as exc:
                    if st.range_fallback_triggered:
                        return st, "range_unsupported"
                    _check_file(st)
                    response_obj = getattr(exc, "response", None)
                    status_code = getattr(response_obj, "status_code", None)
                    if (
                        status_code in (401, 403, 410)
                        and url != st.source.original_url
                        and _reprobe_direct_url(st, url)
                    ):
                        continue
                    if status_code in (401, 403):
                        raise RuntimeError(
                            f"模型下载鉴权失败（HTTP {status_code}），请在设置中配置有效的 Hugging Face Token"
                        ) from None
                    if (
                        status_code in (404, 410)
                        or (
                            status_code is not None
                            and 400 <= status_code < 500
                            and status_code not in (408, 429)
                        )
                        or attempt + 1 >= attempts
                    ):
                        raise RuntimeError(
                            f"分块 {chunk_idx + 1}/{len(st.lengths)} 下载失败（HTTP {status_code or type(exc).__name__}），已保留完成的分块，可重试续传"
                        ) from None
                    if status_code == 429:
                        retry_after = parse_retry_after(
                            response_obj, retry_delay * (2**attempt)
                        )
                        jitter = random.uniform(0.0, min(1.0, retry_after * 0.25))
                        delay = retry_after + jitter
                    else:
                        delay = retry_delay * (2**attempt)
                    task.note(
                        f"分块 {chunk_idx + 1}/{len(st.lengths)} 重试 {attempt + 1}/{attempts - 1}（HTTP {status_code or type(exc).__name__}）",
                        "warning",
                    )
                    wait_until = time.monotonic() + delay
                    while time.monotonic() < wait_until:
                        if st.range_fallback_triggered:
                            return st, "range_unsupported"
                        _check_file(st)
                        if task.cancel.wait(
                            min(0.1, max(0.0, wait_until - time.monotonic()))
                        ):
                            task.check()
                except Exception as exc:
                    if st.range_fallback_triggered:
                        return st, "range_unsupported"
                    _check_file(st)
                    if attempt + 1 >= attempts:
                        raise RuntimeError(
                            f"分块 {chunk_idx + 1}/{len(st.lengths)} 下载失败（{type(exc).__name__}），已保留完成的分块，可重试续传"
                        ) from None
                    task.note(
                        f"分块 {chunk_idx + 1}/{len(st.lengths)} 重试 {attempt + 1}/{attempts - 1}（{type(exc).__name__}）",
                        "warning",
                    )
                    wait_until = time.monotonic() + retry_delay * (2**attempt)
                    while time.monotonic() < wait_until:
                        if st.range_fallback_triggered:
                            return st, "range_unsupported"
                        _check_file(st)
                        if task.cancel.wait(
                            min(0.1, max(0.0, wait_until - time.monotonic()))
                        ):
                            task.check()
                finally:
                    with stats.lock:
                        stats.active -= 1
            return st, "ok"

        def _single_worker(st: _HttpActiveFile) -> tuple[_HttpActiveFile, str]:
            item = st.item

            def _reg(key: int, resp: object) -> None:
                with st.lock:
                    st.active_responses[key] = resp

            def _unreg(key: int) -> None:
                with st.lock:
                    st.active_responses.pop(key, None)

            def _on_prog(val: int) -> None:
                _update_file_bytes(item, val)

            def _on_reset(lost_bytes: int) -> None:
                with stats.lock:
                    stats.resumed = max(0, stats.resumed - lost_bytes)

            def _reprobe_single(failed_url: str) -> tuple[str, dict[str, str]] | None:
                if _reprobe_direct_url(st, failed_url):
                    return st.source.direct_url, dict(st.source.direct_headers)
                return None

            digest = _download_single_stream(
                st.source.direct_url,
                st.source.direct_headers,
                item.partial,
                item.size,
                task,
                get=get,
                session_getter=_get_thread_session,
                on_progress=_on_prog,
                on_reset_resumed=_on_reset,
                register_response=_reg,
                unregister_response=_unreg,
                reprobe_fn=_reprobe_single,
                abort_event=global_abort,
                attempts=max(3, attempts),
                retry_delay=min(retry_delay, 1.0),
            )
            st.single_digest = digest
            return st, "ok"

        def _finalize_http_file(st: _HttpActiveFile) -> None:
            item = st.item
            _mark_verifying(item)
            task.note(
                f"{file_label} {item.index}/{item.file_count} 传输完成，正在校验 SHA-256"
            )
            try:
                if st.is_single:
                    computed = (
                        st.single_digest
                        if st.single_digest is not None
                        else _sha256_file_range(item.partial, item.size, task).hexdigest()
                    )
                else:
                    assert st.prefix_hasher is not None
                    # Wait for streaming prefix hasher (98%+ already done from hot page cache).
                    computed = st.prefix_hasher.finish()
                    # File is complete: fsync data blocks directly and skip redundant
                    # final .ranges.json rewrite right before unlinking it.
                    st.close_io(flush_journal=False, fsync_data=True, abort_hasher=False)
                _finalize_verified_file(item, computed)
            except BaseException:
                st.close_io(flush_journal=False, fsync_data=False, abort_hasher=True)
                raise
            finally:
                with pool_lock:
                    opened_states.discard(st)

        net_executor = ThreadPoolExecutor(max_workers=pool_threads)
        fin_executor = ThreadPoolExecutor(max_workers=max(2, max_window))
        net_futures: dict[Any, _HttpActiveFile] = {}
        fin_futures: set[Any] = set()

        def _open_next_file() -> bool:
            if not queued_pairs or global_abort.is_set():
                return False
            item, src = queued_pairs.popleft()
            is_single = item.size <= chunk
            st = _HttpActiveFile(
                item,
                src,
                chunk=chunk,
                task=task,
                abort_event=global_abort,
                is_single=is_single,
            )
            _mark_downloading(item)
            task.note(
                f"{file_label} {item.index}/{item.file_count} · {item.display_name} · {item.size / 1024**3:.2f} GiB"
            )
            if not is_single:
                task.note(
                    f"分块下载：{len(st.lengths)} 块，每块最多 {chunk // 1024**2} MiB，并发上限 {pool_threads}；复用 {st.initial_resumed / 1024**2:.1f} MiB"
                )
            with pool_lock:
                opened_states.add(st)
                active_states.append(st)
            if not is_single and not st.pending_chunks:
                st.finalizing = True
                with pool_lock:
                    active_states.remove(st)
                fin_futures.add(fin_executor.submit(_finalize_http_file, st))
            return True

        def _fill_and_dispatch() -> None:
            while len(active_states) < max_window and queued_pairs and not global_abort.is_set():
                _open_next_file()
            while len(net_futures) < pool_threads and not global_abort.is_set():
                with pool_lock:
                    candidates = [st for st in active_states if st.has_dispatchable_work()]
                if not candidates:
                    # Active files are only draining tail chunks; admit one more file to keep pool 100% saturated.
                    if queued_pairs and len(active_states) < max_window + 1:
                        if _open_next_file():
                            continue
                    break
                # Balanced multi-file scheduling: always dispatch next chunk from the active
                # file with the fewest in-flight connections (tie-breaking by manifest order).
                chosen = min(
                    candidates,
                    key=lambda st: (st.in_flight, st.item.index),
                )
                with chosen.lock:
                    if chosen.is_single:
                        if chosen.single_dispatched:
                            continue
                        chosen.single_dispatched = True
                        chosen.in_flight += 1
                        fut = net_executor.submit(_single_worker, chosen)
                    else:
                        if not chosen.pending_chunks:
                            continue
                        chunk_idx = chosen.pending_chunks.popleft()
                        chosen.in_flight += 1
                        fut = net_executor.submit(_chunk_worker, chosen, chunk_idx)
                net_futures[fut] = chosen

        try:
            _fill_and_dispatch()
            while net_futures or fin_futures or queued_pairs or active_states:
                if _is_task_cancelled(task):
                    global_abort.set()
                    _abort_all_http()
                    for fut in list(net_futures) + list(fin_futures):
                        fut.cancel()
                    task.check()
                all_pending = set(net_futures.keys()) | fin_futures
                if not all_pending:
                    _fill_and_dispatch()
                    if not net_futures and not fin_futures:
                        break
                    continue
                done_futs, _ = wait(
                    all_pending, timeout=0.1, return_when=FIRST_COMPLETED
                )
                if _is_task_cancelled(task):
                    global_abort.set()
                    _abort_all_http()
                    for fut in list(net_futures) + list(fin_futures):
                        fut.cancel()
                    task.check()
                for fut in done_futs:
                    if fut in fin_futures:
                        fin_futures.discard(fut)
                        fut.result()
                        continue
                    st = net_futures.pop(fut, None)
                    if st is None:
                        continue
                    try:
                        _, status_tag = fut.result()
                    except BaseException:
                        with st.lock:
                            st.in_flight = max(0, st.in_flight - 1)
                        raise
                    with st.lock:
                        st.in_flight = max(0, st.in_flight - 1)
                        if status_tag == "range_unsupported" and not st.range_fallback_triggered:
                            st.range_fallback_triggered = True
                            st.file_abort.set()
                            st.pending_chunks.clear()
                            st.abort_responses(abort_response_fn)
                        ready_for_fallback = (
                            st.range_fallback_triggered and st.in_flight == 0
                        )
                        ready_for_finalize = (
                            not st.range_fallback_triggered
                            and not st.finalizing
                            and not st.pending_chunks
                            and st.in_flight == 0
                            and (not st.is_single or st.single_dispatched)
                        )
                    if ready_for_fallback:
                        with pool_lock:
                            if st in active_states:
                                active_states.remove(st)
                            opened_states.discard(st)
                        st.close_io(flush_journal=False, fsync_data=False, abort_hasher=True)
                        st.item.partial.unlink(missing_ok=True)
                        metadata_path(st.item.partial).unlink(missing_ok=True)
                        with stats.lock:
                            stats.resumed = max(0, stats.resumed - st.initial_resumed)
                        _update_file_bytes(st.item, 0)
                        task.note("下载源忽略范围请求，自动切换为单连接下载", "warning")
                        single_st = _HttpActiveFile(
                            st.item,
                            st.source,
                            chunk=chunk,
                            task=task,
                            abort_event=global_abort,
                            is_single=True,
                        )
                        with pool_lock:
                            opened_states.add(single_st)
                            active_states.append(single_st)
                    elif ready_for_finalize:
                        st.finalizing = True
                        with pool_lock:
                            if st in active_states:
                                active_states.remove(st)
                        fin_futures.add(fin_executor.submit(_finalize_http_file, st))
                _fill_and_dispatch()
        except BaseException:
            global_abort.set()
            _abort_all_http()
            for fut in list(net_futures) + list(fin_futures):
                fut.cancel()
            raise
        finally:
            _abort_all_http()
            net_executor.shutdown(wait=True)
            fin_executor.shutdown(wait=True)
            with pool_lock:
                remaining_states = list(opened_states | set(active_states))
                active_states.clear()
                opened_states.clear()
            for st in remaining_states:
                st.close_io(flush_journal=True, abort_hasher=True)
            _close_all_sessions()

    try:
        resume_info = _prepare_initial_resume()
        xet_allowed = bool(enable_xet and get is None and is_xet_available())

        # Resolve CDN direct URLs & detect Xet headers concurrently when using real HTTP sessions.
        sources_by_idx: dict[int, ColabOneResolvedSource] = {}
        if get is None:
            probe_lock = threading.Lock()
            probe_local = threading.local()
            probe_sessions: list[requests.Session] = []
            probe_responses: dict[int, object] = {}

            def _get_probe_session() -> requests.Session:
                if not hasattr(probe_local, "session"):
                    probe_local.session = _new_download_session(pool_size=4)
                    with probe_lock:
                        probe_sessions.append(probe_local.session)
                return probe_local.session

            def _reg_probe(key: int, resp: object) -> None:
                with probe_lock:
                    probe_responses[key] = resp

            def _unreg_probe(key: int) -> None:
                with probe_lock:
                    probe_responses.pop(key, None)

            def _abort_probes() -> None:
                with probe_lock:
                    resps = list(probe_responses.values())
                ab = abort_response_fn if abort_response_fn is not None else _abort_response
                for resp in resps:
                    try:
                        ab(resp)
                    except Exception:
                        pass
                    close_fn = getattr(resp, "close", None)
                    if callable(close_fn):
                        try:
                            close_fn()
                        except Exception:
                            pass

            _register_cancel_cb(_abort_probes)

            def _probe_one(it: ColabOneDownloadItem) -> tuple[int, ColabOneResolvedSource]:
                task.check()
                return (
                    it.index,
                    _probe_download_source(
                        _get_probe_session(),
                        it.url,
                        it.headers,
                        allow_xet=xet_allowed,
                        register_response=_reg_probe,
                        unregister_response=_unreg_probe,
                    ),
                )

            probe_pool = ThreadPoolExecutor(max_workers=min(8, len(items)))
            pending_probes = {probe_pool.submit(_probe_one, it) for it in items}
            try:
                while pending_probes:
                    if _is_task_cancelled(task):
                        _abort_probes()
                        for fut in pending_probes:
                            fut.cancel()
                        task.check()
                    done_probes, pending_probes = wait(
                        pending_probes, timeout=0.1, return_when=FIRST_COMPLETED
                    )
                    if _is_task_cancelled(task):
                        _abort_probes()
                        for fut in pending_probes:
                            fut.cancel()
                        task.check()
                    for fut in done_probes:
                        idx, resolved = fut.result()
                        sources_by_idx[idx] = resolved
            except BaseException:
                _abort_probes()
                for fut in pending_probes:
                    fut.cancel()
                raise
            finally:
                probe_pool.shutdown(wait=True)
                with probe_lock:
                    sess_copy = list(probe_sessions)
                    probe_sessions.clear()
                for sess in sess_copy:
                    try:
                        sess.close()
                    except Exception:
                        pass
        else:
            for it in items:
                sources_by_idx[it.index] = ColabOneResolvedSource(
                    original_url=it.url,
                    original_headers=dict(it.headers),
                    direct_url=it.url,
                    direct_headers=dict(it.headers),
                    xet=None,
                )

        xet_queue: list[tuple[ColabOneDownloadItem, ColabOneResolvedSource, int]] = []
        http_queue: list[tuple[ColabOneDownloadItem, ColabOneResolvedSource]] = []
        cached_only: list[ColabOneDownloadItem] = []

        for it in items:
            src = sources_by_idx[it.index]
            xet_ok, prefix_offset = resume_info[it.index]
            if file_downloaded.get(it.index, 0) >= it.size and it.partial.exists():
                cached_only.append(it)
            elif xet_allowed and xet_ok and src.xet is not None:
                xet_queue.append((it, src, prefix_offset))
            else:
                http_queue.append((it, src))

        # Verify any 100%-cached partial files asynchronously alongside active downloads.
        cached_verify_errors: list[BaseException] = []
        cached_redownload: list[tuple[ColabOneDownloadItem, ColabOneResolvedSource]] = []
        cached_verify_thread: threading.Thread | None = None
        if cached_only:
            def _verify_cached_partials():
                try:
                    for it in cached_only:
                        task.check()
                        if global_abort.is_set():
                            return
                        _mark_verifying(it)
                        task.note(
                            f"{file_label} {it.index}/{it.file_count} 本地缓存分块已完整，正在校验 SHA-256"
                        )
                        computed = _sha256_file_range(
                            it.partial, it.size, task, abort_event=global_abort
                        ).hexdigest()
                        if global_abort.is_set():
                            return
                        if it.sha256 and computed.lower() != it.sha256.lower():
                            it.partial.unlink(missing_ok=True)
                            metadata_path(it.partial).unlink(missing_ok=True)
                            with coord_lock:
                                file_downloaded[it.index] = 0
                                active_verifying.pop(it.index, None)
                                _sync_transfer_locked(update_message=True)
                            with stats.lock:
                                stats.resumed = max(0, stats.resumed - it.size)
                            cached_redownload.append((it, sources_by_idx[it.index]))
                            task.note(
                                f"{file_label} {it.index}/{it.file_count} 缓存分块校验失败，重新下载：{it.display_name}",
                                "warning",
                            )
                            continue
                        _finalize_verified_file(it, computed)
                except BaseException as exc:
                    cached_verify_errors.append(exc)

            if xet_queue or http_queue:
                cached_verify_thread = threading.Thread(
                    target=_verify_cached_partials, daemon=True
                )
                cached_verify_thread.start()
            else:
                _verify_cached_partials()
                if cached_verify_errors:
                    raise cached_verify_errors[0]
                if cached_redownload:
                    http_queue.extend(cached_redownload)
                    cached_redownload.clear()

        try:
            if xet_queue and http_queue:
                # Mixed Xet + non-Xet files: run both in parallel under the total thread budget!
                http_budget = max(1, min(4, clamped_threads // 4, len(http_queue)))
                xet_budget = max(4, clamped_threads - http_budget)
                initial_http = list(http_queue)
                http_queue.clear()
                http_errors: list[BaseException] = []

                def _bg_http():
                    try:
                        _run_http_balanced_pool(initial_http, http_budget)
                    except BaseException as exc:
                        http_errors.append(exc)
                        global_abort.set()
                        _run_cancel_cbs()

                bg_thread = threading.Thread(target=_bg_http, daemon=True)
                bg_thread.start()
                try:
                    fallback_items = _run_xet_batch(xet_queue, xet_budget)
                except BaseException:
                    global_abort.set()
                    _run_cancel_cbs()
                    raise
                finally:
                    bg_thread.join()
                if http_errors:
                    raise http_errors[0]
                if fallback_items:
                    http_queue.extend(fallback_items)
            elif xet_queue:
                fallback_items = _run_xet_batch(xet_queue, clamped_threads)
                if fallback_items:
                    http_queue.extend(fallback_items)

            if cached_verify_thread is not None:
                cached_verify_thread.join()
                cached_verify_thread = None
                if cached_verify_errors:
                    raise cached_verify_errors[0]
                if cached_redownload:
                    http_queue.extend(cached_redownload)
                    cached_redownload.clear()

            if http_queue:
                _run_http_balanced_pool(http_queue, clamped_threads)
        except BaseException:
            global_abort.set()
            _run_cancel_cbs()
            raise
        finally:
            if cached_verify_thread is not None:
                global_abort.set()
                cached_verify_thread.join(timeout=10.0)
    finally:
        _restore_task_cancel_hook(task, _run_cancel_cbs, prev_cancel_hook)
