import ast
import json
import time
import urllib.request
from pathlib import Path
from unittest.mock import Mock

import requests


def test_deadline_release_records_reason_without_idle_claim(runtime, capsys):
    runtime.release_mode = "cu_limit"
    runtime.idle_minutes = 0
    runtime.deadline = 2500
    assert not runtime.claim_auto_release(2499)
    assert runtime.claim_auto_release(2500)
    assert runtime.release_reason == "deadline"
    assert runtime.release_triggered_at == 2500
    records = [json.loads(line.split("=", 1)[1]) for line in capsys.readouterr().out.splitlines() if line.startswith("COLABONE_RELEASE=")]
    assert records[-1]["reason"] == "deadline"
    assert records[-1]["deadline"] == 2500
    assert records[-1]["idle_minutes"] == 0


def test_unassign_audit_does_not_log_request_secrets(runtime, monkeypatch, capsys):
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "private-runtime.invalid")
    runtime._http_session = lambda: Mock(post=Mock(side_effect=requests.RequestException("Bearer private-token")))
    monkeypatch.setattr(time, "sleep", lambda _: None)
    assert not runtime._trigger_remote_unassign()
    output = capsys.readouterr().out
    assert output.count('"event":"unassign_attempt"') == 3
    assert output.count('"event":"unassign_failed"') == 3
    assert "private-token" not in output
    assert "private-runtime" not in output


def test_independent_guard_audits_actual_deadline_and_unassign(tmp_path, monkeypatch, capsys):
    source = Path(__file__).resolve().parents[1] / "server" / "vm_boot.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    assignment = next(node for node in ast.walk(tree) if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "guard" for target in node.targets))
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"deadline": 2500, "token": "private-token"}), encoding="utf-8")
    guard = eval(compile(ast.Expression(assignment.value), str(source), "eval"), {"config_path": cfg_path, "config": {"deadline": 2400}, "addr": "private-runtime.invalid"})
    opener = Mock()
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: opener)
    monkeypatch.setattr(time, "time", lambda: 2541)
    exec(compile(guard, "colabone-release-guard", "exec"), {})
    output = capsys.readouterr().out
    assert '"event": "guard_triggered"' in output
    assert '"deadline": 2500' in output
    assert '"event": "guard_unassign_succeeded"' in output
    assert "private-token" not in output
    assert "private-runtime" not in output
    opener.open.assert_called_once()
