import {
  buildColabOneDramaReviewKey,
  type ColabOneDramaReviewState,
} from "./colabOneDramaReviewStatus";
import {
  computeColabOneGroupCU,
  isColabOneInspectOutput,
  normalizeColabOneWorkflowDisplayName,
  resolveColabOneCoverItems,
  sortColabOneGalleryItems,
  type ColabOneOutputGroup,
} from "./colabOneOutputGallery";
import type { ColabOneDramaProject } from "./colabOneShortDrama";
import type { WorkflowOutput } from "./types";

export type ColabOneDramaArtifactRole =
  | "episode"
  | "compilation"
  | "intermediate";

export interface ColabOneDramaOutputMeta {
  seriesName: string;
  episodeNumber: number | null;
  episodeTitle: string;
  role: ColabOneDramaArtifactRole;
  cutLabel: string;
  stageLabel: string;
  batchLabel: string;
  reviewKey: string;
  displayTitle: string;
  shortEpisodeTitle: string;
}

export interface ColabOneDramaIntermediateBucket {
  id: string;
  title: string;
  stageLabel: string;
  episodeNumber: number | null;
  items: WorkflowOutput[];
  totalSize: number;
  createdAt: number;
}

export interface ColabOneDramaVersionCut {
  itemId: string;
  cutLabel: string;
  filename: string;
  size: number;
  createdAt: number;
}

export interface ColabOneDramaGroupMeta {
  kind: ColabOneDramaArtifactRole;
  seriesName: string;
  episodeNumber: number | null;
  episodeTitle: string;
  cutLabel: string;
  stageLabel: string;
  displayTitle: string;
  reviewKey: string;
  versionCuts?: ColabOneDramaVersionCut[];
  subGroups?: ColabOneDramaIntermediateBucket[];
  seriesLatestAt: number;
}

export interface ColabOneDramaProjectMeta {
  seriesName: string;
  episodeNumber: number | null;
  episodeTitle: string;
  isIntermediate: boolean;
  stageTag: string;
  reviewKey: string;
  isUntitled: boolean;
}

export interface ColabOneDramaShelfItem {
  id: string;
  kind: "episode" | "compilation" | "intermediate";
  seriesName: string;
  episodeNumber: number | null;
  episodeTitle: string;
  displayTitle: string;
  cutLabel: string;
  reviewKey: string;
  recent: boolean;
  project?: ColabOneDramaProject;
  deliverableOutputs: WorkflowOutput[];
  versionCuts?: ColabOneDramaVersionCut[];
  // For intermediate collection cards on the project shelf
  snapshotProjects?: ColabOneDramaProject[];
  intermediateBuckets?: ColabOneDramaIntermediateBucket[];
  intermediateOutputCount?: number;
  intermediateTotalSize?: number;
  sortTime: number;
}

const SHORT_DRAMA_WORKFLOW_ID_RE = /^short[-_]drama(?:[-_].*)?$/i;
const SHORT_DRAMA_WORKFLOW_NAME_RE =
  /^(?:短剧片场|短劇片場|short drama|ショートドラマ|숏드라마)/i;

const INTERMEDIATE_KEYWORD_RE =
  /(?:补拍|補拍|试拍|試拍|试镜|試鏡|试接|試接|单镜|單鏡|双人镜头|雙人鏡頭|特写镜头|特寫鏡頭|仅定妆照|僅定妝照|白模参考|白模參考|白模审片|白模審片|分指复审|分指複審|分指白模|分色预演|分色預演|对照|對照|对比|對比|片段|测试|測試|草稿|接戏初剪|接戲初剪|补拍分镜|補拍分鏡|导演调度|導演調度|逐镜脚本|逐鏡腳本|pickup|retake|trial|audition|comparison|ab[_-]?test|sample|clip)/i;

const PROJECT_SNAPSHOT_KEYWORD_RE =
  /(?:补拍|補拍|复审|複審|分指|接戏初剪|接戲初剪|补拍分镜|補拍分鏡|仅定妆照|僅定妝照|白模参考|白模參考|导演调度|導演調度|逐镜脚本|逐鏡腳本|H3\s*成片|对照|對照|对比|對比|试拍|試拍|测试|測試|备份|備份|副本|旧版|舊版)/i;

const COMPILATION_RE =
  /(?:前\s*(\d+|[一二两兩三四五六七八九十百]+)\s*集|全剧|全劇|合集|合片|连播|連播|总成片|總成片|第\s*(\d+)\s*[-~至到]\s*(\d+)\s*集|compilation|complete\s*series)/i;

const BATCH_TOKEN_RE =
  /^(?:\d{1,3}(?:[-_]\d{1,3})?|[a-z]{1,2}\d{1,3}|batch[-_]?\d+|part[-_]?\d+|shot[-_]?\d+|take[-_]?\d+|rear|lapel|front|side|wide|close|closeup|insert|pickup|retake)$/i;

const CN_DIGIT: Record<string, number> = {
  零: 0,
  〇: 0,
  一: 1,
  二: 2,
  两: 2,
  兩: 2,
  三: 3,
  四: 4,
  五: 5,
  六: 6,
  七: 7,
  八: 8,
  九: 9,
};

export function parseColabOneChineseOrArabicInt(raw: string): number | null {
  const s = String(raw || "").trim();
  if (!s) return null;
  if (/^\d{1,4}$/.test(s)) {
    const n = Number.parseInt(s, 10);
    return Number.isFinite(n) && n > 0 ? n : null;
  }
  if (!/^[零〇一二两兩三四五六七八九十百]+$/.test(s)) {
    return null;
  }
  let total = 0;
  let section = 0;
  let current = 0;
  for (const ch of s) {
    if (ch === "百") {
      section += (current || 1) * 100;
      current = 0;
    } else if (ch === "十") {
      section += (current || 1) * 10;
      current = 0;
    } else if (ch in CN_DIGIT) {
      current = CN_DIGIT[ch];
    }
  }
  total += section + current;
  return total > 0 ? total : null;
}

export function isColabOneShortDramaOutput(
  item: WorkflowOutput | null | undefined,
): boolean {
  if (!item) return false;
  if (item.drama_series && item.drama_series.trim()) return true;
  if (item.drama_artifact_role) return true;
  const wfId = (
    item.workflow_id ||
    item.run_config?.workflow_id ||
    ""
  ).trim();
  if (wfId && SHORT_DRAMA_WORKFLOW_ID_RE.test(wfId)) return true;
  const wfName = normalizeColabOneWorkflowDisplayName(
    item.workflow_name || item.run_config?.workflow_name || "",
  );
  return Boolean(wfName && SHORT_DRAMA_WORKFLOW_NAME_RE.test(wfName));
}

function stripExtension(filename: string): string {
  const base = String(filename || "")
    .trim()
    .split(/[\\/]/)
    .pop();
  if (!base) return "";
  return base.replace(/\.[a-zA-Z0-9]{2,5}$/, "").trim();
}

function readOutputArtifactRole(item?: WorkflowOutput | null): string {
  if (!item) return "";
  const rc = item.run_config as
    | (WorkflowOutput["run_config"] & { params?: Record<string, unknown> })
    | null
    | undefined;
  return String(rc?.artifact_role ?? rc?.params?.artifact_role ?? "")
    .trim()
    .toLowerCase();
}

