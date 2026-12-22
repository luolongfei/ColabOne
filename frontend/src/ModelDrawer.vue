<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import {
  Alert as AAlert,
  Badge as ABadge,
  Button as AButton,
  Checkbox as ACheckbox,
  Drawer as ADrawer,
  Empty as AEmpty,
  Input as AInput,
  Modal as AModal,
  Progress as AProgress,
  Select as ASelect,
  SelectOption as ASelectOption,
  Space as ASpace,
  TabPane as ATabPane,
  Tabs as ATabs,
  Tag as ATag,
} from "ant-design-vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import ColabOneSkeleton from "./ColabOneSkeleton.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import { resolveColabOneModelFamilyBrand } from "./colabOneBrandIcons";
import {
  PhCaretDown,
  PhCaretRight,
  PhCheck,
  PhCpu,
  PhCube,
  PhMagnifyingGlass,
  PhPlay,
  PhPushPin,
  PhPushPinSlash,
  PhShieldCheck,
  PhSlidersHorizontal,
  PhStop,
  PhTrash,
} from "@phosphor-icons/vue";
import HubBrowser from "./HubBrowser.vue";
import ModelVersionPicker from "./ModelVersionPicker.vue";
import RuntimeParamPresets from "./RuntimeParamPresets.vue";
import { colabOneCommand } from "./api";
import { formatCountdownClock } from "./billing";
import { attachColabOneRightDrawerSwipe } from "./colabOneDrawerSwipe";
import { registerColabOneOverlayBack } from "./colabOneMobileHistory";
import {
  computeColabOneModelDrawerWidth,
  type ColabOneToastKind,
} from "./colabOneToast";
import {
  describeModelRemoteStatus,
  filterCommonModels,
  repoRemoteSummary,
  type ModelLibraryTab,
} from "./modelLibrary";
import {
  buildColabOneGpuTargetOptions,
  estimateColabOneModelVramMib,
  evaluateColabOneModelDiskFit,
  evaluateColabOneTargetDiskFit,
  evaluateColabOneVramFit,
  formatColabOneGb,
  hasLiveRuntimeGpu,
  isColabOneAuxiliaryModel,
  resolveColabOneDefaultGpuTarget,
  resolveColabOneGpuTarget,
  type ColabOneFileDiskState,
  type ColabOneGpuTarget,
  type ColabOneGpuTargetId,
  type ColabOneHubCompanion,
  type ColabOneHubFile,
  type ColabOneTargetDiskFit,
  type ColabOneVramFit,
} from "./modelCompatibility";
import {
  canColabOneLoadModel,
  colabOneModelBlockingTask,
  type ColabOneEngineChoice,
  type ColabOneKvCacheChoice,
  type ColabOneSpeculativeChoice,
  type CommonRepo,
  type ModelSpec,
  type ColabOneSnapshot,
} from "./types";
import { recommendColabOneInferencePlan } from "./colabOneEngineAdvisor";
import { t, tb } from "./i18n";

const props = defineProps<{
  open: boolean;
  state: ColabOneSnapshot;
  busy?: boolean;
  loading?: boolean;
}>();

const DRAWER_SKELETON_ROWS = [
  { titleW: "46%", tagW: 56, subW: "68%" },
  { titleW: "54%", tagW: 64, subW: "60%" },
  { titleW: "40%", tagW: 52, subW: "52%" },
] as const;

const emit = defineEmits<{
  "update:open": [boolean];
  device: [];
  comfyui: [];
  sync: [];
  notify: [string, ColabOneToastKind?];
  error: [string];
  "model-status": [string];
}>();

const localBusy = ref(false);
const repoInstalling = ref(false);
const repoInstallingMode = ref<"load" | "download" | "save" | "">("");
let modelRequestId = 0;
const pendingModel = ref<{
  id: string;
  name: string;
  context_length: number;
  temperature: number;
  engine: ColabOneEngineChoice;
  speculative_mode: ColabOneSpeculativeChoice;
  kv_cache_mode: ColabOneKvCacheChoice;
  parallel_slots: number;
  taskId: string;
  accepted: boolean;
} | null>(null);
const modelFeedback = ref("");
const modelFeedbackType = ref<"info" | "success" | "warning" | "error">("info");
const isBusy = computed(() => localBusy.value || repoInstalling.value || !!props.busy || !!pendingModel.value);

const viewportWidth = ref(
  typeof window !== "undefined" ? window.innerWidth : 1280,
);
const drawerWidth = computed(() =>
  computeColabOneModelDrawerWidth(viewportWidth.value),
);

function onWindowResize() {
  viewportWidth.value = window.innerWidth;
}

const ready = computed(() => props.state.runtime.state === "ready");
const gpuStarting = computed(() => props.state.runtime.state === "starting");
const task = computed(() =>
  props.state.runtime.tasks?.find((t) => t.state === "running" || t.state === "queued"),
);
const blockingTask = computed(() => colabOneModelBlockingTask(props.state));
const modelTask = computed(() => props.state.runtime.tasks?.find(
  (task) => (task.state === "running" || task.state === "queued") &&
    (task.kind === "load" || task.kind === "download"),
));

function setModelFeedback(message: string, type: "info" | "success" | "warning" | "error" = "info") {
  modelFeedback.value = message;
  modelFeedbackType.value = type;
  emit("model-status", message);
}

function updateModelFeedback() {
  const pending = pendingModel.value;
  if (!pending?.accepted) return;
  const remote = props.state.runtime.tasks?.find((task) => task.id === pending.taskId);
  if (remote?.state === "failed" || remote?.state === "cancelled") {
    setModelFeedback(remote.error ? tb(remote.error) : t(remote.state === "cancelled" ? "models.switchCancelled" : "status.failed"), "error");
    pendingModel.value = null;
  } else if (remote?.state === "completed" || (
    !pending.taskId && props.state.runtime.loaded_model === pending.id &&
    props.state.runtime.active_options?.context_length === pending.context_length &&
    props.state.runtime.active_options?.temperature === pending.temperature &&
    (props.state.runtime.active_options?.engine || "auto") === pending.engine &&
    (props.state.runtime.active_options?.speculative_mode || "auto") === pending.speculative_mode &&
    (props.state.runtime.active_options?.kv_cache_mode || "auto") === pending.kv_cache_mode &&
    (!props.state.runtime.capabilities?.includes("llm_multi_concurrency") ||
      (props.state.runtime.active_options?.parallel_slots ?? 0) === pending.parallel_slots)
  )) {
    const actual = props.state.runtime.active_options;
    const adjusted = actual?.context_length && actual.context_length !== pending.context_length;
    const summary = t("models.paramContextTempSummary", {
      ctx: Math.round((actual?.context_length || pending.context_length) / 1024),
      temp: (actual?.temperature ?? pending.temperature).toFixed(1),
    });
    setModelFeedback(
      t(adjusted ? "models.switchAdjusted" : "models.switchComplete", { name: pending.name }) + " · " + summary,
      adjusted ? "warning" : "success",
    );
    pendingModel.value = null;
    emit("notify", modelFeedback.value);
  } else if (remote?.message) {
    setModelFeedback(tb(remote.message));
  }
}

watch(() => props.state.runtime, updateModelFeedback, { deep: true });

const search = ref("");
const modelTab = ref<ModelLibraryTab>("common");
const deleteTarget = ref<ModelSpec | null>(null);
const modelOptions = ref<
  Record<
    string,
    {
      context_length: number;
      temperature: number;
      engine: ColabOneEngineChoice;
      speculative_mode: ColabOneSpeculativeChoice;
      kv_cache_mode: ColabOneKvCacheChoice;
      parallel_slots: number;
    }
  >
>({});
const configModelId = ref("");
const hubTargetQuery = ref("");

// Shared GPU VRAM compatibility filter (syncs across "我的" and "社区")
const manualGpuTarget = ref<ColabOneGpuTargetId | null>(null);
const onlyRunnable = ref(false);

const gpuTargetOptions = computed(() =>
  buildColabOneGpuTargetOptions(props.state.runtime),
);

const selectedGpuId = computed<ColabOneGpuTargetId>(() => {
  if (manualGpuTarget.value) {
    if (
      manualGpuTarget.value === "CURRENT" &&
      !hasLiveRuntimeGpu(props.state.runtime)
    ) {
      return resolveColabOneDefaultGpuTarget(
        props.state.runtime,
        props.state.settings.gpu,
      );
    }
    return manualGpuTarget.value;
  }
  return resolveColabOneDefaultGpuTarget(
    props.state.runtime,
    props.state.settings.gpu,
  );
});

const targetGpu = computed(() =>
  resolveColabOneGpuTarget(
    selectedGpuId.value,
    props.state.runtime,
    props.state.settings.gpu,
  ),
);

const liveGpuTarget = computed(() =>
  hasLiveRuntimeGpu(props.state.runtime)
    ? resolveColabOneGpuTarget("CURRENT", props.state.runtime)
    : null,
);

function onGpuTargetChange(val: unknown) {
  const next = String(val || "") as ColabOneGpuTargetId;
  if (next) {
    manualGpuTarget.value = next;
    if (next === "ALL") onlyRunnable.value = false;
  }
}

// Inline version picker for saved repositories in "我的"
const expandedRepo = ref("");
const repoFiles = ref<ColabOneHubFile[]>([]);
const repoCompanions = ref<ColabOneHubCompanion[]>([]);
const repoRevision = ref("");
const repoModality = ref<"text" | "image" | "video">("text");
const repoComfyOnly = ref(false);
const repoSelectedFile = ref("");
const repoFilesLoading = ref(false);
const repoFilesError = ref("");
const repoInstallError = ref("");
const repoContextLength = ref(8192);
const repoTemperature = ref(0.7);
const repoEngine = ref<ColabOneEngineChoice>("auto");
const repoSpeculativeMode = ref<ColabOneSpeculativeChoice>("auto");
const repoKvCacheMode = ref<ColabOneKvCacheChoice>("auto");
const repoParallelSlots = ref(0);
let repoFileGen = 0;

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      const active = props.state.models.find((model) => isModelLoaded(model));
      if (active) {
        optsFor(active);
        configModelId.value = active.id;
      }
    } else {
      configModelId.value = "";
      hubTargetQuery.value = "";
      deleteTarget.value = null;
      manualGpuTarget.value = null;
      onlyRunnable.value = false;
      resetRepoPicker();
    }
  },
);

watch(
  () => props.state.runtime.id,
  () => {
    ++modelRequestId;
    modelOptions.value = {};
    configModelId.value = "";
    pendingModel.value = null;
    setModelFeedback("");
  },
);

