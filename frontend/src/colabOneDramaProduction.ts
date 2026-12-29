import { colabOneDramaMotionIssue } from "./colabOneDramaMotion";
import {
  colabOneDramaBoardTasks,
  type ColabOneDramaBoardTask,
} from "./colabOneDramaBoards";
import {
  colabOneDramaIsDialogue,
  colabOneDramaSpeaker,
} from "./colabOneDramaSpeech";
import {
  colabOneDramaCast,
  colabOneDramaVisual,
  colabOneDramaChosenViews,
  colabOneDramaDirection,
  colabOneDramaFrameCount,
  colabOneDramaFramePrompt,
  colabOneDramaKinds,
  colabOneDramaMinimumRefs,
  colabOneDramaRefs,
  colabOneDramaSetupFields,
  colabOneDramaSpeechSeconds,
  type ColabOneDramaPlan,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import { colabOneDramaCameraFor } from "./colabOneDramaCameras";
import {
  colabOneDramaLineCue,
  colabOneDramaFixOptions as colabOneDramaReviewIssues,
} from "./colabOneDramaAction";

export const colabOneDramaReviewStates = { retain: "选用", retake: "待重拍" };
export { colabOneDramaReviewIssues };
type ColabOneDramaIssue = (typeof colabOneDramaReviewIssues)[number];
type ColabOneDramaReviewMark = keyof typeof colabOneDramaReviewStates;

// Store a single human-readable line in the existing review-only field.
// It travels with old project files and CSV exports, never with H3 prompts.
function reviewHeader(take: number, issues: readonly string[]) {
  return issues.length
    ? "第 " + take + " 条" + issues.map((issue) => "【" + issue + "】").join("")
    : "";
}

export function colabOneDramaMarkedIssues(shot: ColabOneDramaShot): string[] {
  if (shot.review !== "retake" || !shot.memo || shot.kind === "card") return [];
  const line = shot.memo.split("\n", 1)[0];
  const issues = colabOneDramaReviewIssues.filter((issue) =>
    line.includes("【" + issue + "】"),
  );
  // Ignore past takes and handwritten notes that merely mention an issue.
  return reviewHeader(shot.take, issues) === line ? issues : [];
}

export function colabOneDramaReviewNote(shot: ColabOneDramaShot) {
  const issues = colabOneDramaMarkedIssues(shot);
  const header = reviewHeader(shot.take, issues);
  const note = (shot.memo || "").slice(header ? header.length + 1 : 0);
  const limit = 1000 - (header ? header.length + 1 : 0);
  return { issues, note, limit, header };
}

export function colabOneDramaReviewChange(
  shot: ColabOneDramaShot,
  action: ColabOneDramaReviewMark | ColabOneDramaIssue,
): Pick<ColabOneDramaShot, "memo" | "review"> | undefined {
  const { issues, note } = colabOneDramaReviewNote(shot);
  if (shot.kind === "card" && action === "retake" && shot.review !== "retake")
    return;
  if (action === "retain" || action === "retake")
    return {
      review: shot.review === action ? undefined : action,
      memo: note || undefined,
    };
  if (shot.kind === "card") return;
  const selected = colabOneDramaReviewIssues.filter((issue) =>
    issue === action ? !issues.includes(issue) : issues.includes(issue),
  );
  const header = reviewHeader(shot.take, selected);
  const memo = [header, note].filter(Boolean).join("\n");
  if (memo.length > 1000) return;
  return { review: "retake", memo: memo || undefined };
}

// Return original timeline indices, even when the current take is unmarked.
export function colabOneDramaRetakeNav(
  shots: ColabOneDramaShot[],
  current: string,
) {
  const index = shots.findIndex((shot) => shot.id === current);
  const marked = shots.flatMap((shot, i) =>
    shot.review === "retake" ? [i] : [],
  );
  const rest = marked.filter((i) => i !== index);
  const previous = rest.filter((i) => i < index).at(-1) ?? rest.at(-1);
  const next = rest.find((i) => i > index) ?? rest.at(0);
  return {
    count: marked.length,
    position: marked.indexOf(index) + 1,
    previous,
    next,
  };
}

export const colabOneDramaSheetFilters = {
  all: "全部",
  attention: "需关注",
  unmarked: "未标记",
  ...colabOneDramaReviewStates,
};
export type ColabOneDramaSheetFilter = keyof typeof colabOneDramaSheetFilters;

const digits = (value: number) => String(value).padStart(2, "0");
export function colabOneDramaClock(seconds: number) {
  return digits(Math.floor(seconds / 60)) + ":" + digits(seconds % 60);
}

// Shot lengths are integral seconds in the 24 fps edit. Out points are exclusive.
function timecode(seconds: number) {
  return (
    digits(Math.floor(seconds / 3600)) +
    ":" +
    colabOneDramaClock(seconds % 3600) +
    ":00"
  );
}
function recordShot(
  plan: ColabOneDramaPlan,
  shot: ColabOneDramaShot,
  index: number,
  start: number,
  localized: boolean,
  board?: ColabOneDramaBoardTask,
) {
  const role = (id: string) => plan.roles.find((r) => r.id === id);
  const name = (id: string) => role(id)?.name || "角色缺失";
  const isCard = shot.kind === "card";
  const spoken = shot.lines.filter((line) => line.text.trim());
  const speech = colabOneDramaSpeechSeconds(spoken);
  const participants = colabOneDramaCast(shot);
  const cast = shot.excludeCast || isCard ? [] : participants;
  const speakers = spoken
    .filter((l) => l.delivery !== "narration")
    .map((l) => l.who);
  const voices = spoken.filter(
    (l) => shot.excludeCast || !colabOneDramaIsDialogue(l),
  );
  const speaker = (l: ColabOneDramaShot["lines"][number]) =>
    colabOneDramaSpeaker(l, plan.roles);
  const dialogue = spoken.map(
    (line) =>
      speaker(line) +
      (line.mood ? "（" + line.mood + "）" : "") +
      "　" +
      line.text,
  );
  const refs = isCard ? [] : colabOneDramaRefs(shot, plan.roles, plan);
  const photos = refs.map(({ name, photo }) => {
    const actor = plan.roles.find((r) => r.name === name)!;
    const label =
      actor.photoLabels?.[photo] ||
      "定妆照 " + (actor.photos.indexOf(photo) + 1);
    const mode = colabOneDramaChosenViews(shot, actor).includes(photo)
      ? "指定"
      : shot.priority[actor.id] === photo
        ? "优先"
        : "自动";
    return name + " · " + label + "（" + mode + "）";
  });
  const sendBoard = board?.usage === "scene_image" && board.status === "approved";
  const anchors = [
    shot.firstFrame && "首帧",
    shot.continueFrom && "接拍上镜尾帧",
    shot.lastFrame && "尾帧",
    (shot.image || sendBoard) && "构图",
    shot.motion?.enabled && "运动参考",
  ].filter(Boolean);
  const images = isCard ? 0 : colabOneDramaFrameCount(shot) + Number(sendBoard) + refs.length;
  const camera = colabOneDramaCameraFor(shot)?.name || shot.camera;
  const direction = colabOneDramaDirection(shot, plan);
  const action = isCard
    ? ""
    : colabOneDramaVisual(shot, plan, localized, direction).visual_prompt;
  const cue = colabOneDramaLineCue(shot, direction ?? null);
  const missing = !isCard && !direction;
  const description =
    shot.desc.trim() || (isCard ? "" : colabOneDramaFramePrompt(shot));
  const issues: string[] = [];
  if (board && board.status !== "approved") {
    const status = { missing: "缺少构图参考", pending: "构图待审", stale: "构图资料已更改" };
    issues.push(board.issue || status[board.status]);
  }
  const motionIssue = colabOneDramaMotionIssue(shot, plan);
  if (motionIssue) issues.push(motionIssue);
  if (!description) issues.push(isCard ? "缺少字幕" : "缺少画面描述");
  if (action.length > 4000) issues.push("画面说明太长，请拆镜");
  if ([...participants, ...speakers].some((id) => !role(id)))
    issues.push("请重新选择角色");
  if (shot.lines.length !== spoken.length) issues.push("有空白台词");
  if (speech > shot.seconds)
    issues.push(
      (voices.length ? "台词预计 " : "对白预计 ") +
        speech +
        " 秒，" +
        (speech > 15 ? "建议拆镜" : "建议延长镜头"),
    );
  if (!isCard && colabOneDramaMinimumRefs(shot, plan.roles, plan) > 9)
    issues.push("所需参考图超过 9 张，请精简选图或拆镜");
  const absent = cast.filter(
    (id) => role(id) && !refs.some((ref) => ref.name === name(id)),
  );
  if (absent.length) issues.push(nameList(absent) + " 没有定妆参考");
  function nameList(ids: string[]) {
    return ids.map(name).join("、");
  }
  return {
    index,
    shot,
    start,
    description,
    cast: nameList(cast),
    participants: [...new Set([...cast, ...speakers])],
    voiceover: [...new Set(voices.map(speaker))].join("、"),
    dialogue,
    speech,
    camera,
    images,
    anchors,
    photos,
    direction,
    action,
    cue: cue === "start" ? "起幅即说" : cue === "after" ? "动作后说" : "",
    missing,
    issues,
    directionStatus: isCard
      ? "字幕卡"
      : direction
        ? "指令就绪"
        : shot.direction
          ? "指令待更新"
          : "待补指令",
  };
}
export type ColabOneDramaProductionRow = ReturnType<typeof recordShot>;
type ColabOneDramaProductionScene = {
  number: number;
  name: string;
  seconds: number;
  rows: ColabOneDramaProductionRow[];
};

// Keep a return to the same set after a cutaway as its own block in playback order.
// Filtering must not renumber shots, change timecodes or merge nonadjacent scenes.
export function colabOneDramaProduction(plan: ColabOneDramaPlan) {
  const scenes: ColabOneDramaProductionScene[] = [];
  const boards = new Map(colabOneDramaBoardTasks(plan)
    .filter((task) => task.kind === "composition")
    .map((task) => [task.shotId, task]));
  const localized = plan.shots.some((sh) => !!colabOneDramaDirection(sh, plan));
  let seconds = 0;
  let lines = 0;
  let missing = 0;
  let locked = 0;
  let incomplete = 0;
  for (const [index, shot] of plan.shots.entries()) {
    const name = shot.scene.trim() || "未标场次";
    let scene = scenes.at(-1);
    if (!scene || scene.name !== name) {
      scene = { number: scenes.length + 1, name, seconds: 0, rows: [] };
      scenes.push(scene);
    }
    const row = recordShot(plan, shot, index, seconds, localized, boards.get(shot.id));
    scene.rows.push(row);
    scene.seconds += shot.seconds;
    seconds += shot.seconds;
    lines += row.dialogue.length;
    if (row.missing) {
      missing++;
      if (shot.locked) locked++;
      else if (!row.description) incomplete++;
    }
  }
  return {
    scenes,
    seconds,
    lines,
    missing,
    locked,
    incomplete,
    preparable: missing - locked - incomplete,
  };
}
export function colabOneDramaFilterSheet(
  scenes: ColabOneDramaProductionScene[],
  actor: string,
  filter: ColabOneDramaSheetFilter,
) {
  const counts = { all: 0, attention: 0, unmarked: 0, retain: 0, retake: 0 };
  const visible = scenes.flatMap((scene) => {
    const rows = scene.rows.filter((row) => {
      if (actor && !row.participants.includes(actor)) return false;
      const mark = row.shot.review;
      const attention = !!row.issues.length || mark === "retake" || row.missing;
      counts.all++;
      counts[mark ?? "unmarked"]++;
      if (attention) counts.attention++;
      return (
        filter === "all" ||
        (filter === "attention" ? attention : filter === (mark ?? "unmarked"))
      );
    });
    return rows.length ? [{ ...scene, rows }] : [];
  });
  return { counts, visible };
}

function csvCell(value: string | number | undefined) {
  const text = String(value ?? "");
  // Quoting alone does not prevent spreadsheets from interpreting formula prefixes.
  const safe =
    /^[\s\u0000-\u001f\u200B-\u200F]*[=+@\-＝＋＠－]|^[\t\r\n]/u.test(text)
      ? "'" + text
      : text;
  return '"' + safe.replaceAll('"', '""') + '"';
}
export function colabOneDramaProductionCsv(plan: ColabOneDramaPlan) {
  const { scenes } = colabOneDramaProduction(plan);
  const fields = Object.keys(
    colabOneDramaSetupFields,
  ) as (keyof typeof colabOneDramaSetupFields)[];
  const header = [
    "片名",
    "画幅",
    "影像风格",
    "场序",
    "场次与地点",
    "镜号",
    "条号",
    "镜名",
    "类型",
    "入点 TC",
    "出点 TC",
    "时长（秒）",
    "出场角色",
    "画外音角色",
    "画面与动作",
    "景别",
    "摄影技法",
    "摄影说明",
    ...fields.map((k) => colabOneDramaSetupFields[k]),
    "接戏说明",
    "台词与语气",
    "台词估时（秒）",
    "环境声",
    "参考图张数",
    "场景参考",
    "定妆参考（输入顺序）",
    "H3 指令状态",
    "H3 画面",
    "H3 环境声",
    "H3 声音指导",
    "检查提示",
    "锁定",
    "审片标记",
    "场记备注",
  ];
  const rows = scenes.flatMap((scene) =>
    scene.rows.map((row) => {
      const s = row.shot;
      const card = s.kind === "card";
      return [
        plan.title,
        plan.format,
        plan.style,
        scene.number,
        scene.name,
        row.index + 1,
        s.take,
        s.title,
        s.kind === "shot" ? "分镜" : colabOneDramaKinds[s.kind],
        timecode(row.start),
        timecode(row.start + s.seconds),
        s.seconds,
        row.cast,
        row.voiceover,
        row.description,
        card ? "" : s.frame,
        card ? "" : row.camera,
        card ? "" : s.camera,
        ...fields.map((k) =>
          k === "lineCue" && row.cue ? row.cue : s.setup?.[k],
        ),
        s.continuity,
        row.dialogue.join("\n"),
        row.speech,
        s.sound,
        row.images,
        row.anchors.join("、"),
        row.photos.join("\n"),
        row.directionStatus,
        row.action,
        row.direction?.ambience,
        row.direction?.voices.join("\n"),
        row.issues.join("，"),
        s.locked ? "是" : "否",
        s.review ? colabOneDramaReviewStates[s.review] : "",
        s.memo,
      ];
    }),
  );
  return (
    "\ufeff" +
    [header, ...rows].map((row) => row.map(csvCell).join(",")).join("\r\n") +
    "\r\n"
  );
}
