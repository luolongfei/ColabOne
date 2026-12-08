"""Offline end-to-end timing across batched video and partial TTS clauses."""
import json

from fastapi.testclient import TestClient

from common.live_studio import (
    COLABONE_LIVE_FRAME_AUDIO_PCM, COLABONE_LIVE_FRAME_VIDEO,
    ColabOneLiveSessionConfig, ColabOnePcmFrameClock, unpack_colabone_live_frame,
)
from server.live_server import create_colabone_live_app, constant_time_token_verifier
from server.live_worker_tts import ColabOneMockStreamingTtsEngine
from server.live_worker_visual import ColabOneSyntheticVisualEngine


def test_fractional_fps_batched_clauses_share_one_audio_video_clock():
    visual = ColabOneSyntheticVisualEngine(width=16, height=16, fps=29)
    visual.audio_window_frames = 8
    async def llm(*_args, **_kwargs):
        yield "第一句。"
        yield "第二句。"
    app = create_colabone_live_app(
        verify_token=constant_time_token_verifier("offline-timeline-token"),
        session_config=ColabOneLiveSessionConfig(target_fps=29), visual_engine=visual,
        tts_engine=ColabOneMockStreamingTtsEngine("qwen3_tts", min_chunks=5, max_chunks=5),
        llm_stream_fn=llm,
    )
    audio, video = [], []
    with TestClient(app) as client, client.websocket_connect("/_colabone_live/ws") as ws:
        ws.send_json({"type": "auth", "token": "offline-timeline-token"})
        assert ws.receive_json()["type"] == "auth_ok"
        ws.send_json({"type": "text_input", "text": "说两句话"})
        for _ in range(80):
            message = ws.receive()
            if message.get("bytes") is not None:
                kind, _, pts, payload = unpack_colabone_live_frame(message["bytes"])
                if kind == COLABONE_LIVE_FRAME_AUDIO_PCM:
                    audio.append((pts, payload))
                elif kind == COLABONE_LIVE_FRAME_VIDEO:
                    video.append(pts)
            elif message.get("text") is not None:
                event = json.loads(message["text"])
                assert event.get("type") != "error", event
                if event.get("type") == "turn_end":
                    break
        else:
            raise AssertionError("turn did not finish")
    clock = ColabOnePcmFrameClock(29)
    assert len(audio) == 2 and len(video) == 6
    assert sum(len(pcm) // 2 for _, pcm in audio) == clock.boundary(6)
    assert audio[1][0] - audio[0][0] == round(clock.boundary(3) * 1000 / 24000)
    assert video[0] == audio[0][0] and video[3] == audio[1][0]
    assert all(b > a for a, b in zip(video, video[1:]))
