<script setup lang="ts">
import {
  computed,
  onMounted,
  onUnmounted,
  ref,
  shallowRef,
  watch,
} from "vue";
import {
  Button as AButton,
  Card as ACard,
  ConfigProvider as AConfigProvider,
  Popconfirm as APopconfirm,
  Progress as AProgress,
  Select as ASelect,
  SelectOption as ASelectOption,
  Spin as ASpin,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowsClockwise,
  PhBellRinging,
  PhCheckCircle,
  PhCpu,
  PhHourglassMedium,
  PhImage,
  PhKey,
  PhLinkBreak,
  PhMoon,
  PhPauseCircle,
  PhPlay,
  PhQueue,
  PhSparkle,
  PhStop,
  PhSun,
  PhWarningCircle,
  PhWifiSlash,
} from "@phosphor-icons/vue";
import rawAppIcon from "../../console/resources/icon.svg?raw";
import ColabOneAIProviderModal from "./ColabOneAIProviderModal.vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import ColabOneGuestNotificationsModal from "./ColabOneGuestNotificationsModal.vue";
import {
  createColabOneBrowserNotificationManager,
  createColabOneBrowserNotifyTracker,
} from "./colabOneBrowserNotifications";
import { colabOneAntdWave } from "./colabOneMotion";
import { normalizeColabOneNotificationSettings } from "./colabOneNotifications";
import { COLABONE_STORAGE_KEYS } from "./storage";
import { resolveColabOneGpuBrand } from "./colabOneBrandIcons";
import ColabOneSelectTooltipHost from "./ColabOneSelectTooltipHost.vue";
import ColabOneToastHost from "./ColabOneToastHost.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import ComfyPanel from "./ComfyPanel.vue";
import LanguageSwitcher from "./LanguageSwitcher.vue";
import {
  COLABONE_SHARE_AUTH_REQUIRED_EVENT,
  colabOneCommand,
  colabOneSnapshotRaw,
  colabOneWorkflowShareCapabilities,
  colabOneWorkflowShareId,
  colabOneWorkflowShareMode,
  colabOneWorkflowShareSessionExpired,
  fetchColabOneWorkflowShareCapabilities,
  isColabOneWorkflowSharePath,
  resetColabOneWorkflowShareSnapshotCache,
  type ColabOneWorkflowShareCapabilities,
} from "./api";
import {
  colabOneReportWorkflowSharePresence,
  normalizeColabOneWorkflowShareGPUMode,
  type ColabOneWorkflowShareGPUMode,
} from "./colabOneWorkflowShare";
import {
  createColabOneSharePresenceTracker,
  type ColabOneShareGuestActivity,
} from "./colabOneSharePresence";
import {
  colabOneEffectiveAppearance,
  setColabOneAppearance,
  type ColabOneAppearance,
} from "./appearance";
import {
  friendlyErrorMessage,
  isTransientIpcError,
  stripColabOneErrorPrefixes,
} from "./billing";
import {
  COLABONE_HIDDEN_POLL_MS,
  COLABONE_WEB_VISIBLE_POLL_MS,
  createColabOneVisibilityPoller,
} from "./colabOnePoller";
import { buildColabOneTheme } from "./colabOneTheme";
import {
  COLABONE_DRAWER_TOAST_TOP_FALLBACK_PX,
  createColabOneToastManager,
  resolveColabOneToastHorizontalBounds,
  type ColabOneToastKind,
} from "./colabOneToast";
import { buildColabOneStudioWorkflowEntries } from "./comfyui";
import { groupColabOneOutputs } from "./colabOneOutputGallery";
import {
  createColabOneCompletionBannerTracker,
  formatColabOneCompletionClockTime,
  type ColabOneCompletedWorkflowRecord,
} from "./colabOneWorkflowCompletionBanner";
import { resolveColabOneWorkflowQueueView } from "./colabOneWorkflowQueue";
import {
  colabOneAntdLocale,
  colabOneLocaleCode,
  t,
} from "./i18n";
import { translateColabOneBackendText } from "./i18n/backendMessages";
import { createColabOneSnapshot, type ColabOneSnapshot } from "./types";

const appIcon = rawAppIcon.replace(
  'viewBox="0 0 1254 1254"',
  'viewBox="120 120 1014 1014"',
);

const colabOneTheme = computed(() =>
  buildColabOneTheme(colabOneEffectiveAppearance.value, colabOneLocaleCode.value),
);

const snapshot = shallowRef<ColabOneSnapshot>(createColabOneSnapshot());
const hasSnapshot = ref(false);
const capabilities = ref<ColabOneWorkflowShareCapabilities | null>(null);
const initialLoading = ref(true);
const checkingSession = ref(false);
const retryingConnection = ref(false);
const sessionExpired = ref(false);
const pollFailures = ref(0);
const connectionLost = computed(() => pollFailures.value >= 2);
const activeShareId = computed(() =>
  (snapshot.value.share?.id || colabOneWorkflowShareId.value || "").trim(),
);
const clockNow = ref(Date.now());
const snapshotAt = ref(Date.now());

const headerRef = ref<HTMLElement | null>(null);
const viewportWidth = ref(
  typeof window !== "undefined" ? window.innerWidth : 1280,
);
const toastTopOffsetPx = ref(72);
const drawerToastTopOffsetPx = ref(COLABONE_DRAWER_TOAST_TOP_FALLBACK_PX);
const comfyDrawerState = ref<{
  open: boolean;
  width: number;
  rootSelector: string;
}>({ open: false, width: 0, rootSelector: "" });

const comfyPanelRef = ref<{
  openOutputsDrawer: () => void;
  closeOutputsDrawer: () => void;
  openCompletedOutput: (target?: ColabOneCompletedWorkflowRecord | null) => void;
  outputsCount: number;
  unreadOutputsCount: number;
  hasActiveRun: boolean;
} | null>(null);

const toastManager = createColabOneToastManager({ maxVisible: 2 });

let stopped = false;
let snapshotSeq = 0;
let appliedSnapshotSeq = 0;
let lastSnapshotRaw: string | null = null;
let capabilitiesFetchInFlight = false;
let clockTimer: ReturnType<typeof setInterval> | null = null;
let headerResizeObserver: ResizeObserver | null = null;
let drawerHeaderMeasureFrame: number | null = null;

function normalizeGuestShareSnapshot(
  raw: Record<string, unknown>,
): ColabOneSnapshot {
  const base = createColabOneSnapshot();
  const rawRuntime =
    raw.runtime &&
    typeof raw.runtime === "object" &&
    !Array.isArray(raw.runtime)
      ? (raw.runtime as Record<string, unknown>)
      : {};
  const rawGpu =
    rawRuntime.gpu &&
    typeof rawRuntime.gpu === "object" &&
    !Array.isArray(rawRuntime.gpu)
      ? (rawRuntime.gpu as Record<string, unknown>)
      : null;
  const rawIdle =
    rawRuntime.idle &&
    typeof rawRuntime.idle === "object" &&
    !Array.isArray(rawRuntime.idle)
      ? (rawRuntime.idle as Record<string, unknown>)
      : null;

  const runtime: ColabOneSnapshot["runtime"] = {
    ...base.runtime,
    ...(rawRuntime as Partial<ColabOneSnapshot["runtime"]>),
    state:
      typeof rawRuntime.state === "string" && rawRuntime.state.trim()
        ? rawRuntime.state
        : base.runtime.state,
    ...(rawGpu
      ? {
          gpu: {
            name: typeof rawGpu.name === "string" ? rawGpu.name : "",
            total_mib:
              typeof rawGpu.total_mib === "number" &&
              Number.isFinite(rawGpu.total_mib)
                ? rawGpu.total_mib
                : 0,
            used_mib:
              typeof rawGpu.used_mib === "number" &&
              Number.isFinite(rawGpu.used_mib)
                ? rawGpu.used_mib
                : 0,
            ...(rawGpu.util_percent !== undefined
              ? { util_percent: rawGpu.util_percent as number | null }
              : {}),
            ...(rawGpu.temp_c !== undefined
              ? { temp_c: rawGpu.temp_c as number | null }
              : {}),
            ...(rawGpu.power_w !== undefined
              ? { power_w: rawGpu.power_w as number | null }
              : {}),
            ...(rawGpu.power_limit_w !== undefined
              ? { power_limit_w: rawGpu.power_limit_w as number | null }
              : {}),
          },
        }
      : {}),
    ...(rawIdle
      ? {
          idle: {
            phase:
              typeof rawIdle.phase === "string" ? rawIdle.phase : "active",
            remaining_seconds:
              typeof rawIdle.remaining_seconds === "number" &&
              Number.isFinite(rawIdle.remaining_seconds)
                ? rawIdle.remaining_seconds
                : 0,
            countdown_seconds:
              typeof rawIdle.countdown_seconds === "number" &&
              Number.isFinite(rawIdle.countdown_seconds)
                ? rawIdle.countdown_seconds
                : 0,
            idle_seconds:
              typeof rawIdle.idle_seconds === "number" &&
              Number.isFinite(rawIdle.idle_seconds)
                ? rawIdle.idle_seconds
                : 0,
            server_time:
              typeof rawIdle.server_time === "number" &&
              Number.isFinite(rawIdle.server_time)
                ? rawIdle.server_time
                : 0,
          },
        }
      : {}),
  };

  return {
    ...base,
    ...(raw as Partial<ColabOneSnapshot>),
    logs: Array.isArray(raw.logs)
      ? (raw.logs as ColabOneSnapshot["logs"])
      : base.logs,
    runtime,
    models: Array.isArray(raw.models)
      ? (raw.models as ColabOneSnapshot["models"])
      : base.models,
    workflows: Array.isArray(raw.workflows)
      ? (raw.workflows as ColabOneSnapshot["workflows"])
      : base.workflows,
    tts_engines: Array.isArray(raw.tts_engines)
      ? (raw.tts_engines as ColabOneSnapshot["tts_engines"])
      : base.tts_engines,
    comfy_outputs: Array.isArray(raw.comfy_outputs)
      ? (raw.comfy_outputs as ColabOneSnapshot["comfy_outputs"])
      : base.comfy_outputs,
    account:
      raw.account &&
      typeof raw.account === "object" &&
      !Array.isArray(raw.account)
        ? {
            ...base.account,
            ...(raw.account as Partial<ColabOneSnapshot["account"]>),
          }
        : base.account,
    operation:
      raw.operation &&
      typeof raw.operation === "object" &&
      !Array.isArray(raw.operation)
        ? (raw.operation as ColabOneSnapshot["operation"])
        : null,
    error: typeof raw.error === "string" ? raw.error : "",
    auth_url: typeof raw.auth_url === "string" ? raw.auth_url : "",
    setup:
      raw.setup && typeof raw.setup === "object" && !Array.isArray(raw.setup)
        ? {
            ...base.setup,
            ...(raw.setup as Partial<ColabOneSnapshot["setup"]>),
          }
        : base.setup,
    settings:
      raw.settings &&
      typeof raw.settings === "object" &&
      !Array.isArray(raw.settings)
        ? {
            ...base.settings,
            ...(raw.settings as Partial<ColabOneSnapshot["settings"]>),
          }
        : base.settings,
  };
}

function resetComfyDrawerState() {
  comfyDrawerState.value = { open: false, width: 0, rootSelector: "" };
}

function onComfyDrawerState(next: {
  open: boolean;
  width: number;
  rootSelector: string;
}) {
  if (!next.open || sessionExpired.value) {
    resetComfyDrawerState();
    return;
  }
  comfyDrawerState.value = {
    open: true,
    width: next.width,
    rootSelector: next.rootSelector,
  };
}

const activeToastTopOffsetPx = computed(() =>
  comfyDrawerState.value.open
    ? drawerToastTopOffsetPx.value
    : toastTopOffsetPx.value,
);

const toastHorizontalBounds = computed(() =>
  resolveColabOneToastHorizontalBounds({
    viewportWidth: viewportWidth.value,
    modelDrawerOpen: comfyDrawerState.value.open,
    modelDrawerWidthPx:
      comfyDrawerState.value.width > 0
        ? comfyDrawerState.value.width
        : undefined,
    inlineLogDrawerOpen: false,
    inlineLogDrawerWidthPx: 0,
  }),
);

