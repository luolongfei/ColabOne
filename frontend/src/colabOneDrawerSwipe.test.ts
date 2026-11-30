import { describe, expect, it } from "vitest";
import {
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

  it("recognizes text inputs, textareas, sliders, segmented controls, and canvases as horizontal drag controls", () => {
    const fakeTarget = (matchedSelector: string | null) =>
      ({
        closest: (selector: string) =>
          matchedSelector && selector.includes(matchedSelector) ? {} : null,
      }) as unknown as Element;

    expect(isColabOneDrawerHorizontalDragControl(fakeTarget("textarea"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget("input"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget(".ant-slider"))).toBe(true);
    expect(isColabOneDrawerHorizontalDragControl(fakeTarget("canvas"))).toBe(true);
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
