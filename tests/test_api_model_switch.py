import threading
from unittest.mock import Mock

import pytest

from conftest import wait_task
from server.runtime import ColabOneConflictError


@pytest.mark.parametrize("kind", ["public_chat", "public_responses", "public_compact"])
@pytest.mark.parametrize("action", ["load", "download_load", "download"])
def test_model_switch_reserves_gpu_until_current_api_finishes(runtime, spec, monkeypatch, kind, action):
    finished = threading.Event()
    runtime.loaded = spec.id
    runtime.active_options = {"context_length": 8192, "temperature": 0.7}
    monkeypatch.setattr(runtime, "installed", lambda model: action != "download")
    load = Mock()
    download = Mock()
    monkeypatch.setattr(runtime, "_load", load)
    monkeypatch.setattr(runtime, "_download", download)
    current = runtime.submit(kind, spec.id, lambda task: finished.wait(5))
    options = {"context_length": 32768, "temperature": 0.3}
    try:
        if action == "load":
            result = runtime.load(spec.id, options)
        else:
            result = runtime.download(spec.id, load=action == "download_load", options=options)
        assert result["state"] == "running"
        assert "API" in result["message"]
        load.assert_not_called()
        download.assert_not_called()
        assert runtime.active_options["context_length"] == 8192
        with pytest.raises(ColabOneConflictError):
            runtime.submit("public_chat", spec.id, lambda task: None)
        with pytest.raises(ColabOneConflictError):
            runtime.load(spec.id, options)
    finally:
        finished.set()
    assert wait_task(runtime, current).state == "completed"
    assert wait_task(runtime, result).state == "completed"
    if action != "download":
        load.assert_called_once()
        applied = load.call_args.args[1]
        assert applied.context_length == 32768
        assert applied.temperature == 0.3
    else:
        download.assert_called_once()


def test_cancel_waiting_switch_preserves_current_model(runtime, spec, monkeypatch):
    finished = threading.Event()
    load = Mock()
    monkeypatch.setattr(runtime, "installed", lambda model: True)
    monkeypatch.setattr(runtime, "_load", load)
    runtime.loaded = spec.id
    current = runtime.submit("public_responses", spec.id, lambda task: finished.wait(5))
    try:
        result = runtime.load(spec.id, {"context_length": 16384})
        runtime.cancel_task(result["id"])
        assert wait_task(runtime, result).state == "cancelled"
        load.assert_not_called()
        assert runtime.loaded == spec.id
        assert runtime.tasks[current["id"]].state == "running"
    finally:
        finished.set()
    wait_task(runtime, current)


def test_model_switch_keeps_non_api_gpu_work_exclusive(runtime, spec, monkeypatch):
    finished = threading.Event()
    monkeypatch.setattr(runtime, "installed", lambda model: True)
    current = runtime.submit("comfyui_run", "", lambda task: finished.wait(5))
    try:
        with pytest.raises(ColabOneConflictError):
            runtime.load(spec.id, {"context_length": 16384})
    finally:
        finished.set()
    wait_task(runtime, current)
