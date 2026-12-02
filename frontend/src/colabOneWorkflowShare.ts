import { ref } from "vue";
import {
  COLABONE_WEB_CLIENT_HEADER,
  COLABONE_WEB_CLIENT_VALUE,
  getColabOneWebAuthEpoch,
  isColabOneDesktopRuntime,
  markColabOneWebSessionAlive,
  notifyColabOneWebAuthRequired,
} from "./colabOneWebConsole";

export type ColabOneWorkflowShareTTLMode = "once" | "24h" | "7d" | "forever";
export type ColabOneWorkflowShareGPUMode = "shared" | "dedicated";
export type ColabOneWorkflowShareStatus =
  | "active"
  | "paused"
  | "expired"
  | "used"
  | "revoked";

export function normalizeColabOneWorkflowShareGPUMode(
  rawMode: unknown,
  allowGpuStart?: unknown,
): ColabOneWorkflowShareGPUMode {
  if (typeof rawMode === "string") {
    const clean = rawMode.trim().toLowerCase();
    if (clean === "dedicated") return "dedicated";
    if (clean === "shared") return "shared";
  }
  return allowGpuStart === true ? "dedicated" : "shared";
}

export const COLABONE_WORKFLOW_SHARE_GPU_TIERS = [
  "T4",
  "L4",
  "A100",
  "H100",
  "G4",
] as const;

export interface ColabOneWorkflowShareCreateRequest {
  label: string;
  title: string;
  workflow_ids: string[];
  ttl_mode: ColabOneWorkflowShareTTLMode;
  allow_gpu_use?: boolean;
  gpu_mode?: ColabOneWorkflowShareGPUMode;
  allow_gpu_start?: boolean;
  cu_limit?: number;
  allowed_gpus?: string[];
  allow_external_api?: boolean;
  allow_host_api_keys?: boolean;
  allow_download_output?: boolean;
  allow_delete_output?: boolean;
  allow_drive_export?: boolean;
}

export interface ColabOneWorkflowShareUpdateRequest {
  label?: string;
  title?: string;
  workflow_ids?: string[];
  paused?: boolean;
  allow_gpu_use?: boolean;
  gpu_mode?: ColabOneWorkflowShareGPUMode;
  allow_gpu_start?: boolean;
  cu_limit?: number;
  allowed_gpus?: string[];
  allow_external_api?: boolean;
  allow_host_api_keys?: boolean;
  allow_download_output?: boolean;
  allow_delete_output?: boolean;
  allow_drive_export?: boolean;
  stop_active_gpu?: boolean;
}

export type ColabOneWorkflowShareActionKind =
  | "pause"
  | "resume"
  | "stop_task"
  | "stop_all_tasks"
  | "release_gpu"
  | "kick_session"
  | "kick_sessions"
  | "block_ip"
  | "unblock_ip"
  | "reset_cu"
  | "delete_output";

export interface ColabOneWorkflowShareActionRequest {
  action: ColabOneWorkflowShareActionKind;
  task_id?: string;
  output_id?: string;
  output_ids?: string[];
  session_id?: string;
  ip?: string;
  reason?: string;
}

export interface ColabOneWorkflowShareBlockedIP {
  ip: string;
  blocked_at: number;
  reason?: string;
  country?: string;
}

export type ColabOneWorkflowSharePresenceState =
  | "active"
  | "idle"
  | "background"
  | "offline";

export type ColabOneWorkflowShareActivityKind =
  | ""
  | "home"
  | "workflow"
  | "outputs"
  | "ai_config"
  | "model_studio"
  | "pose_studio"
  | "running";

export interface ColabOneWorkflowSharePresenceReport {
  tab_id: string;
  state: ColabOneWorkflowSharePresenceState;
  visible: boolean;
  focused: boolean;
  activity_kind?: ColabOneWorkflowShareActivityKind;
  workflow_id?: string;
  activity?: string;
}

export interface ColabOneWorkflowShareSessionView {
  session_id: string;
  client_ip: string;
  ip_source?: string;
  country?: string;
  device?: string;
  user_agent?: string;
  online: boolean;
  presence_state?: ColabOneWorkflowSharePresenceState;
  page_visible?: boolean;
  page_focused?: boolean;
  current_activity?: string;
  current_activity_kind?: ColabOneWorkflowShareActivityKind;
  current_workflow_id?: string;
  presence_since?: number;
  tab_count?: number;
  created_at: number;
  last_seen: number;
  last_action?: string;
  last_action_at?: number;
  active_tasks?: number;
}

export interface ColabOneWorkflowShareAuditEntry {
  id: string;
  timestamp: number;
  actor: "guest" | "admin" | "system";
  category: "access" | "workflow" | "gpu" | "output" | "ai" | "governance";
  action: string;
  outcome: "ok" | "blocked" | "error";
  session_id?: string;
  client_ip?: string;
  ip_source?: string;
  country?: string;
  device?: string;
  summary: string;
  detail?: string;
  workflow_id?: string;
  task_id?: string;
  output_id?: string;
}

export interface ColabOneWorkflowShareSummary {
  id: string;
  label: string;
  title: string;
  workflow_ids: string[];
  ttl_mode: ColabOneWorkflowShareTTLMode;
  single_use: boolean;
  status: ColabOneWorkflowShareStatus;
  created_at: number;
  expires_at: number;
  revoked_at?: number;
  consumed_at?: number;
  active_sessions: number;
  online_sessions: number;
  online_unique_ips: number;
  background_sessions: number;
  blocked_ip_count: number;
  output_count: number;
  url?: string;
  local_url?: string;
  uses_public_host: boolean;
  can_copy_link: boolean;
  paused: boolean;
  allow_gpu_use: boolean;
  gpu_mode: ColabOneWorkflowShareGPUMode;
  allow_gpu_start: boolean;
  cu_limit: number;
  cu_used: number;
  cu_exhausted: boolean;
  allowed_gpus: string[];
  preferred_gpu?: string;
  idle_minutes: number;
  release_mode: string;
  allow_external_api: boolean;
  allow_host_api_keys: boolean;
  allow_download_output: boolean;
  allow_delete_output: boolean;
  allow_drive_export: boolean;
  active_task_count: number;
  owns_active_gpu: boolean;
}

export interface ColabOneWorkflowShareListState {
  shares: ColabOneWorkflowShareSummary[];
  active_count: number;
  total_active_sessions: number;
  total_online_sessions: number;
  total_online_unique_ips: number;
  total_background_sessions: number;
  presence_version?: number;
}

export interface ColabOneWorkflowShareActiveTask {
  id: string;
  kind: string;
  workflow_id?: string;
  workflow_name?: string;
  state: string;
  progress: number;
  message?: string;
  summary?: string;
  local_api: boolean;
  session_id?: string;
  client_ip?: string;
  created_at?: number;
  elapsed_seconds?: number;
  queue_position?: number;
}

export type ColabOneWorkflowShareWorkAvailability =
  | "live"
  | "local_api"
  | "drive"
  | "offline";

