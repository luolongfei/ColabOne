"""Short-drama subtitle font catalog, SRT/ASS compiler, timeline codec, and FFmpeg burn-in."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import struct
import subprocess
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

import requests

from common.comfyui import (
    ColabOneDramaSubtitleCue,
    ColabOneDramaSubtitleStyle,
    ColabOneDramaSubtitleWord,
    is_valid_colabone_font_bytes,
)
from server.digital_human import _run_ffmpeg_command

COLABONE_ASS_TIMELINE_PREFIX = "; ColabOne-Timeline-v1: "
COLABONE_SUBTITLE_ENGINE_VERSION = "co-sub-v1"

# Five verified SIL OFL 1.1 open-source CJK fonts with pinned upstream URLs and SHA-256 digests.
COLABONE_SUBTITLE_FONTS: dict[str, dict[str, Any]] = {
    "noto_sans_cjk": {
        "id": "noto_sans_cjk",
        "label": "思源黑体",
        "family": "Noto Sans CJK SC",
        "filename": "NotoSansCJKsc-Bold.otf",
        "license": "SIL OFL 1.1",
        "url": "https://raw.githubusercontent.com/notofonts/noto-cjk/165c01b46ea533872e002e0785ff17e44f6d97d8/Sans/OTF/SimplifiedChinese/NotoSansCJKsc-Bold.otf",
        "size": 17002248,
        "sha256": "b5f0d1a190a7f9b43c310a8850630af12553df32c4c050543f9059732d9b4c0a",
    },
    "noto_serif_cjk": {
        "id": "noto_serif_cjk",
        "label": "思源宋体",
        "family": "Noto Serif CJK SC",
        "filename": "NotoSerifCJKsc-Bold.otf",
        "license": "SIL OFL 1.1",
        "url": "https://raw.githubusercontent.com/notofonts/noto-cjk/9b0f1436e455d902de067a2501422e5dc71ad16b/Serif/OTF/SimplifiedChinese/NotoSerifCJKsc-Bold.otf",
        "size": 25521460,
        "sha256": "8af07d4b6c2e82bcc72a30e066eaf295f11b9424f4aad2eaa9fe0e9c3b38fc73",
    },
    "smiley_sans": {
        "id": "smiley_sans",
        "label": "得意黑",
        "family": "Smiley Sans Oblique",
        "filename": "SmileySans-Oblique.ttf",
        "license": "SIL OFL 1.1",
        "url": "https://github.com/atelier-anchor/smiley-sans/releases/download/v2.0.1/smiley-sans-v2.0.1.zip",
        "archive_size": 5781344,
        "archive_sha256": "299c0be6c960ae37361762eca76f7d0cd516615435bb96c0d4b98a1e70178a07",
        "archive_member": "SmileySans-Oblique.ttf",
        "size": 2629764,
        "sha256": "b447d7e781f08bc95c4c9f23ba71ed2b8ebb639aa7184485c71c4ca5afcd25c4",
    },
    "lxgw_wenkai": {
        "id": "lxgw_wenkai",
        "label": "霞鹜文楷",
        "family": "LXGW WenKai",
        "filename": "LXGWWenKai-Medium.ttf",
        "license": "SIL OFL 1.1",
        "url": "https://github.com/lxgw/LxgwWenKai/releases/download/v1.530/LXGWWenKai-Medium.ttf",
        "size": 25800076,
        "sha256": "f4b8a34d1f838fe411540cb7c97b1c384ac9738a876c4104500bc42508b2312a",
    },
    "zcool_kuaile": {
        "id": "zcool_kuaile",
        "label": "站酷快乐体",
        "family": "ZCOOL KuaiLe",
        "filename": "ZCOOLKuaiLe-Regular.ttf",
        "license": "SIL OFL 1.1",
        "url": "https://raw.githubusercontent.com/google/fonts/a606d6f3181c62b792c8c1463d09c6a8abb8a12/ofl/zcoolkuaile/ZCOOLKuaiLe-Regular.ttf",
        "size": 1514968,
        "sha256": "812a6fc1fe54b6d73a419245c32dfeba8aa33104d5be90d1cf6af082007cb71d",
    },
}

_SAFE_FONT_FAMILY_RE = re.compile(r"[\r\n,{}\\\x00-\x1f\x7f]+")


def sanitize_colabone_font_family(name: str, fallback: str = "Noto Sans CJK SC") -> str:
    cleaned = _SAFE_FONT_FAMILY_RE.sub(" ", str(name or "")).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)[:100]
    return cleaned or fallback


def colabone_extract_font_family_name(data: bytes) -> str:
    """Extract preferred typographic or font family name from an SFNT (.ttf/.otf) name table."""
    if len(data) < 12:
        return ""
    try:
        num_tables = struct.unpack(">H", data[4:6])[0]
    except struct.error:
        return ""
    if num_tables <= 0 or len(data) < 12 + num_tables * 16:
        return ""
    name_off = 0
    name_len = 0
    for idx in range(num_tables):
        pos = 12 + idx * 16
        if data[pos : pos + 4] == b"name":
            name_off, name_len = struct.unpack(">II", data[pos + 8 : pos + 16])
            break
    if not name_off or name_len < 6 or name_off + name_len > len(data):
        return ""
    try:
        count, str_off = struct.unpack(">HH", data[name_off + 2 : name_off + 6])
    except struct.error:
        return ""
    candidates: list[tuple[int, str]] = []
    for idx in range(count):
        rec = name_off + 6 + idx * 12
        if rec + 12 > name_off + name_len:
            break
        pid, _eid, lid, nid, length, offset = struct.unpack(">HHHHHH", data[rec : rec + 12])
        if nid not in (1, 16) or length <= 0:
            continue
        start = name_off + str_off + offset
        end = start + length
        if start < name_off or end > name_off + name_len:
            continue
        raw = data[start:end]
        try:
            text = raw.decode("utf-16-be") if pid in (0, 3) else raw.decode("latin-1")
        except Exception:
            continue
        cleaned = sanitize_colabone_font_family(text, fallback="")
        if not cleaned:
            continue
        # Prioritize Windows English typographic family (16), then legacy family (1).
        priority = 0
        if nid == 16 and pid == 3 and lid == 1033:
            priority = 100
        elif nid == 1 and pid == 3 and lid == 1033:
            priority = 90
        elif nid == 16 and pid in (0, 3):
            priority = 80
        elif nid == 1 and pid in (0, 3):
            priority = 70
        elif nid == 16:
            priority = 60
        else:
            priority = 50
        candidates.append((priority, cleaned))
    if not candidates:
        return ""
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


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


def _download_verified_bytes(task: Any, url: str, expected_size: int, expected_sha256: str, dst: Path) -> None:
    tmp = dst.with_name(f".{dst.name}.tmp")
    hasher = hashlib.sha256()
    total = 0
    try:
        with requests.get(url, stream=True, timeout=(15, 120), headers={"User-Agent": "ColabOne/1.0"}) as resp:
            resp.raise_for_status()
            if not str(resp.url).startswith("https://"):
                raise RuntimeError(f"字体下载地址不安全（{dst.name}）")
            with tmp.open("wb") as out:
                for chunk in resp.iter_content(chunk_size=512 * 1024):
                    if task is not None and hasattr(task, "check"):
                        task.check()
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > expected_size + 1024:
                        raise RuntimeError("字体文件体积超出预期校验值")
                    hasher.update(chunk)
                    out.write(chunk)
        digest = hasher.hexdigest()
        if total != expected_size or digest != expected_sha256:
            raise RuntimeError(f"字体文件 SHA-256 校验失败（{dst.name}）")
        tmp.replace(dst)
    finally:
        tmp.unlink(missing_ok=True)


def colabone_ensure_builtin_font(task: Any, font_id: str, fonts_cache_dir: Path) -> tuple[str, Path]:
    """Download (if needed) and verify one pinned open-source subtitle font."""
    entry = COLABONE_SUBTITLE_FONTS.get(font_id) or COLABONE_SUBTITLE_FONTS["noto_sans_cjk"]
    if fonts_cache_dir.is_symlink():
        raise RuntimeError("字幕字体缓存目录不合法")
    fonts_cache_dir.mkdir(parents=True, exist_ok=True)
    target = fonts_cache_dir / entry["filename"]
    if target.is_symlink():
        raise RuntimeError("字幕字体文件不能是符号链接")
    if target.is_file():
        sz, digest = _sha256_file(target)
        if sz == entry["size"] and digest == entry["sha256"]:
            return entry["family"], target

    if task is not None and hasattr(task, "note"):
        task.note(f"正在准备开源字幕字体：{entry['label']}（{entry['license']}）")

    member = entry.get("archive_member")
    if member:
        with tempfile.TemporaryDirectory(dir=fonts_cache_dir) as tmpdir:
            archive_path = Path(tmpdir) / "font_archive.zip"
            _download_verified_bytes(
                task,
                entry["url"],
                int(entry["archive_size"]),
                str(entry["archive_sha256"]),
                archive_path,
            )
            with zipfile.ZipFile(archive_path) as zf:
                raw = zf.read(member)
            if len(raw) != entry["size"] or hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                raise RuntimeError(f"压缩包内字体校验失败（{entry['filename']}）")
            if not is_valid_colabone_font_bytes(raw, target.suffix.lstrip(".")):
                raise RuntimeError(f"字体文件头无效（{entry['filename']}）")
            tmp_font = target.with_name(f".{target.name}.tmp")
            try:
                tmp_font.write_bytes(raw)
                tmp_font.replace(target)
            finally:
                tmp_font.unlink(missing_ok=True)
    else:
        _download_verified_bytes(task, entry["url"], int(entry["size"]), str(entry["sha256"]), target)
        with target.open("rb") as fh:
            head = fh.read(4096)
        if not is_valid_colabone_font_bytes(head, target.suffix.lstrip(".")):
            target.unlink(missing_ok=True)
            raise RuntimeError(f"下载字体格式校验失败（{entry['filename']}）")
    return entry["family"], target


def colabone_stage_subtitle_font(
    task: Any,
    style: ColabOneDramaSubtitleStyle,
    fonts_cache_dir: Path,
    work_dir: Path,
    *,
    custom_font_path: Path | None = None,
) -> tuple[str, Path]:
    """Prepare an isolated fontsdir containing the active builtin or custom font."""
    fonts_dir = work_dir / "fonts"
    if fonts_dir.is_symlink():
        raise RuntimeError("任务字体目录不合法")
    fonts_dir.mkdir(parents=True, exist_ok=True)

    if style.font_id == "custom" and custom_font_path is not None:
        if custom_font_path.is_symlink() or not custom_font_path.is_file():
            raise ValueError("自定义字幕字体文件不存在")
        ext = custom_font_path.suffix.lstrip(".").lower()
        raw = custom_font_path.read_bytes()
        if not is_valid_colabone_font_bytes(raw, ext):
            raise ValueError("自定义字体文件格式无效，仅支持标准 TTF 或 OTF 字体")
        staged = fonts_dir / f"custom_font.{ext}"
        staged.write_bytes(raw)
        extracted = colabone_extract_font_family_name(raw)
        family = sanitize_colabone_font_family(
            extracted or style.custom_font_name,
            fallback="Noto Sans CJK SC",
        )
        return family, fonts_dir

    family, cached_path = colabone_ensure_builtin_font(task, style.font_id, fonts_cache_dir)
    staged = fonts_dir / cached_path.name
    if not staged.exists():
        shutil.copyfile(cached_path, staged)
    return family, fonts_dir


def _hex_to_ass_color(hex_color: str, alpha: int = 0) -> str:
    """Convert #RRGGBB + ASS alpha (0=opaque, 255=transparent) into &HAABBGGRR."""
    raw = str(hex_color or "#FFFFFF").strip().lstrip("#")
    if len(raw) != 6 or not all(c in "0123456789abcdefABCDEF" for c in raw):
        raw = "FFFFFF"
    r, g, b = raw[0:2].upper(), raw[2:4].upper(), raw[4:6].upper()
    a = max(0, min(255, int(alpha)))
    return f"&H{a:02X}{b}{g}{r}"


