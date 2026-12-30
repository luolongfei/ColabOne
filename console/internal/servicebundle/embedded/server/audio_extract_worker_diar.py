"""Isolated remote worker body for multi-speaker diarization, global CAM++ / WeSpeaker
voiceprint embeddings, gender/F0 classification, and optional SoloSpeech TSE.

Executed inside ``venv_audio_diar`` on the remote Colab GPU.
"""

from __future__ import annotations

AUDIO_EXTRACT_DIAR_WORKER_BODY = r'''#!/usr/bin/env python3
"""ColabOne isolated speaker diarization, voiceprint matching & SoloSpeech worker."""

from __future__ import annotations

import argparse
import gc
import json
import math
import os
import sys
import traceback
from pathlib import Path
from typing import Any


def emit_progress(pct: float, msg: str) -> None:
    clamped = round(max(0.0, min(100.0, float(pct))), 1)
    payload = json.dumps({"progress": clamped, "message": str(msg or "")}, ensure_ascii=False)
    print(f"COLABONE_PROGRESS:{payload}", flush=True)


def release_cuda() -> None:
    gc.collect()
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:
        pass


def _load_mono_16k(path: Path) -> tuple[Any, int]:
    import numpy as np  # type: ignore
    import soundfile as sf  # type: ignore

    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    mono = np.mean(data, axis=1).astype(np.float32)
    if sr != 16000 and len(mono) > 0:
        from scipy.signal import resample_poly  # type: ignore

        g = math.gcd(int(sr), 16000)
        mono = resample_poly(mono, 16000 // g, int(sr) // g).astype(np.float32)
        sr = 16000
    return mono, int(sr)


def _compute_f0_gender(mono: Any, sr: int) -> dict[str, Any]:
    import numpy as np  # type: ignore

    if len(mono) < sr // 4:
        return {"gender": "unknown", "f0_median_hz": 0.0, "confidence": 0.0}
    frame_len = int(sr * 0.04)
    hop = int(sr * 0.02)
    min_lag = max(1, int(sr / 420.0))
    max_lag = max(min_lag + 2, int(sr / 65.0))
    f0s: list[float] = []
    for start in range(0, len(mono) - frame_len, hop):
        seg = mono[start : start + frame_len]
        rms = float(np.sqrt(np.mean(seg * seg) + 1e-12))
        if rms < 0.015:
            continue
        seg = seg - float(np.mean(seg))
        ac = np.correlate(seg, seg, mode="full")[frame_len - 1 :]
        if ac[0] <= 1e-9:
            continue
        window = ac[min_lag : min(len(ac), max_lag)]
        if len(window) == 0:
            continue
        peak_idx = int(np.argmax(window))
        peak_val = float(window[peak_idx] / ac[0])
        if peak_val >= 0.45:
            lag = min_lag + peak_idx
            hz = float(sr) / float(lag)
            if 70.0 <= hz <= 400.0:
                f0s.append(hz)
    if len(f0s) < 4:
        return {"gender": "unknown", "f0_median_hz": 0.0, "confidence": 0.0}
    med = float(np.median(f0s))
    if med <= 160.0:
        conf = min(0.98, 0.55 + (165.0 - med) / 110.0)
        return {"gender": "male", "f0_median_hz": round(med, 1), "confidence": round(conf, 3)}
    if med >= 178.0:
        conf = min(0.98, 0.55 + (med - 172.0) / 110.0)
        return {"gender": "female", "f0_median_hz": round(med, 1), "confidence": round(conf, 3)}
    return {"gender": "unknown", "f0_median_hz": round(med, 1), "confidence": 0.45}


class _VoiceprintEncoder:
    """Language-agnostic speaker embedding extractor (WeSpeaker ResNet34-LM ONNX -> acoustic fallback)."""

    def __init__(self, cache_dir: Path, hf_token: str = "") -> None:
        self.cache_dir = cache_dir
        self.hf_token = hf_token
        self.session = None
        self.backend = "spectral_mfcc"
        self._try_load_wespeaker()

    def _try_load_wespeaker(self) -> None:
        try:
            import onnxruntime as ort  # type: ignore
            from huggingface_hub import hf_hub_download  # type: ignore

            model_dir = self.cache_dir / "wespeaker_resnet34_lm"
            model_dir.mkdir(parents=True, exist_ok=True)
            onnx_path = Path(
                hf_hub_download(
                    repo_id="wespeaker/wespeaker-voxceleb-resnet34-LM",
                    filename="voxceleb_resnet34_LM.onnx",
                    revision="f0c48c298fd835726c27956a5d617bad7115627e",
                    local_dir=str(model_dir),
                    token=self.hf_token.strip() or None,
                )
            )
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
            self.session = ort.InferenceSession(str(onnx_path), providers=providers)
            self.backend = "wespeaker_resnet34_lm"
        except Exception:
            self.session = None
            self.backend = "spectral_mfcc"

    def _fbank80(self, mono: Any, sr: int = 16000) -> Any:
        import numpy as np  # type: ignore

        n_fft = 512
        win_len = 400
        hop_len = 160
        n_mels = 80
        if len(mono) < win_len:
            mono = np.pad(mono, (0, win_len - len(mono)))
        pre = np.append(mono[0], mono[1:] - 0.97 * mono[:-1])
        num_frames = 1 + (len(pre) - win_len) // hop_len
        idx = np.arange(win_len)[None, :] + np.arange(num_frames)[:, None] * hop_len
        frames = pre[idx] * np.hamming(win_len)[None, :]
        spec = np.abs(np.fft.rfft(frames, n=n_fft)) ** 2

        def hz_to_mel(hz: float) -> float:
            return 2595.0 * math.log10(1.0 + hz / 700.0)

        def mel_to_hz(m: float) -> float:
            return 700.0 * (10.0 ** (m / 2595.0) - 1.0)

        low_mel = hz_to_mel(20.0)
        high_mel = hz_to_mel(sr / 2.0)
        mel_pts = np.linspace(low_mel, high_mel, n_mels + 2)
        bins = np.floor((n_fft + 1) * np.array([mel_to_hz(float(m)) for m in mel_pts]) / sr).astype(int)
        fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
        for m in range(1, n_mels + 1):
            f_left, f_center, f_right = bins[m - 1], bins[m], bins[m + 1]
            if f_center > f_left:
                fb[m - 1, f_left:f_center] = (np.arange(f_left, f_center) - f_left) / float(f_center - f_left)
            if f_right > f_center:
                fb[m - 1, f_center:f_right] = (f_right - np.arange(f_center, f_right)) / float(f_right - f_center)
        mel = np.log(np.maximum(spec @ fb.T, 1e-10)).astype(np.float32)
        mel = mel - np.mean(mel, axis=0, keepdims=True)
        return mel

    def embed(self, mono: Any, sr: int = 16000) -> list[float]:
        import numpy as np  # type: ignore

        fbank = self._fbank80(mono, sr)
        if self.session is not None:
            try:
                inp_name = self.session.get_inputs()[0].name
                out = self.session.run(None, {inp_name: fbank[None, :, :]})[0]
                vec = np.asarray(out, dtype=np.float32).reshape(-1)
                norm = float(np.linalg.norm(vec))
                if norm > 1e-8:
                    vec = vec / norm
                return [round(float(x), 6) for x in vec.tolist()]
            except Exception:
                pass
        # Deterministic spectral summary fallback (160-dim mean+std fbank)
        vec = np.concatenate([np.mean(fbank, axis=0), np.std(fbank, axis=0)], axis=0).astype(np.float32)
        norm = float(np.linalg.norm(vec))
        if norm > 1e-8:
            vec = vec / norm
        return [round(float(x), 6) for x in vec.tolist()]


def _cosine(a: list[float], b: list[float]) -> float:
    import numpy as np  # type: ignore

    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    n = min(len(va), len(vb))
    if n == 0:
        return 0.0
    va = va[:n]
    vb = vb[:n]
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom <= 1e-9:
        return 0.0
    return float(np.dot(va, vb) / denom)


def _diarize_pyannote(audio_path: Path, hf_token: str, max_speakers: int) -> tuple[list[dict[str, Any]], str]:
    import inspect
    import torch  # type: ignore
    from pyannote.audio import Pipeline  # type: ignore

    token = hf_token.strip()
    if not token:
        raise RuntimeError("missing_hf_token")
    sig = inspect.signature(Pipeline.from_pretrained)
    auth_kw = {"token": token} if "token" in sig.parameters else {"use_auth_token": token}
    pipeline = None
    engine_label = "pyannote_community_1"
    last_err: Exception | None = None
    for repo_id, label in (
        ("pyannote/speaker-diarization-community-1", "pyannote_community_1"),
        ("pyannote/speaker-diarization-3.1", "pyannote_3_1"),
    ):
        try:
            pipeline = Pipeline.from_pretrained(repo_id, **auth_kw)
            engine_label = label
            break
        except TypeError:
            alt_kw = {"use_auth_token": token} if "token" in auth_kw else {"token": token}
            try:
                pipeline = Pipeline.from_pretrained(repo_id, **alt_kw)
                engine_label = label
                break
            except Exception as inner_exc:
                last_err = inner_exc
        except Exception as exc:
            last_err = exc
    if pipeline is None:
        raise last_err or RuntimeError("pyannote_load_failed")
    if torch.cuda.is_available():
        pipeline.to(torch.device("cuda"))
    kwargs: dict[str, Any] = {}
    if max_speakers > 0:
        kwargs["max_speakers"] = int(max_speakers)
    diar_out = pipeline(str(audio_path), **kwargs)
    annotation = getattr(diar_out, "speaker_diarization", diar_out)
    segs: list[dict[str, Any]] = []
    for turn, _, speaker in annotation.itertracks(yield_label=True):
        s = float(turn.start)
        e = float(turn.end)
        if e - s < 0.18:
            continue
        segs.append({"start": round(s, 3), "end": round(e, 3), "speaker": str(speaker)})
    del pipeline
    release_cuda()
    return segs, engine_label


def _diarize_ungated_vad_cluster(
    mono: Any,
    sr: int,
    encoder: _VoiceprintEncoder,
    max_speakers: int,
) -> tuple[list[dict[str, Any]], str]:
    import numpy as np  # type: ignore

    frame = int(sr * 0.05)
    energies = []
    for i in range(0, len(mono) - frame + 1, frame):
        seg = mono[i : i + frame]
        energies.append(float(np.sqrt(np.mean(seg * seg) + 1e-12)))
    if not energies:
        return [], "vad_voiceprint_fallback"
    thresh = max(0.012, float(np.percentile(energies, 35)) * 1.45)
    raw_turns: list[tuple[float, float]] = []
    in_speech = False
    start_idx = 0
    for idx, val in enumerate(energies):
        if val >= thresh and not in_speech:
            in_speech = True
            start_idx = idx
        elif val < thresh and in_speech:
            in_speech = False
            s = start_idx * 0.05
            e = idx * 0.05
            if e - s >= 0.35:
                raw_turns.append((s, e))
    if in_speech:
        s = start_idx * 0.05
        e = len(energies) * 0.05
        if e - s >= 0.35:
            raw_turns.append((s, e))

    # Merge tiny gaps < 0.35s, split overly long chunks > 4.0s for speaker change detection.
    merged: list[tuple[float, float]] = []
    for s, e in raw_turns:
        if merged and s - merged[-1][1] < 0.35 and (e - merged[-1][0]) <= 4.5:
            merged[-1] = (merged[-1][0], e)
        else:
            cur = s
            while e - cur > 4.0:
                merged.append((cur, cur + 3.5))
                cur += 3.5
            if e - cur >= 0.35:
                merged.append((cur, e))

    centroids: list[list[float]] = []
    counts: list[int] = []
    segs: list[dict[str, Any]] = []
    sim_threshold = 0.68 if encoder.backend == "wespeaker_resnet34_lm" else 0.86
    limit = max_speakers if max_speakers > 0 else 12
    for s, e in merged:
        chunk = mono[int(s * sr) : int(e * sr)]
        emb = encoder.embed(chunk, sr)
        best_idx = -1
        best_sim = -1.0
        for ci, cvec in enumerate(centroids):
            sim = _cosine(emb, cvec)
            if sim > best_sim:
                best_sim = sim
                best_idx = ci
        if best_idx >= 0 and (best_sim >= sim_threshold or len(centroids) >= limit):
            cnt = counts[best_idx]
            new_c = [
                (centroids[best_idx][k] * cnt + emb[k]) / float(cnt + 1)
                for k in range(min(len(centroids[best_idx]), len(emb)))
            ]
            centroids[best_idx] = new_c
            counts[best_idx] = cnt + 1
            spk = f"SPEAKER_{best_idx:02d}"
        else:
            centroids.append(emb)
            counts.append(1)
            spk = f"SPEAKER_{len(centroids) - 1:02d}"
        segs.append({"start": round(s, 3), "end": round(e, 3), "speaker": spk})
    return segs, f"ungated_vad_{encoder.backend}"


def execute_job(job: dict[str, Any]) -> dict[str, Any]:
    action = str(job.get("action") or "").strip()
    cache_dir = Path(str(job.get("cache_dir") or "."))
    hf_token = str(os.environ.get("HF_TOKEN") or job.get("hf_token") or "").strip()

    if action == "diarize_and_cluster":
        audio_path = Path(str(job["input_path"]))
        max_speakers = int(job.get("max_speakers") or 0)
        emit_progress(10, "正在初始化声纹嵌入模型与多说话人日志化管线...")
        mono, sr = _load_mono_16k(audio_path)
        encoder = _VoiceprintEncoder(cache_dir, hf_token)
        diar_engine = ""
        fallback_reason = ""
        try:
            emit_progress(25, "正在运行 pyannote Community-1 多说话人日志化...")
            segments, diar_engine = _diarize_pyannote(audio_path, hf_token, max_speakers)
        except Exception as exc:
            fallback_reason = str(exc) or type(exc).__name__
            emit_progress(35, "切换至开源无门控 VAD + WeSpeaker 声纹聚类管线...")
            segments, diar_engine = _diarize_ungated_vad_cluster(mono, sr, encoder, max_speakers)

        # Mark overlapping regions between distinct speakers
        for i, seg in enumerate(segments):
            seg["overlap"] = False
            for j, other in enumerate(segments):
                if i == j or seg["speaker"] == other["speaker"]:
                    continue
                if min(seg["end"], other["end"]) - max(seg["start"], other["start"]) > 0.12:
                    seg["overlap"] = True
                    break

        emit_progress(75, "正在提取各说话人全局声纹嵌入与声学性别特征...")
        import numpy as np  # type: ignore

        by_speaker: dict[str, list[dict[str, Any]]] = {}
        for seg in segments:
            by_speaker.setdefault(seg["speaker"], []).append(seg)

        speakers_meta: dict[str, dict[str, Any]] = {}
        for spk, spk_segs in by_speaker.items():
            # Prefer non-overlapping turns for clean voiceprint & F0
            clean_chunks = []
            all_chunks = []
            total_dur = 0.0
            for seg in spk_segs:
                s_idx = max(0, int(seg["start"] * sr))
                e_idx = min(len(mono), int(seg["end"] * sr))
                if e_idx <= s_idx:
                    continue
                chunk = mono[s_idx:e_idx]
                total_dur += (e_idx - s_idx) / float(sr)
                all_chunks.append(chunk)
                if not seg.get("overlap"):
                    clean_chunks.append(chunk)
            ref_audio = np.concatenate(clean_chunks or all_chunks) if (clean_chunks or all_chunks) else np.zeros(1600, dtype=np.float32)
            # Cap embedding audio to 25 seconds for speed
            if len(ref_audio) > sr * 25:
                ref_audio = ref_audio[: sr * 25]
            emb = encoder.embed(ref_audio, sr)
            ginfo = _compute_f0_gender(ref_audio, sr)
            speakers_meta[spk] = {
                "speaker": spk,
                "duration_sec": round(total_dur, 3),
                "turn_count": len(spk_segs),
                "embedding": emb,
                **ginfo,
            }

        emit_progress(100, f"识别到 {len(speakers_meta)} 位独立说话人")
        return {
            "ok": True,
            "engine": diar_engine,
            "embedding_backend": encoder.backend,
            "fallback_reason": fallback_reason,
            "segments": segments,
            "speakers": speakers_meta,
        }

    if action == "voiceprint_match":
        ref_path = Path(str(job["ref_audio_path"]))
        candidates = list(job.get("candidates") or [])
        emit_progress(15, "正在提取目标角色参考声纹向量...")
        encoder = _VoiceprintEncoder(cache_dir, hf_token)
        ref_mono, ref_sr = _load_mono_16k(ref_path)
        ref_emb = encoder.embed(ref_mono, ref_sr)
        scores: list[dict[str, Any]] = []
        for idx, cand in enumerate(candidates):
            c_id = str(cand.get("id") or f"cand_{idx}")
            c_emb = cand.get("embedding")
            if not c_emb and cand.get("path"):
                cm, csr = _load_mono_16k(Path(str(cand["path"])))
                c_emb = encoder.embed(cm, csr)
            sim = _cosine(ref_emb, list(c_emb or []))
            scores.append({"id": c_id, "similarity": round(sim, 4)})
        scores.sort(key=lambda x: x["similarity"], reverse=True)
        emit_progress(100, "声纹相似度匹配完成")
        return {"ok": True, "backend": encoder.backend, "scores": scores}

    if action == "solospeech_tse":
        emit_progress(15, "正在准备 SoloSpeech 生成式目标语音提取模型...")
        mix_path = Path(str(job["input_path"]))
        ref_path = Path(str(job["ref_audio_path"]))
        out_path = Path(str(job["output_path"]))
        repo_dir = Path(str(job.get("solospeech_repo_dir") or (cache_dir / "SoloSpeech")))
        model_dir = cache_dir / "SoloSpeech-models"
        model_dir.mkdir(parents=True, exist_ok=True)
        from huggingface_hub import snapshot_download  # type: ignore

        snapshot_download(
            repo_id="OpenSound/SoloSpeech-models",
            revision="a20eb37b089fd1d9be2574496d9736d9ce0dcace",
            local_dir=str(model_dir),
            token=hf_token.strip() or None,
        )
        if not repo_dir.is_dir():
            raise RuntimeError("SoloSpeech 推理代码仓库尚未就绪")
        sys.path.insert(0, str(repo_dir))
        # Invoke SoloSpeech inference module if installed
        import subprocess

        cmd = [
            sys.executable,
            str(repo_dir / "inference_tse.py"),
            "--mix_path",
            str(mix_path),
            "--ref_path",
            str(ref_path),
            "--ckpt_dir",
            str(model_dir),
            "--output_path",
            str(out_path),
        ]
        emit_progress(45, "正在执行 SoloSpeech 级联生成目标语音提取...")
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not out_path.is_file():
            raise RuntimeError(f"SoloSpeech 推理失败：{(proc.stderr or proc.stdout)[-400:]}")
        emit_progress(100, "SoloSpeech 目标角色语音提取完成")
        return {"ok": True, "output_path": str(out_path.resolve()), "engine": "solospeech"}

    raise ValueError(f"不支持的说话人日志/声纹任务：{action}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    parser.add_argument("--result", required=True)
    args = parser.parse_args()
    result_path = Path(args.result)
    try:
        job = json.loads(Path(args.job).read_text(encoding="utf-8"))
        out = execute_job(job)
        result_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0
    except Exception as exc:
        err = {
            "ok": False,
            "error": str(exc) or type(exc).__name__,
            "traceback": traceback.format_exc()[-2000:],
        }
        result_path.write_text(json.dumps(err, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"COLABONE_WORKER_ERROR: {err['error']}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
'''
