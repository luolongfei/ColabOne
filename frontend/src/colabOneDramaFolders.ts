import type {
  ColabOneDramaPlan,
  ColabOneDramaRole,
} from "./colabOneShortDrama";

type ColabOneDramaFolder = {
  name: string;
  intro: string;
  personality: string;
  files: File[];
  full?: File;
  portrait?: File;
};

const isImage = (f: File) => /\.(png|jpe?g|webp)$/i.test(f.name);
type ColabOnePhotoPath = Pick<File, "webkitRelativePath" | "name">;
const pathOf = (f: ColabOnePhotoPath) =>
  (f.webkitRelativePath || f.name).replaceAll("\\", "/");
const dirOf = (f: File) => pathOf(f).slice(0, -f.name.length);
const text = (v: unknown) => (typeof v === "string" ? v.trim() : "");
export function colabOneDramaPhotoLabel(
  file: ColabOnePhotoPath,
  actor: string,
) {
  const parts = pathOf(file).split("/");
  const base = parts.pop()!.replace(/\.(png|jpe?g|webp)$/i, "");
  const group = parts.length > 1 ? parts.at(-1) : "";
  const clean = (v: string) => v.replace(/^\d+[-_ ]+/, "").trim();
  const label = clean(base);
  return [
    clean(group || ""),
    label.startsWith(actor + "-")
      ? label.slice(actor.length + 1)
      : label || base,
  ]
    .filter(Boolean)
    .join(" / ")
    .slice(0, 240);
}

// Select representative views ahead of turntable repeats, details and accessories.
// A manifest can only identify images in the user's selection, never a URL or disk path.
function priority(path: string) {
  if (/全身造型/.test(path)) return 1;
  if (/头部.*正面/.test(path)) return 2;
  if (/头部.*前45/.test(path)) return 3;
  if (/表情.*(浅笑|露齿笑)/.test(path)) return 4;
  if (/全身.*正面/.test(path)) return 5;
  if (/表情.*自然张口/.test(path)) return 6;
  if (/头部.*侧90/.test(path)) return 7;
  return 8;
}

export async function colabOneDramaFolders(
  files: File[],
): Promise<ColabOneDramaFolder[]> {
  const images = files.filter(isImage);
  if (!images.length)
    throw new Error("文件夹里没有找到 JPG、PNG 或 WebP 照片。");
  const manifests = files.filter(
    (f) => f.name.toLowerCase() === "profile.json",
  );
  const folders = new Map<string, File | undefined>(
    manifests.map((file) => [dirOf(file), file]),
  );
  if (!manifests.length) {
    // Plain galleries can be a single actor or one named subfolder per actor.
    // Keep the usual angle and expression sets together for a single person.
    const root = pathOf(images[0]).split("/").slice(0, -1)[0];
    const names = new Set(images.map((file) => dirOf(file).split("/")[1]));
    const multiple =
      names.size > 1 &&
      [...names].every(
        (name) =>
          name &&
          !/^(?:\d+[-_ ]*)?(?:头部|全身|表情|正面|侧面|背面|细节|原始定妆|front|back|side|profile|expressions)/i.test(
            name,
          ),
      );
    if (multiple)
      for (const name of names) folders.set(root + "/" + name + "/", undefined);
    else folders.set(root ? root + "/" : "", undefined);
  }
  const groups = new Map([...folders.keys()].map((dir) => [dir, [] as File[]]));
  for (const image of images) {
    let dir = dirOf(image);
    while (!groups.has(dir) && dir)
      dir = dir.slice(0, dir.lastIndexOf("/", dir.length - 2) + 1);
    groups.get(dir)?.push(image);
  }
  const result: ColabOneDramaFolder[] = [];
  for (const [dir, manifest] of folders) {
    const group = groups.get(dir);
    if (!group?.length) continue;
    const folder = dir.split("/").at(-2) || "新角色";
    let data: Record<string, unknown> = {};
    if (manifest)
      try {
        if (manifest.size > 2 * 1024 * 1024) throw new Error();
        data = JSON.parse(await manifest.text());
        if (!data || typeof data !== "object" || Array.isArray(data))
          throw new Error();
      } catch {
        throw new Error(
          "无法读取「" + folder + "」的 profile.json，请检查角色资料。",
        );
      }
    const relative = (f: File) => pathOf(f).slice(dir.length);
    const portrait =
      group.find((f) => relative(f) === data.cover) ||
      group.find((f) => /选定肖像|^肖像\.|^portrait\./i.test(f.name));
    const full = group.find((f) =>
      /全身造型|^全身\.|^full[-_ ]?body\./i.test(f.name),
    );
    const rank = (f: File) =>
      f === portrait ? 0 : f === full ? 1 : priority(relative(f));
    group.sort(
      (a, b) =>
        rank(a) - rank(b) ||
        relative(a).localeCompare(relative(b), "zh", { numeric: true }),
    );
    result.push({
      name: (text(data.name) || folder).slice(0, 50),
      intro: [
        typeof data.age === "number" &&
        Number.isInteger(data.age) &&
        data.age > 0
          ? data.age + " 岁"
          : "",
        text(data.notes),
      ]
        .filter(Boolean)
        .join("。")
        .slice(0, 2000),
      personality: text(data.personality).slice(0, 500),
      files: group,
      full,
      portrait,
    });
  }
  if (!result.length) throw new Error("角色资料旁没有可用的定妆照。");
  return result;
}

