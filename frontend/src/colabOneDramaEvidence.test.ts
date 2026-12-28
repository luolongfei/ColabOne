import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { colabOneDramaEvidence } from "./colabOneDramaEvidence";
import {
  colabOneDirectorObservation,
  colabOneRunDramaDirector,
  type ColabOneDirectorRun,
} from "./colabOneDramaDirectorRun";
import { colabOneDramaProject, colabOneDramaShot } from "./colabOneShortDrama";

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

it("reviews the incoming edit and only refreshes affected joins after one approved retake", async () => {
  const env = fixture();
  const project = colabOneDramaProject();
  const interior = () => ({
    ...colabOneDramaShot(),
    scene: "车内",
    desc: "两人坐在后排",
  });
  project.shots = [
    { ...interior(), scene: "车外" },
    {
      ...interior(),
      desc: "她给他披上外套",
      continuity: "门已关好",
      firstFrame: "private-key",
    },
    { ...colabOneDramaShot("cutaway"), scene: "钟楼" },
    interior(),
    { ...interior(), locked: true },
    colabOneDramaShot("card"),
    interior(),
  ];
  const seen: Array<[number, number | undefined]> = [];
  const release = vi.fn();
  const render: ColabOneDirectorRun["render"] = vi.fn(async (change) => {
    expect(change?.indices).toEqual([3]);
    Object.assign(project, change?.plan);
    return "replacement";
  });
  const host: ColabOneDirectorRun = {
    project,
    signal: controller.signal,
    render,
    status: vi.fn(),
    cast: vi.fn(),
    commit: vi.fn(),
    existing: async () => ({ task: "old" }),
    media: async (task) => ({ url: "/" + task + ".mp4", release }),
    request: async (mode, raw, images) => {
      if (mode === "direction") {
        expect(raw).toMatchObject({
          review_time: 0.03,
          review_fix: "起幅时保持坐姿",
        });
        return {
          direction: { action: "Stay seated.", ambience: "Rain.", voices: [] },
        };
      }
      expect(mode).toBe("review");
      const data = raw as {
        shot: { number: number };
        previousShot?: { number: number };
        times: number[];
      };
      expect(images).toHaveLength(data.times.length);
      expect(JSON.stringify(data)).not.toMatch(/private-key|data:image|\.mp4/);
      const number = data.shot.number;
      if (number === 2) {
        expect(data.shot).toMatchObject({ handContact: true });
        expect(data.shot).not.toHaveProperty("plannedActionSeconds");
        expect(data.times).toHaveLength(9);
        expect(data.times[4]).toBeCloseTo(2.485, 3);
      } else expect(data.shot).not.toHaveProperty("handContact");
      seen.push([number, data.previousShot?.number]);
      if (number === 4)
        expect(data.previousShot).toMatchObject({
          side: "top",
          continuity: "门已关好",
        });
      if (
        (number === 4 && seen.length <= 6) ||
        (number === 5 && seen.length > 6)
      )
        return {
          verdict: "retake",
          reason: "前镜已坐好，本镜再次上车",
          frame: 1,
          issues: ["走位不对"],
          fix: "起幅时保持坐姿",
        };
      return {
        verdict: "pass",
        reason: "站位正确",
        frame: 1,
        issues: [],
        fix: "",
      };
    },
  };
  await colabOneRunDramaDirector(host, "", "draft", true);
  expect(seen).toEqual([
    [1, undefined],
    [2, undefined],
    [3, undefined],
    [4, 2],
    [5, 4],
    [7, undefined],
    [4, 2],
    [5, 4],
  ]);
  expect(render).toHaveBeenCalledTimes(1);
  expect(project.shots.map((s) => s.take)).toEqual([1, 1, 1, 2, 1, 1, 1]);
  expect(project.director?.reports.map((r) => [r.index, r.verdict])).toEqual([
    [0, "pass"],
    [1, "pass"],
    [2, "pass"],
    [3, "pass"],
    [4, "retake"],
    [6, "pass"],
  ]);
  expect(env.loads).toEqual([
    "https://studio.test/old.mp4",
    "https://studio.test/replacement.mp4",
  ]);
  expect(release).toHaveBeenCalledTimes(2);
});

// Simulate asynchronous media events locally, with the playhead encoded in
// each draw call so tests can catch accidental cross-shot seek interference.
function fixture(
  options: {
    stalled?: "load" | "seek";
    failure?: "decode" | "security";
    width?: number;
    height?: number;
    large?: boolean;
    detailTooLarge?: boolean;
    staleTail?: boolean;
  } = {},
) {
  const loads: string[] = [];
  const drawn: number[] = [];
  const placed: number[][] = [];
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
        drawImage(video: Video, ...coords: number[]) {
          drawn.push(video.currentTime);
          placed.push(coords);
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
        if (options.detailTooLarge && Math.max(node.width, node.height) === 832)
          return "data:image/jpeg;base64," + "A".repeat(240_000);
        return encode(type, quality);
      };
      canvases.push(node);
      return node;
    },
  });
  return { videos, canvases, loads, drawn, placed, sizes, qualities };
}

