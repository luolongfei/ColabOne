import {
  normalizeColabOneWorkflowPresetList,
} from "./colabOneOutputProvenance";
import type {
  ColabOneAnimeCacheGroup,
  ColabOneAnimeCastRecord,
  ColabOneAnimeProjectRecord,
  ColabOneAnimeSceneSpec,
  ColabOneAnimeShotSpec,
  ColabOneAudioAssetRecord,
  ColabOneAudioExtractCacheGroup,
  ColabOneAudioExtractCapabilities,
  ColabOneAudioExtractPoint,
  ColabOneAudioExtractProbeResult,
  ColabOneAudioExtractSam3PreviewResult,
  ColabOneAudioLibraryAssetPayload,
  ColabOneAudioLibraryListResponse,
  ColabOneOutputRunConfig,
  ColabOneWorkflowPreset,
} from "./types";
import {
  ColabOneDesktop,
  events,
  type ColabOneCloseBehaviorState,
  type ColabOneCloseRequest,
  type ColabOneLogDrawerState,
  type ColabOneMigrationAccountSummary,
  type ColabOneMigrationApplyRequest,
  type ColabOneMigrationApplyResult,
  type ColabOneMigrationCUUsageSummary,
  type ColabOneMigrationCredentialsSummary,
  type ColabOneMigrationDraftsSummary,
  type ColabOneMigrationExportRequest,
  type ColabOneMigrationExportResult,
  type ColabOneMigrationExportSummary,
  type ColabOneMigrationLibrarySummary,
  type ColabOneMigrationModuleSummary,
  type ColabOneMigrationPickResult,
  type ColabOneMigrationPreview,
  type ColabOneMigrationSettingsSummary,
  type ColabOneMigrationUIPrefs,
  type ColabOneRollbackVersion,
  type ColabOneUpdateState,
  type ColabOneWebConsoleState,
  type ColabOneWebConsoleTicket,
  type ColabOneWebConsoleUpdateRequest,
} from "./colabOneBridge";
import {
  COLABONE_WEB_AUTH_REQUIRED_EVENT,
  colabOneRuntimeCapabilities,
  colabOneWebCommandRaw,
  colabOneWebDownloadOutput,
  colabOneWebLogout,
  colabOneWebOpenDeferredTab,
  colabOneWebOpenExternalURL,
  colabOneWebOpenOutputShareURL,
  colabOneWebOutputPreviewURL,
  colabOneWebSessionExpired,
  colabOneWebSnapshotRaw,
  createColabOneDefaultWebConsoleState,
  fetchColabOneWebCapabilities,
  isColabOneDesktopRuntime,
  isColabOneWebRuntime,
  normalizeColabOneWebConsoleState,
  validateColabOneWebCanvasURL,
  validateColabOneWebExternalURL,
  validateColabOneWebOutputShareURL,
  type ColabOneWebCapabilities,
} from "./colabOneWebConsole";
import {
  COLABONE_OUTPUT_SHARE_AUTH_REQUIRED_EVENT,
  COLABONE_OUTPUT_SHARE_CLIENT_HEADER,
  COLABONE_OUTPUT_SHARE_CLIENT_HEADER_VALUE,
  COLABONE_OUTPUT_SHARE_ROUTE_PATH,
  colabOneOutputShareMode,
  colabOneOutputShareSessionExpired,
  colabOneWebCreateOutputShare,
  colabOneWebDeleteOutputShare,
  colabOneWebDownloadOutputsZipURL,
  colabOneWebGetOutputSharesState,
  colabOneWebRevokeOutputShare,
  createColabOneDefaultOutputShareListState,
  isColabOneOutputShareActive,
  isColabOneOutputSharePath,
  normalizeColabOneOutputShareListState,
  normalizeColabOneOutputShareSummary,
  triggerColabOneBrowserDownload,
  type ColabOneOutputShareCreateRequest,
  type ColabOneOutputShareGroupInput,
  type ColabOneOutputShareListState,
  type ColabOneOutputShareManifest,
  type ColabOneOutputShareManifestGroup,
  type ColabOneOutputShareManifestItem,
  type ColabOneOutputShareStatus,
  type ColabOneOutputShareSummary,
  type ColabOneOutputShareTTLMode,
} from "./colabOneOutputShare";
import {
  COLABONE_SHARE_AUTH_REQUIRED_EVENT,
  COLABONE_SHARE_CLIENT_HEADER,
  COLABONE_SHARE_CLIENT_VALUE,
  COLABONE_WORKFLOW_SHARE_GPU_TIERS,
  colabOneWebCreateWorkflowShare,
  colabOneWebDeleteWorkflowShare,
  colabOneWebGetWorkflowShareDetail,
  colabOneWebGetWorkflowSharesState,
  colabOneWebRevokeWorkflowShare,
  colabOneWebRunWorkflowShareAction,
  colabOneWebUpdateWorkflowShare,
  colabOneWorkflowShareCapabilities,
  colabOneWorkflowShareCommandRaw,
  colabOneWorkflowShareDownloadOutput,
  colabOneWorkflowShareDownloadOutputsZip,
  colabOneWorkflowShareDownloadOutputsZipURL,
  colabOneWorkflowShareId,
  colabOneWorkflowShareMode,
  colabOneWorkflowShareOutputPreviewURL,
  colabOneWorkflowShareSessionExpired,
  colabOneWorkflowShareSnapshotRaw,
  createColabOneDefaultWorkflowShareListState,
  fetchColabOneWorkflowShareCapabilities,
  isColabOneWorkflowShareActive,
  isColabOneWorkflowSharePath,
  normalizeColabOneWorkflowShareDetail,
  normalizeColabOneWorkflowShareListState,
  normalizeColabOneWorkflowShareSummary,
  resetColabOneWorkflowShareSnapshotCache,
  type ColabOneWorkflowShareActionKind,
  type ColabOneWorkflowShareActionRequest,
  type ColabOneWorkflowShareActionResult,
  type ColabOneWorkflowShareActiveTask,
  type ColabOneWorkflowShareCapabilities,
  type ColabOneWorkflowShareCreateRequest,
  type ColabOneWorkflowShareDetail,
  type ColabOneWorkflowShareGuestConfig,
  type ColabOneWorkflowShareListState,
  type ColabOneWorkflowShareStatus,
  type ColabOneWorkflowShareSummary,
  type ColabOneWorkflowShareTTLMode,
  type ColabOneWorkflowShareUpdateRequest,
  type ColabOneWorkflowShareWorkAvailability,
  type ColabOneWorkflowShareWorkItem,
} from "./colabOneWorkflowShare";
import type { ColabOneSnapshot } from "./types";

export {
  COLABONE_OUTPUT_SHARE_AUTH_REQUIRED_EVENT,
  COLABONE_OUTPUT_SHARE_CLIENT_HEADER,
  COLABONE_OUTPUT_SHARE_CLIENT_HEADER_VALUE,
  COLABONE_OUTPUT_SHARE_ROUTE_PATH,
  COLABONE_SHARE_AUTH_REQUIRED_EVENT,
  COLABONE_SHARE_CLIENT_HEADER,
  COLABONE_SHARE_CLIENT_VALUE,
  COLABONE_WORKFLOW_SHARE_GPU_TIERS,
  COLABONE_WEB_AUTH_REQUIRED_EVENT,
  colabOneOutputShareMode,
  colabOneOutputShareSessionExpired,
  colabOneRuntimeCapabilities,
  colabOneWebLogout,
  colabOneWebOpenDeferredTab,
  colabOneWebSessionExpired,
  colabOneWebCreateWorkflowShare,
  colabOneWebDeleteWorkflowShare,
  colabOneWebGetWorkflowShareDetail,
  colabOneWebGetWorkflowSharesState,
  colabOneWebRevokeWorkflowShare,
  colabOneWebRunWorkflowShareAction,
  colabOneWebUpdateWorkflowShare,
  colabOneWorkflowShareCapabilities,
  colabOneWorkflowShareId,
  colabOneWorkflowShareMode,
  colabOneWorkflowShareSessionExpired,
  createColabOneDefaultOutputShareListState,
  createColabOneDefaultWebConsoleState,
  createColabOneDefaultWorkflowShareListState,
  fetchColabOneWebCapabilities,
  fetchColabOneWorkflowShareCapabilities,
  isColabOneDesktopRuntime,
  isColabOneOutputShareActive,
  isColabOneOutputSharePath,
  isColabOneWebRuntime,
  isColabOneWorkflowShareActive,
  isColabOneWorkflowSharePath,
  normalizeColabOneOutputShareListState,
  normalizeColabOneOutputShareSummary,
  normalizeColabOneWebConsoleState,
  normalizeColabOneWorkflowShareDetail,
  normalizeColabOneWorkflowShareListState,
  normalizeColabOneWorkflowShareSummary,
  resetColabOneWorkflowShareSnapshotCache,
  validateColabOneWebExternalURL,
  validateColabOneWebOutputShareURL,
};

