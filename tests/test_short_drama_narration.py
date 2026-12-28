"""Offline coverage of voice direction, rehearsal caches, subtitles and score ducking."""

import pytest

from common.comfyui import ColabOneDramaSubtitleStyle, ColabOneShortDramaLine, ColabOneShortDramaSpec
from server import short_drama as drama
from server import short_drama_align as align
from server import short_drama_mix as mix
from server.short_drama_subtitles import colabone_build_drama_ass, colabone_parse_drama_ass_timeline


def _episode(lines, *, score=None, **shot):
    return ColabOneShortDramaSpec.model_validate({
        "project_id": "rain", "title": "雨夜", "quality": "draft", "score": score,
        "shots": [{
            "shot_id": "s1", "seed": 41, "duration_seconds": 5,
            "visual_prompt": "Rain falls on the street.", "dialogues": lines, **shot,
        }],
    })


@pytest.mark.parametrize("line", [{"delivery": "inner"}, {"delivery": "dialogue"},
                                  {"delivery": "unknown", "speaker_name": "沈棠"}])
def test_only_narration_can_omit_the_speaker(line):
    with pytest.raises(ValueError):
        ColabOneShortDramaLine(text_primary="雨停了。", **line)


@pytest.mark.parametrize("rehearsal", [False, True])
def test_empty_cutaway_has_an_unseen_narrator_with_or_without_motion(rehearsal):
    spec = _episode([{"delivery": "narration", "text_primary": "那天下着雨。"}],
                    kind="cutaway", line_cue="start", motion_sheets=["sheet"] * 4 if rehearsal else [])
    shot = spec.shots[0]
    assert shot.dialogues[0].speaker_name == "Narrator" and not shot.media()
    graph = drama.colabone_h3_graph(spec, shot, drama.colabone_h3_models(81920, drama._variant(shot)), [],
                                    motion_video="rehearsal.mp4" if rehearsal else "")
    prompt = graph["5"]["inputs"]["prompt"]
    # A single H3 sample produces both streams. No pre-recorded narrator,
    # speech synthesizer or extra character reference enters a first cut.
    assert all(node["class_type"] != "LoadAudio" for node in graph.values())
    assert graph["11"]["inputs"]["samples"] == graph["12"]["inputs"]["samples"]
    assert graph["12"]["class_type"] == "VAEDecodeAudio"
    assert graph["13"]["inputs"]["audio"] == ["12", 0]
    assert "The frame contains no people." in prompt and "<Subject" not in prompt
    assert "unseen external narrator (S1)" in prompt and "No speech" not in prompt
    assert "all visible lips remain closed" in prompt
    assert prompt.index("<d>[Chinese] 那天下着雨。</d>") < prompt.index("Rain falls")
    assert ("<Video 1>" in prompt) == rehearsal


def test_mixed_lines_bind_thoughts_to_the_speaking_actor_and_keep_narration_separate():
    spec = _episode([
        {"delivery": "narration", "speaker_name": "Narrator", "text_primary": "她又回来了。"},
        {"delivery": "inner", "speaker_name": "performer 2", "emotion_prompt": "wary", "text_primary": "是他。"},
        {"speaker_name": "performer 2", "text_primary": "你来了？"},
        {"delivery": "inner", "speaker_name": "performer 8", "text_primary": "我不能去。"},
        {"speaker_name": "Narrator", "text_primary": "Wait.", "language": "en"},
    ], cast_images=["a", "b"], cast_image_names=["performer 2", "Narrator"])
    prompt = drama._prompt(spec, spec.shots[0])
    assert "unseen external narrator (S1)" in prompt
    assert "Inner monologue in the voice of <Subject 1> (S2) (wary)" in prompt
    assert "<Subject 1> (S2) speaks, <d>[Chinese] 你来了？</d>" in prompt
    assert "Inner monologue in the voice of performer 8 (S3)" in prompt
    assert "<Subject 3>" not in prompt and "<Subject 2> (S4) speaks, <d>[English] Wait.</d>" in prompt
    assert prompt.count("all visible lips remain closed") == 3
    assert "Only the current speaker articulates" not in prompt
    assert [part.split("</d>")[0].split("] ", 1)[1] for part in prompt.split("<d>")[1:]] == [
        line.text_primary for line in spec.shots[0].dialogues
    ]


