import type { ColabOnePrevisPlan } from "./colabOneBridge";
import { colabOneDramaBoardTasks } from "./colabOneDramaBoards";
import { colabOneDramaVoiceOnly } from "./colabOneDramaSpeech";
import type {
  ColabOneDramaPlan,
  ColabOneDramaShot,
} from "./colabOneShortDrama";
import {
  colabOneDramaBeatCast,
  colabOneDramaBeatFor,
} from "./colabOneDramaBeats";
import {
  colabOneDramaMotionSource,
  colabOneDramaBeatRange,
  colabOneDramaMotionIssue,
  colabOneDramaStageKey,
  colabOneDramaStageReady,
  colabOneDramaActorSlots,
} from "./colabOneDramaMotion";

export const colabOneStageOptions = {
  action: {
    handoff: "道具交接",
    embrace: "拥抱",
    protect: "接人保护",
    impact: "撞击后退",
    kick: "踢击退开",
    walk: "同向走位",
    cross: "交错走位",
    dodge: "伏低闪避",
    place: "放到桌上",
    draw: "取出道具",
    turn: "转头",
    hold: "站定",
  },
  side: { left: "画面左侧", right: "画面右侧" },
  camera: {
    static: "固定",
    push: "推近",
    pull: "拉远",
    track: "跟随",
    arc: "环绕",
    pan: "摇摄",
  },
  framing: { wide: "远景", full: "全景", medium: "中景", close: "特写" },
  setting: { hall: "大厅", room: "室内", street: "街道", studio: "空场" },
  prop: {
    box: "礼盒",
    parcel: "包裹",
    cup: "杯子",
    envelope: "信封",
    phone: "手机",
  },
} as const;
export const colabOneStagePair = [
  "handoff",
  "protect",
  "embrace",
  "kick",
  "impact",
];
export type ColabOneDramaStage = {
  source: string;
  method: "ai" | "local";
  reason: string;
  use: boolean;
  layout: ColabOnePrevisPlan;
  notes?: { movement: string; camera: string; beat: string };
};
export type ColabOneStageMode =
  | "auto"
  | "render"
  | "decide"
  | "preset"
  | {
      revision: string;
      guided?: boolean;
    };
type Shot = ColabOneDramaShot;
type Plan = ColabOneDramaPlan;
type Layout = ColabOnePrevisPlan;
type Option = keyof typeof colabOneStageOptions;
const options = Object.keys(colabOneStageOptions) as Option[];
const within = (v: unknown, min: number, max: number): v is number =>
  typeof v === "number" && Number.isInteger(v) && v >= min && v <= max;
const record = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);

export function colabOneStageActors(s: Shot, p: Plan) {
  return s.excludeCast ? [] : colabOneDramaBeatCast(s, p.roles);
}
export function colabOneStageEligible(s: Shot, p: Plan) {
  if (
    s.locked ||
    s.kind === "card" ||
    s.seconds < 2 ||
    s.seconds > 14 ||
    !s.desc.trim()
  )
    return false;
  const count = colabOneStageActors(s, p).length;
  if (s.excludeCast || s.kind === "cutaway" || colabOneDramaVoiceOnly(s))
    return count === 0;
  return count > 0 && count <= 4;
}
function valid(v: Record<string, unknown>) {
  if (
    !within(v.count, 0, 4) ||
    typeof v.portrait !== "boolean" ||
    !within(v.seconds, 2, 14) ||
    (v.count === 0 ? v.lead !== 0 : !within(v.lead, 1, v.count)) ||
    (v.count < 2
      ? v.partner !== 0
      : !within(v.partner, 1, v.count) || v.lead === v.partner)
  )
    return false;
  return (
    options.every(
      (k) =>
        typeof v[k] === "string" &&
        Object.hasOwn(colabOneStageOptions[k], v[k]),
    ) &&
    !(v.count < 2 && colabOneStagePair.includes(String(v.action))) &&
    within(v.gap, 85, v.action === "handoff" ? 125 : 220) &&
    within(v.travel, 0, 250) &&
    within(v.move, 0, 100) &&
    within(v.start, 10, 86) &&
    within(v.end, v.start + 4, 90)
  );
}
const fields = [
  "count",
  "seconds",
  "portrait",
  "lead",
  "partner",
  ...options,
  "gap",
  "travel",
  "move",
  "start",
  "end",
] as const;
function readLayout(v: unknown): Layout {
  if (!record(v) || !valid(v))
    throw new Error("白模调度超出范围，请重新编排。");
  const layout = Object.fromEntries(
    fields.map((k) => [k, v[k]]),
  ) as unknown as Layout;
  if (v.script !== undefined) {
    if (
      typeof v.script !== "string" ||
      !v.script.trim() ||
      v.script.includes("\0") ||
      new TextEncoder().encode(v.script).length > 16000 ||
      v.script.split("\n").length > 256
    )
      throw new Error("白模脚本为空或超过 16 KB、256 行的限制。");
    layout.script = v.script;
  }
  return layout;
}
export function colabOneStageRead(v: unknown): ColabOneDramaStage {
  if (
    !record(v) ||
    typeof v.source !== "string" ||
    v.source.length > 64000 ||
    typeof v.reason !== "string" ||
    v.reason.length > 180 ||
    typeof v.use !== "boolean" ||
    (v.method !== "ai" && v.method !== "local")
  )
    throw new Error("白模调度记录无效。");
  const layout = readLayout(v.layout);
  return {
    source: v.source,
    method: v.method,
    reason: v.reason,
    use: v.use,
    layout,
    ...(layout.script && { notes: readNotes(v.notes) }),
  };
}