export type {
  ColabOneCloseBehaviorState,
  ColabOneCloseRequest,
  ColabOneMigrationAccountSummary,
  ColabOneMigrationApplyRequest,
  ColabOneMigrationApplyResult,
  ColabOneMigrationCUUsageSummary,
  ColabOneMigrationCredentialsSummary,
  ColabOneMigrationDraftsSummary,
  ColabOneMigrationExportRequest,
  ColabOneMigrationExportResult,
  ColabOneMigrationExportSummary,
  ColabOneMigrationLibrarySummary,
  ColabOneMigrationModuleSummary,
  ColabOneMigrationPickResult,
  ColabOneMigrationPreview,
  ColabOneMigrationSettingsSummary,
  ColabOneMigrationUIPrefs,
  ColabOneOutputShareCreateRequest,
  ColabOneOutputShareGroupInput,
  ColabOneOutputShareListState,
  ColabOneOutputShareManifest,
  ColabOneOutputShareManifestGroup,
  ColabOneOutputShareManifestItem,
  ColabOneOutputShareStatus,
  ColabOneOutputShareSummary,
  ColabOneOutputShareTTLMode,
  ColabOneRollbackVersion,
  ColabOneUpdateState,
  ColabOneWebCapabilities,
  ColabOneWebConsoleState,
  ColabOneWebConsoleTicket,
  ColabOneWebConsoleUpdateRequest,
  ColabOneWorkflowShareActionKind,
  ColabOneWorkflowShareActionRequest,
  ColabOneWorkflowShareActionResult,
  ColabOneWorkflowShareActiveTask,
  ColabOneWorkflowShareCapabilities,
  ColabOneWorkflowShareCreateRequest,
  ColabOneWorkflowShareDetail,
  ColabOneWorkflowShareGuestConfig,
  ColabOneWorkflowShareListState,
  ColabOneWorkflowShareStatus,
  ColabOneWorkflowShareSummary,
  ColabOneWorkflowShareTTLMode,
  ColabOneWorkflowShareUpdateRequest,
  ColabOneWorkflowShareWorkAvailability,
  ColabOneWorkflowShareWorkItem,
};

export type ColabOneCloseBehavior = "ask" | "quit" | "background";
export type ColabOneCloseAction = "quit" | "background" | "release_and_quit";

export function parseColabOneJson<T>(raw: string, context: string): T {
  const text = typeof raw === "string" ? raw : String(raw ?? "");
  const trimmed = text.trim();
  if (!trimmed) {
    throw new Error(`Empty response from ${context}`);
  }
  if (
    /^<!doctype\s+html\b/i.test(trimmed) ||
    /^<html[\s>]/i.test(trimmed) ||
    trimmed.startsWith("<")
  ) {
    throw new Error(
      `Unexpected HTML response from ${context}; check reverse proxy or sign-in status`,
    );
  }
  try {
    return JSON.parse(trimmed) as T;
  } catch {
    throw new Error(`Invalid JSON response from ${context}`);
  }
}

export async function colabOneSnapshotRaw(): Promise<string> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive()) {
      return colabOneWorkflowShareSnapshotRaw();
    }
    return colabOneWebSnapshotRaw();
  }
  return ColabOneDesktop.snapshot();
}

export async function colabOneSnapshot(): Promise<ColabOneSnapshot> {
  return parseColabOneJson<ColabOneSnapshot>(
    await colabOneSnapshotRaw(),
    "snapshot",
  );
}

export async function colabOneCommand<T = any>(
  action: string,
  payload: Record<string, unknown> = {},
): Promise<T> {
  const context = action ? `command "${action}"` : "command";
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive()) {
      return parseColabOneJson<T>(
        await colabOneWorkflowShareCommandRaw(action, payload),
        context,
      );
    }
    return parseColabOneJson<T>(
      await colabOneWebCommandRaw(action, payload),
      context,
    );
  }
  return parseColabOneJson<T>(
    await ColabOneDesktop.command({ action, payload }),
    context,
  );
}

export async function colabOneOpenURL(url: string): Promise<void> {
  if (!isColabOneDesktopRuntime()) {
    colabOneWebOpenExternalURL(url);
    return;
  }
  return ColabOneDesktop.openURL(url);
}

export async function colabOneOpenOutputShare(
  shareId: string,
  url: string,
  webConsoleState?: Partial<
    Pick<ColabOneWebConsoleState, "public_origin" | "local_url" | "lan_urls">
  >,
): Promise<void> {
  const cleanId = String(shareId || "").trim();
  if (isColabOneDesktopRuntime()) {
    if (!cleanId) {
      throw new Error("Missing output share ID");
    }
    return ColabOneDesktop.openOutputShare(cleanId);
  }
  colabOneWebOpenOutputShareURL(url, webConsoleState);
}

export async function colabOneReadClipboard(): Promise<string> {
  if (!isColabOneDesktopRuntime()) {
    if (typeof navigator !== "undefined" && navigator.clipboard?.readText) {
      return navigator.clipboard.readText();
    }
    throw new Error("Clipboard read unavailable in this browser");
  }
  return ColabOneDesktop.readClipboard();
}

export async function colabOneWriteClipboard(value: string): Promise<void> {
  if (!isColabOneDesktopRuntime()) {
    if (
      typeof navigator !== "undefined" &&
      navigator.clipboard &&
      typeof navigator.clipboard.writeText === "function"
    ) {
      try {
        await navigator.clipboard.writeText(value);
        return;
      } catch {
        // Fall through to execCommand fallback (e.g. non-HTTPS LAN web context).
      }
    }
    if (
      typeof document !== "undefined" &&
      document.body &&
      typeof document.execCommand === "function"
    ) {
      const previousActive =
        document.activeElement instanceof HTMLElement
          ? document.activeElement
          : null;
      const ta = document.createElement("textarea");
      ta.value = value;
      ta.setAttribute("readonly", "");
      ta.setAttribute("aria-hidden", "true");
      ta.style.position = "fixed";
      ta.style.top = "0";
      ta.style.left = "0";
      ta.style.width = "1px";
      ta.style.height = "1px";
      ta.style.padding = "0";
      ta.style.border = "0";
      ta.style.opacity = "0";
      ta.style.fontSize = "16px";
      ta.style.pointerEvents = "none";
      document.body.appendChild(ta);
      try {
        ta.focus({ preventScroll: true });
        ta.select();
        ta.setSelectionRange(0, ta.value.length);
        if (document.execCommand("copy")) {
          return;
        }
      } catch {
        // Fall through to normalized clipboard unavailable error below.
      } finally {
        if (ta.parentNode) {
          ta.parentNode.removeChild(ta);
        }
        if (previousActive && previousActive.isConnected) {
          previousActive.focus({ preventScroll: true });
        }
      }
    }
    throw new Error("Clipboard write unavailable in this browser");
  }
  return ColabOneDesktop.writeClipboard(value);
}