def _format_srt_ms(ms: int) -> str:
    total = max(0, int(ms))
    millis = total % 1000
    total_s = total // 1000
    sec = total_s % 60
    total_m = total_s // 60
    mins = total_m % 60
    hrs = total_m // 60
    return f"{hrs:02d}:{mins:02d}:{sec:02d},{millis:03d}"


def _format_ass_ms(ms: int) -> str:
    total_cs = max(0, int(round(int(ms) / 10.0)))
    cs = total_cs % 100
    total_s = total_cs // 100
    sec = total_s % 60
    total_m = total_s // 60
    mins = total_m % 60
    hrs = total_m // 60
    return f"{hrs}:{mins:02d}:{sec:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return (
        str(text or "")
        .replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", r"\N")
    )


def colabone_drama_subtitle_text(text: str) -> str:
    """Filter only display text. Keep the original dialogue for speech and alignment."""
    lines = []
    for line in text.splitlines():
        clean = "".join(
            ch for ch in line
            if ch in ",，" or ch.isspace()
            or (unicodedata.category(ch)[0] in "LNM" and ch not in "\ufe0e\ufe0f")
        )
        clean = " ".join(clean.split()).strip(" ,，")
        clean = re.sub(r" *([,，])(?: *[,，])*", r"\1", clean)
        if clean:
            lines.append(clean)
    return "\n".join(lines)


