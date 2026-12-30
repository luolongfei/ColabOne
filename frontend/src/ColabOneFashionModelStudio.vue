<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Checkbox as ACheckbox,
  Drawer as ADrawer,
  Input as AInput,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Progress as AProgress,
  Select as ASelect,
  SelectOption as ASelectOption,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowCounterClockwise,
  PhArrowsClockwise,
  PhCaretLeft,
  PhCaretRight,
  PhCheck,
  PhCheckCircle,
  PhClock,
  PhFloppyDisk,
  PhFolderUser,
  PhKey,
  PhMagicWand,
  PhMagnifyingGlassPlus,
  PhShuffle,
  PhSparkle,
  PhSpinnerGap,
  PhTrash,
  PhUserFocus,
  PhWarningCircle,
  PhX,
} from "@phosphor-icons/vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import {
  resolveColabOneEngineBrand,
  type ColabOneBrandIconName,
} from "./colabOneBrandIcons";
import ColabOneImageLightboxModal, {
  type ColabOneImageLightboxItem,
} from "./ColabOneImageLightboxModal.vue";
import ColabOneWizardStepper, {
  type ColabOneWizardStepItem,
} from "./ColabOneWizardStepper.vue";
import { colabOneCommand } from "./api";
import {
  formatColabOneDuration,
  resolveColabOneTaskElapsedSeconds,
} from "./colabOneDuration";
import {
  formatColabOneModelDirectionPrompt,
  mixColabOneModelChips,
  type ColabOneFashionAudienceId,
  type ColabOneModelDirectionFilter,
  type ColabOneModelStyleDirectionId,
  type ColabOneModelVibeDirectionId,
} from "./colabOneFashionPromptMixer";
import { registerColabOneOverlayBack } from "./colabOneMobileHistory";
import { scheduleColabOneScrollBanner } from "./colabOneScrollBanner";
import {
  formatColabOneUpdateBytes,
  formatColabOneUpdateSpeed,
} from "./colabOneUpdater";
import { colabOneLocaleCode, t, tb, type ColabOneMessageKey } from "./i18n";
import type {
  ColabOneAIProvidersState,
  ColabOneFashionModelImageItem,
  ColabOneFashionModelRecord,
  TaskStatus,
} from "./types";

export interface ColabOneAppliedModelView {
  role: string;
  filename: string;
  mime: string;
  data_url: string;
}

type StudioTab = "create" | "library";
type ModelWizardStepId = "hero" | "views";
type ModelEngineId =
  "colab_qwen21" | "colab_flux2" | "api_volcengine" | "api_openai";

interface ModelHeroCandidate extends ColabOneFashionModelImageItem {
  engineId?: ModelEngineId;
  engineTitle?: string;
  audience?: ColabOneFashionAudienceId;
  aspectPreset?: string;
  promptZh?: string;
  promptEn?: string;
  batchSeq?: number;
}

const MAX_HERO_CANDIDATE_POOL = 20;

const props = withDefaults(
  defineProps<{
    open: boolean;
    initialTab?: StudioTab;
    gpuReady: boolean;
    providers?: ColabOneAIProvidersState | null;
    activeGenTask?: TaskStatus | null;
    shareMode?: boolean;
    allowGpuUse?: boolean;
    allowExternalApi?: boolean;
  }>(),
  {
    initialTab: "create",
    providers: null,
    activeGenTask: null,
    shareMode: false,
    allowGpuUse: true,
    allowExternalApi: true,
  },
);

const isShareMode = computed(() => Boolean(props.shareMode));
const gpuEngineAllowed = computed(() => props.allowGpuUse !== false);
const externalApiAllowed = computed(() => props.allowExternalApi !== false);

export interface ColabOneAppliedModelMeta {
  audience?: ColabOneFashionAudienceId | string;
  modelId?: string;
  modelName?: string;
}

const emit = defineEmits<{
  "update:open": [boolean];
  "apply-views": [views: ColabOneAppliedModelView[], meta?: ColabOneAppliedModelMeta];
  "open-provider-config": [provider?: "openai" | "volcengine"];
  sync: [];
}>();

const activeTab = ref<StudioTab>("create");
const currentStep = ref<ModelWizardStepId>("hero");
const stepScrollRef = ref<HTMLElement | null>(null);
const libraryDrawerOpen = ref(false);
const selectedEngine = ref<ModelEngineId>("colab_qwen21");
const selectedAudience = ref<ColabOneFashionAudienceId>("kids_young");
const heroCount = ref<number>(2);
const aspectPreset = ref<string>("3:4");

const promptZh = ref("");
const promptEn = ref("");
const viewPrompts = ref<Record<string, string>>({});
const modelName = ref("");
const safetyNote = ref("");

// Dual-track directional prompt inspiration modal state
const inspirationModalOpen = ref(false);
const dirStyle = ref<ColabOneModelStyleDirectionId>("all");
const dirVibe = ref<ColabOneModelVibeDirectionId>("all");
const dirKeywords = ref("");
const currentChips = ref<string[]>([]);
const recentChipsHistory = ref<string[]>([]);
const aiChipsLoading = ref(false);
const aiExpandLoading = ref(false);
const inspFeedback = ref<{
  tone: "info" | "success" | "warning" | "error";
  text: string;
} | null>(null);

// Single-screen rolling gacha pool + multi-view generation state
const heroGenerating = ref(false);
const heroCandidates = ref<ModelHeroCandidate[]>([]);
const heroBatchSeq = ref(0);
const generatedHeroAudience = ref<ColabOneFashionAudienceId | null>(null);
const selectedHeroId = ref<string>("");

const targetViews = ref<string[]>(["side", "back", "closeup"]);
const viewsGenerating = ref(false);
const regenRoleBusy = ref<string>("");
const generatedViewsByHeroId = ref<Record<string, ColabOneFashionModelImageItem[]>>({});

// Model Library state
const libraryLoading = ref(false);
const librarySyncing = ref(false);
const savingToLibrary = ref(false);
const libraryModels = ref<ColabOneFashionModelRecord[]>([]);
const libraryCanDriveSync = ref(false);
const libraryDriveFolder = ref("ColabOne_Drive/fashion-models");
const libraryThumbs = ref<Record<string, string>>({});
const applyingModelId = ref<string>("");
const deletingModelId = ref<string>("");
const localGenBusy = computed(
  () =>
    heroGenerating.value ||
    viewsGenerating.value ||
    Boolean(regenRoleBusy.value),
);
const remoteGenActive = computed(() =>
  Boolean(props.activeGenTask && props.activeGenTask.state === "running"),
);
const generationBusy = computed(
  () => localGenBusy.value || remoteGenActive.value,
);
const libraryBusy = computed(
  () =>
    librarySyncing.value ||
    savingToLibrary.value ||
    Boolean(applyingModelId.value) ||
    Boolean(deletingModelId.value),
);
const creationBusy = computed(
  () => generationBusy.value || savingToLibrary.value,
);

const feedback = ref<{
  tone: "info" | "success" | "warning" | "error";
  text: string;
} | null>(null);
const feedbackBannerRef = ref<HTMLElement | null>(null);
const progressCardRef = ref<HTMLElement | null>(null);
let cancelFeedbackScroll: (() => void) | null = null;
let cancelProgressScroll: (() => void) | null = null;
let genElapsedTimer: ReturnType<typeof setInterval> | null = null;
let genSyncTimer: ReturnType<typeof setInterval> | null = null;
let genInitialSyncTimer: ReturnType<typeof setTimeout> | null = null;
const genStartedAtMs = ref<number>(0);
const genNowMs = ref<number>(Date.now());
const genTaskSnapshotAtMs = ref<number>(Date.now());
let disposed = false;
let chipRequest = 0;
let libraryRequest = 0;
let applyRequest = 0;
const libraryThumbVersions = new Map<string, string>();

watch(
  [
    () => props.activeGenTask?.id,
    () => props.activeGenTask?.elapsed_seconds,
    () => props.activeGenTask?.progress,
    () => props.activeGenTask?.message,
  ],
  () => {
    genTaskSnapshotAtMs.value = Date.now();
  },
);

const showGenProgress = computed(() => generationBusy.value);

const genProgressPercent = computed<number | null>(() => {
  const raw = props.activeGenTask?.progress;
  if (typeof raw === "number" && Number.isFinite(raw)) {
    return Math.max(0, Math.min(100, Math.round(raw * 100)));
  }
  return null;
});

const genElapsedText = computed(() => {
  const resolved = resolveColabOneTaskElapsedSeconds(
    props.activeGenTask,
    null,
    genNowMs.value,
    genTaskSnapshotAtMs.value,
  );
  let sec = 0;
  if (resolved !== null) {
    sec = Math.max(0, Math.floor(resolved));
  } else if (genStartedAtMs.value > 0) {
    sec = Math.max(
      0,
      Math.floor((genNowMs.value - genStartedAtMs.value) / 1000),
    );
  }
  return formatColabOneDuration(sec, {
    precision: "integer",
    locale: colabOneLocaleCode.value,
  });
});

const genProgressSpecBadge = computed(() => {
  const eng = props.activeGenTask?.model_id || selectedEngine.value;
  if (eng === "api_openai") {
    const model = props.providers?.openai?.image_model || "gpt-image-2";
    return `OpenAI · ${model}`;
  }
  if (eng === "api_volcengine") {
    const model =
      props.providers?.volcengine?.image_model || "doubao-seedream-5-5-261028";
    return `Seedream · ${model} · 2K`;
  }
  if (eng === "colab_flux2") {
    return `FLUX.2 [dev] · ${t("comfy.fashionModelStepsTag", { steps: "28" })}`;
  }
  return `Qwen-Image-2.1 · ${t("comfy.fashionModelStepsTag", { steps: "32" })}`;
});

const genProgressMessage = computed(() => {
  const raw = props.activeGenTask?.message?.trim();
  if (raw) return tb(raw);
  const eng = props.activeGenTask?.model_id || selectedEngine.value;
  if (eng.startsWith("colab_")) {
    return t("comfy.fashionModelProgressColabInit");
  }
  return t("comfy.fashionModelProgressApiInit");
});

const genDownloadSummary = computed(() => {
  const dl = props.activeGenTask?.download;
  if (
    !dl ||
    (!dl.total_bytes && !dl.downloaded_bytes && !dl.speed_bps && !dl.filename)
  ) {
    return null;
  }
  const done = formatColabOneUpdateBytes(dl.downloaded_bytes || 0);
  const total = formatColabOneUpdateBytes(dl.total_bytes || 0);
  const speed =
    dl.phase === "verifying"
      ? t("device.downloadVerifying")
      : formatColabOneUpdateSpeed(dl.speed_bps || 0);
  const primary = t("comfy.downloadProgressMeta", { done, total, speed });
  const etaDuration =
    dl.phase !== "verifying" &&
    typeof dl.eta_seconds === "number" &&
    Number.isFinite(dl.eta_seconds) &&
    dl.eta_seconds > 0
      ? formatColabOneDuration(Math.ceil(dl.eta_seconds), {
          precision: "integer",
          locale: colabOneLocaleCode.value,
        })
      : "";
  const verifyingCount =
    typeof dl.verifying_files === "number" && Number.isFinite(dl.verifying_files)
      ? Math.max(0, Math.floor(dl.verifying_files))
      : 0;
  const etaText = etaDuration
    ? verifyingCount > 0
      ? t("device.downloadEtaVerifying", {
          eta: etaDuration,
          count: verifyingCount,
        })
      : t("device.downloadEta", { eta: etaDuration })
    : "";
  const activeFiles =
    typeof dl.active_files === "number" && Number.isFinite(dl.active_files)
      ? Math.max(0, Math.floor(dl.active_files))
      : 0;
  const completedFiles =
    typeof dl.completed_files === "number" && Number.isFinite(dl.completed_files)
      ? Math.max(0, Math.floor(dl.completed_files))
      : 0;
  const backendTag =
    dl.phase === "verifying"
      ? ""
      : dl.backend === "xet"
        ? t("device.downloadBackendXet")
        : dl.backend === "mixed"
          ? t("device.downloadBackendMixed")
          : "";
  const baseCounter =
    dl.file_count && dl.file_count > 1
      ? dl.phase === "verifying"
        ? t("device.downloadVerifyingCount", {
            done: completedFiles,
            total: dl.file_count,
          })
        : activeFiles > 1
          ? t("device.downloadParallelBadge", {
              active: activeFiles,
              done: completedFiles,
              total: dl.file_count,
            })
          : dl.file_index
            ? `${dl.file_index}/${dl.file_count}`
            : ""
      : "";
  const fileCounter =
    backendTag && baseCounter
      ? `${backendTag} · ${baseCounter}`
      : backendTag || baseCounter;
  return {
    primary,
    etaText,
    filename: dl.filename || "",
    fileCounter,
  };
});

const genRecentLogs = computed(() => {
  const list = props.activeGenTask?.logs || [];
  return list
    .filter((entry) => entry && typeof entry.message === "string" && entry.message.trim())
    .slice(-3);
});

function stopGenElapsedTimer() {
  if (genElapsedTimer !== null) {
    clearInterval(genElapsedTimer);
    genElapsedTimer = null;
  }
}

function stopGenProgressTimers() {
  stopGenElapsedTimer();
  if (genSyncTimer !== null) {
    clearInterval(genSyncTimer);
    genSyncTimer = null;
  }
  if (genInitialSyncTimer !== null) {
    clearTimeout(genInitialSyncTimer);
    genInitialSyncTimer = null;
  }
}

