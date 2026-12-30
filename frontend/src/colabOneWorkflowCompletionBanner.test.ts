import { afterEach, describe, expect, it } from "vitest";
import { groupColabOneOutputs } from "./colabOneOutputGallery";
import {
  COLABONE_DISMISSED_COMPLETED_BANNER_STORAGE_KEY,
  createColabOneCompletionBannerTracker,
  findColabOneGroupForCompletedBanner,
  formatColabOneCompletionClockTime,
  pickColabOnePreferredOutputItemId,
  resolveColabOneLatestCompletedWorkflow,
  resolveColabOneTaskCompletedAt,
} from "./colabOneWorkflowCompletionBanner";
import type { TaskStatus, WorkflowOutput, WorkflowTemplate } from "./types";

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

function makeOutput(overrides: Partial<WorkflowOutput>): WorkflowOutput {
  return {
    id: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    workflow_id: "builtin-fashion-tryon",
    workflow_name: "AI 模特换装棚拍",
    filename: "01_front.png",
    extension: "png",
    mime: "image/png",
    kind: "image",
    size: 1024,
    created_at: 1730000100,
    elapsed: 12,
    prompt_id: "p1",
    task_id: "task-1",
    ...overrides,
  };
}

describe("colabOneWorkflowCompletionBanner", () => {
  it("formats same-day timestamps as HH:mm:ss and prior-day timestamps as MM-DD HH:mm:ss", () => {
    const base = new Date(2026, 4, 15, 14, 23, 5);
    const sameDayNow = new Date(2026, 4, 15, 18, 0, 0).getTime();
    const nextDayNow = new Date(2026, 4, 16, 9, 0, 0).getTime();

    expect(
      formatColabOneCompletionClockTime(base.getTime() / 1000, sameDayNow),
    ).toBe("14:23:05");
    expect(
      formatColabOneCompletionClockTime(base.getTime() / 1000, nextDayNow),
    ).toBe("05-15 14:23:05");
    expect(formatColabOneCompletionClockTime(0, sameDayNow)).toBe("");
  });

  it("resolves latest completed workflow from grouped outputs and matching completed task", () => {
    const outputs: WorkflowOutput[] = [
      makeOutput({
        id: "11111111111111111111111111111111",
        filename: "00_抠衣质检_正面主图.png",
        created_at: 1730000090,
        task_id: "task-fashion-1",
      }),
      makeOutput({
        id: "22222222222222222222222222222222",
        filename: "01_正面标准站姿.png",
        created_at: 1730000110,
        task_id: "task-fashion-1",
      }),
      makeOutput({
        id: "33333333333333333333333333333333",
        filename: "02_轻提裙摆.png",
        created_at: 1730000120,
        task_id: "task-fashion-1",
      }),
    ];
    const groups = groupColabOneOutputs(outputs);
    const tasks: TaskStatus[] = [
      {
        id: "task-fashion-1",
        kind: "comfyui_run",
        model_id: "builtin-fashion-tryon",
        state: "completed",
        progress: 1,
        error: "",
        message: "已完成",
        created_at: 1730000000,
        finished_at: 1730000125,
        elapsed_seconds: 125,
      },
    ];

    const record = resolveColabOneLatestCompletedWorkflow({
      tasks,
      groupedOutputs: groups,
      workflows: sampleWorkflows,
      defaultWorkflowName: "ComfyUI 工作流",
    });

    expect(record).not.toBeNull();
    expect(record?.taskId).toBe("task-fashion-1");
    expect(record?.workflowName).toBe("AI 模特换装棚拍");
    expect(record?.completedAt).toBe(1730000125);
    // Counts primary deliverables (excluding 00_抠衣质检_ inspect item)
    expect(record?.outputCount).toBe(2);

    const targetGroup = findColabOneGroupForCompletedBanner(record, groups);
    expect(targetGroup?.id).toBe(groups[0].id);
    // Preferred item skips inspect cutout and opens the primary deliverable first
    expect(pickColabOnePreferredOutputItemId(targetGroup)).toBe(
      "22222222222222222222222222222222",
    );
  });

  it("uses created_at + elapsed_seconds when finished_at is absent", () => {
    expect(
      resolveColabOneTaskCompletedAt({
        created_at: 1730000000,
        elapsed_seconds: 42,
      }),
    ).toBe(1730000042);
  });

  it("prefers started_at + elapsed_seconds over created_at when finished_at is absent", () => {
    // Queued for 600s, ran for 30s => completedAt should be started_at + 30
    expect(
      resolveColabOneTaskCompletedAt({
        created_at: 1730000000,
        started_at: 1730000600,
        elapsed_seconds: 30,
      }),
    ).toBe(1730000630);

    // Falls back to created_at + elapsed_seconds when started_at is null
    expect(
      resolveColabOneTaskCompletedAt({
        created_at: 1730000000,
        started_at: null,
        elapsed_seconds: 30,
      }),
    ).toBe(1730000030);

    // Falls back to started_at when elapsed_seconds and fallbackSec are absent
    expect(
      resolveColabOneTaskCompletedAt({
        created_at: 1730000000,
        started_at: 1730000600,
      }),
    ).toBe(1730000600);
  });

  it("hides stale session record once all its outputs are deleted or task leaves runtime", () => {
    const record = resolveColabOneLatestCompletedWorkflow({
      tasks: [],
      groupedOutputs: [],
      workflows: sampleWorkflows,
      sessionLatest: {
        key: "task-old:1730000100",
        taskId: "task-old",
        groupId: "album:task-old",
        workflowId: "builtin-fashion-tryon",
        workflowName: "AI 模特换装棚拍",
        completedAt: 1730000100,
        outputCount: 2,
      },
      defaultWorkflowName: "ComfyUI 工作流",
    });
    expect(record).toBeNull();

    // Even a groupId-less sessionLatest must hide once tasks no longer contain its taskId.
    const orphanRecord = resolveColabOneLatestCompletedWorkflow({
      tasks: [],
      groupedOutputs: [],
      workflows: sampleWorkflows,
      sessionLatest: {
        key: "task-empty:1730000100",
        taskId: "task-empty",
        groupId: "",
        workflowId: "builtin-fashion-tryon",
        workflowName: "AI 模特换装棚拍",
        completedAt: 1730000100,
        outputCount: 0,
      },
      defaultWorkflowName: "ComfyUI 工作流",
    });
    expect(orphanRecord).toBeNull();
  });

  it("does not mis-attribute a deleted newer session run to an older group of the same workflow", () => {
    const olderGroups = groupColabOneOutputs([
      makeOutput({
        id: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        filename: "01_front.png",
        created_at: 1730000100,
        task_id: "task-1",
      }),
    ]);
    const record = resolveColabOneLatestCompletedWorkflow({
      tasks: [],
      groupedOutputs: olderGroups,
      workflows: sampleWorkflows,
      sessionLatest: {
        key: "task-2:1730000160",
        taskId: "task-2",
        groupId: "album:task-2",
        workflowId: "builtin-fashion-tryon",
        workflowName: "AI 模特换装棚拍",
        completedAt: 1730000160,
        outputCount: 3,
      },
      defaultWorkflowName: "ComfyUI 工作流",
    });

    expect(record).not.toBeNull();
    expect(record?.taskId).toBe("task-1");
    expect(record?.completedAt).toBe(1730000100);
    expect(record?.outputCount).toBe(1);
    expect(record?.key).toBe("task-1");
  });

  describe("createColabOneCompletionBannerTracker", () => {
    afterEach(() => {
      try {
        window.localStorage.removeItem(
          COLABONE_DISMISSED_COMPLETED_BANNER_STORAGE_KEY,
        );
      } catch {
        // Ignore in non-DOM test environments.
      }
    });

    it("does not show historical completed tasks on cold start, then appears when a new task completes", () => {
      const tracker = createColabOneCompletionBannerTracker();
      const oldOutputs = groupColabOneOutputs([
        makeOutput({
          id: "11111111111111111111111111111111",
          task_id: "task-old",
          created_at: 1730000100,
        }),
      ]);
      const oldTasks: TaskStatus[] = [
        {
          id: "task-old",
          kind: "comfyui_run",
          model_id: "builtin-fashion-tryon",
          state: "completed",
          progress: 1,
          error: "",
          message: "已完成",
          created_at: 1730000080,
          finished_at: 1730000100,
          elapsed_seconds: 20,
        },
      ];

      // Cold start baseline stays silent.
      expect(
        tracker.sync({
          loaded: true,
          scope: "acct:test@example.com",
          runtimeId: "rt-1",
          runtimeState: "ready",
          tasks: oldTasks,
          groupedOutputs: oldOutputs,
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730000200,
        }),
      ).toBeNull();

      // Running task keeps banner hidden.
      const runningTask: TaskStatus = {
        id: "task-new",
        kind: "comfyui_run",
        model_id: "builtin-fashion-tryon",
        state: "running",
        progress: 0.5,
        error: "",
        message: "正在生成",
        created_at: 1730000210,
      };
      expect(
        tracker.sync({
          loaded: true,
          scope: "acct:test@example.com",
          runtimeId: "rt-1",
          runtimeState: "ready",
          tasks: [runningTask, ...oldTasks],
          groupedOutputs: oldOutputs,
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730000220,
        }),
      ).toBeNull();

      // Task finishes -> bottom completion banner appears immediately.
      const newOutputs = groupColabOneOutputs([
        makeOutput({
          id: "22222222222222222222222222222222",
          filename: "01_front.png",
          task_id: "task-new",
          created_at: 1730000235,
        }),
        makeOutput({
          id: "33333333333333333333333333333333",
          filename: "02_side.png",
          task_id: "task-new",
          created_at: 1730000238,
        }),
        makeOutput({
          id: "11111111111111111111111111111111",
          task_id: "task-old",
          created_at: 1730000100,
        }),
      ]);
      const completed = tracker.sync({
        loaded: true,
        scope: "acct:test@example.com",
        runtimeId: "rt-1",
        runtimeState: "ready",
        tasks: [
          {
            ...runningTask,
            state: "completed",
            progress: 1,
            finished_at: 1730000240,
            elapsed_seconds: 30,
          },
          ...oldTasks,
        ],
        groupedOutputs: newOutputs,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730000240,
      });

      expect(completed).not.toBeNull();
      expect(completed?.key).toBe("task-new");
      expect(completed?.taskId).toBe("task-new");
      expect(completed?.outputCount).toBe(2);

      // Single dismiss hides the banner permanently even across subsequent syncs and timestamp changes.
      tracker.dismiss("acct:test@example.com", "acct:test@example.com::task-new");
      expect(
        tracker.sync({
          loaded: true,
          scope: "acct:test@example.com",
          runtimeId: "rt-1",
          runtimeState: "ready",
          tasks: [
            {
              ...runningTask,
              state: "completed",
              progress: 1,
              finished_at: 1730000245,
              elapsed_seconds: 35,
            },
            ...oldTasks,
          ],
          groupedOutputs: newOutputs,
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730000245,
        }),
      ).toBeNull();
    });

    it("surfaces auto-released completion when running task leaves tasks and Drive outputs arrive", () => {
      const tracker = createColabOneCompletionBannerTracker();
      tracker.sync({
        loaded: true,
        scope: "acct:auto@example.com",
        runtimeId: "rt-auto",
        runtimeState: "ready",
        tasks: [
          {
            id: "task-auto-1",
            kind: "comfyui_run",
            model_id: "builtin-digital-human",
            state: "running",
            progress: 0.9,
            error: "",
            message: "同步云盘中",
            created_at: 1730000300,
          },
        ],
        groupedOutputs: [],
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730000330,
      });

      // VM auto-releases before Drive outputs arrive.
      expect(
        tracker.sync({
          loaded: true,
          scope: "acct:auto@example.com",
          runtimeId: "",
          runtimeState: "stopped",
          tasks: [],
          groupedOutputs: [],
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730000340,
        }),
      ).toBeNull();

      // Drive outputs sync in -> banner appears with stable task key.
      const syncedOutputs = groupColabOneOutputs([
        makeOutput({
          id: "44444444444444444444444444444444",
          workflow_id: "builtin-digital-human",
          workflow_name: "口播数字人",
          filename: "talk.mp4",
          extension: "mp4",
          mime: "video/mp4",
          kind: "video",
          task_id: "task-auto-1",
          created_at: 1730000342,
        }),
      ]);
      const completed = tracker.sync({
        loaded: true,
        scope: "acct:auto@example.com",
        runtimeId: "",
        runtimeState: "stopped",
        tasks: [],
        groupedOutputs: syncedOutputs,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730000343,
      });
      expect(completed).not.toBeNull();
      expect(completed?.key).toBe("task-auto-1");
      expect(completed?.workflowName).toBe("口播数字人");
      expect(completed?.outputCount).toBe(1);

      // Deleting the group clears the banner automatically.
      expect(
        tracker.sync({
          loaded: true,
          scope: "acct:auto@example.com",
          runtimeId: "",
          runtimeState: "stopped",
          tasks: [],
          groupedOutputs: [],
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730000350,
        }),
      ).toBeNull();
    });

    it("seeds baseline on cold-start reconnect, survives item-to-album groupId transitions, and clears unbound orphans on ready runtime", () => {
      const tracker = createColabOneCompletionBannerTracker();
      const scope = "acct:reconnect@example.com";

      // 1. Cold start while stopped, then reconnects to existing runtime with a historical completed task.
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "",
          runtimeState: "stopped",
          tasks: [],
          groupedOutputs: [],
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730001000,
        }),
      ).toBeNull();

      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-reconnected",
          runtimeState: "starting",
          tasks: [],
          groupedOutputs: [],
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730001005,
        }),
      ).toBeNull();

      const historicalTask: TaskStatus = {
        id: "task-history-1",
        kind: "comfyui_run",
        model_id: "builtin-fashion-tryon",
        state: "completed",
        progress: 1,
        error: "",
        message: "已完成",
        created_at: 1730000900,
        finished_at: 1730000950,
        elapsed_seconds: 50,
      };
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-reconnected",
          runtimeState: "ready",
          tasks: [historicalTask],
          groupedOutputs: [],
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730001010,
        }),
      ).toBeNull();

      // 2. New task completes with 1 item (groupId = item:<id>), then a 2nd item arrives (groupId = album:<taskId>).
      const runTask: TaskStatus = {
        id: "task-live-2",
        kind: "comfyui_run",
        model_id: "builtin-fashion-tryon",
        state: "running",
        progress: 0.4,
        error: "",
        message: "运行中",
        created_at: 1730001020,
      };
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-reconnected",
          runtimeState: "ready",
          tasks: [runTask, historicalTask],
          groupedOutputs: [],
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730001025,
        }),
      ).toBeNull();

      const oneItemGroup = groupColabOneOutputs([
        makeOutput({
          id: "55555555555555555555555555555555",
          task_id: "task-live-2",
          created_at: 1730001030,
        }),
      ]);
      const firstHit = tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-reconnected",
        runtimeState: "ready",
        tasks: [
          { ...runTask, state: "completed", progress: 1, finished_at: 1730001032 },
          historicalTask,
        ],
        groupedOutputs: oneItemGroup,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730001032,
      });
      expect(firstHit?.groupId).toBe("item:55555555555555555555555555555555");
      expect(firstHit?.outputCount).toBe(1);

      const twoItemGroup = groupColabOneOutputs([
        makeOutput({
          id: "55555555555555555555555555555555",
          task_id: "task-live-2",
          created_at: 1730001030,
        }),
        makeOutput({
          id: "66666666666666666666666666666666",
          filename: "02_side.png",
          task_id: "task-live-2",
          created_at: 1730001033,
        }),
      ]);
      const promoted = tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-reconnected",
        runtimeState: "ready",
        tasks: [
          { ...runTask, state: "completed", progress: 1, finished_at: 1730001032 },
          historicalTask,
        ],
        groupedOutputs: twoItemGroup,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730001034,
      });
      expect(promoted).not.toBeNull();
      expect(promoted?.groupId).toBe("album:task-live-2");
      expect(promoted?.outputCount).toBe(2);

      // 3. Unbound completed task that disappears from ready runtime tasks clears even when older outputs exist.
      const unrelatedOldOutputs = groupColabOneOutputs([
        makeOutput({
          id: "77777777777777777777777777777777",
          task_id: "task-history-1",
          created_at: 1730000940,
        }),
      ]);
      const orphanRun: TaskStatus = {
        id: "task-orphan-3",
        kind: "comfyui_run",
        model_id: "builtin-digital-human",
        state: "running",
        progress: 0.5,
        error: "",
        message: "运行中",
        created_at: 1730001050,
      };
      tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-reconnected",
        runtimeState: "ready",
        tasks: [orphanRun],
        groupedOutputs: unrelatedOldOutputs,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730001055,
      });
      const orphanDone = tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-reconnected",
        runtimeState: "ready",
        tasks: [{ ...orphanRun, state: "completed", progress: 1, finished_at: 1730001060 }],
        groupedOutputs: unrelatedOldOutputs,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730001060,
      });
      expect(orphanDone?.taskId).toBe("task-orphan-3");
      expect(orphanDone?.groupId).toBe("");

      // Task evicted from runtime tasks while runtime is ready and no outputs ever arrived => banner clears.
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-reconnected",
          runtimeState: "ready",
          tasks: [],
          groupedOutputs: unrelatedOldOutputs,
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730001070,
        }),
      ).toBeNull();
    });

    it("accumulates queued batch completions, exposes mid-batch consumeNewlyCompleted, sums outputs live, and resets on dismiss or new batch", () => {
      const tracker = createColabOneCompletionBannerTracker();
      const scope = "acct:batch@example.com";

      // Cold start hydration
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-batch",
          runtimeState: "ready",
          tasks: [],
          groupedOutputs: [],
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730002000,
        }),
      ).toBeNull();
      expect(tracker.consumeNewlyCompleted()).toEqual([]);

      // Tick 1: task-b1 running, task-b2 queued
      const task1: TaskStatus = {
        id: "task-b1",
        kind: "comfyui_run",
        model_id: "builtin-fashion-tryon",
        workflow_name: "AI 模特换装棚拍",
        state: "running",
        progress: 0.5,
        error: "",
        message: "运行中",
        created_at: 1730002005,
        started_at: 1730002006,
      };
      const task2: TaskStatus = {
        id: "task-b2",
        kind: "comfyui_run",
        model_id: "builtin-digital-human",
        workflow_name: "口播数字人",
        state: "queued",
        queue_position: 1,
        progress: 0,
        error: "",
        message: "排队中",
        created_at: 1730002010,
      };
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-batch",
          runtimeState: "ready",
          tasks: [task1, task2],
          groupedOutputs: [],
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730002012,
        }),
      ).toBeNull();
      expect(tracker.consumeNewlyCompleted()).toEqual([]);

      // Tick 2: task-b1 finishes (2 primary + 1 inspect) while task-b2 starts running
      const afterTask1Outputs = groupColabOneOutputs([
        makeOutput({
          id: "a1000000000000000000000000000001",
          filename: "00_抠衣质检_正面主图.png",
          task_id: "task-b1",
          created_at: 1730002020,
        }),
        makeOutput({
          id: "a1000000000000000000000000000002",
          filename: "01_front.png",
          task_id: "task-b1",
          created_at: 1730002021,
        }),
        makeOutput({
          id: "a1000000000000000000000000000003",
          filename: "02_side.png",
          task_id: "task-b1",
          created_at: 1730002022,
        }),
      ]);
      const task1Done: TaskStatus = {
        ...task1,
        state: "completed",
        progress: 1,
        finished_at: 1730002025,
        elapsed_seconds: 19,
      };
      const task2Running: TaskStatus = {
        ...task2,
        state: "running",
        queue_position: undefined,
        progress: 0.25,
        started_at: 1730002026,
      };
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-batch",
          runtimeState: "ready",
          tasks: [task1Done, task2Running],
          groupedOutputs: afterTask1Outputs,
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730002028,
        }),
      ).toBeNull();

      // Mid-batch consumeNewlyCompleted yields task-b1 once, then clears.
      const midCompleted = tracker.consumeNewlyCompleted();
      expect(midCompleted).toHaveLength(1);
      expect(midCompleted[0].taskId).toBe("task-b1");
      expect(midCompleted[0].workflowName).toBe("AI 模特换装棚拍");
      expect(midCompleted[0].outputCount).toBe(2);
      expect(tracker.consumeNewlyCompleted()).toEqual([]);

      // Tick 3: task-b2 completes with 1 output initially; all active tasks done -> consolidated batch banner.
      const task2Done: TaskStatus = {
        ...task2Running,
        state: "completed",
        progress: 1,
        finished_at: 1730002060,
        elapsed_seconds: 34,
      };
      const afterTask2InitialOutputs = groupColabOneOutputs([
        makeOutput({
          id: "a1000000000000000000000000000001",
          filename: "00_抠衣质检_正面主图.png",
          task_id: "task-b1",
          created_at: 1730002020,
        }),
        makeOutput({
          id: "a1000000000000000000000000000002",
          filename: "01_front.png",
          task_id: "task-b1",
          created_at: 1730002021,
        }),
        makeOutput({
          id: "a1000000000000000000000000000003",
          filename: "02_side.png",
          task_id: "task-b1",
          created_at: 1730002022,
        }),
        makeOutput({
          id: "b2000000000000000000000000000001",
          workflow_id: "builtin-digital-human",
          workflow_name: "口播数字人",
          filename: "clip_01.mp4",
          extension: "mp4",
          mime: "video/mp4",
          kind: "video",
          task_id: "task-b2",
          created_at: 1730002058,
        }),
      ]);
      const settledBatch = tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-batch",
        runtimeState: "ready",
        tasks: [task1Done, task2Done],
        groupedOutputs: afterTask2InitialOutputs,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730002061,
      });
      expect(settledBatch).not.toBeNull();
      expect(settledBatch?.key).toBe("batch:task-b1,task-b2");
      expect(settledBatch?.batchTaskCount).toBe(2);
      expect(settledBatch?.batchTaskIds).toEqual(["task-b1", "task-b2"]);
      expect(settledBatch?.taskId).toBe("task-b2");
      expect(settledBatch?.groupId).toBe("item:b2000000000000000000000000000001");
      expect(settledBatch?.workflowId).toBe("builtin-digital-human");
      expect(settledBatch?.workflowName).toBe("口播数字人");
      expect(settledBatch?.completedAt).toBe(1730002060);
      expect(settledBatch?.outputCount).toBe(3);

      const finalCompleted = tracker.consumeNewlyCompleted();
      expect(finalCompleted).toHaveLength(1);
      expect(finalCompleted[0].taskId).toBe("task-b2");

      // Tick 4: second output for task-b2 settles -> live outputCount and groupId update while key remains stable.
      const afterTask2SettledOutputs = groupColabOneOutputs([
        makeOutput({
          id: "a1000000000000000000000000000002",
          filename: "01_front.png",
          task_id: "task-b1",
          created_at: 1730002021,
        }),
        makeOutput({
          id: "a1000000000000000000000000000003",
          filename: "02_side.png",
          task_id: "task-b1",
          created_at: 1730002022,
        }),
        makeOutput({
          id: "b2000000000000000000000000000001",
          workflow_id: "builtin-digital-human",
          workflow_name: "口播数字人",
          filename: "clip_01.mp4",
          extension: "mp4",
          mime: "video/mp4",
          kind: "video",
          task_id: "task-b2",
          created_at: 1730002058,
        }),
        makeOutput({
          id: "b2000000000000000000000000000002",
          workflow_id: "builtin-digital-human",
          workflow_name: "口播数字人",
          filename: "clip_02.mp4",
          extension: "mp4",
          mime: "video/mp4",
          kind: "video",
          task_id: "task-b2",
          created_at: 1730002062,
        }),
      ]);
      const updatedBatch = tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-batch",
        runtimeState: "ready",
        tasks: [task1Done, task2Done],
        groupedOutputs: afterTask2SettledOutputs,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730002064,
      });
      expect(updatedBatch?.key).toBe("batch:task-b1,task-b2");
      expect(updatedBatch?.groupId).toBe("album:task-b2");
      expect(updatedBatch?.outputCount).toBe(4);
      expect(tracker.consumeNewlyCompleted()).toEqual([]);

      // Tick 5: dismiss clears banner and batch state permanently.
      tracker.dismiss(scope, `${scope}::batch:task-b1,task-b2`);
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-batch",
          runtimeState: "ready",
          tasks: [task1Done, task2Done],
          groupedOutputs: afterTask2SettledOutputs,
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730002070,
        }),
      ).toBeNull();

      // Tick 6: fresh second batch starts and completes cleanly as a single task.
      const task3: TaskStatus = {
        id: "task-b3",
        kind: "comfyui_run",
        model_id: "custom-wf",
        workflow_name: "自定义工作流",
        state: "running",
        progress: 0.5,
        error: "",
        message: "运行中",
        created_at: 1730002100,
      };
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-batch",
          runtimeState: "ready",
          tasks: [task3, task1Done, task2Done],
          groupedOutputs: afterTask2SettledOutputs,
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730002102,
        }),
      ).toBeNull();

      const task3Outputs = groupColabOneOutputs([
        makeOutput({
          id: "c3000000000000000000000000000001",
          workflow_id: "custom-wf",
          workflow_name: "自定义工作流",
          filename: "custom.png",
          task_id: "task-b3",
          created_at: 1730002110,
        }),
      ]);
      const freshSingle = tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-batch",
        runtimeState: "ready",
        tasks: [
          { ...task3, state: "completed", progress: 1, finished_at: 1730002112 },
          task1Done,
          task2Done,
        ],
        groupedOutputs: task3Outputs,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730002112,
      });
      expect(freshSingle).not.toBeNull();
      expect(freshSingle?.key).toBe("task-b3");
      expect(freshSingle?.taskId).toBe("task-b3");
      expect(freshSingle?.workflowName).toBe("自定义工作流");
      expect(freshSingle?.outputCount).toBe(1);
      expect(freshSingle?.batchTaskCount).toBeUndefined();
      expect(freshSingle?.batchTaskIds).toBeUndefined();
    });

    it("starts a fresh batch without prior dismiss, handles cancelled tail tasks, and reacts to batch output deletion", () => {
      const tracker = createColabOneCompletionBannerTracker();
      const scope = "acct:batch-edge@example.com";

      // Hydrate empty
      tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-edge",
        runtimeState: "ready",
        tasks: [],
        groupedOutputs: [],
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730003000,
      });

      // Batch 1: task-1 completes while task-2 is cancelled -> single-task banner for task-1.
      const t1: TaskStatus = {
        id: "task-e1",
        kind: "comfyui_run",
        model_id: "builtin-fashion-tryon",
        state: "running",
        progress: 0.8,
        error: "",
        message: "",
        created_at: 1730003010,
      };
      const t2: TaskStatus = {
        id: "task-e2",
        kind: "comfyui_run",
        model_id: "builtin-digital-human",
        state: "queued",
        queue_position: 1,
        progress: 0,
        error: "",
        message: "",
        created_at: 1730003012,
      };
      tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-edge",
        runtimeState: "ready",
        tasks: [t1, t2],
        groupedOutputs: [],
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730003015,
      });

      const t1Group = groupColabOneOutputs([
        makeOutput({
          id: "e1000000000000000000000000000001",
          task_id: "task-e1",
          created_at: 1730003020,
        }),
      ]);
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-edge",
          runtimeState: "ready",
          tasks: [
            { ...t1, state: "completed", progress: 1, finished_at: 1730003022 },
            { ...t2, state: "running", progress: 0.1 },
          ],
          groupedOutputs: t1Group,
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730003024,
        }),
      ).toBeNull();
      expect(tracker.consumeNewlyCompleted().map((r) => r.taskId)).toEqual([
        "task-e1",
      ]);

      const afterCancel = tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-edge",
        runtimeState: "ready",
        tasks: [
          { ...t1, state: "completed", progress: 1, finished_at: 1730003022 },
          { ...t2, state: "cancelled", progress: 0.1 },
        ],
        groupedOutputs: t1Group,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730003030,
      });
      expect(afterCancel?.key).toBe("task-e1");
      expect(afterCancel?.batchTaskCount).toBeUndefined();
      expect(afterCancel?.outputCount).toBe(1);

      // Without dismissing afterCancel, start a brand-new 2-task batch (task-e3 + task-e4).
      const t3: TaskStatus = {
        id: "task-e3",
        kind: "comfyui_run",
        model_id: "builtin-fashion-tryon",
        state: "running",
        progress: 0.5,
        error: "",
        message: "",
        created_at: 1730003100,
      };
      const t4: TaskStatus = {
        id: "task-e4",
        kind: "comfyui_run",
        model_id: "builtin-digital-human",
        state: "queued",
        queue_position: 1,
        progress: 0,
        error: "",
        message: "",
        created_at: 1730003102,
      };
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-edge",
          runtimeState: "ready",
          tasks: [t3, t4],
          groupedOutputs: t1Group,
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730003105,
        }),
      ).toBeNull();

      const t3AndT4Outputs = groupColabOneOutputs([
        makeOutput({
          id: "e3000000000000000000000000000001",
          task_id: "task-e3",
          created_at: 1730003110,
        }),
        makeOutput({
          id: "e4000000000000000000000000000001",
          workflow_id: "builtin-digital-human",
          workflow_name: "口播数字人",
          filename: "talk.mp4",
          extension: "mp4",
          mime: "video/mp4",
          kind: "video",
          task_id: "task-e4",
          created_at: 1730003120,
        }),
      ]);
      const secondBatch = tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-edge",
        runtimeState: "ready",
        tasks: [
          { ...t3, state: "completed", progress: 1, finished_at: 1730003112 },
          { ...t4, state: "completed", progress: 1, finished_at: 1730003122 },
        ],
        groupedOutputs: t3AndT4Outputs,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730003125,
      });
      expect(secondBatch?.key).toBe("batch:task-e3,task-e4");
      expect(secondBatch?.batchTaskCount).toBe(2);
      expect(secondBatch?.batchTaskIds).toEqual(["task-e3", "task-e4"]);
      expect(secondBatch?.outputCount).toBe(2);

      // Delete task-e4's output only -> banner remains with task-e3's group and outputCount 1.
      const onlyT3Outputs = groupColabOneOutputs([
        makeOutput({
          id: "e3000000000000000000000000000001",
          task_id: "task-e3",
          created_at: 1730003110,
        }),
      ]);
      const partialRemaining = tracker.sync({
        loaded: true,
        scope,
        runtimeId: "rt-edge",
        runtimeState: "ready",
        tasks: [
          { ...t3, state: "completed", progress: 1, finished_at: 1730003112 },
          { ...t4, state: "completed", progress: 1, finished_at: 1730003122 },
        ],
        groupedOutputs: onlyT3Outputs,
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730003130,
      });
      expect(partialRemaining).not.toBeNull();
      expect(partialRemaining?.groupId).toBe(
        "item:e3000000000000000000000000000001",
      );
      expect(partialRemaining?.outputCount).toBe(1);
      expect(
        findColabOneGroupForCompletedBanner(partialRemaining, onlyT3Outputs)?.id,
      ).toBe("item:e3000000000000000000000000000001");

      // Delete all outputs of the batch: banner clears automatically.
      expect(
        tracker.sync({
          loaded: true,
          scope,
          runtimeId: "rt-edge",
          runtimeState: "ready",
          tasks: [
            { ...t3, state: "completed", progress: 1, finished_at: 1730003112 },
            { ...t4, state: "completed", progress: 1, finished_at: 1730003122 },
          ],
          groupedOutputs: [],
          workflows: sampleWorkflows,
          defaultWorkflowName: "ComfyUI 工作流",
          nowSec: 1730003135,
        }),
      ).toBeNull();
    });

    it("matches grouped drama intermediate collections via item.task_id when group.taskId is empty", () => {
      const interGroup = {
        ...groupColabOneOutputs([
          makeOutput({
            id: "inter-item-1",
            workflow_id: "short-drama-studio",
            workflow_name: "短剧片场",
            filename: "shot_01.mp4",
            extension: "mp4",
            mime: "video/mp4",
            kind: "video",
            task_id: "task-drama-inter-1",
            created_at: 1730004000,
          }),
        ])[0],
        id: "drama-intermediate:demo-series",
        taskId: "",
      };

      const matched = findColabOneGroupForCompletedBanner(
        {
          groupId: "",
          taskId: "task-drama-inter-1",
          workflowId: "short-drama-studio",
          completedAt: 1730004001,
        },
        [interGroup],
      );
      expect(matched?.id).toBe("drama-intermediate:demo-series");

      const tracker = createColabOneCompletionBannerTracker();
      tracker.sync({
        loaded: true,
        scope: "acct:drama@example.com",
        runtimeId: "rt-drama",
        runtimeState: "ready",
        tasks: [
          {
            id: "task-drama-inter-1",
            kind: "comfyui_run",
            model_id: "short-drama-studio",
            state: "running",
            progress: 0.5,
            error: "",
            message: "",
            created_at: 1730003990,
          },
        ],
        groupedOutputs: [],
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730003995,
      });

      const completed = tracker.sync({
        loaded: true,
        scope: "acct:drama@example.com",
        runtimeId: "rt-drama",
        runtimeState: "ready",
        tasks: [
          {
            id: "task-drama-inter-1",
            kind: "comfyui_run",
            model_id: "short-drama-studio",
            state: "completed",
            progress: 1,
            error: "",
            message: "",
            created_at: 1730003990,
            finished_at: 1730004001,
          },
        ],
        groupedOutputs: [interGroup],
        workflows: sampleWorkflows,
        defaultWorkflowName: "ComfyUI 工作流",
        nowSec: 1730004002,
      });
      expect(completed?.groupId).toBe("drama-intermediate:demo-series");
      expect(completed?.taskId).toBe("task-drama-inter-1");
    });
  });
});
