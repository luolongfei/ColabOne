"""Offline regression coverage for pre-registered share model-generation tasks."""

import threading
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from server.app import ColabOneFashionModelGenRequest
from server.runtime import ColabOneCancelledError, ColabOneConflictError, ColabOneTask


@pytest.mark.parametrize("task_id", ["", "A" * 32, "a" * 31, "../task", 42])
def test_share_model_generation_rejects_invalid_task_identity(runtime, monkeypatch, task_id):
    execute = Mock()
    monkeypatch.setattr(runtime.comfy.fashion_model_gen, "generate", execute)
    with pytest.raises(ValidationError):
        ColabOneFashionModelGenRequest(prompt="model", task_id=task_id)
    with pytest.raises(ValueError, match="任务编号"):
        runtime.run_fashion_model_generation({"prompt": "model", "task_id": task_id})
    execute.assert_not_called()
    assert not runtime.tasks


def test_share_model_generation_uses_registered_identity_and_can_be_cancelled(runtime, monkeypatch):
    task_id = "a1" * 16
    entered = threading.Event()
    errors = []

    def generate(payload, *, task):
        assert task.id == task_id
        assert runtime.tasks[task_id] is task
        assert task.snapshot()["guest_share"] is True
        entered.set()
        assert task.cancel.wait(5)
        task.check()

    monkeypatch.setattr(runtime.comfy.fashion_model_gen, "generate", generate)

    def run():
        try:
            runtime.run_fashion_model_generation({"prompt": "model", "task_id": task_id})
        except Exception as exc:
            errors.append(exc)

    worker = threading.Thread(target=run)
    worker.start()
    try:
        assert entered.wait(5)
        with pytest.raises(ColabOneConflictError, match="任务编号已存在"):
            runtime.run_fashion_model_generation({"prompt": "duplicate", "task_id": task_id})
        runtime.cancel_task(task_id)
    finally:
        if task_id in runtime.tasks:
            runtime.tasks[task_id].cancel.set()
        worker.join(5)
    assert not worker.is_alive()
    assert len(errors) == 1 and isinstance(errors[0], ColabOneCancelledError)
    assert runtime.tasks[task_id].state == "cancelled"


def test_share_model_generation_never_overwrites_existing_host_task(runtime, monkeypatch):
    original = ColabOneTask("comfyui_run")
    original.state = "completed"
    runtime.tasks[original.id] = original
    execute = Mock()
    monkeypatch.setattr(runtime.comfy.fashion_model_gen, "generate", execute)
    with pytest.raises(ColabOneConflictError, match="任务编号已存在"):
        runtime.run_fashion_model_generation({"prompt": "model", "task_id": original.id})
    assert runtime.tasks[original.id] is original
    execute.assert_not_called()


def test_share_model_generation_returns_registered_task_identity(runtime, monkeypatch):
    task_id = "b2" * 16
    monkeypatch.setattr(runtime.comfy.fashion_model_gen, "generate", Mock(return_value={"ok": True}))
    result = runtime.run_fashion_model_generation({"prompt": "model", "task_id": task_id})
    assert result == {"ok": True, "task_id": task_id}
    assert runtime.tasks[task_id].state == "completed"
    assert runtime.tasks[task_id].guest_share
