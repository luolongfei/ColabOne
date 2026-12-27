"""Optional MiniMax H3 2K regeneration of a native Colab take, before timeline edits."""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import requests

from common.files import atomic_json, colabone_sanitized_subprocess_env
from server.tunnel import _ColabOneTunnelPinnedIPAdapter, public_addresses


_ENDPOINTS = {"cn": "https://api.minimax.cn", "global": "https://api.minimax.io"}
_REQUEST_BYTES = 64 * 1024**2
_DOWNLOAD_BYTES = 256 * 1024**2
_QUERY_SECONDS = 3600
_TASK_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_AMBIGUOUS = "上次提交结果未知，为避免重复扣费，已暂停提交。请先在 MiniMax 平台核对任务记录。"
_ERRORS = {
    400: "MiniMax 未接受本镜，请核对 H3 源片和原始参考素材。",
    401: "MiniMax 验证失败，请核对密钥和所属站点。",
    402: "MiniMax 账户余额或额度不足。",
    403: "当前 MiniMax 账户没有视频再生成权限。",
    404: "MiniMax 未找到任务，请检查账号、站点和任务是否已过期。",
    422: "本镜未通过 MiniMax 内容审核。",
    429: "MiniMax 请求频率受限，请稍后再试。",
}


def _check_movie(ffmpeg: str, path: Path, width: int, height: int, frames: int, *, source: bool) -> None:
    # Stream-copy to count packets in H3's MP4 without decoding or requiring ffprobe.
    cmd = [
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "info", "-nostats", "-progress", "pipe:1",
        "-protocol_whitelist", "file,pipe", "-f", "mov", "-i", str(path), "-map", "0:v:0",
    ]
    if source:
        cmd += ["-map", "0:a:0"]
    try:
        probe = subprocess.run(
            [*cmd, "-c", "copy", "-f", "null", "-"], stdin=subprocess.DEVNULL,
            capture_output=True, text=True, errors="replace", timeout=30,
            env=colabone_sanitized_subprocess_env(),
        )
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("无法运行 FFmpeg 校验 MiniMax 视频。") from None
    counts = re.findall(r"^frame=\s*(\d+)\s*$", probe.stdout, re.M)
    stream = next((line for line in probe.stderr.splitlines()
                   if line.lstrip().startswith("Stream #0:") and ": Video:" in line), "")
    size = re.search(r"\b([1-9]\d{2,4})x([1-9]\d{2,4})\b", stream)
    if (probe.returncode or not size or not counts or int(counts[-1]) != frames
            or not re.search(r"[, ]24(?:\.0+)? fps\b", stream)):
        if source:
            raise ValueError("H3 源片须为带音轨的 24 fps 原始 MP4，帧数须与生成设置一致。")
        raise RuntimeError("MiniMax 返回的视频帧数或帧率与原镜不符。")
    w, h = int(size[1]), int(size[2])
    if source and (w, h) != (width, height):
        raise ValueError("待提交的 H3 源片分辨率与原镜设置不符。")
    if not source and (min(w, h) < 1080 or max(w, h) < 1920 or abs(w * height / (h * width) - 1) > 0.05):
        raise RuntimeError("MiniMax 返回的视频未达到全高清或画幅与原镜不符。")