watch(
  () => [
    props.state.runtime.loaded_model,
    props.state.runtime.active_options?.context_length,
    props.state.runtime.active_options?.temperature,
    props.state.runtime.active_options?.engine,
    props.state.runtime.active_options?.speculative_mode,
    props.state.runtime.active_options?.kv_cache_mode,
    props.state.runtime.active_options?.parallel_slots,
  ],
  ([loadedId]) => {
    if (
      typeof loadedId === "string" &&
      loadedId &&
      configModelId.value !== loadedId
    ) {
      delete modelOptions.value[loadedId];
    }
  },
);

function resetRepoPicker() {
  ++repoFileGen;
  expandedRepo.value = "";
  repoFiles.value = [];
  repoCompanions.value = [];
  repoRevision.value = "";
  repoModality.value = "text";
  repoComfyOnly.value = false;
  repoSelectedFile.value = "";
  repoFilesLoading.value = false;
  repoFilesError.value = "";
  repoInstallError.value = "";
  repoContextLength.value = 8192;
  repoTemperature.value = 0.7;
  repoEngine.value = "auto";
  repoSpeculativeMode.value = "auto";
  repoKvCacheMode.value = "auto";
  repoParallelSlots.value = 0;
}

const isModelLoaded = (model: ModelSpec) =>
  props.state.runtime.state !== "stopped" &&
  !!(model.loaded || props.state.runtime.loaded_model === model.id);

const activeVramModel = computed(() =>
  props.state.runtime.state === "stopped"
    ? undefined
    : props.state.models.find(
        (m) => m.loaded || m.id === props.state.runtime.loaded_model,
      ),
);

const activeContextK = computed(() =>
  Math.round(
    (props.state.runtime.active_options?.context_length ||
      activeVramModel.value?.context_length ||
      8192) / 1024,
  ),
);

const activeTemp = computed(() =>
  (
    props.state.runtime.active_options?.temperature ??
    activeVramModel.value?.temperature ??
    0.7
  ).toFixed(1),
);

const modelRunningTask = (model: ModelSpec) =>
  props.state.runtime.state === "stopped"
    ? undefined
    : props.state.runtime.tasks?.find(
        (t) => t.state === "running" && t.model_id === model.id,
      );

const myModels = computed(() =>
  filterCommonModels(props.state.models, "", props.state.runtime),
);
const myTotal = computed(
  () => myModels.value.length + (props.state.common_repos?.length || 0),
);

const filtered = computed(() =>
  filterCommonModels(props.state.models, search.value, props.state.runtime),
);

const filteredMyRepos = computed<CommonRepo[]>(() => {
  const q = search.value.trim().toLowerCase();
  return (props.state.common_repos || []).filter((bm) =>
    (bm.name + " " + bm.repo + " " + (bm.note || "")).toLowerCase().includes(q),
  );
});

const bytes = (n = 0) => {
  if (!Number.isFinite(n) || n < 0) return "0 MB";
  return n >= 1024 ** 3
    ? (n / 1024 ** 3).toFixed(1) + " GB"
    : (n / 1024 ** 2).toFixed(0) + " MB";
};

const duration = (seconds: number | null) => {
  if (seconds === null || !Number.isFinite(seconds)) {
    return t("common.calculating");
  }
  return formatCountdownClock(Math.ceil(Math.max(0, seconds)));
};

function downloadPct(progress: number | undefined | null): number {
  if (typeof progress !== "number" || !Number.isFinite(progress)) return 0;
  return Math.max(0, Math.min(100, Math.round(progress * 100)));
}

function downloadSpeedMib(speedBps: number | undefined | null): string {
  if (
    typeof speedBps !== "number" ||
    !Number.isFinite(speedBps) ||
    speedBps < 0
  ) {
    return "0.0";
  }
  return (speedBps / 1024 ** 2).toFixed(1);
}

function customRepoNote(note?: string): string {
  const trimmed = (note || "").trim();
  if (!trimmed || trimmed === "默认常用模型" || trimmed === "默认模型") {
    return "";
  }
  return tb(trimmed);
}

function conciseStatusBadge(model: ModelSpec): {
  label: string;
  color: "success" | "processing" | "warning" | "blue";
  dot?: boolean;
} | null {
  const status = describeModelRemoteStatus(model, props.state.runtime);
  if (status.state === "loaded") {
    return { label: t("models.badgeInUse"), color: "success", dot: true };
  }
  if (status.state === "loading") {
    return { label: t("models.badgeLoading"), color: "warning" };
  }
  if (status.state === "downloading") {
    const pct = downloadPct(status.progress);
    return { label: t("models.badgeDownloadingPct", { pct }), color: "processing" };
  }
  if (status.state === "downloaded") {
    return { label: t("models.badgeDownloaded"), color: "blue" };
  }
  return null;
}

function modelFitTagColor(fit: ColabOneVramFit): string {
  if (fit.status === "comfortable") return "success";
  if (fit.status === "tight") return "warning";
  if (fit.status === "hybrid" || fit.status === "heavy_hybrid") {
    return "default";
  }
  return "blue";
}

const modelAuxById = computed(() => {
  const map = new Map<string, ReturnType<typeof isColabOneAuxiliaryModel>>();
  for (const model of filtered.value) {
    map.set(model.id, isColabOneAuxiliaryModel(model));
  }
  return map;
});

function modelAuxInfo(model: ModelSpec) {
  return modelAuxById.value.get(model.id) ?? isColabOneAuxiliaryModel(model);
}

function effectiveModelOpts(model: ModelSpec) {
  const opts = modelOptions.value[model.id];
  const active = isModelLoaded(model)
    ? props.state.runtime.active_options
    : undefined;
  return {
    context_length:
      opts?.context_length || active?.context_length || model.context_length || 8192,
    engine: opts?.engine || active?.engine || model.engine || "auto",
    speculative_mode:
      opts?.speculative_mode ||
      active?.speculative_mode ||
      model.speculative_mode ||
      "auto",
    kv_cache_mode:
      opts?.kv_cache_mode || active?.kv_cache_mode || model.kv_cache_mode || "auto",
    parallel_slots:
      opts?.parallel_slots ?? active?.parallel_slots ?? model.parallel_slots ?? 0,
  };
}

function formatCtxLabel(ctx: number): string {
  return ctx >= 1048576 ? "1M" : `${Math.round(ctx / 1024)}K`;
}

const modelRecById = computed(() => {
  const map = new Map<
    string,
    ReturnType<typeof recommendColabOneInferencePlan>
  >();
  const gpu = targetGpu.value;
  const rt = gpu.id === "CURRENT" ? props.state.runtime : null;
  for (const model of filtered.value) {
    if (modelAuxInfo(model).isAuxiliary) continue;
    const opts = effectiveModelOpts(model);
    map.set(
      model.id,
      recommendColabOneInferencePlan(model, gpu, rt, {
        context_length: opts.context_length,
        engine: opts.engine,
        speculative_mode: opts.speculative_mode,
        kv_cache_mode: opts.kv_cache_mode,
        parallel_slots: opts.parallel_slots,
      }),
    );
  }
  return map;
});

function auxKindLabel(kind: string): string {
  switch (kind) {
    case "vision":
      return t("models.pickerCompanionKindVision");
    case "drafter":
      return t("models.pickerCompanionKindDrafter");
    case "lora":
      return t("models.pickerCompanionKindLora");
    case "table":
      return t("models.pickerCompanionKindTable");
    case "patch":
      return t("models.pickerCompanionKindPatch");
    case "imatrix":
      return t("models.pickerCompanionKindImatrix");
    case "tokenizer":
      return t("models.pickerCompanionKindTokenizer");
    default:
      return kind || t("models.pickerCompanionKindDrafter");
  }
}

function estimatePhysicalModelMemory(
  model: ModelSpec,
  gpu: ColabOneGpuTarget,
  ctx: number,
): { vramMib: number; hostTableGb: number } {
  const opts = effectiveModelOpts(model);
  const rt = gpu.id === "CURRENT" ? props.state.runtime : null;
  const rec = recommendColabOneInferencePlan(model, gpu, rt, {
    context_length: ctx,
    engine: opts.engine,
    speculative_mode: opts.speculative_mode,
    kv_cache_mode: opts.kv_cache_mode,
    parallel_slots: opts.parallel_slots,
  });
  const hostTableGb = rec.memory.host_ple_mib > 0 ? rec.memory.host_ple_mib / 1024 : 0;
  if (rec.memory.estimated_vram_mib > 0) {
    return { vramMib: rec.memory.estimated_vram_mib, hostTableGb };
  }
  return { vramMib: estimateColabOneModelVramMib(model, ctx), hostTableGb };
}

function computeVramNotice(
  model: ModelSpec,
): { type: "info" | "warning"; message: string } | null {
  if (modelAuxInfo(model).isAuxiliary) return null;
  const gpu = props.state.runtime.gpu;
  if (
    props.state.runtime.state === "stopped" ||
    !gpu?.total_mib ||
    isModelLoaded(model) ||
    !liveGpuTarget.value
  ) {
    return null;
  }
  const ctx = effectiveModelOpts(model).context_length;
  let needMib = 0;
  let hostTableGb = 0;
  if (liveGpuTarget.value.id === targetGpu.value.id && modelRecById.value.has(model.id)) {
    const rec = modelRecById.value.get(model.id)!;
    needMib =
      rec.memory.estimated_vram_mib > 0
        ? rec.memory.estimated_vram_mib
        : estimateColabOneModelVramMib(model, ctx);
    hostTableGb = rec.memory.host_ple_mib > 0 ? rec.memory.host_ple_mib / 1024 : 0;
  } else {
    const mem = estimatePhysicalModelMemory(model, liveGpuTarget.value, ctx);
    needMib = mem.vramMib;
    hostTableGb = mem.hostTableGb;
  }
  if (!needMib) return null;
  const fit = evaluateColabOneVramFit(needMib, liveGpuTarget.value, false, hostTableGb);
  if (!fit.requiresHybrid) return null;
  const haveGb = (gpu.total_mib / 1024).toFixed(1).replace(/\.0$/, "");
  const needGb = (needMib / 1024).toFixed(1).replace(/\.0$/, "");
  if (fit.status === "hybrid") {
    return {
      type: "info",
      message:
        fit.overflowGb > 0
          ? t("models.warnVramHybrid", { have: haveGb, need: needGb })
          : t("models.pickerHybridNearLimitAlert", {
              gpu: liveGpuTarget.value.shortLabel,
            }),
    };
  }
  const totalNeedGb = (needMib / 1024 + hostTableGb)
    .toFixed(1)
    .replace(/\.0$/, "");
  return {
    type: "warning",
    message: t("models.warnVramLow", { have: haveGb, need: totalNeedGb }),
  };
}

