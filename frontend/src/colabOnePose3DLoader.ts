export type ColabOnePose3DLoadFailureKind =
  | "stale_bundle"
  | "auth_expired"
  | "unsupported_browser"
  | "network"
  | "unknown";

export interface ColabOnePose3DLoadErrorInfo {
  kind: ColabOnePose3DLoadFailureKind;
  needsReload: boolean;
  detail: string;
}

export class ColabOnePose3DLoadError extends Error {
  readonly kind: ColabOnePose3DLoadFailureKind;
  readonly needsReload: boolean;
  readonly detail: string;
  readonly causeError: unknown;

  constructor(info: ColabOnePose3DLoadErrorInfo, causeError?: unknown) {
    super(info.detail || info.kind);
    this.name = "ColabOnePose3DLoadError";
    this.kind = info.kind;
    this.needsReload = info.needsReload;
    this.detail = info.detail;
    this.causeError = causeError;
  }
}

export interface ColabOnePose3DLoadOptions {
  retryDelayMs?: number;
  probeTimeoutMs?: number;
  stylesheetTimeoutMs?: number;
  isCancelled?: () => boolean;
  fetchFn?: typeof fetch;
  win?: Window;
  doc?: Document;
}

const DEFAULT_RETRY_DELAY_MS = 350;
const DEFAULT_PROBE_TIMEOUT_MS = 4000;
const DEFAULT_STYLESHEET_TIMEOUT_MS = 8000;
const MAX_PROBE_CANDIDATES = 4;

