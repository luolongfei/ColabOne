<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Checkbox as ACheckbox,
  Empty as AEmpty,
  Input as AInput,
  InputNumber as AInputNumber,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Segmented as ASegmented,
  Spin as ASpin,
  Switch as ASwitch,
  TabPane as ATabPane,
  Tabs as ATabs,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowCounterClockwise,
  PhArrowLeft,
  PhArrowsClockwise,
  PhCaretDown,
  PhCaretUp,
  PhCheck,
  PhCheckCircle,
  PhClock,
  PhCloudCheck,
  PhCopy,
  PhCpu,
  PhDownloadSimple,
  PhFileArchive,
  PhGearSix,
  PhGlobe,
  PhImage,
  PhImages,
  PhInfo,
  PhKey,
  PhLinkSimple,
  PhMagnifyingGlassPlus,
  PhPause,
  PhPlay,
  PhPower,
  PhProhibit,
  PhShareNetwork,
  PhShieldCheck,
  PhSignOut,
  PhSlidersHorizontal,
  PhSparkle,
  PhStop,
  PhTrash,
  PhTreeStructure,
  PhTShirt,
  PhUsers,
  PhVideoCamera,
  PhWarningCircle,
  PhWaveform,
  PhWifiSlash,
} from "@phosphor-icons/vue";
import ColabOneOutputGalleryModal, {
  type ColabOneGalleryModalItem,
} from "./ColabOneOutputGalleryModal.vue";
import ColabOnePrivacyText from "./ColabOnePrivacyText.vue";
import {
  colabOneExportWorkflowOutput,
  colabOneExportWorkflowOutputsZip,
  colabOneGetWorkflowShareDetail,
  colabOneOutputPreviewURL,
  colabOneRunWorkflowShareAction,
  colabOneUpdateWorkflowShare,
  colabOneWriteClipboard,
} from "./api";
import {
  buildColabOneStudioWorkflowEntries,
  COLABONE_DIGITAL_HUMAN_GROUP_KEY,
  formatOutputSize,
  type ColabOneStudioWorkflowEntry,
} from "./comfyui";
import type { ColabOneWebConsoleState } from "./colabOneWebConsole";
import {
  COLABONE_WORKFLOW_SHARE_GPU_TIERS,
  type ColabOneWorkflowShareActionKind,
  type ColabOneWorkflowShareActiveTask,
  type ColabOneWorkflowShareCreateRequest,
  type ColabOneWorkflowShareDetail,
  type ColabOneWorkflowShareListState,
  type ColabOneWorkflowShareStatus,
  type ColabOneWorkflowShareSummary,
  type ColabOneWorkflowShareTTLMode,
  type ColabOneWorkflowShareUpdateRequest,
  type ColabOneWorkflowShareWorkItem,
} from "./colabOneWorkflowShare";
import {
  groupColabOneOutputs,
  isColabOneInspectOutput,
  type ColabOneOutputGroup,
} from "./colabOneOutputGallery";
import { colabOneLocaleCode, t, tb } from "./i18n";
import type { WorkflowOutput, WorkflowTemplate } from "./types";
import {
  ColabOneWorkflowShareDetailScope,
  colabOneCanManageWorkflowShare,
  type ColabOneWorkflowShareDetailRequest,
} from "./colabOneWorkflowShareDetail";

defineOptions({
  name: "ColabOneWorkflowShareModal",
});

type ShareWorkFilter = "all" | "image" | "video" | "audio";

const CU_LIMIT_PRESETS = [50, 100, 200, 500, 0] as const;
const DETAIL_POLL_INTERVAL_MS = 3000;
const INITIAL_COVER_PREFETCH_LIMIT = 24;

const props = withDefaults(
  defineProps<{
    open: boolean;
    workflows: WorkflowTemplate[];
    webConsoleState: ColabOneWebConsoleState;
    sharesState: ColabOneWorkflowShareListState;
    canManageWebConsole?: boolean;
    loading?: boolean;
    creating?: boolean;
    mutating?: boolean;
    enablingWebConsole?: boolean;
    revokingId?: string;
    deletingId?: string;
    lastCreatedShare?: ColabOneWorkflowShareSummary | null;
    lastCreatedCopied?: boolean;
    copyLink?: (url: string) => Promise<boolean> | boolean;
  }>(),
  {
    canManageWebConsole: true,
    loading: false,
    creating: false,
    mutating: false,
    enablingWebConsole: false,
    revokingId: "",
    deletingId: "",
    lastCreatedShare: null,
    lastCreatedCopied: true,
    copyLink: undefined,
  },
);

const emit = defineEmits<{
  "update:open": [value: boolean];
  create: [req: ColabOneWorkflowShareCreateRequest];
  revoke: [shareId: string];
  delete: [shareId: string];
  copyLink: [url: string];
  enableWebConsole: [];
  openWebConsoleSettings: [];
  refreshShares: [];
  notify: [
    payload: {
      text: string;
      kind?: "success" | "info" | "warning" | "error";
      dedupeKey?: string;
    },
  ];
}>();

// ---------------------------------------------------------------------------
// Tab 1: Create Share Draft State
// ---------------------------------------------------------------------------
const activeTab = ref<"create" | "manage">("create");
const selectedWorkflowIds = ref<string[]>([]);
const userTouchedSelection = ref(false);
const labelDraft = ref("");
const titleDraft = ref("");
const ttlMode = ref<ColabOneWorkflowShareTTLMode>("24h");
const createAllowGpuUse = ref(true);
const createAllowGpuStart = ref(true);
const createCuLimit = ref<number>(100);
const createAllowedGpus = ref<string[]>([]);
const createAllowExternalApi = ref(true);
const createAllowDownloadOutput = ref(true);
const createAllowDeleteOutput = ref(true);
const createAllowDriveExport = ref(true);
const createMoreEntitlementsOpen = ref(false);
const validationError = ref("");
const staleCreatedShareId = ref("");
const seenCreatedInListId = ref("");
const copiedKey = ref("");
const openConfirmKey = ref("");

// ---------------------------------------------------------------------------
// Tab 2 & Detail View State
// ---------------------------------------------------------------------------
const quickActionShareId = ref("");
const selectedShareId = ref("");
const detail = ref<ColabOneWorkflowShareDetail | null>(null);
const detailLoading = ref(false);
const detailError = ref("");
const detailSaving = ref(false);
const detailActionBusy = ref("");
const detailBasicSectionOpen = ref(false);

// Editable governance draft in Detail View
const editLabel = ref("");
const editTitle = ref("");
const editWorkflowIds = ref<string[]>([]);
const editAllowGpuUse = ref(true);
const editAllowGpuStart = ref(true);
const editCuLimit = ref<number>(100);
const editAllowedGpus = ref<string[]>([]);
const editAllowExternalApi = ref(true);
const editAllowDownloadOutput = ref(true);
const editAllowDeleteOutput = ref(true);
const editAllowDriveExport = ref(true);
const detailFormError = ref("");

// Mid-flight disable GPU confirmation modal
const disableGpuConfirmOpen = ref(false);
const disableGpuStopActive = ref(true);
const disableGpuConfirmBusy = ref(false);

// Works filter, preview cache & gallery lightbox state
const workFilter = ref<ShareWorkFilter>("all");
const workPreviewUrls = ref<Record<string, string>>({});
const workPreviewLoading = ref<Record<string, boolean>>({});
const workPreviewErrors = ref<Record<string, string>>({});
const galleryOpen = ref(false);
const galleryGroupId = ref("");
const galleryTaskId = ref("");
const galleryAnchorItemId = ref("");
const galleryInitialItemId = ref("");
const downloadingWorkId = ref("");
const downloadingWorksZip = ref(false);
const downloadingGroupZipId = ref("");
const deletingWorkId = ref("");
const deletingGroupId = ref("");

let copiedTimer: ReturnType<typeof setTimeout> | null = null;
let detailPollTimer: ReturnType<typeof setInterval> | null = null;
const detailRequests = new ColabOneWorkflowShareDetailScope();
const modalRequests = new ColabOneWorkflowShareDetailScope();
let previewAbortController: AbortController | null = null;
let copySeq = 0;
let isUnmounted = false;
let escapeBound = false;

// ---------------------------------------------------------------------------
// Computed Helpers
// ---------------------------------------------------------------------------
const studioEntries = computed<ColabOneStudioWorkflowEntry[]>(() =>
  buildColabOneStudioWorkflowEntries(props.workflows),
);

const sharesList = computed<ColabOneWorkflowShareSummary[]>(() =>
  Array.isArray(props.sharesState?.shares) ? props.sharesState.shares : [],
);

const activeShareCount = computed<number>(() => {
  if (
    typeof props.sharesState?.active_count === "number" &&
    Number.isFinite(props.sharesState.active_count) &&
    props.sharesState.active_count >= 0
  ) {
    return Math.floor(props.sharesState.active_count);
  }
  return sharesList.value.filter(
    (item) => item.status === "active" || item.status === "paused",
  ).length;
});

const inDetailView = computed<boolean>(() => Boolean(selectedShareId.value));

const selectedShareSummary = computed<ColabOneWorkflowShareSummary | null>(
  () => {
    if (!selectedShareId.value) return null;
    if (detail.value?.share?.id === selectedShareId.value) {
      return detail.value.share;
    }
    return (
      sharesList.value.find((item) => item.id === selectedShareId.value) || null
    );
  },
);

const publicOrigin = computed<string>(() =>
  (props.webConsoleState?.public_origin || "").trim(),
);

const hasLanOrigin = computed<boolean>(
  () =>
    !publicOrigin.value &&
    props.webConsoleState?.bind_mode === "lan" &&
    Array.isArray(props.webConsoleState?.lan_urls) &&
    props.webConsoleState.lan_urls.length > 0,
);

const publicOriginHintParts = computed<{ before: string; after: string }>(
  () => {
    const sentinel = "__COLABONE_ORIGIN__";
    const rendered = t("workflowShare.publicOriginHint", { origin: sentinel });
    const idx = rendered.indexOf(sentinel);
    if (idx < 0) {
      return { before: rendered, after: "" };
    }
    return {
      before: rendered.slice(0, idx),
      after: rendered.slice(idx + sentinel.length),
    };
  },
);

const ttlOptions = computed<
  { value: ColabOneWorkflowShareTTLMode; label: string }[]
>(() => [
  { value: "24h", label: t("workflowShare.ttl24h") },
  { value: "once", label: t("workflowShare.ttlOnce") },
  { value: "7d", label: t("workflowShare.ttl7d") },
  { value: "forever", label: t("workflowShare.ttlForever") },
]);

const gpuTierOptions = computed<
  { tier: string; label: string; spec: string }[]
>(() => [
  { tier: "T4", label: "T4", spec: t("device.gpuSpecT4") },
  { tier: "L4", label: "L4", spec: t("device.gpuSpecL4") },
  { tier: "A100", label: "A100", spec: t("device.gpuSpecA100") },
  { tier: "H100", label: "H100", spec: t("device.gpuSpecH100") },
  { tier: "G4", label: "G4", spec: t("device.gpuSpecG4") },
]);

const isMutating = computed<boolean>(
  () =>
    Boolean(props.mutating) ||
    Boolean(props.creating) ||
    Boolean(props.revokingId) ||
    Boolean(props.deletingId) ||
    Boolean(quickActionShareId.value) ||
    detailSaving.value ||
    Boolean(detailActionBusy.value) ||
    Boolean(deletingWorkId.value) ||
    Boolean(deletingGroupId.value) ||
    disableGpuConfirmBusy.value,
);

const canClose = computed<boolean>(() => !isMutating.value);
const hasInnerOverlayOpen = computed<boolean>(
  () =>
    Boolean(openConfirmKey.value) ||
    galleryOpen.value ||
    disableGpuConfirmOpen.value,
);

const canCreate = computed<boolean>(
  () =>
    Boolean(props.webConsoleState?.running) &&
    selectedWorkflowIds.value.length > 0 &&
    !isMutating.value,
);

const visibleCreatedShare = computed<ColabOneWorkflowShareSummary | null>(
  () => {
    const created = props.lastCreatedShare;
    if (!created) return null;
    if (staleCreatedShareId.value && created.id === staleCreatedShareId.value) {
      return null;
    }
    const live = sharesList.value.find((item) => item.id === created.id);
    if (live) {
      return live.can_copy_link && shareCopyUrl(live) ? live : null;
    }
    if (seenCreatedInListId.value === created.id) {
      return null;
    }
    return shareCopyUrl(created) ? created : null;
  },
);

const visibleCreatedShareUrl = computed<string>(() =>
  visibleCreatedShare.value ? shareCopyUrl(visibleCreatedShare.value) : "",
);

const detailActiveTasks = computed<ColabOneWorkflowShareActiveTask[]>(() =>
  Array.isArray(detail.value?.active_tasks) ? detail.value!.active_tasks : [],
);

const detailHasActiveGpuTasks = computed<boolean>(() =>
  detailActiveTasks.value.some((task) => !task.local_api),
);

const detailHasLiveActivity = computed<boolean>(() => {
  const share = detail.value?.share;
  if (!share) return false;
  return (
    detailActiveTasks.value.length > 0 ||
    share.owns_active_gpu ||
    share.active_sessions > 0
  );
});

const detailCanMutatePolicy = computed<boolean>(() =>
  colabOneCanManageWorkflowShare(detail.value?.share),
);

function arraysEqualSorted(
  a: readonly string[],
  b: readonly string[],
): boolean {
  if (a.length !== b.length) return false;
  const sa = [...a].sort();
  const sb = [...b].sort();
  return sa.every((val, idx) => val === sb[idx]);
}

const isDetailDirty = computed<boolean>(() => {
  const share = detail.value?.share;
  if (!share) return false;
  const normalizedLimit = Math.max(0, Number(editCuLimit.value) || 0);
  const effectiveGpuStart = editAllowGpuUse.value
    ? editAllowGpuStart.value
    : false;
  return (
    editLabel.value.trim() !== (share.label || "").trim() ||
    editTitle.value.trim() !== (share.title || "").trim() ||
    !arraysEqualSorted(editWorkflowIds.value, share.workflow_ids || []) ||
    editAllowGpuUse.value !== share.allow_gpu_use ||
    effectiveGpuStart !== share.allow_gpu_start ||
    Math.abs(normalizedLimit - (share.cu_limit || 0)) > 1e-6 ||
    !arraysEqualSorted(editAllowedGpus.value, share.allowed_gpus || []) ||
    editAllowExternalApi.value !== share.allow_external_api ||
    editAllowDownloadOutput.value !== share.allow_download_output ||
    editAllowDeleteOutput.value !== share.allow_delete_output ||
    editAllowDriveExport.value !== share.allow_drive_export
  );
});

const detailCuLoweringTriggersExhaustion = computed<boolean>(() => {
  const share = detail.value?.share;
  if (!share) return false;
  const nextLimit = Math.max(0, Number(editCuLimit.value) || 0);
  if (nextLimit <= 0) return false;
  return (
    share.cu_used >= nextLimit - 1e-6 &&
    (share.owns_active_gpu || detailHasActiveGpuTasks.value)
  );
});

const detailWorks = computed<ColabOneWorkflowShareWorkItem[]>(() =>
  Array.isArray(detail.value?.works) ? detail.value!.works : [],
);

const workById = computed<Map<string, ColabOneWorkflowShareWorkItem>>(() => {
  const map = new Map<string, ColabOneWorkflowShareWorkItem>();
  for (const w of detailWorks.value) {
    if (w?.id) map.set(w.id, w);
  }
  return map;
});

const detailWorkGroups = computed<ColabOneOutputGroup[]>(() => {
  const mapped: WorkflowOutput[] = detailWorks.value.map((w) => ({
    id: w.id,
    workflow_id: w.workflow_id || "",
    workflow_name: resolveWorkWorkflowLabel(w),
    kind: normalizeWorkMediaKind(w.kind),
    filename: w.filename,
    extension: (w.extension || "") as WorkflowOutput["extension"],
    mime: w.mime || "",
    size: w.size,
    created_at: w.created_at,
    elapsed: w.elapsed || 0,
    task_id: w.task_id || "",
    prompt_id: w.prompt_id || "",
    is_inspect: w.is_inspect,
    storage:
      w.storage === "local_api" || w.storage === "drive"
        ? w.storage
        : "runtime",
    gpu_name: w.gpu_name,
    drive_exported: w.drive_exported,
  }));
  return groupColabOneOutputs(mapped);
});

const workGroupCounts = computed(() => {
  let image = 0;
  let video = 0;
  let audio = 0;
  for (const g of detailWorkGroups.value) {
    if (g.hasImage) image += 1;
    if (g.hasVideo) video += 1;
    if (g.hasAudio) audio += 1;
  }
  return {
    all: detailWorkGroups.value.length,
    image,
    video,
    audio,
  };
});

const workFilterOptions = computed<{ value: ShareWorkFilter; label: string }[]>(
  () => [
    {
      value: "all",
      label: `${t("workflowShare.worksFilterAll")} (${workGroupCounts.value.all})`,
    },
    {
      value: "image",
      label: `${t("workflowShare.worksFilterImage")} (${workGroupCounts.value.image})`,
    },
    {
      value: "video",
      label: `${t("workflowShare.worksFilterVideo")} (${workGroupCounts.value.video})`,
    },
    {
      value: "audio",
      label: `${t("workflowShare.worksFilterAudio")} (${workGroupCounts.value.audio})`,
    },
  ],
);

const filteredWorkGroups = computed<ColabOneOutputGroup[]>(() => {
  if (workFilter.value === "all") {
    return detailWorkGroups.value;
  }
  if (workFilter.value === "video") {
    return detailWorkGroups.value.filter((g) => g.hasVideo);
  }
  if (workFilter.value === "audio") {
    return detailWorkGroups.value.filter((g) => g.hasAudio);
  }
  return detailWorkGroups.value.filter((g) => g.hasImage);
});

const availableFilteredWorkIds = computed<string[]>(() => {
  const ids: string[] = [];
  for (const g of filteredWorkGroups.value) {
    for (const item of g.items) {
      if (workById.value.get(item.id)?.available) {
        ids.push(item.id);
      }
    }
  }
  return ids;
});

const activeGalleryGroup = computed<ColabOneOutputGroup | null>(() => {
  if (!galleryOpen.value) return null;
  if (galleryGroupId.value) {
    const byId = detailWorkGroups.value.find(
      (g) => g.id === galleryGroupId.value,
    );
    if (byId) return byId;
  }
  if (galleryTaskId.value) {
    const byTask = detailWorkGroups.value.find(
      (g) => g.taskId && g.taskId === galleryTaskId.value,
    );
    if (byTask) return byTask;
  }
  if (galleryAnchorItemId.value) {
    const byAnchor = detailWorkGroups.value.find((g) =>
      g.items.some((i) => i.id === galleryAnchorItemId.value),
    );
    if (byAnchor) return byAnchor;
  }
  return null;
});

const galleryAvailableIds = computed<string[]>(() => {
  const grp = activeGalleryGroup.value;
  if (!grp) return [];
  return grp.items
    .filter((it) => Boolean(workById.value.get(it.id)?.available))
    .map((it) => it.id);
});

