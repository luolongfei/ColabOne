import { describe, expect, it, vi } from "vitest";
import {
  COLABONE_THEME_HIDE_TOOLTIPS_CLASS,
  COLABONE_THEME_TRANSITION_CLASS,
  COLABONE_THEME_TRANSITION_EASING,
  COLABONE_THEME_TRANSITION_MS,
  COLABONE_THEME_VT_OPACITY_VAR,
  buildCircularRevealAnimation,
  buildCircularRevealKeyframes,
  computeCircularRevealRadius,
  isTopRightCornerOrigin,
  resolveThemeTransitionOrigin,
  runColabOneThemeTransition,
  type TransitionDocumentLike,
  type ViewportSize,
} from "./themeTransition";

function parsePercentCircle(
  clipPath: string,
  viewport: ViewportSize,
): {
  r: number;
  x: number;
  y: number;
  rPct: number;
  xPct: number;
  yPct: number;
} {
  const match = clipPath.match(/^circle\(([\d.]+)% at ([\d.]+)% ([\d.]+)%\)$/);
  if (!match) {
    throw new Error(`Invalid percentage circle clipPath: ${clipPath}`);
  }
  const rPct = Number(match[1]);
  const xPct = Number(match[2]);
  const yPct = Number(match[3]);
  const refDiag = Math.hypot(viewport.width, viewport.height) / Math.SQRT2;
  return {
    rPct,
    xPct,
    yPct,
    r: (rPct / 100) * refDiag,
    x: (xPct / 100) * viewport.width,
    y: (yPct / 100) * viewport.height,
  };
}

