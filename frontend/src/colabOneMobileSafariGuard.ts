import { isColabOneDesktopRuntime } from "./colabOneWebConsole";

const COLABONE_FLOATING_POPUP_SELECTOR = [
  ".ant-select-dropdown",
  ".ant-dropdown",
  ".ant-popover",
  ".ant-popconfirm",
  ".ant-picker-dropdown",
].join(", ");

const COLABONE_HIDDEN_POPUP_CLASS_RE =
  /\b(?:ant-select-dropdown-hidden|ant-dropdown-hidden|ant-popover-hidden|ant-picker-dropdown-hidden|ant-[\w-]+-leave(?:-active|-to)?)\b/;

const COLABONE_NON_TEXT_INPUT_TYPES = new Set([
  "button",
  "checkbox",
  "color",
  "file",
  "hidden",
  "image",
  "radio",
  "range",
  "reset",
  "submit",
]);

const COLABONE_IGNORED_PORTAL_TAGS = new Set([
  "SCRIPT",
  "STYLE",
  "LINK",
  "META",
  "NOSCRIPT",
  "TEMPLATE",
]);

const COLABONE_SAFARI_INERT_ATTR = "data-co-safari-inert-popup";

export interface ColabOneMobileSafariGuard {
  dispose: () => void;
}

export interface ColabOneMobileSafariGuardOptions {
  win?: Window;
  doc?: Document;
  forceEnable?: boolean;
  isTouchEnvironment?: () => boolean;
}

export function isColabOneMobileSafariUserAgent(ua: string): boolean {
  const text = String(ua || "");
  if (!text) return false;
  // iOS/iPadOS browsers (Safari, Chrome iOS, Edge iOS, WeChat/WKWebView) all run WebKit.
  if (/\b(?:iPhone|iPad|iPod)\b/i.test(text)) return true;
  // Desktop Safari & iPadOS desktop-mode Safari.
  if (
    /\bSafari\//i.test(text) &&
    !/\b(?:Chrome|CriOS|Chromium|Edg|OPR|Firefox|FxiOS|Android)\b/i.test(text)
  ) {
    return true;
  }
  return false;
}

export function isColabOneEditableTextControl(node: unknown): boolean {
  if (!node || typeof node !== "object") return false;
  const el = node as Partial<HTMLInputElement & HTMLTextAreaElement & HTMLElement>;
  const tag = String(el.tagName || "").toUpperCase();
  if (el.disabled === true || el.readOnly === true) return false;
  if (tag === "TEXTAREA") return true;
  if (el.isContentEditable === true) return true;
  if (tag === "INPUT") {
    const rawType = String(
      el.type || el.getAttribute?.("type") || "text",
    ).trim().toLowerCase();
    return !COLABONE_NON_TEXT_INPUT_TYPES.has(rawType || "text");
  }
  return false;
}

export function isColabOneReadonlySelectSearchInput(node: unknown): boolean {
  if (!node || typeof node !== "object") return false;
  const el = node as Partial<HTMLInputElement>;
  if (String(el.tagName || "").toUpperCase() !== "INPUT") return false;
  if (!el.classList?.contains("ant-select-selection-search-input")) return false;
  return Boolean(el.readOnly || el.hasAttribute?.("readonly"));
}

function isHtmlElementLike(node: unknown): node is HTMLElement {
  if (!node || typeof node !== "object") return false;
  if (typeof HTMLElement !== "undefined") {
    return node instanceof HTMLElement;
  }
  const candidate = node as Partial<HTMLElement>;
  return typeof candidate.matches === "function" && Boolean(candidate.style);
}

function isWatchablePortalRoot(node: unknown): node is HTMLElement {
  if (!isHtmlElementLike(node)) return false;
  if (node.id === "app") return false;
  const tag = String(node.tagName || "").toUpperCase();
  if (COLABONE_IGNORED_PORTAL_TAGS.has(tag)) return false;
  // Ant Design Vue vc-trigger always mounts floating popups (Select, Dropdown,
  // Popover, Popconfirm, DatePicker) inside a body > div with inline
  // position: absolute. Skip AModal/ADrawer/Toast/3D overlay roots so 60fps
  // pinch-zoom/drag transforms inside modals & drawers emit zero mutations.
  if (
    node.style?.position === "absolute" ||
    node.matches?.(COLABONE_FLOATING_POPUP_SELECTOR) ||
    Boolean(node.querySelector?.(COLABONE_FLOATING_POPUP_SELECTOR))
  ) {
    return true;
  }
  return false;
}

