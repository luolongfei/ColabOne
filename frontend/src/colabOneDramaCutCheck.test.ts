import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { colabOneDramaCutCheck } from "./colabOneDramaCutCheck";

const controller = () => new AbortController();
const shot = (
  id: string,
  kind: "shot" | "reaction" | "card" | "cutaway" = "shot",
) => ({ id, kind, seconds: 2 });
const pair = [shot("a"), shot("b")];

beforeEach(() => {
  vi.stubGlobal("location", new URL("https://studio.test/"));
});
afterEach(() => {
  vi.unstubAllGlobals();
});

// Synthetic 24 fps takes. Each letter denotes one composition at a cut,
// within the first four frames, after settling, or at the end of a take.
function fixture(
  sequence: string[],
  stalled = false,
  framing?: (frame: number) => number,
) {
  class Video extends EventTarget {
    readyState = 2;
    videoWidth = 768;
    videoHeight = 1344;
    duration = sequence.length * 2;
    time = 0;
    src = "";
    load() {
      if (this.src)
        queueMicrotask(() => this.dispatchEvent(new Event("loadeddata")));
    }
    removeAttribute(name: string) {
      if (name === "src") this.src = "";
    }
    set currentTime(v: number) {
      this.time = v;
      if (!stalled)
        queueMicrotask(() => this.dispatchEvent(new Event("seeked")));
    }
    get currentTime() {
      return this.time;
    }
  }
  const video = new Video();
  let label = "";
  const canvas = {
    width: 0,
    height: 0,
    getContext: () => ({
      drawImage(source: unknown) {
        if (source !== video) {
          label = "A";
          return;
        }
        const frame = Math.floor(video.currentTime * 24);
        const t = frame % 48;
        if (framing) {
          label = framing(frame) > 0.5 ? "B" : "A";
          return;
        }
        label =
          sequence[Math.floor(frame / 48)][
            t === 0 ? 0 : t <= 4 ? 1 : t < 43 ? 2 : t < 47 ? 3 : 4
          ];
      },
      getImageData() {
        const blend = framing?.(Math.floor(video.currentTime * 24));
        const data = new Uint8ClampedArray(canvas.width * canvas.height * 4);
        for (let k = 0; k < data.length; k += 4) {
          const left = (k / 4) % canvas.width < canvas.width / 2;
          const shade =
            label === "A"
              ? left
                ? 70
                : 180
              : label === "B"
                ? left
                  ? 165
                  : 95
                : label === "C"
                  ? 126
                  : 0;
          const value =
            blend === undefined
              ? shade
              : left
                ? 70 + blend * 95
                : 180 - blend * 85;
          data.fill(value, k, k + 3);
        }
        return { data };
      },
    }),
    toDataURL: () => "data:image/jpeg;base64," + btoa(label),
  };
  vi.stubGlobal("document", {
    createElement: (name: string) => (name === "video" ? video : canvas),
  });
  return video;
}

