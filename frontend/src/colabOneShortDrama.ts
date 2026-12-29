import {
  colabOneDramaMotionIssue,
  colabOneDramaActorSlots,
  colabOneDramaStageKey,
  type ColabOneDramaMotion,
  type ColabOneDramaBeatRange,
} from "./colabOneDramaMotion";
import {
  colabOneDramaBoardImages,
  colabOneDramaBoardIssue,
  colabOneDramaBoardUsage,
  type ColabOneDramaBoards,
} from "./colabOneDramaBoards";
import {
  colabOneDramaLineLanguage,
  colabOneDramaReadings,
  type ColabOneDramaReading,
} from "./colabOneDramaReadings";
import { colabOneDramaSubtitleText } from "./colabOneDramaSubtitleText";
import { colabOneDramaScore } from "./colabOneDramaScore";
import {
  colabOneDramaCast,
  colabOneDramaIsDialogue,
  colabOneDramaLineDelivery,
  colabOneDramaSetDelivery,
  type ColabOneDramaLineDelivery,
} from "./colabOneDramaSpeech";
export { colabOneDramaCast } from "./colabOneDramaSpeech";
import {
  colabOneDramaMusic,
  type ColabOneDramaMusic,
  type ColabOneDramaMusicCue,
} from "./colabOneDramaMusic";
import { colabOneDramaViewHint } from "./colabOneDramaViews";
import { colabOneDramaRefSelection } from "./colabOneDramaRefCoverage";
export type { ColabOneDramaRefCoverage } from "./colabOneDramaRefCoverage";
import {
  colabOneDramaActionNotes,
  colabOneDramaLineCue,
  colabOneDramaLineCues,
  colabOneDramaPaces,
} from "./colabOneDramaAction";
import {
  colabOneDramaBeatCast,
  colabOneDramaBeatExtras,
  colabOneDramaBeatFor,
  colabOneDramaBeatSources,
} from "./colabOneDramaBeats";
export type ColabOneDramaRole = {
  id: string;
  name: string;
  intro: string;
  personality: string;
  photos: string[];
  photoLabels?: Record<string, string>;
};
const setupDescription = {
  angle: "机位角度",
  composition: "构图",
  lens: "焦距",
  focus: "焦点控制",
  lighting: "光线",
  blocking: "人物调度",
  props: "服化道",
} as const;
export const colabOneDramaSetupFields = {
  ...setupDescription,
  pace: "动作节奏",
  lineCue: "起声时机",
  cameraGuide: "摄影补充",
  propContinuity: "道具接戏",
  retakeIssues: "补拍要求",
  blockingBeat: "动作分拍",
  initiator: "动作发起者",
  recipient: "动作承受者",
} as const;
export type ColabOneDramaSetup = Partial<
  Record<keyof typeof colabOneDramaSetupFields, string>
>;
export function colabOneDramaSetupText(setup?: ColabOneDramaSetup) {
  if (!setup) return "";
  // Timing and continuity overrides are compiled separately at submission.
  // Changing a take note must not invalidate an existing English translation.
  return (Object.keys(setupDescription) as (keyof typeof setupDescription)[])
    .filter((k) => setup[k]?.trim())
    .map((k) => setupDescription[k] + "：" + setup[k]!.trim())
    .join("，");
}
export type ColabOneDramaLine = {
  id: string;
  who: string;
  delivery?: ColabOneDramaLineDelivery;
  readings?: ColabOneDramaReading[];
  text: string;
  mood: string;
  keep: boolean;
};
export type ColabOneDramaKind = "shot" | "reaction" | "card" | "cutaway";
export interface ColabOneDramaShot {
  id: string;
  title: string;
  kind: ColabOneDramaKind;
  desc: string;
  cast: string[];
  seconds: number;
  lines: ColabOneDramaLine[];
  frame: string;
  camera: string;
  scene: string;
  continuity: string;
  sound: string;
  music?: ColabOneDramaMusic;
  image: string;
  firstFrame?: string;
  continueFrom?: string;
  lastFrame?: string;
  motion?: ColabOneDramaMotion;
  stage?: import("./colabOneDramaStage").ColabOneDramaStage;
  beatRange?: ColabOneDramaBeatRange;
  excludeCast?: boolean;
  priority: Record<string, string>;
  views?: Record<string, string[]>;
  // Missing on older takes. Their automatic selections are part of the H3 cache key.
  autoPortraits?: true;
  setup?: ColabOneDramaSetup;
  memo?: string;
  review?: "retain" | "retake";
  locked: boolean;
  take: number;
  seed: number;
  direction?: {
    source: string;
    action: string;
    ambience: string;
    voices: string[];
  };
  split?: { left: string; right: string; duration: number };
}
export interface ColabOneDramaPlan {
  id: string;
  sourceProjectId?: string;
  boards?: ColabOneDramaBoards;
  title: string;
  story: string;
  format: "16:9" | "9:16";
  style: string;
  autoCamera?: boolean;
  scoreMode?: "auto" | "off";
  subtitles?: import("./colabOneDramaSubtitles").ColabOneDramaSubtitleConfig;
  cardStyle?: import("./colabOneDramaSubtitles").ColabOneDramaCardStyle;
  roles: ColabOneDramaRole[];
  shots: ColabOneDramaShot[];
}
export type ColabOneDramaPass = "draft" | "final" | "trial" | "audition";
// The original 768P pass keeps the portable "final" key. Delivery belongs
// to a take, never to the shot plan used for draft matching or retakes.
export type ColabOneDramaDelivery = "final" | "sr1080" | "h3_1080";
// A take records the mix actually delivered. The plan stores the director's
// preference for future renders, which can differ on older runtimes.
export type ColabOneDramaMix = {
  scoreMode?: "auto" | "off";
  scoreCues?: ColabOneDramaMusicCue[];
  reuseDraftAudio?: boolean;
  subtitleMode?: "auto" | "off";
  subtitlePreset?: string;
  subtitleBurnedIn?: boolean;
};
export type ColabOneDramaLink = ColabOneDramaMix & {
  key: "draft" | ColabOneDramaDelivery;
  output: string;
};
export type ColabOneDramaVersion = ColabOneDramaMix & {
  remixedFrom?: string;
  repackagedFrom?: string;
  task: string;
  runtimeId?: string;
  pass: ColabOneDramaPass;
  delivery?: Exclude<ColabOneDramaDelivery, "final">;
  plan: ColabOneDramaPlan;
  output?: string;
  cleanOutput?: string;
  srtOutput?: string;
  assOutput?: string;
};
export function colabOneDramaVersionKey(v: ColabOneDramaVersion) {
  return v.pass === "final" ? (v.delivery ?? "final") : v.pass;
}
export interface ColabOneDramaProject extends ColabOneDramaPlan {
  // Private to this local project, excluded from portable plans and renders.
  director?: import("./colabOneDramaDirectorRun").ColabOneDirectorSession;
  selectedTask?: string;
  pendingLinks?: {
    plan: ColabOneDramaPlan;
    ids: Partial<Record<"draft" | ColabOneDramaDelivery, string>>;
    mixes?: ColabOneDramaLink[];
  };
  step: number;
  index: number;
  versions: ColabOneDramaVersion[];
}
export const colabOneDramaPhases = [
  { id: 0, name: "选角定妆" },
  { id: 3, name: "剧本对白" },
  { id: 1, name: "分镜调度" },
  { id: 4, name: "场记单" },
  { id: 2, name: "审片交付" },
];
export interface ColabOneDramaDesk {
  current: string;
  projects: ColabOneDramaProject[];
  library: ColabOneDramaRole[];
  hiddenLibrary?: string[];
  librarySeeded?: boolean;
  text: "openai" | "volcengine" | "auto" | "manual";
  image: "openai" | "volcengine" | "auto" | "manual";
}
export const colabOneDramaKinds: Record<ColabOneDramaKind, string> = {
  cutaway: "空镜过场",
  reaction: "人物反应",
  card: "时间字幕",
  shot: "新分镜",
};
export const colabOneDramaId = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(12)), (n) =>
    n.toString(16).padStart(2, "0"),
  ).join("");