export function colabOneStageDefault(s: Shot, p: Plan): ColabOneDramaStage {
  const roles = colabOneStageActors(s, p);
  const count = roles.length;
  const lead = count
    ? Math.max(1, roles.findIndex((r) => r.name === s.setup?.initiator) + 1)
    : 0;
  const other = roles.findIndex((r) => r.name === s.setup?.recipient) + 1;
  const partner =
    count < 2 ? 0 : other && other !== lead ? other : lead === 1 ? 2 : 1;
  const text = [
    s.desc,
    s.setup?.blocking,
    s.setup?.propContinuity,
    s.setup?.props,
  ]
    .join(" ")
    .replace(/“[^”]*”|「[^」]*」|"[^"]*"/g, "");
  const beat = colabOneDramaBeatFor(s)?.name;
  let action: keyof typeof colabOneStageOptions.action = "hold";
  if (count && !/不要|没有|并未|不许|未能|假装/.test(text)) {
    if (
      count > 1 &&
      (beat === "道具交接" ||
        /递给|递出|递到|递上|递过|交给|接过|\bhandoff\b|hands? over/i.test(
          text,
        ))
    )
      action = "handoff";
    else if (count > 1 && (beat === "接人保护" || /护住|拉到身后/.test(text)))
      action = "protect";
    else if (count > 1 && /拥抱|抱住|相拥/.test(text)) action = "embrace";
    else if (count > 1 && (beat === "踢击解围" || /踢中|踢向/.test(text)))
      action = "kick";
    else if (count > 1 && (beat === "撞击脱身" || /撞上|撞向/.test(text)))
      action = "impact";
    else if (beat === "放下道具" || /放到桌|放在桌/.test(text))
      action = "place";
    else if (beat === "拔出道具" || /掏出|抽出/.test(text)) action = "draw";
    else if (beat === "紧急避险" || /蹲下|闪避/.test(text)) action = "dodge";
    else if (/交错|擦肩|穿过|横穿/.test(text)) action = "cross";
    else if (/走向|走过|追逐|跑向|跟随|走入|并肩走|前行/.test(text))
      action = "walk";
    else if (/转头|回头/.test(text)) action = "turn";
  }
  const cameraText = s.camera + " " + (s.setup?.cameraGuide || "");
  const camera = /环绕|绕行|弧线/.test(cameraText)
    ? "arc"
    : /跟随|跟拍|跟移/.test(cameraText)
      ? "track"
      : /摇摄|横摇/.test(cameraText)
        ? "pan"
        : /拉远|后退|拉开/.test(cameraText)
          ? "pull"
          : /推近|推进|前推/.test(cameraText)
            ? "push"
            : "static";
  const use =
    count > 0 &&
    (!["hold", "turn"].includes(action) ||
      ["arc", "track", "pan"].includes(camera));
  const [start, end] =
    s.beatRange ??
    colabOneDramaBeatRange(s) ??
    (action === "handoff" ? [47, 58] : [40, 60]);
  const intro = roles[lead - 1]?.intro || "";
  const layout = readLayout({
    count,
    seconds: s.seconds,
    portrait: p.format === "9:16",
    lead,
    partner,
    action,
    side: /右侧|右边|画面右/.test(intro) ? "right" : "left",
    camera,
    framing: /远景/.test(s.frame)
      ? "wide"
      : /全景|全身/.test(s.frame)
        ? "full"
        : /特写/.test(s.frame)
          ? "close"
          : "medium",
    setting: /车站|大厅|候车|站台|机场|走廊/.test(s.scene)
      ? "hall"
      : /街|巷|外景|路口/.test(s.scene)
        ? "street"
        : /内景|室内|房/.test(s.scene)
          ? "room"
          : "studio",
    prop: /礼盒|礼物/.test(text)
      ? "box"
      : /信封|文件|纸条/.test(text)
        ? "envelope"
        : /杯/.test(text)
          ? "cup"
          : /手机/.test(text)
            ? "phone"
            : "parcel",
    gap: action === "handoff" ? 116 : 120,
    travel: action === "walk" || action === "cross" ? 120 : 0,
    move: camera === "static" ? 0 : 36,
    start,
    end,
  });
  return {
    use,
    reason: !count
      ? "空镜可用导演脚本预演场景、道具和机位。"
      : use
        ? "预演人物调度、动作节拍和镜头轨迹。"
        : "当前镜头可直接拍摄，无需额外走位参考。",
    method: "local",
    layout,
    source: colabOneDramaMotionSource(s, p),
  };
}

