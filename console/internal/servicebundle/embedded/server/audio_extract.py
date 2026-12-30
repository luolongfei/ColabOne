"""Remote end-to-end Universal Audio, Instrument, Gender & Character/Speaker Extraction Engine.

Runs exclusively on the remote Colab GPU runtime with serial full-VRAM stage handoff:
- Stage 0: FFmpeg lossless 48 kHz extraction + optional clip trimming + overlapping sliding windows.
- Stage 1: Scene-routed macro separation (Bandit v2 Multilang 3-stem, BS-RoFormer-SW 6-stem,
  Meta SAM Audio Large / large-tv + SAM 3 visual masks, or ungated FlowSep fallback).
- Stage 2: Vocal purification (Mel-Band RoFormer + BS-RoFormer-1297 phase-aligned Ensemble,
  Mel-Band RoFormer De-Reverb, optional Crowd removal, and MossFormer2_SE_48K studio cleanup).
- Stage 3: Role / speaker / gender extraction (pyannote Community-1 + 3D-Speaker / WeSpeaker
  cross-window speaker clustering, MossFormer2_SS_16K overlap separation, audio-ref voiceprint
  matching or SoloSpeech TSE, face/lip AV_MossFormer2_TSE_16K, and Male/Female separation).
- Stage 4: MossFormer2_SR_48K 48 kHz super-resolution + cleanest 5-10s golden dry-voice clip
  selection + shared SenseVoiceSmall multilingual ASR & emotion tagging.

All sliding-window math, crossfade stitching, phase-aligned waveform ensembling, cross-window
speaker identity clustering, golden dry-clip scoring, F0 gender estimation, and execution plan
builders are pure-Python and 100% offline unit-testable.
"""

from __future__ import annotations

import array
import base64
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import wave
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from common.comfyui import (
    ALLOWED_AUDIO_EXTRACT_INPUT_EXTENSIONS,
    ALLOWED_VIDEO_INPUT_EXTENSIONS,
    MAX_MEDIA_EXTRACT_CHUNK_BYTES,
    MAX_MEDIA_EXTRACT_INPUT_BYTES,
    ColabOneAudioExtractProbeRequest,
    ColabOneAudioExtractSam3PreviewRequest,
    ColabOneAudioExtractSpec,
    ColabOneAudioExtractUploadChunkRequest,
    ColabOneAudioExtractUploadFinishRequest,
    ColabOneAudioExtractUploadInitRequest,
    ColabOneAudioExtractVisualPrompt,
    WorkflowRunRequest,
)
from common.files import atomic_json, colabone_sanitized_subprocess_env
from server.audio_extract_engines import (
    COLABONE_AUDIO_CACHE_GROUPS,
    COLABONE_AUDIO_EXTRACT_MODELS,
    ColabOneAudioExtractEnvManager,
)

MAX_TOTAL_AUDIO_EXTRACT_UPLOAD_BYTES = 1536 * 1024 * 1024  # 1.5 GiB bounded LRU cache
MAX_ACTIVE_AUDIO_EXTRACT_UPLOADS = 8
ACTIVE_UPLOAD_IDLE_TTL_SEC = 1800.0  # 30 minutes idle expiry for abandoned chunk uploads
_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9._\-\u4e00-\u9fff]+")


# ---------------------------------------------------------------------------
# 1. Pure-Python offline-testable DSP & orchestration algorithms
# ---------------------------------------------------------------------------


def plan_sliding_windows(
    duration_sec: float,
    *,
    window_sec: float = 45.0,
    overlap_sec: float = 5.0,
) -> list[dict[str, float]]:
    """Plan overlapping sliding windows covering [0, duration_sec] with zero uncovered gaps."""
    dur = max(0.0, float(duration_sec))
    win = max(5.0, float(window_sec))
    ov = max(0.0, min(float(overlap_sec), win * 0.4))
    if dur <= 0.0:
        return []
    if dur <= win + 1e-6:
        return [{"index": 0, "start": 0.0, "end": round(dur, 4), "overlap_prev": 0.0}]
    step = max(1.0, win - ov)
    windows: list[dict[str, float]] = []
    cur = 0.0
    idx = 0
    while cur < dur - 1e-6:
        end = min(dur, cur + win)
        overlap_prev = ov if idx > 0 else 0.0
        # If the final tail is shorter than overlap + 2s, stretch it backward to preserve context.
        if end >= dur - 1e-6 and idx > 0 and (end - cur) < (ov + 2.0):
            prev_end = windows[-1]["end"]
            cur = max(0.0, dur - win)
            overlap_prev = max(0.0, prev_end - cur)
        windows.append(
            {
                "index": idx,
                "start": round(cur, 4),
                "end": round(end, 4),
                "overlap_prev": round(overlap_prev, 4),
            }
        )
        if end >= dur - 1e-6:
            break
        cur += step
        idx += 1
    return windows


def crossfade_stitch_pcm(
    chunks: list[list[float]],
    overlap_samples: int,
) -> list[float]:
    """Overlap-add stitch mono float PCM chunks with raised-cosine (Hann) crossfade."""
    if not chunks:
        return []
    if len(chunks) == 1:
        return [float(x) for x in chunks[0]]
    ov = max(0, int(overlap_samples))
    out: list[float] = [float(x) for x in chunks[0]]
    for nxt in chunks[1:]:
        nxt_f = [float(x) for x in nxt]
        if not nxt_f:
            continue
        actual_ov = min(ov, len(out), len(nxt_f))
        if actual_ov <= 0:
            out.extend(nxt_f)
            continue
        start_idx = len(out) - actual_ov
        denom = float(max(1, actual_ov - 1)) if actual_ov > 1 else 1.0
        for i in range(actual_ov):
            # Constant-power / raised-cosine equal-sum crossfade: w_in + w_out == 1.0
            t = float(i) / denom
            w_in = 0.5 * (1.0 - math.cos(math.pi * t))
            w_out = 1.0 - w_in
            out[start_idx + i] = out[start_idx + i] * w_out + nxt_f[i] * w_in
        out.extend(nxt_f[actual_ov:])
    return out