const vramNoticeById = computed(() => {
  const map = new Map<string, { type: "info" | "warning"; message: string } | null>();
  for (const model of filtered.value) {
    map.set(model.id, computeVramNotice(model));
  }
  return map;
});

function vramNotice(
  model: ModelSpec,
): { type: "info" | "warning"; message: string } | null {
  if (vramNoticeById.value.has(model.id)) {
    return vramNoticeById.value.get(model.id) ?? null;
  }
  return computeVramNotice(model);
}

function modelDiskState(model: ModelSpec): ColabOneFileDiskState {
  if (props.state.runtime.state === "stopped") {
    return {};
  }
  const running = modelRunningTask(model);
  if (model.downloaded || isModelLoaded(model) || running?.kind === "load") {
    return { downloaded: true };
  }
  const dlBytes =
    running?.kind === "download"
      ? running.download?.downloaded_bytes ||
        Math.round(Math.min(1, running.progress || 0) * (model.size || 0))
      : 0;
  const cachedBytes = Math.max(model.cached_bytes || 0, dlBytes);
  return cachedBytes > 0 ? { cachedBytes } : {};
}

const modelFitById = computed(() => {
  const map = new Map<string, ColabOneVramFit | null>();
  for (const model of filtered.value) {
    if (modelAuxInfo(model).isAuxiliary) {
      map.set(model.id, null);
      continue;
    }
    const rec = modelRecById.value.get(model.id);
    const ctx = effectiveModelOpts(model).context_length;
    const estMib =
      rec && rec.memory.estimated_vram_mib > 0
        ? rec.memory.estimated_vram_mib
        : estimateColabOneModelVramMib(model, ctx);
    const hostTableGb =
      rec && rec.memory.host_ple_mib > 0 ? rec.memory.host_ple_mib / 1024 : 0;
    map.set(
      model.id,
      estMib > 0 ? evaluateColabOneVramFit(estMib, targetGpu.value, false, hostTableGb) : null,
    );
  }
  return map;
});

function modelFitForTarget(model: ModelSpec): ColabOneVramFit | null {
  if (modelFitById.value.has(model.id)) {
    return modelFitById.value.get(model.id) ?? null;
  }
  if (modelAuxInfo(model).isAuxiliary) return null;
  const ctx = effectiveModelOpts(model).context_length;
  const { vramMib: estMib, hostTableGb } = estimatePhysicalModelMemory(
    model,
    targetGpu.value,
    ctx,
  );
  if (estMib <= 0) return null;
  return evaluateColabOneVramFit(estMib, targetGpu.value, false, hostTableGb);
}

const modelDiskFitById = computed(() => {
  const map = new Map<string, ColabOneTargetDiskFit | null>();
  for (const model of filtered.value) {
    const running = modelRunningTask(model);
    const taskTotal =
      running?.kind === "download" ? running.download?.total_bytes || 0 : 0;
    const effectiveSize = taskTotal || model.size || 0;
    map.set(
      model.id,
      effectiveSize > 0
        ? evaluateColabOneTargetDiskFit(
            effectiveSize,
            targetGpu.value,
            modelDiskState(model),
          )
        : null,
    );
  }
  return map;
});

function modelDiskFitForTarget(model: ModelSpec): ColabOneTargetDiskFit | null {
  if (modelDiskFitById.value.has(model.id)) {
    return modelDiskFitById.value.get(model.id) ?? null;
  }
  const running = modelRunningTask(model);
  const taskTotal =
    running?.kind === "download" ? running.download?.total_bytes || 0 : 0;
  const effectiveSize = taskTotal || model.size || 0;
  if (effectiveSize <= 0) return null;
  return evaluateColabOneTargetDiskFit(
    effectiveSize,
    targetGpu.value,
    modelDiskState(model),
  );
}

function modelDiskTagColor(disk: ColabOneTargetDiskFit): string {
  if (disk.insufficient) return "error";
  if (disk.status === "tight") {
    return "warning";
  }
  return "default";
}

function computeDiskNotice(
  model: ModelSpec,
): { type: "error" | "warning"; message: string } | null {
  if (modelAuxInfo(model).isAuxiliary) return null;
  const fit = modelDiskFitForTarget(model);
  const type = fit?.insufficient ? "error" : "warning";
  if (
    props.state.runtime.state !== "stopped" &&
    selectedGpuId.value === "CURRENT"
  ) {
    const liveWarning = evaluateColabOneModelDiskFit(
      model,
      props.state.runtime,
    ).warning;
    if (liveWarning) return { type: "error", message: liveWarning };
    if (fit && fit.insufficient && fit.detail) {
      return { type, message: fit.detail };
    }
    return null;
  }
  return fit && fit.insufficient && fit.detail
    ? { type, message: fit.detail }
    : null;
}

const diskNoticeById = computed(() => {
  const map = new Map<string, { type: "error" | "warning"; message: string } | null>();
  for (const model of filtered.value) {
    map.set(model.id, computeDiskNotice(model));
  }
  return map;
});

function diskNotice(
  model: ModelSpec,
): { type: "error" | "warning"; message: string } | null {
  if (diskNoticeById.value.has(model.id)) {
    return diskNoticeById.value.get(model.id) ?? null;
  }
  return computeDiskNotice(model);
}

function repoFileDiskState(
  repo: string,
  fileName: string,
): ColabOneFileDiskState | undefined {
  const summary = repoRemoteSummary(repo, props.state.models, props.state.runtime);
  const matches = summary.savedModels.filter((m) =>
    m.files?.some((f) => f.path === fileName),
  );
  if (!matches.length) return undefined;
  const matched =
    matches.find(
      (m) => m.loaded || props.state.runtime.loaded_model === m.id,
    ) ||
    matches.find((m) => m.downloaded) ||
    matches[0];
  if (!matched) return undefined;
  return modelDiskState(matched);
}

function loadedModelForRepo(repo: string): ModelSpec | undefined {
  if (props.state.runtime.state === "stopped") return undefined;
  const summary = repoRemoteSummary(repo, props.state.models, props.state.runtime);
  return summary.savedModels.find(
    (m) => m.loaded || (!!m.id && props.state.runtime.loaded_model === m.id),
  );
}

function repoFileSavedTag(repo: string, fileName: string): string {
  const summary = repoRemoteSummary(repo, props.state.models, props.state.runtime);
  const matches = summary.savedModels.filter((m) =>
    m.files?.some((f) => f.path === fileName),
  );
  if (!matches.length) return "";
  const matched =
    matches.find(
      (m) => m.loaded || props.state.runtime.loaded_model === m.id,
    ) ||
    matches.find((m) => m.downloaded) ||
    matches[0];
  if (!matched) return "";
  if (
    matched.downloaded ||
    (props.state.runtime.state !== "stopped" &&
      (matched.loaded || props.state.runtime.loaded_model === matched.id))
  ) {
    return t("models.badgeDownloaded");
  }
  return matched.common ? t("models.badgeInMine") : "";
}

const downloadDisabledReason = computed(() => {
  if (!ready.value) return t("models.disabledStartGpu");
  if (props.state.operation) return tb(props.state.operation.title);
  if (blockingTask.value) return t("models.disabledWaitTask");
  if (!props.state.runtime.protocol) return t("models.disabledSyncingRemote");
  return "";
});

const loadDisabledReason = computed(() => {
  if (!ready.value) return t("models.disabledStartGpu");
  if (props.state.operation) return tb(props.state.operation.title);
  if (blockingTask.value) return t("models.disabledWaitTask");
  return "";
});

function modelActionDisabledReason(model: ModelSpec, isDownload: boolean): string {
  if (modelAuxInfo(model).isAuxiliary) {
    return t("models.auxNotRunnableTooltip");
  }
  return isDownload ? downloadDisabledReason.value : loadDisabledReason.value;
}

async function act(action: string, payload: Record<string, unknown> = {}) {
  if (localBusy.value) return null;
  localBusy.value = true;
  try {
    const res = await colabOneCommand(action, payload);
    emit("sync");
    return res;
  } catch (e) {
    emit("error", String(e));
    return null;
  } finally {
    localBusy.value = false;
  }
}

function closeDrawer() {
  emit("update:open", false);
}

function onDrawerOpenChange(next: boolean) {
  emit("update:open", next);
}

function onModelTabChange(raw: unknown) {
  hubTargetQuery.value = "";
  const nextTab: ModelLibraryTab = raw === "hub" ? "hub" : "common";
  modelTab.value = nextTab;
  if (nextTab !== "common") {
    configModelId.value = "";
    resetRepoPicker();
  }
}

function searchInCommunity(keyword: string) {
  hubTargetQuery.value = keyword;
  modelTab.value = "hub";
}

async function toggleRepoVersions(repo: string, forceOpen = false) {
  if (!forceOpen && expandedRepo.value === repo) {
    resetRepoPicker();
    return;
  }
  const gen = ++repoFileGen;
  expandedRepo.value = repo;
  repoFiles.value = [];
  repoCompanions.value = [];
  repoRevision.value = "";
  repoModality.value = "text";
  repoComfyOnly.value = false;
  repoSelectedFile.value = "";
  repoFilesError.value = "";
  repoInstallError.value = "";
  repoContextLength.value = 8192;
  repoTemperature.value = 0.7;
  repoEngine.value = "auto";
  repoSpeculativeMode.value = "auto";
  repoKvCacheMode.value = "auto";
  repoParallelSlots.value = 0;
  repoFilesLoading.value = true;
  try {
    const result = await colabOneCommand("hub.files", { repo });
    if (gen !== repoFileGen) return;
    repoRevision.value = result.revision || "";
    repoModality.value = result.modality || "text";
    repoComfyOnly.value =
      typeof result.comfy_only === "boolean"
        ? result.comfy_only
        : repoModality.value === "image" || repoModality.value === "video";
    repoFiles.value = result.files || [];
    repoCompanions.value = result.companions || [];
  } catch (e) {
    if (gen === repoFileGen) repoFilesError.value = String(e);
  } finally {
    if (gen === repoFileGen) repoFilesLoading.value = false;
  }
}