function updateDrawerToastTopOffset() {
  const { open, rootSelector } = comfyDrawerState.value;
  if (!open || !rootSelector || typeof document === "undefined") return;
  const headerEl = document.querySelector<HTMLElement>(
    `${rootSelector} .ant-drawer-header`,
  );
  if (!headerEl) return;
  const bottom = Math.round(headerEl.getBoundingClientRect().bottom);
  if (bottom > 0) {
    drawerToastTopOffsetPx.value = Math.min(140, Math.max(56, bottom + 10));
  }
}

function scheduleDrawerToastTopMeasure() {
  updateDrawerToastTopOffset();
  if (
    typeof window === "undefined" ||
    typeof window.requestAnimationFrame !== "function"
  ) {
    return;
  }
  if (drawerHeaderMeasureFrame !== null) {
    window.cancelAnimationFrame(drawerHeaderMeasureFrame);
  }
  drawerHeaderMeasureFrame = window.requestAnimationFrame(() => {
    drawerHeaderMeasureFrame = null;
    updateDrawerToastTopOffset();
  });
}

function updateToastLayout() {
  if (typeof window !== "undefined") {
    viewportWidth.value = window.innerWidth;
  }
  const el = headerRef.value;
  if (el) {
    const bottom = Math.round(el.getBoundingClientRect().bottom);
    if (bottom > 0) {
      toastTopOffsetPx.value = Math.min(160, Math.max(56, bottom + 10));
    }
  }
  if (comfyDrawerState.value.open) {
    updateDrawerToastTopOffset();
  }
}

watch(
  () =>
    [
      comfyDrawerState.value.open,
      comfyDrawerState.value.rootSelector,
      comfyDrawerState.value.width,
    ] as const,
  ([isOpen, rootSelector], prev) => {
    if (isOpen) {
      const [prevOpen, prevRootSelector] = prev ?? [false, ""];
      if (!prevOpen || rootSelector !== prevRootSelector) {
        drawerToastTopOffsetPx.value = COLABONE_DRAWER_TOAST_TOP_FALLBACK_PX;
      }
      scheduleDrawerToastTopMeasure();
    } else {
      updateToastLayout();
    }
  },
  { flush: "post" },
);

const displayTitle = computed(() => {
  const snapTitle = (snapshot.value.share?.title || "").trim();
  if (snapTitle) return snapTitle;
  const capTitle = (capabilities.value?.title || "").trim();
  if (capTitle) return capTitle;
  return t("workflowShare.guestDefaultTitle");
});

const gpuReady = computed(() => snapshot.value.runtime.state === "ready");
const shareMeta = computed(() => snapshot.value.share || null);
const sharePaused = computed(() =>
  Boolean(shareMeta.value?.paused ?? capabilities.value?.paused ?? false),
);
const shareAllowGpuUse = computed(
  () => shareMeta.value?.allow_gpu_use ?? capabilities.value?.allow_gpu_use ?? true,
);
const shareGpuMode = computed<ColabOneWorkflowShareGPUMode>(() =>
  normalizeColabOneWorkflowShareGPUMode(
    shareMeta.value?.gpu_mode ?? capabilities.value?.gpu_mode,
    shareMeta.value?.allow_gpu_start ?? capabilities.value?.allow_gpu_start,
  ),
);
const shareIsDedicatedGpu = computed(
  () => shareAllowGpuUse.value && shareGpuMode.value === "dedicated",
);
const shareIsSharedGpu = computed(
  () => shareAllowGpuUse.value && shareGpuMode.value === "shared",
);
const shareAllowGpuStart = computed(() => shareIsDedicatedGpu.value);
const shareAllowExternalApi = computed(
  () =>
    shareMeta.value?.allow_external_api ??
    capabilities.value?.allow_external_api ??
    true,
);
const shareCuLimit = computed(() => Number(shareMeta.value?.cu_limit || 0));
const shareCuUsed = computed(() => Number(shareMeta.value?.cu_used || 0));
const shareCuExhausted = computed(() =>
  Boolean(shareMeta.value?.cu_exhausted),
);
const shareCuPercent = computed(() => {
  if (shareCuLimit.value <= 0) return 0;
  return Math.min(100, Math.round((shareCuUsed.value / shareCuLimit.value) * 100));
});
const shareCuTone = computed<"normal" | "warn" | "exhausted">(() => {
  if (shareCuExhausted.value || shareCuPercent.value >= 100) return "exhausted";
  if (shareCuLimit.value > 0 && shareCuPercent.value >= 80) return "warn";
  return "normal";
});
const shareRatePerHour = computed(() =>
  Number(shareMeta.value?.rate_per_hour || 0),
);
const shareRemainingEstText = computed(() => {
  if (
    !gpuReady.value ||
    shareCuLimit.value <= 0 ||
    shareCuExhausted.value ||
    shareRatePerHour.value <= 0
  ) {
    return "";
  }
  const remCu = Math.max(0, shareCuLimit.value - shareCuUsed.value);
  const remHours = remCu / shareRatePerHour.value;
  if (!Number.isFinite(remHours) || remHours <= 0) return "";
  const totalMin = Math.max(1, Math.round(remHours * 60));
  const hrs = Math.floor(totalMin / 60);
  const mins = totalMin % 60;
  if (hrs > 0 && mins > 0) {
    return t("workflowShare.guestCuRemainingHm", { h: hrs, m: mins });
  }
  if (hrs > 0) {
    return t("workflowShare.guestCuRemainingH", { h: hrs });
  }
  return t("workflowShare.guestCuRemainingM", { m: mins });
});
const shareAllowedGpus = computed<string[]>(() => {
  const list = shareMeta.value?.allowed_gpus;
  if (Array.isArray(list) && list.length > 0) return list;
  return ["T4", "L4", "A100", "H100", "G4"];
});
const shareGpuSpecLabel = (tier: string): string => {
  switch (tier.toUpperCase()) {
    case "T4":
      return t("device.gpuSpecT4");
    case "L4":
      return t("device.gpuSpecL4");
    case "A100":
      return t("device.gpuSpecA100");
    case "H100":
      return t("device.gpuSpecH100");
    case "G4":
      return t("device.gpuSpecG4");
    default:
      return tier;
  }
};
const shareGpuOptions = computed(() =>
  shareAllowedGpus.value.map((tier) => ({
    value: tier,
    label: shareGpuSpecLabel(tier),
  })),
);
const shareCanNeverRelease = computed(() =>
  Boolean(shareMeta.value?.can_never_release && shareCuLimit.value > 0),
);
const shareOwnsActiveGpu = computed(() =>
  Boolean(shareMeta.value?.owns_active_gpu),
);
const shareCanStopGpu = computed(() =>
  Boolean(shareMeta.value?.can_stop_gpu),
);
const shareHostLoggedIn = computed(
  () => shareMeta.value?.host_account_logged_in ?? true,
);
const shareRuntimeOp = computed(() => snapshot.value.runtime.operation || null);
const gpuStartingRequest = ref(false);
const shareGpuStarting = computed(() =>
  Boolean(
    gpuStartingRequest.value ||
      shareMeta.value?.starting_by_this_share ||
      shareRuntimeOp.value?.active,
  ),
);

const guestAiProvidersOverride = ref<
  import("./types").ColabOneAIProvidersState | null
>(null);
const guestEffectiveAiProviders = computed(
  () => guestAiProvidersOverride.value || snapshot.value.ai_providers || null,
);
const guestHasAnyApiConfigured = computed(() =>
  Boolean(
    guestEffectiveAiProviders.value?.volcengine?.configured ||
      guestEffectiveAiProviders.value?.openai?.configured,
  ),
);
const guestApiModalOpen = ref(false);

const guestNotificationsOverride = ref<
  import("./types").ColabOneNotificationSettings | null
>(null);
const guestEffectiveNotifications = computed(() =>
  normalizeColabOneNotificationSettings(
    guestNotificationsOverride.value || snapshot.value.notifications || null,
  ),
);
const guestNotificationsModalOpen = ref(false);

const browserNotify = createColabOneBrowserNotificationManager(
  `${COLABONE_STORAGE_KEYS.workflowShareBrowserNotificationsPrefix}default`,
);
const browserNotifyTracker = createColabOneBrowserNotifyTracker();

const guestHasAnyNotifyActive = computed(() => {
  const s = guestEffectiveNotifications.value;
  return Boolean(
    browserNotify.isActive.value ||
      (s.bark.configured && s.bark.enabled) ||
      (s.telegram.configured && s.telegram.enabled) ||
      (s.email.configured && s.email.enabled),
  );
});

watch(
  activeShareId,
  (sid) => {
    const clean = (sid || "").trim();
    if (clean) {
      browserNotify.setStorageKey(
        `${COLABONE_STORAGE_KEYS.workflowShareBrowserNotificationsPrefix}${clean}`,
      );
    }
  },
  { immediate: true },
);

watch(
  () => JSON.stringify(snapshot.value.notifications),
  () => {
    guestNotificationsOverride.value = null;
  },
);

function handleGuestNotificationsUpdated(
  next: import("./types").ColabOneNotificationSettings,
) {
  guestNotificationsOverride.value = next;
  void syncNow();
}

async function handleGuestToggleBrowserNotify(enabled: boolean) {
  const perm = await browserNotify.setEnabled(enabled);
  if (enabled) {
    if (perm === "granted") {
      handleNotify(t("notifications.browserPermissionGrantedToast"), "success");
    } else if (perm === "denied") {
      handleNotify(t("notifications.browserPermissionDeniedToast"), "warning");
    }
  }
}

function handleGuestToggleBrowserUnfocused(onlyWhenUnfocused: boolean) {
  browserNotify.setOnlyWhenUnfocused(onlyWhenUnfocused);
}

async function handleGuestRequestBrowserPermission() {
  const perm = await browserNotify.setEnabled(true);
  if (perm === "granted") {
    handleNotify(t("notifications.browserPermissionGrantedToast"), "success");
  } else if (perm === "denied") {
    handleNotify(t("notifications.browserPermissionDeniedToast"), "warning");
  }
}

function handleGuestTestBrowserNotify() {
  const sent = browserNotify.send({
    title: t("notifications.browserTestTitle"),
    body: t("notifications.browserTestBody"),
    force: true,
  });
  handleNotify(
    sent
      ? t("notifications.browserTestSentToast")
      : t("notifications.browserTestFailedToast"),
    sent ? "success" : "warning",
  );
}

function openGuestNotificationsModal() {
  browserNotify.refreshPermission();
  guestNotificationsModalOpen.value = true;
}

function handleGuestBrowserPermissionRefresh() {
  if (typeof document !== "undefined" && document.hidden) return;
  browserNotify.refreshPermission();
}

const selectedShareGpu = ref<string>("T4");
const selectedShareIdlePolicy = ref<string>("30");
const gpuActionBusy = ref(false);
const gpuSettingsBusy = ref(false);

function colabOneShareIdleMinutes(value: unknown): number {
  const minutes = Number(value);
  return Number.isInteger(minutes) && minutes >= 1 && minutes <= 240
    ? minutes
    : 30;
}

watch(
  () =>
    [
      shareMeta.value?.preferred_gpu,
      shareMeta.value?.allowed_gpus?.join(","),
      shareMeta.value?.release_mode,
      shareMeta.value?.idle_minutes,
      shareMeta.value?.can_never_release,
    ] as const,
  ([pref, , mode, idleMin, canNever]) => {
    const allowed = shareAllowedGpus.value;
    if (pref && allowed.includes(pref)) {
      selectedShareGpu.value = pref;
    } else if (!allowed.includes(selectedShareGpu.value) && allowed.length) {
      selectedShareGpu.value = allowed[0];
    }
    if (mode === "never" && canNever) {
      selectedShareIdlePolicy.value = "never";
    } else {
      selectedShareIdlePolicy.value = String(colabOneShareIdleMinutes(idleMin));
    }
  },
  { immediate: true },
);

watch(
  () => JSON.stringify(snapshot.value.ai_providers),
  () => {
    guestAiProvidersOverride.value = null;
  },
);

const shareIdlePolicyOptions = computed(() => {
  const opts = [
    { value: "15", label: t("billing.idleOption15") },
    { value: "30", label: t("billing.idleOption30Short") },
    { value: "45", label: t("billing.idleOption45") },
    { value: "60", label: t("billing.idleOption60") },
    { value: "120", label: t("billing.idleOption120") },
    { value: "240", label: t("common.minutes", { value: 240 }) },
  ];
  const selected = selectedShareIdlePolicy.value;
  if (selected !== "never" && !opts.some((opt) => opt.value === selected)) {
    opts.push({
      value: selected,
      label: t("common.minutes", { value: colabOneShareIdleMinutes(selected) }),
    });
    opts.sort((a, b) => Number(a.value) - Number(b.value));
  }
  if (shareCanNeverRelease.value) {
    opts.push({ value: "never", label: t("billing.releaseModeNever") });
  }
  return opts;
});