def _subtitle_words(
    text: str, words: list[ColabOneDramaSubtitleWord]
) -> list[ColabOneDramaSubtitleWord]:
    """Project clean display text back onto the original spoken word timings."""
    if not words:
        return []
    # Aligner and manual timelines may attach a comma to either word, omit it,
    # or assign a punctuation-only token. Use the cue as the source of truth.
    spans = [m.start() for m in re.finditer(r"[^\s,，]", text)]
    spans.append(len(text))
    letters = re.sub(r"[\s,，]", "", text)
    cleaned = []
    cursor = 0
    for word in words:
        spoken = re.sub(r"[\s,，]", "", colabone_drama_subtitle_text(word.text))
        if not spoken:
            continue
        if not letters.startswith(spoken, cursor):
            # A stale word sequence must not override a more recent cue edit.
            return []
        end = cursor + len(spoken)
        part = text[spans[cursor]:spans[end]]
        if len(part) > 80:
            return []  # Keep the timeline valid for re-import.
        cleaned.append(word.model_copy(update={"text": part}))
        cursor = end
    return cleaned if cursor == len(letters) else []


def colabone_drama_subtitle_cues(cues: list[ColabOneDramaSubtitleCue]) -> list[ColabOneDramaSubtitleCue]:
    """Prepare display-only copies for captions, highlighting and ASS timeline metadata."""
    cleaned = []
    for cue in cues:
        text = colabone_drama_subtitle_text(cue.text)
        if text and cue.end_ms > cue.start_ms:
            words = _subtitle_words(text, cue.words)
            cleaned.append(cue.model_copy(update={"text": text, "words": words}))
    return cleaned