export async function colabOneExportWorkflowOutput(id: string): Promise<string> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive()) {
      return colabOneWorkflowShareDownloadOutput(id);
    }
    return colabOneWebDownloadOutput(id);
  }
  return ColabOneDesktop.exportWorkflowOutput(id);
}

export async function colabOneOutputPreviewURL(
  id: string,
  signal?: AbortSignal,
): Promise<string> {
  if (signal?.aborted) {
    throw new DOMException("Aborted", "AbortError");
  }
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive()) {
      return colabOneWorkflowShareOutputPreviewURL(id, signal);
    }
    return colabOneWebOutputPreviewURL(id, signal);
  }
  const url = await ColabOneDesktop.outputPreviewURL(id);
  if (signal?.aborted) {
    throw new DOMException("Aborted", "AbortError");
  }
  return url;
}

export async function colabOneOpenComfyCanvas(
  target: "window" | "browser",
): Promise<void> {
  if (!isColabOneDesktopRuntime()) {
    await colabOneWebOpenDeferredTab(async () => {
      const res = await colabOneCommand<{ url?: string }>("comfyui.canvas.url");
      return typeof res?.url === "string" ? res.url : "";
    }, validateColabOneWebCanvasURL);
    return;
  }
  return ColabOneDesktop.openComfyCanvas(target);
}

export async function colabOneSetLocale(value: string): Promise<void> {
  if (!isColabOneDesktopRuntime()) {
    return;
  }
  return ColabOneDesktop.setLocale(value);
}

const DESKTOP_ONLY_WEB_ERROR = "该桌面专属操作仅支持在宿主机客户端执行";

export async function colabOneGetMigrationExportSummary(
  uiPrefs: ColabOneMigrationUIPrefs | null,
): Promise<ColabOneMigrationExportSummary> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.getMigrationExportSummary(uiPrefs);
}

export async function colabOneExportMigrationFile(
  req: ColabOneMigrationExportRequest,
): Promise<ColabOneMigrationExportResult> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.exportMigrationFile(req);
}

export async function colabOnePickMigrationFile(): Promise<ColabOneMigrationPickResult> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.pickMigrationFile();
}

export async function colabOneDecryptMigrationPreview(
  fileToken: string,
  password: string,
): Promise<ColabOneMigrationPreview> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.decryptMigrationPreview(fileToken, password);
}

export async function colabOneApplyMigrationPreview(
  req: ColabOneMigrationApplyRequest,
): Promise<ColabOneMigrationApplyResult> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.applyMigrationPreview(req);
}

export async function colabOneCancelMigrationSession(
  sessionID = "",
): Promise<void> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.cancelMigrationSession(sessionID);
}

export async function colabOneGetLogDrawerState(): Promise<ColabOneLogDrawerState> {
  if (!isColabOneDesktopRuntime()) {
    return { open: false, standalone: false, expanded: false, delta: 0 };
  }
  try {
    const res = await ColabOneDesktop.getLogDrawerState();
    if (res && typeof res.open === "boolean") {
      return {
        open: res.open,
        standalone: Boolean(res.standalone),
        expanded: Boolean(res.expanded),
        delta: Number(res.delta) || 0,
      };
    }
  } catch {
    // Non-desktop or offline mock runtime.
  }
  return { open: false, standalone: false, expanded: false, delta: 0 };
}

export async function colabOneSetLogDrawer(
  open: boolean,
  width: number,
): Promise<ColabOneLogDrawerState> {
  if (!isColabOneDesktopRuntime()) {
    return { open, standalone: false, expanded: false, delta: 0 };
  }
  try {
    const res = await ColabOneDesktop.setLogDrawer(open, Math.round(width));
    if (res && typeof res.open === "boolean") {
      return {
        open: res.open,
        standalone: Boolean(res.standalone),
        expanded: Boolean(res.expanded),
        delta: Number(res.delta) || 0,
      };
    }
  } catch {
    // Non-desktop or offline mock runtime: fall back to inline pane.
  }
  return { open, standalone: false, expanded: false, delta: 0 };
}

function fallbackColabOneUpdateState(): ColabOneUpdateState {
  return {
    status: "disabled",
    current_version: "",
    available_version: "",
    is_prerelease: false,
    is_rollback: false,
    release_date: "",
    release_url: "https://github.com/luolongfei/ColabOne/releases",
    notes_raw: "",
    notes_zh: "",
    notes_en: "",
    downloaded_bytes: 0,
    total_bytes: 0,
    progress_percent: 0,
    speed_bps: 0,
    can_self_update: false,
    disabled_reason: "dev_build",
    auto_check: true,
    include_prerelease: false,
    skipped_version: "",
    last_checked_at: 0,
    error_code: "",
    error_message: "",
    rollback_versions: [],
  };
}

export async function colabOneGetUpdateState(): Promise<ColabOneUpdateState> {
  if (!isColabOneDesktopRuntime()) {
    return fallbackColabOneUpdateState();
  }
  try {
    const res = await ColabOneDesktop.getUpdateState();
    if (res && typeof res.status === "string") {
      return res;
    }
  } catch {
    // Non-desktop or offline mock runtime.
  }
  return fallbackColabOneUpdateState();
}

export async function colabOneCheckForUpdate(
  manual: boolean,
): Promise<ColabOneUpdateState> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.checkForUpdate(manual);
}

export async function colabOneStartUpdateInstall(): Promise<ColabOneUpdateState> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.startUpdateInstall();
}

export async function colabOneListRollbackVersions(
  forceRefresh = false,
): Promise<ColabOneRollbackVersion[]> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  const res = await ColabOneDesktop.listRollbackVersions(forceRefresh);
  return Array.isArray(res) ? res : [];
}

export async function colabOneStartUpdateRollback(
  version: string,
): Promise<ColabOneUpdateState> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.startUpdateRollback(version);
}

export async function colabOneCancelUpdateInstall(): Promise<ColabOneUpdateState> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.cancelUpdateInstall();
}

export async function colabOneSkipUpdateVersion(
  version: string,
): Promise<ColabOneUpdateState> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.skipUpdateVersion(version);
}

export async function colabOneSetUpdatePreferences(
  autoCheck: boolean,
  includePrerelease: boolean,
): Promise<ColabOneUpdateState> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.setUpdatePreferences(autoCheck, includePrerelease);
}

export async function colabOneRelaunchForUpdate(): Promise<void> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.relaunchForUpdate();
}

function hasMyGoEventBridge(): boolean {
  return (
    typeof (globalThis as { mygo?: { on?: unknown } }).mygo?.on === "function"
  );
}

export function colabOneOnUpdateState(
  listener: (state: ColabOneUpdateState) => void,
): () => void {
  if (!hasMyGoEventBridge()) {
    return () => {};
  }
  try {
    const unsubscribe = events.colaboneUpdate.on(listener);
    return typeof unsubscribe === "function" ? unsubscribe : () => {};
  } catch {
    return () => {};
  }
}

export function colabOneOnUpdateOpen(listener: () => void): () => void {
  if (!hasMyGoEventBridge()) {
    return () => {};
  }
  try {
    const unsubscribe = events.colaboneUpdateOpen.on(() => listener());
    return typeof unsubscribe === "function" ? unsubscribe : () => {};
  } catch {
    return () => {};
  }
}

export function normalizeColabOneCloseBehavior(
  value: unknown,
): ColabOneCloseBehavior {
  if (value === "quit" || value === "background" || value === "ask") {
    return value;
  }
  return "ask";
}

export function normalizeColabOneCloseAction(
  value: unknown,
): ColabOneCloseAction {
  if (value === "background" || value === "release_and_quit") {
    return value;
  }
  return "quit";
}

function fallbackColabOneCloseBehaviorState(): ColabOneCloseBehaviorState {
  return {
    behavior: "ask",
    default_choice: "quit",
    can_background: true,
  };
}