export function isColabOnePopupElementHidden(el: HTMLElement): boolean {
  if (el.style?.display === "none") return true;
  if (
    el.style?.visibility === "hidden" &&
    el.getAttribute?.(COLABONE_SAFARI_INERT_ATTR) !== "1"
  ) {
    return true;
  }
  const cls = typeof el.className === "string" ? el.className : "";
  if (COLABONE_HIDDEN_POPUP_CLASS_RE.test(cls)) return true;
  return false;
}

/**
 * Identifies touch-first or mobile-width browsers while avoiding false positives
 * on desktop macOS Safari and desktop touchscreen laptops using a mouse.
 */
export function detectColabOneTouchOrMobileViewport(win: Window): boolean {
  let hasCoarsePointer = false;
  let hasFinePointer = false;
  let canHover = false;
  let isNarrowViewport = false;

  try {
    if (typeof win.matchMedia === "function") {
      hasCoarsePointer = win.matchMedia("(pointer: coarse)").matches;
      hasFinePointer = win.matchMedia("(pointer: fine)").matches;
      canHover = win.matchMedia("(hover: hover)").matches;
      isNarrowViewport = win.matchMedia("(max-width: 768px)").matches;
    }
  } catch {
    // Ignore matchMedia failures in minimal test environments.
  }

  if (hasCoarsePointer || isNarrowViewport) return true;

  const nav = win.navigator;
  const ua = String(nav?.userAgent || "");
  if (/\b(?:iPhone|iPad|iPod|Android)\b/i.test(ua)) return true;

  const touchPoints =
    nav && typeof nav.maxTouchPoints === "number" ? nav.maxTouchPoints : 0;
  // iPadOS Safari in "Request Desktop Website" mode reports Macintosh UA + multi-touch.
  if (/\bMacintosh\b/i.test(ua) && touchPoints > 1) return true;
  // Other touch-first devices that do not report a primary fine+hover desktop mouse.
  if (touchPoints > 0 && !(hasFinePointer && canHover)) return true;

  return false;
}

/**
 * Mitigates real iOS Safari / Apple WebKit mobile web quirks across Ant Design
 * Vue popups and 100dvh fixed-shell layouts:
 *
 * 1. Closed or leaving popups (`.ant-select-dropdown`, `.ant-dropdown`,
 *    `.ant-popover`, `.ant-popconfirm`, `.ant-picker-dropdown`) stay mounted in
 *    `document.body` portal containers while `v-show` toggles display. WebKit
 *    can retain a stale CoreAnimation compositing tile or hit-test region over
 *    buttons underneath. We observe ONLY non-`#app` `document.body` portal
 *    children (zero mutation overhead inside `#app`), enforce
 *    `pointer-events: none; visibility: hidden` on hidden popups (and disarm
 *    their outer portal wrapper once all popups inside it are hidden), and
 *    release overrides cleanly on reopen.
 * 2. Even when `html, body` use `overflow: hidden; height: 100dvh;`, iOS Safari
 *    scrolls the root layout viewport when inputs or bottom popups open and
 *    leaves `window.scrollY > 0` after closing, creating a blank strip ("余白")
 *    and misaligned hit-testing on fixed modals and buttons. On touch/mobile
 *    viewports we snap any root scroll drift back to (0, 0) once inputs blur or
 *    popups close.
 * 3. Blurs readonly `.ant-select-selection-search-input` after an `<ASelect>`
 *    closes on touch/mobile browsers (never on desktop keyboard sessions) so
 *    Safari releases the input session immediately.
 * 4. Dismisses detached body-portaled `<ASelect>` dropdowns when the user
 *    scrolls an ancestor modal/drawer/page container on mobile touch devices.
 */