def test_shot_offscreen_still_applies_to_dialogue_in_a_mixed_shot():
    spec = _episode([
        {"delivery": "inner", "speaker_name": "performer 3", "text_primary": "是他。"},
        {"speaker_name": "performer 3", "text_primary": "别走。"},
    ], offscreen=True)
    prompt = drama._prompt(spec, spec.shots[0])
    assert "Keep all speakers off screen" in prompt
    assert "performer 3 (S1) says in an off-screen voiceover" in prompt
    assert prompt.count("all visible lips remain closed") == 2
    assert "on-camera line" not in prompt and "<Subject" not in prompt


@pytest.mark.parametrize("delivery", ["inner", "narration"])
def test_voiceover_cannot_reuse_spoken_draft_or_legacy_sound(tmp_path, delivery):
    line = {"speaker_name": "Narrator" if delivery == "narration" else "performer 1", "text_primary": "回来。"}
    spec = _episode([line])
    shot = spec.shots[0]
    explicit = _episode([{**line, "delivery": "dialogue"}]).shots[0]
    voiced = _episode([{**line, "delivery": delivery}]).shots[0]
    models = drama.colabone_h3_models(81920)

    def clip(item, legacy=False):
        return drama._cached_clip(tmp_path, drama._take_key(spec, item, models, [], "draft", legacy=legacy))

    assert clip(shot) == clip(explicit) != clip(voiced)
    clip(shot).write_bytes(b"spoken")
    clip(shot, legacy=True).write_bytes(b"legacy")
    assert drama._approved_draft(tmp_path, spec, voiced, models, [], 81920) is None
    clip(voiced).write_bytes(b"voiced")
    assert drama._approved_draft(tmp_path, spec, voiced, models, [], 81920) == clip(voiced)


@pytest.mark.parametrize("delivery", ["inner", "narration"])
def test_voiceover_is_aligned_cached_and_ducks_the_score(tmp_path, monkeypatch, delivery):
    name = "Narrator" if delivery == "narration" else "performer 2"
    label = "旁白" if delivery == "narration" else "performer 2（内心独白）"
    line = {"speaker_name": name, "text_primary": "天亮了"}
    score = {"mode": "auto", "cues": [{"start": 1, "mood": "tender", "intensity": 3}]}
    spec = _episode([{**line, "delivery": delivery}], kind="cutaway", score=score)
    clip = tmp_path / "street.mp4"
    clip.write_bytes(b"offline")
    monkeypatch.setattr(align, "_extract_shot_wav", lambda *args: args[-1])
    jobs_seen = []

    def run(_task, _model_dir, jobs, _work):
        jobs_seen.extend(j["text"] for j in jobs)
        return {j["key"]: [{"text": c, "start_ms": i * 300, "end_ms": (i + 1) * 300}
                           for i, c in enumerate(j["text"])] for j in jobs}

    def cues(episode):
        result, source = align.colabone_drama_align_shots(
            None, "ffmpeg", episode, [clip], cache_dir=tmp_path / "align", models_dir=tmp_path,
            work=tmp_path, align_runner=run,
        )
        assert source == "qwen3_forced_aligner"
        return result

    result = cues(spec)
    assert result == cues(spec)
    assert align.colabone_drama_estimate_shot_words(spec.shots[0])[0]["speaker"] == label
    ass = colabone_build_drama_ass(result, ColabOneDramaSubtitleStyle(), width=480, height=832, font_family="Test")
    meta = colabone_parse_drama_ass_timeline(ass)
    assert [(cue["speaker"], cue["text"]) for cue in meta["cues"]] == [(label, "天亮了")]
    cues(_episode([line], kind="cutaway"))
    cues(_episode([{**line, "delivery": "dialogue"}], kind="cutaway"))
    assert jobs_seen == ["天亮了", "天亮了"]
    levels = [-24.0] * (5 * mix._BLOCKS)
    silent = _episode([], kind="cutaway", score=score)
    baseline = mix._envelope(silent, levels)[mix._BLOCKS]
    assert mix._envelope(spec, levels)[mix._BLOCKS] == pytest.approx(baseline * 10 ** (-10 / 20))