export interface ColabOneWorkflowShareWorkItem {
  id: string;
  workflow_id?: string;
  workflow_name?: string;
  kind: string;
  filename: string;
  extension?: string;
  mime?: string;
  size: number;
  created_at: number;
  elapsed?: number;
  task_id?: string;
  prompt_id?: string;
  is_inspect?: boolean;
  storage?: string;
  gpu_name?: string;
  provider_name?: string;
  drive_exported?: boolean;
  available: boolean;
  availability: ColabOneWorkflowShareWorkAvailability;
  shared_by_admin?: boolean;
  admin_share_count?: number;
  admin_share_ids?: string[];
  output_seq?: number;
  engine?: string;
  engine_label?: string;
  model_name?: string;
  fashion_model_id?: string;
  fashion_model_name?: string;
  hand_refiner?: string;
  hand_refiner_label?: string;
  hand_guard?: string;
  run_config?: Record<string, unknown> | null;
}

export interface ColabOneWorkflowShareGuestConfig {
  openai_configured: boolean;
  openai_masked_key?: string;
  openai_using_host_key?: boolean;
  volcengine_configured: boolean;
  volcengine_masked_key?: string;
  volcengine_using_host_key?: boolean;
  host_global_allowed?: boolean;
  host_openai_configured?: boolean;
  host_volcengine_configured?: boolean;
  fashion_model_count: number;
}

export interface ColabOneWorkflowShareDetail {
  share: ColabOneWorkflowShareSummary;
  runtime_state: string;
  runtime_gpu_name?: string;
  runtime_rate?: number;
  active_tasks: ColabOneWorkflowShareActiveTask[];
  works: ColabOneWorkflowShareWorkItem[];
  guest_config: ColabOneWorkflowShareGuestConfig;
  sessions: ColabOneWorkflowShareSessionView[];
  blocked_ips: ColabOneWorkflowShareBlockedIP[];
  logs: ColabOneWorkflowShareAuditEntry[];
}

export interface ColabOneWorkflowShareActionResult {
  ok: boolean;
  action: string;
  message?: string;
  cancelled_ids?: string[];
  gpu_released?: boolean;
  kicked_count?: number;
  blocked_ip?: string;
  detail: ColabOneWorkflowShareDetail;
}

export interface ColabOneWorkflowShareCapabilities {
  runtime: "web-share";
  version: string;
  share_id: string;
  title: string;
  allowed_workflow_ids: string[];
  paused: boolean;
  allow_gpu_use: boolean;
  gpu_mode: ColabOneWorkflowShareGPUMode;
  allow_gpu_start: boolean;
  allow_external_api: boolean;
  allow_host_api_keys: boolean;
  can_download_output: boolean;
  can_delete_output: boolean;
  can_export_to_host_drive: boolean;
}

export const COLABONE_SHARE_CLIENT_HEADER = "X-ColabOne-Client";
export const COLABONE_SHARE_CLIENT_VALUE = "web-share";
export const COLABONE_SHARE_AUTH_REQUIRED_EVENT =
  "colabone:workflow-share-auth-required";

export const colabOneWorkflowShareMode = ref(false);
export const colabOneWorkflowShareSessionExpired = ref(false);
export const colabOneWorkflowShareId = ref("");
export const colabOneWorkflowShareCapabilities =
  ref<ColabOneWorkflowShareCapabilities | null>(null);

const COLABONE_OUTPUT_ID_RE = /^[a-f0-9]{32}$/;
const VALID_TTL_MODES: ReadonlySet<ColabOneWorkflowShareTTLMode> = new Set([
  "once",
  "24h",
  "7d",
  "forever",
]);
const VALID_STATUSES: ReadonlySet<ColabOneWorkflowShareStatus> = new Set([
  "active",
  "paused",
  "expired",
  "used",
  "revoked",
]);

let cachedShareSnapshotETag = "";
let cachedShareSnapshotRaw = "";
let shareSnapshotReqSeq = 0;
let shareSnapshotAppliedSeq = 0;
let shareSnapshotEpoch = 0;
let shareAuthEpoch = 0;