function extractCutLabelAndCleanStem(
  rawStem: string,
  item?: WorkflowOutput | null,
): {
  stem: string;
  cutLabel: string;
  isOriginalAudio: boolean;
} {
  let stem = rawStem.trim();
  let isOriginalAudio = false;
  let hasSubtitled = false;
  let hasClean = false;
  let hasScored = false;
  const trailingVariantRe = /(?:[_\s·•-]+)(字幕版|净版|纯净版|配乐版|原声版)$/i;
  for (;;) {
    const m = stem.match(trailingVariantRe);
    if (!m) break;
    const tag = m[1];
    if (tag === "原声版") isOriginalAudio = true;
    else if (tag === "配乐版") hasScored = true;
    else if (tag === "字幕版") hasSubtitled = true;
    else if (tag === "净版" || tag === "纯净版") hasClean = true;
    stem = stem.slice(0, m.index).trim();
  }

  let cutLabel = "";
  let res = "";
  const qualMatch = stem.match(
    /(?:[_\s·•-]+)(2160P|4K|2K|1080P|768P|720P|480P)(?:\s*(初剪|复剪|複剪|正式版|原片|字幕版|待复审|待複審|成片))?$/i,
  );
  if (qualMatch) {
    res = qualMatch[1].toUpperCase();
    const suffix = (qualMatch[2] || "").trim();
    if (suffix === "复剪" || suffix === "複剪") {
      cutLabel = `${res} 初剪`;
    } else if (suffix === "初剪" || suffix === "待复审" || suffix === "待複審") {
      cutLabel = `${res} 初剪`;
    } else if (suffix === "正式版" || suffix === "原片" || suffix === "成片") {
      cutLabel = `${res} 正式版`;
    } else if (suffix === "字幕版") {
      cutLabel = `${res} 字幕版`;
    } else if (res === "480P") {
      cutLabel = "480P 初剪";
    } else {
      cutLabel = `${res} 正式版`;
    }
    stem = stem.slice(0, qualMatch.index).trim();
  } else if (/(?:[_\s·•-]+)(H3\s*原片|H3\s*字幕版|H3\s*成片)$/i.test(stem)) {
    const m = stem.match(/(?:[_\s·•-]+)(H3\s*原片|H3\s*字幕版|H3\s*成片)$/i)!;
    res = "768P";
    cutLabel = m[1].includes("字幕") ? "768P 字幕版" : "768P 正式版";
    stem = stem.slice(0, m.index).trim();
  } else if (/(?:[_\s·•-]+)(初剪|复剪|複剪|正式版|成片)$/i.test(stem)) {
    const m = stem.match(/(?:[_\s·•-]+)(初剪|复剪|複剪|正式版|成片)$/i)!;
    if (!m[1].includes("正") && !m[1].includes("成")) res = "480P";
    cutLabel = m[1].includes("正") || m[1].includes("成") ? "正式版" : "480P 初剪";
    stem = stem.slice(0, m.index).trim();
  }

  const artifactRole = readOutputArtifactRole(item);
  if (artifactRole === "subtitle_srt") {
    cutLabel = res ? `${res} SRT 字幕` : "SRT 字幕";
  } else if (artifactRole === "subtitle_ass") {
    cutLabel = res ? `${res} ASS 字幕` : "ASS 字幕";
  } else if (artifactRole === "subtitled_master") {
    cutLabel = res ? `${res} 字幕版` : "字幕版";
  } else if (artifactRole === "clean_master") {
    if (res === "480P" && !hasClean) {
      cutLabel = "480P 初剪";
    } else {
      cutLabel = res ? `${res} 净版` : "净版";
    }
  } else if (hasSubtitled) {
    cutLabel = res ? `${res} 字幕版` : "字幕版";
  } else if (hasClean) {
    cutLabel = res ? `${res} 净版` : "净版";
  } else if (hasScored && !cutLabel) {
    cutLabel = "配乐版";
  }

  return { stem, cutLabel, isOriginalAudio };
}

