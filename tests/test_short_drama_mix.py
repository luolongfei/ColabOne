"""Offline end-to-end edit tests. Sine waves are level probes, not a score."""

import json
import math
import shutil
import subprocess
from array import array
from pathlib import Path
from types import SimpleNamespace

import pytest

from common.comfyui import ColabOneShortDramaSpec, WorkflowRunRequest
from server import short_drama as drama
from server import short_drama_mix as mix
from server.comfyui import ColabOneComfyWorkflowStore
from server.runtime import ColabOneCancelledError, ColabOneTask

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="offline ffmpeg binary required")


def _shot(n, **kw):
    return {"shot_id": "s" + str(n), "visual_prompt": "station", "seed": n, "duration_seconds": 2, **kw}


def _cue(i, mood="tender"):
    return dict(start=i, mood=mood, intensity=3)


def _episode(**updates):
    return dict({"project_id": "edit", "quality": "draft", "title": "归途", "shots": [
        _shot(1, dialogues=[{"speaker_name": "林", "text_primary": "走吧。"}], offscreen=True),
        _shot(2, kind="cutaway"), _shot(3, kind="reaction"),
    ], "score": {"mode": "auto", "cues": [_cue(1), _cue(3, "silence")]}}, **updates)


@pytest.mark.parametrize("score", [
    {"mode": "off", "cues": [_cue(1)]},
    {"mode": "auto", "cues": []},
    {"mode": "auto", "cues": [_cue(2)]},
    {"mode": "auto", "cues": [_cue(1), _cue(1)]},
    {"mode": "auto", "cues": [_cue(1), _cue(4)]},
    {"mode": "auto", "cues": [_cue(1, "silence")]},
    {"mode": "auto", "cues": [_cue(1, "unknown")]},
    {"mode": "auto", "cues": [dict(_cue(1), intensity=True)]},
    {"mode": "auto", "cues": [dict(_cue(1), brief="x" * 201)]},
    {"mode": "auto", "cues": [_cue(1)], "remix_only": 1},
    {"mode": "other"},
])
def test_score_contract_rejects_ambiguous_or_unbounded_edit(score):
    with pytest.raises(ValueError):
        ColabOneShortDramaSpec(**_episode(score=score))


def test_score_never_authorizes_paid_regeneration_or_changes_visual_keys():
    with pytest.raises(ValueError, match="仅混音"):
        ColabOneShortDramaSpec(**_episode(quality="final", delivery="h3_1080", h3_confirmed=True,
                                         score={"mode": "off", "remix_only": True}))
    spec = ColabOneShortDramaSpec(**_episode())
    old = spec.model_copy(update={"score": None})
    for s in spec.shots:
        assert drama._take_key(spec, s, [], [], "draft") == drama._take_key(old, s, [], [], "draft")
        assert "non_diegetic_music: None." in drama._prompt(spec, s)


def test_dialogue_detector_pre_roll_holds_across_words_and_ignores_effects():
    spec = ColabOneShortDramaSpec(**_episode())
    data = [-80.] * 300
    data[15:30] = [-18.] * 15
    data[65:80] = [-40.] * 15
    data[170:192] = [-8.] * 22  # Loud action in an unvoiced shot.
    gains = mix._envelope(spec, data)
    assert len(gains) == 300 and gains[0] == 1
    assert 1 > gains[12] > gains[15]
    assert gains[15:90] == pytest.approx([10**(-10/20)] * 75)
    assert gains[95] < gains[110] < gains[122] < gains[130] == 1
    assert gains[170:180] == [1] * 10
    assert gains[200:] == [0] * 100
    assert mix._activity(spec, [-90.] * 300) == [0] * 300


def _ff(*args):
    return subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], stdin=subprocess.DEVNULL)


def _video(path):
    return _ff("-i", path, "-c:v", "copy", "-an", "-f", "hash", "-")


def _probe(path, start, freq):
    data = array("h", _ff("-i", path, "-ss", str(start), "-t", "0.25",
                          "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"))
    assert len(data) == 4000
    re = sum(x * math.cos(i * 2 * math.pi * freq / 16000) for i, x in enumerate(data))
    im = sum(x * math.sin(i * 2 * math.pi * freq / 16000) for i, x in enumerate(data))
    return 2 * math.hypot(re, im) / len(data)


