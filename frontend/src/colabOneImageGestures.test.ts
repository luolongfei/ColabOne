import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  applyColabOneSoftRubberBand,
  clampColabOneImagePan,
  computeColabOneFocalZoomTransform,
  computeColabOnePinchTransform,
  createColabOneStageGestureController,
  evaluateColabOneHorizontalSwipe,
  evaluateColabOnePullDismiss,
  resolveColabOneDoubleTapZoom,
} from "./colabOneImageGestures";

describe("colabOneImageGestures pure math", () => {
  it("clamps pan tightly to image bounds and zeroes pan at or below 1x zoom", () => {
    expect(
      clampColabOneImagePan({
        panX: 120,
        panY: -80,
        zoom: 1,
        baseWidth: 400,
        baseHeight: 300,
        viewportWidth: 390,
        viewportHeight: 700,
      }),
    ).toEqual({ x: 0, y: 0 });

    // 390x520 portrait image at 2x inside 390x700 viewport:
    // scaledW = 780 -> maxX = (780 - 390)/2 = 195
    // scaledH = 1040 -> maxY = (1040 - 700)/2 = 170
    expect(
      clampColabOneImagePan({
        panX: 260,
        panY: -220,
        zoom: 2,
        baseWidth: 390,
        baseHeight: 520,
        viewportWidth: 390,
        viewportHeight: 700,
      }),
    ).toEqual({ x: 195, y: -170 });

    // Image narrower than viewport along Y stays centered along Y (maxY = 0)
    expect(
      clampColabOneImagePan({
        panX: 80,
        panY: 90,
        zoom: 1.5,
        baseWidth: 390,
        baseHeight: 260,
        viewportWidth: 390,
        viewportHeight: 700,
      }),
    ).toEqual({ x: 80, y: 0 });
  });

  it("applies soft rubber-band resistance only past boundaries", () => {
    expect(applyColabOneSoftRubberBand(50, -100, 100)).toBe(50);
    expect(applyColabOneSoftRubberBand(200, -100, 100, 0.3)).toBeCloseTo(130);
    expect(applyColabOneSoftRubberBand(-200, -100, 100, 0.3)).toBeCloseTo(-130);
  });

  it("keeps the focal point stationary during focal zoom", () => {
    // Center (200, 300); tap at (300, 350) -> relative (+100, +50)
    // Zooming 1x to 2x should pan by (-100, -50) so that image point (+100, +50)
    // renders at pan + u * zoom = (-100 + 200, -50 + 100) = (+100, +50).
    const next = computeColabOneFocalZoomTransform({
      currentZoom: 1,
      targetZoom: 2,
      panX: 0,
      panY: 0,
      focalX: 300,
      focalY: 350,
      centerX: 200,
      centerY: 300,
    });
    expect(next).toEqual({ zoom: 2, panX: -100, panY: -50 });
  });

  it("tracks simultaneous two-finger pinch scale and midpoint translation", () => {
    const res = computeColabOnePinchTransform({
      startZoom: 1,
      startPanX: 0,
      startPanY: 0,
      startDistance: 100,
      currentDistance: 200,
      startMidX: 250,
      startMidY: 300,
      currentMidX: 270,
      currentMidY: 320,
      centerX: 200,
      centerY: 300,
      minZoom: 1,
      maxZoom: 4,
    });
    // startRx = 50, curRx = 70, ratio = 2 -> panX = 70 - 50*2 = -30
    // startRy = 0, curRy = 20, ratio = 2 -> panY = 20 - 0*2 = 20
    expect(res.zoom).toBe(2);
    expect(res.panX).toBeCloseTo(-30);
    expect(res.panY).toBeCloseTo(20);

    // Overscaling above maxZoom is softly resisted
    const over = computeColabOnePinchTransform({
      startZoom: 2,
      startPanX: 0,
      startPanY: 0,
      startDistance: 100,
      currentDistance: 350, // raw 7x
      startMidX: 200,
      startMidY: 300,
      currentMidX: 200,
      currentMidY: 300,
      centerX: 200,
      centerY: 300,
      minZoom: 1,
      maxZoom: 4,
    });
    expect(over.zoom).toBeGreaterThan(4);
    expect(over.zoom).toBeLessThanOrEqual(4 * 1.18);
  });

  it("evaluates horizontal swipe by distance threshold or fast velocity flick", () => {
    // Slow short drag snaps back
    expect(
      evaluateColabOneHorizontalSwipe({
        dx: -30,
        velocityX: -0.1,
        viewportWidth: 390,
      }),
    ).toBe(0);
    // Long left drag steps to next (+1)
    expect(
      evaluateColabOneHorizontalSwipe({
        dx: -95,
        velocityX: -0.1,
        viewportWidth: 390,
      }),
    ).toBe(1);
    // Long right drag steps to previous (-1)
    expect(
      evaluateColabOneHorizontalSwipe({
        dx: 95,
        velocityX: 0.1,
        viewportWidth: 390,
      }),
    ).toBe(-1);
    // Fast short flick commits cleanly
    expect(
      evaluateColabOneHorizontalSwipe({
        dx: -32,
        velocityX: -0.55,
        viewportWidth: 390,
      }),
    ).toBe(1);
  });

  it("evaluates pull-down dismiss metrics and triggers past distance or flick velocity", () => {
    const gentle = evaluateColabOnePullDismiss({
      dy: 35,
      dx: 10,
      velocityY: 0.1,
      viewportHeight: 800,
    });
    expect(gentle.shouldDismiss).toBe(false);
    expect(gentle.scale).toBeLessThan(1);
    expect(gentle.backdropOpacity).toBeLessThan(1);

    const committed = evaluateColabOnePullDismiss({
      dy: 120,
      dx: 0,
      velocityY: 0.15,
      viewportHeight: 800,
    });
    expect(committed.shouldDismiss).toBe(true);

    const flick = evaluateColabOnePullDismiss({
      dy: 48,
      dx: 0,
      velocityY: 0.6,
      viewportHeight: 800,
    });
    expect(flick.shouldDismiss).toBe(true);
  });

  it("resolves double-tap focal zoom when at 1x and resets when zoomed", () => {
    const zoomedIn = resolveColabOneDoubleTapZoom({
      currentZoom: 1,
      tapX: 295,
      tapY: 350,
      centerX: 195,
      centerY: 350,
      baseWidth: 390,
      baseHeight: 520,
      viewportWidth: 390,
      viewportHeight: 700,
      doubleTapScale: 2,
    });
    expect(zoomedIn.zoom).toBe(2);
    expect(zoomedIn.panX).toBe(-100);
    expect(zoomedIn.panY).toBe(0);

    const reset = resolveColabOneDoubleTapZoom({
      currentZoom: 2,
      tapX: 295,
      tapY: 350,
      centerX: 195,
      centerY: 350,
      baseWidth: 390,
      baseHeight: 520,
      viewportWidth: 390,
      viewportHeight: 700,
    });
    expect(reset).toEqual({ zoom: 1, panX: 0, panY: 0 });
  });
});

