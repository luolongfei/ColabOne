import { ref, type Ref } from "vue";
import { isTransientIpcError, stripColabOneErrorPrefixes } from "./billing";

export type ColabOneToastKind = "success" | "error" | "warning" | "info";

export interface ColabOneToastInput {
  kind?: ColabOneToastKind;
  message?: string;
  resolveText?: () => string;
  durationMs?: number;
  dedupeKey?: string;
  group?: string;
  onDismiss?: () => void;
}

export interface ColabOneToastItem {
  id: number;
  kind: ColabOneToastKind;
  message: string;
  resolveText?: () => string;
  durationMs: number;
  remainingMs: number;
  paused: boolean;
  revision: number;
  dedupeKey: string;
  group?: string;
}

export interface ColabOneToastManager {
  items: Ref<ColabOneToastItem[]>;
  push: (input: ColabOneToastInput) => number | null;
  pause: (id: number) => void;
  resume: (id: number) => void;
  dismiss: (id: number) => void;
  dismissGroup: (group: string) => void;
  clear: () => void;
}

const PERSISTENT_ERROR_PATTERNS: readonly RegExp[] = [
  /^连接检查失败[：:]/,
  /^本地加密凭据库读写失败[：:]/,
  /^Google 授权(?:已失效|无法自动续期|令牌地址不受信任)/,
  /mygo:\s*runtime not found/i,
];

export const COLABONE_MODEL_DRAWER_MIN_WIDTH = 380;
export const COLABONE_MODEL_DRAWER_MAX_WIDTH = 720;
export const COLABONE_MODEL_DRAWER_GUTTER = 48;
export const COLABONE_MOBILE_FULL_DRAWER_BREAKPOINT = 560;
export const COLABONE_DRAWER_TOAST_TOP_FALLBACK_PX = 68;
/**
 * Stacking layer for passive toasts while an interactive transient popup
 * (Popover / Popconfirm / Dropdown / Select / DatePicker) is visibly open.
 * Stays strictly above every modal & drawer (1000..1160) and strictly below
 * every unified Ant Design popup (1175..1195) so passive toasts never block
 * menu clicks or deadlock on hover-pause over an open menu item.
 */
export const COLABONE_Z_INDEX_TOAST_UNDER_POPUP = 1165;
export const COLABONE_INTERACTIVE_POPUP_SELECTOR = [
  ".ant-popover",
  ".ant-dropdown",
  ".ant-select-dropdown",
  ".ant-picker-dropdown",
].join(", ");

export interface ColabOneToastHorizontalBounds {
  leftOffsetPx: number;
  rightOffsetPx: number;
}

export interface ColabOneOverlaySurfaceCandidate {
  kind: "modal" | "drawer";
  zIndex: number;
  domOrder: number;
  left: number;
  right: number;
  top: number;
  bottom: number;
  headerBottom?: number;
}

export interface ColabOneResolvedOverlayToastPlacement
  extends ColabOneToastHorizontalBounds {
  topOffsetPx: number;
}

const COLABONE_TOAST_MIN_SURFACE_WIDTH_PX = 320;
const COLABONE_TOAST_NARROW_TARGET_HALF_PX = 180;
const COLABONE_ANT_LEAVE_CLASS_RE =
  /\bant-[\w-]+-leave(?:-(?:active|to|prepare|start))?\b/;
const COLABONE_ANT_ENTER_CLASS_RE =
  /\bant-[\w-]+-(?:enter|appear)(?:-(?:active|to|prepare|start))?\b/;
const COLABONE_INTERACTIVE_POPUP_HIDDEN_RE =
  /\bant-(?:popover|dropdown|select-dropdown|picker-dropdown)-hidden\b/;

/**
 * Reports whether any user-opened interactive transient popup (Popover,
 * Popconfirm, Dropdown, Select menu, or DatePicker popup) is currently open
 * and interactive. Passive hover tooltips (.ant-tooltip) are excluded.
 */
