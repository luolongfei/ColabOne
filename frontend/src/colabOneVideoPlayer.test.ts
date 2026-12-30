import { describe, expect, it, vi } from "vitest";
import {
  COLABONE_VIDEO_DEFAULT_FRAME_STEP,
  COLABONE_VIDEO_PREF_KEYS,
  COLABONE_VIDEO_RATES,
  clampColabOneVideoTime,
  classifyColabOneVideoAspect,
  computeColabOnePosterFrameTime,
  describeColabOneMediaError,
  formatColabOneVideoDuration,
  formatColabOneVideoRate,
  formatColabOneVideoResolution,
  formatColabOneVideoTime,
  getColabOneBufferedSegments,
  isColabOneEditableTarget,
  isColabOneVideoArrowConflictTarget,
  isColabOneVideoSpaceConflictTarget,
  loadColabOneVideoPrefs,
  saveColabOneVideoPrefs,
  shouldColabOneVideoShowBuffering,
  stepColabOneVideoRate,
  teardownColabOneVideoElement,
} from "./colabOneVideoPlayer";
import { setColabOneLocale } from "./i18n";

function createMemoryStorage(initial: Record<string, string> = {}): Storage {
  const map = new Map<string, string>(Object.entries(initial));
  return {
    get length() {
      return map.size;
    },
    clear() {
      map.clear();
    },
    getItem(key: string) {
      return map.has(key) ? (map.get(key) ?? null) : null;
    },
    key(index: number) {
      return Array.from(map.keys())[index] ?? null;
    },
    removeItem(key: string) {
      map.delete(key);
    },
    setItem(key: string, value: string) {
      map.set(key, String(value));
    },
  };
}

function createFakeTimeRanges(
  ranges: Array<[number, number]>,
  throwAtIndex?: number,
): TimeRanges {
  return {
    length: ranges.length,
    start(index: number) {
      if (throwAtIndex === index) {
        throw new Error("IndexSizeError");
      }
      return ranges[index][0];
    },
    end(index: number) {
      if (throwAtIndex === index) {
        throw new Error("IndexSizeError");
      }
      return ranges[index][1];
    },
  };
}

