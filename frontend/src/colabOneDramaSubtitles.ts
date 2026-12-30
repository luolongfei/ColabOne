import {
  colabOneDramaId,
  type ColabOneDramaPlan,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import {
  colabOneCleanDramaCues,
  colabOneDramaSubtitleText,
  colabOneLayoutDramaCue,
} from "./colabOneDramaSubtitleText";

import { colabOneDramaIsDialogue, colabOneDramaSpeaker } from "./colabOneDramaSpeech";
export { colabOneCleanDramaCues, colabOneDramaSubtitleText };

// The bundled SC Bold font's winAscent + winDescent total 1448 per 1000
// units/em. libass uses that height for Fontsize, whereas CSS uses the em.
export function colabOneDramaSubtitleHeight(
  style: ColabOneDramaSubtitleStyle,
  format: "9:16" | "16:9",
) {
  return format === "9:16" && style.fontId === "noto_sans_cjk" ? 1.448 : 1;
}

export type ColabOneDramaSubtitleFontId =
  | "noto_sans_cjk"
  | "noto_serif_cjk"
  | "smiley_sans"
  | "lxgw_wenkai"
  | "zcool_kuaile"
  | "custom";

export type ColabOneDramaSubtitlePresetId =
  | "cinema"
  | "vertical_viral"
  | "karaoke_pop"
  | "capsule"
  | "custom";

export type ColabOneDramaSubtitleHighlightMode =
  | "none"
  | "karaoke_fill"
  | "karaoke_pop"
  | "keyword";

export interface ColabOneDramaSubtitleFontMeta {
  id: Exclude<ColabOneDramaSubtitleFontId, "custom">;
  label: string;
  family: string;
  cssStack: string;
  license: string;
  tag: string;
}

export const COLABONE_DRAMA_SUBTITLE_FONTS: readonly ColabOneDramaSubtitleFontMeta[] =
  [
    {
      id: "noto_sans_cjk",
      label: "思源黑体",
      family: "Noto Sans CJK SC",
      cssStack:
        '"Noto Sans CJK SC", "Source Han Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif',
      license: "SIL OFL 1.1",
      tag: "通用清晰",
    },
    {
      id: "noto_serif_cjk",
      label: "思源宋体",
      family: "Noto Serif CJK SC",
      cssStack:
        '"Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", "SimSun", serif',
      license: "SIL OFL 1.1",
      tag: "文艺古风",
    },
    {
      id: "smiley_sans",
      label: "得意黑",
      family: "Smiley Sans Oblique",
      cssStack:
        '"Smiley Sans Oblique", "Smiley Sans", "Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", sans-serif',
      license: "SIL OFL 1.1",
      tag: "竖屏爆款",
    },
    {
      id: "lxgw_wenkai",
      label: "霞鹜文楷",
      family: "LXGW WenKai",
      cssStack:
        '"LXGW WenKai", "Kaiti SC", "KaiTi", "Noto Serif CJK SC", serif',
      license: "SIL OFL 1.1",
      tag: "温润叙事",
    },
    {
      id: "zcool_kuaile",
      label: "站酷快乐体",
      family: "ZCOOL KuaiLe",
      cssStack:
        '"ZCOOL KuaiLe", "YouYuan", "PingFang SC", "Microsoft YaHei", sans-serif',
      license: "SIL OFL 1.1",
      tag: "轻喜活泼",
    },
  ];

export interface ColabOneDramaSubtitleStyle {
  preset: ColabOneDramaSubtitlePresetId;
  fontId: ColabOneDramaSubtitleFontId;
  customFontKey?: string;
  customFontName?: string;
  fontSize: number;
  bold: boolean;
  italic: boolean;
  letterSpacing: number;
  primaryColor: string;
  highlightColor: string;
  outlineColor: string;
  outlineWidth: number;
  shadowDepth: number;
  bgEnabled: boolean;
  bgColor: string;
  bgOpacity: number;
  marginVPct: number;
  maxCharsPerLine: number;
  highlightMode: ColabOneDramaSubtitleHighlightMode;
}

export interface ColabOneDramaCardStyle {
  followSubtitle: boolean;
  bgColor: string;
  textColor: string;
  fontId: ColabOneDramaSubtitleFontId;
  customFontKey?: string;
  customFontName?: string;
  fontScale: number;
  outlineColor: string;
  outlineWidth: number;
  align: "center" | "lower";
}

export interface ColabOneDramaSubtitleWord {
  text: string;
  startMs: number;
  endMs: number;
  emphasis?: boolean;
}

export interface ColabOneDramaSubtitleCue {
  id: string;
  shotId: string;
  speaker: string;
  text: string;
  startMs: number;
  endMs: number;
  language: "zh" | "en" | "ja";
  words: ColabOneDramaSubtitleWord[];
}

export interface ColabOneDramaSubtitleConfig {
  mode: "auto" | "off";
  burnInDraft: boolean;
  burnInFinal: boolean;
  exportCleanMaster: boolean;
  style: ColabOneDramaSubtitleStyle;
  cues?: ColabOneDramaSubtitleCue[];
  cuesEdited?: boolean;
  cuesSignature?: string;
  alignmentSource?: string;
  syncedTaskId?: string;
}

export function colabOneDramaSubtitlePlanSignature(
  plan: Pick<ColabOneDramaPlan, "shots">,
): string {
  return JSON.stringify(
    plan.shots.map((sh) => [
      sh.id,
      sh.kind,
      sh.seconds,
      sh.take,
      sh.lines
        .filter((l) => l.text.trim())
        .map((l) => [
          l.who,
          l.text.trim(),
          ...(colabOneDramaIsDialogue(l) ? [] : [l.delivery]),
        ]),
    ]),
  );
}

export interface ColabOneDramaSubtitlePresetDef {
  id: Exclude<ColabOneDramaSubtitlePresetId, "custom">;
  label: string;
  desc: string;
  build: (format: "9:16" | "16:9") => ColabOneDramaSubtitleStyle;
}

export const COLABONE_DRAMA_SUBTITLE_PRESETS: readonly ColabOneDramaSubtitlePresetDef[] =
  [
    {
      id: "cinema",
      label: "电影经典",
      desc: "素白细描边，克制耐看",
      build: (format) => ({
        preset: "cinema",
        fontId: "noto_sans_cjk",
        fontSize: format === "9:16" ? 76 : 52,
        bold: true,
        italic: false,
        letterSpacing: 1.5,
        primaryColor: "#FFFFFF",
        highlightColor: "#FFE047",
        outlineColor: "#111318",
        outlineWidth: 2.6,
        shadowDepth: 1.4,
        bgEnabled: false,
        bgColor: "#0B0D14",
        bgOpacity: 0.68,
        marginVPct: format === "9:16" ? 18 : 7,
        maxCharsPerLine: format === "9:16" ? 12 : 22,
        highlightMode: "none",
      }),
    },
    {
      id: "vertical_viral",
      label: "竖屏爆款",
      desc: "高对比大字粗边，自动安全区",
      build: (format) => ({
        preset: "vertical_viral",
        fontId: format === "9:16" ? "noto_sans_cjk" : "smiley_sans",
        fontSize: format === "9:16" ? 84 : 58,
        bold: true,
        italic: false,
        letterSpacing: 1.0,
        primaryColor: "#FFFFFF",
        highlightColor: "#FFE047",
        outlineColor: "#090B10",
        outlineWidth: format === "9:16" ? 4 : 4.8,
        shadowDepth: format === "9:16" ? 2 : 2.4,
        bgEnabled: false,
        bgColor: "#0B0D14",
        bgOpacity: 0.72,
        marginVPct: format === "9:16" ? 19 : 9,
        maxCharsPerLine: format === "9:16" ? 11 : 18,
        highlightMode: "keyword",
      }),
    },
    {
      id: "karaoke_pop",
      label: "卡拉 OK 高亮",
      desc: "随口型逐字变色弹跳",
      build: (format) => ({
        preset: "karaoke_pop",
        fontId: "noto_sans_cjk",
        fontSize: format === "9:16" ? 82 : 56,
        bold: true,
        italic: false,
        letterSpacing: 1.0,
        primaryColor: "#FFFFFF",
        highlightColor: "#FFE047",
        outlineColor: "#101218",
        outlineWidth: 4.2,
        shadowDepth: 2.0,
        bgEnabled: false,
        bgColor: "#0B0D14",
        bgOpacity: 0.7,
        marginVPct: format === "9:16" ? 20 : 8,
        maxCharsPerLine: format === "9:16" ? 11 : 18,
        highlightMode: "karaoke_pop",
      }),
    },
    {
      id: "capsule",
      label: "极简胶囊底条",
      desc: "半透明深色底框，浅背景也清晰",
      build: (format) => ({
        preset: "capsule",
        fontId: "noto_sans_cjk",
        fontSize: format === "9:16" ? 76 : 50,
        bold: true,
        italic: false,
        letterSpacing: 1.0,
        primaryColor: "#FFFFFF",
        highlightColor: "#7CE8FF",
        outlineColor: "#0B0D14",
        outlineWidth: 0,
        shadowDepth: 0,
        bgEnabled: true,
        bgColor: "#0B0D14",
        bgOpacity: 0.72,
        marginVPct: format === "9:16" ? 19 : 7,
        maxCharsPerLine: format === "9:16" ? 12 : 22,
        highlightMode: "none",
      }),
    },
  ];

export const COLABONE_MAX_CUSTOM_FONT_BYTES = 24 * 1024 * 1024;
export const COLABONE_ASS_TIMELINE_PREFIX = "; ColabOne-Timeline-v1: ";

export function colabOneDramaDefaultSubtitleStyle(
  format: "9:16" | "16:9",
  preset: Exclude<ColabOneDramaSubtitlePresetId, "custom"> = format === "9:16"
    ? "vertical_viral"
    : "cinema",
): ColabOneDramaSubtitleStyle {
  const found =
    COLABONE_DRAMA_SUBTITLE_PRESETS.find((p) => p.id === preset) ??
    COLABONE_DRAMA_SUBTITLE_PRESETS[0];
  return found.build(format);
}

export function colabOneDramaDefaultSubtitles(
  format: "9:16" | "16:9",
): ColabOneDramaSubtitleConfig {
  return {
    mode: "auto",
    burnInDraft: false,
    burnInFinal: true,
    exportCleanMaster: true,
    style: colabOneDramaDefaultSubtitleStyle(format),
  };
}

export function colabOneDramaDefaultCardStyle(): ColabOneDramaCardStyle {
  return {
    followSubtitle: true,
    bgColor: "#101116",
    textColor: "#FFFFFF",
    fontId: "noto_sans_cjk",
    fontScale: 1.0,
    outlineColor: "#000000",
    outlineWidth: 0,
    align: "center",
  };
}

export function colabOneDramaResolveCssFont(
  style: Pick<ColabOneDramaSubtitleStyle, "fontId" | "customFontName">,
): string {
  if (style.fontId === "custom" && style.customFontName) {
    const safe = style.customFontName.replace(/["\\]/g, "").trim();
    if (safe) {
      return `"${safe}", "Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", sans-serif`;
    }
  }
  const meta = COLABONE_DRAMA_SUBTITLE_FONTS.find((f) => f.id === style.fontId);
  return meta?.cssStack ?? COLABONE_DRAMA_SUBTITLE_FONTS[0].cssStack;
}

export function colabOneDramaResolveFontFamily(
  style: Pick<ColabOneDramaSubtitleStyle, "fontId" | "customFontName">,
): string {
  if (style.fontId === "custom" && style.customFontName) {
    return style.customFontName.replace(/[\r\n,{}\\]+/g, " ").trim() || "Noto Sans CJK SC";
  }
  const meta = COLABONE_DRAMA_SUBTITLE_FONTS.find((f) => f.id === style.fontId);
  return meta?.family ?? "Noto Sans CJK SC";
}

export function colabOneIsValidFontHeader(
  bytes: Uint8Array,
  ext: "ttf" | "otf",
): boolean {
  if (bytes.length < 12) return false;
  if (ext === "otf") {
    if (
      bytes[0] !== 0x4f ||
      bytes[1] !== 0x54 ||
      bytes[2] !== 0x54 ||
      bytes[3] !== 0x4f
    )
      return false;
  } else {
    const is00010000 =
      bytes[0] === 0x00 &&
      bytes[1] === 0x01 &&
      bytes[2] === 0x00 &&
      bytes[3] === 0x00;
    const isTrue =
      bytes[0] === 0x74 &&
      bytes[1] === 0x72 &&
      bytes[2] === 0x75 &&
      bytes[3] === 0x65;
    const isTyp1 =
      bytes[0] === 0x74 &&
      bytes[1] === 0x79 &&
      bytes[2] === 0x70 &&
      bytes[3] === 0x31;
    if (!is00010000 && !isTrue && !isTyp1) return false;
  }
  const numTables = (bytes[4] << 8) | bytes[5];
  return numTables >= 1 && numTables <= 128 && bytes.length >= 12 + numTables * 16;
}

export function colabOneExtractFontFamilyName(bytes: Uint8Array): string {
  if (bytes.length < 12) return "";
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const numTables = view.getUint16(4, false);
  if (numTables <= 0 || bytes.length < 12 + numTables * 16) return "";
  let nameOff = 0;
  let nameLen = 0;
  for (let i = 0; i < numTables; i += 1) {
    const pos = 12 + i * 16;
    if (
      bytes[pos] === 0x6e &&
      bytes[pos + 1] === 0x61 &&
      bytes[pos + 2] === 0x6d &&
      bytes[pos + 3] === 0x65
    ) {
      nameOff = view.getUint32(pos + 8, false);
      nameLen = view.getUint32(pos + 12, false);
      break;
    }
  }
  if (!nameOff || nameLen < 6 || nameOff + nameLen > bytes.length) return "";
  const count = view.getUint16(nameOff + 2, false);
  const strOff = view.getUint16(nameOff + 4, false);
  const candidates: Array<{ priority: number; text: string }> = [];
  for (let i = 0; i < count; i += 1) {
    const rec = nameOff + 6 + i * 12;
    if (rec + 12 > nameOff + nameLen) break;
    const pid = view.getUint16(rec, false);
    const lid = view.getUint16(rec + 4, false);
    const nid = view.getUint16(rec + 6, false);
    const len = view.getUint16(rec + 8, false);
    const off = view.getUint16(rec + 10, false);
    if ((nid !== 1 && nid !== 16) || len <= 0) continue;
    const start = nameOff + strOff + off;
    const end = start + len;
    if (start < nameOff || end > nameOff + nameLen) continue;
    const slice = bytes.subarray(start, end);
    let text = "";
    if (pid === 0 || pid === 3) {
      let chars = "";
      for (let j = 0; j + 1 < slice.length; j += 2) {
        chars += String.fromCharCode((slice[j] << 8) | slice[j + 1]);
      }
      text = chars;
    } else {
      text = Array.from(slice, (b) => String.fromCharCode(b)).join("");
    }
    const clean = text.replace(/[\r\n,{}\\\x00-\x1f\x7f]+/g, " ").trim().slice(0, 100);
    if (!clean) continue;
    let priority = 50;
    if (nid === 16 && pid === 3 && lid === 1033) priority = 100;
    else if (nid === 1 && pid === 3 && lid === 1033) priority = 90;
    else if (nid === 16 && (pid === 0 || pid === 3)) priority = 80;
    else if (nid === 1 && (pid === 0 || pid === 3)) priority = 70;
    else if (nid === 16) priority = 60;
    candidates.push({ priority, text: clean });
  }
  candidates.sort((a, b) => b.priority - a.priority);
  return candidates[0]?.text ?? "";
}

const MAX_REGISTERED_BROWSER_FONTS = 12;
const registeredBrowserFonts = new Map<
  string,
  { fingerprint: string; face: FontFace }
>();

function fingerprintFontDataUrl(dataUrl: string): string {
  const len = dataUrl.length;
  let h1 = 0x811c9dc5;
  const step = Math.max(1, Math.floor(len / 4096));
  for (let i = 0; i < len; i += step) {
    h1 ^= dataUrl.charCodeAt(i);
    h1 = Math.imul(h1, 0x01000193);
  }
  let h2 = 0x811c9dc5;
  const tailStart = Math.max(0, len - 512);
  for (let i = tailStart; i < len; i += 1) {
    h2 ^= dataUrl.charCodeAt(i);
    h2 = Math.imul(h2, 0x01000193);
  }
  return `${len}:${(h1 >>> 0).toString(16)}:${(h2 >>> 0).toString(16)}`;
}

export async function colabOneRegisterCustomFontFace(
  family: string,
  dataUrl: string,
): Promise<boolean> {
  if (typeof FontFace === "undefined" || typeof document === "undefined") {
    return true;
  }
  const safeFamily = family.replace(/["\\]/g, "").trim();
  if (!safeFamily || !dataUrl.startsWith("data:")) return false;
  const fingerprint = fingerprintFontDataUrl(dataUrl);
  const existing = registeredBrowserFonts.get(safeFamily);
  if (existing?.fingerprint === fingerprint) {
    registeredBrowserFonts.delete(safeFamily);
    registeredBrowserFonts.set(safeFamily, existing);
    return true;
  }
  try {
    const face = new FontFace(safeFamily, `url("${dataUrl}")`);
    await face.load();
    if (existing) {
      document.fonts.delete(existing.face);
      registeredBrowserFonts.delete(safeFamily);
    } else if (registeredBrowserFonts.size >= MAX_REGISTERED_BROWSER_FONTS) {
      const oldestKey = registeredBrowserFonts.keys().next().value;
      if (oldestKey !== undefined) {
        const oldest = registeredBrowserFonts.get(oldestKey);
        if (oldest) document.fonts.delete(oldest.face);
        registeredBrowserFonts.delete(oldestKey);
      }
    }
    document.fonts.add(face);
    registeredBrowserFonts.set(safeFamily, { fingerprint, face });
    return true;
  } catch {
    return false;
  }
}

export async function colabOneDramaReadFontFile(file: File): Promise<{
  id: string;
  url: string;
  family: string;
  ext: "ttf" | "otf";
  browserLoaded: boolean;
}> {
  const lower = file.name.trim().toLowerCase();
  const ext = lower.endsWith(".otf")
    ? "otf"
    : lower.endsWith(".ttf")
      ? "ttf"
      : null;
  if (!ext) throw new Error("仅支持上传 .ttf 或 .otf 字体文件。");
  if (file.size <= 0 || file.size > COLABONE_MAX_CUSTOM_FONT_BYTES) {
    throw new Error("字体文件大小需在 24 MB 以内。");
  }
  const buf = await file.arrayBuffer();
  const bytes = new Uint8Array(buf);
  if (!colabOneIsValidFontHeader(bytes, ext)) {
    throw new Error("字体文件格式无效，请选择标准 TTF 或 OTF 字体。");
  }
  const extracted = colabOneExtractFontFamilyName(bytes);
  const fallbackName = file.name.replace(/\.(ttf|otf)$/i, "").trim().slice(0, 80);
  const family = extracted || fallbackName || "CustomFont";
  const mime = ext === "otf" ? "font/otf" : "font/ttf";
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  const url = `data:${mime};base64,${btoa(binary)}`;
  const browserLoaded = await colabOneRegisterCustomFontFace(family, url);
  return { id: colabOneDramaId(), url, family, ext, browserLoaded };
}

export function colabOneDramaFontDataValid(url: unknown): url is string {
  return (
    typeof url === "string" &&
    url.length <= 34 * 1024 * 1024 &&
    /^data:(font\/(ttf|otf|sfnt)|application\/(x-font-ttf|x-font-opentype|font-sfnt|octet-stream));base64,[a-zA-Z0-9+/]+=*$/.test(
      url,
    )
  );
}

const TOKEN_RE =
  /(?:[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*|\S)\s*/gu;

function detectLanguage(text: string): "zh" | "en" | "ja" {
  if (/[ぁ-ヿ]/.test(text)) return "ja";
  if (/[a-z]/i.test(text) && !/[\u3400-\u9fff]/.test(text)) return "en";
  return "zh";
}

function tokenizeLine(text: string, lang: "zh" | "en" | "ja"): string[] {
  const clean = text.trim().replace(/\s+/g, " ");
  if (!clean) return [];
  if (lang === "en") {
    const parts = clean.split(" ");
    return parts.map((p, idx) => (idx === parts.length - 1 ? p : `${p} `));
  }
  return clean.match(TOKEN_RE) ?? [clean];
}

function visualWeight(token: string): number {
  let w = 0;
  for (const ch of token) w += ch.charCodeAt(0) < 128 ? 0.55 : 1.0;
  return Math.max(0.5, w);
}

export function colabOneDistributeWords(
  text: string,
  startMs: number,
  endMs: number,
  lang?: "zh" | "en" | "ja",
  prevWords?: ColabOneDramaSubtitleWord[],
): ColabOneDramaSubtitleWord[] {
  const language = lang ?? detectLanguage(text);
  const tokens = tokenizeLine(text, language);
  if (!tokens.length) return [];
  const sameLengthPrev =
    prevWords && prevWords.length === tokens.length ? prevWords : null;
  const emphasizedSet = new Set(
    (prevWords ?? []).filter((w) => w.emphasis).map((w) => w.text.trim()),
  );
  const weights = tokens.map(visualWeight);
  const totalW = weights.reduce((a, b) => a + b, 0) || 1;
  const cueStartMs = Math.max(0, Math.round(startMs));
  const cueEndMs = Math.max(cueStartMs + 20, Math.round(endMs));
  const span = cueEndMs - cueStartMs;
  let cursor = cueStartMs;
  let accW = 0;
  return tokens.map((tok, i) => {
    const isLast = i === tokens.length - 1;
    accW += weights[i];
    const wStart = Math.min(cueEndMs, cursor);
    const remaining = tokens.length - 1 - i;
    const targetEnd = isLast
      ? cueEndMs
      : cueStartMs + Math.round((span * accW) / totalW);
    const maxAllowedEnd =
      span >= tokens.length ? Math.max(wStart, cueEndMs - remaining) : cueEndMs;
    const minEnd =
      !isLast && span >= tokens.length ? Math.min(maxAllowedEnd, wStart + 1) : wStart;
    const wEnd = isLast
      ? cueEndMs
      : Math.max(minEnd, Math.min(maxAllowedEnd, targetEnd));
    const hasEmphasis = sameLengthPrev
      ? Boolean(sameLengthPrev[i]?.emphasis)
      : emphasizedSet.has(tok.trim());
    const item: ColabOneDramaSubtitleWord = {
      text: tok,
      startMs: wStart,
      endMs: wEnd,
      ...(hasEmphasis ? { emphasis: true } : {}),
    };
    cursor = item.endMs;
    return item;
  });
}

/** Generate clean local preview cues from script lines before or without forced alignment. */
export function colabOneEstimateDramaCues(
  plan: ColabOneDramaPlan,
  maxCharsPerLine?: number,
): ColabOneDramaSubtitleCue[] {
  const limit =
    maxCharsPerLine ??
    plan.subtitles?.style.maxCharsPerLine ??
    colabOneDramaDefaultSubtitleStyle(plan.format).maxCharsPerLine;
  const out: ColabOneDramaSubtitleCue[] = [];
  let offsetMs = 0;

  for (const shot of plan.shots) {
    const durMs = Math.max(500, shot.seconds * 1000);
    if (shot.kind !== "card" && shot.lines.some((l) => l.text.trim())) {
      const activeLines = shot.lines.filter((l) => l.text.trim());
      const margin = Math.min(140, Math.floor(durMs / 10));
      const usable = Math.max(200, durMs - margin * 2);
      const weights = activeLines.map((l) =>
        Math.max(1, visualWeight(l.text.trim())),
      );
      const totalW = weights.reduce((a, b) => a + b, 0) || 1;
      let cursor = offsetMs + margin;
      let shotCueIdx = 0;

      activeLines.forEach((line, li) => {
        const lang = detectLanguage(line.text);
        const lineSpan = Math.max(180, Math.round((usable * weights[li]) / totalW));
        const lineEnd = Math.min(offsetMs + durMs - 20, cursor + lineSpan);
        const allWords = colabOneDistributeWords(line.text, cursor, lineEnd, lang);
        const chunks: ColabOneDramaSubtitleWord[][] = [];
        let buf: ColabOneDramaSubtitleWord[] = [];
        let bufW = 0;
        for (const [index, w] of allWords.entries()) {
          const ww = visualWeight(w.text);
          if (buf.length && bufW + ww > limit) {
            chunks.push(buf);
            buf = [];
            bufW = 0;
          }
          buf.push(w);
          bufW += ww;
          const tail = w.text.trim().slice(-1);
          if (index < allWords.length - 1 && (
            "。！？!?；;".includes(tail) ||
            ("，、,:：".includes(tail) && bufW >= limit * 0.65)
          )) {
            chunks.push(buf);
            buf = [];
            bufW = 0;
          }
        }
        // Keep a tiny final fragment with its phrase. The portrait layout
        // will balance it over two rows instead of flashing a lone glyph.
        const prev = chunks.at(-1);
        if (prev && buf.length && visualWeight(colabOneDramaSubtitleText(
          buf.map((w) => w.text).join(""),
        )) <= 2.2 && visualWeight(prev.map((w) => w.text).join("")) <= limit * 1.15) {
          prev.push(...buf);
        } else if (buf.length) chunks.push(buf);

        for (const chunk of chunks) {
          shotCueIdx += 1;
          const text = chunk.map((w) => w.text).join("").trim();
          if (!text) continue;
          const cStart = chunk[0].startMs;
          const cEnd = Math.max(cStart + 80, chunk[chunk.length - 1].endMs);
          out.push({
            id: `${shot.id}_e${String(shotCueIdx).padStart(2, "0")}`,
            shotId: shot.id,
            speaker: colabOneDramaSpeaker(line, plan.roles),
            text,
            startMs: cStart,
            endMs: cEnd,
            language: lang,
            words: chunk,
          });
        }
        cursor = Math.min(offsetMs + durMs - 40, lineEnd + 80);
      });
    }
    offsetMs += durMs;
  }
  // Punctuation still informs segmentation and timing, then leaves the screen text.
  return colabOneCleanDramaCues(out);
}

export function colabOneFindActiveSubtitleCue(
  cues: ColabOneDramaSubtitleCue[],
  timeMs: number,
): {
  cue: ColabOneDramaSubtitleCue;
  activeWordIndex: number;
  wordProgress: number;
} | null {
  for (const cue of cues) {
    if (timeMs >= cue.startMs && timeMs <= cue.endMs) {
      let activeWordIndex = -1;
      let wordProgress = 0;
      for (let i = 0; i < cue.words.length; i += 1) {
        const w = cue.words[i];
        if (timeMs >= w.startMs && timeMs <= w.endMs) {
          activeWordIndex = i;
          const denom = Math.max(1, w.endMs - w.startMs);
          wordProgress = Math.max(0, Math.min(1, (timeMs - w.startMs) / denom));
          break;
        }
        if (timeMs > w.endMs) {
          activeWordIndex = i;
          wordProgress = 1;
        }
      }
      return { cue, activeWordIndex, wordProgress };
    }
  }
  return null;
}

export function colabOneUpdateSubtitleCueText(
  cues: ColabOneDramaSubtitleCue[],
  cueId: string,
  newText: string,
): ColabOneDramaSubtitleCue[] {
  return colabOneCleanDramaCues(cues).map((cue) => {
    if (cue.id !== cueId) return cue;
    const clean = colabOneDramaSubtitleText(newText);
    if (!clean || clean === cue.text) return cue;
    const lang = detectLanguage(clean);
    return {
      ...cue,
      text: clean,
      language: lang,
      words: colabOneDistributeWords(
        clean,
        cue.startMs,
        cue.endMs,
        lang,
        cue.words,
      ),
    };
  });
}

export function colabOneNudgeSubtitleCue(
  cues: ColabOneDramaSubtitleCue[],
  cueId: string,
  nextStartMs: number,
  nextEndMs: number,
  maxDurationMs = 3_600_000,
): ColabOneDramaSubtitleCue[] {
  const idx = cues.findIndex((cue) => cue.id === cueId);
  if (idx < 0) return cues;
  const target = cues[idx];
  const others = cues
    .filter((_, i) => i !== idx)
    .sort((a, b) => a.startMs - b.startMs || a.endMs - b.endMs);

  let s = Math.max(0, Math.min(maxDurationMs - 80, Math.round(nextStartMs)));
  let e = Math.max(s + 80, Math.min(maxDurationMs, Math.round(nextEndMs)));

  let insertIdx = others.findIndex((other) => other.startMs > s);
  if (insertIdx < 0) insertIdx = others.length;
  const prev = insertIdx > 0 ? others[insertIdx - 1] : undefined;
  const next = insertIdx < others.length ? others[insertIdx] : undefined;

  const minStart = prev ? Math.max(0, prev.endMs) : 0;
  const maxEnd = next ? Math.min(maxDurationMs, next.startMs) : maxDurationMs;

  if (maxEnd - minStart < 80) {
    // Target slot has less than 80ms clearance; keep non-overlapping bounds if possible,
    // otherwise reject the move cleanly without creating an overlap.
    if (maxEnd - minStart >= 20) {
      s = minStart;
      e = maxEnd;
    } else {
      return cues;
    }
  } else {
    s = Math.max(minStart, Math.min(maxEnd - 80, s));
    e = Math.max(s + 80, Math.min(maxEnd, e));
  }

  const oldStart = target.startMs;
  const oldEnd = target.endMs;
  const oldSpan = oldEnd - oldStart;
  const newSpan = e - s;
  let words: ColabOneDramaSubtitleWord[];
  if (target.words.length > 0 && oldSpan > 0) {
    const scale = newSpan / oldSpan;
    let prevWordEnd = s;
    words = target.words.map((w) => {
      const relS = Math.max(0, w.startMs - oldStart);
      const relE = Math.max(relS, w.endMs - oldStart);
      const ws = Math.max(prevWordEnd, Math.min(e, Math.round(s + relS * scale)));
      const we = Math.max(ws, Math.min(e, Math.round(s + relE * scale)));
      prevWordEnd = we;
      return { ...w, startMs: ws, endMs: we };
    });
  } else {
    words = colabOneDistributeWords(target.text, s, e, target.language, target.words);
  }

  const updated: ColabOneDramaSubtitleCue = {
    ...target,
    startMs: s,
    endMs: e,
    words,
  };
  return [
    ...others.slice(0, insertIdx),
    updated,
    ...others.slice(insertIdx),
  ];
}

export function colabOneSplitSubtitleCue(
  cues: ColabOneDramaSubtitleCue[],
  cueId: string,
): ColabOneDramaSubtitleCue[] {
  const idx = cues.findIndex((c) => c.id === cueId);
  if (idx < 0) return cues;
  const target = cues[idx];
  const words =
    target.words.length >= 2
      ? target.words
      : colabOneDistributeWords(
          target.text,
          target.startMs,
          target.endMs,
          target.language,
        );
  let leftText = "";
  let rightText = "";
  let leftWords: ColabOneDramaSubtitleWord[] = [];
  let rightWords: ColabOneDramaSubtitleWord[] = [];
  let rawMidMs = Math.round((target.startMs + target.endMs) / 2);
  if (words.length >= 2) {
    const splitAt = Math.max(1, Math.floor(words.length / 2));
    leftWords = words.slice(0, splitAt);
    rightWords = words.slice(splitAt);
    leftText = colabOneDramaSubtitleText(leftWords.map((w) => w.text).join(""));
    rightText = colabOneDramaSubtitleText(rightWords.map((w) => w.text).join(""));
    rawMidMs = rightWords[0].startMs;
  } else {
    const chars = [...colabOneDramaSubtitleText(target.text)];
    if (chars.length < 2) return cues;
    const splitAt = Math.max(1, Math.floor(chars.length / 2));
    leftText = colabOneDramaSubtitleText(chars.slice(0, splitAt).join(""));
    rightText = colabOneDramaSubtitleText(chars.slice(splitAt).join(""));
  }
  if (!leftText || !rightText) return cues;
  const midMs = Math.max(
    target.startMs + 80,
    Math.min(target.endMs - 80, rawMidMs),
  );
  const leftCue: ColabOneDramaSubtitleCue = {
    ...target,
    text: leftText,
    endMs: midMs,
    words: colabOneDistributeWords(
      leftText,
      target.startMs,
      midMs,
      target.language,
      leftWords,
    ),
  };
  const rightCue: ColabOneDramaSubtitleCue = {
    ...target,
    id: `${target.shotId || "cue"}_${colabOneDramaId().slice(0, 6)}`,
    text: rightText,
    startMs: midMs,
    words: colabOneDistributeWords(
      rightText,
      midMs,
      target.endMs,
      target.language,
      rightWords,
    ),
  };
  return colabOneCleanDramaCues([
    ...cues.slice(0, idx), leftCue, rightCue, ...cues.slice(idx + 1),
  ]);
}

export function colabOneMergeSubtitleCues(
  cues: ColabOneDramaSubtitleCue[],
  cueId: string,
): ColabOneDramaSubtitleCue[] {
  const idx = cues.findIndex((c) => c.id === cueId);
  if (idx < 0 || idx >= cues.length - 1) return cues;
  const a = cues[idx];
  const b = cues[idx + 1];
  const joiner = a.language === "en" && b.language === "en" ? " " : "";
  const mergedText = `${a.text.trim()}${joiner}${b.text.trim()}`;
  const merged: ColabOneDramaSubtitleCue = {
    ...a,
    text: mergedText,
    endMs: Math.max(a.endMs, b.endMs),
    words: [...a.words, ...b.words],
  };
  return colabOneCleanDramaCues([
    ...cues.slice(0, idx), merged, ...cues.slice(idx + 2),
  ]);
}

export function colabOneToggleWordEmphasis(
  cues: ColabOneDramaSubtitleCue[],
  cueId: string,
  wordIndex: number,
): ColabOneDramaSubtitleCue[] {
  return cues.map((cue) => {
    if (cue.id !== cueId) return cue;
    const words = cue.words.map((w, i) =>
      i === wordIndex ? { ...w, emphasis: !w.emphasis } : w,
    );
    return { ...cue, words };
  });
}

function formatSrtMs(ms: number): string {
  const total = Math.max(0, Math.round(ms));
  const millis = total % 1000;
  const totalS = Math.floor(total / 1000);
  const sec = totalS % 60;
  const totalM = Math.floor(totalS / 60);
  const min = totalM % 60;
  const hrs = Math.floor(totalM / 60);
  return `${String(hrs).padStart(2, "0")}:${String(min).padStart(2, "0")}:${String(sec).padStart(2, "0")},${String(millis).padStart(3, "0")}`;
}

function formatAssMs(ms: number): string {
  const totalCs = Math.max(0, Math.round(ms / 10));
  const cs = totalCs % 100;
  const totalS = Math.floor(totalCs / 100);
  const sec = totalS % 60;
  const totalM = Math.floor(totalS / 60);
  const min = totalM % 60;
  const hrs = Math.floor(totalM / 60);
  return `${hrs}:${String(min).padStart(2, "0")}:${String(sec).padStart(2, "0")}.${String(cs).padStart(2, "0")}`;
}

function hexToAssColor(hex: string, alpha = 0): string {
  const raw = (hex || "#FFFFFF").replace(/^#/, "").trim();
  const clean = /^[0-9a-fA-F]{6}$/.test(raw) ? raw.toUpperCase() : "FFFFFF";
  const a = Math.max(0, Math.min(255, Math.round(alpha)))
    .toString(16)
    .toUpperCase()
    .padStart(2, "0");
  return `&H${a}${clean.slice(4, 6)}${clean.slice(2, 4)}${clean.slice(0, 2)}`;
}

function escapeAssText(text: string): string {
  return String(text || "")
    .replace(/\\/g, "\\\\")
    .replace(/\{/g, "\\{")
    .replace(/\}/g, "\\}")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .replace(/\n/g, "\\N");
}

export function colabOneBuildDramaSRT(cues: ColabOneDramaSubtitleCue[]): string {
  const blocks: string[] = [];
  let n = 0;
  for (const cue of cues) {
    const clean = colabOneDramaSubtitleText(cue.text);
    if (!clean || cue.endMs <= cue.startMs) continue;
    n += 1;
    blocks.push(`${n}\n${formatSrtMs(cue.startMs)} --> ${formatSrtMs(cue.endMs)}\n${clean}`);
  }
  return blocks.length ? blocks.join("\n\n") + "\n" : "";
}

export function colabOneBuildDramaASS(
  cues: ColabOneDramaSubtitleCue[],
  style: ColabOneDramaSubtitleStyle,
  format: "9:16" | "16:9",
  meta?: { projectId?: string; alignmentSource?: string },
): string {
  const w = format === "9:16" ? 1080 : 1920;
  const h = format === "9:16" ? 1920 : 1080;
  const marginLR = Math.round(w * (w < h ? 0.06 : 0.055));
  const marginV = Math.round(h * (style.marginVPct / 100));
  const family = colabOneDramaResolveFontFamily(style);
  const fontSize = Math.round(style.fontSize * colabOneDramaSubtitleHeight(style, format));

  const primaryAss = hexToAssColor(style.primaryColor, 0);
  const highlightAss = hexToAssColor(style.highlightColor, 0);
  const stylePrimary =
    style.highlightMode === "karaoke_fill" ? highlightAss : primaryAss;
  const styleSecondary =
    style.highlightMode === "karaoke_fill" ? primaryAss : highlightAss;

  const borderStyle = style.bgEnabled ? 3 : 1;
  const bgAlpha = Math.round((1 - style.bgOpacity) * 255);
  const outlineCol = style.bgEnabled
    ? hexToAssColor(style.bgColor, bgAlpha)
    : hexToAssColor(style.outlineColor, 0);
  const backCol = style.bgEnabled
    ? hexToAssColor(style.bgColor, bgAlpha)
    : "&H80000000";
  const outlineVal = style.bgEnabled ? 10 : style.outlineWidth;
  const shadowVal = style.bgEnabled ? 0 : style.shadowDepth;

  const displayCues = colabOneCleanDramaCues(cues);
  const embedMeta = {
    version: 1,
    project_id: meta?.projectId ?? "",
    alignment_source: meta?.alignmentSource ?? "manual",
    style: colabOneDramaSubtitleStyleToWire(style),
    cues: displayCues.map(colabOneDramaSubtitleCueToWire),
  };

  const lines = [
    "[Script Info]",
    "ScriptType: v4.00+",
    `PlayResX: ${w}`,
    `PlayResY: ${h}`,
    "WrapStyle: 1",
    "ScaledBorderAndShadow: yes",
    `${COLABONE_ASS_TIMELINE_PREFIX}${JSON.stringify(embedMeta)}`,
    "",
    "[V4+ Styles]",
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
    `Style: ColabOneDrama,${family},${fontSize},${stylePrimary},${styleSecondary},${outlineCol},${backCol},${style.bold ? -1 : 0},${style.italic ? -1 : 0},0,0,100,100,${style.letterSpacing},0,${borderStyle},${outlineVal},${shadowVal},2,${marginLR},${marginLR},${marginV},1`,
    "",
    "[Events]",
    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
  ];

  for (const clean of displayCues) {
    const cue = colabOneLayoutDramaCue(clean, style, format);
    let body = escapeAssText(cue.text);
    if (cue.words.length) {
      if (style.highlightMode === "karaoke_fill") {
        let cursorCs = Math.round(cue.startMs / 10);
        body = cue.words
          .map((wd) => {
            const startCs = Math.max(cursorCs, Math.round(wd.startMs / 10));
            const gap = Math.max(0, startCs - cursorCs);
            const endCs = Math.max(startCs + 1, Math.round(wd.endMs / 10));
            const dur = Math.max(1, endCs - startCs);
            cursorCs = endCs;
            const gapTag = gap > 0 ? `{\\k${gap}}` : "";
            const esc = escapeAssText(wd.text);
            return wd.emphasis
              ? `${gapTag}{\\kf${dur}\\fscx108\\fscy108}${esc}{\\fscx100\\fscy100}`
              : `${gapTag}{\\kf${dur}}${esc}`;
          })
          .join("");
      } else if (style.highlightMode === "karaoke_pop") {
        body = cue.words
          .map((wd) => {
            const rs = Math.max(0, wd.startMs - cue.startMs);
            const re = Math.max(rs + 40, wd.endMs - cue.startMs);
            const baseC = wd.emphasis ? highlightAss : primaryAss;
            return `{\\r\\1c${baseC}\\t(${rs},${rs + 1},\\1c${highlightAss}\\fscx110\\fscy110)\\t(${re},${re + 40},\\1c${baseC}\\fscx100\\fscy100)}${escapeAssText(wd.text)}`;
          })
          .join("");
      } else if (cue.words.some((wd) => wd.emphasis)) {
        body = cue.words
          .map((wd) =>
            wd.emphasis
              ? `{\\1c${highlightAss}\\fscx106\\fscy106}${escapeAssText(wd.text)}{\\1c${primaryAss}\\fscx100\\fscy100}`
              : escapeAssText(wd.text),
          )
          .join("");
      }
    }
    const safeSpeaker = cue.speaker.replace(/[\r\n,{}\\]+/g, " ").trim();
    lines.push(
      `Dialogue: 0,${formatAssMs(cue.startMs)},${formatAssMs(cue.endMs)},ColabOneDrama,${safeSpeaker},0,0,0,,${body}`,
    );
  }
  return lines.join("\n") + "\n";
}

function parseAssTsToMs(ts: string): number {
  const m = /^(\d+):(\d{2}):(\d{2})\.(\d{2})$/.exec(ts.trim());
  if (!m) return 0;
  return (
    Number(m[1]) * 3600000 +
    Number(m[2]) * 60000 +
    Number(m[3]) * 1000 +
    Number(m[4]) * 10
  );
}

export function colabOneParseDramaASSTimeline(
  assText: string,
  roles: ColabOneDramaPlan["roles"] = [],
): {
  cues: ColabOneDramaSubtitleCue[];
  alignmentSource: string;
} | null {
  const speakerName = (value: string) =>
    value.replace(/^performer (\d+)(?=（内心独白）$|$)/i, (name, number) =>
      roles[Number(number) - 1]?.name || name,
    );
  for (const line of String(assText || "").split(/\r?\n/)) {
    if (!line.startsWith(COLABONE_ASS_TIMELINE_PREFIX)) continue;
    try {
      const parsed = JSON.parse(line.slice(COLABONE_ASS_TIMELINE_PREFIX.length));
      if (parsed && Array.isArray(parsed.cues)) {
        const cues: ColabOneDramaSubtitleCue[] = [];
        for (const raw of parsed.cues) {
          if (!raw || typeof raw !== "object") continue;
          const startMs = Math.max(0, Math.round(Number(raw.start_ms ?? raw.startMs ?? 0)));
          const endMs = Math.max(startMs + 40, Math.round(Number(raw.end_ms ?? raw.endMs ?? startMs + 40)));
          const text = String(raw.text || "").trim();
          if (!text) continue;
          const lang: "zh" | "en" | "ja" =
            raw.language === "en" || raw.language === "ja" ? raw.language : "zh";
          const rawWords = Array.isArray(raw.words) ? raw.words : [];
          const words: ColabOneDramaSubtitleWord[] = rawWords
            .map((w: Record<string, unknown>) => ({
              text: String(w?.text || ""),
              startMs: Math.max(startMs, Math.round(Number(w?.start_ms ?? w?.startMs ?? startMs))),
              endMs: Math.max(startMs, Math.round(Number(w?.end_ms ?? w?.endMs ?? endMs))),
              ...(w?.emphasis ? { emphasis: true } : {}),
            }))
            .filter((w: ColabOneDramaSubtitleWord) => Boolean(w.text));
          cues.push({
            id: String(raw.id || `cue_${cues.length + 1}`),
            shotId: String(raw.shot_id ?? raw.shotId ?? ""),
            speaker: speakerName(String(raw.speaker || "")),
            text,
            startMs,
            endMs,
            language: lang,
            words: words.length
              ? words
              : colabOneDistributeWords(text, startMs, endMs, lang),
          });
        }
        return {
          cues: colabOneCleanDramaCues(cues),
          alignmentSource: String(parsed.alignment_source || "qwen3_forced_aligner"),
        };
      }
    } catch {
      /* Fall through to standard Dialogue parsing. */
    }
  }

  const fallback: ColabOneDramaSubtitleCue[] = [];
  for (const line of String(assText || "").split(/\r?\n/)) {
    if (!line.startsWith("Dialogue:")) continue;
    const parts = line.slice("Dialogue:".length).split(",");
    if (parts.length < 10) continue;
    const startMs = parseAssTsToMs(parts[1]);
    const endMs = parseAssTsToMs(parts[2]);
    const speaker = speakerName(parts[4].trim());
    const rawText = parts.slice(9).join(",").replace(/\{[^}]*\}/g, "").replace(/\\N/g, "\n").trim();
    if (!rawText || endMs <= startMs) continue;
    const lang = detectLanguage(rawText);
    fallback.push({
      id: `ass_${fallback.length + 1}`,
      shotId: "",
      speaker,
      text: rawText,
      startMs,
      endMs,
      language: lang,
      words: colabOneDistributeWords(rawText, startMs, endMs, lang),
    });
  }
  const cues = colabOneCleanDramaCues(fallback);
  return cues.length ? { cues, alignmentSource: "ass_import" } : null;
}

export function colabOneDramaSubtitleStyleToWire(
  style: ColabOneDramaSubtitleStyle,
  resolveFont?: (key: string) => string,
) {
  const customRef =
    style.fontId === "custom" && style.customFontKey && resolveFont
      ? resolveFont(style.customFontKey)
      : "";
  return {
    preset: style.preset,
    font_id: style.fontId === "custom" && customRef ? "custom" : style.fontId === "custom" ? "noto_sans_cjk" : style.fontId,
    custom_font: customRef,
    custom_font_name: style.fontId === "custom" ? (style.customFontName || "") : "",
    font_size: Math.max(20, Math.min(140, Math.round(style.fontSize))),
    bold: Boolean(style.bold),
    italic: Boolean(style.italic),
    letter_spacing: Number(Math.max(-4, Math.min(20, style.letterSpacing)).toFixed(2)),
    primary_color: style.primaryColor,
    highlight_color: style.highlightColor,
    outline_color: style.outlineColor,
    outline_width: Number(Math.max(0, Math.min(12, style.outlineWidth)).toFixed(2)),
    shadow_depth: Number(Math.max(0, Math.min(10, style.shadowDepth)).toFixed(2)),
    bg_enabled: Boolean(style.bgEnabled),
    bg_color: style.bgColor,
    bg_opacity: Number(Math.max(0, Math.min(1, style.bgOpacity)).toFixed(2)),
    margin_v_pct: Number(Math.max(2, Math.min(45, style.marginVPct)).toFixed(2)),
    max_chars_per_line: Math.max(4, Math.min(48, Math.round(style.maxCharsPerLine))),
    highlight_mode: style.highlightMode,
  };
}

export function colabOneDramaSubtitleCueToWire(cue: ColabOneDramaSubtitleCue) {
  // Apply the display rule after the wire limit, which can expose a trailing comma.
  const [display] = colabOneCleanDramaCues([{ ...cue, text: cue.text.slice(0, 600) }]);
  const words = display?.words ?? [];
  return {
    id: cue.id.replace(/[^a-zA-Z0-9_-]/g, "_").slice(0, 64) || "cue_1",
    shot_id: cue.shotId.slice(0, 64),
    speaker: cue.speaker.slice(0, 120),
    text: display?.text ?? "",
    start_ms: Math.max(0, Math.round(cue.startMs)),
    end_ms: Math.max(Math.round(cue.startMs) + 1, Math.round(cue.endMs)),
    language: cue.language,
    words: (words.length > 256 ? [] : words).map((w) => ({
      text: w.text,
      start_ms: Math.max(0, Math.round(w.startMs)),
      end_ms: Math.max(Math.round(w.startMs), Math.round(w.endMs)),
      ...(w.emphasis ? { emphasis: true } : {}),
    })),
  };
}

export function colabOneDramaSubtitlesPayload(
  plan: ColabOneDramaPlan,
  resolveFont: (key: string) => string,
  options?: {
    repackageOnly?: boolean;
    includeManualCues?: boolean;
    forceBurnIn?: boolean;
  },
) {
  const cfg = plan.subtitles ?? colabOneDramaDefaultSubtitles(plan.format);
  if (cfg.mode === "off") {
    return {
      mode: "off" as const,
      burn_in_draft: false,
      burn_in_final: false,
      export_clean_master: true,
      repackage_only: Boolean(options?.repackageOnly),
      style: colabOneDramaSubtitleStyleToWire(cfg.style, resolveFont),
      cues: [],
    };
  }
  const currentSig = colabOneDramaSubtitlePlanSignature(plan);
  const cuesValidForPlan =
    !cfg.cuesSignature || cfg.cuesSignature === currentSig;
  const sendCues =
    cuesValidForPlan &&
    Boolean(options?.includeManualCues || cfg.cuesEdited) &&
    Array.isArray(cfg.cues) &&
    cfg.cues.length > 0;
  return {
    mode: "auto" as const,
    burn_in_draft: Boolean(cfg.burnInDraft || options?.forceBurnIn),
    burn_in_final: Boolean(cfg.burnInFinal || options?.forceBurnIn),
    export_clean_master: Boolean(cfg.exportCleanMaster),
    repackage_only: Boolean(options?.repackageOnly),
    style: colabOneDramaSubtitleStyleToWire(cfg.style, resolveFont),
    cues: sendCues
      ? cfg.cues!.map(colabOneDramaSubtitleCueToWire).filter((cue) => cue.text)
      : [],
  };
}

export function colabOneDownloadTextFile(filename: string, content: string) {
  const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function colabOneDramaShotTimeOffsets(shots: ColabOneDramaShot[]): Map<string, number> {
  const map = new Map<string, number>();
  let acc = 0;
  for (const sh of shots) {
    map.set(sh.id, acc);
    acc += sh.seconds * 1000;
  }
  return map;
}
