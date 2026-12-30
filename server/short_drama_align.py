"""Per-shot Qwen3-ForcedAligner-0.6B word-level alignment, caching, and short-drama segmentation."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any, Callable

import requests

from common.comfyui import (
    ColabOneDramaSubtitleCue,
    ColabOneDramaSubtitleWord,
    ColabOneShortDramaLine,
    ColabOneShortDramaShot,
    ColabOneShortDramaSpec,
)
from common.files import atomic_json, colabone_sanitized_subprocess_env
from server.digital_human import _run_ffmpeg_command
from server.short_drama_subtitles import colabone_drama_subtitle_cues, colabone_drama_subtitle_text
from server.tts_engines import _ensure_parent_venv_pth

COLABONE_ALIGNER_REPO = "Qwen/Qwen3-ForcedAligner-0.6B"
COLABONE_ALIGNER_REVISION = "c7cbfc2048c462b0d63a45797104fc9db3ad62b7"
COLABONE_ALIGNER_CACHE_VERSION = "qwen3-fa-0.6b-v1-47831d0e82f9"
COLABONE_ALIGNER_PIP_PACKAGES: tuple[str, ...] = ("qwen-asr==0.0.6",)

# Exact verified file manifest for Qwen/Qwen3-ForcedAligner-0.6B (Apache-2.0).
COLABONE_ALIGNER_FILES: dict[str, tuple[int, str]] = {
    "chat_template.json": (
        1161,
        "75a8cfca24f00de72d796fbfed6858fc9614ef3dabd8696684cc3bc03a9c58ff",
    ),
    "config.json": (
        5982,
        "d616c65d46c4b90bdc651b0a0963ea932732241140f337f9bb6b0335a9c8ef09",
    ),
    "generation_config.json": (
        115,
        "948d089b23bca1d214e768d59c4438365665f52ec6d33678f4062206b3fbbb8c",
    ),
    "merges.txt": (
        1671853,
        "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5",
    ),
    "model.safetensors": (
        1835544544,
        "47831d0e82f96b20e9034dba01a075ee06436654719f6a68289e49f1b65ce0e7",
    ),
    "preprocessor_config.json": (
        330,
        "45e120a4eda2c20c5d7f2ea9354e63536bf35e27aa573fb7cdf78017b378770d",
    ),
    "tokenizer_config.json": (
        12666,
        "3ab80063f8511deb9566e6ad438d17b7a6277fcffd52d92854112f19d36bd81c",
    ),
    "vocab.json": (
        2776833,
        "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
    ),
}

_LANG_TO_QWEN = {"zh": "Chinese", "en": "English", "ja": "Japanese"}
_HARD_BREAK_PUNCT = frozenset("。！？!?；;\n")
_SOFT_BREAK_PUNCT = frozenset("，、,:：")
_TOKEN_RE = re.compile(r"(?:[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*|\S)\s*")

_ALIGNER_WORKER_SCRIPT = textwrap.dedent(
    """\
    import json
    import sys
    from pathlib import Path

    def main():
        req_path = Path(sys.argv[1])
        out_path = Path(sys.argv[2])
        payload = json.loads(req_path.read_text(encoding="utf-8"))
        model_dir = payload["model_dir"]
        jobs = payload["jobs"]

        import torch
        from qwen_asr import Qwen3ForcedAligner

        use_cuda = torch.cuda.is_available()
        dtype = torch.bfloat16 if use_cuda and torch.cuda.is_bf16_supported() else (torch.float16 if use_cuda else torch.float32)
        device_map = "cuda:0" if use_cuda else "cpu"
        model = Qwen3ForcedAligner.from_pretrained(
            model_dir,
            dtype=dtype,
            device_map=device_map,
        )
        results = {}
        for job in jobs:
            key = job["key"]
            text = str(job.get("text") or "").strip()
            if not text:
                results[key] = []
                continue
            try:
                aligned = model.align(
                    audio=job["wav_path"],
                    text=text,
                    language=job["language"],
                )
                items = []
                seq = aligned[0] if aligned else []
                for tok in seq:
                    t_text = str(getattr(tok, "text", "") or "")
                    st = float(getattr(tok, "start_time", 0.0) or 0.0)
                    ed = float(getattr(tok, "end_time", st) or st)
                    if t_text:
                        items.append({
                            "text": t_text,
                            "start_ms": max(0, int(round(st * 1000.0))),
                            "end_ms": max(0, int(round(ed * 1000.0))),
                        })
                results[key] = items
            except Exception:
                results[key] = []
        out_path.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")

    if __name__ == "__main__":
        main()
    """
)


def _sha256_file(path: Path) -> tuple[int, str]:
    hasher = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            hasher.update(chunk)
    return size, hasher.hexdigest()


def colabone_ensure_aligner_weights(task: Any, models_dir: Path, hf_token: str = "") -> Path:
    """Download and verify pinned Qwen3-ForcedAligner-0.6B model files into the shared models directory."""
    target_dir = models_dir / "audio_encoders" / "qwen3-forced-aligner-0.6b"
    if target_dir.is_symlink():
        raise RuntimeError("强制对齐模型目录不合法")
    target_dir.mkdir(parents=True, exist_ok=True)

    headers = {"User-Agent": "ColabOne/1.0"}
    token = str(hf_token or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    missing: list[tuple[str, int, str]] = []
    for filename, (expected_size, expected_sha) in COLABONE_ALIGNER_FILES.items():
        path = target_dir / filename
        if path.is_symlink():
            raise RuntimeError(f"强制对齐模型文件不能是符号链接：{filename}")
        if path.is_file():
            sz, digest = _sha256_file(path)
            if sz == expected_size and digest == expected_sha:
                continue
        missing.append((filename, expected_size, expected_sha))

    if not missing:
        return target_dir

    if task is not None and hasattr(task, "note"):
        task.note("正在准备 Qwen3-ForcedAligner-0.6B 强制对齐模型（Apache-2.0）")

    for filename, expected_size, expected_sha in missing:
        if task is not None and hasattr(task, "check"):
            task.check()
        url = f"https://huggingface.co/{COLABONE_ALIGNER_REPO}/resolve/{COLABONE_ALIGNER_REVISION}/{filename}"
        dst = target_dir / filename
        tmp = target_dir / f".{filename}.tmp"
        hasher = hashlib.sha256()
        total = 0
        try:
            with requests.get(url, stream=True, timeout=(20, 300), headers=headers) as resp:
                resp.raise_for_status()
                if not str(resp.url).startswith("https://"):
                    raise RuntimeError(f"强制对齐模型下载地址不安全：{filename}")
                with tmp.open("wb") as out:
                    for chunk in resp.iter_content(chunk_size=1024 * 1024):
                        if task is not None and hasattr(task, "check"):
                            task.check()
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > expected_size + 4096:
                            raise RuntimeError(f"强制对齐模型文件超出预期大小：{filename}")
                        hasher.update(chunk)
                        out.write(chunk)
            if total != expected_size or hasher.hexdigest() != expected_sha:
                raise RuntimeError(f"强制对齐模型文件校验失败：{filename}")
            tmp.replace(dst)
        finally:
            tmp.unlink(missing_ok=True)
    return target_dir


def _extract_shot_wav(task: Any, ffmpeg: str, clip_path: Path, dst_wav: Path) -> Path:
    _run_ffmpeg_command(
        [
            ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(clip_path),
            "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
            str(dst_wav),
        ],
        task,
        dst_wav.with_suffix(".log"),
    )
    return dst_wav


def _tokenize_dialogue(text: str, language: str) -> list[str]:
    clean = " ".join(str(text or "").strip().split())
    if not clean:
        return []
    if language == "en":
        raw_parts = clean.split(" ")
        tokens: list[str] = []
        for idx, part in enumerate(raw_parts):
            tokens.append(part if idx == len(raw_parts) - 1 else part + " ")
        return tokens
    return _TOKEN_RE.findall(clean)


def _token_visual_weight(token: str) -> float:
    weight = 0.0
    for ch in token:
        if ord(ch) < 128:
            weight += 0.55
        else:
            weight += 1.0
    return max(0.5, weight)


def _subtitle_speaker(line: ColabOneShortDramaLine) -> str:
    # Keep voice direction in ASS speaker metadata, outside the spoken text.
    if line.delivery == "narration":
        return "旁白"
    if line.delivery == "inner":
        suffix = "（内心独白）"
        return line.speaker_name[:120 - len(suffix)] + suffix
    return line.speaker_name


def colabone_drama_estimate_shot_words(
    shot: ColabOneShortDramaShot,
) -> list[dict[str, Any]]:
    """Deterministic proportional word timing fallback inside a single shot."""
    dur_ms = max(500, int(shot.duration_seconds) * 1000)
    margin = min(140, dur_ms // 10)
    usable = max(200, dur_ms - 2 * margin)
    line_tokens = [_tokenize_dialogue(line.text_primary, line.language) for line in shot.dialogues]
    line_weights = [
        max(1.0, sum(_token_visual_weight(tok) for tok in toks))
        for toks in line_tokens
    ]
    n_lines = len(shot.dialogues)
    pause_ms = min(180, usable // max(1, 2 * n_lines)) if n_lines > 1 else 0
    total_pause = pause_ms * max(0, n_lines - 1)
    speech_budget = max(1, usable - total_pause)
    total_weight = sum(line_weights) or 1.0
    end_limit = dur_ms - min(20, margin)

    cum_weight = 0.0
    grouped: list[dict[str, Any]] = []
    for line_idx, (line, toks, weight) in enumerate(
        zip(shot.dialogues, line_tokens, line_weights, strict=True)
    ):
        line_start = margin + int(round(speech_budget * (cum_weight / total_weight))) + line_idx * pause_ms
        cum_weight += weight
        line_end = margin + int(round(speech_budget * (cum_weight / total_weight))) + line_idx * pause_ms
        line_start = max(0, min(end_limit - 1, line_start))
        line_end = max(line_start + 1, min(end_limit, line_end))
        line_span = max(1, line_end - line_start)

        tok_weights = [_token_visual_weight(tok) for tok in toks]
        tw_sum = sum(tok_weights) or 1.0
        tok_acc = 0.0
        words: list[dict[str, Any]] = []
        for idx, (tok, tw) in enumerate(zip(toks, tok_weights, strict=True)):
            w_start = line_start + int(round(line_span * (tok_acc / tw_sum)))
            tok_acc += tw
            if idx == len(toks) - 1:
                w_end = line_end
            else:
                w_end = line_start + int(round(line_span * (tok_acc / tw_sum)))
            w_start = max(line_start, min(end_limit - 1, w_start))
            w_end = max(w_start + 1, min(end_limit, w_end))
            words.append({"text": tok, "start_ms": w_start, "end_ms": w_end, "emphasis": False})
        grouped.append(
            {
                "speaker": _subtitle_speaker(line),
                "language": line.language,
                "text": line.text_primary,
                "words": words,
            }
        )
    return grouped


def _map_aligned_tokens_to_lines(
    shot: ColabOneShortDramaShot,
    aligned_tokens: list[dict[str, Any]],
) -> list[dict[str, Any]] | None:
    """Re-attach speaker & punctuation onto Qwen3-ForcedAligner token timestamps per dialogue line."""
    if not aligned_tokens:
        return None
    dur_ms = max(500, int(shot.duration_seconds) * 1000)

    # Flatten normalized aligned chars/units with their ms spans.
    unit_spans: list[tuple[str, int, int]] = []
    for tok in aligned_tokens:
        txt = str(tok.get("text") or "").strip()
        if not txt:
            continue
        st = max(0, min(dur_ms - 20, int(tok.get("start_ms") or 0)))
        ed = max(st + 20, min(dur_ms, int(tok.get("end_ms") or st + 40)))
        norm_chars = [ch.lower() for ch in txt if ch.isalnum()]
        if not norm_chars:
            continue
        step = max(1.0, (ed - st) / len(norm_chars))
        for ci, ch in enumerate(norm_chars):
            cs = int(round(st + ci * step))
            ce = int(round(st + (ci + 1) * step)) if ci < len(norm_chars) - 1 else ed
            unit_spans.append((ch, cs, max(cs + 10, ce)))

    if not unit_spans:
        return None

    cursor = 0
    matched_units = 0
    total_expected_units = 0
    grouped: list[dict[str, Any]] = []

    for line in shot.dialogues:
        toks = _tokenize_dialogue(line.text_primary, line.language)
        words: list[dict[str, Any]] = []
        last_end = unit_spans[min(cursor, len(unit_spans) - 1)][1]
        for tok in toks:
            # Unicode str.isalnum() matches Latin, digits, CJK ideographs, Kana & Hangul,
            # while excluding all ASCII and full-width CJK punctuation stripped by forced aligners.
            stripped = [ch.lower() for ch in tok if ch.isalnum()]
            if not stripped:
                # Standalone punctuation attaches to previous word visually without consuming audio span.
                if words:
                    words[-1]["text"] += tok
                else:
                    words.append({"text": tok, "start_ms": last_end, "end_ms": min(dur_ms, last_end + 40), "emphasis": False})
                continue
            total_expected_units += len(stripped)
            tok_start: int | None = None
            tok_end: int | None = None
            for ch in stripped:
                # Bounded lookahead handles minor normalization differences cleanly.
                found = -1
                limit = min(len(unit_spans), cursor + 8)
                for probe in range(cursor, limit):
                    if unit_spans[probe][0] == ch:
                        found = probe
                        break
                if found >= 0:
                    _, us, ue = unit_spans[found]
                    if tok_start is None:
                        tok_start = us
                    tok_end = ue
                    cursor = found + 1
                    matched_units += 1
            if tok_start is None or tok_end is None:
                tok_start = last_end
                tok_end = min(dur_ms, tok_start + max(60, 80 * len(stripped)))
            tok_end = max(tok_start + 20, min(dur_ms, tok_end))
            words.append({"text": tok, "start_ms": tok_start, "end_ms": tok_end, "emphasis": False})
            last_end = tok_end
        grouped.append(
            {
                "speaker": _subtitle_speaker(line),
                "language": line.language,
                "text": line.text_primary,
                "words": words,
            }
        )

    if total_expected_units > 0 and matched_units / total_expected_units < 0.45:
        return None
    return grouped


def _ensure_aligner_venv_python(task: Any, runtime_root: Path) -> Path:
    """Provision an isolated child venv for qwen-asr==0.0.6 while inheriting parent PyTorch CUDA."""
    import importlib.util

    if importlib.util.find_spec("qwen_asr") is not None:
        return Path(sys.executable)

    venv_dir = runtime_root / "short-drama-aligner-venv"
    if venv_dir.is_symlink():
        raise RuntimeError("强制对齐虚拟环境目录不合法")
    py_bin = venv_dir / "bin" / "python"
    if not py_bin.is_file():
        py_win = venv_dir / "Scripts" / "python.exe"
        if py_win.is_file():
            py_bin = py_win
    ready_marker = venv_dir / ".colabone_ready.json"
    expected_sig = {"worker": "qwen3_forced_aligner", "packages": list(COLABONE_ALIGNER_PIP_PACKAGES)}
    if py_bin.is_file() and ready_marker.is_file():
        try:
            if json.loads(ready_marker.read_text(encoding="utf-8")) == expected_sig:
                return py_bin
        except Exception:
            pass

    if task is not None and hasattr(task, "note"):
        task.note("首次按需准备 Qwen3-ForcedAligner 隔离环境（qwen-asr==0.0.6）")
    env = colabone_sanitized_subprocess_env()
    if not py_bin.is_file():
        subprocess.run(
            [sys.executable, "-m", "venv", "--system-site-packages", str(venv_dir)],
            check=True,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=180,
        )
        py_bin = venv_dir / "bin" / "python"
        if not py_bin.is_file():
            py_bin = venv_dir / "Scripts" / "python.exe"
    _ensure_parent_venv_pth(venv_dir)
    if task is not None and hasattr(task, "check"):
        task.check()
    subprocess.run(
        [
            str(py_bin), "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
            *COLABONE_ALIGNER_PIP_PACKAGES,
        ],
        check=True,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=600,
    )
    atomic_json(ready_marker, expected_sig)
    return py_bin


def _run_qwen3_aligner_worker(
    task: Any,
    model_dir: Path,
    jobs: list[dict[str, str]],
    work: Path,
    *,
    runtime_root: Path | None = None,
) -> dict[str, list[dict[str, Any]]]:
    py_bin = _ensure_aligner_venv_python(task, runtime_root or model_dir.parent.parent)
    req_path = work / "align_req.json"
    out_path = work / "align_out.json"
    script_path = work / "align_worker.py"
    req_path.write_text(
        json.dumps({"model_dir": str(model_dir), "jobs": jobs}, ensure_ascii=False),
        encoding="utf-8",
    )
    script_path.write_text(_ALIGNER_WORKER_SCRIPT, encoding="utf-8")
    env = colabone_sanitized_subprocess_env()
    env.setdefault("TOKENIZERS_PARALLELISM", "false")
    proc = subprocess.run(
        [str(py_bin), str(script_path), str(req_path), str(out_path)],
        capture_output=True,
        text=True,
        timeout=max(120, 30 * len(jobs)),
        stdin=subprocess.DEVNULL,
        env=env,
        check=False,
    )
    if task is not None and hasattr(task, "check"):
        task.check()
    if proc.returncode != 0 or not out_path.is_file():
        err = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise RuntimeError(f"Qwen3-ForcedAligner 子进程执行失败：{err or proc.returncode}")
    parsed = json.loads(out_path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise RuntimeError("强制对齐输出格式无效")
    return parsed


def colabone_drama_segment_shot_cues(
    shot_id: str,
    shot_offset_ms: int,
    shot_duration_ms: int,
    line_groups: list[dict[str, Any]],
    *,
    max_chars_per_line: int = 14,
) -> list[ColabOneDramaSubtitleCue]:
    """Segment word-aligned dialogue lines into readable, non-overlapping short-drama subtitle cues."""
    cues: list[ColabOneDramaSubtitleCue] = []
    shot_end_ms = shot_offset_ms + max(200, int(shot_duration_ms))
    budget = max(4.0, float(max_chars_per_line))
    pause_split_ms = 380
    cue_counter = 0

    for group in line_groups:
        speaker = str(group.get("speaker") or "").strip()
        language = str(group.get("language") or "zh")
        if language not in ("zh", "en", "ja"):
            language = "zh"
        raw_words = group.get("words") or []
        if not raw_words:
            continue

        chunks: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        current_weight = 0.0

        for idx, word in enumerate(raw_words):
            w_text = str(word.get("text") or "")
            if not w_text:
                continue
            w_weight = _token_visual_weight(w_text)
            prev_end = int(current[-1]["end_ms"]) if current else None
            cur_start = int(word.get("start_ms") or 0)
            has_pause = prev_end is not None and (cur_start - prev_end) >= pause_split_ms

            if current and (has_pause or current_weight + w_weight > budget):
                chunks.append(current)
                current = []
                current_weight = 0.0

            current.append(word)
            current_weight += w_weight

            stripped = w_text.rstrip()
            last_ch = stripped[-1] if stripped else ""
            is_last = idx == len(raw_words) - 1
            if not is_last and (
                last_ch in _HARD_BREAK_PUNCT
                or (last_ch in _SOFT_BREAK_PUNCT and current_weight >= budget * 0.65)
            ):
                chunks.append(current)
                current = []
                current_weight = 0.0

        if current:
            # Merge orphan tiny trailing token (<= 2 CJK chars) into previous chunk if it fits lightly.
            tail = colabone_drama_subtitle_text("".join(str(w.get("text") or "") for w in current))
            if (
                chunks
                and _token_visual_weight(tail) <= 2.2
                and sum(_token_visual_weight(str(w.get("text") or "")) for w in chunks[-1]) <= budget * 1.15
            ):
                chunks[-1].extend(current)
            else:
                chunks.append(current)

        for chunk in chunks:
            cue_counter += 1
            word_models: list[ColabOneDramaSubtitleWord] = []
            text_parts: list[str] = []
            for w in chunk:
                w_start = max(shot_offset_ms, min(shot_end_ms - 20, shot_offset_ms + int(w.get("start_ms") or 0)))
                w_end = max(w_start + 20, min(shot_end_ms, shot_offset_ms + int(w.get("end_ms") or 0)))
                wt = str(w.get("text") or "")
                text_parts.append(wt)
                word_models.append(
                    ColabOneDramaSubtitleWord(
                        text=wt,
                        start_ms=w_start,
                        end_ms=w_end,
                        emphasis=bool(w.get("emphasis", False)),
                    )
                )
            cue_text = "".join(text_parts).strip()
            if not cue_text or not word_models:
                continue
            c_start = min(word_models[0].start_ms, max(shot_offset_ms, shot_end_ms - 20))
            c_end = min(shot_end_ms, max(c_start + 20, word_models[-1].end_ms))
            if c_end <= c_start:
                c_start = max(shot_offset_ms, c_end - 1)
            cues.append(
                ColabOneDramaSubtitleCue(
                    id=f"{shot_id}_c{cue_counter:02d}",
                    shot_id=shot_id,
                    speaker=speaker,
                    text=cue_text,
                    start_ms=c_start,
                    end_ms=c_end,
                    language=language,
                    words=word_models,
                )
            )

    # Preserve punctuation until after segmentation so pauses and boundaries survive.
    cues = colabone_drama_subtitle_cues(cues)
    return _enforce_monotonic_cue_bounds(cues, shot_offset_ms, shot_end_ms)


def _enforce_monotonic_cue_bounds(
    cues: list[ColabOneDramaSubtitleCue],
    min_ms: int,
    max_ms: int,
) -> list[ColabOneDramaSubtitleCue]:
    """Guarantee strict non-overlapping cues inside [min_ms, max_ms] with start_ms < end_ms."""
    if not cues or max_ms <= min_ms:
        return cues
    n = len(cues)
    min_cue_ms = max(1, min(20, (max_ms - min_ms) // max(1, n)))
    starts: list[int] = []
    ends: list[int] = []
    for cue in cues:
        st = max(min_ms, min(max_ms - min_cue_ms, int(cue.start_ms)))
        ed = max(st + min_cue_ms, min(max_ms, int(cue.end_ms)))
        starts.append(st)
        ends.append(ed)

    # Forward pass: resolve overlaps without losing monotonic order.
    for i in range(1, n):
        if starts[i] < ends[i - 1]:
            midpoint = min(ends[i - 1], max(starts[i - 1] + min_cue_ms, starts[i]))
            ends[i - 1] = max(starts[i - 1] + min_cue_ms, midpoint)
            starts[i] = ends[i - 1]
            if ends[i] < starts[i] + min_cue_ms:
                ends[i] = starts[i] + min_cue_ms

    # Backward pull pass: if trailing cues pushed past max_ms, pull earlier boundaries back
    # inside [min_ms, max_ms] so no cue is ever inverted or dropped.
    if ends[-1] > max_ms:
        ends[-1] = max_ms
        for i in range(n - 1, -1, -1):
            if starts[i] > ends[i] - min_cue_ms:
                starts[i] = max(min_ms, ends[i] - min_cue_ms)
            if i > 0 and ends[i - 1] > starts[i]:
                ends[i - 1] = starts[i]

    # Final safety guard for extreme density (e.g. more cues than min_cue_ms slots):
    if any(ends[i] <= starts[i] or starts[i] < min_ms or ends[i] > max_ms for i in range(n)) or any(
        starts[i] < ends[i - 1] for i in range(1, n)
    ):
        span = max_ms - min_ms
        for i in range(n):
            st = min_ms + (span * i) // n
            ed = min_ms + (span * (i + 1)) // n
            if ed <= st:
                ed = min(max_ms, st + 1)
                st = max(min_ms, ed - 1)
            starts[i] = st
            ends[i] = ed

    out: list[ColabOneDramaSubtitleCue] = []
    for cue, st, ed in zip(cues, starts, ends, strict=True):
        if st != cue.start_ms or ed != cue.end_ms:
            out.append(cue.model_copy(update={"start_ms": st, "end_ms": ed}))
        else:
            out.append(cue)
    return out


def colabone_drama_align_shots(
    task: Any,
    ffmpeg: str,
    spec: ColabOneShortDramaSpec,
    shot_clips: list[Path],
    *,
    cache_dir: Path,
    models_dir: Path,
    work: Path,
    hf_token: str = "",
    align_runner: Callable[[Any, Path, list[dict[str, str]], Path], dict[str, list[dict[str, Any]]]] | None = None,
) -> tuple[list[ColabOneDramaSubtitleCue], str]:
    """Align all dialogue shots with per-shot caching and graceful proportional fallback."""
    if cache_dir.is_symlink():
        raise RuntimeError("字幕对齐缓存目录不合法")
    cache_dir.mkdir(parents=True, exist_ok=True)

    max_chars = spec.subtitles.style.max_chars_per_line if spec.subtitles else (12 if spec.aspect_ratio == "9:16" else 20)
    pending_jobs: list[dict[str, Any]] = []
    cached_groups: dict[int, tuple[list[dict[str, Any]], str]] = {}

    for idx, (shot, clip_path) in enumerate(zip(spec.shots, shot_clips, strict=True)):
        if shot.kind == "card" or not shot.dialogues:
            continue
        if task is not None and hasattr(task, "check"):
            task.check()
        _, clip_sha = _sha256_file(clip_path)
        dialogue_sig = [
            {"speaker": d.speaker_name, "text": d.text_primary, "language": d.language,
             **({"delivery": d.delivery} if d.delivery != "dialogue" else {})}
            for d in shot.dialogues
        ]
        key_payload = json.dumps(
            [COLABONE_ALIGNER_CACHE_VERSION, clip_sha, shot.duration_seconds, dialogue_sig],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        cache_key = hashlib.sha256(key_payload.encode("utf-8")).hexdigest()
        cache_file = cache_dir / f"{cache_key}.json"
        if cache_file.is_file() and not cache_file.is_symlink():
            try:
                loaded = json.loads(cache_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and isinstance(loaded.get("groups"), list):
                    cached_groups[idx] = (loaded["groups"], str(loaded.get("source") or "qwen3_forced_aligner"))
                    continue
            except Exception:
                pass
        wav_path = work / f"align_shot_{idx:03d}.wav"
        _extract_shot_wav(task, ffmpeg, clip_path, wav_path)
        primary_lang = shot.dialogues[0].language
        full_text = " ".join(d.text_primary.strip() for d in shot.dialogues if d.text_primary.strip())
        pending_jobs.append(
            {
                "idx": idx,
                "key": f"s{idx}",
                "shot": shot,
                "wav_path": str(wav_path),
                "text": full_text,
                "language": _LANG_TO_QWEN.get(primary_lang, "Chinese"),
                "cache_file": cache_file,
            }
        )

    sources_seen: set[str] = {src for _, src in cached_groups.values()}

    if pending_jobs:
        if task is not None and hasattr(task, "note"):
            task.note(f"正在使用 Qwen3-ForcedAligner-0.6B 对齐 {len(pending_jobs)} 个对白镜头")
        aligned_batch: dict[str, list[dict[str, Any]]] = {}
        try:
            worker_jobs = [
                {
                    "key": item["key"],
                    "wav_path": item["wav_path"],
                    "text": item["text"],
                    "language": item["language"],
                }
                for item in pending_jobs
            ]
            if align_runner is None:
                model_dir = colabone_ensure_aligner_weights(task, models_dir, hf_token=hf_token)
                aligned_batch = _run_qwen3_aligner_worker(
                    task,
                    model_dir,
                    worker_jobs,
                    work,
                    runtime_root=cache_dir.parent,
                )
            else:
                model_dir = models_dir / "audio_encoders" / "qwen3-forced-aligner-0.6b"
                aligned_batch = align_runner(task, model_dir, worker_jobs, work)
        except Exception as exc:
            if task is not None and hasattr(task, "note"):
                task.note(
                    f"强制对齐模型暂不可用，已自动降级为节奏估算时间轴（可在审片台微调）：{exc}",
                    "warning",
                )
            aligned_batch = {}

        for item in pending_jobs:
            idx = item["idx"]
            shot = item["shot"]
            raw_tokens = aligned_batch.get(item["key"]) or []
            mapped = _map_aligned_tokens_to_lines(shot, raw_tokens)
            if mapped is not None:
                groups = mapped
                src_label = "qwen3_forced_aligner"
            else:
                groups = colabone_drama_estimate_shot_words(shot)
                src_label = "fallback"
            cached_groups[idx] = (groups, src_label)
            sources_seen.add(src_label)
            if src_label == "qwen3_forced_aligner":
                try:
                    atomic_json(item["cache_file"], {"source": src_label, "groups": groups})
                except OSError:
                    pass

    all_cues: list[ColabOneDramaSubtitleCue] = []
    offset_ms = 0
    for idx, shot in enumerate(spec.shots):
        shot_dur_ms = int(shot.duration_seconds) * 1000
        if idx in cached_groups:
            groups, _ = cached_groups[idx]
            all_cues.extend(
                colabone_drama_segment_shot_cues(
                    shot.shot_id,
                    offset_ms,
                    shot_dur_ms,
                    groups,
                    max_chars_per_line=max_chars,
                )
            )
        offset_ms += shot_dur_ms

    if all_cues and offset_ms > 0:
        all_cues = _enforce_monotonic_cue_bounds(all_cues, 0, offset_ms)

    if not all_cues:
        overall_source = "none"
    elif "fallback" in sources_seen and "qwen3_forced_aligner" in sources_seen:
        overall_source = "mixed"
    elif "fallback" in sources_seen:
        overall_source = "fallback"
    else:
        overall_source = "qwen3_forced_aligner"
    return all_cues, overall_source