const shareGpuStartDisabledReason = computed(() => {
  if (sharePaused.value) return t("workflowShare.guestPausedShort");
  if (!shareAllowGpuUse.value) return t("workflowShare.guestGpuDisabledHint");
  if (shareCuExhausted.value) return t("workflowShare.guestCuExhaustedShort");
  if (!shareHostLoggedIn.value) return t("workflowShare.guestHostNotLoggedIn");
  return "";
});

const shareGpuStopDisabledReason = computed(() => {
  if (shareCanStopGpu.value) return "";
  if (!shareOwnsActiveGpu.value) return t("workflowShare.guestStopHostGpuBlocked");
  return t("workflowShare.guestStopBusyBlocked");
});

async function onGuestGpuSelectChange(val: string) {
  selectedShareGpu.value = val;
  if (gpuSettingsBusy.value || !shareAllowGpuStart.value || sharePaused.value) {
    return;
  }
  gpuSettingsBusy.value = true;
  try {
    await colabOneCommand("share.gpu.settings", { gpu: val });
    await syncNow();
  } catch (err) {
    handleError(err instanceof Error ? err.message : String(err));
  } finally {
    gpuSettingsBusy.value = false;
  }
}

async function onGuestIdlePolicyChange(val: string) {
  selectedShareIdlePolicy.value = val;
  if (gpuSettingsBusy.value || !shareAllowGpuStart.value || sharePaused.value) {
    return;
  }
  gpuSettingsBusy.value = true;
  try {
    if (val === "never") {
      await colabOneCommand("share.gpu.settings", { release_mode: "never" });
    } else {
      const mins = colabOneShareIdleMinutes(val);
      await colabOneCommand("share.gpu.settings", {
        release_mode: "idle",
        idle_minutes: mins,
      });
    }
    handleNotify(t("workflowShare.guestGpuSettingsSaved"), "success");
    await syncNow();
  } catch (err) {
    handleError(err instanceof Error ? err.message : String(err));
  } finally {
    gpuSettingsBusy.value = false;
  }
}

async function handleGuestStartGpu() {
  if (
    gpuActionBusy.value ||
    shareGpuStarting.value ||
    Boolean(shareGpuStartDisabledReason.value)
  ) {
    return;
  }
  // Request browser notification permission right inside the user click gesture (non-blocking)
  // so the browser can alert the user as soon as cloud GPU allocation finishes or fails.
  void browserNotify.promptOnGpuStartIfNeeded();
  gpuActionBusy.value = true;
  gpuStartingRequest.value = true;
  try {
    const idleVal = selectedShareIdlePolicy.value;
    const res = await colabOneCommand<{ reused?: boolean }>("runtime.start", {
      gpu: selectedShareGpu.value,
      ...(idleVal === "never"
        ? { release_mode: "never" }
        : {
            release_mode: "idle",
            idle_minutes: colabOneShareIdleMinutes(idleVal),
          }),
    });
    handleNotify(
      res?.reused
        ? t("workflowShare.guestGpuReusedToast")
        : t("workflowShare.guestGpuStartToast"),
      "success",
    );
    await syncNow();
  } catch (err) {
    handleError(err instanceof Error ? err.message : String(err));
  } finally {
    gpuStartingRequest.value = false;
    gpuActionBusy.value = false;
  }
}

async function handleGuestCancelStartGpu() {
  if (gpuActionBusy.value || !shareRuntimeOp.value?.cancellable) return;
  browserNotifyTracker.markManualGpuCancel();
  gpuActionBusy.value = true;
  try {
    await colabOneCommand("runtime.start.cancel", {});
    handleNotify(t("workflowShare.guestGpuCancelToast"), "info");
    await syncNow();
  } catch (err) {
    handleError(err instanceof Error ? err.message : String(err));
  } finally {
    gpuActionBusy.value = false;
  }
}

async function handleGuestStopGpu() {
  if (gpuActionBusy.value || !shareCanStopGpu.value) return;
  browserNotifyTracker.markManualGpuStop();
  gpuActionBusy.value = true;
  try {
    await colabOneCommand("runtime.release", {});
    handleNotify(t("workflowShare.guestGpuStoppedToast"), "success");
    await syncNow();
  } catch (err) {
    handleError(err instanceof Error ? err.message : String(err));
  } finally {
    gpuActionBusy.value = false;
  }
}

function handleGuestAiProvidersUpdated(
  next: import("./types").ColabOneAIProvidersState,
) {
  guestAiProvidersOverride.value = next;
  void syncNow();
}

const activeTask = computed(() =>
  snapshot.value.runtime.tasks?.find(
    (item) =>
      item.state === "running" &&
      (snapshot.value.runtime.state !== "stopped" || Boolean(item.local_api)),
  ),
);

const hasGuestRunningTask = computed(() =>
  Boolean(
    activeTask.value &&
      (activeTask.value.kind === "comfyui_run" ||
        activeTask.value.kind === "comfyui_start" ||
        activeTask.value.kind === "comfyui_tts_preview" ||
        Boolean(activeTask.value.local_api)) ||
      comfyPanelRef.value?.hasActiveRun,
  ),
);

const isBusyOther = computed(() =>
  Boolean(gpuReady.value && snapshot.value.share?.busy_other),
);

const shareQueueView = computed(() =>
  resolveColabOneWorkflowQueueView({
    state: snapshot.value,
    isShareMode: true,
    shareBusyOther: isBusyOther.value,
  }),
);

const guestQueuedTasks = computed(() => shareQueueView.value.queuedTasks);

const hasGuestActiveQueue = computed(
  () => hasGuestRunningTask.value || guestQueuedTasks.value.length > 0,
);

const hostAutoReleaseArmed = computed(
  () => shareQueueView.value.hostAutoReleaseArmed,
);

const hasOtherRunningWorkflow = computed(
  () => shareQueueView.value.hasOtherRunningWorkflow,
);

const shareDriveExportReady = computed(() =>
  Boolean(
    gpuReady.value &&
      (snapshot.value.share?.drive_export_ready ??
        snapshot.value.runtime?.drive_export_ready ??
        false),
  ),
);
const shareLocalApiDriveExportReady = computed(() =>
  Boolean(snapshot.value.share?.local_api_drive_export_ready),
);

const groupedOutputs = computed(() =>
  groupColabOneOutputs(snapshot.value.comfy_outputs || []),
);

const outputsCount = computed(() => groupedOutputs.value.length);
const unreadOutputsCount = computed(
  () => comfyPanelRef.value?.unreadOutputsCount ?? 0,
);

const tb = (text?: string | null) =>
  translateColabOneBackendText(text, colabOneLocaleCode.value);

const completionBannerTracker = createColabOneCompletionBannerTracker();
const completedDockRecord = ref<ColabOneCompletedWorkflowRecord | null>(null);
const completedDockScope = computed(
  () => `share:${activeShareId.value || "guest"}`,
);

watch(
  () =>
    [
      hasSnapshot.value && !sessionExpired.value,
      completedDockScope.value,
      String(snapshot.value.runtime.id || "").trim(),
      snapshot.value.runtime.state,
      snapshot.value.runtime.tasks,
      groupedOutputs.value,
      snapshot.value.workflows,
    ] as const,
  ([loaded, scope, runtimeId, runtimeState, tasks, groups, workflows]) => {
    completedDockRecord.value = completionBannerTracker.sync({
      loaded,
      scope,
      runtimeId,
      runtimeState,
      tasks,
      groupedOutputs: groups,
      workflows: workflows || [],
      defaultWorkflowName: t("comfy.defaultWorkflowName"),
      nowSec: clockNow.value / 1000,
    });
    const newlyCompleted = completionBannerTracker.consumeNewlyCompleted();
    const hasRemainingActiveWorkflow =
      gpuReady.value &&
      Boolean(
        shareQueueView.value.runningTask || guestQueuedTasks.value.length > 0,
      );
    if (
      newlyCompleted.length > 0 &&
      hasGuestActiveQueue.value &&
      hasRemainingActiveWorkflow
    ) {
      for (const completedItem of newlyCompleted) {
        const rawName = completedItem.workflowName;
        const completedTaskId = completedItem.taskId;
        const capturedOutputCount = completedItem.outputCount;
        toastManager.push({
          kind: "success",
          group: "queue-task-finished",
          dedupeKey: `queue-task-finished:${completedTaskId || completedItem.key}`,
          durationMs: 4200,
          resolveText: () => {
            const name = rawName
              ? tb(rawName)
              : t("comfy.defaultWorkflowName");
            const liveGroup = completedTaskId
              ? groupedOutputs.value.find(
                  (group) => group.taskId && group.taskId === completedTaskId,
                )
              : undefined;
            const liveOutputCount = liveGroup
              ? liveGroup.primaryCount || liveGroup.items.length
              : capturedOutputCount;
            return liveOutputCount > 0
              ? t("comfy.queueTaskFinishedToast", {
                  name,
                  count: liveOutputCount,
                })
              : t("comfy.queueTaskFinishedToastSingle", { name });
          },
        });
      }
    }
  },
  { immediate: true },
);

watch(
  () =>
    [
      hasSnapshot.value && !sessionExpired.value,
      completedDockScope.value,
      String(snapshot.value.runtime.id || "").trim(),
      snapshot.value.runtime.state,
      String(
        snapshot.value.runtime.gpu?.name ||
          snapshot.value.operation?.gpu ||
          selectedShareGpu.value ||
          "",
      ).trim(),
      Boolean(
        shareMeta.value?.starting_by_this_share ||
          shareRuntimeOp.value?.active ||
          snapshot.value.runtime.state === "starting",
      ),
      Boolean(snapshot.value.operation?.cancelling),
      String(snapshot.value.error || "").trim(),
      snapshot.value.runtime.tasks,
      snapshot.value.workflows,
      snapshot.value.comfy_outputs,
    ] as const,
  ([
    loaded,
    scope,
    runtimeId,
    runtimeState,
    gpuName,
    isStarting,
    isCancelling,
    errorMessage,
    tasks,
    workflows,
    outputs,
  ]) => {
    const events = browserNotifyTracker.sync({
      loaded,
      scope,
      runtimeId,
      runtimeState,
      gpuName,
      isStarting,
      isCancelling,
      errorMessage,
      tasks: tasks || [],
      workflows: workflows || [],
      outputs: outputs || [],
      defaultWorkflowName: t("comfy.defaultWorkflowName"),
    });
    if (!events.length) return;
    const prefs = guestEffectiveNotifications.value;
    for (const ev of events) {
      switch (ev.kind) {
        case "gpu_ready":
          if (!prefs.notify_gpu) break;
          browserNotify.send({
            title: t("notifications.browserGpuReadyTitle", {
              gpu: ev.gpuName || "GPU",
            }),
            body: t("notifications.browserGpuReadyBody"),
            tag: ev.key,
          });
          break;
        case "gpu_failed": {
          if (!prefs.notify_gpu && !prefs.notify_alert) break;
          const cleanReason = ev.reason ? tb(ev.reason) : "";
          browserNotify.send({
            title: t("notifications.browserGpuFailedTitle", {
              gpu: ev.gpuName || "GPU",
            }),
            body: cleanReason
              ? t("notifications.browserGpuFailedBody", { reason: cleanReason })
              : t("notifications.browserGpuFailedBodyFallback"),
            tag: ev.key,
          });
          break;
        }
        case "gpu_disconnected":
          if (!prefs.notify_alert) break;
          browserNotify.send({
            title: t("notifications.browserGpuDisconnectedTitle", {
              gpu: ev.gpuName || "GPU",
            }),
            body: t("notifications.browserGpuDisconnectedBody"),
            tag: ev.key,
          });
          break;
        case "gpu_released":
          if (!prefs.notify_gpu) break;
          browserNotify.send({
            title: t("notifications.browserGpuReleasedTitle"),
            body: t("notifications.browserGpuReleasedBody"),
            tag: ev.key,
          });
          break;
        case "task_completed": {
          if (!prefs.notify_task) break;
          const wfLabel = ev.workflowName
            ? tb(ev.workflowName)
            : t("comfy.defaultWorkflowName");
          browserNotify.send({
            title: t("notifications.browserTaskCompletedTitle", {
              name: wfLabel,
            }),
            body: t("notifications.browserTaskCompletedBody", {
              count: ev.outputCount,
            }),
            tag: ev.key,
            onClick: () => {
              guestNotificationsModalOpen.value = false;
              guestApiModalOpen.value = false;
              openOutputsDrawer();
            },
          });
          break;
        }
        case "task_failed": {
          if (!prefs.notify_alert && !prefs.notify_task) break;
          const wfLabel = ev.workflowName
            ? tb(ev.workflowName)
            : t("comfy.defaultWorkflowName");
          const cleanReason = ev.reason ? tb(ev.reason) : "";
          browserNotify.send({
            title: t("notifications.browserTaskFailedTitle", {
              name: wfLabel,
            }),
            body: cleanReason
              ? t("notifications.browserTaskFailedBody", {
                  reason: cleanReason,
                })
              : t("notifications.browserTaskFailedBodyFallback"),
            tag: ev.key,
          });
          break;
        }
      }
    }
  },
  { immediate: true },
);

