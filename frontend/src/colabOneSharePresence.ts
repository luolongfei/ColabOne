import type {
  ColabOneWorkflowShareActivityKind,
  ColabOneWorkflowSharePresenceReport,
  ColabOneWorkflowSharePresenceState,
} from "./colabOneWorkflowShare";

export const COLABONE_SHARE_ACTIVE_HEARTBEAT_MS = 2500;
export const COLABONE_SHARE_BACKGROUND_HEARTBEAT_MS = 10000;
export const COLABONE_SHARE_IDLE_TIMEOUT_MS = 45000;
export const COLABONE_SHARE_MOUSEMOVE_THROTTLE_MS = 3000;
export const COLABONE_SHARE_SCROLL_THROTTLE_MS = 500;

export interface ColabOneShareGuestActivity {
  kind: ColabOneWorkflowShareActivityKind;
  workflowId?: string;
  label?: string;
}

export interface ColabOneSharePresenceTrackerOptions {
  report: (
    payload: ColabOneWorkflowSharePresenceReport,
    options?: { keepalive?: boolean },
  ) => Promise<boolean> | boolean | void;
  activeHeartbeatMs?: number;
  backgroundHeartbeatMs?: number;
  idleTimeoutMs?: number;
  tabId?: string;
  now?: () => number;
  isVisible?: () => boolean;
  isFocused?: () => boolean;
}

export interface ColabOneSharePresenceTracker {
  start: () => void;
  stop: (sendOffline?: boolean) => void;
  setActivity: (next: ColabOneShareGuestActivity) => void;
  flushNow: () => void;
  getState: () => ColabOneWorkflowSharePresenceState;
  getTabId: () => string;
}

function generateShareTabId(): string {
  try {
    if (
      typeof crypto !== "undefined" &&
      typeof crypto.getRandomValues === "function"
    ) {
      const bytes = new Uint8Array(6);
      crypto.getRandomValues(bytes);
      let hex = "";
      for (let i = 0; i < bytes.length; i += 1) {
        hex += bytes[i]!.toString(16).padStart(2, "0");
      }
      return `t_${hex}`;
    }
  } catch {
    // Fallback below
  }
  return `t_${Math.random().toString(36).slice(2, 12)}`;
}