const POSE3D_ASSET_NAME_RE = /(?:ColabOnePose3DModal|vendor-three)/i;
const CSS_PRELOAD_URL_RE = /Unable to preload CSS for\s+([^\s"'<>]+)/i;
const DYNAMIC_IMPORT_URL_RE =
  /(?:Failed to fetch dynamically imported module|error loading dynamically imported module):\s*([^\s"'<>]+)/i;
const ENTRY_MODULE_SCRIPT_RE =
  /<script\b[^>]*\btype=["']module["'][^>]*\bsrc=["']([^"']+)["'][^>]*>|<script\b[^>]*\bsrc=["']([^"']+)["'][^>]*\btype=["']module["'][^>]*>/gi;

const pendingFailedCssUrls = new Set<string>();
let cssRetryCounter = 0;

export function resetColabOnePose3DLoaderState(): void {
  pendingFailedCssUrls.clear();
  cssRetryCounter = 0;
}

function getErrorMessage(err: unknown): string {
  if (err instanceof Error) return err.message || "";
  if (typeof err === "string") return err;
  return "";
}

function sanitizeErrorDetail(raw: string): string {
  const cleaned = raw
    .replace(/\?[^\s"'<>)]+/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned.slice(0, 140);
}

export function isColabOneSyntaxLoadError(err: unknown): boolean {
  if (err instanceof SyntaxError) return true;
  if (err && typeof err === "object" && (err as { name?: unknown }).name === "SyntaxError") {
    return true;
  }
  const msg = getErrorMessage(err);
  return /\bSyntaxError\b|Unexpected token|Unexpected identifier|Unexpected keyword/i.test(
    msg,
  );
}

function normalizeSameOriginAssetUrl(raw: string, baseHref: string, origin: string): string | null {
  if (!raw || !origin || origin === "null") return null;
  const trimmed = raw.trim().replace(/[),.;]+$/, "");
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed, baseHref);
    if (parsed.origin !== origin) return null;
    if (!parsed.pathname.startsWith("/assets/")) return null;
    parsed.search = "";
    parsed.hash = "";
    return parsed.href;
  } catch {
    return null;
  }
}

function extractUrlsFromErrors(
  errors: unknown[],
  baseHref: string,
  origin: string,
): { cssUrls: string[]; assetUrls: string[] } {
  const cssSet = new Set<string>();
  const assetSet = new Set<string>();
  for (const err of errors) {
    const msg = getErrorMessage(err);
    if (!msg) continue;

    const cssMatch = msg.match(CSS_PRELOAD_URL_RE);
    if (cssMatch?.[1]) {
      const norm = normalizeSameOriginAssetUrl(cssMatch[1], baseHref, origin);
      if (norm && norm.toLowerCase().endsWith(".css")) {
        cssSet.add(norm);
        assetSet.add(norm);
      }
    }

    const importMatch = msg.match(DYNAMIC_IMPORT_URL_RE);
    if (importMatch?.[1]) {
      const norm = normalizeSameOriginAssetUrl(importMatch[1], baseHref, origin);
      if (norm) {
        assetSet.add(norm);
      }
    }
  }
  return {
    cssUrls: Array.from(cssSet),
    assetUrls: Array.from(assetSet),
  };
}

function collectDomPose3DAssetUrls(doc: Document | undefined, baseHref: string, origin: string): string[] {
  if (!doc) return [];
  const found = new Set<string>();
  const links = doc.getElementsByTagName("link");
  for (let i = 0; i < links.length; i += 1) {
    const link = links[i];
    const href = link?.href || link?.getAttribute("href") || "";
    if (!href || !POSE3D_ASSET_NAME_RE.test(href)) continue;
    const norm = normalizeSameOriginAssetUrl(href, baseHref, origin);
    if (norm) found.add(norm);
  }
  return Array.from(found);
}

function getCurrentEntryScriptBasename(doc: Document | undefined, baseHref: string): string {
  if (!doc) return "";
  const scripts = doc.querySelectorAll<HTMLScriptElement>('script[type="module"][src]');
  for (let i = 0; i < scripts.length; i += 1) {
    const src = scripts[i]?.getAttribute("src") || scripts[i]?.src || "";
    if (!src) continue;
    try {
      const parsed = new URL(src, baseHref);
      const base = parsed.pathname.split("/").pop() || "";
      if (base.startsWith("index-") && base.endsWith(".js")) {
        return base;
      }
    } catch {
      // Ignore malformed script src
    }
  }
  return "";
}

function extractEntryScriptBasenameFromHtml(htmlText: string, baseHref: string): string {
  ENTRY_MODULE_SCRIPT_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = ENTRY_MODULE_SCRIPT_RE.exec(htmlText)) !== null) {
    const rawSrc = match[1] || match[2] || "";
    if (!rawSrc) continue;
    try {
      const parsed = new URL(rawSrc, baseHref);
      const base = parsed.pathname.split("/").pop() || "";
      if (base.startsWith("index-") && base.endsWith(".js")) {
        return base;
      }
    } catch {
      // Ignore malformed script src
    }
  }
  return "";
}

function removeMatchingStylesheetLinks(doc: Document, cleanHref: string, baseHref: string, origin: string): void {
  const links = Array.from(doc.getElementsByTagName("link"));
  for (const link of links) {
    if ((link.rel || "").toLowerCase() !== "stylesheet") continue;
    const norm = normalizeSameOriginAssetUrl(link.href || link.getAttribute("href") || "", baseHref, origin);
    if (norm === cleanHref) {
      link.remove();
    }
  }
}

function loadStylesheetWithoutCrossorigin(
  doc: Document,
  cleanHref: string,
  baseHref: string,
  origin: string,
  timeoutMs: number,
): Promise<boolean> {
  return new Promise<boolean>((resolve) => {
    removeMatchingStylesheetLinks(doc, cleanHref, baseHref, origin);
    const link = doc.createElement("link");
    link.rel = "stylesheet";
    // Intentionally omit crossOrigin so strict mobile WebKit / WebView engines
    // always send same-origin session cookies for auth-gated /assets/*.css.
    cssRetryCounter += 1;
    const retryUrl = new URL(cleanHref);
    retryUrl.searchParams.set("_co_retry", String(cssRetryCounter));
    link.href = retryUrl.href;

    let settled = false;
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      link.removeEventListener("load", onLoad);
      link.removeEventListener("error", onError);
      link.remove();
      resolve(false);
    }, timeoutMs);

    const onLoad = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      link.removeEventListener("load", onLoad);
      link.removeEventListener("error", onError);
      resolve(true);
    };

    const onError = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      link.removeEventListener("load", onLoad);
      link.removeEventListener("error", onError);
      link.remove();
      resolve(false);
    };

    link.addEventListener("load", onLoad);
    link.addEventListener("error", onError);
    (doc.head || doc.documentElement).appendChild(link);
  });
}

