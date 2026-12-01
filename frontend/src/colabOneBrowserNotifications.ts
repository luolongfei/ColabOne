import { computed, ref } from "vue";
import type { TaskStatus, WorkflowOutput, WorkflowTemplate } from "./types";

export type ColabOneBrowserNotificationPermission =
  | "granted"
  | "denied"
  | "default"
  | "unsupported"
  | "insecure";

export interface ColabOneBrowserNotificationPrefs {
  enabled: boolean;
  onlyWhenUnfocused: boolean;
  userDisabled: boolean;
}

export interface ColabOneBrowserNotifySendOptions {
  title: string;
  body?: string;
  tag?: string;
  icon?: string;
  force?: boolean;
  onClick?: () => void;
}

const COLABONE_BROWSER_NOTIFY_DEDUPE_MS = 60_000;
const COLABONE_BROWSER_NOTIFY_MAX_DEDUPE = 256;

export function createColabOneDefaultBrowserNotificationPrefs(): ColabOneBrowserNotificationPrefs {
  return {
    enabled: true,
    onlyWhenUnfocused: false,
    userDisabled: false,
  };
}

export function getColabOneBrowserNotificationPermission(): ColabOneBrowserNotificationPermission {
  if (typeof window === "undefined") {
    return "unsupported";
  }
  if (window.isSecureContext === false) {
    return "insecure";
  }
  if (typeof window.Notification === "undefined") {
    return "unsupported";
  }
  const perm = window.Notification.permission;
  if (perm === "granted" || perm === "denied" || perm === "default") {
    return perm;
  }
  return "unsupported";
}

export function isColabOneBrowserPageUnfocused(): boolean {
  if (typeof document === "undefined") {
    return false;
  }
  if (document.hidden) {
    return true;
  }
  if (typeof document.hasFocus === "function") {
    try {
      return !document.hasFocus();
    } catch {
      return false;
    }
  }
  return false;
}

export function loadColabOneBrowserNotificationPrefs(
  storageKey: string,
): ColabOneBrowserNotificationPrefs {
  const defaults = createColabOneDefaultBrowserNotificationPrefs();
  if (!storageKey || typeof localStorage === "undefined") {
    return defaults;
  }
  try {
    const raw = localStorage.getItem(storageKey);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw) as Partial<ColabOneBrowserNotificationPrefs>;
    return {
      enabled:
        typeof parsed.enabled === "boolean" ? parsed.enabled : defaults.enabled,
      onlyWhenUnfocused:
        typeof parsed.onlyWhenUnfocused === "boolean"
          ? parsed.onlyWhenUnfocused
          : defaults.onlyWhenUnfocused,
      userDisabled:
        typeof parsed.userDisabled === "boolean"
          ? parsed.userDisabled
          : defaults.userDisabled,
    };
  } catch {
    return defaults;
  }
}

export function saveColabOneBrowserNotificationPrefs(
  storageKey: string,
  prefs: ColabOneBrowserNotificationPrefs,
): void {
  if (!storageKey || typeof localStorage === "undefined") {
    return;
  }
  try {
    localStorage.setItem(storageKey, JSON.stringify(prefs));
  } catch {
    // Ignore storage quota or restricted-mode errors.
  }
}

export async function requestColabOneBrowserNotificationPermission(): Promise<ColabOneBrowserNotificationPermission> {
  const current = getColabOneBrowserNotificationPermission();
  if (current !== "default") {
    return current;
  }
  try {
    const notifCtor = window.Notification;
    if (typeof notifCtor.requestPermission !== "function") {
      return getColabOneBrowserNotificationPermission();
    }
    const result = await new Promise<NotificationPermission>((resolve) => {
      let settled = false;
      const done = (val: NotificationPermission) => {
        if (settled) return;
        settled = true;
        resolve(val);
      };
      const maybePromise = notifCtor.requestPermission(done);
      if (maybePromise && typeof maybePromise.then === "function") {
        maybePromise.then(done, () => done(notifCtor.permission));
      }
    });
    if (result === "granted" || result === "denied" || result === "default") {
      return result;
    }
  } catch {
    // Fall through to current status.
  }
  return getColabOneBrowserNotificationPermission();
}

