import { describe, expect, it, vi } from "vitest";
import {
  createColabOneOverlayHistoryController,
  type ColabOneHistoryWindowLike,
} from "./colabOneMobileHistory";

function createFakeHistoryWindow(options?: { asyncGo?: boolean }) {
  const entries: unknown[] = [{ initial: true }];
  let cursor = 0;
  const listeners = new Set<() => void>();
  const goCalls: number[] = [];
  const pendingAsyncGo: Array<() => void> = [];

  const applyGo = (delta: number) => {
    const next = Math.max(0, Math.min(entries.length - 1, cursor + delta));
    if (next !== cursor) {
      cursor = next;
      for (const fn of Array.from(listeners)) {
        fn();
      }
    }
  };

  const win: ColabOneHistoryWindowLike = {
    location: { href: "http://127.0.0.1:3232/" },
    history: {
      get state() {
        return entries[cursor];
      },
      pushState(data: unknown) {
        entries.splice(cursor + 1);
        entries.push(data);
        cursor = entries.length - 1;
      },
      go(delta = 0) {
        goCalls.push(delta);
        if (options?.asyncGo) {
          pendingAsyncGo.push(() => applyGo(delta));
        } else {
          applyGo(delta);
        }
      },
    },
    addEventListener(_type, fn) {
      listeners.add(fn);
    },
    removeEventListener(_type, fn) {
      listeners.delete(fn);
    },
  };

  return {
    win,
    entries,
    getCursor: () => cursor,
    goCalls,
    flushAsyncGo: () => {
      while (pendingAsyncGo.length) {
        pendingAsyncGo.shift()!();
      }
    },
    simulateUserBack: () => {
      if (cursor > 0) {
        cursor -= 1;
        for (const fn of Array.from(listeners)) {
          fn();
        }
      }
    },
  };
}

