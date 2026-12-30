<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";
import {
  Alert as AAlert,
  Badge as ABadge,
  Button as AButton,
  Card as ACard,
  Divider as ADivider,
  Input as AInput,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Segmented as ASegmented,
  Slider as ASlider,
  Space as ASpace,
  Spin as ASpin,
  Statistic as AStatistic,
  Switch as ASwitch,
  TabPane as ATabPane,
  Tabs as ATabs,
  Tag as ATag,
} from "ant-design-vue";
import ColabOneCodeBlock from "./ColabOneCodeBlock.vue";
import ColabOnePrivacyInput from "./ColabOnePrivacyInput.vue";
import ColabOnePrivacyText from "./ColabOnePrivacyText.vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import ColabOneSecretInput from "./ColabOneSecretInput.vue";
import type { ColabOneBrandIconName } from "./colabOneBrandIcons";
import ColabOneSkeleton from "./ColabOneSkeleton.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import {
  buildColabOnePrivacyContext,
  colabOnePrivacyActive,
  extractColabOneHostFromInput,
  isColabOnePublicHost,
} from "./colabOnePrivacy";
import { colabOneExtractTunnelToken } from "./colabOneSecretToken";
import type { ColabOneToastKind } from "./colabOneToast";
import {
  PhArrowCounterClockwise,
  PhArrowsClockwise,
  PhArrowSquareOut,
  PhBrain,
  PhCheck,
  PhClockCounterClockwise,
  PhCopy,
  PhCube,
  PhEye,
  PhEyeSlash,
  PhFloppyDisk,
  PhHardDrives,
  PhKey,
  PhPencilSimple,
  PhPlay,
  PhShieldCheck,
  PhSlidersHorizontal,
  PhSpeedometer,
  PhStop,
  PhX,
} from "@phosphor-icons/vue";
import ModelDrawer from "./ModelDrawer.vue";
import {
  colabOneCommand,
  colabOneOpenURL,
  colabOneRuntimeCapabilities,
  colabOneWriteClipboard,
  isColabOneDesktopRuntime,
} from "./api";
import {
  formatDurationMs,
  formatRequestClock,
  formatTokenCount,
  formatTokenSpeed,
  requestKindLabel,
  requestStateLabel,
  resolveSpeedSummary,
} from "./apiSpeed";
import { formatColabOneCULimitValue, formatIdlePolicyLabel } from "./billing";
import {
  COLABONE_REASONING_NUMERIC_MAX,
  COLABONE_REASONING_NUMERIC_MIN,
  colabOneEffortToCodexLevel,
  colabOneLegacyWireEffort,
  colabOneReasoningEffortToInt,
  describeColabOneAdaptedWire,
  isColabOneLegacyWireEffort,
  parseColabOneReasoningEffort,
  resolveColabOneReasoningProfile,
} from "./reasoningProfile";
import { t, tb } from "./i18n";
import {
  COLABONE_AUTO_API_MODEL_ID,
  canColabOneLoadModel,
  colabOneModelApiId,
  colabOneModelBlockingTask,
  colabOneModelQuantTag,
  type ColabOneCompactionDetail,
  type ColabOneCompactionMode,
  type ColabOneCompactionStage,
  type ColabOneCompactionTrigger,
  type ColabOneReasoningEffortMode,
  type PublicAPIRequestMetric,
  type ColabOneSnapshot,
} from "./types";
import {
  buildColabOneDeploySpecChips,
  formatColabOneLastDeployGpuLabel,
  resolveColabOneLastDeployedModel,
} from "./colabOneModelMemory";

const props = defineProps<{
  state: ColabOneSnapshot;
  modelsOpen?: boolean;
  busy?: boolean;
  loading?: boolean;
}>();
const emit = defineEmits<{
  "update:modelsOpen": [boolean];
  device: [];
  comfyui: [];
  sync: [];
  notify: [string, ColabOneToastKind?];
  error: [string];
}>();

const localDrawerOpen = ref(false);
const drawerOpen = computed({
  get: () =>
    props.modelsOpen !== undefined ? props.modelsOpen : localDrawerOpen.value,
  set: (val: boolean) => {
    localDrawerOpen.value = val;
    emit("update:modelsOpen", val);
  },
});

function openModelDrawer() {
  drawerOpen.value = true;
}

const domain = ref(props.state.api_settings?.domain || "");
const settingsDirty = ref(false);
const privacyContext = computed(() => {
  const ctx = buildColabOnePrivacyContext(props.state);
  const draftHost = extractColabOneHostFromInput(domain.value);
  if (
    draftHost &&
    !isColabOnePublicHost(draftHost) &&
    !ctx.hosts?.includes(draftHost)
  ) {
    return { ...ctx, hosts: [...(ctx.hosts || []), draftHost] };
  }
  return ctx;
});
function onDomainUpdate(next: string) {
  domain.value = next;
  settingsDirty.value = true;
}

const tunnelToken = ref("");
const tunnelInputRef = ref<InstanceType<typeof ColabOneSecretInput> | null>(null);
const key = ref("");
const revealingKey = ref(false);
const copyingKey = ref(false);
const keyTimer = ref<ReturnType<typeof setTimeout>>();
let keySeq = 0;
let unmounted = false;
const copyTimer = ref<ReturnType<typeof setTimeout>>();
const copiedField = ref<
  "" | "url" | "key" | "model" | "auto" | "code" | "codexCatalog" | "summary"
>("");
const compactionMode = ref<ColabOneCompactionMode>(
  props.state.api_settings?.compaction_mode || "auto",
);
const compactionTriggerPct = ref<number>(
  props.state.api_settings?.compaction_trigger_pct ?? 75,
);
const compactionSliderDragging = ref(false);
const savingCompactionPolicy = ref(false);
let pendingCompactionPolicy: {
  mode: ColabOneCompactionMode;
  triggerPct: number;
} | null = null;
const reasoningDefaultEffort = ref<ColabOneReasoningEffortMode>(
  props.state.api_settings?.reasoning_default_effort || "high",
);
const reasoningOverrideClient = ref<boolean>(
  props.state.api_settings?.reasoning_override_client ?? true,
);
const reasoningCustomOpen = ref(false);
const reasoningCustomDirty = ref(false);
const reasoningCustomDraft = ref(
  props.state.api_settings?.reasoning_default_effort || "high",
);
const reasoningCustomError = ref("");
const reasoningSliderDragging = ref(false);
const reasoningSliderDraft = ref<number>(75);
const savingReasoningPolicy = ref(false);
let pendingReasoningPolicy: {
  defaultEffort: ColabOneReasoningEffortMode;
  overrideClient: boolean;
} | null = null;
const compactionDetailOpen = ref(false);
const compactionDetailLoading = ref(false);
const compactionDetailError = ref("");
const compactionDetailReq = ref<PublicAPIRequestMetric | null>(null);
const compactionDetail = ref<ColabOneCompactionDetail | null>(null);
const compactionDetailTab = ref<"summary" | "outline">("summary");
let compactionDetailSeq = 0;
const editingModelId = ref(false);
const modelIdDraft = ref("");
const savingModelId = ref(false);
const cancellingRequestIds = ref<Record<string, boolean>>({});
const busy = ref(false);
const redeployBusy = ref(false);
const modelSwitchStatus = ref("");
const awaitingApiReady = ref(false);
const language = ref<"curl" | "python" | "codex">("curl");
const codexCatalogOpen = ref(false);

const languageOptions: {
  value: "curl" | "python" | "codex";
  title: string;
  payload: { label: string; brand: ColabOneBrandIconName };
}[] = [
  { value: "curl", title: "cURL", payload: { label: "cURL", brand: "curl" } },
  {
    value: "python",
    title: "Python",
    payload: { label: "Python", brand: "python" },
  },
  {
    value: "codex",
    title: "Codex",
    payload: { label: "Codex", brand: "codex" },
  },
];

watch(
  () => props.state.api_settings,
  (next) => {
    if (!next) return;
    if (!settingsDirty.value) {
      domain.value = next.domain || "";
    }
    if (!savingCompactionPolicy.value) {
      if (next.compaction_mode) compactionMode.value = next.compaction_mode;
      if (
        !compactionSliderDragging.value &&
        typeof next.compaction_trigger_pct === "number"
      ) {
        compactionTriggerPct.value = next.compaction_trigger_pct;
      }
    }
    if (!savingReasoningPolicy.value) {
      if (next.reasoning_default_effort) {
        reasoningDefaultEffort.value = next.reasoning_default_effort;
        if (
          !reasoningSliderDragging.value &&
          !reasoningCustomOpen.value &&
          !reasoningCustomDirty.value
        ) {
          reasoningCustomDraft.value = next.reasoning_default_effort;
        }
      }
      if (typeof next.reasoning_override_client === "boolean") {
        reasoningOverrideClient.value = next.reasoning_override_client;
      }
    }
  },
  { deep: true },
);

const api = computed(() => props.state.runtime.public_api);
const recentRequests = computed<PublicAPIRequestMetric[]>(
  () => api.value?.recent_requests || [],
);
const speedSummary = computed(() => resolveSpeedSummary(api.value));
const ready = computed(() => props.state.runtime.state === "ready");
const gpuStarting = computed(() => props.state.runtime.state === "starting");
const enabled = computed(
  () => !!api.value?.enabled || api.value?.state === "starting",
);
const model = computed(() =>
  props.state.runtime.state === "stopped"
    ? undefined
    : props.state.models.find(
        (m) => m.loaded || m.id === props.state.runtime.loaded_model,
      ),
);
const activeTask = computed(() =>
  props.state.runtime.state === "stopped"
    ? undefined
    : props.state.runtime.tasks?.find(
        (t) => t.state === "running" || t.state === "queued",
      ),
);
const unloadDisabledReason = computed(() => {
  if (!ready.value) {
    return gpuStarting.value
      ? t("api.gpuStartingTooltip")
      : t("api.startGpuFirstTooltip");
  }
  if (props.state.operation) return tb(props.state.operation.title);
  if (activeTask.value) return t("models.disabledWaitTask");
  if (busy.value || props.busy) return t("common.submitting");
  return "";
});
const blockingModelTask = computed(() =>
  colabOneModelBlockingTask(props.state),
);
const lastDeployed = computed(() =>
  resolveColabOneLastDeployedModel(props.state),
);
const lastDeploySpecChips = computed(() =>
  lastDeployed.value
    ? buildColabOneDeploySpecChips(lastDeployed.value.options)
    : [],
);
const lastDeployQuantTag = computed(() =>
  lastDeployed.value ? colabOneModelQuantTag(lastDeployed.value.model) : "",
);
const lastDeployGpuLabel = computed(() =>
  formatColabOneLastDeployGpuLabel(lastDeployed.value?.deploy),
);
const redeployDisabledReason = computed(() => {
  const item = lastDeployed.value;
  if (!item) return "";
  if (!ready.value) {
    return gpuStarting.value
      ? t("api.gpuStartingTooltip")
      : t("models.disabledStartGpu");
  }
  if (props.state.operation) return tb(props.state.operation.title);
  if (blockingModelTask.value) return t("models.disabledWaitTask");
  if (!item.model.downloaded && !props.state.runtime.protocol) {
    return t("models.disabledSyncingRemote");
  }
  return "";
});
const activeModelTask = computed(() =>
  props.state.runtime.tasks?.find((task) =>
    (task.state === "running" || task.state === "queued") &&
    (task.kind === "download" || task.kind === "load")),
);
const activeModelTaskSpec = computed(() =>
  activeModelTask.value
    ? props.state.models.find((m) => m.id === activeModelTask.value!.model_id)
    : undefined,
);
const activeModelTaskSubText = computed(() => {
  const task = activeModelTask.value;
  if (!task) return "";
  return task.message ? tb(task.message) : t("api.taskProgressFallback");
});
const visibleModelSwitchStatus = computed(() => {
  const statusText = modelSwitchStatus.value.trim();
  if (!statusText) return "";
  if (
    activeModelTask.value &&
    statusText === activeModelTaskSubText.value.trim()
  ) {
    return "";
  }
  return statusText;
});
const activeContextTokens = computed(
  () =>
    props.state.runtime.active_options?.context_length ||
    model.value?.context_length ||
    8192,
);
const activeContextK = computed(() => Math.round(activeContextTokens.value / 1024));
const activeTemp = computed(() =>
  (
    props.state.runtime.active_options?.temperature ??
    model.value?.temperature ??
    0.7
  ).toFixed(1),
);
const status = computed(
  () =>
    ({
      stopping: t("api.statusStopping"),
      stopped: ready.value
        ? t("api.statusStopped")
        : props.state.runtime.state === "disconnected"
          ? t("api.statusUnconfirmed")
          : t("api.statusStopped"),
      starting: t("api.statusStarting"),
      ready: t("api.statusReady"),
      reconnecting: t("api.statusReconnecting"),
      failed: t("api.statusFailed"),
    })[api.value?.state || "stopped"] || t("api.statusStopped"),
);
const statusTagColor = computed(() => {
  switch (api.value?.state) {
    case "ready":
      return "success";
    case "starting":
      return "processing";
    case "reconnecting":
    case "stopping":
      return "warning";
    case "failed":
      return "error";
    default:
      return "default";
  }
});
const statusBadgeStatus = computed<
  "success" | "processing" | "warning" | "error" | "default"
>(() => {
  switch (api.value?.state) {
    case "ready":
      return "success";
    case "starting":
      return "processing";
    case "reconnecting":
    case "stopping":
      return "warning";
    case "failed":
      return "error";
    default:
      return "default";
  }
});
const base = computed(() =>
  api.value?.url
    ? `${api.value.url.replace(/\/+$/, "")}/v1`
    : props.state.api_settings?.domain
      ? `${props.state.api_settings.domain.replace(/\/+$/, "")}/v1`
      : "https://YOUR-API-HOST/v1",
);
const activeApiModelId = computed(() => colabOneModelApiId(model.value));
const activeQuantTag = computed(() => colabOneModelQuantTag(model.value));
const activeLlmEngine = computed(() =>
  props.state.runtime.state === "stopped"
    ? null
    : props.state.runtime.llm_engine || null,
);
const activeLlmEngineName = computed(() => {
  const eng = activeLlmEngine.value;
  if (!eng?.id) return "";
  if (eng.label) return eng.label;
  if (eng.id === "seppia") return "Seppia";
  if (eng.id === "strata") return "Strata";
  if (eng.id === "sglang") return "SGLang";
  return "llama.cpp";
});
const activeLlmEngineColor = computed(() => {
  const id = activeLlmEngine.value?.id;
  if (id === "seppia") return "magenta";
  if (id === "strata") return "green";
  if (id === "sglang") return "cyan";
  return "blue";
});
const activeLlmSpecLabel = computed(() => {
  const mode = activeLlmEngine.value?.speculative_mode;
  if (mode === "dflash2") return t("models.specOptionDflash2");
  if (mode === "hybrid") return "Hybrid";
  if (mode === "mtp") return t("models.specOptionMtp");
  return "";
});
const activeLlmAttnLabel = computed(() => {
  const attn = activeLlmEngine.value?.attention_backend;
  if (attn === "fa3") return "FA3";
  if (attn === "flashinfer") return "FlashInfer";
  return "";
});
const activeLlmKvLabel = computed(() => {
  const kv = activeLlmEngine.value?.kv_cache_mode;
  if (!kv || kv === "auto") return "";
  const map: Record<string, string> = {
    bf16: "BF16",
    q8_0: "Q8_0",
    seal4: "SealKV 4-bit",
    seal3: "SealKV 3-bit",
    seal2: "SealKV 2-bit",
    q4_0: "Q4_0",
  };
  return t("api.engineKvTag", { mode: map[kv] || kv.toUpperCase() });
});
const isLegacyRemoteAliasService = computed(
  () =>
    ready.value &&
    !props.state.runtime.api_model_aliases &&
    Boolean(props.state.runtime.upgrade_available),
);
const isLegacyRemoteModelId = computed(
  () =>
    isLegacyRemoteAliasService.value ||
    (ready.value && !!model.value?.pending_api_id),
);
const canEditModelId = computed(
  () =>
    ready.value &&
    !!model.value &&
    !busy.value &&
    !props.busy &&
    !props.loading &&
    !props.state.operation &&
    !isLegacyRemoteModelId.value,
);
watch(compactionDetailOpen, (isOpen) => {
  if (!isOpen) {
    compactionDetailSeq += 1;
    compactionDetailLoading.value = false;
    if (copiedField.value === "summary") copiedField.value = "";
  }
});
watch(
  () => props.loading || compactionMode.value === "off",
  (blocked) => {
    if (blocked) compactionSliderDragging.value = false;
  },
);
watch(
  () => props.loading || savingReasoningPolicy.value,
  (blocked) => {
    if (blocked) reasoningSliderDragging.value = false;
  },
);

