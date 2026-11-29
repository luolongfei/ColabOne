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
  });
});