export function isColabOneWorkflowSharePath(pathname?: string): boolean {
  const raw =
    pathname !== undefined
      ? String(pathname)
      : typeof window !== "undefined"
        ? String(window.location?.pathname || "")
        : "";
  const cleanPath = raw.split(/[?#]/)[0] || "";
  return cleanPath === "/share" || cleanPath.startsWith("/share/");
}

export function isColabOneWorkflowShareActive(): boolean {
  return (
    colabOneWorkflowShareMode.value ||
    (!isColabOneDesktopRuntime() && isColabOneWorkflowSharePath())
  );
}

export function createColabOneDefaultWorkflowShareListState(): ColabOneWorkflowShareListState {
  return {
    shares: [],
    active_count: 0,
    total_active_sessions: 0,
    total_online_sessions: 0,
    total_online_unique_ips: 0,
    total_background_sessions: 0,
  };
}

function normalizeStringList(raw: unknown): string[] {
  if (!Array.isArray(raw)) {
    return [];
  }
  const seen = new Set<string>();
  const result: string[] = [];
  for (const item of raw) {
    if (typeof item !== "string") continue;
    const trimmed = item.trim();
    if (!trimmed || seen.has(trimmed)) continue;
    seen.add(trimmed);
    result.push(trimmed);
  }
  return result;
}

function normalizeNonNegativeInt(raw: unknown): number {
  return typeof raw === "number" && Number.isFinite(raw) && raw > 0
    ? Math.floor(raw)
    : 0;
}

function normalizeNonNegativeNumber(raw: unknown): number {
  return typeof raw === "number" && Number.isFinite(raw) && raw > 0 ? raw : 0;
}

export function normalizeColabOneWorkflowShareSummary(
  raw: unknown,
): ColabOneWorkflowShareSummary | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return null;
  }
  const rec = raw as Record<string, unknown>;
  const id = typeof rec.id === "string" ? rec.id.trim() : "";
  if (!id) {
    return null;
  }

  const rawTTL = typeof rec.ttl_mode === "string" ? rec.ttl_mode.trim() : "";
  const ttlMode: ColabOneWorkflowShareTTLMode = VALID_TTL_MODES.has(
    rawTTL as ColabOneWorkflowShareTTLMode,
  )
    ? (rawTTL as ColabOneWorkflowShareTTLMode)
    : "24h";

  const rawStatus = typeof rec.status === "string" ? rec.status.trim() : "";
  const status: ColabOneWorkflowShareStatus = VALID_STATUSES.has(
    rawStatus as ColabOneWorkflowShareStatus,
  )
    ? (rawStatus as ColabOneWorkflowShareStatus)
    : "expired";

  const allowGPUUse =
    typeof rec.allow_gpu_use === "boolean" ? rec.allow_gpu_use : true;
  const gpuMode = normalizeColabOneWorkflowShareGPUMode(
    rec.gpu_mode,
    rec.allow_gpu_start,
  );
  const allowGPUStart = allowGPUUse && gpuMode === "dedicated";
  const cuLimit = normalizeNonNegativeNumber(rec.cu_limit);
  const cuUsed = normalizeNonNegativeNumber(rec.cu_used);
  const summary: ColabOneWorkflowShareSummary = {
    id,
    label: typeof rec.label === "string" ? rec.label.trim() : "",
    title: typeof rec.title === "string" ? rec.title.trim() : "",
    workflow_ids: normalizeStringList(rec.workflow_ids),
    ttl_mode: ttlMode,
    single_use:
      typeof rec.single_use === "boolean" ? rec.single_use : ttlMode === "once",
    status,
    created_at: normalizeNonNegativeNumber(rec.created_at),
    expires_at: normalizeNonNegativeNumber(rec.expires_at),
    active_sessions: normalizeNonNegativeInt(rec.active_sessions),
    online_sessions: normalizeNonNegativeInt(rec.online_sessions),
    online_unique_ips: normalizeNonNegativeInt(rec.online_unique_ips),
    background_sessions: normalizeNonNegativeInt(rec.background_sessions),
    blocked_ip_count: normalizeNonNegativeInt(rec.blocked_ip_count),
    output_count: normalizeNonNegativeInt(rec.output_count),
    uses_public_host: Boolean(rec.uses_public_host),
    can_copy_link: Boolean(rec.can_copy_link),
    paused: Boolean(rec.paused) || status === "paused",
    allow_gpu_use: allowGPUUse,
    gpu_mode: gpuMode,
    allow_gpu_start: allowGPUStart,
    cu_limit: cuLimit,
    cu_used: cuUsed,
    cu_exhausted:
      typeof rec.cu_exhausted === "boolean"
        ? rec.cu_exhausted
        : cuLimit > 0 && cuUsed >= cuLimit,
    allowed_gpus: normalizeStringList(rec.allowed_gpus),
    ...(typeof rec.preferred_gpu === "string" && rec.preferred_gpu.trim()
      ? { preferred_gpu: rec.preferred_gpu.trim() }
      : {}),
    idle_minutes: normalizeNonNegativeInt(rec.idle_minutes) || 30,
    release_mode:
      typeof rec.release_mode === "string" && rec.release_mode.trim() === "never"
        ? "never"
        : "idle",
    allow_external_api:
      typeof rec.allow_external_api === "boolean"
        ? rec.allow_external_api
        : true,
    allow_host_api_keys:
      (typeof rec.allow_external_api === "boolean"
        ? rec.allow_external_api
        : true) && Boolean(rec.allow_host_api_keys),
    allow_download_output:
      typeof rec.allow_download_output === "boolean"
        ? rec.allow_download_output
        : true,
    allow_delete_output:
      typeof rec.allow_delete_output === "boolean"
        ? rec.allow_delete_output
        : true,
    allow_drive_export:
      typeof rec.allow_drive_export === "boolean"
        ? rec.allow_drive_export
        : true,
    active_task_count: normalizeNonNegativeInt(rec.active_task_count),
    owns_active_gpu: Boolean(rec.owns_active_gpu),
  };

  if (
    typeof rec.revoked_at === "number" &&
    Number.isFinite(rec.revoked_at) &&
    rec.revoked_at > 0
  ) {
    summary.revoked_at = rec.revoked_at;
  }
  if (
    typeof rec.consumed_at === "number" &&
    Number.isFinite(rec.consumed_at) &&
    rec.consumed_at > 0
  ) {
    summary.consumed_at = rec.consumed_at;
  }
  if (typeof rec.url === "string" && rec.url.trim()) {
    summary.url = rec.url.trim();
  }
  if (typeof rec.local_url === "string" && rec.local_url.trim()) {
    summary.local_url = rec.local_url.trim();
  }

  return summary;
}

export function normalizeColabOneWorkflowShareListState(
  raw: unknown,
): ColabOneWorkflowShareListState {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return createColabOneDefaultWorkflowShareListState();
  }
  const rec = raw as Record<string, unknown>;
  const hasSharesArray = Array.isArray(rec.shares);
  const shares: ColabOneWorkflowShareSummary[] = [];
  if (hasSharesArray) {
    const seen = new Set<string>();
    for (const item of rec.shares as unknown[]) {
      const normalized = normalizeColabOneWorkflowShareSummary(item);
      if (!normalized || seen.has(normalized.id)) continue;
      seen.add(normalized.id);
      shares.push(normalized);
    }
  }

  const computedActiveCount = shares.filter((s) => s.status === "active").length;
  const computedTotalSessions = shares.reduce(
    (sum, s) => sum + s.active_sessions,
    0,
  );
  const computedTotalOnline = shares.reduce(
    (sum, s) => sum + s.online_sessions,
    0,
  );
  const computedTotalBackground = shares.reduce(
    (sum, s) => sum + s.background_sessions,
    0,
  );

  const activeCount = hasSharesArray
    ? computedActiveCount
    : typeof rec.active_count === "number" &&
        Number.isFinite(rec.active_count) &&
        rec.active_count >= 0
      ? Math.floor(rec.active_count)
      : 0;

  const totalActiveSessions = hasSharesArray
    ? computedTotalSessions
    : typeof rec.total_active_sessions === "number" &&
        Number.isFinite(rec.total_active_sessions) &&
        rec.total_active_sessions >= 0
      ? Math.floor(rec.total_active_sessions)
      : 0;

  const totalOnlineSessions = hasSharesArray
    ? computedTotalOnline
    : normalizeNonNegativeInt(rec.total_online_sessions);

  const totalBackgroundSessions = hasSharesArray
    ? computedTotalBackground
    : normalizeNonNegativeInt(rec.total_background_sessions);

  const totalOnlineUniqueIPs =
    typeof rec.total_online_unique_ips === "number" &&
    Number.isFinite(rec.total_online_unique_ips) &&
    rec.total_online_unique_ips >= 0
      ? Math.floor(rec.total_online_unique_ips)
      : totalOnlineSessions;

  const presenceVersion = normalizeNonNegativeInt(rec.presence_version);

  return {
    shares,
    active_count: activeCount,
    total_active_sessions: totalActiveSessions,
    total_online_sessions: totalOnlineSessions,
    total_online_unique_ips: totalOnlineUniqueIPs,
    total_background_sessions: totalBackgroundSessions,
    ...(presenceVersion > 0 ? { presence_version: presenceVersion } : {}),
  };
}

function normalizeShareCapabilitiesPayload(
  raw: unknown,
): ColabOneWorkflowShareCapabilities {
  const rec =
    raw && typeof raw === "object" && !Array.isArray(raw)
      ? (raw as Record<string, unknown>)
      : {};
  const allowGpuUse =
    typeof rec.allow_gpu_use === "boolean" ? rec.allow_gpu_use : true;
  const gpuMode = normalizeColabOneWorkflowShareGPUMode(
    rec.gpu_mode,
    rec.allow_gpu_start,
  );
  return {
    runtime: "web-share",
    version: typeof rec.version === "string" ? rec.version : "",
    share_id: typeof rec.share_id === "string" ? rec.share_id.trim() : "",
    title: typeof rec.title === "string" ? rec.title.trim() : "",
    allowed_workflow_ids: normalizeStringList(rec.allowed_workflow_ids),
    paused: Boolean(rec.paused),
    allow_gpu_use: allowGpuUse,
    gpu_mode: gpuMode,
    allow_gpu_start: allowGpuUse && gpuMode === "dedicated",
    allow_external_api:
      typeof rec.allow_external_api === "boolean"
        ? rec.allow_external_api
        : true,
    allow_host_api_keys:
      (typeof rec.allow_external_api === "boolean"
        ? rec.allow_external_api
        : true) && Boolean(rec.allow_host_api_keys),
    can_download_output:
      typeof rec.can_download_output === "boolean"
        ? rec.can_download_output
        : true,
    can_delete_output:
      typeof rec.can_delete_output === "boolean" ? rec.can_delete_output : true,
    can_export_to_host_drive: Boolean(rec.can_export_to_host_drive),
  };
}

