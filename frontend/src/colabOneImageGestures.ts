import { ref, type Ref } from "vue";
import { isColabOneReducedMotion } from "./colabOneMotion";

/**
 * Pure geometry math and unified multi-touch / pointer gesture controller for
 * ColabOne photo & media viewers (Output Gallery, Fashion Reference Lightbox,
 * Pose Reference Lightbox, and AI Model Studio Lightbox).
 *
 * Supports:
 * - Two-finger pinch-to-zoom anchored at the live midpoint + two-finger pan
 * - Double-tap (touch) & double-click (mouse) focal zoom toggle (1x <-> 2.25x)
 * - Single-finger pan when zoomed with soft rubber-band edge resistance
 * - Horizontal cyclic swipe with 1:1 live drag follow and velocity flick detection
 * - Vertical pull-down-to-close at 1x zoom with proportional scale-down & backdrop fade
 * - Single-tap callback for mobile immersive chrome toggle
 */

export const COLABONE_IMAGE_MIN_ZOOM = 0.5;
export const COLABONE_IMAGE_TOUCH_MIN_ZOOM = 1.0;
export const COLABONE_IMAGE_MAX_ZOOM = 4.0;
export const COLABONE_IMAGE_ZOOM_STEP = 0.25;
export const COLABONE_IMAGE_DOUBLE_TAP_ZOOM = 2.25;
export const COLABONE_IMAGE_DOUBLE_TAP_DELAY_MS = 280;
export const COLABONE_IMAGE_DOUBLE_TAP_MAX_DIST_PX = 32;
export const COLABONE_IMAGE_TAP_MAX_MOVE_PX = 10;
export const COLABONE_IMAGE_TAP_MAX_DURATION_MS = 320;
export const COLABONE_IMAGE_SWIPE_LOCK_PX = 8;
export const COLABONE_IMAGE_DISMISS_LOCK_PX = 10;

export type ColabOneGestureMode =
  | "idle"
  | "pending"
  | "pan"
  | "pinch"
  | "swipe-x"
  | "pull-dismiss";

export interface ColabOneImagePanBoundsInput {
  panX: number;
  panY: number;
  zoom: number;
  baseWidth: number;
  baseHeight: number;
  viewportWidth: number;
  viewportHeight: number;
}

export interface ColabOneFocalZoomInput {
  currentZoom: number;
  targetZoom: number;
  panX: number;
  panY: number;
  focalX: number;
  focalY: number;
  centerX: number;
  centerY: number;
}

export interface ColabOnePinchTransformInput {
  startZoom: number;
  startPanX: number;
  startPanY: number;
  startDistance: number;
  currentDistance: number;
  startMidX: number;
  startMidY: number;
  currentMidX: number;
  currentMidY: number;
  centerX: number;
  centerY: number;
  minZoom?: number;
  maxZoom?: number;
  overscaleMin?: number;
  overscaleMax?: number;
}

export interface ColabOneHorizontalSwipeInput {
  dx: number;
  velocityX: number;
  viewportWidth: number;
}

export interface ColabOnePullDismissInput {
  dy: number;
  dx: number;
  velocityY: number;
  viewportHeight: number;
}

export interface ColabOnePullDismissMetrics {
  offsetX: number;
  offsetY: number;
  scale: number;
  backdropOpacity: number;
  shouldDismiss: boolean;
}

export interface ColabOneDoubleTapZoomInput {
  currentZoom: number;
  tapX: number;
  tapY: number;
  centerX: number;
  centerY: number;
  baseWidth: number;
  baseHeight: number;
  viewportWidth: number;
  viewportHeight: number;
  doubleTapScale?: number;
  maxZoom?: number;
}

function clamp(min: number, value: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, value));
}

function roundZoom(value: number): number {
  return Math.round(value * 1000) / 1000;
}

export function applyColabOneSoftRubberBand(
  value: number,
  min: number,
  max: number,
  resistance = 0.32,
): number {
  if (!Number.isFinite(value)) return clamp(min, 0, max);
  if (value < min) {
    return min + (value - min) * resistance;
  }
  if (value > max) {
    return max + (value - max) * resistance;
  }
  return value;
}

