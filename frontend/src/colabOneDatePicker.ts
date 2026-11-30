import dayjs from "dayjs";
import customParseFormat from "dayjs/plugin/customParseFormat";
import { formatColabOneTodayLocalDate } from "./colabOneCuExpiry";

dayjs.extend(customParseFormat);

export interface ColabOneDateBoundsOptions {
  disableFuture?: boolean;
  minDate?: string;
  maxDate?: string;
  todayDate?: string;
}

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Validates and normalizes a strict YYYY-MM-DD calendar date (rejecting both
 * non-ISO formats and impossible calendar dates such as 2026-02-31).
 */
export function normalizeColabOneIsoDate(raw?: string | null): string {
  const s = typeof raw === "string" ? raw.trim() : "";
  if (!ISO_DATE_RE.test(s)) return "";
  const parsed = dayjs(s, "YYYY-MM-DD", true);
  return parsed.isValid() && parsed.format("YYYY-MM-DD") === s ? s : "";
}

/**
 * Validates whether raw is a non-empty date string strictly conforming to format,
 * preventing Ant Design Vue DatePicker from rendering "Invalid Date".
 */
export function isValidColabOneDateString(
  raw?: string | null,
  format = "YYYY-MM-DD",
): boolean {
  const s = typeof raw === "string" ? raw.trim() : "";
  if (!s) return false;
  if (format === "YYYY-MM-DD") {
    return normalizeColabOneIsoDate(s) !== "";
  }
  const parsed = dayjs(s, format, true);
  return parsed.isValid() && parsed.format(format) === s;
}

/**
 * Evaluates whether a YYYY-MM-DD calendar date should be disabled based on
 * minDate / maxDate / disableFuture bounds using pure calendar-date comparison
 * (immune to local clock hour/minute/timezone boundary drift).
 */
export function isColabOneDateDisabled(
  dateKey: string,
  options: ColabOneDateBoundsOptions = {},
): boolean {
  const cleanKey = normalizeColabOneIsoDate(dateKey);
  if (!cleanKey) return false;

  const minKey = normalizeColabOneIsoDate(options.minDate);
  if (minKey && cleanKey < minKey) {
    return true;
  }

  let effectiveMax = normalizeColabOneIsoDate(options.maxDate);
  if (options.disableFuture) {
    const todayKey =
      normalizeColabOneIsoDate(options.todayDate) ||
      formatColabOneTodayLocalDate();
    if (!effectiveMax || todayKey < effectiveMax) {
      effectiveMax = todayKey;
    }
  }

  if (effectiveMax && cleanKey > effectiveMax) {
    return true;
  }
  return false;
}

export function isColabOneCoarsePointer(): boolean {
  if (
    typeof window === "undefined" ||
    typeof window.matchMedia !== "function"
  ) {
    return false;
  }
  try {
    return window.matchMedia("(pointer: coarse)").matches;
  } catch {
    return false;
  }
}
