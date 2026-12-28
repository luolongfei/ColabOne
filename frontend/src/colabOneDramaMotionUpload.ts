import { colabOneDramaDecoded } from "./colabOneDramaEvidence";
import {
  colabOneDramaMotionData,
  colabOneDramaMotionFrames,
  colabOneDramaReferenceTime,
} from "./colabOneDramaMotion";

export function colabOneDramaMotionSize(format: unknown) {
  return format === "9:16" ? { w: 320, h: 576 } : { w: 576, h: 320 };
}

export async function colabOneDramaOpenMotion(
  source: unknown,
  format?: unknown,
  signal = new AbortController().signal,
) {
  if (!colabOneDramaMotionData(source))
    throw new Error("请选择 MP4 或 WebM 视频。");
  const video = document.createElement("video");
  video.preload = "auto";
  video.playsInline = true;
  video.muted = true;
  try {
    await colabOneDramaDecoded(
      video,
      signal,
      performance.now() + 12000,
      "loadeddata",
      () => {
        video.src = source;
        video.load();
      },
    );
    const ratio = video.videoWidth / video.videoHeight;
    if (
      !Number.isFinite(video.duration) ||
      video.duration < 0.5 ||
      video.duration > 15.1 ||
      !Number.isFinite(ratio)
    )
      throw new Error("请使用 0.5 至 15 秒的白模视频。");
    const { w, h } = colabOneDramaMotionSize(format);
    const target = w / h;
    if (format && Math.abs(ratio / target - 1) > 0.08)
      throw new Error("白模画幅与镜头不符，请选择 " + format + " 的预演。");
    return video;
  } catch (error) {
    colabOneDramaCloseMotion(video);
    throw error;
  }
}

export function colabOneDramaCloseMotion(video: HTMLVideoElement) {
  video.removeAttribute("src");
  video.load();
}

// Only pixels leave the device. Reuse the normalized image store, expiry and
// queue protections without exposing the imported container or its audio.
export async function colabOneDramaMotionSheets(
  source: unknown,
  seconds: number,
  format: unknown,
  upload: (sheet: string) => Promise<string>,
  current: () => boolean,
  signal = new AbortController().signal,
) {
  if (
    !Number.isInteger(seconds) ||
    seconds < 2 ||
    seconds > 14 ||
    (format !== "9:16" && format !== "16:9")
  )
    throw new Error("请重新选择 2 至 14 秒镜头的运动参考。");
  const video = await colabOneDramaOpenMotion(source, format, signal);
  const canvas = document.createElement("canvas");
  const { w, h } = colabOneDramaMotionSize(format);
  canvas.width = w * 6;
  canvas.height = h * 6;
  const check = () => {
    signal.throwIfAborted();
    if (!current()) throw new Error("镜头或实例已切换，已停止同步白模。");
  };
  try {
    check();
    const duration = video.duration;
    const ctx = canvas.getContext("2d", { alpha: false });
    if (!ctx) throw new Error("无法创建白模画布。");
    ctx.imageSmoothingQuality = "high";
    const count = colabOneDramaMotionFrames(seconds);
    const sheets: string[] = [];
    // Resample the full take, including the last pose, onto H3's 17k+5 grid.
    for (let i = 0; i < count; i++) {
      check();
      const target = colabOneDramaReferenceTime(duration, count, i);
      if (i)
        await colabOneDramaDecoded(
          video,
          signal,
          performance.now() + 12000,
          "seeked",
          () => {
            video.currentTime = target;
          },
        );
      check();
      if (Math.abs(video.currentTime - target) > 0.08)
        throw new Error("白模视频无法精确定位。");
      const slot = i % 36;
      if (!slot) ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(video, (slot % 6) * w, Math.floor(slot / 6) * h, w, h);
      if (slot === 35 || i === count - 1) {
        const url = canvas.toDataURL("image/webp", 0.96);
        if (!/^data:image\/(webp|png);base64,/.test(url))
          throw new Error("无法编码运动参考。");
        sheets.push(await upload(url));
      }
    }
    return sheets;
  } finally {
    canvas.width = canvas.height = 0;
    colabOneDramaCloseMotion(video);
  }
}
