<script setup lang="ts">
import {
  computed,
  ref,
  shallowReactive,
  watch,
  nextTick,
  onBeforeUnmount,
  onMounted,
} from "vue";
import { Drawer as ADrawer, Select as ASelect } from "ant-design-vue";
import {
  PhFilmSlate,
  PhPencilSimple,
  PhUsers,
  PhSlidersHorizontal,
  PhArrowCounterClockwise,
  PhX,
  PhPlus,
  PhPlay,
  PhUploadSimple,
  PhUser,
  PhCheck,
  PhSparkle,
  PhImage,
  PhTrash,
  PhCopy,
  PhArrowUp,
  PhArrowDown,
  PhLock,
  PhPause,
  PhCaretLeft,
  PhDownloadSimple,
  PhFolderOpen,
  PhArrowsClockwise,
  PhUserPlus,
  PhFileText,
} from "@phosphor-icons/vue";
import {
  colabOneCommand,
  colabOneExportWorkflowOutput,
  colabOneOutputPreviewURL,
  colabOneListAnimeCast,
  colabOneGetAnimeCastAsset,
} from "./api";
import { outputBlobURL } from "./comfyui";
import { colabOneUploadAnimeEpisodeMedia } from "./colabOneAnimeMedia";
import {
  colabOneDramaPhoto,
  colabOneDramaCard,
  ColabOneDramaStorage,
} from "./colabOneDramaStorage";
import ColabOneDramaFrames from "./ColabOneDramaFrames.vue";
import ColabOneDramaLines from "./ColabOneDramaLines.vue";
import ColabOneDramaInsert from "./ColabOneDramaInsert.vue";
import {
  colabOneDramaProject,
  colabOneDramaSnapshot,
  colabOneDramaShot,
  colabOneDramaId,
  colabOneDramaSeed,
  colabOneDramaCast,
  colabOneDramaRefs,
  colabOneDramaFrameCount,
  colabOneDramaFramePrompt,
  colabOneDramaArrange,
  colabOneDramaParse,
  colabOneDramaLines,
  colabOneDramaInsert,
  colabOneDramaRemove,
  colabOneDramaMatches,
  colabOneDramaPayload,
  colabOneDramaKinds,
  type ColabOneDramaDesk,
  type ColabOneDramaPlan,
  type ColabOneDramaShot,
  type ColabOneDramaRole,
  type ColabOneDramaPass,
  type ColabOneDramaKind,
  type ColabOneDramaVersion,
} from "./colabOneShortDrama";
import type {
  ColabOneSnapshot,
  ColabOneAIProvidersState,
  ColabOneAnimeCastRecord,
} from "./types";
import "./colabOneShortDrama.css";

const props = defineProps<{
  state: ColabOneSnapshot;
  providers?: ColabOneAIProvidersState | null;
  scope: string;
  share: boolean;
  allowExternal: boolean;
  canRun: boolean;
  runHint: string;
  canDownload: boolean;
  autoRelease: boolean;
  workflowId: string;
}>();
const emit = defineEmits<{
  close: [];
  settings: [id?: "openai" | "volcengine"];
  sync: [];
  outputs: [];
  device: [];
  cancel: [id: string];
  upgrade: [];
}>();
const db = new ColabOneDramaStorage();
const fresh = colabOneDramaProject();
const desk = ref<ColabOneDramaDesk>({
  current: fresh.id,
  projects: [fresh],
  library: [],
  text: "auto",
  image: "auto",
});
const photos = shallowReactive<Record<string, string>>({});
const p = computed(() =>
  desk.value.projects.find((e) => e.id === desk.value.current)!,
);
const s = computed(() => p.value.shots[p.value.index]);
const count = computed(() => p.value.shots.length);
const total = computed(() => p.value.shots.reduce((n, v) => n + v.seconds, 0));
const lineCount = computed(() =>
  p.value.shots.reduce((n, v) => n + v.lines.length, 0),
);
const ready = ref(false),
  saveState = ref("正在打开本机草稿"),
  error = ref(""),
  busy = ref(""),
  notice = ref("");
const history = ref<ColabOneDramaPlan[]>([]);
const panelTitles = {
  projects: "剧集设置",
  library: "角色库",
  actor: "角色与妆造",
  settings: "创作设置",
  dialogue: "全剧对白",
  refs: "本镜参考图",
  trial: "试演这一镜",
  around: "连看前后",
  audition: "角色试镜",
};
type Panel = keyof typeof panelTitles | "";
const panel = ref<Panel>(""),
  advanced = ref(false);
const currentTask = computed({
  get: () => p.value.selectedTask || "",
  set: (id: string) => {
    p.value.selectedTask = id;
  },
});
let disposed = false,
  dirty = false,
  canSave = false,
  saveTimer = 0,
  toastTimer = 0;
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v));
function toast(text: string) {
  notice.value = text;
  clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => (notice.value = ""), 2500);
}
function fail(e: unknown) {
  error.value = e instanceof Error ? e.message : String(e);
}
async function save() {
  clearTimeout(saveTimer);
  if (!canSave || !dirty) return;
  dirty = false;
  try {
    await db.save(desk.value, photos);
    if (!dirty) saveState.value = "已保存到本机";
  } catch {
    dirty = true;
    saveState.value = "本机存储不足，修改尚未保存";
  }
}
watch(
  desk,
  () => {
    if (!ready.value || !canSave) return;
    dirty = true;
    saveState.value = "保存中";
    clearTimeout(saveTimer);
    saveTimer = window.setTimeout(save, 350);
  },
  { deep: true, flush: "sync" },
);
onMounted(async () => {
  window.addEventListener("pagehide", save);
  try {
    const data = await db.open(props.scope);
    if (disposed) {
      db.close();
      return;
    }
    if (data.desk?.projects.some((v) => v.id === data.desk?.current))
      desk.value = data.desk;
    Object.assign(photos, data.photos);
    canSave = true;
    saveState.value = "本机自动保存";
  } catch {
    saveState.value = "无法访问本机存储，当前仅临时编辑";
  }
  ready.value = true;
});
onBeforeUnmount(() => {
  disposed = true;
  clearTimeout(toastTimer);
  clearTimeout(syncTimer);
  stopPreview();
  window.removeEventListener("pagehide", save);
  void save().finally(() => db.close());
});
function checkpoint() {
  history.value.push(colabOneDramaSnapshot(p.value));
  if (history.value.length > 25) history.value.shift();
}
function restore(plan: ColabOneDramaPlan) {
  Object.assign(p.value, clone(plan));
  p.value.index = Math.max(0, Math.min(p.value.index, count.value - 1));
  if (!count.value && p.value.step === 2) p.value.step = 1;
  advanced.value = false;
  currentTask.value = "";
  open("");
}
function undo() {
  const last = history.value.pop();
  if (last) {
    restore(last);
    toast("已撤销");
  }
}
function open(next: Panel) {
  stopPreview();
  error.value = "";
  panel.value = next;
  void nextTick(() =>
    document
      .getElementById("co-short-drama")
      ?.scrollIntoView({ block: "start" }),
  );
}
function go(i: number) {
  open("");
  p.value.step = i;
  advanced.value = false;
  currentTask.value = "";
  if (i === 2) {
    const latest =
      pendingCut.value ||
      activeVersions.value.find((v) => matched(v) && outputOf(v));
    currentTask.value = latest?.task || "";
    seek(p.value.index);
  }
}
function switchProject(id?: string) {
  if (!id) {
    const item = colabOneDramaProject();
    desk.value.projects.unshift(item);
    id = item.id;
  }
  desk.value.current = id;
  history.value = [];
  advanced.value = false;
  open("");
}
function photo(id: string) {
  if (!photos[id]) throw new Error("找不到参考图，请重新上传。");
  return photos[id];
}
function register(url: string, id = colabOneDramaId()) {
  if (!/^data:image\/(?:jpeg|png|webp);base64,/.test(url))
    throw new Error("图片格式不支持。");
  photos[id] = url;
  return id;
}
const actor = ref<ColabOneDramaRole>({
  id: "",
  name: "",
  intro: "",
  personality: "",
  photos: [],
});
const selectedPic = ref(0),
  libraryItems = ref<ColabOneAnimeCastRecord[]>([]);
const roleInput = ref<HTMLInputElement>(),
  shotInput = ref<HTMLInputElement>(),
  scriptInput = ref<HTMLInputElement>();
const auditionText = ref("好久不见，你还记得我吗？"),
  acting = ref("自然");
const auditionImage = computed(() => actor.value.photos[selectedPic.value]);
function editRole(r?: ColabOneDramaRole) {
  actor.value = r
    ? clone(r)
    : {
        id: colabOneDramaId(),
        name: "",
        intro: "",
        personality: "",
        photos: [],
      };
  selectedPic.value = 0;
  open("actor");
}
async function readPhotos(files: FileList | null, frame = false) {
  if (!files?.length || busy.value) return;
  busy.value = "正在整理参考图";
  try {
    if (frame) checkpoint();
    for (const file of Array.from(files)) {
      const data = await colabOneDramaPhoto(file);
      if (disposed) return;
      const id = register(data.url, data.id);
      if (frame) {
        s.value.image = id;
        break;
      }
      actor.value.photos.push(id);
    }
  } catch (e) {
    fail(e);
  } finally {
    busy.value = "";
    if (roleInput.value) roleInput.value.value = "";
    if (shotInput.value) shotInput.value.value = "";
  }
}
function saveActor() {
  const a = clone(actor.value);
  a.name = a.name.trim();
  if (!a.name) return fail("请给角色起个名字。");
  if (p.value.roles.some((r) => r.name === a.name && r.id !== a.id))
    return fail("剧中已有同名角色，请换一个名字。");
  checkpoint();
  for (const list of [p.value.roles, desk.value.library]) {
    const i = list.findIndex((r) => r.id === a.id);
    if (i === -1) list.push(clone(a));
    else list[i] = clone(a);
  }
  open("");
  toast("已保存到角色库");
}
function removeRole(id: string) {
  if (p.value.shots.some((sh) => colabOneDramaCast(sh).includes(id)))
    return fail("这个角色仍在分镜中，请先调整出场角色和台词。");
  checkpoint();
  p.value.roles = p.value.roles.filter((r) => r.id !== id);
  open("");
}
async function library() {
  open("library");
  if (props.share) return;
  try {
    libraryItems.value = (await colabOneListAnimeCast()).filter(
      (r) => r.category === "character",
    );
  } catch (e) {
    fail(e);
  }
}
async function importRole(r: ColabOneAnimeCastRecord) {
  busy.value = "正在读取角色照片";
  try {
    const keys: string[] = [];
    for (const pic of r.images) {
      const url =
        pic.data_url ||
        (await colabOneGetAnimeCastAsset(r.id, pic.filename)).data_url;
      keys.push(register(url));
    }
    editRole({
      id: colabOneDramaId(),
      name: r.name,
      intro: r.appearance_prompt_zh || r.appearance_prompt_en || "",
      personality: r.voice_prompt || "",
      photos: keys,
    });
  } catch (e) {
    fail(e);
  } finally {
    busy.value = "";
  }
}
function addRole(a: ColabOneDramaRole) {
  if (p.value.roles.some((r) => r.name === a.name))
    return fail("本剧已有同名角色。");
  checkpoint();
  p.value.roles.push(clone(a));
  toast("已加入 " + a.name);
}
function providerFor(kind: "text" | "image") {
  if (!props.allowExternal) return;
  const selected = desk.value[kind];
  const candidates = ["openai", "volcengine"] as const;
  return candidates.find(
    (id) =>
      (selected === "auto" || selected === id) &&
      props.providers?.[id]?.[kind === "text" ? "prompt_ready" : "image_ready"],
  );
}
const textProvider = computed(() => providerFor("text"));
const imageProvider = computed(() => providerFor("image"));
const names = { openai: "OpenAI 兼容接口", volcengine: "火山方舟" };
const providerOptions = [
  { value: "auto", label: "自动选择已配置的服务" },
  ...Object.entries(names).map(([value, label]) => ({ value, label })),
];
const durations = Array.from({ length: 15 }, (_, i) => ({
  value: i + 1,
  label: String(i + 1) + " 秒",
}));
const roleOptions = computed(() =>
  p.value.roles.map((r) => ({ value: r.id, label: r.name })),
);

