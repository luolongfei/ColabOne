"""Standalone isolated worker script body for Tencent HunyuanVideo-Foley (48 kHz).

Executed inside an engine-private virtualenv on the remote Colab GPU runtime by
``server/anime_sfx_engines.py`` so HunyuanVideo-Foley dependencies never pollute
ComfyUI or the core FastAPI control server, and 100% of CUDA VRAM is reclaimed
by the OS as soon as the worker exits.
"""

from __future__ import annotations

HUNYUAN_FOLEY_WORKER_BODY = r'''
import json
import os
import sys
import traceback
from pathlib import Path

PROGRESS_PREFIX = "COLABONE_PROGRESS:"


def emit_progress(stage: str, pct: float, note: str = "") -> None:
    payload = {"stage": stage, "progress": max(0.0, min(1.0, float(pct))), "note": str(note or "")}
    sys.stdout.write(PROGRESS_PREFIX + json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    if len(sys.argv) < 2:
        sys.stderr.write("[colabone-foley] ERROR: missing job config path\n")
        return 2
    cfg_path = Path(sys.argv[1])
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    source_dir = Path(cfg["source_dir"])
    model_dir = Path(cfg["model_dir"])
    jobs = list(cfg.get("jobs") or [])
    if not jobs:
        emit_progress("done", 1.0, "无拟音任务")
        return 0

    if str(source_dir) not in sys.path:
        sys.path.insert(0, str(source_dir))

    emit_progress("loading", 0.08, "正在加载 HunyuanVideo-Foley 48kHz 电影级拟音模型")
    import torch
    import soundfile as sf

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model_size = str(cfg.get("model_size") or ("xl" if cfg.get("use_xl") else "xxl")).strip().lower()
    if model_size not in ("xl", "xxl"):
        model_size = "xxl"
    enable_offload = bool(cfg.get("enable_offload", False))
    config_path = source_dir / "configs" / f"hunyuanvideo-foley-{model_size}.yaml"
    if not config_path.is_file():
        config_path = source_dir / "configs" / "hunyuanvideo-foley-xxl.yaml"

    # Official Tencent-Hunyuan/HunyuanVideo-Foley inference entrypoints.
    try:
        from hunyuanvideo_foley.utils.model_utils import load_model, denoise_process
        from hunyuanvideo_foley.utils.feature_utils import feature_process
    except Exception as exc:
        sys.stderr.write(f"[colabone-foley] ERROR: failed to import hunyuanvideo_foley: {exc}\n")
        return 3

    model_dict, cfg_obj = load_model(
        str(model_dir),
        str(config_path),
        device,
        enable_offload=enable_offload,
        model_size=model_size,
    )
    emit_progress("running", 0.25, f"HunyuanVideo-Foley 加载完成，共 {len(jobs)} 个分镜待拟音")

    results = []
    total = max(1, len(jobs))
    for idx, job in enumerate(jobs):
        video_path = str(job["video_path"])
        prompt = str(job.get("prompt") or "natural anime ambient sound effects").strip()
        out_wav = Path(job["output_wav"])
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        guidance = float(job.get("guidance_scale", 4.5))
        steps = int(job.get("steps", 36))

        emit_progress("running", 0.25 + 0.70 * (idx / total), f"正在为分镜 {idx + 1}/{total} 合成 48kHz 拟音")
        visual_feats, text_feats, audio_len = feature_process(
            video_path, prompt, model_dict, cfg_obj
        )
        audio_tensor, sample_rate = denoise_process(
            visual_feats,
            text_feats,
            audio_len,
            model_dict,
            cfg_obj,
            guidance_scale=guidance,
            num_inference_steps=steps,
        )
        wav_t = audio_tensor.detach().cpu().float()
        if wav_t.ndim == 3:
            wav_t = wav_t[0]
        wav_np = wav_t.numpy()
        if wav_np.ndim == 2 and wav_np.shape[0] <= 2:
            wav_np = wav_np.T
        sf.write(str(out_wav), wav_np, int(sample_rate or 48000), subtype="PCM_16")
        results.append({"shot_id": job.get("shot_id", ""), "output_wav": str(out_wav), "sample_rate": int(sample_rate or 48000)})

    result_path = Path(cfg["result_json"])
    result_path.write_text(json.dumps({"ok": True, "results": results}, ensure_ascii=False), encoding="utf-8")
    emit_progress("done", 1.0, "HunyuanVideo-Foley 全部拟音合成完成")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        traceback.print_exc(file=sys.stderr)
        sys.stderr.write("[colabone-foley] ERROR: worker exception\n")
        raise SystemExit(1)
'''