const galleryItems = computed<ColabOneGalleryModalItem[]>(() => {
  const grp = activeGalleryGroup.value;
  if (!grp) return [];
  return grp.items.map((it) => {
    const rawWork = workById.value.get(it.id);
    return {
      id: it.id,
      filename: it.filename,
      kind: normalizeWorkMediaKind(it.kind),
      size: it.size,
      created_at: it.created_at,
      workflow_name: it.workflow_name,
      is_inspect: isColabOneInspectOutput(it),
      available: Boolean(rawWork?.available),
      elapsed: it.elapsed,
    };
  });
});

const galleryTitle = computed<string>(() => {
  const grp = activeGalleryGroup.value;
  if (grp) {
    return grp.workflowName || grp.title || t("comfy.defaultWorkflowName");
  }
  const name =
    selectedShareSummary.value?.label ||
    selectedShareSummary.value?.title ||
    t("workflowShare.defaultRemark");
  return t("workflowShare.worksGalleryTitle", { name });
});

// ---------------------------------------------------------------------------
// Helper Functions
// ---------------------------------------------------------------------------
function setConfirmOpen(key: string, isOpen: boolean) {
  if (isOpen) {
    openConfirmKey.value = key;
  } else if (openConfirmKey.value === key) {
    openConfirmKey.value = "";
  }
}

function entryShareId(entry: ColabOneStudioWorkflowEntry): string {
  return entry.isGroup ? COLABONE_DIGITAL_HUMAN_GROUP_KEY : entry.primary.id;
}

function normalizeWorkMediaKind(kind: string): "image" | "video" | "audio" {
  const lower = (kind || "").trim().toLowerCase();
  if (lower === "video") return "video";
  if (lower === "audio") return "audio";
  return "image";
}

function formatCU(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "0";
  if (Math.abs(value - Math.round(value)) < 0.005) {
    return String(Math.round(value));
  }
  return value.toFixed(2).replace(/\.?0+$/, "");
}

function cuPercent(share: ColabOneWorkflowShareSummary): number {
  if (!share.cu_limit || share.cu_limit <= 0) return 0;
  return Math.min(100, Math.max(0, (share.cu_used / share.cu_limit) * 100));
}

function cuStatusClass(share: ColabOneWorkflowShareSummary): string {
  if (share.cu_exhausted) return "is-danger";
  if (share.cu_limit > 0 && cuPercent(share) >= 80) return "is-warn";
  return "";
}

function clearCopiedFeedback() {
  copySeq += 1;
  if (copiedTimer !== null) {
    clearTimeout(copiedTimer);
    copiedTimer = null;
  }
  copiedKey.value = "";
}

function onModalKeydown(event: KeyboardEvent) {
  if (!props.open || event.key !== "Escape") return;
  if (openConfirmKey.value) {
    event.preventDefault();
    event.stopImmediatePropagation();
    openConfirmKey.value = "";
    return;
  }
  if (disableGpuConfirmOpen.value && !disableGpuConfirmBusy.value) {
    event.preventDefault();
    event.stopImmediatePropagation();
    disableGpuConfirmOpen.value = false;
  }
}

function bindModalEscape() {
  if (escapeBound || typeof window === "undefined") return;
  escapeBound = true;
  window.addEventListener("keydown", onModalKeydown, true);
}

function unbindModalEscape() {
  if (!escapeBound || typeof window === "undefined") return;
  escapeBound = false;
  window.removeEventListener("keydown", onModalKeydown, true);
}

function resetCreateForm() {
  labelDraft.value = "";
  titleDraft.value = "";
  ttlMode.value = "24h";
  createAllowGpuUse.value = true;
  createAllowGpuStart.value = true;
  createCuLimit.value = 100;
  createAllowedGpus.value = [];
  createAllowExternalApi.value = true;
  createAllowDownloadOutput.value = true;
  createAllowDeleteOutput.value = true;
  createAllowDriveExport.value = true;
  createMoreEntitlementsOpen.value = false;
  validationError.value = "";
  userTouchedSelection.value = false;
  selectedWorkflowIds.value =
    studioEntries.value.length > 0
      ? [entryShareId(studioEntries.value[0])]
      : [];
}

function ensureInitialSelection() {
  const validIds = new Set(studioEntries.value.map(entryShareId));
  const kept = selectedWorkflowIds.value.filter((id) => validIds.has(id));
  if (kept.length !== selectedWorkflowIds.value.length) {
    selectedWorkflowIds.value = kept;
  }
  if (
    props.open &&
    !userTouchedSelection.value &&
    selectedWorkflowIds.value.length === 0 &&
    studioEntries.value.length > 0
  ) {
    selectedWorkflowIds.value = [entryShareId(studioEntries.value[0])];
  }
}

function syncDetailDraftFromShare(share: ColabOneWorkflowShareSummary) {
  editLabel.value = share.label || "";
  editTitle.value = share.title || "";
  editWorkflowIds.value = [...(share.workflow_ids || [])];
  editAllowGpuUse.value = Boolean(share.allow_gpu_use);
  editAllowGpuStart.value = Boolean(
    share.allow_gpu_use && share.allow_gpu_start,
  );
  editCuLimit.value = Math.max(0, Number(share.cu_limit) || 0);
  editAllowedGpus.value = [...(share.allowed_gpus || [])];
  editAllowExternalApi.value = Boolean(share.allow_external_api);
  editAllowDownloadOutput.value = Boolean(share.allow_download_output);
  editAllowDeleteOutput.value = Boolean(share.allow_delete_output);
  editAllowDriveExport.value = Boolean(share.allow_drive_export);
  detailFormError.value = "";
}

function isCurrentDetailRequest(
  request: ColabOneWorkflowShareDetailRequest | null,
) {
  return (
    !isUnmounted &&
    props.open &&
    request?.shareId === selectedShareId.value &&
    detailRequests.isCurrent(request)
  );
}

function applyDetailResult(
  request: ColabOneWorkflowShareDetailRequest,
  result: ColabOneWorkflowShareDetail,
  syncDraft: "force" | "clean" | "preserve" = "clean",
): boolean {
  if (!isCurrentDetailRequest(request) || result.share.id !== request.shareId) {
    return false;
  }
  const shouldSyncDraft =
    syncDraft === "force" ||
    (syncDraft === "clean" && (!detail.value || !isDetailDirty.value));
  detail.value = result;
  if (shouldSyncDraft) syncDetailDraftFromShare(result.share);
  return true;
}

function beginDetailMutation() {
  if (!props.open || isUnmounted || isMutating.value) return null;
  const request = detailRequests.beginMutation();
  if (request) detailLoading.value = false;
  return request;
}

function resetDetailRequestState(shareId = "") {
  detailRequests.reset(shareId);
  detailLoading.value = false;
  detailSaving.value = false;
  detailActionBusy.value = "";
  disableGpuConfirmOpen.value = false;
  disableGpuConfirmBusy.value = false;
  downloadingWorkId.value = "";
  downloadingWorksZip.value = false;
  downloadingGroupZipId.value = "";
  deletingWorkId.value = "";
  deletingGroupId.value = "";
}

function clearWorkPreviews() {
  if (previewAbortController) {
    previewAbortController.abort();
    previewAbortController = null;
  }
  workPreviewUrls.value = {};
  workPreviewLoading.value = {};
  workPreviewErrors.value = {};
}

function forgetWorkPreviews(ids: readonly string[]) {
  const urls = { ...workPreviewUrls.value };
  const loading = { ...workPreviewLoading.value };
  const errors = { ...workPreviewErrors.value };
  for (const id of ids) {
    detailRequests.invalidate(`preview:${id}`);
    delete urls[id];
    delete loading[id];
    delete errors[id];
  }
  workPreviewUrls.value = urls;
  workPreviewLoading.value = loading;
  workPreviewErrors.value = errors;
}

function stopDetailPolling() {
  if (detailPollTimer !== null) {
    clearInterval(detailPollTimer);
    detailPollTimer = null;
  }
}

function startDetailPolling() {
  stopDetailPolling();
  if (!props.open || !selectedShareId.value) return;
  detailPollTimer = setInterval(() => {
    if (
      !props.open ||
      !selectedShareId.value ||
      detailRequests.hasPending("detail") ||
      isMutating.value
    ) {
      return;
    }
    void fetchShareDetail(selectedShareId.value, { silent: true });
  }, DETAIL_POLL_INTERVAL_MS);
}

function closeWorkGallery() {
  galleryOpen.value = false;
  galleryGroupId.value = "";
  galleryTaskId.value = "";
  galleryAnchorItemId.value = "";
  galleryInitialItemId.value = "";
}

function closeDetailView() {
  stopDetailPolling();
  resetDetailRequestState();
  selectedShareId.value = "";
  detail.value = null;
  detailError.value = "";
  detailLoading.value = false;
  detailFormError.value = "";
  detailBasicSectionOpen.value = false;
  disableGpuConfirmOpen.value = false;
  closeWorkGallery();
  workFilter.value = "all";
  openConfirmKey.value = "";
  clearWorkPreviews();
}

async function fetchShareDetail(
  shareId: string,
  options: { silent?: boolean; forceSyncDraft?: boolean } = {},
) {
  const cleanId = (shareId || "").trim();
  if (
    !cleanId ||
    selectedShareId.value !== cleanId ||
    !props.open ||
    isUnmounted
  )
    return;
  const request = detailRequests.beginRead();
  if (!request) return;
  if (!options.silent && !detail.value) {
    detailLoading.value = true;
  }
  if (!options.silent) {
    detailError.value = "";
  }
  try {
    const res = await colabOneGetWorkflowShareDetail(cleanId);
    if (
      !applyDetailResult(
        request,
        res,
        options.forceSyncDraft ? "force" : "clean",
      )
    ) {
      return;
    }
    detailError.value = "";
    prefetchVisibleWorkGroupCovers(filteredWorkGroups.value);
  } catch (err) {
    if (!isCurrentDetailRequest(request)) {
      return;
    }
    if (!options.silent || !detail.value) {
      detailError.value =
        err instanceof Error && err.message
          ? err.message
          : t("workflowShare.detailLoadFailed");
    }
  } finally {
    if (detailRequests.finish(request)) {
      detailLoading.value = false;
    }
  }
}

function openShareDetail(shareId: string) {
  const cleanId = (shareId || "").trim();
  if (!cleanId) return;
  if (selectedShareId.value === cleanId && detail.value) return;
  resetDetailRequestState(cleanId);
  openConfirmKey.value = "";
  clearWorkPreviews();
  previewAbortController = new AbortController();
  selectedShareId.value = cleanId;
  detail.value = null;
  detailError.value = "";
  detailFormError.value = "";
  detailBasicSectionOpen.value = false;
  workFilter.value = "all";
  closeWorkGallery();
  const existing = sharesList.value.find((item) => item.id === cleanId);
  if (existing) {
    syncDetailDraftFromShare(existing);
  }
  void fetchShareDetail(cleanId, { forceSyncDraft: true });
  startDetailPolling();
}

function prefetchVisibleWorkGroupCovers(
  groups: readonly ColabOneOutputGroup[],
) {
  if (!Array.isArray(groups) || groups.length === 0) return;
  let queued = 0;
  for (const group of groups) {
    const covers =
      group.coverItems.length > 0 ? group.coverItems : group.items.slice(0, 1);
    for (const item of covers) {
      if (queued >= INITIAL_COVER_PREFETCH_LIMIT) return;
      const rawWork = workById.value.get(item.id);
      if (!rawWork?.available) continue;
      if (normalizeWorkMediaKind(item.kind) !== "image") continue;
      if (workPreviewUrls.value[item.id] || workPreviewLoading.value[item.id]) {
        continue;
      }
      queued += 1;
      void ensureWorkPreviewLoaded(item.id);
    }
  }
}

function isGroupAvailable(group: ColabOneOutputGroup): boolean {
  return group.items.some((it) =>
    Boolean(workById.value.get(it.id)?.available),
  );
}

function groupAvailableWorkIds(group: ColabOneOutputGroup): string[] {
  return group.items
    .filter((it) => Boolean(workById.value.get(it.id)?.available))
    .map((it) => it.id);
}

function groupAvailabilityBadge(group: ColabOneOutputGroup): {
  label: string;
  color: string;
} {
  let hasLive = false;
  let hasLocalApi = false;
  let hasDrive = false;
  for (const item of group.items) {
    const avail = workById.value.get(item.id)?.availability || "offline";
    if (avail === "local_api") hasLocalApi = true;
    else if (avail === "live") hasLive = true;
    else if (avail === "drive") hasDrive = true;
  }
  if (hasLocalApi && !hasLive && !hasDrive) {
    return { label: t("workflowShare.workSourceApi"), color: "purple" };
  }
  if (hasLive) {
    return { label: t("workflowShare.workSourceLive"), color: "success" };
  }
  if (hasLocalApi) {
    return { label: t("workflowShare.workSourceApi"), color: "purple" };
  }
  if (hasDrive) {
    return { label: t("workflowShare.workSourceDrive"), color: "blue" };
  }
  return { label: t("workflowShare.workSourceOffline"), color: "default" };
}

function openGroupGallery(group: ColabOneOutputGroup, initialItemId = "") {
  if (!group.items.length) return;
  const targetId = initialItemId || group.items[0]!.id;
  galleryGroupId.value = group.id;
  galleryTaskId.value = group.taskId || "";
  galleryAnchorItemId.value = targetId;
  galleryInitialItemId.value = targetId;
  galleryOpen.value = true;
  const targetWork = workById.value.get(targetId);
  if (targetWork?.available) {
    void ensureWorkPreviewLoaded(targetId);
  }
}

async function handleDownloadGroupZip(group: ColabOneOutputGroup) {
  const ids = groupAvailableWorkIds(group);
  if (!ids.length || downloadingGroupZipId.value || downloadingWorksZip.value) {
    return;
  }
  const request = detailRequests.begin("download-group");
  if (!request) return;
  downloadingGroupZipId.value = group.id;
  try {
    const baseName =
      (group.workflowName || group.title || "album")
        .replace(/[^\w\u4e00-\u9fa5-]+/g, "_")
        .slice(0, 40) || "album";
    await colabOneExportWorkflowOutputsZip(ids, `${baseName}.zip`);
    if (!isCurrentDetailRequest(request)) return;
    emit("notify", {
      text: t("workflowShare.toastWorksZipDownloaded", { count: ids.length }),
      kind: "success",
      dedupeKey: `workflow-share-album-zip-${group.id}`,
    });
  } catch (err) {
    if (!isCurrentDetailRequest(request)) return;
    emit("notify", {
      text: err instanceof Error ? err.message : String(err),
      kind: "error",
    });
  } finally {
    if (detailRequests.finish(request)) {
      downloadingGroupZipId.value = "";
    }
  }
}

async function handleDownloadActiveGalleryZip() {
  const grp = activeGalleryGroup.value;
  if (!grp) return;
  await handleDownloadGroupZip(grp);
}

async function handleDeleteWorkGroup(group: ColabOneOutputGroup) {
  const shareId = selectedShareId.value;
  const ids = group.items.map((it) => it.id).filter(Boolean);
  if (
    !shareId ||
    !ids.length ||
    deletingGroupId.value ||
    deletingWorkId.value
  ) {
    return;
  }
  const request = beginDetailMutation();
  if (!request) return;
  deletingGroupId.value = group.id;
  openConfirmKey.value = "";
  try {
    const res = await colabOneRunWorkflowShareAction(shareId, {
      action: "delete_output",
      ...(ids.length === 1 ? { output_id: ids[0] } : { output_ids: ids }),
    });
    if (!isUnmounted) emit("refreshShares");
    if (!applyDetailResult(request, res.detail)) return;
    forgetWorkPreviews(ids);
    if (
      galleryOpen.value &&
      (galleryGroupId.value === group.id || !activeGalleryGroup.value)
    ) {
      closeWorkGallery();
    }
    emit("notify", {
      text:
        res.message ||
        (ids.length > 1
          ? t("outputGallery.noticeAlbumDeleted")
          : t("workflowShare.toastWorkDeleted")),
      kind: "info",
      dedupeKey: `workflow-share-del-group-${group.id}`,
    });
  } catch (err) {
    if (!isCurrentDetailRequest(request)) return;
    emit("notify", {
      text: err instanceof Error ? err.message : String(err),
      kind: "error",
    });
  } finally {
    if (detailRequests.finish(request)) {
      deletingGroupId.value = "";
    }
  }
}

async function ensureWorkPreviewLoaded(workId: string, force = false) {
  const cleanId = (workId || "").trim();
  if (!cleanId || !selectedShareId.value) return;
  if (
    !force &&
    (workPreviewUrls.value[cleanId] || workPreviewLoading.value[cleanId])
  ) {
    return;
  }
  const work = detailWorks.value.find((w) => w.id === cleanId);
  if (!work?.available) {
    return;
  }
  if (!previewAbortController) {
    previewAbortController = new AbortController();
  }
  const request = detailRequests.begin(`preview:${cleanId}`);
  if (!request) return;
  const signal = previewAbortController.signal;
  workPreviewLoading.value = { ...workPreviewLoading.value, [cleanId]: true };
  if (workPreviewErrors.value[cleanId]) {
    const nextErr = { ...workPreviewErrors.value };
    delete nextErr[cleanId];
    workPreviewErrors.value = nextErr;
  }
  try {
    const url = await colabOneOutputPreviewURL(cleanId, signal);
    if (signal.aborted || !isCurrentDetailRequest(request)) return;
    workPreviewUrls.value = { ...workPreviewUrls.value, [cleanId]: url };
  } catch (err) {
    if (signal.aborted || !isCurrentDetailRequest(request)) return;
    workPreviewErrors.value = {
      ...workPreviewErrors.value,
      [cleanId]:
        err instanceof Error && err.message
          ? err.message
          : t("workflowShare.workPreviewFailed"),
    };
  } finally {
    if (detailRequests.finish(request)) {
      const nextLoading = { ...workPreviewLoading.value };
      delete nextLoading[cleanId];
      workPreviewLoading.value = nextLoading;
    }
  }
}

function handleWorkMediaError(item: ColabOneGalleryModalItem) {
  if (!item?.id) return;
  const nextUrls = { ...workPreviewUrls.value };
  delete nextUrls[item.id];
  workPreviewUrls.value = nextUrls;
  workPreviewErrors.value = {
    ...workPreviewErrors.value,
    [item.id]: t("workflowShare.workPreviewFailed"),
  };
}

async function handleDownloadWorkItem(item: ColabOneGalleryModalItem) {
  if (!item?.id || downloadingWorkId.value) return;
  const request = detailRequests.begin("download-item");
  if (!request) return;
  downloadingWorkId.value = item.id;
  try {
    await colabOneExportWorkflowOutput(item.id);
    if (!isCurrentDetailRequest(request)) return;
    emit("notify", {
      text: t("workflowShare.toastWorkDownloaded"),
      kind: "success",
      dedupeKey: `workflow-share-dl-${item.id}`,
    });
  } catch (err) {
    if (!isCurrentDetailRequest(request)) return;
    emit("notify", {
      text: err instanceof Error ? err.message : String(err),
      kind: "error",
    });
  } finally {
    if (detailRequests.finish(request)) {
      downloadingWorkId.value = "";
    }
  }
}