describe("colabOneVideoPlayer", () => {
  it("exports expected playback rates and default frame step", () => {
    expect([...COLABONE_VIDEO_RATES]).toEqual([0.5, 0.75, 1, 1.25, 1.5, 2]);
    expect(COLABONE_VIDEO_DEFAULT_FRAME_STEP).toBeCloseTo(0.04, 6);
  });

  describe("formatColabOneVideoTime", () => {
    it("formats under-one-hour durations as MM:SS and floors fractional seconds", () => {
      expect(formatColabOneVideoTime(0)).toBe("00:00");
      expect(formatColabOneVideoTime(5.9)).toBe("00:05");
      expect(formatColabOneVideoTime(59.99)).toBe("00:59");
      expect(formatColabOneVideoTime(60)).toBe("01:00");
      expect(formatColabOneVideoTime(84)).toBe("01:24");
      expect(formatColabOneVideoTime(755)).toBe("12:35");
      expect(formatColabOneVideoTime(3599.8)).toBe("59:59");
    });

    it("formats one-hour-and-above durations as H:MM:SS", () => {
      expect(formatColabOneVideoTime(3600)).toBe("1:00:00");
      expect(formatColabOneVideoTime(3661)).toBe("1:01:01");
      expect(formatColabOneVideoTime(36005)).toBe("10:00:05");
    });

    it("handles NaN, negative, and non-finite inputs cleanly as 00:00", () => {
      expect(formatColabOneVideoTime(Number.NaN)).toBe("00:00");
      expect(formatColabOneVideoTime(-1)).toBe("00:00");
      expect(formatColabOneVideoTime(-120.5)).toBe("00:00");
      expect(formatColabOneVideoTime(Number.POSITIVE_INFINITY)).toBe("00:00");
      expect(formatColabOneVideoTime(Number.NEGATIVE_INFINITY)).toBe("00:00");
    });

    it("formats non-finite durations as --:-- via formatColabOneVideoDuration", () => {
      expect(formatColabOneVideoDuration(0)).toBe("00:00");
      expect(formatColabOneVideoDuration(95)).toBe("01:35");
      expect(formatColabOneVideoDuration(Number.NaN)).toBe("--:--");
      expect(formatColabOneVideoDuration(Number.POSITIVE_INFINITY)).toBe("--:--");
      expect(formatColabOneVideoDuration(0, true)).toBe("--:--");
    });
  });

  describe("shouldColabOneVideoShowBuffering", () => {
    it("suppresses buffering overlay when video is paused, ended, or already has future data", () => {
      expect(shouldColabOneVideoShowBuffering(null)).toBe(false);
      expect(
        shouldColabOneVideoShowBuffering({
          paused: true,
          seeking: false,
          ended: false,
          readyState: 1,
        }),
      ).toBe(false);
      expect(
        shouldColabOneVideoShowBuffering({
          paused: false,
          seeking: false,
          ended: true,
          readyState: 1,
        }),
      ).toBe(false);
      expect(
        shouldColabOneVideoShowBuffering({
          paused: false,
          seeking: false,
          ended: false,
          readyState: 3,
        }),
      ).toBe(false);
      expect(
        shouldColabOneVideoShowBuffering({
          paused: false,
          seeking: false,
          ended: false,
          readyState: 2,
        }),
      ).toBe(true);
      expect(
        shouldColabOneVideoShowBuffering({
          paused: true,
          seeking: true,
          ended: false,
          readyState: 1,
        }),
      ).toBe(true);
    });
  });

  describe("keyboard target conflict helpers", () => {
    it("detects interactive button/tab/menu controls for Space and tab/radiogroup for Arrow keys", () => {
      const makeTarget = (matched: string[]) =>
        ({
          closest: (selector: string) =>
            matched.some((token) => selector.includes(token)) ? {} : null,
        }) as unknown as EventTarget;

      expect(isColabOneVideoSpaceConflictTarget(null)).toBe(false);
      expect(isColabOneVideoSpaceConflictTarget(makeTarget(["button"]))).toBe(true);
      expect(isColabOneVideoSpaceConflictTarget(makeTarget(['role="menuitemradio"']))).toBe(
        true,
      );
      expect(
        isColabOneVideoSpaceConflictTarget(makeTarget([".co-vp-scrub-wrap"])),
      ).toBe(false);
      expect(isColabOneVideoArrowConflictTarget(makeTarget(['role="tab"']))).toBe(
        true,
      );
      expect(
        isColabOneVideoArrowConflictTarget(makeTarget([".co-vp-scrub-wrap"])),
      ).toBe(false);
    });
  });

  describe("classifyColabOneVideoAspect", () => {
    it("classifies portrait, landscape, and square videos with 1.08 ratio threshold", () => {
      expect(classifyColabOneVideoAspect(480, 854)).toBe("portrait");
      expect(classifyColabOneVideoAspect(1080, 1920)).toBe("portrait");
      expect(classifyColabOneVideoAspect(1000, 1081)).toBe("portrait");

      expect(classifyColabOneVideoAspect(1920, 1080)).toBe("landscape");
      expect(classifyColabOneVideoAspect(1081, 1000)).toBe("landscape");

      expect(classifyColabOneVideoAspect(1000, 1000)).toBe("square");
      expect(classifyColabOneVideoAspect(1000, 1080)).toBe("square");
      expect(classifyColabOneVideoAspect(1080, 1000)).toBe("square");
    });

    it("falls back to square for invalid dimensions", () => {
      expect(classifyColabOneVideoAspect(0, 0)).toBe("square");
      expect(classifyColabOneVideoAspect(-480, 854)).toBe("square");
      expect(classifyColabOneVideoAspect(Number.NaN, 1080)).toBe("square");
    });
  });

  describe("formatColabOneVideoResolution", () => {
    it("formats valid width and height with multiplication sign", () => {
      expect(formatColabOneVideoResolution(480, 854)).toBe("480×854");
      expect(formatColabOneVideoResolution(1920, 1080)).toBe("1920×1080");
      expect(formatColabOneVideoResolution(720.4, 1279.6)).toBe("720×1280");
    });

    it("returns empty string for invalid dimensions", () => {
      expect(formatColabOneVideoResolution(0, 854)).toBe("");
      expect(formatColabOneVideoResolution(480, 0)).toBe("");
      expect(formatColabOneVideoResolution(-10, 100)).toBe("");
      expect(formatColabOneVideoResolution(Number.NaN, 100)).toBe("");
      expect(
        formatColabOneVideoResolution(Number.POSITIVE_INFINITY, 100),
      ).toBe("");
    });
  });

  describe("getColabOneBufferedSegments", () => {
    it("converts multiple TimeRanges into clamped percentage segments", () => {
      const ranges = createFakeTimeRanges([
        [0, 25],
        [50, 75],
      ]);
      const segments = getColabOneBufferedSegments(ranges, 100);
      expect(segments).toEqual([
        { startPercent: 0, widthPercent: 25 },
        { startPercent: 50, widthPercent: 25 },
      ]);
    });

    it("clamps out-of-bounds ranges and skips inverted or throwing entries", () => {
      const ranges = createFakeTimeRanges(
        [
          [-10, 30],
          [40, 40],
          [80, 60],
          [90, 140],
          [10, 20],
        ],
        4,
      );
      const segments = getColabOneBufferedSegments(ranges, 100);
      expect(segments).toEqual([
        { startPercent: 0, widthPercent: 30 },
        { startPercent: 90, widthPercent: 10 },
      ]);
    });

    it("returns empty array when buffered or duration is invalid", () => {
      expect(getColabOneBufferedSegments(null, 100)).toEqual([]);
      expect(getColabOneBufferedSegments(undefined, 100)).toEqual([]);
      expect(
        getColabOneBufferedSegments(createFakeTimeRanges([[0, 10]]), 0),
      ).toEqual([]);
      expect(
        getColabOneBufferedSegments(createFakeTimeRanges([[0, 10]]), Number.NaN),
      ).toEqual([]);
    });
  });

  describe("describeColabOneMediaError", () => {
    it("maps standard HTMLMediaElement error codes 1 to 4 to friendly Chinese messages", () => {
      const msg1 = describeColabOneMediaError({ code: 1 } as MediaError);
      const msg2 = describeColabOneMediaError({ code: 2 } as MediaError);
      const msg3 = describeColabOneMediaError({ code: 3 } as MediaError);
      const msg4 = describeColabOneMediaError({ code: 4 } as MediaError);

      expect(msg1).toContain("中断");
      expect(msg2).toContain("网络");
      expect(msg3).toContain("解码");
      expect(msg4).toContain("格式");
      expect(new Set([msg1, msg2, msg3, msg4]).size).toBe(4);
    });

    it("falls back gracefully for unknown or missing media errors", () => {
      expect(describeColabOneMediaError(null)).toContain("视频加载失败");
      expect(describeColabOneMediaError(undefined)).toContain("视频加载失败");
      expect(
        describeColabOneMediaError({
          code: 99,
          message: "HTTP 503",
        } as MediaError),
      ).toBe("视频加载失败：HTTP 503");

      // Respects locale changes via i18n
      setColabOneLocale("en-US", { persist: false, syncNative: false });
      try {
        expect(describeColabOneMediaError({ code: 2 } as MediaError)).not.toContain(
          "网络",
        );
      } finally {
        setColabOneLocale("zh-CN", { persist: false, syncNative: false });
      }
    });
  });

  describe("teardownColabOneVideoElement", () => {
    it("pauses, removes src attribute, and invokes load to abort HTTP streams", () => {
      const calls: string[] = [];
      const fakeVideo = {
        pause: vi.fn(() => {
          calls.push("pause");
        }),
        removeAttribute: vi.fn((attr: string) => {
          calls.push(`removeAttribute:${attr}`);
        }),
        load: vi.fn(() => {
          calls.push("load");
        }),
      } as unknown as HTMLVideoElement;

      teardownColabOneVideoElement(fakeVideo);

      expect(calls).toEqual(["pause", "removeAttribute:src", "load"]);
    });

    it("safely ignores null elements and continues teardown if pause throws", () => {
      expect(() => teardownColabOneVideoElement(null)).not.toThrow();
      expect(() => teardownColabOneVideoElement(undefined)).not.toThrow();

      const removeAttribute = vi.fn();
      const load = vi.fn();
      const throwingVideo = {
        pause: vi.fn(() => {
          throw new Error("not attached");
        }),
        removeAttribute,
        load,
      } as unknown as HTMLVideoElement;

      expect(() => teardownColabOneVideoElement(throwingVideo)).not.toThrow();
      expect(removeAttribute).toHaveBeenCalledWith("src");
      expect(load).toHaveBeenCalledTimes(1);
    });
  });

  describe("loadColabOneVideoPrefs & saveColabOneVideoPrefs", () => {
    it("returns safe defaults when storage is absent or empty", () => {
      expect(loadColabOneVideoPrefs(null)).toEqual({
        volume: 1,
        muted: false,
        rate: 1,
      });
      expect(loadColabOneVideoPrefs(createMemoryStorage())).toEqual({
        volume: 1,
        muted: false,
        rate: 1,
      });
    });

    it("persists and reloads volume, muted, and rate under colabone.videoPlayer.* keys", () => {
      const store = createMemoryStorage();
      saveColabOneVideoPrefs({ volume: 0.65, muted: true, rate: 1.5 }, store);

      expect(store.getItem(COLABONE_VIDEO_PREF_KEYS.volume)).toBe("0.65");
      expect(store.getItem(COLABONE_VIDEO_PREF_KEYS.muted)).toBe("true");
      expect(store.getItem(COLABONE_VIDEO_PREF_KEYS.rate)).toBe("1.5");

      expect(loadColabOneVideoPrefs(store)).toEqual({
        volume: 0.65,
        muted: true,
        rate: 1.5,
      });

      // Partial patch leaves other keys untouched
      saveColabOneVideoPrefs({ muted: false }, store);
      expect(loadColabOneVideoPrefs(store)).toEqual({
        volume: 0.65,
        muted: false,
        rate: 1.5,
      });
    });

    it("clamps out-of-range values and ignores corrupt storage entries", () => {
      const store = createMemoryStorage({
        [COLABONE_VIDEO_PREF_KEYS.volume]: "1.9",
        [COLABONE_VIDEO_PREF_KEYS.muted]: "1",
        [COLABONE_VIDEO_PREF_KEYS.rate]: "0.1",
      });
      expect(loadColabOneVideoPrefs(store)).toEqual({
        volume: 1,
        muted: true,
        rate: 0.5,
      });

      const corruptStore = createMemoryStorage({
        [COLABONE_VIDEO_PREF_KEYS.volume]: "   ",
        [COLABONE_VIDEO_PREF_KEYS.muted]: "maybe",
        [COLABONE_VIDEO_PREF_KEYS.rate]: "NaN",
      });
      expect(loadColabOneVideoPrefs(corruptStore)).toEqual({
        volume: 1,
        muted: false,
        rate: 1,
      });

      const clampedWriteStore = createMemoryStorage();
      saveColabOneVideoPrefs({ volume: -0.4, rate: 9 }, clampedWriteStore);
      expect(loadColabOneVideoPrefs(clampedWriteStore)).toEqual({
        volume: 0,
        muted: false,
        rate: 2,
      });
    });

    it("does not throw when storage throws under private browsing", () => {
      const brokenStorage = {
        getItem() {
          throw new Error("SecurityError");
        },
        setItem() {
          throw new Error("QuotaExceededError");
        },
      };
      expect(loadColabOneVideoPrefs(brokenStorage)).toEqual({
        volume: 1,
        muted: false,
        rate: 1,
      });
      expect(() =>
        saveColabOneVideoPrefs(
          { volume: 0.5, muted: true, rate: 1.25 },
          brokenStorage,
        ),
      ).not.toThrow();
    });
  });

  describe("playback helper utilities", () => {
    it("clamps seek targets within [0, duration]", () => {
      expect(clampColabOneVideoTime(-5, 100)).toBe(0);
      expect(clampColabOneVideoTime(42, 100)).toBe(42);
      expect(clampColabOneVideoTime(150, 100)).toBe(100);
      expect(clampColabOneVideoTime(Number.NaN, 100)).toBe(0);
    });

    it("computes poster frame preview time only for clips longer than 2s", () => {
      expect(computeColabOnePosterFrameTime(1.5)).toBeNull();
      expect(computeColabOnePosterFrameTime(2)).toBeNull();
      expect(computeColabOnePosterFrameTime(10)).toBe(0.25);
      expect(computeColabOnePosterFrameTime(30)).toBeCloseTo(0.45, 5);
      expect(computeColabOnePosterFrameTime(120)).toBe(0.6);
    });

    it("steps and formats playback rates cleanly", () => {
      expect(stepColabOneVideoRate(1, 1)).toBe(1.25);
      expect(stepColabOneVideoRate(1, -1)).toBe(0.75);
      expect(stepColabOneVideoRate(2, 1)).toBe(2);
      expect(stepColabOneVideoRate(0.5, -1)).toBe(0.5);
      expect(stepColabOneVideoRate(1.1, 1)).toBe(1.25);
      expect(stepColabOneVideoRate(1.1, -1)).toBe(1);

      expect(formatColabOneVideoRate(1)).toBe("1x");
      expect(formatColabOneVideoRate(0.75)).toBe("0.75x");
      expect(formatColabOneVideoRate(1.5)).toBe("1.5x");
    });

    it("detects editable targets so shortcuts do not hijack form inputs", () => {
      expect(isColabOneEditableTarget(null)).toBe(false);
      expect(
        isColabOneEditableTarget({ tagName: "DIV" } as unknown as EventTarget),
      ).toBe(false);
      expect(
        isColabOneEditableTarget({ tagName: "INPUT" } as unknown as EventTarget),
      ).toBe(true);
      expect(
        isColabOneEditableTarget({
          tagName: "textarea",
        } as unknown as EventTarget),
      ).toBe(true);
      expect(
        isColabOneEditableTarget({
          tagName: "SELECT",
        } as unknown as EventTarget),
      ).toBe(true);
      expect(
        isColabOneEditableTarget({
          tagName: "DIV",
          isContentEditable: true,
        } as unknown as EventTarget),
      ).toBe(true);
    });
  });

  describe("ColabOneVideoPlayer.vue structural contracts", () => {
    it("keeps non-occluding layout, required testids, no native controls, and no forbidden arrows", async () => {
      const fsSpecifier = "node:fs";
      const { readFileSync } = (await import(
        /* @vite-ignore */ fsSpecifier
      )) as {
        readFileSync: (path: URL, encoding: string) => string;
      };
      const vueSource = readFileSync(
        new URL("./ColabOneVideoPlayer.vue", import.meta.url),
        "utf8",
      );
      const tsSource = readFileSync(
        new URL("./colabOneVideoPlayer.ts", import.meta.url),
        "utf8",
      );

      expect(vueSource).toContain('name: "ColabOneVideoPlayer"');
      expect(vueSource).toContain("object-fit: contain");
      expect(vueSource).toContain("playsinline");
      expect(vueSource).toContain('preload="metadata"');
      expect(vueSource).toContain("@lostpointercapture=");
      expect(vueSource).toContain("webkitEnterFullscreen");
      expect(vueSource).toContain("touch-action: manipulation");
      expect(vueSource).toContain('t("videoPlayer.retry")');
      // Must never bind native HTML5 controls attribute on <video>
      const videoTagMatch = vueSource.match(/<video\b[\s\S]*?\/>/);
      expect(videoTagMatch).not.toBeNull();
      expect(videoTagMatch?.[0]).not.toMatch(/\bcontrols(?:\s|=|\/>)/);

      // Required test IDs from public contract
      for (const suffix of [
        "-scrubber",
        "-play-toggle",
        "-seek-back",
        "-seek-forward",
        "-step-back",
        "-step-forward",
        "-time",
        "-rate-btn",
        "-mute-btn",
        "-pip-btn",
        "-fullscreen-btn",
        "-retry-btn",
      ]) {
        expect(vueSource).toContain(suffix);
      }

      // Forbidden right-arrow symbols and icon name contract
      const forbiddenRe = new RegExp(
        "[\\u2192\\u219d\\u21a0\\u21a3\\u21a6\\u21aa\\u21ac\\u21b3" +
          "\\u21c0\\u21c1\\u21c9\\u21d2\\u21db\\u21dd\\u21e2\\u21e5\\u21e8" +
          "\\u21f6\\u21f8\\u21fb\\u21fe" +
          "\\u2794\\u2799-\\u279e\\u27a0-\\u27a4\\u27f6\\u27f9\\u27fc\\u27fe\\u27ff\\u2b95]" +
          "|&ra" +
          "rr;|&#85" +
          "94;|&#x21" +
          "92;|\\bPhArrow" +
          "Right\\b",
        "i",
      );
      expect(forbiddenRe.test(vueSource)).toBe(false);
      expect(forbiddenRe.test(tsSource)).toBe(false);
    });
  });
});