export function normalizeColabOneWorkflowShareDetail(
  raw: unknown,
): ColabOneWorkflowShareDetail | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return null;
  }
  const rec = raw as Record<string, unknown>;
  const share = normalizeColabOneWorkflowShareSummary(rec.share);
  if (!share) return null;
  const activeTasks: ColabOneWorkflowShareActiveTask[] = Array.isArray(
    rec.active_tasks,
  )
    ? (rec.active_tasks as Record<string, unknown>[])
        .filter((it) => it && typeof it === "object")
        .map((it) => ({
          id: typeof it.id === "string" ? it.id.trim() : "",
          kind: typeof it.kind === "string" ? it.kind.trim() : "",
          workflow_id:
            typeof it.workflow_id === "string" ? it.workflow_id.trim() : "",
          workflow_name:
            typeof it.workflow_name === "string"
              ? it.workflow_name.trim()
              : "",
          state: typeof it.state === "string" ? it.state.trim() : "",
          progress: normalizeNonNegativeNumber(it.progress),
          message: typeof it.message === "string" ? it.message.trim() : "",
          summary: typeof it.summary === "string" ? it.summary.trim() : "",
          local_api: Boolean(it.local_api),
          ...(typeof it.session_id === "string" && it.session_id.trim()
            ? { session_id: it.session_id.trim() }
            : {}),
          ...(typeof it.client_ip === "string" && it.client_ip.trim()
            ? { client_ip: it.client_ip.trim() }
            : {}),
          created_at: normalizeNonNegativeNumber(it.created_at),
          elapsed_seconds: normalizeNonNegativeNumber(it.elapsed_seconds),
          queue_position: normalizeNonNegativeInt(it.queue_position),
        }))
        .filter((t) => Boolean(t.id))
    : [];
  const validAvail = new Set<ColabOneWorkflowShareWorkAvailability>([
    "live",
    "local_api",
    "drive",
    "offline",
  ]);
  const works: ColabOneWorkflowShareWorkItem[] = Array.isArray(rec.works)
    ? (rec.works as Record<string, unknown>[])
        .filter((it) => it && typeof it === "object")
        .map((it) => {
          const rawAvail =
            typeof it.availability === "string"
              ? it.availability.trim()
              : "offline";
          const availability: ColabOneWorkflowShareWorkAvailability =
            validAvail.has(rawAvail as ColabOneWorkflowShareWorkAvailability)
              ? (rawAvail as ColabOneWorkflowShareWorkAvailability)
              : "offline";
          return {
            id: typeof it.id === "string" ? it.id.trim() : "",
            workflow_id:
              typeof it.workflow_id === "string" ? it.workflow_id.trim() : "",
            workflow_name:
              typeof it.workflow_name === "string"
                ? it.workflow_name.trim()
                : "",
            kind: typeof it.kind === "string" ? it.kind.trim() : "image",
            filename:
              typeof it.filename === "string" ? it.filename.trim() : "",
            extension:
              typeof it.extension === "string" ? it.extension.trim() : "",
            mime: typeof it.mime === "string" ? it.mime.trim() : "",
            size: normalizeNonNegativeInt(it.size),
            created_at: normalizeNonNegativeNumber(it.created_at),
            elapsed: normalizeNonNegativeNumber(it.elapsed),
            task_id: typeof it.task_id === "string" ? it.task_id.trim() : "",
            prompt_id:
              typeof it.prompt_id === "string" ? it.prompt_id.trim() : "",
            ...(typeof it.is_inspect === "boolean"
              ? { is_inspect: it.is_inspect }
              : {}),
            storage: typeof it.storage === "string" ? it.storage.trim() : "",
            gpu_name: typeof it.gpu_name === "string" ? it.gpu_name.trim() : "",
            provider_name:
              typeof it.provider_name === "string"
                ? it.provider_name.trim()
                : "",
            drive_exported: Boolean(it.drive_exported),
            available: Boolean(it.available),
            availability,
            ...(typeof it.shared_by_admin === "boolean"
              ? { shared_by_admin: it.shared_by_admin }
              : {}),
            ...(normalizeNonNegativeInt(it.admin_share_count) > 0
              ? { admin_share_count: normalizeNonNegativeInt(it.admin_share_count) }
              : {}),
            ...(Array.isArray(it.admin_share_ids)
              ? { admin_share_ids: normalizeStringList(it.admin_share_ids) }
              : {}),
            ...(normalizeNonNegativeInt(it.output_seq) > 0
              ? { output_seq: normalizeNonNegativeInt(it.output_seq) }
              : {}),
            ...(typeof it.engine === "string" && it.engine.trim()
              ? { engine: it.engine.trim() }
              : {}),
            ...(typeof it.engine_label === "string" && it.engine_label.trim()
              ? { engine_label: it.engine_label.trim() }
              : {}),
            ...(typeof it.model_name === "string" && it.model_name.trim()
              ? { model_name: it.model_name.trim() }
              : {}),
            ...(typeof it.fashion_model_id === "string" &&
            it.fashion_model_id.trim()
              ? { fashion_model_id: it.fashion_model_id.trim() }
              : {}),
            ...(typeof it.fashion_model_name === "string" &&
            it.fashion_model_name.trim()
              ? { fashion_model_name: it.fashion_model_name.trim() }
              : {}),
            ...(typeof it.hand_refiner === "string" && it.hand_refiner.trim()
              ? { hand_refiner: it.hand_refiner.trim() }
              : {}),
            ...(typeof it.hand_refiner_label === "string" &&
            it.hand_refiner_label.trim()
              ? { hand_refiner_label: it.hand_refiner_label.trim() }
              : {}),
            ...(typeof it.hand_guard === "string" && it.hand_guard.trim()
              ? { hand_guard: it.hand_guard.trim() }
              : {}),
            ...(it.run_config &&
            typeof it.run_config === "object" &&
            !Array.isArray(it.run_config)
              ? { run_config: it.run_config as Record<string, unknown> }
              : {}),
          };
        })
        .filter((w) => Boolean(w.id))
    : [];
  const rawCfg =
    rec.guest_config &&
    typeof rec.guest_config === "object" &&
    !Array.isArray(rec.guest_config)
      ? (rec.guest_config as Record<string, unknown>)
      : {};
  const guestConfig: ColabOneWorkflowShareGuestConfig = {
    openai_configured: Boolean(rawCfg.openai_configured),
    ...(typeof rawCfg.openai_masked_key === "string" &&
    rawCfg.openai_masked_key.trim()
      ? { openai_masked_key: rawCfg.openai_masked_key.trim() }
      : {}),
    ...(rawCfg.openai_using_host_key === true
      ? { openai_using_host_key: true }
      : {}),
    volcengine_configured: Boolean(rawCfg.volcengine_configured),
    ...(typeof rawCfg.volcengine_masked_key === "string" &&
    rawCfg.volcengine_masked_key.trim()
      ? { volcengine_masked_key: rawCfg.volcengine_masked_key.trim() }
      : {}),
    ...(rawCfg.volcengine_using_host_key === true
      ? { volcengine_using_host_key: true }
      : {}),
    ...(typeof rawCfg.host_global_allowed === "boolean"
      ? { host_global_allowed: rawCfg.host_global_allowed }
      : {}),
    ...(typeof rawCfg.host_openai_configured === "boolean"
      ? { host_openai_configured: rawCfg.host_openai_configured }
      : {}),
    ...(typeof rawCfg.host_volcengine_configured === "boolean"
      ? { host_volcengine_configured: rawCfg.host_volcengine_configured }
      : {}),
    fashion_model_count: normalizeNonNegativeInt(rawCfg.fashion_model_count),
  };
  const sessions: ColabOneWorkflowShareSessionView[] = Array.isArray(
    rec.sessions,
  )
    ? (rec.sessions as Record<string, unknown>[])
        .filter((it) => it && typeof it === "object")
        .map((it) => ({
          session_id:
            typeof it.session_id === "string" ? it.session_id.trim() : "",
          client_ip:
            typeof it.client_ip === "string" ? it.client_ip.trim() : "",
          ...(typeof it.ip_source === "string" && it.ip_source.trim()
            ? { ip_source: it.ip_source.trim() }
            : {}),
          ...(typeof it.country === "string" && it.country.trim()
            ? { country: it.country.trim().toUpperCase() }
            : {}),
          ...(typeof it.device === "string" && it.device.trim()
            ? { device: it.device.trim() }
            : {}),
          ...(typeof it.user_agent === "string" && it.user_agent.trim()
            ? { user_agent: it.user_agent.trim() }
            : {}),
          online: Boolean(it.online),
          presence_state: (
            it.presence_state === "active" ||
            it.presence_state === "idle" ||
            it.presence_state === "background" ||
            it.presence_state === "offline"
              ? it.presence_state
              : Boolean(it.online)
                ? "active"
                : "offline"
          ) as ColabOneWorkflowSharePresenceState,
          ...(typeof it.page_visible === "boolean"
            ? { page_visible: it.page_visible }
            : {}),
          ...(typeof it.page_focused === "boolean"
            ? { page_focused: it.page_focused }
            : {}),
          ...(typeof it.current_activity === "string" &&
          it.current_activity.trim()
            ? { current_activity: it.current_activity.trim() }
            : {}),
          ...(typeof it.current_activity_kind === "string" &&
          (it.current_activity_kind === "home" ||
            it.current_activity_kind === "workflow" ||
            it.current_activity_kind === "outputs" ||
            it.current_activity_kind === "ai_config" ||
            it.current_activity_kind === "model_studio" ||
            it.current_activity_kind === "pose_studio" ||
            it.current_activity_kind === "running")
            ? {
                current_activity_kind:
                  it.current_activity_kind as ColabOneWorkflowShareActivityKind,
              }
            : {}),
          ...(typeof it.current_workflow_id === "string" &&
          it.current_workflow_id.trim()
            ? { current_workflow_id: it.current_workflow_id.trim() }
            : {}),
          ...(normalizeNonNegativeNumber(it.presence_since) > 0
            ? { presence_since: normalizeNonNegativeNumber(it.presence_since) }
            : {}),
          ...(normalizeNonNegativeInt(it.tab_count) > 0
            ? { tab_count: normalizeNonNegativeInt(it.tab_count) }
            : {}),
          created_at: normalizeNonNegativeNumber(it.created_at),
          last_seen: normalizeNonNegativeNumber(it.last_seen),
          ...(typeof it.last_action === "string" && it.last_action.trim()
            ? { last_action: it.last_action.trim() }
            : {}),
          ...(normalizeNonNegativeNumber(it.last_action_at) > 0
            ? { last_action_at: normalizeNonNegativeNumber(it.last_action_at) }
            : {}),
          ...(normalizeNonNegativeInt(it.active_tasks) > 0
            ? { active_tasks: normalizeNonNegativeInt(it.active_tasks) }
            : {}),
        }))
        .filter((s) => Boolean(s.session_id))
    : [];

  const blockedIPs: ColabOneWorkflowShareBlockedIP[] = Array.isArray(
    rec.blocked_ips,
  )
    ? (rec.blocked_ips as Record<string, unknown>[])
        .filter((it) => it && typeof it === "object")
        .map((it) => ({
          ip: typeof it.ip === "string" ? it.ip.trim() : "",
          blocked_at: normalizeNonNegativeNumber(it.blocked_at),
          ...(typeof it.reason === "string" && it.reason.trim()
            ? { reason: it.reason.trim() }
            : {}),
          ...(typeof it.country === "string" && it.country.trim()
            ? { country: it.country.trim().toUpperCase() }
            : {}),
        }))
        .filter((b) => Boolean(b.ip))
    : [];

  const validActors = new Set(["guest", "admin", "system"]);
  const validCategories = new Set([
    "access",
    "workflow",
    "gpu",
    "output",
    "ai",
    "governance",
  ]);
  const validOutcomes = new Set(["ok", "blocked", "error"]);
  const logs: ColabOneWorkflowShareAuditEntry[] = Array.isArray(rec.logs)
    ? (rec.logs as Record<string, unknown>[])
        .filter((it) => it && typeof it === "object")
        .map((it) => {
          const actorRaw =
            typeof it.actor === "string" ? it.actor.trim() : "guest";
          const catRaw =
            typeof it.category === "string" ? it.category.trim() : "workflow";
          const outRaw =
            typeof it.outcome === "string" ? it.outcome.trim() : "ok";
          return {
            id: typeof it.id === "string" ? it.id.trim() : "",
            timestamp: normalizeNonNegativeNumber(it.timestamp),
            actor: (validActors.has(actorRaw)
              ? actorRaw
              : "guest") as ColabOneWorkflowShareAuditEntry["actor"],
            category: (validCategories.has(catRaw)
              ? catRaw
              : "workflow") as ColabOneWorkflowShareAuditEntry["category"],
            action: typeof it.action === "string" ? it.action.trim() : "",
            outcome: (validOutcomes.has(outRaw)
              ? outRaw
              : "ok") as ColabOneWorkflowShareAuditEntry["outcome"],
            ...(typeof it.session_id === "string" && it.session_id.trim()
              ? { session_id: it.session_id.trim() }
              : {}),
            ...(typeof it.client_ip === "string" && it.client_ip.trim()
              ? { client_ip: it.client_ip.trim() }
              : {}),
            ...(typeof it.ip_source === "string" && it.ip_source.trim()
              ? { ip_source: it.ip_source.trim() }
              : {}),
            ...(typeof it.country === "string" && it.country.trim()
              ? { country: it.country.trim().toUpperCase() }
              : {}),
            ...(typeof it.device === "string" && it.device.trim()
              ? { device: it.device.trim() }
              : {}),
            summary: typeof it.summary === "string" ? it.summary.trim() : "",
            ...(typeof it.detail === "string" && it.detail.trim()
              ? { detail: it.detail.trim() }
              : {}),
            ...(typeof it.workflow_id === "string" && it.workflow_id.trim()
              ? { workflow_id: it.workflow_id.trim() }
              : {}),
            ...(typeof it.task_id === "string" && it.task_id.trim()
              ? { task_id: it.task_id.trim() }
              : {}),
            ...(typeof it.output_id === "string" && it.output_id.trim()
              ? { output_id: it.output_id.trim() }
              : {}),
          };
        })
        .filter((l) => Boolean(l.id || l.summary))
    : [];

  return {
    share,
    runtime_state:
      typeof rec.runtime_state === "string" && rec.runtime_state.trim()
        ? rec.runtime_state.trim()
        : "stopped",
    ...(typeof rec.runtime_gpu_name === "string" && rec.runtime_gpu_name.trim()
      ? { runtime_gpu_name: rec.runtime_gpu_name.trim() }
      : {}),
    ...(typeof rec.runtime_rate === "number" &&
    Number.isFinite(rec.runtime_rate) &&
    rec.runtime_rate > 0
      ? { runtime_rate: rec.runtime_rate }
      : {}),
    active_tasks: activeTasks,
    works,
    guest_config: guestConfig,
    sessions,
    blocked_ips: blockedIPs,
    logs,
  };
}