describe("local shot evidence", () => {
  it("identifies contact to review without interpreting dialogue or head movement as hand beats", () => {
    const p = colabOneDramaProject();
    const s = colabOneDramaShot();
    p.shots.push(s);
    const observation = (criteria = "") =>
      colabOneDirectorObservation(p, 0, criteria, "", [0.03, 1, 4]).shot;
    for (const desc of [
      "递给他礼盒",
      "握住她的手",
      "扶她坐下",
      "抓住他的衣角",
      "两人抬起木箱",
      "把外套披在她肩上",
    ]) {
      s.desc = desc;
      expect(observation().handContact, desc).toBe(true);
    }
    for (const desc of [
      "抬起头",
      "抓紧时间",
      "没有握住她的手",
      "他说“把外套披上”。",
      "她抬起眼看他",
    ]) {
      s.desc = desc;
      expect(observation().handContact, desc).toBeUndefined();
    }
    expect(observation("检查两人的握手").handContact).toBe(true);
    s.kind = "cutaway";
    expect(observation("递出礼盒").handContact).toBeUndefined();
  });
  it("keeps the opening comparison and takes an extra sample inside a known grip interval", async () => {
    const env = fixture({ width: 480, height: 832 });
    const { times, images } = await colabOneDramaEvidence(
      "/cut.mp4",
      4,
      10,
      true,
      controller.signal,
      [50, 70],
      4,
      true,
    );
    expect(times).toEqual([0.03, 0.25, 0.8, 4.54, 5.36, 6, 6.46, 7.6, 9.94]);
    expect(images).toHaveLength(9);
    expect(env.drawn).toEqual([4 - 0.5 / 24, ...times.map((t) => 4 + t)]);
    expect(env.sizes[5]).toEqual([480, 832]);
    expect(images.join("").length).toBeLessThanOrEqual(1_600_000);
  });
  it("retains nine ordered samples and falls back to the original image budget for noisy hand details", async () => {
    const env = fixture({ detailTooLarge: true });
    const { times, images } = await colabOneDramaEvidence(
      "/cut.mp4",
      5,
      5,
      false,
      controller.signal,
      undefined,
      5,
      true,
    );
    expect(times).toHaveLength(9);
    expect(times.every((t, i) => !i || t > times[i - 1])).toBe(true);
    expect(env.sizes).toContainEqual([832, 468]);
    expect(env.sizes).toContainEqual([576, 324]);
    expect(images.join("").length).toBeLessThanOrEqual(1_600_000);
  });
  it("pairs the last frame of the preceding take with the opening and samples early dialogue resets", async () => {
    const env = fixture({ width: 1080, height: 1920 });
    const { times, images, previousSide } = await colabOneDramaEvidence(
      "/cut.mp4",
      14,
      5,
      false,
      controller.signal,
      undefined,
      11,
    );
    expect(previousSide).toBe("left");
    expect(times.slice(0, 3)).toEqual([0.03, 0.25, 0.8]);
    expect(times.at(-1)).toBe(4.94);
    expect(images).toHaveLength(times.length);
    expect(env.drawn).toEqual([11 - 0.5 / 24, ...times.map((t) => 14 + t)]);
    expect(env.placed.slice(0, 3)).toEqual([
      [0, 0, 324, 576],
      [324, 0, 324, 576],
      [0, 0, 324, 576],
    ]);
    expect(env.sizes.slice(0, 2)).toEqual([
      [648, 576],
      [324, 576],
    ]);
  });
  it("keeps all nine action checkpoints and the existing upload budget in landscape", async () => {
    const env = fixture({ large: true });
    const { images, times, previousSide } = await colabOneDramaEvidence(
      "/cut.mp4",
      4,
      10,
      true,
      controller.signal,
      [50, 70],
      4,
    );
    expect(previousSide).toBe("top");
    expect(env.placed.slice(0, 2)).toEqual([
      [0, 0, 576, 324],
      [0, 324, 576, 324],
    ]);
    expect(times).toEqual([0.03, 0.25, 0.8, 4.54, 5.36, 6.46, 7.6, 8.65, 9.94]);
    expect(images).toHaveLength(9);
    expect(images.join("").length).toBeLessThanOrEqual(1_600_000);
  });
  it("rejects an invalid comparison boundary before touching the decoder", async () => {
    const env = fixture();
    for (const end of [0, NaN, -1, 5.01]) {
      await expect(
        colabOneDramaEvidence(
          "/cut.mp4",
          5,
          4,
          false,
          controller.signal,
          undefined,
          end,
        ),
      ).rejects.toThrow(/开始时间/);
    }
    expect(env.videos).toHaveLength(0);
  });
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
