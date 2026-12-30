<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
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
  PhArrowSquareOut,
  PhCaretDown,
  PhCaretRight,
  PhCheck,
  PhClock,
  PhClockCounterClockwise,
  PhCpu,
  PhCube,
  PhDownloadSimple,
  PhFloppyDisk,
  PhHeart,
  PhLock,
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
import { colabOneCommand, colabOneOpenURL } from "./api";
import { formatCountdownClock } from "./billing";
import { attachColabOneRightDrawerSwipe } from "./colabOneDrawerSwipe";
import { registerColabOneOverlayBack } from "./colabOneMobileHistory";
import { isColabOneReducedMotion } from "./colabOneMotion";
import {
  computeColabOneModelDrawerWidth,
  type ColabOneToastKind,
} from "./colabOneToast";
import {
  describeModelRemoteStatus,
  filterCommonModels,
  findColabOneModelLifecycleTask,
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
  colabOneModelQuantTag,
  type ColabOneEngineChoice,
  type ColabOneHubRepoMeta,
  type ColabOneKvCacheChoice,
  type ColabOneModelDeployOptions,
  type ColabOneSpeculativeChoice,
  type CommonRepo,
  type ModelSpec,
  type ColabOneSnapshot,
} from "./types";
import {
  areColabOneDeployOptionsEqual,
  buildColabOneDeploySpecChips,
  collectColabOneMyModelRepos,
  extractColabOneModelRepo,
  findColabOneRememberedRepoConfig,
  formatColabOneDeploySummaryLine,
  formatColabOneLastDeployGpuLabel,
  inferColabOneParamsBadge,
  isValidColabOneRepoSlug,
  resolveColabOneLastDeployedModel,
  resolveColabOneModelDeployOptions,
  resolveColabOneRepoCommunityMeta,
  sortColabOneMyModels,
  sortColabOneMyRepos,
  type ColabOneMyModelsSort,
  type ColabOneResolvedRepoCommunityMeta,
} from "./colabOneModelMemory";
import {
  recommendColabOneInferencePlan,
  type ColabOneEngineWarningAction,
} from "./colabOneEngineAdvisor";
import { colabOneLocaleCode, t, tb } from "./i18n";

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
  seenRemoteTask: boolean;
  unseenPolls: number;
} | null>(null);
const modelFeedback = ref("");
const modelFeedbackType = ref<"info" | "success" | "warning" | "error">("info");
const isSubmittingModel = computed(() =>
  Boolean(pendingModel.value && !pendingModel.value.accepted),
);
const hasPendingModelAction = computed(() => Boolean(pendingModel.value));
const isBusy = computed(
  () =>
    localBusy.value ||
    repoInstalling.value ||
    !!props.busy ||
    isSubmittingModel.value,
);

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

function updateModelFeedback(fromWatcher = false) {
  const pending = pendingModel.value;
  if (!pending?.accepted) return;
  if (props.state.runtime.state !== "ready") {
    pendingModel.value = null;
    return;
  }
  const remote = pending.taskId
    ? props.state.runtime.tasks?.find((task) => task.id === pending.taskId)
    : undefined;
  if (remote) {
    pending.seenRemoteTask = true;
    pending.unseenPolls = 0;
  }
  const finalizeSuccess = () => {
    const actual = props.state.runtime.active_options;
    const adjusted =
      actual?.context_length &&
      actual.context_length !== pending.context_length;
    if (!adjusted) {
      delete modelOptions.value[pending.id];
    }
    const summary = t("models.paramContextTempSummary", {
      ctx: Math.round((actual?.context_length || pending.context_length) / 1024),
      temp: (actual?.temperature ?? pending.temperature).toFixed(1),
    });
    setModelFeedback(
      t(adjusted ? "models.switchAdjusted" : "models.switchComplete", {
        name: pending.name,
      }) +
        " · " +
        summary,
      adjusted ? "warning" : "success",
    );
    pendingModel.value = null;
    emit("notify", modelFeedback.value);
  };
  if (remote?.state === "failed" || remote?.state === "cancelled") {
    setModelFeedback(
      remote.error
        ? tb(remote.error)
        : t(
            remote.state === "cancelled"
              ? "models.switchCancelled"
              : "status.failed",
          ),
      "error",
    );
    pendingModel.value = null;
  } else if (
    remote?.state === "completed" ||
    (!pending.taskId &&
      props.state.runtime.loaded_model === pending.id &&
      props.state.runtime.active_options?.context_length ===
        pending.context_length &&
      props.state.runtime.active_options?.temperature === pending.temperature &&
      (props.state.runtime.active_options?.engine || "auto") ===
        pending.engine &&
      (props.state.runtime.active_options?.speculative_mode || "auto") ===
        pending.speculative_mode &&
      (props.state.runtime.active_options?.kv_cache_mode || "auto") ===
        pending.kv_cache_mode &&
      (!props.state.runtime.capabilities?.includes("llm_multi_concurrency") ||
        (props.state.runtime.active_options?.parallel_slots ?? 0) ===
          pending.parallel_slots))
  ) {
    finalizeSuccess();
  } else if (remote?.message) {
    setModelFeedback(tb(remote.message));
  } else if (fromWatcher && pending.taskId && !remote) {
    if (pending.seenRemoteTask) {
      if (props.state.runtime.loaded_model === pending.id) {
        finalizeSuccess();
      } else {
        pendingModel.value = null;
      }
    } else {
      pending.unseenPolls += 1;
      if (pending.unseenPolls >= 3) {
        if (props.state.runtime.loaded_model === pending.id) {
          finalizeSuccess();
        } else {
          pendingModel.value = null;
        }
      }
    }
  }
}

watch(() => props.state.runtime, () => updateModelFeedback(true), { deep: true });

const hubBrowserRef = ref<InstanceType<typeof HubBrowser> | null>(null);

