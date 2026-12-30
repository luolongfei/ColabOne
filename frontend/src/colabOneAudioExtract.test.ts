import { describe, expect, it, vi } from "vitest";
import {
  createRenderer,
  h,
  nextTick,
  reactive,
  ssrContextKey,
  type Component,
} from "vue";
import ColabOneAudioExtractStudio from "./ColabOneAudioExtractStudio.vue";
import {
  dataUrlToColabOneAudioFile,
  extractColabOneAudioStemsFromOutputs,
  formatColabOneMediaTime,
  inferAudioLibraryCategoryForField,
  normalizeColabOneCanvasBox,
  normalizeColabOneCanvasPoint,
  serializeColabOneVisualPrompt,
  validateColabOneClipRange,
} from "./colabOneAudioExtract";
import type { WorkflowOutput } from "./types";

vi.mock("ant-design-vue", () => ({
  Alert: {},
  Button: {},
  Input: {},
  InputNumber: {},
  Popover: {},
  Progress: {},
  Select: {},
  SelectOption: {},
  Switch: {},
  Tag: {},
  Textarea: {},
}));
vi.mock("@phosphor-icons/vue", () =>
  new Proxy(
    {},
    {
      get: () => ({}),
    },
  ),
);
vi.mock("./ColabOneWizardStepper.vue", () => ({ default: {} }));
vi.mock("./api", () => ({
  colabOneApplyAudioToAnimeCast: vi.fn(),
  colabOneAudioExtractCapabilities: vi.fn().mockResolvedValue(null),
  colabOneAudioExtractProbe: vi.fn(),
  colabOneAudioExtractSam3Preview: vi.fn(),
  colabOneClearAudioExtractCache: vi.fn(),
  colabOneGetAudioExtractCacheStatus: vi.fn(),
  colabOneImportOutputToAudioLibrary: vi.fn(),
  colabOneListAnimeCast: vi.fn().mockResolvedValue([]),
  colabOneUpdateAudioLibrary: vi.fn(),
  colabOneUploadAudioExtractMedia: vi.fn(),
}));