watch(
  [() => showGenProgress.value, () => props.open],
  ([active, isOpen], [prevActive, prevOpen] = [false, false]) => {
    if (active) {
      if (!prevActive && genStartedAtMs.value === 0) {
        genStartedAtMs.value = Date.now();
      }
      genNowMs.value = Date.now();
    } else {
      genStartedAtMs.value = 0;
    }

    if (active && isOpen) {
      if (!prevActive || !prevOpen) {
        cancelProgressScroll?.();
        cancelProgressScroll = scheduleColabOneScrollBanner(
          () => progressCardRef.value,
          { topGapPx: 18, bottomGapPx: 16 },
        );
      }
      if (genElapsedTimer === null && typeof setInterval === "function") {
        genElapsedTimer = setInterval(() => {
          genNowMs.value = Date.now();
        }, 1000);
      }
    } else {
      cancelProgressScroll?.();
      cancelProgressScroll = null;
      stopGenElapsedTimer();
    }
  },
  { immediate: true, flush: "post" },
);

watch(
  () => localGenBusy.value || (remoteGenActive.value && props.open),
  (shouldSync) => {
    if (genSyncTimer !== null) {
      clearInterval(genSyncTimer);
      genSyncTimer = null;
    }
    if (genInitialSyncTimer !== null) {
      clearTimeout(genInitialSyncTimer);
      genInitialSyncTimer = null;
    }
    if (shouldSync) {
      genInitialSyncTimer = setTimeout(() => {
        if (!disposed && (localGenBusy.value || (remoteGenActive.value && props.open))) {
          emit("sync");
        }
      }, 180);
      genSyncTimer = setInterval(() => {
        if (!disposed && (localGenBusy.value || (remoteGenActive.value && props.open))) {
          emit("sync");
        }
      }, 1200);
    }
  },
  { immediate: true },
);

watch(
  () => feedback.value,
  (next) => {
    cancelFeedbackScroll?.();
    cancelFeedbackScroll = null;
    if (!next || (next.tone !== "error" && next.tone !== "warning")) return;
    cancelFeedbackScroll = scheduleColabOneScrollBanner(
      () => feedbackBannerRef.value,
      { topGapPx: 18, bottomGapPx: 16 },
    );
  },
  { flush: "post" },
);

onBeforeUnmount(() => {
  disposed = true;
  releaseStudioBack?.();
  releaseStudioBack = null;
  cancelFeedbackScroll?.();
  cancelFeedbackScroll = null;
  cancelProgressScroll?.();
  cancelProgressScroll = null;
  stopGenProgressTimers();
});

function clearExpandedPrompt() {
  promptEn.value = "";
  viewPrompts.value = {};
  safetyNote.value = "";
}

function onUserEditPromptZh(val: string) {
  promptZh.value = val;
  // Clear stale AI-expanded prompt & view overrides whenever user edits original prompt manually.
  promptEn.value = "";
  viewPrompts.value = {};
  safetyNote.value = "";
}

function onUserEditPromptEn(val: string) {
  promptEn.value = val;
  viewPrompts.value = {};
  safetyNote.value = "";
}

const audienceOptions: {
  id: ColabOneFashionAudienceId;
  labelKey: ColabOneMessageKey;
}[] = [
  { id: "kids_toddler", labelKey: "comfy.fashionModelAudKidsToddler" },
  { id: "kids_young", labelKey: "comfy.fashionModelAudKidsYoung" },
  { id: "kids_older", labelKey: "comfy.fashionModelAudKidsOlder" },
  { id: "kids_teen", labelKey: "comfy.fashionModelAudKidsTeen" },
  { id: "adult_female", labelKey: "comfy.fashionModelAudAdultFemale" },
  { id: "adult_male", labelKey: "comfy.fashionModelAudAdultMale" },
];

const viewAngleOptions: { id: string; labelKey: ColabOneMessageKey }[] = [
  { id: "side", labelKey: "comfy.fashionModelViewSide" },
  { id: "back", labelKey: "comfy.fashionModelViewBack" },
  { id: "closeup", labelKey: "comfy.fashionModelViewCloseup" },
  { id: "full_body", labelKey: "comfy.fashionModelViewFullBody" },
];

const openaiConfigured = computed(() =>
  Boolean(props.providers?.openai?.image_ready),
);
const openaiPromptReady = computed(() =>
  Boolean(props.providers?.openai?.prompt_ready),
);
const volcConfigured = computed(() =>
  Boolean(props.providers?.volcengine?.image_ready),
);

const engineOptions = computed(() => {
  const all = [
    {
      id: "colab_qwen21" as ModelEngineId,
      brand: "qwen" as ColabOneBrandIconName,
      title: t("comfy.fashionModelEngineQwenTitle"),
      badge: t("comfy.fashionModelEngineDefaultBadge"),
      desc: t("comfy.fashionModelEngineQwenDesc"),
      ready: props.gpuReady,
      isApi: false,
    },
    {
      id: "colab_flux2" as ModelEngineId,
      brand: "flux" as ColabOneBrandIconName,
      title: t("comfy.fashionModelEngineFlux2Title"),
      badge: t("comfy.fashionModelEngineOptionalBadge"),
      desc: t("comfy.fashionModelEngineFlux2Desc"),
      ready: props.gpuReady,
      isApi: false,
    },
    {
      id: "api_volcengine" as ModelEngineId,
      brand: "volcengine" as ColabOneBrandIconName,
      title: t("comfy.fashionModelEngineVolcTitle"),
      badge: t("comfy.fashionModelEngineZeroGpuBadge"),
      desc: t("comfy.fashionModelEngineVolcDesc"),
      ready: volcConfigured.value,
      isApi: true,
    },
    {
      id: "api_openai" as ModelEngineId,
      brand: "openai" as ColabOneBrandIconName,
      title: t("comfy.fashionModelEngineOpenAITitle"),
      badge: t("comfy.fashionModelEngineZeroGpuBadge"),
      desc: t("comfy.fashionModelEngineOpenAIDesc"),
      ready: openaiConfigured.value,
      isApi: true,
    },
  ];
  return all.filter((eng) =>
    eng.isApi ? externalApiAllowed.value : gpuEngineAllowed.value,
  );
});

watch(
  engineOptions,
  (opts) => {
    if (!opts.length) return;
    if (!opts.some((o) => o.id === selectedEngine.value)) {
      selectedEngine.value = opts[0].id;
    }
  },
  { immediate: true },
);

const selectedHero = computed<ModelHeroCandidate | null>(() => {
  if (!heroCandidates.value.length) return null;
  return (
    heroCandidates.value.find((c) => c.id === selectedHeroId.value) ||
    heroCandidates.value[0]
  );
});

const generatedViews = computed<ColabOneFashionModelImageItem[]>({
  get() {
    const heroId = selectedHero.value?.id;
    if (!heroId) return [];
    return generatedViewsByHeroId.value[heroId] || [];
  },
  set(next) {
    const heroId = selectedHero.value?.id;
    if (!heroId) {
      if (!next.length) generatedViewsByHeroId.value = {};
      return;
    }
    if (!next.length) {
      if (heroId in generatedViewsByHeroId.value) {
        const copy = { ...generatedViewsByHeroId.value };
        delete copy[heroId];
        generatedViewsByHeroId.value = copy;
      }
      return;
    }
    generatedViewsByHeroId.value = {
      ...generatedViewsByHeroId.value,
      [heroId]: next,
    };
  },
});

function pruneGeneratedViewsCache(validCandidates: ModelHeroCandidate[]) {
  const validIds = new Set(validCandidates.map((c) => c.id).filter(Boolean));
  const current = generatedViewsByHeroId.value;
  let changed = false;
  const next: Record<string, ColabOneFashionModelImageItem[]> = {};
  for (const [k, v] of Object.entries(current)) {
    if (validIds.has(k)) {
      next[k] = v;
    } else {
      changed = true;
    }
  }
  if (changed) {
    generatedViewsByHeroId.value = next;
  }
}

function selectHero(id: string) {
  if (creationBusy.value) return;
  selectedHeroId.value = id;
  const picked = heroCandidates.value.find((c) => c.id === id);
  if (picked?.audience) {
    generatedHeroAudience.value = picked.audience;
  }
}

function mergeHeroCandidatePool(
  incoming: ModelHeroCandidate[],
  existing: ModelHeroCandidate[],
  lockedId: string,
): ModelHeroCandidate[] {
  const combined = [...incoming, ...existing];
  if (combined.length <= MAX_HERO_CANDIDATE_POOL) return combined;
  const sliced = combined.slice(0, MAX_HERO_CANDIDATE_POOL);
  if (lockedId && !sliced.some((c) => c.id === lockedId)) {
    const locked = existing.find((c) => c.id === lockedId);
    if (locked) {
      sliced[MAX_HERO_CANDIDATE_POOL - 1] = locked;
    }
  }
  return sliced;
}

let suppressAudiencePromptReset = false;

function reuseHeroCandidateSettings(cand: ModelHeroCandidate) {
  if (creationBusy.value) return;
  if (cand.audience && cand.audience !== selectedAudience.value) {
    suppressAudiencePromptReset = true;
    selectedAudience.value = cand.audience;
  }
  if (cand.promptZh !== undefined) promptZh.value = cand.promptZh;
  if (cand.promptEn !== undefined) promptEn.value = cand.promptEn;
  viewPrompts.value = {};
  safetyNote.value = "";
  if (cand.aspectPreset) aspectPreset.value = cand.aspectPreset;
  if (cand.engineId && engineOptions.value.some((e) => e.id === cand.engineId)) {
    selectedEngine.value = cand.engineId;
  }
  feedback.value = {
    tone: "info",
    text: t("comfy.fashionModelReuseSettingsToast", {
      engine: cand.engineTitle || currentEngineTitle.value,
    }),
  };
}

function heroAspectClass(ratio?: string): string {
  const r = ratio || aspectPreset.value;
  if (r === "1:1") return "is-aspect-1-1";
  if (r === "4:5") return "is-aspect-4-5";
  return "";
}

function removeHeroCandidate(id: string) {
  if (creationBusy.value) return;
  const idx = heroCandidates.value.findIndex((c) => c.id === id);
  if (idx < 0) return;
  const wasSelected = selectedHeroId.value === id;
  if (id in generatedViewsByHeroId.value) {
    const nextCache = { ...generatedViewsByHeroId.value };
    delete nextCache[id];
    generatedViewsByHeroId.value = nextCache;
  }
  const nextPool = [
    ...heroCandidates.value.slice(0, idx),
    ...heroCandidates.value.slice(idx + 1),
  ];
  heroCandidates.value = nextPool;
  if (wasSelected) {
    if (nextPool.length > 0) {
      const fallback = nextPool[Math.min(idx, nextPool.length - 1)];
      selectedHeroId.value = fallback.id || "";
      if (fallback.audience) {
        generatedHeroAudience.value = fallback.audience;
      }
    } else {
      selectedHeroId.value = "";
      generatedHeroAudience.value = null;
      generatedViewsByHeroId.value = {};
    }
  }
}

function clearHeroCandidatePool() {
  if (creationBusy.value) return;
  heroCandidates.value = [];
  selectedHeroId.value = "";
  heroBatchSeq.value = 0;
  generatedHeroAudience.value = null;
  generatedViewsByHeroId.value = {};
}

function ensureGenerationReady(): boolean {
  if (creationBusy.value || aiExpandLoading.value) return false;
  if (selectedEngine.value === "api_volcengine" && !volcConfigured.value) {
    emit("open-provider-config", "volcengine");
    return false;
  }
  if (selectedEngine.value === "api_openai" && !openaiConfigured.value) {
    emit("open-provider-config", "openai");
    return false;
  }
  if (selectedEngine.value.startsWith("colab_") && !props.gpuReady) {
    feedback.value = {
      tone: "warning",
      text: t("comfy.fashionModelEngineNeedGpu"),
    };
    return false;
  }
  return true;
}

const allCurrentViewsForApply = computed<ColabOneAppliedModelView[]>(() => {
  const out: ColabOneAppliedModelView[] = [];
  if (selectedHero.value) {
    out.push({
      role: "front",
      filename: selectedHero.value.filename || "model_front.png",
      mime: selectedHero.value.mime || "image/png",
      data_url: selectedHero.value.data_url,
    });
  }
  for (const v of generatedViews.value) {
    out.push({
      role: v.role,
      filename: v.filename || `model_${v.role}.png`,
      mime: v.mime || "image/png",
      data_url: v.data_url,
    });
  }
  return out.slice(0, 6);
});

const currentEngineSpec = computed(
  () =>
    engineOptions.value.find((e) => e.id === selectedEngine.value) ||
    engineOptions.value[0] ||
    null,
);

const currentEngineTitle = computed(
  () => currentEngineSpec.value?.title || selectedEngine.value,
);

const currentAudienceLabel = computed(() => {
  const item = audienceOptions.find((a) => a.id === selectedAudience.value);
  return item ? t(item.labelKey) : "";
});

const styleDirectionOptions: Array<{
  id: ColabOneModelStyleDirectionId;
  labelKey: ColabOneMessageKey;
}> = [
  { id: "all", labelKey: "comfy.fashionModelInspDirAll" },
  { id: "jiangnan", labelKey: "comfy.fashionModelInspStyleJiangnan" },
  { id: "korean", labelKey: "comfy.fashionModelInspStyleKorean" },
  { id: "japanese", labelKey: "comfy.fashionModelInspStyleJapanese" },
  { id: "guofeng", labelKey: "comfy.fashionModelInspStyleGuofeng" },
  { id: "editorial", labelKey: "comfy.fashionModelInspStyleEditorial" },
  { id: "minimal", labelKey: "comfy.fashionModelInspStyleMinimal" },
];

const vibeDirectionOptions: Array<{
  id: ColabOneModelVibeDirectionId;
  labelKey: ColabOneMessageKey;
}> = [
  { id: "all", labelKey: "comfy.fashionModelInspDirAll" },
  { id: "sunny", labelKey: "comfy.fashionModelInspVibeSunny" },
  { id: "cool", labelKey: "comfy.fashionModelInspVibeCool" },
  { id: "gentle", labelKey: "comfy.fashionModelInspVibeGentle" },
  { id: "playful", labelKey: "comfy.fashionModelInspVibePlayful" },
];