function notifyColabOneShareAuthRequired(): void {
  cachedShareSnapshotETag = "";
  cachedShareSnapshotRaw = "";
  shareSnapshotAppliedSeq = shareSnapshotReqSeq;
  shareSnapshotEpoch += 1;
  shareAuthEpoch += 1;
  colabOneWorkflowShareSessionExpired.value = true;
  if (
    typeof window !== "undefined" &&
    typeof window.dispatchEvent === "function"
  ) {
    const evt =
      typeof CustomEvent === "function"
        ? new CustomEvent(COLABONE_SHARE_AUTH_REQUIRED_EVENT)
        : new Event(COLABONE_SHARE_AUTH_REQUIRED_EVENT);
    window.dispatchEvent(evt);
  }
}

async function extractShareResponseError(
  res: Response,
  signal?: AbortSignal,
): Promise<string> {
  try {
    const text = (await res.text()).trim();
    if (text) {
      try {
        const parsed = JSON.parse(text) as { error?: unknown };
        if (typeof parsed?.error === "string" && parsed.error.trim()) {
          return parsed.error.trim();
        }
      } catch {
        // Not JSON; fall back to plain text when not an HTML error document.
      }
      if (!/^<!doctype\s+html|^<html/i.test(text)) {
        return text;
      }
    }
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") {
      throw err;
    }
    if (signal?.aborted) {
      throw new DOMException("Aborted", "AbortError");
    }
    // Ignore body read failures and fall back to error header or status code.
  }
  if (signal?.aborted) {
    throw new DOMException("Aborted", "AbortError");
  }
  const encodedHeaderErr = (res.headers?.get("X-ColabOne-Error") || "").trim();
  if (encodedHeaderErr) {
    try {
      const decoded = decodeURIComponent(encodedHeaderErr).trim();
      if (decoded) {
        return decoded;
      }
    } catch {
      return encodedHeaderErr;
    }
  }
  return `HTTP ${res.status}`;
}

