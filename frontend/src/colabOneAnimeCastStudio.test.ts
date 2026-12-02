import { describe, expect, it, vi } from "vitest";
import { createRenderer, h, nextTick, reactive, ssrContextKey, type Component } from "vue";
import ColabOneAnimeCastStudio from "./ColabOneAnimeCastStudio.vue";

vi.mock("ant-design-vue", () => ({
  Alert: {},
  Button: {},
  Checkbox: {},
  Drawer: {},
  Input: Object.assign({}, { TextArea: {} }),
  Modal: {},
  Popconfirm: {},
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

vi.mock("./ColabOneAnimeImageEditModal.vue", () => ({ default: {} }));
vi.mock("./ColabOneAudioLibraryModal.vue", () => ({ default: {} }));
vi.mock("./ColabOneBrandIcon.vue", () => ({ default: {} }));
vi.mock("./ColabOneHelpBadge.vue", () => ({ default: {} }));
vi.mock("./ColabOneImageLightboxModal.vue", () => ({ default: {} }));
vi.mock("./ColabOneWizardStepper.vue", () => ({ default: {} }));

vi.mock("./api", () => ({
  colabOneCommand: vi.fn(),
  colabOneDeleteAnimeCast: vi.fn(),
  colabOneGenerateAnimeCastViews: vi.fn(),
  colabOneGetAnimeCastImage: vi.fn().mockResolvedValue({
    data_url: "data:image/png;base64,iVBORw0KGgo=",
  }),
  colabOneGetAnimeCastVoiceAudio: vi.fn(),
  colabOneListAnimeCast: vi.fn().mockResolvedValue([]),
  colabOneSaveAnimeCast: vi.fn(),
  colabOneSnapshot: vi.fn(),
}));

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

function mountCastStudio(initialProps: Record<string, unknown> = {}) {
  const props = reactive({
    open: false,
    gpuReady: true,
    ttsEngines: [
      {
        id: "indextts2",
        name: "IndexTTS-2",
        voice_presets: [
          { id: "anime_zh_shonen", name: "凌炎", style: "热血少年" },
        ],
      },
    ],
    ...initialProps,
  });
  const bare: Component = { ...(ColabOneAnimeCastStudio as Component), render: () => null };
  const app = renderer.createApp({ render: () => h(bare, props) });
  app.provide(ssrContextKey, { modules: new Set() });
  app.mount({});
  const state = (app as any)._instance.subTree.component.setupState;
  return { state, props, unmount: () => app.unmount() };
}

describe("ColabOneAnimeCastStudio guided stepper workflow", () => {
  it("uses 4 steps for characters and 3 steps for scenes and props", async () => {
    const { state, unmount } = mountCastStudio();
    expect(state.wizardSteps.map((s: any) => s.id)).toEqual([
      "setup",
      "hero",
      "views",
      "voice",
    ]);
    expect(state.wizardSteps[2].optional).toBe(true);
    expect(state.activeStepId).toBe("setup");

    state.goToStep("voice");
    expect(state.activeStepId).toBe("voice");
    expect(state.isLastStep).toBe(true);

    state.resetDraft("scene");
    await nextTick();
    expect(state.wizardSteps.map((s: any) => s.id)).toEqual([
      "setup",
      "hero",
      "views",
    ]);
    expect(state.activeStepId).toBe("setup");

    state.goToStep("views");
    expect(state.isLastStep).toBe(true);

    // Even if currentStep were forced to "voice" while editing a prop, activeStepId stays valid.
    state.editCategory = "prop";
    state.currentStep = "voice";
    await nextTick();
    expect(state.wizardSteps.map((s: any) => s.id)).toEqual([
      "setup",
      "hero",
      "views",
    ]);
    expect(state.activeStepId).toBe("views");

    unmount();
  });

  it("tracks draft content for reset button and lands on views step when editing saved assets", async () => {
    const { state, unmount } = mountCastStudio();
    state.resetDraft("character");
    expect(state.editId).toBe("");
    expect(state.hasDraftContent).toBe(false);
    expect(state.canQuickSave).toBe(false);

    state.editName = "林渊";
    state.editPromptZh = "银发剑士，琥珀瞳";
    await nextTick();
    expect(state.hasDraftContent).toBe(true);
    expect(state.wizardSteps[0].done).toBe(true);

    // Locking a primary image enables quick-save on non-final steps and completes Step 2.
    state.editImages = [
      {
        id: "img1",
        role: "front",
        filename: "front.png",
        mime: "image/png",
        data_url: "data:image/png;base64,AAAA",
      },
    ];
    await nextTick();
    expect(state.wizardSteps[1].done).toBe(true);
    expect(state.canQuickSave).toBe(true);

    // Selecting an existing saved cast record defaults to the gallery/views step with all steps accessible.
    await state.selectCastItem({
      id: "cast_001",
      name: "苏晚",
      category: "character",
      style: "jp_cel",
      appearance_prompt_zh: "黑长直少女",
      images: [{ id: "v1", role: "front", filename: "v1.png" }],
    });
    expect(state.editId).toBe("cast_001");
    expect(state.activeStepId).toBe("views");
    expect(state.editImages.length).toBe(1);

    // Clicking contextual "new asset" resets back to Step 1 and clears editId.
    state.resetDraft("character");
    expect(state.editId).toBe("");
    expect(state.activeStepId).toBe("setup");
    expect(state.hasDraftContent).toBe(false);

    unmount();
  });

  it("guides the user to the missing step when saving without name or images", async () => {
    const { state, unmount } = mountCastStudio();
    state.resetDraft("character");
    state.goToStep("hero");

    // Missing name on non-final step OR final step jumps back to setup with warning feedback.
    const resNoName = await state.handleSaveAsset(false);
    expect(resNoName).toBeNull();
    expect(state.activeStepId).toBe("setup");
    expect(state.feedback?.tone).toBe("warning");

    state.goToStep("voice");
    const resNoNameFinal = await state.handleSaveAsset(false);
    expect(resNoNameFinal).toBeNull();
    expect(state.activeStepId).toBe("setup");
    expect(state.feedback?.tone).toBe("warning");

    // With name but no image, attempting save jumps to Step 2 (hero).
    state.editName = "白夜";
    state.goToStep("voice");
    const resNoImg = await state.handleSaveAsset(false);
    expect(resNoImg).toBeNull();
    expect(state.activeStepId).toBe("hero");
    expect(state.feedback?.tone).toBe("warning");

    unmount();
  });

  it("opens saved library drawer without clobbering an active draft and loads selected assets cleanly", async () => {
    const { state, unmount } = mountCastStudio({ open: true });
    state.resetDraft("character");
    state.editName = "未保存主角";
    state.editPromptZh = "银发剑士";
    await nextTick();

    // Opening drawer and browsing Scene tab keeps the in-progress Character draft intact.
    state.openLibraryDrawer();
    expect(state.libraryDrawerOpen).toBe(true);
    expect(state.drawerCategory).toBe("character");

    state.drawerCategory = "scene";
    await nextTick();
    expect(state.editCategory).toBe("character");
    expect(state.editName).toBe("未保存主角");

    // Selecting a saved scene from the drawer switches category cleanly, closes drawer, and lands on views step.
    await state.selectCastItemFromDrawer({
      id: "scene_01",
      name: "樱花天台",
      category: "scene",
      style: "jp_cel",
      appearance_prompt_zh: "黄昏樱花校园天台",
      images: [{ id: "s1", role: "scene_wide", filename: "s1.png" }],
    });
    expect(state.libraryDrawerOpen).toBe(false);
    expect(state.activeCategory).toBe("scene");
    expect(state.editId).toBe("scene_01");
    expect(state.activeStepId).toBe("views");

    // Starting a new character from the drawer switches category cleanly without the watcher reverting to a saved asset.
    state.castItems = [
      {
        id: "char_01",
        name: "已存角色",
        category: "character",
        style: "jp_cel",
        images: [{ id: "c1", role: "front", filename: "c1.png" }],
      },
    ];
    state.startNewAssetFromDrawer("character");
    await nextTick();
    expect(state.activeCategory).toBe("character");
    expect(state.editId).toBe("");
    expect(state.activeStepId).toBe("setup");

    unmount();
  });
});
