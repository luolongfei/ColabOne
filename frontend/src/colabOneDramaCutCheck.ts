import { colabOneDramaDecoded } from "./colabOneDramaEvidence";
import type { ColabOneDramaShot } from "./colabOneShortDrama";

type Shot = Pick<ColabOneDramaShot, "id" | "kind" | "seconds">;

export type ColabOneDramaCutIssue = {
  index: number;
  shotId: string;
  seconds: number;
  kind: "reset" | "flash";
  reason: string;
  matchIndex?: number;
  reference?: string;
  before: string;
  opening: string;
  after: string;
};

type Frame = { luma: Uint8Array; jpeg: string };

function distance(a: Frame, b: Frame) {
  let sum = 0;
  for (let i = 0; i < a.luma.length; i++)
    sum += Math.abs(a.luma[i] - b.luma[i]);
  return sum / a.luma.length;
}

// Exclude flat frames, especially fades through black. A match to an earlier
// camera alone is normal for dialogue. Look for a transient return to its
// opening pose, absent from the previous end states and lost almost at once.
function detailed(frame: Frame) {
  let sum = 0,
    squares = 0;
  for (const y of frame.luma) {
    sum += y;
    squares += y * y;
  }
  const n = frame.luma.length;
  return squares / n - (sum / n) ** 2 > 16 ** 2;
}

type Take = {
  index: number;
  first: Frame;
  last: Frame;
  early: Frame;
  late: Frame;
  settled: Frame;
  moved: boolean;
};

function inspect(
  history: Take[],
  shot: Shot,
  t: number,
  take: Take,
  portraits: Frame[],
): ColabOneDramaCutIssue | undefined {
  const prev = history.at(-1);
  if (!prev || take.index !== prev.index + 1) return;
  const jump = distance(prev.last, take.first);
  if (jump < 25) return;
  const base = { index: take.index, shotId: shot.id, seconds: t };
  // A lone frame (or a couple of frames) on either side of the splice.
  if (
    distance(prev.last, take.early) < 10 &&
    distance(take.first, take.early) > 25
  )
    return {
      ...base,
      kind: "flash",
      reason: "开头几帧突然跳变，随后又回到上镜落幅附近",
      before: prev.last.jpeg,
      opening: take.first.jpeg,
      after: take.early.jpeg,
    };
  if (
    distance(prev.late, take.first) < 10 &&
    distance(prev.late, prev.last) > 25
  )
    return {
      ...base,
      kind: "flash",
      reason: "上镜末尾几帧突然跳变，本镜又回到跳变前的画面",
      before: prev.late.jpeg,
      opening: prev.last.jpeg,
      after: take.first.jpeg,
    };
  if (!take.moved || !detailed(take.first)) return;
  let match: Take | undefined;
  let best = 11;
  for (const old of history) {
    if (distance(old.last, take.first) < 17) return;
    const diff = distance(old.first, take.first);
    if (old.moved && diff < best) {
      match = old;
      best = diff;
    }
  }
  // A first establishing performance may intentionally open on a portrait.
  // Only compare this take to its own cast, after a previous performance.
  const portrait =
    !match && history.some((old) => old.moved)
      ? portraits.find((frame) => distance(frame, take.first) < 14)
      : undefined;
  if (!match && !portrait) return;
  return {
    ...base,
    kind: "reset",
    matchIndex: match?.index,
    reference: match?.first.jpeg ?? portrait?.jpeg,
    reason: match
      ? `起幅和第 ${match.index + 1} 镜开头很像，随后迅速离开该构图，请复核是否重复起手`
      : "起幅与本镜定妆照十分相似，随后迅速换景，请复核站位和背景",
    before: prev.last.jpeg,
    opening: take.first.jpeg,
    after: take.settled.jpeg,
  };
}

