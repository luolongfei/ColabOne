<script setup lang="ts">
import { defineAsyncComponent, computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import {
  colabOneUploadAnimeEpisodeMedia,
  ColabOneAnimeRunScope,
} from "./colabOneAnimeMedia";
import { isColabOneReducedMotion } from "./colabOneMotion";
import {
  Alert as AAlert,
  Badge as ABadge,
  Button as AButton,
  Card as ACard,
  Checkbox as ACheckbox,
  Divider as ADivider,
  Drawer as ADrawer,
  Empty as AEmpty,
  Input as AInput,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Popover as APopover,
  Progress as AProgress,
  Segmented as ASegmented,
  Select as ASelect,
  SelectOption as ASelectOption,
  Space as ASpace,
  Spin as ASpin,
  Switch as ASwitch,
  TabPane as ATabPane,
  Tabs as ATabs,
  Tag as ATag,
  Textarea as ATextarea,
} from "ant-design-vue";
import ColabOneDriveExportModal, {
  formatColabOneDrivePath,
  getColabOneDriveConnectStage,
  isColabOneDriveConnectOperation,
  type ColabOneDriveExportResult,
} from "./ColabOneDriveExportModal.vue";
import ColabOneAIProviderModal from "./ColabOneAIProviderModal.vue";
import ColabOneAnimeCastStudio, {
  type ColabOneAppliedAnimeCastPayload,
} from "./ColabOneAnimeCastStudio.vue";
import ColabOneAnimeStoryboardStudio, {
  type ColabOnePickedCastBindEvent,
  type ColabOneStoryboardOpenCastOptions,
} from "./ColabOneAnimeStoryboardStudio.vue";
import ColabOneAudioExtractStudio from "./ColabOneAudioExtractStudio.vue";
import ColabOneAudioLibraryModal, {
  type ColabOnePickedAudioAsset,
} from "./ColabOneAudioLibraryModal.vue";
import {
  COLABONE_AUDIO_EXTRACT_MANAGED_FIELD_KEYS,
  dataUrlToColabOneAudioFile,
  inferAudioLibraryCategoryForField,
} from "./colabOneAudioExtract";
import ColabOneFashionModelStudio, {
  type ColabOneAppliedModelMeta,
  type ColabOneAppliedModelView,
} from "./ColabOneFashionModelStudio.vue";
import ColabOneFashionPhotoGroup, {
  type ColabOneFashionPhotoItem,
} from "./ColabOneFashionPhotoGroup.vue";
import ColabOneFashionPoseStudio, {
  type ColabOneFashionPoseRefItem,
} from "./ColabOneFashionPoseStudio.vue";
import type { ColabOnePose3DConfirmPayload } from "./ColabOnePose3DModal.vue";
import { convertColabOnePose3DStateBodyType } from "./colabOnePose3DPresets";
import {
  isColabOnePediatricAudience,
  isColabOnePediatricPose3DBodyType,
  resolveColabOnePose3DAspect,
  resolveColabOnePose3DBodyTypeForAudience,
  type ColabOnePose3DBodyType,
} from "./colabOnePose3DTypes";
import {
  COLABONE_FASHION_POSE_PRESET_BY_ID,
  inferColabOneFashionPoseView,
  type ColabOneFashionPoseShot,
} from "./colabOneFashionPoseCatalog";
import ColabOneOutputConfigModal from "./ColabOneOutputConfigModal.vue";
import ColabOneOutputGalleryModal, {
  type ColabOneGalleryModalItem,
} from "./ColabOneOutputGalleryModal.vue";
import ColabOneOutputShareModal from "./ColabOneOutputShareModal.vue";
import ColabOnePrivacyInput from "./ColabOnePrivacyInput.vue";
import ColabOnePrivacyText from "./ColabOnePrivacyText.vue";
import ColabOneSecretInput from "./ColabOneSecretInput.vue";
import ColabOneSkeleton from "./ColabOneSkeleton.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import ColabOneWorkflowQueuePanel from "./ColabOneWorkflowQueuePanel.vue";
import { useColabOneWorkflowOrder } from "./colabOneWorkflowOrder";
import ComfyWorkflowField from "./ComfyWorkflowField.vue";
import LiveStudioPanel from "./LiveStudioPanel.vue";
import {
  buildColabOnePrivacyContext,
  extractColabOneHostFromInput,
  isColabOnePublicHost,
} from "./colabOnePrivacy";
import { attachColabOneRightDrawerSwipe } from "./colabOneDrawerSwipe";
import { registerColabOneOverlayBack } from "./colabOneMobileHistory";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import {
  resolveColabOneEngineBrand,
  resolveColabOneProvenanceBrand,
} from "./colabOneBrandIcons";
import { colabOneExtractTunnelToken } from "./colabOneSecretToken";
import {
  colabOneShareAlbumCanExportToDrive,
  colabOneShareOutputCanExportToDrive,
} from "./colabOneShareOutputDrive";
import type { ColabOneShareGuestActivity } from "./colabOneSharePresence";
import {
  PhAppWindow,
  PhArrowSquareOut,
  PhArrowsClockwise,
  PhBookmarkSimple,
  PhBroadcast,
  PhBroom,
  PhBrowsers,
  PhCalendarBlank,
  PhCaretDown,
  PhCaretRight,
  PhCaretUp,
  PhCaretUpDown,
  PhCheck,
  PhCheckCircle,
  PhClock,
  PhCloudArrowDown,
  PhCloudArrowUp,
  PhCloudCheck,
  PhCoins,
  PhDotsSixVertical,
  PhDotsThree,
  PhDownloadSimple,
  PhExport,
  PhEye,
  PhFileArchive,
  PhFileCode,
  PhFilmSlate,
  PhFunnel,
  PhGraph,
  PhGraphicsCard,
  PhHardDrives,
  PhImage,
  PhImages,
  PhInfo,
  PhKey,
  PhLightning,
  PhLink,
  PhListBullets,
  PhLock,
  PhMagnifyingGlass,
  PhMagnifyingGlassPlus,
  PhPlay,
  PhPlus,
  PhPower,
  PhPushPin,
  PhQueue,
  PhSelectionAll,
  PhShareNetwork,
  PhShieldCheck,
  PhSlidersHorizontal,
  PhSparkle,
  PhSquaresFour,
  PhStack,
  PhStop,
  PhTShirt,
  PhTrash,
  PhTreeStructure,
  PhUploadSimple,
  PhUserFocus,
  PhVideoCamera,
  PhWarningCircle,
  PhWaveform,
  PhClosedCaptioning,
  PhMusicNotes,
  PhWifiSlash,
} from "@phosphor-icons/vue";
import {
  colabOneCommand,
  colabOneDeleteWorkflowPreset,
  colabOneExportWorkflowOutput,
  colabOneExportWorkflowOutputsZip,
  colabOneListWorkflowPresets,
  colabOneOpenComfyCanvas,
  colabOneOpenOutputShare,
  colabOneOpenURL,
  colabOneOutputPreviewURL,
  colabOneRuntimeCapabilities,
  colabOneSaveWorkflowPreset,
  colabOneStageOneShotAudioExtractMedia,
  colabOneWriteClipboard,
  createColabOneDefaultOutputShareListState,
  createColabOneDefaultWebConsoleState,
  isColabOneDesktopRuntime,
  type ColabOneOutputShareCreateRequest,
  type ColabOneOutputShareListState,
  type ColabOneOutputShareSummary,
  type ColabOneWebConsoleState,
} from "./api";
import {
  buildColabOneOutputTitleInfo,
  buildColabOneProvenanceBadges,
  buildPortableWorkflowConfig,
  formatColabOneShortEngineName,
  formatColabOneShortGPUName,
  formatColabOneShortHandRefiner,
  getColabOneOutputsReadStorageKey,
  initializeColabOneOutputsReadBaseline,
  isColabOneOutputGroupUnread,
  isColabOneOutputUnread,
  loadColabOneOutputsReadState,
  markAllColabOneOutputsRead,
  markColabOneOutputsRead,
  markColabOneOutputsUnread,
  parseImportedWorkflowConfig,
  resolveColabOneOutputRunConfig,
  saveColabOneOutputsReadState,
  triggerColabOneJsonDownload,
  type ColabOneOutputsReadState,
} from "./colabOneOutputProvenance";
import {
  canCancelHostGpuStartForOneShot,
  evaluateColabOneOneShotAvailability,
  isColabOneOneShotActive,
  isColabOneOneShotFailed,
  resolveColabOneOneShotTargetGpu,
  shouldShowColabOneOneShotButton,
} from "./colabOneOneShotWorkflow";
import { formatColabOneCULimitValue, formatIdlePolicyLabel } from "./billing";
import {
  COLABONE_OUTPUT_WORKFLOW_FILTER_ALL,
  COLABONE_OUTPUT_WORKFLOW_FILTER_OTHER,
  buildColabOneOutputWorkflowFilterSummary,
  computeColabOneGroupCU,
  computeColabOneOutputsDrawerWidth,
  filterAndSortColabOneOutputGroups,
  filterColabOneOutputGroupsByWorkflow,
  groupColabOneOutputs,
  isColabOneInspectOutput,
  parseColabOneOutputSortKey,
  readColabOneOutputsViewMode,
  resolveColabOneOutputWorkflowBucketKey,
  saveColabOneOutputsViewMode,
  toggleColabOneOutputColumnSort,
  type ColabOneOutputGroup,
  type ColabOneOutputKindFilter,
  type ColabOneOutputSortField,
  type ColabOneOutputSortKey,
  type ColabOneOutputWorkflowBucketRef,
  type ColabOneOutputsViewMode,
} from "./colabOneOutputGallery";
import {
  formatColabOneDramaReviewLabel,
  organizeColabOneDramaOutputGroups,
  type ColabOneDramaIntermediateBucket,
} from "./colabOneDramaArtifacts";
import {
  colabOneDramaReviewStatusMap,
  setColabOneDramaReviewStatus,
  type ColabOneDramaReviewState,
} from "./colabOneDramaReviewStatus";
import type { ColabOneDramaReviewEntry } from "./ColabOneDramaReviewModal.vue";
import {
  findColabOneGroupForCompletedBanner,
  pickColabOnePreferredOutputItemId,
  type ColabOneCompletedWorkflowRecord,
} from "./colabOneWorkflowCompletionBanner";
import {
  getColabOneQueuedWorkflowTasks,
  resolveColabOneQueueAheadCount,
  resolveColabOneTaskWorkflowName,
  resolveColabOneWorkflowQueueView,
} from "./colabOneWorkflowQueue";
import { colabOneWorkflowShareId } from "./colabOneWorkflowShare";
import {
  formatColabOneDuration,
  resolveColabOneTaskElapsedSeconds,
} from "./colabOneDuration";
import { colabOneLocaleCode, t, tb } from "./i18n";
import { COLABONE_STORAGE_KEYS } from "./storage";
import {
  clearColabOneWorkflowDraft,
  colabOneBase64ToBlob,
  createColabOneDraftStatusController,
  deleteColabOneWorkflowDraftMedia,
  hasColabOneDraftContent,
  loadColabOneWorkflowDraft,
  mergeColabOneWorkflowDraftFields,
  readColabOneWorkflowDraftMedia,
  sanitizeColabOneDraftFieldsForSave,
  saveColabOneWorkflowDraft,
  saveColabOneWorkflowDraftMedia,
  type ColabOneWorkflowDraft,
  type ColabOneWorkflowDraftMediaMeta,
  type ColabOneWorkflowDraftStatus,
} from "./comfyDrafts";
import {
  COLABONE_DIGITAL_HUMAN_GROUP_KEY,
  COLABONE_FASHION_MANAGED_FIELD_KEYS,
  COLABONE_FASHION_MAX_POSE_3D,
  COLABONE_FASHION_MAX_POSE_REFS,
  COLABONE_FASHION_MAX_POSE_SHOTS,
  COLABONE_FASHION_MAX_REFS_PER_GROUP,
  COLABONE_FASHION_POSE_3D_SLOT_KEYS,
  COLABONE_FASHION_POSE_REF_SLOT_KEYS,
  COLABONE_FASHION_POSE_SHOTS_KEY,
  applyColabOneFashionSotaDefaults,
  buildColabOneDigitalHumanEngineSpecBadges,
  buildColabOneStudioEntrySpecBadges,
  buildColabOneStudioWorkflowEntries,
  buildColabOneWorkflowOverrides,
  defaultFieldValues,
  extractPublicHost,
  filterColabOneVisibleWorkflows,
  formatColabOneComfyByteSize,
  formatOutputCU,
  formatOutputCUExact,
  formatOutputCreatedAt,
  formatOutputCreatedAtISO,
  formatOutputSize,
  getColabOneFashionRolesFieldKey,
  getColabOneFashionSlotKeys,
  groupColabOneStudioWorkflowEntries,
  guessColabOneFashionPhotoRole,
  isColabOneBuiltinDigitalHumanWorkflow,
  isColabOneFashionCustomPosesEmpty,
  isColabOneVoicePresetSupportedByEngine,
  isColabOneVoiceRefRequired,
  isColabOneVoiceRefTextRequired,
  isWorkflowFieldVisible,
  missingRequiredWorkflowFields,
  moveColabOnePinnedWorkflow,
  normalizeColabOneWorkflowDisplayName,
  outputBlobURL,
  parseColabOneFashionPhotoMeta,
  parseWorkflowImportJSON,
  partitionWorkflowFields,
  pickColabOneNextFashionPose3dSlotKeys,
  pickColabOneNextFashionPoseRefSlotKeys,
  pickColabOneNextFashionSlotKeys,
  pruneColabOneFashionPoseShotsForMedia,
  readColabOnePinnedWorkflows,
  readColabOnePreferredDigitalHumanEngine,
  reconcileColabOneFashionPhotoList,
  remapColabOnePresetPromptFieldsForLocale,
  resolveColabOneAudioSource,
  resolveColabOneActiveComfyTab,
  resolveColabOneDefaultComfyTab,
  resolveColabOneDigitalHumanGpuContext,
  resolveColabOneDraftAudienceFromModelLibrary,
  resolveColabOneFallbackVoicePreset,
  resolveColabOneFashionPoseShotsFromValues,
  resolveColabOneFashionPreflight,
  resolveColabOneInitialDigitalHumanWorkflowId,
  resolveColabOneLongCatNativeSamplingMode,
  resolveColabOneSelectedVoicePreset,
  resolveColabOneSiblingVoicePresetsForPrefetch,
  resolveColabOneVoicePresetPrefetchGroupIds,
  resolveColabOneVoicePreviewDefaultText,
  resolveColabOneVisibleComfyTabs,
  resolveSelectedTtsEngine,
  serializeColabOneFashionPhotoMeta,
  serializeColabOneFashionPoseShots,
  transferColabOneDigitalHumanFields,
  verifyAndDecodeColabOneBase64AudioUrl,
  workflowModelsTotalBytes,
  writeColabOnePinnedWorkflows,
  writeColabOnePreferredDigitalHumanEngine,
  type ColabOneComfyTabKey,
  type ColabOneFashionPhotoGroupKind,
  type ColabOneStudioWorkflowEntry,
  type ColabOneWorkflowSpecBadge,
} from "./comfyui";
import {
  computeColabOneModelDrawerWidth,
  type ColabOneToastKind,
} from "./colabOneToast";
import type {
  ColabOneAnimeCastRecord,
  ColabOneComfyTtsPreviewRequest,
  ColabOneFashionModelRecord,
  ColabOneOutputRunConfig,
  ColabOneSnapshot,
  ColabOneTtsPreviewResult,
  ColabOneVoicePreviewMeta,
  ColabOneWorkflowPreset,
  ComfyTtsEngineSpec,
  WorkflowField,
  WorkflowOutput,
  WorkflowTemplate,
} from "./types";

const ColabOneShortDramaStudio = defineAsyncComponent(() => import("./ColabOneShortDramaStudio.vue"));
const ColabOneDramaIntermediateModal = defineAsyncComponent(
  () => import("./ColabOneDramaIntermediateModal.vue"),
);
const ColabOneDramaReviewModal = defineAsyncComponent(
  () => import("./ColabOneDramaReviewModal.vue"),
);

const props = defineProps<{
  state: ColabOneSnapshot;
  loading?: boolean;
  clockNow?: number;
  snapshotAt?: number;
  shareMode?: boolean;
  shareBusyOther?: boolean;
  shareDriveExportReady?: boolean;
  shareLocalApiDriveExportReady?: boolean;
  canShareWorkflows?: boolean;
  activeShareCount?: number;
  onlineShareCount?: number;
  backgroundShareCount?: number;
  webConsoleState?: ColabOneWebConsoleState;
  outputSharesState?: ColabOneOutputShareListState;
  canEnableWebConsole?: boolean;
  enablingWebConsole?: boolean;
  outputShareCreating?: boolean;
  outputShareRevokingId?: string;
  outputShareDeletingId?: string;
  outputShareLastCreated?: ColabOneOutputShareSummary | null;
  copyText?: (text: string, successToast?: string) => Promise<boolean>;
  openOutputsRequest?: boolean;
  openOutputTarget?: ColabOneCompletedWorkflowRecord | null;
}>();
const emit = defineEmits<{
  device: [];
  settings: [];
  upgrade: [];
  sync: [];
  openShareModal: [workflowId?: string];
  refreshOutputShares: [];
  createOutputShare: [req: ColabOneOutputShareCreateRequest];
  revokeOutputShare: [id: string];
  deleteOutputShare: [id: string];
  clearOutputShareCreated: [];
  enableWebConsole: [];
  consumeOpenOutputs: [];
  consumeOpenOutputTarget: [];
  notify: [string, ColabOneToastKind?];
  clearError: [];
  error: [string];
  "drawer-state": [{ open: boolean; width: number; rootSelector: string }];
  "guest-activity": [ColabOneShareGuestActivity];
}>();

const isShareMode = computed(() => Boolean(props.shareMode));
const shareMeta = computed(() => props.state.share || null);
const sharePaused = computed(() =>
  Boolean(isShareMode.value && shareMeta.value?.paused),
);
const shareAllowGpuUse = computed(
  () => !isShareMode.value || (shareMeta.value?.allow_gpu_use ?? true),
);
const shareAllowExternalApi = computed(
  () => !isShareMode.value || (shareMeta.value?.allow_external_api ?? true),
);
const shareCuExhausted = computed(() =>
  Boolean(isShareMode.value && shareMeta.value?.cu_exhausted),
);
const shareCanDownloadOutput = computed(
  () => !isShareMode.value || (shareMeta.value?.can_download_output ?? true),
);
const shareCanDeleteOutput = computed(
  () => !isShareMode.value || (shareMeta.value?.can_delete_output ?? true),
);
const shareCanAutoRelease = computed(() =>
  Boolean(isShareMode.value && shareMeta.value?.can_auto_release),
);

const showStudioTab = computed(
  () => props.state.settings?.comfy_show_studio_tab !== false,
);
const showLiveTab = computed(() =>
  Boolean(props.state.settings?.comfy_show_live_tab),
);
const showBuiltinWorkflows = computed(() =>
  Boolean(props.state.settings?.comfy_show_builtin_workflows),
);
const comfyTabVisibility = computed(() => ({
  showStudioTab: showStudioTab.value,
  showLiveTab: showLiveTab.value,
}));
const visibleComfyTabs = computed(() =>
  resolveColabOneVisibleComfyTabs(comfyTabVisibility.value),
);
const userSelectedComfyTab = ref(false);
const activeTab = ref<ColabOneComfyTabKey>(
  resolveColabOneDefaultComfyTab(comfyTabVisibility.value),
);
const deleteConfirmWorkflowId = ref("");
const tabsWrapRef = ref<HTMLElement | null>(null);
const busy = ref(false);
const INFO_NOTICE_KEYS = new Set<Parameters<typeof t>[0]>([
  "comfy.noticeStartingEngine",
  "comfy.noticeStoppingEngine",
  "comfy.noticeStartingCanvas",
  "comfy.noticeCancelRequested",
  "comfy.noticeRunSubmitted",
  "comfy.noticeFreeVram",
  "comfy.noticeStagedUpload",
]);
function setNoticeKey(
  key: Parameters<typeof t>[0],
  params?: Record<string, string | number>,
) {
  if (key !== "comfy.noticeCopiedAuthLink") {
    emit("clearError");
  }
  emit(
    "notify",
    t(key, params),
    INFO_NOTICE_KEYS.has(key) ? "info" : "success",
  );
}
function reportError(err: unknown) {
  emit("error", String(err));
}

async function openExternalURL(url: string) {
  if (isShareMode.value) return;
  try {
    await colabOneOpenURL(url);
  } catch (e) {
    reportError(e);
  }
}

async function openOutputSharePreview(url: string, shareId = "") {
  if (isShareMode.value) return;
  try {
    await colabOneOpenOutputShare(shareId, url, resolvedWebConsoleState.value);
  } catch (e) {
    reportError(e);
  }
}

// Engine & runtime status
const gpuReady = computed(() => props.state.runtime.state === "ready");
const activeDriveFolderName = computed(
  () =>
    props.state.runtime.drive?.remote_folder ||
    (props.state.runtime.drive?.mode === "colab_drivefs"
      ? "ColabOne_Drive_Mount"
      : "ColabOne_Drive"),
);
const gpuStarting = computed(() => props.state.runtime.state === "starting");
const comfy = computed(() => props.state.runtime.comfyui);
const canvas = computed(() => comfy.value?.canvas);
const comfyTag = computed(() => comfy.value?.tag || "v0.47.0");

const activeTask = computed(() =>
  props.state.runtime.state === "stopped"
    ? undefined
    : props.state.runtime.tasks?.find(
        (task) => task.state === "running" && !task.local_api,
      ),
);
const activeLocalAPITask = computed(() =>
  props.state.runtime.tasks?.find(
    (task) => task.state === "running" && task.local_api,
  ),
);
const comfyTask = computed(() =>
  activeTask.value &&
  (activeTask.value.kind === "comfyui_start" ||
    activeTask.value.kind === "comfyui_run" ||
    activeTask.value.kind === "comfyui_tts_preview" ||
    activeTask.value.kind === "comfyui_fashion_model_gen" ||
    activeTask.value.kind === "comfyui_anime_gen" ||
    activeTask.value.kind === "comfyui")
    ? activeTask.value
    : activeLocalAPITask.value,
);
const activeFashionModelGenTask = computed(() =>
  props.state.runtime.tasks?.find(
    (task) =>
      task.state === "running" &&
      task.kind === "comfyui_fashion_model_gen" &&
      (task.local_api || props.state.runtime.state !== "stopped"),
  ) || null,
);
const comfyStartTask = computed(() =>
  activeTask.value && activeTask.value.kind === "comfyui_start"
    ? activeTask.value
    : undefined,
);
const comfyRunTask = computed(() =>
  activeTask.value && activeTask.value.kind === "comfyui_run"
    ? activeTask.value
    : undefined,
);
const queuedWorkflowTasks = computed(() =>
  props.state.runtime.state === "stopped"
    ? []
    : getColabOneQueuedWorkflowTasks(props.state.runtime.tasks),
);
const taskSummaryById = computed(() => {
  const map = new Map<string, string>();
  for (const item of props.state.runtime.tasks || []) {
    if (!item?.id) continue;
    const summary = typeof item.summary === "string" ? item.summary.trim() : "";
    if (summary) {
      map.set(item.id, summary);
    }
  }
  return map;
});
const comfyTtsPreviewTask = computed(() =>
  activeTask.value && activeTask.value.kind === "comfyui_tts_preview"
    ? activeTask.value
    : undefined,
);

const comfyRunning = computed(
  () =>
    gpuReady.value &&
    !!(comfy.value?.running || comfy.value?.state === "ready"),
);
const comfyStarting = computed(
  () =>
    gpuReady.value &&
    (comfy.value?.state === "starting" || !!comfyStartTask.value),
);
const queueRunning = computed(() => comfy.value?.queue_running || 0);
const queuePending = computed(() => comfy.value?.queue_pending || 0);
const queueBusy = computed(
  () =>
    comfyRunning.value &&
    (queueRunning.value > 0 ||
      queuePending.value > 0 ||
      !!comfyRunTask.value ||
      queuedWorkflowTasks.value.length > 0),
);
const hasActiveRunTask = computed(
  () =>
    gpuReady.value &&
    (!!comfyRunTask.value || queuedWorkflowTasks.value.length > 0),
);

const engineStatus = computed(() => {
  if (!gpuReady.value) {
    return {
      label: t("comfy.tagStopped"),
      color: "default" as const,
      badge: "default" as const,
    };
  }
  if (comfyStarting.value) {
    return {
      label: t("comfy.tagPreparing"),
      color: "warning" as const,
      badge: "warning" as const,
    };
  }
  if (queueBusy.value || hasActiveRunTask.value) {
    return {
      label: t("comfy.tagQueueRunning"),
      color: "processing" as const,
      badge: "processing" as const,
    };
  }
  if (comfyRunning.value) {
    return {
      label: t("comfy.tagRunning"),
      color: "success" as const,
      badge: "success" as const,
    };
  }
  if (comfy.value?.state === "error") {
    return {
      label: t("comfy.tagFailed"),
      color: "error" as const,
      badge: "error" as const,
    };
  }
  return {
    label: t("comfy.tagStopped"),
    color: "default" as const,
    badge: "default" as const,
  };
});

const loadedModel = computed(() =>
  !gpuReady.value
    ? undefined
    : props.state.models.find(
        (m) => m.loaded || m.id === props.state.runtime.loaded_model,
      ),
);
const hasLoadedLLM = computed(
  () =>
    gpuReady.value &&
    (!!loadedModel.value ||
      !!props.state.runtime.loaded_model ||
      props.state.runtime.active_engine === "llama"),
);
const llmUnloadNotice = computed(() =>
  loadedModel.value
    ? t("comfy.llmMutexWithName", { name: loadedModel.value.name })
    : t("comfy.llmMutexGeneric"),
);
const voicePreviewSubmitting = ref(false);

const comfyTaskPercent = computed(() =>
  Math.max(
    0,
    Math.min(100, Math.round((comfyTask.value?.progress || 0) * 100)),
  ),
);

const fallbackClockNow = ref(Date.now());
const fallbackSnapshotAt = ref(Date.now());
let fallbackClockTimer: ReturnType<typeof setInterval> | null = null;

watch(
  () => [
    props.state.runtime.idle?.server_time,
    comfyTask.value?.id,
    comfyTask.value?.elapsed_seconds,
  ],
  () => {
    if (props.snapshotAt === undefined) {
      fallbackSnapshotAt.value = Date.now();
      fallbackClockNow.value = Date.now();
    }
  },
);

const effectiveClockNow = computed(
  () => props.clockNow ?? fallbackClockNow.value,
);
const effectiveSnapshotAt = computed(
  () => props.snapshotAt ?? fallbackSnapshotAt.value,
);

const comfyTaskElapsedSeconds = computed(() =>
  resolveColabOneTaskElapsedSeconds(
    comfyTask.value,
    props.state.runtime,
    effectiveClockNow.value,
    effectiveSnapshotAt.value,
  ),
);

const comfyTaskElapsedText = computed(() => {
  const secs = comfyTaskElapsedSeconds.value;
  return secs === null
    ? ""
    : formatColabOneDuration(secs, {
        precision: "integer",
        locale: colabOneLocaleCode.value,
      });
});

const comfyTaskLiveCuText = computed(() => {
  if (comfyTask.value?.local_api) return "";
  const secs = comfyTaskElapsedSeconds.value;
  if (secs === null || secs <= 0) return "";
  const rate = props.state.account?.rate;
  if (typeof rate !== "number" || !Number.isFinite(rate) || rate <= 0) {
    return "";
  }
  const assignments =
    typeof props.state.account?.assignments === "number" &&
    Number.isFinite(props.state.account.assignments) &&
    props.state.account.assignments > 1
      ? props.state.account.assignments
      : 1;
  const cu = ((rate / assignments) * secs) / 3600;
  const formatted = formatOutputCU(cu);
  if (!formatted) return "";
  return cu < 0.01 ? formatted : t("comfy.outputCuLive", { cu: formatted });
});

function formatOutputCUBadge(item: WorkflowOutput): string {
  const formatted = formatOutputCU(item.cu_consumed);
  if (!formatted) return "";
  if (
    typeof item.cu_consumed === "number" &&
    item.cu_consumed > 0 &&
    item.cu_consumed < 0.01
  ) {
    return formatted;
  }
  return item.cu_estimated
    ? t("comfy.outputCuEstimated", { cu: formatted })
    : formatted;
}

function formatOutputElapsed(elapsed: number): string {
  return formatColabOneDuration(elapsed, {
    precision: "auto",
    locale: colabOneLocaleCode.value,
  });
}

function formatOutputCreatedAtTooltip(
  epochSeconds: number | null | undefined,
): string {
  const compact = formatOutputCreatedAt(epochSeconds);
  if (!compact) return "";
  try {
    const raw = Number(epochSeconds);
    const ms = raw > 1e12 ? raw : raw * 1000;
    const localized = new Intl.DateTimeFormat(colabOneLocaleCode.value, {
      dateStyle: "medium",
      timeStyle: "medium",
    }).format(new Date(ms));
    return t("comfy.outputCreatedAtTooltip", { time: localized });
  } catch {
    return t("comfy.outputCreatedAtTooltip", { time: compact });
  }
}

function formatOutputCUTooltip(item: WorkflowOutput): string {
  const cuText = formatOutputCUExact(item.cu_consumed);
  if (!cuText) return "";
  const parts: string[] = [];
  if (item.gpu_name && item.gpu_name.trim()) {
    parts.push(item.gpu_name.trim());
  }
  if (
    typeof item.cu_rate === "number" &&
    Number.isFinite(item.cu_rate) &&
    item.cu_rate > 0
  ) {
    parts.push(t("billing.rateValue", { rate: item.cu_rate.toFixed(2) }));
  }
  if (Number.isFinite(item.elapsed) && item.elapsed > 0) {
    parts.push(
      t("task.elapsedTotal", { duration: formatOutputElapsed(item.elapsed) }),
    );
  }
  if (parts.length > 0) {
    const detail = parts.join(" · ");
    return item.cu_estimated
      ? t("comfy.outputCuTooltipEstimatedDetail", { cu: cuText, detail })
      : t("comfy.outputCuTooltipDetail", { cu: cuText, detail });
  }
  return t("comfy.outputCuTooltipSimple", { cu: cuText });
}

const formatComfyByteSize = formatColabOneComfyByteSize;

function formatComfyDownloadSpeed(speedBps: number): string {
  if (!Number.isFinite(speedBps) || speedBps <= 0) {
    return "0 MB/s";
  }
  if (speedBps >= 1024 ** 3) {
    return `${(speedBps / 1024 ** 3).toFixed(2)} GB/s`;
  }
  if (speedBps >= 1024 ** 2) {
    return `${(speedBps / 1024 ** 2).toFixed(1)} MB/s`;
  }
  if (speedBps >= 1024) {
    return `${(speedBps / 1024).toFixed(0)} KB/s`;
  }
  return `${Math.round(speedBps)} B/s`;
}

function formatComfyEta(seconds: number | null | undefined): string {
  if (
    seconds === null ||
    seconds === undefined ||
    !Number.isFinite(seconds) ||
    seconds < 0
  ) {
    return "";
  }
  const whole = Math.ceil(seconds);
  const mins = Math.floor(whole / 60);
  const secs = whole % 60;
  if (mins >= 60) {
    const hrs = Math.floor(mins / 60);
    const remMins = mins % 60;
    return `${hrs}:${String(remMins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

const comfyTaskDownloadSummary = computed(() => {
  const dl = comfyTask.value?.download;
  if (
    !dl ||
    (!dl.total_bytes && !dl.downloaded_bytes && !dl.speed_bps && !dl.filename)
  ) {
    return null;
  }
  const primary = t("comfy.downloadProgressMeta", {
    done: formatComfyByteSize(dl.downloaded_bytes || 0),
    total: formatComfyByteSize(dl.total_bytes || 0),
    speed:
      dl.phase === "verifying"
        ? t("device.downloadVerifying")
        : formatComfyDownloadSpeed(dl.speed_bps || 0),
  });
  const etaStr = dl.phase !== "verifying" ? formatComfyEta(dl.eta_seconds) : "";
  const verifyingCount =
    typeof dl.verifying_files === "number" && Number.isFinite(dl.verifying_files)
      ? Math.max(0, Math.floor(dl.verifying_files))
      : 0;
  const etaText = etaStr
    ? verifyingCount > 0
      ? t("device.downloadEtaVerifying", { eta: etaStr, count: verifyingCount })
      : t("device.downloadEta", { eta: etaStr })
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

// Workflow Studio & Drawer state
const workflows = computed(() => props.state.workflows || []);
const visibleStudioWorkflows = computed(() =>
  filterColabOneVisibleWorkflows(
    workflows.value,
    showBuiltinWorkflows.value,
    isShareMode.value,
  ),
);
const hasHiddenBuiltinWorkflows = computed(
  () =>
    !isShareMode.value &&
    !showBuiltinWorkflows.value &&
    workflows.value.some((w) => w.source === "builtin"),
);
const ttsEngines = computed<ComfyTtsEngineSpec[]>(
  () => props.state.tts_engines || [],
);
const selectedWorkflowId = ref("");
const pendingWorkflowId = ref("");
const selectedWorkflow = computed(() =>
  workflows.value.find((w) => w.id === selectedWorkflowId.value),
);
const isShortDrama = computed(() => selectedWorkflow.value?.pipeline?.kind === "short_drama");
const workflowNeedsComfyServer = computed(
  () => selectedWorkflow.value?.pipeline?.video_backend !== "longcat_avatar_native",
);
const allStudioEntries = computed(() =>
  buildColabOneStudioWorkflowEntries(workflows.value),
);
const studioEntries = computed(() =>
  buildColabOneStudioWorkflowEntries(visibleStudioWorkflows.value),
);
const pinnedWorkflowKeys = ref(
  isShareMode.value ? [] : readColabOnePinnedWorkflows(),
);
const studioWorkflowGroups = computed(() => {
  const groups = groupColabOneStudioWorkflowEntries(
    studioEntries.value,
    pinnedWorkflowKeys.value,
  );
  const hasPins = groups.some((group) => group.pinned);
  return groups.map((group) => ({
    ...group,
    sortable: group.pinned && group.entries.length > 1,
    title: hasPins
      ? t(group.pinned ? "comfy.pinnedWorkflows" : "comfy.otherWorkflows")
      : "",
    pinLabel: t(group.pinned ? "comfy.unpinWorkflow" : "comfy.pinWorkflow"),
  }));
});

function saveWorkflowPins(keys: string[]) {
  if (isShareMode.value) return;
  pinnedWorkflowKeys.value = keys;
  writeColabOnePinnedWorkflows(keys);
}

function setWorkflowPinned(key: string, pinned: boolean) {
  if (pinnedWorkflowKeys.value.includes(key) === pinned) return;
  saveWorkflowPins(
    pinned
      ? [key, ...pinnedWorkflowKeys.value]
      : pinnedWorkflowKeys.value.filter((item) => item !== key),
  );
}

const visiblePinnedKeys = computed(() =>
  studioWorkflowGroups.value
    .find((group) => group.pinned)
    ?.entries.map((entry) => entry.key) ?? [],
);
const {
  drag: workflowDrag,
  preview: workflowDragPreview,
  start: startWorkflowDrag,
  onKeydown: onWorkflowOrderKeydown,
} = useColabOneWorkflowOrder(visiblePinnedKeys, (source, target) => {
  const keys = moveColabOnePinnedWorkflow(
    pinnedWorkflowKeys.value,
    visiblePinnedKeys.value,
    source,
    target,
  );
  if (keys) saveWorkflowPins(keys);
});

function toggleWorkflowPin(
  entry: ColabOneStudioWorkflowEntry,
  event: MouseEvent,
) {
  deleteConfirmWorkflowId.value = "";
  const pinned = !pinnedWorkflowKeys.value.includes(entry.key);
  setWorkflowPinned(entry.key, pinned);
  emit(
    "notify",
    t(pinned ? "comfy.workflowPinned" : "comfy.workflowUnpinned", {
      name: studioEntryDisplayName(entry),
    }),
    "success",
  );
  // Moving to a different list remounts the card. Keep keyboard focus on its pin.
  if (event.detail === 0) {
    void nextTick(() => {
      tabsWrapRef.value
        ?.querySelector<HTMLButtonElement>(
          `[data-workflow-entry-key="${CSS.escape(entry.key)}"] .co-comfy-wf-pin-btn`,
        )
        ?.focus();
    });
  }
}

const builtinDigitalHumanGroup = computed(
  () => allStudioEntries.value.find((entry) => entry.isGroup) ?? null,
);
const activeDigitalHumanGroup = computed(() =>
  builtinDigitalHumanGroup.value &&
  selectedWorkflow.value &&
  builtinDigitalHumanGroup.value.workflows.some(
    (w) => w.id === selectedWorkflow.value!.id,
  )
    ? builtinDigitalHumanGroup.value
    : null,
);
const preferredDigitalHumanEngineId = ref<string>(
  readColabOnePreferredDigitalHumanEngine(),
);
watch(colabOneWorkflowShareId, () => {
  preferredDigitalHumanEngineId.value =
    readColabOnePreferredDigitalHumanEngine();
});
const digitalHumanGpuContext = computed(() =>
  resolveColabOneDigitalHumanGpuContext(
    props.state.runtime,
    props.state.settings?.gpu,
  ),
);
const digitalHumanSelection = computed(() =>
  resolveColabOneInitialDigitalHumanWorkflowId(
    builtinDigitalHumanGroup.value?.workflows,
    props.state.runtime,
    props.state.settings?.gpu,
    preferredDigitalHumanEngineId.value,
  ),
);
const recommendedDigitalHumanWorkflowId = computed(
  () => digitalHumanSelection.value.recommendedWorkflowId,
);
const fieldValues = ref<Record<string, string | number | boolean>>({});
const appliedFashionModelRef = ref<{ id: string; name: string } | null>(null);

const paramDrawerOpen = ref(false);
const outputsDrawerOpen = ref(false);
const outputsWorkflowScopeKey = ref("");
const outputsWorkflowScopeFallbackLabel = ref("");
const outputsWorkflowFilterKey = ref<string>(
  COLABONE_OUTPUT_WORKFLOW_FILTER_ALL,
);
const outputsWorkflowFilterMenuOpen = ref(false);
const outputsViewMode = ref<ColabOneOutputsViewMode>(
  readColabOneOutputsViewMode(),
);
const outputsSearchQuery = ref("");
const outputsKindFilter = ref<ColabOneOutputKindFilter>("all");
const outputsUnreadOnly = ref(false);
const outputsSortKey = ref<ColabOneOutputSortKey>("createdAt:desc");
const mobileAutoReleasePopoverOpen = ref(false);
const advancedExpanded = ref(false);
const viewportWidth = ref(
  typeof window !== "undefined" ? window.innerWidth : 1280,
);
const paramDrawerWidth = computed(() =>
  isShortDrama.value ? Math.min(viewportWidth.value, 1160) : Math.min(
    viewportWidth.value,
    Math.min(620, Math.max(420, viewportWidth.value - 32)),
  ),
);
const outputsDrawerWidth = computed(() =>
  computeColabOneOutputsDrawerWidth(
    viewportWidth.value,
    outputsViewMode.value,
    computeColabOneModelDrawerWidth(viewportWidth.value),
  ),
);

function onWindowResize() {
  viewportWidth.value = window.innerWidth;
}

const activeDrawerState = computed(() => {
  if (paramDrawerOpen.value && selectedWorkflow.value) {
    return {
      open: true,
      width: paramDrawerWidth.value,
      rootSelector: ".co-comfy-param-drawer-root",
    };
  }
  if (outputsDrawerOpen.value) {
    return {
      open: true,
      width: outputsDrawerWidth.value,
      rootSelector: ".co-comfy-outputs-drawer-root",
    };
  }
  return { open: false, width: 0, rootSelector: "" };
});

let releaseComfyDrawerBack: (() => void) | null = null;
let detachComfyDrawerSwipe: (() => void) | null = null;

function cleanupComfyDrawerMobileGestures() {
  releaseComfyDrawerBack?.();
  releaseComfyDrawerBack = null;
  detachComfyDrawerSwipe?.();
  detachComfyDrawerSwipe = null;
}

watch(
  activeDrawerState,
  (next) => {
    emit("drawer-state", next);
  },
  { immediate: true },
);

watch(
  [
    () => activeDrawerState.value.open,
    () => activeDrawerState.value.rootSelector,
  ] as const,
  ([isOpen, rootSelector]) => {
    cleanupComfyDrawerMobileGestures();
    if (!isOpen || !rootSelector) return;

    const closeActiveDrawer = () => {
      if (rootSelector === ".co-comfy-param-drawer-root") {
        closeParamDrawer();
      } else if (rootSelector === ".co-comfy-outputs-drawer-root") {
        closeOutputsDrawer();
      }
    };

    releaseComfyDrawerBack = registerColabOneOverlayBack(() => {
      if (deletePresetConfirmId.value) {
        deletePresetConfirmId.value = "";
        return false;
      }
      if (presetsPopoverOpen.value) {
        presetsPopoverOpen.value = false;
        return false;
      }
      if (mobileAutoReleasePopoverOpen.value) {
        mobileAutoReleasePopoverOpen.value = false;
        return false;
      }
      closeActiveDrawer();
    });

    detachComfyDrawerSwipe = attachColabOneRightDrawerSwipe({
      getDrawerElement: () =>
        document.querySelector<HTMLElement>(
          `${rootSelector} .ant-drawer-content-wrapper`,
        ),
      getMaskElement: () =>
        document.querySelector<HTMLElement>(`${rootSelector} .ant-drawer-mask`),
      canClose: () =>
        activeDrawerState.value.open &&
        activeDrawerState.value.rootSelector === rootSelector &&
        !mobileAutoReleasePopoverOpen.value &&
        !presetsPopoverOpen.value,
      onClose: closeActiveDrawer,
    });
  },
  { immediate: true },
);

interface PendingUpload {
  filename: string;
  data: string;
  kind: "image" | "audio";
}
const pendingUploads = ref<Record<string, PendingUpload>>({});
const uploadedInputIds = ref<Record<string, string>>({});
const uploadedNames = ref<Record<string, string>>({});
const localPreviews = ref<Record<string, string>>({});
const uploadingFields = ref<Record<string, boolean>>({});
const uploadingNames = ref<Record<string, string>>({});
const reservedFashionNames = ref<Record<string, string>>({});
const reservedFashionTokens: Record<
  ColabOneFashionPhotoGroupKind,
  Map<string, symbol>
> = {
  model: new Map<string, symbol>(),
  garment: new Map<string, symbol>(),
};
const fashionGroupUploadChains: Record<
  ColabOneFashionPhotoGroupKind,
  Promise<void>
> = {
  model: Promise.resolve(),
  garment: Promise.resolve(),
};
const reservedPoseRefTokens = new Map<string, symbol>();
const reservedPose3dTokens = new Map<string, symbol>();
let poseMediaMutationChain: Promise<void> = Promise.resolve();
const pose3dSavingCount = ref(0);
const pose3dSaving = computed(() => pose3dSavingCount.value > 0);
const pose3dSavedSeq = ref(0);
const fashionPoseResetSeq = ref(0);
const audioExtractResetSeq = ref(0);
const audioExtractUploading = ref(false);
let fashionBatchErrorSeq = 0;
const applyingModelViews = ref(false);
const hasUploadingField = computed(
  () =>
    Object.values(uploadingFields.value).some(Boolean) ||
    Object.keys(reservedFashionNames.value).length > 0 ||
    pose3dSaving.value ||
    applyingModelViews.value ||
    audioExtractUploading.value,
);
const uploadGen: Record<string, number> = {};
const submittingRun = ref(false);
const submittingOneShot = ref(false);
const isSubmittingAnyRun = computed(
  () => submittingRun.value || submittingOneShot.value,
);
let disposed = false;

// Real-time workflow draft persistence state
const DRAFT_SAVE_DEBOUNCE_MS = 350;
const draftMediaMeta = ref<Record<string, ColabOneWorkflowDraftMediaMeta>>({});
const draftMediaSourceIds = ref<Record<string, string>>({});
const draftStatus = ref<ColabOneWorkflowDraftStatus>("idle");
const draftStatusController = createColabOneDraftStatusController({
  onStatusChange: (status) => {
    draftStatus.value = status;
  },
  isVisible: () => paramDrawerOpen.value && Boolean(selectedWorkflow.value),
});
function setDraftStatus(next: ColabOneWorkflowDraftStatus) {
  draftStatusController.setStatus(next);
}
const draftStatusLabel = computed(() => {
  if (draftStatus.value === "saving") return t("comfy.draftSavingBadge");
  if (draftStatus.value === "saved") return t("comfy.draftSavedBadge");
  if (draftStatus.value === "restored") return t("comfy.draftRestoredBadge");
  return "";
});
let draftSaveTimer: ReturnType<typeof setTimeout> | null = null;
let draftDirty = false;
let draftWorkflowId = "";
let activeDraftWorkflow: WorkflowTemplate | undefined;
let draftLoadGen = 0;
let draftRestoreGen = 0;
let draftSaveGen = 0;
let draftRestoring = false;
const draftFieldMutationEpochs: Record<string, number> = {};
const draftMediaMutationEpochs: Record<string, number> = {};
let digitalHumanPersistChain: Promise<unknown> = Promise.resolve();

function bumpDraftFieldEpoch(wfId: string): number {
  const next = (draftFieldMutationEpochs[wfId] ?? 0) + 1;
  draftFieldMutationEpochs[wfId] = next;
  return next;
}

function getDraftFieldEpoch(wfId: string): number {
  return draftFieldMutationEpochs[wfId] ?? 0;
}

function draftMediaEpochKey(wfId: string, fieldKey: string): string {
  return `${wfId}::${fieldKey}`;
}

function bumpDraftMediaEpoch(wfId: string, fieldKey: string): number {
  const key = draftMediaEpochKey(wfId, fieldKey);
  const next = (draftMediaMutationEpochs[key] ?? 0) + 1;
  draftMediaMutationEpochs[key] = next;
  return next;
}

function getDraftMediaEpoch(wfId: string, fieldKey: string): number {
  return draftMediaMutationEpochs[draftMediaEpochKey(wfId, fieldKey)] ?? 0;
}

function enqueueDigitalHumanPersist<T>(task: () => Promise<T>): Promise<T> {
  const run = digitalHumanPersistChain.then(task, task);
  digitalHumanPersistChain = run.then(
    () => undefined,
    () => undefined,
  );
  return run;
}

function resolveDraftMediaWorkflowId(
  fieldKey: string,
  fallbackWfId: string,
): string {
  return draftMediaSourceIds.value[fieldKey] || fallbackWfId;
}

const isDigitalHumanWorkflow = computed(
  () => selectedWorkflow.value?.pipeline?.kind === "digital_human",
);
const isFashionTryOnWorkflow = computed(
  () => selectedWorkflow.value?.pipeline?.kind === "fashion_tryon",
);
const isAnimeDramaWorkflow = computed(
  () => selectedWorkflow.value?.pipeline?.kind === "anime_drama",
);
const isAudioExtractWorkflow = computed(
  () => selectedWorkflow.value?.pipeline?.kind === "audio_extract",
);
const audioExtractStudioRef = ref<InstanceType<
  typeof ColabOneAudioExtractStudio
> | null>(null);
const audioLibraryModalOpen = ref(false);
const audioLibraryModalMode = ref<"manage" | "picker">("manage");
const audioLibraryModalCategory = ref<
  "all" | "voice_clone" | "bgm" | "sfx" | "instrument" | "dialogue"
>("all");
const audioLibraryTargetField = ref<WorkflowField | null>(null);

function openAudioLibraryModal(opts?: {
  mode?: "manage" | "picker";
  category?: string;
  targetField?: string;
}) {
  pauseParamDrawerMedia();
  audioLibraryModalMode.value = opts?.mode === "picker" ? "picker" : "manage";
  const cat = String(opts?.category || "all");
  audioLibraryModalCategory.value = (
    ["all", "voice_clone", "bgm", "sfx", "instrument", "dialogue"].includes(cat)
      ? cat
      : "all"
  ) as "all" | "voice_clone" | "bgm" | "sfx" | "instrument" | "dialogue";
  if (opts?.targetField && selectedWorkflow.value) {
    audioLibraryTargetField.value =
      selectedWorkflow.value.fields.find((f) => f.key === opts.targetField) ||
      null;
  } else {
    audioLibraryTargetField.value = null;
  }
  audioLibraryModalOpen.value = true;
}

function openAudioLibraryPickerForField(field: WorkflowField) {
  pauseParamDrawerMedia();
  audioLibraryTargetField.value = field;
  audioLibraryModalMode.value = "picker";
  audioLibraryModalCategory.value = inferAudioLibraryCategoryForField(
    field.key,
  );
  audioLibraryModalOpen.value = true;
}

async function handleAudioLibraryPicked(picked: ColabOnePickedAudioAsset) {
  const target = audioLibraryTargetField.value;
  if (!target) return;
  try {
    const file = dataUrlToColabOneAudioFile(
      picked.data_url,
      picked.filename || `${picked.item.name}.wav`,
      picked.mime || "audio/wav",
    );
    await handleMediaFile(target, file);
    if (
      target.key === "pipeline.voice_ref_audio" &&
      picked.item.ref_text &&
      picked.item.ref_text.trim()
    ) {
      const refTextField = selectedWorkflow.value?.fields.find(
        (f) => f.key === "pipeline.voice_ref_text",
      );
      if (refTextField) {
        onFieldValueUpdate(refTextField, picked.item.ref_text.trim());
      } else {
        fieldValues.value["pipeline.voice_ref_text"] =
          picked.item.ref_text.trim();
      }
    }
    emit(
      "notify",
      t("audioLib.pickedAppliedToast", { name: picked.item.name }),
      "success",
    );
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioLib.loadFailed"),
      "error",
    );
  } finally {
    audioLibraryTargetField.value = null;
  }
}

function handleAudioExtractUpdateField(
  key: string,
  val: string | number | boolean,
) {
  const wf = selectedWorkflow.value;
  const field = wf?.fields.find((f) => f.key === key);
  if (field) {
    onFieldValueUpdate(field, val);
  } else {
    fieldValues.value[key] = val;
  }
}
const animeCastStudioOpen = ref(false);
const animeCastInitialCategory = ref<"character" | "scene" | "prop">("character");
const animeCastStartNewDraft = ref(false);
const animeCastTargetShotIdx = ref<number>(-1);
const animeCastRefreshTick = ref(0);
const animePickedCastEvent = ref<ColabOnePickedCastBindEvent | null>(null);
const animeStoryboardOpen = ref(false);

function openAnimeCastStudio(options?: ColabOneStoryboardOpenCastOptions) {
  animeCastInitialCategory.value = options?.category || "character";
  animeCastStartNewDraft.value = Boolean(options?.startNew);
  animeCastTargetShotIdx.value =
    typeof options?.targetShotIdx === "number" ? options.targetShotIdx : -1;
  animeCastStudioOpen.value = true;
}

watch(animeCastStudioOpen, (isOpen) => {
  if (!isOpen) {
    animeCastStartNewDraft.value = false;
    animeCastTargetShotIdx.value = -1;
  }
});

function handleAnimeCastUpdated() {
  animeCastRefreshTick.value += 1;
}

function handleAnimeCastPickedForShot(item: ColabOneAnimeCastRecord) {
  if (animeCastTargetShotIdx.value >= 0) {
    animePickedCastEvent.value = {
      tick: Date.now(),
      shotIdx: animeCastTargetShotIdx.value,
      cast: item,
    };
  }
  animeCastRefreshTick.value += 1;
}
const animeRunExtraInputs = ref<Record<string, string>>({});
const animeRunScope = new ColabOneAnimeRunScope();
const COLABONE_ANIME_QUICK_MEDIA_KEYS = new Set([
  "1.image",
  "2.image",
  "pipeline.cast_photo_2",
  "pipeline.cast_photo_3",
  "pipeline.cast_photo_4",
  "pipeline.voice_ref_audio",
  "pipeline.emotion_ref_audio",
  "pipeline.custom_sfx_audio",
  "pipeline.bgm_audio",
]);

async function handleApplyAnimeCastToQuick(
  payload: ColabOneAppliedAnimeCastPayload,
) {
  const wf = selectedWorkflow.value;
  if (!wf || !isAnimeDramaWorkflow.value || isSubmittingAnyRun.value) return;
  animeRunScope.reset();
  animeRunExtraInputs.value = {};
  fieldValues.value["pipeline.episode_json"] = "";
  fieldValues.value["pipeline.work_mode"] = "quick_shot";
  const castSlotKeys = [
    "1.image",
    "pipeline.cast_photo_2",
    "pipeline.cast_photo_3",
    "pipeline.cast_photo_4",
  ];
  const isScene = payload.cast.category === "scene";
  const targetKeys = isScene ? ["2.image"] : castSlotKeys;

  for (let i = 0; i < Math.min(payload.images.length, targetKeys.length); i += 1) {
    const item = payload.images[i];
    const field = wf.fields.find((f) => f.key === targetKeys[i]);
    if (!field || !item?.data_url) continue;
    const match = /^data:(image\/(?:png|jpeg|webp));base64,(.+)$/s.exec(
      item.data_url,
    );
    if (!match) continue;
    const mime = match[1];
    const blob = colabOneBase64ToBlob(match[2], mime);
    const file = new File([blob], item.filename || `anime_cast_${i + 1}.png`, {
      type: mime,
    });
    await handleMediaFile(field, file, {
      silentNotice: true,
      localOnly: true,
      preparedData: match[2],
    });
  }

  if (!isScene) {
    if (payload.cast.tts_engine) {
      fieldValues.value["pipeline.tts_engine"] = payload.cast.tts_engine;
    }
    if (payload.cast.voice_preset) {
      fieldValues.value["pipeline.voice_preset"] = payload.cast.voice_preset;
    }
    if (payload.cast.voice_language) {
      fieldValues.value["pipeline.quick_language"] = payload.cast.voice_language;
    }
    if (payload.cast.voice_prompt) {
      fieldValues.value["pipeline.voice_prompt"] = payload.cast.voice_prompt;
    }
    if (payload.cast.voice_ref_text) {
      fieldValues.value["pipeline.voice_ref_text"] = payload.cast.voice_ref_text;
    }
    if (payload.voiceRef?.data_url) {
      const audField = wf.fields.find(
        (f) => f.key === "pipeline.voice_ref_audio",
      );
      const audMatch = /^data:([^;]+);base64,(.+)$/s.exec(
        payload.voiceRef.data_url,
      );
      if (audField && audMatch) {
        const blob = colabOneBase64ToBlob(audMatch[2], audMatch[1]);
        const file = new File(
          [blob],
          payload.voiceRef.filename || "voice_ref.wav",
          { type: audMatch[1] },
        );
        await handleMediaFile(audField, file, {
          silentNotice: true,
          localOnly: true,
          preparedData: audMatch[2],
        });
      }
    }
  }
  emit("notify", `已将「${payload.cast.name}」应用到当前 2D 动漫单镜配置`, "success");
}

async function handleSubmitAnimeEpisode(
  episodePayload: Record<string, unknown>,
) {
  const wf = selectedWorkflow.value;
  if (!wf || !isAnimeDramaWorkflow.value || isSubmittingAnyRun.value) return;
  animeRunScope.reset();
  animeRunExtraInputs.value = {};
  fieldValues.value["pipeline.episode_json"] = "";
  fieldValues.value["pipeline.work_mode"] = "storyboard";
  fieldValues.value["pipeline.project_id"] = String(
    episodePayload.project_id || "anime_episode",
  );
  fieldValues.value["pipeline.anime_style"] = String(
    episodePayload.anime_style || "jp_cel",
  );
  fieldValues.value["pipeline.aspect_ratio"] = String(
    episodePayload.aspect_ratio || "16:9",
  );
  fieldValues.value["pipeline.keyframe_engine"] = String(
    episodePayload.keyframe_engine || "qwen21",
  );
  fieldValues.value["pipeline.video_engine"] = String(
    episodePayload.video_engine || "wan_hybrid",
  );
  fieldValues.value["pipeline.precision_mode"] = String(
    episodePayload.precision_mode || "auto",
  );
  fieldValues.value["pipeline.sfx_engine"] = String(
    episodePayload.sfx_engine || "auto",
  );
  fieldValues.value["pipeline.upscale_mode"] = String(
    episodePayload.upscale_mode || "anime_2x_sharp",
  );
  fieldValues.value["pipeline.deflicker_enabled"] = Boolean(
    episodePayload.deflicker_enabled,
  );
  fieldValues.value["pipeline.subtitle_mode"] = String(
    episodePayload.subtitle_mode || "bilingual_zh_ja",
  );
  fieldValues.value["pipeline.subtitle_burn_in"] = Boolean(
    episodePayload.subtitle_burn_in,
  );
  fieldValues.value["pipeline.export_stems_pack"] = Boolean(
    episodePayload.export_stems_pack,
  );

  if (!gpuReady.value) {
    emit(
      "notify",
      "整集分镜已保存在分镜工作台；请先启动远端 Colab GPU，再点击「同步分镜并一键渲染整集」上传素材并开始渲染",
      "warning",
    );
    return;
  }
  if (isSubmittingAnyRun.value) return;

  const targetRuntimeId = props.state.runtime.id;
  const targetWorkflowId = wf.id;
  const generation = animeRunScope.generation;
  const isCurrent = () =>
    !disposed &&
    animeRunScope.generation === generation &&
    props.state.runtime.id === targetRuntimeId &&
    selectedWorkflowId.value === targetWorkflowId;
  submittingRun.value = true;
  let readyToRun = false;
  try {
    const { cleanPayload, extraInputs } = await colabOneUploadAnimeEpisodeMedia(
      episodePayload,
      (payload) => colabOneCommand<{ id?: string }>("comfyui.input.upload", payload),
      isCurrent,
    );
    if (!isCurrent()) return;
    const serialized = JSON.stringify(cleanPayload);
    if (serialized.length > 195_000) {
      throw new Error(
        "整集分镜元数据超出单次提交上限，请精简分镜文案或拆分为多集渲染",
      );
    }
    animeRunExtraInputs.value = extraInputs;
    fieldValues.value["pipeline.episode_json"] = serialized;
    animeRunScope.prepare(targetRuntimeId, targetWorkflowId, serialized);
    readyToRun = true;
  } catch (err) {
    if (!disposed) {
      reportError(err);
    }
  } finally {
    submittingRun.value = false;
  }
  if (readyToRun && isCurrent()) {
    await runWorkflow();
  }
}
const isTtsAudioSource = computed(
  () =>
    isDigitalHumanWorkflow.value &&
    resolveColabOneAudioSource(fieldValues.value) === "tts",
);
const selectedTtsEngine = computed<ComfyTtsEngineSpec | undefined>(() =>
  resolveSelectedTtsEngine(
    selectedWorkflow.value,
    fieldValues.value,
    ttsEngines.value,
  ),
);
const visibleFields = computed(() => {
  const engine = isTtsAudioSource.value ? selectedTtsEngine.value : undefined;
  const isLongCatNative =
    selectedWorkflow.value?.pipeline?.video_backend === "longcat_avatar_native";
  const longCatNativeSamplingMode = isLongCatNative
    ? resolveColabOneLongCatNativeSamplingMode(fieldValues.value)
    : undefined;
  return (selectedWorkflow.value?.fields || [])
    .filter((f) => {
      if (
        isFashionExternalApiMode.value &&
        [
          "pipeline.tryon_engine",
          "pipeline.garment_cleanup",
          "pipeline.save_cleaned_garment",
          "pipeline.hand_proportion_guard",
          "pipeline.hand_refiner_engine",
          "pipeline.precision_mode",
          "pipeline.anchor_hero_shot",
          "pipeline.steps",
          "pipeline.seed",
        ].includes(f.key)
      )
        return false;
      if (!isWorkflowFieldVisible(f, fieldValues.value)) {
        return false;
      }
      if (longCatNativeSamplingMode === "non_distill_cfg") {
        if (f.key === "pipeline.mix_steps" || f.key === "pipeline.mix_alpha") {
          return false;
        }
      } else if (longCatNativeSamplingMode === "distill_lora_mix") {
        if (
          f.key === "pipeline.audio_guidance_scale" ||
          f.key === "pipeline.text_guidance_scale" ||
          f.key === "pipeline.num_inference_steps"
        ) {
          return false;
        }
      }
      if (engine) {
        if (
          f.key === "pipeline.voice_prompt" &&
          engine.supports_voice_design === false
        ) {
          return false;
        }
        if (
          f.key === "pipeline.emotion_prompt" &&
          engine.id === "moss_tts_v1_5"
        ) {
          return false;
        }
      }
      return true;
    })
    .map((field) => {
      if (
        !isFashionExternalApiMode.value ||
        field.key !== "pipeline.aspect_preset"
      )
        return field;
      const portraitOption =
        fieldValues.value[field.key] === "3x4_4k" ? "3x4_4k" : "3x4_2k";
      return {
        ...field,
        label: t("comfy.fashionApiAspectLabel"),
        description: t("comfy.fashionApiAspectHint"),
        options: [portraitOption, "1x1_2k", "2x3_2k"],
        option_labels: {
          "3x4_2k": "3:4",
          "3x4_4k": "3:4",
          "1x1_2k": "1:1",
          "2x3_2k": "2:3",
        },
      };
    });
});
const voiceRefTextRequired = computed(() =>
  isColabOneVoiceRefTextRequired(
    selectedWorkflow.value,
    fieldValues.value,
    uploadedInputIds.value,
    { ...draftMediaMeta.value, ...pendingUploads.value },
  ),
);
const fieldPartitions = computed(() => {
  const base = partitionWorkflowFields(visibleFields.value);
  if (!voiceRefTextRequired.value) {
    return base;
  }
  const advIdx = base.advanced.findIndex(
    (field) => field.key === "pipeline.voice_ref_text",
  );
  if (advIdx < 0) {
    return base;
  }
  const refTextField = base.advanced[advIdx];
  const nextAdvanced = [
    ...base.advanced.slice(0, advIdx),
    ...base.advanced.slice(advIdx + 1),
  ];
  const nextPrimary = [...base.primary];
  const refAudioIdx = nextPrimary.findIndex(
    (field) => field.key === "pipeline.voice_ref_audio",
  );
  if (refAudioIdx >= 0) {
    nextPrimary.splice(refAudioIdx + 1, 0, refTextField);
  } else {
    nextPrimary.push(refTextField);
  }
  return { primary: nextPrimary, advanced: nextAdvanced };
});
const standardPrimaryFields = computed(() => {
  const list = fieldPartitions.value.primary;
  if (isFashionTryOnWorkflow.value) {
    return list.filter(
      (field) => !COLABONE_FASHION_MANAGED_FIELD_KEYS.has(field.key),
    );
  }
  if (isAudioExtractWorkflow.value) {
    return list.filter(
      (field) => !COLABONE_AUDIO_EXTRACT_MANAGED_FIELD_KEYS.has(field.key),
    );
  }
  return list;
});
const standardAdvancedFields = computed(() => {
  const list = fieldPartitions.value.advanced;
  if (isFashionTryOnWorkflow.value) {
    return list.filter(
      (field) => !COLABONE_FASHION_MANAGED_FIELD_KEYS.has(field.key),
    );
  }
  if (isAudioExtractWorkflow.value) {
    return list.filter(
      (field) => !COLABONE_AUDIO_EXTRACT_MANAGED_FIELD_KEYS.has(field.key),
    );
  }
  return list;
});

function clearAllReservedFashionSlots() {
  reservedFashionTokens.model.clear();
  reservedFashionTokens.garment.clear();
  reservedPoseRefTokens.clear();
  reservedPose3dTokens.clear();
  fashionPoseResetSeq.value += 1;
  if (Object.keys(reservedFashionNames.value).length > 0) {
    reservedFashionNames.value = {};
  }
}

function releaseReservedPoseRefSlot(slotKey: string, token: symbol) {
  if (reservedPoseRefTokens.get(slotKey) !== token) {
    return;
  }
  reservedPoseRefTokens.delete(slotKey);
  if (slotKey in reservedFashionNames.value) {
    const next = { ...reservedFashionNames.value };
    delete next[slotKey];
    reservedFashionNames.value = next;
  }
}

function releaseReservedPose3dSlot(slotKey: string, token: symbol) {
  if (reservedPose3dTokens.get(slotKey) !== token) {
    return;
  }
  reservedPose3dTokens.delete(slotKey);
  if (slotKey in reservedFashionNames.value) {
    const next = { ...reservedFashionNames.value };
    delete next[slotKey];
    reservedFashionNames.value = next;
  }
}

function settledPoseRefSlotKeys(): string[] {
  return COLABONE_FASHION_POSE_REF_SLOT_KEYS.filter(
    (key) =>
      !isFashionSlotUploading(key) &&
      (Boolean(uploadedInputIds.value[key]) ||
        Boolean(pendingUploads.value[key]) ||
        Boolean(draftMediaMeta.value[key]) ||
        Boolean(localPreviews.value[key])),
  );
}

function activePoseRefSlotKeys(): string[] {
  return COLABONE_FASHION_POSE_REF_SLOT_KEYS.filter(
    (key) =>
      isFashionSlotUploading(key) ||
      Boolean(uploadedInputIds.value[key]) ||
      Boolean(pendingUploads.value[key]) ||
      Boolean(draftMediaMeta.value[key]) ||
      Boolean(localPreviews.value[key]),
  );
}

function settledPose3dSlotKeys(): string[] {
  return COLABONE_FASHION_POSE_3D_SLOT_KEYS.filter(
    (key) =>
      !isFashionSlotUploading(key) &&
      (Boolean(uploadedInputIds.value[key]) ||
        Boolean(pendingUploads.value[key]) ||
        Boolean(draftMediaMeta.value[key]) ||
        Boolean(localPreviews.value[key])),
  );
}

function activePose3dSlotKeys(): string[] {
  return COLABONE_FASHION_POSE_3D_SLOT_KEYS.filter(
    (key) =>
      isFashionSlotUploading(key) ||
      Boolean(uploadedInputIds.value[key]) ||
      Boolean(pendingUploads.value[key]) ||
      Boolean(draftMediaMeta.value[key]) ||
      Boolean(localPreviews.value[key]),
  );
}

function activePoseMediaSlotKeys(): string[] {
  return [...activePoseRefSlotKeys(), ...activePose3dSlotKeys()];
}

function settledPoseMediaSlotKeys(): string[] {
  return [...settledPoseRefSlotKeys(), ...settledPose3dSlotKeys()];
}

const fashionPoseRefItems = computed<ColabOneFashionPoseRefItem[]>(() => {
  if (!isFashionTryOnWorkflow.value) {
    return [];
  }
  return activePoseRefSlotKeys().map((key) => ({
    key,
    filename:
      uploadedNames.value[key] ||
      uploadingNames.value[key] ||
      reservedFashionNames.value[key] ||
      pendingUploads.value[key]?.filename ||
      draftMediaMeta.value[key]?.filename ||
      String(fieldValues.value[key] || "") ||
      key,
    previewUrl: localPreviews.value[key],
    uploading: isFashionSlotUploading(key),
    uploadedRemote: Boolean(uploadedInputIds.value[key]),
    hasPending: Boolean(pendingUploads.value[key]),
    hasDraft: Boolean(draftMediaMeta.value[key]),
  }));
});

const fashionPose3dItems = computed<ColabOneFashionPoseRefItem[]>(() => {
  if (!isFashionTryOnWorkflow.value) {
    return [];
  }
  return activePose3dSlotKeys().map((key) => ({
    key,
    filename:
      uploadedNames.value[key] ||
      uploadingNames.value[key] ||
      reservedFashionNames.value[key] ||
      pendingUploads.value[key]?.filename ||
      draftMediaMeta.value[key]?.filename ||
      String(fieldValues.value[key] || "") ||
      key,
    previewUrl: localPreviews.value[key],
    uploading: isFashionSlotUploading(key),
    uploadedRemote: Boolean(uploadedInputIds.value[key]),
    hasPending: Boolean(pendingUploads.value[key]),
    hasDraft: Boolean(draftMediaMeta.value[key]),
  }));
});

const fashionPoseShots = computed<ColabOneFashionPoseShot[]>(() => {
  if (!isFashionTryOnWorkflow.value) {
    return [];
  }
  return resolveColabOneFashionPoseShotsFromValues(
    fieldValues.value,
    activePoseMediaSlotKeys(),
  );
});

const fashionModelAudience = computed<string>(() => {
  if (!isFashionTryOnWorkflow.value) {
    return "auto";
  }
  const raw = String(fieldValues.value["pipeline.model_audience"] ?? "auto").trim();
  return raw || "auto";
});

const preferredPose3dBodyType = computed<ColabOnePose3DBodyType>(() =>
  resolveColabOnePose3DBodyTypeForAudience(fashionModelAudience.value),
);

const explicitRecommendedPose3dBodyType = computed<ColabOnePose3DBodyType | null>(() =>
  fashionModelAudience.value && fashionModelAudience.value !== "auto"
    ? preferredPose3dBodyType.value
    : null,
);

const pose3dBatchConverting = ref(false);
const pediatricPose3dGuardModalOpen = ref(false);
const pendingPose3dGuardMode = ref<"normal" | "one_shot">("normal");
let releasePediatricGuardBack: (() => void) | null = null;

watch(pediatricPose3dGuardModalOpen, (isOpen) => {
  releasePediatricGuardBack?.();
  releasePediatricGuardBack = null;
  if (!isOpen) return;
  releasePediatricGuardBack = registerColabOneOverlayBack(() => {
    if (pose3dBatchConverting.value) {
      return false;
    }
    pediatricPose3dGuardModalOpen.value = false;
  });
});

const mismatchedAdultPose3dShots = computed(() => {
  if (
    !isFashionTryOnWorkflow.value ||
    !isColabOnePediatricAudience(fashionModelAudience.value)
  ) {
    return [];
  }
  return fashionPoseShots.value.filter(
    (shot): shot is Extract<ColabOneFashionPoseShot, { kind: "pose3d" }> =>
      shot.kind === "pose3d" &&
      !isColabOnePediatricPose3DBodyType(
        shot.pose_data?.bodyType || shot.body_type || "female",
      ),
  );
});

const batchConvertibleAdultPose3dCount = computed(
  () => mismatchedAdultPose3dShots.value.filter((shot) => Boolean(shot.pose_data)).length,
);

function isFashionPoseNoteOnlyUpdate(
  prevShots: readonly ColabOneFashionPoseShot[],
  nextShots: readonly ColabOneFashionPoseShot[],
): boolean {
  if (prevShots.length !== nextShots.length) return false;
  let noteChanged = false;
  for (let i = 0; i < prevShots.length; i += 1) {
    const a = prevShots[i];
    const b = nextShots[i];
    if (a.kind !== b.kind) return false;
    if (a.kind === "preset" && b.kind === "preset") {
      if (a.preset_id !== b.preset_id) return false;
    } else if (a.kind === "text" && b.kind === "text") {
      if (a.prompt !== b.prompt || a.view !== b.view) return false;
    } else if (a.kind === "reference" && b.kind === "reference") {
      if (
        a.slot_key !== b.slot_key ||
        a.view !== b.view ||
        Boolean(a.borrow_scene_lighting) !== Boolean(b.borrow_scene_lighting)
      ) {
        return false;
      }
      if ((a.note || "") !== (b.note || "")) {
        noteChanged = true;
      }
    } else if (a.kind === "pose3d" && b.kind === "pose3d") {
      if (
        a.slot_key !== b.slot_key ||
        a.view !== b.view ||
        (a.label || "") !== (b.label || "") ||
        (a.body_type || "") !== (b.body_type || "") ||
        (a.pose_summary || "") !== (b.pose_summary || "") ||
        JSON.stringify(a.pose_data ?? null) !==
          JSON.stringify(b.pose_data ?? null)
      ) {
        return false;
      }
      if ((a.note || "") !== (b.note || "")) {
        noteChanged = true;
      }
    }
  }
  return noteChanged;
}

function handleFashionUpdatePoseShots(nextShots: ColabOneFashionPoseShot[]) {
  const wf = selectedWorkflow.value;
  if (!wf || !isFashionTryOnWorkflow.value || isSubmittingAnyRun.value) return;
  const prevShots = fashionPoseShots.value;
  const noteOnlyEdit = isFashionPoseNoteOnlyUpdate(prevShots, nextShots);
  ++draftRestoreGen;
  const serialized = serializeColabOneFashionPoseShots(nextShots);
  fieldValues.value[COLABONE_FASHION_POSE_SHOTS_KEY] = serialized;
  // Clear superseded hidden legacy fields once structured pose_shots takes over so
  // old hidden values can never resurrect if pose_ref media is later pruned.
  if ("pipeline.custom_pose_prompts" in fieldValues.value) {
    fieldValues.value["pipeline.custom_pose_prompts"] = "";
  }
  if ("pipeline.shot_pack" in fieldValues.value) {
    fieldValues.value["pipeline.shot_pack"] = "full_6";
  }
  for (let i = 1; i <= 6; i += 1) {
    const toggleKey = `pipeline.pose_${i}_enabled`;
    if (toggleKey in fieldValues.value) {
      fieldValues.value[toggleKey] = true;
    }
  }
  const referencedRefSlots = new Set<string>();
  const referenced3dSlots = new Set<string>();
  for (const shot of nextShots) {
    if (shot.kind === "reference") {
      referencedRefSlots.add(shot.slot_key);
    } else if (shot.kind === "pose3d") {
      referenced3dSlots.add(shot.slot_key);
    }
  }
  for (const slotKey of settledPoseRefSlotKeys()) {
    if (!referencedRefSlots.has(slotKey)) {
      const slotField = wf.fields.find((f) => f.key === slotKey);
      if (slotField) {
        clearMediaField(slotField);
      }
    }
  }
  for (const slotKey of settledPose3dSlotKeys()) {
    if (!referenced3dSlots.has(slotKey)) {
      const slotField = wf.fields.find((f) => f.key === slotKey);
      if (slotField) {
        clearMediaField(slotField);
      }
    }
  }
  draftDirty = true;
  scheduleDraftSave(!noteOnlyEdit);
}

async function handleFashionSavePose3d(
  payload: ColabOnePose3DConfirmPayload,
  options?: { silentToast?: boolean },
): Promise<boolean> {
  const wf = selectedWorkflow.value;
  if (!wf || !isFashionTryOnWorkflow.value || isSubmittingAnyRun.value) {
    return false;
  }
  const loadGen = draftLoadGen;
  const targetWfId = wf.id;
  const snapshotShots = fashionPoseShots.value;
  const requestedEditIdx =
    payload.editingIndex !== null &&
    payload.editingIndex >= 0 &&
    payload.editingIndex < snapshotShots.length
      ? payload.editingIndex
      : null;
  const replaceTargetSignature =
    payload.editingTargetSignature !== undefined
      ? payload.editingTargetSignature
      : requestedEditIdx !== null
        ? JSON.stringify(snapshotShots[requestedEditIdx])
        : null;
  const replaceTargetSlotKey =
    payload.editingTargetSlotKey !== undefined
      ? payload.editingTargetSlotKey
      : requestedEditIdx !== null && snapshotShots[requestedEditIdx]?.kind === "pose3d"
        ? snapshotShots[requestedEditIdx].slot_key
        : null;

  const resolveEditIndex = (
    shots: readonly ColabOneFashionPoseShot[],
  ): number => {
    if (
      requestedEditIdx === null &&
      replaceTargetSignature === null &&
      !replaceTargetSlotKey
    ) {
      return -1;
    }
    if (
      requestedEditIdx !== null &&
      requestedEditIdx >= 0 &&
      requestedEditIdx < shots.length &&
      (replaceTargetSignature === null ||
        JSON.stringify(shots[requestedEditIdx]) === replaceTargetSignature)
    ) {
      return requestedEditIdx;
    }
    if (replaceTargetSignature !== null) {
      const bySig = shots.findIndex(
        (s) => JSON.stringify(s) === replaceTargetSignature,
      );
      if (bySig >= 0) return bySig;
    }
    if (replaceTargetSlotKey) {
      const bySlot = shots.findIndex(
        (s) => s.kind === "pose3d" && s.slot_key === replaceTargetSlotKey,
      );
      if (bySlot >= 0) return bySlot;
    }
    return -1;
  };

  pose3dSavingCount.value += 1;
  const runSave = async (): Promise<boolean> => {
    if (
      disposed ||
      loadGen !== draftLoadGen ||
      selectedWorkflowId.value !== targetWfId ||
      isSubmittingAnyRun.value
    ) {
      return false;
    }
    const currentShots = resolveColabOneFashionPoseShotsFromValues(
      fieldValues.value,
      activePoseMediaSlotKeys(),
    );
    const editIdx = resolveEditIndex(currentShots);

    if (editIdx < 0 && currentShots.length >= COLABONE_FASHION_MAX_POSE_SHOTS) {
      emit(
        "notify",
        t("comfy.fashionPoseQueueFullToast", {
          max: COLABONE_FASHION_MAX_POSE_SHOTS,
        }),
        "info",
      );
      return false;
    }

    // Always prefer a fresh free pose_3d slot first so the previous pose remains
    // completely intact if remote upload fails; only fall back to atomic in-place
    // replacement when all 12 pose_3d slots are already occupied.
    const occupied = Array.from(
      new Set<string>([
        ...activePose3dSlotKeys(),
        ...reservedPose3dTokens.keys(),
      ]),
    );
    let targetSlot = pickColabOneNextFashionPose3dSlotKeys(occupied, 1)[0] || "";
    let reusedInPlace = false;
    if (!targetSlot && editIdx >= 0) {
      const existingShot = currentShots[editIdx];
      if (existingShot && existingShot.kind === "pose3d") {
        const sameSlotCount = currentShots.filter(
          (s) => s.kind === "pose3d" && s.slot_key === existingShot.slot_key,
        ).length;
        if (
          sameSlotCount === 1 &&
          !isFashionSlotUploading(existingShot.slot_key) &&
          !reservedPose3dTokens.has(existingShot.slot_key)
        ) {
          targetSlot = existingShot.slot_key;
          reusedInPlace = true;
        }
      }
    }
    if (!targetSlot) {
      emit(
        "notify",
        t("comfy.fashionMaxFullToast", { max: COLABONE_FASHION_MAX_POSE_3D }),
        "info",
      );
      return false;
    }

    const slotField = wf.fields.find((f) => f.key === targetSlot);
    if (!slotField) return false;
    if (!payload.blob || payload.blob.size <= 0) {
      reportError(t("comfy.errEmptyFile"));
      return false;
    }

    const file = new File([payload.blob], payload.filename || "pose3d.png", {
      type: "image/png",
    });
    const token = Symbol(targetSlot);
    reservedPose3dTokens.set(targetSlot, token);
    reservedFashionNames.value = {
      ...reservedFashionNames.value,
      [targetSlot]: file.name,
    };
    try {
      const res = await handleMediaFile(slotField, file, {
        silentNotice: true,
        uploadBeforeCommit: reusedInPlace,
      });
      if (
        disposed ||
        loadGen !== draftLoadGen ||
        selectedWorkflowId.value !== targetWfId
      ) {
        return false;
      }
      releaseReservedPose3dSlot(targetSlot, token);
      if (!res.ok) {
        if (res.error) {
          reportError(res.error);
        }
        if (!reusedInPlace) {
          const liveShotsNow = resolveColabOneFashionPoseShotsFromValues(
            fieldValues.value,
            activePoseMediaSlotKeys(),
          );
          const referenced = liveShotsNow.some(
            (s) => s.kind === "pose3d" && s.slot_key === targetSlot,
          );
          if (!referenced) {
            clearMediaField(slotField);
          }
        }
        return false;
      }

      if (!settledPose3dSlotKeys().includes(targetSlot)) {
        return false;
      }

      const liveShots = [
        ...resolveColabOneFashionPoseShotsFromValues(
          fieldValues.value,
          activePoseMediaSlotKeys(),
        ),
      ];
      const newShot: ColabOneFashionPoseShot = {
        kind: "pose3d",
        slot_key: targetSlot,
        view: payload.view,
        note: payload.note,
        ...(payload.label ? { label: payload.label } : {}),
        body_type: payload.poseData.bodyType,
        ...(payload.poseSummary ? { pose_summary: payload.poseSummary } : {}),
        pose_data: payload.poseData,
      };
      const existingSlotIdx = liveShots.findIndex(
        (s) => s.kind === "pose3d" && s.slot_key === targetSlot,
      );
      const resolvedLiveEditIdx =
        existingSlotIdx >= 0 ? existingSlotIdx : resolveEditIndex(liveShots);
      if (resolvedLiveEditIdx >= 0) {
        liveShots[resolvedLiveEditIdx] = newShot;
      } else if (liveShots.length < COLABONE_FASHION_MAX_POSE_SHOTS) {
        liveShots.push(newShot);
      } else {
        emit(
          "notify",
          t("comfy.fashionPoseQueueFullToast", {
            max: COLABONE_FASHION_MAX_POSE_SHOTS,
          }),
          "info",
        );
        if (!reusedInPlace) {
          clearMediaField(slotField);
        }
        return false;
      }

      handleFashionUpdatePoseShots(liveShots);
      pose3dSavedSeq.value += 1;
      if (!options?.silentToast) {
        if (res.uploaded) {
          emit("notify", t("comfy.pose3dSavedToast"), "success");
        } else if (res.staged) {
          emit("notify", t("comfy.pose3dStagedToast"), "info");
        }
      }
      if (res.error) {
        reportError(res.error);
      } else {
        emit("clearError");
      }
      return true;
    } finally {
      releaseReservedPose3dSlot(targetSlot, token);
    }
  };

  const chained = poseMediaMutationChain.then(runSave, runSave).finally(() => {
    pose3dSavingCount.value = Math.max(0, pose3dSavingCount.value - 1);
  });
  poseMediaMutationChain = chained.then(
    () => undefined,
    () => undefined,
  );
  return chained;
}

async function handleFashionBatchConvertPose3d(
  targetBodyType?: ColabOnePose3DBodyType,
): Promise<{ converted: number; skippedNoPoseData: number; failed: number }> {
  const wf = selectedWorkflow.value;
  if (
    !wf ||
    !isFashionTryOnWorkflow.value ||
    isSubmittingAnyRun.value ||
    pose3dSaving.value ||
    pose3dBatchConverting.value
  ) {
    return { converted: 0, skippedNoPoseData: 0, failed: 0 };
  }
  const destBodyType = targetBodyType || preferredPose3dBodyType.value;
  const loadGen = draftLoadGen;
  const targetWfId = wf.id;
  const snapshotShots = fashionPoseShots.value;
  const candidates: Array<{
    idx: number;
    shot: Extract<ColabOneFashionPoseShot, { kind: "pose3d" }>;
    signature: string;
  }> = [];
  let skippedNoPoseData = 0;

  for (let i = 0; i < snapshotShots.length; i += 1) {
    const shot = snapshotShots[i];
    if (!shot || shot.kind !== "pose3d") continue;
    const bt = shot.pose_data?.bodyType || shot.body_type || "female";
    if (isColabOnePediatricPose3DBodyType(bt)) continue;
    if (!shot.pose_data) {
      skippedNoPoseData += 1;
      continue;
    }
    if (isFashionSlotUploading(shot.slot_key)) continue;
    candidates.push({ idx: i, shot, signature: JSON.stringify(shot) });
  }

  if (candidates.length === 0) {
    return { converted: 0, skippedNoPoseData, failed: 0 };
  }

  pose3dBatchConverting.value = true;
  let converted = 0;
  let failed = 0;
  try {
    const aspect = resolveColabOnePose3DAspect(
      String(fieldValues.value["pipeline.aspect_preset"] || "3x4_2k"),
    );
    const renderItems = candidates.map((entry, idx) => ({
      id: String(idx),
      state: convertColabOnePose3DStateBodyType(entry.shot.pose_data!, destBodyType),
    }));
    const { renderColabOnePose3DBatchSnapshots } = await import(
      "./colabOnePose3DEngine"
    );
    const rendered = await renderColabOnePose3DBatchSnapshots(
      renderItems,
      aspect.exportWidth,
      aspect.exportHeight,
    );
    if (
      disposed ||
      loadGen !== draftLoadGen ||
      selectedWorkflowId.value !== targetWfId
    ) {
      return { converted: 0, skippedNoPoseData, failed: 0 };
    }
    const renderedById = new Map(rendered.map((item) => [item.id, item]));
    const nowStamp = Date.now();
    for (let i = 0; i < candidates.length; i += 1) {
      const entry = candidates[i]!;
      const res = renderedById.get(String(i));
      if (!res || !res.blob || res.blob.size <= 0) {
        failed += 1;
        continue;
      }
      const nextView =
        entry.shot.view && entry.shot.view !== "auto"
          ? entry.shot.view
          : res.inferredView;
      const saved = await handleFashionSavePose3d(
        {
          blob: res.blob,
          filename: `colabone_pose3d_${nowStamp}_${i + 1}.png`,
          poseData: res.poseData,
          poseSummary: res.poseSummary,
          view: nextView,
          note: entry.shot.note || "",
          label: entry.shot.label || "",
          editingIndex: entry.idx,
          editingTargetSignature: entry.signature,
          editingTargetSlotKey: entry.shot.slot_key,
        },
        { silentToast: true },
      );
      if (saved) {
        converted += 1;
      } else {
        failed += 1;
      }
    }
    if (converted > 0) {
      const targetLabel = t(`comfy.pose3dBody_${destBodyType}`);
      if (skippedNoPoseData > 0) {
        emit(
          "notify",
          t("comfy.pose3dBatchConvertPartialToast", {
            converted: String(converted),
            skipped: String(skippedNoPoseData),
          }),
          "info",
        );
      } else {
        emit(
          "notify",
          t("comfy.pose3dBatchConvertedToast", {
            count: String(converted),
            target: targetLabel,
          }),
          "success",
        );
      }
    }
    return { converted, skippedNoPoseData, failed };
  } catch (err: unknown) {
    if (!disposed) {
      reportError(err);
    }
    return { converted, skippedNoPoseData, failed: failed + 1 };
  } finally {
    pose3dBatchConverting.value = false;
  }
}

async function handlePediatricGuardConvertAndRun() {
  if (pose3dBatchConverting.value || submittingRun.value || submittingOneShot.value) return;
  const runMode = pendingPose3dGuardMode.value;
  const startLoadGen = draftLoadGen;
  const startWfId = selectedWorkflowId.value;
  const res = await handleFashionBatchConvertPose3d(preferredPose3dBodyType.value);
  pediatricPose3dGuardModalOpen.value = false;
  pendingPose3dGuardMode.value = "normal";
  if (
    disposed ||
    startLoadGen !== draftLoadGen ||
    selectedWorkflowId.value !== startWfId ||
    res.failed > 0 ||
    mismatchedAdultPose3dShots.value.length > 0
  ) {
    return;
  }
  if (runMode === "one_shot") {
    await executeOneShotWorkflowRun(true);
    return;
  }
  await executeWorkflowRun(true);
}

async function handlePediatricGuardContinueAnyway() {
  if (pose3dBatchConverting.value || submittingRun.value || submittingOneShot.value) return;
  const runMode = pendingPose3dGuardMode.value;
  pediatricPose3dGuardModalOpen.value = false;
  pendingPose3dGuardMode.value = "normal";
  if (runMode === "one_shot") {
    await executeOneShotWorkflowRun(true);
    return;
  }
  await executeWorkflowRun(true);
}

async function handleFashionAddPoseRefFiles(
  files: File[],
  replaceIndex: number | null,
) {
  const wf = selectedWorkflow.value;
  if (
    !wf ||
    !isFashionTryOnWorkflow.value ||
    isSubmittingAnyRun.value ||
    !files.length
  ) {
    return;
  }
  const validFiles: File[] = [];
  const validationErrors: string[] = [];
  const seenValidationErrors = new Set<string>();
  const addValidationError = (msg: string) => {
    if (msg && !seenValidationErrors.has(msg)) {
      seenValidationErrors.add(msg);
      validationErrors.push(msg);
    }
  };
  for (const file of files) {
    if (!IMAGE_EXT_RE.test(file.name)) {
      addValidationError(t("comfy.errUnsupportedImageFormat"));
      continue;
    }
    if (file.size <= 0) {
      addValidationError(t("comfy.errEmptyFile"));
      continue;
    }
    if (file.size > MAX_IMAGE_INPUT_BYTES) {
      addValidationError(t("comfy.errImageTooLarge"));
      continue;
    }
    validFiles.push(file);
  }
  if (validationErrors.length > 0) {
    fashionBatchErrorSeq += 1;
    reportError(validationErrors.join(" · "));
  }
  if (validFiles.length === 0) {
    return;
  }

  const loadGen = draftLoadGen;
  const batchStartErrorSeq = fashionBatchErrorSeq;
  const occupied = Array.from(
    new Set<string>([
      ...activePoseRefSlotKeys(),
      ...reservedPoseRefTokens.keys(),
    ]),
  );
  const currentShots = fashionPoseShots.value;
  const currentShotCount = currentShots.length;
  const validReplaceIdx =
    replaceIndex !== null &&
    replaceIndex >= 0 &&
    replaceIndex < currentShotCount
      ? replaceIndex
      : null;
  const replaceTargetSignature =
    validReplaceIdx !== null
      ? JSON.stringify(currentShots[validReplaceIdx])
      : null;
  const maxByQueue =
    validReplaceIdx !== null
      ? Math.max(1, COLABONE_FASHION_MAX_POSE_SHOTS - currentShotCount + 1)
      : Math.max(0, COLABONE_FASHION_MAX_POSE_SHOTS - currentShotCount);

  if (maxByQueue <= 0) {
    emit(
      "notify",
      t("comfy.fashionPoseQueueFullToast", {
        max: COLABONE_FASHION_MAX_POSE_SHOTS,
      }),
      "info",
    );
    return;
  }

  const requestedCount = Math.min(validFiles.length, maxByQueue);
  let targetSlots = pickColabOneNextFashionPoseRefSlotKeys(
    occupied,
    requestedCount,
  );
  if (targetSlots.length === 0 && validReplaceIdx !== null) {
    const targetShot = currentShots[validReplaceIdx];
    if (targetShot && targetShot.kind === "reference") {
      const sameSlotCount = currentShots.filter(
        (s) => s.kind === "reference" && s.slot_key === targetShot.slot_key,
      ).length;
      if (
        sameSlotCount === 1 &&
        !isFashionSlotUploading(targetShot.slot_key) &&
        !reservedPoseRefTokens.has(targetShot.slot_key)
      ) {
        targetSlots = [targetShot.slot_key];
      }
    }
  }
  if (targetSlots.length === 0) {
    emit(
      "notify",
      t("comfy.fashionMaxFullToast", { max: COLABONE_FASHION_MAX_POSE_REFS }),
      "info",
    );
    return;
  }

  const acceptedFiles = validFiles.slice(0, targetSlots.length);
  const overflowReason: "none" | "queue" | "refs" =
    validFiles.length <= acceptedFiles.length
      ? "none"
      : targetSlots.length < requestedCount
        ? "refs"
        : "queue";
  const fieldByKey = new Map(wf.fields.map((f) => [f.key, f]));

  const reservations: Array<{ slotKey: string; file: File; token: symbol }> = [];
  const nextReservedNames = { ...reservedFashionNames.value };
  for (let i = 0; i < acceptedFiles.length; i += 1) {
    const slotKey = targetSlots[i];
    const file = acceptedFiles[i];
    const token = Symbol(slotKey);
    reservedPoseRefTokens.set(slotKey, token);
    nextReservedNames[slotKey] = file.name;
    reservations.push({ slotKey, file, token });
  }
  reservedFashionNames.value = nextReservedNames;

  const runBatch = async () => {
    const batchErrors = [...validationErrors];
    const seenBatchErrors = new Set<string>(validationErrors);
    const addBatchError = (msg: string | undefined) => {
      const cleaned = typeof msg === "string" ? msg.trim() : "";
      if (cleaned && !seenBatchErrors.has(cleaned)) {
        seenBatchErrors.add(cleaned);
        batchErrors.push(cleaned);
      }
    };
    let uploadedCount = 0;
    let stagedCount = 0;
    let firstUploadedName = "";
    let firstStagedName = "";
    let queueOverflowedMidBatch = false;
    let pendingReplaceIdx = validReplaceIdx;

    try {
      for (const { slotKey, file, token } of reservations) {
        if (
          disposed ||
          loadGen !== draftLoadGen ||
          selectedWorkflowId.value !== wf.id
        ) {
          return;
        }
        const slotField = fieldByKey.get(slotKey);
        if (!slotField) {
          releaseReservedPoseRefSlot(slotKey, token);
          continue;
        }
        try {
          const res = await handleMediaFile(slotField, file, {
            silentNotice: true,
          });
          if (
            disposed ||
            loadGen !== draftLoadGen ||
            selectedWorkflowId.value !== wf.id
          ) {
            return;
          }
          if (res.error) {
            addBatchError(res.error);
          }
          releaseReservedPoseRefSlot(slotKey, token);
          if (!res.ok) {
            // If remote upload failed on a freshly allocated unreferenced pose_ref slot,
            // clean up any orphaned local preview/pending/draft state so it never burns
            // 1/6 pose-ref quota or shows a ghost entry in the preview lightbox.
            const liveShotsNow = resolveColabOneFashionPoseShotsFromValues(
              fieldValues.value,
              activePoseMediaSlotKeys(),
            );
            const referencedInShots = liveShotsNow.some(
              (s) => s.kind === "reference" && s.slot_key === slotKey,
            );
            if (!referencedInShots) {
              clearMediaField(slotField);
            }
            continue;
          }
          const liveSettled = settledPoseRefSlotKeys();
          if (!liveSettled.includes(slotKey)) {
            continue;
          }
          const inferred = inferColabOneFashionPoseView(file.name, "auto");
          const initialView =
            inferred === "back" || inferred === "detail" ? inferred : "auto";
          const newShot: ColabOneFashionPoseShot = {
            kind: "reference",
            slot_key: slotKey,
            view: initialView,
            note: "",
            borrow_scene_lighting: false,
          };
          const liveShots = [
            ...resolveColabOneFashionPoseShotsFromValues(
              fieldValues.value,
              activePoseMediaSlotKeys(),
            ),
          ];
          let placed = false;
          const existingSlotIdx = liveShots.findIndex(
            (s) => s.kind === "reference" && s.slot_key === slotKey,
          );
          if (existingSlotIdx >= 0) {
            liveShots[existingSlotIdx] = newShot;
            pendingReplaceIdx = null;
            placed = true;
          } else if (pendingReplaceIdx !== null) {
            let resolvedReplaceIdx = -1;
            if (
              pendingReplaceIdx >= 0 &&
              pendingReplaceIdx < liveShots.length &&
              (replaceTargetSignature === null ||
                JSON.stringify(liveShots[pendingReplaceIdx]) ===
                  replaceTargetSignature)
            ) {
              resolvedReplaceIdx = pendingReplaceIdx;
            } else if (replaceTargetSignature !== null) {
              resolvedReplaceIdx = liveShots.findIndex(
                (s) => JSON.stringify(s) === replaceTargetSignature,
              );
            }
            pendingReplaceIdx = null;
            if (resolvedReplaceIdx >= 0) {
              liveShots[resolvedReplaceIdx] = newShot;
              placed = true;
            } else if (liveShots.length < COLABONE_FASHION_MAX_POSE_SHOTS) {
              liveShots.push(newShot);
              placed = true;
            }
          } else if (liveShots.length < COLABONE_FASHION_MAX_POSE_SHOTS) {
            liveShots.push(newShot);
            placed = true;
          }
          if (!placed) {
            queueOverflowedMidBatch = true;
            const stillReferenced = liveShots.some(
              (s) => s.kind === "reference" && s.slot_key === slotKey,
            );
            if (!stillReferenced) {
              clearMediaField(slotField);
            }
            continue;
          }
          if (res.uploaded) {
            uploadedCount += 1;
            if (!firstUploadedName) firstUploadedName = file.name;
          } else if (res.staged) {
            stagedCount += 1;
            if (!firstStagedName) firstStagedName = file.name;
          }
          handleFashionUpdatePoseShots(liveShots);
        } finally {
          releaseReservedPoseRefSlot(slotKey, token);
        }
      }

      if (
        disposed ||
        loadGen !== draftLoadGen ||
        selectedWorkflowId.value !== wf.id
      ) {
        return;
      }

      const settledCount = uploadedCount + stagedCount;
      if (
        batchErrors.length === 0 &&
        settledCount > 0 &&
        fashionBatchErrorSeq === batchStartErrorSeq
      ) {
        emit("clearError");
      }
      if (uploadedCount > 0) {
        const displayName =
          settledCount > 1
            ? `${firstUploadedName} (+${settledCount - 1})`
            : firstUploadedName;
        emit(
          "notify",
          t("comfy.noticeUploadedRemote", { name: displayName }),
          "success",
        );
      } else if (stagedCount > 0) {
        const displayName =
          stagedCount > 1
            ? `${firstStagedName} (+${stagedCount - 1})`
            : firstStagedName;
        emit(
          "notify",
          t("comfy.noticeStagedUpload", { name: displayName }),
          "info",
        );
      }
      if (queueOverflowedMidBatch && settledCount === 0) {
        emit(
          "notify",
          t("comfy.fashionPoseQueueFullToast", {
            max: COLABONE_FASHION_MAX_POSE_SHOTS,
          }),
          "info",
        );
      } else if (
        (overflowReason === "queue" || queueOverflowedMidBatch) &&
        settledCount > 0
      ) {
        emit(
          "notify",
          t("comfy.fashionPoseQueueReachedToast", {
            max: COLABONE_FASHION_MAX_POSE_SHOTS,
            added: settledCount,
          }),
          "info",
        );
      } else if (overflowReason === "refs" && settledCount > 0) {
        emit(
          "notify",
          t("comfy.fashionMaxReachedToast", {
            max: COLABONE_FASHION_MAX_POSE_REFS,
            added: settledCount,
          }),
          "info",
        );
      }
      if (batchErrors.length > 0) {
        fashionBatchErrorSeq += 1;
        reportError(batchErrors.join(" · "));
      }
    } finally {
      for (const { slotKey, token } of reservations) {
        releaseReservedPoseRefSlot(slotKey, token);
      }
    }
  };

  const chained = poseMediaMutationChain.then(runBatch, runBatch);
  poseMediaMutationChain = chained.then(
    () => undefined,
    () => undefined,
  );
  return chained;
}

function releaseReservedFashionSlot(
  group: ColabOneFashionPhotoGroupKind,
  slotKey: string,
  token: symbol,
) {
  if (reservedFashionTokens[group].get(slotKey) !== token) {
    return;
  }
  reservedFashionTokens[group].delete(slotKey);
  if (slotKey in reservedFashionNames.value) {
    const next = { ...reservedFashionNames.value };
    delete next[slotKey];
    reservedFashionNames.value = next;
  }
}

function isFashionSlotUploading(key: string): boolean {
  return (
    Boolean(uploadingFields.value[key]) ||
    Boolean(reservedFashionNames.value[key])
  );
}

function settledFashionSlotKeys(
  group: ColabOneFashionPhotoGroupKind,
): string[] {
  const slots = getColabOneFashionSlotKeys(group);
  return slots.filter(
    (key) =>
      !isFashionSlotUploading(key) &&
      (Boolean(uploadedInputIds.value[key]) ||
        Boolean(pendingUploads.value[key]) ||
        Boolean(draftMediaMeta.value[key]) ||
        Boolean(localPreviews.value[key])),
  );
}

function activeFashionSlotKeys(group: ColabOneFashionPhotoGroupKind): string[] {
  const slots = getColabOneFashionSlotKeys(group);
  return slots.filter(
    (key) =>
      isFashionSlotUploading(key) ||
      Boolean(uploadedInputIds.value[key]) ||
      Boolean(pendingUploads.value[key]) ||
      Boolean(draftMediaMeta.value[key]) ||
      Boolean(localPreviews.value[key]),
  );
}

function buildFashionPhotoItems(
  group: ColabOneFashionPhotoGroupKind,
): ColabOneFashionPhotoItem[] {
  if (!isFashionTryOnWorkflow.value) {
    return [];
  }
  const activeKeys = activeFashionSlotKeys(group);
  const rolesFieldKey = getColabOneFashionRolesFieldKey(group);
  const parsedMeta = parseColabOneFashionPhotoMeta(
    fieldValues.value[rolesFieldKey],
    group,
  );
  const ordered = reconcileColabOneFashionPhotoList(
    group,
    activeKeys,
    fieldValues.value[rolesFieldKey],
  );
  return ordered.map(({ key, role }, idx) => {
    const filename =
      uploadedNames.value[key] ||
      uploadingNames.value[key] ||
      reservedFashionNames.value[key] ||
      pendingUploads.value[key]?.filename ||
      draftMediaMeta.value[key]?.filename ||
      String(fieldValues.value[key] || "") ||
      key;
    const uploading = isFashionSlotUploading(key);
    const effectiveRole =
      uploading && !parsedMeta.roles[key]
        ? guessColabOneFashionPhotoRole(group, filename, idx === 0).role
        : role;
    return {
      key,
      role: effectiveRole,
      filename,
      previewUrl: localPreviews.value[key],
      uploading,
      uploadedRemote: Boolean(uploadedInputIds.value[key]),
      hasPending: Boolean(pendingUploads.value[key]),
      hasDraft: Boolean(draftMediaMeta.value[key]),
    };
  });
}

const fashionModelPhotoItems = computed(() => buildFashionPhotoItems("model"));
const fashionGarmentPhotoItems = computed(() =>
  buildFashionPhotoItems("garment"),
);

const fashionModelDropzoneId = computed(() => {
  const field = selectedWorkflow.value?.fields.find((f) => f.key === "1.image");
  return field ? fieldInputId(field) : "co-fashion-model-dropzone";
});

const fashionGarmentDropzoneId = computed(() => {
  const field = selectedWorkflow.value?.fields.find((f) => f.key === "2.image");
  return field ? fieldInputId(field) : "co-fashion-garment-dropzone";
});

function persistFashionPhotoList(
  group: ColabOneFashionPhotoGroupKind,
  entries: Array<{ key: string; role: string }>,
  opts?: { preserveModelRef?: boolean },
) {
  if (group === "model" && !opts?.preserveModelRef) {
    appliedFashionModelRef.value = null;
  }
  const rolesFieldKey = getColabOneFashionRolesFieldKey(group);
  const roles: Record<string, string> = {};
  const order: string[] = [];
  for (const item of entries) {
    order.push(item.key);
    roles[item.key] = item.role;
  }
  fieldValues.value[rolesFieldKey] = serializeColabOneFashionPhotoMeta({
    order,
    roles,
  });
  draftDirty = true;
  scheduleDraftSave(true);
}

function pruneFashionPhotoRoles(
  wf: WorkflowTemplate | undefined,
  opts?: { persist?: boolean },
) {
  if (!wf || wf.pipeline?.kind !== "fashion_tryon") {
    return;
  }
  let changed = false;
  for (const group of ["model", "garment"] as const) {
    const rolesFieldKey = getColabOneFashionRolesFieldKey(group);
    const currentRaw = fieldValues.value[rolesFieldKey];
    const reconciled = reconcileColabOneFashionPhotoList(
      group,
      settledFashionSlotKeys(group),
      currentRaw,
    );
    const roles: Record<string, string> = {};
    for (const item of reconciled) {
      roles[item.key] = item.role;
    }
    const nextRaw = serializeColabOneFashionPhotoMeta({
      order: reconciled.map((item) => item.key),
      roles,
    });
    if (String(currentRaw ?? "") !== nextRaw) {
      fieldValues.value[rolesFieldKey] = nextRaw;
      changed = true;
    }
  }
  const currentPoseRaw = fieldValues.value[COLABONE_FASHION_POSE_SHOTS_KEY];
  if (typeof currentPoseRaw === "string" && currentPoseRaw.trim()) {
    const nextPoseRaw = pruneColabOneFashionPoseShotsForMedia(
      currentPoseRaw,
      activePoseMediaSlotKeys(),
    );
    if (currentPoseRaw !== nextPoseRaw) {
      fieldValues.value[COLABONE_FASHION_POSE_SHOTS_KEY] = nextPoseRaw;
      changed = true;
    }
  }
  if (changed && opts?.persist) {
    draftDirty = true;
    scheduleDraftSave(true);
  }
}

async function handleFashionAddFiles(
  group: ColabOneFashionPhotoGroupKind,
  files: File[],
) {
  const wf = selectedWorkflow.value;
  if (
    !wf ||
    !isFashionTryOnWorkflow.value ||
    isSubmittingAnyRun.value ||
    applyingModelViews.value ||
    !files.length
  ) {
    return;
  }
  // Validate format & size upfront before slicing to available capacity so invalid
  // files never displace valid files or trigger misleading max-limit notices.
  const validFiles: File[] = [];
  const validationErrors: string[] = [];
  const seenValidationErrors = new Set<string>();
  const addValidationError = (msg: string) => {
    if (msg && !seenValidationErrors.has(msg)) {
      seenValidationErrors.add(msg);
      validationErrors.push(msg);
    }
  };
  for (const file of files) {
    if (!IMAGE_EXT_RE.test(file.name)) {
      addValidationError(t("comfy.errUnsupportedImageFormat"));
      continue;
    }
    if (file.size <= 0) {
      addValidationError(t("comfy.errEmptyFile"));
      continue;
    }
    if (file.size > MAX_IMAGE_INPUT_BYTES) {
      addValidationError(t("comfy.errImageTooLarge"));
      continue;
    }
    validFiles.push(file);
  }
  if (validationErrors.length > 0) {
    fashionBatchErrorSeq += 1;
    reportError(validationErrors.join(" · "));
  }
  if (validFiles.length === 0) {
    return;
  }

  const loadGen = draftLoadGen;
  const batchStartErrorSeq = fashionBatchErrorSeq;
  const occupied = Array.from(
    new Set<string>([
      ...activeFashionSlotKeys(group),
      ...reservedFashionTokens[group].keys(),
    ]),
  );
  const freeSlots = pickColabOneNextFashionSlotKeys(
    group,
    occupied,
    validFiles.length,
  );
  if (freeSlots.length === 0) {
    emit(
      "notify",
      t("comfy.fashionMaxFullToast", {
        max: COLABONE_FASHION_MAX_REFS_PER_GROUP,
      }),
      "info",
    );
    return;
  }
  const acceptedFiles = validFiles.slice(0, freeSlots.length);
  const overflowTruncated = validFiles.length > acceptedFiles.length;
  const fieldByKey = new Map(wf.fields.map((f) => [f.key, f]));
  const rolesFieldKey = getColabOneFashionRolesFieldKey(group);

  // Reserve all picked slots synchronously with per-slot ownership tokens so rapid
  // drops cannot collide and aborted batches can never clobber newer reservations.
  const reservations: Array<{ slotKey: string; file: File; token: symbol }> = [];
  const nextReservedNames = { ...reservedFashionNames.value };
  for (let i = 0; i < acceptedFiles.length; i += 1) {
    const slotKey = freeSlots[i];
    const file = acceptedFiles[i];
    const token = Symbol(slotKey);
    reservedFashionTokens[group].set(slotKey, token);
    nextReservedNames[slotKey] = file.name;
    reservations.push({ slotKey, file, token });
  }
  reservedFashionNames.value = nextReservedNames;

  // Serialize upload-and-commit work per group via a FIFO promise chain so an
  // overlapping smaller drop can never finish ahead of Drop 1 and steal #1 Main.
  const runBatch = async () => {
    const batchErrors = [...validationErrors];
    const seenBatchErrors = new Set<string>(validationErrors);
    const addBatchError = (msg: string | undefined) => {
      const cleaned = typeof msg === "string" ? msg.trim() : "";
      if (cleaned && !seenBatchErrors.has(cleaned)) {
        seenBatchErrors.add(cleaned);
        batchErrors.push(cleaned);
      }
    };
    let uploadedCount = 0;
    let stagedCount = 0;
    let firstUploadedName = "";
    let firstStagedName = "";

    try {
      for (const { slotKey, file, token } of reservations) {
        if (
          disposed ||
          loadGen !== draftLoadGen ||
          selectedWorkflowId.value !== wf.id
        ) {
          return;
        }
        const slotField = fieldByKey.get(slotKey);
        if (!slotField) {
          releaseReservedFashionSlot(group, slotKey, token);
          continue;
        }
        try {
          const res = await handleMediaFile(slotField, file, {
            silentNotice: true,
          });
          if (
            disposed ||
            loadGen !== draftLoadGen ||
            selectedWorkflowId.value !== wf.id
          ) {
            return;
          }
          if (res.error) {
            addBatchError(res.error);
          }
          if (res.uploaded) {
            uploadedCount += 1;
            if (!firstUploadedName) firstUploadedName = file.name;
          } else if (res.staged) {
            stagedCount += 1;
            if (!firstStagedName) firstStagedName = file.name;
          }
          releaseReservedFashionSlot(group, slotKey, token);
          const liveSettled = settledFashionSlotKeys(group);
          if (!liveSettled.includes(slotKey)) {
            continue;
          }
          // Re-read the live reconciled list AFTER await so mid-upload promote/role/remove
          // operations on other photos in the group are never reverted.
          const otherSettled = liveSettled.filter((k) => k !== slotKey);
          const liveList = reconcileColabOneFashionPhotoList(
            group,
            otherSettled,
            fieldValues.value[rolesFieldKey],
          );
          const isFirst = liveList.length === 0;
          const { role } = guessColabOneFashionPhotoRole(
            group,
            file.name,
            isFirst,
          );
          liveList.push({ key: slotKey, role });
          persistFashionPhotoList(group, liveList);
        } finally {
          releaseReservedFashionSlot(group, slotKey, token);
        }
      }

      if (
        disposed ||
        loadGen !== draftLoadGen ||
        selectedWorkflowId.value !== wf.id
      ) {
        return;
      }

      const settledCount = uploadedCount + stagedCount;
      if (
        batchErrors.length === 0 &&
        settledCount > 0 &&
        fashionBatchErrorSeq === batchStartErrorSeq
      ) {
        emit("clearError");
      }

      if (uploadedCount > 0) {
        const displayName =
          settledCount > 1
            ? `${firstUploadedName} (+${settledCount - 1})`
            : firstUploadedName;
        emit(
          "notify",
          t("comfy.noticeUploadedRemote", { name: displayName }),
          "success",
        );
      } else if (stagedCount > 0) {
        const displayName =
          stagedCount > 1
            ? `${firstStagedName} (+${stagedCount - 1})`
            : firstStagedName;
        emit(
          "notify",
          t("comfy.noticeStagedUpload", { name: displayName }),
          "info",
        );
      }

      if (overflowTruncated && settledCount > 0) {
        emit(
          "notify",
          t("comfy.fashionMaxReachedToast", {
            max: COLABONE_FASHION_MAX_REFS_PER_GROUP,
            added: settledCount,
          }),
          "info",
        );
      }

      if (batchErrors.length > 0) {
        fashionBatchErrorSeq += 1;
        reportError(batchErrors.join(" · "));
      }
    } finally {
      for (const { slotKey, token } of reservations) {
        releaseReservedFashionSlot(group, slotKey, token);
      }
    }
  };

  const chained = fashionGroupUploadChains[group].then(runBatch, runBatch);
  fashionGroupUploadChains[group] = chained.then(
    () => undefined,
    () => undefined,
  );
  return chained;
}

function handleFashionRemovePhoto(
  group: ColabOneFashionPhotoGroupKind,
  slotKey: string,
) {
  const wf = selectedWorkflow.value;
  if (
    !wf ||
    isSubmittingAnyRun.value ||
    applyingModelViews.value ||
    isFashionSlotUploading(slotKey)
  )
    return;
  const slotField = wf.fields.find((f) => f.key === slotKey);
  if (slotField) {
    clearMediaField(slotField);
  }
  const rolesFieldKey = getColabOneFashionRolesFieldKey(group);
  const currentList = reconcileColabOneFashionPhotoList(
    group,
    settledFashionSlotKeys(group).filter((k) => k !== slotKey),
    fieldValues.value[rolesFieldKey],
  );
  persistFashionPhotoList(group, currentList);
}

function handleFashionPromotePhoto(
  group: ColabOneFashionPhotoGroupKind,
  slotKey: string,
) {
  if (
    isSubmittingAnyRun.value ||
    applyingModelViews.value ||
    isFashionSlotUploading(slotKey)
  )
    return;
  const rolesFieldKey = getColabOneFashionRolesFieldKey(group);
  const currentList = reconcileColabOneFashionPhotoList(
    group,
    settledFashionSlotKeys(group),
    fieldValues.value[rolesFieldKey],
  );
  const idx = currentList.findIndex((item) => item.key === slotKey);
  if (idx <= 0) return;
  const [moved] = currentList.splice(idx, 1);
  currentList.unshift(moved);
  persistFashionPhotoList(group, currentList, { preserveModelRef: true });
}

function handleFashionChangeRole(
  group: ColabOneFashionPhotoGroupKind,
  slotKey: string,
  role: string,
) {
  if (
    isSubmittingAnyRun.value ||
    applyingModelViews.value ||
    isFashionSlotUploading(slotKey)
  )
    return;
  const rolesFieldKey = getColabOneFashionRolesFieldKey(group);
  const currentList = reconcileColabOneFashionPhotoList(
    group,
    settledFashionSlotKeys(group),
    fieldValues.value[rolesFieldKey],
  );
  const target = currentList.find((item) => item.key === slotKey);
  if (!target || target.role === role) return;
  target.role = role;
  persistFashionPhotoList(group, currentList, { preserveModelRef: true });
}

// ---------------------------------------------------------------------------
// AI Provider Modal, AI Model Studio & Dual-Engine Direct Official-API Try-On
// ---------------------------------------------------------------------------

type ColabOneFashionRunEngine =
  | "colab_minimax"
  | "colab_flux2"
  | "colab_qwen_edit"
  | "api_volcengine"
  | "api_openai";

type ColabOneFashionHandRefinerEngine =
  | "colab_qwen_edit"
  | "colab_flux2"
  | "colab_minimax"
  | "api_openai"
  | "api_volcengine";

const fashionRunEngine = ref<ColabOneFashionRunEngine>("colab_minimax");
const aiProviderModalOpen = ref(false);
const aiProviderModalInitial = ref<"openai" | "volcengine">("volcengine");
const aiProvidersOverride = ref<
  import("./types").ColabOneAIProvidersState | null
>(null);
const modelStudioOpen = ref(false);
const modelStudioInitialTab = ref<"create" | "library">("create");

const guestLiveActivity = computed<ColabOneShareGuestActivity>(() => {
  if (!isShareMode.value) return { kind: "home" };
  if (aiProviderModalOpen.value) {
    return { kind: "ai_config" };
  }
  if (modelStudioOpen.value) {
    return { kind: "model_studio" };
  }
  if (outputsDrawerOpen.value) {
    return { kind: "outputs" };
  }
  if (paramDrawerOpen.value && selectedWorkflow.value) {
    return {
      kind: "workflow",
      workflowId: selectedWorkflow.value.id,
      label: selectedWorkflow.value.name,
    };
  }
  return { kind: "home" };
});

watch(
  guestLiveActivity,
  (next) => {
    if (!isShareMode.value) return;
    emit("guest-activity", next);
  },
  { immediate: true, deep: true },
);

const effectiveAIProviders = computed(
  () => aiProvidersOverride.value || props.state.ai_providers || null,
);
const aiPromptReady = computed(() =>
  Boolean(effectiveAIProviders.value?.openai?.prompt_ready),
);
const isFashionColabGpuEngine = computed(
  () =>
    fashionRunEngine.value === "colab_minimax" ||
    fashionRunEngine.value === "colab_flux2" ||
    fashionRunEngine.value === "colab_qwen_edit",
);
const isFashionExternalApiMode = computed(
  () =>
    isFashionTryOnWorkflow.value &&
    shareAllowExternalApi.value &&
    (fashionRunEngine.value === "api_volcengine" ||
      fashionRunEngine.value === "api_openai"),
);
const selectedFashionApiConfigured = computed(() => {
  if (fashionRunEngine.value === "api_volcengine") {
    return Boolean(effectiveAIProviders.value?.volcengine?.image_ready);
  }
  if (fashionRunEngine.value === "api_openai") {
    return Boolean(effectiveAIProviders.value?.openai?.image_ready);
  }
  return false;
});

function syncFashionRunEngineFromConfig(rawEngine?: string) {
  const gpuDisallowedInShare =
    isShareMode.value &&
    (!shareAllowGpuUse.value || shareCuExhausted.value) &&
    shareAllowExternalApi.value;
  const norm = String(rawEngine || "").trim().toLowerCase();
  if (
    (norm === "api_openai" || norm === "openai" || norm === "gpt_image") &&
    shareAllowExternalApi.value
  ) {
    fashionRunEngine.value = "api_openai";
    return;
  }
  if (
    (norm === "api_volcengine" || norm === "volcengine" || norm === "seedream") &&
    shareAllowExternalApi.value
  ) {
    fashionRunEngine.value = "api_volcengine";
    return;
  }
  if (gpuDisallowedInShare) {
    return;
  }
  if (norm === "flux2_dev" || norm === "colab_flux2" || norm === "flux2") {
    fashionRunEngine.value = "colab_flux2";
  } else if (
    norm === "qwen_edit_2511" ||
    norm === "colab_qwen_edit" ||
    norm === "qwen_edit"
  ) {
    fashionRunEngine.value = "colab_qwen_edit";
  } else {
    fashionRunEngine.value = "colab_minimax";
  }
}

function selectFashionRunEngine(engine: ColabOneFashionRunEngine) {
  fashionRunEngine.value = engine;
  if (!isFashionTryOnWorkflow.value) return;
  const backendMap: Record<string, string> = {
    colab_minimax: "minimax_h3",
    colab_flux2: "flux2_dev",
    colab_qwen_edit: "qwen_edit_2511",
  };
  const backendEngine = backendMap[engine];
  if (backendEngine && fieldValues.value["pipeline.tryon_engine"] !== backendEngine) {
    fieldValues.value = {
      ...fieldValues.value,
      "pipeline.tryon_engine": backendEngine,
    };
    scheduleDraftSave(true);
  }
}

const fashionHandRefinerEngine = computed<ColabOneFashionHandRefinerEngine>(() => {
  const raw = String(fieldValues.value["pipeline.hand_refiner_engine"] || "colab_qwen_edit")
    .trim()
    .toLowerCase();
  if (
    raw === "colab_qwen_edit" ||
    raw === "colab_flux2" ||
    raw === "colab_minimax" ||
    raw === "api_openai" ||
    raw === "api_volcengine"
  ) {
    return raw;
  }
  return "colab_qwen_edit";
});

const showFashionHandRefinerStrip = computed(
  () =>
    isFashionTryOnWorkflow.value &&
    isFashionColabGpuEngine.value &&
    String(fieldValues.value["pipeline.hand_proportion_guard"] || "auto")
      .trim()
      .toLowerCase() !== "off",
);

const fashionHandRefinerMissingApiKey = computed<"openai" | "volcengine" | null>(() => {
  if (!showFashionHandRefinerStrip.value) return null;
  if (
    fashionHandRefinerEngine.value === "api_openai" &&
    !effectiveAIProviders.value?.openai?.image_ready
  ) {
    return "openai";
  }
  if (
    fashionHandRefinerEngine.value === "api_volcengine" &&
    !effectiveAIProviders.value?.volcengine?.image_ready
  ) {
    return "volcengine";
  }
  return null;
});

function selectFashionHandRefinerEngine(engine: ColabOneFashionHandRefinerEngine) {
  if (fieldValues.value["pipeline.hand_refiner_engine"] === engine) return;
  fieldValues.value = {
    ...fieldValues.value,
    "pipeline.hand_refiner_engine": engine,
  };
  scheduleDraftSave(true);
}

watch(
  [
    () => isFashionTryOnWorkflow.value,
    () => String(fieldValues.value["pipeline.tryon_engine"] || "minimax_h3"),
  ],
  ([isFashion, backendEngine]) => {
    if (!isFashion || isFashionExternalApiMode.value) return;
    if (backendEngine === "flux2_dev") {
      fashionRunEngine.value = "colab_flux2";
    } else if (backendEngine === "qwen_edit_2511") {
      fashionRunEngine.value = "colab_qwen_edit";
    } else {
      fashionRunEngine.value = "colab_minimax";
    }
  },
  { immediate: true },
);

watch(
  [
    isShareMode,
    isFashionTryOnWorkflow,
    shareAllowGpuUse,
    shareCuExhausted,
    shareAllowExternalApi,
  ],
  ([share, isFashion, allowGpu, cuExhausted, allowApi]) => {
    if (!share || !isFashion) return;
    if ((!allowGpu || cuExhausted) && allowApi && isFashionColabGpuEngine.value) {
      if (effectiveAIProviders.value?.volcengine?.image_ready) {
        fashionRunEngine.value = "api_volcengine";
      } else if (effectiveAIProviders.value?.openai?.image_ready) {
        fashionRunEngine.value = "api_openai";
      } else {
        fashionRunEngine.value = "api_volcengine";
      }
    } else if (!allowApi && !isFashionColabGpuEngine.value) {
      selectFashionRunEngine("colab_minimax");
    }
  },
  { immediate: true },
);

watch(
  () => JSON.stringify(props.state.ai_providers),
  () => {
    aiProvidersOverride.value = null;
  },
);

function openAIProviderModal(initial?: "openai" | "volcengine") {
  if (isShareMode.value && !shareAllowExternalApi.value) return;
  if (initial) {
    aiProviderModalInitial.value = initial;
  } else if (fashionRunEngine.value === "api_openai") {
    aiProviderModalInitial.value = "openai";
  } else {
    aiProviderModalInitial.value = "volcengine";
  }
  aiProviderModalOpen.value = true;
}

function handleAIProvidersUpdated(
  next: import("./types").ColabOneAIProvidersState,
) {
  aiProvidersOverride.value = next;
  emit("sync");
}

function openFashionModelStudio(tab: "create" | "library" = "create") {
  if (
    isSubmittingAnyRun.value ||
    hasUploadingField.value ||
    sharePaused.value ||
    (isShareMode.value && !shareAllowGpuUse.value && !shareAllowExternalApi.value)
  )
    return;
  modelStudioInitialTab.value = tab;
  modelStudioOpen.value = true;
}

async function handleApplyGeneratedModelViews(
  views: ColabOneAppliedModelView[],
  meta?: ColabOneAppliedModelMeta,
) {
  const wf = selectedWorkflow.value;
  if (
    !wf ||
    !isFashionTryOnWorkflow.value ||
    !views.length ||
    sharePaused.value ||
    isSubmittingAnyRun.value ||
    hasUploadingField.value
  )
    return;
  const loadGen = draftLoadGen;
  const isCurrent = () =>
    !disposed && loadGen === draftLoadGen && selectedWorkflowId.value === wf.id;
  applyingModelViews.value = true;
  try {
    // Decode and validate the whole selection before replacing any existing photo.
    const prepared = views
      .slice(0, COLABONE_FASHION_MAX_REFS_PER_GROUP)
      .map((item, i) => {
        const match = /^data:(image\/(?:png|jpeg|webp));base64,(.+)$/s.exec(
          item.data_url,
        );
        if (!match) throw new Error(t("comfy.errUnsupportedImageFormat"));
        const mime = match[1];
        const blob = colabOneBase64ToBlob(match[2], mime);
        if (!blob.size) throw new Error(t("comfy.errEmptyFile"));
        if (blob.size > MAX_IMAGE_INPUT_BYTES) {
          throw new Error(t("comfy.errImageTooLarge"));
        }
        const ext =
          mime === "image/jpeg"
            ? "jpg"
            : mime === "image/webp"
              ? "webp"
              : "png";
        const filename =
          item.filename && IMAGE_EXT_RE.test(item.filename)
            ? item.filename
            : "ai_model_" + (i + 1) + "." + ext;
        const file = new File([blob], filename, { type: mime });
        return {
          file,
          data: match[2],
          role: item.role || (i === 0 ? "front" : "auto"),
        };
      });
    const slotKeys = getColabOneFashionSlotKeys("model");
    const nextEntries: Array<{ key: string; role: string }> = [];
    for (let i = 0; i < prepared.length; i += 1) {
      if (!isCurrent()) return;
      const field = wf.fields.find(
        (candidate) => candidate.key === slotKeys[i],
      );
      if (!field) throw new Error(t("comfy.errUnsupportedImageFormat"));
      const item = prepared[i];
      // Stage locally even with a running GPU. A transient Colab upload failure
      // must not discard a model selected from the persistent library.
      const result = await handleMediaFile(field, item.file, {
        silentNotice: true,
        localOnly: true,
        preparedData: item.data,
      });
      if (!isCurrent()) return;
      if (!result.ok)
        throw new Error(result.error || t("comfy.errReadLocalFile"));
      nextEntries.push({ key: field.key, role: item.role });
      if (result.error) reportError(result.error);
    }
    if (!isCurrent()) return;
    for (const key of settledFashionSlotKeys("model")) {
      if (!nextEntries.some((entry) => entry.key === key)) {
        const oldField = wf.fields.find((candidate) => candidate.key === key);
        if (oldField) clearMediaField(oldField);
      }
    }
    persistFashionPhotoList("model", nextEntries, { preserveModelRef: true });
    if (meta?.modelId || meta?.modelName) {
      appliedFashionModelRef.value = {
        id: String(meta.modelId || "").trim(),
        name: String(meta.modelName || "").trim(),
      };
    } else {
      appliedFashionModelRef.value = null;
    }
    if (meta !== undefined) {
      const appliedAudience = String(meta.audience || "").trim();
      const audienceField = wf.fields.find(
        (candidate) => candidate.key === "pipeline.model_audience",
      );
      if (audienceField) {
        const nextAudience =
          appliedAudience &&
          (!audienceField.options?.length ||
            audienceField.options.includes(appliedAudience))
            ? appliedAudience
            : "auto";
        if (fieldValues.value["pipeline.model_audience"] !== nextAudience) {
          fieldValues.value = {
            ...fieldValues.value,
            "pipeline.model_audience": nextAudience,
          };
          scheduleDraftSave(true);
        }
      }
    }
    emit(
      "notify",
      t("comfy.fashionModelAppliedToast", {
        count: String(nextEntries.length),
      }),
      "success",
    );
  } catch (err: unknown) {
    if (isCurrent()) reportError(err);
  } finally {
    applyingModelViews.value = false;
  }
}

async function resolveSlotAsDataURL(
  wfId: string,
  slotKey: string,
): Promise<{ data_url: string; filename: string } | null> {
  const pending = pendingUploads.value[slotKey];
  const preview = localPreviews.value[slotKey];
  const filename = uploadedNames.value[slotKey] || slotKey + ".png";
  if (pending && pending.data) {
    const mime = /\.jpe?g$/i.test(pending.filename)
      ? "image/jpeg"
      : /\.webp$/i.test(pending.filename)
        ? "image/webp"
        : "image/png";
    const dataUrl = pending.data.startsWith("data:")
      ? pending.data
      : `data:${mime};base64,${pending.data}`;
    return {
      data_url: dataUrl,
      filename: pending.filename || `${slotKey}.png`,
    };
  }
  const draftMeta = draftMediaMeta.value[slotKey];
  if (draftMeta) {
    try {
      const sourceWfId = draftMediaSourceIds.value[slotKey] || wfId;
      const loaded = await readColabOneWorkflowDraftMedia(sourceWfId, slotKey);
      if (loaded?.data) {
        const mime = loaded.mime || draftMeta.mime || "image/png";
        const dataUrl = loaded.data.startsWith("data:")
          ? loaded.data
          : `data:${mime};base64,${loaded.data}`;
        return {
          data_url: dataUrl,
          filename: loaded.filename || draftMeta.filename || `${slotKey}.png`,
        };
      }
    } catch {
      // Fall through to local preview
    }
  }
  if (preview) {
    if (preview.startsWith("data:")) {
      return {
        data_url: preview,
        filename,
      };
    }
    try {
      const resp = await fetch(preview);
      if (!resp.ok) return null;
      const blob = await resp.blob();
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("read preview failed"));
        reader.readAsDataURL(blob);
      });
      if (dataUrl) {
        return {
          data_url: dataUrl,
          filename,
        };
      }
    } catch {
      return null;
    }
  }
  return null;
}

async function runFashionTryOnExternalAPI() {
  const wf = selectedWorkflow.value;
  if (
    !wf ||
    !isFashionExternalApiMode.value ||
    isSubmittingAnyRun.value ||
    hasUploadingField.value
  )
    return;
  const loadGen = draftLoadGen;
  const isCurrent = () =>
    !disposed && loadGen === draftLoadGen && selectedWorkflowId.value === wf.id;
  const modelPhotos = fashionModelPhotoItems.value.map((item) => ({ ...item }));
  const garmentPhotos = fashionGarmentPhotoItems.value.map((item) => ({
    ...item,
  }));
  const shots = fashionPoseShots.value.map((shot) => ({ ...shot }));
  const values = { ...fieldValues.value };
  if (shots.length === 0) {
    reportError(t("comfy.fashionPoseEmptyError"));
    return;
  }
  const providerId =
    fashionRunEngine.value === "api_openai" ? "openai" : "volcengine";
  if (!selectedFashionApiConfigured.value) {
    openAIProviderModal(providerId);
    reportError(t("comfy.fashionApiNeedConfigFirst"));
    return;
  }

  submittingRun.value = true;
  try {
    const modelImages: Array<{
      role: string;
      filename: string;
      data_url: string;
    }> = [];
    for (const item of modelPhotos) {
      const resolved = await resolveSlotAsDataURL(wf.id, item.key);
      if (!isCurrent()) return;
      if (!resolved) throw new Error(t("comfy.errReadLocalFile"));
      if (resolved) {
        modelImages.push({
          role: item.role || "front",
          filename: resolved.filename,
          data_url: resolved.data_url,
        });
      }
    }
    if (!modelImages.length) {
      reportError(t("comfy.fashionApiNeedModelPhoto"));
      return;
    }

    const garmentImages: Array<{ filename: string; data_url: string }> = [];
    for (const item of garmentPhotos) {
      const resolved = await resolveSlotAsDataURL(wf.id, item.key);
      if (!isCurrent()) return;
      if (!resolved) throw new Error(t("comfy.errReadLocalFile"));
      if (resolved) {
        garmentImages.push({
          filename: resolved.filename,
          data_url: resolved.data_url,
        });
      }
    }
    if (!garmentImages.length) {
      reportError(t("comfy.fashionApiNeedGarmentPhoto"));
      return;
    }

    const poseShotsPayload: Array<{
      id: string;
      label: string;
      kind: string;
      view?: string;
      body_type?: string;
      prompt: string;
      ref_data_url?: string;
    }> = [];
    for (let i = 0; i < shots.length; i += 1) {
      const shot = shots[i];
      let refDataUrl: string | undefined;
      if (
        (shot.kind === "reference" || shot.kind === "pose3d") &&
        shot.slot_key
      ) {
        const refImg = await resolveSlotAsDataURL(wf.id, shot.slot_key);
        if (!isCurrent()) return;
        if (!refImg) throw new Error(t("comfy.errReadLocalFile"));
        if (refImg?.data_url) {
          refDataUrl = refImg.data_url;
        }
      }
      let labelStr = `#${i + 1}`;
      let promptStr = "";
      if (shot.kind === "text") {
        labelStr = shot.prompt.slice(0, 18) || `#${i + 1}`;
        promptStr = shot.prompt;
      } else if (shot.kind === "preset") {
        const preset = COLABONE_FASHION_POSE_PRESET_BY_ID.get(shot.preset_id);
        labelStr = preset ? t(preset.labelKey) : shot.preset_id;
        promptStr = preset
          ? `${preset.fallbackLabel} (${preset.view} studio lookbook view)`
          : shot.preset_id;
      } else if (shot.kind === "pose3d") {
        labelStr = shot.label || shot.note || `#${i + 1}`;
        promptStr =
          shot.pose_summary ||
          shot.note ||
          shot.label ||
          "match 3D mannequin pose";
      } else {
        labelStr = shot.note || `#${i + 1}`;
        promptStr = shot.note || "match pose reference";
      }
      if (shot.kind !== "preset" && shot.view !== "auto") {
        promptStr += ". Required camera view: " + shot.view + ".";
      }
      if (shot.kind === "reference") {
        promptStr += shot.borrow_scene_lighting
          ? " Borrow the scene and lighting from this pose reference."
          : " Use this reference for pose and framing only; retain the selected scene and lighting.";
      }
      const resolvedView =
        shot.kind === "preset"
          ? (COLABONE_FASHION_POSE_PRESET_BY_ID.get(shot.preset_id)?.view ?? "front")
          : shot.view;
      const resolvedBodyType =
        shot.kind === "pose3d"
          ? (shot.pose_data?.bodyType || shot.body_type || undefined)
          : undefined;
      poseShotsPayload.push({
        id: `shot_${i + 1}`,
        label: labelStr,
        kind: shot.kind,
        view: resolvedView,
        ...(resolvedBodyType ? { body_type: resolvedBodyType } : {}),
        prompt: promptStr,
        ref_data_url: refDataUrl,
      });
    }

    const rawAspect = String(values["pipeline.aspect_preset"] || "3x4_2k");
    const aspectMap: Record<string, string> = {
      "3x4_2k": "3:4",
      "3x4_4k": "3:4",
      "1x1_2k": "1:1",
      "2x3_2k": "2:3",
    };
    const modelAudience = String(
      values["pipeline.model_audience"] || "auto",
    ).trim() || "auto";
    const scenePreset = String(
      values["pipeline.scene_preset"] || "studio_light_gray",
    );
    const garmentNotes = String(values["pipeline.garment_notes"] || "").trim();
    const keepAccessories = Boolean(values["pipeline.keep_accessories"]);
    const stylingMatch = String(
      values["pipeline.styling_match"] || "auto_match",
    );
    const colorFidelity = String(values["pipeline.color_fidelity"] || "strict");
    const styleNote = String(
      values["pipeline.custom_style_prompt"] || "",
    ).trim();
    const sceneKey = "pipeline.scene_ref_photo";
    const sceneSelected = Boolean(
      pendingUploads.value[sceneKey] ||
      draftMediaMeta.value[sceneKey] ||
      localPreviews.value[sceneKey] ||
      uploadedInputIds.value[sceneKey],
    );
    const sceneRefImage = await resolveSlotAsDataURL(wf.id, sceneKey);
    if (!isCurrent()) return;
    if (sceneSelected && !sceneRefImage)
      throw new Error(t("comfy.errReadLocalFile"));

    await colabOneCommand("fashion.tryon.run_api", {
      provider_id: providerId,
      model_images: modelImages,
      garment_images: garmentImages,
      pose_shots: poseShotsPayload,
      model_audience: modelAudience,
      scene_preset: scenePreset,
      scene_ref_image: sceneRefImage || undefined,
      aspect_preset: aspectMap[rawAspect] || "3:4",
      quality: "high",
      garment_notes: garmentNotes,
      keep_accessories: keepAccessories,
      styling_match: stylingMatch,
      color_fidelity: colorFidelity,
      style_note: styleNote,
      ...(appliedFashionModelRef.value?.id
        ? { fashion_model_id: appliedFashionModelRef.value.id }
        : {}),
      ...(appliedFashionModelRef.value?.name
        ? { fashion_model_name: appliedFashionModelRef.value.name }
        : {}),
      ...(typeof values[COLABONE_FASHION_POSE_SHOTS_KEY] === "string" &&
      String(values[COLABONE_FASHION_POSE_SHOTS_KEY]).trim()
        ? { pose_shots_json: String(values[COLABONE_FASHION_POSE_SHOTS_KEY]) }
        : {}),
    });
    if (!disposed) emit("sync");
    if (!isCurrent()) return;
    emit("notify", t("comfy.fashionApiTryOnStartedToast"), "success");
    closeParamDrawer();
  } catch (err: unknown) {
    if (isCurrent()) reportError(err);
  } finally {
    submittingRun.value = false;
  }
}
const voiceRefRequired = computed(() =>
  isColabOneVoiceRefRequired(selectedWorkflow.value, fieldValues.value),
);
const showTtsEngineStrip = computed(
  () => isTtsAudioSource.value && !!selectedTtsEngine.value,
);

interface WorkflowPreflightItem {
  tone: "warning" | "ready" | "info";
  text: string;
}

const PREFLIGHT_DISK_HEADROOM_BYTES = 4 * 1024 ** 3;

function formatGiBFloor(gb: number): string {
  if (!Number.isFinite(gb) || gb <= 0) return "0";
  const floored = Math.floor(gb * 10) / 10;
  return floored.toFixed(1).replace(/\.0$/, "");
}

const workflowPreflightItems = computed<WorkflowPreflightItem[]>(() => {
  const wf = selectedWorkflow.value;
  if (!wf) return [];
  if (isFashionExternalApiMode.value) {
    if (!selectedFashionApiConfigured.value) {
      return [
        {
          tone: "warning",
          text: t("comfy.fashionApiPreflightNeedKey"),
        },
      ];
    }
    return [
      {
        tone: "ready",
        text: t("comfy.fashionApiPreflightReady"),
      },
    ];
  }
  const primaryGpuMib = props.state.runtime.gpu?.total_mib;
  const fallbackGpuMib = props.state.runtime.resources?.gpu?.total_mib;
  const gpuTotalMib = gpuReady.value
    ? typeof primaryGpuMib === "number" &&
      Number.isFinite(primaryGpuMib) &&
      primaryGpuMib > 0
      ? primaryGpuMib
      : typeof fallbackGpuMib === "number" &&
          Number.isFinite(fallbackGpuMib) &&
          fallbackGpuMib > 0
        ? fallbackGpuMib
        : undefined
    : undefined;
  const estimatedGpuMib = gpuTotalMib ?? digitalHumanGpuContext.value.vramMib;
  const fashionPreflight = isFashionTryOnWorkflow.value
    ? resolveColabOneFashionPreflight(fieldValues.value, estimatedGpuMib)
    : null;
  const ttsEngine = isTtsAudioSource.value
    ? selectedTtsEngine.value
    : undefined;
  const effectiveWfMinVramMib = fashionPreflight
    ? fashionPreflight.minVramMib
    : wf.min_vram_mib || 0;
  const effectiveWfMinDiskMib = fashionPreflight
    ? fashionPreflight.minDiskMib
    : wf.min_disk_mib || 0;
  const minVramMib = Math.max(
    effectiveWfMinVramMib,
    ttsEngine?.min_vram_mib || 0,
  );
  const minDiskMib = Math.max(
    effectiveWfMinDiskMib,
    ttsEngine?.min_disk_mib || 0,
  );
  const modelBytes = fashionPreflight
    ? fashionPreflight.modelBytes
    : workflowModelsTotalBytes(wf);
  if (minVramMib <= 0 && minDiskMib <= 0 && modelBytes <= 0 && !(wf.models?.length || 0)) {
    return [];
  }

  // For fashion_tryon, active_pack === wf.id does not guarantee that the currently
  // selected precision_mode (BF16 vs INT8) or garment_cleanup (RMBG 3.0) variant weights
  // are cached locally, so always run dynamic fashion preflight disk/download checks.
  const isPackActive =
    gpuReady.value &&
    comfy.value?.active_pack === wf.id &&
    !isFashionTryOnWorkflow.value;
  const items: WorkflowPreflightItem[] = [];
  if (gpuReady.value) {
    if (
      minVramMib > 0 &&
      gpuTotalMib !== undefined &&
      gpuTotalMib < minVramMib
    ) {
      const requiredGb = Math.max(1, Math.ceil(minVramMib / 1024));
      const recommendedGpuText =
        ttsEngine &&
        (ttsEngine.min_vram_mib || 0) > effectiveWfMinVramMib
          ? `${requiredGb} GB+ GPU`
          : wf.recommended_gpu
            ? tb(wf.recommended_gpu)
            : `${requiredGb} GB+ GPU`;
      items.push({
        tone: "warning",
        text: t(
          isShareMode.value
            ? "comfy.preflightVramInsufficientShare"
            : "comfy.preflightVramInsufficient",
          {
            required: requiredGb,
            available: formatGiBFloor(gpuTotalMib / 1024),
            gpu: recommendedGpuText,
          },
        ),
      });
    }

    const resDisk = props.state.runtime.resources?.disk;
    const hasResDisk =
      typeof resDisk?.total_bytes === "number" &&
      Number.isFinite(resDisk.total_bytes) &&
      resDisk.total_bytes > 0 &&
      typeof resDisk?.free_bytes === "number" &&
      Number.isFinite(resDisk.free_bytes) &&
      resDisk.free_bytes >= 0;
    const rawDiskFree = props.state.runtime.disk_free;
    const hasRawDiskFree =
      typeof rawDiskFree === "number" &&
      Number.isFinite(rawDiskFree) &&
      rawDiskFree >= 0;
    const diskFreeBytes =
      hasRawDiskFree && rawDiskFree > 0
        ? rawDiskFree
        : hasResDisk
          ? resDisk!.free_bytes
          : hasRawDiskFree
            ? rawDiskFree
            : undefined;
    if (diskFreeBytes !== undefined) {
      const drive = props.state.runtime.drive;
      const isDriveWeightsMounted = Boolean(
        drive?.connected &&
          (drive.mode === "colab_drivefs" || drive.mode === "mount"),
      );
      const cachedTtsEngines = (
        props.state.runtime.comfyui as
          { cached_tts_engines?: string[] } | undefined
      )?.cached_tts_engines;
      const isTtsEngineCached = Boolean(
        ttsEngine &&
          Array.isArray(cachedTtsEngines) &&
          cachedTtsEngines.includes(ttsEngine.id),
      );
      const wfDiskBytes = isPackActive
        ? PREFLIGHT_DISK_HEADROOM_BYTES
        : effectiveWfMinDiskMib > 0
          ? isDriveWeightsMounted
            ? PREFLIGHT_DISK_HEADROOM_BYTES
            : effectiveWfMinDiskMib * 1024 ** 2
          : 0;
      const uncachedTtsDiskBytes =
        ttsEngine && !isTtsEngineCached && (ttsEngine.min_disk_mib || 0) > 0
          ? (ttsEngine.min_disk_mib || 0) * 1024 ** 2
          : 0;
      const requiredDiskBytes = wfDiskBytes + uncachedTtsDiskBytes;
      const reclaimableDiskBytes = Number(
        (
          props.state.runtime.comfyui as
            | { reclaimable_disk_bytes?: number }
            | undefined
        )?.reclaimable_disk_bytes || 0,
      );
      if (requiredDiskBytes > 0 && diskFreeBytes < requiredDiskBytes) {
        const requiredGb = Math.max(
          1,
          Math.ceil(requiredDiskBytes / 1024 ** 3),
        );
        if (
          Number.isFinite(reclaimableDiskBytes) &&
          reclaimableDiskBytes > 0 &&
          diskFreeBytes + reclaimableDiskBytes >= requiredDiskBytes
        ) {
          items.push({
            tone: "info",
            text: t("comfy.preflightDiskWillReclaim", {
              required: requiredGb,
              available: formatGiBFloor(diskFreeBytes / 1024 ** 3),
              reclaimable: formatGiBFloor(reclaimableDiskBytes / 1024 ** 3),
            }),
          });
        } else {
          items.push({
            tone: "warning",
            text: t("comfy.preflightDiskInsufficient", {
              required: requiredGb,
              available: formatGiBFloor(diskFreeBytes / 1024 ** 3),
            }),
          });
        }
      }
    }
  }

  if (items.length === 0) {
    if (isPackActive) {
      items.push({
        tone: "ready",
        text: t("comfy.preflightPackReady"),
      });
    } else if (modelBytes > 0) {
      items.push({
        tone: "info",
        text: t("comfy.preflightPackWillDownload", {
          size: formatComfyByteSize(modelBytes),
        }),
      });
    } else if (effectiveWfMinDiskMib > 0) {
      items.push({
        tone: "info",
        text: t("comfy.preflightNativeDiskFootprint", {
          size: formatComfyByteSize(effectiveWfMinDiskMib * 1024 ** 2),
        }),
      });
    }
  }
  return items;
});

const hasWorkflowSpecs = computed(() => {
  const wf = selectedWorkflow.value;
  if (!wf) return false;
  return Boolean(
    wf.min_vram_mib > 0 ||
      (wf.min_disk_mib || 0) > 0 ||
      wf.recommended_gpu ||
      wf.models?.length ||
      wf.custom_nodes?.length,
  );
});

function formatTtsSampleRateKhz(sampleRate: number): string {
  const khz = sampleRate / 1000;
  return Number.isInteger(khz)
    ? String(khz)
    : khz.toFixed(1).replace(/\.0$/, "");
}

const advancedPresetSummary = computed(() => {
  if (isFashionTryOnWorkflow.value) {
    const parts: string[] = [];
    const cleanup = String(
      fieldValues.value["pipeline.garment_cleanup"] ?? "rmbg3",
    )
      .trim()
      .toLowerCase();
    if (cleanup === "rmbg3") {
      parts.push(t("comfy.fashionSummaryRmbg3"));
    } else if (cleanup === "crop_only") {
      parts.push(t("comfy.fashionSummaryCropOnly"));
    } else if (cleanup === "off") {
      parts.push(t("comfy.fashionSummaryCleanupOff"));
    }
    const precision = String(
      fieldValues.value["pipeline.precision_mode"] ?? "auto",
    )
      .trim()
      .toLowerCase();
    if (precision === "bf16") {
      parts.push(t("comfy.fashionSummaryPrecisionBf16"));
    } else if (precision === "int8") {
      parts.push(t("comfy.fashionSummaryPrecisionInt8"));
    } else {
      parts.push(t("comfy.fashionSummaryPrecisionAuto"));
    }
    if (fieldValues.value["pipeline.anchor_hero_shot"] !== false) {
      parts.push(t("comfy.fashionSummaryHeroAnchor"));
    }
    return parts.length > 0 ? parts.join(" · ") : t("comfy.advancedDefaultHint");
  }
  if (!isDigitalHumanWorkflow.value) {
    return t("comfy.advancedDefaultHint");
  }
  const parts: string[] = [];
  if (showTtsEngineStrip.value && selectedTtsEngine.value) {
    const rawName = selectedTtsEngine.value.name
      ? tb(selectedTtsEngine.value.name)
      : selectedTtsEngine.value.id;
    const shortName = rawName.split(/[（(]/)[0].trim() || rawName;
    if (selectedTtsEngine.value.sample_rate > 0) {
      parts.push(
        `${shortName} · ${t("comfy.ttsSampleRate", {
          khz: formatTtsSampleRateKhz(selectedTtsEngine.value.sample_rate),
        })}`,
      );
    } else {
      parts.push(shortName);
    }
  }
  if (
    selectedWorkflow.value?.pipeline?.video_backend === "longcat_avatar_native"
  ) {
    const qualityPreset = String(
      fieldValues.value["pipeline.quality_preset"] ?? "cinema_flagship",
    )
      .trim()
      .toLowerCase();
    if (qualityPreset === "cinema_flagship") {
      parts.push(t("comfy.qualityPresetCinema"));
    } else if (qualityPreset === "balanced_hd") {
      parts.push(t("comfy.qualityPresetBalanced"));
    } else if (qualityPreset === "longform_fast") {
      parts.push(t("comfy.qualityPresetLongform"));
    }
    const targetRes = String(
      fieldValues.value["pipeline.target_resolution"] ?? "1920x1080",
    )
      .trim()
      .toLowerCase();
    const resLabel =
      targetRes === "2560x1440" || targetRes === "1440x2560"
        ? "2K"
        : targetRes === "1920x1080" || targetRes === "1080x1920"
          ? "1080p"
          : targetRes === "1280x720" || targetRes === "720x1280"
            ? "720p"
            : "";
    const upscale = String(
      fieldValues.value["pipeline.upscale_mode"] ??
        selectedWorkflow.value?.pipeline?.upscale_mode ??
        "auto",
    )
      .trim()
      .toLowerCase();
    let srLabel = "";
    if (upscale === "seedvr2_7b_sharp") {
      srLabel = "SeedVR2 7B Sharp";
    } else if (upscale === "seedvr2_7b") {
      srLabel = "SeedVR2 7B";
    } else if (upscale === "flashvsr_plus") {
      srLabel = "FlashVSR+";
    } else if (upscale === "none") {
      srLabel = "720p";
    } else if (upscale === "auto" || !upscale) {
      if (resLabel === "720p") {
        srLabel = "720p";
      } else if (qualityPreset === "longform_fast") {
        srLabel = "FlashVSR+";
      } else if (qualityPreset === "balanced_hd") {
        srLabel = "SeedVR2 7B";
      } else {
        srLabel = "SeedVR2 7B Sharp";
      }
    }
    if (srLabel) {
      parts.push(srLabel);
    }
    if (resLabel && resLabel !== srLabel && upscale !== "none") {
      parts.push(resLabel);
    }
    const defaultSamplingMode = resolveColabOneLongCatNativeSamplingMode({
      "pipeline.quality_preset": qualityPreset,
      "pipeline.sampling_mode": "auto",
    });
    const effectiveSamplingMode = resolveColabOneLongCatNativeSamplingMode(
      fieldValues.value,
    );
    if (effectiveSamplingMode !== defaultSamplingMode) {
      if (effectiveSamplingMode === "non_distill_cfg") {
        const rawSteps = Number(
          fieldValues.value["pipeline.num_inference_steps"] ?? 50,
        );
        const steps =
          Number.isFinite(rawSteps) && rawSteps > 0 ? Math.round(rawSteps) : 50;
        parts.push(t("comfy.samplingModeShortCfg", { steps }));
      } else {
        parts.push(t("comfy.samplingModeShortLora"));
      }
    }
    return parts.length > 0 ? parts.join(" · ") : t("comfy.advancedDefaultHint");
  }
  const renderQuality = String(
    fieldValues.value["pipeline.render_quality"] ?? "",
  ).trim();
  if (renderQuality === "balanced_480p_ai2x") {
    parts.push("480p");
  } else if (renderQuality === "native_720p") {
    parts.push("720p");
  }
  const targetRes = String(
    fieldValues.value["pipeline.target_resolution"] ?? "",
  )
    .trim()
    .toLowerCase();
  const resLabel =
    targetRes === "2560x1440" || targetRes === "1440x2560"
      ? "2K"
      : targetRes === "1920x1080" || targetRes === "1080x1920"
        ? "1080p"
        : targetRes === "1280x720" || targetRes === "720x1280"
          ? "720p"
          : "";
  const upscale = String(
    fieldValues.value["pipeline.upscale_mode"] ??
      selectedWorkflow.value?.pipeline?.upscale_mode ??
      "",
  )
    .trim()
    .toLowerCase();
  if (upscale === "ai_2x") {
    parts.push("AI 2x");
    if (resLabel) {
      parts.push(resLabel);
    }
  } else if (upscale === "lanczos") {
    parts.push("Lanczos");
    if (resLabel) {
      parts.push(resLabel);
    }
  } else if (upscale === "none") {
    if (!renderQuality) {
      parts.push("480p");
    }
  } else if (resLabel) {
    parts.push(resLabel);
  }
  return parts.length > 0 ? parts.join(" · ") : t("comfy.advancedDefaultHint");
});

const runningWorkflowName = computed(() => {
  const runningId = comfyRunTask.value?.model_id;
  const matched = runningId
    ? workflows.value.find((w) => w.id === runningId)
    : undefined;
  const rawName = matched?.name || selectedWorkflow.value?.name || "";
  return rawName ? tb(rawName) : t("comfy.defaultWorkflowName");
});

function getStudioEntrySpecBadges(
  entry: ColabOneStudioWorkflowEntry,
): ColabOneWorkflowSpecBadge[] {
  return buildColabOneStudioEntrySpecBadges(entry);
}

function isDigitalHumanEngineVramShort(engineWf: WorkflowTemplate): boolean {
  const gpuVramMib = digitalHumanGpuContext.value.vramMib;
  return Boolean(
    engineWf.min_vram_mib > 0 &&
      gpuVramMib > 0 &&
      gpuVramMib < engineWf.min_vram_mib,
  );
}

function isDigitalHumanEngineRecommendedBadgeShown(
  engineWf: WorkflowTemplate,
): boolean {
  if (engineWf.id !== recommendedDigitalHumanWorkflowId.value) {
    return false;
  }
  const ctx = digitalHumanGpuContext.value;
  const liveVramMib =
    ctx.isLive && Number.isFinite(ctx.vramMib) && ctx.vramMib > 0
      ? ctx.vramMib
      : null;
  return liveVramMib == null || liveVramMib >= (engineWf.min_vram_mib ?? 0);
}

function formatDigitalHumanEngineTitle(engineWf: WorkflowTemplate): string {
  const backend = engineWf.pipeline?.video_backend;
  if (
    backend === "infinitetalk" ||
    engineWf.id === "digital-human-infinitetalk"
  ) {
    return t("comfy.videoEngineInfiniteTalkTitle");
  }
  if (
    backend === "longcat_avatar" ||
    backend === "longcat_avatar_native" ||
    engineWf.id === "digital-human-longcat"
  ) {
    return t("comfy.videoEngineLongCatTitle");
  }
  return tb(engineWf.name);
}

function formatDigitalHumanEngineSummary(engineWf: WorkflowTemplate): string {
  const backend = engineWf.pipeline?.video_backend;
  if (
    backend === "infinitetalk" ||
    engineWf.id === "digital-human-infinitetalk"
  ) {
    return t("comfy.videoEngineInfiniteTalkSummary");
  }
  if (
    backend === "longcat_avatar" ||
    backend === "longcat_avatar_native" ||
    engineWf.id === "digital-human-longcat"
  ) {
    return t("comfy.videoEngineLongCatSummary");
  }
  return tb(engineWf.description || engineWf.name);
}

function getDigitalHumanEngineSpecBadges(
  engineWf: WorkflowTemplate,
): ColabOneWorkflowSpecBadge[] {
  return buildColabOneDigitalHumanEngineSpecBadges(engineWf, {
    isVramShort: isDigitalHumanEngineVramShort(engineWf),
  });
}

function formatFieldNodeMeta(field: WorkflowField): string {
  if (field.node_id === "pipeline") {
    return "";
  }
  if (selectedWorkflow.value?.source === "builtin") {
    return "";
  }
  return `${t("comfy.nodePrefix", { id: field.node_id })} ${field.input_name}`;
}

function shouldRenderTtsStripAfter(field: WorkflowField): boolean {
  return showTtsEngineStrip.value && field.key === "pipeline.tts_engine";
}

function shouldRenderVoicePreviewAfter(field: WorkflowField): boolean {
  return (
    isTtsAudioSource.value &&
    !!selectedTtsEngine.value &&
    field.key === "pipeline.voice_preset"
  );
}

function voiceRefTextRequiredMessage(engineId: string): string {
  if (engineId === "fish_drama3") {
    return tb(
      "Fish Audio Drama 3 克隆参考音色时必须同时填写「参考音色对应文字」",
    );
  }
  if (engineId === "ming_3_tts") {
    return tb("Ming-3.0-TTS 克隆参考音色时必须同时填写「参考音色对应文字」");
  }
  return tb("Breeze TTS 2 克隆参考音色时必须同时填写「参考音色对应文字」");
}

function cloneOnlyVoiceRefMessage(
  engine: ComfyTtsEngineSpec | undefined,
): string {
  const engineId =
    engine?.id ||
    String(fieldValues.value["pipeline.tts_engine"] ?? "").trim() ||
    selectedWorkflow.value?.pipeline?.default_tts_engine ||
    "";
  if (engineId === "indextts2") {
    return t("comfy.indextts2RefRequiredHint");
  }
  const displayName =
    (engine?.name || "").split(/[（(]/)[0].trim() || engine?.name || engineId;
  return tb(
    `${displayName} 在自定义音色模式下需要上传音色参考音频才能进行语音合成`,
  );
}

function isFieldForceRequired(field: WorkflowField): boolean {
  if (field.key === "pipeline.voice_ref_audio") {
    return voiceRefRequired.value;
  }
  if (field.key === "pipeline.voice_ref_text") {
    return voiceRefTextRequired.value;
  }
  return false;
}

function fieldRequiredHint(field: WorkflowField): string {
  if (field.key === "pipeline.voice_ref_audio" && voiceRefRequired.value) {
    return cloneOnlyVoiceRefMessage(selectedTtsEngine.value);
  }
  if (field.key === "pipeline.voice_ref_text" && voiceRefTextRequired.value) {
    const engineId =
      selectedTtsEngine.value?.id ||
      String(fieldValues.value["pipeline.tts_engine"] ?? "").trim() ||
      selectedWorkflow.value?.pipeline?.default_tts_engine ||
      "";
    return voiceRefTextRequiredMessage(engineId);
  }
  return "";
}

function isWideAdvancedField(field: WorkflowField): boolean {
  return (
    field.field_type === "textarea" ||
    field.field_type === "image" ||
    field.field_type === "audio" ||
    field.field_type === "boolean" ||
    field.key === "pipeline.tts_engine" ||
    field.key === "pipeline.voice_preset" ||
    field.key === "pipeline.render_quality" ||
    field.key === "pipeline.acceleration_profile" ||
    field.key === "pipeline.upscale_mode" ||
    field.key === "pipeline.quality_preset" ||
    field.key === "pipeline.framing_style" ||
    field.key === "pipeline.sampling_mode" ||
    field.key === "pipeline.vocal_separation" ||
    field.key === "pipeline.garment_cleanup" ||
    field.key === "pipeline.styling_match" ||
    field.key === "pipeline.color_fidelity" ||
    field.key === "pipeline.tryon_engine" ||
    field.key === "pipeline.hand_proportion_guard" ||
    field.key === "pipeline.hand_refiner_engine" ||
    field.key === "pipeline.precision_mode"
  );
}

function formatDraftErrorDetail(err: unknown): string {
  const raw =
    err instanceof Error
      ? err.message
      : typeof err === "string"
        ? err
        : String(err ?? "");
  const cleaned = raw
    .replace(/^(?:Error:\s*)+/i, "")
    .replace(/^not found:\s*/i, "")
    .trim();
  return cleaned ? tb(cleaned) : tb(raw);
}

// Voice audition preview state & remote synthesis flow
interface VoicePreviewCacheEntry {
  url: string;
  meta: ColabOneVoicePreviewMeta;
}

const VOICE_PREVIEW_CACHE_MAX_ENTRIES = 64;
const voicePreviewCache = new Map<string, VoicePreviewCacheEntry>();
const detachedVoicePreviewTaskIds = new Set<string>();
const detachedVoicePreviewVersion = ref(0);
const readyVoicePresetMap = ref<Record<string, string>>({});
const readyVoicePresetIds = computed(() =>
  Object.keys(readyVoicePresetMap.value),
);
const voicePreviewPrefetchStarting = ref(false);
const voicePreviewPrefetchLocalCancelled = ref(false);
const voicePreviewText = ref("");
const voicePreviewTextCustomEdited = ref(false);
const voicePreviewLookingUp = ref(false);
const voicePreviewFetchingAsset = ref(false);
const VOICE_PREVIEW_TASK_MISSING_GRACE_MS = 15_000;
const activeVoicePreviewTaskId = ref("");
const activeVoicePreviewId = ref("");
const activeVoicePreviewContextKey = ref("");
const activeVoicePreviewPresetId = ref("");
const activeVoicePreviewScopeKey = ref("");
const activeVoicePreviewAllowPresetReady = ref(true);
let activeVoicePreviewTaskObserved = false;
let activeVoicePreviewTaskStartedAt = 0;
const loadedVoicePreviewSignature = ref("");
const activeVoicePreviewEngineName = ref("");
const activeVoicePreviewVoiceLabel = ref("");
const activeVoicePreviewSampleRate = ref<number | undefined>(undefined);
const activeVoicePreviewRuntimeId = ref<string | undefined>(undefined);
const voicePreviewStatus = ref("");
const voicePreviewError = ref("");
const voicePreviewAudioUrl = ref("");
const voicePreviewMeta = ref<ColabOneVoicePreviewMeta | null>(null);
const voicePreviewPlayToken = ref(0);
let voicePreviewReqGen = 0;
let voicePreviewEphemeralSeq = 0;
let voicePreviewLookupGen = 0;
let voicePrefetchGen = 0;
let pendingAutoPlayVoicePresetId = "";
const activePrefetchJobId = ref("");
const activePrefetchJobScopeKey = ref("");
const prefetchPendingPreviewIds = new Set<string>();
const prefetchPullQueue: Array<{
  presetId: string;
  previewId: string;
  scopeKey: string;
  engineName: string;
  voiceLabel: string;
  sampleRate?: number;
}> = [];
let prefetchPullDraining = false;

const selectedVoicePresetId = computed(
  () =>
    String(fieldValues.value["pipeline.voice_preset"] ?? "shen_zhiyi").trim() ||
    "shen_zhiyi",
);
const selectedVoicePreset = computed(() =>
  resolveColabOneSelectedVoicePreset(
    selectedVoicePresetId.value,
    selectedTtsEngine.value,
  ),
);
const voicePreviewDefaultText = computed(() =>
  resolveColabOneVoicePreviewDefaultText(selectedVoicePreset.value),
);

const hasUploadedVoicePreviewRefAudio = computed(() => {
  const wf = selectedWorkflow.value;
  const hasVoiceRef = Boolean(
    uploadedInputIds.value["pipeline.voice_ref_audio"] ||
      pendingUploads.value["pipeline.voice_ref_audio"] ||
      draftMediaMeta.value["pipeline.voice_ref_audio"],
  );
  const emoField = wf?.fields.find(
    (f) => f.key === "pipeline.emotion_ref_audio",
  );
  const emoVisible = Boolean(
    emoField && isWorkflowFieldVisible(emoField, fieldValues.value),
  );
  const hasEmoRef =
    emoVisible &&
    Boolean(
      uploadedInputIds.value["pipeline.emotion_ref_audio"] ||
        pendingUploads.value["pipeline.emotion_ref_audio"] ||
        draftMediaMeta.value["pipeline.emotion_ref_audio"],
    );
  return hasVoiceRef || hasEmoRef;
});

const currentVoicePrefetchScopeKey = computed(() => {
  const wf = selectedWorkflow.value;
  const engine = selectedTtsEngine.value;
  if (!wf || !engine || !isTtsAudioSource.value) return "";
  const voicePromptVisible = engine.supports_voice_design !== false;
  const emotionPromptVisible = engine.id !== "moss_tts_v1_5";
  return JSON.stringify([
    wf.id,
    engine.id,
    voicePreviewTextCustomEdited.value ? voicePreviewText.value.trim() : "",
    voicePromptVisible
      ? String(fieldValues.value["pipeline.voice_prompt"] ?? "").trim()
      : "",
    emotionPromptVisible
      ? String(fieldValues.value["pipeline.emotion_prompt"] ?? "").trim()
      : "",
    hasUploadedVoicePreviewRefAudio.value ? "ref" : "",
  ]);
});

const activeVoicePrefetchGroupIds = computed(() => {
  if (hasUploadedVoicePreviewRefAudio.value) return [];
  const wf = selectedWorkflow.value;
  const engine = selectedTtsEngine.value;
  if (!wf || !engine || !isTtsAudioSource.value) return [];
  const voiceField = wf.fields.find((f) => f.key === "pipeline.voice_preset");
  return resolveColabOneVoicePresetPrefetchGroupIds(
    selectedVoicePresetId.value,
    voiceField,
    engine,
  );
});

const voicePreviewPrefetchTotal = computed(
  () => activeVoicePrefetchGroupIds.value.length,
);

const voicePreviewPrefetchDone = computed(() => {
  const ready = readyVoicePresetMap.value;
  let count = 0;
  for (const pid of activeVoicePrefetchGroupIds.value) {
    if (ready[pid]) count += 1;
  }
  return count;
});

const voicePreviewPrefetchActive = computed(() => {
  if (
    voicePreviewPrefetchLocalCancelled.value ||
    hasUploadedVoicePreviewRefAudio.value
  ) {
    return false;
  }
  const engine = selectedTtsEngine.value;
  const scopeKey = currentVoicePrefetchScopeKey.value;
  if (!engine || !isTtsAudioSource.value || !scopeKey) return false;
  if (voicePreviewPrefetchStarting.value) return true;
  const remotePf = props.state.runtime.comfyui?.tts_preview_prefetch;
  if (!remotePf?.active || remotePf.engine_id !== engine.id) return false;
  if (activePrefetchJobScopeKey.value && activePrefetchJobScopeKey.value !== scopeKey) {
    return false;
  }
  if (
    activePrefetchJobId.value &&
    remotePf.job_id &&
    remotePf.job_id !== activePrefetchJobId.value
  ) {
    return false;
  }
  return true;
});

const voicePreviewCanOfflinePlay = computed(() => {
  if (hasUploadedVoicePreviewRefAudio.value) return false;
  const presetId = selectedVoicePresetId.value;
  if (!presetId) return false;
  return Boolean(readyVoicePresetMap.value[presetId]);
});
const activeVoicePreviewTask = computed(() => {
  void detachedVoicePreviewVersion.value;
  const tasks = props.state.runtime.tasks || [];
  if (activeVoicePreviewTaskId.value) {
    return tasks.find((task) => task.id === activeVoicePreviewTaskId.value);
  }
  return tasks.find(
    (task) =>
      task.kind === "comfyui_tts_preview" &&
      task.state === "running" &&
      !detachedVoicePreviewTaskIds.has(task.id),
  );
});
const hasBlockingNonPreviewTask = computed(() =>
  Boolean(
    activeTask.value && activeTask.value.id !== activeVoicePreviewTaskId.value,
  ),
);
const voicePreviewBusy = computed(
  () =>
    voicePreviewLookingUp.value ||
    voicePreviewSubmitting.value ||
    voicePreviewFetchingAsset.value ||
    Boolean(activeVoicePreviewTaskId.value) ||
    activeVoicePreviewTask.value?.state === "running",
);
const engineActionBlocked = computed(
  () =>
    busy.value ||
    isSubmittingAnyRun.value ||
    voicePreviewLookingUp.value ||
    voicePreviewSubmitting.value ||
    Boolean(activeVoicePreviewTaskId.value) ||
    voicePreviewFetchingAsset.value ||
    !!props.state.operation ||
    !!activeTask.value ||
    queuedWorkflowTasks.value.length > 0,
);
const workflowQueueView = computed(() =>
  resolveColabOneWorkflowQueueView({
    state: props.state,
    isShareMode: isShareMode.value,
    shareBusyOther: Boolean(props.shareBusyOther),
    comfyStarting: comfyStarting.value,
    submittingRun: isSubmittingAnyRun.value,
    hasUploadingField: hasUploadingField.value,
    localBusy:
      busy.value ||
      voicePreviewLookingUp.value ||
      voicePreviewSubmitting.value ||
      Boolean(activeVoicePreviewTaskId.value) ||
      voicePreviewFetchingAsset.value,
    hasLocalOperation: Boolean(props.state.operation),
  }),
);
const workflowQueueSupported = computed(
  () => workflowQueueView.value.supported,
);
const workflowQueueLimit = computed(() => workflowQueueView.value.limit);
const workflowQueuePendingCount = computed(
  () => workflowQueueView.value.globalPendingCount,
);
const drawerRunQueueBadgeCount = computed(() =>
  isShareMode.value
    ? queuedWorkflowTasks.value.length
    : workflowQueuePendingCount.value,
);
const willEnqueueOnSubmit = computed(
  () =>
    !isFashionExternalApiMode.value &&
    workflowQueueView.value.willEnqueueOnSubmit,
);
const canSubmitWorkflowRun = computed(() => {
  if (pose3dBatchConverting.value || sharePaused.value) {
    return false;
  }
  if (isFashionExternalApiMode.value) {
    return (
      shareAllowExternalApi.value &&
      !isSubmittingAnyRun.value &&
      !hasUploadingField.value
    );
  }
  if (isShareMode.value && (!shareAllowGpuUse.value || shareCuExhausted.value)) {
    return false;
  }
  return workflowQueueView.value.canSubmit;
});
const guestFirstQueuedAheadCount = computed(() => {
  const first = queuedWorkflowTasks.value[0];
  if (!first) return 0;
  return resolveColabOneQueueAheadCount(
    first,
    0,
    Boolean(comfyRunTask.value) ||
      workflowQueueView.value.hasOtherRunningWorkflow,
  );
});
const displayedVoicePreviewStatus = computed(
  () =>
    voicePreviewStatus.value ||
    activeVoicePreviewTask.value?.message ||
    "",
);
const voicePreviewRemoteReady = computed(() => gpuReady.value);

function voicePreviewMediaMarker(fieldKey: string): string {
  const uploadedId = uploadedInputIds.value[fieldKey];
  if (typeof uploadedId === "string" && uploadedId.trim()) {
    return `id:${uploadedId.trim()}`;
  }
  const pending = pendingUploads.value[fieldKey];
  if (pending) {
    return `pending:${pending.filename}:${pending.data.length}:${pending.data.slice(0, 24)}:${pending.data.slice(-24)}`;
  }
  const draft = draftMediaMeta.value[fieldKey];
  if (draft) {
    return `draft:${draft.filename}:${draft.size}`;
  }
  return "";
}

function computeVoicePreviewSignature(params: {
  workflowId: string;
  engineId: string;
  voicePresetId: string;
  previewText: string;
  voicePrompt: string;
  emotionPrompt: string;
  refText: string;
  refAudioMarker: string;
  emotionRefMarker: string;
}): string {
  return JSON.stringify([
    params.engineId,
    params.voicePresetId,
    params.previewText,
    params.voicePrompt,
    params.emotionPrompt,
    params.refAudioMarker ? params.refText : "",
    params.refAudioMarker,
    params.emotionRefMarker,
  ]);
}

const currentVoicePreviewSignature = computed(() => {
  const wf = selectedWorkflow.value;
  const engine = selectedTtsEngine.value;
  const effectivePreviewText =
    voicePreviewText.value.trim() || voicePreviewDefaultText.value;
  const emotionRefField = wf?.fields.find(
    (f) => f.key === "pipeline.emotion_ref_audio",
  );
  const emotionRefVisible = Boolean(
    emotionRefField &&
      isWorkflowFieldVisible(emotionRefField, fieldValues.value),
  );
  const voicePromptVisible = Boolean(
    engine && engine.supports_voice_design !== false,
  );
  const emotionPromptVisible = Boolean(engine && engine.id !== "moss_tts_v1_5");
  return computeVoicePreviewSignature({
    workflowId: wf?.id || "",
    engineId: engine?.id || "",
    voicePresetId: selectedVoicePresetId.value,
    previewText: effectivePreviewText,
    voicePrompt: voicePromptVisible
      ? String(fieldValues.value["pipeline.voice_prompt"] ?? "").trim()
      : "",
    emotionPrompt: emotionPromptVisible
      ? String(fieldValues.value["pipeline.emotion_prompt"] ?? "").trim()
      : "",
    refText: String(fieldValues.value["pipeline.voice_ref_text"] ?? "").trim(),
    refAudioMarker: voicePreviewMediaMarker("pipeline.voice_ref_audio"),
    emotionRefMarker: emotionRefVisible
      ? voicePreviewMediaMarker("pipeline.emotion_ref_audio")
      : "",
  });
});

function clearActiveVoicePreviewDisplay() {
  voicePreviewError.value = "";
  voicePreviewAudioUrl.value = "";
  voicePreviewMeta.value = null;
  loadedVoicePreviewSignature.value = "";
}

function resetVoicePreviewTaskTracking() {
  ++voicePreviewReqGen;
  voicePreviewLookingUp.value = false;
  voicePreviewSubmitting.value = false;
  voicePreviewFetchingAsset.value = false;
  activeVoicePreviewTaskId.value = "";
  activeVoicePreviewId.value = "";
  activeVoicePreviewContextKey.value = "";
  activeVoicePreviewPresetId.value = "";
  activeVoicePreviewScopeKey.value = "";
  activeVoicePreviewAllowPresetReady.value = true;
  activeVoicePreviewTaskObserved = false;
  activeVoicePreviewTaskStartedAt = 0;
  activeVoicePreviewRuntimeId.value = undefined;
  voicePreviewStatus.value = "";
}

function detachActiveVoicePreviewRequest() {
  if (activeVoicePreviewTaskId.value) {
    detachedVoicePreviewTaskIds.add(activeVoicePreviewTaskId.value);
    detachedVoicePreviewVersion.value += 1;
  }
  resetVoicePreviewTaskTracking();
  clearActiveVoicePreviewDisplay();
}

function evictVoicePreviewCache(protectedUrl?: string) {
  if (voicePreviewCache.size <= VOICE_PREVIEW_CACHE_MAX_ENTRIES) {
    return;
  }
  const urlsToRevoke: string[] = [];
  for (const [key, entry] of Array.from(voicePreviewCache.entries())) {
    if (voicePreviewCache.size <= VOICE_PREVIEW_CACHE_MAX_ENTRIES) {
      break;
    }
    if (
      entry.url === voicePreviewAudioUrl.value ||
      (protectedUrl && entry.url === protectedUrl)
    ) {
      continue;
    }
    voicePreviewCache.delete(key);
    if (entry.url) {
      urlsToRevoke.push(entry.url);
    }
  }
  revokeBlobUrlsDeferred(urlsToRevoke);
}

function revokeAllVoicePreviewUrls(defer = false) {
  const urls: string[] = [];
  for (const entry of voicePreviewCache.values()) {
    if (entry.url) urls.push(entry.url);
  }
  voicePreviewCache.clear();
  prefetchPullQueue.length = 0;
  prefetchPendingPreviewIds.clear();
  voicePreviewAudioUrl.value = "";
  voicePreviewMeta.value = null;
  loadedVoicePreviewSignature.value = "";
  if (defer) {
    revokeBlobUrlsDeferred(urls);
  } else {
    urls.forEach((url) => URL.revokeObjectURL(url));
  }
}

function reconcileVoicePresetForEngine(
  engine: ComfyTtsEngineSpec | undefined,
): boolean {
  const wf = selectedWorkflow.value;
  if (!wf || wf.pipeline?.kind !== "digital_human") return false;
  const voiceField = wf.fields.find((f) => f.key === "pipeline.voice_preset");
  if (!voiceField) return false;
  const currentPreset = String(
    fieldValues.value["pipeline.voice_preset"] ?? "",
  ).trim();
  if (!currentPreset || currentPreset === "custom") return false;
  if (!engine?.voice_presets?.length) return false;
  if (
    isColabOneVoicePresetSupportedByEngine(currentPreset, voiceField, engine)
  ) {
    return false;
  }
  const fallback = resolveColabOneFallbackVoicePreset(voiceField, engine);
  fieldValues.value["pipeline.voice_preset"] = fallback;
  const fallbackPreset = resolveColabOneSelectedVoicePreset(fallback, engine);
  if (!voicePreviewTextCustomEdited.value || !voicePreviewText.value.trim()) {
    voicePreviewText.value =
      resolveColabOneVoicePreviewDefaultText(fallbackPreset);
    voicePreviewTextCustomEdited.value = false;
  }
  detachActiveVoicePreviewRequest();
  return true;
}

function onVoicePreviewTextUpdate(next: string) {
  voicePreviewText.value = next;
  voicePreviewTextCustomEdited.value =
    next.trim().length > 0 &&
    next.trim() !== voicePreviewDefaultText.value.trim();
  clearActiveVoicePreviewDisplay();
}

function onVoicePreviewReset() {
  voicePreviewText.value = voicePreviewDefaultText.value;
  voicePreviewTextCustomEdited.value = false;
  clearActiveVoicePreviewDisplay();
}

async function applyVoicePreviewAudio(
  previewId: string,
  base64Data: string,
  reqGen: number,
  targetRuntimeId: string | undefined,
  contextKey: string,
  info: {
    mime?: string;
    sha256?: string;
    sampleRate?: number;
    durationSeconds?: number;
    cached: boolean;
    localCached?: boolean;
    engineName: string;
    voiceLabel: string;
  },
): Promise<boolean> {
  const existing = previewId ? voicePreviewCache.get(previewId) : undefined;
  let url = existing?.url || "";
  const nextMeta: ColabOneVoicePreviewMeta = {
    sampleRate: info.sampleRate ?? existing?.meta.sampleRate,
    durationSeconds: info.durationSeconds ?? existing?.meta.durationSeconds,
    cached: info.cached,
    localCached: info.localCached ?? existing?.meta.localCached,
    engineName: info.engineName || existing?.meta.engineName,
    voiceLabel: info.voiceLabel || existing?.meta.voiceLabel,
  };
  let prevReplacedUrl = "";
  if (existing && previewId) {
    voicePreviewCache.delete(previewId);
    voicePreviewCache.set(previewId, { url: existing.url, meta: nextMeta });
  } else {
    url = await verifyAndDecodeColabOneBase64AudioUrl(
      base64Data,
      info.mime || "audio/wav",
      info.sha256,
    );
    if (
      disposed ||
      reqGen !== voicePreviewReqGen ||
      (targetRuntimeId !== undefined &&
        props.state.runtime.id !== targetRuntimeId)
    ) {
      URL.revokeObjectURL(url);
      return false;
    }
    const cacheKey = previewId || `ephemeral:${++voicePreviewEphemeralSeq}`;
    const prevCached = voicePreviewCache.get(cacheKey);
    if (prevCached && prevCached.url && prevCached.url !== url) {
      prevReplacedUrl = prevCached.url;
    }
    voicePreviewCache.delete(cacheKey);
    voicePreviewCache.set(cacheKey, { url, meta: nextMeta });
    evictVoicePreviewCache(url);
  }
  voicePreviewError.value = "";
  voicePreviewAudioUrl.value = url;
  voicePreviewMeta.value = nextMeta;
  loadedVoicePreviewSignature.value = contextKey;
  if (prevReplacedUrl) {
    revokeBlobUrlsDeferred([prevReplacedUrl]);
  }
  return true;
}

function markVoicePresetReadyInCurrentScope(
  presetId: string,
  previewId: string,
  expectedScopeKey?: string,
) {
  const pid = String(presetId || "").trim();
  const prevId = String(previewId || "").trim();
  if (!pid || pid === "custom" || !prevId) return;
  if (expectedScopeKey && currentVoicePrefetchScopeKey.value !== expectedScopeKey) {
    return;
  }
  if (readyVoicePresetMap.value[pid] === prevId) return;
  readyVoicePresetMap.value = {
    ...readyVoicePresetMap.value,
    [pid]: prevId,
  };
}

function buildVoicePreviewPromptsForEngine(engine: ComfyTtsEngineSpec) {
  const voicePromptVisible = engine.supports_voice_design !== false;
  const emotionPromptVisible = engine.id !== "moss_tts_v1_5";
  return {
    voicePrompt: voicePromptVisible
      ? String(fieldValues.value["pipeline.voice_prompt"] ?? "").trim()
      : "",
    emotionPrompt: emotionPromptVisible
      ? String(fieldValues.value["pipeline.emotion_prompt"] ?? "").trim()
      : "",
  };
}

async function refreshLocalReadyVoicePresets() {
  const wf = selectedWorkflow.value;
  const engine = selectedTtsEngine.value;
  const scopeKey = currentVoicePrefetchScopeKey.value;
  if (
    !wf ||
    !engine ||
    !isTtsAudioSource.value ||
    hasUploadedVoicePreviewRefAudio.value ||
    !scopeKey
  ) {
    readyVoicePresetMap.value = {};
    return;
  }
  const presets = (engine.voice_presets || []).filter(
    (p) => p?.id && p.id !== "custom",
  );
  if (!presets.length) {
    readyVoicePresetMap.value = {};
    return;
  }
  const { voicePrompt, emotionPrompt } =
    buildVoicePreviewPromptsForEngine(engine);
  const customText = voicePreviewTextCustomEdited.value
    ? voicePreviewText.value.trim()
    : "";
  const items = presets.map((p) => ({
    voice_preset: p.id,
    preview_text: customText,
    voice_prompt: voicePrompt,
    emotion_prompt: emotionPrompt,
  }));
  if (engine.supports_voice_design !== false && voicePrompt) {
    items.push({
      voice_preset: "custom",
      preview_text: customText,
      voice_prompt: voicePrompt,
      emotion_prompt: emotionPrompt,
    });
  }
  const gen = ++voicePreviewLookupGen;
  try {
    const res = (await colabOneCommand("comfyui.tts.preview.cache.lookup", {
      engine_id: engine.id,
      items,
    })) as {
      items?: Array<{
        voice_preset?: string;
        preview_id?: string;
        cached?: boolean;
      }>;
    } | null;
    if (
      disposed ||
      gen !== voicePreviewLookupGen ||
      currentVoicePrefetchScopeKey.value !== scopeKey
    ) {
      return;
    }
    const nextMap: Record<string, string> = {};
    for (const entry of res?.items || []) {
      const vp = String(entry?.voice_preset || "").trim();
      const pid = String(entry?.preview_id || "").trim();
      if (vp && pid && entry?.cached) {
        nextMap[vp] = pid;
      }
    }
    // Preserve remote-ready entries ONLY when they belong to the active prefetch job for this exact scope.
    const remotePf = props.state.runtime.comfyui?.tts_preview_prefetch;
    const remoteMatchesScope =
      Boolean(remotePf && remotePf.engine_id === engine.id) &&
      activePrefetchJobScopeKey.value === scopeKey &&
      (!activePrefetchJobId.value ||
        !remotePf?.job_id ||
        remotePf.job_id === activePrefetchJobId.value);
    if (remoteMatchesScope && remotePf) {
      for (const item of remotePf.ready_items || []) {
        const vp = String(item?.voice_preset || "").trim();
        const pid = String(item?.preview_id || "").trim();
        if (vp && pid && !nextMap[vp]) {
          nextMap[vp] = pid;
        }
      }
    }
    readyVoicePresetMap.value = nextMap;
  } catch {
    // Offline/unsupported lookup is non-fatal.
  }
}

async function drainPrefetchPullQueue() {
  if (prefetchPullDraining) return;
  prefetchPullDraining = true;
  try {
    while (prefetchPullQueue.length > 0 && !disposed) {
      const next = prefetchPullQueue.shift();
      if (!next) continue;
      const pullGen = voicePrefetchGen;
      try {
        if (
          voicePreviewPrefetchLocalCancelled.value ||
          next.scopeKey !== currentVoicePrefetchScopeKey.value
        ) {
          continue;
        }
        if (voicePreviewCache.has(next.previewId)) {
          continue;
        }
        if (!gpuReady.value) {
          prefetchPullQueue.length = 0;
          prefetchPendingPreviewIds.clear();
          break;
        }
        const asset = (await colabOneCommand("comfyui.tts.preview.asset", {
          preview_id: next.previewId,
        })) as Partial<ColabOneTtsPreviewResult> | null;
        if (
          disposed ||
          pullGen !== voicePrefetchGen ||
          voicePreviewPrefetchLocalCancelled.value ||
          next.scopeKey !== currentVoicePrefetchScopeKey.value ||
          !asset ||
          typeof asset.data !== "string" ||
          !asset.data.trim()
        ) {
          continue;
        }
        if (voicePreviewCache.has(next.previewId)) {
          continue;
        }
        const url = await verifyAndDecodeColabOneBase64AudioUrl(
          asset.data,
          asset.mime || "audio/wav",
          asset.sha256,
        );
        if (
          disposed ||
          pullGen !== voicePrefetchGen ||
          voicePreviewPrefetchLocalCancelled.value ||
          next.scopeKey !== currentVoicePrefetchScopeKey.value ||
          voicePreviewCache.has(next.previewId)
        ) {
          URL.revokeObjectURL(url);
          continue;
        }
        voicePreviewCache.set(next.previewId, {
          url,
          meta: {
            sampleRate: asset.sample_rate ?? next.sampleRate,
            durationSeconds: asset.duration_seconds,
            cached: true,
            localCached: true,
            engineName: next.engineName,
            voiceLabel: next.voiceLabel,
          },
        });
        evictVoicePreviewCache(url);
      } catch {
        // Non-fatal; asset can still be fetched on demand when clicked.
      } finally {
        if (pullGen === voicePrefetchGen) {
          prefetchPendingPreviewIds.delete(next.previewId);
        }
      }
    }
  } finally {
    prefetchPullDraining = false;
  }
}

function enqueuePrefetchAssetPull(
  presetId: string,
  previewId: string,
  scopeKey: string,
) {
  if (
    !previewId ||
    voicePreviewCache.has(previewId) ||
    prefetchPendingPreviewIds.has(previewId)
  ) {
    return;
  }
  const engine = selectedTtsEngine.value;
  const wf = selectedWorkflow.value;
  if (!engine || !wf) return;
  const preset = resolveColabOneSelectedVoicePreset(presetId, engine);
  const voiceField = wf.fields.find((f) => f.key === "pipeline.voice_preset");
  const voiceLabel =
    preset?.name || voiceField?.option_labels?.[presetId] || presetId;
  prefetchPendingPreviewIds.add(previewId);
  prefetchPullQueue.push({
    presetId,
    previewId,
    scopeKey,
    engineName: engine.name || engine.id,
    voiceLabel,
    sampleRate: engine.sample_rate,
  });
  void drainPrefetchPullQueue();
}

function cancelVoicePreviewPrefetch() {
  ++voicePrefetchGen;
  voicePreviewPrefetchLocalCancelled.value = true;
  voicePreviewPrefetchStarting.value = false;
  activePrefetchJobId.value = "";
  activePrefetchJobScopeKey.value = "";
  prefetchPullQueue.length = 0;
  prefetchPendingPreviewIds.clear();
  if (!gpuReady.value || isShareMode.value) return;
  void colabOneCommand("comfyui.tts.preview.prefetch.cancel", {}).catch(
    () => {},
  );
}

async function kickoffSiblingVoicePrefetch(activePresetId: string) {
  if (
    disposed ||
    isShareMode.value ||
    !gpuReady.value ||
    !paramDrawerOpen.value ||
    hasUploadedVoicePreviewRefAudio.value ||
    props.state.operation ||
    hasBlockingNonPreviewTask.value
  ) {
    return;
  }
  const wf = selectedWorkflow.value;
  const engine = selectedTtsEngine.value;
  const scopeKey = currentVoicePrefetchScopeKey.value;
  if (!wf || !engine || !isTtsAudioSource.value || !scopeKey) return;
  if (!activePresetId || activePresetId === "custom") return;

  const voiceField = wf.fields.find((f) => f.key === "pipeline.voice_preset");
  const siblingIds = resolveColabOneSiblingVoicePresetsForPrefetch(
    activePresetId,
    voiceField,
    engine,
  );
  const missingIds = siblingIds.filter((id) => !readyVoicePresetMap.value[id]);
  if (missingIds.length === 0) return;

  const { voicePrompt, emotionPrompt } =
    buildVoicePreviewPromptsForEngine(engine);
  const customText = voicePreviewTextCustomEdited.value
    ? voicePreviewText.value.trim()
    : "";
  const items = missingIds.map((id) => ({
    voice_preset: id,
    preview_text: customText,
    voice_prompt: voicePrompt,
    emotion_prompt: emotionPrompt,
  }));

  const pfGen = ++voicePrefetchGen;
  voicePreviewPrefetchLocalCancelled.value = false;
  voicePreviewPrefetchStarting.value = true;
  activePrefetchJobScopeKey.value = scopeKey;
  activePrefetchJobId.value = "";
  try {
    const res = (await colabOneCommand("comfyui.tts.preview.prefetch", {
      engine_id: engine.id,
      items,
    })) as {
      active?: boolean;
      job_id?: string;
      ready_items?: Array<{ voice_preset?: string; preview_id?: string }>;
    } | null;
    if (
      disposed ||
      pfGen !== voicePrefetchGen ||
      voicePreviewPrefetchLocalCancelled.value ||
      currentVoicePrefetchScopeKey.value !== scopeKey
    ) {
      return;
    }
    const returnedJobId =
      typeof res?.job_id === "string" ? res.job_id.trim() : "";
    if (returnedJobId) {
      activePrefetchJobId.value = returnedJobId;
      activePrefetchJobScopeKey.value = scopeKey;
    }
    for (const item of res?.ready_items || []) {
      const vp = String(item?.voice_preset || "").trim();
      const pid = String(item?.preview_id || "").trim();
      if (vp && pid) {
        markVoicePresetReadyInCurrentScope(vp, pid, scopeKey);
        enqueuePrefetchAssetPull(vp, pid, scopeKey);
      }
    }
    if (res?.active) {
      emit("sync");
    }
  } catch {
    // Background prefetch failures never disrupt foreground playback.
  } finally {
    if (pfGen === voicePrefetchGen) {
      voicePreviewPrefetchStarting.value = false;
    }
  }
}

async function tryPlayLocalOrCachedVoicePreview(
  presetId: string,
  opts: { autoPlay: boolean; triggerPrefetch: boolean; reqGen?: number },
): Promise<"played" | "miss" | "handled_or_superseded"> {
  if (hasUploadedVoicePreviewRefAudio.value || !presetId) {
    return "miss";
  }
  const wf = selectedWorkflow.value;
  const engine = selectedTtsEngine.value;
  if (!wf || !engine) return "miss";
  const scopeKey = currentVoicePrefetchScopeKey.value;
  const knownPreviewId = readyVoicePresetMap.value[presetId] || "";
  const engineName = engine.name || engine.id;
  const voiceField = wf.fields.find((f) => f.key === "pipeline.voice_preset");
  const preset = resolveColabOneSelectedVoicePreset(presetId, engine);
  const voiceLabel =
    preset?.name || voiceField?.option_labels?.[presetId] || presetId;
  const previewText =
    (voicePreviewTextCustomEdited.value && voicePreviewText.value.trim()) ||
    resolveColabOneVoicePreviewDefaultText(preset);
  const { voicePrompt, emotionPrompt } =
    buildVoicePreviewPromptsForEngine(engine);
  const contextKey = computeVoicePreviewSignature({
    workflowId: wf.id,
    engineId: engine.id,
    voicePresetId: presetId,
    previewText,
    voicePrompt,
    emotionPrompt,
    refText: String(fieldValues.value["pipeline.voice_ref_text"] ?? "").trim(),
    refAudioMarker: "",
    emotionRefMarker: "",
  });

  // L1: instant in-memory Blob URL cache (0 ms).
  if (knownPreviewId) {
    const existing = voicePreviewCache.get(knownPreviewId);
    if (existing) {
      voicePreviewCache.delete(knownPreviewId);
      voicePreviewCache.set(knownPreviewId, existing);
      voicePreviewError.value = "";
      voicePreviewAudioUrl.value = existing.url;
      voicePreviewMeta.value = {
        ...existing.meta,
        cached: true,
        engineName,
        voiceLabel,
      };
      loadedVoicePreviewSignature.value = contextKey;
      if (opts.autoPlay) {
        markVoicePreviewReadyAndPlay();
      }
      if (opts.triggerPrefetch) {
        void kickoffSiblingVoicePrefetch(presetId);
      }
      return "played";
    }
  }

  // L2: local desktop persistent disk cache (~1-2 ms, works offline!).
  const reqGen = opts.reqGen ?? ++voicePreviewReqGen;
  try {
    const localRes = (await colabOneCommand("comfyui.tts.preview.cache.read", {
      preview_id: knownPreviewId,
      engine_id: engine.id,
      voice_preset: presetId,
      preview_text: voicePreviewTextCustomEdited.value ? previewText : "",
      voice_prompt: voicePrompt,
      emotion_prompt: emotionPrompt,
    })) as Partial<ColabOneTtsPreviewResult> | null;
    if (
      disposed ||
      reqGen !== voicePreviewReqGen ||
      currentVoicePrefetchScopeKey.value !== scopeKey
    ) {
      return "handled_or_superseded";
    }
    if (
      localRes?.cached &&
      typeof localRes.data === "string" &&
      localRes.data.trim()
    ) {
      const pid = String(localRes.preview_id || knownPreviewId || "").trim();
      const applied = await applyVoicePreviewAudio(
        pid,
        localRes.data,
        reqGen,
        undefined,
        contextKey,
        {
          mime: localRes.mime,
          sha256: localRes.sha256,
          sampleRate: localRes.sample_rate ?? engine.sample_rate,
          durationSeconds: localRes.duration_seconds,
          cached: true,
          localCached: true,
          engineName,
          voiceLabel,
        },
      );
      if (applied) {
        if (pid) {
          markVoicePresetReadyInCurrentScope(presetId, pid, scopeKey);
        }
        if (opts.autoPlay) {
          markVoicePreviewReadyAndPlay();
        }
        if (opts.triggerPrefetch) {
          void kickoffSiblingVoicePrefetch(presetId);
        }
        return "played";
      }
      if (
        disposed ||
        reqGen !== voicePreviewReqGen ||
        currentVoicePrefetchScopeKey.value !== scopeKey
      ) {
        return "handled_or_superseded";
      }
    }
  } catch {
    if (
      disposed ||
      reqGen !== voicePreviewReqGen ||
      currentVoicePrefetchScopeKey.value !== scopeKey
    ) {
      return "handled_or_superseded";
    }
    // Fall through to remote fetch if local disk read failed.
  }

  // L3: remote prefetched asset is ready on remote disk; fetch once and auto-play.
  if (knownPreviewId && gpuReady.value && reqGen === voicePreviewReqGen) {
    activeVoicePreviewEngineName.value = engineName;
    activeVoicePreviewVoiceLabel.value = voiceLabel;
    activeVoicePreviewSampleRate.value = engine.sample_rate;
    activeVoicePreviewId.value = knownPreviewId;
    activeVoicePreviewContextKey.value = contextKey;
    activeVoicePreviewPresetId.value = presetId;
    activeVoicePreviewScopeKey.value = scopeKey;
    activeVoicePreviewAllowPresetReady.value = true;
    activeVoicePreviewRuntimeId.value = props.state.runtime.id;
    const fetched = await fetchVoicePreviewAsset(
      knownPreviewId,
      reqGen,
      props.state.runtime.id,
      contextKey,
      true,
      presetId,
      scopeKey,
      true,
    );
    if (fetched) {
      return "played";
    }
    if (
      !disposed &&
      reqGen === voicePreviewReqGen &&
      currentVoicePrefetchScopeKey.value === scopeKey &&
      gpuReady.value
    ) {
      if (
        Object.prototype.hasOwnProperty.call(
          readyVoicePresetMap.value,
          presetId,
        )
      ) {
        const nextReadyMap = { ...readyVoicePresetMap.value };
        delete nextReadyMap[presetId];
        readyVoicePresetMap.value = nextReadyMap;
      }
      voicePreviewError.value = "";
      return "miss";
    }
    return "handled_or_superseded";
  }

  if (
    disposed ||
    reqGen !== voicePreviewReqGen ||
    currentVoicePrefetchScopeKey.value !== scopeKey
  ) {
    return "handled_or_superseded";
  }

  return "miss";
}

function markVoicePreviewReadyAndPlay() {
  voicePreviewLookingUp.value = false;
  voicePreviewSubmitting.value = false;
  voicePreviewFetchingAsset.value = false;
  activeVoicePreviewTaskId.value = "";
  activeVoicePreviewId.value = "";
  activeVoicePreviewContextKey.value = "";
  activeVoicePreviewPresetId.value = "";
  activeVoicePreviewScopeKey.value = "";
  activeVoicePreviewAllowPresetReady.value = true;
  activeVoicePreviewTaskObserved = false;
  activeVoicePreviewTaskStartedAt = 0;
  voicePreviewStatus.value = "";
  if (
    paramDrawerOpen.value &&
    activeTab.value === "studio" &&
    isTtsAudioSource.value
  ) {
    voicePreviewPlayToken.value += 1;
  }
}

async function fetchVoicePreviewAsset(
  previewId: string,
  reqGen: number,
  targetRuntimeId: string | undefined,
  contextKey: string,
  wasCached: boolean,
  presetId?: string,
  scopeKey?: string,
  allowPresetReady?: boolean,
): Promise<boolean> {
  const effectivePresetId = presetId || selectedVoicePresetId.value;
  const effectiveScopeKey = scopeKey || currentVoicePrefetchScopeKey.value;
  const canMarkPresetReady =
    (allowPresetReady ?? !hasUploadedVoicePreviewRefAudio.value) &&
    !hasUploadedVoicePreviewRefAudio.value;
  const existing = voicePreviewCache.get(previewId);
  if (existing) {
    voicePreviewCache.delete(previewId);
    voicePreviewCache.set(previewId, existing);
    voicePreviewError.value = "";
    voicePreviewAudioUrl.value = existing.url;
    voicePreviewMeta.value = {
      ...existing.meta,
      cached: true,
    };
    loadedVoicePreviewSignature.value = contextKey;
    if (canMarkPresetReady) {
      markVoicePresetReadyInCurrentScope(
        effectivePresetId,
        previewId,
        effectiveScopeKey,
      );
    }
    markVoicePreviewReadyAndPlay();
    if (canMarkPresetReady) {
      void kickoffSiblingVoicePrefetch(effectivePresetId);
    }
    return true;
  }

  voicePreviewFetchingAsset.value = true;
  try {
    const asset = (await colabOneCommand("comfyui.tts.preview.asset", {
      preview_id: previewId,
    })) as Partial<ColabOneTtsPreviewResult> | null;
    if (
      disposed ||
      reqGen !== voicePreviewReqGen ||
      props.state.runtime.id !== targetRuntimeId
    ) {
      return false;
    }
    if (!asset || typeof asset.data !== "string" || !asset.data.trim()) {
      throw new Error(t("comfy.errInvalidOutputTransfer"));
    }
    const applied = await applyVoicePreviewAudio(
      previewId,
      asset.data,
      reqGen,
      targetRuntimeId,
      contextKey,
      {
        mime: asset.mime,
        sha256: asset.sha256,
        sampleRate: asset.sample_rate ?? activeVoicePreviewSampleRate.value,
        durationSeconds: asset.duration_seconds,
        cached: wasCached || Boolean(asset.cached),
        engineName: activeVoicePreviewEngineName.value,
        voiceLabel: activeVoicePreviewVoiceLabel.value,
      },
    );
    if (applied) {
      if (canMarkPresetReady) {
        markVoicePresetReadyInCurrentScope(
          effectivePresetId,
          previewId,
          effectiveScopeKey,
        );
      }
      markVoicePreviewReadyAndPlay();
      if (canMarkPresetReady) {
        void kickoffSiblingVoicePrefetch(effectivePresetId);
      }
      return true;
    }
    return false;
  } catch (e) {
    if (!disposed && reqGen === voicePreviewReqGen) {
      voicePreviewError.value = formatDraftErrorDetail(e) || String(e);
      voicePreviewStatus.value = "";
    }
    return false;
  } finally {
    if (reqGen === voicePreviewReqGen) {
      voicePreviewFetchingAsset.value = false;
      activeVoicePreviewTaskId.value = "";
      activeVoicePreviewId.value = "";
      activeVoicePreviewContextKey.value = "";
      activeVoicePreviewPresetId.value = "";
      activeVoicePreviewScopeKey.value = "";
      activeVoicePreviewAllowPresetReady.value = true;
      activeVoicePreviewTaskObserved = false;
      activeVoicePreviewTaskStartedAt = 0;
    }
  }
}

async function ensureVoicePreviewInputUploaded(
  fieldKey: string,
  reqGen: number,
  targetRuntimeId: string | undefined,
  targetWorkflowId: string,
): Promise<string> {
  const existingId = uploadedInputIds.value[fieldKey];
  if (typeof existingId === "string" && existingId.trim()) {
    return existingId.trim();
  }
  const mediaGen = uploadGen[fieldKey] ?? 0;
  const loadGen = draftLoadGen;
  const isStale = () =>
    disposed ||
    reqGen !== voicePreviewReqGen ||
    loadGen !== draftLoadGen ||
    (uploadGen[fieldKey] ?? 0) !== mediaGen ||
    props.state.runtime.id !== targetRuntimeId ||
    selectedWorkflowId.value !== targetWorkflowId;

  if (!pendingUploads.value[fieldKey] && draftMediaMeta.value[fieldKey]) {
    const draftMediaWfId = resolveDraftMediaWorkflowId(
      fieldKey,
      targetWorkflowId,
    );
    let payload = null;
    let draftReadErr: unknown = null;
    try {
      payload = await readColabOneWorkflowDraftMedia(draftMediaWfId, fieldKey);
    } catch (readErr) {
      draftReadErr = readErr;
      payload = null;
    }
    if (isStale()) {
      return "";
    }
    if (payload && payload.data) {
      pendingUploads.value[fieldKey] = {
        filename: payload.filename,
        data: payload.data,
        kind: payload.kind,
      };
    } else {
      const nextMeta = { ...draftMediaMeta.value };
      delete nextMeta[fieldKey];
      draftMediaMeta.value = nextMeta;
      delete draftMediaSourceIds.value[fieldKey];
      void deleteColabOneWorkflowDraftMedia(draftMediaWfId, fieldKey).catch(
        () => {},
      );
      if (draftMediaWfId !== targetWorkflowId) {
        void deleteColabOneWorkflowDraftMedia(targetWorkflowId, fieldKey).catch(
          () => {},
        );
      }
      revokeLocalPreview(fieldKey);
      delete uploadedNames.value[fieldKey];
      const field = selectedWorkflow.value?.fields.find(
        (f) => f.key === fieldKey,
      );
      fieldValues.value[fieldKey] =
        field && field.default !== undefined && field.default !== null
          ? String(field.default)
          : "";
      throw new Error(
        draftReadErr
          ? formatDraftErrorDetail(draftReadErr)
          : t("comfy.errReadLocalFile"),
      );
    }
  }
  const pending = pendingUploads.value[fieldKey];
  if (!pending) {
    return "";
  }
  uploadingFields.value = { ...uploadingFields.value, [fieldKey]: true };
  try {
    const res = await colabOneCommand("comfyui.input.upload", {
      filename: pending.filename,
      data: pending.data,
    });
    if (isStale()) {
      return "";
    }
    const assetId = typeof res?.id === "string" ? res.id.trim() : "";
    if (!assetId) {
      throw new Error(
        t("comfy.errUploadNamedFailed", { name: pending.filename }),
      );
    }
    uploadedInputIds.value[fieldKey] = assetId;
    fieldValues.value[fieldKey] = res?.filename || pending.filename;
    uploadedNames.value[fieldKey] = pending.filename;
    delete pendingUploads.value[fieldKey];
    return assetId;
  } finally {
    if ((uploadGen[fieldKey] ?? 0) === mediaGen) {
      const next = { ...uploadingFields.value };
      delete next[fieldKey];
      uploadingFields.value = next;
    }
  }
}

function reconcileActiveVoicePreviewTask(
  tasks: ColabOneSnapshot["runtime"]["tasks"],
  rtState: string,
) {
  if (rtState !== "ready") {
    if (detachedVoicePreviewTaskIds.size > 0) {
      detachedVoicePreviewTaskIds.clear();
      detachedVoicePreviewVersion.value += 1;
    }
    if (
      activeVoicePreviewTaskId.value ||
      voicePreviewSubmitting.value ||
      voicePreviewFetchingAsset.value
    ) {
      resetVoicePreviewTaskTracking();
      voicePreviewError.value = "";
    }
    return;
  }
  const taskList = tasks || [];
  if (detachedVoicePreviewTaskIds.size > 0) {
    const runningIds = new Set(
      taskList
        .filter((item) => item.state === "running")
        .map((item) => item.id),
    );
    let pruned = false;
    for (const detachedId of Array.from(detachedVoicePreviewTaskIds)) {
      if (!runningIds.has(detachedId)) {
        detachedVoicePreviewTaskIds.delete(detachedId);
        pruned = true;
      }
    }
    if (pruned) {
      detachedVoicePreviewVersion.value += 1;
    }
  }
  if (!activeVoicePreviewTaskId.value) {
    const runningExternal = taskList.find(
      (item) =>
        item.kind === "comfyui_tts_preview" &&
        item.state === "running" &&
        !detachedVoicePreviewTaskIds.has(item.id),
    );
    if (runningExternal) {
      activeVoicePreviewTaskId.value = runningExternal.id;
      activeVoicePreviewRuntimeId.value = props.state.runtime.id;
      activeVoicePreviewPresetId.value = "";
      activeVoicePreviewScopeKey.value = "";
      activeVoicePreviewAllowPresetReady.value = false;
      activeVoicePreviewTaskObserved = true;
      activeVoicePreviewTaskStartedAt = Date.now();
      voicePreviewStatus.value =
        runningExternal.message || t("comfy.voicePreviewBtnGenerating");
    }
    return;
  }
  const taskId = activeVoicePreviewTaskId.value;
  const matched = taskList.find((item) => item.id === taskId);
  if (!matched) {
    const graceExpired =
      activeVoicePreviewTaskStartedAt > 0 &&
      Date.now() - activeVoicePreviewTaskStartedAt >=
        VOICE_PREVIEW_TASK_MISSING_GRACE_MS;
    if (!activeVoicePreviewTaskObserved && !graceExpired) {
      return;
    }
    const previewId = activeVoicePreviewId.value;
    const reqGen = voicePreviewReqGen;
    const targetRuntimeId = activeVoicePreviewRuntimeId.value;
    const contextKey = activeVoicePreviewContextKey.value;
    const capturedPresetId = activeVoicePreviewPresetId.value || undefined;
    const capturedScopeKey = activeVoicePreviewScopeKey.value || undefined;
    const capturedAllowPresetReady = activeVoicePreviewAllowPresetReady.value;
    activeVoicePreviewTaskId.value = "";
    activeVoicePreviewTaskObserved = false;
    activeVoicePreviewTaskStartedAt = 0;
    if (previewId && !voicePreviewFetchingAsset.value) {
      void fetchVoicePreviewAsset(
        previewId,
        reqGen,
        targetRuntimeId,
        contextKey,
        false,
        capturedPresetId,
        capturedScopeKey,
        capturedAllowPresetReady,
      );
    } else if (!voicePreviewFetchingAsset.value) {
      activeVoicePreviewId.value = "";
      activeVoicePreviewContextKey.value = "";
      activeVoicePreviewPresetId.value = "";
      activeVoicePreviewScopeKey.value = "";
      activeVoicePreviewAllowPresetReady.value = true;
      voicePreviewStatus.value = "";
    }
    return;
  }
  activeVoicePreviewTaskObserved = true;
  if (matched.state === "running") {
    if (matched.message) {
      voicePreviewStatus.value = matched.message;
    }
    return;
  }
  const previewId = activeVoicePreviewId.value;
  const reqGen = voicePreviewReqGen;
  const targetRuntimeId = activeVoicePreviewRuntimeId.value;
  const contextKey = activeVoicePreviewContextKey.value;
  const capturedPresetId = activeVoicePreviewPresetId.value || undefined;
  const capturedScopeKey = activeVoicePreviewScopeKey.value || undefined;
  const capturedAllowPresetReady = activeVoicePreviewAllowPresetReady.value;
  if (matched.state === "completed") {
    activeVoicePreviewTaskId.value = "";
    activeVoicePreviewTaskObserved = false;
    activeVoicePreviewTaskStartedAt = 0;
    if (previewId && !voicePreviewFetchingAsset.value) {
      void fetchVoicePreviewAsset(
        previewId,
        reqGen,
        targetRuntimeId,
        contextKey,
        false,
        capturedPresetId,
        capturedScopeKey,
        capturedAllowPresetReady,
      );
    } else if (!voicePreviewFetchingAsset.value) {
      activeVoicePreviewId.value = "";
      activeVoicePreviewContextKey.value = "";
      activeVoicePreviewPresetId.value = "";
      activeVoicePreviewScopeKey.value = "";
      activeVoicePreviewAllowPresetReady.value = true;
      voicePreviewStatus.value = "";
    }
    return;
  }
  if (matched.state === "cancelled") {
    activeVoicePreviewTaskId.value = "";
    activeVoicePreviewId.value = "";
    activeVoicePreviewContextKey.value = "";
    activeVoicePreviewPresetId.value = "";
    activeVoicePreviewScopeKey.value = "";
    activeVoicePreviewAllowPresetReady.value = true;
    activeVoicePreviewTaskObserved = false;
    activeVoicePreviewTaskStartedAt = 0;
    voicePreviewStatus.value = "";
    voicePreviewError.value = "";
    return;
  }
  if (matched.state === "failed") {
    activeVoicePreviewTaskId.value = "";
    activeVoicePreviewId.value = "";
    activeVoicePreviewContextKey.value = "";
    activeVoicePreviewPresetId.value = "";
    activeVoicePreviewScopeKey.value = "";
    activeVoicePreviewAllowPresetReady.value = true;
    activeVoicePreviewTaskObserved = false;
    activeVoicePreviewTaskStartedAt = 0;
    voicePreviewStatus.value = "";
    voicePreviewError.value =
      matched.error || matched.message || t("status.failed");
  }
}

async function triggerVoicePreview() {
  if (
    voicePreviewBusy.value ||
    isSubmittingAnyRun.value ||
    hasUploadingField.value
  ) {
    return;
  }
  // Zero-RPC instant local replay when the exact loaded audition audio is still current
  if (
    voicePreviewAudioUrl.value &&
    loadedVoicePreviewSignature.value &&
    currentVoicePreviewSignature.value === loadedVoicePreviewSignature.value
  ) {
    voicePreviewError.value = "";
    markVoicePreviewReadyAndPlay();
    void kickoffSiblingVoicePrefetch(selectedVoicePresetId.value);
    return;
  }
  const wf = selectedWorkflow.value;
  const engine = selectedTtsEngine.value;
  if (!wf || !engine) {
    return;
  }

  // Try L1 in-memory cache or L2 local desktop disk cache first (0-2 ms, works even offline!).
  if (
    !hasUploadedVoicePreviewRefAudio.value &&
    selectedVoicePresetId.value &&
    (selectedVoicePresetId.value !== "custom" ||
      engine.supports_voice_design !== false)
  ) {
    const lookupGen = ++voicePreviewReqGen;
    voicePreviewLookingUp.value = true;
    let localOutcome: "played" | "miss" | "handled_or_superseded" = "miss";
    try {
      localOutcome = await tryPlayLocalOrCachedVoicePreview(
        selectedVoicePresetId.value,
        { autoPlay: true, triggerPrefetch: true, reqGen: lookupGen },
      );
    } finally {
      if (lookupGen === voicePreviewReqGen) {
        voicePreviewLookingUp.value = false;
      }
    }
    if (
      localOutcome !== "miss" ||
      disposed ||
      lookupGen !== voicePreviewReqGen ||
      selectedWorkflow.value?.id !== wf.id ||
      selectedTtsEngine.value?.id !== engine.id
    ) {
      return;
    }
  }

  if (!gpuReady.value) {
    return;
  }
  if (isShareMode.value && props.shareBusyOther) {
    voicePreviewError.value = t("workflowShare.guestBusyOtherBannerTitle");
    return;
  }
  if (props.state.operation || hasBlockingNonPreviewTask.value) {
    voicePreviewError.value = t("comfy.runBlockedBusy");
    return;
  }

  // Snapshot all parameters before any async upload or validation awaits
  const targetRuntimeId = props.state.runtime.id;
  const targetWorkflowId = wf.id;
  const engineId = engine.id;
  const voicePresetId = selectedVoicePresetId.value;
  const engineName = engine.name || engine.id;
  const voiceField = wf.fields.find((f) => f.key === "pipeline.voice_preset");
  const voiceLabel =
    selectedVoicePreset.value?.name ||
    voiceField?.option_labels?.[voicePresetId] ||
    voicePresetId;
  const previewText =
    voicePreviewText.value.trim() || voicePreviewDefaultText.value;
  const voicePromptVisible = engine.supports_voice_design !== false;
  const emotionPromptVisible = engine.id !== "moss_tts_v1_5";
  const voicePrompt = voicePromptVisible
    ? String(fieldValues.value["pipeline.voice_prompt"] ?? "").trim()
    : "";
  const emotionPrompt = emotionPromptVisible
    ? String(fieldValues.value["pipeline.emotion_prompt"] ?? "").trim()
    : "";
  const hasVoiceRefAudio = Boolean(
    uploadedInputIds.value["pipeline.voice_ref_audio"] ||
      pendingUploads.value["pipeline.voice_ref_audio"] ||
      draftMediaMeta.value["pipeline.voice_ref_audio"],
  );
  const refText = hasVoiceRefAudio
    ? String(fieldValues.value["pipeline.voice_ref_text"] ?? "").trim()
    : "";
  const emotionRefField = wf.fields.find(
    (f) => f.key === "pipeline.emotion_ref_audio",
  );
  const emotionRefVisible = Boolean(
    emotionRefField &&
      isWorkflowFieldVisible(emotionRefField, fieldValues.value),
  );
  const cloneOnlyMissingVoiceRef = voiceRefRequired.value && !hasVoiceRefAudio;
  if (cloneOnlyMissingVoiceRef) {
    voicePreviewError.value = cloneOnlyVoiceRefMessage(engine);
    return;
  }
  if (voiceRefTextRequired.value && !refText) {
    voicePreviewError.value = voiceRefTextRequiredMessage(engineId);
    return;
  }
  if (!previewText) {
    voicePreviewError.value = tb("试听文本不能为空");
    return;
  }
  if (Array.from(previewText).length > 600) {
    voicePreviewError.value = tb("试听文本长度不能超过 600");
    return;
  }
  if (Array.from(voicePrompt).length > 600) {
    voicePreviewError.value = tb("音色描述长度不能超过 600");
    return;
  }
  if (Array.from(refText).length > 600) {
    voicePreviewError.value = tb("参考音频文本长度不能超过 600");
    return;
  }
  if (Array.from(emotionPrompt).length > 240) {
    voicePreviewError.value = tb("情绪描述长度不能超过 240");
    return;
  }

  let contextKey = computeVoicePreviewSignature({
    workflowId: targetWorkflowId,
    engineId,
    voicePresetId,
    previewText,
    voicePrompt,
    emotionPrompt,
    refText,
    refAudioMarker: voicePreviewMediaMarker("pipeline.voice_ref_audio"),
    emotionRefMarker: emotionRefVisible
      ? voicePreviewMediaMarker("pipeline.emotion_ref_audio")
      : "",
  });

  if (!voicePreviewText.value.trim()) {
    voicePreviewText.value = previewText;
    voicePreviewTextCustomEdited.value = false;
  }

  const reqGen = ++voicePreviewReqGen;
  voicePreviewSubmitting.value = true;
  voicePreviewError.value = "";
  voicePreviewStatus.value = t("comfy.voicePreviewBtnGenerating");
  activeVoicePreviewTaskId.value = "";
  activeVoicePreviewId.value = "";
  activeVoicePreviewContextKey.value = contextKey;
  activeVoicePreviewEngineName.value = engineName;
  activeVoicePreviewVoiceLabel.value = voiceLabel;
  activeVoicePreviewSampleRate.value = engine.sample_rate;
  activeVoicePreviewRuntimeId.value = targetRuntimeId;

  try {
    const refAudioInputId = await ensureVoicePreviewInputUploaded(
      "pipeline.voice_ref_audio",
      reqGen,
      targetRuntimeId,
      targetWorkflowId,
    );
    if (
      disposed ||
      reqGen !== voicePreviewReqGen ||
      props.state.runtime.id !== targetRuntimeId
    ) {
      return;
    }
    const emotionRefInputId = emotionRefVisible
      ? await ensureVoicePreviewInputUploaded(
          "pipeline.emotion_ref_audio",
          reqGen,
          targetRuntimeId,
          targetWorkflowId,
        )
      : "";
    if (
      disposed ||
      reqGen !== voicePreviewReqGen ||
      props.state.runtime.id !== targetRuntimeId
    ) {
      return;
    }

    contextKey = computeVoicePreviewSignature({
      workflowId: targetWorkflowId,
      engineId,
      voicePresetId,
      previewText,
      voicePrompt,
      emotionPrompt,
      refText,
      refAudioMarker: refAudioInputId ? `id:${refAudioInputId}` : "",
      emotionRefMarker: emotionRefInputId ? `id:${emotionRefInputId}` : "",
    });
    activeVoicePreviewContextKey.value = contextKey;

    const payload: ColabOneComfyTtsPreviewRequest = {
      engine_id: engineId,
      voice_preset: voicePresetId,
      preview_text: previewText,
      voice_prompt: voicePrompt,
      emotion_prompt: emotionPrompt,
      ref_audio_input_id: refAudioInputId,
      ref_text: refText,
      emotion_ref_input_id: emotionRefInputId,
    };

    const res = (await colabOneCommand(
      "comfyui.tts.preview",
      payload as unknown as Record<string, unknown>,
    )) as ColabOneTtsPreviewResult | null;

    if (
      disposed ||
      reqGen !== voicePreviewReqGen ||
      props.state.runtime.id !== targetRuntimeId
    ) {
      if (
        !disposed &&
        reqGen !== voicePreviewReqGen &&
        props.state.runtime.id === targetRuntimeId
      ) {
        const staleTaskId =
          typeof res?.task?.id === "string" ? res.task.id.trim() : "";
        if (staleTaskId) {
          detachedVoicePreviewTaskIds.add(staleTaskId);
          detachedVoicePreviewVersion.value += 1;
          if (activeVoicePreviewTaskId.value === staleTaskId) {
            activeVoicePreviewTaskId.value = "";
            voicePreviewStatus.value = "";
          }
        }
      }
      return;
    }

    const previewId =
      typeof res?.preview_id === "string" ? res.preview_id.trim() : "";
    const targetScopeKey = currentVoicePrefetchScopeKey.value;

    if (res?.cached && typeof res.data === "string" && res.data.trim()) {
      const applied = await applyVoicePreviewAudio(
        previewId,
        res.data,
        reqGen,
        targetRuntimeId,
        contextKey,
        {
          mime: res.mime,
          sha256: res.sha256,
          sampleRate: res.sample_rate ?? engine.sample_rate,
          durationSeconds: res.duration_seconds,
          cached: true,
          localCached: Boolean(res.local_cached),
          engineName,
          voiceLabel,
        },
      );
      if (applied) {
        if (!refAudioInputId && !emotionRefInputId && previewId) {
          markVoicePresetReadyInCurrentScope(
            voicePresetId,
            previewId,
            targetScopeKey,
          );
        }
        markVoicePreviewReadyAndPlay();
        if (!refAudioInputId && !emotionRefInputId) {
          void kickoffSiblingVoicePrefetch(voicePresetId);
        }
      }
      return;
    }

    if (res?.cached && previewId) {
      const existing = voicePreviewCache.get(previewId);
      if (existing) {
        voicePreviewCache.delete(previewId);
        voicePreviewCache.set(previewId, existing);
        voicePreviewError.value = "";
        voicePreviewAudioUrl.value = existing.url;
        voicePreviewMeta.value = {
          ...existing.meta,
          cached: true,
        };
        loadedVoicePreviewSignature.value = contextKey;
        if (!refAudioInputId && !emotionRefInputId) {
          markVoicePresetReadyInCurrentScope(
            voicePresetId,
            previewId,
            targetScopeKey,
          );
        }
        markVoicePreviewReadyAndPlay();
        if (!refAudioInputId && !emotionRefInputId) {
          void kickoffSiblingVoicePrefetch(voicePresetId);
        }
        return;
      }
      const allowPresetReady = !refAudioInputId && !emotionRefInputId;
      activeVoicePreviewId.value = previewId;
      activeVoicePreviewPresetId.value = voicePresetId;
      activeVoicePreviewScopeKey.value = targetScopeKey;
      activeVoicePreviewAllowPresetReady.value = allowPresetReady;
      await fetchVoicePreviewAsset(
        previewId,
        reqGen,
        targetRuntimeId,
        contextKey,
        true,
        voicePresetId,
        targetScopeKey,
        allowPresetReady,
      );
      return;
    }

    const taskId = typeof res?.task?.id === "string" ? res.task.id.trim() : "";
    if (taskId && previewId) {
      const allowPresetReady = !refAudioInputId && !emotionRefInputId;
      if (detachedVoicePreviewTaskIds.delete(taskId)) {
        detachedVoicePreviewVersion.value += 1;
      }
      activeVoicePreviewId.value = previewId;
      activeVoicePreviewContextKey.value = contextKey;
      activeVoicePreviewPresetId.value = voicePresetId;
      activeVoicePreviewScopeKey.value = targetScopeKey;
      activeVoicePreviewAllowPresetReady.value = allowPresetReady;
      activeVoicePreviewSampleRate.value =
        res?.sample_rate ?? engine.sample_rate;
      voicePreviewStatus.value =
        res?.task?.message?.trim() || t("comfy.voicePreviewBtnGenerating");
      emit("sync");
      if (res?.task?.state === "completed") {
        await fetchVoicePreviewAsset(
          previewId,
          reqGen,
          targetRuntimeId,
          contextKey,
          false,
          voicePresetId,
          targetScopeKey,
          allowPresetReady,
        );
      } else if (res?.task?.state === "cancelled") {
        activeVoicePreviewTaskId.value = "";
        activeVoicePreviewId.value = "";
        activeVoicePreviewContextKey.value = "";
        activeVoicePreviewPresetId.value = "";
        activeVoicePreviewScopeKey.value = "";
        activeVoicePreviewAllowPresetReady.value = true;
        activeVoicePreviewTaskObserved = false;
        activeVoicePreviewTaskStartedAt = 0;
        voicePreviewStatus.value = "";
        voicePreviewError.value = "";
      } else if (res?.task?.state === "failed") {
        activeVoicePreviewTaskId.value = "";
        activeVoicePreviewId.value = "";
        activeVoicePreviewContextKey.value = "";
        activeVoicePreviewPresetId.value = "";
        activeVoicePreviewScopeKey.value = "";
        activeVoicePreviewAllowPresetReady.value = true;
        activeVoicePreviewTaskObserved = false;
        activeVoicePreviewTaskStartedAt = 0;
        voicePreviewStatus.value = "";
        voicePreviewError.value =
          res.task.error || res.task.message || t("status.failed");
      } else {
        activeVoicePreviewTaskObserved = false;
        activeVoicePreviewTaskStartedAt = Date.now();
        activeVoicePreviewTaskId.value = taskId;
        reconcileActiveVoicePreviewTask(
          props.state.runtime.tasks,
          props.state.runtime.state,
        );
      }
      return;
    }

    if (typeof res?.data === "string" && res.data.trim()) {
      const applied = await applyVoicePreviewAudio(
        previewId,
        res.data,
        reqGen,
        targetRuntimeId,
        contextKey,
        {
          mime: res.mime,
          sha256: res.sha256,
          sampleRate: res.sample_rate ?? engine.sample_rate,
          durationSeconds: res.duration_seconds,
          cached: Boolean(res.cached),
          localCached: Boolean(res.local_cached),
          engineName,
          voiceLabel,
        },
      );
      if (applied) {
        if (!refAudioInputId && !emotionRefInputId && previewId) {
          markVoicePresetReadyInCurrentScope(
            voicePresetId,
            previewId,
            targetScopeKey,
          );
        }
        markVoicePreviewReadyAndPlay();
        if (!refAudioInputId && !emotionRefInputId) {
          void kickoffSiblingVoicePrefetch(voicePresetId);
        }
      }
      return;
    }

    throw new Error(t("comfy.errInvalidOutputTransfer"));
  } catch (e) {
    if (!disposed && reqGen === voicePreviewReqGen) {
      activeVoicePreviewTaskId.value = "";
      activeVoicePreviewId.value = "";
      activeVoicePreviewContextKey.value = "";
      voicePreviewStatus.value = "";
      voicePreviewError.value = formatDraftErrorDetail(e) || String(e);
    }
  } finally {
    if (reqGen === voicePreviewReqGen) {
      voicePreviewSubmitting.value = false;
    }
  }
}

watch(
  voicePreviewDefaultText,
  (nextDefault) => {
    if (!voicePreviewTextCustomEdited.value || !voicePreviewText.value.trim()) {
      voicePreviewText.value = nextDefault;
    }
  },
  { immediate: true },
);

watch(selectedVoicePresetId, (nextId, prevId) => {
  if (nextId === prevId) return;
  if (!voicePreviewTextCustomEdited.value || !voicePreviewText.value.trim()) {
    voicePreviewText.value = voicePreviewDefaultText.value;
    voicePreviewTextCustomEdited.value = false;
  }
  detachActiveVoicePreviewRequest();
  const shouldAutoPlay =
    Boolean(pendingAutoPlayVoicePresetId) &&
    pendingAutoPlayVoicePresetId === nextId &&
    paramDrawerOpen.value &&
    activeTab.value === "studio" &&
    isTtsAudioSource.value &&
    !hasUploadedVoicePreviewRefAudio.value &&
    nextId !== "custom";
  pendingAutoPlayVoicePresetId = "";
  if (shouldAutoPlay && readyVoicePresetMap.value[nextId]) {
    void tryPlayLocalOrCachedVoicePreview(nextId, {
      autoPlay: true,
      triggerPrefetch: true,
    });
  }
});

watch(
  () => selectedTtsEngine.value?.id,
  (nextId, prevId) => {
    const engine = selectedTtsEngine.value;
    if (engine) {
      reconcileVoicePresetForEngine(engine);
    }
    if (prevId && nextId !== prevId) {
      detachActiveVoicePreviewRequest();
      cancelVoicePreviewPrefetch();
    }
  },
);

watch(
  () => fieldValues.value["pipeline.audio_source"],
  (nextSource, prevSource) => {
    if (prevSource !== undefined && nextSource !== prevSource) {
      detachActiveVoicePreviewRequest();
      if (nextSource !== "tts") {
        cancelVoicePreviewPrefetch();
      }
    }
  },
);

watch(
  [currentVoicePrefetchScopeKey, paramDrawerOpen],
  ([scopeKey, open], prev) => {
    const prevScopeKey = prev?.[0] || "";
    ++voicePrefetchGen;
    prefetchPullQueue.length = 0;
    prefetchPendingPreviewIds.clear();
    if (prevScopeKey && prevScopeKey !== scopeKey) {
      const remotePf = props.state.runtime.comfyui?.tts_preview_prefetch;
      if (
        activePrefetchJobScopeKey.value === prevScopeKey ||
        remotePf?.active
      ) {
        cancelVoicePreviewPrefetch();
      } else {
        activePrefetchJobId.value = "";
        activePrefetchJobScopeKey.value = "";
      }
    }
    if (!open || !scopeKey) {
      return;
    }
    voicePreviewPrefetchLocalCancelled.value = false;
    void refreshLocalReadyVoicePresets();
  },
  { immediate: true },
);

watch(
  () => props.state.runtime.comfyui?.tts_preview_prefetch,
  (pf) => {
    if (!pf || !paramDrawerOpen.value || hasUploadedVoicePreviewRefAudio.value) {
      return;
    }
    const engine = selectedTtsEngine.value;
    const scopeKey = currentVoicePrefetchScopeKey.value;
    if (!engine || !scopeKey || pf.engine_id !== engine.id) return;
    if (activePrefetchJobScopeKey.value !== scopeKey) return;
    if (
      activePrefetchJobId.value &&
      pf.job_id &&
      pf.job_id !== activePrefetchJobId.value
    ) {
      return;
    }
    if (!pf.active) {
      voicePreviewPrefetchStarting.value = false;
    }
    for (const item of pf.ready_items || []) {
      const vp = String(item?.voice_preset || "").trim();
      const pid = String(item?.preview_id || "").trim();
      if (!vp || !pid) continue;
      markVoicePresetReadyInCurrentScope(vp, pid, scopeKey);
      if (gpuReady.value) {
        enqueuePrefetchAssetPull(vp, pid, scopeKey);
      }
    }
  },
  { deep: true },
);

watch(
  () =>
    [
      props.state.runtime.tasks,
      props.state.runtime.state,
      activeVoicePreviewTaskId.value,
      activeVoicePreviewTaskId.value ? props.clockNow : 0,
    ] as const,
  ([tasks, rtState]) => {
    reconcileActiveVoicePreviewTask(tasks, rtState);
  },
  { deep: true, immediate: true },
);

function cancelDraftSaveTimer() {
  if (draftSaveTimer !== null) {
    clearTimeout(draftSaveTimer);
    draftSaveTimer = null;
  }
}

function flushDraftSave(
  overrideWf?: WorkflowTemplate,
  opts?: { silent?: boolean },
) {
  cancelDraftSaveTimer();
  if (!draftDirty) {
    return;
  }
  const wf =
    overrideWf ??
    (draftWorkflowId
      ? (workflows.value.find((w) => w.id === draftWorkflowId) ??
        (activeDraftWorkflow?.id === draftWorkflowId
          ? activeDraftWorkflow
          : undefined))
      : undefined);
  draftDirty = false;
  if (!wf) {
    return;
  }
  const targetWorkflowId = wf.id;
  const loadGen = draftLoadGen;
  const saveGen = ++draftSaveGen;
  const fieldEpoch = bumpDraftFieldEpoch(targetWorkflowId);
  const snapshot = { ...fieldValues.value };
  const sanitized = sanitizeColabOneDraftFieldsForSave(wf.fields, snapshot);
  const isBuiltinDh = isColabOneBuiltinDigitalHumanWorkflow(wf);

  // If this digital human draft adopted media from a sibling workflow on restore,
  // materialize those files onto `targetWorkflowId` alongside the text save so a
  // newer `updated_at` on `targetWorkflowId` never orphans cross-sibling media.
  const crossSiblingMediaToMaterialize: {
    key: string;
    epoch: number;
    mediaGen: number;
    pending?: PendingUpload;
    sourceId: string;
  }[] = [];
  if (isBuiltinDh && draftWorkflowId === targetWorkflowId) {
    for (const [key, meta] of Object.entries(draftMediaMeta.value)) {
      const sourceId = draftMediaSourceIds.value[key];
      if (!meta || !sourceId || sourceId === targetWorkflowId) {
        continue;
      }
      const pending = pendingUploads.value[key];
      crossSiblingMediaToMaterialize.push({
        key,
        epoch: bumpDraftMediaEpoch(targetWorkflowId, key),
        mediaGen: uploadGen[key] ?? 0,
        pending: pending?.data ? { ...pending } : undefined,
        sourceId,
      });
    }
  }

  if (
    !disposed &&
    !opts?.silent &&
    selectedWorkflowId.value === targetWorkflowId
  ) {
    setDraftStatus("saving");
  }

  const performSave = async () => {
    if (getDraftFieldEpoch(targetWorkflowId) !== fieldEpoch) {
      return;
    }
    const saved = await saveColabOneWorkflowDraft(targetWorkflowId, sanitized);
    for (const item of crossSiblingMediaToMaterialize) {
      if (getDraftMediaEpoch(targetWorkflowId, item.key) !== item.epoch) {
        continue;
      }
      try {
        let mediaToSave: {
          filename: string;
          kind: "image" | "audio";
          data: string;
        } | null = null;
        if (item.pending?.data) {
          mediaToSave = {
            filename: item.pending.filename,
            kind: item.pending.kind,
            data: item.pending.data,
          };
        } else {
          const payload = await readColabOneWorkflowDraftMedia(
            item.sourceId,
            item.key,
          );
          if (
            getDraftMediaEpoch(targetWorkflowId, item.key) !== item.epoch ||
            !payload?.data
          ) {
            continue;
          }
          mediaToSave = {
            filename: payload.filename,
            kind: payload.kind,
            data: payload.data,
          };
        }
        if (getDraftMediaEpoch(targetWorkflowId, item.key) !== item.epoch) {
          continue;
        }
        const savedMeta = await saveColabOneWorkflowDraftMedia(
          targetWorkflowId,
          item.key,
          mediaToSave,
        );
        if (
          !disposed &&
          loadGen === draftLoadGen &&
          selectedWorkflowId.value === targetWorkflowId &&
          (uploadGen[item.key] ?? 0) === item.mediaGen &&
          savedMeta
        ) {
          draftMediaMeta.value = {
            ...draftMediaMeta.value,
            [item.key]: savedMeta,
          };
          draftMediaSourceIds.value = {
            ...draftMediaSourceIds.value,
            [item.key]: targetWorkflowId,
          };
        }
      } catch {
        // Retain original source workflow ID on transient failure.
      }
    }
    if (
      disposed ||
      loadGen !== draftLoadGen ||
      saveGen !== draftSaveGen ||
      selectedWorkflowId.value !== targetWorkflowId
    ) {
      return;
    }
    if (saved) {
      setDraftStatus("saved");
    } else {
      draftStatusController.clearIfSaving();
    }
  };

  const runPromise = isBuiltinDh
    ? enqueueDigitalHumanPersist(performSave)
    : performSave();
  void runPromise.catch((err) => {
    if (
      disposed ||
      opts?.silent ||
      loadGen !== draftLoadGen ||
      saveGen !== draftSaveGen ||
      selectedWorkflowId.value !== targetWorkflowId
    ) {
      return;
    }
    draftStatusController.clearIfSaving();
    reportError(
      t("comfy.errSaveDraft", { detail: formatDraftErrorDetail(err) }),
    );
  });
}

function scheduleDraftSave(immediate: boolean) {
  if (draftRestoring || !selectedWorkflow.value || !draftWorkflowId) {
    return;
  }
  draftDirty = true;
  if (immediate) {
    flushDraftSave();
    return;
  }
  cancelDraftSaveTimer();
  draftSaveTimer = setTimeout(() => {
    draftSaveTimer = null;
    flushDraftSave();
  }, DRAFT_SAVE_DEBOUNCE_MS);
}

function onFieldValueUpdate(
  field: WorkflowField,
  val: string | number | boolean,
) {
  ++draftRestoreGen;
  if (field.key === "pipeline.voice_preset") {
    pendingAutoPlayVoicePresetId = String(val ?? "").trim();
  }
  fieldValues.value[field.key] = val;
  const wf = selectedWorkflow.value;
  const isLongCatWorkflow =
    wf?.pipeline?.video_backend === "longcat_avatar" ||
    (wf?.id === "digital-human-longcat" &&
      wf?.pipeline?.video_backend !== "longcat_avatar_native");
  const upscaleField = wf?.fields.find(
    (f) => f.key === "pipeline.upscale_mode",
  );
  if (
    field.key === "pipeline.render_quality" &&
    isLongCatWorkflow &&
    upscaleField
  ) {
    const nextQuality = typeof val === "string" ? val.trim() : "";
    const currentUpscale = String(
      fieldValues.value["pipeline.upscale_mode"] ?? "",
    ).trim();
    const allowedUpscaleOptions = upscaleField.options || [];
    const supportsOption = (opt: string) =>
      allowedUpscaleOptions.length === 0 || allowedUpscaleOptions.includes(opt);
    if (
      nextQuality === "native_720p" &&
      currentUpscale === "ai_2x" &&
      supportsOption("lanczos")
    ) {
      fieldValues.value["pipeline.upscale_mode"] = "lanczos";
    } else if (
      nextQuality === "balanced_480p_ai2x" &&
      currentUpscale === "lanczos" &&
      supportsOption("ai_2x")
    ) {
      fieldValues.value["pipeline.upscale_mode"] = "ai_2x";
    }
  }
  const isLongCatNativeWorkflow =
    wf?.pipeline?.video_backend === "longcat_avatar_native";
  if (field.key === "pipeline.quality_preset" && isLongCatNativeWorkflow) {
    const samplingField = wf?.fields.find(
      (f) => f.key === "pipeline.sampling_mode",
    );
    if (
      samplingField &&
      (!samplingField.options?.length || samplingField.options.includes("auto"))
    ) {
      fieldValues.value["pipeline.sampling_mode"] = "auto";
    }
    if (
      upscaleField &&
      (!upscaleField.options?.length || upscaleField.options.includes("auto"))
    ) {
      fieldValues.value["pipeline.upscale_mode"] = "auto";
    }
  }
  if (field.key === "pipeline.tts_engine") {
    const nextEngineId = typeof val === "string" ? val.trim() : "";
    const nextEngine = ttsEngines.value.find(
      (engine) => engine.id === nextEngineId,
    );
    reconcileVoicePresetForEngine(nextEngine);
    detachActiveVoicePreviewRequest();
  } else if (
    field.key === "pipeline.voice_prompt" ||
    field.key === "pipeline.emotion_prompt" ||
    (field.key === "pipeline.voice_ref_text" &&
      hasUploadedVoicePreviewRefAudio.value)
  ) {
    if (
      activeVoicePreviewTaskId.value ||
      voicePreviewLookingUp.value ||
      voicePreviewSubmitting.value ||
      voicePreviewFetchingAsset.value
    ) {
      detachActiveVoicePreviewRequest();
    } else {
      clearActiveVoicePreviewDisplay();
    }
  }
  const isDiscrete =
    field.field_type === "select" || field.field_type === "boolean";
  scheduleDraftSave(isDiscrete);
}

function onFieldBlur(_field: WorkflowField) {
  flushDraftSave();
}

function extractValidDraftMedia(
  targetWf: WorkflowTemplate,
  rawMedia: Record<string, ColabOneWorkflowDraftMediaMeta> | undefined,
): Record<string, ColabOneWorkflowDraftMediaMeta> {
  const mediaFieldMap = new Map(
    targetWf.fields
      .filter((f) => f.field_type === "image" || f.field_type === "audio")
      .map((f) => [f.key, f]),
  );
  const validMedia: Record<string, ColabOneWorkflowDraftMediaMeta> = {};
  for (const [key, meta] of Object.entries(rawMedia || {})) {
    const field = mediaFieldMap.get(key);
    if (!field) continue;
    if (
      (field.field_type === "image" && meta.kind !== "image") ||
      (field.field_type === "audio" && meta.kind !== "audio")
    ) {
      continue;
    }
    validMedia[key] = meta;
  }
  return validMedia;
}

async function hydrateDraftMediaField(
  wf: WorkflowTemplate,
  fieldKey: string,
  loadGen: number,
  options?: { keepPreview?: boolean },
) {
  const mediaGen = uploadGen[fieldKey] ?? 0;
  const sourceWfId = resolveDraftMediaWorkflowId(fieldKey, wf.id);
  let payload = null;
  try {
    payload = await readColabOneWorkflowDraftMedia(sourceWfId, fieldKey);
  } catch {
    payload = null;
  }
  if (
    disposed ||
    loadGen !== draftLoadGen ||
    selectedWorkflowId.value !== wf.id ||
    uploadingFields.value[fieldKey] ||
    (uploadGen[fieldKey] ?? 0) !== mediaGen
  ) {
    return;
  }

  let previewUrl = "";
  if (payload && payload.data) {
    if (
      payload.kind === "image" &&
      (!options?.keepPreview || !localPreviews.value[fieldKey])
    ) {
      try {
        const blob = colabOneBase64ToBlob(payload.data, payload.mime);
        previewUrl = URL.createObjectURL(blob);
      } catch {
        payload = null;
      }
    }
  }

  if (payload && payload.data) {
    if (previewUrl) {
      revokeLocalPreview(fieldKey);
      localPreviews.value[fieldKey] = previewUrl;
    }
    if (!uploadedInputIds.value[fieldKey]) {
      pendingUploads.value[fieldKey] = {
        filename: payload.filename,
        data: payload.data,
        kind: payload.kind,
      };
    }
    return;
  }

  if (draftMediaMeta.value[fieldKey]) {
    const nextMeta = { ...draftMediaMeta.value };
    delete nextMeta[fieldKey];
    draftMediaMeta.value = nextMeta;
    delete draftMediaSourceIds.value[fieldKey];
    void deleteColabOneWorkflowDraftMedia(sourceWfId, fieldKey).catch(() => {});
    if (sourceWfId !== wf.id) {
      void deleteColabOneWorkflowDraftMedia(wf.id, fieldKey).catch(() => {});
    }
  }
  delete pendingUploads.value[fieldKey];
  if (!uploadedInputIds.value[fieldKey]) {
    revokeLocalPreview(fieldKey);
    delete uploadedNames.value[fieldKey];
    const field = wf.fields.find((f) => f.key === fieldKey);
    fieldValues.value[fieldKey] =
      field && field.default !== undefined && field.default !== null
        ? String(field.default)
        : "";
    pruneFashionPhotoRoles(wf, { persist: true });
  }
}

async function restoreWorkflowDraft(
  wf: WorkflowTemplate,
  loadGen: number,
  restoreGen: number,
) {
  let chosenDraft: ColabOneWorkflowDraft | null = null;
  let sourceWf: WorkflowTemplate = wf;
  const siblings =
    isColabOneBuiltinDigitalHumanWorkflow(wf) &&
    builtinDigitalHumanGroup.value &&
    builtinDigitalHumanGroup.value.workflows.length >= 2
      ? builtinDigitalHumanGroup.value.workflows
      : null;

  if (siblings) {
    await digitalHumanPersistChain.catch(() => {});
    if (
      disposed ||
      loadGen !== draftLoadGen ||
      restoreGen !== draftRestoreGen ||
      selectedWorkflowId.value !== wf.id
    ) {
      return;
    }
    const loaded = await Promise.all(
      siblings.map(async (sibling) => ({
        wf: sibling,
        draft: await loadColabOneWorkflowDraft(sibling.id).catch(() => null),
      })),
    );
    if (
      disposed ||
      loadGen !== draftLoadGen ||
      restoreGen !== draftRestoreGen ||
      selectedWorkflowId.value !== wf.id
    ) {
      return;
    }
    // Sort ALL non-null sibling drafts by updated_at FIRST so a newer cleared
    // draft on one engine is respected instead of resurrecting an older sibling.
    const existing = loaded
      .filter(
        (
          item,
        ): item is { wf: WorkflowTemplate; draft: ColabOneWorkflowDraft } =>
          Boolean(item.draft),
      )
      .sort((a, b) => {
        const diff = (b.draft.updated_at || 0) - (a.draft.updated_at || 0);
        if (diff !== 0) return diff;
        if (a.wf.id === wf.id && b.wf.id !== wf.id) return -1;
        if (b.wf.id === wf.id && a.wf.id !== wf.id) return 1;
        return 0;
      });
    if (existing.length === 0) {
      return;
    }
    const freshest = existing[0];
    const freshestValidMedia = extractValidDraftMedia(
      freshest.wf,
      freshest.draft.media,
    );
    const freshestMediaKeys = Object.keys(freshestValidMedia);
    const freshestMerged = remapColabOnePresetPromptFieldsForLocale(
      freshest.wf.fields,
      mergeColabOneWorkflowDraftFields(
        freshest.wf.fields,
        freshest.draft.fields,
        colabOneLocaleCode.value,
        freshestValidMedia,
      ),
      colabOneLocaleCode.value,
    );
    if (
      freshestMediaKeys.length === 0 &&
      !hasColabOneDraftContent(
        freshest.wf.fields,
        freshestMerged,
        freshestMediaKeys,
        colabOneLocaleCode.value,
      )
    ) {
      return;
    }
    chosenDraft = freshest.draft;
    sourceWf = freshest.wf;
  } else {
    try {
      chosenDraft = await loadColabOneWorkflowDraft(wf.id);
    } catch {
      return;
    }
    if (
      disposed ||
      loadGen !== draftLoadGen ||
      restoreGen !== draftRestoreGen ||
      selectedWorkflowId.value !== wf.id
    ) {
      return;
    }
  }

  if (
    !chosenDraft ||
    draftDirty ||
    hasUploadingField.value ||
    Object.keys(pendingUploads.value).length > 0 ||
    Object.keys(uploadedInputIds.value).length > 0 ||
    Object.keys(draftMediaMeta.value).length > 0
  ) {
    return;
  }

  const validMedia = extractValidDraftMedia(wf, chosenDraft.media);
  const nextDraftMediaSourceIds: Record<string, string> = {};
  let mergedFields: Record<string, string | number | boolean>;

  if (sourceWf.id !== wf.id) {
    const sourceValidMedia = extractValidDraftMedia(
      sourceWf,
      chosenDraft.media,
    );
    const mergedSourceFields = remapColabOnePresetPromptFieldsForLocale(
      sourceWf.fields,
      mergeColabOneWorkflowDraftFields(
        sourceWf.fields,
        chosenDraft.fields,
        colabOneLocaleCode.value,
        sourceValidMedia,
      ),
      colabOneLocaleCode.value,
    );
    mergedFields = transferColabOneDigitalHumanFields(
      sourceWf,
      wf,
      mergedSourceFields,
      colabOneLocaleCode.value,
    );
    for (const field of wf.fields) {
      if (
        (field.field_type === "image" || field.field_type === "audio") &&
        !validMedia[field.key]
      ) {
        mergedFields[field.key] =
          field.default !== undefined && field.default !== null
            ? String(field.default)
            : "";
      }
    }
    for (const key of Object.keys(validMedia)) {
      nextDraftMediaSourceIds[key] = sourceWf.id;
    }
  } else {
    mergedFields = remapColabOnePresetPromptFieldsForLocale(
      wf.fields,
      mergeColabOneWorkflowDraftFields(
        wf.fields,
        chosenDraft.fields,
        colabOneLocaleCode.value,
        validMedia,
      ),
      colabOneLocaleCode.value,
    );
  }

  if (wf.pipeline?.kind === "fashion_tryon") {
    mergedFields = applyColabOneFashionSotaDefaults(wf.fields, mergedFields);
    const restoredShots = resolveColabOneFashionPoseShotsFromValues(
      mergedFields,
      Object.keys(validMedia),
    );
    const referencedPoseSlots = new Set<string>();
    for (const shot of restoredShots) {
      if (shot.kind === "reference" || shot.kind === "pose3d") {
        referencedPoseSlots.add(shot.slot_key);
      }
    }
    for (const key of Object.keys(validMedia)) {
      const isPoseSlot =
        COLABONE_FASHION_POSE_REF_SLOT_KEYS.includes(
          key as (typeof COLABONE_FASHION_POSE_REF_SLOT_KEYS)[number],
        ) ||
        COLABONE_FASHION_POSE_3D_SLOT_KEYS.includes(
          key as (typeof COLABONE_FASHION_POSE_3D_SLOT_KEYS)[number],
        );
      if (isPoseSlot && !referencedPoseSlots.has(key)) {
        delete validMedia[key];
        const orphanSourceId = nextDraftMediaSourceIds[key] || wf.id;
        delete nextDraftMediaSourceIds[key];
        const field = wf.fields.find((f) => f.key === key);
        mergedFields[key] =
          field && field.default !== undefined && field.default !== null
            ? String(field.default)
            : "";
        void deleteColabOneWorkflowDraftMedia(orphanSourceId, key).catch(
          () => {},
        );
      }
    }
  }

  const nextUploadedNames: Record<string, string> = {};
  for (const [key, meta] of Object.entries(validMedia)) {
    nextUploadedNames[key] = meta.filename;
    mergedFields[key] = meta.filename;
  }

  draftRestoring = true;
  try {
    pediatricPose3dGuardModalOpen.value = false;
    fieldValues.value = mergedFields;
    if (
      wf.pipeline?.kind === "fashion_tryon" &&
      !(isShareMode.value && (!shareAllowGpuUse.value || shareCuExhausted.value) && shareAllowExternalApi.value)
    ) {
      fashionRunEngine.value = "colab_minimax";
    }
    draftMediaMeta.value = validMedia;
    draftMediaSourceIds.value = nextDraftMediaSourceIds;
    uploadedNames.value = nextUploadedNames;
    if (selectedTtsEngine.value) {
      reconcileVoicePresetForEngine(selectedTtsEngine.value);
    }
  } finally {
    draftRestoring = false;
  }

  const mediaKeys = Object.keys(validMedia);
  if (
    hasColabOneDraftContent(
      wf.fields,
      mergedFields,
      mediaKeys,
      colabOneLocaleCode.value,
    )
  ) {
    setDraftStatus("restored");
  }

  for (const fieldKey of mediaKeys) {
    void hydrateDraftMediaField(wf, fieldKey, loadGen);
  }

  if (wf.pipeline?.kind === "fashion_tryon") {
    void syncRestoredFashionModelAudienceFromLibrary(wf, validMedia, loadGen);
  }
}

async function syncRestoredFashionModelAudienceFromLibrary(
  wf: WorkflowTemplate,
  validMedia: Record<string, ColabOneWorkflowDraftMediaMeta>,
  loadGen: number,
): Promise<void> {
  if (isShareMode.value) return;
  const audienceField = wf.fields.find(
    (candidate) => candidate.key === "pipeline.model_audience",
  );
  if (!audienceField) return;
  const currentAudience = String(
    fieldValues.value["pipeline.model_audience"] ?? "auto",
  ).trim();
  if (currentAudience && currentAudience !== "auto") {
    return;
  }
  const modelHashes = new Set<string>();
  for (const slotKey of getColabOneFashionSlotKeys("model")) {
    const sha = String(validMedia[slotKey]?.sha256 || "")
      .trim()
      .toLowerCase();
    if (sha) modelHashes.add(sha);
  }
  if (modelHashes.size === 0) return;
  try {
    const res = await colabOneCommand<{
      models?: ColabOneFashionModelRecord[];
    }>("fashion.models.list");
    if (
      disposed ||
      loadGen !== draftLoadGen ||
      selectedWorkflowId.value !== wf.id
    ) {
      return;
    }
    const liveAudience = String(
      fieldValues.value["pipeline.model_audience"] ?? "auto",
    ).trim();
    if (liveAudience && liveAudience !== "auto") {
      return;
    }
    // Always re-read live draftMediaMeta (ignoring any slot currently being replaced/cleared)
    // so an async response can never stamp an older model's audience onto a newly uploaded photo.
    const liveModelMedia: Record<string, { sha256?: string }> = {};
    for (const slotKey of getColabOneFashionSlotKeys("model")) {
      if (pendingUploads.value[slotKey]) {
        return;
      }
      if (!String(fieldValues.value[slotKey] || "").trim()) {
        continue;
      }
      const meta = draftMediaMeta.value[slotKey];
      if (meta?.sha256) {
        liveModelMedia[slotKey] = meta;
      }
    }
    const models = Array.isArray(res?.models) ? res.models : [];
    const matchedAudience = resolveColabOneDraftAudienceFromModelLibrary(
      liveAudience,
      liveModelMedia,
      models,
      audienceField.options,
    );
    if (matchedAudience) {
      fieldValues.value = {
        ...fieldValues.value,
        "pipeline.model_audience": matchedAudience,
      };
      scheduleDraftSave(true);
    }
  } catch {
    // Non-fatal: keep 'auto' and let backend anthropometric inference handle it.
  }
}

const runButtonDisabledTooltip = computed(() => {
  if (sharePaused.value) {
    return t("workflowShare.guestPausedShort");
  }
  if (isFashionExternalApiMode.value) {
    return "";
  }
  if (isShareMode.value && !shareAllowGpuUse.value) {
    return t("workflowShare.guestGpuDisabledHint");
  }
  if (isShareMode.value && shareCuExhausted.value) {
    return t("workflowShare.guestCuExhaustedShort");
  }
  const reason = workflowQueueView.value.blockReason;
  if (reason === "not_ready") {
    if (isShareMode.value) {
      return t("workflowShare.guestOfflineBannerTitle");
    }
    return gpuStarting.value
      ? t("api.gpuStartingTooltip")
      : t("api.startGpuFirstTooltip");
  }
  if (reason === "host_auto_release") {
    return t("workflowShare.guestQueueHostAutoReleaseBlocked");
  }
  if (reason === "uploading") {
    return t("comfy.runBlockedUploading");
  }
  if (reason === "starting" || reason === "submitting") {
    return "";
  }
  if (reason === "queue_full") {
    return t("comfy.queueBlockedFull", { limit: workflowQueueLimit.value });
  }
  if (reason === "busy_legacy") {
    if (
      !isShareMode.value &&
      props.state.runtime.upgrade_available &&
      Boolean(comfyRunTask.value)
    ) {
      return t("comfy.queueBlockedUpgrade");
    }
    return t("comfy.runBlockedBusy");
  }
  if (reason === "busy_exclusive") {
    if (isShareMode.value && props.shareBusyOther) {
      return t("workflowShare.guestBusyOtherBannerTitle");
    }
    return t("comfy.runBlockedBusy");
  }
  return "";
});

function resetWorkflowEditorState(
  wf: WorkflowTemplate | undefined,
  opts?: { preserveAdvanced?: boolean },
) {
  const loadGen = ++draftLoadGen;
  const restoreGen = ++draftRestoreGen;
  ++draftSaveGen;
  cancelDraftSaveTimer();
  draftDirty = false;
  setDraftStatus("idle");
  draftMediaMeta.value = {};
  draftMediaSourceIds.value = {};
  if (!opts?.preserveAdvanced) {
    advancedExpanded.value = false;
  }
  for (const k of Object.keys(uploadGen)) {
    uploadGen[k] = (uploadGen[k] ?? 0) + 1;
  }
  uploadingFields.value = {};
  uploadingNames.value = {};
  clearAllReservedFashionSlots();
  appliedFashionModelRef.value = null;
  activeDraftWorkflow = wf;
  draftWorkflowId = wf?.id || "";
  fieldValues.value = wf
    ? defaultFieldValues(wf.fields, colabOneLocaleCode.value)
    : {};
  if (wf?.pipeline?.kind === "fashion_tryon") {
    syncFashionRunEngineFromConfig(
      String(fieldValues.value["pipeline.tryon_engine"] || "minimax_h3"),
    );
  }
  pendingUploads.value = {};
  uploadedInputIds.value = {};
  animeRunExtraInputs.value = {};
  animeRunScope.reset();
  uploadedNames.value = {};
  revokeAllLocalPreviews();
  voicePreviewTextCustomEdited.value = false;
  voicePreviewText.value = voicePreviewDefaultText.value;
  detachActiveVoicePreviewRequest();
  if (wf) {
    void restoreWorkflowDraft(wf, loadGen, restoreGen);
  }
}

function selectWorkflow(id: string) {
  if (isSubmittingAnyRun.value || hasUploadingField.value) return;
  pendingWorkflowId.value = "";
  selectedWorkflowId.value = id;
}

function openWorkflowDrawer(id: string, opts?: { preserveEngines?: boolean }) {
  if (isSubmittingAnyRun.value || hasUploadingField.value) return;
  const alreadySelected = selectedWorkflowId.value === id;
  selectWorkflow(id);
  if (!opts?.preserveEngines) {
    const targetWf = (props.state.workflows || []).find((w) => w.id === id);
    if (targetWf?.pipeline?.kind === "fashion_tryon") {
      if (alreadySelected) {
        draftRestoring = true;
        try {
          fieldValues.value = applyColabOneFashionSotaDefaults(
            targetWf.fields,
            fieldValues.value,
          );
        } finally {
          draftRestoring = false;
        }
      }
      if (
        !(
          isShareMode.value &&
          (!shareAllowGpuUse.value || shareCuExhausted.value) &&
          shareAllowExternalApi.value
        )
      ) {
        fashionRunEngine.value = "colab_minimax";
      }
    }
  }
  outputsDrawerOpen.value = false;
  paramDrawerOpen.value = true;
}

function openStudioEntryDrawer(entry: ColabOneStudioWorkflowEntry) {
  if (isSubmittingAnyRun.value || hasUploadingField.value) return;
  const targetId = entry.isGroup
    ? digitalHumanSelection.value.workflowId || entry.primary.id
    : entry.primary.id;
  openWorkflowDrawer(targetId);
}

function studioEntryShareId(entry: ColabOneStudioWorkflowEntry): string {
  return entry.isGroup ? COLABONE_DIGITAL_HUMAN_GROUP_KEY : entry.primary.id;
}

function studioEntryOutputBucketKey(entry: ColabOneStudioWorkflowEntry): string {
  const raw = entry.isGroup
    ? COLABONE_DIGITAL_HUMAN_GROUP_KEY
    : entry.key || entry.primary.id;
  if (
    raw === COLABONE_OUTPUT_WORKFLOW_FILTER_ALL ||
    raw === COLABONE_OUTPUT_WORKFLOW_FILTER_OTHER ||
    raw.startsWith("legacy:") ||
    raw.startsWith("name:") ||
    raw.startsWith("studio:")
  ) {
    return `studio:${raw}`;
  }
  return raw;
}

function studioEntryDisplayName(entry: ColabOneStudioWorkflowEntry): string {
  return entry.isGroup
    ? t("comfy.digitalHumanUnifiedName")
    : tb(entry.primary.name);
}

function openQuickShareForEntry(entry: ColabOneStudioWorkflowEntry) {
  if (!props.canShareWorkflows) return;
  deleteConfirmWorkflowId.value = "";
  emit("openShareModal", studioEntryShareId(entry));
}

function switchDigitalHumanEngine(targetWorkflowId: string) {
  if (isSubmittingAnyRun.value || hasUploadingField.value) return;
  const groupWfs = activeDigitalHumanGroup.value?.workflows || [];
  const nextWf = groupWfs.find((w) => w.id === targetWorkflowId);
  if (!nextWf) return;
  if (targetWorkflowId === selectedWorkflowId.value) return;

  preferredDigitalHumanEngineId.value = targetWorkflowId;
  writeColabOnePreferredDigitalHumanEngine(targetWorkflowId);

  const prevWf = selectedWorkflow.value;
  if (!prevWf) {
    pendingWorkflowId.value = "";
    selectedWorkflowId.value = nextWf.id;
    resetWorkflowEditorState(nextWf, { preserveAdvanced: true });
    return;
  }

  const currentMediaKeys = Array.from(
    new Set<string>([
      ...Object.keys(pendingUploads.value),
      ...Object.keys(uploadedInputIds.value),
      ...Object.keys(draftMediaMeta.value),
    ]),
  );
  const hasCurrentContent =
    currentMediaKeys.length > 0 ||
    hasColabOneDraftContent(
      prevWf.fields,
      fieldValues.value,
      currentMediaKeys,
      colabOneLocaleCode.value,
    );

  if (!hasCurrentContent) {
    if (draftDirty && draftWorkflowId === prevWf.id) {
      flushDraftSave(prevWf, { silent: true });
    }
    pendingWorkflowId.value = "";
    selectedWorkflowId.value = nextWf.id;
    resetWorkflowEditorState(nextWf, { preserveAdvanced: true });
    return;
  }

  if (draftDirty && draftWorkflowId === prevWf.id) {
    flushDraftSave(prevWf, { silent: true });
  }

  const nextValues = transferColabOneDigitalHumanFields(
    prevWf,
    nextWf,
    fieldValues.value,
    colabOneLocaleCode.value,
  );
  const nextMediaFieldMap = new Map(
    nextWf.fields
      .filter((f) => f.field_type === "image" || f.field_type === "audio")
      .map((f) => [f.key, f]),
  );
  const prevMediaFieldMap = new Map(
    prevWf.fields
      .filter((f) => f.field_type === "image" || f.field_type === "audio")
      .map((f) => [f.key, f]),
  );
  const isCompatibleMediaKey = (key: string, kind?: "image" | "audio") => {
    const nextField = nextMediaFieldMap.get(key);
    if (!nextField) return false;
    const resolvedKind =
      kind ??
      (prevMediaFieldMap.get(key)?.field_type === "audio"
        ? "audio"
        : prevMediaFieldMap.get(key)?.field_type === "image"
          ? "image"
          : undefined);
    if (resolvedKind && nextField.field_type !== resolvedKind) {
      return false;
    }
    return true;
  };

  const nextPendingUploads: Record<string, PendingUpload> = {};
  for (const [key, item] of Object.entries(pendingUploads.value)) {
    if (isCompatibleMediaKey(key, item.kind)) {
      nextPendingUploads[key] = item;
    }
  }

  const nextUploadedInputIds: Record<string, string> = {};
  for (const [key, assetId] of Object.entries(uploadedInputIds.value)) {
    if (isCompatibleMediaKey(key)) {
      nextUploadedInputIds[key] = assetId;
    }
  }

  const nextUploadedNames: Record<string, string> = {};
  for (const [key, name] of Object.entries(uploadedNames.value)) {
    if (isCompatibleMediaKey(key)) {
      nextUploadedNames[key] = name;
    }
  }

  const nextLocalPreviews: Record<string, string> = {};
  const droppedPreviewUrls: string[] = [];
  for (const [key, url] of Object.entries(localPreviews.value)) {
    if (isCompatibleMediaKey(key, "image")) {
      nextLocalPreviews[key] = url;
    } else if (url) {
      droppedPreviewUrls.push(url);
    }
  }
  if (droppedPreviewUrls.length > 0) {
    revokeBlobUrlsDeferred(droppedPreviewUrls);
  }

  const nextDraftMediaMeta: Record<string, ColabOneWorkflowDraftMediaMeta> = {};
  const nextDraftMediaSourceIds: Record<string, string> = {};
  for (const [key, meta] of Object.entries(draftMediaMeta.value)) {
    if (isCompatibleMediaKey(key, meta.kind)) {
      nextDraftMediaMeta[key] = meta;
      nextDraftMediaSourceIds[key] =
        draftMediaSourceIds.value[key] || prevWf.id;
    }
  }

  for (const [key, field] of nextMediaFieldMap.entries()) {
    if (
      nextUploadedInputIds[key] ||
      nextPendingUploads[key] ||
      nextDraftMediaMeta[key]
    ) {
      const carriedName =
        nextUploadedNames[key] ||
        nextPendingUploads[key]?.filename ||
        nextDraftMediaMeta[key]?.filename ||
        "";
      if (carriedName && !String(nextValues[key] ?? "").trim()) {
        nextValues[key] = carriedName;
      }
    } else {
      nextValues[key] =
        field.default !== undefined && field.default !== null
          ? String(field.default)
          : "";
    }
  }

  const loadGen = ++draftLoadGen;
  ++draftRestoreGen;
  const saveGen = ++draftSaveGen;
  cancelDraftSaveTimer();
  draftDirty = false;
  for (const k of Object.keys(uploadGen)) {
    uploadGen[k] = (uploadGen[k] ?? 0) + 1;
  }
  const mediaGens: Record<string, number> = {};
  for (const key of nextMediaFieldMap.keys()) {
    mediaGens[key] = uploadGen[key] ?? 0;
  }
  uploadingFields.value = {};
  uploadingNames.value = {};
  clearAllReservedFashionSlots();

  pendingWorkflowId.value = "";
  activeDraftWorkflow = nextWf;
  draftWorkflowId = nextWf.id;
  selectedWorkflowId.value = nextWf.id;
  pendingUploads.value = nextPendingUploads;
  uploadedInputIds.value = nextUploadedInputIds;
  uploadedNames.value = nextUploadedNames;
  localPreviews.value = nextLocalPreviews;
  draftMediaMeta.value = nextDraftMediaMeta;
  draftMediaSourceIds.value = nextDraftMediaSourceIds;

  draftRestoring = true;
  try {
    fieldValues.value = nextValues;
    const nextTtsEngine = resolveSelectedTtsEngine(
      nextWf,
      fieldValues.value,
      ttsEngines.value,
    );
    if (nextTtsEngine) {
      reconcileVoicePresetForEngine(nextTtsEngine);
    }
  } finally {
    draftRestoring = false;
  }

  if (
    activeVoicePreviewTaskId.value ||
    voicePreviewLookingUp.value ||
    voicePreviewSubmitting.value ||
    voicePreviewFetchingAsset.value
  ) {
    detachActiveVoicePreviewRequest();
  }

  const targetWfId = nextWf.id;
  const carriedMediaKeySet = new Set<string>();
  for (const key of nextMediaFieldMap.keys()) {
    if (nextPendingUploads[key]?.data || nextDraftMediaMeta[key]) {
      carriedMediaKeySet.add(key);
    }
  }
  const hasTransferredContent = hasColabOneDraftContent(
    nextWf.fields,
    fieldValues.value,
    Array.from(carriedMediaKeySet),
    colabOneLocaleCode.value,
  );
  if (!hasTransferredContent) {
    setDraftStatus("idle");
    return;
  }

  const fieldsEpoch = bumpDraftFieldEpoch(targetWfId);
  const fieldsToSave = sanitizeColabOneDraftFieldsForSave(nextWf.fields, {
    ...fieldValues.value,
  });
  const carriedMediaEntries: {
    key: string;
    epoch: number;
    pending?: PendingUpload;
    sourceId?: string;
    alreadyPersistedOnTarget: boolean;
  }[] = [];
  for (const key of nextMediaFieldMap.keys()) {
    const sourceId = nextDraftMediaSourceIds[key] || prevWf.id;
    const alreadyOnTarget =
      Boolean(nextDraftMediaMeta[key]) && sourceId === targetWfId;
    if (nextPendingUploads[key]?.data) {
      carriedMediaEntries.push({
        key,
        epoch: bumpDraftMediaEpoch(targetWfId, key),
        pending: { ...nextPendingUploads[key] },
        sourceId,
        alreadyPersistedOnTarget: alreadyOnTarget,
      });
    } else if (nextDraftMediaMeta[key]) {
      carriedMediaEntries.push({
        key,
        epoch: bumpDraftMediaEpoch(targetWfId, key),
        sourceId,
        alreadyPersistedOnTarget: alreadyOnTarget,
      });
    }
  }
  const staleMediaEntries = Array.from(nextMediaFieldMap.keys())
    .filter((key) => !carriedMediaKeySet.has(key))
    .map((key) => ({
      key,
      epoch: bumpDraftMediaEpoch(targetWfId, key),
    }));
  setDraftStatus("saving");

  // If an image media field was restored on `prevWf` and switched before its
  // thumbnail finished hydrating, re-hydrate preview cleanly on `nextWf`.
  for (const key of carriedMediaKeySet) {
    const meta = nextDraftMediaMeta[key];
    if (meta?.kind === "image" && !nextLocalPreviews[key]) {
      void hydrateDraftMediaField(nextWf, key, loadGen, { keepPreview: true });
    }
  }

  void enqueueDigitalHumanPersist(async () => {
    let savedFieldsOk = false;
    if (getDraftFieldEpoch(targetWfId) === fieldsEpoch) {
      try {
        const saved = await saveColabOneWorkflowDraft(targetWfId, fieldsToSave);
        savedFieldsOk = Boolean(saved);
      } catch {
        savedFieldsOk = false;
      }
    }

    for (const stale of staleMediaEntries) {
      if (getDraftMediaEpoch(targetWfId, stale.key) !== stale.epoch) {
        continue;
      }
      await deleteColabOneWorkflowDraftMedia(targetWfId, stale.key).catch(
        () => {},
      );
    }

    for (const item of carriedMediaEntries) {
      if (
        item.alreadyPersistedOnTarget ||
        getDraftMediaEpoch(targetWfId, item.key) !== item.epoch
      ) {
        continue;
      }
      try {
        let mediaToSave: {
          filename: string;
          kind: "image" | "audio";
          data: string;
          mime?: string;
        } | null = null;
        if (item.pending?.data) {
          mediaToSave = {
            filename: item.pending.filename,
            kind: item.pending.kind,
            data: item.pending.data,
          };
        } else if (item.sourceId && item.sourceId !== targetWfId) {
          const payload = await readColabOneWorkflowDraftMedia(
            item.sourceId,
            item.key,
          );
          if (getDraftMediaEpoch(targetWfId, item.key) !== item.epoch) {
            continue;
          }
          if (payload && payload.data) {
            mediaToSave = {
              filename: payload.filename,
              kind: payload.kind,
              data: payload.data,
              mime: payload.mime,
            };
          }
        }
        if (
          !mediaToSave ||
          getDraftMediaEpoch(targetWfId, item.key) !== item.epoch
        ) {
          continue;
        }
        const savedMeta = await saveColabOneWorkflowDraftMedia(
          targetWfId,
          item.key,
          {
            filename: mediaToSave.filename,
            kind: mediaToSave.kind,
            data: mediaToSave.data,
          },
        );
        if (
          disposed ||
          loadGen !== draftLoadGen ||
          selectedWorkflowId.value !== targetWfId ||
          (uploadGen[item.key] ?? 0) !== mediaGens[item.key]
        ) {
          continue;
        }
        if (savedMeta) {
          draftMediaMeta.value = {
            ...draftMediaMeta.value,
            [item.key]: savedMeta,
          };
          draftMediaSourceIds.value = {
            ...draftMediaSourceIds.value,
            [item.key]: targetWfId,
          };
          if (
            mediaToSave.kind === "image" &&
            !localPreviews.value[item.key]
          ) {
            try {
              const blob = colabOneBase64ToBlob(
                mediaToSave.data,
                savedMeta.mime || mediaToSave.mime || "image/png",
              );
              localPreviews.value[item.key] = URL.createObjectURL(blob);
            } catch {
              // Ignore preview decode failures.
            }
          }
          if (
            !uploadedInputIds.value[item.key] &&
            !pendingUploads.value[item.key]
          ) {
            pendingUploads.value[item.key] = {
              filename: savedMeta.filename,
              data: mediaToSave.data,
              kind: savedMeta.kind,
            };
          }
        }
      } catch {
        // Keep draftMediaSourceIds pointing to the original source workflow ID
        // so subsequent reads continue working without data loss.
      }
    }

    if (
      !disposed &&
      loadGen === draftLoadGen &&
      saveGen === draftSaveGen &&
      selectedWorkflowId.value === targetWfId
    ) {
      if (savedFieldsOk && hasTransferredContent) {
        setDraftStatus("saved");
      } else {
        draftStatusController.clearIfSaving();
      }
    }
  });
}

function onDigitalHumanEngineKeydown(event: KeyboardEvent, currentIdx: number) {
  if (
    isSubmittingAnyRun.value ||
    hasUploadingField.value ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey
  ) {
    return;
  }
  const list = activeDigitalHumanGroup.value?.workflows;
  if (!list || list.length < 2) return;
  let nextIdx = -1;
  if (event.key === "ArrowRight" || event.key === "ArrowDown") {
    nextIdx = (currentIdx + 1) % list.length;
  } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
    nextIdx = (currentIdx - 1 + list.length) % list.length;
  } else if (event.key === "Home") {
    nextIdx = 0;
  } else if (event.key === "End") {
    nextIdx = list.length - 1;
  } else {
    return;
  }
  event.preventDefault();
  const nextWf = list[nextIdx];
  if (!nextWf) return;
  switchDigitalHumanEngine(nextWf.id);
  const currentTarget = event.currentTarget as HTMLElement | null;
  const groupEl = currentTarget?.closest('[role="radiogroup"]');
  void nextTick(() => {
    if (
      disposed ||
      !paramDrawerOpen.value ||
      selectedWorkflowId.value !== nextWf.id
    ) {
      return;
    }
    const nextBtn = Array.from(
      groupEl?.querySelectorAll<HTMLButtonElement>('button[role="radio"]') ?? [],
    ).find((btn) => btn.dataset.engineId === nextWf.id);
    nextBtn?.focus();
  });
}

function closeParamDrawer() {
  flushDraftSave();
  paramDrawerOpen.value = false;
}

function openOutputsDrawerWithScope(
  scopedWorkflowKey = "",
  fallbackLabel = "",
) {
  flushDraftSave();
  deleteConfirmWorkflowId.value = "";
  deleteConfirmOutputId.value = "";
  outputMultiSelectMode.value = false;
  selectedOutputGroupIds.value = [];
  lastSelectedOutputGroupId.value = "";
  outputsQueueStripExpanded.value = false;
  outputsWorkflowFilterMenuOpen.value = false;
  paramDrawerOpen.value = false;
  const cleanScope =
    typeof scopedWorkflowKey === "string" ? scopedWorkflowKey.trim() : "";
  outputsWorkflowScopeKey.value = cleanScope;
  outputsWorkflowScopeFallbackLabel.value = cleanScope
    ? fallbackLabel.trim()
    : "";
  outputsWorkflowFilterKey.value = COLABONE_OUTPUT_WORKFLOW_FILTER_ALL;
  resetOutputsLocalFilters();
  outputsDrawerOpen.value = true;
}

function openOutputsDrawer() {
  openOutputsDrawerWithScope("", "");
}

function openOutputsDrawerForEntry(entry: ColabOneStudioWorkflowEntry) {
  openOutputsDrawerWithScope(
    studioEntryOutputBucketKey(entry),
    studioEntryDisplayName(entry),
  );
}

function closeOutputsDrawer() {
  outputsWorkflowFilterMenuOpen.value = false;
  outputsDrawerOpen.value = false;
}

function handleOutputsDrawerAfterOpenChange(open: boolean) {
  if (!open && !outputsDrawerOpen.value) {
    outputsWorkflowScopeKey.value = "";
    outputsWorkflowScopeFallbackLabel.value = "";
    outputsWorkflowFilterKey.value = COLABONE_OUTPUT_WORKFLOW_FILTER_ALL;
    outputsWorkflowFilterMenuOpen.value = false;
    resetOutputsLocalFilters();
  }
}

function resetOutputsLocalFilters() {
  outputsSearchQuery.value = "";
  outputsKindFilter.value = "all";
  outputsUnreadOnly.value = false;
  outputsSortKey.value = "createdAt:desc";
}

function setOutputsViewMode(mode: ColabOneOutputsViewMode) {
  const next: ColabOneOutputsViewMode = mode === "list" ? "list" : "cards";
  if (outputsViewMode.value === next) {
    saveColabOneOutputsViewMode(next);
    return;
  }
  if (next === "list") {
    clearInlineAutoplay();
    pauseOutputsDrawerMedia();
  }
  deleteConfirmOutputId.value = "";
  outputsViewMode.value = next;
  saveColabOneOutputsViewMode(next);
}

function handleOutputsViewModeChange(val: string | number) {
  setOutputsViewMode(val === "list" ? "list" : "cards");
}

function handleOutputsKindFilterChange(val: unknown) {
  if (
    val === "image" ||
    val === "video" ||
    val === "audio" ||
    val === "album"
  ) {
    outputsKindFilter.value = val;
  } else {
    outputsKindFilter.value = "all";
  }
}

function handleOutputsSortChange(val: unknown) {
  const parsed = parseColabOneOutputSortKey(
    typeof val === "string" ? val : "",
  );
  outputsSortKey.value = `${parsed.field}:${parsed.direction}` as ColabOneOutputSortKey;
}

function handleOutputsColumnSort(field: ColabOneOutputSortField) {
  outputsSortKey.value = toggleColabOneOutputColumnSort(
    outputsSortKey.value,
    field,
  );
}

function handleOutputsWorkflowFilterChange(val: unknown) {
  const next =
    typeof val === "string" && val.trim()
      ? val.trim()
      : COLABONE_OUTPUT_WORKFLOW_FILTER_ALL;
  outputsWorkflowFilterKey.value = next;
  outputsWorkflowFilterMenuOpen.value = false;
}

function revokeLocalPreview(key: string) {
  const url = localPreviews.value[key];
  if (url) {
    URL.revokeObjectURL(url);
    delete localPreviews.value[key];
  }
}

function revokeAllLocalPreviews() {
  Object.values(localPreviews.value).forEach((url) => URL.revokeObjectURL(url));
  localPreviews.value = {};
}

function pickFallbackStudioWorkflowId(list: readonly WorkflowTemplate[]): string {
  if (!list.length) return "";
  if (
    builtinDigitalHumanGroup.value &&
    isColabOneBuiltinDigitalHumanWorkflow(list[0])
  ) {
    return digitalHumanSelection.value.workflowId || list[0].id;
  }
  return list[0].id;
}

watch(
  visibleStudioWorkflows,
  (list) => {
    if (pendingWorkflowId.value) {
      if (list.some((w) => w.id === pendingWorkflowId.value)) {
        selectedWorkflowId.value = pendingWorkflowId.value;
        pendingWorkflowId.value = "";
        return;
      }
      if (selectedWorkflowId.value === pendingWorkflowId.value) {
        // Wait for the post-import snapshot sync instead of clobbering the newly imported workflow.
        return;
      }
    }

    // When the parameter drawer is already open (e.g. reusing run config from a historical output
    // of a hidden built-in workflow), keep it open across periodic polls as long as the workflow
    // still exists in the full catalog. Explicit visibility toggles are handled separately.
    if (
      paramDrawerOpen.value &&
      selectedWorkflowId.value &&
      workflows.value.some((w) => w.id === selectedWorkflowId.value)
    ) {
      return;
    }

    if (!list.length) {
      if (paramDrawerOpen.value) {
        closeStudioOverlays(false);
      }
      selectedWorkflowId.value = "";
      return;
    }

    if (!list.some((w) => w.id === selectedWorkflowId.value)) {
      if (paramDrawerOpen.value) {
        closeStudioOverlays(false);
      }
      selectedWorkflowId.value = pickFallbackStudioWorkflowId(list);
    }
  },
  { immediate: true },
);

watch(
  () => digitalHumanSelection.value.workflowId,
  (nextWorkflowId) => {
    if (
      nextWorkflowId &&
      !digitalHumanSelection.value.fromUserPreference &&
      !paramDrawerOpen.value &&
      activeDigitalHumanGroup.value &&
      selectedWorkflowId.value !== nextWorkflowId &&
      !isSubmittingAnyRun.value &&
      !hasUploadingField.value
    ) {
      selectedWorkflowId.value = nextWorkflowId;
    }
  },
);

watch(
  () => selectedWorkflow.value?.id,
  (newId, oldId) => {
    if (newId && draftWorkflowId === newId && activeDraftWorkflow?.id === newId) {
      return;
    }
    if (oldId && oldId !== newId && draftDirty && draftWorkflowId === oldId) {
      const prevWf =
        workflows.value.find((w) => w.id === oldId) ??
        (activeDraftWorkflow?.id === oldId ? activeDraftWorkflow : undefined);
      if (prevWf) {
        flushDraftSave(prevWf);
      }
    }
    modelStudioOpen.value = false;
    resetWorkflowEditorState(selectedWorkflow.value, {
      preserveAdvanced: false,
    });
  },
  { immediate: true },
);

watch(
  () => props.state.runtime.id,
  () => {
    const wf = selectedWorkflow.value;
    const fieldMap = new Map((wf?.fields || []).map((f) => [f.key, f]));
    const remoteOnlyKeys = new Set(
      Object.keys(uploadedInputIds.value).filter(
        (key) => !pendingUploads.value[key] && !draftMediaMeta.value[key],
      ),
    );
    for (const key of remoteOnlyKeys) {
      revokeLocalPreview(key);
      delete uploadedNames.value[key];
      const field = fieldMap.get(key);
      fieldValues.value[key] =
        field && field.default !== undefined && field.default !== null
          ? String(field.default)
          : "";
    }
    for (const key of Object.keys(uploadedNames.value)) {
      if (!pendingUploads.value[key] && !draftMediaMeta.value[key]) {
        revokeLocalPreview(key);
        delete uploadedNames.value[key];
      }
    }
    uploadedInputIds.value = {};
    animeRunExtraInputs.value = {};
    animeRunScope.reset();
    if (isAudioExtractWorkflow.value && fieldValues.value["pipeline.media_input_id"]) {
      fieldValues.value["pipeline.media_input_id"] = "";
    }
    if (wf) {
      pruneFashionPhotoRoles(wf, { persist: false });
      const loadGen = draftLoadGen;
      for (const key of Object.keys(draftMediaMeta.value)) {
        if (!pendingUploads.value[key] && !uploadingFields.value[key]) {
          void hydrateDraftMediaField(wf, key, loadGen, { keepPreview: true });
        }
      }
    }
    abortAllOutputFetches();
    failedOutputs.value = {};
    streamFallbackToBlob.value = {};
    exportedDriveOutputs.value = {};
    const staleUrls = Object.values(blobUrls.value);
    blobUrls.value = {};
    if (isShareMode.value) {
      streamUrls.value = {};
      bufferingStreams.value = {};
    }
    revokeBlobUrlsDeferred(staleUrls);
    if (detachedVoicePreviewTaskIds.size > 0) {
      detachedVoicePreviewTaskIds.clear();
      detachedVoicePreviewVersion.value += 1;
    }
    resetVoicePreviewTaskTracking();
    ++voicePrefetchGen;
    voicePreviewPrefetchStarting.value = false;
    prefetchPullQueue.length = 0;
    prefetchPendingPreviewIds.clear();
    activePrefetchJobId.value = "";
    activePrefetchJobScopeKey.value = "";
    readyVoicePresetMap.value = {};
    revokeAllVoicePreviewUrls(true);
    if (paramDrawerOpen.value && currentVoicePrefetchScopeKey.value) {
      void refreshLocalReadyVoicePresets();
    }
  },
);

function fieldInputId(field: WorkflowField): string {
  return `comfy-field-${field.key.replace(/[^a-zA-Z0-9_-]/g, "_")}`;
}

function resetFields() {
  if (
    !selectedWorkflow.value ||
    isSubmittingAnyRun.value ||
    hasUploadingField.value
  ) {
    return;
  }
  const wf = selectedWorkflow.value;
  ++draftLoadGen;
  ++draftRestoreGen;
  ++draftSaveGen;
  cancelDraftSaveTimer();
  draftDirty = false;
  setDraftStatus("idle");
  draftMediaMeta.value = {};
  draftMediaSourceIds.value = {};
  for (const k of Object.keys(uploadGen)) {
    uploadGen[k] = (uploadGen[k] ?? 0) + 1;
  }
  uploadingFields.value = {};
  uploadingNames.value = {};
  clearAllReservedFashionSlots();
  appliedFashionModelRef.value = null;
  if (wf.pipeline?.kind === "audio_extract") {
    audioExtractUploading.value = false;
    audioExtractResetSeq.value += 1;
    audioExtractStudioRef.value?.reset?.();
  }
  fieldValues.value = defaultFieldValues(wf.fields, colabOneLocaleCode.value);
  if (wf.pipeline?.kind === "fashion_tryon") {
    syncFashionRunEngineFromConfig(
      String(fieldValues.value["pipeline.tryon_engine"] || "minimax_h3"),
    );
  }
  pendingUploads.value = {};
  uploadedInputIds.value = {};
  animeRunExtraInputs.value = {};
  animeRunScope.reset();
  uploadedNames.value = {};
  revokeAllLocalPreviews();
  voicePreviewTextCustomEdited.value = false;
  voicePreviewText.value = voicePreviewDefaultText.value;
  detachActiveVoicePreviewRequest();
  const captureWorkflowClearEpochs = (targetWf: WorkflowTemplate) => {
    const fieldEpoch = bumpDraftFieldEpoch(targetWf.id);
    const mediaEpochs: { key: string; epoch: number }[] = [];
    for (const field of targetWf.fields) {
      if (field.field_type === "image" || field.field_type === "audio") {
        mediaEpochs.push({
          key: field.key,
          epoch: bumpDraftMediaEpoch(targetWf.id, field.key),
        });
      }
    }
    return { id: targetWf.id, fieldEpoch, mediaEpochs };
  };
  const isClearTargetFresh = (target: {
    id: string;
    fieldEpoch: number;
    mediaEpochs: { key: string; epoch: number }[];
  }) =>
    getDraftFieldEpoch(target.id) === target.fieldEpoch &&
    target.mediaEpochs.every(
      ({ key, epoch }) => getDraftMediaEpoch(target.id, key) === epoch,
    );
  const primaryClearTarget = captureWorkflowClearEpochs(wf);
  const siblingClearTargets: {
    id: string;
    fieldEpoch: number;
    mediaEpochs: { key: string; epoch: number }[];
  }[] = [];
  if (activeDigitalHumanGroup.value) {
    for (const sibling of activeDigitalHumanGroup.value.workflows) {
      if (sibling.id !== wf.id) {
        siblingClearTargets.push(captureWorkflowClearEpochs(sibling));
      }
    }
  }
  const clearTask = async () => {
    for (const siblingTarget of siblingClearTargets) {
      if (!isClearTargetFresh(siblingTarget)) {
        continue;
      }
      await clearColabOneWorkflowDraft(siblingTarget.id).catch(() => {});
    }
    if (!isClearTargetFresh(primaryClearTarget)) {
      return;
    }
    await clearColabOneWorkflowDraft(primaryClearTarget.id);
  };
  const clearPromise = isColabOneBuiltinDigitalHumanWorkflow(wf)
    ? enqueueDigitalHumanPersist(clearTask)
    : clearTask();
  void clearPromise.catch((err) => {
    if (!disposed && selectedWorkflowId.value === wf.id) {
      reportError(
        t("comfy.errSaveDraft", { detail: formatDraftErrorDetail(err) }),
      );
    }
  });
  setNoticeKey("comfy.noticeResetDefaults");
}

const MAX_IMAGE_INPUT_BYTES = 16 * 1024 ** 2;
const MAX_AUDIO_INPUT_BYTES = 64 * 1024 ** 2;
const IMAGE_EXT_RE = /[^/\\]\.(png|jpe?g|webp)$/i;
const AUDIO_EXT_RE = /[^/\\]\.(wav|mp3|flac|ogg|m4a)$/i;

interface ColabOneMediaUploadResult {
  ok: boolean;
  uploaded?: boolean;
  staged?: boolean;
  error?: string;
}

function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const idx = result.indexOf(",");
      resolve(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.onerror = () => reject(new Error(t("comfy.errReadLocalFile")));
    reader.readAsDataURL(file);
  });
}

async function handleMediaFile(
  field: WorkflowField,
  file: File,
  opts?: {
    silentNotice?: boolean;
    uploadBeforeCommit?: boolean;
    localOnly?: boolean;
    preparedData?: string;
  },
): Promise<ColabOneMediaUploadResult> {
  if (isSubmittingAnyRun.value || uploadingFields.value[field.key]) {
    return { ok: false };
  }
  const kind: "image" | "audio" =
    field.field_type === "audio" ? "audio" : "image";
  const isImageOk = IMAGE_EXT_RE.test(file.name);
  const isAudioOk = AUDIO_EXT_RE.test(file.name);
  if ((kind === "image" && !isImageOk) || (kind === "audio" && !isAudioOk)) {
    const errMsg = t(
      kind === "audio"
        ? "comfy.errUnsupportedAudioFormat"
        : "comfy.errUnsupportedImageFormat",
    );
    if (!opts?.silentNotice) {
      reportError(errMsg);
    }
    return { ok: false, error: errMsg };
  }
  if (file.size <= 0) {
    const errMsg = t("comfy.errEmptyFile");
    if (!opts?.silentNotice) {
      reportError(errMsg);
    }
    return { ok: false, error: errMsg };
  }
  const maxBytes =
    kind === "audio" ? MAX_AUDIO_INPUT_BYTES : MAX_IMAGE_INPUT_BYTES;
  if (file.size > maxBytes) {
    const errMsg = t(
      kind === "audio" ? "comfy.errAudioTooLarge" : "comfy.errImageTooLarge",
    );
    if (!opts?.silentNotice) {
      reportError(errMsg);
    }
    return { ok: false, error: errMsg };
  }

  const gen = (uploadGen[field.key] = (uploadGen[field.key] ?? 0) + 1);
  ++draftRestoreGen;
  const loadGen = draftLoadGen;
  const targetWorkflowId = selectedWorkflowId.value;
  const targetWf = selectedWorkflow.value;
  uploadingFields.value = { ...uploadingFields.value, [field.key]: true };
  uploadingNames.value = { ...uploadingNames.value, [field.key]: file.name };
  if (
    field.key === "pipeline.voice_ref_audio" ||
    field.key === "pipeline.emotion_ref_audio"
  ) {
    detachActiveVoicePreviewRequest();
  }
  let nextPreviewUrl = "";
  try {
    const data = opts?.preparedData ?? (await readFileAsBase64(file));
    if (
      disposed ||
      loadGen !== draftLoadGen ||
      uploadGen[field.key] !== gen ||
      selectedWorkflowId.value !== targetWorkflowId
    ) {
      return { ok: false };
    }
    if (kind === "image" && isImageOk) {
      nextPreviewUrl = URL.createObjectURL(file);
    }

    // Persist media into local workflow draft (or defer until remote upload succeeds
    // when atomically replacing an occupied slot online so failures never split-brain).
    const isBuiltinDh = targetWf
      ? isColabOneBuiltinDigitalHumanWorkflow(targetWf)
      : false;
    // Freeze online decision at entry for uploadBeforeCommit so gpuReady flipping false->true
    // mid-disk-save cannot trigger an unguarded remote upload after local state was overwritten.
    const localOnly = opts?.localOnly || isFashionExternalApiMode.value;
    const gpuReadyAtStart = gpuReady.value && !localOnly;
    const deferLocalCommit =
      Boolean(opts?.uploadBeforeCommit) && gpuReadyAtStart;
    let savedDraftMeta: ColabOneWorkflowDraftMediaMeta | null = null;
    let draftSaveErr: unknown = null;
    const persistDraftMediaNow = async () => {
      if (!targetWorkflowId) return;
      const mediaEpoch = bumpDraftMediaEpoch(targetWorkflowId, field.key);
      const saveMediaTask = async () => {
        if (getDraftMediaEpoch(targetWorkflowId, field.key) !== mediaEpoch) {
          return null;
        }
        return await saveColabOneWorkflowDraftMedia(
          targetWorkflowId,
          field.key,
          { filename: file.name, kind, data },
        );
      };
      try {
        savedDraftMeta = isBuiltinDh
          ? await enqueueDigitalHumanPersist(saveMediaTask)
          : await saveMediaTask();
      } catch (draftErr) {
        draftSaveErr = draftErr;
      }
    };
    const commitSavedDraftStage = (meta: ColabOneWorkflowDraftMediaMeta) => {
      const stagedName = meta.filename || file.name;
      draftMediaMeta.value = {
        ...draftMediaMeta.value,
        [field.key]: meta,
      };
      delete draftMediaSourceIds.value[field.key];
      revokeLocalPreview(field.key);
      if (nextPreviewUrl) {
        localPreviews.value[field.key] = nextPreviewUrl;
        nextPreviewUrl = "";
      }
      pendingUploads.value[field.key] = {
        filename: stagedName,
        data,
        kind,
      };
      delete uploadedInputIds.value[field.key];
      fieldValues.value[field.key] = stagedName;
      uploadedNames.value[field.key] = stagedName;
      setDraftStatus("saved");
      draftDirty = true;
      flushDraftSave(targetWf);
    };

    if (!deferLocalCommit) {
      await persistDraftMediaNow();
      if (
        disposed ||
        loadGen !== draftLoadGen ||
        uploadGen[field.key] !== gen ||
        selectedWorkflowId.value !== targetWorkflowId
      ) {
        if (nextPreviewUrl) URL.revokeObjectURL(nextPreviewUrl);
        return { ok: false };
      }
      if (savedDraftMeta) {
        commitSavedDraftStage(savedDraftMeta);
      }
    }

    const resolveEffectiveFilename = () => savedDraftMeta?.filename || file.name;
    const resolveDraftErrText = () =>
      draftSaveErr
        ? t("comfy.errSaveDraft", {
            detail: formatDraftErrorDetail(draftSaveErr),
          })
        : undefined;

    const attemptOnlineUpload =
      !localOnly &&
      (opts?.uploadBeforeCommit ? gpuReadyAtStart : gpuReady.value);
    let shouldStageOffline = !attemptOnlineUpload;
    if (attemptOnlineUpload) {
      const uploadRuntimeId = props.state.runtime.id;
      const uploadFilename = resolveEffectiveFilename();
      const res = await colabOneCommand("comfyui.input.upload", {
        filename: uploadFilename,
        data,
      });
      if (
        disposed ||
        loadGen !== draftLoadGen ||
        uploadGen[field.key] !== gen ||
        selectedWorkflowId.value !== targetWorkflowId
      ) {
        if (nextPreviewUrl) URL.revokeObjectURL(nextPreviewUrl);
        return { ok: false };
      }
      if (props.state.runtime.id !== uploadRuntimeId) {
        if (!savedDraftMeta) {
          if (!gpuReady.value) {
            if (deferLocalCommit) {
              await persistDraftMediaNow();
              if (
                disposed ||
                loadGen !== draftLoadGen ||
                uploadGen[field.key] !== gen ||
                selectedWorkflowId.value !== targetWorkflowId
              ) {
                if (nextPreviewUrl) URL.revokeObjectURL(nextPreviewUrl);
                return { ok: false };
              }
              if (savedDraftMeta) {
                commitSavedDraftStage(savedDraftMeta);
              }
            }
            // Runtime went offline mid-upload (e.g. Guest Share Mode with no local
            // draft media): stage into pendingUploads with its local preview instead
            // of discarding the photo silently.
            shouldStageOffline = true;
          } else {
            if (nextPreviewUrl) URL.revokeObjectURL(nextPreviewUrl);
            const interruptedErr = t("comfy.errUploadNamedFailed", {
              name: uploadFilename,
            });
            if (!opts?.silentNotice) {
              reportError(interruptedErr);
            }
            return { ok: false, error: interruptedErr };
          }
        } else {
          // Local draft media already staged pendingUploads & preview cleanly.
          if (nextPreviewUrl) URL.revokeObjectURL(nextPreviewUrl);
          shouldStageOffline = true;
        }
      } else {
        const assetId = typeof res?.id === "string" ? res.id : "";
        if (!assetId) {
          throw new Error(t("comfy.errUploadNoId"));
        }
        let runtimeChangedAfterDraftSave = false;
        if (deferLocalCommit) {
          await persistDraftMediaNow();
          if (
            disposed ||
            loadGen !== draftLoadGen ||
            uploadGen[field.key] !== gen ||
            selectedWorkflowId.value !== targetWorkflowId
          ) {
            if (nextPreviewUrl) URL.revokeObjectURL(nextPreviewUrl);
            return { ok: false };
          }
          if (props.state.runtime.id !== uploadRuntimeId) {
            runtimeChangedAfterDraftSave = true;
            if (savedDraftMeta) {
              // Disk draft now holds the new PNG; commit it cleanly as staged so
              // pose_shots stays atomic with disk media and re-uploads on run.
              commitSavedDraftStage(savedDraftMeta);
              shouldStageOffline = true;
            } else if (!gpuReady.value) {
              shouldStageOffline = true;
            } else {
              if (nextPreviewUrl) URL.revokeObjectURL(nextPreviewUrl);
              const interruptedErr = t("comfy.errUploadNamedFailed", {
                name: uploadFilename,
              });
              if (!opts?.silentNotice) {
                reportError(interruptedErr);
              }
              return { ok: false, error: interruptedErr };
            }
          } else if (savedDraftMeta) {
            draftMediaMeta.value = {
              ...draftMediaMeta.value,
              [field.key]: savedDraftMeta,
            };
            delete draftMediaSourceIds.value[field.key];
            setDraftStatus("saved");
          }
        }
        if (!runtimeChangedAfterDraftSave) {
          const effectiveFilename = resolveEffectiveFilename();
          const draftErrText = resolveDraftErrText();
          if (!savedDraftMeta && draftMediaMeta.value[field.key]) {
            const nextMeta = { ...draftMediaMeta.value };
            delete nextMeta[field.key];
            draftMediaMeta.value = nextMeta;
            delete draftMediaSourceIds.value[field.key];
            if (targetWorkflowId) {
              const delEpoch = bumpDraftMediaEpoch(targetWorkflowId, field.key);
              const delTask = async () => {
                if (getDraftMediaEpoch(targetWorkflowId, field.key) !== delEpoch) {
                  return;
                }
                await deleteColabOneWorkflowDraftMedia(
                  targetWorkflowId,
                  field.key,
                );
              };
              void (isBuiltinDh
                ? enqueueDigitalHumanPersist(delTask)
                : delTask()
              ).catch(() => {});
            }
          }
          if (nextPreviewUrl) {
            revokeLocalPreview(field.key);
            localPreviews.value[field.key] = nextPreviewUrl;
            nextPreviewUrl = "";
          }
          uploadedInputIds.value[field.key] = assetId;
          const nextFieldVal = res?.filename || effectiveFilename;
          const fieldChanged = fieldValues.value[field.key] !== nextFieldVal;
          fieldValues.value[field.key] = nextFieldVal;
          uploadedNames.value[field.key] = effectiveFilename;
          delete pendingUploads.value[field.key];
          if (fieldChanged || !savedDraftMeta || deferLocalCommit) {
            draftDirty = true;
            flushDraftSave(targetWf);
          }
          if (!opts?.silentNotice) {
            if (draftErrText) {
              emit(
                "notify",
                t("comfy.noticeUploadedRemote", { name: effectiveFilename }),
                "success",
              );
              reportError(draftErrText);
            } else {
              setNoticeKey("comfy.noticeUploadedRemote", {
                name: effectiveFilename,
              });
            }
          }
          return { ok: true, uploaded: true, error: draftErrText };
        }
      }
    }

    if (shouldStageOffline) {
      const effectiveFilename = resolveEffectiveFilename();
      const draftErrText = resolveDraftErrText();
      if (!savedDraftMeta) {
        if (draftMediaMeta.value[field.key]) {
          const nextMeta = { ...draftMediaMeta.value };
          delete nextMeta[field.key];
          draftMediaMeta.value = nextMeta;
          delete draftMediaSourceIds.value[field.key];
          if (targetWorkflowId) {
            const delEpoch = bumpDraftMediaEpoch(targetWorkflowId, field.key);
            const delTask = async () => {
              if (getDraftMediaEpoch(targetWorkflowId, field.key) !== delEpoch) {
                return;
              }
              await deleteColabOneWorkflowDraftMedia(
                targetWorkflowId,
                field.key,
              );
            };
            void (isBuiltinDh
              ? enqueueDigitalHumanPersist(delTask)
              : delTask()
            ).catch(() => {});
          }
        }
        revokeLocalPreview(field.key);
        if (nextPreviewUrl) {
          localPreviews.value[field.key] = nextPreviewUrl;
          nextPreviewUrl = "";
        }
        pendingUploads.value[field.key] = {
          filename: effectiveFilename,
          data,
          kind,
        };
        delete uploadedInputIds.value[field.key];
        fieldValues.value[field.key] = effectiveFilename;
        uploadedNames.value[field.key] = effectiveFilename;
        draftDirty = true;
        flushDraftSave(targetWf);
      }
      if (!opts?.silentNotice) {
        if (draftErrText) {
          emit(
            "notify",
            t("comfy.noticeStagedUpload", { name: effectiveFilename }),
            "info",
          );
          reportError(draftErrText);
        } else {
          setNoticeKey("comfy.noticeStagedUpload", { name: effectiveFilename });
        }
      }
      return { ok: true, staged: true, error: draftErrText };
    }
    return { ok: false };
  } catch (e) {
    if (nextPreviewUrl) URL.revokeObjectURL(nextPreviewUrl);
    const errMsg = formatDraftErrorDetail(e) || String(e);
    if (!disposed && uploadGen[field.key] === gen) {
      if (!opts?.silentNotice) {
        reportError(e);
      }
    }
    return { ok: false, error: errMsg };
  } finally {
    if (uploadGen[field.key] === gen) {
      const next = { ...uploadingFields.value };
      delete next[field.key];
      uploadingFields.value = next;
      const nextNames = { ...uploadingNames.value };
      delete nextNames[field.key];
      uploadingNames.value = nextNames;
      if (
        !disposed &&
        loadGen === draftLoadGen &&
        selectedWorkflowId.value === targetWorkflowId &&
        targetWf &&
        draftMediaMeta.value[field.key] &&
        !uploadedInputIds.value[field.key] &&
        !pendingUploads.value[field.key]
      ) {
        void hydrateDraftMediaField(targetWf, field.key, loadGen, {
          keepPreview: true,
        });
      }
    }
  }
}

function clearMediaField(field: WorkflowField) {
  if (isSubmittingAnyRun.value || uploadingFields.value[field.key]) {
    return;
  }
  ++draftRestoreGen;
  uploadGen[field.key] = (uploadGen[field.key] ?? 0) + 1;
  if (
    field.key === "pipeline.voice_ref_audio" ||
    field.key === "pipeline.emotion_ref_audio"
  ) {
    detachActiveVoicePreviewRequest();
  }
  delete pendingUploads.value[field.key];
  delete uploadedInputIds.value[field.key];
  delete uploadedNames.value[field.key];
  revokeLocalPreview(field.key);
  const prevSourceWfId = draftMediaSourceIds.value[field.key];
  delete draftMediaSourceIds.value[field.key];
  if (draftMediaMeta.value[field.key]) {
    const nextMeta = { ...draftMediaMeta.value };
    delete nextMeta[field.key];
    draftMediaMeta.value = nextMeta;
  }
  fieldValues.value[field.key] =
    field.default !== undefined && field.default !== null
      ? String(field.default)
      : "";
  const wf = selectedWorkflow.value;
  const wfId = wf?.id || draftWorkflowId;
  if (wfId) {
    const primaryEpoch = bumpDraftMediaEpoch(wfId, field.key);
    const loadGen = draftLoadGen;
    const extraDeleteIds = new Set<string>();
    if (prevSourceWfId && prevSourceWfId !== wfId) {
      extraDeleteIds.add(prevSourceWfId);
    }
    if (activeDigitalHumanGroup.value) {
      for (const sibling of activeDigitalHumanGroup.value.workflows) {
        if (sibling.id !== wfId) {
          extraDeleteIds.add(sibling.id);
        }
      }
    }
    const extraDeleteEntries = Array.from(extraDeleteIds).map((extraId) => ({
      id: extraId,
      epoch: bumpDraftMediaEpoch(extraId, field.key),
    }));
    if (wf && isColabOneBuiltinDigitalHumanWorkflow(wf)) {
      void enqueueDigitalHumanPersist(async () => {
        for (const { id: extraId, epoch } of extraDeleteEntries) {
          if (getDraftMediaEpoch(extraId, field.key) !== epoch) {
            continue;
          }
          await deleteColabOneWorkflowDraftMedia(extraId, field.key).catch(
            () => {},
          );
        }
        if (getDraftMediaEpoch(wfId, field.key) !== primaryEpoch) {
          return;
        }
        await deleteColabOneWorkflowDraftMedia(wfId, field.key);
      }).catch((err) => {
        if (
          !disposed &&
          loadGen === draftLoadGen &&
          selectedWorkflowId.value === wfId
        ) {
          reportError(
            t("comfy.errSaveDraft", { detail: formatDraftErrorDetail(err) }),
          );
        }
      });
    } else {
      void (async () => {
        if (getDraftMediaEpoch(wfId, field.key) !== primaryEpoch) {
          return;
        }
        await deleteColabOneWorkflowDraftMedia(wfId, field.key);
      })().catch((err) => {
        if (
          !disposed &&
          loadGen === draftLoadGen &&
          selectedWorkflowId.value === wfId
        ) {
          reportError(
            t("comfy.errSaveDraft", { detail: formatDraftErrorDetail(err) }),
          );
        }
      });
      for (const { id: extraId, epoch } of extraDeleteEntries) {
        void (async () => {
          if (getDraftMediaEpoch(extraId, field.key) !== epoch) {
            return;
          }
          await deleteColabOneWorkflowDraftMedia(extraId, field.key);
        })().catch(() => {});
      }
    }
    draftDirty = true;
    flushDraftSave(wf);
  }
}

// Import modal
const MAX_IMPORT_JSON_BYTES = 2 * 1024 * 1024;
const importOpen = ref(false);
const importName = ref("");
const importDescription = ref("");
const importRaw = ref("");
const importing = ref(false);
const importDragging = ref(false);
const importFileInput = ref<HTMLInputElement | null>(null);

const importValidation = computed(() =>
  importRaw.value.trim() ? parseWorkflowImportJSON(importRaw.value) : null,
);
const importNodeCount = computed(() =>
  importValidation.value && importValidation.value.ok
    ? Object.keys(importValidation.value.workflow).length
    : 0,
);
const canSubmitImport = computed(
  () =>
    !importing.value &&
    !!importName.value.trim() &&
    !!importValidation.value?.ok,
);

function openImportModal() {
  if (isShareMode.value) return;
  flushDraftSave();
  paramDrawerOpen.value = false;
  outputsDrawerOpen.value = false;
  importOpen.value = true;
}

function closeImportModal() {
  if (importing.value) return;
  importOpen.value = false;
  importDragging.value = false;
}

function onImportDragLeave(event: DragEvent) {
  const current = event.currentTarget as HTMLElement | null;
  const related = event.relatedTarget as Node | null;
  if (current && related && current.contains(related)) {
    return;
  }
  importDragging.value = false;
}

async function readImportFile(file: File) {
  if (file.size > MAX_IMPORT_JSON_BYTES) {
    reportError(t("comfy.errImportTooLarge"));
    return;
  }
  try {
    const text = await file.text();
    importRaw.value = text;
    if (!importName.value.trim()) {
      importName.value = file.name.replace(/\.json$/i, "");
    }
  } catch (e) {
    reportError(e);
  }
}

async function onImportFileChange(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  await readImportFile(file);
}

async function onImportFileDrop(event: DragEvent) {
  importDragging.value = false;
  if (importing.value) return;
  const file = event.dataTransfer?.files?.[0];
  if (!file) return;
  await readImportFile(file);
}

async function submitImport() {
  if (isShareMode.value) return;
  if (!canSubmitImport.value || !importValidation.value?.ok) return;
  importing.value = true;
  try {
    const res = await colabOneCommand("comfyui.workflow.import", {
      name: importName.value.trim(),
      description: importDescription.value.trim(),
      workflow: importValidation.value.workflow,
    });
    const createdId = res?.id || res?.workflow?.id;
    if (typeof createdId === "string" && createdId) {
      pendingWorkflowId.value = createdId;
      selectedWorkflowId.value = createdId;
    }
    importOpen.value = false;
    importName.value = "";
    importDescription.value = "";
    importRaw.value = "";
    outputsDrawerOpen.value = false;
    paramDrawerOpen.value = true;
    emit("sync");
    setNoticeKey("comfy.noticeImported");
  } catch (e) {
    reportError(e);
  } finally {
    importing.value = false;
  }
}

async function deleteWorkflow(entry: ColabOneStudioWorkflowEntry) {
  if (isShareMode.value) return;
  const target = entry.primary;
  busy.value = true;
  try {
    await colabOneCommand("comfyui.workflow.delete", { id: target.id });
    setWorkflowPinned(entry.key, false);
    if (draftWorkflowId === target.id) {
      ++draftLoadGen;
      ++draftRestoreGen;
      ++draftSaveGen;
      cancelDraftSaveTimer();
      draftDirty = false;
      setDraftStatus("idle");
      draftMediaMeta.value = {};
      draftMediaSourceIds.value = {};
    }
    bumpDraftFieldEpoch(target.id);
    for (const field of target.fields || []) {
      if (field.field_type === "image" || field.field_type === "audio") {
        bumpDraftMediaEpoch(target.id, field.key);
      }
    }
    void clearColabOneWorkflowDraft(target.id).catch(() => {});
    if (selectedWorkflowId.value === target.id) {
      paramDrawerOpen.value = false;
    }
    emit("sync");
    setNoticeKey("comfy.noticeDeletedWorkflow", { name: tb(target.name) });
  } catch (e) {
    reportError(e);
  } finally {
    busy.value = false;
  }
}

// Engine lifecycle actions
async function actEngine(
  action: string,
  payload: Record<string, unknown> = {},
  successNoticeKey?: Parameters<typeof t>[0],
) {
  busy.value = true;
  try {
    await colabOneCommand(action, payload);
    emit("sync");
    if (successNoticeKey) setNoticeKey(successNoticeKey);
    return true;
  } catch (e) {
    reportError(e);
    return false;
  } finally {
    busy.value = false;
  }
}

async function startComfy() {
  if (!gpuReady.value) return;
  await actEngine("comfyui.start", {}, "comfy.noticeStartingEngine");
}

async function freeComfyVram() {
  if (isShareMode.value) return;
  await actEngine("comfyui.free", {}, "comfy.noticeFreeVram");
}

async function stopComfy() {
  if (isShareMode.value) return;
  await actEngine("comfyui.stop", {}, "comfy.noticeStoppingEngine");
}

const cancellingTaskId = ref<string | null>(null);
const clearingQueue = ref(false);
const hostTaskQueueExpanded = ref(false);
const outputsQueueStripExpanded = ref(false);
const drawerQueuePopoverOpen = ref(false);

watch(
  [
    () => queuedWorkflowTasks.value.length,
    () => Boolean(comfyRunTask.value),
    () => workflowQueueSupported.value,
  ] as const,
  ([count, hasRunning, supported]) => {
    if (count === 0) {
      hostTaskQueueExpanded.value = false;
      outputsQueueStripExpanded.value = false;
    }
    if (!supported || (count === 0 && !hasRunning)) {
      drawerQueuePopoverOpen.value = false;
    }
  },
);

async function cancelTaskById(taskId: string) {
  const tid = String(taskId || "").trim();
  if (!tid || cancellingTaskId.value !== null || clearingQueue.value) return;
  const wasQueued = queuedWorkflowTasks.value.some((item) => item.id === tid);
  cancellingTaskId.value = tid;
  try {
    await colabOneCommand("task.cancel", { id: tid });
    emit("sync");
    setNoticeKey(
      wasQueued ? "comfy.noticeQueueRemoved" : "comfy.noticeCancelRequested",
    );
  } catch (e) {
    reportError(e);
  } finally {
    if (cancellingTaskId.value === tid) {
      cancellingTaskId.value = null;
    }
  }
}

async function clearWaitingQueue() {
  if (clearingQueue.value || cancellingTaskId.value !== null) return;
  if (queuedWorkflowTasks.value.length === 0) return;
  clearingQueue.value = true;
  try {
    await colabOneCommand("comfyui.queue.clear", {});
    emit("sync");
    setNoticeKey("comfy.noticeQueueCleared");
    drawerQueuePopoverOpen.value = false;
    outputsQueueStripExpanded.value = false;
    hostTaskQueueExpanded.value = false;
  } catch (e) {
    reportError(e);
  } finally {
    clearingQueue.value = false;
  }
}

async function cancelActiveTask() {
  const currentTask = comfyTask.value;
  if (!currentTask) return;
  await cancelTaskById(currentTask.id);
}

async function runWorkflow() {
  await executeWorkflowRun(false);
}

async function executeWorkflowRun(skipPediatricPose3dGuard: boolean) {
  if (
    isAnimeDramaWorkflow.value &&
    fieldValues.value["pipeline.work_mode"] === "storyboard" &&
    !animeRunScope.matches(
      props.state.runtime.id,
      selectedWorkflowId.value,
      fieldValues.value["pipeline.episode_json"],
    )
  ) {
    reportError(t("comfy.oneShotAnimeStoryboardUnsupported"));
    return;
  }
  if (!canSubmitWorkflowRun.value) {
    return;
  }
  if (isFashionExternalApiMode.value) {
    const canShowExternalGuard =
      !skipPediatricPose3dGuard &&
      mismatchedAdultPose3dShots.value.length > 0 &&
      selectedFashionApiConfigured.value &&
      fashionModelPhotoItems.value.length > 0 &&
      fashionGarmentPhotoItems.value.length > 0 &&
      fashionPoseShots.value.length > 0;
    if (canShowExternalGuard) {
      pendingPose3dGuardMode.value = "normal";
      pediatricPose3dGuardModalOpen.value = true;
      return;
    }
    await runFashionTryOnExternalAPI();
    return;
  }
  if (!gpuReady.value || comfyStarting.value) return;
  if (
    workflowNeedsComfyServer.value &&
    !comfyRunning.value &&
    !willEnqueueOnSubmit.value
  ) {
    await startComfy();
    return;
  }
  if (!selectedWorkflow.value) {
    return;
  }
  const willEnqueueBeforeSubmit = willEnqueueOnSubmit.value;
  mobileAutoReleasePopoverOpen.value = false;
  drawerQueuePopoverOpen.value = false;
  presetsPopoverOpen.value = false;
  deletePresetConfirmId.value = "";
  cancelVoicePreviewPrefetch();

  const wf = selectedWorkflow.value;
  const missing = missingRequiredWorkflowFields(
    wf,
    fieldValues.value,
    uploadedInputIds.value,
    { ...draftMediaMeta.value, ...pendingUploads.value },
  );
  if (missing.length > 0) {
    const firstMissing = missing[0];
    const rawMissingLabel = tb(firstMissing.label);
    const missingLabel =
      rawMissingLabel
        .replace(
          /\s*(?:[（(]\s*(?:可选|可選|選填|任意|선택|optional)\s*[）)])\s*$/i,
          "",
        )
        .trim() || rawMissingLabel;
    reportError(t("comfy.requiredFieldHint", { label: missingLabel }));
    const isInAdvanced = fieldPartitions.value.advanced.some(
      (f) => f.key === firstMissing.key,
    );
    if (isInAdvanced && !advancedExpanded.value) {
      advancedExpanded.value = true;
    }
    await nextTick();
    if (!disposed) {
      const targetEl = document.getElementById(fieldInputId(firstMissing));
      if (targetEl) {
        const prefersReducedMotion = isColabOneReducedMotion();
        (targetEl.closest(".co-comfy-field") || targetEl).scrollIntoView?.({
          behavior: prefersReducedMotion ? "auto" : "smooth",
          block: "center",
        });
        targetEl.focus();
      }
    }
    return;
  }

  if (
    isColabOneFashionCustomPosesEmpty(
      wf,
      fieldValues.value,
      settledPoseMediaSlotKeys(),
    )
  ) {
    reportError(t("comfy.fashionPoseEmptyError"));
    await nextTick();
    if (!disposed) {
      const targetEl = document.getElementById("co-fashion-pose-studio");
      if (targetEl) {
        const prefersReducedMotion = isColabOneReducedMotion();
        targetEl.scrollIntoView?.({
          behavior: prefersReducedMotion ? "auto" : "smooth",
          block: "center",
        });
        targetEl.focus();
      }
    }
    return;
  }

  if (!skipPediatricPose3dGuard && mismatchedAdultPose3dShots.value.length > 0) {
    pendingPose3dGuardMode.value = "normal";
    pediatricPose3dGuardModalOpen.value = true;
    return;
  }

  if (isAudioExtractWorkflow.value) {
    if (audioExtractStudioRef.value) {
      const clipCheck = audioExtractStudioRef.value.validateClipRange();
      if (!clipCheck.valid) {
        reportError(clipCheck.error);
        return;
      }
    }
    const hasAudioExtractMedia = Boolean(
      audioExtractStudioRef.value?.getLocalFile() ||
        String(fieldValues.value["pipeline.media_input_id"] || "").trim() ||
        uploadedInputIds.value["1.audio"] ||
        pendingUploads.value["1.audio"] ||
        draftMediaMeta.value["1.audio"],
    );
    if (!hasAudioExtractMedia) {
      reportError(t("comfy.oneShotNeedAudioMedia"));
      return;
    }
  }

  const targetRuntimeId = props.state.runtime.id;
  const targetWorkflowId = wf.id;
  flushDraftSave(wf);
  submittingRun.value = true;
  try {
    if (
      isAudioExtractWorkflow.value &&
      audioExtractStudioRef.value?.hasPendingLocalMedia()
    ) {
      const uploadedMid =
        await audioExtractStudioRef.value.ensureUploadedToRemote();
      if (
        !uploadedMid ||
        disposed ||
        selectedWorkflowId.value !== targetWorkflowId ||
        props.state.runtime.id !== targetRuntimeId
      ) {
        return;
      }
      flushDraftSave(wf);
    }
    const visibleFieldKeySet = new Set(
      visibleFields.value.map((field) => field.key),
    );
    const referencedPoseMediaSlots = new Set<string>();
    if (isFashionTryOnWorkflow.value) {
      for (const shot of fashionPoseShots.value) {
        if (shot.kind === "reference" || shot.kind === "pose3d") {
          referencedPoseMediaSlots.add(shot.slot_key);
        }
      }
    }
    const isAnimeStoryboardRun =
      isAnimeDramaWorkflow.value &&
      String(fieldValues.value["pipeline.work_mode"] || "").trim() ===
        "storyboard";
    const activeFields = wf.fields.filter((field) => {
      if (
        !visibleFieldKeySet.has(field.key) &&
        field.key !== "pipeline.audio_source"
      ) {
        return false;
      }
      if (
        isAnimeStoryboardRun &&
        COLABONE_ANIME_QUICK_MEDIA_KEYS.has(field.key)
      ) {
        return false;
      }
      if (isFashionTryOnWorkflow.value) {
        const isPoseSlot =
          COLABONE_FASHION_POSE_REF_SLOT_KEYS.includes(
            field.key as (typeof COLABONE_FASHION_POSE_REF_SLOT_KEYS)[number],
          ) ||
          COLABONE_FASHION_POSE_3D_SLOT_KEYS.includes(
            field.key as (typeof COLABONE_FASHION_POSE_3D_SLOT_KEYS)[number],
          );
        if (isPoseSlot && !referencedPoseMediaSlots.has(field.key)) {
          return false;
        }
      }
      return true;
    });
    const activeFieldKeys = new Set(activeFields.map((field) => field.key));

    // Ensure any active draft-backed media field is hydrated before uploading
    for (const key of Object.keys(draftMediaMeta.value)) {
      if (
        !activeFieldKeys.has(key) ||
        uploadedInputIds.value[key] ||
        pendingUploads.value[key]
      ) {
        continue;
      }
      const sourceWfId = resolveDraftMediaWorkflowId(key, targetWorkflowId);
      let payload = null;
      let draftReadErr: unknown = null;
      try {
        payload = await readColabOneWorkflowDraftMedia(sourceWfId, key);
      } catch (readErr) {
        draftReadErr = readErr;
        payload = null;
      }
      if (
        disposed ||
        props.state.runtime.id !== targetRuntimeId ||
        selectedWorkflowId.value !== targetWorkflowId
      ) {
        return;
      }
      if (payload && payload.data) {
        pendingUploads.value[key] = {
          filename: payload.filename,
          data: payload.data,
          kind: payload.kind,
        };
      } else {
        const nextMeta = { ...draftMediaMeta.value };
        delete nextMeta[key];
        draftMediaMeta.value = nextMeta;
        delete draftMediaSourceIds.value[key];
        void deleteColabOneWorkflowDraftMedia(sourceWfId, key).catch(() => {});
        if (sourceWfId !== targetWorkflowId) {
          void deleteColabOneWorkflowDraftMedia(targetWorkflowId, key).catch(
            () => {},
          );
        }
        revokeLocalPreview(key);
        delete uploadedNames.value[key];
        const field = wf.fields.find((f) => f.key === key);
        fieldValues.value[key] =
          field && field.default !== undefined && field.default !== null
            ? String(field.default)
            : "";
        pruneFashionPhotoRoles(wf, { persist: true });
        throw new Error(
          draftReadErr
            ? formatDraftErrorDetail(draftReadErr)
            : t("comfy.errReadLocalFile"),
        );
      }
    }

    // Upload only queued media files for currently active/visible fields
    for (const [key, item] of Object.entries(pendingUploads.value)) {
      if (!activeFieldKeys.has(key)) {
        continue;
      }
      const res = await colabOneCommand("comfyui.input.upload", {
        filename: item.filename,
        data: item.data,
      });
      if (
        disposed ||
        props.state.runtime.id !== targetRuntimeId ||
        selectedWorkflowId.value !== targetWorkflowId
      ) {
        return;
      }
      const assetId = typeof res?.id === "string" ? res.id : "";
      if (!assetId) {
        throw new Error(
          t("comfy.errUploadNamedFailed", { name: item.filename }),
        );
      }
      uploadedInputIds.value[key] = assetId;
      fieldValues.value[key] = res?.filename || item.filename;
      uploadedNames.value[key] = item.filename;
      delete pendingUploads.value[key];
    }

    const { overrides, inputs } = buildColabOneWorkflowOverrides(
      wf,
      fieldValues.value,
      activeFields,
      { uploadedInputIds: uploadedInputIds.value },
    );
    const effectiveInputs = isAnimeStoryboardRun
      ? { ...animeRunExtraInputs.value }
      : inputs;

    const runRes = await colabOneCommand<{
      id?: string;
      state?: string;
      queue_position?: number;
    }>("comfyui.run", {
      workflow_id: wf.id,
      overrides,
      inputs: effectiveInputs,
      _run_meta: {
        workflow_name: wf.name,
        ...(isFashionTryOnWorkflow.value && appliedFashionModelRef.value?.id
          ? { fashion_model_id: appliedFashionModelRef.value.id }
          : {}),
        ...(isFashionTryOnWorkflow.value && appliedFashionModelRef.value?.name
          ? { fashion_model_name: appliedFashionModelRef.value.name }
          : {}),
      },
      ...((!isShareMode.value || shareCanAutoRelease.value) &&
      workflowAutoReleaseEnabled.value
        ? { auto_release_after_sync: true }
        : {}),
    });
    if (disposed || props.state.runtime.id !== targetRuntimeId) {
      return;
    }
    const wasQueued =
      typeof runRes?.state === "string" && runRes.state.trim()
        ? runRes.state.trim() === "queued"
        : willEnqueueBeforeSubmit;
    if (!wasQueued) {
      paramDrawerOpen.value = false;
    }
    emit("sync");
    if (wasQueued) {
      const pos =
        typeof runRes?.queue_position === "number" &&
        Number.isFinite(runRes.queue_position) &&
        runRes.queue_position > 0
          ? Math.floor(runRes.queue_position)
          : 0;
      if (pos > 0) {
        setNoticeKey("comfy.noticeQueued", {
          name: tb(wf.name),
          position: pos,
        });
      } else {
        setNoticeKey("comfy.noticeQueuedSimple", { name: tb(wf.name) });
      }
    } else {
      setNoticeKey("comfy.noticeRunSubmitted", { name: tb(wf.name) });
    }
  } catch (e) {
    if (!disposed) {
      reportError(e);
    }
  } finally {
    submittingRun.value = false;
  }
}

// One-shot "Run & Release" (即跑即释) workflow state & handlers
const oneShotBusy = ref(false);

const oneShotWorkflow = computed(() =>
  isShareMode.value ? null : props.state.one_shot_workflow || null,
);
const oneShotWorkflowActive = computed(() =>
  isColabOneOneShotActive(oneShotWorkflow.value),
);
const oneShotWorkflowFailed = computed(() =>
  isColabOneOneShotFailed(oneShotWorkflow.value),
);
const oneShotTargetGpuLabel = computed(() =>
  resolveColabOneOneShotTargetGpu({
    operation: props.state.operation,
    defaultGpu: props.state.settings.gpu,
    oneShot: oneShotWorkflow.value,
  }),
);
const showOneShotButton = computed(() =>
  shouldShowColabOneOneShotButton({
    isShareMode: isShareMode.value,
    gpuReady: gpuReady.value,
    isExternalApiMode: isFashionExternalApiMode.value,
    hasSelectedWorkflow: Boolean(selectedWorkflow.value),
  }),
);
const oneShotAvailability = computed(() =>
  evaluateColabOneOneShotAvailability({
    isShareMode: isShareMode.value,
    gpuReady: gpuReady.value,
    isExternalApiMode: isFashionExternalApiMode.value,
    hasSelectedWorkflow: Boolean(selectedWorkflow.value),
    oneShot: oneShotWorkflow.value,
    operation: props.state.operation,
    submitting: isSubmittingAnyRun.value,
    uploading: hasUploadingField.value,
  }),
);
const canTriggerOneShot = computed(() => oneShotAvailability.value.canClick);
const canCancelGpuFromOneShotBanner = computed(() =>
  canCancelHostGpuStartForOneShot(props.state.operation),
);
const oneShotButtonTooltip = computed(() => {
  const { blockReason, attachingToStartingGpu } = oneShotAvailability.value;
  if (blockReason === "uploading") {
    return t("comfy.runBlockedUploading");
  }
  if (blockReason === "active_one_shot") {
    return t("comfy.oneShotBlockedActiveTooltip");
  }
  if (blockReason === "operation_busy") {
    return t("comfy.oneShotBlockedBusyTooltip");
  }
  if (blockReason === "submitting") {
    return "";
  }
  if (!props.state.setup.colab) {
    return t("comfy.oneShotNeedLoginTooltip");
  }
  if (!props.state.setup.drive_authorized) {
    return t("comfy.oneShotNeedDriveAuthTooltip");
  }
  if (attachingToStartingGpu) {
    return t("comfy.oneShotAttachTooltip", {
      gpu: oneShotTargetGpuLabel.value,
    });
  }
  return t("comfy.oneShotStartTooltip", {
    gpu: oneShotTargetGpuLabel.value,
  });
});

async function runOneShotWorkflow() {
  await executeOneShotWorkflowRun(false);
}

async function executeOneShotWorkflowRun(skipPediatricPose3dGuard: boolean) {
  if (!canTriggerOneShot.value || !selectedWorkflow.value) {
    return;
  }
  if (!props.state.setup.colab || !props.state.setup.drive_authorized) {
    openDriveSetupModal(null, false, "one_shot", false);
    return;
  }

  mobileAutoReleasePopoverOpen.value = false;
  drawerQueuePopoverOpen.value = false;
  presetsPopoverOpen.value = false;
  deletePresetConfirmId.value = "";
  cancelVoicePreviewPrefetch();

  const wf = selectedWorkflow.value;
  const isAnimeStoryboardRun =
    isAnimeDramaWorkflow.value &&
    String(fieldValues.value["pipeline.work_mode"] || "").trim() ===
      "storyboard";
  if (isAnimeStoryboardRun) {
    reportError(t("comfy.oneShotAnimeStoryboardUnsupported"));
    return;
  }

  const missing = missingRequiredWorkflowFields(
    wf,
    fieldValues.value,
    {},
    { ...draftMediaMeta.value, ...pendingUploads.value },
  );
  if (missing.length > 0) {
    const firstMissing = missing[0];
    const rawMissingLabel = tb(firstMissing.label);
    const missingLabel =
      rawMissingLabel
        .replace(
          /\s*(?:[（(]\s*(?:可选|可選|選填|任意|선택|optional)\s*[）)])\s*$/i,
          "",
        )
        .trim() || rawMissingLabel;
    reportError(t("comfy.requiredFieldHint", { label: missingLabel }));
    const isInAdvanced = fieldPartitions.value.advanced.some(
      (f) => f.key === firstMissing.key,
    );
    if (isInAdvanced && !advancedExpanded.value) {
      advancedExpanded.value = true;
    }
    await nextTick();
    if (!disposed) {
      const targetEl = document.getElementById(fieldInputId(firstMissing));
      if (targetEl) {
        const prefersReducedMotion = isColabOneReducedMotion();
        (targetEl.closest(".co-comfy-field") || targetEl).scrollIntoView?.({
          behavior: prefersReducedMotion ? "auto" : "smooth",
          block: "center",
        });
        targetEl.focus();
      }
    }
    return;
  }

  if (
    isColabOneFashionCustomPosesEmpty(
      wf,
      fieldValues.value,
      settledPoseMediaSlotKeys(),
    )
  ) {
    reportError(t("comfy.fashionPoseEmptyError"));
    await nextTick();
    if (!disposed) {
      const targetEl = document.getElementById("co-fashion-pose-studio");
      if (targetEl) {
        const prefersReducedMotion = isColabOneReducedMotion();
        targetEl.scrollIntoView?.({
          behavior: prefersReducedMotion ? "auto" : "smooth",
          block: "center",
        });
        targetEl.focus();
      }
    }
    return;
  }

  if (
    !skipPediatricPose3dGuard &&
    mismatchedAdultPose3dShots.value.length > 0
  ) {
    pendingPose3dGuardMode.value = "one_shot";
    pediatricPose3dGuardModalOpen.value = true;
    return;
  }

  let pendingAudioFile: File | null = null;
  if (isAudioExtractWorkflow.value) {
    if (audioExtractStudioRef.value) {
      const clipCheck = audioExtractStudioRef.value.validateClipRange();
      if (!clipCheck.valid) {
        reportError(clipCheck.error);
        return;
      }
      // Always stage the local file for a newly booting GPU (never rely on a stale remote media_input_id).
      pendingAudioFile = audioExtractStudioRef.value.getLocalFile();
    }
    const hasFallbackAudioField = Boolean(
      draftMediaMeta.value["1.audio"] || pendingUploads.value["1.audio"],
    );
    if (!pendingAudioFile && !hasFallbackAudioField) {
      reportError(t("comfy.oneShotNeedAudioMedia"));
      return;
    }
  }

  const targetWorkflowId = wf.id;
  const snapshotFieldValues = { ...fieldValues.value };
  flushDraftSave(wf);
  submittingOneShot.value = true;
  try {
    const visibleFieldKeySet = new Set(
      visibleFields.value.map((field) => field.key),
    );
    const referencedPoseMediaSlots = new Set<string>();
    if (isFashionTryOnWorkflow.value) {
      for (const shot of fashionPoseShots.value) {
        if (shot.kind === "reference" || shot.kind === "pose3d") {
          referencedPoseMediaSlots.add(shot.slot_key);
        }
      }
    }
    const activeFields = wf.fields.filter((field) => {
      if (
        !visibleFieldKeySet.has(field.key) &&
        field.key !== "pipeline.audio_source"
      ) {
        return false;
      }
      if (
        isAnimeStoryboardRun &&
        COLABONE_ANIME_QUICK_MEDIA_KEYS.has(field.key)
      ) {
        return false;
      }
      if (isFashionTryOnWorkflow.value) {
        const isPoseSlot =
          COLABONE_FASHION_POSE_REF_SLOT_KEYS.includes(
            field.key as (typeof COLABONE_FASHION_POSE_REF_SLOT_KEYS)[number],
          ) ||
          COLABONE_FASHION_POSE_3D_SLOT_KEYS.includes(
            field.key as (typeof COLABONE_FASHION_POSE_3D_SLOT_KEYS)[number],
          );
        if (isPoseSlot && !referencedPoseMediaSlots.has(field.key)) {
          return false;
        }
      }
      return true;
    });
    const activeFieldKeys = new Set(activeFields.map((field) => field.key));

    const draftMediaRefs: { field_key: string; workflow_id: string }[] = [];
    const inlineMedia: { field_key: string; filename: string; data: string }[] = [];
    const pendingUploadKeyMap: Record<string, boolean> = {};

    for (const key of activeFieldKeys) {
      // Prefer disk-persisted draft_media_refs (tiny pointer) over inline base64 to avoid
      // re-uploading multi-megabyte media over the desktop/WebConsole bridge.
      if (draftMediaMeta.value[key]) {
        draftMediaRefs.push({
          field_key: key,
          workflow_id: resolveDraftMediaWorkflowId(key, targetWorkflowId),
        });
        pendingUploadKeyMap[key] = true;
        continue;
      }
      const pending = pendingUploads.value[key];
      if (pending && pending.data) {
        inlineMedia.push({
          field_key: key,
          filename: pending.filename,
          data: pending.data,
        });
        pendingUploadKeyMap[key] = true;
      }
    }

    let audioExtractStage:
      | { stage_id: string; filename: string; sha256: string }
      | undefined;
    if (pendingAudioFile) {
      audioExtractStage =
        await colabOneStageOneShotAudioExtractMedia(pendingAudioFile);
      if (disposed || selectedWorkflowId.value !== targetWorkflowId) {
        return;
      }
    }

    const { overrides, inputs } = buildColabOneWorkflowOverrides(
      wf,
      snapshotFieldValues,
      activeFields,
      {
        uploadedInputIds: {},
        pendingUploadKeys: pendingUploadKeyMap,
      },
    );
    if (isAudioExtractWorkflow.value) {
      delete overrides["pipeline.media_input_id"];
    }

    const res = await colabOneCommand<{
      ok?: boolean;
      attached?: boolean;
      one_shot_workflow?: { target_gpu?: string };
    }>("comfyui.one_shot.start", {
      workflow_id: wf.id,
      workflow_name: wf.name,
      overrides,
      inputs,
      _run_meta: {
        workflow_name: wf.name,
        ...(isFashionTryOnWorkflow.value && appliedFashionModelRef.value?.id
          ? { fashion_model_id: appliedFashionModelRef.value.id }
          : {}),
        ...(isFashionTryOnWorkflow.value && appliedFashionModelRef.value?.name
          ? { fashion_model_name: appliedFashionModelRef.value.name }
          : {}),
      },
      draft_media_refs: draftMediaRefs,
      inline_media: inlineMedia,
      ...(audioExtractStage ? { audio_extract_stage: audioExtractStage } : {}),
    });
    if (disposed) {
      return;
    }
    paramDrawerOpen.value = false;
    emit("sync");
    const effectiveGpu =
      String(res?.one_shot_workflow?.target_gpu || "").trim() ||
      oneShotTargetGpuLabel.value;
    setNoticeKey(
      res?.attached
        ? "comfy.oneShotNoticeAttached"
        : "comfy.oneShotNoticeStarted",
      {
        name: tb(wf.name),
        gpu: effectiveGpu,
      },
    );
  } catch (e) {
    if (!disposed) {
      reportError(e);
    }
  } finally {
    submittingOneShot.value = false;
  }
}

async function onOneShotAutoReleaseToggle(checked: boolean | string | number) {
  if (isShareMode.value || oneShotBusy.value) return;
  const next = Boolean(checked);
  oneShotBusy.value = true;
  try {
    await colabOneCommand("comfyui.one_shot.set_auto_release", {
      enabled: next,
    });
    if (disposed) return;
    emit("sync");
    setNoticeKey(
      next
        ? "comfy.oneShotAutoReleaseEnabledNotice"
        : "comfy.oneShotAutoReleaseDisabledNotice",
    );
  } catch (e) {
    if (!disposed) {
      emit("sync");
      reportError(e);
    }
  } finally {
    oneShotBusy.value = false;
  }
}

async function cancelOneShotWorkflow(cancelGpuStart: boolean) {
  if (isShareMode.value || oneShotBusy.value) return;
  oneShotBusy.value = true;
  try {
    const res = await colabOneCommand<{
      cancelled?: boolean;
      gpu_cancelled?: boolean;
    }>("comfyui.one_shot.cancel", {
      cancel_gpu_start: cancelGpuStart,
    });
    if (disposed) return;
    emit("sync");
    if (res?.cancelled) {
      setNoticeKey(
        res?.gpu_cancelled
          ? "comfy.oneShotCancelledWithGpuNotice"
          : "comfy.oneShotCancelledNotice",
      );
    }
  } catch (e) {
    if (!disposed) {
      emit("sync");
      reportError(e);
    }
  } finally {
    oneShotBusy.value = false;
  }
}

async function dismissOneShotErrorAlert() {
  if (isShareMode.value) return;
  try {
    await colabOneCommand("comfyui.one_shot.cancel", {
      cancel_gpu_start: false,
    });
    if (!disposed) {
      emit("sync");
    }
  } catch {
    // Non-fatal dismiss
  }
}

// Output gallery & lazy Blob URL preview
const MAX_INLINE_PREVIEW_BYTES = 48 * 1024 * 1024;
const GOOGLE_DRIVE_HOME_URL = "https://drive.google.com/drive/my-drive";
interface OutputPreviewError {
  code: "media" | "fetch";
  detail?: string;
}
const outputs = computed(() => props.state.comfy_outputs || []);
const groupedOutputs = computed<ColabOneOutputGroup[]>(() =>
  organizeColabOneDramaOutputGroups(groupColabOneOutputs(outputs.value)),
);

const selectedDramaCutByGroup = ref<Record<string, string>>({});
const dramaIntermediateModalOpen = ref(false);
const dramaIntermediateGroupId = ref("");
const dramaReviewModalOpen = ref(false);
const dramaReviewSeriesName = ref("");
const dramaReviewActiveEntryId = ref("");
const dramaReviewInitialOutputId = ref("");

function getActiveDramaCutItem(group: ColabOneOutputGroup): WorkflowOutput | null {
  if (!group.items.length) return null;
  if (group.drama && group.drama.kind !== "intermediate") {
    const selectedId = selectedDramaCutByGroup.value[group.id];
    if (selectedId) {
      const found = group.items.find((it) => it.id === selectedId);
      if (found) return found;
    }
  }
  return group.items[0] ?? null;
}

function getSingleCardItemsForGroup(group: ColabOneOutputGroup): WorkflowOutput[] {
  if (group.isAlbum) return [];
  if (group.drama && group.drama.kind !== "intermediate") {
    const active = getActiveDramaCutItem(group);
    return active ? [active] : [];
  }
  return group.items;
}

function selectDramaCutForGroup(group: ColabOneOutputGroup, itemId: string) {
  selectedDramaCutByGroup.value = {
    ...selectedDramaCutByGroup.value,
    [group.id]: itemId,
  };
  const target = group.items.find((it) => it.id === itemId);
  if (target && canLoadOutputAsset(target) && !getOutputPreviewSrc(target)) {
    void loadOutputPreview(target);
  }
}

function getDramaGroupReviewState(
  group: ColabOneOutputGroup,
): ColabOneDramaReviewState {
  const key = group.drama?.reviewKey;
  if (!key) return "pending";
  return colabOneDramaReviewStatusMap.value[key] ?? "pending";
}

function setDramaGroupReviewState(
  group: ColabOneOutputGroup,
  state: ColabOneDramaReviewState,
) {
  const key = group.drama?.reviewKey;
  if (!key) return;
  setColabOneDramaReviewStatus(key, state);
}

const activeDramaIntermediateGroup = computed<ColabOneOutputGroup | null>(() => {
  if (!dramaIntermediateModalOpen.value || !dramaIntermediateGroupId.value) {
    return null;
  }
  return (
    groupedOutputs.value.find(
      (g) =>
        g.id === dramaIntermediateGroupId.value &&
        g.drama?.kind === "intermediate",
    ) || null
  );
});

const dramaReviewModalEntries = computed<ColabOneDramaReviewEntry[]>(() => {
  if (!dramaReviewModalOpen.value) return [];
  const series = dramaReviewSeriesName.value;
  return groupedOutputs.value
    .filter(
      (g) =>
        g.drama &&
        g.drama.kind !== "intermediate" &&
        (!series || g.drama.seriesName === series) &&
        g.items.some((it) => it.kind === "video"),
    )
    .map((g) => {
      const drama = g.drama!;
      const shortLabel =
        drama.kind === "compilation"
          ? drama.stageLabel || "全剧合集"
          : drama.episodeNumber !== null
            ? `第 ${drama.episodeNumber} 集`
            : drama.seriesName;
      return {
        id: g.id,
        title: drama.displayTitle,
        shortLabel,
        seriesName: drama.seriesName,
        reviewKey: drama.reviewKey,
        outputs: g.items.filter((it) => it.kind === "video"),
        versionCuts: drama.versionCuts,
      };
    });
});

function openDramaIntermediateModal(group: ColabOneOutputGroup) {
  markOutputGroupRead(group);
  clearInlineAutoplay();
  pauseOutputsDrawerMedia();
  dramaIntermediateGroupId.value = group.id;
  dramaIntermediateModalOpen.value = true;
}

function closeDramaIntermediateModal() {
  dramaIntermediateModalOpen.value = false;
  dramaIntermediateGroupId.value = "";
}

function openDramaReviewForGroup(
  group: ColabOneOutputGroup,
  outputId?: string,
) {
  if (!group.drama || group.drama.kind === "intermediate") {
    openOutputGallery(group, outputId, "stage");
    return;
  }
  markOutputGroupRead(group);
  clearInlineAutoplay();
  pauseOutputsDrawerMedia();
  dramaReviewSeriesName.value = group.drama.seriesName;
  dramaReviewActiveEntryId.value = group.id;
  dramaReviewInitialOutputId.value =
    outputId || getActiveDramaCutItem(group)?.id || "";
  dramaReviewModalOpen.value = true;
}

function closeDramaReviewModal() {
  dramaReviewModalOpen.value = false;
  dramaReviewActiveEntryId.value = "";
  dramaReviewInitialOutputId.value = "";
}

function handlePlayIntermediateOutput(
  item: WorkflowOutput,
  _bucket: ColabOneDramaIntermediateBucket,
) {
  const group = activeDramaIntermediateGroup.value;
  if (!group) return;
  openOutputGallery(group, item.id, "stage");
}

const outputWorkflowBuckets = computed<ColabOneOutputWorkflowBucketRef[]>(() =>
  studioEntries.value.map((entry) => ({
    key: studioEntryOutputBucketKey(entry),
    label: studioEntryDisplayName(entry),
    workflowIds: entry.workflows.map((w) => w.id),
    matchNames: [
      studioEntryDisplayName(entry),
      ...entry.workflows.map((w) => w.name),
      ...entry.workflows.map((w) => tb(w.name)),
    ],
    isDigitalHumanGroup: entry.isGroup,
  })),
);

const isOutputsWorkflowScoped = computed(() =>
  Boolean(outputsWorkflowScopeKey.value),
);

const activeOutputsWorkflowFilterKey = computed(
  () =>
    outputsWorkflowScopeKey.value ||
    outputsWorkflowFilterKey.value ||
    COLABONE_OUTPUT_WORKFLOW_FILTER_ALL,
);

const isOutputsWorkflowFiltered = computed(
  () =>
    activeOutputsWorkflowFilterKey.value !==
    COLABONE_OUTPUT_WORKFLOW_FILTER_ALL,
);

const filteredGroupedOutputs = computed<ColabOneOutputGroup[]>(() =>
  filterColabOneOutputGroupsByWorkflow(
    groupedOutputs.value,
    activeOutputsWorkflowFilterKey.value,
    outputWorkflowBuckets.value,
  ),
);

const scopedOutputsStudioEntry = computed<ColabOneStudioWorkflowEntry | null>(
  () => {
    const key = activeOutputsWorkflowFilterKey.value;
    if (!key || key === COLABONE_OUTPUT_WORKFLOW_FILTER_ALL) return null;
    return (
      studioEntries.value.find(
        (entry) => studioEntryOutputBucketKey(entry) === key,
      ) || null
    );
  },
);

const runningWorkflowBucketKey = computed(() => {
  if (comfyRunTask.value) {
    const taskName = resolveColabOneTaskWorkflowName(
      comfyRunTask.value,
      workflows.value,
      "",
    );
    return resolveColabOneOutputWorkflowBucketKey(
      comfyRunTask.value.model_id || "",
      taskName,
      outputWorkflowBuckets.value,
    );
  }
  if (submittingRun.value && selectedWorkflow.value) {
    return resolveColabOneOutputWorkflowBucketKey(
      selectedWorkflow.value.id,
      selectedWorkflow.value.name,
      outputWorkflowBuckets.value,
    );
  }
  return "";
});

const showGeneratingCardInOutputs = computed(() => {
  if (!comfyRunTask.value && !submittingRun.value) return false;
  if (!isOutputsWorkflowFiltered.value) return true;
  return (
    runningWorkflowBucketKey.value === activeOutputsWorkflowFilterKey.value
  );
});

const visibleQueuedWorkflowTasksInOutputs = computed(() => {
  if (!isOutputsWorkflowFiltered.value) return queuedWorkflowTasks.value;
  const filterKey = activeOutputsWorkflowFilterKey.value;
  return queuedWorkflowTasks.value.filter((task) => {
    const taskName = resolveColabOneTaskWorkflowName(task, workflows.value, "");
    const taskKey = resolveColabOneOutputWorkflowBucketKey(
      task.model_id || "",
      taskName,
      outputWorkflowBuckets.value,
    );
    return taskKey === filterKey;
  });
});

const allowOutputsQueueClearAll = computed(() => {
  if (!isOutputsWorkflowFiltered.value) return true;
  const visibleCount = visibleQueuedWorkflowTasksInOutputs.value.length;
  if (visibleCount === 0) return false;
  if (visibleCount < queuedWorkflowTasks.value.length) return false;
  if (!isShareMode.value && visibleCount < workflowQueuePendingCount.value) {
    return false;
  }
  return true;
});

const showGuestCardOutputsEntry = computed(
  () => !isShareMode.value || studioEntries.value.length > 1,
);

const pendingCompletedOutputTarget =
  ref<ColabOneCompletedWorkflowRecord | null>(null);
let pendingCompletedOutputTimer: ReturnType<typeof setTimeout> | null = null;

function clearPendingCompletedOutputTarget() {
  pendingCompletedOutputTarget.value = null;
  if (pendingCompletedOutputTimer !== null) {
    clearTimeout(pendingCompletedOutputTimer);
    pendingCompletedOutputTimer = null;
  }
}

function outputGroupMatchesTaskId(
  group: ColabOneOutputGroup,
  taskId: string,
): boolean {
  if (!taskId) return false;
  if (group.taskId && group.taskId === taskId) return true;
  return group.items.some((it) => Boolean(it.task_id) && it.task_id === taskId);
}

function resolveTargetGroupForCompletedOutput(
  target: ColabOneCompletedWorkflowRecord,
  groups: readonly ColabOneOutputGroup[],
): ColabOneOutputGroup | null {
  if (target.groupId) {
    const byId = groups.find((g) => g.id === target.groupId);
    if (byId) return byId;
    if (target.groupId.startsWith("item:")) {
      const targetItemId = target.groupId.slice(5);
      if (targetItemId) {
        const byItemId = groups.find((g) =>
          g.items.some((it) => it.id === targetItemId),
        );
        if (byItemId) return byItemId;
      }
    }
  }
  if (target.taskId) {
    const byTask = groups.find((g) =>
      outputGroupMatchesTaskId(g, target.taskId),
    );
    if (byTask) return byTask;
    if (target.batchTaskIds && target.batchTaskIds.length > 0) {
      for (let i = target.batchTaskIds.length - 1; i >= 0; i -= 1) {
        const batchTaskId = target.batchTaskIds[i];
        if (!batchTaskId) continue;
        const byBatchTask = groups.find((g) =>
          outputGroupMatchesTaskId(g, batchTaskId),
        );
        if (byBatchTask) return byBatchTask;
      }
    }
    return null;
  }
  if (target.batchTaskIds && target.batchTaskIds.length > 0) {
    for (let i = target.batchTaskIds.length - 1; i >= 0; i -= 1) {
      const batchTaskId = target.batchTaskIds[i];
      if (!batchTaskId) continue;
      const byBatchTask = groups.find((g) =>
        outputGroupMatchesTaskId(g, batchTaskId),
      );
      if (byBatchTask) return byBatchTask;
    }
  }
  if (target.groupId) {
    return null;
  }
  return findColabOneGroupForCompletedBanner(target, groups);
}

function tryOpenCompletedOutputGroup(
  target: ColabOneCompletedWorkflowRecord,
  groups: readonly ColabOneOutputGroup[],
): boolean {
  const targetGroup = resolveTargetGroupForCompletedOutput(target, groups);
  if (!targetGroup || targetGroup.items.length === 0) {
    return false;
  }
  clearPendingCompletedOutputTarget();
  if (targetGroup.drama?.kind === "intermediate") {
    openDramaIntermediateModal(targetGroup);
    return true;
  }
  const canPreviewAny = targetGroup.items.some((item) =>
    canLoadOutputAsset(item),
  );
  if (!canPreviewAny) {
    return true;
  }
  const itemId = pickColabOnePreferredOutputItemId(targetGroup);
  if (targetGroup.drama) {
    openDramaReviewForGroup(targetGroup, itemId);
    return true;
  }
  openOutputGallery(targetGroup, itemId, "stage");
  return true;
}

async function openCompletedOutput(
  target: ColabOneCompletedWorkflowRecord | null,
) {
  clearPendingCompletedOutputTarget();
  openOutputsDrawer();
  await nextTick();
  if (disposed || !outputsDrawerOpen.value || !target) return;
  if ((target.batchTaskCount ?? 0) > 1) {
    const batchIds = (target.batchTaskIds || []).filter(Boolean);
    const allBatchGroupsLoaded =
      batchIds.length > 0
        ? batchIds.every((id) =>
            groupedOutputs.value.some((g) => outputGroupMatchesTaskId(g, id)),
          )
        : Boolean(
            resolveTargetGroupForCompletedOutput(target, groupedOutputs.value),
          );
    if (!allBatchGroupsLoaded) {
      emit("sync");
    }
    return;
  }
  if (tryOpenCompletedOutputGroup(target, groupedOutputs.value)) {
    return;
  }
  if (target.taskId || target.groupId) {
    pendingCompletedOutputTarget.value = { ...target };
    pendingCompletedOutputTimer = setTimeout(() => {
      clearPendingCompletedOutputTarget();
    }, 5000);
    emit("sync");
  }
}
const resolvedWebConsoleState = computed<ColabOneWebConsoleState>(
  () => props.webConsoleState || createColabOneDefaultWebConsoleState(),
);
const resolvedOutputSharesState = computed<ColabOneOutputShareListState>(
  () => props.outputSharesState || createColabOneDefaultOutputShareListState(),
);
const activeOutputShareCount = computed(
  () => resolvedOutputSharesState.value.active_count || 0,
);
const blobUrls = ref<Record<string, string>>({});
const streamUrls = ref<Record<string, string>>({});
const streamFallbackToBlob = ref<Record<string, boolean>>({});
const bufferingStreams = ref<Record<string, boolean>>({});
const inlineAutoplayIds = ref<Record<string, boolean>>({});
const fetchingOutputs = ref<Record<string, boolean>>({});
const failedOutputs = ref<Record<string, OutputPreviewError>>({});
const exportingOutputs = ref<Record<string, boolean>>({});
const exportingAlbumZips = ref<Record<string, boolean>>({});
const exportingDriveOutputs = ref<Record<string, boolean>>({});
const exportingAlbumDrives = ref<Record<string, boolean>>({});
const exportedDriveOutputs = ref<Record<string, ColabOneDriveExportResult>>({});
const deletingOutputs = ref<Record<string, boolean>>({});
const deletingAlbums = ref<Record<string, boolean>>({});
const deleteConfirmOutputId = ref("");
const outputFetchControllers = new Map<string, AbortController>();
const pendingPrefetchQueue: string[] = [];
const pendingPrefetchSet = new Set<string>();

// Output album lightbox, multi-select, and artifact share modal state
const MAX_CONCURRENT_IMAGE_FETCHES = 4;
const galleryModalOpen = ref(false);
const galleryModalGroupId = ref("");
const galleryModalTaskId = ref("");
const galleryModalAnchorItemId = ref("");
const galleryModalInitialItemId = ref("");
const galleryModalInitialMode = ref<"stage" | "grid">("stage");

const visibleOutputGroupIds = ref<Set<string>>(new Set());
const outputCardElements = new Map<string, HTMLElement>();
let outputCardObserver: IntersectionObserver | null = null;
let outputCardObserverRoot: Element | null = null;

function disconnectOutputCardObserver() {
  if (outputCardObserver) {
    outputCardObserver.disconnect();
    outputCardObserver = null;
  }
  outputCardObserverRoot = null;
  visibleOutputGroupIds.value = new Set();
}

function ensureOutputCardObserver(hintEl?: HTMLElement) {
  if (
    typeof IntersectionObserver !== "function" ||
    !outputsDrawerOpen.value
  ) {
    return;
  }
  const drawerRoot =
    hintEl?.closest(".ant-drawer-body") ??
    (typeof document !== "undefined"
      ? document.querySelector(".co-comfy-outputs-drawer-root .ant-drawer-body")
      : null);
  if (!drawerRoot) {
    return;
  }
  if (outputCardObserver && outputCardObserverRoot === drawerRoot) {
    return;
  }
  if (outputCardObserver) {
    outputCardObserver.disconnect();
    outputCardObserver = null;
    outputCardObserverRoot = null;
  }
  outputCardObserverRoot = drawerRoot;
  outputCardObserver = new IntersectionObserver(
    (entries) => {
      if (disposed || !outputsDrawerOpen.value) return;
      const next = new Set(visibleOutputGroupIds.value);
      let becameVisible = false;
      for (const entry of entries) {
        const el = entry.target as HTMLElement;
        const gid = el.dataset.outputGroupId || "";
        if (!gid) continue;
        if (entry.isIntersecting) {
          if (!next.has(gid)) {
            next.add(gid);
            becameVisible = true;
          }
        } else {
          next.delete(gid);
        }
      }
      visibleOutputGroupIds.value = next;
      if (becameVisible) {
        triggerRecentImagePreviews(outputs.value);
      }
    },
    { root: drawerRoot, rootMargin: "240px 0px" },
  );
  for (const el of outputCardElements.values()) {
    outputCardObserver.observe(el);
  }
}

function registerOutputCardEl(groupId: string, el: unknown) {
  const prev = outputCardElements.get(groupId);
  if (el instanceof HTMLElement) {
    const elDrawerRoot = el.closest(".ant-drawer-body");
    if (
      prev === el &&
      outputCardObserver &&
      (!elDrawerRoot || elDrawerRoot === outputCardObserverRoot)
    ) {
      return;
    }
    if (prev && prev !== el) {
      outputCardObserver?.unobserve(prev);
    }
    outputCardElements.set(groupId, el);
    if (outputsDrawerOpen.value) {
      ensureOutputCardObserver(el);
      outputCardObserver?.observe(el);
    }
    return;
  }
  if (prev) {
    outputCardObserver?.unobserve(prev);
    outputCardElements.delete(groupId);
  }
  if (visibleOutputGroupIds.value.has(groupId)) {
    const next = new Set(visibleOutputGroupIds.value);
    next.delete(groupId);
    visibleOutputGroupIds.value = next;
  }
}

const outputMultiSelectMode = ref(false);
const selectedOutputGroupIds = ref<string[]>([]);
const lastSelectedOutputGroupId = ref("");

const outputShareModalOpen = ref(false);
const outputShareModalInitialTab = ref<"create" | "manage">("create");
const outputShareModalInitialGroupIds = ref<string[]>([]);

const activeGalleryGroup = computed<ColabOneOutputGroup | null>(() => {
  if (!galleryModalOpen.value) return null;
  if (galleryModalGroupId.value) {
    const exact = groupedOutputs.value.find(
      (g) => g.id === galleryModalGroupId.value,
    );
    if (exact) return exact;
  }
  if (galleryModalTaskId.value) {
    const byTask = groupedOutputs.value.find(
      (g) => g.taskId && g.taskId === galleryModalTaskId.value,
    );
    if (byTask) return byTask;
  }
  if (galleryModalAnchorItemId.value) {
    const byItem = groupedOutputs.value.find((g) =>
      g.items.some((i) => i.id === galleryModalAnchorItemId.value),
    );
    if (byItem) return byItem;
  }
  return null;
});

const activeGalleryItems = computed<ColabOneGalleryModalItem[]>(() =>
  (activeGalleryGroup.value?.items || []).map((item) => ({
    id: item.id,
    filename: item.filename,
    kind: item.kind,
    size: item.size,
    created_at: item.created_at,
    workflow_name: item.workflow_name,
    is_inspect: isColabOneInspectOutput(item),
    available: canLoadOutputAsset(item),
    elapsed: item.elapsed,
  })),
);

const activeGalleryTitle = computed(() => {
  const g = activeGalleryGroup.value;
  if (!g) return "";
  return g.workflowName ? tb(g.workflowName) : g.title || t("comfy.defaultWorkflowName");
});

const selectedOutputGroupIdSet = computed(
  () => new Set(selectedOutputGroupIds.value),
);

const multiSelectSummaryCounts = computed(() => {
  const selected = displayedGroupedOutputs.value.filter((g) =>
    selectedOutputGroupIdSet.value.has(g.id),
  );
  const items = selected.reduce((sum, g) => sum + g.items.length, 0);
  return { groups: selected.length, items };
});

function formatGroupCUBadge(group: ColabOneOutputGroup): string {
  const summary = computeColabOneGroupCU(group.items);
  if (!summary.hasAny) return "";
  const formatted = formatOutputCU(summary.total);
  if (!formatted) return "";
  if (summary.total > 0 && summary.total < 0.01) return formatted;
  return summary.anyEstimated
    ? t("comfy.outputCuEstimated", { cu: formatted })
    : formatted;
}

function formatGroupCUTooltip(group: ColabOneOutputGroup): string {
  const summary = computeColabOneGroupCU(group.items);
  if (!summary.sample) return "";
  return formatOutputCUTooltip({
    ...summary.sample,
    cu_consumed: summary.total,
    cu_estimated: summary.anyEstimated,
    elapsed: group.totalElapsed,
  });
}

function isGroupFullyExportedToDrive(group: ColabOneOutputGroup): boolean {
  return (
    group.items.length > 0 &&
    group.items.every((item) => isOutputExportedToDrive(item))
  );
}

function isGroupAnyDriveBacked(group: ColabOneOutputGroup): boolean {
  return group.items.some((item) => isOutputDriveBacked(item));
}

function isGroupAllDriveBacked(group: ColabOneOutputGroup): boolean {
  return (
    group.items.length > 0 &&
    group.items.every((item) => isOutputDriveBacked(item))
  );
}

function getGroupDriveOpenUrl(group: ColabOneOutputGroup): string {
  const withLink = group.items.find((item) => item.drive_web_view_link);
  return withLink?.drive_web_view_link || GOOGLE_DRIVE_HOME_URL;
}

function getGroupDrivePath(group: ColabOneOutputGroup): string {
  for (const item of group.items) {
    const p = getOutputDrivePath(item);
    if (p) return p;
  }
  return "";
}

function isGroupShared(group: ColabOneOutputGroup): boolean {
  return group.items.some((item) => Boolean(item.share_id));
}

function getGroupShareTooltip(group: ColabOneOutputGroup): string {
  const sharedItem = group.items.find((item) => Boolean(item.share_id));
  if (!sharedItem) return "";
  return sharedItem.share_label
    ? t("comfy.outputTagSharedTooltip", { label: sharedItem.share_label })
    : t("comfy.outputTagSharedTooltipAnonymous");
}

function canLoadAnyInGroup(group: ColabOneOutputGroup): boolean {
  return group.items.some((item) => canLoadOutputAsset(item));
}

function getDeletableGroupItems(group: ColabOneOutputGroup): WorkflowOutput[] {
  return group.items.filter((item) => canDeleteOutputItem(item));
}

function canDeleteGroup(group: ColabOneOutputGroup): boolean {
  return getDeletableGroupItems(group).length > 0;
}

function isItemParentGroupBusy(itemId: string): boolean {
  const keys = new Set<string>();
  const group = groupedOutputs.value.find((g) =>
    g.items.some((it) => it.id === itemId),
  );
  if (group) {
    keys.add(group.id);
    if (group.taskId) {
      keys.add(`album:${group.taskId}`);
    }
  }
  const rawItem = outputs.value.find((o) => o.id === itemId);
  if (rawItem?.task_id) {
    keys.add(`album:${rawItem.task_id}`);
  }
  for (const key of keys) {
    if (
      exportingAlbumDrives.value[key] ||
      exportingAlbumZips.value[key] ||
      deletingAlbums.value[key]
    ) {
      return true;
    }
  }
  return false;
}

function isAnyGroupItemBusy(group: ColabOneOutputGroup): boolean {
  return group.items.some(
    (it) =>
      Boolean(deletingOutputs.value[it.id]) ||
      Boolean(exportingOutputs.value[it.id]) ||
      Boolean(exportingDriveOutputs.value[it.id]),
  );
}

function clearInlineAutoplay(id?: string) {
  if (id) {
    if (inlineAutoplayIds.value[id]) {
      const next = { ...inlineAutoplayIds.value };
      delete next[id];
      inlineAutoplayIds.value = next;
    }
    return;
  }
  if (Object.keys(inlineAutoplayIds.value).length > 0) {
    inlineAutoplayIds.value = {};
  }
}

function requestInlinePreview(item: WorkflowOutput) {
  markOutputItemsRead([item.id]);
  if (
    !galleryModalOpen.value &&
    (item.kind === "video" || item.kind === "audio")
  ) {
    inlineAutoplayIds.value = {
      ...inlineAutoplayIds.value,
      [item.id]: true,
    };
  }
  void loadOutputPreview(item);
}

function openOutputGallery(
  group: ColabOneOutputGroup,
  initialItemId = "",
  initialMode: "stage" | "grid" = "stage",
) {
  if (!group.items.length) return;
  markOutputGroupRead(group);
  clearInlineAutoplay();
  pauseOutputsDrawerMedia();
  const targetId = initialItemId || group.items[0]!.id;
  galleryModalGroupId.value = group.id;
  galleryModalTaskId.value = group.taskId || "";
  galleryModalAnchorItemId.value = targetId;
  galleryModalInitialItemId.value = targetId;
  galleryModalInitialMode.value = initialMode;
  galleryModalOpen.value = true;
  // Load active stage item immediately and queue neighbors within 4-way cap
  const targetIdx = Math.max(
    0,
    group.items.findIndex((i) => i.id === targetId),
  );
  const activeCandidate = group.items[targetIdx];
  if (
    initialMode === "stage" &&
    activeCandidate &&
    canLoadOutputAsset(activeCandidate) &&
    !getOutputPreviewSrc(activeCandidate)
  ) {
    void loadOutputPreview(activeCandidate);
  }
  const neighborCandidates = [
    ...(initialMode === "grid" ? [activeCandidate] : []),
    group.items[targetIdx + 1],
    group.items[targetIdx - 1],
    group.items[targetIdx + 2],
  ].filter((it): it is WorkflowOutput => Boolean(it));
  for (const cand of neighborCandidates) {
    enqueueOutputPreviewPrefetch(cand);
  }
}

function closeOutputGallery() {
  const closingItems = activeGalleryGroup.value?.items;
  if (closingItems && closingItems.length) {
    for (const item of closingItems) {
      removePendingPrefetchId(item.id);
    }
  }
  galleryModalOpen.value = false;
  galleryModalGroupId.value = "";
  galleryModalTaskId.value = "";
  galleryModalAnchorItemId.value = "";
  galleryModalInitialItemId.value = "";
}

function handleGalleryActiveChange(itemId: string) {
  galleryModalAnchorItemId.value = itemId;
}

function handleGalleryRequestLoad(
  modalItem: ColabOneGalleryModalItem,
  priority?: "active" | "prefetch",
) {
  const real = outputs.value.find((o) => o.id === modalItem.id);
  if (!real) return;
  if (
    priority === "active" ||
    modalItem.id === galleryModalAnchorItemId.value
  ) {
    removePendingPrefetchId(real.id);
    void loadOutputPreview(real);
  } else {
    enqueueOutputPreviewPrefetch(real);
  }
}

function handleGalleryRetryLoad(modalItem: ColabOneGalleryModalItem) {
  const real = outputs.value.find((o) => o.id === modalItem.id);
  if (!real) return;
  delete failedOutputs.value[real.id];
  void loadOutputPreview(real);
}

function handleGalleryMediaError(modalItem: ColabOneGalleryModalItem) {
  const real = outputs.value.find((o) => o.id === modalItem.id);
  if (real) {
    onOutputMediaError(real);
  }
}

function handleGalleryDownloadItem(modalItem: ColabOneGalleryModalItem) {
  const real = outputs.value.find((o) => o.id === modalItem.id);
  if (real) {
    void exportOutput(real);
  }
}

const refiningHandOutputs = ref<Record<string, boolean>>({});

async function handleGalleryRefineHands(
  modalItem: ColabOneGalleryModalItem,
  providerId: "openai" | "volcengine",
  audience: string,
) {
  if (!modalItem?.id || refiningHandOutputs.value[modalItem.id]) return;
  refiningHandOutputs.value = {
    ...refiningHandOutputs.value,
    [modalItem.id]: true,
  };
  try {
    const res = await colabOneCommand<{
      ok?: boolean;
      output_id?: string;
    }>("fashion.output.refine_hands", {
      output_id: modalItem.id,
      provider_id: providerId,
      audience: audience || "auto",
    });
    emit("sync");
    emit("notify", t("outputGallery.refineHandsSuccess"), "success");
    if (res?.output_id && galleryModalOpen.value) {
      galleryModalInitialItemId.value = res.output_id;
    }
  } catch (e) {
    reportError(e);
  } finally {
    const next = { ...refiningHandOutputs.value };
    delete next[modalItem.id];
    refiningHandOutputs.value = next;
  }
}

function handleGalleryDeleteItem(modalItem: ColabOneGalleryModalItem) {
  const real = outputs.value.find((o) => o.id === modalItem.id);
  if (real) {
    void deleteOutput(real);
  }
}

function resolveGalleryModalMediaSrc(
  modalItem: ColabOneGalleryModalItem,
): string {
  return streamUrls.value[modalItem.id] || blobUrls.value[modalItem.id] || "";
}

function isGalleryModalItemLoading(
  modalItem: ColabOneGalleryModalItem,
): boolean {
  return Boolean(fetchingOutputs.value[modalItem.id]);
}

function isGalleryModalItemAvailable(
  modalItem: ColabOneGalleryModalItem,
): boolean {
  const real = outputs.value.find((o) => o.id === modalItem.id);
  return real ? canLoadOutputAsset(real) : Boolean(modalItem.available);
}

function getGalleryModalItemError(modalItem: ColabOneGalleryModalItem): string {
  if (failedOutputs.value[modalItem.id]) {
    return (
      formatOutputPreviewError(failedOutputs.value[modalItem.id]) ||
      t("outputGallery.loadFailedRetry")
    );
  }
  const real = outputs.value.find((o) => o.id === modalItem.id);
  if (real && isOutputTooLargeForPreview(real)) {
    return t(
      isShareMode.value
        ? "comfy.sharePreviewTooLarge"
        : "comfy.videoPreviewTooLarge",
      { size: formatComfyByteSize(real.size) },
    );
  }
  return "";
}

function canDeleteGalleryModalItem(
  modalItem: ColabOneGalleryModalItem,
): boolean {
  const real = outputs.value.find((o) => o.id === modalItem.id);
  if (
    !real ||
    isItemParentGroupBusy(real.id) ||
    exportingOutputs.value[real.id] ||
    exportingDriveOutputs.value[real.id] ||
    deletingOutputs.value[real.id]
  ) {
    return false;
  }
  return canDeleteOutputItem(real);
}

function toggleOutputMultiSelect() {
  if (isShareMode.value) return;
  if (!outputMultiSelectMode.value && displayedGroupedOutputs.value.length === 0) {
    return;
  }
  outputMultiSelectMode.value = !outputMultiSelectMode.value;
  if (!outputMultiSelectMode.value) {
    selectedOutputGroupIds.value = [];
    lastSelectedOutputGroupId.value = "";
  }
}

function toggleOutputGroupSelection(
  groupId: string,
  event?: { shiftKey?: boolean; nativeEvent?: { shiftKey?: boolean } } | Event,
) {
  const shiftPressed = Boolean(
    event &&
      (("shiftKey" in event && Boolean((event as MouseEvent).shiftKey)) ||
        ("nativeEvent" in event &&
          Boolean(
            (event as { nativeEvent?: { shiftKey?: boolean } }).nativeEvent
              ?.shiftKey,
          ))),
  );
  if (shiftPressed && lastSelectedOutputGroupId.value) {
    const orderedIds = displayedGroupedOutputs.value.map((g) => g.id);
    const anchorIdx = orderedIds.indexOf(lastSelectedOutputGroupId.value);
    const targetIdx = orderedIds.indexOf(groupId);
    if (anchorIdx !== -1 && targetIdx !== -1) {
      const start = Math.min(anchorIdx, targetIdx);
      const end = Math.max(anchorIdx, targetIdx);
      const rangeIds = orderedIds.slice(start, end + 1);
      const shouldSelect = !selectedOutputGroupIdSet.value.has(groupId);
      if (shouldSelect) {
        const nextSet = new Set(selectedOutputGroupIds.value);
        for (const id of rangeIds) {
          nextSet.add(id);
        }
        selectedOutputGroupIds.value = Array.from(nextSet);
      } else {
        const removeSet = new Set(rangeIds);
        selectedOutputGroupIds.value = selectedOutputGroupIds.value.filter(
          (id) => !removeSet.has(id),
        );
      }
      lastSelectedOutputGroupId.value = groupId;
      return;
    }
  }
  if (selectedOutputGroupIdSet.value.has(groupId)) {
    selectedOutputGroupIds.value = selectedOutputGroupIds.value.filter(
      (id) => id !== groupId,
    );
  } else {
    selectedOutputGroupIds.value = [...selectedOutputGroupIds.value, groupId];
  }
  lastSelectedOutputGroupId.value = groupId;
}

function selectAllOutputGroups() {
  selectedOutputGroupIds.value = displayedGroupedOutputs.value.map((g) => g.id);
  lastSelectedOutputGroupId.value =
    displayedGroupedOutputs.value[displayedGroupedOutputs.value.length - 1]
      ?.id || "";
}

function clearOutputGroupSelection() {
  selectedOutputGroupIds.value = [];
  lastSelectedOutputGroupId.value = "";
}

function openOutputShareForGroups(groupIds: string[]) {
  if (isShareMode.value) return;
  const idSet = new Set(groupIds);
  const itemIdsToMark: string[] = [];
  for (const grp of groupedOutputs.value) {
    if (idSet.has(grp.id)) {
      for (const it of grp.items) {
        itemIdsToMark.push(it.id);
      }
    }
  }
  if (itemIdsToMark.length > 0) {
    markOutputItemsRead(itemIdsToMark);
  }
  emit("clearOutputShareCreated");
  emit("refreshOutputShares");
  outputShareModalInitialTab.value = "create";
  outputShareModalInitialGroupIds.value = [...groupIds];
  outputShareModalOpen.value = true;
}

function openOutputShareManage() {
  if (isShareMode.value) return;
  emit("clearOutputShareCreated");
  emit("refreshOutputShares");
  outputShareModalInitialTab.value = "manage";
  outputShareModalInitialGroupIds.value = [];
  outputShareModalOpen.value = true;
}

function openMultiSelectShare() {
  if (!selectedOutputGroupIds.value.length) return;
  const ids = [...selectedOutputGroupIds.value];
  outputMultiSelectMode.value = false;
  selectedOutputGroupIds.value = [];
  lastSelectedOutputGroupId.value = "";
  openOutputShareForGroups(ids);
}

function closeOutputShareModal() {
  outputShareModalOpen.value = false;
  emit("clearOutputShareCreated");
}

// ---------------------------------------------------------------------------
// Outputs Drawer Read / Unread Indicators (Per-Host / Per-Share Isolated)
// ---------------------------------------------------------------------------
const outputsReadStorageKey = computed(() =>
  getColabOneOutputsReadStorageKey(
    isShareMode.value ? colabOneWorkflowShareId.value : "",
  ),
);

const outputsReadState = ref<ColabOneOutputsReadState>(
  loadColabOneOutputsReadState(outputsReadStorageKey.value),
);

watch(outputsReadStorageKey, (nextKey) => {
  outputsReadState.value = loadColabOneOutputsReadState(nextKey);
});

watch(
  [() => props.loading, outputs, outputsReadStorageKey],
  ([loading, list, key]) => {
    if (loading) return;
    if (!outputsReadState.value.initialized) {
      const next = initializeColabOneOutputsReadBaseline(
        outputsReadState.value,
        list,
      );
      outputsReadState.value = next;
      saveColabOneOutputsReadState(key, next);
    }
  },
  { immediate: true },
);

function updateOutputsReadState(next: ColabOneOutputsReadState) {
  outputsReadState.value = next;
  saveColabOneOutputsReadState(outputsReadStorageKey.value, next);
}

function onPanelStorageEvent(evt: StorageEvent) {
  if (
    !isShareMode.value &&
    (!evt.key || evt.key === COLABONE_STORAGE_KEYS.comfyPinnedWorkflows)
  ) {
    pinnedWorkflowKeys.value = readColabOnePinnedWorkflows();
  }
  if (!evt.key || evt.key === COLABONE_STORAGE_KEYS.comfyOutputsViewMode) {
    outputsViewMode.value = readColabOneOutputsViewMode();
  }
  if (evt.key && evt.key !== outputsReadStorageKey.value) return;
  outputsReadState.value = loadColabOneOutputsReadState(
    outputsReadStorageKey.value,
  );
}

function isOutputGroupUnread(group: ColabOneOutputGroup): boolean {
  return isColabOneOutputGroupUnread(group.items, outputsReadState.value);
}

function isOutputItemUnread(item: WorkflowOutput): boolean {
  return isColabOneOutputUnread(item, outputsReadState.value);
}

const unreadOutputGroupCount = computed(() => {
  let count = 0;
  for (const grp of groupedOutputs.value) {
    if (isOutputGroupUnread(grp)) {
      count += 1;
    }
  }
  return count;
});

const outputWorkflowSummary = computed(() =>
  buildColabOneOutputWorkflowFilterSummary(
    groupedOutputs.value,
    outputWorkflowBuckets.value,
    {
      isGroupUnread: isOutputGroupUnread,
      resolveFallbackLabel: (rawName) => tb(rawName),
      otherLabel: t("comfy.outputsFilterOtherWorkflow"),
    },
  ),
);

const activeOutputsWorkflowLabel = computed(() => {
  const key = activeOutputsWorkflowFilterKey.value;
  if (!key || key === COLABONE_OUTPUT_WORKFLOW_FILTER_ALL) return "";
  const matchedOption = outputWorkflowSummary.value.options.find(
    (o) => o.key === key,
  );
  if (matchedOption) return matchedOption.label;
  if (scopedOutputsStudioEntry.value) {
    return studioEntryDisplayName(scopedOutputsStudioEntry.value);
  }
  if (isOutputsWorkflowScoped.value && outputsWorkflowScopeFallbackLabel.value) {
    return outputsWorkflowScopeFallbackLabel.value;
  }
  return key === COLABONE_OUTPUT_WORKFLOW_FILTER_OTHER
    ? t("comfy.outputsFilterOtherWorkflow")
    : key;
});

const showOutputsWorkflowFilterBar = computed(() => {
  if (isOutputsWorkflowScoped.value) return false;
  if (isShareMode.value) {
    return (
      studioEntries.value.length > 1 ||
      outputWorkflowSummary.value.options.length > 1
    );
  }
  return outputWorkflowSummary.value.options.length > 0;
});

function getStudioEntryOutputCount(
  entry: ColabOneStudioWorkflowEntry,
): number {
  return (
    outputWorkflowSummary.value.countByKey[studioEntryOutputBucketKey(entry)] ||
    0
  );
}

function getStudioEntryUnreadOutputCount(
  entry: ColabOneStudioWorkflowEntry,
): number {
  return (
    outputWorkflowSummary.value.unreadByKey[
      studioEntryOutputBucketKey(entry)
    ] || 0
  );
}

const visibleOutputsUnreadCount = computed(() => {
  if (!isOutputsWorkflowFiltered.value) {
    return unreadOutputGroupCount.value;
  }
  return (
    outputWorkflowSummary.value.unreadByKey[
      activeOutputsWorkflowFilterKey.value
    ] || 0
  );
});

const outputsViewModeOptions = computed(() => [
  {
    value: "cards" as const,
    payload: {
      label: t("comfy.outputsViewCards"),
      tooltip: t("comfy.outputsViewCardsTooltip"),
    },
  },
  {
    value: "list" as const,
    payload: {
      label: t("comfy.outputsViewList"),
      tooltip: t("comfy.outputsViewListTooltip"),
    },
  },
]);

const outputsSortState = computed(() =>
  parseColabOneOutputSortKey(outputsSortKey.value),
);

const outputsSortOptions = computed<
  Array<{ value: ColabOneOutputSortKey; label: string }>
>(() => {
  const opts: Array<{ value: ColabOneOutputSortKey; label: string }> = [
    { value: "createdAt:desc", label: t("comfy.outputsSortNewest") },
    { value: "createdAt:asc", label: t("comfy.outputsSortOldest") },
    { value: "size:desc", label: t("comfy.outputsSortSizeDesc") },
  ];
  if (outputsSortKey.value === "size:asc") {
    opts.push({ value: "size:asc", label: t("comfy.outputsSortSizeAsc") });
  }
  opts.push({
    value: "elapsed:desc",
    label: t("comfy.outputsSortElapsedDesc"),
  });
  if (outputsSortKey.value === "elapsed:asc") {
    opts.push({
      value: "elapsed:asc",
      label: t("comfy.outputsSortElapsedAsc"),
    });
  }
  if (!isShareMode.value) {
    opts.push({ value: "cu:desc", label: t("comfy.outputsSortCuDesc") });
    if (outputsSortKey.value === "cu:asc") {
      opts.push({ value: "cu:asc", label: t("comfy.outputsSortCuAsc") });
    }
  }
  opts.push({ value: "name:asc", label: t("comfy.outputsSortNameAsc") });
  if (outputsSortKey.value === "name:desc") {
    opts.push({ value: "name:desc", label: t("comfy.outputsSortNameDesc") });
  }
  return opts;
});

const hasActiveOutputsLocalFilter = computed(
  () =>
    outputsSearchQuery.value.trim().length > 0 ||
    outputsKindFilter.value !== "all" ||
    outputsUnreadOnly.value,
);

const hasActiveOutputsQueryReset = computed(
  () =>
    hasActiveOutputsLocalFilter.value ||
    outputsSortKey.value !== "createdAt:desc",
);

const showOutputsQueryBar = computed(
  () =>
    filteredGroupedOutputs.value.length > 0 ||
    hasActiveOutputsQueryReset.value,
);

function getOutputListRowPrimaryItem(
  group: ColabOneOutputGroup,
): WorkflowOutput | null {
  if (group.drama && group.drama.kind !== "intermediate") {
    const active = getActiveDramaCutItem(group);
    if (active) return active;
  }
  return group.items[0] ?? null;
}

const displayedGroupedOutputs = computed<ColabOneOutputGroup[]>(() =>
  filterAndSortColabOneOutputGroups(filteredGroupedOutputs.value, {
    searchQuery: outputsSearchQuery.value,
    kindFilter: outputsKindFilter.value,
    unreadOnly: outputsUnreadOnly.value,
    sortKey: outputsSortKey.value,
    isGroupUnread: isOutputGroupUnread,
    getExtraSearchText: (group) => {
      const primary = getOutputListRowPrimaryItem(group);
      const titleInfo =
        group.isAlbum || group.drama
          ? getOutputGroupTitleInfo(group)
          : primary
            ? getOutputItemTitleInfo(primary)
            : null;
      const summary = group.taskId
        ? tb(taskSummaryById.value.get(group.taskId) || "")
        : primary?.task_id
          ? tb(taskSummaryById.value.get(primary.task_id) || "")
          : "";
      const provHint = primary ? getOutputProvenanceSummaryHint(primary) : "";
      const wfTranslated = group.workflowName ? tb(group.workflowName) : "";
      return [
        titleInfo?.compactTitle || "",
        titleInfo?.fullTooltip || "",
        primary?.filename || "",
        summary,
        provHint,
        wfTranslated,
      ]
        .filter(Boolean)
        .join(" ");
    },
    getSortName: (group) => {
      const primary = getOutputListRowPrimaryItem(group);
      if (group.isAlbum) {
        return getOutputGroupTitleInfo(group).compactTitle || group.title;
      }
      return (
        primary?.filename ||
        (primary ? getOutputItemTitleInfo(primary).compactTitle : "") ||
        group.title
      );
    },
  }),
);

const displayedOutputListRows = computed(() =>
  displayedGroupedOutputs.value.map((group) => ({
    group,
    primaryItem: getOutputListRowPrimaryItem(group),
  })),
);

function getOutputListRowTitleInfo(group: ColabOneOutputGroup) {
  if (group.drama) {
    return getOutputGroupTitleInfo(group);
  }
  const primary = getOutputListRowPrimaryItem(group);
  if (group.isAlbum || !primary) {
    return getOutputGroupTitleInfo(group);
  }
  return getOutputItemTitleInfo(primary);
}

function getOutputListRowTaskSummary(group: ColabOneOutputGroup): string {
  const primary = getOutputListRowPrimaryItem(group);
  const tid = group.taskId || primary?.task_id || "";
  if (!tid) return "";
  const raw = taskSummaryById.value.get(tid) || "";
  return raw ? tb(raw) : "";
}

function getOutputListRowCoverItem(
  group: ColabOneOutputGroup,
): WorkflowOutput | null {
  if (group.drama && group.drama.kind !== "intermediate") {
    const active = getActiveDramaCutItem(group);
    if (active) return active;
  }
  return group.coverItems[0] || group.items[0] || null;
}

function getOutputListRowProvenanceKey(group: ColabOneOutputGroup): string {
  const primary = getOutputListRowPrimaryItem(group);
  return group.isAlbum ? group.id : primary?.id || group.id;
}

function getOutputListRowProvenanceHint(group: ColabOneOutputGroup): string {
  const item = getOutputListRowPrimaryItem(group);
  if (!item) return "";
  const rc = resolveColabOneOutputRunConfig(item);
  const eng = formatColabOneShortEngineName(rc?.engine, rc?.engine_label);
  const gpu = formatColabOneShortGPUName(
    rc?.gpu_name || item.gpu_name || item.provider_name,
  );
  const compactTitle = getOutputListRowTitleInfo(group).compactTitle.toLowerCase();
  const engAlreadyInTitle = Boolean(
    eng && compactTitle.includes(eng.toLowerCase()),
  );
  if (engAlreadyInTitle && gpu) {
    return gpu;
  }
  if (gpu && !eng) {
    return gpu;
  }
  if (eng && gpu && gpu.toLowerCase() !== eng.toLowerCase()) {
    return `${eng} · ${gpu}`;
  }
  return gpu || eng || getOutputProvenanceSummaryHint(item);
}

function getOutputListRowElapsed(group: ColabOneOutputGroup): number {
  const primary = getOutputListRowPrimaryItem(group);
  return group.isAlbum ? group.totalElapsed : primary?.elapsed || 0;
}

function getOutputListRowSize(group: ColabOneOutputGroup): number {
  if (group.drama && group.drama.kind !== "intermediate") {
    const active = getActiveDramaCutItem(group);
    if (active && Number.isFinite(active.size) && active.size > 0) {
      return active.size;
    }
  }
  return group.totalSize;
}

function getOutputListRowCUBadge(group: ColabOneOutputGroup): string {
  if (group.isAlbum) return formatGroupCUBadge(group);
  const primary = getOutputListRowPrimaryItem(group);
  return primary ? formatOutputCUBadge(primary) : "";
}

function getOutputListRowCUTooltip(group: ColabOneOutputGroup): string {
  if (group.isAlbum) return formatGroupCUTooltip(group);
  const primary = getOutputListRowPrimaryItem(group);
  return primary ? formatOutputCUTooltip(primary) : "";
}

function formatOutputCreatedAtParts(epochSeconds: number | null | undefined): {
  date: string;
  time: string;
} | null {
  const formatted = formatOutputCreatedAt(epochSeconds);
  if (!formatted) return null;
  const idx = formatted.indexOf(" ");
  if (idx > 0) {
    return {
      date: formatted.slice(0, idx),
      time: formatted.slice(idx + 1),
    };
  }
  return { date: formatted, time: "" };
}

function openOutputListRowPreview(group: ColabOneOutputGroup, event?: Event) {
  if (outputMultiSelectMode.value) {
    toggleOutputGroupSelection(group.id, event);
    return;
  }
  if (group.drama?.kind === "intermediate") {
    openDramaIntermediateModal(group);
    return;
  }
  if (group.drama) {
    openDramaReviewForGroup(group);
    return;
  }
  const primary = getOutputListRowPrimaryItem(group);
  if (!primary) return;
  openOutputGallery(group, primary.id, "stage");
}

watch(activeOutputsWorkflowFilterKey, () => {
  deleteConfirmOutputId.value = "";
  lastSelectedOutputGroupId.value = "";
  outputsQueueStripExpanded.value = false;
  clearInlineAutoplay();
});

watch([outputsSearchQuery, outputsKindFilter, outputsUnreadOnly], () => {
  deleteConfirmOutputId.value = "";
});

watch(
  () => visibleQueuedWorkflowTasksInOutputs.value.length,
  (count) => {
    if (count === 0) {
      outputsQueueStripExpanded.value = false;
    }
  },
);

watch(isOutputsWorkflowScoped, (scoped) => {
  if (scoped) {
    outputsWorkflowFilterMenuOpen.value = false;
  }
});

watch(
  [
    activeOutputsWorkflowFilterKey,
    outputsViewMode,
    () => displayedGroupedOutputs.value.map((g) => g.id).join(","),
  ],
  () => {
    if (selectedOutputGroupIds.value.length > 0) {
      const visibleSet = new Set(displayedGroupedOutputs.value.map((g) => g.id));
      const kept = selectedOutputGroupIds.value.filter((id) =>
        visibleSet.has(id),
      );
      if (kept.length !== selectedOutputGroupIds.value.length) {
        selectedOutputGroupIds.value = kept;
      }
    }
    if (
      outputMultiSelectMode.value &&
      displayedGroupedOutputs.value.length === 0
    ) {
      outputMultiSelectMode.value = false;
      lastSelectedOutputGroupId.value = "";
    }
    if (outputsDrawerOpen.value && !disposed) {
      void nextTick(() => {
        if (!disposed && outputsDrawerOpen.value) {
          ensureOutputCardObserver();
          triggerRecentImagePreviews();
        }
      });
    }
  },
);

watch(
  () => outputWorkflowSummary.value.options.map((o) => o.key).join(","),
  () => {
    if (
      !isOutputsWorkflowScoped.value &&
      outputsWorkflowFilterKey.value !== COLABONE_OUTPUT_WORKFLOW_FILTER_ALL &&
      !outputWorkflowSummary.value.options.some(
        (o) => o.key === outputsWorkflowFilterKey.value,
      )
    ) {
      outputsWorkflowFilterKey.value = COLABONE_OUTPUT_WORKFLOW_FILTER_ALL;
    }
  },
);

function markOutputItemsRead(ids: readonly string[]) {
  if (!ids.length) return;
  updateOutputsReadState(markColabOneOutputsRead(outputsReadState.value, ids));
}

function markOutputGroupRead(group: ColabOneOutputGroup | null | undefined) {
  if (!group?.items.length) return;
  markOutputItemsRead(group.items.map((it) => it.id));
}

function toggleOutputGroupRead(group: ColabOneOutputGroup) {
  if (!group.items.length) return;
  if (isOutputGroupUnread(group)) {
    markOutputGroupRead(group);
    return;
  }
  const primary = group.items.filter((it) => !it.is_inspect);
  const targets = primary.length > 0 ? primary : group.items;
  updateOutputsReadState(
    markColabOneOutputsUnread(
      outputsReadState.value,
      targets.map((it) => it.id),
    ),
  );
}

function toggleOutputItemRead(item: WorkflowOutput) {
  if (!item?.id) return;
  if (isOutputItemUnread(item)) {
    markOutputItemsRead([item.id]);
  } else {
    updateOutputsReadState(
      markColabOneOutputsUnread(outputsReadState.value, [item.id]),
    );
  }
}

function handleMarkAllOutputsRead() {
  if (!isOutputsWorkflowFiltered.value) {
    updateOutputsReadState(
      markAllColabOneOutputsRead(outputsReadState.value, outputs.value),
    );
    return;
  }
  const unreadItemIds: string[] = [];
  for (const grp of filteredGroupedOutputs.value) {
    for (const it of grp.items) {
      if (isOutputItemUnread(it)) {
        unreadItemIds.push(it.id);
      }
    }
  }
  markOutputItemsRead(unreadItemIds);
}

// ---------------------------------------------------------------------------
// Output Provenance Badges, Smart Titles, Config Export/Import & Presets
// ---------------------------------------------------------------------------
const expandedOutputProvenanceIds = ref<Record<string, boolean>>({});
const workflowPresets = ref<ColabOneWorkflowPreset[]>([]);
const workflowPresetsLoading = ref(false);
const workflowPresetsSaving = ref(false);
const workflowPresetsDeletingId = ref("");
const presetsPopoverOpen = ref(false);
const deletePresetConfirmId = ref("");

function getDrawerMorePopupContainer(triggerNode?: HTMLElement): HTMLElement {
  return (
    (triggerNode?.closest(".co-comfy-drawer-more-menu") as HTMLElement | null) ||
    document.body
  );
}

watch(
  [paramDrawerOpen, () => selectedWorkflow.value?.id ?? ""] as const,
  ([open, workflowId], prev) => {
    if (prev && open === prev[0] && workflowId === prev[1]) {
      return;
    }
    deletePresetConfirmId.value = "";
    presetsPopoverOpen.value = false;
  },
);

watch(presetsPopoverOpen, (open) => {
  if (!open) {
    deletePresetConfirmId.value = "";
  }
});

const savePresetModalOpen = ref(false);
const savePresetName = ref("");
const savePresetNote = ref("");
const savePresetPendingConfig = ref<ColabOneOutputRunConfig | null>(null);
const configImportInputRef = ref<HTMLInputElement | null>(null);

interface ColabOneOutputConfigDetailTarget {
  itemId: string;
  fallbackItem: WorkflowOutput;
  groupId: string;
  titleHint: string;
  totalSize: number;
  totalElapsed: number;
  cuBadge: string;
  itemCount: number;
}
const outputConfigDetailOpen = ref(false);
const outputConfigDetailTarget = ref<ColabOneOutputConfigDetailTarget | null>(
  null,
);
const outputConfigDetailLiveItem = computed<WorkflowOutput | null>(() => {
  const target = outputConfigDetailTarget.value;
  if (!target) return null;
  if (target.groupId) {
    const liveGroup = groupedOutputs.value.find((g) => g.id === target.groupId);
    if (liveGroup?.items?.[0]) return liveGroup.items[0];
  }
  const liveItem = outputs.value.find((o) => o.id === target.itemId);
  return liveItem || target.fallbackItem;
});
const outputConfigDetailWorkflow = computed<WorkflowTemplate | null>(() => {
  const item = outputConfigDetailLiveItem.value;
  if (!item) return null;
  const rc = resolveColabOneOutputRunConfig(item);
  const wfId = String(rc?.workflow_id || item.workflow_id || "").trim();
  if (!wfId) return null;
  return (props.state.workflows || []).find((w) => w.id === wfId) || null;
});

function openOutputConfigDetailForGroup(group: ColabOneOutputGroup | null) {
  const primary = group?.items?.[0];
  if (!group || !primary) return;
  markOutputGroupRead(group);
  outputConfigDetailTarget.value = {
    itemId: primary.id,
    fallbackItem: primary,
    groupId: group.id,
    titleHint: getOutputGroupTitleInfo(group).compactTitle,
    totalSize: group.totalSize,
    totalElapsed: group.totalElapsed,
    cuBadge: !isShareMode.value ? formatGroupCUBadge(group) : "",
    itemCount: group.items.length,
  };
  outputConfigDetailOpen.value = true;
}

function openOutputConfigDetailForItem(item: WorkflowOutput | null | undefined) {
  if (!item) return;
  markOutputItemsRead([item.id]);
  outputConfigDetailTarget.value = {
    itemId: item.id,
    fallbackItem: item,
    groupId: "",
    titleHint: getOutputItemTitleInfo(item).compactTitle,
    totalSize: item.size || 0,
    totalElapsed: item.elapsed || 0,
    cuBadge: !isShareMode.value ? formatOutputCUBadge(item) : "",
    itemCount: 1,
  };
  outputConfigDetailOpen.value = true;
}

function closeOutputConfigDetail() {
  outputConfigDetailOpen.value = false;
}

const currentWorkflowPresets = computed<ColabOneWorkflowPreset[]>(() => {
  const wf = selectedWorkflow.value;
  if (!wf) return [];
  if (activeDigitalHumanGroup.value) {
    const groupIds = new Set(
      activeDigitalHumanGroup.value.workflows.map((w) => w.id),
    );
    return workflowPresets.value.filter((p) => groupIds.has(p.workflow_id));
  }
  return workflowPresets.value.filter((p) => p.workflow_id === wf.id);
});

watch(
  [
    () => Boolean(isShareMode.value && sharePaused.value),
    () => currentWorkflowPresets.value.map((p) => p.id).join(","),
  ] as const,
  ([paused]) => {
    if (
      paused ||
      (deletePresetConfirmId.value &&
        !currentWorkflowPresets.value.some(
          (p) => p.id === deletePresetConfirmId.value,
        ))
    ) {
      deletePresetConfirmId.value = "";
    }
  },
);

function isOutputProvenanceExpanded(key: string): boolean {
  return Boolean(expandedOutputProvenanceIds.value[key]);
}

function toggleOutputProvenance(key: string) {
  expandedOutputProvenanceIds.value = {
    ...expandedOutputProvenanceIds.value,
    [key]: !expandedOutputProvenanceIds.value[key],
  };
}

function isGroupProtectedByAdminShare(group: ColabOneOutputGroup): boolean {
  return (
    isShareMode.value &&
    group.items.some((it) => Boolean(it.protected_by_admin_share))
  );
}

function getOutputGroupTitleInfo(group: ColabOneOutputGroup) {
  if (group.drama) {
    const activeItem = getActiveDramaCutItem(group) || group.items[0];
    const activeCut =
      group.drama.versionCuts?.find((c) => c.itemId === activeItem?.id)
        ?.cutLabel || group.drama.cutLabel;
    const compactTitle =
      group.drama.kind === "intermediate"
        ? group.drama.displayTitle
        : group.drama.kind === "compilation"
          ? `《${group.drama.seriesName}》${group.drama.stageLabel || "全剧合集"}${activeCut ? ` · ${activeCut}` : ""}`
          : group.drama.episodeNumber !== null
            ? `第 ${group.drama.episodeNumber} 集${group.drama.episodeTitle ? ` 《${group.drama.episodeTitle}》` : ""}${activeCut ? ` · ${activeCut}` : ""}`
            : `《${group.drama.seriesName}》${activeCut ? ` · ${activeCut}` : ""}`;
    const fullTooltip = [
      `《${group.drama.seriesName}》`,
      compactTitle,
      activeItem?.filename || "",
    ]
      .filter(Boolean)
      .join(" · ");
    return {
      compactTitle,
      fullTooltip,
      seqLabel: "",
    };
  }
  const primary = group.items[0];
  return buildColabOneOutputTitleInfo(
    primary,
    group.workflowName ? tb(group.workflowName) : t("comfy.defaultWorkflowName"),
  );
}

function getOutputItemTitleInfo(item: WorkflowOutput) {
  return buildColabOneOutputTitleInfo(
    item,
    item.workflow_name
      ? tb(normalizeColabOneWorkflowDisplayName(item.workflow_name))
      : t("comfy.defaultWorkflowName"),
  );
}

function getOutputProvenanceBadges(
  item: WorkflowOutput | null | undefined,
  overrideElapsed?: number,
) {
  if (!item) return [];
  return buildColabOneProvenanceBadges(
    overrideElapsed && overrideElapsed > 0
      ? { ...item, elapsed: overrideElapsed }
      : item,
    {
      engine: t("outputProvenance.labelEngine"),
      gpu: t("outputProvenance.labelGpu"),
      model: t("outputProvenance.labelModel"),
      aiModel: t("outputProvenance.labelAiModel"),
      handRefiner: t("outputProvenance.labelHandRefiner"),
      elapsed: t("outputProvenance.labelElapsed"),
      aspect: t("outputProvenance.labelAspect"),
      scene: t("outputProvenance.labelScene"),
      steps: t("outputProvenance.labelSteps"),
      seed: t("outputProvenance.labelSeed"),
      tts: t("outputProvenance.labelTts"),
      vsr: t("outputProvenance.labelVsr"),
    },
    formatOutputElapsed,
  );
}

function getOutputProvenanceSummaryHint(
  item: WorkflowOutput | null | undefined,
): string {
  if (!item) return "";
  const rc = resolveColabOneOutputRunConfig(item);
  const parts: string[] = [];
  const eng = formatColabOneShortEngineName(rc?.engine, rc?.engine_label);
  if (eng) parts.push(eng);
  const gpu = formatColabOneShortGPUName(
    rc?.gpu_name || item.gpu_name || item.provider_name,
  );
  if (gpu && gpu.toLowerCase() !== eng.toLowerCase()) parts.push(gpu);
  return parts.join(" · ");
}

function hasOutputReusableConfig(
  item: WorkflowOutput | null | undefined,
): boolean {
  return Boolean(resolveColabOneOutputRunConfig(item));
}

async function refreshWorkflowPresets() {
  if (workflowPresetsLoading.value) return;
  workflowPresetsLoading.value = true;
  try {
    workflowPresets.value = await colabOneListWorkflowPresets();
  } catch {
    // Non-fatal: presets list stays at previous state.
  } finally {
    workflowPresetsLoading.value = false;
  }
}

watch([paramDrawerOpen, selectedWorkflowId] as const, ([open]) => {
  if (open) {
    void refreshWorkflowPresets();
  }
});

function buildCurrentFormRunConfig(): ColabOneOutputRunConfig | null {
  const wf = selectedWorkflow.value;
  if (!wf) return null;
  const rawParams: Record<string, unknown> = {};
  for (const field of wf.fields) {
    if (field.field_type === "image" || field.field_type === "audio") continue;
    if (
      field.key === "pipeline.photo_meta" ||
      field.key === "pipeline.model_photo_roles" ||
      field.key === "pipeline.garment_photo_roles" ||
      field.key.startsWith("pipeline.pose_ref_") ||
      field.key.startsWith("pipeline.pose_3d_")
    ) {
      continue;
    }
    const val = fieldValues.value[field.key];
    if (val !== undefined && val !== "") {
      rawParams[field.key] = val;
    }
  }
  const vals = fieldValues.value;
  const cfg: ColabOneOutputRunConfig = {
    schema_version: 1,
    workflow_id: wf.id,
    workflow_name: wf.name,
    params: rawParams,
  };
  if (wf.id === "fashion-tryon-h3") {
    const eng = String(vals["pipeline.tryon_engine"] || "minimax_h3").trim();
    cfg.engine = eng;
    cfg.engine_label = formatColabOneShortEngineName(eng, eng);
    const guard = String(vals["pipeline.hand_proportion_guard"] || "auto").trim();
    cfg.hand_guard = guard;
    const refiner =
      guard === "off"
        ? "off"
        : String(vals["pipeline.hand_refiner_engine"] || "colab_qwen_edit").trim();
    cfg.hand_refiner = refiner;
    const refinerLabel = formatColabOneShortHandRefiner(refiner, "", guard);
    if (refinerLabel) {
      cfg.hand_refiner_label = refinerLabel;
    }
    if (vals["pipeline.scene_preset"]) {
      cfg.scene_preset = String(vals["pipeline.scene_preset"]).trim();
    }
    if (vals["pipeline.aspect_preset"]) {
      cfg.aspect_preset = String(vals["pipeline.aspect_preset"]).trim();
    }
    if (vals["pipeline.precision_mode"] || vals["pipeline.precision"]) {
      cfg.quality_tier = String(
        vals["pipeline.precision_mode"] || vals["pipeline.precision"],
      ).trim();
    }
    if (Number.isFinite(Number(vals["pipeline.steps"])) && Number(vals["pipeline.steps"]) > 0) {
      cfg.steps = Math.floor(Number(vals["pipeline.steps"]));
    }
    if (vals["pipeline.seed"] !== undefined && vals["pipeline.seed"] !== "" && Number.isFinite(Number(vals["pipeline.seed"]))) {
      cfg.seed = Math.floor(Number(vals["pipeline.seed"]));
    }
    if (appliedFashionModelRef.value?.id) {
      cfg.fashion_model_id = appliedFashionModelRef.value.id;
    }
    if (appliedFashionModelRef.value?.name) {
      cfg.fashion_model_name = appliedFashionModelRef.value.name;
    }
  } else if (
    wf.id === "digital-human-infinitetalk" ||
    wf.id === "digital-human-longcat"
  ) {
    cfg.engine = wf.id === "digital-human-longcat" ? "longcat" : "infinitetalk";
    cfg.engine_label = formatColabOneShortEngineName(cfg.engine);
    if (vals["pipeline.tts_engine"]) {
      cfg.tts_engine = String(vals["pipeline.tts_engine"]).trim();
    }
    if (vals["pipeline.voice_preset"]) {
      cfg.voice_preset = String(vals["pipeline.voice_preset"]).trim();
    }
    if (vals["pipeline.upscale_mode"] || vals["pipeline.vsr_engine"]) {
      cfg.vsr_engine = String(
        vals["pipeline.upscale_mode"] || vals["pipeline.vsr_engine"],
      ).trim();
    }
    if (vals["pipeline.quality_preset"]) {
      cfg.quality_tier = String(vals["pipeline.quality_preset"]).trim();
    }
    const rawDhSteps =
      vals["pipeline.num_inference_steps"] ??
      vals["15.steps"] ??
      vals["pipeline.steps"];
    if (Number.isFinite(Number(rawDhSteps)) && Number(rawDhSteps) > 0) {
      cfg.steps = Math.floor(Number(rawDhSteps));
    }
    const rawDhSeed = vals["pipeline.seed"] ?? vals["15.seed"];
    if (
      rawDhSeed !== undefined &&
      rawDhSeed !== "" &&
      Number.isFinite(Number(rawDhSeed))
    ) {
      cfg.seed = Math.floor(Number(rawDhSeed));
    }
  } else {
    cfg.engine = "comfyui";
    cfg.engine_label = "ComfyUI";
  }
  return cfg;
}

async function applyRunConfigToWorkflow(
  cfg: ColabOneOutputRunConfig,
  sourceLabel = "",
) {
  if (
    isSubmittingAnyRun.value ||
    hasUploadingField.value ||
    (isShareMode.value && sharePaused.value)
  ) {
    return;
  }
  const targetWfId = String(cfg.workflow_id || "").trim();
  const targetWf = (props.state.workflows || []).find(
    (w) => w.id === targetWfId,
  );
  if (!targetWf) {
    emit(
      "notify",
      t("outputProvenance.errWorkflowNotFound", { id: targetWfId || "?" }),
      "warning",
    );
    return;
  }

  const isSiblingDigitalHuman = Boolean(
    activeDigitalHumanGroup.value?.workflows.some((w) => w.id === targetWf.id) &&
      selectedWorkflowId.value &&
      selectedWorkflowId.value !== targetWf.id,
  );
  if (isSiblingDigitalHuman) {
    switchDigitalHumanEngine(targetWf.id);
    outputsDrawerOpen.value = false;
    paramDrawerOpen.value = true;
    await nextTick();
  } else if (
    selectedWorkflowId.value !== targetWf.id ||
    !paramDrawerOpen.value
  ) {
    openWorkflowDrawer(targetWf.id, { preserveEngines: true });
    await nextTick();
  }

  // Cancel any in-flight async draft restore so it cannot overwrite the imported/reused config
  // and ensure scheduleDraftSave(true) persists immediately.
  ++draftRestoreGen;
  draftRestoring = false;
  draftWorkflowId = targetWf.id;

  const fieldByKey = new Map<string, WorkflowField>();
  for (const f of targetWf.fields) {
    fieldByKey.set(f.key, f);
  }

  const params: Record<string, unknown> = { ...(cfg.params || {}) };
  if (targetWf.id === "fashion-tryon-h3") {
    if (cfg.engine && params["pipeline.tryon_engine"] === undefined) {
      params["pipeline.tryon_engine"] = cfg.engine;
    }
    if (cfg.hand_guard && params["pipeline.hand_proportion_guard"] === undefined) {
      params["pipeline.hand_proportion_guard"] = cfg.hand_guard;
    }
    if (cfg.hand_refiner && cfg.hand_refiner !== "off" && params["pipeline.hand_refiner_engine"] === undefined) {
      params["pipeline.hand_refiner_engine"] = cfg.hand_refiner;
    }
    if (cfg.scene_preset && params["pipeline.scene_preset"] === undefined) {
      params["pipeline.scene_preset"] = cfg.scene_preset;
    }
    if (cfg.aspect_preset && params["pipeline.aspect_preset"] === undefined) {
      params["pipeline.aspect_preset"] = cfg.aspect_preset;
    }
    if (
      cfg.quality_tier &&
      params["pipeline.precision_mode"] === undefined &&
      params["pipeline.precision"] === undefined
    ) {
      params["pipeline.precision_mode"] = cfg.quality_tier;
    }
    if (
      params["pipeline.precision_mode"] === undefined &&
      params["pipeline.precision"] !== undefined
    ) {
      params["pipeline.precision_mode"] = params["pipeline.precision"];
    }
    if (cfg.steps && params["pipeline.steps"] === undefined) {
      params["pipeline.steps"] = cfg.steps;
    }
    if (typeof cfg.seed === "number" && params["pipeline.seed"] === undefined) {
      params["pipeline.seed"] = cfg.seed;
    }
    if (
      params["pipeline.pose_shots"] !== undefined &&
      params["pipeline.custom_pose_prompts"] === undefined &&
      fieldByKey.has("pipeline.custom_pose_prompts")
    ) {
      params["pipeline.custom_pose_prompts"] = "";
    }
  } else if (
    targetWf.id === "digital-human-infinitetalk" ||
    targetWf.id === "digital-human-longcat"
  ) {
    if (cfg.tts_engine && params["pipeline.tts_engine"] === undefined) {
      params["pipeline.tts_engine"] = cfg.tts_engine;
    }
    if (cfg.voice_preset && params["pipeline.voice_preset"] === undefined) {
      params["pipeline.voice_preset"] = cfg.voice_preset;
    }
    if (
      cfg.vsr_engine &&
      params["pipeline.upscale_mode"] === undefined &&
      params["pipeline.vsr_engine"] === undefined
    ) {
      params["pipeline.upscale_mode"] = cfg.vsr_engine;
    }
    if (
      params["pipeline.upscale_mode"] === undefined &&
      params["pipeline.vsr_engine"] !== undefined
    ) {
      params["pipeline.upscale_mode"] = params["pipeline.vsr_engine"];
    }
    if (cfg.quality_tier && params["pipeline.quality_preset"] === undefined) {
      params["pipeline.quality_preset"] = cfg.quality_tier;
    }
    const dhStepsKey =
      targetWf.id === "digital-human-longcat"
        ? "pipeline.num_inference_steps"
        : "15.steps";
    if (cfg.steps && params[dhStepsKey] === undefined) {
      params[dhStepsKey] = cfg.steps;
    }
    const dhSeedKey =
      targetWf.id === "digital-human-longcat" ? "pipeline.seed" : "15.seed";
    if (typeof cfg.seed === "number" && params[dhSeedKey] === undefined) {
      params[dhSeedKey] = cfg.seed;
    }
  }

  const activeMediaMeta: Record<string, ColabOneWorkflowDraftMediaMeta> = {};
  for (const f of targetWf.fields) {
    if (f.field_type !== "image" && f.field_type !== "audio") continue;
    if (draftMediaMeta.value[f.key]) {
      activeMediaMeta[f.key] = draftMediaMeta.value[f.key];
    } else if (pendingUploads.value[f.key]) {
      activeMediaMeta[f.key] = {
        id: "",
        filename: pendingUploads.value[f.key].filename,
        kind: f.field_type,
        mime: "",
        size: 0,
        sha256: "",
        updated_at: 0,
      };
    } else if (uploadedInputIds.value[f.key] || uploadedNames.value[f.key]) {
      activeMediaMeta[f.key] = {
        id: uploadedInputIds.value[f.key] || "",
        filename:
          uploadedNames.value[f.key] ||
          String(fieldValues.value[f.key] || ""),
        kind: f.field_type,
        mime: "",
        size: 0,
        sha256: "",
        updated_at: 0,
      };
    }
  }

  const sanitizedParams: Record<string, string | number | boolean> = {};
  const explicitParamKeys = new Set<string>();
  const SKIPPED_IMPORT_META_KEYS = new Set([
    "pipeline.photo_meta",
    "pipeline.model_photo_roles",
    "pipeline.garment_photo_roles",
  ]);
  for (const [key, rawVal] of Object.entries(params)) {
    if (
      SKIPPED_IMPORT_META_KEYS.has(key) ||
      key.startsWith("pipeline.pose_ref_") ||
      key.startsWith("pipeline.pose_3d_")
    ) {
      continue;
    }
    const field = fieldByKey.get(key);
    if (!field || field.field_type === "image" || field.field_type === "audio") {
      continue;
    }
    if (
      typeof rawVal === "string" ||
      (typeof rawVal === "number" && Number.isFinite(rawVal)) ||
      typeof rawVal === "boolean"
    ) {
      sanitizedParams[key] = rawVal;
      explicitParamKeys.add(key);
    }
  }
  for (const metaKey of SKIPPED_IMPORT_META_KEYS) {
    const existingVal = fieldValues.value[metaKey];
    if (typeof existingVal === "string" && existingVal) {
      sanitizedParams[metaKey] = existingVal;
    }
  }

  const baseDefaults = defaultFieldValues(
    targetWf.fields,
    colabOneLocaleCode.value,
  );
  const nextValues = mergeColabOneWorkflowDraftFields(
    targetWf.fields,
    sanitizedParams,
    colabOneLocaleCode.value,
    activeMediaMeta,
  );

  let appliedCount = 0;
  for (const key of explicitParamKeys) {
    const field = fieldByKey.get(key);
    if (!field) continue;
    const rawVal = sanitizedParams[key];
    if (field.field_type === "boolean") {
      const normalized =
        typeof rawVal === "boolean"
          ? rawVal
          : typeof rawVal === "string"
            ? rawVal.trim().toLowerCase() === "true" ||
              rawVal.trim().toLowerCase() === "1"
              ? true
              : rawVal.trim().toLowerCase() === "false" ||
                  rawVal.trim().toLowerCase() === "0"
                ? false
                : undefined
            : undefined;
      if (normalized !== undefined && nextValues[key] === normalized) {
        appliedCount += 1;
      }
    } else if (field.field_type === "integer" || field.field_type === "number") {
      if (
        (typeof rawVal === "string" && rawVal.trim() === "") ||
        (typeof rawVal === "number" && Number.isFinite(rawVal)) ||
        (typeof rawVal === "string" && Number.isFinite(Number(rawVal.trim())))
      ) {
        appliedCount += 1;
      }
    } else if (field.field_type === "select") {
      const candidate =
        typeof rawVal === "string" ||
        (typeof rawVal === "number" && Number.isFinite(rawVal))
          ? String(rawVal).trim()
          : "";
      if (
        candidate &&
        (nextValues[key] === candidate ||
          (field.key === "pipeline.voice_preset" &&
            candidate.toLowerCase() === "custom" &&
            nextValues[key] === "custom"))
      ) {
        appliedCount += 1;
      }
    } else if (field.field_type === "text" || field.field_type === "textarea") {
      if (typeof rawVal === "string" && nextValues[key] === rawVal) {
        appliedCount += 1;
      }
    } else if (nextValues[key] !== baseDefaults[key]) {
      appliedCount += 1;
    }
  }

  fieldValues.value = nextValues;
  if (targetWf.id === "fashion-tryon-h3") {
    syncFashionRunEngineFromConfig(
      String(cfg.engine || nextValues["pipeline.tryon_engine"] || "minimax_h3"),
    );
  }
  scheduleDraftSave(true);

  let modelNote = "";
  if (targetWf.id === "fashion-tryon-h3" && cfg.fashion_model_id) {
    try {
      const res = await colabOneCommand<{
        models?: ColabOneFashionModelRecord[];
      }>("fashion.models.list", {});
      const matched = (res?.models || []).find(
        (m) => m.id === cfg.fashion_model_id,
      );
      if (matched && matched.views?.length) {
        const appliedViews: ColabOneAppliedModelView[] = [];
        for (const v of matched.views.slice(0, 6)) {
          const asset = await colabOneCommand<{
            data_url?: string;
            filename?: string;
            mime?: string;
          }>("fashion.models.asset", {
            id: matched.id,
            filename: v.filename,
          });
          if (asset?.data_url) {
            appliedViews.push({
              role: v.role,
              filename: asset.filename || v.filename,
              mime: asset.mime || v.mime || "image/png",
              data_url: asset.data_url,
            });
          }
        }
        if (appliedViews.length > 0) {
          await handleApplyGeneratedModelViews(appliedViews, {
            audience: matched.audience || undefined,
            modelId: matched.id,
            modelName: matched.name,
          });
        }
      } else if (cfg.fashion_model_name) {
        modelNote = t("outputProvenance.missingFashionModelHint", {
          name: cfg.fashion_model_name,
        });
      }
    } catch {
      if (cfg.fashion_model_name) {
        modelNote = t("outputProvenance.missingFashionModelHint", {
          name: cfg.fashion_model_name,
        });
      }
    }
  }

  const missingMediaFields = targetWf.fields.filter((f) => {
    if (f.field_type !== "image" && f.field_type !== "audio") return false;
    if (!f.required) return false;
    return !(
      pendingUploads.value[f.key] ||
      uploadedInputIds.value[f.key] ||
      draftMediaMeta.value[f.key]
    );
  });

  const baseMsg = sourceLabel
    ? t("outputProvenance.toastConfigAppliedNamed", {
        name: sourceLabel,
        count: appliedCount,
      })
    : t("outputProvenance.toastConfigApplied", { count: appliedCount });
  const hints: string[] = [];
  if (modelNote) hints.push(modelNote);
  if (missingMediaFields.length > 0) {
    hints.push(t("outputProvenance.missingMediaHint"));
  }
  emit(
    "notify",
    hints.length > 0 ? `${baseMsg} ${hints.join(" ")}` : baseMsg,
    hints.length > 0 ? "info" : "success",
  );
}

function handleExportCurrentWorkflowConfig() {
  const cfg = buildCurrentFormRunConfig();
  if (!cfg) return;
  const wfName = selectedWorkflow.value?.name || cfg.workflow_id;
  const portable = buildPortableWorkflowConfig(cfg, {
    name: tb(wfName),
  });
  triggerColabOneJsonDownload(portable, `${cfg.workflow_id}-config.json`);
  emit("notify", t("outputProvenance.toastConfigExported"), "success");
}

function handleExportOutputConfig(
  item: WorkflowOutput | null | undefined,
  titleHint = "",
) {
  const cfg = resolveColabOneOutputRunConfig(item);
  if (!cfg) return;
  const portable = buildPortableWorkflowConfig(cfg, {
    name: titleHint || cfg.workflow_name || cfg.workflow_id,
  });
  const prefix =
    item?.output_seq && item.output_seq > 0
      ? `output-${String(Math.floor(item.output_seq)).padStart(3, "0")}-`
      : "";
  triggerColabOneJsonDownload(
    portable,
    `${prefix}${cfg.workflow_id || "workflow"}-config.json`,
  );
  emit("notify", t("outputProvenance.toastConfigExported"), "success");
}

function handleReuseOutputConfig(
  item: WorkflowOutput | null | undefined,
  titleHint = "",
) {
  const cfg = resolveColabOneOutputRunConfig(item);
  if (!cfg) return;
  void applyRunConfigToWorkflow(cfg, titleHint);
}

function handleTriggerConfigImport() {
  if (
    isSubmittingAnyRun.value ||
    hasUploadingField.value ||
    (isShareMode.value && sharePaused.value)
  ) {
    return;
  }
  configImportInputRef.value?.click();
}

async function handleConfigImportFileChange(evt: Event) {
  const input = evt.target as HTMLInputElement | null;
  const file = input?.files?.[0];
  if (input) input.value = "";
  if (!file) return;
  if (file.size > 1024 * 1024) {
    emit("notify", t("outputProvenance.errConfigFileTooLarge"), "error");
    return;
  }
  try {
    const rawText = await file.text();
    const { config, name } = parseImportedWorkflowConfig(rawText);
    await applyRunConfigToWorkflow(config, name || file.name);
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : String(err),
      "error",
    );
  }
}

function openSavePresetModal(
  configOverride?: ColabOneOutputRunConfig | null,
  defaultName = "",
) {
  if (isShareMode.value && sharePaused.value) return;
  const cfg = configOverride || buildCurrentFormRunConfig();
  if (!cfg) return;
  savePresetPendingConfig.value = cfg;
  savePresetName.value =
    defaultName.trim() ||
    [
      cfg.engine_label || cfg.workflow_name || cfg.workflow_id,
      cfg.hand_refiner_label || "",
    ]
      .filter(Boolean)
      .join(" · ");
  savePresetNote.value = "";
  savePresetModalOpen.value = true;
}

function onSavePresetPressEnter(e?: KeyboardEvent) {
  if (e && (e.isComposing || e.keyCode === 229)) return;
  void handleConfirmSavePreset();
}

async function handleConfirmSavePreset() {
  if (workflowPresetsSaving.value || (isShareMode.value && sharePaused.value)) {
    return;
  }
  const cfg = savePresetPendingConfig.value;
  const name = savePresetName.value.trim();
  if (!cfg || !name) {
    emit("notify", t("outputProvenance.errPresetNameRequired"), "warning");
    return;
  }
  workflowPresetsSaving.value = true;
  try {
    const res = await colabOneSaveWorkflowPreset({
      name,
      note: savePresetNote.value.trim(),
      workflow_id: cfg.workflow_id,
      workflow_name: cfg.workflow_name || "",
      config: cfg,
    });
    workflowPresets.value = res.presets;
    savePresetModalOpen.value = false;
    savePresetPendingConfig.value = null;
    emit(
      "notify",
      t("outputProvenance.toastPresetSaved", { name }),
      "success",
    );
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : String(err),
      "error",
    );
  } finally {
    workflowPresetsSaving.value = false;
  }
}

async function handleApplyWorkflowPreset(preset: ColabOneWorkflowPreset) {
  if (isShareMode.value && sharePaused.value) return;
  presetsPopoverOpen.value = false;
  await applyRunConfigToWorkflow(preset.config, preset.name);
}

async function handleDeleteWorkflowPreset(id: string) {
  if (
    !id ||
    workflowPresetsDeletingId.value ||
    (isShareMode.value && sharePaused.value)
  ) {
    return;
  }
  deletePresetConfirmId.value = "";
  workflowPresetsDeletingId.value = id;
  try {
    workflowPresets.value = await colabOneDeleteWorkflowPreset(id);
    emit("notify", t("outputProvenance.toastPresetDeleted"), "info");
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : String(err),
      "error",
    );
  } finally {
    workflowPresetsDeletingId.value = "";
  }
}

function handleGalleryShareAlbum() {
  const grp = activeGalleryGroup.value;
  if (!grp || isShareMode.value) return;
  closeOutputGallery();
  openOutputShareForGroups([grp.id]);
}

function handleGalleryViewConfig() {
  const grp = activeGalleryGroup.value;
  if (!grp?.items?.[0]) return;
  openOutputConfigDetailForGroup(grp);
}

function handleGalleryExportConfig() {
  const grp = activeGalleryGroup.value;
  if (!grp?.items?.[0]) return;
  handleExportOutputConfig(
    grp.items[0],
    getOutputGroupTitleInfo(grp).compactTitle,
  );
}

function handleShareModalCopyFallback(
  text: string,
  successToast?: string,
): Promise<boolean> {
  if (props.copyText) {
    return props.copyText(text, successToast);
  }
  return (async () => {
    try {
      await colabOneWriteClipboard(text);
      if (isColabOneDesktopRuntime()) {
        await navigator.clipboard?.writeText(text).catch(() => {});
      }
      emit(
        "notify",
        successToast || t("outputShare.noticeCopiedLink"),
        "success",
      );
      return true;
    } catch {
      emit("error", t("common.copyFailed"));
      return false;
    }
  })();
}

async function exportAlbumZip(group: ColabOneOutputGroup | null) {
  if (
    !group ||
    (isShareMode.value && !shareCanDownloadOutput.value) ||
    exportingAlbumZips.value[group.id] ||
    deletingAlbums.value[group.id] ||
    isAnyGroupItemBusy(group)
  ) {
    return;
  }
  const loadableIds = group.items
    .filter((item) => canLoadOutputAsset(item))
    .map((item) => item.id);
  if (!loadableIds.length) return;
  exportingAlbumZips.value = { ...exportingAlbumZips.value, [group.id]: true };
  markOutputGroupRead(group);
  try {
    const label = group.workflowName
      ? tb(group.workflowName)
      : group.title || "colabone-album";
    const saved = await colabOneExportWorkflowOutputsZip(loadableIds, label);
    if (saved) {
      setNoticeKey("outputGallery.noticeAlbumExported");
    }
  } catch (e) {
    reportError(e);
  } finally {
    const next = { ...exportingAlbumZips.value };
    delete next[group.id];
    exportingAlbumZips.value = next;
  }
}

const shareOutputDrivePolicy = computed(() => ({
  runtimeReady: gpuReady.value,
  runtimeExportReady: Boolean(props.shareDriveExportReady),
  localAPIExportReady: Boolean(props.shareLocalApiDriveExportReady),
  paused: sharePaused.value,
}));

function canSaveOutputToHostDrive(item: WorkflowOutput): boolean {
  return (
    isShareMode.value &&
    colabOneShareOutputCanExportToDrive(item.storage, shareOutputDrivePolicy.value)
  );
}

function canSaveAlbumToHostDrive(group: ColabOneOutputGroup): boolean {
  return (
    isShareMode.value &&
    colabOneShareAlbumCanExportToDrive(
      group.items.filter((item) => !isOutputExportedToDrive(item)),
      shareOutputDrivePolicy.value,
    )
  );
}

async function saveAlbumToHostDrive(group: ColabOneOutputGroup) {
  if (
    !canSaveAlbumToHostDrive(group) ||
    exportingAlbumDrives.value[group.id] ||
    deletingAlbums.value[group.id] ||
    isAnyGroupItemBusy(group)
  ) {
    return;
  }
  const pending = group.items.filter((item) => !isOutputExportedToDrive(item));
  if (!pending.length) return;
  exportingAlbumDrives.value = {
    ...exportingAlbumDrives.value,
    [group.id]: true,
  };
  const targetRuntimeId = props.state.runtime.id;
  let savedAny = false;
  try {
    for (const item of pending) {
      if (
        disposed ||
        !canSaveOutputToHostDrive(item) ||
        (!isOutputLocalAPI(item) && props.state.runtime.id !== targetRuntimeId)
      ) {
        return;
      }
      const res = await colabOneCommand("comfyui.output.export_drive", {
        id: item.id,
      });
      if (
        disposed ||
        (!isOutputLocalAPI(item) && props.state.runtime.id !== targetRuntimeId)
      ) {
        return;
      }
      const alreadyExists = Boolean(res?.already_exists);
      const filename =
        typeof res?.filename === "string" && res.filename.trim()
          ? res.filename.trim()
          : item.filename;
      exportedDriveOutputs.value = {
        ...exportedDriveOutputs.value,
        [item.id]: {
          id: item.id,
          filename,
          remoteFolder: "",
          drivePath: "",
          alreadyExists,
          size: typeof res?.size === "number" ? res.size : item.size,
        },
      };
      savedAny = true;
    }
    if (savedAny) {
      setNoticeKey("comfy.noticeSavedToHostDrive");
    }
  } catch (e) {
    if (!disposed) {
      reportError(e);
    }
  } finally {
    if (!disposed && savedAny) {
      emit("sync");
    }
    const next = { ...exportingAlbumDrives.value };
    delete next[group.id];
    exportingAlbumDrives.value = next;
  }
}

function isDriveModalMatchingGroup(group: ColabOneOutputGroup): boolean {
  const targetId = driveModalTargetGroupId.value;
  if (!targetId) return false;
  if (targetId === group.id) return true;
  if (group.taskId && targetId === `album:${group.taskId}`) return true;
  return group.items.some((it) => targetId === `item:${it.id}`);
}

async function exportAlbumToDrive(
  group: ColabOneOutputGroup,
  opts: { fromModal?: boolean } = {},
) {
  if (isShareMode.value) {
    await saveAlbumToHostDrive(group);
    return;
  }
  const allLocalApi = isGroupAllLocalAPI(group);
  if (
    (!gpuReady.value && !allLocalApi) ||
    exportingAlbumDrives.value[group.id] ||
    deletingAlbums.value[group.id] ||
    isAnyGroupItemBusy(group)
  ) {
    return;
  }
  const pending = group.items.filter((item) => !isOutputExportedToDrive(item));
  if (!pending.length) {
    if (
      opts.fromModal &&
      driveModalOpen.value &&
      isDriveModalMatchingGroup(group)
    ) {
      const refItem = group.items[0];
      if (refItem) {
        const existing = exportedDriveOutputs.value[refItem.id];
        const remoteFolder =
          existing?.remoteFolder ||
          `${activeDriveFolderName.value}/outputs`;
        const filename = existing?.filename || refItem.filename;
        const drivePath =
          existing?.drivePath ||
          getGroupDrivePath(group) ||
          `My Drive/${remoteFolder}/${filename}`;
        driveModalResult.value = {
          id: refItem.id,
          filename,
          remoteFolder,
          drivePath,
          alreadyExists: true,
          size: existing?.size ?? group.totalSize,
        };
      }
    }
    return;
  }
  if (allLocalApi) {
    if (!driveOutputsCanDirectRead.value) {
      reportError(t("comfy.exportDriveSetupTooltip"));
      return;
    }
  } else if (!props.state.setup.drive || needsUpgradeForDriveExport.value) {
    openDriveSetupModal(
      pending[0]!,
      !props.state.setup.drive,
      "export",
      false,
      group.id,
    );
    return;
  }
  exportingAlbumDrives.value = {
    ...exportingAlbumDrives.value,
    [group.id]: true,
  };
  if (opts.fromModal) {
    driveModalError.value = "";
  }
  const targetRuntimeId = props.state.runtime.id;
  let lastResult: ColabOneDriveExportResult | null = null;
  let anyNewlyExported = false;
  try {
    for (const item of pending) {
      if (
        disposed ||
        (!allLocalApi && props.state.runtime.id !== targetRuntimeId)
      )
        return;
      const res = await colabOneCommand("comfyui.output.export_drive", {
        id: item.id,
      });
      if (
        disposed ||
        (!allLocalApi && props.state.runtime.id !== targetRuntimeId)
      )
        return;
      const remoteFolder =
        typeof res?.remote_folder === "string" && res.remote_folder.trim()
          ? res.remote_folder.trim()
          : `${activeDriveFolderName.value}/outputs`;
      const filename =
        typeof res?.filename === "string" && res.filename.trim()
          ? res.filename.trim()
          : item.filename;
      const drivePath =
        typeof res?.drive_path === "string" && res.drive_path.trim()
          ? res.drive_path.trim()
          : `My Drive/${remoteFolder}/${filename}`;
      const itemAlreadyExists = Boolean(res?.already_exists);
      if (!itemAlreadyExists) {
        anyNewlyExported = true;
      }
      lastResult = {
        id: item.id,
        filename,
        remoteFolder,
        drivePath,
        alreadyExists: itemAlreadyExists,
        size: typeof res?.size === "number" ? res.size : item.size,
      };
      exportedDriveOutputs.value = {
        ...exportedDriveOutputs.value,
        [item.id]: lastResult,
      };
    }
    if (
      opts.fromModal &&
      driveModalOpen.value &&
      isDriveModalMatchingGroup(group) &&
      lastResult
    ) {
      driveModalResult.value = {
        ...lastResult,
        alreadyExists: !anyNewlyExported,
      };
    }
    emit("sync");
    setNoticeKey("outputGallery.noticeAlbumDriveExported");
  } catch (e) {
    if (!disposed) {
      emit("sync");
      if (
        opts.fromModal &&
        driveModalOpen.value &&
        isDriveModalMatchingGroup(group)
      ) {
        driveModalError.value = String(e);
      } else {
        reportError(e);
      }
    }
  } finally {
    const next = { ...exportingAlbumDrives.value };
    delete next[group.id];
    exportingAlbumDrives.value = next;
  }
}

async function deleteOutputGroup(group: ColabOneOutputGroup) {
  if (
    !canDeleteGroup(group) ||
    deletingAlbums.value[group.id] ||
    exportingAlbumZips.value[group.id] ||
    exportingAlbumDrives.value[group.id] ||
    isAnyGroupItemBusy(group)
  ) {
    return;
  }
  deletingAlbums.value = { ...deletingAlbums.value, [group.id]: true };
  const eligible = getDeletableGroupItems(group);
  let deletedCount = 0;
  let manualCloudCleanupCount = 0;
  let manualCloudCleanupMountCount = 0;
  let firstManualCloudCleanupReason = "";
  try {
    for (const target of eligible) {
      if (disposed) break;
      abortOutputFetch(target.id);
      const res = await colabOneCommand("comfyui.output.delete", {
        id: target.id,
      });
      if (res?.manual_cloud_cleanup) {
        manualCloudCleanupCount += 1;
        const reason =
          typeof res.warning_reason === "string" ? res.warning_reason : "";
        if (!firstManualCloudCleanupReason && reason) {
          firstManualCloudCleanupReason = reason;
        }
        if (reason === "colab_drivefs") {
          manualCloudCleanupMountCount += 1;
        }
      }
      const url = blobUrls.value[target.id];
      if (url) {
        delete blobUrls.value[target.id];
        revokeBlobUrlsDeferred([url]);
      }
      delete streamUrls.value[target.id];
      delete streamFallbackToBlob.value[target.id];
      delete bufferingStreams.value[target.id];
      delete failedOutputs.value[target.id];
      if (exportedDriveOutputs.value[target.id]) {
        const nextExported = { ...exportedDriveOutputs.value };
        delete nextExported[target.id];
        exportedDriveOutputs.value = nextExported;
      }
      deletedCount += 1;
    }
    if (!disposed && deletedCount > 0) {
      if (deletedCount === group.items.length) {
        if (galleryModalGroupId.value === group.id) {
          closeOutputGallery();
        }
        if (manualCloudCleanupCount > 0) {
          emit("clearError");
          emit(
            "notify",
            formatDeleteOutputManualCloudWarning(
              firstManualCloudCleanupReason,
              group.items.length > 1,
              manualCloudCleanupCount,
              manualCloudCleanupMountCount,
            ),
            "warning",
          );
        } else {
          setNoticeKey("outputGallery.noticeAlbumDeleted");
        }
      } else if (manualCloudCleanupCount > 0) {
        emit("clearError");
        emit(
          "notify",
          formatDeleteOutputManualCloudWarning(
            firstManualCloudCleanupReason,
            manualCloudCleanupCount > 1,
            manualCloudCleanupCount,
            manualCloudCleanupMountCount,
          ),
          "warning",
        );
      } else {
        setNoticeKey("comfy.noticeDeletedOutput");
      }
    }
  } catch (e) {
    if (!disposed) {
      reportError(e);
    }
  } finally {
    if (!disposed && deletedCount > 0) {
      emit("sync");
    }
    const next = { ...deletingAlbums.value };
    delete next[group.id];
    deletingAlbums.value = next;
  }
}

// Google Drive setup & cloud-to-cloud export modal state
const driveModalOpen = ref(false);
const driveModalPurpose = ref<"config" | "export" | "auto_release" | "one_shot">("config");
const driveModalTarget = ref<WorkflowOutput | null>(null);
const driveModalTargetGroupId = ref("");
const driveModalAutoExport = ref(false);
const driveModalAutoArmRelease = ref(false);
const driveModalResult = ref<ColabOneDriveExportResult | null>(null);
const driveModalError = ref("");
const connectingDriveInModal = ref(false);
const sawDriveConnectOpInModal = ref(false);
const driveConnectBaselineError = ref("");
const confirmingDriveAuthInModal = ref(false);
const checkingHeadlessInModal = ref(false);
const sawHeadlessOpInModal = ref(false);
const headlessBaselineError = ref("");
const savingAutoDriveInModal = ref(false);
const workflowAutoReleaseBusy = ref(false);
const dismissedAutoReleaseErrorAt = ref<number | null>(null);
const syncingDriveOutputs = ref(false);
let driveConnectReconcileTimer: ReturnType<typeof setTimeout> | null = null;
let headlessReconcileTimer: ReturnType<typeof setTimeout> | null = null;
let driveConnectGen = 0;
let headlessCheckGen = 0;

function clearDriveConnectTimer() {
  driveConnectGen += 1;
  if (driveConnectReconcileTimer !== null) {
    clearTimeout(driveConnectReconcileTimer);
    driveConnectReconcileTimer = null;
  }
}

function clearHeadlessTimer() {
  headlessCheckGen += 1;
  if (headlessReconcileTimer !== null) {
    clearTimeout(headlessReconcileTimer);
    headlessReconcileTimer = null;
  }
}

function clearDriveModalTimers() {
  clearDriveConnectTimer();
  clearHeadlessTimer();
}

const workflowAutoRelease = computed(
  () => props.state.runtime.comfyui?.auto_release || null,
);
const workflowAutoReleaseEnabled = computed(() =>
  Boolean(gpuReady.value && workflowAutoRelease.value?.enabled),
);
const workflowAutoReleaseState = computed(() =>
  gpuReady.value ? String(workflowAutoRelease.value?.state || "idle") : "idle",
);
const workflowAutoReleaseLocked = computed(
  () =>
    workflowAutoReleaseState.value === "releasing" ||
    workflowAutoReleaseState.value === "released",
);
const workflowAutoReleaseDriveDisconnected = computed(
  () => workflowAutoReleaseEnabled.value && !props.state.setup.drive,
);
const needsUpgradeForWorkflowAutoRelease = computed(() => {
  const caps = props.state.runtime.capabilities;
  return Boolean(
    gpuReady.value &&
      props.state.runtime.upgrade_available &&
      Array.isArray(caps) &&
      caps.length > 0 &&
      !caps.includes("comfyui_workflow_auto_release"),
  );
});
const driveOutputsCanDirectRead = computed(() =>
  Boolean(
    props.state.drive_outputs_status?.can_direct_read ??
      props.state.setup.drive_headless,
  ),
);
const hasDriveOutputRecords = computed(() =>
  outputs.value.some(
    (item) =>
      item.storage === "drive" || item.drive_synced || item.drive_exported,
  ),
);
const hasLocalAPIOutputs = computed(() =>
  outputs.value.some((item) => item.storage === "local_api"),
);
const isDriveOutputsSyncing = computed(
  () =>
    syncingDriveOutputs.value ||
    Boolean(props.state.drive_outputs_status?.syncing),
);

function isOutputDriveBacked(item: WorkflowOutput): boolean {
  return item.storage === "drive";
}

function isOutputLocalAPI(item: WorkflowOutput): boolean {
  return item.storage === "local_api";
}

function isGroupAllLocalAPI(group: ColabOneOutputGroup): boolean {
  return (
    group.items.length > 0 &&
    group.items.every((item) => isOutputLocalAPI(item))
  );
}

function canDeleteOutputItem(item: WorkflowOutput): boolean {
  if (isShareMode.value) {
    if (sharePaused.value || !shareCanDeleteOutput.value) return false;
    if (item.protected_by_admin_share) return false;
    return Boolean(
      isOutputLocalAPI(item) ||
        (gpuReady.value && !isOutputDriveBacked(item)),
    );
  }
  return Boolean(
    gpuReady.value || isOutputDriveBacked(item) || isOutputLocalAPI(item),
  );
}

function isOutputMountModeDriveOnly(item: WorkflowOutput): boolean {
  return item.drive_mode === "colab_drivefs" && !item.drive_file_id;
}

function formatDeleteOutputManualCloudWarning(
  reason: string,
  isAlbum: boolean,
  count = 1,
  mountCount = 0,
): string {
  if (isAlbum) {
    if (mountCount > 0 && mountCount === count) {
      return t("outputGallery.noticeAlbumDeletedManualCloudMount", { count });
    }
    return t("outputGallery.noticeAlbumDeletedManualCloudGeneric", { count });
  }
  if (reason === "colab_drivefs") {
    return t("comfy.noticeDeletedOutputManualCloudMount");
  }
  if (reason === "drive_api_unavailable") {
    return t("comfy.noticeDeletedOutputManualCloudNoApi");
  }
  return t("comfy.noticeDeletedOutputManualCloudGeneric");
}

function canLoadOutputAsset(item: WorkflowOutput): boolean {
  if (isShareMode.value) {
    return Boolean(
      isOutputLocalAPI(item) || (gpuReady.value && !isOutputDriveBacked(item)),
    );
  }
  return Boolean(
    isOutputLocalAPI(item) ||
    (gpuReady.value && !isOutputDriveBacked(item)) ||
    item.drive_previewable,
  );
}

function isOutputExportedToDrive(item: WorkflowOutput): boolean {
  return Boolean(item.drive_exported || exportedDriveOutputs.value[item.id]);
}

function getOutputDrivePath(item: WorkflowOutput): string {
  return (
    exportedDriveOutputs.value[item.id]?.drivePath || item.drive_path || ""
  );
}

function getOutputDriveOpenUrl(item: WorkflowOutput): string {
  return item.drive_web_view_link || GOOGLE_DRIVE_HOME_URL;
}

const driveWaitingBrowserAuth = computed(
  () =>
    gpuReady.value &&
    !props.state.setup.drive &&
    !props.state.operation?.cancelling &&
    Boolean(props.state.auth_url) &&
    isColabOneDriveConnectOperation(props.state.operation),
);
const driveMountingInProgress = computed(() => {
  if (!gpuReady.value || props.state.setup.drive || driveWaitingBrowserAuth.value) {
    return false;
  }
  const stage = getColabOneDriveConnectStage(props.state.operation);
  return stage === "mounting" || stage === "initializing";
});
const needsUpgradeForDriveExport = computed(() => {
  const caps = props.state.runtime.capabilities;
  return Boolean(
    gpuReady.value &&
      props.state.runtime.upgrade_available &&
      Array.isArray(caps) &&
      caps.length > 0 &&
      !caps.includes("comfyui_drive_export"),
  );
});
const driveModalNeedsUpgrade = computed(() =>
  driveModalPurpose.value === "auto_release"
    ? needsUpgradeForWorkflowAutoRelease.value
    : needsUpgradeForDriveExport.value,
);
const driveModalExporting = computed(() => {
  if (driveModalTargetGroupId.value) {
    if (exportingAlbumDrives.value[driveModalTargetGroupId.value]) {
      return true;
    }
    const liveGroup = groupedOutputs.value.find(
      (g) => g.id === driveModalTargetGroupId.value,
    );
    if (
      liveGroup?.taskId &&
      exportingAlbumDrives.value[`album:${liveGroup.taskId}`]
    ) {
      return true;
    }
    if (
      driveModalTarget.value?.task_id &&
      exportingAlbumDrives.value[`album:${driveModalTarget.value.task_id}`]
    ) {
      return true;
    }
  }
  return Boolean(
    driveModalTarget.value &&
      exportingDriveOutputs.value[driveModalTarget.value.id],
  );
});

const autoReleaseSwitchTooltip = computed(() => {
  if (!gpuReady.value) {
    return gpuStarting.value
      ? t("api.gpuStartingTooltip")
      : t("comfy.autoReleaseNeedGpuTooltip");
  }
  if (workflowAutoReleaseLocked.value) {
    return t("comfy.autoReleaseReleasingTooltip");
  }
  if (!isShareMode.value && !props.state.setup.drive) {
    return t("comfy.autoReleaseNeedDriveTooltip");
  }
  if (workflowQueueSupported.value && queuedWorkflowTasks.value.length > 0) {
    return workflowAutoReleaseEnabled.value
      ? t("comfy.autoReleaseQueueArmedHint")
      : t("comfy.autoReleaseBatchTooltip");
  }
  if (workflowAutoReleaseEnabled.value) {
    return t("comfy.autoReleaseArmedTooltip");
  }
  return t("comfy.autoReleaseReadyTooltip");
});

watch(
  [
    paramDrawerOpen,
    selectedWorkflowId,
    () => Boolean(selectedWorkflow.value),
    driveModalOpen,
    viewportWidth,
  ],
  ([drawerOpen, wfId, hasWorkflow, driveOpen, width], [, prevWfId]) => {
    if (
      !drawerOpen ||
      !hasWorkflow ||
      driveOpen ||
      width > 680 ||
      wfId !== prevWfId
    ) {
      mobileAutoReleasePopoverOpen.value = false;
    }
  },
);

function getOutputPreviewSrc(item: WorkflowOutput): string {
  return streamUrls.value[item.id] || blobUrls.value[item.id] || "";
}

function canStreamOutputMedia(item: WorkflowOutput): boolean {
  return (
    (item.kind === "image" || item.kind === "video" || item.kind === "audio") &&
    canLoadOutputAsset(item)
  );
}

function isOutputTooLargeForPreview(item: WorkflowOutput): boolean {
  if (canStreamOutputMedia(item)) {
    return false;
  }
  return Number.isFinite(item.size) && item.size > MAX_INLINE_PREVIEW_BYTES;
}

function formatOutputPreviewError(err: OutputPreviewError | undefined): string {
  if (!err) return "";
  const fallbackKey = isShareMode.value
    ? "comfy.shareMediaPreviewError"
    : "comfy.mediaPreviewError";
  if (err.code === "media") {
    return t(fallbackKey);
  }
  return err.detail ? tb(err.detail) : t(fallbackKey);
}

function revokeBlobUrlsDeferred(urls: string[]) {
  if (!urls.length) return;
  void nextTick(() => {
    urls.forEach((url) => URL.revokeObjectURL(url));
  });
}

function abortOutputFetch(id: string) {
  const ctrl = outputFetchControllers.get(id);
  if (ctrl) {
    ctrl.abort();
    outputFetchControllers.delete(id);
  }
  delete fetchingOutputs.value[id];
}

function clearPendingPrefetchQueue() {
  pendingPrefetchQueue.length = 0;
  pendingPrefetchSet.clear();
}

function removePendingPrefetchId(id: string) {
  if (!pendingPrefetchSet.has(id)) return;
  pendingPrefetchSet.delete(id);
  const idx = pendingPrefetchQueue.indexOf(id);
  if (idx >= 0) {
    pendingPrefetchQueue.splice(idx, 1);
  }
}

function countInFlightOutputFetches(): number {
  let count = 0;
  for (const active of Object.values(fetchingOutputs.value)) {
    if (active) count += 1;
  }
  return count;
}

function enqueueOutputPreviewPrefetch(item: WorkflowOutput | undefined | null) {
  if (
    !item ||
    disposed ||
    !outputsDrawerOpen.value ||
    isOutputTooLargeForPreview(item) ||
    getOutputPreviewSrc(item) ||
    fetchingOutputs.value[item.id] ||
    failedOutputs.value[item.id] ||
    !canLoadOutputAsset(item)
  ) {
    return;
  }
  if (countInFlightOutputFetches() < MAX_CONCURRENT_IMAGE_FETCHES) {
    removePendingPrefetchId(item.id);
    void loadOutputPreview(item);
    return;
  }
  if (!pendingPrefetchSet.has(item.id)) {
    pendingPrefetchSet.add(item.id);
    pendingPrefetchQueue.push(item.id);
  }
}

function drainOutputPreviewPrefetchQueue() {
  if (disposed || !outputsDrawerOpen.value) return;
  while (
    pendingPrefetchQueue.length > 0 &&
    countInFlightOutputFetches() < MAX_CONCURRENT_IMAGE_FETCHES
  ) {
    const id = pendingPrefetchQueue.shift()!;
    pendingPrefetchSet.delete(id);
    const real = outputs.value.find((o) => o.id === id);
    if (
      !real ||
      isOutputTooLargeForPreview(real) ||
      getOutputPreviewSrc(real) ||
      fetchingOutputs.value[real.id] ||
      failedOutputs.value[real.id] ||
      !canLoadOutputAsset(real)
    ) {
      continue;
    }
    void loadOutputPreview(real);
  }
}

function abortAllOutputFetches() {
  clearPendingPrefetchQueue();
  for (const ctrl of outputFetchControllers.values()) {
    ctrl.abort();
  }
  outputFetchControllers.clear();
  fetchingOutputs.value = {};
}

function pauseParamDrawerMedia() {
  if (typeof document === "undefined") return;
  const root = document.querySelector(".co-comfy-param-drawer-root");
  if (!root) return;
  root.querySelectorAll<HTMLMediaElement>("video, audio").forEach((el) => {
    try {
      el.pause();
    } catch {
      // Ignore media elements not yet initialized.
    }
  });
}

function pauseOutputsDrawerMedia() {
  if (typeof document === "undefined") return;
  const root = document.querySelector(".co-comfy-outputs-drawer-root");
  if (!root) return;
  root.querySelectorAll<HTMLMediaElement>("video, audio").forEach((el) => {
    try {
      el.pause();
    } catch {
      // Ignore media elements not yet initialized.
    }
  });
}

function releaseHeavyOutputBlobs() {
  const heavyIds = new Set(
    outputs.value
      .filter((item) => item.kind === "video" || item.kind === "audio")
      .map((item) => item.id),
  );
  const urlsToRevoke: string[] = [];
  for (const [id, url] of Object.entries(blobUrls.value)) {
    if (heavyIds.has(id)) {
      urlsToRevoke.push(url);
      delete blobUrls.value[id];
    }
  }
  for (const id of Object.keys(streamUrls.value)) {
    if (heavyIds.has(id)) {
      delete streamUrls.value[id];
      delete bufferingStreams.value[id];
    }
  }
  for (const id of Object.keys(bufferingStreams.value)) {
    if (heavyIds.has(id)) {
      delete bufferingStreams.value[id];
    }
  }
  revokeBlobUrlsDeferred(urlsToRevoke);
}

function onOutputMediaReady(item: WorkflowOutput) {
  if (bufferingStreams.value[item.id]) {
    delete bufferingStreams.value[item.id];
  }
}

function pauseOtherOutputsDrawerMedia(evt?: Event) {
  if (typeof document === "undefined") return;
  const current = (evt?.target as HTMLMediaElement | null) || null;
  const root = document.querySelector(".co-comfy-outputs-drawer-root");
  if (!root) return;
  root.querySelectorAll<HTMLMediaElement>("video, audio").forEach((el) => {
    if (el !== current && !el.paused) {
      try {
        el.pause();
      } catch {
        // Ignore media elements not yet initialized.
      }
    }
  });
}

function onOutputMediaPlaying(item: WorkflowOutput, evt?: Event) {
  pauseOtherOutputsDrawerMedia(evt);
  onOutputMediaReady(item);
  clearInlineAutoplay(item.id);
  markOutputItemsRead([item.id]);
}

function onOutputMediaError(item: WorkflowOutput) {
  if (disposed || !outputsDrawerOpen.value || !getOutputPreviewSrc(item)) return;
  clearInlineAutoplay(item.id);
  const hadStreamUrl = Boolean(streamUrls.value[item.id]);
  const canFallbackToBlob =
    hadStreamUrl &&
    !streamFallbackToBlob.value[item.id] &&
    item.kind === "image" &&
    (!Number.isFinite(item.size) || item.size <= MAX_INLINE_PREVIEW_BYTES) &&
    canLoadOutputAsset(item);
  const blobUrl = blobUrls.value[item.id];
  if (blobUrl) {
    delete blobUrls.value[item.id];
    revokeBlobUrlsDeferred([blobUrl]);
  }
  if (streamUrls.value[item.id]) {
    delete streamUrls.value[item.id];
  }
  if (bufferingStreams.value[item.id]) {
    delete bufferingStreams.value[item.id];
  }
  if (canFallbackToBlob) {
    streamFallbackToBlob.value[item.id] = true;
    if (item.id === galleryModalAnchorItemId.value) {
      void loadOutputPreview(item);
    } else {
      enqueueOutputPreviewPrefetch(item);
    }
    return;
  }
  failedOutputs.value[item.id] = { code: "media" };
}

function triggerRecentImagePreviews(_list?: WorkflowOutput[]) {
  if (!outputsDrawerOpen.value || disposed) return;
  let inFlight = 0;
  for (const active of Object.values(fetchingOutputs.value)) {
    if (active) inFlight += 1;
  }
  if (inFlight >= MAX_CONCURRENT_IMAGE_FETCHES) return;

  const prioritized: WorkflowOutput[] = [];
  const seen = new Set<string>();
  const enqueue = (item: WorkflowOutput | undefined) => {
    if (!item || seen.has(item.id)) return;
    seen.add(item.id);
    prioritized.push(item);
  };

  // 1. Active lightbox item + adjacent neighbors for instant photo flipping
  if (galleryModalOpen.value && activeGalleryGroup.value) {
    const items = activeGalleryGroup.value.items;
    const anchorIdx = Math.max(
      0,
      items.findIndex((it) => it.id === galleryModalAnchorItemId.value),
    );
    enqueue(items[anchorIdx]);
    if (items.length > 1) {
      enqueue(items[(anchorIdx + 1) % items.length]);
      enqueue(items[(anchorIdx - 1 + items.length) % items.length]);
    }
    if (items.length > 2) {
      enqueue(items[(anchorIdx + 2) % items.length]);
    }
  }

  // 2. Currently visible album covers / single images (via IntersectionObserver)
  const coverLimit = outputsViewMode.value === "list" ? 1 : 4;
  if (visibleOutputGroupIds.value.size > 0) {
    for (const group of displayedGroupedOutputs.value) {
      if (!visibleOutputGroupIds.value.has(group.id)) continue;
      for (const cover of group.coverItems.slice(0, coverLimit)) {
        enqueue(cover);
      }
    }
  }

  // 3. Top groups fallback so initial drawer open populates crisply
  const initialGroupLimit = outputsViewMode.value === "list" ? 12 : 6;
  for (const group of displayedGroupedOutputs.value.slice(0, initialGroupLimit)) {
    for (const cover of group.coverItems.slice(0, coverLimit)) {
      enqueue(cover);
    }
  }

  for (const item of prioritized) {
    if (inFlight >= MAX_CONCURRENT_IMAGE_FETCHES) break;
    if (
      item.kind === "image" &&
      canLoadOutputAsset(item) &&
      !isOutputTooLargeForPreview(item) &&
      !getOutputPreviewSrc(item) &&
      !fetchingOutputs.value[item.id] &&
      !failedOutputs.value[item.id]
    ) {
      inFlight += 1;
      void loadOutputPreview(item);
    }
  }
}

async function loadOutputPreview(
  item: WorkflowOutput,
  opts?: { allowParamDrawer?: boolean },
) {
  const drawerAllowsPreview = () =>
    outputsDrawerOpen.value ||
    (Boolean(opts?.allowParamDrawer) && paramDrawerOpen.value);
  if (
    isOutputTooLargeForPreview(item) ||
    getOutputPreviewSrc(item) ||
    fetchingOutputs.value[item.id] ||
    !canLoadOutputAsset(item) ||
    !drawerAllowsPreview()
  ) {
    return;
  }
  const driveBacked = isOutputDriveBacked(item);
  const targetRuntimeId = props.state.runtime.id;
  abortOutputFetch(item.id);
  const controller = new AbortController();
  outputFetchControllers.set(item.id, controller);
  fetchingOutputs.value[item.id] = true;
  removePendingPrefetchId(item.id);
  delete failedOutputs.value[item.id];
  try {
    if (canStreamOutputMedia(item) && !streamFallbackToBlob.value[item.id]) {
      let streamUrl = "";
      let streamErr: unknown = null;
      try {
        streamUrl = await colabOneOutputPreviewURL(item.id, controller.signal);
      } catch (err) {
        const aborted =
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError");
        if (aborted) {
          throw err;
        }
        streamErr = err;
      }
      const latestStreamItem = outputs.value.find((o) => o.id === item.id);
      if (
        disposed ||
        controller.signal.aborted ||
        outputFetchControllers.get(item.id) !== controller ||
        !drawerAllowsPreview() ||
        (!driveBacked && props.state.runtime.id !== targetRuntimeId) ||
        !latestStreamItem ||
        !canLoadOutputAsset(latestStreamItem)
      ) {
        return;
      }
      if (typeof streamUrl === "string" && streamUrl.trim()) {
        streamUrls.value[item.id] = streamUrl.trim();
        if (item.kind === "video" || item.kind === "audio") {
          bufferingStreams.value[item.id] = true;
        }
        return;
      }
      const canInlineFallback =
        !Number.isFinite(item.size) || item.size <= MAX_INLINE_PREVIEW_BYTES;
      if (streamErr && (item.kind !== "image" || !canInlineFallback)) {
        throw streamErr;
      }
      if (!canInlineFallback) {
        failedOutputs.value[item.id] = { code: "media" };
        return;
      }
    }
    const url = await outputBlobURL(item.id, controller.signal);
    const latestBlobItem = outputs.value.find((o) => o.id === item.id);
    if (
      disposed ||
      controller.signal.aborted ||
      outputFetchControllers.get(item.id) !== controller ||
      !drawerAllowsPreview() ||
      (!driveBacked && props.state.runtime.id !== targetRuntimeId) ||
      !latestBlobItem ||
      !canLoadOutputAsset(latestBlobItem)
    ) {
      URL.revokeObjectURL(url);
    } else {
      const prevUrl = blobUrls.value[item.id];
      blobUrls.value[item.id] = url;
      if (prevUrl) {
        revokeBlobUrlsDeferred([prevUrl]);
      }
    }
  } catch (e) {
    const aborted =
      controller.signal.aborted ||
      (e instanceof DOMException && e.name === "AbortError");
    if (
      !aborted &&
      !disposed &&
      (driveBacked || props.state.runtime.id === targetRuntimeId)
    ) {
      failedOutputs.value[item.id] = { code: "fetch", detail: String(e) };
    }
  } finally {
    if (outputFetchControllers.get(item.id) === controller) {
      outputFetchControllers.delete(item.id);
      delete fetchingOutputs.value[item.id];
    }
    if (!disposed && outputsDrawerOpen.value) {
      triggerRecentImagePreviews(outputs.value);
      drainOutputPreviewPrefetchQueue();
    }
  }
}

async function syncDriveOutputsFromCloud(opts: { silent?: boolean } = {}) {
  if (isShareMode.value) return;
  if (syncingDriveOutputs.value || !props.state.setup.colab) return;
  syncingDriveOutputs.value = true;
  try {
    const res = await colabOneCommand("comfyui.outputs.drive.sync", {});
    emit("sync");
    if (!opts.silent && res?.synced) {
      setNoticeKey("comfy.noticeDriveOutputsSynced", {
        count: typeof res?.count === "number" ? res.count : outputs.value.length,
      });
    }
  } catch (e) {
    if (!opts.silent && !disposed) {
      reportError(e);
    }
  } finally {
    syncingDriveOutputs.value = false;
  }
}

async function setWorkflowAutoRelease(
  next: boolean,
  opts: { fromModal?: boolean } = {},
) {
  if (isShareMode.value && !shareCanAutoRelease.value) return;
  if (workflowAutoReleaseBusy.value || workflowAutoReleaseLocked.value) return;
  if (!gpuReady.value) return;
  if (!isShareMode.value && next && !props.state.setup.drive) {
    openDriveSetupModal(null, false, "auto_release", true);
    return;
  }
  if (!isShareMode.value && next && needsUpgradeForWorkflowAutoRelease.value) {
    openDriveSetupModal(null, false, "auto_release", false);
    return;
  }
  workflowAutoReleaseBusy.value = true;
  if (opts.fromModal) {
    driveModalError.value = "";
  }
  try {
    await colabOneCommand("comfyui.auto_release", { enabled: next });
    if (disposed) return;
    emit("sync");
    if (opts.fromModal && next) {
      driveModalOpen.value = false;
      emit("notify", t("comfy.autoReleaseArmedAfterDriveToast"), "success");
    } else {
      setNoticeKey(
        next
          ? "comfy.noticeAutoReleaseEnabled"
          : "comfy.noticeAutoReleaseDisabled",
      );
    }
  } catch (e) {
    if (!disposed) {
      emit("sync");
      if (opts.fromModal && driveModalOpen.value) {
        driveModalError.value = String(e);
      } else {
        reportError(e);
      }
    }
  } finally {
    workflowAutoReleaseBusy.value = false;
  }
}

function onWorkflowAutoReleaseToggle(checked: boolean | string | number) {
  void setWorkflowAutoRelease(Boolean(checked));
}

const workflowAutoReleaseErrorVisible = computed(() => {
  if (
    !gpuReady.value ||
    workflowAutoReleaseState.value !== "failed" ||
    !workflowAutoRelease.value?.error
  ) {
    return false;
  }
  const ts = Number(workflowAutoRelease.value?.updated_at || 0);
  if (
    dismissedAutoReleaseErrorAt.value !== null &&
    dismissedAutoReleaseErrorAt.value === ts
  ) {
    return false;
  }
  return true;
});

function dismissAutoReleaseErrorAlert() {
  dismissedAutoReleaseErrorAt.value = Number(
    workflowAutoRelease.value?.updated_at || 0,
  );
}

watch(gpuReady, (nextReady, prevReady) => {
  if (nextReady !== prevReady) {
    failedOutputs.value = {};
    if (
      !nextReady &&
      outputsDrawerOpen.value &&
      props.state.setup.colab &&
      driveOutputsCanDirectRead.value
    ) {
      void syncDriveOutputsFromCloud({ silent: true });
    }
  }
});

watch(outputsDrawerOpen, (open) => {
  if (!open) {
    outputsWorkflowFilterMenuOpen.value = false;
    clearPendingCompletedOutputTarget();
    disconnectOutputCardObserver();
    clearInlineAutoplay();
    pauseOutputsDrawerMedia();
    abortAllOutputFetches();
    releaseHeavyOutputBlobs();
    streamFallbackToBlob.value = {};
    outputMultiSelectMode.value = false;
    selectedOutputGroupIds.value = [];
    lastSelectedOutputGroupId.value = "";
    closeOutputGallery();
    if (outputShareModalOpen.value) {
      closeOutputShareModal();
    }
  } else {
    void nextTick(() => {
      if (!disposed && outputsDrawerOpen.value) {
        ensureOutputCardObserver();
      }
    });
    if (
      !gpuReady.value &&
      props.state.setup.colab &&
      driveOutputsCanDirectRead.value
    ) {
      void syncDriveOutputsFromCloud({ silent: true });
    }
  }
});

watch(
  () => props.openOutputsRequest,
  (requested) => {
    if (requested && !disposed) {
      openOutputsDrawer();
      emit("consumeOpenOutputs");
    }
  },
  { immediate: true, flush: "post" },
);

watch(
  () => props.openOutputTarget,
  (target) => {
    if (target && !disposed) {
      void openCompletedOutput(target);
      emit("consumeOpenOutputTarget");
    }
  },
  { immediate: true, flush: "post" },
);

watch(groupedOutputs, (groups) => {
  if (
    pendingCompletedOutputTarget.value &&
    outputsDrawerOpen.value &&
    !disposed
  ) {
    tryOpenCompletedOutputGroup(pendingCompletedOutputTarget.value, groups);
  }
  const validGroupIds = new Set(groups.map((g) => g.id));
  if (selectedOutputGroupIds.value.length) {
    const filtered = selectedOutputGroupIds.value.filter((id) =>
      validGroupIds.has(id),
    );
    if (filtered.length !== selectedOutputGroupIds.value.length) {
      selectedOutputGroupIds.value = filtered;
    }
  }
  if (galleryModalOpen.value) {
    const resolved = activeGalleryGroup.value;
    if (!resolved) {
      closeOutputGallery();
    } else if (resolved.id !== galleryModalGroupId.value) {
      galleryModalGroupId.value = resolved.id;
      galleryModalTaskId.value = resolved.taskId || galleryModalTaskId.value;
    }
  }
});

watch(
  [outputs, gpuReady, outputsDrawerOpen],
  ([list, _ready, drawerOpen]) => {
    const activeIds = new Set(list.map((item) => item.id));
    const activeStreamableIds = new Set(
      list.filter((item) => canLoadOutputAsset(item)).map((item) => item.id),
    );
    const staleUrls: string[] = [];
    for (const [id, url] of Object.entries(blobUrls.value)) {
      if (!activeIds.has(id)) {
        staleUrls.push(url);
        delete blobUrls.value[id];
      }
    }
    for (const id of Object.keys(streamUrls.value)) {
      if (!activeStreamableIds.has(id)) {
        delete streamUrls.value[id];
        delete bufferingStreams.value[id];
      }
    }
    for (const id of Object.keys(bufferingStreams.value)) {
      if (!activeStreamableIds.has(id)) {
        delete bufferingStreams.value[id];
      }
    }
    revokeBlobUrlsDeferred(staleUrls);
    for (const id of Object.keys(failedOutputs.value)) {
      if (!activeIds.has(id)) {
        delete failedOutputs.value[id];
      }
    }
    for (const id of Object.keys(streamFallbackToBlob.value)) {
      if (!activeIds.has(id)) {
        delete streamFallbackToBlob.value[id];
      }
    }
    for (const id of Array.from(pendingPrefetchSet)) {
      if (!activeIds.has(id)) {
        removePendingPrefetchId(id);
      }
    }
    for (const id of Object.keys(exportedDriveOutputs.value)) {
      if (!activeIds.has(id)) {
        const next = { ...exportedDriveOutputs.value };
        delete next[id];
        exportedDriveOutputs.value = next;
      }
    }
    if (driveModalTargetGroupId.value) {
      let liveGroup = groupedOutputs.value.find(
        (g) => g.id === driveModalTargetGroupId.value,
      );
      if (!liveGroup) {
        let demotedGroup: ColabOneOutputGroup | undefined;
        if (driveModalTarget.value && activeIds.has(driveModalTarget.value.id)) {
          demotedGroup = groupedOutputs.value.find((g) =>
            g.items.some((it) => it.id === driveModalTarget.value!.id),
          );
        }
        if (
          !demotedGroup &&
          driveModalTargetGroupId.value.startsWith("album:")
        ) {
          const targetTaskId = driveModalTargetGroupId.value.slice(
            "album:".length,
          );
          if (targetTaskId) {
            demotedGroup = groupedOutputs.value.find(
              (g) => g.taskId === targetTaskId,
            );
          }
        }
        if (demotedGroup) {
          liveGroup = demotedGroup;
          driveModalTargetGroupId.value = demotedGroup.id;
        }
      }
      if (!liveGroup) {
        if (!driveModalResult.value) {
          driveModalTargetGroupId.value = "";
          driveModalTarget.value = null;
          driveModalAutoExport.value = false;
        }
      } else if (
        !driveModalTarget.value ||
        !activeIds.has(driveModalTarget.value.id)
      ) {
        driveModalTarget.value =
          liveGroup.items.find((it) => !isOutputExportedToDrive(it)) ||
          liveGroup.items[0] ||
          null;
      }
    } else if (
      driveModalTarget.value &&
      !activeIds.has(driveModalTarget.value.id) &&
      !driveModalResult.value
    ) {
      driveModalTarget.value = null;
      driveModalAutoExport.value = false;
    }
    for (const id of Array.from(outputFetchControllers.keys())) {
      if (!activeIds.has(id)) {
        abortOutputFetch(id);
      }
    }
    if (!drawerOpen) return;
    // Automatically load previews for recent image outputs (runtime or direct Drive API).
    triggerRecentImagePreviews(list);
  },
  { immediate: true },
);

watch(
  () => props.state.runtime.id,
  (nextId, prevId) => {
    if (prevId && nextId !== prevId) {
      exportedDriveOutputs.value = {};
      streamFallbackToBlob.value = {};
      dismissedAutoReleaseErrorAt.value = null;
      driveModalTargetGroupId.value = "";
      if (driveModalOpen.value) {
        driveModalPurpose.value = "config";
        driveModalTarget.value = null;
        driveModalAutoExport.value = false;
        driveModalAutoArmRelease.value = false;
        driveModalResult.value = null;
        driveModalError.value = "";
      }
    }
  },
);

function finishHeadlessCheckInModal() {
  clearHeadlessTimer();
  checkingHeadlessInModal.value = false;
  sawHeadlessOpInModal.value = false;
  const stateErr = String(props.state.error || "").trim();
  if (props.state.setup.drive_headless && !stateErr) {
    emit("notify", t("settings.driveHeadlessEnabledToast"), "success");
  } else if (stateErr) {
    driveModalError.value = stateErr;
  }
}

watch(
  () => [
    driveModalOpen.value,
    Boolean(props.state.setup.drive),
    Boolean(props.state.operation),
    isColabOneDriveConnectOperation(props.state.operation),
    props.state.runtime.state,
    String(props.state.error || "").trim(),
    Boolean(props.state.setup.drive_headless),
    needsUpgradeForDriveExport.value,
    needsUpgradeForWorkflowAutoRelease.value,
  ] as const,
  ([
    open,
    connected,
    opActive,
    driveOpActive,
    _rtState,
    stateErr,
    driveHeadless,
    needsUpgrade,
    needsAutoReleaseUpgrade,
  ]) => {
    if (connectingDriveInModal.value) {
      if (driveOpActive) {
        sawDriveConnectOpInModal.value = true;
        clearDriveConnectTimer();
      } else if (connected) {
        clearDriveConnectTimer();
        connectingDriveInModal.value = false;
        sawDriveConnectOpInModal.value = false;
      } else if (sawDriveConnectOpInModal.value) {
        clearDriveConnectTimer();
        connectingDriveInModal.value = false;
        sawDriveConnectOpInModal.value = false;
        driveModalAutoExport.value = false;
        driveModalAutoArmRelease.value = false;
        if (stateErr) {
          driveModalError.value = stateErr;
        }
      } else if (
        !opActive &&
        stateErr &&
        stateErr !== driveConnectBaselineError.value
      ) {
        clearDriveConnectTimer();
        connectingDriveInModal.value = false;
        driveModalAutoExport.value = false;
        driveModalAutoArmRelease.value = false;
        driveModalError.value = stateErr;
      }
    }
    if (checkingHeadlessInModal.value) {
      if (opActive && !driveOpActive) {
        sawHeadlessOpInModal.value = true;
        clearHeadlessTimer();
      } else if (sawHeadlessOpInModal.value && !opActive) {
        finishHeadlessCheckInModal();
      } else if (
        !opActive &&
        (driveHeadless ||
          (stateErr && stateErr !== headlessBaselineError.value))
      ) {
        finishHeadlessCheckInModal();
      }
    }
    if (!open || !connected || opActive) return;
    if (driveModalAutoArmRelease.value) {
      driveModalAutoArmRelease.value = false;
      if (!needsAutoReleaseUpgrade) {
        void setWorkflowAutoRelease(true, { fromModal: true });
      }
      return;
    }
    if (driveModalAutoExport.value && driveModalTarget.value) {
      const targetGroup = driveModalTargetGroupId.value
        ? groupedOutputs.value.find(
            (g) => g.id === driveModalTargetGroupId.value,
          )
        : null;
      if (targetGroup) {
        if (needsUpgrade) {
          driveModalAutoExport.value = false;
          return;
        }
        if (
          !exportingAlbumDrives.value[targetGroup.id] &&
          !driveModalResult.value
        ) {
          driveModalAutoExport.value = false;
          void exportAlbumToDrive(targetGroup, { fromModal: true });
        }
        return;
      }
      const target = driveModalTarget.value;
      if (!outputs.value.some((o) => o.id === target.id)) {
        driveModalAutoExport.value = false;
        return;
      }
      if (needsUpgrade) {
        driveModalAutoExport.value = false;
        return;
      }
      if (!exportingDriveOutputs.value[target.id] && !driveModalResult.value) {
        driveModalAutoExport.value = false;
        void runDriveExport(target, { fromModal: true });
      }
    }
  },
);

watch(
  () => props.state.auth_url,
  (url) => {
    if (!url) {
      confirmingDriveAuthInModal.value = false;
    }
  },
);

watch(driveModalOpen, (open) => {
  if (!open) {
    clearDriveModalTimers();
    driveModalPurpose.value = "config";
    driveModalTargetGroupId.value = "";
    driveModalAutoExport.value = false;
    driveModalAutoArmRelease.value = false;
    driveModalResult.value = null;
    driveModalError.value = "";
    connectingDriveInModal.value = false;
    sawDriveConnectOpInModal.value = false;
    checkingHeadlessInModal.value = false;
    sawHeadlessOpInModal.value = false;
  }
});

function openDriveSetupModal(
  target: WorkflowOutput | null = null,
  autoExport = false,
  purpose: "config" | "export" | "auto_release" | "one_shot" = target ? "export" : "config",
  autoArmRelease = false,
  targetGroupId = "",
) {
  if (isShareMode.value) return;
  driveModalTargetGroupId.value = targetGroupId;
  driveModalPurpose.value = purpose;
  driveModalTarget.value = target;
  driveModalAutoExport.value = autoExport;
  driveModalAutoArmRelease.value = autoArmRelease;
  driveModalResult.value = null;
  driveModalError.value = "";
  driveModalOpen.value = true;
}

async function runDriveExport(
  item: WorkflowOutput,
  opts: { fromModal: boolean },
) {
  if (isShareMode.value) return;
  const localApi = isOutputLocalAPI(item);
  if (
    (!gpuReady.value && !localApi) ||
    exportingDriveOutputs.value[item.id] ||
    deletingOutputs.value[item.id] ||
    isItemParentGroupBusy(item.id)
  ) {
    return;
  }
  exportingDriveOutputs.value = {
    ...exportingDriveOutputs.value,
    [item.id]: true,
  };
  if (opts.fromModal) {
    driveModalError.value = "";
  }
  const targetRuntimeId = props.state.runtime.id;
  try {
    const res = await colabOneCommand("comfyui.output.export_drive", {
      id: item.id,
    });
    if (disposed || (!localApi && props.state.runtime.id !== targetRuntimeId)) {
      return;
    }
    const remoteFolder =
      typeof res?.remote_folder === "string" && res.remote_folder.trim()
        ? res.remote_folder.trim()
        : `${activeDriveFolderName.value}/outputs`;
    const filename =
      typeof res?.filename === "string" && res.filename.trim()
        ? res.filename.trim()
        : item.filename;
    const drivePath =
      typeof res?.drive_path === "string" && res.drive_path.trim()
        ? res.drive_path.trim()
        : `My Drive/${remoteFolder}/${filename}`;
    const result: ColabOneDriveExportResult = {
      id: item.id,
      filename,
      remoteFolder,
      drivePath,
      alreadyExists: Boolean(res?.already_exists),
      size: typeof res?.size === "number" ? res.size : item.size,
    };
    exportedDriveOutputs.value = {
      ...exportedDriveOutputs.value,
      [item.id]: result,
    };
    if (
      opts.fromModal &&
      driveModalOpen.value &&
      driveModalTarget.value?.id === item.id
    ) {
      driveModalResult.value = result;
    }
    setNoticeKey(
      result.alreadyExists
        ? "comfy.noticeExportedDriveExists"
        : "comfy.noticeExportedDrive",
      { path: formatColabOneDrivePath(drivePath) },
    );
  } catch (e) {
    if (!disposed) {
      const msg = String(e);
      emit("sync");
      if (opts.fromModal && driveModalOpen.value) {
        driveModalError.value = msg;
      } else {
        reportError(e);
      }
    }
  } finally {
    const next = { ...exportingDriveOutputs.value };
    delete next[item.id];
    exportingDriveOutputs.value = next;
  }
}

async function saveOutputToHostDrive(item: WorkflowOutput) {
  if (
    !canSaveOutputToHostDrive(item) ||
    isOutputExportedToDrive(item) ||
    exportingDriveOutputs.value[item.id] ||
    deletingOutputs.value[item.id] ||
    isItemParentGroupBusy(item.id)
  ) {
    return;
  }
  exportingDriveOutputs.value = {
    ...exportingDriveOutputs.value,
    [item.id]: true,
  };
  const targetRuntimeId = props.state.runtime.id;
  try {
    const res = await colabOneCommand("comfyui.output.export_drive", {
      id: item.id,
    });
    if (
      disposed ||
      (!isOutputLocalAPI(item) && props.state.runtime.id !== targetRuntimeId)
    ) {
      return;
    }
    const alreadyExists = Boolean(res?.already_exists);
    const filename =
      typeof res?.filename === "string" && res.filename.trim()
        ? res.filename.trim()
        : item.filename;
    exportedDriveOutputs.value = {
      ...exportedDriveOutputs.value,
      [item.id]: {
        id: item.id,
        filename,
        remoteFolder: "",
        drivePath: "",
        alreadyExists,
        size: typeof res?.size === "number" ? res.size : item.size,
      },
    };
    emit("sync");
    setNoticeKey(
      alreadyExists
        ? "comfy.noticeAlreadyInHostDrive"
        : "comfy.noticeSavedToHostDrive",
    );
  } catch (e) {
    if (!disposed) {
      emit("sync");
      reportError(e);
    }
  } finally {
    const next = { ...exportingDriveOutputs.value };
    delete next[item.id];
    exportingDriveOutputs.value = next;
  }
}

async function exportOutputToDrive(item: WorkflowOutput) {
  if (isShareMode.value) {
    await saveOutputToHostDrive(item);
    return;
  }
  const localApi = isOutputLocalAPI(item);
  if (
    (!gpuReady.value && !localApi) ||
    exportingDriveOutputs.value[item.id] ||
    deletingOutputs.value[item.id] ||
    isItemParentGroupBusy(item.id)
  ) {
    return;
  }
  if (localApi) {
    if (!driveOutputsCanDirectRead.value) {
      reportError(t("comfy.exportDriveSetupTooltip"));
      return;
    }
    await runDriveExport(item, { fromModal: false });
    return;
  }
  if (!props.state.setup.drive || needsUpgradeForDriveExport.value) {
    openDriveSetupModal(item, !props.state.setup.drive);
    return;
  }
  await runDriveExport(item, { fromModal: false });
}

async function connectDriveFromModal() {
  if (isShareMode.value) return;
  if (connectingDriveInModal.value || props.state.operation) return;
  clearDriveConnectTimer();
  const reqGen = driveConnectGen;
  connectingDriveInModal.value = true;
  sawDriveConnectOpInModal.value = false;
  driveConnectBaselineError.value = String(props.state.error || "").trim();
  driveModalError.value = "";
  if (driveModalTarget.value) {
    driveModalAutoExport.value = true;
  } else if (driveModalPurpose.value === "auto_release") {
    driveModalAutoArmRelease.value = true;
  }
  try {
    await colabOneCommand("drive.connect", {});
    if (disposed || reqGen !== driveConnectGen) {
      return;
    }
    emit("sync");
    driveConnectReconcileTimer = setTimeout(() => {
      driveConnectReconcileTimer = null;
      if (
        !disposed &&
        reqGen === driveConnectGen &&
        connectingDriveInModal.value &&
        !sawDriveConnectOpInModal.value &&
        !isColabOneDriveConnectOperation(props.state.operation)
      ) {
        connectingDriveInModal.value = false;
        if (!props.state.setup.drive) {
          driveModalAutoExport.value = false;
          driveModalAutoArmRelease.value = false;
          const stateErr = String(props.state.error || "").trim();
          if (stateErr && stateErr !== driveConnectBaselineError.value) {
            driveModalError.value = stateErr;
          }
        }
      }
    }, 2500);
  } catch (e) {
    if (disposed || reqGen !== driveConnectGen) {
      return;
    }
    clearDriveConnectTimer();
    connectingDriveInModal.value = false;
    sawDriveConnectOpInModal.value = false;
    driveModalAutoExport.value = false;
    driveModalAutoArmRelease.value = false;
    driveModalError.value = String(e);
  }
}

async function confirmDriveAuthFromModal() {
  if (isShareMode.value) return;
  if (confirmingDriveAuthInModal.value) return;
  confirmingDriveAuthInModal.value = true;
  driveModalError.value = "";
  try {
    await colabOneCommand("drive.confirm", {});
    emit("sync");
  } catch (e) {
    driveModalError.value = String(e);
  } finally {
    confirmingDriveAuthInModal.value = false;
  }
}

async function cancelDriveAuthFromModal() {
  if (isShareMode.value) return;
  clearDriveConnectTimer();
  connectingDriveInModal.value = false;
  sawDriveConnectOpInModal.value = false;
  driveModalAutoExport.value = false;
  driveModalAutoArmRelease.value = false;
  driveModalError.value = "";
  try {
    await colabOneCommand("drive.cancel", {});
    emit("sync");
  } catch (e) {
    driveModalError.value = String(e);
  }
}

async function setupHeadlessDriveFromModal() {
  if (isShareMode.value) return;
  if (checkingHeadlessInModal.value || props.state.operation) return;
  clearHeadlessTimer();
  const reqGen = headlessCheckGen;
  checkingHeadlessInModal.value = true;
  sawHeadlessOpInModal.value = false;
  headlessBaselineError.value = String(props.state.error || "").trim();
  driveModalError.value = "";
  try {
    await colabOneCommand("drive.setup_headless", {});
    if (disposed || reqGen !== headlessCheckGen) {
      return;
    }
    emit("sync");
    headlessReconcileTimer = setTimeout(() => {
      headlessReconcileTimer = null;
      if (
        !disposed &&
        reqGen === headlessCheckGen &&
        checkingHeadlessInModal.value &&
        !sawHeadlessOpInModal.value &&
        !props.state.operation
      ) {
        finishHeadlessCheckInModal();
      }
    }, 2500);
  } catch (e) {
    if (disposed || reqGen !== headlessCheckGen) {
      return;
    }
    clearHeadlessTimer();
    checkingHeadlessInModal.value = false;
    sawHeadlessOpInModal.value = false;
    driveModalError.value = String(e);
  }
}

async function toggleAutoDriveFromModal(next: boolean) {
  if (isShareMode.value) return;
  if (savingAutoDriveInModal.value) return;
  savingAutoDriveInModal.value = true;
  driveModalError.value = "";
  try {
    await colabOneCommand("settings.save", { auto_drive: next });
    emit("sync");
  } catch (e) {
    driveModalError.value = String(e);
  } finally {
    savingAutoDriveInModal.value = false;
  }
}

function exportTargetFromModal() {
  if (isShareMode.value) return;
  if (driveModalTargetGroupId.value) {
    const group = groupedOutputs.value.find(
      (g) => g.id === driveModalTargetGroupId.value,
    );
    if (group) {
      void exportAlbumToDrive(group, { fromModal: true });
      return;
    }
  }
  if (!driveModalTarget.value) return;
  void runDriveExport(driveModalTarget.value, { fromModal: true });
}

function armAutoReleaseFromModal() {
  if (isShareMode.value) return;
  void setWorkflowAutoRelease(true, { fromModal: true });
}

function triggerUpgradeFromDriveModal() {
  if (isShareMode.value) return;
  driveModalOpen.value = false;
  emit("upgrade");
}

function openSettingsFromDriveModal() {
  if (isShareMode.value) return;
  driveModalOpen.value = false;
  outputsDrawerOpen.value = false;
  paramDrawerOpen.value = false;
  emit("settings");
}

async function exportOutput(item: WorkflowOutput) {
  if (
    (isShareMode.value && !shareCanDownloadOutput.value) ||
    !canLoadOutputAsset(item) ||
    exportingOutputs.value[item.id] ||
    deletingOutputs.value[item.id] ||
    isItemParentGroupBusy(item.id)
  ) {
    return;
  }
  exportingOutputs.value = { ...exportingOutputs.value, [item.id]: true };
  markOutputItemsRead([item.id]);
  try {
    const path = await colabOneExportWorkflowOutput(item.id);
    if (path) {
      setNoticeKey("comfy.noticeExported");
    }
  } catch (e) {
    reportError(e);
  } finally {
    const next = { ...exportingOutputs.value };
    delete next[item.id];
    exportingOutputs.value = next;
  }
}

async function deleteOutput(target: WorkflowOutput) {
  if (
    !canDeleteOutputItem(target) ||
    deletingOutputs.value[target.id] ||
    exportingOutputs.value[target.id] ||
    exportingDriveOutputs.value[target.id] ||
    isItemParentGroupBusy(target.id)
  ) {
    return;
  }
  deletingOutputs.value = { ...deletingOutputs.value, [target.id]: true };
  try {
    abortOutputFetch(target.id);
    const res = await colabOneCommand("comfyui.output.delete", {
      id: target.id,
    });
    const url = blobUrls.value[target.id];
    if (url) {
      delete blobUrls.value[target.id];
      revokeBlobUrlsDeferred([url]);
    }
    delete streamUrls.value[target.id];
    delete streamFallbackToBlob.value[target.id];
    delete bufferingStreams.value[target.id];
    delete failedOutputs.value[target.id];
    if (exportedDriveOutputs.value[target.id]) {
      const nextExported = { ...exportedDriveOutputs.value };
      delete nextExported[target.id];
      exportedDriveOutputs.value = nextExported;
    }
    emit("sync");
    if (res?.manual_cloud_cleanup) {
      emit("clearError");
      const reason =
        typeof res.warning_reason === "string" ? res.warning_reason : "";
      emit(
        "notify",
        formatDeleteOutputManualCloudWarning(reason, false, 1),
        "warning",
      );
    } else {
      setNoticeKey("comfy.noticeDeletedOutput");
    }
  } catch (e) {
    reportError(e);
  } finally {
    const next = { ...deletingOutputs.value };
    delete next[target.id];
    deletingOutputs.value = next;
  }
}

function outputKindLabel(kind: WorkflowOutput["kind"]) {
  if (kind === "video") return t("comfy.kindVideo");
  if (kind === "audio") return t("comfy.kindAudio");
  if (kind === "subtitle") return t("comfy.kindSubtitle");
  return t("comfy.kindImage");
}

function outputKindColor(kind: WorkflowOutput["kind"]) {
  if (kind === "video") return "purple";
  if (kind === "audio") return "cyan";
  if (kind === "subtitle") return "gold";
  return "blue";
}

// Native Canvas tab state
const canvasDomain = ref(props.state.comfy_canvas_settings?.domain || "");
const privacyContext = computed(() => {
  const ctx = buildColabOnePrivacyContext(props.state);
  const extraHosts = [...(ctx.hosts || [])];
  for (const rawCandidate of [
    canvasDomain.value,
    resolvedWebConsoleState.value.public_origin,
  ]) {
    const candidateHost = extractColabOneHostFromInput(rawCandidate);
    if (
      candidateHost &&
      !isColabOnePublicHost(candidateHost) &&
      !extraHosts.includes(candidateHost)
    ) {
      extraHosts.push(candidateHost);
    }
  }
  if (extraHosts.length !== (ctx.hosts || []).length) {
    return { ...ctx, hosts: extraHosts };
  }
  return ctx;
});
function onCanvasDomainUpdate(next: string) {
  canvasDomain.value = next;
  canvasSettingsEdited.value = true;
}

const canvasTunnelToken = ref("");
const canvasTokenInputRef = ref<InstanceType<
  typeof ColabOneSecretInput
> | null>(null);
const canvasSettingsEdited = ref(false);
const copiedCanvasUrl = ref(false);
let copyTimer: ReturnType<typeof setTimeout> | undefined;

watch(
  () => props.state.comfy_canvas_settings,
  (settings) => {
    if (!settings || canvasSettingsEdited.value) return;
    canvasDomain.value = settings.domain || "";
  },
  { deep: true },
);

function closeStudioOverlays(includeStudioOnly: boolean) {
  if (paramDrawerOpen.value) {
    closeParamDrawer();
  }
  modelStudioOpen.value = false;
  animeCastStudioOpen.value = false;
  animeStoryboardOpen.value = false;
  pediatricPose3dGuardModalOpen.value = false;
  aiProviderModalOpen.value = false;
  presetsPopoverOpen.value = false;
  savePresetModalOpen.value = false;
  drawerQueuePopoverOpen.value = false;
  if (includeStudioOnly) {
    importOpen.value = false;
    importDragging.value = false;
    audioLibraryModalOpen.value = false;
    deleteConfirmWorkflowId.value = "";
  }
}

watch(
  () => props.loading,
  (nowLoading, wasLoading) => {
    if (wasLoading && !nowLoading && !userSelectedComfyTab.value) {
      activeTab.value = resolveColabOneDefaultComfyTab(
        comfyTabVisibility.value,
      );
    }
  },
);

watch(showBuiltinWorkflows, (visible, prevVisible) => {
  if (prevVisible === true && !visible && !isShareMode.value) {
    if (selectedWorkflow.value?.source === "builtin") {
      closeStudioOverlays(false);
      selectedWorkflowId.value = pickFallbackStudioWorkflowId(
        visibleStudioWorkflows.value,
      );
    }
  }
});

watch(
  [showStudioTab, showLiveTab],
  ([studioVisible], prev) => {
    const resolved = resolveColabOneActiveComfyTab(
      activeTab.value,
      comfyTabVisibility.value,
    );
    if (activeTab.value !== resolved) {
      activeTab.value = resolved;
    }
    if (prev?.[0] === true && !studioVisible && !isShareMode.value) {
      closeStudioOverlays(true);
    }
  },
  { immediate: true },
);

function onTabChange(key: string | number) {
  const candidate: ColabOneComfyTabKey =
    key === "canvas" ? "canvas" : key === "live" ? "live" : "studio";
  if (visibleComfyTabs.value.includes(candidate)) {
    userSelectedComfyTab.value = true;
    activeTab.value = candidate;
    return;
  }
  activeTab.value = resolveColabOneActiveComfyTab(
    activeTab.value,
    comfyTabVisibility.value,
  );
}

const liveStudioRunning = computed(
  () => gpuReady.value && Boolean(props.state.runtime.live_studio?.running),
);

const canvasState = computed(() => canvas.value?.state || "stopped");
const canvasEnabled = computed(
  () =>
    !!canvas.value?.enabled ||
    canvasState.value === "starting" ||
    canvasState.value === "ready" ||
    canvasState.value === "reconnecting",
);
const canvasReady = computed(
  () => canvasState.value === "ready" && !!canvas.value?.url,
);
const canvasStatusLabel = computed(
  () =>
    ({
      stopped: t("api.statusStopped"),
      starting: t("api.statusStarting"),
      ready: t("api.statusReady"),
      reconnecting: t("api.statusReconnecting"),
      stopping: t("api.statusStopping"),
      failed: t("api.statusFailed"),
    })[canvasState.value] || t("api.statusStopped"),
);
const canvasTagColor = computed(() => {
  if (canvasState.value === "ready") return "success";
  if (
    canvasState.value === "starting" ||
    canvasState.value === "reconnecting"
  ) {
    return "warning";
  }
  if (canvasState.value === "failed") return "error";
  return "default";
});
const canvasBadgeStatus = computed(() => {
  if (canvasState.value === "ready") return "success";
  if (
    canvasState.value === "starting" ||
    canvasState.value === "reconnecting"
  ) {
    return "processing";
  }
  if (canvasState.value === "failed") return "error";
  return "default";
});
const canvasPublicHost = computed(() => extractPublicHost(canvas.value?.url));

async function startCanvas() {
  if (isShareMode.value) return;
  if (!gpuReady.value) return;
  if (!comfyRunning.value) {
    await startComfy();
    return;
  }
  const ok = await actEngine(
    "comfyui.canvas.start",
    {
      mode: "named",
      domain: canvasDomain.value.trim(),
      tunnel_token: canvasTunnelToken.value.trim(),
    },
    "comfy.noticeStartingCanvas",
  );
  if (ok) {
    canvasTunnelToken.value = "";
    canvasTokenInputRef.value?.hide();
    canvasSettingsEdited.value = false;
  }
}

async function saveCanvasSettings() {
  if (isShareMode.value) return;
  const ok = await actEngine(
    "comfyui.canvas.save",
    {
      mode: "named",
      domain: canvasDomain.value.trim(),
      tunnel_token: canvasTunnelToken.value.trim(),
    },
    "comfy.noticeSavedCanvasConfig",
  );
  if (ok) {
    canvasTunnelToken.value = "";
    canvasTokenInputRef.value?.hide();
    canvasSettingsEdited.value = false;
  }
}

async function loadSavedCanvasToken(): Promise<string> {
  if (isShareMode.value) return "";
  const res = await colabOneCommand("comfyui.canvas.tunnel_token");
  return typeof res?.token === "string" ? res.token : "";
}

function onCanvasTokenExtracted() {
  emit("notify", t("api.tunnelTokenExtractedToast"), "success");
}

function onCanvasTokenCopied() {
  emit("notify", t("api.tunnelTokenCopiedToast"), "success");
}

async function stopCanvas() {
  if (isShareMode.value) return;
  await actEngine("comfyui.canvas.stop", {}, "comfy.noticeStoppedCanvas");
}

async function launchCanvas(target: "window" | "browser") {
  if (isShareMode.value) return;
  try {
    await colabOneOpenComfyCanvas(target);
  } catch (e) {
    reportError(e);
  }
}

async function copyCanvasAuthUrl() {
  if (isShareMode.value) return;
  try {
    const res = await colabOneCommand("comfyui.canvas.url");
    if (disposed) return;
    const url =
      typeof res === "string"
        ? res
        : res?.url || res?.auth_url || canvas.value?.url || "";
    if (!url) {
      throw new Error(t("comfy.errNoAuthUrl"));
    }
    await colabOneWriteClipboard(url);
    if (isColabOneDesktopRuntime()) {
      await navigator.clipboard?.writeText(url).catch(() => {});
    }
    if (disposed) return;
    copiedCanvasUrl.value = true;
    clearTimeout(copyTimer);
    copyTimer = setTimeout(() => {
      copiedCanvasUrl.value = false;
    }, 2000);
    setNoticeKey("comfy.noticeCopiedAuthLink");
  } catch (e) {
    if (!disposed) {
      reportError(e);
    }
  }
}

function syncTabsAriaLabel() {
  tabsWrapRef.value
    ?.querySelector('.ant-tabs-nav[role="tablist"]')
    ?.setAttribute("aria-label", t("comfy.modeAria"));
}

function hasVisibleAntOverlay(): boolean {
  if (typeof document === "undefined") return false;
  const overlays = document.querySelectorAll<HTMLElement>(
    [
      ".ant-modal-wrap",
      ".co-pose3d-backdrop",
      "dialog[open]",
      '[role="dialog"][aria-modal="true"]',
      ".ant-popconfirm:not(.ant-popover-hidden)",
      ".ant-popover:not(.ant-popover-hidden)",
      ".ant-dropdown:not(.ant-dropdown-hidden)",
      ".ant-select-dropdown:not(.ant-select-dropdown-hidden)",
    ].join(", "),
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
}

function hasVisibleAntModal(): boolean {
  if (typeof document === "undefined") return false;
  const modals = document.querySelectorAll<HTMLElement>(
    '.ant-modal-wrap, .co-pose3d-backdrop, dialog[open], [role="dialog"][aria-modal="true"]',
  );
  for (const el of modals) {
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
}

watch(
  [
    activeTab,
    busy,
    importOpen,
    driveModalOpen,
    galleryModalOpen,
    outputShareModalOpen,
    workflows,
  ],
  () => {
    const id = deleteConfirmWorkflowId.value;
    if (!id) return;
    if (
      activeTab.value !== "studio" ||
      busy.value ||
      importOpen.value ||
      driveModalOpen.value ||
      galleryModalOpen.value ||
      outputShareModalOpen.value ||
      !workflows.value.some((w) => w.id === id)
    ) {
      deleteConfirmWorkflowId.value = "";
    }
  },
);

watch(
  [
    outputsDrawerOpen,
    outputMultiSelectMode,
    importOpen,
    driveModalOpen,
    galleryModalOpen,
    outputShareModalOpen,
    activeOutputsWorkflowFilterKey,
    displayedGroupedOutputs,
    gpuReady,
    exportingOutputs,
    exportingDriveOutputs,
    deletingOutputs,
    exportingAlbumZips,
    exportingAlbumDrives,
    deletingAlbums,
  ],
  () => {
    const id = deleteConfirmOutputId.value;
    if (!id) return;
    if (
      !outputsDrawerOpen.value ||
      outputMultiSelectMode.value ||
      importOpen.value ||
      driveModalOpen.value ||
      galleryModalOpen.value ||
      outputShareModalOpen.value
    ) {
      deleteConfirmOutputId.value = "";
      return;
    }
    const albumGroup = displayedGroupedOutputs.value.find(
      (g) => g.isAlbum && g.id === id,
    );
    if (albumGroup) {
      if (
        !canDeleteGroup(albumGroup) ||
        exportingAlbumZips.value[albumGroup.id] ||
        exportingAlbumDrives.value[albumGroup.id] ||
        deletingAlbums.value[albumGroup.id] ||
        isAnyGroupItemBusy(albumGroup)
      ) {
        deleteConfirmOutputId.value = "";
      }
      return;
    }
    const singleGroup = displayedGroupedOutputs.value.find(
      (g) => !g.isAlbum && g.items.some((it) => it.id === id),
    );
    const singleItem = singleGroup?.items.find((it) => it.id === id);
    if (
      !singleItem ||
      !canDeleteOutputItem(singleItem) ||
      exportingOutputs.value[singleItem.id] ||
      exportingDriveOutputs.value[singleItem.id] ||
      deletingOutputs.value[singleItem.id] ||
      isItemParentGroupBusy(singleItem.id)
    ) {
      deleteConfirmOutputId.value = "";
    }
  },
);

function hasVisibleAntPopconfirm(): boolean {
  if (typeof document === "undefined") return false;
  const popconfirms = document.querySelectorAll<HTMLElement>(
    ".ant-popconfirm:not(.ant-popover-hidden)",
  );
  for (const el of popconfirms) {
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
}

function handlePanelKeydown(e: KeyboardEvent) {
  if (e.key !== "Escape") return;
  if (
    importOpen.value ||
    driveModalOpen.value ||
    galleryModalOpen.value ||
    outputShareModalOpen.value ||
    dramaReviewModalOpen.value ||
    dramaIntermediateModalOpen.value ||
    hasVisibleAntModal()
  ) {
    return;
  }
  if (deleteConfirmWorkflowId.value || deleteConfirmOutputId.value) {
    e.stopImmediatePropagation();
    deleteConfirmWorkflowId.value = "";
    deleteConfirmOutputId.value = "";
    return;
  }
  if (deletePresetConfirmId.value) {
    e.stopImmediatePropagation();
    deletePresetConfirmId.value = "";
    return;
  }
  if (presetsPopoverOpen.value) {
    if (hasVisibleAntPopconfirm()) {
      return;
    }
    e.stopImmediatePropagation();
    presetsPopoverOpen.value = false;
    return;
  }
  if (mobileAutoReleasePopoverOpen.value) {
    e.stopImmediatePropagation();
    mobileAutoReleasePopoverOpen.value = false;
    return;
  }
  if (drawerQueuePopoverOpen.value) {
    if (hasVisibleAntPopconfirm()) {
      return;
    }
    e.stopImmediatePropagation();
    drawerQueuePopoverOpen.value = false;
    return;
  }
  if (hasVisibleAntOverlay()) {
    return;
  }
  if (paramDrawerOpen.value && selectedWorkflow.value) {
    if (isShortDrama.value) {
      return;
    }
    e.stopImmediatePropagation();
    closeParamDrawer();
  } else if (outputsDrawerOpen.value) {
    e.stopImmediatePropagation();
    closeOutputsDrawer();
  }
}

function onWindowPageHide() {
  flushDraftSave(undefined, { silent: true });
}

function onDocumentVisibilityChange() {
  if (
    typeof document !== "undefined" &&
    document.visibilityState === "hidden"
  ) {
    flushDraftSave(undefined, { silent: true });
  }
}

watch(colabOneLocaleCode, (nextLocale) => {
  syncTabsAriaLabel();
  const wf = selectedWorkflow.value;
  if (!wf) return;
  const current = fieldValues.value;
  const remapped = remapColabOnePresetPromptFieldsForLocale(
    wf.fields,
    current,
    nextLocale,
  );
  let changed = false;
  for (const key of Object.keys(remapped)) {
    if (remapped[key] !== current[key]) {
      changed = true;
      break;
    }
  }
  if (changed) {
    fieldValues.value = remapped;
  }
});

watch(
  () => paramDrawerOpen.value && Boolean(selectedWorkflow.value),
  (visible) => {
    draftStatusController.onVisibilityChange(visible);
  },
);

watch(paramDrawerOpen, (open) => {
  if (!open) {
    drawerQueuePopoverOpen.value = false;
    pauseParamDrawerMedia();
    cancelVoicePreviewPrefetch();
    flushDraftSave();
  }
});

onMounted(() => {
  syncTabsAriaLabel();
  if (props.clockNow === undefined) {
    fallbackClockTimer = setInterval(() => {
      if (typeof document === "undefined" || !document.hidden) {
        fallbackClockNow.value = Date.now();
      }
    }, 1000);
  }
  window.addEventListener("resize", onWindowResize);
  window.addEventListener("keydown", handlePanelKeydown, true);
  window.addEventListener("blur", onWindowPageHide);
  window.addEventListener("pagehide", onWindowPageHide);
  window.addEventListener("beforeunload", onWindowPageHide);
  window.addEventListener("storage", onPanelStorageEvent);
  document.addEventListener("visibilitychange", onDocumentVisibilityChange);
});

onUnmounted(() => {
  cleanupComfyDrawerMobileGestures();
  releasePediatricGuardBack?.();
  releasePediatricGuardBack = null;
  flushDraftSave(undefined, { silent: true });
  cancelDraftSaveTimer();
  draftStatusController.dispose();
  if (fallbackClockTimer !== null) {
    clearInterval(fallbackClockTimer);
    fallbackClockTimer = null;
  }
  window.removeEventListener("resize", onWindowResize);
  window.removeEventListener("keydown", handlePanelKeydown, true);
  window.removeEventListener("blur", onWindowPageHide);
  window.removeEventListener("pagehide", onWindowPageHide);
  window.removeEventListener("beforeunload", onWindowPageHide);
  window.removeEventListener("storage", onPanelStorageEvent);
  document.removeEventListener("visibilitychange", onDocumentVisibilityChange);
  clearTimeout(copyTimer);
  clearDriveModalTimers();
  clearPendingCompletedOutputTarget();
  disposed = true;
  disconnectOutputCardObserver();
  outputCardElements.clear();
  clearInlineAutoplay();
  pauseParamDrawerMedia();
  pauseOutputsDrawerMedia();
  abortAllOutputFetches();
  Object.values(blobUrls.value).forEach((url) => URL.revokeObjectURL(url));
  streamUrls.value = {};
  streamFallbackToBlob.value = {};
  bufferingStreams.value = {};
  revokeAllVoicePreviewUrls();
  revokeAllLocalPreviews();
  emit("drawer-state", { open: false, width: 0, rootSelector: "" });
});

defineExpose({
  openOutputsDrawer,
  openCompletedOutput,
  closeOutputsDrawer,
  outputsCount: computed(() => groupedOutputs.value.length),
  unreadOutputsCount: unreadOutputGroupCount,
  queuedCount: computed(() => queuedWorkflowTasks.value.length),
  hasActiveRun: computed(() =>
    Boolean(comfyRunTask.value || submittingRun.value),
  ),
});
</script>

<template>
  <div class="co-comfy-page" :class="{ 'is-share-mode': isShareMode }">
    <div v-if="!isShareMode" class="co-page-header">
      <div>
        <h1 class="co-page-title">ComfyUI</h1>
        <p class="co-page-subtitle">
          {{
            showStudioTab ? t("comfy.subtitle") : t("comfy.subtitleCanvasOnly")
          }}
        </p>
      </div>
    </div>

    <!-- Top Engine Status Card -->
    <ACard
      v-if="!isShareMode"
      class="co-comfy-engine-card"
      role="region"
      :bordered="true"
      :aria-label="t('comfy.engineStatusAria')"
    >
      <div class="co-comfy-engine-head">
        <div class="co-comfy-engine-icon" aria-hidden="true">
          <ColabOneBrandIcon name="comfyui" :size="22" />
        </div>

        <div class="co-comfy-engine-meta">
          <div class="co-comfy-engine-title-row">
            <h2>{{ t("comfy.engineTitle") }}</h2>
            <template v-if="props.loading">
              <ColabOneSkeleton :width="72" :height="22" variant="pill" inline />
              <ColabOneSkeleton
                :width="64"
                :height="22"
                variant="tag"
                tone="subtle"
                :delay="60"
                inline
              />
            </template>
            <template v-else>
              <ATag :color="engineStatus.color" class="co-comfy-status-tag co-sk-reveal">
                <ABadge :status="engineStatus.badge" />
                <span>{{ engineStatus.label }}</span>
              </ATag>
              <ATag class="co-comfy-mono co-sk-reveal">{{ comfyTag }}</ATag>
              <ATag
                v-if="comfyRunning"
                :color="queueBusy ? 'processing' : 'default'"
                class="co-comfy-queue-tag co-sk-reveal"
              >
                {{
                  t("comfy.queueCounts", {
                    running: queueRunning,
                    pending: queuePending + workflowQueuePendingCount,
                  })
                }}
              </ATag>
            </template>
          </div>

          <p class="co-comfy-engine-sub">
            <ColabOneSkeleton
              v-if="props.loading"
              width="66%"
              :height="14"
              variant="text"
              tone="subtle"
              :delay="85"
            />
            <template v-else-if="!gpuReady">
              {{
                gpuStarting
                  ? t("comfy.gpuStartingDesc")
                  : t("comfy.gpuStoppedDesc")
              }}
            </template>
            <template v-else-if="comfyRunning">
              {{
                props.state.settings.release_mode === "never"
                  ? t("comfy.runningReleaseNeverHint")
                  : props.state.settings.release_mode === "cu_limit"
                    ? t("comfy.runningReleaseCuLimitHint", {
                        limit: formatColabOneCULimitValue(
                          props.state.settings.release_cu_limit,
                        ),
                      })
                    : t("comfy.runningIdleHint", {
                        policy: formatIdlePolicyLabel(
                          props.state.settings.idle_minutes,
                        ),
                      })
              }}
            </template>
            <template v-else-if="comfyStarting">
              {{ t("comfy.preparingDesc") }}
            </template>
            <template v-else-if="comfyRunTask">
              {{
                t("comfy.nativeRunActiveDesc", {
                  name: runningWorkflowName,
                  policy: formatIdlePolicyLabel(
                    props.state.settings.idle_minutes,
                    props.state.settings.release_mode,
                    props.state.settings.release_cu_limit,
                  ),
                })
              }}
            </template>
            <template v-else>
              {{ t("comfy.readyToStartDesc") }}
            </template>
          </p>
        </div>

        <div class="co-comfy-engine-actions">
          <ColabOneSkeleton
            v-if="props.loading"
            :width="116"
            :height="32"
            variant="button"
            :delay="105"
          />
          <ASpace v-else wrap :size="8">
            <template v-if="comfyRunning">
              <AButton
                :disabled="engineActionBlocked"
                @click="freeComfyVram"
              >
                <template #icon><PhBroom :size="15" /></template>
                {{ t("comfy.freeVram") }}
              </AButton>
              <AButton
                danger
                :disabled="engineActionBlocked"
                @click="stopComfy"
              >
                <template #icon><PhStop :size="14" weight="fill" /></template>
                {{ t("comfy.stopComfy") }}
              </AButton>
            </template>
            <template v-else>
              <ColabOneTooltip
                :title="
                  !gpuReady
                    ? gpuStarting
                      ? t('api.gpuStartingTooltip')
                      : t('api.startGpuFirstTooltip')
                    : engineActionBlocked && !comfyStarting
                      ? t('comfy.runBlockedBusy')
                      : ''
                "
              >
                <AButton
                  type="primary"
                  :loading="comfyStarting"
                  :disabled="!gpuReady || engineActionBlocked || comfyStarting"
                  @click="startComfy"
                >
                  <template #icon><PhPlay :size="14" weight="fill" /></template>
                  {{ comfyStarting ? t("comfy.preparingBtn") : t("comfy.startComfy") }}
                </AButton>
              </ColabOneTooltip>
              <AButton
                v-if="!gpuReady"
                :type="gpuStarting ? 'default' : 'primary'"
                @click="emit('device')"
              >
                <template #icon><PhHardDrives :size="15" /></template>
                {{ gpuStarting ? t("api.viewGpuProgress") : t("api.goStartGpu") }}
              </AButton>
            </template>
          </ASpace>
        </div>
      </div>

      <!-- Notice when a GGUF LLM is currently loaded in VRAM -->
      <AAlert
        v-if="gpuReady && !comfyRunning && !comfyStarting && hasLoadedLLM"
        type="info"
        show-icon
        class="co-comfy-card-alert"
        :message="llmUnloadNotice"
      />

      <!-- Engine error banner -->
      <AAlert
        v-if="comfy?.error"
        type="error"
        show-icon
        class="co-comfy-card-alert"
      >
        <template #message>
          <ColabOnePrivacyText
            :text="tb(comfy.error)"
            :context="privacyContext"
          />
        </template>
      </AAlert>

      <!-- Active ComfyUI task progress bar -->
      <div v-if="comfyTask" class="co-comfy-task-banner" role="status">
        <div class="co-comfy-task-info">
          <div class="co-comfy-task-head">
            <div class="co-comfy-task-head-main">
              <ATag
                v-if="comfyTtsPreviewTask"
                color="blue"
                class="co-comfy-meta-tag"
              >
                {{ t("comfy.taskKindTtsPreview") }}
              </ATag>
              <strong>{{
                comfyTask.message
                  ? tb(comfyTask.message)
                  : comfyTtsPreviewTask
                    ? t("comfy.taskKindTtsPreview")
                    : t("comfy.taskRunningFallback")
              }}</strong>
            </div>
            <div class="co-comfy-task-metrics">
              <span
                v-if="comfyTaskElapsedText"
                class="co-comfy-task-elapsed co-comfy-mono"
                data-testid="comfy-task-elapsed"
              >
                <PhClock :size="13" aria-hidden="true" />
                <span>{{
                  t("task.elapsedLive", { duration: comfyTaskElapsedText })
                }}</span>
              </span>
              <span class="co-comfy-mono">{{ comfyTaskPercent }}%</span>
            </div>
          </div>
          <div
            v-if="comfyTaskDownloadSummary"
            class="co-comfy-task-download-meta"
          >
            <span class="co-comfy-mono">
              {{ comfyTaskDownloadSummary.primary }}
            </span>
            <span
              v-if="comfyTaskDownloadSummary.etaText"
              class="co-comfy-meta-dot"
              aria-hidden="true"
              >·</span
            >
            <span v-if="comfyTaskDownloadSummary.etaText" class="co-comfy-mono">
              {{ comfyTaskDownloadSummary.etaText }}
            </span>
            <span
              v-if="comfyTaskDownloadSummary.filename"
              class="co-comfy-meta-dot"
              aria-hidden="true"
            >·</span>
            <span
              v-if="comfyTaskDownloadSummary.filename"
              class="co-comfy-task-download-file co-comfy-mono"
            >
              {{
                comfyTaskDownloadSummary.fileCounter
                  ? `[${comfyTaskDownloadSummary.fileCounter}] ${comfyTaskDownloadSummary.filename}`
                  : comfyTaskDownloadSummary.filename
              }}
            </span>
          </div>
          <AProgress
            :percent="comfyTaskPercent"
            status="active"
            :show-info="false"
            size="small"
          />
        </div>
        <div class="co-comfy-task-actions">
          <AButton
            v-if="comfyRunTask"
            size="small"
            class="co-comfy-task-outputs-btn"
            @click="openOutputsDrawer"
          >
            <template #icon><PhImage :size="14" /></template>
            {{ t("comfy.viewOutputsShort") }}
          </AButton>
          <AButton
            size="small"
            danger
            :loading="Boolean(comfyTask && cancellingTaskId === comfyTask.id)"
            :disabled="cancellingTaskId !== null || clearingQueue"
            @click="cancelActiveTask"
          >
            {{
              comfyRunTask && queuedWorkflowTasks.length > 0
                ? t("comfy.queueStopCurrent")
                : t("comfy.cancelTask")
            }}
          </AButton>
        </div>

        <!-- Inline Collapsible Queued Workflow Strip (Host Banner) -->
        <div
          v-if="comfyRunTask && queuedWorkflowTasks.length > 0"
          class="co-comfy-queue-strip"
          data-testid="comfy-host-queue-strip"
        >
          <button
            type="button"
            class="co-comfy-queue-strip-toggle"
            :aria-expanded="hostTaskQueueExpanded"
            data-testid="comfy-host-queue-strip-toggle"
            @click="hostTaskQueueExpanded = !hostTaskQueueExpanded"
          >
            <span class="co-comfy-queue-strip-title">
              <PhQueue :size="14" weight="duotone" aria-hidden="true" />
              <span>{{
                t("comfy.queuePendingStripTitle", {
                  count: queuedWorkflowTasks.length,
                })
              }}</span>
            </span>
            <span class="co-comfy-queue-strip-action">
              <span>{{
                hostTaskQueueExpanded
                  ? t("comfy.queueCollapse")
                  : t("comfy.queueExpand")
              }}</span>
              <PhCaretUp v-if="hostTaskQueueExpanded" :size="12" weight="bold" />
              <PhCaretDown v-else :size="12" weight="bold" />
            </span>
          </button>
          <div v-if="hostTaskQueueExpanded" class="co-comfy-queue-strip-body">
            <ColabOneWorkflowQueuePanel
              :running-task="comfyRunTask"
              :queued-tasks="queuedWorkflowTasks"
              :workflows="workflows"
              :limit="workflowQueueLimit"
              :global-pending-count="workflowQueuePendingCount"
              :cancelling-task-id="cancellingTaskId"
              :clearing-queue="clearingQueue"
              :show-running-section="false"
              :compact="true"
              @cancel-task="cancelTaskById"
              @clear-queue="clearWaitingQueue"
            />
          </div>
        </div>

        <!-- Running Workflow Auto-Release After Cloud Sync Toggle Strip -->
        <div
          v-if="comfyRunTask"
          class="co-comfy-autorelease-strip"
          :class="{
            'is-armed': workflowAutoReleaseEnabled,
            'is-warning': workflowAutoReleaseDriveDisconnected,
          }"
          data-testid="comfy-task-auto-release-strip"
        >
          <div class="co-comfy-autorelease-strip-left">
            <span class="co-comfy-autorelease-heading">
              <PhPower
                :size="15"
                weight="duotone"
                class="co-comfy-autorelease-icon"
                aria-hidden="true"
              />
              <span class="co-comfy-autorelease-label">
                {{ t("comfy.autoReleaseSwitchLabel") }}
              </span>
            </span>
            <ATag
              v-if="workflowAutoReleaseState === 'syncing'"
              color="processing"
              class="co-comfy-meta-tag"
            >
              {{ t("comfy.autoReleaseTagSyncing") }}
            </ATag>
            <ATag
              v-else-if="workflowAutoReleaseState === 'releasing'"
              color="success"
              class="co-comfy-meta-tag"
            >
              {{ t("comfy.autoReleaseTagReleasing") }}
            </ATag>
            <ATag
              v-else-if="workflowAutoReleaseDriveDisconnected"
              color="warning"
              class="co-comfy-meta-tag"
            >
              {{ t("comfy.autoReleaseTagDriveLost") }}
            </ATag>
            <ATag
              v-else-if="workflowAutoReleaseEnabled"
              color="success"
              class="co-comfy-meta-tag"
            >
              {{ t("comfy.autoReleaseTagArmed") }}
            </ATag>
            <span
              v-if="
                workflowAutoReleaseEnabled &&
                !workflowAutoReleaseDriveDisconnected &&
                workflowAutoReleaseState !== 'syncing' &&
                workflowAutoReleaseState !== 'releasing' &&
                queuedWorkflowTasks.length > 0
              "
              class="co-comfy-autorelease-hint"
            >
              {{ t("comfy.autoReleaseQueueArmedHint") }}
            </span>
            <span
              v-else-if="!workflowAutoReleaseEnabled && !workflowAutoReleaseDriveDisconnected && workflowAutoReleaseState !== 'syncing' && workflowAutoReleaseState !== 'releasing'"
              class="co-comfy-autorelease-hint"
            >
              {{
                state.setup.drive
                  ? t("comfy.autoReleaseStripHintReady")
                  : t("comfy.autoReleaseStripHintNeedDrive")
              }}
            </span>
            <AButton
              v-if="workflowAutoReleaseDriveDisconnected"
              type="link"
              size="small"
              class="co-inline-link"
              @click="openDriveSetupModal(null, false, 'auto_release', true)"
            >
              {{ t("comfy.autoReleaseReconnectDrive") }}
            </AButton>
          </div>
          <div class="co-comfy-autorelease-strip-right">
            <ColabOneTooltip :title="autoReleaseSwitchTooltip">
              <span class="co-comfy-autorelease-switch-wrap">
                <ASwitch
                  size="small"
                  :checked="workflowAutoReleaseEnabled"
                  :loading="workflowAutoReleaseBusy"
                  :disabled="!gpuReady || workflowAutoReleaseLocked"
                  data-testid="comfy-task-auto-release-switch"
                  @change="onWorkflowAutoReleaseToggle"
                />
              </span>
            </ColabOneTooltip>
          </div>
        </div>
      </div>

      <!-- Active One-Shot "Run & Release" status strip -->
      <div
        v-if="!isShareMode && oneShotWorkflowActive && oneShotWorkflow"
        class="co-comfy-oneshot-strip"
        :class="{ 'is-armed': oneShotWorkflow.auto_release }"
        role="status"
        data-testid="comfy-oneshot-strip"
      >
        <div class="co-comfy-oneshot-strip-left">
          <ASpin size="small" />
          <ATag color="blue" class="co-comfy-meta-tag">
            {{ t("comfy.oneShotTag") }}
          </ATag>
          <strong class="co-comfy-oneshot-name">
            {{ tb(oneShotWorkflow.workflow_name || oneShotWorkflow.workflow_id) }}
          </strong>
          <span class="co-comfy-oneshot-msg">
            {{ tb(oneShotWorkflow.message) }}
          </span>
        </div>
        <div class="co-comfy-oneshot-strip-right">
          <ColabOneTooltip :title="t('comfy.oneShotAutoReleaseToggleTooltip')">
            <div
              class="co-comfy-oneshot-release-toggle"
              data-testid="comfy-oneshot-auto-release"
            >
              <span>{{ t("comfy.oneShotAutoReleaseShort") }}</span>
              <ASwitch
                size="small"
                :checked="Boolean(oneShotWorkflow.auto_release)"
                :loading="oneShotBusy"
                data-testid="comfy-oneshot-auto-release-switch"
                @change="onOneShotAutoReleaseToggle"
              />
            </div>
          </ColabOneTooltip>
          <AButton
            size="small"
            :disabled="oneShotBusy"
            data-testid="comfy-oneshot-cancel-btn"
            @click="cancelOneShotWorkflow(false)"
          >
            {{ t("comfy.oneShotCancelBtn") }}
          </AButton>
          <AButton
            v-if="canCancelGpuFromOneShotBanner"
            size="small"
            danger
            :disabled="oneShotBusy"
            data-testid="comfy-oneshot-cancel-gpu-btn"
            @click="cancelOneShotWorkflow(true)"
          >
            {{ t("comfy.oneShotCancelWithGpuBtn") }}
          </AButton>
        </div>
      </div>

      <AAlert
        v-else-if="!isShareMode && oneShotWorkflowFailed && oneShotWorkflow"
        type="warning"
        show-icon
        closable
        class="co-comfy-card-alert"
        data-testid="comfy-oneshot-error-alert"
        @close="dismissOneShotErrorAlert"
      >
        <template #message>
          {{
            t("comfy.oneShotFailedTitle", {
              name: tb(
                oneShotWorkflow.workflow_name || oneShotWorkflow.workflow_id,
              ),
            })
          }}
        </template>
        <template #description>
          <ColabOnePrivacyText
            :text="tb(oneShotWorkflow.error)"
            :context="privacyContext"
          />
        </template>
      </AAlert>

      <!-- Post-workflow auto-release status alert (releasing / sync failure kept alive) -->
      <AAlert
        v-if="workflowAutoReleaseErrorVisible"
        type="warning"
        show-icon
        closable
        class="co-comfy-card-alert"
        data-testid="comfy-auto-release-error-alert"
        @close="dismissAutoReleaseErrorAlert"
      >
        <template #message>
          {{ t("comfy.autoReleaseFailedKeptTitle") }}
        </template>
        <template #description>
          <ColabOnePrivacyText
            :text="tb(workflowAutoRelease?.error || '')"
            :context="privacyContext"
          />
        </template>
      </AAlert>
      <AAlert
        v-else-if="
          gpuReady &&
          !comfyTask &&
          (workflowAutoReleaseState === 'releasing' ||
            workflowAutoReleaseState === 'syncing')
        "
        type="info"
        show-icon
        class="co-comfy-card-alert"
        data-testid="comfy-auto-release-progress-alert"
      >
        <template #message>
          {{
            workflowAutoRelease?.message
              ? tb(workflowAutoRelease.message)
              : t("comfy.autoReleaseReleasingFallback")
          }}
        </template>
      </AAlert>
    </ACard>

    <!-- Guest Shared Workflow Workspace -->
    <div v-if="isShareMode" class="co-comfy-share-workspace">
      <!-- Active Guest Task Progress & Waiting Queue Card -->
      <div
        v-if="comfyTask || queuedWorkflowTasks.length > 0"
        class="co-comfy-share-task-card"
        data-testid="comfy-share-task-card"
      >
        <div v-if="comfyTask" class="co-comfy-task-banner" role="status">
          <div class="co-comfy-task-info">
            <div class="co-comfy-task-head">
              <div class="co-comfy-task-head-main">
                <ATag
                  v-if="comfyTtsPreviewTask"
                  color="blue"
                  class="co-comfy-meta-tag"
                >
                  {{ t("comfy.taskKindTtsPreview") }}
                </ATag>
                <strong>{{
                  comfyTask.message
                    ? tb(comfyTask.message)
                    : comfyTtsPreviewTask
                      ? t("comfy.taskKindTtsPreview")
                      : t("comfy.taskRunningFallback")
                }}</strong>
              </div>
              <div class="co-comfy-task-metrics">
                <span
                  v-if="comfyTaskElapsedText"
                  class="co-comfy-task-elapsed co-comfy-mono"
                  data-testid="comfy-task-elapsed"
                >
                  <PhClock :size="13" aria-hidden="true" />
                  <span>{{
                    t("task.elapsedLive", { duration: comfyTaskElapsedText })
                  }}</span>
                </span>
                <span class="co-comfy-mono">{{ comfyTaskPercent }}%</span>
              </div>
            </div>
            <div
              v-if="comfyTaskDownloadSummary"
              class="co-comfy-task-download-meta"
            >
              <span class="co-comfy-mono">
                {{ comfyTaskDownloadSummary.primary }}
              </span>
              <span
                v-if="comfyTaskDownloadSummary.etaText"
                class="co-comfy-meta-dot"
                aria-hidden="true"
              >·</span>
              <span
                v-if="comfyTaskDownloadSummary.etaText"
                class="co-comfy-mono"
              >
                {{ comfyTaskDownloadSummary.etaText }}
              </span>
              <span
                v-if="comfyTaskDownloadSummary.filename"
                class="co-comfy-meta-dot"
                aria-hidden="true"
              >·</span>
              <span
                v-if="comfyTaskDownloadSummary.filename"
                class="co-comfy-task-download-file co-comfy-mono"
              >
                {{
                  comfyTaskDownloadSummary.fileCounter
                    ? `[${comfyTaskDownloadSummary.fileCounter}] ${comfyTaskDownloadSummary.filename}`
                    : comfyTaskDownloadSummary.filename
                }}
              </span>
            </div>
            <AProgress
              :percent="comfyTaskPercent"
              status="active"
              :show-info="false"
              size="small"
            />
          </div>
          <div class="co-comfy-task-actions">
            <AButton
              v-if="comfyRunTask"
              size="small"
              class="co-comfy-task-outputs-btn"
              @click="openOutputsDrawer"
            >
              <template #icon><PhImage :size="14" /></template>
              {{ t("comfy.viewOutputsShort") }}
            </AButton>
            <AButton
              size="small"
              danger
              :loading="Boolean(comfyTask && cancellingTaskId === comfyTask.id)"
              :disabled="cancellingTaskId !== null || clearingQueue"
              @click="cancelActiveTask"
            >
              {{
                comfyRunTask && queuedWorkflowTasks.length > 0
                  ? t("comfy.queueStopCurrent")
                  : t("comfy.cancelTask")
              }}
            </AButton>
          </div>
        </div>

        <div
          v-if="queuedWorkflowTasks.length > 0"
          class="co-comfy-share-queue-box"
          :class="{ 'has-running-above': Boolean(comfyTask) }"
          data-testid="comfy-share-queue-box"
        >
          <p
            v-if="!comfyTask && guestFirstQueuedAheadCount > 0"
            class="co-comfy-share-queue-ahead"
            data-testid="comfy-share-queue-ahead"
          >
            <PhQueue :size="14" weight="duotone" aria-hidden="true" />
            <span>{{
              t("workflowShare.guestQueueAheadBanner", {
                ahead: guestFirstQueuedAheadCount,
              })
            }}</span>
          </p>
          <ColabOneWorkflowQueuePanel
            :running-task="comfyRunTask"
            :queued-tasks="queuedWorkflowTasks"
            :workflows="workflows"
            :limit="workflowQueueLimit"
            :global-pending-count="workflowQueuePendingCount"
            :is-share-mode="true"
            :has-other-running-workflow="workflowQueueView.hasOtherRunningWorkflow"
            :cancelling-task-id="cancellingTaskId"
            :clearing-queue="clearingQueue"
            :show-running-section="false"
            :compact="true"
            @cancel-task="cancelTaskById"
            @clear-queue="clearWaitingQueue"
          />
        </div>
      </div>

      <!-- Initial Cold-Start Skeleton -->
      <div
        v-if="props.loading && !workflows.length"
        class="co-comfy-workflow-list"
        role="status"
        aria-busy="true"
      >
        <span class="co-sr-only">{{ t("common.loading") }}</span>
        <div
          v-for="idx in 2"
          :key="idx"
          class="co-comfy-workflow-item co-comfy-wf-skeleton"
        >
          <div class="co-comfy-wf-card-head">
            <ColabOneSkeleton
              :width="40"
              :height="40"
              :radius="11"
              variant="rect"
              tone="subtle"
              :delay="(idx - 1) * 70"
            />
            <div class="co-comfy-wf-card-heading">
              <ColabOneSkeleton
                width="60%"
                :height="16"
                variant="text"
                :delay="(idx - 1) * 70 + 35"
              />
              <ColabOneSkeleton
                :width="42"
                :height="20"
                variant="tag"
                tone="subtle"
                :delay="(idx - 1) * 70 + 65"
              />
            </div>
          </div>
          <div class="co-comfy-wf-sk-desc">
            <ColabOneSkeleton
              width="92%"
              :height="13"
              variant="text"
              tone="subtle"
              :delay="(idx - 1) * 70 + 90"
            />
            <ColabOneSkeleton
              width="68%"
              :height="13"
              variant="text"
              tone="subtle"
              :delay="(idx - 1) * 70 + 115"
            />
          </div>
          <div class="co-comfy-wf-card-footer">
            <div class="co-comfy-wf-specs">
              <ColabOneSkeleton
                :width="84"
                :height="22"
                variant="pill"
                tone="subtle"
                :delay="(idx - 1) * 70 + 140"
              />
              <ColabOneSkeleton
                :width="88"
                :height="22"
                variant="pill"
                tone="subtle"
                :delay="(idx - 1) * 70 + 155"
              />
            </div>
            <ColabOneSkeleton
              :width="76"
              :height="14"
              variant="text"
              tone="subtle"
              :delay="(idx - 1) * 70 + 165"
            />
          </div>
        </div>
      </div>

      <!-- Empty state in share mode -->
      <ACard
        v-else-if="!workflows.length"
        class="co-comfy-card co-comfy-empty-card"
        data-testid="comfy-share-empty-workflows"
      >
        <AEmpty :description="t('workflowShare.guestEmptyWorkflows')">
          <template #image>
            <div class="co-comfy-empty-emblem">
              <PhTreeStructure :size="30" weight="duotone" />
            </div>
          </template>
        </AEmpty>
      </ACard>

      <!-- Populated Guest Workflow Card Grid -->
      <div
        v-else
        class="co-comfy-workflow-list co-sk-reveal"
        role="list"
        :aria-label="t('comfy.selectWorkflowAria')"
      >
        <div
          v-for="entry in studioEntries"
          :key="entry.key"
          role="listitem"
          class="co-comfy-workflow-item is-split-footer"
          :class="{
            'is-selected':
              paramDrawerOpen &&
              entry.workflows.some((w) => w.id === selectedWorkflowId),
            'is-disabled': isSubmittingAnyRun || hasUploadingField,
          }"
          :data-workflow-entry-key="
            entry.isGroup ? COLABONE_DIGITAL_HUMAN_GROUP_KEY : entry.key
          "
        >
          <button
            type="button"
            class="co-comfy-wf-card-trigger"
            :disabled="isSubmittingAnyRun || hasUploadingField"
            :aria-expanded="
              paramDrawerOpen &&
              entry.workflows.some((w) => w.id === selectedWorkflowId)
            "
            @click="openStudioEntryDrawer(entry)"
          >
            <div class="co-comfy-wf-card-head">
              <div
                class="co-comfy-wf-emblem"
                :class="{
                  'is-pipeline':
                    entry.primary.pipeline?.kind === 'digital_human' ||
                    entry.primary.pipeline?.kind === 'fashion_tryon' ||
                    ['anime_drama','short_drama'].includes(entry.primary.pipeline?.kind || '') ||
                    entry.primary.pipeline?.kind === 'audio_extract',
                }"
                aria-hidden="true"
              >
                <PhVideoCamera
                  v-if="entry.primary.pipeline?.kind === 'digital_human'"
                  :size="20"
                  weight="duotone"
                />
                <PhTShirt
                  v-else-if="entry.primary.pipeline?.kind === 'fashion_tryon'"
                  :size="20"
                  weight="duotone"
                />
                <PhFilmSlate
                  v-else-if="['anime_drama','short_drama'].includes(entry.primary.pipeline?.kind || '')"
                  :size="20"
                  weight="duotone"
                />
                <PhWaveform
                  v-else-if="entry.primary.pipeline?.kind === 'audio_extract'"
                  :size="20"
                  weight="duotone"
                />
                <ColabOneBrandIcon v-else name="comfyui" :size="18" />
              </div>

              <div class="co-comfy-wf-card-heading">
                <strong class="co-comfy-wf-card-title">{{
                  studioEntryDisplayName(entry)
                }}</strong>
                <ATag
                  :color="
                    entry.isGroup || entry.primary.source === 'builtin'
                      ? 'blue'
                      : 'default'
                  "
                  :bordered="false"
                  class="co-comfy-source-tag"
                >
                  {{
                    entry.isGroup || entry.primary.source === "builtin"
                      ? t("comfy.sourceBuiltin")
                      : t("comfy.sourceCustom")
                  }}
                </ATag>
              </div>
            </div>

            <p
              v-if="entry.isGroup || entry.primary.description"
              class="co-comfy-workflow-desc"
            >
              {{
                entry.isGroup
                  ? t("comfy.digitalHumanUnifiedDesc")
                  : tb(entry.primary.description)
              }}
            </p>

            <div
              v-if="entry.primary.pipeline?.kind === 'digital_human'"
              class="co-comfy-wf-io-strip"
            >
              <div class="co-comfy-wf-io-row">
                {{ t("comfy.ioInputDigitalHuman") }}
              </div>
              <div class="co-comfy-wf-io-row">
                {{ t("comfy.ioOutputDigitalHuman") }}
              </div>
            </div>
            <div
              v-else-if="entry.primary.pipeline?.kind === 'fashion_tryon'"
              class="co-comfy-wf-io-strip"
            >
              <div class="co-comfy-wf-io-row">
                {{ t("comfy.ioInputFashionTryOn") }}
              </div>
              <div class="co-comfy-wf-io-row">
                {{ t("comfy.ioOutputFashionTryOn") }}
              </div>
            </div>
          </button>

          <div
            class="co-comfy-wf-card-footer"
            @click="
              !isSubmittingAnyRun &&
              !hasUploadingField &&
              openStudioEntryDrawer(entry)
            "
          >
            <div class="co-comfy-wf-specs">
              <ColabOneTooltip
                v-for="badge in getStudioEntrySpecBadges(entry)"
                :key="badge.key"
                :title="badge.tooltip"
                placement="top"
              >
                <span
                  class="co-comfy-wf-spec-badge"
                  :class="`is-${badge.kind}`"
                  :data-spec-kind="badge.kind"
                >
                  <PhGraphicsCard
                    v-if="badge.kind === 'vram'"
                    :size="12"
                    weight="duotone"
                    class="co-comfy-wf-spec-icon"
                    aria-hidden="true"
                  />
                  <PhHardDrives
                    v-else-if="badge.kind === 'disk'"
                    :size="12"
                    weight="duotone"
                    class="co-comfy-wf-spec-icon"
                    aria-hidden="true"
                  />
                  <PhStack
                    v-else-if="badge.kind === 'engines'"
                    :size="12"
                    weight="duotone"
                    class="co-comfy-wf-spec-icon"
                    aria-hidden="true"
                  />
                  <PhTreeStructure
                    v-else-if="badge.kind === 'nodes'"
                    :size="12"
                    weight="duotone"
                    class="co-comfy-wf-spec-icon"
                    aria-hidden="true"
                  />
                  <PhSlidersHorizontal
                    v-else-if="badge.kind === 'fields'"
                    :size="12"
                    weight="duotone"
                    class="co-comfy-wf-spec-icon"
                    aria-hidden="true"
                  />
                  <span class="co-comfy-wf-spec-copy"
                    ><span
                      v-if="badge.label"
                      class="co-comfy-wf-spec-label"
                      >{{ badge.label }}</span
                    ><template v-if="badge.label">{{ " " }}</template
                    ><span class="co-comfy-wf-spec-value">{{
                      badge.value
                    }}</span></span
                  >
                </span>
              </ColabOneTooltip>
            </div>
            <div class="co-comfy-wf-footer-actions">
              <ColabOneTooltip
                v-if="showGuestCardOutputsEntry"
                :title="t('comfy.quickOutputsWorkflowTooltip')"
                placement="top"
              >
                <button
                  type="button"
                  class="co-comfy-wf-outputs-btn"
                  :class="{
                    'has-unread': getStudioEntryUnreadOutputCount(entry) > 0,
                  }"
                  :data-testid="`comfy-wf-outputs-${studioEntryShareId(entry)}`"
                  :aria-label="
                    t('comfy.quickOutputsWorkflowAria', {
                      name: studioEntryDisplayName(entry),
                    })
                  "
                  @click.stop="openOutputsDrawerForEntry(entry)"
                >
                  <PhImage :size="14" aria-hidden="true" />
                  <span>{{ t("comfy.quickOutputsWorkflowBtn") }}</span>
                  <span
                    v-if="getStudioEntryUnreadOutputCount(entry) > 0"
                    class="co-comfy-wf-outputs-dot"
                    :data-testid="`comfy-wf-outputs-unread-${studioEntryShareId(entry)}`"
                    aria-hidden="true"
                  />
                  <span
                    v-if="getStudioEntryOutputCount(entry) > 0"
                    class="co-comfy-wf-outputs-count co-comfy-mono"
                    :data-testid="`comfy-wf-outputs-count-${studioEntryShareId(entry)}`"
                  >
                    {{ getStudioEntryOutputCount(entry) }}
                  </span>
                </button>
              </ColabOneTooltip>
              <button
                type="button"
                class="co-comfy-wf-cta"
                :disabled="isSubmittingAnyRun || hasUploadingField"
                @click.stop="openStudioEntryDrawer(entry)"
              >
                <PhSlidersHorizontal :size="14" aria-hidden="true" />
                <span>{{ t("comfy.configureAndRun") }}</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Dual-layer Workspace Tabs -->
    <div v-else ref="tabsWrapRef" class="co-comfy-tabs-wrap">
      <ATabs
        :active-key="activeTab"
        class="co-comfy-tabs"
        @update:active-key="onTabChange"
      >
        <!-- TAB 1: Workflow Studio -->
        <ATabPane v-if="showStudioTab" key="studio">
          <template #tab>
            <span class="co-comfy-tab-label">
              <PhSlidersHorizontal :size="16" />
              <span>{{ t("comfy.tabStudio") }}</span>
              <ABadge
                v-if="studioEntries.length"
                :count="studioEntries.length"
                class="co-comfy-tab-badge"
              />
            </span>
          </template>

          <section class="co-comfy-studio-section" :aria-label="t('comfy.tabStudio')">
            <!-- Studio Action Bar -->
            <div class="co-comfy-studio-toolbar">
              <div class="co-comfy-studio-toolbar-copy">
                <div class="co-comfy-toolbar-title-row">
                  <h2>{{ t("comfy.tabStudio") }}</h2>
                  <ColabOneSkeleton
                    v-if="props.loading"
                    :width="62"
                    :height="22"
                    variant="tag"
                    tone="subtle"
                    inline
                  />
                  <ATag v-else class="co-comfy-count-tag co-sk-reveal">
                    {{
                      studioEntries.length === 1
                        ? t("comfy.studioWorkflowCountOne", { count: 1 })
                        : t("comfy.studioWorkflowCount", {
                            count: studioEntries.length,
                          })
                    }}
                  </ATag>
                </div>
                <p>{{ t("comfy.studioDesc") }}</p>
              </div>
              <ASpace :size="10" wrap class="co-comfy-studio-toolbar-actions">
                <AButton
                  v-if="props.canShareWorkflows"
                  class="co-comfy-share-trigger"
                  :class="{
                    'is-active': (props.activeShareCount || 0) > 0,
                    'has-online': (props.onlineShareCount || 0) > 0,
                  }"
                  data-testid="comfy-share-workflows-btn"
                  @click="
                    deleteConfirmWorkflowId = '';
                    emit('openShareModal');
                  "
                >
                  <template #icon><PhShareNetwork :size="15" /></template>
                  <span>{{ t("comfy.shareWorkflowBtn") }}</span>
                  <span
                    v-if="(props.onlineShareCount || 0) > 0"
                    class="co-comfy-share-online-badge co-comfy-mono"
                    data-testid="comfy-share-workflows-online-badge"
                    :title="
                      (props.backgroundShareCount || 0) > 0
                        ? t('workflowShare.topOnlineAndBgTooltip', {
                            online: props.onlineShareCount ?? 0,
                            bg: props.backgroundShareCount ?? 0,
                          })
                        : t('workflowShare.topOnlineBadgeTooltip', {
                            count: props.onlineShareCount ?? 0,
                          })
                    "
                  >
                    <span class="co-comfy-online-dot" aria-hidden="true" />
                    <span>{{
                      (props.backgroundShareCount || 0) > 0
                        ? t("workflowShare.topOnlineAndBgBadge", {
                            online: props.onlineShareCount ?? 0,
                            bg: props.backgroundShareCount ?? 0,
                          })
                        : t("workflowShare.topOnlineBadge", {
                            count: props.onlineShareCount ?? 0,
                          })
                    }}</span>
                  </span>
                  <span
                    v-else-if="(props.backgroundShareCount || 0) > 0"
                    class="co-comfy-share-bg-badge co-comfy-mono"
                    data-testid="comfy-share-workflows-bg-badge"
                    :title="
                      t('workflowShare.topBackgroundTooltip', {
                        count: props.backgroundShareCount ?? 0,
                      })
                    "
                  >
                    <span class="co-comfy-bg-dot" aria-hidden="true" />
                    <span>{{
                      t("workflowShare.topBackgroundBadge", {
                        count: props.backgroundShareCount ?? 0,
                      })
                    }}</span>
                  </span>
                  <span
                    v-else-if="(props.activeShareCount || 0) > 0"
                    class="co-comfy-share-count co-comfy-mono"
                  >
                    {{ props.activeShareCount }}
                  </span>
                </AButton>
                <AButton
                  class="co-comfy-outputs-trigger"
                  :class="{
                    'is-active': outputsDrawerOpen,
                    'has-unread': unreadOutputGroupCount > 0,
                    'is-running': !!(
                      comfyRunTask ||
                      submittingRun ||
                      queuedWorkflowTasks.length > 0
                    ),
                  }"
                  @click="openOutputsDrawer"
                >
                  <template #icon><PhImage :size="15" /></template>
                  <span>{{ t("comfy.openOutputsBtn") }}</span>
                  <span
                    v-if="
                      comfyRunTask ||
                      submittingRun ||
                      queuedWorkflowTasks.length > 0
                    "
                    class="co-comfy-outputs-pulse co-comfy-outputs-spinner"
                    data-testid="comfy-outputs-processing-spinner"
                    aria-hidden="true"
                  >
                    <svg viewBox="0 0 16 16" width="13" height="13" fill="none">
                      <circle
                        cx="8"
                        cy="8"
                        r="5.5"
                        stroke="currentColor"
                        stroke-width="1.8"
                        stroke-linecap="round"
                        stroke-dasharray="25.92 8.64"
                      />
                    </svg>
                  </span>
                  <span
                    v-if="unreadOutputGroupCount > 0"
                    class="co-comfy-unread-trigger-dot"
                    :title="
                      t('outputProvenance.unreadCountBadge', {
                        count: unreadOutputGroupCount,
                      })
                    "
                    data-testid="comfy-outputs-unread-dot"
                    aria-hidden="true"
                  />
                  <span
                    v-if="groupedOutputs.length > 0"
                    class="co-comfy-outputs-count co-comfy-mono"
                  >
                    {{ groupedOutputs.length }}
                  </span>
                </AButton>
                <AButton
                  @click="openAudioLibraryModal({ mode: 'manage' })"
                >
                  <template #icon><PhMusicNotes :size="15" /></template>
                  {{ t("audioLib.openBtn") }}
                </AButton>
                <AButton
                  type="primary"
                  @click="openImportModal"
                >
                  <template #icon><PhPlus :size="15" /></template>
                  {{ t("comfy.importBtn") }}
                </AButton>
              </ASpace>
            </div>

            <!-- Initial Cold-Start Skeleton -->
            <div
              v-if="props.loading && !studioEntries.length"
              class="co-comfy-workflow-list"
              role="status"
              aria-busy="true"
            >
              <span class="co-sr-only">{{ t("common.loading") }}</span>
              <div class="co-comfy-workflow-item co-comfy-wf-skeleton">
                <div class="co-comfy-wf-card-head">
                  <ColabOneSkeleton
                    :width="40"
                    :height="40"
                    :radius="11"
                    variant="rect"
                    tone="subtle"
                  />
                  <div class="co-comfy-wf-card-heading">
                    <ColabOneSkeleton
                      width="60%"
                      :height="16"
                      variant="text"
                      :delay="35"
                    />
                    <ColabOneSkeleton
                      :width="42"
                      :height="20"
                      variant="tag"
                      tone="subtle"
                      :delay="65"
                    />
                  </div>
                </div>
                <div class="co-comfy-wf-sk-desc">
                  <ColabOneSkeleton
                    width="92%"
                    :height="13"
                    variant="text"
                    tone="subtle"
                    :delay="90"
                  />
                  <ColabOneSkeleton
                    width="68%"
                    :height="13"
                    variant="text"
                    tone="subtle"
                    :delay="115"
                  />
                </div>
                <div class="co-comfy-wf-card-footer">
                  <div class="co-comfy-wf-specs">
                    <ColabOneSkeleton
                      :width="84"
                      :height="22"
                      variant="pill"
                      tone="subtle"
                      :delay="140"
                    />
                    <ColabOneSkeleton
                      :width="88"
                      :height="22"
                      variant="pill"
                      tone="subtle"
                      :delay="155"
                    />
                  </div>
                  <ColabOneSkeleton
                    :width="76"
                    :height="14"
                    variant="text"
                    tone="subtle"
                    :delay="165"
                  />
                </div>
              </div>
            </div>

            <!-- Empty state when no workflows exist -->
            <ACard
              v-else-if="!studioEntries.length"
              class="co-comfy-card co-comfy-empty-card"
              data-testid="comfy-studio-empty-card"
            >
              <AEmpty :description="t('comfy.emptyWorkflows')">
                <template #image>
                  <div class="co-comfy-empty-emblem">
                    <PhTreeStructure :size="30" weight="duotone" />
                  </div>
                </template>
                <p class="co-comfy-empty-copy">
                  {{
                    hasHiddenBuiltinWorkflows
                      ? t("comfy.emptyWorkflowsHiddenBuiltinsDesc")
                      : t("comfy.emptyWorkflowsDesc")
                  }}
                </p>
                <ASpace wrap :size="10" class="co-comfy-empty-actions">
                  <AButton
                    type="primary"
                    @click="openImportModal"
                  >
                    <template #icon><PhUploadSimple :size="15" /></template>
                    {{ t("comfy.importBtnShort") }}
                  </AButton>
                  <AButton
                    @click="onTabChange('canvas')"
                  >
                    <template #icon><PhGraph :size="15" /></template>
                    {{ t("comfy.goCanvasBuild") }}
                  </AButton>
                  <AButton
                    v-if="hasHiddenBuiltinWorkflows"
                    type="link"
                    data-testid="comfy-empty-open-settings-btn"
                    @click="emit('settings')"
                  >
                    {{ t("comfy.enableBuiltinInSettings") }}
                  </AButton>
                </ASpace>
              </AEmpty>
            </ACard>

            <!-- Workflow groups -->
            <div
              v-for="group in studioWorkflowGroups"
              :key="group.pinned ? 'pinned' : 'other'"
              class="co-comfy-wf-group co-sk-reveal"
            >
              <h3 v-if="group.title" class="co-comfy-wf-group-title">
                <PhPushPin
                  v-if="group.pinned"
                  :size="16"
                  weight="fill"
                  aria-hidden="true"
                />
                <PhStack v-else :size="16" aria-hidden="true" />
                {{ group.title }}
                <span class="co-comfy-wf-group-count">
                  {{ group.entries.length }}
                </span>
              </h3>
              <div
                class="co-comfy-workflow-list"
                :class="{
                  'is-pinned': group.pinned,
                  'is-sortable': group.sortable,
                  'is-sorting': group.pinned && workflowDrag,
                }"
                role="list"
                :aria-label="group.title || t('comfy.selectWorkflowAria')"
              >
                <div
                  v-for="(entry, index) in group.entries"
                  :key="entry.key"
                  role="listitem"
                  class="co-comfy-workflow-item is-split-footer has-actions"
                  :class="{
                    'is-dragging': workflowDrag?.key === entry.key,
                    'is-drop-before':
                      workflowDrag?.target === entry.key && !workflowDrag.after,
                    'is-drop-after':
                      workflowDrag?.target === entry.key && workflowDrag.after,
                    'is-selected':
                      paramDrawerOpen &&
                      entry.workflows.some((w) => w.id === selectedWorkflowId),
                    'is-disabled': isSubmittingAnyRun || hasUploadingField,
                    'has-delete':
                      !entry.isGroup && entry.primary.source === 'custom',
                  }"
                  :data-workflow-entry-key="entry.key"
                >
                  <button
                    type="button"
                    class="co-comfy-wf-card-trigger"
                    :disabled="isSubmittingAnyRun || hasUploadingField"
                    @pointerdown="
                      group.sortable &&
                      $event.pointerType === 'mouse' &&
                      startWorkflowDrag(
                        $event,
                        entry.key,
                        studioEntryDisplayName(entry),
                      )
                    "
                    :aria-expanded="
                      paramDrawerOpen &&
                      entry.workflows.some((w) => w.id === selectedWorkflowId)
                    "
                    @click="openStudioEntryDrawer(entry)"
                  >
                    <div class="co-comfy-wf-card-head">
                      <div
                        class="co-comfy-wf-emblem"
                        :class="{
                          'is-pipeline':
                            entry.primary.pipeline?.kind === 'digital_human' ||
                            entry.primary.pipeline?.kind === 'fashion_tryon' ||
                            ['anime_drama','short_drama'].includes(entry.primary.pipeline?.kind || '') ||
                            entry.primary.pipeline?.kind === 'audio_extract',
                        }"
                        aria-hidden="true"
                      >
                        <PhVideoCamera
                          v-if="entry.primary.pipeline?.kind === 'digital_human'"
                          :size="20"
                          weight="duotone"
                        />
                        <PhTShirt
                          v-else-if="
                            entry.primary.pipeline?.kind === 'fashion_tryon'
                          "
                          :size="20"
                          weight="duotone"
                        />
                        <PhFilmSlate
                          v-else-if="
                            ['anime_drama','short_drama'].includes(entry.primary.pipeline?.kind || '')
                          "
                          :size="20"
                          weight="duotone"
                        />
                        <PhWaveform
                          v-else-if="
                            entry.primary.pipeline?.kind === 'audio_extract'
                          "
                          :size="20"
                          weight="duotone"
                        />
                        <ColabOneBrandIcon v-else name="comfyui" :size="18" />
                      </div>

                      <div class="co-comfy-wf-card-heading">
                        <strong class="co-comfy-wf-card-title">{{
                          studioEntryDisplayName(entry)
                        }}</strong>
                        <ATag
                          :color="
                            entry.isGroup || entry.primary.source === 'builtin'
                              ? 'blue'
                              : 'default'
                          "
                          :bordered="false"
                          class="co-comfy-source-tag"
                        >
                          {{
                            entry.isGroup || entry.primary.source === "builtin"
                              ? t("comfy.sourceBuiltin")
                              : t("comfy.sourceCustom")
                          }}
                        </ATag>
                      </div>
                    </div>

                    <p
                      v-if="entry.isGroup || entry.primary.description"
                      class="co-comfy-workflow-desc"
                    >
                      {{
                        entry.isGroup
                          ? t("comfy.digitalHumanUnifiedDesc")
                          : tb(entry.primary.description)
                      }}
                    </p>

                    <div
                      v-if="entry.primary.pipeline?.kind === 'digital_human'"
                      class="co-comfy-wf-io-strip"
                    >
                      <div class="co-comfy-wf-io-row">
                        {{ t("comfy.ioInputDigitalHuman") }}
                      </div>
                      <div class="co-comfy-wf-io-row">
                        {{ t("comfy.ioOutputDigitalHuman") }}
                      </div>
                    </div>
                    <div
                      v-else-if="entry.primary.pipeline?.kind === 'fashion_tryon'"
                      class="co-comfy-wf-io-strip"
                    >
                      <div class="co-comfy-wf-io-row">
                        {{ t("comfy.ioInputFashionTryOn") }}
                      </div>
                      <div class="co-comfy-wf-io-row">
                        {{ t("comfy.ioOutputFashionTryOn") }}
                      </div>
                    </div>
                  </button>

                  <div
                    class="co-comfy-wf-card-footer"
                    @click="
                      !isSubmittingAnyRun &&
                      !hasUploadingField &&
                      openStudioEntryDrawer(entry)
                    "
                  >
                    <div class="co-comfy-wf-specs">
                      <ColabOneTooltip
                        v-for="badge in getStudioEntrySpecBadges(entry)"
                        :key="badge.key"
                        :title="badge.tooltip"
                        placement="top"
                      >
                        <span
                          class="co-comfy-wf-spec-badge"
                          :class="`is-${badge.kind}`"
                          :data-spec-kind="badge.kind"
                        >
                          <PhGraphicsCard
                            v-if="badge.kind === 'vram'"
                            :size="12"
                            weight="duotone"
                            class="co-comfy-wf-spec-icon"
                            aria-hidden="true"
                          />
                          <PhHardDrives
                            v-else-if="badge.kind === 'disk'"
                            :size="12"
                            weight="duotone"
                            class="co-comfy-wf-spec-icon"
                            aria-hidden="true"
                          />
                          <PhStack
                            v-else-if="badge.kind === 'engines'"
                            :size="12"
                            weight="duotone"
                            class="co-comfy-wf-spec-icon"
                            aria-hidden="true"
                          />
                          <PhTreeStructure
                            v-else-if="badge.kind === 'nodes'"
                            :size="12"
                            weight="duotone"
                            class="co-comfy-wf-spec-icon"
                            aria-hidden="true"
                          />
                          <PhSlidersHorizontal
                            v-else-if="badge.kind === 'fields'"
                            :size="12"
                            weight="duotone"
                            class="co-comfy-wf-spec-icon"
                            aria-hidden="true"
                          />
                          <span class="co-comfy-wf-spec-copy"
                            ><span
                              v-if="badge.label"
                              class="co-comfy-wf-spec-label"
                              >{{ badge.label }}</span
                            ><template v-if="badge.label">{{ " " }}</template
                            ><span class="co-comfy-wf-spec-value">{{
                              badge.value
                            }}</span></span
                          >
                        </span>
                      </ColabOneTooltip>
                    </div>
                    <div class="co-comfy-wf-footer-actions">
                      <ColabOneTooltip
                        :title="t('comfy.quickOutputsWorkflowTooltip')"
                        placement="top"
                      >
                        <button
                          type="button"
                          class="co-comfy-wf-outputs-btn"
                          :class="{
                            'has-unread':
                              getStudioEntryUnreadOutputCount(entry) > 0,
                          }"
                          :data-testid="`comfy-wf-outputs-${studioEntryShareId(entry)}`"
                          :aria-label="
                            t('comfy.quickOutputsWorkflowAria', {
                              name: studioEntryDisplayName(entry),
                            })
                          "
                          @click.stop="openOutputsDrawerForEntry(entry)"
                        >
                          <PhImage :size="14" aria-hidden="true" />
                          <span>{{ t("comfy.quickOutputsWorkflowBtn") }}</span>
                          <span
                            v-if="getStudioEntryUnreadOutputCount(entry) > 0"
                            class="co-comfy-wf-outputs-dot"
                            :data-testid="`comfy-wf-outputs-unread-${studioEntryShareId(entry)}`"
                            aria-hidden="true"
                          />
                          <span
                            v-if="getStudioEntryOutputCount(entry) > 0"
                            class="co-comfy-wf-outputs-count co-comfy-mono"
                            :data-testid="`comfy-wf-outputs-count-${studioEntryShareId(entry)}`"
                          >
                            {{ getStudioEntryOutputCount(entry) }}
                          </span>
                        </button>
                      </ColabOneTooltip>
                      <ColabOneTooltip
                        v-if="props.canShareWorkflows"
                        :title="t('comfy.quickShareWorkflowTooltip')"
                        placement="top"
                      >
                        <button
                          type="button"
                          class="co-comfy-wf-share-btn"
                          :data-testid="`comfy-wf-quick-share-${studioEntryShareId(entry)}`"
                          :aria-label="
                            t('comfy.quickShareWorkflowAria', {
                              name: studioEntryDisplayName(entry),
                            })
                          "
                          @click.stop="openQuickShareForEntry(entry)"
                        >
                          <PhShareNetwork :size="14" aria-hidden="true" />
                          <span>{{ t("comfy.quickShareWorkflowBtn") }}</span>
                        </button>
                      </ColabOneTooltip>
                      <button
                        type="button"
                        class="co-comfy-wf-cta"
                        :disabled="isSubmittingAnyRun || hasUploadingField"
                        @click.stop="openStudioEntryDrawer(entry)"
                      >
                        <PhSlidersHorizontal :size="14" aria-hidden="true" />
                        <span>{{ t("comfy.configureAndRun") }}</span>
                      </button>
                    </div>
                  </div>

                  <div class="co-comfy-wf-actions">
                    <ColabOneTooltip
                      v-if="group.sortable"
                      :title="t('comfy.reorderWorkflowHint')"
                      :disabled="!!workflowDrag"
                    >
                      <button
                        type="button"
                        class="co-comfy-wf-grip"
                        :aria-label="
                          t('comfy.reorderWorkflowAria', {
                            name: studioEntryDisplayName(entry),
                            position: index + 1,
                            count: group.entries.length,
                          })
                        "
                        aria-keyshortcuts="ArrowUp ArrowDown ArrowLeft ArrowRight Home End"
                        @pointerdown="
                          startWorkflowDrag(
                            $event,
                            entry.key,
                            studioEntryDisplayName(entry),
                          )
                        "
                        @keydown="onWorkflowOrderKeydown($event, entry.key)"
                        @click.stop
                      >
                        <PhDotsSixVertical
                          :size="19"
                          weight="bold"
                          aria-hidden="true"
                        />
                      </button>
                    </ColabOneTooltip>
                    <ColabOneTooltip :title="group.pinLabel">
                      <button
                        type="button"
                        class="co-comfy-wf-pin-btn"
                        :aria-label="`${group.pinLabel} ${studioEntryDisplayName(entry)}`"
                        :aria-pressed="group.pinned"
                        @click.stop="toggleWorkflowPin(entry, $event)"
                      >
                        <PhPushPin
                          :size="17"
                          :weight="group.pinned ? 'fill' : 'regular'"
                          aria-hidden="true"
                        />
                      </button>
                    </ColabOneTooltip>
                    <APopconfirm
                      v-if="!entry.isGroup && entry.primary.source === 'custom'"
                      :open="deleteConfirmWorkflowId === entry.primary.id"
                      :title="
                        t('comfy.deleteWorkflowTitle', {
                          name: tb(entry.primary.name),
                        })
                      "
                      :description="t('comfy.deleteWorkflowDesc')"
                      :ok-text="t('common.confirmDelete')"
                      :cancel-text="t('common.cancel')"
                      :disabled="busy"
                      :ok-button-props="{ danger: true }"
                      placement="topRight"
                      @open-change="
                        (open) => {
                          if (open) {
                            deleteConfirmWorkflowId = entry.primary.id;
                          } else if (
                            deleteConfirmWorkflowId === entry.primary.id
                          ) {
                            deleteConfirmWorkflowId = '';
                          }
                        }
                      "
                      @confirm="
                        deleteConfirmWorkflowId = '';
                        deleteWorkflow(entry);
                      "
                    >
                      <span class="co-popconfirm-anchor">
                        <ColabOneTooltip
                          :title="t('comfy.deleteWorkflowTooltip')"
                          :disabled="
                            deleteConfirmWorkflowId === entry.primary.id
                          "
                        >
                          <AButton
                            type="text"
                            size="small"
                            danger
                            class="co-comfy-wf-delete-btn"
                            :aria-label="t('comfy.deleteWorkflowTooltip')"
                            :disabled="busy"
                          >
                            <template #icon>
                              <PhTrash :size="15" />
                            </template>
                          </AButton>
                        </ColabOneTooltip>
                      </span>
                    </APopconfirm>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </ATabPane>

        <!-- TAB 2: Live Studio -->
        <ATabPane v-if="showLiveTab" key="live">
          <template #tab>
            <span class="co-comfy-tab-label">
              <PhBroadcast :size="16" />
              <span>{{ t("comfy.tabLive") }}</span>
              <ABadge
                v-if="liveStudioRunning"
                status="success"
                :aria-label="t('comfy.liveActiveAria')"
              />
            </span>
          </template>

          <LiveStudioPanel
            :state="state"
            :loading="loading"
            :active="activeTab === 'live'"
            @notify="(msg, kind) => emit('notify', msg, kind)"
            @error="(msg) => emit('error', msg)"
            @clearError="emit('clearError')"
            @sync="emit('sync')"
            @upgrade="emit('upgrade')"
            @open-canvas-tab="onTabChange('canvas')"
          />
        </ATabPane>

        <!-- TAB 3: Native Canvas -->
        <ATabPane key="canvas">
          <template #tab>
            <span class="co-comfy-tab-label">
              <PhGraph :size="16" />
              <span>{{ t("comfy.tabCanvas") }}</span>
              <ABadge
                v-if="canvasReady"
                status="success"
                :aria-label="t('comfy.canvasActiveAria')"
              />
            </span>
          </template>

          <section class="co-comfy-canvas-section" :aria-label="t('comfy.canvasSectionAria')">
            <!-- Security & Idle-Protection Banner -->
            <AAlert type="info" show-icon class="co-comfy-canvas-security-alert">
              <template #icon>
                <PhShieldCheck :size="20" />
              </template>
              <template #message>
                <div class="co-comfy-canvas-banner-head">
                  <h2>{{ t("comfy.canvasHeading") }}</h2>
                  <ATag :color="canvasTagColor" class="co-comfy-status-tag">
                    <ABadge :status="canvasBadgeStatus" />
                    <span>{{ canvasStatusLabel }}</span>
                  </ATag>
                </div>
              </template>
              <template #description>
                {{ t("comfy.canvasDesc") }}
              </template>
            </AAlert>

            <AAlert
              v-if="canvas?.error"
              type="error"
              show-icon
            >
              <template #message>
                <ColabOnePrivacyText
                  :text="tb(canvas.error)"
                  :context="privacyContext"
                />
              </template>
            </AAlert>

            <div class="co-comfy-canvas-grid">
              <!-- Fixed-Domain Tunnel & Lifecycle Card -->
              <ACard class="co-comfy-card">
                <template #title>
                  <span class="co-comfy-card-title-brand">
                    <ColabOneBrandIcon name="cloudflare" :size="17" />
                    <span>{{ t("comfy.canvasConfigTitle") }}</span>
                  </span>
                </template>
                <div class="co-comfy-named-fields">
                  <p class="co-comfy-canvas-help">
                    {{ t("comfy.canvasConfigDesc") }}
                  </p>

                  <div class="co-comfy-field-control">
                    <label
                      for="comfy-canvas-domain"
                      class="co-comfy-field-label-row"
                    >
                      <span>{{ t("comfy.canvasDomainLabel") }}</span>
                    </label>
                    <ColabOnePrivacyInput
                      id="comfy-canvas-domain"
                      :value="canvasDomain"
                      :disabled="canvasEnabled || busy"
                      placeholder="comfy.example.com"
                      @update:value="onCanvasDomainUpdate"
                    />
                  </div>

                  <div class="co-comfy-field-control">
                    <label
                      for="comfy-canvas-token"
                      class="co-comfy-field-label-row"
                    >
                      <span>{{ t("api.tunnelTokenLabel") }}</span>
                    </label>
                    <ColabOneSecretInput
                      ref="canvasTokenInputRef"
                      id="comfy-canvas-token"
                      v-model:value="canvasTunnelToken"
                      :has-saved="!!state.comfy_canvas_settings?.has_token"
                      :disabled="canvasEnabled || busy"
                      :placeholder="t('comfy.canvasTokenEmptyPlaceholder')"
                      :saved-placeholder="t('api.tunnelTokenSavedPlaceholder')"
                      :load-saved="
                        colabOneRuntimeCapabilities.can_reveal_tunnel_tokens
                          ? loadSavedCanvasToken
                          : undefined
                      "
                      :extract-secret="colabOneExtractTunnelToken"
                      :copyable="true"
                      :copy-label="t('api.copyTunnelTokenTooltip')"
                      @extracted="onCanvasTokenExtracted"
                      @copied="onCanvasTokenCopied"
                      @error="reportError($event)"
                    />
                  </div>

                  <details class="co-comfy-canvas-guide">
                    <summary>{{ t("api.guideSummary") }}</summary>
                    <ol>
                      <li>
                        {{ t("comfy.canvasGuideStep1") }}
                        <AButton
                          type="link"
                          size="small"
                          class="co-inline-link co-comfy-inline-link"
                          @click="openExternalURL('https://one.dash.cloudflare.com/')"
                        >
                          <ColabOneBrandIcon name="cloudflare" :size="14" />
                          {{ t("api.openDashboard") }}
                          <PhArrowSquareOut :size="14" />
                        </AButton>
                      </li>
                      <li>
                        {{ t("api.guideStep2Prefix") }}
                        <code>http://127.0.0.1:8189</code>{{ t("comfy.canvasGuideStep2Suffix") }}
                      </li>
                      <li>
                        {{ t("comfy.canvasGuideStep3") }}
                      </li>
                    </ol>
                  </details>
                </div>

                <ADivider class="co-comfy-form-divider" />

                <ASpace wrap :size="10">
                  <ColabOneTooltip
                    v-if="!gpuReady"
                    :title="
                      gpuStarting
                        ? t('api.gpuStartingTooltip')
                        : t('api.startGpuFirstTooltip')
                    "
                  >
                    <AButton type="primary" disabled>
                      <template #icon>
                        <PhPlay :size="14" weight="fill" />
                      </template>
                      {{ t("comfy.startCanvas") }}
                    </AButton>
                  </ColabOneTooltip>
                  <AButton
                    v-else-if="!comfyRunning"
                    type="primary"
                    :loading="comfyStarting"
                    :disabled="engineActionBlocked || comfyStarting"
                    @click="startComfy"
                  >
                    <template #icon>
                      <PhPlay :size="14" weight="fill" />
                    </template>
                    {{
                      comfyStarting ? t("comfy.preparingBtn") : t("comfy.startComfyFirst")
                    }}
                  </AButton>
                  <AButton
                    v-else-if="canvasEnabled"
                    type="primary"
                    danger
                    :disabled="busy || !!state.operation"
                    @click="stopCanvas"
                  >
                    <template #icon>
                      <PhStop :size="14" weight="fill" />
                    </template>
                    {{ t("comfy.stopCanvas") }}
                  </AButton>
                  <AButton
                    v-else
                    type="primary"
                    :disabled="busy || !!state.operation"
                    @click="startCanvas"
                  >
                    <template #icon>
                      <PhPlay :size="14" weight="fill" />
                    </template>
                    {{ t("comfy.startCanvas") }}
                  </AButton>

                  <AButton
                    v-if="!canvasEnabled"
                    :disabled="busy"
                    @click="saveCanvasSettings"
                  >
                    {{ t("api.saveConfig") }}
                  </AButton>
                </ASpace>
              </ACard>

              <!-- Canvas Status & Launch Card -->
              <ACard
                class="co-comfy-card co-comfy-canvas-access"
                :title="t('comfy.canvasAccessTitle')"
              >
                <template #extra>
                  <ABadge
                    :status="canvasBadgeStatus"
                    :text="canvasStatusLabel"
                  />
                </template>

                <!-- Live Status Indicators -->
                <div class="co-comfy-canvas-metrics">
                  <div class="co-comfy-metric-tile">
                    <span>{{ t("comfy.canvasActiveConns") }}</span>
                    <strong class="co-comfy-mono">
                      {{ canvas?.active_connections ?? 0 }}
                    </strong>
                  </div>
                  <div class="co-comfy-metric-tile">
                    <span>{{ t("comfy.canvasQueue") }}</span>
                    <strong class="co-comfy-mono">
                      {{
                        t("comfy.queueCountsShort", {
                          running: queueRunning,
                          pending: queuePending,
                        })
                      }}
                    </strong>
                  </div>
                </div>

                <!-- Public Host Display (never renders secret auth token) -->
                <div class="co-comfy-host-field">
                  <span class="co-comfy-host-label">{{ t("comfy.canvasPublicHostLabel") }}</span>
                  <div class="co-comfy-host-box">
                    <span
                      v-if="
                        props.loading ||
                        ((canvasState === 'starting' ||
                          canvasState === 'reconnecting') &&
                          !canvasPublicHost)
                      "
                      class="co-comfy-host-sk"
                      role="status"
                      aria-busy="true"
                    >
                      <ColabOneSkeleton
                        width="62%"
                        :height="14"
                        variant="text"
                        :tone="props.loading ? 'default' : 'accent'"
                      />
                      <span class="co-sr-only">{{
                        props.loading ? t("common.loading") : canvasStatusLabel
                      }}</span>
                    </span>
                    <code
                      v-else
                      class="co-comfy-mono co-sk-reveal"
                      data-testid="comfy-canvas-public-host"
                    >
                      <ColabOnePrivacyText
                        v-if="canvasPublicHost"
                        :text="canvasPublicHost"
                        kind="host"
                      />
                      <template v-else>{{
                        t("comfy.canvasPublicHostEmpty")
                      }}</template>
                    </code>
                    <ATag v-if="canvasReady" color="success">HTTPS</ATag>
                  </div>
                </div>

                <!-- Launch Controls -->
                <div v-if="canvasReady" class="co-comfy-canvas-launch-actions co-sk-reveal">
                  <AButton
                    v-if="colabOneRuntimeCapabilities.can_open_native_canvas_window"
                    type="primary"
                    block
                    @click="launchCanvas('window')"
                  >
                    <template #icon><PhAppWindow :size="15" /></template>
                    {{ t("comfy.openInWindow") }}
                  </AButton>
                  <AButton
                    v-else
                    type="primary"
                    block
                    @click="launchCanvas('browser')"
                  >
                    <template #icon><PhBrowsers :size="15" /></template>
                    {{ t("webConsole.webOpenCanvasBrowserOnly") }}
                  </AButton>

                  <div class="co-comfy-canvas-secondary-row">
                    <AButton
                      v-if="colabOneRuntimeCapabilities.can_open_native_canvas_window"
                      block
                      @click="launchCanvas('browser')"
                    >
                      <template #icon><PhBrowsers :size="15" /></template>
                      {{ t("comfy.openInBrowser") }}
                    </AButton>
                    <AButton
                      block
                      @click="copyCanvasAuthUrl"
                    >
                      <template #icon>
                        <PhCheck v-if="copiedCanvasUrl" :size="15" />
                        <PhLink v-else :size="15" />
                      </template>
                      {{ copiedCanvasUrl ? t("comfy.copiedAuthLink") : t("comfy.copyAuthLink") }}
                    </AButton>
                  </div>
                </div>

                <div
                  v-else-if="
                    canvasState === 'starting' || canvasState === 'reconnecting'
                  "
                  class="co-comfy-canvas-connecting"
                  role="status"
                  aria-busy="true"
                >
                  <div class="co-comfy-canvas-connecting-note">
                    <ABadge status="processing" />
                    <span>{{ t("comfy.canvasConnectingHint") }}</span>
                  </div>
                  <div
                    class="co-comfy-canvas-launch-actions co-comfy-canvas-launch-skeleton"
                    aria-hidden="true"
                  >
                    <ColabOneSkeleton
                      width="100%"
                      :height="32"
                      variant="button"
                    />
                    <div class="co-comfy-canvas-secondary-row">
                      <ColabOneSkeleton
                        v-if="colabOneRuntimeCapabilities.can_open_native_canvas_window"
                        width="100%"
                        :height="32"
                        variant="button"
                        tone="subtle"
                        :delay="80"
                      />
                      <ColabOneSkeleton
                        width="100%"
                        :height="32"
                        variant="button"
                        tone="subtle"
                        :delay="140"
                      />
                    </div>
                  </div>
                </div>

                <div v-else class="co-comfy-canvas-waiting">
                  <p>
                    <template v-if="!gpuReady">
                      {{
                        gpuStarting
                          ? t("comfy.canvasGpuStartingHint")
                          : t("comfy.canvasGpuStoppedHint")
                      }}
                      <AButton
                        type="link"
                        size="small"
                        class="co-inline-link co-comfy-inline-link"
                        @click="emit('device')"
                      >
                        {{ gpuStarting ? t("api.viewGpuProgress") : t("comfy.goStartGpuAlt") }}
                      </AButton>
                    </template>
                    <template v-else-if="comfyStarting">
                      {{ t("comfy.preparingDesc") }}
                    </template>
                    <template v-else-if="!comfyRunning">
                      {{ t("comfy.canvasNeedEngineHint") }}
                    </template>
                    <template v-else>
                      {{ t("comfy.canvasReadyToEnableHint") }}
                    </template>
                  </p>
                </div>

                <!-- Dev Mode Save (API Format) Guidance -->
                <AAlert
                  v-if="showStudioTab"
                  type="info"
                  show-icon
                  class="co-comfy-canvas-dev-tip"
                  :message="t('comfy.canvasExportTipTitle')"
                >
                  <template #icon>
                    <PhFileCode :size="18" />
                  </template>
                  <template #description>
                    <p class="co-comfy-dev-tip-copy">
                      {{ t("comfy.canvasExportTipDesc") }}
                    </p>
                    <AButton
                      type="link"
                      size="small"
                      class="co-inline-link co-comfy-tip-link"
                      @click="
                        onTabChange('studio');
                        openImportModal();
                      "
                    >
                      {{ t("comfy.importApiJsonNow") }}
                    </AButton>
                  </template>
                </AAlert>
              </ACard>
            </div>
          </section>
        </ATabPane>
      </ATabs>
    </div>

    <Teleport to="body">
      <div
        v-if="workflowDrag"
        ref="workflowDragPreview"
        class="co-comfy-wf-drag-preview"
        aria-hidden="true"
      >
        <PhDotsSixVertical :size="18" weight="bold" />
        <span>{{ workflowDrag.name }}</span>
      </div>
    </Teleport>

    <ColabOneShortDramaStudio
      v-if="paramDrawerOpen && isShortDrama && selectedWorkflow"
      :key="isShareMode ? colabOneWorkflowShareId : 'host'"
      :scope="isShareMode ? 'share.' + colabOneWorkflowShareId : 'host'"
      :share="isShareMode"
      :state="state"
      :workflow-id="selectedWorkflow.id"
      :providers="effectiveAIProviders"
      :can-run="canSubmitWorkflowRun"
      :can-download="shareCanDownloadOutput"
      :auto-release="(!isShareMode || shareCanAutoRelease) && workflowAutoReleaseEnabled"
      :run-hint="runButtonDisabledTooltip"
      :allow-external="shareAllowExternalApi"
      @settings="openAIProviderModal"
      @cancel="cancelTaskById"
      @device="closeParamDrawer(); emit('device')"
      @upgrade="emit('upgrade')"
      @sync="emit('sync')"
      @close="closeParamDrawer"
      @outputs="openOutputsDrawerWithScope(selectedWorkflowId, '短剧片场')"
    />

    <!-- Drawer 1: Workflow Parameter Configuration Drawer -->
    <ADrawer v-if="!isShortDrama"
      :open="paramDrawerOpen && !!selectedWorkflow"
      placement="right"
      :width="paramDrawerWidth"
      :mask="true"
      :mask-closable="true"
      :keyboard="false"
      :destroy-on-close="false"
      :z-index="1010"
      :header-style="{ padding: '14px 20px' }"
      :body-style="{ padding: '16px 20px 24px', overflowY: 'auto' }"
      :footer-style="{ padding: '12px 20px' }"
      root-class-name="co-comfy-param-drawer-root"
      @update:open="
        (val) => {
          if (!val) closeParamDrawer();
        }
      "
    >
      <template #title>
        <div v-if="selectedWorkflow" class="co-comfy-drawer-title">
          <span
            class="co-comfy-drawer-title-icon"
            :class="{
              'is-pipeline':
                isDigitalHumanWorkflow ||
                isFashionTryOnWorkflow ||
                isAnimeDramaWorkflow,
            }"
            aria-hidden="true"
          >
            <PhVideoCamera
              v-if="isDigitalHumanWorkflow"
              :size="16"
              weight="duotone"
            />
            <PhTShirt
              v-else-if="isFashionTryOnWorkflow"
              :size="16"
              weight="duotone"
            />
            <PhFilmSlate
              v-else-if="isAnimeDramaWorkflow"
              :size="16"
              weight="duotone"
            />
            <ColabOneBrandIcon v-else name="comfyui" :size="15" />
          </span>
          <span class="co-comfy-drawer-title-text">
            {{
              activeDigitalHumanGroup
                ? t("comfy.digitalHumanUnifiedName")
                : tb(selectedWorkflow.name)
            }}
          </span>
          <ATag
            :color="selectedWorkflow.source === 'builtin' ? 'blue' : 'default'"
            :bordered="false"
            class="co-comfy-source-tag"
          >
            {{
              selectedWorkflow.source === "builtin"
                ? t("comfy.sourceBuiltin")
                : t("comfy.sourceCustom")
            }}
          </ATag>
        </div>
      </template>

      <template #extra>
        <APopover
          v-if="selectedWorkflow"
          v-model:open="presetsPopoverOpen"
          trigger="click"
          placement="bottomRight"
          overlay-class-name="co-comfy-drawer-more-popover"
          :destroy-tooltip-on-hide="true"
        >
          <template #content>
            <div
              class="co-comfy-drawer-more-menu"
              data-testid="comfy-workflow-more-menu"
            >
              <div class="co-comfy-preset-popover-head">
                <span class="co-comfy-preset-popover-title">
                  <PhBookmarkSimple :size="13" aria-hidden="true" />
                  <strong>
                    {{
                      currentWorkflowPresets.length > 0
                        ? t("outputProvenance.presetsBtnCount", {
                            count: currentWorkflowPresets.length,
                          })
                        : t("outputProvenance.presetsBtn")
                    }}
                  </strong>
                </span>
                <AButton
                  size="small"
                  type="link"
                  class="co-comfy-preset-save-inline"
                  data-testid="comfy-save-preset-btn"
                  :disabled="
                    isSubmittingAnyRun ||
                    hasUploadingField ||
                    (isShareMode && sharePaused)
                  "
                  @click="
                    presetsPopoverOpen = false;
                    openSavePresetModal();
                  "
                >
                  <template #icon><PhPlus :size="12" /></template>
                  {{ t("outputProvenance.savePresetShort") }}
                </AButton>
              </div>
              <div
                v-if="currentWorkflowPresets.length === 0"
                class="co-comfy-preset-empty"
              >
                {{ t("outputProvenance.presetsEmpty") }}
              </div>
              <div v-else class="co-comfy-preset-list">
                <div
                  v-for="preset in currentWorkflowPresets"
                  :key="preset.id"
                  class="co-comfy-preset-item"
                >
                  <button
                    type="button"
                    class="co-comfy-preset-apply"
                    :disabled="
                      isSubmittingAnyRun ||
                      hasUploadingField ||
                      (isShareMode && sharePaused)
                    "
                    @click="handleApplyWorkflowPreset(preset)"
                  >
                    <span class="co-comfy-preset-name">{{ preset.name }}</span>
                    <span
                      v-if="preset.note || preset.config.engine_label"
                      class="co-comfy-preset-sub"
                    >
                      {{
                        [
                          preset.config.engine_label,
                          preset.config.hand_refiner_label,
                          preset.note,
                        ]
                          .filter(Boolean)
                          .join(" · ")
                      }}
                    </span>
                  </button>
                  <APopconfirm
                    :open="deletePresetConfirmId === preset.id"
                    placement="bottomRight"
                    :title="t('outputProvenance.deletePresetConfirm')"
                    :ok-text="t('common.delete')"
                    :cancel-text="t('common.cancel')"
                    :ok-button-props="{ danger: true }"
                    :destroy-tooltip-on-hide="true"
                    :get-popup-container="getDrawerMorePopupContainer"
                    :disabled="isShareMode && sharePaused"
                    @update:open="
                      (val) => {
                        if (val) {
                          deletePresetConfirmId = preset.id;
                        } else if (deletePresetConfirmId === preset.id) {
                          deletePresetConfirmId = '';
                        }
                      }
                    "
                    @confirm="handleDeleteWorkflowPreset(preset.id)"
                  >
                    <AButton
                      size="small"
                      type="text"
                      danger
                      :disabled="isShareMode && sharePaused"
                      :loading="workflowPresetsDeletingId === preset.id"
                      :aria-label="t('common.delete')"
                    >
                      <template #icon><PhTrash :size="12" /></template>
                    </AButton>
                  </APopconfirm>
                </div>
              </div>

              <div class="co-comfy-drawer-more-divider" role="separator" />
              <div class="co-comfy-drawer-more-actions" role="group">
                <button
                  type="button"
                  class="co-comfy-drawer-more-item"
                  data-testid="comfy-export-config-btn"
                  @click="
                    presetsPopoverOpen = false;
                    handleExportCurrentWorkflowConfig();
                  "
                >
                  <PhExport :size="14" aria-hidden="true" />
                  <span>{{ t("outputProvenance.exportConfigShort") }}</span>
                </button>
                <button
                  type="button"
                  class="co-comfy-drawer-more-item"
                  data-testid="comfy-import-config-btn"
                  :disabled="
                    isSubmittingAnyRun ||
                    hasUploadingField ||
                    (isShareMode && sharePaused)
                  "
                  @click="
                    presetsPopoverOpen = false;
                    handleTriggerConfigImport();
                  "
                >
                  <PhUploadSimple :size="14" aria-hidden="true" />
                  <span>{{ t("outputProvenance.importConfigShort") }}</span>
                </button>
              </div>

              <template v-if="selectedWorkflow.fields.length">
                <div class="co-comfy-drawer-more-divider" role="separator" />
                <div class="co-comfy-drawer-more-actions" role="group">
                  <button
                    type="button"
                    class="co-comfy-drawer-more-item is-danger co-comfy-reset-btn"
                    data-testid="comfy-reset-defaults-btn"
                    :disabled="isSubmittingAnyRun || hasUploadingField"
                    @click="
                      presetsPopoverOpen = false;
                      resetFields();
                    "
                  >
                    <PhArrowsClockwise :size="14" aria-hidden="true" />
                    <span>{{ t("comfy.resetDefaults") }}</span>
                  </button>
                </div>
              </template>
            </div>
          </template>
          <AButton
            type="text"
            size="small"
            class="co-comfy-drawer-more-trigger"
            :class="{ 'is-open': presetsPopoverOpen }"
            data-testid="comfy-drawer-more-btn"
            :aria-label="t('common.moreActions')"
            aria-haspopup="dialog"
            :aria-expanded="presetsPopoverOpen"
            :title="
              currentWorkflowPresets.length > 0
                ? `${t('common.moreActions')} · ${t('outputProvenance.presetsBtnCount', { count: currentWorkflowPresets.length })}`
                : t('common.moreActions')
            "
          >
            <PhDotsThree :size="18" weight="bold" aria-hidden="true" />
            <span
              v-if="currentWorkflowPresets.length > 0"
              class="co-comfy-drawer-more-dot"
              data-testid="comfy-drawer-more-dot"
              aria-hidden="true"
            />
          </AButton>
        </APopover>
      </template>

      <div
        v-if="selectedWorkflow"
        class="co-comfy-param-drawer-body"
        role="region"
        :aria-label="t('comfy.paramDrawerAria')"
      >
        <!-- Clean Beginner Guide Strip -->
        <div v-if="isDigitalHumanWorkflow" class="co-comfy-beginner-guide">
          <div class="co-comfy-beginner-guide-io">
            <div class="co-comfy-beginner-guide-io-row">
              {{ t("comfy.ioInputDigitalHuman") }}
            </div>
            <div class="co-comfy-beginner-guide-io-row">
              {{ t("comfy.ioOutputDigitalHuman") }}
            </div>
          </div>
          <span class="co-comfy-beginner-guide-hint">
            {{ t("comfy.beginnerPresetHint") }}
          </span>
        </div>
        <div
          v-else-if="isFashionTryOnWorkflow"
          class="co-comfy-beginner-guide"
        >
          <div class="co-comfy-beginner-guide-io">
            <div class="co-comfy-beginner-guide-io-row">
              {{ t("comfy.ioInputFashionTryOn") }}
            </div>
            <div class="co-comfy-beginner-guide-io-row">
              {{ t("comfy.ioOutputFashionTryOn") }}
            </div>
          </div>
          <span class="co-comfy-beginner-guide-hint">
            {{ t("comfy.beginnerFashionPresetHint") }}
          </span>
        </div>
        <div
          v-else-if="isAnimeDramaWorkflow"
          class="co-anime-launch-strip"
          data-testid="comfy-anime-workbench-strip"
        >
          <div class="co-anime-launch-strip-head">
            <div class="co-anime-launch-strip-title">
              <PhFilmSlate :size="18" weight="duotone" />
              <strong>2D 动漫 / 漫剧导演工坊</strong>
            </div>
            <div class="co-anime-launch-strip-btns">
              <AButton
                type="primary"
                size="small"
                data-testid="anime-open-storyboard-btn"
                @click="animeStoryboardOpen = true"
              >
                <template #icon><PhFilmSlate :size="14" /></template>
                {{ t("anime.openStoryboardBtn") }}
              </AButton>
              <AButton
                size="small"
                data-testid="anime-open-cast-btn"
                @click="openAnimeCastStudio()"
              >
                <template #icon><PhUserFocus :size="14" /></template>
                {{ t("anime.openCastStudioBtn") }}
              </AButton>
            </div>
          </div>
          <p class="co-anime-launch-strip-desc">
            {{ t("anime.workbenchBannerDesc") }}
          </p>
          <div class="co-comfy-beginner-guide-io">
            <div class="co-comfy-beginner-guide-io-row">
              {{ t("comfy.ioInputAnimeDrama") }}
            </div>
            <div class="co-comfy-beginner-guide-io-row">
              {{ t("comfy.ioOutputAnimeDrama") }}
            </div>
          </div>
          <span class="co-comfy-beginner-guide-hint">
            {{ t("comfy.beginnerAnimePresetHint") }}
          </span>
        </div>
        <p
          v-else-if="selectedWorkflow.description"
          class="co-comfy-drawer-desc"
        >
          {{ tb(selectedWorkflow.description) }}
        </p>

        <!-- Dual-Option Video Engine Switcher (Built-in Digital Human) -->
        <div
          v-if="
            activeDigitalHumanGroup &&
            activeDigitalHumanGroup.workflows.length >= 2
          "
          class="co-comfy-engine-switcher"
          data-testid="comfy-digital-human-engine-switcher"
        >
          <div class="co-comfy-engine-switcher-head">
            <span
              id="co-comfy-engine-switcher-label"
              class="co-comfy-engine-switcher-label"
            >
              {{ t("comfy.videoEngineLabel") }}
            </span>
            <span
              v-if="digitalHumanGpuContext.shortLabel"
              id="co-comfy-engine-switcher-hint"
              class="co-comfy-engine-gpu-hint"
            >
              {{
                t("comfy.videoEngineGpuAutoHint", {
                  gpu: digitalHumanGpuContext.shortLabel,
                })
              }}
            </span>
          </div>
          <div
            class="co-comfy-engine-options"
            role="radiogroup"
            aria-labelledby="co-comfy-engine-switcher-label"
            :aria-describedby="
              digitalHumanGpuContext.shortLabel
                ? 'co-comfy-engine-switcher-hint'
                : undefined
            "
            :aria-disabled="isSubmittingAnyRun || hasUploadingField || undefined"
          >
            <button
              v-for="(engineWf, engineIdx) in activeDigitalHumanGroup.workflows"
              :key="engineWf.id"
              type="button"
              role="radio"
              class="co-comfy-engine-option"
              :class="{
                'is-selected': engineWf.id === selectedWorkflowId,
                'is-recommended':
                  isDigitalHumanEngineRecommendedBadgeShown(engineWf),
                'is-vram-short': isDigitalHumanEngineVramShort(engineWf),
              }"
              :tabindex="
                engineWf.id === selectedWorkflowId ||
                (!activeDigitalHumanGroup.workflows.some(
                  (w) => w.id === selectedWorkflowId,
                ) &&
                  engineIdx === 0)
                  ? 0
                  : -1
              "
              :aria-checked="engineWf.id === selectedWorkflowId"
              :data-engine-id="engineWf.id"
              :data-testid="'comfy-engine-option-' + engineWf.id"
              :disabled="isSubmittingAnyRun || hasUploadingField"
              @click="switchDigitalHumanEngine(engineWf.id)"
              @keydown="onDigitalHumanEngineKeydown($event, engineIdx)"
            >
              <span class="co-comfy-engine-option-head">
                <span class="co-comfy-engine-option-title-group">
                  <strong class="co-comfy-engine-option-title">
                    <ColabOneBrandIcon
                      v-if="resolveColabOneEngineBrand(engineWf.pipeline?.video_backend || engineWf.id)"
                      :name="resolveColabOneEngineBrand(engineWf.pipeline?.video_backend || engineWf.id)!"
                      :size="15"
                    />
                    <span>{{ formatDigitalHumanEngineTitle(engineWf) }}</span>
                  </strong>
                  <span
                    v-if="isDigitalHumanEngineRecommendedBadgeShown(engineWf)"
                    class="co-comfy-engine-badge is-recommended"
                  >
                    {{ t("comfy.videoEngineRecommendedTag") }}
                  </span>
                  <span
                    v-if="gpuReady && comfy?.active_pack === engineWf.id"
                    class="co-comfy-engine-badge is-ready"
                  >
                    {{ t("comfy.videoEngineReadyTag") }}
                  </span>
                </span>
                <PhCheckCircle
                  v-if="engineWf.id === selectedWorkflowId"
                  :size="17"
                  weight="fill"
                  class="co-comfy-engine-check-icon"
                  aria-hidden="true"
                />
                <span
                  v-else
                  class="co-comfy-engine-radio-dot"
                  aria-hidden="true"
                />
              </span>
              <span class="co-comfy-engine-option-desc">
                {{ formatDigitalHumanEngineSummary(engineWf) }}
              </span>
              <span class="co-comfy-engine-option-spec">
                <ColabOneTooltip
                  v-for="badge in getDigitalHumanEngineSpecBadges(engineWf)"
                  :key="badge.key"
                  :title="badge.tooltip"
                  :disabled="!badge.tooltip"
                  placement="top"
                >
                  <span
                    class="co-comfy-wf-spec-badge is-compact"
                    :class="[
                      `is-${badge.kind}`,
                      { 'is-vram-short': badge.isVramShort },
                    ]"
                    :data-spec-kind="badge.kind"
                  >
                    <PhGraphicsCard
                      v-if="badge.kind === 'vram'"
                      :size="11"
                      weight="duotone"
                      class="co-comfy-wf-spec-icon"
                      aria-hidden="true"
                    />
                    <PhHardDrives
                      v-else-if="badge.kind === 'disk'"
                      :size="11"
                      weight="duotone"
                      class="co-comfy-wf-spec-icon"
                      aria-hidden="true"
                    />
                    <ColabOneBrandIcon
                      v-else-if="badge.kind === 'engine' && resolveColabOneEngineBrand(badge.value)"
                      :name="resolveColabOneEngineBrand(badge.value)!"
                      :size="11"
                      class="co-comfy-wf-spec-icon"
                    />
                    <span class="co-comfy-wf-spec-copy"
                      ><span
                        v-if="badge.label"
                        class="co-comfy-wf-spec-label"
                        >{{ badge.label }}</span
                      ><template v-if="badge.label">{{ " " }}</template
                      ><span class="co-comfy-wf-spec-value">{{
                        badge.value
                      }}</span></span
                    >
                  </span>
                </ColabOneTooltip>
                <span
                  v-if="isDigitalHumanEngineVramShort(engineWf)"
                  class="co-sr-only"
                >
                  ({{ t("comfy.videoEngineVramShortSr") }})
                </span>
              </span>
            </button>
          </div>
        </div>

        <!-- Multi-Engine Fashion Try-On Switcher (Colab Open-Source SOTA + Official APIs) -->
        <div
          v-if="isFashionTryOnWorkflow"
          class="co-fashion-engine-switcher"
          data-testid="comfy-fashion-engine-switcher"
        >
          <div class="co-fashion-engine-head">
            <span class="co-fashion-engine-label">
              {{ t("comfy.fashionRunEngineLabel") }}
            </span>
            <button
              v-if="shareAllowExternalApi"
              type="button"
              class="co-fashion-api-config-btn"
              data-testid="fashion-drawer-open-api-config"
              @click="openAIProviderModal()"
            >
              <PhKey :size="12" aria-hidden="true" />
              <span>{{ t("comfy.aiProviderConfigBtn") }}</span>
            </button>
          </div>
          <div class="co-fashion-engine-pills" role="radiogroup">
            <button
              type="button"
              role="radio"
              class="co-fashion-engine-pill"
              :class="{ 'is-selected': fashionRunEngine === 'colab_minimax' }"
              :aria-checked="fashionRunEngine === 'colab_minimax'"
              data-testid="fashion-run-engine-colab"
              :disabled="
                isSubmittingAnyRun ||
                hasUploadingField ||
                (isShareMode && (!shareAllowGpuUse || shareCuExhausted))
              "
              @click="selectFashionRunEngine('colab_minimax')"
            >
              <span class="co-fashion-engine-pill-title">
                <ColabOneBrandIcon name="minimax" :size="14" />
                <span>{{ t("comfy.fashionRunEngineColab") }}</span>
              </span>
              <span class="co-fashion-engine-pill-sub">{{
                t("comfy.fashionRunEngineColabSub")
              }}</span>
            </button>
            <button
              type="button"
              role="radio"
              class="co-fashion-engine-pill"
              :class="{ 'is-selected': fashionRunEngine === 'colab_flux2' }"
              :aria-checked="fashionRunEngine === 'colab_flux2'"
              data-testid="fashion-run-engine-flux2"
              :disabled="
                isSubmittingAnyRun ||
                hasUploadingField ||
                (isShareMode && (!shareAllowGpuUse || shareCuExhausted))
              "
              @click="selectFashionRunEngine('colab_flux2')"
            >
              <span class="co-fashion-engine-pill-title">
                <ColabOneBrandIcon name="flux" :size="14" />
                <span>{{ t("comfy.fashionRunEngineFlux2") }}</span>
              </span>
              <span class="co-fashion-engine-pill-sub">{{
                t("comfy.fashionRunEngineFlux2Sub")
              }}</span>
            </button>
            <button
              type="button"
              role="radio"
              class="co-fashion-engine-pill"
              :class="{ 'is-selected': fashionRunEngine === 'colab_qwen_edit' }"
              :aria-checked="fashionRunEngine === 'colab_qwen_edit'"
              data-testid="fashion-run-engine-qwen-edit"
              :disabled="
                isSubmittingAnyRun ||
                hasUploadingField ||
                (isShareMode && (!shareAllowGpuUse || shareCuExhausted))
              "
              @click="selectFashionRunEngine('colab_qwen_edit')"
            >
              <span class="co-fashion-engine-pill-title">
                <ColabOneBrandIcon name="qwen" :size="14" />
                <span>{{ t("comfy.fashionRunEngineQwenEdit") }}</span>
              </span>
              <span class="co-fashion-engine-pill-sub">{{
                t("comfy.fashionRunEngineQwenEditSub")
              }}</span>
            </button>
            <button
              v-if="!isShareMode || shareAllowExternalApi"
              type="button"
              role="radio"
              class="co-fashion-engine-pill"
              :class="{ 'is-selected': fashionRunEngine === 'api_volcengine' }"
              :aria-checked="fashionRunEngine === 'api_volcengine'"
              data-testid="fashion-run-engine-volcengine"
              :disabled="isSubmittingAnyRun || hasUploadingField"
              @click="selectFashionRunEngine('api_volcengine')"
            >
              <span class="co-fashion-engine-pill-title">
                <ColabOneBrandIcon name="volcengine" :size="14" />
                <span>{{ t("comfy.fashionRunEngineVolc") }}</span>
              </span>
              <span class="co-fashion-engine-pill-sub">{{
                t("comfy.fashionRunEngineApiZeroGpuSub")
              }}</span>
            </button>
            <button
              v-if="!isShareMode || shareAllowExternalApi"
              type="button"
              role="radio"
              class="co-fashion-engine-pill"
              :class="{ 'is-selected': fashionRunEngine === 'api_openai' }"
              :aria-checked="fashionRunEngine === 'api_openai'"
              data-testid="fashion-run-engine-openai"
              :disabled="isSubmittingAnyRun || hasUploadingField"
              @click="selectFashionRunEngine('api_openai')"
            >
              <span class="co-fashion-engine-pill-title">
                <ColabOneBrandIcon name="openai" :size="14" />
                <span>{{ t("comfy.fashionRunEngineOpenAI") }}</span>
              </span>
              <span class="co-fashion-engine-pill-sub">{{
                t("comfy.fashionRunEngineApiZeroGpuSub")
              }}</span>
            </button>
          </div>

          <!-- Dedicated SOTA Hand Refiner Selector (for Colab GPU Engines) -->
          <div
            v-if="showFashionHandRefinerStrip"
            class="co-fashion-hand-refiner-strip"
            data-testid="comfy-fashion-hand-refiner-strip"
          >
            <div class="co-fashion-engine-head">
              <span class="co-fashion-hand-refiner-label">
                {{ t("comfy.fashionHandRefinerLabel") }}
              </span>
              <button
                v-if="fashionHandRefinerMissingApiKey"
                type="button"
                class="co-fashion-hand-refiner-warn-btn"
                data-testid="fashion-hand-refiner-config-key"
                @click="openAIProviderModal(fashionHandRefinerMissingApiKey)"
              >
                <PhWarningCircle :size="12" aria-hidden="true" />
                <span>{{ t("comfy.fashionHandRefinerNeedKeyBtn") }}</span>
              </button>
            </div>
            <div class="co-fashion-hand-refiner-pills" role="radiogroup">
              <button
                type="button"
                role="radio"
                class="co-fashion-engine-pill is-compact"
                :class="{ 'is-selected': fashionHandRefinerEngine === 'colab_qwen_edit' }"
                :aria-checked="fashionHandRefinerEngine === 'colab_qwen_edit'"
                data-testid="fashion-hand-refiner-qwen-edit"
                :disabled="isSubmittingAnyRun || hasUploadingField"
                @click="selectFashionHandRefinerEngine('colab_qwen_edit')"
              >
                <span class="co-fashion-engine-pill-title">
                  <ColabOneBrandIcon name="qwen" :size="13" />
                  <span>{{ t("comfy.fashionHandRefinerQwenEdit") }}</span>
                </span>
                <span class="co-fashion-engine-pill-sub">{{
                  t("comfy.fashionHandRefinerQwenEditSub")
                }}</span>
              </button>
              <button
                type="button"
                role="radio"
                class="co-fashion-engine-pill is-compact"
                :class="{ 'is-selected': fashionHandRefinerEngine === 'colab_flux2' }"
                :aria-checked="fashionHandRefinerEngine === 'colab_flux2'"
                data-testid="fashion-hand-refiner-flux2"
                :disabled="isSubmittingAnyRun || hasUploadingField"
                @click="selectFashionHandRefinerEngine('colab_flux2')"
              >
                <span class="co-fashion-engine-pill-title">
                  <ColabOneBrandIcon name="flux" :size="13" />
                  <span>{{ t("comfy.fashionHandRefinerFlux2") }}</span>
                </span>
                <span class="co-fashion-engine-pill-sub">{{
                  t("comfy.fashionHandRefinerFlux2Sub")
                }}</span>
              </button>
              <button
                type="button"
                role="radio"
                class="co-fashion-engine-pill is-compact"
                :class="{ 'is-selected': fashionHandRefinerEngine === 'colab_minimax' }"
                :aria-checked="fashionHandRefinerEngine === 'colab_minimax'"
                data-testid="fashion-hand-refiner-minimax"
                :disabled="isSubmittingAnyRun || hasUploadingField"
                @click="selectFashionHandRefinerEngine('colab_minimax')"
              >
                <span class="co-fashion-engine-pill-title">
                  <ColabOneBrandIcon name="minimax" :size="13" />
                  <span>{{ t("comfy.fashionHandRefinerMinimax") }}</span>
                </span>
                <span class="co-fashion-engine-pill-sub">{{
                  t("comfy.fashionHandRefinerMinimaxSub")
                }}</span>
              </button>
              <button
                v-if="!isShareMode"
                type="button"
                role="radio"
                class="co-fashion-engine-pill is-compact"
                :class="{ 'is-selected': fashionHandRefinerEngine === 'api_openai' }"
                :aria-checked="fashionHandRefinerEngine === 'api_openai'"
                data-testid="fashion-hand-refiner-openai"
                :disabled="isSubmittingAnyRun || hasUploadingField"
                @click="selectFashionHandRefinerEngine('api_openai')"
              >
                <span class="co-fashion-engine-pill-title">
                  <ColabOneBrandIcon name="openai" :size="13" />
                  <span>{{ t("comfy.fashionHandRefinerOpenAI") }}</span>
                </span>
                <span class="co-fashion-engine-pill-sub">{{
                  t("comfy.fashionHandRefinerLocalKeySub")
                }}</span>
              </button>
              <button
                v-if="!isShareMode"
                type="button"
                role="radio"
                class="co-fashion-engine-pill is-compact"
                :class="{ 'is-selected': fashionHandRefinerEngine === 'api_volcengine' }"
                :aria-checked="fashionHandRefinerEngine === 'api_volcengine'"
                data-testid="fashion-hand-refiner-volcengine"
                :disabled="isSubmittingAnyRun || hasUploadingField"
                @click="selectFashionHandRefinerEngine('api_volcengine')"
              >
                <span class="co-fashion-engine-pill-title">
                  <ColabOneBrandIcon name="volcengine" :size="13" />
                  <span>{{ t("comfy.fashionHandRefinerVolc") }}</span>
                </span>
                <span class="co-fashion-engine-pill-sub">{{
                  t("comfy.fashionHandRefinerLocalKeySub")
                }}</span>
              </button>
            </div>
          </div>
        </div>

        <!-- Minimalist Preflight & Pack Readiness Strip -->
        <div
          v-if="workflowPreflightItems.length"
          class="co-comfy-preflight-list"
          role="status"
        >
          <div
            v-for="(pf, idx) in workflowPreflightItems"
            :key="idx"
            class="co-comfy-preflight-strip"
            :class="`is-${pf.tone}`"
          >
            <PhWarningCircle
              v-if="pf.tone === 'warning'"
              :size="15"
              weight="fill"
              class="co-comfy-preflight-icon"
              aria-hidden="true"
            />
            <PhCheckCircle
              v-else-if="pf.tone === 'ready'"
              :size="15"
              weight="fill"
              class="co-comfy-preflight-icon"
              aria-hidden="true"
            />
            <PhCloudArrowDown
              v-else
              :size="15"
              weight="duotone"
              class="co-comfy-preflight-icon"
              aria-hidden="true"
            />
            <span class="co-comfy-preflight-text">{{ pf.text }}</span>
          </div>
        </div>

        <form
          id="co-comfy-param-form"
          class="co-comfy-param-form"
          @submit.prevent="runWorkflow"
        >
          <AAlert
            v-if="!visibleFields.length"
            type="info"
            show-icon
            :message="t('comfy.noEditableFields')"
          />

          <template v-else>
            <!-- Primary Essential Inputs -->
            <div class="co-comfy-primary-fields">
              <template v-if="isFashionTryOnWorkflow">
                <ColabOneFashionPhotoGroup
                  group="model"
                  :items="fashionModelPhotoItems"
                  :max-count="COLABONE_FASHION_MAX_REFS_PER_GROUP"
                  :disabled="isSubmittingAnyRun || applyingModelViews"
                  :active="paramDrawerOpen"
                  :dropzone-id="fashionModelDropzoneId"
                  @add-files="(files) => handleFashionAddFiles('model', files)"
                  @remove="(key) => handleFashionRemovePhoto('model', key)"
                  @promote="(key) => handleFashionPromotePhoto('model', key)"
                  @change-role="
                    (key, role) => handleFashionChangeRole('model', key, role)
                  "
                  :allow-model-studio="
                    !isShareMode ||
                    (!sharePaused && (shareAllowGpuUse || shareAllowExternalApi))
                  "
                  @open-model-studio="openFashionModelStudio"
                />
                <ColabOneFashionPhotoGroup
                  group="garment"
                  :items="fashionGarmentPhotoItems"
                  :max-count="COLABONE_FASHION_MAX_REFS_PER_GROUP"
                  :disabled="isSubmittingAnyRun || applyingModelViews"
                  :active="paramDrawerOpen"
                  :dropzone-id="fashionGarmentDropzoneId"
                  @add-files="(files) => handleFashionAddFiles('garment', files)"
                  @remove="(key) => handleFashionRemovePhoto('garment', key)"
                  @promote="(key) => handleFashionPromotePhoto('garment', key)"
                  @change-role="
                    (key, role) => handleFashionChangeRole('garment', key, role)
                  "
                />
                <ColabOneFashionPoseStudio
                  :shots="fashionPoseShots"
                  :pose-ref-items="fashionPoseRefItems"
                  :pose-3d-items="fashionPose3dItems"
                  :aspect-preset="String(fieldValues['pipeline.aspect_preset'] || '3x4_2k')"
                  :default-body-type="preferredPose3dBodyType"
                  :recommended-body-type="explicitRecommendedPose3dBodyType"
                  :model-audience="fashionModelAudience"
                  :pose-3d-saving="pose3dSaving"
                  :pose-3d-batch-converting="pose3dBatchConverting"
                  :pose-3d-saved-seq="pose3dSavedSeq"
                  :disabled="isSubmittingAnyRun || applyingModelViews || pose3dBatchConverting"
                  :active="paramDrawerOpen"
                  :reset-seq="fashionPoseResetSeq"
                  :ai-prompt-ready="aiPromptReady"
                  :allow-ai-prompts="!isShareMode || shareAllowExternalApi"
                  studio-id="co-fashion-pose-studio"
                  @update:shots="handleFashionUpdatePoseShots"
                  @add-ref-files="handleFashionAddPoseRefFiles"
                  @save-pose3d="handleFashionSavePose3d"
                  @batch-convert-pose3d="handleFashionBatchConvertPose3d"
                  @open-ai-provider="() => openAIProviderModal('openai')"
                />
              </template>
              <ColabOneAudioExtractStudio
                v-if="isAudioExtractWorkflow"
                ref="audioExtractStudioRef"
                :field-values="fieldValues"
                :outputs="outputs"
                :get-output-preview-src="getOutputPreviewSrc"
                :load-output-preview="(item) => loadOutputPreview(item, { allowParamDrawer: true })"
                :is-output-preview-loading="(id) => Boolean(fetchingOutputs[id])"
                :runtime-id="props.state.runtime.id"
                :gpu-ready="gpuReady"
                :running="isSubmittingAnyRun"
                :reset-seq="audioExtractResetSeq"
                :share-mode="isShareMode"
                :can-apply-anime-cast="
                  !isShareMode || workflows.some((w) => w.id === 'anime-drama-2d')
                "
                @update-field="handleAudioExtractUpdateField"
                @uploading-change="(v) => (audioExtractUploading = v)"
                @open-audio-library="openAudioLibraryModal"
                @notify="(msg, kind) => emit('notify', msg, kind)"
              />
              <ComfyWorkflowField
                v-for="field in standardPrimaryFields"
                :key="field.key"
                :field="field"
                :value="fieldValues[field.key]"
                :input-id="fieldInputId(field)"
                :node-meta="formatFieldNodeMeta(field)"
                :disabled="isSubmittingAnyRun || applyingModelViews"
                :force-required="isFieldForceRequired(field)"
                :required-hint="fieldRequiredHint(field)"
                :uploading="!!uploadingFields[field.key]"
                :uploaded-name="uploadedNames[field.key]"
                :has-pending-upload="!!pendingUploads[field.key]"
                :has-uploaded-remote="!!uploadedInputIds[field.key]"
                :has-draft-media="!!draftMediaMeta[field.key]"
                :local-preview="localPreviews[field.key]"
                :show-tts-strip="shouldRenderTtsStripAfter(field)"
                :selected-tts-engine="selectedTtsEngine"
                :show-voice-preview="shouldRenderVoicePreviewAfter(field)"
                :voice-preview-text="voicePreviewText"
                :voice-preview-default-text="voicePreviewDefaultText"
                :voice-preview-busy="voicePreviewBusy"
                :voice-preview-status="displayedVoicePreviewStatus"
                :voice-preview-error="voicePreviewError"
                :voice-preview-audio-url="voicePreviewAudioUrl"
                :voice-preview-play-token="voicePreviewPlayToken"
                :voice-preview-meta="voicePreviewMeta"
                :voice-preview-remote-ready="voicePreviewRemoteReady"
                :voice-preview-can-offline-play="voicePreviewCanOfflinePlay"
                :voice-preview-disabled="hasUploadingField || !selectedTtsEngine"
                :ready-voice-preset-ids="readyVoicePresetIds"
                :voice-preview-prefetch-active="voicePreviewPrefetchActive"
                :voice-preview-prefetch-done="voicePreviewPrefetchDone"
                :voice-preview-prefetch-total="voicePreviewPrefetchTotal"
                :share-mode="isShareMode"
                @update:value="(val) => onFieldValueUpdate(field, val)"
                @field-blur="onFieldBlur"
                @media-select="handleMediaFile"
                @media-clear="clearMediaField"
                @audio-library-pick="openAudioLibraryPickerForField"
                @update:voice-preview-text="onVoicePreviewTextUpdate"
                @voice-preview-reset="onVoicePreviewReset"
                @voice-preview-play="triggerVoicePreview"
                @voice-preview-prefetch-cancel="cancelVoicePreviewPrefetch"
              />
            </div>

            <!-- Collapsible Advanced Settings Panel (collapsed by default) -->
            <div
              v-if="standardAdvancedFields.length || hasWorkflowSpecs"
              class="co-comfy-advanced-panel"
              :class="{ 'is-open': advancedExpanded }"
            >
              <button
                type="button"
                class="co-comfy-advanced-toggle"
                :aria-expanded="advancedExpanded"
                :aria-controls="
                  advancedExpanded ? 'co-comfy-advanced-body' : undefined
                "
                @click="advancedExpanded = !advancedExpanded"
              >
                <span class="co-comfy-advanced-toggle-main">
                  <PhSlidersHorizontal
                    :size="15"
                    class="co-comfy-advanced-toggle-icon"
                    aria-hidden="true"
                  />
                  <strong class="co-comfy-advanced-toggle-title">
                    {{ t("comfy.advancedToggleTitle") }}
                  </strong>
                  <span
                    class="co-comfy-advanced-summary-chip"
                    :title="advancedPresetSummary"
                  >
                    {{ advancedPresetSummary }}
                  </span>
                </span>
                <PhCaretDown
                  v-if="advancedExpanded"
                  :size="15"
                  class="co-comfy-advanced-caret"
                  aria-hidden="true"
                />
                <PhCaretRight
                  v-else
                  :size="15"
                  class="co-comfy-advanced-caret"
                  aria-hidden="true"
                />
              </button>

              <div
                v-if="advancedExpanded"
                id="co-comfy-advanced-body"
                class="co-comfy-advanced-body"
              >
                <div
                  v-if="standardAdvancedFields.length"
                  class="co-comfy-advanced-grid"
                >
                  <ComfyWorkflowField
                    v-for="field in standardAdvancedFields"
                    :key="field.key"
                    :field="field"
                    :value="fieldValues[field.key]"
                    :input-id="fieldInputId(field)"
                    :node-meta="formatFieldNodeMeta(field)"
                    :wide="isWideAdvancedField(field)"
                    :compact="true"
                    :disabled="isSubmittingAnyRun || applyingModelViews"
                    :force-required="isFieldForceRequired(field)"
                    :required-hint="fieldRequiredHint(field)"
                    :uploading="!!uploadingFields[field.key]"
                    :uploaded-name="uploadedNames[field.key]"
                    :has-pending-upload="!!pendingUploads[field.key]"
                    :has-uploaded-remote="!!uploadedInputIds[field.key]"
                    :has-draft-media="!!draftMediaMeta[field.key]"
                    :local-preview="localPreviews[field.key]"
                    :show-tts-strip="shouldRenderTtsStripAfter(field)"
                    :selected-tts-engine="selectedTtsEngine"
                    :show-voice-preview="shouldRenderVoicePreviewAfter(field)"
                    :voice-preview-text="voicePreviewText"
                    :voice-preview-default-text="voicePreviewDefaultText"
                    :voice-preview-busy="voicePreviewBusy"
                    :voice-preview-status="displayedVoicePreviewStatus"
                    :voice-preview-error="voicePreviewError"
                    :voice-preview-audio-url="voicePreviewAudioUrl"
                    :voice-preview-play-token="voicePreviewPlayToken"
                    :voice-preview-meta="voicePreviewMeta"
                    :voice-preview-remote-ready="voicePreviewRemoteReady"
                    :voice-preview-can-offline-play="voicePreviewCanOfflinePlay"
                    :voice-preview-disabled="
                      hasUploadingField || !selectedTtsEngine
                    "
                    :ready-voice-preset-ids="readyVoicePresetIds"
                    :voice-preview-prefetch-active="voicePreviewPrefetchActive"
                    :voice-preview-prefetch-done="voicePreviewPrefetchDone"
                    :voice-preview-prefetch-total="voicePreviewPrefetchTotal"
                    :share-mode="isShareMode"
                    @update:value="(val) => onFieldValueUpdate(field, val)"
                    @field-blur="onFieldBlur"
                    @media-select="handleMediaFile"
                    @media-clear="clearMediaField"
                    @audio-library-pick="openAudioLibraryPickerForField"
                    @update:voice-preview-text="onVoicePreviewTextUpdate"
                    @voice-preview-reset="onVoicePreviewReset"
                    @voice-preview-play="triggerVoicePreview"
                    @voice-preview-prefetch-cancel="cancelVoicePreviewPrefetch"
                  />
                </div>

                <!-- Compact Hardware & Dependency Specs Footer -->
                <div v-if="hasWorkflowSpecs" class="co-comfy-specs-box">
                  <div class="co-comfy-specs-title">
                    {{ t("comfy.specsDetailTitle") }}
                  </div>
                  <div class="co-comfy-specs-pills">
                    <ATag
                      v-if="selectedWorkflow.min_vram_mib > 0"
                      class="co-comfy-meta-tag"
                    >
                      {{
                        t("comfy.recommendedVram", {
                          vram: `${Math.max(1, Math.round(selectedWorkflow.min_vram_mib / 1024))} GB+`,
                        })
                      }}
                    </ATag>
                    <ATag
                      v-if="selectedWorkflow.recommended_gpu"
                      class="co-comfy-meta-tag"
                    >
                      {{
                        t("comfy.recommendedGpu", {
                          gpu: tb(selectedWorkflow.recommended_gpu),
                        })
                      }}
                    </ATag>
                    <ATag
                      v-if="selectedWorkflow.models?.length"
                      class="co-comfy-meta-tag"
                    >
                      {{
                        t("comfy.modelDepsTag", {
                          count: selectedWorkflow.models.length,
                          size: formatComfyByteSize(
                            workflowModelsTotalBytes(selectedWorkflow),
                          ),
                        })
                      }}
                    </ATag>
                    <ATag
                      v-else-if="(selectedWorkflow.min_disk_mib || 0) > 0"
                      class="co-comfy-meta-tag"
                    >
                      {{
                        t("comfy.recommendedDisk", {
                          disk: t("common.approxSize", {
                            size: `${Math.max(1, Math.round((selectedWorkflow.min_disk_mib || 0) / 1024))} GB`,
                          }),
                        })
                      }}
                    </ATag>
                    <ATag
                      v-if="selectedWorkflow.custom_nodes?.length"
                      class="co-comfy-meta-tag"
                    >
                      {{
                        t("comfy.packNodesTag", {
                          count: selectedWorkflow.custom_nodes.length,
                        })
                      }}
                    </ATag>
                  </div>
                </div>
              </div>
            </div>
          </template>
        </form>
      </div>

      <input
        ref="configImportInputRef"
        type="file"
        accept=".json,application/json"
        style="display: none"
        @change="handleConfigImportFileChange"
      />

      <template #footer>
        <div v-if="selectedWorkflow" class="co-comfy-param-drawer-footer-shell">
          <div
            v-if="!isShareMode && oneShotWorkflowActive && oneShotWorkflow"
            class="co-comfy-drawer-oneshot-banner"
            :class="{ 'is-armed': oneShotWorkflow.auto_release }"
            role="status"
            data-testid="comfy-drawer-oneshot-banner"
          >
            <div class="co-comfy-drawer-oneshot-banner-left">
              <ASpin size="small" />
              <ATag color="blue" class="co-comfy-meta-tag">
                {{ t("comfy.oneShotTag") }}
              </ATag>
              <span class="co-comfy-drawer-oneshot-banner-text">
                {{ tb(oneShotWorkflow.message) }}
              </span>
            </div>
            <div class="co-comfy-drawer-oneshot-banner-right">
              <ColabOneTooltip :title="t('comfy.oneShotAutoReleaseToggleTooltip')">
                <div class="co-comfy-oneshot-release-toggle">
                  <span>{{ t("comfy.oneShotAutoReleaseShort") }}</span>
                  <ASwitch
                    size="small"
                    :checked="Boolean(oneShotWorkflow.auto_release)"
                    :loading="oneShotBusy"
                    data-testid="comfy-drawer-oneshot-auto-release-switch"
                    @change="onOneShotAutoReleaseToggle"
                  />
                </div>
              </ColabOneTooltip>
              <AButton
                size="small"
                :disabled="oneShotBusy"
                data-testid="comfy-drawer-oneshot-cancel-btn"
                @click="cancelOneShotWorkflow(false)"
              >
                {{ t("comfy.oneShotCancelBtn") }}
              </AButton>
            </div>
          </div>
          <Transition name="co-draft-status-fade">
            <div v-if="draftStatusLabel" class="co-comfy-draft-status-bar">
              <span
                class="co-comfy-draft-status"
                :class="`is-${draftStatus}`"
                role="status"
                aria-live="polite"
              >
                {{ draftStatusLabel }}
              </span>
            </div>
          </Transition>
          <div class="co-comfy-param-drawer-footer">
            <div class="co-comfy-param-drawer-footer-left">
              <AButton
                class="co-comfy-drawer-close-btn"
                data-testid="comfy-param-drawer-close-btn"
                @click="closeParamDrawer"
              >
                {{ t("common.close") }}
              </AButton>
              <APopover
                v-if="!isShareMode || shareCanAutoRelease"
                v-model:open="mobileAutoReleasePopoverOpen"
                trigger="click"
                placement="topLeft"
                overlay-class-name="co-comfy-mobile-autorelease-popover"
              >
                <template #content>
                  <div
                    class="co-comfy-mobile-ar-sheet"
                    data-testid="comfy-drawer-auto-release-mobile-sheet"
                  >
                    <div class="co-comfy-mobile-ar-head">
                      <div class="co-comfy-mobile-ar-title">
                        <PhPower
                          :size="15"
                          weight="duotone"
                          class="co-comfy-autorelease-icon"
                          :class="{ 'is-armed': workflowAutoReleaseEnabled }"
                          aria-hidden="true"
                        />
                        <span>{{ t("comfy.autoReleaseSwitchShort") }}</span>
                      </div>
                      <ASwitch
                        size="small"
                        :checked="workflowAutoReleaseEnabled"
                        :loading="workflowAutoReleaseBusy"
                        :disabled="!gpuReady || workflowAutoReleaseLocked"
                        data-testid="comfy-drawer-auto-release-mobile-switch"
                        @change="onWorkflowAutoReleaseToggle"
                      />
                    </div>
                    <p class="co-comfy-mobile-ar-desc">
                      {{ autoReleaseSwitchTooltip }}
                    </p>
                  </div>
                </template>
                <AButton
                  class="co-comfy-drawer-autorelease-mobile-btn"
                  :class="{
                    'is-armed': workflowAutoReleaseEnabled,
                    'is-disabled': !gpuReady || workflowAutoReleaseLocked,
                  }"
                  :aria-label="t('comfy.autoReleaseSwitchShort')"
                  :aria-expanded="mobileAutoReleasePopoverOpen"
                  :aria-pressed="workflowAutoReleaseEnabled"
                  data-testid="comfy-drawer-auto-release-mobile-trigger"
                >
                  <PhPower
                    :size="16"
                    :weight="workflowAutoReleaseEnabled ? 'bold' : 'duotone'"
                    class="co-comfy-autorelease-icon"
                    aria-hidden="true"
                  />
                  <span
                    v-if="workflowAutoReleaseEnabled"
                    class="co-comfy-mobile-ar-dot"
                    aria-hidden="true"
                  />
                </AButton>
              </APopover>
              <APopover
                v-if="
                  workflowQueueSupported &&
                  (Boolean(comfyRunTask) || queuedWorkflowTasks.length > 0)
                "
                v-model:open="drawerQueuePopoverOpen"
                trigger="click"
                placement="topLeft"
                :destroy-tooltip-on-hide="true"
              >
                <template #title>
                  <span>{{ t("comfy.queueTitle") }}</span>
                </template>
                <template #content>
                  <ColabOneWorkflowQueuePanel
                    :running-task="comfyRunTask"
                    :queued-tasks="queuedWorkflowTasks"
                    :workflows="workflows"
                    :limit="workflowQueueLimit"
                    :global-pending-count="workflowQueuePendingCount"
                    :is-share-mode="isShareMode"
                    :has-other-running-workflow="
                      workflowQueueView.hasOtherRunningWorkflow
                    "
                    :cancelling-task-id="cancellingTaskId"
                    :clearing-queue="clearingQueue"
                    :running-elapsed-text="comfyTaskElapsedText"
                    :running-percent="comfyTaskPercent"
                    @cancel-task="cancelTaskById"
                    @clear-queue="clearWaitingQueue"
                  />
                </template>
                <AButton
                  class="co-comfy-drawer-queue-btn"
                  :class="{
                    'is-empty-queue': queuedWorkflowTasks.length === 0,
                  }"
                  :aria-label="t('comfy.queueTitle')"
                  :aria-expanded="drawerQueuePopoverOpen"
                  data-testid="comfy-drawer-queue-trigger"
                >
                  <template #icon>
                    <PhQueue :size="15" weight="duotone" />
                  </template>
                  <span v-if="queuedWorkflowTasks.length > 0">
                    {{
                      t("comfy.queueBadge", {
                        count: queuedWorkflowTasks.length,
                      })
                    }}
                  </span>
                  <span v-else class="co-comfy-drawer-queue-label">{{
                    t("comfy.queueTitle")
                  }}</span>
                </AButton>
              </APopover>
              <AButton
                v-else-if="comfyTask"
                danger
                class="co-comfy-drawer-cancel-btn"
                :loading="Boolean(cancellingTaskId === comfyTask.id)"
                :disabled="cancellingTaskId !== null || clearingQueue"
                @click="cancelActiveTask"
              >
                {{ t("comfy.cancelTask") }}
              </AButton>
            </div>
            <div class="co-comfy-param-drawer-footer-right">
              <ColabOneTooltip
                v-if="!isShareMode || shareCanAutoRelease"
                :title="autoReleaseSwitchTooltip"
              >
                <div
                  class="co-comfy-drawer-autorelease-pill"
                  :class="{
                    'is-armed': workflowAutoReleaseEnabled,
                    'is-disabled': !gpuReady || workflowAutoReleaseLocked,
                  }"
                  data-testid="comfy-drawer-auto-release"
                >
                  <PhPower
                    :size="14"
                    weight="duotone"
                    class="co-comfy-autorelease-icon"
                    aria-hidden="true"
                  />
                  <span class="co-comfy-drawer-autorelease-text">
                    {{ t("comfy.autoReleaseSwitchShort") }}
                  </span>
                  <ASwitch
                    size="small"
                    :checked="workflowAutoReleaseEnabled"
                    :loading="workflowAutoReleaseBusy"
                    :disabled="!gpuReady || workflowAutoReleaseLocked"
                    data-testid="comfy-drawer-auto-release-switch"
                    @change="onWorkflowAutoReleaseToggle"
                  />
                </div>
              </ColabOneTooltip>
              <div class="co-comfy-drawer-run-wrap">
                <ColabOneTooltip :title="runButtonDisabledTooltip">
                  <AButton
                    type="primary"
                    class="co-comfy-drawer-run-btn"
                    :loading="submittingRun || comfyStarting"
                    :disabled="!canSubmitWorkflowRun"
                    data-testid="comfy-drawer-run-btn"
                    @click="runWorkflow"
                  >
                    <template #icon>
                      <PhQueue
                        v-if="willEnqueueOnSubmit"
                        :size="15"
                        weight="duotone"
                      />
                      <PhSparkle
                        v-else-if="comfyRunning || !workflowNeedsComfyServer"
                        :size="15"
                      />
                      <PhPlay v-else :size="14" weight="fill" />
                    </template>
                    {{
                      isFashionExternalApiMode
                        ? submittingRun
                          ? t("common.submitting")
                          : t("comfy.fashionApiRunBtn")
                        : !gpuReady
                          ? t("comfy.runWorkflow")
                          : comfyStarting
                            ? t("comfy.preparingBtn")
                            : !willEnqueueOnSubmit &&
                                workflowNeedsComfyServer &&
                                !comfyRunning
                              ? t("comfy.startComfyFirst")
                              : submittingRun
                                ? t("common.submitting")
                                : willEnqueueOnSubmit
                                  ? drawerRunQueueBadgeCount > 0
                                    ? t("comfy.addToQueueWithCount", {
                                        count: drawerRunQueueBadgeCount,
                                      })
                                    : t("comfy.addToQueue")
                                  : t("comfy.runWorkflow")
                    }}
                  </AButton>
                </ColabOneTooltip>
              </div>
              <div
                v-if="showOneShotButton"
                class="co-comfy-drawer-oneshot-wrap"
              >
                <ColabOneTooltip :title="oneShotButtonTooltip">
                  <AButton
                    type="primary"
                    class="co-comfy-drawer-oneshot-btn"
                    :loading="submittingOneShot"
                    :disabled="!canTriggerOneShot"
                    data-testid="comfy-drawer-one-shot-btn"
                    @click="runOneShotWorkflow"
                  >
                    <template #icon>
                      <PhLightning :size="14" weight="fill" />
                    </template>
                    {{
                      submittingOneShot
                        ? t("common.submitting")
                        : t("comfy.oneShotBtn")
                    }}
                  </AButton>
                </ColabOneTooltip>
              </div>
            </div>
          </div>
        </div>
      </template>
    </ADrawer>

    <!-- Drawer 2: Output Results Drawer -->
    <ADrawer
      :open="outputsDrawerOpen"
      placement="right"
      :width="outputsDrawerWidth"
      :mask="true"
      :mask-closable="true"
      :keyboard="false"
      :destroy-on-close="false"
      :z-index="1010"
      :header-style="{ padding: '14px 20px' }"
      :body-style="{ padding: '16px 20px 24px', overflowY: 'auto' }"
      :footer-style="{ padding: '12px 20px' }"
      root-class-name="co-comfy-outputs-drawer-root"
      @after-open-change="handleOutputsDrawerAfterOpenChange"
      @update:open="
        (val) => {
          if (!val) closeOutputsDrawer();
        }
      "
    >
      <template #title>
        <div class="co-comfy-drawer-title co-comfy-outputs-drawer-title">
          <PhVideoCamera
            v-if="
              isOutputsWorkflowScoped &&
              scopedOutputsStudioEntry?.primary.pipeline?.kind ===
                'digital_human'
            "
            :size="18"
            weight="duotone"
            class="co-comfy-drawer-accent-icon"
          />
          <PhTShirt
            v-else-if="
              isOutputsWorkflowScoped &&
              scopedOutputsStudioEntry?.primary.pipeline?.kind ===
                'fashion_tryon'
            "
            :size="18"
            weight="duotone"
            class="co-comfy-drawer-accent-icon"
          />
          <PhFilmSlate
            v-else-if="
              isOutputsWorkflowScoped &&
              ['anime_drama','short_drama'].includes(scopedOutputsStudioEntry?.primary.pipeline?.kind || '')
            "
            :size="18"
            weight="duotone"
            class="co-comfy-drawer-accent-icon"
          />
          <PhWaveform
            v-else-if="
              isOutputsWorkflowScoped &&
              scopedOutputsStudioEntry?.primary.pipeline?.kind ===
                'audio_extract'
            "
            :size="18"
            weight="duotone"
            class="co-comfy-drawer-accent-icon"
          />
          <PhImage
            v-else
            :size="18"
            weight="duotone"
            class="co-comfy-drawer-accent-icon"
          />
          <span
            class="co-comfy-drawer-title-text"
            :title="
              isOutputsWorkflowScoped && activeOutputsWorkflowLabel
                ? t('comfy.scopedOutputsDrawerTitle', {
                    name: activeOutputsWorkflowLabel,
                  })
                : undefined
            "
            data-testid="comfy-outputs-drawer-title"
          >
            {{
              isOutputsWorkflowScoped && activeOutputsWorkflowLabel
                ? t("comfy.scopedOutputsDrawerTitle", {
                    name: activeOutputsWorkflowLabel,
                  })
                : t("comfy.galleryTitle")
            }}
          </span>
          <ColabOneSkeleton
            v-if="props.loading"
            :width="42"
            :height="22"
            variant="tag"
            tone="subtle"
            inline
          />
          <ATag
            v-else
            class="co-comfy-count-tag co-sk-reveal"
            data-testid="comfy-outputs-count-tag"
          >
            {{
              hasActiveOutputsLocalFilter
                ? t("comfy.outputCountFiltered", {
                    shown: displayedGroupedOutputs.length,
                    total: filteredGroupedOutputs.length,
                  })
                : t("comfy.outputCount", { count: filteredGroupedOutputs.length })
            }}
          </ATag>
          <template v-if="!props.loading && visibleOutputsUnreadCount > 0">
            <span
              class="co-comfy-unread-summary-pill"
              data-testid="comfy-outputs-unread-badge"
            >
              <span class="co-comfy-read-dot is-unread" aria-hidden="true" />
              <span>{{
                t("outputProvenance.unreadCountBadge", {
                  count: visibleOutputsUnreadCount,
                })
              }}</span>
            </span>
            <button
              type="button"
              class="co-comfy-mark-all-read-btn"
              data-testid="comfy-outputs-mark-all-read"
              @click="handleMarkAllOutputsRead"
            >
              <PhCheck :size="12" aria-hidden="true" />
              <span>{{ t("outputProvenance.markAllReadBtn") }}</span>
            </button>
          </template>
        </div>
      </template>

      <template #extra>
        <ASpace v-if="!isShareMode" :size="6" wrap>
          <AButton
            v-if="displayedGroupedOutputs.length > 0 || outputMultiSelectMode"
            size="small"
            :type="outputMultiSelectMode ? 'primary' : 'default'"
            :ghost="outputMultiSelectMode"
            :disabled="displayedGroupedOutputs.length === 0 && !outputMultiSelectMode"
            data-testid="comfy-outputs-multi-select-toggle"
            @click="toggleOutputMultiSelect"
          >
            <template #icon><PhSelectionAll :size="14" /></template>
            {{
              outputMultiSelectMode
                ? t("outputGallery.multiSelectCancel")
                : t("outputGallery.multiSelectBtn")
            }}
          </AButton>
          <AButton
            size="small"
            class="co-comfy-outputs-shares-btn"
            data-testid="comfy-outputs-shares-manage"
            @click="openOutputShareManage"
          >
            <template #icon><PhShareNetwork :size="14" /></template>
            <span>{{ t("outputGallery.sharesManageBtn") }}</span>
            <span
              v-if="activeOutputShareCount > 0"
              class="co-comfy-share-count-pill"
            >
              {{ activeOutputShareCount }}
            </span>
          </AButton>
          <ColabOneTooltip
            v-if="!gpuReady && state.setup.colab && driveOutputsCanDirectRead"
            :title="t('comfy.outputsDriveRefreshTooltip')"
          >
            <AButton
              size="small"
              :loading="isDriveOutputsSyncing"
              data-testid="comfy-outputs-drive-refresh"
              @click="syncDriveOutputsFromCloud()"
            >
              <template #icon><PhArrowsClockwise :size="14" /></template>
              {{ t("comfy.outputsDriveRefreshBtn") }}
            </AButton>
          </ColabOneTooltip>
          <AButton
            v-if="driveWaitingBrowserAuth"
            size="small"
            class="co-comfy-outputs-drive-pill is-warning"
            data-testid="comfy-outputs-drive-pill"
            @click="openDriveSetupModal(null, false)"
          >
            <template #icon><ColabOneBrandIcon name="google-drive" :size="14" /></template>
            {{ t("comfy.outputsDriveWaitingPill") }}
          </AButton>
          <AButton
            v-else-if="driveMountingInProgress"
            size="small"
            loading
            class="co-comfy-outputs-drive-pill is-active"
            data-testid="comfy-outputs-drive-pill"
            @click="openDriveSetupModal(null, false)"
          >
            {{
              state.operation?.cancelling
                ? t("comfy.driveModalCancellingBtn")
                : t("comfy.driveModalMountingBtn")
            }}
          </AButton>
          <ColabOneTooltip
            v-else-if="state.setup.drive"
            :title="
              t('comfy.outputsDriveConnectedTooltip', {
                folder: activeDriveFolderName,
              })
            "
          >
            <AButton
              size="small"
              class="co-comfy-outputs-drive-pill is-connected"
              data-testid="comfy-outputs-drive-pill"
              @click="openDriveSetupModal(null, false)"
            >
              <template #icon><ColabOneBrandIcon name="google-drive" :size="14" /></template>
              {{ t("comfy.outputsDriveConnectedPill") }}
            </AButton>
          </ColabOneTooltip>
          <ColabOneTooltip
            v-else-if="
              !gpuReady &&
              state.setup.colab &&
              (driveOutputsCanDirectRead || hasDriveOutputRecords)
            "
            :title="t('comfy.outputsDriveOfflineLinkedTooltip')"
          >
            <AButton
              size="small"
              class="co-comfy-outputs-drive-pill is-connected"
              data-testid="comfy-outputs-drive-pill"
              @click="openExternalURL(GOOGLE_DRIVE_HOME_URL)"
            >
              <template #icon><ColabOneBrandIcon name="google-drive" :size="14" /></template>
              {{ t("comfy.outputsDriveOfflineLinkedPill") }}
            </AButton>
          </ColabOneTooltip>
          <span
            v-else-if="!gpuReady && hasLocalAPIOutputs"
            class="co-comfy-outputs-drive-pill"
            data-testid="comfy-outputs-local-api-pill"
            >{{ t("comfy.localApiStorageLabel") }}</span
          >
          <ColabOneTooltip
            v-else
            :title="
              !gpuReady
                ? gpuStarting
                  ? t('api.gpuStartingTooltip')
                  : t('api.startGpuFirstTooltip')
                : t('comfy.outputsDriveSetupTooltip')
            "
          >
            <AButton
              size="small"
              class="co-comfy-outputs-drive-pill"
              :disabled="!gpuReady"
              data-testid="comfy-outputs-drive-pill"
              @click="openDriveSetupModal(null, false)"
            >
              <template #icon><ColabOneBrandIcon name="google-drive" :size="14" /></template>
              {{ t("comfy.outputsDriveSetupPill") }}
            </AButton>
          </ColabOneTooltip>
        </ASpace>
      </template>

      <div
        class="co-comfy-outputs-drawer-body"
        role="region"
        :aria-label="t('comfy.outputsDrawerAria')"
      >
        <!-- Full-Width Unclipped Storage & Persistence Hint Strip -->
        <div
          v-if="!isShareMode"
          class="co-comfy-outputs-storage-bar"
          :class="{
            'is-connected':
              state.setup.drive ||
              (!gpuReady &&
                state.setup.colab &&
                (driveOutputsCanDirectRead || hasDriveOutputRecords)),
            'is-waiting': driveWaitingBrowserAuth,
            'is-active': driveMountingInProgress || isDriveOutputsSyncing,
          }"
          data-testid="comfy-outputs-storage-bar"
        >
          <ColabOneBrandIcon
            v-if="
              state.setup.drive ||
              (!gpuReady &&
                state.setup.colab &&
                (driveOutputsCanDirectRead || hasDriveOutputRecords))
            "
            name="google-drive"
            :size="16"
            class="co-comfy-outputs-storage-icon"
          />
          <PhInfo
            v-else
            :size="16"
            weight="duotone"
            class="co-comfy-outputs-storage-icon"
            aria-hidden="true"
          />
          <span class="co-comfy-outputs-storage-text">
            {{
              driveWaitingBrowserAuth
                ? t("comfy.driveWaitingHint")
                : driveMountingInProgress
                  ? state.operation?.cancelling
                    ? t("comfy.driveModalCancellingTitle")
                    : state.operation?.interactive
                      ? t("device.driveMountingAfterAuth")
                      : state.operation?.title
                        ? tb(state.operation.title)
                        : t("comfy.driveModalMountingDirectTitle")
                  : state.setup.drive
                    ? t("comfy.drivePersistHintFolder", {
                        folder: activeDriveFolderName,
                      })
                    : !gpuReady && state.setup.colab
                      ? driveOutputsCanDirectRead
                        ? t("comfy.driveOfflineDirectHint")
                        : hasDriveOutputRecords
                          ? t("comfy.driveOfflineRecordHint")
                          : hasLocalAPIOutputs
                            ? t("comfy.localApiPersistHint")
                            : t("comfy.localExportHint")
                      : hasLocalAPIOutputs
                        ? t("comfy.localApiPersistHint")
                        : t("comfy.localExportHint")
            }}
          </span>
          <AButton
            v-if="
              state.setup.drive ||
              (!gpuReady &&
                state.setup.colab &&
                (driveOutputsCanDirectRead || hasDriveOutputRecords))
            "
            type="link"
            size="small"
            class="co-inline-link co-comfy-outputs-storage-action"
            @click="openExternalURL(GOOGLE_DRIVE_HOME_URL)"
          >
            {{ t("comfy.driveOpenGoogleDriveShort") }}
            <PhArrowSquareOut :size="13" />
          </AButton>
          <AButton
            v-else-if="gpuReady"
            type="link"
            size="small"
            class="co-inline-link co-comfy-outputs-storage-action"
            @click="openDriveSetupModal(null, false)"
          >
            {{
              driveWaitingBrowserAuth
                ? t("comfy.outputsDriveContinueAuth")
                : driveMountingInProgress
                  ? t("comfy.outputsDriveViewProgress")
                  : t("comfy.outputsDriveConfigureNow")
            }}
          </AButton>
        </div>

        <AAlert
          v-if="
            !isShareMode &&
            !gpuReady &&
            state.setup.colab &&
            state.drive_outputs_status?.error &&
            !isDriveOutputsSyncing
          "
          type="warning"
          show-icon
          class="co-comfy-card-alert"
          data-testid="comfy-outputs-drive-sync-error"
        >
          <template #message>
            {{ t("comfy.outputsDriveSyncErrorTitle") }}
          </template>
          <template #description>
            <ColabOnePrivacyText
              :text="tb(state.drive_outputs_status.error)"
              :context="privacyContext"
            />
          </template>
          <template #action>
            <AButton
              size="small"
              type="link"
              @click="syncDriveOutputsFromCloud()"
            >
              {{ t("comfy.outputsDriveSyncRetryBtn") }}
            </AButton>
          </template>
        </AAlert>

        <!-- Global Outputs Drawer: Workflow Filter + View Mode Switcher -->
        <div
          v-if="showOutputsWorkflowFilterBar"
          class="co-comfy-outputs-toolbar"
          data-testid="comfy-outputs-toolbar"
        >
          <div
            class="co-comfy-outputs-filter-bar"
            data-testid="comfy-outputs-filter-bar"
          >
            <span class="co-comfy-outputs-filter-label">
              <PhFunnel :size="14" weight="duotone" aria-hidden="true" />
              <span>{{ t("comfy.outputsFilterLabel") }}</span>
            </span>
            <ASelect
              :value="outputsWorkflowFilterKey"
              :open="outputsWorkflowFilterMenuOpen"
              size="small"
              class="co-comfy-outputs-filter-select"
              :dropdown-match-select-width="false"
              :aria-label="t('comfy.outputsFilterAria')"
              data-testid="comfy-outputs-workflow-filter"
              @dropdown-visible-change="
                (open) => {
                  outputsWorkflowFilterMenuOpen = Boolean(open);
                }
              "
              @update:value="handleOutputsWorkflowFilterChange"
            >
              <ASelectOption :value="COLABONE_OUTPUT_WORKFLOW_FILTER_ALL">
                <span
                  class="co-comfy-outputs-filter-opt"
                  :data-co-full-title="t('comfy.outputsFilterAll')"
                >
                  <span class="co-comfy-outputs-filter-opt-name">{{
                    t("comfy.outputsFilterAll")
                  }}</span>
                  <span class="co-comfy-outputs-filter-opt-meta">
                    <span
                      v-if="outputWorkflowSummary.totalUnreadCount > 0"
                      class="co-comfy-outputs-filter-opt-dot"
                      aria-hidden="true"
                    />
                    <span class="co-comfy-outputs-filter-opt-count co-comfy-mono">{{
                      outputWorkflowSummary.totalCount
                    }}</span>
                  </span>
                </span>
              </ASelectOption>
              <ASelectOption
                v-for="opt in outputWorkflowSummary.options"
                :key="opt.key"
                :value="opt.key"
              >
                <span
                  class="co-comfy-outputs-filter-opt"
                  :data-co-full-title="opt.label"
                >
                  <span class="co-comfy-outputs-filter-opt-name">{{
                    opt.label
                  }}</span>
                  <span class="co-comfy-outputs-filter-opt-meta">
                    <span
                      v-if="opt.unreadCount > 0"
                      class="co-comfy-outputs-filter-opt-dot"
                      aria-hidden="true"
                    />
                    <span class="co-comfy-outputs-filter-opt-count co-comfy-mono">{{
                      opt.count
                    }}</span>
                  </span>
                </span>
              </ASelectOption>
            </ASelect>
            <AButton
              v-if="isOutputsWorkflowFiltered"
              type="link"
              size="small"
              class="co-inline-link co-comfy-outputs-filter-reset"
              data-testid="comfy-outputs-filter-reset"
              @click="
                outputsWorkflowFilterKey = COLABONE_OUTPUT_WORKFLOW_FILTER_ALL
              "
            >
              {{ t("comfy.outputsFilterResetBtn") }}
            </AButton>
          </div>

          <ASegmented
            :value="outputsViewMode"
            :options="outputsViewModeOptions"
            size="small"
            class="co-comfy-outputs-view-segmented"
            :aria-label="t('comfy.outputsViewModeAria')"
            data-testid="comfy-outputs-view-mode"
            @change="handleOutputsViewModeChange"
          >
            <template #label="{ value, payload }">
              <ColabOneTooltip :title="payload.tooltip" placement="top">
                <span
                  class="co-comfy-outputs-view-seg-label"
                  :data-testid="`comfy-outputs-view-${value}`"
                >
                  <PhSquaresFour
                    v-if="value === 'cards'"
                    :size="14"
                    aria-hidden="true"
                  />
                  <PhListBullets v-else :size="14" aria-hidden="true" />
                  <span>{{ payload.label }}</span>
                </span>
              </ColabOneTooltip>
            </template>
          </ASegmented>
        </div>

        <!-- Search, Kind, Unread & Sort Bar (+ View Mode Switcher when workflow-scoped) -->
        <div
          v-if="showOutputsQueryBar"
          class="co-comfy-outputs-query-bar"
          data-testid="comfy-outputs-query-bar"
        >
          <AInput
            v-model:value="outputsSearchQuery"
            size="small"
            allow-clear
            class="co-comfy-outputs-search-input"
            :placeholder="t('comfy.outputsSearchPlaceholder')"
            :aria-label="t('comfy.outputsSearchAria')"
            data-testid="comfy-outputs-search-input"
          >
            <template #prefix>
              <PhMagnifyingGlass
                :size="14"
                class="co-comfy-outputs-search-icon"
                aria-hidden="true"
              />
            </template>
          </AInput>

          <ASelect
            :value="outputsKindFilter"
            size="small"
            class="co-comfy-outputs-kind-select"
            :dropdown-match-select-width="false"
            :aria-label="t('comfy.outputsKindFilterAria')"
            data-testid="comfy-outputs-kind-filter"
            @update:value="handleOutputsKindFilterChange"
          >
            <ASelectOption value="all">{{ t("comfy.outputsKindAll") }}</ASelectOption>
            <ASelectOption value="video">{{ t("comfy.kindVideo") }}</ASelectOption>
            <ASelectOption value="image">{{ t("comfy.kindImage") }}</ASelectOption>
            <ASelectOption value="audio">{{ t("comfy.kindAudio") }}</ASelectOption>
            <ASelectOption value="album">{{ t("comfy.outputsKindAlbum") }}</ASelectOption>
          </ASelect>

          <button
            v-if="visibleOutputsUnreadCount > 0 || outputsUnreadOnly"
            type="button"
            class="co-comfy-outputs-unread-toggle"
            :class="{ 'is-active': outputsUnreadOnly }"
            :aria-pressed="outputsUnreadOnly"
            :aria-label="t('comfy.outputsUnreadOnlyAria')"
            data-testid="comfy-outputs-unread-filter"
            @click="outputsUnreadOnly = !outputsUnreadOnly"
          >
            <span class="co-comfy-read-dot is-unread" aria-hidden="true" />
            <span>{{ t("comfy.outputsUnreadOnlyBtn") }}</span>
          </button>

          <ASelect
            :value="outputsSortKey"
            size="small"
            class="co-comfy-outputs-sort-select"
            :dropdown-match-select-width="false"
            :aria-label="t('comfy.outputsSortAria')"
            data-testid="comfy-outputs-sort-select"
            @update:value="handleOutputsSortChange"
          >
            <ASelectOption
              v-for="opt in outputsSortOptions"
              :key="opt.value"
              :value="opt.value"
            >
              {{ opt.label }}
            </ASelectOption>
          </ASelect>

          <AButton
            v-if="hasActiveOutputsQueryReset"
            type="link"
            size="small"
            class="co-inline-link co-comfy-outputs-local-reset"
            data-testid="comfy-outputs-local-filter-reset"
            @click="resetOutputsLocalFilters"
          >
            {{ t("comfy.outputsLocalFilterResetBtn") }}
          </AButton>

          <ASegmented
            v-if="!showOutputsWorkflowFilterBar"
            :value="outputsViewMode"
            :options="outputsViewModeOptions"
            size="small"
            class="co-comfy-outputs-view-segmented co-comfy-outputs-view-segmented-inline"
            :aria-label="t('comfy.outputsViewModeAria')"
            data-testid="comfy-outputs-view-mode"
            @change="handleOutputsViewModeChange"
          >
            <template #label="{ value, payload }">
              <ColabOneTooltip :title="payload.tooltip" placement="top">
                <span
                  class="co-comfy-outputs-view-seg-label"
                  :data-testid="`comfy-outputs-view-${value}`"
                >
                  <PhSquaresFour
                    v-if="value === 'cards'"
                    :size="14"
                    aria-hidden="true"
                  />
                  <PhListBullets v-else :size="14" aria-hidden="true" />
                  <span>{{ payload.label }}</span>
                </span>
              </ColabOneTooltip>
            </template>
          </ASegmented>
        </div>

        <!-- Multi-Select Combined Sharing Bar -->
        <div
          v-if="
            !isShareMode &&
            outputMultiSelectMode &&
            displayedGroupedOutputs.length > 0
          "
          class="co-comfy-multiselect-bar"
          data-testid="comfy-outputs-multiselect-bar"
        >
          <span class="co-comfy-multiselect-summary">
            {{
              t("outputGallery.multiSelectSummary", {
                groups: multiSelectSummaryCounts.groups,
                items: multiSelectSummaryCounts.items,
              })
            }}
          </span>
          <ASpace :size="6" wrap>
            <AButton size="small" @click="selectAllOutputGroups">
              {{ t("outputGallery.multiSelectAll") }}
            </AButton>
            <AButton
              size="small"
              :disabled="!selectedOutputGroupIds.length"
              @click="clearOutputGroupSelection"
            >
              {{ t("outputGallery.multiSelectClear") }}
            </AButton>
            <AButton
              size="small"
              type="primary"
              :disabled="!selectedOutputGroupIds.length"
              data-testid="comfy-outputs-multiselect-share-btn"
              @click="openMultiSelectShare"
            >
              <template #icon><PhShareNetwork :size="14" /></template>
              {{ t("outputGallery.multiSelectCreateBtn") }}
            </AButton>
          </ASpace>
        </div>

        <div
          v-if="props.loading && !outputs.length && outputsViewMode === 'list'"
          class="co-comfy-output-list"
          role="status"
          aria-busy="true"
        >
          <span class="co-sr-only">{{ t("common.loading") }}</span>
          <div class="co-comfy-output-list-table">
            <div
              v-for="idx in 5"
              :key="idx"
              class="co-comfy-output-list-row co-comfy-output-list-skeleton-row"
            >
              <ColabOneSkeleton
                :width="44"
                :height="44"
                :radius="8"
                variant="rect"
                tone="subtle"
                :delay="(idx - 1) * 60"
              />
              <div class="co-comfy-list-skeleton-lines">
                <ColabOneSkeleton
                  :width="idx % 2 === 0 ? '48%' : '60%'"
                  :height="14"
                  variant="text"
                  :delay="(idx - 1) * 60 + 25"
                />
                <ColabOneSkeleton
                  width="72%"
                  :height="11"
                  variant="text"
                  tone="subtle"
                  :delay="(idx - 1) * 60 + 50"
                />
              </div>
              <ColabOneSkeleton
                :width="56"
                :height="20"
                variant="tag"
                tone="subtle"
                :delay="(idx - 1) * 60 + 75"
              />
              <ColabOneSkeleton
                :width="72"
                :height="16"
                variant="text"
                tone="subtle"
                :delay="(idx - 1) * 60 + 95"
              />
            </div>
          </div>
        </div>

        <div
          v-else-if="props.loading && !outputs.length"
          class="co-comfy-output-grid"
          role="status"
          aria-busy="true"
        >
          <span class="co-sr-only">{{ t("common.loading") }}</span>
          <article
            v-for="idx in 2"
            :key="idx"
            class="co-comfy-output-item co-comfy-output-skeleton"
          >
            <div class="co-comfy-output-frame co-comfy-output-frame-sk">
              <ColabOneSkeleton
                width="100%"
                height="100%"
                :radius="0"
                variant="rect"
                :delay="(idx - 1) * 90"
              />
            </div>
            <div class="co-comfy-output-body">
              <div class="co-comfy-output-title-row">
                <ColabOneSkeleton
                  :width="idx === 1 ? '62%' : '54%'"
                  :height="15"
                  variant="text"
                  :delay="(idx - 1) * 90 + 40"
                />
                <ColabOneSkeleton
                  :width="42"
                  :height="20"
                  variant="tag"
                  tone="subtle"
                  :delay="(idx - 1) * 90 + 70"
                />
              </div>
              <ColabOneSkeleton
                width="76%"
                :height="12"
                variant="text"
                tone="subtle"
                :delay="(idx - 1) * 90 + 100"
              />
              <div class="co-comfy-output-meta-tags">
                <ColabOneSkeleton
                  :width="54"
                  :height="20"
                  variant="tag"
                  tone="subtle"
                  :delay="(idx - 1) * 90 + 130"
                />
                <ColabOneSkeleton
                  :width="48"
                  :height="20"
                  variant="tag"
                  tone="subtle"
                  :delay="(idx - 1) * 90 + 160"
                />
              </div>
              <div class="co-comfy-output-actions">
                <div class="co-comfy-output-export-group">
                  <ColabOneSkeleton
                    :width="82"
                    :height="24"
                    variant="button"
                    :radius="6"
                    tone="subtle"
                    :delay="(idx - 1) * 90 + 185"
                  />
                  <ColabOneSkeleton
                    :width="82"
                    :height="24"
                    variant="button"
                    :radius="6"
                    tone="subtle"
                    :delay="(idx - 1) * 90 + 205"
                  />
                </div>
                <ColabOneSkeleton
                  :width="26"
                  :height="24"
                  variant="button"
                  :radius="6"
                  tone="subtle"
                  :delay="(idx - 1) * 90 + 225"
                />
              </div>
            </div>
          </article>
        </div>

        <div
          v-else-if="
            !filteredGroupedOutputs.length &&
            !showGeneratingCardInOutputs &&
            visibleQueuedWorkflowTasksInOutputs.length === 0
          "
          class="co-comfy-gallery-empty-wrap"
          data-testid="comfy-outputs-empty-state"
        >
          <AEmpty
            :description="
              isOutputsWorkflowFiltered && activeOutputsWorkflowLabel
                ? t('comfy.emptyWorkflowOutputs', {
                    name: activeOutputsWorkflowLabel,
                  })
                : t('comfy.emptyOutputs')
            "
          >
            <template #image>
              <div class="co-comfy-empty-emblem">
                <PhImage :size="30" />
              </div>
            </template>
            <p class="co-comfy-empty-copy">
              {{
                isOutputsWorkflowFiltered
                  ? t("comfy.emptyWorkflowOutputsDesc")
                  : t("comfy.emptyOutputsDesc")
              }}
            </p>
            <ASpace
              v-if="
                (!isOutputsWorkflowScoped &&
                  isOutputsWorkflowFiltered &&
                  groupedOutputs.length > 0) ||
                (isOutputsWorkflowScoped && scopedOutputsStudioEntry)
              "
              :size="8"
              wrap
              class="co-comfy-empty-actions"
            >
              <AButton
                v-if="
                  !isOutputsWorkflowScoped &&
                  isOutputsWorkflowFiltered &&
                  groupedOutputs.length > 0
                "
                size="small"
                data-testid="comfy-outputs-empty-show-all-btn"
                @click="
                  outputsWorkflowFilterKey = COLABONE_OUTPUT_WORKFLOW_FILTER_ALL
                "
              >
                {{ t("comfy.outputsFilterResetBtn") }}
              </AButton>
              <AButton
                v-if="isOutputsWorkflowScoped && scopedOutputsStudioEntry"
                size="small"
                type="primary"
                :disabled="isSubmittingAnyRun || hasUploadingField"
                data-testid="comfy-outputs-empty-configure-btn"
                @click="openStudioEntryDrawer(scopedOutputsStudioEntry)"
              >
                <template #icon><PhSlidersHorizontal :size="14" /></template>
                {{ t("comfy.configureAndRun") }}
              </AButton>
            </ASpace>
          </AEmpty>
        </div>

        <div
          v-else-if="outputsViewMode === 'cards'"
          class="co-comfy-output-grid co-sk-reveal"
          data-testid="comfy-outputs-card-view"
        >
          <!-- Active Workflow Generating Artwork Skeleton -->
          <article
            v-if="showGeneratingCardInOutputs"
            class="co-comfy-output-item co-comfy-output-generating"
            role="status"
            aria-busy="true"
          >
            <div class="co-comfy-output-frame co-comfy-gen-frame">
              <ColabOneSkeleton
                width="100%"
                height="100%"
                :radius="0"
                variant="rect"
                tone="accent"
              />
              <div class="co-comfy-preview-pill">
                <PhSparkle
                  :size="14"
                  weight="duotone"
                  class="co-comfy-gen-sparkle"
                />
                <span>
                  {{
                    comfyRunTask
                      ? `${t("comfy.tagQueueRunning")} · ${comfyTaskPercent}%`
                      : t("common.submitting")
                  }}
                </span>
              </div>
              <span
                class="co-comfy-gen-bar"
                :style="{ width: `${Math.max(8, comfyTaskPercent)}%` }"
                aria-hidden="true"
              />
            </div>
            <div class="co-comfy-output-body">
              <div class="co-comfy-output-title-row">
                <strong>{{ runningWorkflowName }}</strong>
                <ATag color="processing" class="co-comfy-status-tag">
                  <ABadge status="processing" />
                  <span>{{ t("comfy.tagQueueRunning") }}</span>
                </ATag>
              </div>
              <p
                v-if="comfyRunTask?.message"
                class="co-comfy-gen-message"
              >
                {{ tb(comfyRunTask.message) }}
              </p>
              <ColabOneSkeleton
                v-else
                width="74%"
                :height="12"
                variant="text"
                tone="subtle"
                :delay="60"
              />
              <div class="co-comfy-output-meta-tags">
                <ATag
                  v-if="comfyTaskElapsedText"
                  class="co-comfy-meta-tag co-comfy-elapsed-tag"
                  data-testid="comfy-gen-elapsed"
                >
                  <PhClock :size="12" aria-hidden="true" />
                  <span>{{
                    t("task.elapsedLive", { duration: comfyTaskElapsedText })
                  }}</span>
                </ATag>
                <ATag
                  v-if="!isShareMode && comfyTaskLiveCuText"
                  class="co-comfy-meta-tag co-comfy-cu-tag"
                  data-testid="comfy-gen-cu"
                >
                  <PhCoins :size="12" weight="duotone" aria-hidden="true" />
                  <span class="co-comfy-mono">{{ comfyTaskLiveCuText }}</span>
                </ATag>
                <ColabOneSkeleton
                  v-if="!comfyTaskElapsedText"
                  :width="58"
                  :height="18"
                  variant="tag"
                  tone="subtle"
                  :delay="100"
                />
                <ColabOneSkeleton
                  v-if="!isShareMode && !comfyTaskLiveCuText"
                  :width="48"
                  :height="18"
                  variant="tag"
                  tone="subtle"
                  :delay="140"
                />
              </div>
            </div>
          </article>

          <!-- Compact Collapsible Waiting Queue Strip (Outputs Drawer) -->
          <div
            v-if="visibleQueuedWorkflowTasksInOutputs.length > 0"
            class="co-comfy-outputs-queue-strip"
            data-testid="comfy-outputs-queue-strip"
          >
            <button
              type="button"
              class="co-comfy-queue-strip-toggle"
              :aria-expanded="outputsQueueStripExpanded"
              data-testid="comfy-outputs-queue-strip-toggle"
              @click="outputsQueueStripExpanded = !outputsQueueStripExpanded"
            >
              <span class="co-comfy-queue-strip-title">
                <PhQueue :size="15" weight="duotone" aria-hidden="true" />
                <span>{{
                  t("comfy.queuePendingStripTitle", {
                    count: visibleQueuedWorkflowTasksInOutputs.length,
                  })
                }}</span>
              </span>
              <span class="co-comfy-queue-strip-action">
                <span>{{
                  outputsQueueStripExpanded
                    ? t("comfy.queueCollapse")
                    : t("comfy.queueExpand")
                }}</span>
                <PhCaretUp
                  v-if="outputsQueueStripExpanded"
                  :size="12"
                  weight="bold"
                />
                <PhCaretDown v-else :size="12" weight="bold" />
              </span>
            </button>
            <div
              v-if="outputsQueueStripExpanded"
              class="co-comfy-queue-strip-body"
            >
              <ColabOneWorkflowQueuePanel
                :running-task="comfyRunTask"
                :queued-tasks="visibleQueuedWorkflowTasksInOutputs"
                :workflows="workflows"
                :limit="workflowQueueLimit"
                :global-pending-count="
                  isOutputsWorkflowFiltered
                    ? visibleQueuedWorkflowTasksInOutputs.length
                    : workflowQueuePendingCount
                "
                :is-share-mode="isShareMode"
                :has-other-running-workflow="
                  workflowQueueView.hasOtherRunningWorkflow
                "
                :cancelling-task-id="cancellingTaskId"
                :clearing-queue="clearingQueue"
                :allow-clear-all="allowOutputsQueueClearAll"
                :show-running-section="false"
                :compact="true"
                @cancel-task="cancelTaskById"
                @clear-queue="clearWaitingQueue"
              />
            </div>
          </div>

          <div
            v-if="
              displayedGroupedOutputs.length === 0 && hasActiveOutputsLocalFilter
            "
            class="co-comfy-gallery-empty-wrap co-comfy-gallery-empty-span"
            data-testid="comfy-outputs-filtered-empty-state"
          >
            <AEmpty :description="t('comfy.emptyFilteredOutputs')">
              <template #image>
                <div class="co-comfy-empty-emblem">
                  <PhMagnifyingGlass :size="28" />
                </div>
              </template>
              <p class="co-comfy-empty-copy">
                {{ t("comfy.emptyFilteredOutputsDesc") }}
              </p>
              <AButton
                size="small"
                data-testid="comfy-outputs-local-filter-empty-reset"
                @click="resetOutputsLocalFilters"
              >
                {{ t("comfy.outputsLocalFilterResetBtn") }}
              </AButton>
            </AEmpty>
          </div>

          <template v-for="group in displayedGroupedOutputs" :key="group.id">
            <!-- Grouped Multi-Output Album Card -->
            <article
              v-if="group.isAlbum"
              :ref="(el) => registerOutputCardEl(group.id, el)"
              :data-output-group-id="group.id"
              class="co-comfy-output-item co-comfy-album-item"
              :class="{
                'is-selectable': outputMultiSelectMode,
                'is-selected': selectedOutputGroupIdSet.has(group.id),
                'is-unread': isOutputGroupUnread(group),
                'is-drama-intermediate': group.drama?.kind === 'intermediate',
              }"
              :data-testid="
                group.drama?.kind === 'intermediate'
                  ? 'comfy-drama-intermediate-card'
                  : 'comfy-output-album-card'
              "
            >
              <div
                class="co-comfy-output-frame co-comfy-album-frame"
                :role="outputMultiSelectMode ? 'checkbox' : 'button'"
                :aria-checked="
                  outputMultiSelectMode
                    ? selectedOutputGroupIdSet.has(group.id)
                    : undefined
                "
                tabindex="0"
                :aria-label="
                  outputMultiSelectMode
                    ? group.workflowName
                      ? tb(group.workflowName)
                      : group.title || t('comfy.defaultWorkflowName')
                    : group.drama?.kind === 'intermediate'
                      ? '展开中间产物二级列表'
                      : t('outputGallery.openAlbum')
                "
                @click="
                  outputMultiSelectMode
                    ? toggleOutputGroupSelection(group.id, $event)
                    : group.drama?.kind === 'intermediate'
                      ? openDramaIntermediateModal(group)
                      : openOutputGallery(group)
                "
                @keydown.enter.prevent="
                  outputMultiSelectMode
                    ? toggleOutputGroupSelection(group.id, $event)
                    : group.drama?.kind === 'intermediate'
                      ? openDramaIntermediateModal(group)
                      : openOutputGallery(group)
                "
                @keydown.space.prevent="
                  outputMultiSelectMode
                    ? toggleOutputGroupSelection(group.id, $event)
                    : group.drama?.kind === 'intermediate'
                      ? openDramaIntermediateModal(group)
                      : openOutputGallery(group)
                "
              >
                <div
                  v-if="!isShareMode && outputMultiSelectMode"
                  class="co-comfy-select-overlay"
                  aria-hidden="true"
                >
                  <ACheckbox
                    :checked="selectedOutputGroupIdSet.has(group.id)"
                    :tabindex="-1"
                  />
                </div>

                <!-- Structured 2-level preview for Drama Intermediate Collection Card -->
                <div
                  v-if="group.drama?.kind === 'intermediate'"
                  class="co-drama-inter-card-cover"
                >
                  <div class="co-drama-inter-card-cover-head">
                    <span class="co-drama-inter-card-cover-label">
                      <PhStack :size="15" weight="duotone" />
                      <span>中间产物 · {{ group.drama.subGroups?.length || 0 }} 组</span>
                    </span>
                    <span class="co-drama-inter-card-cover-total">
                      {{ group.items.length }} 项
                    </span>
                  </div>
                  <ul class="co-drama-inter-card-preview-list">
                    <li
                      v-for="sub in (group.drama.subGroups || []).slice(0, 4)"
                      :key="sub.id"
                    >
                      <span class="co-drama-inter-preview-name">{{ sub.title }}</span>
                      <span class="co-drama-inter-preview-cnt">{{ sub.items.length }} 条</span>
                    </li>
                    <li
                      v-if="(group.drama.subGroups?.length || 0) > 4"
                      class="is-more"
                    >
                      + 其余 {{ (group.drama.subGroups?.length || 0) - 4 }} 个分组
                    </li>
                  </ul>
                </div>

                <div
                  v-else
                  class="co-comfy-album-collage"
                  :class="`is-count-${Math.min(4, Math.max(1, group.coverItems.length))}`"
                >
                  <div
                    v-for="(coverItem, tileIdx) in group.coverItems"
                    :key="coverItem.id"
                    class="co-comfy-album-tile"
                  >
                    <img
                      v-if="
                        coverItem.kind === 'image' &&
                        getOutputPreviewSrc(coverItem)
                      "
                      :src="getOutputPreviewSrc(coverItem)"
                      :alt="coverItem.filename"
                      class="co-sk-reveal"
                      @load="onOutputMediaReady(coverItem)"
                      @error="onOutputMediaError(coverItem)"
                    />
                    <div
                      v-else-if="coverItem.kind === 'video'"
                      class="co-comfy-album-tile-media-fallback"
                    >
                      <PhVideoCamera :size="22" weight="duotone" />
                    </div>
                    <div
                      v-else-if="coverItem.kind === 'audio'"
                      class="co-comfy-album-tile-media-fallback"
                    >
                      <PhWaveform :size="22" weight="duotone" />
                    </div>
                    <div
                      v-else-if="coverItem.kind === 'subtitle'"
                      class="co-comfy-album-tile-media-fallback"
                    >
                      <PhClosedCaptioning :size="22" weight="duotone" />
                    </div>
                    <ColabOneSkeleton
                      v-else-if="fetchingOutputs[coverItem.id]"
                      width="100%"
                      height="100%"
                      :radius="0"
                      variant="rect"
                      tone="subtle"
                    />
                    <div
                      v-else
                      class="co-comfy-album-tile-media-fallback"
                    >
                      <PhWifiSlash
                        v-if="!canLoadOutputAsset(coverItem) && isShareMode"
                        :size="20"
                        weight="duotone"
                      />
                      <ColabOneBrandIcon
                        v-else-if="!canLoadOutputAsset(coverItem) && !isShareMode"
                        name="google-drive"
                        :size="20"
                      />
                      <PhImage v-else :size="20" weight="duotone" />
                    </div>

                    <div
                      v-if="
                        group.coverItems.length > 1 &&
                        tileIdx === group.coverItems.length - 1 &&
                        group.extraCount > 0
                      "
                      class="co-comfy-album-more-overlay"
                    >
                      +{{ group.extraCount }}
                    </div>
                  </div>
                </div>

                <div
                  v-if="group.drama?.kind !== 'intermediate'"
                  class="co-comfy-album-count-pill"
                >
                  <PhImages :size="13" weight="duotone" aria-hidden="true" />
                  <span>
                    {{
                      group.hasVideo || group.hasAudio
                        ? t("outputGallery.albumMixedTag", {
                            count: group.items.length,
                          })
                        : t("outputGallery.albumTag", {
                            count: group.items.length,
                          })
                    }}
                  </span>
                </div>

                <div
                  v-if="!outputMultiSelectMode"
                  class="co-comfy-album-hover-pill"
                >
                  <PhStack
                    v-if="group.drama?.kind === 'intermediate'"
                    :size="13"
                    aria-hidden="true"
                  />
                  <PhMagnifyingGlassPlus v-else :size="13" aria-hidden="true" />
                  <span>{{
                    group.drama?.kind === "intermediate"
                      ? "查看二级列表"
                      : t("outputGallery.openAlbum")
                  }}</span>
                </div>
              </div>

              <div class="co-comfy-output-body">
                <div class="co-comfy-output-title-row">
                  <ColabOneTooltip
                    :title="
                      isOutputGroupUnread(group)
                        ? t('outputProvenance.unreadDotTooltip')
                        : t('outputProvenance.readDotTooltip')
                    "
                  >
                    <button
                      type="button"
                      class="co-comfy-read-dot-btn"
                      :class="isOutputGroupUnread(group) ? 'is-unread' : 'is-read'"
                      :aria-label="
                        isOutputGroupUnread(group)
                          ? t('outputProvenance.unreadDotTooltip')
                          : t('outputProvenance.readDotTooltip')
                      "
                      :aria-pressed="!isOutputGroupUnread(group)"
                      data-testid="comfy-output-read-dot"
                      @click.stop="toggleOutputGroupRead(group)"
                    >
                      <span class="co-comfy-read-dot" aria-hidden="true" />
                    </button>
                  </ColabOneTooltip>
                  <ColabOneTooltip :title="getOutputGroupTitleInfo(group).fullTooltip">
                    <strong data-testid="comfy-output-smart-title">{{
                      getOutputGroupTitleInfo(group).compactTitle
                    }}</strong>
                  </ColabOneTooltip>
                </div>

                <p
                  v-if="group.taskId && taskSummaryById.get(group.taskId)"
                  class="co-comfy-output-summary"
                  data-testid="comfy-output-task-summary"
                >
                  {{ tb(taskSummaryById.get(group.taskId) || "") }}
                </p>

                <ColabOneTooltip
                  v-if="formatOutputCreatedAt(group.createdAt)"
                  :title="formatOutputCreatedAtTooltip(group.createdAt)"
                >
                  <div
                    class="co-comfy-output-time"
                    data-testid="comfy-output-created-at"
                  >
                    <PhCalendarBlank :size="12" aria-hidden="true" />
                    <time
                      class="co-comfy-mono"
                      :datetime="formatOutputCreatedAtISO(group.createdAt)"
                    >
                      {{ formatOutputCreatedAt(group.createdAt) }}
                    </time>
                  </div>
                </ColabOneTooltip>

                <div class="co-comfy-output-meta-tags">
                  <ATag class="co-comfy-meta-tag">
                    {{ formatOutputSize(group.totalSize) }}
                  </ATag>
                  <ATag
                    v-if="
                      Number.isFinite(group.totalElapsed) &&
                      group.totalElapsed > 0
                    "
                    class="co-comfy-meta-tag co-comfy-elapsed-tag"
                    data-testid="comfy-output-elapsed"
                  >
                    <PhClock :size="12" aria-hidden="true" />
                    <span>{{
                      t("task.elapsedTotal", {
                        duration: formatOutputElapsed(group.totalElapsed),
                      })
                    }}</span>
                  </ATag>
                  <ATag
                    v-if="group.inspectCount > 0"
                    color="gold"
                    class="co-comfy-meta-tag"
                  >
                    {{
                      t("outputGallery.inspectIncludedHint", {
                        count: group.inspectCount,
                      })
                    }}
                  </ATag>
                  <ColabOneTooltip
                    v-if="!isShareMode && formatGroupCUBadge(group)"
                    :title="formatGroupCUTooltip(group)"
                  >
                    <ATag
                      class="co-comfy-meta-tag co-comfy-cu-tag"
                      data-testid="comfy-output-cu"
                    >
                      <PhCoins :size="12" weight="duotone" aria-hidden="true" />
                      <span class="co-comfy-mono">{{
                        formatGroupCUBadge(group)
                      }}</span>
                    </ATag>
                  </ColabOneTooltip>
                  <ColabOneTooltip
                    v-if="!isShareMode && isGroupShared(group)"
                    :title="getGroupShareTooltip(group)"
                  >
                    <ATag
                      color="purple"
                      class="co-comfy-meta-tag co-comfy-shared-tag"
                      data-testid="comfy-output-shared-tag"
                    >
                      <PhShareNetwork :size="12" aria-hidden="true" />
                      <span>{{ t("comfy.outputTagShared") }}</span>
                    </ATag>
                  </ColabOneTooltip>
                  <ColabOneTooltip
                    v-if="
                      !isShareMode &&
                      (isGroupFullyExportedToDrive(group) ||
                        group.anyDriveSynced)
                    "
                    :title="
                      getGroupDrivePath(group)
                        ? formatColabOneDrivePath(getGroupDrivePath(group))
                        : t('comfy.outputDriveSyncedTooltipFolder', {
                            folder: group.items.some(
                              (x) => x.drive_mode === 'colab_drivefs',
                            )
                              ? 'ColabOne_Drive_Mount'
                              : activeDriveFolderName,
                          })
                    "
                  >
                    <ATag
                      :color="
                        isGroupFullyExportedToDrive(group) ? 'success' : 'blue'
                      "
                      class="co-comfy-meta-tag co-comfy-drive-linked-tag"
                      data-testid="comfy-output-drive-tag"
                    >
                      <ColabOneBrandIcon name="google-drive" :size="12" />
                      <span>{{
                        isGroupFullyExportedToDrive(group)
                          ? t("comfy.outputTagSavedInDrive")
                          : t("comfy.outputTagSyncedInDrive")
                      }}</span>
                    </ATag>
                  </ColabOneTooltip>
                  <ATag
                    v-if="isGroupProtectedByAdminShare(group)"
                    color="success"
                    class="co-comfy-meta-tag"
                    data-testid="comfy-output-admin-protected-tag"
                  >
                    <PhLock :size="11" aria-hidden="true" />
                    <span>{{ t("workflowShare.workAdminSharedBadge") }}</span>
                  </ATag>
                  <button
                    v-if="
                      getOutputProvenanceBadges(
                        group.items[0],
                        group.totalElapsed,
                      ).length > 0
                    "
                    type="button"
                    class="co-comfy-prov-toggle"
                    :class="{ 'is-open': isOutputProvenanceExpanded(group.id) }"
                    data-testid="comfy-output-provenance-toggle"
                    @click.stop="toggleOutputProvenance(group.id)"
                  >
                    <span
                      v-if="
                        !isOutputProvenanceExpanded(group.id) &&
                        getOutputProvenanceSummaryHint(group.items[0])
                      "
                      class="co-comfy-prov-hint"
                    >
                      {{ getOutputProvenanceSummaryHint(group.items[0]) }}
                    </span>
                    <span>
                      {{
                        isOutputProvenanceExpanded(group.id)
                          ? t("outputProvenance.collapseBadges")
                          : t("outputProvenance.expandBadges")
                      }}
                    </span>
                    <PhCaretUp
                      v-if="isOutputProvenanceExpanded(group.id)"
                      :size="11"
                    />
                    <PhCaretDown v-else :size="11" />
                  </button>
                </div>

                <!-- Collapsible Provenance Badges & Config Reuse Drawer (Default Collapsed) -->
                <div
                  v-if="
                    isOutputProvenanceExpanded(group.id) &&
                    getOutputProvenanceBadges(
                      group.items[0],
                      group.totalElapsed,
                    ).length > 0
                  "
                  class="co-comfy-prov-drawer"
                  data-testid="comfy-output-provenance-drawer"
                  @click.stop
                >
                  <div class="co-comfy-prov-badges">
                    <span
                      v-for="badge in getOutputProvenanceBadges(
                        group.items[0],
                        group.totalElapsed,
                      )"
                      :key="badge.key"
                      class="co-comfy-prov-badge"
                      :class="`is-${badge.kind}`"
                      :title="badge.tooltip || `${badge.label}: ${badge.value}`"
                    >
                      <span class="co-comfy-prov-k">{{ badge.label }}</span>
                      <span class="co-comfy-prov-v">
                        <ColabOneBrandIcon
                          v-if="resolveColabOneProvenanceBrand(badge)"
                          :name="resolveColabOneProvenanceBrand(badge)!"
                          :size="11"
                        />
                        <span>{{ badge.value }}</span>
                      </span>
                    </span>
                  </div>
                  <div
                    v-if="hasOutputReusableConfig(group.items[0])"
                    class="co-comfy-prov-actions"
                  >
                    <AButton
                      size="small"
                      type="link"
                      class="co-comfy-prov-action-btn"
                      data-testid="comfy-output-view-config-btn"
                      @click="openOutputConfigDetailForGroup(group)"
                    >
                      <template #icon><PhSlidersHorizontal :size="12" /></template>
                      {{ t("outputProvenance.viewConfigDetailBtn") }}
                    </AButton>
                    <AButton
                      size="small"
                      type="link"
                      class="co-comfy-prov-action-btn"
                      :disabled="
                        isSubmittingAnyRun ||
                        hasUploadingField ||
                        (isShareMode && sharePaused)
                      "
                      data-testid="comfy-output-reuse-config-btn"
                      @click="
                        handleReuseOutputConfig(
                          group.items[0],
                          getOutputGroupTitleInfo(group).compactTitle,
                        )
                      "
                    >
                      <template #icon><PhArrowsClockwise :size="12" /></template>
                      {{ t("outputProvenance.reuseConfigBtn") }}
                    </AButton>
                    <AButton
                      size="small"
                      type="link"
                      class="co-comfy-prov-action-btn"
                      data-testid="comfy-output-export-config-btn"
                      @click="
                        handleExportOutputConfig(
                          group.items[0],
                          getOutputGroupTitleInfo(group).compactTitle,
                        )
                      "
                    >
                      <template #icon><PhExport :size="12" /></template>
                      {{ t("outputProvenance.exportConfigShort") }}
                    </AButton>
                    <AButton
                      size="small"
                      type="link"
                      class="co-comfy-prov-action-btn"
                      :disabled="isShareMode && sharePaused"
                      data-testid="comfy-output-save-preset-btn"
                      @click="
                        openSavePresetModal(
                          resolveColabOneOutputRunConfig(group.items[0]),
                          getOutputGroupTitleInfo(group).compactTitle,
                        )
                      "
                    >
                      <template #icon><PhBookmarkSimple :size="12" /></template>
                      {{ t("outputProvenance.savePresetShort") }}
                    </AButton>
                  </div>
                </div>

                <div class="co-comfy-output-actions">
                  <div class="co-comfy-action-primary">
                    <ColabOneTooltip
                      :title="
                        group.drama?.kind === 'intermediate'
                          ? '展开中间产物二级列表'
                          : t('outputGallery.openAlbum')
                      "
                    >
                      <AButton
                        size="small"
                        type="primary"
                        ghost
                        class="co-comfy-primary-action-btn"
                        :data-testid="
                          group.drama?.kind === 'intermediate'
                            ? 'comfy-drama-intermediate-open-btn'
                            : 'comfy-album-open-btn'
                        "
                        :aria-label="
                          group.drama?.kind === 'intermediate'
                            ? '展开中间产物二级列表'
                            : t('outputGallery.openAlbum')
                        "
                        @click="
                          group.drama?.kind === 'intermediate'
                            ? openDramaIntermediateModal(group)
                            : openOutputGallery(group)
                        "
                      >
                        <template #icon>
                          <PhStack
                            v-if="group.drama?.kind === 'intermediate'"
                            :size="14"
                          />
                          <PhImages v-else :size="14" />
                        </template>
                        <span class="co-comfy-action-label">{{
                          group.drama?.kind === "intermediate"
                            ? "展开列表"
                            : t("outputGallery.openAlbumShort")
                        }}</span>
                      </AButton>
                    </ColabOneTooltip>
                    <ColabOneTooltip
                      v-if="!isShareMode"
                      :title="t('outputGallery.shareBtn')"
                    >
                      <AButton
                        size="small"
                        class="co-comfy-primary-action-btn"
                        data-testid="comfy-output-share-btn"
                        :aria-label="t('outputGallery.shareBtn')"
                        @click="openOutputShareForGroups([group.id])"
                      >
                        <template #icon><PhShareNetwork :size="14" /></template>
                        <span class="co-comfy-action-label">{{
                          t("outputGallery.shareBtn")
                        }}</span>
                      </AButton>
                    </ColabOneTooltip>
                  </div>

                  <div class="co-comfy-action-utils">
                    <ColabOneTooltip
                      v-if="!isShareMode || shareCanDownloadOutput"
                      :title="t('outputGallery.exportAlbumZip')"
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn"
                        :loading="!!exportingAlbumZips[group.id]"
                        :disabled="
                          !canLoadAnyInGroup(group) ||
                          !!deletingAlbums[group.id] ||
                          isAnyGroupItemBusy(group)
                        "
                        data-testid="comfy-album-export-zip-btn"
                        @click="exportAlbumZip(group)"
                      >
                        <template #icon><PhFileArchive :size="14" /></template>
                        <span class="co-sr-only">{{
                          t("outputGallery.exportAlbumZip")
                        }}</span>
                      </AButton>
                    </ColabOneTooltip>

                    <template v-if="isShareMode">
                      <ColabOneTooltip
                        v-if="isGroupFullyExportedToDrive(group)"
                        :title="t('comfy.savedToHostDriveBtn')"
                      >
                        <span
                          role="img"
                          class="co-comfy-icon-badge is-saved"
                          data-testid="comfy-share-output-saved-host-drive"
                          :aria-label="t('comfy.savedToHostDriveBtn')"
                        >
                          <PhCloudCheck :size="14" aria-hidden="true" />
                          <span class="co-sr-only">{{
                            t("comfy.savedToHostDriveBtn")
                          }}</span>
                        </span>
                      </ColabOneTooltip>
                      <ColabOneTooltip
                        v-else-if="canSaveAlbumToHostDrive(group)"
                        :title="t('comfy.saveToHostDriveBtn')"
                      >
                        <AButton
                          size="small"
                          class="co-comfy-icon-action-btn co-comfy-export-drive-btn"
                          :loading="!!exportingAlbumDrives[group.id]"
                          :disabled="
                            !canSaveAlbumToHostDrive(group) ||
                            !!deletingAlbums[group.id] ||
                            isAnyGroupItemBusy(group)
                          "
                          data-testid="comfy-share-output-save-host-drive"
                          @click="saveAlbumToHostDrive(group)"
                        >
                          <template #icon>
                            <PhCloudArrowUp :size="14" />
                          </template>
                          <span class="co-sr-only">{{
                            t("comfy.saveToHostDriveBtn")
                          }}</span>
                        </AButton>
                      </ColabOneTooltip>
                    </template>

                    <ColabOneTooltip
                      v-else-if="
                        isGroupAllDriveBacked(group) ||
                        (!gpuReady && !isGroupAllLocalAPI(group))
                      "
                      :title="
                        getGroupDrivePath(group)
                          ? formatColabOneDrivePath(getGroupDrivePath(group))
                          : t('comfy.openOutputInDriveTooltip')
                      "
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn co-comfy-export-drive-btn is-exported"
                        data-testid="comfy-output-open-drive"
                        @click="openExternalURL(getGroupDriveOpenUrl(group))"
                      >
                        <template #icon>
                          <PhArrowSquareOut :size="14" />
                        </template>
                        <span class="co-sr-only">{{
                          t("comfy.openOutputInDrive")
                        }}</span>
                      </AButton>
                    </ColabOneTooltip>

                    <ColabOneTooltip
                      v-else
                      :title="
                        isGroupFullyExportedToDrive(group)
                          ? t('comfy.exportedToDrive')
                          : state.setup.drive ||
                              (isGroupAllLocalAPI(group) &&
                                driveOutputsCanDirectRead)
                            ? t('outputGallery.exportAlbumDrive')
                            : t('comfy.exportDriveSetupTooltip')
                      "
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn co-comfy-export-drive-btn"
                        :class="{
                          'is-exported': isGroupFullyExportedToDrive(group),
                        }"
                        :loading="!!exportingAlbumDrives[group.id]"
                        :disabled="
                          (!gpuReady && !isGroupAllLocalAPI(group)) ||
                          isGroupFullyExportedToDrive(group) ||
                          !!deletingAlbums[group.id] ||
                          isAnyGroupItemBusy(group)
                        "
                        data-testid="comfy-output-export-drive"
                        @click="exportAlbumToDrive(group)"
                      >
                        <template #icon>
                          <PhCloudCheck
                            v-if="isGroupFullyExportedToDrive(group)"
                            :size="14"
                          />
                          <PhCloudArrowUp v-else :size="14" />
                        </template>
                        <span class="co-sr-only">{{
                          isGroupFullyExportedToDrive(group)
                            ? t("comfy.exportedToDrive")
                            : t("outputGallery.exportAlbumDrive")
                        }}</span>
                      </AButton>
                    </ColabOneTooltip>

                    <APopconfirm
                      :open="deleteConfirmOutputId === group.id"
                      :title="t('outputGallery.deleteAlbum')"
                      :description="
                        !isShareMode &&
                        (isGroupAnyDriveBacked(group) || !gpuReady)
                          ? t('outputGallery.deleteAlbumDriveConfirm', {
                              count: getDeletableGroupItems(group).length,
                            })
                          : t('outputGallery.deleteAlbumConfirm', {
                              count: getDeletableGroupItems(group).length,
                            })
                      "
                      :ok-text="t('common.confirmDelete')"
                      :cancel-text="t('common.cancel')"
                      :disabled="
                        !canDeleteGroup(group) ||
                        !!exportingAlbumZips[group.id] ||
                        !!exportingAlbumDrives[group.id] ||
                        !!deletingAlbums[group.id] ||
                        isAnyGroupItemBusy(group)
                      "
                      :ok-button-props="{ danger: true }"
                      placement="topRight"
                      @open-change="
                        (open) => {
                          if (open) {
                            deleteConfirmOutputId = group.id;
                          } else if (deleteConfirmOutputId === group.id) {
                            deleteConfirmOutputId = '';
                          }
                        }
                      "
                      @confirm="
                        deleteConfirmOutputId = '';
                        deleteOutputGroup(group);
                      "
                    >
                      <span class="co-popconfirm-anchor">
                        <ColabOneTooltip
                          :title="t('outputGallery.deleteAlbum')"
                          :disabled="deleteConfirmOutputId === group.id"
                        >
                          <AButton
                            size="small"
                            danger
                            class="co-comfy-icon-action-btn co-comfy-output-delete-btn"
                            :loading="!!deletingAlbums[group.id]"
                            :disabled="
                              !canDeleteGroup(group) ||
                              !!exportingAlbumZips[group.id] ||
                              !!exportingAlbumDrives[group.id] ||
                              isAnyGroupItemBusy(group)
                            "
                            :aria-label="t('outputGallery.deleteAlbum')"
                          >
                            <template #icon><PhTrash :size="14" /></template>
                          </AButton>
                        </ColabOneTooltip>
                      </span>
                    </APopconfirm>
                  </div>
                </div>
              </div>
            </article>

            <!-- Single-Item Output Card (and Drama Episode / Compilation Deliverable Card) -->
            <article
              v-for="item in getSingleCardItemsForGroup(group)"
              :key="item.id"
              :ref="(el) => registerOutputCardEl(group.id, el)"
              :data-output-group-id="group.id"
              class="co-comfy-output-item"
              :class="{
                'is-selectable': outputMultiSelectMode,
                'is-selected': selectedOutputGroupIdSet.has(group.id),
                'is-unread': isOutputItemUnread(item),
                'is-drama-deliverable':
                  Boolean(group.drama && group.drama.kind !== 'intermediate'),
              }"
              :data-testid="
                group.drama && group.drama.kind !== 'intermediate'
                  ? 'comfy-drama-deliverable-card'
                  : undefined
              "
            >
              <div
                class="co-comfy-output-frame"
                :class="{
                  'is-zoomable':
                    item.kind === 'image' && Boolean(getOutputPreviewSrc(item)),
                }"
                :role="
                  outputMultiSelectMode
                    ? 'checkbox'
                    : item.kind === 'image' && Boolean(getOutputPreviewSrc(item))
                      ? 'button'
                      : undefined
                "
                :aria-checked="
                  outputMultiSelectMode
                    ? selectedOutputGroupIdSet.has(group.id)
                    : undefined
                "
                :tabindex="
                  outputMultiSelectMode ||
                  (item.kind === 'image' && Boolean(getOutputPreviewSrc(item)))
                    ? 0
                    : undefined
                "
                :aria-label="
                  outputMultiSelectMode
                    ? item.workflow_name
                      ? tb(
                          normalizeColabOneWorkflowDisplayName(
                            item.workflow_name,
                          ),
                        )
                      : item.filename
                    : item.kind === 'image' &&
                        Boolean(getOutputPreviewSrc(item))
                      ? t('outputGallery.viewFullImage')
                      : undefined
                "
                @click="
                  outputMultiSelectMode
                    ? toggleOutputGroupSelection(group.id, $event)
                    : item.kind === 'image' && getOutputPreviewSrc(item)
                      ? openOutputGallery(group, item.id, 'stage')
                      : undefined
                "
                @keydown.enter.self.prevent="
                  outputMultiSelectMode
                    ? toggleOutputGroupSelection(group.id, $event)
                    : item.kind === 'image' && getOutputPreviewSrc(item)
                      ? openOutputGallery(group, item.id, 'stage')
                      : undefined
                "
                @keydown.space.self.prevent="
                  outputMultiSelectMode
                    ? toggleOutputGroupSelection(group.id, $event)
                    : item.kind === 'image' && getOutputPreviewSrc(item)
                      ? openOutputGallery(group, item.id, 'stage')
                      : undefined
                "
              >
                <div
                  v-if="!isShareMode && outputMultiSelectMode"
                  class="co-comfy-select-overlay"
                  aria-hidden="true"
                >
                  <ACheckbox
                    :checked="selectedOutputGroupIdSet.has(group.id)"
                    :tabindex="-1"
                  />
                </div>

                <template
                  v-if="item.kind === 'image' && getOutputPreviewSrc(item)"
                >
                  <img
                    :src="getOutputPreviewSrc(item)"
                    :alt="item.filename"
                    class="co-sk-reveal"
                    @load="onOutputMediaReady(item)"
                    @error="onOutputMediaError(item)"
                  />
                  <div
                    v-if="!outputMultiSelectMode"
                    class="co-comfy-album-hover-pill"
                  >
                    <PhMagnifyingGlassPlus :size="13" aria-hidden="true" />
                    <span>{{ t("outputGallery.viewFullImage") }}</span>
                  </div>
                </template>
                <video
                  v-else-if="item.kind === 'video' && getOutputPreviewSrc(item)"
                  :src="getOutputPreviewSrc(item)"
                  :controls="!outputMultiSelectMode"
                  :inert="outputMultiSelectMode || undefined"
                  :tabindex="outputMultiSelectMode ? -1 : undefined"
                  :autoplay="Boolean(inlineAutoplayIds[item.id])"
                  playsinline
                  :preload="inlineAutoplayIds[item.id] ? 'auto' : 'metadata'"
                  class="co-sk-reveal"
                  @loadedmetadata="onOutputMediaReady(item)"
                  @loadeddata="onOutputMediaReady(item)"
                  @canplay="onOutputMediaReady(item)"
                  @play="pauseOtherOutputsDrawerMedia($event)"
                  @playing="onOutputMediaPlaying(item, $event)"
                  @ended="clearInlineAutoplay(item.id)"
                  @error="onOutputMediaError(item)"
                />
                <div
                  v-else-if="item.kind === 'audio' && getOutputPreviewSrc(item)"
                  class="co-comfy-audio-box co-sk-reveal"
                >
                  <PhWaveform :size="28" class="co-comfy-audio-icon" />
                  <audio
                    :src="getOutputPreviewSrc(item)"
                    :controls="!outputMultiSelectMode"
                    :inert="outputMultiSelectMode || undefined"
                    :tabindex="outputMultiSelectMode ? -1 : undefined"
                    :autoplay="Boolean(inlineAutoplayIds[item.id])"
                    :preload="inlineAutoplayIds[item.id] ? 'auto' : 'metadata'"
                    @loadedmetadata="onOutputMediaReady(item)"
                    @loadeddata="onOutputMediaReady(item)"
                    @canplay="onOutputMediaReady(item)"
                    @play="pauseOtherOutputsDrawerMedia($event)"
                    @playing="onOutputMediaPlaying(item, $event)"
                    @ended="clearInlineAutoplay(item.id)"
                    @error="onOutputMediaError(item)"
                  />
                </div>
                <div
                  v-else-if="item.kind === 'subtitle'"
                  class="co-comfy-audio-box co-sk-reveal"
                >
                  <PhClosedCaptioning :size="28" class="co-comfy-audio-icon" />
                  <span class="co-comfy-output-meta">
                    {{ (item.extension || "sub").toUpperCase() }} ·
                    {{ t("comfy.kindSubtitle") }}
                  </span>
                </div>
                <div
                  v-else-if="fetchingOutputs[item.id]"
                  class="co-comfy-preview-loading co-comfy-preview-skeleton"
                  role="status"
                  aria-busy="true"
                >
                  <ColabOneSkeleton
                    width="100%"
                    height="100%"
                    :radius="0"
                    variant="rect"
                    tone="subtle"
                  />
                  <div class="co-comfy-preview-pill">
                    <component
                      :is="
                        item.kind === 'video'
                          ? PhVideoCamera
                          : item.kind === 'audio'
                            ? PhWaveform
                            : PhImage
                      "
                      :size="15"
                    />
                    <span>{{ t("comfy.loadingOutput") }}</span>
                  </div>
                </div>
                <div
                  v-else-if="!canLoadOutputAsset(item) && isShareMode"
                  class="co-comfy-share-offline-frame"
                  data-testid="comfy-share-output-offline-frame"
                >
                  <PhWifiSlash :size="26" weight="duotone" />
                  <span>{{ t("workflowShare.guestOfflineBannerTitle") }}</span>
                </div>
                <div
                  v-else-if="!canLoadOutputAsset(item)"
                  class="co-comfy-drive-offline-frame"
                  data-testid="comfy-output-drive-offline-frame"
                >
                  <ColabOneBrandIcon
                    name="google-drive"
                    :size="28"
                    class="co-comfy-drive-offline-icon"
                  />
                  <span class="co-comfy-drive-offline-title">
                    {{ t("comfy.outputStoredInDriveLabel") }}
                  </span>
                  <ColabOneTooltip
                    v-if="getOutputDrivePath(item)"
                    :title="formatColabOneDrivePath(getOutputDrivePath(item))"
                  >
                    <code class="co-comfy-drive-offline-path">
                      {{ formatColabOneDrivePath(getOutputDrivePath(item)) }}
                    </code>
                  </ColabOneTooltip>
                  <AButton
                    size="small"
                    type="primary"
                    ghost
                    :inert="outputMultiSelectMode || undefined"
                    :tabindex="outputMultiSelectMode ? -1 : undefined"
                    :aria-hidden="outputMultiSelectMode ? 'true' : undefined"
                    @click.stop="
                      outputMultiSelectMode
                        ? toggleOutputGroupSelection(group.id, $event)
                        : openExternalURL(getOutputDriveOpenUrl(item))
                    "
                  >
                    <template #icon><PhArrowSquareOut :size="14" /></template>
                    {{ t("comfy.openOutputInDrive") }}
                  </AButton>
                </div>
                <div
                  v-else-if="isOutputTooLargeForPreview(item)"
                  class="co-comfy-preview-large-notice"
                >
                  <component
                    :is="
                      item.kind === 'video'
                        ? PhVideoCamera
                        : item.kind === 'audio'
                          ? PhWaveform
                          : PhImage
                    "
                    :size="26"
                    class="co-comfy-preview-large-icon"
                  />
                  <p>
                    {{
                      t(
                        isShareMode
                          ? "comfy.sharePreviewTooLarge"
                          : "comfy.videoPreviewTooLarge",
                        {
                          size: formatComfyByteSize(item.size),
                        },
                      )
                    }}
                  </p>
                </div>
                <button
                  v-else
                  type="button"
                  class="co-comfy-preview-trigger"
                  :disabled="!outputMultiSelectMode && !canLoadOutputAsset(item)"
                  :inert="outputMultiSelectMode || undefined"
                  :tabindex="outputMultiSelectMode ? -1 : undefined"
                  :aria-hidden="outputMultiSelectMode ? 'true' : undefined"
                  @click.stop="
                    outputMultiSelectMode
                      ? toggleOutputGroupSelection(group.id, $event)
                      : requestInlinePreview(item)
                  "
                >
                  <component
                    :is="
                      item.kind === 'video'
                        ? PhVideoCamera
                        : item.kind === 'audio'
                          ? PhWaveform
                          : PhImage
                    "
                    :size="28"
                  />
                  <span>
                    {{
                      failedOutputs[item.id]
                        ? t("comfy.retryPreview")
                        : item.kind === "video"
                          ? !isShareMode &&
                            (isOutputDriveBacked(item) ||
                              isOutputExportedToDrive(item) ||
                              item.drive_synced)
                            ? t("comfy.previewDriveVideo")
                            : t("comfy.loadVideoPreview")
                          : item.kind === "audio"
                            ? !isShareMode &&
                              (isOutputDriveBacked(item) ||
                                isOutputExportedToDrive(item) ||
                                item.drive_synced)
                              ? t("comfy.previewDriveAudio")
                              : t("comfy.loadAudioPreview")
                            : t("comfy.loadImagePreview")
                    }}
                  </span>
                </button>
                <div
                  v-if="
                    bufferingStreams[item.id] &&
                    (item.kind === 'video' || item.kind === 'audio') &&
                    getOutputPreviewSrc(item)
                  "
                  class="co-comfy-preview-pill co-comfy-stream-buffering-pill"
                  data-testid="comfy-output-stream-buffering"
                  role="status"
                  aria-live="polite"
                >
                  <component
                    :is="item.kind === 'video' ? PhVideoCamera : PhWaveform"
                    :size="14"
                  />
                  <span>{{ t("comfy.loadingOutput") }}</span>
                </div>
              </div>

              <div class="co-comfy-output-body">
                <!-- Drama Deliverable Badge Row (Series + Cut/Compilation) -->
                <div
                  v-if="group.drama && group.drama.kind !== 'intermediate'"
                  class="co-drama-card-badges"
                >
                  <ATag
                    v-if="group.drama.seriesName"
                    color="blue"
                    class="co-drama-card-badge"
                  >
                    《{{ group.drama.seriesName }}》
                  </ATag>
                  <ATag
                    v-if="group.drama.kind === 'compilation'"
                    color="purple"
                    class="co-drama-card-badge"
                  >
                    全剧合集
                  </ATag>
                  <ATag
                    v-if="
                      (group.drama.versionCuts?.find((c) => c.itemId === item.id)
                        ?.cutLabel ||
                        group.drama.cutLabel)
                    "
                    :color="
                      (
                        group.drama.versionCuts?.find((c) => c.itemId === item.id)
                          ?.cutLabel || group.drama.cutLabel
                      ).includes('正式')
                        ? 'success'
                        : 'default'
                    "
                    class="co-drama-card-badge"
                  >
                    {{
                      group.drama.versionCuts?.find((c) => c.itemId === item.id)
                        ?.cutLabel || group.drama.cutLabel
                    }}
                  </ATag>
                </div>

                <div
                  class="co-comfy-output-title-row"
                  :class="{
                    'is-drama-title': Boolean(
                      group.drama && group.drama.kind !== 'intermediate',
                    ),
                  }"
                >
                  <ColabOneTooltip
                    :title="
                      isOutputItemUnread(item)
                        ? t('outputProvenance.unreadDotTooltip')
                        : t('outputProvenance.readDotTooltip')
                    "
                  >
                    <button
                      type="button"
                      class="co-comfy-read-dot-btn"
                      :class="isOutputItemUnread(item) ? 'is-unread' : 'is-read'"
                      :aria-label="
                        isOutputItemUnread(item)
                          ? t('outputProvenance.unreadDotTooltip')
                          : t('outputProvenance.readDotTooltip')
                      "
                      :aria-pressed="!isOutputItemUnread(item)"
                      data-testid="comfy-output-read-dot"
                      @click.stop="toggleOutputItemRead(item)"
                    >
                      <span class="co-comfy-read-dot" aria-hidden="true" />
                    </button>
                  </ColabOneTooltip>
                  <ColabOneTooltip
                    :title="
                      group.drama
                        ? getOutputGroupTitleInfo(group).fullTooltip
                        : getOutputItemTitleInfo(item).fullTooltip
                    "
                  >
                    <strong data-testid="comfy-output-smart-title">{{
                      group.drama && group.drama.kind !== "intermediate"
                        ? group.drama.kind === "compilation"
                          ? group.drama.stageLabel || "全剧合集"
                          : group.drama.episodeNumber !== null
                            ? `第 ${group.drama.episodeNumber} 集${group.drama.episodeTitle ? ` 《${group.drama.episodeTitle}》` : ""}`
                            : `《${group.drama.seriesName}》`
                        : group.drama
                          ? getOutputGroupTitleInfo(group).compactTitle
                          : getOutputItemTitleInfo(item).compactTitle
                    }}</strong>
                  </ColabOneTooltip>
                  <ATag
                    v-if="!group.drama || group.drama.kind === 'intermediate'"
                    :color="outputKindColor(item.kind)"
                  >
                    {{ outputKindLabel(item.kind) }}
                  </ATag>
                </div>

                <!-- Drama Deliverable Review Bar & Cut Switcher -->
                <div
                  v-if="group.drama && group.drama.kind !== 'intermediate'"
                  class="co-drama-card-bar"
                  data-testid="comfy-drama-review-bar"
                  @click.stop
                >
                  <div
                    class="co-drama-review-pills"
                    role="group"
                    aria-label="审片状态"
                  >
                    <button
                      v-for="st in ['pending', 'approved', 'needs_revision'] as const"
                      :key="st"
                      type="button"
                      class="co-drama-review-pill"
                      :class="[
                        'is-' + st,
                        { 'is-active': getDramaGroupReviewState(group) === st },
                      ]"
                      :aria-pressed="getDramaGroupReviewState(group) === st"
                      :data-testid="'comfy-drama-review-' + st"
                      @click="setDramaGroupReviewState(group, st)"
                    >
                      <PhCheckCircle v-if="st === 'approved'" :size="12" />
                      <PhWarningCircle
                        v-else-if="st === 'needs_revision'"
                        :size="12"
                      />
                      <PhClock v-else :size="12" />
                      <span>{{ formatColabOneDramaReviewLabel(st) }}</span>
                    </button>
                  </div>
                  <div
                    v-if="
                      group.drama.versionCuts &&
                      group.drama.versionCuts.length > 1
                    "
                    class="co-drama-cut-pills"
                    role="group"
                    aria-label="切换版本"
                  >
                    <button
                      v-for="cut in group.drama.versionCuts"
                      :key="cut.itemId"
                      type="button"
                      class="co-drama-cut-pill"
                      :class="{ 'is-active': item.id === cut.itemId }"
                      @click="selectDramaCutForGroup(group, cut.itemId)"
                    >
                      {{ cut.cutLabel }}
                    </button>
                  </div>
                </div>

                <ColabOneTooltip :title="item.filename">
                  <small class="co-comfy-mono co-comfy-output-filename">
                    {{ item.filename }}
                  </small>
                </ColabOneTooltip>

                <p
                  v-if="item.task_id && taskSummaryById.get(item.task_id)"
                  class="co-comfy-output-summary"
                  data-testid="comfy-output-task-summary"
                >
                  {{ tb(taskSummaryById.get(item.task_id) || "") }}
                </p>

                <ColabOneTooltip
                  v-if="formatOutputCreatedAt(item.created_at)"
                  :title="formatOutputCreatedAtTooltip(item.created_at)"
                >
                  <div
                    class="co-comfy-output-time"
                    data-testid="comfy-output-created-at"
                  >
                    <PhCalendarBlank :size="12" aria-hidden="true" />
                    <time
                      class="co-comfy-mono"
                      :datetime="formatOutputCreatedAtISO(item.created_at)"
                    >
                      {{ formatOutputCreatedAt(item.created_at) }}
                    </time>
                  </div>
                </ColabOneTooltip>

                <div class="co-comfy-output-meta-tags">
                  <ATag class="co-comfy-meta-tag">
                    {{ formatOutputSize(item.size) }}
                  </ATag>
                  <ATag
                    v-if="Number.isFinite(item.elapsed) && item.elapsed > 0"
                    class="co-comfy-meta-tag co-comfy-elapsed-tag"
                    data-testid="comfy-output-elapsed"
                  >
                    <PhClock :size="12" aria-hidden="true" />
                    <span>{{
                      t("task.elapsedTotal", {
                        duration: formatOutputElapsed(item.elapsed),
                      })
                    }}</span>
                  </ATag>
                  <ColabOneTooltip
                    v-if="!isShareMode && formatOutputCUBadge(item)"
                    :title="formatOutputCUTooltip(item)"
                  >
                    <ATag
                      class="co-comfy-meta-tag co-comfy-cu-tag"
                      data-testid="comfy-output-cu"
                    >
                      <PhCoins :size="12" weight="duotone" aria-hidden="true" />
                      <span class="co-comfy-mono">{{
                        formatOutputCUBadge(item)
                      }}</span>
                    </ATag>
                  </ColabOneTooltip>
                  <ColabOneTooltip
                    v-if="!isShareMode && item.share_id"
                    :title="
                      item.share_label
                        ? t('comfy.outputTagSharedTooltip', {
                            label: item.share_label,
                          })
                        : t('comfy.outputTagSharedTooltipAnonymous')
                    "
                  >
                    <ATag
                      color="purple"
                      class="co-comfy-meta-tag co-comfy-shared-tag"
                      data-testid="comfy-output-shared-tag"
                    >
                      <PhShareNetwork :size="12" aria-hidden="true" />
                      <span>{{ t("comfy.outputTagShared") }}</span>
                    </ATag>
                  </ColabOneTooltip>
                  <ColabOneTooltip
                    v-if="
                      !isShareMode &&
                      (isOutputExportedToDrive(item) || item.drive_synced)
                    "
                    :title="
                      getOutputDrivePath(item)
                        ? formatColabOneDrivePath(getOutputDrivePath(item))
                        : t('comfy.outputDriveSyncedTooltipFolder', {
                            folder:
                              item.drive_mode === 'colab_drivefs'
                                ? 'ColabOne_Drive_Mount'
                                : activeDriveFolderName,
                          })
                    "
                  >
                    <ATag
                      :color="isOutputExportedToDrive(item) ? 'success' : 'blue'"
                      class="co-comfy-meta-tag co-comfy-drive-linked-tag"
                      data-testid="comfy-output-drive-tag"
                    >
                      <ColabOneBrandIcon name="google-drive" :size="12" />
                      <span>{{
                        isOutputExportedToDrive(item)
                          ? t("comfy.outputTagSavedInDrive")
                          : t("comfy.outputTagSyncedInDrive")
                      }}</span>
                    </ATag>
                  </ColabOneTooltip>
                  <ATag
                    v-if="isShareMode && item.protected_by_admin_share"
                    color="success"
                    class="co-comfy-meta-tag"
                    data-testid="comfy-output-admin-protected-tag"
                  >
                    <PhLock :size="11" aria-hidden="true" />
                    <span>{{ t("workflowShare.workAdminSharedBadge") }}</span>
                  </ATag>
                  <button
                    v-if="getOutputProvenanceBadges(item).length > 0"
                    type="button"
                    class="co-comfy-prov-toggle"
                    :class="{ 'is-open': isOutputProvenanceExpanded(item.id) }"
                    data-testid="comfy-output-provenance-toggle"
                    @click.stop="toggleOutputProvenance(item.id)"
                  >
                    <span
                      v-if="
                        !isOutputProvenanceExpanded(item.id) &&
                        getOutputProvenanceSummaryHint(item)
                      "
                      class="co-comfy-prov-hint"
                    >
                      {{ getOutputProvenanceSummaryHint(item) }}
                    </span>
                    <span>
                      {{
                        isOutputProvenanceExpanded(item.id)
                          ? t("outputProvenance.collapseBadges")
                          : t("outputProvenance.expandBadges")
                      }}
                    </span>
                    <PhCaretUp
                      v-if="isOutputProvenanceExpanded(item.id)"
                      :size="11"
                    />
                    <PhCaretDown v-else :size="11" />
                  </button>
                </div>

                <!-- Collapsible Provenance Badges & Config Reuse Drawer (Default Collapsed) -->
                <div
                  v-if="
                    isOutputProvenanceExpanded(item.id) &&
                    getOutputProvenanceBadges(item).length > 0
                  "
                  class="co-comfy-prov-drawer"
                  data-testid="comfy-output-provenance-drawer"
                  @click.stop
                >
                  <div class="co-comfy-prov-badges">
                    <span
                      v-for="badge in getOutputProvenanceBadges(item)"
                      :key="badge.key"
                      class="co-comfy-prov-badge"
                      :class="`is-${badge.kind}`"
                      :title="badge.tooltip || `${badge.label}: ${badge.value}`"
                    >
                      <span class="co-comfy-prov-k">{{ badge.label }}</span>
                      <span class="co-comfy-prov-v">
                        <ColabOneBrandIcon
                          v-if="resolveColabOneProvenanceBrand(badge)"
                          :name="resolveColabOneProvenanceBrand(badge)!"
                          :size="11"
                        />
                        <span>{{ badge.value }}</span>
                      </span>
                    </span>
                  </div>
                  <div
                    v-if="hasOutputReusableConfig(item)"
                    class="co-comfy-prov-actions"
                  >
                    <AButton
                      size="small"
                      type="link"
                      class="co-comfy-prov-action-btn"
                      data-testid="comfy-output-view-config-btn"
                      @click="openOutputConfigDetailForItem(item)"
                    >
                      <template #icon><PhSlidersHorizontal :size="12" /></template>
                      {{ t("outputProvenance.viewConfigDetailBtn") }}
                    </AButton>
                    <AButton
                      size="small"
                      type="link"
                      class="co-comfy-prov-action-btn"
                      :disabled="
                        isSubmittingAnyRun ||
                        hasUploadingField ||
                        (isShareMode && sharePaused)
                      "
                      data-testid="comfy-output-reuse-config-btn"
                      @click="
                        handleReuseOutputConfig(
                          item,
                          getOutputItemTitleInfo(item).compactTitle,
                        )
                      "
                    >
                      <template #icon><PhArrowsClockwise :size="12" /></template>
                      {{ t("outputProvenance.reuseConfigBtn") }}
                    </AButton>
                    <AButton
                      size="small"
                      type="link"
                      class="co-comfy-prov-action-btn"
                      data-testid="comfy-output-export-config-btn"
                      @click="
                        handleExportOutputConfig(
                          item,
                          getOutputItemTitleInfo(item).compactTitle,
                        )
                      "
                    >
                      <template #icon><PhExport :size="12" /></template>
                      {{ t("outputProvenance.exportConfigShort") }}
                    </AButton>
                    <AButton
                      size="small"
                      type="link"
                      class="co-comfy-prov-action-btn"
                      :disabled="isShareMode && sharePaused"
                      data-testid="comfy-output-save-preset-btn"
                      @click="
                        openSavePresetModal(
                          resolveColabOneOutputRunConfig(item),
                          getOutputItemTitleInfo(item).compactTitle,
                        )
                      "
                    >
                      <template #icon><PhBookmarkSimple :size="12" /></template>
                      {{ t("outputProvenance.savePresetShort") }}
                    </AButton>
                  </div>
                </div>

                <AAlert
                  v-if="failedOutputs[item.id]"
                  type="error"
                  class="co-comfy-output-error"
                  :message="formatOutputPreviewError(failedOutputs[item.id])"
                />

                <div class="co-comfy-output-actions">
                  <div class="co-comfy-action-primary">
                    <ColabOneTooltip
                      v-if="
                        group.drama &&
                        group.drama.kind !== 'intermediate' &&
                        item.kind === 'video'
                      "
                      title="打开逐集审片播放器"
                    >
                      <AButton
                        size="small"
                        type="primary"
                        ghost
                        class="co-comfy-primary-action-btn"
                        data-testid="comfy-drama-review-play-btn"
                        :disabled="!canLoadOutputAsset(item)"
                        @click="openDramaReviewForGroup(group, item.id)"
                      >
                        <template #icon>
                          <PhPlay :size="14" weight="fill" />
                        </template>
                        <span class="co-comfy-action-label">播放审片</span>
                      </AButton>
                    </ColabOneTooltip>
                    <ColabOneTooltip
                      v-if="!isShareMode || shareCanDownloadOutput"
                      :title="
                        !canLoadOutputAsset(item)
                          ? isShareMode
                            ? t('workflowShare.guestOfflineBannerTitle')
                            : t('comfy.exportLocalNeedDriveApiTooltip')
                          : t('comfy.exportLocal')
                      "
                    >
                      <AButton
                        size="small"
                        class="co-comfy-primary-action-btn"
                        :loading="!!exportingOutputs[item.id]"
                        :disabled="
                          !canLoadOutputAsset(item) ||
                          !!deletingOutputs[item.id] ||
                          isItemParentGroupBusy(item.id)
                        "
                        :aria-label="t('comfy.exportLocal')"
                        @click="exportOutput(item)"
                      >
                        <template #icon>
                          <PhDownloadSimple :size="14" />
                        </template>
                        <span class="co-comfy-action-label">{{
                          t("comfy.exportLocal")
                        }}</span>
                      </AButton>
                    </ColabOneTooltip>
                    <ColabOneTooltip
                      v-if="
                        !isShareMode &&
                        !(
                          group.drama &&
                          group.drama.kind !== 'intermediate' &&
                          item.kind === 'video'
                        )
                      "
                      :title="t('outputGallery.shareBtn')"
                    >
                      <AButton
                        size="small"
                        class="co-comfy-primary-action-btn"
                        data-testid="comfy-output-share-btn"
                        :aria-label="t('outputGallery.shareBtn')"
                        @click="openOutputShareForGroups([group.id])"
                      >
                        <template #icon><PhShareNetwork :size="14" /></template>
                        <span class="co-comfy-action-label">{{
                          t("outputGallery.shareBtn")
                        }}</span>
                      </AButton>
                    </ColabOneTooltip>
                  </div>

                  <div class="co-comfy-action-utils">
                    <ColabOneTooltip
                      v-if="
                        !isShareMode &&
                        group.drama &&
                        group.drama.kind !== 'intermediate' &&
                        item.kind === 'video'
                      "
                      :title="t('outputGallery.shareBtn')"
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn"
                        data-testid="comfy-output-share-btn"
                        :aria-label="t('outputGallery.shareBtn')"
                        @click="openOutputShareForGroups([group.id])"
                      >
                        <template #icon><PhShareNetwork :size="14" /></template>
                      </AButton>
                    </ColabOneTooltip>
                    <template v-if="isShareMode">
                      <ColabOneTooltip
                        v-if="isOutputExportedToDrive(item)"
                        :title="t('comfy.savedToHostDriveBtn')"
                      >
                        <span
                          role="img"
                          class="co-comfy-icon-badge is-saved"
                          data-testid="comfy-share-output-saved-host-drive"
                          :aria-label="t('comfy.savedToHostDriveBtn')"
                        >
                          <PhCloudCheck :size="14" aria-hidden="true" />
                          <span class="co-sr-only">{{
                            t("comfy.savedToHostDriveBtn")
                          }}</span>
                        </span>
                      </ColabOneTooltip>
                      <ColabOneTooltip
                        v-else-if="canSaveOutputToHostDrive(item)"
                        :title="t('comfy.saveToHostDriveBtn')"
                      >
                        <AButton
                          size="small"
                          class="co-comfy-icon-action-btn co-comfy-export-drive-btn"
                          :loading="!!exportingDriveOutputs[item.id]"
                          :disabled="
                            !canSaveOutputToHostDrive(item) ||
                            !!deletingOutputs[item.id] ||
                            isItemParentGroupBusy(item.id)
                          "
                          data-testid="comfy-share-output-save-host-drive"
                          @click="saveOutputToHostDrive(item)"
                        >
                          <template #icon>
                            <PhCloudArrowUp :size="14" />
                          </template>
                          <span class="co-sr-only">{{
                            t("comfy.saveToHostDriveBtn")
                          }}</span>
                        </AButton>
                      </ColabOneTooltip>
                    </template>

                    <ColabOneTooltip
                      v-else-if="
                        isOutputDriveBacked(item) ||
                        (!gpuReady && !isOutputLocalAPI(item))
                      "
                      :title="
                        getOutputDrivePath(item)
                          ? formatColabOneDrivePath(getOutputDrivePath(item))
                          : t('comfy.openOutputInDriveTooltip')
                      "
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn co-comfy-export-drive-btn is-exported"
                        data-testid="comfy-output-open-drive"
                        @click="openExternalURL(getOutputDriveOpenUrl(item))"
                      >
                        <template #icon>
                          <PhArrowSquareOut :size="14" />
                        </template>
                        <span class="co-sr-only">{{
                          t("comfy.openOutputInDrive")
                        }}</span>
                      </AButton>
                    </ColabOneTooltip>

                    <ColabOneTooltip
                      v-else
                      :title="
                        isOutputExportedToDrive(item)
                          ? t('comfy.exportDriveDoneTooltip', {
                              path: formatColabOneDrivePath(
                                getOutputDrivePath(item) ||
                                  `My Drive/${item.drive_mode === 'colab_drivefs' ? 'ColabOne_Drive_Mount' : 'ColabOne_Drive'}/outputs/${item.filename}`,
                              ),
                            })
                          : state.setup.drive ||
                              (isOutputLocalAPI(item) &&
                                driveOutputsCanDirectRead)
                            ? t('comfy.exportDriveReadyTooltipFolder', {
                                folder: activeDriveFolderName,
                              })
                            : t('comfy.exportDriveSetupTooltip')
                      "
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn co-comfy-export-drive-btn"
                        :class="{
                          'is-exported': isOutputExportedToDrive(item),
                        }"
                        :loading="!!exportingDriveOutputs[item.id]"
                        :disabled="
                          (!gpuReady && !isOutputLocalAPI(item)) ||
                          !!deletingOutputs[item.id] ||
                          isItemParentGroupBusy(item.id)
                        "
                        data-testid="comfy-output-export-drive"
                        @click="exportOutputToDrive(item)"
                      >
                        <template #icon>
                          <PhCloudCheck
                            v-if="isOutputExportedToDrive(item)"
                            :size="14"
                          />
                          <PhCloudArrowUp v-else :size="14" />
                        </template>
                        <span class="co-sr-only">{{
                          isOutputExportedToDrive(item)
                            ? t("comfy.exportedToDrive")
                            : t("comfy.exportDrive")
                        }}</span>
                      </AButton>
                    </ColabOneTooltip>

                    <APopconfirm
                      :open="deleteConfirmOutputId === item.id"
                      :title="t('comfy.deleteOutputTitle')"
                      :description="
                        !isShareMode &&
                        !isOutputLocalAPI(item) &&
                        (isOutputDriveBacked(item) || !gpuReady)
                          ? isOutputMountModeDriveOnly(item)
                            ? t('comfy.deleteDriveMountOutputDesc', {
                                name: item.filename,
                              })
                            : t('comfy.deleteDriveOutputDesc', {
                                name: item.filename,
                              })
                          : t('comfy.deleteOutputDesc', { name: item.filename })
                      "
                      :ok-text="t('common.confirmDelete')"
                      :cancel-text="t('common.cancel')"
                      :disabled="
                        !canDeleteOutputItem(item) ||
                        !!exportingOutputs[item.id] ||
                        !!exportingDriveOutputs[item.id] ||
                        !!deletingOutputs[item.id] ||
                        isItemParentGroupBusy(item.id)
                      "
                      :ok-button-props="{ danger: true }"
                      placement="topRight"
                      @open-change="
                        (open) => {
                          if (open) {
                            deleteConfirmOutputId = item.id;
                          } else if (deleteConfirmOutputId === item.id) {
                            deleteConfirmOutputId = '';
                          }
                        }
                      "
                      @confirm="
                        deleteConfirmOutputId = '';
                        deleteOutput(item);
                      "
                    >
                      <span class="co-popconfirm-anchor">
                        <ColabOneTooltip
                          :title="t('comfy.deleteOutputAria')"
                          :disabled="deleteConfirmOutputId === item.id"
                        >
                          <AButton
                            size="small"
                            danger
                            class="co-comfy-icon-action-btn co-comfy-output-delete-btn"
                            :loading="!!deletingOutputs[item.id]"
                            :disabled="
                              !canDeleteOutputItem(item) ||
                              !!exportingOutputs[item.id] ||
                              !!exportingDriveOutputs[item.id] ||
                              isItemParentGroupBusy(item.id)
                            "
                            :aria-label="t('comfy.deleteOutputAria')"
                          >
                            <template #icon>
                              <PhTrash :size="14" />
                            </template>
                          </AButton>
                        </ColabOneTooltip>
                      </span>
                    </APopconfirm>
                  </div>
                </div>
              </div>
            </article>
          </template>
        </div>

        <!-- Compact Scannable List View -->
        <div
          v-else
          class="co-comfy-output-list co-sk-reveal"
          data-testid="comfy-outputs-list-view"
        >
          <!-- Active Workflow Generating Banner Row (List View) -->
          <div
            v-if="showGeneratingCardInOutputs"
            class="co-comfy-output-generating co-comfy-list-generating-row"
            role="status"
            aria-busy="true"
          >
            <div class="co-comfy-list-gen-head">
              <div class="co-comfy-list-gen-title">
                <PhSparkle
                  :size="15"
                  weight="duotone"
                  class="co-comfy-gen-sparkle"
                  aria-hidden="true"
                />
                <strong>{{ runningWorkflowName }}</strong>
                <ATag color="processing" class="co-comfy-status-tag">
                  <ABadge status="processing" />
                  <span>
                    {{
                      comfyRunTask
                        ? `${t("comfy.tagQueueRunning")} · ${comfyTaskPercent}%`
                        : t("common.submitting")
                    }}
                  </span>
                </ATag>
              </div>
              <div class="co-comfy-list-gen-metrics">
                <ATag
                  v-if="comfyTaskElapsedText"
                  class="co-comfy-meta-tag co-comfy-elapsed-tag"
                  data-testid="comfy-gen-elapsed"
                >
                  <PhClock :size="12" aria-hidden="true" />
                  <span>{{
                    t("task.elapsedLive", { duration: comfyTaskElapsedText })
                  }}</span>
                </ATag>
                <ATag
                  v-if="!isShareMode && comfyTaskLiveCuText"
                  class="co-comfy-meta-tag co-comfy-cu-tag"
                  data-testid="comfy-gen-cu"
                >
                  <PhCoins :size="12" weight="duotone" aria-hidden="true" />
                  <span class="co-comfy-mono">{{ comfyTaskLiveCuText }}</span>
                </ATag>
              </div>
            </div>
            <p v-if="comfyRunTask?.message" class="co-comfy-gen-message">
              {{ tb(comfyRunTask.message) }}
            </p>
            <div class="co-comfy-list-gen-track" aria-hidden="true">
              <span
                class="co-comfy-list-gen-fill"
                :style="{ width: `${Math.max(8, comfyTaskPercent)}%` }"
              />
            </div>
          </div>

          <!-- Compact Collapsible Waiting Queue Strip (List View) -->
          <div
            v-if="visibleQueuedWorkflowTasksInOutputs.length > 0"
            class="co-comfy-outputs-queue-strip"
            data-testid="comfy-outputs-queue-strip"
          >
            <button
              type="button"
              class="co-comfy-queue-strip-toggle"
              :aria-expanded="outputsQueueStripExpanded"
              data-testid="comfy-outputs-queue-strip-toggle"
              @click="outputsQueueStripExpanded = !outputsQueueStripExpanded"
            >
              <span class="co-comfy-queue-strip-title">
                <PhQueue :size="15" weight="duotone" aria-hidden="true" />
                <span>{{
                  t("comfy.queuePendingStripTitle", {
                    count: visibleQueuedWorkflowTasksInOutputs.length,
                  })
                }}</span>
              </span>
              <span class="co-comfy-queue-strip-action">
                <span>{{
                  outputsQueueStripExpanded
                    ? t("comfy.queueCollapse")
                    : t("comfy.queueExpand")
                }}</span>
                <PhCaretUp
                  v-if="outputsQueueStripExpanded"
                  :size="12"
                  weight="bold"
                />
                <PhCaretDown v-else :size="12" weight="bold" />
              </span>
            </button>
            <div
              v-if="outputsQueueStripExpanded"
              class="co-comfy-queue-strip-body"
            >
              <ColabOneWorkflowQueuePanel
                :running-task="comfyRunTask"
                :queued-tasks="visibleQueuedWorkflowTasksInOutputs"
                :workflows="workflows"
                :limit="workflowQueueLimit"
                :global-pending-count="
                  isOutputsWorkflowFiltered
                    ? visibleQueuedWorkflowTasksInOutputs.length
                    : workflowQueuePendingCount
                "
                :is-share-mode="isShareMode"
                :has-other-running-workflow="
                  workflowQueueView.hasOtherRunningWorkflow
                "
                :cancelling-task-id="cancellingTaskId"
                :clearing-queue="clearingQueue"
                :allow-clear-all="allowOutputsQueueClearAll"
                :show-running-section="false"
                :compact="true"
                @cancel-task="cancelTaskById"
                @clear-queue="clearWaitingQueue"
              />
            </div>
          </div>

          <div
            v-if="
              displayedGroupedOutputs.length === 0 && hasActiveOutputsLocalFilter
            "
            class="co-comfy-gallery-empty-wrap"
            data-testid="comfy-outputs-filtered-empty-state"
          >
            <AEmpty :description="t('comfy.emptyFilteredOutputs')">
              <template #image>
                <div class="co-comfy-empty-emblem">
                  <PhMagnifyingGlass :size="28" />
                </div>
              </template>
              <p class="co-comfy-empty-copy">
                {{ t("comfy.emptyFilteredOutputsDesc") }}
              </p>
              <AButton
                size="small"
                data-testid="comfy-outputs-local-filter-empty-reset"
                @click="resetOutputsLocalFilters"
              >
                {{ t("comfy.outputsLocalFilterResetBtn") }}
              </AButton>
            </AEmpty>
          </div>

          <div
            v-else-if="displayedGroupedOutputs.length > 0"
            class="co-comfy-output-list-table"
            role="table"
            :aria-label="t('comfy.outputsDrawerAria')"
          >
            <div
              class="co-comfy-output-list-head"
              :class="{
                'has-select': !isShareMode && outputMultiSelectMode,
                'is-share-mode': isShareMode,
              }"
              role="row"
            >
              <div
                v-if="!isShareMode && outputMultiSelectMode"
                class="co-comfy-list-col-select"
                role="columnheader"
              />
              <div class="co-comfy-list-col-work" role="columnheader">
                <button
                  type="button"
                  class="co-comfy-list-sort-btn"
                  :class="{ 'is-active': outputsSortState.field === 'name' }"
                  data-testid="comfy-outputs-col-sort-name"
                  @click="handleOutputsColumnSort('name')"
                >
                  <span>{{ t("comfy.outputsColWork") }}</span>
                  <PhCaretUp
                    v-if="
                      outputsSortState.field === 'name' &&
                      outputsSortState.direction === 'asc'
                    "
                    :size="11"
                    weight="bold"
                  />
                  <PhCaretDown
                    v-else-if="
                      outputsSortState.field === 'name' &&
                      outputsSortState.direction === 'desc'
                    "
                    :size="11"
                    weight="bold"
                  />
                  <PhCaretUpDown v-else :size="11" class="co-comfy-sort-idle" />
                </button>
              </div>
              <div class="co-comfy-list-col-type" role="columnheader">
                {{ t("comfy.outputsColType") }}
              </div>
              <div class="co-comfy-list-col-size" role="columnheader">
                <button
                  type="button"
                  class="co-comfy-list-sort-btn is-align-right"
                  :class="{ 'is-active': outputsSortState.field === 'size' }"
                  data-testid="comfy-outputs-col-sort-size"
                  @click="handleOutputsColumnSort('size')"
                >
                  <span>{{ t("comfy.outputsColSize") }}</span>
                  <PhCaretUp
                    v-if="
                      outputsSortState.field === 'size' &&
                      outputsSortState.direction === 'asc'
                    "
                    :size="11"
                    weight="bold"
                  />
                  <PhCaretDown
                    v-else-if="
                      outputsSortState.field === 'size' &&
                      outputsSortState.direction === 'desc'
                    "
                    :size="11"
                    weight="bold"
                  />
                  <PhCaretUpDown v-else :size="11" class="co-comfy-sort-idle" />
                </button>
              </div>
              <div class="co-comfy-list-col-elapsed" role="columnheader">
                <button
                  type="button"
                  class="co-comfy-list-sort-btn is-align-right"
                  :class="{ 'is-active': outputsSortState.field === 'elapsed' }"
                  data-testid="comfy-outputs-col-sort-elapsed"
                  @click="handleOutputsColumnSort('elapsed')"
                >
                  <span>{{ t("comfy.outputsColElapsed") }}</span>
                  <PhCaretUp
                    v-if="
                      outputsSortState.field === 'elapsed' &&
                      outputsSortState.direction === 'asc'
                    "
                    :size="11"
                    weight="bold"
                  />
                  <PhCaretDown
                    v-else-if="
                      outputsSortState.field === 'elapsed' &&
                      outputsSortState.direction === 'desc'
                    "
                    :size="11"
                    weight="bold"
                  />
                  <PhCaretUpDown v-else :size="11" class="co-comfy-sort-idle" />
                </button>
              </div>
              <div
                v-if="!isShareMode"
                class="co-comfy-list-col-cu"
                role="columnheader"
              >
                <button
                  type="button"
                  class="co-comfy-list-sort-btn is-align-right"
                  :class="{ 'is-active': outputsSortState.field === 'cu' }"
                  data-testid="comfy-outputs-col-sort-cu"
                  @click="handleOutputsColumnSort('cu')"
                >
                  <span>{{ t("comfy.outputsColCu") }}</span>
                  <PhCaretUp
                    v-if="
                      outputsSortState.field === 'cu' &&
                      outputsSortState.direction === 'asc'
                    "
                    :size="11"
                    weight="bold"
                  />
                  <PhCaretDown
                    v-else-if="
                      outputsSortState.field === 'cu' &&
                      outputsSortState.direction === 'desc'
                    "
                    :size="11"
                    weight="bold"
                  />
                  <PhCaretUpDown v-else :size="11" class="co-comfy-sort-idle" />
                </button>
              </div>
              <div class="co-comfy-list-col-source" role="columnheader">
                {{ t("comfy.outputsColSource") }}
              </div>
              <div class="co-comfy-list-col-time" role="columnheader">
                <button
                  type="button"
                  class="co-comfy-list-sort-btn is-align-right"
                  :class="{
                    'is-active': outputsSortState.field === 'createdAt',
                  }"
                  data-testid="comfy-outputs-col-sort-createdAt"
                  @click="handleOutputsColumnSort('createdAt')"
                >
                  <span>{{ t("comfy.outputsColCreatedAt") }}</span>
                  <PhCaretUp
                    v-if="
                      outputsSortState.field === 'createdAt' &&
                      outputsSortState.direction === 'asc'
                    "
                    :size="11"
                    weight="bold"
                  />
                  <PhCaretDown
                    v-else-if="
                      outputsSortState.field === 'createdAt' &&
                      outputsSortState.direction === 'desc'
                    "
                    :size="11"
                    weight="bold"
                  />
                  <PhCaretUpDown v-else :size="11" class="co-comfy-sort-idle" />
                </button>
              </div>
              <div class="co-comfy-list-col-actions" role="columnheader">
                {{ t("comfy.outputsColActions") }}
              </div>
            </div>

            <article
              v-for="{ group, primaryItem } in displayedOutputListRows"
              :key="group.id"
              :ref="(el) => registerOutputCardEl(group.id, el)"
              :data-output-group-id="group.id"
              class="co-comfy-output-list-row"
              :class="{
                'is-selectable': outputMultiSelectMode,
                'is-selected': selectedOutputGroupIdSet.has(group.id),
                'is-unread': isOutputGroupUnread(group),
                'is-album': group.isAlbum,
              }"
              role="row"
              data-testid="comfy-output-list-row"
              @click="
                outputMultiSelectMode
                  ? toggleOutputGroupSelection(group.id, $event)
                  : undefined
              "
            >
              <div
                class="co-comfy-output-list-main"
                :class="{
                  'has-select': !isShareMode && outputMultiSelectMode,
                  'is-share-mode': isShareMode,
                }"
              >
                <div
                  v-if="!isShareMode && outputMultiSelectMode"
                  class="co-comfy-list-col-select"
                  role="cell"
                  @click.stop
                >
                  <ACheckbox
                    :checked="selectedOutputGroupIdSet.has(group.id)"
                    @change="(e) => toggleOutputGroupSelection(group.id, e)"
                  />
                </div>

                <!-- Col 1: Unread Dot + Thumb + Title + Filename/Summary -->
                <div class="co-comfy-list-col-work" role="cell">
                  <ColabOneTooltip
                    :title="
                      isOutputGroupUnread(group)
                        ? t('outputProvenance.unreadDotTooltip')
                        : t('outputProvenance.readDotTooltip')
                    "
                  >
                    <button
                      type="button"
                      class="co-comfy-read-dot-btn"
                      :class="
                        isOutputGroupUnread(group) ? 'is-unread' : 'is-read'
                      "
                      :aria-label="
                        isOutputGroupUnread(group)
                          ? t('outputProvenance.unreadDotTooltip')
                          : t('outputProvenance.readDotTooltip')
                      "
                      :aria-pressed="!isOutputGroupUnread(group)"
                      data-testid="comfy-output-read-dot"
                      @click.stop="
                        group.isAlbum
                          ? toggleOutputGroupRead(group)
                          : primaryItem && toggleOutputItemRead(primaryItem)
                      "
                    >
                      <span class="co-comfy-read-dot" aria-hidden="true" />
                    </button>
                  </ColabOneTooltip>

                  <button
                    type="button"
                    class="co-comfy-list-thumb"
                    :aria-label="
                      group.isAlbum
                        ? t('outputGallery.openAlbum')
                        : t('comfy.outputsPreviewBtn')
                    "
                    @click.stop="openOutputListRowPreview(group, $event)"
                  >
                    <img
                      v-if="
                        getOutputListRowCoverItem(group)?.kind === 'image' &&
                        getOutputPreviewSrc(getOutputListRowCoverItem(group)!)
                      "
                      :src="getOutputPreviewSrc(getOutputListRowCoverItem(group)!)"
                      :alt="getOutputListRowCoverItem(group)!.filename"
                      class="co-sk-reveal"
                      @load="onOutputMediaReady(getOutputListRowCoverItem(group)!)"
                      @error="onOutputMediaError(getOutputListRowCoverItem(group)!)"
                    />
                    <ColabOneSkeleton
                      v-else-if="
                        getOutputListRowCoverItem(group) &&
                        fetchingOutputs[getOutputListRowCoverItem(group)!.id]
                      "
                      width="100%"
                      height="100%"
                      :radius="0"
                      variant="rect"
                      tone="subtle"
                    />
                    <PhVideoCamera
                      v-else-if="
                        getOutputListRowCoverItem(group)?.kind === 'video'
                      "
                      :size="18"
                      weight="duotone"
                    />
                    <PhWaveform
                      v-else-if="
                        getOutputListRowCoverItem(group)?.kind === 'audio'
                      "
                      :size="18"
                      weight="duotone"
                    />
                    <PhClosedCaptioning
                      v-else-if="
                        getOutputListRowCoverItem(group)?.kind === 'subtitle'
                      "
                      :size="18"
                      weight="duotone"
                    />
                    <ColabOneBrandIcon
                      v-else-if="
                        getOutputListRowCoverItem(group) &&
                        !canLoadOutputAsset(getOutputListRowCoverItem(group)!) &&
                        !isShareMode
                      "
                      name="google-drive"
                      :size="17"
                    />
                    <PhWifiSlash
                      v-else-if="
                        getOutputListRowCoverItem(group) &&
                        !canLoadOutputAsset(getOutputListRowCoverItem(group)!) &&
                        isShareMode
                      "
                      :size="17"
                      weight="duotone"
                    />
                    <PhImage v-else :size="18" weight="duotone" />

                    <span
                      v-if="group.isAlbum"
                      class="co-comfy-list-thumb-count co-comfy-mono"
                    >
                      {{ group.items.length }}
                    </span>
                  </button>

                  <div class="co-comfy-list-work-info">
                    <div class="co-comfy-list-title-line">
                      <ColabOneTooltip
                        :title="getOutputListRowTitleInfo(group).fullTooltip"
                      >
                        <button
                          type="button"
                          class="co-comfy-list-title-btn"
                          data-testid="comfy-output-smart-title"
                          @click.stop="openOutputListRowPreview(group, $event)"
                        >
                          {{ getOutputListRowTitleInfo(group).compactTitle }}
                        </button>
                      </ColabOneTooltip>
                      <button
                        v-if="group.drama && group.drama.kind !== 'intermediate'"
                        type="button"
                        class="co-drama-list-review-badge"
                        :class="'is-' + getDramaGroupReviewState(group)"
                        title="点击切换审片状态"
                        @click.stop="
                          setDramaGroupReviewState(
                            group,
                            getDramaGroupReviewState(group) === 'pending'
                              ? 'approved'
                              : getDramaGroupReviewState(group) === 'approved'
                                ? 'needs_revision'
                                : 'pending',
                          )
                        "
                      >
                        {{
                          formatColabOneDramaReviewLabel(
                            getDramaGroupReviewState(group),
                          )
                        }}
                      </button>
                    </div>

                    <div class="co-comfy-list-subline">
                      <ColabOneTooltip
                        v-if="primaryItem?.filename"
                        :title="primaryItem.filename"
                      >
                        <span class="co-comfy-mono co-comfy-list-filename">
                          {{ primaryItem.filename }}
                        </span>
                      </ColabOneTooltip>
                    </div>
                    <p
                      v-if="getOutputListRowTaskSummary(group)"
                      class="co-comfy-list-summary"
                      :title="getOutputListRowTaskSummary(group)"
                      data-testid="comfy-output-task-summary"
                    >
                      {{ getOutputListRowTaskSummary(group) }}
                    </p>

                    <!-- Medium-width inline source pills (shown when Source column collapses) -->
                    <div class="co-comfy-list-inline-source" @click.stop>
                      <ATag
                        v-if="
                          !isShareMode &&
                          (isGroupFullyExportedToDrive(group) ||
                            group.anyDriveSynced)
                        "
                        :color="
                          isGroupFullyExportedToDrive(group) ? 'success' : 'blue'
                        "
                        class="co-comfy-list-mini-tag"
                      >
                        <ColabOneBrandIcon name="google-drive" :size="11" />
                        <span>{{
                          isGroupFullyExportedToDrive(group)
                            ? t("comfy.outputTagSavedInDrive")
                            : t("comfy.outputTagSyncedInDrive")
                        }}</span>
                      </ATag>
                      <ATag
                        v-if="!isShareMode && isGroupShared(group)"
                        color="purple"
                        class="co-comfy-list-mini-tag"
                      >
                        <PhShareNetwork :size="10" aria-hidden="true" />
                        <span>{{ t("comfy.outputTagShared") }}</span>
                      </ATag>
                      <ATag
                        v-if="isGroupProtectedByAdminShare(group)"
                        color="success"
                        class="co-comfy-list-mini-tag"
                      >
                        <PhLock :size="10" aria-hidden="true" />
                        <span>{{ t("workflowShare.workAdminSharedBadge") }}</span>
                      </ATag>
                      <button
                        v-if="
                          primaryItem &&
                          getOutputProvenanceBadges(
                            primaryItem,
                            group.isAlbum ? group.totalElapsed : undefined,
                          ).length > 0
                        "
                        type="button"
                        class="co-comfy-prov-toggle co-comfy-list-prov-toggle"
                        :class="{
                          'is-open': isOutputProvenanceExpanded(
                            getOutputListRowProvenanceKey(group),
                          ),
                        }"
                        @click.stop="
                          toggleOutputProvenance(
                            getOutputListRowProvenanceKey(group),
                          )
                        "
                      >
                        <span
                          v-if="getOutputListRowProvenanceHint(group)"
                          class="co-comfy-prov-hint"
                        >
                          {{ getOutputListRowProvenanceHint(group) }}
                        </span>
                        <span v-else>{{ t("outputProvenance.expandBadges") }}</span>
                        <PhCaretUp
                          v-if="
                            isOutputProvenanceExpanded(
                              getOutputListRowProvenanceKey(group),
                            )
                          "
                          :size="10"
                        />
                        <PhCaretDown v-else :size="10" />
                      </button>
                    </div>
                  </div>
                </div>

                <!-- Col 2: Type -->
                <div class="co-comfy-list-col-type" role="cell">
                  <ATag
                    v-if="group.isAlbum"
                    color="blue"
                    class="co-comfy-list-type-tag"
                  >
                    {{
                      group.hasVideo || group.hasAudio
                        ? t("outputGallery.albumMixedTag", {
                            count: group.items.length,
                          })
                        : t("outputGallery.albumTag", {
                            count: group.items.length,
                          })
                    }}
                  </ATag>
                  <ATag
                    v-else-if="primaryItem"
                    :color="outputKindColor(primaryItem.kind)"
                    class="co-comfy-list-type-tag"
                  >
                    {{ outputKindLabel(primaryItem.kind) }}
                  </ATag>
                </div>

                <!-- Col 3: Size -->
                <div
                  class="co-comfy-list-col-size co-comfy-mono"
                  role="cell"
                  data-testid="comfy-output-size"
                  :title="formatOutputSize(getOutputListRowSize(group))"
                >
                  <span class="co-comfy-list-cell-truncate">
                    {{ formatOutputSize(getOutputListRowSize(group)) }}
                  </span>
                </div>

                <!-- Col 4: Elapsed -->
                <div
                  class="co-comfy-list-col-elapsed co-comfy-mono"
                  role="cell"
                  data-testid="comfy-output-elapsed"
                  :title="
                    Number.isFinite(getOutputListRowElapsed(group)) &&
                    getOutputListRowElapsed(group) > 0
                      ? formatOutputElapsed(getOutputListRowElapsed(group))
                      : ''
                  "
                >
                  <span
                    v-if="
                      Number.isFinite(getOutputListRowElapsed(group)) &&
                      getOutputListRowElapsed(group) > 0
                    "
                    class="co-comfy-list-cell-truncate"
                  >
                    {{ formatOutputElapsed(getOutputListRowElapsed(group)) }}
                  </span>
                  <span v-else class="co-comfy-list-muted-dash">-</span>
                </div>

                <!-- Col 5: CU (host mode only) -->
                <div
                  v-if="!isShareMode"
                  class="co-comfy-list-col-cu"
                  role="cell"
                >
                  <ColabOneTooltip
                    v-if="getOutputListRowCUBadge(group)"
                    :title="getOutputListRowCUTooltip(group)"
                  >
                    <span
                      class="co-comfy-list-cu-pill co-comfy-mono"
                      data-testid="comfy-output-cu"
                    >
                      <PhCoins :size="11" weight="duotone" aria-hidden="true" />
                      <span>{{ getOutputListRowCUBadge(group) }}</span>
                    </span>
                  </ColabOneTooltip>
                  <span v-else class="co-comfy-list-muted-dash">-</span>
                </div>

                <!-- Col 6: Source & Status (Drive + GPU/Config Provenance) -->
                <div
                  class="co-comfy-list-col-source"
                  role="cell"
                  @click.stop
                >
                  <ColabOneTooltip
                    v-if="
                      !isShareMode &&
                      (isGroupFullyExportedToDrive(group) ||
                        group.anyDriveSynced)
                    "
                    :title="
                      getGroupDrivePath(group)
                        ? formatColabOneDrivePath(getGroupDrivePath(group))
                        : t('comfy.outputDriveSyncedTooltipFolder', {
                            folder: group.items.some(
                              (x) => x.drive_mode === 'colab_drivefs',
                            )
                              ? 'ColabOne_Drive_Mount'
                              : activeDriveFolderName,
                          })
                    "
                  >
                    <ATag
                      :color="
                        isGroupFullyExportedToDrive(group) ? 'success' : 'blue'
                      "
                      class="co-comfy-list-mini-tag"
                      data-testid="comfy-output-drive-tag"
                    >
                      <ColabOneBrandIcon name="google-drive" :size="11" />
                      <span>{{
                        isGroupFullyExportedToDrive(group)
                          ? t("comfy.outputTagSavedInDrive")
                          : t("comfy.outputTagSyncedInDrive")
                      }}</span>
                    </ATag>
                  </ColabOneTooltip>
                  <ColabOneTooltip
                    v-if="!isShareMode && isGroupShared(group)"
                    :title="getGroupShareTooltip(group)"
                  >
                    <ATag
                      color="purple"
                      class="co-comfy-list-mini-tag"
                      data-testid="comfy-output-shared-tag"
                    >
                      <PhShareNetwork :size="10" aria-hidden="true" />
                      <span>{{ t("comfy.outputTagShared") }}</span>
                    </ATag>
                  </ColabOneTooltip>
                  <ATag
                    v-if="isGroupProtectedByAdminShare(group)"
                    color="success"
                    class="co-comfy-list-mini-tag"
                    data-testid="comfy-output-admin-protected-tag"
                  >
                    <PhLock :size="10" aria-hidden="true" />
                    <span>{{ t("workflowShare.workAdminSharedBadge") }}</span>
                  </ATag>
                  <button
                    v-if="
                      primaryItem &&
                      getOutputProvenanceBadges(
                        primaryItem,
                        group.isAlbum ? group.totalElapsed : undefined,
                      ).length > 0
                    "
                    type="button"
                    class="co-comfy-prov-toggle co-comfy-list-prov-toggle"
                    :class="{
                      'is-open': isOutputProvenanceExpanded(
                        getOutputListRowProvenanceKey(group),
                      ),
                    }"
                    data-testid="comfy-output-provenance-toggle"
                    @click.stop="
                      toggleOutputProvenance(
                        getOutputListRowProvenanceKey(group),
                      )
                    "
                  >
                    <span
                      v-if="getOutputListRowProvenanceHint(group)"
                      class="co-comfy-prov-hint"
                    >
                      {{ getOutputListRowProvenanceHint(group) }}
                    </span>
                    <span v-else>{{ t("outputProvenance.expandBadges") }}</span>
                    <PhCaretUp
                      v-if="
                        isOutputProvenanceExpanded(
                          getOutputListRowProvenanceKey(group),
                        )
                      "
                      :size="10"
                    />
                    <PhCaretDown v-else :size="10" />
                  </button>
                  <span
                    v-else-if="
                      !isGroupFullyExportedToDrive(group) &&
                      !group.anyDriveSynced &&
                      !isGroupShared(group) &&
                      !isGroupProtectedByAdminShare(group)
                    "
                    class="co-comfy-list-local-label"
                  >
                    {{ t("comfy.outputsListLocalOnly") }}
                  </span>
                </div>

                <!-- Col 7: Created At -->
                <div class="co-comfy-list-col-time" role="cell">
                  <ColabOneTooltip
                    v-if="formatOutputCreatedAtParts(group.createdAt)"
                    :title="formatOutputCreatedAtTooltip(group.createdAt)"
                  >
                    <time
                      class="co-comfy-list-time-stack co-comfy-mono"
                      :datetime="formatOutputCreatedAtISO(group.createdAt)"
                      data-testid="comfy-output-created-at"
                    >
                      <span class="co-comfy-list-time-date">{{
                        formatOutputCreatedAtParts(group.createdAt)!.date
                      }}</span>
                      <span class="co-comfy-list-time-sep" aria-hidden="true">{{
                        " "
                      }}</span>
                      <span class="co-comfy-list-time-clock">{{
                        formatOutputCreatedAtParts(group.createdAt)!.time
                      }}</span>
                    </time>
                  </ColabOneTooltip>
                  <span v-else class="co-comfy-list-muted-dash">-</span>
                </div>

                <!-- Col 8: Actions -->
                <div
                  class="co-comfy-list-col-actions"
                  role="cell"
                  @click.stop
                >
                  <ColabOneTooltip
                    :title="
                      group.isAlbum
                        ? t('outputGallery.openAlbum')
                        : t('comfy.outputsPreviewBtn')
                    "
                  >
                    <AButton
                      size="small"
                      class="co-comfy-icon-action-btn"
                      :aria-label="
                        group.isAlbum
                          ? t('outputGallery.openAlbum')
                          : t('comfy.outputsPreviewBtn')
                      "
                      data-testid="comfy-output-list-preview-btn"
                      @click="openOutputListRowPreview(group, $event)"
                    >
                      <template #icon>
                        <PhImages v-if="group.isAlbum" :size="14" />
                        <PhPlay
                          v-else-if="
                            primaryItem?.kind === 'video' ||
                            primaryItem?.kind === 'audio'
                          "
                          :size="14"
                        />
                        <PhEye v-else :size="14" />
                      </template>
                    </AButton>
                  </ColabOneTooltip>

                  <!-- Export Local / Album ZIP -->
                  <template v-if="group.isAlbum">
                    <ColabOneTooltip
                      v-if="!isShareMode || shareCanDownloadOutput"
                      :title="t('outputGallery.exportAlbumZip')"
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn"
                        :loading="!!exportingAlbumZips[group.id]"
                        :disabled="
                          !canLoadAnyInGroup(group) ||
                          !!deletingAlbums[group.id] ||
                          isAnyGroupItemBusy(group)
                        "
                        :aria-label="t('outputGallery.exportAlbumZip')"
                        data-testid="comfy-album-export-zip-btn"
                        @click="exportAlbumZip(group)"
                      >
                        <template #icon><PhFileArchive :size="14" /></template>
                      </AButton>
                    </ColabOneTooltip>
                  </template>
                  <template v-else-if="primaryItem">
                    <ColabOneTooltip
                      v-if="!isShareMode || shareCanDownloadOutput"
                      :title="
                        !canLoadOutputAsset(primaryItem)
                          ? isShareMode
                            ? t('workflowShare.guestOfflineBannerTitle')
                            : t('comfy.exportLocalNeedDriveApiTooltip')
                          : t('comfy.exportLocal')
                      "
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn"
                        :loading="!!exportingOutputs[primaryItem.id]"
                        :disabled="
                          !canLoadOutputAsset(primaryItem) ||
                          !!deletingOutputs[primaryItem.id] ||
                          isItemParentGroupBusy(primaryItem.id)
                        "
                        :aria-label="t('comfy.exportLocal')"
                        @click="exportOutput(primaryItem)"
                      >
                        <template #icon>
                          <PhDownloadSimple :size="14" />
                        </template>
                      </AButton>
                    </ColabOneTooltip>
                  </template>

                  <!-- Share (Host only) -->
                  <ColabOneTooltip
                    v-if="!isShareMode"
                    :title="t('outputGallery.shareBtn')"
                  >
                    <AButton
                      size="small"
                      class="co-comfy-icon-action-btn"
                      :aria-label="t('outputGallery.shareBtn')"
                      data-testid="comfy-output-share-btn"
                      @click="openOutputShareForGroups([group.id])"
                    >
                      <template #icon><PhShareNetwork :size="14" /></template>
                    </AButton>
                  </ColabOneTooltip>

                  <!-- Drive Action (Album vs Single, Host vs Share) -->
                  <template v-if="group.isAlbum">
                    <template v-if="isShareMode">
                      <ColabOneTooltip
                        v-if="isGroupFullyExportedToDrive(group)"
                        :title="t('comfy.savedToHostDriveBtn')"
                      >
                        <span
                          role="img"
                          class="co-comfy-icon-badge is-saved"
                          data-testid="comfy-share-output-saved-host-drive"
                          :aria-label="t('comfy.savedToHostDriveBtn')"
                        >
                          <PhCloudCheck :size="14" aria-hidden="true" />
                        </span>
                      </ColabOneTooltip>
                      <ColabOneTooltip
                        v-else-if="canSaveAlbumToHostDrive(group)"
                        :title="t('comfy.saveToHostDriveBtn')"
                      >
                        <AButton
                          size="small"
                          class="co-comfy-icon-action-btn co-comfy-export-drive-btn"
                          :loading="!!exportingAlbumDrives[group.id]"
                          :disabled="
                            !canSaveAlbumToHostDrive(group) ||
                            !!deletingAlbums[group.id] ||
                            isAnyGroupItemBusy(group)
                          "
                          data-testid="comfy-share-output-save-host-drive"
                          @click="saveAlbumToHostDrive(group)"
                        >
                          <template #icon><PhCloudArrowUp :size="14" /></template>
                        </AButton>
                      </ColabOneTooltip>
                    </template>
                    <ColabOneTooltip
                      v-else-if="
                        isGroupAllDriveBacked(group) ||
                        (!gpuReady && !isGroupAllLocalAPI(group))
                      "
                      :title="
                        getGroupDrivePath(group)
                          ? formatColabOneDrivePath(getGroupDrivePath(group))
                          : t('comfy.openOutputInDriveTooltip')
                      "
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn co-comfy-export-drive-btn is-exported"
                        :aria-label="t('comfy.openOutputInDrive')"
                        data-testid="comfy-output-open-drive"
                        @click="openExternalURL(getGroupDriveOpenUrl(group))"
                      >
                        <template #icon><PhArrowSquareOut :size="14" /></template>
                      </AButton>
                    </ColabOneTooltip>
                    <ColabOneTooltip
                      v-else
                      :title="
                        isGroupFullyExportedToDrive(group)
                          ? t('comfy.exportedToDrive')
                          : state.setup.drive ||
                              (isGroupAllLocalAPI(group) &&
                                driveOutputsCanDirectRead)
                            ? t('outputGallery.exportAlbumDrive')
                            : t('comfy.exportDriveSetupTooltip')
                      "
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn co-comfy-export-drive-btn"
                        :class="{
                          'is-exported': isGroupFullyExportedToDrive(group),
                        }"
                        :loading="!!exportingAlbumDrives[group.id]"
                        :disabled="
                          (!gpuReady && !isGroupAllLocalAPI(group)) ||
                          isGroupFullyExportedToDrive(group) ||
                          !!deletingAlbums[group.id] ||
                          isAnyGroupItemBusy(group)
                        "
                        data-testid="comfy-output-export-drive"
                        @click="exportAlbumToDrive(group)"
                      >
                        <template #icon>
                          <PhCloudCheck
                            v-if="isGroupFullyExportedToDrive(group)"
                            :size="14"
                          />
                          <PhCloudArrowUp v-else :size="14" />
                        </template>
                      </AButton>
                    </ColabOneTooltip>
                  </template>
                  <template v-else-if="primaryItem">
                    <template v-if="isShareMode">
                      <ColabOneTooltip
                        v-if="isOutputExportedToDrive(primaryItem)"
                        :title="t('comfy.savedToHostDriveBtn')"
                      >
                        <span
                          role="img"
                          class="co-comfy-icon-badge is-saved"
                          data-testid="comfy-share-output-saved-host-drive"
                          :aria-label="t('comfy.savedToHostDriveBtn')"
                        >
                          <PhCloudCheck :size="14" aria-hidden="true" />
                        </span>
                      </ColabOneTooltip>
                      <ColabOneTooltip
                        v-else-if="canSaveOutputToHostDrive(primaryItem)"
                        :title="t('comfy.saveToHostDriveBtn')"
                      >
                        <AButton
                          size="small"
                          class="co-comfy-icon-action-btn co-comfy-export-drive-btn"
                          :loading="!!exportingDriveOutputs[primaryItem.id]"
                          :disabled="
                            !canSaveOutputToHostDrive(primaryItem) ||
                            !!deletingOutputs[primaryItem.id] ||
                            isItemParentGroupBusy(primaryItem.id)
                          "
                          data-testid="comfy-share-output-save-host-drive"
                          @click="saveOutputToHostDrive(primaryItem)"
                        >
                          <template #icon><PhCloudArrowUp :size="14" /></template>
                        </AButton>
                      </ColabOneTooltip>
                    </template>
                    <ColabOneTooltip
                      v-else-if="
                        isOutputDriveBacked(primaryItem) ||
                        (!gpuReady && !isOutputLocalAPI(primaryItem))
                      "
                      :title="
                        getOutputDrivePath(primaryItem)
                          ? formatColabOneDrivePath(
                              getOutputDrivePath(primaryItem),
                            )
                          : t('comfy.openOutputInDriveTooltip')
                      "
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn co-comfy-export-drive-btn is-exported"
                        :aria-label="t('comfy.openOutputInDrive')"
                        data-testid="comfy-output-open-drive"
                        @click="
                          openExternalURL(getOutputDriveOpenUrl(primaryItem))
                        "
                      >
                        <template #icon><PhArrowSquareOut :size="14" /></template>
                      </AButton>
                    </ColabOneTooltip>
                    <ColabOneTooltip
                      v-else
                      :title="
                        isOutputExportedToDrive(primaryItem)
                          ? t('comfy.exportDriveDoneTooltip', {
                              path: formatColabOneDrivePath(
                                getOutputDrivePath(primaryItem) ||
                                  `My Drive/${primaryItem.drive_mode === 'colab_drivefs' ? 'ColabOne_Drive_Mount' : 'ColabOne_Drive'}/outputs/${primaryItem.filename}`,
                              ),
                            })
                          : state.setup.drive ||
                              (isOutputLocalAPI(primaryItem) &&
                                driveOutputsCanDirectRead)
                            ? t('comfy.exportDriveReadyTooltipFolder', {
                                folder: activeDriveFolderName,
                              })
                            : t('comfy.exportDriveSetupTooltip')
                      "
                    >
                      <AButton
                        size="small"
                        class="co-comfy-icon-action-btn co-comfy-export-drive-btn"
                        :class="{
                          'is-exported': isOutputExportedToDrive(primaryItem),
                        }"
                        :loading="!!exportingDriveOutputs[primaryItem.id]"
                        :disabled="
                          (!gpuReady && !isOutputLocalAPI(primaryItem)) ||
                          !!deletingOutputs[primaryItem.id] ||
                          isItemParentGroupBusy(primaryItem.id)
                        "
                        data-testid="comfy-output-export-drive"
                        @click="exportOutputToDrive(primaryItem)"
                      >
                        <template #icon>
                          <PhCloudCheck
                            v-if="isOutputExportedToDrive(primaryItem)"
                            :size="14"
                          />
                          <PhCloudArrowUp v-else :size="14" />
                        </template>
                      </AButton>
                    </ColabOneTooltip>
                  </template>

                  <!-- Delete (Album vs Single) -->
                  <APopconfirm
                    v-if="group.isAlbum"
                    :open="deleteConfirmOutputId === group.id"
                    :title="t('outputGallery.deleteAlbum')"
                    :description="
                      !isShareMode &&
                      (isGroupAnyDriveBacked(group) || !gpuReady)
                        ? t('outputGallery.deleteAlbumDriveConfirm', {
                            count: getDeletableGroupItems(group).length,
                          })
                        : t('outputGallery.deleteAlbumConfirm', {
                            count: getDeletableGroupItems(group).length,
                          })
                    "
                    :ok-text="t('common.confirmDelete')"
                    :cancel-text="t('common.cancel')"
                    :disabled="
                      !canDeleteGroup(group) ||
                      !!exportingAlbumZips[group.id] ||
                      !!exportingAlbumDrives[group.id] ||
                      !!deletingAlbums[group.id] ||
                      isAnyGroupItemBusy(group)
                    "
                    :ok-button-props="{ danger: true }"
                    placement="topRight"
                    @open-change="
                      (open) => {
                        if (open) {
                          deleteConfirmOutputId = group.id;
                        } else if (deleteConfirmOutputId === group.id) {
                          deleteConfirmOutputId = '';
                        }
                      }
                    "
                    @confirm="
                      deleteConfirmOutputId = '';
                      deleteOutputGroup(group);
                    "
                  >
                    <span class="co-popconfirm-anchor">
                      <ColabOneTooltip
                        :title="t('outputGallery.deleteAlbum')"
                        :disabled="deleteConfirmOutputId === group.id"
                      >
                        <AButton
                          size="small"
                          danger
                          class="co-comfy-icon-action-btn co-comfy-output-delete-btn"
                          :loading="!!deletingAlbums[group.id]"
                          :disabled="
                            !canDeleteGroup(group) ||
                            !!exportingAlbumZips[group.id] ||
                            !!exportingAlbumDrives[group.id] ||
                            isAnyGroupItemBusy(group)
                          "
                          :aria-label="t('outputGallery.deleteAlbum')"
                        >
                          <template #icon><PhTrash :size="14" /></template>
                        </AButton>
                      </ColabOneTooltip>
                    </span>
                  </APopconfirm>
                  <APopconfirm
                    v-else-if="primaryItem"
                    :open="deleteConfirmOutputId === primaryItem.id"
                    :title="t('comfy.deleteOutputTitle')"
                    :description="
                      !isShareMode &&
                      !isOutputLocalAPI(primaryItem) &&
                      (isOutputDriveBacked(primaryItem) || !gpuReady)
                        ? isOutputMountModeDriveOnly(primaryItem)
                          ? t('comfy.deleteDriveMountOutputDesc', {
                              name: primaryItem.filename,
                            })
                          : t('comfy.deleteDriveOutputDesc', {
                              name: primaryItem.filename,
                            })
                        : t('comfy.deleteOutputDesc', {
                            name: primaryItem.filename,
                          })
                    "
                    :ok-text="t('common.confirmDelete')"
                    :cancel-text="t('common.cancel')"
                    :disabled="
                      !canDeleteOutputItem(primaryItem) ||
                      !!exportingOutputs[primaryItem.id] ||
                      !!exportingDriveOutputs[primaryItem.id] ||
                      !!deletingOutputs[primaryItem.id] ||
                      isItemParentGroupBusy(primaryItem.id)
                    "
                    :ok-button-props="{ danger: true }"
                    placement="topRight"
                    @open-change="
                      (open) => {
                        const targetId = primaryItem?.id || '';
                        if (open && targetId) {
                          deleteConfirmOutputId = targetId;
                        } else if (deleteConfirmOutputId === targetId) {
                          deleteConfirmOutputId = '';
                        }
                      }
                    "
                    @confirm="
                      deleteConfirmOutputId = '';
                      primaryItem && deleteOutput(primaryItem);
                    "
                  >
                    <span class="co-popconfirm-anchor">
                      <ColabOneTooltip
                        :title="t('comfy.deleteOutputAria')"
                        :disabled="deleteConfirmOutputId === primaryItem.id"
                      >
                        <AButton
                          size="small"
                          danger
                          class="co-comfy-icon-action-btn co-comfy-output-delete-btn"
                          :loading="!!deletingOutputs[primaryItem.id]"
                          :disabled="
                            !canDeleteOutputItem(primaryItem) ||
                            !!exportingOutputs[primaryItem.id] ||
                            !!exportingDriveOutputs[primaryItem.id] ||
                            isItemParentGroupBusy(primaryItem.id)
                          "
                          :aria-label="t('comfy.deleteOutputAria')"
                        >
                          <template #icon><PhTrash :size="14" /></template>
                        </AButton>
                      </ColabOneTooltip>
                    </span>
                  </APopconfirm>
                </div>

                <!-- Compact Mobile Meta Strip (placed in row 2 on narrow viewports < 800px) -->
                <div class="co-comfy-list-mobile-meta" @click.stop>
                  <ATag
                    v-if="group.isAlbum"
                    color="blue"
                    class="co-comfy-list-mini-tag"
                  >
                    {{
                      group.hasVideo || group.hasAudio
                        ? t("outputGallery.albumMixedTag", {
                            count: group.items.length,
                          })
                        : t("outputGallery.albumTag", {
                            count: group.items.length,
                          })
                    }}
                  </ATag>
                  <ATag
                    v-else-if="primaryItem"
                    :color="outputKindColor(primaryItem.kind)"
                    class="co-comfy-list-mini-tag"
                  >
                    {{ outputKindLabel(primaryItem.kind) }}
                  </ATag>
                  <span class="co-comfy-list-mobile-chip co-comfy-mono">
                    {{ formatOutputSize(getOutputListRowSize(group)) }}
                  </span>
                  <span
                    v-if="
                      Number.isFinite(getOutputListRowElapsed(group)) &&
                      getOutputListRowElapsed(group) > 0
                    "
                    class="co-comfy-list-mobile-chip co-comfy-mono"
                  >
                    <PhClock :size="11" aria-hidden="true" />
                    <span>{{
                      formatOutputElapsed(getOutputListRowElapsed(group))
                    }}</span>
                  </span>
                  <span
                    v-if="!isShareMode && getOutputListRowCUBadge(group)"
                    class="co-comfy-list-cu-pill co-comfy-mono"
                  >
                    <PhCoins :size="11" weight="duotone" aria-hidden="true" />
                    <span>{{ getOutputListRowCUBadge(group) }}</span>
                  </span>
                  <span
                    v-if="formatOutputCreatedAt(group.createdAt)"
                    class="co-comfy-list-mobile-chip co-comfy-mono"
                  >
                    {{ formatOutputCreatedAt(group.createdAt) }}
                  </span>
                  <ATag
                    v-if="
                      !isShareMode &&
                      (isGroupFullyExportedToDrive(group) || group.anyDriveSynced)
                    "
                    :color="
                      isGroupFullyExportedToDrive(group) ? 'success' : 'blue'
                    "
                    class="co-comfy-list-mini-tag"
                  >
                    <ColabOneBrandIcon name="google-drive" :size="11" />
                    <span>{{
                      isGroupFullyExportedToDrive(group)
                        ? t("comfy.outputTagSavedInDrive")
                        : t("comfy.outputTagSyncedInDrive")
                    }}</span>
                  </ATag>
                  <ATag
                    v-if="!isShareMode && isGroupShared(group)"
                    color="purple"
                    class="co-comfy-list-mini-tag"
                  >
                    <PhShareNetwork :size="10" aria-hidden="true" />
                    <span>{{ t("comfy.outputTagShared") }}</span>
                  </ATag>
                  <ATag
                    v-if="isGroupProtectedByAdminShare(group)"
                    color="success"
                    class="co-comfy-list-mini-tag"
                  >
                    <PhLock :size="10" aria-hidden="true" />
                    <span>{{ t("workflowShare.workAdminSharedBadge") }}</span>
                  </ATag>
                  <button
                    v-if="
                      primaryItem &&
                      getOutputProvenanceBadges(
                        primaryItem,
                        group.isAlbum ? group.totalElapsed : undefined,
                      ).length > 0
                    "
                    type="button"
                    class="co-comfy-prov-toggle co-comfy-list-prov-toggle"
                    :class="{
                      'is-open': isOutputProvenanceExpanded(
                        getOutputListRowProvenanceKey(group),
                      ),
                    }"
                    @click.stop="
                      toggleOutputProvenance(
                        getOutputListRowProvenanceKey(group),
                      )
                    "
                  >
                    <span
                      v-if="getOutputListRowProvenanceHint(group)"
                      class="co-comfy-prov-hint"
                    >
                      {{ getOutputListRowProvenanceHint(group) }}
                    </span>
                    <span v-else>{{ t("outputProvenance.expandBadges") }}</span>
                    <PhCaretUp
                      v-if="
                        isOutputProvenanceExpanded(
                          getOutputListRowProvenanceKey(group),
                        )
                      "
                      :size="10"
                    />
                    <PhCaretDown v-else :size="10" />
                  </button>
                </div>
              </div>

              <!-- Collapsible Provenance Badges & Config Reuse Sub-row (List View) -->
              <div
                v-if="
                  primaryItem &&
                  isOutputProvenanceExpanded(
                    getOutputListRowProvenanceKey(group),
                  ) &&
                  getOutputProvenanceBadges(
                    primaryItem,
                    group.isAlbum ? group.totalElapsed : undefined,
                  ).length > 0
                "
                class="co-comfy-prov-drawer co-comfy-list-prov-drawer"
                data-testid="comfy-output-provenance-drawer"
                @click.stop
              >
                <div class="co-comfy-prov-badges">
                  <span
                    v-for="badge in getOutputProvenanceBadges(
                      primaryItem,
                      group.isAlbum ? group.totalElapsed : undefined,
                    )"
                    :key="badge.key"
                    class="co-comfy-prov-badge"
                    :class="`is-${badge.kind}`"
                    :title="badge.tooltip || `${badge.label}: ${badge.value}`"
                  >
                    <span class="co-comfy-prov-k">{{ badge.label }}</span>
                    <span class="co-comfy-prov-v">
                      <ColabOneBrandIcon
                        v-if="resolveColabOneProvenanceBrand(badge)"
                        :name="resolveColabOneProvenanceBrand(badge)!"
                        :size="11"
                      />
                      <span>{{ badge.value }}</span>
                    </span>
                  </span>
                </div>
                <div
                  v-if="hasOutputReusableConfig(primaryItem)"
                  class="co-comfy-prov-actions"
                >
                  <AButton
                    size="small"
                    type="link"
                    class="co-comfy-prov-action-btn"
                    data-testid="comfy-output-view-config-btn"
                    @click="
                      group.isAlbum
                        ? openOutputConfigDetailForGroup(group)
                        : openOutputConfigDetailForItem(primaryItem)
                    "
                  >
                    <template #icon><PhSlidersHorizontal :size="12" /></template>
                    {{ t("outputProvenance.viewConfigDetailBtn") }}
                  </AButton>
                  <AButton
                    size="small"
                    type="link"
                    class="co-comfy-prov-action-btn"
                    :disabled="
                      isSubmittingAnyRun ||
                      hasUploadingField ||
                      (isShareMode && sharePaused)
                    "
                    data-testid="comfy-output-reuse-config-btn"
                    @click="
                      handleReuseOutputConfig(
                        primaryItem,
                        getOutputListRowTitleInfo(group).compactTitle,
                      )
                    "
                  >
                    <template #icon><PhArrowsClockwise :size="12" /></template>
                    {{ t("outputProvenance.reuseConfigBtn") }}
                  </AButton>
                  <AButton
                    size="small"
                    type="link"
                    class="co-comfy-prov-action-btn"
                    data-testid="comfy-output-export-config-btn"
                    @click="
                      handleExportOutputConfig(
                        primaryItem,
                        getOutputListRowTitleInfo(group).compactTitle,
                      )
                    "
                  >
                    <template #icon><PhExport :size="12" /></template>
                    {{ t("outputProvenance.exportConfigShort") }}
                  </AButton>
                  <AButton
                    size="small"
                    type="link"
                    class="co-comfy-prov-action-btn"
                    :disabled="isShareMode && sharePaused"
                    data-testid="comfy-output-save-preset-btn"
                    @click="
                      openSavePresetModal(
                        resolveColabOneOutputRunConfig(primaryItem),
                        getOutputListRowTitleInfo(group).compactTitle,
                      )
                    "
                  >
                    <template #icon><PhBookmarkSimple :size="12" /></template>
                    {{ t("outputProvenance.savePresetShort") }}
                  </AButton>
                </div>
              </div>
            </article>
          </div>
        </div>
      </div>

      <template #footer>
        <div class="co-comfy-outputs-drawer-footer">
          <AButton
            class="co-comfy-drawer-close-btn"
            data-testid="comfy-outputs-drawer-close-btn"
            @click="closeOutputsDrawer"
          >
            {{ t("common.close") }}
          </AButton>
        </div>
      </template>
    </ADrawer>

    <!-- Full-Window Album & Zoomable Lightbox Modal -->
    <ColabOneOutputGalleryModal
      :open="galleryModalOpen"
      :title="activeGalleryTitle"
      :items="activeGalleryItems"
      :initial-item-id="galleryModalInitialItemId"
      :initial-mode="galleryModalInitialMode"
      :resolve-media-src="resolveGalleryModalMediaSrc"
      :is-item-loading="isGalleryModalItemLoading"
      :is-item-available="isGalleryModalItemAvailable"
      :get-item-error="getGalleryModalItemError"
      :allow-download="!isShareMode || shareCanDownloadOutput"
      :allow-zip-download="
        (!isShareMode || shareCanDownloadOutput) &&
        Boolean(activeGalleryGroup && canLoadAnyInGroup(activeGalleryGroup))
      "
      :allow-delete="!isShareMode || (shareCanDeleteOutput && !sharePaused)"
      :allow-share="!isShareMode"
      :allow-view-config="
        Boolean(
          activeGalleryGroup?.items?.[0] &&
            hasOutputReusableConfig(activeGalleryGroup.items[0]),
        )
      "
      :allow-export-config="
        Boolean(
          activeGalleryGroup?.items?.[0] &&
            hasOutputReusableConfig(activeGalleryGroup.items[0]),
        )
      "
      :can-delete-item="canDeleteGalleryModalItem"
      :is-item-downloading="(it) => Boolean(exportingOutputs[it.id])"
      :downloading-zip="
        Boolean(activeGalleryGroup && exportingAlbumZips[activeGalleryGroup.id])
      "
      :is-item-deleting="(it) => Boolean(deletingOutputs[it.id])"
      :allow-hand-refine="!isShareMode"
      :hand-refine-openai-ready="Boolean(effectiveAIProviders?.openai?.image_ready)"
      :hand-refine-volc-ready="Boolean(effectiveAIProviders?.volcengine?.image_ready)"
      :is-item-refining-hands="(it) => Boolean(refiningHandOutputs[it.id])"
      @close="closeOutputGallery"
      @active-change="handleGalleryActiveChange"
      @request-load="handleGalleryRequestLoad"
      @retry-load="handleGalleryRetryLoad"
      @media-error="handleGalleryMediaError"
      @download-item="handleGalleryDownloadItem"
      @download-zip="exportAlbumZip(activeGalleryGroup)"
      @delete-item="handleGalleryDeleteItem"
      @share-album="handleGalleryShareAlbum"
      @view-config="handleGalleryViewConfig"
      @export-config="handleGalleryExportConfig"
      @refine-hands="handleGalleryRefineHands"
      @open-ai-provider-config="(pid) => openAIProviderModal(pid)"
    />

    <!-- Short Drama Intermediate Collection Nested Accordion Modal ("List of Lists") -->
    <ColabOneDramaIntermediateModal
      :open="dramaIntermediateModalOpen && Boolean(activeDramaIntermediateGroup)"
      :series-name="activeDramaIntermediateGroup?.drama?.seriesName || ''"
      :sub-groups="activeDramaIntermediateGroup?.drama?.subGroups || []"
      :allow-download="!isShareMode || shareCanDownloadOutput"
      :allow-delete-output="!isShareMode || (shareCanDeleteOutput && !sharePaused)"
      :deleting-output-ids="deletingOutputs"
      :downloading-output-ids="exportingOutputs"
      @close="closeDramaIntermediateModal"
      @play-output="handlePlayIntermediateOutput"
      @download-output="exportOutput"
      @delete-output="deleteOutput"
    />

    <!-- Short Drama Episode-by-Episode Direct Review Player Modal -->
    <ColabOneDramaReviewModal
      :open="dramaReviewModalOpen && dramaReviewModalEntries.length > 0"
      :entries="dramaReviewModalEntries"
      :active-entry-id="dramaReviewActiveEntryId"
      :initial-output-id="dramaReviewInitialOutputId"
      :allow-download="!isShareMode || shareCanDownloadOutput"
      :show-download="!isShareMode || shareCanDownloadOutput"
      :downloading-output-ids="exportingOutputs"
      @close="closeDramaReviewModal"
      @select-entry="(id) => (dramaReviewActiveEntryId = id)"
      @download-output="exportOutput"
    />

    <!-- Full Workflow Configuration Details Modal -->
    <ColabOneOutputConfigModal
      :open="outputConfigDetailOpen"
      :item="outputConfigDetailLiveItem"
      :workflow="outputConfigDetailWorkflow"
      :title-hint="outputConfigDetailTarget?.titleHint || ''"
      :total-size="outputConfigDetailTarget?.totalSize || 0"
      :total-elapsed="outputConfigDetailTarget?.totalElapsed || 0"
      :cu-badge="outputConfigDetailTarget?.cuBadge || ''"
      :item-count="outputConfigDetailTarget?.itemCount || 1"
      :is-share-mode="isShareMode"
      :disable-reuse="
        isSubmittingAnyRun || hasUploadingField || (isShareMode && sharePaused)
      "
      :disable-save-preset="isShareMode && sharePaused"
      :format-elapsed="formatOutputElapsed"
      @close="closeOutputConfigDetail"
      @reuse="
        (it, hint) => {
          closeOutputGallery();
          handleReuseOutputConfig(it, hint);
        }
      "
      @export-config="(it, hint) => handleExportOutputConfig(it, hint)"
      @save-preset="(cfg, name) => openSavePresetModal(cfg, name)"
      @copy-text="(text, toast) => handleShareModalCopyFallback(text, toast)"
    />

    <!-- Save Workflow Config Preset Modal -->
    <AModal
      :open="savePresetModalOpen"
      :title="t('outputProvenance.savePresetModalTitle')"
      :width="440"
      :centered="true"
      :z-index="1160"
      :confirm-loading="workflowPresetsSaving"
      :ok-text="t('common.save')"
      :cancel-text="t('common.cancel')"
      @ok="handleConfirmSavePreset"
      @cancel="savePresetModalOpen = false"
    >
      <div class="co-comfy-save-preset-form">
        <div class="co-comfy-save-preset-field">
          <label>{{ t("outputProvenance.presetNameLabel") }}</label>
          <AInput
            v-model:value="savePresetName"
            :maxlength="80"
            :placeholder="t('outputProvenance.presetNamePlaceholder')"
            data-testid="comfy-save-preset-name-input"
            @press-enter="onSavePresetPressEnter"
          />
        </div>
        <div class="co-comfy-save-preset-field">
          <label>{{ t("outputProvenance.presetNoteLabel") }}</label>
          <AInput
            v-model:value="savePresetNote"
            :maxlength="200"
            :placeholder="t('outputProvenance.presetNotePlaceholder')"
            @press-enter="onSavePresetPressEnter"
          />
        </div>
      </div>
    </AModal>

    <!-- Output Artifact & Album Sharing Modal (Host Mode) -->
    <ColabOneOutputShareModal
      v-if="!isShareMode"
      :open="outputShareModalOpen"
      :initial-tab="outputShareModalInitialTab"
      :all-groups="groupedOutputs"
      :initial-group-ids="outputShareModalInitialGroupIds"
      :shares-state="resolvedOutputSharesState"
      :web-console-state="resolvedWebConsoleState"
      :privacy-context="privacyContext"
      :resolve-media-src="getOutputPreviewSrc"
      :can-enable-web-console="Boolean(props.canEnableWebConsole)"
      :enabling-web-console="Boolean(props.enablingWebConsole)"
      :creating="Boolean(props.outputShareCreating)"
      :revoking-id="props.outputShareRevokingId || ''"
      :deleting-id="props.outputShareDeletingId || ''"
      :last-created-share="props.outputShareLastCreated ?? null"
      :copy-text="handleShareModalCopyFallback"
      @close="closeOutputShareModal"
      @enable-web-console="emit('enableWebConsole')"
      @create="(req) => emit('createOutputShare', req)"
      @revoke="(id) => emit('revokeOutputShare', id)"
      @delete="(id) => emit('deleteOutputShare', id)"
      @open-url="(url, shareId) => openOutputSharePreview(url, shareId)"
      @request-load="(item) => enqueueOutputPreviewPrefetch(item)"
    />

    <!-- Google Drive Configuration & Export Modal -->
    <ColabOneDriveExportModal
      v-if="!isShareMode"
      v-model:open="driveModalOpen"
      :state="state"
      :purpose="driveModalPurpose"
      :target-output="driveModalTarget"
      :exporting="driveModalExporting"
      :export-result="driveModalResult"
      :export-error="driveModalError"
      :connecting="connectingDriveInModal"
      :confirming-auth="confirmingDriveAuthInModal"
      :checking-headless="checkingHeadlessInModal"
      :saving-auto-drive="savingAutoDriveInModal"
      :arming-auto-release="workflowAutoReleaseBusy"
      :needs-remote-upgrade="driveModalNeedsUpgrade"
      @connect="connectDriveFromModal"
      @confirm-auth="confirmDriveAuthFromModal"
      @cancel-auth="cancelDriveAuthFromModal"
      @setup-headless="setupHeadlessDriveFromModal"
      @export-now="exportTargetFromModal"
      @arm-auto-release="armAutoReleaseFromModal"
      @upgrade="triggerUpgradeFromDriveModal"
      @open-settings="openSettingsFromDriveModal"
      @toggle-auto-drive="toggleAutoDriveFromModal"
      @open-url="openExternalURL"
    />

    <!-- AI Fashion Model Studio & Persistent Library Modal -->
    <ColabOneFashionModelStudio
      v-if="!isShareMode || shareAllowGpuUse || shareAllowExternalApi"
      v-model:open="modelStudioOpen"
      :initial-tab="modelStudioInitialTab"
      :gpu-ready="gpuReady"
      :providers="effectiveAIProviders"
      :active-gen-task="activeFashionModelGenTask"
      :share-mode="isShareMode"
      :allow-gpu-use="shareAllowGpuUse && !shareCuExhausted"
      :allow-external-api="shareAllowExternalApi"
      @apply-views="handleApplyGeneratedModelViews"
      @open-provider-config="(pid) => openAIProviderModal(pid)"
      @sync="emit('sync')"
    />

    <!-- 2D Anime / Manga Drama Cast & Voice Library Modal -->
    <ColabOneAnimeCastStudio
      v-model:open="animeCastStudioOpen"
      :gpu-ready="gpuReady"
      :tts-engines="ttsEngines"
      :providers="effectiveAIProviders"
      :share-mode="isShareMode"
      :allow-gpu-use="shareAllowGpuUse && !shareCuExhausted"
      :allow-external-api="shareAllowExternalApi"
      :initial-category="animeCastInitialCategory"
      :start-new-draft="animeCastStartNewDraft"
      :pick-mode-label="
        animeCastTargetShotIdx >= 0
          ? `加入分镜 #${animeCastTargetShotIdx + 1}`
          : ''
      "
      @updated="handleAnimeCastUpdated"
      @apply-to-quick="handleApplyAnimeCastToQuick"
      @pick-cast="handleAnimeCastPickedForShot"
      @open-provider-config="(pid) => openAIProviderModal(pid)"
      @notify="(msg, kind) => emit('notify', msg, kind)"
      @sync="emit('sync')"
    />

    <!-- 2D Anime / Manga Drama Full-Screen Storyboard Workbench -->
    <ColabOneAnimeStoryboardStudio
      v-model:open="animeStoryboardOpen"
      :gpu-ready="gpuReady"
      :tts-engines="ttsEngines"
      :providers="effectiveAIProviders"
      :share-mode="isShareMode"
      :allow-gpu-use="shareAllowGpuUse && !shareCuExhausted"
      :allow-external-api="shareAllowExternalApi"
      :cast-refresh-tick="animeCastRefreshTick"
      :picked-cast-event="animePickedCastEvent"
      @open-cast="openAnimeCastStudio"
      @open-provider-config="(pid) => openAIProviderModal(pid)"
      @submit-episode="handleSubmitAnimeEpisode"
      @notify="(msg, kind) => emit('notify', msg, kind)"
    />

    <!-- Global Cross-Workflow Audio Asset Library Modal -->
    <ColabOneAudioLibraryModal
      v-model:open="audioLibraryModalOpen"
      :mode="audioLibraryModalMode"
      :initial-category="audioLibraryModalCategory"
      :share-mode="isShareMode"
      @select="handleAudioLibraryPicked"
      @notify="(msg, kind) => emit('notify', msg, kind)"
    />

    <!-- Official Third-Party AI Provider Configuration Modal -->
    <ColabOneAIProviderModal
      v-if="!isShareMode || shareAllowExternalApi"
      v-model:open="aiProviderModalOpen"
      :providers="effectiveAIProviders"
      :initial-provider="aiProviderModalInitial"
      :allow-share-host-keys="Boolean(props.state.settings?.allow_share_host_ai_keys)"
      @updated="handleAIProvidersUpdated"
      @share-policy-updated="() => emit('sync')"
      @notify="(msg, kind) => emit('notify', msg, kind)"
    />

    <!-- Import Workflow Modal -->
    <AModal
      v-if="!isShareMode"
      v-model:open="importOpen"
      :title="t('comfy.importModalTitle')"
      :width="640"
      :centered="true"
      :destroy-on-close="true"
      :closable="!importing"
      :mask-closable="!importing"
      :keyboard="!importing"
      :z-index="1050"
      wrap-class-name="co-comfy-import-modal-wrap"
      @cancel="closeImportModal"
    >
      <div class="co-comfy-import-body">
        <p class="co-comfy-import-intro">
          {{ t("comfy.importModalDesc") }}
        </p>

        <!-- Drag/Drop or Choose .json File Box -->
        <div
          class="co-comfy-import-dropzone"
          :class="{ 'is-dragging': importDragging, 'is-disabled': importing }"
          @click="!importing && importFileInput?.click()"
          @dragover.prevent="if (!importing) importDragging = true;"
          @dragleave="onImportDragLeave"
          @drop.prevent="onImportFileDrop"
        >
          <input
            ref="importFileInput"
            type="file"
            accept=".json,application/json"
            class="co-visually-hidden"
            tabindex="-1"
            aria-hidden="true"
            :disabled="importing"
            @change="onImportFileChange"
          />
          <PhUploadSimple :size="22" class="co-comfy-import-drop-icon" />
          <div class="co-comfy-import-drop-copy">
            <strong>{{ t("comfy.importDropTitle") }}</strong>
            <small>{{ t("comfy.importDropHint") }}</small>
          </div>
          <AButton
            size="small"
            :disabled="importing"
            @click.stop="importFileInput?.click()"
          >
            {{ t("comfy.importPickFile") }}
          </AButton>
        </div>

        <div class="co-comfy-field-control">
          <label for="comfy-import-name" class="co-comfy-field-label-row">
            <span>{{ t("comfy.importNameLabel") }}</span>
          </label>
          <AInput
            id="comfy-import-name"
            v-model:value="importName"
            :placeholder="t('comfy.importNamePlaceholder')"
            :disabled="importing"
            allow-clear
          />
        </div>

        <div class="co-comfy-field-control">
          <label for="comfy-import-desc" class="co-comfy-field-label-row">
            <span>{{ t("comfy.importDescLabel") }}</span>
          </label>
          <AInput
            id="comfy-import-desc"
            v-model:value="importDescription"
            :placeholder="t('comfy.importDescPlaceholder')"
            :disabled="importing"
            allow-clear
          />
        </div>

        <div class="co-comfy-field-control">
          <label for="comfy-import-json" class="co-comfy-field-label-row">
            <span>{{ t("comfy.importJsonLabel") }}</span>
          </label>
          <ATextarea
            id="comfy-import-json"
            v-model:value="importRaw"
            :rows="7"
            class="co-comfy-json-input"
            spellcheck="false"
            placeholder='{"3": {"class_type": "KSampler", "inputs": {...}}}'
            :disabled="importing"
          />
        </div>

        <AAlert
          v-if="importValidation"
          :type="importValidation.ok ? 'success' : 'error'"
          :role="importValidation.ok ? 'status' : 'alert'"
          show-icon
          :message="
            importValidation.ok
              ? t('comfy.importValidSummary', { count: importNodeCount })
              : importValidation.error
          "
        />
      </div>

      <template #footer>
        <div class="co-comfy-import-modal-footer">
          <AButton
            :disabled="importing"
            @click="closeImportModal"
          >
            {{ t("common.cancel") }}
          </AButton>
          <AButton
            type="primary"
            :loading="importing"
            :disabled="!canSubmitImport"
            @click="submitImport"
          >
            {{ importing ? t("comfy.importingBtn") : t("comfy.importSubmitBtn") }}
          </AButton>
        </div>
      </template>
    </AModal>

    <AModal
      v-model:open="pediatricPose3dGuardModalOpen"
      :title="t('comfy.pose3dPreRunGuardTitle')"
      :centered="true"
      :mask-closable="!pose3dBatchConverting"
      :closable="!pose3dBatchConverting"
      :keyboard="!pose3dBatchConverting"
      :width="480"
      data-testid="comfy-pediatric-pose3d-guard-modal"
    >
      <p class="co-comfy-pose3d-guard-copy">
        {{
          t("comfy.pose3dPreRunGuardBody", {
            count: String(mismatchedAdultPose3dShots.length),
            target: t(`comfy.pose3dBody_${preferredPose3dBodyType}`),
          })
        }}
      </p>
      <template #footer>
        <div class="co-comfy-import-modal-footer">
          <AButton
            :disabled="pose3dBatchConverting"
            @click="pediatricPose3dGuardModalOpen = false"
          >
            {{ t("common.cancel") }}
          </AButton>
          <AButton
            :disabled="pose3dBatchConverting"
            data-testid="comfy-pediatric-pose3d-guard-continue"
            @click="handlePediatricGuardContinueAnyway"
          >
            {{ t("comfy.pose3dPreRunGuardContinueBtn") }}
          </AButton>
          <AButton
            v-if="batchConvertibleAdultPose3dCount > 0"
            type="primary"
            :loading="pose3dBatchConverting"
            data-testid="comfy-pediatric-pose3d-guard-convert"
            @click="handlePediatricGuardConvertAndRun"
          >
            {{
              pose3dBatchConverting
                ? t("comfy.pose3dBatchConvertingBtn")
                : t("comfy.pose3dPreRunGuardConvertBtn", {
                    target: t(`comfy.pose3dBody_${preferredPose3dBodyType}`),
                  })
            }}
          </AButton>
        </div>
      </template>
    </AModal>
  </div>
</template>

<style scoped>
.co-comfy-page {
  width: 100%;
  max-width: var(--co-container-max);
  margin: 0 auto;
  padding: 16px var(--co-container-pad) 32px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.co-comfy-page.is-share-mode {
  max-width: none;
  padding: 0;
  gap: 16px;
}

.co-comfy-share-workspace {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.co-comfy-share-task-card {
  border-radius: 14px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  padding: 14px 16px;
  box-shadow: var(--co-card-shadow);
}

.co-comfy-share-task-card .co-comfy-task-banner {
  margin-top: 0;
}

.co-comfy-share-offline-frame {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 16px;
  text-align: center;
  color: var(--co-muted);
  font-size: 12.5px;
}

.co-visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.co-comfy-mono {
  font-family: var(--co-font-mono);
  font-variant-numeric: tabular-nums;
}

.co-popconfirm-anchor {
  display: inline-flex;
  align-items: center;
}

/* Engine Status Header Card */
.co-comfy-engine-card {
  border-radius: 16px;
  flex-shrink: 0;
}

.co-comfy-engine-head {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
}

.co-comfy-engine-icon {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  border: 1px solid rgba(15, 23, 42, 0.14);
  background: #171717;
  color: #f0ff41;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

:root[data-theme="dark"] .co-comfy-engine-icon {
  border-color: rgba(240, 255, 65, 0.24);
  color: #f0ff41;
}

.co-comfy-card-title-brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.co-comfy-engine-meta {
  min-width: 0;
  flex: 1 1 280px;
}

.co-comfy-engine-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.co-comfy-engine-title-row h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.01em;
  line-height: 1.35;
  color: var(--co-text);
}

.co-comfy-queue-tag {
  font-variant-numeric: tabular-nums;
}

.co-comfy-engine-sub {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--co-muted);
  line-height: 1.55;
}

.co-comfy-engine-actions {
  margin-left: auto;
  flex-shrink: 0;
}

.co-comfy-card-alert {
  margin-top: 12px;
  border-radius: 8px;
}

.co-comfy-task-banner {
  margin-top: 12px;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
}

.co-comfy-task-info {
  flex: 1 1 220px;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-comfy-task-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 10px;
  font-size: 13px;
}

.co-comfy-task-head-main {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  flex: 1 1 260px;
  min-width: 0;
  flex-wrap: wrap;
}

.co-comfy-task-head-main :deep(.ant-tag) {
  margin-inline-end: 0;
}

.co-comfy-task-head strong {
  color: var(--co-text);
  font-weight: 550;
  overflow-wrap: anywhere;
}

.co-comfy-task-metrics {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.co-comfy-task-elapsed {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 8px;
  border-radius: 9999px;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-secondary-text);
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  white-space: nowrap;
}

.co-comfy-elapsed-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-variant-numeric: tabular-nums;
}

.co-comfy-task-download-meta {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 4px 6px;
  min-width: 0;
  font-size: 12px;
  line-height: 1.4;
  color: var(--co-secondary-text);
}

.co-comfy-task-download-meta > :not(.co-comfy-task-download-file) {
  flex-shrink: 0;
}

.co-comfy-meta-dot {
  color: var(--co-muted);
  user-select: none;
}

.co-comfy-task-download-file {
  color: var(--co-muted);
  flex: 0 1 auto;
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-task-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.co-comfy-task-outputs-btn {
  font-weight: 500;
}

/* Dual-layer Workspace Tabs */
.co-comfy-tabs-wrap {
  min-width: 0;
}

.co-comfy-tabs :deep(.ant-tabs-nav) {
  margin-bottom: 16px;
}

.co-comfy-tab-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  line-height: 1.2;
  font-weight: 550;
}

.co-comfy-tab-label svg {
  flex-shrink: 0;
}

.co-comfy-tab-badge {
  display: inline-flex;
  align-items: center;
  line-height: 1;
}

.co-comfy-tab-badge :deep(.ant-badge-count) {
  background: var(--co-selected);
  color: var(--co-accent-strong);
  box-shadow: none;
  font-weight: 600;
  min-width: 20px;
  height: 18px;
  line-height: 18px;
  padding: 0 6px;
}

.co-comfy-tabs :deep(.ant-tabs-tab-active .co-comfy-tab-badge .ant-badge-count) {
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

:root[data-theme="dark"]
  .co-comfy-tabs
  :deep(.ant-tabs-tab-active .co-comfy-tab-badge .ant-badge-count) {
  background: rgba(59, 130, 246, 0.24);
  color: var(--co-accent-strong);
}

/* Tab 1: Workflow Studio */
.co-comfy-studio-section {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.co-comfy-studio-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.co-comfy-studio-toolbar-copy {
  min-width: 0;
}

.co-comfy-toolbar-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-comfy-studio-toolbar h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--co-text);
}

.co-comfy-studio-toolbar p {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--co-muted);
}

.co-comfy-count-tag {
  font-variant-numeric: tabular-nums;
}

.co-comfy-studio-toolbar-actions {
  flex-shrink: 0;
}

.co-comfy-share-trigger {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.co-comfy-share-trigger.is-active {
  border-color: rgba(139, 92, 246, 0.42);
}

.co-comfy-share-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 19px;
  height: 19px;
  padding: 0 6px;
  border-radius: 9999px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1;
  background: rgba(139, 92, 246, 0.14);
  color: #6d28d9;
}

:root[data-theme="dark"] .co-comfy-share-count {
  background: rgba(167, 139, 250, 0.22);
  color: #c4b5fd;
}

.co-comfy-outputs-trigger {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.co-comfy-outputs-trigger.is-active,
.co-comfy-outputs-trigger.is-running {
  border-color: rgba(59, 130, 246, 0.42);
}

.co-comfy-outputs-pulse {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.co-comfy-outputs-spinner {
  width: 13px;
  height: 13px;
  color: var(--co-accent, #3b82f6);
  animation: co-comfy-outputs-arc-spin 4s linear infinite;
}

:root[data-theme="dark"] .co-comfy-outputs-spinner {
  color: var(--co-accent-strong, #60a5fa);
}

@keyframes co-comfy-outputs-arc-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

.co-comfy-outputs-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 19px;
  height: 19px;
  padding: 0 6px;
  border-radius: 9999px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1;
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

:root[data-theme="dark"] .co-comfy-outputs-count {
  background: rgba(59, 130, 246, 0.24);
  color: var(--co-accent-strong);
}

.co-comfy-card {
  border-radius: 16px;
  min-width: 0;
}

.co-comfy-empty-card {
  padding: 28px 16px;
}

.co-comfy-empty-card :deep(.ant-card-body) {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.co-comfy-empty-card :deep(.ant-card-body::before),
.co-comfy-empty-card :deep(.ant-card-body::after) {
  display: none;
}

.co-comfy-empty-emblem {
  width: 54px;
  height: 54px;
  margin: 0 auto;
  border-radius: 14px;
  border: 1px solid rgba(59, 130, 246, 0.18);
  background: var(--co-selected);
  color: var(--co-accent);
  display: grid;
  place-items: center;
}

:root[data-theme="dark"] .co-comfy-empty-emblem {
  color: var(--co-accent-strong);
}

.co-comfy-empty-copy {
  max-width: 400px;
  margin: 0 auto 14px;
  font-size: 13px;
  line-height: 1.65;
  color: var(--co-muted);
}

.co-comfy-empty-hint {
  display: block;
  font-size: 12px;
  color: var(--co-muted);
}

.co-comfy-empty-actions {
  justify-content: center;
}

/* Full-Width Spacious Workflow Card Grid */
.co-comfy-wf-group-title {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 4px 0 10px;
  color: var(--co-text);
  font-size: 14px;
  font-weight: 600;
}

.co-comfy-wf-group-title svg {
  color: var(--co-accent-strong);
}

.co-comfy-wf-group-title::after {
  content: "";
  flex: 1;
  margin-left: 5px;
  border-top: 1px solid var(--co-border-secondary);
}

.co-comfy-wf-group-count {
  padding: 0 7px;
  border-radius: 999px;
  font-size: 12px;
  line-height: 20px;
  font-variant-numeric: tabular-nums;
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-comfy-workflow-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  align-items: stretch;
}

.co-comfy-workflow-list.is-pinned > .co-comfy-workflow-item:only-child {
  grid-column: 1 / -1;
}

.co-comfy-workflow-list.is-sortable {
  --co-wf-grip-space: 36px;
  user-select: none;
  -webkit-user-select: none;
}

.co-comfy-workflow-list.is-sorting {
  cursor: grabbing;
}

.co-comfy-workflow-item.is-dragging {
  opacity: 0.45;
  border-style: dashed;
}

.co-comfy-workflow-item:is(.is-drop-before, .is-drop-after) {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-comfy-workflow-item:is(.is-drop-before, .is-drop-after)::before {
  content: "";
  position: absolute;
  inset: 12px auto 12px 3px;
  width: 3px;
  border-radius: 3px;
  background: var(--co-accent);
  pointer-events: none;
}

.co-comfy-workflow-item.is-drop-after::before {
  right: 3px;
  left: auto;
}

.co-comfy-wf-drag-preview {
  position: fixed;
  top: 0;
  left: 0;
  transform: translateX(-110%);
  z-index: 2100;
  pointer-events: none;
  display: flex;
  align-items: center;
  gap: 6px;
  max-width: min(300px, 85vw);
  padding: 7px 12px 7px 8px;
  border-radius: 9px;
  background: var(--co-accent);
  color: white;
  font-size: 13px;
  font-weight: 600;
  box-shadow: var(--co-card-shadow-hover);
}

.co-comfy-wf-drag-preview span {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

@media (max-width: 820px) {
  .co-comfy-workflow-list {
    grid-template-columns: minmax(0, 1fr);
  }

  .co-comfy-workflow-item:is(.is-drop-before, .is-drop-after)::before {
    inset: 3px 12px auto;
    height: 3px;
    width: auto;
  }

  .co-comfy-workflow-item.is-drop-after::before {
    top: auto;
    bottom: 3px;
  }
}

.co-comfy-workflow-item {
  position: relative;
  display: flex;
  flex-direction: column;
  border-radius: 14px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  box-shadow: var(--co-card-shadow);
  min-width: 0;
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease,
    transform 0.16s ease;
}

.co-comfy-workflow-item:hover:not(.is-disabled) {
  border-color: var(--co-accent);
  box-shadow: var(--co-card-shadow-hover);
  transform: translateY(-1px);
}

.co-comfy-workflow-item.is-selected {
  border-color: var(--co-accent);
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-comfy-workflow-item:has(.co-comfy-wf-card-trigger:focus-visible),
.co-comfy-workflow-item.is-selected:has(.co-comfy-wf-card-trigger:focus-visible) {
  border-color: var(--co-focus);
  box-shadow: 0 0 0 3px var(--co-focus-ring);
}

.co-comfy-workflow-item.is-disabled {
  opacity: 0.62;
  cursor: not-allowed;
}

.co-comfy-wf-card-trigger {
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: 100%;
  flex: 1;
  padding: 18px 20px;
  border: 0;
  border-radius: inherit;
  background: transparent;
  color: inherit;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  min-width: 0;
}

.co-comfy-wf-card-trigger:focus-visible {
  outline: none;
}

.co-comfy-wf-card-trigger:disabled {
  cursor: not-allowed;
}

.co-comfy-workflow-item.is-split-footer .co-comfy-wf-card-trigger {
  padding: 18px 20px 12px;
  border-bottom-left-radius: 0;
  border-bottom-right-radius: 0;
}

.co-comfy-workflow-item.is-split-footer > .co-comfy-wf-card-footer {
  margin-top: 0;
  margin-inline: 20px;
  padding: 12px 0 16px;
  cursor: pointer;
}

.co-comfy-workflow-item.is-split-footer.is-disabled > .co-comfy-wf-card-footer {
  cursor: not-allowed;
}

.co-comfy-workflow-item.has-actions .co-comfy-wf-card-head {
  width: 100%;
  padding-inline-end: calc(36px + var(--co-wf-grip-space, 0px));
}

.co-comfy-workflow-item.has-delete .co-comfy-wf-card-head {
  padding-inline-end: calc(66px + var(--co-wf-grip-space, 0px));
}

.co-comfy-wf-card-head {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.co-comfy-wf-emblem {
  width: 40px;
  height: 40px;
  border-radius: 11px;
  border: 1px solid rgba(59, 130, 246, 0.14);
  background: var(--co-selected);
  color: var(--co-accent);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

:root[data-theme="dark"] .co-comfy-wf-emblem {
  border-color: rgba(59, 130, 246, 0.26);
  color: var(--co-accent-strong);
}

.co-comfy-wf-card-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  min-width: 0;
  flex: 1;
}

.co-comfy-wf-card-title {
  font-size: 15px;
  font-weight: 600;
  letter-spacing: -0.01em;
  line-height: 1.38;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-comfy-source-tag {
  font-size: 11.5px;
  line-height: 18px;
  min-height: 20px;
  padding: 0 8px;
  flex-shrink: 0;
  white-space: nowrap;
}

.co-comfy-wf-actions {
  position: absolute;
  top: 22px;
  right: 16px;
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 4px;
}

.co-comfy-wf-grip,
.co-comfy-wf-pin-btn {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--co-muted);
  cursor: pointer;
}

.co-comfy-wf-grip {
  touch-action: none;
  cursor: grab;
}

.co-comfy-wf-grip:active {
  cursor: grabbing;
}

.co-comfy-wf-grip:hover,
.co-comfy-wf-pin-btn:hover,
.co-comfy-wf-pin-btn[aria-pressed="true"] {
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-comfy-wf-delete-btn {
  opacity: 0.72;
  transition: opacity 0.15s ease;
}

.co-comfy-workflow-item:hover .co-comfy-wf-delete-btn,
.co-comfy-wf-delete-btn:focus-visible {
  opacity: 1;
}

.co-comfy-workflow-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--co-secondary-text);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.co-comfy-wf-io-strip {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 8px 11px;
  border-radius: 9px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-secondary-text);
  overflow-wrap: anywhere;
}

.co-comfy-wf-io-row {
  display: block;
}

.co-comfy-wf-card-footer {
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--co-border-secondary);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.co-comfy-wf-specs {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.co-comfy-wf-spec-badge {
  display: inline-flex;
  align-items: center;
  gap: 4.5px;
  min-height: 22px;
  padding: 2px 8px;
  border-radius: 9999px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  color: var(--co-secondary-text);
  font-size: 11.5px;
  line-height: 1.3;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  max-width: 100%;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.co-comfy-wf-spec-badge.is-compact {
  min-height: 20px;
  padding: 1px 7px;
  gap: 3.5px;
  font-size: 11px;
}

.co-comfy-wf-spec-icon {
  flex-shrink: 0;
  color: var(--co-muted);
}

.co-comfy-wf-spec-copy {
  display: inline-flex;
  align-items: baseline;
  gap: 3px;
  min-width: 0;
}

.co-comfy-wf-spec-label {
  font-weight: 500;
  color: var(--co-muted);
}

.co-comfy-wf-spec-value {
  font-weight: 600;
  color: var(--co-text);
}

.co-comfy-wf-spec-badge.is-vram {
  background: rgba(59, 130, 246, 0.08);
  border-color: rgba(59, 130, 246, 0.22);
}

.co-comfy-wf-spec-badge.is-vram .co-comfy-wf-spec-icon {
  color: #2563eb;
}

.co-comfy-wf-spec-badge.is-vram .co-comfy-wf-spec-label {
  color: #1e40af;
  opacity: 0.78;
}

.co-comfy-wf-spec-badge.is-vram .co-comfy-wf-spec-value {
  color: #1d4ed8;
}

:root[data-theme="dark"] .co-comfy-wf-spec-badge.is-vram {
  background: rgba(59, 130, 246, 0.13);
  border-color: rgba(96, 165, 250, 0.28);
}

:root[data-theme="dark"] .co-comfy-wf-spec-badge.is-vram .co-comfy-wf-spec-icon {
  color: #60a5fa;
}

:root[data-theme="dark"]
  .co-comfy-wf-spec-badge.is-vram
  .co-comfy-wf-spec-label {
  color: #93c5fd;
  opacity: 0.85;
}

:root[data-theme="dark"]
  .co-comfy-wf-spec-badge.is-vram
  .co-comfy-wf-spec-value {
  color: #dbeafe;
}

.co-comfy-wf-spec-badge.is-disk {
  background: rgba(16, 185, 129, 0.08);
  border-color: rgba(16, 185, 129, 0.24);
}

.co-comfy-wf-spec-badge.is-disk .co-comfy-wf-spec-icon {
  color: #059669;
}

.co-comfy-wf-spec-badge.is-disk .co-comfy-wf-spec-label {
  color: #065f46;
  opacity: 0.78;
}

.co-comfy-wf-spec-badge.is-disk .co-comfy-wf-spec-value {
  color: #047857;
}

:root[data-theme="dark"] .co-comfy-wf-spec-badge.is-disk {
  background: rgba(16, 185, 129, 0.12);
  border-color: rgba(52, 211, 153, 0.28);
}

:root[data-theme="dark"] .co-comfy-wf-spec-badge.is-disk .co-comfy-wf-spec-icon {
  color: #34d399;
}

:root[data-theme="dark"]
  .co-comfy-wf-spec-badge.is-disk
  .co-comfy-wf-spec-label {
  color: #6ee7b7;
  opacity: 0.85;
}

:root[data-theme="dark"]
  .co-comfy-wf-spec-badge.is-disk
  .co-comfy-wf-spec-value {
  color: #d1fae5;
}

.co-comfy-wf-spec-badge.is-engines {
  background: rgba(139, 92, 246, 0.08);
  border-color: rgba(139, 92, 246, 0.22);
}

.co-comfy-wf-spec-badge.is-engines .co-comfy-wf-spec-icon {
  color: #7c3aed;
}

.co-comfy-wf-spec-badge.is-engines .co-comfy-wf-spec-value {
  color: #6d28d9;
  font-weight: 560;
}

:root[data-theme="dark"] .co-comfy-wf-spec-badge.is-engines {
  background: rgba(139, 92, 246, 0.13);
  border-color: rgba(167, 139, 250, 0.28);
}

:root[data-theme="dark"]
  .co-comfy-wf-spec-badge.is-engines
  .co-comfy-wf-spec-icon {
  color: #a78bfa;
}

:root[data-theme="dark"]
  .co-comfy-wf-spec-badge.is-engines
  .co-comfy-wf-spec-value {
  color: #ede9fe;
}

.co-comfy-wf-spec-badge.is-nodes .co-comfy-wf-spec-value,
.co-comfy-wf-spec-badge.is-fields .co-comfy-wf-spec-value,
.co-comfy-wf-spec-badge.is-engine .co-comfy-wf-spec-value {
  color: var(--co-secondary-text);
  font-weight: 550;
}

.co-comfy-wf-spec-badge.is-vram.is-vram-short,
:root[data-theme="dark"] .co-comfy-wf-spec-badge.is-vram.is-vram-short {
  background: var(--co-warning-bg);
  border-color: var(--co-warning-border);
}

.co-comfy-wf-spec-badge.is-vram.is-vram-short .co-comfy-wf-spec-icon,
.co-comfy-wf-spec-badge.is-vram.is-vram-short .co-comfy-wf-spec-label,
.co-comfy-wf-spec-badge.is-vram.is-vram-short .co-comfy-wf-spec-value,
:root[data-theme="dark"]
  .co-comfy-wf-spec-badge.is-vram.is-vram-short
  .co-comfy-wf-spec-icon,
:root[data-theme="dark"]
  .co-comfy-wf-spec-badge.is-vram.is-vram-short
  .co-comfy-wf-spec-label,
:root[data-theme="dark"]
  .co-comfy-wf-spec-badge.is-vram.is-vram-short
  .co-comfy-wf-spec-value {
  color: var(--co-warning-text);
}

.co-comfy-wf-spec-badge.is-vram.is-vram-short .co-comfy-wf-spec-value {
  font-weight: 650;
}

.co-comfy-wf-footer-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
  flex-shrink: 0;
}

.co-comfy-wf-outputs-btn,
.co-comfy-wf-share-btn,
.co-comfy-wf-cta {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  font-weight: 550;
  color: var(--co-secondary-text);
  white-space: nowrap;
  flex-shrink: 0;
  transition: color 0.16s ease;
}

.co-comfy-wf-outputs-btn,
.co-comfy-wf-share-btn,
button.co-comfy-wf-cta {
  height: 26px;
  padding: 0 6px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  font-family: inherit;
  cursor: pointer;
}

button.co-comfy-wf-cta {
  margin-right: -6px;
}

.co-comfy-wf-outputs-btn:hover,
.co-comfy-wf-share-btn:hover {
  color: var(--co-accent);
}

.co-comfy-wf-outputs-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 17px;
  height: 17px;
  padding: 0 5px;
  border-radius: 999px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  color: var(--co-secondary-text);
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
  font-variant-numeric: tabular-nums;
  transition:
    color 0.16s ease,
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.co-comfy-wf-outputs-btn:hover .co-comfy-wf-outputs-count,
.co-comfy-wf-outputs-btn.has-unread .co-comfy-wf-outputs-count {
  border-color: rgba(59, 130, 246, 0.34);
  background: var(--co-selected);
  color: var(--co-accent);
}

:root[data-theme="dark"]
  .co-comfy-wf-outputs-btn:hover
  .co-comfy-wf-outputs-count,
:root[data-theme="dark"]
  .co-comfy-wf-outputs-btn.has-unread
  .co-comfy-wf-outputs-count {
  border-color: rgba(96, 165, 250, 0.38);
  color: var(--co-accent-strong);
}

.co-comfy-wf-outputs-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: var(--co-accent);
  flex-shrink: 0;
}

button.co-comfy-wf-cta:disabled {
  cursor: not-allowed;
}

.co-comfy-wf-grip:focus-visible,
.co-comfy-wf-pin-btn:focus-visible,
.co-comfy-wf-outputs-btn:focus-visible,
.co-comfy-wf-share-btn:focus-visible,
button.co-comfy-wf-cta:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: 1px;
}

.co-comfy-workflow-item:hover:not(.is-disabled):not(
    :has(
      .co-comfy-wf-actions:hover,
      .co-comfy-wf-share-btn:hover,
      .co-comfy-wf-outputs-btn:hover
    )
  )
  .co-comfy-wf-cta,
.co-comfy-workflow-item.is-selected .co-comfy-wf-cta {
  color: var(--co-accent);
}

.co-comfy-outputs-toolbar {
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

.co-comfy-outputs-filter-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  flex: 1 1 260px;
  min-width: 0;
}

.co-comfy-outputs-filter-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 550;
  color: var(--co-secondary-text);
  white-space: nowrap;
  flex-shrink: 0;
}

.co-comfy-outputs-filter-select {
  min-width: 190px;
  max-width: 320px;
  flex: 1 1 190px;
}

.co-comfy-outputs-filter-select :deep(.ant-select-selection-item) {
  display: flex;
  align-items: center;
  min-width: 0;
}

.co-comfy-outputs-filter-select :deep(.ant-select-selection-item)::after {
  display: none;
}

.co-comfy-outputs-filter-reset {
  padding-inline: 4px;
  font-size: 12.5px;
  flex-shrink: 0;
}

.co-comfy-outputs-view-segmented {
  flex-shrink: 0;
  margin-left: auto;
}

.co-comfy-outputs-view-seg-label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}

.co-comfy-outputs-query-bar {
  position: sticky;
  top: 0;
  z-index: 6;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 7px 10px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
}

.co-comfy-outputs-search-input {
  flex: 1 1 180px;
  min-width: 150px;
}

.co-comfy-outputs-search-icon {
  color: var(--co-muted);
}

.co-comfy-outputs-kind-select {
  width: 104px;
  flex: 0 0 auto;
}

.co-comfy-outputs-sort-select {
  width: 126px;
  flex: 0 0 auto;
}

.co-comfy-outputs-unread-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 24px;
  padding: 0 9px;
  border-radius: 6px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  color: var(--co-secondary-text);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease,
    color 0.14s ease;
}

.co-comfy-outputs-unread-toggle:hover {
  border-color: var(--co-accent);
  color: var(--co-text);
}

.co-comfy-outputs-unread-toggle.is-active {
  border-color: color-mix(in srgb, var(--co-accent, #3b82f6) 55%, transparent);
  background: color-mix(in srgb, var(--co-accent, #3b82f6) 14%, var(--co-surface));
  color: var(--co-accent, #3b82f6);
  font-weight: 600;
}

.co-comfy-outputs-unread-toggle .co-comfy-read-dot {
  width: 6px;
  height: 6px;
}

.co-comfy-outputs-local-reset {
  padding-inline: 4px;
  font-size: 12px;
  flex-shrink: 0;
}

.co-comfy-outputs-view-segmented-inline {
  margin-left: auto;
}

:global(.co-comfy-outputs-filter-opt) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  min-width: 0;
  overflow: hidden;
}

:global(.co-comfy-outputs-filter-opt-name) {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

:global(.co-comfy-outputs-filter-opt-meta) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
}

:global(.co-comfy-outputs-filter-opt-dot) {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: var(--co-accent);
  flex-shrink: 0;
}

:global(.co-comfy-outputs-filter-opt-count) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 17px;
  padding: 0 5px;
  border-radius: 999px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-secondary-text);
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.co-comfy-meta-tag {
  font-size: 12px;
  line-height: 18px;
  padding-inline: 8px;
}

/* Shared Drawer Header & Footer Polish */
:global(.co-comfy-param-drawer-root .ant-drawer-header),
:global(.co-comfy-outputs-drawer-root .ant-drawer-header) {
  gap: 12px;
}

:global(.ant-drawer.co-comfy-outputs-drawer-root .ant-drawer-header) {
  flex-wrap: wrap;
  row-gap: 8px;
}

:global(.ant-drawer.co-comfy-outputs-drawer-root .ant-drawer-header-title) {
  flex: 1 0 385px;
  min-width: 340px;
}

:global(.co-comfy-param-drawer-root .ant-drawer-title),
:global(.co-comfy-outputs-drawer-root .ant-drawer-title) {
  min-width: 0;
  overflow: hidden;
}

:global(.ant-drawer.co-comfy-outputs-drawer-root .ant-drawer-extra) {
  min-width: 0;
  flex: 0 1 auto;
}

:global(.ant-drawer.co-comfy-param-drawer-root .ant-drawer-wrapper-body:has(> .ant-drawer-footer) .ant-drawer-body) {
  padding-bottom: 42px !important;
}

:global(.ant-drawer.co-comfy-param-drawer-root .ant-drawer-footer),
:global(.ant-drawer.co-comfy-outputs-drawer-root .ant-drawer-footer) {
  position: relative;
  border-top: 1px solid var(--co-border-secondary);
  background: var(--co-elevated);
}

.co-comfy-outputs-drawer-footer {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;
  width: 100%;
}

.co-comfy-drawer-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  max-width: 100%;
}

.co-comfy-drawer-title-icon {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: var(--co-selected);
  color: var(--co-accent);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

:root[data-theme="dark"] .co-comfy-drawer-title-icon {
  color: var(--co-accent-strong);
}

.co-comfy-drawer-accent-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

:root[data-theme="dark"] .co-comfy-drawer-accent-icon {
  color: var(--co-accent-strong);
}

.co-comfy-drawer-title-text {
  min-width: 0;
  flex: 0 1 auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 15px;
  font-weight: 600;
  color: var(--co-text);
}

.co-comfy-drawer-title :deep(.ant-tag) {
  flex-shrink: 0;
  white-space: nowrap;
  word-break: keep-all;
  overflow-wrap: normal;
  padding-top: 0;
  padding-bottom: 0;
  line-height: 18px;
}

.co-comfy-drawer-more-trigger {
  position: relative;
  width: 30px;
  height: 30px;
  padding: 0 !important;
  border-radius: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--co-muted);
}

.co-comfy-drawer-more-trigger:hover,
.co-comfy-drawer-more-trigger.is-open {
  color: var(--co-text);
  background: var(--co-soft-hover);
}

.co-comfy-drawer-more-dot {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--co-accent);
  box-shadow: 0 0 0 1.5px var(--co-elevated);
  pointer-events: none;
}

/* Drawer 1: Workflow Parameter Configuration Drawer */
.co-comfy-param-drawer-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.co-comfy-beginner-guide {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 11px 14px;
  border-radius: 11px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
}

.co-comfy-beginner-guide-io {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 12.5px;
  font-weight: 550;
  line-height: 1.45;
  color: var(--co-text);
}

.co-comfy-beginner-guide-io-row {
  display: block;
}

.co-comfy-beginner-guide-hint {
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-comfy-drawer-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--co-secondary-text);
}

/* Dual-Option Video Engine Switcher (Built-in Digital Human) */
.co-comfy-engine-switcher {
  container-type: inline-size;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  width: 100%;
  box-sizing: border-box;
}

.co-comfy-engine-switcher-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 10px;
}

.co-comfy-engine-switcher-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
}

.co-comfy-engine-gpu-hint {
  font-size: 12px;
  line-height: 1.4;
  color: var(--co-muted);
}

.co-comfy-engine-options {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  align-items: stretch;
}

@container (max-width: 435px) {
  .co-comfy-engine-options {
    grid-template-columns: minmax(0, 1fr);
  }
}

.co-comfy-engine-option {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 5px;
  padding: 11px 12px;
  border-radius: 11px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  color: var(--co-text);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  min-width: 0;
  width: 100%;
  box-sizing: border-box;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    box-shadow 0.16s ease;
}

.co-comfy-engine-option:hover:not(:disabled):not(.is-selected) {
  border-color: var(--co-accent);
  background: var(--co-soft-hover);
}

.co-comfy-engine-option.is-selected {
  border-color: var(--co-accent);
  background: var(--co-selected);
  box-shadow: 0 0 0 1px var(--co-accent);
}

:root[data-theme="dark"] .co-comfy-engine-option.is-selected {
  box-shadow: 0 0 0 1px var(--co-focus-ring);
}

.co-comfy-engine-option:focus-visible,
.co-comfy-engine-option.is-selected:focus-visible,
:root[data-theme="dark"] .co-comfy-engine-option.is-selected:focus-visible {
  outline: 2px solid transparent;
  outline-offset: 2px;
  border-color: var(--co-focus);
  box-shadow:
    0 0 0 1px var(--co-accent),
    0 0 0 4px var(--co-focus-ring);
}

.co-comfy-engine-option:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.co-comfy-engine-option-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.co-comfy-engine-option-title-group {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  min-width: 0;
}

.co-comfy-engine-option-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-comfy-engine-badge {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  box-sizing: border-box;
  padding: 1px 6px;
  border-radius: 9999px;
  font-size: 11px;
  font-weight: 550;
  line-height: 1.45;
  white-space: normal;
  overflow-wrap: anywhere;
}

.co-comfy-engine-badge.is-recommended {
  background: var(--co-selected);
  color: var(--co-accent-strong);
  border: 1px solid var(--co-focus-ring);
}

.co-comfy-engine-option.is-selected .co-comfy-engine-badge.is-recommended {
  background: var(--co-surface);
}

.co-comfy-engine-badge.is-ready {
  background: var(--co-success-bg);
  color: var(--co-success-text);
  border: 1px solid var(--co-success-border);
}

.co-comfy-engine-check-icon {
  color: var(--co-accent);
  flex-shrink: 0;
  margin-top: 1px;
}

:root[data-theme="dark"] .co-comfy-engine-check-icon {
  color: var(--co-accent-strong);
}

.co-comfy-engine-radio-dot {
  width: 15px;
  height: 15px;
  border-radius: 9999px;
  border: 1.5px solid var(--co-input-border);
  background: transparent;
  flex-shrink: 0;
  margin-top: 2px;
  transition: border-color 0.16s ease;
}

.co-comfy-engine-option:hover:not(:disabled) .co-comfy-engine-radio-dot {
  border-color: var(--co-accent);
}

.co-comfy-engine-option-desc {
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-secondary-text);
  overflow-wrap: anywhere;
}

.co-comfy-engine-option-spec {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  margin-top: auto;
  padding-top: 4px;
}

.co-comfy-engine-option.is-selected .co-comfy-wf-spec-badge.is-engine {
  background: var(--co-surface);
  border-color: var(--co-border);
}

.co-comfy-engine-option.is-selected
  .co-comfy-wf-spec-badge.is-engine
  .co-comfy-wf-spec-value {
  color: var(--co-text);
}

:root[data-motion="reduce"] .co-comfy-workflow-item,
:root[data-motion="reduce"] .co-comfy-engine-option,
:root[data-motion="reduce"] .co-comfy-engine-radio-dot,
:root[data-motion="reduce"] .co-comfy-draft-status,
:root[data-motion="reduce"] .co-draft-status-fade-enter-active,
:root[data-motion="reduce"] .co-draft-status-fade-leave-active {
  transition: none;
}

:root[data-motion="reduce"] .co-comfy-workflow-item:hover:not(.is-disabled) {
  transform: none;
}

/* Minimalist Preflight & Pack Readiness Strip */
.co-comfy-preflight-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-comfy-preflight-strip {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 9px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  font-size: 12.5px;
  line-height: 1.48;
  color: var(--co-secondary-text);
}

.co-comfy-preflight-strip.is-warning {
  background: var(--co-warning-bg);
  border-color: var(--co-warning-border);
  color: var(--co-warning-text);
}

.co-comfy-preflight-strip.is-ready {
  background: var(--co-success-bg);
  border-color: var(--co-success-border);
  color: var(--co-success-text);
}

.co-comfy-preflight-icon {
  flex-shrink: 0;
  margin-top: 2px;
}

.co-comfy-preflight-text {
  min-width: 0;
  overflow-wrap: anywhere;
}

.co-comfy-param-form {
  display: flex;
  flex-direction: column;
  gap: 18px;
  min-width: 0;
}

.co-comfy-primary-fields {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.co-comfy-primary-fields :deep(.co-comfy-tts-strip),
.co-comfy-primary-fields :deep(.co-comfy-voice-preview-card) {
  margin-top: -6px;
}

.co-comfy-field-control {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.co-comfy-field-label-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
  font-weight: 550;
  color: var(--co-text);
}

/* Collapsible Advanced Settings Accordion */
.co-comfy-advanced-panel {
  border-radius: 12px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  overflow: hidden;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.co-comfy-advanced-panel.is-open {
  border-color: var(--co-border);
  background: var(--co-surface);
}

.co-comfy-advanced-toggle {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 14px;
  border: 0;
  background: transparent;
  cursor: pointer;
  text-align: left;
  font-family: inherit;
  color: var(--co-text);
  transition: background-color 0.15s ease;
}

.co-comfy-advanced-toggle:hover {
  background: var(--co-soft-hover);
}

.co-comfy-advanced-toggle:focus-visible {
  outline: none;
  box-shadow: inset 0 0 0 2px var(--co-focus-ring);
}

.co-comfy-advanced-toggle-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
  max-width: 100%;
  flex: 1;
}

.co-comfy-advanced-toggle-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-comfy-advanced-toggle-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--co-text);
  flex-shrink: 0;
}

.co-comfy-advanced-summary-chip {
  font-size: 12px;
  line-height: 1.35;
  color: var(--co-muted);
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  padding: 2px 9px;
  border-radius: 9999px;
  font-variant-numeric: tabular-nums;
  min-width: 0;
  flex: 0 1 auto;
  max-width: 100%;
  box-sizing: border-box;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-advanced-panel.is-open .co-comfy-advanced-summary-chip {
  background: var(--co-subtle);
}

.co-comfy-advanced-caret {
  color: var(--co-muted);
  flex-shrink: 0;
}

.co-comfy-advanced-body {
  padding: 14px;
  border-top: 1px solid var(--co-border-secondary);
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}

.co-comfy-advanced-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  align-items: start;
  min-width: 0;
}

.co-comfy-advanced-grid :deep(.is-wide) {
  grid-column: 1 / -1;
}

.co-comfy-specs-box {
  padding-top: 12px;
  border-top: 1px solid var(--co-border-secondary);
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  max-width: 100%;
}

.co-comfy-specs-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--co-muted);
}

.co-comfy-specs-pills {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
}

.co-comfy-form-divider {
  margin: 16px 0 14px;
}

.co-comfy-param-drawer-footer-shell {
  width: 100%;
}

.co-comfy-draft-status-bar {
  position: absolute;
  left: 16px;
  right: 16px;
  bottom: calc(100% + 8px);
  z-index: 4;
  pointer-events: none;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
}

.co-comfy-param-drawer-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-comfy-param-drawer-footer :deep(.ant-btn:not(.ant-btn-icon-only):not(.ant-btn-link):not(.ant-btn-text)) {
  padding-inline: 11px;
}

.co-comfy-param-drawer-footer-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.co-comfy-drawer-autorelease-mobile-btn {
  display: none;
}

.co-comfy-param-drawer-footer-right {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
  min-width: 0;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.co-comfy-drawer-run-wrap {
  display: inline-flex;
  align-items: center;
}

.co-comfy-drawer-oneshot-wrap {
  display: inline-flex;
  align-items: center;
}

.co-comfy-oneshot-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 10px;
  padding: 9px 12px;
  border-radius: 8px;
  background: color-mix(in srgb, var(--co-accent) 7%, var(--co-surface));
  border: 1px solid color-mix(in srgb, var(--co-accent) 30%, var(--co-border-secondary));
}

.co-comfy-oneshot-strip.is-armed {
  border-color: color-mix(in srgb, var(--co-accent) 42%, var(--co-border-secondary));
}

.co-comfy-oneshot-strip-left {
  display: flex;
  align-items: center;
  gap: 6px 8px;
  flex-wrap: wrap;
  flex: 1 1 240px;
  min-width: 0;
  font-size: 12.5px;
}

.co-comfy-oneshot-name {
  color: var(--co-text);
  font-weight: 600;
}

.co-comfy-oneshot-msg {
  color: var(--co-secondary-text);
}

.co-comfy-oneshot-strip-right {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-left: auto;
}

.co-comfy-oneshot-release-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  color: var(--co-secondary-text);
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  white-space: nowrap;
}

.co-comfy-drawer-oneshot-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
  padding: 7px 10px;
  border-radius: 7px;
  font-size: 12px;
  background: color-mix(in srgb, var(--co-accent) 7%, var(--co-surface));
  border: 1px solid color-mix(in srgb, var(--co-accent) 30%, var(--co-border-secondary));
}

.co-comfy-drawer-oneshot-banner-left {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1 1 180px;
}

.co-comfy-drawer-oneshot-banner-text {
  color: var(--co-secondary-text);
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-drawer-oneshot-banner-right {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
  flex-shrink: 0;
}

.co-comfy-autorelease-strip {
  flex: 1 0 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: nowrap;
  margin-top: 2px;
  padding: 8px 12px;
  border-radius: 7px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  transition:
    border-color 0.2s ease,
    background-color 0.2s ease;
}

.co-comfy-autorelease-strip.is-armed {
  border-color: color-mix(in srgb, var(--co-success) 42%, var(--co-border-secondary));
  background: color-mix(in srgb, var(--co-success) 6%, var(--co-surface));
}

.co-comfy-autorelease-strip.is-warning {
  border-color: color-mix(in srgb, var(--co-warning) 55%, var(--co-border-secondary));
  background: color-mix(in srgb, var(--co-warning) 8%, var(--co-surface));
}

.co-comfy-autorelease-strip-left {
  display: flex;
  align-items: center;
  gap: 4px 8px;
  flex-wrap: wrap;
  flex: 1 1 0;
  min-width: 0;
  font-size: 12.5px;
}

.co-comfy-autorelease-strip-left :deep(.ant-tag) {
  margin-inline-end: 0;
}

.co-comfy-autorelease-heading {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.co-comfy-autorelease-strip-right {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.co-comfy-autorelease-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-comfy-autorelease-strip.is-armed .co-comfy-autorelease-icon,
.co-comfy-drawer-autorelease-pill.is-armed .co-comfy-autorelease-icon,
.co-comfy-drawer-autorelease-mobile-btn.is-armed .co-comfy-autorelease-icon,
.co-comfy-autorelease-icon.is-armed {
  color: var(--co-success);
}

.co-comfy-autorelease-label {
  font-weight: 500;
  color: var(--co-text);
}

.co-comfy-autorelease-hint {
  font-size: 12px;
  color: var(--co-muted);
}

.co-comfy-autorelease-switch-wrap {
  display: inline-flex;
  align-items: center;
}

.co-comfy-drawer-autorelease-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 8px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  font-size: 12.5px;
  color: var(--co-text);
  user-select: none;
  transition:
    border-color 0.2s ease,
    background-color 0.2s ease;
}

.co-comfy-drawer-autorelease-pill.is-armed {
  border-color: color-mix(in srgb, var(--co-success) 45%, var(--co-border-secondary));
  background: color-mix(in srgb, var(--co-success) 8%, var(--co-subtle));
}

.co-comfy-drawer-autorelease-pill.is-disabled {
  opacity: 0.65;
}

.co-comfy-drawer-autorelease-text {
  font-weight: 500;
  white-space: nowrap;
}

.co-comfy-drive-offline-frame {
  width: 100%;
  min-height: 164px;
  padding: 18px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  text-align: center;
  background: color-mix(in srgb, var(--co-accent) 4%, var(--co-subtle));
}

.co-comfy-drive-offline-icon {
  color: var(--co-success);
  flex-shrink: 0;
}

.co-comfy-drive-offline-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-comfy-drive-offline-path {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 5px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-secondary-text);
}

.co-comfy-drive-linked-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.co-comfy-draft-status {
  display: inline-block;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.35;
  color: var(--co-muted);
  background: var(--co-elevated);
  border: 1px solid var(--co-border);
  border-radius: var(--co-radius-pill);
  padding: 2px 10px;
  box-shadow: var(--co-card-shadow);
  white-space: nowrap;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  user-select: none;
  transition:
    color 0.18s ease,
    opacity 0.28s ease;
}

.co-comfy-draft-status.is-saving {
  color: var(--co-muted);
}

.co-comfy-draft-status.is-saved {
  color: var(--co-success-text);
}

.co-comfy-draft-status.is-restored {
  color: var(--co-accent-strong);
}

.co-draft-status-fade-enter-active {
  transition: opacity 0.18s ease;
}

.co-draft-status-fade-leave-active {
  transition: opacity 0.3s ease;
}

.co-draft-status-fade-enter-from,
.co-draft-status-fade-leave-to {
  opacity: 0;
}

.co-comfy-drawer-run-btn {
  min-width: 112px;
  padding-inline: 12px !important;
}

.co-comfy-mobile-ar-sheet {
  width: min(296px, calc(100vw - 44px));
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-comfy-mobile-ar-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.co-comfy-mobile-ar-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
  min-width: 0;
}

.co-comfy-mobile-ar-desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--co-muted);
}

:global(.co-comfy-mobile-autorelease-popover .ant-popover-inner) {
  padding: 12px 14px;
  border-radius: 12px;
}

.co-comfy-pose3d-guard-copy {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.65;
  color: var(--co-secondary-text);
}

.co-comfy-import-modal-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
}

/* Drawer 2: Output Results Drawer */
.co-comfy-outputs-drawer-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 100%;
  min-width: 0;
}

.co-comfy-outputs-drive-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 500;
  padding-inline: 10px;
}

.co-comfy-outputs-drive-pill.is-connected {
  color: var(--co-success-text);
  background: var(--co-success-bg);
  border-color: var(--co-success-border);
}

.co-comfy-outputs-drive-pill.is-connected:hover:not(:disabled) {
  color: var(--co-success-text);
  border-color: var(--co-success);
}

.co-comfy-outputs-drive-pill.is-warning {
  color: var(--co-warning-text);
  background: var(--co-warning-bg);
  border-color: var(--co-warning-border);
}

.co-comfy-outputs-drive-pill.is-active {
  color: var(--co-accent);
  background: var(--co-selected);
  border-color: rgba(59, 130, 246, 0.28);
}

.co-comfy-outputs-storage-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 10px;
  padding: 10px 13px;
  border-radius: 11px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  color: var(--co-secondary-text);
  font-size: 12.5px;
  line-height: 1.5;
}

.co-comfy-outputs-storage-bar.is-connected {
  background: var(--co-success-bg);
  border-color: var(--co-success-border);
  color: var(--co-success-text);
}

.co-comfy-outputs-storage-bar.is-waiting {
  background: var(--co-warning-bg);
  border-color: var(--co-warning-border);
  color: var(--co-warning-text);
}

.co-comfy-outputs-storage-bar.is-active {
  background: var(--co-selected);
  border-color: rgba(59, 130, 246, 0.28);
  color: var(--co-text);
}

.co-comfy-outputs-storage-icon {
  flex-shrink: 0;
}

.co-comfy-outputs-storage-text {
  flex: 1 1 220px;
  min-width: 0;
  white-space: normal;
  overflow-wrap: break-word;
}

.co-comfy-outputs-storage-action {
  padding-inline: 0;
  height: auto;
  font-size: 12.5px;
  font-weight: 550;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.co-comfy-gallery-empty-wrap {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px 16px;
}

.co-comfy-gallery-empty-span {
  grid-column: 1 / -1;
}

.co-comfy-output-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(276px, 100%), 1fr));
  gap: 14px;
  align-items: stretch;
  min-width: 0;
}

/* Outputs Compact Scannable List View */
.co-comfy-output-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  container-type: inline-size;
  container-name: output-list;
}

.co-comfy-list-generating-row {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 11px 14px;
  border-radius: 12px;
  border: 1px solid var(--co-accent);
  background: var(--co-skeleton-card-bg);
  overflow: hidden;
}

.co-comfy-list-gen-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.co-comfy-list-gen-title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}

.co-comfy-list-gen-title strong {
  font-size: 13.5px;
  color: var(--co-text);
}

.co-comfy-list-gen-metrics {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-comfy-list-gen-track {
  height: 4px;
  border-radius: 999px;
  background: var(--co-border-secondary);
  overflow: hidden;
}

.co-comfy-list-gen-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--co-accent), var(--co-accent-hover));
  transition: width 0.3s ease;
}

.co-comfy-output-list-table {
  border-radius: 12px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  overflow: clip;
}

.co-comfy-output-list-head,
.co-comfy-output-list-main {
  display: grid;
  grid-template-columns:
    minmax(190px, 1fr)
    74px
    78px
    98px
    92px
    112px
    92px
    168px;
  align-items: center;
  column-gap: 8px;
  padding-inline: 12px;
  min-width: 0;
}

.co-comfy-output-list-head.has-select,
.co-comfy-output-list-main.has-select {
  grid-template-columns:
    22px
    minmax(170px, 1fr)
    74px
    78px
    98px
    92px
    112px
    92px
    168px;
}

.co-comfy-output-list-head.is-share-mode,
.co-comfy-output-list-main.is-share-mode {
  grid-template-columns:
    minmax(220px, 1fr)
    76px
    78px
    98px
    118px
    92px
    124px;
}

.co-comfy-output-list-head {
  position: sticky;
  top: 44px;
  z-index: 4;
  border-top-left-radius: 11px;
  border-top-right-radius: 11px;
  padding-block: 8px;
  background: var(--co-subtle);
  border-bottom: 1px solid var(--co-border-secondary);
  font-size: 11.5px;
  font-weight: 600;
  color: var(--co-secondary-text);
  user-select: none;
}

.co-comfy-list-sort-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: color 0.14s ease;
}

.co-comfy-list-sort-btn.is-align-right {
  margin-left: auto;
}

.co-comfy-list-sort-btn:hover,
.co-comfy-list-sort-btn.is-active {
  color: var(--co-accent);
}

.co-comfy-sort-idle {
  opacity: 0.45;
}

.co-comfy-output-list-row {
  border-bottom: 1px solid var(--co-border-secondary);
  transition: background-color 0.14s ease, box-shadow 0.14s ease;
}

.co-comfy-output-list-row:last-child {
  border-bottom: 0;
}

.co-comfy-output-list-row:hover {
  background: var(--co-soft-hover, var(--co-hover));
}

.co-comfy-output-list-row.is-unread {
  box-shadow: inset 3px 0 0 var(--co-accent, #3b82f6);
}

.co-comfy-output-list-row.is-selectable {
  cursor: pointer;
}

.co-comfy-output-list-row.is-selected {
  background: color-mix(in srgb, var(--co-accent) 9%, var(--co-surface));
}

.co-comfy-output-list-main {
  padding-block: 9px;
}

.co-comfy-output-list-skeleton-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
}

.co-comfy-list-skeleton-lines {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.co-comfy-list-col-select {
  display: flex;
  align-items: center;
  justify-content: center;
}

.co-comfy-list-col-work {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.co-comfy-list-thumb {
  position: relative;
  width: 44px;
  height: 44px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  color: var(--co-secondary-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  overflow: hidden;
  flex-shrink: 0;
  cursor: pointer;
  transition: border-color 0.14s ease, transform 0.14s ease;
}

.co-comfy-list-thumb:hover {
  border-color: var(--co-accent);
  color: var(--co-accent);
}

.co-comfy-list-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center top;
  display: block;
}

.co-comfy-list-thumb-count {
  position: absolute;
  right: 2px;
  bottom: 2px;
  min-width: 16px;
  height: 15px;
  padding: 0 4px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.78);
  color: #ffffff;
  font-size: 10px;
  font-weight: 700;
  line-height: 15px;
  text-align: center;
  pointer-events: none;
}

.co-comfy-list-work-info {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-comfy-list-title-line {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.co-comfy-list-title-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--co-text);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.35;
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
  cursor: pointer;
  transition: color 0.14s ease;
}

.co-comfy-list-title-btn:hover {
  color: var(--co-accent);
}

.co-comfy-list-subline {
  display: flex;
  align-items: center;
  min-width: 0;
  font-size: 11.5px;
  line-height: 1.35;
}

.co-comfy-list-filename {
  display: block;
  max-width: 100%;
  color: var(--co-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-list-summary {
  margin: 0;
  font-size: 11px;
  line-height: 1.3;
  color: var(--co-secondary-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.co-comfy-list-inline-source {
  display: none;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 3px;
}

.co-comfy-list-col-type {
  display: flex;
  align-items: center;
  min-width: 0;
}

.co-comfy-list-type-tag {
  margin-inline-end: 0 !important;
  font-size: 11.5px;
  line-height: 18px;
  padding-inline: 6px;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-list-col-size,
.co-comfy-list-col-elapsed {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  color: var(--co-text);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.co-comfy-list-cell-truncate {
  display: block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-list-col-elapsed {
  color: var(--co-secondary-text);
}

.co-comfy-list-col-cu {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
}

.co-comfy-list-cu-pill {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 6px;
  border-radius: 6px;
  font-size: 11.5px;
  line-height: 18px;
  white-space: nowrap;
  color: var(--co-warning-text);
  background: var(--co-warning-bg);
  border: 1px solid var(--co-warning-border);
  font-variant-numeric: tabular-nums;
}

.co-comfy-list-col-source {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  min-width: 0;
}

.co-comfy-list-mini-tag {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-inline-end: 0 !important;
  padding-inline: 5px;
  font-size: 11px;
  line-height: 18px;
  white-space: nowrap;
}

.co-comfy-list-prov-toggle {
  padding: 0 6px;
  font-size: 11px;
  line-height: 18px;
  max-width: 100%;
}

.co-comfy-list-prov-toggle .co-comfy-prov-hint {
  max-width: 92px;
}

.co-comfy-list-local-label {
  font-size: 11.5px;
  color: var(--co-muted);
  white-space: nowrap;
}

.co-comfy-list-col-time {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
  overflow: hidden;
}

.co-comfy-list-time-stack {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  line-height: 1.28;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.co-comfy-list-time-date {
  font-size: 11px;
  color: var(--co-muted);
}

.co-comfy-list-time-sep {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
}

.co-comfy-list-time-clock {
  font-size: 11.5px;
  color: var(--co-text);
}

.co-comfy-list-col-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  flex-wrap: nowrap;
}

.co-comfy-list-muted-dash {
  color: var(--co-muted);
  font-size: 12px;
}

.co-comfy-list-mobile-meta {
  display: none;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px 8px;
}

.co-comfy-list-mobile-chip {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11.5px;
  color: var(--co-secondary-text);
  font-variant-numeric: tabular-nums;
}

.co-comfy-list-prov-drawer {
  margin: 0 12px 10px 38px;
}

@container output-list (max-width: 940px) {
  .co-comfy-output-list-head,
  .co-comfy-output-list-main {
    grid-template-columns:
      minmax(180px, 1fr)
      74px
      68px
      80px
      92px
      82px
      156px;
    column-gap: 8px;
  }

  .co-comfy-output-list-head.has-select,
  .co-comfy-output-list-main.has-select {
    grid-template-columns:
      22px
      minmax(158px, 1fr)
      74px
      68px
      80px
      92px
      82px
      156px;
  }

  .co-comfy-output-list-head.is-share-mode,
  .co-comfy-output-list-main.is-share-mode {
    grid-template-columns:
      minmax(196px, 1fr)
      76px
      70px
      82px
      84px
      124px;
  }

  .co-comfy-list-col-source {
    display: none;
  }

  .co-comfy-list-inline-source {
    display: flex;
  }
}

@container output-list (max-width: 799px) {
  .co-comfy-output-list-head {
    display: none;
  }

  .co-comfy-output-list-main,
  .co-comfy-output-list-main.is-share-mode {
    grid-template-columns: minmax(0, 1fr);
    row-gap: 7px;
    padding: 10px 12px;
  }

  .co-comfy-output-list-main.has-select {
    grid-template-columns: 22px minmax(0, 1fr);
    column-gap: 8px;
  }

  .co-comfy-list-col-type,
  .co-comfy-list-col-size,
  .co-comfy-list-col-elapsed,
  .co-comfy-list-col-cu,
  .co-comfy-list-col-source,
  .co-comfy-list-col-time,
  .co-comfy-list-inline-source {
    display: none;
  }

  .co-comfy-list-mobile-meta {
    display: flex;
    grid-column: 1 / -1;
    grid-row: 2;
  }

  .co-comfy-list-col-actions {
    grid-column: 1 / -1;
    grid-row: 3;
    justify-content: flex-end;
    padding-top: 6px;
    border-top: 1px dashed var(--co-border-secondary);
    gap: 6px;
  }

  .co-comfy-list-prov-drawer {
    margin: 0 10px 10px 10px;
  }
}

.co-comfy-output-item {
  border-radius: 14px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  overflow: hidden;
  min-width: 0;
  max-width: 100%;
  display: flex;
  flex-direction: column;
  container-type: inline-size;
  container-name: output-card;
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}

.co-comfy-output-item:hover {
  border-color: var(--co-accent);
  box-shadow: var(--co-card-shadow-hover);
}

.co-comfy-output-item.is-selectable .co-comfy-output-frame {
  cursor: pointer;
}

.co-comfy-output-item.is-selectable .co-comfy-output-frame video,
.co-comfy-output-item.is-selectable .co-comfy-output-frame audio,
.co-comfy-output-item.is-selectable .co-comfy-output-frame .co-comfy-preview-trigger,
.co-comfy-output-item.is-selectable .co-comfy-output-frame .co-comfy-drive-offline-frame .ant-btn {
  pointer-events: none;
}

.co-comfy-output-item.is-selected {
  border-color: var(--co-accent);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--co-accent) 24%, transparent);
}

.co-comfy-outputs-shares-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.co-comfy-share-count-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 17px;
  height: 17px;
  padding: 0 5px;
  border-radius: 9999px;
  background: var(--co-accent);
  color: #ffffff;
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
}

.co-comfy-multiselect-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 14px;
  margin-bottom: 12px;
  border-radius: 12px;
  border: 1px solid color-mix(in srgb, var(--co-accent) 36%, var(--co-border));
  background: color-mix(in srgb, var(--co-accent) 7%, var(--co-surface));
  position: sticky;
  top: 0;
  z-index: 7;
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
}

.co-comfy-multiselect-summary {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
}

.co-comfy-select-overlay {
  position: absolute;
  top: 8px;
  left: 8px;
  z-index: 4;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 4px 6px;
  border-radius: 8px;
  background: color-mix(in srgb, var(--co-surface) 90%, transparent);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.14);
  pointer-events: none;
}

.co-comfy-output-frame {
  position: relative;
  min-height: 164px;
  background: var(--co-subtle);
  border-bottom: 1px solid var(--co-border-secondary);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.co-comfy-output-frame.is-zoomable,
.co-comfy-album-frame {
  cursor: pointer;
}

.co-comfy-album-frame {
  height: 220px;
  padding: 0;
  display: block;
}

.co-comfy-album-collage {
  width: 100%;
  height: 100%;
  display: grid;
  gap: 2px;
  background: var(--co-border-secondary);
}

.co-comfy-album-collage.is-count-1 {
  grid-template-columns: 1fr;
  grid-template-rows: 1fr;
}

.co-comfy-album-collage.is-count-2 {
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr;
}

.co-comfy-album-collage.is-count-3 {
  grid-template-columns: 1.35fr 1fr;
  grid-template-rows: 1fr 1fr;
}

.co-comfy-album-collage.is-count-3 .co-comfy-album-tile:first-child {
  grid-row: 1 / span 2;
}

.co-comfy-album-collage.is-count-4 {
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
}

.co-comfy-album-tile {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  background: var(--co-subtle);
}

.co-comfy-album-tile img {
  width: 100%;
  height: 100%;
  max-height: none;
  object-fit: cover;
  object-position: center top;
  display: block;
  transition: transform 0.24s ease;
}

.co-comfy-album-frame:hover .co-comfy-album-tile img {
  transform: scale(1.03);
}

.co-comfy-album-tile-media-fallback {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--co-muted);
  background: var(--co-subtle);
}

.co-comfy-album-more-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(15, 23, 42, 0.54);
  color: #ffffff;
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.02em;
  backdrop-filter: blur(2px);
  -webkit-backdrop-filter: blur(2px);
}

.co-comfy-album-count-pill {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 3;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 9px;
  border-radius: 9999px;
  background: rgba(15, 23, 42, 0.72);
  color: #ffffff;
  font-size: 11.5px;
  font-weight: 600;
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  pointer-events: none;
}

.co-comfy-album-hover-pill {
  position: absolute;
  right: 8px;
  bottom: 8px;
  z-index: 3;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: 9999px;
  background: rgba(15, 23, 42, 0.76);
  color: #ffffff;
  font-size: 11.5px;
  font-weight: 500;
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  opacity: 0;
  transform: translateY(3px);
  transition: opacity 0.16s ease, transform 0.16s ease;
  pointer-events: none;
}

.co-comfy-album-frame:hover .co-comfy-album-hover-pill,
.co-comfy-album-frame:focus-visible .co-comfy-album-hover-pill,
.co-comfy-output-frame.is-zoomable:hover .co-comfy-album-hover-pill,
.co-comfy-output-frame.is-zoomable:focus-visible .co-comfy-album-hover-pill {
  opacity: 1;
  transform: translateY(0);
}

.co-comfy-album-frame:focus-visible,
.co-comfy-output-frame.is-zoomable:focus-visible {
  outline: 2px solid var(--co-accent);
  outline-offset: -2px;
}

.co-comfy-output-frame:not(.co-comfy-album-frame) > img,
.co-comfy-output-frame:not(.co-comfy-album-frame) > video {
  width: 100%;
  max-height: 240px;
  object-fit: contain;
  display: block;
}

.co-comfy-audio-box {
  width: 100%;
  padding: 20px 14px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.co-comfy-audio-icon {
  color: var(--co-accent);
}

:root[data-theme="dark"] .co-comfy-audio-icon {
  color: var(--co-accent-strong);
}

.co-comfy-preview-large-notice {
  width: 100%;
  min-height: 164px;
  padding: 18px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  text-align: center;
  color: var(--co-secondary-text);
}

.co-comfy-preview-large-notice p {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.5;
  max-width: 240px;
}

.co-comfy-preview-large-icon {
  color: var(--co-muted);
  flex-shrink: 0;
}

.co-comfy-audio-box audio {
  width: 100%;
}

.co-comfy-preview-loading {
  position: relative;
  width: 100%;
  min-height: 164px;
  aspect-ratio: 16 / 10;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  font-size: 12.5px;
  color: var(--co-secondary-text);
}

.co-comfy-output-skeleton {
  background: var(--co-skeleton-card-bg);
  pointer-events: none;
}

.co-comfy-output-skeleton:hover {
  border-color: var(--co-border-secondary);
  box-shadow: none;
}

.co-comfy-output-frame-sk,
.co-comfy-gen-frame {
  position: relative;
  aspect-ratio: 16 / 10;
}

.co-comfy-output-generating {
  border-color: var(--co-accent);
  background: var(--co-skeleton-card-bg);
}

.co-comfy-output-generating .co-comfy-gen-frame {
  aspect-ratio: auto;
  min-height: 220px;
  flex: 1 1 auto;
}

.co-comfy-output-generating .co-comfy-gen-frame :deep(.co-skeleton) {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}

.co-comfy-output-generating .co-comfy-output-body {
  flex: 0 0 auto;
}

.co-comfy-preview-pill {
  position: absolute;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  border-radius: 9999px;
  border: 1px solid var(--co-border-secondary);
  background: color-mix(in srgb, var(--co-surface) 84%, transparent);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  color: var(--co-text);
  font-size: 12px;
  font-weight: 500;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.08);
  pointer-events: none;
}

.co-comfy-stream-buffering-pill {
  top: 10px;
  left: 50%;
  transform: translateX(-50%);
}

.co-comfy-gen-sparkle {
  color: var(--co-accent);
}

.co-comfy-gen-message {
  margin: 0;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-secondary-text);
  overflow-wrap: anywhere;
}

.co-comfy-gen-bar {
  position: absolute;
  left: 0;
  bottom: 0;
  height: 3px;
  background: linear-gradient(90deg, var(--co-accent), var(--co-accent-hover));
  transition: width 0.3s ease;
  z-index: 2;
}

.co-comfy-wf-skeleton {
  gap: 12px;
  padding: 18px 20px;
  background: var(--co-skeleton-card-bg);
  cursor: default;
  pointer-events: none;
  box-shadow: none;
}

.co-comfy-wf-skeleton:hover {
  border-color: var(--co-border-secondary);
  box-shadow: none;
  transform: none;
}

.co-comfy-wf-sk-desc {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-comfy-host-sk {
  flex: 1;
  display: inline-flex;
  align-items: center;
  min-height: 20px;
}

.co-comfy-canvas-connecting {
  margin-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-comfy-canvas-connecting-note {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  border-radius: 10px;
  border: 1px dashed var(--co-border);
  background: var(--co-subtle);
  font-size: 12.5px;
  color: var(--co-secondary-text);
}

.co-comfy-canvas-launch-skeleton {
  margin-top: 0;
}

.co-comfy-preview-trigger {
  width: 100%;
  min-height: 164px;
  border: 0;
  background: transparent;
  color: var(--co-secondary-text);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 18px;
  font-size: 13px;
  cursor: pointer;
  transition:
    background 0.15s ease,
    color 0.15s ease;
}

.co-comfy-preview-trigger:hover:not(:disabled) {
  background: var(--co-hover);
  color: var(--co-accent);
}

.co-comfy-preview-trigger:focus-visible {
  outline: 2px solid var(--co-accent);
  outline-offset: -2px;
}

.co-comfy-preview-trigger:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.co-comfy-output-body {
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  flex: 1;
  gap: 6px;
  min-width: 0;
}

.co-comfy-output-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.co-comfy-output-title-row strong {
  font-size: 14px;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
  flex: 1;
}

.co-comfy-output-title-row :deep(.ant-tag) {
  margin-inline-end: 0;
  flex-shrink: 0;
  white-space: nowrap;
}

.co-comfy-output-filename {
  display: block;
  max-width: 100%;
  font-size: 12px;
  color: var(--co-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-output-time {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  width: fit-content;
  max-width: 100%;
  font-size: 11.5px;
  line-height: 1.35;
  color: var(--co-secondary-text);
  font-variant-numeric: tabular-nums;
}

.co-comfy-output-time svg {
  flex-shrink: 0;
  color: var(--co-muted);
}

.co-comfy-output-meta-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
}

.co-comfy-output-meta-tags :deep(.ant-tag) {
  margin-inline-end: 0;
}

.co-comfy-cu-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--co-warning-text);
  background: var(--co-warning-bg);
  border-color: var(--co-warning-border);
  font-variant-numeric: tabular-nums;
}

.co-comfy-output-error {
  margin-top: 4px;
}

.co-comfy-output-actions {
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid var(--co-border-secondary);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  flex-wrap: nowrap;
  min-width: 0;
}

.co-comfy-action-primary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex-shrink: 1;
}

.co-comfy-action-utils {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.co-comfy-primary-action-btn {
  height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  padding-inline: 8px !important;
  white-space: nowrap;
  flex-shrink: 0;
}

.co-comfy-icon-action-btn {
  width: 28px;
  min-width: 28px;
  height: 28px;
  padding: 0 !important;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.co-comfy-icon-action-btn :deep(.ant-btn-icon) {
  margin-inline-end: 0 !important;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.co-comfy-icon-badge {
  position: relative;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  user-select: none;
}

.co-comfy-icon-badge.is-saved {
  color: var(--co-success-text);
  background: var(--co-success-bg);
  border: 1px solid var(--co-success-border);
}

.co-comfy-output-export-group {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 6px;
  min-width: 0;
  flex: 1;
}

.co-comfy-shared-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.co-comfy-share-saved-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 9px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  color: var(--co-success-text);
  background: var(--co-success-bg);
  border: 1px solid var(--co-success-border);
  user-select: none;
  white-space: nowrap;
}

.co-comfy-export-drive-btn.is-exported {
  color: var(--co-success-text);
  background: var(--co-success-bg);
  border-color: var(--co-success-border);
}

.co-comfy-export-drive-btn.is-exported:hover:not(:disabled) {
  color: var(--co-success-text);
  border-color: var(--co-success);
}

.co-comfy-output-delete-btn {
  flex-shrink: 0;
  width: 28px;
  height: 28px;
  padding-inline: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

@container output-card (max-width: 308px) {
  .co-comfy-action-label {
    position: absolute;
    width: 1px;
    height: 1px;
    padding: 0;
    margin: -1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
    border: 0;
  }

  .co-comfy-primary-action-btn {
    width: 28px;
    min-width: 28px;
    padding-inline: 0 !important;
    gap: 0;
  }

  .co-comfy-primary-action-btn :deep(.ant-btn-icon) {
    margin-inline-end: 0 !important;
  }
}

@container output-card (max-width: 192px) {
  .co-comfy-output-actions {
    flex-wrap: wrap;
    row-gap: 6px;
  }
}

/* Tab 2: Native Canvas */
.co-comfy-canvas-section {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.co-comfy-canvas-security-alert {
  border-radius: 10px;
}

.co-comfy-canvas-banner-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.co-comfy-canvas-banner-head h2 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--co-text);
}

.co-comfy-canvas-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
  align-items: stretch;
}

.co-comfy-canvas-help {
  margin: 0;
  font-size: 13px;
  line-height: 1.65;
  color: var(--co-muted);
}

.co-comfy-named-fields {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-comfy-canvas-guide {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  font-size: 13px;
  color: var(--co-secondary-text);
}

.co-comfy-canvas-guide summary {
  cursor: pointer;
  font-weight: 500;
  color: var(--co-text);
}

.co-comfy-canvas-guide ol {
  margin: 8px 0 0;
  padding-left: 18px;
  line-height: 1.7;
}

.co-comfy-canvas-guide code {
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  font-family: var(--co-font-mono);
  font-size: 12px;
}

.co-comfy-canvas-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}

.co-comfy-metric-tile {
  padding: 12px 14px;
  border-radius: 12px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.co-comfy-metric-tile span {
  font-size: 12px;
  color: var(--co-muted);
}

.co-comfy-metric-tile strong {
  font-size: 15px;
  font-weight: 600;
  color: var(--co-text);
}

.co-comfy-host-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-comfy-host-label {
  font-size: 13px;
  font-weight: 500;
  color: var(--co-secondary-text);
}

.co-comfy-host-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
  padding: 9px 14px;
  border-radius: 12px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
}

.co-comfy-host-box code {
  flex: 1 1 auto;
  min-width: 0;
  font-size: 13px;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-host-box :deep(.ant-tag) {
  flex-shrink: 0;
  white-space: nowrap;
  word-break: keep-all;
  overflow-wrap: normal;
  margin-inline-end: 0;
}

.co-comfy-canvas-launch-actions {
  margin-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-comfy-canvas-secondary-row {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  gap: 8px;
}

.co-comfy-canvas-waiting {
  margin-top: 14px;
  padding: 14px;
  border-radius: 8px;
  background: var(--co-subtle);
  border: 1px dashed var(--co-border);
  display: flex;
  align-items: center;
  gap: 12px;
}

.co-comfy-canvas-waiting p {
  margin: 0;
  font-size: 13px;
  line-height: 1.65;
  color: var(--co-secondary-text);
}

.co-comfy-canvas-dev-tip {
  margin-top: 16px;
  border-radius: 8px;
}

.co-comfy-dev-tip-copy {
  margin: 0 0 6px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--co-secondary-text);
}

/* Import Modal */
:global(.co-comfy-import-modal-wrap .ant-modal-content) {
  display: flex;
  flex-direction: column;
  max-height: calc(100dvh - 24px);
}

:global(.co-comfy-import-modal-wrap .ant-modal-header),
:global(.co-comfy-import-modal-wrap .ant-modal-footer) {
  flex-shrink: 0;
}

:global(.co-comfy-import-modal-wrap .ant-modal-body) {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.co-comfy-import-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 4px;
}

.co-comfy-import-intro {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--co-muted);
}

.co-comfy-import-dropzone {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1.5px dashed var(--co-border);
  background: var(--co-subtle);
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background 0.16s ease;
}

.co-comfy-import-dropzone:hover,
.co-comfy-import-dropzone.is-dragging {
  border-color: var(--co-accent);
  background: var(--co-hover);
}

.co-comfy-import-dropzone.is-disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.co-comfy-import-drop-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-comfy-import-drop-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-comfy-import-drop-copy strong {
  font-size: 14px;
  font-weight: 550;
  color: var(--co-text);
}

.co-comfy-import-drop-copy small {
  font-size: 12px;
  color: var(--co-muted);
}

.co-comfy-import-dropzone :deep(.ant-btn) {
  flex-shrink: 0;
}

.co-comfy-json-input {
  font-family: var(--co-font-mono);
  font-size: 13px;
  line-height: 1.55;
}

@media (max-width: 860px) {
  .co-comfy-canvas-grid,
  .co-comfy-canvas-metrics {
    grid-template-columns: 1fr;
  }

  .co-comfy-canvas-secondary-row {
    grid-auto-flow: row;
    grid-template-columns: 1fr;
  }

  .co-comfy-task-download-meta {
    flex-wrap: wrap;
    gap: 4px 10px;
  }

  .co-comfy-meta-dot {
    display: none;
  }

  .co-comfy-task-download-file {
    flex: 1 0 100%;
  }

  .co-comfy-engine-actions {
    width: 100%;
    margin-left: 0;
  }
}

@media (max-width: 680px) {
  .co-comfy-wf-outputs-btn,
  .co-comfy-wf-share-btn,
  button.co-comfy-wf-cta {
    height: 30px;
  }

  .co-comfy-outputs-toolbar {
    gap: 8px;
    padding: 7px 10px;
  }

  .co-comfy-outputs-filter-bar {
    flex: 1 1 140px;
    gap: 6px;
  }

  .co-comfy-outputs-filter-label > span {
    display: none;
  }

  .co-comfy-outputs-filter-select {
    min-width: 0;
    max-width: none;
    flex: 1 1 120px;
  }

  .co-comfy-outputs-search-input {
    flex: 1 1 100%;
  }

  .co-comfy-outputs-kind-select,
  .co-comfy-outputs-sort-select {
    flex: 1 1 112px;
    width: auto;
  }

  .co-comfy-task-head-main {
    flex: 1 1 100%;
  }

  .co-comfy-task-metrics {
    width: 100%;
    justify-content: space-between;
  }

  .co-comfy-tabs :deep(.ant-tabs-nav .ant-tabs-tab) {
    padding: 5px 9px !important;
    font-size: 12.5px;
  }

  .co-comfy-tab-label {
    gap: 5px;
  }

  .co-comfy-import-dropzone {
    flex-direction: column;
    align-items: flex-start;
    gap: 8px;
  }

  .co-comfy-import-drop-copy {
    width: 100%;
  }

  .co-comfy-import-dropzone :deep(.ant-btn) {
    width: 100%;
  }

  :global(.co-comfy-import-modal-wrap #comfy-import-json) {
    max-height: 150px;
  }

  :global(.ant-drawer.co-comfy-param-drawer-root .ant-drawer-header) {
    gap: 6px;
  }

  :global(.ant-drawer.co-comfy-param-drawer-root .ant-drawer-header-title) {
    flex: 1 1 0;
    min-width: 0;
    overflow: hidden;
  }

  :global(.ant-drawer.co-comfy-param-drawer-root .ant-drawer-extra) {
    flex: 0 0 auto;
    max-width: none;
  }

  :global(.ant-drawer.co-comfy-outputs-drawer-root .ant-drawer-header) {
    flex-wrap: wrap;
    row-gap: 8px;
  }

  :global(.ant-drawer.co-comfy-outputs-drawer-root .ant-drawer-header-title) {
    flex: 1 1 100%;
    min-width: 0;
  }

  :global(.ant-drawer.co-comfy-outputs-drawer-root .ant-drawer-extra) {
    width: 100%;
    max-width: 100%;
    flex: 0 0 100%;
  }

  :global(.ant-drawer.co-comfy-outputs-drawer-root .ant-drawer-extra .ant-space) {
    justify-content: flex-start;
  }

  .co-comfy-draft-status-bar {
    justify-content: flex-start;
  }

  .co-comfy-param-drawer-footer {
    flex-wrap: nowrap;
    gap: 6px;
    width: 100%;
  }

  .co-comfy-drawer-autorelease-pill {
    display: none !important;
  }

  .co-comfy-param-drawer-footer-left {
    gap: 6px;
  }

  .co-comfy-drawer-close-btn {
    height: 36px;
    flex-shrink: 0;
    padding-inline: 10px !important;
    white-space: nowrap;
  }

  .co-comfy-drawer-autorelease-mobile-btn {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    padding: 0 !important;
    flex-shrink: 0;
    border-radius: var(--co-radius);
    border-color: var(--co-border-secondary);
    background: var(--co-subtle);
  }

  .co-comfy-drawer-autorelease-mobile-btn.ant-btn-default.is-armed,
  .co-comfy-drawer-autorelease-mobile-btn.ant-btn-default.is-armed:hover:not(:disabled),
  :root[data-theme="dark"] .co-comfy-drawer-autorelease-mobile-btn.ant-btn-default.is-armed,
  :root[data-theme="dark"] .co-comfy-drawer-autorelease-mobile-btn.ant-btn-default.is-armed:hover:not(:disabled) {
    border-color: color-mix(in srgb, var(--co-success) 52%, var(--co-border-secondary));
    background: color-mix(in srgb, var(--co-success) 12%, var(--co-subtle));
  }

  .co-comfy-drawer-autorelease-mobile-btn.is-disabled .co-comfy-autorelease-icon {
    opacity: 0.55;
  }

  .co-comfy-mobile-ar-dot {
    position: absolute;
    top: 4px;
    right: 4px;
    width: 7px;
    height: 7px;
    border-radius: 9999px;
    background: var(--co-success);
    box-shadow: 0 0 0 1.5px var(--co-elevated);
  }

  .co-comfy-drawer-cancel-btn {
    height: 36px;
    flex-shrink: 0;
    padding-inline: 9px !important;
    white-space: nowrap;
  }

  .co-comfy-drawer-queue-btn {
    height: 36px;
    flex-shrink: 0;
    padding-inline: 8px !important;
    white-space: nowrap;
  }

  .co-comfy-param-drawer-footer-right {
    flex: 1 1 0;
    min-width: 0;
    margin-left: 0;
    flex-wrap: nowrap;
    gap: 6px;
  }

  .co-comfy-drawer-run-wrap {
    flex: 1 1 0;
    min-width: 0;
    display: flex;
  }

  .co-comfy-drawer-run-wrap > * {
    width: 100% !important;
    max-width: 100%;
    min-width: 0;
  }

  .co-comfy-drawer-run-btn {
    width: 100%;
    min-width: 0;
    height: 36px;
    padding-inline: 10px !important;
    overflow: hidden;
  }

  .co-comfy-drawer-run-btn :deep(> span:not(.ant-btn-icon)) {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .co-comfy-drawer-oneshot-wrap {
    flex: 1 1 0;
    min-width: 0;
    display: flex;
  }

  .co-comfy-drawer-oneshot-wrap > * {
    width: 100% !important;
    max-width: 100%;
    min-width: 0;
  }

  .co-comfy-drawer-oneshot-btn {
    width: 100%;
    min-width: 0;
    height: 36px;
    padding-inline: 10px !important;
    overflow: hidden;
  }

  .co-comfy-drawer-oneshot-btn :deep(> span:not(.ant-btn-icon)) {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .co-comfy-import-modal-footer {
    width: 100%;
    flex-wrap: nowrap;
    gap: 8px;
  }

  .co-comfy-import-modal-footer > :first-child {
    flex-shrink: 0;
  }

  .co-comfy-import-modal-footer > :last-child {
    flex: 1 1 0;
    min-width: 0;
  }
}

@media (max-width: 560px) {
  .co-comfy-engine-option-spec {
    gap: 4px;
  }

  .co-comfy-advanced-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 440px) {
  :global(.ant-drawer.co-comfy-param-drawer-root .ant-drawer-close) {
    margin-inline-end: 8px;
  }

  .co-comfy-drawer-title {
    gap: 5px;
  }

  .co-comfy-outputs-drawer-title {
    flex-wrap: wrap;
    row-gap: 4px;
  }

  .co-comfy-outputs-drawer-title .co-comfy-drawer-title-text {
    flex: 0 0 auto;
    max-width: 100%;
  }
}

/* Workflow FIFO Queue Strips, Badges & Batch Output Summaries */
.co-comfy-queue-strip {
  flex: 1 0 100%;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  overflow: hidden;
}

.co-comfy-outputs-queue-strip {
  grid-column: 1 / -1;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  overflow: hidden;
}

.co-comfy-queue-strip-toggle {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 12px;
  border: 0;
  background: transparent;
  color: var(--co-text);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  text-align: left;
  transition: background-color 0.16s ease;
}

.co-comfy-queue-strip-toggle:hover {
  background: var(--co-soft-hover);
}

.co-comfy-queue-strip-title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  color: var(--co-text);
}

.co-comfy-queue-strip-title :deep(svg) {
  color: var(--co-accent);
  flex: 0 0 auto;
}

.co-comfy-queue-strip-action {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex: 0 0 auto;
  font-size: 12px;
  color: var(--co-accent);
  font-weight: 500;
}

.co-comfy-queue-strip-body {
  padding: 0 12px 10px;
  border-top: 1px solid var(--co-border-secondary);
  padding-top: 10px;
}

.co-comfy-share-queue-box {
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-comfy-share-queue-box.has-running-above {
  margin-top: 10px;
}

.co-comfy-share-queue-ahead {
  margin: 0;
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: var(--co-secondary-text);
}

.co-comfy-share-queue-ahead :deep(svg) {
  color: var(--co-accent);
  flex: 0 0 auto;
}

.co-comfy-drawer-queue-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

@media (max-width: 520px) {
  .co-comfy-drawer-queue-btn.is-empty-queue {
    width: 36px;
    min-width: 36px;
    padding-inline: 0 !important;
    justify-content: center;
    gap: 0;
  }

  .co-comfy-drawer-queue-btn.is-empty-queue .co-comfy-drawer-queue-label {
    display: none;
  }

  .co-comfy-drawer-queue-btn.is-empty-queue :deep(.ant-btn-icon) {
    margin-inline-end: 0 !important;
  }
}

.co-comfy-output-summary {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.35;
  color: var(--co-secondary-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-fashion-engine-switcher {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--co-radius-md, 12px);
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
}

.co-fashion-engine-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}

.co-fashion-engine-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-fashion-api-config-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
}

.co-fashion-api-config-btn:hover {
  border-color: var(--co-accent);
  color: var(--co-accent);
}

.co-fashion-engine-pills {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 8px;
}

.co-fashion-hand-refiner-strip {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--co-border);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-fashion-hand-refiner-label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--co-secondary-text);
}

.co-fashion-hand-refiner-warn-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid rgba(250, 173, 20, 0.45);
  background: rgba(250, 173, 20, 0.12);
  color: #d48806;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
}

.co-fashion-hand-refiner-pills {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 6px;
}

.co-fashion-engine-pill.is-compact {
  padding: 6px 9px;
}

@media (max-width: 640px) {
  .co-fashion-engine-pills,
  .co-fashion-hand-refiner-pills {
    grid-template-columns: 1fr;
  }
}

.co-fashion-engine-pill {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  overflow: hidden;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  text-align: left;
  cursor: pointer;
  transition:
    border-color 140ms ease,
    box-shadow 140ms ease;
}

.co-fashion-engine-pill:hover {
  border-color: var(--co-accent);
}

.co-fashion-engine-pill.is-selected {
  border-color: var(--co-accent);
  background: var(--co-selected, rgba(22, 119, 255, 0.08));
  box-shadow: 0 0 0 1px var(--co-accent);
}

.co-fashion-engine-pill-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 700;
}

.co-fashion-engine-pill-sub {
  font-size: 11px;
  color: var(--co-secondary-text);
}

/* Online Guests Live Badge on Share Workflows Button */
.co-comfy-share-online-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: 4px;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 16px;
  color: #16a34a;
  background: color-mix(in srgb, #22c55e 16%, transparent);
  border: 1px solid color-mix(in srgb, #22c55e 38%, transparent);
}

.co-comfy-online-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #22c55e;
  box-shadow: 0 0 0 2px color-mix(in srgb, #22c55e 30%, transparent);
}

:root[data-theme="dark"] .co-comfy-share-online-badge {
  color: #4ade80;
}

.co-comfy-share-bg-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: 4px;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 16px;
  color: #d97706;
  background: color-mix(in srgb, #f59e0b 14%, transparent);
  border: 1px solid color-mix(in srgb, #f59e0b 36%, transparent);
}

:root[data-theme="dark"] .co-comfy-share-bg-badge {
  color: #fbbf24;
}

.co-comfy-bg-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #f59e0b;
}

/* Workflow Drawer Header Overflow Menu (Presets / Import-Export / Reset) */
:global(.co-comfy-drawer-more-popover > .ant-popover-content > .ant-popover-inner) {
  padding: 10px;
  border-radius: 12px;
}

.co-comfy-drawer-more-menu {
  position: relative;
  width: min(300px, calc(100vw - 32px));
  max-width: 100%;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-comfy-preset-popover-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 2px 4px;
}

.co-comfy-preset-popover-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--co-secondary-text);
  min-width: 0;
}

.co-comfy-preset-popover-title > svg {
  flex-shrink: 0;
}

.co-comfy-preset-popover-title strong {
  font-weight: 600;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-preset-save-inline {
  padding-inline: 4px !important;
  height: 22px;
  font-size: 12px;
  flex-shrink: 0;
}

.co-comfy-preset-empty {
  padding: 8px 10px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--co-muted);
  text-align: left;
  border-radius: 8px;
  background: var(--co-soft-hover);
}

.co-comfy-preset-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 220px;
  overflow-y: auto;
}

.co-comfy-preset-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 7px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  transition: background 0.14s ease, border-color 0.14s ease;
}

.co-comfy-preset-item:hover {
  background: var(--co-soft-hover);
  border-color: var(--co-border);
}

.co-comfy-preset-apply {
  flex: 1;
  min-width: 0;
  border: none;
  border-radius: 6px;
  background: transparent;
  padding: 0;
  text-align: left;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-comfy-preset-apply:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: 2px;
}

.co-comfy-preset-apply:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.co-comfy-preset-name {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-preset-sub {
  font-size: 11px;
  color: var(--co-secondary-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-comfy-drawer-more-divider {
  height: 1px;
  background: var(--co-border-secondary);
  margin: 2px 0;
}

.co-comfy-drawer-more-actions {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-comfy-drawer-more-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 8px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--co-text);
  font-size: 13px;
  line-height: 1.35;
  text-align: left;
  cursor: pointer;
  transition: background 0.14s ease, color 0.14s ease;
}

.co-comfy-drawer-more-item > svg {
  flex-shrink: 0;
  color: var(--co-muted);
}

.co-comfy-drawer-more-item:hover:not(:disabled) {
  background: var(--co-soft-hover);
}

.co-comfy-drawer-more-item:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: -2px;
}

.co-comfy-drawer-more-item:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.co-comfy-drawer-more-item.is-danger {
  color: var(--co-danger-text);
}

.co-comfy-drawer-more-item.is-danger > svg {
  color: currentColor;
}

.co-comfy-drawer-more-item.is-danger:hover:not(:disabled) {
  background: var(--co-danger-bg);
  color: var(--co-danger-text);
}

.co-comfy-save-preset-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 6px;
}

.co-comfy-save-preset-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 12.5px;
  color: var(--co-text);
}

/* Output Card Collapsible Provenance Badges & Reuse Drawer */
.co-comfy-prov-toggle {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 7px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: transparent;
  color: var(--co-secondary-text);
  font-size: 11px;
  line-height: 18px;
  cursor: pointer;
  transition: border-color 140ms ease, color 140ms ease;
}

.co-comfy-prov-toggle:hover,
.co-comfy-prov-toggle.is-open {
  border-color: var(--co-accent, #38bdf8);
  color: var(--co-text);
}

.co-comfy-prov-hint {
  max-width: 150px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--co-text);
  font-weight: 500;
}

.co-comfy-prov-drawer {
  margin-top: 6px;
  padding: 8px 9px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-comfy-prov-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.co-comfy-prov-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 7px;
  border-radius: 6px;
  font-size: 11px;
  line-height: 18px;
  border: 1px solid var(--co-border);
  background: var(--co-surface, transparent);
}

.co-comfy-prov-badge.is-engine {
  border-color: color-mix(in srgb, #38bdf8 40%, var(--co-border));
}

.co-comfy-prov-badge.is-gpu {
  border-color: color-mix(in srgb, #22c55e 40%, var(--co-border));
}

.co-comfy-prov-badge.is-refiner {
  border-color: color-mix(in srgb, #a855f7 40%, var(--co-border));
}

.co-comfy-prov-k {
  color: var(--co-secondary-text);
}

.co-comfy-prov-v {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--co-text);
  font-weight: 600;
}

.co-comfy-prov-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 4px;
  border-top: 1px dashed var(--co-border);
}

.co-comfy-prov-action-btn {
  padding: 0 4px;
  height: auto;
  font-size: 11.5px;
}

/* Outputs Drawer Read / Unread Indicators */
.co-comfy-output-item.is-unread {
  border-color: color-mix(in srgb, var(--co-accent, #3b82f6) 46%, var(--co-border));
}

.co-comfy-read-dot-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  padding: 0;
  border: none;
  border-radius: 999px;
  background: transparent;
  cursor: pointer;
  flex-shrink: 0;
  transition: transform 140ms ease, background-color 140ms ease;
}

.co-comfy-read-dot-btn:hover {
  background: color-mix(in srgb, var(--co-accent, #3b82f6) 14%, transparent);
  transform: scale(1.1);
}

.co-comfy-read-dot-btn:focus-visible {
  outline: 2px solid var(--co-accent, #3b82f6);
  outline-offset: 1px;
}

.co-comfy-read-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
  transition: background-color 160ms ease, box-shadow 160ms ease, border-color 160ms ease;
}

.co-comfy-read-dot-btn.is-unread .co-comfy-read-dot,
.co-comfy-read-dot.is-unread {
  background: #3b82f6;
  box-shadow: 0 0 0 3px color-mix(in srgb, #3b82f6 24%, transparent);
}

.co-comfy-read-dot-btn.is-read .co-comfy-read-dot {
  background: transparent;
  border: 1.5px solid color-mix(in srgb, var(--co-secondary-text, #64748b) 55%, transparent);
}

.co-comfy-read-dot-btn.is-read:hover .co-comfy-read-dot {
  border-color: var(--co-accent, #3b82f6);
  background: color-mix(in srgb, var(--co-accent, #3b82f6) 28%, transparent);
}

.co-comfy-unread-trigger-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #3b82f6;
  box-shadow: 0 0 0 2.5px color-mix(in srgb, #3b82f6 28%, transparent);
  flex-shrink: 0;
}

.co-comfy-unread-summary-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 18px;
  color: var(--co-accent, #3b82f6);
  background: color-mix(in srgb, #3b82f6 14%, transparent);
  border: 1px solid color-mix(in srgb, #3b82f6 34%, transparent);
  white-space: nowrap;
  flex-shrink: 0;
}

.co-comfy-unread-summary-pill .co-comfy-read-dot {
  width: 6px;
  height: 6px;
}

.co-comfy-mark-all-read-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 8px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: transparent;
  color: var(--co-secondary-text);
  font-size: 11.5px;
  line-height: 18px;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: border-color 140ms ease, color 140ms ease, background-color 140ms ease;
}

.co-comfy-mark-all-read-btn:hover {
  border-color: var(--co-accent, #3b82f6);
  color: var(--co-text);
  background: color-mix(in srgb, var(--co-accent, #3b82f6) 8%, transparent);
}

.co-anime-launch-strip {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid color-mix(in srgb, var(--co-accent) 28%, var(--co-border));
  background: color-mix(in srgb, var(--co-accent) 6%, var(--co-surface));
}

.co-anime-launch-strip-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-anime-launch-strip-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  color: var(--co-text);
}

.co-anime-launch-strip-btns {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-anime-launch-strip-desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.55;
  color: var(--co-secondary-text);
}

.co-drama-inter-card-cover {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  background:
    radial-gradient(
      circle at 18% 12%,
      color-mix(in srgb, var(--co-accent, #3b82f6) 14%, transparent),
      transparent 60%
    ),
    var(--co-surface);
  color: var(--co-text);
  overflow: hidden;
}

.co-drama-inter-card-cover-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--co-accent-strong, var(--co-accent, #3b82f6));
}

.co-drama-inter-card-cover-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-drama-inter-card-cover-total {
  flex: 0 0 auto;
  padding: 1px 7px;
  border-radius: 9999px;
  background: var(--co-selected, rgba(59, 130, 246, 0.14));
  border: 1px solid color-mix(in srgb, var(--co-accent, #3b82f6) 28%, transparent);
  color: var(--co-accent-strong, var(--co-accent, #3b82f6));
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.co-drama-card-badges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.co-drama-card-badge {
  margin-inline-end: 0 !important;
  font-size: 11px;
  line-height: 18px;
}

.co-comfy-output-title-row.is-drama-title {
  align-items: flex-start;
}

.co-comfy-output-title-row.is-drama-title strong {
  white-space: normal;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  line-height: 1.4;
}

.co-comfy-output-item.is-drama-deliverable .co-comfy-output-actions {
  flex-wrap: wrap;
  row-gap: 6px;
}

.co-drama-inter-card-preview-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.co-drama-inter-card-preview-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 8px;
  border-radius: 6px;
  background: color-mix(in srgb, var(--co-elevated, #1e293b) 78%, transparent);
  border: 1px solid var(--co-border-secondary);
  font-size: 11.5px;
}

.co-drama-inter-card-preview-list li.is-more {
  justify-content: center;
  background: transparent;
  border-style: dashed;
  color: var(--co-secondary-text);
}

.co-drama-inter-preview-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-drama-inter-preview-cnt {
  flex: 0 0 auto;
  color: var(--co-secondary-text);
  font-variant-numeric: tabular-nums;
}

.co-drama-card-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  margin-top: 2px;
}

.co-drama-review-pills,
.co-drama-cut-pills {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.co-drama-review-pill,
.co-drama-cut-pill {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 8px;
  border-radius: 9999px;
  border: 1px solid var(--co-border-secondary);
  background: transparent;
  color: var(--co-secondary-text);
  font-size: 11px;
  line-height: 1.5;
  cursor: pointer;
  transition: all 0.14s ease;
}

.co-drama-review-pill:hover,
.co-drama-cut-pill:hover {
  border-color: var(--co-accent, #3b82f6);
  color: var(--co-text);
}

.co-drama-review-pill.is-pending.is-active {
  background: var(--co-track, rgba(148, 163, 184, 0.16));
  border-color: var(--co-border, rgba(148, 163, 184, 0.45));
  color: var(--co-text);
  font-weight: 600;
}

.co-drama-review-pill.is-approved.is-active {
  background: var(--co-success-bg, rgba(34, 197, 94, 0.14));
  border-color: var(--co-success-border, rgba(34, 197, 94, 0.5));
  color: var(--co-success-text, #15803d);
  font-weight: 600;
}

.co-drama-review-pill.is-needs_revision.is-active {
  background: var(--co-warning-bg, rgba(245, 158, 11, 0.14));
  border-color: var(--co-warning-border, rgba(245, 158, 11, 0.5));
  color: var(--co-warning-text, #b45309);
  font-weight: 600;
}

.co-drama-cut-pill.is-active {
  background: var(--co-selected, rgba(59, 130, 246, 0.14));
  border-color: color-mix(in srgb, var(--co-accent, #2563eb) 48%, transparent);
  color: var(--co-accent-strong, var(--co-accent, #2563eb));
  font-weight: 600;
}

.co-drama-list-review-badge {
  flex: 0 0 auto;
  padding: 1px 7px;
  border-radius: 9999px;
  border: 1px solid var(--co-border-secondary);
  background: transparent;
  color: var(--co-secondary-text);
  font-size: 11px;
  line-height: 1.45;
  cursor: pointer;
}

.co-drama-list-review-badge.is-approved {
  background: var(--co-success-bg, rgba(34, 197, 94, 0.14));
  border-color: var(--co-success-border, rgba(34, 197, 94, 0.5));
  color: var(--co-success-text, #15803d);
}

.co-drama-list-review-badge.is-needs_revision {
  background: var(--co-warning-bg, rgba(245, 158, 11, 0.14));
  border-color: var(--co-warning-border, rgba(245, 158, 11, 0.5));
  color: var(--co-warning-text, #b45309);
}
</style>