def colabone_build_drama_srt(cues: list[ColabOneDramaSubtitleCue]) -> str:
    """Render structured cues into a UTF-8 SubRip (.srt) subtitle script."""
    blocks: list[str] = []
    idx = 0
    for cue in cues:
        body = colabone_drama_subtitle_text(cue.text)
        if not body or cue.end_ms <= cue.start_ms:
            continue
        idx += 1
        blocks.append(
            f"{idx}\n{_format_srt_ms(cue.start_ms)} --> {_format_srt_ms(cue.end_ms)}\n{body}"
        )
    return ("\n\n".join(blocks) + "\n") if blocks else ""


def _wrap_subtitle_line(line: str, limit: int) -> list[str]:
    """Match the preview's balance and preference for comma or word breaks."""
    # Fixed units avoid disagreements near a break (ASCII has 0.55 CJK widths).
    weights = [11 if ch.isascii() else 20 for ch in line]
    budget = limit * 20
    remaining = sum(weights)
    start = 0
    rows = []
    while remaining > budget:
        count = (remaining + budget - 1) // budget
        best, cut, left = float("inf"), start + 1, 0
        for i in range(start, len(line) - 1):
            left += weights[i]
            if left > budget:
                break
            separator = line[i + 1] in " ,，"
            right = remaining - left - (weights[i + 1] if separator else 0)
            natural = separator and min(left, right) >= 60
            tier = 2 if right > (count - 1) * budget else 0 if natural else 1
            score = tier * budget + abs(left - remaining / count)
            if score < best:
                best, cut = score, i + 1
        rows.append(line[start:cut])
        while cut < len(line) and line[cut] in " ,，":
            cut += 1
        remaining -= sum(weights[start:cut])
        start = cut
    rows.append(line[start:])
    return rows