describe("local cut review", () => {
  it("detects a repeated transient opening after a cutaway and uses absolute cut time", async () => {
    const video = fixture(["AABBB", "CCCCC", "AACCC"]);
    const report = vi.fn();
    const issues = await colabOneDramaCutCheck(
      "/local",
      [shot("one"), shot("two", "cutaway"), shot("three")],
      controller().signal,
      report,
    );
    expect(issues).toHaveLength(1);
    expect(issues[0]).toMatchObject({
      index: 2,
      shotId: "three",
      seconds: 4,
      matchIndex: 0,
      kind: "reset",
    });
    expect(issues[0].opening).not.toBe(issues[0].after);
    expect(report).toHaveBeenLastCalledWith(3, 3);
    expect(video.src).toBe("");
  });
  it.each([
    ["AAAAA", "BAAAA"],
    ["AAAAB", "AAAAA"],
  ])("detects a brief flash before or after the join %s %s", async (a, b) => {
    fixture([a, b]);
    const issues = await colabOneDramaCutCheck(
      "/local",
      pair,
      controller().signal,
    );
    expect(issues).toHaveLength(1);
    expect(issues[0].kind).toBe("flash");
    expect(issues[0].before).toBe(issues[0].after);
    expect(issues[0].opening).not.toBe(issues[0].before);
  });
  it("does not flag normal shot-reverse-shot, stable framings, deliberate fades or cards", async () => {
    const shots = [shot("a"), shot("b"), shot("c", "reaction")];
    for (const frames of [
      ["AAAAA", "BBBBB", "AAAAA"],
      ["AABBB", "CCCCC", "AAAAA"],
      ["00BBB", "CCCCC", "00AAA"],
    ]) {
      fixture(frames);
      expect(
        await colabOneDramaCutCheck("/local", shots, controller().signal),
      ).toEqual([]);
    }
    fixture(["AABBB", "CCCCC", "AACCC"]);
    expect(
      await colabOneDramaCutCheck(
        "/local",
        [shots[0], shot("card", "card"), shots[2]],
        controller().signal,
      ),
    ).toEqual([]);
  });
  it("checks only the local cast portraits and detects a reset to a new costume pose", async () => {
    fixture(["BBCCC", "AABBB"]);
    const decode = vi.fn(async () => {});
    vi.stubGlobal(
      "Image",
      class {
        decode = decode;
        removeAttribute() {}
      },
    );
    const portraits = () => [
      "https://other.test/remote.jpg",
      "data:image/svg+xml;base64,AAAA",
      "data:image/jpeg;base64,AAAA",
    ];
    const issues = await colabOneDramaCutCheck(
      "/local",
      pair,
      controller().signal,
      undefined,
      portraits,
    );
    expect(decode).toHaveBeenCalledTimes(1);
    expect(issues).toHaveLength(1);
    expect(issues[0]).toMatchObject({ index: 1, kind: "reset" });
    expect(issues[0].reference).toBe(issues[0].opening);
    expect(issues[0].reason).toContain("定妆");
  });
  it("compares an internal backdrop switch against only this shot's local portraits", async () => {
    fixture(["AAAAA"], false, (frame) => Number(frame < 22));
    const decode = vi.fn(async () => {});
    vi.stubGlobal(
      "Image",
      class {
        decode = decode;
        removeAttribute() {}
      },
    );
    const roles = vi.fn(() => [
      "data:image/png;base64,AAAA",
      "https://other.test/elsewhere.png",
    ]);
    const issues = await colabOneDramaCutCheck(
      "/local",
      [shot("first")],
      controller().signal,
      undefined,
      roles,
    );
    expect(decode).toHaveBeenCalledTimes(1);
    expect(roles.mock.calls).toEqual([[0]]);
    expect(issues).toHaveLength(1);
    expect(issues[0]).toMatchObject({
      kind: "internal",
      seconds: 22 / 24,
      reference: issues[0].opening,
    });
    expect(issues[0].reason).toContain("定妆照");
    fixture(["AAAAA"], false, (frame) => Number(frame === 15));
    const flash = await colabOneDramaCutCheck(
      "/local",
      [shot("first")],
      controller().signal,
      undefined,
      roles,
    );
    expect(roles).toHaveBeenCalledTimes(1);
    expect(flash[0].reference).toBeUndefined();
  });
  it("locates persistent unplanned cuts inside a take at 24 fps", async () => {
    fixture(["AAAAA", "AAAAA"], false, (frame) =>
      frame >= 65 && frame < 82 ? 1 : 0,
    );
    const issues = await colabOneDramaCutCheck(
      "/local",
      pair,
      controller().signal,
    );
    expect(issues.map((row) => [row.kind, row.index, row.seconds])).toEqual([
      ["internal", 1, 65 / 24],
      ["internal", 1, 82 / 24],
    ]);
    expect(issues[0].reason).toContain("第 18 帧");
    expect(issues[0].before).not.toBe(issues[0].opening);
    expect(issues[0].opening).toBe(issues[0].after);
  });
  it("includes a single shot and excludes a title card", async () => {
    fixture(["AAAAA"], false, (frame) => Number(frame >= 22));
    const check = (s: typeof pair) =>
      colabOneDramaCutCheck("/local", s, controller().signal);
    expect(await check([shot("one")])).toMatchObject([
      { index: 0, seconds: 22 / 24, kind: "internal" },
    ]);
    expect(await check([shot("card", "card")])).toEqual([]);
  });
  it("ignores a moving camera and small expressions", async () => {
    for (const change of [
      (frame: number) => Math.min(1, Math.max(0, (frame - 16) / 6)),
      (frame: number) => (frame > 22 ? 0.12 : 0),
    ]) {
      fixture(["AAAAA"], false, change);
      expect(
        await colabOneDramaCutCheck(
          "/local",
          [shot("one")],
          controller().signal,
        ),
      ).toEqual([]);
    }
  });
  it("surfaces an isolated frame inside the shot as a flash, not a new angle", async () => {
    fixture(["AAAAA"], false, (frame) => Number(frame === 15));
    expect(
      await colabOneDramaCutCheck("/local", [shot("one")], controller().signal),
    ).toMatchObject([{ kind: "flash", seconds: 15 / 24 }]);
  });
  it("fails closed on a mismatched timeline or cross-origin preview", async () => {
    const video = fixture(["AAAAA"]);
    await expect(
      colabOneDramaCutCheck("/local", pair, controller().signal),
    ).rejects.toThrow(/时长/);
    await expect(
      colabOneDramaCutCheck(
        "https://other.test/film",
        pair,
        controller().signal,
      ),
    ).rejects.toThrow(/同源/);
    expect(video.src).toBe("");
  });
  it("cancels an in-progress seek, tears down the player, and stops reporting", async () => {
    const video = fixture(["AAAAA", "BBBBB"], true);
    const abort = controller();
    const progress = vi.fn();
    const pending = colabOneDramaCutCheck(
      "/local",
      pair,
      abort.signal,
      progress,
    );
    await vi.waitFor(() => expect(video.currentTime).toBeGreaterThan(0));
    abort.abort();
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
    expect(progress).not.toHaveBeenCalled();
    expect(video.src).toBe("");
  });
});
