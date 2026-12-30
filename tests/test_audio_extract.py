"""100% offline tests for ColabOne Universal Audio, Instrument, Gender & Character Extraction."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from common.comfyui import (
    ColabOneAudioExtractProbeRequest,
    ColabOneAudioExtractSam3PreviewRequest,
    ColabOneAudioExtractSpec,
    ColabOneAudioExtractUploadChunkRequest,
    ColabOneAudioExtractUploadFinishRequest,
    ColabOneAudioExtractUploadInitRequest,
    ColabOneAudioExtractVisualPrompt,
    ComfyCatalog,
    WorkflowRunRequest,
)
from server.audio_extract import (
    ColabOneAudioExtractRunner,
    _write_wav_mono_float,
    align_and_ensemble_waveforms,
    crossfade_stitch_pcm,
    estimate_pitch_gender,
    merge_window_speaker_embeddings,
    plan_sliding_windows,
    resolve_audio_extract_plan,
    select_golden_voice_clip,
)
from server.audio_extract_engines import COLABONE_AUDIO_EXTRACT_MODELS


def _make_sine(freq_hz: float, duration_sec: float, sr: int = 16000, amp: float = 0.4) -> list[float]:
    n = int(sr * duration_sec)
    return [amp * math.sin(2.0 * math.pi * freq_hz * (i / sr)) for i in range(n)]


def test_catalog_contains_valid_audio_extract_studio():
    raw = json.loads(Path("catalog/comfyui.json").read_text("utf-8"))
    cat = ComfyCatalog.model_validate(raw)
    tpl = next((t for t in cat.templates if t.id == "audio-extract-studio"), None)
    assert tpl is not None
    assert tpl.pipeline is not None
    assert tpl.pipeline.kind == "audio_extract"
    assert tpl.commercial_ok is False
    keys = {f.key for f in tpl.fields}
    for required_key in (
        "pipeline.scene_mode",
        "pipeline.quality_tier",
        "pipeline.extraction_targets",
        "pipeline.gender_filter",
        "pipeline.target_ref_audio",
        "pipeline.media_input_id",
        "pipeline.visual_prompt_json",
    ):
        assert required_key in keys


def test_audio_extract_spec_and_visual_prompt_validation():
    spec = ColabOneAudioExtractSpec(start_sec=10.0, end_sec=35.5)
    assert spec.quality_tier == "ceiling_ensemble"
    with pytest.raises(ValueError):
        ColabOneAudioExtractSpec(start_sec=20.0, end_sec=10.0)
    with pytest.raises(ValueError):
        ColabOneAudioExtractVisualPrompt(mode="sam3_canvas", box=[0.6, 0.2, 0.4, 0.8])
    with pytest.raises(ValueError):
        ColabOneAudioExtractSam3PreviewRequest(media_input_id="a" * 32, frame_sec=1.0)


def test_sliding_windows_and_hann_crossfade_stitch():
    wins = plan_sliding_windows(130.0, window_sec=45.0, overlap_sec=5.0)
    assert len(wins) >= 3
    assert wins[0]["start"] == 0.0
    assert wins[-1]["end"] == 130.0
    for i in range(1, len(wins)):
        assert wins[i]["start"] < wins[i - 1]["end"]

    # Stitch two overlapping sine chunks; boundary must match continuous sine seamlessly
    sr = 8000
    full = _make_sine(220.0, 2.0, sr=sr, amp=0.5)
    ov = 800
    c1 = full[: 8000 + ov]
    c2 = full[8000:]
    stitched = crossfade_stitch_pcm([c1, c2], ov)
    assert len(stitched) == len(full)
    max_err = max(abs(a - b) for a, b in zip(stitched, full))
    assert max_err < 1e-6


def test_align_and_ensemble_waveforms_recovers_lag():
    sr = 8000
    sig = _make_sine(180.0, 0.5, sr=sr, amp=0.5)
    lag = 14
    shifted = sig[lag:] + [0.0] * lag
    blended, detected_lag = align_and_ensemble_waveforms(sig, shifted, max_lag_samples=32, weight_primary=0.5)
    assert detected_lag == lag
    # In the aligned interior region, blended signal matches original cleanly
    interior_err = max(abs(blended[i] - sig[i]) for i in range(64, len(sig) - 64))
    assert interior_err < 1e-5


def test_cross_window_speaker_reconciliation_prevents_id_drift():
    emb_a = [1.0, 0.05, 0.0, 0.0]
    emb_b = [0.0, 1.0, 0.04, 0.0]
    emb_c = [0.0, 0.0, 1.0, 0.02]
    tracks = [
        {"window_index": 0, "local_speaker": "SPK_0", "embedding": emb_a, "duration_sec": 12.0},
        {"window_index": 0, "local_speaker": "SPK_1", "embedding": emb_b, "duration_sec": 10.0},
        {"window_index": 1, "local_speaker": "SPK_X", "embedding": [0.02, 0.99, 0.05, 0.0], "duration_sec": 11.0},
        {"window_index": 1, "local_speaker": "SPK_Y", "embedding": [0.99, 0.04, 0.01, 0.0], "duration_sec": 9.0},
        {"window_index": 2, "local_speaker": "SPK_0", "embedding": emb_c, "duration_sec": 8.0},
        {"window_index": 2, "local_speaker": "SPK_1", "embedding": emb_a, "duration_sec": 7.0},
    ]
    mapping = merge_window_speaker_embeddings(tracks, similarity_threshold=0.8)
    assert mapping[(0, "SPK_0")] == mapping[(1, "SPK_Y")] == mapping[(2, "SPK_1")]
    assert mapping[(0, "SPK_1")] == mapping[(1, "SPK_X")]
    assert mapping[(2, "SPK_0")] not in (mapping[(0, "SPK_0")], mapping[(0, "SPK_1")])


def test_pitch_gender_and_golden_clip_selector():
    sr = 16000
    male = _make_sine(115.0, 1.2, sr=sr, amp=0.35)
    female = _make_sine(240.0, 1.2, sr=sr, amp=0.35)
    gm = estimate_pitch_gender(male, sr)
    gf = estimate_pitch_gender(female, sr)
    assert gm["gender"] == "male" and 105.0 <= gm["f0_median_hz"] <= 125.0
    assert gf["gender"] == "female" and 225.0 <= gf["f0_median_hz"] <= 255.0

    # Construct 24s audio: 0-8s overlap, 8-10s silence, 10-18s crystal-clear single speaker, 18-24s silence
    pcm = (
        _make_sine(210.0, 8.0, sr=sr, amp=0.2)
        + [0.0005] * (sr * 2)
        + _make_sine(210.0, 8.0, sr=sr, amp=0.22)
        + [0.0005] * (sr * 6)
    )
    segs = [{"start": 0.0, "end": 8.0}, {"start": 10.0, "end": 18.0}]
    golden = select_golden_voice_clip(pcm, sr, segs, overlap_segments=[(0.0, 8.0)], min_sec=5.0, max_sec=10.0)
    assert 9.5 <= golden["start_sec"] <= 12.5
    assert golden["overlap_ratio"] == 0.0


def test_resolve_audio_extract_plan_gated_fallbacks_and_ceiling():
    spec_text = ColabOneAudioExtractSpec(
        scene_mode="universal_prompt",
        extraction_targets="text_prompt_sound",
        text_prompt="guzheng playing",
        quality_tier="ceiling_ensemble",
    )
    plan_no_tok = resolve_audio_extract_plan(spec_text, vram_mib=24576, hf_token_present=False)
    assert "flowsep_text_fallback" in plan_no_tok["stages"]
    assert len(plan_no_tok["advisories"]) >= 1

    plan_with_tok = resolve_audio_extract_plan(spec_text, vram_mib=40960, hf_token_present=True)
    assert "sam_audio_text" in plan_with_tok["stages"]
    assert plan_with_tok["sam_model_repo"] == "facebook/sam-audio-large"
    assert plan_with_tok["sam_predict_spans"] is True
    assert plan_with_tok["sam_reranking_candidates"] == 8

    spec_vis = ColabOneAudioExtractSpec(
        scene_mode="universal_prompt",
        extraction_targets="visual_sam3_audio",
    )
    with pytest.raises(ValueError):
        resolve_audio_extract_plan(spec_vis, has_video_stream=False)
    plan_vis = resolve_audio_extract_plan(spec_vis, vram_mib=40960, hf_token_present=True, has_video_stream=True)
    assert plan_vis["sam_model_repo"] == "facebook/sam-audio-large-tv"


def test_chunked_upload_dedup_validation_and_fake_worker_run(tmp_path: Path):
    saved_records: list[dict] = []

    class FakeStore:
        def save_output_file(self, *, src_path, workflow_id, workflow_name, filename, elapsed, task_id, run_config=None):
            rec = {
                "id": f"out_{len(saved_records) + 1:04d}",
                "workflow_id": workflow_id,
                "workflow_name": workflow_name,
                "filename": filename,
                "kind": "audio",
                "mime": "audio/wav",
                "size": Path(src_path).stat().st_size,
                "task_id": task_id,
                "run_config": run_config or {},
            }
            saved_records.append(rec)
            return rec

    fake_comfy = SimpleNamespace(
        root=tmp_path,
        store=FakeStore(),
        log=lambda *a, **k: None,
        gpu_vram_mib=lambda: 24576,
        mark_native_pack_ready=lambda wid: None,
    )
    runner = ColabOneAudioExtractRunner(fake_comfy)

    # Create a real tiny 16kHz WAV file and upload it in 2 chunks
    src_wav = tmp_path / "sample.wav"
    _write_wav_mono_float(src_wav, _make_sine(120.0, 6.0, sr=16000, amp=0.3), 16000)
    raw_bytes = src_wav.read_bytes()
    sha = hashlib.sha256(raw_bytes).hexdigest()

    init = runner.init_chunk_upload(
        ColabOneAudioExtractUploadInitRequest(filename="demo_clip.wav", total_size=len(raw_bytes), sha256=sha)
    )
    assert init["ok"] is True and init["already_exists"] is False
    uid = init["upload_id"]
    mid = len(raw_bytes) // 2
    runner.append_chunk_upload(
        ColabOneAudioExtractUploadChunkRequest(upload_id=uid, offset=0, data=base64.b64encode(raw_bytes[:mid]).decode())
    )
    # Non-contiguous offset must fail
    with pytest.raises(ValueError):
        runner.append_chunk_upload(
            ColabOneAudioExtractUploadChunkRequest(upload_id=uid, offset=0, data=base64.b64encode(b"abcd").decode())
        )
    runner.append_chunk_upload(
        ColabOneAudioExtractUploadChunkRequest(upload_id=uid, offset=mid, data=base64.b64encode(raw_bytes[mid:]).decode())
    )
    fin = runner.finish_chunk_upload(ColabOneAudioExtractUploadFinishRequest(upload_id=uid, sha256=sha))
    assert fin["ok"] is True and fin["media_input_id"] == uid

    # Second init with identical SHA-256 deduplicates immediately
    dedup = runner.init_chunk_upload(
        ColabOneAudioExtractUploadInitRequest(filename="demo_clip_copy.wav", total_size=len(raw_bytes), sha256=sha)
    )
    assert dedup["already_exists"] is True and dedup["media_input_id"] == uid

    # Mock run_worker & ffmpeg helpers to verify full 4-stage pipeline offline
    def fake_run_worker(worker_kind, job, **kwargs):
        action = job.get("action")
        out_dir = Path(job.get("output_dir") or tmp_path / "wout")
        out_dir.mkdir(parents=True, exist_ok=True)
        if worker_kind == "audio_sep":
            if action == "bandit_3stem":
                sp = out_dir / "speech.wav"
                mu = out_dir / "music.wav"
                shutil.copy2(job["input_path"], sp)
                shutil.copy2(job["input_path"], mu)
                return {"ok": True, "stems": {"speech": str(sp), "music": str(mu)}}
            if action == "roformer_vocals":
                v = out_dir / "vocals.wav"
                shutil.copy2(job["input_path"], v)
                return {"ok": True, "stems": {"vocals": str(v)}}
            if action == "dereverb":
                nr = out_dir / "noreverb.wav"
                shutil.copy2(job["input_path"], nr)
                return {"ok": True, "stems": {"noreverb": str(nr)}}
            if action in ("clearvoice_se48k", "clearvoice_sr48k"):
                o = out_dir / f"{action}.wav"
                shutil.copy2(job["input_path"], o)
                return {"ok": True, "files": [str(o)]}
        if worker_kind == "audio_diar" and action == "diarize_and_cluster":
            return {
                "ok": True,
                "segments": [{"start": 0.0, "end": 6.0, "speaker": "SPEAKER_00", "overlap": False}],
                "speakers": {
                    "SPEAKER_00": {
                        "speaker": "SPEAKER_00",
                        "duration_sec": 6.0,
                        "turn_count": 1,
                        "embedding": [1.0, 0.0, 0.0],
                        "gender": "male",
                        "f0_median_hz": 120.0,
                    }
                },
            }
        if worker_kind == "audio_asr":
            return {
                "ok": True,
                "results": {
                    it["id"]: {"text": "你好，这是测试干声台词。", "language": "zh", "emotion": "happy"}
                    for it in job.get("items") or []
                },
            }
        return {"ok": True}

    task = SimpleNamespace(id="task_audio_01", progress=0.0, message="", cancelled=False, check=lambda: None, note=lambda m: None)
    wf = {"id": "audio-extract-studio", "name": "万能声音与角色干声提取"}
    req = WorkflowRunRequest(
        workflow_id="audio-extract-studio",
        overrides={
            "pipeline.scene_mode": "anime_voice",
            "pipeline.quality_tier": "ceiling_ensemble",
            "pipeline.extraction_targets": "all_stems_and_speakers",
            "pipeline.media_input_id": uid,
            "pipeline.media_filename": "demo_clip.wav",
            "pipeline.auto_asr_golden": True,
        },
    )

    with (
        patch.object(runner.env_mgr, "run_worker", side_effect=fake_run_worker),
        patch.object(runner, "_ffprobe_media", return_value={"duration_sec": 6.0, "has_video": False, "has_audio": True, "width": 0, "height": 0, "fps": 25.0, "sample_rate": 16000, "channels": 1}),
        patch.object(runner, "_ffmpeg_extract_audio_and_clip", side_effect=lambda mp, wd, **kw: (src_wav, None)),
        patch.object(runner, "_transcode_final_audio", side_effect=lambda s, d, fmt: (d.parent.mkdir(parents=True, exist_ok=True), shutil.copy2(s, d), d)[2]),
        patch.object(runner, "_slice_audio", side_effect=lambda s, d, a, b: (shutil.copy2(s, d), d)[1]),
    ):
        outputs = runner.run(task, wf, req, [])

    assert len(outputs) >= 4
    golden_outputs = [
        o for o in outputs if (o.get("run_config") or {}).get("audio_extract_stem", {}).get("is_golden_clip")
    ]
    assert len(golden_outputs) == 1
    g_stem = golden_outputs[0]["run_config"]["audio_extract_stem"]
    assert g_stem["ref_text"] == "你好，这是测试干声台词。"
    assert g_stem["language"] == "zh"
    assert g_stem["emotion"] == "happy"
    assert g_stem["gender"] == "male"

    # Cache inspection & cleanup
    cache_info = runner.inspect_model_cache()
    assert cache_info["ok"] is True
    assert cache_info["total_bytes"] >= len(raw_bytes)
    cleared = runner.clear_model_cache(["audio_extract_uploads"])
    assert "audio_extract_uploads" in cleared["cleared_groups"]
    assert len(COLABONE_AUDIO_EXTRACT_MODELS) >= 14


def test_cross_scope_upload_dedup_isolation_and_segment_merge(tmp_path):
    """Ensure a share guest CANNOT dedup-claim a host upload via SHA-256, and overlap segments merge cleanly."""
    from server.audio_extract import merge_speaker_segments

    fake_comfy = SimpleNamespace(root=tmp_path, store=None, log=lambda *a, **k: None)
    runner = ColabOneAudioExtractRunner(fake_comfy)
    raw = b"RIFF" + b"\x00" * 64 + b"WAVE"
    sha = hashlib.sha256(raw).hexdigest()

    host_init = runner.init_chunk_upload(
        ColabOneAudioExtractUploadInitRequest(
            filename="host_secret.wav", total_size=len(raw), sha256=sha, owner_scope="host"
        )
    )
    runner.append_chunk_upload(
        ColabOneAudioExtractUploadChunkRequest(
            upload_id=host_init["upload_id"], offset=0, data=base64.b64encode(raw).decode()
        )
    )
    host_fin = runner.finish_chunk_upload(
        ColabOneAudioExtractUploadFinishRequest(upload_id=host_init["upload_id"], sha256=sha)
    )
    host_mid = host_fin["media_input_id"]

    # Same host scope deduplicates cleanly
    host_again = runner.init_chunk_upload(
        ColabOneAudioExtractUploadInitRequest(
            filename="host_copy.wav", total_size=len(raw), sha256=sha, owner_scope="host"
        )
    )
    assert host_again["already_exists"] is True
    assert host_again["media_input_id"] == host_mid

    # Different share guest scope MUST NOT reuse host's media_input_id
    guest_init = runner.init_chunk_upload(
        ColabOneAudioExtractUploadInitRequest(
            filename="probe.wav", total_size=len(raw), sha256=sha, owner_scope="share:23456789abcd"
        )
    )
    assert guest_init["already_exists"] is False
    assert guest_init["upload_id"] != host_mid

    # Merge overlapping same-speaker intervals across sliding windows
    merged = merge_speaker_segments(
        [
            {"start": 40.0, "end": 45.0, "overlap": False},
            {"start": 42.0, "end": 48.5, "overlap": True},
            {"start": 10.0, "end": 15.0, "overlap": False},
        ]
    )
    assert len(merged) == 2
    assert merged[0]["start"] == 10.0 and merged[0]["end"] == 15.0
    assert merged[1]["start"] == 40.0 and merged[1]["end"] == 48.5 and merged[1]["overlap"] is True

    # Verify clearing audio_extract_uploads also clears in-memory completed upload table
    runner.clear_model_cache(["audio_extract_uploads"])
    assert not runner._completed_uploads


def test_audio_separator_worker_normalizes_spaced_noreverb_stem_names():
    """Ensure '(No Reverb)' and '(Dry)' parenthesized stem tags normalize to 'noreverb'."""
    from server.audio_extract_worker_sep import AUDIO_EXTRACT_SEP_WORKER_BODY

    assert '"noreverb": "noreverb"' in AUDIO_EXTRACT_SEP_WORKER_BODY
    assert '"dry": "noreverb"' in AUDIO_EXTRACT_SEP_WORKER_BODY
    assert 're.sub(r"[\\s_\\-]+", "", tok)' in AUDIO_EXTRACT_SEP_WORKER_BODY
    assert 'os.environ.get("HF_TOKEN")' in AUDIO_EXTRACT_SEP_WORKER_BODY


def test_audio_separator_chained_stem_tags_and_clean_staging(tmp_path: Path):
    """A09-1: Chained Stage 2/3 separation must classify newest stem tag and stage clean input name."""
    import sys
    import types
    from server.audio_extract_worker_sep import AUDIO_EXTRACT_SEP_WORKER_BODY

    ns: dict = {}
    exec(compile(AUDIO_EXTRACT_SEP_WORKER_BODY, "audio_extract_worker_sep.py", "exec"), ns)
    classify = ns["_classify_separator_stem"]
    run_sep = ns["_run_audio_separator"]

    # Rightmost parenthesized stem tag always wins even if an inherited Stage 1 tag is present.
    assert classify(Path("source_48k_(Speech)_bandit_(Vocals)_mel_roformer.wav")) == "vocals"
    assert classify(Path("source_48k_(Speech)_bandit_(Instrumental)_mel_roformer.wav")) == "instrumental"
    assert classify(Path("source_48k_(Speech)_bandit_(No Reverb)_dereverb.wav")) == "noreverb"
    assert classify(Path("source_48k_(Vocals)_sw6_(Male)_chorus.wav")) == "male"
    assert classify(Path("source_48k_(Vocals)_sw6_(Female)_chorus.wav")) == "female"
    assert classify(Path("source_48k_(Speech)_bandit_(No Crowd)_crowd.wav")) == "other"

    # _run_audio_separator stages a clean _input.wav symlink/link/copy and removes it afterward.
    stage1_wav = tmp_path / "source_48k_(Speech)_checkpoint-multi_fixed.wav"
    stage1_wav.write_bytes(b"RIFF" + b"\x00" * 32)
    out_dir = tmp_path / "stage2_out"
    seen_inputs: list[Path] = []

    class FakeSeparator:
        def __init__(self, *, output_dir, **kwargs):
            self.output_dir = Path(output_dir)

        def load_model(self, model_filename):
            self.model_filename = model_filename

        def separate(self, inp):
            inp_p = Path(inp)
            seen_inputs.append(inp_p)
            assert "(" not in inp_p.name and ")" not in inp_p.name
            v = self.output_dir / f"{inp_p.stem}_(Vocals)_roformer.wav"
            i = self.output_dir / f"{inp_p.stem}_(Instrumental)_roformer.wav"
            v.write_bytes(b"V")
            i.write_bytes(b"I")
            return [str(v), str(i)]

    fake_pkg = types.ModuleType("audio_separator")
    fake_sub = types.ModuleType("audio_separator.separator")
    fake_sub.Separator = FakeSeparator
    fake_pkg.separator = fake_sub
    with patch.dict(sys.modules, {"audio_separator": fake_pkg, "audio_separator.separator": fake_sub}):
        stems = run_sep(stage1_wav, "mel_roformer.ckpt", tmp_path / "models", out_dir)

    assert len(seen_inputs) == 1
    assert not (out_dir / "_input.wav").exists()
    assert not (out_dir / "_input.wav").is_symlink()
    assert "vocals" in stems and "instrumental" in stems


def test_audio_extract_workers_emit_json_progress_and_runner_parses_dict(tmp_path: Path):
    """A09-2 & A09-7: All 4 workers emit COLABONE_PROGRESS JSON; run_worker parses dict without KeyError."""
    import sys
    from server.audio_extract_engines import ColabOneAudioExtractEnvManager
    from server.audio_extract_worker_asr import AUDIO_EXTRACT_ASR_WORKER_BODY
    from server.audio_extract_worker_diar import AUDIO_EXTRACT_DIAR_WORKER_BODY
    from server.audio_extract_worker_sam import AUDIO_EXTRACT_SAM_WORKER_BODY
    from server.audio_extract_worker_sep import AUDIO_EXTRACT_SEP_WORKER_BODY
    from server.avatar_engines import parse_colabone_progress_line

    for body in (
        AUDIO_EXTRACT_ASR_WORKER_BODY,
        AUDIO_EXTRACT_DIAR_WORKER_BODY,
        AUDIO_EXTRACT_SAM_WORKER_BODY,
        AUDIO_EXTRACT_SEP_WORKER_BODY,
    ):
        assert 'COLABONE_PROGRESS:{payload}' in body

    mgr = ColabOneAudioExtractEnvManager(tmp_path)
    mini_script = tmp_path / "mini_worker.py"
    mini_script.write_text(
        "import argparse, json, pathlib\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('--job', required=True)\n"
        "p.add_argument('--result', required=True)\n"
        "a = p.parse_args()\n"
        "print('COLABONE_PROGRESS:' + json.dumps({'progress': 42.5, 'message': 'step-1'}), flush=True)\n"
        "print('COLABONE_PROGRESS:' + json.dumps({'progress': 100.0, 'message': 'done'}), flush=True)\n"
        "pathlib.Path(a.result).write_text(json.dumps({'ok': True, 'val': 7}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    progress_events: list[tuple[float, str]] = []
    with patch.object(mgr, "ensure_worker_env", return_value=(Path(sys.executable), mini_script)):
        res = mgr.run_worker(
            "audio_sep",
            {"action": "dummy"},
            task_id="t_prog",
            on_progress=lambda pct, msg: progress_events.append((pct, msg)),
            timeout_seconds=30.0,
        )
    assert res == {"ok": True, "val": 7}
    assert progress_events == [(42.5, "step-1"), (100.0, "done")]
    assert parse_colabone_progress_line('COLABONE_PROGRESS:{"progress": 12.0, "message": "ok"}') == {
        "progress": 12.0,
        "message": "ok",
    }


def test_audio_extract_env_setup_verifies_git_commit_and_torch_constraints(tmp_path: Path):
    """A09-6: _ensure_git_repo validates rev-parse HEAD and cleans partial clones; ensure_worker_env pins torch."""
    from server.audio_extract_engines import COLABONE_AUDIO_EXTRACT_REPOS, ColabOneAudioExtractEnvManager

    mgr = ColabOneAudioExtractEnvManager(tmp_path)
    expected_commit = COLABONE_AUDIO_EXTRACT_REPOS["flowsep"]["commit"]

    # 1. Mismatched HEAD must fail and remove partial clone without writing .colabone_commit.
    def fake_setup_bad_head(cmd, **kwargs):
        if cmd[:2] == ["git", "clone"]:
            Path(cmd[-1]).mkdir(parents=True, exist_ok=True)
        if "rev-parse" in cmd:
            return "0000000000000000000000000000000000000000\n"
        return ""

    with patch.object(mgr, "_run_setup_command", side_effect=fake_setup_bad_head):
        with pytest.raises(RuntimeError, match="提交校验不一致"):
            mgr._ensure_git_repo("flowsep")
    assert not (mgr.repos_root / "flowsep").exists()

    # 2. Matching HEAD writes .colabone_commit cleanly.
    def fake_setup_good_head(cmd, **kwargs):
        if cmd[:2] == ["git", "clone"]:
            Path(cmd[-1]).mkdir(parents=True, exist_ok=True)
        if "rev-parse" in cmd:
            return f"{expected_commit}\n"
        return ""

    with patch.object(mgr, "_run_setup_command", side_effect=fake_setup_good_head):
        repo_path = mgr._ensure_git_repo("flowsep")
    assert (repo_path / ".colabone_commit").read_text("utf-8").strip() == expected_commit

    # 3. ensure_worker_env passes -c torch-constraints.txt and cleans up ready marker on editable pip failure.
    seen_cmds: list[list[str]] = []

    def fake_env_setup(cmd, **kwargs):
        seen_cmds.append(list(cmd))
        if "-m" in cmd and "venv" in cmd:
            vdir = Path(cmd[-1])
            (vdir / "bin").mkdir(parents=True, exist_ok=True)
            (vdir / "bin" / "python").write_text("", encoding="utf-8")
            (vdir / "lib" / "python3.12" / "site-packages").mkdir(parents=True, exist_ok=True)
        if "-e" in cmd:
            raise RuntimeError("editable install failed")
        return ""

    with (
        patch("server.audio_extract_engines._collect_installed_torch_constraints", return_value=["torch==2.6.0"]),
        patch.object(mgr, "_ensure_git_repo", return_value=tmp_path / "fake_repo"),
        patch.object(mgr, "_run_setup_command", side_effect=fake_env_setup),
    ):
        with pytest.raises(RuntimeError, match="editable install failed"):
            mgr.ensure_worker_env("audio_sam")

    pip_cmds = [c for c in seen_cmds if "pip" in c and "-e" not in c]
    assert pip_cmds and "-c" in pip_cmds[0]
    assert not (mgr.venvs_root / "audio_sam" / ".colabone_ready.json").exists()
    assert not (mgr.venvs_root / "audio_sam").exists()


def test_audio_extract_sam3_task_id_flowsep_fallback_and_disk_reclaim(tmp_path: Path):
    """A09-4, A09-7, A09-8: task_id forwarding, proactive disk reclaim import, and gated FlowSep fallback."""
    reclaim_calls: list[dict] = []
    saved_records: list[dict] = []

    class FakeStore:
        def save_output_file(self, *, src_path, workflow_id, workflow_name, filename, elapsed, task_id, run_config=None):
            rec = {
                "id": f"out_{len(saved_records) + 1:04d}",
                "filename": filename,
                "run_config": run_config or {},
            }
            saved_records.append(rec)
            return rec

    def fake_reclaim(req_bytes, *, active_keep=None, task=None, usage_path=None):
        reclaim_calls.append({"req_bytes": req_bytes, "active_keep": active_keep})
        return 0

    fake_comfy = SimpleNamespace(
        root=tmp_path,
        store=FakeStore(),
        log=lambda *a, **k: None,
        gpu_vram_mib=lambda: 24576,
        reclaim_disk_for_workflow=fake_reclaim,
    )
    runner = ColabOneAudioExtractRunner(fake_comfy)

    # Seed uploaded video/audio so preview_sam3_mask and run can resolve it.
    media_file = tmp_path / "clip.mp4"
    media_file.write_bytes(b"\x00" * 64)
    mid = "a" * 32
    runner._completed_uploads[mid] = {
        "id": mid,
        "owner_scope": "host",
        "filename": "clip.mp4",
        "ext": "mp4",
        "size": 64,
        "sha256": "0" * 64,
        "path": str(media_file),
        "has_video": True,
        "created_at": 1.0,
        "last_used": 1.0,
    }

    # A09-7: preview_sam3_mask passes explicit task_id even when req.task_id is empty (host call).
    captured_task_ids: list[str] = []

    def fake_ffmpeg_frame(cmd, **kwargs):
        Path(cmd[-1]).write_bytes(b"\x89PNG\r\n\x1a\nfake")
        assert "-nostdin" in cmd and "-protocol_whitelist" in cmd
        assert kwargs.get("stdin") == subprocess.DEVNULL
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def fake_sam_preview(worker_kind, job, *, task_id="", **kwargs):
        captured_task_ids.append(task_id)
        return {"ok": True, "mask_png_b64": "AAAA"}

    with (
        patch.object(runner, "_ffprobe_media", return_value={"duration_sec": 5.0, "has_video": True, "has_audio": True, "width": 640, "height": 360, "fps": 25.0, "sample_rate": 48000, "channels": 2}),
        patch("server.audio_extract.subprocess.run", side_effect=fake_ffmpeg_frame),
        patch.object(runner.env_mgr, "run_worker", side_effect=fake_sam_preview),
    ):
        runner.preview_sam3_mask(
            ColabOneAudioExtractSam3PreviewRequest(media_input_id=mid, frame_sec=1.0, text_hint="guitar"),
            task_id="host_task_xyz",
        )
    assert captured_task_ids == ["host_task_xyz"]

    # A09-4 + A09-8: Low disk triggers reclaim_disk_for_workflow (no NameError!) and gated HF token falls back to FlowSep.
    src_wav = tmp_path / "src.wav"
    _write_wav_mono_float(src_wav, _make_sine(220.0, 2.0, sr=16000, amp=0.3), 16000)
    flowsep_calls: list[str] = []
    worker_tokens: list[str] = []

    def fake_sam_text_worker(worker_kind, job, **kwargs):
        worker_tokens.append(str(job.get("hf_token") or ""))
        if job.get("hf_token"):
            return {"ok": False, "gated_required": True, "repo": "facebook/sam-audio-large", "error": "403 gated"}
        out_wav = Path(job["output_dir"]) / "flowsep_target.wav"
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_wav, out_wav)
        return {"ok": True, "engine": "flowsep_fallback", "target_path": str(out_wav), "residual_path": ""}

    task = SimpleNamespace(id="task_flowsep_01", progress=0.0, message="", cancelled=False, check=lambda: None, note=lambda m: None)
    req = WorkflowRunRequest(
        workflow_id="audio-extract-studio",
        hf_token="hf_unapproved_token",
        overrides={
            "pipeline.scene_mode": "universal_prompt",
            "pipeline.extraction_targets": "text_prompt_sound",
            "pipeline.text_prompt": "acoustic guitar",
            "pipeline.media_input_id": mid,
            "pipeline.auto_asr_golden": False,
        },
    )
    low_usage = SimpleNamespace(total=100 * 1024**3, used=99 * 1024**3, free=1 * 1024**3)
    with (
        patch("server.audio_extract.shutil.disk_usage", return_value=low_usage),
        patch.object(runner.env_mgr, "ensure_optional_repo", side_effect=lambda rk, **kw: (flowsep_calls.append(rk), tmp_path / rk)[1]),
        patch.object(runner.env_mgr, "run_worker", side_effect=fake_sam_text_worker),
        patch.object(runner, "_ffprobe_media", return_value={"duration_sec": 2.0, "has_video": False, "has_audio": True, "width": 0, "height": 0, "fps": 25.0, "sample_rate": 16000, "channels": 1}),
        patch.object(runner, "_ffmpeg_extract_audio_and_clip", return_value=(src_wav, None)),
        patch.object(runner, "_transcode_final_audio", side_effect=lambda s, d, fmt: (d.parent.mkdir(parents=True, exist_ok=True), shutil.copy2(s, d), d)[2]),
    ):
        outputs = runner.run(task, {"id": "audio-extract-studio", "name": "AE", "min_disk_mib": 20480}, req, [])

    assert len(reclaim_calls) == 1
    assert "audio_extract_uploads" not in reclaim_calls[0]["active_keep"].audio_extract_groups
    assert flowsep_calls == ["flowsep"]
    assert worker_tokens == ["hf_unapproved_token", ""]
    assert len(outputs) == 1


def test_audio_extract_gender_filter_flac_error_masked_fallback_and_upload_ttl(tmp_path: Path):
    """A09-9, A09-10, A09-11, A09-12: Unknown gender F0 fallback, FLAC fail-closed, clean WAV fallback, .part sweep/TTL."""
    import wave
    from server.audio_extract import (
        ACTIVE_UPLOAD_IDLE_TTL_SEC,
        MAX_ACTIVE_AUDIO_EXTRACT_UPLOADS,
        MAX_TOTAL_AUDIO_EXTRACT_UPLOAD_BYTES,
    )
    from server.audio_extract_worker_sam import AUDIO_EXTRACT_SAM_WORKER_BODY

    # A09-12: sam_audio_visual converts box [x1, y1, x2, y2] to [cx, cy, bw, bh] and hardens FlowSep subprocess.
    assert 'req_prompt["box"] = [cx, cy, bw, bh]' in AUDIO_EXTRACT_SAM_WORKER_BODY
    assert "stdin=subprocess.DEVNULL" in AUDIO_EXTRACT_SAM_WORKER_BODY
    assert "timeout=1800" in AUDIO_EXTRACT_SAM_WORKER_BODY

    # A09-11: Orphan .part_* files are swept on startup.
    uploads_dir = tmp_path / "cache" / "audio-extract" / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    orphan_part = uploads_dir / ".part_deadbeef.wav"
    orphan_part.write_bytes(b"stale")
    saved_records: list[dict] = []

    class FakeStore:
        def save_output_file(self, *, src_path, workflow_id, workflow_name, filename, elapsed, task_id, run_config=None):
            rec = {"id": f"out_{len(saved_records) + 1}", "filename": filename, "run_config": run_config or {}}
            saved_records.append(rec)
            return rec

    fake_comfy = SimpleNamespace(root=tmp_path, store=FakeStore(), log=lambda *a, **k: None, gpu_vram_mib=lambda: 24576)
    runner = ColabOneAudioExtractRunner(fake_comfy)
    assert not orphan_part.exists()

    # A09-11: Stale active upload expires after TTL and unlinks its .part file; active bytes count against quota.
    stale_init = runner.init_chunk_upload(
        ColabOneAudioExtractUploadInitRequest(filename="abandoned.wav", total_size=1024)
    )
    stale_uid = stale_init["upload_id"]
    stale_part = Path(runner._active_uploads[stale_uid]["part_path"])
    assert stale_part.is_file()
    runner._active_uploads[stale_uid]["updated_at"] = 1.0  # far older than ACTIVE_UPLOAD_IDLE_TTL_SEC
    fresh_init = runner.init_chunk_upload(
        ColabOneAudioExtractUploadInitRequest(filename="fresh.wav", total_size=1024)
    )
    assert stale_uid not in runner._active_uploads
    assert not stale_part.exists()
    assert fresh_init["upload_id"] in runner._active_uploads

    # Active uploads count toward 1.5 GiB quota and concurrent cap.
    runner._active_uploads[fresh_init["upload_id"]]["total_size"] = MAX_TOTAL_AUDIO_EXTRACT_UPLOAD_BYTES - 100
    with pytest.raises(ValueError, match="1.5 GB"):
        runner.init_chunk_upload(ColabOneAudioExtractUploadInitRequest(filename="over.wav", total_size=1024))
    runner._active_uploads.clear()
    for i in range(MAX_ACTIVE_AUDIO_EXTRACT_UPLOADS):
        runner._active_uploads[f"{i:032x}"] = {
            "total_size": 16,
            "received": 0,
            "part_path": str(uploads_dir / f".part_{i}.wav"),
            "updated_at": 9999999999.0,
        }
    with pytest.raises(ValueError, match="并发"):
        runner.init_chunk_upload(ColabOneAudioExtractUploadInitRequest(filename="cap.wav", total_size=16))
    runner._active_uploads.clear()

    # A09-10a: FLAC transcode failure raises RuntimeError instead of copying WAV to .flac.
    src_wav = tmp_path / "male_115hz.wav"
    _write_wav_mono_float(src_wav, _make_sine(115.0, 2.0, sr=16000, amp=0.35), 16000)
    dst_flac = tmp_path / "out.flac"
    with patch(
        "server.audio_extract.subprocess.run",
        return_value=SimpleNamespace(returncode=1, stdout="", stderr="flac encoder error"),
    ):
        with pytest.raises(RuntimeError, match="FLAC"):
            runner._transcode_final_audio(src_wav, dst_flac, "flac")
    assert not dst_flac.exists()

    # A09-10b: _render_speaker_masked_track_pcm fallback does not double-write frames after mid-stream failure.
    dst_masked = tmp_path / "masked.wav"
    orig_wave_open = wave.open
    write_count = {"n": 0}

    class FailingFirstWriteWave:
        def __init__(self, inner):
            self._inner = inner

        def __enter__(self):
            self._inner.__enter__()
            return self

        def __exit__(self, *args):
            return self._inner.__exit__(*args)

        def writeframes(self, data):
            write_count["n"] += 1
            self._inner.writeframes(data)
            if write_count["n"] == 1:
                raise RuntimeError("simulated mid-stream write failure")

        def __getattr__(self, name):
            return getattr(self._inner, name)

    def flaky_wave_open(path, mode="rb"):
        fh = orig_wave_open(path, mode)
        if mode == "wb" and write_count["n"] == 0:
            return FailingFirstWriteWave(fh)
        return fh

    class FakeArr:
        def __init__(self, n: int):
            self._n = n

        def astype(self, _dt):
            return self

        def __truediv__(self, _other):
            return self

        def __mul__(self, _other):
            return self

        def __add__(self, _other):
            return self

        def __rsub__(self, _other):
            return self

        def __len__(self):
            return self._n

        def __setitem__(self, _idx, _val):
            pass

        def __getitem__(self, _idx):
            return self

        def tobytes(self):
            return b"\x00\x00" * self._n

    import sys
    import types

    fake_np = types.ModuleType("numpy")
    fake_np.float32 = float
    fake_np.frombuffer = lambda raw, dtype=None: FakeArr(len(raw) // 2)
    fake_np.zeros = lambda n, dtype=None: FakeArr(n)
    fake_np.ones = lambda n, dtype=None: FakeArr(n)
    fake_np.arange = lambda a, b, dtype=None: FakeArr(max(0, b - a))
    fake_np.minimum = lambda a, b: a
    fake_np.maximum = lambda a, b: a
    fake_np.clip = lambda a, lo, hi: a
    fake_np.round = lambda a: a

    with (
        patch.dict(sys.modules, {"numpy": fake_np}),
        patch("server.audio_extract.wave.open", side_effect=flaky_wave_open),
    ):
        runner._render_speaker_masked_track_pcm(src_wav, [{"start": 0.0, "end": 2.0}], dst_masked)
    assert write_count["n"] == 1
    with orig_wave_open(str(dst_masked), "rb") as wf:
        assert wf.getnframes() == 32000  # exactly 2.0s @ 16kHz, never doubled to 64000

    # A09-9: male_only filter runs fallback F0 estimator on "unknown" speakers before filtering.
    female_wav = tmp_path / "female_240hz.wav"
    _write_wav_mono_float(female_wav, _make_sine(240.0, 2.0, sr=16000, amp=0.35), 16000)
    combined_wav = tmp_path / "combined.wav"
    _write_wav_mono_float(
        combined_wav,
        _make_sine(115.0, 2.0, sr=16000, amp=0.35) + _make_sine(240.0, 2.0, sr=16000, amp=0.35),
        16000,
    )
    mid_g = "b" * 32
    runner._completed_uploads[mid_g] = {
        "id": mid_g,
        "owner_scope": "host",
        "filename": "combined.wav",
        "ext": "wav",
        "size": combined_wav.stat().st_size,
        "sha256": "1" * 64,
        "path": str(combined_wav),
        "has_video": False,
        "created_at": 1.0,
        "last_used": 1.0,
    }

    def fake_gender_workers(worker_kind, job, **kwargs):
        act = job.get("action")
        od = Path(job.get("output_dir") or tmp_path / "gw")
        od.mkdir(parents=True, exist_ok=True)
        if worker_kind == "audio_sep":
            p = od / f"{act}.wav"
            shutil.copy2(job["input_path"], p)
            if act == "bandit_3stem":
                return {"ok": True, "stems": {"speech": str(p)}}
            if act == "roformer_vocals":
                return {"ok": True, "stems": {"vocals": str(p)}}
            if act == "dereverb":
                return {"ok": True, "stems": {"noreverb": str(p)}}
            return {"ok": True, "files": [str(p)]}
        if worker_kind == "audio_diar":
            return {
                "ok": True,
                "segments": [
                    {"start": 0.0, "end": 2.0, "speaker": "SPK_M", "overlap": False},
                    {"start": 2.0, "end": 4.0, "speaker": "SPK_F", "overlap": False},
                ],
                "speakers": {
                    "SPK_M": {"speaker": "SPK_M", "duration_sec": 2.0, "embedding": [1.0, 0.0], "gender": "unknown", "f0_median_hz": 0.0},
                    "SPK_F": {"speaker": "SPK_F", "duration_sec": 2.0, "embedding": [0.0, 1.0], "gender": "unknown", "f0_median_hz": 0.0},
                },
            }
        return {"ok": True}

    task = SimpleNamespace(id="task_gender_01", progress=0.0, message="", cancelled=False, check=lambda: None, note=lambda m: None)
    req = WorkflowRunRequest(
        workflow_id="audio-extract-studio",
        overrides={
            "pipeline.scene_mode": "cinema_drama",
            "pipeline.extraction_targets": "speakers_only",
            "pipeline.gender_filter": "male_only",
            "pipeline.media_input_id": mid_g,
            "pipeline.enhance_48k": False,
            "pipeline.super_res_48k": False,
            "pipeline.auto_asr_golden": False,
        },
    )
    with (
        patch.object(runner.env_mgr, "run_worker", side_effect=fake_gender_workers),
        patch.object(runner, "_ffprobe_media", return_value={"duration_sec": 4.0, "has_video": False, "has_audio": True, "width": 0, "height": 0, "fps": 25.0, "sample_rate": 16000, "channels": 1}),
        patch.object(runner, "_ffmpeg_extract_audio_and_clip", return_value=(combined_wav, None)),
        patch.object(runner, "_transcode_final_audio", side_effect=lambda s, d, fmt: (d.parent.mkdir(parents=True, exist_ok=True), shutil.copy2(s, d), d)[2]),
        patch.object(runner, "_slice_audio", side_effect=lambda s, d, a, b: (shutil.copy2(s, d), d)[1]),
    ):
        outs = runner.run(task, {"id": "audio-extract-studio", "name": "AE", "min_disk_mib": 0}, req, [])

    spk_stems = [
        o["run_config"]["audio_extract_stem"]
        for o in outs
        if (o.get("run_config") or {}).get("audio_extract_stem", {}).get("stem_key", "").endswith("_full")
    ]
    assert len(spk_stems) == 1
    assert spk_stems[0]["gender"] == "male"

    # A09-1: Missing vocals stem in Stage 2 roformer_vocals raises RuntimeError instead of silently reusing Stage 1.
    def fake_missing_vocals(worker_kind, job, **kwargs):
        act = job.get("action")
        od = Path(job.get("output_dir") or tmp_path / "mv")
        od.mkdir(parents=True, exist_ok=True)
        p = od / f"{act}.wav"
        shutil.copy2(job["input_path"], p)
        if act == "bandit_3stem":
            return {"ok": True, "stems": {"speech": str(p)}}
        if act == "roformer_vocals":
            return {"ok": True, "stems": {"speech": str(p)}}  # missing expected 'vocals'
        return {"ok": True}

    with (
        patch.object(runner.env_mgr, "run_worker", side_effect=fake_missing_vocals),
        patch.object(runner, "_ffprobe_media", return_value={"duration_sec": 4.0, "has_video": False, "has_audio": True, "width": 0, "height": 0, "fps": 25.0, "sample_rate": 16000, "channels": 1}),
        patch.object(runner, "_ffmpeg_extract_audio_and_clip", return_value=(combined_wav, None)),
    ):
        with pytest.raises(RuntimeError, match="vocals"):
            runner.run(task, {"id": "audio-extract-studio", "name": "AE", "min_disk_mib": 0}, req, [])