const castInfo = (roles: ColabOneDramaRole[]) =>
  roles.map(({ id, name, intro, personality }) => ({
    id,
    name,
    intro,
    personality,
  }));
async function create(
  mode: "director" | "dialogue" | "profile" | "portrait" | "frames",
  input: unknown,
  images?: string[],
  frames?: { first?: string; last?: string },
) {
  const provider =
    mode === "portrait" ? imageProvider.value : textProvider.value;
  if (!provider) throw new Error("请先在创作设置中配置对应的 AI 服务。");
  return colabOneCommand<Record<string, unknown>>("short_drama.create", {
    provider,
    mode,
    input: JSON.stringify(input),
    images,
    frames,
  });
}
async function design(mode: "portrait" | "profile") {
  const a = actor.value;
  if (!a.name.trim() && !a.intro.trim() && !a.personality.trim())
    return fail("先写个名字或几句人物设定。");
  error.value = "";
  busy.value = mode === "portrait" ? "正在生成定妆照" : "正在补全人设";
  try {
    const result = await create(
      mode,
      { role: castInfo([a])[0], style: p.value.style },
      mode === "portrait" ? a.photos.slice(0, 3).map(photo) : undefined,
    );
    if (mode === "portrait") {
      selectedPic.value = a.photos.push(register(String(result.image))) - 1;
    } else {
      if (
        typeof result.personality !== "string" ||
        typeof result.intro !== "string"
      )
        throw new Error("未返回完整人设，请重试。");
      a.personality = result.personality.slice(0, 500);
      a.intro = result.intro.slice(0, 1200);
    }
  } catch (e) {
    fail(e);
  } finally {
    busy.value = "";
  }
}
async function arrange(useAI = true) {
  if (!p.value.story.trim() || busy.value) return;
  if (p.value.shots.some((sh) => sh.locked))
    return fail("剧中有锁定的镜头，请解锁后再重新编排。");
  const project = p.value;
  const story = project.story;
  error.value = "";
  busy.value = useAI ? "正在按角色性格编排分镜与台词" : "正在整理原剧本";
  try {
    const res = useAI
      ? await create("director", {
          story,
          cast: castInfo(project.roles),
          format: project.format,
          style: project.style,
        })
      : null;
    if (disposed || p.value !== project || story !== project.story) return;
    const shots = res
      ? colabOneDramaArrange(res.shots, project.roles)
      : colabOneDramaParse(story, project.roles);
    // Keep the user's frame placements when re-arranging the script.
    for (const [i, old] of project.shots.entries()) {
      if (!old.firstFrame && !old.lastFrame) continue;
      if (!shots[i] || shots[i].kind === "card")
        throw new Error(
          "重新编排会丢失第 " +
            (i + 1) +
            " 镜的首尾帧，已保留原分镜。可用本镜的 AI 推演剧情。",
        );
      shots[i].firstFrame = old.firstFrame;
      shots[i].lastFrame = old.lastFrame;
      shots[i].excludeCast = old.excludeCast;
    }
    checkpoint();
    project.shots = shots;
    project.index = 0;
    advanced.value = false;
    if (
      project.title === "未命名短剧" &&
      typeof res?.title === "string" &&
      res.title.trim()
    )
      project.title = res.title.trim().slice(0, 48);
    if (useAI)
      for (const line of shots.flatMap((sh) => sh.lines))
        line.keep = story.includes(line.text);
    toast(
      useAI
        ? "已编排 " + shots.length + " 镜，可直接修改"
        : "已按原文整理，未调用 AI",
    );
  } catch (e) {
    fail(e);
  } finally {
    busy.value = "";
  }
}
function loadExample() {
  const [a, b] = p.value.roles.map((r) => r.name);
  checkpoint();
  if (!a) {
    p.value.story =
      "雨后的站台空无一人，一张车票躺在水洼旁。\n\n一阵风吹过，车票翻了个面，露出背后的日期。";
    if (!count.value) void arrange(false);
    return;
  }
  p.value.story = b
    ? a +
      "站在雨后的站台上，手里攥着两张车票。" +
      b +
      "在身后叫住了他。\n" +
      b +
      "（轻声）：这次还走吗？\n" +
      a +
      "（微笑）：我多买了一张票。\n\n站台上的时钟缓缓走过整点。"
    : a +
      "站在雨后的站台上，听着远处驶来的列车。\n" +
      a +
      "（轻声）：这次，我要换个方向。";
  if (!count.value) void arrange(false);
}
function pasteStory() {
  // A fresh pasted story is the only automatic API trigger. Edits never overwrite an existing cut.
  const first = !count.value;
  if (first)
    window.setTimeout(() => {
      if (!disposed && first && !count.value)
        void arrange(!!textProvider.value);
    }, 0);
}
async function importText() {
  const input = scriptInput.value;
  if (!input?.files?.length) return;
  try {
    const text = await input.files[0].text();
    if (text.length > 40000) throw new Error("剧本超过 4 万字，请分集导入。");
    p.value.story = text;
    if (!count.value) await arrange(!!textProvider.value);
  } catch (e) {
    fail(e);
  } finally {
    input.value = "";
  }
}
async function rewrite(idx: number) {
  error.value = "";
  busy.value = "正在按人设调整台词";
  const sh = p.value.shots[idx];
  try {
    const result = await create("dialogue", {
      cast: castInfo(p.value.roles),
      scene: sh.desc,
      lines: sh.lines,
      seconds: sh.seconds,
      context: p.value.story,
    });
    const lines = colabOneDramaLines(result.lines, p.value.roles);
    if (!lines.length) throw new Error("没有收到可用的台词，请重试。");
    const keep = sh.lines.filter((l) => l.keep && l.text.trim());
    if (
      keep.some((l) => !lines.some((n) => n.who === l.who && n.text === l.text))
    )
      throw new Error("这次改写遗漏了原句，已保留本镜。");
    checkpoint();
    sh.lines = lines.map(
      (l) => keep.find((k) => k.who === l.who && k.text === l.text) || l,
    );
    sh.kind = "shot";
  } catch (e) {
    fail(e);
  } finally {
    busy.value = "";
  }
}
function setFrames(first?: string, last?: string) {
  if (s.value?.locked) return;
  checkpoint();
  if (!s.value) {
    const shot = colabOneDramaShot();
    shot.title = "镜头 1";
    p.value.shots = [shot];
    p.value.index = 0;
  }
  if (first) s.value.firstFrame = first;
  else delete s.value.firstFrame;
  if (last) s.value.lastFrame = last;
  else delete s.value.lastFrame;
  error.value = "";
}
async function loadFrames(side: "firstFrame" | "lastFrame", files: File[]) {
  if (busy.value || s.value?.locked || files.length === 0) return;
  if (files.length > 2)
    return fail("一次最多选择两张图片，依次用作首帧和尾帧。");
  const current = s.value;
  busy.value = "正在整理首尾帧";
  try {
    const pictures = await Promise.all(
      files.map((file) => colabOneDramaPhoto(file)),
    );
    if (disposed || current !== s.value) return;
    const keys = pictures.map((pic) => register(pic.url, pic.id));
    if (keys.length === 2) setFrames(keys[0], keys[1]);
    else if (side === "firstFrame") setFrames(keys[0], current?.lastFrame);
    else setFrames(current?.firstFrame, keys[0]);
    await nextTick();
    document
      .querySelector("#co-short-drama .co-frame-pair")
      ?.scrollIntoView({ block: "nearest" });
  } catch (e) {
    fail(e);
  } finally {
    busy.value = "";
  }
}
async function inferFrames() {
  const shot = s.value;
  if (
    !shot ||
    shot.locked ||
    busy.value ||
    (!shot.firstFrame && !shot.lastFrame)
  )
    return;
  error.value = "";
  busy.value = "正在根据画面推演这一镜";
  try {
    const idx = p.value.index;
    const result = await create(
      "frames",
      {
        kind: shot.kind,
        format: p.value.format,
        style: p.value.style,
        seconds: shot.seconds,
        scene: shot.scene,
        description: shot.desc,
        story: p.value.story.slice(0, 4000),
        continuity: shot.continuity,
        camera: shot.camera,
        framing: shot.frame,
        previous: p.value.shots[idx - 1]?.desc,
        next: p.value.shots[idx + 1]?.desc,
        cast: shot.excludeCast
          ? []
          : castInfo(
              p.value.roles.filter((r) =>
                colabOneDramaCast(shot).includes(r.id),
              ),
            ),
        dialogue: shot.lines.map((l) => ({
          speaker: roleName(l.who),
          text: l.text,
        })),
        offscreen: !!shot.excludeCast,
      },
      undefined,
      {
        first: shot.firstFrame ? photo(shot.firstFrame) : undefined,
        last: shot.lastFrame ? photo(shot.lastFrame) : undefined,
      },
    );
    if (disposed || s.value !== shot || shot.locked) return;
    const desc = typeof result.desc === "string" ? result.desc.trim() : "";
    if (!desc || desc.length > 3000)
      throw new Error("没有收到可用的画面描述。");
    checkpoint();
    shot.desc = desc;
    toast("已填入本镜画面，可编辑或撤销");
  } catch (e) {
    fail(
      "推演未完成，原分镜已保留。请检查所选文本模型是否支持看图。" +
        (e instanceof Error ? e.message : String(e)),
    );
  } finally {
    busy.value = "";
  }
}
const previewPhoto = (v: ColabOneDramaShot, progress = 0) => {
  const endpoint = progress >= 0.5 ? v.lastFrame : v.firstFrame;
  const still = v.image || colabOneDramaRefs(v, p.value.roles)[0]?.photo;
  return photos[endpoint || still || v.firstFrame || v.lastFrame || ""];
};
const selectedImageCount = computed(() =>
  s.value ? refs.value.length + colabOneDramaFrameCount(s.value) : 0,
);
const refs = computed(() =>
  s.value ? colabOneDramaRefs(s.value, p.value.roles) : [],
);
const roleName = (id: string) => p.value.roles.find((r) => r.id === id)?.name;
const pick = (idx: number) => {
  p.value.index = idx;
  advanced.value = false;
};
function insert(kind: ColabOneDramaKind, idx = p.value.index, offset = -1) {
  try {
    checkpoint();
    colabOneDramaInsert(p.value, idx, offset, kind);
    panel.value = "";
    p.value.step = 1;
    advanced.value = false;
    void nextTick(() => {
      const el = document.getElementById(
        "co-drama-desc",
      ) as HTMLTextAreaElement | null;
      el?.focus();
      el?.select();
      el?.scrollIntoView({ block: "nearest" });
    });
  } catch (e) {
    fail(e);
  }
}
function move(dir: number) {
  const i = p.value.index;
  if (p.value.shots[i + dir]?.locked) return fail("相邻镜头已锁定。");
  checkpoint();
  p.value.shots.splice(i + dir, 0, ...p.value.shots.splice(i, 1));
  pick(i + dir);
}
function duplicate() {
  if (count.value >= 64) return fail("一集最多 64 镜。");
  checkpoint();
  const copy = clone(s.value);
  copy.id = colabOneDramaId();
  copy.locked = false;
  copy.split = undefined;
  copy.seed = colabOneDramaSeed();
  for (const l of copy.lines) l.id = colabOneDramaId();
  p.value.shots.splice(p.value.index + 1, 0, copy);
  pick(p.value.index + 1);
}
function remove() {
  checkpoint();
  colabOneDramaRemove(p.value, p.value.index);
  advanced.value = false;
}
function audition(r: ColabOneDramaRole) {
  actor.value = clone(r);
  selectedPic.value = 0;
  open("audition");
}
function trialPlan(pass: ColabOneDramaPass) {
  const plan = colabOneDramaSnapshot(p.value);
  if (pass === "audition") {
    const sh = colabOneDramaShot();
    const a = actor.value;
    sh.cast = [a.id];
    sh.frame = "近景";
    sh.desc = a.name + "面对镜头，" + acting.value + "地说话。";
    if (auditionImage.value) sh.priority[a.id] = auditionImage.value;
    sh.lines = [
      {
        id: colabOneDramaId(),
        text: auditionText.value,
        mood: acting.value,
        who: a.id,
        keep: true,
      },
    ];
    sh.seconds = Math.min(
      15,
      Math.max(5, Math.ceil(auditionText.value.length / 4)),
    );
    plan.shots = [sh];
    plan.title = a.name + "试镜";
    plan.roles = [clone(a)];
  } else if (pass === "trial") {
    plan.shots = [plan.shots[p.value.index]];
    plan.title = "试演 " + s.value.title;
  }
  return plan;
}
const previewTime = ref(0),
  playing = ref(false);
