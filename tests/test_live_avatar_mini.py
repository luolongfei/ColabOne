"""Offline contracts for opt-in Avatar-Mini and its continuous audio timeline."""
import json
import threading
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from common.live_studio import ColabOneLiveSessionConfig, unpack_colabone_live_frame
from server.avatar_mini_setup import COLABONE_DEFAULT_CUDA_ARCH_LIST, colabone_detect_cuda_arch_list, colabone_encoder_index
from server.live_avatar_mini import ColabOneAvatarMiniBackend, colabone_avatar_prompt
from server.live_server import create_colabone_live_app, constant_time_token_verifier
from server.live_worker_visual import ColabOneAvatarMiniVisualEngine, ColabOneSyntheticVisualEngine
from server.live_worker_tts import ColabOneMockStreamingTtsEngine


def test_avatar_config_preserves_default_and_rejects_incompatible_timeline():
    assert ColabOneLiveSessionConfig().visual_engine == "flashhead_lite"
    valid = dict(visual_engine="avatar_mini", resolution="480x864", target_fps=24,
                 avatar_mini_description="A presenter in a blue shirt against a grey wall.")
    assert ColabOneLiveSessionConfig(**valid).target_fps == 24
    for changes in ({"target_fps": 25}, {"resolution": "720x1280"},
                    {"avatar_mini_description": " "}, {"avatar_mini_description": "hello\x00world"},
                    {"personalive_enabled": True}):
        with pytest.raises(ValueError):
            ColabOneLiveSessionConfig(**(valid | changes))


def test_encoder_only_index_keeps_complete_shards_without_decoder():
    original = {"metadata": {"total_size": 100}, "weight_map": {
        "model.encoder.layers.0.weight": "model-01.safetensors",
        "model.encoder.embed_tokens.weight": "model-02.safetensors",
        "model.decoder.layers.0.weight": "model-02.safetensors"}}
    selected = colabone_encoder_index(original)
    assert len(selected["weight_map"]) == 2
    assert selected["metadata"] == {}
    assert len(original["weight_map"]) == 3
    for bad in ({}, {"weight_map": {"encoder.layers.0.weight": "../bad.safetensors"}}):
        with pytest.raises(ValueError):
            colabone_encoder_index(bad)


def test_prompt_uses_portrait_description_without_inventing_reference_images():
    text = "An older man wearing a green coat, seated in a library."
    prompt = colabone_avatar_prompt(text)
    assert text in prompt and "<Image1>" not in prompt
    assert "Retention Analysis\nNone." in prompt
    anchored = colabone_avatar_prompt(text, portrait_reference=True)
    assert "<Image1>" in anchored and text in anchored
    with pytest.raises(ValueError):
        colabone_avatar_prompt(" ")


def test_backend_removes_only_first_portrait_frame_and_rejects_reordering():
    class ColabOneWire:
        def encode(self, data): return data
        def decode(self, data): return data
    replies = []
    backend = ColabOneAvatarMiniBackend.__new__(ColabOneAvatarMiniBackend)
    backend.args = SimpleNamespace(width=1, height=1)
    backend.index = 0
    backend.codec = ColabOneWire()
    backend.ws = SimpleNamespace(send=lambda _data: None, recv=lambda **_kwargs: replies.pop(0))
    def packet(index, count):
        return {"type": "frame_batch", "chunk_index": index, "num_frames": count,
                "encoding": "raw", "format": "rgb24", "payload": b"".join(bytes([i])*3 for i in range(count))}
    replies.append(packet(0, 13))
    assert backend.render(bytes(24000), [], count=12, epoch=1)[0] == bytes([1])*3
    replies.append(packet(1, 12))
    assert backend.render(bytes(24000), [], count=12, epoch=2)[0] == bytes(3)
    replies.append(packet(3, 12))
    with pytest.raises(RuntimeError, match="reordered"):
        backend.render(bytes(24000), [], count=12, epoch=2)
    with pytest.raises(ValueError, match="exactly"):
        backend.render(bytes(2000), [], count=1, epoch=2)


def test_idle_prefetch_is_bounded_and_drained_before_speech(tmp_path):
    calls, running = [], threading.Event()
    release = threading.Event()
    class ColabOneWorker:
        def render(self, pcm, _frames, *, epoch, count):
            calls.append((pcm[0], epoch, count))
            if len(calls) == 2:
                running.set()
                assert release.wait(2)
            return [bytes(480*864*3)] * 12
        def close(self): release.set()
    visual = ColabOneAvatarMiniVisualEngine(avatar_mini_description="presenter")
    from concurrent.futures import ThreadPoolExecutor
    visual._loaded = True
    visual._model_worker = ColabOneWorker()
    visual._prefetch_pool = ThreadPoolExecutor(max_workers=1)
    try:
        visual.render_frame(b"", state="IDLE")
        assert running.wait(2)
        for _ in range(10):
            visual.render_frame(b"", state="IDLE")
        assert len(calls) == 2
        release.set()
        speech = visual.render_audio_window(bytes([1])*24000, epoch=9, state="SPEAKING")
        assert len(speech) == 12
        assert calls == [(0, 0, 12), (0, 0, 12), (1, 9, 12)]
        assert not visual._model_frames
    finally:
        visual.unload()