def _portrait_subtitle_cue(
    cue: ColabOneDramaSubtitleCue, style: ColabOneDramaSubtitleStyle,
) -> ColabOneDramaSubtitleCue:
    # Leave the editable timeline intact so resizing can reflow a previously exported cue.
    fit = int(950 / (style.font_size + style.letter_spacing))
    limit = max(4, min(style.max_chars_per_line, fit))
    rows = [row for line in cue.text.split("\n") for row in _wrap_subtitle_line(line, limit)]
    text = colabone_drama_subtitle_text("\n".join(rows))
    if text == cue.text:
        return cue
    return cue.model_copy(update={"text": text, "words": _subtitle_words(text, cue.words)})


def _render_cue_ass_text(cue: ColabOneDramaSubtitleCue, style: ColabOneDramaSubtitleStyle) -> str:
    words = cue.words
    primary_ass = _hex_to_ass_color(style.primary_color, 0)
    highlight_ass = _hex_to_ass_color(style.highlight_color, 0)
    mode = style.highlight_mode

    if not words:
        return _escape_ass_text(cue.text)

    if mode == "karaoke_fill":
        parts: list[str] = []
        cursor_cs = int(round(cue.start_ms / 10.0))
        for word in words:
            word_start_cs = int(round(word.start_ms / 10.0))
            word_end_cs = int(round(word.end_ms / 10.0))
            gap_cs = max(0, word_start_cs - cursor_cs)
            if gap_cs > 0:
                parts.append(f"{{\\k{gap_cs}}}")
                cursor_cs += gap_cs
            dur_cs = max(1, word_end_cs - cursor_cs)
            esc = _escape_ass_text(word.text)
            if word.emphasis:
                parts.append(f"{{\\kf{dur_cs}\\fscx108\\fscy108}}{esc}{{\\fscx100\\fscy100}}")
            else:
                parts.append(f"{{\\kf{dur_cs}}}{esc}")
            cursor_cs += dur_cs
        return "".join(parts)

    if mode == "karaoke_pop":
        parts = []
        for word in words:
            rel_start = max(0, word.start_ms - cue.start_ms)
            rel_end = max(rel_start + 40, word.end_ms - cue.start_ms)
            esc = _escape_ass_text(word.text)
            base_c = highlight_ass if word.emphasis else primary_ass
            # Reset style (\r) before each word so prior \t scale/color overrides never bleed forward.
            parts.append(
                f"{{\\r\\1c{base_c}"
                f"\\t({rel_start},{rel_start + 1},\\1c{highlight_ass}\\fscx110\\fscy110)"
                f"\\t({rel_end},{rel_end + 40},\\1c{base_c}\\fscx100\\fscy100)}}"
                f"{esc}"
            )
        return "".join(parts)

    # "keyword" or "none": highlight words explicitly marked emphasis=True.
    if any(w.emphasis for w in words):
        parts = []
        for word in words:
            esc = _escape_ass_text(word.text)
            if word.emphasis:
                parts.append(f"{{\\1c{highlight_ass}\\fscx106\\fscy106}}{esc}{{\\1c{primary_ass}\\fscx100\\fscy100}}")
            else:
                parts.append(esc)
        return "".join(parts)

    return _escape_ass_text(cue.text)