// A same-scene cut can change the angle without resetting the ownership
// of a prop. Send only the immediately preceding action, never photo data.
function precedingAction(s: Shot, p: Plan) {
  const prev = p.shots[p.shots.indexOf(s) - 1];
  if (!prev || prev.kind === "card" || !s.scene.trim() || prev.scene.trim() !== s.scene.trim()) return;
  return {
    description: prev.desc.slice(0, 800),
    blocking: prev.setup?.blocking,
    propContinuity: prev.setup?.propContinuity,
    endState: prev.continuity?.slice(0, 400),
    movement: prev.stage?.use && colabOneDramaStageReady(prev, p) ? prev.stage.notes?.movement : undefined,
  };
}

// Keep the writer's request text-only. Never pass the project, photo URLs or paths.
export function colabOneStageInput(
  s: Shot,
  p: Plan,
  base = colabOneStageDefault(s, p),
) {
  return {
    scene: s.scene,
    description: s.desc,
    continuity: s.continuity,
    opening: s.continueFrom ? "previousFrame" : s.firstFrame ? "keyframe" : "free",
    endKeyframe: !!s.lastFrame,
    previousShot: precedingAction(s, p),
    camera: s.camera,
    framing: s.frame,
    format: p.format,
    seconds: s.seconds,
    blocking: s.setup?.blocking,
    beat: s.setup?.blockingBeat,
    props: s.setup?.props,
    propContinuity: s.setup?.propContinuity,
    initiator: s.setup?.initiator,
    recipient: s.setup?.recipient,
    actors: colabOneStageActors(s, p).map((role, i) => ({
      number: i + 1,
      slot: p.roles.indexOf(role) + 1,
      name: role.name,
      appearance: role.intro.slice(0, 320),
    })),
    defaults: base.layout,
  };
}

export function colabOneStageDecision(
  base: ColabOneDramaStage,
  answer: unknown,
) {
  if (
    !record(answer) ||
    typeof answer.needed !== "boolean" ||
    typeof answer.reason !== "string" ||
    !answer.reason.trim() ||
    (answer.needed && !record(answer.layout))
  )
    throw new Error("导演没有返回有效的白模编排。");
  const { count, seconds, portrait } = base.layout;
  const values = record(answer.layout) ? answer.layout : {};
  return {
    ...base,
    method: "ai" as const,
    use: answer.needed,
    reason: answer.reason.trim().slice(0, 180),
    layout: answer.needed
      ? readLayout({ ...base.layout, ...values, count, seconds, portrait })
      : base.layout,
  };
}

function readNotes(v: unknown) {
  if (
    !record(v) ||
    typeof v.movement !== "string" ||
    !v.movement.trim() ||
    typeof v.camera !== "string" ||
    !v.camera.trim() ||
    typeof v.beat !== "string"
  )
    throw new Error("导演未返回有效的动作和摄影说明。");
  return {
    movement: v.movement.trim().slice(0, 800),
    camera: v.camera.trim().slice(0, 420),
    beat: v.beat.trim().slice(0, 80),
  };
}

