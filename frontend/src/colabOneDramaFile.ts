import { colabOneStageRead } from "./colabOneDramaStage";
import { colabOneDramaMotionData } from "./colabOneDramaMotion";
import {
  colabOneDramaMusic,
  colabOneDramaMusicPlan,
} from "./colabOneDramaMusic";
import {
  colabOneDramaId,
  colabOneDramaSetupFields,
  colabOneDramaDirection,
  colabOneDramaMatches,
  colabOneDramaProject,
  colabOneDramaSnapshot,
  colabOneDramaVersionKey,
  type ColabOneDramaProject,
  type ColabOneDramaLink,
  type ColabOneDramaShot,
  type ColabOneDramaVersion,
} from "./colabOneShortDrama";

const format = "colabone.short-drama.v1";
const cutKeys = ["final", "sr1080", "h3_1080", "draft"] as const;
export const COLABONE_DRAMA_FILE_BYTES = 192 * 1024 * 1024;
const validID = /^[a-zA-Z0-9_-]{1,64}$/;

function check(value: unknown): asserts value {
  if (!value) throw new Error("工程文件不完整或格式不支持，原剧集未改变。");
}
function text(v: unknown, max = 4000) {
  check(typeof v === "string" && v.length <= max);
  return v;
}
function id(value: unknown) {
  check(
    typeof value === "string" &&
      validID.test(value) &&
      !Object.hasOwn(Object.prototype, value),
  );
  return value;
}
function whole(v: unknown, min: number, max: number) {
  check(typeof v === "number" && Number.isInteger(v) && v >= min && v <= max);
  return v;
}
function rows(v: unknown, max: number): unknown[] {
  check(Array.isArray(v) && v.length <= max);
  return v;
}
function record(v: unknown): Record<string, unknown> {
  check(!!v && typeof v === "object" && !Array.isArray(v));
  return v as Record<string, unknown>;
}

// Only ship this cut, its photos and optional links to videos in the current library.
// No API profiles, upload handles, unrelated library entries or earlier drafts.
export function colabOneDramaFile(
  project: ColabOneDramaProject,
  photos: Record<string, string>,
) {
  const plan = colabOneDramaSnapshot(project);
  const keys = new Set(plan.roles.flatMap((r) => r.photos));
  for (const s of plan.shots)
    for (const key of [s.firstFrame, s.lastFrame, s.image, s.motion?.key])
      if (key) keys.add(key);
  const links: Record<string, string> = {};
  const mixes: ColabOneDramaLink[] = [];
  // Keep one local-library link per soundtrack and delivery. links remains
  // readable in older clients, which can only show the latest take.
  function add(link: ColabOneDramaLink) {
    const { key, output, scoreMode = "off", scoreCues, reuseDraftAudio } = link;
    if (mixes.some((m) => m.key === key && m.scoreMode === scoreMode)) return;
    links[key] ??= output;
    mixes.push({ key, output, scoreMode, scoreCues, reuseDraftAudio });
  }
  for (const v of project.versions) {
    const key = colabOneDramaVersionKey(v);
    if (
      key !== "trial" &&
      key !== "audition" &&
      v.output &&
      colabOneDramaMatches(v.plan, plan)
    )
      add({
        key,
        output: v.output,
        scoreMode: v.scoreMode,
        reuseDraftAudio: v.reuseDraftAudio,
        // The editor may already contain a different, unrendered score.
        scoreCues:
          v.scoreMode === "auto"
            ? (v.scoreCues ?? colabOneDramaMusicPlan(v.plan).cues)
            : undefined,
      });
  }
  const pending = project.pendingLinks;
  if (pending && colabOneDramaMatches(pending.plan, plan)) {
    for (const link of pending.mixes ?? []) add(link);
    for (const key of cutKeys) {
      const output = pending.ids[key];
      if (output && !pending.mixes?.some((m) => m.output === output))
        add({ key, output });
    }
  }
  for (const [i, shot] of plan.shots.entries()) {
    if (shot.stage) {
      try {
        colabOneStageRead(shot.stage);
      } catch (e) {
        throw new Error(
          "第 " +
            (i + 1) +
            " 镜，" +
            (e instanceof Error ? e.message : String(e)),
        );
      }
    }
    if (shot.direction && !colabOneDramaDirection(shot, plan))
      delete shot.direction;
  }
  let size = 0;
  const media: Record<string, string> = {};
  for (const key of keys) {
    const url = photos[id(key)];
    check(url);
    size += url.length;
    if (size > COLABONE_DRAMA_FILE_BYTES)
      throw new Error("工程较大，请减少未使用的参考照后再导出。");
    media[key] = url;
  }
  const file = new Blob(
    [JSON.stringify({ format, plan, media, links, mixes })],
    {
      type: "application/json",
    },
  );
  if (file.size > COLABONE_DRAMA_FILE_BYTES)
    throw new Error("工程较大，请减少未使用的参考照后再导出。");
  return file;
}

