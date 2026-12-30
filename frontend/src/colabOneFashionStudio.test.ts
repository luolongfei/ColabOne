import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createRenderer,
  h,
  nextTick,
  reactive,
  ssrContextKey,
  type Component,
} from "vue";
import ColabOneAIProviderModal from "./ColabOneAIProviderModal.vue";
import ColabOneFashionModelStudio from "./ColabOneFashionModelStudio.vue";
import { colabOneScrollBannerIntoView } from "./colabOneScrollBanner";

const mocks = vi.hoisted(() => ({ command: vi.fn(), web: false, share: false }));
vi.mock("./api", () => ({
  colabOneCommand: mocks.command,
  isColabOneWebRuntime: () => mocks.web,
  isColabOneWorkflowShareActive: () => mocks.share,
}));
vi.mock("./i18n", async () => {
  const { ref } = await import("vue");
  return {
    t: (key: string) => key,
    tb: (text: string) => text,
    colabOneLocaleCode: ref("en-US"),
  };
});
vi.mock("./ColabOneSecretInput.vue", () => ({ default: {} }));
vi.mock("./ColabOneWizardStepper.vue", () => ({ default: {} }));
vi.mock("ant-design-vue", () => ({
  Alert: {},
  Button: {},
  Checkbox: {},
  Drawer: {},
  Input: {},
  Modal: {},
  Popconfirm: {},
  Progress: {},
  Select: {},
  SelectOption: {},
  Tag: {},
}));
vi.mock("@phosphor-icons/vue", () =>
  new Proxy(
    {},
    {
      get: () => ({}),
    },
  ),
);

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
const cleanup: (() => void)[] = [];