describe("colabOneAudioExtract helpers", () => {
  it("formats media durations accurately", () => {
    expect(formatColabOneMediaTime(0)).toBe("00:00.0");
    expect(formatColabOneMediaTime(65.4)).toBe("01:05.4");
    expect(formatColabOneMediaTime(3661)).toBe("1:01:01");
  });

  it("normalizes canvas points and drag boxes inside [0, 1]", () => {
    const rect = { left: 100, top: 50, width: 400, height: 200 };
    expect(normalizeColabOneCanvasPoint(300, 150, rect, 1)).toEqual({
      x: 0.5,
      y: 0.5,
      label: 1,
    });
    expect(normalizeColabOneCanvasPoint(50, 999, rect, 0)).toEqual({
      x: 0,
      y: 1,
      label: 0,
    });
    expect(
      normalizeColabOneCanvasBox({ x: 0.8, y: 0.6 }, { x: 0.2, y: 0.1 }),
    ).toEqual([0.2, 0.1, 0.8, 0.6]);
    expect(
      normalizeColabOneCanvasBox({ x: 0.2, y: 0.2 }, { x: 0.205, y: 0.205 }),
    ).toBeNull();
  });

  it("validates optional clip trim ranges with localized errors", () => {
    expect(validateColabOneClipRange(0, 0, 120).valid).toBe(true);
    expect(validateColabOneClipRange(10, 45, 120).valid).toBe(true);
    const endBeforeStart = validateColabOneClipRange(40, 20, 120);
    expect(endBeforeStart.valid).toBe(false);
    expect(endBeforeStart.error.trim().length).toBeGreaterThan(0);
    const startExceeds = validateColabOneClipRange(150, 0, 120);
    expect(startExceeds.valid).toBe(false);
    expect(startExceeds.error.trim().length).toBeGreaterThan(0);
    expect(endBeforeStart.error).not.toBe(startExceeds.error);
  });

  it("serializes visual prompts and infers audio library field categories", () => {
    expect(
      serializeColabOneVisualPrompt({ mode: "none", frame_sec: 0, points: [] }),
    ).toBe("");
    const jsonStr = serializeColabOneVisualPrompt({
      mode: "sam3_canvas",
      frame_sec: 12.5,
      points: [{ x: 0.4, y: 0.5, label: 1 }],
      box: [0.2, 0.2, 0.6, 0.7],
      text_hint: "acoustic guitar",
    });
    const parsed = JSON.parse(jsonStr);
    expect(parsed.mode).toBe("sam3_canvas");
    expect(parsed.box).toEqual([0.2, 0.2, 0.6, 0.7]);

    expect(inferAudioLibraryCategoryForField("pipeline.voice_ref_audio")).toBe("voice_clone");
    expect(inferAudioLibraryCategoryForField("pipeline.target_ref_audio")).toBe("voice_clone");
    expect(inferAudioLibraryCategoryForField("pipeline.bgm_audio")).toBe("bgm");
    expect(inferAudioLibraryCategoryForField("pipeline.custom_sfx_audio")).toBe("sfx");
    expect(inferAudioLibraryCategoryForField("1.audio")).toBe("all");
  });

  it("extracts structured audio_extract_stem metadata from outputs and builds File from DataURL", () => {
    const outputs: WorkflowOutput[] = [
      {
        id: "out_001",
        workflow_id: "audio-extract-studio",
        workflow_name: "万能声音与角色干声提取",
        filename: "clip_speaker_01_golden.wav",
        extension: "wav",
        kind: "audio",
        mime: "audio/wav",
        size: 123456,
        elapsed: 12.5,
        created_at: 1700000000,
        task_id: "t1",
        run_config: {
          audio_extract_stem: {
            stem_key: "speaker_01_golden",
            label: "角色 1 黄金声纹切片（6.4s · 男声）",
            category: "voice_clone",
            gender: "male",
            language: "zh",
            emotion: "happy",
            ref_text: "欢迎来到新世界！",
            is_golden_clip: true,
            snr_db: 33.2,
          },
        } as unknown as WorkflowOutput["run_config"],
      },
    ];
    const stems = extractColabOneAudioStemsFromOutputs(outputs);
    expect(stems).toHaveLength(1);
    expect(stems[0].stem.is_golden_clip).toBe(true);
    expect(stems[0].stem.ref_text).toBe("欢迎来到新世界！");
    expect(stems[0].stem.snr_db).toBe(33.2);

    const f = dataUrlToColabOneAudioFile(
      "data:audio/wav;base64,UklGRg==",
      "voice_clip.wav",
    );
    expect(f.name).toBe("voice_clip.wav");
    expect(f.type).toBe("audio/wav");
    expect(f.size).toBe(4);
  });

  it("drives Audio Extract Studio through 3 audio steps or 4 video steps and jumps to results when stems arrive", async () => {
    const renderer = createRenderer<object, object>({
      patchProp() {},
      insert() {},
      remove() {},
      createElement: () => ({}),
      createText: () => ({}),
      createComment: () => ({}),
      setText() {},
      setElementText() {},
      parentNode: () => null,
      nextSibling: () => null,
    });
    const props = reactive<{
      fieldValues: Record<string, string | number | boolean | undefined>;
      outputs: WorkflowOutput[];
      getOutputPreviewSrc: (item: WorkflowOutput) => string;
      gpuReady: boolean;
      running: boolean;
    }>({
      fieldValues: {},
      outputs: [],
      getOutputPreviewSrc: () => "",
      gpuReady: true,
      running: false,
    });
    const bare: Component = {
      ...(ColabOneAudioExtractStudio as Component),
      render: () => null,
    };
    const app = renderer.createApp({ render: () => h(bare, props) });
    app.provide(ssrContextKey, { modules: new Set() });
    app.mount({});
    const state = (app as any)._instance.subTree.component.setupState;

    // Audio-only flow has 3 steps (no visual canvas step).
    expect(state.wizardSteps.map((s: any) => s.id)).toEqual([
      "media",
      "scene",
      "results",
    ]);
    expect(state.activeStepId).toBe("media");

    // Enabling a video source unlocks the optional 3rd "visual" step.
    state.localIsVideo = true;
    await nextTick();
    expect(state.wizardSteps.map((s: any) => s.id)).toEqual([
      "media",
      "scene",
      "visual",
      "results",
    ]);
    state.goToStep("visual");
    expect(state.activeStepId).toBe("visual");

    // Removing video cleanly falls back to a valid step.
    state.localIsVideo = false;
    await nextTick();
    expect(state.activeStepId).toBe("scene");

    // Receiving new extracted stem outputs automatically switches to "results".
    props.outputs = [
      {
        id: "out_stem_1",
        workflow_id: "audio-extract-studio",
        workflow_name: "Audio Extract",
        filename: "vocals.wav",
        extension: "wav",
        kind: "audio",
        mime: "audio/wav",
        size: 1024,
        elapsed: 5,
        created_at: 1700000001,
        task_id: "t2",
        run_config: {
          audio_extract_stem: {
            stem_key: "vocals",
            label: "主唱干声",
            category: "voice_clone",
            is_golden_clip: true,
          },
        } as unknown as WorkflowOutput["run_config"],
      },
    ];
    await nextTick();
    expect(state.activeStepId).toBe("results");

    // Returning to media and receiving a new run with the same stem count still jumps to results.
    state.goToStep("media");
    expect(state.activeStepId).toBe("media");
    const stem1 = props.outputs[0];
    const stem2 = {
      ...stem1,
      id: "out_stem_2",
      task_id: "t3",
    };
    props.outputs = [stem2, stem1];
    await nextTick();
    expect(state.activeStepId).toBe("results");

    // Returning to media and deleting an already-seen stem must NOT jump back to results.
    state.goToStep("media");
    expect(state.activeStepId).toBe("media");
    props.outputs = [stem1];
    await nextTick();
    expect(state.activeStepId).toBe("media");

    // reset() resets wizard back to media and clears local state.
    state.goToStep("scene");
    expect(state.activeStepId).toBe("scene");
    state.reset();
    await nextTick();
    expect(state.activeStepId).toBe("media");

    app.unmount();
  });
});