async function handleDownloadAllWorksZip() {
  const ids = availableFilteredWorkIds.value;
  if (!ids.length || downloadingWorksZip.value) return;
  const request = detailRequests.begin("download-all");
  if (!request) return;
  downloadingWorksZip.value = true;
  try {
    const baseName =
      (
        selectedShareSummary.value?.label ||
        selectedShareSummary.value?.id ||
        "share-works"
      )
        .replace(/[^\w\u4e00-\u9fa5-]+/g, "_")
        .slice(0, 40) || "share-works";
    await colabOneExportWorkflowOutputsZip(ids, `${baseName}-works.zip`);
    if (!isCurrentDetailRequest(request)) return;
    emit("notify", {
      text: t("workflowShare.toastWorksZipDownloaded", { count: ids.length }),
      kind: "success",
      dedupeKey: "workflow-share-works-zip",
    });
  } catch (err) {
    if (!isCurrentDetailRequest(request)) return;
    emit("notify", {
      text: err instanceof Error ? err.message : String(err),
      kind: "error",
    });
  } finally {
    if (detailRequests.finish(request)) {
      downloadingWorksZip.value = false;
    }
  }
}

async function handleDeleteWorkItem(item: ColabOneGalleryModalItem) {
  const shareId = selectedShareId.value;
  if (!shareId || !item?.id || deletingWorkId.value) return;
  const request = beginDetailMutation();
  if (!request) return;
  deletingWorkId.value = item.id;
  try {
    const res = await colabOneRunWorkflowShareAction(shareId, {
      action: "delete_output",
      output_id: item.id,
    });
    if (!isUnmounted) emit("refreshShares");
    if (!applyDetailResult(request, res.detail)) return;
    forgetWorkPreviews([item.id]);
    if (galleryOpen.value && !activeGalleryGroup.value) closeWorkGallery();
    emit("notify", {
      text: res.message || t("workflowShare.toastWorkDeleted"),
      kind: "info",
      dedupeKey: `workflow-share-del-work-${item.id}`,
    });
  } catch (err) {
    if (!isCurrentDetailRequest(request)) return;
    emit("notify", {
      text: err instanceof Error ? err.message : String(err),
      kind: "error",
    });
  } finally {
    if (detailRequests.finish(request)) {
      deletingWorkId.value = "";
    }
  }
}

// ---------------------------------------------------------------------------
// Governance Mutations (Quick Pause, Detail Save, Mid-Flight Actions)
// ---------------------------------------------------------------------------
async function handleQuickTogglePause(share: ColabOneWorkflowShareSummary) {
  if (!share?.id || isMutating.value) return;
  const request = modalRequests.begin("quick-action");
  if (!request) return;
  quickActionShareId.value = share.id;
  const action: ColabOneWorkflowShareActionKind = share.paused
    ? "resume"
    : "pause";
  try {
    await colabOneRunWorkflowShareAction(share.id, { action });
    if (!isUnmounted) emit("refreshShares");
    if (isUnmounted || !props.open || !modalRequests.isCurrent(request)) return;
    if (selectedShareId.value === share.id) {
      // The detail may have opened since this list action began. Refresh using
      // that view's own identity instead of installing the list action result.
      void fetchShareDetail(share.id, { silent: true });
    }
    emit("notify", {
      text:
        action === "pause"
          ? t("workflowShare.toastPaused")
          : t("workflowShare.toastResumed"),
      kind: "info",
      dedupeKey: `workflow-share-pause-${share.id}`,
    });
  } catch (err) {
    if (isUnmounted || !props.open || !modalRequests.isCurrent(request)) return;
    emit("notify", {
      text: err instanceof Error ? err.message : String(err),
      kind: "error",
    });
  } finally {
    if (modalRequests.finish(request)) {
      quickActionShareId.value = "";
    }
  }
}

async function runDetailAction(
  action: ColabOneWorkflowShareActionKind,
  extra: { task_id?: string; output_id?: string } = {},
) {
  const shareId = selectedShareId.value;
  if (!shareId || detailActionBusy.value) return;
  const request = beginDetailMutation();
  if (!request) return;
  const busyKey = extra.task_id ? `${action}:${extra.task_id}` : action;
  detailActionBusy.value = busyKey;
  openConfirmKey.value = "";
  try {
    const res = await colabOneRunWorkflowShareAction(shareId, {
      action,
      ...extra,
    });
    if (!isUnmounted) emit("refreshShares");
    if (!applyDetailResult(request, res.detail)) return;
    let toastText = res.message || "";
    if (!toastText) {
      switch (action) {
        case "pause":
          toastText = t("workflowShare.toastPaused");
          break;
        case "resume":
          toastText = t("workflowShare.toastResumed");
          break;
        case "stop_task":
          toastText = t("workflowShare.toastTaskStopped");
          break;
        case "stop_all_tasks":
          toastText = t("workflowShare.toastAllTasksStopped");
          break;
        case "release_gpu":
          toastText = t("workflowShare.toastGpuReleased");
          break;
        case "kick_sessions":
          toastText = t("workflowShare.toastSessionsKicked");
          break;
        case "reset_cu":
          toastText = t("workflowShare.toastCuReset");
          break;
        default:
          toastText = t("workflowShare.toastActionDone");
          break;
      }
    }
    emit("notify", {
      text: toastText,
      kind: action === "resume" || action === "reset_cu" ? "success" : "info",
      dedupeKey: `workflow-share-action-${shareId}-${busyKey}`,
    });
  } catch (err) {
    if (!isCurrentDetailRequest(request)) return;
    emit("notify", {
      text: err instanceof Error ? err.message : String(err),
      kind: "error",
    });
  } finally {
    if (detailRequests.finish(request)) {
      detailActionBusy.value = "";
    }
  }
}

function handleDetailAllowGpuUseChange(checked: boolean) {
  if (!detail.value) {
    editAllowGpuUse.value = checked;
    if (!checked) editAllowGpuStart.value = false;
    return;
  }
  const share = detail.value.share;
  if (
    !checked &&
    share.allow_gpu_use &&
    (share.owns_active_gpu || detailHasActiveGpuTasks.value)
  ) {
    // Ask host immediately whether to also stop running GPU tasks & release GPU.
    disableGpuStopActive.value = true;
    disableGpuConfirmOpen.value = true;
    return;
  }
  editAllowGpuUse.value = checked;
  if (!checked) {
    editAllowGpuStart.value = false;
  }
}

async function confirmDisableGpuPermission() {
  const shareId = selectedShareId.value;
  if (!shareId || disableGpuConfirmBusy.value) return;
  const request = beginDetailMutation();
  if (!request) return;
  const stopActive = disableGpuStopActive.value;
  disableGpuConfirmBusy.value = true;
  try {
    const res = await colabOneUpdateWorkflowShare(shareId, {
      allow_gpu_use: false,
      allow_gpu_start: false,
      stop_active_gpu: stopActive,
    });
    if (!isUnmounted) emit("refreshShares");
    if (!applyDetailResult(request, res, "preserve")) return;
    editAllowGpuUse.value = res.share.allow_gpu_use;
    editAllowGpuStart.value = res.share.allow_gpu_start;
    disableGpuConfirmOpen.value = false;
    emit("notify", {
      text: stopActive
        ? t("workflowShare.toastGpuDisabledAndStopped")
        : t("workflowShare.toastGpuDisabled"),
      kind: "info",
      dedupeKey: `workflow-share-gpu-disable-${shareId}`,
    });
  } catch (err) {
    if (!isCurrentDetailRequest(request)) return;
    emit("notify", {
      text: err instanceof Error ? err.message : String(err),
      kind: "error",
    });
  } finally {
    if (detailRequests.finish(request)) {
      disableGpuConfirmBusy.value = false;
    }
  }
}

async function handleSaveDetailPolicy() {
  const shareId = selectedShareId.value;
  const share = detail.value?.share;
  if (!shareId || !share || !detailCanMutatePolicy.value || detailSaving.value)
    return;
  if (editWorkflowIds.value.length === 0) {
    detailFormError.value = t("workflowShare.errSelectWorkflow");
    detailBasicSectionOpen.value = true;
    return;
  }
  const request = beginDetailMutation();
  if (!request) return;
  detailFormError.value = "";
  detailSaving.value = true;
  try {
    const req: ColabOneWorkflowShareUpdateRequest = {
      label: editLabel.value.trim(),
      title: editTitle.value.trim(),
      workflow_ids: [...editWorkflowIds.value],
      allow_gpu_use: editAllowGpuUse.value,
      allow_gpu_start: editAllowGpuUse.value ? editAllowGpuStart.value : false,
      cu_limit: Math.max(0, Number(editCuLimit.value) || 0),
      allowed_gpus: [...editAllowedGpus.value],
      allow_external_api: editAllowExternalApi.value,
      allow_download_output: editAllowDownloadOutput.value,
      allow_delete_output: editAllowDeleteOutput.value,
      allow_drive_export: editAllowDriveExport.value,
    };
    const res = await colabOneUpdateWorkflowShare(shareId, req);
    if (!isUnmounted) emit("refreshShares");
    if (!applyDetailResult(request, res, "force")) return;
    emit("notify", {
      text: t("workflowShare.toastPolicySaved"),
      kind: "success",
      dedupeKey: `workflow-share-save-${shareId}`,
    });
  } catch (err) {
    if (!isCurrentDetailRequest(request)) return;
    const msg = err instanceof Error ? err.message : String(err);
    detailFormError.value = msg;
    emit("notify", { text: msg, kind: "error" });
  } finally {
    if (detailRequests.finish(request)) {
      detailSaving.value = false;
    }
  }
}

function handleRevertDetailPolicy() {
  if (detail.value?.share) {
    syncDetailDraftFromShare(detail.value.share);
  }
}

// ---------------------------------------------------------------------------
// Watchers & Lifecycle
// ---------------------------------------------------------------------------
watch(
  () => props.open,
  (isOpen, wasOpen) => {
    modalRequests.reset(isOpen ? "manager" : "");
    quickActionShareId.value = "";
    if (!isOpen) {
      unbindModalEscape();
      if (wasOpen) {
        staleCreatedShareId.value = props.lastCreatedShare?.id || "";
      }
      seenCreatedInListId.value = "";
      openConfirmKey.value = "";
      closeDetailView();
      clearCopiedFeedback();
      return;
    }
    bindModalEscape();
    activeTab.value = "create";
    openConfirmKey.value = "";
    closeDetailView();
    resetCreateForm();
  },
  { immediate: true },
);

watch(studioEntries, () => {
  ensureInitialSelection();
});

watch(activeTab, (tab) => {
  if (tab === "create" && selectedShareId.value) {
    closeDetailView();
  }
});

watch(
  () => props.revokingId,
  (next, prev) => {
    if (next && next === selectedShareId.value) {
      detailRequests.invalidate("detail");
      detailLoading.value = false;
    }
    if (
      prev &&
      !next &&
      selectedShareId.value &&
      prev === selectedShareId.value
    ) {
      void fetchShareDetail(selectedShareId.value, {
        silent: true,
        forceSyncDraft: true,
      });
    }
  },
);

watch(
  [activeTab, sharesList, () => props.lastCreatedShare?.id ?? "", isMutating],
  ([nextTab, list, createdId, mutating], prev) => {
    if (!prev || nextTab !== prev[0] || mutating) {
      openConfirmKey.value = "";
    }
    if (
      selectedShareId.value &&
      !list.some((s) => s.id === selectedShareId.value)
    ) {
      closeDetailView();
    }
    if (openConfirmKey.value) {
      const sepIdx = openConfirmKey.value.indexOf(":");
      const kind = sepIdx >= 0 ? openConfirmKey.value.slice(0, sepIdx) : "";
      const targetId =
        sepIdx >= 0 ? openConfirmKey.value.slice(sepIdx + 1) : "";
      const target = list.find((s) => s.id === targetId);
      if (kind === "revoke" || kind === "delete") {
        if (!target) {
          openConfirmKey.value = "";
        } else if (kind === "revoke" && target.status === "revoked") {
          openConfirmKey.value = "";
        } else if (
          kind === "delete" &&
          !(canDeleteShare(target) && target.active_sessions > 0)
        ) {
          openConfirmKey.value = "";
        }
      }
    }
    if (!createdId) {
      seenCreatedInListId.value = "";
    } else if (list.some((s) => s.id === createdId)) {
      seenCreatedInListId.value = createdId;
    } else if (seenCreatedInListId.value === createdId) {
      staleCreatedShareId.value = createdId;
    }
  },
  { immediate: true },
);

watch(
  () => props.lastCreatedShare,
  (next) => {
    if (!next || next.id !== staleCreatedShareId.value) {
      staleCreatedShareId.value = "";
    }
  },
);

watch(workFilter, () => {
  prefetchVisibleWorkGroupCovers(filteredWorkGroups.value);
});

onBeforeUnmount(() => {
  isUnmounted = true;
  detailRequests.reset();
  modalRequests.reset();
  stopDetailPolling();
  clearWorkPreviews();
  unbindModalEscape();
  clearCopiedFeedback();
});

// ---------------------------------------------------------------------------
// Selection & Formatting Helpers
// ---------------------------------------------------------------------------
function requestClose() {
  if (!canClose.value) return;
  emit("update:open", false);
}

function isWorkflowSelected(id: string): boolean {
  return selectedWorkflowIds.value.includes(id);
}

function toggleWorkflow(id: string, checked: boolean) {
  if (isMutating.value) return;
  userTouchedSelection.value = true;
  const set = new Set(selectedWorkflowIds.value);
  if (checked) {
    set.add(id);
  } else {
    set.delete(id);
  }
  selectedWorkflowIds.value = studioEntries.value
    .map(entryShareId)
    .filter((entryId) => set.has(entryId));
  if (selectedWorkflowIds.value.length > 0) {
    validationError.value = "";
  }
}

function toggleEditWorkflow(id: string, checked: boolean) {
  if (!detailCanMutatePolicy.value || detailSaving.value) return;
  const set = new Set(editWorkflowIds.value);
  if (checked) {
    set.add(id);
  } else {
    set.delete(id);
  }
  const ordered = studioEntries.value
    .map(entryShareId)
    .filter((entryId) => set.has(entryId));
  // Preserve any custom/legacy IDs not in current studioEntries unless unchecked
  for (const existing of set) {
    if (!ordered.includes(existing)) {
      ordered.push(existing);
    }
  }
  editWorkflowIds.value = ordered;
  if (editWorkflowIds.value.length > 0) {
    detailFormError.value = "";
  }
}

function toggleAllowedGpu(listRef: "create" | "edit", tier: string) {
  const target = listRef === "create" ? createAllowedGpus : editAllowedGpus;
  const set = new Set(target.value);
  if (set.has(tier)) {
    set.delete(tier);
  } else {
    set.add(tier);
  }
  const next = COLABONE_WORKFLOW_SHARE_GPU_TIERS.filter((tTier) =>
    set.has(tTier),
  );
  // If user selected all 5 tiers, canonicalize to empty (= all allowed).
  target.value =
    next.length === COLABONE_WORKFLOW_SHARE_GPU_TIERS.length ? [] : [...next];
}

function onTtlChange(value: string | number) {
  if (
    value === "24h" ||
    value === "once" ||
    value === "7d" ||
    value === "forever"
  ) {
    ttlMode.value = value;
  }
}

function onWorkFilterChange(value: string | number) {
  if (
    value === "all" ||
    value === "image" ||
    value === "video" ||
    value === "audio"
  ) {
    workFilter.value = value;
  }
}

function handleCreateAllowGpuUseChange(checked: boolean) {
  createAllowGpuUse.value = checked;
  if (!checked) {
    createAllowGpuStart.value = false;
  }
}

function handleCreate() {
  if (selectedWorkflowIds.value.length === 0) {
    validationError.value = t("workflowShare.errSelectWorkflow");
    return;
  }
  if (!props.webConsoleState?.running || isMutating.value) {
    return;
  }
  validationError.value = "";
  emit("create", {
    label: labelDraft.value.trim(),
    title: titleDraft.value.trim(),
    workflow_ids: [...selectedWorkflowIds.value],
    ttl_mode: ttlMode.value,
    allow_gpu_use: createAllowGpuUse.value,
    allow_gpu_start: createAllowGpuUse.value
      ? createAllowGpuStart.value
      : false,
    cu_limit: Math.max(0, Number(createCuLimit.value) || 0),
    allowed_gpus: [...createAllowedGpus.value],
    allow_external_api: createAllowExternalApi.value,
    allow_download_output: createAllowDownloadOutput.value,
    allow_delete_output: createAllowDeleteOutput.value,
    allow_drive_export: createAllowDriveExport.value,
  });
}

function shareCopyUrl(share: ColabOneWorkflowShareSummary): string {
  return (share.url || share.local_url || "").trim();
}

async function handleCopyLink(url: string, key: string) {
  const cleanUrl = (url || "").trim();
  if (!cleanUrl) return;
  const seq = ++copySeq;
  let copied = false;
  if (props.copyLink) {
    try {
      copied = Boolean(await props.copyLink(cleanUrl));
    } catch {
      copied = false;
    }
  } else {
    try {
      await colabOneWriteClipboard(cleanUrl);
      copied = true;
    } catch {
      copied = false;
    }
    emit("copyLink", cleanUrl);
  }
  if (!copied || isUnmounted || !props.open || seq !== copySeq) {
    return;
  }
  clearCopiedFeedback();
  copiedKey.value = key;
  copiedTimer = setTimeout(() => {
    copiedKey.value = "";
    copiedTimer = null;
  }, 1800);
}

function statusTagColor(status: ColabOneWorkflowShareStatus): string {
  switch (status) {
    case "active":
      return "success";
    case "paused":
      return "orange";
    case "used":
      return "warning";
    case "revoked":
      return "error";
    default:
      return "default";
  }
}

function statusLabel(status: ColabOneWorkflowShareStatus): string {
  switch (status) {
    case "active":
      return t("workflowShare.statusActive");
    case "paused":
      return t("workflowShare.statusPaused");
    case "used":
      return t("workflowShare.statusUsed");
    case "revoked":
      return t("workflowShare.statusRevoked");
    default:
      return t("workflowShare.statusExpired");
  }
}

function gpuPermissionBadgeText(share: ColabOneWorkflowShareSummary): string {
  if (!share.allow_gpu_use) {
    return t("workflowShare.badgeGpuDisabled");
  }
  if (share.allow_gpu_start) {
    return t("workflowShare.badgeGpuStartAllowed");
  }
  return t("workflowShare.badgeGpuReuseOnly");
}

function canDeleteShare(share: ColabOneWorkflowShareSummary): boolean {
  return (
    share.status === "revoked" ||
    share.status === "expired" ||
    share.status === "used"
  );
}

function resolveShareWorkflowNames(workflowIds: readonly string[]): string[] {
  const list = Array.isArray(workflowIds) ? workflowIds : [];
  const entryById = new Map<string, ColabOneStudioWorkflowEntry>();
  for (const entry of studioEntries.value) {
    entryById.set(entryShareId(entry), entry);
    entryById.set(entry.key, entry);
  }
  const workflowById = new Map<string, WorkflowTemplate>();
  for (const wf of props.workflows || []) {
    if (wf?.id) {
      workflowById.set(wf.id, wf);
    }
  }

  const names: string[] = [];
  const seen = new Set<string>();
  for (const rawId of list) {
    const id = typeof rawId === "string" ? rawId.trim() : "";
    if (!id) continue;
    let resolved = id;
    if (id === COLABONE_DIGITAL_HUMAN_GROUP_KEY) {
      resolved = t("comfy.digitalHumanUnifiedName");
    } else {
      const matchedEntry = entryById.get(id);
      if (matchedEntry) {
        resolved = matchedEntry.isGroup
          ? t("comfy.digitalHumanUnifiedName")
          : tb(matchedEntry.primary.name);
      } else {
        const matchedWorkflow = workflowById.get(id);
        if (matchedWorkflow) {
          resolved = tb(matchedWorkflow.name);
        }
      }
    }
    if (!seen.has(resolved)) {
      seen.add(resolved);
      names.push(resolved);
    }
  }
  return names;
}

