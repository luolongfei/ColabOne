import {
  COLABONE_ACCOUNT_NOTE_MAX_LENGTH,
  COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS,
  type ColabOneSavedAccount,
} from "./types";

export type ColabOneAccountAvatarTone =
  | "blue"
  | "emerald"
  | "violet"
  | "amber"
  | "rose";

const AVATAR_TONES: readonly ColabOneAccountAvatarTone[] = [
  "blue",
  "emerald",
  "violet",
  "amber",
  "rose",
];

function fnv1aHash(seed: string): number {
  let hash = 0x811c9dc5;
  for (let i = 0; i < seed.length; i += 1) {
    hash ^= seed.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

/**
 * Computes a single-character monogram initial for a Google account avatar
 * without loading remote profile pictures (keeping Desktop and Web Console
 * strictly CSP-safe and offline-resilient).
 */
export function colabOneAccountAvatarInitial(
  account: Pick<ColabOneSavedAccount, "name" | "email"> | null | undefined,
): string {
  const candidates = [account?.name, account?.email];
  for (const raw of candidates) {
    const trimmed = String(raw ?? "").trim();
    if (!trimmed) continue;
    for (const ch of trimmed) {
      if (/[\p{L}\p{N}]/u.test(ch)) {
        return ch.toUpperCase();
      }
    }
  }
  return "G";
}

/**
 * Assigns a deterministic accent tone for a saved account's monogram avatar.
 */
export function colabOneAccountAvatarTone(
  account: Pick<ColabOneSavedAccount, "id" | "email"> | null | undefined,
): ColabOneAccountAvatarTone {
  const seed = String(account?.id || account?.email || "google").toLowerCase();
  return AVATAR_TONES[fnv1aHash(seed) % AVATAR_TONES.length];
}

/**
 * Produces a fixed-width non-identifying placeholder when Privacy Mode is
 * active so personal display names are never revealed in screenshots.
 */
export function colabOneMaskAccountDisplayName(name: string | null | undefined): string {
  const trimmed = String(name ?? "").trim();
  if (!trimmed) return "";
  const len = Array.from(trimmed).length;
  return "•".repeat(Math.max(3, Math.min(8, len)));
}

/**
 * Validates and trims a local custom note before sending it to the controller.
 */
export function validateColabOneAccountNote(raw: string): {
  valid: boolean;
  value: string;
  reason?: "control_chars" | "too_long";
} {
  const trimmed = String(raw ?? "").trim();
  if (!trimmed) {
    return { valid: true, value: "" };
  }
  for (const ch of trimmed) {
    const code = ch.codePointAt(0) ?? 0;
    if (code < 0x20 || code === 0x7f || (code >= 0x80 && code <= 0x9f)) {
      return { valid: false, value: trimmed, reason: "control_chars" };
    }
  }
  if (Array.from(trimmed).length > COLABONE_ACCOUNT_NOTE_MAX_LENGTH) {
    return { valid: false, value: trimmed, reason: "too_long" };
  }
  return { valid: true, value: trimmed };
}

export function resolveColabOneSavedAccountsMax(raw: unknown): number {
  const n = Number(raw);
  if (Number.isFinite(n) && n >= 1) {
    return Math.round(n);
  }
  return COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS;
}
