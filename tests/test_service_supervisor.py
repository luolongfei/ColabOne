import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest
fcntl = pytest.importorskip("fcntl", reason="Colab service supervision runs on Linux")
from fastapi.testclient import TestClient

from server.app import create_colabone_app
from server import service_supervisor as supervisor


def test_service_health_is_authenticated_and_independent_of_status(runtime, monkeypatch):
    token = "test-service-token-123456789"
    app = create_colabone_app(runtime, token)
    monkeypatch.setattr(runtime, "status", Mock(side_effect=AssertionError("heavy status must not run")))
    client = TestClient(app)
    assert client.get("/api/v1/service-health").status_code == 401
    response = client.get("/api/v1/service-health", headers={"Authorization": "Bearer " + token})
    assert response.status_code == 200
    assert response.json() == {"runtime_id": runtime.runtime_id, "pid": os.getpid(), "stopping": False, "releasing": False}
    runtime.quiescing = True
    assert client.get("/api/v1/service-health", headers={"Authorization": "Bearer " + token}).json()["releasing"]


def test_service_health_does_not_wait_for_saturated_sync_workers(runtime):
    import anyio
    import httpx

    token = "test-service-token-123456789"
    app = create_colabone_app(runtime, token)

    async def check():
        limiter = anyio.to_thread.current_default_thread_limiter()
        previous = limiter.total_tokens
        limiter.total_tokens = 1
        try:
            async with limiter:
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
                    with anyio.fail_after(1):
                        response = await client.get("/api/v1/service-health", headers={"Authorization": "Bearer " + token})
                    assert response.status_code == 200
                    assert response.json()["runtime_id"] == runtime.runtime_id
        finally:
            limiter.total_tokens = previous

    anyio.run(check)


def test_supervisor_waits_for_real_health_recovers_upgrade_then_stops(tmp_path, monkeypatch, capsys):
    lock = tmp_path / "supervisor.lock"
    # A stale state file must not be treated as a live supervisor.
    lock.write_text('{"runtime_id":"old","kernel_id":"old"}')
    health = Mock(side_effect=[
        {"pid": 1}, OSError("secret-url-and-token"), {"pid": 2}, {"pid": 2, "stopping": True}
    ])
    monkeypatch.setattr(supervisor, "_health", health)
    monkeypatch.setattr(supervisor.time, "sleep", lambda _: None)
    supervisor.supervise_colabone_service("ep", "service-kid", "service-sid", lock_path=lock)
    events = capsys.readouterr().out
    assert '"event": "ready"' in events
    assert '"event": "health_unavailable"' in events
    assert '"event": "recovered"' in events
    assert '"event": "stopped"' in events
    assert "secret" not in events
    assert health.call_count == 4
    assert lock.read_text() == ""


def test_supervisor_duplicate_recovers_owner_without_starting_work(tmp_path, monkeypatch, capsys):
    path = tmp_path / "supervisor.lock"
    owner = {"runtime_id": "ep", "kernel_id": "existing-kid", "session_id": "existing-sid"}
    path.write_text(json.dumps(owner))
    health = Mock(side_effect=AssertionError("duplicate must not inspect/start service"))
    monkeypatch.setattr(supervisor, "_health", health)
    with path.open("r+") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        supervisor.supervise_colabone_service("ep", "new-kid", "new-sid", lock_path=path)
        assert json.loads(path.read_text()) == owner
    assert '"event": "owner"' in capsys.readouterr().out
    health.assert_not_called()


