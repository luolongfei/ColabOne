import { isColabOneReducedMotion } from "./colabOneMotion";

export interface ColabOneScrollBannerOptions {
  /** Minimum visible gap above the banner inside its scroll container (default: 18px). */
  topGapPx?: number;
  /** Minimum visible gap below the banner inside its scroll container (default: 16px). */
  bottomGapPx?: number;
  /** Optional explicit scroll behavior; defaults to "smooth" unless reduced motion is preferred. */
  behavior?: ScrollBehavior;
}

const COLABONE_DEFAULT_BANNER_TOP_GAP_PX = 18;
const COLABONE_DEFAULT_BANNER_BOTTOM_GAP_PX = 16;

function resolveColabOneScrollBehavior(
  explicit?: ScrollBehavior,
): ScrollBehavior {
  if (explicit) return explicit;
  if (isColabOneReducedMotion()) {
    return "auto";
  }
  return "smooth";
}

function isColabOneScrollableY(el: HTMLElement): boolean {
  if (el.scrollHeight <= el.clientHeight + 1) return false;
  if (typeof window === "undefined" || typeof window.getComputedStyle !== "function") {
    return true;
  }
  const overflowY = window.getComputedStyle(el).overflowY;
  return (
    overflowY === "auto" ||
    overflowY === "scroll" ||
    overflowY === "overlay"
  );
}

function scrollElementToTop(
  el: HTMLElement,
  top: number,
  behavior: ScrollBehavior,
): void {
  if (typeof el.scrollTo === "function") {
    try {
      el.scrollTo({ top, behavior });
      return;
    } catch {
      // Fall back to direct scrollTop assignment in minimal DOM environments.
    }
  }
  el.scrollTop = top;
}

/**
 * Scrolls ancestor scroll containers so an inline alert/error banner is fully
 * inside the visible viewport with a comfortable top gap above it.
 */
