import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  attachColabOneRightDrawerSwipe,
  evaluateColabOneDrawerSwipeDismiss,
  isColabOneDrawerHorizontalDragControl,
  shouldAllowColabOneDrawerSwipeStart,
} from "./colabOneDrawerSwipe";

describe("colabOneDrawerSwipe helpers", () => {
  it("evaluates drawer swipe dismiss by distance ratio or fast rightward flick", () => {
    expect(
      evaluateColabOneDrawerSwipeDismiss({
        offsetX: 50,
        velocityX: 0.1,
        drawerWidth: 390,
      }),
    ).toBe(false);

    expect(
      evaluateColabOneDrawerSwipeDismiss({
        offsetX: 112,
        velocityX: 0.1,
        drawerWidth: 390,
      }),
    ).toBe(true);

    expect(
      evaluateColabOneDrawerSwipeDismiss({
        offsetX: 44,
        velocityX: 0.55,
        drawerWidth: 390,
      }),
    ).toBe(true);
  });

  it("recognizes text inputs, sliders, scrollbars, media elements, tabs, contenteditable, and canvases as horizontal drag controls", () => {
    const fakeTarget = (matchedSelector: string | null) =>
      ({
        closest: (selector: string) =>
          matchedSelector && selector.includes(matchedSelector) ? {} : null,
      }) as unknown as Element;

    expect(isColabOneDrawerHorizontalDragControl(fakeTarget("textarea"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget("input"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget(".ant-slider"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget("canvas"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget("[role='slider']"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget("[role='scrollbar']"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget("video"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget("audio"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget(".ant-tabs-nav"))).toBe(true);
    expect(
      isColabOneDrawerHorizontalDragControl(
        fakeTarget("[contenteditable]:not([contenteditable='false'])"),
      ),
    ).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget(null))).toBe(false);
    expect(isColabOneDrawerHorizontalDragControl(null)).toBe(false);
  });

  it("prevents swipe hijack over higher modals, sliders, or scrolled horizontal containers", () => {
    expect(
      shouldAllowColabOneDrawerSwipeStart({
        isInsideInteractiveHorizontalControl: false,
        hasHigherVisibleModal: true,
        isFromLeftEdgeOrHeader: true,
        hasScrollableLeftAncestor: false,
      }),
    ).toBe(false);

    expect(
      shouldAllowColabOneDrawerSwipeStart({
        isInsideInteractiveHorizontalControl: true,
        hasHigherVisibleModal: false,
        isFromLeftEdgeOrHeader: true,
        hasScrollableLeftAncestor: false,
      }),
    ).toBe(false);

    // Body drag blocked when an inner horizontal scroller is scrolled away from left edge
    expect(
      shouldAllowColabOneDrawerSwipeStart({
        isInsideInteractiveHorizontalControl: false,
        hasHigherVisibleModal: false,
        isFromLeftEdgeOrHeader: false,
        hasScrollableLeftAncestor: true,
      }),
    ).toBe(false);

    // Left-edge or header drag allowed even above scrollable body
    expect(
      shouldAllowColabOneDrawerSwipeStart({
        isInsideInteractiveHorizontalControl: false,
        hasHigherVisibleModal: false,
        isFromLeftEdgeOrHeader: true,
        hasScrollableLeftAncestor: true,
      }),
    ).toBe(true);

    // Body drag allowed when horizontal scrollers are at scrollLeft === 0
    expect(
      shouldAllowColabOneDrawerSwipeStart({
        isInsideInteractiveHorizontalControl: false,
        hasHigherVisibleModal: false,
        isFromLeftEdgeOrHeader: false,
        hasScrollableLeftAncestor: false,
      }),
    ).toBe(true);
  });
});

class FakeStyle {
  private props = new Map<string, string>();
  get transform(): string {
    return this.props.get("transform") ?? "";
  }
  set transform(val: string) {
    this.props.set("transform", val);
  }
  get transition(): string {
    return this.props.get("transition") ?? "";
  }
  set transition(val: string) {
    this.props.set("transition", val);
  }
  get willChange(): string {
    return this.props.get("will-change") ?? "";
  }
  set willChange(val: string) {
    this.props.set("will-change", val);
  }
  get opacity(): string {
    return this.props.get("opacity") ?? "";
  }
  set opacity(val: string) {
    this.props.set("opacity", val);
  }
  removeProperty(name: string) {
    this.props.delete(name);
  }
}

class FakeElement {
  style = new FakeStyle();
  className = "";
  scrollWidth = 390;
  clientWidth = 390;
  scrollLeft = 0;
  parentElement: FakeElement | null = null;
  children: FakeElement[] = [];

  append(child: FakeElement) {
    child.parentElement = this;
    this.children.push(child);
  }
  contains(node: unknown): boolean {
    if (node === this) return true;
    return this.children.some((c) => c.contains(node));
  }
  closest(_selector: string): FakeElement | null {
    return null;
  }
  getBoundingClientRect() {
    return { left: 0, top: 0, width: 390, height: 800, right: 390, bottom: 800 };
  }
}

describe("attachColabOneRightDrawerSwipe lifecycle", () => {
  const listeners = new Map<string, Set<(ev: any) => void>>();
  let origWindow: unknown;
  let origDocument: unknown;
  let origElement: unknown;
  let origHTMLElement: unknown;

  function dispatchDoc(type: string, ev: any) {
    for (const fn of Array.from(listeners.get(type) ?? [])) {
      fn(ev);
    }
  }

  beforeEach(() => {
    vi.useFakeTimers();
    listeners.clear();
    origWindow = (globalThis as any).window;
    origDocument = (globalThis as any).document;
    origElement = (globalThis as any).Element;
    origHTMLElement = (globalThis as any).HTMLElement;

    (globalThis as any).Element = FakeElement;
    (globalThis as any).HTMLElement = FakeElement;
    (globalThis as any).window = {
      innerWidth: 390,
      matchMedia: () => ({ matches: false }),
      getComputedStyle: () => ({
        display: "block",
        visibility: "visible",
        opacity: "1",
        pointerEvents: "auto",
      }),
    };
    (globalThis as any).document = {
      documentElement: { getAttribute: () => null },
      querySelectorAll: () => [],
      addEventListener: (type: string, fn: (ev: any) => void) => {
        let set = listeners.get(type);
        if (!set) {
          set = new Set();
          listeners.set(type, set);
        }
        set.add(fn);
      },
      removeEventListener: (type: string, fn: (ev: any) => void) => {
        listeners.get(type)?.delete(fn);
      },
    };
  });

  afterEach(() => {
    (globalThis as any).window = origWindow;
    (globalThis as any).document = origDocument;
    (globalThis as any).Element = origElement;
    (globalThis as any).HTMLElement = origHTMLElement;
    vi.useRealTimers();
  });

  it("attaches non-passive touchmove lazily only during active gestures and aborts when touchmove is non-cancelable", () => {
    const drawer = new FakeElement();
    const body = new FakeElement();
    drawer.append(body);
    const onClose = vi.fn();

    const detach = attachColabOneRightDrawerSwipe({
      getDrawerElement: () => drawer as unknown as HTMLElement,
      onClose,
    });

    // Idle drawer must NOT keep a global non-passive touchmove listener registered
    expect(listeners.get("touchmove")?.size ?? 0).toBe(0);

    // Valid touchstart inside drawer attaches touchmove
    dispatchDoc("touchstart", {
      target: body,
      touches: [{ clientX: 16, clientY: 200 }],
    });
    expect(listeners.get("touchmove")?.size).toBe(1);

    // Non-cancelable touchmove before lock aborts tracking and detaches touchmove
    dispatchDoc("touchmove", {
      cancelable: false,
      preventDefault: vi.fn(),
      touches: [{ clientX: 90, clientY: 202 }],
    });
    expect(listeners.get("touchmove")?.size).toBe(0);
    expect(drawer.style.transform).toBe("");

    detach();
    expect(listeners.get("touchstart")?.size ?? 0).toBe(0);
    expect(listeners.get("touchmove")?.size ?? 0).toBe(0);
  });

  it("clears off-screen styles if programmatically cleaned up during the 150ms swipe-dismiss animation", () => {
    const drawer = new FakeElement();
    const mask = new FakeElement();
    const body = new FakeElement();
    drawer.append(body);
    const onClose = vi.fn();

    const detach = attachColabOneRightDrawerSwipe({
      getDrawerElement: () => drawer as unknown as HTMLElement,
      getMaskElement: () => mask as unknown as HTMLElement,
      onClose,
    });

    dispatchDoc("touchstart", {
      target: body,
      touches: [{ clientX: 12, clientY: 200 }],
    });
    dispatchDoc("touchmove", {
      cancelable: true,
      preventDefault: vi.fn(),
      touches: [{ clientX: 180, clientY: 202 }],
    });
    dispatchDoc("touchend", {});

    // Drawer is now animating off-screen during the 150ms settle window
    expect(drawer.style.transform).toBe("translate3d(390px, 0, 0)");
    expect(mask.style.opacity).toBe("0");
    expect(onClose).not.toHaveBeenCalled();

    // Programmatic close / unmount occurs at 50ms before settleTimer fires
    vi.advanceTimersByTime(50);
    detach();

    // Inline off-screen styles MUST be cleared immediately and stale onClose cancelled
    expect(drawer.style.transform).toBe("");
    expect(mask.style.opacity).toBe("");
    vi.advanceTimersByTime(500);
    expect(onClose).not.toHaveBeenCalled();
  });

  it("resets inline styles cleanly after 320ms even if onClose vetoes closing the drawer", () => {
    const drawer = new FakeElement();
    const mask = new FakeElement();
    const body = new FakeElement();
    drawer.append(body);
    const onClose = vi.fn();

    const detach = attachColabOneRightDrawerSwipe({
      getDrawerElement: () => drawer as unknown as HTMLElement,
      getMaskElement: () => mask as unknown as HTMLElement,
      onClose,
    });

    dispatchDoc("touchstart", {
      target: body,
      touches: [{ clientX: 12, clientY: 200 }],
    });
    dispatchDoc("touchmove", {
      cancelable: true,
      preventDefault: vi.fn(),
      touches: [{ clientX: 180, clientY: 202 }],
    });
    dispatchDoc("touchend", {});

    vi.advanceTimersByTime(150);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(drawer.style.transform).toBe("translate3d(390px, 0, 0)");

    // Drawer was not actually closed/detached; post-close safety timer restores clean styles
    vi.advanceTimersByTime(320);
    expect(drawer.style.transform).toBe("");
    expect(mask.style.opacity).toBe("");
    detach();
  });
});