def colabone_build_drama_ass(
    cues: list[ColabOneDramaSubtitleCue],
    style: ColabOneDramaSubtitleStyle,
    *,
    width: int,
    height: int,
    font_family: str,
    alignment_source: str = "qwen3_forced_aligner",
    project_id: str = "",
) -> str:
    """Compile cues and custom style into a broadcast ASS script with embedded round-trip metadata."""
    w = max(16, int(width))
    h = max(16, int(height))
    scale = min(w, h) / 1080.0
    # ASS font sizes use the font's vertical metric span, whereas the preview uses CSS em.
    # Noto Sans CJK SC has a 1160-unit ascent and 288-unit descent at 1000 units/em.
    font_ratio = 1.448 if w < h and style.font_id == "noto_sans_cjk" else 1.0
    font_px = max(14, int(round(style.font_size * font_ratio * scale)))
    spacing = round(style.letter_spacing * scale, 2)
    margin_lr = max(24, int(round(w * (0.06 if w < h else 0.055))))
    margin_v = max(12, int(round(h * (style.margin_v_pct / 100.0))))
    safe_family = sanitize_colabone_font_family(font_family)

    # In ASS karaoke (\kf), SecondaryColour is the pre-fill color and PrimaryColour is the swept active color.
    if style.highlight_mode == "karaoke_fill":
        primary_col = _hex_to_ass_color(style.highlight_color, 0)
        secondary_col = _hex_to_ass_color(style.primary_color, 0)
    else:
        primary_col = _hex_to_ass_color(style.primary_color, 0)
        secondary_col = _hex_to_ass_color(style.highlight_color, 0)

    if style.bg_enabled:
        bg_alpha = int(round((1.0 - style.bg_opacity) * 255.0))
        border_style = 3
        outline_col = _hex_to_ass_color(style.bg_color, bg_alpha)
        back_col = _hex_to_ass_color(style.bg_color, bg_alpha)
        outline_val = round(max(4.0, 10.0 * scale), 2)
        shadow_val = 0.0
    else:
        border_style = 1
        outline_col = _hex_to_ass_color(style.outline_color, 0)
        back_col = "&H80000000"
        outline_val = round(style.outline_width * scale, 2)
        shadow_val = round(style.shadow_depth * scale, 2)

    bold_flag = -1 if style.bold else 0
    italic_flag = -1 if style.italic else 0

    cues = colabone_drama_subtitle_cues(cues)
    timeline_meta = {
        "version": 1,
        "engine": COLABONE_SUBTITLE_ENGINE_VERSION,
        "project_id": project_id,
        "alignment_source": alignment_source,
        "style": style.model_dump(mode="json"),
        "cues": [cue.model_dump(mode="json") for cue in cues],
    }
    meta_json = json.dumps(timeline_meta, ensure_ascii=False, separators=(",", ":"))

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {w}",
        f"PlayResY: {h}",
        "WrapStyle: 1",
        "ScaledBorderAndShadow: yes",
        f"{COLABONE_ASS_TIMELINE_PREFIX}{meta_json}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: ColabOneDrama,{safe_family},{font_px},{primary_col},{secondary_col},{outline_col},{back_col},{bold_flag},{italic_flag},0,0,100,100,{spacing},0,{border_style},{outline_val},{shadow_val},2,{margin_lr},{margin_lr},{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    for cue in cues:
        start_s = _format_ass_ms(cue.start_ms)
        end_s = _format_ass_ms(cue.end_ms)
        speaker = sanitize_colabone_font_family(cue.speaker, fallback="")
        display = _portrait_subtitle_cue(cue, style) if w < h else cue
        body = _render_cue_ass_text(display, style)
        lines.append(f"Dialogue: 0,{start_s},{end_s},ColabOneDrama,{speaker},0,0,0,,{body}")

    return "\n".join(lines) + "\n"


