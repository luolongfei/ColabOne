"""Offline tests for short-drama subtitle schema, forced alignment, ASS/SRT compiler, fonts, and delivery."""

from __future__ import annotations

import base64
import json
import shutil
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from common.comfyui import (
    ColabOneDramaSubtitleCue,
    ColabOneDramaSubtitles,
    ColabOneDramaSubtitleStyle,
    ColabOneDramaSubtitleWord,
    WorkflowRunRequest,
    colabone_short_drama_request,
    is_valid_colabone_font_bytes,
)
from server.comfyui import ColabOneComfyWorkflowStore
from server.short_drama import ColabOneShortDramaRunner
from server.short_drama_align import (
    COLABONE_ALIGNER_FILES,
    COLABONE_ALIGNER_REVISION,
    colabone_drama_align_shots,
    colabone_drama_estimate_shot_words,
    colabone_drama_segment_shot_cues,
)
from server.short_drama_subtitles import (
    COLABONE_ASS_TIMELINE_PREFIX,
    COLABONE_SUBTITLE_FONTS,
    colabone_build_drama_ass,
    colabone_build_drama_srt,
    colabone_drama_subtitle_text,
    colabone_extract_font_family_name,
    colabone_parse_drama_ass_timeline,
    colabone_stage_subtitle_font,
)


def _synthetic_sfnt(family: str, *, otf: bool = False) -> bytes:
    """Build a minimal valid TTF or OTF binary with a real OpenType 'name' table."""
    encoded = family.encode("utf-16-be")
    # name header (6 bytes) + 1 name record (12 bytes) + UTF-16BE string
    str_offset = 6 + 12
    name_table = (
        struct.pack(">HHH", 0, 1, str_offset)
        + struct.pack(">HHHHHH", 3, 1, 1033, 16, len(encoded), 0)
        + encoded
    )
    tag = b"OTTO" if otf else b"\x00\x01\x00\x00"
    header = struct.pack(">4sHHHH", tag, 1, 16, 0, 0)
    table_offset = 12 + 16
    directory = struct.pack(">4sIII", b"name", 0, table_offset, len(name_table))
    return header + directory + name_table


def _base_episode(
    *,
    quality: str = "draft",
    delivery: str = "",
    h3_confirmed: bool = False,
    subtitles: dict | None = None,
    dialogues: list[dict] | None = None,
) -> dict:
    return {
        "project_id": "sub_test",
        "title": "字幕测试短剧",
        "quality": quality,
        "delivery": delivery,
        "h3_confirmed": h3_confirmed,
        "aspect_ratio": "9:16",
        "style": "cinematic",
        "shots": [
            {
                "shot_id": "s1",
                "kind": "shot",
                "take": 1,
                "seed": 42,
                "duration_seconds": 4,
                "visual_prompt": "Rainy neon street medium shot",
                "dialogues": dialogues
                if dialogues is not None
                else [
                    {
                        "speaker_name": "林岚",
                        "text_primary": "今晚别回头，快走！",
                        "language": "zh",
                        "emotion_prompt": "urgent",
                    }
                ],
            }
        ],
        **({"subtitles": subtitles} if subtitles is not None else {}),
    }


def test_font_magic_validation_and_family_extraction():
    ttf = _synthetic_sfnt("My Studio Sans", otf=False)
    otf = _synthetic_sfnt("Cinema Serif Pro", otf=True)

    assert is_valid_colabone_font_bytes(ttf, "ttf")
    assert not is_valid_colabone_font_bytes(ttf, "otf")
    assert is_valid_colabone_font_bytes(otf, "otf")
    assert not is_valid_colabone_font_bytes(otf, "ttf")
    assert not is_valid_colabone_font_bytes(b"not-a-font-file", "ttf")
    assert not is_valid_colabone_font_bytes(b"\x00\x01\x00\x00\x00\x00" + b"\x00" * 20, "ttf")

    assert colabone_extract_font_family_name(ttf) == "My Studio Sans"
    assert colabone_extract_font_family_name(otf) == "Cinema Serif Pro"


def test_pinned_aligner_and_font_catalog_integrity():
    assert len(COLABONE_ALIGNER_REVISION) == 40
    assert "model.safetensors" in COLABONE_ALIGNER_FILES
    for fname, (size, digest) in COLABONE_ALIGNER_FILES.items():
        assert size > 0, fname
        assert len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), fname

    assert set(COLABONE_SUBTITLE_FONTS.keys()) == {
        "noto_sans_cjk",
        "noto_serif_cjk",
        "smiley_sans",
        "lxgw_wenkai",
        "zcool_kuaile",
    }
    for fid, meta in COLABONE_SUBTITLE_FONTS.items():
        assert meta["license"] == "SIL OFL 1.1", fid
        assert meta["size"] > 0 and len(meta["sha256"]) == 64, fid
        assert meta["url"].startswith("https://"), fid