export function hasColabOneVisibleInteractivePopup(
  doc?: Document | null,
  win?: Window | null,
): boolean {
  const targetWin = win ?? (typeof window !== "undefined" ? window : null);
  const targetDoc = doc ?? targetWin?.document ?? null;
  if (!targetWin || !targetDoc) return false;

  const popups = targetDoc.querySelectorAll<HTMLElement>(
    COLABONE_INTERACTIVE_POPUP_SELECTOR,
  );
  for (const el of popups) {
    const cls = typeof el.className === "string" ? el.className : "";
    if (
      COLABONE_INTERACTIVE_POPUP_HIDDEN_RE.test(cls) ||
      COLABONE_ANT_LEAVE_CLASS_RE.test(cls) ||
      el.getAttribute("data-co-safari-inert-popup") === "1"
    ) {
      continue;
    }
    const style = targetWin.getComputedStyle(el);
    if (
      style.display === "none" ||
      style.visibility === "hidden" ||
      style.pointerEvents === "none"
    ) {
      continue;
    }
    if (
      !COLABONE_ANT_ENTER_CLASS_RE.test(cls) &&
      Number.parseFloat(style.opacity || "1") <= 0.01
    ) {
      continue;
    }
    return true;
  }
  return false;
}

function clamp(min: number, value: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

/**
 * Selects the topmost visible interactive overlay surface (modal or drawer)
 * using effective CSS stacking order (`zIndex` descending, then DOM order descending).
 */
export function pickColabOneTopmostOverlaySurface(
  candidates: readonly ColabOneOverlaySurfaceCandidate[],
): ColabOneOverlaySurfaceCandidate | null {
  let best: ColabOneOverlaySurfaceCandidate | null = null;
  for (const item of candidates) {
    if (!item) continue;
    if (
      !Number.isFinite(item.left) ||
      !Number.isFinite(item.right) ||
      !Number.isFinite(item.top) ||
      !Number.isFinite(item.bottom)
    ) {
      continue;
    }
    if (item.right - item.left <= 0 || item.bottom - item.top <= 0) {
      continue;
    }
    if (
      !best ||
      item.zIndex > best.zIndex ||
      (item.zIndex === best.zIndex && item.domOrder > best.domOrder)
    ) {
      best = item;
    }
  }
  return best;
}

/**
 * Computes toast host placement (`leftOffsetPx`, `rightOffsetPx`, `topOffsetPx`)
 * centered over the given topmost overlay surface (modal or drawer).
 */
export function resolveColabOneOverlayToastPlacement(options: {
  surface: ColabOneOverlaySurfaceCandidate;
  viewportWidth: number;
  viewportHeight: number;
}): ColabOneResolvedOverlayToastPlacement {
  const safeVw =
    Number.isFinite(options.viewportWidth) && options.viewportWidth > 0
      ? Math.round(options.viewportWidth)
      : 1280;
  const safeVh =
    Number.isFinite(options.viewportHeight) && options.viewportHeight > 0
      ? Math.round(options.viewportHeight)
      : 800;

  const clampedLeft = clamp(0, options.surface.left, safeVw);
  const clampedRight = clamp(clampedLeft, options.surface.right, safeVw);
  const surfaceWidth = clampedRight - clampedLeft;

  let leftOffsetPx: number;
  let rightOffsetPx: number;
  if (
    surfaceWidth >= COLABONE_TOAST_MIN_SURFACE_WIDTH_PX ||
    surfaceWidth >= safeVw - 2
  ) {
    leftOffsetPx = Math.round(clampedLeft);
    rightOffsetPx = Math.max(0, Math.round(safeVw - clampedRight));
  } else {
    const center = (clampedLeft + clampedRight) / 2;
    const half = Math.min(safeVw / 2, COLABONE_TOAST_NARROW_TARGET_HALF_PX);
    const boxLeft = clamp(0, center - half, Math.max(0, safeVw - half * 2));
    const boxRight = clamp(boxLeft, boxLeft + half * 2, safeVw);
    leftOffsetPx = Math.round(boxLeft);
    rightOffsetPx = Math.max(0, Math.round(safeVw - boxRight));
  }

  const clampedTop = clamp(0, options.surface.top, safeVh);
  const clampedBottom = clamp(clampedTop, options.surface.bottom, safeVh);
  const headerBottom = options.surface.headerBottom;
  const rawTop =
    typeof headerBottom === "number" &&
    Number.isFinite(headerBottom) &&
    headerBottom > clampedTop &&
    headerBottom < clampedBottom
      ? Math.round(headerBottom + 10)
      : Math.round(Math.max(14, clampedTop + 14));

  const maxTop = Math.max(
    56,
    Math.min(safeVh - 80, Math.round(clampedBottom - 56)),
  );
  const topOffsetPx = clamp(14, rawTop, maxTop);

  return {
    leftOffsetPx,
    rightOffsetPx,
    topOffsetPx,
  };
}

function readEffectiveZIndex(el: Element | null, win: Window): number {
  let node: Element | null = el;
  while (node && node !== win.document.documentElement) {
    const z = win.getComputedStyle(node).zIndex;
    if (z && z !== "auto") {
      const parsed = Number.parseInt(z, 10);
      if (Number.isFinite(parsed)) {
        return parsed;
      }
    }
    node = node.parentElement;
  }
  return 0;
}

function isVisibleOverlayElement(
  el: HTMLElement | null,
  win: Window,
  checkPointerEvents = true,
): boolean {
  if (!el) return false;
  if (COLABONE_ANT_LEAVE_CLASS_RE.test(el.className)) return false;
  const style = win.getComputedStyle(el);
  if (style.display === "none" || style.visibility === "hidden") {
    return false;
  }
  if (checkPointerEvents && style.pointerEvents === "none") {
    return false;
  }
  if (Number.parseFloat(style.opacity || "1") <= 0.01) {
    return false;
  }
  return true;
}

function measureVisibleHeaderBottom(
  container: HTMLElement,
  selectors: string,
  win: Window,
): number | undefined {
  const header = container.querySelector<HTMLElement>(selectors);
  if (!header) return undefined;
  const style = win.getComputedStyle(header);
  if (
    style.display === "none" ||
    style.visibility === "hidden" ||
    style.pointerEvents === "none" ||
    Number.parseFloat(style.opacity || "1") <= 0.05
  ) {
    return undefined;
  }
  const rect = header.getBoundingClientRect();
  return rect.height > 0 ? rect.bottom : undefined;
}

function compareDomDocumentOrder(a: Node, b: Node): number {
  if (a === b) return 0;
  const pos = a.compareDocumentPosition(b);
  if (pos & 4) return -1; // DOCUMENT_POSITION_FOLLOWING -> a is before b
  if (pos & 2) return 1; // DOCUMENT_POSITION_PRECEDING -> a is after b
  return 0;
}

/**
 * Inspects the live DOM for the topmost visible modal or drawer surface so
 * ColabOneToastHost always aligns with the active foreground layer (e.g. a
 * centered modal opened above a right-docked drawer, or a right drawer above
 * the main workspace).
 */
export function measureColabOneTopmostOverlaySurface(
  doc?: Document | null,
  win?: Window | null,
): ColabOneOverlaySurfaceCandidate | null {
  const targetWin = win ?? (typeof window !== "undefined" ? window : null);
  const targetDoc = doc ?? targetWin?.document ?? null;
  if (!targetWin || !targetDoc) return null;

  const vw = targetWin.innerWidth || 1280;
  const vh = targetWin.innerHeight || 800;

  const entries: Array<{
    node: HTMLElement;
    candidate: Omit<ColabOneOverlaySurfaceCandidate, "domOrder">;
  }> = [];

  // 1. Ant Design Vue Modals (.ant-modal-wrap)
  const modalWraps = targetDoc.querySelectorAll<HTMLElement>(".ant-modal-wrap");
  for (const wrap of modalWraps) {
    if (!isVisibleOverlayElement(wrap, targetWin, false)) continue;
    const modal = wrap.querySelector<HTMLElement>(".ant-modal");
    const content = wrap.querySelector<HTMLElement>(".ant-modal-content");
    if (!modal || !content) continue;
    if (
      COLABONE_ANT_LEAVE_CLASS_RE.test(modal.className) ||
      !isVisibleOverlayElement(content, targetWin, true)
    ) {
      continue;
    }

    const entering = COLABONE_ANT_ENTER_CLASS_RE.test(modal.className);
    const contentRect = content.getBoundingClientRect();
    let left = contentRect.left;
    let right = contentRect.right;
    let top = contentRect.top;
    let bottom = contentRect.bottom;

    if (entering && modal.offsetWidth > 0 && modal.offsetHeight > 0) {
      const wrapRect = wrap.getBoundingClientRect();
      const availW = wrapRect.width || vw;
      const availH = wrapRect.height || vh;
      const w = Math.min(availW, modal.offsetWidth);
      const h = Math.min(availH, modal.offsetHeight);
      left = (wrapRect.left || 0) + (availW - w) / 2;
      right = left + w;
      const restingTop =
        wrap.classList.contains("ant-modal-centered") || modal.offsetTop <= 0
          ? Math.max(0, (availH - h) / 2)
          : modal.offsetTop;
      top = (wrapRect.top || 0) + restingTop;
      bottom = top + h;
    }

    if (right - left <= 0 || bottom - top <= 0) continue;
    const headerBottom = entering
      ? undefined
      : measureVisibleHeaderBottom(
          content,
          ".ant-modal-header, .co-gal-modal-header, .co-lightbox-header",
          targetWin,
        );

    entries.push({
      node: wrap,
      candidate: {
        kind: "modal",
        zIndex: readEffectiveZIndex(wrap, targetWin),
        left,
        right,
        top,
        bottom,
        headerBottom,
      },
    });
  }

  // 2. Built-in 3D Pose Studio Fullscreen Workbench Modal (.co-pose3d-backdrop)
  const poseBackdrops = targetDoc.querySelectorAll<HTMLElement>(
    ".co-pose3d-backdrop",
  );
  for (const backdrop of poseBackdrops) {
    if (!isVisibleOverlayElement(backdrop, targetWin)) continue;
    const dialog =
      backdrop.querySelector<HTMLElement>(".co-pose3d-dialog") ?? backdrop;
    const rect = dialog.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    const headerBottom = measureVisibleHeaderBottom(
      dialog,
      ".co-pose3d-header",
      targetWin,
    );
    entries.push({
      node: backdrop,
      candidate: {
        kind: "modal",
        zIndex: readEffectiveZIndex(backdrop, targetWin),
        left: rect.left,
        right: rect.right,
        top: rect.top,
        bottom: rect.bottom,
        headerBottom,
      },
    });
  }

  // 3. Ant Design Vue Drawers (.ant-drawer-open)
  const openDrawers = targetDoc.querySelectorAll<HTMLElement>(".ant-drawer-open");
  for (const drawer of openDrawers) {
    if (!isVisibleOverlayElement(drawer, targetWin, false)) continue;
    const wrapper = drawer.querySelector<HTMLElement>(
      ".ant-drawer-content-wrapper",
    );
    if (!wrapper || !isVisibleOverlayElement(wrapper, targetWin, false)) continue;
    const content = wrapper.querySelector<HTMLElement>(".ant-drawer-content");
    if (content && !isVisibleOverlayElement(content, targetWin, true)) continue;
    const entering = COLABONE_ANT_ENTER_CLASS_RE.test(wrapper.className);
    const rect = wrapper.getBoundingClientRect();

    let left = rect.left;
    let right = rect.right;
    let top = rect.top;
    let bottom = rect.bottom;

    if (entering && wrapper.offsetWidth > 0) {
      const w = Math.min(vw, wrapper.offsetWidth);
      const h = Math.min(vh, wrapper.offsetHeight || vh);
      if (drawer.classList.contains("ant-drawer-left")) {
        left = 0;
        right = w;
        top = 0;
        bottom = vh;
      } else if (drawer.classList.contains("ant-drawer-top")) {
        left = 0;
        right = vw;
        top = 0;
        bottom = h;
      } else if (drawer.classList.contains("ant-drawer-bottom")) {
        left = 0;
        right = vw;
        top = Math.max(0, vh - h);
        bottom = vh;
      } else {
        left = Math.max(0, vw - w);
        right = vw;
        top = 0;
        bottom = vh;
      }
    }

    if (right - left <= 0 || bottom - top <= 0) continue;
    const headerBottom = measureVisibleHeaderBottom(
      wrapper,
      ".ant-drawer-header",
      targetWin,
    );
    entries.push({
      node: drawer,
      candidate: {
        kind: "drawer",
        zIndex: readEffectiveZIndex(drawer, targetWin),
        left,
        right,
        top,
        bottom,
        headerBottom,
      },
    });
  }

  // 4. Mobile Fullscreen Log Overlay (#activity-panel.is-mobile-overlay)
  const mobileLog = targetDoc.querySelector<HTMLElement>(
    "#activity-panel.is-mobile-overlay",
  );
  if (mobileLog && isVisibleOverlayElement(mobileLog, targetWin)) {
    const rect = mobileLog.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) {
      const headerBottom = measureVisibleHeaderBottom(
        mobileLog,
        ".co-log-mobile-bar",
        targetWin,
      );
      entries.push({
        node: mobileLog,
        candidate: {
          kind: "drawer",
          zIndex: readEffectiveZIndex(mobileLog, targetWin),
          left: rect.left,
          right: rect.right,
          top: rect.top,
          bottom: rect.bottom,
          headerBottom,
        },
      });
    }
  }

  if (entries.length === 0) return null;

  entries.sort((a, b) => compareDomDocumentOrder(a.node, b.node));
  const candidates: ColabOneOverlaySurfaceCandidate[] = entries.map(
    (entry, idx) => ({
      ...entry.candidate,
      domOrder: idx,
    }),
  );
  return pickColabOneTopmostOverlaySurface(candidates);
}