async function repairPendingStylesheets(
  doc: Document | undefined,
  baseHref: string,
  origin: string,
  timeoutMs: number,
): Promise<{ ok: boolean; failedUrl: string }> {
  if (!doc || pendingFailedCssUrls.size === 0) {
    return { ok: true, failedUrl: "" };
  }
  const urls = Array.from(pendingFailedCssUrls);
  for (const url of urls) {
    const loaded = await loadStylesheetWithoutCrossorigin(doc, url, baseHref, origin, timeoutMs);
    if (!loaded) {
      return { ok: false, failedUrl: url };
    }
    pendingFailedCssUrls.delete(url);
  }
  return { ok: true, failedUrl: "" };
}

async function fetchWithTimeout(
  fetchFn: typeof fetch,
  url: string,
  init: RequestInit,
  timeoutMs: number,
): Promise<Response> {
  const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    return await fetchFn(url, {
      ...init,
      ...(controller ? { signal: controller.signal } : {}),
    });
  } finally {
    if (timer !== null) {
      clearTimeout(timer);
    }
  }
}

export async function diagnoseColabOnePose3DLoadError(
  err: unknown,
  preloadErrors: unknown[] = [],
  options?: ColabOnePose3DLoadOptions,
): Promise<ColabOnePose3DLoadErrorInfo> {
  const allErrors = [err, ...preloadErrors];
  const detail = sanitizeErrorDetail(getErrorMessage(err));

  if (allErrors.some((item) => isColabOneSyntaxLoadError(item))) {
    return {
      kind: "unsupported_browser",
      needsReload: false,
      detail,
    };
  }

  const win = options?.win ?? (typeof window !== "undefined" ? window : undefined);
  const doc = options?.doc ?? (typeof document !== "undefined" ? document : undefined);
  const fetchFn = options?.fetchFn ?? (typeof fetch === "function" ? fetch : undefined);
  const timeoutMs = options?.probeTimeoutMs ?? DEFAULT_PROBE_TIMEOUT_MS;

  const protocol = win?.location?.protocol || "";
  const isHttpRuntime = protocol === "http:" || protocol === "https:";
  const origin = win?.location?.origin || "";
  const baseHref = win?.location?.href || "";

  if (!isHttpRuntime || !fetchFn || !origin || origin === "null") {
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      return { kind: "network", needsReload: false, detail };
    }
    return { kind: "unknown", needsReload: false, detail };
  }

  const { assetUrls: errorAssetUrls } = extractUrlsFromErrors(allErrors, baseHref, origin);
  const domAssetUrls = collectDomPose3DAssetUrls(doc, baseHref, origin);
  const candidates = Array.from(new Set([...errorAssetUrls, ...domAssetUrls])).slice(
    0,
    MAX_PROBE_CANDIDATES,
  );

  let sawNetworkFailure = false;
  if (candidates.length > 0) {
    const probeResults = await Promise.all(
      candidates.map(async (url) => {
        try {
          const res = await fetchWithTimeout(
            fetchFn,
            url,
            {
              method: "HEAD",
              credentials: "same-origin",
              cache: "no-store",
            },
            timeoutMs,
          );
          return { status: res.status, networkError: false };
        } catch {
          return { status: 0, networkError: true };
        }
      }),
    );

    if (probeResults.some((r) => r.status === 404 || r.status === 410)) {
      return { kind: "stale_bundle", needsReload: true, detail };
    }
    if (probeResults.some((r) => r.status === 401 || r.status === 403)) {
      return { kind: "auth_expired", needsReload: true, detail };
    }
    if (probeResults.some((r) => r.networkError || r.status >= 500)) {
      sawNetworkFailure = true;
    }
  }

  if (!sawNetworkFailure) {
    const entryPathname = win?.location?.pathname || "/";
    try {
      const res = await fetchWithTimeout(
        fetchFn,
        entryPathname,
        {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
        },
        timeoutMs,
      );
      if (res.status === 401 || res.status === 403) {
        return { kind: "auth_expired", needsReload: true, detail };
      }
      if (res.url) {
        try {
          const finalPath = new URL(res.url, baseHref).pathname;
          if (finalPath.startsWith("/_colabone_web/login")) {
            return { kind: "auth_expired", needsReload: true, detail };
          }
        } catch {
          // Ignore malformed response url
        }
      }
      if (res.status >= 500) {
        sawNetworkFailure = true;
      } else if (res.ok) {
        const currentEntry = getCurrentEntryScriptBasename(doc, baseHref);
        if (currentEntry) {
          const freshHtml = await res.text();
          const freshEntry = extractEntryScriptBasenameFromHtml(freshHtml, baseHref);
          if (freshEntry && freshEntry !== currentEntry) {
            return { kind: "stale_bundle", needsReload: true, detail };
          }
        }
      }
    } catch {
      sawNetworkFailure = true;
    }
  }

  if (sawNetworkFailure || (typeof navigator !== "undefined" && navigator.onLine === false)) {
    return { kind: "network", needsReload: false, detail };
  }

  return { kind: "unknown", needsReload: true, detail };
}