def test_subtitle_schema_validates_custom_font_and_rejects_paid_repackage():
    font_hex = "a" * 32
    ep = _base_episode(
        quality="final",
        subtitles={
            "mode": "auto",
            "burn_in_final": True,
            "export_clean_master": True,
            "style": {
                "preset": "custom",
                "font_id": "custom",
                "custom_font": "input:pipeline.drama_font",
                "custom_font_name": "Studio Font",
                "primary_color": "#FFFFFF",
                "highlight_color": "#FFE047",
                "outline_color": "#111318",
            },
        },
    )
    req = WorkflowRunRequest(
        workflow_id="short-drama-h3",
        overrides={"pipeline.episode_json": json.dumps(ep, ensure_ascii=False)},
        inputs={"pipeline.drama_font": font_hex},
    )
    spec, ids = colabone_short_drama_request(req)
    assert spec.subtitles is not None
    assert font_hex in ids

    bad_paid = _base_episode(
        quality="final",
        delivery="h3_1080",
        h3_confirmed=True,
        subtitles={"mode": "auto", "repackage_only": True},
    )
    with pytest.raises(ValueError, match="官方付费再生成"):
        colabone_short_drama_request(
            WorkflowRunRequest(
                workflow_id="short-drama-h3",
                overrides={"pipeline.episode_json": json.dumps(bad_paid, ensure_ascii=False)},
                minimax_api_key="test-key",
                minimax_region="cn",
            )
        )


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("“我不是故意的。”", "我不是故意的"),
        ("《顾先生》……您能不能，买一束花？", "顾先生您能不能，买一束花"),
        ("，我全要， ,，快走！, \n！？\n 命只有一条。", "我全要，快走\n命只有一条"),
        ("… Wait ,  don’t go! \r\n«Oui, José.»", "Wait, dont go\nOui, José"),
        ("「ずっと、ここにいるよ！」", "ずっとここにいるよ"),
        ("♪♡️！ …，。\n+*#:；", ""),
    ],
)
def test_subtitle_only_allows_internal_commas(raw, expected):
    assert colabone_drama_subtitle_text(raw) == expected
    assert colabone_drama_subtitle_text(expected) == expected


@pytest.mark.parametrize("width,height,ass_size", [(480, 832, 54), (768, 1344, 86), (1080, 1920, 122)])
def test_portrait_default_scales_and_wraps_only_the_screen_copy(width, height, ass_size):
    ep = _base_episode(subtitles={"mode": "auto"})
    spec, _ = colabone_short_drama_request(
        WorkflowRunRequest(workflow_id="short-drama-h3", overrides={"pipeline.episode_json": json.dumps(ep)})
    )
    style = spec.subtitles.style
    assert style.font_id == "noto_sans_cjk"
    assert style.font_size == 84 and style.max_chars_per_line == 11 and style.margin_v_pct == 19
    cue = ColabOneDramaSubtitleCue(
        id="long", text="阿棠看着窗外，钟楼上的人已经走了。", start_ms=80, end_ms=3600,
        words=[
            ColabOneDramaSubtitleWord(text="阿棠看着窗外，", start_ms=80, end_ms=1400),
            ColabOneDramaSubtitleWord(text="钟楼上的人已经走了。", start_ms=1600, end_ms=3600, emphasis=True),
        ],
    )
    ass = colabone_build_drama_ass(
        [cue], style, width=width, height=height, font_family="Noto Sans CJK SC",
    )
    assert f"Style: ColabOneDrama,Noto Sans CJK SC,{ass_size}," in ass
    event = next(row for row in ass.splitlines() if row.startswith("Dialogue:"))
    assert r"阿棠看着窗外\N{\1c" in event and "钟楼上的人已经走了" in event
    parsed = colabone_parse_drama_ass_timeline(ass)
    assert parsed["cues"][0]["text"] == "阿棠看着窗外，钟楼上的人已经走了"
    assert parsed["cues"][0]["words"][1]["start_ms"] == 1600
    assert parsed["style"]["font_size"] == 84


def test_portrait_style_preserves_custom_size_and_landscape_defaults():
    def get_style(aspect, style):
        ep = _base_episode(subtitles={"mode": "auto", "style": style})
        ep["aspect_ratio"] = aspect
        spec, _ = colabone_short_drama_request(
            WorkflowRunRequest(workflow_id="short-drama-h3", overrides={"pipeline.episode_json": json.dumps(ep)})
        )
        return spec.subtitles.style

    assert get_style("16:9", {}) == ColabOneDramaSubtitleStyle()
    assert get_style("9:16", {"preset": "custom", "font_size": 76}).font_size == 76
    assert get_style("9:16", {"max_chars_per_line": 7}).max_chars_per_line == 7


def test_portrait_tail_counts_only_display_characters():
    words = [
        {"text": text, "start_ms": i * 180, "end_ms": (i + 1) * 180}
        for i, text in enumerate("阿棠你一直盯着外面在做什么？")
    ]
    cues = colabone_drama_segment_shot_cues("s1", 0, 3000, [{"words": words}], max_chars_per_line=11)
    assert [cue.text for cue in cues] == ["阿棠你一直盯着外面在做什么"]


