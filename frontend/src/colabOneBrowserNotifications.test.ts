import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createColabOneBrowserNotificationManager,
  createColabOneBrowserNotifyTracker,
} from "./colabOneBrowserNotifications";

class MockBrowserNotification {
  static permission: NotificationPermission = "default";
  static requestPermission = vi.fn(
    async (): Promise<NotificationPermission> => MockBrowserNotification.permission,
  );
  static instances: MockBrowserNotification[] = [];

  title: string;
  options: NotificationOptions;
  onclick: ((this: Notification, ev: Event) => unknown) | null = null;
  closed = false;

  constructor(title: string, options: NotificationOptions = {}) {
    this.title = title;
    this.options = options;
    MockBrowserNotification.instances.push(this);
  }

  close() {
    this.closed = true;
  }
}

describe("colabOneBrowserNotifications", () => {
  const originalWindow = globalThis.window;
  const originalDocument = globalThis.document;
  const originalLocalStorage = globalThis.localStorage;
  let storageMap: Map<string, string>;

  beforeEach(() => {
    storageMap = new Map<string, string>();
    MockBrowserNotification.permission = "default";
    MockBrowserNotification.instances = [];
    MockBrowserNotification.requestPermission = vi.fn(async () => {
      MockBrowserNotification.permission = "granted";
      return "granted" as NotificationPermission;
    });

    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      writable: true,
      value: {
        getItem: (k: string) => storageMap.get(k) ?? null,
        setItem: (k: string, v: string) => {
          storageMap.set(k, v);
        },
        removeItem: (k: string) => {
          storageMap.delete(k);
        },
        clear: () => {
          storageMap.clear();
        },
      },
    });
    Object.defineProperty(globalThis, "document", {
      configurable: true,
      writable: true,
      value: {
        hidden: false,
        hasFocus: () => true,
      },
    });
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      writable: true,
      value: {
        isSecureContext: true,
        Notification: MockBrowserNotification,
        focus: vi.fn(),
      },
    });
  });

  afterEach(() => {
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      writable: true,
      value: originalWindow,
    });
    Object.defineProperty(globalThis, "document", {
      configurable: true,
      writable: true,
      value: originalDocument,
    });
    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      writable: true,
      value: originalLocalStorage,
    });
    vi.restoreAllMocks();
  });

  it("prompts on GPU start when default, respects userDisabled, and deduplicates notifications", async () => {
    const mgr = createColabOneBrowserNotificationManager(
      "colabone.test.browser_notify",
    );
    expect(mgr.permission.value).toBe("default");
    expect(mgr.isActive.value).toBe(false);

    // Prompt on first GPU start click
    const perm = await mgr.promptOnGpuStartIfNeeded();
    expect(perm).toBe("granted");
    expect(MockBrowserNotification.requestPermission).toHaveBeenCalledTimes(1);
    expect(mgr.isActive.value).toBe(true);

    // Sends notification and deduplicates same tag
    const clicked = vi.fn();
    expect(
      mgr.send({
        title: "L4 GPU Ready",
        body: "Ready",
        tag: "gpu-ready-1",
        onClick: clicked,
      }),
    ).toBe(true);
    expect(
      mgr.send({
        title: "L4 GPU Ready",
        body: "Ready",
        tag: "gpu-ready-1",
      }),
    ).toBe(false);
    expect(MockBrowserNotification.instances).toHaveLength(1);

    // Clicking notification invokes callback and closes notification
    MockBrowserNotification.instances[0].onclick?.call(
      MockBrowserNotification.instances[0] as unknown as Notification,
      {} as Event,
    );
    expect(clicked).toHaveBeenCalledTimes(1);
    expect(MockBrowserNotification.instances[0].closed).toBe(true);

    // Respects onlyWhenUnfocused toggle
    mgr.setOnlyWhenUnfocused(true);
    expect(mgr.send({ title: "Focused skip", tag: "focused-1" })).toBe(false);
    (globalThis.document as unknown as { hidden: boolean }).hidden = true;
    expect(mgr.send({ title: "Background send", tag: "bg-1" })).toBe(true);

    // Turning off prevents future prompts and sends
    await mgr.setEnabled(false);
    expect(mgr.isActive.value).toBe(false);
    expect(mgr.send({ title: "Should skip", tag: "skip-1" })).toBe(false);
    MockBrowserNotification.permission = "default";
    MockBrowserNotification.requestPermission.mockClear();
    await mgr.promptOnGpuStartIfNeeded();
    expect(MockBrowserNotification.requestPermission).not.toHaveBeenCalled();
  });

  it("reports insecure when running on non-HTTPS origin", () => {
    (globalThis.window as unknown as { isSecureContext: boolean }).isSecureContext =
      false;
    const mgr = createColabOneBrowserNotificationManager(
      "colabone.test.browser_notify.insecure",
    );
    expect(mgr.permission.value).toBe("insecure");
    expect(mgr.isSupported.value).toBe(false);
    expect(mgr.send({ title: "No", force: true })).toBe(false);
  });

  it("tracks GPU start success/failure, auto-release, and workflow task transitions without spamming initial state", () => {
    const tracker = createColabOneBrowserNotifyTracker();

    // Initial seed with an already-completed historical task emits nothing.
    expect(
      tracker.sync({
        loaded: true,
        scope: "share:abc",
        runtimeId: "",
        runtimeState: "stopped",
        gpuName: "L4",
        isStarting: false,
        isCancelling: false,
        errorMessage: "",
        tasks: [
          {
            id: "old-task",
            kind: "comfyui_run",
            model_id: "wf-old",
            state: "completed",
            progress: 100,
            message: "",
            error: "",
            workflow_name: "Old WF",
          },
        ],
        workflows: [],
        outputs: [],
        defaultWorkflowName: "Workflow",
      }),
    ).toEqual([]);

    // Start GPU -> Ready
    expect(
      tracker.sync({
        loaded: true,
        scope: "share:abc",
        runtimeId: "",
        runtimeState: "starting",
        gpuName: "L4",
        isStarting: true,
        isCancelling: false,
        errorMessage: "",
        tasks: [],
        workflows: [],
        outputs: [],
        defaultWorkflowName: "Workflow",
      }),
    ).toEqual([]);

    const readyEvents = tracker.sync({
      loaded: true,
      scope: "share:abc",
      runtimeId: "ep-1",
      runtimeState: "ready",
      gpuName: "L4",
      isStarting: false,
      isCancelling: false,
      errorMessage: "",
      tasks: [
        {
          id: "t-1",
          kind: "comfyui_run",
          model_id: "wf-1",
          state: "running",
          progress: 50,
          message: "",
          error: "",
          workflow_name: "Digital Human",
        },
      ],
      workflows: [],
      outputs: [],
      defaultWorkflowName: "Workflow",
    });
    expect(readyEvents).toHaveLength(1);
    expect(readyEvents[0]).toMatchObject({
      kind: "gpu_ready",
      gpuName: "L4",
      runtimeId: "ep-1",
    });

    // Workflow task completes -> task_completed
    const taskEvents = tracker.sync({
      loaded: true,
      scope: "share:abc",
      runtimeId: "ep-1",
      runtimeState: "ready",
      gpuName: "L4",
      isStarting: false,
      isCancelling: false,
      errorMessage: "",
      tasks: [
        {
          id: "t-1",
          kind: "comfyui_run",
          model_id: "wf-1",
          state: "completed",
          progress: 100,
          message: "",
          error: "",
          workflow_name: "Digital Human",
        },
      ],
      workflows: [],
      outputs: [
        {
          id: "out-1",
          task_id: "t-1",
          workflow_id: "wf-1",
          workflow_name: "Digital Human",
          filename: "a.mp4",
          extension: "mp4",
          mime: "video/mp4",
          kind: "video",
          size: 123,
          elapsed: 10,
          created_at: 1,
        },
      ],
      defaultWorkflowName: "Workflow",
    });
    expect(taskEvents).toHaveLength(1);
    expect(taskEvents[0]).toMatchObject({
      kind: "task_completed",
      taskId: "t-1",
      workflowName: "Digital Human",
      outputCount: 1,
    });

    // Manual GPU stop suppresses auto-released notification
    tracker.markManualGpuStop();
    expect(
      tracker.sync({
        loaded: true,
        scope: "share:abc",
        runtimeId: "",
        runtimeState: "stopped",
        gpuName: "",
        isStarting: false,
        isCancelling: false,
        errorMessage: "",
        tasks: [],
        workflows: [],
        outputs: [],
        defaultWorkflowName: "Workflow",
      }),
    ).toEqual([]);
  });

  it("emits gpu_released when transitioning through releasing -> stopped and suppresses gpu_failed on manual cancel", () => {
    const tracker = createColabOneBrowserNotifyTracker();
    const base = {
      loaded: true,
      scope: "share:rel",
      runtimeId: "ep-rel",
      runtimeState: "ready",
      gpuName: "T4",
      isStarting: false,
      isCancelling: false,
      errorMessage: "",
      tasks: [],
      workflows: [],
      outputs: [],
      defaultWorkflowName: "Workflow",
    };
    expect(tracker.sync(base)).toEqual([]);
    expect(tracker.sync({ ...base, runtimeState: "releasing" })).toEqual([]);
    const relEvents = tracker.sync({
      ...base,
      runtimeId: "",
      runtimeState: "stopped",
    });
    expect(relEvents).toHaveLength(1);
    expect(relEvents[0]).toMatchObject({
      kind: "gpu_released",
      runtimeId: "ep-rel",
    });

    // Starting -> manual cancel -> stopped must NOT emit gpu_failed
    expect(
      tracker.sync({
        ...base,
        runtimeId: "",
        runtimeState: "starting",
        isStarting: true,
      }),
    ).toEqual([]);
    tracker.markManualGpuCancel();
    expect(
      tracker.sync({
        ...base,
        runtimeId: "",
        runtimeState: "stopped",
        isStarting: false,
      }),
    ).toEqual([]);
  });
});
