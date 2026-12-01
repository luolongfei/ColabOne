import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  detectColabOneTouchOrMobileViewport,
  installColabOneMobileSafariGuard,
  isColabOneEditableTextControl,
  isColabOneMobileSafariUserAgent,
  isColabOnePopupElementHidden,
  isColabOneReadonlySelectSearchInput,
} from "./colabOneMobileSafariGuard";

describe("colabOneMobileSafariGuard helpers", () => {
  it("identifies iOS/iPadOS WebKit and Safari user agents accurately", () => {
    expect(
      isColabOneMobileSafariUserAgent(
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
      ),
    ).toBe(true);
    expect(
      isColabOneMobileSafariUserAgent(
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/125.0.0.0 Mobile/15E148 Safari/604.1",
      ),
    ).toBe(true);
    expect(
      isColabOneMobileSafariUserAgent(
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
      ),
    ).toBe(true);
    expect(
      isColabOneMobileSafariUserAgent(
        "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36",
      ),
    ).toBe(false);
    expect(
      isColabOneMobileSafariUserAgent(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
      ),
    ).toBe(false);
  });

  it("detects touch/mobile viewports without false positives on macOS Safari or desktop touch laptops", () => {
    const makeWin = (opts: {
      ua: string;
      maxTouchPoints?: number;
      coarse?: boolean;
      fine?: boolean;
      hover?: boolean;
      narrow?: boolean;
    }) =>
      ({
        navigator: {
          userAgent: opts.ua,
          maxTouchPoints: opts.maxTouchPoints ?? 0,
        },
        matchMedia: (q: string) => ({
          matches:
            (q === "(pointer: coarse)" && Boolean(opts.coarse)) ||
            (q === "(pointer: fine)" && Boolean(opts.fine)) ||
            (q === "(hover: hover)" && Boolean(opts.hover)) ||
            (q === "(max-width: 768px)" && Boolean(opts.narrow)),
        }),
      }) as unknown as Window;

    // iPhone Safari
    expect(
      detectColabOneTouchOrMobileViewport(
        makeWin({
          ua: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1",
          maxTouchPoints: 5,
          coarse: true,
          narrow: true,
        }),
      ),
    ).toBe(true);

    // iPadOS desktop-mode Safari (Macintosh UA + multi-touch)
    expect(
      detectColabOneTouchOrMobileViewport(
        makeWin({
          ua: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/17.5 Safari/605.1.15",
          maxTouchPoints: 5,
          fine: true,
          hover: true,
        }),
      ),
    ).toBe(true);

    // macOS Desktop Safari (fine mouse, 0 touch points) -> NOT touch/mobile
    expect(
      detectColabOneTouchOrMobileViewport(
        makeWin({
          ua: "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 Version/17.5 Safari/605.1.15",
          maxTouchPoints: 0,
          fine: true,
          hover: true,
        }),
      ),
    ).toBe(false);

    // Windows touchscreen laptop using mouse (fine+hover primary pointer) -> NOT touch/mobile
    expect(
      detectColabOneTouchOrMobileViewport(
        makeWin({
          ua: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36",
          maxTouchPoints: 10,
          fine: true,
          hover: true,
        }),
      ),
    ).toBe(false);

    // Narrow mobile desktop-emulated viewport
    expect(
      detectColabOneTouchOrMobileViewport(
        makeWin({
          ua: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0 Safari/537.36",
          maxTouchPoints: 0,
          narrow: true,
        }),
      ),
    ).toBe(true);
  });

  it("distinguishes editable text controls from readonly select search inputs", () => {
    const editableInput = {
      tagName: "INPUT",
      type: "text",
      readOnly: false,
      disabled: false,
    };
    const readonlySelectInput = {
      tagName: "INPUT",
      type: "search",
      readOnly: true,
      disabled: false,
      classList: { contains: (c: string) => c === "ant-select-selection-search-input" },
      hasAttribute: (a: string) => a === "readonly",
    };
    const checkbox = {
      tagName: "INPUT",
      type: "checkbox",
      readOnly: false,
      disabled: false,
    };
    const textarea = {
      tagName: "TEXTAREA",
      readOnly: false,
      disabled: false,
    };

    expect(isColabOneEditableTextControl(editableInput)).toBe(true);
    expect(isColabOneEditableTextControl(textarea)).toBe(true);
    expect(isColabOneEditableTextControl(readonlySelectInput)).toBe(false);
    expect(isColabOneEditableTextControl(checkbox)).toBe(false);
    expect(isColabOneReadonlySelectSearchInput(readonlySelectInput)).toBe(true);
    expect(isColabOneReadonlySelectSearchInput(editableInput)).toBe(false);
  });

  it("detects hidden and leaving AntD popup states", () => {
    expect(
      isColabOnePopupElementHidden({
        style: { display: "none", visibility: "" },
        className: "ant-select-dropdown",
      } as unknown as HTMLElement),
    ).toBe(true);
    expect(
      isColabOnePopupElementHidden({
        style: { display: "block", visibility: "" },
        className: "ant-select-dropdown ant-slide-up-leave ant-slide-up-leave-active",
      } as unknown as HTMLElement),
    ).toBe(true);
    expect(
      isColabOnePopupElementHidden({
        style: { display: "block", visibility: "" },
        className: "ant-select-dropdown ant-select-dropdown-hidden",
      } as unknown as HTMLElement),
    ).toBe(true);
    expect(
      isColabOnePopupElementHidden({
        style: { display: "block", visibility: "" },
        className: "ant-select-dropdown ant-select-dropdown-placement-bottomLeft",
      } as unknown as HTMLElement),
    ).toBe(false);
  });
});

