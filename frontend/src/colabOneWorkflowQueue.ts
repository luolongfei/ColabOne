import { normalizeColabOneWorkflowDisplayName } from "./colabOneOutputGallery";
import {
  COLABONE_WORKFLOW_QUEUE_DEFAULT_LIMIT,
  type ColabOneSnapshot,
  type TaskStatus,
  type WorkflowTemplate,
} from "./types";

export const COLABONE_WORKFLOW_QUEUE_MAX_PENDING =
  COLABONE_WORKFLOW_QUEUE_DEFAULT_LIMIT;

export const COLABONE_WORKFLOW_QUEUE_CAPABILITY =
  "comfyui_workflow_queue" as const;

export type ColabOneWorkflowQueueBlockReason =
  | ""
  | "not_ready"
  | "uploading"
  | "starting"
  | "submitting"
  | "queue_full"
  | "host_auto_release"
  | "busy_exclusive"
  | "busy_legacy";

export interface ColabOneWorkflowQueueViewParams {
  state: ColabOneSnapshot;
  isShareMode: boolean;
  shareBusyOther?: boolean;
  comfyStarting?: boolean;
  submittingRun?: boolean;
  hasUploadingField?: boolean;
  localBusy?: boolean;
  hasLocalOperation?: boolean;
}

export interface ColabOneWorkflowQueueView {
  supported: boolean;
  limit: number;
  runningTask: TaskStatus | undefined;
  queuedTasks: TaskStatus[];
  globalPendingCount: number;
  isFull: boolean;
  hasOtherRunningWorkflow: boolean;
  hostAutoReleaseArmed: boolean;
  hasNonWorkflowRunningTask: boolean;
  willEnqueueOnSubmit: boolean;
  canSubmit: boolean;
  blockReason: ColabOneWorkflowQueueBlockReason;
}

function normalizePositiveInt(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) {
    return null;
  }
  return Math.floor(value);
}

function normalizeNonNegativeInt(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) {
    return 0;
  }
  return Math.floor(value);
}

function normalizeCreatedAt(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0
    ? value
    : Number.MAX_SAFE_INTEGER;
}

export function isColabOneWorkflowTask(task?: TaskStatus | null): boolean {
  return task?.kind === "comfyui_run" && !task.local_api;
}

export function isColabOneExclusiveNonWorkflowTask(
  task?: TaskStatus | null,
): boolean {
  return Boolean(
    task &&
    !task.local_api &&
    task.state === "running" &&
    task.kind !== "comfyui_run",
  );
}

export const isColabOneNonWorkflowRunningTask =
  isColabOneExclusiveNonWorkflowTask;

export function getColabOneRunningWorkflowTask(
  tasks?: readonly TaskStatus[],
): TaskStatus | undefined {
  if (!Array.isArray(tasks) || tasks.length === 0) {
    return undefined;
  }
  return tasks.find(
    (task) => isColabOneWorkflowTask(task) && task.state === "running",
  );
}

export function getColabOneQueuedWorkflowTasks(
  tasks?: readonly TaskStatus[],
): TaskStatus[] {
  if (!Array.isArray(tasks) || tasks.length === 0) {
    return [];
  }
  return tasks
    .filter((task) => isColabOneWorkflowTask(task) && task.state === "queued")
    .slice()
    .sort((a, b) => {
      const posA = normalizePositiveInt(a.queue_position);
      const posB = normalizePositiveInt(b.queue_position);
      if (posA !== null && posB !== null && posA !== posB) {
        return posA - posB;
      }
      if (posA !== null && posB === null) {
        return -1;
      }
      if (posA === null && posB !== null) {
        return 1;
      }
      const createdA = normalizeCreatedAt(a.created_at);
      const createdB = normalizeCreatedAt(b.created_at);
      if (createdA !== createdB) {
        return createdA - createdB;
      }
      const idA = String(a.id || "");
      const idB = String(b.id || "");
      if (idA < idB) return -1;
      if (idA > idB) return 1;
      return 0;
    });
}

export function hasColabOneRemoteWorkflowQueue(
  capabilities?: readonly string[] | null,
): boolean {
  return Boolean(
    Array.isArray(capabilities) &&
    capabilities.includes(COLABONE_WORKFLOW_QUEUE_CAPABILITY),
  );
}

export function resolveColabOneTaskWorkflowName(
  task: Pick<TaskStatus, "model_id" | "workflow_name"> | null | undefined,
  workflows: readonly WorkflowTemplate[],
  fallbackName: string,
): string {
  const direct = normalizeColabOneWorkflowDisplayName(task?.workflow_name);
  if (direct) {
    return direct;
  }
  const workflowId =
    typeof task?.model_id === "string" ? task.model_id.trim() : "";
  if (workflowId && Array.isArray(workflows)) {
    const found = workflows.find((wf) => wf.id === workflowId);
    const matched = normalizeColabOneWorkflowDisplayName(found?.name);
    if (matched) {
      return matched;
    }
  }
  return fallbackName;
}

