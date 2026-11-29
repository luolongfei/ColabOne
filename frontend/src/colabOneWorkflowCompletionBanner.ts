import {
  isColabOneInspectOutput,
  normalizeColabOneWorkflowDisplayName,
  type ColabOneOutputGroup,
} from "./colabOneOutputGallery";
import type { TaskStatus, WorkflowTemplate } from "./types";

export interface ColabOneCompletedWorkflowRecord {
  key: string;
  taskId: string;
  groupId: string;
  workflowId: string;
  workflowName: string;
  completedAt: number;
  outputCount: number;
}

function isValidUnixSeconds(val: unknown): val is number {
  return typeof val === "number" && Number.isFinite(val) && val > 0;
}

export function resolveColabOneTaskCompletedAt(
  task: Pick<TaskStatus, "finished_at" | "created_at" | "elapsed_seconds">,
  fallbackSec?: number,
): number {
  if (isValidUnixSeconds(task.finished_at)) {
    return task.finished_at;
  }
  if (
    isValidUnixSeconds(task.created_at) &&
    typeof task.elapsed_seconds === "number" &&
    Number.isFinite(task.elapsed_seconds) &&
    task.elapsed_seconds >= 0
  ) {
    return task.created_at + task.elapsed_seconds;
  }
  if (isValidUnixSeconds(fallbackSec)) {
    return fallbackSec;
  }
  if (isValidUnixSeconds(task.created_at)) {
    return task.created_at;
  }
  return 0;
}

export function formatColabOneCompletionClockTime(
  timestampSec: number,
  nowMs: number = Date.now(),
): string {
  if (!isValidUnixSeconds(timestampSec)) {
    return "";
  }
  const date = new Date(timestampSec * 1000);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  const pad2 = (n: number) => String(n).padStart(2, "0");
  const hh = pad2(date.getHours());
  const mm = pad2(date.getMinutes());
  const ss = pad2(date.getSeconds());
  const now = new Date(nowMs);
  const isSameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();
  if (isSameDay) {
    return `${hh}:${mm}:${ss}`;
  }
  const mon = pad2(date.getMonth() + 1);
  const day = pad2(date.getDate());
  return `${mon}-${day} ${hh}:${mm}:${ss}`;
}

export function findColabOneGroupForCompletedBanner(
  banner: Pick<
    ColabOneCompletedWorkflowRecord,
    "groupId" | "taskId" | "workflowId" | "completedAt"
  > | null,
  groupedOutputs: readonly ColabOneOutputGroup[],
): ColabOneOutputGroup | null {
  if (!groupedOutputs.length) {
    return null;
  }
  if (!banner) {
    return groupedOutputs[0] ?? null;
  }
  if (banner.groupId) {
    const exact = groupedOutputs.find((g) => g.id === banner.groupId);
    if (exact) return exact;
  }
  if (banner.taskId) {
    const byTask = groupedOutputs.find(
      (g) => g.taskId && g.taskId === banner.taskId,
    );
    if (byTask) return byTask;
  }
  if (banner.workflowId) {
    const byWorkflow = groupedOutputs.find(
      (g) =>
        g.workflowId === banner.workflowId &&
        (!isValidUnixSeconds(banner.completedAt) ||
          !isValidUnixSeconds(g.createdAt) ||
          Math.abs(g.createdAt - banner.completedAt) <= 300),
    );
    if (byWorkflow) return byWorkflow;
    const anyByWorkflow = groupedOutputs.find(
      (g) => g.workflowId === banner.workflowId,
    );
    if (anyByWorkflow) return anyByWorkflow;
  }
  return groupedOutputs[0] ?? null;
}

export function pickColabOnePreferredOutputItemId(
  group: ColabOneOutputGroup | null | undefined,
): string {
  if (!group || !group.items.length) {
    return "";
  }
  const primary = group.items.find((item) => !isColabOneInspectOutput(item));
  return (primary || group.items[0])?.id || "";
}

function resolveWorkflowLabel(
  workflowId: string,
  rawName: string,
  workflows: readonly WorkflowTemplate[],
  fallbackName: string,
): string {
  const normalized = normalizeColabOneWorkflowDisplayName(rawName);
  if (normalized) {
    return normalized;
  }
  if (workflowId) {
    const found = workflows.find((w) => w.id === workflowId);
    const foundName = normalizeColabOneWorkflowDisplayName(found?.name);
    if (foundName) {
      return foundName;
    }
  }
  return fallbackName;
}

