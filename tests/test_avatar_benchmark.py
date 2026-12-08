"""Failure-path tests with no network, model weights or CUDA access."""
import asyncio
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from tools.benchmark_avatar_mini import colabone_run_benchmark, colabone_benchmark_summary


@pytest.mark.parametrize("failure", ["none", "preview", "encoder", "startup", "monitor", "order"])
def test_avatar_benchmark_preserves_result_and_cleans_up(tmp_path, monkeypatch, failure):
    portrait = tmp_path / "portrait.png"
    portrait.write_bytes(b"offline portrait")
    args = SimpleNamespace(resolution="32x32", conditions_file=None, prompt_file=None, prompt="test",
        seconds=1, frame_interval=1, max_lag_growth=10, warmup_chunks=0, sample_seconds=1,
        timeout=.05, audio=tmp_path / "audio.wav", portrait=portrait, output=tmp_path / "result",
        unpaced=True, url="ws://offline.invalid", quality="high", seed=42)
    monitor_closed = []
    monitor_started = []
    def memory(_handle):
        if failure == "monitor":
            raise RuntimeError("offline monitor failure")
        return SimpleNamespace(used=1024**2)
    monkeypatch.setitem(sys.modules, "pynvml", SimpleNamespace(
        nvmlInit=lambda: monitor_started.append(True), nvmlShutdown=lambda: monitor_closed.append(True),
        nvmlDeviceGetHandleByIndex=lambda i: i, nvmlDeviceGetMemoryInfo=memory,
        nvmlDeviceGetUtilizationRates=lambda i: SimpleNamespace(gpu=10)))
    monkeypatch.setitem(sys.modules, "msgspec", SimpleNamespace(msgpack=SimpleNamespace(
        encode=lambda value: value, decode=lambda value: value)))
    messages = []
    for i, frames in enumerate([13, 12]):
        messages.extend([dict(type="frame_batch_header", encoding="raw", format="rgb24",
                              num_frames=frames, chunk_index=i + (1 if failure == "order" else 0)),
                         bytes(32 * 32 * 3 * frames)])
    class ColabOneSocket:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *_args):
            pass
        async def send(self, data):
            pass
        async def recv(self):
            await asyncio.sleep(0)
            return messages.pop(0)
    monkeypatch.setitem(sys.modules, "websockets", SimpleNamespace(connect=lambda *_a, **_k: ColabOneSocket()))
    class ColabOneWriter:
        closed = False
        def write(self, value):
            pass
        async def drain(self):
            if failure == "encoder":
                await asyncio.Event().wait()
        def close(self):
            self.closed = True
    class ColabOneProcess:
        returncode = None
        stdin = ColabOneWriter()
        def kill(self):
            self.returncode = -9
        async def wait(self):
            if self.returncode is None:
                self.returncode = 0
            return self.returncode
    process = ColabOneProcess()
    async def create_process(*_args, **_kwargs):
        if failure == "startup":
            raise OSError("offline startup failure")
        return process
    monkeypatch.setattr(asyncio, "create_subprocess_exec", create_process)
    monkeypatch.setattr(subprocess, "check_output", lambda *_a, **_k: b"\0" * 24000)
    def preview(*_args, **_kwargs):
        if failure == "preview":
            raise subprocess.CalledProcessError(1, "offline ffmpeg")
    monkeypatch.setattr(subprocess, "run", preview)
    result = asyncio.run(colabone_run_benchmark(args))
    assert json.loads((args.output / "result.json").read_text()) == result
    assert result["completed"] == (failure in ("none", "preview"))
    assert ("preview_error" in result) == (failure == "preview")
    assert monitor_closed == monitor_started
    if failure != "startup":
        assert process.stdin.closed and process.returncode is not None


def test_avatar_summary_does_not_accept_skipped_chunk_ids():
    chunks = [dict(index=i + 1, frames=12, sent_s=i * .5, received_s=i * .5 + .4)
              for i in range(120)]
    result = colabone_benchmark_summary(chunks, requested_chunks=120, warmup_chunks=0, paced=True)
    assert not result["completed"] and not result["stable_delivery"]
