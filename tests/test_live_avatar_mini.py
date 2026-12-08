"""Offline contracts for opt-in Avatar-Mini and its continuous audio timeline."""
import json
import threading
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from common.live_studio import ColabOneLiveSessionConfig, unpack_colabone_live_frame
from server.avatar_mini_setup import colabone_encoder_index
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
                    {"avatar_mini_description": " "}, {"personalive_enabled": True}):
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
