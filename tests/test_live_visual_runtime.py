"""Offline contracts for genuine visual inference and process cancellation."""
import io
import os
from pathlib import Path
import struct
import sys
import threading
import time

from PIL import Image
import pytest

from server.live_visual_runtime import ColabOneResidentVisualWorker, _read_packet, _write_packet
from server.live_worker_visual import ColabOneFlashHeadVisualEngine
from tools.benchmark_avatar_mini import colabone_benchmark_summary


@pytest.mark.skipif(os.name == "nt", reason="Remote workers use POSIX process groups")
def test_dead_worker_leader_still_cleans_its_owned_children_once(tmp_path, monkeypatch):
    import signal
    script = tmp_path / "orphan.py"
    child_pid_file = tmp_path / "child.pid"
    script.write_text("import subprocess,sys,os\n"
        "from pathlib import Path\n"
        "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n"
        f"Path({str(child_pid_file)!r}).write_text(str(p.pid))\n"
        "os._exit(1)\n")
    calls = []
    original = os.killpg
    def kill_owned(group, sig):
        calls.append(group)
        return original(group, sig)
    monkeypatch.setattr(os, "killpg", kill_owned)
    worker = ColabOneResidentVisualWorker([sys.executable, str(script)], env=os.environ.copy(), startup_timeout=.5)
    try:
        with pytest.raises(RuntimeError):
            worker.start()
        worker.close()
        assert calls == [worker._proc.pid]
        child = int(child_pid_file.read_text())
        stat = Path(f"/proc/{child}/stat")
        deadline = time.monotonic() + 2
        while stat.exists() and stat.read_text().split()[2] != "Z" and time.monotonic() < deadline:
            time.sleep(.01)
        assert not stat.exists() or stat.read_text().split()[2] == "Z"
    finally:
        if child_pid_file.exists():
            try: os.kill(int(child_pid_file.read_text()), signal.SIGKILL)
            except ProcessLookupError: pass