const currentDirectionFilter = computed<ColabOneModelDirectionFilter>(() => ({
  style: dirStyle.value,
  vibe: dirVibe.value,
  keywords: dirKeywords.value.trim(),
}));

const activeDirectionCount = computed(() => {
  let count = 0;
  if (dirStyle.value !== "all") count += 1;
  if (dirVibe.value !== "all") count += 1;
  if (dirKeywords.value.trim()) count += 1;
  return count;
});

function resetDirectionFilters() {
  dirStyle.value = "all";
  dirVibe.value = "all";
  dirKeywords.value = "";
  inspFeedback.value = null;
  refreshOfflineChips();
}

function openInspirationModal() {
  inspFeedback.value = null;
  if (!currentChips.value.length) {
    refreshOfflineChips();
  }
  inspirationModalOpen.value = true;
}

const hasDraftContent = computed(() =>
  Boolean(
    promptZh.value.trim() ||
      promptEn.value.trim() ||
      modelName.value.trim() ||
      heroCandidates.value.length > 0 ||
      generatedViews.value.length > 0,
  ),
);

const wizardSteps = computed<ColabOneWizardStepItem[]>(() => {
  const hasPrompt = Boolean(promptZh.value.trim() || promptEn.value.trim());
  const heroCountReady = heroCandidates.value.length;
  return [
    {
      id: "hero",
      title: t("comfy.fashionModelStepHeroTitle"),
      subtitle:
        heroCountReady > 0
          ? t("comfy.fashionModelStepHeroReadySub", {
              count: String(heroCountReady),
            })
          : hasPrompt
            ? `${currentEngineTitle.value} · ${currentAudienceLabel.value}`
            : t("comfy.fashionModelStepHeroPendingSub"),
      done: Boolean(selectedHero.value),
      busy:
        heroGenerating.value ||
        remoteGenActive.value ||
        aiExpandLoading.value ||
        aiChipsLoading.value,
    },
    {
      id: "views",
      title: t("comfy.fashionModelStepViewsTitle"),
      optional: true,
      optionalLabel: t("comfy.fashionModelStepOptionalTag"),
      subtitle:
        generatedViews.value.length > 0
          ? t("comfy.fashionModelStepViewsCountSub", {
              count: String(allCurrentViewsForApply.value.length),
            })
          : selectedHero.value
            ? t("comfy.fashionModelStepViewsOptionalSub")
            : t("comfy.fashionModelStepViewsNeedHeroSub"),
      done: generatedViews.value.length > 0,
      busy:
        viewsGenerating.value ||
        Boolean(regenRoleBusy.value) ||
        savingToLibrary.value,
    },
  ];
});

const activeStepId = computed<ModelWizardStepId>(() => currentStep.value);
const activeStepIndex = computed(() => {
  const idx = wizardSteps.value.findIndex((s) => s.id === activeStepId.value);
  return idx >= 0 ? idx : 0;
});
const nextStepMeta = computed(
  () => wizardSteps.value[activeStepIndex.value + 1] || null,
);
const isLastStep = computed(
  () => activeStepIndex.value >= wizardSteps.value.length - 1,
);

function goToStep(stepId: string) {
  currentStep.value = stepId === "views" ? "views" : "hero";
  stepScrollRef.value?.scrollTo?.({ top: 0, behavior: "smooth" });
}

function goPrevStep() {
  if (activeStepIndex.value > 0) {
    goToStep(wizardSteps.value[activeStepIndex.value - 1].id);
  }
}

function goNextStep() {
  if (activeStepIndex.value < wizardSteps.value.length - 1) {
    goToStep(wizardSteps.value[activeStepIndex.value + 1].id);
  }
}

function openLibraryDrawer() {
  activeTab.value = "library";
  libraryDrawerOpen.value = true;
  void loadLibrary();
}

function closeLibraryDrawer() {
  libraryDrawerOpen.value = false;
  activeTab.value = "create";
}

function resetDraft() {
  if (creationBusy.value) return;
  promptZh.value = "";
  promptEn.value = "";
  viewPrompts.value = {};
  modelName.value = "";
  safetyNote.value = "";
  heroCandidates.value = [];
  selectedHeroId.value = "";
  heroBatchSeq.value = 0;
  generatedViewsByHeroId.value = {};
  generatedHeroAudience.value = null;
  inspirationModalOpen.value = false;
  inspFeedback.value = null;
  feedback.value = null;
  goToStep("hero");
}

watch(libraryDrawerOpen, (open) => {
  if (!open && activeTab.value === "library") {
    activeTab.value = "create";
  }
});

function refreshOfflineChips() {
  chipRequest++;
  const mixed = mixColabOneModelChips({
    audience: selectedAudience.value,
    direction: currentDirectionFilter.value,
    count: 6,
    exclude: recentChipsHistory.value.slice(-18),
    locale: colabOneLocaleCode.value,
  });
  const texts = mixed.map((m) => m.text);
  currentChips.value = texts;
  recentChipsHistory.value = [...recentChipsHistory.value.slice(-18), ...texts];
}

async function refreshAIChips() {
  if (aiChipsLoading.value) return;
  if (!openaiPromptReady.value) {
    const warn = {
      tone: "warning" as const,
      text: t("comfy.fashionModelPromptNeedApiKey"),
    };
    inspFeedback.value = warn;
    feedback.value = warn;
    emit("open-provider-config", "openai");
    return;
  }
  aiChipsLoading.value = true;
  const request = ++chipRequest;
  inspFeedback.value = null;
  try {
    const { styleHint, userInput } = formatColabOneModelDirectionPrompt(
      currentDirectionFilter.value,
    );
    const res = await colabOneCommand<{
      ok?: boolean;
      chips?: string[];
    }>("ai.prompts.generate", {
      mode: "chips",
      domain: "model",
      audience: selectedAudience.value,
      style: styleHint,
      user_input: userInput,
      count: 6,
      exclude: recentChipsHistory.value.slice(-12),
    });
    if (disposed || request !== chipRequest) return;
    if (res?.chips?.length) {
      currentChips.value = res.chips;
      recentChipsHistory.value = [
        ...recentChipsHistory.value.slice(-18),
        ...res.chips,
      ];
    }
  } catch (err: unknown) {
    if (disposed || request !== chipRequest) return;
    inspFeedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    aiChipsLoading.value = false;
  }
}

async function handleAIExpandPrompt() {
  if (aiExpandLoading.value || creationBusy.value) return;
  const raw = promptZh.value.trim();
  if (!raw) {
    feedback.value = {
      tone: "warning",
      text: t("comfy.fashionModelInputEmptyHint"),
    };
    return;
  }
  if (!openaiPromptReady.value) {
    feedback.value = {
      tone: "warning",
      text: t("comfy.fashionModelPromptNeedApiKey"),
    };
    emit("open-provider-config", "openai");
    return;
  }
  aiExpandLoading.value = true;
  feedback.value = null;
  safetyNote.value = "";
  const original = {
    prompt: promptZh.value,
    english: promptEn.value,
    audience: selectedAudience.value,
    engine: selectedEngine.value,
  };
  const isCurrent = () =>
    !disposed &&
    original.prompt === promptZh.value &&
    original.english === promptEn.value &&
    original.audience === selectedAudience.value &&
    original.engine === selectedEngine.value;
  try {
    const res = await colabOneCommand<{
      ok?: boolean;
      summary_zh?: string;
      prompt_zh?: string;
      prompt_en?: string;
      view_prompts?: Record<string, string>;
      safety_note?: string;
    }>("ai.prompts.generate", {
      mode: "expand",
      domain: "model",
      audience: selectedAudience.value,
      user_input: raw,
      target_engine: selectedEngine.value,
    });
    if (!isCurrent()) return;
    // Never overwrite the user's original prompt (promptZh); keep it intact
    // above and place the Chinese AI-expanded version in the separate block below.
    if (res?.summary_zh && !modelName.value.trim()) {
      modelName.value = res.summary_zh.trim();
    }
    const expanded = (res?.prompt_zh || res?.prompt_en || "").trim();
    if (!expanded) {
      throw new Error(t("comfy.aiProviderResponseInvalid"));
    }
    promptEn.value = expanded;
    if (res?.view_prompts) {
      viewPrompts.value = res.view_prompts;
    }
    if (res?.safety_note) {
      safetyNote.value = res.safety_note;
    }
    feedback.value = {
      tone: "success",
      text: t("comfy.fashionModelExpandSuccess"),
    };
  } catch (err: unknown) {
    if (!isCurrent()) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    aiExpandLoading.value = false;
  }
}

function applyChipToPrompt(chip: string, closeModal = true) {
  if (creationBusy.value) return;
  promptZh.value = chip;
  promptEn.value = "";
  viewPrompts.value = {};
  safetyNote.value = "";
  if (!modelName.value.trim()) {
    modelName.value = chip.slice(0, 18);
  }
  if (closeModal) {
    inspirationModalOpen.value = false;
  }
}

async function applyChipAndGenerate(chip: string) {
  if (creationBusy.value) return;
  applyChipToPrompt(chip, true);
  await handleGenerateHero();
}

async function handleGenerateHero() {
  if (!ensureGenerationReady()) return;
  if (!promptZh.value.trim() && !promptEn.value.trim()) {
    feedback.value = {
      tone: "warning",
      text: t("comfy.fashionModelInputEmptyHint"),
    };
    if (activeStepId.value !== "hero") {
      goToStep("hero");
    }
    return;
  }
  const snapEngineId = selectedEngine.value;
  const snapEngineTitle = currentEngineTitle.value;
  const requestedAudience = selectedAudience.value;
  const snapAspect = aspectPreset.value;
  const snapPromptZh = promptZh.value;
  const snapPromptEn = promptEn.value;
  const nextBatch = heroBatchSeq.value + 1;

  heroGenerating.value = true;
  currentStep.value = "hero";
  feedback.value = null;
  try {
    const res = await colabOneCommand<{
      ok?: boolean;
      prompt_en?: string;
      candidates?: ColabOneFashionModelImageItem[];
    }>("fashion.model.generate_hero", {
      engine: snapEngineId,
      audience: requestedAudience,
      prompt_zh: snapPromptZh.trim(),
      prompt_expanded: snapPromptEn.trim(),
      prompt_en: snapPromptEn.trim(),
      aspect_preset: snapAspect,
      count: heroCount.value,
    });
    if (disposed) return;
    const existingIds = new Set(heroCandidates.value.map((c) => c.id));
    const ts = Date.now();
    const list: ModelHeroCandidate[] = (res?.candidates || [])
      .filter((image) => image.data_url)
      .map((image, idx) => {
        const rawId = image.id || `hero_${ts}_${nextBatch}_${idx}`;
        const uniqueId = existingIds.has(rawId)
          ? `${rawId}_${ts}_${nextBatch}_${idx}`
          : rawId;
        existingIds.add(uniqueId);
        return {
          ...image,
          id: uniqueId,
          engineId: snapEngineId,
          engineTitle: snapEngineTitle,
          audience: requestedAudience,
          aspectPreset: snapAspect,
          promptZh: snapPromptZh,
          promptEn: snapPromptEn,
          batchSeq: nextBatch,
        };
      });
    if (!list.length) throw new Error(t("comfy.fashionModelGenerationEmpty"));
    heroBatchSeq.value = nextBatch;
    const prevLockedId = selectedHeroId.value;
    const hadLocked = Boolean(
      prevLockedId && heroCandidates.value.some((c) => c.id === prevLockedId),
    );
    const merged = mergeHeroCandidatePool(list, heroCandidates.value, prevLockedId);
    heroCandidates.value = merged;
    pruneGeneratedViewsCache(merged);
    if (!hadLocked) {
      selectedHeroId.value = list[0]?.id || "";
      generatedHeroAudience.value = requestedAudience;
    }
    feedback.value =
      list.length < heroCount.value
        ? {
            tone: "warning",
            text: t("comfy.fashionModelHeroPartialHint", {
              requested: String(heroCount.value),
              count: String(list.length),
            }),
          }
        : {
            tone: "success",
            text: t("comfy.fashionModelHeroDoneHint", { count: String(list.length) }),
          };
  } catch (err: unknown) {
    if (disposed) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    heroGenerating.value = false;
  }
}

async function handleGenerateViews(singleRole?: string) {
  if (!ensureGenerationReady()) return;
  if (!selectedHero.value) {
    feedback.value = {
      tone: "warning",
      text: t("comfy.fashionModelPickHeroFirst"),
    };
    return;
  }
  const hero = selectedHero.value;
  const roles = singleRole ? [singleRole] : [...targetViews.value];
  if (!roles.length) {
    feedback.value = {
      tone: "warning",
      text: t("comfy.fashionModelPickViewsFirst"),
    };
    return;
  }
  if (singleRole) {
    regenRoleBusy.value = singleRole;
  } else {
    viewsGenerating.value = true;
  }
  feedback.value = null;
  try {
    const res = await colabOneCommand<{
      ok?: boolean;
      views?: ColabOneFashionModelImageItem[];
    }>("fashion.model.generate_views", {
      engine: selectedEngine.value,
      hero_data_url: hero.data_url,
      hero_filename: hero.filename,
      views: roles,
      prompt_zh: promptZh.value.trim(),
      prompt_expanded: promptEn.value.trim(),
      prompt_en: promptEn.value.trim(),
      view_prompts: viewPrompts.value,
      aspect_preset: aspectPreset.value,
    });
    if (disposed || hero !== selectedHero.value) return;
    const nextList = (res?.views || []).filter(
      (image) => image.data_url && roles.includes(image.role),
    );
    if (
      roles.some(
        (role) => nextList.filter((image) => image.role === role).length !== 1,
      )
    ) {
      throw new Error(t("comfy.fashionModelGenerationEmpty"));
    }
    if (singleRole && nextList.length > 0) {
      const idx = generatedViews.value.findIndex((v) => v.role === singleRole);
      if (idx >= 0) {
        generatedViews.value = [
          ...generatedViews.value.slice(0, idx),
          nextList[0],
          ...generatedViews.value.slice(idx + 1),
        ];
      } else {
        generatedViews.value = [...generatedViews.value, nextList[0]];
      }
    } else {
      generatedViews.value = nextList;
    }
    feedback.value = {
      tone: "success",
      text: t("comfy.fashionModelViewsDoneHint", {
        count: String(generatedViews.value.length + 1),
      }),
    };
  } catch (err: unknown) {
    if (disposed || hero !== selectedHero.value) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    viewsGenerating.value = false;
    regenRoleBusy.value = "";
  }
}