def test_legacy_cue_words_follow_clean_text_without_retiming():
    cue = ColabOneDramaSubtitleCue(
        id="old", text="“雨会冷……”，，走！", start_ms=100, end_ms=2200,
        words=[
            ColabOneDramaSubtitleWord(text="雨会冷！", start_ms=100, end_ms=1350, emphasis=True),
            ColabOneDramaSubtitleWord(text="，", start_ms=1350, end_ms=1400),
            ColabOneDramaSubtitleWord(text="走……", start_ms=1490, end_ms=2200),
        ],
    )
    blank = cue.model_copy(update={"id": "blank", "text": "？！，"})
    stale = cue.model_copy(update={"id": "stale", "text": "阿棠。", "start_ms": 2400, "end_ms": 2800})
    cues = [blank, cue, stale]
    assert colabone_build_drama_srt(cues) == (
        "1\n00:00:00,100 --> 00:00:02,200\n雨会冷，走\n\n"
        "2\n00:00:02,400 --> 00:00:02,800\n阿棠\n"
    )
    ass = colabone_build_drama_ass(
        cues, ColabOneDramaSubtitleStyle(highlight_mode="karaoke_fill"),
        width=768, height=1344, font_family="Studio",
    )
    events = [line for line in ass.splitlines() if line.startswith("Dialogue:")]
    assert len(events) == 2
    assert "雨会冷，" in events[0] and "走" in events[0] and r"{\k14}" in events[0]
    assert events[1].endswith(",,阿棠")
    assert all(c not in ass for c in "。？！…“”")
    parsed = colabone_parse_drama_ass_timeline(ass)
    first, second = parsed["cues"]
    assert first["text"] == "雨会冷，走"
    assert first["words"] == [
        {"text": "雨会冷，", "start_ms": 100, "end_ms": 1350, "emphasis": True},
        {"text": "走", "start_ms": 1490, "end_ms": 2200, "emphasis": False},
    ]
    assert second["words"] == []
    legacy = COLABONE_ASS_TIMELINE_PREFIX + json.dumps({"cues": [c.model_dump() for c in cues]})
    assert colabone_parse_drama_ass_timeline(legacy)["cues"] == [first, second]
    assert cue.text == "“雨会冷……”，，走！" and cue.words[0].text == "雨会冷！"


def test_srt_and_ass_compile_escape_karaoke_and_roundtrip():
    cues = [
        ColabOneDramaSubtitleCue(
            id="s1_c01",
            shot_id="s1",
            speaker="林岚",
            text=r"别怕 {测试}\继续走",
            start_ms=250,
            end_ms=2450,
            language="zh",
            words=[
                ColabOneDramaSubtitleWord(text="别怕", start_ms=250, end_ms=900, emphasis=False),
                ColabOneDramaSubtitleWord(text="{测试}", start_ms=900, end_ms=1600, emphasis=True),
                ColabOneDramaSubtitleWord(text=r"\继续走", start_ms=1600, end_ms=2450, emphasis=False),
            ],
        )
    ]

    srt = colabone_build_drama_srt(cues)
    assert "00:00:00,250 --> 00:00:02,450" in srt
    assert "别怕 测试继续走" in srt

    for mode in ("none", "karaoke_fill", "karaoke_pop", "keyword"):
        style = ColabOneDramaSubtitleStyle(
            preset="custom",
            font_id="smiley_sans",
            font_size=60,
            primary_color="#FFFFFF",
            highlight_color="#FFE047",
            outline_color="#111318",
            bg_enabled=(mode == "keyword"),
            bg_opacity=0.7,
            margin_v_pct=20.0,
            highlight_mode=mode,
        )
        ass = colabone_build_drama_ass(
            cues,
            style,
            width=1080,
            height=1920,
            font_family="Smiley Sans",
            alignment_source="qwen3_forced_aligner",
            project_id="sub_test",
        )
        assert "PlayResX: 1080" in ass
        assert "PlayResY: 1920" in ass
        # Display punctuation is removed before adding generated ASS commands.
        assert "{测试}" not in ass and r"\继续走" not in ass
        assert "别怕 测试继续走" in ass
        if mode == "karaoke_fill":
            assert r"\kf" in ass
        elif mode == "karaoke_pop":
            assert r"\r\1c" in ass
            assert r"\fscx110\fscy110" in ass
        elif mode == "keyword":
            assert ",3," in ass  # BorderStyle=3 translucent box
        parsed = colabone_parse_drama_ass_timeline(ass)
        assert parsed is not None
        assert parsed["alignment_source"] == "qwen3_forced_aligner"
        assert len(parsed["cues"]) == 1
        assert parsed["cues"][0]["words"][1]["emphasis"] is True