export function installColabOneMobileSafariGuard(
  options: ColabOneMobileSafariGuardOptions = {},
): ColabOneMobileSafariGuard {
  const win =
    options.win ?? (typeof window !== "undefined" ? window : undefined);
  const doc =
    options.doc ?? (typeof document !== "undefined" ? document : undefined);

  if (!win || !doc || (!options.forceEnable && isColabOneDesktopRuntime())) {
    return { dispose() {} };
  }

  const targetWin = win;
  const targetDoc = doc;

  const isTouchEnv =
    options.isTouchEnvironment ??
    (() => detectColabOneTouchOrMobileViewport(targetWin));

  let disposed = false;
  let flushRaf: number | null = null;
  let flushTimer: ReturnType<typeof setTimeout> | null = null;
  let settleTimer: ReturnType<typeof setTimeout> | null = null;
  let lastPopupOpenAt = -Infinity;
  let lastUserScrollGestureAt = -Infinity;
  const popupVisibilityMap = new WeakMap<HTMLElement, boolean>();
  const portalObservers = new Map<HTMLElement, MutationObserver>();

  const nowMs = () =>
    typeof performance !== "undefined" && typeof performance.now === "function"
      ? performance.now()
      : Date.now();

  function cancelPendingFlush() {
    if (flushRaf !== null && typeof targetWin.cancelAnimationFrame === "function") {
      targetWin.cancelAnimationFrame(flushRaf);
      flushRaf = null;
    }
    if (flushTimer !== null) {
      clearTimeout(flushTimer);
      flushTimer = null;
    }
    if (settleTimer !== null) {
      clearTimeout(settleTimer);
      settleTimer = null;
    }
  }

  function resetRootScrollDrift() {
    if (disposed || !isTouchEnv()) return;
    const active = targetDoc.activeElement;
    if (isColabOneEditableTextControl(active)) {
      return;
    }
    const scale = targetWin.visualViewport?.scale;
    if (typeof scale === "number" && Number.isFinite(scale) && scale > 1.01) {
      return;
    }
    const htmlEl = targetDoc.documentElement;
    const bodyEl = targetDoc.body;
    const drifted =
      (typeof targetWin.scrollY === "number" && targetWin.scrollY !== 0) ||
      (typeof targetWin.scrollX === "number" && targetWin.scrollX !== 0) ||
      (htmlEl && (htmlEl.scrollTop !== 0 || htmlEl.scrollLeft !== 0)) ||
      (bodyEl && (bodyEl.scrollTop !== 0 || bodyEl.scrollLeft !== 0));
    if (drifted) {
      try {
        targetWin.scrollTo?.(0, 0);
      } catch {
        // Ignore in headless/non-scrolling environments.
      }
      if (htmlEl) {
        htmlEl.scrollTop = 0;
        htmlEl.scrollLeft = 0;
      }
      if (bodyEl) {
        bodyEl.scrollTop = 0;
        bodyEl.scrollLeft = 0;
      }
    }
  }

  function blurStaleReadonlySelectInput() {
    if (disposed || !isTouchEnv()) return;
    const active = targetDoc.activeElement as HTMLElement | null;
    if (!active || !isColabOneReadonlySelectSearchInput(active)) return;
    const openSelect = active.closest?.(".ant-select-open");
    if (!openSelect) {
      try {
        active.blur?.();
      } catch {
        // Ignore blur errors on detached nodes.
      }
    }
  }

  function scheduleSafariRepaintAndScrollReset(delayMs = 60, settleMs = 0) {
    if (disposed || !isTouchEnv()) return;
    cancelPendingFlush();
    const runFlush = () => {
      flushRaf = null;
      flushTimer = null;
      if (disposed) return;
      blurStaleReadonlySelectInput();
      resetRootScrollDrift();
      // Force WebKit to synchronize layout/hit-test geometry without altering
      // visual appearance or breaking position: fixed ancestors.
      if (targetDoc.body && typeof targetDoc.body.getBoundingClientRect === "function") {
        void targetDoc.body.getBoundingClientRect();
      }
    };
    const runSettle = () => {
      settleTimer = null;
      if (disposed) return;
      blurStaleReadonlySelectInput();
      resetRootScrollDrift();
    };
    if (typeof targetWin.requestAnimationFrame === "function") {
      flushRaf = targetWin.requestAnimationFrame(() => {
        flushRaf = null;
        if (disposed) return;
        blurStaleReadonlySelectInput();
        resetRootScrollDrift();
        if (delayMs > 0) {
          flushTimer = setTimeout(runFlush, delayMs);
        }
      });
    } else {
      flushTimer = setTimeout(runFlush, delayMs);
    }
    if (settleMs > delayMs) {
      settleTimer = setTimeout(runSettle, settleMs);
    }
  }

  function isAntdAbsolutePortalContainer(node: HTMLElement | null): boolean {
    return Boolean(
      node &&
        node.parentElement === targetDoc.body &&
        node.style?.position === "absolute" &&
        node.style?.top === "0px" &&
        node.style?.left === "0px" &&
        node.style?.width === "100%",
    );
  }

  function syncPortalContainerPointerEvents(container: HTMLElement) {
    if (!isAntdAbsolutePortalContainer(container)) return;
    let hasVisiblePopup = false;
    if (typeof container.querySelectorAll === "function") {
      const popupsInWrapper = container.querySelectorAll<HTMLElement>(
        COLABONE_FLOATING_POPUP_SELECTOR,
      );
      for (let i = 0; i < popupsInWrapper.length; i += 1) {
        if (!isColabOnePopupElementHidden(popupsInWrapper[i])) {
          hasVisiblePopup = true;
          break;
        }
      }
    }
    if (hasVisiblePopup) {
      if (container.style.pointerEvents === "none") {
        container.style.pointerEvents = "";
      }
    } else if (container.style.pointerEvents !== "none") {
      container.style.pointerEvents = "none";
    }
  }

  function syncAntdPortalWrapper(el: HTMLElement) {
    // Ant Design Vue vc-trigger mounts popups inside:
    // body > div[style="position: absolute; top: 0px; left: 0px; width: 100%;"] > div > .ant-*-dropdown.
    // Disable pointer-events on the outer wrapper ONLY when every popup inside
    // that wrapper is hidden/removed so an open sibling/nested popup never inherits none.
    let parent = el.parentElement;
    for (let depth = 0; parent && depth < 3; depth += 1) {
      if (isAntdAbsolutePortalContainer(parent)) {
        syncPortalContainerPointerEvents(parent);
        break;
      }
      parent = parent.parentElement;
    }
  }

  function syncPopupElementInertState(el: HTMLElement): boolean {
    const hidden = isColabOnePopupElementHidden(el);
    const prevHidden = popupVisibilityMap.get(el);
    popupVisibilityMap.set(el, hidden);

    if (hidden) {
      if (
        el.getAttribute(COLABONE_SAFARI_INERT_ATTR) !== "1" ||
        el.style.pointerEvents !== "none" ||
        el.style.visibility !== "hidden"
      ) {
        el.setAttribute(COLABONE_SAFARI_INERT_ATTR, "1");
        el.style.pointerEvents = "none";
        el.style.visibility = "hidden";
      }
      syncAntdPortalWrapper(el);
      return prevHidden === false;
    }

    if (prevHidden !== false) {
      lastPopupOpenAt = nowMs();
    }
    if (el.getAttribute(COLABONE_SAFARI_INERT_ATTR) === "1") {
      el.removeAttribute(COLABONE_SAFARI_INERT_ATTR);
      if (el.style.pointerEvents === "none") {
        el.style.pointerEvents = "";
      }
      if (el.style.visibility === "hidden") {
        el.style.visibility = "";
      }
    }
    syncAntdPortalWrapper(el);
    return false;
  }

  function scanPopups(root: ParentNode | null | undefined): boolean {
    if (!root) return false;
    let closedAny = false;
    if (
      isHtmlElementLike(root) &&
      root.matches?.(COLABONE_FLOATING_POPUP_SELECTOR)
    ) {
      if (syncPopupElementInertState(root)) {
        closedAny = true;
      }
    }
    if (typeof root.querySelectorAll !== "function") return closedAny;
    const nodes = root.querySelectorAll<HTMLElement>(
      COLABONE_FLOATING_POPUP_SELECTOR,
    );
    for (let i = 0; i < nodes.length; i += 1) {
      if (syncPopupElementInertState(nodes[i])) {
        closedAny = true;
      }
    }
    return closedAny;
  }

  function createPortalMutationHandler(portalRoot: HTMLElement) {
    return (mutations: MutationRecord[]) => {
      if (disposed) return;
      let closedAny = false;
      for (let i = 0; i < mutations.length; i += 1) {
        const m = mutations[i];
        if (m.type === "attributes" && isHtmlElementLike(m.target)) {
          const target = m.target;
          if (target.matches?.(COLABONE_FLOATING_POPUP_SELECTOR)) {
            if (syncPopupElementInertState(target)) {
              closedAny = true;
            }
          }
        } else if (m.type === "childList") {
          for (let j = 0; j < m.addedNodes.length; j += 1) {
            const node = m.addedNodes[j];
            if (!isHtmlElementLike(node)) continue;
            if (scanPopups(node)) closedAny = true;
          }
          for (let j = 0; j < m.removedNodes.length; j += 1) {
            const node = m.removedNodes[j];
            if (!isHtmlElementLike(node)) continue;
            if (
              node.matches?.(COLABONE_FLOATING_POPUP_SELECTOR) ||
              node.querySelector?.(COLABONE_FLOATING_POPUP_SELECTOR)
            ) {
              closedAny = true;
              syncPortalContainerPointerEvents(portalRoot);
            }
          }
        }
      }
      if (closedAny) {
        scheduleSafariRepaintAndScrollReset(80, 260);
      }
    };
  }

  function watchPortalRoot(portalRoot: HTMLElement): boolean {
    if (disposed || !isWatchablePortalRoot(portalRoot)) return false;
    const closedAny = scanPopups(portalRoot);
    if (portalObservers.has(portalRoot) || typeof MutationObserver === "undefined") {
      return closedAny;
    }
    const portalObserver = new MutationObserver(
      createPortalMutationHandler(portalRoot),
    );
    portalObserver.observe(portalRoot, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ["style", "class"],
    });
    portalObservers.set(portalRoot, portalObserver);
    return closedAny;
  }

  function unwatchPortalRoot(portalRoot: HTMLElement) {
    const existing = portalObservers.get(portalRoot);
    if (existing) {
      existing.disconnect();
      portalObservers.delete(portalRoot);
    }
  }

  let bodyObserver: MutationObserver | null = null;
  if (typeof MutationObserver !== "undefined" && targetDoc.body) {
    const existingChildren = targetDoc.body.children;
    if (existingChildren && typeof existingChildren.length === "number") {
      for (let i = 0; i < existingChildren.length; i += 1) {
        const child = existingChildren[i];
        if (isWatchablePortalRoot(child)) {
          watchPortalRoot(child);
        }
      }
    }
    // Observe ONLY direct childList additions/removals on document.body so high-frequency
    // style/class updates inside #app (3D canvas, progress bars, charts) emit zero mutations.
    bodyObserver = new MutationObserver((mutations) => {
      if (disposed) return;
      let closedAny = false;
      for (let i = 0; i < mutations.length; i += 1) {
        const m = mutations[i];
        if (m.type !== "childList") continue;
        for (let j = 0; j < m.addedNodes.length; j += 1) {
          const node = m.addedNodes[j];
          if (isWatchablePortalRoot(node)) {
            if (watchPortalRoot(node)) closedAny = true;
          }
        }
        for (let j = 0; j < m.removedNodes.length; j += 1) {
          const node = m.removedNodes[j];
          if (!isHtmlElementLike(node)) continue;
          unwatchPortalRoot(node);
          if (
            node.matches?.(COLABONE_FLOATING_POPUP_SELECTOR) ||
            node.querySelector?.(COLABONE_FLOATING_POPUP_SELECTOR)
          ) {
            closedAny = true;
          }
        }
      }
      if (closedAny) {
        scheduleSafariRepaintAndScrollReset(80, 260);
      }
    });
    bodyObserver.observe(targetDoc.body, {
      childList: true,
    });
  }

  function onFocusOut(event: FocusEvent) {
    if (disposed || !isTouchEnv()) return;
    const target = event.target as HTMLElement | null;
    if (!target) return;
    const tag = String(target.tagName || "").toUpperCase();
    if (
      tag === "INPUT" ||
      tag === "TEXTAREA" ||
      tag === "SELECT" ||
      target.isContentEditable
    ) {
      scheduleSafariRepaintAndScrollReset(120, 340);
    }
  }

  function onVisualViewportChange() {
    if (disposed || !isTouchEnv()) return;
    if (!isColabOneEditableTextControl(targetDoc.activeElement)) {
      scheduleSafariRepaintAndScrollReset(80, 280);
    }
  }

  function onUserScrollGesture(event: Event) {
    if (disposed || !isTouchEnv()) return;
    const target = event.target;
    if (
      isHtmlElementLike(target) &&
      target.closest?.(COLABONE_FLOATING_POPUP_SELECTOR)
    ) {
      return;
    }
    lastUserScrollGestureAt = nowMs();
  }

  function onContainerScroll(event: Event) {
    if (disposed || !isTouchEnv()) return;
    const now = nowMs();
    if (now - lastPopupOpenAt < 260) return;
    if (now - lastUserScrollGestureAt > 500) return;
    const target = event.target;
    if (!isHtmlElementLike(target)) return;
    // Allow scrolling inside the popup itself (e.g. long dropdown option list)
    // or inside an editable textarea.
    if (target.closest?.(COLABONE_FLOATING_POPUP_SELECTOR)) return;
    if (isColabOneEditableTextControl(target)) return;
    if (target === targetDoc.body || target === targetDoc.documentElement) return;
    const openSelects = targetDoc.querySelectorAll<HTMLElement>(".ant-select-open");
    if (openSelects.length === 0) return;
    let dismissedAny = false;
    for (let i = 0; i < openSelects.length; i += 1) {
      const sel = openSelects[i];
      if (!target.contains(sel)) continue;
      const input = sel.querySelector<HTMLElement>(
        ".ant-select-selection-search-input",
      );
      input?.blur?.();
      dismissedAny = true;
    }
    if (dismissedAny && typeof MouseEvent !== "undefined") {
      try {
        targetDoc.body?.dispatchEvent(
          new MouseEvent("mousedown", { bubbles: true, cancelable: true }),
        );
      } catch {
        // Ignore synthetic event dispatch errors.
      }
    }
  }

  targetDoc.addEventListener("focusout", onFocusOut, true);
  targetWin.addEventListener("touchmove", onUserScrollGesture, {
    capture: true,
    passive: true,
  });
  targetWin.addEventListener("wheel", onUserScrollGesture, {
    capture: true,
    passive: true,
  });
  targetWin.addEventListener("scroll", onContainerScroll, {
    capture: true,
    passive: true,
  });
  const vv = targetWin.visualViewport;
  vv?.addEventListener("resize", onVisualViewportChange);
  vv?.addEventListener("scroll", onVisualViewportChange);

  return {
    dispose() {
      if (disposed) return;
      disposed = true;
      cancelPendingFlush();
      bodyObserver?.disconnect();
      bodyObserver = null;
      for (const obs of portalObservers.values()) {
        obs.disconnect();
      }
      portalObservers.clear();
      targetDoc.removeEventListener("focusout", onFocusOut, true);
      targetWin.removeEventListener("touchmove", onUserScrollGesture, true);
      targetWin.removeEventListener("wheel", onUserScrollGesture, true);
      targetWin.removeEventListener("scroll", onContainerScroll, true);
      vv?.removeEventListener("resize", onVisualViewportChange);
      vv?.removeEventListener("scroll", onVisualViewportChange);
    },
  };
}
