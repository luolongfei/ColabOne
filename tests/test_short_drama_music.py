"""No weights or network. Exercise the actual FFmpeg timeline with calibration tones."""

from __future__ import annotations

import math
import shutil
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from common.comfyui import ColabOneShortDramaSpec, ComfyModelRef, validate_comfy_api_workflow
from server import short_drama_music as music
from server.runtime import ColabOneCancelledError, ColabOneTask

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")


def _spec(*moods, seconds=2, **options):
    return ColabOneShortDramaSpec(
        project_id="score_test", title="归途", quality="draft",
        shots=[dict(shot_id=f"s{i}", seed=i, duration_seconds=seconds, visual_prompt="station")
               for i in range(len(moods))],
        score=dict(mode="auto", cues=[
            dict(start=i + 1, mood=m, intensity=i % 5 + 1, brief=f"piano {i}") for i, m in enumerate(moods)
        ], **options),
    )


def test_score_native_graph_shared_key_seed_and_nonverbal_direction():
    ref = ComfyModelRef.model_validate(music._MODEL)
    assert ref.target_dir == "checkpoints" and ref.sha256 in music.COLABONE_DRAMA_SCORE_REVISION
    spec = _spec("tender", "tender", "suspense", "silence", "tender")
    passages, graphs = music._plan(spec)
    assert [(p.mood, p.seconds, p.offset) for p in passages] == [
        ("tender", 4, 0), ("suspense", 2, 0), ("silence", 2, 0), ("tender", 2, 4),
    ]
    assert set(graphs) == {"tender", "suspense"}
    first = graphs["tender"]["2"]["inputs"]
    assert "piano 0" in first["tags"] and "piano 1" in first["tags"] and "piano 4" in first["tags"]
    assert "piano 2" not in first["tags"]
    assert first["seed"] == graphs["suspense"]["2"]["inputs"]["seed"]
    assert first["keyscale"].endswith("major") and graphs["suspense"]["2"]["inputs"]["keyscale"].endswith("minor")
    for graph in graphs.values():
        validate_comfy_api_workflow(graph)
        assert graph["1"]["inputs"]["ckpt_name"] == Path(ref.path).name
        assert graph["2"]["class_type"] == "TextEncodeAceStepAudio1.5"
        assert graph["4"]["class_type"] == "EmptyAceStep1.5LatentAudio"
        assert graph["7"]["class_type"] == "SaveAudio"
        assert graph["5"]["inputs"]["steps"] == 8
        pos, neg = (graph[k]["inputs"] for k in ("2", "3"))
        assert pos["duration"] == neg["duration"] == graph["4"]["inputs"]["seconds"]
        assert pos["seed"] == neg["seed"] == graph["5"]["inputs"]["seed"]
        assert pos["lyrics"] == "[instrumental]" and pos["language"] == "unknown"
        assert pos["generate_audio_codes"] and not neg["generate_audio_codes"]
        assert "station" not in pos["tags"]
    spec.shots[0].seed += 1
    spec.shots[1].take += 1
    spec.quality, spec.delivery, spec.score.remix_only = "final", "sr1080", True
    assert (passages, graphs) == music._plan(spec)


def test_score_bounds_inference_for_maximum_episode_and_preserves_every_second():
    spec = _spec(*(["action"] * 64), seconds=15)
    passages, graphs = music._plan(spec)
    assert sum(p.seconds for p in passages) == 960
    assert len(graphs) == 1 and len(passages) > 1
    assert all(0 < p.seconds <= music._THEME_SECONDS for p in passages)
    spec = _spec(*(["action", "somber", "relief", "tender", "playful", "suspense", "wonder", "neutral"] * 8),
                 seconds=15)
    passages, graphs = music._plan(spec)
    assert len(graphs) == 8
    assert sum(p.seconds for p in passages) == 960
    for p in passages:
        length = graphs[p.mood]["4"]["inputs"]["seconds"]
        assert p.offset + p.seconds + 1 <= length <= music._THEME_SECONDS + 2
    spec.score = None
    with pytest.raises(ValueError, match="自动配乐"):
        music._plan(spec)