def test_persona_portrait_canvas_preserves_geometry():
    from server.live_visual_backends import _colabone_persona_canvas
    portrait = Image.new("RGB", (480, 864), (200, 100, 50))
    canvas, box = _colabone_persona_canvas(portrait)
    content = canvas.crop(box)
    assert canvas.size == (512, 512)
    assert content.width / content.height == pytest.approx(480 / 864, abs=.002)
    assert canvas.getpixel((0, 0)) == (0, 0, 0)
    assert content.getpixel((content.width // 2, content.height // 2)) == (200, 100, 50)


def test_hf_download_progress_supports_current_completion_api(monkeypatch, capsys):
    import json
    import types
    from server.live_studio import _COLABONE_LIVE_HF_DOWNLOAD_SCRIPT
    module = types.ModuleType("huggingface_hub")
    module.HfApi = lambda: types.SimpleNamespace(repo_info=lambda **kw: types.SimpleNamespace(siblings=[]))

    def snapshot_download(**kwargs):
        with kwargs["tqdm_class"](total=10, unit="B", desc="weights") as progress:
            progress.update(10)
            progress.set_description_str("Download complete")
        return "/offline/model"

    module.snapshot_download = snapshot_download
    monkeypatch.setitem(sys.modules, "huggingface_hub", module)
    monkeypatch.setitem(sys.modules, "hf_transfer", None)
    monkeypatch.setattr(sys, "argv", ["download", json.dumps({"repo_id": "offline/model"})])
    monkeypatch.setenv("HF_HUB_ENABLE_HF_TRANSFER", "0")
    exec(_COLABONE_LIVE_HF_DOWNLOAD_SCRIPT, {})
    events = [json.loads(line.split(":", 1)[1]) for line in capsys.readouterr().out.splitlines()]
    assert events[-1] == {"event": "done", "path": "/offline/model"}
    assert any(event.get("downloaded_bytes") == 10 for event in events)


def test_binary_packets_reject_truncation_and_unbounded_payloads():
    stream = io.BytesIO()
    _write_packet(stream, {"type": "frames", "epoch": 9}, b"\0\xff\n")
    stream.seek(0)
    header, payload = _read_packet(stream)
    assert header["epoch"] == 9 and payload == b"\0\xff\n"
    with pytest.raises(EOFError):
        _read_packet(io.BytesIO(stream.getvalue()[:-1]))
    with pytest.raises(ValueError, match="header size"):
        _read_packet(io.BytesIO(struct.pack("!I", 2**31)))


def _worker(tmp_path, behavior="valid", timeout=1):
    script = tmp_path / "worker.py"
    script.write_text(
        "import sys,time\n"
        f"sys.path.insert(0,{str(Path(__file__).resolve().parents[1])!r})\n"
        "from server.live_visual_runtime import _read_packet,_write_packet\n"
        f"behavior={behavior!r}\n"
        "if behavior=='hang_load': time.sleep(60)\n"
        "_write_packet(sys.stdout.buffer,{'type':'ready','model_loaded':True,'width':2,'height':2,'audio_window_frames':2})\n"
        "if behavior=='hang_read': time.sleep(60)\n"
        "while True:\n"
        " h,p=_read_packet(sys.stdin.buffer)\n"
        " if behavior=='hang_render': time.sleep(60)\n"
        " epoch=h['epoch']+(1 if behavior=='wrong_epoch' else 0)\n"
        " _write_packet(sys.stdout.buffer,{'type':'frames','frames':h['frames'],'epoch':epoch},bytes([p[0] if p else 0])*12*h['frames'])\n"
        " if behavior=='exit_after_render': sys.exit(0)\n",
        encoding="utf-8",
    )
    return ColabOneResidentVisualWorker([sys.executable, "-u", str(script)], env=os.environ.copy(),
                                       startup_timeout=timeout, request_timeout=timeout)


def test_resident_visual_roundtrip_and_epoch_rejection(tmp_path):
    worker = _worker(tmp_path)
    try:
        worker.start()
        assert worker.render(b"\x07\0", [], epoch=3, count=2) == [b"\x07" * 12] * 2
    finally:
        worker.close()
    assert worker._proc.poll() is not None
    invalid = _worker(tmp_path, "wrong_epoch")
    invalid.start()
    with pytest.raises(RuntimeError, match="轮次不匹配"):
        invalid.render(b"\0\0", [], epoch=7, count=1)
    assert invalid._proc.poll() is not None


def test_visual_timeout_covers_a_child_that_never_reads_stdin(tmp_path):
    worker = _worker(tmp_path, "hang_read", timeout=.4)
    worker.start()
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="超时"):
        worker.request({"type": "transcribe"}, b"\0" * (2 * 1024 * 1024))
    assert time.monotonic() - started < 3
    assert worker._proc.poll() is not None


def test_final_valid_frame_survives_child_exit_without_stale_readiness(tmp_path, monkeypatch):
    worker = _worker(tmp_path, "exit_after_render")
    exchange = worker._exchange
    def exchange_then_exit(header, payload):
        response = exchange(header, payload)
        worker._proc.wait(timeout=2)
        return response
    monkeypatch.setattr(worker, "_exchange", exchange_then_exit)
    try:
        worker.start()
        assert worker.render(b"\x03\0", [], epoch=1, count=1) == [b"\x03" * 12]
        assert not worker.ready
    finally:
        worker.close()


def test_native_library_stdout_cannot_corrupt_worker_protocol(tmp_path):
    script = tmp_path / "native_stdout.py"
    script.write_text(
        "import os,sys,time\n"
        f"sys.path.insert(0,{str(Path(__file__).resolve().parents[1])!r})\n"
        "from server.live_visual_runtime import _write_packet,_colabone_worker_protocol_output\n"
        "protocol=_colabone_worker_protocol_output()\n"
        "os.write(1,b'native library log\\n')\n"
        "_write_packet(protocol,{'type':'ready','model_loaded':True})\n"
        "time.sleep(60)\n", encoding="utf-8")
    worker = ColabOneResidentVisualWorker([sys.executable, "-u", str(script)], env=os.environ.copy(), startup_timeout=2)
    try:
        assert worker.start()["model_loaded"]
    finally:
        worker.close()


@pytest.mark.parametrize("fps", range(10, 61))
def test_pcm_frame_clock_has_no_cumulative_rounding_drift(fps):
    from common.live_studio import ColabOnePcmFrameClock
    clock = ColabOnePcmFrameClock(fps)
    total = 0
    for _ in range(200):
        samples = clock.samples_for_frames(8)
        assert clock.frames_for_samples(samples) == 8
        assert sum(clock.samples_for_frames(i + 1) - clock.samples_for_frames(i) for i in range(8)) == samples
        total += samples
        clock.advance(8)
    assert abs(total - clock.frame_index * 24000 / fps) <= .5
    assert clock.boundary(3600 * fps) == 3600 * 24000


def test_rtmp_fractional_fps_preserves_speech_samples_across_idle_phase():
    from common.live_studio import ColabOnePcmFrameClock
    from server.live_audio_pipe import ColabOneLiveAudioPipe
    pipe = ColabOneLiveAudioPipe(fps=29)
    read_fd = os.dup(pipe.read_fd)
    pipe.parent_close_read()
    collected = bytearray()
    def drain():
        while chunk := os.read(read_fd, 8192):
            collected.extend(chunk)
    reader = threading.Thread(target=drain)
    reader.start()
    speech_samples = 0
    try:
        for _ in range(5):
            pipe.submit(b"")
        source_clock = ColabOnePcmFrameClock(29)
        for _ in range(290):
            count = source_clock.samples_for_frames(1)
            speech_samples += count
            pipe.submit(b"\x12\x03" * count)
            source_clock.advance(1)
        pipe.submit(b"")
        target = ColabOnePcmFrameClock(29).boundary(296) * 2
        deadline = time.monotonic() + 3
        while len(collected) < target and time.monotonic() < deadline:
            time.sleep(.01)
        assert len(collected) == target
        assert bytes(collected).count(b"\x12\x03") == speech_samples
    finally:
        pipe.close()
        reader.join(timeout=2)
        os.close(read_fd)


@pytest.mark.parametrize("behavior", ["hang_load", "hang_render"])
def test_visual_cancellation_interrupts_blocked_worker(tmp_path, behavior):
    worker = _worker(tmp_path, behavior, timeout=30)
    errors = []
    def execute():
        try:
            worker.start()
            worker.render(b"\0\0", [], epoch=1, count=1)
        except RuntimeError as exc:
            errors.append(str(exc))
    thread = threading.Thread(target=execute)
    thread.start()
    deadline = time.monotonic() + 2
    while worker._proc is None and time.monotonic() < deadline:
        time.sleep(.01)
    worker.close()
    thread.join(timeout=3)
    assert not thread.is_alive()
    assert errors
    assert worker._proc.poll() is not None


def test_production_visual_does_not_accept_a_static_portrait_as_model_readiness(tmp_path):
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (32, 32), "red").save(portrait)
    engine = ColabOneFlashHeadVisualEngine(width=32, height=32, portrait_path=portrait)
    engine.configure_model_runtime(source_dir=tmp_path)
    with pytest.raises(RuntimeError, match="运行环境或模型权重"):
        engine.load()
    assert not engine.is_loaded
    assert not engine.status()["inference_ready"]