@pytest.fixture
def runner(tmp_path):
    store = ColabOneComfyWorkflowStore(tmp_path)
    calls = []
    mock = SimpleNamespace(
        store=store, runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 81920}),
        ensure_template_ready=lambda *a, **kw: None,
        is_running=lambda: True, free_memory=lambda **kw: None,
        io_out_dir=tmp_path, io_in_dir=tmp_path,
    )

    def stage(name, data):
        path = tmp_path / name
        path.write_bytes(data)
        assert _probe(path, .5, 488) > 100
        assert _probe(path, .5, 1216) < 10
        return name

    mock._stage_input_file = stage

    def execute(task, flow, graph, *, output_dir, **kw):
        is_score = flow["id"] == "short-drama-score"
        calls.append("music" if is_score else "camera")
        if is_score:
            dest = output_dir / "theme.flac"
            _ff("-f", "lavfi", "-i", "sine=frequency=1216:sample_rate=48000:duration=10", str(dest))
        else:
            dest = output_dir / "joint.mp4"
            _ff("-f", "lavfi", "-i", "color=blue:s=64x96:r=24",
                "-f", "lavfi", "-i", "sine=frequency=488:sample_rate=48000",
                "-t", "2.34", "-c:v", "libx264", "-c:a", "aac", str(dest))
        return [{"type": "output", "path": str(dest)}]

    mock._execute_single_prompt = execute
    r = drama.ColabOneShortDramaRunner(mock)

    def render(*, task=None, **updates):
        spec = _episode(**updates)
        req = WorkflowRunRequest(workflow_id="short-drama-h3",
                                 overrides={"pipeline.episode_json": json.dumps(spec)})
        task = task or ColabOneTask("comfyui_run")
        record, = r.run(task, {"id": req.workflow_id, "name": "片场"}, req)
        return store.outputs_dir / (record["id"] + ".mp4"), record

    return render, calls


@needs_ffmpeg
def test_entire_score_pipeline_mix_is_audible_ducked_and_reversible(runner):
    render, calls = runner
    legacy = ColabOneTask("comfyui_run")
    dry, dry_meta = render(score=None, task=legacy)
    assert calls == ["camera"] * 3
    assert dry_meta["run_config"]["score_mode"] == dry_meta["run_config"]["params"]["score_mode"] == "off"
    assert "原声版" in dry_meta["filename"] and "仅原声" in legacy.message
    assert any("未收到配乐设置" in log["message"] and log["level"] == "warning" for log in legacy.logs)
    score = dict(_episode()["score"], remix_only=True)
    movie, metadata = render(score=score)
    assert metadata["run_config"]["score_mode"] == "auto"
    assert metadata["run_config"]["remix_only"] and "配乐版" in metadata["filename"]
    assert _video(dry) == _video(movie)
    speaking, gap, rest = [_probe(movie, t, 1216) for t in (1., 3.2, 5.)]
    assert gap > 200 and .24 < speaking/gap < .43 and rest < .01 * gap
    assert _probe(movie, 1., 488) == pytest.approx(_probe(movie, 3.2, 488), rel=.10)
    back, _ = render(score={"mode": "off", "remix_only": True})
    assert _video(back) == _video(movie) and _probe(back, 3.2, 1216) < .01 * gap
    render()
    assert calls == ["camera"] * 3 + ["music"]
    revised = _episode()["shots"]
    revised[-1]["seed"] += 1
    with pytest.raises(ValueError, match="未重拍"):
        render(shots=revised, score=score)
    assert len(calls) == 4


@needs_ffmpeg
def test_final_uses_only_dry_dialogue_as_guide_and_scores_once(runner):
    render, calls = runner
    draft, _ = render()
    final, metadata = render(quality="final", reuse_draft_audio=True)
    assert metadata["run_config"]["params"] == {
        "score_mode": "auto", "reuse_draft_audio": True, "artifact_role": "clean_master", "subtitle_burned_in": False,
    }
    assert calls == ["camera"] * 3 + ["music"] + ["camera"] * 3
    for t in (1., 3.2):
        assert _probe(final, t, 1216) == pytest.approx(_probe(draft, t, 1216), rel=.05)
    clean, _ = render(quality="final", reuse_draft_audio=True, score={"mode": "off", "remix_only": True})
    assert _video(clean) == _video(final) and _probe(clean, 3.2, 1216) < 10
    assert len(calls) == 7


@needs_ffmpeg
def test_remix_missing_1080p_take_never_invokes_h3_or_sr(runner):
    render, calls = runner
    with pytest.raises(ValueError, match="未重拍"):
        render(quality="final", delivery="sr1080", score={"mode": "off", "remix_only": True})
    assert not calls


@needs_ffmpeg
def test_cancelled_music_stage_keeps_unmixed_shots_and_does_not_publish(runner, tmp_path, monkeypatch):
    render, calls = runner

    def cancel(task, *args, **kwargs):
        raise ColabOneCancelledError("音乐已取消")

    monkeypatch.setattr(drama, "colabone_drama_score", cancel)
    with pytest.raises(ColabOneCancelledError):
        render()
    assert len(list((tmp_path / "short-drama-clips").glob("*.mp4"))) == 3
    assert not list(ColabOneComfyWorkflowStore(tmp_path).outputs_dir.glob("*.mp4"))
    render(score={"mode": "off", "remix_only": True})
    assert calls == ["camera"] * 3