export async function colabOneGetCloseBehavior(): Promise<ColabOneCloseBehaviorState> {
  if (!isColabOneDesktopRuntime()) {
    return fallbackColabOneCloseBehaviorState();
  }
  try {
    const res = await ColabOneDesktop.getCloseBehavior();
    if (res && typeof res.behavior === "string") {
      return {
        behavior: normalizeColabOneCloseBehavior(res.behavior),
        default_choice: normalizeColabOneCloseAction(res.default_choice),
        can_background:
          typeof res.can_background === "boolean" ? res.can_background : true,
      };
    }
  } catch {
    // Non-desktop or offline mock runtime.
  }
  return fallbackColabOneCloseBehaviorState();
}

export async function colabOneSetCloseBehavior(
  behavior: ColabOneCloseBehavior,
): Promise<ColabOneCloseBehaviorState> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  const res = await ColabOneDesktop.setCloseBehavior(behavior);
  if (res && typeof res.behavior === "string") {
    return {
      behavior: normalizeColabOneCloseBehavior(res.behavior),
      default_choice: normalizeColabOneCloseAction(res.default_choice),
      can_background:
        typeof res.can_background === "boolean" ? res.can_background : true,
    };
  }
  return {
    behavior,
    default_choice: "quit",
    can_background: true,
  };
}

export async function colabOneResolveCloseRequest(
  action: ColabOneCloseAction,
  remember: boolean,
): Promise<void> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.resolveCloseRequest(action, remember);
}

export function colabOneOnCloseRequest(
  listener: (req: ColabOneCloseRequest) => void,
): () => void {
  if (!hasMyGoEventBridge()) {
    return () => {};
  }
  try {
    const unsubscribe = events.colaboneCloseRequest.on((req) =>
      listener({
        default_choice: normalizeColabOneCloseAction(req?.default_choice),
        can_background:
          typeof req?.can_background === "boolean" ? req.can_background : true,
        running_gpu_active: Boolean(req?.running_gpu_active),
        running_gpu_managed_count:
          typeof req?.running_gpu_managed_count === "number" &&
          Number.isFinite(req.running_gpu_managed_count)
            ? Math.max(0, Math.floor(req.running_gpu_managed_count))
            : 0,
        running_gpu_rate:
          typeof req?.running_gpu_rate === "number" &&
          Number.isFinite(req.running_gpu_rate) &&
          req.running_gpu_rate > 0
            ? req.running_gpu_rate
            : 0,
        running_gpu_release_mode:
          typeof req?.running_gpu_release_mode === "string"
            ? req.running_gpu_release_mode.trim().toLowerCase()
            : "",
      }),
    );
    return typeof unsubscribe === "function" ? unsubscribe : () => {};
  } catch {
    return () => {};
  }
}

export function colabOneOnCloseBehavior(
  listener: (state: ColabOneCloseBehaviorState) => void,
): () => void {
  if (!hasMyGoEventBridge()) {
    return () => {};
  }
  try {
    const unsubscribe = events.colaboneCloseBehavior.on((st) =>
      listener({
        behavior: normalizeColabOneCloseBehavior(st?.behavior),
        default_choice: normalizeColabOneCloseAction(st?.default_choice),
        can_background:
          typeof st?.can_background === "boolean" ? st.can_background : true,
      }),
    );
    return typeof unsubscribe === "function" ? unsubscribe : () => {};
  } catch {
    return () => {};
  }
}

export async function colabOneGetWebConsoleState(): Promise<ColabOneWebConsoleState> {
  if (!isColabOneDesktopRuntime()) {
    return createColabOneDefaultWebConsoleState();
  }
  const res = await ColabOneDesktop.getWebConsoleState();
  return normalizeColabOneWebConsoleState(res);
}

export async function colabOneUpdateWebConsole(
  req: ColabOneWebConsoleUpdateRequest,
): Promise<ColabOneWebConsoleState> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  const res = await ColabOneDesktop.updateWebConsole(req);
  return normalizeColabOneWebConsoleState(res);
}

export async function colabOneGetWebConsolePasscode(): Promise<string> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.getWebConsolePasscode();
}

export async function colabOneSetWebConsolePasscode(
  passcode: string,
): Promise<ColabOneWebConsoleState> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  const res = await ColabOneDesktop.setWebConsolePasscode(passcode);
  return normalizeColabOneWebConsoleState(res);
}

export async function colabOneCreateWebConsoleLoginTicket(
  singleUse = false,
): Promise<ColabOneWebConsoleTicket> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  return ColabOneDesktop.createWebConsoleLoginTicket(Boolean(singleUse));
}

export async function colabOneRevokeWebConsoleSessions(): Promise<ColabOneWebConsoleState> {
  if (!isColabOneDesktopRuntime()) {
    throw new Error(DESKTOP_ONLY_WEB_ERROR);
  }
  const res = await ColabOneDesktop.revokeWebConsoleSessions();
  return normalizeColabOneWebConsoleState(res);
}

export function colabOneOnWebConsoleState(
  listener: (state: ColabOneWebConsoleState) => void,
): () => void {
  if (!hasMyGoEventBridge()) {
    return () => {};
  }
  try {
    const unsubscribe = events.colaboneWebConsole.on((st) =>
      listener(normalizeColabOneWebConsoleState(st)),
    );
    return typeof unsubscribe === "function" ? unsubscribe : () => {};
  } catch {
    return () => {};
  }
}

export async function colabOneGetWorkflowSharesState(): Promise<ColabOneWorkflowShareListState> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      return createColabOneDefaultWorkflowShareListState();
    }
    return colabOneWebGetWorkflowSharesState();
  }
  const res = await ColabOneDesktop.getWorkflowSharesState();
  return normalizeColabOneWorkflowShareListState(res);
}

export async function colabOneCreateWorkflowShare(
  req: ColabOneWorkflowShareCreateRequest,
): Promise<ColabOneWorkflowShareSummary> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      throw new Error(DESKTOP_ONLY_WEB_ERROR);
    }
    return colabOneWebCreateWorkflowShare(req);
  }
  const res = await ColabOneDesktop.createWorkflowShare(req);
  const normalized = normalizeColabOneWorkflowShareSummary(res);
  if (!normalized) {
    throw new Error("创建工作流分享返回数据无效");
  }
  return normalized;
}

export async function colabOneRevokeWorkflowShare(
  shareID: string,
): Promise<ColabOneWorkflowShareListState> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      throw new Error(DESKTOP_ONLY_WEB_ERROR);
    }
    return colabOneWebRevokeWorkflowShare(shareID);
  }
  const res = await ColabOneDesktop.revokeWorkflowShare(shareID);
  return normalizeColabOneWorkflowShareListState(res);
}

export async function colabOneDeleteWorkflowShare(
  shareID: string,
): Promise<ColabOneWorkflowShareListState> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      throw new Error(DESKTOP_ONLY_WEB_ERROR);
    }
    return colabOneWebDeleteWorkflowShare(shareID);
  }
  const res = await ColabOneDesktop.deleteWorkflowShare(shareID);
  return normalizeColabOneWorkflowShareListState(res);
}

export async function colabOneGetWorkflowShareDetail(
  shareID: string,
): Promise<ColabOneWorkflowShareDetail> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      throw new Error(DESKTOP_ONLY_WEB_ERROR);
    }
    return colabOneWebGetWorkflowShareDetail(shareID);
  }
  const res = await ColabOneDesktop.getWorkflowShareDetail(shareID);
  const normalized = normalizeColabOneWorkflowShareDetail(res);
  if (!normalized) {
    throw new Error("获取工作流分享详情返回数据无效");
  }
  return normalized;
}

export async function colabOneUpdateWorkflowShare(
  shareID: string,
  req: ColabOneWorkflowShareUpdateRequest,
): Promise<ColabOneWorkflowShareDetail> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      throw new Error(DESKTOP_ONLY_WEB_ERROR);
    }
    return colabOneWebUpdateWorkflowShare(shareID, req);
  }
  const res = await ColabOneDesktop.updateWorkflowShare(shareID, req);
  const normalized = normalizeColabOneWorkflowShareDetail(res);
  if (!normalized) {
    throw new Error("更新工作流分享配置返回数据无效");
  }
  return normalized;
}

