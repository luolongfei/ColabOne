"""Offline fixtures for the optional paid MiniMax path. Never contact a live provider."""

import base64
import json
import shutil
import socket
import subprocess
import wave
from types import SimpleNamespace

import pytest
import requests
from PIL import Image

from server import short_drama_regen as regen
from server.runtime import ColabOneCancelledError, ColabOneTask


_KEY = "secret-offline-only"
_SIGNED = "https://cdn.example.com/take.mp4?sig=private-value"
_CREATED = {"task_id": "424010985738631"}


def job(status="succeeded", **more):
    return {"task": {"id": _CREATED["task_id"], "status": status, "task_type": "regeneration",
                     "resolution": "2K", "content": {"url": _SIGNED}, **more}}


def response(data, status=200, **headers):
    reply = requests.Response()
    reply.status_code = status
    reply.headers.update(headers)
    reply._content = data if isinstance(data, bytes) else json.dumps(data).encode()
    reply._content_consumed = True
    return reply


@pytest.fixture
def take(tmp_path, monkeypatch):
    task = ColabOneTask("comfyui_run")
    monkeypatch.setattr(task.cancel, "wait", lambda _: None)
    src, dst, pending = (tmp_path / name for name in ("native.mp4", "2k.mp4", "pending.json"))
    src.write_bytes(b"native clip")
    replies, calls, checks = [], [], []

    def request(session, method, url, **kwargs):
        assert not session.trust_env and kwargs["allow_redirects"] is False
        assert kwargs["stream"] and all(t > 0 for t in kwargs["timeout"])
        calls.append((method, url, kwargs))
        if url.startswith(("https://api.minimax.cn/", "https://api.minimax.io/")):
            assert kwargs["headers"]["Authorization"] == "Bearer " + _KEY
        else:
            assert "Authorization" not in kwargs["headers"]
            assert session.get_adapter(url).pinned_ip == "93.184.216.34"
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply()
        return reply if isinstance(reply, requests.Response) else response(reply)

    def resolve(host, port, **kwargs):
        ip = "127.0.0.1" if host == "internal.test" else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    def check_movie(ffmpeg, path, width, height, frames, *, source):
        checks.append((source, path.read_bytes(), width, height, frames))

    def run(**kwargs):
        opts = dict(api_key=_KEY, region="global", prompt="  Keep <Picture 1>  ", references=[],
                    frames=107, width=768, height=1344, pending=pending)
        regen.colabone_drama_regenerate(task, "ffmpeg", src, dst, **(opts | kwargs))

    monkeypatch.setattr(regen, "_check_movie", check_movie)
    monkeypatch.setattr(requests.Session, "request", request)
    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    return SimpleNamespace(run=run, replies=replies, calls=calls, pending=pending, checks=checks,
                           src=src, dst=dst, task=task)


def test_original_prompt_and_ordered_references_poll_download_and_resume(take, tmp_path):
    still, guide = tmp_path / "cast.png", tmp_path / "guide.wav"
    Image.new("RGB", (480, 768), "red").save(still)
    with wave.open(str(guide), "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", ""))
        audio.writeframes(bytes(2 * 8000 * 2))
    take.replies.extend([
        _CREATED, job("queued"), response({}, 429), job("running"), job(),
        response(b"", 302, Location="https://download.example.com/clip"), b"2K result",
    ])
    take.run(references=[("reference_image", still), ("reference_audio", guide)])
    method, url, opts = take.calls[0]
    assert (method, url) == ("POST", "https://api.minimax.io/v2/video_regeneration")
    body = json.loads(opts["data"])
    content = body.pop("content")
    assert body == {"model": "MiniMax-H3", "resolution": "2K", "generate_audio": False}
    assert content.pop(0) == {"type": "text", "text": "  Keep <Picture 1>  "}
    assert [item["role"] for item in content] == ["reference_image", "reference_audio", "base_video"]
    for item, mime, path in zip(content, ("image/png", "audio/wav", "video/mp4"), (still, guide, take.src)):
        field = mime.split("/")[0] + "_url"
        assert item["type"] == field
        assert item[field]["url"] == f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
    assert all((method, url) == ("GET", "https://api.minimax.io/v2/query/video_generation/424010985738631")
               for method, url, _ in take.calls[1:5])
    assert take.checks == [(True, b"native clip", 768, 1344, 107), (False, b"2K result", 768, 1344, 107)]
    assert take.dst.read_bytes() == b"2K result"
    assert json.loads(take.pending.read_bytes()) == {"region": "global", **_CREATED}
    take.src.unlink()
    take.replies.extend([job(), b"recovered result"])
    take.run()
    assert take.dst.read_bytes() == b"recovered result"
    assert sum(method == "POST" for method, *_ in take.calls) == 1


