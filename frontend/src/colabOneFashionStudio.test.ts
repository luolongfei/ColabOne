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

const mocks = vi.hoisted(() => ({ command: vi.fn(), web: false }));
vi.mock("./api", () => ({
  colabOneCommand: mocks.command,
  isColabOneWebRuntime: () => mocks.web,
}));
vi.mock("./i18n", async () => {
  const { ref } = await import("vue");
  return { t: (key: string) => key, colabOneLocaleCode: ref("en-US") };
});
vi.mock("./ColabOneSecretInput.vue", () => ({ default: {} }));
vi.mock("ant-design-vue", () => ({
  Alert: {},
  Button: {},
  Checkbox: {},
  Input: {},
  Modal: {},
  Select: {},
  SelectOption: {},
  Tag: {},
}));
vi.mock("@phosphor-icons/vue", () =>
  Object.fromEntries(
    [
      "PhCheckCircle",
      "PhCloudCheck",
      "PhKey",
      "PhPlugsConnected",
      "PhShieldCheck",
      "PhSparkle",
      "PhSpinnerGap",
      "PhTrash",
      "PhArrowsClockwise",
      "PhCheck",
      "PhCloudArrowUp",
      "PhFloppyDisk",
      "PhFolderUser",
      "PhMagicWand",
      "PhShuffle",
      "PhUserFocus",
    ].map((name) => [name, {}]),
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
    const { state, props } = mountState(ColabOneAIProviderModal, {
      open: true,
      providers: providerState(),
    });
    await nextTick();
    state.openaiKey = "openai-draft";
    state.volcKey = "volc-draft";
    state.activeTab = "openai";
    await state.handleSave();
    expect(state.openaiKey).toBe("");
    expect(state.volcKey).toBe("volc-draft");
    props.open = false;
    await nextTick();
    expect(state.volcKey).toBe("");
  });

  it("tests only saved profiles in the web console and blocks configuration writes", async () => {
    mocks.web = true;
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

  it("invalidates old angles when selecting a different identity anchor", async () => {
    const { state } = studio();
    await nextTick();
    state.heroCandidates = [heroA, heroB];
    state.selectedHeroId = "a";
    state.generatedViews = [sideA];
    state.selectHero("b");
    expect(state.generatedViews).toEqual([]);
    expect(state.allCurrentViewsForApply.map((v: any) => v.data_url)).toEqual([
      heroB.data_url,
    ]);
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
});
