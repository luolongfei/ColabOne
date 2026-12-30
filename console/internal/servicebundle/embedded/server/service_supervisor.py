"""Run in a dedicated Jupyter kernel while the real ColabOne service lives.

This never launches inference, rewrites budgets, or allocates/releases a VM.
The independent release guard remains authoritative even if this kernel dies.
"""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import time
import urllib.request


def _emit(event: str, **fields):
    # Values are controlled lifecycle fields, never response bodies or secrets.
    try:
        print("COLABONE_SERVICE=" + json.dumps({"event": event, **fields}), flush=True)
    except OSError:
        pass


class _ServiceIdentityChangedError(ValueError):
    """Raised only when runtime_id genuinely changes on disk or health response."""


def _health(config_path: Path, expected_id: str):
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError("service_config_invalid_json") from exc
    if not isinstance(config, dict) or config.get("runtime_id") != expected_id:
        raise _ServiceIdentityChangedError("service_identity_changed")
    req = urllib.request.Request(
        "http://127.0.0.1:7860/api/v1/service-health",
        headers={"Authorization": "Bearer " + config["token"]},
    )
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=3) as response:
        raw = response.read(4097)
    if len(raw) > 4096:
        raise RuntimeError("service_health_too_large")
    try:
        health = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("service_health_invalid_json") from exc
    if not isinstance(health, dict):
        raise RuntimeError("service_health_invalid_payload")
    if health.get("runtime_id") != expected_id:
        raise _ServiceIdentityChangedError("service_identity_changed")
    if (
        not isinstance(health.get("pid"), int)
        or isinstance(health.get("pid"), bool)
        or health["pid"] <= 0
    ):
        raise RuntimeError("service_health_invalid_pid")
    return health


def supervise_colabone_service(
    expected_id: str,
    kernel_id: str,
    session_id: str,
    *,
    config_path: Path = Path("/content/colabone-boot.json"),
    lock_path: Path = Path("/content/colabone-service-supervisor.lock"),
    interval: float = 5,
    recovery_seconds: float = 90,
):
    """Wait for authenticated service health until stop or bounded recovery fails.

    The process lock prevents duplicate supervisors after uncertain delivery or
    concurrent desktop reconnects. Its contents are only an owner hint while
    the lock is held; a stale file never counts as a running service.
    """
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "r+", encoding="utf-8") as lock:
        os.fchmod(lock.fileno(), 0o600)
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            try:
                owner = json.loads(lock.read(4096))
            except (ValueError, OSError):
                owner = {}
            if owner.get("runtime_id") == expected_id:
                _emit("owner", kernel_id=owner.get("kernel_id"), session_id=owner.get("session_id"))
            else:
                _emit("owner_unknown")
            return

        try:
            health = _health(config_path, expected_id)
            if health.get("stopping") or health.get("releasing"):
                _emit("stopped")
                return
            lock.seek(0)
            lock.truncate()
            json.dump({"runtime_id": expected_id, "kernel_id": kernel_id, "session_id": session_id}, lock)
            lock.flush()
            _emit("ready", pid=health["pid"])
            last_ok = time.monotonic()
            failed = False
            while True:
                time.sleep(interval)
                try:
                    health = _health(config_path, expected_id)
                except json.JSONDecodeError as exc:
                    if not failed:
                        _emit("health_unavailable", error_type=type(exc).__name__)
                        failed = True
                    if time.monotonic() - last_ok >= recovery_seconds:
                        _emit("service_lost")
                        return
                    continue
                except (_ServiceIdentityChangedError, ValueError):
                    # An identity change is never a reason to supervise another
                    # service under the previous endpoint's ownership.
                    _emit("identity_changed")
                    return
                except Exception as exc:
                    if not failed:
                        _emit("health_unavailable", error_type=type(exc).__name__)
                        failed = True
                    if time.monotonic() - last_ok >= recovery_seconds:
                        _emit("service_lost")
                        return
                    continue
                if health.get("stopping") or health.get("releasing"):
                    _emit("stopped")
                    return
                if failed:
                    _emit("recovered", pid=health["pid"])
                failed = False
                last_ok = time.monotonic()
        finally:
            lock.seek(0)
            lock.truncate()
            lock.flush()
            # Closing the descriptor releases the lock; never unlink the inode.