def test_aligner_caching_segmentation_and_fallback(tmp_path, monkeypatch):
    clip = tmp_path / "clip1.mp4"
    clip.write_bytes(b"fake-clip-payload-001")
    ep = _base_episode(
        subtitles={"mode": "auto", "style": {"max_chars_per_line": 8}},
        dialogues=[
            {
                "speaker_name": "林岚",
                "text_primary": "今晚别回头，快往前面跑！",
                "language": "zh",
                "emotion_prompt": "",
            }
        ],
    )
    spec, _ = colabone_short_drama_request(
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps(ep, ensure_ascii=False)},
        )
    )

    # Mock WAV extraction so test runs 100% offline without needing real media.
    monkeypatch.setattr(
        "server.short_drama_align._extract_shot_wav",
        lambda task, ffmpeg, clip_path, dst_wav: dst_wav.write_bytes(b"RIFF") and dst_wav,
    )

    calls = 0

    def fake_runner(_task, _model_dir, jobs, _work):
        nonlocal calls
        calls += 1
        out = {}
        for j in jobs:
            chars = [c for c in j["text"] if not c.isspace()]
            out[j["key"]] = [
                {"text": c, "start_ms": 200 + i * 240, "end_ms": 200 + (i + 1) * 240}
                for i, c in enumerate(chars)
            ]
        return out

    cache_dir = tmp_path / "align-cache"
    models_dir = tmp_path / "models"
    work_dir = tmp_path / "work"
    work_dir.mkdir()

    cues1, src1 = colabone_drama_align_shots(
        None, "ffmpeg", spec, [clip], cache_dir=cache_dir, models_dir=models_dir, work=work_dir, align_runner=fake_runner
    )
    assert src1 == "qwen3_forced_aligner"
    assert calls == 1
    assert len(cues1) >= 2
    assert "".join(c.text for c in cues1).replace("，", "") == "今晚别回头快往前面跑"
    assert all("".join(w.text for w in c.words) == c.text for c in cues1)
    assert spec.shots[0].dialogues[0].text_primary == "今晚别回头，快往前面跑！"
    assert all(0 <= c.start_ms < c.end_ms <= 4000 for c in cues1)
    assert all(cues1[i - 1].end_ms <= cues1[i].start_ms for i in range(1, len(cues1)))

    # Second run hits per-shot cache without invoking align_runner again.
    cues2, src2 = colabone_drama_align_shots(
        None, "ffmpeg", spec, [clip], cache_dir=cache_dir, models_dir=models_dir, work=work_dir, align_runner=fake_runner
    )
    assert src2 == "qwen3_forced_aligner"
    assert calls == 1
    assert [c.text for c in cues2] == [c.text for c in cues1]

    # Failure cleanly falls back to deterministic proportional word timing.
    clip2 = tmp_path / "clip2.mp4"
    clip2.write_bytes(b"different-clip-payload-002")

    def failing_runner(_task, _model_dir, _jobs, _work):
        raise RuntimeError("simulated aligner error")

    cues3, src3 = colabone_drama_align_shots(
        None, "ffmpeg", spec, [clip2], cache_dir=cache_dir, models_dir=models_dir, work=work_dir, align_runner=failing_runner
    )
    assert src3 == "fallback"
    assert len(cues3) >= 1
    assert all(c.words and c.text == colabone_drama_subtitle_text(c.text) for c in cues3)


def test_store_custom_font_upload_and_stage_font(tmp_path):
    store = ColabOneComfyWorkflowStore(tmp_path, builtin_templates=[])
    valid_ttf = _synthetic_sfnt("Custom Drama Font", otf=False)
    rec = store.save_input("drama.ttf", base64.b64encode(valid_ttf).decode("ascii"))
    _, staged_path = store.input_file(rec["id"])
    assert staged_path.suffix == ".ttf"
    family, fonts_dir = colabone_stage_subtitle_font(
        None,
        ColabOneDramaSubtitleStyle(
            font_id="custom",
            custom_font=f"input_id:{rec['id']}",
            custom_font_name="Fallback Name",
        ),
        tmp_path / "fonts-cache",
        tmp_path / "work",
        custom_font_path=staged_path,
    )
    assert family == "Custom Drama Font"
    assert (fonts_dir / "custom_font.ttf").is_file()

    # Forged font magic bytes must be rejected.
    with pytest.raises(ValueError, match="字体文件格式无效"):
        store.save_input("evil.ttf", base64.b64encode(b"#!/bin/sh\necho nope").decode("ascii"))