export function createColabOneSharePresenceTracker(
  options: ColabOneSharePresenceTrackerOptions,
): ColabOneSharePresenceTracker {
  const tabId = (options.tabId || "").trim() || generateShareTabId();
  const activeHeartbeatMs = Math.max(
    500,
    Math.round(
      options.activeHeartbeatMs ?? COLABONE_SHARE_ACTIVE_HEARTBEAT_MS,
    ),
  );
  const backgroundHeartbeatMs = Math.max(
    activeHeartbeatMs,
    Math.round(
      options.backgroundHeartbeatMs ?? COLABONE_SHARE_BACKGROUND_HEARTBEAT_MS,
    ),
  );
  const idleTimeoutMs = Math.max(
    5000,
    Math.round(options.idleTimeoutMs ?? COLABONE_SHARE_IDLE_TIMEOUT_MS),
  );
  const nowFn = options.now ?? (() => Date.now());
  const readVisible =
    options.isVisible ??
    (() =>
      typeof document === "undefined"
        ? true
        : document.visibilityState !== "hidden" && !document.hidden);
  const readFocused =
    options.isFocused ??
    (() =>
      typeof document === "undefined" || typeof document.hasFocus !== "function"
        ? true
        : document.hasFocus());

  let running = false;
  let offlineSent = false;
  let inFlight = false;
  let pendingRefresh = false;
  let consecutiveFailures = 0;
  let lastInteractionAt = nowFn();
  let lastMouseMoveAt = 0;
  let lastScrollAt = 0;
  let lastSentState: ColabOneWorkflowSharePresenceState | null = null;
  let lastSentActivitySig = "";
  let heartbeatTimer: ReturnType<typeof setTimeout> | null = null;
  let activityTimer: ReturnType<typeof setTimeout> | null = null;
  let activity: ColabOneShareGuestActivity = { kind: "home" };

  function isBrowserOffline(): boolean {
    return typeof navigator !== "undefined" && navigator.onLine === false;
  }

  function clearHeartbeatTimer() {
    if (heartbeatTimer !== null) {
      clearTimeout(heartbeatTimer);
      heartbeatTimer = null;
    }
  }

  function clearActivityTimer() {
    if (activityTimer !== null) {
      clearTimeout(activityTimer);
      activityTimer = null;
    }
  }

  function computeState(): {
    state: ColabOneWorkflowSharePresenceState;
    visible: boolean;
    focused: boolean;
  } {
    const visible = Boolean(readVisible());
    if (!visible) {
      return { state: "background", visible: false, focused: false };
    }
    const focused = Boolean(readFocused());
    if (!focused) {
      return { state: "idle", visible: true, focused: false };
    }
    const idleFor = nowFn() - lastInteractionAt;
    if (idleFor >= idleTimeoutMs) {
      return { state: "idle", visible: true, focused: true };
    }
    return { state: "active", visible: true, focused: true };
  }

  function activitySig(a: ColabOneShareGuestActivity): string {
    return `${a.kind || ""}|${(a.workflowId || "").trim()}|${(a.label || "").trim()}`;
  }

  function buildPayload(
    overrideState?: ColabOneWorkflowSharePresenceState,
  ): ColabOneWorkflowSharePresenceReport {
    if (overrideState === "offline") {
      return {
        tab_id: tabId,
        state: "offline",
        visible: false,
        focused: false,
      };
    }
    const cur = computeState();
    const state = overrideState ?? cur.state;
    const visible = state === "background" ? false : cur.visible;
    const focused = state === "background" ? false : cur.focused;
    const wfId = (activity.workflowId || "").trim();
    const label = (activity.label || "").trim();
    return {
      tab_id: tabId,
      state,
      visible,
      focused,
      ...(activity.kind ? { activity_kind: activity.kind } : {}),
      ...(wfId ? { workflow_id: wfId } : {}),
      ...(label ? { activity: label } : {}),
    };
  }

  function computeNextDelayMs(): number {
    const cur = computeState();
    const baseDelay =
      cur.state === "background" ? backgroundHeartbeatMs : activeHeartbeatMs;
    if (consecutiveFailures <= 0) {
      return baseDelay;
    }
    const backedOff = Math.min(
      backgroundHeartbeatMs,
      activeHeartbeatMs * Math.pow(2, Math.min(consecutiveFailures, 4)),
    );
    return Math.max(baseDelay, backedOff);
  }

  function scheduleHeartbeat() {
    clearHeartbeatTimer();
    if (!running || offlineSent || inFlight || isBrowserOffline()) return;
    const delay = computeNextDelayMs();
    heartbeatTimer = setTimeout(() => {
      heartbeatTimer = null;
      if (!running || offlineSent) return;
      if (isBrowserOffline()) return;
      offlineSent = false;
      sendNow();
    }, delay);
  }

  function finishNonKeepaliveSend(ok: boolean) {
    inFlight = false;
    consecutiveFailures = ok ? 0 : consecutiveFailures + 1;
    if (!running || offlineSent) {
      pendingRefresh = false;
      return;
    }
    if (isBrowserOffline()) {
      pendingRefresh = false;
      clearHeartbeatTimer();
      return;
    }
    if (pendingRefresh) {
      pendingRefresh = false;
      sendNow();
      return;
    }
    scheduleHeartbeat();
  }

  function sendNow(opts?: {
    overrideState?: ColabOneWorkflowSharePresenceState;
    keepalive?: boolean;
  }) {
    const keepalive = Boolean(opts?.keepalive);
    if (!keepalive) {
      if (isBrowserOffline()) {
        clearHeartbeatTimer();
        return;
      }
      if (inFlight) {
        pendingRefresh = true;
        return;
      }
    }
    const payload = buildPayload(opts?.overrideState);
    lastSentState = payload.state;
    lastSentActivitySig = activitySig(activity);
    if (keepalive) {
      try {
        void Promise.resolve(options.report(payload, { keepalive: true })).catch(
          () => {},
        );
      } catch {
        // Ignore keepalive report errors during unload/hide
      }
      return;
    }

    clearHeartbeatTimer();
    inFlight = true;
    let result: Promise<boolean> | boolean | void;
    try {
      result = options.report(payload, { keepalive: false });
    } catch {
      finishNonKeepaliveSend(false);
      return;
    }
    if (
      result &&
      typeof (result as PromiseLike<boolean>).then === "function"
    ) {
      (result as Promise<boolean>)
        .then(
          (ok) => {
            finishNonKeepaliveSend(ok !== false);
          },
          () => {
            finishNonKeepaliveSend(false);
          },
        );
    } else {
      finishNonKeepaliveSend(result !== false);
    }
  }

  function sendTransitionIfChanged(force = false, keepalive = false) {
    if (!running) return;
    const cur = computeState();
    const sig = activitySig(activity);
    if (!force && cur.state === lastSentState && sig === lastSentActivitySig) {
      return;
    }
    offlineSent = false;
    sendNow({ keepalive });
    if (keepalive) {
      scheduleHeartbeat();
    }
  }

  function sendOfflineBeacon() {
    if (offlineSent) return;
    offlineSent = true;
    clearHeartbeatTimer();
    clearActivityTimer();
    sendNow({ overrideState: "offline", keepalive: true });
  }

  function onVisibilityChange() {
    if (!running) return;
    const visible = Boolean(readVisible());
    if (visible) {
      offlineSent = false;
      lastInteractionAt = nowFn();
      sendTransitionIfChanged(true, false);
      return;
    }
    // Use keepalive when entering hidden state so mobile browsers that suspend JS
    // immediately on app switch still flush the "background" status reliably.
    sendTransitionIfChanged(true, true);
  }

  function onFocus() {
    if (!running) return;
    offlineSent = false;
    lastInteractionAt = nowFn();
    sendTransitionIfChanged(true);
  }

  function onBlur() {
    if (!running) return;
    sendTransitionIfChanged(true);
  }

  function onUserInteraction() {
    if (!running) return;
    lastInteractionAt = nowFn();
    if (lastSentState !== "active" && readVisible()) {
      sendTransitionIfChanged(false);
    }
  }

  function onScrollOrWheel() {
    if (!running) return;
    const ts = nowFn();
    const needsWake = lastSentState !== "active" && readVisible();
    if (!needsWake && ts - lastScrollAt < COLABONE_SHARE_SCROLL_THROTTLE_MS) {
      return;
    }
    lastScrollAt = ts;
    lastInteractionAt = ts;
    if (needsWake) {
      sendTransitionIfChanged(false);
    }
  }

  function onOnline() {
    if (!running || offlineSent) return;
    consecutiveFailures = 0;
    lastInteractionAt = nowFn();
    sendNow();
  }

  function onOffline() {
    clearHeartbeatTimer();
  }

  function onMouseMove() {
    if (!running) return;
    const ts = nowFn();
    if (ts - lastMouseMoveAt < COLABONE_SHARE_MOUSEMOVE_THROTTLE_MS) {
      return;
    }
    lastMouseMoveAt = ts;
    lastInteractionAt = ts;
    if (lastSentState !== "active" && readVisible()) {
      sendTransitionIfChanged(false);
    }
  }

  function onPageHide(event?: PageTransitionEvent) {
    if (!running) return;
    // On iOS Safari / mobile browsers, switching apps can fire pagehide with
    // persisted=true (entering BFCache) rather than closing the tab. Report
    // "background" with keepalive instead of prematurely marking offline.
    if (event?.persisted) {
      clearHeartbeatTimer();
      clearActivityTimer();
      sendNow({ overrideState: "background", keepalive: true });
      return;
    }
    sendOfflineBeacon();
  }

  function onPageShow() {
    if (!running) return;
    offlineSent = false;
    lastInteractionAt = nowFn();
    sendTransitionIfChanged(true);
  }

  function bindEvents() {
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibilityChange);
    }
    if (typeof window !== "undefined") {
      window.addEventListener("focus", onFocus);
      window.addEventListener("blur", onBlur);
      window.addEventListener("pagehide", onPageHide);
      window.addEventListener("pageshow", onPageShow);
      window.addEventListener("pointerdown", onUserInteraction, {
        passive: true,
      });
      window.addEventListener("keydown", onUserInteraction, { passive: true });
      window.addEventListener("touchstart", onUserInteraction, {
        passive: true,
      });
      window.addEventListener("wheel", onScrollOrWheel, { passive: true });
      // scroll does not bubble; capture phase catches nested scroll containers (.co-share-scroll / drawers).
      window.addEventListener("scroll", onScrollOrWheel, {
        passive: true,
        capture: true,
      });
      window.addEventListener("mousemove", onMouseMove, { passive: true });
      window.addEventListener("online", onOnline);
      window.addEventListener("offline", onOffline);
    }
  }

  function unbindEvents() {
    if (typeof document !== "undefined") {
      document.removeEventListener("visibilitychange", onVisibilityChange);
    }
    if (typeof window !== "undefined") {
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("pagehide", onPageHide);
      window.removeEventListener("pageshow", onPageShow);
      window.removeEventListener("pointerdown", onUserInteraction);
      window.removeEventListener("keydown", onUserInteraction);
      window.removeEventListener("touchstart", onUserInteraction);
      window.removeEventListener("wheel", onScrollOrWheel);
      window.removeEventListener("scroll", onScrollOrWheel, true);
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    }
  }

  return {
    start() {
      if (running) return;
      running = true;
      offlineSent = false;
      pendingRefresh = false;
      consecutiveFailures = 0;
      lastInteractionAt = nowFn();
      bindEvents();
      sendNow();
    },
    stop(sendOffline = false) {
      if (!running) return;
      running = false;
      pendingRefresh = false;
      consecutiveFailures = 0;
      unbindEvents();
      clearHeartbeatTimer();
      clearActivityTimer();
      if (sendOffline) {
        sendOfflineBeacon();
      }
    },
    setActivity(next: ColabOneShareGuestActivity) {
      const normalized: ColabOneShareGuestActivity = {
        kind: next.kind || "home",
        ...(next.workflowId?.trim()
          ? { workflowId: next.workflowId.trim() }
          : {}),
        ...(next.label?.trim() ? { label: next.label.trim() } : {}),
      };
      if (activitySig(normalized) === activitySig(activity)) {
        return;
      }
      activity = normalized;
      if (!running || offlineSent) return;
      clearActivityTimer();
      activityTimer = setTimeout(() => {
        activityTimer = null;
        if (!running || offlineSent) return;
        sendTransitionIfChanged(true);
      }, 150);
    },
    flushNow() {
      if (!running) return;
      offlineSent = false;
      sendNow();
    },
    getState() {
      return computeState().state;
    },
    getTabId() {
      return tabId;
    },
  };
}
