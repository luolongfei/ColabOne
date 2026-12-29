"""Pronunciation is per occurrence and confined to H3 speech generation."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from common.comfyui import (
    COLABONE_DRAMA_READINGS,
    ColabOneShortDramaLine,
    ColabOneShortDramaSpec,
)
from server import short_drama as drama


def _episode(delivery="dialogue", **extra):
    return ColabOneShortDramaSpec.model_validate({
        "project_id": "visit", "title": "花巷", "quality": "draft",
        "shots": [{"shot_id": "s1", "seed": 18, "duration_seconds": 5,
                   "visual_prompt": "An empty flower stall.",
                   "dialogues": [{"speaker_name": "A", "text_primary": " 𠮷说银行门前有人横行。",
                                  "delivery": delivery, **extra}]}],
    })


def _hint(index=9, char="行", pinyin="xing2"):
    return dict(index=index, char=char, pinyin=pinyin)


@pytest.mark.parametrize("delivery", ["dialogue", "narration", "inner"])
def test_per_occurrence_readings_change_only_h3_audio_prompt(delivery):
    spec = _episode(delivery, readings=[_hint(), _hint(3, pinyin="hang2")])
    shot = spec.shots[0]
    snapshot = spec.model_dump()
    canonical = shot.dialogues[0].text_primary
    prompt = drama._prompt(spec, shot)
    assert prompt.count("<d>[Chinese] 𠮷说银航门前有人横形。</d>") == 1
    assert "4 hang2, 10 xing2" in prompt
    assert canonical == "𠮷说银行门前有人横行。"
    assert spec.model_dump() == snapshot
    default = _episode(delivery)
    assert f"<d>[Chinese] {canonical}</d>" in drama._prompt(default, default.shots[0])
    assert drama._take_key(spec, shot, [], [], "draft") != drama._take_key(default, default.shots[0], [], [], "draft")


def test_legacy_audio_cannot_mask_pronunciation_pickup(tmp_path):
    spec = _episode(readings=[_hint()])
    shot = spec.shots[0]
    old = drama._take_key(spec, shot, [], [], "draft", legacy=True)
    drama._cached_clip(tmp_path, old).write_bytes(b"old")
    assert drama._approved_draft(tmp_path, spec, shot, [], [], 81920) is None
    new = drama._cached_clip(tmp_path, drama._take_key(spec, shot, [], [], "draft"))
    new.write_bytes(b"new")
    assert drama._approved_draft(tmp_path, spec, shot, [], [], 81920) == new


@pytest.mark.parametrize("hints", [
    [_hint(8)], [_hint(30)], [_hint(-1)], [_hint(False)], [_hint("9")],
    [_hint(), _hint(pinyin="hang2")], [_hint(char="长")], [_hint(pinyin="xing1")],
    [_hint(pinyin="xing2</d>")], [dict(**_hint(), replacement="新")],
    [_hint(0, "𠮷", "ji2")], [_hint()] * 33,
])
def test_stale_or_untrusted_readings_are_rejected(hints):
    with pytest.raises(ValidationError):
        _episode(readings=hints)


def test_only_chinese_and_only_documented_readings():
    for lang in ("ja", "en"):
        with pytest.raises(ValidationError):
            _episode(readings=[_hint()], language=lang)
    for char, options in COLABONE_DRAMA_READINGS.items():
        for pinyin, spelling in options.items():
            line = ColabOneShortDramaLine(speaker_name="A", text_primary=char,
                                          readings=[_hint(0, char, pinyin)])
            text, guide = drama._speech_text(line)
            assert text == spelling and len(text) == 1 and pinyin in guide


def test_runtime_accepts_every_reading_offered_by_the_studio():
    source = Path(__file__).resolve().parents[1] / "frontend/src/colabOneDramaReadings.json"
    choices = json.loads(source.read_text(encoding="utf-8"))
    assert {char: set(values) for char, values in choices.items()} == {
        char: set(values) for char, values in COLABONE_DRAMA_READINGS.items()
    }
