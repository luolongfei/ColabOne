"""Isolated remote worker body for multilingual ASR & emotion tagging of golden voice clips.

Reuses ColabOne's shared ``FunAudioLLM/SenseVoiceSmall`` weights directory so zero duplicate
ASR models are ever downloaded when Live Studio and Audio Extraction Studio are both used.
"""

from __future__ import annotations

AUDIO_EXTRACT_ASR_WORKER_BODY = r'''#!/usr/bin/env python3
"""ColabOne SenseVoiceSmall batch ASR & emotion tagger for golden voice clips."""

from __future__ import annotations

import argparse
import gc
import json
import os
import re
import sys
import traceback
from pathlib import Path
from typing import Any


def emit_progress(pct: float, msg: str) -> None:
    clamped = round(max(0.0, min(100.0, float(pct))), 1)
    payload = json.dumps({"progress": clamped, "message": str(msg or "")}, ensure_ascii=False)
    print(f"COLABONE_PROGRESS:{payload}", flush=True)


_TAG_RE = re.compile(r"<\|([^|]+)\|>")


def parse_sensevoice_rich_text(raw: str) -> dict[str, str]:
    tags = _TAG_RE.findall(raw or "")
    clean_text = _TAG_RE.sub("", raw or "").strip()
    lang = "zh"
    emotion = "neutral"
    for tag in tags:
        tl = tag.strip().lower()
        if tl in ("zh", "ja", "en", "ko", "yue"):
            lang = "zh" if tl == "yue" else tl
        elif tl in ("happy", "angry", "sad", "neutral", "fearful", "disgusted", "surprised"):
            emotion = tl
    return {"text": clean_text, "language": lang, "emotion": emotion}


def execute_job(job: dict[str, Any]) -> dict[str, Any]:
    items = list(job.get("items") or [])
    model_dir = Path(str(job.get("sensevoice_dir") or ""))
    hf_token = str(os.environ.get("HF_TOKEN") or job.get("hf_token") or "").strip()
    if not items:
        return {"ok": True, "results": {}}

    model_dir.mkdir(parents=True, exist_ok=True)
    has_weights = (model_dir / "config.yaml").is_file() and (
        (model_dir / "model.pt").is_file() or (model_dir / "model.onnx").is_file()
    )
    if not has_weights:
        emit_progress(15, "正在按需拉取 SenseVoiceSmall 多语种台词与情绪识别权重...")
        from huggingface_hub import snapshot_download  # type: ignore

        snapshot_download(
            repo_id="FunAudioLLM/SenseVoiceSmall",
            revision="3847d57b6bdf2dd8875cb1508d2af43d80a16bf7",
            local_dir=str(model_dir),
            token=hf_token or None,
        )

    emit_progress(35, "正在加载 SenseVoiceSmall 识别角色黄金干声台词与情绪...")
    import torch  # type: ignore
    from funasr import AutoModel  # type: ignore

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    model = AutoModel(
        model=str(model_dir),
        trust_remote_code=False,
        device=device,
        disable_update=True,
    )
    results: dict[str, dict[str, str]] = {}
    total = max(1, len(items))
    for idx, item in enumerate(items):
        item_id = str(item.get("id") or f"item_{idx}")
        audio_path = str(item.get("path") or "")
        if not audio_path or not Path(audio_path).is_file():
            continue
        emit_progress(35 + (60.0 * idx / total), f"正在识别台词（{idx + 1}/{total}）...")
        try:
            res = model.generate(
                input=audio_path,
                cache={},
                language="auto",
                use_itn=True,
                batch_size_s=60,
            )
            raw_text = ""
            if isinstance(res, list) and res and isinstance(res[0], dict):
                raw_text = str(res[0].get("text") or "")
            results[item_id] = parse_sensevoice_rich_text(raw_text)
        except Exception:
            results[item_id] = {"text": "", "language": "zh", "emotion": "neutral"}

    del model
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    emit_progress(100, "台词与情绪自动标注完成")
    return {"ok": True, "results": results, "engine": "sensevoice_small"}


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