def test_mainland_keyframe_mode(take, tmp_path):
    still = tmp_path / "frame.png"
    Image.new("RGB", (256, 256)).save(still)
    take.replies.extend([_CREATED, job(), b"result"])
    take.run(region="cn", frames=362, references=[("first_frame", still), ("last_frame", still)])
    assert take.calls[0][1] == "https://api.minimax.cn/v2/video_regeneration"
    assert take.calls[1][1].startswith("https://api.minimax.cn/v2/query/")
    content = json.loads(take.calls[0][2]["data"])["content"]
    assert [c["role"] for c in content[1:]] == ["first_frame", "last_frame", "base_video"]


@pytest.mark.parametrize("invalid", [
    {"api_key": ""}, {"api_key": "bad\nheader"}, {"region": "elsewhere"}, {"prompt": " "},
    {"width": 480, "height": 832}, {"height": 1343}, {"frames": 90}, {"frames": 108}, {"frames": 379},
    {"references": [("first_frame", None), ("reference_audio", None)]},
    {"references": [("last_frame", None), ("reference_image", None)]},
    {"references": [("reference_image", None)] * 10}, {"references": [("base_video", None)]},
])
def test_invalid_input_never_submits(take, invalid):
    with pytest.raises(ValueError):
        take.run(**invalid)
    assert not take.calls and not take.pending.exists()


@pytest.mark.parametrize("reply", [
    requests.Timeout(_KEY), response(_KEY, 500), response(b"", 302, Location=_SIGNED),
    b"bad json", {"task_id": _KEY}, {"task_id": "../../path"}, {},
])
def test_lost_post_ack_never_reposts_or_leaks_credentials(take, reply):
    take.replies.append(reply)
    for _ in range(2):
        with pytest.raises(RuntimeError, match="提交结果未知") as exc:
            take.run()
        assert _KEY not in str(exc.value)
    assert len(take.calls) == 1
    assert json.loads(take.pending.read_bytes()) == {"submitting": True}


@pytest.mark.parametrize("replies", [[response(_KEY, 401)], [response(_KEY, 402)], [_CREATED, job("failed")],
                                     [_CREATED, job("cancelled")]])
def test_explicit_rejection_or_remote_failure_releases_marker(take, replies):
    take.replies.extend(replies)
    with pytest.raises(RuntimeError) as exc:
        take.run()
    assert _KEY not in str(exc.value)
    assert not take.pending.exists() and not take.dst.exists()


def test_cancel_during_submit_still_saves_id_and_does_not_delete(take):
    def cancelled():
        take.task.request_cancel()
        return _CREATED

    take.replies.append(cancelled)
    with pytest.raises(ColabOneCancelledError):
        take.run()
    assert len(take.calls) == 1
    assert json.loads(take.pending.read_bytes()) == {"region": "global", **_CREATED}


