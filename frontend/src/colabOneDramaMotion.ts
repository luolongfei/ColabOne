import type {
  ColabOneDramaPlan,
  ColabOneDramaShot,
} from "./colabOneShortDrama";
import {
  colabOneDramaBeatCast,
  colabOneDramaBeatFor,
  colabOneDramaBeats,
} from "./colabOneDramaBeats";
import { colabOneDramaCast } from "./colabOneDramaSpeech";

export type ColabOneDramaBeatRange = [number, number];
export type ColabOneDramaMotion = {
  key: string;
  label: string;
  enabled: boolean;
  generated?: boolean;
  source: string;
  anchors?: string;
  composition?: string;
};

// Approval binds a guide to the actual opening/closing plates. Replacing a
// plate may change who is holding an object without changing the script.
export function colabOneDramaMotionAnchors(s: {
  firstFrame?: unknown;
  lastFrame?: unknown;
  continueFrom?: unknown;
}) {
  return s.firstFrame || s.lastFrame || s.continueFrom
    ? JSON.stringify([
        s.firstFrame || "",
        s.lastFrame || "",
        s.continueFrom || "",
      ])
    : undefined;
}

export function colabOneDramaMotionSource(
  s: ColabOneDramaShot,
  p: ColabOneDramaPlan,
) {
  const cast = new Set(colabOneDramaCast(s));
  const setup = s.setup;
  return JSON.stringify([
    p.format,
    s.seconds,
    s.kind,
    s.scene,
    s.desc,
    s.camera,
    s.frame,
    s.continuity,
    !!s.excludeCast,
    p.roles.filter((r) => cast.has(r.id)).map((r) => r.name),
    setup?.blockingBeat,
    setup?.initiator,
    setup?.recipient,
    setup?.blocking,
    setup?.props,
    setup?.propContinuity,
    setup?.cameraGuide,
    setup?.lens,
    setup?.angle,
    setup?.composition,
  ]);
}

export function colabOneDramaActorSlots(
  s: ColabOneDramaShot,
  p: ColabOneDramaPlan,
) {
  return s.excludeCast
    ? []
    : colabOneDramaBeatCast(s, p.roles).map(
        (role) => p.roles.indexOf(role) + 1,
      );
}

// A change to the rig changes the actual motion pixels even if the script
// stays the same. Keep old clips for comparison but never approve them as a
// render of the new hands. Sets without performers have no rig to invalidate.
function stageKey(
  s: ColabOneDramaShot,
  p: ColabOneDramaPlan,
  version: "current" | "palette" | "mono",
) {
  const v = s.stage?.layout;
  const slots = version === "mono" ? [] : [colabOneDramaActorSlots(s, p)];
  const rig = version === "current" && v?.count ? ["hands-v1"] : [];
  if (v?.script !== undefined)
    return JSON.stringify([
      colabOneDramaMotionSource(s, p),
      "script-v1",
      v.count,
      v.seconds,
      v.portrait,
      v.start,
      v.end,
      v.script,
      ...rig,
      ...slots,
    ]);
  return JSON.stringify([
    colabOneDramaMotionSource(s, p),
    v && [
      v.count,
      v.seconds,
      v.portrait,
      v.lead,
      v.partner,
      v.action,
      v.side,
      v.camera,
      v.framing,
      v.setting,
      v.prop,
      v.gap,
      v.travel,
      v.move,
      v.start,
      v.end,
    ],
    ...rig,
    ...slots,
  ]);
}

export function colabOneDramaStageKey(
  s: ColabOneDramaShot,
  p: ColabOneDramaPlan,
) {
  return stageKey(s, p, "current");
}

export function colabOneDramaStageReady(
  s: ColabOneDramaShot,
  p: ColabOneDramaPlan,
) {
  return (
    !!s.motion?.generated &&
    !!s.stage &&
    s.stage.source === colabOneDramaMotionSource(s, p) &&
    (s.motion.source === colabOneDramaStageKey(s, p) ||
      (!s.stage.layout.count && s.motion.source === stageKey(s, p, "mono")))
  );
}
// Navigate in shot order and wrap once. Stale scripts must be regenerated,
// and neither skipped nor externally supplied videos belong to this queue.
export function colabOneNextDramaRehearsal(
  current: ColabOneDramaShot,
  plan: ColabOneDramaPlan,
) {
  const shots = plan.shots;
  const index = shots.indexOf(current);
  if (index < 0) return;
  for (let offset = 1; offset < shots.length; offset++) {
    const next = (index + offset) % shots.length;
    const s = shots[next];
    if (
      !s.locked &&
      s.stage?.use &&
      colabOneDramaStageReady(s, plan) &&
      colabOneDramaMotionIssue(s, plan)
    )
      return next;
  }
}

