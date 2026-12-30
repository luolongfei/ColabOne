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
  PhVideoCamera,
  PhPencilSimple,
  PhUsers,
  PhSlidersHorizontal,
  PhArrowCounterClockwise,
  PhArrowClockwise,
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
  PhLock,
  PhPause,
  PhCaretLeft,
  PhCaretRight,
  PhColumns,
  PhListChecks,
  PhSidebarSimple,
  PhDownloadSimple,
  PhFolderOpen,
  PhArrowsClockwise,
  PhUserPlus,
  PhFileText,
} from "@phosphor-icons/vue";
import {
  COLABONE_DRAMA_PRO_MIN_WIDTH,
  colabOneDramaDrawerWidth,
  readColabOneDramaLayout,
  resolveColabOneDramaLayout,
  saveColabOneDramaLayout,
  type ColabOneDramaLayoutMode,
} from "./colabOneDramaLayout";
import {
  colabOneCommand,
  isColabOneDesktopRuntime,
  colabOneExportWorkflowOutput,
  colabOneOutputPreviewURL,
} from "./api";
import { outputAssetText, outputBlobURL } from "./comfyui";
import { colabOneUploadAnimeEpisodeMedia } from "./colabOneAnimeMedia";
import {
  colabOneDramaPhoto,
  colabOneDramaCard,
  ColabOneDramaStorage,
} from "./colabOneDramaStorage";
import { colabOneDramaMusic } from "./colabOneDramaMusic";
import {
  COLABONE_DRAMA_READINGS_UPDATE,
  colabOneDramaNeedsReadingsUpdate,
} from "./colabOneDramaReadings";
import ColabOneDramaScore from "./ColabOneDramaScore.vue";
import ColabOneDramaSubtitles from "./ColabOneDramaSubtitles.vue";
import ColabOneDramaSubtitleOverlay from "./ColabOneDramaSubtitleOverlay.vue";
import {
  colabOneCleanDramaCues,
  colabOneDramaDefaultCardStyle,
  colabOneDramaDefaultSubtitles,
  colabOneDramaResolveCssFont,
  colabOneDramaSubtitlePlanSignature,
  colabOneDramaSubtitleText,
  colabOneDramaSubtitlesPayload,
  colabOneEstimateDramaCues,
  colabOneParseDramaASSTimeline,
  colabOneRegisterCustomFontFace,
  type ColabOneDramaCardStyle,
  type ColabOneDramaSubtitleConfig,
} from "./colabOneDramaSubtitles";
import {
  colabOneDramaMixLabel,
  colabOneDramaMixMatches,
} from "./colabOneDramaScore";
import ColabOneDramaDeliveryPanel from "./ColabOneDramaDelivery.vue";
import ColabOneDramaProjects from "./ColabOneDramaProjects.vue";
import ColabOneDramaIntermediateModal from "./ColabOneDramaIntermediateModal.vue";
import ColabOneDramaReviewModal, {
  type ColabOneDramaReviewEntry,
} from "./ColabOneDramaReviewModal.vue";
import {
  buildColabOneDramaShelfItems,
  type ColabOneDramaIntermediateBucket,
  type ColabOneDramaShelfItem,
} from "./colabOneDramaArtifacts";
import ColabOneDramaFrames from "./ColabOneDramaFrames.vue";
import ColabOneDramaBoards from "./ColabOneDramaBoards.vue";
import {
  colabOneDramaBoards,
  colabOneDramaBoardIssue,
  colabOneDramaBoardImage,
  colabOneDramaBoardTasks,
} from "./colabOneDramaBoards";
import ColabOneDramaBeatStrip from "./ColabOneDramaBeatStrip.vue";
import ColabOneDramaMotion from "./ColabOneDramaMotion.vue";
import {
  colabOneDramaMotionSource,
  colabOneDramaMotionIssue,
} from "./colabOneDramaMotion";
import { ColabOneDesktop } from "./colabOneBridge";
import {
  colabOneStageShots,
  type ColabOneStageMode,
} from "./colabOneDramaStage";
import {
  colabOneDramaOpenMotion,
  colabOneDramaCloseMotion,
} from "./colabOneDramaMotionUpload";
import ColabOneDramaCastPreview from "./ColabOneDramaCastPreview.vue";
import ColabOneDramaCameras from "./ColabOneDramaCameras.vue";
import {
  colabOneDramaCameraPlan,
  colabOneDramaCameras,
  colabOneDramaCameraFor,
  colabOneDramaDirectCamera,
  colabOneDramaUseCamera,
  type ColabOneDramaCamera,
} from "./colabOneDramaCameras";
import {
  colabOneDramaFile,
  colabOneOpenDramaFile,
  colabOneRestoreDramaLinks,
} from "./colabOneDramaFile";
import { triggerColabOneJsonDownload } from "./colabOneOutputProvenance";
import ColabOneDramaLines from "./ColabOneDramaLines.vue";
import {
  colabOneDramaIsDialogue,
  colabOneDramaParticipants,
  colabOneDramaSpeaker,
} from "./colabOneDramaSpeech";
import ColabOneDramaInsert from "./ColabOneDramaInsert.vue";
import {
  colabOneDramaCostume,
  colabOneDramaFolders,
  colabOneDramaPhotoLabel,
  colabOneDramaReplaceCostume,
} from "./colabOneDramaFolders";
import {
  colabOneDramaProject,
  colabOneDramaPhases as phases,
  colabOneDramaSnapshot,
  colabOneDramaShot,
  colabOneDramaId,
  colabOneDramaSeed,
  colabOneDramaCast,
  colabOneDramaContinuationIssue,
  colabOneDramaLinkShots,
  colabOneDramaPreviewStill,
  colabOneDramaRefs,
  colabOneDramaFrameCount,
  colabOneDramaFramePrompt,
  colabOneDramaArrange,
  colabOneDramaDirection,
  colabOneDramaParse,
  colabOneDramaLines,
  colabOneDramaInsert,
  colabOneDramaRemove,
  colabOneDramaMatches,
  colabOneDramaPayload,
  colabOneDramaVersionKey,
  type ColabOneDramaDelivery,
  colabOneDramaVisual,
  colabOneDramaKinds,
  type ColabOneDramaDesk,
  type ColabOneDramaProject,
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
  WorkflowOutput,
} from "./types";
import {
  colabOneCheckDramaPhotos,
  colabOneImportDramaInbox,
} from "./colabOneDramaInbox";
import {
  colabOneKeepDramaCast,
  colabOneDramaLibrary,
  colabOneSameDramaGallery,
  type ColabOneDramaEntry,
} from "./colabOneDramaLibrary";
import ColabOneDramaLibrary from "./ColabOneDramaLibrary.vue";
import ColabOneDramaGallery from "./ColabOneDramaGallery.vue";
import ColabOneDramaStills from "./ColabOneDramaStills.vue";
import ColabOneDramaSetup from "./ColabOneDramaSetup.vue";
import ColabOneDramaBeats from "./ColabOneDramaBeats.vue";
import ColabOneDramaSheet from "./ColabOneDramaSheet.vue";
import ColabOneDramaReview from "./ColabOneDramaReview.vue";
import ColabOneDramaDraftApproval from "./ColabOneDramaDraftApproval.vue";
import ColabOneDramaNeighborReview from "./ColabOneDramaNeighborReview.vue";
import type { ColabOneDramaNeighborFrames } from "./colabOneDramaNeighborFrames";
import {
  colabOneDramaCleanSource,
  colabOneDramaNeighborIssue,
} from "./colabOneDramaNeighborEdit";
import ColabOneDramaDirector from "./ColabOneDramaDirector.vue";
import {
  colabOneRunDramaDirector,
  colabOneDirectorMessage,
  type ColabOneDirectorMode,
  type ColabOneDirectorRun,
} from "./colabOneDramaDirectorRun";
import {
  colabOneDramaPendingTakes,
  colabOneDramaPreviousTake,
  colabOneDramaRetakePlan,
  colabOneDramaRetakePreview,
  colabOneDramaReviewFrame,
} from "./colabOneDramaRetakes";
import {
  colabOneDramaAction,
  colabOneDramaAutoCraft,
  colabOneDramaLineCue,
} from "./colabOneDramaAction";
import { colabOneDramaPhotoRisk } from "./colabOneDramaViews";
import "./colabOneDramaRetakes.css";
import {
  colabOneDramaDirectionInput,
  colabOneDramaCastInfo as castInfo,
} from "./colabOneDramaDirection";
import "./colabOneShortDrama.css";
import "./colabOneDramaDirector.css";
import "./colabOneDramaWorkspace.css";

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
const home = ref(true);
const fresh = colabOneDramaProject();
fresh.boards = colabOneDramaBoards();
const desk = ref<ColabOneDramaDesk>({
  current: "",
  projects: [],
  library: [],
  librarySeeded: true,
  text: "auto",
  image: "auto",
});
const photos = shallowReactive<Record<string, string>>({});
const catalog = colabOneDramaLibrary(
  () => desk.value.library,
  photos,
  props.share,
  () => desk.value.hiddenLibrary ?? [],
);
const p = computed(
  () => desk.value.projects.find((e) => e.id === desk.value.current) ?? fresh,
);
const s = computed(() => p.value.shots[p.value.index]);
const count = computed(() => p.value.shots.length);
const boardFocus = ref<string>();
const boardTasks = computed(() => colabOneDramaBoardTasks(p.value));
const approvedBoards = computed(
  () => boardTasks.value.filter((t) => t.status === "approved").length,
);
const shotBoard = computed(() => s.value && colabOneDramaBoardImage(p.value, s.value));
function reviewBoards(shot = "") {
  pauseReview();
  boardFocus.value = shot;
}
function editBoardShot(index: number) {
  boardFocus.value = undefined;
  go(1);
  pick(index);
}
// Existing saved workspaces store casting, shot editing and playback as 0, 1 and 2.
const dialogueRole = ref("");
const galleryId = ref("");
const galleryPhoto = ref("");
const castVisible = computed(() =>
  s.value && !s.value.excludeCast
    ? p.value.roles.filter((r) => colabOneDramaCast(s.value).includes(r.id))
    : [],
);
const editingStory = ref(false);
const camerasOpen = ref(false);
watch(
  () => s.value?.id,
  () => {
    camerasOpen.value = false;
  },
);
function applyCameras(
  items: { shot: ColabOneDramaShot; camera: ColabOneDramaCamera }[],
  sequence = false,
) {
  if (!items.length) return;
  checkpoint();
  for (const item of items)
    (sequence ? colabOneDramaUseCamera : colabOneDramaDirectCamera)(
      item.shot,
      item.camera,
    );
  camerasOpen.value = false;
  toast(
    (items.length === 1
      ? "已应用「" + items[0].camera.name + "」"
      : "已为 " + items.length + " 镜安排摄影技法") + "，可撤销",
  );
}
const compactStory = computed(
  () => !!count.value && !!p.value.story.trim() && !editingStory.value,
);
const total = computed(() => p.value.shots.reduce((n, v) => n + v.seconds, 0));
const lineCount = computed(() =>
  p.value.shots.reduce((n, v) => n + v.lines.length, 0),
);
const hasVoiceovers = computed(() =>
  p.value.shots.some((sh) =>
    sh.lines.some((l) => !colabOneDramaIsDialogue(l) && l.text.trim()),
  ),
);
const lineCountLabel = computed(() =>
  lineCount.value + (hasVoiceovers.value ? " 句台词" : " 句对白"),
);
const ready = ref(false),
  saveState = ref("正在打开本机草稿"),
  error = ref(""),
  busy = ref(""),
  notice = ref("");
const history = ref<
  { plan: ColabOneDramaPlan; library?: ColabOneDramaRole[] }[]
>([]);
const redoHistory = ref<
  { plan: ColabOneDramaPlan; library?: ColabOneDramaRole[] }[]
>([]);
const preferredLayout = ref<ColabOneDramaLayoutMode>(readColabOneDramaLayout());
const viewportWidth = ref(
  typeof window !== "undefined" ? window.innerWidth : 1280,
);
const narrowForPro = computed(
  () => viewportWidth.value < COLABONE_DRAMA_PRO_MIN_WIDTH,
);
const effectiveLayout = computed(() =>
  resolveColabOneDramaLayout(preferredLayout.value, viewportWidth.value),
);
const isPro = computed(() => !home.value && effectiveLayout.value === "pro");
const drawerWidth = computed(() =>
  colabOneDramaDrawerWidth(isPro.value ? "pro" : "standard"),
);
const proOutlineCollapsed = ref(false);
const proMonitorMode = ref<"frame" | "previs" | "anchors">("frame");
const proInspectorTab = ref<"basic" | "camera" | "motion" | "ai">("basic");
const fallbackBannerDismissed = ref(false);
const overlayPanelNames = new Set<Panel>([
  "library",
  "refs",
  "settings",
  "projects",
  "actor",
  "costumes",
]);
const isOverlayPanel = computed(() => overlayPanelNames.has(panel.value));
const activePanelTitle = computed(() =>
  panel.value ? panelTitles[panel.value] : "",
);
const proScenes = computed(() => {
  const groups: {
    name: string;
    items: { shot: ColabOneDramaShot; index: number }[];
  }[] = [];
  p.value.shots.forEach((shot, index) => {
    const name = shot.scene.trim() || "未标场次";
    let group = groups.at(-1);
    if (!group || group.name !== name) {
      group = { name, items: [] };
      groups.push(group);
    }
    group.items.push({ shot, index });
  });
  return groups;
});
function setLayoutMode(mode: ColabOneDramaLayoutMode) {
  preferredLayout.value = mode;
  saveColabOneDramaLayout(mode);
  fallbackBannerDismissed.value = false;
  if (mode === "pro" && narrowForPro.value) {
    toast("已记住专业模式偏好，窗口宽度达 960px 时将自动展开导演台");
    return;
  }
  if (mode === "pro" && directorOpen.value && p.value.step === 1 && count.value) {
    directorOpen.value = false;
    proInspectorTab.value = "ai";
  }
  toast(
    mode === "pro"
      ? "已切换至「专业导演台」（已记住偏好）"
      : "已切换至「标准模式」（已记住偏好）",
  );
}
function onViewportResize() {
  viewportWidth.value = window.innerWidth;
}
function phaseSubtitle(id: number) {
  if (id === 0)
    return p.value.roles.length
      ? p.value.roles.length + " 位角色"
      : "待选角";
  if (id === 3)
    return lineCount.value
      ? lineCountLabel.value
      : count.value
        ? "无对白"
        : "写剧本";
  if (id === 1)
    return count.value ? count.value + " 镜 · " + total.value + " 秒" : "待分镜";
  if (id === 4)
    return markedTakes.value.length
      ? markedTakes.value.length + " 镜待重拍"
      : count.value
        ? "核查场记"
        : "待排镜";
  if (id === 2)
    return finalCut.value
      ? "正式版已成"
      : draft.value
        ? "初剪 480P"
        : "待拍摄";
  return "";
}
const batch = ref<"import" | "infer" | "prepare" | "">("");
const stopBatch = ref(false);
const panelTitles = {
  projects: "工程设置",
  costumes: "更新定妆",
  library: "角色库",
  actor: "角色与妆造",
  settings: "创作设置",

  refs: "本镜参考图",
  trial: "试演这一镜",
  around: "连看前后",
  audition: "角色试镜",
};
type Panel = keyof typeof panelTitles | "";
const panel = ref<Panel>(""),
  advanced = ref(false);
type ColabOneDramaDeleteTarget =
  | { kind: "project"; project: ColabOneDramaProject }
  | { kind: "role"; entry: ColabOneDramaEntry; sourcePurged?: boolean };
const deleteDialog = ref<HTMLDialogElement>();
const deleteTarget = ref<ColabOneDramaDeleteTarget>();
const deleteSource = ref(false);
const deleting = ref(false);
const deleteError = ref("");
let subdrawerBackdropPressed = false;
let deleteBackdropPressed = false;
function onSubdrawerPointerdown(event: PointerEvent) {
  subdrawerBackdropPressed = event.target === event.currentTarget;
}
function onSubdrawerClick(event: MouseEvent) {
  const shouldClose =
    subdrawerBackdropPressed && event.target === event.currentTarget;
  subdrawerBackdropPressed = false;
  if (shouldClose) leavePanel();
}
function onDeleteDialogPointerdown(event: PointerEvent) {
  deleteBackdropPressed = event.target === deleteDialog.value;
}
function onDeleteDialogClick(event: MouseEvent) {
  const shouldClose =
    deleteBackdropPressed && event.target === deleteDialog.value;
  deleteBackdropPressed = false;
  if (shouldClose) cancelDelete();
}
const currentTask = computed({
  get: () => p.value.selectedTask || "",
  set: (id: string) => {
    p.value.selectedTask = id;
  },
});
let disposed = false,
  sessionEpoch = 0,
  dirty = false,
  canSave = false,
  saveTimer = 0,
  toastTimer = 0,
  saveQueue: Promise<void> = Promise.resolve();
function enqueueSave<T>(fn: () => Promise<T>): Promise<T> {
  const next = saveQueue.then(fn, fn);
  saveQueue = next.then(
    () => undefined,
    () => undefined,
  );
  return next;
}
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
  if (!canSave || !dirty || deleting.value) return;
  dirty = false;
  try {
    await enqueueSave(() => db.save(desk.value, photos));
    if (!dirty) saveState.value = "已保存到本机";
  } catch {
    dirty = true;
    saveState.value = "本机存储不足，修改尚未保存";
  }
}
watch(
  desk,
  () => {
    if (!ready.value || !canSave || deleting.value) return;
    dirty = true;
    saveState.value = "保存中";
    clearTimeout(saveTimer);
    saveTimer = window.setTimeout(save, 350);
  },
  { deep: true, flush: "sync" },
);
onMounted(async () => {
  window.addEventListener("pagehide", save);
  window.addEventListener("keydown", onStudioKeydown);
  window.addEventListener("resize", onViewportResize);
  try {
    const data = await db.open(props.scope);
    if (disposed) {
      db.close();
      return;
    }
    if (data.desk) {
      desk.value = data.desk;
      if (!data.desk.projects.some((v) => v.id === data.desk?.current))
        desk.value.current = "";
    }
    for (const project of desk.value.projects) {
      if ("suspenseCamera" in project) {
        project.autoCamera ??= project.suspenseCamera === true;
        delete project.suspenseCamera;
      }
    }
    Object.assign(photos, data.photos);
    canSave = true;
    saveState.value = "本机自动保存";
  } catch {
    saveState.value = "无法访问本机存储，当前仅临时编辑";
  }
  if (canSave) {
    try {
      const imported = await colabOneImportDramaInbox(
        props,
        db,
        desk.value,
        photos,
        () => outputs.value,
        () => disposed,
        (text) => (notice.value = text),
      );
      if (disposed) return;
      notice.value = "";
      if (imported.added)
        toast("已将 " + imported.added + " 个本机工程加入「我的工程」");
      if (imported.failed)
        error.value = imported.storageFull
          ? "本机存储空间不足，请腾出空间后重新打开短剧片场。"
          : imported.failed +
            " 个本机工程未能导入，请检查工程文件后重新打开短剧片场。";
      if (desk.value.projects.some((project) => project.pendingLinks))
        emit("sync");
    } catch {
      error.value = "无法读取本机工程目录，重新打开短剧片场可重试。";
    }
  }
  if (disposed) return;
  if (!desk.value.librarySeeded) {
    const before = desk.value.library.length;
    for (const project of desk.value.projects)
      colabOneKeepDramaCast(desk.value, project.roles);
    desk.value.librarySeeded = true;
    ready.value = true;
    if (desk.value.library.length !== before && canSave) {
      dirty = true;
      void save();
    }
  } else {
    ready.value = true;
  }
});
onBeforeUnmount(() => {
  disposed = true;
  sessionEpoch += 1;
  stageRun.value?.abort();
  directorRun.value?.abort();
  catalog.close();
  clearTimeout(toastTimer);
  clearTimeout(syncTimer);
  stopPreview();
  window.removeEventListener("pagehide", save);
  window.removeEventListener("keydown", onStudioKeydown);
  window.removeEventListener("resize", onViewportResize);
  void save()
    .then(() => saveQueue)
    .then(() => db.flush())
    .finally(() => db.close());
});
function checkpoint(force = false) {
  const snap = colabOneDramaSnapshot(p.value);
  const last = history.value[history.value.length - 1];
  if (
    !force &&
    last &&
    !last.library &&
    JSON.stringify(last.plan) === JSON.stringify(snap)
  ) {
    return;
  }
  history.value.push({ plan: snap });
  if (history.value.length > 25) history.value.shift();
  redoHistory.value = [];
}
function checkpointCast() {
  checkpoint(true);
  history.value[history.value.length - 1].library = clone(desk.value.library);
}
function restore(plan: ColabOneDramaPlan) {
  Object.assign(p.value, clone(plan));
  if (!plan.boards) delete p.value.boards;
  if (!plan.subtitles) delete p.value.subtitles;
  if (!plan.cardStyle) delete p.value.cardStyle;
  p.value.autoCamera = plan.autoCamera;
  p.value.scoreMode = plan.scoreMode;
  p.value.index = Math.max(0, Math.min(p.value.index, count.value - 1));
  if (!count.value && [2, 4].includes(p.value.step)) p.value.step = 3;
  advanced.value = false;
  currentTask.value = "";
  open("");
}
function undo() {
  const last = history.value.pop();
  if (last) {
    redoHistory.value.push({
      plan: colabOneDramaSnapshot(p.value),
      ...(last.library ? { library: clone(desk.value.library) } : {}),
    });
    if (redoHistory.value.length > 25) redoHistory.value.shift();
    if (last.library) desk.value.library = last.library;
    restore(last.plan);
    toast("已撤销");
  }
}
function redo() {
  const next = redoHistory.value.pop();
  if (next) {
    history.value.push({
      plan: colabOneDramaSnapshot(p.value),
      ...(next.library ? { library: clone(desk.value.library) } : {}),
    });
    if (history.value.length > 25) history.value.shift();
    if (next.library) desk.value.library = next.library;
    restore(next.plan);
    toast("已重做");
  }
}
function open(next: Panel) {
  if (next !== "costumes") pendingCostumes.value = undefined;
  compareAt = undefined;
  camerasOpen.value = false;
  if (next) directorOpen.value = false;
  stopPreview();
  error.value = "";
  panel.value = next;
  if (!overlayPanelNames.has(next)) {
    void nextTick(() =>
      document
        .querySelector("#co-short-drama .co-body")
        ?.scrollTo({ top: 0 }),
    );
  }
}
function go(i: number) {
  if (i !== 2 && reviewing.value) timeUpdate();
  dialogueRole.value = "";
  open("");
  editingStory.value = false;
  p.value.step = i;
  advanced.value = false;
  currentTask.value = "";
  if (i === 2) {
    const latest =
      pendingCut.value ||
      finalCut.value ||
      (selectedDelivery.value && draft.value) ||
      activeVersions.value.find((v) => matched(v) && outputOf(v));
    currentTask.value = latest?.task || "";
    seek(p.value.index);
  }
}
function projectHome() {
  if (reviewing.value) timeUpdate();
  sessionEpoch += 1;
  home.value = true;
  directorOpen.value = false;
  open("");
  void save();
}

const shelfIntermediateSeries = ref("");
const shelfReviewOpen = ref(false);
const shelfReviewEntries = ref<ColabOneDramaReviewEntry[]>([]);
const shelfReviewActiveId = ref("");
const shelfReviewInitialOutputId = ref("");
const shelfReviewDownloadingIds = ref<Record<string, boolean>>({});

const activeShelfIntermediateItem = computed<ColabOneDramaShelfItem | null>(() => {
  const series = shelfIntermediateSeries.value;
  if (!series) return null;
  const items = buildColabOneDramaShelfItems(
    desk.value.projects,
    outputs.value,
    desk.value.current,
  );
  return (
    items.find(
      (it) => it.kind === "intermediate" && it.seriesName === series,
    ) || null
  );
});
watch(activeShelfIntermediateItem, (item) => {
  if (!item && shelfIntermediateSeries.value) {
    shelfIntermediateSeries.value = "";
  }
});

function openShelfIntermediates(item: ColabOneDramaShelfItem) {
  shelfIntermediateSeries.value = item.seriesName;
}

function closeShelfIntermediates() {
  shelfIntermediateSeries.value = "";
}

function openShelfDeliverableReview(
  target: ColabOneDramaShelfItem,
  outputId?: string,
) {
  const allItems = buildColabOneDramaShelfItems(
    desk.value.projects,
    outputs.value,
    desk.value.current,
  );
  const sameSeries = allItems.filter(
    (it) =>
      it.kind !== "intermediate" &&
      it.seriesName === target.seriesName &&
      it.deliverableOutputs.length > 0,
  );
  const pool = sameSeries.length > 0 ? sameSeries : [target];
  shelfReviewEntries.value = pool.map((it) => ({
    id: it.id,
    title: it.cutLabel ? `${it.displayTitle} · ${it.cutLabel}` : it.displayTitle,
    shortLabel:
      it.kind === "compilation"
        ? "全剧合集"
        : it.episodeNumber !== null
          ? `第 ${it.episodeNumber} 集`
          : it.displayTitle,
    seriesName: it.seriesName,
    reviewKey: it.reviewKey,
    projectId: it.project?.id,
    outputs: it.deliverableOutputs,
    versionCuts: it.versionCuts,
  }));
  shelfReviewActiveId.value = target.id;
  shelfReviewInitialOutputId.value =
    outputId || target.deliverableOutputs[0]?.id || "";
  shelfReviewOpen.value = true;
}

function playShelfIntermediateClip(
  clip: import("./types").WorkflowOutput,
  bucket: ColabOneDramaIntermediateBucket,
) {
  const series = shelfIntermediateSeries.value;
  shelfReviewEntries.value = bucket.items.map((item, idx) => ({
    id: `inter:${item.id}`,
    title: `${bucket.title} · ${item.filename}`,
    shortLabel: `#${idx + 1}`,
    seriesName: series,
    reviewKey: "",
    outputs: [item],
  }));
  shelfReviewActiveId.value = `inter:${clip.id}`;
  shelfReviewInitialOutputId.value = clip.id;
  shelfReviewOpen.value = true;
}

function closeShelfReview() {
  shelfReviewOpen.value = false;
  shelfReviewActiveId.value = "";
  shelfReviewInitialOutputId.value = "";
}

async function downloadReviewOutput(item: WorkflowOutput) {
  if (!props.canDownload) return;
  if (!item?.id || shelfReviewDownloadingIds.value[item.id]) return;
  shelfReviewDownloadingIds.value = {
    ...shelfReviewDownloadingIds.value,
    [item.id]: true,
  };
  try {
    await colabOneExportWorkflowOutput(item.id);
  } catch (e) {
    fail(e);
  } finally {
    const next = { ...shelfReviewDownloadingIds.value };
    delete next[item.id];
    shelfReviewDownloadingIds.value = next;
  }
}