export function colabOneScrollBannerIntoView(
  target: HTMLElement | null | undefined,
  options: ColabOneScrollBannerOptions = {},
): boolean {
  if (!target || typeof target.getBoundingClientRect !== "function") {
    return false;
  }
  const topGapPx = Math.max(
    0,
    options.topGapPx ?? COLABONE_DEFAULT_BANNER_TOP_GAP_PX,
  );
  const bottomGapPx = Math.max(
    0,
    options.bottomGapPx ?? COLABONE_DEFAULT_BANNER_BOTTOM_GAP_PX,
  );
  const behavior = resolveColabOneScrollBehavior(options.behavior);

  const initialTargetRect = target.getBoundingClientRect();
  if (initialTargetRect.width === 0 && initialTargetRect.height === 0) {
    return false;
  }
  let cumulativeShiftY = 0;
  let scrolledAny = false;
  let sawScrollableAncestor = false;

  const docBody = typeof document !== "undefined" ? document.body : null;
  const docEl =
    typeof document !== "undefined" ? document.documentElement : null;
  let ancestor = target.parentElement;
  while (ancestor && ancestor !== docBody && ancestor !== docEl) {
    if (isColabOneScrollableY(ancestor)) {
      sawScrollableAncestor = true;
      const containerRect = ancestor.getBoundingClientRect();
      // Account for CSS transform scaling (e.g. AntD modal zoom-in transitions)
      // because getBoundingClientRect() returns transformed visual pixels while
      // scrollTop and clientHeight operate in unscaled CSS layout pixels.
      const rawScaleY =
        ancestor.offsetHeight > 0 && containerRect.height > 0
          ? containerRect.height / ancestor.offsetHeight
          : 1;
      const scaleY =
        Number.isFinite(rawScaleY) && rawScaleY > 0.01 ? rawScaleY : 1;
      const targetTop = initialTargetRect.top + cumulativeShiftY;
      const targetBottom = initialTargetRect.bottom + cumulativeShiftY;
      const minVisibleTop = containerRect.top + topGapPx * scaleY;
      const maxVisibleBottom = containerRect.bottom - bottomGapPx * scaleY;
      const maxScrollTop = Math.max(
        0,
        ancestor.scrollHeight - ancestor.clientHeight,
      );

      let desiredScrollTop: number | null = null;
      if (targetTop < minVisibleTop) {
        const targetTopInContent =
          (targetTop - containerRect.top) / scaleY + ancestor.scrollTop;
        desiredScrollTop = Math.max(0, targetTopInContent - topGapPx);
      } else if (targetBottom > maxVisibleBottom) {
        const targetTopInContent =
          (targetTop - containerRect.top) / scaleY + ancestor.scrollTop;
        const targetBottomInContent =
          (targetBottom - containerRect.top) / scaleY + ancestor.scrollTop;
        const minScrollForBottom =
          targetBottomInContent - ancestor.clientHeight + bottomGapPx;
        const maxScrollWithTopGap = Math.max(0, targetTopInContent - topGapPx);
        desiredScrollTop = Math.max(
          0,
          Math.min(minScrollForBottom, maxScrollWithTopGap),
        );
      }

      if (desiredScrollTop !== null) {
        const clamped = Math.min(
          maxScrollTop,
          Math.max(0, Math.round(desiredScrollTop)),
        );
        if (Math.abs(clamped - ancestor.scrollTop) >= 1) {
          const prevScrollTop = ancestor.scrollTop;
          scrollElementToTop(ancestor, clamped, behavior);
          cumulativeShiftY += (prevScrollTop - clamped) * scaleY;
          scrolledAny = true;
        }
      }
    }
    ancestor = ancestor.parentElement;
  }

  if (
    !sawScrollableAncestor &&
    typeof window !== "undefined" &&
    typeof document !== "undefined" &&
    document.documentElement.scrollHeight > window.innerHeight + 1
  ) {
    const targetTop = initialTargetRect.top + cumulativeShiftY;
    const targetBottom = initialTargetRect.bottom + cumulativeShiftY;
    const currentY = window.scrollY || window.pageYOffset || 0;
    const maxWindowScroll = Math.max(
      0,
      document.documentElement.scrollHeight - window.innerHeight,
    );
    let desiredY: number | null = null;
    if (targetTop < topGapPx) {
      desiredY = Math.max(0, targetTop + currentY - topGapPx);
    } else if (targetBottom > window.innerHeight - bottomGapPx) {
      const minForBottom =
        targetBottom + currentY - window.innerHeight + bottomGapPx;
      const maxWithTopGap = Math.max(0, targetTop + currentY - topGapPx);
      desiredY = Math.max(0, Math.min(minForBottom, maxWithTopGap));
    }
    if (desiredY !== null) {
      const clamped = Math.min(
        maxWindowScroll,
        Math.max(0, Math.round(desiredY)),
      );
      if (Math.abs(clamped - currentY) >= 1 && typeof window.scrollTo === "function") {
        window.scrollTo({ top: clamped, behavior });
        scrolledAny = true;
      }
    }
  }

  return scrolledAny;
}

/**
 * Schedules a banner scroll on the next animation frame after layout settles.
 * Returns a cancellation callback for cleanup on unmount or banner dismissal.
 */
export function scheduleColabOneScrollBanner(
  getTarget: () => HTMLElement | null | undefined,
  options: ColabOneScrollBannerOptions = {},
): () => void {
  let cancelled = false;
  let rafId: number | null = null;

  const run = () => {
    if (cancelled) return;
    colabOneScrollBannerIntoView(getTarget(), options);
  };

  if (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function") {
    rafId = window.requestAnimationFrame(run);
  } else {
    void Promise.resolve().then(run);
  }

  return () => {
    cancelled = true;
    if (
      rafId !== null &&
      typeof window !== "undefined" &&
      typeof window.cancelAnimationFrame === "function"
    ) {
      window.cancelAnimationFrame(rafId);
    }
  };
}
