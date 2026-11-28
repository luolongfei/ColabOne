/**
 * Pure geometry & drag-to-scroll helpers for ColabOne always-visible
 * horizontal scrollbar rails (such as the Fashion Pose Studio shot strip).
 */

export const COLABONE_HORIZONTAL_SCROLL_OVERFLOW_EPSILON_PX = 1;
export const COLABONE_HORIZONTAL_SCROLL_MIN_THUMB_PX = 36;
export const COLABONE_HORIZONTAL_SCROLL_DRAG_THRESHOLD_PX = 5;

export interface ColabOneHorizontalScrollInput {
  scrollLeft: number;
  scrollWidth: number;
  clientWidth: number;
  trackWidth?: number;
  minThumbPx?: number;
}

export interface ColabOneHorizontalScrollMetrics {
  scrollLeft: number;
  maxScroll: number;
  hasOverflow: boolean;
  canScrollLeft: boolean;
  canScrollRight: boolean;
  progress: number;
  percent: number;
  trackWidth: number;
  thumbWidth: number;
  thumbOffset: number;
  maxThumbOffset: number;
}

function clampFinite(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  if (value <= min) return min;
  if (value >= max) return max;
  return value;
}

export function computeColabOneHorizontalScrollMetrics(
  input: ColabOneHorizontalScrollInput,
): ColabOneHorizontalScrollMetrics {
  const clientWidth = Math.max(0, Number.isFinite(input.clientWidth) ? input.clientWidth : 0);
  const scrollWidth = Math.max(
    clientWidth,
    Number.isFinite(input.scrollWidth) ? input.scrollWidth : 0,
  );
  const maxScroll = Math.max(0, scrollWidth - clientWidth);
  const hasOverflow =
    clientWidth > 0 && maxScroll > COLABONE_HORIZONTAL_SCROLL_OVERFLOW_EPSILON_PX;
  const scrollLeft = hasOverflow ? clampFinite(input.scrollLeft, 0, maxScroll) : 0;

  const rawTrackWidth =
    typeof input.trackWidth === "number" &&
    Number.isFinite(input.trackWidth) &&
    input.trackWidth > 0
      ? input.trackWidth
      : clientWidth;
  const trackWidth = Math.max(0, rawTrackWidth);

  const minThumbPx = Math.max(
    12,
    typeof input.minThumbPx === "number" && Number.isFinite(input.minThumbPx)
      ? input.minThumbPx
      : COLABONE_HORIZONTAL_SCROLL_MIN_THUMB_PX,
  );

  if (!hasOverflow || trackWidth <= 0) {
    return {
      scrollLeft: 0,
      maxScroll: 0,
      hasOverflow: false,
      canScrollLeft: false,
      canScrollRight: false,
      progress: 0,
      percent: 0,
      trackWidth,
      thumbWidth: trackWidth,
      thumbOffset: 0,
      maxThumbOffset: 0,
    };
  }

  const visibleRatio = clampFinite(clientWidth / scrollWidth, 0, 1);
  const proportionalThumb = Math.round(trackWidth * visibleRatio);
  const thumbWidth = clampFinite(
    Math.max(minThumbPx, proportionalThumb),
    Math.min(minThumbPx, trackWidth),
    trackWidth,
  );
  const maxThumbOffset = Math.max(0, trackWidth - thumbWidth);
  const progress = maxScroll > 0 ? clampFinite(scrollLeft / maxScroll, 0, 1) : 0;
  const thumbOffset = maxThumbOffset * progress;

  return {
    scrollLeft,
    maxScroll,
    hasOverflow: true,
    canScrollLeft: scrollLeft > COLABONE_HORIZONTAL_SCROLL_OVERFLOW_EPSILON_PX,
    canScrollRight:
      scrollLeft < maxScroll - COLABONE_HORIZONTAL_SCROLL_OVERFLOW_EPSILON_PX,
    progress,
    percent: Math.round(progress * 100),
    trackWidth,
    thumbWidth,
    thumbOffset,
    maxThumbOffset,
  };
}

export function computeColabOneTrackClickScrollLeft(params: {
  clickOffsetX: number;
  thumbWidth: number;
  trackWidth: number;
  maxScroll: number;
}): number {
  const maxScroll = Math.max(0, Number.isFinite(params.maxScroll) ? params.maxScroll : 0);
  const trackWidth = Math.max(0, Number.isFinite(params.trackWidth) ? params.trackWidth : 0);
  const thumbWidth = clampFinite(params.thumbWidth, 0, trackWidth);
  const maxThumbOffset = Math.max(0, trackWidth - thumbWidth);
  if (maxScroll <= 0 || maxThumbOffset <= 0) return 0;

  const targetOffset = clampFinite(
    params.clickOffsetX - thumbWidth / 2,
    0,
    maxThumbOffset,
  );
  return (targetOffset / maxThumbOffset) * maxScroll;
}

export function computeColabOneThumbDragScrollLeft(params: {
  startScrollLeft: number;
  deltaX: number;
  maxThumbOffset: number;
  maxScroll: number;
}): number {
  const maxScroll = Math.max(0, Number.isFinite(params.maxScroll) ? params.maxScroll : 0);
  const maxThumbOffset = Math.max(
    0,
    Number.isFinite(params.maxThumbOffset) ? params.maxThumbOffset : 0,
  );
  if (maxScroll <= 0 || maxThumbOffset <= 0) return 0;

  const start = clampFinite(params.startScrollLeft, 0, maxScroll);
  const deltaX = Number.isFinite(params.deltaX) ? params.deltaX : 0;
  const scrollDelta = (deltaX / maxThumbOffset) * maxScroll;
  return clampFinite(start + scrollDelta, 0, maxScroll);
}

export function computeColabOneStripDragScrollLeft(params: {
  startScrollLeft: number;
  deltaX: number;
  maxScroll: number;
}): number {
  const maxScroll = Math.max(0, Number.isFinite(params.maxScroll) ? params.maxScroll : 0);
  if (maxScroll <= 0) return 0;
  const start = clampFinite(params.startScrollLeft, 0, maxScroll);
  const deltaX = Number.isFinite(params.deltaX) ? params.deltaX : 0;
  return clampFinite(start - deltaX, 0, maxScroll);
}
