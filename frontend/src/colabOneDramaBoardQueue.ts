import type { ColabOneDramaBoardTask } from "./colabOneDramaBoards";
import type { ColabOneDramaPlan } from "./colabOneShortDrama";

export type ColabOneBoardProvider = "openai" | "volcengine";

// A queue is fixed at confirmation time. Completing one set never implicitly
// signs off its compositions or starts another round of paid requests.
export function colabOneMissingBoards(tasks: ColabOneDramaBoardTask[]) {
  return tasks.filter(
    (t) =>
      !t.issue &&
      t.usage !== "manual" &&
      (t.status === "missing" || t.status === "stale"),
  );
}

export function colabOneBoardFiles(tasks: ColabOneDramaBoardTask[]) {
  let scene = 0;
  return tasks.map((task) => {
    const plate = task.kind === "scene";
    const number = plate ? ++scene : task.index + 1;
    const name = (plate ? "scene-" : "shot-") + String(number).padStart(2, "0");
    return { name, task };
  });
}

// Require deterministic mapping. A dropped illustration or a skipped title
// card must never shift all subsequent stills by one.
export function colabOneBoardImport<T extends { name: string }>(
  tasks: ColabOneDramaBoardTask[],
  files: T[],
) {
  const matched = new Map<string, T>();
  for (const file of files) {
    const stem = /^(scene|shot)[-_](\d{1,3})\.(png|jpe?g|webp)$/i.exec(
      file.name,
    );
    if (!stem)
      throw new Error(
        "请按 scene-01 或 shot-01 命名图片，无法识别 " + file.name,
      );
    const name =
      stem[1].toLowerCase() + "-" + String(Number(stem[2])).padStart(2, "0");
    if (matched.has(name))
      throw new Error(name + " 有多张同名图片，请只保留一张。");
    matched.set(name, file);
  }
  const ordered = colabOneBoardFiles(tasks).flatMap(({ name, task }) => {
    const file = matched.get(name);
    if (!file) return [];
    matched.delete(name);
    return [{ task, file }];
  });
  if (matched.size)
    throw new Error(
      "本集没有与 " + [...matched.values()][0].name + " 对应的场景或分镜。",
    );
  return ordered;
}

export function colabOneBoardRequest(
  task: ColabOneDramaBoardTask,
  provider: ColabOneBoardProvider,
  format: ColabOneDramaPlan["format"],
  photos: Record<string, string>,
  note = "",
) {
  if (task.issue) throw new Error(task.issue);
  const ids = [...task.references];
  const image_roles = [...task.imageRoles];
  if (ids.length !== image_roles.length || ids.length > 10)
    throw new Error("参考图和用途需一一对应，最多 10 张。");
  // Single-image revisions may use the previous still. Never trade an
  // actor's identity, wardrobe or a setting for a revision slot.
  const revision = note.trim();
  if (revision && task.image && !ids.includes(task.image)) {
    if (ids.length >= 10)
      throw new Error(
        "当前已有 10 张参考图，请先减少参考图，或清空修改要求重新生成。",
      );
    ids.push(task.image);
    image_roles.push(task.kind === "scene" ? "场景调整原稿" : "构图调整原稿");
  }
  const images = ids.map((key, i) => {
    const image = photos[key];
    if (!image || !/^data:image\/(?:jpeg|png|webp);base64,/.test(image))
      throw new Error(
        "找不到有效的「" + image_roles[i] + "」参考图，请重新导入。",
      );
    return image;
  });
  const input = revision
    ? JSON.stringify({ ...JSON.parse(task.prompt), revision })
    : task.prompt;
  return {
    provider,
    mode: task.landing ? "landing" : task.kind,
    aspect_ratio: format,
    input,
    images,
    image_roles,
  };
}

export async function colabOneDrawDramaBoards(
  queue: readonly ColabOneDramaBoardTask[],
  run: {
    current: (key: string) => ColabOneDramaBoardTask | undefined;
    stop: () => boolean;
    draw: (task: ColabOneDramaBoardTask, index: number) => Promise<string>;
    save: (task: ColabOneDramaBoardTask, result: string) => void;
  },
) {
  let completed = 0;
  for (const task of queue) {
    if (run.stop()) break;
    function check() {
      const current = run.current(task.key);
      if (
        !current ||
        current.source !== task.source ||
        current.image !== task.image ||
        current.status !== task.status ||
        current.issue
      )
        throw new Error(task.title + " 的资料已变化，请重新核对。");
      return current;
    }
    const result = await run.draw(check(), completed);
    // An in-flight response can only be applied to the same version.
    run.save(check(), result);
    completed++;
  }
  return completed;
}