async function installFromMyRepo(mode: "load" | "download" | "save") {
  if (
    !expandedRepo.value ||
    !repoSelectedFile.value ||
    repoInstalling.value ||
    repoComfyOnly.value
  ) {
    return;
  }
  if (mode !== "save" && (!ready.value || !!blockingTask.value || isBusy.value)) {
    return;
  }
  const gen = repoFileGen;
  repoInstalling.value = true;
  repoInstallingMode.value = mode;
  repoInstallError.value = "";
  if (mode !== "save") setModelFeedback("");
  try {
    const payload: Record<string, unknown> = {
      repo: expandedRepo.value,
      filename: repoSelectedFile.value,
      revision: repoRevision.value,
      download: mode !== "save",
    };
    if (mode === "load") {
      payload.load = true;
      payload.context_length = repoContextLength.value;
      payload.temperature = repoTemperature.value;
      payload.engine = repoEngine.value;
      payload.speculative_mode = repoSpeculativeMode.value;
      payload.kv_cache_mode = repoKvCacheMode.value;
      payload.parallel_slots = repoParallelSlots.value;
    }
    await colabOneCommand("hub.install", payload);
    if (gen === repoFileGen) {
      resetRepoPicker();
    }
    emit("sync");
    emit(
      "notify",
      mode === "load"
        ? t("models.toastDownloadAndLoad")
        : mode === "download"
          ? t("models.toastDownloadingRemote")
          : t("models.toastSavedVersionMine"),
    );
  } catch (e) {
    if (gen === repoFileGen) repoInstallError.value = String(e);
  } finally {
    repoInstalling.value = false;
    repoInstallingMode.value = "";
  }
}

function optsFor(model: ModelSpec) {
  let entry = modelOptions.value[model.id];
  if (!entry) {
    const active = isModelLoaded(model)
      ? props.state.runtime.active_options
      : undefined;
    entry = {
      context_length:
        active?.context_length || model.context_length || 8192,
      temperature:
        active?.temperature ?? model.temperature ?? 0.7,
      engine: active?.engine || model.engine || "auto",
      speculative_mode:
        active?.speculative_mode || model.speculative_mode || "auto",
      kv_cache_mode: active?.kv_cache_mode || model.kv_cache_mode || "auto",
      parallel_slots: active?.parallel_slots ?? model.parallel_slots ?? 0,
    };
    modelOptions.value[model.id] = entry;
  }
  return entry;
}

function setModelContextLength(model: ModelSpec, raw: unknown) {
  const parsed = Number(raw);
  if (Number.isFinite(parsed) && parsed > 0) {
    optsFor(model).context_length = parsed;
  }
}

function setModelTemperature(model: ModelSpec, raw: unknown) {
  const num = Array.isArray(raw) ? Number(raw[0]) : Number(raw);
  if (Number.isFinite(num)) {
    const clamped = Math.min(2, Math.max(0, Math.round(num * 10) / 10));
    optsFor(model).temperature = clamped;
  }
}

function setModelEngine(model: ModelSpec, next: ColabOneEngineChoice) {
  optsFor(model).engine = next || "auto";
}

function setModelSpeculativeMode(
  model: ModelSpec,
  next: ColabOneSpeculativeChoice,
) {
  optsFor(model).speculative_mode = next || "auto";
}

function setModelKvCacheMode(model: ModelSpec, next: ColabOneKvCacheChoice) {
  optsFor(model).kv_cache_mode = next || "auto";
}

function setModelParallelSlots(model: ModelSpec, next: number) {
  const n = Number(next);
  optsFor(model).parallel_slots = Number.isFinite(n)
    ? Math.max(0, Math.min(64, Math.round(n)))
    : 0;
}

function modelRecommendedEngine(model: ModelSpec) {
  const cached = modelRecById.value.get(model.id);
  if (cached) return cached;
  const gpu = targetGpu.value;
  const rt = gpu.id === "CURRENT" ? props.state.runtime : null;
  const opts = effectiveModelOpts(model);
  return recommendColabOneInferencePlan(model, gpu, rt, {
    context_length: opts.context_length,
    engine: opts.engine,
    speculative_mode: opts.speculative_mode,
    kv_cache_mode: opts.kv_cache_mode,
    parallel_slots: opts.parallel_slots,
  });
}

function modelOptionsChanged(model: ModelSpec) {
  const opts = optsFor(model);
  const active = props.state.runtime.active_options;
  return isModelLoaded(model) && (
    opts.context_length !== (active?.context_length || model.context_length || 8192) ||
    opts.temperature !== (active?.temperature ?? model.temperature ?? 0.7) ||
    opts.engine !== (active?.engine || model.engine || "auto") ||
    opts.speculative_mode !== (active?.speculative_mode || model.speculative_mode || "auto") ||
    opts.kv_cache_mode !== (active?.kv_cache_mode || model.kv_cache_mode || "auto") ||
    opts.parallel_slots !== (active?.parallel_slots ?? model.parallel_slots ?? 0)
  );
}

function useModel(model: ModelSpec) {
  if (modelOptionsChanged(model)) void loadModel(model);
  else closeDrawer();
}

function toggleConfig(model: ModelSpec) {
  if (modelAuxInfo(model).isAuxiliary) {
    if (configModelId.value === model.id) configModelId.value = "";
    return;
  }
  if (configModelId.value === model.id) {
    configModelId.value = "";
  } else {
    optsFor(model);
    configModelId.value = model.id;
  }
}

async function toggleModelMine(model: ModelSpec) {
  const res = await act("model.common", {
    id: model.id,
    common: !model.common,
  });
  if (res) {
    emit(
      "notify",
      res.common
        ? t("models.toastAddedToMine", { name: model.name })
        : t("models.toastRemovedFromMine", { name: model.name }),
    );
  }
}

async function removeMyRepo(repo: CommonRepo) {
  if (expandedRepo.value === repo.repo) resetRepoPicker();
  const res = await act("common_repo.remove", { repo: repo.repo });
  if (res) {
    emit("notify", t("models.toastRemovedFromMine", { name: repo.repo }));
  }
}

async function downloadModel(model: ModelSpec, loadAfter: boolean) {
  if (modelAuxInfo(model).isAuxiliary) return;
  if (loadAfter) return loadModel(model, true);
  const res = await act("model.download", { id: model.id });
  if (res) {
    emit("notify", t("models.toastDownloadingModel"));
  }
}

async function loadModel(model: ModelSpec, download = false) {
  if (modelAuxInfo(model).isAuxiliary) return;
  if (isBusy.value || loadDisabledReason.value ||
    (!download && !canColabOneLoadModel(model, props.state)) ||
    (download && !props.state.runtime.protocol)) return;
  const opts = optsFor(model);
  const payload: Record<string, unknown> = {
    id: model.id,
    context_length: opts.context_length,
    temperature: opts.temperature,
    engine: opts.engine,
    speculative_mode: opts.speculative_mode,
    kv_cache_mode: opts.kv_cache_mode,
    parallel_slots: opts.parallel_slots,
  };
  if (download) payload.load = true;
  const requestId = ++modelRequestId;
  pendingModel.value = { id: model.id, name: model.name, ...opts, taskId: "", accepted: false };
  setModelFeedback(t("models.switchSubmitting", { name: model.name, ctx: Math.round(opts.context_length / 1024), temp: opts.temperature.toFixed(1) }));
  try {
    const res = await colabOneCommand(download ? "model.download" : "model.load", payload);
    if (requestId !== modelRequestId || !pendingModel.value) return;
    pendingModel.value.taskId = res?.id || "";
    pendingModel.value.accepted = true;
    if (res?.message) setModelFeedback(tb(res.message));
    emit("sync");
    updateModelFeedback();
  } catch (error) {
    if (requestId !== modelRequestId) return;
    pendingModel.value = null;
    setModelFeedback(tb(String(error)), "error");
    emit("error", String(error));
  }
}

async function unloadModel() {
  if (await act("model.unload")) setModelFeedback("");
}

async function confirmDeleteModel() {
  if (!deleteTarget.value || isBusy.value || !!task.value) return;
  const targetId = deleteTarget.value.id;
  deleteTarget.value = null;
  if (await act("model.delete", { id: targetId })) {
    emit("notify", t("models.toastDeletingRemote"));
  }
}

function onHubRepoUpdated(message: string) {
  emit("sync");
  emit("notify", message);
}

function onHubInstalled(mode: "save" | "download" | "load") {
  if (mode !== "save") setModelFeedback("");
  hubTargetQuery.value = "";
  modelTab.value = "common";
  emit("sync");
  emit(
    "notify",
    mode === "save"
      ? t("models.toastAddedMineShort")
      : mode === "load"
        ? t("models.toastDownloadAndLoad")
        : t("models.toastDownloadingRemote"),
  );
}