function splitDramaSegments(stem: string): string[] {
  // Split on explicit delimiters: 2+ spaces, middle dot, or spaced hyphen.
  const primary = stem
    .split(/\s{2,}|\s*[·•｜|]\s*|\s+-\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (primary.length >= 2) {
    return primary;
  }
  // Handle hyphenated names like "海棠藏锋-前5集" or "海棠藏锋-01-暴雨里的红玫瑰".
  if (stem.includes("-")) {
    const parts = stem
      .split("-")
      .map((s) => s.trim())
      .filter(Boolean);
    if (parts.length >= 2) {
      return parts;
    }
  }
  // Handle underscore shot suffixes like "这不是谢礼_片尾双人镜头"
  const underShot = stem.match(/^(.+?)_([^_]+(?:镜头|鏡頭|补拍|補拍|试拍|試拍|片段))$/);
  if (underShot) {
    return [underShot[1].trim(), underShot[2].trim()];
  }
  return primary;
}

function parseEpisodeFromText(text: string): {
  episodeNumber: number | null;
  episodeTitle: string;
} {
  const s = text.trim();
  if (!s) return { episodeNumber: null, episodeTitle: "" };

  // Pattern 1: "第 1 集 《标题》" / "第一章 暴雨里的红玫瑰" / "第04集 她嫁进顾家"
  const cnEp = s.match(
    /^第\s*(\d+|[一二两兩三四五六七八九十百]+)\s*[集章回幕话話]\s*[《「]?([^》」]*)[》」]?$/,
  );
  if (cnEp) {
    const num = parseColabOneChineseOrArabicInt(cnEp[1]);
    return { episodeNumber: num, episodeTitle: (cnEp[2] || "").trim() };
  }

  // Pattern 2: "EP01 暴雨里的红玫瑰" / "E02 标题"
  const enEp = s.match(/^(?:EP|E)\s*(\d{1,3})(?:[\s._-]+(.*))?$/i);
  if (enEp) {
    const num = parseColabOneChineseOrArabicInt(enEp[1]);
    return {
      episodeNumber: num,
      episodeTitle: (enEp[2] || "").replace(/^[《「]|[》」]$/g, "").trim(),
    };
  }

  // Pattern 3: "01 暴雨里的红玫瑰" or "02"
  const numEp = s.match(/^(\d{1,3})(?:\s+(.*))?$/);
  if (numEp) {
    const num = parseColabOneChineseOrArabicInt(numEp[1]);
    return {
      episodeNumber: num,
      episodeTitle: (numEp[2] || "").replace(/^[《「]|[》」]$/g, "").trim(),
    };
  }

  return { episodeNumber: null, episodeTitle: "" };
}

export function formatColabOneDramaEpisodeLabel(
  episodeNumber: number | null,
  episodeTitle: string,
  seriesName = "",
): string {
  const cleanTitle = episodeTitle.trim().replace(/^[《「]|[》」]$/g, "");
  if (episodeNumber !== null && episodeNumber > 0) {
    return cleanTitle
      ? `第 ${episodeNumber} 集 《${cleanTitle}》`
      : `第 ${episodeNumber} 集`;
  }
  const cleanSeries = seriesName.trim().replace(/^[《「]|[》」]$/g, "");
  return cleanSeries ? `《${cleanSeries}》` : cleanTitle || "未命名短剧";
}

function buildDisplayTitle(params: {
  role: ColabOneDramaArtifactRole;
  seriesName: string;
  episodeNumber: number | null;
  episodeTitle: string;
  cutLabel: string;
  stageLabel: string;
}): string {
  if (params.role === "compilation") {
    const series = params.seriesName ? `《${params.seriesName}》` : "";
    const stage = params.stageLabel || "全剧合集";
    const base = `${series}${stage}`.trim();
    return params.cutLabel ? `${base} · ${params.cutLabel}` : base;
  }
  if (params.role === "intermediate") {
    const series = params.seriesName ? `《${params.seriesName}》` : "短剧";
    return `${series} · 中间产物`;
  }
  const epLabel = formatColabOneDramaEpisodeLabel(
    params.episodeNumber,
    params.episodeTitle,
    params.seriesName,
  );
  return params.cutLabel ? `${epLabel} · ${params.cutLabel}` : epLabel;
}

export function parseColabOneDramaOutputMeta(
  item: WorkflowOutput,
): ColabOneDramaOutputMeta {
  const rawStem = stripExtension(item.filename || item.id);
  const { stem, cutLabel: parsedCutLabel } = extractCutLabelAndCleanStem(
    rawStem,
    item,
  );

  // 1. Honor explicit structured metadata if present on the output record.
  if (item.drama_series && item.drama_artifact_role) {
    const seriesName = item.drama_series.trim();
    const episodeNumber =
      typeof item.drama_episode === "number" &&
      Number.isInteger(item.drama_episode) &&
      item.drama_episode > 0
        ? item.drama_episode
        : null;
    const episodeTitle = (item.drama_episode_title || "").trim();
    const role = item.drama_artifact_role;
    const cutLabel = (item.drama_cut_label || parsedCutLabel || "").trim();
    const stageLabel = (
      item.drama_stage_label ||
      (role === "compilation"
        ? "全剧合集"
        : role === "intermediate"
          ? "分批与补拍"
          : "")
    ).trim();
    const shortEpisodeTitle = formatColabOneDramaEpisodeLabel(
      episodeNumber,
      episodeTitle,
      seriesName,
    );
    const reviewKey = buildColabOneDramaReviewKey({
      seriesName,
      role:
        role === "compilation"
          ? "compilation"
          : episodeNumber !== null
            ? "episode"
            : "single",
      episodeNumber,
      stageLabel,
      fallbackId: item.id,
    });
    return {
      seriesName,
      episodeNumber,
      episodeTitle,
      role,
      cutLabel,
      stageLabel,
      batchLabel: "",
      reviewKey,
      shortEpisodeTitle,
      displayTitle: buildDisplayTitle({
        role,
        seriesName,
        episodeNumber,
        episodeTitle,
        cutLabel,
        stageLabel,
      }),
    };
  }

  let segments = splitDramaSegments(stem);
  // Also recognize single-space separated batch filenames like:
  // "海棠藏锋 04 她嫁进顾家 06" -> ["海棠藏锋", "04 她嫁进顾家", "06"]
  if (segments.length === 1) {
    const singleSpaceBatch = segments[0].match(
      /^(.+?)\s+(\d{1,3})\s+([^\s]+)\s+(\d{1,3})$/,
    );
    if (singleSpaceBatch) {
      segments = [
        singleSpaceBatch[1].trim(),
        `${singleSpaceBatch[2]} ${singleSpaceBatch[3]}`.trim(),
        singleSpaceBatch[4].trim(),
      ];
    } else {
      const singleSpaceEp = segments[0].match(
        /^(.+?)\s+(第\s*(?:\d+|[一二两兩三四五六七八九十百]+)\s*[集章回]|\d{2,3})\s+(.+)$/,
      );
      if (singleSpaceEp) {
        segments = [
          singleSpaceEp[1].trim(),
          `${singleSpaceEp[2]} ${singleSpaceEp[3]}`.trim(),
        ];
      }
    }
  }

  const seriesName = (segments[0] || stem || "未命名短剧")
    .replace(/^[《「]|[》」]$/g, "")
    .trim();
  const restSegments = segments.slice(1);
  const fullRest = restSegments.join(" ");

  // 2. Check compilation (e.g. "海棠藏锋-前5集-480P初剪.mp4", "海棠藏锋 全剧合集")
  const compMatch = fullRest.match(COMPILATION_RE) || stem.match(COMPILATION_RE);
  if (compMatch && !INTERMEDIATE_KEYWORD_RE.test(fullRest)) {
    let stageLabel = "全剧合集";
    if (compMatch[1]) {
      const n = parseColabOneChineseOrArabicInt(compMatch[1]);
      stageLabel = n ? `全剧合集 · 前 ${n} 集` : `全剧合集 · ${compMatch[0]}`;
    } else if (compMatch[2] && compMatch[3]) {
      stageLabel = `全剧合集 · 第 ${compMatch[2]}-${compMatch[3]} 集`;
    }
    const reviewKey = buildColabOneDramaReviewKey({
      seriesName,
      role: "compilation",
      stageLabel,
      fallbackId: item.id,
    });
    return {
      seriesName,
      episodeNumber: null,
      episodeTitle: "",
      role: "compilation",
      cutLabel: parsedCutLabel,
      stageLabel,
      batchLabel: "",
      reviewKey,
      shortEpisodeTitle: `《${seriesName}》${stageLabel}`,
      displayTitle: buildDisplayTitle({
        role: "compilation",
        seriesName,
        episodeNumber: null,
        episodeTitle: "",
        cutLabel: parsedCutLabel,
        stageLabel,
      }),
    };
  }

  // 3. Parse episode info and detect intermediate markers.
  let episodeNumber: number | null = null;
  let episodeTitle = "";
  let role: ColabOneDramaArtifactRole = "episode";
  let stageLabel = "";
  let batchLabel = "";

  if (restSegments.length > 0) {
    const firstEp = parseEpisodeFromText(restSegments[0]);
    if (firstEp.episodeNumber !== null) {
      episodeNumber = firstEp.episodeNumber;
      episodeTitle = firstEp.episodeTitle;

      // If segment 1 was bare episode number ("01") and segment 2 is title (not batch/intermediate)
      const tailSegments = restSegments.slice(1);
      if (
        !episodeTitle &&
        tailSegments.length >= 1 &&
        !INTERMEDIATE_KEYWORD_RE.test(tailSegments[0]) &&
        !BATCH_TOKEN_RE.test(tailSegments[0])
      ) {
        episodeTitle = tailSegments.shift()!;
      }

      if (tailSegments.length > 0) {
        const tailText = tailSegments.join(" ").trim();
        if (INTERMEDIATE_KEYWORD_RE.test(tailText)) {
          role = "intermediate";
          stageLabel = tailText.includes("补拍") || tailText.includes("補拍")
            ? "补拍与分批"
            : "过程片段";
          batchLabel = tailText;
        } else if (
          tailSegments.every((seg) => BATCH_TOKEN_RE.test(seg)) ||
          /^\d{1,3}$/.test(tailText)
        ) {
          role = "intermediate";
          stageLabel = "分批片段";
          batchLabel = /^\d{1,3}$/.test(tailText)
            ? `批次 ${tailText.padStart(2, "0")}`
            : tailText;
        } else if (
          !/(?:正式版|成片|初剪|复剪|複剪|字幕版)$/i.test(tailText)
        ) {
          // Unknown extra suffix after episode title (e.g., "rear", "补拍 8-9")
          role = "intermediate";
          stageLabel = "分批与补拍";
          batchLabel = tailText;
        }
      }
    } else if (INTERMEDIATE_KEYWORD_RE.test(fullRest)) {
      role = "intermediate";
      stageLabel =
        fullRest.includes("补拍") || fullRest.includes("補拍")
          ? "补拍与试拍"
          : /(?:仅定妆照|白模参考|对照|对比)/i.test(fullRest)
            ? "对照与实验"
            : "过程片段";
      batchLabel = fullRest;
      // Check if an episode marker appears anywhere inside rest (e.g. "第1集 补拍")
      const embeddedEp = fullRest.match(
        /第\s*(\d+|[一二两兩三四五六七八九十百]+)\s*[集章回]/,
      );
      if (embeddedEp) {
        episodeNumber = parseColabOneChineseOrArabicInt(embeddedEp[1]);
      }
    } else {
      // Standalone title with sub-title (e.g. "剧名 · 副标题"), check if batch suffix at end
      const lastSeg = restSegments[restSegments.length - 1];
      if (BATCH_TOKEN_RE.test(lastSeg)) {
        role = "intermediate";
        stageLabel = "分批片段";
        batchLabel = lastSeg;
      } else {
        episodeTitle = fullRest;
      }
    }
  } else if (INTERMEDIATE_KEYWORD_RE.test(stem)) {
    role = "intermediate";
    stageLabel = "过程片段";
    batchLabel = stem;
  }

  // Strip stray quality token from episodeTitle if any remained
  episodeTitle = episodeTitle
    .replace(/\s*(?:480P|768P|1080P|H3\s*成片|初剪|正式版)\s*$/i, "")
    .trim();

  const shortEpisodeTitle = formatColabOneDramaEpisodeLabel(
    episodeNumber,
    episodeTitle,
    seriesName,
  );
  const reviewKey = buildColabOneDramaReviewKey({
    seriesName,
    role: episodeNumber !== null ? "episode" : "single",
    episodeNumber,
    fallbackId: item.id,
  });

  return {
    seriesName,
    episodeNumber,
    episodeTitle,
    role,
    cutLabel: parsedCutLabel,
    stageLabel,
    batchLabel,
    reviewKey,
    shortEpisodeTitle,
    displayTitle: buildDisplayTitle({
      role,
      seriesName,
      episodeNumber,
      episodeTitle,
      cutLabel: parsedCutLabel,
      stageLabel,
    }),
  };
}

function normalizePositiveNumber(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0
    ? value
    : 0;
}

function isDriveSyncedOutput(item: WorkflowOutput): boolean {
  return Boolean(item.drive_synced || item.storage === "drive");
}

function computeItemsTotalElapsed(items: readonly WorkflowOutput[]): number {
  const byPromptId = new Map<string, number>();
  let unprompted = 0;
  for (const item of items) {
    const elapsed = normalizePositiveNumber(item.elapsed);
    if (elapsed <= 0) continue;
    const pid = typeof item.prompt_id === "string" ? item.prompt_id.trim() : "";
    if (!pid) {
      unprompted += elapsed;
      continue;
    }
    const prev = byPromptId.get(pid) ?? 0;
    if (elapsed > prev) byPromptId.set(pid, elapsed);
  }
  let total = unprompted;
  for (const v of byPromptId.values()) total += v;
  return total;
}

function buildDramaOutputGroup(params: {
  id: string;
  isAlbum: boolean;
  items: WorkflowOutput[];
  drama: ColabOneDramaGroupMeta;
  taskId?: string;
}): ColabOneOutputGroup {
  const { id, isAlbum, items, drama, taskId = "" } = params;
  const primaryItems = items.filter((item) => !isColabOneInspectOutput(item));
  const inspectCount = items.length - primaryItems.length;
  const coverItems = resolveColabOneCoverItems(items, 4);
  const extraCount = Math.max(0, items.length - coverItems.length);
  const workflowId =
    items
      .find((it) => typeof it.workflow_id === "string" && it.workflow_id.trim())
      ?.workflow_id.trim() || "short-drama-h3";
  const workflowName =
    normalizeColabOneWorkflowDisplayName(
      items.find(
        (it) => typeof it.workflow_name === "string" && it.workflow_name.trim(),
      )?.workflow_name,
    ) || "短剧片场";

  let totalSize = 0;
  let createdAt = 0;
  let hasImage = false;
  let hasVideo = false;
  let hasAudio = false;
  let allDriveSynced = items.length > 0;
  let anyDriveSynced = false;
  let allExportedToDrive = items.length > 0;

  for (const item of items) {
    totalSize += normalizePositiveNumber(item.size);
    const c = normalizePositiveNumber(item.created_at);
    if (c > createdAt) createdAt = c;
    if (item.kind === "image") hasImage = true;
    else if (item.kind === "video") hasVideo = true;
    else if (item.kind === "audio") hasAudio = true;
    if (isDriveSyncedOutput(item)) anyDriveSynced = true;
    else allDriveSynced = false;
    if (!item.drive_exported) allExportedToDrive = false;
  }

  return {
    id,
    taskId: taskId || (items.length === 1 ? items[0]?.task_id || "" : ""),
    isAlbum,
    title: drama.displayTitle,
    workflowId,
    workflowName,
    items,
    primaryCount: primaryItems.length,
    inspectCount,
    coverItems,
    extraCount,
    totalSize,
    totalElapsed: computeItemsTotalElapsed(items),
    createdAt,
    allDriveSynced,
    anyDriveSynced,
    allExportedToDrive,
    hasImage,
    hasVideo,
    hasAudio,
    drama,
  };
}

/**
 * Re-organizes short-drama outputs so that:
 * - Each finished/draft episode gets its own standalone outer card, sorted by
 *   episode number ascending (Ep 1, Ep 2, Ep 3...).
 * - Full-series compilations get their own standalone outer card right after
 *   the episodes of that series.
 * - All intermediate batch clips, pickups, superseded duplicate takes, and
 *   comparison experiments for a series collapse into ONE outer
 *   "《Series》 · 中间产物" collection card containing nested sub-groups
 *   ("list of lists") grouped by episode / stage.
 * - Non-drama outputs are preserved untouched in their original grouping.
 * - A lone 1-item intermediate-only series (e.g. a single test clip with no
 *   deliverables) is left unfolded so single-clip workflows remain direct.
 */
export function organizeColabOneDramaOutputGroups(
  groups: readonly ColabOneOutputGroup[],
): ColabOneOutputGroup[] {
  if (!Array.isArray(groups) || groups.length === 0) {
    return [];
  }

  interface SeriesBucket {
    seriesName: string;
    latestAt: number;
    firstOrder: number;
    rawGroups: ColabOneOutputGroup[];
    entries: Array<{
      item: WorkflowOutput;
      meta: ColabOneDramaOutputMeta;
      group: ColabOneOutputGroup;
    }>;
  }

  const nonDramaEntries: Array<{
    group: ColabOneOutputGroup;
    sortAt: number;
    order: number;
  }> = [];
  const seriesMap = new Map<string, SeriesBucket>();

  for (let i = 0; i < groups.length; i += 1) {
    const group = groups[i];
    if (!group || group.items.length === 0) continue;
    const primary =
      group.items.find((it: WorkflowOutput) => it.kind === "video") ||
      group.items[0];
    if (!primary || !isColabOneShortDramaOutput(primary)) {
      nonDramaEntries.push({
        group,
        sortAt: group.createdAt,
        order: i,
      });
      continue;
    }

    const meta = parseColabOneDramaOutputMeta(primary);
    const seriesKey = meta.seriesName.toLowerCase();
    let bucket = seriesMap.get(seriesKey);
    if (!bucket) {
      bucket = {
        seriesName: meta.seriesName,
        latestAt: group.createdAt,
        firstOrder: i,
        rawGroups: [],
        entries: [],
      };
      seriesMap.set(seriesKey, bucket);
    }
    if (group.createdAt > bucket.latestAt) {
      bucket.latestAt = group.createdAt;
    }
    bucket.rawGroups.push(group);
    for (const item of group.items) {
      bucket.entries.push({
        item,
        meta: item === primary ? meta : parseColabOneDramaOutputMeta(item),
        group,
      });
    }
  }

  const organizedBlocks: Array<{
    groups: ColabOneOutputGroup[];
    sortAt: number;
    order: number;
  }> = nonDramaEntries.map((entry) => ({
    groups: [entry.group],
    sortAt: entry.sortAt,
    order: entry.order,
  }));

  for (const bucket of seriesMap.values()) {
    const seriesName = bucket.seriesName;

    // Backfill canonical episode titles across all items in this series
    // (e.g. "第一章 补拍 8-9" inherits "暴雨里的红玫瑰" from ep 1 deliverable).
    const episodeTitles = new Map<number, string>();
    for (const entry of bucket.entries) {
      if (
        entry.meta.episodeNumber !== null &&
        entry.meta.episodeTitle &&
        !episodeTitles.has(entry.meta.episodeNumber)
      ) {
        episodeTitles.set(entry.meta.episodeNumber, entry.meta.episodeTitle);
      }
    }
    for (const entry of bucket.entries) {
      if (
        entry.meta.episodeNumber !== null &&
        !entry.meta.episodeTitle &&
        episodeTitles.has(entry.meta.episodeNumber)
      ) {
        entry.meta = {
          ...entry.meta,
          episodeTitle: episodeTitles.get(entry.meta.episodeNumber)!,
        };
      }
    }

    // Separate video deliverables, sidecars, and intermediates
    const episodeDeliverables = new Map<
      string,
      {
        episodeNumber: number | null;
        episodeTitle: string;
        videos: Array<{ item: WorkflowOutput; meta: ColabOneDramaOutputMeta }>;
      }
    >();
    const compilationDeliverables = new Map<
      string,
      {
        stageLabel: string;
        videos: Array<{ item: WorkflowOutput; meta: ColabOneDramaOutputMeta }>;
      }
    >();
    const intermediateItems: Array<{
      item: WorkflowOutput;
      meta: ColabOneDramaOutputMeta;
      bucketHint?: string;
    }> = [];

    for (const entry of bucket.entries) {
      const artifactRole = readOutputArtifactRole(entry.item);
      if (
        entry.item.kind === "subtitle" ||
        artifactRole === "subtitle_srt" ||
        artifactRole === "subtitle_ass"
      ) {
        intermediateItems.push({
          item: entry.item,
          meta: entry.meta,
          bucketHint: "字幕文件",
        });
        continue;
      }
      if (entry.meta.role === "intermediate") {
        intermediateItems.push({ item: entry.item, meta: entry.meta });
      } else if (entry.meta.role === "compilation") {
        const key = entry.meta.stageLabel || "全剧合集";
        const existing = compilationDeliverables.get(key) ?? {
          stageLabel: key,
          videos: [],
        };
        existing.videos.push({ item: entry.item, meta: entry.meta });
        compilationDeliverables.set(key, existing);
      } else {
        const key =
          entry.meta.episodeNumber !== null
            ? `ep:${entry.meta.episodeNumber}`
            : `single:${entry.meta.episodeTitle || seriesName}`;
        const existing = episodeDeliverables.get(key) ?? {
          episodeNumber: entry.meta.episodeNumber,
          episodeTitle: entry.meta.episodeTitle,
          videos: [],
        };
        if (!existing.episodeTitle && entry.meta.episodeTitle) {
          existing.episodeTitle = entry.meta.episodeTitle;
        }
        existing.videos.push({ item: entry.item, meta: entry.meta });
        episodeDeliverables.set(key, existing);
      }
    }

    const totalDeliverableSlots =
      episodeDeliverables.size + compilationDeliverables.size;

    // Preserve a lone single-item intermediate series untouched (no useless 1-item wrapper).
    if (totalDeliverableSlots === 0 && intermediateItems.length <= 1) {
      organizedBlocks.push({
        groups: bucket.rawGroups,
        sortAt: bucket.latestAt,
        order: bucket.firstOrder,
      });
      continue;
    }

    const seriesGroups: ColabOneOutputGroup[] = [];

    // 1. Build outer Episode deliverable cards sorted by episodeNumber ascending (1, 2, 3...)
    const sortedEpisodes = [...episodeDeliverables.entries()].sort((a, b) => {
      const epA = a[1].episodeNumber;
      const epB = b[1].episodeNumber;
      if (epA !== null && epB !== null && epA !== epB) return epA - epB;
      if (epA !== null && epB === null) return -1;
      if (epA === null && epB !== null) return 1;
      const maxA = Math.max(
        ...a[1].videos.map((v) => normalizePositiveNumber(v.item.created_at)),
      );
      const maxB = Math.max(
        ...b[1].videos.map((v) => normalizePositiveNumber(v.item.created_at)),
      );
      return maxB - maxA;
    });

    for (const [epKey, epBucket] of sortedEpisodes) {
      // Sort videos newest-first. Keep the newest video per distinct cutLabel
      // on the outer card; move older superseded takes of the exact same cutLabel
      // into intermediates under "历史旧版".
      const byNewest = [...epBucket.videos].sort(
        (a, b) =>
          normalizePositiveNumber(b.item.created_at) -
          normalizePositiveNumber(a.item.created_at),
      );
      const keptByCut = new Map<
        string,
        { item: WorkflowOutput; meta: ColabOneDramaOutputMeta }
      >();
      for (const candidate of byNewest) {
        const cutKey = (candidate.meta.cutLabel || "默认版本").toLowerCase();
        if (!keptByCut.has(cutKey)) {
          keptByCut.set(cutKey, candidate);
        } else {
          intermediateItems.push({
            item: candidate.item,
            meta: {
              ...candidate.meta,
              role: "intermediate",
              stageLabel: "历史旧版",
            },
            bucketHint: "历史旧版",
          });
        }
      }
      const kept = [...keptByCut.values()].sort(
        (a, b) =>
          normalizePositiveNumber(b.item.created_at) -
          normalizePositiveNumber(a.item.created_at),
      );
      const primaryEntry = kept[0];
      const epLabel = formatColabOneDramaEpisodeLabel(
        epBucket.episodeNumber,
        epBucket.episodeTitle,
        seriesName,
      );
      const cutLabel = primaryEntry.meta.cutLabel || "成片";
      const displayTitle = cutLabel ? `${epLabel} · ${cutLabel}` : epLabel;
      const reviewKey = buildColabOneDramaReviewKey({
        seriesName,
        role: epBucket.episodeNumber !== null ? "episode" : "single",
        episodeNumber: epBucket.episodeNumber,
        fallbackId: primaryEntry.item.id,
      });
      const versionCuts: ColabOneDramaVersionCut[] = kept.map((entry) => ({
        itemId: entry.item.id,
        cutLabel: entry.meta.cutLabel || "成片",
        filename: entry.item.filename,
        size: normalizePositiveNumber(entry.item.size),
        createdAt: normalizePositiveNumber(entry.item.created_at),
      }));

      seriesGroups.push(
        buildDramaOutputGroup({
          id: `drama:${seriesName}:${epKey}`,
          isAlbum: false,
          items: kept.map((entry) => entry.item),
          taskId: primaryEntry.item.task_id || "",
          drama: {
            kind: "episode",
            seriesName,
            episodeNumber: epBucket.episodeNumber,
            episodeTitle: epBucket.episodeTitle,
            cutLabel,
            stageLabel: "",
            displayTitle,
            reviewKey,
            versionCuts,
            seriesLatestAt: bucket.latestAt,
          },
        }),
      );
    }

    // 2. Build outer Compilation deliverable cards (e.g. "《海棠藏锋》全剧合集 · 前 5 集")
    const sortedCompilations = [...compilationDeliverables.entries()].sort(
      (a, b) => {
        const maxA = Math.max(
          ...a[1].videos.map((v) => normalizePositiveNumber(v.item.created_at)),
        );
        const maxB = Math.max(
          ...b[1].videos.map((v) => normalizePositiveNumber(v.item.created_at)),
        );
        return maxB - maxA;
      },
    );

    for (const [, compBucket] of sortedCompilations) {
      const byNewest = [...compBucket.videos].sort(
        (a, b) =>
          normalizePositiveNumber(b.item.created_at) -
          normalizePositiveNumber(a.item.created_at),
      );
      const keptByCut = new Map<
        string,
        { item: WorkflowOutput; meta: ColabOneDramaOutputMeta }
      >();
      for (const candidate of byNewest) {
        const cutKey = (candidate.meta.cutLabel || "默认版本").toLowerCase();
        if (!keptByCut.has(cutKey)) {
          keptByCut.set(cutKey, candidate);
        } else {
          intermediateItems.push({
            item: candidate.item,
            meta: {
              ...candidate.meta,
              role: "intermediate",
              stageLabel: "历史旧版",
            },
            bucketHint: "历史旧版",
          });
        }
      }
      const kept = [...keptByCut.values()];
      const primaryEntry = kept[0];
      const cutLabel = primaryEntry.meta.cutLabel || "成片";
      const displayTitle = buildDisplayTitle({
        role: "compilation",
        seriesName,
        episodeNumber: null,
        episodeTitle: "",
        cutLabel,
        stageLabel: compBucket.stageLabel,
      });
      const reviewKey = buildColabOneDramaReviewKey({
        seriesName,
        role: "compilation",
        stageLabel: compBucket.stageLabel,
        fallbackId: primaryEntry.item.id,
      });
      const versionCuts: ColabOneDramaVersionCut[] = kept.map((entry) => ({
        itemId: entry.item.id,
        cutLabel: entry.meta.cutLabel || "成片",
        filename: entry.item.filename,
        size: normalizePositiveNumber(entry.item.size),
        createdAt: normalizePositiveNumber(entry.item.created_at),
      }));

      seriesGroups.push(
        buildDramaOutputGroup({
          id: `drama:${seriesName}:compilation:${compBucket.stageLabel}`,
          isAlbum: false,
          items: kept.map((entry) => entry.item),
          taskId: primaryEntry.item.task_id || "",
          drama: {
            kind: "compilation",
            seriesName,
            episodeNumber: null,
            episodeTitle: "",
            cutLabel,
            stageLabel: compBucket.stageLabel,
            displayTitle,
            reviewKey,
            versionCuts,
            seriesLatestAt: bucket.latestAt,
          },
        }),
      );
    }

    // 3. Build ONE Intermediate Collection Card ("《Series》 · 中间产物") with nested sub-groups (list of lists)
    if (intermediateItems.length > 0) {
      const subBucketMap = new Map<string, ColabOneDramaIntermediateBucket>();
      for (const entry of intermediateItems) {
        const epNum = entry.meta.episodeNumber;
        const epTitle =
          entry.meta.episodeTitle ||
          (epNum !== null ? episodeTitles.get(epNum) || "" : "");
        const stage = entry.bucketHint || entry.meta.stageLabel || "过程片段";
        let subId: string;
        let subTitle: string;
        if (entry.bucketHint === "历史旧版") {
          subId =
            epNum !== null ? `ep:${epNum}:history` : `stage:history`;
          subTitle =
            epNum !== null
              ? `${formatColabOneDramaEpisodeLabel(epNum, epTitle)} · 历史旧版`
              : "历史旧版";
        } else if (epNum !== null) {
          subId = `ep:${epNum}`;
          const epBase = formatColabOneDramaEpisodeLabel(epNum, epTitle);
          subTitle = `${epBase} · 分批与补拍`;
        } else {
          subId = `stage:${stage}`;
          subTitle = stage;
        }
        let sub = subBucketMap.get(subId);
        if (!sub) {
          sub = {
            id: subId,
            title: subTitle,
            stageLabel: stage,
            episodeNumber: epNum,
            items: [],
            totalSize: 0,
            createdAt: 0,
          };
          subBucketMap.set(subId, sub);
        }
        sub.items.push(entry.item);
        sub.totalSize += normalizePositiveNumber(entry.item.size);
        const c = normalizePositiveNumber(entry.item.created_at);
        if (c > sub.createdAt) sub.createdAt = c;
      }

      const subGroups = [...subBucketMap.values()].sort((a, b) => {
        const aIsHist = a.id.endsWith(":history") || a.id === "stage:history";
        const bIsHist = b.id.endsWith(":history") || b.id === "stage:history";
        if (aIsHist !== bIsHist) return aIsHist ? 1 : -1;
        if (
          a.episodeNumber !== null &&
          b.episodeNumber !== null &&
          a.episodeNumber !== b.episodeNumber
        ) {
          return a.episodeNumber - b.episodeNumber;
        }
        if (a.episodeNumber !== null && b.episodeNumber === null) return -1;
        if (a.episodeNumber === null && b.episodeNumber !== null) return 1;
        return a.title.localeCompare(b.title, "zh-Hans-CN", { numeric: true });
      });

      const flatItems: WorkflowOutput[] = [];
      for (const sub of subGroups) {
        sub.items = sortColabOneGalleryItems(sub.items);
        flatItems.push(...sub.items);
      }

      seriesGroups.push(
        buildDramaOutputGroup({
          id: `drama:${seriesName}:intermediates`,
          isAlbum: true,
          items: flatItems,
          drama: {
            kind: "intermediate",
            seriesName,
            episodeNumber: null,
            episodeTitle: "",
            cutLabel: `${subGroups.length} 个分组`,
            stageLabel: "中间产物",
            displayTitle: `《${seriesName}》 · 中间产物`,
            reviewKey: "",
            subGroups,
            seriesLatestAt: bucket.latestAt,
          },
        }),
      );
    }

    organizedBlocks.push({
      groups: seriesGroups,
      sortAt: bucket.latestAt,
      order: bucket.firstOrder,
    });
  }

  organizedBlocks.sort((a, b) => b.sortAt - a.sortAt || a.order - b.order);
  return organizedBlocks.flatMap((block) => block.groups);
}

/**
 * Parses a Short Drama Studio project title/metadata into structured series and
 * episode information so duplicate snapshots and test projects can be cleanly
 * folded into an intermediate collection card.
 */
export function parseColabOneDramaProjectMeta(
  project: Pick<ColabOneDramaProject, "id" | "title" | "sourceProjectId">,
): ColabOneDramaProjectMeta {
  const rawTitle = (project.title || "").trim();
  if (!rawTitle || rawTitle === "未命名短剧") {
    return {
      seriesName: rawTitle || "未命名短剧",
      episodeNumber: null,
      episodeTitle: "",
      isIntermediate: false,
      stageTag: "",
      reviewKey: buildColabOneDramaReviewKey({
        seriesName: "",
        role: "single",
        fallbackId: project.id,
      }),
      isUntitled: true,
    };
  }

  const segments = splitDramaSegments(rawTitle);
  const seriesName = (segments[0] || rawTitle)
    .replace(/^[《「]|[》」]$/g, "")
    .trim();
  const rest = segments.slice(1);

  let episodeNumber: number | null = null;
  let episodeTitle = "";
  let isIntermediate = false;
  let stageTag = "";

  if (rest.length > 0) {
    const firstEp = parseEpisodeFromText(rest[0]);
    if (firstEp.episodeNumber !== null) {
      episodeNumber = firstEp.episodeNumber;
      episodeTitle = firstEp.episodeTitle;
      const tail = rest.slice(1).join(" · ").trim();
      if (tail) {
        stageTag = tail;
        if (PROJECT_SNAPSHOT_KEYWORD_RE.test(tail)) {
          isIntermediate = true;
        }
      }
    } else {
      const restText = rest.join(" · ").trim();
      stageTag = restText;
      if (PROJECT_SNAPSHOT_KEYWORD_RE.test(restText)) {
        isIntermediate = true;
      } else {
        episodeTitle = restText;
      }
    }
  } else {
    // A single-segment title without series/stage separators (e.g. "片场试拍")
    // is treated as a standalone project title, never auto-folded on its own.
    episodeTitle = "";
  }

  const reviewKey = buildColabOneDramaReviewKey({
    seriesName,
    role: episodeNumber !== null ? "episode" : "single",
    episodeNumber,
    fallbackId: project.id,
  });

  return {
    seriesName,
    episodeNumber,
    episodeTitle,
    isIntermediate,
    stageTag,
    reviewKey,
    isUntitled: false,
  };
}

function scoreCanonicalDramaProject(
  project: ColabOneDramaProject,
  meta: ColabOneDramaProjectMeta,
  indexInList: number,
  currentId: string,
): number {
  let score = 0;
  // Clean canonical episode project beats snapshot/process copies
  if (!meta.isIntermediate) score += 1000;
  // Projects with explicit episode title beat bare chapter labels
  if (meta.episodeTitle) score += 120;
  // Projects with linked outputs get a slight boost when comparing snapshots
  if (project.versions.some((v) => Boolean(v.output))) score += 60;
  // Prefer richer/newer shots setup (firstFrame/boards/stage)
  const framedShots = project.shots.filter(
    (s) => Boolean(s.firstFrame || s.image || s.stage),
  ).length;
  score += Math.min(40, framedShots);
  // Slight tie-breaker for current or earlier in desk list
  if (project.id === currentId) score += 15;
  score -= indexInList * 0.1;
  return score;
}

/**
 * Organizes Short Drama Studio "我的工程" into:
 * - Outer Episode deliverable/project cards sorted by episode ascending (1, 2, 3...)
 *   within each series, paired with their rendered video outputs for 1-click playback.
 * - Outer Full-Series Compilation card(s) when present in rendered outputs.
 * - ONE Intermediate Collection card per series holding both folded historical
 *   project snapshots AND intermediate batch/pickup video buckets.
 */
export function buildColabOneDramaShelfItems(
  projects: readonly ColabOneDramaProject[],
  outputs: readonly WorkflowOutput[],
  currentId: string,
): ColabOneDramaShelfItem[] {
  const dramaGroups = organizeColabOneDramaOutputGroups(
    outputs
      .filter((o) => isColabOneShortDramaOutput(o))
      .map((item) => ({
        id: `item:${item.id}`,
        taskId: item.task_id || "",
        isAlbum: false,
        title: item.filename,
        workflowId: item.workflow_id || "short-drama-h3",
        workflowName: item.workflow_name || "短剧片场",
        items: [item],
        primaryCount: 1,
        inspectCount: 0,
        coverItems: [item],
        extraCount: 0,
        totalSize: normalizePositiveNumber(item.size),
        totalElapsed: normalizePositiveNumber(item.elapsed),
        createdAt: normalizePositiveNumber(item.created_at),
        allDriveSynced: isDriveSyncedOutput(item),
        anyDriveSynced: isDriveSyncedOutput(item),
        allExportedToDrive: Boolean(item.drive_exported),
        hasImage: item.kind === "image",
        hasVideo: item.kind === "video",
        hasAudio: item.kind === "audio",
      })),
  );

  // Index drama output groups by series
  interface SeriesOutputSummary {
    seriesName: string;
    latestAt: number;
    episodeGroups: Map<number, ColabOneOutputGroup>;
    standaloneGroup?: ColabOneOutputGroup;
    compilationGroups: ColabOneOutputGroup[];
    intermediateGroup?: ColabOneOutputGroup;
  }

  const outputSeriesMap = new Map<string, SeriesOutputSummary>();
  for (const grp of dramaGroups) {
    if (!grp.drama) continue;
    const key = grp.drama.seriesName.toLowerCase();
    let entry = outputSeriesMap.get(key);
    if (!entry) {
      entry = {
        seriesName: grp.drama.seriesName,
        latestAt: grp.drama.seriesLatestAt || grp.createdAt,
        episodeGroups: new Map(),
        compilationGroups: [],
      };
      outputSeriesMap.set(key, entry);
    }
    if ((grp.drama.seriesLatestAt || grp.createdAt) > entry.latestAt) {
      entry.latestAt = grp.drama.seriesLatestAt || grp.createdAt;
    }
    if (grp.drama.kind === "intermediate") {
      entry.intermediateGroup = grp;
    } else if (grp.drama.kind === "compilation") {
      entry.compilationGroups.push(grp);
    } else if (grp.drama.episodeNumber !== null) {
      entry.episodeGroups.set(grp.drama.episodeNumber, grp);
    } else {
      entry.standaloneGroup = grp;
    }
  }

  // Group projects by series
  interface SeriesProjectBucket {
    seriesName: string;
    firstIndex: number;
    items: Array<{
      project: ColabOneDramaProject;
      meta: ColabOneDramaProjectMeta;
      index: number;
    }>;
  }

  const seriesBlocks: Array<{
    items: ColabOneDramaShelfItem[];
    hasRecent: boolean;
    hasProjects: boolean;
    latestAt: number;
    firstIndex: number;
  }> = [];

  const projectSeriesMap = new Map<string, SeriesProjectBucket>();

  projects.forEach((project, idx) => {
    const meta = parseColabOneDramaProjectMeta(project);
    if (meta.isUntitled) {
      const linkedOutputs = resolveProjectDirectOutputs(project, outputs);
      const item: ColabOneDramaShelfItem = {
        id: `project:${project.id}`,
        kind: "episode",
        seriesName: meta.seriesName,
        episodeNumber: null,
        episodeTitle: "",
        displayTitle: project.title.trim() || "未命名短剧",
        cutLabel: linkedOutputs[0]
          ? parseColabOneDramaOutputMeta(linkedOutputs[0]).cutLabel
          : "",
        reviewKey: meta.reviewKey,
        recent: project.id === currentId,
        project,
        deliverableOutputs: linkedOutputs,
        sortTime: linkedOutputs[0]?.created_at || 0,
      };
      // Keep each untitled draft as its own standalone block so multiple untitled
      // projects never collapse into one series while still honoring "recent first"
      // ordering relative to named projects and multi-episode series.
      seriesBlocks.push({
        items: [item],
        hasRecent: item.recent,
        hasProjects: true,
        latestAt: linkedOutputs[0]?.created_at || 0,
        firstIndex: idx,
      });
      return;
    }
    const key = meta.seriesName.toLowerCase();
    let bucket = projectSeriesMap.get(key);
    if (!bucket) {
      bucket = {
        seriesName: meta.seriesName,
        firstIndex: idx,
        items: [],
      };
      projectSeriesMap.set(key, bucket);
    }
    bucket.items.push({ project, meta, index: idx });
  });

  // Union of all series from projects + rendered outputs
  const allSeriesKeys = new Set<string>([
    ...projectSeriesMap.keys(),
    ...outputSeriesMap.keys(),
  ]);

  for (const key of allSeriesKeys) {
    const projBucket = projectSeriesMap.get(key);
    const outSummary = outputSeriesMap.get(key);
    const seriesName =
      projBucket?.seriesName || outSummary?.seriesName || "未命名短剧";

    // Canonical episode titles from both projects and outputs
    const episodeTitles = new Map<number, string>();
    if (outSummary) {
      for (const [epNum, grp] of outSummary.episodeGroups.entries()) {
        if (grp.drama?.episodeTitle) {
          episodeTitles.set(epNum, grp.drama.episodeTitle);
        }
      }
    }
    if (projBucket) {
      for (const entry of projBucket.items) {
        if (
          entry.meta.episodeNumber !== null &&
          entry.meta.episodeTitle &&
          !episodeTitles.has(entry.meta.episodeNumber)
        ) {
          episodeTitles.set(entry.meta.episodeNumber, entry.meta.episodeTitle);
        }
      }
    }

    const canonicalByEp = new Map<
      number,
      { project: ColabOneDramaProject; meta: ColabOneDramaProjectMeta }
    >();
    const standaloneProjects: Array<{
      project: ColabOneDramaProject;
      meta: ColabOneDramaProjectMeta;
      index: number;
    }> = [];
    const foldedSnapshots: ColabOneDramaProject[] = [];

    if (projBucket) {
      // Partition projects into episode-numbered, standalone, or pure-intermediate experiments
      const byEp = new Map<
        number,
        Array<{
          project: ColabOneDramaProject;
          meta: ColabOneDramaProjectMeta;
          index: number;
        }>
      >();
      for (const entry of projBucket.items) {
        if (entry.meta.episodeNumber !== null) {
          const list = byEp.get(entry.meta.episodeNumber) ?? [];
          list.push(entry);
          byEp.set(entry.meta.episodeNumber, list);
        } else if (entry.meta.isIntermediate) {
          foldedSnapshots.push(entry.project);
        } else {
          standaloneProjects.push(entry);
        }
      }

      for (const [epNum, candidates] of byEp.entries()) {
        candidates.sort(
          (a, b) =>
            scoreCanonicalDramaProject(b.project, b.meta, b.index, currentId) -
            scoreCanonicalDramaProject(a.project, a.meta, a.index, currentId),
        );
        canonicalByEp.set(epNum, {
          project: candidates[0].project,
          meta: candidates[0].meta,
        });
        for (let i = 1; i < candidates.length; i += 1) {
          foldedSnapshots.push(candidates[i].project);
        }
      }

      // If multiple standalone projects share the exact same series name, keep best outer and fold older
      if (standaloneProjects.length > 1) {
        standaloneProjects.sort(
          (a, b) =>
            scoreCanonicalDramaProject(b.project, b.meta, b.index, currentId) -
            scoreCanonicalDramaProject(a.project, a.meta, a.index, currentId),
        );
        while (standaloneProjects.length > 1) {
          foldedSnapshots.push(standaloneProjects.pop()!.project);
        }
      }
    }

    // If a series has only a single standalone intermediate-looking project and
    // zero other projects or rendered outputs, keep it directly on the outer shelf.
    if (
      canonicalByEp.size === 0 &&
      standaloneProjects.length === 0 &&
      foldedSnapshots.length === 1 &&
      !outSummary
    ) {
      standaloneProjects.push({
        project: foldedSnapshots[0],
        meta: parseColabOneDramaProjectMeta(foldedSnapshots[0]),
        index: projBucket?.firstIndex ?? 0,
      });
      foldedSnapshots.length = 0;
    }

    const shelfItems: ColabOneDramaShelfItem[] = [];
    const allEpisodeNumbers = new Set<number>([
      ...canonicalByEp.keys(),
      ...(outSummary ? outSummary.episodeGroups.keys() : []),
    ]);

    // 1. Episode cards sorted ascending (1, 2, 3, 4, 5...)
    const sortedEpNums = [...allEpisodeNumbers].sort((a, b) => a - b);
    for (const epNum of sortedEpNums) {
      const projEntry = canonicalByEp.get(epNum);
      const outGroup = outSummary?.episodeGroups.get(epNum);
      const epTitle =
        episodeTitles.get(epNum) ||
        projEntry?.meta.episodeTitle ||
        outGroup?.drama?.episodeTitle ||
        "";
      const directOutputs = projEntry
        ? resolveProjectDirectOutputs(projEntry.project, outputs)
        : [];
      const deliverableOutputs = mergeUniqueOutputs(
        outGroup?.items || [],
        directOutputs,
      );
      const versionCuts = buildVersionCutsFromOutputs(
        deliverableOutputs,
        outGroup?.drama?.versionCuts,
      );
      const cutLabel =
        versionCuts[0]?.cutLabel ||
        (deliverableOutputs[0]
          ? parseColabOneDramaOutputMeta(deliverableOutputs[0]).cutLabel
          : "");
      const reviewKey = buildColabOneDramaReviewKey({
        seriesName,
        role: "episode",
        episodeNumber: epNum,
        fallbackId: projEntry?.project.id || deliverableOutputs[0]?.id,
      });

      shelfItems.push({
        id: projEntry
          ? `project:${projEntry.project.id}`
          : `deliverable:${seriesName}:ep:${epNum}`,
        kind: "episode",
        seriesName,
        episodeNumber: epNum,
        episodeTitle: epTitle,
        displayTitle: formatColabOneDramaEpisodeLabel(epNum, epTitle, seriesName),
        cutLabel,
        reviewKey,
        recent: Boolean(projEntry && projEntry.project.id === currentId),
        project: projEntry?.project,
        deliverableOutputs,
        versionCuts: versionCuts.length > 0 ? versionCuts : undefined,
        sortTime: outGroup?.createdAt || outSummary?.latestAt || 0,
      });
    }

    // 2. Standalone (non-numbered) series card (e.g. "这不是谢礼" or single-episode project)
    if (standaloneProjects.length > 0 || (sortedEpNums.length === 0 && outSummary?.standaloneGroup)) {
      const projEntry = standaloneProjects[0];
      const outGroup = outSummary?.standaloneGroup;
      const directOutputs = projEntry
        ? resolveProjectDirectOutputs(projEntry.project, outputs)
        : [];
      const deliverableOutputs = mergeUniqueOutputs(
        outGroup?.items || [],
        directOutputs,
      );
      const versionCuts = buildVersionCutsFromOutputs(
        deliverableOutputs,
        outGroup?.drama?.versionCuts,
      );
      const cutLabel =
        versionCuts[0]?.cutLabel ||
        (deliverableOutputs[0]
          ? parseColabOneDramaOutputMeta(deliverableOutputs[0]).cutLabel
          : "");
      const reviewKey = buildColabOneDramaReviewKey({
        seriesName,
        role: "single",
        fallbackId: projEntry?.project.id || deliverableOutputs[0]?.id,
      });

      shelfItems.push({
        id: projEntry
          ? `project:${projEntry.project.id}`
          : `deliverable:${seriesName}:single`,
        kind: "episode",
        seriesName,
        episodeNumber: null,
        episodeTitle: projEntry?.meta.episodeTitle || "",
        displayTitle:
          projEntry?.project.title.trim() ||
          formatColabOneDramaEpisodeLabel(null, "", seriesName),
        cutLabel,
        reviewKey,
        recent: Boolean(projEntry && projEntry.project.id === currentId),
        project: projEntry?.project,
        deliverableOutputs,
        versionCuts: versionCuts.length > 0 ? versionCuts : undefined,
        sortTime: outGroup?.createdAt || outSummary?.latestAt || 0,
      });
    }

    // 3. Compilation cards (e.g. "《海棠藏锋》全剧合集 · 前 5 集")
    for (const compGroup of outSummary?.compilationGroups || []) {
      if (!compGroup.drama) continue;
      shelfItems.push({
        id: compGroup.id,
        kind: "compilation",
        seriesName,
        episodeNumber: null,
        episodeTitle: "",
        displayTitle: compGroup.drama.stageLabel
          ? `《${seriesName}》${compGroup.drama.stageLabel}`
          : `《${seriesName}》全剧合集`,
        cutLabel: compGroup.drama.cutLabel,
        reviewKey: compGroup.drama.reviewKey,
        recent: false,
        deliverableOutputs: compGroup.items,
        versionCuts: compGroup.drama.versionCuts,
        sortTime: compGroup.createdAt,
      });
    }

    // 4. Intermediate collection card ("《Series》 · 中间产物") combining folded
    //    historical project snapshots + intermediate video sub-groups
    const interGroup = outSummary?.intermediateGroup;
    const interBuckets = interGroup?.drama?.subGroups || [];
    const interVideoCount = interGroup?.items.length || 0;
    const hasIntermediates =
      foldedSnapshots.length > 0 || interVideoCount > 0;

    if (hasIntermediates) {
      shelfItems.push({
        id: `shelf-intermediates:${seriesName}`,
        kind: "intermediate",
        seriesName,
        episodeNumber: null,
        episodeTitle: "",
        displayTitle: `《${seriesName}》 · 中间产物`,
        cutLabel: "",
        reviewKey: "",
        recent: false,
        deliverableOutputs: [],
        snapshotProjects: foldedSnapshots,
        intermediateBuckets: interBuckets,
        intermediateOutputCount: interVideoCount,
        intermediateTotalSize: interGroup?.totalSize || 0,
        sortTime: interGroup?.createdAt || outSummary?.latestAt || 0,
      });
    }

    if (shelfItems.length > 0) {
      const hasRecent = shelfItems.some((item) => item.recent);
      seriesBlocks.push({
        items: shelfItems,
        hasRecent,
        hasProjects: Boolean(projBucket && projBucket.items.length > 0),
        latestAt: outSummary?.latestAt || 0,
        firstIndex: projBucket ? projBucket.firstIndex : Number.MAX_SAFE_INTEGER,
      });
    }
  }

  // Order series blocks: multi-episode / active series & recent first, then by
  // latest output timestamp desc, then original project order.
  seriesBlocks.sort((a, b) => {
    const aMulti = a.items.some((i) => i.episodeNumber !== null) ? 1 : 0;
    const bMulti = b.items.some((i) => i.episodeNumber !== null) ? 1 : 0;
    if (a.hasRecent !== b.hasRecent) return a.hasRecent ? -1 : 1;
    if (aMulti !== bMulti) return bMulti - aMulti;
    if (a.latestAt !== b.latestAt) return b.latestAt - a.latestAt;
    return a.firstIndex - b.firstIndex;
  });

  return seriesBlocks.flatMap((b) => b.items);
}

function resolveProjectDirectOutputs(
  project: ColabOneDramaProject,
  outputs: readonly WorkflowOutput[],
): WorkflowOutput[] {
  const byId = new Map(outputs.map((o) => [o.id, o]));
  const matched: Array<{
    item: WorkflowOutput;
    isFinal: boolean;
    versionIndex: number;
  }> = [];
  const seen = new Set<string>();
  for (let i = 0; i < project.versions.length; i += 1) {
    const ver = project.versions[i];
    if (!ver?.output || seen.has(ver.output)) continue;
    const item = byId.get(ver.output);
    if (item) {
      seen.add(item.id);
      matched.push({
        item,
        isFinal: ver.pass === "final",
        versionIndex: i,
      });
    }
  }
  matched.sort((a, b) => {
    if (a.isFinal !== b.isFinal) return a.isFinal ? -1 : 1;
    const timeDiff =
      normalizePositiveNumber(b.item.created_at) -
      normalizePositiveNumber(a.item.created_at);
    if (timeDiff !== 0) return timeDiff;
    return a.versionIndex - b.versionIndex;
  });
  return matched.map((entry) => entry.item);
}

function mergeUniqueOutputs(
  primary: readonly WorkflowOutput[],
  secondary: readonly WorkflowOutput[],
): WorkflowOutput[] {
  const seen = new Set<string>();
  const out: WorkflowOutput[] = [];
  for (const item of [...primary, ...secondary]) {
    if (!item || seen.has(item.id)) continue;
    seen.add(item.id);
    out.push(item);
  }
  return out;
}

function buildVersionCutsFromOutputs(
  items: readonly WorkflowOutput[],
  preset?: ColabOneDramaVersionCut[],
): ColabOneDramaVersionCut[] {
  if (preset && preset.length > 0) {
    const known = new Set(preset.map((v) => v.itemId));
    const extras: ColabOneDramaVersionCut[] = [];
    for (const item of items) {
      if (known.has(item.id)) continue;
      extras.push({
        itemId: item.id,
        cutLabel: parseColabOneDramaOutputMeta(item).cutLabel || "成片",
        filename: item.filename,
        size: normalizePositiveNumber(item.size),
        createdAt: normalizePositiveNumber(item.created_at),
      });
    }
    return [...preset, ...extras];
  }
  return items.map((item) => ({
    itemId: item.id,
    cutLabel: parseColabOneDramaOutputMeta(item).cutLabel || "成片",
    filename: item.filename,
    size: normalizePositiveNumber(item.size),
    createdAt: normalizePositiveNumber(item.created_at),
  }));
}

export function formatColabOneDramaReviewLabel(
  state: ColabOneDramaReviewState,
): string {
  switch (state) {
    case "approved":
      return "已通过";
    case "needs_revision":
      return "需修改";
    default:
      return "待审";
  }
}

export function computeColabOneDramaBucketCU(
  bucket: ColabOneDramaIntermediateBucket,
) {
  return computeColabOneGroupCU(bucket.items);
}