const compactionModeOptions = computed<
  { value: ColabOneCompactionMode; label: string }[]
>(() => [
  { value: "auto", label: t("api.compactionModeAuto") },
  { value: "prune_only", label: t("api.compactionModePruneOnly") },
  { value: "off", label: t("api.compactionModeOff") },
]);
const supportsCompactionV2 = computed(() => {
  if (props.state.api_settings?.supports_compaction_v2) return true;
  return (props.state.runtime.capabilities || []).includes("public_api_compaction_v2");
});
const supportsReasoningPolicy = computed(() => {
  if (props.state.api_settings?.supports_reasoning_policy) return true;
  return (props.state.runtime.capabilities || []).includes("public_api_reasoning_policy");
});
const supportsReasoningPolicyV2 = computed(() => {
  if (props.state.api_settings?.supports_reasoning_policy_v2) return true;
  return (props.state.runtime.capabilities || []).includes(
    "public_api_reasoning_policy_v2",
  );
});
const activeReasoningProfile = computed(() =>
  resolveColabOneReasoningProfile(model.value, api.value?.reasoning_profile),
);
const reasoningProfileBadge = computed(() => {
  switch (activeReasoningProfile.value.mode) {
    case "numeric":
      return t("api.reasoningProfileNumeric");
    case "multi_tier":
      return t("api.reasoningProfileMultiTier");
    case "binary":
      return t("api.reasoningProfileBinary");
    case "fixed_on":
      return t("api.reasoningProfileFixedOn");
    case "none_native":
      return t("api.reasoningProfileNoneNative");
    default:
      return t("api.reasoningProfileGeneric");
  }
});
const reasoningPresetLabel = (
  value: string,
  labelKind?: string,
): string => {
  if (labelKind === "on") return t("api.reasoningModeOn");
  switch (value) {
    case "auto":
      return t("api.reasoningModeAuto");
    case "none":
      return t("api.reasoningModeNone");
    case "minimal":
      return t("api.reasoningModeMinimal");
    case "low":
      return t("api.reasoningModeLow");
    case "medium":
      return t("api.reasoningModeMedium");
    case "high":
      return t("api.reasoningModeHigh");
    case "xhigh":
      return t("api.reasoningModeXHigh");
    case "max":
      return t("api.reasoningModeMax");
    default:
      return value;
  }
};
const reasoningPresetValues = computed(
  () => new Set(activeReasoningProfile.value.presets.map((p) => p.value)),
);
const reasoningEffortOptions = computed<{ value: string; label: string }[]>(() => [
  ...activeReasoningProfile.value.presets.map((preset) => ({
    value: preset.value,
    label: reasoningPresetLabel(preset.value, preset.label_kind),
  })),
  { value: "__custom__", label: t("api.reasoningModeCustom") },
]);
const BINARY_ACTIVE_PRESETS = new Set([
  "minimal",
  "low",
  "medium",
  "high",
  "xhigh",
  "max",
]);
const reasoningSegmentedValue = computed<string>(() => {
  if (reasoningCustomOpen.value) return "__custom__";
  const cur = reasoningDefaultEffort.value;
  if (reasoningPresetValues.value.has(cur)) return cur;
  if (activeReasoningProfile.value.mode === "binary" && BINARY_ACTIVE_PRESETS.has(cur)) {
    return "high";
  }
  return "__custom__";
});
const showReasoningCustomPanel = computed(
  () => reasoningSegmentedValue.value === "__custom__",
);
const reasoningQuickChips = computed<string[]>(() =>
  activeReasoningProfile.value.supports_numeric
    ? ["25", "50", "62", "75", "90", "100"]
    : ["minimal", "low", "medium", "high", "xhigh", "max"],
);
const reasoningNumericFromEffort = (effort: string): number => {
  const exact = colabOneReasoningEffortToInt(effort);
  if (exact !== null) return exact;
  switch (effort) {
    case "minimal":
      return 25;
    case "low":
      return 50;
    case "medium":
      return 62;
    case "high":
      return 75;
    case "xhigh":
      return 90;
    case "max":
      return 100;
    default:
      return activeReasoningProfile.value.numeric_default || 75;
  }
};
watch(
  [reasoningDefaultEffort, () => activeReasoningProfile.value.numeric_default],
  ([effort]) => {
    if (!reasoningSliderDragging.value) {
      reasoningSliderDraft.value = reasoningNumericFromEffort(effort);
    }
  },
  { immediate: true },
);
const reasoningWirePreview = computed(() =>
  describeColabOneAdaptedWire(
    reasoningDefaultEffort.value,
    activeReasoningProfile.value,
  ),
);
const showReasoningLegacyV2Hint = computed(
  () =>
    ready.value &&
    supportsReasoningPolicy.value &&
    !supportsReasoningPolicyV2.value &&
    !isColabOneLegacyWireEffort(reasoningDefaultEffort.value),
);
const reasoningLegacyV2Mapped = computed(() =>
  colabOneLegacyWireEffort(reasoningDefaultEffort.value),
);
const reasoningModeDescription = computed(() => {
  if (reasoningDefaultEffort.value === "auto") return t("api.reasoningModeAutoDesc");
  if (reasoningOverrideClient.value) return t("api.reasoningModeOverrideDesc");
  return t("api.reasoningModeFallbackDesc");
});
const effectiveCodexReasoningEffort = computed(() => {
  const fallback = activeReasoningProfile.value.default_effort || "medium";
  const target =
    reasoningDefaultEffort.value === "auto"
      ? fallback
      : reasoningDefaultEffort.value;
  return colabOneEffortToCodexLevel(
    target,
    "medium",
    activeReasoningProfile.value,
  );
});
const compactionStats = computed(() => api.value?.compaction_stats || null);
const compactionTriggerEstimatedTokens = computed(() => {
  const ctx = activeContextTokens.value;
  const pct = Math.max(55, Math.min(90, Math.round(compactionTriggerPct.value)));
  const outputReserve = Math.min(Math.max(512, Math.floor(ctx / 5)), 24576);
  const framingMargin = Math.max(128, Math.min(6144, Math.floor(ctx / 25)));
  const rawBudget = ctx - outputReserve - framingMargin;
  const safeCeiling =
    ctx >= 1024
      ? Math.max(256, Math.min(ctx - 256, Math.max(Math.floor(ctx / 3), rawBudget)))
      : Math.max(256, rawBudget);
  let effectiveCeiling = safeCeiling;
  if (pct > 75) {
    const minGenReserve = Math.max(256, Math.min(4096, Math.floor(ctx / 16)));
    const minFraming = Math.max(128, Math.min(2048, Math.floor(ctx / 50)));
    const highRaw = ctx - minGenReserve - minFraming;
    const highCeiling =
      ctx >= 1024
        ? Math.max(256, Math.min(ctx - 256, highRaw))
        : Math.max(256, highRaw);
    effectiveCeiling = Math.max(safeCeiling, highCeiling);
  }
  const watermark = Math.max(256, Math.floor((ctx * pct) / 100));
  return Math.min(effectiveCeiling, watermark);
});
const compactionModeDescription = computed(() => {
  if (compactionMode.value === "prune_only") return t("api.compactionModePruneOnlyDesc");
  if (compactionMode.value === "off") return t("api.compactionModeOffDesc");
  return t("api.compactionModeAutoDesc");
});
const compactionParsedSections = computed<{ heading: string; body: string }[]>(() => {
  const raw = (compactionDetail.value?.summary_text || "").trim();
  if (!raw) return [];
  const lines = raw.split(/\r?\n/);
  const sections: { heading: string; body: string[] }[] = [];
  for (const line of lines) {
    const m = /^##\s+(.+)$/.exec(line.trim());
    if (m) {
      sections.push({ heading: m[1].trim(), body: [] });
    } else if (sections.length > 0) {
      sections[sections.length - 1].body.push(line);
    } else {
      sections.push({ heading: "", body: [line] });
    }
  }
  return sections
    .map((s) => ({ heading: s.heading, body: s.body.join("\n").trim() }))
    .filter((s) => s.heading || s.body);
});

function compactionStageLabel(stage?: ColabOneCompactionStage | string): string {
  switch (stage) {
    case "cache_hold":
      return t("api.compactionStageCacheHold");
    case "prune":
      return t("api.compactionStagePrune");
    case "summary":
      return t("api.compactionStageSummary");
    case "truncate":
      return t("api.compactionStageTruncate");
    case "inline":
      return t("api.compactionStageInline");
    case "explicit":
      return t("api.compactionStageExplicit");
    default:
      return t("api.reqCompactedTag");
  }
}

function compactionTriggerLabel(trigger?: ColabOneCompactionTrigger | string): string {
  switch (trigger) {
    case "proactive":
      return t("api.compactionTriggerProactive");
    case "reactive_overflow":
      return t("api.compactionTriggerReactiveOverflow");
    case "reactive_kv_exhausted":
      return t("api.compactionTriggerReactiveKv");
    case "inline":
      return t("api.compactionTriggerInline");
    case "explicit_compact":
      return t("api.compactionTriggerExplicit");
    default:
      return t("api.compactionTriggerProactive");
  }
}

function compactionDispositionLabel(disposition: string): string {
  switch (disposition) {
    case "system":
      return t("api.compactionDetailDispositionSystem");
    case "summarized":
      return t("api.compactionDetailDispositionSummarized");
    case "pruned":
      return t("api.compactionDetailDispositionPruned");
    case "truncated":
      return t("api.compactionDetailDispositionTruncated");
    default:
      return t("api.compactionDetailDispositionKept");
  }
}

function compactionDispositionColor(disposition: string): string {
  switch (disposition) {
    case "system":
      return "blue";
    case "summarized":
      return "purple";
    case "pruned":
      return "orange";
    case "truncated":
      return "red";
    default:
      return "green";
  }
}

async function persistCompactionPolicy(
  nextMode: ColabOneCompactionMode,
  nextTriggerPct: number,
) {
  compactionMode.value = nextMode;
  compactionTriggerPct.value = nextTriggerPct;
  if (savingCompactionPolicy.value) {
    pendingCompactionPolicy = { mode: nextMode, triggerPct: nextTriggerPct };
    return;
  }
  savingCompactionPolicy.value = true;
  let target: { mode: ColabOneCompactionMode; triggerPct: number } | null = {
    mode: nextMode,
    triggerPct: nextTriggerPct,
  };
  let lastCommittedMode: ColabOneCompactionMode =
    props.state.api_settings?.compaction_mode || "auto";
  let lastCommittedPct = props.state.api_settings?.compaction_trigger_pct ?? 75;
  let toastMessage = "";
  let errorMessage = "";
  let didRun = false;
  try {
    while (target && !unmounted) {
      const current = target;
      target = null;
      if (
        current.mode === lastCommittedMode &&
        current.triggerPct === lastCommittedPct
      ) {
        if (pendingCompactionPolicy) {
          target = pendingCompactionPolicy;
          pendingCompactionPolicy = null;
        }
        continue;
      }
      didRun = true;
      errorMessage = "";
      try {
        const res = await colabOneCommand<{ synced?: boolean }>(
          "api.compaction.save",
          {
            mode: current.mode,
            trigger_pct: current.triggerPct,
          },
        );
        if (unmounted) return;
        lastCommittedMode = current.mode;
        lastCommittedPct = current.triggerPct;
        toastMessage = res?.synced
          ? t("api.compactionSavedToast")
          : t("api.compactionSavedLocalToast");
      } catch (e) {
        if (!unmounted) {
          errorMessage = String(e);
          pendingCompactionPolicy = null;
          compactionMode.value = lastCommittedMode;
          compactionTriggerPct.value = lastCommittedPct;
        }
        break;
      }
      if (pendingCompactionPolicy) {
        target = pendingCompactionPolicy;
        pendingCompactionPolicy = null;
      }
    }
  } finally {
    if (!unmounted) {
      savingCompactionPolicy.value = false;
      pendingCompactionPolicy = null;
    }
  }
  if (unmounted || !didRun) return;
  emit("sync");
  if (errorMessage) {
    emit("error", errorMessage);
  } else if (toastMessage) {
    emit("notify", toastMessage, "success");
  }
}

function onCompactionModeChange(val: string | number) {
  const nextMode: ColabOneCompactionMode =
    val === "prune_only" || val === "off" ? val : "auto";
  if (nextMode === compactionMode.value) return;
  void persistCompactionPolicy(nextMode, compactionTriggerPct.value);
}

function onCompactionTriggerChange(val: number | [number, number]) {
  const pct = Array.isArray(val) ? val[0] : val;
  compactionSliderDragging.value = true;
  compactionTriggerPct.value = Math.max(55, Math.min(90, Math.round(pct)));
}

function onCompactionTriggerAfterChange() {
  // Ignore spurious VcSlider.onEnd() emissions when no @change occurred since the last commit
  // (e.g. handle focus/blur or keyboard post-emit onEnd() carrying a stale sValue).
  if (!compactionSliderDragging.value) return;
  const target = compactionTriggerPct.value;
  compactionSliderDragging.value = false;
  void persistCompactionPolicy(compactionMode.value, target);
}

async function persistReasoningPolicy(
  nextEffort: ColabOneReasoningEffortMode,
  nextOverride: boolean,
) {
  reasoningDefaultEffort.value = nextEffort;
  reasoningOverrideClient.value = nextOverride;
  if (savingReasoningPolicy.value) {
    pendingReasoningPolicy = {
      defaultEffort: nextEffort,
      overrideClient: nextOverride,
    };
    return;
  }
  savingReasoningPolicy.value = true;
  let target: {
    defaultEffort: ColabOneReasoningEffortMode;
    overrideClient: boolean;
  } | null = {
    defaultEffort: nextEffort,
    overrideClient: nextOverride,
  };
  let lastCommittedEffort: ColabOneReasoningEffortMode =
    props.state.api_settings?.reasoning_default_effort || "high";
  let lastCommittedOverride =
    props.state.api_settings?.reasoning_override_client ?? true;
  let toastMessage = "";
  let errorMessage = "";
  let didRun = false;
  try {
    while (target && !unmounted) {
      const current = target;
      target = null;
      if (
        current.defaultEffort === lastCommittedEffort &&
        current.overrideClient === lastCommittedOverride
      ) {
        if (pendingReasoningPolicy) {
          target = pendingReasoningPolicy;
          pendingReasoningPolicy = null;
        }
        continue;
      }
      didRun = true;
      errorMessage = "";
      try {
        const res = await colabOneCommand<{ synced?: boolean }>(
          "api.reasoning.save",
          {
            default_effort: current.defaultEffort,
            override_client: current.overrideClient,
          },
        );
        if (unmounted) return;
        lastCommittedEffort = current.defaultEffort;
        lastCommittedOverride = current.overrideClient;
        toastMessage = res?.synced
          ? t("api.reasoningSavedToast")
          : t("api.reasoningSavedLocalToast");
      } catch (e) {
        if (!unmounted) {
          errorMessage = String(e);
          pendingReasoningPolicy = null;
          reasoningDefaultEffort.value = lastCommittedEffort;
          reasoningOverrideClient.value = lastCommittedOverride;
        }
        break;
      }
      if (pendingReasoningPolicy) {
        target = pendingReasoningPolicy;
        pendingReasoningPolicy = null;
      }
    }
  } finally {
    if (!unmounted) {
      savingReasoningPolicy.value = false;
      pendingReasoningPolicy = null;
    }
  }
  if (unmounted || !didRun) return;
  emit("sync");
  if (errorMessage) {
    emit("error", errorMessage);
  } else if (toastMessage) {
    emit("notify", toastMessage, "success");
  }
}

