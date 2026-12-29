import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { colabOneDramaDecode } from "./colabOneDramaDecode";
import { colabOneDramaNeighborFrames } from "./colabOneDramaNeighborFrames";

vi.mock("./colabOneDramaDecode", () => ({ colabOneDramaDecode: vi.fn() }));
const decode = vi.mocked(colabOneDramaDecode);
const take = "/takes/clean";
const shot = (seconds: number, kind = "shot") => ({ seconds, kind });
const sequence = [shot(2), shot(3), shot(4)];
const png = (index: number) => "data:image/png;base64," + btoa(String(index));
const get = (signal = new AbortController().signal) =>
  colabOneDramaNeighborFrames(take, sequence, 1, signal);

function fixture(
  options: {
    landscape?: boolean;
    change?: (index: number) => Partial<VideoFrame>;
    dropLast?: boolean;
    failFlush?: boolean;
  } = {},
) {
  const paints: number[][] = [];
  const width = options.landscape ? 832 : 480;
  const height = options.landscape ? 480 : 832;
  let index = -1;
  const ctx = {
    drawImage: vi.fn((frame: VideoFrame, ...args: number[]) => {
      index = Math.round((frame.timestamp * 24) / 1e6);
      paints.push([index, canvas.width, canvas.height, ...args]);
    }),
    isContextLost: vi.fn(() => false),
  };
  const canvas = {
    width: 0,
    height: 0,
    getContext: vi.fn(() => ctx),
    toDataURL: vi.fn((_mime: string) => png(index)),
  };
  const create = vi.fn(() => canvas);
  vi.stubGlobal("document", { createElement: create });
  decode.mockImplementation(async (_, count, signal, visit) => {
    for (let i = 0; i < count - Number(Boolean(options.dropLast)); i++) {
      const frame = {
        timestamp: Math.round((i * 1e6) / 24),
        displayWidth: width,
        displayHeight: height,
        ...options.change?.(i),
      } as VideoFrame;
      try {
        visit(frame, i);
      } catch {
        // The real local decoder converts visitor failures to false.
        signal.throwIfAborted();
        return false;
      }
    }
    return !options.failFlush;
  });
  return { paints, create, canvas, ctx };
}

beforeEach(() => {
  vi.stubGlobal("location", new URL("https://studio.test/"));
});
afterEach(() => {
  vi.unstubAllGlobals();
  decode.mockReset();
});

