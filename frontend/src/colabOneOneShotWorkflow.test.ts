import { describe, expect, it } from "vitest";
import { translateColabOneBackendText } from "./i18n/backendMessages";
import {
  canCancelHostGpuStartForOneShot,
  evaluateColabOneOneShotAvailability,
  isColabOneOneShotActive,
  isColabOneOneShotFailed,
  isHostRuntimeStartAttachable,
  resolveColabOneOneShotTargetGpu,
  shouldShowColabOneOneShotButton,
} from "./colabOneOneShotWorkflow";

describe("colabOneOneShotWorkflow helpers", () => {
  it("shows the Run & Release shortcut only when host GPU is not ready and workflow needs GPU", () => {
    expect(
      shouldShowColabOneOneShotButton({
        isShareMode: false,
        gpuReady: false,
        isExternalApiMode: false,
        hasSelectedWorkflow: true,
      }),
    ).toBe(true);
    expect(
      shouldShowColabOneOneShotButton({
        isShareMode: false,
        gpuReady: true,
        isExternalApiMode: false,
        hasSelectedWorkflow: true,
      }),
    ).toBe(false);
    expect(
      shouldShowColabOneOneShotButton({
        isShareMode: true,
        gpuReady: false,
        isExternalApiMode: false,
        hasSelectedWorkflow: true,
      }),
    ).toBe(false);
    expect(
      shouldShowColabOneOneShotButton({
        isShareMode: false,
        gpuReady: false,
        isExternalApiMode: true,
        hasSelectedWorkflow: true,
      }),
    ).toBe(false);
  });

  it("allows clicking both when GPU is stopped and when host GPU is queueing/starting", () => {
    const stopped = evaluateColabOneOneShotAvailability({
      isShareMode: false,
      gpuReady: false,
      isExternalApiMode: false,
      hasSelectedWorkflow: true,
      oneShot: null,
      operation: null,
      submitting: false,
      uploading: false,
    });
    expect(stopped).toEqual({
      canClick: true,
      blockReason: "",
      attachingToStartingGpu: false,
    });

    const queueing = evaluateColabOneOneShotAvailability({
      isShareMode: false,
      gpuReady: false,
      isExternalApiMode: false,
      hasSelectedWorkflow: true,
      oneShot: null,
      operation: {
        title: "Google 算力紧张，正在排队分配 G4",
        running: true,
        kind: "runtime_start",
        gpu: "G4",
        cancellable: true,
        cancelling: false,
      },
      submitting: false,
      uploading: false,
    });
    expect(queueing).toEqual({
      canClick: true,
      blockReason: "",
      attachingToStartingGpu: true,
    });
  });

  it("blocks when an unrelated operation, cancelling start, share GPU start, or active one-shot exists", () => {
    expect(
      evaluateColabOneOneShotAvailability({
        isShareMode: false,
        gpuReady: false,
        isExternalApiMode: false,
        hasSelectedWorkflow: true,
        oneShot: null,
        operation: {
          title: "启动分享 GPU",
          running: true,
          kind: "runtime_start",
          gpu: "L4",
          share_id: "share-123",
        },
        submitting: false,
        uploading: false,
      }),
    ).toEqual({
      canClick: false,
      blockReason: "operation_busy",
      attachingToStartingGpu: false,
    });

    expect(
      evaluateColabOneOneShotAvailability({
        isShareMode: false,
        gpuReady: false,
        isExternalApiMode: false,
        hasSelectedWorkflow: true,
        oneShot: {
          id: "abc",
          workflow_id: "wf-1",
          workflow_name: "Demo",
          target_gpu: "G4",
          auto_release: true,
          state: "waiting_gpu",
          message: "waiting",
          error: "",
        },
        operation: null,
        submitting: false,
        uploading: false,
      }),
    ).toEqual({
      canClick: false,
      blockReason: "active_one_shot",
      attachingToStartingGpu: false,
    });
  });

  it("resolves target GPU and active/failed state predicates accurately", () => {
    expect(
      resolveColabOneOneShotTargetGpu({
        operation: {
          title: "Starting",
          running: true,
          kind: "runtime_start",
          gpu: "A100",
        },
        defaultGpu: "G4",
      }),
    ).toBe("A100");
    expect(
      resolveColabOneOneShotTargetGpu({
        operation: null,
        defaultGpu: "L4",
      }),
    ).toBe("L4");
    expect(
      isHostRuntimeStartAttachable({
        title: "Cancelling",
        running: true,
        kind: "runtime_start",
        cancelling: true,
      }),
    ).toBe(false);
    expect(
      canCancelHostGpuStartForOneShot({
        title: "Starting",
        running: true,
        kind: "runtime_start",
        cancellable: true,
      }),
    ).toBe(true);
    expect(
      isColabOneOneShotActive({
        id: "1",
        workflow_id: "wf",
        workflow_name: "wf",
        target_gpu: "G4",
        auto_release: true,
        state: "uploading",
        message: "uploading",
        error: "",
      }),
    ).toBe(true);
    expect(
      isColabOneOneShotFailed({
        id: "1",
        workflow_id: "wf",
        workflow_name: "wf",
        target_gpu: "G4",
        auto_release: true,
        state: "failed",
        message: "boom",
        error: "boom",
      }),
    ).toBe(true);
  });

  it("translates all backend Run & Release status and error messages across non-zh-CN locales", () => {
    const samples = [
      "等待 G4 就绪后将自动运行工作流，完成后同步云盘并释放",
      "等待 G4 就绪后将自动运行工作流（完成后保留 GPU）",
      "GPU 已就绪，正在自动挂载 Google 云盘…",
      "正在上传本地素材 (1/3)：model.png",
      "正在上传音视频素材：demo.wav",
      "正在提交工作流到远端 GPU…",
      "GPU 已就绪，但未能自动挂载 Google 云盘（可能需要先完成云盘免弹窗配置或浏览器授权），已保留当前 GPU 实例并暂停自动运行",
    ];
    for (const locale of ["en-US", "zh-TW", "zh-HK", "ja-JP", "ko-KR"] as const) {
      for (const sample of samples) {
        const translated = translateColabOneBackendText(sample, locale);
        expect(translated).not.toBe(sample);
        expect(translated.length).toBeGreaterThan(0);
      }
    }
  });
});
