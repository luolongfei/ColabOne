import {
  colabOneDramaId,
  colabOneDramaMinimumRefs,
  colabOneDramaRefCoverage,
  type ColabOneDramaPlan,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import {
  colabOneDramaCast,
  colabOneDramaIsDialogue,
} from "./colabOneDramaSpeech";

// Immutable media stay in the photo store. Approval belongs to one version of
// a picture and its inputs, never to a mutable scene name or timeline index.
type Board = { image: string; source: string; approved?: string };
export interface ColabOneDramaBoards {
  version: 1;
  seriesId: string;
  sets: Record<string, Board>;
  shots: Record<string, Board>;
}
export interface ColabOneDramaBoardTask {
  kind: "scene" | "composition";
  landing?: boolean;
  key: string;
  setKey?: string;
  title: string;
  shotId: string;
  index: number;
  source: string;
  prompt: string;
  references: string[];
  imageRoles: string[];
  image: string;
  status: "missing" | "stale" | "pending" | "approved";
  usage: "set" | "scene_image" | "preview" | "manual";
  issue: string;
}
type Plan = ColabOneDramaPlan;
type Shot = ColabOneDramaShot;
type Task = ColabOneDramaBoardTask;

export function colabOneDramaBoards(from?: Plan): ColabOneDramaBoards {
  return {
    version: 1,
    seriesId: from?.boards?.seriesId ?? colabOneDramaId(),
    // Reuse the media, without giving later episodes live references to the
    // original episode's edits or per-shot approvals.
    sets: JSON.parse(JSON.stringify(from?.boards?.sets ?? {})),
    shots: {},
  };
}

export function colabOneDramaBoardMedia(plan: Plan) {
  const b = plan.boards;
  return b
    ? [...Object.values(b.sets), ...Object.values(b.shots)].map((v) => v.image)
    : [];
}

function sceneName(s: Shot) {
  return s.scene.trim().replace(/\s+/g, " ");
}
function sceneKey(s: Shot) {
  const name = sceneName(s);
  // Unnamed shots do not all take place on the same set.
  return name ? "scene:" + name : "unnamed:" + s.id;
}

export function colabOneDramaBoardUsage(s: Shot): Task["usage"] {
  if (s.image) return "manual";
  return s.firstFrame || s.lastFrame || s.continueFrom || s.kind === "card"
    ? "preview"
    : "scene_image";
}

// Keep mutable media IDs in a separate field. An import can translate them
// without finding/replacing strings in the script or refreshing stale inputs.
function signature(
  keys: string[],
  prompt: string,
  roles: string[],
  extra: unknown,
) {
  return JSON.stringify([1, keys, prompt, roles, extra]);
}
export function colabOneDramaBoardRemapSource(
  source: string,
  ids: Map<string, string>,
) {
  try {
    const data = JSON.parse(source);
    if (
      Array.isArray(data) &&
      data.length === 5 &&
      data[0] === 1 &&
      Array.isArray(data[1]) &&
      data[1].every((key: unknown) => typeof key === "string" && ids.has(key))
    ) {
      return signature(
        data[1].map((key: string) => ids.get(key)!),
        data[2],
        data[3],
        data[4],
      );
    }
  } catch {
    // Unknown revisions are displayable, but cannot certify a current shot.
  }
  return "changed";
}

function task(
  board: Board | undefined,
  fields: Omit<Task, "source" | "image" | "status">,
  extra: unknown = null,
  localKeys: string[] = [],
): Task {
  const { references, prompt, imageRoles } = fields;
  const source = signature(
    [...references, ...localKeys],
    prompt,
    imageRoles,
    extra,
  );
  const image = board?.image ?? "";
  return {
    ...fields,
    source,
    image,
    status: !image
      ? "missing"
      : source !== board?.source
        ? "stale"
        : board.approved === image && !fields.issue
          ? "approved"
          : "pending",
  };
}

function sceneTask(plan: Plan, s: Shot, index: number): Task {
  const scene = sceneName(s);
  const key = sceneKey(s);
  return task(plan.boards!.sets[key], {
    kind: "scene",
    key,
    index,
    shotId: s.id,
    usage: "set",
    title: scene || "第 " + (index + 1) + " 镜空景",
    prompt: JSON.stringify({
      scene: scene || s.desc,
      format: plan.format,
      style: plan.style,
      continuity: s.continuity,
      lighting: s.setup?.lighting || "",
      instruction:
        "制作无人空景，保留场地结构、出入口、固定陈设和光源方位。忽略演员走位、表演和手中道具，不画人物、字幕或拼图。",
    }),
    references: [],
    imageRoles: [],
    issue: "",
  });
}

function compositionTask(plan: Plan, s: Shot, index: number, set: Task): Task {
  const references: string[] = [],
    imageRoles: string[] = [];
  const add = (image: string | undefined, label: string) => {
    if (!image) return;
    const index = references.indexOf(image);
    const role = label.replace(/\s+/g, " ");
    if (index >= 0) {
      imageRoles[index] += "，" + role;
      return;
    }
    references.push(image);
    imageRoles.push(role);
  };
  add(
    set.image,
    "本场空景，只沿用建筑结构、固定陈设和光源方向，按本镜机位重新取景",
  );
  add(s.firstFrame, "指定首帧，保持人物初始位置和道具归属");
  add(s.lastFrame, "指定尾帧，仅用于核对动作结束状态");
  add(s.image, "手工构图，遵守指定视角与画面布局");
  const ids = s.excludeCast ? [] : colabOneDramaCast(s);
  const actors = ids.map((id) => plan.roles.find((role) => role.id === id));
  const coverage = colabOneDramaRefCoverage(s, plan.roles, plan);
  // Preserve interleaved order, including the signatures of earlier takes.
  // Additional angles selected for this action must also reach the artist.
  const refs = coverage.refs.filter(({ photo }) =>
    coverage.actors.some(
      (a) =>
        a.photos[0] === photo ||
        ((a.manual || a.recommended) && a.photos.includes(photo)),
    ),
  );
  let issue = set.status === "approved" ? "" : "请先确认本场空景图。";
  if (actors.some((r) => !r)) issue = "请重新选择缺失的出场角色。";
  if (colabOneDramaMinimumRefs(s, plan.roles, plan) > 9) {
    issue = "指定参考图与画面锚点超过 9 张，请减少指定选图或拆镜。";
  }
  for (const { name, photo } of refs) {
    const role = actors.find((r) => r?.name === name);
    const label = role?.photoLabels?.[photo];
    add(
      photo,
      name +
        "的定妆参考，锁定五官、发型、服装，忽略原背景和姿势" +
        (label ? " · " + label : ""),
    );
  }
  for (const role of actors) {
    if (!role) continue;
    const selected = refs.filter((r) => r.name === role.name);
    if (!selected.length) issue ||= "请先为" + role.name + "选择有效定妆照。";
    if (
      s.views?.[role.id]?.some(
        (key) => !selected.some((ref) => key === ref.photo),
      )
    ) {
      issue ||= "指定定妆图缺失或与其他参考图重复，请检查选图。";
    }
  }
  if (references.length > 10)
    issue ||= "构图参考图超过 10 张，请减少指定选图。";
  const setup = s.setup;
  const master = plan.shots[set.index];
  const stage = s.stage?.use ? s.stage : undefined;
  const layout = stage?.layout;
  const prev =
    s.continueFrom && plan.shots.find((other) => other.id === s.continueFrom);
  const prompt = JSON.stringify(
    {
      scene: sceneName(s),
      format: plan.format,
      style: plan.style,
      kind: s.kind,
      continuity: s.continuity,
      setContinuity:
        master.continuity !== s.continuity ? master.continuity : undefined,
      frame: s.frame,
      camera: s.camera,
      desc: s.desc,
      setup: {
        lighting: setup?.lighting || master.setup?.lighting,
        angle: setup?.angle,
        composition: setup?.composition,
        cameraGuide: setup?.cameraGuide,
        lens: setup?.lens,
        focus: setup?.focus,
        blocking: setup?.blocking,
        blockingBeat: setup?.blockingBeat,
        initiator: setup?.initiator,
        recipient: setup?.recipient,
        props: setup?.props,
        propContinuity: setup?.propContinuity,
      },
      // Only the director's spatial notes cross the image provider boundary.
      // Neither Blender scripts nor videos belong in a still image request.
      rehearsal: layout?.script
        ? {
            movement: stage?.notes?.movement,
            camera: stage?.notes?.camera,
            beat: stage?.notes?.beat,
          }
        : layout && {
            action: layout.action,
            side: layout.side,
            framing: layout.framing,
            camera: layout.camera,
            gap: layout.gap,
            lead: layout.lead,
            partner: layout.partner,
          },
      cast: actors.map(
        (role) =>
          role && {
            name: role.name,
            intro: role.intro.slice(0, 240),
            mood: s.lines
              .filter((l) => colabOneDramaIsDialogue(l) && l.who === role.id)
              .map((l) => l.mood)
              .filter(Boolean),
          },
      ),
      ...(prev && {
        previous: {
          desc: prev.desc,
          continuity: prev.continuity,
          props: prev.setup?.propContinuity,
        },
      }),
      instruction:
        "只画单镜头的起幅，保留人物轴线、视线、物件归属与手部接触关系。已完成的动作不要重演。不画文字或拼图。",
    },
    (_, value) => (value === "" ? undefined : value),
  );
  return task(
    plan.boards!.shots[s.id],
    {
      kind: "composition",
      key: "composition:" + s.id,
      setKey: set.key,
      index,
      shotId: s.id,
      title: "第 " + (index + 1) + " 镜 · " + (s.title || s.frame),
      prompt,
      references,
      imageRoles,
      usage: colabOneDramaBoardUsage(s),
      issue,
    },
    [set.key, s.continueFrom || "", !!s.excludeCast],
    s.motion && (stage || s.motion.enabled) ? [s.motion.key] : [],
  );
}

// A cut back to a set keeps its spatial reference. Every reverse angle or
// insert still has its own editable composition and approval.
export function colabOneDramaBoardTasks(plan: Plan): Task[] {
  if (!plan.boards) return [];
  const sets = new Map<string, Task>();
  const compositions: Task[] = [];
  for (const [index, shot] of plan.shots.entries()) {
    if (shot.kind === "card") continue;
    const key = sceneKey(shot);
    const set = sets.get(key) ?? sceneTask(plan, shot, index);
    sets.set(key, set);
    compositions.push(compositionTask(plan, shot, index, set));
  }
  return [...sets.values(), ...compositions];
}

// A landing is a separate, opt-in still. It must never replace the approved
// opening image or participate in a routine batch of missing boards.
export function colabOneDramaLanding(
  plan: Plan,
  board: Task,
): Task | undefined {
  if (
    board.kind !== "composition" ||
    board.status !== "approved" ||
    board.landing
  )
    return;
  const shot = plan.shots[board.index];
  if (
    !shot ||
    shot.id !== board.shotId ||
    shot.locked ||
    shot.lastFrame ||
    shot.image
  )
    return;
  const first = shot.firstFrame || board.image;
  const references = [first, ...board.references.filter((id) => id !== first)];
  const imageRoles = [
    "已核对的起始画面，沿用人物、服饰、空间与光线，按本镜动作推进到结束时刻",
    ...board.imageRoles.filter((_, i) => board.references[i] !== first),
  ];
  const coverage = colabOneDramaRefCoverage(shot, plan.roles, plan);
  const issue =
    references.length > 10 ||
    coverage.refs.filter(({ photo }) => references.includes(photo)).length > 7
      ? "首尾帧要留两个名额，请将定妆照减至 7 张以内或拆镜。"
      : "";
  const prompt = JSON.stringify({
    ...JSON.parse(board.prompt),
    instruction:
      "只画本镜结束的那一瞬。核对手腕方向、指尖接触、衣料受力、重心、人物视线、道具最终归属和开合状态。动作未结束时保留当下进度。不要添加下镜动作。",
  });
  return {
    ...board,
    landing: true,
    title: board.title + " · 动作落幅",
    prompt,
    references,
    imageRoles,
    issue,
    image: "",
    status: "missing",
    source: JSON.stringify([
      board.source,
      board.image,
      first,
      coverage.refs,
      prompt,
    ]),
  };
}

// A composition usually constrains the set loosely. Blocking-sensitive shots
// can explicitly use the approved pose at time zero, without a closing pose.
export function colabOneDramaOpeningMode(plan: Plan, task: Task) {
  const s = plan.shots[task.index];
  if (
    task.kind !== "composition" ||
    task.landing ||
    task.status !== "approved" ||
    !s ||
    s.id !== task.shotId ||
    s.locked ||
    s.image ||
    s.lastFrame ||
    s.continueFrom ||
    s.kind === "card"
  )
    return;
  if (!s.firstFrame) return "composition";
  if (s.firstFrame === task.image) return "opening";
}

export function colabOneDramaSetOpening(
  plan: Plan,
  task: Task,
  pin: boolean,
  photos?: Record<string, string>,
) {
  const { live } = current(plan, task);
  const expected = pin ? "composition" : "opening";
  if (
    task.status !== "approved" ||
    colabOneDramaOpeningMode(plan, live) !== expected
  )
    throw new Error("请核对本镜的构图、接拍与首尾帧后再试。");
  if (pin) {
    const image = photos?.[live.image];
    if (photos && !image) throw new Error("构图图片缺失，请重新选图。");
    if (
      plan.roles.some((r) =>
        r.photos.some(
          (id) => id === live.image || (image && photos?.[id] === image),
        ),
      )
    )
      throw new Error("请使用本镜独立构图，不能把角色定妆照固定为起幅。");
  }
  const shot = plan.shots[live.index];
  const updated = { ...shot, views: { ...shot.views } };
  if (pin) updated.firstFrame = live.image;
  else delete updated.firstFrame;
  commitFrames(plan, shot, updated, live);
}

// Recheck after generation before mutating the project.
export function colabOneDramaApplyLanding(
  plan: Plan,
  target: Task,
  last: string,
) {
  const all = colabOneDramaBoardTasks(plan);
  const original = all.find((t) => t.key === target.key);
  const live = original && colabOneDramaLanding(plan, original);
  if (!live || !target.landing || live.source !== target.source)
    throw new Error("分镜或起幅已变化，请重新检查后再补落幅。");
  if (live.issue) throw new Error(live.issue);
  const shot = plan.shots[live.index];
  if (
    !last ||
    all.some((t) => t.image === last) ||
    live.references.includes(last) ||
    plan.roles.some((r) => r.photos.includes(last))
  )
    throw new Error("请使用独立的落幅图，不能与起幅、场景图或定妆照相同。");
  const updated: Shot = { ...shot, lastFrame: last, views: { ...shot.views } };
  if (!shot.continueFrom) updated.firstFrame = live.references[0];
  commitFrames(plan, shot, updated, live);
}

function commitFrames(plan: Plan, shot: Shot, updated: Shot, live: Task) {
  delete updated.direction;
  // An anchor changes the automatic photo budget. Retain the approved
  // wardrobe and identities, without filling empty slots with unrelated poses.
  for (const actor of colabOneDramaRefCoverage(shot, plan.roles, plan).actors) {
    if (!actor.manual)
      updated.views![actor.id] = actor.photos.filter((id) =>
        live.references.includes(id),
      );
  }
  const checked = colabOneDramaBoardTasks({
    ...plan,
    shots: plan.shots.map((s) => (s.id === shot.id ? updated : s)),
  }).find((t) => t.key === live.key)!;
  if (checked.issue) throw new Error(checked.issue);
  Object.assign(shot, updated);
  if (!updated.firstFrame) delete shot.firstFrame;
  delete shot.direction;
  plan.boards!.shots[shot.id] = {
    image: checked.image,
    source: checked.source,
    approved: checked.image,
  };
}

function current(plan: Plan, previous: Task) {
  if (previous.landing) throw new Error("请单独确认落幅图。");
  const tasks = colabOneDramaBoardTasks(plan);
  const live = tasks.find((v) => v.key === previous.key);
  if (!live || live.source !== previous.source || live.image !== previous.image)
    throw new Error("分镜或参考图已变化，请检查当前画板后重试。");
  const scene = live.kind === "scene";
  return {
    tasks,
    live,
    collection: scene ? plan.boards!.sets : plan.boards!.shots,
    id: scene ? live.key : live.shotId,
  };
}
export function colabOneDramaSetBoard(
  plan: Plan,
  previous: Task,
  image: string,
) {
  const { live, tasks, collection, id } = current(plan, previous);
  if (!image) {
    delete collection[id];
    return;
  }
  if (tasks.some((t) => t.key !== live.key && t.image === image))
    throw new Error("空景和每个分镜都需要独立图片，请重新选图。");
  collection[id] = { image, source: live.source };
}
export function colabOneDramaApproveBoard(
  plan: Plan,
  previous: Task,
  approved = true,
) {
  const { live, collection, id } = current(plan, previous);
  if (!live.image) throw new Error("请先上传或生成图片。");
  if (!approved) {
    delete collection[id].approved;
    return;
  }
  if (live.issue) throw new Error(live.issue);
  if (live.status === "stale")
    throw new Error("这张图已过期，请重新生成或上传。");
  collection[id].approved = live.image;
}

export function colabOneDramaBoardIssue(
  plan: Plan,
  photos?: Record<string, string>,
  shotIds?: string[],
) {
  if (!plan.boards) return "";
  const selected = shotIds && new Set(shotIds);
  const sets = new Set(
    plan.shots.filter((s) => !selected || selected.has(s.id)).map(sceneKey),
  );
  const tasks = colabOneDramaBoardTasks(plan);
  const uses = new Map<string, number>();
  const picture = (id: string) => (photos ? photos[id] : id);
  for (const t of tasks) {
    const image = picture(t.image);
    if (image) uses.set(image, (uses.get(image) ?? 0) + 1);
  }
  for (const t of tasks) {
    if (
      selected &&
      (t.kind === "scene" ? !sets.has(t.key) : !selected.has(t.shotId))
    )
      continue;
    const prefix = t.title + "，";
    const image = picture(t.image);
    if (t.issue) return prefix + t.issue;
    if (
      !image ||
      (photos && !/^data:image\/(?:jpeg|png|webp);base64,./.test(image))
    )
      return prefix + "缺少图片，请上传或生成。";
    if ((uses.get(image) ?? 0) > 1)
      return prefix + "请使用独立图片，不能沿用其他镜头的构图或直接套用空景。";
    if (t.status === "stale") return prefix + "图片已过期，请重新生成或上传。";
    if (t.status !== "approved") return prefix + "请先检查并确认图片。";
    if (photos && t.references.some((id) => !photos[id]))
      return prefix + "参考图片缺失，请重新选择。";
  }
  return "";
}

export function colabOneDramaBoardImages(plan: Plan) {
  const images = new Map<string, string>();
  for (const t of colabOneDramaBoardTasks(plan)) {
    if (t.usage === "scene_image" && t.status === "approved")
      images.set(t.shotId, t.image);
  }
  return images;
}
export function colabOneDramaBoardImage(plan: Plan, shot: Shot): string {
  if (
    shot.image ||
    !plan.boards ||
    colabOneDramaBoardUsage(shot) !== "scene_image"
  )
    return shot.image;
  const index = plan.shots.findIndex(
    (s) => sceneKey(s) === sceneKey(shot) && s.kind !== "card",
  );
  if (index < 0) return "";
  const set = sceneTask(plan, plan.shots[index], index);
  const t = compositionTask(plan, shot, index, set);
  return t.status === "approved" ? t.image : "";
}