describe("installColabOneMobileSafariGuard runtime", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("resets drifted root scroll on focusout and visualViewport resize when no text input is active", () => {
    const docListeners = new Map<string, Set<(ev: any) => void>>();
    const winListeners = new Map<string, Set<(ev: any) => void>>();
    const vvListeners = new Map<string, Set<(ev: any) => void>>();

    const addTo = (map: Map<string, Set<(ev: any) => void>>, t: string, fn: (ev: any) => void) => {
      if (!map.has(t)) map.set(t, new Set());
      map.get(t)!.add(fn);
    };
    const removeFrom = (map: Map<string, Set<(ev: any) => void>>, t: string, fn: (ev: any) => void) => {
      map.get(t)?.delete(fn);
    };

    const htmlEl = { scrollTop: 94, scrollLeft: 0 };
    const bodyEl = {
      scrollTop: 94,
      scrollLeft: 0,
      children: [],
      getBoundingClientRect: vi.fn(() => ({ width: 375, height: 667 })),
      querySelectorAll: vi.fn(() => []),
    };

    const scrollTo = vi.fn((x: number, y: number) => {
      win.scrollX = x;
      win.scrollY = y;
    });

    const visualViewport = {
      scale: 1,
      addEventListener: (t: string, fn: (ev: any) => void) => addTo(vvListeners, t, fn),
      removeEventListener: (t: string, fn: (ev: any) => void) => removeFrom(vvListeners, t, fn),
    };

    const doc: any = {
      activeElement: bodyEl,
      documentElement: htmlEl,
      body: bodyEl,
      querySelectorAll: vi.fn(() => []),
      addEventListener: (t: string, fn: (ev: any) => void) => addTo(docListeners, t, fn),
      removeEventListener: (t: string, fn: (ev: any) => void) => removeFrom(docListeners, t, fn),
    };

    const win: any = {
      scrollX: 0,
      scrollY: 94,
      scrollTo,
      visualViewport,
      requestAnimationFrame: (cb: () => void) => setTimeout(cb, 0) as unknown as number,
      cancelAnimationFrame: (id: number) => clearTimeout(id),
      addEventListener: (t: string, fn: (ev: any) => void) => addTo(winListeners, t, fn),
      removeEventListener: (t: string, fn: (ev: any) => void) => removeFrom(winListeners, t, fn),
    };

    const guard = installColabOneMobileSafariGuard({
      win,
      doc,
      forceEnable: true,
      isTouchEnvironment: () => true,
    });

    // Trigger focusout from an input (keyboard dismissed, focus returned to body)
    for (const fn of docListeners.get("focusout") || []) {
      fn({ target: { tagName: "INPUT" } });
    }
    vi.advanceTimersByTime(150);

    expect(scrollTo).toHaveBeenCalledWith(0, 0);
    expect(win.scrollY).toBe(0);
    expect(htmlEl.scrollTop).toBe(0);
    expect(bodyEl.scrollTop).toBe(0);

    // Simulate another drift while user is actively typing in an input (must NOT reset scroll)
    win.scrollY = 120;
    htmlEl.scrollTop = 120;
    doc.activeElement = { tagName: "INPUT", type: "text", readOnly: false, disabled: false };
    scrollTo.mockClear();

    for (const fn of vvListeners.get("resize") || []) {
      fn({});
    }
    vi.advanceTimersByTime(360);
    expect(scrollTo).not.toHaveBeenCalled();

    // Once input blurs and visualViewport resizes while scale === 1, scroll resets to 0.
    doc.activeElement = bodyEl;
    for (const fn of vvListeners.get("resize") || []) {
      fn({});
    }
    vi.advanceTimersByTime(150);
    expect(scrollTo).toHaveBeenCalledWith(0, 0);
    expect(win.scrollY).toBe(0);

    guard.dispose();
    expect(docListeners.get("focusout")?.size ?? 0).toBe(0);
    expect(vvListeners.get("resize")?.size ?? 0).toBe(0);
  });

  it("observes only non-#app portals, enforces hidden inert state, respects sibling popups, and cleans up on unmount", () => {
    const observers: Array<{
      cb: (mutations: any[]) => void;
      target: any;
      opts: any;
      disconnected: boolean;
    }> = [];
    const OrigMO = globalThis.MutationObserver;
    class FakeMO {
      rec: (typeof observers)[number];
      constructor(cb: (mutations: any[]) => void) {
        this.rec = { cb, target: null, opts: null, disconnected: false };
        observers.push(this.rec);
      }
      observe(target: any, opts: any) {
        this.rec.target = target;
        this.rec.opts = opts;
      }
      disconnect() {
        this.rec.disconnected = true;
      }
    }
    (globalThis as any).MutationObserver = FakeMO;

    try {
      const makePopup = (display: string) => {
        const attrs = new Map<string, string>();
        return {
          tagName: "DIV",
          className: "ant-select-dropdown ant-select-dropdown-placement-topLeft",
          style: { display, visibility: "", pointerEvents: "auto" },
          parentElement: null as any,
          matches: (sel: string) => sel.includes(".ant-select-dropdown"),
          getAttribute: (k: string) => attrs.get(k) ?? null,
          setAttribute: (k: string, v: string) => attrs.set(k, v),
          removeAttribute: (k: string) => attrs.delete(k),
          querySelectorAll: () => [],
        };
      };

      const popupA = makePopup("block");
      const popupB = makePopup("block");
      const appEl: any = {
        id: "app",
        tagName: "DIV",
        style: {},
        matches: () => false,
        querySelector: () => null,
        querySelectorAll: () => [],
      };
      const modalRootEl: any = {
        id: "",
        tagName: "DIV",
        style: {},
        matches: () => false,
        querySelector: () => null,
        querySelectorAll: () => [],
      };
      let wrapperPopups = [popupA, popupB];
      const portalWrapper: any = {
        id: "",
        tagName: "DIV",
        style: {
          position: "absolute",
          top: "0px",
          left: "0px",
          width: "100%",
          pointerEvents: "",
        },
        parentElement: null as any,
        matches: () => false,
        querySelectorAll: () => wrapperPopups,
        querySelector: () => wrapperPopups[0] ?? null,
      };
      popupA.parentElement = portalWrapper;
      popupB.parentElement = portalWrapper;

      const readonlySearchInput = {
        tagName: "INPUT",
        type: "search",
        readOnly: true,
        classList: { contains: (c: string) => c === "ant-select-selection-search-input" },
        hasAttribute: (a: string) => a === "readonly",
        closest: () => null,
        blur: vi.fn(() => {
          doc.activeElement = bodyEl;
        }),
      };
      const bodyEl: any = {
        scrollTop: 0,
        scrollLeft: 0,
        children: [appEl, modalRootEl, portalWrapper],
        getBoundingClientRect: vi.fn(() => ({ width: 375, height: 667 })),
        querySelectorAll: vi.fn(() => []),
      };
      portalWrapper.parentElement = bodyEl;

      const doc: any = {
        activeElement: readonlySearchInput,
        documentElement: { scrollTop: 0, scrollLeft: 0 },
        body: bodyEl,
        querySelectorAll: vi.fn(() => []),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      };
      const win: any = {
        scrollX: 0,
        scrollY: 0,
        scrollTo: vi.fn(),
        requestAnimationFrame: (cb: () => void) => setTimeout(cb, 0) as unknown as number,
        cancelAnimationFrame: (id: number) => clearTimeout(id),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      };

      const guard = installColabOneMobileSafariGuard({
        win,
        doc,
        forceEnable: true,
        isTouchEnvironment: () => true,
      });

      // Neither #app nor AModal/ADrawer roots get subtree MutationObservers;
      // only body childList and vc-trigger position:absolute popup portals are watched.
      expect(observers.some((o) => o.target === appEl)).toBe(false);
      expect(observers.some((o) => o.target === modalRootEl)).toBe(false);
      const bodyObs = observers.find((o) => o.target === bodyEl);
      const portalObs = observers.find((o) => o.target === portalWrapper);
      expect(bodyObs?.opts).toEqual({ childList: true });
      expect(portalObs?.opts?.subtree).toBe(true);

      // Initially visible, so pointerEvents stay untouched
      expect(popupA.style.pointerEvents).toBe("auto");
      expect(portalWrapper.style.pointerEvents).toBe("");

      // Hide popupA while sibling popupB in the SAME wrapper is still open:
      // popupA becomes inert, but portalWrapper stays active for popupB!
      popupA.style.display = "none";
      portalObs!.cb([{ type: "attributes", attributeName: "style", target: popupA }]);
      expect(popupA.style.pointerEvents).toBe("none");
      expect(popupA.style.visibility).toBe("hidden");
      expect(portalWrapper.style.pointerEvents).toBe("");

      // Hide popupB as well -> now ALL popups in portalWrapper are hidden, so wrapper disarms too
      popupB.style.display = "none";
      portalObs!.cb([{ type: "attributes", attributeName: "style", target: popupB }]);
      expect(popupB.style.pointerEvents).toBe("none");
      expect(portalWrapper.style.pointerEvents).toBe("none");

      // After RAF/timer flush, stale readonly select search input is blurred
      vi.advanceTimersByTime(120);
      expect(readonlySearchInput.blur).toHaveBeenCalledTimes(1);

      // When popupA reopens, both popupA and portalWrapper release pointer-events/visibility overrides
      popupA.style.display = "block";
      portalObs!.cb([{ type: "attributes", attributeName: "style", target: popupA }]);
      expect(popupA.style.pointerEvents).toBe("");
      expect(popupA.style.visibility).toBe("");
      expect(portalWrapper.style.pointerEvents).toBe("");

      // Simulate destroyPopupOnHide removing popupA while popupB is hidden:
      // portalWrapper must disarm pointer-events immediately.
      wrapperPopups = [popupB];
      portalObs!.cb([{ type: "childList", addedNodes: [], removedNodes: [popupA] }]);
      expect(portalWrapper.style.pointerEvents).toBe("none");

      // Removing portalWrapper from body disconnects its observer immediately
      bodyObs!.cb([{ type: "childList", addedNodes: [], removedNodes: [portalWrapper] }]);
      expect(portalObs!.disconnected).toBe(true);

      guard.dispose();
      expect(bodyObs!.disconnected).toBe(true);
    } finally {
      (globalThis as any).MutationObserver = OrigMO;
    }
  });
});
