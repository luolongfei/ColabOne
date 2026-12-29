import { colabOneDramaMusic } from "./colabOneDramaMusic";
import {
  colabOneDramaArrange,
  colabOneDramaLinkShots,
  colabOneDramaDirection,
  colabOneDramaFrameCount,
  colabOneDramaMinimumRefs,
  colabOneDramaSetupFields,
  colabOneDramaSnapshot,
  type ColabOneDramaPlan,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import {
  colabOneDramaCameraFor,
  colabOneDramaCameraPlan,
  colabOneDramaCameras,
  colabOneDramaUseCamera,
} from "./colabOneDramaCameras";
import { colabOneDramaCastInfo } from "./colabOneDramaDirection";

type Row = Record<string, unknown>;
type Message = { role: "director" | "user"; text: string };
const record = (v: unknown): v is Row =>
  !!v && typeof v === "object" && !Array.isArray(v);
const text = (v: unknown, n: number) =>
  typeof v === "string" ? v.trim().slice(0, n) : "";

// Project, photo, input and output handles, personal review notes and cached
// translations stay local. Only expose editable script fields.
function currentShot(s: ColabOneDramaShot) {
  const setup = Object.fromEntries(
    Object.entries(s.setup || {}).filter(
      ([key, v]) =>
        Object.hasOwn(colabOneDramaSetupFields, key) &&
        key !== "retakeIssues" &&
        typeof v === "string",
    ),
  );
  return {
    source_id: s.id,
    locked: s.locked,
    title: s.title,
    kind: s.kind,
    scene: s.scene,
    desc: s.desc,
    cast: [...s.cast],
    seconds: s.seconds,
    frame: s.frame,
    camera: s.camera,
    setup,
    continuity: s.continuity,
    sound: s.sound,
    music: colabOneDramaMusic(s.music),
    lines: s.lines.map(({ who, text, mood, keep, delivery }) => ({
      who,
      ...(delivery && delivery !== "dialogue" && { delivery }),
      text,
      mood,
      keep,
    })),
    ...(s.continueFrom && { continue_previous: true }),
    first_frame: !!s.firstFrame,
    last_frame: !!s.lastFrame,
    composition_reference: !!s.image,
    offscreen: !!s.excludeCast,
  };
}

export function colabOneDramaDirectorInput(
  plan: ColabOneDramaPlan,
  wish: string,
  history: readonly Message[] = [],
) {
  const current = plan.shots.map(currentShot);
  const previous = history
    .slice(-12)
    .map(({ role, text: value }) => ({ role, text: text(value, 1500) }))
    .filter((m) => m.text && (m.role === "user" || m.role === "director"));
  if (previous.at(-1)?.role === "user" && previous.at(-1)?.text === wish.trim())
    previous.pop();
  const input = {
    wish: wish.trim(),
    history: previous,
    title: plan.title,
    story: plan.story,
    cast: colabOneDramaCastInfo(plan.roles),
    format: plan.format,
    style: plan.style,
    current,
    locked: current.filter((s) => s.locked).map((s) => s.source_id),
    camera_choices: plan.autoCamera
      ? colabOneDramaCameras.map(({ name, intent, movement }) => ({
          name,
          intent,
          movement,
        }))
      : undefined,
  };
  // The controller accepts at most 48,000 Unicode code points. Discard old
  // conversation first, never truncate the director's current script.
  let json = JSON.stringify(input);
  while (previous.length && [...json].length > 48000) {
    previous.shift();
    json = JSON.stringify(input);
  }
  if ([...json].length > 48000)
    throw new Error("剧本和分镜资料过长，请缩短剧情或分集制作。");
  if (
    /data:image\/|input_id:|input:pipeline\.|\b(?:sk-|Bearer )[\w.-]{16,}/i.test(
      json,
    )
  )
    throw new Error("文字中含有图片、上传编号或访问密钥，请移除后再试。");
  return input;
}

function bindShot(
  row: Row,
  old: ColabOneDramaShot | undefined,
  i: number,
  plan: ColabOneDramaPlan,
) {
  const label = "第 " + (i + 1) + " 镜";
  const proposal = { ...(old && currentShot(old)), ...row };
  if (!row.music && old && (row.desc !== undefined || row.lines !== undefined))
    delete proposal.music;
  if (!text(proposal.desc, 3000)) throw new Error(label + "缺少画面描述。");
  if (
    proposal.kind !== undefined &&
    (typeof proposal.kind !== "string" ||
      !["card", "shot", "reaction", "cutaway"].includes(proposal.kind))
  )
    throw new Error(label + "的镜头类型不正确。");
  if (proposal.cast !== undefined && !Array.isArray(proposal.cast))
    throw new Error(label + "的出场角色格式有误。");
  if (
    proposal.lines !== undefined &&
    (!Array.isArray(proposal.lines) ||
      !proposal.lines.every((l) => record(l) && typeof l.text === "string"))
  )
    throw new Error(label + "的台词格式有误。");
  if (
    proposal.kind === "card" &&
    (proposal.cast?.length || proposal.lines?.length)
  )
    throw new Error(label + "是时间字幕，不能安排角色或台词。");
  if (proposal.kind === "cutaway" && proposal.cast?.length)
    throw new Error(label + "是空镜，不能安排角色出镜。");
  if (
    proposal.kind === "card" &&
    old &&
    (colabOneDramaFrameCount(old) || old.motion)
  )
    throw new Error(label + "带有首尾帧、构图或运动参考，不能改成时间字幕。");
  const [shot] = colabOneDramaArrange(
    [
      {
        ...proposal,
        title: text(proposal.title, 60) || "镜头 " + (i + 1),
      },
    ],
    plan.roles,
    old ? [old] : undefined,
  );
  if (old) {
    // These properties are owned by the project, never by the model.
    shot.id = old.id;
    shot.seed = old.seed;
    shot.take = old.take;
    shot.image = old.image;
    shot.firstFrame = old.firstFrame;
    shot.lastFrame = old.lastFrame;
    if (old.continueFrom && row.continue_previous === undefined) shot.continueFrom = old.continueFrom;
    if (old.motion) shot.motion = { ...old.motion };
    if (old.stage && shot.kind !== "card")
      shot.stage = {
        ...old.stage,
        layout: { ...old.stage.layout },
        ...(old.stage.notes && { notes: { ...old.stage.notes } }),
      };
    if (old.beatRange) shot.beatRange = [...old.beatRange];
    shot.excludeCast = old.excludeCast;
    shot.priority = old.priority;
    shot.views = old.views;
    shot.memo = old.memo;
    if (old.setup?.cameraGuide && shot.setup)
      shot.setup.cameraGuide = old.setup.cameraGuide;
  }
  const previous = old?.lines.slice() || [];
  for (const line of shot.lines) {
    const at = previous.findIndex(
      (l) =>
        l.who === line.who &&
        l.text === line.text &&
        (l.delivery ?? "dialogue") === (line.delivery ?? "dialogue"),
    );
    const prior = at < 0 ? undefined : previous.splice(at, 1)[0];
    if (prior) line.id = prior.id;
    line.keep = prior?.keep || plan.story.includes(line.text);
  }
  if (colabOneDramaMinimumRefs(shot, plan.roles, plan) > 9)
    throw new Error(label + "保留指定参考图后超出 9 张，请拆镜或调整选图。");
  return shot;
}

export function colabOneDramaDirectorPlan(
  plan: ColabOneDramaPlan,
  result: unknown,
): {
  plan: ColabOneDramaPlan;
  reply: string;
  criteria: Record<string, string>;
} {
  if (
    !record(result) ||
    !Array.isArray(result.shots) ||
    !result.shots.length ||
    result.shots.length > 64 ||
    !result.shots.every(record)
  )
    throw new Error("执行导演未返回 1 至 64 个有效镜头，原分镜已保留。");
  const rows: Row[] = result.shots;
  const next = colabOneDramaSnapshot(plan);
  const original = next.shots;
  let cursor = 0;
  const criteria: Record<string, string> = {};
  next.shots = rows.map((row, i) => {
    if (row.unchanged !== undefined && typeof row.unchanged !== "boolean")
      throw new Error("第 " + (i + 1) + " 镜的沿用标记有误，原分镜已保留。");
    let old: ColabOneDramaShot | undefined;
    if (row.source_id !== undefined && row.source_id !== "") {
      old = original[cursor];
      if (!old || row.source_id !== old.id)
        throw new Error(
          "执行导演返回的原镜头编号缺失、重复或错序，原分镜已保留。",
        );
      cursor++;
    }
    if (row.unchanged === true && !old)
      throw new Error("无法识别要沿用的镜头，原分镜已保留。");
    if (old?.locked && row.unchanged !== true)
      throw new Error("第 " + cursor + " 镜已锁定，未应用本次改动。");
    const shot =
      row.unchanged === true && old ? old : bindShot(row, old, i, next);
    const music = colabOneDramaMusic(row.music);
    if (row.unchanged && !shot.locked && music) shot.music = music;
    const check = text(row.criteria, 320);
    if (check) criteria[shot.id] = check;
    return shot;
  });
  if (cursor < original.length)
    throw new Error(
      "执行导演漏掉了原第 " + (cursor + 1) + " 镜，原分镜已保留。",
    );
  if (next.autoCamera) {
    for (const { shot, camera, index } of colabOneDramaCameraPlan(
      next.shots,
      rows,
    )) {
      if (rows[index].unchanged !== true) colabOneDramaUseCamera(shot, camera);
    }
  }
  colabOneDramaLinkShots(next, rows);
  for (const [i, shot] of next.shots.entries()) {
    const row = rows[i];
    if (
      row.unchanged === true ||
      (next.autoCamera &&
        colabOneDramaCameraFor(shot)?.name !== row.camera_name)
    )
      continue;
    const direction = colabOneDramaDirection(shot, next, row.direction);
    if (direction) shot.direction = direction;
  }
  if (next.title === "未命名短剧")
    next.title = text(result.title, 48) || next.title;
  return {
    plan: next,
    reply: text(result.reply, 500) || "已编排 " + next.shots.length + " 镜。",
    criteria,
  };
}