function onReasoningEffortChange(val: string | number) {
  const chosen = String(val || "").trim();
  if (chosen === "__custom__") {
    reasoningCustomOpen.value = true;
    reasoningCustomDirty.value = false;
    reasoningCustomError.value = "";
    const cur = reasoningDefaultEffort.value;
    if (cur && cur !== "auto" && cur !== "none") {
      reasoningCustomDraft.value = cur;
    } else if (activeReasoningProfile.value.supports_numeric) {
      reasoningCustomDraft.value = String(
        activeReasoningProfile.value.numeric_default || 75,
      );
    } else {
      reasoningCustomDraft.value =
        activeReasoningProfile.value.default_effort || "high";
    }
    reasoningSliderDraft.value = reasoningNumericFromEffort(
      reasoningCustomDraft.value,
    );
    return;
  }
  const parsed = parseColabOneReasoningEffort(chosen, true) || "auto";
  reasoningCustomOpen.value = false;
  reasoningCustomDirty.value = false;
  reasoningCustomError.value = "";
  reasoningCustomDraft.value = parsed;
  if (parsed === reasoningDefaultEffort.value) return;
  void persistReasoningPolicy(parsed, reasoningOverrideClient.value);
}

function onReasoningCustomPressEnter(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  applyCustomReasoningEffort();
}

function applyCustomReasoningEffort() {
  const parsed = parseColabOneReasoningEffort(reasoningCustomDraft.value, true);
  if (!parsed) {
    reasoningCustomError.value = t("api.reasoningCustomInvalid");
    return;
  }
  reasoningCustomDirty.value = false;
  reasoningCustomError.value = "";
  reasoningCustomDraft.value = parsed;
  if (reasoningPresetValues.value.has(parsed)) {
    reasoningCustomOpen.value = false;
  }
  if (parsed === reasoningDefaultEffort.value) return;
  void persistReasoningPolicy(parsed, reasoningOverrideClient.value);
}

function onReasoningQuickChipClick(chip: string) {
  const parsed = parseColabOneReasoningEffort(chip, true);
  if (!parsed) return;
  reasoningCustomDirty.value = false;
  reasoningCustomError.value = "";
  reasoningCustomDraft.value = parsed;
  reasoningSliderDraft.value = reasoningNumericFromEffort(parsed);
  if (parsed === reasoningDefaultEffort.value) return;
  void persistReasoningPolicy(parsed, reasoningOverrideClient.value);
}

function onReasoningSliderChange(val: number | [number, number]) {
  const numeric = Array.isArray(val) ? val[0] : val;
  if (typeof numeric !== "number" || !Number.isFinite(numeric)) return;
  const clamped = Math.max(
    COLABONE_REASONING_NUMERIC_MIN,
    Math.min(COLABONE_REASONING_NUMERIC_MAX, Math.round(numeric)),
  );
  reasoningSliderDragging.value = true;
  reasoningCustomDirty.value = false;
  reasoningSliderDraft.value = clamped;
  reasoningCustomDraft.value = String(clamped);
  reasoningCustomError.value = "";
}

function onReasoningSliderAfterChange() {
  // Ignore spurious VcSlider.onEnd() emissions when no @change occurred since the last commit.
  if (!reasoningSliderDragging.value) return;
  const clamped = Math.max(
    COLABONE_REASONING_NUMERIC_MIN,
    Math.min(COLABONE_REASONING_NUMERIC_MAX, Math.round(reasoningSliderDraft.value)),
  );
  reasoningSliderDragging.value = false;
  reasoningCustomDirty.value = false;
  const nextEffort = String(clamped);
  reasoningSliderDraft.value = clamped;
  reasoningCustomDraft.value = nextEffort;
  reasoningCustomError.value = "";
  if (nextEffort === reasoningDefaultEffort.value) return;
  void persistReasoningPolicy(nextEffort, reasoningOverrideClient.value);
}

function onReasoningOverrideChange(checked: boolean | string | number) {
  const nextOverride = Boolean(checked);
  if (nextOverride === reasoningOverrideClient.value) return;
  void persistReasoningPolicy(reasoningDefaultEffort.value, nextOverride);
}

function requestCompactedAfterTokens(req: PublicAPIRequestMetric): number | null {
  if (req.kind === "compact") {
    return typeof req.compacted_prompt_tokens === "number" &&
      req.compacted_prompt_tokens > 0
      ? req.compacted_prompt_tokens
      : null;
  }
  if (typeof req.prompt_tokens === "number" && req.prompt_tokens > 0) {
    return req.prompt_tokens;
  }
  return typeof req.compacted_prompt_tokens === "number" &&
    req.compacted_prompt_tokens > 0
    ? req.compacted_prompt_tokens
    : null;
}

async function openCompactionDetail(req: PublicAPIRequestMetric) {
  if (!req.id) return;
  const seq = ++compactionDetailSeq;
  if (copiedField.value === "summary") copiedField.value = "";
  compactionDetailReq.value = req;
  compactionDetail.value = null;
  compactionDetailError.value = "";
  compactionDetailTab.value = "summary";
  compactionDetailLoading.value = true;
  compactionDetailOpen.value = true;
  try {
    const data = await colabOneCommand<ColabOneCompactionDetail>(
      "api.compaction.detail",
      { request_id: req.id },
    );
    if (unmounted || seq !== compactionDetailSeq) return;
    compactionDetail.value = data;
  } catch (e) {
    if (unmounted || seq !== compactionDetailSeq) return;
    compactionDetailError.value = tb(String(e)) || t("api.compactionDetailLoadFailed");
  } finally {
    if (!unmounted && seq === compactionDetailSeq) {
      compactionDetailLoading.value = false;
    }
  }
}

const codexCompactTokenLimit = computed(() => {
  const ctx = activeContextTokens.value;
  const codexRatio =
    compactionMode.value === "off"
      ? 0.75
      : Math.max(0.5, (compactionTriggerPct.value - 5) / 100);
  return Math.min(ctx, Math.max(2048, Math.round(ctx * codexRatio)));
});

function shSingleQuote(value: string): string {
  return `'${value.replace(/'/g, "'\\''")}'`;
}

const selectedModel = computed(() => activeApiModelId.value || "YOUR-MODEL-ID");
const code = computed(() => {
  const id = selectedModel.value;
  const prompt = t("api.samplePrompt");
  if (language.value === "codex") {
    const ctx = activeContextTokens.value;
    const compactLimit = codexCompactTokenLimit.value;
    const effort = effectiveCodexReasoningEffort.value;
    return `# ~/.codex/config.toml\nmodel = ${JSON.stringify(id)}\nmodel_provider = "colabone"\nmodel_reasoning_effort = ${JSON.stringify(effort)}\nmodel_context_window = ${ctx}\nmodel_auto_compact_token_limit = ${compactLimit}\n# Optional: unlock multi-level reasoning for colabone/auto (must be an absolute path)\n# model_catalog_json = "/path/to/.codex/colabone-models.json"\n\n[model_providers.colabone]\nname = "ColabOne"\nbase_url = ${JSON.stringify(base.value)}\nenv_key = "COLABONE_API_KEY"\nwire_api = "responses"\nsupports_websockets = false`;
  }
  if (language.value === "python") {
    return `import os\nfrom openai import OpenAI\n\nclient = OpenAI(\n    base_url=${JSON.stringify(base.value)},\n    api_key=os.environ["COLABONE_API_KEY"],\n)\nreply = client.chat.completions.create(\n    model=${JSON.stringify(id)},\n    messages=[{"role": "user", "content": ${JSON.stringify(prompt)}}],\n    max_tokens=512,\n    stream=True,\n)\nfor chunk in reply:\n    if chunk.choices:\n        print(chunk.choices[0].delta.content or "", end="", flush=True)`;
  }
  const payloadJson = JSON.stringify(
    {
      model: id,
      messages: [{ role: "user", content: prompt }],
      max_tokens: 512,
      stream: true,
    },
    null,
    2,
  );
  return `curl -N ${shSingleQuote(`${base.value}/chat/completions`)} \\\n  -H "Authorization: Bearer $COLABONE_API_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d ${shSingleQuote(payloadJson)}`;
});

const codexCatalogJson = computed(() => {
  const ctx = activeContextTokens.value;
  const compactLimit = codexCompactTokenLimit.value;
  const truncationLimit = Math.min(10000, Math.max(1024, Math.floor(ctx / 4)));
  const codexAllowedEfforts = new Set([
    "none",
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
  ]);
  const profileLevels = (
    activeReasoningProfile.value.supported_reasoning_levels || []
  ).filter((item) => codexAllowedEfforts.has(item.effort));
  const reasoningLevels =
    profileLevels.length > 0
      ? profileLevels
      : [
          { effort: "none", description: "No reasoning" },
          { effort: "low", description: "Light reasoning" },
          { effort: "medium", description: "Balanced reasoning" },
          { effort: "high", description: "Deep reasoning" },
          { effort: "xhigh", description: "Maximum reasoning" },
        ];
  const buildEntry = (
    slug: string,
    displayName: string,
    description: string,
    priority: number,
  ) => ({
    slug,
    display_name: displayName.slice(0, 80),
    description,
    default_reasoning_level: effectiveCodexReasoningEffort.value,
    supported_reasoning_levels: reasoningLevels,
    shell_type: "shell_command",
    visibility: "list",
    supported_in_api: true,
    priority,
    base_instructions: "You are a helpful coding assistant.",
    supports_reasoning_summaries: true,
    default_reasoning_summary: "auto",
    supports_reasoning_effort_updates: true,
    supports_reasoning_summary_parameter: true,
    support_verbosity: false,
    apply_patch_tool_type: "freeform",
    prefer_websockets: false,
    context_window: ctx,
    effective_context_window_percent: 95,
    auto_compact_token_limit: compactLimit,
    truncation_policy: { mode: "tokens", limit: truncationLimit },
    supports_parallel_tool_calls: true,
    experimental_supported_tools: [],
    input_modalities: ["text"],
  });
  const entries = [
    buildEntry(
      COLABONE_AUTO_API_MODEL_ID,
      COLABONE_AUTO_API_MODEL_ID,
      "Auto-routes to active ColabOne model",
      0,
    ),
  ];
  if (
    activeApiModelId.value &&
    activeApiModelId.value.toLowerCase() !== COLABONE_AUTO_API_MODEL_ID
  ) {
    entries.push(
      buildEntry(
        activeApiModelId.value,
        model.value?.name?.trim() || activeApiModelId.value,
        "Active ColabOne model",
        1,
      ),
    );
  }
  return JSON.stringify({ models: entries }, null, 2);
});

function onLanguageChange(val: string | number) {
  language.value =
    val === "python" ? "python" : val === "codex" ? "codex" : "curl";
  if (language.value !== "codex") {
    codexCatalogOpen.value = false;
  }
}

function onCodexCatalogToggle(event: Event) {
  const el = event.currentTarget as HTMLDetailsElement | null;
  codexCatalogOpen.value = Boolean(el?.open);
}

async function act(action: string, payload = {}) {
  if (busy.value) return false;
  busy.value = true;
  try {
    await colabOneCommand(action, payload);
    if (unmounted) return false;
    emit("sync");
    return true;
  } catch (e) {
    if (!unmounted) emit("error", String(e));
    return false;
  } finally {
    if (!unmounted) busy.value = false;
  }
}

async function unloadModel() {
  if ((await act("model.unload")) && !unmounted) {
    modelSwitchStatus.value = "";
    emit("notify", t("api.unloadedToast"), "success");
  }
}

async function redeployLastModel() {
  const item = lastDeployed.value;
  if (
    !item ||
    redeployBusy.value ||
    busy.value ||
    !!props.busy ||
    redeployDisabledReason.value
  ) {
    return;
  }
  const needDownload = !item.model.downloaded;
  if (!needDownload && !canColabOneLoadModel(item.model, props.state)) {
    return;
  }
  redeployBusy.value = true;
  modelSwitchStatus.value = "";
  try {
    const payload: Record<string, unknown> = {
      id: item.model.id,
      context_length: item.options.context_length,
      temperature: item.options.temperature,
      engine: item.options.engine,
      speculative_mode: item.options.speculative_mode,
      kv_cache_mode: item.options.kv_cache_mode,
      parallel_slots: item.options.parallel_slots,
    };
    if (needDownload) payload.load = true;
    await colabOneCommand(
      needDownload ? "model.download" : "model.load",
      payload,
    );
    if (unmounted) return;
    emit("sync");
    emit(
      "notify",
      t(
        needDownload
          ? "models.toastDownloadAndLoad"
          : "models.toastLoadingVram",
      ),
    );
  } catch (e) {
    if (!unmounted) emit("error", String(e));
  } finally {
    if (!unmounted) redeployBusy.value = false;
  }
}

async function cancelRequest(taskId: string) {
  if (!taskId || cancellingRequestIds.value[taskId]) return;
  cancellingRequestIds.value = {
    ...cancellingRequestIds.value,
    [taskId]: true,
  };
  try {
    await colabOneCommand("task.cancel", { id: taskId });
    if (unmounted) return;
    emit("sync");
  } catch (e) {
    if (!unmounted) emit("error", String(e));
  } finally {
    if (!unmounted) {
      const next = { ...cancellingRequestIds.value };
      delete next[taskId];
      cancellingRequestIds.value = next;
    }
  }
}

watch(enabled, (isEnabled) => {
  if (isEnabled) {
    settingsDirty.value = false;
    domain.value = props.state.api_settings?.domain || "";
  }
});
watch(
  () => api.value?.state,
  (next) => {
    if (awaitingApiReady.value && next && next !== "starting") {
      awaitingApiReady.value = false;
      if (next === "ready") {
        emit("notify", t("api.readyNotice"), "success");
      }
    }
  },
);
watch(
  () => props.state.runtime.id,
  () => {
    awaitingApiReady.value = false;
    editingModelId.value = false;
    modelIdDraft.value = "";
    cancellingRequestIds.value = {};
    keySeq += 1;
    revealingKey.value = false;
    key.value = "";
    clearTimeout(keyTimer.value);
    keyTimer.value = undefined;
  },
);

async function start() {
  if (!ready.value) return;
  if ((props.state.runtime.protocol || 0) < 4) {
    await act("runtime.upgrade");
    return;
  }
  if (
    (await act("api.start", {
      mode: "named",
      domain: domain.value.trim(),
      tunnel_token: tunnelToken.value.trim(),
    })) &&
    !unmounted
  ) {
    tunnelToken.value = "";
    tunnelInputRef.value?.hide();
    settingsDirty.value = false;
    if (api.value?.state === "ready") {
      awaitingApiReady.value = false;
      emit("notify", t("api.readyNotice"), "success");
    } else {
      awaitingApiReady.value = true;
      emit("notify", t("api.startingNotice"), "info");
    }
  }
}

async function save() {
  if (
    (await act("api.save", {
      mode: "named",
      domain: domain.value.trim(),
      tunnel_token: tunnelToken.value.trim(),
    })) &&
    !unmounted
  ) {
    tunnelToken.value = "";
    tunnelInputRef.value?.hide();
    settingsDirty.value = false;
    emit("notify", t("api.savedConfigNotice"), "success");
  }
}

async function loadSavedTunnelToken(): Promise<string> {
  const res = await colabOneCommand("api.tunnel_token");
  return typeof res?.token === "string" ? res.token : "";
}

function onTunnelTokenExtracted() {
  emit("notify", t("api.tunnelTokenExtractedToast"), "success");
}

function onTunnelTokenCopied() {
  emit("notify", t("api.tunnelTokenCopiedToast"), "success");
}

watch(
  () => [model.value?.id, isLegacyRemoteModelId.value, ready.value] as const,
  ([, legacy, isReady], prev) => {
    if (!prev || prev[0] !== model.value?.id || legacy || !isReady) {
      editingModelId.value = false;
      modelIdDraft.value = "";
    }
  },
);

function startEditModelId() {
  if (!canEditModelId.value) return;
  modelIdDraft.value = activeApiModelId.value;
  editingModelId.value = true;
}

function onModelIdPressEnter(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  void saveModelId(false);
}

function onModelIdEsc(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  event.stopPropagation();
  cancelEditModelId();
}

function cancelEditModelId() {
  editingModelId.value = false;
  modelIdDraft.value = "";
}

