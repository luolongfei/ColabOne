/**
 * Mobile touch swipe-right-to-close controller for right-docked drawers
 * (ComfyUI Param Drawer, Outputs Drawer, Model Drawer, Mobile Log Overlay).
 *
 * Designed to avoid fighting horizontal scrollers, sliders, text inputs,
 * segmented controls, or higher modals stacked above the drawer.
 */

import { isColabOneReducedMotion } from "./colabOneMotion";

export const COLABONE_DRAWER_SWIPE_EDGE_ZONE_PX = 44;
export const COLABONE_DRAWER_SWIPE_MAX_VIEWPORT_PX = 768;
export const COLABONE_DRAWER_SWIPE_VELOCITY_FRESH_MS = 90;

export interface ColabOneDrawerSwipeEvalInput {
  offsetX: number;
  velocityX: number;
  drawerWidth: number;
}

export function evaluateColabOneDrawerSwipeDismiss(
  input: ColabOneDrawerSwipeEvalInput,
): boolean {
  const offsetX = Math.max(0, Number.isFinite(input.offsetX) ? input.offsetX : 0);
  const vx = Number.isFinite(input.velocityX) ? input.velocityX : 0;
  const width =
    Number.isFinite(input.drawerWidth) && input.drawerWidth > 0
      ? input.drawerWidth
      : 390;

  const threshold = Math.min(112, Math.max(72, width * 0.28));
  return offsetX >= threshold || (offsetX >= 36 && vx >= 0.45);
}

export interface ColabOneDrawerSwipeConflictInput {
  isInsideInteractiveHorizontalControl: boolean;
  hasHigherVisibleModal: boolean;
  isFromLeftEdgeOrHeader: boolean;
  hasScrollableLeftAncestor: boolean;
}

export function shouldAllowColabOneDrawerSwipeStart(
  input: ColabOneDrawerSwipeConflictInput,
): boolean {
  if (input.hasHigherVisibleModal) return false;
  if (input.isInsideInteractiveHorizontalControl) return false;
  if (input.isFromLeftEdgeOrHeader) return true;
  return !input.hasScrollableLeftAncestor;
}

const HORIZONTAL_DRAG_CONTROL_SELECTOR = [
  "input",
  "textarea",
  "[contenteditable]:not([contenteditable='false'])",
  "[role='slider']",
  "[role='scrollbar']",
  "video",
  "audio",
  ".ant-input",
  ".ant-input-number",
  ".ant-slider",
  ".ant-segmented",
  ".ant-tabs-nav",
  ".co-pose-queue-scrollbar",
  "canvas",
  "[data-co-no-drawer-swipe='true']",
].join(", ");

const ANT_LEAVE_CLASS_RE = /\bant-[\w-]+-leave(?:-active|-to)?\b/;

export function isColabOneDrawerHorizontalDragControl(
  target: Element | null,
): boolean {
  if (!target || typeof target.closest !== "function") return false;
  return Boolean(target.closest(HORIZONTAL_DRAG_CONTROL_SELECTOR));
}

function isInsideDrawerHeader(target: Element | null, root: HTMLElement): boolean {
  if (!target) return false;
  const header = target.closest(".ant-drawer-header, .co-log-mobile-bar");
  return Boolean(header && root.contains(header));
}

function hasHorizontalScrollLeftAncestor(
  target: Element | null,
  stopAt: HTMLElement,
): boolean {
  let node: Element | null = target;
  while (node && node !== stopAt) {
    if (node instanceof HTMLElement) {
      const scrollableX = node.scrollWidth > node.clientWidth + 2;
      if (scrollableX && node.scrollLeft > 1) {
        return true;
      }
    }
    node = node.parentElement;
  }
  return false;
}

function isVisibleModalEl(el: HTMLElement | null, checkPointerEvents = true): boolean {
  if (!el) return false;
  if (ANT_LEAVE_CLASS_RE.test(el.className)) return false;
  const style = window.getComputedStyle(el);
  if (
    style.display === "none" ||
    style.visibility === "hidden" ||
    Number.parseFloat(style.opacity || "1") <= 0.01
  ) {
    return false;
  }
  if (checkPointerEvents && style.pointerEvents === "none") {
    return false;
  }
  const rect = el.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}

