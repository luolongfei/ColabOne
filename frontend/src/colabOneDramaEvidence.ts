import {
  colabOneDramaBeatTimes,
  colabOneDramaMotionBeat,
  type ColabOneDramaBeatRange,
} from "./colabOneDramaMotion";
import type { ColabOneDramaShot } from "./colabOneShortDrama";

// This selects what to ask the vision reviewer to verify. It never infers
// contact from a script, changes choreography or labels a sampled pose.
export function colabOneDramaHandContact(
  shot: ColabOneDramaShot,
  criteria: string,
) {
  if (shot.kind === "card" || shot.kind === "cutaway" || shot.excludeCast)
    return false;
  const beat = colabOneDramaMotionBeat(shot)?.name;
  if (beat && ["道具交接", "拔出道具", "放下道具", "接人保护"].includes(beat))
    return true;
  const text = [
    shot.desc,
    shot.setup?.blocking,
    shot.setup?.propContinuity,
    criteria,
  ]
    .join("。")
    .replace(/“[^”]*”|「[^」]*」|"[^"]*"/g, "");
  return text.split(/[，。！？；,;.!?]/).some((clause) => {
    if (
      /没有|并未|不要|不许|不得|不能|无需|假装|未能|\b(?:no|never|not)\b/i.test(
        clause,
      )
    )
      return false;
    return (
      /递[给出过上](?!眼神)|交到.{0,8}手|(?:礼盒|包|信|钥匙|花|钱|物件|道具)交给|接过(?!话)|道具交接|手部接触|手指扣住|掌心接触/.test(
        clause,
      ) ||
      /[双左右伸]手.{0,7}(?:接住|护住|捧着|轻触|拿着)|轻触(?:枪身|手背|掌心)|收回袖[中里口]/.test(
        clause,
      ) ||
      /握[手住紧着]|紧握|扶[住起着他她]|搀扶|抓[住起紧](?!时间|机会|时机|重点|破绽)|攥住|托[住起着]|[握抓托].{0,5}(?:手腕|手掌|衣袖|衣角|肩膀)/.test(
        clause,
      ) ||
      /[抬举]起(?!头|眼|眸|下巴|脸|眉|脚|腿|视线|[左右双]?手[挥打示])|抬着|披[上到在给]|披(?:外套|披风|大衣)/.test(
        clause,
      ) ||
      /\b(?:handoff|hands? over|shakes? hands|grasps?|grips?|drapes?|lifts? (?:the|a))\b/i.test(
        clause,
      )
    );
  });
}

// All shots in a review share the caller's AbortSignal. Keep the decoder
// private to that review so seeking never interrupts the visible player.
type Decoder = {
  video: HTMLVideoElement;
  tail: Promise<void>;
  idle?: ReturnType<typeof setTimeout>;
  close: () => void;
};
const decoders = new WeakMap<AbortSignal, Decoder>();
const maxDataLength = 1_600_000; // Includes the JPEG data URL prefixes.

function cancelled() {
  return new DOMException("已取消审片。", "AbortError");
}
function timeout() {
  return new DOMException(
    "读取视频超时，请检查预览是否可播放后重试。",
    "TimeoutError",
  );
}
function localSource(url: string) {
  let src: URL;
  try {
    if (!url.trim()) throw new Error();
    src = new URL(url, location.href);
  } catch {
    throw new Error("没有可用的视频预览，请重新打开成片。");
  }
  if (
    !["http:", "https:", "blob:"].includes(src.protocol) ||
    src.origin !== location.origin ||
    src.username ||
    src.password
  )
    throw new Error("无法读取跨域视频画面，请用同源预览或本地视频副本审片。");
  return src.href;
}

function decoder(signal: AbortSignal) {
  const cached = decoders.get(signal);
  if (cached) {
    clearTimeout(cached.idle);
    return cached;
  }
  const video = document.createElement("video");
  video.preload = "auto";
  video.playsInline = true;
  video.muted = true;
  video.crossOrigin = "anonymous";
  const session: Decoder = {
    video,
    tail: Promise.resolve(),
    close() {
      clearTimeout(session.idle);
      signal.removeEventListener("abort", session.close);
      decoders.delete(signal);
      video.removeAttribute("src");
      video.load();
    },
  };
  signal.addEventListener("abort", session.close, { once: true });
  decoders.set(signal, session);
  return session;
}

