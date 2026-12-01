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