function openProjectFromModal(projectId: string) {
  closeShelfIntermediates();
  closeShelfReview();
  switchProject(projectId);
}
function switchProject(id?: string) {
  sessionEpoch += 1;
  editingStory.value = false;
  if (!id) {
    const item = colabOneDramaProject();
    item.boards = colabOneDramaBoards();
    desk.value.projects.unshift(item);
    id = item.id;
  }
  if (!desk.value.projects.some((item) => item.id === id)) return;
  if (id !== desk.value.current) {
    history.value = [];
    redoHistory.value = [];
  }
  desk.value.current = id;
  home.value = false;
  dialogueRole.value = "";
  advanced.value = false;
  open("");
}
function nextEpisode() {
  if (busy.value || home.value) return;
  const from = p.value;
  const episode = colabOneDramaProject();
  episode.title = (from.title.trim() || "未命名短剧").slice(0, 113) + " · 下一集";
  episode.boards = colabOneDramaBoards(from);
  episode.roles = clone(from.roles);
  episode.style = from.style;
  episode.format = from.format;
  episode.step = 3;
  desk.value.projects.unshift(episode);
  switchProject(episode.id);
  toast("新一集已沿用角色定妆、场景母版和画风，请填写剧本");
}
async function askDeleteProject(id: string) {
  if (busy.value || deleteDialog.value?.open) return;
  const project = desk.value.projects.find((item) => item.id === id);
  if (!project) return;
  deleteTarget.value = { kind: "project", project };
  deleteSource.value = false;
  deleteError.value = "";
  await nextTick();
  deleteDialog.value?.showModal();
}
async function askDeleteLibraryRole(entry: ColabOneDramaEntry) {
  if (busy.value || deleteDialog.value?.open) return;
  const live =
    libraryEntries.value.find((item) => item.role.id === entry.role.id) ??
    entry;
  deleteTarget.value = { kind: "role", entry: live };
  deleteSource.value = false;
  deleteError.value = "";
  await nextTick();
  deleteDialog.value?.showModal();
}
function restoreHiddenLibraryRoles() {
  const count = catalog.hiddenCount.value;
  if (!desk.value.hiddenLibrary?.length) return;
  delete desk.value.hiddenLibrary;
  toast(count ? "已恢复 " + count + " 位角色" : "已恢复角色显示");
}
function cancelDelete() {
  if (deleting.value) return;
  deleteDialog.value?.close();
  deleteTarget.value = undefined;
  deleteSource.value = false;
}
async function confirmDelete() {
  const target = deleteTarget.value;
  if (!target) return;
  if (target.kind === "project") return deleteProject(target.project);
  return deleteLibraryRole(target.entry, deleteSource.value);
}
async function deleteProject(target: ColabOneDramaProject) {
  const previous = desk.value;
  if (busy.value || !previous.projects.includes(target)) return;
  const current = previous.current === target.id;
  const next = {
    ...previous,
    current: current ? "" : previous.current,
    projects: previous.projects.filter((item) => item !== target),
  };
  // Commit the new list and its referenced photos together. A pending autosave
  // must not write the old list back while this transaction is in flight.
  clearTimeout(saveTimer);
  deleting.value = true;
  busy.value = "正在删除工程";
  deleteError.value = "";
  try {
    await saveQueue;
    if (canSave) await enqueueSave(() => db.save(next, photos));
    desk.value = next;
    dirty = false;
    if (canSave) saveState.value = "已保存到本机";
  } catch {
    deleteError.value = "本机存储写入失败，工程已保留。请重试。";
    return;
  } finally {
    deleting.value = false;
    busy.value = "";
    if (dirty) void save();
  }
  if (disposed) return;
  cancelDelete();
  if (current) {
    history.value = [];
    redoHistory.value = [];
  }
  if (!home.value) projectHome();
  toast("已删除工程《" + (target.title.trim() || "未命名短剧") + "》");
}
async function deleteLibraryRole(
  entry: ColabOneDramaEntry,
  removeSource: boolean,
) {
  const previous = desk.value;
  if (busy.value) return;
  const purgeLinked =
    removeSource &&
    entry.origin === "定妆库" &&
    catalog.desktop &&
    Boolean(entry.canDeleteSource);
  const purgeAnime = removeSource && !props.share && Boolean(entry.animeCastId);
  const alreadyPurged =
    deleteTarget.value?.kind === "role" &&
    deleteTarget.value.entry.role.id === entry.role.id &&
    Boolean(deleteTarget.value.sourcePurged);
  const nextLibrary = previous.library.filter(
    (item) =>
      item.id !== entry.role.id &&
      !(
        entry.origin === "定妆库" && colabOneSameDramaGallery(item, entry.role)
      ),
  );
  const isAnimeRole =
    entry.origin === "漫剧工坊" ||
    Boolean(entry.animeCastId) ||
    entry.role.id.startsWith("anime_");
  const needsHide =
    (entry.origin === "定妆库" && !purgeLinked) ||
    (isAnimeRole && !purgeAnime);
  const prevHidden = previous.hiddenLibrary ?? [];
  const hiddenSet = new Set(prevHidden);
  if (needsHide) hiddenSet.add(entry.role.id);
  else hiddenSet.delete(entry.role.id);
  const nextHidden = [...hiddenSet];
  const libraryChanged = nextLibrary.length !== previous.library.length;
  const hiddenChanged =
    nextHidden.length !== prevHidden.length ||
    nextHidden.some((id, i) => id !== prevHidden[i]);
  const needsDeskSave = libraryChanged || hiddenChanged;
  if (!purgeLinked && !purgeAnime && !needsDeskSave) return;
  const next: ColabOneDramaDesk = {
    ...previous,
    librarySeeded: true,
    library: nextLibrary,
  };
  if (nextHidden.length) next.hiddenLibrary = nextHidden;
  else delete next.hiddenLibrary;
  // Commit external source deletion and local storage updates without racing autosave.
  clearTimeout(saveTimer);
  deleting.value = true;
  busy.value = purgeLinked || purgeAnime ? "正在彻底删除角色" : "正在删除角色";
  deleteError.value = "";
  try {
    if (!alreadyPurged) {
      try {
        if (purgeLinked) {
          await catalog.deleteLinkedRole(entry.role.id);
          if (deleteTarget.value?.kind === "role") {
            deleteTarget.value.sourcePurged = true;
          }
        } else if (purgeAnime && entry.animeCastId) {
          await catalog.deleteAnimeRole(entry.animeCastId);
          if (deleteTarget.value?.kind === "role") {
            deleteTarget.value.sourcePurged = true;
          }
        }
      } catch (e) {
        deleteError.value =
          e instanceof Error && e.message
            ? e.message
            : "删除源角色失败，角色已保留。请重试。";
        return;
      }
    }
    if (needsDeskSave) {
      try {
        await saveQueue;
        if (canSave) await enqueueSave(() => db.save(next, photos));
        desk.value = next;
        dirty = false;
        if (canSave) saveState.value = "已保存到本机";
      } catch {
        deleteError.value =
          purgeLinked || purgeAnime
            ? "源角色已删除，但本机存储写入失败。请重试。"
            : "本机存储写入失败，角色已保留。请重试。";
        return;
      }
    }
  } finally {
    deleting.value = false;
    busy.value = "";
    if (dirty) void save();
  }
  if (disposed) return;
  if (libraryChanged) protectLibraryEdits();
  cancelDelete();
  if (
    (panel.value === "library" &&
      libraryDetails.value &&
      selectedLibraryRole.value?.id === entry.role.id) ||
    (panel.value === "actor" &&
      actorInLibrary.value &&
      actor.value.id === entry.role.id)
  ) {
    library();
  }
  toast(
    purgeLinked
      ? "已彻底删除「" + entry.role.name + "」及定妆库文件夹"
      : purgeAnime
        ? "已从角色库与漫剧工坊彻底删除「" + entry.role.name + "」"
        : entry.origin === "本机"
          ? "已从角色库删除「" + entry.role.name + "」"
          : "已从短剧片场角色库移除「" + entry.role.name + "」",
  );
}
const projectInput = ref<HTMLInputElement>();
async function importProject(file?: File) {
  if (!file || busy.value) return;
  if (projectInput.value) projectInput.value.value = "";
  error.value = "";
  busy.value = "正在打开剧集和参考图";
  try {
    const next = await colabOneOpenDramaFile(
      file,
      new Set(desk.value.projects.map((item) => item.id)),
      outputs.value,
    );
    await colabOneCheckDramaPhotos(next.photos, () => disposed);
    if (disposed) return;
    Object.assign(photos, next.photos);
    colabOneKeepDramaCast(desk.value, next.project.roles);
    desk.value.projects.unshift(next.project);
    switchProject(next.project.id);
    if (next.project.pendingLinks) emit("sync");
    toast("已打开「" + next.project.title + "」，其他剧集已保留");
  } catch (e) {
    fail(
      e instanceof SyntaxError || e instanceof DOMException
        ? "无法读取工程，请检查文件和图片是否完整。"
        : e,
    );
  } finally {
    busy.value = "";
  }
}
function exportProject() {
  if (props.share && !props.canDownload) return;
  try {
    const file = colabOneDramaFile(p.value, photos);
    triggerColabOneJsonDownload(
      file,
      (p.value.title.trim() || "未命名短剧") + ".colabone.json",
    );
  } catch (e) {
    fail(e);
  }
}
function attachMotion(data: string, label: string) {
  const shot = s.value;
  if (!shot || shot.locked || shot.kind === "card") return;
  checkpoint();
  const key = colabOneDramaId();
  photos[key] = data;
  delete shot.stage;
  shot.motion = {
    key,
    label,
    enabled: false,
    source: colabOneDramaMotionSource(shot, p.value),
  };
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
const selectedPic = ref(0);
const actorInLibrary = ref(false);
const editingLibraryRole = computed(() =>
  actorInLibrary.value
    ? desk.value.library.find((r) => r.id === actor.value.id)
    : undefined,
);
const editingLibraryEntry = computed<ColabOneDramaEntry | undefined>(() => {
  const saved = editingLibraryRole.value;
  if (!saved) return undefined;
  const animeId = catalog.animeCastId(saved.id);
  return {
    role: saved,
    origin: "本机",
    ...(animeId ? { animeCastId: animeId, canDeleteSource: !props.share } : {}),
  };
});
const roleInput = ref<HTMLInputElement>(),
  folderInput = ref<HTMLInputElement>(),
  shotInput = ref<HTMLInputElement>(),
  scriptInput = ref<HTMLInputElement>();
const auditionText = ref("好久不见，你还记得我吗？"),
  acting = ref("自然");
const auditionImage = computed(() => actor.value.photos[selectedPic.value]);
function editRole(r?: ColabOneDramaRole, libraryOnly = false) {
  sessionEpoch += 1;
  actorInLibrary.value = libraryOnly || home.value;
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
type ColabOneCostumeImport = {
  fromLibrary?: boolean;
  libraryOnly?: boolean;
  updateLibrary?: boolean;
  additions: ColabOneDramaRole[];
  changes: {
    previous: ColabOneDramaRole;
    next: ColabOneDramaRole;
    selected: boolean;
    updateIntro: boolean;
  }[];
  images: Record<string, string>;
};
const pendingCostumes = ref<ColabOneCostumeImport>();

function applyCostumes(batch: ColabOneCostumeImport) {
  const changes = batch.changes.filter((item) => item.selected);
  if (!changes.length && !batch.additions.length) return open("");
  if (batch.libraryOnly) protectLibraryEdits();
  else if (batch.updateLibrary) checkpointCast();
  else checkpoint();
  for (const { previous, next, updateIntro } of changes) {
    const role = { ...next, intro: updateIntro ? next.intro : previous.intro };
    if (!batch.libraryOnly) colabOneDramaReplaceCostume(p.value, role);
    if (!batch.libraryOnly && !batch.updateLibrary) continue;
    const i = desk.value.library.findIndex(
      (item) => item.id === role.id || item.name === role.name,
    );
    if (i < 0) desk.value.library.push(clone(role));
    else {
      const original = desk.value.library[i];
      desk.value.library[i] = clone({
        ...original,
        photos: role.photos,
        photoLabels: role.photoLabels,
        intro: updateIntro ? role.intro : original.intro,
      });
    }
  }
  if (!batch.libraryOnly) p.value.roles.push(...batch.additions);
  colabOneKeepDramaCast(desk.value, batch.additions);
  const roles = [...batch.additions, ...changes.map(({ next }) => next)];
  for (const role of roles)
    for (const key of role.photos)
      if (batch.images[key]) photos[key] = batch.images[key];
  if (batch.libraryOnly) library();
  else open("");
  const summary = [
    batch.additions.length && "已加入 " + batch.additions.length + " 人",
    changes.length && "已更新 " + changes.length + " 人的定妆",
    roles.reduce((sum, role) => sum + role.photos.length, 0) + " 张照片",
  ];
  toast(
    summary.filter(Boolean).join(" · ") +
      (batch.libraryOnly ? "，已存入角色库" : "，可撤销"),
  );
}
async function importFolders(files: FileList | null | undefined) {
  if (!files?.length || busy.value) return;
  const libraryOnly = panel.value === "library" || home.value;
  const source = Array.from(files);
  if (folderInput.value) folderInput.value.value = "";
  const project = p.value;
  error.value = "";
  busy.value = "正在读取定妆资料";
  batch.value = "import";
  stopBatch.value = false;
  try {
    const folders = await colabOneDramaFolders(source);
    const names = new Set<string>();
    const additions: ColabOneDramaRole[] = [];
    const changes: ColabOneCostumeImport["changes"] = [];
    const incoming: Record<string, string> = {};
    for (const group of folders) {
      if (names.has(group.name))
        throw new Error("有多个文件夹叫「" + group.name + "」，请分别导入。");
      names.add(group.name);
      const role: ColabOneDramaRole = {
        id: colabOneDramaId(),
        name: group.name,
        intro: group.intro,
        personality: group.personality,
        photos: [],
      };
      for (const file of group.files) {
        if (disposed || project !== p.value) return;
        if (stopBatch.value) return toast("已取消导入，本剧未改变");
        busy.value =
          "整理" +
          role.name +
          "的定妆照 · " +
          (role.photos.length + 1) +
          "/" +
          group.files.length;
        let pic;
        try {
          pic = await colabOneDramaPhoto(file);
        } catch {
          throw new Error(
            "「" +
              role.name +
              "」的 " +
              file.name +
              " 无法读取。请选择 24 MB 以内的有效照片，本次未导入。",
          );
        }
        role.photos.push(pic.id);
        (role.photoLabels ??= {})[pic.id] = colabOneDramaPhotoLabel(
          file,
          role.name,
        );
        incoming[pic.id] = pic.url;
      }
      const previous = (libraryOnly ? desk.value.library : project.roles).find(
        (r) => r.name === role.name,
      );
      if (!previous) additions.push(role);
      else {
        const next = colabOneDramaCostume(previous, role, photos, incoming);
        if (next)
          changes.push({ previous, next, selected: true, updateIntro: true });
      }
    }
    if (disposed || project !== p.value) return;
    if (stopBatch.value) return toast("已取消导入，本剧未改变");
    const staged = { additions, changes, images: incoming, libraryOnly };
    if (changes.length) {
      pendingCostumes.value = staged;
      return open("costumes");
    }
    if (!additions.length)
      return toast(
        libraryOnly ? "角色库已收录这些定妆照" : "本剧已在使用这些定妆照",
      );
    applyCostumes(staged);
  } catch (e) {
    fail(e);
  } finally {
    batch.value = "";
    busy.value = "";
  }
}
async function readPhotos(files: FileList | null, frame = false) {
  if (!files?.length || busy.value) return;
  const epoch = sessionEpoch;
  const project = p.value;
  const targetShot = frame ? s.value : undefined;
  const targetActor = actor.value;
  if (frame && (!targetShot || targetShot.locked)) return;
  busy.value = "正在整理参考图";
  try {
    for (const file of Array.from(files)) {
      const data = await colabOneDramaPhoto(file);
      if (disposed || epoch !== sessionEpoch) return;
      if (frame) {
        if (
          project !== p.value ||
          !targetShot ||
          !project.shots.includes(targetShot) ||
          targetShot.locked
        )
          return;
        checkpoint();
        const id = register(data.url, data.id);
        delete targetShot.direction;
        targetShot.image = id;
        break;
      }
      if (actor.value !== targetActor) return;
      const id = register(data.url, data.id);
      targetActor.photos.push(id);
      (targetActor.photoLabels ??= {})[id] = colabOneDramaPhotoLabel(
        file,
        targetActor.name,
      );
    }
  } catch (e) {
    fail(e);
  } finally {
    busy.value = "";
    if (roleInput.value) roleInput.value.value = "";
    if (shotInput.value) shotInput.value.value = "";
  }
}
function protectLibraryEdits() {
  // Undo history belongs to the production, not to the independent catalog.
  for (const h of history.value) delete h.library;
}
function saveActor() {
  const a = clone(actor.value);
  a.name = a.name.trim();
  if (!a.name) return fail("请给角色起个名字。");
  const target = actorInLibrary.value ? desk.value.library : p.value.roles;
  if (target.some((r) => r.name === a.name && r.id !== a.id))
    return fail("已有同名角色，请换一个名字。");
  if (a.photoLabels)
    a.photoLabels = Object.fromEntries(
      Object.entries(a.photoLabels).filter(([key]) => a.photos.includes(key)),
    );
  if (actorInLibrary.value) {
    const i = target.findIndex((r) => r.id === a.id);
    if (i < 0) target.push(a);
    else target[i] = a;
    protectLibraryEdits();
    library();
    return toast("已保存到角色库");
  }
  checkpoint();
  if (target.some((r) => r.id === a.id)) {
    colabOneDramaReplaceCostume(p.value, a);
    open("");
    return toast("已更新本剧角色，角色库保留原设定");
  }
  target.push(a);
  colabOneKeepDramaCast(desk.value, [a]);
  open("");
  toast("已加入本剧");
}
function removeRole(id: string, stay = false) {
  if (p.value.shots.some((sh) => colabOneDramaParticipants(sh).includes(id)))
    return fail("这个角色仍在分镜中，请先调整出场角色和台词。");
  checkpoint();
  const oldIndex = p.value.roles.findIndex((r) => r.id === id);
  for (const shot of p.value.shots) {
    if (
      colabOneDramaParticipants(shot).some(
        (who) => p.value.roles.findIndex((r) => r.id === who) > oldIndex,
      )
    )
      delete shot.direction;
    delete shot.priority[id];
    if (shot.views) delete shot.views[id];
  }
  p.value.roles = p.value.roles.filter((r) => r.id !== id);
  if (stay) {
    error.value = "";
    toast("已移出本剧，角色库仍保留");
  } else open("");
}
function viewRole(r: ColabOneDramaRole) {
  libraryDetails.value = false;
  galleryId.value = r.id;
  open("library");
}
function library() {
  libraryDetails.value = false;
  selectedLibraryRole.value = undefined;
  galleryId.value = "";
  open("library");
  catalog.refresh();
}
const backToLibrary = computed(
  () =>
    (panel.value === "actor" && actorInLibrary.value) ||
    (panel.value === "costumes" && pendingCostumes.value?.libraryOnly),
);
function leavePanel() {
  if (backToLibrary.value) return library();
  open("");
}
const currentActor = (a: ColabOneDramaRole) =>
  home.value
    ? undefined
    : (p.value.roles.find((r) => r.id === a.id) ??
      p.value.roles.find((r) => r.name === a.name));

const libraryEntries = catalog.entries;
const selectedLibraryRole = ref<ColabOneDramaRole>();
const libraryDetails = ref(false);
const selectedLibraryEntry = computed(() =>
  libraryDetails.value && selectedLibraryRole.value
    ? libraryEntries.value.find(
        (item) => item.role.id === selectedLibraryRole.value!.id,
      )
    : undefined,
);
async function useLibraryRole(
  r: ColabOneDramaRole,
  action: "view" | "join" | "create" | "edit",
) {
  if (busy.value) return;
  const epoch = sessionEpoch;
  const project = p.value;
  const missing = r.photos.filter((k) => !photos[k]);
  if (missing.length) {
    batch.value = "import";
    stopBatch.value = false;
    error.value = "";
    const progress = (n: number) => {
      busy.value = "读取" + r.name + "的定妆照 · " + n + "/" + missing.length;
    };
    progress(0);
    try {
      if (!(await catalog.load(missing, () => stopBatch.value, progress))) {
        if (!disposed) toast("已取消读取，选角未改变");
        return;
      }
    } catch (e) {
      fail(e);
      return;
    } finally {
      batch.value = "";
      busy.value = "";
    }
  }
  if (disposed || epoch !== sessionEpoch || project !== p.value) return;
  if (action === "view") {
    selectedLibraryRole.value = r;
    libraryDetails.value = true;
    return;
  }
  if (action === "edit") return editRole(r, true);
  if (action === "create") switchProject();
  if (!home.value) addRole(r);
}
function contactViews(r: ColabOneDramaRole) {
  const head = r.photos.filter((k) => r.photoLabels?.[k]?.includes("头部"));
  const views = [/正面/, /左侧90|右侧90/, /正背/]
    .map((re) => head.find((k) => re.test(r.photoLabels?.[k] || "")))
    .filter((k): k is string => !!k);
  return [...new Set([...views, ...r.photos])].slice(0, 3);
}
const galleryRoles = computed(() =>
  libraryDetails.value && selectedLibraryRole.value
    ? [selectedLibraryRole.value]
    : p.value.roles,
);
function openViews(id = "", index = p.value.index, photo = "") {
  if (index !== p.value.index) pick(index);
  galleryPhoto.value = photo;
  galleryId.value = id;
  open("refs");
}
function addToShot(r: ColabOneDramaRole, photo?: string) {
  const shot = s.value;
  if (!shot || shot.locked || shot.kind !== "shot" || shot.excludeCast) return;
  if (!colabOneDramaCast(shot).includes(r.id)) {
    checkpoint();
    shot.cast.push(r.id);
  }
  openViews(r.id, p.value.index, photo);
}
function addRole(a: ColabOneDramaRole) {
  const previous = currentActor(a);
  if (previous) {
    const next = colabOneDramaCostume(previous, a, photos, photos);
    if (!next) return toast("本剧已在使用这些定妆照");
    pendingCostumes.value = {
      fromLibrary: true,
      changes: [{ previous, next, selected: true, updateIntro: false }],
      additions: [],
      images: {},
    };
    return open("costumes");
  }
  checkpoint();
  p.value.roles.push(clone(a));
  colabOneKeepDramaCast(desk.value, [a]);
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

async function create(
  mode:
    | "director"
    | "choreography"
    | "choreography_stills"
    | "direction"
    | "dialogue"
    | "profile"
    | "portrait"
    | "frames"
    | "review",
  input: unknown,
  images?: string[],
  frames?: { first?: string; last?: string; composition?: string },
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
  if (busy.value) return;
  const epoch = sessionEpoch;
  const a = actor.value;
  const project = p.value;
  const inLib = actorInLibrary.value;
  if (!a.name.trim() && !a.intro.trim() && !a.personality.trim())
    return fail("先写个名字或几句人物设定。");
  error.value = "";
  busy.value = mode === "portrait" ? "正在生成定妆照" : "正在补全人设";
  try {
    const result = await create(
      mode,
      {
        role: castInfo([a])[0],
        style: inLib ? "跟随参考图" : project.style,
      },
      mode === "portrait" ? a.photos.slice(0, 3).map(photo) : undefined,
    );
    if (
      disposed ||
      epoch !== sessionEpoch ||
      actor.value !== a ||
      (!inLib && project !== p.value)
    )
      return;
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
          camera_choices: project.autoCamera
            ? colabOneDramaCameras.map(({ name, intent, movement }) => ({
                name,
                intent,
                movement,
              }))
            : undefined,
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
    if (project.autoCamera) {
      for (const { shot, camera } of colabOneDramaCameraPlan(shots, res?.shots))
        colabOneDramaUseCamera(shot, camera, !res);
    }
    if (Array.isArray(res?.shots)) {
      const entries = res.shots.filter((row) => row && typeof row === "object");
      colabOneDramaLinkShots({ ...project, shots }, entries);
      for (const [i, shot] of shots.entries()) {
        const entry = entries[i];
        if (
          project.autoCamera &&
          colabOneDramaCameraFor(shot)?.name !== entry?.camera_name
        )
          continue;
        const prepared = colabOneDramaDirection(
          shot,
          project,
          entry?.direction,
        );
        if (prepared) shot.direction = prepared;
      }
    }
    checkpoint();
    project.shots = shots;
    project.step = 1;
    editingStory.value = false;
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
    if (useAI && nativeStage.value) await stageCurrent("auto");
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
  if (!input?.files?.length || busy.value) return;
  const epoch = sessionEpoch;
  const project = p.value;
  try {
    const text = await input.files[0].text();
    if (disposed || epoch !== sessionEpoch || project !== p.value) return;
    if (text.length > 40000) throw new Error("剧本超过 4 万字，请分集导入。");
    project.story = text;
    if (!count.value) await arrange(!!textProvider.value);
  } catch (e) {
    fail(e);
  } finally {
    input.value = "";
  }
}
async function rewrite(idx: number) {
  if (busy.value) return;
  const epoch = sessionEpoch;
  const project = p.value;
  const sh = project.shots[idx];
  if (!sh || sh.locked) return;
  error.value = "";
  busy.value = "正在按人设调整台词";
  try {
    const result = await create("dialogue", {
      cast: castInfo(project.roles),
      scene: sh.desc,
      kind: sh.kind,
      offscreen: !!sh.excludeCast,
      lines: sh.lines.map(({ readings: _, ...line }) => line),
      seconds: sh.seconds,
      context: project.story,
    });
    if (
      disposed ||
      epoch !== sessionEpoch ||
      project !== p.value ||
      !project.shots.includes(sh) ||
      sh.locked
    )
      return;
    const lines = colabOneDramaLines(result.lines, project.roles, sh.lines);
    if (!lines.length) throw new Error("没有收到可用的台词，请重试。");
    const keep = sh.lines.filter((l) => l.keep && l.text.trim());
    const rewritten = lines.map((l) => {
      const i = keep.findIndex((k) =>
        k.who === l.who && k.text.trim() === l.text &&
        (k.delivery ?? "dialogue") === (l.delivery ?? "dialogue"),
      );
      return i < 0 ? l : keep.splice(i, 1)[0];
    });
    if (keep.length) throw new Error("这次改写遗漏了原句或更改了台词类型，已保留本镜。");
    if (sh.kind === "cutaway" && rewritten.some(colabOneDramaIsDialogue))
      throw new Error("空镜只能安排旁白或角色内心独白，已保留本镜。");
    checkpoint();
    sh.lines = rewritten;
    if (sh.lines.some(colabOneDramaIsDialogue)) sh.kind = "shot";
    sh.music = colabOneDramaMusic(result.music);
  } catch (e) {
    fail(e);
  } finally {
    busy.value = "";
  }
}
function setContinuation(use: boolean) {
  const sh = s.value;
  if (!sh || sh.locked || (use && colabOneDramaContinuationIssue(p.value, p.value.index))) return;
  checkpoint();
  if (use) sh.continueFrom = p.value.shots[p.value.index - 1].id;
  else delete sh.continueFrom;
  error.value = "";
}
function setFrames(first?: string, last?: string) {
  if (s.value?.locked) return;
  checkpoint();
  if (!s.value) {
    const shot = colabOneDramaShot();
    shot.title = "镜头 1";
    p.value.shots = [shot];
    p.value.step = 1;
    p.value.index = 0;
  }
  if (first !== s.value.firstFrame || last !== s.value.lastFrame)
    delete s.value.direction;
  if (first) {
    delete s.value.continueFrom;
    s.value.firstFrame = first;
  }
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
const framed = computed(() =>
  p.value.shots.filter(
    (sh) => !sh.locked && sh.kind !== "card" && (sh.firstFrame || sh.lastFrame),
  ),
);
async function inferFrames(all = false) {
  if (busy.value || !textProvider.value) return;
  const project = p.value;
  const targets = all ? framed.value : [s.value];
  let completed = 0;
  batch.value = all && targets.length > 1 ? "infer" : "";
  stopBatch.value = false;
  error.value = "";
  let idx = project.index;
  try {
    for (const shot of targets) {
      if (stopBatch.value)
        return toast("已停止推演，保留已完成的 " + completed + " 镜，可撤销");
      if (!shot || shot.locked || (!shot.firstFrame && !shot.lastFrame))
        continue;
      if (disposed || project !== p.value) return;
      idx = project.shots.indexOf(shot);
      busy.value = all
        ? "正在推演第 " +
          (idx + 1) +
          " 镜 · " +
          (completed + 1) +
          "/" +
          targets.length
        : "正在根据画面推演这一镜";
      const result = await create(
        "frames",
        {
          ...colabOneDramaDirectionInput(project, shot),
          story: project.story.slice(0, 4000),
        },
        undefined,
        {
          first: shot.firstFrame ? photo(shot.firstFrame) : undefined,
          last: shot.lastFrame ? photo(shot.lastFrame) : undefined,
        },
      );
      if (
        disposed ||
        project !== p.value ||
        project.shots[idx] !== shot ||
        shot.locked
      )
        return;
      const desc = typeof result.desc === "string" ? result.desc.trim() : "";
      if (!desc || desc.length > 3000)
        throw new Error("没有收到可用的画面描述。");
      if (!completed) checkpoint();
      shot.desc = desc;
      shot.music = colabOneDramaMusic(result.music);
      (shot.setup ??= {}).pace ||= "自动";
      const prepared = colabOneDramaDirection(shot, project, result.direction);
      if (prepared) shot.direction = prepared;
      else delete shot.direction;
      completed++;
    }
    if (completed)
      toast(
        all
          ? "已推演 " + completed + " 镜，原台词不变，可撤销"
          : "已填入本镜画面，可编辑或撤销",
      );
  } catch (e) {
    fail(
      (completed ? "已完成 " + completed + " 镜。" : "") +
        "第 " +
        (idx + 1) +
        " 镜推演未完成，已保留原画面。请检查所选文本模型是否支持看图。" +
        (e instanceof Error ? e.message : String(e)),
    );
  } finally {
    batch.value = "";
    busy.value = "";
  }
}
const ensemble = (v: ColabOneDramaShot) =>
  v.kind !== "card" &&
  !v.excludeCast &&
  !colabOneDramaFrameCount(v) &&
  !colabOneDramaBoardImage(p.value, v) &&
  colabOneDramaCast(v).length > 1;
const previewPhoto = (v: ColabOneDramaShot, progress = 0) => {
  const still = colabOneDramaPreviewStill(p.value.shots, v, progress);
  if (still) return photos[still];
  if (v.continueFrom) return;
  return photos[colabOneDramaBoardImage(p.value, v) || colabOneDramaRefs(v, p.value.roles, p.value)[0]?.photo || ""];
};
const selectedImageCount = computed(() =>
  s.value
    ? refs.value.length + colabOneDramaFrameCount(s.value) + Number(!!shotBoard.value && !s.value.image)
    : 0,
);
async function prepareDirections(only?: ColabOneDramaShot) {
  if (busy.value) return;
  if (!textProvider.value) return open("settings");
  const plan = p.value;
  const targets = only
    ? [only]
    : plan.shots.filter(
        (sh) =>
          sh.kind !== "card" &&
          !sh.locked &&
          (sh.desc.trim() || sh.firstFrame || sh.lastFrame) &&
          !colabOneDramaDirection(sh, plan),
      );
  if (!targets.length) return toast("没有需要补全的未锁定镜头");
  batch.value = "prepare";
  stopBatch.value = false;
  error.value = "";
  let completed = 0,
    idx = 0;
  try {
    for (const shot of targets) {
      if (disposed || p.value !== plan || stopBatch.value) break;
      if (shot.locked || shot.kind === "card") continue;
      idx = plan.shots.indexOf(shot);
      if (!shot.desc.trim() && !shot.firstFrame && !shot.lastFrame)
        throw new Error("请先补充画面描述。");
      busy.value =
        "正在编写第 " +
        (idx + 1) +
        " 镜的 H3 指令 · " +
        (completed + 1) +
        "/" +
        targets.length;
      const input = colabOneDramaDirectionInput(plan, shot);
      const result = await create("direction", input);
      if (
        disposed ||
        p.value !== plan ||
        plan.shots[idx] !== shot ||
        shot.locked
      )
        return;
      const prepared = colabOneDramaDirection(shot, plan, result.direction);
      if (!prepared)
        throw new Error("未返回有效的英文动作、环境声和逐句声音说明，请重试。");
      if (!completed) checkpoint();
      (shot.setup ??= {}).pace ||= "自动";
      shot.direction = prepared;
      shot.music ??= colabOneDramaMusic(result.music);
      completed++;
    }
    toast(
      (stopBatch.value ? "已停止，保留 " : "已完成 ") +
        completed +
        " 镜的拍摄指令，原剧本和台词不变，可撤销",
    );
  } catch (e) {
    fail(
      "第 " +
        (idx + 1) +
        " 镜，" +
        (e instanceof Error ? e.message : String(e)) +
        (completed ? " 已保留前 " + completed + " 镜的结果。" : ""),
    );
  } finally {
    batch.value = "";
    busy.value = "";
  }
}
const refs = computed(() =>
  s.value ? colabOneDramaRefs(s.value, p.value.roles, p.value) : [],
);
const action = computed(
  () =>
    s.value &&
    colabOneDramaAction(
      s.value,
      colabOneDramaDirection(s.value, p.value) ?? null,
    ),
);
const actionNotes = computed(
  () => s.value && colabOneDramaVisual(s.value, p.value).notes,
);
const autoCraft = computed(
  () =>
    s.value &&
    colabOneDramaAutoCraft(
      s.value,
      colabOneDramaDirection(s.value, p.value) ?? null,
    ),
);
function toggleCraft() {
  const shot = s.value;
  if (!shot || shot.locked || shot.kind === "card") return;
  checkpoint();
  const enabled = !autoCraft.value;
  (shot.setup ??= {}).cameraGuide = enabled ? "自动" : "按原文";
}
const riskPhoto = computed(() => {
  for (const ref of refs.value) {
    const role = p.value.roles.find((r) => r.name === ref.name);
    if (role && colabOneDramaPhotoRisk(role.photoLabels?.[ref.photo]))
      return { role, photo: ref.photo };
  }
});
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
  delete copy.review;
  delete copy.memo;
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
    delete plan.boards;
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
    // An isolated audition cannot depend on a take outside its timeline.
    plan.shots = [plan.shots[p.value.index]];
    delete plan.shots[0].continueFrom;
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
  return { i, sh, progress: sh ? sec / sh.seconds : 0 };
}
const frame = computed(() => frameAt(previewTime.value, scenes.value));
const rehearsalCues = computed(() =>
  scenes.value === p.value.shots
    ? activeSubtitleCues.value
    : colabOneEstimateDramaCues(
        { ...p.value, shots: scenes.value },
        activeSubtitlesConfig.value.style.maxCharsPerLine,
      ),
);
const rehearsal = ref<HTMLVideoElement>();
function syncRehearsal() {
  const clip = rehearsal.value;
  if (!clip || !clip.readyState || !Number.isFinite(clip.duration)) return;
  const { sh, progress } = frame.value;
  const at = Math.min(
    progress * clip.duration,
    Math.max(0, clip.duration - 1 / 24),
  );
  if (!playing.value || Math.abs(at - clip.currentTime) > 0.15)
    clip.currentTime = at;
  if (!playing.value) clip.pause();
  else if (clip.paused && progress < 1) {
    clip.playbackRate = Math.min(8, Math.max(0.25, clip.duration / sh.seconds));
    void clip.play().catch(() => {});
  }
}
watch([previewTime, playing], syncRehearsal, { flush: "post" });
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
let compareAt: { task: string; seconds: number; playing: boolean } | undefined;
const comparingTake = ref(false);
const loopIndex = ref<number>();
const inspectFrames = ref(false);
const playhead = ref(0);
const frameCheck = computed(() =>
  colabOneDramaReviewFrame(
    playhead.value,
    lengthOf(p.value.shots.slice(0, p.value.index)),
    s.value.seconds,
  ),
);
function toggleFrames() {
  if (!video.value) return;
  inspectFrames.value = !inspectFrames.value;
  if (inspectFrames.value) {
    pauseReview();
    playhead.value = video.value.currentTime;
    subtitlePlayheadMs.value = Math.round(video.value.currentTime * 1000);
  }
}
function seekBeat(seconds: number) {
  const player = video.value;
  if (!player?.readyState || compareAt) return;
  pauseReview();
  inspectFrames.value = !singleReview.value;
  const start = singleReview.value
    ? 0
    : lengthOf(p.value.shots.slice(0, p.value.index));
  playhead.value = player.currentTime = start + seconds;
  subtitlePlayheadMs.value = Math.round((start + seconds) * 1000);
}
function stepFrame(by: number) {
  const player = video.value;
  if (!player || !player.readyState || compareAt) return;
  pauseReview();
  const start = lengthOf(p.value.shots.slice(0, p.value.index));
  const at = colabOneDramaReviewFrame(
    player.currentTime,
    start,
    s.value.seconds,
    by,
  );
  playhead.value = player.currentTime = at.time;
  subtitlePlayheadMs.value = Math.round(at.time * 1000);
}
function pauseReview() {
  video.value?.pause();
  clearInterval(timer);
  playing.value = false;
}
function leaveTakeReview() {
  comparingTake.value = false;
  loopIndex.value = undefined;
  inspectFrames.value = false;
}
function seek(i: number) {
  if (i < 0 || i >= count.value) return;
  compareAt = undefined;
  if (reviewing.value && p.value.index !== i) {
    pauseReview();
    leaveTakeReview();
  }
  pick(i);
  const start = lengthOf(p.value.shots.slice(0, i));
  previewTime.value = start;
  subtitlePlayheadMs.value = Math.round(start * 1000);
  if (video.value) video.value.currentTime = start;
}
const labels = {
  draft: "初剪 · 480P",
  final: "正式版 · 768P",
  sr1080: "正式版 · 1080P 超分",
  h3_1080: "正式版 · 1080P 再生成",
  trial: "单镜试演",
  audition: "角色试镜",
};
const allWorkflowOutputs = computed(
  () =>
    props.state.comfy_outputs?.filter(
      (o) => o.workflow_id === props.workflowId,
    ) || [],
);
const outputs = computed(() =>
  allWorkflowOutputs.value.filter((o) => o.kind === "video"),
);
function artifactRoleOf(o: WorkflowOutput) {
  const rc = o.run_config;
  const params = rc?.params as Record<string, unknown> | undefined;
  const role = String(rc?.artifact_role ?? params?.artifact_role ?? "").trim();
  if (role) return role;
  const ext = String(o.extension || "").toLowerCase();
  if (ext === "srt") return "subtitle_srt";
  if (ext === "ass") return "subtitle_ass";
  const fname = String(o.filename || "");
  if (fname.includes("_字幕版.")) return "subtitled_master";
  if (fname.includes("_净版.")) return "clean_master";
  return "";
}
function artifactsOf(v: ColabOneDramaVersion | undefined) {
  if (!v) return { primary: undefined, subtitled: undefined, clean: undefined, srt: undefined, ass: undefined };
  const matching = allWorkflowOutputs.value.filter(
    (o) =>
      (Boolean(v.task) && o.task_id === v.task) ||
      (Boolean(v.output) && o.id === v.output) ||
      (Boolean(v.cleanOutput) && o.id === v.cleanOutput) ||
      (Boolean(v.srtOutput) && o.id === v.srtOutput) ||
      (Boolean(v.assOutput) && o.id === v.assOutput),
  );
  const videos = matching.filter((o) => o.kind === "video");
  const subtitled = videos.find((o) => artifactRoleOf(o) === "subtitled_master");
  const clean =
    videos.find((o) => artifactRoleOf(o) === "clean_master") ||
    (!subtitled ? videos[0] : undefined);
  const primary = subtitled || clean || videos[0];
  const srt = matching.find(
    (o) => o.kind === "subtitle" && (artifactRoleOf(o) === "subtitle_srt" || o.extension === "srt"),
  );
  const ass = matching.find(
    (o) => o.kind === "subtitle" && (artifactRoleOf(o) === "subtitle_ass" || o.extension === "ass"),
  );
  return { primary, subtitled, clean, srt, ass };
}
const outputOf = (v: ColabOneDramaVersion) => artifactsOf(v).primary;
const taskOf = (v: ColabOneDramaVersion) =>
  props.state.runtime.tasks?.find((t) => t.id === v.task);
const activeVersions = computed(() =>
  p.value.versions.filter((v) => v.pass === "draft" || v.pass === "final"),
);
const matched = (v: ColabOneDramaVersion) =>
  colabOneDramaMatches(p.value, v.plan);
function matchingCut(key: "draft" | ColabOneDramaDelivery) {
  let latest: ColabOneDramaVersion | undefined;
  for (const v of activeVersions.value) {
    if (colabOneDramaVersionKey(v) !== key || !matched(v) || !outputOf(v))
      continue;
    if (colabOneDramaMixMatches(p.value, v)) return v;
    latest ??= v;
  }
  return latest;
}
const draft = computed(() => matchingCut("draft"));
const draftApproval = ref<InstanceType<typeof ColabOneDramaDraftApproval>>();
const neighborSource = computed(() => {
  const v = draft.value;
  if (!v || version.value?.task !== v.task || showingOldTake.value) return "";
  return colabOneDramaCleanSource(artifactsOf(v).clean, v.task);
});
function pinNeighborFrames(
  index: number,
  source: string,
  frames: ColabOneDramaNeighborFrames,
) {
  const project = p.value;
  if (
    !source || source !== neighborSource.value || s.value !== project.shots[index] ||
    busy.value || working.value || pendingCut.value || directorRun.value ||
    colabOneDramaNeighborIssue(project, index)
  ) return;
  const first = frames.previousLast;
  const last = frames.nextFirst;
  if (![first, last].every(url => url.startsWith("data:image/png;base64,")))
    return fail("没有取得有效的首尾帧，已保留原分镜。");
  pauseReview();
  leaveTakeReview();
  setFrames(register(first), register(last));
  project.shots[index].review = "retake";
  editBoardShot(index);
  void nextTick(() =>
    document.querySelector("#co-short-drama .co-frame-pair")?.scrollIntoView({ block: "nearest" }),
  );
}
function draftPortraits(index: number) {
  const plan = draft.value?.plan;
  const sh = plan?.shots[index];
  if (!plan || !sh || sh.firstFrame) return [];
  const actors = new Set<string>();
  return colabOneDramaRefs(sh, plan.roles, plan).flatMap(({ name, photo }) => {
    if (actors.has(name) || !photos[photo]) return [];
    actors.add(name);
    return [photos[photo]];
  });
}
function jumpToCut(index: number, seconds?: number) {
  if (busy.value || !draft.value || version.value?.task !== draft.value.task)
    return;
  pauseReview();
  leaveTakeReview();
  seek(index);
  // Keep the flagged frame selected for stepping backwards and forwards.
  const start = lengthOf(p.value.shots.slice(0, index));
  inspectFrames.value = seconds !== undefined;
  seekToMs(((seconds ?? start) + 0.5 / 24) * 1000);
  video.value?.scrollIntoView({ block: "center" });
}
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
        (!v.output || outputOf(v)) &&
        (v.pass === "audition" || v.pass === "trial" || matched(v)),
    ) ||
    pendingCut.value ||
    activeVersions.value.find((v) => matched(v) && outputOf(v)),
);
const supportsHD = computed(
  () =>
    !!props.state.runtime.capabilities?.includes("comfyui_short_drama_1080p"),
);
const officialAllowed = computed(
  () =>
    !props.share &&
    props.allowExternal &&
    isColabOneDesktopRuntime() &&
    !p.value.shots.some((sh) => sh.motion?.enabled),
);
const selectedDelivery = ref<ColabOneDramaDelivery>();
const deliveryPanel = ref<InstanceType<typeof ColabOneDramaDeliveryPanel>>();
watch(
  () => p.value.id,
  () => {
    selectedDelivery.value = undefined;
  },
);
const delivery = computed<ColabOneDramaDelivery>(() => {
  const choice = selectedDelivery.value ?? version.value?.delivery ?? "final";
  return choice === "h3_1080" && !officialAllowed.value ? "final" : choice;
});
const finalCut = computed(() => matchingCut(delivery.value));
function selectDelivery(value: ColabOneDramaDelivery) {
  if (busy.value || (value === "h3_1080" && !officialAllowed.value)) return;
  selectedDelivery.value = value;
  error.value = "";
  const take = finalCut.value || draft.value;
  if (take) showVersion(take);
}
const result = computed(() => version.value && outputOf(version.value));
const task = computed(() => version.value && taskOf(version.value));
const working = computed(() => !!version.value && inProgress(version.value));
const remixSource = computed(() => {
  const srcTask = version.value?.remixedFrom || version.value?.repackagedFrom;
  return srcTask
    ? activeVersions.value.find((v) => v.task === srcTask && outputOf(v))
    : undefined;
});
const cutStatus = computed(() => {
  const state = task.value?.state;
  if (version.value?.repackagedFrom) {
    if (working.value) return "正在重压硬字幕";
    if (state === "failed") return "重压硬字幕失败，保留原版";
    if (state === "cancelled") return "重压硬字幕已取消";
    return "正在同步字幕版";
  }
  if (version.value?.remixedFrom) {
    if (working.value) return "正在混音";
    if (state === "failed") return "混音失败，保留原版";
    if (state === "cancelled") return "混音已取消";
    return "正在同步混音版";
  }
  if (state === "queued") return "已加入拍摄队列";
  if (working.value) return "正在拍摄";
  if (state === "failed") return "拍摄失败";
  if (state === "cancelled") return "拍摄已取消";
  return "正在同步作品";
});
const movieUrl = ref(""),
  movieError = ref("");
const reviewing = computed(
  () =>
    !home.value &&
    !["trial", "audition", "around"].includes(panel.value) &&
    p.value.step === 2,
);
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
  activeVersions.value.filter((v) => outputOf(v)),
);
const markedTakes = computed(() => colabOneDramaPendingTakes(p.value.shots));
const retakeNotes = computed(() => {
  const shot = s.value && colabOneDramaRetakePreview(s.value);
  return shot && colabOneDramaVisual(shot, p.value).notes;
});
// If the editor changes a shot after marking it, the previous cut stops
// matching. Carry the requested fixes across that edit on the next draft.
const revisedDraft = computed(
  () =>
    !draft.value &&
    markedTakes.value.length > 0 &&
    versionsReady.value.some(
      (v) =>
        v.pass === "draft" &&
        markedTakes.value.some((i) =>
          v.plan.shots.some((sh) => sh.id === p.value.shots[i].id),
        ),
    ),
);
const previousTake = computed(() =>
  reviewing.value && version.value?.pass === "draft" && result.value
    ? colabOneDramaPreviousTake(versionsReady.value, p.value, p.value.index)
    : undefined,
);
const showingOldTake = computed(
  () => comparingTake.value && !!previousTake.value,
);
const versionArtifacts = computed(() => artifactsOf(version.value));
const subtitlePreviewMode = ref<"live" | "burned">("live");
const subtitleHydrateNonce = ref(0);
const showSafeZone = ref(false);
const subtitlePlayheadMs = ref(0);
function setSubtitlePreviewMode(mode: "live" | "burned") {
  if (subtitlePreviewMode.value === mode) return;
  const player = video.value;
  const arts = versionArtifacts.value;
  const willSwapSource = Boolean(
    player &&
      reviewing.value &&
      !singleReview.value &&
      arts.clean &&
      arts.subtitled &&
      arts.clean.id !== arts.subtitled.id,
  );
  if (willSwapSource && player) {
    compareAt = {
      task: currentTask.value,
      seconds: player.currentTime,
      playing: !player.paused,
    };
  }
  subtitlePreviewMode.value = mode;
}
const cardMonitorStyle = computed(() => {
  const cs = p.value.cardStyle ?? colabOneDramaDefaultCardStyle();
  const st = activeSubtitlesConfig.value.style;
  const follow = cs.followSubtitle;
  const color = follow ? st.primaryColor : cs.textColor;
  const outlineColor = follow ? st.outlineColor : cs.outlineColor;
  const outlineW = follow ? st.outlineWidth : cs.outlineWidth;
  const fontFamily = follow
    ? colabOneDramaResolveCssFont(st)
    : colabOneDramaResolveCssFont({
        fontId: cs.fontId,
        customFontName: cs.customFontName,
      });
  return {
    backgroundColor: cs.bgColor,
    color,
    fontFamily,
    alignItems: cs.align === "lower" ? "end" : "center",
    paddingBottom: cs.align === "lower" ? "14%" : undefined,
    textShadow:
      outlineW > 0
        ? `0 0 ${Math.max(1, outlineW)}px ${outlineColor}, 1px 1px 0 ${outlineColor}, -1px -1px 0 ${outlineColor}`
        : undefined,
  };
});
const activeSubtitlesConfig = computed<ColabOneDramaSubtitleConfig>(
  () => p.value.subtitles ?? colabOneDramaDefaultSubtitles(p.value.format),
);
const subtitlesEnabled = computed(() => activeSubtitlesConfig.value.mode !== "off");
const currentCueSignature = computed(() =>
  colabOneDramaSubtitlePlanSignature(p.value),
);
const activeSubtitleCues = computed(() => {
  const cfg = activeSubtitlesConfig.value;
  const sigMatch =
    !cfg.cuesSignature || cfg.cuesSignature === currentCueSignature.value;
  if (sigMatch && cfg.cues && cfg.cues.length) return colabOneCleanDramaCues(cfg.cues);
  return colabOneEstimateDramaCues(p.value, cfg.style.maxCharsPerLine);
});
const activeAlignmentSource = computed(() => {
  const cfg = activeSubtitlesConfig.value;
  if (cfg.cuesSignature && cfg.cuesSignature !== currentCueSignature.value) {
    return "estimated";
  }
  return cfg.alignmentSource || "estimated";
});
const showLiveSubtitleOverlay = computed(
  () =>
    reviewing.value &&
    !singleReview.value &&
    !showingOldTake.value &&
    subtitlesEnabled.value &&
    (subtitlePreviewMode.value === "live" || !versionArtifacts.value.subtitled),
);
const displayedOutput = computed(() => {
  if (showingOldTake.value) return outputOf(previousTake.value!);
  const arts = versionArtifacts.value;
  if (
    !singleReview.value &&
    arts.clean &&
    (!subtitlesEnabled.value || subtitlePreviewMode.value === "live")
  ) {
    return arts.clean;
  }
  return arts.subtitled || arts.primary || result.value;
});
watch(
  [() => version.value?.task, () => versionArtifacts.value.subtitled?.id],
  ([taskId, subId]) => {
    const cfg = activeSubtitlesConfig.value;
    const vPlan = version.value?.plan;
    const vSub = vPlan?.subtitles ?? colabOneDramaDefaultSubtitles(p.value.format);
    const styleMatches = JSON.stringify(cfg.style) === JSON.stringify(vSub.style);
    const cuesMatch =
      !cfg.cuesEdited ||
      JSON.stringify(cfg.cues ?? []) === JSON.stringify(vSub.cues ?? []);
    const hasCards = p.value.shots.some((sh) => sh.kind === "card");
    const cardMatches =
      !hasCards ||
      JSON.stringify(p.value.cardStyle ?? colabOneDramaDefaultCardStyle()) ===
        JSON.stringify(vPlan?.cardStyle ?? colabOneDramaDefaultCardStyle());
    const isSyncedBurn =
      Boolean(subId) && styleMatches && cuesMatch && cardMatches;
    setSubtitlePreviewMode(isSyncedBurn ? "burned" : "live");
    if (isSyncedBurn && version.value?.repackagedFrom && p.value.subtitles) {
      p.value.subtitles = {
        ...p.value.subtitles,
        syncedTaskId: taskId,
      };
    }
  },
);
watch(
  [
    () => p.value.subtitles?.style.customFontKey,
    () => p.value.subtitles?.style.customFontName,
    () => {
      const k = p.value.subtitles?.style.customFontKey;
      return k ? photos[k] : undefined;
    },
    () => p.value.cardStyle?.customFontKey,
    () => p.value.cardStyle?.customFontName,
    () => {
      const k = p.value.cardStyle?.customFontKey;
      return k ? photos[k] : undefined;
    },
  ],
  ([subKey, subName, subUrl, cardKey, cardName, cardUrl]) => {
    if (subKey && subName && subUrl) {
      void colabOneRegisterCustomFontFace(subName, subUrl);
    }
    if (cardKey && cardName && cardUrl) {
      void colabOneRegisterCustomFontFace(cardName, cardUrl);
    }
  },
  { immediate: true },
);
const hydratedAssIds = new Set<string>();
async function fetchOutputText(assetId: string, signal: AbortSignal): Promise<string> {
  return outputAssetText(assetId, signal);
}
watch(
  [
    () => version.value?.task,
    () => versionArtifacts.value.ass?.id,
    reviewing,
    subtitleHydrateNonce,
  ],
  async ([taskId, assId, isReviewing], _, cleanup) => {
    if (!isReviewing || !taskId || !assId) return;
    const cfg = p.value.subtitles;
    const hasValidManualCues = Boolean(
      cfg?.cuesEdited &&
        cfg.cues?.length &&
        (!cfg.cuesSignature || cfg.cuesSignature === currentCueSignature.value),
    );
    if (hasValidManualCues) return;
    if (
      hydratedAssIds.has(assId) &&
      cfg?.syncedTaskId === taskId &&
      cfg.cues?.length &&
      (!cfg.cuesSignature || cfg.cuesSignature === currentCueSignature.value)
    ) {
      return;
    }
    const abort = new AbortController();
    cleanup(() => abort.abort());
    try {
      const text = await fetchOutputText(assId, abort.signal);
      if (abort.signal.aborted || disposed) return;
      const parsed = colabOneParseDramaASSTimeline(text, version.value?.plan.roles);
      if (!parsed || !parsed.cues.length) return;
      hydratedAssIds.add(assId);
      const base = p.value.subtitles ?? colabOneDramaDefaultSubtitles(p.value.format);
      const baseHasValidManualCues = Boolean(
        base.cuesEdited &&
          base.cues?.length &&
          (!base.cuesSignature ||
            base.cuesSignature === currentCueSignature.value),
      );
      if (baseHasValidManualCues) return;
      p.value.subtitles = {
        ...base,
        cues: parsed.cues,
        cuesEdited: false,
        cuesSignature: currentCueSignature.value,
        alignmentSource: parsed.alignmentSource,
        syncedTaskId: taskId,
      };
    } catch {
      /* Graceful fallback to local script estimate if offline or unfetchable. */
    }
  },
  { immediate: true },
);
watch([reviewing, currentTask, () => p.value.id], leaveTakeReview);
function compareTake() {
  if (!previousTake.value) return;
  const player = video.value;
  const start = lengthOf(p.value.shots.slice(0, p.value.index));
  compareAt = {
    task: currentTask.value,
    seconds:
      player &&
      player.currentTime >= start &&
      player.currentTime < start + s.value.seconds
        ? player.currentTime
        : start,
    playing: !!player && !player.paused,
  };
  pauseReview();
  comparingTake.value = !comparingTake.value;
}
function replayShot() {
  if (!video.value) return;
  seek(p.value.index);
  void video.value.play().catch(() => {});
}
function toggleLoop() {
  if (loopIndex.value === p.value.index) {
    loopIndex.value = undefined;
    return;
  }
  loopIndex.value = p.value.index;
  replayShot();
}
// Browser timeupdate can be a quarter second late, which is visible on action cuts and karaoke cues.
watch(
  [video, loopIndex, showingOldTake, showLiveSubtitleOverlay],
  ([player, index, old, liveSub], _, cleanup) => {
    if (!player || (index === undefined && !old && !liveSub)) return;
    let frameId = 0;
    function tick() {
      if (!player) return;
      subtitlePlayheadMs.value = Math.round(player.currentTime * 1000);
      if (player.paused) return;
      timeUpdate();
      frameId = requestAnimationFrame(tick);
    }
    const start = () => {
      cancelAnimationFrame(frameId);
      tick();
    };
    player.addEventListener("play", start);
    player.addEventListener("seeked", tick);
    start();
    cleanup(() => {
      cancelAnimationFrame(frameId);
      player.removeEventListener("play", start);
      player.removeEventListener("seeked", tick);
    });
  },
);
const alternate = computed(() => {
  if (!result.value || singleReview.value) return;
  const candidate =
    version.value?.pass === "final" ? draft.value : finalCut.value;
  return candidate && outputOf(candidate) ? candidate : undefined;
});
watch(
  [allWorkflowOutputs, () => p.value.versions, ready, home],
  () => {
    if (home.value) return;
    colabOneRestoreDramaLinks(p.value, outputs.value);
    for (const v of p.value.versions) {
      const arts = artifactsOf(v);
      const out = arts.primary;
      if (out && v.output !== out.id) v.output = out.id;
      if (arts.clean && v.cleanOutput !== arts.clean.id) v.cleanOutput = arts.clean.id;
      if (arts.srt && v.srtOutput !== arts.srt.id) v.srtOutput = arts.srt.id;
      if (arts.ass && v.assOutput !== arts.ass.id) v.assOutput = arts.ass.id;
      const info = out?.run_config;
      const mode = info?.score_mode ?? info?.params?.score_mode;
      if (mode === "auto" || mode === "off")
        v.scoreMode = mode;
      const guided = info?.reuse_draft_audio ?? info?.params?.reuse_draft_audio;
      if (v.reuseDraftAudio === undefined && typeof guided === "boolean")
        v.reuseDraftAudio = guided;
      const sm = info?.subtitle_mode ?? info?.params?.subtitle_mode;
      if (!v.subtitleMode && (sm === "auto" || sm === "off"))
        v.subtitleMode = sm;
    }
  },
  { deep: true },
);
watch(
  () => (reviewing.value ? displayedOutput.value?.id : undefined),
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
  if (v.pass === "final") selectedDelivery.value = v.delivery ?? "final";
  if (v.task === currentTask.value && reviewing.value) return;
  const player = video.value;
  compareAt =
    player && !singleReview.value && matched(v) && outputOf(v)
      ? { task: v.task, seconds: player.currentTime, playing: !player.paused }
      : undefined;
  if (!matched(v) && (v.pass === "draft" || v.pass === "final")) {
    checkpoint();
    restore(v.plan);
  }
  stopPreview();
  currentTask.value = v.task;
  p.value.step = 2;
}
function resumeVideo(event: Event) {
  const player = video.value;
  if (!player || event.currentTarget !== player || singleReview.value) return;
  const at = compareAt;
  compareAt = undefined;
  if (!at || at.task !== currentTask.value) return seek(p.value.index);
  player.currentTime = Math.min(at.seconds, player.duration);
  timeUpdate();
  if (at.playing) void player.play().catch(() => {});
}
const playingCurrentCut = computed(
  () => !!version.value && matched(version.value),
);
function timeUpdate(event?: Event) {
  // A detached player can still send a final timeupdate during a version swap.
  const player = video.value;
  if (
    !player ||
    (event && event.currentTarget !== player) ||
    !player.readyState ||
    compareAt ||
    !reviewing.value ||
    singleReview.value ||
    !version.value ||
    !playingCurrentCut.value
  )
    return;
  const i = p.value.index;
  subtitlePlayheadMs.value = Math.round(player.currentTime * 1000);
  if (inspectFrames.value) playhead.value = player.currentTime;
  if (loopIndex.value === i || showingOldTake.value) {
    const start = lengthOf(p.value.shots.slice(0, i));
    // End-of-stream timeupdate precedes ended. Seeking clears player.ended
    // immediately, and the actual container can end just shy of the edit.
    const ended = event?.type === "ended" || player.ended;
    if (
      ended ||
      player.currentTime >= start + s.value.seconds ||
      player.currentTime < start
    ) {
      if (loopIndex.value !== i) player.pause();
      player.currentTime = start;
      if (loopIndex.value === i && ended) void player.play().catch(() => {});
      return;
    }
  }
  p.value.index = frameAt(player.currentTime, p.value.shots).i;
}
async function download() {
  if (displayedOutput.value)
    try {
      await colabOneExportWorkflowOutput(displayedOutput.value.id);
    } catch (e) {
      fail(e);
    }
}
const supportsMotion = computed(
  () =>
    !!props.state.runtime.capabilities?.includes("comfyui_short_drama_motion"),
);
const motionOutdated = computed(
  () => props.state.runtime.state === "ready" && !supportsMotion.value,
);
const needsUpgrade = computed(
  () =>
    props.state.runtime.state === "ready" &&
    props.state.runtime.capabilities?.length &&
    (!props.state.runtime.capabilities.includes("comfyui_short_drama_h3") ||
      (!supportsMotion.value &&
        p.value.shots.some((sh) => sh.motion?.enabled)) ||
      (p.value.shots.some(
        (sh) => sh.firstFrame || sh.lastFrame || sh.image || sh.excludeCast,
      ) &&
        !props.state.runtime.capabilities.includes(
          "comfyui_short_drama_frames",
        ))),
);
const supportsVoiceovers = computed(() =>
  props.state.runtime.capabilities?.includes("comfyui_short_drama_narration"),
);
const needVoiceoverUpdate = computed(() =>
  hasVoiceovers.value &&
  props.state.runtime.state === "ready" &&
  !supportsVoiceovers.value,
);
const needReadingsUpdate = computed(() =>
  props.state.runtime.state === "ready" &&
  colabOneDramaNeedsReadingsUpdate(p.value, props.state.runtime.capabilities),
);
const canShoot = computed(
  () => props.canRun && !needsUpgrade.value && !needVoiceoverUpdate.value && !needReadingsUpdate.value,
);
const supportsViewHints = computed(() =>
  props.state.runtime.capabilities?.includes("comfyui_short_drama_views"),
);
const supportsLineCue = computed(() =>
  props.state.runtime.capabilities?.includes("comfyui_short_drama_line_cue"),
);
const supportsScore = computed(
  () =>
    !!props.state.runtime.capabilities?.includes("comfyui_short_drama_score"),
);
const supportsSubtitles = computed(
  () =>
    !!props.state.runtime.capabilities?.includes(
      "comfyui_short_drama_subtitles",
    ),
);
const subtitlesOutdated = computed(
  () => props.state.runtime.state === "ready" && !supportsSubtitles.value,
);
const canRepackageSubtitles = computed(() => {
  const v = version.value;
  return Boolean(
    canShoot.value &&
      supportsSubtitles.value &&
      v &&
      (v.pass === "draft" || v.pass === "final") &&
      result.value &&
      matched(v) &&
      v.delivery !== "h3_1080" &&
      !pendingCut.value,
  );
});
function onUpdateSubtitles(next: ColabOneDramaSubtitleConfig) {
  p.value.subtitles = {
    ...next,
    syncedTaskId: undefined,
    ...(next.cuesEdited ? { cuesSignature: currentCueSignature.value } : {}),
  };
  if (next.mode === "auto") setSubtitlePreviewMode("live");
}
function onUpdateCardStyle(next: ColabOneDramaCardStyle) {
  p.value.cardStyle = next;
}
function onUploadSubtitleFont(payload: {
  id: string;
  url: string;
  family: string;
  target: "subtitle" | "card";
}) {
  photos[payload.id] = payload.url;
  if (payload.target === "subtitle") {
    const base =
      p.value.subtitles ?? colabOneDramaDefaultSubtitles(p.value.format);
    p.value.subtitles = {
      ...base,
      mode: "auto",
      syncedTaskId: undefined,
      style: {
        ...base.style,
        preset: "custom",
        fontId: "custom",
        customFontKey: payload.id,
        customFontName: payload.family,
      },
    };
    setSubtitlePreviewMode("live");
  } else {
    const base = p.value.cardStyle ?? colabOneDramaDefaultCardStyle();
    p.value.cardStyle = {
      ...base,
      followSubtitle: false,
      fontId: "custom",
      customFontKey: payload.id,
      customFontName: payload.family,
    };
  }
  toast("已载入自定义字体「" + payload.family + "」");
}
function seekToMs(ms: number) {
  const sec = Math.max(0, ms / 1000);
  subtitlePlayheadMs.value = Math.round(ms);
  if (loopIndex.value !== undefined) {
    const looped = p.value.shots[loopIndex.value];
    if (!looped) {
      loopIndex.value = undefined;
    } else {
      const loopStart = lengthOf(p.value.shots.slice(0, loopIndex.value));
      if (sec < loopStart || sec >= loopStart + looped.seconds) {
        loopIndex.value = undefined;
      }
    }
  }
  if (video.value && reviewing.value) {
    video.value.currentTime = Math.min(sec, video.value.duration || sec);
    timeUpdate();
  } else {
    previewTime.value = Math.min(sec, previewDuration.value);
  }
}
async function downloadSubtitleArtifact(
  role: "subtitled" | "clean" | "srt" | "ass",
) {
  if (!props.canDownload) return;
  const arts = versionArtifacts.value;
  const target =
    role === "subtitled"
      ? arts.subtitled
      : role === "clean"
        ? arts.clean
        : role === "srt"
          ? arts.srt
          : arts.ass;
  if (!target) return;
  try {
    await colabOneExportWorkflowOutput(target.id);
  } catch (e) {
    fail(e);
  }
}
function resetSubtitleCues() {
  const base =
    p.value.subtitles ?? colabOneDramaDefaultSubtitles(p.value.format);
  const assId = versionArtifacts.value.ass?.id;
  if (assId) hydratedAssIds.delete(assId);
  checkpoint();
  p.value.subtitles = {
    ...base,
    cues: undefined,
    cuesEdited: false,
    cuesSignature: undefined,
    alignmentSource: undefined,
    syncedTaskId: undefined,
  };
  subtitleHydrateNonce.value += 1;
}
function repackageSubtitles() {
  const v = version.value;
  if (!v || !canRepackageSubtitles.value) return;
  return shoot(
    v.pass,
    false,
    undefined,
    v.pass === "final" ? (v.delivery ?? "final") : undefined,
    v,
    true,
  );
}
const scoreOutdated = computed(
  () => props.state.runtime.state === "ready" && !supportsScore.value,
);
function setScore(mode: "auto" | "off") {
  checkpoint();
  p.value.scoreMode = mode;
}
const otherMix = computed(() => {
  const v = version.value;
  if (!v || !result.value || singleReview.value || !matched(v)) return;
  const switchMode = colabOneDramaMixMatches(p.value, v);
  return versionsReady.value.find(
    (candidate) =>
      candidate.task !== v.task &&
      colabOneDramaVersionKey(candidate) === colabOneDramaVersionKey(v) &&
      (v.pass !== "final" ||
        v.reuseDraftAudio === undefined ||
        candidate.reuseDraftAudio === undefined ||
        v.reuseDraftAudio === candidate.reuseDraftAudio) &&
      (switchMode
        ? (v.scoreMode === "auto") !== (candidate.scoreMode === "auto")
        : colabOneDramaMixMatches(p.value, candidate)) &&
      matched(candidate),
  );
});
const remixAction = computed(() => {
  const v = version.value;
  if (
    !supportsScore.value ||
    !v ||
    !result.value ||
    !matched(v) ||
    v.delivery === "h3_1080" ||
    otherMix.value ||
    colabOneDramaMixMatches(p.value, v)
  )
    return;
  if (p.value.scoreMode === "off") return "制作原声版";
  return v.scoreMode === "auto" ? "更新配乐" : "给这版配乐";
});
function remixVersion() {
  const v = version.value;
  if (!v || !remixAction.value || pendingCut.value) return;
  return shoot(
    v.pass,
    false,
    undefined,
    v.pass === "final" ? (v.delivery ?? "final") : undefined,
    v,
  );
}
const audioGuideAvailable = computed(
  () =>
    props.state.runtime.capabilities?.includes(
      "comfyui_short_drama_audio_guide",
    ) &&
    (!draft.value?.runtimeId ||
      draft.value.runtimeId === props.state.runtime.id),
);
const reuseAudio = ref(true);
const unknownGuide = computed(
  () =>
    !!remixAction.value &&
    version.value?.pass === "final" &&
    version.value.reuseDraftAudio === undefined &&
    audioGuideAvailable.value,
);
watch(draft, (next, previous) => {
  if (!next || !previous || !colabOneDramaMatches(next.plan, previous.plan))
    reuseAudio.value = true;
});
const blocked = computed(() =>
  needReadingsUpdate.value
    ? COLABONE_DRAMA_READINGS_UPDATE
    : needVoiceoverUpdate.value
      ? "本剧有旁白或内心独白，请先热更新远端服务再拍摄。"
      : needsUpgrade.value
        ? "请先热更新远端服务，再拍摄短剧。"
        : props.runHint || "当前无法提交，请检查 GPU 和任务队列。",
);
const uploads = new Map<string, string>();
watch(
  () => props.state.runtime.id,
  () => uploads.clear(),
);
async function shoot(
  pass: ColabOneDramaPass,
  retake: boolean | "marked" = false,
  execution?: {
    signal: AbortSignal;
    replacements?: { plan: ColabOneDramaPlan; indices: number[] };
  },
  requested?: ColabOneDramaDelivery,
  remix?: ColabOneDramaVersion,
  repackageOnly = false,
) {
  if (busy.value && !execution) return;
  if (
    remix &&
    ((repackageOnly ? !supportsSubtitles.value : !supportsScore.value) ||
      (pass !== "draft" && pass !== "final") ||
      remix.pass !== pass ||
      remix.delivery === "h3_1080" ||
      requested !==
        (pass === "final" ? (remix.delivery ?? "final") : undefined) ||
      !outputOf(remix) ||
      !matched(remix) ||
      retake ||
      execution?.replacements)
  )
    return fail(
      repackageOnly
        ? "只能对当前分镜的原画或超分版本单独重压字幕。"
        : "只能对当前分镜的原画或超分版本单独混音。",
    );
  if (!remix && !execution && pass === "draft" && !retake && revisedDraft.value)
    retake = "marked";
  if (retake) {
    pauseReview();
    if (showingOldTake.value) return;
  }
  if ((pass === "draft" || pass === "final") && pendingCut.value) {
    showVersion(pendingCut.value);
    return pendingCut.value.pass === pass && !execution?.replacements
      ? pendingCut.value.task
      : undefined;
  }
  if (!canShoot.value) return fail(blocked.value);
  if (!remix && pass !== "audition") {
    const problem = colabOneDramaBoardIssue(
      execution?.replacements?.plan ?? p.value,
      photos,
      pass === "trial" ? [s.value.id] : undefined,
    );
    if (problem) {
      if (!execution) reviewBoards(pass === "trial" ? s.value.id : "");
      return fail("请先完成场景与分镜审图。" + problem);
    }
  }
  const needsApproval = pass === "final" && !remix;
  const approvedTask = draft.value?.task;
  const approved = () =>
    !needsApproval ||
    (!!approvedTask &&
      draft.value?.task === approvedTask &&
      version.value?.task === approvedTask &&
      !!draftApproval.value?.ready);
  if (!approved()) return fail("请先生成并验收当前分镜的 480P 初剪。");
  const hd =
    requested === "sr1080" || requested === "h3_1080" ? requested : undefined;
  const paid = hd === "h3_1080";
  if (pass === "final") {
    if (
      !requested ||
      requested !== delivery.value ||
      (!remix && !deliveryPanel.value?.ready)
    )
      return fail("请重新确认成品规格。");
    if (hd && !supportsHD.value)
      return fail("请先热更新远端服务以制作 1080P。");
    if (paid && !officialAllowed.value)
      return fail("请在机主桌面端确认付费生成。");
  } else if (requested) return;
  const target = p.value;
  const runtime = props.state.runtime.id;
  const musicSupported = supportsScore.value;
  const isCurrent = () =>
    !disposed &&
    approved() &&
    p.value === target &&
    props.state.runtime.id === runtime &&
    supportsScore.value === musicSupported &&
    (!hd || (supportsHD.value && hd === delivery.value)) &&
    (!paid || officialAllowed.value);
  error.value = "";
  busy.value = "正在准备参考图";
  try {
    const plan = execution?.replacements?.plan ?? trialPlan(pass);
    if (colabOneDramaNeedsReadingsUpdate(plan, props.state.runtime.capabilities))
      throw new Error(COLABONE_DRAMA_READINGS_UPDATE);
    if (!supportsVoiceovers.value && plan.shots.some((sh) =>
      sh.lines.some((l) => !colabOneDramaIsDialogue(l) && l.text.trim()),
    ))
      throw new Error("本剧有旁白或内心独白，请先热更新远端服务再拍摄。");
    const motion = plan.shots.some((sh) => sh.motion?.enabled);
    if (plan.shots.some((sh) => sh.continueFrom)) {
      if (paid) throw new Error("官方再生成不支持自动接拍，请使用 Colab 正式版或超分。");
      if (!props.state.runtime.capabilities?.includes("comfyui_short_drama_continuation"))
        throw new Error("实拍尾帧接拍需要先热更新远端服务。");
    }
    if (motion && !supportsMotion.value)
      throw new Error("请先热更新远端服务，或关闭运动参考后拍摄。");
    if (motion && paid)
      throw new Error(
        "官方再生成不支持独立运动参考，请选用 Colab 正式版或超分。",
      );
    const retakes =
      execution?.replacements?.indices ??
      (retake
        ? colabOneDramaRetakePlan(
            plan,
            retake === "marked" ? "marked" : target.index,
          )
        : []);
    const subFontKey = plan.subtitles?.style.customFontKey;
    const subFontName = plan.subtitles?.style.customFontName;
    if (subFontKey && subFontName && photos[subFontKey]) {
      await colabOneRegisterCustomFontFace(subFontName, photos[subFontKey]);
    }
    const cardFontKey = plan.cardStyle?.customFontKey;
    const cardFontName = plan.cardStyle?.customFontName;
    if (cardFontKey && cardFontName && photos[cardFontKey]) {
      await colabOneRegisterCustomFontFace(cardFontName, photos[cardFontKey]);
    }
    if (typeof document !== "undefined" && document.fonts?.ready) {
      await document.fonts.ready.catch(() => {});
    }
    const payload = colabOneDramaPayload(
      plan,
      pass,
      photo,
      (text) =>
        colabOneDramaCard(
          text,
          plan.format,
          !!hd,
          plan.cardStyle,
          plan.subtitles?.style,
        ),
      {
        originalPlan: pass === "trial" ? p.value : undefined,
        scoreSupported: musicSupported,
        remix: !!remix && !repackageOnly,
        repackage: repackageOnly ? remix : undefined,
        warn: toast,
      },
    );
    const score = payload.score;
    const subPayload = supportsSubtitles.value
      ? colabOneDramaSubtitlesPayload(
          plan,
          (key) => {
            if (!photos[key]) {
              throw new Error(
                "找不到自定义字幕字体，请重新上传 TTF 或 OTF 字体，或改选内置字体。",
              );
            }
            return photos[key];
          },
          {
            repackageOnly: Boolean(repackageOnly),
            forceBurnIn: Boolean(repackageOnly),
            includeManualCues: Boolean(repackageOnly && plan.subtitles?.cues?.length),
          },
        )
      : undefined;
    if (subPayload) {
      (payload as Record<string, unknown>).subtitles = subPayload;
    }
    // Pre-update runtimes forbid unknown shot fields. Keep the same image order on both.
    if (!supportsViewHints.value)
      for (const sh of payload.shots) delete sh.cast_image_views;
    if (!supportsLineCue.value)
      for (const sh of payload.shots) delete sh.line_cue;
    const { cleanPayload, extraInputs } = await colabOneUploadAnimeEpisodeMedia(
      payload,
      async (media) => {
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
      () =>
        isCurrent() &&
        (!motion || supportsMotion.value) &&
        !execution?.signal.aborted,
      "drama",
      (done, total) => {
        busy.value =
          (motion ? "正在同步参考图与白模 · " : "正在同步参考图 · ") +
          done +
          "/" +
          total;
      },
      execution?.signal,
    );
    execution?.signal.throwIfAborted();
    if (!isCurrent()) throw new Error("实例已切换，请重新提交。");
    const guided =
      pass === "final" &&
      (remix?.reuseDraftAudio ??
        (!!audioGuideAvailable.value && reuseAudio.value));
    if (guided) cleanPayload.reuse_draft_audio = true;
    if (hd) cleanPayload.delivery = hd;
    if (paid) cleanPayload.h3_confirmed = true;
    const json = JSON.stringify(cleanPayload);
    if (json.length > 195000) throw new Error("分镜过长，请拆分为多集。");
    let authorization: string | undefined;
    if (paid) {
      busy.value = "正在确认本次云端生成";
      const receipt = await colabOneCommand<{ authorization: string }>(
        "short_drama.h3_authorize",
        { episode_json: json, inputs: extraInputs },
      );
      if (!isCurrent() || !receipt?.authorization)
        throw new Error("本次付费授权无效，请重新确认。");
      authorization = receipt.authorization;
    }
    busy.value = repackageOnly
      ? "正在提交硬字幕重压任务"
      : remix
        ? "正在提交混音任务"
        : "正在提交拍摄任务";
    const res = await colabOneCommand<{ id?: string; task?: { id: string } }>(
      "comfyui.run",
      {
        workflow_id: props.workflowId,
        overrides: { "pipeline.episode_json": json },
        inputs: extraInputs,
        _run_meta: { workflow_name: "短剧片场 · MiniMax H3" },
        ...(authorization ? { _h3_authorization: authorization } : {}),
        ...(props.autoRelease ? { auto_release_after_sync: true } : {}),
      },
    );
    const id = res.id || res.task?.id;
    if (!id) throw new Error("未收到任务编号，请查看工作流队列。");
    if (retakes.length && isCurrent()) {
      checkpoint();
      for (const i of retakes) target.shots[i] = clone(plan.shots[i]);
      if (!retakes.includes(target.index)) target.index = retakes[0];
    }
    awaitingSync.value = id;
    clearTimeout(syncTimer);
    syncTimer = window.setTimeout(() => {
      awaitingSync.value = "";
    }, 15000);
    target.versions.unshift({
      task: id,
      pass,
      plan,
      runtimeId: runtime,
      scoreMode: score?.mode ?? "off",
      ...(score?.mode === "auto" && { scoreCues: score.cues }),
      ...(subPayload && {
        subtitleMode: subPayload.mode,
        subtitlePreset: subPayload.style.preset,
        subtitleBurnedIn:
          subPayload.mode === "auto" &&
          (pass === "final" ? subPayload.burn_in_final : subPayload.burn_in_draft),
      }),
      ...(pass === "final" && { reuseDraftAudio: guided }),
      ...(remix && !repackageOnly && { remixedFrom: remix.task }),
      ...(remix && repackageOnly && { repackagedFrom: remix.task }),
      ...(hd ? { delivery: hd } : {}),
    });
    if (target.versions.length > 40) target.versions.length = 40;
    if (!isCurrent()) return;
    currentTask.value = id;
    open("");
    target.step = 2;
    emit("sync");
    return id;
  } catch (e) {
    uploads.clear();
    if (execution) throw e;
    fail(e);
  } finally {
    if (!execution) busy.value = "";
  }
}
const nativeStage = computed(
  () => props.scope === "host" && !props.share && isColabOneDesktopRuntime(),
);
const stageRun = ref<AbortController>();
const filmstripExpanded = ref(false);
const pendingStagesExpanded = ref(false);
const topFilmstrip = ref<HTMLElement>();
const nleClips = ref<HTMLElement>();
const unconfirmed = computed(() =>
  p.value.shots.flatMap((sh, i) =>
    sh.stage?.use && colabOneDramaMotionIssue(sh, p.value) ? [i] : [],
  ),
);
const unconfirmedSet = computed(() => new Set(unconfirmed.value));
function onHorizontalWheel(event: WheelEvent) {
  const el = event.currentTarget as HTMLElement | null;
  if (!el || el.scrollWidth <= el.clientWidth) return;
  if (Math.abs(event.deltaY) <= Math.abs(event.deltaX) || event.deltaY === 0)
    return;
  const unit =
    event.deltaMode === 1 ? 32 : event.deltaMode === 2 ? el.clientWidth : 1;
  const delta = event.deltaY * unit;
  const maxLeft = el.scrollWidth - el.clientWidth;
  const canScrollLeft = delta < 0 && el.scrollLeft > 0;
  const canScrollRight = delta > 0 && el.scrollLeft < maxLeft - 1;
  if (!canScrollLeft && !canScrollRight) return;
  el.scrollLeft = Math.max(0, Math.min(maxLeft, el.scrollLeft + delta));
  event.preventDefault();
}
watch(
  () => p.value.index,
  () => {
    void nextTick(() => {
      topFilmstrip.value
        ?.querySelector<HTMLElement>(".co-thumb.is-current")
        ?.scrollIntoView({ block: "nearest", inline: "nearest" });
      nleClips.value
        ?.querySelector<HTMLElement>(".co-nle-clip.is-current")
        ?.scrollIntoView({ block: "nearest", inline: "nearest" });
    });
  },
);
function showStage(index: number) {
  go(1);
  pick(index);
  if (isPro.value) proInspectorTab.value = "motion";
  void nextTick(() => {
    const panel = document.querySelector<HTMLDetailsElement>(
      "#co-short-drama .co-motion",
    );
    if (panel) {
      panel.open = true;
      panel.scrollIntoView({ block: "center" });
    }
  });
}
async function stageShots(
  signal: AbortSignal,
  mode: ColabOneStageMode,
  only?: number,
) {
  const target = p.value;
  const result = await colabOneStageShots(
    {
      plan: target,
      signal,
      checkpoint,
      status: (text) => {
        busy.value = text;
      },
      write: textProvider.value
        ? (input, pictures) => pictures
          ? create("choreography_stills", input, undefined, {
              ...(pictures.first && { first: photo(pictures.first) }),
              ...(pictures.last && { last: photo(pictures.last) }),
              ...(pictures.composition && { composition: photo(pictures.composition) }),
            })
          : create("choreography", input)
        : undefined,
      render: async (layout, signal) => {
        const ticket = colabOneDramaId();
        const cancel = () => {
          void ColabOneDesktop.cancelDramaPrevis(ticket).catch(() => {});
        };
        signal.addEventListener("abort", cancel, { once: true });
        try {
          const data = await ColabOneDesktop.dramaPrevis(ticket, layout);
          signal.throwIfAborted();
          const clip = await colabOneDramaOpenMotion(
            data,
            target.format,
            signal,
          );
          try {
            if (Math.abs(clip.duration - layout.seconds) > 0.1)
              throw new Error("白模时长不符，请重新生成。");
          } finally {
            colabOneDramaCloseMotion(clip);
          }
          return data;
        } finally {
          signal.removeEventListener("abort", cancel);
        }
      },
      attach: (data) => {
        const key = colabOneDramaId();
        photos[key] = data;
        return key;
      },
    },
    mode,
    only,
  );
  if (result.pending.length) showStage(only ?? result.pending[0]);
  return result;
}
async function stageCurrent(mode: ColabOneStageMode, only?: number) {
  if (
    !nativeStage.value ||
    stageRun.value ||
    directorRun.value ||
    pendingCut.value
  )
    return;
  const run = new AbortController();
  stageRun.value = run;
  error.value = "";
  try {
    const result = await stageShots(run.signal, mode, only);
    if (!run.signal.aborted)
      toast(
        result.pending.length
          ? "白模待确认 · " + result.pending.length + " 镜"
          : "已检查分镜 · 跳过 " + result.skipped + " 镜",
      );
  } catch (e) {
    if (!run.signal.aborted) {
      if (unconfirmed.value.length) showStage(unconfirmed.value[0]);
      fail(e);
    }
  } finally {
    busy.value = "";
    stageRun.value = undefined;
  }
}
const directorOpen = ref(false);
const directorRun = ref<AbortController>();
const directorReports = computed(() => {
  const run = p.value.director;
  return run?.task && draft.value?.task === run.task ? run.reports : [];
});
watch(
  () => p.value.id,
  () => {
    directorOpen.value = false;
    stageRun.value?.abort();
    directorRun.value?.abort();
  },
);
watch(
  () => props.state.runtime.id,
  () => directorRun.value?.abort(),
);

// Use only definite names from the linked and local cast. Do not give the
// writing service photos, unmentioned people, or unrelated library entries.
async function directorCast(
  plan: ColabOneDramaPlan,
  wish: string,
  signal: AbortSignal,
) {
  if (catalog.desktop) await catalog.scan();
  signal.throwIfAborted();
  const mentions = (r: ColabOneDramaRole) =>
    r.name.trim().length >= 2 && wish.includes(r.name);
  const choices = libraryEntries.value.map((e) => e.role).filter(mentions);
  const seen = new Set(plan.roles.map((r) => r.name));
  for (const r of choices) {
    if (seen.has(r.name) || plan.roles.some((o) => o.id === r.id)) continue;
    if (choices.filter((o) => o.name === r.name).length > 1)
      throw new Error(
        "有多个同名角色「" + r.name + "」，请从角色库选定本剧妆造。",
      );
    const missing = r.photos.filter((k) => !photos[k]);
    if (missing.length) {
      const ok = await catalog.load(
        missing,
        () => signal.aborted,
        (n) => {
          busy.value =
            "正在读取" + r.name + "的定妆照 · " + n + "/" + missing.length;
        },
      );
      signal.throwIfAborted();
      if (!ok) throw new Error("没有读完" + r.name + "的定妆照，已暂停。");
    }
    plan.roles.push(clone(r));
    seen.add(r.name);
  }
}

function waitForDraft(task: string, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    let timer = 0;
    let stop: () => void = () => {};
    const done = (e?: Error) => {
      window.clearInterval(timer);
      stop();
      signal.removeEventListener("abort", cancel);
      if (e) reject(e);
      else resolve();
    };
    const cancel = () => done(new DOMException("已停止后续步骤", "AbortError"));
    if (signal.aborted) return cancel();
    signal.addEventListener("abort", cancel, { once: true });
    let inactiveSince = Date.now();
    const inspect = () => {
      const v = activeVersions.value.find((v) => v.task === task);
      if (!v || v.pass !== "draft" || !matched(v))
        return done(new Error("分镜或版本已更换，已停止审片。"));
      if (outputOf(v)) return done();
      const t = taskOf(v);
      if (
        t &&
        [
          "failed",
          "error",
          "cancelled",
          "canceled",
          "aborted",
          "stopped",
        ].includes(t.state)
      )
        return done(
          new Error(t.error || t.message || "初剪没有完成，已保留分镜。"),
        );
      if (t && ["running", "queued", "pending"].includes(t.state))
        inactiveSince = Date.now();
      else if (Date.now() - inactiveSince > 120000)
        return done(
          new Error("仍未同步到初剪。可在作品出现后选择只审当前初剪。"),
        );
      busy.value = t?.message || "等待初剪完成，完成后将自动审片";
    };
    stop = watch([outputs, () => props.state.runtime.tasks], inspect, {
      deep: true,
    });
    timer = window.setInterval(() => {
      inspect();
      if (!signal.aborted) emit("sync");
    }, 8000);
    inspect();
  });
}