def align_and_ensemble_waveforms(
    primary: list[float],
    secondary: list[float],
    *,
    max_lag_samples: int = 128,
    weight_primary: float = 0.55,
) -> tuple[list[float], int]:
    """Cross-correlation lag-align secondary waveform to primary and compute weighted ensemble."""
    n = min(len(primary), len(secondary))
    if n == 0:
        return [], 0
    a = [float(x) for x in primary[:n]]
    b = [float(x) for x in secondary[:n]]
    lim = max(0, min(int(max_lag_samples), n // 4))
    best_lag = 0
    best_corr = -1e30
    seg_len = min(n, 48000)
    a_seg = a[:seg_len]
    b_seg = b[:seg_len]
    for lag in range(-lim, lim + 1):
        if lag >= 0:
            length = seg_len - lag
            corr = sum(a_seg[lag + k] * b_seg[k] for k in range(length))
        else:
            shift = -lag
            length = seg_len - shift
            corr = sum(a_seg[k] * b_seg[shift + k] for k in range(length))
        if corr > best_corr:
            best_corr = corr
            best_lag = lag
    w1 = max(0.0, min(1.0, float(weight_primary)))
    w2 = 1.0 - w1
    blended = [0.0] * n
    for i in range(n):
        j = i - best_lag
        b_val = b[j] if 0 <= j < n else 0.0
        blended[i] = a[i] * w1 + b_val * w2
    return blended, best_lag


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Pure-Python cosine similarity between two embedding vectors."""
    n = min(len(a), len(b))
    if n == 0:
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for i in range(n):
        va = float(a[i])
        vb = float(b[i])
        dot += va * vb
        na += va * va
        nb += vb * vb
    denom = math.sqrt(na * nb)
    if denom <= 1e-12:
        return 0.0
    return dot / denom


def merge_window_speaker_embeddings(
    window_tracks: list[dict[str, Any]],
    *,
    similarity_threshold: float = 0.72,
    max_speakers: int = 0,
) -> dict[tuple[int, str], str]:
    """Globally reconcile local per-window speaker IDs into consistent global SPEAKER_XX IDs.

    Each item in ``window_tracks`` has:
        ``{"window_index": int, "local_speaker": str, "embedding": list[float], "duration_sec": float}``
    Returns mapping ``(window_index, local_speaker) -> global_speaker_id``.
    """
    ordered = sorted(
        window_tracks,
        key=lambda t: (int(t.get("window_index", 0)), -float(t.get("duration_sec", 0.0))),
    )
    centroids: list[dict[str, Any]] = []
    mapping: dict[tuple[int, str], str] = {}
    thresh = max(0.2, min(0.99, float(similarity_threshold)))

    for track in ordered:
        w_idx = int(track.get("window_index", 0))
        local_spk = str(track.get("local_speaker") or "")
        emb = [float(x) for x in (track.get("embedding") or [])]
        weight = max(0.2, float(track.get("duration_sec") or 1.0))
        if not local_spk:
            continue

        best_c = -1
        best_sim = -1.0
        for ci, c in enumerate(centroids):
            # Avoid collapsing two distinct speakers that appeared in the same window unless capped.
            if w_idx in c["windows"] and (max_speakers <= 0 or len(centroids) < max_speakers):
                continue
            sim = cosine_similarity(emb, c["embedding"])
            if sim > best_sim:
                best_sim = sim
                best_c = ci

        can_create_new = max_speakers <= 0 or len(centroids) < max_speakers
        if best_c >= 0 and (best_sim >= thresh or not can_create_new):
            c = centroids[best_c]
            old_w = float(c["weight"])
            new_w = old_w + weight
            dim = min(len(c["embedding"]), len(emb))
            if dim > 0:
                updated = [
                    (c["embedding"][k] * old_w + emb[k] * weight) / new_w for k in range(dim)
                ]
                norm = math.sqrt(sum(v * v for v in updated)) or 1.0
                c["embedding"] = [v / norm for v in updated]
            c["weight"] = new_w
            c["windows"].add(w_idx)
            mapping[(w_idx, local_spk)] = c["global_id"]
        else:
            norm = math.sqrt(sum(v * v for v in emb)) or 1.0
            normed = [v / norm for v in emb] if emb else []
            gid = f"SPEAKER_{len(centroids) + 1:02d}"
            centroids.append(
                {
                    "global_id": gid,
                    "embedding": normed,
                    "weight": weight,
                    "windows": {w_idx},
                }
            )
            mapping[(w_idx, local_spk)] = gid
    return mapping


def estimate_pitch_gender(pcm_mono: list[float] | Any, sample_rate: int) -> dict[str, Any]:
    """Autocorrelation F0 pitch tracker and acoustic gender classifier (NumPy-accelerated, 8kHz decimated)."""
    sr = max(8000, int(sample_rate))
    n = len(pcm_mono)
    if n < max(256, int(sr * 0.04)):
        return {"gender": "unknown", "f0_median_hz": 0.0, "confidence": 0.0}

    # Decimate to ~8 kHz (F0 band is 65-420 Hz; 8 kHz Nyquist=4 kHz preserves F0 with 6x speedup)
    decim = max(1, sr // 8000)
    eff_sr = sr / float(decim)
    try:
        import numpy as np  # type: ignore

        arr = np.asarray(pcm_mono, dtype=np.float32)
        if decim > 1:
            arr = arr[::decim]
        # Cap analysis to at most 45s evenly strided so 60-min files run in < 50 ms
        max_samples = int(eff_sr * 45.0)
        if len(arr) > max_samples:
            step_blk = max(1, len(arr) // max_samples)
            arr = arr[::step_blk]
            eff_sr = eff_sr / float(step_blk)
            if eff_sr < 2000.0:
                arr = np.asarray(pcm_mono, dtype=np.float32)[::decim][:max_samples]
                eff_sr = sr / float(decim)
        frame_len = max(128, int(eff_sr * 0.04))
        hop = max(64, int(eff_sr * 0.02))
        if len(arr) < frame_len:
            return {"gender": "unknown", "f0_median_hz": 0.0, "confidence": 0.0}
        min_lag = max(1, int(eff_sr / 420.0))
        max_lag = min(frame_len // 2, max(min_lag + 2, int(eff_sr / 65.0)))
        fft_n = 1 << int(math.ceil(math.log2(frame_len * 2)))
        f0s: list[float] = []
        for start in range(0, len(arr) - frame_len + 1, hop):
            seg = arr[start : start + frame_len]
            rms = float(np.sqrt(np.mean(seg * seg) + 1e-12))
            if rms < 0.015:
                continue
            centered = seg - float(np.mean(seg))
            r0 = float(np.dot(centered, centered))
            if r0 <= 1e-9:
                continue
            spec = np.fft.rfft(centered, n=fft_n)
            ac = np.fft.irfft(spec * np.conj(spec), n=fft_n)[:max_lag]
            win = ac[min_lag:max_lag]
            if win.size == 0:
                continue
            p_idx = int(np.argmax(win))
            if float(win[p_idx]) / r0 >= 0.45:
                hz = eff_sr / float(min_lag + p_idx)
                if 70.0 <= hz <= 400.0:
                    f0s.append(hz)
    except Exception:
        # Pure-Python fallback (still decimated to ~8 kHz and capped at 20s)
        sub = [float(pcm_mono[i]) for i in range(0, min(n, sr * 20), decim)]
        frame_len = max(128, int(eff_sr * 0.04))
        hop = max(64, int(eff_sr * 0.02))
        if len(sub) < frame_len:
            return {"gender": "unknown", "f0_median_hz": 0.0, "confidence": 0.0}
        min_lag = max(1, int(eff_sr / 420.0))
        max_lag = min(frame_len // 2, max(min_lag + 2, int(eff_sr / 65.0)))
        f0s = []
        for start in range(0, len(sub) - frame_len + 1, hop):
            seg = sub[start : start + frame_len]
            rms = math.sqrt(sum(v * v for v in seg) / float(frame_len) + 1e-12)
            if rms < 0.015:
                continue
            mean = sum(seg) / float(frame_len)
            centered = [v - mean for v in seg]
            r0 = sum(v * v for v in centered)
            if r0 <= 1e-9:
                continue
            best_lag = 0
            best_r = 0.0
            for lag in range(min_lag, max_lag):
                c = sum(centered[k] * centered[k + lag] for k in range(frame_len - lag))
                if c > best_r:
                    best_r = c
                    best_lag = lag
            if best_lag > 0 and (best_r / r0) >= 0.45:
                hz = eff_sr / float(best_lag)
                if 70.0 <= hz <= 400.0:
                    f0s.append(hz)

    if len(f0s) < 3:
        return {"gender": "unknown", "f0_median_hz": 0.0, "confidence": 0.0}
    f0s.sort()
    mid = len(f0s) // 2
    med = f0s[mid] if len(f0s) % 2 == 1 else 0.5 * (f0s[mid - 1] + f0s[mid])
    if med <= 160.0:
        conf = min(0.98, 0.58 + (165.0 - med) / 110.0)
        return {"gender": "male", "f0_median_hz": round(med, 1), "confidence": round(conf, 3)}
    if med >= 178.0:
        conf = min(0.98, 0.58 + (med - 172.0) / 110.0)
        return {"gender": "female", "f0_median_hz": round(med, 1), "confidence": round(conf, 3)}
    return {"gender": "unknown", "f0_median_hz": round(med, 1), "confidence": 0.45}


def estimate_snr_db(
    pcm_mono: list[float] | Any,
    sample_rate: int,
    *,
    noise_floor: float | None = None,
) -> float:
    """Estimate active-speech-to-noise-floor SNR in dB using 50 ms RMS frame percentiles."""
    n = len(pcm_mono)
    if n == 0:
        return 0.0
    frame = max(160, int(max(8000, sample_rate) * 0.05))
    n_frames = n // frame
    if n_frames < 2:
        return 20.0
    try:
        import numpy as np  # type: ignore

        arr = np.asarray(pcm_mono[: n_frames * frame], dtype=np.float32).reshape(n_frames, frame)
        rms = np.sqrt(np.mean(arr * arr, axis=1) + 1e-12)
        rms.sort()
        local_noise = float(rms[max(0, int(n_frames * 0.12))])
        signal_lvl = float(rms[min(n_frames - 1, int(n_frames * 0.88))])
    except Exception:
        rms_list: list[float] = []
        for i in range(0, n - frame + 1, frame):
            seg = pcm_mono[i : i + frame]
            r = math.sqrt(sum(v * v for v in seg) / float(frame) + 1e-12)
            rms_list.append(r)
        if len(rms_list) < 2:
            return 20.0
        rms_list.sort()
        local_noise = rms_list[max(0, int(len(rms_list) * 0.12))]
        signal_lvl = rms_list[min(len(rms_list) - 1, int(len(rms_list) * 0.88))]
    noise = max(1e-5, min(local_noise, noise_floor) if noise_floor is not None else local_noise)
    signal_lvl = max(noise, signal_lvl)
    snr = 20.0 * math.log10(signal_lvl / noise)
    return round(max(0.0, min(60.0, snr)), 1)


def select_golden_voice_clip(
    pcm_mono: list[float] | Any,
    sample_rate: int,
    speaker_segments: list[dict[str, Any]],
    *,
    overlap_segments: list[tuple[float, float]] | None = None,
    min_sec: float = 5.0,
    max_sec: float = 10.0,
) -> dict[str, Any]:
    """Pick the cleanest 5-10s non-overlapping single-speaker clip ideal for zero-shot voice cloning.

    Precomputes 50 ms frame RMS and peak arrays once (O(N) instead of O(N * anchors)) so even
    60-minute audio runs in milliseconds.
    """
    sr = max(8000, int(sample_rate))
    n = len(pcm_mono)
    total_sec = n / float(sr) if n > 0 else 0.0
    if total_sec <= 0.1:
        return {"start_sec": 0.0, "end_sec": 0.0, "duration_sec": 0.0, "snr_db": 0.0, "score": 0.0}

    frame_sec = 0.05
    frame_sz = max(160, int(sr * frame_sec))
    n_frames = n // frame_sz
    if n_frames < 2:
        snr = estimate_snr_db(pcm_mono, sr)
        return {
            "start_sec": 0.0,
            "end_sec": round(total_sec, 3),
            "duration_sec": round(total_sec, 3),
            "snr_db": snr,
            "score": round(snr, 2),
        }

    # Precompute per-50ms RMS and peak once (NumPy vectorized when available)
    try:
        import numpy as np  # type: ignore

        arr = np.asarray(pcm_mono[: n_frames * frame_sz], dtype=np.float32).reshape(n_frames, frame_sz)
        frame_rms = np.sqrt(np.mean(arr * arr, axis=1) + 1e-12).tolist()
        frame_peak = np.max(np.abs(arr), axis=1).tolist()
    except Exception:
        frame_rms = []
        frame_peak = []
        for i in range(0, n_frames * frame_sz, frame_sz):
            seg = pcm_mono[i : i + frame_sz]
            frame_rms.append(math.sqrt(sum(v * v for v in seg) / float(frame_sz) + 1e-12))
            frame_peak.append(max(abs(v) for v in seg))

    sorted_track_rms = sorted(frame_rms)
    global_noise = max(1e-5, sorted_track_rms[max(0, int(len(sorted_track_rms) * 0.10))])

    overlaps = list(overlap_segments or [])
    target_dur = min(max_sec, max(min_sec, 7.5))
    if total_sec <= max_sec:
        snr = estimate_snr_db(pcm_mono, sr, noise_floor=global_noise)
        return {
            "start_sec": 0.0,
            "end_sec": round(total_sec, 3),
            "duration_sec": round(total_sec, 3),
            "snr_db": snr,
            "score": round(snr, 2),
        }

    # Build candidate start anchors from non-overlapping speaker turns + bounded grid
    anchors: set[float] = {0.0}
    for seg in speaker_segments:
        s = max(0.0, float(seg.get("start", 0.0)))
        if s + min_sec <= total_sec:
            anchors.add(round(s, 2))
    step = 1.0 if total_sec <= 600.0 else max(2.0, total_sec / 300.0)
    t = 0.0
    while t + min_sec <= total_sec:
        anchors.add(round(t, 2))
        t += step

    best: dict[str, Any] | None = None
    for s in sorted(anchors):
        for cand_len in (target_dur, min_sec, max_sec):
            e = min(total_sec, s + cand_len)
            dur = e - s
            if dur < min(min_sec, total_sec):
                continue
            ov_sec = 0.0
            for os_, oe_ in overlaps:
                ov_sec += max(0.0, min(e, oe_) - max(s, os_))
            ov_ratio = ov_sec / max(0.1, dur)

            spk_sec = 0.0
            if speaker_segments:
                for seg in speaker_segments:
                    ss = float(seg.get("start", 0.0))
                    se = float(seg.get("end", 0.0))
                    spk_sec += max(0.0, min(e, se) - max(s, ss))
                speech_ratio = min(1.0, spk_sec / max(0.1, dur))
            else:
                speech_ratio = 0.75

            fi0 = max(0, int(s / frame_sec))
            fi1 = min(n_frames, int(e / frame_sec))
            if fi1 - fi0 < 2:
                continue
            sub_rms = frame_rms[fi0:fi1]
            sub_sorted = sorted(sub_rms)
            local_noise = sub_sorted[max(0, int(len(sub_sorted) * 0.12))]
            noise = max(1e-5, min(local_noise, global_noise))
            signal_lvl = max(noise, sub_sorted[min(len(sub_sorted) - 1, int(len(sub_sorted) * 0.88))])
            snr = round(max(0.0, min(60.0, 20.0 * math.log10(signal_lvl / noise))), 1)
            peak = max(frame_peak[fi0:fi1])
            clipped_penalty = 18.0 if peak >= 0.995 else 0.0
            rms = math.sqrt(sum(r * r for r in sub_rms) / float(len(sub_rms)) + 1e-12)
            energy_bonus = 12.0 if 0.025 <= rms <= 0.35 else (4.0 if rms >= 0.01 else -25.0)
            dur_bonus = 6.0 if 6.0 <= dur <= 9.0 else 2.0
            score = (
                snr * 0.9
                + speech_ratio * 24.0
                + energy_bonus
                + dur_bonus
                - ov_ratio * 65.0
                - clipped_penalty
            )
            cand = {
                "start_sec": round(s, 3),
                "end_sec": round(e, 3),
                "duration_sec": round(dur, 3),
                "snr_db": snr,
                "overlap_ratio": round(ov_ratio, 3),
                "score": round(score, 2),
            }
            if best is None or cand["score"] > best["score"]:
                best = cand

    return best or {
        "start_sec": 0.0,
        "end_sec": round(min(max_sec, total_sec), 3),
        "duration_sec": round(min(max_sec, total_sec), 3),
        "snr_db": estimate_snr_db(pcm_mono[: int(min(max_sec, total_sec) * sr)], sr),
        "score": 0.0,
    }


def merge_speaker_segments(
    segments: list[dict[str, Any]],
    *,
    gap_tolerance_sec: float = 0.05,
) -> list[dict[str, Any]]:
    """Sort and merge overlapping/duplicate same-speaker segments across sliding windows."""
    cleaned = [
        {
            "start": max(0.0, float(s.get("start", 0.0))),
            "end": max(0.0, float(s.get("end", 0.0))),
            "overlap": bool(s.get("overlap", False)),
        }
        for s in (segments or [])
        if float(s.get("end", 0.0)) > float(s.get("start", 0.0))
    ]
    if not cleaned:
        return []
    cleaned.sort(key=lambda x: (x["start"], x["end"]))
    merged: list[dict[str, Any]] = [cleaned[0]]
    for seg in cleaned[1:]:
        prev = merged[-1]
        if seg["start"] <= prev["end"] + gap_tolerance_sec:
            prev["end"] = max(prev["end"], seg["end"])
            prev["overlap"] = bool(prev["overlap"] or seg["overlap"])
        else:
            merged.append(seg)
    return merged


def resolve_audio_extract_plan(
    spec: ColabOneAudioExtractSpec,
    *,
    vram_mib: int = 24576,
    hf_token_present: bool = False,
    has_video_stream: bool = False,
    has_ref_audio: bool = False,
) -> dict[str, Any]:
    """Deterministically plan exact stages, engines, SAM model tier, and gated-model advisories."""
    ceiling = spec.quality_tier == "ceiling_ensemble"
    stages: list[str] = ["ffmpeg_prepare"]
    advisories: list[str] = []

    effective_targets = spec.extraction_targets
    if spec.scene_mode == "universal_prompt" and effective_targets == "all_stems_and_speakers":
        has_sam_visual = (
            spec.visual_prompt.mode == "sam3_canvas"
            and bool(spec.visual_prompt.points or spec.visual_prompt.box or spec.visual_prompt.text_hint.strip())
        )
        if has_video_stream and has_sam_visual:
            effective_targets = "visual_sam3_audio"
        elif spec.text_prompt.strip():
            effective_targets = "text_prompt_sound"

    sam_repo = "facebook/sam-audio-large-tv" if (
        effective_targets == "visual_sam3_audio" and int(vram_mib) >= 20000
    ) else ("facebook/sam-audio-large" if int(vram_mib) >= 20000 else "facebook/sam-audio-base")
    sam_predict_spans = ceiling
    sam_reranking = 8 if ceiling else 1

    if effective_targets == "visual_sam3_audio":
        if not has_video_stream:
            raise ValueError("视觉画布抠音模式需要上传视频文件（MP4 / MOV / MKV / WebM）")
        if not hf_token_present:
            advisories.append(
                "未配置 Hugging Face Token：Meta SAM 3 与 SAM Audio Large 需要已获批授权的 HF Token。"
            )
        stages.append("sam3_visual_audio")
    elif effective_targets == "text_prompt_sound":
        if not spec.text_prompt.strip():
            raise ValueError("自然语言文本抠音模式请先填写目标声音描述（如 acoustic guitar / female voice）")
        stages.append("sam_audio_text" if hf_token_present else "flowsep_text_fallback")
        if not hf_token_present:
            advisories.append(
                "未检测到 HF Token：将自动使用无门控开源 FlowSep 执行文本抠音；填入已授权 HF Token 可解锁 Meta SAM Audio Large 旗舰模式。"
            )
    elif effective_targets == "visual_face_av_tse":
        if not has_video_stream:
            raise ValueError("视觉人脸唇动锁音模式需要上传含人物画面的视频文件")
        stages.append("clearvoice_av_tse")
        if spec.super_res_48k:
            stages.append("clearvoice_sr48k")
    elif effective_targets == "instruments_6stem" or spec.scene_mode == "music_mv":
        stages.append("instruments_6stem")
        if ceiling:
            stages.append("roformer_vocals_ensemble")
        if spec.remove_crowd:
            stages.append("crowd_remove")
        if spec.dereverb_enabled:
            stages.append("dereverb")
        if effective_targets == "gender_split" or spec.gender_filter != "all":
            stages.append("male_female_chorus")
        if effective_targets in ("all_stems_and_speakers", "speakers_only", "target_speaker_ref"):
            if effective_targets == "target_speaker_ref" and not has_ref_audio:
                raise ValueError("音频声纹定向提取模式请先上传或从声音素材库选择 3–10 秒参考干声")
            stages.append("diarize_and_split_speakers")
            if effective_targets == "target_speaker_ref":
                stages.append("solospeech_tse" if spec.tse_engine == "solospeech" else "target_speaker_match")
    else:
        # Cinema / Anime / Drama default 4-stage pipeline
        stages.append("bandit_3stem")
        if effective_targets != "dialogue_bgm_sfx":
            stages.append("roformer_vocals_ensemble" if ceiling else "roformer_vocals_single")
            if spec.remove_crowd:
                stages.append("crowd_remove")
            if spec.dereverb_enabled:
                stages.append("dereverb")
            if spec.enhance_48k:
                stages.append("clearvoice_se48k")
            stages.append("diarize_and_split_speakers")
            if effective_targets == "target_speaker_ref":
                if not has_ref_audio:
                    raise ValueError("音频声纹定向提取模式请先上传或从声音素材库选择 3–10 秒参考干声")
                stages.append("solospeech_tse" if spec.tse_engine == "solospeech" else "target_speaker_match")
            if spec.super_res_48k:
                stages.append("clearvoice_sr48k")
            if not hf_token_present:
                advisories.append(
                    "未检测到 HF Token：多说话人日志化将自动使用无门控开源 WeSpeaker + VAD 聚类；配置已授权 HF Token 可启用 pyannote Community-1。"
                )

    if spec.auto_asr_golden and effective_targets not in ("instruments_6stem", "dialogue_bgm_sfx"):
        stages.append("golden_clip_and_sensevoice_asr")

    return {
        "scene_mode": spec.scene_mode,
        "quality_tier": spec.quality_tier,
        "extraction_targets": effective_targets,
        "stages": stages,
        "sam_model_repo": sam_repo,
        "sam_predict_spans": sam_predict_spans,
        "sam_reranking_candidates": sam_reranking,
        "hf_token_present": bool(hf_token_present),
        "advisories": advisories,
    }


def _read_wav_mono_float(path: Path) -> tuple[list[float], int]:
    """Read standard PCM WAV file into mono float [-1, 1] list using Python stdlib only."""
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)
    if sw == 2:
        arr = array.array("h")
        arr.frombytes(raw)
        scale = 32768.0
    elif sw == 4:
        arr = array.array("i")
        arr.frombytes(raw)
        scale = 2147483648.0
    else:
        # 24-bit PCM unpacking
        samples: list[float] = []
        step = sw * ch
        for off in range(0, len(raw) - step + 1, step):
            acc = 0.0
            for c in range(ch):
                b0, b1, b2 = raw[off + c * 3 : off + c * 3 + 3]
                val = b0 | (b1 << 8) | (b2 << 16)
                if val & 0x800000:
                    val -= 0x1000000
                acc += val / 8388608.0
            samples.append(acc / float(max(1, ch)))
        return samples, sr
    if ch == 1:
        return [v / scale for v in arr], sr
    out: list[float] = []
    for i in range(0, len(arr) - ch + 1, ch):
        acc = 0.0
        for c in range(ch):
            acc += arr[i + c] / scale
        out.append(acc / float(ch))
    return out, sr


def _write_wav_mono_float(path: Path, samples: list[float], sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = array.array("h")
    for v in samples:
        clamped = max(-1.0, min(1.0, float(v)))
        pcm.append(int(round(clamped * 32767.0)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())


def _open_pcm_wav_or_transcode(path: Path) -> tuple[Path, Path | None]:
    """Return a standard PCM WAV readable by Python's wave module, transcoding IEEE-float WAV via FFmpeg if needed."""
    try:
        with wave.open(str(path), "rb"):
            return path, None
    except wave.Error:
        tmp_fd, tmp_name = tempfile.mkstemp(prefix="co_ae_pcm_", suffix=".wav")
        os.close(tmp_fd)
        tmp_path = Path(tmp_name)
        env = colabone_sanitized_subprocess_env()
        proc = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-y",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(path),
                "-c:a",
                "pcm_s24le",
                str(tmp_path),
            ],
            capture_output=True,
            text=True,
            check=False,
            stdin=subprocess.DEVNULL,
            env=env,
            timeout=180,
        )
        if proc.returncode != 0 or not tmp_path.is_file() or tmp_path.stat().st_size == 0:
            tmp_path.unlink(missing_ok=True)
            raise RuntimeError(f"无法将非标准 WAV 转为标准 PCM 格式：{proc.stderr[-200:]}")
        return tmp_path, tmp_path