@pytest.mark.parametrize("replies", [
    [job(id="other")], [job(resolution="768P")], [job(task_type="generation")],
    [job(content={"url": "http://example.com/take.mp4"})],
    [job(content={"url": "https://user:password@example.com/take.mp4"})],
    [job(), response(b"", 302, Location="https://internal.test/private")],
    [job(), response(b"short", **{"Content-Length": "501"})],
    [job(), response(b"", **{"Content-Length": str(1024**3)})],
    [job(), requests.ConnectionError(_SIGNED)], [requests.Timeout(_KEY)] * 4,
])
def test_unusable_result_never_replaces_clip_or_exposes_private_urls(take, replies):
    take.dst.write_bytes(b"previous")
    take.replies.extend([_CREATED, *replies])
    with pytest.raises(RuntimeError) as exc:
        take.run()
    assert _SIGNED not in str(exc.value) and _KEY not in str(exc.value)
    assert take.dst.read_bytes() == b"previous"
    assert json.loads(take.pending.read_bytes()) == {"region": "global", **_CREATED}


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg unavailable")
def test_ffmpeg_checks_actual_mp4_tracks_dimensions_and_packet_count(tmp_path):
    native, result = tmp_path / "source.mp4", tmp_path / "result.mp4"
    for path, size in ((native, "1344x768"), (result, "1920x1080")):
        audio = ["-f", "lavfi", "-i", "anullsrc=r=32000:cl=stereo", "-c:a", "aac"] if path == native else []
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"color=s={size}:r=24",
                        *audio, "-t", "4.45833333", "-c:v", "libx264", "-preset", "ultrafast", str(path)],
                       check=True, timeout=30, stdin=subprocess.DEVNULL)
    regen._check_movie("ffmpeg", native, 1344, 768, 107, source=True)
    regen._check_movie("ffmpeg", result, 1344, 768, 107, source=False)
    with pytest.raises(ValueError, match="带音轨"):
        regen._check_movie("ffmpeg", result, 1920, 1080, 107, source=True)
    with pytest.raises(ValueError, match="分辨率"):
        regen._check_movie("ffmpeg", native, 768, 1344, 107, source=True)
    with pytest.raises(RuntimeError, match="帧数"):
        regen._check_movie("ffmpeg", result, 1344, 768, 124, source=False)
    with pytest.raises(RuntimeError, match="高清"):
        regen._check_movie("ffmpeg", native, 1344, 768, 107, source=False)


def test_poll_timeout_preserves_remote_id_and_resumes_without_second_payment(take, monkeypatch):
    take.replies.append(_CREATED)
    with monkeypatch.context() as patch:
        patch.setattr(regen, "_QUERY_SECONDS", 0)
        with pytest.raises(RuntimeError, match="等待超时"):
            take.run()
    take.replies.extend([job(), b"result"])
    take.run()
    assert [method for method, *_ in take.calls] == ["POST", "GET", "GET"]
    assert take.dst.read_bytes() == b"result"


def test_reference_limits_are_enforced_before_the_paid_request(take, tmp_path, monkeypatch):
    still, guide = tmp_path / "cast.png", tmp_path / "guide.wav"
    Image.new("RGB", (100, 100)).save(still)
    with pytest.raises(ValueError, match="参考图"):
        take.run(references=[("reference_image", still)])
    with wave.open(str(guide), "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", ""))
        audio.writeframes(bytes(2 * 8000 * 15 + 2))
    with pytest.raises(ValueError, match="参考音频"):
        take.run(references=[("reference_audio", guide)])
    monkeypatch.setattr(regen, "_REQUEST_BYTES", 100)
    with pytest.raises(ValueError, match="64 MB"):
        take.run()
    assert not take.calls and not take.pending.exists()


def test_corrupted_or_unrelated_task_record_does_not_trigger_new_submission(take):
    for record in (b"not-json", b'{"task_id":"invalid/path","region":"global"}',
                   b'{"task_id":"13422","region":"cn"}'):
        take.pending.write_bytes(record)
        with pytest.raises(RuntimeError, match="提交结果未知"):
            take.run()
    assert not take.calls
