export type ColabOneDramaRole = {
  id: string;
  name: string;
  intro: string;
  personality: string;
  photos: string[];
};
export type ColabOneDramaLine = {
  id: string;
  who: string;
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
  image: string;
  firstFrame?: string;
  lastFrame?: string;
  excludeCast?: boolean;
  priority: Record<string, string>;
  locked: boolean;
  take: number;
  seed: number;
  split?: { left: string; right: string; duration: number };
}
export interface ColabOneDramaPlan {
  id: string;
  title: string;
  story: string;
  format: "16:9" | "9:16";
  style: string;
  roles: ColabOneDramaRole[];
  shots: ColabOneDramaShot[];
}
export type ColabOneDramaPass = "draft" | "final" | "trial" | "audition";
export type ColabOneDramaVersion = {
  task: string;
  pass: ColabOneDramaPass;
  plan: ColabOneDramaPlan;
  output?: string;
};
export interface ColabOneDramaProject extends ColabOneDramaPlan {
  selectedTask?: string;
  step: number;
  index: number;
  versions: ColabOneDramaVersion[];
}
export interface ColabOneDramaDesk {
  current: string;
  projects: ColabOneDramaProject[];
  library: ColabOneDramaRole[];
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
    locked: false,
    take: 1,
    seed: colabOneDramaSeed(),
  };
}
export function colabOneDramaSnapshot(p: ColabOneDramaPlan): ColabOneDramaPlan {
  const { id, title, story, style, format, roles, shots } = p;
  return JSON.parse(
    JSON.stringify({ id, title, story, style, format, roles, shots }),
  );
}
export function colabOneDramaMatches(
  a: ColabOneDramaPlan,
  b: ColabOneDramaPlan,
) {
  const edit = (p: ColabOneDramaPlan) =>
    JSON.stringify([p.style, p.format, p.roles, p.shots], (k, v) =>
      ["locked", "split"].includes(k) ? undefined : v,
    );
  return edit(a) === edit(b);
}
export function colabOneDramaCast(s: ColabOneDramaShot) {
  return [...new Set([...s.cast, ...s.lines.map((l) => l.who)])].filter(
    Boolean,
  );
}
export function colabOneDramaFrameCount(s: ColabOneDramaShot) {
  return [s.firstFrame, s.lastFrame, s.image].filter(Boolean).length;
}

export function colabOneDramaFramePrompt(s: ColabOneDramaShot) {
  if (s.firstFrame && s.lastFrame)
    return "在首帧和尾帧之间自然连续地过渡，动作与光线变化连贯。";
  if (s.firstFrame) return "从首帧的构图和状态出发，让画面中的主体自然运动。";
  if (s.lastFrame) return "从合理的前一刻开始，镜头自然落到给定的尾帧。";
  return "";
}

export function colabOneDramaRefs(
  s: ColabOneDramaShot,
  roles: ColabOneDramaRole[],
) {
  const actors = (s.excludeCast ? [] : colabOneDramaCast(s))
    .map((id) => roles.find((r) => r.id === id))
    .filter((r): r is ColabOneDramaRole => !!r);
  const groups = actors.map((r) => {
    const first = s.priority[r.id];
    return first && r.photos.includes(first)
      ? [first, ...r.photos.filter((p) => p !== first)]
      : r.photos;
  });
  const refs: { name: string; photo: string }[] = [];
  const limit = 9 - colabOneDramaFrameCount(s);
  for (
    let i = 0;
    refs.length < limit && groups.some((g) => i < g.length);
    i++
  ) {
    for (const [j, g] of groups.entries()) {
      if (g[i] && refs.length < limit)
        refs.push({ name: actors[j].name, photo: g[i] });
    }
  }
  return refs;
}
export function colabOneDramaAddLine(
  s: ColabOneDramaShot,
  who: string,
  at = s.lines.length,
) {
  if (s.locked || s.kind === "card") return;
  let l = s.lines[at === s.lines.length ? at - 1 : at];
  if (!l || l.text.trim()) {
    if (s.lines.length >= 8)
      throw new Error("这一镜已有 8 句，请插入新分镜继续写。");
    l = { id: colabOneDramaId(), who, text: "", mood: "自然", keep: true };
    s.lines.splice(at, 0, l);
  } else l.who = who;
  if (s.kind === "cutaway" || s.kind === "reaction") s.kind = "shot";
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
  if (kind === "reaction") {
    const who =
      left?.lines[offset]?.who ||
      p.shots[idx + 1]?.lines[0]?.who ||
      p.roles[0]?.id;
    if (who) middle.cast = [who];
  }
  if (kind === "shot")
    middle.cast = left
      ? left.excludeCast
        ? []
        : colabOneDramaCast(left)
      : p.roles.map((r) => r.id);
  if (split) {
    const len = left.lines.length;
    const right: ColabOneDramaShot = {
      ...JSON.parse(JSON.stringify(left)),
      id: colabOneDramaId(),
      seed: colabOneDramaSeed(),
      lines: left.lines.splice(offset),
      split: undefined,
    };
    // An insert splits the timeline, not the meaning of its outer endpoints.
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
    template(a) === template(b)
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
): ColabOneDramaLine[] {
  const items = entries(v);
  if (items.length > 8) throw new Error("单镜台词超过 8 句，请拆成两镜。");
  return items
    .map((l) => ({
      id: colabOneDramaId(),
      who: roleId(l.who, roles),
      text: clean(l.text, 1200),
      mood: clean(l.mood, 100) || "自然",
      keep: false,
    }))
    .filter((l) => l.text);
}
export function colabOneDramaArrange(v: unknown, roles: ColabOneDramaRole[]) {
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
    s.frame = clean(entry.frame, 120) || s.frame;
    s.continuity = clean(entry.continuity, 500);
    s.sound = clean(entry.sound, 500);
    s.seconds = Math.max(
      1,
      Math.min(15, Math.round(Number(entry.seconds) || s.seconds)),
    );
    if (kind !== "cutaway" && kind !== "card") {
      s.cast = Array.isArray(entry.cast)
        ? [...new Set(entry.cast.map((id) => roleId(id, roles)))]
        : [];
      s.lines = colabOneDramaLines(entry.lines, roles);
    }
    return s;
  });
}