export function colabOneDramaDecoded(
  video: HTMLVideoElement,
  signal: AbortSignal,
  deadline: number,
  event: "loadeddata" | "seeked",
  begin: () => void,
) {
  return new Promise<void>((resolve, reject) => {
    if (signal.aborted) return reject(cancelled());
    const remaining = deadline - performance.now();
    if (remaining <= 0) return reject(timeout());
    const timer = setTimeout(
      () => finish(timeout()),
      Math.min(12_000, remaining),
    );
    const ready = () => {
      if (!video.seeking && video.readyState >= 2) finish();
    };
    const fail = () =>
      finish(new Error("无法解码视频或定位到本镜，请确认成片可以正常播放。"));
    const abort = () => finish(cancelled());
    function finish(error?: Error) {
      clearTimeout(timer);
      signal.removeEventListener("abort", abort);
      video.removeEventListener("error", fail);
      video.removeEventListener(event, ready);
      video.removeEventListener("canplay", ready);
      if (error) reject(error);
      else resolve();
    }
    signal.addEventListener("abort", abort, { once: true });
    video.addEventListener("error", fail);
    video.addEventListener(event, ready);
    video.addEventListener("canplay", ready);
    try {
      begin();
    } catch {
      fail();
    }
  });
}

export function colabOneDramaSampleTimes(
  seconds: number,
  action: boolean,
  handContact = false,
) {
  // Leave the cut itself out of both neighboring samples. Keep the 0.6 s
  // reaction checkpoint and also cover follow-through and the final pose.
  const first = Math.min(0.03, seconds / 10);
  const end = seconds - Math.min(0.06, seconds / 10);
  if (action && seconds >= 1.4)
    return [
      first,
      0.16,
      0.3,
      0.45,
      0.6,
      0.9,
      0.9 + (end - 0.9) / 3,
      0.9 + ((end - 0.9) * 2) / 3,
      end,
    ];
  const count = Math.max(
    1,
    Math.min(action || handContact ? 9 : 5, Math.floor(seconds * 20)),
  );
  return Array.from({ length: count }, (_, i) =>
    count === 1 ? seconds / 2 : first + ((end - first) * i) / (count - 1),
  );
}

function jpeg(canvas: HTMLCanvasElement, budget: number, allowResize = false) {
  for (const quality of [0.9, 0.8, 0.68, 0.5]) {
    const uri = canvas.toDataURL("image/jpeg", quality);
    if (!uri.startsWith("data:image/jpeg;base64,"))
      throw new Error("浏览器无法生成审片图片。");
    if (uri.length <= budget) return uri;
  }
  if (allowResize) return "";
  throw new Error("审片图片过大，请使用初剪版重试。");
}