const hasVisiblePopupOverlay = (): boolean => {
  if (typeof document === "undefined") return false;
  if (document.querySelector(".ant-select-open")) return true;
  const overlays = document.querySelectorAll<HTMLElement>(
    ".ant-select-dropdown:not(.ant-select-dropdown-hidden), .ant-popover:not(.ant-popover-hidden), .ant-popconfirm:not(.ant-popover-hidden), .ant-dropdown:not(.ant-dropdown-hidden)",
  );
  for (const el of overlays) {
    if (/\bant-[\w-]+-leave(?:-active|-to)?\b/.test(el.className)) {
      continue;
    }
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
};

const hasVisibleForegroundModal = (): boolean => {
  if (typeof document === "undefined") return false;
  for (const el of document.querySelectorAll<HTMLElement>(".ant-modal-wrap")) {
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
};

function handleDrawerKeydown(e: KeyboardEvent) {
  if (!props.open) return;
  if (e.key === "Escape") {
    if (e.defaultPrevented || e.isComposing) {
      return;
    }
    if (hasVisiblePopupOverlay()) {
      return;
    }
    if (!deleteTarget.value && hasVisibleForegroundModal()) {
      return;
    }
    e.stopImmediatePropagation();
    if (deleteTarget.value) {
      deleteTarget.value = null;
    } else if (modelTab.value === "common" && configModelId.value) {
      configModelId.value = "";
    } else if (modelTab.value === "common" && expandedRepo.value) {
      resetRepoPicker();
    } else {
      closeDrawer();
    }
  }
}

onMounted(() => {
  window.addEventListener("resize", onWindowResize);
  window.addEventListener("keydown", handleDrawerKeydown, true);
});

function goDevice() {
  closeDrawer();
  emit("device");
}

function goComfyui() {
  closeDrawer();
  emit("comfyui");
}

let releaseDrawerBack: (() => void) | null = null;
let detachDrawerSwipe: (() => void) | null = null;

function bindModelDrawerMobileGestures(isOpen: boolean) {
  releaseDrawerBack?.();
  releaseDrawerBack = null;
  detachDrawerSwipe?.();
  detachDrawerSwipe = null;
  if (!isOpen) return;

  releaseDrawerBack = registerColabOneOverlayBack(() => {
    if (deleteTarget.value) {
      deleteTarget.value = null;
      return false;
    }
    closeDrawer();
  });

  detachDrawerSwipe = attachColabOneRightDrawerSwipe({
    getDrawerElement: () =>
      document.querySelector<HTMLElement>(
        ".co-model-drawer-root .ant-drawer-content-wrapper",
      ),
    getMaskElement: () =>
      document.querySelector<HTMLElement>(
        ".co-model-drawer-root .ant-drawer-mask",
      ),
    canClose: () => props.open && !deleteTarget.value,
    onClose: () => closeDrawer(),
  });
}

watch(
  () => props.open,
  (isOpen) => {
    bindModelDrawerMobileGestures(isOpen);
  },
  { immediate: true },
);

onUnmounted(() => {
  releaseDrawerBack?.();
  releaseDrawerBack = null;
  detachDrawerSwipe?.();
  detachDrawerSwipe = null;
  window.removeEventListener("resize", onWindowResize);
  window.removeEventListener("keydown", handleDrawerKeydown, true);
});
</script>

<template>
  <ADrawer
    :open="open"
    placement="right"
    :width="drawerWidth"
    :mask="true"
    :mask-closable="true"
    :keyboard="false"
    :destroy-on-close="true"
    :z-index="1010"
    :body-style="{
      padding: '12px 20px 24px',
      overflowY: 'auto',
    }"
    :footer-style="{ padding: '12px 20px' }"
    root-class-name="co-model-drawer-root"
    @update:open="onDrawerOpenChange"
  >
    <template #title>
      <div class="co-model-drawer-title">
        <PhCube :size="18" weight="duotone" class="co-model-drawer-icon" />
        <span>{{ t("models.drawerTitle") }}</span>
      </div>
    </template>

    <div
      class="co-model-drawer-body co-models-drawer"
      role="region"
      :aria-label="t('models.drawerAria')"
    >
      <!-- Slim Active Status Strip -->
      <div
        v-if="loading && !activeVramModel"
        class="co-subtle-hint co-gpu-hint-bar co-model-strip-skeleton"
        aria-hidden="true"
      >
        <ColabOneSkeleton width="54%" :height="14" variant="text" />
        <ColabOneSkeleton
          :width="82"
          :height="14"
          variant="text"
          :delay="80"
        />
      </div>

      <div v-else-if="activeVramModel" class="co-active-bar co-vram-console">
        <div class="co-active-bar-info">
          <span class="co-active-bar-title">
            <ABadge status="processing" color="#52c41a" />
            <strong class="co-active-bar-name">
              {{ t("models.activeModelBanner", { name: activeVramModel.name }) }}
            </strong>
          </span>
          <span class="co-active-bar-spec co-tabular">
            {{ t("api.contextAndTemp", { ctx: activeContextK, temp: activeTemp }) }}
          </span>
        </div>
        <ASpace :size="6">
          <AButton type="primary" size="small"
            :loading="pendingModel?.id === activeVramModel.id"
            :disabled="modelOptionsChanged(activeVramModel) && (!!loadDisabledReason || isBusy)"
            @click="useModel(activeVramModel)">
            <template #icon><PhCheck :size="13" /></template>
            {{ t(modelOptionsChanged(activeVramModel) ? "models.applyAndReload" : "models.useThisModel") }}
          </AButton>
          <AButton
            size="small"
            :disabled="!!task || isBusy"
            @click="unloadModel"
          >
            {{ t("models.unload") }}
          </AButton>
        </ASpace>
      </div>

      <div v-else-if="!ready" class="co-subtle-hint co-gpu-hint-bar">
        <span>
          {{
            gpuStarting
              ? t("models.offlineStartingNotice")
              : t("models.offlineStoppedNotice")
          }}
        </span>
        <AButton
          type="link"
          size="small"
          class="co-inline-link co-gpu-hint-link"
          @click="goDevice"
        >
          {{ gpuStarting ? t("api.viewGpuProgress") : t("api.goStartGpu") }}
        </AButton>
      </div>

      <div
        v-else-if="state.runtime.comfyui?.running"
        class="co-subtle-hint"
      >
        {{ t("models.comfyMutexNotice") }}
      </div>

      <!-- Two Primary Entries (Mine & Community) + Shared GPU VRAM Target Selector -->
      <div class="co-model-tabs-bar co-model-tabs">
        <ATabs
          :active-key="modelTab"
          class="co-tabs-inline"
          @change="onModelTabChange"
        >
          <ATabPane key="common">
            <template #tab>
              <span class="co-tab-label">
                <span>{{ t("models.tabMine") }}</span>
                <span v-if="myTotal" class="co-tab-count co-tabular">
                  {{ myTotal }}
                </span>
              </span>
            </template>
          </ATabPane>
          <ATabPane key="hub">
            <template #tab>
              <span class="co-tab-label">
                <ColabOneBrandIcon name="huggingface" :size="14" />
                <span>{{ t("models.tabHub") }}</span>
              </span>
            </template>
          </ATabPane>
        </ATabs>

        <div class="co-gpu-adapter-controls">
          <span class="co-gpu-adapter-label">
            <PhCpu :size="14" class="co-gpu-adapter-icon" />
            <span>{{ t("models.vramFilterLabel") }}</span>
          </span>
          <ASelect
            :value="selectedGpuId"
            size="small"
            :aria-label="t('models.vramFilterAria')"
            option-label-prop="label"
            class="co-gpu-target-select"
            popup-class-name="co-gpu-target-dropdown"
            :dropdown-match-select-width="false"
            @change="onGpuTargetChange"
          >
            <ASelectOption
              v-for="opt in gpuTargetOptions"
              :key="opt.id"
              :value="opt.id"
              :label="opt.label"
            >
              <div
                class="co-gpu-opt-row"
                :data-co-full-title="
                  opt.subtitle ? `${opt.label} · ${opt.subtitle}` : opt.label
                "
              >
                <span class="co-gpu-opt-main">
                  <ABadge v-if="opt.isLive" status="success" />
                  <span class="co-gpu-opt-label">{{ opt.label }}</span>
                </span>
                <span class="co-gpu-opt-sub">{{ opt.subtitle }}</span>
              </div>
            </ASelectOption>
          </ASelect>

          <ACheckbox
            v-if="modelTab === 'hub' && targetGpu.vramMib > 0"
            v-model:checked="onlyRunnable"
            class="co-only-runnable-check"
          >
            {{ t("models.onlyRunnable") }}
          </ACheckbox>
        </div>
      </div>

      <AAlert
        v-if="modelFeedback || modelTask"
        class="co-model-switch-feedback"
        role="status"
        aria-live="polite"
        show-icon
        :type="modelTask ? 'info' : modelFeedbackType"
        :message="modelTask ? tb(modelTask.message || '') || (pendingModel ? modelFeedback : t('models.toastLoadingVram')) : modelFeedback"
      />

      <!-- Entry 2: Community -->
      <HubBrowser
        v-if="modelTab === 'hub'"
        :ready="ready"
        :disabled="
          !!blockingTask || isBusy || !!state.operation || !state.runtime.protocol
        "
        :download-disabled-reason="downloadDisabledReason"
        :common-repos="state.common_repos"
        :initial-query="hubTargetQuery"
        :models="state.models"
        :runtime="state.runtime"
        :target-gpu="targetGpu"
        :only-runnable="onlyRunnable"
        @common-repo-updated="onHubRepoUpdated"
        @installed="onHubInstalled"
        @toggle-common="toggleModelMine"
        @use-loaded="closeDrawer"
        @switch-gpu="onGpuTargetChange"
        @clear-only-runnable="onlyRunnable = false"
        @go-comfyui="goComfyui"
      />

      <!-- Entry 1: Mine -->
      <template v-else>
        <div
          v-if="myTotal > 0"
          class="co-list-toolbar"
        >
          <AInput
            v-model:value="search"
            type="search"
            allow-clear
            class="co-model-search"
            :placeholder="t('models.searchMinePlaceholder')"
            :aria-label="t('models.searchMineAria')"
          >
            <template #prefix>
              <PhMagnifyingGlass :size="15" class="co-input-prefix" />
            </template>
          </AInput>
        </div>

        <!-- Initial Snapshot Skeleton for My Models -->
        <div
          v-if="loading && !filtered.length && !filteredMyRepos.length"
          class="co-model-list co-model-skeleton-list"
          role="status"
          aria-busy="true"
        >
          <span class="co-sr-only">{{ t("common.loading") }}</span>
          <div
            v-for="(row, idx) in DRAWER_SKELETON_ROWS"
            :key="idx"
            class="co-model-row co-model-row-skeleton"
          >
            <div class="co-model-row-main">
              <div class="co-model-info">
                <div class="co-model-title-row">
                  <ColabOneSkeleton
                    :width="row.titleW"
                    :height="16"
                    variant="text"
                    :delay="idx * 70"
                  />
                  <ColabOneSkeleton
                    :width="row.tagW"
                    :height="18"
                    variant="tag"
                    tone="subtle"
                    :delay="idx * 70 + 45"
                  />
                </div>
                <div class="co-model-sub">
                  <ColabOneSkeleton
                    :width="row.subW"
                    :height="13"
                    variant="text"
                    tone="subtle"
                    :delay="idx * 70 + 85"
                  />
                </div>
              </div>
              <div class="co-model-actions co-model-sk-actions">
                <ColabOneSkeleton
                  :width="86"
                  :height="24"
                  variant="button"
                  :radius="6"
                  :delay="idx * 70 + 95"
                />
                <ColabOneSkeleton
                  :width="24"
                  :height="24"
                  variant="circle"
                  tone="subtle"
                  :delay="idx * 70 + 130"
                />
                <ColabOneSkeleton
                  :width="24"
                  :height="24"
                  variant="circle"
                  tone="subtle"
                  :delay="idx * 70 + 160"
                />
              </div>
            </div>
          </div>
        </div>

        <!-- My Models + My Saved Repos Unified Clean List -->
        <div
          v-else-if="filtered.length || filteredMyRepos.length"
          class="co-model-list co-sk-reveal"
        >
          <div
            v-for="model in filtered"
            :key="model.id"
            class="co-model-row co-model-card"
            :class="{
              loaded: isModelLoaded(model),
              downloading: modelRunningTask(model)?.kind === 'download',
              loading: modelRunningTask(model)?.kind === 'load',
              'is-aux-invalid': modelAuxInfo(model).isAuxiliary,
              'is-overflow':
                !isModelLoaded(model) &&
                !modelAuxInfo(model).isAuxiliary &&
                (modelFitForTarget(model)?.status === 'heavy_hybrid' ||
                  !!modelDiskFitForTarget(model)?.exceedsVm),
            }"
          >
            <div class="co-model-row-main">
              <div class="co-model-info">
                <div class="co-model-title-row">
                  <h3 class="co-model-name">
                    <ColabOneBrandIcon
                      v-if="
                        resolveColabOneModelFamilyBrand(
                          model.repo || model.files?.[0]?.repo || model.name,
                        )
                      "
                      :name="
                        resolveColabOneModelFamilyBrand(
                          model.repo || model.files?.[0]?.repo || model.name,
                        )!
                      "
                      :size="14"
                    />
                    <span>{{ model.name }}</span>
                  </h3>
                  <ATag
                    v-if="conciseStatusBadge(model)"
                    :color="conciseStatusBadge(model)!.color"
                    :bordered="false"
                    class="co-model-remote-pill"
                  >
                    <ABadge
                      v-if="conciseStatusBadge(model)!.dot"
                      status="processing"
                      color="#52c41a"
                    />
                    <span>{{ conciseStatusBadge(model)!.label }}</span>
                  </ATag>
                  <ATag
                    v-if="modelAuxInfo(model).isAuxiliary"
                    color="error"
                    :bordered="false"
                    class="co-model-fit-pill"
                  >
                    {{ t("models.auxNotRunnableTag") }}
                  </ATag>
                  <template v-else>
                    <ATag
                      v-if="modelFitForTarget(model)"
                      :color="modelFitTagColor(modelFitForTarget(model)!)"
                      :bordered="false"
                      class="co-model-fit-pill"
                    >
                      {{ modelFitForTarget(model)!.label }}
                    </ATag>
                    <ATag
                      v-if="modelRecommendedEngine(model).estimated_tps"
                      :color="
                        modelRecommendedEngine(model).effective_engine === 'seppia'
                          ? 'magenta'
                          : modelRecommendedEngine(model).effective_engine === 'strata'
                            ? 'green'
                            : modelRecommendedEngine(model).effective_engine === 'sglang'
                              ? 'cyan'
                              : 'default'
                      "
                      :bordered="false"
                      class="co-model-fit-pill"
                    >
                      {{ modelRecommendedEngine(model).engine_label }}
                    </ATag>
                    <ATag
                      v-else
                      color="error"
                      :bordered="false"
                      class="co-model-fit-pill"
                    >
                      {{ t("models.pickerUnavailable") }}
                    </ATag>
                  </template>
                  <ATag
                    v-if="!modelAuxInfo(model).isAuxiliary && modelDiskFitForTarget(model)?.label"
                    :color="modelDiskTagColor(modelDiskFitForTarget(model)!)"
                    :bordered="false"
                    class="co-model-fit-pill"
                  >
                    {{ modelDiskFitForTarget(model)!.label }}
                  </ATag>
                </div>

                <div class="co-model-sub co-tabular">
                  <span
                    :class="{
                      'co-disk-danger':
                        !modelAuxInfo(model).isAuxiliary &&
                        !!modelDiskFitForTarget(model)?.insufficient,
                      'co-disk-warn':
                        !modelAuxInfo(model).isAuxiliary &&
                        modelDiskFitForTarget(model)?.status === 'tight',
                    }"
                  >
                    <template v-if="model.size > 0">
                      {{ t("models.estimatedDisk", { size: bytes(model.size) }) }}<template
                        v-if="modelDiskFitForTarget(model)?.status === 'cached'"
                      >{{ t("models.pickerDiskCachedInline") }}</template><template
                        v-else-if="targetGpu.diskFreeGb > 0 || targetGpu.isLiveDisk"
                      >{{ " " }}{{
                          targetGpu.isLiveDisk
                            ? t("models.pickerDiskAvailLive", {
                                avail: formatColabOneGb(targetGpu.diskFreeGb),
                              })
                            : t("models.pickerDiskAvailApprox", {
                                avail: formatColabOneGb(targetGpu.diskFreeGb),
                              })
                        }}</template>
                    </template>
                    <template v-else>
                      {{ t("common.unknownSize") }}
                    </template>
                  </span>
                  <template v-if="modelFitForTarget(model)">
                    <span class="co-sep-dot">·</span>
                    <span>
                      {{
                        t("models.estimatedVram", {
                          gb: formatColabOneGb(
                            modelFitForTarget(model)!.estimatedVramGb,
                          ),
                        })
                      }}<template
                        v-if="effectiveModelOpts(model).context_length > 8192"
                      >{{ " " }}{{
                          t("models.pickerCtxInline", {
                            ctx: formatCtxLabel(
                              effectiveModelOpts(model).context_length,
                            ),
                          })
                        }}</template><template
                        v-if="modelRecommendedEngine(model).memory.host_ple_mib > 0"
                      >{{ " " }}{{
                          t(
                            modelRecommendedEngine(model).model_profile.table_kind === "engram"
                              ? "models.pickerHostEngramInline"
                              : "models.pickerHostPleInline",
                            {
                              gb: formatColabOneGb(
                                modelRecommendedEngine(model).memory.host_ple_mib / 1024,
                              ),
                            },
                          )
                        }}</template>
                    </span>
                  </template>
                  <template v-if="model.description">
                    <span class="co-sep-dot">·</span>
                    <span class="co-model-desc">{{ tb(model.description) }}</span>
                  </template>
                </div>
              </div>

              <div class="co-model-actions">
                <template v-if="isModelLoaded(model)">
                  <AButton
                    type="primary"
                    ghost
                    size="small"
                    :loading="pendingModel?.id === model.id"
                    :disabled="modelOptionsChanged(model) && (!!loadDisabledReason || isBusy)"
                    @click="useModel(model)"
                  >
                    <template #icon><PhCheck :size="13" /></template>
                    {{ t(modelOptionsChanged(model) ? "models.applyAndReload" : "models.useThisModel") }}
                  </AButton>
                  <AButton
                    size="small"
                    :disabled="!!task || isBusy"
                    @click="unloadModel"
                  >
                    {{ t("models.unload") }}
                  </AButton>
                </template>

                <template
                  v-else-if="modelRunningTask(model)?.kind === 'download'"
                >
                  <AButton
                    danger
                    size="small"
                    :disabled="isBusy"
                    @click="
                      act('task.cancel', {
                        id: modelRunningTask(model)!.id,
                      })
                    "
                  >
                    <template #icon><PhStop :size="13" weight="fill" /></template>
                    {{ t("models.cancelDownload") }}
                  </AButton>
                </template>

                <template v-else-if="model.downloaded">
                  <ColabOneTooltip :title="modelActionDisabledReason(model, false)">
                    <AButton
                      type="primary"
                      size="small"
                      :disabled="
                        modelAuxInfo(model).isAuxiliary ||
                        !canColabOneLoadModel(model, state) ||
                        isBusy
                      "
                      :loading="pendingModel?.id === model.id"
                      @click="loadModel(model)"
                    >
                      <template #icon><PhPlay :size="13" weight="fill" /></template>
                      {{ t("models.load") }}
                    </AButton>
                  </ColabOneTooltip>
                </template>

                <template v-else>
                  <ColabOneTooltip :title="modelActionDisabledReason(model, true)">
                    <AButton
                      type="primary"
                      size="small"
                      :loading="pendingModel?.id === model.id"
                      :disabled="
                        modelAuxInfo(model).isAuxiliary ||
                        !ready ||
                        !!blockingTask ||
                        isBusy ||
                        !!state.operation ||
                        !state.runtime.protocol
                      "
                      @click="downloadModel(model, true)"
                    >
                      <template #icon><PhPlay :size="13" weight="fill" /></template>
                      {{ t("models.downloadAndLoad") }}
                    </AButton>
                  </ColabOneTooltip>
                </template>

                <!-- Quiet Secondary Icon Controls -->
                <ColabOneTooltip
                  v-if="
                    !modelAuxInfo(model).isAuxiliary &&
                    modelRunningTask(model)?.kind !== 'download'
                  "
                  :title="t('models.paramsTooltip')"
                >
                  <AButton
                    type="text"
                    size="small"
                    class="co-icon-btn"
                    :class="{ active: configModelId === model.id }"
                    :aria-label="t('models.paramsAria')"
                    :aria-expanded="configModelId === model.id"
                    @click="toggleConfig(model)"
                  >
                    <template #icon>
                      <PhSlidersHorizontal :size="15" />
                    </template>
                  </AButton>
                </ColabOneTooltip>

                <ColabOneTooltip
                  :title="
                    model.common
                      ? t('models.removeFromMine')
                      : t('models.addToMine')
                  "
                >
                  <AButton
                    type="text"
                    size="small"
                    class="co-icon-btn"
                    :aria-label="
                      model.common
                        ? t('models.removeFromMineTarget', { name: model.name })
                        : t('models.addToMineTarget', { name: model.name })
                    "
                    :disabled="isBusy"
                    @click="toggleModelMine(model)"
                  >
                    <template #icon>
                      <PhPushPinSlash v-if="model.common" :size="15" />
                      <PhPushPin v-else :size="15" />
                    </template>
                  </AButton>
                </ColabOneTooltip>

                <ColabOneTooltip
                  v-if="model.downloaded && !isModelLoaded(model)"
                  :title="t('models.deleteRemoteTooltip')"
                >
                  <AButton
                    type="text"
                    danger
                    size="small"
                    class="co-icon-btn"
                    :aria-label="t('models.deleteRemoteTooltip')"
                    :disabled="!!task || isBusy"
                    @click="deleteTarget = model"
                  >
                    <template #icon>
                      <PhTrash :size="15" />
                    </template>
                  </AButton>
                </ColabOneTooltip>

                <ColabOneTooltip
                  v-else-if="model.custom && !model.downloaded"
                  :title="t('models.removeLocalTooltip')"
                >
                  <AButton
                    type="text"
                    danger
                    size="small"
                    class="co-icon-btn"
                    :aria-label="t('models.removeLocalAria')"
                    :disabled="isBusy"
                    @click="act('model.remove_local', { id: model.id })"
                  >
                    <template #icon>
                      <PhTrash :size="15" />
                    </template>
                  </AButton>
                </ColabOneTooltip>
              </div>
            </div>

            <AAlert
              v-if="modelAuxInfo(model).isAuxiliary"
              type="error"
              show-icon
              :message="
                t('models.auxNotRunnableAlert', {
                  file: modelAuxInfo(model).filename.split('/').pop() || model.name,
                  kind: auxKindLabel(modelAuxInfo(model).kind),
                })
              "
              class="co-model-warning"
            >
              <template v-if="!isModelLoaded(model)" #action>
                <AButton
                  v-if="model.downloaded"
                  danger
                  size="small"
                  :disabled="!!task || isBusy"
                  @click="deleteTarget = model"
                >
                  {{ t("models.auxDeleteRemoteBtn") }}
                </AButton>
                <AButton
                  v-else-if="model.custom"
                  danger
                  size="small"
                  :disabled="isBusy"
                  @click="act('model.remove_local', { id: model.id })"
                >
                  {{ t("models.auxRemoveBtn") }}
                </AButton>
                <AButton
                  v-else
                  danger
                  size="small"
                  :disabled="isBusy"
                  @click="toggleModelMine(model)"
                >
                  {{ t("models.auxRemoveBtn") }}
                </AButton>
              </template>
            </AAlert>
            <AAlert
              v-if="vramNotice(model)"
              :type="vramNotice(model)!.type"
              show-icon
              :message="vramNotice(model)!.message"
              class="co-model-warning co-model-vram-warning"
            />
            <AAlert
              v-if="diskNotice(model)"
              :type="diskNotice(model)!.type"
              show-icon
              :message="diskNotice(model)!.message"
              class="co-model-warning"
            />

            <!-- Inline Download Progress -->
            <div
              v-if="modelRunningTask(model)?.kind === 'download'"
              class="co-inline-progress"
              role="status"
            >
              <div class="co-inline-progress-head">
                <span>
                  {{
                    modelRunningTask(model)!.download?.phase === "verifying"
                      ? t("models.verifyingIntegrity")
                      : t("models.downloadingPct", {
                          pct: downloadPct(modelRunningTask(model)!.progress),
                        })
                  }}
                </span>
                <span
                  v-if="modelRunningTask(model)!.download"
                  class="co-tabular co-muted co-model-dl-stats"
                >
                  <template
                    v-if="
                      modelRunningTask(model)!.download!.phase === 'verifying'
                    "
                  >
                    <span class="co-verify-badge is-compact">
                      <span class="co-verify-badge-dot" aria-hidden="true" />
                      <PhShieldCheck :size="12" weight="fill" aria-hidden="true" />
                      <span>{{ t("device.downloadVerifying") }}</span>
                    </span>
                    <span>
                      {{
                        bytes(modelRunningTask(model)!.download!.downloaded_bytes)
                      }}
                      /
                      {{ bytes(modelRunningTask(model)!.download!.total_bytes) }}
                    </span>
                    <span
                      v-if="modelRunningTask(model)!.download!.file_count > 1"
                    >
                      ·
                      {{
                        t("device.downloadVerifyingCount", {
                          done:
                            modelRunningTask(model)!.download!.completed_files ||
                            0,
                          total: modelRunningTask(model)!.download!.file_count,
                        })
                      }}
                    </span>
                  </template>
                  <template v-else>
                    <template
                      v-if="
                        modelRunningTask(model)!.download!.backend === 'xet' ||
                        modelRunningTask(model)!.download!.backend === 'mixed'
                      "
                    >
                      {{
                        modelRunningTask(model)!.download!.backend === "xet"
                          ? t("device.downloadBackendXet")
                          : t("device.downloadBackendMixed")
                      }}
                      ·
                    </template>
                    {{
                      downloadSpeedMib(
                        modelRunningTask(model)!.download!.speed_bps,
                      )
                    }}
                    MiB/s ·
                    {{
                      bytes(modelRunningTask(model)!.download!.downloaded_bytes)
                    }}
                    /
                    {{ bytes(modelRunningTask(model)!.download!.total_bytes) }}
                    <template
                      v-if="
                        (modelRunningTask(model)!.download!.active_files || 0) >
                          1 && modelRunningTask(model)!.download!.file_count > 1
                      "
                    >
                      ·
                      {{
                        t("device.downloadParallelBadge", {
                          active:
                            modelRunningTask(model)!.download!.active_files || 0,
                          done:
                            modelRunningTask(model)!.download!.completed_files ||
                            0,
                          total: modelRunningTask(model)!.download!.file_count,
                        })
                      }}
                    </template>
                    <template
                      v-if="
                        modelRunningTask(model)!.download!.eta_seconds !== null &&
                        Number.isFinite(
                          modelRunningTask(model)!.download!.eta_seconds,
                        )
                      "
                    >
                      {{
                        t("models.etaRemaining", {
                          eta: duration(
                            modelRunningTask(model)!.download!.eta_seconds,
                          ),
                        })
                      }}
                    </template>
                  </template>
                </span>
              </div>
              <AProgress
                :percent="downloadPct(modelRunningTask(model)!.progress)"
                size="small"
                status="active"
              />
            </div>

            <!-- Final-Stage Runtime Parameter Presets & Effect Preview -->
            <div
              v-if="configModelId === model.id && !modelAuxInfo(model).isAuxiliary"
              class="co-config-drawer co-model-config-drawer"
            >
              <RuntimeParamPresets
                :context-length="optsFor(model).context_length"
                :temperature="optsFor(model).temperature"
                :model-bytes="model.size"
                :target-gpu="liveGpuTarget || targetGpu"
                :runtime="state.runtime"
                :model-input="model"
                :engine="optsFor(model).engine"
                :speculative-mode="optsFor(model).speculative_mode"
                :kv-cache-mode="optsFor(model).kv_cache_mode"
                :parallel-slots="optsFor(model).parallel_slots"
                @update:context-length="(v) => setModelContextLength(model, v)"
                @update:temperature="(v) => setModelTemperature(model, v)"
                @update:engine="(v) => setModelEngine(model, v)"
                @update:speculative-mode="(v) => setModelSpeculativeMode(model, v)"
                @update:kv-cache-mode="(v) => setModelKvCacheMode(model, v)"
                @update:parallel-slots="(v) => setModelParallelSlots(model, v)"
              />

              <div class="co-config-actions">
                <AButton
                  v-if="isModelLoaded(model)"
                  type="primary"
                  size="small"
                  :disabled="!canColabOneLoadModel(model, state) || isBusy"
                  :loading="pendingModel?.id === model.id"
                  @click="loadModel(model)"
                >
                  {{ t("models.applyAndReload") }}
                </AButton>
                <AButton
                  v-else-if="model.downloaded"
                  type="primary"
                  size="small"
                  :disabled="!canColabOneLoadModel(model, state) || isBusy"
                  :loading="pendingModel?.id === model.id"
                  @click="loadModel(model)"
                >
                  <template #icon><PhPlay :size="13" weight="fill" /></template>
                  {{ t("models.loadVram") }}
                </AButton>
                <AButton
                  v-else
                  type="primary"
                  size="small"
                  :loading="pendingModel?.id === model.id"
                  :disabled="
                    !ready ||
                    !!blockingTask ||
                    isBusy ||
                    !!state.operation ||
                    !state.runtime.protocol
                  "
                  @click="downloadModel(model, true)"
                >
                  {{ t("models.downloadAndLoadWithParams") }}
                </AButton>
              </div>
            </div>
          </div>

          <!-- My Saved Community Repositories (unified beginner-friendly version picker) -->
          <div
            v-for="bm in filteredMyRepos"
            :key="bm.repo"
            class="co-model-row co-common-repo-row"
            :class="{ selected: expandedRepo === bm.repo }"
          >
            <div class="co-model-row-main">
              <div class="co-model-info">
                <div class="co-model-title-row">
                  <h3 class="co-model-name">
                    <ColabOneBrandIcon
                      v-if="resolveColabOneModelFamilyBrand(bm.repo)"
                      :name="resolveColabOneModelFamilyBrand(bm.repo)!"
                      :size="14"
                    />
                    <span>{{
                      bm.name || bm.repo.split("/").pop() || bm.repo
                    }}</span>
                  </h3>
                </div>
                <div class="co-model-sub">
                  <span>{{ bm.repo }}</span>
                  <template v-if="customRepoNote(bm.note)">
                    <span class="co-sep-dot">·</span>
                    <span>{{ customRepoNote(bm.note) }}</span>
                  </template>
                </div>
              </div>
              <div class="co-model-actions">
                <AButton
                  type="primary"
                  :ghost="expandedRepo === bm.repo"
                  size="small"
                  :aria-expanded="expandedRepo === bm.repo"
                  @click="toggleRepoVersions(bm.repo)"
                >
                  {{
                    expandedRepo === bm.repo
                      ? t("common.collapse")
                      : t("models.chooseVersion")
                  }}
                  <PhCaretDown v-if="expandedRepo === bm.repo" :size="12" />
                  <PhCaretRight v-else :size="12" />
                </AButton>
                <ColabOneTooltip :title="t('models.removeFromMine')">
                  <AButton
                    type="text"
                    size="small"
                    class="co-icon-btn"
                    :aria-label="
                      t('models.removeFromMineTarget', { name: bm.repo })
                    "
                    :disabled="isBusy"
                    @click="removeMyRepo(bm)"
                  >
                    <template #icon>
                      <PhPushPinSlash :size="15" />
                    </template>
                  </AButton>
                </ColabOneTooltip>
              </div>
            </div>

            <!-- Unified Beginner-Friendly Version Picker right inside "Mine" -->
            <div
              v-if="expandedRepo === bm.repo"
              class="co-repo-picker"
              :aria-label="t('models.selectVersionAria')"
            >
              <ModelVersionPicker
                :repo="bm.repo"
                :files="repoFiles"
                :companions="repoCompanions"
                :loading="repoFilesLoading"
                :error="repoFilesError"
                :action-error="repoInstallError"
                :modality="repoModality"
                :comfy-only="repoComfyOnly"
                :target-gpu="targetGpu"
                :runtime="state.runtime"
                :ready="ready"
                :disabled="
                  !!blockingTask || isBusy || !!state.operation || !state.runtime.protocol
                "
                :installing="repoInstalling"
                :installing-mode="repoInstallingMode"
                :selected-filename="repoSelectedFile"
                :context-length="repoContextLength"
                :temperature="repoTemperature"
                :engine="repoEngine"
                :speculative-mode="repoSpeculativeMode"
                :kv-cache-mode="repoKvCacheMode"
                :parallel-slots="repoParallelSlots"
                :show-save-button="false"
                :show-use-loaded="!!loadedModelForRepo(bm.repo)"
                :loaded-filename="loadedModelForRepo(bm.repo)?.files?.find((file) => file.path.endsWith('.gguf') || file.path.endsWith('.safetensors'))?.path"
                :saved-tag-for-file="(fn) => repoFileSavedTag(bm.repo, fn)"
                :file-disk-state="(fn) => repoFileDiskState(bm.repo, fn)"
                :download-disabled-reason="downloadDisabledReason"
                @update:selected-filename="(v) => { repoSelectedFile = v; repoInstallError = ''; }"
                @update:context-length="(v) => (repoContextLength = v)"
                @update:temperature="(v) => (repoTemperature = v)"
                @update:engine="(v) => (repoEngine = v)"
                @update:speculative-mode="(v) => (repoSpeculativeMode = v)"
                @update:kv-cache-mode="(v) => (repoKvCacheMode = v)"
                @update:parallel-slots="(v) => (repoParallelSlots = v)"
                @retry="toggleRepoVersions(bm.repo, true)"
                @install="installFromMyRepo"
                @use-loaded="closeDrawer"
                @switch-gpu="onGpuTargetChange"
                @go-comfyui="goComfyui"
              />
            </div>
          </div>
        </div>

        <!-- Empty State -->
        <div
          v-else
          class="co-empty-panel co-starter-empty"
        >
          <template v-if="search.trim()">
            <AEmpty
              :description="t('models.emptySearch', { query: search.trim() })"
            >
              <ASpace :size="8" wrap>
                <AButton size="small" @click="search = ''">
                  {{ t("models.clearSearch") }}
                </AButton>
                <AButton
                  type="primary"
                  size="small"
                  @click="searchInCommunity(search.trim())"
                >
                  {{ t("models.searchInCommunity", { query: search.trim() }) }}
                </AButton>
              </ASpace>
            </AEmpty>
          </template>
          <template v-else>
            <AEmpty :description="t('models.emptyMine')">
              <AButton
                type="primary"
                size="small"
                @click="onModelTabChange('hub')"
              >
                <template #icon><ColabOneBrandIcon name="huggingface" :size="14" /></template>
                {{ t("models.discoverInCommunity") }}
              </AButton>
            </AEmpty>
          </template>
        </div>
      </template>
    </div>

    <!-- Delete Remote Model File Confirmation -->
    <AModal
      :open="!!deleteTarget"
      :title="t('models.deleteModalTitle')"
      :width="460"
      :z-index="1050"
      :footer="null"
      centered
      @cancel="deleteTarget = null"
    >
      <div class="co-modal-stack">
        <p v-if="deleteTarget" class="co-muted co-modal-lead">
          {{ t("models.deleteModalDesc", { name: deleteTarget.name }) }}
        </p>
        <div class="co-modal-footer">
          <AButton @click="deleteTarget = null">{{ t("common.cancel") }}</AButton>
          <AButton
            type="primary"
            danger
            :loading="localBusy"
            :disabled="isBusy || !!task"
            @click="confirmDeleteModel"
          >
            {{ t("models.deleteFilesBtn") }}
          </AButton>
        </div>
      </div>
    </AModal>

    <template #footer>
      <div class="co-model-drawer-footer">
        <AButton
          class="co-model-drawer-close-btn"
          data-testid="model-drawer-close-btn"
          @click="closeDrawer"
        >
          {{ t("common.close") }}
        </AButton>
      </div>
    </template>
  </ADrawer>