function delay(ms: number): Promise<void> {
  if (ms <= 0) return Promise.resolve();
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function colabOneLoadPose3DModule<T>(
  loader: () => Promise<T>,
  options?: ColabOnePose3DLoadOptions,
): Promise<T> {
  const win = options?.win ?? (typeof window !== "undefined" ? window : undefined);
  const doc = options?.doc ?? (typeof document !== "undefined" ? document : undefined);
  const retryDelayMs = options?.retryDelayMs ?? DEFAULT_RETRY_DELAY_MS;
  const stylesheetTimeoutMs =
    options?.stylesheetTimeoutMs ?? DEFAULT_STYLESHEET_TIMEOUT_MS;
  const isCancelled = options?.isCancelled ?? (() => false);
  const origin = win?.location?.origin || "";
  const baseHref = win?.location?.href || "";

  const recordPendingCssFromErrors = (errors: unknown[]) => {
    const { cssUrls } = extractUrlsFromErrors(errors, baseHref, origin);
    for (const u of cssUrls) {
      pendingFailedCssUrls.add(u);
    }
    return cssUrls;
  };

  const ensurePostLoadStylesheetsRepaired = async () => {
    if (pendingFailedCssUrls.size > 0) {
      const postRepair = await repairPendingStylesheets(
        doc,
        baseHref,
        origin,
        stylesheetTimeoutMs,
      );
      if (isCancelled()) {
        throw new Error("Cancelled");
      }
      if (!postRepair.ok) {
        throw new Error(`Unable to preload CSS for ${postRepair.failedUrl}`);
      }
    }
  };

  const capturedPreloadErrors: unknown[] = [];
  const onPreloadError = (ev: Event) => {
    const payload = (ev as Event & { payload?: unknown }).payload;
    if (payload !== undefined) {
      capturedPreloadErrors.push(payload);
      // Record failed CSS URLs immediately so cancellation mid-load never loses
      // track of a stylesheet poisoned in Vite's internal preload seen-set.
      const cssUrls = recordPendingCssFromErrors([payload]);
      if (cssUrls.length > 0) {
        // Let the module load while we repair its stylesheet before returning.
        // Vite 8.4 retries failed CSS at its original URL; re-entering that
        // preload can otherwise undo recovery through our cache-busted link.
        ev.preventDefault();
      }
    }
  };

  win?.addEventListener("vite:preloadError", onPreloadError);
  try {
    // If a previous attempt failed CSS preload, Vite's internal seen-set skips CSS
    // on retry; repair any pending stylesheets before re-entering loader().
    if (pendingFailedCssUrls.size > 0) {
      const preRepair = await repairPendingStylesheets(
        doc,
        baseHref,
        origin,
        stylesheetTimeoutMs,
      );
      if (isCancelled()) {
        throw new Error("Cancelled");
      }
      if (!preRepair.ok) {
        const cssErr = new Error(`Unable to preload CSS for ${preRepair.failedUrl}`);
        console.error("[ColabOne] Failed to load 3D mannequin workbench stylesheet:", cssErr);
        const info = await diagnoseColabOnePose3DLoadError(cssErr, capturedPreloadErrors, options);
        if (isCancelled()) throw new Error("Cancelled");
        throw new ColabOnePose3DLoadError(info, cssErr);
      }
    }

    try {
      const mod = await loader();
      if (isCancelled()) return mod;
      await ensurePostLoadStylesheetsRepaired();
      return mod;
    } catch (firstErr) {
      // Always record failed CSS URLs before checking cancellation so a future
      // open repairs Vite's poisoned seen-set instead of rendering unstyled UI.
      recordPendingCssFromErrors([firstErr]);
      if (isCancelled()) throw firstErr;

      if (isColabOneSyntaxLoadError(firstErr)) {
        console.error("[ColabOne] Failed to parse 3D mannequin workbench:", firstErr);
        const info = await diagnoseColabOnePose3DLoadError(
          firstErr,
          capturedPreloadErrors,
          options,
        );
        if (isCancelled()) throw firstErr;
        throw new ColabOnePose3DLoadError(info, firstErr);
      }

      let finalErr: unknown = firstErr;
      if (pendingFailedCssUrls.size > 0) {
        let repaired = await repairPendingStylesheets(
          doc,
          baseHref,
          origin,
          stylesheetTimeoutMs,
        );
        if (isCancelled()) throw firstErr;
        if (!repaired.ok && retryDelayMs > 0) {
          await delay(retryDelayMs);
          if (isCancelled()) throw firstErr;
          repaired = await repairPendingStylesheets(
            doc,
            baseHref,
            origin,
            stylesheetTimeoutMs,
          );
          if (isCancelled()) throw firstErr;
        }
        if (repaired.ok) {
          try {
            const mod = await loader();
            if (isCancelled()) return mod;
            await ensurePostLoadStylesheetsRepaired();
            return mod;
          } catch (retryErr) {
            recordPendingCssFromErrors([retryErr]);
            finalErr = retryErr;
          }
        } else {
          finalErr = new Error(`Unable to preload CSS for ${repaired.failedUrl}`);
        }
      } else {
        await delay(retryDelayMs);
        if (isCancelled()) throw firstErr;
        try {
          const mod = await loader();
          if (isCancelled()) return mod;
          await ensurePostLoadStylesheetsRepaired();
          return mod;
        } catch (retryErr) {
          recordPendingCssFromErrors([retryErr]);
          finalErr = retryErr;
        }
      }

      if (isCancelled()) throw finalErr;
      console.error("[ColabOne] Failed to load 3D mannequin workbench:", finalErr);
      const info = await diagnoseColabOnePose3DLoadError(
        finalErr,
        capturedPreloadErrors,
        options,
      );
      if (isCancelled()) throw finalErr;
      throw new ColabOnePose3DLoadError(info, finalErr);
    }
  } finally {
    win?.removeEventListener("vite:preloadError", onPreloadError);
  }
}