const scenes = computed(() => {
  const i = p.value.index;
  if (panel.value === "around")
    return p.value.shots.slice(Math.max(0, i - 1), i + 2);
  if (singleReview.value && version.value) return version.value.plan.shots;
  if (panel.value === "trial") return [s.value];
  if (panel.value === "audition") return trialPlan("audition").shots;
  return p.value.shots;
});
const lengthOf = (shots: ColabOneDramaShot[]) =>
  shots.reduce((n, v) => n + v.seconds, 0);
const previewDuration = computed(() => lengthOf(scenes.value));
function frameAt(sec: number, shots: ColabOneDramaShot[]) {
  let i = 0;
  while (i < shots.length - 1 && sec >= shots[i].seconds) {
    sec -= shots[i].seconds;
    i++;
  }
  const sh = shots[i];
  if (!sh) return { i, sh, progress: 0, caption: "" };
  const line =
    sh.lines[
      Math.min(
        sh.lines.length - 1,
        Math.floor((sec / sh.seconds) * sh.lines.length),
      )
    ];
  return {
    i,
    sh,
    progress: sec / sh.seconds,
    caption: line ? roleName(line.who) + "　" + line.text : "",
  };
}
const frame = computed(() => frameAt(previewTime.value, scenes.value));
let timer = 0;
function stopPreview() {
  clearInterval(timer);
  playing.value = false;
  previewTime.value = 0;
}
function play() {
  if (playing.value) {
    clearInterval(timer);
    playing.value = false;
    return;
  }
  if (previewTime.value >= previewDuration.value) previewTime.value = 0;
  playing.value = true;
  timer = window.setInterval(() => {
    previewTime.value = Math.min(
      previewDuration.value,
      previewTime.value + 0.1,
    );
    if (!panel.value && !singleReview.value) p.value.index = frame.value.i;
    if (previewTime.value >= previewDuration.value) {
      clearInterval(timer);
      playing.value = false;
    }
  }, 100);
}
function rehearse(view: "around" | "trial") {
  open(view);
  play();
}
const video = ref<HTMLVideoElement>();
function seek(i: number) {
  pick(i);
  const start = lengthOf(p.value.shots.slice(0, i));
  previewTime.value = start;
  if (video.value) video.value.currentTime = start;
}
const labels = {
  draft: "初剪 · 480P",
  final: "正式版 · 768P",
  trial: "单镜试演",
  audition: "角色试镜",
};
const outputs = computed(
  () =>
    props.state.comfy_outputs?.filter(
      (o) => o.workflow_id === props.workflowId && o.kind === "video",
    ) || [],
);
const outputOf = (v: ColabOneDramaVersion) =>
  outputs.value.find((o) => o.task_id === v.task || o.id === v.output);
const taskOf = (v: ColabOneDramaVersion) =>
  props.state.runtime.tasks?.find((t) => t.id === v.task);
const activeVersions = computed(() =>
  p.value.versions.filter((v) => v.pass === "draft" || v.pass === "final"),
);
const matched = (v: ColabOneDramaVersion) =>
  colabOneDramaMatches(p.value, v.plan);
const draft = computed(() =>
  activeVersions.value.find(
    (v) => v.pass === "draft" && matched(v) && (v.output || outputOf(v)),
  ),
);
const finalCut = computed(() =>
  activeVersions.value.find(
    (v) => v.pass === "final" && matched(v) && (v.output || outputOf(v)),
  ),
);
// The run command can resolve before the next task snapshot arrives.
const awaitingSync = ref("");
let syncTimer = 0;
function inProgress(v: ColabOneDramaVersion) {
  if (v.output || outputOf(v)) return false;
  const state = taskOf(v)?.state;
  return state
    ? ["queued", "running", "pending"].includes(state)
    : awaitingSync.value === v.task;
}
const pendingCut = computed(() =>
  activeVersions.value.find((v) => inProgress(v) && matched(v)),
);
const version = computed(
  () =>
    p.value.versions.find(
      (v) =>
        v.task === currentTask.value &&
        (v.pass === "audition" || v.pass === "trial" || matched(v)),
    ) ||
    pendingCut.value ||
    activeVersions.value.find((v) => matched(v) && outputOf(v)),
);
const result = computed(() => version.value && outputOf(version.value));
const task = computed(() => version.value && taskOf(version.value));
const working = computed(() => !!version.value && inProgress(version.value));
const movieUrl = ref(""),
  movieError = ref("");