async function saveModelId(reset = false) {
  if (!canEditModelId.value || !model.value || savingModelId.value) return;
  const nextApiId = reset ? "" : modelIdDraft.value.trim();
  if (!reset && !nextApiId) {
    emit("error", t("api.modelIdEmptyError"));
    return;
  }
  savingModelId.value = true;
  try {
    await colabOneCommand("model.set_api_id", {
      id: model.value.id,
      api_id: nextApiId,
    });
    if (unmounted) return;
    editingModelId.value = false;
    modelIdDraft.value = "";
    emit("sync");
    emit(
      "notify",
      reset ? t("api.modelIdResetNotice") : t("api.modelIdSavedNotice"),
      "success",
    );
  } catch (e) {
    if (!unmounted) emit("error", String(e));
  } finally {
    if (!unmounted) savingModelId.value = false;
  }
}

async function copy(
  value: string,
  field:
    | ""
    | "url"
    | "key"
    | "model"
    | "auto"
    | "code"
    | "codexCatalog"
    | "summary" = "",
) {
  const markCopied = () => {
    if (unmounted) return;
    emit("notify", t("common.copied"), "success");
    if (field) {
      copiedField.value = field;
      clearTimeout(copyTimer.value);
      copyTimer.value = setTimeout(() => {
        if (!unmounted && copiedField.value === field) copiedField.value = "";
      }, 1800);
    }
  };
  try {
    await colabOneWriteClipboard(value);
    if (unmounted) return;
    if (isColabOneDesktopRuntime()) {
      await navigator.clipboard?.writeText(value).catch(() => {});
    }
    markCopied();
  } catch {
    if (unmounted) return;
    try {
      await navigator.clipboard.writeText(value);
      markCopied();
    } catch {
      if (!unmounted) emit("error", t("common.copyFailed"));
    }
  }
}

async function copyKey() {
  if (copyingKey.value || busy.value || props.loading) return;
  copyingKey.value = true;
  try {
    const value = await colabOneCommand("api.key");
    if (unmounted) return;
    if (typeof value?.key !== "string" || !value.key) {
      emit("error", t("common.copyFailed"));
      return;
    }
    await copy(value.key, "key");
  } catch (e) {
    if (!unmounted) emit("error", String(e));
  } finally {
    if (!unmounted) copyingKey.value = false;
  }
}

async function openExternalURL(url: string) {
  try {
    await colabOneOpenURL(url);
  } catch (e) {
    if (!unmounted) emit("error", String(e));
  }
}

function clearRevealedKey() {
  keySeq += 1;
  revealingKey.value = false;
  key.value = "";
  clearTimeout(keyTimer.value);
  keyTimer.value = undefined;
}

async function reveal() {
  if (revealingKey.value || busy.value || colabOnePrivacyActive.value) return;
  if (key.value) {
    clearRevealedKey();
    return;
  }
  const seq = ++keySeq;
  revealingKey.value = true;
  try {
    const res = await colabOneCommand("api.key");
    if (unmounted || seq !== keySeq || colabOnePrivacyActive.value || busy.value) return;
    key.value = res.key;
    clearTimeout(keyTimer.value);
    keyTimer.value = setTimeout(() => {
      if (seq === keySeq) key.value = "";
    }, 30000);
  } catch (e) {
    if (!unmounted && seq === keySeq) emit("error", String(e));
  } finally {
    if (!unmounted && seq === keySeq) {
      revealingKey.value = false;
    }
  }
}

watch(
  colabOnePrivacyActive,
  (masked) => {
    if (masked) {
      clearRevealedKey();
    }
  },
  { immediate: true },
);

async function rotate() {
  clearRevealedKey();
  const ok = await act("api.rotate");
  clearRevealedKey();
  if (ok && !unmounted) {
    emit("notify", t("api.rotatedKeyNotice"), "info");
  }
}

onUnmounted(() => {
  unmounted = true;
  keySeq += 1;
  key.value = "";
  clearTimeout(keyTimer.value);
  clearTimeout(copyTimer.value);
});
</script>