def test_flashhead_uses_real_worker_output_and_preserves_audio_frame_timestamps(tmp_path, monkeypatch):
    calls = []
    class ColabOneFakeWorker:
        def __init__(self, *a, **kw):
            self.ready = {}
        def start(self):
            self.ready = {"audio_window_frames": 4}
            return self.ready
        def render(self, pcm, frames, *, epoch, count):
            calls.append((pcm, frames, epoch, count))
            return [bytes([i + 1]) * 32 * 32 * 3 for i in range(count)]
        def close(self):
            self.ready = {}
    monkeypatch.setattr("server.live_visual_runtime.ColabOneResidentVisualWorker", ColabOneFakeWorker)
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (32, 32), "red").save(portrait)
    engine = ColabOneFlashHeadVisualEngine(width=32, height=32, portrait_path=portrait,
                                          venv_python=sys.executable, model_dir=tmp_path)
    engine.configure_model_runtime(source_dir=tmp_path)
    engine.load()
    pcm = b"\x05\0" * (960 * 3 + 10)
    frames = engine.render_audio_window(pcm, epoch=5, pts_ms=1000)
    assert calls == [(pcm, [], 5, 4)]
    assert [frame.pts_ms for frame in frames] == [1000, 1040, 1080, 1120]
    assert [frame.rgb_bytes[0] for frame in frames] == [1, 2, 3, 4]
    engine.unload()
    assert not engine.status()["inference_ready"]