const reviewing = computed(() => !panel.value && p.value.step === 2);
const singleReview = computed(
  () =>
    reviewing.value &&
    (version.value?.pass === "audition" || version.value?.pass === "trial"),
);
const watchable = computed(
  () =>
    ["trial", "audition", "around"].includes(panel.value) || reviewing.value,
);
const versionsReady = computed(() =>
  activeVersions.value.filter((v) => v.output || outputOf(v)),
);
watch(
  [outputs, () => p.value.versions, ready],
  () => {
    for (const v of p.value.versions) {
      const out = outputOf(v);
      if (out && v.output !== out.id) v.output = out.id;
    }
  },
  { deep: true },
);
watch(
  () => (reviewing.value ? result.value?.id : undefined),
  async (id, _, cleanup) => {
    movieUrl.value = "";
    movieError.value = "";
    if (!id) return;
    const abort = new AbortController();
    let blob = "";
    cleanup(() => {
      abort.abort();
      if (blob) URL.revokeObjectURL(blob);
    });
    try {
      let url = "";
      try {
        url = await colabOneOutputPreviewURL(id, abort.signal);
      } catch {
        /* Inline fallback on older hosts. */
      }
      if (!url && !abort.signal.aborted)
        url = blob = await outputBlobURL(id, abort.signal);
      if (abort.signal.aborted) {
        if (blob) URL.revokeObjectURL(blob);
        return;
      }
      stopPreview();
      movieUrl.value = url;
    } catch {
      if (!abort.signal.aborted)
        movieError.value = "暂时无法预览，请从作品库打开。";
    }
  },
);
function showVersion(v: ColabOneDramaVersion) {
  if (!matched(v) && (v.pass === "draft" || v.pass === "final")) {
    checkpoint();
    restore(v.plan);
  }
  stopPreview();
  currentTask.value = v.task;
  p.value.step = 2;
}
function timeUpdate() {
  if (video.value && version.value && matched(version.value))
    p.value.index = frameAt(video.value.currentTime, p.value.shots).i;
}
async function download() {
  if (result.value)
    try {
      await colabOneExportWorkflowOutput(result.value.id);
    } catch (e) {
      fail(e);
    }
}
const needsUpgrade = computed(
  () =>
    props.state.runtime.state === "ready" &&
    props.state.runtime.capabilities?.length &&
    (!props.state.runtime.capabilities.includes("comfyui_short_drama_h3") ||
      (p.value.shots.some(
        (sh) => sh.firstFrame || sh.lastFrame || sh.image || sh.excludeCast,
      ) &&
        !props.state.runtime.capabilities.includes(
          "comfyui_short_drama_frames",
        ))),
);
const canShoot = computed(() => props.canRun && !needsUpgrade.value);
const blocked = computed(() =>
  needsUpgrade.value
    ? "请先热更新远端服务，再拍摄短剧。"
    : props.runHint || "当前无法提交，请检查 GPU 和任务队列。",
);
const uploads = new Map<string, string>();
watch(
  () => props.state.runtime.id,
  () => uploads.clear(),
);
async function shoot(pass: ColabOneDramaPass, retake = false) {
  if (busy.value) return;
  if ((pass === "draft" || pass === "final") && pendingCut.value) {
    showVersion(pendingCut.value);
    return;
  }
  if (!canShoot.value) return fail(blocked.value);
  if (pass === "final" && !draft.value) return fail("请先生成当前分镜的初剪。");
  const target = p.value;
  const runtime = props.state.runtime.id;
  const isCurrent = () =>
    !disposed && p.value === target && props.state.runtime.id === runtime;
  error.value = "";
  busy.value = "正在准备参考图";
  try {
    const plan = trialPlan(pass);
    if (retake) {
      const shot = plan.shots[target.index];
      shot.seed = colabOneDramaSeed();
      shot.take++;
    }
    const payload = colabOneDramaPayload(
      plan,
      pass === "final" ? "final" : "draft",
      photo,
      (text) => colabOneDramaCard(text, plan.format),
    );
    let completed = 0;
    const { cleanPayload, extraInputs } = await colabOneUploadAnimeEpisodeMedia(
      payload,
      async (media) => {
        busy.value = "正在同步参考图 · " + ++completed;
        const key = media.data;
        const id = uploads.get(key);
        if (id) return { id };
        const response = await colabOneCommand<{ id?: string }>(
          "comfyui.input.upload",
          media,
        );
        if (response.id && isCurrent()) uploads.set(key, response.id);
        return response;
      },
      isCurrent,
      "drama",
    );
    if (!isCurrent()) throw new Error("实例已切换，请重新提交。");
    const json = JSON.stringify(cleanPayload);
    if (json.length > 195000) throw new Error("分镜过长，请拆分为多集。");
    busy.value = "正在提交拍摄任务";
    const res = await colabOneCommand<{ id?: string; task?: { id: string } }>(
      "comfyui.run",
      {
        workflow_id: props.workflowId,
        overrides: { "pipeline.episode_json": json },
        inputs: extraInputs,
        _run_meta: { workflow_name: "短剧片场 · MiniMax H3" },
        ...(props.autoRelease ? { auto_release_after_sync: true } : {}),
      },
    );
    const id = res.id || res.task?.id;
    if (!id) throw new Error("未收到任务编号，请查看工作流队列。");
    if (retake) {
      checkpoint();
      target.shots[target.index] = clone(plan.shots[target.index]);
    }
    awaitingSync.value = id;
    clearTimeout(syncTimer);
    syncTimer = window.setTimeout(() => {
      awaitingSync.value = "";
    }, 15000);
    target.versions.unshift({ task: id, pass, plan });
    if (target.versions.length > 40) target.versions.length = 40;
    currentTask.value = id;
    open("");
    target.step = 2;
    emit("sync");
  } catch (e) {
    uploads.clear();
    fail(e);
  } finally {
    busy.value = "";
  }
}
function onFocus(e: FocusEvent) {
  if (
    panel.value === "actor" ||
    panel.value === "audition" ||
    panel.value === "settings"
  )
    return;
  if (
    (e.target as HTMLElement)?.matches(
      "input:not([type=range]):not([type=file]),textarea,select",
    )
  )
    checkpoint();
}
const clock = (time: number) =>
  String(Math.floor(time / 60)).padStart(2, "0") +
  ":" +
  String(Math.floor(time % 60)).padStart(2, "0");
</script>