<template>
  <div class="co-api-page">
    <header class="co-api-page-header">
      <div class="co-api-header-main">
        <div class="co-api-header-title">
          <h1>{{ t("api.title") }}</h1>
          <ColabOneSkeleton
            v-if="props.loading"
            :width="78"
            :height="22"
            variant="pill"
            inline
          />
          <ATag v-else :color="statusTagColor" class="co-api-status-tag co-sk-reveal">
            <ABadge :status="statusBadgeStatus" />
            <span>{{ status }}</span>
          </ATag>
        </div>
        <p class="co-api-header-sub">
          <ColabOneSkeleton
            v-if="props.loading"
            width="62%"
            :height="14"
            variant="text"
            tone="subtle"
            :delay="60"
          />
          <template v-else>
            {{
              props.state.settings.release_mode === "never"
                ? t("api.subtitleNever")
                : props.state.settings.release_mode === "cu_limit"
                  ? t("api.subtitleCuLimit", {
                      limit: formatColabOneCULimitValue(
                        props.state.settings.release_cu_limit,
                      ),
                    })
                  : t("api.subtitle", {
                      policy: formatIdlePolicyLabel(
                        props.state.settings.idle_minutes,
                      ),
                    })
            }}
          </template>
        </p>
      </div>

      <div class="co-api-header-action">
        <ColabOneSkeleton
          v-if="props.loading"
          :width="112"
          :height="32"
          variant="button"
          :delay="80"
        />
        <ASpace v-else :size="8" wrap>
          <AButton
            v-if="enabled"
            type="primary"
            danger
            :loading="busy"
            :disabled="busy || !!state.operation"
            @click="act('api.stop')"
          >
            <template #icon><PhStop :size="14" weight="fill" /></template>
            {{ t("api.stopService") }}
          </AButton>
          <template v-else>
            <ColabOneTooltip
              :title="
                !ready
                  ? gpuStarting
                    ? t('api.gpuStartingTooltip')
                    : t('api.startGpuFirstTooltip')
                  : ''
              "
            >
              <AButton
                type="primary"
                :loading="busy"
                :disabled="!ready || busy || !!state.operation"
                @click="start"
              >
                <template #icon><PhPlay :size="14" weight="fill" /></template>
                {{
                  ready && (state.runtime.protocol || 0) < 4
                    ? t("api.updateRemoteService")
                    : t("api.startService")
                }}
              </AButton>
            </ColabOneTooltip>
            <AButton
              v-if="!ready"
              :type="gpuStarting ? 'default' : 'primary'"
              @click="emit('device')"
            >
              <template #icon><PhHardDrives :size="15" /></template>
              {{ gpuStarting ? t("api.viewGpuProgress") : t("api.goStartGpu") }}
            </AButton>
          </template>
        </ASpace>
      </div>
    </header>

    <ACard
      class="co-api-model-slot"
      :class="{
        loaded: !props.loading && !!model,
        busy: !props.loading && !!activeModelTask,
        warning: !props.loading && ready && !model && !activeModelTask,
      }"
      :aria-label="t('api.currentModelAria')"
    >
      <div
        v-if="props.loading"
        class="co-api-model-row"
        role="status"
        aria-busy="true"
      >
        <span class="co-sr-only">{{ t("common.loading") }}</span>
        <div class="co-api-model-main">
          <div class="co-api-model-head">
            <ColabOneSkeleton
              :width="18"
              :height="18"
              :radius="5"
              variant="rect"
              tone="subtle"
            />
            <ColabOneSkeleton :width="72" :height="13" variant="text" tone="subtle" :delay="40" />
            <ColabOneSkeleton :width="154" :height="17" variant="text" :delay="75" />
            <ColabOneSkeleton :width="68" :height="22" variant="pill" tone="subtle" :delay="110" />
          </div>
          <div class="co-api-model-sub">
            <ColabOneSkeleton width="58%" :height="13" variant="text" tone="subtle" :delay="130" />
          </div>
        </div>
        <div class="co-api-model-actions">
          <ColabOneSkeleton
            :width="88"
            :height="24"
            variant="button"
            :radius="6"
            tone="subtle"
            :delay="150"
          />
        </div>
      </div>

      <div v-else class="co-api-model-row co-sk-reveal">
        <div class="co-api-model-main">
          <div class="co-api-model-head">
            <ASpin v-if="activeModelTask" size="small" />
            <PhCube
              v-else
              :size="18"
              weight="duotone"
              class="co-api-model-icon"
              aria-hidden="true"
            />
            <span class="co-api-model-eyebrow">{{ t("api.servingModelEyebrow") }}</span>
            <template v-if="model && !activeModelTask">
              <strong class="co-api-model-name">{{ model.name }}</strong>
              <ATag color="success" class="co-api-model-tag">
                <ABadge status="processing" color="#52c41a" />
                <span>{{ t("api.loadedInVram") }}</span>
              </ATag>
              <ATag :bordered="false" class="co-api-model-spec-tag">
                {{ t("api.contextAndTemp", { ctx: activeContextK, temp: activeTemp }) }}
              </ATag>
              <ATag
                v-if="activeQuantTag"
                :bordered="false"
                class="co-api-model-spec-tag co-mono"
              >
                {{ activeQuantTag }}
              </ATag>
              <ATag
                v-if="activeLlmEngineName"
                :color="activeLlmEngineColor"
                :bordered="false"
                class="co-api-model-spec-tag"
              >
                {{ activeLlmEngineName }}
              </ATag>
              <ATag
                v-if="activeLlmEngine?.id === 'sglang'"
                color="geekblue"
                :bordered="false"
                class="co-api-model-spec-tag"
              >
                {{ t("api.engineRadixTag") }}
              </ATag>
              <ATag
                v-if="activeLlmAttnLabel"
                color="geekblue"
                :bordered="false"
                class="co-api-model-spec-tag co-mono"
              >
                {{ activeLlmAttnLabel }}
              </ATag>
              <ATag
                v-if="activeLlmSpecLabel"
                color="gold"
                :bordered="false"
                class="co-api-model-spec-tag"
              >
                {{ activeLlmSpecLabel }}
              </ATag>
              <ATag
                v-if="activeLlmKvLabel"
                :bordered="false"
                class="co-api-model-spec-tag co-mono"
              >
                {{ activeLlmKvLabel }}
              </ATag>
              <ATag
                v-if="activeLlmEngine?.moe_cache_mib && activeLlmEngine.moe_cache_mib > 0"
                color="purple"
                :bordered="false"
                class="co-api-model-spec-tag co-tabular"
              >
                {{ t("api.engineMoeCacheTag", { mib: activeLlmEngine.moe_cache_mib }) }}
              </ATag>
              <ATag
                v-if="activeLlmEngine?.parallel_slots && activeLlmEngine.parallel_slots > 0"
                color="cyan"
                :bordered="false"
                class="co-api-model-spec-tag co-tabular"
              >
                {{ t("api.engineParallelTag", { slots: activeLlmEngine.parallel_slots }) }}
              </ATag>
            </template>
            <template v-else-if="activeModelTask">
              <strong class="co-api-model-name">
                {{
                  activeModelTask.kind === "download"
                    ? activeModelTaskSpec
                      ? t("api.downloadingModel", { name: activeModelTaskSpec.name })
                      : t("api.downloadingModelGeneric")
                    : activeModelTaskSpec
                      ? t("api.loadingModel", { name: activeModelTaskSpec.name })
                      : t("api.loadingModelGeneric")
                }}
              </strong>
              <span
                v-if="
                  activeModelTask.kind === 'download' &&
                  activeModelTask.download?.phase === 'verifying'
                "
                class="co-verify-badge is-compact"
                data-testid="api-model-verify-badge"
              >
                <span class="co-verify-badge-dot" aria-hidden="true" />
                <PhShieldCheck :size="12" weight="fill" aria-hidden="true" />
                <span>{{ t("device.downloadVerifying") }}</span>
              </span>
              <ATag color="processing" class="co-api-model-tag">
                {{
                  activeModelTask.kind === "download"
                    ? `${Math.round((activeModelTask.progress || 0) * 100)}%`
                    : t("api.loadingTag")
                }}
              </ATag>
            </template>
            <template v-else-if="ready">
              <strong class="co-api-model-name">{{ t("api.noModelSelected") }}</strong>
              <ATag color="warning" class="co-api-model-tag">{{ t("api.notLoadedTag") }}</ATag>
            </template>
            <template v-else>
              <strong class="co-api-model-name">{{ t("api.noModelLoaded") }}</strong>
              <ATag
                :color="gpuStarting ? 'processing' : 'default'"
                class="co-api-model-tag"
              >
                {{ gpuStarting ? t("api.gpuStartingTag") : t("api.gpuStoppedTag") }}
              </ATag>
            </template>
          </div>

          <div class="co-api-model-sub">
            <template v-if="model && !activeModelTask">
              <span>{{ t("api.modelIdLabel") }}<code>{{ activeApiModelId }}</code></span>
              <template v-if="state.runtime.gpu">
                <span class="co-sep-dot">·</span>
                <span class="co-tabular">
                  {{
                    t("api.vramUsage", {
                      vram: `${(state.runtime.gpu.used_mib / 1024).toFixed(1)} / ${(state.runtime.gpu.total_mib / 1024).toFixed(0)} GB`,
                    })
                  }}
                </span>
              </template>
              <template v-if="activeLlmEngine?.fallback_reason">
                <span class="co-sep-dot">·</span>
                <ATag color="warning" :bordered="false" class="co-api-model-spec-tag">
                  {{
                    t("api.engineFallbackNotice", {
                      engine: activeLlmEngineName,
                      reason: tb(activeLlmEngine.fallback_reason),
                    })
                  }}
                </ATag>
              </template>
            </template>
            <template v-else-if="activeModelTask">
              <span>
                <ColabOnePrivacyText
                  :text="activeModelTaskSubText"
                  :context="privacyContext"
                />
              </span>
            </template>
            <template v-else-if="lastDeployed">
              <div
                class="co-api-last-deploy-line"
                data-testid="api-last-deploy-summary"
              >
                <span class="co-api-last-deploy-prefix">
                  <PhClockCounterClockwise
                    :size="13"
                    weight="bold"
                    aria-hidden="true"
                  />
                  <span>{{ t("models.lastDeployInlineLabel") }}</span>
                </span>
                <strong class="co-api-last-deploy-name">{{
                  lastDeployed.model.name
                }}</strong>
                <ATag
                  v-if="lastDeployQuantTag"
                  :bordered="false"
                  class="co-api-model-spec-tag co-mono"
                >
                  {{ lastDeployQuantTag }}
                </ATag>
                <ATag
                  v-for="chip in lastDeploySpecChips"
                  :key="chip.key"
                  :color="chip.color"
                  :bordered="false"
                  class="co-api-model-spec-tag"
                  :class="{ 'co-mono': chip.mono }"
                >
                  {{ chip.label }}
                </ATag>
                <ATag
                  v-if="lastDeployGpuLabel"
                  :bordered="false"
                  class="co-api-model-spec-tag co-tabular"
                >
                  {{ t("models.lastDeployGpuTag", { gpu: lastDeployGpuLabel }) }}
                </ATag>
              </div>
            </template>
            <template v-else-if="ready">
              <span>{{ t("api.pickModelHintReady") }}</span>
            </template>
            <template v-else>
              <span>{{ t("api.pickModelHintOffline") }}</span>
            </template>
          </div>
        </div>

        <ASpace :size="8" wrap class="co-api-model-actions">
          <ColabOneTooltip v-if="model" :title="unloadDisabledReason">
            <AButton
              size="small"
              :disabled="
                !ready ||
                !!activeTask ||
                busy ||
                !!props.busy ||
                !!state.operation
              "
              @click="unloadModel"
            >
              {{ t("api.unload") }}
            </AButton>
          </ColabOneTooltip>
          <ColabOneTooltip
            v-if="!model && !activeModelTask && lastDeployed"
            :title="redeployDisabledReason"
          >
            <AButton
              type="primary"
              size="small"
              data-testid="api-redeploy-last-btn"
              :loading="redeployBusy"
              :disabled="
                !!redeployDisabledReason || busy || !!props.busy || redeployBusy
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
          <AButton
            :type="
              ready && !model && !activeModelTask && !lastDeployed
                ? 'primary'
                : 'default'
            "
            :ghost="ready && !model && !activeModelTask && !lastDeployed"
            size="small"
            @click="openModelDrawer"
          >
            <template #icon><PhCube :size="14" weight="duotone" /></template>
            {{
              model
                ? t("api.switchModel")
                : activeModelTask
                  ? t("api.browseModels")
                  : t("api.chooseModel")
            }}
          </AButton>
        </ASpace>
      </div>
      <div v-if="visibleModelSwitchStatus" role="status" aria-live="polite" class="co-api-model-sub">
        <ColabOnePrivacyText
          :text="visibleModelSwitchStatus"
          :context="privacyContext"
        />
      </div>
    </ACard>

    <AAlert
      v-if="api?.error"
      type="error"
      show-icon
      role="alert"
    >
      <template #message>
        <ColabOnePrivacyText :text="tb(api.error)" :context="privacyContext" />
      </template>
    </AAlert>

    <div class="co-api-grid">
      <ACard class="co-api-connection">
        <template #title>
          <span class="co-api-card-title-brand">
            <ColabOneBrandIcon name="cloudflare" :size="17" />
            <span>{{ t("api.connectionCardTitle") }}</span>
          </span>
        </template>
        <div class="co-mode-panel">
          <p class="co-field-help">
            {{ t("api.connectionCardDesc", { stream: "stream=true" }) }}
          </p>

          <div class="co-api-form-grid">
            <div class="co-field-group">
              <label class="co-field-label" for="api-domain">{{ t("api.domainLabel") }}</label>
              <ColabOneTooltip :title="enabled ? t('api.stopService') : ''">
                <ColabOnePrivacyInput
                  id="api-domain"
                  :value="domain"
                  :disabled="enabled || busy"
                  placeholder="api.example.com"
                  @update:value="onDomainUpdate"
                />
              </ColabOneTooltip>
            </div>

            <div class="co-field-group">
              <label class="co-field-label" for="api-tunnel">
                {{ t("api.tunnelTokenLabel") }}
              </label>
              <ColabOneTooltip :title="enabled ? t('api.stopService') : ''">
                <ColabOneSecretInput
                  ref="tunnelInputRef"
                  id="api-tunnel"
                  v-model:value="tunnelToken"
                  :has-saved="!!state.api_settings?.has_token"
                  :disabled="enabled || busy"
                  :placeholder="t('api.tunnelTokenEmptyPlaceholder')"
                  :saved-placeholder="t('api.tunnelTokenSavedPlaceholder')"
                  :load-saved="
                    colabOneRuntimeCapabilities.can_reveal_tunnel_tokens
                      ? loadSavedTunnelToken
                      : undefined
                  "
                  :extract-secret="colabOneExtractTunnelToken"
                  :copyable="true"
                  :copy-label="t('api.copyTunnelTokenTooltip')"
                  @extracted="onTunnelTokenExtracted"
                  @copied="onTunnelTokenCopied"
                  @error="emit('error', $event)"
                />
              </ColabOneTooltip>
            </div>
          </div>

          <div v-if="!enabled" class="co-config-actions">
            <AButton
              :loading="busy"
              :disabled="busy"
              @click="save"
            >
              <template #icon><PhFloppyDisk :size="15" /></template>
              {{ t("api.saveConfig") }}
            </AButton>
          </div>

          <details class="co-api-guide">
            <summary>{{ t("api.guideSummary") }}</summary>
            <ol>
              <li>
                {{ t("api.guideStep1") }}
                <AButton
                  type="link"
                  size="small"
                  class="co-inline-link co-inline-link-btn"
                  @click="openExternalURL('https://one.dash.cloudflare.com/')"
                >
                  <ColabOneBrandIcon name="cloudflare" :size="13" />
                  {{ t("api.openDashboard") }}
                  <PhArrowSquareOut :size="13" />
                </AButton>
              </li>
              <li>
                {{ t("api.guideStep2Prefix") }}
                <code>http://127.0.0.1:7861</code>
              </li>
              <li>
                {{ t("api.guideStep3") }}
              </li>
            </ol>
            <p class="co-field-help">
              {{ t("api.guideNote") }}
            </p>
          </details>
        </div>

        <ADivider class="co-section-divider" />

        <div class="co-api-access">
          <div class="co-section-subhead">
            <h3>{{ t("api.credentialsHeading") }}</h3>
            <ColabOneSkeleton
              v-if="props.loading"
              :width="66"
              :height="20"
              variant="tag"
            />
            <ATag v-else-if="api?.state === 'ready'" color="success">{{ t("api.credPublicReady") }}</ATag>
            <ATag
              v-else-if="api?.state === 'starting' || api?.state === 'reconnecting'"
              color="processing"
            >
              {{ status }}
            </ATag>
            <ATag v-else-if="key" color="blue">{{ t("api.credKeyVisible") }}</ATag>
            <ATag v-else color="default">{{ t("api.credOff") }}</ATag>
          </div>

          <div class="co-cred-field">
            <span class="co-field-label">Base URL</span>
            <div class="co-api-copy-row">
              <span
                v-if="props.loading || ((api?.state === 'starting' || api?.state === 'reconnecting') && !api?.url)"
                class="co-api-code-sk"
                role="status"
                aria-busy="true"
              >
                <ColabOneSkeleton
                  :width="props.loading ? '70%' : '64%'"
                  :height="14"
                  variant="text"
                  :tone="props.loading ? 'default' : 'accent'"
                />
                <span class="co-sr-only">{{ props.loading ? t("common.loading") : status }}</span>
              </span>
              <code v-else class="co-sk-reveal" data-testid="api-base-url">
                <ColabOnePrivacyText v-if="api?.url" :text="base" kind="url" />
                <template v-else>{{ t("api.urlPlaceholder") }}</template>
              </code>
              <ColabOneTooltip
                :title="
                  !api?.url || api.state !== 'ready'
                    ? t('api.urlPlaceholder')
                    : copiedField === 'url'
                      ? t('common.copied')
                      : t('api.copyUrlTooltip')
                "
              >
                <AButton
                  size="small"
                  :aria-label="t('api.copyUrlTooltip')"
                  :disabled="!api?.url || api.state !== 'ready'"
                  @click="copy(base, 'url')"
                >
                  <template #icon>
                    <PhCheck v-if="copiedField === 'url'" :size="14" />
                    <PhCopy v-else :size="14" />
                  </template>
                  {{ copiedField === "url" ? t("common.copied") : t("common.copy") }}
                </AButton>
              </ColabOneTooltip>
            </div>
          </div>

          <div class="co-cred-field">
            <span class="co-field-label">API Key</span>
            <div class="co-api-copy-row">
              <span
                v-if="props.loading || revealingKey"
                class="co-api-code-sk"
                role="status"
                aria-busy="true"
              >
                <ColabOneSkeleton
                  :width="revealingKey ? 220 : 176"
                  :height="14"
                  variant="text"
                  :tone="revealingKey ? 'accent' : 'default'"
                  :delay="props.loading ? 50 : 0"
                />
                <span class="co-sr-only">{{ t("common.loading") }}</span>
              </span>
              <code v-else :class="{ 'co-sk-reveal': !!key }">{{ key || "••••••••••••••••••••••••" }}</code>
              <ASpace :size="6" class="co-cred-actions">
                <ColabOneTooltip
                  :title="
                    colabOnePrivacyActive
                      ? t('privacy.secretLockedTooltip')
                      : key
                        ? t('api.hideKeyTooltip')
                        : t('api.showKeyTooltip')
                  "
                  :disabled="(props.loading || revealingKey || busy) && !colabOnePrivacyActive"
                >
                  <span class="co-inline-tooltip-wrap">
                    <AButton
                      size="small"
                      :disabled="props.loading || revealingKey || busy || colabOnePrivacyActive"
                      :aria-label="
                        colabOnePrivacyActive
                          ? t('privacy.secretLockedTooltip')
                          : key
                            ? t('api.hideKeyAria')
                            : t('api.showKeyAria')
                      "
                      @click="reveal"
                    >
                      <template #icon>
                        <PhEye v-if="key && !colabOnePrivacyActive" :size="14" />
                        <PhEyeSlash v-else :size="14" />
                      </template>
                    </AButton>
                  </span>
                </ColabOneTooltip>

                <AButton
                  size="small"
                  :loading="copyingKey"
                  :disabled="props.loading || copyingKey || busy"
                  :aria-label="t('api.copyKeyAria')"
                  @click="copyKey"
                >
                  <template #icon>
                    <PhCheck v-if="copiedField === 'key'" :size="14" />
                    <PhCopy v-else :size="14" />
                  </template>
                  {{ copiedField === "key" ? t("common.copied") : t("common.copy") }}
                </AButton>

                <APopconfirm
                  placement="topRight"
                  :title="t('api.rotateConfirmTitle')"
                  :description="t('api.rotateConfirmDesc')"
                  :ok-text="t('api.rotateConfirmOk')"
                  :cancel-text="t('common.cancel')"
                  :ok-button-props="{ danger: true }"
                  :disabled="busy || props.loading"
                  @confirm="rotate"
                >
                  <AButton danger size="small" :disabled="busy || props.loading">
                    <template #icon><PhArrowsClockwise :size="14" /></template>
                    {{ t("api.rotateBtn") }}
                  </AButton>
                </APopconfirm>
              </ASpace>
            </div>
          </div>

          <div class="co-cred-field">
            <span class="co-field-label">{{ t("api.currentModelIdLabel") }}</span>
            <div v-if="editingModelId && model" class="co-api-copy-row co-api-model-edit-row">
              <AInput
                v-model:value="modelIdDraft"
                size="small"
                class="co-api-model-id-input co-mono"
                :disabled="savingModelId"
                :placeholder="t('api.editModelIdPlaceholder')"
                :aria-label="t('api.editModelIdAria')"
                autocomplete="off"
                spellcheck="false"
                @press-enter="onModelIdPressEnter"
                @keydown.esc="onModelIdEsc"
              />
              <ASpace :size="6" class="co-cred-actions">
                <AButton
                  type="primary"
                  size="small"
                  :loading="savingModelId"
                  @click="saveModelId(false)"
                >
                  <template #icon><PhCheck :size="14" /></template>
                  {{ t("common.save") }}
                </AButton>
                <ColabOneTooltip :title="t('api.resetModelIdTooltip')">
                  <AButton
                    size="small"
                    :disabled="savingModelId"
                    :aria-label="t('api.resetModelIdAria')"
                    @click="saveModelId(true)"
                  >
                    <template #icon><PhArrowCounterClockwise :size="14" /></template>
                  </AButton>
                </ColabOneTooltip>
                <AButton
                  size="small"
                  :disabled="savingModelId"
                  :aria-label="t('common.cancel')"
                  @click="cancelEditModelId"
                >
                  <template #icon><PhX :size="14" /></template>
                </AButton>
              </ASpace>
            </div>
            <div v-else class="co-api-copy-row">
              <span
                v-if="props.loading"
                class="co-api-code-sk"
                aria-hidden="true"
              >
                <ColabOneSkeleton
                  width="54%"
                  :height="14"
                  variant="text"
                  tone="subtle"
                  :delay="100"
                />
              </span>
              <code v-else>{{ activeApiModelId || t("api.modelIdEmpty") }}</code>
              <ASpace :size="6" class="co-cred-actions">
                <ColabOneTooltip
                  :title="
                    isLegacyRemoteModelId
                      ? t('api.editModelIdUpgradeTooltip')
                      : t('api.editModelIdTooltip')
                  "
                  :disabled="!model || props.loading"
                >
                  <AButton
                    size="small"
                    :aria-label="t('api.editModelIdAria')"
                    :disabled="!canEditModelId"
                    @click="startEditModelId"
                  >
                    <template #icon><PhPencilSimple :size="14" /></template>
                  </AButton>
                </ColabOneTooltip>
                <AButton
                  size="small"
                  :aria-label="t('api.copyModelIdAria')"
                  :disabled="!model"
                  @click="copy(activeApiModelId, 'model')"
                >
                  <template #icon>
                    <PhCheck v-if="copiedField === 'model'" :size="14" />
                    <PhCopy v-else :size="14" />
                  </template>
                  {{ copiedField === "model" ? t("common.copied") : t("common.copy") }}
                </AButton>
              </ASpace>
            </div>
            <p
              v-if="isLegacyRemoteModelId && model?.pending_api_id"
              class="co-field-help co-model-alias-help"
            >
              {{ t("api.modelIdLegacyHintPrefix") }}
              <code>{{ model.pending_api_id }}</code>{{ t("api.modelIdLegacyHintSuffix") }}
            </p>
            <p
              v-else-if="model && !isLegacyRemoteModelId"
              class="co-field-help co-model-alias-help"
            >
              <span>{{ t("api.modelIdAutoAliasPrefix") }}</span>
              <button
                type="button"
                class="co-inline-code-copy"
                :title="t('api.copyAutoAliasTooltip')"
                @click="copy(COLABONE_AUTO_API_MODEL_ID, 'auto')"
              >
                <code>{{ COLABONE_AUTO_API_MODEL_ID }}</code>
                <PhCheck v-if="copiedField === 'auto'" :size="12" />
                <PhCopy v-else :size="12" />
              </button>
              <span>{{ t("api.modelIdAutoAliasSuffix") }}</span>
            </p>
          </div>

          <p class="co-field-help co-key-help">
            <PhKey :size="14" />
            <span>
              {{ t("api.credentialsFootPrefix") }}
              <code>Authorization: Bearer</code>{{ t("api.credentialsFootSuffix") }}
            </span>
          </p>

          <ADivider class="co-section-divider" />

          <section class="co-compaction-section" :aria-label="t('api.compactionTitle')">
            <div class="co-compaction-head">
              <span class="co-compaction-title">
                <PhSlidersHorizontal :size="14" weight="duotone" />
                <span>{{ t("api.compactionTitle") }}</span>
              </span>
              <span
                v-if="compactionStats && compactionStats.total > 0"
                class="co-compaction-stats-pill co-tabular"
              >
                {{
                  t("api.compactionStatsBadge", {
                    count: compactionStats.total,
                    hits: compactionStats.cache_hits,
                    saved: formatTokenCount(compactionStats.saved_tokens_total),
                  })
                }}
              </span>
            </div>

            <ASegmented
              size="small"
              block
              :value="compactionMode"
              :options="compactionModeOptions"
              :disabled="props.loading || savingCompactionPolicy"
              :aria-label="t('api.compactionModeAria')"
              @change="onCompactionModeChange"
            />

            <p class="co-field-help co-compaction-desc">
              {{ compactionModeDescription }}
            </p>

            <div v-if="compactionMode !== 'off'" class="co-compaction-slider-row">
              <div class="co-compaction-slider-head">
                <span class="co-field-label">{{ t("api.compactionTriggerLabel") }}</span>
                <span class="co-compaction-trigger-value co-mono">
                  {{
                    t("api.compactionTriggerEstimate", {
                      pct: compactionTriggerPct,
                      budget: formatTokenCount(compactionTriggerEstimatedTokens),
                      ctx: formatTokenCount(activeContextTokens),
                    })
                  }}
                </span>
              </div>
              <ASlider
                :value="compactionTriggerPct"
                :min="55"
                :max="90"
                :step="5"
                :disabled="props.loading"
                :tooltip-open="false"
                :aria-label="t('api.compactionTriggerAria')"
                @change="onCompactionTriggerChange"
                @after-change="onCompactionTriggerAfterChange"
              />
            </div>

            <p class="co-field-help co-compaction-header-hint">
              {{ t("api.compactionHeaderHintPrefix") }}
              <code>X-ColabOne-Auto-Compact</code>{{ t("api.compactionHeaderHintSuffix") }}
            </p>
            <p
              v-if="ready && !supportsCompactionV2"
              class="co-field-help co-compaction-legacy-hint"
            >
              {{ t("api.compactionLegacyHint") }}
            </p>
          </section>

          <ADivider class="co-section-divider" />

          <section class="co-reasoning-section" :aria-label="t('api.reasoningTitle')">
            <div class="co-reasoning-head">
              <span class="co-reasoning-title">
                <PhBrain :size="14" weight="duotone" />
                <span>{{ t("api.reasoningTitle") }}</span>
              </span>
              <div class="co-reasoning-badges">
                <span class="co-reasoning-profile-pill">
                  {{ reasoningProfileBadge }}
                </span>
                <span
                  v-if="reasoningDefaultEffort !== 'auto'"
                  class="co-compaction-stats-pill"
                >
                  {{
                    reasoningOverrideClient
                      ? t("api.reasoningBadgeOverride")
                      : t("api.reasoningBadgeFallback")
                  }}
                </span>
              </div>
            </div>

            <ASegmented
              class="co-reasoning-segmented"
              size="small"
              block
              :value="reasoningSegmentedValue"
              :options="reasoningEffortOptions"
              :disabled="props.loading || savingReasoningPolicy"
              :aria-label="t('api.reasoningModeAria')"
              @change="onReasoningEffortChange"
            />

            <div
              v-if="showReasoningCustomPanel"
              class="co-reasoning-custom-panel"
            >
              <div
                v-if="activeReasoningProfile.supports_numeric"
                class="co-reasoning-slider-block"
              >
                <div class="co-compaction-slider-head">
                  <span class="co-field-label">{{
                    t("api.reasoningCustomSliderLabel")
                  }}</span>
                  <span class="co-compaction-slider-val co-mono">
                    {{ reasoningSliderDraft }}
                  </span>
                </div>
                <ASlider
                  :value="reasoningSliderDraft"
                  :min="COLABONE_REASONING_NUMERIC_MIN"
                  :max="COLABONE_REASONING_NUMERIC_MAX"
                  :step="1"
                  :disabled="props.loading || savingReasoningPolicy"
                  :tooltip-open="false"
                  :aria-label="t('api.reasoningCustomSliderAria')"
                  @change="onReasoningSliderChange"
                  @after-change="onReasoningSliderAfterChange"
                />
              </div>

              <div class="co-reasoning-input-row">
                <AInput
                  v-model:value="reasoningCustomDraft"
                  size="small"
                  class="co-mono"
                  :maxlength="32"
                  :disabled="props.loading || savingReasoningPolicy"
                  :placeholder="t('api.reasoningCustomPlaceholder')"
                  :aria-label="t('api.reasoningCustomInputAria')"
                  @input="
                    reasoningCustomDirty = true;
                    reasoningCustomError = '';
                  "
                  @press-enter="onReasoningCustomPressEnter"
                />
                <AButton
                  size="small"
                  type="primary"
                  :loading="savingReasoningPolicy"
                  :disabled="props.loading || !reasoningCustomDraft.trim()"
                  @click="applyCustomReasoningEffort"
                >
                  {{ t("api.reasoningCustomApply") }}
                </AButton>
              </div>

              <div class="co-reasoning-chips">
                <button
                  v-for="chip in reasoningQuickChips"
                  :key="chip"
                  type="button"
                  class="co-reasoning-chip co-mono"
                  :class="{ 'is-active': reasoningDefaultEffort === chip }"
                  :disabled="props.loading || savingReasoningPolicy"
                  @click="onReasoningQuickChipClick(chip)"
                >
                  {{ chip }}
                </button>
              </div>

              <p
                v-if="reasoningCustomError"
                class="co-field-help co-reasoning-custom-error"
              >
                {{ reasoningCustomError }}
              </p>
            </div>

            <p
              v-if="reasoningWirePreview.kind === 'fixed_on_notice'"
              class="co-field-help co-reasoning-wire-hint"
            >
              {{ t("api.reasoningWireFixedOn") }}
            </p>
            <p
              v-else-if="reasoningWirePreview.kind === 'none_native_notice'"
              class="co-field-help co-reasoning-wire-hint"
            >
              {{ t("api.reasoningWireNoneNative") }}
            </p>
            <p
              v-else-if="reasoningWirePreview.wireExpr"
              class="co-field-help co-reasoning-wire-hint"
            >
              <span>{{
                reasoningWirePreview.kind === "off"
                  ? t("api.reasoningWireOff")
                  : reasoningWirePreview.kind === "binary_on"
                    ? t("api.reasoningWireBinaryOn")
                    : reasoningWirePreview.kind === "tier_mapped" ||
                        reasoningWirePreview.kind === "numeric_mapped"
                      ? t("api.reasoningWireRemapped")
                      : t("api.reasoningWireApplied")
              }}</span>
              <code>{{ reasoningWirePreview.wireExpr }}</code>
            </p>

            <p class="co-field-help co-reasoning-desc">
              {{ reasoningModeDescription }}
            </p>

            <div
              v-if="reasoningDefaultEffort !== 'auto'"
              class="co-reasoning-override-row"
            >
              <div class="co-reasoning-override-copy">
                <span class="co-field-label">{{ t("api.reasoningOverrideLabel") }}</span>
                <span class="co-reasoning-override-hint">{{
                  t("api.reasoningOverrideHint")
                }}</span>
              </div>
              <ASwitch
                size="small"
                :checked="reasoningOverrideClient"
                :disabled="props.loading || savingReasoningPolicy"
                :aria-label="t('api.reasoningOverrideAria')"
                @change="onReasoningOverrideChange"
              />
            </div>

            <p
              v-if="ready && !supportsReasoningPolicy"
              class="co-field-help co-compaction-legacy-hint"
            >
              {{ t("api.reasoningLegacyHint") }}
            </p>
            <p
              v-else-if="showReasoningLegacyV2Hint"
              class="co-field-help co-compaction-legacy-hint"
            >
              {{ t("api.reasoningLegacyV2Hint", { mapped: reasoningLegacyV2Mapped }) }}
            </p>
          </section>
        </div>
      </ACard>

      <ACard :title="t('api.examplesCardTitle')" class="co-api-examples">
        <template #extra>
          <ATag color="green" class="co-stream-tag">{{ t("api.sseStreamTag") }}</ATag>
        </template>

        <div v-if="props.loading" class="co-api-stats-grid" aria-hidden="true">
          <div v-for="idx in 5" :key="idx" class="co-stat-tile co-stat-tile-sk">
            <ColabOneSkeleton
              :width="48"
              :height="12"
              variant="text"
              tone="subtle"
              :delay="(idx - 1) * 55"
            />
            <ColabOneSkeleton
              :width="44"
              :height="26"
              variant="metric"
              :delay="(idx - 1) * 55 + 45"
            />
          </div>
        </div>
        <div v-else class="co-api-stats-grid co-sk-reveal">
          <div class="co-stat-tile">
            <AStatistic :title="t('api.statTotalRequests')" :value="api?.requests || 0" />
          </div>
          <div class="co-stat-tile">
            <AStatistic
              :title="t('api.statActive')"
              :value="api?.active || 0"
              :suffix="speedSummary.maxParallel > 1 ? `/${speedSummary.maxParallel}` : undefined"
              :value-style="
                (api?.active || 0) > 0 ? { color: 'var(--co-accent)' } : undefined
              "
            />
          </div>
          <div class="co-stat-tile">
            <AStatistic
              :title="t('api.statQueued')"
              :value="speedSummary.queuedCount"
              :value-style="
                speedSummary.queuedCount > 0
                  ? { color: 'var(--co-warning-text, #d48806)' }
                  : undefined
              "
            />
          </div>
          <div class="co-stat-tile">
            <AStatistic :title="t('api.statCompleted')" :value="api?.completed || 0" />
          </div>
          <div class="co-stat-tile">
            <AStatistic
              :title="t('api.statFailed')"
              :value="api?.failed || 0"
              :value-style="
                (api?.failed || 0) > 0
                  ? { color: 'var(--co-danger-text)' }
                  : undefined
              "
            />
          </div>
        </div>

        <!-- Per-Request External API Token Speed Telemetry -->
        <section
          class="co-api-speed-section"
          :aria-label="t('api.speedSectionAria')"
        >
          <div class="co-api-speed-summary">
            <div v-if="props.loading" class="co-api-speed-summary-top" aria-hidden="true">
              <div class="co-api-speed-summary-left">
                <PhSpeedometer
                  :size="16"
                  weight="duotone"
                  class="co-api-speed-icon"
                />
                <ColabOneSkeleton :width="56" :height="13" variant="text" tone="subtle" />
                <ColabOneSkeleton :width="96" :height="16" variant="text" :delay="65" />
              </div>
              <div class="co-api-speed-summary-right">
                <ColabOneSkeleton :width="72" :height="13" variant="text" tone="subtle" :delay="110" />
              </div>
            </div>
            <div v-else class="co-api-speed-summary-top co-sk-reveal">
              <div class="co-api-speed-summary-left">
                <PhSpeedometer
                  :size="16"
                  weight="duotone"
                  class="co-api-speed-icon"
                />
                <span class="co-api-speed-label">
                  {{
                    speedSummary.live && speedSummary.activeCount > 1 && speedSummary.aggregateTps
                      ? t("api.speedAggregate")
                      : speedSummary.live
                        ? t("api.speedLive")
                        : t("api.speedRecent")
                  }}
                </span>
                <strong
                  class="co-api-speed-value co-mono"
                  :class="{ 'is-live': speedSummary.live }"
                >
                  {{
                    speedSummary.live && speedSummary.activeCount > 1 && speedSummary.aggregateTps
                      ? formatTokenSpeed(speedSummary.aggregateTps, speedSummary.aggregateEstimated)
                      : speedSummary.latestTps
                        ? formatTokenSpeed(
                            speedSummary.latestTps,
                            speedSummary.latestEstimated,
                          )
                        : "-- tokens/s"
                  }}
                </strong>
              </div>
              <div class="co-api-speed-summary-right">
                <span
                  v-if="speedSummary.live && speedSummary.activeCount > 1"
                  class="co-api-speed-avg co-mono"
                >
                  {{
                    t("api.speedConcurrentStreams", {
                      active: speedSummary.activeCount,
                      max: speedSummary.maxParallel,
                    })
                  }}
                </span>
                <span
                  v-else-if="
                    speedSummary.avgTps &&
                    speedSummary.completedWithSpeedCount >= 2
                  "
                  class="co-api-speed-avg co-mono"
                >
                  {{ t("api.speedAvg", { speed: formatTokenSpeed(speedSummary.avgTps) }) }}
                </span>
                <span class="co-api-speed-count co-tabular">
                  {{
                    recentRequests.length
                      ? t("api.speedRecentCount", { count: recentRequests.length })
                      : enabled
                        ? t("api.speedWaiting")
                        : t("api.speedEmpty")
                  }}
                </span>
              </div>
            </div>
          </div>

          <div
            v-if="recentRequests.length"
            class="co-api-request-list"
            role="list"
          >
            <article
              v-for="req in recentRequests"
              :key="`${req.id || req.seq}-${req.started_at}`"
              class="co-api-request-row"
              :class="`is-${req.state}`"
              role="listitem"
            >
              <div class="co-api-request-top">
                <div class="co-api-request-ident">
                  <span class="co-api-request-seq co-mono">#{{ req.seq }}</span>
                  <ATag
                    :color="
                      req.state === 'queued'
                        ? 'orange'
                        : req.state === 'running'
                          ? 'processing'
                          : req.state === 'completed'
                            ? 'success'
                            : req.state === 'failed'
                              ? 'error'
                              : 'default'
                    "
                    :bordered="false"
                    class="co-api-request-tag"
                  >
                    <ABadge
                      v-if="req.state === 'running'"
                      status="processing"
                      class="co-api-request-dot"
                    />
                    <span>
                      {{
                        req.state === "queued" && req.queue_position && req.queue_position > 0
                          ? t("api.stateQueuedPos", { pos: req.queue_position })
                          : requestStateLabel(req.state)
                      }}
                    </span>
                  </ATag>
                  <ATag :bordered="false" class="co-api-request-tag">
                    {{ requestKindLabel(req.kind) }}
                  </ATag>
                  <ATag
                    v-if="req.stream"
                    color="blue"
                    :bordered="false"
                    class="co-api-request-tag"
                  >
                    {{ t("api.reqStreamingTag") }}
                  </ATag>
                  <ColabOneTooltip
                    v-if="req.compacted"
                    :title="
                      (req.original_prompt_tokens &&
                      requestCompactedAfterTokens(req) != null &&
                      req.original_prompt_tokens > requestCompactedAfterTokens(req)!
                        ? t('api.reqCompactedTooltip', {
                            before: formatTokenCount(req.original_prompt_tokens),
                            after: formatTokenCount(requestCompactedAfterTokens(req)!),
                          })
                        : t('api.reqCompactedGenericTooltip')) +
                      (req.has_compaction_detail && req.id
                        ? ' · ' + t('api.compactionViewDetailHint')
                        : '')
                    "
                  >
                    <button
                      v-if="req.has_compaction_detail && req.id"
                      type="button"
                      class="co-api-compaction-tag-btn"
                      :aria-label="t('api.compactionViewDetailHint')"
                      @click="openCompactionDetail(req)"
                    >
                      <ATag
                        color="purple"
                        :bordered="false"
                        class="co-api-request-tag is-interactive"
                      >
                        {{ compactionStageLabel(req.compaction_stage) }}
                      </ATag>
                    </button>
                    <ATag
                      v-else
                      color="purple"
                      :bordered="false"
                      class="co-api-request-tag"
                    >
                      {{ compactionStageLabel(req.compaction_stage) }}
                    </ATag>
                  </ColabOneTooltip>
                  <time class="co-api-request-time co-mono">
                    {{ formatRequestClock(req.started_at) }}
                  </time>
                </div>

                <div class="co-api-request-right">
                  <ColabOneTooltip
                    :title="
                      req.estimated
                        ? t('api.reqEstimatedTooltip')
                        : req.prompt_tokens_per_second
                          ? t('api.reqPrefillTooltip', {
                              speed: formatTokenSpeed(req.prompt_tokens_per_second),
                            })
                          : t('api.reqSpeedTooltip')
                    "
                  >
                    <span
                      class="co-api-request-tps co-mono"
                      :class="{
                        'is-live': req.state === 'running',
                        'is-empty':
                          !req.tokens_per_second || req.tokens_per_second <= 0,
                      }"
                    >
                      <template
                        v-if="req.tokens_per_second && req.tokens_per_second > 0"
                      >
                        <span class="co-sk-reveal">{{
                          formatTokenSpeed(
                            req.tokens_per_second,
                            !!req.estimated,
                          )
                        }}</span>
                      </template>
                      <span
                        v-else-if="req.state === 'queued'"
                        class="co-api-tps-pending"
                      >
                        <span class="co-api-tps-shimmer">{{
                          t("api.reqWaitingQueue")
                        }}</span>
                      </span>
                      <span
                        v-else-if="req.state === 'running'"
                        class="co-api-tps-pending"
                      >
                        <span class="co-api-tps-shimmer">{{
                          t("api.reqWaitingFirstToken")
                        }}</span>
                      </span>
                      <template v-else>—</template>
                    </span>
                  </ColabOneTooltip>
                  <AButton
                    v-if="(req.state === 'running' || req.state === 'queued') && req.id"
                    danger
                    size="small"
                    class="co-api-request-cancel"
                    :loading="!!cancellingRequestIds[req.id]"
                    :disabled="
                      busy ||
                      !!props.busy ||
                      !!state.operation ||
                      !!cancellingRequestIds[req.id]
                    "
                    :aria-label="t('api.cancelRequestAria', { seq: req.seq })"
                    @click="cancelRequest(req.id)"
                  >
                    {{ t("common.cancel") }}
                  </AButton>
                </div>
              </div>

              <div class="co-api-request-meta co-tabular">
                <span v-if="req.state !== 'queued' && req.completion_tokens != null">
                  {{
                    t("api.reqOutputTokens", {
                      count: formatTokenCount(req.completion_tokens),
                    })
                  }}
                </span>
                <span
                  v-if="
                    req.compacted &&
                    req.original_prompt_tokens != null &&
                    req.original_prompt_tokens > 0 &&
                    requestCompactedAfterTokens(req) != null &&
                    req.original_prompt_tokens > requestCompactedAfterTokens(req)!
                  "
                >
                  {{
                    t("api.reqInputCompacted", {
                      before: formatTokenCount(req.original_prompt_tokens),
                      after: formatTokenCount(requestCompactedAfterTokens(req)!),
                    })
                  }}
                </span>
                <span v-else-if="req.prompt_tokens != null && req.prompt_tokens > 0">
                  {{
                    t("api.reqInputTokens", {
                      count: formatTokenCount(req.prompt_tokens),
                    })
                  }}
                </span>
                <span
                  v-if="
                    req.compacted &&
                    req.compaction_duration_ms != null &&
                    req.compaction_duration_ms >= 0
                  "
                >
                  {{
                    t("api.compactionDurationChip", {
                      duration: formatDurationMs(req.compaction_duration_ms),
                    })
                  }}
                </span>
                <span v-if="req.queue_wait_ms && req.queue_wait_ms > 0">
                  {{
                    t("api.reqQueueWait", {
                      duration: formatDurationMs(req.queue_wait_ms),
                    })
                  }}
                </span>
                <span v-if="req.ttft_ms != null">
                  {{
                    t("api.reqTtft", {
                      duration: formatDurationMs(req.ttft_ms),
                    })
                  }}
                </span>
                <span v-if="req.state !== 'queued'">{{
                  t("api.reqDuration", {
                    duration: formatDurationMs(req.duration_ms),
                  })
                }}</span>
                <span
                  v-if="
                    req.prompt_tokens_per_second &&
                    req.prompt_tokens_per_second > 0
                  "
                >
                  {{
                    t("api.reqPrefill", {
                      speed: formatTokenSpeed(req.prompt_tokens_per_second),
                    })
                  }}
                </span>
                <span
                  v-if="req.state === 'failed' && req.error"
                  class="co-api-request-error"
                >
                  <ColabOnePrivacyText
                    :text="tb(req.error)"
                    :context="privacyContext"
                  />
                </span>
              </div>
            </article>
          </div>
          <p v-else-if="enabled" class="co-api-request-empty-hint">
            {{ t("api.reqReadyEmpty") }}
          </p>
        </section>

        <ADivider class="co-section-divider" />

        <div class="co-example-toolbar">
          <ASegmented
            size="small"
            :value="language"
            :options="languageOptions"
            :aria-label="t('api.codeLanguageAria')"
            @change="onLanguageChange"
          >
            <template #label="{ title, payload }">
              <span class="co-api-lang-opt">
                <ColabOneBrandIcon
                  v-if="payload?.brand"
                  :name="payload.brand"
                  :size="13"
                />
                <span>{{ payload?.label || title }}</span>
              </span>
            </template>
          </ASegmented>
          <AButton size="small" @click="copy(code, 'code')">
            <template #icon>
              <PhCheck v-if="copiedField === 'code'" :size="14" />
              <PhCopy v-else :size="14" />
            </template>
            {{ copiedField === "code" ? t("common.copied") : t("api.copyCode") }}
          </AButton>
        </div>

        <p v-if="language === 'codex'" class="co-field-help co-example-help">
          {{ t("api.codexHintPrefix") }} <code>COLABONE_API_KEY</code>{{ t("api.codexHintMid") }}
          <code>~/.codex/config.toml</code>{{ t("api.codexHintMid2") }}
          <code>/compact</code>{{ t("api.codexHintSuffix") }}
        </p>
        <p v-else class="co-field-help co-example-help">
          {{ t("api.sdkHintPrefix") }} <code>COLABONE_API_KEY</code>{{ t("api.sdkHintSuffix") }}
        </p>

        <div
          v-if="props.loading"
          class="co-api-code-block co-api-code-skeleton"
          aria-hidden="true"
        >
          <ColabOneSkeleton width="58%" :height="13" variant="text" />
          <ColabOneSkeleton width="84%" :height="13" variant="text" tone="subtle" :delay="55" />
          <ColabOneSkeleton width="72%" :height="13" variant="text" tone="subtle" :delay="110" />
          <ColabOneSkeleton width="90%" :height="13" variant="text" :delay="165" />
          <ColabOneSkeleton width="46%" :height="13" variant="text" tone="subtle" :delay="220" />
        </div>
        <ColabOneCodeBlock
          v-else
          :code="code"
          :language="language"
          :privacy-mask="colabOnePrivacyActive"
          :privacy-context="privacyContext"
          max-height="330px"
          class="co-api-code-block co-sk-reveal"
        />

        <details
          v-if="language === 'codex' && !props.loading"
          class="co-api-guide co-codex-catalog-guide"
          :open="codexCatalogOpen"
          @toggle="onCodexCatalogToggle"
        >
          <summary>{{ t("api.codexCatalogSummary") }}</summary>
          <template v-if="codexCatalogOpen">
            <p class="co-field-help co-codex-catalog-help">
              {{ t("api.codexCatalogDescPrefix") }}
              <code>{{ COLABONE_AUTO_API_MODEL_ID }}</code>{{ t("api.codexCatalogDescMid") }}
              <code>~/.codex/colabone-models.json</code>{{ t("api.codexCatalogDescMid2") }}
              <code>model_catalog_json</code>{{ t("api.codexCatalogDescSuffix") }}
            </p>
            <div class="co-codex-catalog-bar">
              <code>~/.codex/colabone-models.json</code>
              <AButton
                size="small"
                @click="copy(codexCatalogJson, 'codexCatalog')"
              >
                <template #icon>
                  <PhCheck v-if="copiedField === 'codexCatalog'" :size="14" />
                  <PhCopy v-else :size="14" />
                </template>
                {{
                  copiedField === "codexCatalog"
                    ? t("common.copied")
                    : t("api.copyCodexCatalog")
                }}
              </AButton>
            </div>
            <ColabOneCodeBlock
              :code="codexCatalogJson"
              language="json"
              max-height="240px"
              class="co-api-code-block"
            />
          </template>
        </details>

        <p class="co-field-help">
          {{ t("api.compatSummary") }}
        </p>

        <details class="co-api-guide">
          <summary>{{ t("api.endpointsSummary") }}</summary>
          <ul>
            <li>
              <code>GET /v1/models</code> / <code>GET /v1/models/{id}</code>{{ t("api.endpointModelsDesc") }}
            </li>
            <li>
              <code>POST /v1/responses</code>{{ t("api.endpointResponsesDesc") }}
            </li>
            <li>
              <code>POST /v1/responses/compact</code>{{ t("api.endpointCompactDesc") }}
            </li>
            <li>
              <code>POST /v1/chat/completions</code>{{ t("api.endpointChatDesc") }}
            </li>
            <li>
              <code>POST /v1/messages</code> / <code>POST /v1/messages/count_tokens</code>{{ t("api.endpointMessagesDesc") }}
            </li>
          </ul>
          <p class="co-field-help">
            {{ t("api.endpointFootNote") }}
          </p>
        </details>
      </ACard>
    </div>

    <AModal
      v-model:open="compactionDetailOpen"
      centered
      :footer="null"
      :width="680"
      :title="
        t('api.compactionDetailTitle', {
          seq: compactionDetail?.seq || compactionDetailReq?.seq || 0,
        })
      "
      class="co-compaction-detail-modal"
    >
      <div v-if="compactionDetailLoading" class="co-compaction-detail-loading">
        <ASpin />
        <span>{{ t("api.compactionDetailLoading") }}</span>
      </div>
      <AAlert
        v-else-if="compactionDetailError"
        type="error"
        show-icon
        :message="compactionDetailError"
      />
      <div v-else-if="compactionDetail" class="co-compaction-detail-body">
        <div class="co-compaction-kpi-grid co-tabular">
          <div class="co-compaction-kpi">
            <span class="co-compaction-kpi-label">{{
              t("api.compactionDetailMetricRatio")
            }}</span>
            <strong class="co-compaction-kpi-val co-mono">
              {{
                t("api.reqInputCompacted", {
                  before: formatTokenCount(compactionDetail.original_tokens),
                  after: formatTokenCount(compactionDetail.compacted_tokens),
                })
              }}
            </strong>
            <span class="co-compaction-kpi-sub">
              {{
                t("api.compactionDetailMetricSaved", {
                  pct: Number(compactionDetail.saved_pct ?? 0).toFixed(1),
                  saved: formatTokenCount(compactionDetail.saved_tokens),
                })
              }}
            </span>
          </div>

          <div class="co-compaction-kpi">
            <span class="co-compaction-kpi-label">{{
              t("api.compactionDetailMetricStage")
            }}</span>
            <strong class="co-compaction-kpi-val">
              {{ compactionStageLabel(compactionDetail.stage) }}
            </strong>
            <span class="co-compaction-kpi-sub">
              {{ compactionTriggerLabel(compactionDetail.trigger) }}
              <template v-if="compactionDetail.header_override">
                · {{ t("api.compactionDetailHeaderOverride") }}
              </template>
            </span>
          </div>

          <div class="co-compaction-kpi">
            <span class="co-compaction-kpi-label">{{
              t("api.compactionDetailMetricCache")
            }}</span>
            <strong class="co-compaction-kpi-val">
              {{
                compactionDetail.cache_hit
                  ? t("api.compactionDetailCacheHit")
                  : t("api.compactionDetailCacheMiss")
              }}
            </strong>
            <span
              v-if="compactionDetail.chunks_count > 0"
              class="co-compaction-kpi-sub"
            >
              {{
                t("api.compactionDetailChunks", {
                  count: compactionDetail.chunks_count,
                })
              }}
            </span>
          </div>

          <div class="co-compaction-kpi">
            <span class="co-compaction-kpi-label">{{
              t("api.compactionDetailMetricDuration")
            }}</span>
            <strong class="co-compaction-kpi-val co-mono">
              {{
                compactionDetail.duration_ms != null
                  ? formatDurationMs(compactionDetail.duration_ms)
                  : "--"
              }}
            </strong>
            <span class="co-compaction-kpi-sub co-mono">
              ctx {{ formatTokenCount(compactionDetail.context_length) }}
            </span>
          </div>
        </div>

        <AAlert
          v-if="colabOnePrivacyActive"
          type="info"
          show-icon
          :message="t('api.compactionDetailPrivacyNotice')"
          class="co-compaction-privacy-alert"
        />

        <ATabs v-else v-model:activeKey="compactionDetailTab" size="small">
          <ATabPane key="summary" :tab="t('api.compactionDetailTabSummary')">
            <div class="co-compaction-summary-toolbar">
              <AButton
                v-if="compactionDetail.summary_text"
                size="small"
                @click="copy(compactionDetail.summary_text, 'summary')"
              >
                <template #icon>
                  <PhCheck v-if="copiedField === 'summary'" :size="14" />
                  <PhCopy v-else :size="14" />
                </template>
                {{
                  copiedField === "summary"
                    ? t("common.copied")
                    : t("api.compactionDetailCopySummary")
                }}
              </AButton>
            </div>
            <div v-if="compactionParsedSections.length" class="co-compaction-sections">
              <div
                v-for="(sec, sIdx) in compactionParsedSections"
                :key="sIdx"
                class="co-compaction-section-card"
              >
                <h4 v-if="sec.heading" class="co-compaction-section-heading">
                  {{ sec.heading }}
                </h4>
                <pre class="co-compaction-section-pre">{{ sec.body }}</pre>
              </div>
            </div>
            <p v-else class="co-field-help">
              {{ t("api.compactionDetailEmptySummary") }}
            </p>
          </ATabPane>

          <ATabPane key="outline" :tab="t('api.compactionDetailTabOutline')">
            <div v-if="compactionDetail.before_outline" class="co-compaction-outline">
              <p class="co-field-help co-compaction-outline-meta">
                {{
                  t("api.compactionDetailOutlineStats", {
                    messages: compactionDetail.before_outline.total_messages,
                    groups: compactionDetail.before_outline.total_groups,
                    summarized: compactionDetail.before_outline.summarized_groups,
                    retained: compactionDetail.before_outline.retained_recent_groups,
                    tools: compactionDetail.before_outline.tool_calls_count,
                  })
                }}
              </p>

              <div
                v-if="compactionDetail.before_outline.pruned_tools?.length"
                class="co-compaction-outline-block"
              >
                <h4 class="co-compaction-subhead">
                  {{
                    t("api.compactionDetailPrunedToolsTitle", {
                      count: compactionDetail.before_outline.pruned_tools.length,
                    })
                  }}
                </h4>
                <div class="co-compaction-outline-list">
                  <div
                    v-for="(pt, pIdx) in compactionDetail.before_outline.pruned_tools"
                    :key="pIdx"
                    class="co-compaction-outline-item"
                  >
                    <div class="co-compaction-outline-item-top">
                      <code class="co-mono">{{ pt.name }}</code>
                      <span class="co-mono co-compaction-outline-tok">
                        {{
                          t("api.reqInputCompacted", {
                            before: formatTokenCount(pt.orig_tokens),
                            after: formatTokenCount(pt.pruned_tokens),
                          })
                        }}
                      </span>
                    </div>
                    <p v-if="pt.preview" class="co-compaction-outline-preview">
                      {{ pt.preview }}
                    </p>
                  </div>
                </div>
              </div>

              <div
                v-if="compactionDetail.before_outline.segments?.length"
                class="co-compaction-outline-block"
              >
                <h4 class="co-compaction-subhead">
                  {{ t("api.compactionDetailSegmentsTitle") }}
                </h4>
                <div class="co-compaction-outline-list">
                  <div
                    v-for="seg in compactionDetail.before_outline.segments"
                    :key="`${seg.index}-${seg.role}`"
                    class="co-compaction-outline-item"
                  >
                    <div class="co-compaction-outline-item-top">
                      <span class="co-compaction-outline-ident">
                        <span class="co-mono">#{{ seg.index }}</span>
                        <ATag :bordered="false" class="co-api-request-tag">
                          {{ seg.role }}
                        </ATag>
                        <ATag
                          :color="compactionDispositionColor(seg.disposition)"
                          :bordered="false"
                          class="co-api-request-tag"
                        >
                          {{ compactionDispositionLabel(seg.disposition) }}
                        </ATag>
                      </span>
                      <span class="co-mono co-compaction-outline-tok">
                        ~{{ formatTokenCount(seg.tokens) }}
                      </span>
                    </div>
                    <p v-if="seg.preview" class="co-compaction-outline-preview">
                      {{ seg.preview }}
                    </p>
                  </div>
                </div>
              </div>
            </div>
            <p v-else class="co-field-help">
              {{ t("api.compactionDetailEmptyOutline") }}
            </p>
          </ATabPane>
        </ATabs>
      </div>
    </AModal>

    <ModelDrawer
      @model-status="(message) => (modelSwitchStatus = message)"
      v-model:open="drawerOpen"
      :state="props.state"
      :busy="props.busy"
      :loading="props.loading"
      @device="emit('device')"
      @comfyui="emit('comfyui')"
      @sync="emit('sync')"
      @notify="(msg, kind) => emit('notify', msg, kind)"
      @error="(msg) => emit('error', msg)"
    />
  </div>