export function createColabOneBrowserNotificationManager(
  initialStorageKey: string,
) {
  let storageKey = initialStorageKey;
  const permission = ref<ColabOneBrowserNotificationPermission>(
    getColabOneBrowserNotificationPermission(),
  );
  const prefs = ref<ColabOneBrowserNotificationPrefs>(
    loadColabOneBrowserNotificationPrefs(storageKey),
  );
  const recentTags = new Map<string, number>();

  const isSupported = computed(
    () =>
      permission.value !== "unsupported" && permission.value !== "insecure",
  );
  const isActive = computed(
    () => permission.value === "granted" && prefs.value.enabled,
  );

  function setStorageKey(nextKey: string) {
    const clean = (nextKey || "").trim();
    if (!clean || clean === storageKey) return;
    storageKey = clean;
    prefs.value = loadColabOneBrowserNotificationPrefs(storageKey);
  }

  function refreshPermission(): ColabOneBrowserNotificationPermission {
    const next = getColabOneBrowserNotificationPermission();
    permission.value = next;
    return next;
  }

  function persist(next: ColabOneBrowserNotificationPrefs) {
    prefs.value = next;
    saveColabOneBrowserNotificationPrefs(storageKey, next);
  }

  async function setEnabled(
    enabled: boolean,
  ): Promise<ColabOneBrowserNotificationPermission> {
    const curPerm = refreshPermission();
    if (!enabled) {
      persist({
        ...prefs.value,
        enabled: false,
        userDisabled: true,
      });
      return curPerm;
    }
    let nextPerm = curPerm;
    if (curPerm === "default") {
      nextPerm = await requestColabOneBrowserNotificationPermission();
      permission.value = nextPerm;
    }
    persist({
      ...prefs.value,
      enabled: nextPerm === "granted" || nextPerm === "default",
      userDisabled: false,
    });
    return nextPerm;
  }

  function setOnlyWhenUnfocused(onlyWhenUnfocused: boolean) {
    persist({
      ...prefs.value,
      onlyWhenUnfocused: Boolean(onlyWhenUnfocused),
    });
  }

  async function promptOnGpuStartIfNeeded(): Promise<ColabOneBrowserNotificationPermission> {
    const curPerm = refreshPermission();
    if (curPerm !== "default") return curPerm;
    if (!prefs.value.enabled || prefs.value.userDisabled) return curPerm;
    const nextPerm = await requestColabOneBrowserNotificationPermission();
    permission.value = nextPerm;
    return nextPerm;
  }

  function send(options: ColabOneBrowserNotifySendOptions): boolean {
    const curPerm = refreshPermission();
    if (curPerm !== "granted") {
      return false;
    }
    if (!options.force) {
      if (!prefs.value.enabled) {
        return false;
      }
      if (prefs.value.onlyWhenUnfocused && !isColabOneBrowserPageUnfocused()) {
        return false;
      }
    }
    const cleanTitle = (options.title || "").trim();
    if (!cleanTitle) {
      return false;
    }
    const now = Date.now();
    const tag = (options.tag || "").trim();
    if (!options.force && tag) {
      for (const [k, ts] of recentTags) {
        if (now - ts >= COLABONE_BROWSER_NOTIFY_DEDUPE_MS) {
          recentTags.delete(k);
        }
      }
      const prevTs = recentTags.get(tag);
      if (typeof prevTs === "number" && now - prevTs < COLABONE_BROWSER_NOTIFY_DEDUPE_MS) {
        return false;
      }
      recentTags.set(tag, now);
      if (recentTags.size > COLABONE_BROWSER_NOTIFY_MAX_DEDUPE) {
        const oldestKey = recentTags.keys().next().value;
        if (oldestKey) recentTags.delete(oldestKey);
      }
    }
    try {
      const notif = new window.Notification(cleanTitle, {
        body: options.body || undefined,
        tag: tag || undefined,
        icon: options.icon || undefined,
      });
      notif.onclick = () => {
        try {
          window.focus?.();
        } catch {
          // Ignore focus failures in restricted browsers.
        }
        try {
          options.onClick?.();
        } finally {
          try {
            notif.close?.();
          } catch {
            // Ignore close failures.
          }
        }
      };
      return true;
    } catch {
      return false;
    }
  }

  return {
    permission,
    prefs,
    isSupported,
    isActive,
    setStorageKey,
    refreshPermission,
    requestPermission: () => setEnabled(true),
    setEnabled,
    setOnlyWhenUnfocused,
    promptOnGpuStartIfNeeded,
    send,
  };
}