async function handleSaveToLibrary() {
  if (generationBusy.value || libraryBusy.value) return;
  const views = allCurrentViewsForApply.value;
  if (!views.length) return;
  savingToLibrary.value = true;
  feedback.value = null;
  try {
    const hero = selectedHero.value;
    const effectiveEngine = hero?.engineId || selectedEngine.value;
    const effectivePromptZh = (hero?.promptZh ?? promptZh.value).trim();
    const effectivePromptEn = (hero?.promptEn ?? promptEn.value).trim();
    const name =
      modelName.value.trim() ||
      effectivePromptZh.slice(0, 20) ||
      t("comfy.fashionModelDefaultName");
    const saveRes = await colabOneCommand<{ model?: { id?: string } }>(
      "fashion.models.save",
      {
        name,
        audience: hero?.audience ?? generatedHeroAudience.value ?? selectedAudience.value,
        engine: effectiveEngine,
        prompt_zh: effectivePromptZh,
        prompt_en: effectivePromptEn,
        views,
      },
    );
    if (!saveRes?.model?.id)
      throw new Error(t("comfy.aiProviderResponseInvalid"));
    if (saveRes?.model?.id && libraryThumbs.value[saveRes.model.id]) {
      const nextThumbs = { ...libraryThumbs.value };
      delete nextThumbs[saveRes.model.id];
      libraryThumbs.value = nextThumbs;
    }
    if (disposed) return;
    feedback.value = {
      tone: "success",
      text: t("comfy.fashionModelSavedToLibSuccess", { name }),
    };
    await loadLibrary();
  } catch (err: unknown) {
    if (disposed) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    savingToLibrary.value = false;
  }
}

function handleApplyCurrentToTryOn() {
  if (creationBusy.value || libraryBusy.value) return;
  const views = allCurrentViewsForApply.value;
  if (!views.length) return;
  emit("apply-views", views, {
    audience: generatedHeroAudience.value ?? selectedAudience.value,
  });
  emit("update:open", false);
}

// ---------------------------------------------------------------------------
// AI Model Library & Google Drive Sync
// ---------------------------------------------------------------------------

async function loadLibrary() {
  const request = ++libraryRequest;
  libraryLoading.value = true;
  try {
    const res = await colabOneCommand<{
      ok?: boolean;
      models?: ColabOneFashionModelRecord[];
      can_drive_sync?: boolean;
      drive_folder?: string;
    }>("fashion.models.list");
    if (disposed || request !== libraryRequest) return;
    libraryModels.value = (res?.models || []).map((m) => ({
      ...m,
      views: Array.isArray(m?.views) ? m.views : [],
    }));
    libraryCanDriveSync.value = Boolean(res?.can_drive_sync);
    if (res?.drive_folder) {
      libraryDriveFolder.value = res.drive_folder;
    }
    const nextThumbs: Record<string, string> = {};
    for (const m of libraryModels.value) {
      const version = JSON.stringify([m.updated_at, m.views]);
      if (
        libraryThumbVersions.get(m.id) === version &&
        libraryThumbs.value[m.id]
      ) {
        nextThumbs[m.id] = libraryThumbs.value[m.id];
      }
      libraryThumbVersions.set(m.id, version);
    }
    libraryThumbs.value = nextThumbs;
    for (const id of libraryThumbVersions.keys()) {
      if (!libraryModels.value.some((m) => m.id === id))
        libraryThumbVersions.delete(id);
    }
    // Fetch a cover only while the corresponding library snapshot is current.
    for (const m of libraryModels.value) {
      if (libraryThumbs.value[m.id] || !m.views.length) continue;
      const frontView = m.views.find((v) => v.role === "front") || m.views[0];
      void colabOneCommand<{ data_url?: string }>("fashion.models.asset", {
        id: m.id,
        role: frontView.role,
      })
        .then((asset) => {
          if (!disposed && request === libraryRequest && asset?.data_url) {
            libraryThumbs.value = {
              ...libraryThumbs.value,
              [m.id]: asset.data_url,
            };
          }
        })
        .catch(() => {});
    }
  } catch (err: unknown) {
    if (disposed || request !== libraryRequest) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    if (request === libraryRequest) libraryLoading.value = false;
  }
}

async function handleLibraryDriveSync() {
  if (isShareMode.value || libraryBusy.value) return;
  librarySyncing.value = true;
  feedback.value = null;
  try {
    const res = await colabOneCommand<{
      ok?: boolean;
      uploaded?: number;
      downloaded?: number;
      models?: ColabOneFashionModelRecord[];
    }>("fashion.models.drive.sync");
    if (disposed) return;
    if (res?.models) {
      libraryModels.value = res.models;
    }
    feedback.value = {
      tone: "success",
      text: t("comfy.fashionModelDriveSyncDone", {
        up: String(res?.uploaded ?? 0),
        down: String(res?.downloaded ?? 0),
      }),
    };
    await loadLibrary();
  } catch (err: unknown) {
    if (disposed) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    librarySyncing.value = false;
  }
}

async function handleApplyLibraryModel(model: ColabOneFashionModelRecord) {
  if (libraryBusy.value || generationBusy.value) return;
  const request = ++applyRequest;
  applyingModelId.value = model.id;
  feedback.value = null;
  try {
    const applied: ColabOneAppliedModelView[] = [];
    for (const v of model.views.slice(0, 6)) {
      const asset = await colabOneCommand<{
        role?: string;
        filename?: string;
        mime?: string;
        data_url?: string;
      }>("fashion.models.asset", {
        id: model.id,
        filename: v.filename,
      });
      if (disposed || request !== applyRequest || !props.open) return;
      if (!asset?.data_url)
        throw new Error(t("comfy.fashionModelAssetMissing"));
      applied.push({
        role: v.role,
        filename: asset.filename || v.filename,
        mime: asset.mime || v.mime || "image/png",
        data_url: asset.data_url,
      });
    }
    if (!applied.length) throw new Error(t("comfy.fashionModelAssetMissing"));
    if (applied.length > 0) {
      libraryDrawerOpen.value = false;
      emit("apply-views", applied, {
        audience: model.audience || undefined,
        modelId: model.id || undefined,
        modelName: model.name || undefined,
      });
      emit("update:open", false);
    }
  } catch (err: unknown) {
    if (disposed || request !== applyRequest) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    if (request === applyRequest) applyingModelId.value = "";
  }
}

async function handleDeleteLibraryModel(model: ColabOneFashionModelRecord) {
  if (libraryBusy.value) return;
  deletingModelId.value = model.id;
  libraryRequest++;
  libraryLoading.value = false;
  try {
    await colabOneCommand("fashion.models.delete", {
      id: model.id,
      delete_drive: false,
    });
    if (disposed) return;
    libraryRequest++;
    libraryLoading.value = false;
    libraryModels.value = libraryModels.value.filter((m) => m.id !== model.id);
    if (libraryThumbs.value[model.id]) {
      const nextThumbs = { ...libraryThumbs.value };
      delete nextThumbs[model.id];
      libraryThumbs.value = nextThumbs;
    }
    feedback.value = {
      tone: "info",
      text: t("comfy.fashionModelDeletedHint", { name: model.name }),
    };
  } catch (err: unknown) {
    if (disposed) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    deletingModelId.value = "";
  }
}

function toggleTargetView(roleId: string, checked: boolean) {
  if (checked) {
    if (!targetViews.value.includes(roleId)) {
      targetViews.value = [...targetViews.value, roleId];
    }
  } else {
    targetViews.value = targetViews.value.filter((r) => r !== roleId);
  }
}

function viewRoleLabel(role: string): string {
  switch (role) {
    case "front":
      return t("comfy.fashionRoleFront");
    case "side":
      return t("comfy.fashionRoleSide");
    case "back":
      return t("comfy.fashionRoleBack");
    case "closeup":
      return t("comfy.fashionRoleCloseup");
    case "full_body":
      return t("comfy.fashionRoleFullBody");
    default:
      return role;
  }
}

type ModelPreviewSource = "hero" | "views" | "library";
const previewSource = ref<ModelPreviewSource | null>(null);
const previewActiveKey = ref<string | null>(null);
let releaseStudioBack: (() => void) | null = null;

const studioLightboxItems = computed<ColabOneImageLightboxItem[]>(() => {
  if (previewSource.value === "hero") {
    return heroCandidates.value
      .map((cand, idx) => ({ cand, idx }))
      .filter(({ cand }) => Boolean(cand.data_url))
      .map(({ cand, idx }) => ({
        key: cand.id || `hero-${idx}`,
        src: cand.data_url,
        filename: cand.filename || `#${idx + 1}`,
        primaryBadge:
          selectedHero.value?.id === cand.id
            ? t("comfy.fashionModelHeroPickedBadge")
            : `#${idx + 1}`,
        secondaryBadge: cand.engineTitle || undefined,
        thumbLabel: `#${idx + 1}`,
      }));
  }
  if (previewSource.value === "views") {
    return allCurrentViewsForApply.value
      .map((vw, idx) => ({ vw, idx }))
      .filter(({ vw }) => Boolean(vw.data_url))
      .map(({ vw, idx }) => {
        const label = viewRoleLabel(vw.role);
        return {
          key: `${vw.role}-${idx}`,
          src: vw.data_url,
          filename: vw.filename || label,
          primaryBadge: label,
          secondaryBadge:
            vw.role === "front" ? t("comfy.fashionModelAnchorTag") : undefined,
          thumbLabel: label,
        };
      });
  }
  if (previewSource.value === "library") {
    return libraryModels.value
      .filter((m) => Boolean(libraryThumbs.value[m.id]))
      .map((m, idx) => ({
        key: m.id,
        src: libraryThumbs.value[m.id] || "",
        filename: m.name,
        primaryBadge: t("comfy.fashionModelViewsCountTag", {
          count: String(m.views.length),
        }),
        secondaryBadge: m.engine || undefined,
        thumbLabel: `#${idx + 1}`,
      }));
  }
  return [];
});

const studioLightboxOpen = computed(
  () =>
    Boolean(previewSource.value && previewActiveKey.value) &&
    studioLightboxItems.value.some((item) => item.key === previewActiveKey.value),
);

function openStudioPreview(source: ModelPreviewSource, key: string) {
  previewSource.value = source;
  previewActiveKey.value = key;
}

function closeStudioPreview() {
  previewSource.value = null;
  previewActiveKey.value = null;
}

function selectStudioPreviewKey(key: string) {
  if (studioLightboxItems.value.some((item) => item.key === key)) {
    previewActiveKey.value = key;
  }
}

watch(studioLightboxOpen, (isOpen) => {
  if (!isOpen && previewSource.value !== null) {
    closeStudioPreview();
  }
});

watch(selectedAudience, () => {
  if (suppressAudiencePromptReset) {
    suppressAudiencePromptReset = false;
    refreshOfflineChips();
    return;
  }
  promptEn.value = "";
  viewPrompts.value = {};
  safetyNote.value = "";
  refreshOfflineChips();
});

watch([dirStyle, dirVibe], () => {
  refreshOfflineChips();
});

watch(colabOneLocaleCode, refreshOfflineChips);

watch(
  () => props.open,
  (isOpen) => {
    releaseStudioBack?.();
    releaseStudioBack = null;
    if (!isOpen) {
      closeStudioPreview();
      libraryDrawerOpen.value = false;
      inspirationModalOpen.value = false;
      activeTab.value = "create";
      cancelFeedbackScroll?.();
      cancelFeedbackScroll = null;
      applyRequest++;
      applyingModelId.value = "";
      return;
    }
    releaseStudioBack = registerColabOneOverlayBack(() => {
      if (inspirationModalOpen.value) {
        inspirationModalOpen.value = false;
        return false;
      }
      if (libraryDrawerOpen.value) {
        closeLibraryDrawer();
        return false;
      }
      emit("update:open", false);
    });
    feedback.value = null;
    if (props.initialTab === "library") {
      activeTab.value = "library";
      libraryDrawerOpen.value = true;
    } else {
      activeTab.value = "create";
      libraryDrawerOpen.value = false;
      if (remoteGenActive.value) {
        currentStep.value = "hero";
      }
    }
    if (!currentChips.value.length) {
      refreshOfflineChips();
    }
    // Smart default engine: keep Qwen-Image-2.1 default (East Asian & kidswear priority);
    // if GPU is offline and Volcengine API is already configured, user can still switch with 1 click.
    void loadLibrary();
  },
  { immediate: true },
);
function onInspKeywordsPressEnter(ev?: KeyboardEvent) {
  if (ev && (ev.isComposing || ev.keyCode === 229)) return;
  refreshOfflineChips();
}
</script>