const latestCompletedDockBanner = computed(() => {
  if (sessionExpired.value || hasGuestActiveQueue.value) {
    return null;
  }
  const record = completedDockRecord.value;
  if (!record) return null;
  const scope = completedDockScope.value;
  const scopedKey = `${scope}::${record.key}`;
  const timeText = formatColabOneCompletionClockTime(
    record.completedAt,
    clockNow.value,
  );
  const batchCount =
    typeof record.batchTaskCount === "number" && record.batchTaskCount > 1
      ? record.batchTaskCount
      : 1;
  if (batchCount === 1 && !timeText) return null;
  const workflowLabel = record.workflowName
    ? tb(record.workflowName)
    : t("comfy.defaultWorkflowName");
  if (batchCount > 1) {
    return {
      ...record,
      scope,
      scopedKey,
      timeText,
      workflowLabel,
      summaryText:
        record.outputCount > 0
          ? t("comfy.latestCompletedBatchText", {
              tasks: batchCount,
              outputs: record.outputCount,
            })
          : t("comfy.latestCompletedBatchTextNoCount", {
              tasks: batchCount,
            }),
      countText: "",
      viewBtnLabel: t("comfy.latestCompletedBatchViewBtn"),
    };
  }
  return {
    ...record,
    scope,
    scopedKey,
    timeText,
    workflowLabel,
    summaryText: t("comfy.latestCompletedText", {
      time: timeText,
      name: workflowLabel,
    }),
    countText:
      record.outputCount > 1
        ? t("comfy.latestCompletedCount", { count: record.outputCount })
        : "",
    viewBtnLabel: t("comfy.latestCompletedViewBtn"),
  };
});

function dismissLatestCompletedDockBanner() {
  const banner = latestCompletedDockBanner.value;
  if (!banner) return;
  completionBannerTracker.dismiss(banner.scope, banner.scopedKey);
  completedDockRecord.value = null;
}

function openLatestCompletedDockOutput() {
  const banner = latestCompletedDockBanner.value;
  if (!banner) return;
  const target: ColabOneCompletedWorkflowRecord = {
    key: banner.key,
    taskId: banner.taskId,
    groupId: banner.groupId,
    workflowId: banner.workflowId,
    workflowName: banner.workflowName,
    completedAt: banner.completedAt,
    outputCount: banner.outputCount,
    ...(banner.batchTaskCount ? { batchTaskCount: banner.batchTaskCount } : {}),
    ...(banner.batchTaskIds?.length
      ? { batchTaskIds: [...banner.batchTaskIds] }
      : {}),
  };
  dismissLatestCompletedDockBanner();
  if (connectionLost.value && !hasSnapshot.value) return;
  comfyPanelRef.value?.openCompletedOutput(target);
}

const studioWorkflowCount = computed(
  () => buildColabOneStudioWorkflowEntries(snapshot.value.workflows || []).length,
);

const headerStatus = computed(() => {
  if (connectionLost.value) {
    return {
      kind: "reconnecting" as const,
      label: t("workflowShare.guestStatusReconnecting"),
    };
  }
  if (sharePaused.value) {
    return {
      kind: "busy" as const,
      label: t("workflowShare.statusPaused"),
    };
  }
  if (shareGpuStarting.value && !gpuReady.value) {
    return {
      kind: "running" as const,
      label: t("workflowShare.guestStatusStarting"),
    };
  }
  if (!gpuReady.value) {
    return {
      kind: "offline" as const,
      label: t("workflowShare.guestStatusOffline"),
    };
  }
  if (hasGuestRunningTask.value) {
    return {
      kind: "running" as const,
      label: t("workflowShare.guestStatusRunning"),
    };
  }
  if (guestQueuedTasks.value.length > 0) {
    return {
      kind: "running" as const,
      label: t("workflowShare.guestStatusQueued", {
        count: guestQueuedTasks.value.length,
      }),
    };
  }
  if (isBusyOther.value || hostAutoReleaseArmed.value) {
    return {
      kind: "busy" as const,
      label: t("workflowShare.guestStatusBusyOther"),
    };
  }
  return {
    kind: "ready" as const,
    label: t("workflowShare.guestStatusReady"),
  };
});

function formatGuestError(raw: unknown): string {
  const text = raw instanceof Error ? raw.message : String(raw ?? "");
  const cleaned = stripColabOneErrorPrefixes(text);
  if (!cleaned) return "";
  if (isTransientIpcError(text) || isTransientIpcError(cleaned)) {
    return t("workflowShare.guestNetworkError");
  }
  return friendlyErrorMessage(cleaned);
}

function toggleAppearance(event?: MouseEvent) {
  const next: ColabOneAppearance =
    colabOneEffectiveAppearance.value === "dark" ? "light" : "dark";
  setColabOneAppearance(next, event);
}

function handleNotify(message: string, kind: ColabOneToastKind = "success") {
  if (!message) return;
  toastManager.push({
    kind,
    message,
    durationMs: kind === "error" ? undefined : 2600,
  });
}

function handleError(raw: string) {
  if (sessionExpired.value || colabOneWorkflowShareSessionExpired.value) {
    return;
  }
  const msg = formatGuestError(raw);
  if (msg) {
    toastManager.push({ kind: "error", message: msg });
  }
}

function handleClearError() {
  // No persistent error banner in share view; transient errors use toasts.
}

function openOutputsDrawer() {
  if (connectionLost.value && !hasSnapshot.value) return;
  comfyPanelRef.value?.openOutputsDrawer();
}

function markSessionExpired() {
  appliedSnapshotSeq = ++snapshotSeq;
  sessionExpired.value = true;
  initialLoading.value = false;
  checkingSession.value = false;
  retryingConnection.value = false;
  pollFailures.value = 0;
  snapshot.value = createColabOneSnapshot();
  hasSnapshot.value = false;
  capabilities.value = null;
  colabOneWorkflowShareCapabilities.value = null;
  colabOneWorkflowShareId.value = "";
  lastSnapshotRaw = null;
  capabilitiesFetchInFlight = false;
  guestApiModalOpen.value = false;
  guestNotificationsModalOpen.value = false;
  guestAiProvidersOverride.value = null;
  guestNotificationsOverride.value = null;
  gpuStartingRequest.value = false;
  gpuActionBusy.value = false;
  gpuSettingsBusy.value = false;
  comfyGuestActivity.value = { kind: "home" };
  completionBannerTracker.reset();
  completedDockRecord.value = null;
  resetComfyDrawerState();
  resetColabOneWorkflowShareSnapshotCache();
  snapshotPoller.stop();
  presenceTracker.stop(false);
}

function ensureCapabilitiesLoaded() {
  if (stopped || sessionExpired.value || capabilitiesFetchInFlight) return;
  capabilitiesFetchInFlight = true;
  void fetchColabOneWorkflowShareCapabilities()
    .then((caps) => {
      if (!stopped && !sessionExpired.value) {
        capabilities.value = caps;
        if (caps.share_id && !colabOneWorkflowShareId.value) {
          colabOneWorkflowShareId.value = caps.share_id;
        }
      }
    })
    .catch(() => {
      if (!stopped && colabOneWorkflowShareSessionExpired.value) {
        markSessionExpired();
      }
    })
    .finally(() => {
      capabilitiesFetchInFlight = false;
    });
}

async function syncSnapshot() {
  if (stopped || sessionExpired.value) return;
  const seq = ++snapshotSeq;
  try {
    const raw = await colabOneSnapshotRaw();
    if (stopped || sessionExpired.value || seq < appliedSnapshotSeq) return;
    const unchanged =
      !initialLoading.value &&
      lastSnapshotRaw !== null &&
      raw === lastSnapshotRaw;
    let next: ColabOneSnapshot | null = null;
    if (!unchanged) {
      const parsed: unknown = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error(t("workflowShare.errInvalidSnapshotPayload"));
      }
      next = normalizeGuestShareSnapshot(parsed as Record<string, unknown>);
    }
    appliedSnapshotSeq = seq;
    pollFailures.value = 0;
    if (unchanged || !next) {
      initialLoading.value = false;
      if (!capabilities.value) {
        ensureCapabilitiesLoaded();
      }
      return;
    }
    const prevRunning = snapshot.value.runtime.tasks?.find(
      (item) => item.state === "running",
    );
    const nextRunning = next.runtime.tasks?.find(
      (item) => item.state === "running",
    );
    if (
      next.runtime.idle?.server_time !==
        snapshot.value.runtime.idle?.server_time ||
      nextRunning?.id !== prevRunning?.id ||
      nextRunning?.elapsed_seconds !== prevRunning?.elapsed_seconds ||
      nextRunning?.download?.elapsed_seconds !==
        prevRunning?.download?.elapsed_seconds
    ) {
      snapshotAt.value = Date.now();
      clockNow.value = Date.now();
    }
    const prevShareId = (colabOneWorkflowShareId.value || "").trim();
    const nextShareId = (next.share?.id || "").trim();
    if (nextShareId) {
      colabOneWorkflowShareId.value = nextShareId;
    }
    lastSnapshotRaw = raw;
    snapshot.value = next;
    hasSnapshot.value = true;
    initialLoading.value = false;
    presenceTracker.start();
    const shareChanged = Boolean(
      prevShareId && nextShareId && nextShareId !== prevShareId,
    );
    if (shareChanged) {
      resetComfyDrawerState();
    }
    if (shareChanged || !capabilities.value) {
      ensureCapabilitiesLoaded();
    }
  } catch {
    if (stopped) return;
    if (colabOneWorkflowShareSessionExpired.value) {
      markSessionExpired();
    } else if (!sessionExpired.value) {
      pollFailures.value += 1;
      if (pollFailures.value >= 2) {
        initialLoading.value = false;
      }
    }
  }
}

async function syncNow() {
  await syncSnapshot();
}

const snapshotPoller = createColabOneVisibilityPoller({
  visibleMs: COLABONE_WEB_VISIBLE_POLL_MS,
  hiddenMs: COLABONE_HIDDEN_POLL_MS,
  tick: syncSnapshot,
});

const comfyGuestActivity = ref<ColabOneShareGuestActivity>({ kind: "home" });
const effectiveGuestActivity = computed<ColabOneShareGuestActivity>(() => {
  if (guestApiModalOpen.value) {
    return { kind: "ai_config" };
  }
  if (comfyGuestActivity.value.kind && comfyGuestActivity.value.kind !== "home") {
    return comfyGuestActivity.value;
  }
  if (hasGuestRunningTask.value && activeTask.value) {
    return {
      kind: "running",
      workflowId: activeTask.value.model_id || "",
      label: activeTask.value.workflow_name || "",
    };
  }
  return { kind: "home" };
});

const presenceTracker = createColabOneSharePresenceTracker({
  report: (payload, opts) => {
    if (stopped || sessionExpired.value) return false;
    return colabOneReportWorkflowSharePresence(payload, opts);
  },
});

watch(
  effectiveGuestActivity,
  (next) => {
    presenceTracker.setActivity(next);
  },
  { immediate: true, deep: true },
);