<template>
  <ADrawer
    :open="true"
    :width="'min(1160px, 100vw)'"
    :closable="false"
    :keyboard="false"
    :mask-closable="!busy"
    :body-style="{ padding: 0 }"
    :z-index="1010"
    root-class-name="co-comfy-param-drawer-root co-drama-drawer"
    @close="emit('close')"
  >
    <div
      id="co-short-drama"
      data-testid="short-drama-studio"
      @focusin="onFocus"
    >
      <div class="co-app co-guide">
        <header class="co-top">
          <div class="co-row co-logo">
            <span class="co-brandicon"><PhFilmSlate weight="fill" /></span
            ><strong>短剧片场</strong><span class="co-slash">/</span>
            <button
              class="co-project"
              @click="open('projects')"
              :disabled="!!busy"
            >
              {{ p.title || "未命名短剧" }}<PhPencilSimple />
            </button>
          </div>
          <div class="co-row co-toptools">
            <button
              class="co-btn co-quiet"
              :disabled="!!busy"
              @click="open('projects')"
            >
              <PhPlus />{{ desk.projects.length > 1 ? "剧集" : "新建" }}
            </button>
            <button class="co-btn co-quiet" :disabled="!!busy" @click="library">
              <PhUsers />角色库
            </button>
            <button
              class="co-btn co-quiet"
              :disabled="!!busy"
              @click="open('settings')"
            >
              <PhSlidersHorizontal />创作设置
            </button>
            <button
              class="co-btn co-tool"
              :disabled="!history.length || !!busy"
              title="撤销上次修改"
              aria-label="撤销上次修改"
              @click="undo"
            >
              <PhArrowCounterClockwise />
            </button>
            <button
              class="co-btn co-tool"
              :disabled="!!busy"
              aria-label="关闭短剧片场"
              @click="emit('close')"
            >
              <PhX />
            </button>
          </div>
        </header>
        <div v-if="ready" class="co-body">
          <div v-if="busy" class="co-drama-message" role="status">
            <PhArrowsClockwise />{{ busy }}…
          </div>
          <div v-if="error" class="co-drama-message is-error" role="alert">
            {{ error }}
            <button
              class="co-btn co-tool"
              @click="error = ''"
              aria-label="关闭提示"
            >
              <PhX />
            </button>
          </div>
          <div :inert="!!busy || undefined">
            <div v-if="panel" class="co-row co-between co-border">
              <div class="co-row">
                <button class="co-btn co-quiet" @click="open('')">
                  <PhCaretLeft />返回
                </button>
                <h2>{{ panelTitles[panel] }}</h2>
              </div>
              <button
                v-if="panel === 'library'"
                class="co-btn co-small"
                @click="editRole()"
              >
                <PhPlus />添加角色
              </button>
            </div>
            <nav v-else class="co-steps" aria-label="制作流程">
              <button
                v-for="(name, i) in ['选角色', '写剧情', '看初剪']"
                :key="i"
                :aria-current="p.step === i ? 'step' : undefined"
                :class="{ 'is-now': p.step === i }"
                :disabled="i === 2 && !count"
                @click="go(i)"
              >
                <b
                  ><PhCheck v-if="i < p.step" /><template v-else>{{
                    i + 1
                  }}</template></b
                >{{ name }}
              </button>
            </nav>
            <div class="co-space">
              <section
                v-if="panel === 'projects'"
                class="co-stack co-centerform"
              >
                <label class="co-field"
                  ><span>片名</span
                  ><input
                    v-model="p.title"
                    maxlength="48"
                    placeholder="未命名短剧"
                /></label>
                <h3>画幅</h3>
                <div class="co-row">
                  <button
                    v-for="v in ['9:16', '16:9'] as const"
                    :key="v"
                    class="co-btn"
                    :class="{ 'is-chosen': p.format === v }"
                    @click="
                      checkpoint();
                      p.format = v;
                    "
                  >
                    {{ v === "9:16" ? "竖屏" : "横屏" }} {{ v }}
                  </button>
                </div>
                <h3>画风</h3>
                <div class="co-row co-gap">
                  <button
                    v-for="v in [
                      '跟随参考图',
                      '写实电影',
                      '日系动画',
                      '国风水墨',
                    ]"
                    :key="v"
                    class="co-btn"
                    :class="{ 'is-chosen': p.style === v }"
                    @click="
                      checkpoint();
                      p.style = v;
                    "
                  >
                    {{ v }}
                  </button>
                </div>
                <input
                  v-model="p.style"
                  aria-label="自定义画风"
                  placeholder="也可自己描述希望的画面风格"
                  maxlength="400"
                />
                <div class="co-row co-between">
                  <button class="co-btn" @click="switchProject()">
                    <PhPlus />新建空白短剧</button
                  ><button class="co-btn co-primary" @click="open('')">
                    完成
                  </button>
                </div>
                <h3 v-if="desk.projects.length > 1">切换剧集</h3>
                <button
                  v-for="item in desk.projects.filter((x) => x.id !== p.id)"
                  :key="item.id"
                  class="co-version"
                  @click="switchProject(item.id)"
                >
                  <PhFilmSlate />{{ item.title
                  }}<span
                    >{{ item.roles.length }} 人 ·
                    {{ item.shots.length }} 镜</span
                  >
                </button>
              </section>
              <section
                v-else-if="panel === 'settings'"
                class="co-centerform co-stack"
              >
                <template v-if="allowExternal">
                  <div class="co-field">
                    <span>人物小传、性格、剧情与台词</span>
                    <ASelect
                      aria-label="文本服务"
                      v-model:value="desk.text"
                      :options="[
                        ...providerOptions,
                        { value: 'manual', label: '仅手动填写' },
                      ]"
                    />
                  </div>
                  <div class="co-field">
                    <span>角色形象与定妆照</span>
                    <ASelect
                      aria-label="形象服务"
                      v-model:value="desk.image"
                      :options="[
                        ...providerOptions,
                        { value: 'manual', label: '仅上传照片' },
                      ]"
                    />
                  </div>
                  <p>
                    首次粘贴或导入时，自动编排会将剧情和角色文字设定发给选中的文本服务。生成定妆照时会向图像服务发送人设和前
                    3 张参考图。点击「AI
                    推演剧情」才会把所选首尾帧和剧情上下文发给支持看图的文本模型。服务商可能按用量收费。
                  </p>
                  <button
                    v-for="(name, id) in names"
                    :key="id"
                    class="co-version"
                    @click="emit('settings', id)"
                  >
                    <PhSlidersHorizontal />{{ name
                    }}<span
                      >{{
                        providers?.[id]?.prompt_ready
                          ? "文本已配置"
                          : "设置文本"
                      }}
                      ·
                      {{
                        providers?.[id]?.image_ready ? "图像已配置" : "设置图像"
                      }}</span
                    >
                  </button>
                </template>
                <p v-else>当前分享仅支持本地编辑，未开放外部 AI 服务。</p>
                <div class="co-callout co-stack">
                  <h3>视频生成 · Colab GPU</h3>
                  <strong>MiniMax H3-Base · Ref2VA / FL2VA</strong>
                  <p>
                    480P 初剪与 768P
                    正式版沿用分镜、台词、时长和参考图。正式版会重新采样，动作和声音可能变化。首尾帧和多参考镜头按需下载对应权重，混用两种模式需要更多磁盘空间。
                  </p>
                  <p v-if="autoRelease">
                    已启用任务完成后自动释放，释放后需重新下载权重和拍摄素材。
                  </p>
                </div>
                <div class="co-row co-end">
                  <button class="co-btn co-primary" @click="open('')">
                    完成
                  </button>
                </div>
              </section>
              <section v-else-if="panel === 'library'" class="co-stack">
                <p>
                  同一个角色可以加入不同剧集。修改当前剧集的人设，不会改动其他剧集。
                </p>
                <div
                  v-if="!desk.library.length && !libraryItems.length"
                  class="co-empty"
                >
                  <PhUsers :size="36" />
                  <h3>还没有保存的角色</h3>
                  <button class="co-btn co-primary" @click="editRole()">
                    <PhPlus />创建第一个角色
                  </button>
                </div>
                <div class="co-library">
                  <article
                    v-for="r in desk.library"
                    :key="r.id"
                    class="co-libraryitem"
                  >
                    <span v-if="photos[r.photos[0]]" class="co-img"
                      ><img :src="photos[r.photos[0]]" alt="" /></span
                    ><span class="co-blank" v-else><PhUser /></span>
                    <div class="co-stack">
                      <h3>{{ r.name }}</h3>
                      <p>{{ r.personality }}</p>
                      <span class="co-meta"
                        >{{ r.photos.length }} 张参考图</span
                      >
                      <button
                        class="co-btn co-small"
                        v-if="p.roles.some((a) => a.id === r.id)"
                        @click="removeRole(r.id)"
                      >
                        移出本剧
                      </button>
                      <button
                        v-else
                        class="co-btn co-small"
                        @click="addRole(r)"
                      >
                        <PhPlus />加入本剧
                      </button>
                    </div>
                  </article>
                </div>
                <template v-if="libraryItems.length"
                  ><h3>从漫剧工坊导入</h3>
                  <div class="co-library">
                    <article
                      class="co-libraryitem"
                      v-for="r in libraryItems"
                      :key="r.id"
                    >
                      <span class="co-img"
                        ><img
                          v-if="r.thumbnail_data_url"
                          :src="r.thumbnail_data_url"
                          alt=""
                      /></span>
                      <div class="co-stack">
                        <strong>{{ r.name }}</strong><button
                          class="co-btn co-small"
                          @click="importRole(r)"
                        >
                          导入 {{ r.images.length }} 张照片
                        </button>
                      </div>
                    </article>
                  </div>
                </template>
                <div class="co-foot co-end">
                  <button class="co-btn co-primary" @click="open('')">
                    完成选择
                  </button>
                </div>
              </section>
              <section v-else-if="panel === 'actor'">
                <div class="co-rolebody">
                  <div class="co-roleimages">
                    <input
                      ref="roleInput"
                      hidden
                      type="file"
                      multiple
                      accept="image/png,image/jpeg,image/webp"
                      @change="readPhotos(roleInput?.files || null)"
                    />
                    <div
                      class="co-portrait"
                      @dragover.prevent
                      @drop.prevent="
                        readPhotos($event.dataTransfer?.files || null)
                      "
                    >
                      <span v-if="auditionImage" class="co-img"
                        ><img :src="photos[auditionImage]" :alt="actor.name"
                      /></span>
                      <button
                        v-else
                        class="co-drop"
                        @click="roleInput?.click()"
                      >
                        <PhUploadSimple :size="30" />上传角色照片<span
                          >点击或拖入多张正面、侧面、全身和表情照</span
                        >
                      </button>
                    </div>
                    <div class="co-row co-between">
                      <strong>参考图 · {{ actor.photos.length }} 张</strong>
                      <button
                        class="co-btn co-small"
                        @click="roleInput?.click()"
                      >
                        <PhPlus />添加照片
                      </button>
                    </div>
                    <div class="co-photogrid">
                      <button
                        class="co-imagepick"
                        v-for="(key, i) in actor.photos"
                        :key="key"
                        :class="{ 'is-current': selectedPic === i }"
                        :aria-label="'参考图 ' + (i + 1)"
                        @click="selectedPic = i"
                      >
                        <span class="co-img"
                          ><img :src="photos[key]" alt="" /></span
                        ><span v-if="!i">主图</span>
                      </button>
                    </div>
                    <div v-if="auditionImage" class="co-row co-between">
                      <button
                        class="co-btn co-small"
                        :disabled="selectedPic === 0"
                        @click="
                          actor.photos.unshift(
                            ...actor.photos.splice(selectedPic, 1),
                          );
                          selectedPic = 0;
                        "
                      >
                        设为主图
                      </button>
                      <button
                        class="co-btn co-quiet co-small"
                        @click="
                          actor.photos.splice(selectedPic, 1);
                          selectedPic = 0;
                        "
                      >
                        <PhTrash />移除这张
                      </button>
                    </div>
                  </div>
                  <div class="co-stack">
                    <label class="co-field"
                      ><span>角色名</span
                      ><input
                        v-model="actor.name"
                        maxlength="50"
                        placeholder="例如，陈夏"
                    /></label>
                    <label class="co-field"
                      ><span>性格和说话方式</span
                      ><textarea
                        v-model="actor.personality"
                        rows="2"
                        maxlength="500"
                        placeholder="表面冷淡，紧张时话多，习惯用反问掩饰关心。"
                      />
                    </label>
                    <div class="co-row co-gap">
                      <button
                        class="co-btn co-small"
                        v-for="name in [
                          '温柔细腻',
                          '冷静克制',
                          '直率热情',
                          '幽默俏皮',
                        ]"
                        :key="name"
                        @click="actor.personality = name"
                      >
                        {{ name }}
                      </button>
                    </div>
                    <label class="co-field"
                      ><span>人物小传与妆造</span
                      ><textarea
                        v-model="actor.intro"
                        rows="4"
                        maxlength="1200"
                        placeholder="身份、经历、衣着和外貌，写下希望在每一镜保留的特点。"
                      />
                    </label>
                    <div class="co-row co-gap" v-if="allowExternal">
                      <button
                        class="co-btn co-small co-ai"
                        @click="
                          textProvider
                            ? design('profile')
                            : emit(
                                'settings',
                                desk.text === 'volcengine'
                                  ? 'volcengine'
                                  : 'openai',
                              )
                        "
                        :disabled="desk.text === 'manual'"
                      >
                        <PhSparkle />{{
                          textProvider ? "AI 补全人设" : "配置文本服务"
                        }}
                      </button>
                      <button
                        class="co-btn co-small co-ai"
                        @click="
                          imageProvider
                            ? design('portrait')
                            : emit(
                                'settings',
                                desk.image === 'openai'
                                  ? 'openai'
                                  : 'volcengine',
                              )
                        "
                        :disabled="desk.image === 'manual'"
                      >
                        <PhImage />{{
                          imageProvider ? "生成定妆照" : "配置图像服务"
                        }}
                      </button>
                    </div>
                    <p class="co-meta" v-if="imageProvider">
                      生成定妆照会把人设和前 3 张照片发送至{{
                        names[imageProvider]
                      }}。
                    </p>
                  </div>
                </div>
                <div class="co-foot">
                  <span class="co-hint">保存后可以在其他剧集复用。</span
                  ><button class="co-btn co-primary" @click="saveActor">
                    <PhCheck />保存并加入本剧
                  </button>
                </div>
              </section>
              <section v-else-if="!panel && p.step === 0">
                <div class="co-row co-between co-hero">
                  <div>
                    <h2>谁来出演？</h2>
                    <p>上传多角度照片，试镜后再定妆。</p>
                  </div>
                  <div class="co-row co-gap" v-if="p.roles.length">
                    <button class="co-btn" @click="editRole()">
                      <PhPlus />添加角色</button
                    ><button class="co-btn co-quiet" @click="library">
                      <PhUsers />从角色库选
                    </button>
                  </div>
                </div>
                <div v-if="p.roles.length" class="co-castgrid">
                  <article class="co-actor" v-for="r in p.roles" :key="r.id">
                    <button class="co-cover" @click="editRole(r)">
                      <span v-if="photos[r.photos[0]]" class="co-img"
                        ><img :src="photos[r.photos[0]]" :alt="r.name"
                      /></span>
                      <span v-else class="co-blank"><PhUser :size="52" /></span>
                      <span class="co-cardedit"><PhPencilSimple />人设</span>
                      <span class="co-caps"
                        ><strong>{{ r.name }}</strong
                        ><span>{{
                          r.personality || r.intro || "补充人物介绍与性格"
                        }}</span></span
                      >
                    </button>
                    <div class="co-actorfoot">
                      <button class="co-faces" @click="editRole(r)">
                        <span
                          v-for="key in r.photos.slice(0, 3)"
                          :key="key"
                          class="co-img"
                          ><img :src="photos[key]" alt="" /></span
                        ><span>{{ r.photos.length }} 张参考图</span>
                      </button>
                      <button class="co-btn co-small" @click="audition(r)">
                        <PhPlay />试镜
                      </button>
                    </div>
                  </article>
                </div>
                <div v-else class="co-empty">
                  <PhUserPlus :size="40" />
                  <h3>选择出场角色，也可以直接从画面开始</h3>
                  <div class="co-row">
                    <button class="co-btn co-primary" @click="editRole()">
                      <PhPlus />添加角色
                    </button>
                    <button class="co-btn" @click="library">
                      <PhUsers />从角色库选
                    </button>
                  </div>
                </div>
                <div class="co-foot">
                  <span class="co-hint"
                    >每镜最多参考 9
                    张图，先为每位出场角色选主图，再轮流补齐不同角度。</span
                  ><button class="co-btn co-primary" @click="go(1)">
                    {{
                      p.roles.length ? "下一步，写剧情" : "先写剧情或传首尾帧"
                    }}
                  </button>
                </div>
              </section>
              <section
                v-else-if="panel === 'dialogue'"
                class="co-stack co-written"
              >
                <ColabOneDramaInsert
                  label="在开头插入"
                  :photos="photos"
                  @insert="insert($event, -1)"
                />
                <article
                  class="co-stack co-talkscene"
                  v-for="(sh, i) in p.shots"
                  :key="sh.id"
                >
                  <div class="co-row co-between">
                    <strong class="co-beat"
                      ><b>第 {{ i + 1 }} 镜</b>{{ sh.title }}</strong
                    ><button
                      class="co-btn co-quiet co-small"
                      @click="
                        pick(i);
                        open('');
                      "
                    >
                      查看本镜
                    </button>
                  </div>
                  <p>{{ sh.desc }}</p>
                  <ColabOneDramaLines
                    :roles="p.roles"
                    :shot="sh"
                    :index="i"
                    :photos="photos"
                    @rewrite="textProvider ? rewrite(i) : open('settings')"
                    @library="library"
                    @checkpoint="checkpoint"
                    @insert="(kind, at) => insert(kind, i, at)"
                    @error="fail"
                  />
                </article>
                <div class="co-foot co-end">
                  <button class="co-btn co-primary" @click="open('')">
                    完成
                  </button>
                </div>
              </section>
              <section v-else-if="panel === 'refs' && s" class="co-stack">
                <h3>已选 {{ selectedImageCount }} / 9 张</h3>
                <p>
                  首帧、尾帧和构图各占一张。点击角色照片可以指定本镜优先使用的角度。
                </p>
                <div class="co-refs">
                  <div v-if="s.firstFrame">
                    <span class="co-img"
                      ><img :src="photos[s.firstFrame]" alt="" /></span
                    ><b>首帧</b>
                  </div>
                  <div v-if="s.lastFrame">
                    <span class="co-img"
                      ><img :src="photos[s.lastFrame]" alt="" /></span
                    ><b>尾帧</b>
                  </div>
                  <div v-if="s.image">
                    <span class="co-img"
                      ><img :src="photos[s.image]" alt="" /></span
                    ><b>构图</b>
                  </div>
                  <div v-for="r in refs" :key="r.photo">
                    <span class="co-img"
                      ><img :src="photos[r.photo]" :alt="r.name" /></span
                    ><b>{{ r.name }}</b>
                  </div>
                </div>
                <div
                  class="co-stack co-priority"
                  v-for="r in p.roles.filter(
                    (r) =>
                      !s.excludeCast && colabOneDramaCast(s).includes(r.id),
                  )"
                  :key="r.id"
                >
                  <strong>{{ r.name }}</strong>
                  <div class="co-photogrid">
                    <button
                      v-for="(key, i) in r.photos"
                      :key="key"
                      :disabled="s.locked"
                      :class="{
                        'is-current': (s.priority[r.id] || r.photos[0]) === key,
                      }"
                      class="co-imagepick"
                      :aria-label="r.name + '参考图 ' + (i + 1)"
                      @click="
                        checkpoint();
                        s.priority[r.id] = key;
                      "
                    >
                      <span class="co-img"
                        ><img :src="photos[key]" alt=""
                      /></span>
                    </button>
                  </div>
                </div>
                <div class="co-foot">
                  <button class="co-btn" @click="library">角色与妆造</button
                  ><button class="co-btn co-primary" @click="open('')">
                    完成
                  </button>
                </div>
              </section>
              <section v-else-if="!panel && p.step === 1">
                <div class="co-row co-between co-hero">
                  <div>
                    <h2>这一幕发生了什么？</h2>
                    <p v-if="!p.roles.length">
                      直接粘贴剧情，或上传首帧和尾帧。没有固定角色也能拍。
                    </p>
                    <p v-else-if="textProvider">
                      粘贴整段剧情，AI 会按角色性格自动编排分镜和台词。
                    </p>
                    <p v-else>
                      可直接粘贴现成剧本，空行换镜，用「角色名：台词」标明对白。
                    </p>
                  </div>
                  <div class="co-row co-gap">
                    <input
                      ref="scriptInput"
                      hidden
                      type="file"
                      accept="text/plain,.txt"
                      @change="importText"
                    />
                    <button
                      class="co-btn co-small co-quiet"
                      @click="scriptInput?.click()"
                    >
                      <PhUploadSimple />导入 TXT
                    </button>
                    <button
                      class="co-btn co-small co-quiet"
                      @click="open('projects')"
                    >
                      {{ p.format }} · {{ p.style }}<PhPencilSimple />
                    </button>
                  </div>
                </div>
                <section class="co-storybox">
                  <textarea
                    v-model="p.story"
                    rows="3"
                    maxlength="40000"
                    aria-label="整段剧情"
                    placeholder="粘贴整段剧情，不用写台词，也不用分镜。"
                    @paste="pasteStory"
                  />
                  <div class="co-row co-between co-storytools">
                    <div class="co-row co-gap co-cast-tags">
                      <button
                        class="co-person co-personality"
                        v-for="r in p.roles"
                        :key="r.id"
                        @click="editRole(r)"
                      >
                        <span v-if="photos[r.photos[0]]" class="co-img"
                          ><img :src="photos[r.photos[0]]" alt="" /></span
                        ><span class="co-blank" v-else><PhUser /></span>
                        <strong>{{ r.name }}</strong><span>{{
                          r.personality.slice(0, 10) || "设定性格"
                        }}</span
                        ><PhPencilSimple />
                      </button>
                    </div>
                    <div class="co-row co-gap">
                      <button
                        v-if="!p.story && !count"
                        class="co-btn co-quiet co-small"
                        @click="loadExample"
                      >
                        试试示例
                      </button>
                      <button
                        v-if="p.story"
                        class="co-btn co-quiet co-small"
                        @click="
                          checkpoint();
                          p.story = '';
                        "
                      >
                        清空
                      </button>
                      <button
                        v-if="p.story.trim()"
                        class="co-btn co-small"
                        @click="arrange(false)"
                      >
                        按原文分镜
                      </button>
                      <button
                        v-if="textProvider"
                        class="co-btn co-ai co-small"
                        :disabled="!p.story.trim()"
                        @click="arrange()"
                      >
                        <PhSparkle />{{ count ? "重新编排" : "AI 编排" }}
                      </button>
                      <button
                        v-else-if="allowExternal"
                        class="co-btn co-small co-ai"
                        @click="open('settings')"
                      >
                        <PhSparkle />设置 AI 编排
                      </button>
                    </div>
                  </div>
                  <span v-if="textProvider && !count" class="co-hint"
                    >首次粘贴或导入会把剧情与文字人设发送至{{
                      names[textProvider]
                    }}。可在创作设置中关闭。</span
                  >
                </section>
                <div v-if="!count" class="co-frame-start co-stack">
                  <div class="co-row co-between">
                    <div>
                      <h3>从画面开始</h3>
                      <p>一张就能开拍，也可以一次选两张。</p>
                    </div>
                    <button class="co-btn co-small" @click="insert('shot', -1)">
                      <PhPencilSimple />手动写分镜
                    </button>
                  </div>
                  <ColabOneDramaFrames
                    :photos="photos"
                    :allow-external="allowExternal"
                    @upload="loadFrames"
                  />
                </div>
                <template v-else-if="s">
                  <div class="co-row co-between co-arranged">
                    <div class="co-row co-gap">
                      <h3><PhFilmSlate />分镜与对白</h3>
                      <span class="co-meta"
                        >{{ count }} 镜 · {{ lineCount }} 句对白 ·
                        {{ total }} 秒</span
                      >
                    </div>
                    <div class="co-row co-gap">
                      <button
                        class="co-btn co-quiet co-small"
                        @click="open('dialogue')"
                      >
                        <PhFileText />全剧对白
                      </button>
                      <button
                        class="co-btn co-primary"
                        @click="
                          draft || pendingCut || !canShoot
                            ? go(2)
                            : shoot('draft')
                        "
                      >
                        <PhFilmSlate />{{
                          pendingCut
                            ? "查看拍摄进度"
                            : draft
                              ? "查看初剪"
                              : canShoot
                                ? "生成初剪"
                                : "预演全片"
                        }}
                      </button>
                    </div>
                  </div>
                  <div class="co-editpair co-written" :key="s.id">
                    <div class="co-stack">
                      <div class="co-row co-between">
                        <strong class="co-beat"
                          ><b>第 {{ p.index + 1 }} 镜</b>{{ s.title }}</strong
                        >
                        <button
                          v-if="s.locked"
                          class="co-btn co-small co-quiet"
                          @click="
                            checkpoint();
                            s.locked = false;
                          "
                        >
                          <PhLock />解锁
                        </button>
                        <button
                          v-else
                          class="co-btn co-small co-quiet"
                          :aria-expanded="advanced"
                          @click="advanced = !advanced"
                        >
                          <PhSlidersHorizontal />{{
                            advanced ? "收起调整" : "调整本镜"
                          }}
                        </button>
                      </div>
                      <fieldset class="co-stack" :disabled="s.locked">
                        <div v-if="s.kind !== 'shot'" class="co-row co-between">
                          <strong>{{ colabOneDramaKinds[s.kind] }}</strong>
                          <ASelect
                            v-if="s.kind === 'reaction'"
                            :disabled="s.locked"
                            v-model:value="s.cast[0]"
                            aria-label="反应角色"
                            :options="roleOptions"
                          />
                          <ASelect
                            :disabled="s.locked"
                            v-model:value="s.seconds"
                            aria-label="过场时长"
                            :options="durations"
                          />
                        </div>
                        <ColabOneDramaFrames
                          v-if="s.kind !== 'card'"
                          :shot="s"
                          :photos="photos"
                          :previous="p.shots[p.index - 1]?.lastFrame"
                          :allow-external="allowExternal"
                          :provider="
                            textProvider ? names[textProvider] : undefined
                          "
                          @upload="loadFrames"
                          @update="setFrames"
                          @infer="inferFrames"
                          @settings="open('settings')"
                        />
                        <div
                          v-if="s.kind === 'shot' && p.roles.length"
                          class="co-row co-gap co-frame-cast"
                        >
                          <button
                            class="co-btn co-small"
                            :aria-pressed="!!s.excludeCast"
                            :class="{ 'is-chosen': s.excludeCast }"
                            @click="
                              checkpoint();
                              if (s.excludeCast) delete s.excludeCast;
                              else s.excludeCast = true;
                            "
                          >
                            <PhCheck v-if="s.excludeCast" />角色不出镜
                          </button>
                          <span class="co-hint" v-if="s.excludeCast">{{
                            s.lines.length
                              ? "保留画外音，不带入角色照片。"
                              : "只按画面拍摄。"
                          }}</span>
                          <span class="co-hint" v-else>{{
                            colabOneDramaCast(s).map(roleName).join("、") ||
                            "未指定出场角色"
                          }}</span>
                          <button
                            class="co-btn co-quiet co-small"
                            v-if="!advanced"
                            @click="advanced = true"
                          >
                            选出场角色
                          </button>
                        </div>
                        <textarea
                          id="co-drama-desc"
                          class="co-written-desc"
                          :maxlength="s.kind === 'card' ? 80 : 3000"
                          :rows="s.kind === 'card' ? 1 : 2"
                          :placeholder="
                            s.kind === 'card'
                              ? '例如，三年后'
                              : s.kind === 'cutaway'
                                ? '例如，空荡的站台上，末班列车缓缓驶离。'
                                : colabOneDramaFramePrompt(s) ||
                                  '写下这一镜的画面和动作'
                          "
                          :aria-label="
                            s.kind === 'card' ? '时间字幕' : '本镜画面'
                          "
                          v-model="s.desc"
                        />
                        <div class="co-stack co-callout" v-if="advanced">
                          <label class="co-field"
                            ><span>镜头名</span
                            ><input v-model="s.title" maxlength="60"
                          /></label>
                          <template v-if="s.kind !== 'card'">
                            <div class="co-row co-gap" v-if="s.kind === 'shot'">
                              <span class="co-meta">出场</span>
                              <button
                                v-for="a in p.roles"
                                :key="a.id"
                                class="co-btn co-small"
                                :class="{
                                  'is-chosen':
                                    !s.excludeCast &&
                                    colabOneDramaCast(s).includes(a.id),
                                }"
                                :disabled="
                                  !s.excludeCast &&
                                  s.lines.some((l) => l.who === a.id)
                                "
                                @click="
                                  checkpoint();
                                  if (s.excludeCast) s.cast = [];
                                  delete s.excludeCast;
                                  s.cast = s.cast.includes(a.id)
                                    ? s.cast.filter((id) => id !== a.id)
                                    : [...s.cast, a.id];
                                "
                              >
                                {{ a.name }}
                              </button>
                            </div>
                            <div class="co-row co-gap">
                              <div class="co-field">
                                <span>时长</span>
                                <ASelect
                                  :disabled="s.locked"
                                  aria-label="镜头时长"
                                  v-model:value="s.seconds"
                                  :options="durations"
                                />
                              </div>
                              <label class="co-field"
                                ><span>景别</span
                                ><input
                                  v-model="s.frame"
                                  list="co-drama-frames"
                                  maxlength="120"
                              /></label>
                              <datalist id="co-drama-frames">
                                <option
                                  v-for="name in [
                                    '大远景',
                                    '远景',
                                    '全景',
                                    '中景',
                                    '近景',
                                    '特写',
                                    '大特写',
                                    '过肩镜头',
                                  ]"
                                  :key="name"
                                  :value="name"
                                />
                              </datalist>
                              <label class="co-field"
                                ><span>运镜</span
                                ><input
                                  v-model="s.camera"
                                  list="co-drama-camera"
                                  maxlength="160"
                              /></label>
                              <datalist id="co-drama-camera">
                                <option
                                  v-for="name in [
                                    '固定',
                                    '缓推',
                                    '拉远',
                                    '跟拍',
                                    '横移',
                                    '摇镜',
                                    '环绕',
                                    '手持',
                                    '升降',
                                    '移焦',
                                  ]"
                                  :key="name"
                                  :value="name"
                                />
                              </datalist>
                            </div>
                            <details class="co-notes">
                              <summary>场记与接戏 · 第 {{ s.take }} 条</summary>
                              <div class="co-stack">
                                <label class="co-field"
                                  ><span>场次与地点</span
                                  ><input v-model="s.scene" maxlength="300"
                                /></label>
                                <p
                                  v-if="
                                    p.index && p.shots[p.index - 1].continuity
                                  "
                                >
                                  上镜结束　{{
                                    p.shots[p.index - 1].continuity
                                  }}
                                </p>
                                <label class="co-field"
                                  ><span>接戏说明</span
                                  ><textarea
                                    v-model="s.continuity"
                                    maxlength="500"
                                    rows="2"
                                    placeholder="站位、光线、眼神、道具或动作的衔接"
                                  />
                                </label>
                                <label class="co-field"
                                  ><span>环境声</span
                                  ><input
                                    v-model="s.sound"
                                    maxlength="500"
                                    placeholder="雨声、列车驶过的声音"
                                /></label>
                              </div>
                            </details>
                          </template>
                          <div class="co-row co-between">
                            <button
                              class="co-btn co-quiet co-small"
                              @click="
                                checkpoint();
                                s.locked = true;
                                advanced = false;
                              "
                            >
                              <PhLock />锁定</button
                            ><button
                              class="co-btn co-small"
                              @click="advanced = false"
                            >
                              <PhCheck />完成调整
                            </button>
                          </div>
                        </div>
                      </fieldset>
                      <ColabOneDramaLines
                        :roles="p.roles"
                        :shot="s"
                        :index="p.index"
                        :photos="photos"
                        @rewrite="
                          textProvider ? rewrite(p.index) : open('settings')
                        "
                        @library="library"
                        @checkpoint="checkpoint"
                        @insert="(kind, at) => insert(kind, p.index, at)"
                        @error="fail"
                      />
                    </div>
                    <div class="co-stack co-shot-right">
                      <button
                        class="co-still"
                        :class="{ 'is-anchored': s.firstFrame || s.lastFrame }"
                        aria-label="试演这一镜"
                        @click="rehearse('trial')"
                      >
                        <span class="co-title-frame" v-if="s.kind === 'card'"
                          ><span>{{ s.desc }}</span></span
                        >
                        <span class="co-img" v-else-if="previewPhoto(s)"
                          ><img :src="previewPhoto(s)" alt=""
                        /></span>
                        <span v-else class="co-title-frame"
                          ><span>{{ s.title }}</span></span
                        >
                        <span class="co-film-tag"
                          >镜 {{ p.index + 1 }}　条 {{ s.take
                          }}{{
                            s.firstFrame
                              ? " · 首帧"
                              : s.lastFrame
                                ? " · 尾帧"
                                : ""
                          }}</span
                        >
                        <span class="co-bigplay"
                          ><PhPlay weight="fill" :size="22"
                        /></span>
                        <span class="co-staticline">{{
                          s.lines[0]?.text
                        }}</span>
                      </button>
                      <div class="co-row co-between">
                        <button
                          v-if="s.kind !== 'card'"
                          class="co-btn co-small co-quiet"
                          @click="open('refs')"
                        >
                          <PhImage />{{ selectedImageCount }}
                          张参考图
                        </button>
                        <span class="co-meta"
                          >{{
                            s.kind === "card"
                              ? "淡入淡出"
                              : s.frame + " · " + s.camera
                          }}
                          · {{ s.seconds }} 秒</span
                        >
                      </div>
                      <div class="co-row co-gap">
                        <input
                          ref="shotInput"
                          type="file"
                          hidden
                          accept="image/png,image/jpeg,image/webp"
                          @change="readPhotos(shotInput?.files || null, true)"
                        />
                        <button
                          v-if="s.kind !== 'card'"
                          :disabled="s.locked"
                          class="co-btn co-small"
                          @click="shotInput?.click()"
                        >
                          <PhUploadSimple />{{
                            s.image ? "替换构图" : "传构图"
                          }}
                        </button>
                        <button
                          v-if="s.image"
                          :disabled="s.locked"
                          class="co-btn co-tool"
                          aria-label="移除构图"
                          @click="
                            checkpoint();
                            s.image = '';
                          "
                        >
                          <PhX />
                        </button>
                        <button
                          class="co-btn co-small"
                          @click="rehearse('around')"
                        >
                          <PhPlay />连看前后
                        </button>
                        <button
                          class="co-btn co-small"
                          @click="rehearse('trial')"
                        >
                          试演本镜
                        </button>
                      </div>
                      <p
                        class="co-hint"
                        v-if="s.kind !== 'card' && !selectedImageCount"
                      >
                        当前按文字拍摄。人物照片或场景构图能帮助保持画面一致。
                      </p>
                    </div>
                  </div>
                </template>
              </section>
              <section v-else-if="watchable && frame.sh">
                <div class="co-row co-between co-hero" v-if="reviewing">
                  <div>
                    <h2>{{ version ? labels[version.pass] : "检查分镜" }}</h2>
                    <p>
                      {{ singleReview ? version?.plan.title : p.title }} ·
                      {{ p.format }} · {{ scenes.length }} 镜 ·
                      {{ clock(previewDuration) }}
                    </p>
                  </div>
                  <button class="co-btn co-small" @click="emit('outputs')">
                    <PhFolderOpen />作品库
                  </button>
                </div>
                <div class="co-review">
                  <div>
                    <div class="co-screen">
                      <video
                        v-if="movieUrl && reviewing"
                        :src="movieUrl"
                        ref="video"
                        :key="movieUrl"
                        playsinline
                        controls
                        preload="metadata"
                        @timeupdate="timeUpdate"
                        @loadedmetadata="!singleReview && seek(p.index)"
                        @error="
                          movieError = '无法播放该版本，请在作品库中打开。'
                        "
                      ></video>
                      <template v-else>
                        <button
                          class="co-drama-monitor"
                          :class="{
                            'is-anchored':
                              frame.sh.firstFrame || frame.sh.lastFrame,
                          }"
                          @click="play"
                          :aria-label="playing ? '暂停预演' : '播放预演'"
                        >
                          <span
                            v-if="frame.sh.kind === 'card'"
                            class="co-title-frame"
                            >{{ frame.sh.desc }}</span
                          >
                          <img
                            v-else-if="previewPhoto(frame.sh, frame.progress)"
                            :src="previewPhoto(frame.sh, frame.progress)"
                            alt=""
                          />
                          <span v-else>{{
                            frame.sh.desc || frame.sh.title
                          }}</span>
                          <span class="co-film-tag"
                            >参考图预演{{
                              frame.sh.lastFrame && frame.progress >= 0.5
                                ? " · 尾帧"
                                : frame.sh.firstFrame && frame.progress < 0.5
                                  ? " · 首帧"
                                  : ""
                            }}</span
                          ><span class="co-staticline">{{
                            frame.caption
                          }}</span>
                          <span class="co-bigplay" v-if="!playing"
                            ><PhPlay weight="fill"
                          /></span>
                        </button>
                        <div class="co-transport">
                          <button
                            class="co-btn co-tool"
                            @click="play"
                            :aria-label="playing ? '暂停' : '播放'"
                          >
                            <PhPause v-if="playing" /><PhPlay v-else />
                          </button>
                          {{ clock(previewTime)
                          }}<input
                            type="range"
                            aria-label="预演进度"
                            :max="previewDuration"
                            min="0"
                            step=".1"
                            v-model.number="previewTime"
                            @input="!panel && !singleReview && pick(frame.i)"
                          />{{ clock(previewDuration) }}
                        </div>
                      </template>
                    </div>
                    <p class="co-meta" v-if="movieError">{{ movieError }}</p>
                    <div class="co-row co-between" v-if="reviewing && result">
                      <span class="co-meta">{{ result.filename }}</span><button
                        class="co-btn co-small"
                        v-if="canDownload"
                        @click="download"
                      >
                        <PhDownloadSimple />保存视频
                      </button>
                    </div>
                    <p v-if="!movieUrl" class="co-meta">
                      参考图和字幕仅用于检查节奏，不占用 GPU。
                    </p>
                  </div>
                  <div v-if="panel === 'audition'" class="co-stack">
                    <h2>{{ actor.name }}</h2>
                    <p>{{ actor.personality }}</p>
                    <label class="co-field"
                      ><span>试镜台词</span
                      ><textarea
                        v-model="auditionText"
                        maxlength="200"
                        rows="3"
                      />
                    </label>
                    <div class="co-row co-gap">
                      <button
                        v-for="name in ['自然', '温柔', '克制', '激动']"
                        :key="name"
                        class="co-btn co-small"
                        :class="{ 'is-chosen': acting === name }"
                        @click="acting = name"
                      >
                        {{ name }}
                      </button>
                    </div>
                    <div class="co-photogrid">
                      <button
                        class="co-imagepick"
                        v-for="(key, i) in actor.photos"
                        :key="key"
                        :class="{ 'is-current': selectedPic === i }"
                        :aria-label="'试镜照片 ' + (i + 1)"
                        @click="selectedPic = i"
                      >
                        <span class="co-img"
                          ><img :src="photos[key]" alt=""
                        /></span>
                      </button>
                    </div>
                    <button class="co-btn" @click="editRole(actor)">
                      编辑人设
                    </button>
                  </div>
                  <div class="co-stack" v-else>
                    <div
                      v-if="reviewing && version && !result"
                      class="co-stack co-callout"
                      role="status"
                    >
                      <strong>{{
                        task?.state === "queued"
                          ? "已加入拍摄队列"
                          : working
                            ? "正在拍摄"
                            : task?.state === "failed"
                              ? "拍摄失败"
                              : task?.state === "cancelled"
                                ? "拍摄已取消"
                                : "正在同步作品"
                      }}</strong>
                      <progress
                        v-if="working"
                        max="1"
                        :value="task?.progress || 0"
                      ></progress>
                      <p>
                        {{
                          task?.error ||
                          task?.message ||
                          "可以先回到工作流，稍后从作品库查看。"
                        }}
                      </p>
                      <div class="co-row co-gap">
                        <button
                          v-if="working"
                          class="co-btn co-small"
                          @click="emit('cancel', version.task)"
                        >
                          取消任务
                        </button>
                        <button
                          v-else
                          class="co-btn co-small"
                          @click="emit('sync')"
                        >
                          刷新
                        </button>
                        <button
                          class="co-btn co-quiet co-small"
                          @click="go(count ? 1 : 0)"
                        >
                          返回分镜
                        </button>
                      </div>
                    </div>
                    <div v-if="singleReview" class="co-stack co-callout">
                      <h3>{{ version?.plan.title }}</h3>
                      <p>{{ frame.sh.desc }}</p>
                      <p v-for="line in frame.sh.lines" :key="line.id">
                        {{ roleName(line.who) }}　{{ line.text }}
                      </p>
                    </div>
                    <template v-else-if="s">
                      <div class="co-row co-between">
                        <h3>
                          {{ panel === "around" ? "前后衔接" : "当前镜头" }}
                        </h3>
                        <span class="co-meta"
                          >第 {{ p.index + 1 }} 镜 · 第 {{ s.take }} 条</span
                        >
                      </div>
                      <div class="co-callout co-stack">
                        <b>{{ s.title }} · {{ s.seconds }} 秒</b>
                        <p>{{ s.desc }}</p>
                        <p v-for="l in s.lines" :key="l.id">
                          {{ roleName(l.who) }}　{{ l.text }}
                        </p>
                        <span class="co-meta"
                          >{{ s.frame }} · {{ s.camera }} ·
                          {{ selectedImageCount }} 张参考图</span
                        >
                      </div>
                      <div class="co-row co-gap">
                        <button
                          class="co-btn co-small"
                          @click="
                            go(1);
                            advanced = true;
                          "
                        >
                          <PhPencilSimple />改这一镜
                        </button>
                        <button
                          v-if="reviewing && draft && s.kind !== 'card'"
                          class="co-btn co-small"
                          :disabled="s.locked || !canShoot || working"
                          @click="shoot('draft', true)"
                        >
                          <PhArrowsClockwise />重拍本镜
                        </button>
                        <button
                          class="co-btn co-small"
                          @click="
                            checkpoint();
                            s.locked = !s.locked;
                          "
                        >
                          <PhLock />{{ s.locked ? "解锁" : "锁定" }}
                        </button>
                      </div>
                    </template>
                    <div
                      v-if="reviewing && versionsReady.length"
                      class="co-versionbox"
                    >
                      <h3>版本</h3>
                      <button
                        v-for="v in versionsReady"
                        :key="v.task"
                        class="co-version"
                        :class="{ 'is-current': version?.task === v.task }"
                        @click="showVersion(v)"
                      >
                        <PhFilmSlate /><b>{{ labels[v.pass] }}</b
                        ><span>{{ matched(v) ? "当前分镜" : "恢复这版" }}</span>
                      </button>
                    </div>
                  </div>
                </div>
                <div v-if="!canShoot" class="co-row co-between co-callout">
                  <p>{{ blocked }}</p>
                  <button
                    v-if="needsUpgrade && !share"
                    class="co-btn co-small"
                    @click="emit('upgrade')"
                  >
                    热更新
                  </button>
                  <button
                    v-else-if="state.runtime.state !== 'ready' && !share"
                    class="co-btn co-small"
                    @click="emit('device')"
                  >
                    前往算力
                  </button>
                </div>
                <div class="co-foot">
                  <span class="co-hint"
                    >{{ autoRelease ? "已启用完成后自动释放算力。 " : ""
                    }}{{
                      reviewing && draft
                        ? "正式版保留分镜、台词和参考图，重新生成画面与声音。"
                        : "视频由 Colab GPU 拍摄，首次使用需下载模型。"
                    }}</span
                  >
                  <button
                    class="co-btn co-primary"
                    v-if="panel === 'audition'"
                    :disabled="!canShoot"
                    @click="shoot('audition')"
                  >
                    <PhFilmSlate />拍一条试镜
                  </button>
                  <button
                    class="co-btn co-primary"
                    v-else-if="panel === 'trial'"
                    :disabled="!canShoot"
                    @click="shoot('trial')"
                  >
                    拍摄这一镜 · 480P
                  </button>
                  <button
                    class="co-btn co-primary"
                    v-else-if="panel === 'around'"
                    @click="open('')"
                  >
                    完成
                  </button>
                  <button
                    v-else-if="
                      version?.pass === 'audition' || version?.pass === 'trial'
                    "
                    class="co-btn co-primary"
                    @click="go(version?.pass === 'audition' ? 0 : 1)"
                  >
                    返回创作
                  </button>
                  <button
                    v-else-if="pendingCut"
                    class="co-btn co-primary"
                    :disabled="working"
                    @click="showVersion(pendingCut)"
                  >
                    {{ working ? "拍摄中" : "查看拍摄进度" }}
                  </button>
                  <button
                    v-else-if="finalCut"
                    class="co-btn co-primary"
                    @click="showVersion(finalCut)"
                  >
                    查看正式版
                  </button>
                  <button
                    v-else-if="draft"
                    class="co-btn co-primary"
                    :disabled="!canShoot || working"
                    @click="shoot('final')"
                  >
                    <PhCheck />确认初剪，制作正式版 · 768P
                  </button>
                  <button
                    v-else
                    class="co-btn co-primary"
                    :disabled="!canShoot || working"
                    @click="shoot('draft')"
                  >
                    <PhFilmSlate />生成初剪 · 480P
                  </button>
                </div>
              </section>
              <div
                v-if="!panel && p.step > 0 && s && !singleReview"
                class="co-stack co-drama-timeline"
              >
                <div class="co-row co-between">
                  <h3>镜头顺序</h3>
                  <div class="co-row co-gap" v-if="p.step === 1">
                    <button
                      class="co-btn co-tool"
                      :disabled="!p.index || s.locked"
                      aria-label="前移一镜"
                      title="前移一镜"
                      @click="move(-1)"
                    >
                      <PhArrowUp />
                    </button>
                    <button
                      class="co-btn co-tool"
                      :disabled="p.index === count - 1 || s.locked"
                      aria-label="后移一镜"
                      title="后移一镜"
                      @click="move(1)"
                    >
                      <PhArrowDown />
                    </button>
                    <button
                      class="co-btn co-tool"
                      aria-label="复制本镜"
                      title="复制本镜"
                      @click="duplicate"
                    >
                      <PhCopy />
                    </button>
                    <button
                      class="co-btn co-tool"
                      aria-label="删除本镜"
                      title="删除本镜"
                      :disabled="s.locked"
                      @click="remove"
                    >
                      <PhTrash />
                    </button>
                    <button class="co-btn co-small" @click="insert('shot')">
                      <PhPlus />加一镜
                    </button>
                  </div>
                </div>
                <div class="co-strip">
                  <button
                    v-for="(sh, i) in p.shots"
                    :key="sh.id"
                    class="co-thumb"
                    :class="{ 'is-current': p.index === i }"
                    :aria-label="'第 ' + (i + 1) + ' 镜 ' + sh.title"
                    :aria-pressed="p.index === i"
                    @click="seek(i)"
                  >
                    <span class="co-img" v-if="previewPhoto(sh)"
                      ><img :src="previewPhoto(sh)" alt=""
                    /></span>
                    <span class="co-title-frame" v-else
                      ><span>{{
                        sh.kind === "card" ? sh.desc : sh.title
                      }}</span></span
                    >
                    <span class="co-idx">{{
                      String(i + 1).padStart(2, "0")
                    }}</span><span class="co-sec"
                      ><PhLock v-if="sh.locked" />{{ sh.seconds }}s</span
                    >
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
        <div role="status" v-if="notice" class="co-feedback">{{ notice }}</div>
        <footer class="co-tail">
          <span>{{ saveState }}</span><span>MiniMax H3-Base　/　Colab GPU</span>
        </footer>
      </div>
    </div>
  </ADrawer>
</template>
