"""Bounded PCM transport for the remote FFmpeg audio input."""
from __future__ import annotations

import os
import queue
import threading

from common.live_studio import ColabOnePcmFrameClock


class ColabOneLiveAudioPipe:
    def __init__(self, *, fps: int) -> None:
        if fps <= 0:
            raise ValueError("fps must be positive")
        self.read_fd, self.write_fd = os.pipe()
        if hasattr(os, "set_blocking"):
            os.set_blocking(self.write_fd, False)
        self.fps = fps
        self.index = 0
        self.clock = ColabOnePcmFrameClock(fps)
        self._pending_pcm = b""
        self._close_lock = threading.Lock()
        self.closed = threading.Event()
        self.error: Exception | None = None
        self.queue: queue.Queue = queue.Queue(maxsize=max(8, fps * 2))
        self.thread = threading.Thread(target=self._write, daemon=True, name="colabone-rtmp-audio")
        self.thread.start()

    def parent_close_read(self) -> None:
        if self.read_fd >= 0:
            os.close(self.read_fd)
            self.read_fd = -1

    def submit(self, pcm: bytes) -> None:
        if self.closed.is_set() or self.error:
            raise RuntimeError("RTMP 音频管道已关闭") from self.error
        count = self.clock.samples_for_frames(1)
        maximum = (24000 + self.fps - 1) // self.fps
        if len(pcm) % 2 or len(pcm) > maximum * 2:
            raise ValueError("RTMP 音频窗口与视频帧不匹配")
        # Speech may begin at a different fractional frame phase from the RTMP
        # stream. Carry the boundary sample instead of dropping speech samples.
        pending = self._pending_pcm + pcm
        if len(pending) > (count + maximum) * 2:
            raise ValueError("RTMP 音频窗口与视频帧不匹配")
        self.queue.put(pending[:count * 2].ljust(count * 2, b"\0"), timeout=2)
        self._pending_pcm = pending[count * 2:]
        self.index += 1
        self.clock.advance(1)

    def _write(self) -> None:
        try:
            while not self.closed.is_set():
                try:
                    data = self.queue.get(timeout=.1)
                except queue.Empty:
                    continue
                view = memoryview(data)
                while view and not self.closed.is_set():
                    try:
                        written = os.write(self.write_fd, view)
                        if written <= 0:
                            self.closed.wait(.01)
                            continue
                        view = view[written:]
                    except BlockingIOError:
                        self.closed.wait(.01)
        except OSError as exc:
            if not self.closed.is_set():
                self.error = exc

    def close(self) -> None:
        with self._close_lock:
            self.closed.set()
            self.thread.join(timeout=1)
            if self.write_fd >= 0:
                os.close(self.write_fd)
                self.write_fd = -1
            self.parent_close_read()