async function bootstrapShareSession(options?: { fromRecheck?: boolean }) {
  if (stopped) return;
  checkingSession.value = true;
  try {
    const caps = await fetchColabOneWorkflowShareCapabilities();
    if (stopped) return;
    capabilities.value = caps;
    if (caps.share_id) {
      colabOneWorkflowShareId.value = caps.share_id;
    }
    if (sessionExpired.value || !hasSnapshot.value) {
      initialLoading.value = true;
    }
    sessionExpired.value = false;
    pollFailures.value = 0;
    snapshotPoller.start();
    presenceTracker.start();
  } catch (err) {
    if (stopped) return;
    if (colabOneWorkflowShareSessionExpired.value) {
      markSessionExpired();
      if (options?.fromRecheck) {
        toastManager.push({
          kind: "warning",
          dedupeKey: "workflow-share-still-expired",
          message: t("workflowShare.guestStillExpiredToast"),
        });
      }
    } else if (sessionExpired.value) {
      const msg = formatGuestError(err);
      if (msg) {
        toastManager.push({ kind: "error", message: msg });
      }
    } else {
      pollFailures.value += 1;
      if (pollFailures.value >= 2) {
        initialLoading.value = false;
      }
      // Transient network failure on initial load: start snapshot polling so it recovers automatically.
      snapshotPoller.start();
    }
  } finally {
    checkingSession.value = false;
  }
}

async function retryConnection() {
  if (retryingConnection.value || checkingSession.value || stopped) return;
  retryingConnection.value = true;
  try {
    if (!capabilities.value) {
      await bootstrapShareSession();
    }
    if (!stopped && !sessionExpired.value) {
      await syncSnapshot();
    }
  } finally {
    retryingConnection.value = false;
  }
}

async function recheckSessionStatus() {
  if (checkingSession.value) return;
  appliedSnapshotSeq = ++snapshotSeq;
  pollFailures.value = 0;
  snapshot.value = createColabOneSnapshot();
  hasSnapshot.value = false;
  capabilities.value = null;
  colabOneWorkflowShareCapabilities.value = null;
  colabOneWorkflowShareId.value = "";
  lastSnapshotRaw = null;
  completionBannerTracker.reset();
  completedDockRecord.value = null;
  resetComfyDrawerState();
  colabOneWorkflowShareSessionExpired.value = false;
  resetColabOneWorkflowShareSnapshotCache();
  await bootstrapShareSession({ fromRecheck: true });
}

function handleShareAuthRequired() {
  if (stopped) return;
  markSessionExpired();
}

watch(
  [displayTitle, colabOneLocaleCode],
  () => {
    if (typeof document !== "undefined") {
      document.title = `${displayTitle.value} · ColabOne`;
    }
  },
  { immediate: true },
);

colabOneWorkflowShareMode.value = true;

onMounted(() => {
  colabOneWorkflowShareMode.value = true;
  window.addEventListener(
    COLABONE_SHARE_AUTH_REQUIRED_EVENT,
    handleShareAuthRequired,
  );
  window.addEventListener("resize", updateToastLayout, { passive: true });
  window.addEventListener("focus", handleGuestBrowserPermissionRefresh);
  document.addEventListener(
    "visibilitychange",
    handleGuestBrowserPermissionRefresh,
  );
  updateToastLayout();
  if (headerRef.value && typeof ResizeObserver !== "undefined") {
    headerResizeObserver = new ResizeObserver(() => {
      updateToastLayout();
    });
    headerResizeObserver.observe(headerRef.value);
  }
  clockTimer = setInterval(() => {
    if (typeof document === "undefined" || !document.hidden) {
      clockNow.value = Date.now();
    }
  }, 1000);
  void bootstrapShareSession();
});

onUnmounted(() => {
  stopped = true;
  snapshotPoller.stop();
  presenceTracker.stop(true);
  if (clockTimer !== null) {
    clearInterval(clockTimer);
    clockTimer = null;
  }
  toastManager.clear();
  window.removeEventListener(
    COLABONE_SHARE_AUTH_REQUIRED_EVENT,
    handleShareAuthRequired,
  );
  window.removeEventListener("resize", updateToastLayout);
  window.removeEventListener("focus", handleGuestBrowserPermissionRefresh);
  document.removeEventListener(
    "visibilitychange",
    handleGuestBrowserPermissionRefresh,
  );
  if (drawerHeaderMeasureFrame !== null && typeof window !== "undefined") {
    window.cancelAnimationFrame(drawerHeaderMeasureFrame);
    drawerHeaderMeasureFrame = null;
  }
  headerResizeObserver?.disconnect();
  headerResizeObserver = null;
  colabOneWorkflowShareId.value = "";
  colabOneWorkflowShareCapabilities.value = null;
  if (!isColabOneWorkflowSharePath()) {
    colabOneWorkflowShareMode.value = false;
  }
});
</script>