function resolveWorkWorkflowLabel(work: ColabOneWorkflowShareWorkItem): string {
  if (work.workflow_id) {
    const resolved = resolveShareWorkflowNames([work.workflow_id]);
    if (resolved.length > 0 && resolved[0] !== work.workflow_id) {
      return resolved[0];
    }
  }
  if (work.workflow_name) {
    return work.workflow_name;
  }
  return work.workflow_id || t("workflowShare.defaultRemark");
}

function resolveTaskWorkflowLabel(
  task: ColabOneWorkflowShareActiveTask,
): string {
  if (task.workflow_id) {
    const resolved = resolveShareWorkflowNames([task.workflow_id]);
    if (resolved.length > 0 && resolved[0] !== task.workflow_id) {
      return resolved[0];
    }
  }
  return task.workflow_name || task.summary || task.workflow_id || task.id;
}

function formatEpochShort(epoch?: number): string {
  if (!epoch || !Number.isFinite(epoch)) return "";
  const ms = epoch > 1e12 ? epoch : epoch * 1000;
  const dt = new Date(ms);
  if (Number.isNaN(dt.getTime())) return "";
  const sameYear = dt.getFullYear() === new Date().getFullYear();
  try {
    return new Intl.DateTimeFormat(colabOneLocaleCode.value, {
      ...(sameYear ? {} : { year: "numeric" }),
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    }).format(dt);
  } catch {
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())} ${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
  }
}

function formatElapsedCompact(seconds?: number): string {
  if (!seconds || !Number.isFinite(seconds) || seconds <= 0) return "";
  const s = Math.floor(seconds);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return rem > 0 ? `${m}m ${rem}s` : `${m}m`;
}

function formatShareExpiry(share: ColabOneWorkflowShareSummary): string {
  if (share.single_use || share.ttl_mode === "once") {
    return t("workflowShare.metaSingleUse");
  }
  if (share.ttl_mode === "forever" || !share.expires_at) {
    return t("workflowShare.metaNeverExpires");
  }
  const formatted = formatEpochShort(share.expires_at);
  if (!formatted) {
    return t("workflowShare.metaNeverExpires");
  }
  return t("workflowShare.metaExpiresAt", { time: formatted });
}

function entrySubtitle(entry: ColabOneStudioWorkflowEntry): string {
  if (entry.isGroup) {
    return t("workflowShare.digitalHumanGroupSub");
  }
  return entry.primary.description ? tb(entry.primary.description) : "";
}
</script>