def test_runner_draft_final_and_repackage_multi_artifact_delivery(tmp_path, monkeypatch):
    store = ColabOneComfyWorkflowStore(tmp_path / "root", builtin_templates=[])
    img_path = tmp_path / "ref.png"
    Image.new("RGB", (64, 64), (20, 30, 40)).save(img_path)
    img_rec = store.save_input("ref.png", base64.b64encode(img_path.read_bytes()).decode("ascii"))
    font_rec = store.save_input(
        "brand.ttf",
        base64.b64encode(_synthetic_sfnt("Brand Serif", otf=False)).decode("ascii"),
    )

    class _FakeTask:
        id = "task-sub-1"

        def __init__(self):
            import threading

            self.lock = threading.Lock()
            self.outputs = []
            self.notes = []

        def check(self):
            return None

        def update(self, **_kwargs):
            return None

        def note(self, msg, level="info"):
            self.notes.append((level, msg))

    h3_calls = 0

    class _FakeComfy:
        def __init__(self):
            self.store = store
            self.models_dir = tmp_path / "root" / "comfyui-models"
            self.io_in_dir = tmp_path / "root" / "io-in"
            self.io_in_dir.mkdir(parents=True, exist_ok=True)
            self.runtime = SimpleNamespace(
                root=tmp_path / "root",
                gpu_info=lambda: {"total_mib": 24576},
            )

        def is_running(self):
            return False

        def free_memory(self, **_kwargs):
            return None

        def ensure_template_ready(self, *_args, **_kwargs):
            return None

        def _upload_input_file(self, name, _path):
            return name

        def _execute_single_prompt(self, _task, _wf, _graph, *, output_dir, **_kwargs):
            nonlocal h3_calls
            h3_calls += 1
            out = Path(output_dir) / "raw.mp4"
            out.write_bytes(b"fake-raw-mp4")
            return [{"path": str(out)}]

    def fake_ffmpeg(cmd, _task, _log):
        dst = Path(cmd[-1])
        dst.write_bytes(b"fake-encoded-mp4-" + dst.name.encode("utf-8"))

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)
    monkeypatch.setattr("server.short_drama._run_ffmpeg_command", fake_ffmpeg)
    monkeypatch.setattr("server.short_drama_subtitles._run_ffmpeg_command", fake_ffmpeg)
    monkeypatch.setattr("server.short_drama_subtitles._probe_nvenc", lambda _ff: False)
    monkeypatch.setattr(
        "server.short_drama.colabone_drama_align_shots",
        lambda _task, _ff, spec, _clips, **_kw: (
            colabone_drama_segment_shot_cues(
                "s1", 0, 4000, colabone_drama_estimate_shot_words(spec.shots[0]), max_chars_per_line=12
            ),
            "qwen3_forced_aligner",
        ),
    )

    runner = ColabOneShortDramaRunner(_FakeComfy())
    wf = {"id": "short-drama-h3", "name": "短剧片场 · MiniMax H3"}

    # 1) Draft 480P with auto subtitles: clean master + .srt + .ass (no double MP4 burn-in by default).
    draft_ep = _base_episode(
        quality="draft",
        subtitles={
            "mode": "auto",
            "burn_in_draft": False,
            "burn_in_final": True,
            "export_clean_master": True,
            "style": {
                "preset": "custom",
                "font_id": "custom",
                "custom_font": f"input_id:{font_rec['id']}",
                "custom_font_name": "Brand Serif",
            },
        },
    )
    draft_ep["shots"][0]["start_keyframe"] = f"input_id:{img_rec['id']}"
    t1 = _FakeTask()
    draft_records = runner.run(
        t1,
        wf,
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps(draft_ep, ensure_ascii=False)},
        ),
    )
    assert h3_calls == 1
    draft_roles = [r["run_config"]["artifact_role"] for r in draft_records]
    assert draft_roles == ["clean_master", "subtitle_srt", "subtitle_ass"]

    # 2) Final 768P with auto subtitles: subtitled_master + clean_master + .srt + .ass.
    final_ep = {**draft_ep, "quality": "final"}
    t2 = _FakeTask()
    t2.id = "task-sub-2"
    final_records = runner.run(
        t2,
        wf,
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps(final_ep, ensure_ascii=False)},
        ),
    )
    assert h3_calls == 2
    final_roles = [r["run_config"]["artifact_role"] for r in final_records]
    assert final_roles == ["subtitled_master", "clean_master", "subtitle_srt", "subtitle_ass"]

    # 3) Zero-reshoot repackage_only with edited manual cues does NOT invoke H3 again!
    repack_ep = {
        **final_ep,
        "subtitles": {
            **final_ep["subtitles"],
            "repackage_only": True,
            "cues": [
                {
                    "id": "s1_m01",
                    "shot_id": "s1",
                    "speaker": "林岚",
                    "text": "手工修改后的台词！",
                    "start_ms": 300,
                    "end_ms": 2800,
                    "language": "zh",
                    "words": [
                        {"text": "手工", "start_ms": 300, "end_ms": 1100, "emphasis": True},
                        {"text": "修改后的台词！", "start_ms": 1100, "end_ms": 2800, "emphasis": False},
                    ],
                }
            ],
        },
    }
    t3 = _FakeTask()
    t3.id = "task-sub-3"
    repack_records = runner.run(
        t3,
        wf,
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps(repack_ep, ensure_ascii=False)},
        ),
    )
    assert h3_calls == 2  # Zero GPU reshoot!
    ass_rec = next(r for r in repack_records if r["extension"] == "ass")
    ass_text = (tmp_path / "root" / "comfyui-outputs" / f"{ass_rec['id']}.ass").read_text(encoding="utf-8")
    assert "手工修改后的台词" in ass_text and "！" not in ass_text
    srt_rec = next(r for r in repack_records if r["extension"] == "srt")
    srt_text = (tmp_path / "root" / "comfyui-outputs" / f"{srt_rec['id']}.srt").read_text(encoding="utf-8")
    assert srt_text.endswith("\n手工修改后的台词\n")
    assert "Brand Serif" in ass_text
    parsed = colabone_parse_drama_ass_timeline(ass_text)
    assert parsed is not None and parsed["alignment_source"] == "manual"

    # Removing subtitles should leave explicit evidence for clean retake frames.
    bare_ep = {k: v for k, v in draft_ep.items() if k != "subtitles"}
    t4 = _FakeTask()
    t4.id = "task-clean-4"
    bare, = runner.run(
        t4,
        wf,
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps(bare_ep, ensure_ascii=False)},
        ),
    )
    assert h3_calls == 2
    assert bare["run_config"]["artifact_role"] == "clean_master"
    assert bare["run_config"]["params"]["subtitle_burned_in"] is False
    assert final_records[0]["run_config"]["params"]["subtitle_burned_in"] is True