def test_avatar_benchmark_detects_increasing_playback_latency():
    def chunks(interval):
        return [{"index": i, "frames": 12, "sent_s": i * .5,
                 "received_s": 1 + i * interval} for i in range(120)]
    stable = colabone_benchmark_summary(chunks(.5), requested_chunks=120, warmup_chunks=10, paced=True)
    slow = colabone_benchmark_summary(chunks(.6), requested_chunks=120, warmup_chunks=10, paced=True)
    incomplete = colabone_benchmark_summary(chunks(.5), requested_chunks=1200, warmup_chunks=10, paced=True)
    assert stable["stable_delivery"] and stable["steady_fps"] == 24
    assert stable["visual_stability"] == "not_assessed"
    assert not slow["stable_delivery"] and slow["latency_growth_s"] > 10
    assert not incomplete["stable_delivery"]
    stalled = chunks(.5)
    for i in range(60, 63):
        stalled[i]["received_s"] = stalled[62]["received_s"]
    recovery = colabone_benchmark_summary(stalled, requested_chunks=120, warmup_chunks=10, paced=True)
    assert recovery["latency_growth_s"] == 0
    assert recovery["chunk_gap_p95_s"] == .5
    assert recovery["chunk_gap_max_s"] == 1.5
    assert not recovery["stable_delivery"]


def test_musetalk_batch_finishes_oneshot_before_returning_to_idle():
    from server.live_worker_visual import ColabOneMuseTalkVisualEngine
    engine = ColabOneMuseTalkVisualEngine(width=32, height=32, default_crossfade_frames=0)
    idle, first, last = [bytes([value]) * 32 * 32 * 3 for value in (10, 20, 30)]
    engine.ring_buffer.register_clip(engine.default_action, [idle])
    engine.ring_buffer.register_clip("wave", [first, last], loop=False)
    engine.load()
    calls = []
    class ColabOneWorker:
        ready = {"model_loaded": True}
        def render(self, pcm, frames, **kwargs):
            calls.append((pcm, frames))
            return frames
        def close(self):
            pass
    engine._model_worker = ColabOneWorker()
    engine.audio_window_frames = 8
    engine.set_action("wave", loop=False, crossfade_frames=0)
    frames = engine.render_audio_window(b"\x01\0" * 960 * 4, epoch=3)
    assert [f.rgb_bytes for f in frames] == [first, last, idle, idle]
    assert [f.action_id for f in frames] == ["wave", "wave", engine.default_action, engine.default_action]
    assert [len(pcm) for pcm, _ in calls] == [3840, 3840]


def test_rtmp_audio_pipe_keeps_speech_and_silent_frames_aligned():
    from server.live_audio_pipe import ColabOneLiveAudioPipe
    pipe = ColabOneLiveAudioPipe(fps=25)
    try:
        speech = b"\x12\x03" * 960
        pipe.submit(speech)
        pipe.submit(b"")
        received = bytearray()
        while len(received) < 3840:
            received.extend(os.read(pipe.read_fd, 3840 - len(received)))
        assert bytes(received) == speech + b"\0" * 1920
        with pytest.raises(ValueError, match="不匹配"):
            pipe.submit(b"\0" * 1922)
    finally:
        pipe.close()
    assert not pipe.thread.is_alive()