<template>
  <AModal
    :open="open"
    :width="inDetailView ? 860 : 660"
    :style="{ maxWidth: 'calc(100vw - 24px)' }"
    :centered="true"
    :closable="canClose"
    :mask-closable="canClose"
    :keyboard="canClose && !hasInnerOverlayOpen"
    :footer="null"
    :z-index="1050"
    wrap-class-name="co-workflow-share-modal-wrap"
    @cancel="requestClose"
  >
    <template #title>
      <div class="co-ws-title">
        <span class="co-ws-title-icon" aria-hidden="true">
          <PhShareNetwork :size="17" weight="duotone" />
        </span>
        <span class="co-ws-title-text">{{
          t("workflowShare.modalTitle")
        }}</span>
        <ATag
          v-if="activeShareCount > 0"
          color="blue"
          :bordered="false"
          class="co-ws-title-tag"
        >
          {{
            t("webConsole.workflowShareActiveTag", { count: activeShareCount })
          }}
        </ATag>
      </div>
    </template>

    <div class="co-ws-body" data-testid="workflow-share-modal">
      <!-- Web Console status banner (hidden inside detail view to preserve vertical space) -->
      <template v-if="!inDetailView">
        <AAlert
          v-if="!webConsoleState.running"
          type="warning"
          show-icon
          :message="t('workflowShare.webConsoleOffTitle')"
          class="co-ws-offline-alert"
          data-testid="workflow-share-webconsole-off-alert"
        >
          <template #description>
            <div class="co-ws-offline-desc">
              <p class="co-ws-offline-copy">
                {{ t("workflowShare.webConsoleOffDesc") }}
              </p>
              <div v-if="canManageWebConsole" class="co-ws-offline-actions">
                <AButton
                  type="primary"
                  size="small"
                  :loading="enablingWebConsole"
                  data-testid="workflow-share-enable-webconsole-btn"
                  @click="emit('enableWebConsole')"
                >
                  <template #icon><PhPower :size="14" /></template>
                  {{ t("workflowShare.enableWebConsoleBtn") }}
                </AButton>
                <AButton
                  size="small"
                  type="link"
                  class="co-ws-inline-link-btn"
                  data-testid="workflow-share-open-settings-btn"
                  @click="emit('openWebConsoleSettings')"
                >
                  <template #icon><PhGearSix :size="14" /></template>
                  {{ t("workflowShare.openWebConsoleSettingsBtn") }}
                </AButton>
              </div>
            </div>
          </template>
        </AAlert>

        <div
          v-else-if="!publicOrigin"
          class="co-ws-origin-banner is-local"
          data-testid="workflow-share-local-origin-hint"
        >
          <PhInfo
            :size="15"
            weight="duotone"
            class="co-ws-origin-icon"
            aria-hidden="true"
          />
          <span class="co-ws-origin-text">
            {{
              hasLanOrigin
                ? canManageWebConsole
                  ? t("workflowShare.lanOriginHint")
                  : t("workflowShare.lanOriginWebHint")
                : canManageWebConsole
                  ? t("workflowShare.noPublicOriginHint")
                  : t("workflowShare.noPublicOriginWebHint")
            }}
          </span>
          <AButton
            v-if="canManageWebConsole"
            size="small"
            type="link"
            class="co-ws-origin-settings-btn"
            data-testid="workflow-share-open-settings-btn"
            @click="emit('openWebConsoleSettings')"
          >
            {{ t("workflowShare.openWebConsoleSettingsBtn") }}
          </AButton>
        </div>

        <div
          v-else
          class="co-ws-origin-banner is-public"
          data-testid="workflow-share-public-origin-hint"
        >
          <PhGlobe
            :size="15"
            weight="duotone"
            class="co-ws-origin-icon"
            aria-hidden="true"
          />
          <span class="co-ws-origin-text">
            {{ publicOriginHintParts.before
            }}<code class="co-ws-inline-code"
              ><ColabOnePrivacyText :text="publicOrigin" kind="url" /></code
            >{{ publicOriginHintParts.after }}
          </span>
        </div>
      </template>

      <!-- ================================================================= -->
      <!-- SHARE DETAIL VIEW (IN-MODAL DRILLDOWN)                            -->
      <!-- ================================================================= -->
      <div
        v-if="inDetailView"
        class="co-ws-detail-view"
        data-testid="workflow-share-detail-view"
      >
        <!-- Sticky Detail Top Bar -->
        <div class="co-ws-detail-bar">
          <div class="co-ws-detail-bar-left">
            <AButton
              size="small"
              class="co-ws-back-btn"
              data-testid="workflow-share-detail-back"
              @click="closeDetailView"
            >
              <template #icon><PhArrowLeft :size="14" /></template>
              {{ t("workflowShare.detailBackBtn") }}
            </AButton>
            <div class="co-ws-detail-heading">
              <strong class="co-ws-detail-name">
                {{
                  selectedShareSummary?.label ||
                  t("workflowShare.defaultRemark")
                }}
              </strong>
              <ATag
                v-if="selectedShareSummary"
                :color="statusTagColor(selectedShareSummary.status)"
                :bordered="false"
                class="co-ws-status-tag"
              >
                {{ statusLabel(selectedShareSummary.status) }}
              </ATag>
              <ATag
                v-if="selectedShareSummary?.cu_exhausted"
                color="error"
                :bordered="false"
                class="co-ws-status-tag"
              >
                {{ t("workflowShare.cuExhaustedBadge") }}
              </ATag>
              <ATag
                v-if="selectedShareSummary?.owns_active_gpu"
                color="processing"
                :bordered="false"
                class="co-ws-status-tag"
              >
                {{ t("workflowShare.ownsGpuBadge") }}
              </ATag>
            </div>
          </div>

          <div class="co-ws-detail-bar-actions">
            <AButton
              v-if="
                selectedShareSummary &&
                colabOneCanManageWorkflowShare(selectedShareSummary)
              "
              size="small"
              :loading="
                detailActionBusy === 'pause' || detailActionBusy === 'resume'
              "
              :disabled="isMutating"
              data-testid="workflow-share-detail-pause-btn"
              @click="
                runDetailAction(
                  selectedShareSummary.paused ? 'resume' : 'pause',
                )
              "
            >
              <template #icon>
                <PhPlay v-if="selectedShareSummary.paused" :size="13" />
                <PhPause v-else :size="13" />
              </template>
              {{
                selectedShareSummary.paused
                  ? t("workflowShare.resumeShareBtn")
                  : t("workflowShare.pauseShareBtn")
              }}
            </AButton>

            <AButton
              v-if="
                selectedShareSummary &&
                selectedShareSummary.can_copy_link &&
                shareCopyUrl(selectedShareSummary)
              "
              size="small"
              data-testid="workflow-share-detail-copy-btn"
              @click="
                handleCopyLink(
                  shareCopyUrl(selectedShareSummary),
                  `detail:${selectedShareSummary.id}`,
                )
              "
            >
              <template #icon>
                <PhCheck
                  v-if="copiedKey === `detail:${selectedShareSummary.id}`"
                  :size="13"
                />
                <PhCopy v-else :size="13" />
              </template>
              {{ t("workflowShare.copyLinkBtn") }}
            </AButton>

            <APopconfirm
              v-if="
                selectedShareSummary &&
                selectedShareSummary.status !== 'revoked'
              "
              placement="bottomRight"
              :open="openConfirmKey === `revoke:${selectedShareSummary.id}`"
              :title="
                t('workflowShare.revokeConfirmTitle', {
                  name:
                    selectedShareSummary.label ||
                    t('workflowShare.defaultRemark'),
                })
              "
              :description="t('workflowShare.revokeConfirmDesc')"
              :ok-text="t('workflowShare.revokeBtn')"
              :cancel-text="t('common.cancel')"
              :ok-button-props="{ danger: true }"
              :overlay-style="{ zIndex: 1080 }"
              :disabled="isMutating"
              @open-change="
                (val) =>
                  setConfirmOpen(`revoke:${selectedShareSummary!.id}`, val)
              "
              @confirm="emit('revoke', selectedShareSummary!.id)"
            >
              <AButton
                size="small"
                danger
                :loading="revokingId === selectedShareSummary.id"
                :disabled="isMutating"
                data-testid="workflow-share-detail-revoke-btn"
              >
                <template #icon><PhProhibit :size="13" /></template>
                {{ t("workflowShare.revokeBtn") }}
              </AButton>
            </APopconfirm>

            <AButton
              size="small"
              :loading="detailLoading"
              :disabled="isMutating"
              :aria-label="t('workflowShare.detailRefreshAria')"
              data-testid="workflow-share-detail-refresh-btn"
              @click="fetchShareDetail(selectedShareId, { silent: false })"
            >
              <template #icon><PhArrowsClockwise :size="13" /></template>
            </AButton>
          </div>
        </div>

        <!-- Detail Loading / Error -->
        <div
          v-if="detailLoading && !detail"
          class="co-ws-loading"
          role="status"
          aria-busy="true"
        >
          <ASpin size="small" />
          <span>{{ t("common.loading") }}</span>
        </div>

        <AAlert
          v-else-if="detailError && !detail"
          type="error"
          show-icon
          :message="detailError"
        >
          <template #action>
            <AButton
              size="small"
              @click="
                fetchShareDetail(selectedShareId, { forceSyncDraft: true })
              "
            >
              {{ t("workflowShare.retryBtn") }}
            </AButton>
          </template>
        </AAlert>

        <!-- Detail Scroll Body -->
        <div v-else-if="detail" class="co-ws-detail-scroll">
          <!-- Section A: Active Tasks & Urgent Mid-Flight Controls -->
          <section
            v-if="detailHasLiveActivity"
            class="co-ws-detail-card is-live"
            data-testid="workflow-share-detail-live-card"
          >
            <div class="co-ws-detail-card-head">
              <div class="co-ws-detail-card-title-group">
                <PhCpu :size="15" weight="duotone" class="co-ws-card-icon" />
                <span class="co-ws-detail-card-title">
                  {{ t("workflowShare.detailLiveSectionTitle") }}
                </span>
                <ATag
                  v-if="detail.share.owns_active_gpu && detail.runtime_gpu_name"
                  color="processing"
                  :bordered="false"
                  class="co-ws-status-tag"
                >
                  {{ detail.runtime_gpu_name }}
                  <template
                    v-if="detail.runtime_rate && detail.runtime_rate > 0"
                  >
                    · {{ formatCU(detail.runtime_rate) }} CU/h
                  </template>
                </ATag>
              </div>

              <div class="co-ws-live-urgent-actions">
                <APopconfirm
                  v-if="detailActiveTasks.length > 0"
                  placement="topRight"
                  :open="openConfirmKey === 'action:stop_all_tasks'"
                  :title="t('workflowShare.stopAllTasksConfirmTitle')"
                  :description="
                    t('workflowShare.stopAllTasksConfirmDesc', {
                      count: detailActiveTasks.length,
                    })
                  "
                  :ok-text="t('workflowShare.stopAllTasksBtn')"
                  :cancel-text="t('common.cancel')"
                  :ok-button-props="{ danger: true }"
                  :overlay-style="{ zIndex: 1080 }"
                  :disabled="isMutating"
                  @open-change="
                    (val) => setConfirmOpen('action:stop_all_tasks', val)
                  "
                  @confirm="runDetailAction('stop_all_tasks')"
                >
                  <AButton
                    size="small"
                    danger
                    :loading="detailActionBusy === 'stop_all_tasks'"
                    :disabled="isMutating"
                    data-testid="workflow-share-stop-all-tasks-btn"
                  >
                    <template #icon><PhStop :size="13" /></template>
                    {{ t("workflowShare.stopAllTasksBtn") }}
                  </AButton>
                </APopconfirm>

                <APopconfirm
                  v-if="detail.share.owns_active_gpu"
                  placement="topRight"
                  :open="openConfirmKey === 'action:release_gpu'"
                  :title="t('workflowShare.forceReleaseGpuConfirmTitle')"
                  :description="t('workflowShare.forceReleaseGpuConfirmDesc')"
                  :ok-text="t('workflowShare.forceReleaseGpuBtn')"
                  :cancel-text="t('common.cancel')"
                  :ok-button-props="{ danger: true }"
                  :overlay-style="{ zIndex: 1080 }"
                  :disabled="isMutating"
                  @open-change="
                    (val) => setConfirmOpen('action:release_gpu', val)
                  "
                  @confirm="runDetailAction('release_gpu')"
                >
                  <AButton
                    size="small"
                    type="primary"
                    danger
                    :loading="detailActionBusy === 'release_gpu'"
                    :disabled="isMutating"
                    data-testid="workflow-share-force-release-gpu-btn"
                  >
                    <template #icon><PhPower :size="13" /></template>
                    {{ t("workflowShare.forceReleaseGpuBtn") }}
                  </AButton>
                </APopconfirm>

                <APopconfirm
                  v-if="detail.share.active_sessions > 0"
                  placement="topRight"
                  :open="openConfirmKey === 'action:kick_sessions'"
                  :title="t('workflowShare.kickSessionsConfirmTitle')"
                  :description="
                    t('workflowShare.kickSessionsConfirmDesc', {
                      count: detail.share.active_sessions,
                    })
                  "
                  :ok-text="t('workflowShare.kickSessionsBtn')"
                  :cancel-text="t('common.cancel')"
                  :overlay-style="{ zIndex: 1080 }"
                  :disabled="isMutating"
                  @open-change="
                    (val) => setConfirmOpen('action:kick_sessions', val)
                  "
                  @confirm="runDetailAction('kick_sessions')"
                >
                  <AButton
                    size="small"
                    :loading="detailActionBusy === 'kick_sessions'"
                    :disabled="isMutating"
                    data-testid="workflow-share-kick-sessions-btn"
                  >
                    <template #icon><PhSignOut :size="13" /></template>
                    {{
                      t("workflowShare.kickSessionsBtnCount", {
                        count: detail.share.active_sessions,
                      })
                    }}
                  </AButton>
                </APopconfirm>
              </div>
            </div>

            <!-- Active Task Rows -->
            <div v-if="detailActiveTasks.length > 0" class="co-ws-task-list">
              <div
                v-for="task in detailActiveTasks"
                :key="task.id"
                class="co-ws-task-row"
                :data-testid="`workflow-share-active-task-${task.id}`"
              >
                <div class="co-ws-task-info">
                  <div class="co-ws-task-head">
                    <span class="co-ws-task-name">
                      {{ resolveTaskWorkflowLabel(task) }}
                    </span>
                    <ATag
                      :color="task.local_api ? 'purple' : 'blue'"
                      :bordered="false"
                      class="co-ws-mini-tag"
                    >
                      {{
                        task.local_api
                          ? t("workflowShare.taskBadgeApi")
                          : t("workflowShare.taskBadgeGpu")
                      }}
                    </ATag>
                    <ATag
                      :color="
                        task.state === 'queued' ? 'default' : 'processing'
                      "
                      :bordered="false"
                      class="co-ws-mini-tag"
                    >
                      {{
                        task.state === "queued"
                          ? t("workflowShare.taskStateQueued", {
                              pos: task.queue_position || 1,
                            })
                          : `${Math.round(task.progress || 0)}%`
                      }}
                    </ATag>
                    <span
                      v-if="task.elapsed_seconds"
                      class="co-ws-task-elapsed"
                    >
                      {{ formatElapsedCompact(task.elapsed_seconds) }}
                    </span>
                  </div>
                  <span v-if="task.message" class="co-ws-task-msg">
                    {{ task.message }}
                  </span>
                </div>
                <AButton
                  size="small"
                  danger
                  ghost
                  :loading="detailActionBusy === `stop_task:${task.id}`"
                  :disabled="isMutating"
                  :data-testid="`workflow-share-stop-task-${task.id}`"
                  @click="runDetailAction('stop_task', { task_id: task.id })"
                >
                  <template #icon><PhStop :size="12" /></template>
                  {{ t("workflowShare.stopTaskBtn") }}
                </AButton>
              </div>
            </div>
          </section>

          <!-- Section B: Governance & Guest Config Overview Grid -->
          <div class="co-ws-detail-grid">
            <!-- Left: Governance & CU Quota Card -->
            <section
              class="co-ws-detail-card co-ws-governance-card"
              data-testid="workflow-share-detail-policy-card"
            >
              <div class="co-ws-detail-card-head">
                <div class="co-ws-detail-card-title-group">
                  <PhSlidersHorizontal
                    :size="15"
                    weight="duotone"
                    class="co-ws-card-icon"
                  />
                  <span class="co-ws-detail-card-title">
                    {{ t("workflowShare.detailPolicyTitle") }}
                  </span>
                </div>
                <span class="co-ws-meta-item">
                  <PhClock :size="12" aria-hidden="true" />
                  <span>{{ formatShareExpiry(detail.share) }}</span>
                </span>
              </div>

              <!-- CU Usage Bar & Reset -->
              <div class="co-ws-cu-panel">
                <div class="co-ws-cu-panel-head">
                  <div class="co-ws-cu-numbers">
                    <span class="co-ws-cu-label">
                      {{ t("workflowShare.cuUsageLabel") }}
                    </span>
                    <strong
                      class="co-ws-cu-value"
                      :class="cuStatusClass(detail.share)"
                    >
                      <template v-if="detail.share.cu_limit > 0">
                        {{ formatCU(detail.share.cu_used) }} /
                        {{ formatCU(detail.share.cu_limit) }} CU
                      </template>
                      <template v-else>
                        {{ formatCU(detail.share.cu_used) }} CU ·
                        {{ t("workflowShare.cuUnlimited") }}
                      </template>
                    </strong>
                  </div>

                  <APopconfirm
                    placement="topRight"
                    :open="openConfirmKey === 'action:reset_cu'"
                    :title="t('workflowShare.resetCuConfirmTitle')"
                    :description="t('workflowShare.resetCuConfirmDesc')"
                    :ok-text="t('workflowShare.resetCuBtn')"
                    :cancel-text="t('common.cancel')"
                    :overlay-style="{ zIndex: 1080 }"
                    :disabled="
                      isMutating ||
                      !detailCanMutatePolicy ||
                      detail.share.cu_used <= 0
                    "
                    @open-change="
                      (val) => setConfirmOpen('action:reset_cu', val)
                    "
                    @confirm="runDetailAction('reset_cu')"
                  >
                    <AButton
                      size="small"
                      :loading="detailActionBusy === 'reset_cu'"
                      :disabled="
                        isMutating ||
                        !detailCanMutatePolicy ||
                        detail.share.cu_used <= 0
                      "
                      data-testid="workflow-share-reset-cu-btn"
                    >
                      <template #icon>
                        <PhArrowCounterClockwise :size="12" />
                      </template>
                      {{ t("workflowShare.resetCuBtn") }}
                    </AButton>
                  </APopconfirm>
                </div>

                <div
                  v-if="detail.share.cu_limit > 0"
                  class="co-ws-cu-track"
                  aria-hidden="true"
                >
                  <div
                    class="co-ws-cu-fill"
                    :class="cuStatusClass(detail.share)"
                    :style="{ width: `${cuPercent(detail.share)}%` }"
                  />
                </div>
              </div>

              <!-- GPU Toggles -->
              <div class="co-ws-toggle-list">
                <div class="co-ws-toggle-row">
                  <div class="co-ws-toggle-copy">
                    <span class="co-ws-toggle-title">
                      {{ t("workflowShare.policyAllowGpuUse") }}
                    </span>
                    <span class="co-ws-toggle-hint">
                      {{ t("workflowShare.policyAllowGpuUseHint") }}
                    </span>
                  </div>
                  <ASwitch
                    :checked="editAllowGpuUse"
                    :disabled="!detailCanMutatePolicy || isMutating"
                    size="small"
                    data-testid="workflow-share-edit-allow-gpu-use"
                    @update:checked="
                      (val) => handleDetailAllowGpuUseChange(Boolean(val))
                    "
                  />
                </div>

                <div
                  class="co-ws-toggle-row"
                  :class="{ 'is-dimmed': !editAllowGpuUse }"
                >
                  <div class="co-ws-toggle-copy">
                    <span class="co-ws-toggle-title">
                      {{ t("workflowShare.policyAllowGpuStart") }}
                    </span>
                    <span class="co-ws-toggle-hint">
                      {{ t("workflowShare.policyAllowGpuStartHint") }}
                    </span>
                  </div>
                  <ASwitch
                    :checked="editAllowGpuUse && editAllowGpuStart"
                    :disabled="
                      !detailCanMutatePolicy || !editAllowGpuUse || isMutating
                    "
                    size="small"
                    data-testid="workflow-share-edit-allow-gpu-start"
                    @update:checked="
                      (val) => {
                        editAllowGpuStart = Boolean(val);
                      }
                    "
                  />
                </div>
              </div>

              <!-- CU Limit Editor -->
              <div class="co-ws-policy-block">
                <div class="co-ws-policy-row-head">
                  <span class="co-ws-field-label">
                    {{ t("workflowShare.policyCuLimit") }}
                  </span>
                  <span class="co-ws-field-sub">
                    {{ t("workflowShare.policyCuLimitZeroHint") }}
                  </span>
                </div>
                <div class="co-ws-cu-editor-row">
                  <AInputNumber
                    v-model:value="editCuLimit"
                    :min="0"
                    :max="100000"
                    :step="10"
                    :precision="2"
                    size="small"
                    :disabled="!detailCanMutatePolicy || isMutating"
                    class="co-ws-cu-input"
                    data-testid="workflow-share-edit-cu-limit"
                  />
                  <div class="co-ws-preset-chips">
                    <button
                      v-for="preset in CU_LIMIT_PRESETS"
                      :key="preset"
                      type="button"
                      class="co-ws-preset-chip"
                      :class="{
                        'is-active':
                          Math.abs((Number(editCuLimit) || 0) - preset) < 1e-6,
                      }"
                      :disabled="!detailCanMutatePolicy || isMutating"
                      @click="editCuLimit = preset"
                    >
                      {{
                        preset === 0
                          ? t("workflowShare.cuUnlimited")
                          : `${preset} CU`
                      }}
                    </button>
                  </div>
                </div>
                <p
                  v-if="detailCuLoweringTriggersExhaustion"
                  class="co-ws-inline-warn"
                >
                  <PhWarningCircle :size="13" weight="fill" />
                  <span>{{ t("workflowShare.cuLowerWarning") }}</span>
                </p>
              </div>

              <!-- Allowed GPU Tiers -->
              <div
                class="co-ws-policy-block"
                :class="{ 'is-dimmed': !editAllowGpuUse }"
              >
                <div class="co-ws-policy-row-head">
                  <span class="co-ws-field-label">
                    {{ t("workflowShare.policyAllowedGpus") }}
                  </span>
                  <span class="co-ws-field-sub">
                    {{
                      editAllowedGpus.length === 0
                        ? t("workflowShare.policyAllowedGpusAll")
                        : t("workflowShare.policyAllowedGpusSelected", {
                            count: editAllowedGpus.length,
                          })
                    }}
                  </span>
                </div>
                <div class="co-ws-gpu-chips">
                  <button
                    type="button"
                    class="co-ws-gpu-chip"
                    :class="{ 'is-active': editAllowedGpus.length === 0 }"
                    :disabled="
                      !detailCanMutatePolicy || !editAllowGpuUse || isMutating
                    "
                    @click="editAllowedGpus = []"
                  >
                    {{ t("workflowShare.gpuTierAll") }}
                  </button>
                  <button
                    v-for="opt in gpuTierOptions"
                    :key="opt.tier"
                    type="button"
                    class="co-ws-gpu-chip"
                    :class="{
                      'is-active': editAllowedGpus.includes(opt.tier),
                    }"
                    :title="opt.spec"
                    :disabled="
                      !detailCanMutatePolicy || !editAllowGpuUse || isMutating
                    "
                    @click="toggleAllowedGpu('edit', opt.tier)"
                  >
                    {{ opt.label }}
                  </button>
                </div>
              </div>

              <!-- Granular Entitlements -->
              <div class="co-ws-policy-block">
                <span class="co-ws-field-label">
                  {{ t("workflowShare.policyEntitlementsTitle") }}
                </span>
                <div class="co-ws-entitlements-grid">
                  <label class="co-ws-entitlement-item">
                    <span>{{ t("workflowShare.policyAllowExternalApi") }}</span>
                    <ASwitch
                      v-model:checked="editAllowExternalApi"
                      size="small"
                      :disabled="!detailCanMutatePolicy || isMutating"
                      data-testid="workflow-share-edit-allow-external-api"
                    />
                  </label>
                  <label class="co-ws-entitlement-item">
                    <span>{{ t("workflowShare.policyAllowDownload") }}</span>
                    <ASwitch
                      v-model:checked="editAllowDownloadOutput"
                      size="small"
                      :disabled="!detailCanMutatePolicy || isMutating"
                      data-testid="workflow-share-edit-allow-download"
                    />
                  </label>
                  <label class="co-ws-entitlement-item">
                    <span>{{ t("workflowShare.policyAllowDelete") }}</span>
                    <ASwitch
                      v-model:checked="editAllowDeleteOutput"
                      size="small"
                      :disabled="!detailCanMutatePolicy || isMutating"
                      data-testid="workflow-share-edit-allow-delete"
                    />
                  </label>
                  <label class="co-ws-entitlement-item">
                    <span>{{ t("workflowShare.policyAllowDriveExport") }}</span>
                    <ASwitch
                      v-model:checked="editAllowDriveExport"
                      size="small"
                      :disabled="!detailCanMutatePolicy || isMutating"
                      data-testid="workflow-share-edit-allow-drive"
                    />
                  </label>
                </div>
              </div>

              <!-- Collapsible Basic Info & Workflows Editor -->
              <div class="co-ws-collapse-block">
                <button
                  type="button"
                  class="co-ws-collapse-trigger"
                  @click="detailBasicSectionOpen = !detailBasicSectionOpen"
                >
                  <span>{{ t("workflowShare.detailEditBasicToggle") }}</span>
                  <PhCaretUp v-if="detailBasicSectionOpen" :size="13" />
                  <PhCaretDown v-else :size="13" />
                </button>
                <div
                  v-if="detailBasicSectionOpen"
                  class="co-ws-collapse-content"
                >
                  <div class="co-ws-fields-grid">
                    <div class="co-ws-field">
                      <span class="co-ws-field-label">
                        {{ t("workflowShare.labelField") }}
                      </span>
                      <AInput
                        v-model:value="editLabel"
                        size="small"
                        :maxlength="80"
                        allow-clear
                        :disabled="!detailCanMutatePolicy || isMutating"
                      />
                    </div>
                    <div class="co-ws-field">
                      <span class="co-ws-field-label">
                        {{ t("workflowShare.titleField") }}
                      </span>
                      <AInput
                        v-model:value="editTitle"
                        size="small"
                        :maxlength="80"
                        allow-clear
                        :disabled="!detailCanMutatePolicy || isMutating"
                      />
                    </div>
                  </div>
                  <div class="co-ws-mini-wf-list">
                    <label
                      v-for="entry in studioEntries"
                      :key="entry.key"
                      class="co-ws-mini-wf-item"
                    >
                      <ACheckbox
                        :checked="editWorkflowIds.includes(entryShareId(entry))"
                        :disabled="!detailCanMutatePolicy || isMutating"
                        @update:checked="
                          (val) =>
                            toggleEditWorkflow(
                              entryShareId(entry),
                              Boolean(val),
                            )
                        "
                      />
                      <span class="co-ws-mini-wf-label">
                        {{
                          entry.isGroup
                            ? t("comfy.digitalHumanUnifiedName")
                            : tb(entry.primary.name)
                        }}
                      </span>
                    </label>
                  </div>
                </div>
              </div>

              <p v-if="detailFormError" class="co-ws-field-error" role="alert">
                {{ detailFormError }}
              </p>

              <!-- Save / Revert Bar -->
              <div v-if="detailCanMutatePolicy" class="co-ws-policy-footer">
                <span class="co-ws-policy-dirty-hint">
                  {{
                    isDetailDirty
                      ? t("workflowShare.detailUnsavedHint")
                      : t("workflowShare.detailSavedHint")
                  }}
                </span>
                <div class="co-ws-policy-footer-btns">
                  <AButton
                    v-if="isDetailDirty"
                    size="small"
                    :disabled="detailSaving"
                    @click="handleRevertDetailPolicy"
                  >
                    {{ t("workflowShare.revertBtn") }}
                  </AButton>
                  <AButton
                    type="primary"
                    size="small"
                    :loading="detailSaving"
                    :disabled="!isDetailDirty || isMutating"
                    data-testid="workflow-share-detail-save-btn"
                    @click="handleSaveDetailPolicy"
                  >
                    {{ t("workflowShare.savePolicyBtn") }}
                  </AButton>
                </div>
              </div>
            </section>

            <!-- Right: Read-only Guest Config Overview Card -->
            <section
              class="co-ws-detail-card co-ws-guest-overview-card"
              data-testid="workflow-share-detail-guest-config"
            >
              <div class="co-ws-detail-card-head">
                <div class="co-ws-detail-card-title-group">
                  <PhKey :size="15" weight="duotone" class="co-ws-card-icon" />
                  <span class="co-ws-detail-card-title">
                    {{ t("workflowShare.guestConfigOverviewTitle") }}
                  </span>
                </div>
              </div>

              <div class="co-ws-kv-list">
                <div class="co-ws-kv-row">
                  <span class="co-ws-kv-label">OpenAI API</span>
                  <span class="co-ws-kv-val">
                    <ATag
                      v-if="detail.guest_config.openai_configured"
                      color="success"
                      :bordered="false"
                      class="co-ws-mini-tag"
                    >
                      {{ t("workflowShare.configConfigured") }}
                    </ATag>
                    <span v-else class="co-ws-kv-muted">
                      {{ t("workflowShare.configUnconfigured") }}
                    </span>
                    <code
                      v-if="detail.guest_config.openai_masked_key"
                      class="co-ws-mask-code"
                    >
                      {{ detail.guest_config.openai_masked_key }}
                    </code>
                  </span>
                </div>

                <div class="co-ws-kv-row">
                  <span class="co-ws-kv-label">Seedream API</span>
                  <span class="co-ws-kv-val">
                    <ATag
                      v-if="detail.guest_config.volcengine_configured"
                      color="success"
                      :bordered="false"
                      class="co-ws-mini-tag"
                    >
                      {{ t("workflowShare.configConfigured") }}
                    </ATag>
                    <span v-else class="co-ws-kv-muted">
                      {{ t("workflowShare.configUnconfigured") }}
                    </span>
                    <code
                      v-if="detail.guest_config.volcengine_masked_key"
                      class="co-ws-mask-code"
                    >
                      {{ detail.guest_config.volcengine_masked_key }}
                    </code>
                  </span>
                </div>

                <div class="co-ws-kv-row">
                  <span class="co-ws-kv-label">
                    {{ t("workflowShare.guestModelLibraryLabel") }}
                  </span>
                  <span class="co-ws-kv-val">
                    {{
                      t("workflowShare.guestModelLibraryCount", {
                        count: detail.guest_config.fashion_model_count,
                      })
                    }}
                  </span>
                </div>

                <div class="co-ws-kv-row">
                  <span class="co-ws-kv-label">
                    {{ t("workflowShare.guestSessionsLabel") }}
                  </span>
                  <span class="co-ws-kv-val">
                    {{
                      t("workflowShare.metaSessions", {
                        count: detail.share.active_sessions,
                      })
                    }}
                  </span>
                </div>

                <div class="co-ws-kv-row">
                  <span class="co-ws-kv-label">
                    {{ t("workflowShare.guestGpuPrefLabel") }}
                  </span>
                  <span class="co-ws-kv-val">
                    {{
                      detail.share.preferred_gpu ||
                      t("workflowShare.guestGpuPrefAuto")
                    }}
                  </span>
                </div>

                <div class="co-ws-kv-row">
                  <span class="co-ws-kv-label">
                    {{ t("workflowShare.guestIdlePolicyLabel") }}
                  </span>
                  <span class="co-ws-kv-val">
                    {{
                      detail.share.release_mode === "never"
                        ? t("workflowShare.guestIdleNever")
                        : t("workflowShare.guestIdleMinutes", {
                            minutes: detail.share.idle_minutes || 30,
                          })
                    }}
                  </span>
                </div>
              </div>

              <div class="co-ws-isolation-note">
                <PhShieldCheck
                  :size="14"
                  weight="duotone"
                  class="co-ws-iso-icon"
                />
                <span>{{ t("workflowShare.guestIsolationOverviewNote") }}</span>
              </div>
            </section>
          </div>

          <!-- Section C: Generated Works & History (Album-Grouped) -->
          <section
            class="co-ws-detail-card co-ws-works-card"
            data-testid="workflow-share-detail-works-card"
          >
            <div class="co-ws-works-head">
              <div class="co-ws-detail-card-title-group">
                <PhImages :size="15" weight="duotone" class="co-ws-card-icon" />
                <span class="co-ws-detail-card-title">
                  {{
                    t("workflowShare.worksSectionTitle", {
                      count: detailWorks.length,
                    })
                  }}
                </span>
              </div>

              <div class="co-ws-works-toolbar">
                <ASegmented
                  v-if="detailWorkGroups.length > 0"
                  :value="workFilter"
                  :options="workFilterOptions"
                  size="small"
                  class="co-ws-works-filter"
                  @change="onWorkFilterChange"
                />
                <AButton
                  v-if="availableFilteredWorkIds.length > 0"
                  size="small"
                  :loading="downloadingWorksZip"
                  :disabled="Boolean(downloadingGroupZipId)"
                  data-testid="workflow-share-works-zip-btn"
                  @click="handleDownloadAllWorksZip"
                >
                  <template #icon><PhFileArchive :size="13" /></template>
                  {{ t("outputGallery.downloadAllZip") }}
                </AButton>
              </div>
            </div>

            <div
              v-if="filteredWorkGroups.length === 0"
              class="co-ws-works-empty"
              data-testid="workflow-share-works-empty"
            >
              <AEmpty
                :image="AEmpty.PRESENTED_IMAGE_SIMPLE"
                :description="
                  detailWorks.length === 0
                    ? t('workflowShare.worksEmpty')
                    : t('workflowShare.worksFilterEmpty')
                "
              />
            </div>

            <div
              v-else
              class="co-ws-works-grid"
              data-testid="workflow-share-works-grid"
            >
              <template v-for="group in filteredWorkGroups" :key="group.id">
                <!-- Multi-Item Album / Collection Card -->
                <article
                  v-if="group.isAlbum"
                  class="co-ws-work-card is-album"
                  :class="{ 'is-offline': !isGroupAvailable(group) }"
                  role="button"
                  tabindex="0"
                  :data-testid="`workflow-share-album-${group.id}`"
                  @click="openGroupGallery(group)"
                  @keydown.enter="openGroupGallery(group)"
                >
                  <div class="co-ws-work-thumb co-ws-album-thumb">
                    <div
                      class="co-ws-album-collage"
                      :class="`is-count-${Math.min(4, Math.max(1, group.coverItems.length))}`"
                    >
                      <div
                        v-for="(coverItem, tileIdx) in group.coverItems"
                        :key="coverItem.id"
                        class="co-ws-album-tile"
                      >
                        <template v-if="workById.get(coverItem.id)?.available">
                          <img
                            v-if="
                              normalizeWorkMediaKind(coverItem.kind) ===
                                'image' && workPreviewUrls[coverItem.id]
                            "
                            :src="workPreviewUrls[coverItem.id]"
                            :alt="coverItem.filename"
                            loading="lazy"
                            class="co-ws-work-img"
                            @error="
                              handleWorkMediaError({
                                id: coverItem.id,
                                filename: coverItem.filename,
                                kind: 'image',
                                size: coverItem.size,
                              })
                            "
                          />
                          <div
                            v-else-if="
                              normalizeWorkMediaKind(coverItem.kind) === 'video'
                            "
                            class="co-ws-album-tile-fallback"
                          >
                            <PhVideoCamera :size="20" weight="duotone" />
                          </div>
                          <div
                            v-else-if="
                              normalizeWorkMediaKind(coverItem.kind) === 'audio'
                            "
                            class="co-ws-album-tile-fallback"
                          >
                            <PhWaveform :size="20" weight="duotone" />
                          </div>
                          <div
                            v-else-if="workPreviewLoading[coverItem.id]"
                            class="co-ws-album-tile-fallback"
                          >
                            <ASpin size="small" />
                          </div>
                          <div v-else class="co-ws-album-tile-fallback">
                            <PhImage :size="18" weight="duotone" />
                          </div>
                        </template>
                        <div v-else class="co-ws-album-tile-fallback">
                          <PhCloudCheck
                            v-if="
                              workById.get(coverItem.id)?.availability ===
                              'drive'
                            "
                            :size="18"
                            weight="duotone"
                          />
                          <PhWifiSlash v-else :size="18" weight="duotone" />
                        </div>

                        <div
                          v-if="
                            group.coverItems.length > 1 &&
                            tileIdx === group.coverItems.length - 1 &&
                            group.extraCount > 0
                          "
                          class="co-ws-album-more-overlay"
                        >
                          +{{ group.extraCount }}
                        </div>
                      </div>
                    </div>

                    <ATag
                      :color="groupAvailabilityBadge(group).color"
                      :bordered="false"
                      class="co-ws-work-badge"
                    >
                      {{ groupAvailabilityBadge(group).label }}
                    </ATag>

                    <div class="co-ws-album-count-pill">
                      <PhImages
                        :size="12"
                        weight="duotone"
                        aria-hidden="true"
                      />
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

                    <div class="co-ws-album-hover-pill" aria-hidden="true">
                      <PhMagnifyingGlassPlus :size="12" />
                      <span>{{ t("outputGallery.openAlbum") }}</span>
                    </div>
                  </div>

                  <div class="co-ws-work-meta">
                    <span
                      class="co-ws-work-filename"
                      :title="
                        group.workflowName ||
                        group.title ||
                        t('comfy.defaultWorkflowName')
                      "
                    >
                      {{
                        group.workflowName ||
                        group.title ||
                        t("comfy.defaultWorkflowName")
                      }}
                    </span>
                    <div class="co-ws-work-sub">
                      <span>{{ formatEpochShort(group.createdAt) }}</span>
                      <span v-if="group.totalSize > 0">
                        {{ formatOutputSize(group.totalSize) }}
                      </span>
                    </div>
                    <ATag
                      v-if="group.inspectCount > 0"
                      color="gold"
                      :bordered="false"
                      class="co-ws-inspect-tag"
                    >
                      {{
                        t("outputGallery.inspectIncludedHint", {
                          count: group.inspectCount,
                        })
                      }}
                    </ATag>
                  </div>

                  <div class="co-ws-work-actions" @click.stop>
                    <AButton
                      size="small"
                      type="primary"
                      ghost
                      class="co-ws-work-open-btn"
                      @click="openGroupGallery(group)"
                    >
                      <template #icon><PhImages :size="12" /></template>
                      {{ t("outputGallery.openAlbumShort") }}
                    </AButton>
                    <div class="co-ws-work-action-icons">
                      <AButton
                        v-if="groupAvailableWorkIds(group).length > 0"
                        size="small"
                        :loading="downloadingGroupZipId === group.id"
                        :disabled="
                          downloadingWorksZip ||
                          deletingGroupId === group.id ||
                          Boolean(downloadingGroupZipId)
                        "
                        :title="t('outputGallery.exportAlbumZip')"
                        :aria-label="t('outputGallery.exportAlbumZip')"
                        @click="handleDownloadGroupZip(group)"
                      >
                        <template #icon><PhFileArchive :size="13" /></template>
                      </AButton>
                      <APopconfirm
                        placement="topRight"
                        :open="openConfirmKey === `del-group:${group.id}`"
                        :title="t('outputGallery.deleteAlbum')"
                        :description="
                          t('outputGallery.deleteAlbumConfirm', {
                            count: group.items.length,
                          })
                        "
                        :ok-text="t('common.confirmDelete')"
                        :cancel-text="t('common.cancel')"
                        :ok-button-props="{ danger: true }"
                        :overlay-style="{ zIndex: 1080 }"
                        :disabled="isMutating"
                        @open-change="
                          (val) => setConfirmOpen(`del-group:${group.id}`, val)
                        "
                        @confirm="handleDeleteWorkGroup(group)"
                      >
                        <AButton
                          size="small"
                          danger
                          :loading="deletingGroupId === group.id"
                          :disabled="isMutating"
                          :title="t('outputGallery.deleteAlbum')"
                          :aria-label="t('outputGallery.deleteAlbum')"
                        >
                          <template #icon><PhTrash :size="13" /></template>
                        </AButton>
                      </APopconfirm>
                    </div>
                  </div>
                </article>

                <!-- Standalone Single-Item Card -->
                <article
                  v-else-if="group.items[0]"
                  class="co-ws-work-card"
                  :class="{
                    'is-offline': !workById.get(group.items[0].id)?.available,
                  }"
                  role="button"
                  tabindex="0"
                  :data-testid="`workflow-share-work-${group.items[0].id}`"
                  @click="openGroupGallery(group, group.items[0].id)"
                  @keydown.enter="openGroupGallery(group, group.items[0].id)"
                >
                  <div class="co-ws-work-thumb">
                    <template v-if="workById.get(group.items[0].id)?.available">
                      <template
                        v-if="
                          normalizeWorkMediaKind(group.items[0].kind) ===
                          'image'
                        "
                      >
                        <img
                          v-if="workPreviewUrls[group.items[0].id]"
                          :src="workPreviewUrls[group.items[0].id]"
                          :alt="group.items[0].filename"
                          loading="lazy"
                          class="co-ws-work-img"
                          @error="
                            handleWorkMediaError({
                              id: group.items[0].id,
                              filename: group.items[0].filename,
                              kind: 'image',
                              size: group.items[0].size,
                            })
                          "
                        />
                        <div
                          v-else-if="workPreviewLoading[group.items[0].id]"
                          class="co-ws-work-placeholder"
                        >
                          <ASpin size="small" />
                        </div>
                        <div
                          v-else
                          class="co-ws-work-placeholder"
                          @click.stop="
                            ensureWorkPreviewLoaded(group.items[0].id, true)
                          "
                        >
                          <PhImage :size="22" weight="duotone" />
                          <span>{{ t("workflowShare.workLoadPreview") }}</span>
                        </div>
                      </template>

                      <template
                        v-else-if="
                          normalizeWorkMediaKind(group.items[0].kind) ===
                          'video'
                        "
                      >
                        <video
                          v-if="workPreviewUrls[group.items[0].id]"
                          :src="workPreviewUrls[group.items[0].id]"
                          preload="metadata"
                          muted
                          playsinline
                          class="co-ws-work-img"
                        />
                        <div v-else class="co-ws-work-placeholder">
                          <PhVideoCamera :size="24" weight="duotone" />
                          <span>{{ t("workflowShare.worksFilterVideo") }}</span>
                        </div>
                      </template>

                      <div v-else class="co-ws-work-placeholder">
                        <PhWaveform :size="24" weight="duotone" />
                        <span>{{ t("workflowShare.worksFilterAudio") }}</span>
                      </div>
                    </template>

                    <div v-else class="co-ws-work-placeholder is-offline">
                      <PhCloudCheck
                        v-if="
                          workById.get(group.items[0].id)?.availability ===
                          'drive'
                        "
                        :size="22"
                        weight="duotone"
                      />
                      <PhWifiSlash v-else :size="22" weight="duotone" />
                      <span>{{ groupAvailabilityBadge(group).label }}</span>
                    </div>

                    <ATag
                      :color="groupAvailabilityBadge(group).color"
                      :bordered="false"
                      class="co-ws-work-badge"
                    >
                      {{ groupAvailabilityBadge(group).label }}
                    </ATag>

                    <span class="co-ws-work-zoom-hint" aria-hidden="true">
                      <PhMagnifyingGlassPlus :size="15" />
                    </span>
                  </div>

                  <div class="co-ws-work-meta">
                    <span
                      class="co-ws-work-filename"
                      :title="group.items[0].filename"
                    >
                      {{ group.items[0].filename }}
                    </span>
                    <span class="co-ws-work-wf">
                      {{ group.workflowName || group.title }}
                    </span>
                    <div class="co-ws-work-sub">
                      <span>{{ formatEpochShort(group.createdAt) }}</span>
                      <span v-if="group.totalSize > 0">
                        {{ formatOutputSize(group.totalSize) }}
                      </span>
                    </div>
                  </div>

                  <div class="co-ws-work-actions" @click.stop>
                    <AButton
                      size="small"
                      type="primary"
                      ghost
                      class="co-ws-work-open-btn"
                      @click="openGroupGallery(group, group.items[0].id)"
                    >
                      <template #icon
                        ><PhMagnifyingGlassPlus :size="12"
                      /></template>
                      {{ t("outputGallery.openAlbumShort") }}
                    </AButton>
                    <div class="co-ws-work-action-icons">
                      <AButton
                        v-if="workById.get(group.items[0].id)?.available"
                        size="small"
                        :loading="downloadingWorkId === group.items[0].id"
                        :disabled="Boolean(downloadingWorkId)"
                        :title="t('outputGallery.downloadCurrent')"
                        :aria-label="t('outputGallery.downloadCurrent')"
                        @click="
                          handleDownloadWorkItem({
                            id: group.items[0].id,
                            filename: group.items[0].filename,
                            kind: normalizeWorkMediaKind(group.items[0].kind),
                            size: group.items[0].size,
                          })
                        "
                      >
                        <template #icon
                          ><PhDownloadSimple :size="13"
                        /></template>
                      </AButton>
                      <APopconfirm
                        placement="topRight"
                        :open="openConfirmKey === `del-group:${group.id}`"
                        :title="t('outputGallery.deleteItemConfirm')"
                        :ok-text="t('common.confirmDelete')"
                        :cancel-text="t('common.cancel')"
                        :ok-button-props="{ danger: true }"
                        :overlay-style="{ zIndex: 1080 }"
                        :disabled="isMutating"
                        @open-change="
                          (val) => setConfirmOpen(`del-group:${group.id}`, val)
                        "
                        @confirm="handleDeleteWorkGroup(group)"
                      >
                        <AButton
                          size="small"
                          danger
                          :loading="deletingGroupId === group.id"
                          :disabled="isMutating"
                          :title="t('common.delete')"
                          :aria-label="t('common.delete')"
                        >
                          <template #icon><PhTrash :size="13" /></template>
                        </AButton>
                      </APopconfirm>
                    </div>
                  </div>
                </article>
              </template>
            </div>
          </section>
        </div>
      </div>

      <!-- ================================================================= -->
      <!-- MAIN TABS: CREATE & MANAGE LIST                                   -->
      <!-- ================================================================= -->
      <ATabs
        v-else
        v-model:active-key="activeTab"
        class="co-ws-tabs"
        data-testid="workflow-share-tabs"
      >
        <!-- =============================================================== -->
        <!-- TAB 1: CREATE NEW SHARE                                         -->
        <!-- =============================================================== -->
        <ATabPane key="create" :tab="t('workflowShare.tabCreate')">
          <div
            class="co-ws-tab-panel co-ws-create-scroll"
            data-testid="workflow-share-create-panel"
          >
            <!-- Workflow checklist -->
            <div class="co-ws-section">
              <div class="co-ws-section-head">
                <span class="co-ws-section-title">
                  {{ t("workflowShare.selectWorkflowsLabel") }}
                </span>
                <span class="co-ws-section-hint">
                  {{ t("workflowShare.selectWorkflowsHint") }}
                </span>
              </div>

              <div v-if="studioEntries.length === 0" class="co-ws-empty-wf">
                {{ t("workflowShare.noWorkflowsHint") }}
              </div>

              <div v-else class="co-ws-wf-list">
                <div
                  v-for="entry in studioEntries"
                  :key="entry.key"
                  class="co-ws-wf-item"
                  :class="{
                    'is-selected': isWorkflowSelected(entryShareId(entry)),
                    'is-disabled': isMutating,
                  }"
                  :data-testid="`workflow-share-wf-${entryShareId(entry)}`"
                  @click="
                    toggleWorkflow(
                      entryShareId(entry),
                      !isWorkflowSelected(entryShareId(entry)),
                    )
                  "
                >
                  <span class="co-ws-wf-checkbox-wrap" @click.stop>
                    <ACheckbox
                      :checked="isWorkflowSelected(entryShareId(entry))"
                      :disabled="isMutating"
                      :aria-label="
                        entry.isGroup
                          ? t('comfy.digitalHumanUnifiedName')
                          : tb(entry.primary.name)
                      "
                      @update:checked="
                        (val) =>
                          toggleWorkflow(entryShareId(entry), Boolean(val))
                      "
                    />
                  </span>
                  <span
                    class="co-ws-wf-icon"
                    :class="{
                      'is-pipeline':
                        entry.primary.pipeline?.kind === 'digital_human' ||
                        entry.primary.pipeline?.kind === 'fashion_tryon',
                    }"
                    aria-hidden="true"
                  >
                    <PhVideoCamera
                      v-if="entry.primary.pipeline?.kind === 'digital_human'"
                      :size="16"
                      weight="duotone"
                    />
                    <PhTShirt
                      v-else-if="
                        entry.primary.pipeline?.kind === 'fashion_tryon'
                      "
                      :size="16"
                      weight="duotone"
                    />
                    <PhTreeStructure v-else :size="16" weight="duotone" />
                  </span>
                  <div class="co-ws-wf-copy">
                    <div class="co-ws-wf-head">
                      <span class="co-ws-wf-name">
                        {{
                          entry.isGroup
                            ? t("comfy.digitalHumanUnifiedName")
                            : tb(entry.primary.name)
                        }}
                      </span>
                      <ATag
                        :color="
                          entry.isGroup || entry.primary.source === 'builtin'
                            ? 'blue'
                            : 'default'
                        "
                        :bordered="false"
                        class="co-ws-wf-tag"
                      >
                        {{
                          entry.isGroup || entry.primary.source === "builtin"
                            ? t("comfy.sourceBuiltin")
                            : t("comfy.sourceCustom")
                        }}
                      </ATag>
                    </div>
                    <p v-if="entrySubtitle(entry)" class="co-ws-wf-desc">
                      {{ entrySubtitle(entry) }}
                    </p>
                  </div>
                </div>
              </div>
            </div>

            <!-- Optional Remark & Guest Page Title -->
            <div class="co-ws-fields-grid">
              <div class="co-ws-field">
                <label for="co-ws-label-input" class="co-ws-field-label">
                  {{ t("workflowShare.labelField") }}
                </label>
                <AInput
                  id="co-ws-label-input"
                  v-model:value="labelDraft"
                  :maxlength="80"
                  allow-clear
                  :disabled="creating"
                  :placeholder="t('workflowShare.labelPlaceholder')"
                  data-testid="workflow-share-label-input"
                />
              </div>

              <div class="co-ws-field">
                <label for="co-ws-title-input" class="co-ws-field-label">
                  {{ t("workflowShare.titleField") }}
                </label>
                <AInput
                  id="co-ws-title-input"
                  v-model:value="titleDraft"
                  :maxlength="80"
                  allow-clear
                  :disabled="creating"
                  :placeholder="t('workflowShare.titlePlaceholder')"
                  data-testid="workflow-share-title-input"
                />
              </div>
            </div>

            <!-- TTL Validity Mode -->
            <div class="co-ws-field">
              <span class="co-ws-field-label">
                {{ t("workflowShare.ttlLabel") }}
              </span>
              <div class="co-ws-ttl-wrap">
                <ASegmented
                  :value="ttlMode"
                  :options="ttlOptions"
                  :disabled="creating"
                  block
                  class="co-ws-ttl-segmented"
                  data-testid="workflow-share-ttl-segmented"
                  @change="onTtlChange"
                />
              </div>
              <p class="co-ws-hint">
                {{ t("workflowShare.ttlHint") }}
              </p>
            </div>

            <!-- Compute Quota & Guest Permissions Card -->
            <div
              class="co-ws-policy-card"
              data-testid="workflow-share-create-policy-card"
            >
              <div class="co-ws-policy-card-head">
                <PhSparkle
                  :size="14"
                  weight="duotone"
                  class="co-ws-card-icon"
                />
                <span class="co-ws-section-title">
                  {{ t("workflowShare.createPolicyTitle") }}
                </span>
              </div>

              <div class="co-ws-toggle-list">
                <div class="co-ws-toggle-row">
                  <div class="co-ws-toggle-copy">
                    <span class="co-ws-toggle-title">
                      {{ t("workflowShare.policyAllowGpuUse") }}
                    </span>
                    <span class="co-ws-toggle-hint">
                      {{ t("workflowShare.policyAllowGpuUseHint") }}
                    </span>
                  </div>
                  <ASwitch
                    :checked="createAllowGpuUse"
                    :disabled="creating"
                    size="small"
                    data-testid="workflow-share-create-allow-gpu-use"
                    @update:checked="
                      (val) => handleCreateAllowGpuUseChange(Boolean(val))
                    "
                  />
                </div>

                <div
                  v-if="createAllowGpuUse"
                  class="co-ws-toggle-row is-nested"
                >
                  <div class="co-ws-toggle-copy">
                    <span class="co-ws-toggle-title">
                      {{ t("workflowShare.policyAllowGpuStart") }}
                    </span>
                    <span class="co-ws-toggle-hint">
                      {{ t("workflowShare.policyAllowGpuStartHint") }}
                    </span>
                  </div>
                  <ASwitch
                    v-model:checked="createAllowGpuStart"
                    :disabled="creating"
                    size="small"
                    data-testid="workflow-share-create-allow-gpu-start"
                  />
                </div>
              </div>

              <!-- CU Limit & Allowed GPUs when GPU use is enabled -->
              <template v-if="createAllowGpuUse">
                <div class="co-ws-policy-block">
                  <div class="co-ws-policy-row-head">
                    <span class="co-ws-field-label">
                      {{ t("workflowShare.policyCuLimit") }}
                    </span>
                    <span class="co-ws-field-sub">
                      {{ t("workflowShare.policyCuLimitZeroHint") }}
                    </span>
                  </div>
                  <div class="co-ws-cu-editor-row">
                    <AInputNumber
                      v-model:value="createCuLimit"
                      :min="0"
                      :max="100000"
                      :step="10"
                      :precision="2"
                      size="small"
                      :disabled="creating"
                      class="co-ws-cu-input"
                      data-testid="workflow-share-create-cu-limit"
                    />
                    <div class="co-ws-preset-chips">
                      <button
                        v-for="preset in CU_LIMIT_PRESETS"
                        :key="preset"
                        type="button"
                        class="co-ws-preset-chip"
                        :class="{
                          'is-active':
                            Math.abs((Number(createCuLimit) || 0) - preset) <
                            1e-6,
                        }"
                        :disabled="creating"
                        @click="createCuLimit = preset"
                      >
                        {{
                          preset === 0
                            ? t("workflowShare.cuUnlimited")
                            : `${preset} CU`
                        }}
                      </button>
                    </div>
                  </div>
                </div>

                <div v-if="createAllowGpuStart" class="co-ws-policy-block">
                  <div class="co-ws-policy-row-head">
                    <span class="co-ws-field-label">
                      {{ t("workflowShare.policyAllowedGpus") }}
                    </span>
                    <span class="co-ws-field-sub">
                      {{
                        createAllowedGpus.length === 0
                          ? t("workflowShare.policyAllowedGpusAll")
                          : t("workflowShare.policyAllowedGpusSelected", {
                              count: createAllowedGpus.length,
                            })
                      }}
                    </span>
                  </div>
                  <div class="co-ws-gpu-chips">
                    <button
                      type="button"
                      class="co-ws-gpu-chip"
                      :class="{ 'is-active': createAllowedGpus.length === 0 }"
                      :disabled="creating"
                      @click="createAllowedGpus = []"
                    >
                      {{ t("workflowShare.gpuTierAll") }}
                    </button>
                    <button
                      v-for="opt in gpuTierOptions"
                      :key="opt.tier"
                      type="button"
                      class="co-ws-gpu-chip"
                      :class="{
                        'is-active': createAllowedGpus.includes(opt.tier),
                      }"
                      :title="opt.spec"
                      :disabled="creating"
                      @click="toggleAllowedGpu('create', opt.tier)"
                    >
                      {{ opt.label }}
                    </button>
                  </div>
                </div>
              </template>

              <!-- Collapsible More Entitlements -->
              <div class="co-ws-collapse-block">
                <button
                  type="button"
                  class="co-ws-collapse-trigger"
                  data-testid="workflow-share-more-entitlements-toggle"
                  @click="
                    createMoreEntitlementsOpen = !createMoreEntitlementsOpen
                  "
                >
                  <span>{{ t("workflowShare.moreEntitlementsToggle") }}</span>
                  <PhCaretUp v-if="createMoreEntitlementsOpen" :size="13" />
                  <PhCaretDown v-else :size="13" />
                </button>
                <div
                  v-if="createMoreEntitlementsOpen"
                  class="co-ws-collapse-content"
                >
                  <div class="co-ws-entitlements-grid">
                    <label class="co-ws-entitlement-item">
                      <span>{{
                        t("workflowShare.policyAllowExternalApi")
                      }}</span>
                      <ASwitch
                        v-model:checked="createAllowExternalApi"
                        size="small"
                        :disabled="creating"
                      />
                    </label>
                    <label class="co-ws-entitlement-item">
                      <span>{{ t("workflowShare.policyAllowDownload") }}</span>
                      <ASwitch
                        v-model:checked="createAllowDownloadOutput"
                        size="small"
                        :disabled="creating"
                      />
                    </label>
                    <label class="co-ws-entitlement-item">
                      <span>{{ t("workflowShare.policyAllowDelete") }}</span>
                      <ASwitch
                        v-model:checked="createAllowDeleteOutput"
                        size="small"
                        :disabled="creating"
                      />
                    </label>
                    <label class="co-ws-entitlement-item">
                      <span>{{
                        t("workflowShare.policyAllowDriveExport")
                      }}</span>
                      <ASwitch
                        v-model:checked="createAllowDriveExport"
                        size="small"
                        :disabled="creating"
                      />
                    </label>
                  </div>
                </div>
              </div>
            </div>

            <p
              v-if="validationError"
              class="co-ws-field-error"
              role="alert"
              data-testid="workflow-share-validation-error"
            >
              {{ validationError }}
            </p>

            <!-- Create CTA -->
            <AButton
              type="primary"
              size="large"
              block
              :loading="creating"
              :disabled="!canCreate"
              class="co-ws-create-btn"
              data-testid="workflow-share-create-btn"
              @click="handleCreate"
            >
              <template #icon><PhLinkSimple :size="16" /></template>
              {{ t("workflowShare.createAndCopyBtn") }}
            </AButton>

            <!-- Highlight card for freshly created link -->
            <div
              v-if="visibleCreatedShare"
              class="co-ws-created-card"
              data-testid="workflow-share-created-card"
            >
              <div class="co-ws-created-head">
                <PhCheckCircle
                  :size="16"
                  weight="fill"
                  class="co-ws-created-icon"
                  aria-hidden="true"
                />
                <span class="co-ws-created-title">
                  {{
                    lastCreatedCopied
                      ? t("workflowShare.createdLinkTitle")
                      : t("workflowShare.createdLinkTitleOnly")
                  }}
                </span>
              </div>
              <div class="co-ws-created-url-row">
                <code class="co-ws-created-url">
                  <ColabOnePrivacyText
                    :text="visibleCreatedShareUrl"
                    kind="url"
                  />
                </code>
                <AButton
                  size="small"
                  type="primary"
                  ghost
                  class="co-ws-created-copy-btn"
                  data-testid="workflow-share-copy-created-btn"
                  @click="handleCopyLink(visibleCreatedShareUrl, 'created')"
                >
                  <template #icon>
                    <PhCheck v-if="copiedKey === 'created'" :size="13" />
                    <PhCopy v-else :size="13" />
                  </template>
                  {{ t("workflowShare.copyLinkBtn") }}
                </AButton>
              </div>
            </div>
          </div>
        </ATabPane>

        <!-- =============================================================== -->
        <!-- TAB 2: MANAGE EXISTING SHARES                                   -->
        <!-- =============================================================== -->
        <ATabPane key="manage">
          <template #tab>
            <span class="co-ws-manage-tab-label">
              <span>{{ t("workflowShare.tabManage") }}</span>
              <span
                v-if="activeShareCount > 0"
                class="co-ws-tab-badge"
                data-testid="workflow-share-active-badge"
              >
                {{ activeShareCount }}
              </span>
            </span>
          </template>

          <div
            class="co-ws-tab-panel"
            data-testid="workflow-share-manage-panel"
          >
            <div
              v-if="loading && sharesList.length === 0"
              class="co-ws-loading"
              role="status"
              aria-busy="true"
            >
              <ASpin size="small" />
              <span>{{ t("common.loading") }}</span>
            </div>

            <div
              v-else-if="sharesList.length === 0"
              class="co-ws-empty-state"
              data-testid="workflow-share-empty-state"
            >
              <AEmpty :image="AEmpty.PRESENTED_IMAGE_SIMPLE">
                <template #description>
                  <div class="co-ws-empty-copy">
                    <strong class="co-ws-empty-title">
                      {{ t("workflowShare.emptyShares") }}
                    </strong>
                    <span class="co-ws-empty-desc">
                      {{ t("workflowShare.emptySharesDesc") }}
                    </span>
                  </div>
                </template>
                <AButton
                  type="primary"
                  size="small"
                  @click="activeTab = 'create'"
                >
                  {{ t("workflowShare.tabCreate") }}
                </AButton>
              </AEmpty>
            </div>

            <div v-else class="co-ws-share-list">
              <div
                v-for="share in sharesList"
                :key="share.id"
                class="co-ws-share-card is-clickable"
                :class="{
                  'is-inactive':
                    share.status !== 'active' && share.status !== 'paused',
                }"
                role="button"
                tabindex="0"
                :data-testid="`workflow-share-card-${share.id}`"
                @click="openShareDetail(share.id)"
                @keydown.enter.self="openShareDetail(share.id)"
              >
                <div class="co-ws-share-head">
                  <div class="co-ws-share-title-block">
                    <div class="co-ws-share-title-line">
                      <strong class="co-ws-share-remark">
                        {{ share.label || t("workflowShare.defaultRemark") }}
                      </strong>
                      <ATag
                        :color="statusTagColor(share.status)"
                        :bordered="false"
                        class="co-ws-status-tag"
                      >
                        {{ statusLabel(share.status) }}
                      </ATag>
                      <ATag
                        v-if="share.cu_exhausted"
                        color="error"
                        :bordered="false"
                        class="co-ws-status-tag"
                      >
                        {{ t("workflowShare.cuExhaustedBadge") }}
                      </ATag>
                      <ATag
                        v-if="share.owns_active_gpu"
                        color="processing"
                        :bordered="false"
                        class="co-ws-status-tag"
                      >
                        {{ t("workflowShare.ownsGpuBadge") }}
                      </ATag>
                      <ATag
                        v-if="share.active_task_count > 0"
                        color="blue"
                        :bordered="false"
                        class="co-ws-status-tag"
                      >
                        {{
                          t("workflowShare.runningTasksBadge", {
                            count: share.active_task_count,
                          })
                        }}
                      </ATag>
                    </div>
                    <span v-if="share.title" class="co-ws-share-subtitle">
                      {{ share.title }}
                    </span>
                  </div>
                </div>

                <!-- GPU Policy & CU Quota Mini Strip -->
                <div class="co-ws-card-quota-row">
                  <span
                    class="co-ws-gpu-pill"
                    :class="{ 'is-off': !share.allow_gpu_use }"
                  >
                    <PhCpu :size="12" aria-hidden="true" />
                    <span>{{ gpuPermissionBadgeText(share) }}</span>
                  </span>

                  <div class="co-ws-card-cu-wrap">
                    <span
                      class="co-ws-card-cu-text"
                      :class="cuStatusClass(share)"
                    >
                      <template v-if="share.cu_limit > 0">
                        {{ formatCU(share.cu_used) }} /
                        {{ formatCU(share.cu_limit) }} CU
                      </template>
                      <template v-else>
                        {{
                          t("workflowShare.cuUsedUnlimited", {
                            used: formatCU(share.cu_used),
                          })
                        }}
                      </template>
                    </span>
                    <div
                      v-if="share.cu_limit > 0"
                      class="co-ws-cu-track is-mini"
                      aria-hidden="true"
                    >
                      <div
                        class="co-ws-cu-fill"
                        :class="cuStatusClass(share)"
                        :style="{ width: `${cuPercent(share)}%` }"
                      />
                    </div>
                  </div>
                </div>

                <!-- Shared workflow chips -->
                <div
                  v-if="
                    resolveShareWorkflowNames(share.workflow_ids).length > 0
                  "
                  class="co-ws-chip-row"
                >
                  <span
                    v-for="wfName in resolveShareWorkflowNames(
                      share.workflow_ids,
                    )"
                    :key="wfName"
                    class="co-ws-wf-chip"
                    :title="wfName"
                  >
                    {{ wfName }}
                  </span>
                </div>

                <!-- Meta strip -->
                <div class="co-ws-meta-strip">
                  <span class="co-ws-meta-item">
                    <PhClock :size="13" aria-hidden="true" />
                    <span>{{ formatShareExpiry(share) }}</span>
                  </span>
                  <span class="co-ws-meta-dot" aria-hidden="true">·</span>
                  <span class="co-ws-meta-item">
                    <PhUsers :size="13" aria-hidden="true" />
                    <span>
                      {{
                        t("workflowShare.metaSessions", {
                          count: share.active_sessions,
                        })
                      }}
                    </span>
                  </span>
                  <span class="co-ws-meta-dot" aria-hidden="true">·</span>
                  <span class="co-ws-meta-item">
                    <PhImage :size="13" aria-hidden="true" />
                    <span>
                      {{
                        t("workflowShare.metaOutputs", {
                          count: share.output_count,
                        })
                      }}
                    </span>
                  </span>
                </div>

                <!-- Card actions (stop propagation so action clicks don't enter detail view) -->
                <div class="co-ws-share-actions" @click.stop>
                  <AButton
                    size="small"
                    type="primary"
                    ghost
                    :data-testid="`workflow-share-detail-${share.id}`"
                    @click="openShareDetail(share.id)"
                  >
                    <template #icon><PhImages :size="13" /></template>
                    {{ t("workflowShare.detailAndWorksBtn") }}
                  </AButton>

                  <AButton
                    v-if="share.can_copy_link && shareCopyUrl(share)"
                    size="small"
                    :data-testid="`workflow-share-copy-${share.id}`"
                    @click="handleCopyLink(shareCopyUrl(share), share.id)"
                  >
                    <template #icon>
                      <PhCheck v-if="copiedKey === share.id" :size="13" />
                      <PhCopy v-else :size="13" />
                    </template>
                    {{ t("workflowShare.copyLinkBtn") }}
                  </AButton>

                  <AButton
                    v-if="colabOneCanManageWorkflowShare(share)"
                    size="small"
                    :loading="quickActionShareId === share.id"
                    :disabled="isMutating"
                    :data-testid="`workflow-share-pause-${share.id}`"
                    @click="handleQuickTogglePause(share)"
                  >
                    <template #icon>
                      <PhPlay v-if="share.paused" :size="13" />
                      <PhPause v-else :size="13" />
                    </template>
                    {{
                      share.paused
                        ? t("workflowShare.resumeBtnShort")
                        : t("workflowShare.pauseBtnShort")
                    }}
                  </AButton>

                  <APopconfirm
                    v-if="share.status !== 'revoked'"
                    placement="topRight"
                    :open="openConfirmKey === `revoke:${share.id}`"
                    :title="
                      t('workflowShare.revokeConfirmTitle', {
                        name: share.label || t('workflowShare.defaultRemark'),
                      })
                    "
                    :description="t('workflowShare.revokeConfirmDesc')"
                    :ok-text="t('workflowShare.revokeBtn')"
                    :cancel-text="t('common.cancel')"
                    :ok-button-props="{ danger: true }"
                    :overlay-style="{ zIndex: 1080 }"
                    :disabled="
                      isMutating ||
                      revokingId === share.id ||
                      deletingId === share.id
                    "
                    @open-change="
                      (val) => setConfirmOpen(`revoke:${share.id}`, val)
                    "
                    @confirm="emit('revoke', share.id)"
                  >
                    <AButton
                      size="small"
                      danger
                      :loading="revokingId === share.id"
                      :disabled="isMutating || deletingId === share.id"
                      :data-testid="`workflow-share-revoke-${share.id}`"
                    >
                      <template #icon><PhProhibit :size="13" /></template>
                      {{ t("workflowShare.revokeBtn") }}
                    </AButton>
                  </APopconfirm>

                  <APopconfirm
                    v-if="canDeleteShare(share) && share.active_sessions > 0"
                    placement="topRight"
                    :open="openConfirmKey === `delete:${share.id}`"
                    :title="
                      t('workflowShare.deleteConfirmActiveTitle', {
                        name: share.label || t('workflowShare.defaultRemark'),
                      })
                    "
                    :description="
                      t('workflowShare.deleteConfirmActiveDesc', {
                        count: share.active_sessions,
                      })
                    "
                    :ok-text="t('workflowShare.deleteRecordBtn')"
                    :cancel-text="t('common.cancel')"
                    :ok-button-props="{ danger: true }"
                    :overlay-style="{ zIndex: 1080 }"
                    :disabled="
                      isMutating ||
                      revokingId === share.id ||
                      deletingId === share.id
                    "
                    @open-change="
                      (val) => setConfirmOpen(`delete:${share.id}`, val)
                    "
                    @confirm="emit('delete', share.id)"
                  >
                    <AButton
                      size="small"
                      :loading="deletingId === share.id"
                      :disabled="isMutating || revokingId === share.id"
                      :data-testid="`workflow-share-delete-${share.id}`"
                    >
                      <template #icon><PhTrash :size="13" /></template>
                      {{ t("workflowShare.deleteRecordBtn") }}
                    </AButton>
                  </APopconfirm>

                  <AButton
                    v-else-if="canDeleteShare(share)"
                    size="small"
                    :loading="deletingId === share.id"
                    :disabled="isMutating || revokingId === share.id"
                    :data-testid="`workflow-share-delete-${share.id}`"
                    @click="emit('delete', share.id)"
                  >
                    <template #icon><PhTrash :size="13" /></template>
                    {{ t("workflowShare.deleteRecordBtn") }}
                  </AButton>
                </div>
              </div>
            </div>
          </div>
        </ATabPane>
      </ATabs>
    </div>

    <!-- Nested Confirm Modal: Mid-flight Disable GPU Permission -->
    <AModal
      :open="disableGpuConfirmOpen"
      :title="t('workflowShare.disableGpuConfirmTitle')"
      :width="460"
      :centered="true"
      :z-index="1070"
      :closable="!disableGpuConfirmBusy"
      :mask-closable="!disableGpuConfirmBusy"
      :footer="null"
      @cancel="disableGpuConfirmOpen = false"
    >
      <div class="co-ws-confirm-body">
        <p class="co-ws-confirm-desc">
          {{ t("workflowShare.disableGpuConfirmDesc") }}
        </p>
        <label class="co-ws-confirm-check-row">
          <ACheckbox
            v-model:checked="disableGpuStopActive"
            :disabled="disableGpuConfirmBusy"
          >
            {{ t("workflowShare.disableGpuStopActiveCheckbox") }}
          </ACheckbox>
        </label>
        <div class="co-modal-footer">
          <AButton
            :disabled="disableGpuConfirmBusy"
            @click="disableGpuConfirmOpen = false"
          >
            {{ t("common.cancel") }}
          </AButton>
          <AButton
            type="primary"
            danger
            :loading="disableGpuConfirmBusy"
            data-testid="workflow-share-disable-gpu-confirm-btn"
            @click="confirmDisableGpuPermission"
          >
            {{ t("workflowShare.disableGpuConfirmOkBtn") }}
          </AButton>
        </div>
      </div>
    </AModal>

    <!-- Fullscreen Lightbox for Share Works (Scoped per Album or Standalone Item) -->
    <ColabOneOutputGalleryModal
      :open="galleryOpen && Boolean(activeGalleryGroup)"
      :title="galleryTitle"
      :items="galleryItems"
      :initial-item-id="galleryInitialItemId"
      :resolve-media-src="(item) => workPreviewUrls[item.id] || ''"
      :is-item-loading="(item) => Boolean(workPreviewLoading[item.id])"
      :is-item-available="(item) => Boolean(item.available)"
      :get-item-error="(item) => workPreviewErrors[item.id] || ''"
      :allow-download="true"
      :allow-zip-download="galleryAvailableIds.length > 0"
      :allow-delete="!isMutating || Boolean(deletingWorkId)"
      :can-delete-item="() => true"
      :downloading-item-id="downloadingWorkId"
      :downloading-zip="Boolean(downloadingGroupZipId) || downloadingWorksZip"
      :deleting-item-id="deletingWorkId"
      @close="closeWorkGallery"
      @active-change="(id) => (galleryAnchorItemId = id)"
      @request-load="(item) => ensureWorkPreviewLoaded(item.id)"
      @retry-load="(item) => ensureWorkPreviewLoaded(item.id, true)"
      @media-error="handleWorkMediaError"
      @download-item="handleDownloadWorkItem"
      @download-zip="handleDownloadActiveGalleryZip"
      @delete-item="handleDeleteWorkItem"
    />
  </AModal>
</template>

<style scoped>
.co-ws-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
}