export function computeColabOneImagePanLimits(params: {
  zoom: number;
  baseWidth: number;
  baseHeight: number;
  viewportWidth: number;
  viewportHeight: number;
}): { maxX: number; maxY: number } {
  const z = Number.isFinite(params.zoom) ? params.zoom : 1;
  if (z <= 1) {
    return { maxX: 0, maxY: 0 };
  }
  const viewW =
    Number.isFinite(params.viewportWidth) && params.viewportWidth > 0
      ? params.viewportWidth
      : 640;
  const viewH =
    Number.isFinite(params.viewportHeight) && params.viewportHeight > 0
      ? params.viewportHeight
      : 480;
  const baseW =
    Number.isFinite(params.baseWidth) && params.baseWidth > 0
      ? params.baseWidth
      : viewW;
  const baseH =
    Number.isFinite(params.baseHeight) && params.baseHeight > 0
      ? params.baseHeight
      : viewH;

  return {
    maxX: Math.max(0, (baseW * z - viewW) / 2),
    maxY: Math.max(0, (baseH * z - viewH) / 2),
  };
}

export function clampColabOneImagePan(
  input: ColabOneImagePanBoundsInput,
): { x: number; y: number } {
  if (!Number.isFinite(input.zoom) || input.zoom <= 1) {
    return { x: 0, y: 0 };
  }
  const { maxX, maxY } = computeColabOneImagePanLimits(input);
  return {
    x: clamp(-maxX, input.panX, maxX),
    y: clamp(-maxY, input.panY, maxY),
  };
}

/**
 * Computes the next (panX, panY) that keeps the image point under (focalX, focalY)
 * stationary on screen when zoom changes from currentZoom to targetZoom.
 */
export function computeColabOneFocalZoomTransform(
  input: ColabOneFocalZoomInput,
): { zoom: number; panX: number; panY: number } {
  const curZoom =
    Number.isFinite(input.currentZoom) && input.currentZoom > 0
      ? input.currentZoom
      : 1;
  const nextZoom =
    Number.isFinite(input.targetZoom) && input.targetZoom > 0
      ? input.targetZoom
      : curZoom;
  const rx = input.focalX - input.centerX;
  const ry = input.focalY - input.centerY;
  const ratio = nextZoom / curZoom;
  return {
    zoom: roundZoom(nextZoom),
    panX: rx - (rx - input.panX) * ratio,
    panY: ry - (ry - input.panY) * ratio,
  };
}

/**
 * Computes live pinch zoom + two-finger pan transform keeping the exact point
 * initially between the user's two fingers anchored under the moving midpoint.
 */
export function computeColabOnePinchTransform(
  input: ColabOnePinchTransformInput,
): { zoom: number; panX: number; panY: number } {
  const minZoom = input.minZoom ?? COLABONE_IMAGE_TOUCH_MIN_ZOOM;
  const maxZoom = input.maxZoom ?? COLABONE_IMAGE_MAX_ZOOM;
  const overscaleMin = input.overscaleMin ?? Math.min(0.65, minZoom);
  const overscaleMax = input.overscaleMax ?? maxZoom * 1.18;

  const safeStartDist =
    Number.isFinite(input.startDistance) && input.startDistance > 1
      ? input.startDistance
      : 1;
  const safeCurDist =
    Number.isFinite(input.currentDistance) && input.currentDistance > 1
      ? input.currentDistance
      : safeStartDist;
  const startZoom =
    Number.isFinite(input.startZoom) && input.startZoom > 0
      ? input.startZoom
      : 1;

  const rawZoom = startZoom * (safeCurDist / safeStartDist);
  let nextZoom = rawZoom;
  if (rawZoom < minZoom) {
    nextZoom = Math.max(
      overscaleMin,
      minZoom - (minZoom - rawZoom) * 0.45,
    );
  } else if (rawZoom > maxZoom) {
    nextZoom = Math.min(
      overscaleMax,
      maxZoom + (rawZoom - maxZoom) * 0.35,
    );
  }

  const startRx = input.startMidX - input.centerX;
  const startRy = input.startMidY - input.centerY;
  const curRx = input.currentMidX - input.centerX;
  const curRy = input.currentMidY - input.centerY;
  const ratio = nextZoom / startZoom;

  return {
    zoom: roundZoom(nextZoom),
    panX: curRx - (startRx - input.startPanX) * ratio,
    panY: curRy - (startRy - input.startPanY) * ratio,
  };
}

/**
 * Evaluates horizontal swipe gesture completion.
 * Returns -1 (previous item / swiped right), 1 (next item / swiped left), or 0 (snap back).
 */
export function evaluateColabOneHorizontalSwipe(
  input: ColabOneHorizontalSwipeInput,
): -1 | 0 | 1 {
  const dx = Number.isFinite(input.dx) ? input.dx : 0;
  const vx = Number.isFinite(input.velocityX) ? input.velocityX : 0;
  const vw =
    Number.isFinite(input.viewportWidth) && input.viewportWidth > 0
      ? input.viewportWidth
      : 390;

  const distanceThreshold = clamp(48, vw * 0.22, 84);
  const absDx = Math.abs(dx);
  const absVx = Math.abs(vx);
  const velocityMatchesDirection =
    absVx >= 0.35 && Math.sign(vx) === Math.sign(dx);

  if (absDx >= distanceThreshold || (absDx >= 24 && velocityMatchesDirection)) {
    return dx < 0 ? 1 : -1;
  }
  return 0;
}

