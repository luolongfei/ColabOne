import { COLABONE_STORAGE_KEYS } from "./storage";

export type ColabOneDramaLayoutMode = "standard" | "pro";

export const COLABONE_DRAMA_PRO_MIN_WIDTH = 960;

export function parseColabOneDramaLayout(
  raw: unknown,
): ColabOneDramaLayoutMode {
  return raw === "pro" ? "pro" : "standard";
}

export function readColabOneDramaLayout(
  storage: Pick<Storage, "getItem"> | null | undefined = globalThis.localStorage,
): ColabOneDramaLayoutMode {
  try {
    return parseColabOneDramaLayout(
      storage?.getItem(COLABONE_STORAGE_KEYS.shortDramaLayout),
    );
  } catch {
    return "standard";
  }
}

export function saveColabOneDramaLayout(
  mode: ColabOneDramaLayoutMode,
  storage: Pick<Storage, "setItem"> | null | undefined = globalThis.localStorage,
): void {
  try {
    storage?.setItem(
      COLABONE_STORAGE_KEYS.shortDramaLayout,
      parseColabOneDramaLayout(mode),
    );
  } catch {
    // Ignore storage quota or private browsing errors.
  }
}

export function resolveColabOneDramaLayout(
  preferred: ColabOneDramaLayoutMode,
  viewportWidth: number,
): ColabOneDramaLayoutMode {
  if (
    preferred === "pro" &&
    Number.isFinite(viewportWidth) &&
    viewportWidth >= COLABONE_DRAMA_PRO_MIN_WIDTH
  ) {
    return "pro";
  }
  return "standard";
}

export function colabOneDramaDrawerWidth(
  effectiveMode: ColabOneDramaLayoutMode,
): string {
  return effectiveMode === "pro" ? "min(1440px, 96vw)" : "min(1160px, 100vw)";
}