def colabone_parse_drama_ass_timeline(ass_text: str) -> dict[str, Any] | None:
    """Extract embedded ColabOne timeline metadata from an ASS script if present."""
    for line in str(ass_text or "").splitlines():
        if line.startswith(COLABONE_ASS_TIMELINE_PREFIX):
            raw = line[len(COLABONE_ASS_TIMELINE_PREFIX) :].strip()
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict) and isinstance(parsed.get("cues"), list):
                    cues = [ColabOneDramaSubtitleCue.model_validate(c) for c in parsed["cues"]]
                    parsed["cues"] = [c.model_dump(mode="json") for c in colabone_drama_subtitle_cues(cues)]
                    return parsed
            except Exception:
                return None
    return None


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """Two-level escape for unquoted FFmpeg filtergraph named option values (av_opt then graphparser)."""
    # Normalize Windows separators first; FFmpeg accepts '/' on both Windows and POSIX.
    s = str(path).replace("\\", "/")
    # Level 2 (av_opt_set_from_string / av_get_token with ':' and '='):
    s = (
        s.replace("\\", r"\\")
        .replace(":", r"\:")
        .replace("'", r"\'")
        .replace("=", r"\=")
    )
    # Level 1 (avfilter_graph_parse2 / av_get_token with ',', ';', '[', ']'):
    s = (
        s.replace("\\", r"\\")
        .replace("'", r"\'")
        .replace(",", r"\,")
        .replace(";", r"\;")
        .replace("[", r"\[")
        .replace("]", r"\]")
    )
    return s


def build_colabone_ass_burn_vf(ass_path: Path, fonts_dir: Path | None = None) -> str:
    """Build a properly escaped FFmpeg `ass` video filter expression with explicit named keys."""
    esc_ass = _escape_ffmpeg_filter_path(ass_path)
    if fonts_dir is not None:
        esc_fonts = _escape_ffmpeg_filter_path(fonts_dir)
        return f"ass=filename={esc_ass}:fontsdir={esc_fonts}"
    return f"ass=filename={esc_ass}"


def _probe_nvenc(ffmpeg: str) -> bool:
    try:
        res = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
            check=False,
        )
        return "h264_nvenc" in (res.stdout or "")
    except Exception:
        return False


def colabone_burn_drama_subtitles(
    task: Any,
    ffmpeg: str,
    src_mp4: Path,
    ass_path: Path,
    fonts_dir: Path,
    dst_mp4: Path,
    *,
    crf: int = 16,
    use_nvenc: bool | None = None,
) -> None:
    """Burn an ASS script into an MP4 video stream with explicit fontsdir and lossless audio copy."""
    vf = build_colabone_ass_burn_vf(ass_path, fonts_dir)

    nvenc = _probe_nvenc(ffmpeg) if use_nvenc is None else bool(use_nvenc)
    if nvenc:
        v_args = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", str(crf), "-b:v", "0"]
    else:
        v_args = ["-c:v", "libx264", "-preset", "fast", "-crf", str(crf)]

    cmd = [
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(src_mp4),
        "-vf", vf,
        "-pix_fmt", "yuv420p",
        *v_args,
        "-c:a", "copy",
        "-movflags", "+faststart",
        str(dst_mp4),
    ]
    try:
        _run_ffmpeg_command(cmd, task, dst_mp4.with_suffix(".sub.log"))
    except Exception:
        if not nvenc:
            raise
        # Graceful fallback to software libx264 when NVENC driver/session is unavailable.
        fallback_cmd = [
            ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(src_mp4),
            "-vf", vf,
            "-pix_fmt", "yuv420p",
            "-c:v", "libx264", "-preset", "fast", "-crf", str(crf),
            "-c:a", "copy",
            "-movflags", "+faststart",
            str(dst_mp4),
        ]
        _run_ffmpeg_command(fallback_cmd, task, dst_mp4.with_suffix(".sub.log"))