def test_partial_tts_clauses_use_full_fixed_windows_without_av_drift():
    visual = ColabOneSyntheticVisualEngine(width=16, height=16, fps=24)
    visual.audio_window_frames = 12
    visual.fixed_audio_window = True
    async def llm(*_args, **_kwargs):
        yield "第一句。"
        yield "第二句。"
    app = create_colabone_live_app(
        verify_token=constant_time_token_verifier("offline-avatar-token"),
        session_config=ColabOneLiveSessionConfig(target_fps=24), visual_engine=visual,
        tts_engine=ColabOneMockStreamingTtsEngine("qwen3_tts", min_chunks=5, max_chunks=5),
        llm_stream_fn=llm)
    audio, video = [], []
    with TestClient(app) as client, client.websocket_connect("/_colabone_live/ws") as ws:
        ws.send_json({"type": "auth", "token": "offline-avatar-token"})
        assert ws.receive_json()["type"] == "auth_ok"
        ws.send_json({"type": "text_input", "text": "两句话"})
        for _ in range(80):
            message = ws.receive()
            if message.get("bytes") is not None:
                kind, _, pts, payload = unpack_colabone_live_frame(message["bytes"])
                if kind == 3: audio.append((pts, payload))
                if kind == 2: video.append(pts)
            elif message.get("text") is not None:
                event = json.loads(message["text"])
                assert event.get("type") != "error", event
                if event.get("type") == "turn_end": break
        else:
            pytest.fail("turn did not finish")
    assert len(audio) == 2 and len(video) == 24
    assert all(len(pcm) == 24000 for _, pcm in audio)
    assert audio[1][0] - audio[0][0] == 500
    assert video[0] == audio[0][0] and video[12] == audio[1][0]


def test_detect_cuda_arch_list_uses_detected_capability_or_fallback(monkeypatch, tmp_path):
    seen_envs = []
    def _fake_smi(cmd, **kwargs):
        seen_envs.append((cmd[0], kwargs.get("env")))
        if cmd[0] == "nvidia-smi":
            return "12.0\n8.0\n12.0\n"
        raise AssertionError("should not invoke python when nvidia-smi succeeds")
    monkeypatch.setattr("server.avatar_mini_setup.subprocess.check_output", _fake_smi)
    assert colabone_detect_cuda_arch_list(tmp_path / "python", env={"PYTHONPATH": "/bad", "PATH": "/usr/bin"}) == "8.0;12.0"
    assert "PYTHONPATH" not in (seen_envs[0][1] or {})

    def _fallback_torch(cmd, **kwargs):
        if cmd[0] == "nvidia-smi":
            raise OSError("nvidia-smi unavailable")
        assert "PYTHONPATH" not in (kwargs.get("env") or {})
        return "9.0\n"
    monkeypatch.setattr("server.avatar_mini_setup.subprocess.check_output", _fallback_torch)
    assert colabone_detect_cuda_arch_list(tmp_path / "python", env={"PYTHONPATH": "/bad"}) == "9.0"

    monkeypatch.setattr("server.avatar_mini_setup.subprocess.check_output", lambda *a, **k: "invalid\n")
    assert colabone_detect_cuda_arch_list(tmp_path / "python") == COLABONE_DEFAULT_CUDA_ARCH_LIST
    def _boom(*_a, **_k):
        raise OSError("no gpu")
    monkeypatch.setattr("server.avatar_mini_setup.subprocess.check_output", _boom)
    assert colabone_detect_cuda_arch_list(tmp_path / "python") == COLABONE_DEFAULT_CUDA_ARCH_LIST


def test_avatar_mini_backend_close_terminates_proc_even_if_ws_close_raises():
    events = []
    class _BrokenWS:
        def close(self):
            events.append("ws_close")
            raise RuntimeError("socket dead")
    class _FakeProc:
        def poll(self): return None
        def terminate(self): events.append("terminate")
        def wait(self, timeout=None): events.append(("wait", timeout))
    backend = ColabOneAvatarMiniBackend.__new__(ColabOneAvatarMiniBackend)
    backend.ws = _BrokenWS()
    backend.proc = _FakeProc()
    backend.close()
    assert events == ["ws_close", "terminate", ("wait", 5)]
    assert backend.ws is None and backend.proc is None


def test_avatar_mini_clears_failed_idle_future_and_validates_audio_length_first():
    from concurrent.futures import Future, ThreadPoolExecutor
    visual = ColabOneAvatarMiniVisualEngine(avatar_mini_description="presenter")
    visual._loaded = True
    visual._prefetch_pool = ThreadPoolExecutor(max_workers=1)
    class _FakeWorker:
        def render(self, pcm, _frames, *, epoch, count):
            return [bytes(480 * 864 * 3)] * count
        def close(self): pass
    visual._model_worker = _FakeWorker()
    try:
        failed = Future()
        failed.set_exception(RuntimeError("boom"))
        visual._idle_future = failed
        with pytest.raises(ValueError, match="0.5"):
            visual.render_audio_window(b"short", epoch=1, state="SPEAKING")
        # Invalid length must not disturb pending idle future.
        assert visual._idle_future is failed
        with pytest.raises(RuntimeError, match="boom"):
            visual.render_audio_window(bytes(24000), epoch=1, state="SPEAKING")
        # Failed future must be cleared so subsequent calls can recover.
        assert visual._idle_future is None
    finally:
        visual.unload()
    with pytest.raises(RuntimeError, match="已卸载"):
        visual.render_audio_window(b"short", epoch=1, state="SPEAKING")