function hasVisibleModalAboveDrawer(): boolean {
  if (typeof document === "undefined") return false;
  const modalWraps = document.querySelectorAll<HTMLElement>(".ant-modal-wrap");
  for (const wrap of modalWraps) {
    if (!isVisibleModalEl(wrap, false)) continue;
    const modal = wrap.querySelector<HTMLElement>(".ant-modal");
    const content = wrap.querySelector<HTMLElement>(".ant-modal-content");
    if (
      modal &&
      content &&
      !ANT_LEAVE_CLASS_RE.test(modal.className) &&
      isVisibleModalEl(content, true)
    ) {
      return true;
    }
  }
  const customModals = document.querySelectorAll<HTMLElement>(
    '.co-pose3d-backdrop, [role="dialog"][aria-modal="true"]',
  );
  for (const el of customModals) {
    if (el.closest(".ant-drawer")) continue;
    if (isVisibleModalEl(el, true)) {
      return true;
    }
  }
  return false;
}

function prefersReducedMotion(): boolean {
  return isColabOneReducedMotion();
}

/**
 * Tracks post-close inline style cleanup timers per drawer wrapper so that:
 * 1) Detaching immediately on `open = false` does NOT snap a swiped-out drawer
 *    back to translateX(0) while AntD's leave transition is finishing; and
 * 2) Rapidly re-opening or touching the same drawer immediately cancels the
 *    pending cleanup and restores clean styles so the drawer never appears stuck off-screen.
 */
const pendingDismissCleanups = new WeakMap<HTMLElement, () => void>();

function cancelAndFlushPendingDismissCleanup(el: HTMLElement | null) {
  if (!el) return;
  const flush = pendingDismissCleanups.get(el);
  if (flush) {
    pendingDismissCleanups.delete(el);
    flush();
  }
}

export interface ColabOneDrawerSwipeBindOptions {
  getDrawerElement: () => HTMLElement | null;
  getMaskElement?: () => HTMLElement | null;
  canClose?: () => boolean;
  maxViewportWidth?: number;
  onClose: () => void;
}

/**
 * Attaches mobile touch swipe-right-to-close to a right-docked drawer element.
 * Returns a cleanup function that removes all listeners and resets inline styles.
 */
