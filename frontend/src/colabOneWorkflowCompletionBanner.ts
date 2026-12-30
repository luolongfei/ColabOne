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
  batchTaskCount?: number;
  batchTaskIds?: string[];
}

function isValidUnixSeconds(val: unknown): val is number {
  return typeof val === "number" && Number.isFinite(val) && val > 0;
}

export function resolveColabOneTaskCompletedAt(
  task: Pick<
    TaskStatus,
    "finished_at" | "started_at" | "created_at" | "elapsed_seconds"
  >,
  fallbackSec?: number,
): number {
  if (isValidUnixSeconds(task.finished_at)) {
    return task.finished_at;
  }
  const startBase = isValidUnixSeconds(task.started_at)
    ? task.started_at
    : isValidUnixSeconds(task.created_at)
      ? task.created_at
      : 0;
  if (
    startBase > 0 &&
    typeof task.elapsed_seconds === "number" &&
    Number.isFinite(task.elapsed_seconds) &&
    task.elapsed_seconds >= 0
  ) {
    return startBase + task.elapsed_seconds;
  }
  if (isValidUnixSeconds(fallbackSec)) {
    return fallbackSec;
  }
  if (startBase > 0) {
    return startBase;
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

function groupMatchesTaskId(
  group: ColabOneOutputGroup,
  taskId: string,
): boolean {
  if (!taskId) return false;
  if (group.taskId && group.taskId === taskId) {
    return true;
  }
  return group.items.some(
    (item) => Boolean(item.task_id) && item.task_id === taskId,
  );
}

export function findColabOneGroupForCompletedBanner(
  banner: Pick<
    ColabOneCompletedWorkflowRecord,
    "groupId" | "taskId" | "workflowId" | "completedAt" | "batchTaskIds"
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
    const byTask = groupedOutputs.find((g) =>
      groupMatchesTaskId(g, banner.taskId),
    );
    if (byTask) return byTask;
  }
  if (banner.batchTaskIds && banner.batchTaskIds.length > 0) {
    for (let i = banner.batchTaskIds.length - 1; i >= 0; i -= 1) {
      const batchTaskId = banner.batchTaskIds[i];
      if (!batchTaskId) continue;
      const byBatchTask = groupedOutputs.find((g) =>
        groupMatchesTaskId(g, batchTaskId),
      );
      if (byBatchTask) return byBatchTask;
    }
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
        matchedGroup &&
        matchedGroup.taskId &&
        !groupMatchesTaskId(matchedGroup, sessionLatest.taskId),
    );
    const exactMatch = Boolean(
      matchedGroup &&
        !hasGroupMismatch &&
        !hasTaskMismatch &&
        ((sessionLatest.groupId && matchedGroup.id === sessionLatest.groupId) ||
          (sessionLatest.taskId &&
            groupMatchesTaskId(matchedGroup, sessionLatest.taskId)) ||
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
  consumeNewlyCompleted: () => ColabOneCompletedWorkflowRecord[];
  dismiss: (scope: string, scopedKey: string) => void;
  reset: () => void;
}

interface ObservedActiveComfyTask {
  id: string;
  workflowId: string;
  workflowName: string;
  startedAt: number;
}

export function createColabOneCompletionBannerTracker(): ColabOneCompletionBannerTracker {
  let hydrated = false;
  let lastScope = "";
  let lastRuntimeId = "";
  let prevHadActiveWorkflow = false;
  const seededRuntimeIds = new Set<string>();
  const seenCompletedTaskIds = new Set<string>();
  const observedActiveTasks = new Map<string, ObservedActiveComfyTask>();
  const batchCompletedTasks = new Map<
    string,
    ColabOneCompletedWorkflowRecord
  >();
  let batchHadBoundOutputs = false;
  const dismissedInMemory = new Map<string, string>();
  let pendingRecord: ColabOneCompletedWorkflowRecord | null = null;
  let lastTickNewlyCompleted: ColabOneCompletedWorkflowRecord[] = [];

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

  function clearBatchState() {
    batchCompletedTasks.clear();
    batchHadBoundOutputs = false;
    pendingRecord = null;
  }

  function buildTaskCompletedRecord(
    task: TaskStatus,
    activeMeta: ObservedActiveComfyTask | undefined,
    groupedOutputs: readonly ColabOneOutputGroup[],
    workflows: readonly WorkflowTemplate[],
    defaultWorkflowName: string,
    nowSec: number,
  ): ColabOneCompletedWorkflowRecord {
    const matchedGroup = groupedOutputs.find((g) =>
      groupMatchesTaskId(g, task.id),
    );
    const completedAt = resolveColabOneTaskCompletedAt(
      task,
      matchedGroup?.createdAt || nowSec,
    );
    const workflowId =
      task.model_id ||
      matchedGroup?.workflowId ||
      activeMeta?.workflowId ||
      "";
    const workflowName = resolveWorkflowLabel(
      workflowId,
      matchedGroup?.workflowName ||
        task.workflow_name ||
        activeMeta?.workflowName ||
        "",
      workflows,
      defaultWorkflowName,
    );
    const idAnchor = task.id || matchedGroup?.id || "latest";
    return {
      key: idAnchor,
      taskId: task.id,
      groupId: matchedGroup?.id || "",
      workflowId,
      workflowName,
      completedAt,
      outputCount: matchedGroup ? getGroupOutputCount(matchedGroup) : 0,
    };
  }

  function seedBaseline(
    tasks: readonly TaskStatus[] | undefined,
    workflows: readonly WorkflowTemplate[],
    defaultWorkflowName: string,
    nowSec: number,
  ) {
    seenCompletedTaskIds.clear();
    observedActiveTasks.clear();
    clearBatchState();
    for (const task of tasks || []) {
      if (task.kind !== "comfyui_run" || !task.id) continue;
      if (task.state === "running" || task.state === "queued") {
        observedActiveTasks.set(task.id, {
          id: task.id,
          workflowId: task.model_id || "",
          workflowName: resolveWorkflowLabel(
            task.model_id || "",
            task.workflow_name || "",
            workflows,
            defaultWorkflowName,
          ),
          startedAt: isValidUnixSeconds(task.started_at)
            ? task.started_at
            : isValidUnixSeconds(task.created_at)
              ? task.created_at
              : nowSec,
        });
      } else if (task.state === "completed") {
        seenCompletedTaskIds.add(task.id);
      }
    }
    prevHadActiveWorkflow = observedActiveTasks.size > 0;
  }

  function reset() {
    hydrated = false;
    lastScope = "";
    lastRuntimeId = "";
    prevHadActiveWorkflow = false;
    seededRuntimeIds.clear();
    seenCompletedTaskIds.clear();
    observedActiveTasks.clear();
    clearBatchState();
    lastTickNewlyCompleted = [];
  }

  function consumeNewlyCompleted(): ColabOneCompletedWorkflowRecord[] {
    if (lastTickNewlyCompleted.length === 0) {
      return [];
    }
    const records = lastTickNewlyCompleted.map((item) => ({ ...item }));
    lastTickNewlyCompleted = [];
    return records;
  }

  function dismiss(scope: string, scopedKey: string) {
    clearBatchState();
    if (scope && scopedKey) {
      dismissedInMemory.set(scope, scopedKey);
      writeColabOneDismissedCompletedBannerKey(scope, scopedKey);
    }
  }

  function sync(
    input: ColabOneCompletionBannerSyncInput,
  ): ColabOneCompletedWorkflowRecord | null {
    lastTickNewlyCompleted = [];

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
      prevHadActiveWorkflow = false;
      seededRuntimeIds.clear();
      clearBatchState();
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
        prevHadActiveWorkflow = false;
        seenCompletedTaskIds.clear();
        observedActiveTasks.clear();
        clearBatchState();
      } else if (!lastRuntimeId) {
        lastRuntimeId = normalizedRuntimeId;
      }
      if (!seededRuntimeIds.has(normalizedRuntimeId)) {
        if (runtimeState === "ready" || hasRuntimeTasks) {
          seededRuntimeIds.add(normalizedRuntimeId);
          seedBaseline(tasks, workflows, defaultWorkflowName, nowSec);
        } else {
          prevHadActiveWorkflow = false;
          clearBatchState();
        }
        return null;
      }
    }

    const hasActiveWorkflow = (tasks || []).some(
      (task) =>
        task.kind === "comfyui_run" &&
        Boolean(task.id) &&
        (task.state === "running" || task.state === "queued"),
    );

    if (!prevHadActiveWorkflow && hasActiveWorkflow) {
      clearBatchState();
    }

    const isFreshIdleCompletion =
      !prevHadActiveWorkflow &&
      !hasActiveWorkflow &&
      observedActiveTasks.size === 0;
    let clearedStaleBatchForFreshCompletion = false;

    const currentTaskIds = new Set<string>();
    const currentCompletedTaskIds = new Set<string>();

    for (const task of tasks || []) {
      if (task.kind !== "comfyui_run" || !task.id) continue;
      currentTaskIds.add(task.id);
      if (task.state === "running" || task.state === "queued") {
        observedActiveTasks.set(task.id, {
          id: task.id,
          workflowId: task.model_id || "",
          workflowName: resolveWorkflowLabel(
            task.model_id || "",
            task.workflow_name || "",
            workflows,
            defaultWorkflowName,
          ),
          startedAt: isValidUnixSeconds(task.started_at)
            ? task.started_at
            : isValidUnixSeconds(task.created_at)
              ? task.created_at
              : nowSec,
        });
        pendingRecord = null;
      } else if (task.state === "failed" || task.state === "cancelled") {
        observedActiveTasks.delete(task.id);
      } else if (task.state === "completed") {
        currentCompletedTaskIds.add(task.id);
        const wasActive = observedActiveTasks.has(task.id);
        const isNewlyCompleted = !seenCompletedTaskIds.has(task.id);
        if (wasActive || isNewlyCompleted) {
          if (isFreshIdleCompletion && !clearedStaleBatchForFreshCompletion) {
            clearBatchState();
            clearedStaleBatchForFreshCompletion = true;
          }
          const activeMeta = observedActiveTasks.get(task.id);
          observedActiveTasks.delete(task.id);
          seenCompletedTaskIds.add(task.id);
          const candidate = buildTaskCompletedRecord(
            task,
            activeMeta,
            groupedOutputs,
            workflows,
            defaultWorkflowName,
            nowSec,
          );
          lastTickNewlyCompleted.push({ ...candidate });
          batchCompletedTasks.set(task.id, candidate);
          if (candidate.groupId) {
            batchHadBoundOutputs = true;
          }
        }
      }
    }

    // Handle workflow auto-release / VM drop where outputs arrive after runtime leaves `tasks`.
    if (observedActiveTasks.size > 0) {
      for (const [tid, activeMeta] of Array.from(observedActiveTasks.entries())) {
        if (currentTaskIds.has(tid)) continue;
        const matchedGroup = groupedOutputs.find((g) =>
          groupMatchesTaskId(g, tid),
        );
        if (matchedGroup) {
          observedActiveTasks.delete(tid);
          seenCompletedTaskIds.add(tid);
          const completedAt = isValidUnixSeconds(matchedGroup.createdAt)
            ? matchedGroup.createdAt
            : nowSec;
          const workflowId = matchedGroup.workflowId || activeMeta.workflowId;
          const workflowName = resolveWorkflowLabel(
            workflowId,
            matchedGroup.workflowName || activeMeta.workflowName,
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
          lastTickNewlyCompleted.push({ ...candidate });
          batchCompletedTasks.set(tid, candidate);
          batchHadBoundOutputs = true;
        }
      }
    }

    prevHadActiveWorkflow = hasActiveWorkflow;

    if (hasActiveWorkflow) {
      pendingRecord = null;
      return null;
    }

    if (batchCompletedTasks.size === 0) {
      pendingRecord = null;
      return null;
    }

    if (batchCompletedTasks.size === 1) {
      const [singleTaskId, singleEntry] = Array.from(
        batchCompletedTasks.entries(),
      )[0];
      let record =
        pendingRecord &&
        !pendingRecord.batchTaskCount &&
        pendingRecord.taskId === singleTaskId
          ? pendingRecord
          : { ...singleEntry };

      if (isDismissed(normalizedScope, record.key)) {
        clearBatchState();
        return null;
      }

      if (record.groupId) {
        const existingGroup =
          groupedOutputs.find((g) => g.id === record.groupId) ||
          (record.taskId
            ? groupedOutputs.find((g) => groupMatchesTaskId(g, record.taskId))
            : undefined);
        if (!existingGroup || existingGroup.items.length === 0) {
          clearBatchState();
          return null;
        }
        record = {
          ...record,
          groupId: existingGroup.id,
          workflowName: resolveWorkflowLabel(
            existingGroup.workflowId || record.workflowId,
            existingGroup.workflowName || record.workflowName,
            workflows,
            defaultWorkflowName,
          ),
          outputCount: getGroupOutputCount(existingGroup),
        };
        batchHadBoundOutputs = true;
      } else {
        const matched = findColabOneGroupForCompletedBanner(
          record,
          groupedOutputs,
        );
        const taskMatches = Boolean(
          matched && record.taskId && groupMatchesTaskId(matched, record.taskId),
        );
        const workflowHeuristicMatches = Boolean(
          matched &&
            (!record.taskId || !matched.taskId) &&
            record.workflowId &&
            matched.workflowId === record.workflowId &&
            isValidUnixSeconds(matched.createdAt) &&
            matched.createdAt >= record.completedAt - 120,
        );
        if (matched && (taskMatches || workflowHeuristicMatches)) {
          record = {
            ...record,
            groupId: matched.id,
            workflowName: resolveWorkflowLabel(
              matched.workflowId || record.workflowId,
              matched.workflowName || record.workflowName,
              workflows,
              defaultWorkflowName,
            ),
            outputCount: getGroupOutputCount(matched),
          };
          batchHadBoundOutputs = true;
        } else if (
          record.taskId &&
          !currentCompletedTaskIds.has(record.taskId) &&
          runtimeState === "ready"
        ) {
          clearBatchState();
          return null;
        }
      }

      batchCompletedTasks.set(singleTaskId, record);
      pendingRecord = record;
      return { ...record };
    }

    const batchEntries = Array.from(batchCompletedTasks.entries());
    const batchTaskIds = batchEntries.map(([tid]) => tid);
    const batchKey = `batch:${[...batchTaskIds].sort().join(",")}`;

    if (isDismissed(normalizedScope, batchKey)) {
      clearBatchState();
      return null;
    }

    const batchIdSet = new Set<string>(batchTaskIds);
    const groupByTaskId = new Map<string, ColabOneOutputGroup>();
    for (const group of groupedOutputs) {
      if (group.items.length === 0) continue;
      if (
        group.taskId &&
        batchIdSet.has(group.taskId) &&
        !groupByTaskId.has(group.taskId)
      ) {
        groupByTaskId.set(group.taskId, group);
      }
      for (const item of group.items) {
        if (
          item.task_id &&
          batchIdSet.has(item.task_id) &&
          !groupByTaskId.has(item.task_id)
        ) {
          groupByTaskId.set(item.task_id, group);
        }
      }
    }

    let totalOutputCount = 0;
    const countedGroupIds = new Set<string>();
    let matchedGroupCount = 0;
    let anchorEntry: ColabOneCompletedWorkflowRecord = batchEntries[0][1];
    let latestMatchedGroup: ColabOneOutputGroup | null = null;
    let latestMatchedAt = -1;

    for (const [tid, entry] of batchEntries) {
      const matchedGroup = groupByTaskId.get(tid);
      let updatedEntry = entry;
      if (matchedGroup) {
        matchedGroupCount += 1;
        const groupOutputCount = getGroupOutputCount(matchedGroup);
        if (!countedGroupIds.has(matchedGroup.id)) {
          countedGroupIds.add(matchedGroup.id);
          totalOutputCount += groupOutputCount;
        }
        updatedEntry = {
          ...entry,
          groupId: matchedGroup.id,
          workflowId: matchedGroup.workflowId || entry.workflowId,
          workflowName: resolveWorkflowLabel(
            matchedGroup.workflowId || entry.workflowId,
            matchedGroup.workflowName || entry.workflowName,
            workflows,
            defaultWorkflowName,
          ),
          outputCount: groupOutputCount,
        };
        batchCompletedTasks.set(tid, updatedEntry);
        const candidateAt = isValidUnixSeconds(updatedEntry.completedAt)
          ? updatedEntry.completedAt
          : matchedGroup.createdAt;
        if (candidateAt >= latestMatchedAt) {
          latestMatchedAt = candidateAt;
          latestMatchedGroup = matchedGroup;
        }
      }
      if (updatedEntry.completedAt >= anchorEntry.completedAt) {
        anchorEntry = updatedEntry;
      }
    }

    if (matchedGroupCount > 0) {
      batchHadBoundOutputs = true;
    } else if (batchHadBoundOutputs) {
      clearBatchState();
      return null;
    } else if (
      runtimeState === "ready" &&
      !batchTaskIds.some((tid) => currentCompletedTaskIds.has(tid))
    ) {
      clearBatchState();
      return null;
    }

    const anchorGroup =
      groupByTaskId.get(anchorEntry.taskId) || latestMatchedGroup;
    const consolidated: ColabOneCompletedWorkflowRecord = {
      key: batchKey,
      taskId: anchorEntry.taskId,
      groupId: anchorGroup?.id || "",
      workflowId: anchorEntry.workflowId,
      workflowName: resolveWorkflowLabel(
        anchorEntry.workflowId,
        anchorEntry.workflowName,
        workflows,
        defaultWorkflowName,
      ),
      completedAt: anchorEntry.completedAt,
      outputCount: totalOutputCount,
      batchTaskCount: batchTaskIds.length,
      batchTaskIds: [...batchTaskIds],
    };
    pendingRecord = consolidated;
    return { ...consolidated, batchTaskIds: [...batchTaskIds] };
  }

  return { sync, consumeNewlyCompleted, dismiss, reset };
}