export function colabOneDramaMotionIssue(
  s: ColabOneDramaShot,
  p: ColabOneDramaPlan,
) {
  const anchors =
    s.motion?.composition && s.motion.composition !== (s.image || p.boards?.shots[s.id]?.image)
      ? "预演依据的构图已更换，请核对位置、道具和遮挡后重新确认白模。"
      : s.motion?.anchors === colabOneDramaMotionAnchors(s)
      ? ""
      : "首尾帧或接拍设置已更换，请核对手势和持物位置后重新确认白模。";
  if (s.stage?.use || (s.motion?.generated && s.motion.enabled)) {
    if (!s.stage?.use || !colabOneDramaStageReady(s, p)) {
      if (
        s.stage?.use &&
        s.stage.layout.count &&
        s.motion?.generated &&
        s.stage.source === colabOneDramaMotionSource(s, p) &&
        (s.motion.source === stageKey(s, p, "palette") ||
          s.motion.source === stageKey(s, p, "mono"))
      )
        return "旧版白模未分指，请按调度重新生成并检查手部，或跳过本镜预演。";
      return "分镜或调度已变更，请重新生成白模或跳过本镜预演。";
    }
    if (!s.motion?.enabled) return "请先预览并确认本镜白模，或选择跳过。";
    return anchors;
  }
  if (!s.motion?.enabled) return "";
  if (s.kind === "card" || s.seconds < 2 || s.seconds > 14)
    return "运动参考仅用于 2 至 14 秒的非字幕镜头。";
  if (s.motion.source !== colabOneDramaMotionSource(s, p))
    return "镜头已变更，请重新确认白模或关闭运动参考。";
  return anchors;
}

export function colabOneDramaMotionData(url: unknown): url is string {
  return (
    typeof url === "string" &&
    url.length <= 16 * 1024 * 1024 + 32 &&
    /^data:video\/(?:mp4|webm);base64,[A-Za-z0-9+/]+={0,2}$/.test(url)
  );
}

// The interval is an editorial target. Observed action still has to be verified.
const windows: Record<string, ColabOneDramaBeatRange> = {
  道具交接: [47, 58],
  撞击脱身: [32, 45],
  踢击解围: [33, 46],
  接人保护: [43, 56],
  视线反应: [25, 36],
  拔出道具: [38, 57],
  放下道具: [53, 63],
};

// A reviewed rehearsal can supply a prop beat even when the prose alone
// did not match a pattern. Keep the original script and direction intact.
export function colabOneDramaMotionBeat(shot: ColabOneDramaShot) {
  if (shot.motion?.generated && shot.stage?.use) {
    const action = shot.stage.layout.action;
    const beat = shot.stage.notes?.beat;
    if (beat && /递交|交接|接稳|共托|合托|递物/.test(beat))
      return colabOneDramaBeats.find((b) => b.name === "道具交接");
    const name =
      action === "handoff"
        ? "道具交接"
        : action === "draw"
          ? "拔出道具"
          : action === "place"
            ? "放下道具"
            : "";
    if (name) return colabOneDramaBeats.find((b) => b.name === name);
  }
  return colabOneDramaBeatFor(shot);
}

export function colabOneDramaBeatRange(
  shot: ColabOneDramaShot,
): ColabOneDramaBeatRange | undefined {
  if (shot.beatRange) return shot.beatRange;
  if (shot.motion?.generated && shot.stage?.use) {
    const { start, end } = shot.stage.layout;
    return [start, end];
  }
  const name = colabOneDramaBeatFor(shot)?.name;
  if (name) return windows[name];
  if (shot.motion) return [40, 60] as ColabOneDramaBeatRange;
}

export function colabOneDramaMotionFrames(seconds: number) {
  const frames = seconds * 24;
  return frames + ((5 - (frames % 17) + 17) % 17);
}

// The inspection slider and the uploaded motion sheets must seek to the
// same source times, including the held last frame on H3's sampling grid.
export function colabOneDramaReferenceTime(
  duration: number,
  count: number,
  index: number,
) {
  return (
    (Math.max(0, duration - 1 / 24) * Math.min(count - 1, Math.max(0, index))) /
    Math.max(1, count - 1)
  );
}

export function colabOneDramaBeatTimes(
  seconds: number,
  range: ColabOneDramaBeatRange,
) {
  const [a, b] = range.map((t) => (seconds * t) / 100);
  const lead = Math.min(seconds * 0.046, a * 0.25);
  const tail = Math.min(seconds * 0.06, (seconds - b) * 0.25);
  return [
    Math.min(0.03, a * 0.12),
    a * 0.25,
    a * 0.6,
    a - lead,
    a + (b - a) * 0.18,
    b - (b - a) * 0.27,
    b + tail,
    b + (seconds - b) * 0.55,
    seconds - Math.min(0.06, (seconds - b) * 0.15),
  ].map((t) => Number(t.toFixed(2)));
}
