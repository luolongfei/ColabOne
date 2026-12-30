import { t } from "./i18n";

export type ColabOneVideoAspect = "portrait" | "landscape" | "square";

export interface ColabOneVideoMetadata {
  width: number;
  height: number;
  duration: number;
  aspect: ColabOneVideoAspect;
}

export interface ColabOneBufferedSegment {
  startPercent: number;
  widthPercent: number;
}

export interface ColabOneVideoPrefs {
  volume: number;
  muted: boolean;
  rate: number;
}

export const COLABONE_VIDEO_RATES = [0.5, 0.75, 1, 1.25, 1.5, 2] as const;

export type ColabOneVideoRate = (typeof COLABONE_VIDEO_RATES)[number];

export const COLABONE_VIDEO_MIN_RATE = COLABONE_VIDEO_RATES[0];
export const COLABONE_VIDEO_MAX_RATE =
  COLABONE_VIDEO_RATES[COLABONE_VIDEO_RATES.length - 1];

export const COLABONE_VIDEO_DEFAULT_FRAME_STEP = 1 / 25;

export const COLABONE_VIDEO_PREF_KEYS = {
  volume: "colabone.videoPlayer.volume",
  muted: "colabone.videoPlayer.muted",
  rate: "colabone.videoPlayer.rate",
} as const;

const COLABONE_VIDEO_DEFAULT_PREFS: ColabOneVideoPrefs = {
  volume: 1,
  muted: false,
  rate: 1,
};

function clampNumber(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  if (value < min) return min;
  if (value > max) return max;
  return value;
}

export function clampColabOneVideoTime(time: number, duration: number): number {
  if (!Number.isFinite(time) || time <= 0) {
    return 0;
  }
  if (Number.isFinite(duration) && duration > 0) {
    return Math.min(duration, time);
  }
  return time;
}

export function formatColabOneVideoTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) {
    return "00:00";
  }
  const totalSeconds = Math.floor(seconds);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const secs = totalSeconds % 60;
  const mm = String(minutes).padStart(2, "0");
  const ss = String(secs).padStart(2, "0");
  if (hours > 0) {
    return `${hours}:${mm}:${ss}`;
  }
  return `${mm}:${ss}`;
}

export function formatColabOneVideoDuration(
  seconds: number,
  isNonFinite = false,
): string {
  if (isNonFinite || !Number.isFinite(seconds) || seconds < 0) {
    return "--:--";
  }
  return formatColabOneVideoTime(seconds);
}

export function shouldColabOneVideoShowBuffering(
  video:
    | Pick<HTMLMediaElement, "paused" | "seeking" | "ended" | "readyState">
    | null
    | undefined,
): boolean {
  if (!video) {
    return false;
  }
  if ((video.paused && !video.seeking) || video.ended) {
    return false;
  }
  const haveFutureData =
    typeof HTMLMediaElement !== "undefined"
      ? HTMLMediaElement.HAVE_FUTURE_DATA
      : 3;
  if (video.readyState >= haveFutureData) {
    return false;
  }
  return true;
}

export function classifyColabOneVideoAspect(
  width: number,
  height: number,
): ColabOneVideoAspect {
  if (
    !Number.isFinite(width) ||
    !Number.isFinite(height) ||
    width <= 0 ||
    height <= 0
  ) {
    return "square";
  }
  if (height > width * 1.08) {
    return "portrait";
  }
  if (width > height * 1.08) {
    return "landscape";
  }
  return "square";
}

export function formatColabOneVideoResolution(
  width: number,
  height: number,
): string {
  if (
    !Number.isFinite(width) ||
    !Number.isFinite(height) ||
    width <= 0 ||
    height <= 0
  ) {
    return "";
  }
  const roundedW = Math.round(width);
  const roundedH = Math.round(height);
  if (roundedW <= 0 || roundedH <= 0) {
    return "";
  }
  return `${roundedW}×${roundedH}`;
}

export function getColabOneBufferedSegments(
  buffered: TimeRanges | null | undefined,
  duration: number,
): ColabOneBufferedSegment[] {
  if (!buffered || !Number.isFinite(duration) || duration <= 0) {
    return [];
  }
  const length = typeof buffered.length === "number" ? buffered.length : 0;
  if (length <= 0) {
    return [];
  }
  const segments: ColabOneBufferedSegment[] = [];
  for (let i = 0; i < length; i += 1) {
    let rawStart = 0;
    let rawEnd = 0;
    try {
      rawStart = buffered.start(i);
      rawEnd = buffered.end(i);
    } catch {
      continue;
    }
    if (!Number.isFinite(rawStart) || !Number.isFinite(rawEnd)) {
      continue;
    }
    const clampedStart = clampNumber(rawStart, 0, duration);
    const clampedEnd = clampNumber(rawEnd, 0, duration);
    if (clampedEnd <= clampedStart) {
      continue;
    }
    const startPercent = clampNumber((clampedStart / duration) * 100, 0, 100);
    const endPercent = clampNumber((clampedEnd / duration) * 100, 0, 100);
    const widthPercent = clampNumber(
      endPercent - startPercent,
      0,
      100 - startPercent,
    );
    if (widthPercent > 0) {
      segments.push({ startPercent, widthPercent });
    }
  }
  return segments;
}

