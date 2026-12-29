import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { colabOneDramaDecode } from "./colabOneDramaDecode";

const source = new URL("https://studio.test/take");
const fixture = vi.hoisted(() => ({ stamps: [0, 1, 2], received: 3 }));
vi.mock("mp4box", () => {
  class Box {
    type = "avcC";
    start = 0;
    size = 16;
    hdr_size = 8;
  }
  const description = { avcC: new Box() };
  return {
    Box,
    createFile: () => ({
      appendBuffer: vi.fn(),
      getInfo: () => ({
        videoTracks: [
          {
            id: 1,
            codec: "avc1.64001e",
            nb_samples: 3,
            video: { width: 480, height: 832 },
          },
        ],
      }),
      getTrackSamplesInfo: () =>
        fixture.stamps.map((cts, i) => ({
          cts: cts + 2,
          duration: 1,
          timescale: 24,
          offset: 16 + i,
          size: 1,
          description,
          number: i,
          is_sync: i === 0,
        })),
    }),
  };
});

const release = vi.fn();
const close = vi.fn();
beforeEach(() => {
  fixture.stamps = [0, 1, 2];
  fixture.received = 3;
  vi.stubGlobal("location", source);
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(new Uint8Array(32), {
          headers: { "content-length": "32" },
        }),
    ),
  );
  vi.stubGlobal(
    "EncodedVideoChunk",
    class {
      timestamp: number;
      constructor(init: EncodedVideoChunkInit) {
        this.timestamp = init.timestamp;
      }
    },
  );
  vi.stubGlobal(
    "VideoDecoder",
    class {
      static isConfigSupported = async () => ({ supported: true });
      decodeQueueSize = 0;
      state = "configured";
      config: VideoDecoderInit;
      constructor(config: VideoDecoderInit) {
        this.config = config;
      }
      configure() {}
      decode({ timestamp }: EncodedVideoChunk) {
        if (fixture.received-- > 0)
          this.config.output({
            timestamp,
            close: release,
          } as unknown as VideoFrame);
      }
      close() {
        this.state = "closed";
        close();
      }
      async flush() {}
    },
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});
describe("local draft decoder", () => {
  it("normalizes the first presentation time and releases each frame", async () => {
    const visit = vi.fn();
    expect(
      await colabOneDramaDecode(source, 3, new AbortController().signal, visit),
    ).toBe(true);
    expect(visit.mock.calls.map(([f, i]) => [f.timestamp, i])).toEqual([
      [0, 0],
      [41667, 1],
      [83333, 2],
    ]);
    expect(fetch).toHaveBeenCalledWith(
      source.href,
      expect.objectContaining({ mode: "same-origin", redirect: "error" }),
    );
    expect(release).toHaveBeenCalledTimes(3);
    expect(close).toHaveBeenCalledTimes(1);
  });
  it("does not count incomplete or mistimed frames as full coverage", async () => {
    fixture.received = 2;
    const run = () =>
      colabOneDramaDecode(source, 3, new AbortController().signal, vi.fn());
    expect(await run()).toBe(false);
    fixture.received = 3;
    fixture.stamps = [0, 1, 1];
    expect(await run()).toBe(false);
    expect(release).toHaveBeenCalledTimes(5);
  });
  it("never requests a foreign or oversized preview and honors cancellation", async () => {
    const abort = new AbortController();
    expect(
      await colabOneDramaDecode(
        new URL("https://other.test/file"),
        3,
        abort.signal,
        vi.fn(),
      ),
    ).toBe(false);
    expect(
      await colabOneDramaDecode(source, 14401, abort.signal, vi.fn()),
    ).toBe(false);
    expect(fetch).not.toHaveBeenCalled();
    await expect(
      colabOneDramaDecode(source, 3, abort.signal, () => abort.abort()),
    ).rejects.toMatchObject({ name: "AbortError" });
    expect(release).toHaveBeenCalledTimes(1);
    expect(close).toHaveBeenCalledTimes(1);
  });
});
