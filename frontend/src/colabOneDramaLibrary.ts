import { computed, ref, shallowRef } from "vue";
import {
  ColabOneDesktop,
  type ColabOneDramaCatalog,
  type ColabOneDramaCatalogRole,
} from "./colabOneBridge";
import {
  colabOneDeleteAnimeCast,
  colabOneListAnimeCast,
  colabOneGetAnimeCastAsset,
  isColabOneDesktopRuntime,
} from "./api";
import type { ColabOneAnimeCastRecord } from "./types";
import {
  colabOneDramaId,
  type ColabOneDramaDesk,
  type ColabOneDramaRole,
} from "./colabOneShortDrama";
import { colabOneDramaPhotoLabel } from "./colabOneDramaFolders";

export type ColabOneDramaLibraryOrigin = "定妆库" | "本机" | "漫剧工坊";
export interface ColabOneDramaEntry {
  role: ColabOneDramaRole;
  origin: ColabOneDramaLibraryOrigin;
  preview?: string;
  animeCastId?: string;
  canDeleteSource?: boolean;
}

// Portable projects used to keep their actors exclusively in the project.
// Give those actors a separate reusable copy without changing previous choices.
export function colabOneKeepDramaCast(
  desk: ColabOneDramaDesk,
  roles: ColabOneDramaRole[],
) {
  const ids = new Set(desk.library.map((r) => r.id));
  const names = new Set(desk.library.map((r) => r.name));
  for (const r of roles) {
    if (ids.has(r.id) || names.has(r.name)) continue;
    desk.library.push(JSON.parse(JSON.stringify(r)));
    ids.add(r.id);
    names.add(r.name);
  }
}

export function colabOneLinkedDramaRole(
  item: ColabOneDramaCatalogRole,
): ColabOneDramaRole {
  const notes = item.notes.trim();
  const intro = [
    item.age > 0 ? item.age + " 岁" : "",
    item.heightCm > 0 && !notes.includes(String(item.heightCm))
      ? item.heightCm + " cm"
      : "",
    notes,
  ]
    .filter(Boolean)
    .join("。")
    .slice(0, 2000);
  return {
    id: item.id,
    name: item.name,
    intro,
    personality: item.personality.trim().slice(0, 500),
    photos: item.photos.map((p) => p.id),
    photoLabels: Object.fromEntries(
      item.photos.map((p) => [
        p.id,
        colabOneDramaPhotoLabel(
          {
            name: p.label.split("/").at(-1)!,
            webkitRelativePath: item.name + "/" + p.label,
          },
          item.name,
        ),
      ]),
    ),
  };
}

export function colabOneSameDramaGallery(
  a: ColabOneDramaRole,
  b: ColabOneDramaRole,
) {
  if (
    a.name !== b.name ||
    !a.photos.length ||
    a.photos.length !== b.photos.length
  )
    return false;
  if (a.photos.every((k, i) => k === b.photos[i])) return true;
  if (!a.photoLabels || !b.photoLabels || a.id === b.id) return false;
  // A portable archive remaps all keys. Only merge complete sets with the
  // same labelled views, never infer identity from one portrait.
  if (a.photos.length < 2) return false;
  const labels = new Set(a.photos.map((k) => a.photoLabels?.[k]));
  return (
    labels.size === a.photos.length &&
    !labels.has(undefined) &&
    b.photos.every((k) => labels.delete(b.photoLabels?.[k]))
  );
}

// Canonical library order must never depend on who appears in the current shot.
export function colabOneDramaEntries(
  linked: ColabOneDramaRole[],
  local: ColabOneDramaRole[],
  anime: ColabOneDramaEntry[],
  hidden: readonly string[] = [],
  linkedDeletable?: ReadonlySet<string>,
) {
  const removed = new Set(hidden);
  const animeById = new Map(
    anime.map((item) => [item.role.id, item.animeCastId]),
  );
  const activeLinked = linked.filter((role) => !removed.has(role.id));
  const entries: ColabOneDramaEntry[] = activeLinked.map((role) => ({
    role,
    origin: "定妆库",
    canDeleteSource: linkedDeletable?.has(role.id) ?? false,
  }));
  // Imported project files use fresh local IDs. Match equivalent labelled
  // galleries without losing actors who happen to share a display name.
  for (const role of local)
    if (
      !activeLinked.some(
        (r) => r.id === role.id || colabOneSameDramaGallery(r, role),
      )
    ) {
      const animeCastId = animeById.get(role.id);
      entries.push({
        role,
        origin: "本机",
        ...(animeCastId ? { animeCastId, canDeleteSource: true } : {}),
      });
    }
  for (const item of anime)
    if (!removed.has(item.role.id) && !local.some((r) => r.id === item.role.id))
      entries.push(item);
  return entries;
}