<template>
  <AConfigProvider
    :theme="colabOneTheme"
    :locale="colabOneAntdLocale"
    :wave="colabOneAntdWave"
  >
    <div
      class="co-share-shell"
      :class="{ 'has-completed-dock': Boolean(latestCompletedDockBanner) }"
    >
      <!-- Minimal Guest Header (non-scrolling flex sibling above scroll container to avoid iOS WebKit sticky+backdrop-filter tile tearing) -->
      <header ref="headerRef" class="co-share-header">
        <div class="co-share-header-inner">
          <div class="co-share-brand-group">
            <span
              class="co-share-brand-icon"
              aria-hidden="true"
              v-html="appIcon"
            />
            <div class="co-share-title-stack">
              <div class="co-share-title-row">
                <h1 class="co-share-title" data-testid="workflow-share-title">
                  {{ displayTitle }}
                </h1>
                <span
                  v-if="!sessionExpired && (!initialLoading || connectionLost)"
                  class="co-share-status-pill"
                  :class="`is-${headerStatus.kind}`"
                  data-testid="workflow-share-status-pill"
                >
                  <span
                    v-if="
                      !connectionLost &&
                      !sharePaused &&
                      shareGpuStarting &&
                      !gpuReady
                    "
                    class="co-share-status-spinner"
                    data-testid="workflow-share-header-gpu-spinner"
                    aria-hidden="true"
                  />
                  <span v-else class="co-share-status-dot" aria-hidden="true" />
                  <span>{{ headerStatus.label }}</span>
                </span>
              </div>
            </div>
          </div>

          <div class="co-share-header-actions">
            <AButton
              v-if="!sessionExpired"
              class="co-share-api-btn co-share-notify-btn"
              :disabled="connectionLost && !hasSnapshot"
              :aria-label="t('workflowShare.guestNotifyBtn')"
              data-testid="workflow-share-notifications-btn"
              @click="openGuestNotificationsModal"
            >
              <template #icon><PhBellRinging :size="15" /></template>
              <span class="co-share-api-label">
                {{ t("workflowShare.guestNotifyBtn") }}
              </span>
              <span
                v-if="guestHasAnyNotifyActive"
                class="co-share-api-dot"
                aria-hidden="true"
              />
            </AButton>

            <AButton
              v-if="!sessionExpired && shareAllowExternalApi"
              class="co-share-api-btn"
              :disabled="connectionLost && !hasSnapshot"
              :aria-label="t('comfy.aiProviderConfigBtn')"
              data-testid="workflow-share-api-config-btn"
              @click="guestApiModalOpen = true"
            >
              <template #icon><PhKey :size="15" /></template>
              <span class="co-share-api-label">
                {{ t("comfy.aiProviderConfigBtn") }}
              </span>
              <span
                v-if="guestHasAnyApiConfigured"
                class="co-share-api-dot"
                aria-hidden="true"
              />
            </AButton>

            <AButton
              v-if="!sessionExpired"
              class="co-share-outputs-btn"
              :class="{
                'is-running': hasGuestActiveQueue,
                'is-compact-icon': !hasGuestActiveQueue && outputsCount === 0,
              }"
              :disabled="connectionLost && !hasSnapshot"
              :aria-label="t('workflowShare.guestOutputsBtn')"
              data-testid="workflow-share-outputs-btn"
              @click="openOutputsDrawer"
            >
              <template #icon><PhImage :size="15" /></template>
              <span class="co-share-outputs-label">
                {{ t("workflowShare.guestOutputsBtn") }}
              </span>
              <span
                v-if="hasGuestActiveQueue"
                class="co-share-outputs-pulse co-share-outputs-spinner"
                data-testid="workflow-share-outputs-processing-spinner"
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
                v-if="unreadOutputsCount > 0"
                class="co-share-outputs-unread-dot"
                :title="
                  t('outputProvenance.unreadCountBadge', {
                    count: unreadOutputsCount,
                  })
                "
                data-testid="workflow-share-outputs-unread-dot"
                aria-hidden="true"
              />
              <span
                v-if="outputsCount > 0"
                class="co-share-outputs-count co-share-mono"
              >
                {{ outputsCount }}
              </span>
            </AButton>

            <ColabOneTooltip
              :title="
                colabOneEffectiveAppearance === 'dark'
                  ? t('nav.switchLight')
                  : t('nav.switchDark')
              "
              placement="bottom"
            >
              <button
                type="button"
                class="co-share-icon-btn"
                :aria-label="
                  colabOneEffectiveAppearance === 'dark'
                    ? t('nav.switchLight')
                    : t('nav.switchDark')
                "
                data-testid="workflow-share-theme-toggle"
                @click="toggleAppearance($event)"
              >
                <PhSun
                  v-if="colabOneEffectiveAppearance === 'dark'"
                  :size="17"
                />
                <PhMoon v-else :size="17" />
              </button>
            </ColabOneTooltip>

            <LanguageSwitcher mode="topbar" />
          </div>
        </div>
      </header>

      <!-- Dedicated Scrollable Guest Viewport -->
      <div class="co-share-scroll">
        <!-- Main Guest Surface -->
        <main class="co-share-main">
        <!-- Session Expired / Revoked Card -->
        <section
          v-if="sessionExpired"
          class="co-share-expired-wrap"
          role="alert"
          data-testid="workflow-share-expired-card"
        >
          <div class="co-share-expired-card">
            <div class="co-share-expired-emblem" aria-hidden="true">
              <PhLinkBreak :size="30" weight="duotone" />
            </div>
            <h2 class="co-share-expired-title">
              {{ t("workflowShare.guestExpiredTitle") }}
            </h2>
            <p class="co-share-expired-desc">
              {{ t("workflowShare.guestExpiredDesc") }}
            </p>
            <AButton
              type="primary"
              :loading="checkingSession"
              data-testid="workflow-share-recheck-btn"
              @click="recheckSessionStatus"
            >
              <template #icon><PhArrowsClockwise :size="15" /></template>
              {{ t("workflowShare.guestRefreshBtn") }}
            </AButton>
          </div>
        </section>

        <!-- Active Guest Workflow Studio -->
        <template v-else>
          <section class="co-share-hero">
            <p class="co-share-hero-subtitle">
              {{ t("workflowShare.guestSubtitle") }}
            </p>
            <span
              v-if="!initialLoading && studioWorkflowCount > 0"
              class="co-share-workflow-count-pill"
              data-testid="workflow-share-workflow-count"
            >
              <PhSparkle :size="13" weight="duotone" aria-hidden="true" />
              <span>{{
                t("workflowShare.guestWorkflowCount", {
                  count: studioWorkflowCount,
                })
              }}</span>
            </span>
          </section>

          <!-- Paused by Host Banner -->
          <div
            v-if="!connectionLost && !initialLoading && sharePaused"
            class="co-share-banner is-busy"
            role="status"
            data-testid="workflow-share-paused-banner"
          >
            <div class="co-share-banner-icon" aria-hidden="true">
              <PhPauseCircle :size="20" weight="duotone" />
            </div>
            <div class="co-share-banner-copy">
              <strong>{{ t("workflowShare.guestPausedTitle") }}</strong>
              <p>{{ t("workflowShare.guestPausedDesc") }}</p>
            </div>
          </div>

          <!-- Compact Guest Cloud GPU & CU Control Card -->
          <section
            v-if="!connectionLost && !initialLoading && !sharePaused"
            class="co-share-gpu-card"
            :class="{
              'is-ready': gpuReady,
              'is-exhausted': shareCuExhausted,
              'is-disabled': !shareAllowGpuUse,
            }"
            data-testid="workflow-share-gpu-card"
          >
            <div class="co-share-gpu-top">
              <div class="co-share-gpu-identity">
                <span
                  class="co-share-gpu-icon"
                  :class="{
                    'is-nvidia': Boolean(
                      gpuReady && resolveColabOneGpuBrand(snapshot.runtime.gpu?.name),
                    ),
                  }"
                  aria-hidden="true"
                >
                  <ColabOneBrandIcon
                    v-if="gpuReady && resolveColabOneGpuBrand(snapshot.runtime.gpu?.name)"
                    :name="resolveColabOneGpuBrand(snapshot.runtime.gpu?.name)!"
                    :size="18"
                  />
                  <PhCpu v-else :size="18" weight="duotone" />
                </span>
                <div class="co-share-gpu-heading">
                  <div class="co-share-gpu-title-row">
                    <strong class="co-share-gpu-name">
                      {{
                        gpuReady && snapshot.runtime.gpu?.name
                          ? snapshot.runtime.gpu.name
                          : shareIsSharedGpu
                            ? t("workflowShare.guestGpuHostStoppedTitle")
                            : shareIsDedicatedGpu
                              ? t("workflowShare.guestGpuDedicatedIdleTitle")
                              : t("workflowShare.guestGpuIdleTitle")
                      }}
                    </strong>
                    <ATag
                      v-if="!shareAllowGpuUse"
                      color="default"
                      :bordered="false"
                      class="co-share-gpu-tag"
                    >
                      {{ t("workflowShare.guestGpuTagDisabled") }}
                    </ATag>
                    <ATag
                      v-else-if="shareCuExhausted"
                      color="error"
                      :bordered="false"
                      class="co-share-gpu-tag"
                    >
                      {{ t("workflowShare.guestCuTagExhausted") }}
                    </ATag>
                    <ATag
                      v-else-if="gpuReady"
                      color="success"
                      :bordered="false"
                      class="co-share-gpu-tag"
                    >
                      {{ t("workflowShare.guestStatusReady") }}
                    </ATag>
                    <ATag
                      v-else-if="shareGpuStarting"
                      color="processing"
                      :bordered="false"
                      class="co-share-gpu-tag is-starting"
                    >
                      <span
                        class="co-share-status-spinner is-tag"
                        aria-hidden="true"
                      />
                      <span>{{ t("workflowShare.guestStatusStarting") }}</span>
                    </ATag>
                    <ATag
                      v-else
                      color="default"
                      :bordered="false"
                      class="co-share-gpu-tag"
                    >
                      {{ t("workflowShare.guestGpuTagStopped") }}
                    </ATag>
                    <ATag
                      v-if="gpuReady && shareIsDedicatedGpu && shareOwnsActiveGpu"
                      color="blue"
                      :bordered="false"
                      class="co-share-gpu-tag"
                      data-testid="workflow-share-gpu-dedicated-badge"
                    >
                      {{ t("workflowShare.guestGpuDedicatedOwnedBadge") }}
                    </ATag>
                    <ATag
                      v-else-if="gpuReady && shareIsSharedGpu"
                      color="cyan"
                      :bordered="false"
                      class="co-share-gpu-tag"
                      data-testid="workflow-share-gpu-hosted-badge"
                    >
                      {{ t("workflowShare.guestGpuHostedBadge") }}
                    </ATag>
                  </div>
                </div>
              </div>

              <!-- Share-Scoped CU Quota Display -->
              <div
                v-if="shareAllowGpuUse || shareCuUsed > 0"
                class="co-share-cu-box"
                :class="`is-${shareCuTone}`"
                data-testid="workflow-share-cu-box"
              >
                <div class="co-share-cu-meta">
                  <span class="co-share-cu-numbers">
                    <template v-if="shareCuLimit > 0">
                      {{
                        t("workflowShare.guestCuUsageRatio", {
                          used: shareCuUsed.toFixed(2),
                          limit: shareCuLimit.toFixed(
                            Number.isInteger(shareCuLimit) ? 0 : 2,
                          ),
                        })
                      }}
                    </template>
                    <template v-else>
                      {{
                        t("workflowShare.guestCuUsageUnlimited", {
                          used: shareCuUsed.toFixed(2),
                        })
                      }}
                    </template>
                  </span>
                  <span
                    v-if="gpuReady && shareRatePerHour > 0"
                    class="co-share-cu-rate"
                  >
                    {{
                      t("workflowShare.guestCuRateLabel", {
                        rate: shareRatePerHour.toFixed(2),
                      })
                    }}
                    <template v-if="shareRemainingEstText">
                      · {{ shareRemainingEstText }}
                    </template>
                  </span>
                </div>
                <AProgress
                  v-if="shareCuLimit > 0"
                  :percent="shareCuPercent"
                  :show-info="false"
                  size="small"
                  :status="
                    shareCuTone === 'exhausted'
                      ? 'exception'
                      : shareCuTone === 'warn'
                        ? 'active'
                        : 'normal'
                  "
                  :stroke-color="
                    shareCuTone === 'exhausted'
                      ? '#ef4444'
                      : shareCuTone === 'warn'
                        ? '#f59e0b'
                        : '#3b82f6'
                  "
                  class="co-share-cu-progress"
                />
              </div>
            </div>

            <!-- Starting progress bar when allocation is active -->
            <div
              v-if="shareGpuStarting && !gpuReady"
              class="co-share-gpu-op"
              role="status"
              data-testid="workflow-share-gpu-starting"
            >
              <div class="co-share-gpu-op-main">
                <ASpin
                  size="small"
                  class="co-share-gpu-op-spinner"
                  data-testid="workflow-share-gpu-starting-spinner"
                />
                <div class="co-share-gpu-op-copy">
                  <strong>{{
                    shareRuntimeOp?.title
                      ? tb(shareRuntimeOp.title)
                      : t("workflowShare.guestStatusStarting")
                  }}</strong>
                  <span v-if="shareRuntimeOp?.detail">{{
                    tb(shareRuntimeOp.detail)
                  }}</span>
                </div>
              </div>
              <AButton
                v-if="shareRuntimeOp?.cancellable"
                size="small"
                danger
                :loading="gpuActionBusy"
                class="co-share-gpu-op-cancel"
                data-testid="workflow-share-gpu-cancel-btn"
                @click="handleGuestCancelStartGpu"
              >
                {{ t("workflowShare.guestGpuCancelBtn") }}
              </AButton>
            </div>

            <!-- Restricted / Exhausted notices -->
            <div
              v-if="!shareAllowGpuUse"
              class="co-share-gpu-note"
              data-testid="workflow-share-gpu-disabled-note"
            >
              <PhWarningCircle :size="15" weight="fill" aria-hidden="true" />
              <span>
                {{ t("workflowShare.guestGpuDisabledHint") }}
                <template v-if="shareAllowExternalApi">
                  {{ t("workflowShare.guestApiFallbackHint") }}
                </template>
              </span>
            </div>
            <div
              v-else-if="shareCuExhausted"
              class="co-share-gpu-note is-danger"
              data-testid="workflow-share-cu-exhausted-note"
            >
              <PhWarningCircle :size="15" weight="fill" aria-hidden="true" />
              <span>
                {{
                  t("workflowShare.guestCuExhaustedBanner", {
                    used: shareCuUsed.toFixed(2),
                    limit: shareCuLimit.toFixed(
                      Number.isInteger(shareCuLimit) ? 0 : 2,
                    ),
                  })
                }}
              </span>
            </div>

            <!-- Interactive Guest GPU Control Row (Dedicated GPU mode only) -->
            <div
              v-if="shareIsDedicatedGpu"
              class="co-share-gpu-controls"
              data-testid="workflow-share-gpu-controls"
            >
              <div class="co-share-gpu-field">
                <span class="co-share-gpu-field-label">
                  {{ t("device.gpuModelLabel") }}
                </span>
                <ASelect
                  :value="selectedShareGpu"
                  size="middle"
                  class="co-share-gpu-select"
                  :disabled="gpuReady || shareGpuStarting || gpuSettingsBusy"
                  :dropdown-match-select-width="false"
                  data-testid="workflow-share-gpu-select"
                  @change="(val) => onGuestGpuSelectChange(String(val))"
                >
                  <ASelectOption
                    v-for="opt in shareGpuOptions"
                    :key="opt.value"
                    :value="opt.value"
                  >
                    {{ opt.label }}
                  </ASelectOption>
                </ASelect>
              </div>

              <div class="co-share-gpu-field">
                <span class="co-share-gpu-field-label">
                  {{ t("device.idleReleaseLabel") }}
                </span>
                <ASelect
                  :value="selectedShareIdlePolicy"
                  size="middle"
                  class="co-share-idle-select"
                  :disabled="gpuSettingsBusy || (gpuReady && !shareOwnsActiveGpu)"
                  :dropdown-match-select-width="false"
                  data-testid="workflow-share-idle-select"
                  @change="(val) => onGuestIdlePolicyChange(String(val))"
                >
                  <ASelectOption
                    v-for="opt in shareIdlePolicyOptions"
                    :key="opt.value"
                    :value="opt.value"
                  >
                    {{ opt.label }}
                  </ASelectOption>
                </ASelect>
              </div>

              <div class="co-share-gpu-actions">
                <ColabOneTooltip
                  v-if="!gpuReady"
                  :title="shareGpuStartDisabledReason"
                >
                  <AButton
                    type="primary"
                    :loading="gpuActionBusy || shareGpuStarting"
                    :disabled="
                      gpuActionBusy ||
                      shareGpuStarting ||
                      Boolean(shareGpuStartDisabledReason)
                    "
                    data-testid="workflow-share-gpu-start-btn"
                    @click="handleGuestStartGpu"
                  >
                    <template #icon><PhPlay :size="14" weight="fill" /></template>
                    {{ t("workflowShare.guestGpuStartBtn") }}
                  </AButton>
                </ColabOneTooltip>

                <template v-else>
                  <APopconfirm
                    v-if="shareCanStopGpu"
                    :title="t('workflowShare.guestGpuStopConfirm')"
                    :ok-text="t('workflowShare.guestGpuStopBtn')"
                    :cancel-text="t('common.cancel')"
                    :ok-button-props="{ danger: true }"
                    placement="topRight"
                    @confirm="handleGuestStopGpu"
                  >
                    <AButton
                      danger
                      :loading="gpuActionBusy"
                      data-testid="workflow-share-gpu-stop-btn"
                    >
                      <template #icon><PhStop :size="14" weight="fill" /></template>
                      {{ t("workflowShare.guestGpuStopBtn") }}
                    </AButton>
                  </APopconfirm>
                  <ColabOneTooltip
                    v-else
                    :title="shareGpuStopDisabledReason"
                  >
                    <AButton
                      danger
                      disabled
                      data-testid="workflow-share-gpu-stop-btn"
                    >
                      <template #icon><PhStop :size="14" weight="fill" /></template>
                      {{ t("workflowShare.guestGpuStopBtn") }}
                    </AButton>
                  </ColabOneTooltip>
                </template>
              </div>
            </div>
          </section>

          <!-- Contextual Status Banner -->
          <div
            v-if="connectionLost"
            class="co-share-banner is-reconnecting"
            role="status"
            data-testid="workflow-share-disconnected-banner"
          >
            <div class="co-share-banner-icon" aria-hidden="true">
              <PhWifiSlash :size="19" weight="duotone" />
            </div>
            <div class="co-share-banner-copy">
              <strong>{{ t("workflowShare.guestDisconnectedTitle") }}</strong>
              <p>{{ t("workflowShare.guestDisconnectedDesc") }}</p>
            </div>
            <AButton
              size="small"
              class="co-share-banner-action"
              :loading="retryingConnection || checkingSession"
              data-testid="workflow-share-retry-btn"
              @click="retryConnection"
            >
              {{ t("common.retry") }}
            </AButton>
          </div>
          <div
            v-else-if="
              !initialLoading &&
              !sharePaused &&
              !gpuReady &&
              !shareGpuStarting &&
              shareIsSharedGpu &&
              !shareCuExhausted
            "
            class="co-share-banner is-offline"
            role="status"
            data-testid="workflow-share-offline-banner"
          >
            <div class="co-share-banner-icon" aria-hidden="true">
              <PhWifiSlash :size="19" weight="duotone" />
            </div>
            <div class="co-share-banner-copy">
              <strong>{{ t("workflowShare.guestOfflineBannerTitle") }}</strong>
              <p>
                {{ t("workflowShare.guestOfflineBannerDesc") }}
                <template v-if="shareAllowExternalApi">
                  {{ t("workflowShare.guestApiFallbackHint") }}
                </template>
              </p>
            </div>
          </div>
          <div
            v-else-if="!initialLoading && gpuReady && hostAutoReleaseArmed"
            class="co-share-banner is-busy"
            role="status"
            data-testid="workflow-share-autorelease-blocked-banner"
          >
            <div class="co-share-banner-icon" aria-hidden="true">
              <PhHourglassMedium :size="19" weight="duotone" />
            </div>
            <div class="co-share-banner-copy">
              <strong>{{
                t("workflowShare.guestQueueHostAutoReleaseBlocked")
              }}</strong>
            </div>
          </div>
          <div
            v-else-if="!initialLoading && isBusyOther && !hasGuestActiveQueue"
            class="co-share-banner is-busy"
            role="status"
            data-testid="workflow-share-busy-banner"
          >
            <div class="co-share-banner-icon" aria-hidden="true">
              <PhHourglassMedium :size="19" weight="duotone" />
            </div>
            <div class="co-share-banner-copy">
              <strong>{{ t("workflowShare.guestBusyOtherBannerTitle") }}</strong>
              <p>{{ t("workflowShare.guestBusyOtherBannerDesc") }}</p>
            </div>
          </div>
          <div
            v-else-if="
              !initialLoading &&
              gpuReady &&
              !isBusyOther &&
              !hostAutoReleaseArmed &&
              !hasGuestActiveQueue &&
              hasOtherRunningWorkflow &&
              shareQueueView.supported
            "
            class="co-share-banner is-info"
            role="status"
            data-testid="workflow-share-other-running-banner"
          >
            <div class="co-share-banner-icon" aria-hidden="true">
              <PhQueue :size="19" weight="duotone" />
            </div>
            <div class="co-share-banner-copy">
              <strong>{{
                t("workflowShare.guestQueueOtherRunningHint")
              }}</strong>
            </div>
          </div>

          <!-- Shared ComfyPanel (Workflow Cards + Parameter Drawer + Outputs Drawer) -->
          <ComfyPanel
            v-if="!(connectionLost && !hasSnapshot)"
            :key="activeShareId || 'pending'"
            ref="comfyPanelRef"
            :state="snapshot"
            :loading="initialLoading"
            :share-mode="true"
            :share-busy-other="isBusyOther"
            :share-drive-export-ready="shareDriveExportReady"
            :share-local-api-drive-export-ready="shareLocalApiDriveExportReady"
            :clock-now="clockNow"
            :snapshot-at="snapshotAt"
            @sync="syncNow"
            @notify="handleNotify"
            @error="handleError"
            @clear-error="handleClearError"
            @drawer-state="onComfyDrawerState"
            @guest-activity="comfyGuestActivity = $event"
          />
        </template>
      </main>

        <!-- Minimal Footer -->
        <footer class="co-share-footer">
          <span>{{ t("workflowShare.guestFooter") }}</span>
        </footer>
      </div>

      <!-- Pinned Bottom Latest Completed Workflow Entry Banner -->
      <div
        v-if="latestCompletedDockBanner"
        class="co-share-completed-dock"
        role="status"
        aria-live="polite"
        data-testid="comfy-latest-completed-banner"
      >
        <ACard size="small" class="co-share-completed-card">
          <div class="co-share-completed-row">
            <div class="co-share-completed-main">
              <span class="co-share-completed-icon" aria-hidden="true">
                <PhCheckCircle :size="18" weight="duotone" />
              </span>
              <span
                class="co-share-completed-text"
                data-testid="comfy-latest-completed-text"
              >
                {{ latestCompletedDockBanner.summaryText }}
              </span>
              <ATag
                v-if="latestCompletedDockBanner.countText"
                color="success"
                :bordered="false"
                class="co-share-completed-count"
                data-testid="comfy-latest-completed-count"
              >
                {{ latestCompletedDockBanner.countText }}
              </ATag>
            </div>
            <div class="co-share-completed-actions">
              <AButton
                type="primary"
                size="small"
                class="co-share-completed-view-btn"
                data-testid="comfy-latest-completed-view-btn"
                @click="openLatestCompletedDockOutput"
              >
                <template #icon><PhImage :size="14" /></template>
                {{ latestCompletedDockBanner.viewBtnLabel }}
              </AButton>
              <AButton
                size="small"
                class="co-share-completed-dismiss-btn"
                :aria-label="t('comfy.latestCompletedDismissAria')"
                data-testid="comfy-latest-completed-dismiss-btn"
                @click="dismissLatestCompletedDockBanner"
              >
                {{ t("comfy.latestCompletedDismissBtn") }}
              </AButton>
            </div>
          </div>
        </ACard>
      </div>
    </div>

    <!-- Guest Per-Share Independent Notification Settings Modal -->
    <ColabOneGuestNotificationsModal
      v-if="!sessionExpired"
      v-model:open="guestNotificationsModalOpen"
      :settings="guestEffectiveNotifications"
      :disabled="sharePaused || (connectionLost && !hasSnapshot)"
      :browser-permission="browserNotify.permission.value"
      :browser-prefs="browserNotify.prefs.value"
      @updated="handleGuestNotificationsUpdated"
      @toggle-browser="handleGuestToggleBrowserNotify"
      @toggle-browser-unfocused="handleGuestToggleBrowserUnfocused"
      @request-browser-permission="handleGuestRequestBrowserPermission"
      @test-browser="handleGuestTestBrowserNotify"
      @notify="handleNotify"
    />

    <!-- Guest Per-Share External AI Provider Configuration Modal -->
    <ColabOneAIProviderModal
      v-if="!sessionExpired && shareAllowExternalApi"
      v-model:open="guestApiModalOpen"
      :providers="guestEffectiveAiProviders"
      @updated="handleGuestAiProvidersUpdated"
      @notify="handleNotify"
    />

    <ColabOneToastHost
      :items="toastManager.items.value"
      placement="top"
      :top-offset-px="activeToastTopOffsetPx"
      :left-offset-px="toastHorizontalBounds.leftOffsetPx"
      :right-offset-px="toastHorizontalBounds.rightOffsetPx"
      @pause="toastManager.pause"
      @resume="toastManager.resume"
      @dismiss="toastManager.dismiss"
    />

    <ColabOneSelectTooltipHost />
  </AConfigProvider>