async function directorMedia(task: string, signal: AbortSignal) {
  const v = draft.value;
  if (!v || v.task !== task)
    throw new Error("没有找到本次初剪，请刷新作品库后再试。");
  const id = artifactsOf(v).clean?.id ?? outputOf(v)?.id;
  if (!id) throw new Error("没有找到初剪视频。");
  if (!reviewing.value || currentTask.value !== v.task) showVersion(v);
  pauseReview();
  leaveTakeReview();
  return reviewMedia(id, signal);
}
async function reviewMedia(id: string, signal: AbortSignal) {
  let url = "";
  try {
    url = await colabOneOutputPreviewURL(id, signal);
  } catch {
    /* The desktop also supports chunked reads. */
  }
  signal.throwIfAborted();
  // A desktop stream is cross-origin. Decode the local bytes, never route
  // media tokens or full movie URLs into a third-party request.
  if (url && new URL(url, location.href).origin === location.origin)
    return { url, release: () => {} };
  const local = await outputBlobURL(id, signal);
  return { url: local, release: () => URL.revokeObjectURL(local) };
}
async function directorSeek(index: number, seconds: number) {
  const v = draft.value,
    sh = p.value.shots[index];
  if (
    !v ||
    !sh ||
    directorRun.value ||
    busy.value ||
    p.value.director?.task !== v.task
  )
    return;
  if (!reviewing.value || currentTask.value !== v.task) showVersion(v);
  pauseReview();
  leaveTakeReview();
  seek(index);
  const at =
    lengthOf(p.value.shots.slice(0, index)) +
    Math.max(0, Math.min(sh.seconds - 1 / 24, seconds));
  compareAt = { task: v.task, seconds: at, playing: false };
  await nextTick();
  if (
    video.value?.readyState &&
    displayedOutput.value?.id === outputOf(v)?.id &&
    video.value.getAttribute("src") === movieUrl.value
  ) {
    video.value.currentTime = at;
    compareAt = undefined;
  }
  directorOpen.value = false;
  await nextTick();
  video.value?.scrollIntoView({ block: "center" });
}