.co-ws-title-icon {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: var(--co-selected);
  color: var(--co-accent);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

:root[data-theme="dark"] .co-ws-title-icon {
  color: var(--co-accent-strong);
}

.co-ws-title-text {
  font-size: 15px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ws-title-tag {
  margin-inline-end: 0;
  font-size: 11.5px;
  line-height: 19px;
}

.co-ws-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 2px;
}

.co-ws-offline-alert {
  border-radius: 10px;
}

.co-ws-offline-desc {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-ws-offline-copy {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--co-secondary-text);
}

.co-ws-offline-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
}

.co-ws-inline-link-btn {
  padding-inline: 4px;
}

.co-ws-origin-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  font-size: 12px;
  line-height: 1.5;
  color: var(--co-secondary-text);
}

.co-ws-origin-banner.is-public {
  border-color: rgba(59, 130, 246, 0.24);
  background: var(--co-selected);
}

.co-ws-origin-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

:root[data-theme="dark"] .co-ws-origin-icon {
  color: var(--co-accent-strong);
}

.co-ws-origin-text {
  flex: 1;
  min-width: 180px;
}

.co-ws-origin-settings-btn {
  padding: 0 4px;
  height: auto;
  font-size: 12px;
  flex-shrink: 0;
}

.co-ws-inline-code {
  font-family: var(--co-font-mono);
  font-size: 11.5px;
  padding: 1px 6px;
  border-radius: 5px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-text);
  word-break: break-all;
}