/**
 * Evaluates vertical pull-down-to-close gesture metrics at 1x zoom.
 */
export function evaluateColabOnePullDismiss(
  input: ColabOnePullDismissInput,
): ColabOnePullDismissMetrics {
  const dy = Math.max(0, Number.isFinite(input.dy) ? input.dy : 0);
  const dx = Number.isFinite(input.dx) ? input.dx : 0;
  const vy = Number.isFinite(input.velocityY) ? input.velocityY : 0;
  const vh =
    Number.isFinite(input.viewportHeight) && input.viewportHeight > 0
      ? input.viewportHeight
      : 800;

  const scale = clamp(0.62, 1 - dy / Math.max(420, vh * 0.72), 1);
  const backdropOpacity = clamp(0.12, 1 - dy / Math.max(280, vh * 0.45), 1);
  const dismissThreshold = clamp(76, vh * 0.14, 108);
  const shouldDismiss =
    dy >= dismissThreshold || (dy >= 40 && vy >= 0.45);

  return {
    offsetX: Math.round(dx * 0.32 * 10) / 10,
    offsetY: Math.round(dy * 10) / 10,
    scale: Math.round(scale * 1000) / 1000,
    backdropOpacity: Math.round(backdropOpacity * 1000) / 1000,
    shouldDismiss,
  };
}

/**
 * Resolves double-tap / double-click focal zoom target: resets to 1x when zoomed in,
 * or zooms smoothly toward the tapped coordinate when at 1x.
 */
export function resolveColabOneDoubleTapZoom(
  input: ColabOneDoubleTapZoomInput,
): { zoom: number; panX: number; panY: number } {
  const curZoom = Number.isFinite(input.currentZoom) ? input.currentZoom : 1;
  if (curZoom > 1.05) {
    return { zoom: 1, panX: 0, panY: 0 };
  }
  const maxZoom = input.maxZoom ?? COLABONE_IMAGE_MAX_ZOOM;
  const targetZoom = clamp(
    1.25,
    input.doubleTapScale ?? COLABONE_IMAGE_DOUBLE_TAP_ZOOM,
    maxZoom,
  );
  const focal = computeColabOneFocalZoomTransform({
    currentZoom: curZoom <= 0 ? 1 : curZoom,
    targetZoom,
    panX: 0,
    panY: 0,
    focalX: input.tapX,
    focalY: input.tapY,
    centerX: input.centerX,
    centerY: input.centerY,
  });
  const clamped = clampColabOneImagePan({
    panX: focal.panX,
    panY: focal.panY,
    zoom: focal.zoom,
    baseWidth: input.baseWidth,
    baseHeight: input.baseHeight,
    viewportWidth: input.viewportWidth,
    viewportHeight: input.viewportHeight,
  });
  return {
    zoom: focal.zoom,
    panX: clamped.x,
    panY: clamped.y,
  };
}

export interface ColabOneStageGestureControllerOptions {
  getStageRect: () => DOMRect | null;
  getContentRect?: () => DOMRect | null;
  getImageSize: () => { width: number; height: number };
  canZoom: () => boolean;
  canSwipe: () => boolean;
  canDismiss: () => boolean;
  minZoom?: number;
  touchMinZoom?: number;
  maxZoom?: number;
  zoomStep?: number;
  doubleTapZoom?: number;
  onStepItem: (delta: -1 | 1) => void;
  onDismiss: () => void;
  onSingleTap?: () => void;
}

export interface ColabOneStageGestureController {
  zoom: Ref<number>;
  panX: Ref<number>;
  panY: Ref<number>;
  swipeOffsetX: Ref<number>;
  dismissOffsetX: Ref<number>;
  dismissOffsetY: Ref<number>;
  dismissScale: Ref<number>;
  backdropOpacity: Ref<number>;
  slideEnterX: Ref<number>;
  isInteracting: Ref<boolean>;
  activeMode: Ref<ColabOneGestureMode>;
  resetTransform: () => void;
  setZoomLevel: (nextZoom: number, focalClientPoint?: { x: number; y: number }) => void;
  zoomIn: () => void;
  zoomOut: () => void;
  clampCurrentPan: () => void;
  onWheel: (event: WheelEvent) => void;
  onDblClick: (event: MouseEvent) => void;
  onPointerDown: (event: PointerEvent) => void;
  onPointerMove: (event: PointerEvent) => void;
  onPointerEnd: (event: PointerEvent) => void;
  dispose: () => void;
}

