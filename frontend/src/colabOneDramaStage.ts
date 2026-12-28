import type { ColabOnePrevisPlan } from "./colabOneBridge";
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
  return colabOneDramaBeatCast(s, p.roles);
}
export function colabOneStageEligible(s: Shot, p: Plan) {
  if (
    s.locked ||
    s.excludeCast ||
    s.kind === "card" ||
    s.kind === "cutaway" ||
    s.seconds < 2 ||
    s.seconds > 14 ||
    !s.desc.trim()
  )
    return false;
  const count = colabOneStageActors(s, p).length;
  return count > 0 && count <= 4;
}
function valid(v: Record<string, unknown>) {
  if (
    !within(v.count, 1, 4) ||
    typeof v.portrait !== "boolean" ||
    !within(v.seconds, 2, 14) ||
    !within(v.lead, 1, v.count) ||
    (v.count === 1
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
  return Object.fromEntries(fields.map((k) => [k, v[k]])) as unknown as Layout;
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
  return {
    source: v.source,
    method: v.method,
    reason: v.reason,
    use: v.use,
    layout: readLayout(v.layout),
  };
}

export function colabOneStageDefault(s: Shot, p: Plan): ColabOneDramaStage {
  const roles = colabOneStageActors(s, p);
  const count = roles.length;
  const lead = Math.max(
    1,
    roles.findIndex((r) => r.name === s.setup?.initiator) + 1,
  );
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
  if (!/不要|没有|并未|不许|未能|假装/.test(text)) {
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
    !["hold", "turn"].includes(action) ||
    ["arc", "track", "pan"].includes(camera);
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
    reason: use
      ? "预演人物调度、动作节拍和镜头轨迹。"
      : "当前镜头可直接拍摄，无需额外走位参考。",
    method: "local",
    layout,
    source: colabOneDramaMotionSource(s, p),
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
    actors: colabOneStageActors(s, p).map(({ name, intro }, i) => ({
      number: i + 1,
      name,
      appearance: intro.slice(0, 320),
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

export type ColabOneStageHost = {
  plan: Plan;
  signal: AbortSignal;
  request?: (input: unknown) => Promise<unknown>;
  render: (layout: Layout, signal: AbortSignal) => Promise<string>;
  attach: (data: string) => string;
  checkpoint: () => void;
  status: (text: string) => void;
};

// One pending proposal per shot. A completed movie is always initially unapproved.
export async function colabOneStageShots(
  host: ColabOneStageHost,
  mode: "auto" | "decide" | "render" = "auto",
  only?: number,
) {
  const { plan, signal } = host;
  let generated = 0,
    skipped = 0;
  for (const [i, s] of plan.shots.entries()) {
    signal.throwIfAborted();
    if (only !== undefined && only !== i) continue;
    if (
      !colabOneStageEligible(s, plan) ||
      (s.motion && !s.motion.generated && mode === "auto")
    ) {
      skipped++;
      continue;
    }
    const source = colabOneDramaMotionSource(s, plan);
    const current = () => {
      signal.throwIfAborted();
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
      (!s.stage.use ||
        (s.motion?.generated &&
          s.motion.source === colabOneDramaStageKey(s, plan)))
    ) {
      if (!s.stage.use) skipped++;
      continue;
    }
    if (!same || mode === "decide") {
      let proposal = colabOneStageDefault(s, plan);
      if (host.request && mode !== "render") {
        host.status("导演正在判断第 " + (i + 1) + " 镜是否需要白模");
        const answer = await host.request(
          colabOneStageInput(s, plan, proposal),
        );
        current();
        proposal = colabOneStageDecision(proposal, answer);
      }
      host.checkpoint();
      s.stage = proposal;
      if (s.motion?.generated) s.motion.enabled = false;
    }
    const stage = s.stage!;
    if (mode === "render" && !stage.use) {
      host.checkpoint();
      stage.use = true;
    }
    if (!stage.use) {
      skipped++;
      continue;
    }
    const layout = readLayout(stage.layout);
    const key = colabOneDramaStageKey(s, plan);
    host.status(
      "Blender 正在预演第 " +
        (i + 1) +
        " 镜 · " +
        colabOneStageOptions.action[
          layout.action as keyof typeof colabOneStageOptions.action
        ],
    );
    const data = await host.render(layout, signal);
    current();
    if (!s.stage?.use || key !== colabOneDramaStageKey(s, plan))
      throw new Error("调度已变化，已丢弃旧白模。");
    host.checkpoint();
    s.motion = {
      key: host.attach(data),
      label: "导演预演 · Blender",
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