def test_supervisor_unavailable_service_has_bounded_recovery(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(supervisor, "_health", Mock(side_effect=[{"pid": 1}, OSError("private")]))
    monkeypatch.setattr(supervisor.time, "sleep", lambda _: None)
    monkeypatch.setattr(supervisor.time, "monotonic", Mock(side_effect=[0, 100]))
    supervisor.supervise_colabone_service("ep", "kid", "sid", lock_path=tmp_path / "lock")
    events = capsys.readouterr().out
    assert '"event": "service_lost"' in events
    assert "private" not in events


def test_supervisor_identity_change_ends_execution(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(supervisor, "_health", Mock(side_effect=[{"pid": 1}, ValueError("private")]))
    monkeypatch.setattr(supervisor.time, "sleep", lambda _: None)
    supervisor.supervise_colabone_service("ep", "kid", "sid", lock_path=tmp_path / "lock")
    assert '"event": "identity_changed"' in capsys.readouterr().out


def test_health_checks_identity_and_does_not_change_budget(tmp_path, monkeypatch):
    config = tmp_path / "config.json"
    raw = json.dumps({"runtime_id": "ep", "token": "secret-token", "deadline": 12345})
    config.write_text(raw)
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.read.return_value = b'{"runtime_id":"ep","pid":123}'
    opener = Mock()
    opener.open.return_value = response
    monkeypatch.setattr(supervisor.urllib.request, "build_opener", lambda *_: opener)
    assert supervisor._health(config, "ep")["pid"] == 123
    req = opener.open.call_args.args[0]
    assert req.full_url == "http://127.0.0.1:7860/api/v1/service-health"
    assert req.get_header("Authorization") == "Bearer secret-token"
    assert config.read_text() == raw
    response.read.return_value = b'{"runtime_id":"different","pid":123}'
    with pytest.raises(ValueError):
        supervisor._health(config, "ep")


def test_supervisor_treats_truncated_json_oversized_and_invalid_pid_as_transient_unavailable(
    tmp_path, monkeypatch, capsys
):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"runtime_id": "ep", "token": "secret-token"}), encoding="utf-8")

    # 1. _health raises RuntimeError (not ValueError) for truncated JSON, oversized payload, and bad pid.
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    opener = Mock()
    opener.open.return_value = response
    monkeypatch.setattr(supervisor.urllib.request, "build_opener", lambda *_: opener)

    for bad_body in (
        b'{"runtime_id":"ep"',
        b"x" * 4097,
        b'{"runtime_id":"ep","pid":0}',
        b'{"runtime_id":"ep","pid":true}',
    ):
        response.read.return_value = bad_body
        with pytest.raises(RuntimeError):
            supervisor._health(config, "ep")

    # 2. Supervisor recovers across truncated JSON / JSONDecodeError instead of permanent identity_changed.
    payloads = iter(
        [
            b'{"runtime_id":"ep","pid":101}',
            b'{"runtime_id":"ep"',  # truncated response during hot-update restart
            b'{"runtime_id":"ep","pid":102}',
            b'{"runtime_id":"ep","pid":102,"stopping":true}',
        ]
    )
    response.read.side_effect = lambda _n=4097: next(payloads)
    monkeypatch.setattr(supervisor.time, "sleep", lambda _: None)
    supervisor.supervise_colabone_service(
        "ep", "kid", "sid", config_path=config, lock_path=tmp_path / "lock"
    )
    events = capsys.readouterr().out
    assert '"event": "ready"' in events
    assert '"event": "health_unavailable"' in events
    assert '"event": "recovered"' in events
    assert '"event": "stopped"' in events
    assert '"event": "identity_changed"' not in events

    # 3. Direct json.JSONDecodeError from _health also enters health_unavailable recovery.
    monkeypatch.setattr(
        supervisor,
        "_health",
        Mock(
            side_effect=[
                {"pid": 1},
                json.JSONDecodeError("Expecting value", "", 0),
                {"pid": 2, "stopping": True},
            ]
        ),
    )
    supervisor.supervise_colabone_service(
        "ep", "kid2", "sid2", config_path=config, lock_path=tmp_path / "lock2"
    )
    events2 = capsys.readouterr().out
    assert '"event": "health_unavailable"' in events2
    assert '"event": "stopped"' in events2
    assert '"event": "identity_changed"' not in events2
