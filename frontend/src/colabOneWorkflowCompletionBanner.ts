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
      key: `${idAnchor}:${Math.floor(completedAt)}`,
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
        key: `${idAnchor}:${Math.floor(completedAt)}`,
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