function sanitizeDownloadFilename(raw: string): string {
  const cleaned = raw
    .replace(/[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, "")
    .trim()
    .replace(/^["']+|["']+$/g, "")
    .trim()
    .split(/[\\/]/)
    .pop()
    ?.replace(/^["']+|["']+$/g, "")
    .trim();
  if (!cleaned || /^\.+$/.test(cleaned) || cleaned.startsWith(".")) {
    return "";
  }
  return cleaned;
}

function parseContentDispositionFilename(header: string | null): string {
  if (!header) return "";
  const extMatch = header.match(
    /(?:^|[;\s])filename\*\s*=\s*(?:UTF-8|utf-8)'[^']*'([^;]+)/i,
  );
  if (extMatch?.[1]) {
    try {
      const decoded = decodeURIComponent(
        extMatch[1].trim().replace(/^["']|["']$/g, ""),
      );
      const safe = sanitizeDownloadFilename(decoded);
      if (safe) return safe;
    } catch {
      // Fall through to plain filename parameter.
    }
  }
  const quotedMatch = header.match(
    /(?:^|[;\s])filename\s*=\s*"((?:[^"\\]|\\.)+)"/i,
  );
  if (quotedMatch?.[1]) {
    const unescaped = quotedMatch[1].replace(/\\(.)/g, "$1");
    const safe = sanitizeDownloadFilename(unescaped);
    if (safe) return safe;
  }
  const bareMatch = header.match(/(?:^|[;\s])filename\s*=\s*([^;]+)/i);
  if (bareMatch?.[1]) {
    const safe = sanitizeDownloadFilename(bareMatch[1]);
    if (safe) return safe;
  }
  return "";
}

export function resetColabOneWorkflowShareSnapshotCache(): void {
  cachedShareSnapshotETag = "";
  cachedShareSnapshotRaw = "";
  shareSnapshotAppliedSeq = shareSnapshotReqSeq;
  shareSnapshotEpoch += 1;
}

export async function fetchColabOneWorkflowShareCapabilities(): Promise<ColabOneWorkflowShareCapabilities> {
  const reqAuthEpoch = shareAuthEpoch;
  const res = await fetch("/api/share/capabilities", {
    method: "GET",
    credentials: "same-origin",
    headers: {
      [COLABONE_SHARE_CLIENT_HEADER]: COLABONE_SHARE_CLIENT_VALUE,
    },
  });

  if (res.status === 401) {
    notifyColabOneShareAuthRequired();
    throw new Error("Unauthorized");
  }
  if (!res.ok) {
    throw new Error(await extractShareResponseError(res));
  }

  const payload = (await res.json()) as unknown;
  const caps = normalizeShareCapabilitiesPayload(payload);
  if (reqAuthEpoch === shareAuthEpoch) {
    colabOneWorkflowShareCapabilities.value = caps;
    if (caps.share_id) {
      colabOneWorkflowShareId.value = caps.share_id;
    }
    colabOneWorkflowShareSessionExpired.value = false;
  }
  return caps;
}

export async function colabOneReportWorkflowSharePresence(
  payload: ColabOneWorkflowSharePresenceReport,
  options?: { keepalive?: boolean },
): Promise<boolean> {
  if (typeof fetch !== "function") return false;
  try {
    const res = await fetch("/api/share/presence", {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      keepalive: Boolean(options?.keepalive),
      headers: {
        "Content-Type": "application/json",
        [COLABONE_SHARE_CLIENT_HEADER]: COLABONE_SHARE_CLIENT_VALUE,
      },
      body: JSON.stringify(payload),
    });
    if (res.status === 401 && !options?.keepalive) {
      notifyColabOneShareAuthRequired();
      return false;
    }
    return res.ok;
  } catch {
    return false;
  }
}

export async function colabOneWorkflowShareSnapshotRaw(): Promise<string> {
  const reqSeq = ++shareSnapshotReqSeq;
  const epoch = shareSnapshotEpoch;
  const reqAuthEpoch = shareAuthEpoch;
  const sentETag = cachedShareSnapshotETag;
  const sentRaw = cachedShareSnapshotRaw;
  const headers: Record<string, string> = {
    [COLABONE_SHARE_CLIENT_HEADER]: COLABONE_SHARE_CLIENT_VALUE,
  };
  if (sentETag && sentRaw) {
    headers["If-None-Match"] = sentETag;
  }

  const res = await fetch("/api/share/snapshot", {
    method: "GET",
    credentials: "same-origin",
    headers,
  });

  if (res.status === 401) {
    notifyColabOneShareAuthRequired();
    throw new Error("Unauthorized");
  }
  if (res.status === 304) {
    if (reqAuthEpoch !== shareAuthEpoch) {
      throw new Error("Unauthorized");
    }
    if (!sentRaw || epoch !== shareSnapshotEpoch) {
      // Cache was explicitly invalidated (e.g. session change or reset) while this
      // conditional GET was in flight; perform a fresh unconditional fetch.
      const freshEpoch = shareSnapshotEpoch;
      const freshAuthEpoch = shareAuthEpoch;
      const freshSeq = ++shareSnapshotReqSeq;
      const freshRes = await fetch("/api/share/snapshot", {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store",
        headers: {
          [COLABONE_SHARE_CLIENT_HEADER]: COLABONE_SHARE_CLIENT_VALUE,
        },
      });
      if (freshRes.status === 401) {
        notifyColabOneShareAuthRequired();
        throw new Error("Unauthorized");
      }
      if (!freshRes.ok) {
        throw new Error(await extractShareResponseError(freshRes));
      }
      const freshRaw = await freshRes.text();
      if (freshAuthEpoch !== shareAuthEpoch) {
        throw new Error("Unauthorized");
      }
      const freshETag = (freshRes.headers.get("ETag") || "").trim();
      if (freshEpoch === shareSnapshotEpoch && freshSeq > shareSnapshotAppliedSeq) {
        shareSnapshotAppliedSeq = freshSeq;
        cachedShareSnapshotRaw = freshRaw;
        cachedShareSnapshotETag = freshETag;
      }
      colabOneWorkflowShareSessionExpired.value = false;
      return freshRaw;
    }
    if (reqSeq > shareSnapshotAppliedSeq) {
      shareSnapshotAppliedSeq = reqSeq;
    }
    colabOneWorkflowShareSessionExpired.value = false;
    return sentRaw;
  }
  if (!res.ok) {
    throw new Error(await extractShareResponseError(res));
  }

  const raw = await res.text();
  const etag = (res.headers.get("ETag") || "").trim();
  if (epoch === shareSnapshotEpoch && reqSeq > shareSnapshotAppliedSeq) {
    shareSnapshotAppliedSeq = reqSeq;
    cachedShareSnapshotRaw = raw;
    cachedShareSnapshotETag = etag;
  }
  if (reqAuthEpoch === shareAuthEpoch) {
    colabOneWorkflowShareSessionExpired.value = false;
  }
  return raw;
}

export async function colabOneWorkflowShareCommandRaw(
  action: string,
  payload: Record<string, unknown> = {},
): Promise<string> {
  const reqAuthEpoch = shareAuthEpoch;
  const res = await fetch("/api/share/command", {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      [COLABONE_SHARE_CLIENT_HEADER]: COLABONE_SHARE_CLIENT_VALUE,
    },
    body: JSON.stringify({
      action,
      payload: payload ?? {},
    }),
  });

  if (res.status === 401) {
    notifyColabOneShareAuthRequired();
    throw new Error("Unauthorized");
  }
  if (!res.ok) {
    throw new Error(await extractShareResponseError(res));
  }

  if (reqAuthEpoch === shareAuthEpoch) {
    colabOneWorkflowShareSessionExpired.value = false;
  }
  return res.text();
}

export async function colabOneWorkflowShareOutputPreviewURL(
  id: string,
  signal?: AbortSignal,
): Promise<string> {
  if (signal?.aborted) {
    throw new DOMException("Aborted", "AbortError");
  }
  const cleanId = String(id || "").trim().toLowerCase();
  if (!COLABONE_OUTPUT_ID_RE.test(cleanId)) {
    throw new Error("Invalid output artifact ID");
  }

  const reqAuthEpoch = shareAuthEpoch;
  const mediaUrl = `/api/share/outputs/${cleanId}/media`;
  const res = await fetch(mediaUrl, {
    method: "HEAD",
    credentials: "same-origin",
    headers: {
      [COLABONE_SHARE_CLIENT_HEADER]: COLABONE_SHARE_CLIENT_VALUE,
    },
    ...(signal ? { signal } : {}),
  });

  if (res.status === 401) {
    notifyColabOneShareAuthRequired();
    throw new Error("Unauthorized");
  }
  if (!res.ok) {
    throw new Error(await extractShareResponseError(res, signal));
  }
  if (reqAuthEpoch === shareAuthEpoch) {
    colabOneWorkflowShareSessionExpired.value = false;
  }
  return mediaUrl;
}

export async function colabOneWorkflowShareDownloadOutput(
  id: string,
): Promise<string> {
  const cleanId = String(id || "").trim().toLowerCase();
  if (!COLABONE_OUTPUT_ID_RE.test(cleanId)) {
    throw new Error("Invalid output artifact ID");
  }

  const reqAuthEpoch = shareAuthEpoch;
  const downloadUrl = `/api/share/outputs/${cleanId}/download`;
  const res = await fetch(downloadUrl, {
    method: "HEAD",
    credentials: "same-origin",
    headers: {
      [COLABONE_SHARE_CLIENT_HEADER]: COLABONE_SHARE_CLIENT_VALUE,
    },
  });

  if (res.status === 401) {
    notifyColabOneShareAuthRequired();
    throw new Error("Unauthorized");
  }
  if (!res.ok) {
    throw new Error(await extractShareResponseError(res));
  }

  if (reqAuthEpoch === shareAuthEpoch) {
    colabOneWorkflowShareSessionExpired.value = false;
  }
  const filename =
    parseContentDispositionFilename(res.headers.get("Content-Disposition")) ||
    `ColabOne-${cleanId.slice(0, 8)}`;

  if (typeof document !== "undefined") {
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = filename;
    link.rel = "noopener";
    link.style.display = "none";
    document.body?.appendChild(link);
    link.click();
    link.remove();
  }
  return filename;
}

export function colabOneWorkflowShareDownloadOutputsZipURL(
  outputIDs: string[],
  suggestedName = "",
): string {
  const cleanIDs = Array.from(
    new Set(
      outputIDs
        .map((id) => String(id || "").trim().toLowerCase())
        .filter((id) => COLABONE_OUTPUT_ID_RE.test(id)),
    ),
  );
  if (!cleanIDs.length) {
    throw new Error("请至少选择一项有效作品");
  }
  const params = new URLSearchParams();
  params.set("ids", cleanIDs.join(","));
  const cleanName = String(suggestedName || "").trim();
  if (cleanName) {
    params.set("name", cleanName);
  }
  return `/api/share/outputs/zip?${params.toString()}`;
}

export async function colabOneWorkflowShareDownloadOutputsZip(
  outputIDs: string[],
  suggestedName = "",
): Promise<string> {
  const downloadUrl = colabOneWorkflowShareDownloadOutputsZipURL(
    outputIDs,
    suggestedName,
  );
  const reqAuthEpoch = shareAuthEpoch;
  const res = await fetch(downloadUrl, {
    method: "HEAD",
    credentials: "same-origin",
    headers: {
      [COLABONE_SHARE_CLIENT_HEADER]: COLABONE_SHARE_CLIENT_VALUE,
    },
  });
  if (res.status === 401) {
    notifyColabOneShareAuthRequired();
    throw new Error("Unauthorized");
  }
  if (!res.ok) {
    throw new Error(await extractShareResponseError(res));
  }
  if (reqAuthEpoch === shareAuthEpoch) {
    colabOneWorkflowShareSessionExpired.value = false;
  }
  const fallbackName = suggestedName.trim()
    ? `${suggestedName.trim().replace(/\.zip$/i, "")}.zip`
    : "colabone-share-outputs.zip";
  const filename =
    parseContentDispositionFilename(res.headers.get("Content-Disposition")) ||
    fallbackName;
  if (typeof document !== "undefined") {
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = filename;
    link.rel = "noopener";
    link.style.display = "none";
    document.body?.appendChild(link);
    link.click();
    link.remove();
  }
  return filename;
}

// ---------------------------------------------------------------------------
// Host Web Console API Helpers (browser mode without Desktop MyGo IPC)
// ---------------------------------------------------------------------------

async function colabOneWebWorkflowShareFetchJson(
  url: string,
  init: RequestInit,
): Promise<unknown> {
  const reqWebEpoch = getColabOneWebAuthEpoch();
  const res = await fetch(url, {
    ...init,
    credentials: "same-origin",
    headers: {
      [COLABONE_WEB_CLIENT_HEADER]: COLABONE_WEB_CLIENT_VALUE,
      ...(init.headers || {}),
    },
  });
  if (res.status === 401) {
    notifyColabOneWebAuthRequired();
    throw new Error("Unauthorized");
  }
  if (!res.ok) {
    throw new Error(await extractShareResponseError(res));
  }
  const data = (await res.json()) as unknown;
  markColabOneWebSessionAlive(reqWebEpoch);
  return data;
}

export async function colabOneWebGetWorkflowSharesState(): Promise<ColabOneWorkflowShareListState> {
  const payload = await colabOneWebWorkflowShareFetchJson(
    "/api/workflow-shares",
    {
      method: "GET",
    },
  );
  return normalizeColabOneWorkflowShareListState(payload);
}

export async function colabOneWebCreateWorkflowShare(
  req: ColabOneWorkflowShareCreateRequest,
): Promise<ColabOneWorkflowShareSummary> {
  const payload = await colabOneWebWorkflowShareFetchJson(
    "/api/workflow-shares",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(req),
    },
  );
  const normalized = normalizeColabOneWorkflowShareSummary(payload);
  if (!normalized) {
    throw new Error("创建工作流分享返回数据无效");
  }
  return normalized;
}

export async function colabOneWebRevokeWorkflowShare(
  id: string,
): Promise<ColabOneWorkflowShareListState> {
  const cleanId = encodeURIComponent(String(id || "").trim());
  const payload = await colabOneWebWorkflowShareFetchJson(
    `/api/workflow-shares/${cleanId}/revoke`,
    {
      method: "POST",
    },
  );
  return normalizeColabOneWorkflowShareListState(payload);
}

export async function colabOneWebDeleteWorkflowShare(
  id: string,
): Promise<ColabOneWorkflowShareListState> {
  const cleanId = encodeURIComponent(String(id || "").trim());
  const payload = await colabOneWebWorkflowShareFetchJson(
    `/api/workflow-shares/${cleanId}`,
    {
      method: "DELETE",
    },
  );
  return normalizeColabOneWorkflowShareListState(payload);
}

export async function colabOneWebGetWorkflowShareDetail(
  id: string,
): Promise<ColabOneWorkflowShareDetail> {
  const cleanId = encodeURIComponent(String(id || "").trim());
  const payload = await colabOneWebWorkflowShareFetchJson(
    `/api/workflow-shares/${cleanId}/detail`,
    {
      method: "GET",
    },
  );
  const normalized = normalizeColabOneWorkflowShareDetail(payload);
  if (!normalized) {
    throw new Error("获取工作流分享详情返回数据无效");
  }
  return normalized;
}

export async function colabOneWebUpdateWorkflowShare(
  id: string,
  req: ColabOneWorkflowShareUpdateRequest,
): Promise<ColabOneWorkflowShareDetail> {
  const cleanId = encodeURIComponent(String(id || "").trim());
  const payload = await colabOneWebWorkflowShareFetchJson(
    `/api/workflow-shares/${cleanId}`,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(req),
    },
  );
  const normalized = normalizeColabOneWorkflowShareDetail(payload);
  if (!normalized) {
    throw new Error("更新工作流分享配置返回数据无效");
  }
  return normalized;
}