export function colabOneStageScriptInput(
  s: Shot,
  p: Plan,
  edit?: { revision: string },
  diagnostic?: string,
) {
  const { defaults: _defaults, ...storyboard } = colabOneStageInput(s, p);
  if (!edit) return storyboard;
  const previous =
    s.stage?.source === colabOneDramaMotionSource(s, p)
      ? s.stage.layout.script
      : undefined;
  return {
    ...storyboard,
    force: true,
    previous,
    revision: edit.revision.trim().slice(0, 800),
    diagnostic,
  };
}

export function colabOneStageScript(
  base: ColabOneDramaStage,
  answer: unknown,
  force = false,
): ColabOneDramaStage {
  if (
    !record(answer) ||
    typeof answer.needed !== "boolean" ||
    typeof answer.reason !== "string" ||
    !answer.reason.trim()
  )
    throw new Error("导演未返回白模判断，请重新生成。");
  const result: ColabOneDramaStage = {
    ...base,
    method: "ai",
    use: answer.needed,
    reason: answer.reason.trim().slice(0, 180),
  };
  if (!answer.needed && !force) return result;
  if (!answer.needed) throw new Error("导演未按要求生成白模，请补充调度要求。");
  const script =
    Array.isArray(answer.script) &&
    answer.script.every((line) => typeof line === "string")
      ? answer.script.join("\n")
      : answer.script;
  if (typeof script !== "string")
    throw new Error("导演未返回逐帧脚本，请重新生成。");
  result.notes = readNotes(answer);
  // Legacy fields remain available for the preset editor. Script execution
  // only consumes cast size, timing, format and the per-shot source.
  result.layout = readLayout({
    ...base.layout,
    script,
    start: answer.start,
    end: answer.end,
  });
  return result;
}

type ColabOneStagePictures = { first?: string; last?: string; composition?: string };

// Use the actual boundaries first. A composition can guide placement but
// never impersonates the previous take's (as yet unknown) last frame.
export function colabOneStagePictures(s: Shot, p: Plan): ColabOneStagePictures {
  if (s.firstFrame || s.lastFrame)
    return { ...(s.firstFrame && {first:s.firstFrame}), ...(s.lastFrame && {last:s.lastFrame}) };
  if (s.image) return { composition: s.image };
  const board = p.boards?.shots[s.id];
  if (board && board.approved === board.image && colabOneDramaBoardTasks(p).some(t =>
    t.kind === "composition" && t.shotId === s.id && t.status === "approved"))
    return {composition: board.image};
  return {};
}

export type ColabOneStageHost = {
  plan: Plan;
  signal: AbortSignal;
  write?: (input: unknown, pictures?: ColabOneStagePictures) => Promise<unknown>;
  render: (layout: Layout, signal: AbortSignal) => Promise<string>;
  attach: (data: string) => string;
  checkpoint: () => void;
  status: (text: string) => void;
};