<template>
  <AModal
    :open="open"
    :width="'min(95vw, 980px)'"
    :centered="true"
    :footer="null"
    :mask-closable="!creationBusy"
    :z-index="1030"
    wrap-class-name="co-model-studio-modal-wrap"
    @cancel="emit('update:open', false)"
  >
    <template #title>
      <div class="co-ms-head">
        <div class="co-ms-head-left">
          <PhUserFocus :size="20" weight="duotone" class="co-ms-head-icon" />
          <span>{{ t("comfy.fashionModelStudioTitle") }}</span>
        </div>
        <div class="co-ms-head-right">
          <AButton
            size="small"
            class="co-ms-lib-drawer-btn"
            data-testid="model-studio-tab-library"
            @click="openLibraryDrawer"
          >
            <template #icon><PhFolderUser :size="14" weight="duotone" /></template>
            <span>{{ t("comfy.fashionModelStudioTabLibrary") }}</span>
            <span class="co-ms-count-pill">{{ libraryModels.length }}</span>
          </AButton>
          <AButton
            v-if="externalApiAllowed"
            size="small"
            data-testid="model-studio-open-api-config"
            @click="emit('open-provider-config')"
          >
            <template #icon><PhKey :size="13" /></template>
            {{ t("comfy.aiProviderConfigBtn") }}
          </AButton>
        </div>
      </div>
    </template>

    <div class="co-ms-root" data-testid="fashion-model-studio-modal">
      <!-- Top Full-Width Guided Wizard Stepper -->
      <ColabOneWizardStepper
        :steps="wizardSteps"
        :active-id="activeStepId"
        :aria-label="t('comfy.fashionModelWizardAria')"
        test-id="model-studio-stepper"
        step-test-id-prefix="model-studio-step"
        @select="goToStep"
      />

      <!-- Scrollable Focused Single-Step Body -->
      <div
        ref="stepScrollRef"
        class="co-ms-step-scroll"
        data-testid="model-studio-step-body"
      >
        <div
          v-if="feedback"
          ref="feedbackBannerRef"
          class="co-ms-alert-wrap"
          data-testid="model-studio-feedback-banner"
        >
          <AAlert
            :type="feedback.tone"
            show-icon
            closable
            :message="feedback.text"
            class="co-ms-alert"
            @close="feedback = null"
          />
        </div>

        <!-- Live Deployment, Weight Download & Generation Progress Card -->
        <div
          v-if="showGenProgress"
          ref="progressCardRef"
          class="co-ms-progress-card"
          role="status"
          aria-live="polite"
          data-testid="model-studio-progress-card"
        >
          <div class="co-ms-progress-head">
            <div class="co-ms-progress-title-row">
              <PhSpinnerGap :size="15" class="co-spin co-ms-progress-spin" />
              <strong class="co-ms-progress-msg">{{
                genProgressMessage
              }}</strong>
            </div>
            <div class="co-ms-progress-metrics">
              <ATag color="blue" class="co-ms-mini-tag">
                <ColabOneBrandIcon
                  v-if="resolveColabOneEngineBrand(selectedEngine)"
                  :name="resolveColabOneEngineBrand(selectedEngine)!"
                  :size="11"
                />
                <span>{{ genProgressSpecBadge }}</span>
              </ATag>
              <span class="co-ms-progress-elapsed">
                <PhClock :size="12" aria-hidden="true" />
                <span>{{
                  t("task.elapsedLive", { duration: genElapsedText })
                }}</span>
              </span>
              <span
                v-if="genProgressPercent !== null"
                class="co-ms-progress-pct"
              >
                {{ genProgressPercent }}%
              </span>
            </div>
          </div>

          <AProgress
            :percent="genProgressPercent ?? 12"
            status="active"
            :show-info="false"
            size="small"
          />

          <div
            v-if="genDownloadSummary"
            class="co-ms-progress-dl"
            data-testid="model-studio-progress-download"
          >
            <span>{{ genDownloadSummary.primary }}</span>
            <span v-if="genDownloadSummary.etaText" aria-hidden="true">·</span>
            <span v-if="genDownloadSummary.etaText">{{
              genDownloadSummary.etaText
            }}</span>
            <span v-if="genDownloadSummary.filename" aria-hidden="true">·</span>
            <span
              v-if="genDownloadSummary.filename"
              class="co-ms-progress-dl-file"
            >
              {{
                genDownloadSummary.fileCounter
                  ? `[${genDownloadSummary.fileCounter}] ${genDownloadSummary.filename}`
                  : genDownloadSummary.filename
              }}
            </span>
          </div>

          <div
            v-if="genRecentLogs.length > 0"
            class="co-ms-progress-logs"
            data-testid="model-studio-progress-logs"
          >
            <div
              v-for="entry in genRecentLogs"
              :key="entry.seq"
              class="co-ms-progress-log-line"
            >
              {{ tb(entry.message) }}
            </div>
          </div>
        </div>

        <!-- STEP 1: Unified Setup, Engine Switcher & Rolling Gacha Candidate Pool -->
        <div
          v-if="activeStepId === 'hero'"
          class="co-ms-create-pane"
          data-testid="model-studio-panel-hero"
        >
          <!-- Compact Top Workbench -->
          <div class="co-ms-section co-ms-workbench">
            <div class="co-ms-wb-meta-row">
              <div class="co-ms-wb-field">
                <span class="co-ms-wb-label">{{ t("comfy.fashionModelInspAudienceLabel") }}</span>
                <ASelect
                  v-model:value="selectedAudience"
                  :disabled="creationBusy"
                  style="width: 100%"
                  :dropdown-match-select-width="false"
                  data-testid="model-studio-audience-select"
                >
                  <ASelectOption
                    v-for="aud in audienceOptions"
                    :key="aud.id"
                    :value="aud.id"
                  >
                    {{ t(aud.labelKey) }}
                  </ASelectOption>
                </ASelect>
              </div>

              <div class="co-ms-wb-field">
                <span class="co-ms-wb-label">{{ t("comfy.fashionApiAspectLabel") }}</span>
                <ASelect
                  v-model:value="aspectPreset"
                  :disabled="creationBusy"
                  style="width: 100%"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption value="3:4">{{
                    t("comfy.fashionModelAspectPortrait")
                  }}</ASelectOption>
                  <ASelectOption value="4:5">{{
                    t("comfy.fashionModelAspectCommerce")
                  }}</ASelectOption>
                  <ASelectOption value="1:1">{{
                    t("comfy.fashionModelAspectSquare")
                  }}</ASelectOption>
                </ASelect>
              </div>

              <div class="co-ms-wb-field">
                <div class="co-ms-wb-label-row">
                  <span class="co-ms-wb-label">{{ t("comfy.fashionModelEngineLabel") }}</span>
                  <button
                    v-if="currentEngineSpec && !currentEngineSpec.ready && currentEngineSpec.isApi"
                    type="button"
                    class="co-ms-inline-config-link"
                    @click="
                      emit(
                        'open-provider-config',
                        currentEngineSpec.id === 'api_openai' ? 'openai' : 'volcengine',
                      )
                    "
                  >
                    {{ t("comfy.fashionModelEngineNeedApi") }}
                  </button>
                </div>
                <ASelect
                  v-model:value="selectedEngine"
                  :disabled="creationBusy"
                  style="width: 100%"
                  :dropdown-match-select-width="false"
                  data-testid="model-studio-engine-select"
                >
                  <ASelectOption
                    v-for="eng in engineOptions"
                    :key="eng.id"
                    :value="eng.id"
                  >
                    <div class="co-ms-engine-opt">
                      <span class="co-ms-engine-opt-left">
                        <ColabOneBrandIcon :name="eng.brand" :size="14" />
                        <span>{{ eng.title }}</span>
                      </span>
                      <span class="co-ms-engine-opt-right">
                        <span class="co-ms-engine-opt-badge">{{ eng.badge }}</span>
                        <span
                          class="co-ms-engine-dot"
                          :class="eng.ready ? 'is-ready' : 'is-pending'"
                        />
                      </span>
                    </div>
                  </ASelectOption>
                </ASelect>
              </div>
            </div>

            <div class="co-ms-prompt-box">
              <!-- Block 1: User's Original Prompt -->
              <div
                class="co-ms-prompt-block"
                data-testid="model-studio-prompt-original-block"
              >
                <div class="co-ms-prompt-block-head">
                  <div class="co-ms-prompt-block-title-wrap">
                    <span class="co-ms-prompt-block-title">
                      {{ t("comfy.fashionModelPromptOriginalTitle") }}
                    </span>
                    <span class="co-ms-prompt-block-sub">
                      {{ t("comfy.fashionModelPromptOriginalSub") }}
                    </span>
                  </div>
                  <div class="co-ms-prompt-tools">
                    <AButton
                      size="small"
                      type="primary"
                      ghost
                      :disabled="creationBusy"
                      data-testid="model-studio-open-inspiration-btn"
                      @click="openInspirationModal"
                    >
                      <template #icon><PhSparkle :size="13" /></template>
                      <span>{{ t("comfy.fashionModelInspOpenBtn") }}</span>
                      <span v-if="activeDirectionCount > 0" class="co-ms-dir-count">
                        {{ activeDirectionCount }}
                      </span>
                    </AButton>
                    <AButton
                      v-if="externalApiAllowed"
                      size="small"
                      :loading="aiExpandLoading"
                      :disabled="creationBusy"
                      data-testid="model-studio-ai-expand-btn"
                      @click="handleAIExpandPrompt"
                    >
                      <template v-if="!aiExpandLoading" #icon>
                        <PhMagicWand :size="13" />
                      </template>
                      {{ t("comfy.fashionModelAiExpandBtn") }}
                    </AButton>
                  </div>
                </div>
                <AInput.TextArea
                  :value="promptZh"
                  :disabled="creationBusy"
                  :rows="2"
                  :placeholder="t('comfy.fashionModelPromptPlaceholder')"
                  data-testid="model-studio-prompt-input"
                  @update:value="onUserEditPromptZh"
                />
              </div>

              <!-- Block 2: Separate AI-Expanded Chinese Prompt -->
              <div
                v-if="promptEn"
                class="co-ms-prompt-block is-expanded"
                data-testid="model-studio-prompt-expanded-block"
              >
                <div class="co-ms-prompt-block-head">
                  <div class="co-ms-prompt-block-title-wrap">
                    <PhSparkle
                      :size="13"
                      weight="duotone"
                      class="co-ms-prompt-block-icon"
                    />
                    <span class="co-ms-prompt-block-title">
                      {{ t("comfy.fashionModelPromptExpandedTitle") }}
                    </span>
                    <ATag color="success" class="co-ms-mini-tag">
                      {{ t("comfy.fashionModelPromptExpandedActiveTag") }}
                    </ATag>
                  </div>
                  <AButton
                    size="small"
                    type="text"
                    :disabled="creationBusy"
                    data-testid="model-studio-clear-expanded-btn"
                    @click="clearExpandedPrompt"
                  >
                    {{ t("comfy.fashionModelPromptClearExpandedBtn") }}
                  </AButton>
                </div>
                <AInput.TextArea
                  :value="promptEn"
                  @update:value="onUserEditPromptEn"
                  :disabled="creationBusy"
                  :rows="3"
                  class="co-ms-en-textarea"
                  data-testid="model-studio-prompt-en-input"
                />
              </div>

              <p v-if="safetyNote" class="co-ms-safety-note">{{ safetyNote }}</p>
            </div>
          </div>

          <!-- Full-Height Rolling Gacha Candidate Pool -->
          <div class="co-ms-section co-ms-fill-section">
            <div class="co-ms-section-head">
              <div class="co-ms-pool-head-left">
                <span class="co-ms-section-title">{{
                  t("comfy.fashionModelStep1GridTitle")
                }}</span>
                <ATag
                  v-if="heroCandidates.length > 0"
                  color="blue"
                  :bordered="false"
                  class="co-ms-mini-tag"
                  data-testid="model-studio-pool-count"
                >
                  {{
                    t("comfy.fashionModelPoolCountTag", {
                      count: String(heroCandidates.length),
                      max: String(MAX_HERO_CANDIDATE_POOL),
                    })
                  }}
                </ATag>
                <span v-if="heroCandidates.length > 0" class="co-ms-section-sub">
                  {{ t("comfy.fashionModelStep1GridSub") }}
                </span>
              </div>
              <div class="co-ms-prompt-bar-right">
                <ASelect
                  :disabled="creationBusy"
                  v-model:value="heroCount"
                  size="small"
                  style="width: 96px"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption :value="2">{{
                    t("comfy.fashionModelCandidateCount", { count: "2" })
                  }}</ASelectOption>
                  <ASelectOption :value="3">{{
                    t("comfy.fashionModelCandidateCount", { count: "3" })
                  }}</ASelectOption>
                  <ASelectOption :value="4">{{
                    t("comfy.fashionModelCandidateCount", { count: "4" })
                  }}</ASelectOption>
                </ASelect>
                <AButton
                  size="small"
                  type="primary"
                  :loading="heroGenerating"
                  :disabled="creationBusy || aiExpandLoading"
                  data-testid="model-studio-gen-hero-btn"
                  @click="handleGenerateHero"
                >
                  <template #icon>
                    <PhSpinnerGap
                      v-if="heroGenerating"
                      :size="14"
                      class="co-spin"
                    />
                    <PhSparkle v-else :size="14" />
                  </template>
                  {{
                    heroCandidates.length > 0
                      ? t("comfy.fashionModelRollMoreBtn", {
                          count: String(heroCount),
                        })
                      : t("comfy.fashionModelStep1Btn")
                  }}
                </AButton>
                <APopconfirm
                  v-if="heroCandidates.length > 0"
                  :title="t('comfy.fashionModelClearPoolConfirm')"
                  :ok-text="t('common.confirm')"
                  :cancel-text="t('common.cancel')"
                  :ok-button-props="{ danger: true }"
                  :overlay-style="{ zIndex: 1045 }"
                  @confirm="clearHeroCandidatePool"
                >
                  <AButton
                    size="small"
                    type="text"
                    danger
                    :disabled="creationBusy"
                    data-testid="model-studio-clear-pool-btn"
                  >
                    {{ t("comfy.fashionModelClearPoolBtn") }}
                  </AButton>
                </APopconfirm>
              </div>
            </div>

            <div
              v-if="heroCandidates.length > 0"
              class="co-ms-hero-grid"
              data-testid="model-studio-hero-grid"
            >
              <div
                v-for="(cand, idx) in heroCandidates"
                :key="cand.id || idx"
                class="co-ms-hero-card-wrap"
                :class="{ 'is-selected': selectedHero?.id === cand.id }"
                :data-testid="`model-studio-hero-card-${idx}`"
              >
                <div
                  class="co-ms-hero-media"
                  :class="heroAspectClass(cand.aspectPreset)"
                >
                  <button
                    type="button"
                    class="co-ms-hero-card"
                    :disabled="creationBusy"
                    @click="selectHero(cand.id || '')"
                  >
                    <img
                      :src="cand.data_url"
                      :alt="cand.filename"
                      class="co-ms-hero-img"
                    />
                    <span
                      v-if="selectedHero?.id === cand.id"
                      class="co-ms-hero-check"
                    >
                      <PhCheck :size="13" weight="bold" />
                      {{ t("comfy.fashionModelHeroPickedBadge") }}
                    </span>
                    <span
                      v-else-if="heroBatchSeq > 1 && cand.batchSeq === heroBatchSeq"
                      class="co-ms-hero-new-pill"
                    >
                      {{ t("comfy.fashionModelLatestTag") }}
                    </span>
                  </button>
                  <button
                    type="button"
                    class="co-ms-hero-remove-btn"
                    :title="t('comfy.fashionModelRemoveCardTip')"
                    :aria-label="t('comfy.fashionModelRemoveCardTip')"
                    :disabled="creationBusy"
                    data-testid="model-studio-hero-remove-btn"
                    @click.stop="removeHeroCandidate(cand.id || '')"
                  >
                    <PhX :size="12" weight="bold" />
                  </button>
                </div>
                <div class="co-ms-hero-meta-bar">
                  <span
                    class="co-ms-hero-engine-tag"
                    :title="`${cand.engineTitle || currentEngineTitle}${cand.promptZh ? ' · ' + cand.promptZh : ''}`"
                  >
                    {{ cand.engineTitle || currentEngineTitle }}
                  </span>
                  <div class="co-ms-hero-card-actions">
                    <button
                      type="button"
                      class="co-ms-card-mini-btn"
                      :title="t('comfy.fashionModelReuseSettingsTip')"
                      :aria-label="t('comfy.fashionModelReuseSettingsTip')"
                      :disabled="creationBusy"
                      data-testid="model-studio-hero-reuse-btn"
                      @click.stop="reuseHeroCandidateSettings(cand)"
                    >
                      <PhArrowCounterClockwise :size="12" aria-hidden="true" />
                    </button>
                    <button
                      v-if="cand.data_url"
                      type="button"
                      class="co-ms-card-mini-btn"
                      :title="t('outputGallery.viewFullImage')"
                      :aria-label="t('outputGallery.viewFullImage')"
                      :data-testid="`model-studio-hero-zoom-${cand.id || idx}`"
                      @click.stop="openStudioPreview('hero', cand.id || `hero-${idx}`)"
                    >
                      <PhMagnifyingGlassPlus :size="12" aria-hidden="true" />
                    </button>
                  </div>
                </div>
              </div>
            </div>
            <div v-else class="co-ms-step-empty">
              <PhSparkle :size="26" weight="duotone" class="co-ms-empty-icon" />
              <p>{{ t("comfy.fashionModelStepHeroEmptyHint") }}</p>
            </div>
          </div>
        </div>

        <!-- STEP 3: Optional Multi-View Turnaround, Naming & Apply -->
        <div
          v-else-if="activeStepId === 'views'"
          class="co-ms-create-pane"
          data-testid="model-studio-panel-views"
        >
          <div v-if="!selectedHero" class="co-ms-prereq-card">
            <PhWarningCircle :size="28" weight="duotone" class="co-ms-head-icon" />
            <strong>{{ t("comfy.fashionModelStepNeedHeroTitle") }}</strong>
            <p>{{ t("comfy.fashionModelStepNeedHeroDesc") }}</p>
            <AButton type="primary" @click="goToStep('hero')">
              {{ t("comfy.fashionModelStepGoHeroBtn") }}
            </AButton>
          </div>

          <div v-else class="co-ms-section co-ms-fill-section">
            <div class="co-ms-section-head">
              <span class="co-ms-section-title">{{
                t("comfy.fashionModelStep2Title")
              }}</span>
              <AButton
                type="primary"
                ghost
                :loading="viewsGenerating"
                :disabled="creationBusy || aiExpandLoading || !targetViews.length"
                data-testid="model-studio-gen-views-btn"
                @click="handleGenerateViews()"
              >
                <template #icon><PhArrowsClockwise :size="14" /></template>
                {{ t("comfy.fashionModelStep2Btn") }}
              </AButton>
            </div>

            <div class="co-ms-angle-checks">
              <ACheckbox
                v-for="ang in viewAngleOptions"
                :key="ang.id"
                :checked="targetViews.includes(ang.id)"
                :disabled="creationBusy"
                @change="
                  (e: any) => toggleTargetView(ang.id, Boolean(e.target?.checked))
                "
              >
                {{ t(ang.labelKey) }}
              </ACheckbox>
            </div>

            <div class="co-ms-views-grid">
              <div class="co-ms-view-card is-anchor">
                <button
                  type="button"
                  class="co-ms-view-img-btn"
                  :title="t('outputGallery.viewFullImage')"
                  :aria-label="`${viewRoleLabel('front')} - ${t('outputGallery.viewFullImage')}`"
                  data-testid="model-studio-view-zoom-front"
                  @click="openStudioPreview('views', 'front-0')"
                >
                  <img
                    :src="selectedHero.data_url"
                    alt="front"
                    class="co-ms-view-img"
                  />
                  <span class="co-ms-view-zoom-pill" aria-hidden="true">
                    <PhMagnifyingGlassPlus :size="14" />
                  </span>
                </button>
                <div class="co-ms-view-foot">
                  <ATag color="blue" class="co-ms-mini-tag">{{
                    viewRoleLabel("front")
                  }}</ATag>
                  <span class="co-ms-anchor-tag">{{
                    t("comfy.fashionModelAnchorTag")
                  }}</span>
                </div>
              </div>
              <div
                v-for="(vw, vwIdx) in generatedViews"
                :key="vw.role"
                class="co-ms-view-card"
              >
                <button
                  type="button"
                  class="co-ms-view-img-btn"
                  :title="t('outputGallery.viewFullImage')"
                  :aria-label="`${viewRoleLabel(vw.role)} - ${t('outputGallery.viewFullImage')}`"
                  :data-testid="`model-studio-view-zoom-${vw.role}`"
                  @click="openStudioPreview('views', `${vw.role}-${vwIdx + 1}`)"
                >
                  <img :src="vw.data_url" :alt="vw.role" class="co-ms-view-img" />
                  <span class="co-ms-view-zoom-pill" aria-hidden="true">
                    <PhMagnifyingGlassPlus :size="14" />
                  </span>
                </button>
                <div class="co-ms-view-foot">
                  <ATag class="co-ms-mini-tag">{{ viewRoleLabel(vw.role) }}</ATag>
                  <AButton
                    size="small"
                    type="text"
                    :loading="regenRoleBusy === vw.role"
                    :disabled="creationBusy || aiExpandLoading"
                    @click="handleGenerateViews(vw.role)"
                  >
                    {{ t("comfy.fashionModelRegenAngleBtn") }}
                  </AButton>
                </div>
              </div>
            </div>

            <div class="co-ms-name-bar">
              <AInput
                v-model:value="modelName"
                :placeholder="t('comfy.fashionModelNamePlaceholder')"
                style="max-width: 360px"
              />
            </div>
          </div>
        </div>
      </div>

      <!-- Pinned Stepper Footer -->
      <footer class="co-ms-footer">
        <div class="co-ms-footer-left">
          <AButton @click="emit('update:open', false)">
            {{ t("common.close") }}
          </AButton>
          <APopconfirm
            v-if="hasDraftContent"
            :title="t('comfy.fashionModelStepResetConfirm')"
            :ok-text="t('common.confirm')"
            :cancel-text="t('common.cancel')"
            :ok-button-props="{ danger: true }"
            :overlay-style="{ zIndex: 1045 }"
            @confirm="resetDraft"
          >
            <AButton
              type="text"
              :disabled="creationBusy"
              data-testid="model-studio-reset-draft-btn"
            >
              <template #icon><PhArrowCounterClockwise :size="13" /></template>
              {{ t("comfy.fashionModelStepResetDraftBtn") }}
            </AButton>
          </APopconfirm>
        </div>
        <div class="co-ms-footer-right">
          <AButton
            v-if="activeStepIndex > 0"
            data-testid="model-studio-prev-step-btn"
            @click="goPrevStep"
          >
            <template #icon><PhCaretLeft :size="14" /></template>
            {{ t("comfy.fashionModelStepPrevBtn") }}
          </AButton>
          <AButton
            v-if="activeStepId === 'hero' && selectedHero"
            :disabled="creationBusy || libraryBusy"
            data-testid="model-studio-quick-apply-btn"
            @click="handleApplyCurrentToTryOn"
          >
            <template #icon><PhCheckCircle :size="14" /></template>
            {{
              t("comfy.fashionModelApplyTryOnBtn", {
                count: String(allCurrentViewsForApply.length),
              })
            }}
          </AButton>
          <AButton
            v-if="!isLastStep"
            type="primary"
            data-testid="model-studio-next-step-btn"
            @click="goNextStep"
          >
            {{
              t("comfy.fashionModelStepNextBtn", {
                step: nextStepMeta?.title || "",
              })
            }}
            <PhCaretRight :size="14" style="margin-left: 4px" />
          </AButton>
          <template v-else-if="selectedHero">
            <AButton
              :loading="savingToLibrary"
              :disabled="creationBusy || libraryBusy"
              data-testid="model-studio-save-lib-btn"
              @click="handleSaveToLibrary"
            >
              <template #icon><PhFloppyDisk :size="14" /></template>
              {{ t("comfy.fashionModelSaveLibBtn") }}
            </AButton>
            <AButton
              type="primary"
              data-testid="model-studio-apply-tryon-btn"
              :disabled="creationBusy || libraryBusy"
              @click="handleApplyCurrentToTryOn"
            >
              <template #icon><PhCheckCircle :size="14" /></template>
              {{
                t("comfy.fashionModelApplyTryOnBtn", {
                  count: String(allCurrentViewsForApply.length),
                })
              }}
            </AButton>
          </template>
        </div>
      </footer>
    </div>

    <!-- Slide-Over Persistent AI Model Library Drawer -->
    <ADrawer
      v-model:open="libraryDrawerOpen"
      placement="right"
      :width="'min(92vw, 520px)'"
      :z-index="1038"
      :root-style="{ zIndex: 1038 }"
      root-class-name="co-model-studio-library-drawer-root"
    >
      <template #title>
        <div class="co-ms-drawer-title">
          <PhFolderUser :size="18" weight="duotone" class="co-ms-head-icon" />
          <span>{{ t("comfy.fashionModelStudioTabLibrary") }}</span>
          <span class="co-ms-count-pill">{{ libraryModels.length }}</span>
        </div>
      </template>

      <div class="co-ms-library-pane" data-testid="model-studio-library-drawer">
        <div
          v-if="feedback"
          class="co-ms-alert-wrap"
          data-testid="model-studio-drawer-feedback-banner"
        >
          <AAlert
            :type="feedback.tone"
            show-icon
            closable
            :message="feedback.text"
            class="co-ms-alert"
            @close="feedback = null"
          />
        </div>
        <div class="co-ms-lib-toolbar">
          <div class="co-ms-lib-info">
            <span class="co-ms-section-title">
              {{
                t("comfy.fashionModelLibSummary", {
                  count: String(libraryModels.length),
                })
              }}
            </span>
            <span v-if="!isShareMode" class="co-ms-lib-drive-path">{{ libraryDriveFolder }}</span>
          </div>
          <div class="co-ms-lib-actions">
            <AButton
              size="small"
              :loading="libraryLoading"
              :disabled="libraryBusy"
              @click="loadLibrary"
            >
              <template #icon><PhArrowsClockwise :size="13" /></template>
              {{ t("common.refresh") }}
            </AButton>
            <AButton
              v-if="!isShareMode"
              size="small"
              type="primary"
              ghost
              :loading="librarySyncing"
              :disabled="libraryBusy || !libraryCanDriveSync"
              data-testid="model-library-drive-sync-btn"
              @click="handleLibraryDriveSync"
            >
              <template #icon><ColabOneBrandIcon name="google-drive" :size="14" /></template>
              {{ t("comfy.fashionModelDriveSyncBtn") }}
            </AButton>
          </div>
        </div>

        <div
          v-if="!libraryModels.length && !libraryLoading"
          class="co-ms-lib-empty"
        >
          <PhFolderUser :size="36" weight="duotone" class="co-ms-empty-icon" />
          <p>{{ t("comfy.fashionModelLibEmptyDesc") }}</p>
          <AButton type="primary" @click="closeLibraryDrawer">
            {{ t("comfy.fashionModelLibGoCreateBtn") }}
          </AButton>
        </div>

        <div v-else class="co-ms-lib-grid">
          <div
            v-for="m in libraryModels"
            :key="m.id"
            class="co-ms-lib-card"
            :data-testid="`model-lib-card-${m.id}`"
          >
            <div class="co-ms-lib-thumb-wrap">
              <button
                v-if="libraryThumbs[m.id]"
                type="button"
                class="co-ms-lib-thumb-btn"
                :title="t('outputGallery.viewFullImage')"
                :aria-label="`${m.name} - ${t('outputGallery.viewFullImage')}`"
                :data-testid="`model-lib-zoom-${m.id}`"
                @click="openStudioPreview('library', m.id)"
              >
                <img
                  :src="libraryThumbs[m.id]"
                  :alt="m.name"
                  class="co-ms-lib-thumb"
                />
                <span class="co-ms-view-zoom-pill" aria-hidden="true">
                  <PhMagnifyingGlassPlus :size="14" />
                </span>
              </button>
              <div v-else class="co-ms-lib-thumb-placeholder">
                <PhUserFocus :size="28" />
              </div>
              <ATag
                v-if="m.drive_synced"
                color="success"
                class="co-ms-lib-drive-tag"
              >
                <ColabOneBrandIcon name="google-drive" :size="11" />
                <span>{{ t("comfy.fashionModelDriveSyncedTag") }}</span>
              </ATag>
            </div>
            <div class="co-ms-lib-meta">
              <div class="co-ms-lib-name" :title="m.name">{{ m.name }}</div>
              <div class="co-ms-lib-tags">
                <ATag class="co-ms-mini-tag">
                  {{
                    t("comfy.fashionModelViewsCountTag", {
                      count: String(m.views.length),
                    })
                  }}
                </ATag>
                <ATag v-if="m.engine" class="co-ms-mini-tag">
                  <ColabOneBrandIcon
                    v-if="resolveColabOneEngineBrand(m.engine)"
                    :name="resolveColabOneEngineBrand(m.engine)!"
                    :size="11"
                  />
                  <span>{{ m.engine }}</span>
                </ATag>
              </div>
              <div class="co-ms-lib-card-actions">
                <AButton
                  size="small"
                  type="primary"
                  :loading="applyingModelId === m.id"
                  :disabled="libraryBusy || generationBusy"
                  @click="handleApplyLibraryModel(m)"
                >
                  {{ t("comfy.fashionModelUseThisBtn") }}
                </AButton>
                <APopconfirm
                  :title="`${t('common.confirmDelete')} ${m.name}?`"
                  :ok-text="t('common.confirmDelete')"
                  :cancel-text="t('common.cancel')"
                  ok-type="danger"
                  :disabled="libraryBusy"
                  @confirm="handleDeleteLibraryModel(m)"
                >
                  <AButton
                    size="small"
                    danger
                    type="text"
                    :loading="deletingModelId === m.id"
                    :disabled="libraryBusy"
                    :aria-label="t('common.delete')"
                  >
                    <template #icon><PhTrash :size="13" /></template>
                  </AButton>
                </APopconfirm>
              </div>
            </div>
          </div>
        </div>
      </div>
    </ADrawer>

    <!-- Directional Model Inspiration Workshop Modal -->
    <AModal
      :open="inspirationModalOpen"
      :width="'min(92vw, 740px)'"
      :centered="true"
      :footer="null"
      :z-index="1050"
      wrap-class-name="co-ms-insp-modal-wrap"
      @update:open="(val) => (inspirationModalOpen = val)"
    >
      <template #title>
        <div class="co-ms-insp-modal-title">
          <PhSparkle :size="17" weight="duotone" class="co-ms-head-icon" />
          <span>{{ t("comfy.fashionModelInspModalTitle") }}</span>
          <ATag
            v-if="activeDirectionCount > 0"
            color="blue"
            :bordered="false"
            class="co-ms-mini-tag"
          >
            {{ activeDirectionCount }}
          </ATag>
        </div>
      </template>

      <div class="co-ms-insp-body" data-testid="model-studio-inspiration-modal">
        <div class="co-ms-insp-filters">
          <div class="co-ms-insp-filter-row">
            <span class="co-ms-insp-filter-label">{{
              t("comfy.fashionModelInspAudienceLabel")
            }}</span>
            <div class="co-ms-audience-pills">
              <button
                v-for="aud in audienceOptions"
                :key="aud.id"
                type="button"
                class="co-ms-aud-pill"
                :disabled="creationBusy"
                :class="{ 'is-active': selectedAudience === aud.id }"
                :data-testid="`model-studio-dir-aud-${aud.id}`"
                @click="selectedAudience = aud.id"
              >
                {{ t(aud.labelKey) }}
              </button>
            </div>
          </div>

          <div class="co-ms-insp-filter-row">
            <span class="co-ms-insp-filter-label">{{
              t("comfy.fashionModelInspStyleLabel")
            }}</span>
            <div class="co-ms-audience-pills">
              <button
                v-for="opt in styleDirectionOptions"
                :key="opt.id"
                type="button"
                class="co-ms-aud-pill"
                :disabled="creationBusy"
                :class="{ 'is-active': dirStyle === opt.id }"
                :data-testid="`model-studio-dir-style-${opt.id}`"
                @click="dirStyle = opt.id"
              >
                {{ t(opt.labelKey) }}
              </button>
            </div>
          </div>

          <div class="co-ms-insp-filter-row">
            <span class="co-ms-insp-filter-label">{{
              t("comfy.fashionModelInspVibeLabel")
            }}</span>
            <div class="co-ms-audience-pills">
              <button
                v-for="opt in vibeDirectionOptions"
                :key="opt.id"
                type="button"
                class="co-ms-aud-pill"
                :disabled="creationBusy"
                :class="{ 'is-active': dirVibe === opt.id }"
                :data-testid="`model-studio-dir-vibe-${opt.id}`"
                @click="dirVibe = opt.id"
              >
                {{ t(opt.labelKey) }}
              </button>
            </div>
          </div>

          <div class="co-ms-insp-filter-row">
            <span class="co-ms-insp-filter-label">{{
              t("comfy.fashionModelInspKeywordsLabel")
            }}</span>
            <AInput
              v-model:value="dirKeywords"
              size="small"
              allow-clear
              :placeholder="t('comfy.fashionModelInspKeywordsPlaceholder')"
              data-testid="model-studio-insp-keywords"
              @press-enter="onInspKeywordsPressEnter"
            />
          </div>

          <div class="co-ms-insp-toolbar">
            <AButton
              v-if="activeDirectionCount > 0"
              size="small"
              type="text"
              data-testid="model-studio-insp-reset-btn"
              @click="resetDirectionFilters"
            >
              <template #icon><PhArrowCounterClockwise :size="13" /></template>
              {{ t("comfy.fashionModelInspResetBtn") }}
            </AButton>
            <span v-else class="co-ms-insp-hint">
              {{ t("comfy.fashionModelInspHint") }}
            </span>
            <div class="co-ms-prompt-tools">
              <AButton
                size="small"
                :disabled="creationBusy"
                data-testid="model-studio-offline-chips-btn"
                @click="refreshOfflineChips"
              >
                <template #icon><PhShuffle :size="13" /></template>
                {{ t("comfy.fashionPromptShuffleBtn") }}
              </AButton>
              <AButton
                v-if="externalApiAllowed"
                size="small"
                type="primary"
                :loading="aiChipsLoading"
                :disabled="creationBusy"
                data-testid="model-studio-ai-chips-btn"
                @click="refreshAIChips"
              >
                <template v-if="!aiChipsLoading" #icon><PhSparkle :size="13" /></template>
                {{ t("comfy.fashionPromptAiRefreshBtn") }}
              </AButton>
            </div>
          </div>
        </div>

        <AAlert
          v-if="inspFeedback"
          :type="inspFeedback.tone"
          show-icon
          closable
          :message="inspFeedback.text"
          @close="inspFeedback = null"
        />

        <div class="co-ms-insp-cards" data-testid="model-studio-inspiration-chips">
          <div
            v-for="(chip, idx) in currentChips"
            :key="idx"
            class="co-ms-insp-card"
            :data-testid="`model-studio-insp-card-${idx}`"
            @click="applyChipToPrompt(chip, true)"
          >
            <p class="co-ms-insp-card-text">{{ chip }}</p>
            <div class="co-ms-insp-card-actions" @click.stop>
              <AButton
                size="small"
                type="text"
                :disabled="creationBusy"
                @click="applyChipToPrompt(chip, true)"
              >
                {{ t("comfy.fashionModelInspApplyBtn") }}
              </AButton>
              <AButton
                size="small"
                type="primary"
                ghost
                :disabled="creationBusy || aiExpandLoading"
                data-testid="model-studio-insp-apply-roll-btn"
                @click="applyChipAndGenerate(chip)"
              >
                <template #icon><PhSparkle :size="12" /></template>
                {{ t("comfy.fashionModelInspApplyRollBtn") }}
              </AButton>
            </div>
          </div>
        </div>
      </div>
    </AModal>

    <ColabOneImageLightboxModal
      :open="studioLightboxOpen"
      :title="t('comfy.fashionPreviewPhotoTitle')"
      :items="studioLightboxItems"
      :active-key="previewActiveKey"
      :z-index="1070"
      modal-test-id="model-studio-preview-modal"
      test-id-prefix="model-studio-preview"
      @update:active-key="selectStudioPreviewKey"
      @close="closeStudioPreview"
    />
  </AModal>