</template>

<style scoped>
.co-share-shell {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  background: var(--co-canvas);
  color: var(--co-text);
}

.co-share-mono {
  font-family: var(--co-font-mono);
  font-variant-numeric: tabular-nums;
}

/* Flex-Pinned Opaque Header (avoids iOS WebKit sticky + backdrop-filter tile tearing) */
.co-share-header {
  position: relative;
  z-index: 2;
  flex-shrink: 0;
  padding-top: var(--co-safe-top, 0px);
  background-color: var(--co-canvas);
  background-image:
    radial-gradient(
      760px 280px at 18% -12%,
      rgba(59, 130, 246, 0.11),
      transparent 70%
    ),
    radial-gradient(
      620px 260px at 84% -8%,
      rgba(99, 102, 241, 0.08),
      transparent 72%
    );
  background-repeat: no-repeat;
  background-size: 100% 360px;
  background-position: top center;
  border-bottom: 1px solid var(--co-border-secondary);
}

:root[data-theme="dark"] .co-share-header {
  background-image:
    radial-gradient(
      760px 280px at 18% -12%,
      rgba(59, 130, 246, 0.16),
      transparent 70%
    ),
    radial-gradient(
      620px 260px at 84% -8%,
      rgba(129, 140, 248, 0.12),
      transparent 72%
    );
}

/* Dedicated Single-Layer Opaque Scroll Viewport (z-index: auto avoids trapping fixed descendants) */
.co-share-scroll {
  flex: 1 1 auto;
  min-height: 0;
  width: 100%;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior-y: contain;
  -webkit-overflow-scrolling: touch;
  display: flex;
  flex-direction: column;
  background-color: var(--co-canvas);
  background-image:
    radial-gradient(
      760px 280px at 18% -104px,
      rgba(59, 130, 246, 0.11),
      transparent 70%
    ),
    radial-gradient(
      620px 260px at 84% -92px,
      rgba(99, 102, 241, 0.08),
      transparent 72%
    );
  background-repeat: no-repeat;
  background-size: 100% 320px;
  background-position: top center;
  background-attachment: local;
}

:root[data-theme="dark"] .co-share-scroll {
  background-image:
    radial-gradient(
      760px 280px at 18% -104px,
      rgba(59, 130, 246, 0.16),
      transparent 70%
    ),
    radial-gradient(
      620px 260px at 84% -92px,
      rgba(129, 140, 248, 0.12),
      transparent 72%
    );
}

.co-share-header-inner {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 12px clamp(16px, 3vw, 32px);
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}

.co-share-brand-group {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
}

.co-share-brand-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  overflow: hidden;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow:
    0 1px 3px rgba(15, 23, 42, 0.12),
    0 0 0 1px rgba(15, 23, 42, 0.06);
}

:root[data-theme="dark"] .co-share-brand-icon {
  box-shadow:
    0 2px 6px rgba(0, 0, 0, 0.4),
    0 0 0 1px rgba(255, 255, 255, 0.08);
}

.co-share-brand-icon :deep(svg) {
  width: 100%;
  height: 100%;
  display: block;
}

.co-share-title-stack {
  min-width: 0;
  flex: 1 1 auto;
}

.co-share-title-row {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 8px 10px;
  min-width: 0;
}

.co-share-title {
  flex: 0 1 auto;
  min-width: 0;
  margin: 0;
  font-size: 17px;
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 1.3;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

/* Status Pill */
.co-share-status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 24px;
  max-width: 100%;
  min-width: 0;
  box-sizing: border-box;
  padding: 0 10px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  white-space: nowrap;
  overflow: hidden;
  flex-shrink: 0;
}

.co-share-status-pill > span:last-child {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-share-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 9999px;
  background: currentColor;
  flex-shrink: 0;
}

.co-share-status-spinner {
  width: 11px;
  height: 11px;
  border-radius: 9999px;
  border: 1.8px solid color-mix(in srgb, currentColor 28%, transparent);
  border-top-color: currentColor;
  flex-shrink: 0;
  animation: co-share-spin 0.85s linear infinite;
}

.co-share-status-spinner.is-tag {
  width: 10px;
  height: 10px;
  border-width: 1.6px;
}

@keyframes co-share-spin {
  to {
    transform: rotate(360deg);
  }
}

.co-share-status-pill.is-ready {
  color: var(--co-success-text);
  background: var(--co-success-bg);
  border-color: var(--co-success-border);
}

.co-share-status-pill.is-running {
  color: var(--co-accent-strong);
  background: var(--co-selected);
  border-color: rgba(59, 130, 246, 0.34);
}

.co-share-status-pill.is-running .co-share-status-dot {
  animation: co-share-pulse 1.5s ease-in-out infinite;
}

.co-share-status-pill.is-busy {
  color: var(--co-warning-text);
  background: var(--co-warning-bg);
  border-color: var(--co-warning-border);
}

.co-share-status-pill.is-reconnecting {
  color: var(--co-warning-text);
  background: var(--co-warning-bg);
  border-color: var(--co-warning-border);
}

.co-share-status-pill.is-reconnecting .co-share-status-dot {
  animation: co-share-pulse 1.5s ease-in-out infinite;
}

.co-share-status-pill.is-offline {
  color: var(--co-muted);
  background: var(--co-track);
  border-color: var(--co-border);
}

@keyframes co-share-pulse {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.45;
    transform: scale(0.8);
  }
}

/* Header Right Controls */
.co-share-header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.co-share-header-actions :deep(.co-locale-trigger) {
  height: 38px;
}

.co-share-outputs-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 38px;
  padding: 0 14px;
  border-radius: 9999px;
  font-weight: 500;
}

.co-share-outputs-btn.is-running {
  border-color: rgba(59, 130, 246, 0.45);
}