</template>

<style scoped>
.co-api-page {
  width: 100%;
  max-width: var(--co-container-max);
  margin: 0 auto;
  padding: 16px var(--co-container-pad) 32px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.co-api-page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.co-api-header-main {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  flex: 1 1 280px;
}

.co-api-header-title {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.co-api-header-title h1 {
  margin: 0;
  font-size: 24px;
  font-weight: 700;
  line-height: 1.28;
  letter-spacing: -0.025em;
  color: var(--co-text);
}

.co-api-header-sub {
  margin: 0;
  min-height: 21px;
  display: flex;
  align-items: center;
  font-size: 13.5px;
  line-height: 1.55;
  color: var(--co-muted);
}

.co-api-header-action {
  flex-shrink: 0;
}

.co-api-status-tag,
.co-api-model-tag,
.co-api-model-spec-tag {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border-radius: 9999px;
  margin-inline-end: 0;
}

/* Elevated Service Model Card */
.co-api-model-slot {
  border-radius: 16px;
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}

.co-api-model-slot :deep(.ant-card-body) {
  padding: 14px 18px;
}

.co-api-model-slot.loaded {
  border-color: var(--co-success-border);
}

.co-api-model-slot.busy {
  border-color: var(--co-accent);
}

.co-api-model-slot.warning {
  border-color: var(--co-warning-border);
}

.co-api-model-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px 16px;
  flex-wrap: wrap;
}

.co-api-model-main {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  flex: 1 1 260px;
}

.co-api-model-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-api-model-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-api-model-slot.loaded .co-api-model-icon {
  color: var(--co-success-text);
}

.co-api-model-eyebrow {
  font-size: 13px;
  font-weight: 500;
  color: var(--co-muted);
}

.co-api-model-name {
  font-size: 15px;
  font-weight: 600;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-api-model-sub {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 13px;
  line-height: 1.5;
  color: var(--co-secondary-text);
}

.co-api-model-sub code {
  font-family: var(--co-font-mono);
  font-size: 12px;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-api-model-actions {
  flex-shrink: 0;
}

.co-api-last-deploy-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-api-last-deploy-prefix {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-accent-strong);
  white-space: nowrap;
}

.co-api-last-deploy-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-api-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 18px;
  align-items: stretch;
}

.co-api-connection,
.co-api-examples {
  min-width: 0;
  border-radius: 16px;
  display: flex;
  flex-direction: column;
}

.co-api-connection :deep(.ant-card-body),
.co-api-examples :deep(.ant-card-body) {
  flex: 1;
  display: flex;
  flex-direction: column;
}

.co-mode-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-api-form-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
}