export function resolveColabOneQueueAheadCount(
  task: Pick<TaskStatus, "queue_ahead" | "queue_position"> | null | undefined,
  indexInOwnedQueue: number,
  hasOwnRunningTask: boolean,
): number {
  if (
    task &&
    typeof task.queue_ahead === "number" &&
    Number.isFinite(task.queue_ahead) &&
    task.queue_ahead >= 0
  ) {
    return Math.floor(task.queue_ahead);
  }
  if (
    task &&
    typeof task.queue_position === "number" &&
    Number.isFinite(task.queue_position) &&
    task.queue_position > 0
  ) {
    return Math.floor(task.queue_position);
  }
  const safeIndex =
    Number.isFinite(indexInOwnedQueue) && indexInOwnedQueue > 0
      ? Math.floor(indexInOwnedQueue)
      : 0;
  return (hasOwnRunningTask ? 1 : 0) + safeIndex;
}

export function resolveColabOneWorkflowQueueView(
  params: ColabOneWorkflowQueueViewParams,
): ColabOneWorkflowQueueView {
  const { state, isShareMode } = params;
  const runtime = state.runtime;
  const isStopped = runtime.state === "stopped";
  const gpuReady = runtime.state === "ready";
  const comfy = runtime.comfyui;
  const share = state.share;

  const tasks = isStopped
    ? []
    : (runtime.tasks || []).filter((task) => !task.local_api);
  const runningTask = getColabOneRunningWorkflowTask(tasks);
  const queuedTasks = getColabOneQueuedWorkflowTasks(tasks);
  const hasNonWorkflowRunningTask = tasks.some((task) =>
    isColabOneExclusiveNonWorkflowTask(task),
  );

  const supported = isShareMode
    ? Boolean(share?.queue_supported)
    : hasColabOneRemoteWorkflowQueue(runtime.capabilities);

  const rawLimit = isShareMode
    ? share?.queue_limit
    : comfy?.workflow_queue_limit;
  const limit =
    normalizePositiveInt(rawLimit) ?? COLABONE_WORKFLOW_QUEUE_MAX_PENDING;

  const remotePending = isStopped
    ? 0
    : normalizeNonNegativeInt(
        isShareMode ? share?.queue_pending : comfy?.workflow_queue_pending,
      );
  const globalPendingCount = isStopped
    ? 0
    : Math.max(queuedTasks.length, remotePending);

  const isFull = supported && globalPendingCount >= limit;
  const hasOtherRunningWorkflow =
    isShareMode && !isStopped && Boolean(share?.queue_running_other);
  const hostAutoReleaseArmed =
    isShareMode && !isStopped && Boolean(share?.host_auto_release_armed);

  const hasActiveManagedWorkflow =
    Boolean(runningTask) || queuedTasks.length > 0 || hasOtherRunningWorkflow;
  const willEnqueueOnSubmit = supported && hasActiveManagedWorkflow;

  const inferredComfyStarting =
    gpuReady &&
    (comfy?.state === "starting" ||
      tasks.some(
        (task) => task?.state === "running" && task.kind === "comfyui_start",
      ));
  const effectiveComfyStarting = Boolean(
    params.comfyStarting ?? inferredComfyStarting,
  );
  const effectiveShareBusyOther =
    isShareMode &&
    !isStopped &&
    Boolean(params.shareBusyOther ?? share?.busy_other);
  const hasLocalOperation = Boolean(
    params.hasLocalOperation ?? Boolean(state.operation),
  );

  const comfyRunning =
    gpuReady && Boolean(comfy?.running || comfy?.state === "ready");
  const hasCanvasDirectQueue =
    comfyRunning &&
    ((comfy?.queue_running || 0) > 0 || (comfy?.queue_pending || 0) > 0);

  let blockReason: ColabOneWorkflowQueueBlockReason = "";
  if (!gpuReady) {
    blockReason = "not_ready";
  } else if (effectiveComfyStarting) {
    blockReason = "starting";
  } else if (params.submittingRun) {
    blockReason = "submitting";
  } else if (params.hasUploadingField) {
    blockReason = "uploading";
  } else if (hostAutoReleaseArmed) {
    blockReason = "host_auto_release";
  } else if (
    hasNonWorkflowRunningTask ||
    effectiveShareBusyOther ||
    Boolean(params.localBusy) ||
    hasLocalOperation
  ) {
    blockReason = "busy_exclusive";
  } else if (supported && isFull) {
    blockReason = "queue_full";
  } else if (!supported && (hasActiveManagedWorkflow || hasCanvasDirectQueue)) {
    blockReason = "busy_legacy";
  }

  return {
    supported,
    limit,
    runningTask,
    queuedTasks,
    globalPendingCount,
    isFull,
    hasOtherRunningWorkflow,
    hostAutoReleaseArmed,
    hasNonWorkflowRunningTask,
    willEnqueueOnSubmit,
    canSubmit: blockReason === "",
    blockReason,
  };
}