.co-share-outputs-pulse {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.co-share-outputs-spinner {
  width: 13px;
  height: 13px;
  color: var(--co-accent, #3b82f6);
  animation: co-share-outputs-arc-spin 4s linear infinite;
}

:root[data-theme="dark"] .co-share-outputs-spinner {
  color: var(--co-accent-strong, #60a5fa);
}

@keyframes co-share-outputs-arc-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

.co-share-outputs-unread-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #3b82f6;
  box-shadow: 0 0 0 2.5px color-mix(in srgb, #3b82f6 28%, transparent);
  flex-shrink: 0;
}

.co-share-outputs-count {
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

:root[data-theme="dark"] .co-share-outputs-count {
  background: rgba(59, 130, 246, 0.24);
  color: var(--co-accent-strong);
}

.co-share-icon-btn {
  width: 38px;
  height: 38px;
  border-radius: 9999px;
  border: 1px solid transparent;
  background: var(--co-track);
  color: var(--co-secondary-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    color 0.16s ease,
    transform 0.12s ease;
}

:root[data-theme="dark"] .co-share-icon-btn {
  border-color: var(--co-border-secondary);
}

.co-share-icon-btn:hover {
  background: var(--co-hover);
  color: var(--co-text);
}

.co-share-icon-btn:active {
  transform: scale(0.95);
}

.co-share-icon-btn:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: 2px;
}

/* Main Content Area */
.co-share-main {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 24px clamp(16px, 3vw, 32px) 40px;
  box-sizing: border-box;
  flex: 1 0 auto;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.co-share-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 16px;
}

.co-share-hero-subtitle {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: var(--co-secondary-text);
}

.co-share-workflow-count-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  padding: 0 11px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 500;
  color: var(--co-accent-strong);
  background: var(--co-selected);
  border: 1px solid rgba(59, 130, 246, 0.22);
  white-space: nowrap;
}

/* Contextual Status Banner */
.co-share-banner {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 14px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  box-shadow: var(--co-card-shadow);
}

.co-share-banner.is-offline {
  border-color: var(--co-border);
  background: var(--co-subtle);
}

.co-share-banner.is-busy,
.co-share-banner.is-reconnecting {
  border-color: var(--co-warning-border);
  background: var(--co-warning-bg);
}

.co-share-banner.is-info {
  border-color: color-mix(in srgb, var(--co-accent) 32%, var(--co-border));
  background: var(--co-selected);
}

.co-share-banner-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
  background: var(--co-track);
  color: var(--co-secondary-text);
}

.co-share-banner.is-busy .co-share-banner-icon,
.co-share-banner.is-reconnecting .co-share-banner-icon {
  background: rgba(245, 158, 11, 0.16);
  color: var(--co-warning-text);
}

.co-share-banner.is-info .co-share-banner-icon {
  background: color-mix(in srgb, var(--co-accent) 16%, transparent);
  color: var(--co-accent-strong);
}

.co-share-banner-copy {
  min-width: 0;
  flex: 1;
  align-self: center;
}

.co-share-banner-copy strong {
  display: block;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--co-text);
}

.co-share-banner.is-busy .co-share-banner-copy strong,
.co-share-banner.is-reconnecting .co-share-banner-copy strong {
  color: var(--co-warning-text);
}

.co-share-banner.is-info .co-share-banner-copy strong {
  color: var(--co-accent-strong);
}

.co-share-banner-copy p {
  margin: 3px 0 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--co-secondary-text);
}

.co-share-banner-action {
  flex-shrink: 0;
  align-self: center;
}

/* Expired / Revoked Centered Card */
.co-share-expired-wrap {
  flex: 1 0 auto;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 36px 0 48px;
}

.co-share-expired-card {
  width: 100%;
  max-width: 440px;
  padding: 32px 28px;
  border-radius: 18px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  box-shadow: var(--co-card-shadow);
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.co-share-expired-emblem {
  width: 56px;
  height: 56px;
  border-radius: 16px;
  display: grid;
  place-items: center;
  background: var(--co-warning-bg);
  border: 1px solid var(--co-warning-border);
  color: var(--co-warning-text);
  margin-bottom: 4px;
}

.co-share-expired-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: var(--co-text);
}

.co-share-expired-desc {
  margin: 0 0 8px;
  font-size: 13.5px;
  line-height: 1.65;
  color: var(--co-secondary-text);
}

/* Minimal Footer */
.co-share-footer {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 14px clamp(16px, 3vw, 32px) calc(24px + var(--co-safe-bottom, 0px));
  box-sizing: border-box;
  text-align: center;
  font-size: 12px;
  color: var(--co-muted);
}

.co-share-shell.has-completed-dock .co-share-footer {
  padding-bottom: 20px;
}

/* Flex-Pinned Bottom Completed Workflow Dock (sits outside .co-share-scroll) */
.co-share-completed-dock {
  position: relative;
  z-index: 2;
  flex-shrink: 0;
  width: 100%;
  padding: 8px clamp(16px, 3vw, 32px) calc(12px + var(--co-safe-bottom, 0px));
  box-sizing: border-box;
  background: var(--co-canvas);
  border-top: 1px solid var(--co-border-secondary);
}

.co-share-completed-card {
  max-width: 1120px;
  margin: 0 auto;
  border-color: color-mix(in srgb, var(--co-success) 38%, var(--co-border));
  background: color-mix(in srgb, var(--co-success) 7%, var(--co-subtle));
}

.co-share-completed-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  flex-wrap: wrap;
}

.co-share-completed-main {
  display: flex;
  align-items: center;
  flex: 1 1 260px;
  min-width: 0;
  flex-wrap: wrap;
  gap: 6px 8px;
}

.co-share-completed-main :deep(.ant-tag) {
  margin-inline-end: 0;
}

.co-share-completed-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--co-success);
  flex-shrink: 0;
}

.co-share-completed-text {
  font-size: 13px;
  font-weight: 560;
  color: var(--co-text);
  font-variant-numeric: tabular-nums;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.co-share-completed-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  margin-left: auto;
}

.co-share-completed-view-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-weight: 500;
}

@media (max-width: 680px) {
  .co-share-completed-dock {
    padding: 8px 14px calc(10px + var(--co-safe-bottom, 0px));
  }

  .co-share-completed-row {
    gap: 8px;
  }

  .co-share-completed-actions {
    width: 100%;
    justify-content: flex-end;
    margin-left: 0;
  }
}

@media (max-width: 680px) {
  .co-share-header-inner {
    padding: 10px 14px;
    gap: 8px;
  }

  .co-share-brand-icon {
    width: 30px;
    height: 30px;
    border-radius: 9px;
  }

  .co-share-title-row {
    flex-wrap: wrap;
    gap: 4px 8px;
  }

  .co-share-title {
    font-size: 15px;
  }

  .co-share-outputs-btn {
    height: 34px;
    padding: 0 11px;
    font-size: 13px;
  }

  .co-share-icon-btn {
    width: 34px;
    height: 34px;
  }

  .co-share-header-actions :deep(.co-locale-trigger) {
    height: 34px;
  }

  .co-share-main {
    padding: 16px 14px 32px;
    gap: 14px;
  }
}

@media (max-width: 560px) {
  .co-share-banner {
    flex-wrap: wrap;
  }

  .co-share-banner-copy {
    flex: 1 1 calc(100% - 46px);
  }

  .co-share-banner-action {
    margin-left: 46px;
  }
}

@media (max-width: 520px) {
  .co-share-outputs-label {
    display: none;
  }

  .co-share-outputs-btn {
    padding-inline: 10px !important;
  }

  .co-share-outputs-btn.is-compact-icon {
    width: 34px;
    min-width: 34px;
    padding-inline: 0 !important;
    justify-content: center;
    gap: 0;
  }
}

@media (max-width: 440px) {
  .co-share-status-pill {
    height: 22px;
    padding: 0 8px;
    font-size: 11px;
  }
}

.co-share-api-btn {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 38px;
  padding: 0 13px;
  border-radius: 9999px;
  font-weight: 500;
  white-space: nowrap;
}

.co-share-api-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: #22c55e;
  box-shadow: 0 0 0 2px rgba(34, 197, 94, 0.22);
  flex-shrink: 0;
}

/* Guest Cloud GPU & CU Control Card */
.co-share-gpu-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 14px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  box-shadow: var(--co-card-shadow);
}

.co-share-gpu-card.is-ready {
  border-color: color-mix(in srgb, #22c55e 28%, var(--co-border-secondary));
}

.co-share-gpu-card.is-exhausted {
  border-color: color-mix(in srgb, #ef4444 38%, var(--co-border-secondary));
}

.co-share-gpu-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.co-share-gpu-identity {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.co-share-gpu-icon {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: color-mix(in srgb, var(--co-accent) 12%, transparent);
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-share-gpu-icon.is-nvidia {
  background: rgba(116, 183, 27, 0.12);
  border: 1px solid rgba(116, 183, 27, 0.28);
}

:root[data-theme="dark"] .co-share-gpu-icon.is-nvidia {
  background: rgba(116, 183, 27, 0.16);
  border-color: rgba(116, 183, 27, 0.34);
}

.co-share-gpu-heading {
  min-width: 0;
}

.co-share-gpu-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-share-gpu-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--co-text);
}

.co-share-gpu-tag {
  margin-inline-end: 0;
  font-size: 12px;
}

.co-share-gpu-tag.is-starting {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.co-share-cu-box {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 200px;
  max-width: 340px;
  padding: 6px 10px;
  border-radius: 10px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
}

.co-share-cu-box.is-warn {
  border-color: color-mix(in srgb, #f59e0b 45%, var(--co-border-secondary));
}

.co-share-cu-box.is-exhausted {
  border-color: color-mix(in srgb, #ef4444 45%, var(--co-border-secondary));
}

.co-share-cu-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 12px;
}

.co-share-cu-numbers {
  font-weight: 600;
  color: var(--co-text);
  font-variant-numeric: tabular-nums;
}

.co-share-cu-rate {
  color: var(--co-secondary-text);
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
}

.co-share-cu-progress {
  margin: 0 !important;
  line-height: 1;
}

.co-share-gpu-op {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px 12px;
  flex-wrap: wrap;
  padding: 9px 12px;
  border-radius: 10px;
  background: color-mix(in srgb, var(--co-accent) 8%, transparent);
  border: 1px solid color-mix(in srgb, var(--co-accent) 22%, transparent);
  font-size: 12.5px;
}

.co-share-gpu-op-main {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1 1 200px;
}

.co-share-gpu-op-spinner {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  line-height: 1;
}

.co-share-gpu-op-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.co-share-gpu-op-copy strong,
.co-share-gpu-op-copy span {
  overflow-wrap: anywhere;
}

.co-share-gpu-op-copy span {
  color: var(--co-secondary-text);
  font-size: 12px;
}

.co-share-gpu-op-cancel {
  flex-shrink: 0;
  margin-left: auto;
}

.co-share-gpu-note {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 10px;
  font-size: 12.5px;
  color: var(--co-secondary-text);
  background: var(--co-subtle);
}

.co-share-gpu-note.is-danger {
  color: #dc2626;
  background: rgba(239, 68, 68, 0.08);
}

:root[data-theme="dark"] .co-share-gpu-note.is-danger {
  color: #fca5a5;
  background: rgba(239, 68, 68, 0.14);
}

.co-share-gpu-controls {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-wrap: wrap;
}

.co-share-gpu-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.co-share-gpu-field-label {
  font-size: 12px;
  color: var(--co-secondary-text);
}

.co-share-gpu-select {
  min-width: 210px;
}

.co-share-idle-select {
  min-width: 140px;
}

.co-share-gpu-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
}

@media (max-width: 680px) {
  .co-share-api-label {
    display: none;
  }

  .co-share-api-btn {
    width: 34px;
    min-width: 34px;
    height: 34px;
    padding: 0 !important;
    justify-content: center;
    gap: 0;
  }

  .co-share-api-btn .co-share-api-dot {
    position: absolute;
    top: 5px;
    right: 5px;
  }

  .co-share-cu-box {
    width: 100%;
    min-width: 0;
    max-width: none;
  }

  .co-share-gpu-controls {
    flex-direction: column;
    align-items: stretch;
  }

  .co-share-gpu-field {
    min-width: 0;
    width: 100%;
  }

  .co-share-gpu-select,
  .co-share-idle-select {
    width: 100%;
    min-width: 0;
  }

  .co-share-gpu-actions {
    margin-left: 0;
    justify-content: flex-end;
  }
}

@media (max-width: 420px) {
  .co-share-header-inner {
    padding: 9px 12px;
    gap: 6px;
  }

  .co-share-brand-group {
    gap: 8px;
  }

  .co-share-header-actions {
    gap: 5px;
  }

  .co-share-api-btn {
    width: 32px;
    min-width: 32px;
    height: 32px;
  }

  .co-share-outputs-btn {
    height: 32px;
  }

  .co-share-outputs-btn.is-compact-icon {
    width: 32px;
    min-width: 32px;
  }

  .co-share-icon-btn {
    width: 32px;
    height: 32px;
  }

  .co-share-header-actions :deep(.co-locale-trigger) {
    height: 32px;
  }
}
</style>
