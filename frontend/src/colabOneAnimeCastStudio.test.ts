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
  it("uses 3 steps for characters and 2 steps for scenes and props", async () => {
    const { state, unmount } = mountCastStudio();
    expect(state.wizardSteps.map((s: any) => s.id)).toEqual([
      "hero",
      "views",
      "voice",
    ]);
    expect(state.wizardSteps[1].optional).toBe(true);
    expect(state.activeStepId).toBe("hero");

    state.goToStep("voice");
    expect(state.activeStepId).toBe("voice");
    expect(state.isLastStep).toBe(true);

    state.resetDraft("scene");
    await nextTick();
    expect(state.wizardSteps.map((s: any) => s.id)).toEqual([
      "hero",
      "views",
    ]);
    expect(state.activeStepId).toBe("hero");

    state.goToStep("views");
    expect(state.isLastStep).toBe(true);

    // Even if currentStep were forced to "voice" while editing a prop, activeStepId stays valid.
    state.editCategory = "prop";
    state.currentStep = "voice";
    await nextTick();
    expect(state.wizardSteps.map((s: any) => s.id)).toEqual([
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

    // Locking a primary image enables quick-save on non-final steps and completes Step 1 (hero).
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
    expect(state.wizardSteps[0].done).toBe(true);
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

    // Clicking contextual "new asset" resets back to Step 1 (hero) and clears editId.
    state.resetDraft("character");
    expect(state.editId).toBe("");
    expect(state.activeStepId).toBe("hero");
    expect(state.hasDraftContent).toBe(false);

    unmount();
  });

  it("guides the user to Step 1 (hero) when saving without name or images", async () => {
    const { state, unmount } = mountCastStudio();
    state.resetDraft("character");
    state.goToStep("views");

    // Missing name on non-final step OR final step jumps back to hero with warning feedback.
    const resNoName = await state.handleSaveAsset(false);
    expect(resNoName).toBeNull();
    expect(state.activeStepId).toBe("hero");
    expect(state.feedback?.tone).toBe("warning");

    state.goToStep("voice");
    const resNoNameFinal = await state.handleSaveAsset(false);
    expect(resNoNameFinal).toBeNull();
    expect(state.activeStepId).toBe("hero");
    expect(state.feedback?.tone).toBe("warning");

    // With name but no image, attempting save jumps to Step 1 (hero).
    state.editName = "白夜";
    state.goToStep("voice");
    const resNoImg = await state.handleSaveAsset(false);
    expect(resNoImg).toBeNull();
    expect(state.activeStepId).toBe("hero");
    expect(state.feedback?.tone).toBe("warning");

    unmount();
  });

  it("appends rolling gacha batches up to 20 cards, preserves locked anchor, supports settings reuse and deletion", async () => {
    const api = await import("./api");
    const genMock = vi.mocked(api.colabOneGenerateAnimeCastViews);
    genMock.mockReset();

    const { state, unmount } = mountCastStudio({
      open: true,
      providers: {
        volcengine: { image_ready: true, prompt_ready: true },
        openai: { image_ready: true, prompt_ready: true },
      },
    });
    state.resetDraft("character");
    state.editPromptZh = "银发高马尾剑士";
    state.selectedEngine = "colab_qwen21";
    state.heroCount = 2;

    genMock.mockResolvedValueOnce({
      views: [
        { role: "front", filename: "b1_1.png", mime: "image/png", data_url: "data:image/png;base64,MQ==" },
        { role: "front", filename: "b1_2.png", mime: "image/png", data_url: "data:image/png;base64,Mg==" },
      ],
    });
    await state.handleGenerateHeroCandidates();
    expect(state.heroCandidates).toHaveLength(2);
    const firstPickedId = state.selectedHeroId;
    expect(firstPickedId).toBeTruthy();
    expect(state.heroCandidates[0].engineId).toBe("colab_qwen21");
    expect(state.heroCandidates[0].promptZh).toBe("银发高马尾剑士");

    // Switch prompt & engine and roll again: new batch prepends, locked anchor stays selected.
    state.editPromptZh = "黑长直赛博少女";
    state.selectedEngine = "api_volcengine";
    genMock.mockResolvedValueOnce({
      views: [
        { role: "front", filename: "b2_1.png", mime: "image/png", data_url: "data:image/png;base64,Mw==" },
        { role: "front", filename: "b2_2.png", mime: "image/png", data_url: "data:image/png;base64,NA==" },
      ],
    });
    await state.handleGenerateHeroCandidates();
    expect(state.heroCandidates).toHaveLength(4);
    expect(state.heroCandidates[0].engineId).toBe("api_volcengine");
    expect(state.selectedHeroId).toBe(firstPickedId);

    // Reusing settings from an older Qwen card restores prompt & engine back into the workbench.
    const olderQwenCard = state.heroCandidates.find((c: any) => c.engineId === "colab_qwen21");
    state.reuseHeroCandidateSettings(olderQwenCard);
    expect(state.editPromptZh).toBe("银发高马尾剑士");
    expect(state.selectedEngine).toBe("colab_qwen21");

    // Rolling past 20 cards caps pool at 20 while keeping the locked anchor pinned.
    for (let i = 0; i < 6; i++) {
      genMock.mockResolvedValueOnce({
        views: [
          { role: "front", filename: `x_${i}_1.png`, mime: "image/png", data_url: `data:image/png;base64,X${i}1` },
          { role: "front", filename: `x_${i}_2.png`, mime: "image/png", data_url: `data:image/png;base64,X${i}2` },
          { role: "front", filename: `x_${i}_3.png`, mime: "image/png", data_url: `data:image/png;base64,X${i}3` },
        ],
      });
      await state.handleGenerateHeroCandidates();
    }
    expect(state.heroCandidates).toHaveLength(20);
    expect(state.heroCandidates.some((c: any) => c.id === firstPickedId)).toBe(true);

    // Removing the locked anchor falls back to another candidate cleanly.
    state.removeHeroCandidate(firstPickedId);
    expect(state.heroCandidates).toHaveLength(19);
    expect(state.selectedHeroId).toBeTruthy();
    expect(state.selectedHeroId).not.toBe(firstPickedId);

    // Clearing pool empties candidates & removes pool-derived images.
    state.clearHeroCandidatePool();
    expect(state.heroCandidates).toHaveLength(0);
    expect(state.selectedHeroId).toBe("");

    unmount();
  });

  it("opens directional inspiration modal and passes selected directions to AI chips command", async () => {
    const api = await import("./api");
    const cmdMock = vi.mocked(api.colabOneCommand);
    cmdMock.mockReset();

    const { state, unmount } = mountCastStudio({
      open: true,
      providers: {
        openai: { image_ready: true, prompt_ready: true },
      },
    });
    state.resetDraft("character");
    state.openInspirationModal();
    expect(state.inspirationModalOpen).toBe(true);

    state.dirGenderAge = "girl";
    state.dirWorldTheme = "cyber";
    state.dirVibe = "aloof";
    state.dirKeywords = "银发、太刀";
    await nextTick();
    expect(state.activeDirectionCount).toBe(4);

    cmdMock.mockResolvedValueOnce({
      ok: true,
      chips: ["银发高马尾冷冽赛博少女，手握蓝光太刀"],
    });
    await state.refreshAIInspirations();
    expect(cmdMock).toHaveBeenCalledWith(
      "ai.prompts.generate",
      expect.objectContaining({
        mode: "chips",
        domain: "anime_character",
        user_input: expect.stringContaining("银发、太刀"),
      }),
    );

    state.applyInspirationChip(state.inspirationChips[0], true);
    expect(state.inspirationModalOpen).toBe(false);
    expect(state.editPromptZh).toContain("银发高马尾冷冽赛博少女");

    // Manual edit of promptZh clears stale AI-expanded promptEn and viewPrompts so next gacha roll uses new prompt.
    state.editPromptEn = "old english prompt";
    state.editViewPrompts = { side: "old side" };
    state.onUserEditPromptZh("红发热血少年，黑色战斗夹克");
    expect(state.editPromptZh).toBe("红发热血少年，黑色战斗夹克");
    expect(state.editPromptEn).toBe("");
    expect(state.editViewPrompts).toEqual({});

    // Switching category via resetDraft clears cross-category keywords.
    state.resetDraft("scene");
    expect(state.dirKeywords).toBe("");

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
    await state.startNewAssetFromDrawer("character");
    await nextTick();
    expect(state.activeCategory).toBe("character");
    expect(state.editId).toBe("");
    expect(state.activeStepId).toBe("hero");

    unmount();
  });

  it("guards async generation/duplication races with draftSessionGen, resets audition on play error, preserves hero pool after cover promotion, and confirms dirty switches", async () => {
    const api = await import("./api");
    const antd = await import("ant-design-vue");
    const genMock = vi.mocked(api.colabOneGenerateAnimeCastViews);
    const getImgMock = vi.mocked(api.colabOneGetAnimeCastImage);
    const cmdMock = vi.mocked(api.colabOneCommand);
    genMock.mockReset();
    getImgMock.mockReset();
    cmdMock.mockReset();

    const { state, unmount } = mountCastStudio({
      open: true,
      providers: {
        volcengine: { image_ready: true, prompt_ready: true },
        openai: { image_ready: true, prompt_ready: true },
      },
    });
    state.resetDraft("character");
    state.editPromptZh = "银发剑士";
    state.selectedEngine = "colab_qwen21";

    // 1. Stale hero generation after switching draft/category must NOT mutate the new draft.
    let resolveHero!: (v: unknown) => void;
    genMock.mockReturnValueOnce(
      new Promise((res) => {
        resolveHero = res;
      }) as any,
    );
    const pendingHero = state.handleGenerateHeroCandidates();
    state.resetDraft("scene");
    resolveHero({
      views: [{ role: "front", filename: "stale.png", mime: "image/png", data_url: "data:image/png;base64,STALE" }],
    });
    await pendingHero;
    expect(state.editCategory).toBe("scene");
    expect(state.heroCandidates).toHaveLength(0);
    expect(state.editImages).toHaveLength(0);

    // 2. duplicateCastItem must NOT overwrite item B if user switches to B while item A is hydrating.
    let resolveImgA!: (v: unknown) => void;
    getImgMock.mockReturnValueOnce(
      new Promise((res) => {
        resolveImgA = res;
      }) as any,
    );
    const pendingDup = state.duplicateCastItem({
      id: "item_a",
      name: "角色A",
      category: "character",
      style: "jp_cel",
      images: [{ id: "a1", role: "front", filename: "a1.png" }],
    });
    getImgMock.mockResolvedValueOnce({ data_url: "data:image/png;base64,BBB" });
    await state.selectCastItem({
      id: "item_b",
      name: "角色B",
      category: "character",
      style: "jp_cel",
      images: [{ id: "b1", role: "front", filename: "b1.png" }],
    });
    resolveImgA({ data_url: "data:image/png;base64,AAA" });
    await pendingDup;
    expect(state.editId).toBe("item_b");
    expect(state.editName).toBe("角色B");

    // 3. setAsPrimaryCover followed by single-view fine-tune must NOT overwrite unrelated selectedHero.
    state.resetDraft("character");
    state.heroCandidates = [
      { id: "hero_1", role: "front", filename: "h1.png", mime: "image/png", data_url: "data:image/png;base64,HERO1" },
    ];
    state.selectedHeroId = "hero_1";
    state.editImages = [
      { id: "hero_1", role: "front", filename: "h1.png", mime: "image/png", data_url: "data:image/png;base64,HERO1" },
      { id: "side_1", role: "side", filename: "s1.png", mime: "image/png", data_url: "data:image/png;base64,SIDE1" },
    ];
    state.setAsPrimaryCover(1);
    expect(state.editImages[0].id).toBe("side_1");
    state.openViewFineTune(0);
    state.handleApplyFineTunedImage("data:image/png;base64,SIDE1_EDITED");
    expect(state.editImages[0].data_url).toBe("data:image/png;base64,SIDE1_EDITED");
    expect(state.heroCandidates[0].data_url).toBe("data:image/png;base64,HERO1");

    // 4. handleAuditionVoice resets auditionPlaying cleanly if audio.play() rejects.
    const origAudio = globalThis.Audio;
    globalThis.Audio = class {
      onended: (() => void) | null = null;
      onerror: (() => void) | null = null;
      pause = vi.fn();
      play = vi.fn(() => Promise.reject(new Error("autoplay blocked")));
      src = "";
    } as unknown as typeof Audio;
    try {
      cmdMock.mockResolvedValueOnce({ data: "AAAA", mime: "audio/wav" });
      await state.handleAuditionVoice();
      expect(state.auditionPlaying).toBe(false);
      expect(state.auditionLoading).toBe(false);
    } finally {
      globalThis.Audio = origAudio;
    }

    // 5. isDirty triggers Modal.confirm on category switch and aborts switch when cancelled.
    state.resetDraft("character");
    expect(state.isDirty).toBe(false);
    state.editName = "未保存角色";
    await nextTick();
    expect(state.isDirty).toBe(true);
    const confirmMock = vi.fn((opts: { onCancel?: () => void }) => opts.onCancel?.());
    (antd.Modal as any).confirm = confirmMock;
    try {
      await state.switchCategoryTab("scene");
      expect(confirmMock).toHaveBeenCalledTimes(1);
      expect(state.activeCategory).toBe("character");
    } finally {
      delete (antd.Modal as any).confirm;
    }

    unmount();
  });
});