async function extract(
  video: HTMLVideoElement,
  src: string,
  start: number,
  duration: number,
  action: boolean,
  signal: AbortSignal,
  range?: ColabOneDramaBeatRange,
  previousEnd?: number,
  handContact = false,
) {
  if (signal.aborted) throw cancelled();
  const deadline = performance.now() + 30_000;
  if (video.src !== src || video.error || video.readyState < 2)
    await colabOneDramaDecoded(video, signal, deadline, "loadeddata", () => {
      video.src = src;
      video.load();
    });
  const seconds = Math.min(duration, video.duration - start);
  if (!Number.isFinite(video.duration) || seconds <= 0)
    throw new Error("本镜超出视频时长，请检查分镜与成片版本是否一致。");
  const { videoWidth: width, videoHeight: height } = video;
  if (!width || !height) throw new Error("视频没有可供审片的画面。");
  const scale = Math.min(1, 576 / Math.max(width, height));
  const canvas = document.createElement("canvas");
  const w = Math.max(1, Math.round(width * scale));
  const h = Math.max(1, Math.round(height * scale));
  canvas.width = w;
  canvas.height = h;
  // Keep the report index and timestamps local to this shot. A paired
  // opening uses one image slot, even when all nine action samples are needed.
  const previousSide: "left" | "top" | undefined =
    previousEnd === undefined ? undefined : w <= h ? "left" : "top";
  const times = (
    range && seconds >= 0.95
      ? colabOneDramaBeatTimes(seconds, range)
      : colabOneDramaSampleTimes(seconds, action, handContact)
  ).map((t) => Number(t.toFixed(3)));
  if (handContact && range && seconds >= 0.95) {
    // Trade the second follow-through for one central grip sample. A very
    // short interval may not contain a third distinct frame on the 24 fps edit.
    const mid = Number((((range[0] + range[1]) * seconds) / 200).toFixed(3));
    if (mid - times[4] >= 1 / 24 && times[5] - mid >= 1 / 24) {
      times.splice(7, 1);
      times.splice(5, 0, mid);
    }
  }
  if (previousSide && times.length >= 5) {
    // A brief reset to the costume pose can be gone by the first quarter.
    // Keep the midpoint, contact, release and final pose samples intact.
    if (!action && !range && times.length < 9 && times[1] > 0.25)
      times.splice(1, 0, 0.25);
    times[1] = Math.min(times[1], 0.25);
    times[2] = Math.min(times[2], 0.8);
  }
  const images: string[] = [];
  let remaining = maxDataLength;
  try {
    const ctx = canvas.getContext("2d", { alpha: false });
    if (!ctx) throw new Error("无法创建审片画布。");
    const draw = async (target: number, x = 0, y = 0, dw = w, dh = h) => {
      if (Math.abs(video.currentTime - target) > 0.0001 || video.seeking)
        await colabOneDramaDecoded(video, signal, deadline, "seeked", () => {
          video.currentTime = target;
        });
      if (signal.aborted) throw cancelled();
      if (Math.abs(video.currentTime - target) > (previousSide ? 0.01 : 0.1))
        throw new Error("视频预览无法精确定位，请改用本地视频副本。");
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(video, x, y, dw, dh);
    };
    // Preserve the full 480P draft detail for small fingers when it fits.
    // Never crop out the other hand or spend another image slot.
    const detail = Math.min(1, 832 / Math.max(width, height));
    const read = async (t: number, budget: number) => {
      if (handContact && detail > scale) {
        canvas.width = Math.max(1, Math.round(width * detail));
        canvas.height = Math.max(1, Math.round(height * detail));
        await draw(start + t, 0, 0, canvas.width, canvas.height);
        const image = jpeg(canvas, budget, true);
        if (image) return image;
        canvas.width = w;
        canvas.height = h;
      }
      await draw(start + t);
      return jpeg(canvas, budget);
    };
    for (const [i, t] of times.entries()) {
      const budget = Math.floor(remaining / (times.length - i));
      if (i === 0 && previousEnd !== undefined) {
        const x = previousSide === "left" ? w : 0;
        const y = previousSide === "top" ? h : 0;
        canvas.width = w + x;
        canvas.height = h + y;
        // Sample the centre of the last frame on the 24 fps edit grid.
        await draw(previousEnd - 0.5 / 24);
        await draw(start + t, x, y);
        const uri = jpeg(canvas, budget);
        images.push(uri);
        remaining -= uri.length;
        canvas.width = w;
        canvas.height = h;
        continue;
      }
      let uri = await read(t, budget);
      // A seek near EOF can advance currentTime before the decoder replaces
      // the previous picture. Try one adjacent 24 fps frame, still within
      // this shot. Never assign that image the original sample's time.
      if (
        i > 0 &&
        i === times.length - 1 &&
        video.duration - (start + t) < 0.12 &&
        uri === images[i - 1]
      ) {
        const earlier = Number((t - 1 / 24).toFixed(3));
        if (earlier > times[i - 1]) {
          const alternative = await read(earlier, budget);
          if (alternative !== uri) {
            uri = alternative;
            times[i] = earlier;
          }
        }
      }
      images.push(uri);
      remaining -= uri.length;
    }
    return { images, times, previousSide };
  } catch (error) {
    if (error instanceof DOMException && error.name === "SecurityError")
      throw new Error("浏览器禁止读取跨域画面，请用本地视频副本审片。");
    throw error;
  } finally {
    canvas.width = canvas.height = 0;
  }
}

export async function colabOneDramaEvidence(
  url: string,
  start: number,
  duration: number,
  action: boolean,
  signal: AbortSignal,
  range?: ColabOneDramaBeatRange,
  previousEnd?: number,
  handContact = false,
): Promise<{
  images: string[];
  times: number[];
  previousSide?: "left" | "top";
}> {
  if (signal.aborted) throw cancelled();
  if (
    !Number.isFinite(start) ||
    start < 0 ||
    !Number.isFinite(duration) ||
    duration <= 0 ||
    (previousEnd !== undefined &&
      (!Number.isFinite(previousEnd) ||
        previousEnd < 1 / 24 ||
        previousEnd > start))
  )
    throw new Error("请检查镜头的开始时间和时长。");
  const src = localSource(url);
  const session = decoder(signal);
  // A seek mutates the decoder. Serialize overlapping requests even if the
  // caller queues several shots before the previous one finishes.
  const job = session.tail.then(() =>
    extract(
      session.video,
      src,
      start,
      duration,
      action,
      signal,
      range,
      previousEnd,
      handContact,
    ),
  );
  const tail = job.then(
    () => {},
    () => {},
  );
  session.tail = tail;
  try {
    const result = await job;
    if (signal.aborted) throw cancelled();
    if (session.tail === tail) session.idle = setTimeout(session.close, 30_000);
    return result;
  } catch (error) {
    if (!signal.aborted && session.tail === tail) session.close();
    throw error;
  }
}
