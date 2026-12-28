import type {
  ColabOneDramaSubtitleCue,
  ColabOneDramaSubtitleStyle,
  ColabOneDramaSubtitleWord,
} from "./colabOneDramaSubtitles";

// Display text only. Dialogue, speech timing and the script keep their punctuation.
export function colabOneDramaSubtitleText(text = ""): string {
  return text
    .split(/\r\n?|[\n\v\f\x1c-\x1e\x85\u2028\u2029]/)
    .map((line) =>
      line
        .replace(/[^\p{L}\p{N}\p{M}\s,，]|[\ufe0e\ufe0f\ufeff]/gu, "")
        .replace(/\s+/g, " ")
        .replace(/^[ ,，]+|[ ,，]+$/g, "")
        .replace(/ *([,，])(?: *[,，])*/g, "$1"),
    )
    .filter(Boolean)
    .join("\n");
}

// A CJK glyph costs 20 units and an ASCII glyph 11, matching the aligner's
// weights without rounding near a break. Keep explicit editorial line breaks.
function wrapLine(line: string, limit: number): string[] {
  const chars = Array.from(line);
  const weights = chars.map((ch) => ch.charCodeAt(0) < 128 ? 11 : 20);
  const budget = limit * 20;
  const rows: string[] = [];
  let remaining = weights.reduce((n, weight) => n + weight, 0);
  let start = 0;
  while (remaining > budget) {
    const count = Math.ceil(remaining / budget);
    let best = Infinity, cut = start + 1, left = 0;
    for (let i = start; i < chars.length - 1; i++) {
      left += weights[i];
      if (left > budget) break;
      const separator = /[ ,，]/.test(chars[i + 1]);
      const right = remaining - left - (separator ? weights[i + 1] : 0);
      const natural = separator && Math.min(left, right) >= 60;
      const tier = right > (count - 1) * budget ? 2 : natural ? 0 : 1;
      const score = tier * budget + Math.abs(left - remaining / count);
      if (score < best) {
        best = score;
        cut = i + 1;
      }
    }
    rows.push(chars.slice(start, cut).join(""));
    while (cut < chars.length && /[ ,，]/.test(chars[cut])) cut++;
    while (start < cut) remaining -= weights[start++];
  }
  rows.push(chars.slice(start).join(""));
  return rows;
}

// Wrap a display copy only. Reapplying a different size must reflow the
// original text and retain every aligned timestamp in the project.
export function colabOneLayoutDramaCue(
  cue: ColabOneDramaSubtitleCue,
  style: ColabOneDramaSubtitleStyle,
  format: "9:16" | "16:9",
): ColabOneDramaSubtitleCue {
  if (format !== "9:16") return cue;
  const fit = Math.floor(950 / (style.fontSize + style.letterSpacing));
  const limit = Math.max(4, Math.min(style.maxCharsPerLine, fit));
  const lines = cue.text.split("\n").flatMap((line) => wrapLine(line, limit));
  const text = colabOneDramaSubtitleText(lines.join("\n"));
  if (text === cue.text) return cue;
  return { ...cue, text, words: alignedWords(text, cue.words) };
}

// Project the cleaned line onto the aligned words. A standalone comma has
// no spoken duration. Attach it to the previous word without moving the next.
function alignedWords(text: string, words: ColabOneDramaSubtitleWord[]) {
  if (!words?.length || !text) return [];
  const result: ColabOneDramaSubtitleWord[] = [];
  let offset = 0;
  for (const word of words) {
    const start = offset;
    for (const ch of word.text) {
      if (!/[\p{L}\p{N}\p{M}]/u.test(ch) || /[\ufe0e\ufe0f]/.test(ch)) continue;
      // Stale word text must never replace a manually corrected subtitle.
      if (!text.startsWith(ch, offset)) return [];
      offset += ch.length;
      while (offset < text.length && /[ ,，\n]/.test(text[offset])) offset++;
    }
    if (offset - start > 80) return []; // Keep the timeline importable.
    if (offset > start) result.push({ ...word, text: text.slice(start, offset) });
  }
  return offset === text.length ? result : [];
}

export function colabOneCleanDramaCues(
  cues: ColabOneDramaSubtitleCue[],
): ColabOneDramaSubtitleCue[] {
  return cues.flatMap((cue) => {
    const text = colabOneDramaSubtitleText(cue.text);
    if (!text || cue.endMs <= cue.startMs) return [];
    return [{ ...cue, text, words: alignedWords(text, cue.words) }];
  });
}