describe("colabOneMobileHistory overlay back-navigation stack", () => {
  it("closes stacked overlays in strict LIFO order on browser Back without leaving the page", () => {
    const fake = createFakeHistoryWindow();
    const pendingTasks: Array<() => void> = [];
    const ctrl = createColabOneOverlayHistoryController({
      win: fake.win,
      enabled: () => true,
      scheduleMicrotask: (fn) => pendingTasks.push(fn),
    });

    const closeDrawer = vi.fn();
    const closeGallery = vi.fn();

    const releaseDrawer = ctrl.register(closeDrawer);
    const releaseGallery = ctrl.register(closeGallery);
    expect(fake.getCursor()).toBe(2);
    expect(ctrl.activeCount()).toBe(2);

    // First Back closes only the topmost gallery modal
    fake.simulateUserBack();
    expect(closeGallery).toHaveBeenCalledTimes(1);
    expect(closeDrawer).not.toHaveBeenCalled();
    expect(fake.getCursor()).toBe(1);

    // Release from the modal watcher must NOT call history.go(-1) again
    releaseGallery();
    while (pendingTasks.length) pendingTasks.shift()!();
    expect(fake.goCalls).toEqual([]);
    expect(fake.getCursor()).toBe(1);

    // Second Back closes the underlying drawer and lands safely on base page
    fake.simulateUserBack();
    expect(closeDrawer).toHaveBeenCalledTimes(1);
    releaseDrawer();
    while (pendingTasks.length) pendingTasks.shift()!();
    expect(fake.goCalls).toEqual([]);
    expect(fake.getCursor()).toBe(0);

    ctrl.dispose();
  });

  it("batches simultaneous programmatic overlay closes into a single history unwind", () => {
    const fake = createFakeHistoryWindow();
    const pendingTasks: Array<() => void> = [];
    const ctrl = createColabOneOverlayHistoryController({
      win: fake.win,
      enabled: () => true,
      scheduleMicrotask: (fn) => pendingTasks.push(fn),
    });

    const closeDrawer = vi.fn();
    const closeModal = vi.fn();
    const releaseDrawer = ctrl.register(closeDrawer);
    const releaseModal = ctrl.register(closeModal);
    expect(fake.getCursor()).toBe(2);

    // Both close programmatically in the same tick (e.g., session expired)
    releaseModal();
    releaseDrawer();
    while (pendingTasks.length) pendingTasks.shift()!();

    expect(fake.goCalls).toEqual([-2]);
    expect(fake.getCursor()).toBe(0);
    expect(closeDrawer).not.toHaveBeenCalled();
    expect(closeModal).not.toHaveBeenCalled();

    ctrl.dispose();
  });

  it("is a complete no-op when disabled (desktop native runtime)", () => {
    const fake = createFakeHistoryWindow();
    const ctrl = createColabOneOverlayHistoryController({
      win: fake.win,
      enabled: () => false,
    });

    const onBack = vi.fn();
    const release = ctrl.register(onBack);
    expect(fake.getCursor()).toBe(0);
    expect(ctrl.activeCount()).toBe(0);
    release();
    expect(fake.goCalls).toEqual([]);
    ctrl.dispose();
  });

  it("re-arms history guard when onBack returns false (e.g. closing nested confirm or busy) and keeps original release handle valid", () => {
    const fake = createFakeHistoryWindow();
    const pendingTasks: Array<() => void> = [];
    const ctrl = createColabOneOverlayHistoryController({
      win: fake.win,
      enabled: () => true,
      scheduleMicrotask: (fn) => pendingTasks.push(fn),
    });

    let confirmOpen = true;
    const onClose = vi.fn();
    const release = ctrl.register(() => {
      if (confirmOpen) {
        confirmOpen = false;
        return false;
      }
      onClose();
    });
    expect(fake.getCursor()).toBe(1);

    // First Back consumes confirm popover and keeps overlay guard armed
    fake.simulateUserBack();
    expect(confirmOpen).toBe(false);
    expect(onClose).not.toHaveBeenCalled();
    expect(fake.getCursor()).toBe(1);
    expect(ctrl.activeCount()).toBe(1);

    // Second Back closes overlay cleanly
    fake.simulateUserBack();
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(fake.getCursor()).toBe(0);
    release();
    while (pendingTasks.length) pendingTasks.shift()!();
    expect(fake.goCalls).toEqual([]);
    ctrl.dispose();
  });

  it("unwinds orphaned history entry when overlay 1 closes and overlay 2 opens in same tick before user presses Back", () => {
    const fake = createFakeHistoryWindow();
    const pendingTasks: Array<() => void> = [];
    const ctrl = createColabOneOverlayHistoryController({
      win: fake.win,
      enabled: () => true,
      scheduleMicrotask: (fn) => pendingTasks.push(fn),
    });

    const release1 = ctrl.register(vi.fn());
    release1();
    const onBack2 = vi.fn();
    const release2 = ctrl.register(onBack2);
    while (pendingTasks.length) pendingTasks.shift()!();
    expect(fake.getCursor()).toBe(2);

    // Back closes overlay 2 and schedules unwind of orphaned overlay 1 entry
    fake.simulateUserBack();
    expect(onBack2).toHaveBeenCalledTimes(1);
    release2();
    while (pendingTasks.length) pendingTasks.shift()!();
    expect(fake.getCursor()).toBe(0);
    expect(ctrl.pendingHistoryCount()).toBe(0);
    ctrl.dispose();
  });

  it("preserves a newly opened overlay when an async history.go(-1) from a previous close settles", () => {
    const fake = createFakeHistoryWindow({ asyncGo: true });
    const pendingTasks: Array<() => void> = [];
    const ctrl = createColabOneOverlayHistoryController({
      win: fake.win,
      enabled: () => true,
      scheduleMicrotask: (fn) => pendingTasks.push(fn),
    });

    const release1 = ctrl.register(vi.fn());
    release1();
    // Programmatic unwind fires async history.go(-1), not yet settled
    while (pendingTasks.length) pendingTasks.shift()!();
    expect(fake.goCalls).toEqual([-1]);

    // User immediately opens overlay 2 before history.go(-1) popstate fires
    const onBack2 = vi.fn();
    const release2 = ctrl.register(onBack2);
    expect(ctrl.activeCount()).toBe(1);

    // Async history.go(-1) settles -> must NOT close overlay 2, and pushes overlay 2's entry
    fake.flushAsyncGo();
    expect(onBack2).not.toHaveBeenCalled();
    expect(ctrl.activeCount()).toBe(1);
    expect(fake.getCursor()).toBe(1);

    // Pressing Back now cleanly closes overlay 2
    fake.simulateUserBack();
    expect(onBack2).toHaveBeenCalledTimes(1);
    release2();
    expect(fake.getCursor()).toBe(0);
    ctrl.dispose();
  });

  it("preserves strict [parent, child] LIFO order when a vetoing onBack synchronously registers a child overlay", () => {
    const fake = createFakeHistoryWindow();
    const ctrl = createColabOneOverlayHistoryController({
      win: fake.win,
      enabled: () => true,
      scheduleMicrotask: (fn) => fn(),
    });

    const events: string[] = [];
    const childReleasers: Array<() => void> = [];
    let vetoNext = true;

    const releaseParent = ctrl.register(() => {
      if (vetoNext) {
        vetoNext = false;
        events.push("parent-veto-open-child");
        childReleasers.push(
          ctrl.register(() => {
            events.push("child-back");
          }),
        );
        return false;
      }
      events.push("parent-back");
    });

    expect(fake.getCursor()).toBe(1);
    expect(ctrl.activeCount()).toBe(1);

    // 1st Back: parent vetoes and synchronously opens child dialog (history must be [base, parent, child])
    fake.simulateUserBack();
    expect(events).toEqual(["parent-veto-open-child"]);
    expect(ctrl.activeCount()).toBe(2);
    expect(fake.getCursor()).toBe(2);

    // 2nd Back: must close child FIRST while leaving parent open
    fake.simulateUserBack();
    expect(events).toEqual(["parent-veto-open-child", "child-back"]);
    expect(ctrl.activeCount()).toBe(1);
    expect(fake.getCursor()).toBe(1);
    childReleasers.shift()?.();

    // 3rd Back: closes parent cleanly
    fake.simulateUserBack();
    expect(events).toEqual(["parent-veto-open-child", "child-back", "parent-back"]);
    expect(ctrl.activeCount()).toBe(0);
    expect(fake.getCursor()).toBe(0);
    releaseParent();
    ctrl.dispose();
  });
});
