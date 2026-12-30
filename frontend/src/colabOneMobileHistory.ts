import { isColabOneDesktopRuntime } from "./colabOneWebConsole";

/**
 * LIFO browser-history back-navigation stack for mobile & web overlays
 * (photo lightboxes, output gallery, full-screen drawers, 3D pose workbench).
 *
 * When a web user opens an overlay and triggers Android Back / iOS swipe-back,
 * the topmost overlay closes cleanly instead of leaving the web app.
 * Returning `false` from `onBack` consumes the Back press internally (for
 * example closing a nested confirm popover or deferring while busy) and
 * automatically restores the overlay's history guard with the same release handle.
 * Closing an overlay programmatically (close button, Escape, pull-down, swipe)
 * cleanly unwinds its synthetic history state without leaving stale entries,
 * even across rapid close-then-reopen sequences while an async `history.go(-n)`
 * is still settling.
 */

export interface ColabOneHistoryLike {
  readonly state: unknown;
  pushState: (data: unknown, unused: string, url?: string | URL | null) => void;
  go: (delta?: number) => void;
}

export interface ColabOneHistoryWindowLike {
  history: ColabOneHistoryLike;
  location: { href: string };
  addEventListener: (type: "popstate", listener: () => void) => void;
  removeEventListener: (type: "popstate", listener: () => void) => void;
}

export type ColabOneOverlayBackHandler = () => boolean | void;

interface OverlayHistoryEntry {
  id: number;
  onBack: ColabOneOverlayBackHandler;
  closedByPop: boolean;
  pendingPush: boolean;
  released: boolean;
}

export interface ColabOneOverlayHistoryController {
  register: (onBack: ColabOneOverlayBackHandler) => () => void;
  activeCount: () => number;
  pendingHistoryCount: () => number;
  flushNow: () => void;
  dispose: () => void;
}

const OVERLAY_STATE_KEY = "__coOverlayId";
const INTERNAL_GO_FALLBACK_MS = 250;

function readOverlayIdFromState(state: unknown): number {
  if (!state || typeof state !== "object") return 0;
  const raw = (state as Record<string, unknown>)[OVERLAY_STATE_KEY];
  return typeof raw === "number" && Number.isFinite(raw) && raw > 0 ? raw : 0;
}