export function describeColabOneMediaError(
  error: MediaError | null | undefined,
): string {
  const code = error?.code ?? 0;
  switch (code) {
    case 1:
      return t("videoPlayer.errAborted");
    case 2:
      return t("videoPlayer.errNetwork");
    case 3:
      return t("videoPlayer.errDecode");
    case 4:
      return t("videoPlayer.errSrcNotSupported");
    default: {
      const detail =
        typeof error?.message === "string" ? error.message.trim() : "";
      if (detail) {
        return t("videoPlayer.errLoadWithDetail", { detail });
      }
      return t("videoPlayer.errLoadGeneric");
    }
  }
}

export function teardownColabOneVideoElement(
  video: HTMLVideoElement | null | undefined,
): void {
  if (!video) {
    return;
  }
  try {
    if (typeof video.pause === "function") {
      video.pause();
    }
  } catch {
    // Ignore pause failures during teardown
  }
  try {
    if (typeof video.removeAttribute === "function") {
      video.removeAttribute("src");
    }
  } catch {
    // Ignore attribute removal failures during teardown
  }
  try {
    if (typeof video.load === "function") {
      video.load();
    }
  } catch {
    // Ignore load failures during teardown
  }
}

export function computeColabOnePosterFrameTime(
  duration: number,
): number | null {
  if (!Number.isFinite(duration) || duration <= 2) {
    return null;
  }
  return Math.min(0.6, Math.max(0.25, duration * 0.015));
}

export function formatColabOneVideoRate(rate: number): string {
  const clamped = clampNumber(
    rate,
    COLABONE_VIDEO_MIN_RATE,
    COLABONE_VIDEO_MAX_RATE,
  );
  const formatted = Number.isInteger(clamped)
    ? String(clamped)
    : String(Number(clamped.toFixed(2)));
  return `${formatted}x`;
}

export function stepColabOneVideoRate(
  currentRate: number,
  direction: -1 | 1,
): ColabOneVideoRate {
  const rate = Number.isFinite(currentRate) ? currentRate : 1;
  if (direction > 0) {
    for (const candidate of COLABONE_VIDEO_RATES) {
      if (candidate > rate + 1e-6) {
        return candidate;
      }
    }
    return COLABONE_VIDEO_RATES[COLABONE_VIDEO_RATES.length - 1];
  }
  for (let i = COLABONE_VIDEO_RATES.length - 1; i >= 0; i -= 1) {
    const candidate = COLABONE_VIDEO_RATES[i];
    if (candidate < rate - 1e-6) {
      return candidate;
    }
  }
  return COLABONE_VIDEO_RATES[0];
}

const COLABONE_VIDEO_SPACE_CONFLICT_SELECTOR =
  'button, a[href], summary, [role="button"], [role="menuitem"], [role="menuitemradio"], [role="switch"], [role="tab"], [role="radio"], [role="checkbox"], [role="option"]';

const COLABONE_VIDEO_ARROW_CONFLICT_SELECTOR =
  '[role="tab"], [role="tablist"], [role="radiogroup"], [role="radio"], .ant-segmented, [role="slider"]';

function matchesElementClosest(
  target: EventTarget | null | undefined,
  selector: string,
): boolean {
  if (!target || typeof target !== "object") {
    return false;
  }
  const el = target as {
    closest?: (sel: string) => unknown;
    matches?: (sel: string) => boolean;
  };
  if (typeof el.closest === "function") {
    return Boolean(el.closest(selector));
  }
  if (typeof el.matches === "function") {
    return el.matches(selector);
  }
  return false;
}

export function isColabOneVideoSpaceConflictTarget(
  target: EventTarget | null | undefined,
): boolean {
  if (!target || typeof target !== "object") {
    return false;
  }
  // Scrubber has role="slider" (not in conflict selector); allow Space on
  // the scrubber or bare canvas/video, while letting native buttons/tabs/menus handle Space.
  if (matchesElementClosest(target, ".co-vp-scrub-wrap")) {
    return false;
  }
  return matchesElementClosest(target, COLABONE_VIDEO_SPACE_CONFLICT_SELECTOR);
}