// Keep exact matches on their original immutable keys. A photographer may
// have retained some of the views explicitly selected for individual shots.
export function colabOneDramaCostume(
  current: ColabOneDramaRole,
  incoming: ColabOneDramaRole,
  photos: Record<string, string>,
  imported: Record<string, string>,
) {
  const currentKeys = new Set(current.photos);
  if (
    !incoming.photoLabels &&
    current.photos.length === incoming.photos.length &&
    incoming.photos.every((key) => currentKeys.has(key))
  )
    return;
  const existing = new Map<string, string[]>();
  for (const key of current.photos) {
    const url = photos[key];
    if (!url) continue;
    if (!existing.has(url)) existing.set(url, []);
    existing.get(url)!.push(key);
  }
  const keys = incoming.photos.map(
    (key) => existing.get(imported[key])?.shift() ?? key,
  );
  if (
    keys.length === current.photos.length &&
    keys.every(
      (key, i) =>
        currentKeys.has(key) &&
        (current.photoLabels?.[key] ||
          !incoming.photoLabels?.[incoming.photos[i]]),
    )
  )
    return;
  const photoLabels: Record<string, string> = {};
  keys.forEach((key, i) => {
    const label =
      incoming.photoLabels?.[incoming.photos[i]] || current.photoLabels?.[key];
    if (label) photoLabels[key] = label;
  });
  return {
    ...current,
    photos: keys,
    photoLabels: Object.keys(photoLabels).length ? photoLabels : undefined,
    intro: incoming.intro || current.intro,
    personality: current.personality || incoming.personality,
  };
}

export function colabOneDramaReplaceCostume(
  plan: ColabOneDramaPlan,
  role: ColabOneDramaRole,
) {
  const index = plan.roles.findIndex((r) => r.id === role.id);
  if (index < 0) throw new Error("本剧中找不到要换定妆的角色。");
  const previous = plan.roles[index];
  plan.roles[index] = role;
  for (const shot of plan.shots) {
    if (!role.photos.includes(shot.priority[role.id]))
      delete shot.priority[role.id];
    if (shot.views?.[role.id]) {
      const kept = shot.views[role.id].filter((k) => role.photos.includes(k));
      if (kept.length) shot.views[role.id] = kept;
      else delete shot.views[role.id];
    }
    // Prepared directions can describe the old face or outfit even when the
    // editable biography was empty. Keep the user's actual dialogue and edit.
    if (
      (shot.cast.includes(role.id) ||
        shot.lines.some((l) => l.who === role.id)) &&
      (previous.photos.length !== role.photos.length ||
        previous.photos.some((key) => !role.photos.includes(key)))
    )
      delete shot.direction;
  }
}
