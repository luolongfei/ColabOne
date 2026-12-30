"""Isolated remote worker body for Meta SAM 3 interactive mask preview/tracking,
Meta SAM Audio Large (large / large-tv / base), and ungated FlowSep fallback.

Executed inside ``venv_sam_audio`` on the remote Colab GPU.
"""

from __future__ import annotations

AUDIO_EXTRACT_SAM_WORKER_BODY = r'''#!/usr/bin/env python3
"""ColabOne isolated Meta SAM 3 + SAM Audio + FlowSep worker."""

from __future__ import annotations

import argparse
import base64
import gc
import io
import json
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


def _is_gated_auth_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in (
            "401",
            "403",
            "gated",
            "authorized",
            "access to model",
            "cannot access gated repo",
            "invalid user token",
        )
    )


def _render_mask_overlay_png(mask_2d: Any) -> tuple[str, list[float], float]:
    import numpy as np  # type: ignore
    from PIL import Image  # type: ignore

    m = np.asarray(mask_2d)
    if m.ndim > 2:
        m = m.reshape(m.shape[-2], m.shape[-1])
    binary = m > 0.5
    h, w = binary.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    # Vibrant cyan-teal highlight for interactive visual canvas overlay
    rgba[binary] = [14, 165, 233, 138]
    # Crisp bright outline
    ys, xs = np.where(binary)
    if len(xs) > 0 and len(ys) > 0:
        bbox = [
            round(float(xs.min()) / float(max(1, w)), 4),
            round(float(ys.min()) / float(max(1, h)), 4),
            round(float(xs.max()) / float(max(1, w)), 4),
            round(float(ys.max()) / float(max(1, h)), 4),
        ]
        coverage = float(binary.sum()) / float(max(1, h * w))
    else:
        bbox = [0.0, 0.0, 0.0, 0.0]
        coverage = 0.0
    buf = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii"), bbox, round(coverage, 4)


def _write_sam_audio_wav(path: Path, tensor: Any, sr: int) -> None:
    import numpy as np  # type: ignore
    import soundfile as sf  # type: ignore

    arr = tensor.detach().cpu().numpy() if hasattr(tensor, "detach") else np.asarray(tensor)
    arr = np.asarray(arr, dtype=np.float32)
    while arr.ndim > 2:
        arr = arr[0]
    if arr.ndim == 2 and arr.shape[0] <= 8 and arr.shape[1] > arr.shape[0]:
        arr = arr.T
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > 0.995:
        arr = arr * (0.99 / peak)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), arr, int(sr), subtype="PCM_24")


def _run_sam3_preview(job: dict[str, Any]) -> dict[str, Any]:
    import numpy as np  # type: ignore
    from PIL import Image  # type: ignore

    frame_path = Path(str(job["frame_path"]))
    hf_token = str(os.environ.get("HF_TOKEN") or job.get("hf_token") or "").strip()
    points = list(job.get("points") or [])
    box = job.get("box")
    text_hint = str(job.get("text_hint") or "").strip()

    if not hf_token:
        return {
            "ok": False,
            "gated_required": True,
            "repo": "facebook/sam3",
            "error": "Meta SAM 3 需要已获批授权的 Hugging Face Token，请先在设置中配置 HF Token 并同意 facebook/sam3 协议",
        }
    os.environ["HF_TOKEN"] = hf_token
    os.environ["HUGGING_FACE_HUB_TOKEN"] = hf_token

    emit_progress(15, "正在加载 Meta SAM 3 视频帧分割模型...")
    try:
        from sam3.model_builder import build_sam3_image_model  # type: ignore
        from sam3.model.sam3_image_processor import Sam3Processor  # type: ignore
    except Exception as exc:
        return {
            "ok": False,
            "error": f"SAM 3 推理库不可用：{exc}",
        }

    try:
        model = build_sam3_image_model()
        processor = Sam3Processor(model)
        image = Image.open(str(frame_path)).convert("RGB")
        w, h = image.size
        state = processor.set_image(image)
        emit_progress(55, "正在根据画布标点/框选生成 SAM 3 分割掩码...")
        output = None
        if text_hint and hasattr(processor, "set_text_prompt"):
            output = processor.set_text_prompt(state=state, prompt=text_hint)
        if box is not None and hasattr(processor, "add_geometric_prompt"):
            x1, y1, x2, y2 = [float(v) for v in box]
            cx = (x1 + x2) * 0.5
            cy = (y1 + y2) * 0.5
            bw = max(0.01, x2 - x1)
            bh = max(0.01, y2 - y1)
            output = processor.add_geometric_prompt(
                box=[cx, cy, bw, bh], label=True, state=state
            )
        if points and hasattr(processor, "add_geometric_prompt"):
            for pt in points:
                px = float(pt.get("x", 0.5))
                py = float(pt.get("y", 0.5))
                lbl = bool(int(pt.get("label", 1)))
                output = processor.add_geometric_prompt(
                    box=[px, py, 0.04, 0.04], label=lbl, state=state
                )
        if output is None:
            raise RuntimeError("SAM 3 未返回分割掩码，请调整标点或框选区域")
        masks = output.get("masks")
        scores = output.get("scores")
        if masks is None or len(masks) == 0:
            raise RuntimeError("未检测到目标区域掩码，请尝试扩大框选或补充提示词")
        best_idx = 0
        best_score = 0.9
        if scores is not None and len(scores) > 0:
            s_arr = [float(x) for x in scores]
            best_idx = int(np.argmax(s_arr))
            best_score = float(s_arr[best_idx])
        best_mask = masks[best_idx]
        if hasattr(best_mask, "detach"):
            best_mask = best_mask.detach().cpu().numpy()
        overlay_b64, bbox, coverage = _render_mask_overlay_png(best_mask)
        del processor, model
        release_cuda()
        emit_progress(100, "SAM 3 掩码预览完成")
        return {
            "ok": True,
            "mask_png_b64": overlay_b64,
            "bbox": bbox,
            "coverage": coverage,
            "score": round(best_score, 4),
            "width": w,
            "height": h,
        }
    except Exception as exc:
        release_cuda()
        if _is_gated_auth_error(exc):
            return {
                "ok": False,
                "gated_required": True,
                "repo": "facebook/sam3",
                "error": "当前 Hugging Face Token 尚未获得 facebook/sam3 授权，请前往 Hugging Face 同意协议后重试",
            }
        raise


def _run_sam_audio_text_or_visual(job: dict[str, Any]) -> dict[str, Any]:
    import numpy as np  # type: ignore
    import soundfile as sf  # type: ignore
    import torch  # type: ignore

    mode = str(job.get("action") or "sam_audio_text")
    audio_path = Path(str(job["audio_path"]))
    video_path_str = str(job.get("video_path") or "").strip()
    output_dir = Path(str(job["output_dir"]))
    output_dir.mkdir(parents=True, exist_ok=True)
    text_prompt = str(job.get("text_prompt") or "").strip()
    hf_token = str(os.environ.get("HF_TOKEN") or job.get("hf_token") or "").strip()
    model_repo = str(job.get("sam_model_repo") or "facebook/sam-audio-large")
    predict_spans = bool(job.get("predict_spans", False))
    reranking = max(1, int(job.get("reranking_candidates") or 1))
    visual_prompt = dict(job.get("visual_prompt") or {})

    if hf_token:
        os.environ["HF_TOKEN"] = hf_token
        os.environ["HUGGING_FACE_HUB_TOKEN"] = hf_token

    if mode == "sam_audio_visual":
        if not hf_token:
            return {
                "ok": False,
                "gated_required": True,
                "repo": model_repo,
                "error": "视觉画布抠音需要已获授权的 Hugging Face Token（facebook/sam3 与 facebook/sam-audio-large-tv）",
            }
        if not video_path_str or not Path(video_path_str).is_file():
            raise ValueError("视觉画布抠音必须提供源视频文件")
        emit_progress(10, "正在调用 Meta SAM 3 对全片段进行视频目标掩码追踪...")
        vp = None
        sid = None
        try:
            from sam3.model_builder import build_sam3_video_predictor  # type: ignore

            vp = build_sam3_video_predictor()
            start_resp = vp.handle_request(request={"type": "start_session", "resource_path": video_path_str})
            sid = start_resp["session_id"]
            fps = float(job.get("video_fps") or 25.0)
            frame_idx = max(0, int(round(float(visual_prompt.get("frame_sec") or 0.0) * fps)))
            req_prompt: dict[str, Any] = {
                "type": "add_prompt",
                "session_id": sid,
                "frame_index": frame_idx,
            }
            if visual_prompt.get("text_hint"):
                req_prompt["text"] = str(visual_prompt["text_hint"])
            if visual_prompt.get("box"):
                x1, y1, x2, y2 = [float(v) for v in visual_prompt["box"]]
                cx = (x1 + x2) * 0.5
                cy = (y1 + y2) * 0.5
                bw = max(0.01, x2 - x1)
                bh = max(0.01, y2 - y1)
                req_prompt["box"] = [cx, cy, bw, bh]
            if visual_prompt.get("points"):
                req_prompt["points"] = [[float(p["x"]), float(p["y"])] for p in visual_prompt["points"]]
                req_prompt["point_labels"] = [int(p.get("label", 1)) for p in visual_prompt["points"]]
            vp.handle_request(request=req_prompt)
            prop_resp = vp.handle_request(request={"type": "propagate_in_video", "session_id": sid})
            tracked_outputs: dict[int, Any] = {}
            if isinstance(prop_resp, dict):
                tracked_outputs = dict(prop_resp.get("outputs") or {})
            elif prop_resp is not None:
                for item in prop_resp:
                    if isinstance(item, dict) and "frame_index" in item:
                        tracked_outputs[int(item["frame_index"])] = item.get("outputs") or item

            # Collect bounded per-frame RGB + binary masks (downscale + cap frames to avoid RAM OOM)
            import av  # type: ignore
            from PIL import Image  # type: ignore

            raw_frames: list[tuple[int, Any]] = []
            with av.open(video_path_str) as container:
                for idx, frame in enumerate(container.decode(video=0)):
                    rgb = frame.to_ndarray(format="rgb24")
                    h0, w0 = rgb.shape[:2]
                    if max(h0, w0) > 640:
                        scale = 640.0 / float(max(h0, w0))
                        nw = max(16, int(round(w0 * scale)) & ~1)
                        nh = max(16, int(round(h0 * scale)) & ~1)
                        rgb = np.asarray(Image.fromarray(rgb).resize((nw, nh), Image.BILINEAR), dtype=np.uint8)
                    raw_frames.append((idx, rgb))
            if not raw_frames:
                raise RuntimeError("无法从源视频解码有效画面帧")
            max_frames = 900
            if len(raw_frames) > max_frames:
                step = len(raw_frames) / float(max_frames)
                raw_frames = [raw_frames[int(i * step)] for i in range(max_frames)]
            frames_list = []
            masks_list = []
            for orig_idx, rgb in raw_frames:
                frames_list.append(rgb)
                rh, rw = rgb.shape[:2]
                m_entry = tracked_outputs.get(orig_idx)
                if isinstance(m_entry, dict) and m_entry.get("masks") is not None:
                    m_np = m_entry["masks"]
                    if hasattr(m_np, "detach"):
                        m_np = m_np.detach().cpu().numpy()
                    m_np = np.asarray(m_np)
                    while m_np.ndim > 2:
                        m_np = m_np[0]
                    bin_m = (m_np > 0.5).astype(np.uint8)
                    if bin_m.shape[0] != rh or bin_m.shape[1] != rw:
                        bin_m = np.asarray(Image.fromarray(bin_m * 255).resize((rw, rh), Image.NEAREST)) > 127
                        bin_m = bin_m.astype(np.uint8)
                    masks_list.append(bin_m)
                else:
                    masks_list.append(np.zeros((rh, rw), dtype=np.uint8))
        except Exception as exc:
            release_cuda()
            if _is_gated_auth_error(exc):
                return {
                    "ok": False,
                    "gated_required": True,
                    "repo": "facebook/sam3",
                    "error": "当前 Hugging Face Token 尚未获得 facebook/sam3 或 facebook/sam-audio-large-tv 授权，请前往 Hugging Face 同意协议后重试",
                }
            raise
        finally:
            if vp is not None and sid is not None:
                try:
                    vp.handle_request(request={"type": "close_session", "session_id": sid})
                except Exception:
                    pass
            del vp
            release_cuda()

        emit_progress(52, f"正在加载 {model_repo} 执行视觉提示抠音（候选精排 x{reranking}）...")
        try:
            from sam_audio import SAMAudio, SAMAudioProcessor  # type: ignore

            device = "cuda" if torch.cuda.is_available() else "cpu"
            model = SAMAudio.from_pretrained(model_repo).to(device).eval()
            processor = SAMAudioProcessor.from_pretrained(model_repo)
            frames_t = torch.from_numpy(np.stack(frames_list, axis=0)).permute(0, 3, 1, 2)
            masks_t = torch.from_numpy(np.stack(masks_list, axis=0))
            masked_videos = processor.mask_videos([frames_t], [masks_t])
            batch = processor(
                audios=[str(audio_path)],
                descriptions=[text_prompt or ""],
                masked_videos=masked_videos,
            ).to(device)
            with torch.inference_mode():
                result = model.separate(
                    batch,
                    predict_spans=predict_spans,
                    reranking_candidates=reranking,
                )
            sr = int(processor.audio_sampling_rate)
            target_wav = output_dir / "sam_visual_target.wav"
            residual_wav = output_dir / "sam_visual_residual.wav"
            _write_sam_audio_wav(target_wav, result.target[0], sr)
            _write_sam_audio_wav(residual_wav, result.residual[0], sr)
            del model, processor
            release_cuda()
        except Exception as exc:
            release_cuda()
            if _is_gated_auth_error(exc):
                return {
                    "ok": False,
                    "gated_required": True,
                    "repo": model_repo,
                    "error": f"当前 Hugging Face Token 尚未获得 {model_repo} 授权，请前往 Hugging Face 同意协议后重试",
                }
            raise
        emit_progress(100, "Meta SAM 3 + SAM Audio 视觉抠音完成")
        return {
            "ok": True,
            "engine": model_repo,
            "target_path": str(target_wav.resolve()),
            "residual_path": str(residual_wav.resolve()),
            "sample_rate": sr,
        }

    # Text prompt mode: try Meta SAM Audio first if HF token is present, otherwise seamless FlowSep fallback.
    if hf_token:
        try:
            emit_progress(18, f"正在加载 {model_repo} 执行文本提示抠音（候选精排 x{reranking}）...")
            from sam_audio import SAMAudio, SAMAudioProcessor  # type: ignore

            device = "cuda" if torch.cuda.is_available() else "cpu"
            model = SAMAudio.from_pretrained(model_repo).to(device).eval()
            processor = SAMAudioProcessor.from_pretrained(model_repo)
            batch = processor(
                audios=[str(audio_path)],
                descriptions=[text_prompt],
            ).to(device)
            with torch.inference_mode():
                result = model.separate(
                    batch,
                    predict_spans=predict_spans,
                    reranking_candidates=reranking,
                )
            sr = int(processor.audio_sampling_rate)
            target_wav = output_dir / "sam_text_target.wav"
            residual_wav = output_dir / "sam_text_residual.wav"
            _write_sam_audio_wav(target_wav, result.target[0], sr)
            _write_sam_audio_wav(residual_wav, result.residual[0], sr)
            del model, processor
            release_cuda()
            emit_progress(100, "Meta SAM Audio 文本抠音完成")
            return {
                "ok": True,
                "engine": model_repo,
                "target_path": str(target_wav.resolve()),
                "residual_path": str(residual_wav.resolve()),
                "sample_rate": sr,
            }
        except Exception as exc:
            release_cuda()
            if not _is_gated_auth_error(exc):
                raise
            # Fall through to ungated FlowSep fallback

    emit_progress(30, "未检测到 Meta SAM Audio 授权，自动切换至无门控开源 FlowSep 文本抠音...")
    flowsep_dir = Path(str(job.get("flowsep_repo_dir") or ""))
    if not flowsep_dir.is_dir() or not (flowsep_dir / "lass_inference.py").is_file():
        return {
            "ok": False,
            "gated_required": True,
            "repo": model_repo,
            "error": "请配置已获 Meta SAM Audio 授权的 Hugging Face Token，或等待 FlowSep 兜底引擎就绪",
        }
    import subprocess

    target_wav = output_dir / "flowsep_target.wav"
    cmd = [
        sys.executable,
        str(flowsep_dir / "lass_inference.py"),
        "--text",
        text_prompt,
        "--audio",
        str(audio_path),
        "--output",
        str(target_wav),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(flowsep_dir),
        capture_output=True,
        text=True,
        check=False,
        stdin=subprocess.DEVNULL,
        timeout=1800,
    )
    if proc.returncode != 0 or not target_wav.is_file():
        raise RuntimeError(f"FlowSep 推理失败：{(proc.stderr or proc.stdout)[-400:]}")
    emit_progress(100, "FlowSep 文本抠音完成")
    return {
        "ok": True,
        "engine": "flowsep_fallback",
        "target_path": str(target_wav.resolve()),
        "residual_path": "",
        "sample_rate": 16000,
    }


def execute_job(job: dict[str, Any]) -> dict[str, Any]:
    action = str(job.get("action") or "").strip()
    if action == "sam3_preview":
        return _run_sam3_preview(job)
    if action in ("sam_audio_text", "sam_audio_visual"):
        return _run_sam_audio_text_or_visual(job)
    raise ValueError(f"不支持的 SAM 音频/视觉任务：{action}")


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