@media (min-width: 1440px) {
  .co-api-form-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.co-field-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-field-label {
  font-size: 13px;
  font-weight: 500;
  color: var(--co-secondary-text);
}

.co-field-help {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--co-muted);
}

.co-field-help code,
.co-api-guide code {
  font-family: var(--co-font-mono);
  font-size: 12px;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--co-subtle);
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-config-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 2px;
}

.co-section-divider {
  margin: 12px 0;
}

.co-section-subhead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  row-gap: 6px;
  margin-bottom: 10px;
}

.co-section-subhead h3 {
  margin: 0;
  min-width: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--co-text);
}

.co-section-subhead :deep(.ant-tag) {
  flex-shrink: 0;
  white-space: nowrap;
  word-break: normal;
  overflow-wrap: normal;
  height: 22px;
  border-radius: var(--co-radius-pill);
}

.co-api-access {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-cred-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-api-copy-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 42px;
  padding: 6px 8px 6px 14px;
  border: 1px solid var(--co-border-secondary);
  border-radius: 12px;
  background: var(--co-subtle);
  flex-wrap: wrap;
}

.co-api-copy-row code {
  flex: 1;
  min-width: 140px;
  font-family: var(--co-font-mono);
  font-size: 13px;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-api-code-sk {
  flex: 1;
  min-width: 140px;
  display: inline-flex;
  align-items: center;
  min-height: 20px;
}

.co-stat-tile-sk {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 4px;
  padding-bottom: 4px;
}

.co-api-tps-pending {
  display: inline-flex;
  align-items: center;
  font-family: var(--co-font-sans);
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0.01em;
  line-height: 1.3;
}

.co-api-tps-shimmer {
  display: inline-block;
  color: var(--co-shimmer-text-base);
}

@supports ((-webkit-background-clip: text) or (background-clip: text)) {
  .co-api-tps-shimmer {
    background-image: linear-gradient(
      90deg,
      var(--co-shimmer-text-base) 0%,
      var(--co-shimmer-text-base) 26%,
      var(--co-shimmer-text-mid) 44%,
      var(--co-shimmer-text-peak) 50%,
      var(--co-shimmer-text-mid) 56%,
      var(--co-shimmer-text-base) 74%,
      var(--co-shimmer-text-base) 100%
    );
    background-size: 200% 100%;
    background-repeat: repeat-x;
    background-position: 200% 0;
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
    animation: co-text-shimmer 2.1s linear infinite;
  }
}

:root[data-motion="reduce"] .co-api-tps-shimmer {
  animation: none;
  background-image: none;
  -webkit-text-fill-color: currentColor;
}

.co-api-code-skeleton {
  display: flex;
  flex-direction: column;
  gap: 9px;
  min-height: 122px;
  padding: 14px 16px;
  border: 1px solid var(--co-code-border);
  border-radius: 12px;
  background: var(--co-code-bg);
  box-shadow: var(--co-code-shadow);
  --co-skeleton-base: rgba(255, 255, 255, 0.095);
  --co-skeleton-base-subtle: rgba(255, 255, 255, 0.052);
  --co-skeleton-sheen: rgba(255, 255, 255, 0.145);
  --co-skeleton-sheen-soft: rgba(255, 255, 255, 0.065);
}

.co-cred-actions {
  flex-shrink: 0;
}

.co-api-model-edit-row {
  padding-left: 8px;
}

.co-api-model-id-input {
  flex: 1;
  min-width: 150px;
}

.co-model-alias-help {
  display: block;
  margin-top: 2px;
}

.co-inline-code-copy {
  display: inline-flex;
  align-items: center;
  vertical-align: middle;
  gap: 4px;
  margin: 0 3px;
  padding: 1px 6px;
  border: 1px solid var(--co-border-secondary);
  border-radius: 6px;
  background: var(--co-subtle);
  color: var(--co-text);
  font: inherit;
  cursor: pointer;
  transition: border-color 0.15s ease, color 0.15s ease, background 0.15s ease;
}

.co-inline-code-copy:hover {
  border-color: var(--co-accent);
  color: var(--co-accent);
}

.co-inline-code-copy:focus-visible {
  outline: 2px solid var(--co-focus-ring);
  outline-offset: 1px;
  border-color: var(--co-accent);
}

.co-field-help .co-inline-code-copy code {
  font-family: var(--co-font-mono);
  font-size: 12px;
  padding: 0;
  background: transparent;
  color: inherit;
}

.co-key-help {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin-top: 2px;
}

.co-key-help svg {
  flex-shrink: 0;
  margin-top: 3px;
}

.co-api-stats-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 0;
}