export const colabOneDramaSeed = () => Math.floor(Math.random() * 2147483647);
export function colabOneDramaProject(): ColabOneDramaProject {
  return {
    id: colabOneDramaId(),
    title: "未命名短剧",
    story: "",
    style: "跟随参考图",
    format: "9:16",
    scoreMode: "auto",
    roles: [],
    shots: [],
    step: 0,
    index: 0,
    versions: [],
  };
}
export function colabOneDramaShot(
  kind: ColabOneDramaKind = "shot",
): ColabOneDramaShot {
  return {
    id: colabOneDramaId(),
    title: colabOneDramaKinds[kind],
    kind,
    desc:
      kind === "card"
        ? "三年后"
        : kind === "reaction"
          ? "听到这句话，停顿片刻，眼神微微变化。"
          : "",
    cast: [],
    seconds: kind === "cutaway" ? 3 : kind === "shot" ? 5 : 2,
    lines: [],
    frame: kind === "reaction" ? "特写" : kind === "cutaway" ? "远景" : "中景",
    camera: "固定",
    scene: "",
    continuity: "",
    sound: "",
    image: "",
    priority: {},
    ...(kind !== "card" && { autoPortraits: true as const }),
    ...(kind !== "card" && { setup: { pace: "自动" } }),
    locked: false,
    take: 1,
    seed: colabOneDramaSeed(),
  };
}
export function colabOneDramaSnapshot(p: ColabOneDramaPlan): ColabOneDramaPlan {
  const {
    id,
    title,
    story,
    style,
    format,
    roles,
    shots,
    autoCamera,
    subtitles,
    cardStyle,
  } = p;
  return JSON.parse(
    JSON.stringify({
      id,
      sourceProjectId: p.sourceProjectId,
      boards: p.boards,
      title,
      story,
      style,
      format,
      roles,
      shots,
      autoCamera,
      scoreMode: p.scoreMode,
      ...(subtitles ? { subtitles } : {}),
      ...(cardStyle ? { cardStyle } : {}),
    }),
  );
}
export function colabOneDramaMatches(
  a: ColabOneDramaPlan,
  b: ColabOneDramaPlan,
) {
  const edit = (p: ColabOneDramaPlan) => {
    // Review-only images must not detach an existing render from its project.
    const images = colabOneDramaBoardImages(p);
    return JSON.stringify(
      [
        p.style,
        p.format,
        p.roles,
        p.shots,
        p.shots.map((s) => {
          const refs = colabOneDramaRefs(s, p.roles, images.has(s.id) ? p : undefined);
          return [images.get(s.id), refs, refHints(refs, p.roles)];
        }),
      ],
      (k, v) => {
        if (k === "delivery" && v === "dialogue") return undefined;
        if (k === "readings" && Array.isArray(v) && !v.length) return undefined;
        if (k === "motion") return v?.enabled ? v.key : undefined;
        if (
          [
            "stage",
            "beatRange",
            "locked",
            "split",
            "memo",
            "review",
            "photoLabels",
            "music",
          ].includes(k)
        )
          return undefined;
        return v;
      },
    );
  };
  return edit(a) === edit(b);
}
// H3 can speak non-English stage directions aloud. Bind the director's
// English notes to the exact editable content, never to a mutable shot ID.
function directionSource(s: ColabOneDramaShot, plan: ColabOneDramaPlan) {
  const role = (id: string) => plan.roles.find((r) => r.id === id);
  return JSON.stringify([
    plan.format,
    plan.style,
    s.kind,
    s.seconds,
    s.scene,
    s.frame,
    s.camera,
    s.continuity,
    s.desc,
    s.sound,
    !!s.excludeCast,
    !!s.firstFrame,
    ...(s.continueFrom ? [s.continueFrom] : []),
    !!s.lastFrame,
    !!s.image,
    colabOneDramaCast(s).map((id) => {
      const r = role(id);
      return [r?.name, r?.intro, r?.personality];
    }),
    // Preserve legacy dialogue-only signatures and invalidate stale lip cues
    // even if the same performer remains explicitly on camera.
    s.lines.map((l) => [
      role(l.who)?.name,
      l.mood,
      l.text,
      ...(colabOneDramaIsDialogue(l) ? [] : [l.delivery]),
      ...(l.delivery === "inner" ? [role(l.who)?.personality] : []),
    ]),
    ...(colabOneDramaSetupText(s.setup)
      ? [colabOneDramaSetupText(s.setup)]
      : []),
  ]);
}
export function colabOneDramaDirection(
  s: ColabOneDramaShot,
  plan: ColabOneDramaPlan,
  value: unknown = s.direction,
): ColabOneDramaShot["direction"] {
  if (s.kind === "card" || !value || typeof value !== "object") return;
  const v = value as Record<string, unknown>;
  const valid = (x: unknown, max: number): x is string =>
    typeof x === "string" &&
    x.length <= max &&
    /[a-z]/i.test(x) &&
    !/[^\x20-\x7e]|[<>]/.test(x);
  if (
    !valid(v.action, 3000) ||
    !valid(v.ambience, 500) ||
    !Array.isArray(v.voices) ||
    v.voices.length !== s.lines.length ||
    !v.voices.every((x) => valid(x, 100))
  )
    return;
  // A global performer number is meaningful only when that actor is part of the shot.
  const participants = colabOneDramaCast(s);
  for (const match of v.action.matchAll(/\bperformer\s+(\d+)\b/gi)) {
    const id = plan.roles[Number(match[1]) - 1]?.id;
    if (!id || !participants.includes(id)) return;
  }
  const source = directionSource(s, plan);
  if (v.source !== undefined && v.source !== source) return;
  return { source, action: v.action, ambience: v.ambience, voices: v.voices };
}
// A readability hint only. Never change a cut or its timing without an edit.
export function colabOneDramaSpeechSeconds(
  lines: Pick<ColabOneDramaLine, "text">[],
) {
  const spoken = lines.map((line) => line.text.trim()).filter(Boolean);
  if (!spoken.length) return 0;
  let seconds = 0.5;
  for (const line of spoken) {
    const words =
      line.match(/\p{Script=Latin}+(?:['’]\p{Script=Latin}+)*/gu) || [];
    const rest = line.replace(/\p{Script=Latin}+/gu, "");
    seconds +=
      words.length / 2.6 + (rest.match(/[\p{L}\p{N}]/gu)?.length || 0) / 4.2;
  }
  return Math.ceil(seconds + 0.35 * (spoken.length - 1));
}
function reservesComposition(s: ColabOneDramaShot, plan?: ColabOneDramaPlan) {
  return !!plan?.boards && colabOneDramaBoardUsage(s) === "scene_image";
}

export function colabOneDramaFrameCount(s: ColabOneDramaShot, plan?: ColabOneDramaPlan) {
  return [s.firstFrame, s.lastFrame, s.image, s.continueFrom, reservesComposition(s, plan)]
    .filter(Boolean).length;
}

// Bind to the actual predecessor ID so that inserting, moving or deleting a
// shot never transfers an old approval to a different intermediate frame.
export function colabOneDramaContinuationIssue(
  plan: ColabOneDramaPlan,
  index: number,
) {
  const sh = plan.shots[index];
  const prev = plan.shots[index - 1];
  if (!prev || (sh.continueFrom && sh.continueFrom !== prev.id))
    return "的上镜已变化，请重新选择接拍来源。";
  if (sh.firstFrame || sh.image)
    return "已有首帧或构图参考，请先移除或关闭接拍。";
  if (!sh.scene.trim() || prev.scene.trim() !== sh.scene.trim())
    return "需要同一场景才能接拍。";
  if (prev.frame !== sh.frame || (prev.setup?.angle && sh.setup?.angle && prev.setup.angle !== sh.setup.angle))
    return "的机位或景别已变化，请改用独立起幅。";
  const cast = (s: ColabOneDramaShot) =>
    s.excludeCast || s.kind === "cutaway" || s.kind === "card" ? [] : colabOneDramaCast(s).sort();
  const visible = cast(sh);
  if (!visible.length || JSON.stringify(visible) !== JSON.stringify(cast(prev)) ||
      visible.some((id) => !plan.roles.find((r) => r.id === id)?.photos.length))
    return "需要与上镜相同的出镜演员和人物参考。";
  if (colabOneDramaMinimumRefs({ ...sh, continueFrom: prev.id }, plan.roles) > 9)
    return "需要留一张参考图位置接拍上镜。";
  return "";
}

// Apply only after manual keyframes and camera choices have been restored.
// This runs for both a new script and a revision of an existing board.
export function colabOneDramaLinkShots(
  plan: ColabOneDramaPlan,
  rows: readonly unknown[],
) {
  for (const [i, shot] of plan.shots.entries()) {
    const row = rows[i] as Record<string, unknown> | undefined;
    if (
      !shot.locked &&
      !row?.unchanged &&
      row?.continue_previous === true &&
      !colabOneDramaContinuationIssue(plan, i)
    ) shot.continueFrom = plan.shots[i - 1].id;
  }
}

// The real opening only exists after H3 has shot the predecessor. For
// local blocking, walk the approved chain to its nearest planned still.
export function colabOneDramaPreviewStill(
  shots: ColabOneDramaShot[],
  shot: ColabOneDramaShot,
  progress = 0,
) {
  if (shot.lastFrame && progress >= 0.5) return shot.lastFrame;
  if (shot.firstFrame || shot.image) return shot.firstFrame || shot.image;
  if (shot.continueFrom) {
    let link = shot.continueFrom;
    for (let i = shots.findIndex((s) => s.id === shot.id) - 1; i >= 0; i--) {
      const prev = shots[i];
      if (prev.id !== link) break;
      const still = prev.lastFrame || prev.firstFrame || prev.image;
      if (still) return still;
      if (!prev.continueFrom) break;
      link = prev.continueFrom;
    }
    return;
  }
  return shot.lastFrame;
}

export function colabOneDramaFramePrompt(s: ColabOneDramaShot) {
  if (s.firstFrame && s.lastFrame)
    return "在首帧和尾帧之间自然连续地过渡，动作与光线变化连贯。";
  if (s.firstFrame) return "从首帧的构图和状态出发，让画面中的主体自然运动。";
  if (s.lastFrame) return "从合理的前一刻开始，镜头自然落到给定的尾帧。";
  return "";
}

function selectRefs(
  s: ColabOneDramaShot,
  roles: ColabOneDramaRole[],
  plan?: ColabOneDramaPlan,
) {
  const actors = (s.excludeCast || s.kind === "card" ? [] : colabOneDramaCast(s))
    .map((id) => roles.find((r) => r.id === id))
    .filter((r): r is ColabOneDramaRole => !!r);
  const composition = reservesComposition(s, plan);
  return colabOneDramaRefSelection(
    s,
    actors,
    actors.map((role) => colabOneDramaChosenViews(s, role)),
    9 - colabOneDramaFrameCount(s, plan),
    composition,
    composition ? plan?.boards?.shots[s.id]?.image : undefined,
  );
}

export function colabOneDramaRefs(
  s: ColabOneDramaShot,
  roles: ColabOneDramaRole[],
  plan?: ColabOneDramaPlan,
) {
  return selectRefs(s, roles, plan).refs;
}

export function colabOneDramaRefCoverage(
  s: ColabOneDramaShot,
  roles: ColabOneDramaRole[],
  plan?: ColabOneDramaPlan,
) {
  return selectRefs(s, roles, plan).coverage;
}

function refHints(
  refs: { name: string; photo: string }[],
  roles: ColabOneDramaRole[],
) {
  return refs.map(({ name, photo }) =>
    colabOneDramaViewHint(
      roles.find((r) => r.name === name)?.photoLabels?.[photo],
    ),
  );
}
export function colabOneDramaChosenViews(
  s: ColabOneDramaShot,
  role: ColabOneDramaRole,
) {
  return [...new Set(s.views?.[role.id] || [])].filter(
    (key) =>
      role.photos.includes(key) &&
      ![s.firstFrame, s.lastFrame, s.image].includes(key),
  );
}
export function colabOneDramaMinimumRefs(
  s: ColabOneDramaShot,
  roles: ColabOneDramaRole[],
  plan?: ColabOneDramaPlan,
) {
  const cast = s.excludeCast ? [] : colabOneDramaCast(s);
  return (
    colabOneDramaFrameCount(s, plan) +
    roles.reduce((sum, role) => {
      if (
        !cast.includes(role.id) ||
        !role.photos.some(
          (key) => ![s.firstFrame, s.lastFrame, s.image].includes(key),
        )
      )
        return sum;
      return sum + Math.max(1, colabOneDramaChosenViews(s, role).length);
    }, 0)
  );
}
export function colabOneDramaAddLine(
  s: ColabOneDramaShot,
  who: string,
  at = s.lines.length,
  delivery: ColabOneDramaLineDelivery = who ? "dialogue" : "narration",
) {
  if (s.locked || s.kind === "card") return;
  if (!who && delivery !== "narration") throw new Error("请先为台词选择角色。");
  let l = s.lines[at === s.lines.length ? at - 1 : at];
  if (!l || l.text.trim()) {
    if (s.lines.length >= 8)
      throw new Error("这一镜已有 8 句，请插入新分镜继续写。");
    l = { id: colabOneDramaId(), who, text: "", mood: "自然", keep: true };
    s.lines.splice(at, 0, l);
  }
  colabOneDramaSetDelivery(s, l, delivery, who);
  return l.id;
}
export function colabOneDramaInsert(
  p: ColabOneDramaProject,
  idx: number,
  offset: number,
  kind: ColabOneDramaKind,
) {
  const left = p.shots[idx];
  const middle = colabOneDramaShot(kind);
  const split = left && offset > 0 && offset < left.lines.length;
  if (p.shots.length + (split ? 2 : 1) > 64)
    throw new Error("一集最多 64 镜，请新建一集。");
  if (split && left.locked) throw new Error("先解锁这一镜。");
  middle.scene = left?.scene || "";
  if (left?.setup && kind !== "card") {
    const { lighting, props } = left.setup;
    if (lighting || props) middle.setup = { ...middle.setup, lighting, props };
  }
  if (kind === "reaction") {
    const nextLine = left?.lines[offset] || p.shots[idx + 1]?.lines[0];
    const who = nextLine && !colabOneDramaIsDialogue(nextLine)
      ? left && !left.excludeCast && colabOneDramaCast(left)[0]
      : nextLine?.who || p.roles[0]?.id;
    if (who) middle.cast = [who];
  }
  if (kind === "shot")
    middle.cast = left
      ? left.excludeCast
        ? []
        : colabOneDramaCast(left)
      : p.roles.map((r) => r.id);
  if (kind === "shot" && left && !left.excludeCast) {
    middle.priority = { ...left.priority };
    if (left.views) middle.views = JSON.parse(JSON.stringify(left.views));
  }
  if (split) {
    const len = left.lines.length;
    const right: ColabOneDramaShot = {
      ...JSON.parse(JSON.stringify(left)),
      id: colabOneDramaId(),
      seed: colabOneDramaSeed(),
      lines: left.lines.splice(offset),
      review: undefined,
      memo: undefined,
      split: undefined,
    };
    // An insert splits the timeline, not the meaning of its outer endpoints.
    // The original rehearsal covers the unsplit shot.
    delete right.motion;
    delete right.stage;
    delete right.beatRange;
    delete right.firstFrame;
    delete left.lastFrame;
    middle.split = { left: left.id, right: right.id, duration: left.seconds };
    left.seconds = Math.min(
      Math.max(1, left.seconds - 1),
      Math.max(1, Math.round((left.seconds * offset) / len)),
    );
    right.seconds = Math.max(1, right.seconds - left.seconds);
    p.shots.splice(idx + 1, 0, middle, right);
  } else p.shots.splice(idx + 1, 0, middle);
  p.index = idx + 1;
}
export function colabOneDramaRemove(p: ColabOneDramaProject, idx: number) {
  const s = p.shots[idx],
    a = p.shots[idx - 1],
    b = p.shots[idx + 1];
  if (!s || s.locked) return;
  const template = (v: ColabOneDramaShot) =>
    JSON.stringify(v, (k, t) =>
      [
        "id",
        "seed",
        "lines",
        "seconds",
        "split",
        "firstFrame",
        "lastFrame",
        "review",
        "memo",
      ].includes(k)
        ? undefined
        : t,
    );
  if (
    s.split &&
    a?.id === s.split.left &&
    b?.id === s.split.right &&
    !a.locked &&
    !b.locked &&
    !a.lastFrame &&
    !b.firstFrame &&
    a.lines.length + b.lines.length <= 8 &&
    a.seconds + b.seconds === Math.max(2, s.split.duration) &&
    // Only the left half retains the original rehearsal. A newly rehearsed
    // right half is a separate edit and must survive removing the insert.
    template({
      ...a,
      motion: undefined,
      stage: undefined,
      beatRange: undefined,
    }) === template(b)
  ) {
    if (b.lastFrame) a.lastFrame = b.lastFrame;
    a.lines.push(...b.lines);
    a.seconds = s.split.duration;
    p.shots.splice(idx, 2);
    p.index = idx - 1;
  } else {
    p.shots.splice(idx, 1);
    p.index = Math.max(0, Math.min(idx, p.shots.length - 1));
  }
}

type Entry = Record<string, unknown>;
function entries(v: unknown): Entry[] {
  return Array.isArray(v) ? v.filter((x) => x && typeof x === "object") : [];
}
function clean(v: unknown, limit: number) {
  return typeof v === "string" ? v.trim().slice(0, limit) : "";
}
function roleId(v: unknown, roles: ColabOneDramaRole[]) {
  const r = roles.find((r) => r.id === v || r.name === v);
  if (!r) throw new Error("有角色没有匹配到，请检查角色名或重新编排。");
  return r.id;
}
export function colabOneDramaLines(
  v: unknown,
  roles: ColabOneDramaRole[],
  previous: ColabOneDramaLine[] = [],
): ColabOneDramaLine[] {
  const items = entries(v);
  if (items.length > 8) throw new Error("单镜台词超过 8 句，请拆成两镜。");
  const remaining = previous.slice();
  return items
    .map((l) => {
      // Some writing providers echo the old schema on an otherwise unchanged
      // line. Do not turn a preserved thought into audible on-camera speech.
      const text = clean(l.text, 1200);
      const at = remaining.findIndex(
        (prior) =>
          prior.text.trim() === text &&
          (prior.who === (l.who ?? "") ||
            roles.some((r) => r.id === prior.who && r.name === l.who)) &&
          (l.delivery === undefined ||
            (prior.delivery ?? "dialogue") === l.delivery),
      );
      const prior = at >= 0 ? remaining.splice(at, 1)[0] : undefined;
      const delivery = colabOneDramaLineDelivery(
        l.delivery === undefined ? prior?.delivery : l.delivery,
      );
      return {
        id: colabOneDramaId(),
        who: delivery === "narration" ? "" : roleId(l.who, roles),
        ...(delivery !== "dialogue" && { delivery }),
        text,
        mood: clean(l.mood, 100) || "自然",
        keep: false,
        // Readings are the editor's choice. Only restore a matching original
        // line and ignore any new hints invented by a writing provider.
        ...(prior?.readings?.length && {
          readings: prior.readings.map((hint) => ({ ...hint })),
        }),
      };
    })
    .filter((l) => l.text);
}
export function colabOneDramaArrange(
  v: unknown,
  roles: ColabOneDramaRole[],
  previous?: ColabOneDramaShot[],
) {
  const raw = entries(v);
  if (!raw.length || raw.length > 64)
    throw new Error("需要 1 至 64 个有效镜头，请重试或分集制作。");
  return raw.map((entry, i) => {
    const kind =
      entry.kind === "reaction" ||
      entry.kind === "cutaway" ||
      entry.kind === "card"
        ? entry.kind
        : "shot";
    const s = colabOneDramaShot(kind);
    s.title = clean(entry.title, 60) || "镜头 " + (i + 1);
    s.desc = clean(entry.desc, 3000);
    if (!s.desc)
      throw new Error("第 " + (i + 1) + " 镜缺少画面描述，请重新编排。");
    s.camera = clean(entry.camera, 160) || s.camera;
    s.scene = clean(entry.scene, 300);
    s.frame = clean(entry.frame, 120) || s.frame;
    s.continuity = clean(entry.continuity, 500);
    s.sound = clean(entry.sound, 500);
    const music = colabOneDramaMusic(entry.music);
    if (music) s.music = music;
    s.seconds = Math.max(
      1,
      Math.min(15, Math.round(Number(entry.seconds) || s.seconds)),
    );
    if (kind !== "cutaway" && kind !== "card") {
      s.cast = Array.isArray(entry.cast)
        ? [...new Set(entry.cast.map((id) => roleId(id, roles)))]
        : [];
    }
    if (kind !== "card") {
      s.lines = colabOneDramaLines(entry.lines, roles, previous?.[i]?.lines);
      if (kind === "cutaway" && s.lines.some(colabOneDramaIsDialogue))
        throw new Error("空镜只能安排旁白或角色内心独白。");
    }
    if (s.setup && entry.setup && typeof entry.setup === "object") {
      const setup = entry.setup as Entry;
      // Keep the director's editable shot settings when the writing service
      // returns them alongside the prose, even without a usable translation.
      for (const key of Object.keys(
        setupDescription,
      ) as (keyof typeof setupDescription)[]) {
        const value = clean(
          setup[key],
          key === "blocking" || key === "props" ? 300 : 100,
        );
        if (value && !/[<>]|\bperformer\s*\d/i.test(value))
          s.setup[key] = value;
      }
      const pace = clean(setup.pace, 12);
      const cue = clean(setup.lineCue, 12);
      const prop = clean(setup.propContinuity, 180);
      if (colabOneDramaPaces.some((option) => option === pace))
        s.setup.pace = pace;
      if (
        s.lines.length &&
        colabOneDramaLineCues.some((option) => option === cue)
      )
        s.setup.lineCue = cue;
      if (prop) s.setup.propContinuity = prop;
      Object.assign(
        s.setup,
        colabOneDramaBeatSetup(s, roles, {
          blockingBeat: clean(setup.blockingBeat, 40),
          initiator: clean(setup.initiator, 100),
          recipient: clean(setup.recipient, 100),
        }),
      );
    }
    return s;
  });
}

// A local, lossless path for users bringing an existing script, including full-width speaker cues.
export function colabOneDramaParse(text: string, roles: ColabOneDramaRole[]) {
  const shots: ColabOneDramaShot[] = [];
  let current: ColabOneDramaShot | undefined;
  let scene = "";
  for (const row of text.replace(/\r/g, "").split("\n")) {
    const value = row.trim();
    if (!value) {
      current = undefined;
      continue;
    }
    if (
      /^(?:(?:第\s*[一二三四五六七八九十百\d]+\s*场|场景\s*\d+)|(?:\d+[-.、\s]+)?(?:内景|外景|内外景|内\/外|INT\.?\/EXT\.|INT\.|EXT\.)(?:\s|[.、·：:-]|$))/i.test(
        value,
      )
    ) {
      scene = value.slice(0, 300);
      current = undefined;
      continue;
    }
    const heading = value.match(
      /^(?:第\s*[一二三四五六七八九十\d]+\s*镜|(?:分镜|镜头)\s*\d+)\s*[：:、.\s]*(.*)/,
    );
    if (!current || heading || current.lines.length >= 8) {
      current = colabOneDramaShot();
      current.scene = scene;
      shots.push(current);
      current.title = heading?.[1]?.slice(0, 60) || "镜头 " + shots.length;
      if (heading) continue;
    }
    const cue = value.match(
      /^([^：（(:]{1,60})(?:[（(]([^）)]+)[）)])?\s*[：:]\s*(.+)/,
    );
    const speaker = cue?.[1]?.trim();
    const narration = speaker === "旁白";
    const role = roles.find((r) => r.name === speaker);
    const mood = cue?.[2]?.trim() || "";
    const inner = mood.match(
      /^(?:角色内心独白|内心独白|内心|心声|O\.?S\.?)(?:[，,、·\s]+|$)/i,
    );
    if (cue && inner && !narration && !role)
      throw new Error("内心独白找不到角色「" + speaker + "」，请先添加该角色。");
    if (cue && (narration || role)) {
      current.lines.push({
        id: colabOneDramaId(),
        who: narration ? "" : role!.id,
        ...(narration
          ? { delivery: "narration" }
          : inner
            ? { delivery: "inner" }
            : {}),
        mood:
          (inner && !narration ? mood.slice(inner[0].length).trim() : mood) ||
          "自然",
        text: cue[3],
        keep: true,
      });
    } else current.desc += (current.desc ? "\n" : "") + value;
  }
  for (const s of shots) {
    s.cast = roles.filter((r) => s.desc.includes(r.name)).map((r) => r.id);
    if (
      !s.lines.length &&
      !s.cast.length &&
      !/(?:空镜|无人|空荡|无人物|空无一人)/.test(s.desc)
    )
      s.cast = roles.map((r) => r.id);
    // A line-only script may later change its delivery. The placeholder must
    // remain valid when the editor adds a visible listener or removes speech.
    if (!s.desc) s.desc = "按本镜出场设定构图，保持环境和光线自然。";
    s.seconds = Math.min(
      15,
      Math.max(
        5,
        Math.ceil(s.lines.reduce((n, l) => n + l.text.length, 0) / 4),
      ),
    );
  }
  if (!shots.length || shots.length > 64)
    throw new Error("请按 1 至 64 镜分集导入。");
  return shots;
}

// User choices can outlive cast edits and imported projects. Validate the beat
// and both ends of the interaction against this shot before every request.
export function colabOneDramaBeatSetup(
  s: ColabOneDramaShot,
  roles: ColabOneDramaRole[],
  setup = s.setup,
): ColabOneDramaSetup {
  if (!setup?.blockingBeat) return {};
  const beat = colabOneDramaBeatFor({ ...s, setup });
  if (!beat) return {};
  const cast = colabOneDramaBeatCast(s, roles);
  const valid = (name: string, at: "initiator" | "recipient") =>
    !/[<>\r\n]/.test(name) &&
    (Object.hasOwn(colabOneDramaBeatSources, name)
      ? colabOneDramaBeatExtras(beat.name, at).includes(name)
      : cast.filter((r) => r.name === name).length === 1);
  const { initiator, recipient } = setup;
  const result: ColabOneDramaSetup = { blockingBeat: beat.name };
  if (initiator && valid(initiator, "initiator")) result.initiator = initiator;
  if (
    beat.b &&
    recipient &&
    recipient !== initiator &&
    valid(recipient, "recipient")
  )
    result.recipient = recipient;
  return result;
}

// Handwritten directions use names. Special offscreen sources are already
// covered by the English action notes and never require an actor reference.
function beatCastText(s: ColabOneDramaShot, roles: ColabOneDramaRole[]) {
  const { blockingBeat, initiator, recipient } = colabOneDramaBeatSetup(
    s,
    roles,
  );
  if (!blockingBeat) return "";
  const beat = colabOneDramaBeatFor(s)!;
  const label = (part: string, name?: string) =>
    name && !Object.hasOwn(colabOneDramaBeatSources, name) ? part + name : "";
  return [label(beat.a, initiator), label(beat.b, recipient)]
    .filter(Boolean)
    .join("，");
}

// Shared by the editor, review preview, shot log, CSV and both render passes.
export function colabOneDramaVisual(
  s: ColabOneDramaShot,
  plan: ColabOneDramaPlan,
  localized = plan.shots.some((sh) => !!colabOneDramaDirection(sh, plan)),
  technical = colabOneDramaDirection(s, plan),
) {
  const roles = plan.roles;
  const cast = s.excludeCast ? [] : rolesForShot(s, roles);
  const direction = s.desc.trim() || colabOneDramaFramePrompt(s);
  // A silent actor's written biography can turn into unintended narration.
  // Reference views already carry their likeness. Keep the role brief for
  // actors without a photo and reserve speaking style for actual dialogue.
  const speaking = s.lines.some(
    (line) => colabOneDramaIsDialogue(line) && line.text.trim(),
  );
  const castText = cast
    .filter((r) => speaking || !r.photos.length)
    .map(
      (r) =>
        r.name +
        "（" +
        [r.intro, speaking ? r.personality : ""]
          .filter(Boolean)
          .join("，")
          .slice(0, 200) +
        "）",
    )
    .join("；");
  const visual =
    technical?.action ??
    (localized && plan.style ? plan.style + "\n" : "") +
      (castText ? "出场人物：" + castText + "。\n" : "") +
      (s.excludeCast ? "剧中角色不出镜，对白只作画外音。\n" : "") +
      [direction, colabOneDramaSetupText(s.setup), beatCastText(s, roles)]
        .filter(Boolean)
        .join("\n");
  const notes = colabOneDramaActionNotes(
    s,
    roles,
    technical ?? null,
    visual.length,
  );
  let blocking = "";
  if (
    s.motion?.enabled &&
    s.motion.generated &&
    s.motion.source === colabOneDramaStageKey(s, plan)
  ) {
    // The palette matches the project slots in previs/contacts.py. Older
    // monochrome approvals and uploaded motion clips have no such mapping.
    const colors = ["blue", "amber", "green", "purple", "cyan", "pink", "lime", "indigo"];
    const marks = colabOneDramaActorSlots(s, plan)
      .filter((i) => colors[i - 1])
      .map((i) => colors[i - 1] + " = " + (technical ? "performer " + i : roles[i - 1].name));
    if (marks.length)
      blocking = "Motion guide only (" + marks.join(", ") +
        "). Follow positions and timing. Preserve real skin and clothing from the photographs.";
  }
  const wardrobe =
    s.autoPortraits && (s.firstFrame || s.continueFrom) &&
    cast.some((r) => r.photos.length && !s.views?.[r.id]?.length)
      ? "Keep the clothing and hairstyle seen at the start of the take. Portraits guide facial identity only."
      : "";
  const visual_prompt = [visual, notes, blocking, wardrobe].filter(Boolean).join(" ");

  return { visual, notes, visual_prompt };
}

function rolesForShot(s: ColabOneDramaShot, roles: ColabOneDramaRole[]) {
  return colabOneDramaCast(s)
    .map((id) => roles.find((r) => r.id === id))
    .filter((role): role is ColabOneDramaRole => !!role);
}

export function colabOneDramaPayload(
  plan: ColabOneDramaPlan,
  pass: ColabOneDramaPass,
  photo: (key: string) => string,
  card: (text: string) => string,
  options: {
    originalPlan?: ColabOneDramaPlan;
    scoreSupported?: boolean;
    remix?: boolean;
    repackage?: ColabOneDramaVersion;
    warn?: (message: string) => void;
  } = {},
) {
  if (!plan.shots.length) throw new Error("请先编排分镜。");
  let boardPlan = plan;
  if (pass === "trial" && options.originalPlan?.boards) {
    // A trial renders one shot without its actual predecessor. Validate
    // its edited shot against the full set and preserve preview-only usage.
    const original = options.originalPlan;
    const shot = plan.shots[0];
    if (plan.shots.length !== 1 || !original.shots.some((s) => s.id === shot.id))
      throw new Error("试演镜头已变化，请重新选择。");
    boardPlan = {
      ...plan, boards: original.boards,
      shots: original.shots.map((s) => s.id === shot.id
        ? { ...shot, continueFrom: s.continueFrom } : s),
    };
  }
  if (pass !== "audition" && !options.remix && !options.repackage) {
    const issue = colabOneDramaBoardIssue(boardPlan, undefined, plan.shots.map((s) => s.id));
    if (issue) throw new Error(issue);
  }
  const images = pass === "audition" ? new Map<string, string>() : colabOneDramaBoardImages(boardPlan);
  // Build the complete episode here so scripts and the studio send the
  // same soundtrack plan. Never put music instructions into shot prompts.
  const score = colabOneDramaScore(
    plan, pass, options.scoreSupported ?? true, options.remix, options.repackage,
  );
  if (!score && (pass === "draft" || pass === "final") &&
      !options.repackage && plan.scoreMode !== "off") {
    const message = "当前实例不支持自动配乐，本次仅出原声。热更新后可单独配乐。";
    if (!options.warn) throw new Error(message);
    options.warn(message);
  }
  const quality = pass === "final" ? "final" as const : "draft" as const;
  const roles = plan.roles;
  const directions = plan.shots.map((s) => colabOneDramaDirection(s, plan));
  const localized = directions.some(Boolean);
  // A manual edit can invalidate the technical translation of just one shot.
  // Use consistent cast IDs throughout each chain, including handwritten beats.
  const numbered = directions.map(Boolean);
  for (let i = 0; i < plan.shots.length;) {
    let end = i + 1;
    while (end < plan.shots.length && plan.shots[end].continueFrom) end++;
    if (numbered.slice(i, end).some(Boolean)) numbered.fill(true, i, end);
    i = end;
  }
  const shots = plan.shots.map((s, i) => {
    const prefix = "第 " + (i + 1) + " 镜";
    if (s.continueFrom) {
      const issue = colabOneDramaContinuationIssue(plan, i);
      if (issue) throw new Error(prefix + issue);
    }
    const motionIssue = colabOneDramaMotionIssue(s, plan);
    if (motionIssue) throw new Error(prefix + motionIssue);
    const direction = s.kind === "card"
      ? colabOneDramaSubtitleText(s.desc)
      : s.desc.trim() || colabOneDramaFramePrompt(s);
    if (!direction && s.kind === "card")
      throw new Error(prefix + "的时间字幕请填写文字。");
    if (!direction)
      throw new Error(prefix + "请写画面描述，或加一张首帧、尾帧。");
    if (s.kind === "card" && [...direction].length > 80)
      throw new Error(prefix + "的时间字幕请控制在 80 字内。");
    const boardImage = images.get(s.id);
    const effective = boardImage ? boardPlan : undefined;
    const { refs, conflict } = selectRefs(s, roles, effective);
    const views = refHints(refs, roles);
    const assigned = colabOneDramaCast(s).map((id) =>
      roles.find((r) => r.id === id),
    );
    if (assigned.some((r) => !r))
      throw new Error(prefix + "需要重新选择出场角色。");
    for (const line of s.lines) {
      const delivery = colabOneDramaLineDelivery(line.delivery);
      if (delivery !== "narration" && !roles.some((r) => r.id === line.who))
        throw new Error(prefix + "请重新选择台词的角色。");
    }
    if (colabOneDramaMinimumRefs(s, roles, effective) > 9)
      throw new Error(
        prefix + "出场角色过多或指定图片超出 9 张，请减少选图或拆镜。",
      );
    if (conflict)
      throw new Error(prefix + "指定图片与其他参考重复，请为每位演员分别选图。");
    const readings = s.lines.map((line, j) => {
      try {
        return colabOneDramaReadings(line.text, line.readings);
      } catch (error) {
        const reason = error instanceof Error ? error.message : String(error);
        throw new Error(prefix + "第 " + (j + 1) + " 句，" + reason);
      }
    });
    const technical = directions[i];
    const lineCue = colabOneDramaLineCue(s, technical ?? null);
    const alias = (name: string) =>
      numbered[i]
        ? "performer " + (roles.findIndex((r) => r.name === name) + 1)
        : name;
    let { visual_prompt } = colabOneDramaVisual(
      s,
      plan,
      localized,
      technical,
    );
    if (!technical && numbered[i]) {
      const names = [...new Set(refs.map((ref) => ref.name))];
      const mapping = names.map((name) => name + " = " + alias(name));
      visual_prompt = mapping.join(", ") + ". " + visual_prompt;
    }
    if (visual_prompt.length > 4000)
      throw new Error(prefix + "画面说明太长，请拆镜。");
    return {
      shot_id: s.id,
      kind: s.kind,
      scene: technical ? "" : s.scene,
      take: s.take,
      seed: s.seed,
      duration_seconds: s.seconds,
      ...(lineCue && { line_cue: lineCue }),
      visual_prompt: s.kind === "card" ? direction : visual_prompt,
      framing: technical ? "" : s.frame,
      camera_motion: technical ? "" : s.camera,
      continuity: technical ? "" : s.continuity,
      sfx_prompt: technical?.ambience ?? s.sound,
      start_keyframe:
        s.kind === "card"
          ? card(direction)
          : s.firstFrame
            ? photo(s.firstFrame)
            : "",
      ...(s.continueFrom && { continue_previous: true }),
      end_keyframe: s.lastFrame ? photo(s.lastFrame) : undefined,
      scene_image: s.image ? photo(s.image) : boardImage ? photo(boardImage) : undefined,
      ...(s.motion?.enabled && { motion_video: photo(s.motion.key) }),
      offscreen: s.excludeCast || undefined,
      cast_images: refs.map((r) => photo(r.photo)),
      cast_image_names: refs.map((r) => alias(r.name)),
      ...(views.some(Boolean) && { cast_image_views: views }),
      dialogues: s.lines.flatMap((l, j) =>
        !l.text.trim()
          ? []
          : [
              {
                speaker_name:
                  l.delivery === "narration"
                    ? "Narrator"
                    : alias(roles.find((r) => r.id === l.who)!.name),
                ...(!colabOneDramaIsDialogue(l) && { delivery: l.delivery }),
                text_primary: l.text,
                emotion_prompt: technical?.voices[j] ?? l.mood,
                language: colabOneDramaLineLanguage(l.text),
                ...(readings[j] && { readings: readings[j] }),
              },
            ],
      ),
    };
  });
  return {
    project_id: plan.sourceProjectId ?? plan.id,
    title: plan.title.trim() || "短剧",
    quality,
    ...(score && { score }),
    style: localized ? "" : plan.style,
    aspect_ratio: plan.format,
    shots,
  };
}