export async function colabOneRunWorkflowShareAction(
  shareID: string,
  req: ColabOneWorkflowShareActionRequest,
): Promise<ColabOneWorkflowShareActionResult> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      throw new Error(DESKTOP_ONLY_WEB_ERROR);
    }
    return colabOneWebRunWorkflowShareAction(shareID, req);
  }
  const res = await ColabOneDesktop.runWorkflowShareAction(shareID, req);
  const detail = normalizeColabOneWorkflowShareDetail(res?.detail);
  if (!detail) {
    throw new Error("执行工作流分享操作返回数据无效");
  }
  return {
    ok: Boolean(res?.ok ?? true),
    action: res?.action || req.action,
    ...(res?.message ? { message: res.message } : {}),
    ...(res?.cancelled_ids ? { cancelled_ids: res.cancelled_ids } : {}),
    ...(typeof res?.gpu_released === "boolean"
      ? { gpu_released: res.gpu_released }
      : {}),
    ...(typeof res?.kicked_count === "number"
      ? { kicked_count: res.kicked_count }
      : {}),
    ...(typeof res?.blocked_ip === "string" && res.blocked_ip.trim()
      ? { blocked_ip: res.blocked_ip.trim() }
      : {}),
    detail,
  };
}

export function colabOneOnWorkflowSharesState(
  listener: (state: ColabOneWorkflowShareListState) => void,
): () => void {
  if (!hasMyGoEventBridge()) {
    return () => {};
  }
  try {
    const unsubscribe = events.colaboneWorkflowShares.on((st) =>
      listener(normalizeColabOneWorkflowShareListState(st)),
    );
    return typeof unsubscribe === "function" ? unsubscribe : () => {};
  } catch {
    return () => {};
  }
}

export async function colabOneExportWorkflowOutputsZip(
  outputIDs: string[],
  suggestedName = "",
): Promise<string> {
  const cleanIDs = outputIDs
    .map((id) => String(id || "").trim())
    .filter(Boolean);
  if (!cleanIDs.length) {
    throw new Error("请至少选择一项有效作品");
  }
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive()) {
      return colabOneWorkflowShareDownloadOutputsZip(cleanIDs, suggestedName);
    }
    const url = colabOneWebDownloadOutputsZipURL(cleanIDs, suggestedName);
    await triggerColabOneBrowserDownload(url, {
      fallbackFilename: suggestedName
        ? `${suggestedName.replace(/\.zip$/i, "")}.zip`
        : "colabone-gallery.zip",
    });
    return suggestedName || "colabone-gallery.zip";
  }
  return ColabOneDesktop.exportWorkflowOutputsZip(cleanIDs, suggestedName);
}

export async function colabOneGetOutputSharesState(): Promise<ColabOneOutputShareListState> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      return createColabOneDefaultOutputShareListState();
    }
    return colabOneWebGetOutputSharesState();
  }
  const res = await ColabOneDesktop.getOutputSharesState();
  return normalizeColabOneOutputShareListState(res);
}

export async function colabOneCreateOutputShare(
  req: ColabOneOutputShareCreateRequest,
): Promise<ColabOneOutputShareSummary> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      throw new Error(DESKTOP_ONLY_WEB_ERROR);
    }
    return colabOneWebCreateOutputShare(req);
  }
  const res = await ColabOneDesktop.createOutputShare({
    title: req.title || "",
    note: req.note || "",
    ttl_mode: req.ttl_mode || "7d",
    allow_download: Boolean(req.allow_download),
    password: req.password,
    ...(req.source_workflow_share_id
      ? { source_workflow_share_id: req.source_workflow_share_id }
      : {}),
    ...(req.source_workflow_share_label
      ? { source_workflow_share_label: req.source_workflow_share_label }
      : {}),
    groups: (req.groups || []).map((g) => ({
      id: g.id || "",
      title: g.title || "",
      workflow_id: g.workflow_id,
      workflow_name: g.workflow_name,
      task_id: g.task_id,
      output_ids: g.output_ids || [],
    })),
  });
  const normalized = normalizeColabOneOutputShareSummary(res);
  if (!normalized) {
    throw new Error("创建成果物分享返回数据无效");
  }
  return normalized;
}

export async function colabOneRevokeOutputShare(
  shareID: string,
): Promise<ColabOneOutputShareListState> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      throw new Error(DESKTOP_ONLY_WEB_ERROR);
    }
    return colabOneWebRevokeOutputShare(shareID);
  }
  const res = await ColabOneDesktop.revokeOutputShare(shareID);
  return normalizeColabOneOutputShareListState(res);
}

export async function colabOneDeleteOutputShare(
  shareID: string,
): Promise<ColabOneOutputShareListState> {
  if (!isColabOneDesktopRuntime()) {
    if (isColabOneWorkflowShareActive() || isColabOneOutputShareActive()) {
      throw new Error(DESKTOP_ONLY_WEB_ERROR);
    }
    return colabOneWebDeleteOutputShare(shareID);
  }
  const res = await ColabOneDesktop.deleteOutputShare(shareID);
  return normalizeColabOneOutputShareListState(res);
}

export function colabOneOnOutputSharesState(
  listener: (state: ColabOneOutputShareListState) => void,
): () => void {
  if (!hasMyGoEventBridge()) {
    return () => {};
  }
  try {
    const unsubscribe = events.colaboneOutputShares.on((st) =>
      listener(normalizeColabOneOutputShareListState(st)),
    );
    return typeof unsubscribe === "function" ? unsubscribe : () => {};
  } catch {
    return () => {};
  }
}

export async function colabOneListWorkflowPresets(
  workflowId = "",
): Promise<ColabOneWorkflowPreset[]> {
  const res = await colabOneCommand<{ presets?: unknown }>(
    "workflow.presets.list",
    workflowId ? { workflow_id: workflowId } : {},
  );
  return normalizeColabOneWorkflowPresetList(res);
}

export async function colabOneSaveWorkflowPreset(payload: {
  id?: string;
  name: string;
  note?: string;
  workflow_id: string;
  workflow_name?: string;
  config: ColabOneOutputRunConfig;
}): Promise<{
  preset: ColabOneWorkflowPreset | null;
  presets: ColabOneWorkflowPreset[];
}> {
  const res = await colabOneCommand<{
    preset?: unknown;
    presets?: unknown;
  }>("workflow.presets.save", payload as unknown as Record<string, unknown>);
  const presets = normalizeColabOneWorkflowPresetList(res);
  const savedList = normalizeColabOneWorkflowPresetList(
    res?.preset ? [res.preset] : [],
  );
  return {
    preset: savedList[0] || null,
    presets,
  };
}

export async function colabOneDeleteWorkflowPreset(
  id: string,
): Promise<ColabOneWorkflowPreset[]> {
  const res = await colabOneCommand<{ presets?: unknown }>(
    "workflow.presets.delete",
    { id },
  );
  return normalizeColabOneWorkflowPresetList(res);
}

// ---------------------------------------------------------------------------
// 2D Anime & Manga Drama (漫剧) Workbench API Wrappers
// ---------------------------------------------------------------------------