def test_rtmp_audio_pipe_close_interrupts_full_pipe_with_a_live_reader():
    from server.live_audio_pipe import ColabOneLiveAudioPipe
    pipe = ColabOneLiveAudioPipe(fps=25)
    reader = os.dup(pipe.read_fd)
    try:
        for _ in range(20):
            pipe.submit(b"\0" * 1920)
        pipe.close()
        assert not pipe.thread.is_alive()
    finally:
        os.close(reader)
        pipe.close()


def test_persona_audio_window_supplies_driving_frames():
    from server.live_worker_visual import ColabOnePersonaLiveVisualEngine
    engine = ColabOnePersonaLiveVisualEngine(width=32, height=32)
    engine.load()
    sources = [bytes([value]) * 32 * 32 * 3 for value in (10, 20, 30)]
    engine._driving_frames = sources
    engine._action_loop = False
    class ColabOneWorker:
        def render(self, pcm, frames, **kwargs):
            assert frames == sources
            return frames
    engine._model_worker = ColabOneWorker()
    engine.audio_window_frames = 4
    frames = engine.render_audio_window(b"\0" * (960 * 3 * 2), epoch=3)
    assert [frame.rgb_bytes for frame in frames] == sources
    assert engine.consume_driving_completed()


def test_failed_visual_environment_cannot_be_used_as_ready(tmp_path, monkeypatch):
    from server.live_studio import ColabOneLiveStudioManager
    manager = ColabOneLiveStudioManager(tmp_path / "runtime", Path(__file__).resolve().parents[1] / "catalog")
    def execute(command, *_args, **_kwargs):
        if "venv" in command:
            py = Path(command[-1]) / "bin/python"
            py.parent.mkdir(parents=True)
            py.touch()
        else:
            raise RuntimeError("offline simulated install failure")
    monkeypatch.setattr(manager, "_run_provision_command", execute)
    monkeypatch.setattr("server.live_studio.shutil.which", lambda name: "/usr/bin/uv")
    with pytest.raises(RuntimeError, match="install failure"):
        manager._ensure_visual_engine_venv(None, "personalive_dance", manager._catalog_entry("visual_engines", "personalive_dance"))
    assert manager._resolve_engine_venv_python("personalive_dance") is None


def test_asr_close_failure_does_not_skip_visual_cleanup():
    from types import SimpleNamespace
    from server.live_studio import ColabOneLiveStudioManager
    closed = []
    def fail():
        raise RuntimeError("ASR close failed")
    state = SimpleNamespace(asr=SimpleNamespace(close=fail),
                            visual_engine=SimpleNamespace(unload=lambda: closed.append("visual")),
                            encoder=SimpleNamespace(close=lambda: closed.append("encoder")))
    ColabOneLiveStudioManager._teardown_detached_session(None, SimpleNamespace(state=state))
    assert closed == ["visual", "encoder"]


def test_asr_isolated_worker_returns_real_transcript_and_closes(tmp_path):
    from server.live_asr_runtime import ColabOneResidentAsrWorker
    script = tmp_path / "asr.py"
    script.write_text(
        "import sys\n"
        f"sys.path.insert(0,{str(Path(__file__).resolve().parents[1])!r})\n"
        "from server.live_visual_runtime import _read_packet,_write_packet\n"
        "_write_packet(sys.stdout.buffer,{'type':'ready','model_loaded':True})\n"
        "h,p=_read_packet(sys.stdin.buffer)\n"
        "assert h['type']=='transcribe' and p==b'\\x01\\0'\n"
        "_write_packet(sys.stdout.buffer,{'type':'transcript','text':'识别结果'})\n",
        encoding="utf-8")
    worker = ColabOneResidentAsrWorker([sys.executable, "-u", str(script)], env=os.environ.copy())
    try:
        assert worker.transcribe(b"\x01\0", "zh") == "识别结果"
    finally:
        worker.close()
    assert worker._proc.poll() is not None