function getGroupOutputCount(group: ColabOneOutputGroup): number {
  return group.primaryCount > 0 ? group.primaryCount : group.items.length;
}

export function resolveColabOneLatestCompletedWorkflow(params: {
  tasks?: readonly TaskStatus[];
  groupedOutputs: readonly ColabOneOutputGroup[];
  workflows: readonly WorkflowTemplate[];
  sessionLatest?: ColabOneCompletedWorkflowRecord | null;
  defaultWorkflowName: string;
}): ColabOneCompletedWorkflowRecord | null {
  const { tasks, groupedOutputs, workflows, sessionLatest, defaultWorkflowName } =
    params;

  const completedTasks = (tasks || []).filter(
    (task) => task.kind === "comfyui_run" && task.state === "completed",
  );
  const completedTaskById = new Map<string, TaskStatus>();
  for (const task of completedTasks) {
    if (task.id) {
      completedTaskById.set(task.id, task);
    }
  }

  let latestFromOutputs: ColabOneCompletedWorkflowRecord | null = null;
  const topGroup = groupedOutputs[0];
  if (topGroup && topGroup.items.length > 0) {
    const matchedTask = topGroup.taskId
      ? completedTaskById.get(topGroup.taskId)
      : undefined;
    const completedAt = matchedTask
      ? resolveColabOneTaskCompletedAt(matchedTask, topGroup.createdAt)
      : isValidUnixSeconds(topGroup.createdAt)
        ? topGroup.createdAt
        : 0;
    const workflowName = resolveWorkflowLabel(
      topGroup.workflowId,
      topGroup.workflowName,
      workflows,
      defaultWorkflowName,
    );
    const idAnchor = topGroup.taskId || topGroup.id;
    latestFromOutputs = {
      key: idAnchor,
      taskId: topGroup.taskId || "",
      groupId: topGroup.id,
      workflowId: topGroup.workflowId || matchedTask?.model_id || "",
      workflowName,
      completedAt,
      outputCount: getGroupOutputCount(topGroup),
    };
  }

  let latestFromSession: ColabOneCompletedWorkflowRecord | null = null;
  if (sessionLatest) {
    const matchedGroup = findColabOneGroupForCompletedBanner(
      sessionLatest,
      groupedOutputs,
    );
    const hasGroupMismatch = Boolean(
      sessionLatest.groupId &&
        (!matchedGroup || matchedGroup.id !== sessionLatest.groupId),
    );
    const hasTaskMismatch = Boolean(
      sessionLatest.taskId &&
        matchedGroup?.taskId &&
        matchedGroup.taskId !== sessionLatest.taskId,
    );
    const exactMatch = Boolean(
      matchedGroup &&
        !hasGroupMismatch &&
        !hasTaskMismatch &&
        ((sessionLatest.groupId && matchedGroup.id === sessionLatest.groupId) ||
          (sessionLatest.taskId &&
            matchedGroup.taskId &&
            matchedGroup.taskId === sessionLatest.taskId) ||
          (sessionLatest.workflowId &&
            matchedGroup.workflowId === sessionLatest.workflowId &&
            isValidUnixSeconds(matchedGroup.createdAt) &&
            matchedGroup.createdAt >= sessionLatest.completedAt - 120)),
    );
    if (exactMatch && matchedGroup) {
      const completedAt = isValidUnixSeconds(sessionLatest.completedAt)
        ? sessionLatest.completedAt
        : matchedGroup.createdAt;
      const workflowName = resolveWorkflowLabel(
        matchedGroup.workflowId || sessionLatest.workflowId,
        matchedGroup.workflowName || sessionLatest.workflowName,
        workflows,
        defaultWorkflowName,
      );
      const idAnchor = sessionLatest.taskId || matchedGroup.taskId || matchedGroup.id;
      latestFromSession = {
        key: idAnchor,
        taskId: sessionLatest.taskId || matchedGroup.taskId || "",
        groupId: matchedGroup.id,
        workflowId: matchedGroup.workflowId || sessionLatest.workflowId,
        workflowName,
        completedAt,
        outputCount: getGroupOutputCount(matchedGroup),
      };
    } else if (
      !sessionLatest.groupId &&
      groupedOutputs.length === 0 &&
      Boolean(sessionLatest.taskId) &&
      completedTaskById.has(sessionLatest.taskId)
    ) {
      // Newly finished in-session while outputs are still settling on the active runtime.
      latestFromSession = {
        ...sessionLatest,
        workflowName: resolveWorkflowLabel(
          sessionLatest.workflowId,
          sessionLatest.workflowName,
          workflows,
          defaultWorkflowName,
        ),
      };
    }
  }

  if (latestFromSession && latestFromOutputs) {
    return latestFromSession.completedAt >= latestFromOutputs.completedAt
      ? latestFromSession
      : latestFromOutputs;
  }

  return latestFromSession || latestFromOutputs;
}

