import { describe, expect, it } from "vitest";
import {
  COLABONE_WORKFLOW_QUEUE_CAPABILITY,
  COLABONE_WORKFLOW_QUEUE_MAX_PENDING,
  getColabOneQueuedWorkflowTasks,
  getColabOneRunningWorkflowTask,
  hasColabOneRemoteWorkflowQueue,
  isColabOneExclusiveNonWorkflowTask,
  isColabOneNonWorkflowRunningTask,
  isColabOneWorkflowTask,
  resolveColabOneQueueAheadCount,
  resolveColabOneTaskWorkflowName,
  resolveColabOneWorkflowQueueView,
} from "./colabOneWorkflowQueue";
import {
  COLABONE_WORKFLOW_QUEUE_DEFAULT_LIMIT,
  createColabOneSnapshot,
  type ColabOneSnapshot,
  type TaskStatus,
  type WorkflowTemplate,
} from "./types";

const sampleWorkflows: WorkflowTemplate[] = [
  {
    id: "builtin-fashion-tryon",
    name: "AI 模特换装棚拍",
    description: "",
    source: "builtin",
    min_vram_mib: 16384,
    node_count: 10,
    fields: [],
  },
  {
    id: "builtin-digital-human",
    name: "口播数字人",
    description: "",
    source: "builtin",
    min_vram_mib: 16384,
    node_count: 12,
    fields: [],
  },
];

function makeTask(overrides: Partial<TaskStatus>): TaskStatus {
  return {
    id: "task-1",
    kind: "comfyui_run",
    model_id: "builtin-fashion-tryon",
    state: "running",
    progress: 0.2,
    message: "",
    error: "",
    created_at: 1730000100,
    ...overrides,
  };
}

function makeReadyHostState(
  overrides?: Partial<ColabOneSnapshot>,
): ColabOneSnapshot {
  const base = createColabOneSnapshot();
  return {
    ...base,
    ...overrides,
    runtime: {
      state: "ready",
      id: "rt-1",
      capabilities: ["comfyui", COLABONE_WORKFLOW_QUEUE_CAPABILITY],
      comfyui: {
        installed: true,
        running: true,
        state: "ready",
        queue_running: 0,
        queue_pending: 0,
        workflow_queue_limit: 10,
        workflow_queue_pending: 0,
        error: "",
      },
      tasks: [],
      ...(overrides?.runtime || {}),
    },
  };
}