describe("H3 clean draft neighbor frames", () => {
  it("keeps both sides of both cuts at exact full-resolution frame numbers", async () => {
    const { paints, canvas, create } = fixture();
    const signal = new AbortController().signal;
    await expect(get(signal)).resolves.toEqual({
      previousLast: png(47),
      currentFirst: png(48),
      currentLast: png(119),
      nextFirst: png(120),
    });
    expect(decode).toHaveBeenCalledOnce();
    expect(decode).toHaveBeenCalledWith(
      new URL(take, location.href),
      216,
      signal,
      expect.any(Function),
    );
    expect(create).toHaveBeenCalledExactlyOnceWith("canvas");
    expect(paints).toEqual([47, 48, 119, 120].map((i) => [i, 480, 832, 0, 0]));
    expect(canvas.toDataURL.mock.calls).toEqual(Array(4).fill(["image/png"]));
    expect([canvas.width, canvas.height]).toEqual([0, 0]);
  });

  it("counts earlier cards and supports landscape desktop Blobs", async () => {
    const { paints } = fixture({ landscape: true });
    const url = "blob:https://studio.test/clean";
    await colabOneDramaNeighborFrames(
      url,
      [shot(3, "card"), shot(1), shot(1), shot(2), shot(5)],
      2,
      new AbortController().signal,
    );
    expect(paints).toEqual([95, 96, 119, 120].map((i) => [i, 832, 480, 0, 0]));
    expect(decode.mock.calls[0][0].href).toBe(url);
    expect(decode.mock.calls[0][1]).toBe(288);
  });

  it("refuses missing neighbors, cards, fractional and oversized timelines before decoding", async () => {
    const run = (shots: typeof sequence, index = 1) =>
      colabOneDramaNeighborFrames(
        take,
        shots,
        index,
        new AbortController().signal,
      );
    for (const edge of [-1, 0, 2, 1.5, NaN])
      await expect(run(sequence, edge)).rejects.toThrow();
    for (const seconds of [0, -1, 16, 1.5, NaN, Infinity])
      await expect(run([...sequence, shot(seconds)])).rejects.toThrow(/时长/);
    for (const pos of [0, 1, 2]) {
      const rows = sequence.map((s, i) => (i === pos ? shot(1, "card") : s));
      await expect(run(rows)).rejects.toThrow(/字幕卡/);
    }
    await expect(run(Array(41).fill(shot(15)))).rejects.toThrow(/10 分钟/);
    await expect(run(Array(65).fill(shot(1)))).rejects.toThrow();
    expect(decode).not.toHaveBeenCalled();
  });

  it("never fetches remote, credentialed, fragment-only or identified burned-in sources", async () => {
    for (const url of [
      "",
      "data:video/mp4;base64,AA==",
      "file:///tmp/draft.mp4",
      "//other.test/take",
      "blob:https://other.test/take",
      "https://user:pass@studio.test/take",
      "/clean#t=1,3",
      "/draft_字幕版.mp4",
      "/take?artifact_role=subtitled_master",
      "/take?subtitle_burned_in=true",
    ]) {
      await expect(
        colabOneDramaNeighborFrames(
          url,
          sequence,
          1,
          new AbortController().signal,
        ),
      ).rejects.toThrow(/净版/);
    }
    expect(decode).not.toHaveBeenCalled();
  });

  it("does not use player seeks or return partial results even after capturing the four frames", async () => {
    const { create } = fixture();
    decode.mockResolvedValueOnce(false);
    await expect(get()).rejects.toThrow(/精确解码/);
    expect(create).not.toHaveBeenCalled();
    for (const options of [{ dropLast: true }, { failFlush: true }]) {
      const { paints, canvas } = fixture(options);
      await expect(get()).rejects.toThrow(/精确解码/);
      expect(paints).toHaveLength(4);
      expect(canvas.width).toBe(0);
    }
  });

  it("refuses a one-frame shift, invalid timestamp or resolution change anywhere in the take", async () => {
    for (const change of [
      { timestamp: Math.round((122 * 1e6) / 24) },
      { timestamp: NaN },
      { displayWidth: 768, displayHeight: 1344 },
      { displayWidth: 832, displayHeight: 480 },
      { visibleRect: { width: 479, height: 832 } as DOMRectReadOnly },
    ]) {
      const { canvas } = fixture({ change: (i) => (i === 121 ? change : {}) });
      await expect(get()).rejects.toThrow(/帧序|画幅/);
      expect(canvas.height).toBe(0);
    }
  });

  it("cleans up and refuses missing or lossy image data", async () => {
    for (const bad of [
      "data:,",
      "data:image/png;base64,",
      "data:image/jpeg;base64,AA==",
    ]) {
      const { canvas } = fixture();
      canvas.toDataURL.mockReturnValueOnce(bad);
      await expect(get()).rejects.toThrow(/PNG/);
      expect(canvas.width).toBe(0);
    }
    const { ctx } = fixture();
    ctx.isContextLost.mockReturnValueOnce(true);
    await expect(get()).rejects.toThrow(/PNG/);
  });

  it("preserves cancellation before, during and after frame selection", async () => {
    const before = new AbortController();
    before.abort();
    await expect(get(before.signal)).rejects.toMatchObject({
      name: "AbortError",
    });
    expect(decode).not.toHaveBeenCalled();
    for (const pos of [48, 130]) {
      const controller = new AbortController();
      const { canvas } = fixture({
        change: (i) => {
          if (i === pos) controller.abort();
          return {};
        },
      });
      await expect(get(controller.signal)).rejects.toMatchObject({
        name: "AbortError",
      });
      expect(canvas.height).toBe(0);
    }
  });
});