</template>

<style scoped>
:global(.ant-drawer.co-model-drawer-root .ant-drawer-footer) {
  border-top: 1px solid var(--co-border-secondary);
  background: var(--co-elevated);
}

.co-model-drawer-footer {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;
  width: 100%;
}

.co-model-drawer-close-btn {
  flex-shrink: 0;
  white-space: nowrap;
}

@media (max-width: 680px) {
  .co-model-drawer-close-btn {
    height: 36px;
    padding-inline: 12px !important;
  }
}

.co-model-drawer-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.co-model-drawer-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-model-drawer-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}

/* Slim Active Model Strip */
.co-active-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--co-success-border);
  background: var(--co-success-bg);
  color: var(--co-text);
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}

.co-active-bar-info {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
  flex: 1 1 200px;
}

.co-active-bar-title {
  display: inline-flex;
  align-items: baseline;
  gap: 7px;
  min-width: 0;
  max-width: 100%;
}

.co-active-bar-title :deep(.ant-badge) {
  flex-shrink: 0;
}

.co-active-bar-name {
  min-width: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-active-bar-spec {
  font-size: 12px;
  color: var(--co-muted);
}

.co-subtle-hint {
  font-size: 13px;
  color: var(--co-muted);
  padding: 2px 0;
}

.co-gpu-hint-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
}