/**
 * Computes the right-docked ModelDrawer width for a given viewport width.
 * Shared between ModelDrawer and the unified toast host so drawer-scoped
 * toasts stay centered strictly within the drawer panel across all viewports.
 */
export function computeColabOneModelDrawerWidth(viewportWidth: number): number {
  const safeViewport =
    Number.isFinite(viewportWidth) && viewportWidth > 0
      ? Math.round(viewportWidth)
      : 1280;
  if (safeViewport <= COLABONE_MOBILE_FULL_DRAWER_BREAKPOINT) {
    return safeViewport;
  }
  return Math.min(
    safeViewport,
    Math.min(
      COLABONE_MODEL_DRAWER_MAX_WIDTH,
      Math.max(
        COLABONE_MODEL_DRAWER_MIN_WIDTH,
        safeViewport - COLABONE_MODEL_DRAWER_GUTTER,
      ),
    ),
  );
}

/**
 * Resolves the active horizontal surface bounds (`leftOffsetPx`, `rightOffsetPx`)
 * for the floating toast host. When the right-hand overlay ModelDrawer is open,
 * toasts center within the drawer region (taking precedence over any inline
 * LogDrawer behind the backdrop). Otherwise they center over the main workspace.
 */
export function resolveColabOneToastHorizontalBounds(options: {
  viewportWidth: number;
  modelDrawerOpen: boolean;
  modelDrawerWidthPx?: number;
  inlineLogDrawerOpen: boolean;
  inlineLogDrawerWidthPx: number;
}): ColabOneToastHorizontalBounds {
  const safeViewport =
    Number.isFinite(options.viewportWidth) && options.viewportWidth > 0
      ? Math.round(options.viewportWidth)
      : 1280;

  if (options.modelDrawerOpen) {
    const rawDrawerWidth =
      options.modelDrawerWidthPx !== undefined &&
      Number.isFinite(options.modelDrawerWidthPx) &&
      options.modelDrawerWidthPx > 0
        ? Math.round(options.modelDrawerWidthPx)
        : computeColabOneModelDrawerWidth(safeViewport);
    const clampedDrawerWidth = Math.min(safeViewport, rawDrawerWidth);
    return {
      leftOffsetPx: Math.max(0, safeViewport - clampedDrawerWidth),
      rightOffsetPx: 0,
    };
  }

  if (options.inlineLogDrawerOpen) {
    const safeLogWidth =
      Number.isFinite(options.inlineLogDrawerWidthPx) &&
      options.inlineLogDrawerWidthPx > 0
        ? Math.min(
            Math.max(0, safeViewport - 160),
            Math.round(options.inlineLogDrawerWidthPx),
          )
        : 0;
    return {
      leftOffsetPx: 0,
      rightOffsetPx: safeLogWidth,
    };
  }

  return {
    leftOffsetPx: 0,
    rightOffsetPx: 0,
  };
}