// One pending proposal per shot. A completed movie is always initially unapproved.
export async function colabOneStageShots(
  host: ColabOneStageHost,
  mode: ColabOneStageMode = "auto",
  only?: number,
) {
  const { plan, signal } = host;
  const guided = typeof mode === "object" && mode.guided;
  if (guided && only === undefined)
    throw new Error("看图预演请逐镜确认要发送的图片。");
  let generated = 0,
    skipped = 0;
  for (const [i, s] of plan.shots.entries()) {
    signal.throwIfAborted();
    if (only !== undefined && only !== i) continue;
    if (!colabOneStageEligible(s, plan) || (s.motion && !s.motion.generated)) {
      skipped++;
      continue;
    }
    const source = colabOneDramaMotionSource(s, plan);
    const pictures = guided ? colabOneStagePictures(s, plan) : undefined;
    if (pictures && !Object.keys(pictures).length)
      throw new Error("请先确认本镜构图，或指定首尾帧。");
    const frameVersion = () => JSON.stringify([s.firstFrame,s.lastFrame,s.continueFrom,s.image,
      pictures?.composition && !s.image ? plan.boards?.shots[s.id] : null]);
    const version = pictures && frameVersion();
    const current = () => {
      signal.throwIfAborted();
      if (pictures && version !== frameVersion())
        throw new Error("参考图已变化，请核对后重新预演。");
      if (
        plan.shots[i] !== s ||
        s.locked ||
        source !== colabOneDramaMotionSource(s, plan)
      )
        throw new Error("分镜已变化，已停止预演。");
    };
    const same = s.stage?.source === source;
    if (
      mode === "auto" &&
      same &&
      s.stage &&
      (!s.stage.use || colabOneDramaStageReady(s, plan))
    ) {
      if (!s.stage.use) skipped++;
      continue;
    }
    const edit = typeof mode === "object" ? mode : undefined;
    const install = (proposal: ColabOneDramaStage) => {
      host.checkpoint();
      s.stage = proposal;
      if (s.motion?.generated) s.motion.enabled = false;
    };
    const write = async (diagnostic?: string) => {
      current();
      const key = colabOneDramaStageKey(s, plan);
      const options = diagnostic ? (edit ?? { revision: "" }) : edit;
      host.status(
        (diagnostic ? "导演正在修正第 " : "导演正在为第 ") +
          (i + 1) +
          " 镜编写白模脚本",
      );
      const input = colabOneStageScriptInput(s, plan, options, diagnostic);
      const answer = pictures ? await host.write!(input, pictures) : await host.write!(input);
      current();
      if (pictures && record(answer) && typeof answer.conflict === "string" && answer.conflict.trim())
        throw new Error("请核对预演参考图。"+answer.conflict.trim().slice(0, 200));
      if (key !== colabOneDramaStageKey(s, plan))
        throw new Error("调度已变化，已停止编写。");
      const proposal = colabOneStageScript(
        colabOneStageDefault(s, plan),
        answer,
        !!options,
      );
      install(proposal);
    };
    const compose = !same || mode === "decide" || mode === "preset" || !!edit;
    const writing =
      compose && host.write && mode !== "preset" && mode !== "render";
    // Empty sets have no performer to bind to a local pose preset.
    if (
      !colabOneStageActors(s, plan).length &&
      !writing &&
      (compose || s.stage?.layout.script === undefined)
    ) {
      skipped++;
      continue;
    }
    if (edit && !host.write) throw new Error("请先配置片场的文字服务。");
    if (writing) await write();
    else if (compose) install(colabOneStageDefault(s, plan));
    if ((mode === "render" || mode === "preset") && !s.stage!.use) {
      host.checkpoint();
      s.stage!.use = true;
    }
    if (!s.stage!.use) {
      skipped++;
      continue;
    }
    let layout = readLayout(s.stage!.layout);
    let key = colabOneDramaStageKey(s, plan);
    const render = () => {
      const label = layout.script
        ? "逐镜脚本"
        : colabOneStageOptions.action[
            layout.action as keyof typeof colabOneStageOptions.action
          ];
      host.status("Blender 正在预演第 " + (i + 1) + " 镜 · " + label);
      // Resolve identity from the project, never from generated or imported code.
      const actorSlots = colabOneDramaActorSlots(s, plan);
      return host.render({ ...layout, actorSlots }, signal);
    };
    let data: string;
    try {
      data = await render();
    } catch (e) {
      current();
      // One correction for fresh scripts rejected during validation or posing.
      const diagnostic = String(e).match(
        /(?:白模脚本校验失败，行号 [0-9]+ |白模(?:手部穿模|接触落空)，第 [0-9]+ 帧)[^\n]{1,120}/,
      )?.[0];
      if (
        !writing ||
        !diagnostic ||
        !s.stage?.use ||
        key !== colabOneDramaStageKey(s, plan)
      )
        throw e;
      await write(diagnostic);
      key = colabOneDramaStageKey(s, plan);
      layout = readLayout(s.stage!.layout);
      data = await render();
    }
    current();
    if (!s.stage?.use || key !== colabOneDramaStageKey(s, plan))
      throw new Error("调度已变化，已丢弃旧白模。");
    host.checkpoint();
    s.motion = {
      key: host.attach(data),
      label: pictures ? "看图预演 · Blender" : layout.script ? "逐镜脚本 · Blender" : "导演预演 · Blender",
      ...(pictures?.composition && {composition: pictures.composition}),
      enabled: false,
      generated: true,
      source: key,
    };
    s.beatRange = [layout.start, layout.end];
    generated++;
  }
  const pending = plan.shots.flatMap((s, i) =>
    s.stage?.use && colabOneDramaMotionIssue(s, plan) ? [i] : [],
  );
  return { generated, skipped, pending };
}