.co-gpu-hint-link {
  font-weight: 500;
  flex-shrink: 0;
}

/* 2-Entry Tabs + GPU Target Bar */
.co-model-tabs-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.co-model-tabs-bar :deep(.ant-tabs-nav) {
  margin-bottom: 0;
}

.co-tab-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  line-height: 1.2;
}

.co-tab-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9999px;
  font-size: 11px;
  font-weight: 600;
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-model-tabs-bar :deep(.ant-tabs-tab-active .co-tab-count) {
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

:root[data-theme="dark"]
  .co-model-tabs-bar
  :deep(.ant-tabs-tab-active .co-tab-count) {
  background: rgba(59, 130, 246, 0.24);
  color: var(--co-accent-strong);
}

.co-gpu-adapter-controls {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-gpu-adapter-label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--co-muted);
  white-space: nowrap;
}

.co-gpu-adapter-icon {
  color: var(--co-accent);
}

.co-gpu-target-select {
  min-width: 158px;
}

.co-gpu-opt-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
}

.co-gpu-opt-main {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-weight: 500;
  min-width: 0;
  overflow: hidden;
}

.co-gpu-opt-label {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-gpu-opt-sub {
  font-size: 11px;
  color: var(--co-muted);
  white-space: nowrap;
  flex-shrink: 0;
  max-width: 55%;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-only-runnable-check {
  font-size: 12px;
  color: var(--co-secondary-text);
  white-space: nowrap;
}

.co-list-toolbar {
  width: 100%;
}

.co-model-search {
  width: 100%;
}

.co-input-prefix {
  color: var(--co-muted);
}

/* Clean Model Rows */
.co-model-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  max-width: 100%;
}

.co-model-row {
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  color: var(--co-text);
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease,
    opacity 0.16s ease;
}

.co-model-row:hover {
  border-color: var(--co-border);
  box-shadow: var(--co-card-shadow);
}

.co-model-row.loaded {
  border-color: var(--co-success-border);
}

.co-model-row.downloading,
.co-model-row.loading,
.co-model-row.selected {
  border-color: var(--co-accent);
}

.co-model-row.is-overflow {
  opacity: 0.72;
}

.co-model-row.is-aux-invalid {
  border-color: var(--co-danger-border, rgba(207, 19, 34, 0.35));
}

.co-disk-warn {
  color: var(--co-warning-text);
  font-weight: 500;
}

.co-disk-danger {
  color: var(--co-danger-text, var(--co-danger, #cf1322));
  font-weight: 500;
}

.co-model-row-skeleton {
  background: var(--co-skeleton-card-bg);
  pointer-events: none;
}

.co-model-row-skeleton:hover {
  border-color: var(--co-border-secondary);
  box-shadow: none;
}

.co-model-sk-actions {
  gap: 6px;
}

.co-model-strip-skeleton {
  background: var(--co-skeleton-card-bg);
}

.co-model-row-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-width: 0;
}

.co-model-info {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  flex: 1;
}

.co-model-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
  max-width: 100%;
}

.co-model-name {
  margin: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-model-title-row .co-model-remote-pill,
.co-model-title-row .co-model-fit-pill {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 1.4;
  padding: 1px 7px;
  min-height: 20px;
  white-space: nowrap;
  flex-shrink: 0;
}

.co-model-sub {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-muted);
  overflow-wrap: anywhere;
}

.co-model-desc {
  color: var(--co-secondary-text);
  overflow-wrap: anywhere;
}

.co-model-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.co-icon-btn {
  color: var(--co-muted);
}

.co-icon-btn:hover,
.co-icon-btn.active {
  color: var(--co-accent);
}

.co-model-warning {
  padding: 6px 10px;
  border-radius: 6px;
}

.co-inline-progress {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding-top: 2px;
}

.co-inline-progress-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--co-secondary-text);
}