function makePointerEvent(
  type: string,
  props: Partial<{
    pointerId: number;
    clientX: number;
    clientY: number;
    pointerType: string;
    button: number;
  }> = {},
): PointerEvent {
  return {
    type,
    pointerId: props.pointerId ?? 1,
    clientX: props.clientX ?? 0,
    clientY: props.clientY ?? 0,
    pointerType: props.pointerType ?? "touch",
    button: props.button ?? 0,
    target: null,
    currentTarget: null,
  } as unknown as PointerEvent;
}

describe("createColabOneStageGestureController stateful gestures", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-29T12:00:00Z"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  function createController(overrides?: {
    canZoom?: boolean;
    canSwipe?: boolean;
    canDismiss?: boolean;
  }) {
    const onStepItem = vi.fn();
    const onDismiss = vi.fn();
    const onSingleTap = vi.fn();
    const ctrl = createColabOneStageGestureController({
      getStageRect: () =>
        ({
          left: 0,
          top: 0,
          width: 390,
          height: 700,
          right: 390,
          bottom: 700,
        }) as DOMRect,
      getImageSize: () => ({ width: 390, height: 520 }),
      canZoom: () => overrides?.canZoom ?? true,
      canSwipe: () => overrides?.canSwipe ?? true,
      canDismiss: () => overrides?.canDismiss ?? true,
      onStepItem,
      onDismiss,
      onSingleTap,
    });
    return { ctrl, onStepItem, onDismiss, onSingleTap };
  }

  it("handles live horizontal swipe follow and commits cyclic step on release", () => {
    const { ctrl, onStepItem } = createController();
    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 250, clientY: 350 }));
    vi.advanceTimersByTime(20);
    ctrl.onPointerMove(makePointerEvent("pointermove", { clientX: 140, clientY: 352 }));
    expect(ctrl.activeMode.value).toBe("swipe-x");
    expect(ctrl.swipeOffsetX.value).toBe(-110);

    ctrl.onPointerEnd(makePointerEvent("pointerup", { clientX: 140, clientY: 352 }));
    expect(onStepItem).toHaveBeenCalledWith(1);
    expect(ctrl.swipeOffsetX.value).toBe(0);
    ctrl.dispose();
  });

  it("handles two-finger pinch zoom and snaps back to 1x if pinched below 1x", () => {
    const { ctrl } = createController();
    ctrl.onPointerDown(
      makePointerEvent("pointerdown", { pointerId: 1, clientX: 150, clientY: 350 }),
    );
    ctrl.onPointerDown(
      makePointerEvent("pointerdown", { pointerId: 2, clientX: 250, clientY: 350 }),
    );
    expect(ctrl.activeMode.value).toBe("pinch");

    // Spread fingers from 100px apart to 220px apart -> ~2.2x zoom
    ctrl.onPointerMove(
      makePointerEvent("pointermove", { pointerId: 1, clientX: 90, clientY: 350 }),
    );
    ctrl.onPointerMove(
      makePointerEvent("pointermove", { pointerId: 2, clientX: 310, clientY: 350 }),
    );
    expect(ctrl.zoom.value).toBeCloseTo(2.2, 1);

    // Lift both fingers -> keeps zoom clamped inside [1, 4]
    ctrl.onPointerEnd(
      makePointerEvent("pointerup", { pointerId: 2, clientX: 310, clientY: 350 }),
    );
    ctrl.onPointerEnd(
      makePointerEvent("pointerup", { pointerId: 1, clientX: 90, clientY: 350 }),
    );
    expect(ctrl.zoom.value).toBeCloseTo(2.2, 1);
    expect(ctrl.activeMode.value).toBe("idle");

    // Pinch below 1x -> springs cleanly back to 1x on release
    ctrl.onPointerDown(
      makePointerEvent("pointerdown", { pointerId: 3, clientX: 80, clientY: 350 }),
    );
    ctrl.onPointerDown(
      makePointerEvent("pointerdown", { pointerId: 4, clientX: 320, clientY: 350 }),
    );
    ctrl.onPointerMove(
      makePointerEvent("pointermove", { pointerId: 3, clientX: 180, clientY: 350 }),
    );
    ctrl.onPointerMove(
      makePointerEvent("pointermove", { pointerId: 4, clientX: 220, clientY: 350 }),
    );
    ctrl.onPointerEnd(
      makePointerEvent("pointerup", { pointerId: 3, clientX: 180, clientY: 350 }),
    );
    ctrl.onPointerEnd(
      makePointerEvent("pointerup", { pointerId: 4, clientX: 220, clientY: 350 }),
    );
    expect(ctrl.zoom.value).toBe(1);
    expect(ctrl.panX.value).toBe(0);
    expect(ctrl.panY.value).toBe(0);
    ctrl.dispose();
  });

  it("distinguishes single-tap immersive toggle from double-tap focal zoom", () => {
    const { ctrl, onSingleTap } = createController();

    // Single tap fires after double-tap window expires
    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 200, clientY: 350 }));
    vi.advanceTimersByTime(40);
    ctrl.onPointerEnd(makePointerEvent("pointerup", { clientX: 201, clientY: 350 }));
    expect(onSingleTap).not.toHaveBeenCalled();
    vi.advanceTimersByTime(300);
    expect(onSingleTap).toHaveBeenCalledTimes(1);

    // Double tap zooms in WITHOUT firing onSingleTap again
    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 260, clientY: 350 }));
    vi.advanceTimersByTime(30);
    ctrl.onPointerEnd(makePointerEvent("pointerup", { clientX: 260, clientY: 350 }));
    vi.advanceTimersByTime(120);
    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 262, clientY: 352 }));
    vi.advanceTimersByTime(30);
    ctrl.onPointerEnd(makePointerEvent("pointerup", { clientX: 262, clientY: 352 }));
    vi.advanceTimersByTime(350);

    expect(onSingleTap).toHaveBeenCalledTimes(1);
    expect(ctrl.zoom.value).toBeGreaterThan(2);

    // Double tap while zoomed resets to 1x
    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 200, clientY: 350 }));
    vi.advanceTimersByTime(30);
    ctrl.onPointerEnd(makePointerEvent("pointerup", { clientX: 200, clientY: 350 }));
    vi.advanceTimersByTime(120);
    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 201, clientY: 350 }));
    vi.advanceTimersByTime(30);
    ctrl.onPointerEnd(makePointerEvent("pointerup", { clientX: 201, clientY: 350 }));
    expect(ctrl.zoom.value).toBe(1);
    ctrl.dispose();
  });

  it("handles vertical pull-down dismiss at 1x zoom and blocks it while zoomed in", () => {
    const { ctrl, onDismiss } = createController();

    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 195, clientY: 200 }));
    vi.advanceTimersByTime(30);
    ctrl.onPointerMove(makePointerEvent("pointermove", { clientX: 197, clientY: 340 }));
    expect(ctrl.activeMode.value).toBe("pull-dismiss");
    expect(ctrl.backdropOpacity.value).toBeLessThan(0.8);

    ctrl.onPointerEnd(makePointerEvent("pointerup", { clientX: 197, clientY: 340 }));
    expect(onDismiss).toHaveBeenCalledTimes(1);

    // When zoomed in, downward drag pans instead of dismissing
    ctrl.setZoomLevel(2);
    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 195, clientY: 200 }));
    vi.advanceTimersByTime(30);
    ctrl.onPointerMove(makePointerEvent("pointermove", { clientX: 195, clientY: 340 }));
    expect(ctrl.activeMode.value).toBe("pan");
    ctrl.onPointerEnd(makePointerEvent("pointerup", { clientX: 195, clientY: 340 }));
    expect(onDismiss).toHaveBeenCalledTimes(1);
    ctrl.dispose();
  });

  it("treats lostpointercapture as a cancel so zeroed capture coordinates never trigger phantom swipes or dismisses", () => {
    const { ctrl, onStepItem, onDismiss, onSingleTap } = createController();
    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 250, clientY: 350 }));
    vi.advanceTimersByTime(16);
    ctrl.onPointerMove(makePointerEvent("pointermove", { clientX: 220, clientY: 350 }));
    expect(ctrl.activeMode.value).toBe("swipe-x");

    ctrl.onPointerEnd(
      makePointerEvent("lostpointercapture", { clientX: 0, clientY: 0 }),
    );
    expect(onStepItem).not.toHaveBeenCalled();
    expect(onDismiss).not.toHaveBeenCalled();
    expect(ctrl.swipeOffsetX.value).toBe(0);
    expect(ctrl.activeMode.value).toBe("idle");

    // Also never triggers single tap if lostpointercapture occurs during pending tap
    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 200, clientY: 350 }));
    vi.advanceTimersByTime(20);
    ctrl.onPointerEnd(
      makePointerEvent("lostpointercapture", { clientX: 200, clientY: 350 }),
    );
    vi.advanceTimersByTime(350);
    expect(onSingleTap).not.toHaveBeenCalled();
    ctrl.dispose();
  });

  it("decays stale flick velocity when the user pauses before lifting their finger", () => {
    const { ctrl, onStepItem } = createController();
    ctrl.onPointerDown(makePointerEvent("pointerdown", { clientX: 250, clientY: 350 }));
    vi.advanceTimersByTime(16);
    // Quick short drag (-34px in 16ms -> velocity ~ -2.1 px/ms, below distance threshold)
    ctrl.onPointerMove(makePointerEvent("pointermove", { clientX: 216, clientY: 350 }));
    expect(ctrl.activeMode.value).toBe("swipe-x");
    // User holds finger stationary for 180ms deciding not to switch, then lifts
    vi.advanceTimersByTime(180);
    ctrl.onPointerEnd(makePointerEvent("pointerup", { clientX: 216, clientY: 350 }));
    expect(onStepItem).not.toHaveBeenCalled();
    ctrl.dispose();
  });
});