export type ColabOneBrowserNotifyEvent =
  | {
      kind: "gpu_ready";
      key: string;
      gpuName: string;
      runtimeId: string;
    }
  | {
      kind: "gpu_failed";
      key: string;
      gpuName: string;
      reason: string;
    }
  | {
      kind: "gpu_disconnected";
      key: string;
      gpuName: string;
      runtimeId: string;
    }
  | {
      kind: "gpu_released";
      key: string;
      gpuName: string;
      runtimeId: string;
    }
  | {
      kind: "task_completed";
      key: string;
      taskId: string;
      workflowName: string;
      outputCount: number;
    }
  | {
      kind: "task_failed";
      key: string;
      taskId: string;
      workflowName: string;
      reason: string;
    };

export interface ColabOneBrowserTrackerInput {
  loaded: boolean;
  scope: string;
  runtimeId: string;
  runtimeState: string;
  gpuName: string;
  isStarting: boolean;
  isCancelling: boolean;
  errorMessage: string;
  tasks: readonly TaskStatus[];
  workflows: readonly WorkflowTemplate[];
  outputs: readonly WorkflowOutput[];
  defaultWorkflowName: string;
}

function isTrackableWorkflowTask(task: TaskStatus): boolean {
  const kind = String(task.kind || "").trim().toLowerCase();
  return (
    kind === "comfyui_run" ||
    kind === "fashion_tryon" ||
    kind === "fashion_hand_refine" ||
    kind === "anime_drama" ||
    Boolean(task.local_api) ||
    Boolean(task.workflow_name)
  );
}

function resolveTrackerWorkflowName(
  task: TaskStatus,
  workflows: readonly WorkflowTemplate[],
  fallback: string,
): string {
  const explicit = String(task.workflow_name || "").trim();
  if (explicit) return explicit;
  const wfId = String(task.model_id || "").trim();
  if (wfId) {
    const match = workflows.find((w) => w.id === wfId);
    if (match?.name) return match.name.trim();
  }
  return fallback;
}

