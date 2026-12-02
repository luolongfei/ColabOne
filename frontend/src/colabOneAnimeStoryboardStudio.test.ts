import { describe, expect, it, vi } from "vitest";
import {
  createRenderer,
  h,
  nextTick,
  reactive,
  ssrContextKey,
  type Component,
} from "vue";
import ColabOneAnimeStoryboardStudio from "./ColabOneAnimeStoryboardStudio.vue";

const apiMocks = vi.hoisted(() => ({
  breakdown: vi.fn(),
  listCast: vi.fn().mockResolvedValue([]),
  listProjects: vi.fn().mockResolvedValue([]),
  getProject: vi.fn(),
  saveProject: vi.fn(),
  deleteProject: vi.fn(),
}));

vi.mock("ant-design-vue", () => ({
  Alert: {},
  Button: {},
  Checkbox: {},
  Drawer: {},
  Input: Object.assign({}, { TextArea: {} }),
  InputNumber: {},
  Modal: {},
  Popconfirm: {},
  Select: {},
  SelectOption: {},
  Switch: {},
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
vi.mock("./ColabOneHelpBadge.vue", () => ({ default: {} }));
vi.mock("./ColabOneImageLightboxModal.vue", () => ({ default: {} }));
vi.mock("./ColabOneWizardStepper.vue", () => ({ default: {} }));

vi.mock("./api", () => ({
  colabOneAnimeDirectorBreakdown: apiMocks.breakdown,
  colabOneClearAnimeCache: vi.fn(),
  colabOneCommand: vi.fn(),
  colabOneDeleteAnimeProject: apiMocks.deleteProject,
  colabOneGenerateAnimeKeyframe: vi.fn(),
  colabOneGetAnimeCacheStatus: vi.fn(),
  colabOneGetAnimeCastImage: vi.fn(),
  colabOneGetAnimeCastVoiceAudio: vi.fn(),
  colabOneGetAnimeProject: apiMocks.getProject,
  colabOneListAnimeCast: apiMocks.listCast,
  colabOneListAnimeProjects: apiMocks.listProjects,
  colabOneSaveAnimeProject: apiMocks.saveProject,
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

function mountStoryboardStudio(initialProps: Record<string, unknown> = {}) {
  const props = reactive({
    open: false,
    gpuReady: true,
    ttsEngines: [],
    ...initialProps,
  });
  const bare: Component = {
    ...(ColabOneAnimeStoryboardStudio as Component),
    render: () => null,
  };
  const app = renderer.createApp({ render: () => h(bare, props) });
  app.provide(ssrContextKey, { modules: new Set() });
  app.mount({});
  const state = (app as any)._instance.subTree.component.setupState;
  return { state, props, unmount: () => app.unmount() };
}

describe("ColabOneAnimeStoryboardStudio top wizard stepper and saved projects drawer", () => {
  it("guides episode creation through 3 steps and auto-advances after AI director breakdown", async () => {
    apiMocks.breakdown.mockResolvedValueOnce({
      provider: "offline",
      model: "rule",
      title: "雨夜钟楼之约",
      scenes: [{ scene_id: "scene_1", title: "钟楼", bgm_mode: "ace_step_1_5" }],
      shots: [
        {
          shot_id: "shot_01",
          title: "雨夜远景",
          visual_prompt: "2D anime rain clocktower at night",
          duration_seconds: 4,
          dialogues: [],
        },
        {
          shot_id: "shot_02",
          title: "主角特写",
          visual_prompt: "2D anime silver-haired swordsman close-up",
          duration_seconds: 5,
          dialogues: [],
        },
      ],
    });

    const { state, unmount } = mountStoryboardStudio();
    expect(state.wizardSteps.map((s: any) => s.id)).toEqual([
      "script",
      "shots",
      "render",
    ]);
    expect(state.activeStepId).toBe("script");
    expect(state.hasDraftContent).toBe(false);

    state.project.story_outline = "雨夜钟楼下，两位剑士重逢。";
    await nextTick();
    expect(state.hasDraftContent).toBe(true);
    expect(state.wizardSteps[0].done).toBe(true);

    await state.handleDirectorBreakdown();
    expect(state.activeStepId).toBe("shots");
    expect(state.project.shots).toHaveLength(2);
    expect(state.wizardSteps[1].done).toBe(true);

    state.goNextStep();
    expect(state.activeStepId).toBe("render");
    expect(state.isLastStep).toBe(true);

    state.goPrevStep();
    expect(state.activeStepId).toBe("shots");

    unmount();
  });

  it("opens saved episodes in a slide-over drawer, jumps to shots on load, and resets cleanly on new episode", async () => {
    apiMocks.getProject.mockResolvedValueOnce({
      project: {
        id: "ep_001",
        title: "已保存剧集",
        story_outline: "已有故事",
        anime_style: "jp_cel",
        aspect_ratio: "16:9",
        scenes: [{ scene_id: "scene_1", title: "主场景", bgm_mode: "ace_step_1_5" }],
        shots: [
          {
            shot_id: "shot_01",
            scene_id: "scene_1",
            title: "镜头 1",
            shot_type: "action_i2v",
            visual_prompt: "anime rooftop sunset",
            duration_seconds: 4,
            dialogues: [],
          },
        ],
      },
    });

    const { state, unmount } = mountStoryboardStudio();
    state.openProjectsDrawer();
    expect(state.projectsDrawerOpen).toBe(true);

    await state.loadProjectById("ep_001", { closeDrawer: true, jumpToShots: true });
    expect(state.projectsDrawerOpen).toBe(false);
    expect(state.project.id).toBe("ep_001");
    expect(state.activeStepId).toBe("shots");

    state.handleNewProject(true);
    expect(state.project.id).toBe("");
    expect(state.activeStepId).toBe("script");

    // Unsaved draft content must NOT be clobbered when workspace data refreshes on reopen.
    state.project.story_outline = "未保存的草稿剧本";
    await nextTick();
    apiMocks.listProjects.mockResolvedValueOnce([{ id: "ep_001", title: "已保存剧集" }]);
    apiMocks.getProject.mockClear();
    await state.refreshWorkspaceData();
    expect(apiMocks.getProject).not.toHaveBeenCalled();
    expect(state.project.story_outline).toBe("未保存的草稿剧本");

    // Stale loadProjectById response must be ignored if user starts a new project before it resolves.
    let resolveSlow!: (v: unknown) => void;
    apiMocks.getProject.mockReturnValueOnce(
      new Promise((res) => {
        resolveSlow = res;
      }),
    );
    const pendingLoad = state.loadProjectById("ep_slow", { closeDrawer: true });
    state.handleNewProject(false);
    resolveSlow({
      project: {
        id: "ep_slow",
        title: "慢响应旧剧集",
        scenes: [{ scene_id: "scene_1", title: "主场景", bgm_mode: "ace_step_1_5" }],
        shots: [{ shot_id: "shot_01", scene_id: "scene_1", visual_prompt: "old" }],
      },
    });
    await pendingLoad;
    expect(state.project.id).toBe("");
    expect(state.activeStepId).toBe("script");

    unmount();
  });
});