export function createColabOneOverlayHistoryController(options?: {
  win?: ColabOneHistoryWindowLike | null;
  enabled?: () => boolean;
  scheduleMicrotask?: (fn: () => void) => void;
}): ColabOneOverlayHistoryController {
  const win =
    options?.win !== undefined
      ? options.win
      : typeof window !== "undefined"
        ? (window as unknown as ColabOneHistoryWindowLike)
        : null;
  const isEnabled =
    options?.enabled ?? (() => !isColabOneDesktopRuntime());
  const schedule =
    options?.scheduleMicrotask ??
    ((fn: () => void) => {
      if (typeof queueMicrotask === "function") {
        queueMicrotask(fn);
      } else {
        Promise.resolve().then(fn);
      }
    });

  let nextId = 1;
  let bound = false;
  let flushScheduled = false;
  let internalGoInFlight = 0;
  let inPopState = false;
  let goFallbackTimer: ReturnType<typeof setTimeout> | null = null;
  const activeStack: OverlayHistoryEntry[] = [];
  const pushedHistoryIds: number[] = [];
  const popRegisteredEntries = new Set<OverlayHistoryEntry>();

  function clearGoFallbackTimer() {
    if (goFallbackTimer !== null) {
      clearTimeout(goFallbackTimer);
      goFallbackTimer = null;
    }
  }

  function pushOverlayState(entry: OverlayHistoryEntry): boolean {
    if (!win) return false;
    const baseState =
      win.history.state &&
      typeof win.history.state === "object" &&
      !Array.isArray(win.history.state)
        ? { ...(win.history.state as Record<string, unknown>) }
        : {};
    baseState[OVERLAY_STATE_KEY] = entry.id;
    try {
      win.history.pushState(baseState, "", win.location.href);
    } catch {
      return false;
    }
    entry.pendingPush = false;
    entry.closedByPop = false;
    pushedHistoryIds.push(entry.id);
    return true;
  }

  function flushPendingPushes() {
    if (internalGoInFlight > 0) return;
    for (let i = 0; i < activeStack.length; i += 1) {
      const entry = activeStack[i];
      if (!entry.pendingPush) continue;
      entry.id = nextId++;
      if (!pushOverlayState(entry)) {
        activeStack.splice(i, 1);
        i -= 1;
      }
    }
  }

  function hasOrphanedTopHistoryEntry(): boolean {
    if (pushedHistoryIds.length === 0) return false;
    const topId = pushedHistoryIds[pushedHistoryIds.length - 1];
    return !activeStack.some((item) => !item.pendingPush && item.id === topId);
  }

  function armGoFallbackTimer() {
    clearGoFallbackTimer();
    goFallbackTimer = setTimeout(() => {
      goFallbackTimer = null;
      if (internalGoInFlight > 0) {
        internalGoInFlight = 0;
        flushPendingPushes();
        if (hasOrphanedTopHistoryEntry()) {
          scheduleHistoryUnwind();
        }
      }
    }, INTERNAL_GO_FALLBACK_MS);
  }

  function flushHistoryUnwind() {
    flushScheduled = false;
    if (!win || pushedHistoryIds.length === 0) return;
    if (internalGoInFlight > 0) return;

    const activeIdSet = new Set(
      activeStack.filter((item) => !item.pendingPush).map((item) => item.id),
    );
    let popCount = 0;
    while (
      pushedHistoryIds.length > 0 &&
      !activeIdSet.has(pushedHistoryIds[pushedHistoryIds.length - 1])
    ) {
      pushedHistoryIds.pop();
      popCount += 1;
    }
    if (popCount > 0) {
      internalGoInFlight += 1;
      armGoFallbackTimer();
      try {
        win.history.go(-popCount);
      } catch {
        internalGoInFlight = Math.max(0, internalGoInFlight - 1);
        if (internalGoInFlight === 0) {
          clearGoFallbackTimer();
          flushPendingPushes();
        }
      }
    }
  }

  function scheduleHistoryUnwind() {
    if (flushScheduled) return;
    flushScheduled = true;
    schedule(flushHistoryUnwind);
  }

  function onPopState() {
    if (!win) return;
    inPopState = true;
    popRegisteredEntries.clear();
    try {
      const currentId = readOverlayIdFromState(win.history.state);

      // Trim our mirror of browser history entries above currentId.
      while (
        pushedHistoryIds.length > 0 &&
        pushedHistoryIds[pushedHistoryIds.length - 1] > currentId
      ) {
        pushedHistoryIds.pop();
      }

      const wasInternalGo = internalGoInFlight > 0;
      if (wasInternalGo) {
        internalGoInFlight -= 1;
        if (internalGoInFlight === 0) {
          clearGoFallbackTimer();
        }
      }

      const toClose: OverlayHistoryEntry[] = [];
      for (let i = activeStack.length - 1; i >= 0; i -= 1) {
        const item = activeStack[i];
        if (!item.pendingPush && item.id > currentId) {
          const [removed] = activeStack.splice(i, 1);
          removed.closedByPop = true;
          toClose.push(removed);
        }
      }

      const vetoedEntries: OverlayHistoryEntry[] = [];
      for (const entry of toClose) {
        try {
          const result = entry.onBack();
          if (result === false && !entry.released) {
            vetoedEntries.push(entry);
          }
        } catch {
          // Isolate overlay callback errors.
        }
      }

      // Insert vetoed overlays BEFORE any child overlays synchronously registered
      // inside a vetoing `onBack()`, preserving strict [parent, child] LIFO order.
      const firstNewIdx = activeStack.findIndex((item) =>
        popRegisteredEntries.has(item),
      );
      let insertIdx = firstNewIdx >= 0 ? firstNewIdx : activeStack.length;

      // Re-push any overlays that consumed Back internally (bottom-to-top order).
      for (let i = vetoedEntries.length - 1; i >= 0; i -= 1) {
        const entry = vetoedEntries[i];
        entry.id = nextId++;
        entry.closedByPop = false;
        if (internalGoInFlight > 0) {
          entry.pendingPush = true;
          activeStack.splice(insertIdx, 0, entry);
          insertIdx += 1;
        } else if (pushOverlayState(entry)) {
          activeStack.splice(insertIdx, 0, entry);
          insertIdx += 1;
        }
      }
    } finally {
      inPopState = false;
      popRegisteredEntries.clear();
    }

    if (internalGoInFlight === 0) {
      flushPendingPushes();
      if (hasOrphanedTopHistoryEntry()) {
        scheduleHistoryUnwind();
      }
    }
  }

  function ensureBound() {
    if (bound || !win) return;
    bound = true;
    win.addEventListener("popstate", onPopState);
  }

  function register(onBack: ColabOneOverlayBackHandler): () => void {
    if (
      !win ||
      !isEnabled() ||
      typeof win.history?.pushState !== "function" ||
      typeof win.history?.go !== "function"
    ) {
      return () => {};
    }

    ensureBound();

    const id = nextId++;
    const entry: OverlayHistoryEntry = {
      id,
      onBack,
      closedByPop: false,
      pendingPush: false,
      released: false,
    };

    if (internalGoInFlight > 0 || inPopState) {
      entry.pendingPush = true;
      activeStack.push(entry);
      if (inPopState) {
        popRegisteredEntries.add(entry);
      }
    } else {
      if (!pushOverlayState(entry)) {
        return () => {};
      }
      activeStack.push(entry);
    }

    return () => {
      if (entry.released) return;
      entry.released = true;
      popRegisteredEntries.delete(entry);
      const idx = activeStack.indexOf(entry);
      if (idx >= 0) {
        activeStack.splice(idx, 1);
      }
      if (!entry.closedByPop && !entry.pendingPush) {
        scheduleHistoryUnwind();
      }
    };
  }

  function dispose() {
    clearGoFallbackTimer();
    if (bound && win) {
      win.removeEventListener("popstate", onPopState);
      bound = false;
    }
    activeStack.length = 0;
    pushedHistoryIds.length = 0;
    popRegisteredEntries.clear();
    internalGoInFlight = 0;
    inPopState = false;
    flushScheduled = false;
  }

  return {
    register,
    activeCount: () => activeStack.length,
    pendingHistoryCount: () => pushedHistoryIds.length,
    flushNow: flushHistoryUnwind,
    dispose,
  };
}

let sharedController: ColabOneOverlayHistoryController | null = null;

export function getColabOneOverlayHistory(): ColabOneOverlayHistoryController {
  if (!sharedController) {
    sharedController = createColabOneOverlayHistoryController();
  }
  return sharedController;
}

/**
 * Registers an open overlay on the mobile/web Back history stack.
 * Returns a release function to call when the overlay closes or unmounts.
 */
export function registerColabOneOverlayBack(
  onBack: ColabOneOverlayBackHandler,
): () => void {
  return getColabOneOverlayHistory().register(onBack);
}