.co-stat-tile {
  padding: 2px 12px;
  font-variant-numeric: tabular-nums;
}

.co-stat-tile:first-child {
  padding-left: 0;
}

.co-stat-tile + .co-stat-tile {
  border-left: 1px solid var(--co-border-secondary);
}

.co-stat-tile :deep(.ant-statistic-title) {
  font-size: 12px;
  margin-bottom: 2px;
}

.co-stat-tile :deep(.ant-statistic-content) {
  font-family: var(--co-font-mono);
  font-size: 22px;
  font-weight: 700;
  line-height: 1.25;
}

.co-stat-tile :deep(.ant-statistic-content-suffix) {
  font-size: 13px;
  font-weight: 500;
  color: var(--co-muted);
  margin-left: 1px;
}

.co-api-speed-section {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--co-border-secondary);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-api-speed-summary {
  padding: 10px 12px;
  border-radius: 12px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
}

.co-api-speed-summary-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px 10px;
  flex-wrap: wrap;
}

.co-api-speed-summary-left {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  white-space: nowrap;
}

.co-api-speed-summary-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  white-space: nowrap;
}

.co-api-speed-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-api-speed-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--co-secondary-text);
}

.co-api-speed-value {
  font-size: 15px;
  font-weight: 650;
  color: var(--co-text);
}

.co-api-speed-value.is-live {
  color: var(--co-accent);
}

.co-api-speed-avg {
  font-size: 12px;
  color: var(--co-secondary-text);
  padding: 1px 6px;
  border-radius: 4px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
}

.co-api-speed-count {
  font-size: 12px;
  color: var(--co-muted);
}

.co-api-request-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 224px;
  overflow-y: auto;
  padding-right: 2px;
}

.co-api-request-row {
  flex-shrink: 0;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.co-api-request-row.is-running {
  border-color: var(--co-accent);
}

.co-api-request-row.is-failed {
  border-color: var(--co-danger-border);
  background: var(--co-danger-bg);
}

.co-api-request-row.is-failed :deep(.ant-tag-error),
.co-api-request-row.is-failed :deep(.ant-tag-error.ant-tag-borderless) {
  background: var(--co-surface);
  border-color: var(--co-danger-border);
}

.co-api-request-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  row-gap: 6px;
  flex-wrap: wrap;
}

.co-api-request-ident {
  display: flex;
  align-items: center;
  gap: 4px 6px;
  flex-wrap: wrap;
  min-width: 0;
  flex: 1 1 200px;
}

.co-api-request-seq {
  font-size: 12px;
  font-weight: 600;
  color: var(--co-secondary-text);
}

.co-api-request-tag {
  margin-inline-end: 0;
  font-size: 11px;
  height: 22px;
  min-height: 22px;
  line-height: 20px;
  padding: 0 7px;
  border-radius: var(--co-radius-pill);
  white-space: nowrap;
  word-break: normal;
  overflow-wrap: normal;
  flex-shrink: 0;
}

.co-api-request-dot {
  line-height: 1;
}

.co-api-request-time {
  font-size: 12px;
  color: var(--co-muted);
}

.co-api-request-right {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  margin-inline-start: auto;
}

.co-api-request-cancel {
  height: 22px;
  padding-inline: 8px;
  font-size: 11.5px;
  line-height: 20px;
  border-radius: 6px;
}

.co-api-request-tps {
  font-size: 13px;
  font-weight: 650;
  color: var(--co-accent-strong);
  white-space: nowrap;
  flex-shrink: 0;
}

.co-api-request-tps.is-live {
  color: var(--co-accent);
}

.co-api-request-tps.is-empty {
  color: var(--co-muted);
  font-weight: 500;
}

.co-api-request-meta {
  display: flex;
  align-items: center;
  gap: 6px 10px;
  flex-wrap: wrap;
  min-width: 0;
  font-size: 12px;
  color: var(--co-secondary-text);
}

.co-api-request-error {
  color: var(--co-danger-text);
  min-width: 0;
  max-width: 100%;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.co-api-request-empty-hint {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--co-muted);
}

.co-stream-tag {
  border-radius: 9999px;
  margin-inline-end: 0;
  font-family: var(--co-font-mono);
  font-size: 12px;
}

.co-example-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.co-example-help {
  margin-bottom: 8px;
}

.co-api-code-block {
  margin: 0 0 10px;
}

.co-api-guide {
  margin-top: 8px;
  font-size: 13px;
  line-height: 1.7;
  color: var(--co-secondary-text);
}

.co-api-guide summary {
  cursor: pointer;
  font-weight: 500;
  color: var(--co-secondary-text);
  user-select: none;
}

.co-api-guide ol,
.co-api-guide ul {
  margin: 8px 0;
  padding-left: 20px;
}

.co-api-guide li {
  margin: 6px 0;
}

.co-codex-catalog-guide {
  margin-bottom: 10px;
}

.co-codex-catalog-help {
  margin: 8px 0;
}

.co-codex-catalog-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}

@media (max-width: 1020px) {
  .co-api-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 680px) {
  .co-api-page {
    padding: 12px var(--co-container-pad) 24px;
    gap: 12px;
  }

  .co-api-page-header {
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
  }

  .co-api-header-main {
    flex: none;
    width: 100%;
  }

  .co-api-header-title h1 {
    font-size: 20px;
  }

  .co-api-header-sub {
    font-size: 13px;
    min-height: 0;
  }

  .co-api-header-action {
    width: 100%;
  }

  .co-api-model-slot :deep(.ant-card-body) {
    padding: 12px 14px;
  }

  .co-api-model-row {
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
  }

  .co-api-model-main {
    flex: none;
    width: 100%;
  }

  .co-api-model-actions {
    width: 100%;
  }

  .co-api-grid {
    gap: 12px;
  }

  .co-api-stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px 0;
  }

  .co-stat-tile:nth-child(odd) {
    padding-left: 0;
    border-left: none;
  }

  .co-api-copy-row {
    padding: 8px 10px;
    gap: 8px;
  }

  .co-api-copy-row code {
    min-width: 0;
    flex: 1 1 100%;
    font-size: 12.5px;
  }

  .co-api-code-sk {
    min-width: 0;
    flex: 1 1 100%;
  }

  .co-cred-actions {
    width: 100%;
    justify-content: flex-end;
  }

  .co-api-copy-row > :last-child:not(code):not(.co-api-code-sk) {
    margin-left: auto;
  }

  .co-api-examples :deep(.ant-card-head-title) {
    flex: 1 1 auto;
    white-space: normal;
    line-height: 1.3;
  }

  .co-api-examples :deep(.ant-card-extra) {
    margin-inline-start: auto;
  }

  .co-api-speed-summary-left,
  .co-api-speed-summary-right {
    white-space: normal;
    flex-wrap: wrap;
  }
}

@media (max-width: 640px) {
  .co-sep-dot {
    display: none;
  }

  .co-api-model-sub {
    column-gap: 10px;
  }
}

.co-api-card-title-brand,
.co-api-lang-opt {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.co-compaction-section,
.co-reasoning-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-compaction-head,
.co-reasoning-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-compaction-title,
.co-reasoning-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
}

.co-compaction-stats-pill {
  font-size: 11.5px;
  color: var(--co-muted);
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
  border-radius: 999px;
  padding: 2px 9px;
}

.co-compaction-desc,
.co-reasoning-desc {
  margin: 0;
  line-height: 1.5;
}

.co-reasoning-badges {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-reasoning-profile-pill {
  font-size: 11px;
  font-weight: 500;
  color: var(--co-accent);
  background: color-mix(in srgb, var(--co-accent) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--co-accent) 28%, transparent);
  border-radius: 999px;
  padding: 2px 8px;
}

.co-reasoning-segmented :deep(.ant-segmented-item-label) {
  padding-inline: 6px;
  font-size: 12px;
}

.co-reasoning-custom-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 9px 10px;
  border-radius: var(--co-radius-md);
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
}

.co-reasoning-slider-block {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-reasoning-input-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.co-reasoning-chips {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}

.co-reasoning-chip {
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-muted);
  border-radius: 999px;
  padding: 1px 8px;
  font-size: 11.5px;
  line-height: 1.6;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    color 0.15s ease,
    background-color 0.15s ease;
}

.co-reasoning-chip:hover:not(:disabled) {
  border-color: var(--co-accent);
  color: var(--co-text);
}

.co-reasoning-chip.is-active {
  border-color: var(--co-accent);
  color: var(--co-accent);
  background: color-mix(in srgb, var(--co-accent) 14%, transparent);
  font-weight: 600;
}

.co-reasoning-chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.co-reasoning-custom-error {
  margin: 0;
  color: var(--co-danger-text);
  font-size: 11.5px;
}

.co-reasoning-wire-hint {
  margin: 0;
  line-height: 1.45;
  font-size: 12px;
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}

.co-reasoning-wire-hint code {
  font-size: 11.5px;
  padding: 1px 6px;
  border-radius: 5px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
  color: var(--co-text);
}

.co-reasoning-override-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 10px;
  border-radius: var(--co-radius-md);
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
}

.co-reasoning-override-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.co-reasoning-override-hint {
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-compaction-slider-row {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 10px 4px;
  border-radius: var(--co-radius-md);
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
}

.co-compaction-slider-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-compaction-trigger-value {
  font-size: 12px;
  color: var(--co-text);
}

.co-compaction-header-hint,
.co-compaction-legacy-hint {
  margin: 0;
  font-size: 12px;
}

.co-compaction-legacy-hint {
  color: var(--co-warning-text, var(--co-muted));
}

.co-api-compaction-tag-btn {
  display: inline-flex;
  align-items: center;
  padding: 0;
  margin: 0;
  border: none;
  background: transparent;
  cursor: pointer;
}

.co-api-request-tag.is-interactive {
  cursor: pointer;
  transition: opacity 0.15s ease;
}

.co-api-compaction-tag-btn:hover .co-api-request-tag.is-interactive {
  opacity: 0.82;
}

.co-compaction-detail-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 28px 12px;
  color: var(--co-muted);
}

.co-compaction-detail-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.co-compaction-kpi-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.co-compaction-kpi {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px 12px;
  border-radius: var(--co-radius-md);
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
}

.co-compaction-kpi-label {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-compaction-kpi-val {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
  word-break: break-word;
}

.co-compaction-kpi-sub {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-compaction-summary-toolbar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 8px;
}

.co-compaction-sections {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 360px;
  overflow-y: auto;
  padding-right: 2px;
}

.co-compaction-section-card {
  padding: 10px 12px;
  border-radius: var(--co-radius-md);
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
}

.co-compaction-section-heading {
  margin: 0 0 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-compaction-section-pre {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: var(--co-font-mono, monospace);
  font-size: 12px;
  line-height: 1.5;
  color: var(--co-text);
}

.co-compaction-outline {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: 380px;
  overflow-y: auto;
  padding-right: 2px;
}

.co-compaction-outline-meta {
  margin: 0;
}

.co-compaction-subhead {
  margin: 0 0 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-compaction-outline-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-compaction-outline-item {
  padding: 8px 10px;
  border-radius: var(--co-radius-sm, 6px);
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.co-compaction-outline-item-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-compaction-outline-ident {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.co-compaction-outline-tok {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-compaction-outline-preview {
  margin: 0;
  font-size: 12px;
  color: var(--co-muted);
  word-break: break-word;
}

.co-compaction-privacy-alert {
  margin-top: 2px;
}
</style>