export async function colabOneOpenDramaFile(
  file: Blob,
  existingIds: Set<string>,
  outputs: { id: string; task_id?: string }[],
) {
  if (file.size > COLABONE_DRAMA_FILE_BYTES)
    throw new Error("请打开小于 192 MB 的短剧工程。");
  const data = record(JSON.parse(await file.text()));
  check(data.format === format);
  const raw = record(data.plan);
  const source = record(data.media);
  const mapping = new Map<string, string>();
  const photos: Record<string, string> = {};
  // Remap immutable photo keys even for a second import of the same project.
  function photo(v: unknown) {
    const key = id(v);
    let result = mapping.get(key);
    if (!result) {
      const url = source[key];
      check(
        typeof url === "string" &&
          url.length <= 34 * 1024 * 1024 &&
          /^data:image\/(jpeg|png|webp);base64,[a-zA-Z0-9+/]+=*$/.test(url),
      );
      result = colabOneDramaId();
      mapping.set(key, result);
      photos[result] = url;
    }
    return result;
  }
  const videos = new Map<string, string>();
  function motionKey(v: unknown) {
    const key = id(v);
    const url = source[key];
    check(colabOneDramaMotionData(url));
    const fresh = videos.get(key) ?? colabOneDramaId();
    videos.set(key, fresh);
    photos[fresh] = url;
    return fresh;
  }
  const project = colabOneDramaProject();
  const original = id(raw.id);
  if (!existingIds.has(original)) project.id = original;
  // Give duplicate imports their own local edits while preserving the render
  // cache key used to find the matching draft audio and unchanged takes.
  const renderId =
    raw.sourceProjectId === undefined ? original : id(raw.sourceProjectId);
  if (renderId !== project.id) project.sourceProjectId = renderId;
  project.story = text(raw.story, 48000);
  project.title = text(raw.title, 120);
  project.style = text(raw.style, 400);
  if ((raw.autoCamera ?? raw.suspenseCamera) === true)
    project.autoCamera = true;
  if (raw.scoreMode === "off" || raw.scoreMode === "auto")
    project.scoreMode = raw.scoreMode;
  check(raw.format === "16:9" || raw.format === "9:16");
  project.format = raw.format;
  const actors = new Map<string, string>();
  const names = new Set<string>();
  project.roles = rows(raw.roles, 256).map((item) => {
    const r = record(item);
    const old = id(r.id);
    const name = text(r.name, 50);
    check(name.trim() && !actors.has(old) && !names.has(name));
    const fresh = colabOneDramaId();
    names.add(name);
    actors.set(old, fresh);
    const pictures = rows(r.photos, 4096).map(photo);
    const photoLabels: Record<string, string> = {};
    if (r.photoLabels) {
      for (const [key, value] of Object.entries(record(r.photoLabels))) {
        const fresh = mapping.get(id(key));
        if (fresh && pictures.includes(fresh))
          photoLabels[fresh] = text(value, 240);
      }
    }
    return {
      id: fresh,
      name,
      intro: text(r.intro),
      personality: text(r.personality, 500),
      photos: pictures,
      ...(Object.keys(photoLabels).length && { photoLabels }),
    };
  });
  function actor(v: unknown) {
    const result = actors.get(id(v));
    check(result);
    return result;
  }
  const shots = new Set<string>();
  project.shots = rows(raw.shots, 64).map((item) => {
    const s = record(item);
    const key = id(s.id);
    check(!shots.has(key));
    shots.add(key);
    const kind = s.kind;
    check(
      kind === "shot" ||
        kind === "reaction" ||
        kind === "cutaway" ||
        kind === "card",
    );
    const priority: Record<string, string> = {};
    for (const [key, pic] of Object.entries(record(s.priority))) {
      const selected = mapping.get(id(pic));
      if (
        selected &&
        actors.has(key) &&
        project.roles.some(
          (role) => role.id === actor(key) && role.photos.includes(selected),
        )
      )
        priority[actor(key)] = selected;
    }
    const shot: ColabOneDramaShot = {
      id: key,
      title: text(s.title, 120),
      kind,
      desc: text(s.desc),
      seconds: whole(s.seconds, 1, 15),
      frame: text(s.frame, 160),
      camera: text(s.camera, 240),
      scene: text(s.scene, 300),
      continuity: text(s.continuity, 600),
      sound: text(s.sound, 600),
      cast: rows(s.cast, 256).map(actor),
      lines: rows(s.lines, 8).map((raw) => {
        const line = record(raw);
        return {
          id: colabOneDramaId(),
          who: actor(line.who),
          text: text(line.text, 1200),
          mood: text(line.mood, 240),
          keep: line.keep === true,
        };
      }),
      image: s.image ? photo(s.image) : "",
      firstFrame: s.firstFrame ? photo(s.firstFrame) : undefined,
      lastFrame: s.lastFrame ? photo(s.lastFrame) : undefined,
      excludeCast: s.excludeCast === true,
      priority,
      locked: s.locked === true,
      seed: whole(s.seed, 0, 2147483647),
      take: whole(s.take, 1, 999),
    };
    if (s.motion !== undefined) {
      const motion = record(s.motion);
      check(kind !== "card" && typeof motion.enabled === "boolean");
      shot.motion = {
        key: motionKey(motion.key),
        label: text(motion.label, 160),
        source: text(motion.source, 64000),
        enabled: motion.enabled,
        ...(motion.generated === true && { generated: true }),
      };
    }
    if (s.stage !== undefined) {
      check(kind !== "card");
      shot.stage = colabOneStageRead(s.stage);
    }
    if (shot.motion?.generated) check(shot.stage);
    if (s.beatRange !== undefined) {
      const [a, b] = rows(s.beatRange, 2);
      const start = whole(a, 10, 86);
      shot.beatRange = [start, whole(b, start + 4, 90)];
    }
    const music = colabOneDramaMusic(s.music);
    if (music) shot.music = music;
    if (s.views) {
      for (const [key, pics] of Object.entries(record(s.views))) {
        if (!actors.has(key)) continue;
        const role = project.roles.find((r) => r.id === actor(key))!;
        const valid = rows(pics, 9)
          .map((k) => mapping.get(id(k)))
          .filter((k): k is string => !!k && role.photos.includes(k));
        if (valid.length) (shot.views ??= {})[role.id] = [...new Set(valid)];
      }
    }
    if (s.setup) {
      const setup = record(s.setup);
      for (const field of Object.keys(
        colabOneDramaSetupFields,
      ) as (keyof typeof colabOneDramaSetupFields)[]) {
        if (setup[field]) (shot.setup ??= {})[field] = text(setup[field], 400);
      }
    }
    if (s.memo) shot.memo = text(s.memo, 1000);
    if (s.review === "retain" || s.review === "retake") shot.review = s.review;
    if (s.split) {
      const split = record(s.split);
      shot.split = {
        left: id(split.left),
        right: id(split.right),
        duration: whole(split.duration, 1, 15),
      };
    }
    if (s.direction) {
      const prepared = record(s.direction);
      if (typeof prepared.source === "string") {
        const checked = colabOneDramaDirection(shot, project, prepared);
        if (checked) shot.direction = checked;
      }
    }
    return shot;
  });
  const links = record(data.links || {});
  const ids: Partial<Record<(typeof cutKeys)[number], string>> = {};
  for (const pass of cutKeys) {
    if (!links[pass]) continue;
    const link = id(links[pass]);
    check(!Object.values(ids).includes(link));
    ids[pass] = link;
  }
  if (project.shots.length && Object.keys(ids).length) {
    const mixes: ColabOneDramaLink[] = [];
    for (const item of rows(data.mixes ?? [], cutKeys.length * 2)) {
      const m = record(item);
      const key = cutKeys.find((k) => k === m.key);
      const output = id(m.output);
      check(
        key && ids[key] && (m.scoreMode === "auto" || m.scoreMode === "off"),
      );
      check(
        !mixes.some(
          (v) =>
            v.output === output ||
            (v.key === key && v.scoreMode === m.scoreMode),
        ),
      );
      check(
        output === ids[key] ||
          (mixes.some((v) => v.key === key) &&
            !Object.values(ids).includes(output)),
      );
      const mix: ColabOneDramaLink = { key, output, scoreMode: m.scoreMode };
      if (typeof m.reuseDraftAudio === "boolean")
        mix.reuseDraftAudio = m.reuseDraftAudio;
      if (mix.scoreMode === "auto" && m.scoreCues) {
        let last = 0;
        mix.scoreCues = rows(m.scoreCues, project.shots.length).map((row) => {
          const cue = colabOneDramaMusic(row);
          const start = whole(
            record(row).start,
            last + 1,
            project.shots.length,
          );
          check(cue && (last > 0 || start === 1));
          last = start;
          return { start, ...cue };
        });
        check(mix.scoreCues.length);
      }
      mixes.push(mix);
    }
    project.pendingLinks = { plan: colabOneDramaSnapshot(project), ids, mixes };
    colabOneRestoreDramaLinks(project, outputs);
  }
  project.step = project.shots.length || project.story ? 1 : 0;
  return { project, photos };
}

