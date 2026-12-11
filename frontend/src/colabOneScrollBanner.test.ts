import { describe, expect, it, vi } from "vitest";
import { colabOneScrollBannerIntoView } from "./colabOneScrollBanner";

function mockRect(top: number, height: number, width = 320): DOMRect {
  return {
    x: 0,
    y: top,
    top,
    left: 0,
    width,
    height,
    right: width,
    bottom: top + height,
    toJSON() {
      return this;
    },
  } as DOMRect;
}

function createFakeScroller(opts: {
  offsetHeight: number;
  clientHeight: number;
  scrollHeight: number;
  scrollTop: number;
  rect: DOMRect;
}) {
  const scrollCalls: ScrollToOptions[] = [];
  const scroller = {
    parentElement: null as HTMLElement | null,
    offsetHeight: opts.offsetHeight,
    clientHeight: opts.clientHeight,
    scrollHeight: opts.scrollHeight,
    scrollTop: opts.scrollTop,
    getBoundingClientRect: () => opts.rect,
    scrollTo: vi.fn((arg: ScrollToOptions | number) => {
      if (typeof arg === "object" && arg !== null) {
        scrollCalls.push(arg);
        if (typeof arg.top === "number") {
          scroller.scrollTop = arg.top;
        }
      }
    }),
  };
  return {
    scroller: scroller as unknown as HTMLElement,
    scrollCalls,
  };
}

describe("colabOneScrollBannerIntoView", () => {
  it("computes unscaled scrollTop even while an ancestor modal is mid-scale transform", () => {
    const scale = 0.4;
    const { scroller, scrollCalls } = createFakeScroller({
      offsetHeight: 500,
      clientHeight: 500,
      scrollHeight: 900,
      scrollTop: 400,
      rect: mockRect(200, 500 * scale),
    });
    // Target sits 400 layout px above the container top (-160 visual px at 0.4x scale).
    const target = {
      parentElement: scroller,
      getBoundingClientRect: () => mockRect(200 - 400 * scale, 48 * scale),
    } as unknown as HTMLElement;

    const scrolled = colabOneScrollBannerIntoView(target, {
      topGapPx: 8,
      bottomGapPx: 12,
      behavior: "smooth",
    });

    expect(scrolled).toBe(true);
    expect(scrollCalls).toEqual([{ top: 0, behavior: "smooth" }]);
    expect(scroller.scrollTop).toBe(0);
  });

  it("scrolls to bring an off-screen bottom banner into view at 1x scale", () => {
    const { scroller, scrollCalls } = createFakeScroller({
      offsetHeight: 400,
      clientHeight: 400,
      scrollHeight: 900,
      scrollTop: 0,
      rect: mockRect(100, 400),
    });
    const target = {
      parentElement: scroller,
      getBoundingClientRect: () => mockRect(650, 60),
    } as unknown as HTMLElement;

    const scrolled = colabOneScrollBannerIntoView(target, {
      topGapPx: 18,
      bottomGapPx: 16,
      behavior: "auto",
    });

    expect(scrolled).toBe(true);
    // targetBottomInContent = 610, minScrollForBottom = 610 - 400 + 16 = 226
    expect(scrollCalls).toEqual([{ top: 226, behavior: "auto" }]);
  });
});