interface ActivePointerRecord {
  id: number;
  x: number;
  y: number;
  pointerType: string;
}

function isStageInteractiveChild(target: EventTarget | null): boolean {
  if (
    !target ||
    typeof (target as Partial<Element>).closest !== "function"
  ) {
    return false;
  }
  return Boolean(
    (target as Element).closest(
      "button, a, input, select, textarea, video, audio, [role='button'], .ant-btn, .ant-segmented, .ant-popover, .ant-popconfirm",
    ),
  );
}

function prefersReducedMotion(): boolean {
  return isColabOneReducedMotion();
}

export function createColabOneStageGestureController(
  options: ColabOneStageGestureControllerOptions,
): ColabOneStageGestureController {
  const minZoom = options.minZoom ?? COLABONE_IMAGE_MIN_ZOOM;
  const touchMinZoom = options.touchMinZoom ?? COLABONE_IMAGE_TOUCH_MIN_ZOOM;
  const maxZoom = options.maxZoom ?? COLABONE_IMAGE_MAX_ZOOM;
  const zoomStep = options.zoomStep ?? COLABONE_IMAGE_ZOOM_STEP;
  const doubleTapZoom = options.doubleTapZoom ?? COLABONE_IMAGE_DOUBLE_TAP_ZOOM;

  const zoom = ref(1);
  const panX = ref(0);
  const panY = ref(0);
  const swipeOffsetX = ref(0);
  const dismissOffsetX = ref(0);
  const dismissOffsetY = ref(0);
  const dismissScale = ref(1);
  const backdropOpacity = ref(1);
  const slideEnterX = ref(0);
  const isInteracting = ref(false);
  const activeMode = ref<ColabOneGestureMode>("idle");

  const activePointers = new Map<number, ActivePointerRecord>();
  let primaryPointerId: number | null = null;
  let startX = 0;
  let startY = 0;
  let startTime = 0;
  let prevX = 0;
  let prevY = 0;
  let prevTime = 0;
  let velocityX = 0;
  let velocityY = 0;
  let startPanX = 0;
  let startPanY = 0;
  let maxMoveDist = 0;
  let wasMultiTouch = false;

  // Pinch state
  let pinchStartZoom = 1;
  let pinchStartPanX = 0;
  let pinchStartPanY = 0;
  let pinchStartDist = 1;
  let pinchStartMidX = 0;
  let pinchStartMidY = 0;

  // Tap / double-tap state
  let lastTap: { time: number; x: number; y: number } | null = null;
  let lastTouchDoubleTapAt = 0;
  let singleTapTimer: ReturnType<typeof setTimeout> | null = null;
  let slideEnterRaf1: number | null = null;
  let slideEnterRaf2: number | null = null;

  function clearSingleTapTimer() {
    if (singleTapTimer !== null) {
      clearTimeout(singleTapTimer);
      singleTapTimer = null;
    }
  }

  function clearSlideEnterTimers() {
    if (typeof window !== "undefined") {
      if (slideEnterRaf1 !== null) {
        window.cancelAnimationFrame(slideEnterRaf1);
        slideEnterRaf1 = null;
      }
      if (slideEnterRaf2 !== null) {
        window.cancelAnimationFrame(slideEnterRaf2);
        slideEnterRaf2 = null;
      }
    }
    slideEnterX.value = 0;
  }

  function getViewportMetrics() {
    const stageRect = options.getStageRect();
    const contentRect = options.getContentRect?.() ?? stageRect;
    const imgSize = options.getImageSize();
    const viewportWidth = contentRect?.width || stageRect?.width || 640;
    const viewportHeight = contentRect?.height || stageRect?.height || 480;
    const centerX = contentRect
      ? contentRect.left + contentRect.width / 2
      : viewportWidth / 2;
    const centerY = contentRect
      ? contentRect.top + contentRect.height / 2
      : viewportHeight / 2;
    return {
      viewportWidth,
      viewportHeight,
      centerX,
      centerY,
      baseWidth: imgSize.width || viewportWidth,
      baseHeight: imgSize.height || viewportHeight,
    };
  }

  function clampCurrentPan() {
    if (zoom.value <= 1) {
      panX.value = 0;
      panY.value = 0;
      return;
    }
    const m = getViewportMetrics();
    const bounded = clampColabOneImagePan({
      panX: panX.value,
      panY: panY.value,
      zoom: zoom.value,
      baseWidth: m.baseWidth,
      baseHeight: m.baseHeight,
      viewportWidth: m.viewportWidth,
      viewportHeight: m.viewportHeight,
    });
    panX.value = bounded.x;
    panY.value = bounded.y;
  }

  function clearTransientOffsets() {
    swipeOffsetX.value = 0;
    dismissOffsetX.value = 0;
    dismissOffsetY.value = 0;
    dismissScale.value = 1;
    backdropOpacity.value = 1;
  }

  function resetTransform() {
    clearSingleTapTimer();
    clearSlideEnterTimers();
    activePointers.clear();
    primaryPointerId = null;
    wasMultiTouch = false;
    zoom.value = 1;
    panX.value = 0;
    panY.value = 0;
    clearTransientOffsets();
    isInteracting.value = false;
    activeMode.value = "idle";
  }

  function setZoomLevel(
    next: number,
    focalClientPoint?: { x: number; y: number },
  ) {
    clearSlideEnterTimers();
    const clampedZoom = clamp(minZoom, roundZoom(next), maxZoom);
    if (clampedZoom <= 1) {
      zoom.value = clampedZoom;
      panX.value = 0;
      panY.value = 0;
      return;
    }
    const m = getViewportMetrics();
    if (focalClientPoint) {
      const focal = computeColabOneFocalZoomTransform({
        currentZoom: zoom.value,
        targetZoom: clampedZoom,
        panX: panX.value,
        panY: panY.value,
        focalX: focalClientPoint.x,
        focalY: focalClientPoint.y,
        centerX: m.centerX,
        centerY: m.centerY,
      });
      const bounded = clampColabOneImagePan({
        panX: focal.panX,
        panY: focal.panY,
        zoom: clampedZoom,
        baseWidth: m.baseWidth,
        baseHeight: m.baseHeight,
        viewportWidth: m.viewportWidth,
        viewportHeight: m.viewportHeight,
      });
      zoom.value = clampedZoom;
      panX.value = bounded.x;
      panY.value = bounded.y;
      return;
    }
    zoom.value = clampedZoom;
    clampCurrentPan();
  }

  function zoomIn() {
    if (!options.canZoom()) return;
    setZoomLevel(zoom.value + zoomStep);
  }

  function zoomOut() {
    if (!options.canZoom()) return;
    setZoomLevel(zoom.value - zoomStep);
  }

  function triggerSlideEnter(direction: -1 | 1) {
    clearSlideEnterTimers();
    if (prefersReducedMotion() || typeof window === "undefined") {
      return;
    }
    slideEnterX.value = direction > 0 ? 72 : -72;
    isInteracting.value = true;
    slideEnterRaf1 = window.requestAnimationFrame(() => {
      slideEnterRaf1 = null;
      isInteracting.value = false;
      slideEnterRaf2 = window.requestAnimationFrame(() => {
        slideEnterRaf2 = null;
        slideEnterX.value = 0;
      });
    });
  }

  function beginPinchFromActivePointers() {
    const pair = Array.from(activePointers.values()).slice(0, 2);
    if (pair.length < 2) return;
    const [p1, p2] = pair;
    clearSingleTapTimer();
    lastTap = null;
    clearTransientOffsets();
    wasMultiTouch = true;
    activeMode.value = "pinch";
    isInteracting.value = true;
    pinchStartZoom = zoom.value;
    pinchStartPanX = panX.value;
    pinchStartPanY = panY.value;
    pinchStartDist = Math.max(10, Math.hypot(p2.x - p1.x, p2.y - p1.y));
    pinchStartMidX = (p1.x + p2.x) / 2;
    pinchStartMidY = (p1.y + p2.y) / 2;
  }

  function handleTouchTap(x: number, y: number) {
    const now = Date.now();
    if (
      lastTap &&
      now - lastTap.time <= COLABONE_IMAGE_DOUBLE_TAP_DELAY_MS &&
      Math.hypot(x - lastTap.x, y - lastTap.y) <=
        COLABONE_IMAGE_DOUBLE_TAP_MAX_DIST_PX
    ) {
      clearSingleTapTimer();
      lastTap = null;
      lastTouchDoubleTapAt = now;
      if (options.canZoom()) {
        const m = getViewportMetrics();
        const next = resolveColabOneDoubleTapZoom({
          currentZoom: zoom.value,
          tapX: x,
          tapY: y,
          centerX: m.centerX,
          centerY: m.centerY,
          baseWidth: m.baseWidth,
          baseHeight: m.baseHeight,
          viewportWidth: m.viewportWidth,
          viewportHeight: m.viewportHeight,
          doubleTapScale: doubleTapZoom,
          maxZoom,
        });
        zoom.value = next.zoom;
        panX.value = next.panX;
        panY.value = next.panY;
      }
      return;
    }

    lastTap = { time: now, x, y };
    clearSingleTapTimer();
    if (options.onSingleTap) {
      singleTapTimer = setTimeout(() => {
        singleTapTimer = null;
        lastTap = null;
        options.onSingleTap?.();
      }, COLABONE_IMAGE_DOUBLE_TAP_DELAY_MS);
    }
  }

  function onWheel(event: WheelEvent) {
    if (!options.canZoom()) return;
    if (event.deltaY === 0) return;
    let nextZoom: number;
    if (event.deltaMode === 0) {
      const sensitivity = event.ctrlKey ? 0.008 : 0.0025;
      const exponent = clamp(-0.35, -event.deltaY * sensitivity, 0.35);
      nextZoom = zoom.value * Math.exp(exponent);
    } else {
      const stepFactor = 1 + zoomStep;
      nextZoom =
        event.deltaY < 0 ? zoom.value * stepFactor : zoom.value / stepFactor;
    }
    setZoomLevel(nextZoom, { x: event.clientX, y: event.clientY });
  }

  function onDblClick(event: MouseEvent) {
    if (Date.now() - lastTouchDoubleTapAt < 450) return;
    if (isStageInteractiveChild(event.target)) return;
    if (!options.canZoom()) return;
    clearSlideEnterTimers();
    const m = getViewportMetrics();
    const next = resolveColabOneDoubleTapZoom({
      currentZoom: zoom.value,
      tapX: event.clientX,
      tapY: event.clientY,
      centerX: m.centerX,
      centerY: m.centerY,
      baseWidth: m.baseWidth,
      baseHeight: m.baseHeight,
      viewportWidth: m.viewportWidth,
      viewportHeight: m.viewportHeight,
      doubleTapScale: doubleTapZoom,
      maxZoom,
    });
    zoom.value = next.zoom;
    panX.value = next.panX;
    panY.value = next.panY;
  }

  function onPointerDown(event: PointerEvent) {
    if (isStageInteractiveChild(event.target)) return;
    const pointerType = event.pointerType || "mouse";
    if (pointerType === "mouse" && event.button !== 0) return;
    if (pointerType === "mouse" && (!options.canZoom() || zoom.value <= 1.02)) {
      return;
    }

    clearSlideEnterTimers();
    const target = event.currentTarget as HTMLElement | null;
    if (target && typeof target.setPointerCapture === "function") {
      try {
        target.setPointerCapture(event.pointerId);
      } catch {
        // Ignore capture errors in synthetic/test environments.
      }
    }

    activePointers.set(event.pointerId, {
      id: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      pointerType,
    });

    if (activePointers.size >= 2) {
      if (options.canZoom()) {
        beginPinchFromActivePointers();
      } else {
        clearSingleTapTimer();
        clearTransientOffsets();
        wasMultiTouch = true;
        activeMode.value = "idle";
        isInteracting.value = false;
      }
      return;
    }

    const now = Date.now();
    primaryPointerId = event.pointerId;
    startX = event.clientX;
    startY = event.clientY;
    startTime = now;
    prevX = event.clientX;
    prevY = event.clientY;
    prevTime = now;
    velocityX = 0;
    velocityY = 0;
    startPanX = panX.value;
    startPanY = panY.value;
    maxMoveDist = 0;
    wasMultiTouch = false;

    if (options.canZoom() && zoom.value > 1.02) {
      activeMode.value = "pan";
      isInteracting.value = true;
    } else {
      activeMode.value = "pending";
      isInteracting.value = false;
    }
  }

  function onPointerMove(event: PointerEvent) {
    const rec = activePointers.get(event.pointerId);
    if (!rec) return;
    rec.x = event.clientX;
    rec.y = event.clientY;

    if (activeMode.value === "pinch" && activePointers.size >= 2) {
      const pair = Array.from(activePointers.values()).slice(0, 2);
      const [p1, p2] = pair;
      const curDist = Math.max(10, Math.hypot(p2.x - p1.x, p2.y - p1.y));
      const curMidX = (p1.x + p2.x) / 2;
      const curMidY = (p1.y + p2.y) / 2;
      const m = getViewportMetrics();
      const transformed = computeColabOnePinchTransform({
        startZoom: pinchStartZoom,
        startPanX: pinchStartPanX,
        startPanY: pinchStartPanY,
        startDistance: pinchStartDist,
        currentDistance: curDist,
        startMidX: pinchStartMidX,
        startMidY: pinchStartMidY,
        currentMidX: curMidX,
        currentMidY: curMidY,
        centerX: m.centerX,
        centerY: m.centerY,
        minZoom: touchMinZoom,
        maxZoom,
      });
      zoom.value = transformed.zoom;
      panX.value = transformed.panX;
      panY.value = transformed.panY;
      return;
    }

    if (activePointers.size !== 1 || event.pointerId !== primaryPointerId) {
      return;
    }

    const now = Date.now();
    const dt = Math.max(1, now - prevTime);
    const stepDx = event.clientX - prevX;
    const stepDy = event.clientY - prevY;
    if (dt <= 80) {
      velocityX = stepDx / dt;
      velocityY = stepDy / dt;
    }
    prevX = event.clientX;
    prevY = event.clientY;
    prevTime = now;

    const dx = event.clientX - startX;
    const dy = event.clientY - startY;
    const dist = Math.hypot(dx, dy);
    if (dist > maxMoveDist) {
      maxMoveDist = dist;
    }

    if (activeMode.value === "pending") {
      if (rec.pointerType === "mouse") {
        return;
      }
      if (dist < COLABONE_IMAGE_SWIPE_LOCK_PX) {
        return;
      }
      if (options.canSwipe() && Math.abs(dx) > Math.abs(dy) * 1.15) {
        clearSingleTapTimer();
        lastTap = null;
        activeMode.value = "swipe-x";
        isInteracting.value = true;
      } else if (
        options.canDismiss() &&
        dy >= COLABONE_IMAGE_DISMISS_LOCK_PX &&
        dy > Math.abs(dx) * 1.2
      ) {
        clearSingleTapTimer();
        lastTap = null;
        activeMode.value = "pull-dismiss";
        isInteracting.value = true;
      } else {
        return;
      }
    }

    if (activeMode.value === "pan") {
      const m = getViewportMetrics();
      const { maxX, maxY } = computeColabOneImagePanLimits({
        zoom: zoom.value,
        baseWidth: m.baseWidth,
        baseHeight: m.baseHeight,
        viewportWidth: m.viewportWidth,
        viewportHeight: m.viewportHeight,
      });
      const rawX = startPanX + dx;
      const rawY = startPanY + dy;
      if (rec.pointerType === "mouse") {
        panX.value = clamp(-maxX, rawX, maxX);
        panY.value = clamp(-maxY, rawY, maxY);
      } else {
        panX.value = applyColabOneSoftRubberBand(rawX, -maxX, maxX);
        panY.value = applyColabOneSoftRubberBand(rawY, -maxY, maxY);
      }
      return;
    }

    if (activeMode.value === "swipe-x") {
      swipeOffsetX.value = dx;
      return;
    }

    if (activeMode.value === "pull-dismiss") {
      const m = getViewportMetrics();
      const metrics = evaluateColabOnePullDismiss({
        dy,
        dx,
        velocityY,
        viewportHeight: m.viewportHeight,
      });
      dismissOffsetX.value = metrics.offsetX;
      dismissOffsetY.value = metrics.offsetY;
      dismissScale.value = metrics.scale;
      backdropOpacity.value = metrics.backdropOpacity;
    }
  }

  function onPointerEnd(event: PointerEvent) {
    const rec = activePointers.get(event.pointerId);
    if (!rec) return;

    const target = event.currentTarget as HTMLElement | null;
    if (
      target &&
      typeof target.releasePointerCapture === "function" &&
      typeof target.hasPointerCapture === "function" &&
      target.hasPointerCapture(event.pointerId)
    ) {
      try {
        target.releasePointerCapture(event.pointerId);
      } catch {
        // Ignore release failures.
      }
    }

    activePointers.delete(event.pointerId);
    const isCancel =
      event.type === "pointercancel" || event.type === "lostpointercapture";

    if (activeMode.value === "pinch") {
      if (activePointers.size >= 2) {
        beginPinchFromActivePointers();
        return;
      }
      if (activePointers.size === 1) {
        const remaining = Array.from(activePointers.values())[0];
        primaryPointerId = remaining.id;
        startX = remaining.x;
        startY = remaining.y;
        prevX = remaining.x;
        prevY = remaining.y;
        prevTime = Date.now();
        if (zoom.value > maxZoom) {
          zoom.value = maxZoom;
          clampCurrentPan();
        }
        startPanX = panX.value;
        startPanY = panY.value;
        if (zoom.value > touchMinZoom + 0.02) {
          activeMode.value = "pan";
          isInteracting.value = true;
        } else {
          zoom.value = touchMinZoom;
          panX.value = 0;
          panY.value = 0;
          activeMode.value = "idle";
          isInteracting.value = false;
        }
        return;
      }
      // All fingers lifted after pinch: settle cleanly within [touchMinZoom, maxZoom].
      isInteracting.value = false;
      activeMode.value = "idle";
      primaryPointerId = null;
      if (zoom.value < touchMinZoom + 0.02) {
        zoom.value = touchMinZoom;
        panX.value = 0;
        panY.value = 0;
      } else {
        if (zoom.value > maxZoom) {
          zoom.value = maxZoom;
        }
        clampCurrentPan();
      }
      return;
    }

    if (event.pointerId !== primaryPointerId) {
      return;
    }

    const finishedMode = activeMode.value;
    const now = Date.now();
    const dx = event.clientX - startX;
    const dy = event.clientY - startY;
    const duration = Math.max(1, now - startTime);
    const isVelocityFresh = now - prevTime <= 90;
    const recentVx = isVelocityFresh ? velocityX : 0;
    const recentVy = isVelocityFresh ? velocityY : 0;
    const avgVx = dx / duration;
    const avgVy = dy / duration;
    const effectiveVx =
      recentVx !== 0 &&
      (Math.sign(recentVx) === Math.sign(avgVx) || Math.abs(avgVx) < 0.05) &&
      Math.abs(recentVx) > Math.abs(avgVx)
        ? recentVx
        : recentVx !== 0 && Math.sign(recentVx) !== Math.sign(dx)
          ? recentVx
          : avgVx;
    const effectiveVy =
      recentVy !== 0 &&
      (Math.sign(recentVy) === Math.sign(avgVy) || Math.abs(avgVy) < 0.05) &&
      Math.abs(recentVy) > Math.abs(avgVy)
        ? recentVy
        : recentVy !== 0 && Math.sign(recentVy) !== Math.sign(dy)
          ? recentVy
          : avgVy;

    primaryPointerId = null;
    activeMode.value = "idle";
    isInteracting.value = false;

    if (finishedMode === "swipe-x") {
      const m = getViewportMetrics();
      const step = isCancel
        ? 0
        : evaluateColabOneHorizontalSwipe({
            dx,
            velocityX: effectiveVx,
            viewportWidth: m.viewportWidth,
          });
      swipeOffsetX.value = 0;
      if (step !== 0 && options.canSwipe()) {
        options.onStepItem(step);
        triggerSlideEnter(step);
      }
      return;
    }

    if (finishedMode === "pull-dismiss") {
      const m = getViewportMetrics();
      const metrics = evaluateColabOnePullDismiss({
        dy,
        dx,
        velocityY: effectiveVy,
        viewportHeight: m.viewportHeight,
      });
      clearTransientOffsets();
      if (!isCancel && metrics.shouldDismiss && options.canDismiss()) {
        options.onDismiss();
      }
      return;
    }

    if (finishedMode === "pan") {
      if (zoom.value < touchMinZoom + 0.02 && rec.pointerType !== "mouse") {
        zoom.value = touchMinZoom;
        panX.value = 0;
        panY.value = 0;
      } else {
        clampCurrentPan();
      }
      if (
        !isCancel &&
        rec.pointerType === "touch" &&
        !wasMultiTouch &&
        maxMoveDist < COLABONE_IMAGE_TAP_MAX_MOVE_PX &&
        duration < COLABONE_IMAGE_TAP_MAX_DURATION_MS
      ) {
        handleTouchTap(event.clientX, event.clientY);
      }
      return;
    }

    if (
      finishedMode === "pending" &&
      !isCancel &&
      rec.pointerType === "touch" &&
      !wasMultiTouch &&
      maxMoveDist < COLABONE_IMAGE_TAP_MAX_MOVE_PX &&
      duration < COLABONE_IMAGE_TAP_MAX_DURATION_MS
    ) {
      handleTouchTap(event.clientX, event.clientY);
    }
  }

  function dispose() {
    clearSingleTapTimer();
    clearSlideEnterTimers();
    activePointers.clear();
  }

  return {
    zoom,
    panX,
    panY,
    swipeOffsetX,
    dismissOffsetX,
    dismissOffsetY,
    dismissScale,
    backdropOpacity,
    slideEnterX,
    isInteracting,
    activeMode,
    resetTransform,
    setZoomLevel,
    zoomIn,
    zoomOut,
    clampCurrentPan,
    onWheel,
    onDblClick,
    onPointerDown,
    onPointerMove,
    onPointerEnd,
    dispose,
  };
}