function normalizeAnimeCastRecord(raw: unknown): ColabOneAnimeCastRecord {
  const rec = (raw && typeof raw === "object" ? raw : {}) as Record<
    string,
    unknown
  >;
  const vp = (
    rec.voice_profile && typeof rec.voice_profile === "object"
      ? rec.voice_profile
      : {}
  ) as Record<string, unknown>;
  const rawViews = Array.isArray(rec.views)
    ? rec.views
    : Array.isArray(rec.images)
      ? rec.images
      : [];
  const images = rawViews
    .filter((v): v is Record<string, unknown> => Boolean(v && typeof v === "object"))
    .map((v, idx) => ({
      id: String(v.id || v.filename || `view_${idx}`),
      role: String(v.role || "front"),
      filename: String(v.filename || ""),
      mime: String(v.mime || "image/png"),
      size: typeof v.size === "number" ? v.size : undefined,
      sha256: typeof v.sha256 === "string" ? v.sha256 : undefined,
      data_url: typeof v.data_url === "string" ? v.data_url : undefined,
    }));
  const refFilename = String(
    vp.ref_audio_filename || rec.voice_ref_filename || "",
  );
  const kind = String(rec.kind || rec.category || "character");
  const category = (
    kind === "scene" || kind === "prop" ? kind : "character"
  ) as ColabOneAnimeCastRecord["category"];

  return {
    id: String(rec.id || ""),
    name: String(rec.name || ""),
    category,
    style: String(rec.style_preset || rec.style || "jp_cel"),
    appearance_prompt_zh: String(rec.appearance_prompt_zh || ""),
    appearance_prompt_en: String(rec.appearance_prompt_en || ""),
    tts_engine: String(vp.tts_engine || rec.tts_engine || "indextts2"),
    voice_preset: String(
      vp.voice_preset_id || rec.voice_preset || "anime_zh_shonen",
    ),
    voice_language: String(vp.language || rec.voice_language || "zh"),
    voice_prompt: String(vp.voice_prompt || rec.voice_prompt || ""),
    voice_ref_text: String(vp.ref_audio_text || rec.voice_ref_text || ""),
    voice_ref_filename: refFilename,
    voice_ref_mime: String(vp.ref_audio_mime || rec.voice_ref_mime || ""),
    has_voice_ref: Boolean(refFilename || rec.has_voice_ref),
    images,
    thumbnail_data_url:
      typeof rec.thumbnail_data_url === "string"
        ? rec.thumbnail_data_url
        : undefined,
    created_at: typeof rec.created_at === "number" ? rec.created_at : undefined,
    updated_at: typeof rec.updated_at === "number" ? rec.updated_at : undefined,
  };
}

export async function colabOneListAnimeCast(): Promise<ColabOneAnimeCastRecord[]> {
  const res = await colabOneCommand<{ items?: unknown[] }>(
    "anime.cast.list",
    {},
  );
  const list = Array.isArray(res?.items)
    ? res.items.map(normalizeAnimeCastRecord)
    : [];
  // Hydrate first thumbnail data URL lazily for cards that have views on disk.
  await Promise.all(
    list.map(async (item) => {
      const first = item.images[0];
      if (!item.thumbnail_data_url && item.id && first?.filename) {
        try {
          const asset = await colabOneGetAnimeCastAsset(item.id, first.filename);
          if (asset?.data_url) item.thumbnail_data_url = asset.data_url;
        } catch {
          // ignore thumbnail miss
        }
      }
    }),
  );
  return list;
}

export async function colabOneSaveAnimeCast(
  payload: Record<string, unknown>,
): Promise<{ item: ColabOneAnimeCastRecord; items: ColabOneAnimeCastRecord[] }> {
  const rawImgs = Array.isArray(payload.images)
    ? payload.images
    : Array.isArray(payload.views)
      ? payload.views
      : [];
  const goPayload: Record<string, unknown> = {
    id: payload.id || "",
    kind: payload.kind || payload.category || "character",
    name: payload.name || "",
    style_preset: payload.style_preset || payload.style || "jp_cel",
    engine: payload.engine || "",
    appearance_prompt_zh: payload.appearance_prompt_zh || "",
    appearance_prompt_en: payload.appearance_prompt_en || "",
    views: rawImgs.slice(0, 8),
    voice_profile: payload.voice_profile || {
      language: payload.voice_language || "zh",
      tts_engine: payload.tts_engine || "indextts2",
      voice_preset_id: payload.voice_preset || "anime_zh_shonen",
      voice_prompt: payload.voice_prompt || "",
      ref_audio_text: payload.voice_ref_text || "",
      ...(payload.voice_ref_data_url
        ? { ref_audio_data_url: payload.voice_ref_data_url }
        : {}),
      ...(payload.clear_ref_audio ? { clear_ref_audio: true } : {}),
    },
  };
  const res = await colabOneCommand<{ item?: unknown }>(
    "anime.cast.save",
    goPayload,
  );
  const items = await colabOneListAnimeCast();
  return {
    item: normalizeAnimeCastRecord(res?.item),
    items,
  };
}

export async function colabOneDeleteAnimeCast(
  id: string,
): Promise<{ ok: boolean; items: ColabOneAnimeCastRecord[] }> {
  await colabOneCommand("anime.cast.delete", { id });
  const items = await colabOneListAnimeCast();
  return { ok: true, items };
}

export async function colabOneGetAnimeCastAsset(
  castId: string,
  filename: string,
): Promise<{ data_url: string; filename?: string; mime?: string }> {
  return colabOneCommand("anime.cast.asset", {
    id: castId,
    filename,
  });
}

export async function colabOneGetAnimeCastImage(
  castId: string,
  filename: string,
): Promise<{ data_url: string; filename?: string; mime?: string }> {
  return colabOneGetAnimeCastAsset(castId, filename);
}

export async function colabOneGetAnimeCastVoiceAudio(
  castId: string,
  filename: string,
): Promise<{ data_url: string; filename?: string; mime?: string }> {
  return colabOneGetAnimeCastAsset(castId, filename);
}

export async function colabOneGenerateAnimeCastViews(
  payload: Record<string, unknown>,
): Promise<{
  views: Array<{
    role: string;
    filename: string;
    mime: string;
    data_url: string;
    sha256?: string;
  }>;
  engine?: string;
  precision_tier?: string;
}> {
  return colabOneCommand("anime.cast.generate_views", payload);
}

export async function colabOneListAnimeProjects(): Promise<
  ColabOneAnimeProjectRecord[]
> {
  const res = await colabOneCommand<{
    projects?: ColabOneAnimeProjectRecord[];
    items?: ColabOneAnimeProjectRecord[];
  }>("anime.projects.list", {});
  if (Array.isArray(res?.projects)) return res.projects;
  return Array.isArray(res?.items) ? res.items : [];
}

export async function colabOneGetAnimeProjectAsset(
  projectId: string,
  filename: string,
): Promise<{ data_url: string; filename?: string; mime?: string }> {
  return colabOneCommand("anime.projects.asset", {
    id: projectId,
    filename,
  });
}

function guessAnimeAssetExt(dataUrl: string, fallback = "png"): string {
  const m = /^data:([^;]+);base64,/i.exec(dataUrl);
  const mime = (m?.[1] || "").toLowerCase();
  if (mime === "image/jpeg") return "jpg";
  if (mime === "image/webp") return "webp";
  if (mime === "image/png") return "png";
  if (mime === "audio/mpeg" || mime === "audio/mp3") return "mp3";
  if (mime === "audio/flac") return "flac";
  if (mime === "audio/ogg") return "ogg";
  if (mime === "audio/mp4") return "m4a";
  if (mime.startsWith("audio/")) return "wav";
  return fallback;
}

export async function colabOneGetAnimeProject(
  id: string,
): Promise<{ project: ColabOneAnimeProjectRecord }> {
  const res = await colabOneCommand<{ project: ColabOneAnimeProjectRecord }>(
    "anime.projects.get",
    { id },
  );
  const proj = res?.project;
  if (proj && proj.id) {
    const hydrateRef = async (raw?: string): Promise<string> => {
      const val = String(raw || "").trim();
      if (!val.startsWith("project_asset:")) return val;
      const fname = val.slice("project_asset:".length).trim();
      if (!fname) return "";
      try {
        const asset = await colabOneGetAnimeProjectAsset(proj.id, fname);
        return asset?.data_url || "";
      } catch {
        return "";
      }
    };
    for (const sc of proj.scenes || []) {
      if (sc.bgm_audio?.startsWith("project_asset:")) {
        sc.bgm_audio = await hydrateRef(sc.bgm_audio);
      }
      if (sc.location_image?.startsWith("project_asset:")) {
        sc.location_image = await hydrateRef(sc.location_image);
      }
    }
    for (const sh of proj.shots || []) {
      if (sh.start_keyframe?.startsWith("project_asset:")) {
        sh.start_keyframe = await hydrateRef(sh.start_keyframe);
      }
      if (sh.end_keyframe?.startsWith("project_asset:")) {
        sh.end_keyframe = await hydrateRef(sh.end_keyframe);
      }
      if (sh.custom_sfx_audio?.startsWith("project_asset:")) {
        sh.custom_sfx_audio = await hydrateRef(sh.custom_sfx_audio);
      }
    }
  }
  return res;
}