export const COLABONE_DISMISSED_COMPLETED_BANNER_STORAGE_KEY =
  "colabone.comfy.dismissedCompletedBanner";

function getColabOneBannerStorage(): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage;
  } catch {
    try {
      return window.sessionStorage;
    } catch {
      return null;
    }
  }
}

function readDismissedBannerMap(): Record<string, string> {
  const storage = getColabOneBannerStorage();
  if (!storage) return {};
  try {
    const raw = storage.getItem(COLABONE_DISMISSED_COMPLETED_BANNER_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      const out: Record<string, string> = {};
      for (const [k, v] of Object.entries(parsed)) {
        if (typeof v === "string" && v) {
          out[k] = v;
        }
      }
      return out;
    }
  } catch {
    // Ignore corrupted or unavailable storage.
  }
  return {};
}

export function readColabOneDismissedCompletedBannerKey(scope: string): string {
  if (!scope) return "";
  return readDismissedBannerMap()[scope] || "";
}

export function writeColabOneDismissedCompletedBannerKey(
  scope: string,
  scopedKey: string,
): void {
  const storage = getColabOneBannerStorage();
  if (!storage || !scope) return;
  try {
    const map = readDismissedBannerMap();
    if (scopedKey) {
      map[scope] = scopedKey;
    } else {
      delete map[scope];
    }
    const keys = Object.keys(map);
    if (keys.length === 0) {
      storage.removeItem(COLABONE_DISMISSED_COMPLETED_BANNER_STORAGE_KEY);
    } else {
      if (keys.length > 24) {
        for (const oldKey of keys.slice(0, keys.length - 24)) {
          delete map[oldKey];
        }
      }
      storage.setItem(
        COLABONE_DISMISSED_COMPLETED_BANNER_STORAGE_KEY,
        JSON.stringify(map),
      );
    }
  } catch {
    // Ignore storage quota or private browsing errors.
  }
}

export interface ColabOneCompletionBannerSyncInput {
  loaded: boolean;
  scope: string;
  runtimeId: string;
  runtimeState: string;
  tasks?: readonly TaskStatus[];
  groupedOutputs: readonly ColabOneOutputGroup[];
  workflows: readonly WorkflowTemplate[];
  defaultWorkflowName: string;
  nowSec?: number;
}

export interface ColabOneCompletionBannerTracker {
  sync: (
    input: ColabOneCompletionBannerSyncInput,
  ) => ColabOneCompletedWorkflowRecord | null;
  dismiss: (scope: string, scopedKey: string) => void;
  reset: () => void;
}

interface ObservedRunningComfyTask {
  id: string;
  workflowId: string;
  workflowName: string;
  startedAt: number;
}