def _read_wav_mono_decimated(path: Path, target_sr: int = 8000) -> tuple[Any, int]:
    """Stream-read a WAV file directly downsampled to ~target_sr (NumPy array or list) with bounded RAM."""
    pcm_path, cleanup_path = _open_pcm_wav_or_transcode(path)
    try:
        with wave.open(str(pcm_path), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            decim = max(1, int(sr // max(4000, target_sr)))
            eff_sr = max(4000, int(round(sr / float(decim))))
            chunk_frames = max(4096, sr * 5)
            try:
                import numpy as np  # type: ignore

                parts: list[Any] = []
                while True:
                    raw = wf.readframes(chunk_frames)
                    if not raw:
                        break
                    if sw == 2:
                        a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
                    elif sw == 4:
                        a = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
                    else:
                        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
                        v = (
                            b[:, 0].astype(np.int32)
                            | (b[:, 1].astype(np.int32) << 8)
                            | (b[:, 2].astype(np.int32) << 16)
                        )
                        v = np.where(v & 0x800000, v - 0x1000000, v)
                        a = v.astype(np.float32) / 8388608.0
                    if ch > 1:
                        usable = (len(a) // ch) * ch
                        a = a[:usable].reshape(-1, ch).mean(axis=1)
                    parts.append(a[::decim])
                if not parts:
                    return np.zeros(0, dtype=np.float32), eff_sr
                return np.concatenate(parts), eff_sr
            except Exception:
                samples, full_sr = _read_wav_mono_float(pcm_path)
                if decim > 1:
                    return samples[::decim], eff_sr
                return samples, full_sr
    finally:
        if cleanup_path is not None:
            cleanup_path.unlink(missing_ok=True)


def _safe_filename(name: str, fallback: str = "media.mp4") -> str:
    base = PurePosixPath(str(name or "").replace("\\", "/")).name.strip()
    if not base or base in (".", ".."):
        return fallback
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned[:160] or fallback


# ---------------------------------------------------------------------------
# 2. Remote GPU Runner (chunked uploads, probe + face cards, SAM 3 preview, 4-stage run)
# ---------------------------------------------------------------------------


class ColabOneAudioExtractRunner:
    """Orchestrates Universal Audio Extraction on the remote Colab GPU."""

    def __init__(self, comfy_manager: Any) -> None:
        self.comfy = comfy_manager
        base_root = (
            getattr(comfy_manager, "root", None)
            or getattr(getattr(comfy_manager, "runtime", None), "root", None)
            or getattr(getattr(comfy_manager, "store", None), "root", None)
            or "."
        )
        self.root = Path(base_root)
        self.env_mgr = ColabOneAudioExtractEnvManager(
            self.root,
            logger=lambda msg, lvl="info": self._log(msg, lvl),
        )
        self.uploads_dir = self.env_mgr.uploads_dir
        self._upload_lock = threading.Lock()
        self._active_uploads: dict[str, dict[str, Any]] = {}
        self._completed_uploads: dict[str, dict[str, Any]] = {}
        self._probe_cache: dict[str, dict[str, Any]] = {}
        self._load_uploads_index()

    def _log(self, msg: str, level: str = "info") -> None:
        log_fn = getattr(self.comfy, "log", None)
        if callable(log_fn):
            try:
                log_fn(msg, level)
            except Exception:
                pass

    def _uploads_index_path(self) -> Path:
        return self.uploads_dir / "index.json"

    def _load_uploads_index(self) -> None:
        if self.uploads_dir.is_dir() and not self.uploads_dir.is_symlink():
            try:
                for entry in self.uploads_dir.iterdir():
                    if entry.name.startswith(".part_") and entry.is_file() and not entry.is_symlink():
                        try:
                            entry.unlink(missing_ok=True)
                        except OSError:
                            pass
            except OSError:
                pass
        idx_path = self._uploads_index_path()
        if not idx_path.is_file() or idx_path.is_symlink():
            return
        try:
            raw = json.loads(idx_path.read_text("utf-8"))
            if isinstance(raw, dict):
                for mid, entry in raw.items():
                    if not isinstance(entry, dict):
                        continue
                    fp = Path(str(entry.get("path") or ""))
                    if fp.is_file() and not fp.is_symlink():
                        self._completed_uploads[str(mid)] = entry
        except Exception:
            pass

    def _save_uploads_index_locked(self) -> None:
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        atomic_json(self._uploads_index_path(), self._completed_uploads)

    def _evict_uploads_locked(self, reserve_bytes: int) -> None:
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        now = time.time()
        # Expire abandoned in-progress uploads past the idle TTL and unlink their .part_* files.
        stale_ids = [
            uid
            for uid, st in self._active_uploads.items()
            if (now - float(st.get("updated_at") or st.get("created_at") or 0.0))
            > ACTIVE_UPLOAD_IDLE_TTL_SEC
        ]
        for uid in stale_ids:
            st = self._active_uploads.pop(uid, None)
            if not st:
                continue
            part_fp = Path(str(st.get("part_path") or ""))
            try:
                if part_fp.exists() and not part_fp.is_symlink():
                    part_fp.unlink(missing_ok=True)
            except OSError:
                pass

        if len(self._active_uploads) >= MAX_ACTIVE_AUDIO_EXTRACT_UPLOADS:
            raise ValueError("并发声音提取上传会话数已达上限，请等待现有上传完成后再试")

        active_bytes = sum(
            max(int(st.get("received") or 0), int(st.get("total_size") or 0))
            for st in self._active_uploads.values()
        )
        entries = sorted(
            self._completed_uploads.items(),
            key=lambda kv: float(kv[1].get("last_used") or kv[1].get("created_at") or 0.0),
        )
        used = active_bytes + sum(int(v.get("size") or 0) for _, v in entries)
        evicted_any = False
        for mid, meta in entries:
            if used + reserve_bytes <= MAX_TOTAL_AUDIO_EXTRACT_UPLOAD_BYTES:
                break
            fp = Path(str(meta.get("path") or ""))
            try:
                if fp.exists() and not fp.is_symlink():
                    fp.unlink(missing_ok=True)
            except OSError:
                pass
            used = max(0, used - int(meta.get("size") or 0))
            self._completed_uploads.pop(mid, None)
            self._probe_cache.pop(mid, None)
            evicted_any = True
        if evicted_any:
            self._save_uploads_index_locked()
        if used + reserve_bytes > MAX_TOTAL_AUDIO_EXTRACT_UPLOAD_BYTES:
            raise ValueError("远端声音提取上传缓存已达 1.5 GB 上限，请清理缓存或减少同时保留的大文件")

    # ---- Chunked large-file upload API (up to 512 MiB MP4/MOV/MKV/WebM/WAV/FLAC) ----

    def init_chunk_upload(self, req: ColabOneAudioExtractUploadInitRequest) -> dict[str, Any]:
        safe_name = _safe_filename(req.filename)
        ext = PurePosixPath(safe_name).suffix.lstrip(".").lower()
        if ext not in ALLOWED_AUDIO_EXTRACT_INPUT_EXTENSIONS:
            raise ValueError(f"不支持的音视频格式：{ext or '未知'}")
        owner_scope = str(getattr(req, "owner_scope", "host") or "host").strip() or "host"
        with self._upload_lock:
            # Deduplicate strictly within the SAME owner scope (prevents cross-share/guest-to-host oracle)
            if req.sha256:
                for mid, meta in self._completed_uploads.items():
                    if (
                        str(meta.get("owner_scope") or "host") == owner_scope
                        and meta.get("sha256") == req.sha256
                        and int(meta.get("size") or 0) == req.total_size
                    ):
                        fp = Path(str(meta.get("path") or ""))
                        if fp.is_file() and not fp.is_symlink():
                            meta["last_used"] = time.time()
                            self._save_uploads_index_locked()
                            return {
                                "ok": True,
                                "upload_id": mid,
                                "media_input_id": mid,
                                "already_exists": True,
                                "filename": meta.get("filename") or safe_name,
                                "size": req.total_size,
                                "has_video": ext in ALLOWED_VIDEO_INPUT_EXTENSIONS,
                            }
            self._evict_uploads_locked(req.total_size)
            upload_id = uuid.uuid4().hex
            part_path = self.uploads_dir / f".part_{upload_id}.{ext}"
            if part_path.is_symlink():
                raise ValueError("上传临时文件不能是符号链接")
            part_path.write_bytes(b"")
            now = time.time()
            self._active_uploads[upload_id] = {
                "upload_id": upload_id,
                "owner_scope": owner_scope,
                "filename": safe_name,
                "ext": ext,
                "total_size": int(req.total_size),
                "expected_sha256": req.sha256,
                "received": 0,
                "part_path": str(part_path),
                "hasher": hashlib.sha256(),
                "created_at": now,
                "updated_at": now,
            }
            return {
                "ok": True,
                "upload_id": upload_id,
                "already_exists": False,
                "chunk_size": 4 * 1024 * 1024,
            }

    def append_chunk_upload(self, req: ColabOneAudioExtractUploadChunkRequest) -> dict[str, Any]:
        raw_b64 = req.data.strip()
        if len(raw_b64) > ((MAX_MEDIA_EXTRACT_CHUNK_BYTES + 2) // 3) * 4 + 16:
            raise ValueError("单个上传分片超过大小上限")
        try:
            chunk = base64.b64decode(raw_b64, validate=True)
        except Exception as exc:
            raise ValueError("分片数据 Base64 编码不合法") from exc
        if not chunk or len(chunk) > MAX_MEDIA_EXTRACT_CHUNK_BYTES:
            raise ValueError("分片字节长度超出允许范围")

        with self._upload_lock:
            state = self._active_uploads.get(req.upload_id)
            if state is None:
                raise ValueError("上传会话不存在或已过期，请重新上传")
            if int(req.offset) != int(state["received"]):
                raise ValueError(f"分片偏移不连续：期望 {state['received']}，实际 {req.offset}")
            new_total = int(state["received"]) + len(chunk)
            if new_total > int(state["total_size"]):
                raise ValueError("累计上传字节数超出声明的文件大小")
            part_path = Path(str(state["part_path"]))
            if part_path.is_symlink():
                raise ValueError("上传临时文件不能是符号链接")
            with part_path.open("ab") as fh:
                fh.write(chunk)
            state["hasher"].update(chunk)
            state["received"] = new_total
            state["updated_at"] = time.time()
            return {
                "ok": True,
                "upload_id": req.upload_id,
                "received": new_total,
                "total_size": int(state["total_size"]),
            }

    def finish_chunk_upload(self, req: ColabOneAudioExtractUploadFinishRequest) -> dict[str, Any]:
        with self._upload_lock:
            state = self._active_uploads.pop(req.upload_id, None)
            if state is None:
                # Idempotent if already finished
                existing = self._completed_uploads.get(req.upload_id)
                if existing is not None:
                    return {"ok": True, "media_input_id": req.upload_id, **existing}
                raise ValueError("上传会话不存在或已过期")
            part_path = Path(str(state["part_path"]))
            if int(state["received"]) != int(state["total_size"]):
                part_path.unlink(missing_ok=True)
                raise ValueError(
                    f"文件上传不完整：已接收 {state['received']} 字节，期望 {state['total_size']} 字节"
                )
            actual_sha = state["hasher"].hexdigest()
            expected_sha = req.sha256 or str(state.get("expected_sha256") or "")
            if expected_sha and actual_sha != expected_sha:
                part_path.unlink(missing_ok=True)
                raise ValueError("文件 SHA-256 校验失败，请重新上传")
            final_path = self.uploads_dir / f"{req.upload_id}.{state['ext']}"
            if final_path.is_symlink():
                part_path.unlink(missing_ok=True)
                raise ValueError("目标存储路径不能是符号链接")
            part_path.replace(final_path)
            now = time.time()
            meta = {
                "id": req.upload_id,
                "owner_scope": str(state.get("owner_scope") or "host"),
                "filename": state["filename"],
                "ext": state["ext"],
                "size": int(state["total_size"]),
                "sha256": actual_sha,
                "path": str(final_path),
                "has_video": state["ext"] in ALLOWED_VIDEO_INPUT_EXTENSIONS,
                "created_at": now,
                "last_used": now,
            }
            self._completed_uploads[req.upload_id] = meta
            self._save_uploads_index_locked()
            return {
                "ok": True,
                "media_input_id": req.upload_id,
                "filename": meta["filename"],
                "size": meta["size"],
                "sha256": actual_sha,
                "has_video": meta["has_video"],
            }

    def resolve_media_path(self, media_input_id: str) -> tuple[Path, dict[str, Any]]:
        mid = str(media_input_id or "").strip().lower()
        with self._upload_lock:
            meta = self._completed_uploads.get(mid)
            if meta is not None:
                fp = Path(str(meta.get("path") or ""))
                if fp.is_file() and not fp.is_symlink():
                    meta["last_used"] = time.time()
                    return fp, dict(meta)
        # Fallback: also allow regular comfyui input_id stored in comfy.store
        store = getattr(self.comfy, "store", None)
        if store is not None and hasattr(store, "input_file"):
            try:
                fname, fpath = store.input_file(mid)
                ext = Path(fname).suffix.lstrip(".").lower()
                return Path(fpath), {
                    "id": mid,
                    "filename": fname,
                    "ext": ext,
                    "has_video": ext in ALLOWED_VIDEO_INPUT_EXTENSIONS,
                }
            except Exception:
                pass
        raise ValueError(f"未找到对应的音视频输入文件：{mid}")

    # ---- FFprobe + Keyframes + Face Portrait Cards Probe ----

    def _ffprobe_media(self, media_path: Path) -> dict[str, Any]:
        env = colabone_sanitized_subprocess_env()
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels",
            "-of",
            "json",
            str(media_path),
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            stdin=subprocess.DEVNULL,
            env=env,
            timeout=60,
        )
        if proc.returncode != 0:
            return {
                "duration_sec": 0.0,
                "has_video": False,
                "has_audio": True,
                "width": 0,
                "height": 0,
                "fps": 25.0,
                "sample_rate": 48000,
                "channels": 2,
            }
        data = json.loads(proc.stdout or "{}")
        fmt = data.get("format") or {}
        dur = float(fmt.get("duration") or 0.0)
        has_video = False
        has_audio = False
        width = 0
        height = 0
        fps = 25.0
        sr = 48000
        channels = 2
        for st in data.get("streams") or []:
            ctype = str(st.get("codec_type") or "")
            if ctype == "video" and not has_video:
                has_video = True
                width = int(st.get("width") or 0)
                height = int(st.get("height") or 0)
                rate = str(st.get("r_frame_rate") or "25/1")
                if "/" in rate:
                    num, den = rate.split("/", 1)
                    try:
                        fps = max(1.0, float(num) / max(1.0, float(den)))
                    except Exception:
                        fps = 25.0
            elif ctype == "audio" and not has_audio:
                has_audio = True
                sr = int(st.get("sample_rate") or 48000)
                channels = int(st.get("channels") or 2)
        return {
            "duration_sec": round(dur, 3),
            "has_video": has_video,
            "has_audio": has_audio,
            "width": width,
            "height": height,
            "fps": round(fps, 3),
            "sample_rate": sr,
            "channels": channels,
        }

    def _detect_faces_on_keyframes(
        self, keyframe_entries: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Best-effort OpenCV Haar/DNN face portrait detector & color-histogram clusterer."""
        try:
            import cv2  # type: ignore
            import numpy as np  # type: ignore
        except Exception:
            return []
        cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if not cascade_path.is_file():
            return []
        detector = cv2.CascadeClassifier(str(cascade_path))
        clusters: list[dict[str, Any]] = []
        for kf in keyframe_entries:
            img_path = Path(str(kf.get("_path") or ""))
            if not img_path.is_file():
                continue
            bgr = cv2.imread(str(img_path))
            if bgr is None:
                continue
            h, w = bgr.shape[:2]
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            faces = detector.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=5, minSize=(42, 42))
            for x, y, fw, fh in faces:
                pad_x = int(fw * 0.22)
                pad_y = int(fh * 0.25)
                x1 = max(0, x - pad_x)
                y1 = max(0, y - pad_y)
                x2 = min(w, x + fw + pad_x)
                y2 = min(h, y + fh + pad_y)
                crop = bgr[y1:y2, x1:x2]
                if crop.size == 0:
                    continue
                hsv = cv2.cvtColor(cv2.resize(crop, (64, 64)), cv2.COLOR_BGR2HSV)
                hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256]).flatten()
                hist = hist / (float(np.linalg.norm(hist)) + 1e-8)
                best_ci = -1
                best_sim = -1.0
                for ci, cl in enumerate(clusters):
                    sim = float(np.dot(hist, cl["_hist"]))
                    if sim > best_sim:
                        best_sim = sim
                        best_ci = ci
                area = int(fw * fh)
                bbox_norm = [
                    round(x1 / float(max(1, w)), 4),
                    round(y1 / float(max(1, h)), 4),
                    round(x2 / float(max(1, w)), 4),
                    round(y2 / float(max(1, h)), 4),
                ]
                ok, jpg = cv2.imencode(".jpg", cv2.resize(crop, (144, 144)), [cv2.IMWRITE_JPEG_QUALITY, 86])
                thumb_url = (
                    "data:image/jpeg;base64," + base64.b64encode(jpg.tobytes()).decode("ascii")
                    if ok
                    else ""
                )
                ts = float(kf["time_sec"])
                if best_ci >= 0 and best_sim >= 0.78:
                    cl = clusters[best_ci]
                    cl["appearances"].append(ts)
                    cl["count"] += 1
                    if area > cl["_best_area"] and thumb_url:
                        cl["_best_area"] = area
                        cl["thumbnail_data_url"] = thumb_url
                        cl["representative_time_sec"] = ts
                        cl["bbox"] = bbox_norm
                elif len(clusters) < 12:
                    fid = f"face_{len(clusters) + 1:02d}"
                    clusters.append(
                        {
                            "face_id": fid,
                            "label": f"人物 {len(clusters) + 1}",
                            "thumbnail_data_url": thumb_url,
                            "representative_time_sec": ts,
                            "bbox": bbox_norm,
                            "appearances": [ts],
                            "count": 1,
                            "_best_area": area,
                            "_hist": hist,
                        }
                    )
        out: list[dict[str, Any]] = []
        for cl in clusters:
            out.append(
                {
                    "face_id": cl["face_id"],
                    "label": cl["label"],
                    "thumbnail_data_url": cl["thumbnail_data_url"],
                    "representative_time_sec": cl["representative_time_sec"],
                    "bbox": cl["bbox"],
                    "appearances": cl["appearances"][:20],
                    "count": cl["count"],
                }
            )
        return out

    def probe_media(self, req: ColabOneAudioExtractProbeRequest) -> dict[str, Any]:
        media_path, meta = self.resolve_media_path(req.media_input_id)
        info = self._ffprobe_media(media_path)
        dur = float(info["duration_sec"])
        start = min(dur, max(0.0, float(req.start_sec)))
        end = dur if req.end_sec <= 0.0 else min(dur, float(req.end_sec))
        if end <= start and dur > 0:
            end = dur
        keyframes: list[dict[str, Any]] = []
        faces: list[dict[str, Any]] = []
        env = colabone_sanitized_subprocess_env()
        with tempfile.TemporaryDirectory(prefix="co_ae_probe_") as td:
            if info["has_video"] and end > start:
                count = min(req.max_keyframes, max(1, int(math.ceil((end - start) / 4.0))))
                count = max(1, min(req.max_keyframes, count))
                for i in range(count):
                    frac = (i + 0.5) / float(count)
                    ts = start + (end - start) * frac
                    kf_path = Path(td) / f"kf_{i:02d}.jpg"
                    subprocess.run(
                        [
                            "ffmpeg",
                            "-nostdin",
                            "-y",
                            "-protocol_whitelist",
                            "file,pipe",
                            "-ss",
                            f"{ts:.3f}",
                            "-i",
                            str(media_path),
                            "-frames:v",
                            "1",
                            "-vf",
                            "scale='min(640,iw)':-2",
                            "-q:v",
                            "4",
                            str(kf_path),
                        ],
                        capture_output=True,
                        check=False,
                        stdin=subprocess.DEVNULL,
                        env=env,
                        timeout=60,
                    )
                    if kf_path.is_file() and kf_path.stat().st_size > 0:
                        b64 = base64.b64encode(kf_path.read_bytes()).decode("ascii")
                        keyframes.append(
                            {
                                "index": i,
                                "time_sec": round(ts, 2),
                                "data_url": f"data:image/jpeg;base64,{b64}",
                                "_path": str(kf_path),
                            }
                        )
                if req.detect_faces and keyframes:
                    faces = self._detect_faces_on_keyframes(keyframes)
                for kf in keyframes:
                    kf.pop("_path", None)

        return {
            "ok": True,
            "media_input_id": req.media_input_id,
            "filename": meta.get("filename") or media_path.name,
            **info,
            "keyframes": keyframes,
            "faces": faces,
        }

    def preview_sam3_mask(
        self,
        req: ColabOneAudioExtractSam3PreviewRequest,
        *,
        task_id: str = "",
        is_cancelled: Callable[[], bool] | None = None,
        on_progress: Callable[[float, str], None] | None = None,
    ) -> dict[str, Any]:
        media_path, _ = self.resolve_media_path(req.media_input_id)
        info = self._ffprobe_media(media_path)
        if not info["has_video"]:
            raise ValueError("SAM 3 画布掩码预览仅支持视频文件")
        dur = float(info.get("duration_sec") or 0.0)
        target_sec = max(0.0, float(req.frame_sec))
        if dur > 0.2 and target_sec >= dur:
            target_sec = max(0.0, dur - 0.1)
        env = colabone_sanitized_subprocess_env()
        effective_task_id = str(task_id or req.task_id or "").strip()
        with tempfile.TemporaryDirectory(prefix="co_ae_sam3_") as td:
            frame_path = Path(td) / "frame.png"
            fproc = subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-y",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-ss",
                    f"{target_sec:.3f}",
                    "-i",
                    str(media_path),
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale='min(960,iw)':-2",
                    str(frame_path),
                ],
                capture_output=True,
                text=True,
                check=False,
                stdin=subprocess.DEVNULL,
                env=env,
                timeout=60,
            )
            if fproc.returncode != 0 or not frame_path.is_file() or frame_path.stat().st_size == 0:
                raise ValueError(f"无法提取第 {target_sec:.2f} 秒视频帧，请调整时间点后重试")
            frame_b64 = base64.b64encode(frame_path.read_bytes()).decode("ascii")
            res = self.env_mgr.run_worker(
                "audio_sam",
                {
                    "action": "sam3_preview",
                    "frame_path": str(frame_path),
                    "points": [p.model_dump() for p in req.points],
                    "box": req.box,
                    "text_hint": req.text_hint,
                    "hf_token": req.hf_token,
                },
                task_id=effective_task_id,
                is_cancelled=is_cancelled,
                on_progress=on_progress,
                timeout_seconds=300.0,
            )
            res["frame_data_url"] = f"data:image/png;base64,{frame_b64}"
            if res.get("mask_png_b64"):
                res["mask_data_url"] = f"data:image/png;base64,{res['mask_png_b64']}"
            return res

    # ---- Cache status, readiness & cleanup ----

    def ensure_ready(
        self,
        task: Any,
        wf: dict[str, Any],
        *,
        hf_token: str = "",
        progress_range: tuple[float, float] = (0.0, 1.0),
    ) -> None:
        del hf_token
        lo, hi = progress_range
        if hasattr(task, "check"):
            task.check()
        if hasattr(task, "note"):
            task.note("万能声音提取引擎已就绪（模型按所选模式按需加载）")
        if hasattr(task, "progress"):
            task.progress = max(float(getattr(task, "progress", 0.0) or 0.0), float(hi))
        wf_id = str(wf.get("id") or "").strip()
        if wf_id and hasattr(self.comfy, "mark_native_pack_ready"):
            self.comfy.mark_native_pack_ready(wf_id)

    def inspect_model_cache(self) -> dict[str, Any]:
        return self.env_mgr.inspect_cache()

    def clear_model_cache(self, groups: list[str] | None = None) -> dict[str, Any]:
        targets = list(groups or [])
        clearing_uploads = not targets or "all" in targets or "audio_extract_uploads" in targets
        if clearing_uploads:
            with self._upload_lock:
                res = self.env_mgr.clear_cache(groups)
                self._completed_uploads.clear()
                self._active_uploads.clear()
                self._probe_cache.clear()
                return res
        return self.env_mgr.clear_cache(groups)

    # ---- Main 4-Stage Pipeline Execution ----

    def _parse_spec_from_overrides(self, overrides: dict[str, Any]) -> ColabOneAudioExtractSpec:
        def _val(key: str, default: Any) -> Any:
            v = overrides.get(f"pipeline.{key}")
            return default if v is None or v == "" else v

        def _as_bool(v: Any, default: bool) -> bool:
            if isinstance(v, bool):
                return v
            if isinstance(v, (int, float)):
                return bool(v)
            if isinstance(v, str):
                low = v.strip().lower()
                if low in ("true", "1", "yes", "on"):
                    return True
                if low in ("false", "0", "no", "off"):
                    return False
            return default

        visual_prompt = ColabOneAudioExtractVisualPrompt()
        raw_vp = str(_val("visual_prompt_json", "") or "").strip()
        if raw_vp:
            try:
                vp_obj = json.loads(raw_vp)
                if isinstance(vp_obj, dict):
                    visual_prompt = ColabOneAudioExtractVisualPrompt.model_validate(vp_obj)
            except Exception as exc:
                raise ValueError(f"视觉选区配置格式错误：{exc}") from exc

        return ColabOneAudioExtractSpec(
            scene_mode=str(_val("scene_mode", "cinema_drama")),
            quality_tier=str(_val("quality_tier", "ceiling_ensemble")),
            extraction_targets=str(_val("extraction_targets", "all_stems_and_speakers")),
            gender_filter=str(_val("gender_filter", "all")),
            text_prompt=str(_val("text_prompt", "")),
            tse_engine=str(_val("tse_engine", "voiceprint_hybrid")),
            start_sec=float(_val("start_sec", 0.0)),
            end_sec=float(_val("end_sec", 0.0)),
            dereverb_enabled=_as_bool(_val("dereverb_enabled", True), True),
            enhance_48k=_as_bool(_val("enhance_48k", True), True),
            super_res_48k=_as_bool(_val("super_res_48k", True), True),
            remove_crowd=_as_bool(_val("remove_crowd", False), False),
            auto_asr_golden=_as_bool(_val("auto_asr_golden", True), True),
            output_format=str(_val("output_format", "wav")),
            max_speakers=int(_val("max_speakers", 0)),
            window_seconds=float(_val("window_seconds", 45.0)),
            visual_prompt=visual_prompt,
        )

    def _ffmpeg_extract_audio_and_clip(
        self,
        media_path: Path,
        work_dir: Path,
        *,
        start_sec: float,
        end_sec: float,
        has_video: bool,
    ) -> tuple[Path, Path | None]:
        env = colabone_sanitized_subprocess_env()
        audio_out = work_dir / "source_48k.wav"
        cmd = ["ffmpeg", "-nostdin", "-y", "-protocol_whitelist", "file,pipe"]
        if start_sec > 0.0:
            cmd += ["-ss", f"{start_sec:.3f}"]
        cmd += ["-i", str(media_path)]
        if end_sec > start_sec:
            cmd += ["-t", f"{end_sec - start_sec:.3f}"]
        cmd += ["-vn", "-acodec", "pcm_s24le", "-ar", "48000", "-ac", "2", str(audio_out)]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            stdin=subprocess.DEVNULL,
            env=env,
            timeout=600,
        )
        if proc.returncode != 0 or not audio_out.is_file():
            raise RuntimeError(f"FFmpeg 音轨无损抽取失败：{proc.stderr[-300:]}")

        clipped_video: Path | None = None
        if has_video:
            if start_sec > 0.0 or end_sec > 0.0:
                clipped_video = work_dir / "source_clip.mp4"
                vcmd = ["ffmpeg", "-nostdin", "-y", "-protocol_whitelist", "file,pipe"]
                if start_sec > 0.0:
                    vcmd += ["-ss", f"{start_sec:.3f}"]
                vcmd += ["-i", str(media_path)]
                if end_sec > start_sec:
                    vcmd += ["-t", f"{end_sec - start_sec:.3f}"]
                vcmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", str(clipped_video)]
                vproc = subprocess.run(
                    vcmd,
                    capture_output=True,
                    text=True,
                    check=False,
                    stdin=subprocess.DEVNULL,
                    env=env,
                    timeout=600,
                )
                if vproc.returncode != 0 or not clipped_video.is_file():
                    clipped_video = media_path
            else:
                clipped_video = media_path
        return audio_out, clipped_video

    def _transcode_final_audio(self, src_wav: Path, dst_path: Path, fmt: str) -> Path:
        env = colabone_sanitized_subprocess_env()
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        if fmt == "flac":
            cmd = [
                "ffmpeg",
                "-nostdin",
                "-y",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(src_wav),
                "-ar",
                "48000",
                "-c:a",
                "flac",
                str(dst_path),
            ]
        else:
            cmd = [
                "ffmpeg",
                "-nostdin",
                "-y",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(src_wav),
                "-ar",
                "48000",
                "-c:a",
                "pcm_s24le",
                str(dst_path),
            ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            stdin=subprocess.DEVNULL,
            env=env,
            timeout=600,
        )
        if proc.returncode != 0 or not dst_path.is_file() or dst_path.stat().st_size == 0:
            dst_path.unlink(missing_ok=True)
            if fmt == "flac":
                raise RuntimeError(f"FFmpeg FLAC 无损编码失败：{(proc.stderr or '')[-300:]}")
            shutil.copy2(src_wav, dst_path)
        return dst_path

    def _slice_audio(self, src_wav: Path, dst_wav: Path, start_sec: float, end_sec: float) -> Path:
        env = colabone_sanitized_subprocess_env()
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-protocol_whitelist",
            "file,pipe",
            "-ss",
            f"{max(0.0, start_sec):.3f}",
            "-i",
            str(src_wav),
            "-t",
            f"{max(0.2, end_sec - start_sec):.3f}",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dst_wav),
        ]
        subprocess.run(
            cmd,
            capture_output=True,
            check=True,
            stdin=subprocess.DEVNULL,
            env=env,
            timeout=180,
        )
        return dst_wav

    def _render_speaker_masked_track(
        self,
        vocal_wav: Path,
        segments: list[dict[str, Any]],
        dst_wav: Path,
    ) -> Path:
        """Stream-render a single speaker's full-length dry track in 5-second chunks (<4 MiB RAM)."""
        merged = merge_speaker_segments(segments)
        dst_wav.parent.mkdir(parents=True, exist_ok=True)
        pcm_src, cleanup_path = _open_pcm_wav_or_transcode(vocal_wav)
        try:
            return self._render_speaker_masked_track_pcm(pcm_src, merged, dst_wav)
        finally:
            if cleanup_path is not None:
                cleanup_path.unlink(missing_ok=True)

    def _render_speaker_masked_track_pcm(
        self,
        vocal_wav: Path,
        merged: list[dict[str, Any]],
        dst_wav: Path,
    ) -> Path:
        try:
            import numpy as np  # type: ignore
        except ImportError:
            np = None

        if np is not None:
            try:
                with wave.open(str(vocal_wav), "rb") as src, wave.open(str(dst_wav), "wb") as out:
                    ch = src.getnchannels()
                    sw = src.getsampwidth()
                    sr = src.getframerate()
                    out.setnchannels(1)
                    out.setsampwidth(2)
                    out.setframerate(sr)
                    fade = max(1, int(sr * 0.025))
                    spans = [
                        (max(0, int(seg["start"] * sr)), max(0, int(seg["end"] * sr)))
                        for seg in merged
                        if seg["end"] > seg["start"]
                    ]
                    chunk_frames = max(4096, sr * 5)
                    pos = 0
                    while True:
                        raw = src.readframes(chunk_frames)
                        if not raw:
                            break
                        if sw == 2:
                            a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
                        elif sw == 4:
                            a = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
                        else:
                            b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
                            v = (
                                b[:, 0].astype(np.int32)
                                | (b[:, 1].astype(np.int32) << 8)
                                | (b[:, 2].astype(np.int32) << 16)
                            )
                            v = np.where(v & 0x800000, v - 0x1000000, v)
                            a = v.astype(np.float32) / 8388608.0
                        if ch > 1:
                            usable = (len(a) // ch) * ch
                            mono = a[:usable].reshape(-1, ch).mean(axis=1)
                        else:
                            mono = a
                        n_cur = len(mono)
                        mask = np.zeros(n_cur, dtype=np.float32)
                        c_end = pos + n_cur
                        for s_idx, e_idx in spans:
                            if e_idx <= pos or s_idx >= c_end:
                                continue
                            lo = max(pos, s_idx) - pos
                            hi = min(c_end, e_idx) - pos
                            seg_m = np.ones(hi - lo, dtype=np.float32)
                            f_in_end = min(hi, max(lo, s_idx + fade - pos))
                            if f_in_end > lo:
                                idxs = np.arange(lo, f_in_end, dtype=np.float32) + float(pos - s_idx)
                                seg_m[: f_in_end - lo] = np.minimum(seg_m[: f_in_end - lo], idxs / float(fade))
                            f_out_start = max(lo, min(hi, e_idx - fade - pos))
                            if hi > f_out_start:
                                rem = float(e_idx - 1 - pos) - np.arange(f_out_start, hi, dtype=np.float32)
                                seg_m[f_out_start - lo :] = np.minimum(
                                    seg_m[f_out_start - lo :], np.maximum(0.0, rem / float(fade))
                                )
                            mask[lo:hi] = np.maximum(mask[lo:hi], seg_m)
                        gated = np.clip(mono * mask, -1.0, 1.0)
                        pcm16 = np.round(gated * 32767.0).astype("<i2")
                        out.writeframes(pcm16.tobytes())
                        pos = c_end
                return dst_wav
            except Exception:
                dst_wav.unlink(missing_ok=True)

        mono, sr = _read_wav_mono_float(vocal_wav)
        fade = max(1, int(sr * 0.025))
        spans = [
            (max(0, int(seg["start"] * sr)), max(0, int(seg["end"] * sr)))
            for seg in merged
            if seg["end"] > seg["start"]
        ]
        n = len(mono)
        mask_py = [0.0] * n
        for s_idx, e_idx in spans:
            s0 = max(0, s_idx)
            e0 = min(n, e_idx)
            for i in range(s0, e0):
                val = 1.0
                if i - s0 < fade:
                    val = min(val, float(i - s0) / float(fade))
                if e0 - 1 - i < fade:
                    val = min(val, float(e0 - 1 - i) / float(fade))
                if val > mask_py[i]:
                    mask_py[i] = val
        pcm = array.array(
            "h",
            (int(round(max(-1.0, min(1.0, mono[i] * mask_py[i])) * 32767.0)) for i in range(n)),
        )
        with wave.open(str(dst_wav), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(sr)
            out.writeframes(pcm.tobytes())
        return dst_wav

    def run(
        self,
        task: Any,
        wf: dict[str, Any],
        req: WorkflowRunRequest,
        resolved_inputs: list[tuple[str, str, Path]] | dict[str, tuple[Path, str]],
    ) -> list[dict[str, Any]]:
        started = time.monotonic()
        overrides = dict(req.overrides or {})
        spec = self._parse_spec_from_overrides(overrides)
        hf_token = str(req.hf_token or "").strip()

        input_map: dict[str, tuple[Path, str]] = {}
        if isinstance(resolved_inputs, dict):
            for k, v in resolved_inputs.items():
                input_map[str(k)] = (Path(v[0]), str(v[1]))
        else:
            for field_key, fname, fpath in resolved_inputs or []:
                input_map[str(field_key)] = (Path(fpath), str(fname))

        def is_cancelled() -> bool:
            ev = getattr(task, "cancel", None)
            if ev is not None and hasattr(ev, "is_set") and ev.is_set():
                return True
            return bool(getattr(task, "cancelled", False))

        def report(pct: float, msg: str) -> None:
            if hasattr(task, "check"):
                task.check()
            frac = max(0.0, min(0.995, float(pct) / 100.0))
            if hasattr(task, "update"):
                task.update(progress=round(frac, 4), message=msg)
            else:
                task.progress = round(frac, 4)
                task.message = msg
            if hasattr(task, "note"):
                task.note(msg)
            self._log(f"[声音提取 {pct:.0f}%] {msg}", "info")

        prev_cancel_hook = getattr(task, "cancel_hook", None)
        if hasattr(task, "cancel_hook"):
            task.cancel_hook = lambda: self.env_mgr.cancel_task_workers(getattr(task, "id", ""))
        try:
            return self._run_pipeline_body(task, wf, req, spec, hf_token, input_map, started, is_cancelled, report)
        finally:
            if hasattr(task, "cancel_hook"):
                task.cancel_hook = prev_cancel_hook

    def _run_pipeline_body(
        self,
        task: Any,
        wf: dict[str, Any],
        req: WorkflowRunRequest,
        spec: ColabOneAudioExtractSpec,
        hf_token: str,
        input_map: dict[str, tuple[Path, str]],
        started: float,
        is_cancelled: Callable[[], bool],
        report: Callable[[float, str], None],
    ) -> list[dict[str, Any]]:
        overrides = dict(req.overrides or {})

        # Resolve primary input media (prefer chunked media_input_id, fallback to 1.audio)
        media_input_id = str(overrides.get("pipeline.media_input_id") or "").strip()
        if media_input_id:
            media_path, media_meta = self.resolve_media_path(media_input_id)
        elif "1.audio" in input_map:
            fpath, fname = input_map["1.audio"]
            media_path = Path(fpath)
            ext = Path(fname).suffix.lstrip(".").lower()
            media_meta = {"filename": fname, "ext": ext, "has_video": ext in ALLOWED_VIDEO_INPUT_EXTENSIONS}
        else:
            raise ValueError("请先上传源视频或音频文件（支持 MP4/MOV/MKV/WebM/WAV/MP3/FLAC）")

        ref_audio_path: Path | None = None
        if "pipeline.target_ref_audio" in input_map:
            ref_audio_path = Path(input_map["pipeline.target_ref_audio"][0])

        info = self._ffprobe_media(media_path)
        if not info.get("has_audio", True):
            raise ValueError("源视频不包含音频轨道，无法执行声音提取")
        total_media_dur = float(info.get("duration_sec") or 0.0)
        if total_media_dur > 0.0 and spec.start_sec >= total_media_dur:
            raise ValueError("起始裁切时间超出源媒体总时长，请调整裁切区间")
        has_video = bool(info["has_video"] or media_meta.get("has_video"))
        vram_mib = int(getattr(self.comfy, "gpu_vram_mib", lambda: 24576)() or 24576)
        plan = resolve_audio_extract_plan(
            spec,
            vram_mib=vram_mib,
            hf_token_present=bool(hf_token),
            has_video_stream=has_video,
            has_ref_audio=ref_audio_path is not None,
        )

        source_stem = _safe_filename(Path(str(media_meta.get("filename") or media_path.name)).stem, "extract")
        out_ext = "flac" if spec.output_format == "flac" else "wav"

        # Proactive on-demand LRU reclaim of idle workflow weights when remote disk is tight.
        min_disk_mib = int(wf.get("min_disk_mib") or 20_480)
        if min_disk_mib > 0:
            try:
                cached_ae_bytes = int(self.env_mgr.inspect_cache().get("total_bytes") or 0)
            except Exception:
                cached_ae_bytes = 0
            req_bytes = max(4 * 1024**3, min_disk_mib * 1024 * 1024 - cached_ae_bytes)
            usage_path = self.env_mgr.cache_root if self.env_mgr.cache_root.exists() else self.env_mgr.root
            try:
                free_bytes = int(shutil.disk_usage(usage_path).free)
            except OSError:
                free_bytes = req_bytes
            if free_bytes < req_bytes:
                reclaim_fn = getattr(self.comfy, "reclaim_disk_for_workflow", None)
                if callable(reclaim_fn):
                    try:
                        from server.disk_reclaim import ColabOneDiskKeepSet

                        keep_groups = {
                            gid
                            for gid in COLABONE_AUDIO_CACHE_GROUPS
                            if gid != "audio_extract_uploads"
                        }
                        reclaim_fn(
                            req_bytes,
                            active_keep=ColabOneDiskKeepSet(
                                audio_extract_groups=keep_groups,
                                keep_audio_extract_hf_cache=True,
                                live_components={"sensevoice_small"},
                            ),
                            task=task,
                            usage_path=usage_path,
                        )
                    except Exception as exc:
                        self._log(
                            f"声音提取前远端磁盘自动回收失败（继续尝试执行）：{exc}",
                            "warning",
                        )

        with tempfile.TemporaryDirectory(prefix="co_ae_run_") as td:
            work_dir = Path(td)
            report(4.0, "Stage 0：正在无损抽取 48kHz PCM 音轨并校验裁切区间...")
            audio_48k, clip_video = self._ffmpeg_extract_audio_and_clip(
                media_path,
                work_dir,
                start_sec=spec.start_sec,
                end_sec=spec.end_sec,
                has_video=has_video,
            )
            audio_info = self._ffprobe_media(audio_48k)
            clip_duration = float(audio_info["duration_sec"] or info["duration_sec"] or 0.0)
            windows = plan_sliding_windows(clip_duration, window_sec=spec.window_seconds, overlap_sec=5.0)
            sep_model_dir = self.env_mgr.group_dir("audio_sep_roformer")
            cv_cache_dir = self.env_mgr.group_dir("audio_clearvoice")
            diar_cache_dir = self.env_mgr.group_dir("audio_diar_voiceprint")

            manifest_items: list[dict[str, Any]] = []
            produced_files: list[tuple[Path, str, dict[str, Any]]] = []

            def register_stem(
                wav_path: Path,
                *,
                stem_key: str,
                label: str,
                category: str,
                gender: str = "unknown",
                f0_hz: float = 0.0,
                language: str = "",
                emotion: str = "",
                ref_text: str = "",
                is_golden_clip: bool = False,
                parent_speaker_id: str = "",
                similarity: float | None = None,
                engine_used: str = "",
            ) -> None:
                if not wav_path.is_file() or wav_path.stat().st_size == 0:
                    return
                fname = f"{source_stem}_{stem_key}.{out_ext}"
                final_file = work_dir / "exports" / fname
                self._transcode_final_audio(wav_path, final_file, out_ext)
                s_info = self._ffprobe_media(final_file)
                try:
                    mono_probe, sr_probe = _read_wav_mono_decimated(wav_path, target_sr=8000)
                    snr_db = estimate_snr_db(mono_probe, sr_probe)
                except Exception:
                    snr_db = 0.0
                item_meta: dict[str, Any] = {
                    "stem_key": stem_key,
                    "filename": fname,
                    "label": label,
                    "category": category,
                    "gender": gender,
                    "f0_median_hz": f0_hz,
                    "language": language,
                    "emotion": emotion,
                    "ref_text": ref_text,
                    "duration_sec": float(s_info.get("duration_sec") or 0.0),
                    "sample_rate": int(s_info.get("sample_rate") or 48000),
                    "channels": int(s_info.get("channels") or 1),
                    "snr_db": snr_db,
                    "is_golden_clip": is_golden_clip,
                    "parent_speaker_id": parent_speaker_id,
                    "engine_used": engine_used,
                }
                if similarity is not None:
                    item_meta["similarity"] = round(float(similarity), 4)
                produced_files.append((final_file, fname, item_meta))

            def run_golden_asr_batch(queue_items: list[dict[str, Any]]) -> None:
                if not queue_items:
                    return
                asr_map: dict[str, dict[str, str]] = {}
                if "golden_clip_and_sensevoice_asr" in plan["stages"]:
                    report(88.0, "Stage 4：正在调用 SenseVoiceSmall 识别角色黄金切片台词与情绪...")
                    try:
                        asr_res = self.env_mgr.run_worker(
                            "audio_asr",
                            {
                                "items": [{"id": x["id"], "path": x["path"]} for x in queue_items],
                                "sensevoice_dir": str(self.env_mgr.shared_sensevoice_dir),
                                "hf_token": hf_token,
                            },
                            task_id=task.id,
                            is_cancelled=is_cancelled,
                        )
                        asr_map = dict(asr_res.get("results") or {})
                    except Exception as asr_exc:
                        self._log(f"SenseVoiceSmall 台词自动识别已跳过（不影响音轨导出）：{asr_exc}", "warning")
                for g_item in queue_items:
                    asr_info = asr_map.get(g_item["id"]) or {}
                    register_stem(
                        Path(g_item["path"]),
                        stem_key=g_item["id"],
                        label=g_item["label"],
                        category="voice_clone",
                        gender=g_item["gender"],
                        f0_hz=g_item["f0_hz"],
                        language=str(asr_info.get("language") or "zh"),
                        emotion=str(asr_info.get("emotion") or "neutral"),
                        ref_text=str(asr_info.get("text") or ""),
                        is_golden_clip=True,
                        parent_speaker_id=g_item["gid"],
                        similarity=g_item["similarity"],
                        engine_used="golden_clip_sensevoice",
                    )

            # ---- Route A: Meta SAM 3 + SAM Audio Visual or Text Prompt ----
            if "sam3_visual_audio" in plan["stages"] or "sam_audio_text" in plan["stages"] or "flowsep_text_fallback" in plan["stages"]:
                is_visual = "sam3_visual_audio" in plan["stages"]
                if "flowsep_text_fallback" in plan["stages"]:
                    try:
                        self.env_mgr.ensure_optional_repo(
                            "flowsep",
                            task_id=task.id,
                            is_cancelled=is_cancelled,
                        )
                    except Exception as exc:
                        self._log(f"FlowSep 兜底仓库拉取跳过：{exc}", "warning")
                vp_payload = spec.visual_prompt.model_dump()
                if is_visual and clip_video is not None and clip_video != media_path and spec.start_sec > 0.0:
                    vp_payload["frame_sec"] = max(0.0, float(vp_payload.get("frame_sec") or 0.0) - spec.start_sec)
                report(15.0, "Stage 1：正在执行 Meta SAM Audio 万能视觉/文本抠音...")
                sam_job_payload = {
                    "action": "sam_audio_visual" if is_visual else "sam_audio_text",
                    "audio_path": str(audio_48k),
                    "video_path": str(clip_video) if clip_video else "",
                    "video_fps": info["fps"],
                    "output_dir": str(work_dir / "sam_out"),
                    "text_prompt": spec.text_prompt,
                    "visual_prompt": vp_payload,
                    "sam_model_repo": plan["sam_model_repo"],
                    "predict_spans": plan["sam_predict_spans"],
                    "reranking_candidates": plan["sam_reranking_candidates"],
                    "hf_token": hf_token,
                    "flowsep_repo_dir": str(self.env_mgr.repos_root / "flowsep"),
                }
                sam_res = self.env_mgr.run_worker(
                    "audio_sam",
                    sam_job_payload,
                    task_id=task.id,
                    is_cancelled=is_cancelled,
                    on_progress=lambda p, m: report(15.0 + p * 0.65, m),
                )
                if not is_visual and sam_res.get("gated_required") and not sam_res.get("ok") and hf_token:
                    report(22.0, "当前 HF Token 未获 Meta SAM Audio 授权，正在拉取并切换至无门控 FlowSep 兜底...")
                    try:
                        self.env_mgr.ensure_optional_repo(
                            "flowsep",
                            task_id=task.id,
                            is_cancelled=is_cancelled,
                        )
                        fallback_job = dict(sam_job_payload)
                        fallback_job["hf_token"] = ""
                        sam_res = self.env_mgr.run_worker(
                            "audio_sam",
                            fallback_job,
                            task_id=task.id,
                            is_cancelled=is_cancelled,
                            on_progress=lambda p, m: report(25.0 + p * 0.55, m),
                        )
                    except Exception as exc:
                        self._log(f"FlowSep 兜底回退失败：{exc}", "warning")
                if sam_res.get("gated_required") and not sam_res.get("ok"):
                    raise ValueError(str(sam_res.get("error") or "该模式需要已获授权的 Hugging Face Token"))
                tgt = Path(str(sam_res.get("target_path") or ""))
                res_p = Path(str(sam_res.get("residual_path") or ""))
                eng = str(sam_res.get("engine") or plan["sam_model_repo"])
                if tgt.is_file():
                    register_stem(
                        tgt,
                        stem_key="sam_target",
                        label=f"目标抠音：{spec.text_prompt or '画布选定声源'}",
                        category="voice_clone" if is_visual else "sfx",
                        engine_used=eng,
                    )
                    if is_visual and "golden_clip_and_sensevoice_asr" in plan["stages"]:
                        mono_t, sr_t = _read_wav_mono_decimated(tgt, target_sr=8000)
                        ginfo_t = estimate_pitch_gender(mono_t, sr_t)
                        golden_t = select_golden_voice_clip(mono_t, sr_t, [], min_sec=5.0, max_sec=10.0)
                        if golden_t["duration_sec"] >= 2.0:
                            gt_wav = work_dir / "sam_target_golden.wav"
                            self._slice_audio(tgt, gt_wav, golden_t["start_sec"], golden_t["end_sec"])
                            run_golden_asr_batch(
                                [
                                    {
                                        "id": "sam_target_golden",
                                        "path": str(gt_wav),
                                        "gid": "SAM_TARGET",
                                        "label": f"画布锁音黄金切片（{golden_t['duration_sec']:.1f}s）",
                                        "gender": ginfo_t["gender"],
                                        "f0_hz": float(ginfo_t["f0_median_hz"]),
                                        "similarity": None,
                                    }
                                ]
                            )
                if res_p.is_file():
                    register_stem(
                        res_p,
                        stem_key="sam_residual",
                        label="背景残余音轨（去除目标后）",
                        category="bgm",
                        engine_used=eng,
                    )

            # ---- Route B: ClearerVoice Visual Face Lip-Sync AV-TSE ----
            elif "clearvoice_av_tse" in plan["stages"]:
                report(18.0, "Stage 1：正在执行 ClearerVoice AV_MossFormer2_TSE_16K 人脸唇动锁音...")
                av_res = self.env_mgr.run_worker(
                    "audio_sep",
                    {
                        "action": "clearvoice_av_tse",
                        "input_path": str(clip_video or media_path),
                        "output_dir": str(work_dir / "av_tse"),
                        "model_dir": str(sep_model_dir),
                        "cache_dir": str(cv_cache_dir),
                        "face_track_ids": list(spec.visual_prompt.face_track_ids or []),
                        "face_bboxes": list(spec.visual_prompt.face_bboxes or []),
                    },
                    task_id=task.id,
                    is_cancelled=is_cancelled,
                    on_progress=lambda p, m: report(18.0 + p * 0.55, m),
                )
                av_wavs = [Path(f) for f in (av_res.get("files") or []) if str(f).lower().endswith(".wav")]
                av_golden_queue: list[dict[str, Any]] = []
                for idx, wav_p in enumerate(av_wavs):
                    final_p = wav_p
                    if spec.super_res_48k:
                        report(76.0, f"Stage 4：正在将人物 {idx + 1} 干声超分还原至 48kHz...")
                        sr_res = self.env_mgr.run_worker(
                            "audio_sep",
                            {
                                "action": "clearvoice_sr48k",
                                "input_path": str(wav_p),
                                "output_dir": str(work_dir / f"av_sr_{idx}"),
                                "model_dir": str(sep_model_dir),
                                "cache_dir": str(cv_cache_dir),
                            },
                            task_id=task.id,
                            is_cancelled=is_cancelled,
                        )
                        if sr_res.get("files"):
                            final_p = Path(str(sr_res["files"][0]))
                    mono_p, sr_p = _read_wav_mono_decimated(final_p, target_sr=8000)
                    ginfo = estimate_pitch_gender(mono_p, sr_p)
                    face_tag = (
                        spec.visual_prompt.face_track_ids[idx]
                        if idx < len(spec.visual_prompt.face_track_ids)
                        else f"FACE_{idx + 1:02d}"
                    )
                    register_stem(
                        final_p,
                        stem_key=f"face_speaker_{idx + 1:02d}",
                        label=f"视觉锁音人物 {idx + 1}",
                        category="voice_clone",
                        gender=ginfo["gender"],
                        f0_hz=ginfo["f0_median_hz"],
                        parent_speaker_id=face_tag,
                        engine_used="av_mossformer2_tse_16k",
                    )
                    if "golden_clip_and_sensevoice_asr" in plan["stages"]:
                        golden_av = select_golden_voice_clip(mono_p, sr_p, [], min_sec=5.0, max_sec=10.0)
                        if golden_av["duration_sec"] >= 2.0:
                            g_wav = work_dir / f"face_{idx + 1:02d}_golden.wav"
                            self._slice_audio(final_p, g_wav, golden_av["start_sec"], golden_av["end_sec"])
                            av_golden_queue.append(
                                {
                                    "id": f"face_speaker_{idx + 1:02d}_golden",
                                    "path": str(g_wav),
                                    "gid": face_tag,
                                    "label": f"视觉锁音人物 {idx + 1} 黄金切片（{golden_av['duration_sec']:.1f}s）",
                                    "gender": ginfo["gender"],
                                    "f0_hz": float(ginfo["f0_median_hz"]),
                                    "similarity": None,
                                }
                            )
                run_golden_asr_batch(av_golden_queue)

            # ---- Route C: 4-Stage Ceiling Discriminative Pipeline (Cinema / Anime / Music MV) ----
            else:
                eff_targets = str(plan["extraction_targets"])
                export_macro_stems = eff_targets in (
                    "all_stems_and_speakers",
                    "dialogue_bgm_sfx",
                    "instruments_6stem",
                )
                vocals_wav: Path = audio_48k
                if "instruments_6stem" in plan["stages"]:
                    report(12.0, "Stage 1：正在执行 BS-RoFormer-SW 6 轨分乐器分离...")
                    inst_res = self.env_mgr.run_worker(
                        "audio_sep",
                        {
                            "action": "instruments_6stem",
                            "input_path": str(audio_48k),
                            "output_dir": str(work_dir / "stems_6"),
                            "model_dir": str(sep_model_dir),
                            "hf_token": hf_token,
                        },
                        task_id=task.id,
                        is_cancelled=is_cancelled,
                        on_progress=lambda p, m: report(12.0 + p * 0.22, m),
                    )
                    stems_6 = dict(inst_res.get("stems") or {})
                    inst_labels = {
                        "vocals": ("主唱人声", "dialogue"),
                        "drums": ("鼓组（Drums）", "instrument"),
                        "bass": ("贝斯（Bass）", "instrument"),
                        "guitar": ("吉他（Guitar）", "instrument"),
                        "piano": ("钢琴（Piano）", "instrument"),
                        "other": ("其他乐器（Other）", "instrument"),
                    }
                    if export_macro_stems:
                        for k, (lbl, cat) in inst_labels.items():
                            if k in stems_6:
                                register_stem(
                                    Path(stems_6[k]),
                                    stem_key=f"inst_{k}",
                                    label=lbl,
                                    category=cat,
                                    engine_used=str(inst_res.get("engine") or "bs_roformer_sw_6stem"),
                                )
                    if "vocals" in stems_6:
                        vocals_wav = Path(stems_6["vocals"])
                elif "bandit_3stem" in plan["stages"]:
                    report(12.0, "Stage 1：正在执行 Bandit v2 多语种影视三轨分离（对白/配乐/拟音）...")
                    b_res = self.env_mgr.run_worker(
                        "audio_sep",
                        {
                            "action": "bandit_3stem",
                            "input_path": str(audio_48k),
                            "output_dir": str(work_dir / "stems_3"),
                            "model_dir": str(sep_model_dir),
                            "hf_token": hf_token,
                        },
                        task_id=task.id,
                        is_cancelled=is_cancelled,
                        on_progress=lambda p, m: report(12.0 + p * 0.18, m),
                    )
                    stems_3 = dict(b_res.get("stems") or {})
                    speech_p = stems_3.get("speech") or stems_3.get("dialogue")
                    music_p = stems_3.get("music")
                    sfx_p = stems_3.get("effects") or stems_3.get("sfx")
                    if speech_p:
                        vocals_wav = Path(speech_p)
                        if export_macro_stems:
                            register_stem(vocals_wav, stem_key="dialogue_raw", label="完整对白（Speech）", category="dialogue", engine_used="bandit_v2_multilang")
                    if music_p and export_macro_stems:
                        register_stem(Path(music_p), stem_key="bgm_music", label="纯配乐 BGM（Music）", category="bgm", engine_used="bandit_v2_multilang")
                    if sfx_p and export_macro_stems:
                        register_stem(Path(sfx_p), stem_key="sfx_effects", label="环境与拟音（SFX）", category="sfx", engine_used="bandit_v2_multilang")

                # Stage 2: Vocal purification
                if "roformer_vocals_ensemble" in plan["stages"] or "roformer_vocals_single" in plan["stages"]:
                    use_ens = "roformer_vocals_ensemble" in plan["stages"]
                    report(34.0, "Stage 2：正在执行 RoFormer 极净人声提纯...")
                    rv_res = self.env_mgr.run_worker(
                        "audio_sep",
                        {
                            "action": "roformer_vocals",
                            "input_path": str(vocals_wav),
                            "output_dir": str(work_dir / "roformer_v"),
                            "model_dir": str(sep_model_dir),
                            "ensemble": use_ens,
                            "hf_token": hf_token,
                        },
                        task_id=task.id,
                        is_cancelled=is_cancelled,
                        on_progress=lambda p, m: report(34.0 + p * 0.14, m),
                    )
                    rv_stems = dict(rv_res.get("stems") or {})
                    if not rv_stems.get("vocals"):
                        msg = f"Stage 2 RoFormer 人声提纯未产出 vocals 音轨（返回分轨：{sorted(rv_stems.keys())}）"
                        self._log(msg, "warning")
                        raise RuntimeError(msg)
                    vocals_wav = Path(rv_stems["vocals"])

                if "crowd_remove" in plan["stages"]:
                    report(49.0, "Stage 2：正在剥离现场观众欢呼与掌声...")
                    cr_res = self.env_mgr.run_worker(
                        "audio_sep",
                        {
                            "action": "crowd_remove",
                            "input_path": str(vocals_wav),
                            "output_dir": str(work_dir / "crowd_clean"),
                            "model_dir": str(sep_model_dir),
                            "hf_token": hf_token,
                        },
                        task_id=task.id,
                        is_cancelled=is_cancelled,
                    )
                    cr_stems = dict(cr_res.get("stems") or {})
                    cleaned = cr_stems.get("other") or cr_stems.get("vocals")
                    if not cleaned:
                        msg = f"Stage 2 观众欢呼剥离未产出目标洁净音轨（返回分轨：{sorted(cr_stems.keys())}）"
                        self._log(msg, "warning")
                        raise RuntimeError(msg)
                    vocals_wav = Path(cleaned)

                if "dereverb" in plan["stages"]:
                    report(53.0, "Stage 2：正在运行 Mel-Band RoFormer 录音棚去混响...")
                    dr_res = self.env_mgr.run_worker(
                        "audio_sep",
                        {
                            "action": "dereverb",
                            "input_path": str(vocals_wav),
                            "output_dir": str(work_dir / "dereverb"),
                            "model_dir": str(sep_model_dir),
                            "hf_token": hf_token,
                        },
                        task_id=task.id,
                        is_cancelled=is_cancelled,
                    )
                    dr_stems = dict(dr_res.get("stems") or {})
                    if not dr_stems.get("noreverb"):
                        msg = f"Stage 2 录音棚去混响未产出 noreverb 干声音轨（返回分轨：{sorted(dr_stems.keys())}）"
                        self._log(msg, "warning")
                        raise RuntimeError(msg)
                    vocals_wav = Path(dr_stems["noreverb"])

                if "clearvoice_se48k" in plan["stages"]:
                    report(58.0, "Stage 2：正在运行 MossFormer2_SE_48K 录音棚级降噪...")
                    se_res = self.env_mgr.run_worker(
                        "audio_sep",
                        {
                            "action": "clearvoice_se48k",
                            "input_path": str(vocals_wav),
                            "output_dir": str(work_dir / "se48k"),
                            "model_dir": str(sep_model_dir),
                            "cache_dir": str(cv_cache_dir),
                        },
                        task_id=task.id,
                        is_cancelled=is_cancelled,
                    )
                    if se_res.get("files"):
                        vocals_wav = Path(str(se_res["files"][0]))

                if eff_targets in ("all_stems_and_speakers", "speakers_only"):
                    register_stem(
                        vocals_wav,
                        stem_key="vocals_pure_dry",
                        label="总极净人声干声（去伴奏去混响）",
                        category="dialogue",
                        engine_used="roformer_dereverb_se48k",
                    )

                # Direct Male / Female Chorus split (for Music MV or explicit gender_split)
                if "male_female_chorus" in plan["stages"]:
                    report(63.0, "Stage 3：正在运行 BS-RoFormer Male-Female 直接分离男声与女声...")
                    mf_res = self.env_mgr.run_worker(
                        "audio_sep",
                        {
                            "action": "male_female_chorus",
                            "input_path": str(vocals_wav),
                            "output_dir": str(work_dir / "male_female"),
                            "model_dir": str(sep_model_dir),
                            "hf_token": hf_token,
                        },
                        task_id=task.id,
                        is_cancelled=is_cancelled,
                    )
                    mf_stems = dict(mf_res.get("stems") or {})
                    if not (mf_stems.get("male") or mf_stems.get("female")):
                        msg = f"Stage 3 男女声直接分轨未产出 male/female 音轨（返回分轨：{sorted(mf_stems.keys())}）"
                        self._log(msg, "warning")
                        raise RuntimeError(msg)
                    if mf_stems.get("male") and spec.gender_filter in ("all", "male_only", "split_both"):
                        register_stem(Path(mf_stems["male"]), stem_key="chorus_male", label="合唱纯男声分轨", category="voice_clone", gender="male", engine_used="bs_roformer_male_female")
                    if mf_stems.get("female") and spec.gender_filter in ("all", "female_only", "split_both"):
                        register_stem(Path(mf_stems["female"]), stem_key="chorus_female", label="合唱纯女声分轨", category="voice_clone", gender="female", engine_used="bs_roformer_male_female")

                # Stage 3: Multi-speaker diarization + global cross-window reconciliation + golden clips
                if "diarize_and_split_speakers" in plan["stages"]:
                    report(68.0, f"Stage 3：正在按 {len(windows)} 个滑窗执行多说话人日志化与全局声纹对齐...")
                    all_window_tracks: list[dict[str, Any]] = []
                    raw_window_results: list[tuple[dict[str, float], dict[str, Any]]] = []
                    for w_info in windows:
                        w_idx = int(w_info["index"])
                        if len(windows) == 1:
                            w_wav = vocals_wav
                        else:
                            w_wav = work_dir / f"win_{w_idx:03d}.wav"
                            self._slice_audio(vocals_wav, w_wav, w_info["start"], w_info["end"])
                        d_res = self.env_mgr.run_worker(
                            "audio_diar",
                            {
                                "action": "diarize_and_cluster",
                                "input_path": str(w_wav),
                                "cache_dir": str(diar_cache_dir),
                                "hf_token": hf_token,
                                "max_speakers": spec.max_speakers,
                            },
                            task_id=task.id,
                            is_cancelled=is_cancelled,
                        )
                        raw_window_results.append((w_info, d_res))
                        for local_spk, smeta in (d_res.get("speakers") or {}).items():
                            all_window_tracks.append(
                                {
                                    "window_index": w_idx,
                                    "local_speaker": local_spk,
                                    "embedding": smeta.get("embedding") or [],
                                    "duration_sec": float(smeta.get("duration_sec") or 0.0),
                                }
                            )

                    global_map = merge_window_speaker_embeddings(
                        all_window_tracks,
                        similarity_threshold=0.70,
                        max_speakers=spec.max_speakers,
                    )
                    global_segments: dict[str, list[dict[str, Any]]] = {}
                    global_emb_acc: dict[str, tuple[list[float], float]] = {}
                    global_gender: dict[str, dict[str, Any]] = {}
                    overlap_spans: list[tuple[float, float]] = []
                    for w_info, d_res in raw_window_results:
                        w_idx = int(w_info["index"])
                        offset = float(w_info["start"])
                        for seg in d_res.get("segments") or []:
                            gid = global_map.get((w_idx, str(seg["speaker"])), "SPEAKER_01")
                            g_seg = {
                                "start": round(offset + float(seg["start"]), 3),
                                "end": round(offset + float(seg["end"]), 3),
                                "overlap": bool(seg.get("overlap")),
                            }
                            global_segments.setdefault(gid, []).append(g_seg)
                            if g_seg["overlap"]:
                                overlap_spans.append((g_seg["start"], g_seg["end"]))
                        for local_spk, smeta in (d_res.get("speakers") or {}).items():
                            gid = global_map.get((w_idx, local_spk), "SPEAKER_01")
                            w_dur = max(0.2, float(smeta.get("duration_sec") or 0.5))
                            emb_vec = [float(x) for x in (smeta.get("embedding") or [])]
                            if emb_vec:
                                if gid not in global_emb_acc:
                                    global_emb_acc[gid] = ([v * w_dur for v in emb_vec], w_dur)
                                else:
                                    acc_vec, acc_w = global_emb_acc[gid]
                                    dim = min(len(acc_vec), len(emb_vec))
                                    global_emb_acc[gid] = (
                                        [acc_vec[k] + emb_vec[k] * w_dur for k in range(dim)],
                                        acc_w + w_dur,
                                    )
                            cand_gender = str(smeta.get("gender") or "unknown")
                            cand_f0 = float(smeta.get("f0_median_hz") or 0.0)
                            prev_g = global_gender.get(gid)
                            if (
                                prev_g is None
                                or (prev_g["gender"] == "unknown" and cand_gender != "unknown")
                                or (cand_gender != "unknown" and w_dur > float(prev_g.get("_dur", 0.0)))
                            ):
                                global_gender[gid] = {
                                    "gender": cand_gender,
                                    "f0_median_hz": cand_f0,
                                    "_dur": w_dur,
                                }
                    for gid in list(global_segments.keys()):
                        global_segments[gid] = merge_speaker_segments(global_segments[gid])
                    global_embeddings: dict[str, list[float]] = {}
                    for gid, (acc_vec, acc_w) in global_emb_acc.items():
                        avg = [v / max(1e-6, acc_w) for v in acc_vec]
                        norm = math.sqrt(sum(v * v for v in avg)) or 1.0
                        global_embeddings[gid] = [round(v / norm, 6) for v in avg]

                    # Optional target speaker voiceprint matching or SoloSpeech TSE
                    similarity_by_gid: dict[str, float] = {}
                    selected_gids = sorted(global_segments.keys())
                    if "solospeech_tse" in plan["stages"] and ref_audio_path is not None:
                        report(78.0, "Stage 3：正在运行 SoloSpeech 生成式目标角色语音提取...")
                        self.env_mgr.ensure_optional_repo(
                            "solospeech",
                            task_id=task.id,
                            is_cancelled=is_cancelled,
                        )
                        ss_out = work_dir / "solospeech_target.wav"
                        self.env_mgr.run_worker(
                            "audio_diar",
                            {
                                "action": "solospeech_tse",
                                "input_path": str(vocals_wav),
                                "ref_audio_path": str(ref_audio_path),
                                "output_path": str(ss_out),
                                "cache_dir": str(self.env_mgr.group_dir("audio_solospeech")),
                                "solospeech_repo_dir": str(self.env_mgr.repos_root / "solospeech"),
                                "hf_token": hf_token,
                            },
                            task_id=task.id,
                            is_cancelled=is_cancelled,
                        )
                        if ss_out.is_file():
                            register_stem(ss_out, stem_key="target_speaker_solospeech", label="目标角色干声（SoloSpeech）", category="voice_clone", engine_used="solospeech")
                        selected_gids = []
                    elif "target_speaker_match" in plan["stages"] and ref_audio_path is not None and global_embeddings:
                        report(78.0, "Stage 3：正在进行多语种声纹相似度匹配锁定目标角色...")
                        vm_res = self.env_mgr.run_worker(
                            "audio_diar",
                            {
                                "action": "voiceprint_match",
                                "ref_audio_path": str(ref_audio_path),
                                "candidates": [
                                    {"id": gid, "embedding": emb}
                                    for gid, emb in global_embeddings.items()
                                ],
                                "cache_dir": str(diar_cache_dir),
                                "hf_token": hf_token,
                            },
                            task_id=task.id,
                            is_cancelled=is_cancelled,
                        )
                        scores = list(vm_res.get("scores") or [])
                        for sc in scores:
                            similarity_by_gid[str(sc["id"])] = float(sc["similarity"])
                        if scores:
                            selected_gids = [str(scores[0]["id"])]

                    # Render each speaker's dry track, gender merges, and golden 5-10s dry voice clip
                    male_segs: list[dict[str, Any]] = []
                    female_segs: list[dict[str, Any]] = []
                    golden_asr_queue: list[dict[str, Any]] = []
                    for spk_idx, gid in enumerate(selected_gids):
                        segs = global_segments.get(gid) or []
                        g_meta = global_gender.get(gid) or {"gender": "unknown", "f0_median_hz": 0.0}
                        g_str = str(g_meta["gender"])
                        # Skip early only when gender is already definitively known to mismatch filter.
                        if spec.gender_filter == "male_only" and g_str == "female":
                            female_segs.extend(segs)
                            continue
                        if spec.gender_filter == "female_only" and g_str == "male":
                            male_segs.extend(segs)
                            continue
                        spk_wav = work_dir / f"{gid.lower()}_dry.wav"
                        self._render_speaker_masked_track(vocals_wav, segs, spk_wav)

                        # Streaming 8 kHz analysis for F0 fallback BEFORE gender filtering and SR48K
                        mono_spk, sr_spk = _read_wav_mono_decimated(spk_wav, target_sr=8000)
                        if g_str == "unknown" and len(mono_spk) > sr_spk // 2:
                            fb_g = estimate_pitch_gender(mono_spk, sr_spk)
                            if fb_g["gender"] != "unknown":
                                g_str = str(fb_g["gender"])
                                g_meta = fb_g

                        if g_str == "male":
                            male_segs.extend(segs)
                        elif g_str == "female":
                            female_segs.extend(segs)
                        if (spec.gender_filter == "male_only" and g_str != "male") or (
                            spec.gender_filter == "female_only" and g_str != "female"
                        ):
                            spk_wav.unlink(missing_ok=True)
                            continue

                        if spec.super_res_48k and spk_idx < 6:
                            sr_res = self.env_mgr.run_worker(
                                "audio_sep",
                                {
                                    "action": "clearvoice_sr48k",
                                    "input_path": str(spk_wav),
                                    "output_dir": str(work_dir / f"sr_{gid.lower()}"),
                                    "model_dir": str(sep_model_dir),
                                    "cache_dir": str(cv_cache_dir),
                                },
                                task_id=task.id,
                                is_cancelled=is_cancelled,
                            )
                            if sr_res.get("files"):
                                spk_wav = Path(str(sr_res["files"][0]))
                                mono_spk, sr_spk = _read_wav_mono_decimated(spk_wav, target_sr=8000)

                        gender_zh = {"male": "男声", "female": "女声"}.get(g_str, "人声")
                        spk_label = f"角色 {spk_idx + 1}（{gender_zh} · {gid}）"
                        register_stem(
                            spk_wav,
                            stem_key=f"speaker_{spk_idx + 1:02d}_full",
                            label=spk_label,
                            category="voice_clone",
                            gender=g_str,
                            f0_hz=float(g_meta["f0_median_hz"]),
                            parent_speaker_id=gid,
                            similarity=similarity_by_gid.get(gid),
                            engine_used="diar_campp_se48k",
                        )

                        golden = select_golden_voice_clip(
                            mono_spk,
                            sr_spk,
                            segs,
                            overlap_segments=overlap_spans,
                            min_sec=5.0,
                            max_sec=10.0,
                        )
                        if golden["duration_sec"] >= 2.0:
                            g_wav = work_dir / f"{gid.lower()}_golden.wav"
                            self._slice_audio(spk_wav, g_wav, golden["start_sec"], golden["end_sec"])
                            golden_key = f"speaker_{spk_idx + 1:02d}_golden"
                            golden_asr_queue.append(
                                {
                                    "id": golden_key,
                                    "path": str(g_wav),
                                    "gid": gid,
                                    "label": f"角色 {spk_idx + 1} 黄金声纹切片（{golden['duration_sec']:.1f}s · {gender_zh}）",
                                    "gender": g_str,
                                    "f0_hz": float(g_meta["f0_median_hz"]),
                                    "similarity": similarity_by_gid.get(gid),
                                }
                            )

                    # Export merged all-male / all-female tracks when requested
                    if spec.gender_filter in ("male_only", "split_both") or plan["extraction_targets"] == "gender_split":
                        if male_segs:
                            m_wav = work_dir / "all_male_voices.wav"
                            self._render_speaker_masked_track(vocals_wav, male_segs, m_wav)
                            register_stem(m_wav, stem_key="all_male_voices", label="全部男声合轨", category="voice_clone", gender="male", engine_used="diar_gender_merge")
                    if spec.gender_filter in ("female_only", "split_both") or plan["extraction_targets"] == "gender_split":
                        if female_segs:
                            f_wav = work_dir / "all_female_voices.wav"
                            self._render_speaker_masked_track(vocals_wav, female_segs, f_wav)
                            register_stem(f_wav, stem_key="all_female_voices", label="全部女声合轨", category="voice_clone", gender="female", engine_used="diar_gender_merge")

                    # Stage 4: SenseVoiceSmall multilingual ASR + emotion tagging on golden clips
                    run_golden_asr_batch(golden_asr_queue)

                # Safety net: if targeted speaker/gender extraction yielded 0 tracks, still export pure dry vocals
                if not produced_files and vocals_wav.is_file():
                    register_stem(
                        vocals_wav,
                        stem_key="vocals_pure_dry",
                        label="总极净人声干声（去伴奏去混响）",
                        category="dialogue",
                        engine_used="roformer_dereverb_se48k",
                    )

            if not produced_files:
                raise RuntimeError("未能从当前素材中提取出有效音轨，请检查源素材是否包含声音或调整提取目标")

            # Persist all output audio files into ComfyUI's standard output store
            report(96.0, f"正在归档 {len(produced_files)} 条无损音轨成果物...")
            elapsed = max(0.1, time.monotonic() - started)
            wf_name = str(wf.get("name") or "万能声音与角色干声提取")
            outputs: list[dict[str, Any]] = []
            for fpath, fname, item_meta in produced_files:
                run_cfg = {
                    "pipeline": "audio_extract",
                    "scene_mode": spec.scene_mode,
                    "quality_tier": spec.quality_tier,
                    "extraction_targets": spec.extraction_targets,
                    "source_filename": str(media_meta.get("filename") or media_path.name),
                    "clip_duration_sec": round(clip_duration, 3),
                    "advisories": list(plan["advisories"]),
                    "audio_extract_stem": dict(item_meta),
                }
                saved = self.comfy.store.save_output_file(
                    src_path=fpath,
                    workflow_id=wf["id"],
                    workflow_name=wf_name,
                    filename=fname,
                    elapsed=elapsed,
                    task_id=task.id,
                    run_config=run_cfg,
                )
                item_meta["output_id"] = saved["id"]
                item_meta["mime"] = saved.get("mime") or ("audio/flac" if out_ext == "flac" else "audio/wav")
                item_meta["size"] = int(saved.get("size") or fpath.stat().st_size)
                manifest_items.append(item_meta)
                outputs.append(saved)

            report(99.5, f"声音提取完成，共生成 {len(outputs)} 条高清音轨")
            return outputs