export async function colabOneSaveAnimeProject(
  project: ColabOneAnimeProjectRecord,
): Promise<{
  project: ColabOneAnimeProjectRecord;
  items: ColabOneAnimeProjectRecord[];
}> {
  // Offload inline data URLs into Go sidecar binary assets so project.json stays small & fast.
  const cloned: ColabOneAnimeProjectRecord = JSON.parse(JSON.stringify(project));
  const assets: Array<{ filename: string; data_url: string }> = [];
  const dataToAssetMarker = new Map<string, string>();
  let assetSeq = 0;

  const offloadDataUrl = (raw: string | undefined, prefix: string, fallbackExt: string): string => {
    const val = String(raw || "").trim();
    if (!val.startsWith("data:")) return val;
    const existing = dataToAssetMarker.get(val);
    if (existing) return existing;
    assetSeq += 1;
    const ext = guessAnimeAssetExt(val, fallbackExt);
    const safePrefix = prefix.replace(/[^a-z0-9_-]/gi, "_").slice(0, 32) || "media";
    const filename = `${safePrefix}_${assetSeq}.${ext}`;
    const marker = `project_asset:${filename}`;
    assets.push({ filename, data_url: val });
    dataToAssetMarker.set(val, marker);
    return marker;
  };

  for (let i = 0; i < (cloned.scenes || []).length; i += 1) {
    const sc = cloned.scenes[i];
    if (sc.bgm_audio?.startsWith("data:")) {
      sc.bgm_audio = offloadDataUrl(sc.bgm_audio, `scene_${i + 1}_bgm`, "wav");
    }
    if (sc.location_image?.startsWith("data:")) {
      sc.location_image = offloadDataUrl(sc.location_image, `scene_${i + 1}_loc`, "png");
    }
  }
  for (let i = 0; i < (cloned.shots || []).length; i += 1) {
    const sh = cloned.shots[i];
    const sid = sh.shot_id || `shot_${i + 1}`;
    if (sh.start_keyframe?.startsWith("data:")) {
      sh.start_keyframe = offloadDataUrl(sh.start_keyframe, `${sid}_start`, "png");
    }
    if (sh.end_keyframe?.startsWith("data:")) {
      sh.end_keyframe = offloadDataUrl(sh.end_keyframe, `${sid}_end`, "png");
    }
    if (sh.custom_sfx_audio?.startsWith("data:")) {
      sh.custom_sfx_audio = offloadDataUrl(sh.custom_sfx_audio, `${sid}_sfx`, "wav");
    }
  }

  const res = await colabOneCommand<{ project: ColabOneAnimeProjectRecord }>(
    "anime.projects.save",
    { project: cloned, assets } as unknown as Record<string, unknown>,
  );
  const items = await colabOneListAnimeProjects();
  // Return the caller's hydrated media URLs with the persisted server id & timestamps.
  const merged: ColabOneAnimeProjectRecord = {
    ...project,
    id: res?.project?.id || project.id,
    created_at: res?.project?.created_at ?? project.created_at,
    updated_at: res?.project?.updated_at ?? project.updated_at,
  };
  return {
    project: merged,
    items,
  };
}

export async function colabOneDeleteAnimeProject(
  id: string,
): Promise<{ ok: boolean; items: ColabOneAnimeProjectRecord[] }> {
  await colabOneCommand("anime.projects.delete", { id });
  const items = await colabOneListAnimeProjects();
  return { ok: true, items };
}

export async function colabOneAnimeDirectorBreakdown(payload: {
  story: string;
  anime_style?: string;
  aspect_ratio?: string;
  language?: string;
  shot_count?: number;
  provider?: string;
  cast?: Array<{ id: string; name: string; appearance_prompt_zh?: string }>;
}): Promise<{
  title: string;
  scenes: ColabOneAnimeSceneSpec[];
  shots: ColabOneAnimeShotSpec[];
  provider: string;
  model: string;
}> {
  const { story, ...rest } = payload;
  return colabOneCommand("anime.director.breakdown", {
    ...rest,
    story_text: story,
  });
}

export async function colabOneGenerateAnimeKeyframe(
  payload: Record<string, unknown>,
): Promise<{
  shot_id?: string;
  filename: string;
  mime: string;
  data_url: string;
}> {
  return colabOneCommand("anime.keyframe.generate", payload);
}

export async function colabOneEditAnimeKeyframe(
  payload: Record<string, unknown>,
): Promise<{
  shot_id?: string;
  filename: string;
  mime: string;
  data_url: string;
}> {
  return colabOneCommand("anime.keyframe.edit", payload);
}

export async function colabOneGetAnimeCacheStatus(): Promise<{
  groups: ColabOneAnimeCacheGroup[];
}> {
  const res = await colabOneCommand<{ groups?: ColabOneAnimeCacheGroup[] }>(
    "anime.cache.status",
    {},
  );
  return { groups: Array.isArray(res?.groups) ? res.groups : [] };
}

export async function colabOneClearAnimeCache(
  groups: string[],
): Promise<{ freed_bytes: number; removed_files: number }> {
  return colabOneCommand("anime.cache.clear", { groups });
}

// ---------------------------------------------------------------------------
// Global Cross-Workflow Audio Asset Library & Universal Audio Extract APIs
// ---------------------------------------------------------------------------

export async function colabOneListAudioLibrary(params?: {
  category?: string;
  gender?: string;
  language?: string;
  query?: string;
}): Promise<ColabOneAudioLibraryListResponse> {
  return colabOneCommand("audio.library.list", params || {});
}

export async function colabOneSaveAudioLibrary(payload: {
  id?: string;
  name?: string;
  category?: string;
  tags?: string[] | string;
  language?: string;
  gender?: string;
  emotion?: string;
  ref_text?: string;
  notes?: string;
  duration_sec?: number;
  sample_rate?: number;
  channels?: number;
  snr_db?: number;
  f0_median_hz?: number;
  is_golden_clip?: boolean;
  source_workflow_id?: string;
  source_task_id?: string;
  source_label?: string;
  filename: string;
  data: string;
}): Promise<{ ok: boolean; item: ColabOneAudioAssetRecord }> {
  return colabOneCommand("audio.library.save", payload);
}

export async function colabOneUpdateAudioLibrary(payload: {
  id: string;
  name?: string;
  category?: string;
  tags?: string[] | string;
  language?: string;
  gender?: string;
  emotion?: string;
  ref_text?: string;
  notes?: string;
}): Promise<{ ok: boolean; item: ColabOneAudioAssetRecord }> {
  return colabOneCommand("audio.library.update", payload);
}

export async function colabOneDeleteAudioLibrary(
  id: string,
  deleteDrive = false,
): Promise<{ ok: boolean; id: string; drive_trashed?: boolean }> {
  return colabOneCommand("audio.library.delete", {
    id,
    delete_drive: deleteDrive,
  });
}

export async function colabOneGetAudioLibraryAsset(
  id: string,
): Promise<ColabOneAudioLibraryAssetPayload> {
  return colabOneCommand("audio.library.asset", { id });
}