</template>

<style scoped>
.co-ms-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-right: 28px;
}

.co-ms-head-left {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

.co-ms-head-right {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-ms-lib-drawer-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.co-ms-head-icon {
  color: var(--co-accent, #1677ff);
}

:global(.co-model-studio-modal-wrap .ant-modal) {
  width: min(95vw, 980px) !important;
  max-width: calc(100vw - 32px);
  padding-bottom: 0;
}

:global(.co-model-studio-modal-wrap .ant-modal-content) {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: min(780px, calc(100vh - 32px));
  height: min(780px, calc(100dvh - 32px));
  max-height: calc(100vh - 32px);
  max-height: calc(100dvh - 32px);
  overflow: hidden;
  box-sizing: border-box;
}

:global(.co-model-studio-modal-wrap .ant-modal-header) {
  flex-shrink: 0;
}

:global(.co-model-studio-modal-wrap .ant-modal-body) {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden !important;
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  :global(.co-model-studio-modal-wrap .ant-modal) {
    width: calc(100vw - 20px) !important;
    max-width: calc(100vw - 20px);
  }

  :global(.co-model-studio-modal-wrap .ant-modal-content) {
    height: calc(100vh - 24px);
    height: calc(100dvh - 24px - var(--co-safe-top, 0px) - var(--co-safe-bottom, 0px));
    max-height: calc(100vh - 24px);
    max-height: calc(100dvh - 24px - var(--co-safe-top, 0px) - var(--co-safe-bottom, 0px));
  }
}

.co-ms-root {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-ms-step-scroll {
  display: flex;
  flex-direction: column;
  gap: 14px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  scrollbar-gutter: stable;
  overscroll-behavior: contain;
  padding-right: 4px;
}

.co-ms-context-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  min-width: 0;
}

.co-ms-context-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
}

.co-ms-context-prompt {
  font-size: 12px;
  color: var(--co-secondary-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}

.co-ms-step-empty,
.co-ms-prereq-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  flex: 1 0 auto;
  min-height: 200px;
  padding: 36px 20px;
  border-radius: 10px;
  border: 1px dashed var(--co-border);
  background: var(--co-surface);
  text-align: center;
  color: var(--co-secondary-text);
  font-size: 13px;
}

.co-ms-prereq-card strong {
  font-size: 14px;
  color: var(--co-text);
}

.co-ms-prereq-card p,
.co-ms-step-empty p {
  margin: 0;
  max-width: 460px;
}

.co-ms-name-bar {
  padding-top: 10px;
  border-top: 1px solid var(--co-border);
}

.co-ms-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 10px;
  border-top: 1px solid var(--co-border);
  flex-shrink: 0;
}

.co-ms-footer-left,
.co-ms-footer-right {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ms-drawer-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.co-ms-count-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 17px;
  padding: 0 5px;
  margin-left: 2px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  background: var(--co-soft-hover);
  color: var(--co-secondary-text);
}

.co-ms-alert-wrap,
.co-ms-alert {
  flex-shrink: 0;
}

.co-ms-create-pane,
.co-ms-library-pane {
  display: flex;
  flex-direction: column;
  gap: 16px;
  flex: 1 0 auto;
}

.co-ms-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  flex-shrink: 0;
}