const search = ref("");
const mySort = ref<ColabOneMyModelsSort>("default");
const modelTab = ref<ModelLibraryTab>("common");
const liveRepoMeta = ref<Record<string, ColabOneHubRepoMeta>>({});
const loadingRepoKeys = ref<Record<string, boolean>>({});
const attemptedRepoMetaAt = ref<Record<string, number>>({});
let repoMetaReqGen = 0;
const deleteTarget = ref<ModelSpec | null>(null);
const modelOptions = ref<Record<string, ColabOneModelDeployOptions>>({});
const configModelId = ref("");
const savingModelOptsId = ref("");
const lastDeployConfigOpen = ref(false);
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
const repoPreferredFile = ref("");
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
      ++repoMetaReqGen;
      loadingRepoKeys.value = {};
      search.value = "";
      modelOptions.value = {};
      configModelId.value = "";
      lastDeployConfigOpen.value = false;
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
  (nextId, prevId) => {
    ++modelRequestId;
    pendingModel.value = null;
    setModelFeedback("");
    if (!props.open || (prevId && nextId && prevId !== nextId)) {
      modelOptions.value = {};
      configModelId.value = "";
      lastDeployConfigOpen.value = false;
    }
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
  repoPreferredFile.value = "";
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
    : findColabOneModelLifecycleTask(props.state.runtime.tasks, model.id);

const lastDeployed = computed(() =>
  resolveColabOneLastDeployedModel(props.state),
);
const lastDeployedId = computed(() => lastDeployed.value?.model.id || "");
const showLastDeployCard = computed(
  () => !props.loading && !activeVramModel.value && !!lastDeployed.value,
);
const lastDeploySpecChips = computed(() =>
  lastDeployed.value
    ? buildColabOneDeploySpecChips(lastDeployed.value.options)
    : [],
);
const lastDeployGpuLabel = computed(() =>
  formatColabOneLastDeployGpuLabel(lastDeployed.value?.deploy),
);
const lastDeployQuantTag = computed(() =>
  lastDeployed.value ? colabOneModelQuantTag(lastDeployed.value.model) : "",
);
const lastDeployDisabledReason = computed(() => {
  const item = lastDeployed.value;
  if (!item) return "";
  if (!ready.value) {
    return gpuStarting.value
      ? t("api.gpuStartingTooltip")
      : t("models.disabledStartGpu");
  }
  return item.model.downloaded
    ? loadDisabledReason.value
    : downloadDisabledReason.value;
});
const lastDeployIsRunning = computed(() => {
  const item = lastDeployed.value;
  if (!item) return false;
  if (pendingModel.value?.id === item.model.id) return true;
  if (props.state.runtime.state === "stopped") return false;
  return !!props.state.runtime.tasks?.some(
    (t) =>
      (t.state === "running" || t.state === "queued") &&
      (t.kind === "download" || t.kind === "load") &&
      t.model_id === item.model.id,
  );
});

const lastDeployFit = computed<ColabOneVramFit | null>(() => {
  const item = lastDeployed.value;
  if (!item || modelAuxInfo(item.model).isAuxiliary) return null;
  const gpu = targetGpu.value;
  const rt = gpu.id === "CURRENT" ? props.state.runtime : null;
  const rec = recommendColabOneInferencePlan(item.model, gpu, rt, {
    context_length: item.options.context_length,
    engine: item.options.engine,
    speculative_mode: item.options.speculative_mode,
    kv_cache_mode: item.options.kv_cache_mode,
    parallel_slots: item.options.parallel_slots,
  });
  const estMib =
    rec.memory.estimated_vram_mib > 0
      ? rec.memory.estimated_vram_mib
      : estimateColabOneModelVramMib(item.model, item.options.context_length);
  const hostTableGb =
    rec.memory.host_ple_mib > 0 ? rec.memory.host_ple_mib / 1024 : 0;
  return estMib > 0
    ? evaluateColabOneVramFit(estMib, gpu, false, hostTableGb)
    : null;
});

const lastDeployDiskFit = computed<ColabOneTargetDiskFit | null>(() => {
  const item = lastDeployed.value;
  if (!item || modelAuxInfo(item.model).isAuxiliary) return null;
  return modelDiskFitForTarget(item.model);
});

const myModels = computed(() =>
  filterCommonModels(
    props.state.models,
    "",
    props.state.runtime,
    lastDeployedId.value,
  ),
);
const myTotal = computed(
  () => myModels.value.length + (props.state.common_repos?.length || 0),
);

const filtered = computed(() =>
  sortColabOneMyModels(
    filterCommonModels(
      props.state.models,
      search.value,
      props.state.runtime,
      lastDeployedId.value,
    ),
    props.state.runtime,
    mySort.value,
    (repo) => communityMetaForRepo(repo),
  ),
);

const filteredMyRepos = computed<CommonRepo[]>(() => {
  const q = search.value.trim().toLowerCase();
  const matched = (props.state.common_repos || []).filter((bm) =>
    (bm.name + " " + bm.repo + " " + (bm.note || "")).toLowerCase().includes(q),
  );
  return sortColabOneMyRepos(matched, mySort.value, (repo, bm) =>
    communityMetaForRepo(repo, bm),
  );
});

const myTrackedRepos = computed(() =>
  collectColabOneMyModelRepos(
    myModels.value,
    props.state.common_repos,
    lastDeployed.value?.deploy,
    lastDeployed.value?.model,
  ),
);

const myTrackedReposKey = computed(() =>
  myTrackedRepos.value
    .map((r) => r.toLowerCase())
    .sort()
    .join("|"),
);

const commonRepoFallbackByKey = computed(() => {
  const map = new Map<string, CommonRepo>();
  for (const bm of props.state.common_repos || []) {
    const key = bm.repo.trim().toLowerCase();
    if (key && !map.has(key)) {
      map.set(key, bm);
    }
  }
  return map;
});

function communityMetaForRepo(
  repo: string,
  fallbackRepo?: Pick<CommonRepo, "repo" | "downloads" | "likes"> | null,
): ColabOneResolvedRepoCommunityMeta | null {
  const cleanKey = (repo || "").trim().replace(/^\/+|\/+$/g, "").toLowerCase();
  const fb = fallbackRepo ?? (cleanKey ? commonRepoFallbackByKey.value.get(cleanKey) : undefined);
  return resolveColabOneRepoCommunityMeta(
    repo,
    props.state.hub_repo_meta,
    liveRepoMeta.value,
    fb,
  );
}

function modelRepoSlug(model: ModelSpec): string {
  return extractColabOneModelRepo(model);
}

const communityMetaByModelId = computed(() => {
  const map = new Map<string, ColabOneResolvedRepoCommunityMeta | null>();
  for (const model of filtered.value) {
    const repo = modelRepoSlug(model);
    map.set(model.id, repo ? communityMetaForRepo(repo) : null);
  }
  if (lastDeployed.value && !map.has(lastDeployed.value.model.id)) {
    const repo = modelRepoSlug(lastDeployed.value.model);
    map.set(lastDeployed.value.model.id, repo ? communityMetaForRepo(repo) : null);
  }
  return map;
});

const communityMetaByRepoKey = computed(() => {
  const map = new Map<string, ColabOneResolvedRepoCommunityMeta | null>();
  for (const bm of filteredMyRepos.value) {
    const key = bm.repo.trim().toLowerCase();
    map.set(key, communityMetaForRepo(bm.repo, bm));
  }
  return map;
});

const repoSummaryByKey = computed(() => {
  const map = new Map<string, ReturnType<typeof repoRemoteSummary>>();
  for (const bm of filteredMyRepos.value) {
    const key = bm.repo.trim().toLowerCase();
    map.set(key, repoRemoteSummary(bm.repo, props.state.models, props.state.runtime));
  }
  return map;
});

function communityMetaForModel(
  model: ModelSpec,
): ColabOneResolvedRepoCommunityMeta | null {
  if (communityMetaByModelId.value.has(model.id)) {
    return communityMetaByModelId.value.get(model.id) ?? null;
  }
  const repo = modelRepoSlug(model);
  return repo ? communityMetaForRepo(repo) : null;
}

function cachedCommonRepoMeta(bm: CommonRepo): ColabOneResolvedRepoCommunityMeta | null {
  const key = bm.repo.trim().toLowerCase();
  if (communityMetaByRepoKey.value.has(key)) {
    return communityMetaByRepoKey.value.get(key) ?? null;
  }
  return communityMetaForRepo(bm.repo, bm);
}

function cachedCommonRepoSummary(bm: CommonRepo) {
  const key = bm.repo.trim().toLowerCase();
  return (
    repoSummaryByKey.value.get(key) ||
    repoRemoteSummary(bm.repo, props.state.models, props.state.runtime)
  );
}

function isRepoMetaLoading(repo: string): boolean {
  const key = (repo || "").trim().replace(/^\/+|\/+$/g, "").toLowerCase();
  return !!loadingRepoKeys.value[key];
}

function modelParamsTag(model: ModelSpec): string {
  return (
    communityMetaForModel(model)?.params ||
    inferColabOneParamsBadge(model.name) ||
    inferColabOneParamsBadge(modelRepoSlug(model))
  );
}

const lastDeployCommunityMeta = computed(() =>
  lastDeployed.value
    ? communityMetaForModel(lastDeployed.value.model)
    : null,
);

function onMySortChange(raw: unknown) {
  const val = String(raw || "default");
  if (
    val === "default" ||
    val === "downloads" ||
    val === "likes" ||
    val === "updated"
  ) {
    mySort.value = val;
  }
}

async function openRepoHome(repo: string) {
  const clean = (repo || "").trim().replace(/^\/+|\/+$/g, "");
  if (!isValidColabOneRepoSlug(clean)) return;
  try {
    await colabOneOpenURL(`https://huggingface.co/${clean}`);
  } catch (e) {
    emit("error", String(e));
  }
}

const HUB_REPO_META_STALE_SECONDS = 15 * 60;
const HUB_REPO_META_RETRY_COOLDOWN_SECONDS = 5 * 60;

async function refreshMyRepoMeta() {
  if (!props.open || modelTab.value !== "common") return;
  const repos = myTrackedRepos.value;
  if (!repos.length) return;
  const nowSec = Date.now() / 1000;
  const pendingRepos = repos.filter((repo) => {
    const key = repo.toLowerCase();
    const meta = communityMetaForRepo(repo);
    const isFresh =
      !!meta &&
      meta.hasStats &&
      meta.fetchedAt > 0 &&
      nowSec - meta.fetchedAt < HUB_REPO_META_STALE_SECONDS;
    if (isFresh) return false;
    const lastAttempt = attemptedRepoMetaAt.value[key] || 0;
    if (lastAttempt > 0 && nowSec - lastAttempt < HUB_REPO_META_RETRY_COOLDOWN_SECONDS) {
      return false;
    }
    return true;
  });
  if (!pendingRepos.length) return;

  const gen = ++repoMetaReqGen;
  const nextLoading: Record<string, boolean> = {};
  for (const r of pendingRepos) {
    nextLoading[r.toLowerCase()] = true;
  }
  loadingRepoKeys.value = nextLoading;
  try {
    const res = await colabOneCommand<{
      items?: Record<string, ColabOneHubRepoMeta>;
      fetched?: number;
    }>("hub.repos_meta", { repos: pendingRepos });
    if (gen !== repoMetaReqGen) return;
    const stamp = Date.now() / 1000;
    const nextAttempted = { ...attemptedRepoMetaAt.value };
    for (const r of pendingRepos) {
      nextAttempted[r.toLowerCase()] = stamp;
    }
    attemptedRepoMetaAt.value = nextAttempted;
    if (res?.items && typeof res.items === "object") {
      liveRepoMeta.value = {
        ...liveRepoMeta.value,
        ...res.items,
      };
    }
    if ((res?.fetched || 0) > 0) {
      emit("sync");
    }
  } catch {
    if (gen === repoMetaReqGen) {
      const stamp = Date.now() / 1000;
      const nextAttempted = { ...attemptedRepoMetaAt.value };
      for (const r of pendingRepos) {
        nextAttempted[r.toLowerCase()] = stamp;
      }
      attemptedRepoMetaAt.value = nextAttempted;
    }
  } finally {
    if (gen === repoMetaReqGen) {
      loadingRepoKeys.value = {};
    }
  }
}

watch(
  [() => props.open, modelTab, myTrackedReposKey],
  ([isOpen, tab]) => {
    if (isOpen && tab === "common") {
      void refreshMyRepoMeta();
    }
  },
  { immediate: true },
);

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

function baselineModelOpts(model: ModelSpec): ColabOneModelDeployOptions {
  const active = isModelLoaded(model)
    ? props.state.runtime.active_options
    : undefined;
  return resolveColabOneModelDeployOptions(model, active);
}

function effectiveModelOpts(model: ModelSpec): ColabOneModelDeployOptions {
  const active = isModelLoaded(model)
    ? props.state.runtime.active_options
    : undefined;
  return resolveColabOneModelDeployOptions(
    model,
    active,
    modelOptions.value[model.id],
  );
}

function modelSavedSummary(model: ModelSpec): string {
  if (!model.saved_options) return "";
  return formatColabOneDeploySummaryLine(
    resolveColabOneModelDeployOptions(model),
  );
}

function savedModelOptsBaseline(model: ModelSpec): ColabOneModelDeployOptions {
  return resolveColabOneModelDeployOptions(model, null);
}

function modelDraftDirty(model: ModelSpec): boolean {
  const draft = modelOptions.value[model.id];
  if (!draft) return false;
  return !areColabOneDeployOptionsEqual(draft, savedModelOptsBaseline(model));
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

interface ColabOneCardVramNotice {
  type: "info" | "warning";
  message: string;
  action?: ColabOneEngineWarningAction;
  secondaryAction?: ColabOneEngineWarningAction;
}

function computeVramNotice(
  model: ModelSpec,
): ColabOneCardVramNotice | null {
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
  const opts = effectiveModelOpts(model);
  const ctx = opts.context_length;
  const rec =
    liveGpuTarget.value.id === targetGpu.value.id && modelRecById.value.has(model.id)
      ? modelRecById.value.get(model.id)!
      : recommendColabOneInferencePlan(
          model,
          liveGpuTarget.value,
          props.state.runtime,
          {
            context_length: ctx,
            engine: opts.engine,
            speculative_mode: opts.speculative_mode,
            kv_cache_mode: opts.kv_cache_mode,
            parallel_slots: opts.parallel_slots,
          },
        );
  const cardGuardrailWarn =
    rec.warnings.find((w) => w.code === "llama_parallel_kv_overflow") ??
    rec.warnings.find((w) => w.code === "llama_mtp_offload_thrash");
  if (cardGuardrailWarn) {
    return {
      type: "warning",
      message: cardGuardrailWarn.message,
      action: cardGuardrailWarn.action,
      secondaryAction: cardGuardrailWarn.secondary_action,
    };
  }
  const needMib =
    rec.memory.estimated_vram_mib > 0
      ? rec.memory.estimated_vram_mib
      : estimateColabOneModelVramMib(model, ctx);
  const hostTableGb =
    rec.memory.host_ple_mib > 0 ? rec.memory.host_ple_mib / 1024 : 0;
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
  const map = new Map<string, ColabOneCardVramNotice | null>();
  for (const model of filtered.value) {
    map.set(model.id, computeVramNotice(model));
  }
  return map;
});

function vramNotice(
  model: ModelSpec,
): ColabOneCardVramNotice | null {
  if (vramNoticeById.value.has(model.id)) {
    return vramNoticeById.value.get(model.id) ?? null;
  }
  return computeVramNotice(model);
}

function applyCardWarningAction(
  model: ModelSpec,
  action?: ColabOneEngineWarningAction,
) {
  if (!action || isBusy.value || savingModelOptsId.value) return;
  const opts = optsFor(model);
  if (action.engine) {
    opts.engine = action.engine;
    if (action.engine === "strata") {
      if (opts.speculative_mode === "dflash2" || opts.speculative_mode === "mtp") {
        opts.speculative_mode = "auto";
      }
      if (
        opts.kv_cache_mode === "seal4" ||
        opts.kv_cache_mode === "seal3" ||
        opts.kv_cache_mode === "seal2"
      ) {
        opts.kv_cache_mode = "auto";
      }
      if (opts.parallel_slots > 1) {
        opts.parallel_slots = 0;
      }
    } else if (action.engine === "llama_cpp") {
      if (opts.speculative_mode === "dflash2") {
        opts.speculative_mode = "auto";
      }
      if (
        opts.kv_cache_mode === "seal4" ||
        opts.kv_cache_mode === "seal3" ||
        opts.kv_cache_mode === "seal2"
      ) {
        opts.kv_cache_mode = "auto";
      }
      if (opts.parallel_slots > 32) {
        opts.parallel_slots = 0;
      }
    }
  }
  if (action.speculative_mode) opts.speculative_mode = action.speculative_mode;
  if (action.kv_cache_mode) opts.kv_cache_mode = action.kv_cache_mode;
  if (action.context_length) opts.context_length = action.context_length;
  if (action.parallel_slots !== undefined) {
    const n = Number(action.parallel_slots);
    opts.parallel_slots = Number.isFinite(n)
      ? Math.max(0, Math.min(64, Math.round(n)))
      : 0;
  }
  void saveModelOptions(model);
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

function loadedFilenameForRepo(repo: string): string | undefined {
  return loadedModelForRepo(repo)?.files?.find((file) => {
    const low = file.path.toLowerCase();
    return low.endsWith(".gguf") || low.endsWith(".safetensors");
  })?.path;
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
  if (blockingTask.value || hasPendingModelAction.value) {
    return t("models.disabledWaitTask");
  }
  if (!props.state.runtime.protocol) return t("models.disabledSyncingRemote");
  return "";
});

const loadDisabledReason = computed(() => {
  if (!ready.value) return t("models.disabledStartGpu");
  if (props.state.operation) return tb(props.state.operation.title);
  if (blockingTask.value || hasPendingModelAction.value) {
    return t("models.disabledWaitTask");
  }
  return "";
});

const unloadDisabledReason = computed(() => {
  if (!ready.value) {
    return gpuStarting.value
      ? t("api.gpuStartingTooltip")
      : t("models.disabledStartGpu");
  }
  if (props.state.operation) return tb(props.state.operation.title);
  if (task.value) return t("models.disabledWaitTask");
  if (isBusy.value) return t("common.submitting");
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

function scrollDrawerBodyToTop() {
  if (typeof document === "undefined") return;
  const body = document.querySelector<HTMLElement>(
    ".co-model-drawer-root .ant-drawer-body",
  );
  if (body) body.scrollTop = 0;
}

function onModelTabChange(raw: unknown) {
  hubTargetQuery.value = "";
  const nextTab: ModelLibraryTab = raw === "hub" ? "hub" : "common";
  modelTab.value = nextTab;
  if (nextTab !== "common") {
    configModelId.value = "";
    resetRepoPicker();
  }
  void nextTick(scrollDrawerBodyToTop);
}

function searchInCommunity(keyword: string) {
  hubTargetQuery.value = keyword;
  modelTab.value = "hub";
  void nextTick(scrollDrawerBodyToTop);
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
  repoPreferredFile.value = "";
  repoFilesError.value = "";
  repoInstallError.value = "";
  const rememberedRepo = findColabOneRememberedRepoConfig(props.state, repo);
  repoPreferredFile.value = rememberedRepo?.filename || "";
  repoContextLength.value = rememberedRepo?.options.context_length ?? 8192;
  repoTemperature.value = rememberedRepo?.options.temperature ?? 0.7;
  repoEngine.value = rememberedRepo?.options.engine ?? "auto";
  repoSpeculativeMode.value = rememberedRepo?.options.speculative_mode ?? "auto";
  repoKvCacheMode.value = rememberedRepo?.options.kv_cache_mode ?? "auto";
  repoParallelSlots.value = rememberedRepo?.options.parallel_slots ?? 0;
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
    if (gen === repoFileGen) {
      repoInstallError.value = String(e);
    } else {
      emit("error", String(e));
    }
  } finally {
    repoInstalling.value = false;
    repoInstallingMode.value = "";
  }
}

function optsFor(model: ModelSpec): ColabOneModelDeployOptions {
  let entry = modelOptions.value[model.id];
  if (!entry) {
    entry = baselineModelOpts(model);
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
  if (!isModelLoaded(model)) return false;
  return !areColabOneDeployOptionsEqual(optsFor(model), baselineModelOpts(model));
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

async function loadModel(
  model: ModelSpec,
  download = false,
  explicitOpts?: ColabOneModelDeployOptions,
) {
  if (modelAuxInfo(model).isAuxiliary) return;
  if (isBusy.value || loadDisabledReason.value ||
    (!download && !canColabOneLoadModel(model, props.state)) ||
    (download && !props.state.runtime.protocol)) return;
  const opts = explicitOpts ? { ...explicitOpts } : optsFor(model);
  modelOptions.value[model.id] = { ...opts };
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
  pendingModel.value = {
    id: model.id,
    name: model.name,
    ...opts,
    taskId: "",
    accepted: false,
    seenRemoteTask: false,
    unseenPolls: 0,
  };
  setModelFeedback(t("models.switchSubmitting", { name: model.name, ctx: Math.round(opts.context_length / 1024), temp: opts.temperature.toFixed(1) }));
  try {
    const res = await colabOneCommand(download ? "model.download" : "model.load", payload);
    if (requestId !== modelRequestId || !pendingModel.value) return;
    pendingModel.value.taskId = res?.id || "";
    pendingModel.value.accepted = true;
    if (res?.message) setModelFeedback(tb(res.message));
    emit("sync");
    updateModelFeedback(false);
  } catch (error) {
    if (requestId !== modelRequestId) return;
    pendingModel.value = null;
    setModelFeedback(tb(String(error)), "error");
    emit("error", String(error));
  }
}

async function saveModelOptions(model: ModelSpec) {
  if (
    savingModelOptsId.value ||
    localBusy.value ||
    modelAuxInfo(model).isAuxiliary
  ) {
    return;
  }
  const opts = optsFor(model);
  savingModelOptsId.value = model.id;
  try {
    await colabOneCommand("model.options.save", {
      id: model.id,
      context_length: opts.context_length,
      temperature: opts.temperature,
      engine: opts.engine,
      speculative_mode: opts.speculative_mode,
      kv_cache_mode: opts.kv_cache_mode,
      parallel_slots: opts.parallel_slots,
    });
    emit("sync");
    emit("notify", t("models.toastSavedParams"));
  } catch (e) {
    emit("error", String(e));
  } finally {
    savingModelOptsId.value = "";
  }
}

async function redeployLastModel() {
  const item = lastDeployed.value;
  if (!item) return;
  lastDeployConfigOpen.value = false;
  const opts = { ...item.options };
  await loadModel(item.model, !item.model.downloaded, opts);
}

async function editLastDeployParams() {
  const item = lastDeployed.value;
  if (!item) return;
  const inMine = myModels.value.some((m) => m.id === item.model.id);
  if (!inMine) {
    if (lastDeployConfigOpen.value) {
      lastDeployConfigOpen.value = false;
      return;
    }
    modelOptions.value[item.model.id] = { ...item.options };
    lastDeployConfigOpen.value = true;
    return;
  }
  modelOptions.value[item.model.id] = { ...item.options };
  lastDeployConfigOpen.value = false;
  modelTab.value = "common";
  if (
    search.value.trim() &&
    !filtered.value.some((m) => m.id === item.model.id)
  ) {
    search.value = "";
  }
  configModelId.value = item.model.id;
  await nextTick();
  if (typeof document !== "undefined") {
    const safeId =
      typeof CSS !== "undefined" && typeof CSS.escape === "function"
        ? CSS.escape(item.model.id)
        : item.model.id.replace(/["\\]/g, "\\$&");
    const el = document.querySelector<HTMLElement>(
      `[data-co-model-id="${safeId}"]`,
    );
    el?.scrollIntoView({
      behavior: isColabOneReducedMotion() ? "auto" : "smooth",
      block: "nearest",
    });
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
  void nextTick(scrollDrawerBodyToTop);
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
    if (e.defaultPrevented || e.isComposing || e.keyCode === 229) {
      return;
    }
    if (hasVisiblePopupOverlay()) {
      return;
    }
    if (!deleteTarget.value && hasVisibleForegroundModal()) {
      return;
    }
    if (typeof document !== "undefined") {
      const activeEl = document.activeElement;
      if (
        activeEl instanceof HTMLInputElement &&
        activeEl.type === "search" &&
        activeEl.closest(".co-model-drawer-root") &&
        activeEl.value.length > 0
      ) {
        return;
      }
    }
    e.stopImmediatePropagation();
    if (deleteTarget.value) {
      deleteTarget.value = null;
    } else if (lastDeployConfigOpen.value) {
      lastDeployConfigOpen.value = false;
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
  ++repoMetaReqGen;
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
          <ColabOneTooltip :title="unloadDisabledReason">
            <AButton
              size="small"
              :disabled="!ready || !!task || isBusy || !!state.operation"
              @click="unloadModel"
            >
              {{ t("models.unload") }}
            </AButton>
          </ColabOneTooltip>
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

      <!-- Last Deployed Model & Configuration Quick-Redeploy Card -->
      <div
        v-if="showLastDeployCard && lastDeployed"
        class="co-last-deploy-card"
        data-testid="model-drawer-last-deploy"
      >
        <div class="co-last-deploy-main">
          <div class="co-last-deploy-info">
            <div class="co-last-deploy-eyebrow-row">
              <span class="co-last-deploy-eyebrow">
                <PhClockCounterClockwise
                  :size="13"
                  weight="bold"
                  aria-hidden="true"
                />
                <span>{{ t("models.lastDeployEyebrow") }}</span>
              </span>
              <ATag
                v-if="lastDeployGpuLabel"
                :bordered="false"
                class="co-last-deploy-meta-pill co-tabular"
              >
                {{ t("models.lastDeployGpuTag", { gpu: lastDeployGpuLabel }) }}
              </ATag>
              <ATag
                v-if="
                  lastDeployed.model.downloaded &&
                  state.runtime.state !== 'stopped'
                "
                color="blue"
                :bordered="false"
                class="co-last-deploy-meta-pill"
              >
                {{ t("models.badgeDownloaded") }}
              </ATag>
              <template v-if="lastDeployCommunityMeta?.hasStats">
                <ColabOneTooltip :title="t('models.statDownloadsTooltip')">
                  <span class="co-community-stat co-tabular">
                    <PhDownloadSimple :size="11" />
                    {{
                      lastDeployCommunityMeta.downloads.toLocaleString(
                        colabOneLocaleCode,
                      )
                    }}
                  </span>
                </ColabOneTooltip>
                <ColabOneTooltip :title="t('models.statLikesTooltip')">
                  <span class="co-community-stat co-tabular">
                    <PhHeart :size="11" />
                    {{
                      lastDeployCommunityMeta.likes.toLocaleString(
                        colabOneLocaleCode,
                      )
                    }}
                  </span>
                </ColabOneTooltip>
              </template>
            </div>

            <div class="co-last-deploy-title-row">
              <strong class="co-last-deploy-name">
                <ColabOneBrandIcon
                  v-if="
                    resolveColabOneModelFamilyBrand(
                      lastDeployed.model.repo ||
                        lastDeployed.model.files?.[0]?.repo ||
                        lastDeployed.model.name,
                    )
                  "
                  :name="
                    resolveColabOneModelFamilyBrand(
                      lastDeployed.model.repo ||
                        lastDeployed.model.files?.[0]?.repo ||
                        lastDeployed.model.name,
                    )!
                  "
                  :size="14"
                />
                <span>{{ lastDeployed.model.name }}</span>
              </strong>
              <ATag
                v-if="lastDeployQuantTag"
                :bordered="false"
                class="co-last-deploy-spec-pill co-mono"
              >
                {{ lastDeployQuantTag }}
              </ATag>
              <ATag
                v-if="lastDeployFit"
                :color="modelFitTagColor(lastDeployFit)"
                :bordered="false"
                class="co-last-deploy-spec-pill"
              >
                {{ lastDeployFit.label }}
              </ATag>
              <ATag
                v-if="lastDeployDiskFit?.label"
                :color="modelDiskTagColor(lastDeployDiskFit)"
                :bordered="false"
                class="co-last-deploy-spec-pill"
              >
                {{ lastDeployDiskFit.label }}
              </ATag>
            </div>

            <div class="co-last-deploy-specs co-tabular">
              <ATag
                v-for="chip in lastDeploySpecChips"
                :key="chip.key"
                :color="chip.color"
                :bordered="false"
                class="co-last-deploy-spec-pill"
                :class="{ 'co-mono': chip.mono }"
              >
                {{ chip.label }}
              </ATag>
            </div>
          </div>

          <div class="co-last-deploy-actions">
            <ColabOneTooltip :title="lastDeployDisabledReason">
              <AButton
                type="primary"
                size="small"
                data-testid="model-drawer-redeploy-last-btn"
                :loading="lastDeployIsRunning"
                :disabled="
                  !!lastDeployDisabledReason ||
                  isBusy ||
                  (lastDeployed.model.downloaded
                    ? !canColabOneLoadModel(lastDeployed.model, state)
                    : !ready ||
                      !!blockingTask ||
                      !!state.operation ||
                      !state.runtime.protocol)
                "
                @click="redeployLastModel"
              >
                <template #icon><PhPlay :size="13" weight="fill" /></template>
                {{
                  ready && lastDeployed.model.downloaded
                    ? t("models.redeployLastLoadBtn")
                    : t("models.redeployLastBtn")
                }}
              </AButton>
            </ColabOneTooltip>
            <ColabOneTooltip :title="t('models.editLastParamsTooltip')">
              <AButton
                size="small"
                class="co-icon-btn"
                :class="{ active: lastDeployConfigOpen }"
                :aria-label="t('models.editLastParamsTooltip')"
                :disabled="isBusy"
                @click="editLastDeployParams"
              >
                <template #icon><PhSlidersHorizontal :size="15" /></template>
              </AButton>
            </ColabOneTooltip>
          </div>
        </div>

        <div
          v-if="lastDeployConfigOpen"
          class="co-config-drawer co-model-config-drawer"
        >
          <RuntimeParamPresets
            :context-length="optsFor(lastDeployed.model).context_length"
            :temperature="optsFor(lastDeployed.model).temperature"
            :model-bytes="lastDeployed.model.size"
            :target-gpu="liveGpuTarget || targetGpu"
            :runtime="state.runtime"
            :model-input="lastDeployed.model"
            :engine="optsFor(lastDeployed.model).engine"
            :speculative-mode="optsFor(lastDeployed.model).speculative_mode"
            :kv-cache-mode="optsFor(lastDeployed.model).kv_cache_mode"
            :parallel-slots="optsFor(lastDeployed.model).parallel_slots"
            @update:context-length="
              (v) => setModelContextLength(lastDeployed!.model, v)
            "
            @update:temperature="
              (v) => setModelTemperature(lastDeployed!.model, v)
            "
            @update:engine="(v) => setModelEngine(lastDeployed!.model, v)"
            @update:speculative-mode="
              (v) => setModelSpeculativeMode(lastDeployed!.model, v)
            "
            @update:kv-cache-mode="
              (v) => setModelKvCacheMode(lastDeployed!.model, v)
            "
            @update:parallel-slots="
              (v) => setModelParallelSlots(lastDeployed!.model, v)
            "
          />
          <div class="co-config-actions">
            <AButton
              v-if="modelDraftDirty(lastDeployed.model)"
              size="small"
              :loading="savingModelOptsId === lastDeployed.model.id"
              :disabled="isBusy || !!savingModelOptsId"
              @click="saveModelOptions(lastDeployed.model)"
            >
              <template #icon><PhFloppyDisk :size="13" /></template>
              {{ t("models.saveParamsBtn") }}
            </AButton>
            <ColabOneTooltip
              v-if="lastDeployed.model.downloaded"
              :title="loadDisabledReason"
            >
              <AButton
                type="primary"
                size="small"
                :disabled="
                  !canColabOneLoadModel(lastDeployed.model, state) ||
                  isBusy ||
                  hasPendingModelAction
                "
                :loading="pendingModel?.id === lastDeployed.model.id"
                @click="loadModel(lastDeployed.model)"
              >
                <template #icon><PhPlay :size="13" weight="fill" /></template>
                {{ t("models.loadVram") }}
              </AButton>
            </ColabOneTooltip>
            <ColabOneTooltip v-else :title="downloadDisabledReason">
              <AButton
                type="primary"
                size="small"
                :loading="pendingModel?.id === lastDeployed.model.id"
                :disabled="
                  !ready ||
                  !!blockingTask ||
                  hasPendingModelAction ||
                  isBusy ||
                  !!state.operation ||
                  !state.runtime.protocol
                "
                @click="downloadModel(lastDeployed.model, true)"
              >
                {{ t("models.downloadAndLoadWithParams") }}
              </AButton>
            </ColabOneTooltip>
          </div>
        </div>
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
        ref="hubBrowserRef"
        :ready="ready"
        :disabled="
          !!blockingTask ||
          hasPendingModelAction ||
          isBusy ||
          !!state.operation ||
          !state.runtime.protocol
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
        @error="(msg) => emit('error', msg)"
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
          <ASelect
            :value="mySort"
            :aria-label="t('models.mySortAria')"
            class="co-my-sort-select"
            :dropdown-match-select-width="false"
            @change="onMySortChange"
          >
            <ASelectOption value="default">{{
              t("models.mySortDefault")
            }}</ASelectOption>
            <ASelectOption value="downloads">{{
              t("models.hubSortDownloads")
            }}</ASelectOption>
            <ASelectOption value="likes">{{
              t("models.mySortLikes")
            }}</ASelectOption>
            <ASelectOption value="updated">{{
              t("models.hubSortUpdated")
            }}</ASelectOption>
          </ASelect>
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
            :data-co-model-id="model.id"
            class="co-model-row co-model-card"
            :class="{
              loaded: isModelLoaded(model),
              downloading: modelRunningTask(model)?.kind === 'download',
              loading: modelRunningTask(model)?.kind === 'load',
              'is-last-deployed':
                !isModelLoaded(model) && model.id === lastDeployedId,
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
                    v-if="modelParamsTag(model)"
                    :bordered="false"
                    class="co-model-param-pill"
                  >
                    {{ modelParamsTag(model) }}
                  </ATag>
                  <ATag
                    v-if="communityMetaForModel(model)?.gated"
                    color="orange"
                    :bordered="false"
                    class="co-model-fit-pill"
                  >
                    <PhLock :size="11" />
                    <span>{{ t("models.hubGatedTag") }}</span>
                  </ATag>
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
                    v-if="!isModelLoaded(model) && model.id === lastDeployedId"
                    color="purple"
                    :bordered="false"
                    class="co-model-fit-pill"
                  >
                    {{ t("models.badgeLastDeployed") }}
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

                <div
                  v-if="modelRepoSlug(model)"
                  class="co-model-community-row co-tabular"
                  data-testid="model-community-meta"
                >
                  <ColabOneTooltip :title="t('models.openRepoTooltip')">
                    <button
                      type="button"
                      class="co-repo-source-link"
                      @click="openRepoHome(modelRepoSlug(model))"
                    >
                      <span>{{ modelRepoSlug(model) }}</span>
                      <PhArrowSquareOut :size="11" aria-hidden="true" />
                    </button>
                  </ColabOneTooltip>
                  <template v-if="communityMetaForModel(model)?.hasStats">
                    <span class="co-sep-dot">·</span>
                    <ColabOneTooltip :title="t('models.statDownloadsTooltip')">
                      <span class="co-community-stat">
                        <PhDownloadSimple :size="12" aria-hidden="true" />
                        {{
                          communityMetaForModel(model)!.downloads.toLocaleString(
                            colabOneLocaleCode,
                          )
                        }}
                      </span>
                    </ColabOneTooltip>
                    <span class="co-sep-dot">·</span>
                    <ColabOneTooltip :title="t('models.statLikesTooltip')">
                      <span class="co-community-stat">
                        <PhHeart :size="12" aria-hidden="true" />
                        {{
                          communityMetaForModel(model)!.likes.toLocaleString(
                            colabOneLocaleCode,
                          )
                        }}
                      </span>
                    </ColabOneTooltip>
                    <template v-if="communityMetaForModel(model)?.updatedDate">
                      <span class="co-sep-dot">·</span>
                      <ColabOneTooltip :title="t('models.statUpdatedTooltip')">
                        <span class="co-community-stat">
                          <PhClock :size="12" aria-hidden="true" />
                          {{ communityMetaForModel(model)!.updatedDate }}
                        </span>
                      </ColabOneTooltip>
                    </template>
                    <template v-if="communityMetaForModel(model)?.license">
                      <span class="co-sep-dot">·</span>
                      <ColabOneTooltip :title="t('models.statLicenseTooltip')">
                        <span class="co-community-license co-mono">
                          {{ communityMetaForModel(model)!.license }}
                        </span>
                      </ColabOneTooltip>
                    </template>
                  </template>
                  <template v-else-if="isRepoMetaLoading(modelRepoSlug(model))">
                    <span class="co-sep-dot">·</span>
                    <ColabOneSkeleton
                      :width="48"
                      :height="12"
                      variant="text"
                      tone="subtle"
                      inline
                    />
                    <span class="co-sep-dot">·</span>
                    <ColabOneSkeleton
                      :width="32"
                      :height="12"
                      variant="text"
                      tone="subtle"
                      :delay="80"
                      inline
                    />
                  </template>
                </div>

                <div
                  v-if="!isModelLoaded(model) && modelSavedSummary(model)"
                  class="co-model-remembered-line co-tabular"
                  data-testid="model-saved-params-line"
                >
                  <PhClockCounterClockwise
                    :size="12"
                    class="co-model-remembered-icon"
                    aria-hidden="true"
                  />
                  <span>{{
                    t("models.rememberedParamsInline", {
                      params: modelSavedSummary(model),
                    })
                  }}</span>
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
                  <ColabOneTooltip :title="unloadDisabledReason">
                    <AButton
                      size="small"
                      :disabled="!ready || !!task || isBusy || !!state.operation"
                      @click="unloadModel"
                    >
                      {{ t("models.unload") }}
                    </AButton>
                  </ColabOneTooltip>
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
                        hasPendingModelAction ||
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
                        hasPendingModelAction ||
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
                  :title="
                    task
                      ? t('models.disabledWaitTask')
                      : t('models.deleteRemoteTooltip')
                  "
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
              class="co-model-warning co-model-vram-warning"
            >
              <template #message>
                <div class="co-model-vram-warning-body">
                  <span class="co-model-vram-warning-text">{{
                    vramNotice(model)!.message
                  }}</span>
                  <div
                    v-if="
                      vramNotice(model)!.action ||
                      vramNotice(model)!.secondaryAction
                    "
                    class="co-model-vram-warning-actions"
                  >
                    <AButton
                      v-if="vramNotice(model)!.action"
                      type="primary"
                      ghost
                      size="small"
                      :loading="savingModelOptsId === model.id"
                      :disabled="isBusy || !!savingModelOptsId"
                      @click="
                        applyCardWarningAction(model, vramNotice(model)!.action)
                      "
                    >
                      {{ vramNotice(model)!.action!.label }}
                    </AButton>
                    <AButton
                      v-if="vramNotice(model)!.secondaryAction"
                      size="small"
                      :disabled="isBusy || !!savingModelOptsId"
                      @click="
                        applyCardWarningAction(
                          model,
                          vramNotice(model)!.secondaryAction,
                        )
                      "
                    >
                      {{ vramNotice(model)!.secondaryAction!.label }}
                    </AButton>
                  </div>
                </div>
              </template>
            </AAlert>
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
                  v-if="modelDraftDirty(model)"
                  size="small"
                  data-testid="model-save-params-btn"
                  :loading="savingModelOptsId === model.id"
                  :disabled="isBusy || !!savingModelOptsId"
                  @click="saveModelOptions(model)"
                >
                  <template #icon><PhFloppyDisk :size="13" /></template>
                  {{ t("models.saveParamsBtn") }}
                </AButton>
                <ColabOneTooltip
                  v-if="isModelLoaded(model)"
                  :title="loadDisabledReason"
                >
                  <AButton
                    type="primary"
                    size="small"
                    :disabled="
                      !canColabOneLoadModel(model, state) ||
                      hasPendingModelAction ||
                      isBusy
                    "
                    :loading="pendingModel?.id === model.id"
                    @click="loadModel(model)"
                  >
                    {{ t("models.applyAndReload") }}
                  </AButton>
                </ColabOneTooltip>
                <ColabOneTooltip
                  v-else-if="model.downloaded"
                  :title="loadDisabledReason"
                >
                  <AButton
                    type="primary"
                    size="small"
                    :disabled="
                      !canColabOneLoadModel(model, state) ||
                      hasPendingModelAction ||
                      isBusy
                    "
                    :loading="pendingModel?.id === model.id"
                    @click="loadModel(model)"
                  >
                    <template #icon><PhPlay :size="13" weight="fill" /></template>
                    {{ t("models.loadVram") }}
                  </AButton>
                </ColabOneTooltip>
                <ColabOneTooltip v-else :title="downloadDisabledReason">
                  <AButton
                    type="primary"
                    size="small"
                    :loading="pendingModel?.id === model.id"
                    :disabled="
                      !ready ||
                      !!blockingTask ||
                      hasPendingModelAction ||
                      isBusy ||
                      !!state.operation ||
                      !state.runtime.protocol
                    "
                    @click="downloadModel(model, true)"
                  >
                    {{ t("models.downloadAndLoadWithParams") }}
                  </AButton>
                </ColabOneTooltip>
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
                  <ATag
                    v-if="cachedCommonRepoMeta(bm)?.params"
                    :bordered="false"
                    class="co-model-param-pill"
                  >
                    {{ cachedCommonRepoMeta(bm)!.params }}
                  </ATag>
                  <ATag
                    v-if="cachedCommonRepoMeta(bm)?.gated"
                    color="orange"
                    :bordered="false"
                    class="co-model-fit-pill"
                  >
                    <PhLock :size="11" />
                    <span>{{ t("models.hubGatedTag") }}</span>
                  </ATag>
                  <ATag
                    v-if="cachedCommonRepoSummary(bm).loadedName"
                    color="success"
                    :bordered="false"
                    class="co-model-fit-pill"
                  >
                    {{ t("models.badgeInUse") }}
                  </ATag>
                  <ATag
                    v-else-if="cachedCommonRepoSummary(bm).downloadedCount > 0"
                    color="blue"
                    :bordered="false"
                    class="co-model-fit-pill"
                  >
                    {{ t("models.badgeDownloaded") }}
                  </ATag>
                </div>
                <div
                  class="co-model-community-row co-tabular"
                  data-testid="common-repo-community-meta"
                >
                  <ColabOneTooltip :title="t('models.openRepoTooltip')">
                    <button
                      type="button"
                      class="co-repo-source-link"
                      @click="openRepoHome(bm.repo)"
                    >
                      <span>{{ bm.repo }}</span>
                      <PhArrowSquareOut :size="11" aria-hidden="true" />
                    </button>
                  </ColabOneTooltip>
                  <template v-if="cachedCommonRepoMeta(bm)?.hasStats">
                    <span class="co-sep-dot">·</span>
                    <ColabOneTooltip :title="t('models.statDownloadsTooltip')">
                      <span class="co-community-stat">
                        <PhDownloadSimple :size="12" aria-hidden="true" />
                        {{
                          cachedCommonRepoMeta(bm)!.downloads.toLocaleString(
                            colabOneLocaleCode,
                          )
                        }}
                      </span>
                    </ColabOneTooltip>
                    <span class="co-sep-dot">·</span>
                    <ColabOneTooltip :title="t('models.statLikesTooltip')">
                      <span class="co-community-stat">
                        <PhHeart :size="12" aria-hidden="true" />
                        {{
                          cachedCommonRepoMeta(bm)!.likes.toLocaleString(
                            colabOneLocaleCode,
                          )
                        }}
                      </span>
                    </ColabOneTooltip>
                    <template v-if="cachedCommonRepoMeta(bm)?.updatedDate">
                      <span class="co-sep-dot">·</span>
                      <ColabOneTooltip :title="t('models.statUpdatedTooltip')">
                        <span class="co-community-stat">
                          <PhClock :size="12" aria-hidden="true" />
                          {{ cachedCommonRepoMeta(bm)!.updatedDate }}
                        </span>
                      </ColabOneTooltip>
                    </template>
                    <template v-if="cachedCommonRepoMeta(bm)?.license">
                      <span class="co-sep-dot">·</span>
                      <ColabOneTooltip :title="t('models.statLicenseTooltip')">
                        <span class="co-community-license co-mono">
                          {{ cachedCommonRepoMeta(bm)!.license }}
                        </span>
                      </ColabOneTooltip>
                    </template>
                  </template>
                  <template v-else-if="isRepoMetaLoading(bm.repo)">
                    <span class="co-sep-dot">·</span>
                    <ColabOneSkeleton
                      :width="48"
                      :height="12"
                      variant="text"
                      tone="subtle"
                      inline
                    />
                    <span class="co-sep-dot">·</span>
                    <ColabOneSkeleton
                      :width="32"
                      :height="12"
                      variant="text"
                      tone="subtle"
                      :delay="80"
                      inline
                    />
                  </template>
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
                  !!blockingTask ||
                  hasPendingModelAction ||
                  isBusy ||
                  !!state.operation ||
                  !state.runtime.protocol
                "
                :installing="repoInstalling"
                :installing-mode="repoInstallingMode"
                :selected-filename="repoSelectedFile"
                :preferred-filename="repoPreferredFile"
                :context-length="repoContextLength"
                :temperature="repoTemperature"
                :engine="repoEngine"
                :speculative-mode="repoSpeculativeMode"
                :kv-cache-mode="repoKvCacheMode"
                :parallel-slots="repoParallelSlots"
                :show-save-button="false"
                :show-use-loaded="!!loadedModelForRepo(bm.repo)"
                :loaded-filename="loadedFilenameForRepo(bm.repo)"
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

/* Last Deployed Model Quick-Redeploy Card */
.co-last-deploy-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--co-accent);
  background: var(--co-selected);
  color: var(--co-text);
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}

:root[data-theme="dark"] .co-last-deploy-card {
  border-color: rgba(59, 130, 246, 0.42);
  background: rgba(59, 130, 246, 0.11);
}

.co-last-deploy-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-last-deploy-info {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
  flex: 1 1 240px;
}

.co-last-deploy-eyebrow-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-last-deploy-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 600;
  color: var(--co-accent-strong);
}

.co-last-deploy-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-last-deploy-name {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-last-deploy-specs {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}

.co-last-deploy-meta-pill,
.co-last-deploy-spec-pill {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 1.4;
  padding: 1px 7px;
  min-height: 20px;
  white-space: nowrap;
}

.co-last-deploy-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.co-model-row.is-last-deployed {
  border-color: rgba(59, 130, 246, 0.35);
}

.co-model-remembered-line {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-accent-strong);
  overflow-wrap: anywhere;
}

.co-model-remembered-icon {
  flex-shrink: 0;
  opacity: 0.88;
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
  display: flex;
  align-items: center;
  gap: 8px;
}

.co-model-search {
  flex: 1 1 auto;
  min-width: 0;
}

.co-my-sort-select {
  width: 120px;
  flex-shrink: 0;
}

.co-model-title-row .co-model-param-pill {
  margin-inline-end: 0;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.4;
  padding: 1px 7px;
  min-height: 20px;
  white-space: nowrap;
  flex-shrink: 0;
  background: var(--co-track);
  color: var(--co-secondary-text);
}

.co-model-community-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-repo-source-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0;
  margin: 0;
  border: none;
  background: transparent;
  font: inherit;
  color: var(--co-secondary-text);
  cursor: pointer;
  max-width: 100%;
  overflow-wrap: anywhere;
  text-align: left;
  transition: color 0.14s ease;
}

.co-repo-source-link:hover {
  color: var(--co-accent-strong);
}

.co-repo-source-link :deep(svg) {
  flex-shrink: 0;
  opacity: 0.72;
}

.co-community-stat {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 12px;
  color: var(--co-muted);
  white-space: nowrap;
}

.co-community-license {
  display: inline-flex;
  align-items: center;
  padding: 0 5px;
  border-radius: 4px;
  font-size: 11px;
  line-height: 1.5;
  background: var(--co-track);
  color: var(--co-secondary-text);
  white-space: nowrap;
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

.co-model-vram-warning-body {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-model-vram-warning-text {
  flex: 1 1 220px;
  min-width: 0;
}

.co-model-vram-warning-actions {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  flex-shrink: 0;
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
  gap: 8px;
  flex-wrap: wrap;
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

  .co-last-deploy-card {
    padding: 12px;
  }

  .co-last-deploy-main {
    flex-direction: column;
    align-items: stretch;
  }

  .co-last-deploy-info {
    flex: none;
    width: 100%;
  }

  .co-last-deploy-actions {
    width: 100%;
    justify-content: flex-end;
  }

  .co-list-toolbar {
    flex-wrap: wrap;
  }

  .co-my-sort-select {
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
