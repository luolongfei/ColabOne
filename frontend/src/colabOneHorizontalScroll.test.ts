import { describe, expect, it } from "vitest";
import {
  COLABONE_HORIZONTAL_SCROLL_MIN_THUMB_PX,
  computeColabOneHorizontalScrollMetrics,
  computeColabOneStripDragScrollLeft,
  computeColabOneThumbDragScrollLeft,
  computeColabOneTrackClickScrollLeft,
} from "./colabOneHorizontalScroll";

describe("colabOneHorizontalScroll", () => {
  it("reports no overflow when content fits within client width or within 1px subpixel rounding", () => {
    const exact = computeColabOneHorizontalScrollMetrics({
      scrollLeft: 0,
      scrollWidth: 420,
      clientWidth: 420,
    });
    expect(exact.hasOverflow).toBe(false);
    expect(exact.canScrollLeft).toBe(false);
    expect(exact.canScrollRight).toBe(false);
    expect(exact.maxScroll).toBe(0);

    const subpixel = computeColabOneHorizontalScrollMetrics({
      scrollLeft: 0,
      scrollWidth: 420.8,
      clientWidth: 420,
    });
    expect(subpixel.hasOverflow).toBe(false);
  });

  it("computes proportional thumb width, offset, and scroll edge flags when overflowing", () => {
    const atStart = computeColabOneHorizontalScrollMetrics({
      scrollLeft: 0,
      scrollWidth: 920,
      clientWidth: 460,
      trackWidth: 460,
    });
    expect(atStart.hasOverflow).toBe(true);
    expect(atStart.maxScroll).toBe(460);
    expect(atStart.canScrollLeft).toBe(false);
    expect(atStart.canScrollRight).toBe(true);
    expect(atStart.thumbWidth).toBe(230);
    expect(atStart.thumbOffset).toBe(0);
    expect(atStart.percent).toBe(0);

    const atMiddle = computeColabOneHorizontalScrollMetrics({
      scrollLeft: 230,
      scrollWidth: 920,
      clientWidth: 460,
      trackWidth: 460,
    });
    expect(atMiddle.canScrollLeft).toBe(true);
    expect(atMiddle.canScrollRight).toBe(true);
    expect(atMiddle.thumbOffset).toBeCloseTo(115, 4);
    expect(atMiddle.percent).toBe(50);

    const atEnd = computeColabOneHorizontalScrollMetrics({
      scrollLeft: 460,
      scrollWidth: 920,
      clientWidth: 460,
      trackWidth: 460,
    });
    expect(atEnd.canScrollLeft).toBe(true);
    expect(atEnd.canScrollRight).toBe(false);
    expect(atEnd.thumbOffset).toBeCloseTo(230, 4);
    expect(atEnd.percent).toBe(100);
  });

  it("enforces minimum thumb size on long strips and keeps thumb within track bounds", () => {
    const metrics = computeColabOneHorizontalScrollMetrics({
      scrollLeft: 1800,
      scrollWidth: 2100,
      clientWidth: 300,
      trackWidth: 300,
    });
    expect(metrics.hasOverflow).toBe(true);
    expect(metrics.thumbWidth).toBeGreaterThanOrEqual(
      COLABONE_HORIZONTAL_SCROLL_MIN_THUMB_PX,
    );
    expect(metrics.thumbOffset + metrics.thumbWidth).toBeCloseTo(300, 4);
  });

  it("centers thumb on track click and clamps to valid scroll bounds", () => {
    // trackWidth 400, thumbWidth 100 => maxThumbOffset = 300, maxScroll = 600
    expect(
      computeColabOneTrackClickScrollLeft({
        clickOffsetX: 200,
        thumbWidth: 100,
        trackWidth: 400,
        maxScroll: 600,
      }),
    ).toBeCloseTo(300, 4);

    // Click near left edge clamps to 0
    expect(
      computeColabOneTrackClickScrollLeft({
        clickOffsetX: 10,
        thumbWidth: 100,
        trackWidth: 400,
        maxScroll: 600,
      }),
    ).toBe(0);

    // Click near right edge clamps to maxScroll
    expect(
      computeColabOneTrackClickScrollLeft({
        clickOffsetX: 395,
        thumbWidth: 100,
        trackWidth: 400,
        maxScroll: 600,
      }),
    ).toBe(600);
  });

  it("maps thumb drag delta proportionally to scrollLeft and clamps to bounds", () => {
    expect(
      computeColabOneThumbDragScrollLeft({
        startScrollLeft: 100,
        deltaX: 75,
        maxThumbOffset: 300,
        maxScroll: 600,
      }),
    ).toBeCloseTo(250, 4);

    expect(
      computeColabOneThumbDragScrollLeft({
        startScrollLeft: 100,
        deltaX: -200,
        maxThumbOffset: 300,
        maxScroll: 600,
      }),
    ).toBe(0);

    expect(
      computeColabOneThumbDragScrollLeft({
        startScrollLeft: 500,
        deltaX: 200,
        maxThumbOffset: 300,
        maxScroll: 600,
      }),
    ).toBe(600);
  });

  it("inverts pointer drag delta on the strip itself for natural grab-and-drag scrolling", () => {
    // Dragging cards left (negative deltaX) reveals cards to the right (increases scrollLeft)
    expect(
      computeColabOneStripDragScrollLeft({
        startScrollLeft: 80,
        deltaX: -120,
        maxScroll: 500,
      }),
    ).toBe(200);

    // Dragging cards right (positive deltaX) scrolls back toward 0 and clamps
    expect(
      computeColabOneStripDragScrollLeft({
        startScrollLeft: 80,
        deltaX: 140,
        maxScroll: 500,
      }),
    ).toBe(0);

    // Clamps to maxScroll on far-left drag
    expect(
      computeColabOneStripDragScrollLeft({
        startScrollLeft: 420,
        deltaX: -200,
        maxScroll: 500,
      }),
    ).toBe(500);
  });
});