export function attachColabOneRightDrawerSwipe(
  options: ColabOneDrawerSwipeBindOptions,
): () => void {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return () => {};
  }

  const maxViewport =
    options.maxViewportWidth ?? COLABONE_DRAWER_SWIPE_MAX_VIEWPORT_PX;
  let activeEl: HTMLElement | null = null;
  let dismissingEl: HTMLElement | null = null;
  let settlingResetEl: HTMLElement | null = null;
  let tracking = false;
  let locked = false;
  let touchMoveBound = false;
  let startX = 0;
  let startY = 0;
  let prevX = 0;
  let prevTime = 0;
  let velocityX = 0;
  let currentOffsetX = 0;
  let fromEdgeOrHeader = false;
  let settleTimer: ReturnType<typeof setTimeout> | null = null;
  let reopenCheckRaf: number | null = null;

  function clearSettleTimer() {
    if (settleTimer !== null) {
      clearTimeout(settleTimer);
      settleTimer = null;
    }
  }

  function attachTouchMove() {
    if (touchMoveBound) return;
    touchMoveBound = true;
    document.addEventListener("touchmove", onTouchMove, { passive: false });
  }

  function detachTouchMove() {
    if (!touchMoveBound) return;
    touchMoveBound = false;
    document.removeEventListener("touchmove", onTouchMove);
  }

  function clearInlineStyles(
    el: HTMLElement | null,
    explicitMask?: HTMLElement | null,
  ) {
    if (!el) return;
    el.style.removeProperty("transform");
    el.style.removeProperty("transition");
    el.style.removeProperty("will-change");
    const mask = explicitMask !== undefined ? explicitMask : options.getMaskElement?.();
    if (mask) {
      mask.style.removeProperty("opacity");
      mask.style.removeProperty("transition");
    }
  }

  // If this drawer was just swiped closed and rapidly re-opened, clear any
  // leftover off-screen transform immediately so the open transition runs cleanly.
  cancelAndFlushPendingDismissCleanup(options.getDrawerElement());
  if (typeof window.requestAnimationFrame === "function") {
    reopenCheckRaf = window.requestAnimationFrame(() => {
      reopenCheckRaf = null;
      cancelAndFlushPendingDismissCleanup(options.getDrawerElement());
    });
  }

  function onTouchStart(event: TouchEvent) {
    if (window.innerWidth > maxViewport) return;
    if (event.touches.length !== 1) {
      if (tracking) resetGesture();
      return;
    }
    if (options.canClose && !options.canClose()) return;

    const drawerEl = options.getDrawerElement();
    if (!drawerEl) return;
    cancelAndFlushPendingDismissCleanup(drawerEl);
    const target = event.target instanceof Element ? event.target : null;
    if (!target || !drawerEl.contains(target)) return;

    const touch = event.touches[0];
    const rect = drawerEl.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const edgeStart =
      touch.clientX - rect.left <= COLABONE_DRAWER_SWIPE_EDGE_ZONE_PX;
    const headerStart = isInsideDrawerHeader(target, drawerEl);

    const allowed = shouldAllowColabOneDrawerSwipeStart({
      isInsideInteractiveHorizontalControl:
        isColabOneDrawerHorizontalDragControl(target),
      hasHigherVisibleModal: hasVisibleModalAboveDrawer(),
      isFromLeftEdgeOrHeader: edgeStart || headerStart,
      hasScrollableLeftAncestor: hasHorizontalScrollLeftAncestor(
        target,
        drawerEl,
      ),
    });
    if (!allowed) return;

    clearSettleTimer();
    settlingResetEl = null;
    activeEl = drawerEl;
    tracking = true;
    locked = false;
    fromEdgeOrHeader = edgeStart || headerStart;
    startX = touch.clientX;
    startY = touch.clientY;
    prevX = touch.clientX;
    prevTime = Date.now();
    velocityX = 0;
    currentOffsetX = 0;
    attachTouchMove();
  }

  function onTouchMove(event: TouchEvent) {
    if (!tracking || !activeEl) return;
    if (event.touches.length !== 1) {
      resetGesture();
      return;
    }

    const touch = event.touches[0];
    const dx = touch.clientX - startX;
    const dy = touch.clientY - startY;

    if (!locked) {
      if (!event.cancelable) {
        tracking = false;
        activeEl = null;
        detachTouchMove();
        return;
      }
      const minLockDx = fromEdgeOrHeader ? 12 : 18;
      const ratio = fromEdgeOrHeader ? 1.35 : 1.6;
      if (Math.abs(dy) > 12 && Math.abs(dy) >= Math.abs(dx)) {
        tracking = false;
        activeEl = null;
        detachTouchMove();
        return;
      }
      if (dx < minLockDx || dx <= Math.abs(dy) * ratio) {
        return;
      }
      locked = true;
      activeEl.style.transition = "none";
      activeEl.style.willChange = "transform";
      const mask = options.getMaskElement?.();
      if (mask) {
        mask.style.transition = "none";
      }
    }

    if (event.cancelable) {
      event.preventDefault();
    }

    const now = Date.now();
    const dt = Math.max(1, now - prevTime);
    if (dt <= 80) {
      velocityX = (touch.clientX - prevX) / dt;
    }
    prevX = touch.clientX;
    prevTime = now;

    const width = Math.max(1, activeEl.getBoundingClientRect().width);
    currentOffsetX = Math.max(0, Math.min(width, dx));
    activeEl.style.transform = `translate3d(${currentOffsetX}px, 0, 0)`;

    const mask = options.getMaskElement?.();
    if (mask) {
      const progress = Math.min(1, currentOffsetX / width);
      mask.style.opacity = String(Math.max(0, 1 - progress * 0.85));
    }
  }

  function resetGesture() {
    const el = activeEl;
    tracking = false;
    locked = false;
    currentOffsetX = 0;
    activeEl = null;
    detachTouchMove();
    if (!el) return;
    if (prefersReducedMotion()) {
      clearInlineStyles(el);
      return;
    }
    el.style.transition = "transform 180ms cubic-bezier(0.16, 1, 0.3, 1)";
    el.style.transform = "translate3d(0px, 0, 0)";
    const mask = options.getMaskElement?.();
    if (mask) {
      mask.style.transition = "opacity 180ms ease";
      mask.style.opacity = "1";
    }
    settlingResetEl = el;
    clearSettleTimer();
    settleTimer = setTimeout(() => {
      settleTimer = null;
      settlingResetEl = null;
      clearInlineStyles(el);
    }, 190);
  }

  function onTouchEnd() {
    if (!tracking) return;
    const wasLocked = locked;
    const el = activeEl;
    const finalOffset = currentOffsetX;
    const finalVelocity =
      Date.now() - prevTime <= COLABONE_DRAWER_SWIPE_VELOCITY_FRESH_MS
        ? velocityX
        : 0;

    tracking = false;
    locked = false;
    currentOffsetX = 0;
    activeEl = null;
    detachTouchMove();

    if (!wasLocked || !el) return;

    const width = Math.max(1, el.getBoundingClientRect().width);
    const shouldClose = evaluateColabOneDrawerSwipeDismiss({
      offsetX: finalOffset,
      velocityX: finalVelocity,
      drawerWidth: width,
    });

    if (!shouldClose) {
      activeEl = el;
      locked = true;
      resetGesture();
      return;
    }

    if (prefersReducedMotion()) {
      clearInlineStyles(el);
      options.onClose();
      return;
    }

    el.style.transition = "transform 150ms cubic-bezier(0.32, 0.72, 0, 1)";
    el.style.transform = `translate3d(${Math.round(width)}px, 0, 0)`;
    const mask = options.getMaskElement?.() ?? null;
    if (mask) {
      mask.style.transition = "opacity 150ms ease";
      mask.style.opacity = "0";
    }
    dismissingEl = el;
    settlingResetEl = null;
    clearSettleTimer();
    let postCloseTimer: ReturnType<typeof setTimeout> | null = null;
    const flushDismissCleanup = () => {
      clearSettleTimer();
      if (postCloseTimer !== null) {
        clearTimeout(postCloseTimer);
        postCloseTimer = null;
      }
      if (pendingDismissCleanups.get(el) === flushDismissCleanup) {
        pendingDismissCleanups.delete(el);
      }
      if (dismissingEl === el) {
        dismissingEl = null;
      }
      clearInlineStyles(el, mask);
    };
    pendingDismissCleanups.set(el, flushDismissCleanup);
    settleTimer = setTimeout(() => {
      settleTimer = null;
      postCloseTimer = setTimeout(() => {
        postCloseTimer = null;
        if (pendingDismissCleanups.get(el) === flushDismissCleanup) {
          pendingDismissCleanups.delete(el);
        }
        if (dismissingEl === el) {
          dismissingEl = null;
        }
        clearInlineStyles(el, mask);
      }, 320);
      options.onClose();
    }, 150);
  }

  document.addEventListener("touchstart", onTouchStart, { passive: true });
  document.addEventListener("touchend", onTouchEnd, { passive: true });
  document.addEventListener("touchcancel", resetGesture, { passive: true });

  return () => {
    if (reopenCheckRaf !== null && typeof window.cancelAnimationFrame === "function") {
      window.cancelAnimationFrame(reopenCheckRaf);
      reopenCheckRaf = null;
    }
    const wasSettlingDismiss = settleTimer !== null && dismissingEl !== null;
    clearSettleTimer();
    detachTouchMove();
    document.removeEventListener("touchstart", onTouchStart);
    document.removeEventListener("touchend", onTouchEnd);
    document.removeEventListener("touchcancel", resetGesture);
    if (wasSettlingDismiss && dismissingEl) {
      cancelAndFlushPendingDismissCleanup(dismissingEl);
    }
    const targetEl = activeEl ?? settlingResetEl ?? options.getDrawerElement();
    if (targetEl && targetEl !== dismissingEl && !pendingDismissCleanups.has(targetEl)) {
      clearInlineStyles(targetEl);
    }
    activeEl = null;
    dismissingEl = null;
    settlingResetEl = null;
  };
}
