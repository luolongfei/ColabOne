import { colabOneDramaDecode } from "./colabOneDramaDecode";

export interface ColabOneDramaNeighborFrames {
  previousLast: string;
  currentFirst: string;
  currentLast: string;
  nextFirst: string;
}

type Shot = { seconds: number; kind?: string };
const fps = 24;

function cleanSource(url: string) {
  let source: URL;
  let path: string;
  try {
    if (!url.trim()) throw new Error();
    source = new URL(url, location.href);
    path = decodeURIComponent(source.pathname);
    if (
      !["http:", "https:", "blob:"].includes(source.protocol) ||
      source.origin === "null" ||
      source.origin !== location.origin ||
      source.username ||
      source.password ||
      source.hash
    )
      throw new Error();
  } catch {
    throw new Error("请重新打开当前初剪的同源净版或本地视频副本。");
  }
  // A negative check only. An opaque URL cannot prove a clean master.
  if (
    path.includes("_字幕版.") ||
    source.searchParams.get("artifact_role") === "subtitled_master" ||
    /^(1|true)$/i.test(source.searchParams.get("subtitle_burned_in") ?? "")
  )
    throw new Error("字幕版不能作为接戏参考，请选择无字幕净版。");
  return source;
}

function boundaries(shots: readonly Shot[], index: number) {
  if (
    !Number.isInteger(index) ||
    index < 1 ||
    index + 1 >= shots.length ||
    shots.length > 64
  )
    throw new Error("请选择同一段初剪中前后都有相邻镜头的中间一镜。");

  let count = 0;
  let first = 0;
  for (const [i, shot] of shots.entries()) {
    if (
      !Number.isInteger(shot?.seconds) ||
      shot.seconds < 1 ||
      shot.seconds > 15
    )
      throw new Error("分镜时长不符，每镜应为 1 至 15 的整数秒。");
    if (Math.abs(i - index) <= 1 && shot.kind === "card")
      throw new Error("相邻三镜中含时间字幕卡，无法提取接戏参考。");
    if (i === index) first = count;
    count += shot.seconds * fps;
  }
  if (count > 600 * fps)
    throw new Error("净版超过 10 分钟，无法完整核对帧序。");
  const next = first + shots[index].seconds * fps;
  return { count, positions: [first - 1, first, next - 1, next] };
}

/**
 * The caller must verify the clean-master artifact and supply its complete
 * untrimmed shot list. Never sample the visible player or a caption overlay.
 * The decoder owns each VideoFrame and closes it right after this callback.
 */
export async function colabOneDramaNeighborFrames(
  cleanUrl: string,
  shots: readonly Shot[],
  index: number,
  signal: AbortSignal,
): Promise<ColabOneDramaNeighborFrames> {
  signal.throwIfAborted();
  const { count, positions } = boundaries(shots, index);
  const source = cleanSource(cleanUrl);
  const images: string[] = [];
  let canvas: HTMLCanvasElement | undefined;
  let seen = 0;
  let problem = "";
  const visit = (frame: VideoFrame, number: number) => {
    signal.throwIfAborted();
    const { displayWidth: w, displayHeight: h, visibleRect: rect } = frame;
    if (
      number !== seen ||
      !Number.isSafeInteger(frame.timestamp) ||
      Math.abs(frame.timestamp - (number * 1e6) / fps) > 2
    ) {
      problem = "净版帧序或时间戳与分镜不符，无法精确取帧。";
      throw new Error(problem);
    }
    if (
      !((w === 480 && h === 832) || (w === 832 && h === 480)) ||
      (rect && (rect.width !== w || rect.height !== h)) ||
      (canvas && (canvas.width !== w || canvas.height !== h))
    ) {
      problem = "请使用画幅一致的 480P 初剪净版（480×832 或 832×480）。";
      throw new Error(problem);
    }
    seen++;
    if (!canvas) {
      canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
    }
    if (number !== positions[images.length]) return;
    // Decode catches visitor exceptions. Preserve a useful, URL-free message.
    problem = "无法无损提取接戏画面，请检查设备的画布与 PNG 编码支持。";
    const ctx = canvas.getContext("2d", { alpha: false });
    if (!ctx) throw new Error(problem);
    ctx.drawImage(frame, 0, 0);
    const png = canvas.toDataURL("image/png");
    if (
      ctx.isContextLost?.() ||
      !/^data:image\/png;base64,[A-Za-z0-9+/]/.test(png)
    )
      throw new Error(problem);
    images.push(png);
    problem = "";
  };
  try {
    const complete = await colabOneDramaDecode(source, count, signal, visit);
    signal.throwIfAborted();
    // A short decode can still contain all four pictures. Verify the complete
    // take before letting any of them leave this function.
    if (!complete || seen !== count || images.length !== 4 || problem)
      throw new Error(
        problem ||
          "无法精确解码，请核对净版分镜总时长，使用支持逐帧解码的设备和每秒 24 帧的 H3 初剪净版。",
      );
    const [previousLast, currentFirst, currentLast, nextFirst] = images;
    return { previousLast, currentFirst, currentLast, nextFirst };
  } finally {
    if (canvas) canvas.width = canvas.height = 0;
  }
}