export function colabOneDramaLibrary(
  library: () => ColabOneDramaRole[],
  photos: Record<string, string>,
  share: boolean,
  hidden: () => readonly string[] = () => [],
) {
  const desktop = !share && isColabOneDesktopRuntime();
  const linked = ref(false),
    loading = ref(false),
    warning = ref(""),
    animeWarning = ref("");
  const source = shallowRef<ColabOneDramaRole[]>([]);
  const linkedDeletable = shallowRef<ReadonlySet<string>>(new Set());
  const anime = shallowRef<ColabOneDramaEntry[]>([]);
  const entries = computed(() =>
    colabOneDramaEntries(
      source.value,
      library(),
      anime.value,
      hidden(),
      linkedDeletable.value,
    ),
  );
  const hiddenCount = computed(() => {
    const removed = new Set(hidden());
    if (!removed.size) return 0;
    const localIds = new Set(library().map((r) => r.id));
    let count = 0;
    for (const r of source.value) if (removed.has(r.id)) count++;
    for (const item of anime.value)
      if (removed.has(item.role.id) && !localIds.has(item.role.id)) count++;
    return count;
  });
  const pending = new Map<string, Promise<void>>();
  const animeImages = new Map<string, () => Promise<string>>();
  let generation = 0;
  let stopped = false;
  let animeRequest = 0;
  function close() {
    stopped = true;
    generation++;
  }
  function fetchImage(id: string) {
    if (photos[id]) return Promise.resolve();
    const current = pending.get(id);
    if (current) return current;
    const task = (async () => {
      const read = animeImages.get(id);
      const url = read
        ? await read()
        : desktop && id.startsWith("ref_")
          ? await ColabOneDesktop.dramaLibraryPhoto(id)
          : "";
      if (!/^data:image\/(?:jpeg|webp|png);base64,/.test(url))
        throw new Error("照片不可用，请刷新角色库。");
      if (!stopped) photos[id] = url;
    })().finally(() => pending.delete(id));
    pending.set(id, task);
    return task;
  }
  async function load(
    keys: string[],
    cancel: () => boolean,
    progress?: (done: number) => void,
  ) {
    let next = 0,
      done = 0,
      failed = false;
    async function worker() {
      while (!stopped && !cancel() && !failed && next < keys.length) {
        const id = keys[next++];
        try {
          await fetchImage(id);
        } catch (e) {
          failed = true;
          throw e;
        }
        progress?.(++done);
      }
    }
    // Wait for siblings to drain before breaking out of busy state.
    const jobs = await Promise.allSettled(
      Array.from({ length: Math.min(4, keys.length) }, worker),
    );
    const error = jobs.find((j) => j.status === "rejected");
    if (error) throw error.reason;
    return done === keys.length && !cancel() && !stopped;
  }
  function applyCatalog(catalog: ColabOneDramaCatalog, epoch: number) {
    linked.value = catalog.linked;
    source.value = catalog.roles.map(colabOneLinkedDramaRole);
    linkedDeletable.value = new Set(
      catalog.roles.filter((r) => r.canDelete).map((r) => r.id),
    );
    warning.value = "";
    if (catalog.skipped)
      warning.value = catalog.skipped + " 份角色资料无法读取，请检查定妆库。";
    else if (catalog.linked && !catalog.roles.length)
      warning.value = "关联的定妆库里还没有可用角色。";
    // Covers first. Each unavailable photo fails independently.
    const queue = source.value.map((r) => r.photos[0]);
    const worker = async () => {
      while (epoch === generation && queue.length) {
        try {
          await fetchImage(queue.shift()!);
        } catch {
          if (epoch === generation)
            warning.value = "部分封面无法读取，请检查定妆库后刷新。";
        }
      }
    };
    void Promise.all(Array.from({ length: Math.min(queue.length, 4) }, worker));
  }
  async function scan(action: "list" | "pick" | "unlink" = "list") {
    if (!desktop || loading.value) return;
    const epoch = ++generation;
    loading.value = true;
    warning.value = "";
    let catalog: ColabOneDramaCatalog | undefined;
    try {
      catalog = await ColabOneDesktop.dramaLibrary(action);
      if (stopped || catalog?.cancelled || !catalog) return;
    } catch (e) {
      if (action === "list") {
        source.value = [];
        linkedDeletable.value = new Set();
      }
      warning.value =
        e instanceof Error ? e.message : "定妆库不可用，请检查文件夹后重试。";
      return;
    } finally {
      loading.value = false;
    }
    applyCatalog(catalog, epoch);
  }
  function applyAnimeRecords(records: ColabOneAnimeCastRecord[]) {
    animeImages.clear();
    anime.value = records
      .filter((r) => r.category === "character")
      .map((r) => {
        const ids = r.images.map((pic) => {
          const key =
            pic.sha256 && /^[a-f0-9]{64}$/.test(pic.sha256)
              ? "anime_" + pic.sha256.slice(0, 48)
              : colabOneDramaId();
          animeImages.set(
            key,
            async () =>
              pic.data_url ||
              (await colabOneGetAnimeCastAsset(r.id, pic.filename)).data_url,
          );
          return key;
        });
        const role: ColabOneDramaRole = {
          id: "anime_" + r.id.slice(-58),
          name: r.name,
          intro: r.appearance_prompt_zh || r.appearance_prompt_en || "",
          personality: r.voice_prompt || "",
          photos: ids,
          photoLabels: Object.fromEntries(
            ids.map((k, i) => [
              k,
              colabOneDramaPhotoLabel(
                new File([], r.images[i].filename),
                r.name,
              ),
            ]),
          ),
        };
        return {
          role,
          origin: "漫剧工坊" as const,
          preview: r.thumbnail_data_url,
          animeCastId: r.id,
          canDeleteSource: !share,
        };
      });
  }
  async function listAnime() {
    if (share) return;
    const request = ++animeRequest;
    animeWarning.value = "";
    try {
      const records = await colabOneListAnimeCast();
      if (stopped || request !== animeRequest) return;
      applyAnimeRecords(records);
    } catch {
      if (request !== animeRequest) return;
      animeWarning.value = "暂时无法读取漫剧工坊，其他角色仍可使用。";
    }
  }
  function animeCastId(roleId: string) {
    return anime.value.find((item) => item.role.id === roleId)?.animeCastId;
  }
  function hasAnimeRole(id: string) {
    return anime.value.some((item) => item.role.id === id);
  }
  async function deleteLinkedRole(id: string) {
    if (!desktop) throw new Error("当前环境不支持删除定妆库原文件。");
    const epoch = ++generation;
    const catalog = await ColabOneDesktop.deleteDramaLibraryRole(id);
    if (stopped || !catalog) return;
    applyCatalog(catalog, epoch);
  }
  async function deleteAnimeRole(castId: string) {
    if (share) throw new Error("当前环境不支持删除漫剧工坊角色。");
    const res = await colabOneDeleteAnimeCast(castId);
    if (stopped) return;
    animeRequest++;
    if (Array.isArray(res?.items)) applyAnimeRecords(res.items);
    else await listAnime();
  }
  function refresh() {
    if (share) return;
    void scan();
    void listAnime();
  }
  return {
    desktop,
    linked,
    loading,
    warning,
    animeWarning,
    entries,
    hiddenCount,
    animeCastId,
    hasAnimeRole,
    deleteLinkedRole,
    deleteAnimeRole,
    refresh,
    scan,
    load,
    close,
  };
}
