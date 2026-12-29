import { colabOneDramaDecode } from "./colabOneDramaDecode";
import { colabOneDramaDecoded } from "./colabOneDramaEvidence";
import type { ColabOneDramaShot } from "./colabOneShortDrama";

type Shot = Pick<ColabOneDramaShot, "id" | "kind" | "seconds">;

export type ColabOneDramaCutIssue = {
  index: number;
  shotId: string;
  seconds: number;
  kind: "reset" | "flash" | "internal";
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

// Ignore exposure changes. A window lit by lightning is not a new angle.
function composition(a: Frame, b: Frame) {
  const n = a.luma.length;
  let shift = 0;
  for (let i = 0; i < n; i++) shift += a.luma[i] - b.luma[i];
  shift /= n;
  let difference = 0;
  for (let i = 0; i < n; i++)
    difference += Math.abs(a.luma[i] - b.luma[i] - shift);
  return difference / n;
}

// A take can begin in the intended set and still cut to the neutral
// background of a role photo several seconds into a line. Compare each
// candidate against that shot's own stills only, after finding a hard cut.
function portraitReturn(
  before: Frame,
  opening: Frame,
  after: Frame,
  portraits: Frame[],
  width: number,
) {
  function edges(frame: Frame) {
    const height = frame.luma.length / width;
    let sum = 0,
      squares = 0,
      count = 0;
    for (let row = 0; row < height / 3; row++) {
      for (let col = 0; col < width / 6; col++) {
        for (const x of [col, width - 1 - col]) {
          const y = frame.luma[row * width + x];
          sum += y;
          squares += y * y;
          count++;
        }
      }
    }
    const mean = sum / count;
    return { mean, variance: squares / count - mean * mean };
  }
  if (!portraits.length) return;
  const scene = edges(before);
  const next = edges(opening);
  const later = edges(after);
  let match: Frame | undefined;
  let best = Infinity;
  for (const role of portraits) {
    if (!detailed(role)) continue;
    const old = composition(role, before);
    const error = Math.max(
      composition(role, opening),
      composition(role, after),
    );
    if (error >= best || error >= 26 || old < error + 15) continue;
    // A centre crop or small head turn alters the face. For a looser match,
    // require a sustained change from a detailed set to a similar flat surround.
    if (Math.max(distance(role, opening), distance(role, after)) >= 14) {
      const photo = edges(role);
      if (
        scene.variance < 25 ** 2 ||
        photo.variance > 16 ** 2 ||
        [next, later].some(
          (v) => v.variance > 16 ** 2 || Math.abs(v.mean - photo.mean) > 24,
        )
      )
        continue;
    }
    best = error;
    match = role;
  }
  return match;
}

// A model can switch angles inside one planned take. Compare motion
// on both sides. When full decoding is unavailable, bisect only the
// suspect half-second windows to avoid thousands of playback seeks.
async function internalCuts(
  shot: Shot,
  start: number,
  take: Take,
  read: (at: number) => Promise<Frame>,
  references: () => Promise<Frame[]>,
  width: number,
  all?: readonly Frame[],
): Promise<ColabOneDramaCutIssue[]> {
  const issues: ColabOneDramaCutIssue[] = [];
  const count = Math.round(shot.seconds * 24);
  const samples = new Map<number, Frame>([
    [3, take.early],
    [count - 4, take.late],
  ]);
  const base = Math.round(start * 24);
  async function at(frame: number) {
    if (all) return all[base + frame];
    const cached = samples.get(frame);
    if (cached) return cached;
    const value = await read(start + (frame + 0.5) / 24);
    samples.set(frame, value);
    return value;
  }
  async function still(frame: number) {
    const preview = await at(frame);
    return preview.jpeg || (await read(start + (frame + 0.5) / 24)).jpeg;
  }
  const step = all ? 1 : 12;
  for (let left = 3; left < count - 4; left += step) {
    if (issues.length >= 8) {
      issues.at(-1)!.reason += "。本镜变化频繁，仅列前八处，请完整回看";
      break;
    }
    let lo = left;
    let hi = Math.min(lo + step, count - 4);
    if (composition(await at(lo), await at(hi)) < 20) continue;
    while (hi - lo > 1) {
      const mid = Math.floor((lo + hi) / 2);
      const center = await at(mid);
      const first = composition(await at(lo), center);
      const last = composition(center, await at(hi));
      if (first > last) hi = mid;
      else lo = mid;
    }
    // The join inspector is responsible for transient openings and tails.
    if (hi < 6 || count - hi < 6) continue;
    const before = await at(lo);
    const opening = await at(hi);
    const jump = composition(before, opening);
    if (jump < 20 || !detailed(before)) continue;
    const prior = await at(lo - 3);
    const after = await at(hi + 3);
    if (composition(before, after) < 9 && composition(prior, before) < 10) {
      issues.push({
        index: take.index,
        shotId: shot.id,
        seconds: (base + hi) / 24,
        kind: "flash",
        reason: `镜内第 ${hi + 1} 帧突然变化，几帧后又回到原构图，请检查是否有杂帧`,
        before: await still(lo),
        opening: await still(hi),
        after: await still(hi + 3),
      });
      continue;
    }
    if (!detailed(opening)) continue;
    if (
      jump <
        1.8 *
          Math.max(composition(prior, before), composition(opening, after)) ||
      composition(prior, after) < 0.7 * jump
    )
      continue;
    const reference = portraitReturn(
      before,
      opening,
      after,
      await references(),
      width,
    );
    issues.push({
      index: take.index,
      shotId: shot.id,
      seconds: (Math.round(start * 24) + hi) / 24,
      kind: "internal",
      reason: reference
        ? `镜内第 ${hi + 1} 帧突然切到与定妆照相似的画面，请核对背景、角色站位和口型`
        : `镜内第 ${hi + 1} 帧突然改变构图，请确认换角度是否有意，检查动作和视线是否接得上`,
      before: await still(lo),
      opening: await still(hi),
      after: await still(hi + 3),
      reference: reference?.jpeg,
    });
  }
  return issues;
}

/** Offline 24 fps check on the finished movie, independent of playback. */
export async function colabOneDramaCutCheck(
  url: string,
  shots: readonly Shot[],
  signal: AbortSignal,
  onProgress?: (done: number, total: number) => void,
  portraits?: (index: number) => readonly string[],
  onCoverage?: (decoded: boolean) => void,
): Promise<ColabOneDramaCutIssue[]> {
  signal.throwIfAborted();
  if (!shots.length) return [];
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
    let decoded: Frame[] | undefined;
    const read = async (at: number): Promise<Frame> => {
      signal.throwIfAborted();
      const ready = decoded?.[Math.floor(at * 24)];
      if (ready?.jpeg) return ready;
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
    // Keep compact luminance maps for the whole take. Encode only the
    // boundary evidence and the few internal changes that need review.
    const keys = new Set<number>();
    let origin = 0;
    for (const shot of shots) {
      const end = origin + shot.seconds;
      if (shot.kind !== "card") {
        for (const moment of [
          origin + 0.5 / 24,
          origin + 3.5 / 24,
          origin + Math.min(1.375, shot.seconds * 0.66),
          end - 3.5 / 24,
          end - 0.5 / 24,
        ])
          keys.add(Math.floor(moment * 24));
      }
      origin = end;
    }
    const frames: Frame[] = [];
    const keyLimit = keys.size + 600;
    const small = document.createElement("canvas");
    let previous: VideoFrame | undefined;
    try {
      const thumb = small.getContext("2d", {
        alpha: false,
        willReadFrequently: true,
      });
      if (thumb && typeof VideoDecoder !== "undefined") {
        small.width = canvas.width / 4;
        small.height = canvas.height / 4;
        thumb.imageSmoothingQuality = "medium";
        const grab = (frame: VideoFrame, i: number) => {
          thumb.drawImage(frame, 0, 0, small.width, small.height);
          const { data } = thumb.getImageData(0, 0, small.width, small.height);
          const luma = new Uint8Array(data.length / 4);
          for (let j = 0; j < data.length; j += 4)
            luma[j / 4] =
              (54 * data[j] + 183 * data[j + 1] + 19 * data[j + 2]) >> 8;
          const entry = { luma, jpeg: "" };
          if (
            previous &&
            keys.size < keyLimit &&
            composition(frames[i - 1], entry) >= 20
          ) {
            if (!frames[i - 1].jpeg) frames[i - 1].jpeg = sample(previous).jpeg;
            keys.add(i);
            keys.add(i + 3);
          }
          if (keys.has(i)) entry.jpeg = sample(frame).jpeg;
          frames.push(entry);
          previous?.close();
          previous = frame.clone();
        };
        if (
          await colabOneDramaDecode(
            src,
            Math.round(duration * 24),
            signal,
            grab,
          )
        )
          decoded = frames;
      }
    } finally {
      previous?.close();
      if (small !== canvas) small.width = small.height = 0;
      if (!decoded) frames.length = 0;
    }
    signal.throwIfAborted();
    onCoverage?.(!!decoded);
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
        let local: Frame[] | undefined;
        const references = async () => (local ??= await castFrames(index));
        const cast = take.moved && history.length ? await references() : [];
        const issue = inspect(history, shot, t, take, cast);
        if (issue) issues.push(issue);
        issues.push(
          ...(await internalCuts(
            shot,
            t,
            take,
            read,
            references,
            canvas.width / 4,
            decoded,
          )),
        );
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