export async function colabOneWebRunWorkflowShareAction(
  id: string,
  req: ColabOneWorkflowShareActionRequest,
): Promise<ColabOneWorkflowShareActionResult> {
  const cleanId = encodeURIComponent(String(id || "").trim());
  const payload = (await colabOneWebWorkflowShareFetchJson(
    `/api/workflow-shares/${cleanId}/action`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(req),
    },
  )) as Record<string, unknown>;
  const detail = normalizeColabOneWorkflowShareDetail(payload?.detail);
  if (!detail) {
    throw new Error("执行工作流分享操作返回数据无效");
  }
  return {
    ok: Boolean(payload?.ok ?? true),
    action: typeof payload?.action === "string" ? payload.action : req.action,
    ...(typeof payload?.message === "string" && payload.message.trim()
      ? { message: payload.message.trim() }
      : {}),
    ...(Array.isArray(payload?.cancelled_ids)
      ? { cancelled_ids: normalizeStringList(payload.cancelled_ids) }
      : {}),
    ...(typeof payload?.gpu_released === "boolean"
      ? { gpu_released: payload.gpu_released }
      : {}),
    ...(typeof payload?.kicked_count === "number"
      ? { kicked_count: normalizeNonNegativeInt(payload.kicked_count) }
      : {}),
    ...(typeof payload?.blocked_ip === "string" && payload.blocked_ip.trim()
      ? { blocked_ip: payload.blocked_ip.trim() }
      : {}),
    detail,
  };
}