def test_repackage_only_reencodes_changed_title_card_without_gpu_reshoot(tmp_path, monkeypatch):
    store = ColabOneComfyWorkflowStore(tmp_path / "root", builtin_templates=[])
    card1_path = tmp_path / "card1.png"
    card2_path = tmp_path / "card2.png"
    Image.new("RGB", (64, 64), (16, 17, 22)).save(card1_path)
    Image.new("RGB", (64, 64), (240, 240, 245)).save(card2_path)
    ref_path = tmp_path / "ref.png"
    Image.new("RGB", (64, 64), (40, 50, 60)).save(ref_path)

    c1 = store.save_input("card1.png", base64.b64encode(card1_path.read_bytes()).decode("ascii"))
    c2 = store.save_input("card2.png", base64.b64encode(card2_path.read_bytes()).decode("ascii"))
    r1 = store.save_input("ref.png", base64.b64encode(ref_path.read_bytes()).decode("ascii"))
    font_rec = store.save_input(
        "cardfont.ttf",
        base64.b64encode(_synthetic_sfnt("Card Sans", otf=False)).decode("ascii"),
    )

    class _FakeTask:
        def __init__(self, tid: str):
            import threading

            self.id = tid
            self.lock = threading.Lock()
            self.outputs = []

        def check(self):
            return None

        def update(self, **_kwargs):
            return None

        def note(self, _msg, _level="info"):
            return None

    h3_calls = 0

    class _FakeComfy:
        def __init__(self):
            self.store = store
            self.models_dir = tmp_path / "root" / "comfyui-models"
            self.io_in_dir = tmp_path / "root" / "io-in"
            self.io_in_dir.mkdir(parents=True, exist_ok=True)
            self.runtime = SimpleNamespace(
                root=tmp_path / "root",
                gpu_info=lambda: {"total_mib": 24576},
            )

        def is_running(self):
            return False

        def free_memory(self, **_kwargs):
            return None

        def ensure_template_ready(self, *_args, **_kwargs):
            return None

        def _upload_input_file(self, name, _path):
            return name

        def _execute_single_prompt(self, _task, _wf, _graph, *, output_dir, **_kwargs):
            nonlocal h3_calls
            h3_calls += 1
            out = Path(output_dir) / "raw.mp4"
            out.write_bytes(b"fake-raw-mp4")
            return [{"path": str(out)}]

    def fake_ffmpeg(cmd, _task, _log):
        Path(cmd[-1]).write_bytes(b"fake-clip")

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)
    monkeypatch.setattr("server.short_drama._run_ffmpeg_command", fake_ffmpeg)
    monkeypatch.setattr("server.short_drama_subtitles._run_ffmpeg_command", fake_ffmpeg)
    monkeypatch.setattr("server.short_drama_subtitles._probe_nvenc", lambda _ff: False)
    monkeypatch.setattr(
        "server.short_drama.colabone_drama_align_shots",
        lambda _task, _ff, spec, _clips, **_kw: (
            colabone_drama_segment_shot_cues(
                "s1", 2000, 4000, colabone_drama_estimate_shot_words(spec.shots[1]), max_chars_per_line=12
            ),
            "qwen3_forced_aligner",
        ),
    )

    runner = ColabOneShortDramaRunner(_FakeComfy())
    wf = {"id": "short-drama-h3", "name": "短剧片场 · MiniMax H3"}
    ep = _base_episode(
        quality="final",
        subtitles={
            "mode": "auto",
            "burn_in_final": True,
            "export_clean_master": True,
            "style": {
                "preset": "custom",
                "font_id": "custom",
                "custom_font": f"input_id:{font_rec['id']}",
                "custom_font_name": "Card Sans",
            },
        },
    )
    ep["shots"] = [
        {
            "shot_id": "card1",
            "kind": "card",
            "take": 1,
            "seed": 1,
            "duration_seconds": 2,
            "visual_prompt": "五分钟前",
            "start_keyframe": f"input_id:{c1['id']}",
            "dialogues": [],
        },
        {**ep["shots"][0], "start_keyframe": f"input_id:{r1['id']}"},
    ]

    # First prove the video take on the draft pass. The final must shoot it once.
    runner.run(
        _FakeTask("draft"),
        wf,
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps({**ep, "quality": "draft"}, ensure_ascii=False)},
        ),
    )
    assert h3_calls == 1
    h3_calls = 0
    runner.run(
        _FakeTask("t1"),
        wf,
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps(ep, ensure_ascii=False)},
        ),
    )
    assert h3_calls == 1

    # Repackage after updating cardStyle (card PNG changed c1 -> c2): must NOT reshoot H3 or fail preflight!
    ep2 = json.loads(json.dumps(ep))
    ep2["shots"][0]["start_keyframe"] = f"input_id:{c2['id']}"
    ep2["subtitles"]["repackage_only"] = True
    recs = runner.run(
        _FakeTask("t2"),
        wf,
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps(ep2, ensure_ascii=False)},
        ),
    )
    assert h3_calls == 1
    assert any((r.get("run_config") or {}).get("artifact_role") == "subtitled_master" for r in recs)


