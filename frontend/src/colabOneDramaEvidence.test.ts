import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { colabOneDramaEvidence } from "./colabOneDramaEvidence";

let controller: AbortController;
beforeEach(() => {
  controller = new AbortController();
  vi.stubGlobal("location", new URL("https://studio.test/app"));
});
afterEach(() => {
  controller.abort();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
const capture = (start = 0, seconds = 4, action = true, url = "/clip.mp4") =>
  colabOneDramaEvidence(url, start, seconds, action, controller.signal);

// Simulate asynchronous media events locally, with the playhead encoded in
// each draw call so tests can catch accidental cross-shot seek interference.
function fixture(
  options: {
    stalled?: "load" | "seek";
    failure?: "decode" | "security";
    width?: number;
    height?: number;
    large?: boolean;
    staleTail?: boolean;
  } = {},
) {
  const loads: string[] = [];
  const drawn: number[] = [];
  const qualities: number[] = [];
  const videos: Video[] = [];
  const canvases: ReturnType<typeof canvas>[] = [];
  class Video extends EventTarget {
    src = "";
    readyState = 0;
    seeking = false;
    duration = 60;
    videoWidth = options.width ?? 1920;
    videoHeight = options.height ?? 1080;
    time = 0;
    get currentTime() {
      return this.time;
    }
    set currentTime(value: number) {
      this.time = value;
      this.seeking = true;
      if (options.stalled === "seek") return;
      queueMicrotask(() => {
        this.seeking = false;
        this.dispatchEvent(new Event("seeked"));
      });
    }
    removeAttribute(name: string) {
      if (name === "src") this.src = "";
    }
    load() {
      if (!this.src) return;
      loads.push(this.src);
      if (options.stalled === "load") return;
      queueMicrotask(() => {
        this.readyState = 2;
        this.dispatchEvent(
          new Event(options.failure === "decode" ? "error" : "loadeddata"),
        );
      });
    }
  }
  function canvas() {
    return {
      width: 0,
      height: 0,
      getContext: () => ({
        drawImage(video: Video) {
          drawn.push(video.currentTime);
        },
      }),
      toDataURL(type: string, quality: number) {
        if (options.failure === "security")
          throw new DOMException("private", "SecurityError");
        qualities.push(quality);
        if (options.staleTail) {
          const at = drawn[drawn.length - 1];
          const shown = at > 59.93 ? drawn[drawn.length - 2] : at;
          return "data:image/jpeg;base64," + btoa(shown.toFixed(3));
        }
        return (
          "data:" +
          type +
          ";base64," +
          (options.large
            ? "A".repeat(quality > 0.8 ? 240_000 : 170_000)
            : "AAAA")
        );
      },
    };
  }
  const sizes: number[][] = [];
  vi.stubGlobal("document", {
    createElement(name: string) {
      if (name === "video") {
        const video = new Video();
        videos.push(video);
        return video;
      }
      const node = canvas();
      const encode = node.toDataURL;
      node.toDataURL = (type, quality) => {
        sizes.push([node.width, node.height]);
        return encode(type, quality);
      };
      canvases.push(node);
      return node;
    },
  });
  return { videos, canvases, loads, drawn, sizes, qualities };
}

describe("local shot evidence", () => {
  it("uses a single decoder for concurrent requests and reports times relative to each cut", async () => {
    const env = fixture();
    const [a, b] = await Promise.all([capture(8, 4), capture(12, 3, false)]);
    expect(a.images.length).toBe(9);
    expect(a.times.slice(0, 6)).toEqual([0.03, 0.16, 0.3, 0.45, 0.6, 0.9]);
    expect(b.times.length).toBe(5);
    expect(env.drawn).toEqual([
      ...a.times.map((t) => 8 + t),
      ...b.times.map((t) => 12 + t),
    ]);
    expect(
      a.images.every((img) => img.startsWith("data:image/jpeg;base64,")),
    ).toBe(true);
    expect(env.loads).toEqual(["https://studio.test/clip.mp4"]);
    expect(env.sizes[0]).toEqual([576, 324]);
    expect(env.canvases.every((c) => !c.width && !c.height)).toBe(true);
    controller.abort();
    expect(env.videos[0].src).toBe("");
  });
  it("clamps the last shot to available media and releases idle video without revoking the caller's blob", async () => {
    vi.useFakeTimers();
    const env = fixture({ width: 180, height: 320 });
    const url = "blob:https://studio.test/movie";
    const result = await capture(59, 4, true, url);
    expect(
      result.times.every((t, i, a) => t < 1 && (i === 0 || t > a[i - 1])),
    ).toBe(true);
    expect(env.sizes[0]).toEqual([180, 320]);
    expect(env.videos[0].src).toBe(url);
    await vi.advanceTimersByTimeAsync(31_000);
    expect(env.videos[0].src).toBe("");
    expect(vi.getTimerCount()).toBe(0);
  });
  it("recovers a stale last picture without mislabeling the replacement or changing the sample count", async () => {
    const env = fixture({ staleTail: true });
    const { images, times } = await capture(55, 5, false);
    expect(env.drawn.at(-2)).toBeCloseTo(59.94, 5);
    expect(env.drawn.at(-1)).toBeCloseTo(59.898, 5);
    expect(images).toHaveLength(5);
    expect(times).toHaveLength(5);
    expect(times[4]).toBe(4.898);
    expect(images[4]).toBe("data:image/jpeg;base64," + btoa("59.898"));
    expect(images[4]).not.toBe(images[3]);
  });
  it("bounds the tail retry on a held image and keeps the original sample time", async () => {
    const env = fixture();
    const { images, times } = await capture(55, 5, false);
    expect(env.drawn).toHaveLength(6);
    expect(new Set(images).size).toBe(1);
    expect(times[4]).toBe(4.94);
  });
  it("preserves portrait aspect ratio and bounds all data URLs together even with noisy frames", async () => {
    const env = fixture({ width: 1080, height: 1920, large: true });
    const { images } = await capture();
    expect(env.sizes[0]).toEqual([324, 576]);
    expect(env.qualities).toContain(0.8);
    expect(images).toHaveLength(9);
    expect(images.join("").length).toBeLessThanOrEqual(1_600_000);
  });
  it("rejects unsafe sources before touching media and never exposes private URLs", async () => {
    const env = fixture();
    for (const url of [
      "",
      "file:///private.mp4",
      "javascript:void(0)",
      "data:video/mp4,AAAA",
      "https://other.test/private",
      "blob:https://other.test/private",
      "https://private@studio.test/clip",
    ]) {
      await expect(capture(0, 3, false, url)).rejects.toThrow(/预览|跨域/);
    }
    await expect(capture(-1)).rejects.toThrow(/开始时间/);
    await expect(capture(0, NaN)).rejects.toThrow(/时长/);
    expect(env.videos).toHaveLength(0);
  });
  it("does not silently substitute other footage on range, decode or canvas failures", async () => {
    const range = fixture();
    await expect(capture(60)).rejects.toThrow(/超出/);
    expect(range.drawn).toEqual([]);
    fixture({ failure: "decode" });
    await expect(capture()).rejects.toThrow(/解码/);
    const blocked = fixture({ failure: "security" });
    await expect(capture()).rejects.toThrow(/跨域/);
    expect(blocked.videos[0].src).toBe("");
    expect(blocked.canvases[0].width).toBe(0);
  });
  it("cancels active, queued and subsequent extraction without keeping a decoder", async () => {
    const env = fixture({ stalled: "load" });
    const first = capture(),
      next = capture(4);
    await Promise.resolve();
    controller.abort();
    for (const result of [first, next, capture()])
      await expect(result).rejects.toMatchObject({ name: "AbortError" });
    expect(env.videos).toHaveLength(1);
    expect(env.videos[0].src).toBe("");
  });
  it.each(["load", "seek"] as const)(
    "times out a stalled %s and removes timers",
    async (stalled) => {
      vi.useFakeTimers();
      const env = fixture({ stalled });
      const failed = expect(capture()).rejects.toMatchObject({
        name: "TimeoutError",
      });
      await vi.advanceTimersByTimeAsync(13_000);
      await failed;
      expect(env.videos[0].src).toBe("");
      expect(vi.getTimerCount()).toBe(0);
    },
  );
});