/** Offline 24 fps check on the finished movie, independent of playback. */
export async function colabOneDramaCutCheck(
  url: string,
  shots: readonly Shot[],
  signal: AbortSignal,
  onProgress?: (done: number, total: number) => void,
  portraits?: (index: number) => readonly string[],
): Promise<ColabOneDramaCutIssue[]> {
  signal.throwIfAborted();
  if (shots.length < 2) return [];
  const src = new URL(url, location.href);
  if (
    !url.trim() ||
    !["http:", "https:", "blob:"].includes(src.protocol) ||
    src.origin !== location.origin ||
    src.username ||
    src.password
  )
    throw new Error("请使用同源成片检查接戏。");
  const video = document.createElement("video");
  video.preload = "auto";
  video.playsInline = true;
  video.muted = true;
  video.crossOrigin = "anonymous";
  const canvas = document.createElement("canvas");
  try {
    await colabOneDramaDecoded(
      video,
      signal,
      performance.now() + 12000,
      "loadeddata",
      () => {
        video.src = src.href;
        video.load();
      },
    );
    const duration = shots.reduce((sum, s) => sum + s.seconds, 0);
    if (
      !Number.isFinite(video.duration) ||
      !video.videoWidth ||
      !video.videoHeight ||
      shots.some((s) => !Number.isFinite(s.seconds) || s.seconds < 1) ||
      Math.abs(duration - video.duration) > 0.1
    )
      throw new Error("成片与分镜时长不符，请检查版本。");
    const portrait = video.videoWidth < video.videoHeight;
    canvas.width = portrait ? 192 : 336;
    canvas.height = portrait ? 336 : 192;
    const ctx = canvas.getContext("2d", {
      alpha: false,
      willReadFrequently: true,
    });
    if (!ctx) throw new Error("无法创建审片画布。");
    ctx.imageSmoothingQuality = "high";
    const read = async (at: number): Promise<Frame> => {
      await colabOneDramaDecoded(
        video,
        signal,
        performance.now() + 12000,
        "seeked",
        () => {
          video.currentTime = at;
        },
      );
      signal.throwIfAborted();
      if (Math.abs(video.currentTime - at) > 1 / 24)
        throw new Error("无法定位到镜头边界，请检查成片版本。");
      return sample(video);
    };
    const sample = (source: CanvasImageSource): Frame => {
      const { width, height } = canvas;
      ctx.drawImage(source, 0, 0, width, height);
      const data = ctx.getImageData(0, 0, width, height).data;
      // Average 4x4 blocks, reducing the effects of film grain and compression.
      const luma = new Uint8Array((width * height) / 16);
      let j = 0;
      for (let row = 0; row < height; row += 4) {
        for (let col = 0; col < width; col += 4) {
          let sum = 0;
          for (let y = row; y < row + 4; y++) {
            for (let x = col; x < col + 4; x++) {
              const i = (y * width + x) * 4;
              sum += 54 * data[i] + 183 * data[i + 1] + 19 * data[i + 2];
            }
          }
          luma[j++] = sum >> 12;
        }
      }
      return { luma, jpeg: canvas.toDataURL("image/jpeg", 0.82) };
    };

    // Input images stay on-device. In particular, never follow a URL from
    // an imported project, or decode an SVG that could reference other assets.
    const cache = new Map<string, Frame | undefined>();
    const castFrames = async (index: number) => {
      const frames: Frame[] = [];
      for (const data of (portraits?.(index) ?? []).slice(0, 9)) {
        signal.throwIfAborted();
        if (!/^data:image\/(?:jpe?g|webp|png);base64,/i.test(data)) continue;
        if (!cache.has(data)) {
          const image = new Image();
          const cancel = () => image.removeAttribute("src");
          signal.addEventListener("abort", cancel, { once: true });
          try {
            image.src = data;
            await image.decode();
            signal.throwIfAborted();
            cache.set(data, sample(image));
          } catch {
            signal.throwIfAborted();
            // A stale cast photo must not prevent checking the movie itself.
            cache.set(data, undefined);
          } finally {
            signal.removeEventListener("abort", cancel);
            cancel();
          }
        }
        const frame = cache.get(data);
        if (frame) frames.push(frame);
      }
      return frames;
    };
    const issues: ColabOneDramaCutIssue[] = [];
    const history: Take[] = [];
    let t = 0;
    for (const [index, shot] of shots.entries()) {
      signal.throwIfAborted();
      const end = t + shot.seconds;
      if (shot.kind === "card") history.length = 0;
      else {
        const first = await read(t + 0.5 / 24);
        const early = await read(t + 3.5 / 24);
        const settled = await read(t + Math.min(1.375, shot.seconds * 0.66));
        const late = await read(end - 3.5 / 24);
        const last = await read(end - 0.5 / 24);
        const take = {
          index,
          first,
          early,
          late,
          last,
          settled,
          moved:
            shot.kind !== "cutaway" &&
            distance(first, settled) > 19 &&
            distance(first, last) > 19,
        };
        const cast =
          take.moved && history.length ? await castFrames(index) : [];
        const issue = inspect(history, shot, t, take, cast);
        if (issue) issues.push(issue);
        history.push(take);
      }
      t = end;
      onProgress?.(index + 1, shots.length);
    }
    signal.throwIfAborted();
    return issues;
  } finally {
    video.removeAttribute("src");
    video.load();
    canvas.width = canvas.height = 0;
  }
}