.co-ws-tabs :deep(.ant-tabs-nav) {
  margin-bottom: 12px;
}

.co-ws-manage-tab-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.co-ws-tab-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 999px;
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.co-ws-tab-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-ws-create-scroll {
  max-height: 68vh;
  overflow-y: auto;
  padding-right: 2px;
}

.co-ws-section {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-ws-section-head {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-ws-section-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ws-section-hint {
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-ws-empty-wf {
  padding: 14px 12px;
  border-radius: 10px;
  border: 1px dashed var(--co-border);
  background: var(--co-subtle);
  font-size: 12.5px;
  color: var(--co-muted);
  text-align: center;
}

.co-ws-wf-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 190px;
  overflow-y: auto;
  padding-right: 2px;
}

.co-ws-wf-item {
  flex-shrink: 0;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 9px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.co-ws-wf-item:hover:not(.is-disabled) {
  border-color: var(--co-border);
}

.co-ws-wf-item.is-selected {
  border-color: rgba(59, 130, 246, 0.36);
  background: var(--co-selected);
}

.co-ws-wf-item.is-selected .co-ws-wf-tag {
  background: var(--co-surface);
  border-color: var(--co-border);
}

.co-ws-wf-item.is-selected .co-ws-wf-tag.ant-tag-blue {
  border-color: rgba(59, 130, 246, 0.28);
}

:root[data-theme="dark"] .co-ws-wf-item.is-selected .co-ws-wf-tag.ant-tag-blue {
  background: rgba(59, 130, 246, 0.24);
  border-color: rgba(96, 165, 250, 0.42);
}

.co-ws-wf-item.is-disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.co-ws-wf-icon {
  width: 26px;
  height: 26px;
  border-radius: 7px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
  margin-top: 1px;
  background: var(--co-surface);
  color: var(--co-secondary-text);
  border: 1px solid var(--co-border-secondary);
}

.co-ws-wf-icon.is-pipeline {
  color: var(--co-accent);
}

:root[data-theme="dark"] .co-ws-wf-icon.is-pipeline {
  color: var(--co-accent-strong);
}

.co-ws-wf-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-ws-wf-head {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-ws-wf-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
  line-height: 1.35;
}

.co-ws-wf-tag {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 17px;
  white-space: nowrap;
  flex-shrink: 0;
  border-radius: var(--co-radius-pill);
}

.co-ws-wf-desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-muted);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.co-ws-fields-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

.co-ws-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.co-ws-field-label {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--co-text);
}

.co-ws-field-sub {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-ws-ttl-wrap {
  width: 100%;
}

.co-ws-ttl-segmented {
  width: 100%;
}

.co-ws-ttl-segmented.ant-segmented :deep(.ant-segmented-item) {
  flex: 1 1 auto;
}

.co-ws-ttl-segmented.ant-segmented :deep(.ant-segmented-item-label) {
  padding-inline: 10px;
}

.co-ws-hint {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--co-muted);
}

.co-ws-field-error {
  margin: 0;
  font-size: 12px;
  color: var(--co-danger-text);
}

/* Compute & Policy Card (Create Tab + Shared Governance Controls) */
.co-ws-policy-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 13px;
  border-radius: 12px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
}

