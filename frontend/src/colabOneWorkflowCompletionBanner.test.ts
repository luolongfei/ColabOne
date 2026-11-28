import { describe, expect, it } from "vitest";
import { groupColabOneOutputs } from "./colabOneOutputGallery";
import {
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
  });
});
