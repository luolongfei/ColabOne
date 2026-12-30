"""Isolated remote worker body for audio-separator (Bandit v2 / RoFormer / Dereverb / Male-Female)
and ClearerVoice-Studio (MossFormer2 48K SE / SS / SR / AV-TSE).

Executed inside the dedicated ``venv_audio_sep`` virtual environment on the remote Colab GPU.
"""

from __future__ import annotations

AUDIO_EXTRACT_SEP_WORKER_BODY = r'''#!/usr/bin/env python3
"""ColabOne isolated audio separation & ClearerVoice 48K worker."""

from __future__ import annotations

import argparse
import gc
import json
import math
import os
import re
import shutil
import sys
import tempfile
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


def _read_audio_float(path: Path) -> tuple[Any, int]:
    import numpy as np  # type: ignore
    import soundfile as sf  # type: ignore

    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    return np.asarray(data, dtype=np.float32), int(sr)


def _write_audio_float(path: Path, data: Any, sr: int) -> None:
    import numpy as np  # type: ignore
    import soundfile as sf  # type: ignore

    arr = np.asarray(data, dtype=np.float32)
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > 0.995:
        arr = arr * (0.99 / peak)
    path.parent.mkdir(parents=True, exist_ok=True)
    subtype = "PCM_24" if path.suffix.lower() in (".wav", ".flac") else None
    sf.write(str(path), arr, int(sr), subtype=subtype)


def _align_and_blend(a: Any, b: Any, weight_a: float = 0.55, max_lag: int = 256) -> Any:
    import numpy as np  # type: ignore

    n = min(a.shape[0], b.shape[0])
    ch = min(a.shape[1], b.shape[1])
    if n <= 0 or ch <= 0:
        return a
    aa = a[:n, :ch]
    bb = b[:n, :ch]
    mono_a = np.mean(aa, axis=1)
    mono_b = np.mean(bb, axis=1)
    seg = min(n, 48000 * 4)
    # Pick highest-energy 4-second window so silent intros never corrupt lag estimation
    best_offset = 0
    if n > seg:
        hop = max(4800, seg // 2)
        best_e = -1.0
        for off in range(0, n - seg + 1, hop):
            sl = mono_a[off : off + seg]
            e = float(np.dot(sl, sl))
            if e > best_e:
                best_e = e
                best_offset = off
    ma = mono_a[best_offset : best_offset + seg].astype(np.float64)
    mb = mono_b[best_offset : best_offset + seg].astype(np.float64)
    best_lag = 0
    if len(ma) >= 1024 and float(np.dot(ma, ma)) > 1e-9 and float(np.dot(mb, mb)) > 1e-9:
        fft_len = 1 << int(math.ceil(math.log2(len(ma) * 2)))
        corr_full = np.fft.irfft(np.fft.rfft(ma, n=fft_len) * np.conj(np.fft.rfft(mb, n=fft_len)), n=fft_len)
        lim = min(int(max_lag), len(ma) // 4)
        pos_corr = corr_full[: lim + 1]
        neg_corr = corr_full[fft_len - lim :]
        pos_idx = int(np.argmax(pos_corr))
        neg_idx = int(np.argmax(neg_corr))
        if float(pos_corr[pos_idx]) >= float(neg_corr[neg_idx]):
            best_lag = pos_idx
        else:
            best_lag = neg_idx - lim
    if best_lag > 0:
        aligned_b = np.zeros_like(bb)
        aligned_b[best_lag:] = bb[:-best_lag]
    elif best_lag < 0:
        aligned_b = np.zeros_like(bb)
        aligned_b[:best_lag] = bb[-best_lag:]
    else:
        aligned_b = bb
    w_a = max(0.0, min(1.0, float(weight_a)))
    return (aa * w_a + aligned_b * (1.0 - w_a)).astype(np.float32)


def _ensure_hf_checkpoint(
    model_dir: Path,
    repo_id: str,
    revision: str,
    filenames: list[str],
    hf_token: str,
) -> list[Path]:
    from huggingface_hub import hf_hub_download  # type: ignore

    model_dir.mkdir(parents=True, exist_ok=True)
    token = hf_token.strip() or None
    out: list[Path] = []
    for fname in filenames:
        dst = model_dir / Path(fname).name
        if dst.is_file() and dst.stat().st_size > 0:
            out.append(dst)
            continue
        downloaded = hf_hub_download(
            repo_id=repo_id,
            filename=fname,
            revision=revision,
            local_dir=str(model_dir),
            token=token,
        )
        out.append(Path(downloaded))
    return out


def _classify_separator_stem(path: Path) -> str:
    """Classify an audio-separator output stem, preferring the rightmost (newest) stem tag."""
    stem_lower = path.stem.lower()
    paren_matches = re.findall(r"\(([^)]+)\)", stem_lower)
    norm_tokens = [re.sub(r"[\s_\-]+", "", tok) for tok in paren_matches]
    compact_stem = re.sub(r"[\s_\-]+", "", stem_lower)
    alias_map = {
        "noreverb": "noreverb",
        "dry": "noreverb",
        "reverb": "reverb",
        "wet": "reverb",
        "speech": "speech",
        "dialogue": "dialogue",
        "music": "music",
        "effects": "effects",
        "sfx": "sfx",
        "vocals": "vocals",
        "vocal": "vocals",
        "instrumental": "instrumental",
        "male": "male",
        "female": "female",
        "drums": "drums",
        "bass": "bass",
        "guitar": "guitar",
        "piano": "piano",
        "crowd": "crowd",
        "nocrowd": "other",
        "other": "other",
    }
    for nt in reversed(norm_tokens):
        if nt in alias_map:
            return alias_map[nt]
    best_pos = -1
    best_tag = "other"
    for cand in (
        "noreverb",
        "reverb",
        "speech",
        "dialogue",
        "music",
        "effects",
        "sfx",
        "vocals",
        "instrumental",
        "male",
        "female",
        "drums",
        "bass",
        "guitar",
        "piano",
        "crowd",
        "other",
    ):
        pos = compact_stem.rfind(f"({cand})")
        if pos > best_pos:
            best_pos = pos
            best_tag = cand
        if stem_lower.endswith(f"_{cand}"):
            pos_end = len(stem_lower) - len(cand) - 1
            if pos_end > best_pos:
                best_pos = pos_end
                best_tag = cand
        pos_mid = stem_lower.rfind(f"_{cand}_")
        if pos_mid > best_pos:
            best_pos = pos_mid
            best_tag = cand
    return best_tag


def _run_audio_separator(
    input_path: Path,
    model_filename: str,
    model_dir: Path,
    output_dir: Path,
    *,
    sample_rate: int = 48000,
    hf_mirror: dict[str, Any] | None = None,
    hf_token: str = "",
) -> dict[str, str]:
    from audio_separator.separator import Separator  # type: ignore

    output_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    if hf_mirror:
        _ensure_hf_checkpoint(
            model_dir,
            str(hf_mirror["repo"]),
            str(hf_mirror["revision"]),
            list(hf_mirror.get("files") or []),
            hf_token,
        )
    sep = Separator(
        model_file_dir=str(model_dir),
        output_dir=str(output_dir),
        output_format="WAV",
        sample_rate=int(sample_rate),
        use_autocast=True,
    )
    sep.load_model(model_filename=model_filename)
    ext = input_path.suffix or ".wav"
    staged_input = output_dir / f"_input{ext}"
    staged_created = False
    try:
        if staged_input.exists() or staged_input.is_symlink():
            staged_input.unlink()
        src_resolved = input_path.resolve()
        try:
            os.symlink(str(src_resolved), str(staged_input))
        except OSError:
            try:
                os.link(str(src_resolved), str(staged_input))
            except OSError:
                shutil.copy2(str(src_resolved), str(staged_input))
        staged_created = True
        produced = sep.separate(str(staged_input))
    finally:
        if staged_created:
            try:
                staged_input.unlink(missing_ok=True)
            except OSError:
                pass
    stems: dict[str, str] = {}
    for raw_p in produced:
        p = Path(raw_p)
        if not p.is_absolute():
            p = output_dir / p
        if not p.is_file() or p.name == staged_input.name:
            continue
        tag = _classify_separator_stem(p)
        if tag in stems:
            idx = 2
            while f"{tag}_{idx}" in stems:
                idx += 1
            tag = f"{tag}_{idx}"
        stems[tag] = str(p.resolve())
    del sep
    release_cuda()
    return stems


def _normalize_wav_to_pcm24(path: Path) -> None:
    """Ensure any ClearerVoice output WAV is standard PCM (never IEEE float) for universal compatibility."""
    try:
        import soundfile as sf  # type: ignore

        info = sf.info(str(path))
        if info.subtype in ("PCM_16", "PCM_24"):
            return
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        tmp = path.with_suffix(".pcm24.tmp.wav")
        _write_audio_float(tmp, data, int(sr))
        tmp.replace(path)
    except Exception:
        pass


def _run_clearvoice(
    task: str,
    model_name: str,
    input_path: Path,
    output_dir: Path,
    cache_dir: Path,
) -> dict[str, Any]:
    from clearvoice import ClearVoice  # type: ignore

    output_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(cache_dir / "hf_home"))
    cv = ClearVoice(task=task, model_names=[model_name])
    out_target = output_dir / f"{model_name}_out.wav"
    if task == "target_speaker_extraction":
        out_dir = output_dir / "av_tse_out"
        out_dir.mkdir(parents=True, exist_ok=True)
        cv(input_path=str(input_path), online_write=True, output_path=str(out_dir))
        found = sorted(
            str(p.resolve())
            for p in out_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in (".wav", ".flac", ".mp4")
        )
        for fp in found:
            if fp.lower().endswith(".wav"):
                _normalize_wav_to_pcm24(Path(fp))
        del cv
        release_cuda()
        return {"files": found}
    wav = cv(input_path=str(input_path), online_write=False)
    cv.write(wav, output_path=str(out_target))
    produced = sorted(
        str(p.resolve())
        for p in output_dir.rglob("*.wav")
        if p.is_file() and p.stat().st_size > 0
    )
    if not produced and out_target.is_file():
        produced = [str(out_target.resolve())]
    for fp in produced:
        _normalize_wav_to_pcm24(Path(fp))
    del cv
    release_cuda()
    return {"files": produced}


def execute_job(job: dict[str, Any]) -> dict[str, Any]:
    action = str(job.get("action") or "").strip()
    input_path = Path(str(job.get("input_path") or ""))
    output_dir = Path(str(job.get("output_dir") or ""))
    model_dir = Path(str(job.get("model_dir") or ""))
    cache_dir = Path(str(job.get("cache_dir") or model_dir))
    hf_token = str(os.environ.get("HF_TOKEN") or job.get("hf_token") or "").strip()
    sample_rate = int(job.get("sample_rate") or 48000)

    if action == "bandit_3stem":
        emit_progress(10, "正在加载 Bandit v2 多语种影视三轨分离模型...")
        try:
            stems = _run_audio_separator(
                input_path,
                "checkpoint-multi_fixed.ckpt",
                model_dir,
                output_dir,
                sample_rate=sample_rate,
                hf_token=hf_token,
            )
            engine_name = "bandit_v2_multilang"
        except Exception:
            emit_progress(30, "切换至 Bandit Plus DNR 影视三轨分离模型...")
            stems = _run_audio_separator(
                input_path,
                "model_bandit_plus_dnr_sdr_11.47.chpt",
                model_dir,
                output_dir,
                sample_rate=sample_rate,
                hf_token=hf_token,
            )
            engine_name = "bandit_plus_dnr"
        emit_progress(100, "影视三轨（对白/配乐/拟音）分离完成")
        return {"ok": True, "stems": stems, "engine": engine_name}

    if action == "roformer_vocals":
        ensemble = bool(job.get("ensemble", False))
        emit_progress(10, "正在加载 Mel-Band RoFormer (becruily) 极净人声分离模型...")
        dir_a = output_dir / "mel_roformer"
        stems_a = _run_audio_separator(
            input_path,
            "mel_band_roformer_vocals_becruily.ckpt",
            model_dir,
            dir_a,
            sample_rate=sample_rate,
            hf_mirror={
                "repo": "becruily/mel-band-roformer-vocals",
                "revision": "cce57b846ff188a0d1c7f3af42c0585b33f02eb1",
                "files": ["mel_band_roformer_vocals_becruily.ckpt", "config_vocals_becruily.yaml"],
            },
            hf_token=hf_token,
        )
        if not ensemble:
            emit_progress(100, "Mel-Band RoFormer 人声分离完成")
            return {"ok": True, "stems": stems_a, "engine": "mel_band_roformer_becruily"}

        emit_progress(52, "天花板模式：正在运行 BS-RoFormer-Viperx-1297 进行双模型相位融合...")
        dir_b = output_dir / "bs_roformer"
        stems_b = _run_audio_separator(
            input_path,
            "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
            model_dir,
            dir_b,
            sample_rate=sample_rate,
            hf_token=hf_token,
        )
        out_stems: dict[str, str] = {}
        va = stems_a.get("vocals")
        vb = stems_b.get("vocals")
        if va and vb:
            wa, sra = _read_audio_float(Path(va))
            wb, _ = _read_audio_float(Path(vb))
            blended_v = _align_and_blend(wa, wb, weight_a=0.55)
            out_v = output_dir / "vocals_ensemble.wav"
            _write_audio_float(out_v, blended_v, sra)
            out_stems["vocals"] = str(out_v.resolve())
        elif va or vb:
            out_stems["vocals"] = str(va or vb)
        ia = stems_a.get("instrumental")
        ib = stems_b.get("instrumental")
        if ia and ib:
            wia, sri = _read_audio_float(Path(ia))
            wib, _ = _read_audio_float(Path(ib))
            blended_i = _align_and_blend(wia, wib, weight_a=0.52)
            out_i = output_dir / "instrumental_ensemble.wav"
            _write_audio_float(out_i, blended_i, sri)
            out_stems["instrumental"] = str(out_i.resolve())
        elif ia or ib:
            out_stems["instrumental"] = str(ia or ib)
        if not out_stems.get("vocals"):
            raise RuntimeError(
                f"RoFormer 双模型融合未能识别 vocals 音轨（模型A={sorted(stems_a.keys())}，模型B={sorted(stems_b.keys())}）"
            )
        emit_progress(100, "Mel-Band + BS-RoFormer 双模型融合人声提取完成")
        return {"ok": True, "stems": out_stems, "engine": "roformer_ceiling_ensemble"}

    if action == "instruments_6stem":
        emit_progress(10, "正在加载 BS-RoFormer-SW 6 轨分乐器模型...")
        try:
            stems = _run_audio_separator(
                input_path,
                "BS-Rofo-SW-Fixed.ckpt",
                model_dir,
                output_dir,
                sample_rate=sample_rate,
                hf_mirror={
                    "repo": "FractalSurfer/BS-RoFormer-SW-6stem",
                    "revision": "2b98254b19bdab07ce225d884ec4aa9dd8aafce1",
                    "files": ["BS-Rofo-SW-Fixed.ckpt", "BS-Rofo-SW-Fixed.yaml"],
                },
                hf_token=hf_token,
            )
            emit_progress(100, "BS-RoFormer-SW 6 轨乐器分离完成")
            return {"ok": True, "stems": stems, "engine": "bs_roformer_sw_6stem"}
        except Exception:
            emit_progress(35, "回退至 Demucs v4 htdemucs_6s 进行 6 轨乐器分离...")
            stems = _run_audio_separator(
                input_path,
                "htdemucs_6s.yaml",
                model_dir,
                output_dir,
                sample_rate=sample_rate,
                hf_token=hf_token,
            )
            emit_progress(100, "Demucs v4 htdemucs_6s 6 轨乐器分离完成")
            return {"ok": True, "stems": stems, "engine": "htdemucs_6s"}

    if action == "dereverb":
        emit_progress(15, "正在运行 Mel-Band RoFormer 录音棚去混响...")
        stems = _run_audio_separator(
            input_path,
            "dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt",
            model_dir,
            output_dir,
            sample_rate=sample_rate,
            hf_mirror={
                "repo": "anvuew/dereverb_mel_band_roformer",
                "revision": "cef05ad2b5b3145ea5c149d3ad5d1f8439b34d06",
                "files": [
                    "dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt",
                    "dereverb_mel_band_roformer_anvuew.yaml",
                ],
            },
            hf_token=hf_token,
        )
        emit_progress(100, "录音棚去混响完成")
        return {"ok": True, "stems": stems, "engine": "dereverb_mel_band_roformer"}

    if action == "crowd_remove":
        emit_progress(15, "正在去除现场观众掌声与欢呼声...")
        stems = _run_audio_separator(
            input_path,
            "mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt",
            model_dir,
            output_dir,
            sample_rate=sample_rate,
            hf_token=hf_token,
        )
        emit_progress(100, "观众欢呼噪音剥离完成")
        return {"ok": True, "stems": stems, "engine": "mel_roformer_crowd"}

    if action == "male_female_chorus":
        emit_progress(15, "正在运行 BS-RoFormer Male-Female 男女声直接分轨...")
        stems = _run_audio_separator(
            input_path,
            "model_chorus_bs_roformer_ep_267_sdr_24.1275.ckpt",
            model_dir,
            output_dir,
            sample_rate=sample_rate,
            hf_mirror={
                "repo": "Sucial/Chorus_Male_Female_BS_Roformer",
                "revision": "bb174dcf93b46ac283390355c5cc9f3cef248aac",
                "files": [
                    "model_chorus_bs_roformer_ep_267_sdr_24.1275.ckpt",
                    "config_chorus_male_female_bs_roformer.yaml",
                ],
            },
            hf_token=hf_token,
        )
        emit_progress(100, "男女声直接分轨完成")
        return {"ok": True, "stems": stems, "engine": "bs_roformer_male_female"}

    if action == "clearvoice_se48k":
        emit_progress(20, "正在运行 ClearerVoice MossFormer2_SE_48K 录音棚降噪...")
        res = _run_clearvoice("speech_enhancement", "MossFormer2_SE_48K", input_path, output_dir, cache_dir)
        emit_progress(100, "48kHz 录音棚降噪完成")
        return {"ok": True, **res, "engine": "mossformer2_se_48k"}

    if action == "clearvoice_ss16k":
        emit_progress(20, "正在运行 ClearerVoice MossFormer2_SS_16K 重叠语音分离...")
        res = _run_clearvoice("speech_separation", "MossFormer2_SS_16K", input_path, output_dir, cache_dir)
        emit_progress(100, "重叠语音分离完成")
        return {"ok": True, **res, "engine": "mossformer2_ss_16k"}

    if action == "clearvoice_sr48k":
        emit_progress(20, "正在运行 ClearerVoice MossFormer2_SR_48K 48kHz 超分重建...")
        res = _run_clearvoice("speech_super_resolution", "MossFormer2_SR_48K", input_path, output_dir, cache_dir)
        emit_progress(100, "48kHz 高频超分重建完成")
        return {"ok": True, **res, "engine": "mossformer2_sr_48k"}

    if action == "clearvoice_av_tse":
        emit_progress(20, "正在运行 ClearerVoice AV_MossFormer2_TSE_16K 视频人脸唇动锁音...")
        res = _run_clearvoice("target_speaker_extraction", "AV_MossFormer2_TSE_16K", input_path, output_dir, cache_dir)
        emit_progress(100, "视频人脸唇动目标人声提取完成")
        return {"ok": True, **res, "engine": "av_mossformer2_tse_16k"}

    raise ValueError(f"不支持的分离任务动作：{action}")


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