export function createColabOneCompletionBannerTracker(): ColabOneCompletionBannerTracker {
  let hydrated = false;
  let lastScope = "";
  let lastRuntimeId = "";
  const seededRuntimeIds = new Set<string>();
  const seenCompletedTaskIds = new Set<string>();
  const observedRunningTasks = new Map<string, ObservedRunningComfyTask>();
  const dismissedInMemory = new Map<string, string>();
  let pendingRecord: ColabOneCompletedWorkflowRecord | null = null;

  function isDismissed(scope: string, key: string): boolean {
    const scopedKey = `${scope}::${key}`;
    if (dismissedInMemory.get(scope) === scopedKey) {
      return true;
    }
    const persisted = readColabOneDismissedCompletedBannerKey(scope);
    if (persisted && persisted === scopedKey) {
      dismissedInMemory.set(scope, persisted);
      return true;
    }
    return false;
  }

  function seedBaseline(
    tasks: readonly TaskStatus[] | undefined,
    workflows: readonly WorkflowTemplate[],
    defaultWorkflowName: string,
    nowSec: number,
  ) {
    seenCompletedTaskIds.clear();
    observedRunningTasks.clear();
    for (const task of tasks || []) {
      if (task.kind !== "comfyui_run" || !task.id) continue;
      if (task.state === "running") {
        observedRunningTasks.set(task.id, {
          id: task.id,
          workflowId: task.model_id || "",
          workflowName: resolveWorkflowLabel(
            task.model_id || "",
            "",
            workflows,
            defaultWorkflowName,
          ),
          startedAt: isValidUnixSeconds(task.created_at)
            ? task.created_at
            : nowSec,
        });
      } else if (task.state === "completed") {
        seenCompletedTaskIds.add(task.id);
      }
    }
  }

  function reset() {
    hydrated = false;
    lastScope = "";
    lastRuntimeId = "";
    seededRuntimeIds.clear();
    seenCompletedTaskIds.clear();
    observedRunningTasks.clear();
    pendingRecord = null;
  }

  function dismiss(scope: string, scopedKey: string) {
    pendingRecord = null;
    if (scope && scopedKey) {
      dismissedInMemory.set(scope, scopedKey);
      writeColabOneDismissedCompletedBannerKey(scope, scopedKey);
    }
  }

  function sync(
    input: ColabOneCompletionBannerSyncInput,
  ): ColabOneCompletedWorkflowRecord | null {
    const {
      loaded,
      scope,
      runtimeId,
      runtimeState,
      tasks,
      groupedOutputs,
      workflows,
      defaultWorkflowName,
    } = input;
    const nowSec = isValidUnixSeconds(input.nowSec)
      ? input.nowSec
      : Date.now() / 1000;

    if (!loaded) {
      return null;
    }

    const normalizedScope = scope || "acct:local";
    const normalizedRuntimeId = String(runtimeId || "").trim();
    const hasRuntimeTasks = Boolean(tasks && tasks.length > 0);

    if (normalizedScope !== lastScope) {
      lastScope = normalizedScope;
      hydrated = false;
      lastRuntimeId = normalizedRuntimeId;
      seededRuntimeIds.clear();
      pendingRecord = null;
    }

    if (!hydrated) {
      hydrated = true;
      lastRuntimeId = normalizedRuntimeId;
      if (normalizedRuntimeId && (runtimeState === "ready" || hasRuntimeTasks)) {
        seededRuntimeIds.add(normalizedRuntimeId);
      }
      seedBaseline(tasks, workflows, defaultWorkflowName, nowSec);
      return null;
    }

    if (normalizedRuntimeId) {
      if (lastRuntimeId && normalizedRuntimeId !== lastRuntimeId) {
        lastRuntimeId = normalizedRuntimeId;
        pendingRecord = null;
        seenCompletedTaskIds.clear();
        observedRunningTasks.clear();
      } else if (!lastRuntimeId) {
        lastRuntimeId = normalizedRuntimeId;
      }
      if (!seededRuntimeIds.has(normalizedRuntimeId)) {
        if (runtimeState === "ready" || hasRuntimeTasks) {
          seededRuntimeIds.add(normalizedRuntimeId);
          pendingRecord = null;
          seedBaseline(tasks, workflows, defaultWorkflowName, nowSec);
        } else {
          pendingRecord = null;
        }
        return null;
      }
    }

    const currentTaskIds = new Set<string>();
    const currentCompletedTaskIds = new Set<string>();

    for (const task of tasks || []) {
      if (task.kind !== "comfyui_run" || !task.id) continue;
      currentTaskIds.add(task.id);
      if (task.state === "running") {
        observedRunningTasks.set(task.id, {
          id: task.id,
          workflowId: task.model_id || "",
          workflowName: resolveWorkflowLabel(
            task.model_id || "",
            "",
            workflows,
            defaultWorkflowName,
          ),
          startedAt: isValidUnixSeconds(task.created_at)
            ? task.created_at
            : nowSec,
        });
        pendingRecord = null;
      } else if (task.state === "failed" || task.state === "cancelled") {
        observedRunningTasks.delete(task.id);
      } else if (task.state === "completed") {
        currentCompletedTaskIds.add(task.id);
        const wasRunning = observedRunningTasks.has(task.id);
        const isNewlyCompleted = !seenCompletedTaskIds.has(task.id);
        if (wasRunning || isNewlyCompleted) {
          const runningMeta = observedRunningTasks.get(task.id);
          observedRunningTasks.delete(task.id);
          seenCompletedTaskIds.add(task.id);
          const matchedGroup = groupedOutputs.find(
            (g) => g.taskId && g.taskId === task.id,
          );
          const completedAt = resolveColabOneTaskCompletedAt(
            task,
            matchedGroup?.createdAt || nowSec,
          );
          const workflowId =
            task.model_id ||
            matchedGroup?.workflowId ||
            runningMeta?.workflowId ||
            "";
          const workflowName = resolveWorkflowLabel(
            workflowId,
            matchedGroup?.workflowName || runningMeta?.workflowName || "",
            workflows,
            defaultWorkflowName,
          );
          const idAnchor = task.id || matchedGroup?.id || "latest";
          const candidate: ColabOneCompletedWorkflowRecord = {
            key: idAnchor,
            taskId: task.id,
            groupId: matchedGroup?.id || "",
            workflowId,
            workflowName,
            completedAt,
            outputCount: matchedGroup ? getGroupOutputCount(matchedGroup) : 0,
          };
          if (!isDismissed(normalizedScope, candidate.key)) {
            pendingRecord = candidate;
          }
        }
      }
    }

    // Handle workflow auto-release / VM drop where outputs arrive after runtime leaves `tasks`.
    if (observedRunningTasks.size > 0) {
      for (const [tid, runningMeta] of Array.from(observedRunningTasks.entries())) {
        if (currentTaskIds.has(tid)) continue;
        const matchedGroup = groupedOutputs.find(
          (g) => g.taskId && g.taskId === tid,
        );
        if (matchedGroup) {
          observedRunningTasks.delete(tid);
          seenCompletedTaskIds.add(tid);
          const completedAt = isValidUnixSeconds(matchedGroup.createdAt)
            ? matchedGroup.createdAt
            : nowSec;
          const workflowId = matchedGroup.workflowId || runningMeta.workflowId;
          const workflowName = resolveWorkflowLabel(
            workflowId,
            matchedGroup.workflowName || runningMeta.workflowName,
            workflows,
            defaultWorkflowName,
          );
          const candidate: ColabOneCompletedWorkflowRecord = {
            key: tid,
            taskId: tid,
            groupId: matchedGroup.id,
            workflowId,
            workflowName,
            completedAt,
            outputCount: getGroupOutputCount(matchedGroup),
          };
          if (!isDismissed(normalizedScope, candidate.key)) {
            pendingRecord = candidate;
          }
        }
      }
    }

    if (pendingRecord) {
      if (isDismissed(normalizedScope, pendingRecord.key)) {
        pendingRecord = null;
      } else if (pendingRecord.groupId) {
        const existingGroup =
          groupedOutputs.find((g) => g.id === pendingRecord!.groupId) ||
          (pendingRecord.taskId
            ? groupedOutputs.find((g) => g.taskId === pendingRecord!.taskId)
            : undefined);
        if (!existingGroup || existingGroup.items.length === 0) {
          pendingRecord = null;
        } else {
          pendingRecord = {
            ...pendingRecord,
            groupId: existingGroup.id,
            workflowName: resolveWorkflowLabel(
              existingGroup.workflowId || pendingRecord.workflowId,
              existingGroup.workflowName || pendingRecord.workflowName,
              workflows,
              defaultWorkflowName,
            ),
            outputCount: getGroupOutputCount(existingGroup),
          };
        }
      } else {
        const matched = findColabOneGroupForCompletedBanner(
          pendingRecord,
          groupedOutputs,
        );
        const taskMatches = Boolean(
          matched && pendingRecord.taskId && matched.taskId === pendingRecord.taskId,
        );
        const workflowHeuristicMatches = Boolean(
          matched &&
            (!pendingRecord.taskId || !matched.taskId) &&
            pendingRecord.workflowId &&
            matched.workflowId === pendingRecord.workflowId &&
            isValidUnixSeconds(matched.createdAt) &&
            matched.createdAt >= pendingRecord.completedAt - 120,
        );
        if (matched && (taskMatches || workflowHeuristicMatches)) {
          pendingRecord = {
            ...pendingRecord,
            groupId: matched.id,
            workflowName: resolveWorkflowLabel(
              matched.workflowId || pendingRecord.workflowId,
              matched.workflowName || pendingRecord.workflowName,
              workflows,
              defaultWorkflowName,
            ),
            outputCount: getGroupOutputCount(matched),
          };
        } else if (
          pendingRecord.taskId &&
          !currentCompletedTaskIds.has(pendingRecord.taskId) &&
          runtimeState === "ready"
        ) {
          pendingRecord = null;
        }
      }
    }

    return pendingRecord ? { ...pendingRecord } : null;
  }

  return { sync, dismiss, reset };
}
