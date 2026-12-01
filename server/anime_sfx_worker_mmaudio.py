"""Standalone isolated worker script body for MMAudio V2 (44.1 kHz, lightweight 6 GB VRAM).

Executed inside an engine-private virtualenv on the remote Colab GPU runtime by
``server/anime_sfx_engines.py`` with pinned ``hkchengrex/MMAudio`` code and
``Kijai/MMAudio_safetensors`` weights.
"""

from __future__ import annotations

MMAUDIO_V2_WORKER_BODY = r'''
import json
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
        sys.stderr.write("[colabone-mmaudio] ERROR: missing job config path\n")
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

    emit_progress("loading", 0.08, "正在加载 MMAudio V2 轻量拟音模型（44.1kHz）")
    import torch
    import soundfile as sf

    from mmaudio.eval_utils import all_model_cfg, generate, load_video
    from mmaudio.model.flow_matching import FlowMatching
    from mmaudio.model.networks import MMAudio, get_my_mmaudio
    from mmaudio.model.utils.features_utils import FeaturesUtils

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if device == "cuda" else torch.float32

    model_cfg = all_model_cfg["large_44k_v2"]
    net: MMAudio = get_my_mmaudio(model_cfg.model_name).to(device, dtype).eval()
    main_ckpt = model_dir / "weights" / "mmaudio_large_44k_v2.pth"
    vae_ckpt = model_dir / "ext_weights" / "v1-44.pth"
    sync_ckpt = model_dir / "ext_weights" / "synchformer_state_dict.pth"
    main_sd = torch.load(str(main_ckpt), map_location=device, weights_only=True)
    net.load_weights(main_sd)

    feature_utils = FeaturesUtils(
        tod_vae_ckpt=str(vae_ckpt),
        synchformer_ckpt=str(sync_ckpt),
        enable_conditions=True,
        mode=model_cfg.mode,
        bigvgan_vocoder_ckpt=None,
        need_vae_encoder=False,
    ).to(device, dtype).eval()

    fm = FlowMatching(min_sigma=0, inference_mode="euler", num_steps=int(cfg.get("steps", 25)))
    emit_progress("running", 0.25, f"MMAudio V2 加载完成，共 {len(jobs)} 个分镜待拟音")

    results = []
    total = max(1, len(jobs))
    for idx, job in enumerate(jobs):
        video_path = Path(job["video_path"])
        prompt = str(job.get("prompt") or "clean anime sound effects and ambient foley").strip()
        neg_prompt = str(job.get("negative_prompt") or "speech, human voice, singing, distorted noise").strip()
        duration = float(job.get("duration_seconds", 4.0))
        seed = int(job.get("seed", 42))
        out_wav = Path(job["output_wav"])
        out_wav.parent.mkdir(parents=True, exist_ok=True)

        emit_progress("running", 0.25 + 0.70 * (idx / total), f"正在为分镜 {idx + 1}/{total} 合成 MMAudio V2 拟音")
        video_info = load_video(video_path, duration)
        clip_frames = video_info.clip_frames.unsqueeze(0)
        sync_frames = video_info.sync_frames.unsqueeze(0)
        dur = float(video_info.duration_sec)
        seq_cfg = model_cfg.seq_cfg
        seq_cfg.duration = dur
        net.update_seq_lengths(seq_cfg.latent_seq_len, seq_cfg.clip_seq_len, seq_cfg.sync_seq_len)

        rng = torch.Generator(device=device).manual_seed(seed)
        with torch.inference_mode():
            audios = generate(
                clip_frames,
                sync_frames,
                [prompt],
                negative_text=[neg_prompt],
                feature_utils=feature_utils,
                net=net,
                fm=fm,
                rng=rng,
                cfg_strength=float(job.get("cfg_strength", 4.5)),
            )
        wav_np = audios.float().cpu()[0].numpy()
        if wav_np.ndim == 2 and wav_np.shape[0] <= 2:
            wav_np = wav_np.T
        sr = int(seq_cfg.sampling_rate or 44100)
        sf.write(str(out_wav), wav_np, sr, subtype="PCM_16")
        results.append({"shot_id": job.get("shot_id", ""), "output_wav": str(out_wav), "sample_rate": sr})

    result_path = Path(cfg["result_json"])
    result_path.write_text(json.dumps({"ok": True, "results": results}, ensure_ascii=False), encoding="utf-8")
    emit_progress("done", 1.0, "MMAudio V2 全部拟音合成完成")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        traceback.print_exc(file=sys.stderr)
        sys.stderr.write("[colabone-mmaudio] ERROR: worker exception\n")
        raise SystemExit(1)
'''