.co-ws-policy-card-head {
  display: flex;
  align-items: center;
  gap: 6px;
}

.co-ws-card-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

:root[data-theme="dark"] .co-ws-card-icon {
  color: var(--co-accent-strong);
}

.co-ws-toggle-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-ws-toggle-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.co-ws-toggle-row.is-nested {
  padding-left: 12px;
  border-left: 2px solid var(--co-border-secondary);
}

.co-ws-toggle-row.is-dimmed,
.co-ws-policy-block.is-dimmed {
  opacity: 0.55;
}

.co-ws-toggle-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1;
}

.co-ws-toggle-title {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--co-text);
  line-height: 1.35;
}

.co-ws-toggle-hint {
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-ws-policy-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-ws-policy-row-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ws-cu-editor-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ws-cu-input {
  width: 108px;
  flex-shrink: 0;
}

.co-ws-preset-chips,
.co-ws-gpu-chips {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
}

.co-ws-preset-chip,
.co-ws-gpu-chip {
  appearance: none;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 11.5px;
  line-height: 1;
  padding: 5px 9px;
  border-radius: 7px;
  cursor: pointer;
  white-space: nowrap;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease,
    color 0.14s ease;
}

.co-ws-preset-chip:hover:not(:disabled),
.co-ws-gpu-chip:hover:not(:disabled) {
  border-color: var(--co-border);
  color: var(--co-text);
}

.co-ws-preset-chip.is-active,
.co-ws-gpu-chip.is-active {
  border-color: rgba(59, 130, 246, 0.45);
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-weight: 600;
}

.co-ws-preset-chip:disabled,
.co-ws-gpu-chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.co-ws-inline-warn {
  margin: 0;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  line-height: 1.4;
  color: var(--co-warning-text, #d97706);
}

.co-ws-collapse-block {
  border-top: 1px solid var(--co-border-secondary);
  padding-top: 8px;
}

.co-ws-collapse-trigger {
  appearance: none;
  border: none;
  background: transparent;
  padding: 0;
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  font-weight: 500;
  color: var(--co-secondary-text);
  cursor: pointer;
}

.co-ws-collapse-trigger:hover {
  color: var(--co-text);
}

.co-ws-collapse-content {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-ws-entitlements-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 12px;
}

.co-ws-entitlement-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 9px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  font-size: 12px;
  color: var(--co-text);
}

.co-ws-mini-wf-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
  max-height: 132px;
  overflow-y: auto;
  padding: 6px 8px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
}

.co-ws-mini-wf-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--co-text);
  cursor: pointer;
}

.co-ws-mini-wf-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-ws-create-btn {
  font-weight: 500;
}

.co-ws-created-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 11px 13px;
  border-radius: 10px;
  border: 1px solid var(--co-success-border);
  background: var(--co-success-bg);
}

.co-ws-created-head {
  display: flex;
  align-items: center;
  gap: 6px;
}

.co-ws-created-icon {
  color: var(--co-success);
  flex-shrink: 0;
}

.co-ws-created-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-success-text);
}

.co-ws-created-url-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 9px;
  border-radius: 8px;
  background: var(--co-surface);
  border: 1px solid var(--co-success-border);
}

.co-ws-created-url {
  flex: 1;
  min-width: 0;
  font-family: var(--co-font-mono);
  font-size: 12px;
  color: var(--co-text);
  word-break: break-all;
}

.co-ws-created-copy-btn {
  flex-shrink: 0;
}

.co-ws-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 28px 0;
  color: var(--co-muted);
  font-size: 13px;
}

.co-ws-empty-state {
  padding: 16px 0 8px;
}

.co-ws-empty-copy {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}

.co-ws-empty-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ws-empty-desc {
  font-size: 12px;
  color: var(--co-muted);
}

/* Manage Tab List Cards */
.co-ws-share-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 460px;
  overflow-y: auto;
  padding-right: 2px;
}

.co-ws-share-card {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.co-ws-share-card.is-clickable {
  cursor: pointer;
}

.co-ws-share-card:hover {
  border-color: var(--co-border);
}

.co-ws-share-card.is-inactive {
  opacity: 0.78;
}

.co-ws-share-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}

.co-ws-share-title-block {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1;
}

.co-ws-share-title-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-ws-share-remark {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--co-text);
  word-break: break-word;
}

.co-ws-status-tag,
.co-ws-mini-tag {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 18px;
  white-space: nowrap;
}

.co-ws-share-subtitle {
  font-size: 12px;
  color: var(--co-secondary-text);
  word-break: break-word;
}

.co-ws-card-quota-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.co-ws-gpu-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  font-size: 11.5px;
  color: var(--co-secondary-text);
  white-space: nowrap;
}

.co-ws-gpu-pill.is-off {
  color: var(--co-muted);
}

.co-ws-card-cu-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.co-ws-card-cu-text {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--co-secondary-text);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.co-ws-card-cu-text.is-warn,
.co-ws-cu-value.is-warn {
  color: var(--co-warning-text, #d97706);
}

.co-ws-card-cu-text.is-danger,
.co-ws-cu-value.is-danger {
  color: var(--co-danger-text, #dc2626);
}

.co-ws-cu-track {
  width: 100%;
  height: 6px;
  border-radius: 999px;
  background: var(--co-border-secondary);
  overflow: hidden;
}

.co-ws-cu-track.is-mini {
  width: 76px;
  height: 5px;
  flex-shrink: 0;
}

.co-ws-cu-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--co-accent);
  transition: width 0.25s ease;
}

.co-ws-cu-fill.is-warn {
  background: #f59e0b;
}

.co-ws-cu-fill.is-danger {
  background: #ef4444;
}

.co-ws-chip-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  min-width: 0;
}

.co-ws-wf-chip {
  display: inline-block;
  max-width: 100%;
  box-sizing: border-box;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  font-size: 11.5px;
  color: var(--co-secondary-text);
  line-height: 1.4;
}

.co-ws-meta-strip {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 6px;
  font-size: 12px;
  color: var(--co-muted);
  font-variant-numeric: tabular-nums;
}

.co-ws-meta-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-ws-meta-dot {
  color: var(--co-muted);
  opacity: 0.65;
}

.co-ws-share-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 6px;
  border-top: 1px solid var(--co-border-secondary);
}

/* ========================================================================= */
/* DETAIL VIEW STYLES                                                        */
/* ========================================================================= */
.co-ws-detail-view {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-ws-detail-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--co-border-secondary);
}

.co-ws-detail-bar-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1;
}

.co-ws-back-btn {
  flex-shrink: 0;
}

.co-ws-detail-heading {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-ws-detail-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--co-text);
  word-break: break-word;
}

.co-ws-detail-bar-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  flex-shrink: 0;
}

.co-ws-detail-scroll {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: 70vh;
  overflow-y: auto;
  padding-right: 3px;
}

.co-ws-detail-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
}

.co-ws-detail-card.is-live {
  border-color: rgba(59, 130, 246, 0.3);
  background: var(--co-selected);
}

.co-ws-detail-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ws-detail-card-title-group {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-ws-detail-card-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ws-live-urgent-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-ws-task-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-ws-task-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 9px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
}

.co-ws-task-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1;
}

.co-ws-task-head {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-ws-task-name {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ws-task-elapsed {
  font-size: 11px;
  color: var(--co-muted);
  font-variant-numeric: tabular-nums;
}

.co-ws-task-msg {
  font-size: 11.5px;
  color: var(--co-secondary-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-ws-detail-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(240px, 1fr);
  gap: 12px;
  align-items: start;
}

.co-ws-cu-panel {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 9px 11px;
  border-radius: 9px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
}

.co-ws-cu-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ws-cu-numbers {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ws-cu-label {
  font-size: 12px;
  color: var(--co-muted);
}

.co-ws-cu-value {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--co-text);
  font-variant-numeric: tabular-nums;
}

.co-ws-policy-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 8px;
  border-top: 1px solid var(--co-border-secondary);
}

.co-ws-policy-dirty-hint {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-ws-policy-footer-btns {
  display: flex;
  align-items: center;
  gap: 6px;
}

.co-ws-kv-list {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.co-ws-kv-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 9px;
  border-radius: 8px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  font-size: 12px;
}

.co-ws-kv-label {
  color: var(--co-muted);
  white-space: nowrap;
}

.co-ws-kv-val {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--co-text);
  font-weight: 500;
  min-width: 0;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.co-ws-kv-muted {
  color: var(--co-muted);
  font-weight: 400;
}

.co-ws-mask-code {
  font-family: var(--co-font-mono);
  font-size: 11px;
  color: var(--co-secondary-text);
}

.co-ws-isolation-note {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--co-surface);
  border: 1px dashed var(--co-border);
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-ws-iso-icon {
  color: var(--co-accent);
  flex-shrink: 0;
  margin-top: 1px;
}

/* Works Grid Section */
.co-ws-works-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ws-works-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ws-works-empty {
  padding: 8px 0 4px;
}

.co-ws-works-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(196px, 1fr));
  gap: 10px;
}

.co-ws-work-card {
  display: flex;
  flex-direction: column;
  border-radius: 11px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  overflow: hidden;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    transform 0.15s ease;
}

.co-ws-work-card:hover {
  border-color: var(--co-accent);
  transform: translateY(-1px);
}

.co-ws-work-card.is-offline {
  opacity: 0.84;
}

.co-ws-work-thumb {
  position: relative;
  aspect-ratio: 4 / 3;
  background: var(--co-subtle);
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}

.co-ws-work-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center top;
  display: block;
  transition: transform 0.22s ease;
}

.co-ws-work-card:hover .co-ws-work-img {
  transform: scale(1.03);
}

/* Album Collage Cover (matches ComfyPanel album cards) */
.co-ws-album-collage {
  width: 100%;
  height: 100%;
  display: grid;
  gap: 2px;
  background: var(--co-border-secondary);
}

.co-ws-album-collage.is-count-1 {
  grid-template-columns: 1fr;
  grid-template-rows: 1fr;
}

.co-ws-album-collage.is-count-2 {
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr;
}

.co-ws-album-collage.is-count-3 {
  grid-template-columns: 1.35fr 1fr;
  grid-template-rows: 1fr 1fr;
}

.co-ws-album-collage.is-count-3 .co-ws-album-tile:first-child {
  grid-row: 1 / span 2;
}

.co-ws-album-collage.is-count-4 {
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
}

.co-ws-album-tile {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  background: var(--co-subtle);
}

.co-ws-album-tile-fallback {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--co-muted);
  background: var(--co-subtle);
}

.co-ws-album-more-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(15, 23, 42, 0.56);
  color: #fff;
  font-size: 16px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  backdrop-filter: blur(1px);
}

.co-ws-album-count-pill {
  position: absolute;
  left: 6px;
  bottom: 6px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.72);
  color: #fff;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.3;
  backdrop-filter: blur(4px);
}

.co-ws-album-hover-pill {
  position: absolute;
  right: 6px;
  bottom: 6px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(37, 99, 235, 0.88);
  color: #fff;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.3;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.co-ws-work-card.is-album:hover .co-ws-album-hover-pill {
  opacity: 1;
}

.co-ws-work-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  padding: 8px;
  color: var(--co-muted);
  font-size: 11px;
  text-align: center;
}

.co-ws-work-badge {
  position: absolute;
  top: 6px;
  left: 6px;
  margin-inline-end: 0;
  font-size: 10.5px;
  line-height: 16px;
  padding-inline: 6px;
  border-radius: 6px;
}

.co-ws-work-zoom-hint {
  position: absolute;
  right: 6px;
  bottom: 6px;
  width: 24px;
  height: 24px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.62);
  color: #fff;
  display: grid;
  place-items: center;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.co-ws-work-card:hover .co-ws-work-zoom-hint {
  opacity: 1;
}

.co-ws-work-meta {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 8px 10px 6px;
  min-width: 0;
  flex: 1;
}

.co-ws-work-filename {
  font-size: 12px;
  font-weight: 600;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-ws-work-wf {
  font-size: 11px;
  color: var(--co-secondary-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-ws-work-sub {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 10.5px;
  color: var(--co-muted);
  font-variant-numeric: tabular-nums;
}

.co-ws-inspect-tag {
  align-self: flex-start;
  margin-inline-end: 0;
  margin-top: 2px;
  font-size: 10.5px;
  line-height: 16px;
}

.co-ws-work-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 6px 9px 8px;
  border-top: 1px solid var(--co-border-secondary);
}

.co-ws-work-open-btn {
  padding-inline: 8px;
}

.co-ws-work-action-icons {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

/* Confirm Disable GPU Nested Modal */
.co-ws-confirm-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-ws-confirm-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--co-secondary-text);
}

.co-ws-confirm-check-row {
  display: flex;
  align-items: flex-start;
  padding: 9px 11px;
  border-radius: 9px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
}

.co-ws-confirm-check-row :deep(.ant-checkbox-wrapper) {
  display: flex;
  align-items: flex-start;
  width: 100%;
  font-size: 12.5px;
  line-height: 1.45;
}

.co-ws-confirm-check-row :deep(.ant-checkbox-wrapper > span:last-child) {
  flex: 1;
  min-width: 0;
}

@media (max-width: 740px) {
  .co-ws-detail-grid {
    grid-template-columns: 1fr;
  }

  .co-ws-entitlements-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 560px) {
  .co-ws-fields-grid {
    grid-template-columns: 1fr;
  }

  .co-ws-created-url-row {
    flex-direction: column;
    align-items: stretch;
  }

  .co-ws-ttl-wrap {
    overflow: visible;
  }

  .co-ws-ttl-segmented.ant-segmented {
    border-radius: 14px !important;
    width: 100%;
    overflow: visible;
  }

  .co-ws-ttl-segmented.ant-segmented :deep(.ant-segmented-group) {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    justify-items: stretch;
    gap: 4px;
    width: 100%;
  }

  .co-ws-ttl-segmented.ant-segmented :deep(.ant-segmented-item) {
    flex: none;
    width: 100%;
    max-width: 100%;
    min-width: 0;
    overflow: hidden;
    box-sizing: border-box;
    border-radius: 10px !important;
  }

  .co-ws-ttl-segmented.ant-segmented
    :deep(.ant-segmented-item:has(> .ant-segmented-item-input:checked)) {
    background: var(--co-subpill-active-bg) !important;
    color: var(--co-subpill-active-text) !important;
    font-weight: 600;
    box-shadow:
      0 0 0 1px var(--co-subpill-active-border),
      var(--co-subpill-active-shadow) !important;
  }

  .co-ws-ttl-segmented.ant-segmented
    :deep(
      .ant-segmented-item:has(> .ant-segmented-item-input:checked)
        .ant-segmented-item-label
    ) {
    color: var(--co-subpill-active-text) !important;
  }

  .co-ws-ttl-segmented.ant-segmented
    :deep(.ant-segmented-item:has(> .ant-segmented-item-input:focus-visible)) {
    outline: 2px solid var(--co-focus);
    outline-offset: -2px;
  }

  .co-ws-ttl-segmented.ant-segmented :deep(.ant-segmented-thumb) {
    display: none !important;
    transition: none !important;
  }

  .co-ws-ttl-segmented.ant-segmented :deep(.ant-segmented-item-label) {
    display: block;
    min-height: 28px;
    line-height: 28px;
    padding-inline: 6px;
    font-size: 12px;
    text-align: center;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .co-ws-meta-strip {
    gap: 4px 12px;
  }

  .co-ws-meta-dot {
    display: none;
  }
}

@media (max-width: 400px) {
  .co-ws-ttl-segmented.ant-segmented :deep(.ant-segmented-item-label) {
    padding-inline: 4px;
    font-size: 11.5px;
  }
}
</style>