.co-ms-section.co-ms-fill-section {
  flex: 1 0 auto;
}

.co-ms-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.co-ms-section-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ms-section-sub {
  font-size: 12px;
  color: var(--co-secondary-text);
}

.co-ms-engine-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  min-width: 0;
}

@media (max-width: 820px) {
  .co-ms-engine-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 680px) {
  :global(body .ant-modal-wrap.co-model-studio-modal-wrap .ant-modal .ant-modal-header) {
    padding: 12px 14px 8px 14px !important;
  }

  :global(body .ant-modal-wrap.co-model-studio-modal-wrap .ant-modal .ant-modal-body) {
    padding: 8px 14px 12px !important;
  }

  .co-ms-head {
    flex-direction: column;
    align-items: stretch;
    gap: 7px;
    padding-right: 0;
  }

  .co-ms-head-left {
    padding-right: 34px;
    font-size: 14.5px;
    line-height: 1.3;
    min-width: 0;
  }

  .co-ms-head-right {
    display: flex;
    flex-wrap: nowrap;
    overflow-x: auto;
    overflow-y: hidden;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: none;
    gap: 6px;
    width: 100%;
    padding-bottom: 1px;
  }

  .co-ms-head-right::-webkit-scrollbar {
    display: none;
  }

  .co-ms-head-right > * {
    flex-shrink: 0;
  }
}