// The library can arrive after opening a local file. Only bind a known output
// to the imported cut, even if the user has already edited the current cut.
export function colabOneRestoreDramaLinks(
  project: ColabOneDramaProject,
  outputs: { id: string; task_id?: string }[],
) {
  const pending = project.pendingLinks;
  if (!pending) return;
  for (const pass of cutKeys) {
    const link = pending.ids[pass];
    if (!link) continue;
    const mixes = (pending.mixes ?? []).filter((m) => m.key === pass);
    if (!mixes.length) mixes.push({ key: pass, output: link });
    delete pending.ids[pass];
    for (const mix of mixes) {
      const output = outputs.find((o) => o.id === mix.output);
      if (!output) {
        pending.ids[pass] ??= mix.output;
        continue;
      }
      const version: ColabOneDramaVersion = {
        task: output.task_id || output.id,
        output: output.id,
        pass: pass === "draft" ? "draft" : "final",
        ...(pass === "sr1080" || pass === "h3_1080" ? { delivery: pass } : {}),
        scoreMode: mix.scoreMode,
        scoreCues: mix.scoreCues,
        reuseDraftAudio: mix.reuseDraftAudio,
        plan: pending.plan,
      };
      project.versions.push(version);
      pending.mixes = pending.mixes?.filter((m) => m.output !== mix.output);
    }
  }
  if (!Object.keys(pending.ids).length) delete project.pendingLinks;
}