async function runDirector(
  wish: string,
  mode: ColabOneDirectorMode,
  autoRetake: boolean,
) {
  if (busy.value || directorRun.value) return;
  if (!textProvider.value) return open("settings");
  const provider = textProvider.value;
  const target = p.value,
    run = new AbortController();
  const { signal } = run;
  directorRun.value = run;
  if (isPro.value && p.value.step === 1 && count.value) {
    proInspectorTab.value = "ai";
  } else {
    directorOpen.value = true;
  }
  pauseReview();
  leaveTakeReview();
  error.value = "";
  busy.value = "执行导演正在准备";
  const current = () => {
    if (disposed || p.value !== target || provider !== textProvider.value)
      run.abort();
    signal.throwIfAborted();
  };
  const host: ColabOneDirectorRun = {
    project: target,
    signal,
    rehearse: nativeStage.value ? () => stageShots(signal, "auto") : undefined,
    status: (text) => {
      current();
      busy.value = text;
    },
    cast: (plan, w) => directorCast(plan, w, signal),
    commit: (plan) => {
      current();
      const existing = new Set(p.value.roles.map((r) => r.id));
      checkpoint();
      restore(plan);
      colabOneKeepDramaCast(
        desk.value,
        plan.roles.filter((r) => !existing.has(r.id)),
      );
      go(1);
    },
    request: (mode, input, images) => {
      current();
      return create(mode, input, images);
    },
    existing: async () => {
      if (mode === "draft" && unconfirmed.value.length) return;
      const take = draft.value;
      if (!take) return;
      if (
        mode !== "draft" ||
        !supportsScore.value ||
        colabOneDramaMixMatches(target, take)
      )
        return { task: take.task };
      // An approved picture can be scored without invoking shot direction
      // or retakes. A cache miss must stop this run, never fall back to H3.
      current();
      const task = await shoot("draft", false, { signal }, undefined, take);
      current();
      if (!task) throw new Error(error.value || "初剪混音未提交。");
      await waitForDraft(task, signal);
      current();
      return { task, remixed: true };
    },
    media: (task) => directorMedia(task, signal),
    render: async (replacements) => {
      current();
      const task = await shoot("draft", false, { signal, replacements });
      current();
      if (!task)
        throw new Error(
          error.value || "初剪未提交，请检查当前版本和拍摄队列。",
        );
      await waitForDraft(task, signal);
      current();
      return task;
    },
  };
  try {
    await colabOneRunDramaDirector(host, wish, mode, autoRetake);
  } catch (e) {
    if (disposed || target !== p.value) return;
    if (signal.aborted) {
      if (target.director)
        colabOneDirectorMessage(
          target.director,
          "已停止后续步骤，保留已完成的内容和已提交的任务。",
        );
    } else fail(e);
  } finally {
    run.abort();
    directorRun.value = undefined;
    busy.value = "";
  }
}
function onFocus(e: FocusEvent) {
  if (
    home.value ||
    panel.value === "library" ||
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
function hasVisibleOverlay(selector: string): boolean {
  for (const el of document.querySelectorAll<HTMLElement>(selector)) {
    const style = window.getComputedStyle(el);
    if (
      style.display !== "none" &&
      style.visibility !== "hidden" &&
      style.pointerEvents !== "none" &&
      el.getBoundingClientRect().height > 0
    ) {
      return true;
    }
  }
  return false;
}
function onStudioKeydown(e: KeyboardEvent) {
  if (e.defaultPrevented || e.isComposing || e.keyCode === 229 || busy.value)
    return;
  if (
    document.querySelector("dialog[open]") ||
    hasVisibleOverlay(".ant-modal-wrap, .co-pose3d-backdrop")
  )
    return;
  if (
    e.key === "Escape" &&
    !hasVisibleOverlay(
      ".ant-select-dropdown:not(.ant-select-dropdown-hidden), .ant-popover:not(.ant-popover-hidden), .ant-dropdown:not(.ant-dropdown-hidden)",
    )
  ) {
    if (panel.value) {
      e.preventDefault();
      if (panel.value === "library" && libraryDetails.value) library();
      else leavePanel();
      return;
    }
    if (directorOpen.value) {
      e.preventDefault();
      directorOpen.value = false;
      return;
    }
    if (camerasOpen.value) {
      e.preventDefault();
      camerasOpen.value = false;
      return;
    }
    if (home.value) {
      e.preventDefault();
      emit("close");
      return;
    }
  }
  const el = e.target as HTMLElement | null;
  const editable =
    !!el?.matches("input,textarea,select,[contenteditable]") ||
    !!el?.isContentEditable;
  if (
    e.altKey &&
    !e.ctrlKey &&
    !e.metaKey &&
    !e.shiftKey &&
    e.key.toLowerCase() === "m" &&
    !home.value &&
    !editable
  ) {
    e.preventDefault();
    setLayoutMode(preferredLayout.value === "pro" ? "standard" : "pro");
    return;
  }
  if (
    (e.ctrlKey || e.metaKey) &&
    !e.altKey &&
    !home.value &&
    !panel.value &&
    !editable
  ) {
    const key = e.key.toLowerCase();
    if (key === "z" && !e.shiftKey && history.value.length) {
      e.preventDefault();
      undo();
      return;
    }
    if (((key === "z" && e.shiftKey) || (key === "y" && !e.shiftKey)) && redoHistory.value.length) {
      e.preventDefault();
      redo();
    }
  }
}
const clock = (time: number) =>
  String(Math.floor(time / 60)).padStart(2, "0") +
  ":" +
  String(Math.floor(time % 60)).padStart(2, "0");
const primaryCutLabel = computed(() =>
  pendingCut.value
    ? pendingCut.value.repackagedFrom
      ? "查看字幕进度"
      : pendingCut.value.remixedFrom
        ? "查看混音进度"
        : "查看拍摄进度"
    : finalCut.value
      ? "查看正式版"
      : draft.value
        ? "查看初剪"
        : canShoot.value
          ? revisedDraft.value
            ? "重拍标记并更新初剪"
            : "生成初剪"
          : "预演全片",
);
function triggerPrimaryCut() {
  if (
    draft.value ||
    finalCut.value ||
    pendingCut.value ||
    !canShoot.value
  ) {
    go(2);
  } else {
    void shoot("draft");
  }
}
const currentShotReviewTime = computed(() => {
  if (!reviewing.value || !movieUrl.value || !s.value) return undefined;
  return Math.max(
    0,
    subtitlePlayheadMs.value / 1000 -
      lengthOf(p.value.shots.slice(0, p.value.index)),
  );
});
</script>

<template>
  <ADrawer
    :open="true"
    :width="drawerWidth"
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
      <div
        class="co-app co-guide"
        :class="{
          'is-pro': isPro,
          'is-home': home,
          'has-overlay-panel': isOverlayPanel,
        }"
      >
        <header class="co-top">
          <div class="co-row co-logo">
            <template v-if="home">
              <span class="co-brandicon"><PhFilmSlate weight="fill" /></span>
              <strong>短剧片场</strong>
            </template>
            <template v-else>
              <button
                type="button"
                class="co-btn co-quiet"
                aria-label="返回工程列表"
                title="返回工程列表"
                :disabled="!!busy"
                @click="projectHome"
              >
                <PhCaretLeft /><span class="co-top-label">返回工程列表</span>
              </button>
              <span class="co-slash">/</span>
              <button
                type="button"
                class="co-project"
                :class="{ 'is-chosen': panel === 'projects' }"
                title="工程设置"
                @click="panel === 'projects' ? open('') : open('projects')"
                :disabled="!!busy"
              >
                <span>{{
                  p.title.trim() || "未命名短剧"
                }}</span><PhPencilSimple />
              </button>
            </template>
          </div>
          <nav
            v-if="ready && isPro && !['trial', 'audition', 'around'].includes(panel)"
            class="co-pro-steps"
            aria-label="制作流程"
          >
            <button
              v-for="({ id, name }, i) in phases"
              :key="i"
              type="button"
              :aria-label="name"
              :aria-current="p.step === id ? 'step' : undefined"
              :class="{ 'is-now': p.step === id }"
              :disabled="!!busy || ([4, 2].includes(id) && !count)"
              @click="go(id)"
            >
              {{ name }}
            </button>
          </nav>
          <div class="co-row co-toptools">
            <ColabOneDramaDirector
              v-if="ready && !home && allowExternal && !(isPro && p.step === 1 && count > 0)"
              :key="p.id + '-drawer'"
              presentation="drawer"
              :open="directorOpen"
              :active="!!directorRun"
              :provider="textProvider ? names[textProvider] : ''"
              :messages="p.director?.messages || []"
              :reports="directorReports"
              :busy="busy"
              :can-shoot="canShoot"
              :score-choice="
                !count || (p.step !== 1 && p.step !== 2)
                  ? (p.scoreMode ?? 'auto')
                  : undefined
              "
              :score-outdated="scoreOutdated"
              :can-review="!!draft"
              :has-shots="!!count || !!p.story.trim()"
              :has-cast="!!p.roles.length"
              :previs="nativeStage && !!count && !pendingCut"
              @stage="stageCurrent('auto')"
              @toggle="directorOpen = !directorOpen"
              @score="setScore"
              @settings="open('settings')"
              @run="runDirector"
              @stop="directorRun?.abort()"
              @seek="directorSeek"
            />
            <button
              type="button"
              class="co-btn co-quiet"
              :class="{ 'is-chosen': panel === 'library' || backToLibrary }"
              aria-label="角色库"
              title="角色库"
              :disabled="!!busy"
              @click="library"
            >
              <PhUsers /><span class="co-top-label">角色库</span>
            </button>
            <button
              type="button"
              class="co-btn co-quiet"
              :class="{ 'is-chosen': panel === 'settings' }"
              aria-label="创作设置"
              title="创作设置"
              :disabled="!!busy"
              @click="panel === 'settings' ? open('') : open('settings')"
            >
              <PhSlidersHorizontal /><span class="co-top-label">创作设置</span>
            </button>
            <div
              v-if="!home"
              class="co-drama-mode-switch"
              role="radiogroup"
              aria-label="片场界面模式"
            >
              <button
                type="button"
                role="radio"
                class="co-mode-opt"
                :class="{ 'is-active': effectiveLayout === 'standard' }"
                :aria-checked="effectiveLayout === 'standard'"
                :disabled="!!busy"
                title="标准模式：五步向导清晰排布（Alt+M）"
                @click="setLayoutMode('standard')"
              >
                <PhListChecks :size="14" aria-hidden="true" /><span>标准</span>
              </button>
              <button
                type="button"
                role="radio"
                class="co-mode-opt"
                :class="{ 'is-active': effectiveLayout === 'pro' }"
                :aria-checked="effectiveLayout === 'pro'"
                :disabled="!!busy || narrowForPro"
                :title="
                  narrowForPro
                    ? '窗口宽度小于 960px 时自动使用标准布局'
                    : '专业模式：导演台三栏与比例时间轴（Alt+M）'
                "
                @click="setLayoutMode('pro')"
              >
                <PhColumns :size="14" aria-hidden="true" /><span>专业</span>
              </button>
            </div>
            <button
              v-if="ready && isPro && p.step === 1 && count > 0 && !['trial', 'audition', 'around'].includes(panel)"
              type="button"
              class="co-btn co-small co-primary"
              :disabled="!!busy"
              @click="triggerPrimaryCut"
            >
              <PhFilmSlate />{{ primaryCutLabel }}
            </button>
            <span v-if="!home" class="co-top-divider" aria-hidden="true" />
            <button
              v-if="!home"
              type="button"
              class="co-btn co-tool"
              :disabled="!history.length || !!busy"
              title="撤销上次修改 (Ctrl+Z)"
              aria-label="撤销上次修改"
              @click="undo"
            >
              <PhArrowCounterClockwise />
            </button>
            <button
              v-if="!home"
              type="button"
              class="co-btn co-tool"
              :disabled="!redoHistory.length || !!busy"
              title="重做上次修改 (Ctrl+Shift+Z)"
              aria-label="重做上次修改"
              @click="redo"
            >
              <PhArrowClockwise />
            </button>
            <span class="co-top-divider" aria-hidden="true" />
            <button
              type="button"
              class="co-btn co-tool co-close-btn"
              :disabled="!!busy"
              title="关闭短剧片场"
              aria-label="关闭短剧片场"
              @click="emit('close')"
            >
              <PhX />
            </button>
          </div>
        </header>
        <nav
          v-if="ready && !home && !isPro && !['trial', 'audition', 'around'].includes(panel)"
          class="co-steps"
          aria-label="制作流程"
        >
          <button
            v-for="({ id, name }, i) in phases"
            :key="i"
            type="button"
            :aria-label="name"
            :aria-current="p.step === id ? 'step' : undefined"
            :class="{ 'is-now': p.step === id }"
            :disabled="([4, 2].includes(id) && !count) || !!busy"
            @click="go(id)"
          >
            <b
              ><PhCheck
                v-if="
                  i < phases.findIndex((phase) => phase.id === p.step) &&
                  (id !== 0 || p.roles.length) &&
                  (id !== 3 || count)
                "
              /><template v-else>{{ i + 1 }}</template></b
            >
            <span class="co-step-copy">
              <strong>{{ name }}</strong>
              <small>{{ phaseSubtitle(id) }}</small>
            </span>
          </button>
        </nav>
        <div
          v-if="ready && !home && narrowForPro && preferredLayout === 'pro' && !fallbackBannerDismissed"
          class="co-fallback-banner"
          role="status"
        >
          <span>当前窗口较窄，已临时切换为标准布局；拉宽窗口后将自动恢复你的专业模式偏好。</span>
          <button
            type="button"
            class="co-btn co-tool"
            aria-label="关闭提示"
            @click="fallbackBannerDismissed = true"
          >
            <PhX :size="14" />
          </button>
        </div>
        <div v-if="ready" class="co-workspace-host">
          <input
            ref="folderInput"
            hidden
            type="file"
            webkitdirectory
            multiple
            aria-label="选择定妆文件夹"
            @change="importFolders(folderInput?.files)"
          />
          <input
            ref="projectInput"
            hidden
            type="file"
            accept=".json"
            aria-label="选择短剧工程"
            @change="importProject(projectInput?.files?.[0])"
          />
          <div
            v-if="busy && !directorRun"
            class="co-drama-message"
            role="status"
          >
            <PhArrowsClockwise />{{ busy }}…
            <button
              v-if="stageRun"
              type="button"
              class="co-btn co-small"
              @click="stageRun?.abort()"
            >
              停止预演
            </button>
            <button
              v-if="batch"
              type="button"
              class="co-btn co-small"
              :disabled="stopBatch"
              @click="stopBatch = true"
            >
              {{
                stopBatch
                  ? "正在停止"
                  : batch !== "import"
                    ? "本镜后停止"
                    : "取消导入"
              }}
            </button>
          </div>
          <div v-if="error" class="co-drama-message is-error" role="alert">
            {{ error }}
            <button
              type="button"
              class="co-btn co-tool"
              @click="error = ''"
              aria-label="关闭提示"
            >
              <PhX />
            </button>
          </div>
          <div
            v-if="!home && !panel && [1, 2, 4].includes(p.step) && count && (!p.boards || boardTasks.length)"
            class="co-board-check co-row co-between"
          >
            <div class="co-row co-gap">
              <PhImage />
              <strong>场景与分镜图</strong>
              <span v-if="p.boards" class="co-meta">
                已确认 {{ approvedBoards }} / {{ boardTasks.length }}
              </span>
              <span v-else class="co-meta">旧工程可启用拍前审图</span>
            </div>
            <button type="button" class="co-btn co-small" :disabled="!!busy"
              :class="{ 'co-ai': p.boards && approvedBoards !== boardTasks.length }"
              @click="reviewBoards()">
              {{ p.boards && approvedBoards !== boardTasks.length ? "补图与审图" : "查看场景与构图" }}
            </button>
          </div>
          <div
            class="co-stage-main"
            :inert="!!busy || isOverlayPanel || undefined"
          >
            <div v-if="!(isPro && p.step === 1 && count && s && !['trial', 'audition', 'around'].includes(panel))" class="co-body">
              <div class="co-space">
                <div
                  v-if="['trial', 'audition', 'around'].includes(panel)"
                  class="co-row co-between co-border"
                >
                  <div class="co-row">
                    <button
                      type="button"
                      class="co-btn co-quiet"
                      @click="leavePanel()"
                    >
                      <PhCaretLeft />{{
                        backToLibrary
                          ? "返回角色库"
                          : home
                            ? "返回工程列表"
                            : "返回创作"
                      }}
                    </button>
                    <h2>{{ activePanelTitle }}</h2>
                  </div>
                </div>
                <ColabOneDramaProjects
                  v-if="home"
                  :projects="desk.projects"
                  :current="desk.current"
                  :photos="photos"
                  :outputs="outputs"
                  @create="switchProject()"
                  @import="projectInput?.click()"
                  @select="switchProject"
                  @remove="askDeleteProject"
                  @play-deliverable="openShelfDeliverableReview"
                  @open-intermediates="openShelfIntermediates"
                />
              <section v-else-if="!['trial', 'audition', 'around'].includes(panel) && p.step === 0">
                <div class="co-row co-between co-hero">
                  <div>
                    <h2>选角与定妆</h2>
                    <p>
                      {{
                        p.roles.length
                          ? p.roles.length +
                            " 位角色 · " +
                            p.roles.reduce((n, r) => n + r.photos.length, 0) +
                            " 张定妆照。点击照片组查看全部。"
                          : "从角色库选人，或批量导入定妆文件夹。"
                      }}
                    </p>
                  </div>
                  <div class="co-row co-gap" v-if="p.roles.length">
                    <button class="co-btn" @click="editRole()">
                      <PhPlus />添加角色</button
                    ><button class="co-btn co-quiet" @click="library">
                      <PhUsers />从角色库选
                    </button>
                    <button
                      class="co-btn co-quiet"
                      @click="folderInput?.click()"
                    >
                      <PhFolderOpen />导入定妆文件夹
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
                      <button
                        class="co-faces"
                        :aria-label="'查看' + r.name + '的全部定妆照'"
                        @click="viewRole(r)"
                      >
                        <span
                          v-for="key in contactViews(r)"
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
                    <button class="co-btn" @click="folderInput?.click()">
                      <PhFolderOpen />导入定妆文件夹
                    </button>
                  </div>
                  <button
                    class="co-btn co-quiet co-small"
                    @click="projectInput?.click()"
                  >
                    <PhFolderOpen />打开工程
                  </button>
                </div>
                <div class="co-foot">
                  <span class="co-hint"
                    >定妆照用于人物参考。首尾帧由你在需要转场时单独指定。</span
                  ><button class="co-btn co-primary" @click="go(count ? 1 : 3)">
                    {{
                      count
                        ? "返回分镜"
                        : p.roles.length
                          ? "下一步，写剧本"
                          : "先写剧情或传首尾帧"
                    }}
                  </button>
                </div>
              </section>
              <section
                v-else-if="!['trial', 'audition', 'around'].includes(panel) && p.step === 3 && count"
                class="co-stack co-written"
              >
                <div class="co-row co-between">
                  <div>
                    <h2>分场剧本</h2>
                    <p>
                      {{ count }} 镜 · {{ lineCountLabel }} ·
                      {{ total }} 秒。每处修改都同步到对应分镜。
                    </p>
                  </div>
                  <div class="co-row co-gap">
                    <ASelect
                      aria-label="按角色筛选剧本"
                      v-model:value="dialogueRole"
                      :options="[
                        { label: '全部角色', value: '' },
                        ...p.roles.map((r) => ({ label: r.name, value: r.id })),
                      ]"
                    />
                    <button
                      class="co-btn"
                      @click="
                        go(1);
                        editingStory = true;
                      "
                    >
                      编辑原始剧情
                    </button>
                    <button class="co-btn co-primary" @click="go(1)">
                      查看分镜
                    </button>
                  </div>
                </div>
                <ColabOneDramaInsert
                  label="在开头插入"
                  :photos="photos"
                  @insert="insert($event, -1)"
                />
                <article
                  class="co-stack co-talkscene"
                  v-for="(sh, i) in p.shots"
                  v-show="
                    !dialogueRole ||
                    colabOneDramaParticipants(sh).includes(dialogueRole)
                  "
                  :key="sh.id"
                >
                  <div class="co-row co-between">
                    <strong class="co-beat"
                      ><b>第 {{ i + 1 }} 镜</b>{{ sh.title }}</strong
                    ><button
                      class="co-btn co-quiet co-small"
                      @click="
                        go(1);
                        pick(i);
                      "
                    >
                      查看本镜
                    </button>
                  </div>
                  <label class="co-field co-script-scene"
                    ><span>场景</span
                    ><input
                      :aria-label="'第 ' + (i + 1) + ' 镜场景'"
                      :disabled="sh.locked"
                      v-model="sh.scene"
                      maxlength="300"
                      placeholder="内景 · 地点 · 日夜"
                  /></label>
                  <textarea
                    v-model="sh.desc"
                    @input="delete sh.music"
                    :rows="sh.kind === 'card' ? 1 : 2"
                    :aria-label="'第 ' + (i + 1) + ' 镜动作'"
                    :maxlength="sh.kind === 'card' ? 80 : 3000"
                    :disabled="sh.locked"
                    placeholder="动作与画面"
                  />
                  <span class="co-meta" v-if="colabOneDramaCast(sh).length"
                    >{{ sh.excludeCast ? "画外音" : "出场" }} ·
                    {{ colabOneDramaCast(sh).map(roleName).join("、") }}</span
                  >
                  <ColabOneDramaLines
                    :plan="p"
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
                  <button class="co-btn co-primary" @click="go(1)">
                    完成对白，查看分镜
                  </button>
                </div>
              </section>
              <section v-else-if="!['trial', 'audition', 'around'].includes(panel) && (p.step === 1 || p.step === 3)">
                <button
                  v-if="compactStory"
                  class="co-storybox co-story-summary"
                  aria-label="编辑整段剧情"
                  @click="editingStory = true"
                >
                  <PhFileText /><span>{{ p.story }}</span
                  ><strong><PhPencilSimple />编辑剧情</strong>
                </button>
                <div
                  v-if="!compactStory"
                  class="co-row co-between co-hero co-script-intro"
                >
                  <div>
                    <h2>{{ count ? "原始剧情" : "剧本与场次" }}</h2>
                    <p v-if="!p.roles.length">
                      没有固定角色也能拍。用「旁白：台词」为画面配旁白。
                    </p>
                    <p v-else-if="textProvider">
                      AI 按角色编排分镜和台词。可用「旁白：台词」或「角色名（内心独白）：台词」标注画外音。
                    </p>
                    <p v-else>
                      空行换镜。可写「角色名：台词」「旁白：台词」或「角色名（内心独白）：台词」。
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
                      class="co-btn co-small"
                      :class="{ 'is-chosen': p.autoCamera }"
                      :aria-pressed="!!p.autoCamera"
                      title="拆分剧本时，按镜头内容安排景别、摄影机运动和构图"
                      @click="p.autoCamera = !p.autoCamera"
                    >
                      <PhCheck v-if="p.autoCamera" /><PhVideoCamera
                        v-else
                      />自动设计镜头
                    </button>
                    <button
                      class="co-btn co-small co-quiet"
                      @click="open('projects')"
                    >
                      {{ p.format }} · {{ p.style }}<PhPencilSimple />
                    </button>
                  </div>
                </div>
                <section v-if="!compactStory" class="co-storybox">
                  <p v-if="count" class="co-hint">
                    重新编排会重建分镜。只改一句台词或一场动作时，可直接编辑分场剧本。
                  </p>
                  <textarea
                    v-model="p.story"
                    :rows="count ? 4 : 7"
                    maxlength="40000"
                    aria-label="整段剧情"
                    placeholder="粘贴完整剧情或现成剧本。可用「内景 · 会客室 · 夜」分场，空行换镜。角色名后加冒号即可写入指定台词。"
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
                        v-if="count && p.story.trim()"
                        class="co-btn co-small co-quiet"
                        @click="editingStory = false"
                      >
                        收起剧情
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
                  <p v-if="p.autoCamera" class="co-hint">
                    自动拆镜会结合人物调度，给出景别和拍摄手法。可在分镜阶段逐镜修改。
                  </p>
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
                      <p>需要衔接场景时，可单独指定首帧或尾帧。</p>
                    </div>
                    <button class="co-btn co-small" @click="insert('shot', -1)">
                      <PhPencilSimple />手动写分镜
                    </button>
                  </div>
                  <ColabOneDramaFrames
                    :photos="photos"
                    :allow-external="allowExternal"
                    @upload="loadFrames"
                    @update="setFrames"
                  />
                </div>
                <template v-else-if="s">
                  <div class="co-row co-between co-arranged">
                    <div class="co-row co-gap">
                      <h3><PhFilmSlate />分镜与对白</h3>
                      <span class="co-meta"
                        >{{ count }} 镜 · {{ lineCountLabel }} ·
                        {{ total }} 秒</span
                      >
                    </div>
                    <div class="co-row co-gap">
                      <button
                        type="button"
                        class="co-btn co-small"
                        :class="{ 'is-chosen': camerasOpen }"
                        :aria-expanded="camerasOpen"
                        @click="camerasOpen = !camerasOpen"
                      >
                        <PhVideoCamera />摄影设计
                      </button>
                      <button
                        type="button"
                        class="co-btn co-quiet co-small"
                        @click="go(3)"
                      >
                        <PhFileText />全剧对白
                      </button>
                      <button
                        type="button"
                        class="co-btn co-quiet co-small"
                        @click="go(4)"
                      >
                        查看场记单
                      </button>
                    </div>
                  </div>
                  <ColabOneDramaScore
                    :plan="p"
                    :disabled="!!busy || !!pendingCut"
                    :outdated="scoreOutdated"
                    :upgrade="!share && !needsUpgrade"
                    @upgrade="emit('upgrade')"
                    @change="setScore"
                    @seek="seek"
                  />
                  <div
                    v-if="unconfirmed.length"
                    class="co-stage-pending"
                    role="group"
                    aria-label="白模待确认"
                  >
                    <div class="co-stage-pending-head">
                      <div class="co-row">
                        <strong>白模待确认</strong>
                        <span class="co-meta">{{ unconfirmed.length }} 镜</span>
                      </div>
                      <button
                        v-if="unconfirmed.length > 8"
                        type="button"
                        class="co-btn co-quiet co-small"
                        :aria-expanded="pendingStagesExpanded"
                        @click="pendingStagesExpanded = !pendingStagesExpanded"
                      >
                        {{ pendingStagesExpanded ? "收起单行" : "展开全部" }}
                      </button>
                    </div>
                    <div
                      class="co-stage-pending-list"
                      :class="{
                        'is-compact':
                          unconfirmed.length > 8 && !pendingStagesExpanded,
                      }"
                      @wheel="
                        unconfirmed.length > 8 && !pendingStagesExpanded
                          ? onHorizontalWheel($event)
                          : undefined
                      "
                    >
                      <button
                        v-for="index in unconfirmed"
                        :key="index"
                        type="button"
                        class="co-btn co-small"
                        :disabled="!!busy"
                        @click="showStage(index)"
                      >
                        第 {{ index + 1 }} 镜
                      </button>
                    </div>
                  </div>
                  <ColabOneDramaCameras
                    v-if="camerasOpen"
                    :key="s.id"
                    :shots="p.shots"
                    :index="p.index"
                    @apply="applyCameras"
                    @close="camerasOpen = false"
                  />
                  <div
                    v-else-if="textProvider && framed.length > 1"
                    class="co-row co-between co-drama-batch"
                  >
                    <span class="co-hint"
                      >只改有首尾帧且未锁定的画面描述。每镜向{{
                        names[textProvider]
                      }}发送一次图片和剧情。</span
                    >
                    <button
                      type="button"
                      class="co-btn co-small co-ai"
                      @click="inferFrames(true)"
                    >
                      <PhSparkle />一起推演 {{ framed.length }} 镜
                    </button>
                  </div>
                  <!-- Top compact horizontal filmstrip (moved up from page bottom) -->
                  <div
                    class="co-stack co-drama-timeline is-top"
                    :class="{ 'is-expanded': filmstripExpanded }"
                  >
                    <div class="co-row co-between">
                      <div class="co-row co-gap">
                        <h3>镜头顺序</h3>
                        <span class="co-meta"
                          >第 {{ p.index + 1 }} / {{ count }} 镜</span
                        >
                        <button
                          v-if="count > 6"
                          type="button"
                          class="co-btn co-quiet co-small"
                          :aria-expanded="filmstripExpanded"
                          @click="filmstripExpanded = !filmstripExpanded"
                        >
                          {{ filmstripExpanded ? "收起单行" : "展开网格" }}
                        </button>
                      </div>
                      <div class="co-row co-gap">
                        <button
                          type="button"
                          class="co-btn co-tool"
                          :disabled="!p.index || s.locked"
                          aria-label="前移一镜"
                          title="向左前移一镜"
                          @click="move(-1)"
                        >
                          <PhCaretLeft />
                        </button>
                        <button
                          type="button"
                          class="co-btn co-tool"
                          :disabled="p.index === count - 1 || s.locked"
                          aria-label="后移一镜"
                          title="向右后移一镜"
                          @click="move(1)"
                        >
                          <PhCaretRight />
                        </button>
                        <span class="co-tool-sep" aria-hidden="true" />
                        <button
                          type="button"
                          class="co-btn co-tool"
                          aria-label="复制本镜"
                          title="复制本镜"
                          @click="duplicate"
                        >
                          <PhCopy />
                        </button>
                        <button
                          type="button"
                          class="co-btn co-tool co-tool-danger"
                          aria-label="删除本镜"
                          title="删除本镜"
                          :disabled="s.locked"
                          @click="remove"
                        >
                          <PhTrash />
                        </button>
                        <span class="co-tool-sep" aria-hidden="true" />
                        <button
                          type="button"
                          class="co-btn co-small"
                          @click="insert('shot')"
                        >
                          <PhPlus />加一镜
                        </button>
                      </div>
                    </div>
                    <div
                      ref="topFilmstrip"
                      class="co-strip"
                      @wheel="!filmstripExpanded ? onHorizontalWheel($event) : undefined"
                    >
                      <button
                        v-for="(sh, i) in p.shots"
                        :key="sh.id"
                        type="button"
                        class="co-thumb"
                        :class="{ 'is-current': p.index === i }"
                        :aria-label="'第 ' + (i + 1) + ' 镜 ' + sh.title"
                        :aria-pressed="p.index === i"
                        @click="seek(i)"
                      >
                        <ColabOneDramaCastPreview
                          v-if="ensemble(sh)"
                          :plan="p"
                          :shot="sh"
                          :roles="p.roles"
                          :photos="photos"
                        />
                        <span class="co-img" v-else-if="previewPhoto(sh)"
                          ><img :src="previewPhoto(sh)" alt=""
                        /></span>
                        <span class="co-title-frame" v-else
                          ><span>{{
                            sh.kind === "card" ? sh.desc : sh.title
                          }}</span></span
                        >
                        <span class="co-idx">{{
                          String(i + 1).padStart(2, "0")
                        }}</span>
                        <span
                          v-if="sh.review"
                          class="co-review-flag"
                          :class="{ 'is-good': sh.review === 'retain' }"
                        >
                          {{ sh.review === "retain" ? "选用" : "待重拍" }}
                        </span>
                        <span
                          v-else-if="unconfirmedSet.has(i)"
                          class="co-thumb-stage"
                        >
                          待确认
                        </span>
                        <span
                          v-if="sh.kind !== 'card' && sh.title && (ensemble(sh) || previewPhoto(sh))"
                          class="co-thumb-title"
                        >
                          {{ sh.title }}
                        </span>
                        <span class="co-sec"
                          ><PhLock v-if="sh.locked" />{{ sh.seconds }}s</span
                        >
                      </button>
                    </div>
                  </div>
                  <div class="co-editpair co-written" :key="s.id">
                    <!-- Left Column: Pure Story, Scene, Cast & Dialogue (Never buried under accordions!) -->
                    <div class="co-stack co-shot-story-col">
                      <div class="co-row co-between">
                        <strong class="co-beat"
                          ><b>第 {{ p.index + 1 }} 镜</b>{{ s.title }}</strong
                        >
                        <div v-if="count > 1" class="co-row co-gap co-shot-nav">
                          <button
                            type="button"
                            class="co-btn co-small"
                            :disabled="!p.index"
                            @click="seek(p.index - 1)"
                          >
                            上一镜
                          </button>
                          <button
                            type="button"
                            class="co-btn co-small"
                            :disabled="p.index === count - 1"
                            @click="seek(p.index + 1)"
                          >
                            下一镜
                          </button>
                        </div>
                        <button
                          v-if="s.locked"
                          type="button"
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
                          type="button"
                          class="co-btn co-small"
                          :class="{ 'is-chosen': advanced }"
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
                        <label
                          v-if="s.kind !== 'card'"
                          class="co-field co-script-scene"
                          ><span>场景</span>
                          <input
                            v-model="s.scene"
                            @input="delete s.music"
                            maxlength="300"
                            aria-label="场次与地点"
                            placeholder="场次 · 内外景 · 地点 · 日夜"
                          />
                        </label>
                        <textarea
                          id="co-drama-desc"
                          class="co-written-desc"
                          :maxlength="s.kind === 'card' ? 80 : 3000"
                          :rows="s.kind === 'card' ? 1 : 3"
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
                          @input="delete s.music"
                        />
                        <div
                          v-if="s.kind === 'shot' && p.roles.length"
                          class="co-row co-gap co-frame-cast"
                        >
                          <span class="co-meta">出场</span>
                          <button
                            v-for="a in p.roles"
                            :key="a.id"
                            type="button"
                            class="co-btn co-small"
                            :class="{
                              'is-chosen':
                                !s.excludeCast &&
                                colabOneDramaCast(s).includes(a.id),
                            }"
                            :disabled="
                              !s.excludeCast &&
                              s.lines.some((l) => colabOneDramaIsDialogue(l) && l.who === a.id)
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
                          <button
                            type="button"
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
                        </div>
                      </fieldset>
                      <ColabOneDramaLines
                        :plan="p"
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
                    <!-- Right Column: Visual Monitor + Structured Technical Controls -->
                    <div class="co-stack co-shot-right">
                      <button
                        type="button"
                        class="co-still"
                        :class="{ 'is-anchored': s.firstFrame || s.lastFrame || s.continueFrom }"
                        aria-label="试演这一镜"
                        @click="rehearse('trial')"
                      >
                        <span class="co-title-frame" v-if="s.kind === 'card'"
                          ><span>{{ colabOneDramaSubtitleText(s.desc) }}</span></span
                        >
                        <ColabOneDramaCastPreview
                          v-else-if="ensemble(s)"
                          :plan="p"
                          :shot="s"
                          :roles="p.roles"
                          :photos="photos"
                        />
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
                                : ensemble(s)
                                  ? " · " +
                                    colabOneDramaCast(s).length +
                                    " 人出场"
                                  : ""
                          }}</span
                        >
                        <span class="co-bigplay"
                          ><PhPlay weight="fill" :size="22"
                        /></span>
                        <span class="co-staticline">{{
                          colabOneDramaSubtitleText(s.lines[0]?.text)
                        }}</span>
                      </button>
                      <div class="co-row co-between">
                        <button
                          v-if="s.kind !== 'card'"
                          type="button"
                          class="co-btn co-small co-quiet"
                          @click="openViews()"
                        >
                          <PhImage />{{ selectedImageCount }}
                          张参考图
                        </button>
                        <span class="co-meta" :title="s.camera"
                          >{{
                            s.kind === "card"
                              ? "淡入淡出"
                              : s.frame +
                                " · " +
                                (colabOneDramaCameraFor(s)?.name || s.camera)
                          }}
                          · {{ s.seconds }} 秒</span
                        >
                      </div>
                      <div
                        v-if="
                          s.setup?.angle ||
                          s.setup?.composition ||
                          s.setup?.focus ||
                          s.setup?.lens
                        "
                        class="co-meta"
                      >
                        {{
                          [
                            s.setup.angle,
                            s.setup.composition,
                            s.setup.lens,
                            s.setup.focus,
                          ]
                            .filter(Boolean)
                            .join(" · ")
                        }}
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
                          type="button"
                          :disabled="s.locked"
                          class="co-btn co-small"
                          @click="p.boards && !s.image ? reviewBoards(s.id) : shotInput?.click()"
                        >
                          <PhImage v-if="p.boards && !s.image" /><PhUploadSimple v-else />{{
                            s.image ? "替换构图" : p.boards ? "分镜构图" : "传构图"
                          }}
                        </button>
                        <button
                          v-if="s.image"
                          type="button"
                          :disabled="s.locked"
                          class="co-btn co-tool"
                          aria-label="移除构图"
                          @click="
                            checkpoint();
                            s.image = '';
                            delete s.direction;
                          "
                        >
                          <PhX />
                        </button>
                        <button
                          type="button"
                          class="co-btn co-small"
                          @click="rehearse('around')"
                        >
                          <PhPlay />连看前后
                        </button>
                        <button
                          type="button"
                          class="co-btn co-small"
                          @click="rehearse('trial')"
                        >
                          试演本镜
                        </button>
                      </div>
                      <div class="co-h3-check" v-if="s.kind !== 'card'">
                        <div class="co-row co-between">
                          <b>{{
                            s.motion?.enabled
                              ? "H3 · 运动参考"
                              : refs.length || shotBoard
                                ? "H3 · 多参考"
                                : s.firstFrame || s.lastFrame
                                  ? "H3 · 关键帧"
                                  : "H3 · 文生视频"
                          }}</b>
                          <button
                            type="button"
                            class="co-btn co-quiet co-small"
                            @click="go(4)"
                          >
                            {{
                              colabOneDramaDirection(s, p)
                                ? "拍摄指令就绪"
                                : "检查拍摄指令"
                            }}
                          </button>
                        </div>
                        <p v-if="s.review === 'retake'">
                          场记已标为待重拍。{{ s.memo }}
                        </p>
                        <p v-if="actionNotes && action?.pace === '迅速'">
                          {{
                            action.drop
                              ? "随警示立即下蹲，不等台词说完。"
                              : "动作跟随信号立即开始，按实速完成。"
                          }}
                        </p>
                        <button
                          v-if="riskPhoto && !s.locked"
                          type="button"
                          class="co-btn co-small co-review-ref-alert"
                          @click="
                            openViews(
                              riskPhoto.role.id,
                              p.index,
                              riskPhoto.photo,
                            )
                          "
                        >
                          <PhImage />检查{{
                            riskPhoto.role.name
                          }}的参考照，避免重复原图动作
                        </button>
                        <p
                          v-if="
                            state.runtime.state === 'ready' &&
                            (!supportsViewHints ||
                              (!supportsLineCue &&
                                colabOneDramaLineCue(
                                  s,
                                  colabOneDramaDirection(s, p) ?? null,
                                ))) &&
                            !needsUpgrade
                          "
                        >
                          当前设备使用旧版拍摄服务。{{
                            !supportsViewHints
                              ? "更新后可识别定妆角度并优化采样。"
                              : "更新后可按指定时机安排首句台词。"
                          }}
                          <button
                            v-if="!share"
                            type="button"
                            @click="emit('upgrade')"
                            class="co-btn co-small"
                          >
                            热更新
                          </button>
                        </p>
                      </div>
                      <p
                        class="co-hint"
                        v-if="
                          s.kind !== 'card' &&
                          !s.motion?.enabled &&
                          !selectedImageCount
                        "
                      >
                        当前按文字拍摄。人物照片或场景构图能帮助保持画面一致。
                      </p>
                      <fieldset class="co-stack co-shot-tech-panel" :disabled="s.locked">
                        <div class="co-stack co-callout" v-if="advanced">
                          <label class="co-field"
                            ><span>镜头名</span
                            ><input
                              v-model="s.title"
                              @input="delete s.music"
                              maxlength="60"
                          /></label>
                          <template v-if="s.kind !== 'card'">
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
                            </div>
                            <ColabOneDramaBeats
                              :key="s.id + '-beats'"
                              :shot="s"
                              :roles="p.roles"
                              @checkpoint="checkpoint"
                            />
                            <ColabOneDramaSetup
                              :plan="p"
                              :key="s.id"
                              :shot="s"
                              :previous="p.shots[p.index - 1]"
                              @checkpoint="checkpoint"
                            />
                            <details class="co-notes">
                              <summary>场记与接戏 · 第 {{ s.take }} 条</summary>
                              <div class="co-stack">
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
                                    @input="delete s.music"
                                    maxlength="500"
                                    placeholder="雨声、列车驶过的声音"
                                /></label>
                              </div>
                            </details>
                            <div class="co-stack co-instruction">
                              <div class="co-row co-between">
                                <strong>H3 拍摄指令</strong>
                                <button
                                  type="button"
                                  class="co-btn co-ai co-small"
                                  v-if="textProvider || allowExternal"
                                  @click="prepareDirections(s)"
                                >
                                  <PhSparkle />{{
                                    !textProvider
                                      ? "设置文字服务"
                                      : colabOneDramaDirection(s, p)
                                        ? "细化本镜指令"
                                        : "编写本镜指令"
                                  }}
                                </button>
                              </div>
                              <div class="co-row co-gap">
                                <button
                                  type="button"
                                  class="co-btn co-small"
                                  :class="{ 'is-chosen': autoCraft }"
                                  :aria-pressed="autoCraft"
                                  :disabled="s.locked"
                                  @click="toggleCraft"
                                >
                                  自动补充摄影指导
                                </button>
                                <small class="co-hint">{{
                                  autoCraft
                                    ? "按本镜景别、机位与调度编写，直接随片提交。"
                                    : "保留原摄影说明。"
                                }}</small>
                              </div>
                              <details
                                v-if="
                                  colabOneDramaDirection(s, p) && s.direction
                                "
                              >
                                <summary>查看英文画面与声音说明</summary>
                                <p>{{ s.direction.action }}</p>
                                <p v-if="actionNotes">{{ actionNotes }}</p>
                                <p>{{ s.direction.ambience }}</p>
                                <p
                                  v-for="(v, i) in s.direction.voices"
                                  :key="i"
                                >
                                  第 {{ i + 1 }} 句 · {{ v }}
                                </p>
                              </details>
                              <p v-else>
                                当前使用本镜原文。{{
                                  textProvider
                                    ? "可用 " +
                                      names[textProvider] +
                                      " 编写英文摄影和声音说明，只发送文字。"
                                    : "可在场记单中批量编写英文摄影和声音说明。"
                                }}对白保留原文。
                              </p>
                              <details
                                v-if="
                                  actionNotes && !colabOneDramaDirection(s, p)
                                "
                              >
                                <summary>查看摄影与动作指令</summary>
                                <p>{{ actionNotes }}</p>
                              </details>
                            </div>
                          </template>
                          <div class="co-row co-between">
                            <button
                              type="button"
                              class="co-btn co-quiet co-small"
                              @click="
                                checkpoint();
                                s.locked = true;
                                advanced = false;
                              "
                            >
                              <PhLock />锁定</button
                            ><button
                              type="button"
                              class="co-btn co-small"
                              @click="advanced = false"
                            >
                              <PhCheck />完成调整
                            </button>
                          </div>
                        </div>
                        <details
                          v-if="s.kind !== 'card'"
                          class="co-transition-frames"
                          :open="!!(s.firstFrame || s.lastFrame || s.continueFrom)"
                        >
                          <summary>
                            场景衔接 · 首尾帧<span>{{
                              s.firstFrame || s.lastFrame
                                ? [
                                    s.firstFrame && "首帧",
                                    s.lastFrame && "尾帧",
                                  ]
                                    .filter(Boolean)
                                    .join("和") + "已指定"
                                : "可选"
                            }}</span>
                          </summary>
                          <p class="co-hint">
                            连续动作可选择实拍尾帧接拍。切换场景或角度时请独立构图。
                          </p>
                          <ColabOneDramaFrames
                            :shot="s"
                            :photos="photos"
                            :previous="p.shots[p.index - 1]?.lastFrame"
                            :continuation-issue="p.index || s.continueFrom ? colabOneDramaContinuationIssue(p, p.index) : undefined"
                            @continuation="setContinuation"
                            :allow-external="allowExternal"
                            :provider="
                              textProvider ? names[textProvider] : undefined
                            "
                            @upload="loadFrames"
                            @update="setFrames"
                            @infer="inferFrames()"
                            @settings="open('settings')"
                          />
                          <button
                            v-if="s.firstFrame && s.lastFrame"
                            type="button"
                            class="co-btn co-small co-quiet"
                            @click="setFrames()"
                          >
                            清除本镜首尾帧
                          </button>
                        </details>
                        <ColabOneDramaMotion
                          v-if="s.kind !== 'card'"
                          :key="s.id"
                          :shot="s"
                          :plan="p"
                          :photos="photos"
                          :outdated="motionOutdated"
                          :native="nativeStage && !pendingCut"
                          :ai="!!textProvider"
                          @stage="stageCurrent($event, p.index)"
                          @inspect="showStage"
                          @attach="attachMotion"
                          @checkpoint="checkpoint"
                        />
                      </fieldset>
                    </div>
                  </div>
                  <div class="co-foot">
                    <span class="co-hint"
                      >当前第 {{ p.index + 1 }} / {{ count }} 镜 · 总计
                      {{ clock(total) }}</span
                    >
                    <button
                      type="button"
                      class="co-btn co-primary"
                      @click="triggerPrimaryCut"
                    >
                      <PhFilmSlate />{{ primaryCutLabel }}
                    </button>
                  </div>
                </template>
              </section>
              <ColabOneDramaSheet
                v-else-if="!['trial', 'audition', 'around'].includes(panel) && p.step === 4 && s"
                :photos="photos"
                :plan="p"
                :has-ai="!!textProvider"
                :can-export="!share || canDownload"
                @edit="
                  go(1);
                  pick($event);
                "
                @review="
                  pick($event);
                  go(2);
                "
                @refs="openViews('', $event)"
                @prepare="prepareDirections()"
                @checkpoint="checkpoint"
              />
              <section v-else-if="watchable && frame.sh">
                <div class="co-row co-between co-hero" v-if="reviewing">
                  <div>
                    <h2>
                      {{
                        version
                          ? labels[colabOneDramaVersionKey(version)]
                          : "检查分镜"
                      }}
                    </h2>
                    <p>
                      {{ singleReview ? version?.plan.title : p.title }} ·
                      {{ p.format }} · {{ scenes.length }} 镜 ·
                      {{ clock(previewDuration) }}
                      <strong
                        v-if="version && result && !showingOldTake"
                        class="co-spark"
                      >
                        · {{ colabOneDramaMixLabel(version) }}</strong
                      >
                    </p>
                  </div>
                  <button class="co-btn co-small" @click="emit('outputs')">
                    <PhFolderOpen />作品库
                  </button>
                </div>
                <ColabOneDramaScore
                  v-if="
                    reviewing && !singleReview && !showingOldTake && !pendingCut
                  "
                  :plan="p"
                  :disabled="!!busy || working"
                  :outdated="scoreOutdated"
                  :upgrade="!share && !needsUpgrade"
                  :remix="remixAction"
                  :can-remix="canShoot"
                  :paid="!!result && version?.delivery === 'h3_1080'"
                  :compare="
                    otherMix
                      ? otherMix.scoreMode === 'auto'
                        ? '对比配乐版'
                        : '对比原声版'
                      : undefined
                  "
                  @upgrade="emit('upgrade')"
                  @change="setScore"
                  @remix="remixVersion"
                  @compare="otherMix && showVersion(otherMix)"
                  @seek="seek"
                />
                <ColabOneDramaSubtitles
                  v-if="
                    reviewing && !singleReview && !showingOldTake && !pendingCut
                  "
                  :plan="p"
                  :cues="activeSubtitleCues"
                  :alignment-source="activeAlignmentSource"
                  :outdated="subtitlesOutdated"
                  :upgrade="!share && !needsUpgrade"
                  :disabled="!!busy || working"
                  :can-repackage="canRepackageSubtitles"
                  :can-download="canDownload"
                  :paid="!!result && version?.delivery === 'h3_1080'"
                  :preview-mode="subtitlePreviewMode"
                  :has-burned-master="!!versionArtifacts.subtitled"
                  :has-clean-master="!!versionArtifacts.clean"
                  :has-remote-srt="!!versionArtifacts.srt"
                  :has-remote-ass="!!versionArtifacts.ass"
                  :show-safe-zone="showSafeZone"
                  @focusin.stop
                  @checkpoint="checkpoint"
                  @update-subtitles="onUpdateSubtitles"
                  @update-card-style="onUpdateCardStyle"
                  @upload-font="onUploadSubtitleFont"
                  @repackage="repackageSubtitles"
                  @upgrade="emit('upgrade')"
                  @seek-ms="seekToMs"
                  @set-preview-mode="setSubtitlePreviewMode"
                  @toggle-safe-zone="showSafeZone = $event"
                  @download-artifact="downloadSubtitleArtifact"
                  @reset-cues="resetSubtitleCues"
                />
                <label
                  v-if="
                    reviewing &&
                    !singleReview &&
                    !showingOldTake &&
                    !pendingCut &&
                    unknownGuide
                  "
                  class="co-row co-gap co-keep-audio"
                >
                  <input type="checkbox" v-model="reuseAudio" />
                  <span
                    >这版沿用初剪原声<small class="co-hint"
                      >旧工程未记录此项。请按拍摄时的设置匹配分镜缓存。</small
                    ></span
                  >
                </label>
                <div
                  class="co-review"
                  :class="{ 'is-tall': p.format === '9:16' }"
                >
                  <div>
                    <div
                      class="co-screen"
                      :class="{ 'is-tall': p.format === '9:16' }"
                    >
                      <template v-if="movieUrl && reviewing">
                        <video
                          :src="movieUrl"
                          ref="video"
                          :key="movieUrl"
                          playsinline
                          controls
                          preload="metadata"
                          @timeupdate="timeUpdate"
                          @ended="timeUpdate"
                          @seeking="timeUpdate"
                          @loadedmetadata="resumeVideo"
                          @error="
                            movieError = '无法播放该版本，请在作品库中打开。'
                          "
                        ></video>
                        <ColabOneDramaSubtitleOverlay
                          v-if="showLiveSubtitleOverlay || showSafeZone"
                          :cues="activeSubtitleCues"
                          :style-config="activeSubtitlesConfig.style"
                          :format="p.format"
                          :current-time-ms="subtitlePlayheadMs"
                          :visible="showLiveSubtitleOverlay"
                          :show-safe-zone="showSafeZone"
                        />
                      </template>
                      <template v-else>
                        <button
                          class="co-drama-monitor"
                          :class="{
                            'is-anchored':
                              frame.sh.firstFrame || frame.sh.lastFrame || frame.sh.continueFrom,
                          }"
                          @click="play"
                          :aria-label="playing ? '暂停预演' : '播放预演'"
                        >
                          <span
                            v-if="frame.sh.kind === 'card'"
                            class="co-title-frame"
                            :style="cardMonitorStyle"
                            >{{ colabOneDramaSubtitleText(frame.sh.desc) }}</span
                          >
                          <video
                            v-else-if="frame.sh.motion?.enabled"
                            ref="rehearsal"
                            :key="frame.sh.id"
                            :src="photos[frame.sh.motion.key]"
                            playsinline
                            muted
                            preload="auto"
                            @loadeddata="syncRehearsal"
                          />
                          <ColabOneDramaCastPreview
                            v-else-if="ensemble(frame.sh)"
                            :plan="p"
                            :shot="frame.sh"
                            :roles="p.roles"
                            :photos="photos"
                          />
                          <img
                            v-else-if="previewPhoto(frame.sh, frame.progress)"
                            :src="previewPhoto(frame.sh, frame.progress)"
                            alt=""
                          />
                          <span v-else>{{
                            frame.sh.desc || frame.sh.title
                          }}</span>
                          <span class="co-film-tag"
                            >{{ frame.sh.motion?.enabled ? "白模预演" : "参考图预演"
                            }}{{
                              frame.sh.motion?.enabled
                                ? ""
                                : frame.sh.lastFrame && frame.progress >= 0.5
                                  ? " · 尾帧"
                                  : frame.sh.firstFrame && frame.progress < 0.5
                                    ? " · 首帧"
                                    : frame.sh.continueFrom ? " · 接拍示意" : ""
                            }}</span
                          >
                          <ColabOneDramaSubtitleOverlay
                            :cues="rehearsalCues"
                            :style-config="activeSubtitlesConfig.style"
                            :format="p.format"
                            :current-time-ms="previewTime * 1000"
                            :visible="subtitlesEnabled && frame.sh.kind !== 'card'"
                            :show-safe-zone="showSafeZone"
                          />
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
                    <div
                      v-if="reviewing && result && !singleReview && s"
                      class="co-row co-gap co-shot-playback"
                    >
                      <button
                        class="co-btn co-small"
                        :disabled="!movieUrl"
                        @click="replayShot"
                      >
                        <PhPlay />重看本镜
                      </button>
                      <button
                        class="co-btn co-small"
                        :aria-pressed="loopIndex === p.index"
                        :class="{ 'is-chosen': loopIndex === p.index }"
                        :disabled="!movieUrl"
                        @click="toggleLoop"
                      >
                        <PhArrowsClockwise />单镜循环
                      </button>
                      <button
                        class="co-btn co-small"
                        :disabled="!movieUrl"
                        :aria-expanded="inspectFrames"
                        :class="{ 'is-chosen': inspectFrames }"
                        @click="toggleFrames"
                      >
                        逐帧检查
                      </button>
                      <button
                        v-if="previousTake"
                        class="co-btn co-small"
                        :class="{ 'is-chosen': showingOldTake }"
                        :aria-pressed="showingOldTake"
                        @click="compareTake"
                      >
                        {{ showingOldTake ? "回到当前条" : "对比上一条" }}
                      </button>
                    </div>
                    <div
                      v-if="
                        inspectFrames &&
                        reviewing &&
                        movieUrl &&
                        s &&
                        !singleReview
                      "
                      class="co-row co-gap co-frame-step"
                      role="group"
                      aria-label="本镜逐帧检查"
                    >
                      <button
                        class="co-btn co-small"
                        :disabled="frameCheck.index === 0"
                        @click="stepFrame(-1)"
                      >
                        前一帧
                      </button>
                      <span class="co-meta"
                        >本镜 {{ (frameCheck.index / 24).toFixed(2) }} 秒 ·
                        {{ frameCheck.index + 1 }} /
                        {{ frameCheck.total }} 帧</span
                      >
                      <button
                        class="co-btn co-small"
                        :disabled="frameCheck.index === frameCheck.total - 1"
                        @click="stepFrame(1)"
                      >
                        后一帧
                      </button>
                    </div>
                    <ColabOneDramaBeatStrip
                      v-if="
                        movieUrl &&
                        reviewing &&
                        !showingOldTake &&
                        (s || singleReview)
                      "
                      :shot="singleReview ? frame.sh : s"
                      :enabled="true"
                      :current-time="singleReview ? undefined : currentShotReviewTime"
                      @seek="seekBeat"
                    />
                    <div
                      class="co-row co-between"
                      v-if="reviewing && displayedOutput"
                    >
                      <span class="co-meta">{{
                        displayedOutput.filename
                      }}</span>
                      <button
                        v-if="alternate && !showingOldTake"
                        class="co-btn co-small"
                        title="在同一时间点切换画质"
                        @click="showVersion(alternate)"
                      >
                        <PhArrowsClockwise />{{
                          alternate.pass === "draft" ? "对比初剪" : "对比正式版"
                        }}
                      </button>
                      <button
                        class="co-btn co-small"
                        v-if="canDownload"
                        @click="download"
                      >
                        <PhDownloadSimple />保存视频
                      </button>
                    </div>
                    <p v-if="!movieUrl" class="co-meta">
                      白模、参考图和字幕仅用于检查节奏，不占用 GPU。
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
                      <strong>{{ cutStatus }}</strong>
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
                          v-if="!working && remixSource"
                          class="co-btn co-small"
                          @click="showVersion(remixSource)"
                        >
                          返回原版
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
                        {{ colabOneDramaSpeaker(line, version?.plan.roles || p.roles) }}　{{ line.text }}
                      </p>
                    </div>
                    <div
                      v-else-if="showingOldTake && previousTake"
                      class="co-callout co-stack"
                    >
                      <h3>对比中 · 第 {{ p.index + 1 }} 镜</h3>
                      <b
                        >正在看第
                        {{ previousTake.plan.shots[p.index].take }} 条</b
                      >
                      <p>{{ previousTake.plan.shots[p.index].desc }}</p>
                      <p>
                        仅查看这条素材，当前第
                        {{ s.take }} 条的分镜和场记保持不变。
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
                          {{ colabOneDramaSpeaker(l, p.roles) }}　{{ l.text }}
                        </p>
                        <span class="co-meta"
                          >{{ s.frame }} ·
                          {{ colabOneDramaCameraFor(s)?.name || s.camera }} ·
                          {{ selectedImageCount }} 张参考图</span
                        >
                      </div>
                      <ColabOneDramaReview
                        v-if="reviewing"
                        :key="s.id"
                        :shot="s"
                        :shots="p.shots"
                        @checkpoint="checkpoint"
                        @seek="seek"
                        @pause="pauseReview"
                      />
                      <details
                        v-if="reviewing && retakeNotes"
                        :key="'fix-' + s.id"
                        class="co-notes co-take-fix"
                      >
                        <summary>查看下条的动作与接戏指令</summary>
                        <p lang="en">{{ retakeNotes }}</p>
                        <small class="co-hint"
                          >按勾选的问题调整。场记备注只留给剧组，不会送给模型。</small
                        >
                      </details>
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
                        <PhFilmSlate /><b>{{
                          labels[colabOneDramaVersionKey(v)]
                        }}</b
                        ><span
                          >{{ colabOneDramaMixLabel(v) }} ·
                          {{ matched(v) ? "当前分镜" : "恢复这版" }}</span
                        >
                      </button>
                    </div>
                  </div>
                </div>
                <div v-if="!canShoot" class="co-row co-between co-callout">
                  <p>{{ blocked }}</p>
                  <button
                    v-if="(needsUpgrade || needVoiceoverUpdate || needReadingsUpdate) && !share"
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
                <ColabOneDramaDraftApproval
                  v-if="reviewing && !singleReview && draft && !pendingCut && !finalCut"
                  v-show="!showingOldTake"
                  :key="JSON.stringify([p.id, draft.task])"
                  ref="draftApproval"
                  :source="artifactsOf(draft).clean?.id ?? outputOf(draft)?.id ?? ''"
                  :current="version?.task === draft.task && !showingOldTake"
                  :disabled="!!busy || working"
                  :shots="p.shots"
                  :reports="directorReports"
                  :media="reviewMedia"
                  :portraits="draftPortraits"
                  @draft="showVersion(draft)"
                  @jump="jumpToCut"
                >
                  <template #neighbors>
                    <ColabOneDramaNeighborReview
                      :source="neighborSource"
                      :index="p.index"
                      :shots="p.shots"
                      :issue="colabOneDramaNeighborIssue(p, p.index)"
                      :media="reviewMedia"
                      :disabled="!!busy || working || !!directorRun"
                      @pause="pauseReview"
                      @apply="pinNeighborFrames"
                    />
                  </template>
                </ColabOneDramaDraftApproval>
                <ColabOneDramaDeliveryPanel
                  v-if="
                    reviewing &&
                    !singleReview &&
                    draft &&
                    !showingOldTake &&
                    !pendingCut
                  "
                  :key="JSON.stringify([p.id, draft.task, state.runtime.id])"
                  ref="deliveryPanel"
                  :plan="p"
                  :delivery="delivery"
                  :supported="supportsHD"
                  :official-allowed="officialAllowed"
                  :share="share"
                  :complete="!!finalCut"
                  :disabled="!!busy || working"
                  @change="selectDelivery"
                  @upgrade="emit('upgrade')"
                  @submit="shoot('final', false, undefined, $event)"
                />
                <div
                  v-if="
                    !home &&
                    !['trial', 'audition', 'around'].includes(panel) &&
                    p.step === 2 &&
                    s &&
                    !singleReview
                  "
                  class="co-stack co-drama-timeline"
                >
                  <div class="co-row co-between">
                    <h3>镜头顺序</h3>
                  </div>
                  <div class="co-strip">
                    <button
                      v-for="(sh, i) in p.shots"
                      :key="sh.id"
                      type="button"
                      class="co-thumb"
                      :class="{ 'is-current': p.index === i }"
                      :aria-label="'第 ' + (i + 1) + ' 镜 ' + sh.title"
                      :aria-pressed="p.index === i"
                      @click="seek(i)"
                    >
                      <ColabOneDramaCastPreview
                        v-if="ensemble(sh)"
                        :plan="p"
                        :shot="sh"
                        :roles="p.roles"
                        :photos="photos"
                      />
                      <span class="co-img" v-else-if="previewPhoto(sh)"
                        ><img :src="previewPhoto(sh)" alt=""
                      /></span>
                      <span class="co-title-frame" v-else
                        ><span>{{
                          sh.kind === "card" ? sh.desc : sh.title
                        }}</span></span
                      >
                      <span class="co-idx">{{
                        String(i + 1).padStart(2, "0")
                      }}</span>
                      <span
                        v-if="sh.review"
                        class="co-review-flag"
                        :class="{ 'is-good': sh.review === 'retain' }"
                      >
                        {{ sh.review === "retain" ? "选用" : "待重拍" }}
                      </span>
                      <span
                        v-if="sh.kind !== 'card' && sh.title && (ensemble(sh) || previewPhoto(sh))"
                        class="co-thumb-title"
                      >
                        {{ sh.title }}
                      </span>
                      <span class="co-sec"
                        ><PhLock v-if="sh.locked" />{{ sh.seconds }}s</span
                      >
                    </button>
                  </div>
                </div>
                <div class="co-foot">
                  <span v-if="showingOldTake" class="co-hint"
                    >当前正在对比上一条。</span
                  >
                  <span
                    v-else-if="
                      reviewing &&
                      !singleReview &&
                      markedTakes.length &&
                      !pendingCut
                    "
                    class="co-hint co-retake-help"
                  >
                    重拍第
                    {{ markedTakes.map((i) => i + 1).join("、") }}
                    镜。已锁定的镜头不换条，同一设备有缓存时会复用未修改的镜头。
                  </span>
                  <label
                    v-else-if="
                      reviewing &&
                      !singleReview &&
                      draft &&
                      !finalCut &&
                      !pendingCut &&
                      audioGuideAvailable
                    "
                    class="co-row co-gap co-keep-audio"
                  >
                    <input type="checkbox" v-model="reuseAudio" />
                    <span
                      >沿用初剪原声<small class="co-hint">{{
                        reuseAudio
                          ? "在原设备上按已确认的声音拍摄，保留对白与环境声。"
                          : "重新生成声音，台词表现可能不同。"
                      }}</small></span
                    >
                  </label>
                  <span v-else class="co-hint"
                    >{{ autoRelease ? "已启用完成后自动释放算力。 " : ""
                    }}{{
                      finalCut && reviewing
                        ? "正式版已完成，可以在作品库查看。"
                        : reviewing && draft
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
                    {{
                      pendingCut.repackagedFrom
                        ? working
                          ? "重压硬字幕中"
                          : "查看字幕进度"
                        : pendingCut.remixedFrom
                          ? working
                            ? "混音中"
                            : "查看混音进度"
                          : working
                            ? "拍摄中"
                            : "查看拍摄进度"
                    }}
                  </button>
                  <button
                    v-else-if="showingOldTake"
                    class="co-btn co-primary"
                    @click="compareTake"
                  >
                    退出对比
                  </button>
                  <button
                    v-else-if="markedTakes.length && (draft || revisedDraft)"
                    class="co-btn co-primary"
                    :disabled="!canShoot || working"
                    @click="shoot('draft', 'marked')"
                  >
                    <PhArrowsClockwise />{{
                      revisedDraft
                        ? "重拍标记并更新初剪"
                        : "重拍标记的 " + markedTakes.length + " 镜"
                    }}
                  </button>
                  <button
                    v-else-if="result && version?.pass === 'final'"
                    class="co-btn co-primary"
                    @click="canDownload ? download() : go(1)"
                  >
                    {{ canDownload ? "保存正式版" : "返回分镜" }}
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
                    :disabled="!canShoot || !draftApproval?.ready || !deliveryPanel?.ready"
                    @click="deliveryPanel?.request()"
                  >
                    <PhCheck />确认初剪，制作正式版 ·
                    {{ delivery === "final" ? "768P" : "1080P" }}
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
            </div>
          </div>
          <!-- PRO MODE: Director's NLE 3-Pane Cockpit + Bottom Proportional Timeline -->
          <section
            v-else-if="s"
            class="co-nle-cockpit co-written"
            aria-label="专业导演台"
          >
            <div class="co-nle-main">
              <!-- Left Collapsible Scene & Shot Outline -->
              <aside
                class="co-nle-outline"
                :class="{ 'is-collapsed': proOutlineCollapsed }"
                aria-label="场次与镜表"
              >
                <header class="co-nle-outline-head">
                  <strong v-if="!proOutlineCollapsed">场次与镜表</strong>
                  <div class="co-row co-gap">
                    <button
                      v-if="!proOutlineCollapsed"
                      type="button"
                      class="co-btn co-tool"
                      aria-label="加一镜"
                      title="加一镜"
                      @click="insert('shot')"
                    >
                      <PhPlus />
                    </button>
                    <button
                      type="button"
                      class="co-btn co-tool"
                      :aria-label="proOutlineCollapsed ? '展开场次大纲' : '收起场次大纲'"
                      :title="proOutlineCollapsed ? '展开场次大纲' : '收起场次大纲'"
                      @click="proOutlineCollapsed = !proOutlineCollapsed"
                    >
                      <PhSidebarSimple />
                    </button>
                  </div>
                </header>
                <div v-if="proOutlineCollapsed" class="co-nle-outline-mini">
                  <button
                    v-for="(sh, i) in p.shots"
                    :key="sh.id"
                    type="button"
                    class="co-nle-mini-num"
                    :class="{
                      'is-current': p.index === i,
                      'is-retake': sh.review === 'retake',
                      'is-retain': sh.review === 'retain',
                    }"
                    :title="'第 ' + (i + 1) + ' 镜 · ' + sh.title"
                    @click="seek(i)"
                  >
                    {{ String(i + 1).padStart(2, "0") }}
                  </button>
                </div>
                <div v-else class="co-nle-outline-list">
                  <div
                    v-for="(group, groupIdx) in proScenes"
                    :key="group.items[0]?.shot.id ?? groupIdx"
                    class="co-nle-scene-group"
                  >
                    <div class="co-nle-scene-name" :title="group.name">
                      {{ group.name }}
                    </div>
                    <button
                      v-for="item in group.items"
                      :key="item.shot.id"
                      type="button"
                      class="co-nle-shot-row"
                      :class="{ 'is-current': p.index === item.index }"
                      :aria-pressed="p.index === item.index"
                      @click="seek(item.index)"
                    >
                      <span class="co-nle-row-thumb">
                        <ColabOneDramaCastPreview
                          v-if="ensemble(item.shot)"
                          :plan="p"
                          :shot="item.shot"
                          :roles="p.roles"
                          :photos="photos"
                        />
                        <img
                          v-else-if="previewPhoto(item.shot)"
                          :src="previewPhoto(item.shot)"
                          alt=""
                        />
                        <span v-else class="co-nle-row-fallback">{{
                          item.shot.kind === "card" ? "字幕" : item.index + 1
                        }}</span>
                      </span>
                      <span class="co-nle-row-info">
                        <strong
                          >{{ String(item.index + 1).padStart(2, "0") }}
                          {{ item.shot.title }}</strong
                        >
                        <small>
                          {{ item.shot.seconds }}s
                          <template v-if="item.shot.lines.length">
                            · {{ item.shot.lines.length }}词</template
                          >
                          <span
                            v-if="item.shot.review === 'retake'"
                            class="is-retake"
                          >
                            · 待重拍</span
                          >
                          <span
                            v-else-if="item.shot.review === 'retain'"
                            class="is-retain"
                          >
                            · 选用</span
                          >
                        </small>
                      </span>
                    </button>
                  </div>
                </div>
              </aside>

              <!-- Center Stage: Monitor Deck + Focused Story & Dialogue -->
              <div class="co-nle-center">
                <div class="co-nle-monitor-deck">
                  <div class="co-row co-between co-nle-monitor-bar">
                    <div class="co-nle-monitor-modes" role="group" aria-label="监视器预览模式">
                      <button
                        type="button"
                        class="co-seg-opt"
                        :class="{ 'is-active': proMonitorMode === 'frame' }"
                        @click="proMonitorMode = 'frame'"
                      >
                        参考画面
                      </button>
                      <button
                        v-if="s.kind !== 'card'"
                        type="button"
                        class="co-seg-opt"
                        :class="{ 'is-active': proMonitorMode === 'previs' }"
                        @click="proMonitorMode = 'previs'"
                      >
                        白模预演
                      </button>
                      <button
                        v-if="s.kind !== 'card'"
                        type="button"
                        class="co-seg-opt"
                        :class="{ 'is-active': proMonitorMode === 'anchors' }"
                        @click="proMonitorMode = 'anchors'"
                      >
                        首尾帧对照
                      </button>
                    </div>
                    <div class="co-row co-gap">
                      <span class="co-meta"
                        >{{
                          s.kind === "card"
                            ? "淡入淡出"
                            : s.frame +
                              " · " +
                              (colabOneDramaCameraFor(s)?.name || s.camera)
                        }}
                        · {{ s.seconds }}s</span
                      >
                      <button
                        type="button"
                        class="co-btn co-small"
                        :class="{ 'is-chosen': camerasOpen }"
                        :aria-expanded="camerasOpen"
                        @click="camerasOpen = !camerasOpen"
                      >
                        <PhVideoCamera />摄影设计
                      </button>
                      <button
                        type="button"
                        class="co-btn co-small"
                        @click="rehearse('trial')"
                      >
                        <PhPlay />试演
                      </button>
                      <button
                        type="button"
                        class="co-btn co-small co-quiet"
                        @click="rehearse('around')"
                      >
                        连看前后
                      </button>
                    </div>
                  </div>
                  <div class="co-nle-monitor-stage">
                    <div
                      v-if="proMonitorMode === 'previs' && s.kind !== 'card'"
                      class="co-nle-previs-stage"
                    >
                      <video
                        v-if="s.motion && photos[s.motion.key]"
                        :key="s.motion.key"
                        :src="photos[s.motion.key]"
                        playsinline
                        muted
                        controls
                        preload="auto"
                      />
                      <div v-else class="co-nle-stage-empty">
                        <p>当前镜头尚未生成或导入白模预演。</p>
                        <button
                          type="button"
                          class="co-btn co-small co-primary"
                          @click="proInspectorTab = 'motion'"
                        >
                          前往右侧「参考/白模」配置
                        </button>
                      </div>
                    </div>
                    <div
                      v-else-if="proMonitorMode === 'anchors' && s.kind !== 'card'"
                      class="co-nle-anchors-stage"
                    >
                      <div class="co-nle-anchor-box">
                        <span class="co-film-tag">首帧</span>
                        <img
                          v-if="s.firstFrame && photos[s.firstFrame]"
                          :src="photos[s.firstFrame]"
                          alt="首帧"
                        />
                        <span v-else class="co-hint">未指定首帧</span>
                      </div>
                      <div class="co-nle-anchor-box">
                        <span class="co-film-tag">尾帧</span>
                        <img
                          v-if="s.lastFrame && photos[s.lastFrame]"
                          :src="photos[s.lastFrame]"
                          alt="尾帧"
                        />
                        <span v-else class="co-hint">未指定尾帧</span>
                      </div>
                    </div>
                    <button
                      v-else
                      type="button"
                      class="co-still co-nle-still"
                      :class="{ 'is-anchored': s.firstFrame || s.lastFrame || s.continueFrom }"
                      aria-label="试演这一镜"
                      @click="rehearse('trial')"
                    >
                      <span class="co-title-frame" v-if="s.kind === 'card'"
                        ><span>{{ colabOneDramaSubtitleText(s.desc) }}</span></span
                      >
                      <ColabOneDramaCastPreview
                        v-else-if="ensemble(s)"
                        :plan="p"
                        :shot="s"
                        :roles="p.roles"
                        :photos="photos"
                      />
                      <span class="co-img" v-else-if="previewPhoto(s)"
                        ><img :src="previewPhoto(s)" alt=""
                      /></span>
                      <span v-else class="co-title-frame"
                        ><span>{{ s.title }}</span></span
                      >
                      <span class="co-film-tag"
                        >镜 {{ p.index + 1 }}　条 {{ s.take }}</span
                      >
                      <span class="co-bigplay"
                        ><PhPlay weight="fill" :size="20"
                      /></span>
                      <span class="co-staticline">{{ colabOneDramaSubtitleText(s.lines[0]?.text) }}</span>
                    </button>
                  </div>
                  <ColabOneDramaCameras
                    v-if="camerasOpen"
                    :key="'pro-cam-' + s.id"
                    :shots="p.shots"
                    :index="p.index"
                    @apply="applyCameras"
                    @close="camerasOpen = false"
                  />
                </div>

                <div class="co-nle-script-pane">
                  <div
                    v-if="unconfirmed.length"
                    class="co-stage-pending co-nle-unconfirmed"
                    role="group"
                    aria-label="白模待确认"
                  >
                    <div class="co-stage-pending-head">
                      <div class="co-row">
                        <strong>白模待确认</strong>
                        <span class="co-meta">{{ unconfirmed.length }} 镜</span>
                      </div>
                      <button
                        v-if="unconfirmed.length > 8"
                        type="button"
                        class="co-btn co-quiet co-small"
                        :aria-expanded="pendingStagesExpanded"
                        @click="pendingStagesExpanded = !pendingStagesExpanded"
                      >
                        {{ pendingStagesExpanded ? "收起单行" : "展开全部" }}
                      </button>
                    </div>
                    <div
                      class="co-stage-pending-list"
                      :class="{
                        'is-compact':
                          unconfirmed.length > 8 && !pendingStagesExpanded,
                      }"
                      @wheel="
                        unconfirmed.length > 8 && !pendingStagesExpanded
                          ? onHorizontalWheel($event)
                          : undefined
                      "
                    >
                      <button
                        v-for="index in unconfirmed"
                        :key="index"
                        type="button"
                        class="co-btn co-small"
                        :disabled="!!busy"
                        @click="showStage(index)"
                      >
                        第 {{ index + 1 }} 镜
                      </button>
                    </div>
                  </div>
                  <div class="co-nle-script-card co-stack">
                    <div class="co-row co-between">
                      <strong class="co-beat"
                        ><b>第 {{ p.index + 1 }} 镜</b>{{ s.title }}</strong
                      >
                      <div class="co-row co-gap">
                        <button
                          v-if="compactStory"
                          type="button"
                          class="co-btn co-small co-quiet"
                          @click="go(3)"
                        >
                          <PhFileText />全剧剧本
                        </button>
                        <button
                          type="button"
                          class="co-btn co-small co-quiet"
                          @click="
                            checkpoint();
                            s.locked = !s.locked;
                          "
                        >
                          <PhLock />{{ s.locked ? "解锁" : "锁定" }}
                        </button>
                      </div>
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
                      <label
                        v-if="s.kind !== 'card'"
                        class="co-field co-script-scene"
                        ><span>场景</span>
                        <input
                          v-model="s.scene"
                          @input="delete s.music"
                          maxlength="300"
                          aria-label="场次与地点"
                          placeholder="场次 · 内外景 · 地点 · 日夜"
                        />
                      </label>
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
                        @input="delete s.music"
                      />
                      <div
                        v-if="s.kind === 'shot' && p.roles.length"
                        class="co-row co-gap co-frame-cast"
                      >
                        <span class="co-meta">出场</span>
                        <button
                          v-for="a in p.roles"
                          :key="a.id"
                          type="button"
                          class="co-btn co-small"
                          :class="{
                            'is-chosen':
                              !s.excludeCast &&
                              colabOneDramaCast(s).includes(a.id),
                          }"
                          :disabled="
                            !s.excludeCast &&
                            s.lines.some((l) => colabOneDramaIsDialogue(l) && l.who === a.id)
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
                        <button
                          type="button"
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
                      </div>
                    </fieldset>
                    <ColabOneDramaLines
                      :plan="p"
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
                </div>
              </div>

              <!-- Right Docked 4-Tab Inspector -->
              <aside class="co-nle-inspector" aria-label="镜头检视器">
                <div class="co-nle-insp-tabs" role="tablist">
                  <button
                    type="button"
                    role="tab"
                    class="co-seg-opt"
                    :class="{ 'is-active': proInspectorTab === 'basic' }"
                    :aria-selected="proInspectorTab === 'basic'"
                    @click="proInspectorTab = 'basic'"
                  >
                    基础
                  </button>
                  <button
                    type="button"
                    role="tab"
                    class="co-seg-opt"
                    :class="{ 'is-active': proInspectorTab === 'camera' }"
                    :aria-selected="proInspectorTab === 'camera'"
                    @click="proInspectorTab = 'camera'"
                  >
                    摄影
                  </button>
                  <button
                    type="button"
                    role="tab"
                    class="co-seg-opt"
                    :class="{ 'is-active': proInspectorTab === 'motion' }"
                    :aria-selected="proInspectorTab === 'motion'"
                    @click="proInspectorTab = 'motion'"
                  >
                    参考/白模
                  </button>
                  <button
                    v-if="allowExternal"
                    type="button"
                    role="tab"
                    class="co-seg-opt"
                    :class="{ 'is-active': proInspectorTab === 'ai' }"
                    :aria-selected="proInspectorTab === 'ai'"
                    @click="proInspectorTab = 'ai'"
                  >
                    AI 副导
                  </button>
                </div>
                <div class="co-nle-insp-body">
                  <fieldset
                    v-if="proInspectorTab === 'basic'"
                    class="co-stack"
                    :disabled="s.locked"
                  >
                    <label class="co-field"
                      ><span>镜头名</span
                      ><input
                        v-model="s.title"
                        @input="delete s.music"
                        maxlength="60"
                    /></label>
                    <div v-if="s.kind !== 'card'" class="co-field">
                      <span>时长</span>
                      <ASelect
                        :disabled="s.locked"
                        aria-label="镜头时长"
                        v-model:value="s.seconds"
                        :options="durations"
                      />
                    </div>
                    <ColabOneDramaBeats
                      v-if="s.kind !== 'card'"
                      :key="'pro-beats-' + s.id"
                      :shot="s"
                      :roles="p.roles"
                      @checkpoint="checkpoint"
                    />
                    <div v-if="s.kind !== 'card'" class="co-stack">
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
                          @input="delete s.music"
                          maxlength="500"
                          placeholder="雨声、列车驶过的声音"
                      /></label>
                    </div>
                  </fieldset>
                  <fieldset
                    v-else-if="proInspectorTab === 'camera'"
                    class="co-stack"
                    :disabled="s.locked"
                  >
                    <template v-if="s.kind !== 'card'">
                      <ColabOneDramaSetup
                        :plan="p"
                        :key="'pro-setup-' + s.id"
                        :shot="s"
                        :previous="p.shots[p.index - 1]"
                        @checkpoint="checkpoint"
                      />
                      <div class="co-stack co-instruction">
                        <div class="co-row co-between">
                          <strong>H3 拍摄指令</strong>
                          <button
                            type="button"
                            class="co-btn co-ai co-small"
                            v-if="textProvider || allowExternal"
                            @click="prepareDirections(s)"
                          >
                            <PhSparkle />{{
                              !textProvider
                                ? "设置文字服务"
                                : colabOneDramaDirection(s, p)
                                  ? "细化指令"
                                  : "编写指令"
                            }}
                          </button>
                        </div>
                        <button
                          type="button"
                          class="co-btn co-small"
                          :class="{ 'is-chosen': autoCraft }"
                          :aria-pressed="autoCraft"
                          :disabled="s.locked"
                          @click="toggleCraft"
                        >
                          自动补充摄影指导
                        </button>
                        <details
                          v-if="colabOneDramaDirection(s, p) && s.direction"
                        >
                          <summary>查看英文画面与声音说明</summary>
                          <p>{{ s.direction.action }}</p>
                          <p v-if="actionNotes">{{ actionNotes }}</p>
                          <p>{{ s.direction.ambience }}</p>
                        </details>
                      </div>
                    </template>
                    <p v-else class="co-hint">时间字幕无需摄影机设置。</p>
                  </fieldset>
                  <div
                    v-else-if="proInspectorTab === 'motion'"
                    class="co-stack co-shot-right"
                  >
                    <template v-if="s.kind !== 'card'">
                      <div class="co-row co-between">
                        <strong>参考图（{{ selectedImageCount }} / 9）</strong>
                        <div class="co-row co-gap">
                          <input
                            ref="shotInput"
                            type="file"
                            hidden
                            accept="image/png,image/jpeg,image/webp"
                            @change="readPhotos(shotInput?.files || null, true)"
                          />
                          <button
                            type="button"
                            :disabled="s.locked"
                            class="co-btn co-small"
                            @click="p.boards && !s.image ? reviewBoards(s.id) : shotInput?.click()"
                          >
                            <PhImage v-if="p.boards && !s.image" /><PhUploadSimple v-else />{{ s.image ? "换构图" : p.boards ? "分镜构图" : "传构图" }}
                          </button>
                          <button
                            v-if="s.image"
                            type="button"
                            :disabled="s.locked"
                            class="co-btn co-tool"
                            aria-label="移除构图"
                            title="移除构图"
                            @click="
                              checkpoint();
                              s.image = '';
                              delete s.direction;
                            "
                          >
                            <PhX />
                          </button>
                          <button
                            type="button"
                            class="co-btn co-small co-ai"
                            @click="openViews()"
                          >
                            <PhImage />挑图
                          </button>
                        </div>
                      </div>
                      <div v-if="refs.length || shotBoard" class="co-refs">
                        <div v-if="shotBoard">
                          <span class="co-img"
                            ><img :src="photos[shotBoard]" alt="" /></span
                          ><b>{{ s.image ? "手传构图" : "已审构图" }}</b>
                        </div>
                        <div v-for="r in refs" :key="r.photo">
                          <span class="co-img"
                            ><img :src="photos[r.photo]" :alt="r.name" /></span
                          ><b>{{ r.name }}</b>
                        </div>
                      </div>
                      <button
                        v-if="riskPhoto && !s.locked"
                        type="button"
                        class="co-btn co-small co-review-ref-alert"
                        @click="openViews(riskPhoto.role.id, p.index, riskPhoto.photo)"
                      >
                        <PhImage />检查{{ riskPhoto.role.name }}的参考照，避免重复原图动作
                      </button>
                      <fieldset class="co-stack" :disabled="s.locked">
                        <ColabOneDramaFrames
                          :shot="s"
                          :photos="photos"
                          :previous="p.shots[p.index - 1]?.lastFrame"
                          :continuation-issue="p.index || s.continueFrom ? colabOneDramaContinuationIssue(p, p.index) : undefined"
                          @continuation="setContinuation"
                          :allow-external="allowExternal"
                          :provider="
                            textProvider ? names[textProvider] : undefined
                          "
                          @upload="loadFrames"
                          @update="setFrames"
                          @infer="inferFrames()"
                          @settings="open('settings')"
                        />
                        <ColabOneDramaMotion
                          :key="'pro-motion-' + s.id"
                          :shot="s"
                          :plan="p"
                          :photos="photos"
                          :outdated="motionOutdated"
                          :native="nativeStage && !pendingCut"
                          :ai="!!textProvider"
                          @stage="stageCurrent($event, p.index)"
                          @inspect="showStage"
                          @attach="attachMotion"
                          @checkpoint="checkpoint"
                        />
                      </fieldset>
                    </template>
                    <p v-else class="co-hint">时间字幕无需参考图或白模。</p>
                  </div>
                  <ColabOneDramaDirector
                    v-else-if="proInspectorTab === 'ai' && allowExternal"
                    :key="p.id + '-docked'"
                    presentation="docked"
                    :open="true"
                    :active="!!directorRun"
                    :provider="textProvider ? names[textProvider] : ''"
                    :messages="p.director?.messages || []"
                    :reports="directorReports"
                    :busy="busy"
                    :can-shoot="canShoot"
                    :score-outdated="scoreOutdated"
                    :can-review="!!draft"
                    :has-shots="!!count || !!p.story.trim()"
                    :has-cast="!!p.roles.length"
                    :previs="nativeStage && !!count && !pendingCut"
                    @stage="stageCurrent('auto')"
                    @toggle="proInspectorTab = 'basic'"
                    @score="setScore"
                    @settings="open('settings')"
                    @run="runDirector"
                    @stop="directorRun?.abort()"
                    @seek="directorSeek"
                  />
                </div>
              </aside>
            </div>

            <!-- Bottom Fixed Proportional Timeline + Integrated Music Mood Ribbon -->
            <footer class="co-nle-timeline">
              <div class="co-row co-between co-nle-timeline-head">
                <div class="co-row co-gap">
                  <strong>时间轴 · {{ clock(total) }}</strong>
                  <span class="co-meta"
                    >{{ count }} 镜 · {{ lineCountLabel }} ·
                    {{ saveState }}</span
                  >
                </div>
                <div class="co-row co-gap">
                  <button
                    type="button"
                    class="co-btn co-tool"
                    :disabled="!p.index || s.locked"
                    aria-label="前移一镜"
                    title="向左前移一镜"
                    @click="move(-1)"
                  >
                    <PhCaretLeft />
                  </button>
                  <button
                    type="button"
                    class="co-btn co-tool"
                    :disabled="p.index === count - 1 || s.locked"
                    aria-label="后移一镜"
                    title="向右后移一镜"
                    @click="move(1)"
                  >
                    <PhCaretRight />
                  </button>
                  <span class="co-tool-sep" aria-hidden="true" />
                  <button
                    type="button"
                    class="co-btn co-tool"
                    aria-label="复制本镜"
                    title="复制本镜"
                    @click="duplicate"
                  >
                    <PhCopy />
                  </button>
                  <button
                    type="button"
                    class="co-btn co-tool co-tool-danger"
                    aria-label="删除本镜"
                    title="删除本镜"
                    :disabled="s.locked"
                    @click="remove"
                  >
                    <PhTrash />
                  </button>
                  <span class="co-tool-sep" aria-hidden="true" />
                  <button
                    type="button"
                    class="co-btn co-small"
                    @click="insert('shot')"
                  >
                    <PhPlus />加一镜
                  </button>
                </div>
              </div>
              <div
                ref="nleClips"
                class="co-nle-clips"
                @wheel="onHorizontalWheel"
              >
                <button
                  v-for="(sh, i) in p.shots"
                  :key="sh.id"
                  type="button"
                  class="co-nle-clip"
                  :class="{
                    'is-current': p.index === i,
                    'is-retain': sh.review === 'retain',
                    'is-retake': sh.review === 'retake',
                  }"
                  :style="{ flex: sh.seconds + ' 1 0' }"
                  :aria-label="'第 ' + (i + 1) + ' 镜 ' + sh.title"
                  :aria-pressed="p.index === i"
                  @click="seek(i)"
                >
                  <span class="co-nle-clip-top">
                    <strong
                      >{{ String(i + 1).padStart(2, "0") }}
                      {{ sh.title }}</strong
                    >
                    <span><PhLock v-if="sh.locked" />{{ sh.seconds }}s</span>
                  </span>
                  <span class="co-nle-clip-sub">{{
                    sh.kind === "card" ? "字幕卡" : sh.frame
                  }}</span>
                </button>
              </div>
              <ColabOneDramaScore
                variant="ribbon"
                :plan="p"
                :disabled="!!busy || !!pendingCut"
                :outdated="scoreOutdated"
                :upgrade="!share && !needsUpgrade"
                @upgrade="emit('upgrade')"
                @change="setScore"
                @seek="seek"
              />
            </footer>
          </section>
          </div>
          <div
            v-if="isOverlayPanel"
            class="co-subdrawer-backdrop"
            @pointerdown="onSubdrawerPointerdown"
            @click="onSubdrawerClick"
          >
            <aside
              class="co-subdrawer-pane"
              :class="['is-panel-' + panel, { 'is-wide': ['library', 'refs', 'actor'].includes(panel) }]"
              :inert="!!busy || undefined"
              role="region"
              :aria-label="activePanelTitle"
            >
              <header class="co-subdrawer-head">
                <div class="co-row co-gap">
                  <button
                    type="button"
                    class="co-btn co-quiet co-small"
                    @click="
                      panel === 'library' && libraryDetails
                        ? library()
                        : leavePanel()
                    "
                  >
                    <PhCaretLeft />
                    <template v-if="panel === 'library' && libraryDetails"
                      >全部角色</template
                    >
                    <template v-else-if="backToLibrary">返回角色库</template>
                    <template v-else>{{
                      home ? "返回工程列表" : "返回创作"
                    }}</template>
                  </button>
                  <h2>{{ activePanelTitle }}</h2>
                </div>
                <div class="co-row co-gap">
                  <button
                    v-if="panel === 'library' && !galleryId && !libraryDetails"
                    type="button"
                    class="co-btn co-small"
                    @click="editRole(undefined, true)"
                  >
                    <PhPlus />添加角色
                  </button>
                  <button
                    v-else-if="panel === 'library' && galleryId"
                    type="button"
                    class="co-btn co-small"
                    @click="library"
                  >
                    <PhUsers />全部角色
                  </button>
                  <button
                    type="button"
                    class="co-btn co-tool"
                    aria-label="关闭抽屉"
                    title="关闭"
                    @click="leavePanel()"
                  >
                    <PhX />
                  </button>
                </div>
              </header>
              <div class="co-subdrawer-body">
              <section
                v-if="panel === 'projects'"
                class="co-stack co-centerform"
              >
                <div class="co-row co-gap">
                  <button class="co-btn" @click="projectInput?.click()">
                    <PhFolderOpen />打开工程
                  </button>
                  <button
                    v-if="!share || canDownload"
                    class="co-btn"
                    @click="exportProject"
                  >
                    <PhDownloadSimple />导出工程
                  </button>
                </div>
                <p class="co-hint">
                  工程包含当前分镜、台词和参考照片。成片单独下载，在原作品库中可重新关联。
                </p>
                <div class="co-row co-gap">
                  <button type="button" class="co-btn co-small" @click="nextEpisode">
                    <PhPlus />沿用本集开新一集
                  </button>
                  <button type="button" class="co-btn co-small" @click="reviewBoards()">
                    <PhImage />场景与分镜图
                  </button>
                </div>
                <p class="co-hint">新一集沿用角色、定妆照、场景母版和画风。之后的修改只影响新一集。</p>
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
                <div class="co-foot">
                  <button
                    class="co-btn co-quiet co-project-delete"
                    aria-haspopup="dialog"
                    @click="askDeleteProject(p.id)"
                  >
                    <PhTrash />删除工程
                  </button>
                </div>
              </section>
              <section
                v-else-if="panel === 'settings'"
                class="co-centerform co-stack"
              >
                <div class="co-callout co-stack">
                  <div class="co-row co-between">
                    <div>
                      <h3>片场界面模式</h3>
                      <p>记住你的偏好，下次进入自动沿用；按 Alt + M 可随时互切。</p>
                    </div>
                    <div
                      class="co-drama-mode-switch"
                      role="radiogroup"
                      aria-label="默认片场界面模式"
                    >
                      <button
                        type="button"
                        role="radio"
                        class="co-mode-opt"
                        :class="{ 'is-active': preferredLayout === 'standard' }"
                        :aria-checked="preferredLayout === 'standard'"
                        @click="setLayoutMode('standard')"
                      >
                        <PhListChecks :size="14" aria-hidden="true" /><span>标准模式</span>
                      </button>
                      <button
                        type="button"
                        role="radio"
                        class="co-mode-opt"
                        :class="{ 'is-active': preferredLayout === 'pro' }"
                        :aria-checked="preferredLayout === 'pro'"
                        @click="setLayoutMode('pro')"
                      >
                        <PhColumns :size="14" aria-hidden="true" /><span>专业导演台</span>
                      </button>
                    </div>
                  </div>
                  <p class="co-hint">
                    标准模式采用五步向导与舒展两栏布局；专业模式采用三栏监视器、常驻 AI 副导与比例时间轴（窗口小于 960px 时自动回退为标准布局）。
                  </p>
                </div>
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
                    首次粘贴或导入时，自动编排会将剧情和角色文字设定发给选中的文本服务。补全
                    H3
                    拍摄指令时只发送文字和参考图用途。生成定妆照时会向图像服务发送人设和前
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
                    每版分镜先拍 480P 初剪。核对动作、接戏和对白后再确认制作正式版。480P 初剪与 768P
                    正式版沿用分镜、台词、时长和参考图，重新生成动作。在支持原声引导的设备上，可以沿用同一台设备的初剪声音。首尾帧和多参考镜头按需下载对应权重，混用两种模式需要更多磁盘空间。
                  </p>
                  <p>
                    确认初剪后可选 1080P。Colab 超分会在当前 GPU 上提升 768P
                    原画清晰度，无额外 API 费用。<template
                      v-if="officialAllowed"
                      >也可选择 MiniMax 付费再生成，由官方生成 2K 画面后缩至
                      1080P，每次单独确认。</template
                    >
                  </p>
                  <p v-if="supportsViewHints">
                    每镜最多 9 张图。初剪按对白和演员人数使用 8、12 或 16
                    步。正式版多参考镜头使用 25 步，纯文本与关键帧镜头使用 20
                    步。参考图精度按显存和图片总面积自动调整。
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
              <section
                v-else-if="panel === 'costumes' && pendingCostumes"
                class="co-stack co-centerform"
              >
                <p v-if="pendingCostumes.libraryOnly">
                  只更新本机角色库，已选用该角色的工程保留原定妆。
                </p>
                <p v-else-if="pendingCostumes.fromLibrary">
                  选用角色库里的照片，只更新本剧的定妆。性格、分镜和台词保持原样。
                </p>
                <template v-else>
                  <p>
                    本剧已有同名角色。更换定妆后，性格、分镜和台词保持原样。
                  </p>
                  <label class="co-row co-gap"
                    ><input
                      type="checkbox"
                      v-model="pendingCostumes.updateLibrary"
                    />同时更新本机角色库的定妆</label
                  >
                </template>
                <article
                  v-for="item in pendingCostumes.changes"
                  :key="item.previous.id"
                  class="co-callout"
                >
                  <div class="co-row co-between">
                    <h3>{{ item.next.name }}</h3>
                    <label
                      v-if="
                        pendingCostumes.changes.length > 1 ||
                        pendingCostumes.additions.length
                      "
                      class="co-row co-gap"
                      ><input
                        type="checkbox"
                        :aria-label="'更新' + item.next.name + '的定妆'"
                        v-model="item.selected"
                      />更新定妆</label
                    >
                  </div>
                  <div class="co-costume-pair">
                    <div
                      v-for="(role, j) in [item.previous, item.next]"
                      :key="j"
                    >
                      <div class="co-img">
                        <img
                          v-if="role.photos.length"
                          :src="
                            pendingCostumes.images[role.photos[0]] ||
                            photos[role.photos[0]]
                          "
                          :alt="role.name + (j ? '新定妆' : '当前定妆')"
                        />
                        <span v-else class="co-blank">暂无照片</span>
                      </div>
                      <strong>{{ j ? "新定妆" : "当前定妆" }}</strong>
                      · {{ role.photos.length }} 张
                    </div>
                  </div>
                  <template
                    v-if="
                      item.selected && item.previous.intro !== item.next.intro
                    "
                  >
                    <label class="co-row co-gap">
                      <input type="checkbox" v-model="item.updateIntro" />
                      同时使用新的人物小传与妆造说明
                    </label>
                    <p>
                      {{
                        item.updateIntro
                          ? item.next.intro
                          : item.previous.intro || "暂无说明"
                      }}
                    </p>
                  </template>
                </article>
                <p v-if="pendingCostumes.additions.length">
                  同时加入
                  {{ pendingCostumes.additions.map((r) => r.name).join("、") }}
                </p>
                <div class="co-row co-end">
                  <button class="co-btn" @click="leavePanel">取消导入</button>
                  <button
                    class="co-btn co-primary"
                    :disabled="
                      !pendingCostumes.additions.length &&
                      !pendingCostumes.changes.some((c) => c.selected)
                    "
                    @click="applyCostumes(pendingCostumes)"
                  >
                    {{
                      pendingCostumes.changes.some((c) => c.selected)
                        ? "使用新定妆"
                        : "只加入新角色"
                    }}
                  </button>
                </div>
              </section>
              <section v-else-if="panel === 'library'" class="co-stack">
                <ColabOneDramaLibrary
                  v-if="!galleryId && !libraryDetails"
                  :entries="libraryEntries"
                  :photos="photos"
                  :cast="home ? undefined : p.roles"
                  :desktop="catalog.desktop"
                  :linked="catalog.linked.value"
                  :loading="catalog.loading.value"
                  :hidden-count="catalog.hiddenCount.value"
                  :warning="
                    [catalog.warning.value, catalog.animeWarning.value]
                      .filter(Boolean)
                      .join(' ')
                  "
                  @refresh="catalog.refresh"
                  @link="catalog.scan('pick')"
                  @unlink="catalog.scan('unlink')"
                  @folders="folderInput?.click()"
                  @restore-hidden="restoreHiddenLibraryRoles"
                  @choose="useLibraryRole"
                  @remove="removeRole($event, true)"
                  @delete-role="askDeleteLibraryRole"
                />
                <ColabOneDramaGallery
                  v-else
                  :roles="galleryRoles"
                  :photos="photos"
                  :initial="galleryId"
                  v-slot="{ role: r, index, photo: picture }"
                >
                  <p v-if="r.personality">{{ r.personality }}</p>
                  <div class="co-row co-gap">
                    <button
                      v-if="home"
                      class="co-btn co-small co-primary"
                      @click="useLibraryRole(r, 'create')"
                    >
                      <PhPlus />用此角色新建工程
                    </button>
                    <template v-else-if="currentActor(r)">
                      <button
                        v-if="
                          s &&
                          [1, 2, 4].includes(p.step) &&
                          s.kind === 'shot' &&
                          !s.excludeCast &&
                          !s.locked &&
                          currentActor(r)!.photos.includes(picture || '')
                        "
                        class="co-btn co-small co-primary"
                        @click="addToShot(currentActor(r)!, picture)"
                      >
                        {{
                          castVisible.includes(currentActor(r)!)
                            ? "本镜选图"
                            : "加入本镜"
                        }}
                      </button>
                      <button
                        class="co-btn co-small"
                        @click="
                          editRole(currentActor(r));
                          selectedPic = Math.max(
                            0,
                            actor.photos.indexOf(picture || ''),
                          );
                        "
                      >
                        编辑本剧角色
                      </button>
                      <button
                        v-if="
                          libraryDetails &&
                          r.photos.length &&
                          r.photos.some(
                            (k) => !currentActor(r)!.photos.includes(k),
                          )
                        "
                        class="co-btn co-small"
                        @click="addRole(r)"
                      >
                        更新本剧定妆
                      </button>
                      <button
                        class="co-btn co-small co-quiet"
                        @click="removeRole(currentActor(r)!.id)"
                      >
                        移出本剧
                      </button>
                    </template>
                    <button
                      v-else
                      class="co-btn co-small co-primary"
                      @click="addRole(r)"
                    >
                      <PhPlus />加入本剧
                    </button>
                    <button
                      v-if="!home"
                      class="co-btn co-small"
                      @click="
                        audition(r);
                        selectedPic = index;
                      "
                    >
                      <PhPlay />用这张试镜
                    </button>
                    <button
                      v-if="selectedLibraryEntry"
                      type="button"
                      class="co-btn co-small co-quiet co-role-delete"
                      aria-haspopup="dialog"
                      @click="askDeleteLibraryRole(selectedLibraryEntry)"
                    >
                      <PhTrash />从角色库删除
                    </button>
                  </div>
                  <p v-if="r.intro" class="co-hint">{{ r.intro }}</p>
                </ColabOneDramaGallery>
                <div class="co-foot co-end">
                  <button class="co-btn co-primary" @click="open('')">
                    {{ home ? "返回我的工程" : "完成选择" }}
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
                  <span class="co-hint">{{
                    actorInLibrary
                      ? "保存到本机角色库，已有工程保持原样。"
                      : p.roles.some((r) => r.id === actor.id)
                        ? "只修改本剧的人设和妆造。"
                        : "保存后可以在其他工程复用。"
                  }}</span>
                  <div class="co-row co-gap">
                    <button
                      v-if="editingLibraryEntry"
                      type="button"
                      class="co-btn co-quiet co-role-delete"
                      aria-haspopup="dialog"
                      @click="askDeleteLibraryRole(editingLibraryEntry)"
                    >
                      <PhTrash />删除角色
                    </button>
                    <button class="co-btn co-primary" @click="saveActor">
                      <PhCheck />{{
                        actorInLibrary
                          ? "保存到角色库"
                          : p.roles.some((r) => r.id === actor.id)
                            ? "保存本剧角色"
                            : "保存并加入本剧"
                      }}
                    </button>
                  </div>
                </div>
              </section>
              <section v-else-if="panel === 'refs' && s" class="co-stack">
                <h3>
                  第 {{ p.index + 1 }} 镜 · 实际使用 {{ selectedImageCount }} /
                  9 张
                </h3>
                <p>
                  按送入 H3
                  的顺序排列。每位出场角色先留一张，再按景别、角度和动作补充。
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
                  <div v-if="shotBoard">
                    <span class="co-img"
                      ><img :src="photos[shotBoard]" alt="" /></span
                    ><b>{{ s.image ? "手传构图" : "已审构图" }}</b>
                  </div>
                  <div
                    v-for="r in refs"
                    :key="r.photo"
                    :title="
                      p.roles.find((a) => a.name === r.name)?.photoLabels?.[
                        r.photo
                      ]
                    "
                  >
                    <span class="co-img"
                      ><img :src="photos[r.photo]" :alt="r.name" /></span
                    ><b>{{ r.name }}</b>
                  </div>
                </div>
                <ColabOneDramaStills
                  :plan="p"
                  :photos="photos"
                  :disabled="!!busy || !!pendingCut"
                  @checkpoint="checkpoint"
                />
                <ColabOneDramaGallery
                  v-if="castVisible.length"
                  :plan="p"
                  :roles="castVisible"
                  :photos="photos"
                  :shot="s"
                  :initial="galleryId"
                  :initial-photo="galleryPhoto"
                  @checkpoint="checkpoint"
                  @error="fail"
                />
                <p v-else>
                  {{
                    s.excludeCast
                      ? "本镜已设置角色不出镜。"
                      : "本镜未选出场角色。可从角色库中选择，也可以只拍场景。"
                  }}
                </p>
                <div class="co-foot">
                  <button class="co-btn" @click="library">角色与妆造</button
                  ><button class="co-btn co-primary" @click="open('')">
                    完成
                  </button>
                </div>
              </section>
              </div>
            </aside>
          </div>
        </div>
        <ColabOneDramaBoards
          v-if="boardFocus !== undefined"
          :key="p.id"
          :project="p"
          :photos="photos"
          :initial="boardFocus"
          :register="register"
          :provider="imageProvider"
          :provider-name="imageProvider ? names[imageProvider] : ''"
          :external="allowExternal"
          :download="!share || canDownload"
          :readonly="!!busy || !!pendingCut"
          @checkpoint="checkpoint(); error = ''"
          @edit="editBoardShot"
          @close="boardFocus = undefined"
          @settings="boardFocus = undefined; open('settings')"
        />
        <dialog
          ref="deleteDialog"
          class="co-delete-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="co-delete-dialog-title"
          aria-describedby="co-delete-dialog-scope"
          @cancel.stop.prevent="cancelDelete"
          @pointerdown.stop="onDeleteDialogPointerdown"
          @click.stop="onDeleteDialogClick"
        >
          <div v-if="deleteTarget" class="co-stack">
            <template v-if="deleteTarget.kind === 'project'">
              <h3 id="co-delete-dialog-title">
                删除工程《{{
                  deleteTarget.project.title.trim() || "未命名短剧"
                }}》？
              </h3>
              <p id="co-delete-dialog-scope">
                本机的剧本、分镜和版本记录将一并删除，无法撤销。其他工程、角色库、作品库视频和已导出的文件都会保留。
              </p>
              <p
                v-if="deleteTarget.project.versions.some(inProgress)"
                class="co-delete-warning"
              >
                这个工程还有生成任务。删除后任务仍会继续，可在工作流队列中取消。
              </p>
            </template>
            <template v-else>
              <h3 id="co-delete-dialog-title">
                删除角色「{{ deleteTarget.entry.role.name }}」？
              </h3>
              <p id="co-delete-dialog-scope">
                <template v-if="deleteTarget.entry.origin === '定妆库'">
                  {{
                    deleteSource
                      ? "将从短剧片场角色库移除该角色，并永久删除磁盘上关联定妆库中该角色的整个文件夹与原图，无法撤销。已有工程中已选用的角色、分镜和成片都会保留。"
                      : "默认仅从短剧片场角色库移除该角色，不会删除磁盘上的定妆库原文件。已有工程中已选用的角色、分镜和成片都会保留。"
                  }}
                </template>
                <template v-else-if="deleteTarget.entry.origin === '漫剧工坊'">
                  {{
                    deleteSource
                      ? "将从短剧片场角色库移除该角色，并同时从漫剧工坊永久删除该角色资产，无法撤销。已有工程中已选用的角色、分镜和成片都会保留。"
                      : "默认仅从短剧片场角色库移除该角色，漫剧工坊中的原角色会保留。已有工程中已选用的角色、分镜和成片都会保留。"
                  }}
                </template>
                <template v-else-if="deleteTarget.entry.animeCastId">
                  {{
                    deleteSource
                      ? "将从短剧片场本机角色库删除该角色副本，并同时从漫剧工坊永久删除该角色资产，无法撤销。已有工程中已选用的角色、分镜和成片都会保留。"
                      : "将从短剧片场本机角色库删除该角色副本，漫剧工坊中的原角色会保留。已有工程中已选用的角色、分镜和成片都会保留。"
                  }}
                </template>
                <template v-else>
                  将从本机角色库删除该角色及本机定妆照，无法撤销。已有工程中已选用的角色、分镜和成片都会保留。
                </template>
              </p>
              <label
                v-if="
                  deleteTarget.entry.origin === '定妆库' &&
                  catalog.desktop &&
                  deleteTarget.entry.canDeleteSource
                "
                class="co-delete-option"
              >
                <input
                  type="checkbox"
                  v-model="deleteSource"
                  :disabled="deleting"
                />
                <span>同时永久删除磁盘上该角色的定妆库文件夹</span>
              </label>
              <p
                v-else-if="
                  deleteTarget.entry.origin === '定妆库' &&
                  catalog.desktop &&
                  !deleteTarget.entry.canDeleteSource
                "
                class="co-hint"
              >
                当前仅关联了单个角色根目录，只支持从角色库移除；如需删除磁盘文件请手动操作。
              </p>
              <label
                v-else-if="!share && deleteTarget.entry.animeCastId"
                class="co-delete-option"
              >
                <input
                  type="checkbox"
                  v-model="deleteSource"
                  :disabled="deleting"
                />
                <span>同时从漫剧工坊永久删除该角色</span>
              </label>
              <p
                v-if="deleteSource && deleteTarget.entry.origin === '定妆库'"
                class="co-delete-warning"
              >
                注意：将直接永久删除定妆库原文件夹及其中全部照片，无法恢复。
              </p>
              <p
                v-else-if="deleteSource && deleteTarget.entry.animeCastId"
                class="co-delete-warning"
              >
                注意：漫剧工坊中的该角色定妆照与音色配置将一并永久删除，无法恢复。
              </p>
            </template>
            <p v-if="deleteError" role="alert" class="co-delete-warning">
              {{ deleteError }}
            </p>
            <div class="co-row co-end">
              <button
                type="button"
                class="co-btn"
                autofocus
                :disabled="deleting"
                @click="cancelDelete"
              >
                取消
              </button>
              <button
                type="button"
                class="co-btn co-confirm-delete"
                :disabled="deleting"
                @click="confirmDelete"
              >
                {{ deleting ? "正在删除…" : "确认删除" }}
              </button>
            </div>
          </div>
        </dialog>
        <div role="status" v-if="notice" class="co-feedback">{{ notice }}</div>
        <footer
          v-if="
            !(
              isPro &&
              p.step === 1 &&
              count &&
              s &&
              !['trial', 'audition', 'around'].includes(panel)
            )
          "
          class="co-tail"
        >
          <span>{{ saveState }}</span><span>MiniMax H3-Base　/　Colab GPU</span>
        </footer>
      </div>
    </div>
    <ColabOneDramaIntermediateModal
      :open="Boolean(activeShelfIntermediateItem)"
      :series-name="activeShelfIntermediateItem?.seriesName || ''"
      :sub-groups="activeShelfIntermediateItem?.intermediateBuckets || []"
      :snapshot-projects="activeShelfIntermediateItem?.snapshotProjects || []"
      :allow-download="false"
      :allow-delete-output="false"
      :allow-delete-project="true"
      @close="closeShelfIntermediates"
      @play-output="playShelfIntermediateClip"
      @open-project="openProjectFromModal"
      @delete-project="askDeleteProject"
    />
    <ColabOneDramaReviewModal
      :open="shelfReviewOpen && shelfReviewEntries.length > 0"
      :entries="shelfReviewEntries"
      :active-entry-id="shelfReviewActiveId"
      :initial-output-id="shelfReviewInitialOutputId"
      :allow-download="canDownload"
      :show-download="canDownload"
      :downloading-output-ids="shelfReviewDownloadingIds"
      @close="closeShelfReview"
      @select-entry="(id) => (shelfReviewActiveId = id)"
      @edit-project="openProjectFromModal"
      @download-output="downloadReviewOutput"
    />
  </ADrawer>
</template>