function mountState(
  component: Component,
  initialProps: Record<string, unknown>,
) {
  const props = reactive(initialProps);
  const bareComponent = { ...component, render: () => null };
  const app = renderer.createApp({ render: () => h(bareComponent, props) });
  app.provide(ssrContextKey, { modules: new Set() });
  app.mount({});
  cleanup.push(() => app.unmount());
  const state = (app as any)._instance.subTree.component.setupState;
  return { state, props };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function providerState() {
  return Object.fromEntries(
    ["openai", "volcengine"].map((provider_id) => [
      provider_id,
      {
        provider_id,
        configured: true,
        prompt_ready: true,
        image_ready: true,
        base_url: `https://${provider_id}.example/v1`,
        text_model: "text-model",
        image_model: "image-model",
        has_api_key: true,
        masked_api_key: "***",
      },
    ]),
  );
}

const heroA = {
  id: "a",
  role: "front",
  filename: "a.png",
  mime: "image/png",
  data_url: "data:image/png;base64,YQ==",
};
const heroB = {
  ...heroA,
  id: "b",
  filename: "b.png",
  data_url: "data:image/png;base64,Yg==",
};
const sideA = { ...heroA, id: "side", role: "side" };

beforeEach(() => {
  mocks.web = false;
  mocks.command.mockReset();
  mocks.command.mockResolvedValue({ models: [], providers: providerState() });
});
afterEach(() => {
  for (const dispose of cleanup.splice(0)) dispose();
});

describe("AI provider form lifecycle", () => {
  it("does not overwrite edits made while the saved profile loads", async () => {
    const request = deferred<any>();
    mocks.command.mockReturnValueOnce(request.promise);
    const { state } = mountState(ColabOneAIProviderModal, {
      open: true,
      providers: providerState(),
    });
    state.openaiKey = "new-secret";
    state.openaiBaseURL = "https://edited.example/v1";
    request.resolve({ providers: providerState() });
    await nextTick();
    expect(state.openaiKey).toBe("new-secret");
    expect(state.openaiBaseURL).toBe("https://edited.example/v1");
  });

  it("preserves the other provider draft when saving and clears unsaved secrets on close", async () => {
    const events: Array<[string, ...unknown[]]> = [];
    const { state, props } = mountState(ColabOneAIProviderModal, {
      open: true,
      providers: providerState(),
      "onUpdate:open": (v: unknown) => events.push(["update:open", v]),
      onNotify: (msg: unknown, kind: unknown) =>
        events.push(["notify", msg, kind]),
    });
    await nextTick();
    state.openaiKey = "openai-draft";
    state.volcKey = "volc-draft";
    state.activeTab = "openai";
    await state.handleSave();
    expect(state.openaiKey).toBe("");
    expect(state.volcKey).toBe("volc-draft");
    expect(events).toContainEqual(["update:open", false]);
    expect(events).toContainEqual([
      "notify",
      "comfy.aiProviderSavedSuccess",
      "success",
    ]);
    props.open = false;
    await nextTick();
    expect(state.volcKey).toBe("");
  });

  it("defaults OpenAI text model to gpt-6.3-astra and switches non-preset models into custom input mode", async () => {
    mocks.command.mockResolvedValueOnce({ providers: null });
    const { state } = mountState(ColabOneAIProviderModal, {
      open: true,
      providers: null,
    });
    await nextTick();
    expect(state.COLABONE_OPENAI_TEXT_MODEL_OPTIONS).toEqual([
      "gpt-6.3-astra",
      "gpt-6.2-astra",
      "gpt-6.2-sol",
      "gpt-6.1-sol",
      "gpt-6-sol",
      "gpt-6-luna",
      "gpt-6.1-terra",
    ]);
    expect(state.openaiTextModelPreset).toBe("gpt-6.3-astra");
    expect(state.openaiTextModel).toBe("gpt-6.3-astra");
    expect(state.isOpenaiTextModelCustom).toBe(false);
    expect(state.openaiImageModelPreset).toBe("gpt-image-2");
    expect(state.COLABONE_OPENAI_IMAGE_MODEL_OPTIONS[0]).toBe("gpt-image-2");
    expect(state.COLABONE_OPENAI_IMAGE_MODEL_OPTIONS).toContain(
      "gpt-image-2.6-sunburst",
    );
    expect(state.COLABONE_OPENAI_IMAGE_MODEL_OPTIONS).toContain(
      "gpt-image-2.6-flare",
    );
    expect(state.volcImageModelPreset).toBe("doubao-seedream-5-5-261028");

    // Non-preset saved values hydrate into custom mode without losing data.
    const saved = providerState();
    saved.openai.text_model = "gpt-5-nano";
    saved.openai.image_model = "custom-image-v1";
    saved.volcengine.image_model = "ep-20261129-custom";
    state.hydrateFormFromSummary(saved);
    expect(state.isOpenaiTextModelCustom).toBe(true);
    expect(state.openaiTextModelCustom).toBe("gpt-5-nano");
    expect(state.openaiTextModel).toBe("gpt-5-nano");
    expect(state.isOpenaiImageModelCustom).toBe(true);
    expect(state.openaiImageModelCustom).toBe("custom-image-v1");
    expect(state.isVolcImageModelCustom).toBe(true);
    expect(state.volcImageModelCustom).toBe("ep-20261129-custom");
  });

  it("blocks saving when custom model mode is chosen with an empty custom input", async () => {
    const { state } = mountState(ColabOneAIProviderModal, {
      open: true,
      providers: providerState(),
    });
    await nextTick();
    mocks.command.mockClear();
    state.activeTab = "openai";
    state.openaiTextModelPreset = "__custom__";
    state.openaiTextModelCustom = "   ";
    await state.handleSave();
    expect(mocks.command).not.toHaveBeenCalled();
    expect(state.statusBanner?.tone).toBe("error");
    expect(state.statusBanner?.text).toBe("comfy.aiProviderCustomModelRequired");

    state.openaiTextModelCustom = "my-custom-llm";
    state.openaiImageModelPreset = "gpt-image-2.6-sunburst";
    mocks.command.mockResolvedValueOnce({ providers: providerState() });
    await state.handleSave();
    expect(mocks.command).toHaveBeenCalledWith(
      "ai.providers.save",
      expect.objectContaining({
        provider_id: "openai",
        text_model: "my-custom-llm",
        image_model: "gpt-image-2.6-sunburst",
      }),
    );
  });

  it("tests only saved profiles in the web console and blocks configuration writes", async () => {
    mocks.web = true;
    mocks.share = false;
    const { state } = mountState(ColabOneAIProviderModal, {
      open: true,
      providers: providerState(),
    });
    await nextTick();
    mocks.command.mockClear();
    mocks.command.mockResolvedValue({ ok: true });
    await state.handleTest();
    expect(mocks.command).toHaveBeenCalledWith("ai.providers.test", {
      provider_id: "volcengine",
    });
    await state.handleSave();
    await state.handleClear();
    expect(mocks.command).toHaveBeenCalledTimes(1);
  });

  it("allows guests in workflow share mode to save, test, and clear isolated external API configs", async () => {
    mocks.web = true;
    mocks.share = true;
    try {
      const { state } = mountState(ColabOneAIProviderModal, {
        open: true,
        providers: providerState(),
      });
      await nextTick();
      mocks.command.mockClear();
      mocks.command.mockResolvedValueOnce({ ok: true, latency_ms: 42 });
      await state.handleTest();
      expect(mocks.command).toHaveBeenCalledWith(
        "ai.providers.test",
        expect.objectContaining({
          provider_id: "volcengine",
          base_url: "https://volcengine.example/v1",
        }),
      );

      mocks.command.mockResolvedValueOnce({ providers: providerState() });
      await state.handleSave();
      expect(mocks.command).toHaveBeenCalledWith(
        "ai.providers.save",
        expect.objectContaining({ provider_id: "volcengine" }),
      );

      mocks.command.mockResolvedValueOnce({ providers: providerState() });
      await state.handleClear();
      expect(mocks.command).toHaveBeenCalledWith("ai.providers.clear", {
        provider_id: "volcengine",
      });
    } finally {
      mocks.share = false;
      mocks.web = false;
    }
  });

  it("allows host (desktop and web console) to toggle allow_share_host_ai_keys and rolls back on failure", async () => {
    mocks.web = true;
    mocks.share = false;
    try {
      const events: Array<[string, ...unknown[]]> = [];
      const { state } = mountState(ColabOneAIProviderModal, {
        open: true,
        providers: providerState(),
        allowShareHostKeys: false,
        "onShare-policy-updated": (v: boolean) =>
          events.push(["share-policy-updated", v]),
        onNotify: (msg: string, kind?: string) =>
          events.push(["notify", msg, kind]),
      });
      await nextTick();
      mocks.command.mockClear();
      mocks.command.mockResolvedValueOnce({ ok: true });
      await state.handleToggleAllowShareHostKeys(true);
      expect(mocks.command).toHaveBeenCalledWith("settings.save", {
        allow_share_host_ai_keys: true,
      });
      expect(state.localAllowShareHostKeys).toBe(true);
      expect(events).toContainEqual(["share-policy-updated", true]);

      mocks.command.mockRejectedValueOnce(new Error("permission denied"));
      await state.handleToggleAllowShareHostKeys(false);
      expect(state.localAllowShareHostKeys).toBe(true);
      expect(state.statusBanner?.tone).toBe("error");
    } finally {
      mocks.web = false;
    }
  });

  it("protects host-shared keys in guest mode: disables clear and tests saved host profile without sending custom URL", async () => {
    mocks.web = true;
    mocks.share = true;
    try {
      const hostSharedState = {
        openai: {
          provider_id: "openai" as const,
          configured: true,
          prompt_ready: true,
          image_ready: true,
          base_url: "https://api.openai.com/v1",
          text_model: "gpt-6-luna",
          image_model: "gpt-image-2.6-sunburst",
          has_api_key: false,
          masked_api_key: "",
          using_host_key: true,
          host_key_available: true,
        },
        volcengine: {
          provider_id: "volcengine" as const,
          configured: true,
          prompt_ready: false,
          image_ready: true,
          base_url: "https://ark.cn-beijing.volces.com/api/v3",
          text_model: "",
          image_model: "doubao-seedream-5-5-261028",
          has_api_key: false,
          masked_api_key: "",
          using_host_key: true,
          host_key_available: true,
        },
      };
      mocks.command.mockResolvedValueOnce({ ok: true, providers: hostSharedState });
      const { state } = mountState(ColabOneAIProviderModal, {
        open: true,
        providers: hostSharedState,
      });
      await nextTick();
      mocks.command.mockClear();

      expect(state.activeUsingHostKey).toBe(true);
      expect(state.canClearActiveProvider).toBe(false);

      // Programmatic handleClear MUST be blocked when guest owns no personal key.
      await state.handleClear();
      expect(mocks.command).not.toHaveBeenCalled();

      // Even if guest alters base_url while key input is empty, handleTest sends ONLY { provider_id }.
      state.volcBaseURL = "https://attacker.example/v1";
      mocks.command.mockResolvedValueOnce({ ok: true, latency_ms: 19 });
      await state.handleTest();
      expect(mocks.command).toHaveBeenCalledWith("ai.providers.test", {
        provider_id: "volcengine",
      });
    } finally {
      mocks.share = false;
      mocks.web = false;
    }
  });
});

describe("fashion model generation lifecycle", () => {
  function studio(extra: Record<string, unknown> = {}) {
    return mountState(ColabOneFashionModelStudio, {
      open: true,
      gpuReady: true,
      providers: providerState(),
      ...extra,
    });
  }

  it("preserves per-hero turnaround views when switching anchors and saves hero provenance metadata", async () => {
    const { state } = studio();
    await nextTick();
    const heroAWithMeta = {
      ...heroA,
      engineId: "colab_qwen21",
      audience: "adult_female",
      promptZh: "初版中文描述",
      promptEn: "initial english prompt",
    };
    const heroBWithMeta = {
      ...heroB,
      engineId: "api_volcengine",
      audience: "kids_young",
      promptZh: "第二版中文描述",
      promptEn: "second english prompt",
    };
    state.heroCandidates = [heroAWithMeta, heroBWithMeta];
    state.selectedHeroId = "a";
    state.generatedViews = [sideA];

    // Switching to hero B shows hero B's empty views (not hero A's views).
    state.selectHero("b");
    expect(state.generatedViews).toEqual([]);
    expect(state.allCurrentViewsForApply.map((v: any) => v.data_url)).toEqual([
      heroB.data_url,
    ]);

    // Switching back to hero A restores hero A's cached turnaround views intact.
    state.selectHero("a");
    expect(state.generatedViews).toEqual([sideA]);

    // Even if form prompt/engine changed for a newer batch, saving hero A persists hero A's provenance.
    state.selectedEngine = "api_openai";
    state.promptZh = "改动后的草稿描述";
    state.promptEn = "changed draft prompt";
    mocks.command.mockClear();
    mocks.command.mockResolvedValueOnce({ model: { id: "saved-a" } });
    mocks.command.mockResolvedValueOnce({ models: [] });
    await state.handleSaveToLibrary();
    expect(mocks.command).toHaveBeenCalledWith(
      "fashion.models.save",
      expect.objectContaining({
        audience: "adult_female",
        engine: "colab_qwen21",
        prompt_zh: "初版中文描述",
        prompt_en: "initial english prompt",
      }),
    );

    // Removing hero A cleans up its cached views.
    state.removeHeroCandidate("a");
    expect(state.generatedViews).toEqual([]);
  });

  it("retains the previous model after an empty generation response or failure", async () => {
    const { state } = studio();
    await nextTick();
    state.heroCandidates = [heroA];
    state.generatedViews = [sideA];
    state.promptZh = "A model";
    mocks.command.mockResolvedValueOnce({ candidates: [] });
    await state.handleGenerateHero();
    expect(state.heroCandidates).toEqual([heroA]);
    expect(state.generatedViews).toEqual([sideA]);
    expect(state.feedback.tone).toBe("error");
    mocks.command.mockRejectedValueOnce(new Error("offline"));
    await state.handleGenerateHero();
    expect(state.generatedViews).toEqual([sideA]);
  });

  it("serializes generation, angle regeneration, save, and anchor selection", async () => {
    const { state } = studio();
    await nextTick();
    state.heroCandidates = [heroA, heroB];
    state.selectedHeroId = "a";
    state.generatedViews = [sideA];
    const request = deferred<any>();
    mocks.command.mockClear();
    mocks.command.mockReturnValueOnce(request.promise);
    const pending = state.handleGenerateViews("side");
    state.selectHero("b");
    await state.handleGenerateHero();
    await state.handleGenerateViews("back");
    await state.handleSaveToLibrary();
    expect(state.selectedHeroId).toBe("a");
    expect(mocks.command).toHaveBeenCalledTimes(1);
    request.resolve({ views: [sideA] });
    await pending;
  });

  it("keeps newer prompt edits when an earlier expansion completes", async () => {
    const { state } = studio();
    await nextTick();
    state.promptZh = "Old persona";
    const request = deferred<any>();
    mocks.command.mockReturnValueOnce(request.promise);
    const pending = state.handleAIExpandPrompt();
    state.onUserEditPromptZh("New persona");
    request.resolve({
      summary_zh: "Old expanded",
      prompt_en: "Old English",
      view_prompts: { side: "old" },
    });
    await pending;
    expect(state.promptZh).toBe("New persona");
    expect(state.promptEn).toBe("");
    expect(state.viewPrompts).toEqual({});
  });

  it("does not apply a library load after the modal closes", async () => {
    const onApply = vi.fn();
    const { state, props } = studio({ "onApply-views": onApply });
    await nextTick();
    const request = deferred<any>();
    mocks.command.mockReturnValueOnce(request.promise);
    const pending = state.handleApplyLibraryModel({
      id: "saved",
      views: [heroA],
    });
    props.open = false;
    await nextTick();
    request.resolve(heroA);
    await pending;
    expect(onApply).not.toHaveBeenCalled();
  });

  it("does not silently replace model slots with a partially loaded library model", async () => {
    const onApply = vi.fn();
    const { state } = studio({ "onApply-views": onApply });
    await nextTick();
    mocks.command.mockResolvedValueOnce(heroA).mockResolvedValueOnce({});
    await state.handleApplyLibraryModel({ id: "saved", views: [heroA, sideA] });
    expect(onApply).not.toHaveBeenCalled();
    expect(state.feedback.tone).toBe("error");
  });

  it("keeps existing views when the server returns an incomplete set", async () => {
    const { state } = studio();
    await nextTick();
    state.heroCandidates = [heroA];
    state.generatedViews = [sideA];
    state.targetViews = ["side", "back"];
    mocks.command.mockResolvedValueOnce({ views: [sideA] });
    await state.handleGenerateViews();
    expect(state.generatedViews).toEqual([sideA]);
    expect(state.feedback.tone).toBe("error");
  });

  it("uses prompt readiness independently from image-model readiness", async () => {
    const providers = providerState();
    providers.openai.image_ready = false;
    const { state } = studio({ providers });
    await nextTick();
    state.promptZh = "A model";
    mocks.command.mockResolvedValueOnce({ prompt_en: "Expanded model" });
    await state.handleAIExpandPrompt();
    expect(state.promptEn).toBe("Expanded model");
    state.onUserEditPromptEn("Edited model");
    expect(state.viewPrompts).toEqual({});
  });

  it("keeps original prompt intact when AI expands into Chinese and exposes live deployment progress", async () => {
    const { state, props } = studio({
      activeGenTask: {
        id: "t-gen",
        kind: "comfyui_fashion_model_gen",
        model_id: "colab_qwen21",
        state: "running",
        progress: 0.42,
        message: "正在下载模型权重 qwen_image_2.1_bf16.safetensors...",
        error: "",
        download: {
          downloaded_bytes: 5 * 1024 * 1024 * 1024,
          total_bytes: 10 * 1024 * 1024 * 1024,
          speed_bps: 120 * 1024 * 1024,
          eta_seconds: 42,
          elapsed_seconds: 20,
          resumed_bytes: 0,
          threads: 4,
          connections: 4,
          phase: "downloading",
          filename: "qwen_image_2.1_bf16.safetensors",
          file_index: 1,
          file_count: 3,
        },
        logs: [
          { seq: 1, time: 1, message: "检查显存完成（48 GiB）", level: "info" },
          { seq: 2, time: 2, message: "开始下载 BF16 权重", level: "info" },
        ],
      },
    });
    await nextTick();
    expect(state.showGenProgress).toBe(true);
    expect(state.creationBusy).toBe(true);
    expect(state.genProgressPercent).toBe(42);
    expect(state.genProgressMessage).toContain("qwen_image_2.1_bf16");
    expect(state.genDownloadSummary?.filename).toBe(
      "qwen_image_2.1_bf16.safetensors",
    );
    expect(state.genDownloadSummary?.fileCounter).toBe("1/3");
    expect(state.genRecentLogs).toHaveLength(2);

    // Elapsed timer must advance smoothly even when activeGenTask supplies elapsed_seconds.
    props.activeGenTask = {
      id: "t-gen-api",
      kind: "comfyui_fashion_model_gen",
      model_id: "api_openai",
      state: "running",
      progress: 0.2,
      elapsed_seconds: 10,
      message: "",
      error: "",
      local_api: true,
    };
    await nextTick();
    // Message init fallback must follow activeGenTask.model_id rather than local selectedEngine.
    expect(state.genProgressMessage).toBe("comfy.fashionModelProgressApiInit");
    state.genNowMs = state.genTaskSnapshotAtMs;
    await nextTick();
    expect(state.genElapsedText).toBe("common.secondsShort");
    state.genNowMs = state.genTaskSnapshotAtMs + 65000;
    await nextTick();
    expect(state.genElapsedText).toBe("common.minutesSeconds");

    // A duplicate generate click while activeGenTask is running must be blocked.
    mocks.command.mockClear();
    state.promptZh = "4岁江南清甜小女童，双麻花辫";
    await state.handleGenerateHero();
    expect(mocks.command).not.toHaveBeenCalled();

    props.activeGenTask = null;
    await nextTick();
    // Empty expansion response must report an error instead of false success.
    mocks.command.mockResolvedValueOnce({ ok: true });
    await state.handleAIExpandPrompt();
    expect(state.feedback?.tone).toBe("error");
    expect(state.promptEn).toBe("");

    mocks.command.mockResolvedValueOnce({
      summary_zh: "4岁江南甜美双麻花辫女童",
      prompt_zh: "四岁江南清甜小女童全身正面棚拍定妆照，纯浅灰修身纯棉打底套装",
      view_prompts: { side: "四十五度微侧全身中文棚拍定妆照" },
    });
    await state.handleAIExpandPrompt();
    expect(state.promptZh).toBe("4岁江南清甜小女童，双麻花辫");
    expect(state.promptEn).toBe(
      "四岁江南清甜小女童全身正面棚拍定妆照，纯浅灰修身纯棉打底套装",
    );
    expect(state.modelName).toBe("4岁江南甜美双麻花辫女童");
    state.clearExpandedPrompt();
    expect(state.promptEn).toBe("");
    expect(state.promptZh).toBe("4岁江南清甜小女童，双麻花辫");
  });

  it("does not resurrect deleted records from an older library refresh", async () => {
    const { state } = studio();
    await nextTick();
    const model = { id: "saved", name: "Saved model", views: [] };
    state.libraryModels = [model];
    const request = deferred<any>();
    mocks.command.mockReturnValueOnce(request.promise);
    const pending = state.loadLibrary();
    mocks.command.mockResolvedValueOnce({ ok: true });
    await state.handleDeleteLibraryModel(model);
    request.resolve({ models: [model] });
    await pending;
    expect(state.libraryModels).toEqual([]);
  });

  it("guides creation through 2 top wizard steps, rolling 20-card pool, directional inspiration, and slide-over library drawer", async () => {
    const { state } = studio({ initialTab: "library" });
    await nextTick();
    expect(state.libraryDrawerOpen).toBe(true);
    expect(state.activeTab).toBe("library");
    expect(state.wizardSteps.map((s: any) => s.id)).toEqual([
      "hero",
      "views",
    ]);
    expect(state.wizardSteps[1].optional).toBe(true);

    state.closeLibraryDrawer();
    await nextTick();
    expect(state.libraryDrawerOpen).toBe(false);
    expect(state.activeTab).toBe("create");
    expect(state.activeStepId).toBe("hero");

    // Empty prompt when triggering generate stays on Step 1 (hero) with a warning.
    state.goToStep("views");
    await state.handleGenerateHero();
    expect(state.activeStepId).toBe("hero");
    expect(state.feedback?.tone).toBe("warning");

    // Directional inspiration modal sends style + user_input constraints to AI chips command.
    state.openInspirationModal();
    expect(state.inspirationModalOpen).toBe(true);
    state.dirStyle = "korean";
    state.dirVibe = "cool";
    state.dirKeywords = "黑长直";
    await nextTick();
    expect(state.activeDirectionCount).toBe(3);
    mocks.command.mockResolvedValueOnce({
      ok: true,
      chips: ["清冷韩系黑长直女装模特，穿极简纯白打底"],
    });
    await state.refreshAIChips();
    expect(mocks.command).toHaveBeenCalledWith(
      "ai.prompts.generate",
      expect.objectContaining({
        mode: "chips",
        domain: "model",
        style: expect.stringContaining("韩系"),
        user_input: expect.stringContaining("黑长直"),
      }),
    );
    state.applyChipToPrompt(state.currentChips[0], true);
    expect(state.inspirationModalOpen).toBe(false);
    expect(state.promptZh).toContain("黑长直");

    // First roll completes Step 1 (hero) and warns if fewer images return than requested.
    state.selectedEngine = "colab_qwen21";
    state.selectedAudience = "adult_female";
    state.promptEn = "扩写后的中文专业提示词";
    state.heroCount = 4;
    mocks.command.mockResolvedValueOnce({ candidates: [heroA, heroB] });
    await state.handleGenerateHero();
    expect(state.activeStepId).toBe("hero");
    expect(state.wizardSteps[0].done).toBe(true);
    expect(state.feedback?.tone).toBe("warning");
    expect(state.feedback?.text).toBe("comfy.fashionModelHeroPartialHint");
    const lockedId = state.selectedHeroId;
    expect(lockedId).toBe("a");
    state.generatedViews = [sideA];

    // Second roll appends to pool without clobbering locked anchor or its generated views.
    state.selectedEngine = "api_volcengine";
    state.selectedAudience = "kids_young";
    await nextTick();
    state.promptZh = "5岁甜美童模";
    mocks.command.mockResolvedValueOnce({
      candidates: [{ ...heroA, id: "c", filename: "c.png" }],
    });
    await state.handleGenerateHero();
    expect(state.heroCandidates).toHaveLength(3);
    expect(state.heroCandidates[0].engineId).toBe("api_volcengine");
    expect(state.selectedHeroId).toBe(lockedId);
    expect(state.generatedViews).toEqual([sideA]);

    // Reusing settings from the older adult_female card restores promptZh, promptEn, audience, and engine intact.
    const olderCard = state.heroCandidates.find((c: any) => c.id === "a");
    state.reuseHeroCandidateSettings(olderCard);
    await nextTick();
    expect(state.selectedAudience).toBe("adult_female");
    expect(state.selectedEngine).toBe("colab_qwen21");
    expect(state.promptEn).toBe("扩写后的中文专业提示词");

    // Removing the locked anchor switches cleanly to another card; clearing pool empties all cards.
    state.removeHeroCandidate("a");
    expect(state.heroCandidates).toHaveLength(2);
    expect(state.selectedHeroId).not.toBe("a");

    state.goNextStep();
    expect(state.activeStepId).toBe("views");

    // Resetting draft returns to Step 1 (hero) and clears candidates/prompt.
    state.resetDraft();
    expect(state.activeStepId).toBe("hero");
    expect(state.heroCandidates).toEqual([]);
    expect(state.promptZh).toBe("");
  });
});

describe("modal alert banner auto-scroll", () => {
  function makeMockScrollable(opts: {
    containerTop: number;
    clientHeight: number;
    scrollHeight: number;
    scrollTop: number;
    bannerTopInContent: number;
    bannerHeight: number;
  }) {
    const scrollCalls: Array<{ top: number; behavior?: ScrollBehavior }> = [];
    const container: any = {
      clientHeight: opts.clientHeight,
      scrollHeight: opts.scrollHeight,
      scrollTop: opts.scrollTop,
      parentElement: null,
      getBoundingClientRect: () => ({
        top: opts.containerTop,
        bottom: opts.containerTop + opts.clientHeight,
      }),
      scrollTo: ({ top, behavior }: { top: number; behavior?: ScrollBehavior }) => {
        scrollCalls.push({ top, behavior });
        container.scrollTop = top;
      },
    };
    const banner: any = {
      parentElement: container,
      getBoundingClientRect: () => {
        const top = opts.containerTop + opts.bannerTopInContent - container.scrollTop;
        return { top, bottom: top + opts.bannerHeight };
      },
    };
    return { container, banner, scrollCalls };
  }

  it("scrolls up with a top gap when an error banner appears above the scrolled viewport", () => {
    const { container, banner, scrollCalls } = makeMockScrollable({
      containerTop: 100,
      clientHeight: 400,
      scrollHeight: 900,
      scrollTop: 320,
      bannerTopInContent: 56,
      bannerHeight: 44,
    });
    const scrolled = colabOneScrollBannerIntoView(banner, {
      topGapPx: 18,
      behavior: "smooth",
    });
    expect(scrolled).toBe(true);
    expect(scrollCalls).toEqual([{ top: 38, behavior: "smooth" }]);
    expect(container.scrollTop).toBe(38);
    expect(banner.getBoundingClientRect().top).toBe(118);
  });

  it("adds breathing room when the banner is clipped too close to the top edge", () => {
    const { container, banner } = makeMockScrollable({
      containerTop: 100,
      clientHeight: 400,
      scrollHeight: 900,
      scrollTop: 52,
      bannerTopInContent: 56,
      bannerHeight: 44,
    });
    const scrolled = colabOneScrollBannerIntoView(banner, {
      topGapPx: 18,
      behavior: "auto",
    });
    expect(scrolled).toBe(true);
    expect(container.scrollTop).toBe(38);
    expect(banner.getBoundingClientRect().top).toBe(118);
  });

  it("scrolls down when a bottom banner is below the fold without cutting off its top", () => {
    const { container, banner } = makeMockScrollable({
      containerTop: 100,
      clientHeight: 360,
      scrollHeight: 720,
      scrollTop: 0,
      bannerTopInContent: 420,
      bannerHeight: 48,
    });
    const scrolled = colabOneScrollBannerIntoView(banner, {
      topGapPx: 18,
      bottomGapPx: 16,
      behavior: "auto",
    });
    expect(scrolled).toBe(true);
    expect(container.scrollTop).toBe(124);
    const rect = banner.getBoundingClientRect();
    expect(rect.top).toBeGreaterThanOrEqual(118);
    expect(rect.bottom).toBeLessThanOrEqual(100 + 360 - 16);
  });

  it("does not scroll when the banner is already comfortably visible", () => {
    const { banner, scrollCalls } = makeMockScrollable({
      containerTop: 100,
      clientHeight: 400,
      scrollHeight: 900,
      scrollTop: 0,
      bannerTopInContent: 56,
      bannerHeight: 44,
    });
    const scrolled = colabOneScrollBannerIntoView(banner, {
      topGapPx: 18,
      bottomGapPx: 16,
      behavior: "auto",
    });
    expect(scrolled).toBe(false);
    expect(scrollCalls).toEqual([]);
  });

  it("ignores hidden zero-sized banners without scrolling", () => {
    const { container, scrollCalls } = makeMockScrollable({
      containerTop: 100,
      clientHeight: 400,
      scrollHeight: 900,
      scrollTop: 260,
      bannerTopInContent: 56,
      bannerHeight: 44,
    });
    const hiddenBanner: any = {
      parentElement: container,
      getBoundingClientRect: () => ({ top: 0, bottom: 0, width: 0, height: 0 }),
    };
    expect(colabOneScrollBannerIntoView(hiddenBanner)).toBe(false);
    expect(scrollCalls).toEqual([]);
    expect(container.scrollTop).toBe(260);
  });
});