def test_aligner_handles_heavy_cjk_punctuation_and_silent_cutaway_emits_no_empty_subs(tmp_path, monkeypatch):
    clip = tmp_path / "punct.mp4"
    clip.write_bytes(b"punct-clip")
    ep = _base_episode(
        subtitles={"mode": "auto", "style": {"max_chars_per_line": 12}},
        dialogues=[
            {
                "speaker_name": "林岚",
                "text_primary": "「啊！」别怕……快走！",
                "language": "zh",
                "emotion_prompt": "",
            }
        ],
    )
    spec, _ = colabone_short_drama_request(
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps(ep, ensure_ascii=False)},
        )
    )
    monkeypatch.setattr(
        "server.short_drama_align._extract_shot_wav",
        lambda _t, _f, _c, dst: dst.write_bytes(b"RIFF") and dst,
    )

    # Simulate real Qwen3-ForcedAligner output: ONLY spoken CJK characters (all punctuation stripped).
    def spoken_only_runner(_task, _model_dir, jobs, _work):
        out = {}
        for j in jobs:
            spoken = [c for c in j["text"] if c.isalnum()]
            out[j["key"]] = [
                {"text": c, "start_ms": 300 + i * 350, "end_ms": 300 + (i + 1) * 350}
                for i, c in enumerate(spoken)
            ]
        return out

    work_dir = tmp_path / "work"
    work_dir.mkdir()
    cues, src = colabone_drama_align_shots(
        None,
        "ffmpeg",
        spec,
        [clip],
        cache_dir=tmp_path / "cache",
        models_dir=tmp_path / "models",
        work=work_dir,
        align_runner=spoken_only_runner,
    )
    # Must stay on qwen3_forced_aligner (never false-fallback due to CJK punctuation!).
    assert src == "qwen3_forced_aligner"
    combined = "".join(c.text for c in cues)
    assert combined == "啊别怕快走"

    # Silent cutaway-only film must not emit empty .srt/.ass files.
    store = ColabOneComfyWorkflowStore(tmp_path / "silent_root", builtin_templates=[])
    img_path = tmp_path / "bg.png"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(img_path)
    img_rec = store.save_input("bg.png", base64.b64encode(img_path.read_bytes()).decode("ascii"))
    silent_ep = _base_episode(quality="draft", subtitles={"mode": "auto"}, dialogues=[])
    silent_ep["shots"][0]["kind"] = "cutaway"
    silent_ep["shots"][0]["start_keyframe"] = f"input_id:{img_rec['id']}"

    class _Task:
        id = "t-silent"

        def __init__(self):
            import threading

            self.lock = threading.Lock()
            self.outputs = []

        def check(self):
            return None

        def update(self, **_kw):
            return None

        def note(self, _m, _l="info"):
            return None

    class _Comfy:
        def __init__(self):
            self.store = store
            self.models_dir = tmp_path / "silent_root" / "comfyui-models"
            self.io_in_dir = tmp_path / "silent_root" / "io-in"
            self.io_in_dir.mkdir(parents=True, exist_ok=True)
            self.runtime = SimpleNamespace(
                root=tmp_path / "silent_root",
                gpu_info=lambda: {"total_mib": 24576},
            )

        def is_running(self):
            return False

        def free_memory(self, **_kw):
            return None

        def ensure_template_ready(self, *_a, **_kw):
            return None

        def _upload_input_file(self, name, _p):
            return name

        def _execute_single_prompt(self, _t, _w, _g, *, output_dir, **_kw):
            p = Path(output_dir) / "raw.mp4"
            p.write_bytes(b"mp4")
            return [{"path": str(p)}]

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)
    monkeypatch.setattr("server.short_drama._run_ffmpeg_command", lambda cmd, _t, _l: Path(cmd[-1]).write_bytes(b"mp4"))
    recs = ColabOneShortDramaRunner(_Comfy()).run(
        _Task(),
        {"id": "short-drama-h3", "name": "短剧片场 · MiniMax H3"},
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps(silent_ep, ensure_ascii=False)},
        ),
    )
    assert len(recs) == 1
    assert recs[0]["kind"] == "video"