def _body(src: Path, prompt: str, references: list[tuple[str, Path]]) -> bytes:
    from PIL import Image

    roles = [role for role, _ in references]
    if not prompt.strip() or len(prompt) > 40_000:
        raise ValueError("H3 再生成必须使用原生成指令，最多 40000 个字符。")
    if (len(roles) > 12 or roles.count("reference_image") > 9 or roles.count("reference_audio") > 3
            or roles.count("first_frame") > 1 or roles.count("last_frame") > 1
            or set(roles) - {"first_frame", "last_frame", "reference_image", "reference_audio"}):
        raise ValueError("MiniMax 参考素材的类型或数量不符合要求。")
    if any(r.endswith("_frame") for r in roles) and any(r.startswith("reference_") for r in roles):
        raise ValueError("MiniMax 首尾帧模式不能混用多参考素材，请改用 Colab 超分。")

    content = [{"type": "text", "text": prompt}]
    audio_seconds = 0.0
    total = 0
    for role, path in [*references, ("base_video", src)]:
        if role == "base_video":
            mime, limit = "video/mp4", 50
        elif role == "reference_audio":
            mime, limit = "audio/wav", 15
        else:
            mime, limit = "image/png", 30
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit * 1024**2:
            raise ValueError(f"MiniMax 素材不可用或单个文件超过 {limit} MB。")
        total += 4 * ((path.stat().st_size + 2) // 3)
        if total > _REQUEST_BYTES:
            raise ValueError("本镜素材编码后超过 MiniMax 的 64 MB 限制，请减少参考素材或改用 Colab 超分。")
        # The workflow normalizes stills to PNG and stages PCM WAV guides.
        if mime == "image/png":
            with Image.open(path) as image:
                w, h = image.size
                if image.format != "PNG" or min(w, h) < 256 or max(w, h) > 5760 or not 0.4 <= w / h <= 2.5:
                    raise ValueError("MiniMax 参考图需为 256 至 5760 像素的 PNG，宽高比须在 0.4 至 2.5 之间。")
        if mime == "audio/wav":
            with wave.open(str(path), "rb") as audio:
                seconds = audio.getnframes() / audio.getframerate()
                audio_seconds += seconds
                if seconds < 2 or audio_seconds > 15:
                    raise ValueError("MiniMax 参考音频每段至少 2 秒，合计不超过 15 秒。")
        key = mime.split("/")[0] + "_url"
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        content.append({"type": key, key: {"url": f"data:{mime};base64,{data}"}, "role": role})

    # The timeline will reuse the local soundtrack. The *source* still needs audio.
    body = json.dumps({"model": "MiniMax-H3", "resolution": "2K", "generate_audio": False,
                       "content": content}, ensure_ascii=False, separators=(",", ":")).encode()
    if len(body) > _REQUEST_BYTES:
        raise ValueError("本镜再生成请求超过 MiniMax 的 64 MB 限制。")
    return body


def _api(endpoint: str, key: str, *, body: bytes | None = None) -> tuple[int, dict]:
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json", "Accept-Encoding": "identity"}
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.request(
                "POST" if body is not None else "GET", endpoint, headers=headers, data=body,
                allow_redirects=False, timeout=(10, 90 if body is not None else 20), stream=True,
            ) as response:
                if response.status_code != 200:
                    return response.status_code, {}
                raw = bytearray()
                for chunk in response.iter_content(64 * 1024):
                    raw.extend(chunk)
                    if len(raw) > 1024**2:
                        return 0, {}
                result = json.loads(raw)
                return (200, result) if isinstance(result, dict) else (0, {})
    except (OSError, ValueError, RecursionError, requests.RequestException):
        # Requests exceptions and provider error bodies can contain credentials or media.
        return 0, {}


def _resume(pending: Path, region: str) -> str | None:
    if pending.is_symlink():
        raise RuntimeError("再生成任务记录不可用，已停止提交。")
    if not pending.exists():
        return None
    try:
        if pending.is_file() and pending.stat().st_size <= 1024:
            record = json.loads(pending.read_bytes())
            if isinstance(record, dict) and record.get("region") == region:
                task_id = record.get("task_id")
                if isinstance(task_id, str) and _TASK_ID.fullmatch(task_id):
                    return task_id
    except (OSError, ValueError, RecursionError):
        pass
    raise RuntimeError(_AMBIGUOUS)


def _submit(task: Any, pending: Path, region: str, key: str, body: bytes) -> str:
    task.check()
    # No documented idempotency key. Claim this take before the single paid
    # POST. A lost acknowledgement is not permission to submit a second time.
    pending.parent.mkdir(parents=True, exist_ok=True)
    try:
        with pending.open("x", encoding="ascii") as marker:
            marker.write('{"submitting":true}')
            marker.flush()
            os.fsync(marker.fileno())
    except FileExistsError:
        raise RuntimeError(_AMBIGUOUS) from None
    code, data = _api(_ENDPOINTS[region] + "/v2/video_regeneration", key, body=body)
    if code in _ERRORS:
        pending.unlink(missing_ok=True)
        raise RuntimeError(_ERRORS[code])
    task_id = data.get("task_id")
    if code != 200 or not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id) or key in task_id:
        raise RuntimeError(_AMBIGUOUS)
    # Persist the ID even if the user cancelled while the POST was in flight.
    atomic_json(pending, {"region": region, "task_id": task_id})
    return task_id