/**
 * Classifies whether a raw backend/IPC error represents an ongoing
 * system-connectivity condition (persistent inline banner) rather than a
 * transient one-shot action/operation failure (auto-dismissing toast).
 */
export function isPersistentColabOneError(raw: unknown): boolean {
  const cleaned = stripColabOneErrorPrefixes(raw);
  if (!cleaned) return false;
  if (isTransientIpcError(cleaned)) return true;
  return PERSISTENT_ERROR_PATTERNS.some((pattern) => pattern.test(cleaned));
}

/**
 * Computes a comfortable reading window scaled by severity and message length.
 * Short confirmations disappear swiftly; longer actionable errors allow ample
 * reading time without lingering indefinitely.
 */
export function computeColabOneToastDuration(
  kind: ColabOneToastKind,
  text: string,
): number {
  const len = text.trim().length;
  switch (kind) {
    case "error":
      return clamp(6000, Math.round(4800 + len * 45), 10000);
    case "warning":
      return clamp(5500, Math.round(4500 + len * 45), 8500);
    case "info":
      return clamp(4200, Math.round(3500 + len * 40), 6500);
    case "success":
    default:
      return clamp(3200, Math.round(2800 + len * 35), 5000);
  }
}

export function resolveColabOneToastText(item: ColabOneToastItem): string {
  return item.resolveText ? item.resolveText() : item.message;
}

