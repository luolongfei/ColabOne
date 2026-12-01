import { computed, ref, watch } from "vue";
import { COLABONE_STORAGE_KEYS } from "./storage";

export type ColabOneMotionPreference = "full" | "system" | "reduce";
export type ColabOneEffectiveMotion = "full" | "reduce";

const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

export function parseColabOneMotionPreference(
  value: string | null | undefined,
): ColabOneMotionPreference {
  if (value === "system" || value === "reduce") return value;
  return "full";
}

function readSystemReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  try {
    return Boolean(window.matchMedia(REDUCED_MOTION_QUERY).matches);
  } catch {
    return false;
  }
}

function readSavedColabOneMotion(): ColabOneMotionPreference {
  try {
    return parseColabOneMotionPreference(
      localStorage.getItem(COLABONE_STORAGE_KEYS.motion),
    );
  } catch {
    /* Storage may be unavailable in a restricted preview. */
  }
  return "full";
}

function persistColabOneMotion(
  value: ColabOneMotionPreference,
  fromStorage?: boolean,
): void {
  if (fromStorage) return;
  try {
    localStorage.setItem(COLABONE_STORAGE_KEYS.motion, value);
  } catch {
    /* Keep in-memory choice. */
  }
}

export function resolveColabOneMotion(
  preference: ColabOneMotionPreference,
  systemReduced: boolean,
): ColabOneEffectiveMotion {
  if (preference === "reduce") return "reduce";
  if (preference === "system") return systemReduced ? "reduce" : "full";
  return "full";
}

const systemReducedMotion = ref<boolean>(readSystemReducedMotion());

export function syncColabOneSystemReducedMotion(): boolean {
  const next = readSystemReducedMotion();
  if (systemReducedMotion.value !== next) {
    systemReducedMotion.value = next;
  }
  return next;
}

export const colabOneMotionPreference = ref<ColabOneMotionPreference>(
  readSavedColabOneMotion(),
);

export const colabOneEffectiveMotion = computed<ColabOneEffectiveMotion>(() =>
  resolveColabOneMotion(
    colabOneMotionPreference.value,
    systemReducedMotion.value,
  ),
);

export const colabOneReducedMotion = computed<boolean>(
  () => colabOneEffectiveMotion.value === "reduce",
);

export const colabOneAntdWave = computed<{ disabled: boolean }>(() => ({
  disabled: colabOneReducedMotion.value,
}));

export const COLABONE_MOTION_OPTIONS = [
  { value: "full" as const, labelKey: "motion.full" as const },
  { value: "system" as const, labelKey: "motion.system" as const },
  { value: "reduce" as const, labelKey: "motion.reduce" as const },
] as const;

export function setColabOneMotionPreference(
  next: ColabOneMotionPreference,
  options?: { fromStorage?: boolean },
): void {
  const normalized = parseColabOneMotionPreference(next);
  if (normalized === "system") {
    syncColabOneSystemReducedMotion();
  }
  colabOneMotionPreference.value = normalized;
  persistColabOneMotion(normalized, options?.fromStorage);
}

/**
 * Returns whether ColabOne should suppress/simplify UI motion based on the
 * in-app motion preference (defaults to "full" so Windows OS animation toggles
 * do not strip away button waves, shimmers, or smooth transitions unless the
 * user explicitly opts into "system" or "reduce").
 */
export function isColabOneReducedMotion(): boolean {
  const pref = colabOneMotionPreference.value;
  if (pref === "reduce") return true;
  if (pref === "system") return syncColabOneSystemReducedMotion();
  return false;
}

if (typeof window !== "undefined") {
  if (typeof window.matchMedia === "function") {
    try {
      const media = window.matchMedia(REDUCED_MOTION_QUERY);
      const onChange = (event: MediaQueryListEvent) => {
        systemReducedMotion.value = Boolean(event.matches);
      };
      if (typeof media.addEventListener === "function") {
        media.addEventListener("change", onChange);
      } else if (typeof media.addListener === "function") {
        media.addListener(onChange);
      }
    } catch {
      /* Ignore matchMedia listener errors in minimal test environments. */
    }
  }

  // Re-sync OS reduced-motion when returning to the app (WebView2 / RDP may
  // skip MediaQueryList change events after toggling Windows visual effects).
  window.addEventListener("focus", () => {
    syncColabOneSystemReducedMotion();
  });

  // Keep motion preference synchronized across the main window and companion windows.
  window.addEventListener("storage", (event) => {
    if (event.key !== COLABONE_STORAGE_KEYS.motion) return;
    const next = parseColabOneMotionPreference(event.newValue);
    if (next === colabOneMotionPreference.value) return;
    setColabOneMotionPreference(next, { fromStorage: true });
  });
}

if (typeof document !== "undefined") {
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      syncColabOneSystemReducedMotion();
    }
  });
}

watch(
  colabOneEffectiveMotion,
  (value) => {
    if (typeof document !== "undefined") {
      document.documentElement.dataset.motion = value;
    }
  },
  { immediate: true, flush: "sync" },
);