// A local, lossless path for users bringing an existing script, including full-width speaker cues.
export function colabOneDramaParse(text: string, roles: ColabOneDramaRole[]) {
  const shots: ColabOneDramaShot[] = [];
  let current: ColabOneDramaShot | undefined;
  for (const row of text.replace(/\r/g, "").split("\n")) {
    const value = row.trim();
    if (!value) {
      current = undefined;
      continue;
    }
    const heading = value.match(
      /^(?:第\s*[一二三四五六七八九十\d]+\s*镜|(?:分镜|镜头|场景)\s*\d+)\s*[：:、.\s]*(.*)/,
    );
    if (!current || heading || current.lines.length >= 8) {
      current = colabOneDramaShot();
      shots.push(current);
      current.title = heading?.[1]?.slice(0, 60) || "镜头 " + shots.length;
      if (heading) continue;
    }
    const cue = value.match(
      /^([^：（(:]{1,60})(?:[（(]([^）)]+)[）)])?\s*[：:]\s*(.+)/,
    );
    const role = roles.find((r) => r.name === cue?.[1]?.trim());
    if (cue && role) {
      current.lines.push({
        id: colabOneDramaId(),
        who: role.id,
        mood: cue[2] || "自然",
        text: cue[3],
        keep: true,
      });
    } else current.desc += (current.desc ? "\n" : "") + value;
  }
  for (const s of shots) {
    s.cast = roles.filter((r) => s.desc.includes(r.name)).map((r) => r.id);
    if (!colabOneDramaCast(s).length) s.cast = roles.map((r) => r.id);
    if (!s.desc) s.desc = "人物自然交谈，注意说话者和听者的视线。";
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

export function colabOneDramaPayload(
  plan: ColabOneDramaPlan,
  quality: "draft" | "final",
  photo: (key: string) => string,
  card: (text: string) => string,
) {
  if (!plan.shots.length) throw new Error("请先编排分镜。");
  const roles = plan.roles;
  const shots = plan.shots.map((s, i) => {
    const prefix = "第 " + (i + 1) + " 镜";
    const direction = s.desc.trim() || colabOneDramaFramePrompt(s);
    if (!direction)
      throw new Error(prefix + "请写画面描述，或加一张首帧、尾帧。");
    if (s.kind === "card" && [...s.desc].length > 80)
      throw new Error(prefix + "的时间字幕请控制在 80 字内。");
    const refs = colabOneDramaRefs(s, roles);
    const assigned = colabOneDramaCast(s).map((id) =>
      roles.find((r) => r.id === id),
    );
    if (assigned.some((r) => !r))
      throw new Error(prefix + "需要重新选择出场角色。");
    const cast = s.excludeCast ? [] : assigned;
    if (
      cast.filter((r) => r?.photos.length).length >
      9 - colabOneDramaFrameCount(s)
    )
      throw new Error(prefix + "出场角色过多，请拆镜以保留每个人的参考图。");
    const castText = cast
      .map(
        (r) =>
          r!.name +
          "（" +
          [r!.intro, r!.personality].filter(Boolean).join("，").slice(0, 200) +
          "）",
      )
      .join("；");
    const visual_prompt =
      (castText ? "出场人物：" + castText + "。\n" : "") +
      (s.excludeCast ? "剧中角色不出镜，对白只作画外音。\n" : "") +
      direction;
    if (visual_prompt.length > 4000)
      throw new Error(prefix + "画面说明太长，请拆镜。");
    return {
      shot_id: s.id,
      kind: s.kind,
      scene: s.scene,
      take: s.take,
      seed: s.seed,
      duration_seconds: s.seconds,
      visual_prompt,
      framing: s.frame,
      camera_motion: s.camera,
      continuity: s.continuity,
      sfx_prompt: s.sound,
      start_keyframe:
        s.kind === "card"
          ? card(s.desc)
          : s.firstFrame
            ? photo(s.firstFrame)
            : "",
      end_keyframe: s.lastFrame ? photo(s.lastFrame) : undefined,
      scene_image: s.image ? photo(s.image) : undefined,
      offscreen: s.excludeCast || undefined,
      cast_images: refs.map((r) => photo(r.photo)),
      cast_image_names: refs.map((r) => r.name),
      dialogues: s.lines
        .filter((l) => l.text.trim())
        .map((l) => ({
          speaker_name: roles.find((r) => r.id === l.who)!.name,
          text_primary: l.text,
          emotion_prompt: l.mood,
          language: /[ぁ-ヿ]/.test(l.text)
            ? "ja"
            : /[a-z]/i.test(l.text) && !/[\u3400-\u9fff]/.test(l.text)
              ? "en"
              : "zh",
        })),
    };
  });
  return {
    project_id: plan.id,
    title: plan.title.trim() || "短剧",
    quality,
    style: plan.style,
    aspect_ratio: plan.format,
    shots,
  };
}