@media (pointer: coarse) and (max-height: 540px) and (min-width: 681px) {
  :global(body .ant-modal-wrap.co-model-studio-modal-wrap .ant-modal .ant-modal-header) {
    padding: 8px 42px 6px 14px !important;
  }

  :global(body .ant-modal-wrap.co-model-studio-modal-wrap .ant-modal .ant-modal-body) {
    padding: 6px 14px 10px !important;
  }

  .co-ms-head {
    flex-wrap: nowrap;
    gap: 8px;
    padding-right: 0;
  }

  .co-ms-head-left {
    flex-shrink: 0;
    font-size: 14px;
  }

  .co-ms-head-right {
    flex-wrap: nowrap;
    overflow-x: auto;
    overflow-y: hidden;
    scrollbar-width: none;
    min-width: 0;
  }

  .co-ms-head-right::-webkit-scrollbar {
    display: none;
  }

  .co-ms-head-right > * {
    flex-shrink: 0;
  }
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  .co-ms-root {
    gap: 8px;
  }

  .co-ms-step-scroll {
    padding-right: 0;
    scrollbar-gutter: auto;
  }

  .co-ms-footer {
    gap: 6px 8px;
    padding-top: 8px;
  }

  .co-ms-footer :deep(.ant-btn) {
    padding-inline: 10px;
    font-size: 13px;
  }

  .co-ms-footer-left,
  .co-ms-footer-right {
    gap: 6px;
  }

  .co-ms-footer-right {
    flex: 1 1 auto;
    justify-content: flex-end;
  }
}

@media (max-width: 520px) {
  .co-ms-engine-grid {
    grid-template-columns: 1fr;
  }
}

.co-ms-engine-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  text-align: left;
  gap: 6px;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  overflow: hidden;
  padding: 10px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.co-ms-engine-card:hover {
  border-color: var(--co-accent, #1677ff);
}

.co-ms-engine-card.is-selected {
  border-color: var(--co-accent, #1677ff);
  box-shadow: 0 0 0 2px rgba(22, 119, 255, 0.16);
}

.co-ms-engine-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 6px;
  width: 100%;
  min-width: 0;
}

.co-ms-engine-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  font-size: 12.5px;
  font-weight: 700;
  color: var(--co-text);
}

.co-ms-mini-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-inline-end: 0;
  font-size: 10.5px;
  line-height: 16px;
  padding: 0 5px;
}

.co-ms-engine-desc {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-secondary-text);
}

.co-ms-engine-foot {
  margin-top: auto;
}

.co-ms-engine-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  font-weight: 600;
}

.co-ms-engine-status.is-ready {
  color: #10b981;
}

.co-ms-engine-status.is-pending {
  color: var(--co-secondary-text);
}

.co-ms-prompt-tools {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  max-width: 100%;
}

.co-ms-audience-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-ms-aud-pill {
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 12px;
  cursor: pointer;
}

.co-ms-aud-pill.is-active {
  border-color: var(--co-accent, #1677ff);
  background: var(--co-accent, #1677ff);
  color: #fff;
}

.co-ms-chips-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-ms-chip-btn {
  padding: 5px 10px;
  border-radius: 8px;
  border: 1px dashed var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.14s ease;
}

.co-ms-chip-btn:hover {
  border-color: var(--co-accent, #1677ff);
  border-style: solid;
}

.co-ms-prompt-box {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-ms-prompt-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-ms-prompt-block.is-expanded {
  border-color: color-mix(in srgb, var(--co-accent) 36%, var(--co-border));
  background: var(--co-selected);
}

.co-ms-prompt-block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ms-prompt-block-title-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-ms-prompt-block-icon {
  color: var(--co-accent, #1677ff);
  flex-shrink: 0;
}

.co-ms-prompt-block-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ms-prompt-block-sub {
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-ms-en-textarea {
  font-size: 13px;
  line-height: 1.55;
}

.co-ms-progress-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid color-mix(in srgb, var(--co-accent) 36%, var(--co-border));
  background: var(--co-selected);
}

.co-ms-progress-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.co-ms-progress-title-row {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  flex: 1 1 240px;
}

.co-ms-progress-spin {
  color: var(--co-accent, #1677ff);
  flex-shrink: 0;
}

.co-ms-progress-msg {
  font-size: 13px;
  color: var(--co-text);
  word-break: break-word;
}

.co-ms-progress-metrics {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ms-progress-elapsed {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  font-family: var(--co-font-mono, monospace);
  color: var(--co-secondary-text);
}

.co-ms-progress-pct {
  font-size: 12.5px;
  font-weight: 600;
  font-family: var(--co-font-mono, monospace);
  color: var(--co-accent, #1677ff);
}

.co-ms-progress-dl {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 11.5px;
  font-family: var(--co-font-mono, monospace);
  color: var(--co-secondary-text);
}

.co-ms-progress-dl-file {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: min(320px, 100%);
}

.co-ms-progress-logs {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 7px 10px;
  border-radius: 8px;
  background: var(--co-surface, rgba(0, 0, 0, 0.14));
  border: 1px solid var(--co-border);
  font-size: 11.5px;
  font-family: var(--co-font-mono, monospace);
  color: var(--co-secondary-text);
}

.co-ms-progress-log-line {
  line-height: 1.45;
  word-break: break-word;
}

.co-ms-prompt-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.co-ms-prompt-bar-left,
.co-ms-prompt-bar-right {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ms-expanded-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: #10b981;
  font-weight: 600;
}

.co-ms-safety-note {
  margin: 0;
  font-size: 12px;
  color: #d97706;
}

.co-ms-workbench {
  gap: 8px;
}

.co-ms-wb-meta-row {
  display: grid;
  grid-template-columns: minmax(150px, 1.1fr) minmax(115px, 0.78fr) minmax(190px, 1.35fr);
  gap: 10px;
  align-items: end;
}

.co-ms-wb-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.co-ms-wb-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.co-ms-wb-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--co-secondary-text);
}

.co-ms-inline-config-link {
  border: none;
  background: transparent;
  padding: 0;
  color: var(--co-accent, #1677ff);
  font-size: 11px;
  cursor: pointer;
}

.co-ms-inline-config-link:hover {
  text-decoration: underline;
}

.co-ms-engine-opt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.co-ms-engine-opt-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-ms-engine-opt-right {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
}

.co-ms-engine-opt-badge {
  font-size: 10.5px;
  color: var(--co-secondary-text);
}

.co-ms-engine-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}

.co-ms-engine-dot.is-ready {
  background: #10b981;
}

.co-ms-engine-dot.is-pending {
  background: #f59e0b;
}

.co-ms-dir-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  margin-left: 3px;
  border-radius: 999px;
  background: var(--co-accent, #1677ff);
  color: #fff;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1;
}

.co-ms-pool-head-left {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-ms-hero-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.co-ms-hero-card-wrap {
  display: flex;
  flex-direction: column;
  border-radius: 10px;
  overflow: hidden;
  border: 2px solid var(--co-border);
  background: var(--co-surface);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.co-ms-hero-card-wrap.is-selected {
  border-color: var(--co-accent, #1677ff);
  box-shadow: 0 0 0 3px rgba(22, 119, 255, 0.22);
}

.co-ms-hero-media {
  position: relative;
  aspect-ratio: 3 / 4;
  overflow: hidden;
  background: var(--co-subtle);
}

.co-ms-hero-media.is-aspect-4-5 {
  aspect-ratio: 4 / 5;
}

.co-ms-hero-media.is-aspect-1-1 {
  aspect-ratio: 1 / 1;
}

.co-ms-hero-card {
  position: relative;
  width: 100%;
  height: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
  display: block;
}

.co-ms-hero-new-pill {
  position: absolute;
  left: 8px;
  top: 8px;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.72);
  color: #fff;
  font-size: 10.5px;
  font-weight: 600;
}

.co-ms-hero-remove-btn {
  position: absolute;
  top: 6px;
  right: 6px;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.24);
  background: rgba(15, 23, 42, 0.65);
  color: #fff;
  cursor: pointer;
  opacity: 0;
  transition: opacity 0.15s ease, background-color 0.15s ease;
}

.co-ms-hero-card-wrap:hover .co-ms-hero-remove-btn,
.co-ms-hero-remove-btn:focus-visible {
  opacity: 1;
}

.co-ms-hero-remove-btn:hover {
  background: #ef4444;
}

@media (hover: none), (pointer: coarse) {
  .co-ms-hero-remove-btn {
    opacity: 0.9;
  }
}

.co-ms-hero-meta-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  padding: 5px 7px;
  border-top: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-ms-hero-engine-tag {
  font-size: 11px;
  color: var(--co-secondary-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}

.co-ms-hero-card-actions {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}

.co-ms-card-mini-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 5px;
  border: none;
  background: transparent;
  color: var(--co-secondary-text);
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.co-ms-card-mini-btn:hover {
  background: var(--co-soft-hover);
  color: var(--co-accent, #1677ff);
}

.co-ms-insp-modal-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.co-ms-insp-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: min(72vh, 600px);
  overflow-y: auto;
  padding-right: 2px;
}

.co-ms-insp-filters {
  display: flex;
  flex-direction: column;
  gap: 9px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
}

.co-ms-insp-filter-row {
  display: grid;
  grid-template-columns: 78px minmax(0, 1fr);
  align-items: center;
  gap: 8px;
}

.co-ms-insp-filter-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--co-secondary-text);
}

.co-ms-insp-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 4px;
  border-top: 1px dashed var(--co-border);
}

.co-ms-insp-hint {
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-ms-insp-cards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.co-ms-insp-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 11px;
  border-radius: 9px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.co-ms-insp-card:hover {
  border-color: var(--co-accent, #1677ff);
  background: var(--co-selected);
}

.co-ms-insp-card-text {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--co-text);
  flex: 1 1 auto;
}

.co-ms-insp-card-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
}

.co-ms-img-zoom-btn {
  position: absolute;
  right: 7px;
  bottom: 7px;
  z-index: 2;
  width: 28px;
  height: 28px;
  padding: 0;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.24);
  background: rgba(15, 23, 42, 0.72);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  opacity: 0.85;
  transition:
    opacity 140ms ease,
    background-color 140ms ease,
    transform 120ms ease;
}

.co-ms-img-zoom-btn:hover,
.co-ms-img-zoom-btn:focus-visible {
  opacity: 1;
  background: var(--co-accent, #1677ff);
  outline: none;
}

.co-ms-view-img-btn,
.co-ms-lib-thumb-btn {
  position: relative;
  width: 100%;
  height: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: zoom-in;
  display: block;
  overflow: hidden;
}

.co-ms-view-img-btn {
  aspect-ratio: 3 / 4;
  height: auto;
}

.co-ms-view-zoom-pill {
  position: absolute;
  right: 7px;
  bottom: 7px;
  width: 28px;
  height: 28px;
  border-radius: 9999px;
  background: rgba(15, 23, 42, 0.72);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  opacity: 0;
  pointer-events: none;
  transition: opacity 140ms ease;
}

.co-ms-view-img-btn:hover .co-ms-view-zoom-pill,
.co-ms-view-img-btn:focus-visible .co-ms-view-zoom-pill,
.co-ms-lib-thumb-btn:hover .co-ms-view-zoom-pill,
.co-ms-lib-thumb-btn:focus-visible .co-ms-view-zoom-pill {
  opacity: 1;
}

@media (hover: none), (pointer: coarse) {
  .co-ms-img-zoom-btn {
    width: 32px;
    height: 32px;
    opacity: 0.92;
  }

  .co-ms-view-zoom-pill {
    width: 30px;
    height: 30px;
    opacity: 0.86;
  }
}

.co-ms-hero-card.is-selected {
  border-color: var(--co-accent, #1677ff);
  box-shadow: 0 0 0 3px rgba(22, 119, 255, 0.22);
}

.co-ms-hero-img,
.co-ms-view-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.co-ms-hero-check {
  position: absolute;
  left: 8px;
  top: 8px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--co-accent, #1677ff);
  color: #fff;
  font-size: 11px;
  font-weight: 600;
}

.co-ms-angle-checks {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
}

.co-ms-views-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.co-ms-view-card {
  display: flex;
  flex-direction: column;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-ms-view-card .co-ms-view-img {
  aspect-ratio: 3 / 4;
}

.co-ms-view-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 8px;
  gap: 6px;
}

.co-ms-anchor-tag {
  font-size: 11px;
  color: var(--co-secondary-text);
}

.co-ms-apply-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 10px;
  border-top: 1px solid var(--co-border);
}

.co-ms-apply-actions {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  max-width: 100%;
}

.co-ms-lib-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.co-ms-lib-info {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px 10px;
  min-width: 0;
  max-width: 100%;
}

.co-ms-lib-drive-path {
  font-size: 12px;
  font-family: var(--co-font-mono, monospace);
  color: var(--co-secondary-text);
  overflow-wrap: anywhere;
}

.co-ms-lib-actions {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  max-width: 100%;
}

.co-ms-lib-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 40px 20px;
  text-align: center;
  color: var(--co-secondary-text);
}

.co-ms-empty-icon {
  opacity: 0.6;
}

.co-ms-lib-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

@media (max-width: 420px) {
  .co-ms-lib-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 820px) {
  .co-ms-wb-meta-row,
  .co-ms-insp-cards {
    grid-template-columns: 1fr;
  }

  .co-ms-insp-filter-row {
    grid-template-columns: 1fr;
  }

  .co-ms-hero-grid,
  .co-ms-views-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.co-ms-lib-card {
  display: flex;
  flex-direction: column;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-ms-lib-thumb-wrap {
  position: relative;
  aspect-ratio: 3 / 4;
  background: var(--co-subtle);
}

.co-ms-lib-thumb {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.co-ms-lib-thumb-placeholder {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--co-secondary-text);
}

.co-ms-lib-drive-tag {
  position: absolute;
  top: 6px;
  right: 6px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-inline-end: 0;
  font-size: 10.5px;
}

.co-ms-lib-meta {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px 10px;
}

.co-ms-lib-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-ms-lib-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.co-ms-lib-card-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 2px;
}

.co-spin {
  animation: co-ms-spin 1s linear infinite;
}

@keyframes co-ms-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