/* Inline Repo Version Picker */
.co-repo-picker {
  padding-top: 10px;
  border-top: 1px solid var(--co-border-secondary);
}

/* Optional Expandable Parameters */
.co-config-drawer {
  padding: 12px;
  border-radius: 10px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-text);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-config-actions {
  display: flex;
  justify-content: flex-end;
}

/* Empty State */
.co-empty-panel {
  padding: 28px 16px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}

.co-empty-panel :deep(.ant-empty),
.co-empty-panel :deep(.ant-empty-footer) {
  width: 100%;
  max-width: 100%;
  min-width: 0;
}

.co-empty-panel :deep(.ant-empty-description) {
  overflow-wrap: anywhere;
  word-break: break-word;
}

.co-empty-panel :deep(.ant-space) {
  max-width: 100%;
  justify-content: center;
}

.co-empty-panel :deep(.ant-space-item) {
  min-width: 0;
  max-width: 100%;
}

.co-empty-panel :deep(.ant-btn) {
  max-width: 100%;
  height: auto;
  min-height: 30px;
  padding-block: 5px;
  white-space: normal;
  line-height: 1.35;
  overflow-wrap: anywhere;
}

.co-empty-panel :deep(.ant-btn > span) {
  max-width: 100%;
  overflow-wrap: anywhere;
}

/* Delete Modal */
.co-modal-stack {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 4px;
}

.co-modal-lead {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.co-modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 4px;
}

@media (max-width: 680px) {
  .co-modal-footer {
    flex-wrap: nowrap;
    align-items: center;
  }

  .co-modal-footer > :first-child {
    flex-shrink: 0;
  }

  .co-modal-footer > :last-child {
    flex: 1 1 0;
    min-width: 0;
  }
}

@media (max-width: 640px) {
  .co-sep-dot {
    display: none;
  }

  .co-model-sub {
    column-gap: 10px;
  }

  .co-active-bar {
    flex-direction: column;
    align-items: stretch;
    padding: 12px;
  }

  .co-active-bar-info {
    flex: none;
    width: 100%;
  }

  .co-gpu-adapter-controls {
    width: 100%;
  }

  .co-gpu-target-select {
    flex: 1 1 160px;
    min-width: 0;
  }

  .co-model-row {
    padding: 12px;
  }

  .co-model-row-main {
    flex-wrap: wrap;
  }

  .co-model-actions {
    width: 100%;
    flex-wrap: wrap;
    justify-content: flex-end;
  }
}

.co-model-dl-stats {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

@media (max-width: 560px) {
  .co-only-runnable-check {
    white-space: normal;
  }
}
</style>

<style>
.co-gpu-target-dropdown {
  min-width: min(320px, calc(100vw - 24px)) !important;
}

@media (max-width: 560px) {
  body .ant-select-dropdown.co-gpu-target-dropdown .ant-select-item-option-content {
    white-space: normal;
  }

  body .ant-select-dropdown.co-gpu-target-dropdown .co-gpu-opt-row {
    flex-direction: column;
    align-items: flex-start;
    gap: 2px;
  }

  body .ant-select-dropdown.co-gpu-target-dropdown .co-gpu-opt-main {
    max-width: 100%;
  }

  body .ant-select-dropdown.co-gpu-target-dropdown .co-gpu-opt-sub {
    max-width: 100%;
    white-space: normal;
    line-height: 1.35;
  }
}
</style>