def test_visual_environment_isolated_from_host_python_and_torch(tmp_path, monkeypatch):
    import json
    from server.live_studio import ColabOneLiveStudioManager
    manager = ColabOneLiveStudioManager(tmp_path / "runtime", Path(__file__).resolve().parents[1] / "catalog")
    commands = []
    def execute(command, *_args, **_kwargs):
        commands.append(command)
        if "venv" in command:
            py = Path(command[-1]) / "bin/python"
            py.parent.mkdir(parents=True)
            py.touch()
    monkeypatch.setattr(manager, "_run_provision_command", execute)
    monkeypatch.setattr("server.live_studio.shutil.which", lambda name: "/usr/bin/uv")
    entry = manager._catalog_entry("visual_engines", "personalive_dance")
    py = manager._ensure_visual_engine_venv(None, "personalive_dance", entry)
    assert commands[0][1:4] == ["venv", "--python", "3.12"]
    assert "--system-site-packages" not in sum(commands, [])
    assert "https://download.pytorch.org/whl/cu128" in commands[1]
    assert "diffusers==0.27.0" in commands[2]
    assert manager._ensure_visual_engine_venv(None, "personalive_dance", entry) == py
    assert len(commands) == 3
    marker = json.loads((py.parent.parent.parent / ".ready.json").read_text())
    assert marker["torch"] == "2.7.1+cu128"


def test_musetalk_backend_passes_through_missed_face_frame_and_personalive_uses_exif(tmp_path, monkeypatch):
    import collections
    import contextlib
    import types
    from server.live_visual_backends import ColabOneMuseTalkBackend

    # Lightweight pure-Python stubs so test runs offline without CUDA/numpy/torch wheels.
    class _FakeArray:
        def __init__(self, data):
            self._data = data

        def reshape(self, *_shape):
            return self

        def __getitem__(self, _idx):
            return self

        def copy(self):
            return self

        def astype(self, _dtype):
            return self

        def __truediv__(self, _other):
            return self

        def __len__(self):
            return len(self._data)

        def fill(self, value):
            self._data = [value] * len(self._data)

    fake_np = types.SimpleNamespace(
        uint8="uint8",
        float32="float32",
        frombuffer=lambda raw, dtype=None: _FakeArray(list(raw)),
        asarray=lambda items: list(items),
        zeros=lambda n, dtype=None: _FakeArray([0.0] * n),
        pad=lambda arr, widths: _FakeArray(list(arr._data) + [0.0] * widths[1]),
        concatenate=lambda seq: _FakeArray(sum((list(x._data) for x in seq), [])),
    )
    fake_torch = types.SimpleNamespace(
        float16="float16",
        inference_mode=lambda: contextlib.nullcontext(),
    )
    fake_librosa = types.SimpleNamespace(resample=lambda arr, orig_sr, target_sr: arr)
    fake_blending = types.SimpleNamespace(
        get_image_prepare_material=lambda *_a, **_kw: (None, None),
        get_image_blending=lambda *_a, **_kw: None,
    )
    monkeypatch.setitem(sys.modules, "numpy", fake_np)
    monkeypatch.setitem(sys.modules, "cv2", types.SimpleNamespace())
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "librosa", fake_librosa)
    monkeypatch.setitem(sys.modules, "musetalk", types.SimpleNamespace())
    monkeypatch.setitem(sys.modules, "musetalk.utils", types.SimpleNamespace())
    monkeypatch.setitem(sys.modules, "musetalk.utils.blending", fake_blending)

    backend = ColabOneMuseTalkBackend.__new__(ColabOneMuseTalkBackend)
    backend.args = type("Args", (), {"width": 16, "height": 16, "fps": 25})()
    backend.cache = collections.OrderedDict()
    backend.history = _FakeArray([0.0] * 16000)
    backend.epoch = None
    backend.device = "cpu"
    backend.face = type("Face", (), {"get_detections_for_batch": lambda self, batch: [None for _ in batch]})()

    class _FakeAudio:
        def feature_extractor(self, *_a, **_kw):
            return type("Feat", (), {"input_features": type("T", (), {"half": lambda self: self})()})()

        def get_whisper_chunk(self, *_a, **_kw):
            return [None]

    backend.audio = _FakeAudio()
    backend.whisper = None

    raw_frame = bytes([42, 84, 126]) * (16 * 16)
    # Must gracefully return the raw RGB frame instead of raising RuntimeError and killing the worker.
    assert backend._material(raw_frame) is None
    assert backend.render(bytes(1920), [raw_frame], count=1, epoch=1) == [raw_frame]

    # PersonaLive backend must apply ImageOps.exif_transpose when loading args.portrait.
    vb_src = (Path(__file__).resolve().parents[1] / "server" / "live_visual_backends.py").read_text(encoding="utf-8")
    assert "ImageOps.exif_transpose(raw_portrait)" in vb_src