export async function colabOneImportOutputToAudioLibrary(payload: {
  output_id?: string;
  data?: string;
  filename?: string;
  mime?: string;
  name?: string;
  category?: string;
  tags?: string[] | string;
  language?: string;
  gender?: string;
  emotion?: string;
  ref_text?: string;
  notes?: string;
  duration_sec?: number;
  sample_rate?: number;
  channels?: number;
  snr_db?: number;
  f0_median_hz?: number;
  is_golden_clip?: boolean;
  source_workflow_id?: string;
  source_task_id?: string;
  source_label?: string;
}): Promise<{ ok: boolean; item: ColabOneAudioAssetRecord }> {
  return colabOneCommand("audio.library.import_output", payload);
}

export async function colabOneApplyAudioToAnimeCast(
  assetId: string,
  castId: string,
): Promise<{ ok: boolean; cast_id: string; asset_id: string }> {
  return colabOneCommand("audio.library.apply_to_anime_cast", {
    asset_id: assetId,
    cast_id: castId,
  });
}

export async function colabOneSyncAudioLibraryDrive(): Promise<ColabOneAudioLibraryListResponse> {
  return colabOneCommand("audio.library.drive.sync", {});
}

export async function colabOneAudioExtractCapabilities(): Promise<ColabOneAudioExtractCapabilities> {
  return colabOneCommand("audio.extract.capabilities", {});
}

function arrayBufferToBase64(buf: ArrayBuffer): string {
  const bytes = new Uint8Array(buf);
  const chunkSize = 0x8000;
  const parts: string[] = [];
  for (let i = 0; i < bytes.length; i += chunkSize) {
    parts.push(
      String.fromCharCode.apply(
        null,
        Array.from(bytes.subarray(i, i + chunkSize)),
      ),
    );
  }
  return btoa(parts.join(""));
}

async function computeFileSha256Hex(file: File): Promise<string> {
  if (
    typeof crypto === "undefined" ||
    !crypto.subtle ||
    file.size > 256 * 1024 * 1024
  ) {
    return "";
  }
  try {
    const buf = await file.arrayBuffer();
    const digest = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(digest))
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
  } catch {
    return "";
  }
}

export async function colabOneUploadAudioExtractMedia(
  file: File,
  onProgress?: (pct: number) => void,
): Promise<{
  media_input_id: string;
  filename: string;
  size: number;
  has_video: boolean;
}> {
  if (file.size <= 0) {
    throw new Error("所选音视频文件为空");
  }
  if (file.size > 512 * 1024 * 1024) {
    throw new Error("单个音视频文件不能超过 512 MiB");
  }
  onProgress?.(1);
  const sha256 = await computeFileSha256Hex(file);
  const initRes = await colabOneCommand<{
    ok: boolean;
    upload_id: string;
    media_input_id?: string;
    already_exists?: boolean;
    chunk_size?: number;
    filename?: string;
    size?: number;
    has_video?: boolean;
  }>("audio.extract.upload.init", {
    filename: file.name,
    total_size: file.size,
    sha256,
  });
  if (initRes.already_exists && initRes.media_input_id) {
    onProgress?.(100);
    return {
      media_input_id: initRes.media_input_id,
      filename: initRes.filename || file.name,
      size: initRes.size || file.size,
      has_video: Boolean(initRes.has_video),
    };
  }
  const uploadId = initRes.upload_id;
  const chunkSize = Math.min(
    4 * 1024 * 1024,
    Math.max(512 * 1024, Number(initRes.chunk_size || 4 * 1024 * 1024)),
  );
  let offset = 0;
  while (offset < file.size) {
    const end = Math.min(file.size, offset + chunkSize);
    const sliceBuf = await file.slice(offset, end).arrayBuffer();
    const b64 = arrayBufferToBase64(sliceBuf);
    await colabOneCommand("audio.extract.upload.chunk", {
      upload_id: uploadId,
      offset,
      data: b64,
    });
    offset = end;
    onProgress?.(Math.min(98, Math.round((offset / file.size) * 96) + 2));
  }
  const finRes = await colabOneCommand<{
    ok: boolean;
    media_input_id: string;
    filename: string;
    size: number;
    has_video: boolean;
  }>("audio.extract.upload.finish", {
    upload_id: uploadId,
    sha256,
  });
  onProgress?.(100);
  return {
    media_input_id: finRes.media_input_id,
    filename: finRes.filename || file.name,
    size: finRes.size || file.size,
    has_video: Boolean(finRes.has_video),
  };
}

export async function colabOneStageOneShotAudioExtractMedia(
  file: File,
): Promise<{
  stage_id: string;
  filename: string;
  sha256: string;
}> {
  if (file.size <= 0) {
    throw new Error("所选音视频文件为空");
  }
  if (file.size > 512 * 1024 * 1024) {
    throw new Error("单个音视频文件不能超过 512 MiB");
  }
  const bytes = new Uint8Array(16);
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  const stageId = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  const sha256 = await computeFileSha256Hex(file);
  const chunkSize = 4 * 1024 * 1024;
  let offset = 0;
  while (offset < file.size) {
    const end = Math.min(file.size, offset + chunkSize);
    const sliceBuf = await file.slice(offset, end).arrayBuffer();
    const b64 = arrayBufferToBase64(sliceBuf);
    await colabOneCommand("comfyui.one_shot.stage_media_chunk", {
      stage_id: stageId,
      filename: file.name,
      total_size: file.size,
      offset,
      data: b64,
    });
    offset = end;
  }
  return {
    stage_id: stageId,
    filename: file.name,
    sha256,
  };
}

export async function colabOneAudioExtractProbe(payload: {
  media_input_id: string;
  start_sec?: number;
  end_sec?: number;
  detect_faces?: boolean;
  max_keyframes?: number;
}): Promise<ColabOneAudioExtractProbeResult> {
  return colabOneCommand("audio.extract.probe", payload);
}

export async function colabOneAudioExtractSam3Preview(payload: {
  media_input_id: string;
  frame_sec: number;
  points?: ColabOneAudioExtractPoint[];
  box?: [number, number, number, number] | null;
  text_hint?: string;
}): Promise<ColabOneAudioExtractSam3PreviewResult> {
  return colabOneCommand("audio.extract.sam3_preview", payload);
}

export async function colabOneGetAudioExtractCacheStatus(): Promise<{
  ok: boolean;
  total_bytes: number;
  total_mib: number;
  groups: ColabOneAudioExtractCacheGroup[];
}> {
  return colabOneCommand("audio.extract.cache.status", {});
}

export async function colabOneClearAudioExtractCache(
  groups: string[],
): Promise<{
  ok: boolean;
  cleared_groups: string[];
  freed_bytes: number;
  freed_mib: number;
}> {
  return colabOneCommand("audio.extract.cache.clear", { groups });
}

export interface ColabOneNavigatePayload {
  tab?: string;
  open_outputs?: boolean;
}

export function colabOneOnNavigate(
  listener: (payload: ColabOneNavigatePayload) => void,
): () => void {
  const cleanups: (() => void)[] = [];
  const dispatch = (raw: unknown) => {
    if (!raw || typeof raw !== "object") return;
    const rec = raw as Record<string, unknown>;
    listener({
      tab: typeof rec.tab === "string" ? rec.tab : undefined,
      open_outputs: Boolean(rec.open_outputs),
    });
  };

  if (
    typeof window !== "undefined" &&
    typeof window.addEventListener === "function"
  ) {
    const onDomEvent = (evt: Event) => {
      dispatch((evt as CustomEvent<unknown>)?.detail);
    };
    window.addEventListener("colabone:navigate", onDomEvent);
    cleanups.push(() =>
      window.removeEventListener("colabone:navigate", onDomEvent),
    );
  }

  if (hasMyGoEventBridge()) {
    try {
      const unsubscribe = events.colaboneNavigate.on((payload) =>
        dispatch(payload),
      );
      if (typeof unsubscribe === "function") cleanups.push(unsubscribe);
    } catch {
      // Ignore bridge subscription errors in non-desktop environments.
    }
  }

  return () => {
    for (const fn of cleanups) {
      try {
        fn();
      } catch {
        // Ignore cleanup errors.
      }
    }
  };
}