describe("themeTransition circular reveal helpers", () => {
  it("resolves exact pointer coordinates and falls back to button center on keyboard activation", () => {
    const viewport = { width: 1600, height: 900 };
    expect(
      resolveThemeTransitionOrigin({ clientX: 1412, clientY: 28 }, viewport),
    ).toEqual({ x: 1412, y: 28 });

    expect(
      resolveThemeTransitionOrigin(
        {
          clientX: 0,
          clientY: 0,
          currentTarget: {
            getBoundingClientRect: () => ({
              left: 1400,
              top: 14,
              width: 34,
              height: 34,
            }),
          },
        },
        viewport,
      ),
    ).toEqual({ x: 1417, y: 31 });

    expect(resolveThemeTransitionOrigin(null, viewport)).toEqual({
      x: 1552,
      y: 28,
    });
  });

  it("computes an end radius that reaches past the farthest viewport corner using percentage units", () => {
    const origin = { x: 1420, y: 30 };
    const viewport = { width: 1600, height: 900 };
    const radius = computeCircularRevealRadius(origin, viewport);
    const farCornerDist = Math.hypot(1420, 870);
    expect(radius).toBeGreaterThanOrEqual(Math.ceil(farCornerDist));

    const [from, to] = buildCircularRevealKeyframes(origin, radius, viewport);
    const startCircle = parsePercentCircle(from, viewport);
    const endCircle = parsePercentCircle(to, viewport);
    expect(startCircle.r).toBe(0);
    expect(startCircle.x).toBeCloseTo(1420, 1);
    expect(startCircle.y).toBeCloseTo(30, 1);
    expect(endCircle.r).toBeGreaterThanOrEqual(Math.ceil(farCornerDist));
    expect(endCircle.x).toBeCloseTo(1420, 1);
    expect(endCircle.y).toBeCloseTo(30, 1);
  });

  it("smoothly glides top-right toggle reveals into a clean corner arc with strict monotonicity", () => {
    const viewport = { width: 1920, height: 1080 };
    const origin = { x: 1710, y: 32 };
    expect(isTopRightCornerOrigin(origin, viewport)).toBe(true);

    const plan = buildCircularRevealAnimation(origin, viewport);
    expect(plan.easing).toBe("linear");
    expect(plan.keyframes.length).toBeGreaterThan(10);

    const first = parsePercentCircle(
      String(plan.keyframes[0].clipPath),
      viewport,
    );
    const last = parsePercentCircle(
      String(plan.keyframes[plan.keyframes.length - 1].clipPath),
      viewport,
    );
    expect(first.r).toBe(0);
    expect(first.x).toBeCloseTo(1710, 1);
    expect(first.y).toBeCloseTo(32, 1);
    expect(last.xPct).toBe(100);
    expect(last.yPct).toBe(0);
    expect(last.r).toBeGreaterThanOrEqual(Math.ceil(Math.hypot(1920, 1080)));

    // Strict geometric monotonicity: every consecutive circle must fully contain the previous circle.
    let prev = first;
    for (let i = 1; i < plan.keyframes.length; i += 1) {
      const cur = parsePercentCircle(
        String(plan.keyframes[i].clipPath),
        viewport,
      );
      const dCenter = Math.hypot(cur.x - prev.x, cur.y - prev.y);
      const dRadius = cur.r - prev.r;
      expect(dRadius).toBeGreaterThan(0);
      expect(dCenter).toBeLessThanOrEqual(dRadius + 0.05);
      prev = cur;
    }

    // By the early-mid sweep (~35% time), the arc is already anchored cleanly at the top-right corner.
    const quarterFrame = parsePercentCircle(
      String(
        plan.keyframes[Math.round(plan.keyframes.length * 0.35)].clipPath,
      ),
      viewport,
    );
    expect(quarterFrame.xPct).toBe(100);
    expect(quarterFrame.yPct).toBe(0);
  });

  it("keeps non-corner origins (e.g. Settings segmented control) centered symmetrically on click point", () => {
    const viewport = { width: 1440, height: 900 };
    const origin = { x: 240, y: 660 };
    expect(isTopRightCornerOrigin(origin, viewport)).toBe(false);

    const plan = buildCircularRevealAnimation(origin, viewport);
    expect(plan.easing).toBe(COLABONE_THEME_TRANSITION_EASING);
    expect(plan.keyframes).toHaveLength(2);
    const start = parsePercentCircle(
      String(plan.keyframes[0].clipPath),
      viewport,
    );
    expect(start.r).toBe(0);
    expect(start.x).toBeCloseTo(240, 1);
    expect(start.y).toBeCloseTo(660, 1);
    const end = parsePercentCircle(
      String(plan.keyframes[1].clipPath),
      viewport,
    );
    expect(end.x).toBeCloseTo(240, 1);
    expect(end.y).toBeCloseTo(660, 1);
    expect(end.r).toBeGreaterThanOrEqual(
      Math.ceil(Math.hypot(1440 - 240, 660)),
    );
  });

  it("expands ::view-transition-new(root) outward over ~1s and cleans up transitioning class", async () => {
    const classes = new Set<string>();
    const properties = new Map<string, string>();
    const animate = vi.fn();
    let resolveReady!: () => void;
    let resolveFinished!: () => void;
    const ready = new Promise<void>((r) => {
      resolveReady = r;
    });
    const finished = new Promise<void>((r) => {
      resolveFinished = r;
    });
    let committed = false;
    let tooltipsHiddenBeforeCapture = false;
    const onReady = vi.fn();

    const doc: TransitionDocumentLike = {
      visibilityState: "visible",
      documentElement: {
        classList: {
          add: (c) => classes.add(c),
          remove: (c) => classes.delete(c),
        },
        style: {
          setProperty: (name, value) => properties.set(name, value),
          removeProperty: (name) => properties.delete(name),
        },
        offsetHeight: 900,
        animate,
      },
      startViewTransition: (cb) => {
        tooltipsHiddenBeforeCapture = classes.has(
          COLABONE_THEME_HIDE_TOOLTIPS_CLASS,
        );
        void cb();
        return { ready, finished };
      },
    };

    runColabOneThemeTransition({
      doc,
      viewport: { width: 1600, height: 900 },
      origin: { clientX: 1420, clientY: 30 },
      commit: async () => {
        committed = true;
      },
      onReady,
    });

    expect(tooltipsHiddenBeforeCapture).toBe(true);
    expect(committed).toBe(true);
    expect(classes.has(COLABONE_THEME_TRANSITION_CLASS)).toBe(true);
    expect(onReady).toHaveBeenCalledTimes(0);

    resolveReady();
    await Promise.resolve();
    await Promise.resolve();

    expect(animate).toHaveBeenCalledTimes(1);
    expect(onReady).toHaveBeenCalledTimes(1);
    const [keyframes, animOpts] = animate.mock.calls[0];
    expect(Array.isArray(keyframes)).toBe(true);
    expect(keyframes[0].clipPath).toBe("circle(0% at 88.75% 3.333%)");
    expect(keyframes[keyframes.length - 1].clipPath).toMatch(
      /^circle\([\d.]+% at 100% 0%\)$/,
    );
    expect(animOpts).toMatchObject({
      duration: COLABONE_THEME_TRANSITION_MS,
      easing: "linear",
      fill: "both",
      pseudoElement: "::view-transition-new(root)",
    });
    expect(COLABONE_THEME_TRANSITION_MS).toBe(1000);

    resolveFinished();
    await Promise.resolve();
    await Promise.resolve();
    expect(classes.has(COLABONE_THEME_TRANSITION_CLASS)).toBe(false);
    expect(classes.has(COLABONE_THEME_HIDE_TOOLTIPS_CLASS)).toBe(false);
    expect(properties.has(COLABONE_THEME_VT_OPACITY_VAR)).toBe(false);
  });

  it("handles rapid overlapping toggles without clearing active transitioning class prematurely", async () => {
    const classes = new Set<string>();
    const animate = vi.fn();
    const pending: Array<{
      resolveReady: () => void;
      resolveFinished: () => void;
    }> = [];

    const doc: TransitionDocumentLike = {
      visibilityState: "visible",
      documentElement: {
        classList: {
          add: (c) => classes.add(c),
          remove: (c) => classes.delete(c),
        },
        offsetHeight: 900,
        animate,
      },
      startViewTransition: (cb) => {
        void cb();
        let resolveReady!: () => void;
        let resolveFinished!: () => void;
        const ready = new Promise<void>((r) => {
          resolveReady = r;
        });
        const finished = new Promise<void>((r) => {
          resolveFinished = r;
        });
        pending.push({ resolveReady, resolveFinished });
        return { ready, finished };
      },
    };

    runColabOneThemeTransition({
      doc,
      viewport: { width: 1280, height: 800 },
      origin: { x: 1100, y: 28 },
      commit: () => {},
    });
    runColabOneThemeTransition({
      doc,
      viewport: { width: 1280, height: 800 },
      origin: { x: 1100, y: 28 },
      commit: () => {},
    });

    pending[0].resolveReady();
    pending[0].resolveFinished();
    await Promise.resolve();
    await Promise.resolve();
    expect(animate).toHaveBeenCalledTimes(0);
    expect(classes.has(COLABONE_THEME_TRANSITION_CLASS)).toBe(true);

    pending[1].resolveReady();
    await Promise.resolve();
    await Promise.resolve();
    expect(animate).toHaveBeenCalledTimes(1);

    pending[1].resolveFinished();
    await Promise.resolve();
    await Promise.resolve();
    expect(classes.has(COLABONE_THEME_TRANSITION_CLASS)).toBe(false);
  });

  it("commits immediately when startViewTransition is unavailable or page is hidden", () => {
    let calls = 0;
    runColabOneThemeTransition({
      doc: {
        visibilityState: "visible",
        documentElement: {
          classList: { add: () => {}, remove: () => {} },
        },
      },
      commit: () => {
        calls += 1;
      },
    });
    expect(calls).toBe(1);
  });

  it("does not double-commit if startViewTransition throws after callback and never leaks rAF if finished settles before ready", async () => {
    let commitCalls = 0;
    const classes = new Set<string>();
    runColabOneThemeTransition({
      doc: {
        visibilityState: "visible",
        documentElement: {
          classList: {
            add: (c) => classes.add(c),
            remove: (c) => classes.delete(c),
          },
          animate: vi.fn(),
        },
        startViewTransition: (cb) => {
          void cb();
          throw new Error("aborted after callback");
        },
      },
      commit: () => {
        commitCalls += 1;
      },
    });
    expect(commitCalls).toBe(1);
    expect(classes.size).toBe(0);

    const rafMock = vi.fn(() => 1);
    vi.stubGlobal("requestAnimationFrame", rafMock);
    const animate = vi.fn();
    let resolveReady!: () => void;
    const ready = new Promise<void>((r) => {
      resolveReady = r;
    });
    const finished = Promise.resolve();

    try {
      runColabOneThemeTransition({
        doc: {
          visibilityState: "visible",
          documentElement: {
            classList: {
              add: (c) => classes.add(c),
              remove: (c) => classes.delete(c),
            },
            style: {
              setProperty: vi.fn(),
              removeProperty: vi.fn(),
            },
            animate,
          },
          startViewTransition: (cb) => {
            void cb();
            return { ready, finished };
          },
        },
        viewport: { width: 1280, height: 800 },
        origin: { x: 1180, y: 28 },
        commit: () => {},
      });

      await Promise.resolve();
      await Promise.resolve();
      resolveReady();
      await Promise.resolve();
      await Promise.resolve();

      expect(animate).not.toHaveBeenCalled();
      expect(rafMock).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("avoids will-change: clip-path on ::view-transition-new(root) to prevent Chromium first-click DPR scaling glitches", async () => {
    const fsSpecifier = "node:fs";
    const { readFileSync } = (await import(
      /* @vite-ignore */ fsSpecifier
    )) as {
      readFileSync: (path: URL, encoding: string) => string;
    };
    const css = readFileSync(new URL("./style.css", import.meta.url), "utf8");
    expect(css).not.toContain("will-change: clip-path");
    expect(css).toContain("opacity: var(--co-vt-opacity, 1);");
  });
});
