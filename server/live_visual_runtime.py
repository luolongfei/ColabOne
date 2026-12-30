"""Isolated, bounded binary RPC for resident Live Studio models.

The controller imports no CUDA libraries. Each model loads in its own venv and
reports readiness only after its real weights and conditioning have loaded.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import signal
import struct
import subprocess
import sys
import threading
import time
from collections import deque
from typing import Any, BinaryIO

_MAX_PAYLOAD = 256 * 1024 * 1024


def _colabone_worker_protocol_output() -> BinaryIO:
    # Preserve a private protocol pipe, then redirect the OS descriptor too.
    # Merely replacing sys.stdout leaves native libraries and child processes
    # able to write compiler/debug output into the binary protocol.
    protocol = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    return protocol


def _read_exact(stream: BinaryIO, size: int) -> bytes:
    result = bytearray()
    while len(result) < size:
        block = stream.read(size - len(result))
        if not block:
            raise EOFError("visual worker pipe closed")
        result.extend(block)
    return bytes(result)


def _read_packet(stream: BinaryIO) -> tuple[dict[str, Any], bytes]:
    size = struct.unpack("!I", _read_exact(stream, 4))[0]
    if not 0 < size <= 65536:
        raise ValueError("invalid visual worker header size")
    header = json.loads(_read_exact(stream, size))
    if not isinstance(header, dict):
        raise ValueError("invalid visual worker header")
    payload_size = int(header.get("payload_size", 0))
    if not 0 <= payload_size <= _MAX_PAYLOAD:
        raise ValueError("invalid visual worker payload size")
    return header, _read_exact(stream, payload_size)


def _write_packet(stream: BinaryIO, header: dict[str, Any], payload: bytes = b"") -> None:
    if len(payload) > _MAX_PAYLOAD:
        raise ValueError("visual worker payload exceeds limit")
    encoded = json.dumps({**header, "payload_size": len(payload)}, ensure_ascii=True).encode()
    if len(encoded) > 65536:
        raise ValueError("visual worker header exceeds limit")
    stream.write(struct.pack("!I", len(encoded)))
    stream.write(encoded)
    stream.write(payload)
    stream.flush()


class ColabOneResidentModelWorker:
    def __init__(self, command: list[str], *, env: dict[str, str], startup_timeout: float = 240.0,
                 request_timeout: float = 90.0) -> None:
        self.command = command
        self.env = env
        self.startup_timeout = startup_timeout
        self.request_timeout = request_timeout
        self._proc: subprocess.Popen | None = None
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._termination_lock = threading.Lock()
        self._group_terminated = False
        self._packets: queue.Queue = queue.Queue(maxsize=2)
        self._stderr: deque[str] = deque(maxlen=16)
        self._threads: list[threading.Thread] = []
        self._ready: dict[str, Any] = {}

    @property
    def is_closed(self) -> bool:
        return self._closed.is_set()

    @property
    def ready(self) -> dict[str, Any]:
        proc = self._proc
        if self._closed.is_set() or proc is None or proc.poll() is not None:
            return {}
        return self._ready

    def _receive(self, timeout: float) -> tuple[dict[str, Any], bytes]:
        deadline = time.monotonic() + timeout
        while not self._closed.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                detail = " ".join(self._stderr)[-1800:]
                raise RuntimeError(f"模型推理进程响应超时：{detail}" if detail else "模型推理进程响应超时")
            try:
                item = self._packets.get(timeout=min(remaining, .1))
            except queue.Empty:
                continue
            if isinstance(item, BaseException):
                detail = " ".join(self._stderr)[-1800:]
                raise RuntimeError(f"模型进程退出：{detail or type(item).__name__}") from item
            header, payload = item
            if header.get("type") == "error":
                raise RuntimeError(f"模型推理失败：{header.get('detail', 'unknown')}")
            return header, payload
        raise RuntimeError("模型进程已关闭")

    def _enqueue(self, value: Any) -> None:
        while not self._closed.is_set():
            try:
                self._packets.put(value, timeout=.1)
                return
            except queue.Full:
                pass

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._closed.is_set():
                raise RuntimeError("模型进程已关闭")
            if self.ready:
                return self.ready
            if self._proc is not None:
                self.close()
                raise RuntimeError("模型进程已关闭")
            proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, env=self.env, start_new_session=os.name != "nt")
            self._proc = proc
            if self._closed.is_set():
                self.close()
                raise RuntimeError("模型进程已关闭")

            def read_output() -> None:
                try:
                    while not self._closed.is_set():
                        self._enqueue(_read_packet(proc.stdout))
                except Exception as exc:
                    self._enqueue(exc)

            def read_errors() -> None:
                try:
                    for line in iter(lambda: proc.stderr.readline(4096), b""):
                        self._stderr.append(line.decode("utf-8", errors="replace").strip()[:1000])
                except (OSError, ValueError):
                    pass

            started_threads: list[threading.Thread] = []
            for fn in (read_output, read_errors):
                thread = threading.Thread(target=fn, daemon=True)
                thread.start()
                started_threads.append(thread)
            self._threads = started_threads
            try:
                header, _ = self._receive(self.startup_timeout)
                if header.get("type") != "ready" or not header.get("model_loaded"):
                    raise RuntimeError("模型未确认真实权重加载完成")
                self._ready = header
                return header
            except BaseException:
                self.close()
                raise

    def render(self, pcm: bytes, frames: list[bytes], *, epoch: int, count: int) -> list[bytes]:
        with self._lock:
            ready = self.ready
            if self._closed.is_set() or self._proc is None or not ready:
                raise RuntimeError("模型尚未加载")
            try:
                header, payload = self._exchange({"type": "render", "audio_bytes": len(pcm),
                              "input_frames": len(frames), "frames": count, "epoch": epoch},
                              pcm + b"".join(frames))
                frame_size = int(ready["width"]) * int(ready["height"]) * 3
                if (header.get("type") != "frames" or header.get("epoch") != epoch
                        or header.get("frames") != count or len(payload) != frame_size * count):
                    raise RuntimeError("模型返回的帧数量、尺寸或轮次不匹配")
                return [payload[i:i + frame_size] for i in range(0, len(payload), frame_size)]
            except BaseException:
                self.close()
                raise

    def request(self, header: dict, payload: bytes) -> tuple[dict, bytes]:
        with self._lock:
            if self._closed.is_set() or self._proc is None or not self.ready:
                raise RuntimeError("模型尚未加载")
            try:
                return self._exchange(header, payload)
            except BaseException:
                self.close()
                raise

    def _exchange(self, header: dict, payload: bytes) -> tuple[dict, bytes]:
        # A model can stop reading stdin before inference begins. The deadline
        # must cover writing the request as well as waiting for its response.
        deadline = time.monotonic() + self.request_timeout
        expired = threading.Event()
        finished = threading.Event()
        deadline_lock = threading.Lock()

        def expire() -> None:
            with deadline_lock:
                if finished.is_set():
                    return
                expired.set()
            self.close()

        timer = threading.Timer(self.request_timeout, expire)
        timer.daemon = True
        timer.start()
        try:
            _write_packet(self._proc.stdin, header, payload)
            return self._receive(max(0.0, deadline - time.monotonic()))
        finally:
            with deadline_lock:
                finished.set()
                timer.cancel()
            if expired.is_set():
                raise RuntimeError("模型推理进程响应超时")

    def close(self) -> None:
        # Deliberately independent of the RPC lock: cancellation must interrupt a
        # blocked model load, pipe write, or CUDA inference instead of waiting.
        self._closed.set()
        proc = self._proc
        if proc is not None:
            # A failed worker may leave its scheduler children alive. Its owned
            # process group must be terminated even if the leader has exited.
            with self._termination_lock:
                if not self._group_terminated:
                    try:
                        if os.name != "nt":
                            os.killpg(proc.pid, signal.SIGKILL)
                        elif proc.poll() is None:
                            proc.kill()
                    except ProcessLookupError:
                        pass
                    self._group_terminated = True
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        for thread in list(self._threads):
            if thread is not threading.current_thread() and thread.ident is not None:
                thread.join(timeout=1)
        if proc is not None:
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
        self._ready = {}


class ColabOneResidentVisualWorker(ColabOneResidentModelWorker):
    pass


def colabone_visual_worker_main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", required=True)
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--portrait", default="")
    parser.add_argument("--avatar-mini-description", default="")
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--fps", type=int, required=True)
    args = parser.parse_args()
    os.environ["MPLBACKEND"] = "Agg"
    protocol_out = _colabone_worker_protocol_output()
    source = Path(args.source_dir).resolve(strict=True)
    os.chdir(source)
    sys.path.insert(0, str(source))
    backend = None
    try:
        from live_visual_backends import create_colabone_visual_backend
        backend = create_colabone_visual_backend(args)
        _write_packet(protocol_out, {"type": "ready", "model_loaded": True,
                      "width": args.width, "height": args.height,
                      "audio_window_frames": backend.audio_window_frames})
        while True:
            header, payload = _read_packet(sys.stdin.buffer)
            if header.get("type") != "render":
                raise ValueError("unsupported visual request")
            audio_bytes = int(header["audio_bytes"])
            count = int(header["frames"])
            input_count = int(header["input_frames"])
            frame_size = args.width * args.height * 3
            if (not 0 < count <= 64 or audio_bytes < 0 or audio_bytes % 2
                    or input_count not in (0, count)
                    or len(payload) != audio_bytes + input_count * frame_size):
                raise ValueError("invalid visual request sizes")
            frames = [payload[i:i + frame_size] for i in range(audio_bytes, len(payload), frame_size)]
            output = backend.render(payload[:audio_bytes], frames, count=count, epoch=int(header["epoch"]))
            if len(output) != count or any(len(frame) != frame_size for frame in output):
                raise ValueError("visual backend returned invalid frames")
            _write_packet(protocol_out, {"type": "frames", "frames": count, "epoch": header["epoch"]}, b"".join(output))
    except EOFError:
        pass
    except BaseException as exc:
        import traceback
        traceback.print_exc(file=sys.stderr)
        _write_packet(protocol_out, {"type": "error", "detail": f"{type(exc).__name__}: {exc}"[:2000]})
        raise SystemExit(1)
    finally:
        if backend is not None and callable(getattr(backend, "close", None)):
            backend.close()


if __name__ == "__main__":
    colabone_visual_worker_main()
