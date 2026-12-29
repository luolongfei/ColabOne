import { ref } from "vue";
import { COLABONE_STORAGE_KEYS } from "./storage";

export type ColabOneDramaReviewState =
  | "pending"
  | "approved"
  | "needs_revision";

export const COLABONE_DRAMA_REVIEW_STATES: readonly ColabOneDramaReviewState[] =
  ["pending", "approved", "needs_revision"] as const;

function isValidReviewState(value: unknown): value is ColabOneDramaReviewState {
  return (
    value === "pending" ||
    value === "approved" ||
    value === "needs_revision"
  );
}

export function normalizeColabOneDramaReviewKeyPart(raw: string): string {
  return String(raw || "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/[《》「」『』【】[\]()（）·•|｜:：/\\]+/g, "_")
    .replace(/_+/g, "_")
    .replace(/^_|_$/g, "");
}

export function buildColabOneDramaReviewKey(input: {
  seriesName: string;
  role: "episode" | "compilation" | "single";
  episodeNumber?: number | null;
  stageLabel?: string;
  fallbackId?: string;
}): string {
  const series = normalizeColabOneDramaReviewKeyPart(input.seriesName);
  if (series) {
    if (
      input.role === "episode" &&
      typeof input.episodeNumber === "number" &&
      Number.isInteger(input.episodeNumber) &&
      input.episodeNumber > 0
    ) {
      return `drama:${series}:ep:${input.episodeNumber}`;
    }
    if (input.role === "compilation") {
      const stage =
        normalizeColabOneDramaReviewKeyPart(input.stageLabel || "") || "all";
      return `drama:${series}:compilation:${stage}`;
    }
    return `drama:${series}:single`;
  }
  const fallback = normalizeColabOneDramaReviewKeyPart(input.fallbackId || "");
  return fallback ? `drama:id:${fallback}` : "";
}

function readReviewStatusMapFromStorage(
  storage: Pick<Storage, "getItem"> | null | undefined =
    typeof globalThis !== "undefined" ? globalThis.localStorage : null,
): Record<string, ColabOneDramaReviewState> {
  try {
    const raw = storage?.getItem(COLABONE_STORAGE_KEYS.shortDramaReviewStatus);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return {};
    }
    const clean: Record<string, ColabOneDramaReviewState> = {};
    for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
      const key = k.trim();
      if (key && isValidReviewState(v) && v !== "pending") {
        clean[key] = v;
      }
    }
    return clean;
  } catch {
    return {};
  }
}

function writeReviewStatusMapToStorage(
  map: Record<string, ColabOneDramaReviewState>,
  storage: Pick<Storage, "setItem"> | null | undefined =
    typeof globalThis !== "undefined" ? globalThis.localStorage : null,
): void {
  try {
    storage?.setItem(
      COLABONE_STORAGE_KEYS.shortDramaReviewStatus,
      JSON.stringify(map),
    );
  } catch {
    // Ignore storage quota or private browsing errors.
  }
}

export const colabOneDramaReviewStatusMap = ref<
  Record<string, ColabOneDramaReviewState>
>(readReviewStatusMapFromStorage());

export function reloadColabOneDramaReviewStatusMap(
  storage?: Pick<Storage, "getItem"> | null,
): Record<string, ColabOneDramaReviewState> {
  const next = readReviewStatusMapFromStorage(storage);
  colabOneDramaReviewStatusMap.value = next;
  return next;
}

export function getColabOneDramaReviewStatus(
  key: string | undefined | null,
): ColabOneDramaReviewState {
  const clean = typeof key === "string" ? key.trim() : "";
  if (!clean) return "pending";
  return colabOneDramaReviewStatusMap.value[clean] ?? "pending";
}

export function setColabOneDramaReviewStatus(
  key: string | undefined | null,
  status: ColabOneDramaReviewState,
  storage?: Pick<Storage, "setItem"> | null,
): void {
  const clean = typeof key === "string" ? key.trim() : "";
  if (!clean || !isValidReviewState(status)) return;
  const next = { ...colabOneDramaReviewStatusMap.value };
  if (status === "pending") {
    delete next[clean];
  } else {
    next[clean] = status;
  }
  colabOneDramaReviewStatusMap.value = next;
  writeReviewStatusMapToStorage(next, storage);
}

export function cycleColabOneDramaReviewStatus(
  key: string | undefined | null,
  storage?: Pick<Storage, "setItem"> | null,
): ColabOneDramaReviewState {
  const current = getColabOneDramaReviewStatus(key);
  const next: ColabOneDramaReviewState =
    current === "pending"
      ? "approved"
      : current === "approved"
        ? "needs_revision"
        : "pending";
  setColabOneDramaReviewStatus(key, next, storage);
  return next;
}