def test_visual_engine_and_asr_adapter_auto_restart_after_transient_worker_crash(tmp_path, monkeypatch):
    from server.live_server import ColabOneSenseVoiceAsrAdapter
    from server.live_worker_visual import ColabOneFlashHeadVisualEngine

    # 1. Visual engine auto-restarts once on transient worker crash and recovers frame rendering.
    engine = ColabOneFlashHeadVisualEngine(width=16, height=16, fps=25)
    engine._loaded = True
    engine._inference_required = True
    restarts: list[int] = []
    frame_ok = bytes([99]) * (16 * 16 * 3)

    class _FlakyVisualWorker:
        def __init__(self, should_fail: bool) -> None:
            self.should_fail = should_fail
            self.is_closed = False
            self.ready = {"model_loaded": True, "audio_window_frames": 1}

        def render(self, pcm, frames, *, epoch, count):
            _ = (pcm, frames, epoch)
            if self.should_fail:
                self.is_closed = True
                raise RuntimeError("simulated transient worker exit")
            return [frame_ok] * count

        def close(self) -> None:
            self.is_closed = True

    engine._model_worker = _FlakyVisualWorker(should_fail=True)

    def _fake_reload():
        restarts.append(1)
        engine._model_worker = _FlakyVisualWorker(should_fail=False)

    monkeypatch.setattr(engine, "_load_model_worker", _fake_reload)
    out = engine.render_frame(b"\x00\x01" * 960, epoch=2)
    assert out.rgb_bytes == frame_ok
    assert len(restarts) == 1
    assert engine._worker_restart_attempts == 0

    # 2. ASR adapter auto-restarts once when resident worker dies mid-utterance.
    asr = ColabOneSenseVoiceAsrAdapter(model_dir=str(tmp_path), venv_python=sys.executable)
    asr_restarts: list[int] = []

    class _FlakyAsrWorker:
        def __init__(self, should_fail: bool) -> None:
            self.should_fail = should_fail
            self.is_closed = False

        def transcribe(self, pcm: bytes, language: str) -> str:
            _ = (pcm, language)
            if self.should_fail:
                self.is_closed = True
                raise RuntimeError("simulated ASR worker crash")
            return "<|zh|><|HAPPY|>你好世界"

        def close(self) -> None:
            self.is_closed = True

    asr._worker = _FlakyAsrWorker(should_fail=True)

    def _fake_create_asr():
        asr_restarts.append(1)
        return _FlakyAsrWorker(should_fail=False)

    monkeypatch.setattr(asr, "_create_asr_worker", _fake_create_asr)
    res = asr.transcribe(b"\x00\x01" * 320, language="zh")
    assert res["text"] == "你好世界"
    assert res["emotion"] == "happy"
    assert len(asr_restarts) == 1
    assert asr._worker_restart_attempts == 0