interface ToastRuntimeRecord {
  timer?: ReturnType<typeof setTimeout>;
  startedAt: number;
  onDismiss?: () => void;
  dismissed: boolean;
}

export function createColabOneToastManager(options?: {
  maxVisible?: number;
  now?: () => number;
}): ColabOneToastManager {
  const maxVisible = Math.max(1, options?.maxVisible ?? 3);
  const now = options?.now ?? (() => Date.now());
  const items = ref<ColabOneToastItem[]>([]);
  const records = new Map<number, ToastRuntimeRecord>();
  let nextId = 1;

  function clearTimer(id: number) {
    const rec = records.get(id);
    if (rec?.timer !== undefined) {
      clearTimeout(rec.timer);
      rec.timer = undefined;
    }
  }

  function schedule(id: number, delayMs: number) {
    clearTimer(id);
    const rec = records.get(id);
    if (!rec || rec.dismissed) return;
    const safeDelay = Math.max(0, Math.round(delayMs));
    rec.startedAt = now();
    if (safeDelay === 0) {
      dismiss(id);
      return;
    }
    rec.timer = setTimeout(() => {
      dismiss(id);
    }, safeDelay);
  }

  function dismiss(id: number) {
    clearTimer(id);
    const rec = records.get(id);
    records.delete(id);
    const idx = items.value.findIndex((item) => item.id === id);
    if (idx !== -1) {
      items.value = [
        ...items.value.slice(0, idx),
        ...items.value.slice(idx + 1),
      ];
    }
    if (rec && !rec.dismissed) {
      rec.dismissed = true;
      rec.onDismiss?.();
    }
  }

  function push(input: ColabOneToastInput): number | null {
    const kind: ColabOneToastKind = input.kind ?? "success";
    const resolved = (
      input.resolveText ? input.resolveText() : (input.message ?? "")
    ).trim();
    if (!resolved) return null;

    const durationMs =
      input.durationMs !== undefined &&
      Number.isFinite(input.durationMs) &&
      input.durationMs > 0
        ? Math.round(input.durationMs)
        : computeColabOneToastDuration(kind, resolved);
    const dedupeKey = input.dedupeKey || `${kind}:${resolved}`;

    const existing = items.value.find((item) => item.dedupeKey === dedupeKey);
    if (existing) {
      const updated: ColabOneToastItem = {
        ...existing,
        kind,
        message: input.message ?? resolved,
        resolveText: input.resolveText,
        durationMs,
        remainingMs: durationMs,
        revision: existing.revision + 1,
        group: input.group ?? existing.group,
      };
      items.value = items.value.map((item) =>
        item.id === existing.id ? updated : item,
      );
      const rec = records.get(existing.id);
      if (rec) {
        if (input.onDismiss) rec.onDismiss = input.onDismiss;
        if (!updated.paused) {
          schedule(existing.id, durationMs);
        } else {
          clearTimer(existing.id);
        }
      }
      return existing.id;
    }

    while (items.value.length >= maxVisible) {
      const evictCandidate =
        items.value.find((item) => !item.paused) ?? items.value[0];
      if (!evictCandidate) break;
      dismiss(evictCandidate.id);
    }

    const id = nextId++;
    const item: ColabOneToastItem = {
      id,
      kind,
      message: input.message ?? resolved,
      resolveText: input.resolveText,
      durationMs,
      remainingMs: durationMs,
      paused: false,
      revision: 1,
      dedupeKey,
      group: input.group,
    };
    records.set(id, {
      startedAt: now(),
      onDismiss: input.onDismiss,
      dismissed: false,
    });
    items.value = [...items.value, item];
    schedule(id, durationMs);
    return id;
  }

  function pause(id: number) {
    const item = items.value.find((entry) => entry.id === id);
    const rec = records.get(id);
    if (!item || !rec || item.paused) return;
    const elapsed = Math.max(0, now() - rec.startedAt);
    const remaining = Math.max(0, item.remainingMs - elapsed);
    clearTimer(id);
    items.value = items.value.map((entry) =>
      entry.id === id
        ? { ...entry, paused: true, remainingMs: remaining }
        : entry,
    );
  }

  function resume(id: number) {
    const item = items.value.find((entry) => entry.id === id);
    const rec = records.get(id);
    if (!item || !rec || !item.paused) return;
    if (item.remainingMs <= 0) {
      dismiss(id);
      return;
    }
    items.value = items.value.map((entry) =>
      entry.id === id ? { ...entry, paused: false } : entry,
    );
    schedule(id, item.remainingMs);
  }

  function dismissGroup(group: string) {
    const targets = items.value
      .filter((entry) => entry.group === group)
      .map((entry) => entry.id);
    for (const id of targets) {
      dismiss(id);
    }
  }

  function clear() {
    for (const id of Array.from(records.keys())) {
      clearTimer(id);
    }
    records.clear();
    items.value = [];
  }

  return {
    items,
    push,
    pause,
    resume,
    dismiss,
    dismissGroup,
    clear,
  };
}