def _sim_ffmpeg_av_get_token(text: str, stop_chars: str) -> tuple[str, str]:
    """Faithful simulation of FFmpeg av_get_token (Level 1 / Level 2 parser)."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n and text[i] not in stop_chars:
        ch = text[i]
        if ch == "'":
            i += 1
            while i < n and text[i] != "'":
                out.append(text[i])
                i += 1
            if i < n and text[i] == "'":
                i += 1
        elif ch == "\\":
            i += 1
            if i < n:
                out.append(text[i])
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out), text[i:]


def test_ffmpeg_ass_filter_escaping_handles_apostrophe_equals_and_delimiters():
    from server.short_drama_subtitles import _escape_ffmpeg_filter_path, build_colabone_ass_burn_vf

    tricky_ass = Path(r"/Users/o'neil/ep=1,take;2[final]:v1/sub.ass")
    tricky_fonts = Path(r"/Users/o'neil/fonts=a,b;c[0]:d")
    vf = build_colabone_ass_burn_vf(tricky_ass, tricky_fonts)
    assert vf.startswith("ass=filename=")
    assert ":fontsdir=" in vf
    # Must NOT wrap values in single quotes containing backslash-escaped apostrophes.
    assert "ass='" not in vf and "fontsdir='" not in vf

    # Simulate FFmpeg Level-1 (graphparser) then Level-2 (av_opt_set_from_string).
    filter_name, rest = _sim_ffmpeg_av_get_token(vf, "=,;[\n")
    assert filter_name == "ass" and rest.startswith("=")
    l1_args, trailing = _sim_ffmpeg_av_get_token(rest[1:], ",;[\n")
    assert trailing == ""

    key1, rem = _sim_ffmpeg_av_get_token(l1_args, "=:")
    assert key1 == "filename" and rem.startswith("=")
    val1, rem = _sim_ffmpeg_av_get_token(rem[1:], ":")
    assert rem.startswith(":")
    key2, rem = _sim_ffmpeg_av_get_token(rem[1:], "=:")
    assert key2 == "fontsdir" and rem.startswith("=")
    val2, rem = _sim_ffmpeg_av_get_token(rem[1:], ":")
    assert rem == ""

    assert val1 == str(tricky_ass).replace("\\", "/")
    assert val2 == str(tricky_fonts).replace("\\", "/")
    assert _escape_ffmpeg_filter_path(Path("C:\\o'neil\\a=b\\sub.ass")).startswith("C\\\\:/")


def test_karaoke_fill_cumulative_centisecond_tracking_prevents_drift():
    import re

    # 20 consecutive 44 ms words = 880 ms total; independent per-word rounding would emit 20*4 = 80 cs (-80 ms drift).
    words_44 = [
        ColabOneDramaSubtitleWord(text="字", start_ms=i * 44, end_ms=(i + 1) * 44)
        for i in range(20)
    ]
    cue_44 = ColabOneDramaSubtitleCue(
        id="c44", shot_id="s1", speaker="甲", text="字" * 20, start_ms=0, end_ms=880, language="zh", words=words_44,
    )
    ass_44 = colabone_build_drama_ass(
        [cue_44], ColabOneDramaSubtitleStyle(highlight_mode="karaoke_fill"),
        width=1920, height=1080, font_family="Studio",
    )
    ev_44 = next(ln for ln in ass_44.splitlines() if ln.startswith("Dialogue:"))
    kf_44 = [int(v) for v in re.findall(r"\\kf(\d+)", ev_44)]
    assert len(kf_44) == 20
    assert sum(kf_44) == 88

    # 20 consecutive 45 ms words = 900 ms total; independent rounding would emit 20*5 = 100 cs (+100 ms drift).
    words_45 = [
        ColabOneDramaSubtitleWord(text="词", start_ms=i * 45, end_ms=(i + 1) * 45)
        for i in range(20)
    ]
    cue_45 = ColabOneDramaSubtitleCue(
        id="c45", shot_id="s1", speaker="甲", text="词" * 20, start_ms=0, end_ms=900, language="zh", words=words_45,
    )
    ass_45 = colabone_build_drama_ass(
        [cue_45], ColabOneDramaSubtitleStyle(highlight_mode="karaoke_fill"),
        width=1920, height=1080, font_family="Studio",
    )
    ev_45 = next(ln for ln in ass_45.splitlines() if ln.startswith("Dialogue:"))
    kf_45 = [int(v) for v in re.findall(r"\\kf(\d+)", ev_45)]
    assert len(kf_45) == 20
    assert sum(kf_45) == 90


def test_dense_fallback_and_near_end_cues_never_invert_or_bleed_across_shots(tmp_path, monkeypatch):
    from server.short_drama_align import colabone_drama_estimate_shot_words

    # 1. Dense 60-char speech in a 2-second shot must never saturate w_cursor or invert/drop trailing cues.
    dense_text = "这是一段语速非常快的密集台词需要切分成多个字幕块并且绝对不能在镜头末尾发生反转丢弃或者越界溢出到下一镜"
    ep = _base_episode(
        subtitles={"mode": "auto", "style": {"max_chars_per_line": 10}},
        dialogues=[{"speaker_name": "林岚", "text_primary": dense_text, "language": "zh", "emotion_prompt": ""}],
    )
    ep["shots"][0]["duration_seconds"] = 2
    ep["shots"].append({
        **ep["shots"][0],
        "shot_id": "s2",
        "dialogues": [{"speaker_name": "周延", "text_primary": "第二镜紧接着开口不能重叠", "language": "zh", "emotion_prompt": ""}],
    })
    spec, _ = colabone_short_drama_request(
        WorkflowRunRequest(
            workflow_id="short-drama-h3",
            overrides={"pipeline.episode_json": json.dumps(ep, ensure_ascii=False)},
        )
    )
    groups = colabone_drama_estimate_shot_words(spec.shots[0])
    cues = colabone_drama_segment_shot_cues("s1", 0, 2000, groups, max_chars_per_line=10)
    assert len(cues) >= 5
    for idx, cue in enumerate(cues):
        assert 0 <= cue.start_ms < cue.end_ms <= 2000
        if idx > 0:
            assert cue.start_ms >= cues[idx - 1].end_ms
    # Zero dropped cues when building SRT.
    srt = colabone_build_drama_srt(cues)
    assert srt.count("-->") == len(cues)

    # 2. Multi-shot alignment with overlapping near-EOF timestamps keeps strict cross-shot monotonicity.
    clip1, clip2 = tmp_path / "c1.mp4", tmp_path / "c2.mp4"
    clip1.write_bytes(b"clip1")
    clip2.write_bytes(b"clip2")
    monkeypatch.setattr(
        "server.short_drama_align._extract_shot_wav",
        lambda _t, _f, _c, dst: dst.write_bytes(b"RIFF") and dst,
    )

    def near_end_runner(_task, _model_dir, jobs, _work):
        out = {}
        for j in jobs:
            chars = [c for c in j["text"] if c.isalnum()]
            # Deliberately pile every token into the last 30 ms of the 2000 ms shot.
            out[j["key"]] = [{"text": c, "start_ms": 1975, "end_ms": 1995} for c in chars]
        return out

    work_dir = tmp_path / "work_dense"
    work_dir.mkdir()
    all_cues, _ = colabone_drama_align_shots(
        None,
        "ffmpeg",
        spec,
        [clip1, clip2],
        cache_dir=tmp_path / "cache_dense",
        models_dir=tmp_path / "models_dense",
        work=work_dir,
        align_runner=near_end_runner,
    )
    assert all_cues
    for idx, cue in enumerate(all_cues):
        assert 0 <= cue.start_ms < cue.end_ms <= 4000
        if idx > 0:
            assert cue.start_ms >= all_cues[idx - 1].end_ms
    assert all(c.end_ms <= 2000 for c in all_cues if c.shot_id == "s1")
    assert all(c.start_ms >= 2000 for c in all_cues if c.shot_id == "s2")