@pytest.fixture
def studio(tmp_path):
    output, cache, work = (tmp_path / name for name in ("native", "music", "edit"))
    output.mkdir()
    work.mkdir()
    prepared, unloaded, prompts = [], [], []

    def prepare(task, pack, **kw):
        assert kw == {"hf_token": "offline", "progress_range": (0.9, 0.9)}
        assert pack["models"] == [music._MODEL] and not pack["custom_nodes"]
        prepared.append(pack["id"])

    def execute(task, pack, graph, *, output_dir, **kw):
        assert kw["save_to_store"] is False and kw["progress_range"] == (0.9, 0.9)
        # The disposable native output must be contained within the engine.
        (output / graph["7"]["inputs"]["filename_prefix"]).write_bytes(b"native")
        prompts.append(graph)
        seconds = graph["4"]["inputs"]["seconds"]
        tone = 420 if graph["2"]["inputs"]["bpm"] == 72 else 850
        flac = output_dir / "tone.flac"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            f"sine=frequency={tone}:sample_rate=44100:duration={seconds}", "-c:a", "flac", str(flac),
        ], check=True)
        return [{"type": "input", "path": str(work / "other.wav")}, {"type": "output", "path": str(flac)}]

    comfy = SimpleNamespace(
        io_out_dir=output, is_running=lambda: True, ensure_template_ready=prepare,
        free_memory=lambda **kw: unloaded.append(kw), _execute_single_prompt=execute,
        prepared=prepared, unloaded=unloaded, prompts=prompts,
    )
    task = ColabOneTask("comfyui_run")
    task.progress = 0.9
    yield task, comfy, cache, work
    assert not list(output.iterdir()) and not list(cache.glob("theme-*"))


def _play(studio, spec):
    task, comfy, cache, work = studio
    return music.colabone_drama_score(task, comfy, "ffmpeg", spec, cache, work, hf_token="offline")


@needs_ffmpeg
def test_real_pcm_rests_transitions_levels_and_cache(studio):
    task, comfy, cache, work = studio
    spec = _spec("silence", "tender", "suspense", "tender", "silence", "suspense", "silence")
    file = _play(studio, spec)
    with wave.open(str(file), "rb") as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (48000, 2, 2)
        assert wav.getnframes() == 14 * 48000
        samples = memoryview(wav.readframes(wav.getnframes())).cast("h")[::2]

    def interval(a, b):
        return samples[round(a * 48000):round(b * 48000)]

    def hz(a):
        segment = interval(a, a + 0.25)
        return 4 * sum(x <= 0 < y for x, y in zip(segment, segment[1:]))

    def rms(a, b):
        segment = interval(a, b)
        return math.sqrt(sum(x*x for x in segment) / len(segment))

    for i in (0, 8, 12):
        assert not any(interval(i, i + 2))
    for i, tone in ((3, 420), (5, 850), (7, 420), (11, 850)):
        assert abs(hz(i) - tone) < 8
        assert 1000 < rms(i, i + 0.1) < 8000
    assert rms(2, 2.01) < rms(2.3, 2.4) / 5
    assert rms(7.99, 8) < rms(7.6, 7.7) / 5
    assert rms(4.1, 4.3) > rms(3.5, 3.7) / 2
    assert len(list(cache.glob("*.wav"))) == 2
    first = file.read_bytes()
    spec.quality, spec.delivery = "final", "sr1080"
    assert _play(studio, spec).read_bytes() == first
    assert len(comfy.prompts) == 2 and len(comfy.prepared) == 1
    assert comfy.unloaded == [dict(unload_models=True, release_tts_warm=False)]
    assert not task.outputs
    spec.score.cues[1].brief = "different instrumentation"
    _play(studio, spec)
    assert len(comfy.prompts) == 3 and len(comfy.prepared) == 2
    # A damaged cache entry cannot silence subsequent exports.
    for path in cache.glob("*.wav"):
        data = path.read_bytes()
        path.write_bytes(data[:-1000])
    _play(studio, spec)
    assert len(comfy.prompts) == 5


@needs_ffmpeg
def test_long_reprise_keeps_boundary_samples(studio, monkeypatch):
    monkeypatch.setattr(music, "_THEME_SECONDS", 4)
    spec = _spec("suspense", "suspense", "suspense", "action", "action", seconds=3)
    assert music._valid_pcm(_play(studio, spec), 15)
    assert len(studio[1].prompts) == 2


@pytest.mark.parametrize("fault", ["none", "outside", "cancel", "oom", "mute"])
def test_failed_or_cancelled_generation_does_not_publish_or_overwrite(studio, fault):
    task, comfy, cache, work = studio
    final = work / "drama-score.wav"
    final.write_bytes(b"previous score")

    def execute(task, pack, graph, *, output_dir, **kw):
        if fault == "none":
            return []
        if fault == "cancel":
            task.cancel.set()
            return []
        if fault == "oom":
            raise RuntimeError("GPU OOM")
        if fault == "outside":
            return [{"type": "output", "path": str(final)}]
        if not shutil.which("ffmpeg"):
            pytest.skip("offline ffmpeg binary required")
        path = output_dir / "mute.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setparams((2, 2, 48000, 0, "NONE", ""))
            wav.writeframes(bytes(48000 * 4 * 8))
        return [{"type": "output", "path": str(path)}]

    comfy._execute_single_prompt = execute
    reason = {"mute": "静音", "cancel": "已取消", "oom": "GPU OOM"}.get(fault, "未返回有效音乐")
    with pytest.raises(ColabOneCancelledError if fault == "cancel" else RuntimeError, match=reason):
        _play(studio, _spec("tender"))
    assert not list(cache.iterdir()) and final.read_bytes() == b"previous score"