export function createColabOneBrowserNotifyTracker() {
  let initializedScope = "";
  let prevRuntimeState = "";
  let prevRuntimeId = "";
  let prevGpuName = "";
  let wasStarting = false;
  let wasCancelling = false;
  let manualStopUntilMs = 0;
  let manualCancelUntilMs = 0;
  const seenTaskStates = new Map<string, string>();
  const emittedKeys = new Set<string>();

  function reset() {
    initializedScope = "";
    prevRuntimeState = "";
    prevRuntimeId = "";
    prevGpuName = "";
    wasStarting = false;
    wasCancelling = false;
    manualStopUntilMs = 0;
    manualCancelUntilMs = 0;
    seenTaskStates.clear();
  }

  function markManualGpuStop() {
    manualStopUntilMs = Date.now() + 20_000;
  }

  function markManualGpuCancel() {
    manualCancelUntilMs = Date.now() + 20_000;
  }

  function emitOnce(
    events: ColabOneBrowserNotifyEvent[],
    ev: ColabOneBrowserNotifyEvent,
  ) {
    if (emittedKeys.has(ev.key)) return;
    emittedKeys.add(ev.key);
    if (emittedKeys.size > 512) {
      const oldest = emittedKeys.values().next().value;
      if (oldest) emittedKeys.delete(oldest);
    }
    events.push(ev);
  }

  function sync(input: ColabOneBrowserTrackerInput): ColabOneBrowserNotifyEvent[] {
    const events: ColabOneBrowserNotifyEvent[] = [];
    if (!input.loaded) {
      return events;
    }

    const scope = (input.scope || "default").trim();
    const nextState = String(input.runtimeState || "").trim();
    const nextRuntimeId = String(input.runtimeId || "").trim();
    const nextGpuName = String(input.gpuName || "").trim();
    const nextStarting = Boolean(input.isStarting);
    const nextCancelling = Boolean(input.isCancelling);
    const tasks = Array.isArray(input.tasks) ? input.tasks : [];

    // Seed initial state silently on first load or scope switch so historical tasks/states never spam notifications.
    if (initializedScope !== scope) {
      initializedScope = scope;
      prevRuntimeState = nextState;
      prevRuntimeId = nextRuntimeId;
      prevGpuName = nextGpuName;
      wasStarting = nextStarting;
      wasCancelling = nextCancelling;
      seenTaskStates.clear();
      for (const task of tasks) {
        const tid = String(task.id || "").trim();
        if (tid && isTrackableWorkflowTask(task)) {
          seenTaskStates.set(tid, String(task.state || "").trim());
        }
      }
      return events;
    }

    // 1. GPU allocation & lifecycle transitions.
    if (wasStarting && nextState === "ready") {
      emitOnce(events, {
        kind: "gpu_ready",
        key: `${scope}:gpu_ready:${nextRuntimeId || nextGpuName || "ready"}`,
        gpuName: nextGpuName || prevGpuName || "GPU",
        runtimeId: nextRuntimeId,
      });
    } else if (
      wasStarting &&
      !nextStarting &&
      nextState !== "ready" &&
      !wasCancelling &&
      !nextCancelling &&
      Date.now() > manualCancelUntilMs
    ) {
      const reason = String(input.errorMessage || "").trim();
      emitOnce(events, {
        kind: "gpu_failed",
        key: `${scope}:gpu_failed:${nextGpuName || prevGpuName}:${reason || Date.now()}`,
        gpuName: nextGpuName || prevGpuName || "GPU",
        reason,
      });
    } else if (prevRuntimeState === "ready" && nextState === "disconnected") {
      emitOnce(events, {
        kind: "gpu_disconnected",
        key: `${scope}:gpu_disconnected:${prevRuntimeId || nextRuntimeId || "rt"}`,
        gpuName: nextGpuName || prevGpuName || "GPU",
        runtimeId: prevRuntimeId || nextRuntimeId,
      });
    } else if (
      (prevRuntimeState === "ready" || prevRuntimeState === "releasing") &&
      nextState === "stopped" &&
      Date.now() > manualStopUntilMs
    ) {
      emitOnce(events, {
        kind: "gpu_released",
        key: `${scope}:gpu_released:${prevRuntimeId || "rt"}`,
        gpuName: prevGpuName || nextGpuName || "GPU",
        runtimeId: prevRuntimeId,
      });
    }

    // 2. Workflow task completion / failure transitions.
    for (const task of tasks) {
      const tid = String(task.id || "").trim();
      if (!tid || !isTrackableWorkflowTask(task)) continue;
      const tState = String(task.state || "").trim();
      const prevTaskState = seenTaskStates.get(tid);
      seenTaskStates.set(tid, tState);

      if (prevTaskState === tState) continue;
      if (tState === "completed") {
        const outputCount = (input.outputs || []).filter(
          (o) => String(o.task_id || "").trim() === tid && !o.is_inspect,
        ).length;
        emitOnce(events, {
          kind: "task_completed",
          key: `${scope}:task_completed:${tid}`,
          taskId: tid,
          workflowName: resolveTrackerWorkflowName(
            task,
            input.workflows,
            input.defaultWorkflowName,
          ),
          outputCount: Math.max(1, outputCount),
        });
      } else if (tState === "failed") {
        emitOnce(events, {
          kind: "task_failed",
          key: `${scope}:task_failed:${tid}`,
          taskId: tid,
          workflowName: resolveTrackerWorkflowName(
            task,
            input.workflows,
            input.defaultWorkflowName,
          ),
          reason: String(task.error || task.message || "").trim(),
        });
      }
    }

    prevRuntimeState = nextState;
    prevRuntimeId = nextRuntimeId;
    if (nextGpuName) {
      prevGpuName = nextGpuName;
    }
    wasStarting = nextStarting;
    wasCancelling = nextCancelling;
    return events;
  }

  return {
    sync,
    reset,
    markManualGpuStop,
    markManualGpuCancel,
  };
}