export function isColabOneVideoArrowConflictTarget(
  target: EventTarget | null | undefined,
): boolean {
  if (!target || typeof target !== "object") {
    return false;
  }
  if (matchesElementClosest(target, ".co-vp-scrub-wrap")) {
    return false;
  }
  return matchesElementClosest(target, COLABONE_VIDEO_ARROW_CONFLICT_SELECTOR);
}

export function isColabOneEditableTarget(
  target: EventTarget | null | undefined,
): boolean {
  if (!target || typeof target !== "object") {
    return false;
  }
  const el = target as {
    tagName?: unknown;
    isContentEditable?: unknown;
    getAttribute?: (name: string) => string | null;
    closest?: (selector: string) => unknown;
  };
  if (typeof el.tagName === "string") {
    const tag = el.tagName.toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
      return true;
    }
  }
  if (el.isContentEditable === true) {
    return true;
  }
  if (typeof el.getAttribute === "function") {
    const ce = el.getAttribute("contenteditable");
    if (ce !== null && ce !== "false") {
      return true;
    }
  }
  if (typeof el.closest === "function") {
    if (el.closest('[contenteditable="true"], [contenteditable=""]')) {
      return true;
    }
  }
  return false;
}

function getSafeLocalStorage(): Storage | null {
  try {
    if (typeof globalThis === "undefined") {
      return null;
    }
    const candidate = (globalThis as { localStorage?: Storage }).localStorage;
    if (
      candidate &&
      typeof candidate.getItem === "function" &&
      typeof candidate.setItem === "function"
    ) {
      return candidate;
    }
  } catch {
    // Private browsing or blocked storage access
  }
  return null;
}

function parseFiniteStorageNumber(raw: string | null): number | null {
  if (raw === null) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

export function loadColabOneVideoPrefs(
  storage?: Pick<Storage, "getItem"> | null,
): ColabOneVideoPrefs {
  const store = storage === undefined ? getSafeLocalStorage() : storage;
  if (!store) {
    return { ...COLABONE_VIDEO_DEFAULT_PREFS };
  }
  let volume = COLABONE_VIDEO_DEFAULT_PREFS.volume;
  let muted = COLABONE_VIDEO_DEFAULT_PREFS.muted;
  let rate = COLABONE_VIDEO_DEFAULT_PREFS.rate;

  try {
    const rawVolume = parseFiniteStorageNumber(
      store.getItem(COLABONE_VIDEO_PREF_KEYS.volume),
    );
    if (rawVolume !== null) {
      volume = clampNumber(rawVolume, 0, 1);
    }
  } catch {
    // Ignore storage read failure
  }

  try {
    const rawMuted = store.getItem(COLABONE_VIDEO_PREF_KEYS.muted);
    if (rawMuted === "true" || rawMuted === "1") {
      muted = true;
    } else if (rawMuted === "false" || rawMuted === "0") {
      muted = false;
    }
  } catch {
    // Ignore storage read failure
  }

  try {
    const rawRate = parseFiniteStorageNumber(
      store.getItem(COLABONE_VIDEO_PREF_KEYS.rate),
    );
    if (rawRate !== null) {
      rate = clampNumber(
        rawRate,
        COLABONE_VIDEO_MIN_RATE,
        COLABONE_VIDEO_MAX_RATE,
      );
    }
  } catch {
    // Ignore storage read failure
  }

  return { volume, muted, rate };
}

export function saveColabOneVideoPrefs(
  patch: Partial<ColabOneVideoPrefs>,
  storage?: Pick<Storage, "setItem"> | null,
): void {
  const store = storage === undefined ? getSafeLocalStorage() : storage;
  if (!store) {
    return;
  }
  if (patch.volume !== undefined && Number.isFinite(patch.volume)) {
    try {
      const clamped = clampNumber(patch.volume, 0, 1);
      store.setItem(COLABONE_VIDEO_PREF_KEYS.volume, String(clamped));
    } catch {
      // Ignore storage write failure
    }
  }
  if (patch.muted !== undefined) {
    try {
      store.setItem(
        COLABONE_VIDEO_PREF_KEYS.muted,
        patch.muted ? "true" : "false",
      );
    } catch {
      // Ignore storage write failure
    }
  }
  if (patch.rate !== undefined && Number.isFinite(patch.rate)) {
    try {
      const clamped = clampNumber(
        patch.rate,
        COLABONE_VIDEO_MIN_RATE,
        COLABONE_VIDEO_MAX_RATE,
      );
      store.setItem(COLABONE_VIDEO_PREF_KEYS.rate, String(clamped));
    } catch {
      // Ignore storage write failure
    }
  }
}
