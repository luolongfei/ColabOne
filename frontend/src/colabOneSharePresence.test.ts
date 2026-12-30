import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createColabOneSharePresenceTracker,
} from "./colabOneSharePresence";
import type { ColabOneWorkflowSharePresenceReport } from "./colabOneWorkflowShare";

describe("createColabOneSharePresenceTracker", () => {
  const docListeners = new Map<string, Set<EventListener>>();
  const winListeners = new Map<string, Set<EventListener>>();
  const winListenerOptions = new Map<string, AddEventListenerOptions | boolean | undefined>();
  const originalDocument = globalThis.document;
  const originalWindow = globalThis.window;

  let hidden = false;
  let focused = true;
  let nowMs = 1_700_000_000_000;

  function emitDoc(event: string) {
    for (const fn of docListeners.get(event) ?? []) {
      fn(new Event(event));
    }
  }

  function emitWin(event: string, extra?: Record<string, unknown>) {
    const ev = new Event(event);
    if (extra) {
      Object.assign(ev, extra);
    }
    for (const fn of winListeners.get(event) ?? []) {
      fn(ev);
    }
  }

  beforeEach(() => {
    vi.useFakeTimers();
    docListeners.clear();
    winListeners.clear();
    winListenerOptions.clear();
    hidden = false;
    focused = true;
    nowMs = 1_700_000_000_000;

    Object.defineProperty(globalThis, "document", {
      configurable: true,
      writable: true,
      value: {
        get hidden() {
          return hidden;
        },
        get visibilityState() {
          return hidden ? "hidden" : "visible";
        },
        hasFocus: () => focused,
        addEventListener: (type: string, fn: EventListener) => {
          if (!docListeners.has(type)) docListeners.set(type, new Set());
          docListeners.get(type)!.add(fn);
        },
        removeEventListener: (type: string, fn: EventListener) => {
          docListeners.get(type)?.delete(fn);
        },
      },
    });
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      writable: true,
      value: {
        addEventListener: (
          type: string,
          fn: EventListener,
          opts?: AddEventListenerOptions | boolean,
        ) => {
          if (!winListeners.has(type)) winListeners.set(type, new Set());
          winListeners.get(type)!.add(fn);
          winListenerOptions.set(type, opts);
        },
        removeEventListener: (type: string, fn: EventListener) => {
          winListeners.get(type)?.delete(fn);
        },
      },
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    Object.defineProperty(globalThis, "document", {
      configurable: true,
      writable: true,
      value: originalDocument,
    });
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      writable: true,
      value: originalWindow,
    });
  });

  it("reports active, idle/blur, background/visibilitychange, activity updates, and keepalive offline beacon", () => {
    const calls: Array<{
      payload: ColabOneWorkflowSharePresenceReport;
      keepalive: boolean;
    }> = [];
    const tracker = createColabOneSharePresenceTracker({
      tabId: "t_unit01",
      activeHeartbeatMs: 2500,
      backgroundHeartbeatMs: 10000,
      idleTimeoutMs: 30000,
      now: () => nowMs,
      report: (payload, opts) => {
        calls.push({ payload, keepalive: Boolean(opts?.keepalive) });
        return true;
      },
    });

    tracker.start();
    expect(calls).toHaveLength(1);
    expect(calls[0]).toEqual({
      keepalive: false,
      payload: {
        tab_id: "t_unit01",
        state: "active",
        visible: true,
        focused: true,
        activity_kind: "home",
      },
    });

    // Window blur immediately transitions active -> idle
    focused = false;
    emitWin("blur");
    expect(calls[calls.length - 1]!.payload.state).toBe("idle");
    expect(calls[calls.length - 1]!.payload.visible).toBe(true);
    expect(calls[calls.length - 1]!.payload.focused).toBe(false);

    // Switching to another tab immediately transitions -> background with keepalive
    hidden = true;
    emitDoc("visibilitychange");
    expect(calls[calls.length - 1]!.payload.state).toBe("background");
    expect(calls[calls.length - 1]!.payload.visible).toBe(false);
    expect(calls[calls.length - 1]!.keepalive).toBe(true);

    // Returning to tab & focusing snaps immediately back -> active
    hidden = false;
    focused = true;
    emitDoc("visibilitychange");
    expect(calls[calls.length - 1]!.payload.state).toBe("active");

    // scroll must be registered in capture phase to observe nested .co-share-scroll containers
    expect(winListenerOptions.get("scroll")).toEqual({
      passive: true,
      capture: true,
    });

    // Activity change coalesces and reports workflow context
    tracker.setActivity({
      kind: "workflow",
      workflowId: "fashion-tryon-h3",
      label: "AI 模特换装棚拍",
    });
    vi.advanceTimersByTime(160);
    expect(calls[calls.length - 1]!.payload).toEqual({
      tab_id: "t_unit01",
      state: "active",
      visible: true,
      focused: true,
      activity_kind: "workflow",
      workflow_id: "fashion-tryon-h3",
      activity: "AI 模特换装棚拍",
    });

    // Crossing idleTimeoutMs without interaction transitions active -> idle on heartbeat
    nowMs += 31_000;
    vi.advanceTimersByTime(2500);
    expect(calls[calls.length - 1]!.payload.state).toBe("idle");

    // Nested scroll interaction immediately wakes back to active
    nowMs += 500;
    emitWin("scroll");
    expect(calls[calls.length - 1]!.payload.state).toBe("active");

    // iOS Safari / BFCache pagehide (persisted=true) reports background (not offline) with keepalive
    emitWin("pagehide", { persisted: true });
    expect(calls[calls.length - 1]!.keepalive).toBe(true);
    expect(calls[calls.length - 1]!.payload.state).toBe("background");
    expect(calls[calls.length - 1]!.payload.visible).toBe(false);
    expect(calls[calls.length - 1]!.payload.focused).toBe(false);

    // bfcache pageshow restores active presence
    emitWin("pageshow", { persisted: true });
    expect(calls[calls.length - 1]!.payload.state).toBe("active");

    // Non-persisted pagehide (actual tab close/unload) sends keepalive offline beacon once
    const countBeforeHide = calls.length;
    emitWin("pagehide", { persisted: false });
    emitWin("pagehide", { persisted: false });
    expect(calls).toHaveLength(countBeforeHide + 1);
    expect(calls[calls.length - 1]).toEqual({
      keepalive: true,
      payload: {
        tab_id: "t_unit01",
        state: "offline",
        visible: false,
        focused: false,
      },
    });

    // pageshow recovers cleanly if browser re-activates page
    emitWin("pageshow");
    expect(calls[calls.length - 1]!.payload.state).toBe("active");

    tracker.stop(false);
  });

  it("single-flights async heartbeats, backs off on failures, and pauses while offline", async () => {
    const pendingResolvers: Array<(ok: boolean) => void> = [];
    const resolveLatest = (ok: boolean) => {
      const fn = pendingResolvers.pop();
      fn?.(ok);
    };
    const report = vi.fn(
      (
        _payload: ColabOneWorkflowSharePresenceReport,
        opts?: { keepalive?: boolean },
      ) => {
        if (opts?.keepalive) return Promise.resolve(true);
        return new Promise<boolean>((resolve) => {
          pendingResolvers.push(resolve);
        });
      },
    );

    const tracker = createColabOneSharePresenceTracker({
      tabId: "t_unit02",
      activeHeartbeatMs: 2500,
      backgroundHeartbeatMs: 10000,
      idleTimeoutMs: 30000,
      now: () => nowMs,
      report,
    });

    tracker.start();
    expect(report).toHaveBeenCalledTimes(1);

    // While the first request is still pending, advancing time must NOT stack overlapping requests.
    vi.advanceTimersByTime(10_000);
    expect(report).toHaveBeenCalledTimes(1);

    // Completing with failure triggers exponential backoff (2500 * 2^1 = 5000ms).
    resolveLatest(false);
    await Promise.resolve();
    await Promise.resolve();
    vi.advanceTimersByTime(2500);
    expect(report).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(2500);
    expect(report).toHaveBeenCalledTimes(2);

    // Second consecutive failure backs off to 10000ms cap.
    resolveLatest(false);
    await Promise.resolve();
    await Promise.resolve();
    vi.advanceTimersByTime(5000);
    expect(report).toHaveBeenCalledTimes(2);
    vi.advanceTimersByTime(5000);
    expect(report).toHaveBeenCalledTimes(3);

    // Recovery resets delay back to activeHeartbeatMs (2500ms).
    resolveLatest(true);
    await Promise.resolve();
    await Promise.resolve();
    vi.advanceTimersByTime(2500);
    expect(report).toHaveBeenCalledTimes(4);

    // Going offline pauses polling until online event arrives.
    const originalNavigator = globalThis.navigator;
    Object.defineProperty(globalThis, "navigator", {
      configurable: true,
      writable: true,
      value: { onLine: false },
    });
    try {
      emitWin("offline");
      resolveLatest(true);
      await Promise.resolve();
      await Promise.resolve();
      vi.advanceTimersByTime(20_000);
      expect(report).toHaveBeenCalledTimes(4);

      Object.defineProperty(globalThis, "navigator", {
        configurable: true,
        writable: true,
        value: { onLine: true },
      });
      emitWin("online");
      expect(report).toHaveBeenCalledTimes(5);
    } finally {
      Object.defineProperty(globalThis, "navigator", {
        configurable: true,
        writable: true,
        value: originalNavigator,
      });
    }

    tracker.stop(false);
  });
});