describe("colabOneWorkflowQueue", () => {
  it("keeps local API tasks out of the remote queue and exclusive GPU blockers", () => {
    const localRun = makeTask({ id: "local-run", local_api: true });
    const localQueued = makeTask({
      id: "local-queued",
      local_api: true,
      state: "queued",
      queue_position: 1,
    });
    const localOther = makeTask({
      id: "local-other",
      local_api: true,
      kind: "comfyui_start",
    });
    const remoteRun = makeTask({ id: "remote-run" });
    const remoteQueued = makeTask({
      id: "remote-queued",
      state: "queued",
      queue_position: 2,
    });
    const tasks = [localRun, localQueued, localOther, remoteRun, remoteQueued];
    expect(isColabOneWorkflowTask(localRun)).toBe(false);
    expect(isColabOneExclusiveNonWorkflowTask(localOther)).toBe(false);
    expect(getColabOneRunningWorkflowTask(tasks)?.id).toBe("remote-run");
    expect(
      getColabOneQueuedWorkflowTasks(tasks).map((task) => task.id),
    ).toEqual(["remote-queued"]);
    const state = makeReadyHostState();
    state.runtime.tasks = [localRun, localQueued, localOther];
    const idle = resolveColabOneWorkflowQueueView({
      state,
      isShareMode: false,
    });
    expect(idle.canSubmit).toBe(true);
    expect(idle.willEnqueueOnSubmit).toBe(false);
    expect(idle.runningTask).toBeUndefined();
    expect(idle.globalPendingCount).toBe(0);
    expect(idle.hasNonWorkflowRunningTask).toBe(false);
    state.runtime.capabilities = ["comfyui"];
    expect(
      resolveColabOneWorkflowQueueView({ state, isShareMode: false }).canSubmit,
    ).toBe(true);
    state.runtime.tasks.push(remoteRun);
    expect(
      resolveColabOneWorkflowQueueView({ state, isShareMode: false })
        .blockReason,
    ).toBe("busy_legacy");
  });

  it("mirrors default workflow queue limit constant", () => {
    expect(COLABONE_WORKFLOW_QUEUE_DEFAULT_LIMIT).toBe(10);
    expect(COLABONE_WORKFLOW_QUEUE_MAX_PENDING).toBe(10);
  });

  it("classifies workflow and exclusive non-workflow tasks accurately", () => {
    const runningWf = makeTask({ kind: "comfyui_run", state: "running" });
    const queuedWf = makeTask({ kind: "comfyui_run", state: "queued" });
    const runningDownload = makeTask({ kind: "download", state: "running" });
    const completedDownload = makeTask({
      kind: "download",
      state: "completed",
    });
    const runningPreview = makeTask({
      kind: "comfyui_tts_preview",
      state: "running",
    });

    expect(isColabOneWorkflowTask(runningWf)).toBe(true);
    expect(isColabOneWorkflowTask(queuedWf)).toBe(true);
    expect(isColabOneWorkflowTask(runningDownload)).toBe(false);
    expect(isColabOneWorkflowTask(null)).toBe(false);
    expect(isColabOneWorkflowTask(undefined)).toBe(false);

    expect(isColabOneExclusiveNonWorkflowTask(runningWf)).toBe(false);
    expect(isColabOneExclusiveNonWorkflowTask(queuedWf)).toBe(false);
    expect(isColabOneExclusiveNonWorkflowTask(runningDownload)).toBe(true);
    expect(isColabOneExclusiveNonWorkflowTask(runningPreview)).toBe(true);
    expect(isColabOneExclusiveNonWorkflowTask(completedDownload)).toBe(false);
    expect(isColabOneExclusiveNonWorkflowTask(null)).toBe(false);
    expect(isColabOneNonWorkflowRunningTask(runningDownload)).toBe(true);
  });

  it("extracts running workflow task and sorts queued workflow tasks deterministically", () => {
    const tasks: TaskStatus[] = [
      makeTask({
        id: "t-no-pos-b",
        state: "queued",
        created_at: 1730000150,
      }),
      makeTask({
        id: "t-pos-2",
        state: "queued",
        queue_position: 2,
        created_at: 1730000120,
      }),
      makeTask({
        id: "t-run",
        state: "running",
        created_at: 1730000100,
      }),
      makeTask({
        id: "t-pos-1",
        state: "queued",
        queue_position: 1,
        created_at: 1730000140,
      }),
      makeTask({
        id: "t-no-pos-a",
        state: "queued",
        created_at: 1730000150,
      }),
      makeTask({
        id: "t-no-pos-early",
        state: "queued",
        queue_position: 0,
        created_at: 1730000110,
      }),
      makeTask({
        id: "t-other-kind",
        kind: "download",
        state: "queued",
        queue_position: 1,
      }),
      makeTask({
        id: "t-done",
        state: "completed",
      }),
    ];

    expect(getColabOneRunningWorkflowTask(tasks)?.id).toBe("t-run");
    expect(getColabOneRunningWorkflowTask([])).toBeUndefined();
    expect(getColabOneRunningWorkflowTask(undefined)).toBeUndefined();

    const queued = getColabOneQueuedWorkflowTasks(tasks);
    expect(queued.map((item) => item.id)).toEqual([
      "t-pos-1",
      "t-pos-2",
      "t-no-pos-early",
      "t-no-pos-a",
      "t-no-pos-b",
    ]);
    // Input array is not mutated.
    expect(tasks[0].id).toBe("t-no-pos-b");
  });

  it("detects remote workflow queue capability", () => {
    expect(
      hasColabOneRemoteWorkflowQueue(["comfyui", "comfyui_workflow_queue"]),
    ).toBe(true);
    expect(hasColabOneRemoteWorkflowQueue(["comfyui"])).toBe(false);
    expect(hasColabOneRemoteWorkflowQueue([])).toBe(false);
    expect(hasColabOneRemoteWorkflowQueue(null)).toBe(false);
    expect(hasColabOneRemoteWorkflowQueue(undefined)).toBe(false);
  });

  it("resolves workflow display name from task name, workflow catalog, or fallback", () => {
    expect(
      resolveColabOneTaskWorkflowName(
        {
          model_id: "builtin-fashion-tryon",
          workflow_name: "AI 模特换装棚拍（仅非商用）",
        },
        sampleWorkflows,
        "ComfyUI 工作流",
      ),
    ).toBe("AI 模特换装棚拍");

    expect(
      resolveColabOneTaskWorkflowName(
        {
          model_id: "builtin-digital-human",
          workflow_name: "   ",
        },
        sampleWorkflows,
        "ComfyUI 工作流",
      ),
    ).toBe("口播数字人");

    expect(
      resolveColabOneTaskWorkflowName(
        {
          model_id: "unknown-workflow",
        },
        sampleWorkflows,
        "ComfyUI 工作流",
      ),
    ).toBe("ComfyUI 工作流");
  });

  it("computes queue ahead count from queue_ahead, queue_position, or owned index fallback", () => {
    expect(
      resolveColabOneQueueAheadCount(
        makeTask({ state: "queued", queue_ahead: 4, queue_position: 2 }),
        0,
        true,
      ),
    ).toBe(4);
    expect(
      resolveColabOneQueueAheadCount(
        makeTask({ state: "queued", queue_ahead: 0, queue_position: 2 }),
        1,
        true,
      ),
    ).toBe(0);
    expect(
      resolveColabOneQueueAheadCount(
        makeTask({ state: "queued", queue_position: 3 }),
        0,
        false,
      ),
    ).toBe(3);
    expect(
      resolveColabOneQueueAheadCount(makeTask({ state: "queued" }), 0, true),
    ).toBe(1);
    expect(
      resolveColabOneQueueAheadCount(makeTask({ state: "queued" }), 2, true),
    ).toBe(3);
    expect(
      resolveColabOneQueueAheadCount(makeTask({ state: "queued" }), 2, false),
    ).toBe(2);
  });

  it("resolves host workflow queue view for idle, enqueuing, full, and blocked states", () => {
    // 1. Idle ready host
    const idleView = resolveColabOneWorkflowQueueView({
      state: makeReadyHostState(),
      isShareMode: false,
    });
    expect(idleView.supported).toBe(true);
    expect(idleView.limit).toBe(10);
    expect(idleView.globalPendingCount).toBe(0);
    expect(idleView.willEnqueueOnSubmit).toBe(false);
    expect(idleView.canSubmit).toBe(true);
    expect(idleView.blockReason).toBe("");

    // 2. Host with running task + queued tasks allows enqueuing
    const activeState = makeReadyHostState({
      runtime: {
        state: "ready",
        capabilities: ["comfyui", "comfyui_workflow_queue"],
        comfyui: {
          installed: true,
          running: true,
          state: "ready",
          queue_running: 1,
          queue_pending: 0,
          workflow_queue_limit: 4,
          workflow_queue_pending: 3,
          error: "",
        },
        tasks: [
          makeTask({ id: "t-run", state: "running" }),
          makeTask({ id: "t-q2", state: "queued", queue_position: 2 }),
          makeTask({ id: "t-q1", state: "queued", queue_position: 1 }),
        ],
      },
    });
    const activeView = resolveColabOneWorkflowQueueView({
      state: activeState,
      isShareMode: false,
    });
    expect(activeView.supported).toBe(true);
    expect(activeView.limit).toBe(4);
    expect(activeView.runningTask?.id).toBe("t-run");
    expect(activeView.queuedTasks.map((t) => t.id)).toEqual(["t-q1", "t-q2"]);
    expect(activeView.globalPendingCount).toBe(3);
    expect(activeView.isFull).toBe(false);
    expect(activeView.willEnqueueOnSubmit).toBe(true);
    expect(activeView.canSubmit).toBe(true);
    expect(activeView.blockReason).toBe("");

    // 3. Queue full blocks further submissions
    const fullState = makeReadyHostState({
      runtime: {
        state: "ready",
        capabilities: ["comfyui", "comfyui_workflow_queue"],
        comfyui: {
          installed: true,
          running: true,
          state: "ready",
          queue_running: 1,
          queue_pending: 0,
          workflow_queue_limit: 3,
          workflow_queue_pending: 3,
          error: "",
        },
        tasks: [makeTask({ id: "t-run", state: "running" })],
      },
    });
    const fullView = resolveColabOneWorkflowQueueView({
      state: fullState,
      isShareMode: false,
    });
    expect(fullView.isFull).toBe(true);
    expect(fullView.canSubmit).toBe(false);
    expect(fullView.blockReason).toBe("queue_full");

    // 4. Exclusive non-workflow running task blocks submission
    const exclusiveState = makeReadyHostState({
      runtime: {
        state: "ready",
        capabilities: ["comfyui", "comfyui_workflow_queue"],
        tasks: [makeTask({ id: "dl-1", kind: "download", state: "running" })],
      },
    });
    const exclusiveView = resolveColabOneWorkflowQueueView({
      state: exclusiveState,
      isShareMode: false,
    });
    expect(exclusiveView.hasNonWorkflowRunningTask).toBe(true);
    expect(exclusiveView.canSubmit).toBe(false);
    expect(exclusiveView.blockReason).toBe("busy_exclusive");

    // 5. Starting ComfyUI reports "starting" even when comfyui_start task is running
    const startingState = makeReadyHostState({
      runtime: {
        state: "ready",
        capabilities: ["comfyui", "comfyui_workflow_queue"],
        comfyui: {
          installed: true,
          running: false,
          state: "starting",
          queue_running: 0,
          queue_pending: 0,
          error: "",
        },
        tasks: [
          makeTask({ id: "st-1", kind: "comfyui_start", state: "running" }),
        ],
      },
    });
    const startingView = resolveColabOneWorkflowQueueView({
      state: startingState,
      isShareMode: false,
      comfyStarting: true,
    });
    expect(startingView.canSubmit).toBe(false);
    expect(startingView.blockReason).toBe("starting");

    // 6. Uploading, submitting, localBusy, operation, and stopped states
    expect(
      resolveColabOneWorkflowQueueView({
        state: makeReadyHostState(),
        isShareMode: false,
        hasUploadingField: true,
      }).blockReason,
    ).toBe("uploading");

    expect(
      resolveColabOneWorkflowQueueView({
        state: makeReadyHostState(),
        isShareMode: false,
        submittingRun: true,
      }).blockReason,
    ).toBe("submitting");

    expect(
      resolveColabOneWorkflowQueueView({
        state: makeReadyHostState(),
        isShareMode: false,
        localBusy: true,
      }).blockReason,
    ).toBe("busy_exclusive");

    expect(
      resolveColabOneWorkflowQueueView({
        state: makeReadyHostState({
          operation: { title: "Releasing", running: true },
        }),
        isShareMode: false,
      }).blockReason,
    ).toBe("busy_exclusive");

    const stoppedState = makeReadyHostState({
      runtime: {
        state: "stopped",
        capabilities: ["comfyui", "comfyui_workflow_queue"],
        tasks: [makeTask({ id: "stale-run", state: "running" })],
      },
    });
    const stoppedView = resolveColabOneWorkflowQueueView({
      state: stoppedState,
      isShareMode: false,
    });
    expect(stoppedView.runningTask).toBeUndefined();
    expect(stoppedView.queuedTasks).toEqual([]);
    expect(stoppedView.globalPendingCount).toBe(0);
    expect(stoppedView.canSubmit).toBe(false);
    expect(stoppedView.blockReason).toBe("not_ready");
  });

  it("blocks legacy runtimes without comfyui_workflow_queue when managed or canvas queue is busy", () => {
    const legacyWithTask = makeReadyHostState({
      runtime: {
        state: "ready",
        capabilities: ["comfyui"],
        comfyui: {
          installed: true,
          running: true,
          state: "ready",
          queue_running: 0,
          queue_pending: 0,
          error: "",
        },
        tasks: [makeTask({ id: "t-run", state: "running" })],
      },
    });
    const legacyTaskView = resolveColabOneWorkflowQueueView({
      state: legacyWithTask,
      isShareMode: false,
    });
    expect(legacyTaskView.supported).toBe(false);
    expect(legacyTaskView.willEnqueueOnSubmit).toBe(false);
    expect(legacyTaskView.canSubmit).toBe(false);
    expect(legacyTaskView.blockReason).toBe("busy_legacy");

    const legacyCanvasBusy = makeReadyHostState({
      runtime: {
        state: "ready",
        capabilities: ["comfyui"],
        comfyui: {
          installed: true,
          running: true,
          state: "ready",
          queue_running: 1,
          queue_pending: 0,
          error: "",
        },
        tasks: [],
      },
    });
    const legacyCanvasView = resolveColabOneWorkflowQueueView({
      state: legacyCanvasBusy,
      isShareMode: false,
    });
    expect(legacyCanvasView.canSubmit).toBe(false);
    expect(legacyCanvasView.blockReason).toBe("busy_legacy");

    // When workflow queue IS supported, canvas direct queue does not trigger busy_legacy.
    const supportedCanvasBusy = makeReadyHostState({
      runtime: {
        state: "ready",
        capabilities: ["comfyui", "comfyui_workflow_queue"],
        comfyui: {
          installed: true,
          running: true,
          state: "ready",
          queue_running: 1,
          queue_pending: 0,
          error: "",
        },
        tasks: [],
      },
    });
    const supportedCanvasView = resolveColabOneWorkflowQueueView({
      state: supportedCanvasBusy,
      isShareMode: false,
    });
    expect(supportedCanvasView.canSubmit).toBe(true);
    expect(supportedCanvasView.blockReason).toBe("");
  });

  it("resolves guest share mode queue states including other running, auto-release armed, and queue full", () => {
    const shareState = makeReadyHostState({
      share: {
        id: "share-1",
        title: "Guest Share",
        allowed_workflow_ids: ["builtin-fashion-tryon"],
        busy_other: false,
        queue_supported: true,
        queue_limit: 5,
        queue_pending: 2,
        queue_running_other: true,
        host_auto_release_armed: false,
      },
      runtime: {
        state: "ready",
        tasks: [
          makeTask({
            id: "guest-q1",
            state: "queued",
            queue_position: 2,
            guest_share: true,
          }),
        ],
      },
    });
    const guestQueueView = resolveColabOneWorkflowQueueView({
      state: shareState,
      isShareMode: true,
    });
    expect(guestQueueView.supported).toBe(true);
    expect(guestQueueView.limit).toBe(5);
    expect(guestQueueView.globalPendingCount).toBe(2);
    expect(guestQueueView.hasOtherRunningWorkflow).toBe(true);
    expect(guestQueueView.hostAutoReleaseArmed).toBe(false);
    expect(guestQueueView.willEnqueueOnSubmit).toBe(true);
    expect(guestQueueView.canSubmit).toBe(true);
    expect(guestQueueView.blockReason).toBe("");

    // Host armed auto-release blocks guest queueing specifically.
    const autoReleaseShare = makeReadyHostState({
      share: {
        id: "share-1",
        title: "Guest Share",
        allowed_workflow_ids: ["builtin-fashion-tryon"],
        busy_other: true,
        queue_supported: true,
        queue_limit: 5,
        queue_pending: 0,
        queue_running_other: true,
        host_auto_release_armed: true,
      },
    });
    const autoReleaseView = resolveColabOneWorkflowQueueView({
      state: autoReleaseShare,
      isShareMode: true,
      shareBusyOther: true,
    });
    expect(autoReleaseView.hostAutoReleaseArmed).toBe(true);
    expect(autoReleaseView.canSubmit).toBe(false);
    expect(autoReleaseView.blockReason).toBe("host_auto_release");

    // Host mode ignores share-only flags.
    const hostIgnoringShare = resolveColabOneWorkflowQueueView({
      state: autoReleaseShare,
      isShareMode: false,
      shareBusyOther: true,
    });
    expect(hostIgnoringShare.hostAutoReleaseArmed).toBe(false);
    expect(hostIgnoringShare.hasOtherRunningWorkflow).toBe(false);
    expect(hostIgnoringShare.canSubmit).toBe(true);
    expect(hostIgnoringShare.blockReason).toBe("");

    // Guest queue full
    const fullShare = makeReadyHostState({
      share: {
        id: "share-1",
        title: "Guest Share",
        allowed_workflow_ids: ["builtin-fashion-tryon"],
        busy_other: false,
        queue_supported: true,
        queue_limit: 5,
        queue_pending: 5,
        queue_running_other: true,
        host_auto_release_armed: false,
      },
    });
    const fullShareView = resolveColabOneWorkflowQueueView({
      state: fullShare,
      isShareMode: true,
    });
    expect(fullShareView.isFull).toBe(true);
    expect(fullShareView.canSubmit).toBe(false);
    expect(fullShareView.blockReason).toBe("queue_full");

    // Guest blocked by exclusive other workload
    const busyOtherShare = makeReadyHostState({
      share: {
        id: "share-1",
        title: "Guest Share",
        allowed_workflow_ids: ["builtin-fashion-tryon"],
        busy_other: true,
        queue_supported: true,
        queue_limit: 5,
        queue_pending: 0,
        queue_running_other: false,
        host_auto_release_armed: false,
      },
    });
    expect(
      resolveColabOneWorkflowQueueView({
        state: busyOtherShare,
        isShareMode: true,
      }).blockReason,
    ).toBe("busy_exclusive");
  });
});