def _poll(task: Any, pending: Path, region: str, key: str, task_id: str) -> str:
    deadline = time.monotonic() + _QUERY_SECONDS
    endpoint = _ENDPOINTS[region] + "/v2/query/video_generation/" + task_id
    misses = 0
    while time.monotonic() < deadline:
        task.check()
        code, result = _api(endpoint, key)
        task.check()
        if code == 200:
            misses = 0
            job = result.get("task")
            if (not isinstance(job, dict) or job.get("id", task_id) != task_id
                    or job.get("task_type", "regeneration") != "regeneration"):
                raise RuntimeError("MiniMax 返回的任务与本镜不符，已保留任务记录。")
            status = job.get("status")
            if status == "succeeded":
                content = job.get("content")
                url = content.get("url") if isinstance(content, dict) else None
                if not isinstance(url, str) or not url or job.get("resolution", "2K") != "2K":
                    raise RuntimeError("MiniMax 尚未返回有效的 2K 视频，请稍后重试。")
                return url
            if status in ("failed", "cancelled"):
                pending.unlink(missing_ok=True)
                raise RuntimeError("MiniMax 云端再生成已取消。" if status == "cancelled" else
                                   "MiniMax 再生成失败，请核对平台任务详情和原始素材。")
            if status not in ("queued", "running"):
                raise RuntimeError("无法识别 MiniMax 任务状态，请稍后重试。")
        elif code in _ERRORS and code != 429:
            raise RuntimeError(_ERRORS[code])
        else:
            misses += 1
            if misses >= 4:
                raise RuntimeError("暂时无法查询 MiniMax，已保留任务记录，请稍后重试。")
        # DELETE could remove an already completed result. Stop locally and
        # leave a resumable task instead, including when it is already running.
        wait = min(5 * (misses + 1), max(0, deadline - time.monotonic()))
        if getattr(task, "cancel", None) is not None:
            task.cancel.wait(wait)
        else:
            time.sleep(wait)
    raise RuntimeError("MiniMax 再生成等待超时，已保留任务记录，再次制作将继续查询。")


def _download(task: Any, url: str, output: Any) -> None:
    # The provider may use different CDNs. Validate and pin the public HTTPS
    # destination for each hop. Never reuse the API session or its headers.
    deadline = time.monotonic() + 300
    for _ in range(4):
        task.check()
        if (len(url) > 16384 or "\\" in url or not url.isascii()
                or any(ord(c) <= 32 or ord(c) == 127 for c in url)):
            break
        parsed = urlsplit(url)
        host = parsed.hostname
        if (parsed.scheme != "https" or not host or parsed.port not in (None, 443)
                or parsed.username is not None or parsed.fragment or "%" in host):
            break
        ips = public_addresses(url)
        if not ips:
            break
        with requests.Session() as session:
            session.trust_env = False
            session.mount("https://", _ColabOneTunnelPinnedIPAdapter(expected_host=host, pinned_ip=ips[0]))
            with session.get(
                url, headers={"Accept-Encoding": "identity"}, timeout=(10, 20), stream=True, allow_redirects=False,
            ) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers["Location"])
                    continue
                if response.status_code != 200:
                    break
                expected = int(response.headers.get("Content-Length", "0"))
                if expected < 0 or expected > _DOWNLOAD_BYTES:
                    break
                size = 0
                for chunk in response.iter_content(128 * 1024):
                    task.check()
                    size += len(chunk)
                    if size > _DOWNLOAD_BYTES or time.monotonic() > deadline:
                        raise RuntimeError("MiniMax 视频下载超时或过大，已保留任务记录。")
                    output.write(chunk)
                if size and (not expected or size == expected):
                    return
                break
    raise RuntimeError("MiniMax 视频下载地址或内容无效，已保留任务记录。")


def colabone_drama_regenerate(
    task: Any, ffmpeg: str, src: Path, dst: Path, *, api_key: str, region: str, prompt: str,
    references: list[tuple[str, Path]], frames: int, width: int, height: int, pending: Path,
) -> None:
    """Fetch one 2K take. Caller clears pending only after committing its final clip."""
    task.check()
    if region not in _ENDPOINTS or not re.fullmatch(r"[!-~]{1,4096}", api_key):
        raise ValueError("请先配置 MiniMax 再生成密钥及站点。")
    if (frames not in range(107, 363, 17) or min(width, height) <= 0 or width % 32 or height % 32
            or not 768 * 768 <= width * height <= 1344 * 768):
        raise ValueError("H3 再生成仅支持原生 768P 带声视频，需 107 至 362 帧，间隔 17 帧。")
    task_id = _resume(pending, region)
    if task_id is None:
        _check_movie(ffmpeg, src, width, height, frames, source=True)
        task.check()
        try:
            body = _body(src, prompt, references)
        except (OSError, EOFError, wave.Error):
            raise ValueError("无法读取本镜原始参考素材，请重新生成 768P 镜头。") from None
        task_id = _submit(task, pending, region, api_key, body)
        del body
    task.update(message="正在等待 MiniMax 完成本镜 2K 再生成")
    url = _poll(task, pending, region, api_key, task_id)
    task.update(message="正在下载并校验 MiniMax 2K 镜头")
    with tempfile.TemporaryDirectory(dir=dst.parent) as temp:
        part = Path(temp) / "result.mp4"
        try:
            with part.open("xb") as output:
                _download(task, url, output)
        except (OSError, ValueError, requests.RequestException):
            raise RuntimeError("MiniMax 视频下载失败，已保留任务记录，请稍后重试。") from None
        task.check()
        _check_movie(ffmpeg, part, width, height, frames, source=False)
        task.check()
        part.replace(dst)
