<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Checkbox as ACheckbox,
  Drawer as ADrawer,
  Input as AInput,
  InputNumber as AInputNumber,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Select as ASelect,
  SelectOption as ASelectOption,
  Switch as ASwitch,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowCounterClockwise,
  PhArrowDown,
  PhArrowUp,
  PhCaretDown,
  PhCaretLeft,
  PhCaretRight,
  PhCheck,
  PhCopy,
  PhFilmSlate,
  PhFloppyDisk,
  PhHardDrives,
  PhImage,
  PhKey,
  PhMagicWand,
  PhMagnifyingGlass,
  PhMusicNotes,
  PhPaintBrush,
  PhPencilSimple,
  PhPlay,
  PhPlus,
  PhSlidersHorizontal,
  PhSparkle,
  PhStack,
  PhTrash,
  PhUploadSimple,
  PhUserFocus,
  PhUserPlus,
  PhWarningCircle,
} from "@phosphor-icons/vue";
import ColabOneAnimeImageEditModal from "./ColabOneAnimeImageEditModal.vue";
import ColabOneAudioLibraryModal, {
  type ColabOnePickedAudioAsset,
} from "./ColabOneAudioLibraryModal.vue";
import ColabOneHelpBadge from "./ColabOneHelpBadge.vue";
import ColabOneImageLightboxModal, {
  type ColabOneImageLightboxItem,
} from "./ColabOneImageLightboxModal.vue";
import ColabOneWizardStepper, {
  type ColabOneWizardStepItem,
} from "./ColabOneWizardStepper.vue";
import {
  colabOneAnimeDirectorBreakdown,
  colabOneClearAnimeCache,
  colabOneCommand,
  colabOneDeleteAnimeProject,
  colabOneGenerateAnimeKeyframe,
  colabOneGetAnimeCacheStatus,
  colabOneGetAnimeCastImage,
  colabOneGetAnimeCastVoiceAudio,
  colabOneGetAnimeProject,
  colabOneListAnimeCast,
  colabOneListAnimeProjects,
  colabOneSaveAnimeProject,
} from "./api";
import {
  COLABONE_ANIME_STORY_PRESETS,
  type ColabOneAnimeStoryChip,
} from "./colabOneAnimePromptMixer";
import { t } from "./i18n";
import type {
  ColabOneAIProvidersState,
  ColabOneAnimeCacheGroup,
  ColabOneAnimeCastCategory,
  ColabOneAnimeCastRecord,
  ColabOneAnimeDialogueLine,
  ColabOneAnimeProjectRecord,
  ColabOneAnimeShotSpec,
  ColabOneAnimeShotType,
  ComfyTtsEngineSpec,
} from "./types";

export interface ColabOneStoryboardOpenCastOptions {
  category?: ColabOneAnimeCastCategory;
  startNew?: boolean;
  targetShotIdx?: number;
}

export interface ColabOnePickedCastBindEvent {
  tick: number;
  shotIdx: number;
  cast: ColabOneAnimeCastRecord;
}

const props = withDefaults(
  defineProps<{
    open: boolean;
    gpuReady: boolean;
    ttsEngines: ComfyTtsEngineSpec[];
    providers?: ColabOneAIProvidersState | null;
    shareMode?: boolean;
    allowGpuUse?: boolean;
    allowExternalApi?: boolean;
    castRefreshTick?: number;
    pickedCastEvent?: ColabOnePickedCastBindEvent | null;
  }>(),
  {
    providers: null,
    shareMode: false,
    allowGpuUse: true,
    allowExternalApi: true,
    castRefreshTick: 0,
    pickedCastEvent: null,
  },
);

const emit = defineEmits<{
  "update:open": [boolean];
  "open-cast": [options?: ColabOneStoryboardOpenCastOptions];
  "open-provider-config": [provider?: "openai" | "volcengine"];
  "submit-episode": [episodePayload: Record<string, unknown>];
  notify: [message: string, kind?: "info" | "success" | "warning" | "error"];
}>();

const castItems = ref<ColabOneAnimeCastRecord[]>([]);
const projectList = ref<ColabOneAnimeProjectRecord[]>([]);
const selectedProjectId = ref("");

const loadingProjects = ref(false);
const savingProject = ref(false);
const directorLoading = ref(false);
const batchKfLoading = ref(false);
const shotBusyMap = ref<Record<string, boolean>>({});
const submitting = ref(false);

// Progressive disclosure, guided stepper & saved projects drawer
type StoryboardWizardStepId = "script" | "shots" | "render";
const currentStep = ref<StoryboardWizardStepId>("script");
const scrollBodyRef = ref<HTMLElement | null>(null);
const sbMainScrollRef = ref<HTMLElement | null>(null);

function scrollStoryboardToTop() {
  scrollBodyRef.value?.scrollTo?.({ top: 0, behavior: "smooth" });
  sbMainScrollRef.value?.scrollTo?.({ top: 0, behavior: "smooth" });
}
const projectsDrawerOpen = ref(false);
const projectSearchQuery = ref("");
let loadProjectReqId = 0;
let projectSessionGen = 0;
const globalAdvancedOpen = ref(false);
const shotAdvancedOpenMap = ref<Record<string, boolean>>({});
const submitInlineNotice = ref<{ tone: "warning" | "info" | "error"; text: string } | null>(null);

const hasBusyShot = computed(() => Object.values(shotBusyMap.value).some(Boolean));
const storyboardBusy = computed(
  () =>
    directorLoading.value ||
    batchKfLoading.value ||
    savingProject.value ||
    submitting.value ||
    hasBusyShot.value,
);

// AI Director controls
const directorShotCount = ref(6);
const directorLanguage = ref<"bilingual_zh_ja" | "zh" | "ja">("bilingual_zh_ja");
const directorProvider = ref<"auto" | "openai" | "volcengine" | "offline">(
  props.allowExternalApi === false ? "offline" : "auto",
);
const storyPresets = ref<ColabOneAnimeStoryChip[]>([...COLABONE_ANIME_STORY_PRESETS]);
const aiStoriesLoading = ref(false);

const externalApiDisabled = computed(() => props.allowExternalApi === false);
const anyPromptLLMReady = computed(
  () =>
    Boolean(props.providers?.openai?.prompt_ready) ||
    Boolean(props.providers?.volcengine?.prompt_ready),
);
const volcImageReady = computed(() => Boolean(props.providers?.volcengine?.image_ready));
const openaiImageReady = computed(() => Boolean(props.providers?.openai?.image_ready));

watch(externalApiDisabled, (disabled) => {
  if (disabled && (directorProvider.value === "openai" || directorProvider.value === "volcengine")) {
    directorProvider.value = "offline";
  }
});

// Surgical / Brush-mask edit modal state
const editModalOpen = ref(false);
const editModalShotId = ref("");
const editModalTargetSlot = ref<"start" | "end">("start");
const editModalSourceImage = ref("");
const editModalRefs = ref<string[]>([]);
const editModalInitialInstruction = ref("");

// Remote model cache manager modal state
const cacheModalOpen = ref(false);
const cacheLoading = ref(false);
const cacheClearing = ref(false);
const cacheGroups = ref<ColabOneAnimeCacheGroup[]>([]);
const selectedCacheGroups = ref<string[]>([]);

const lightboxActiveKey = ref<string | null>(null);
const kfUploadInputRef = ref<HTMLInputElement | null>(null);
const kfUploadTarget = ref<{ shotId: string; slot: "start" | "end"; gen: number } | null>(null);
const bgmUploadInputRef = ref<HTMLInputElement | null>(null);
const audioLibPickerOpen = ref(false);
const audioLibPickerCategory = ref<"bgm" | "sfx" | "voice_clone">("bgm");
const audioLibTargetShotId = ref("");
const sfxUploadInputRef = ref<HTMLInputElement | null>(null);
const sfxUploadTarget = ref<{ shotId: string; gen: number } | null>(null);

const canUseGpu = computed(() => props.gpuReady && props.allowGpuUse !== false);

const characterCast = computed(() =>
  castItems.value.filter((c) => (c.category || "character") === "character"),
);
const sceneCast = computed(() =>
  castItems.value.filter((c) => c.category === "scene"),
);
const propCast = computed(() =>
  castItems.value.filter((c) => c.category === "prop"),
);

const proceduralSfxOptions = [
  { id: "whoosh", label: "疾风转场" },
  { id: "sparkle", label: "星光闪耀" },
  { id: "impact_heavy", label: "重击冲击" },
  { id: "heartbeat", label: "紧张心跳" },
  { id: "suspense_boom", label: "悬疑低音" },
];

const shotTypeOptions: Array<{ value: ColabOneAnimeShotType; label: string; short: string }> = [
  { value: "talking_single", label: "单人对白（Wan2.2-S2V）", short: "单人对白" },
  { value: "talking_dual", label: "双人对手戏（InfiniteTalk-Multi）", short: "双人对手戏" },
  { value: "action_i2v", label: "动作/氛围（AniSora V3.2）", short: "动作氛围" },
  { value: "action_flf2v", label: "首尾帧控制（Wan2.2 FLF2V）", short: "首尾帧控制" },
  { value: "establishing", label: "空镜转场（AniSora V3.2）", short: "空镜转场" },
  { value: "parallax_25d", label: "2.5D 漫剧轻动态视差", short: "2.5D 轻动态" },
];

const cameraMotionPresets = [
  { value: "slow_push_in", label: "缓缓推近（强调情绪）" },
  { value: "pan_left", label: "横向摇镜（展示环境）" },
  { value: "orbit", label: "环绕运镜（热血高光）" },
  { value: "static_medium", label: "稳定固定中景（适合对话）" },
  { value: "dynamic_tracking", label: "动感跟拍（打斗追逐）" },
];

function normalizeCameraMotionValue(raw?: string): string {
  const s = String(raw || "").trim();
  if (!s) return "slow_push_in";
  const slug = s.toLowerCase().replace(/[\s-]+/g, "_");
  if (cameraMotionPresets.some((p) => p.value === slug)) {
    return slug;
  }
  return s;
}

function cameraMotionShortLabel(val?: string): string {
  const norm = normalizeCameraMotionValue(val);
  const found = cameraMotionPresets.find((c) => c.value === norm);
  if (found) return found.label.split("（")[0];
  return (val || "自动运镜").slice(0, 14);
}

function isCustomCameraMotion(val?: string): boolean {
  const s = String(val || "").trim();
  return Boolean(s) && !cameraMotionPresets.some((p) => p.value === s);
}

function shotTypeShortLabel(val?: string): string {
  return shotTypeOptions.find((o) => o.value === val)?.short || "自动镜头";
}

function isShotAdvancedOpen(shotId: string): boolean {
  return Boolean(shotAdvancedOpenMap.value[shotId]);
}

function toggleShotAdvanced(shotId: string) {
  shotAdvancedOpenMap.value = {
    ...shotAdvancedOpenMap.value,
    [shotId]: !shotAdvancedOpenMap.value[shotId],
  };
}

function openAudioLibraryForBgm() {
  audioLibPickerCategory.value = "bgm";
  audioLibTargetShotId.value = "";
  audioLibPickerOpen.value = true;
}

function openAudioLibraryForShotSfx(shotIdx: number) {
  audioLibPickerCategory.value = "sfx";
  audioLibTargetShotId.value = project.value.shots[shotIdx]?.shot_id || "";
  audioLibPickerOpen.value = true;
}

function handlePickedAudioLibraryAsset(picked: ColabOnePickedAudioAsset) {
  if (audioLibPickerCategory.value === "bgm") {
    if (project.value.scenes[0]) {
      project.value.scenes[0].bgm_mode = "custom_audio";
      project.value.scenes[0].bgm_audio = picked.data_url;
      project.value.scenes[0].bgm_filename =
        picked.filename || `${picked.item.name}.wav`;
    }
  } else if (
    audioLibPickerCategory.value === "sfx" &&
    audioLibTargetShotId.value
  ) {
    const shot = project.value.shots.find((s) => s.shot_id === audioLibTargetShotId.value);
    if (shot) {
      shot.custom_sfx_audio = picked.data_url;
      shot.custom_sfx_filename = picked.filename || `${picked.item.name}.wav`;
    }
  }
  emit(
    "notify",
    t("audioLib.pickedAppliedToast", { name: picked.item.name }),
    "success",
  );
}

function nextUniqueShotId(shots: ColabOneAnimeShotSpec[]): string {
  const used = new Set(shots.map((s) => String(s.shot_id || "").trim()));
  let idx = 1;
  while (used.has(`shot_${String(idx).padStart(2, "0")}`)) {
    idx += 1;
  }
  return `shot_${String(idx).padStart(2, "0")}`;
}

function sanitizeSafeSlug(raw: unknown, fallback: string): string {
  const cleaned = String(raw || "")
    .trim()
    .replace(/[^a-zA-Z0-9_-]+/g, "_")
    .replace(/^[_-]+|[_-]+$/g, "")
    .slice(0, 64);
  return cleaned || fallback;
}

function createEmptyShot(
  index: number,
  sceneId = "scene_1",
  shotId?: string,
): ColabOneAnimeShotSpec {
  return {
    shot_id: shotId || `shot_${String(index + 1).padStart(2, "0")}`,
    scene_id: sceneId,
    title: `镜头 ${index + 1}`,
    shot_type: "talking_single",
    video_engine_override: "auto",
    cast_ids: [],
    scene_cast_id: "",
    start_keyframe: "",
    end_keyframe: "",
    visual_prompt: "",
    camera_motion: "slow_push_in",
    duration_seconds: 4.0,
    dialogues: [],
    sfx_prompt: "",
    anime_sfx_tags: [],
    seed: 202601 + index * 37,
  };
}

function createDefaultProject(): ColabOneAnimeProjectRecord {
  return {
    id: "",
    title: "第一话 · 2D 动漫新剧集",
    story_outline: "",
    anime_style: "jp_cel",
    aspect_ratio: "16:9",
    target_fps: 24,
    keyframe_engine: "qwen21",
    video_engine: "wan_hybrid",
    precision_mode: "auto",
    sfx_engine: "auto",
    upscale_mode: "anime_2x_sharp",
    deflicker_enabled: true,
    subtitle_mode: "bilingual_zh_ja",
    subtitle_burn_in: true,
    export_stems_pack: true,
    scenes: [
      {
        scene_id: "scene_1",
        title: "主场景",
        bgm_mode: "ace_step_1_5",
        bgm_prompt:
          "emotional Japanese anime soundtrack, solo piano and warm strings, instrumental, no vocals",
        bgm_bpm: 96,
        bgm_seed: 1024,
      },
    ],
    shots: [createEmptyShot(0, "scene_1")],
  };
}

const project = ref<ColabOneAnimeProjectRecord>(createDefaultProject());

const totalEstimatedSeconds = computed(() =>
  project.value.shots.reduce(
    (sum, s) => sum + Math.max(1.5, Number(s.duration_seconds) || 4),
    0,
  ),
);

const keyframesReadyCount = computed(
  () => project.value.shots.filter((s) => Boolean(s.start_keyframe)).length,
);

const shotsWithPromptCount = computed(
  () =>
    project.value.shots.filter((s) => Boolean((s.visual_prompt || "").trim()))
      .length,
);

const totalDialogueLinesCount = computed(() =>
  project.value.shots.reduce(
    (sum, s) =>
      sum +
      (s.dialogues || []).filter((d) => Boolean((d.text_primary || "").trim()))
        .length,
    0,
  ),
);

const anyShotBusy = computed(() =>
  Object.values(shotBusyMap.value).some(Boolean),
);

const hasDraftContent = computed(() => {
  const title = (project.value.title || "").trim();
  const defaultTitle = "第一话 · 2D 动漫新剧集";
  return (
    Boolean((project.value.story_outline || "").trim()) ||
    project.value.shots.length > 1 ||
    keyframesReadyCount.value > 0 ||
    shotsWithPromptCount.value > 0 ||
    totalDialogueLinesCount.value > 0 ||
    (Boolean(title) && title !== defaultTitle)
  );
});

const filteredProjectList = computed(() => {
  const q = projectSearchQuery.value.trim().toLowerCase();
  if (!q) return projectList.value;
  return projectList.value.filter((p) =>
    `${p.title || ""} ${p.story_outline || ""}`.toLowerCase().includes(q),
  );
});

const bgmModeShortLabel = computed(() => {
  const sc = project.value.scenes[0];
  if (!sc || sc.bgm_mode === "none") return "无背景音乐";
  if (sc.bgm_mode === "custom_audio") {
    return sc.bgm_filename ? "自定义音频" : "待选音频";
  }
  return "AI 连续配乐";
});

const wizardSteps = computed<ColabOneWizardStepItem[]>(() => {
  const styleShort =
    project.value.anime_style === "cn_cinematic" ? "国漫厚涂" : "日系赛璐璐";
  const hasStory = Boolean((project.value.story_outline || "").trim());
  const shotTotal = project.value.shots.length;
  const kfReady = keyframesReadyCount.value;
  return [
    {
      id: "script",
      title: "剧本与全局设定",
      subtitle: `${styleShort} · ${project.value.aspect_ratio}${hasStory ? " · 已填剧本" : ""}`,
      done: hasStory || shotsWithPromptCount.value > 0 || kfReady > 0,
      busy: directorLoading.value,
    },
    {
      id: "shots",
      title: "分镜与关键帧",
      subtitle:
        shotTotal > 0
          ? `共 ${shotTotal} 镜 · 已备 ${kfReady}/${shotTotal} 帧`
          : "待拆镜或添加分镜",
      done: shotTotal > 0 && (kfReady > 0 || shotsWithPromptCount.value > 0),
      busy: batchKfLoading.value || anyShotBusy.value,
    },
    {
      id: "render",
      title: "配乐与整集渲染",
      subtitle: `${bgmModeShortLabel.value} · 约 ${totalEstimatedSeconds.value.toFixed(1)}s`,
      done: false,
      busy: submitting.value,
    },
  ];
});

const activeStepId = computed<StoryboardWizardStepId>(() => currentStep.value);
const activeStepIndex = computed(() => {
  const idx = wizardSteps.value.findIndex((s) => s.id === activeStepId.value);
  return idx >= 0 ? idx : 0;
});
const activeStepMeta = computed(
  () => wizardSteps.value[activeStepIndex.value] || wizardSteps.value[0],
);
const nextStepMeta = computed(
  () => wizardSteps.value[activeStepIndex.value + 1] || null,
);
const isLastStep = computed(
  () => activeStepIndex.value >= wizardSteps.value.length - 1,
);

function goToStep(stepId: string) {
  currentStep.value =
    stepId === "shots" || stepId === "render" ? stepId : "script";
  scrollStoryboardToTop();
}

function goPrevStep() {
  if (activeStepIndex.value > 0) {
    goToStep(wizardSteps.value[activeStepIndex.value - 1].id);
  }
}

function goNextStep() {
  if (activeStepIndex.value < wizardSteps.value.length - 1) {
    goToStep(wizardSteps.value[activeStepIndex.value + 1].id);
  }
}

function openProjectsDrawer() {
  projectsDrawerOpen.value = true;
}

const keyframeEngineLabelMap: Record<string, string> = {
  qwen21: "Qwen-2.1",
  minimax_h3: "MiniMax-H3",
  colab_flux2: "FLUX.2",
  api_volcengine: "Seedream API",
  api_openai: "OpenAI API",
};

const videoEngineLabelMap: Record<string, string> = {
  wan_hybrid: "智能路由",
  anisora_v32: "AniSora V3.2",
  wan22_s2v: "Wan2.2-S2V",
  infinitetalk: "InfiniteTalk",
  ltx23: "LTX-2.3",
  parallax_25d: "2.5D 轻动态",
};

const upscaleLabelMap: Record<string, string> = {
  anime_2x_sharp: "AnimeSharpV4",
  flashvsr_plus: "FlashVSR+",
  none: "原分辨率",
};

const globalAdvancedSummary = computed(() => {
  const kf = keyframeEngineLabelMap[project.value.keyframe_engine || "qwen21"] || "Qwen-2.1";
  const vid = videoEngineLabelMap[project.value.video_engine || "wan_hybrid"] || "智能路由";
  const up = upscaleLabelMap[project.value.upscale_mode || "anime_2x_sharp"] || "AnimeSharpV4";
  const flags: string[] = [];
  if (project.value.deflicker_enabled) flags.push("去闪烁");
  if (project.value.subtitle_burn_in) flags.push("硬字幕");
  if (project.value.export_stems_pack) flags.push("导出分轨");
  return `${kf} · ${vid} · ${up}${flags.length ? ` · ${flags.join("/")}` : ""}`;
});

const keyframeLightboxItems = computed<ColabOneImageLightboxItem[]>(() => {
  const out: ColabOneImageLightboxItem[] = [];
  project.value.shots.forEach((shot, idx) => {
    if (shot.start_keyframe) {
      out.push({
        key: `start-${idx}`,
        src: shot.start_keyframe,
        filename: `${shot.title || `镜头 ${idx + 1}`} · 首帧`,
        primaryBadge: `#${idx + 1} 首帧`,
        thumbLabel: `#${idx + 1}`,
      });
    }
    if (shot.end_keyframe) {
      out.push({
        key: `end-${idx}`,
        src: shot.end_keyframe,
        filename: `${shot.title || `镜头 ${idx + 1}`} · 尾帧`,
        primaryBadge: `#${idx + 1} 尾帧`,
        thumbLabel: `#${idx + 1}尾`,
      });
    }
  });
  return out;
});

const keyframeLightboxOpen = computed(
  () =>
    Boolean(lightboxActiveKey.value) &&
    keyframeLightboxItems.value.some((i) => i.key === lightboxActiveKey.value),
);

function formatBytesGB(bytes: number): string {
  const b = Number(bytes) || 0;
  if (b <= 0) return "0 MB";
  if (b >= 1024 * 1024 * 1024) {
    return `${(b / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  }
  return `${(b / (1024 * 1024)).toFixed(0)} MB`;
}

async function refreshCastListOnly() {
  try {
    castItems.value = await colabOneListAnimeCast();
  } catch {
    // ignore silent refresh errors
  }
}

async function refreshWorkspaceData() {
  loadingProjects.value = true;
  try {
    const [casts, projs] = await Promise.all([
      colabOneListAnimeCast(),
      colabOneListAnimeProjects(),
    ]);
    castItems.value = casts;
    projectList.value = projs;
    if (selectedProjectId.value) {
      const stillExists = projs.some((p) => p.id === selectedProjectId.value);
      if (!stillExists) {
        selectedProjectId.value = "";
      }
    }
    if (
      !selectedProjectId.value &&
      projs.length > 0 &&
      !project.value.id &&
      !hasDraftContent.value
    ) {
      await loadProjectById(projs[0].id);
    }
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : "加载动漫分镜工作台数据失败",
      "error",
    );
  } finally {
    loadingProjects.value = false;
  }
}

watch(
  () => props.open,
  async (isOpen) => {
    if (isOpen) {
      await refreshWorkspaceData();
    } else {
      lightboxActiveKey.value = null;
      projectsDrawerOpen.value = false;
    }
  },
);

watch(
  () => props.castRefreshTick,
  async () => {
    if (props.open) {
      await refreshCastListOnly();
    }
  },
);

watch(
  () => props.pickedCastEvent,
  async (evt) => {
    if (!evt || !evt.cast?.id) return;
    const myGen = projectSessionGen;
    const targetShotId = project.value.shots[evt.shotIdx]?.shot_id || "";
    await refreshCastListOnly();
    if (myGen !== projectSessionGen) return;
    const shot =
      (targetShotId
        ? project.value.shots.find((s) => s.shot_id === targetShotId)
        : undefined) || project.value.shots[evt.shotIdx];
    if (!shot) return;
    const resolvedIdx = project.value.shots.indexOf(shot);
    if (evt.cast.category === "scene") {
      shot.scene_cast_id = evt.cast.id;
    } else {
      const existing = Array.isArray(shot.cast_ids) ? [...shot.cast_ids] : [];
      if (!existing.includes(evt.cast.id)) {
        existing.push(evt.cast.id);
        shot.cast_ids = existing;
      }
    }
    emit("notify", `已将「${evt.cast.name}」绑定到分镜 #${(resolvedIdx >= 0 ? resolvedIdx : evt.shotIdx) + 1}`, "success");
  },
);

const lastCleanProjectFingerprint = ref("");

function summarizeProjectValue(val: unknown): unknown {
  if (typeof val === "string") {
    if (val.length <= 128) return val;
    return `${val.length}:${val.slice(0, 32)}:${val.slice(-24)}`;
  }
  if (Array.isArray(val)) {
    return val.map(summarizeProjectValue);
  }
  if (val && typeof val === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(val as Record<string, unknown>)) {
      if (k === "updated_at" || k === "created_at") continue;
      out[k] = summarizeProjectValue(v);
    }
    return out;
  }
  return val;
}

function computeProjectFingerprint(p: ColabOneAnimeProjectRecord): string {
  return JSON.stringify(summarizeProjectValue(p));
}

function markProjectClean() {
  lastCleanProjectFingerprint.value = computeProjectFingerprint(project.value);
}

const isDirty = computed(
  () =>
    Boolean(lastCleanProjectFingerprint.value) &&
    computeProjectFingerprint(project.value) !== lastCleanProjectFingerprint.value,
);

function confirmDiscardIfDirty(actionLabel: string): Promise<boolean> {
  if (!isDirty.value) return Promise.resolve(true);
  const confirmFn = (AModal as unknown as { confirm?: (opts: Record<string, unknown>) => void })?.confirm;
  if (typeof confirmFn !== "function") return Promise.resolve(true);
  return new Promise<boolean>((resolve) => {
    confirmFn({
      title: "当前剧集尚未保存",
      content: `检测到未保存的分镜修改，确定放弃当前修改并${actionLabel}吗？`,
      okText: "放弃并继续",
      cancelText: "取消",
      okButtonProps: { danger: true },
      zIndex: 1090,
      onOk: () => resolve(true),
      onCancel: () => resolve(false),
    });
  });
}

function resetTransientProjectState() {
  shotBusyMap.value = {};
  shotAdvancedOpenMap.value = {};
  editModalOpen.value = false;
  editModalShotId.value = "";
  submitInlineNotice.value = null;
}

async function requestLoadProjectById(
  id: string,
  options?: { closeDrawer?: boolean; jumpToShots?: boolean },
) {
  if (storyboardBusy.value) return;
  if (id && id === project.value.id) {
    if (options?.closeDrawer) projectsDrawerOpen.value = false;
    return;
  }
  if (!(await confirmDiscardIfDirty("切换剧集工程"))) return;
  await loadProjectById(id, options);
}

async function requestNewProject(closeDrawer = false) {
  if (storyboardBusy.value) return;
  if (!(await confirmDiscardIfDirty("新建空白剧集"))) return;
  handleNewProject(closeDrawer);
}

async function loadProjectById(
  id: string,
  options?: { closeDrawer?: boolean; jumpToShots?: boolean },
) {
  const reqId = ++loadProjectReqId;
  projectSessionGen += 1;
  resetTransientProjectState();
  if (!id) {
    selectedProjectId.value = "";
    project.value = createDefaultProject();
    currentStep.value = "script";
    markProjectClean();
    if (options?.closeDrawer) projectsDrawerOpen.value = false;
    return;
  }
  try {
    const res = await colabOneGetAnimeProject(id);
    if (reqId !== loadProjectReqId) return;
    if (res?.project) {
      const p = res.project;
      if (!Array.isArray(p.scenes) || p.scenes.length === 0) {
        p.scenes = createDefaultProject().scenes;
      }
      if (!Array.isArray(p.shots) || p.shots.length === 0) {
        p.shots = [createEmptyShot(0, p.scenes[0].scene_id)];
      }
      projectSessionGen += 1;
      resetTransientProjectState();
      project.value = p;
      selectedProjectId.value = p.id;
      markProjectClean();
      const hasShotContent = p.shots.some((s) =>
        Boolean((s.visual_prompt || "").trim() || s.start_keyframe),
      );
      if (options?.jumpToShots !== false) {
        currentStep.value = hasShotContent ? "shots" : "script";
      }
      if (options?.closeDrawer) {
        projectsDrawerOpen.value = false;
      }
    }
  } catch (err) {
    if (reqId !== loadProjectReqId) return;
    emit("notify", err instanceof Error ? err.message : "打开剧集失败", "error");
  }
}

function handleNewProject(closeDrawer = false) {
  loadProjectReqId += 1;
  projectSessionGen += 1;
  resetTransientProjectState();
  selectedProjectId.value = "";
  project.value = createDefaultProject();
  currentStep.value = "script";
  markProjectClean();
  if (closeDrawer) {
    projectsDrawerOpen.value = false;
  }
  scrollStoryboardToTop();
}

// Initialize clean baseline for the initial empty project.
markProjectClean();

async function handleSaveProject(silent = false): Promise<ColabOneAnimeProjectRecord | null> {
  const myGen = projectSessionGen;
  savingProject.value = true;
  try {
    const res = await colabOneSaveAnimeProject(project.value);
    if (Array.isArray(res?.items)) {
      projectList.value = res.items;
    }
    if (myGen !== projectSessionGen) return null;
    if (res?.project) {
      project.value = res.project;
      selectedProjectId.value = res.project.id;
    }
    markProjectClean();
    if (!silent) {
      emit("notify", `已保存剧集「${project.value.title}」`, "success");
    }
    return project.value;
  } catch (err) {
    if (myGen !== projectSessionGen) return null;
    emit("notify", err instanceof Error ? err.message : "保存剧集失败", "error");
    return null;
  } finally {
    savingProject.value = false;
  }
}

async function handleDeleteProjectById(id: string) {
  if (!id) return;
  try {
    const res = await colabOneDeleteAnimeProject(id);
    if (Array.isArray(res?.items)) {
      projectList.value = res.items;
    }
    if (project.value.id === id) {
      handleNewProject(false);
    }
    emit("notify", "已删除该剧集工程", "info");
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "删除剧集失败", "error");
  }
}

async function handleDeleteCurrentProject() {
  if (!project.value.id) return;
  await handleDeleteProjectById(project.value.id);
}

function applyStoryPreset(preset: ColabOneAnimeStoryChip) {
  project.value.story_outline = preset.outline;
  project.value.anime_style = preset.style;
  if (!project.value.title || project.value.title.includes("2D 动漫新剧集")) {
    project.value.title = preset.title;
  }
}

async function handleAIStoryIdeas() {
  if (aiStoriesLoading.value || externalApiDisabled.value) return;
  if (!anyPromptLLMReady.value) {
    emit("notify", "请先配置 OpenAI 或火山方舟 API Key，即可让 AI 创作全新剧本灵感", "warning");
    emit("open-provider-config");
    return;
  }
  aiStoriesLoading.value = true;
  try {
    const res = await colabOneCommand<{ chips?: string[] }>("ai.prompts.generate", {
      provider_id: "auto",
      mode: "chips",
      domain: "anime_story",
      style: project.value.anime_style,
      count: 4,
      exclude: storyPresets.value.map((s) => s.outline).slice(0, 8),
    });
    const chips = Array.isArray(res?.chips) ? res.chips.filter(Boolean) : [];
    if (!chips.length) throw new Error("大模型未返回故事灵感，请重试");
    storyPresets.value = chips.map((outline, idx) => ({
      title: `AI 灵感 ${idx + 1}`,
      outline,
      style: project.value.anime_style === "cn_cinematic" ? "cn_cinematic" : "jp_cel",
    }));
    emit("notify", `已生成 ${chips.length} 条全新动漫剧本灵感`, "success");
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "获取 AI 故事灵感失败", "error");
  } finally {
    aiStoriesLoading.value = false;
  }
}

async function handleDirectorBreakdown() {
  const outline = (project.value.story_outline || "").trim();
  if (!outline) {
    emit("notify", "请先输入故事梗概，或点选上方一条「示例故事灵感」试试！", "warning");
    return;
  }
  const myGen = projectSessionGen;
  directorLoading.value = true;
  try {
    const res = await colabOneAnimeDirectorBreakdown({
      story: outline,
      anime_style: project.value.anime_style,
      aspect_ratio: project.value.aspect_ratio,
      language: directorLanguage.value,
      shot_count: directorShotCount.value,
      provider: directorProvider.value,
      cast: characterCast.value.map((c) => ({
        id: c.id,
        name: c.name,
        appearance_prompt_zh: c.appearance_prompt_zh || "",
      })),
    });
    if (myGen !== projectSessionGen) return;
    if (res?.title) {
      project.value.title = res.title;
    }
    if (Array.isArray(res?.scenes) && res.scenes.length > 0) {
      project.value.scenes = res.scenes.map((sc, i) => ({
        scene_id: sc.scene_id || `scene_${i + 1}`,
        title: sc.title || `场景 ${i + 1}`,
        bgm_mode: sc.bgm_mode || "ace_step_1_5",
        bgm_prompt:
          sc.bgm_prompt ||
          "emotional anime soundtrack, piano and strings, instrumental, no vocals",
        bgm_bpm: Number(sc.bgm_bpm) || 96,
        bgm_seed: Number(sc.bgm_seed) || 1024 + i * 17,
      }));
    }
    if (Array.isArray(res?.shots) && res.shots.length > 0) {
      const defSceneId = project.value.scenes[0]?.scene_id || "scene_1";
      project.value.shots = res.shots.map((sh, idx) => {
        const castIds = Array.isArray(sh.cast_ids) ? sh.cast_ids : [];
        const dialogues: ColabOneAnimeDialogueLine[] = Array.isArray(sh.dialogues)
          ? sh.dialogues.map((d) => {
              const matchedCast = castItems.value.find(
                (c) => c.id === d.speaker_id || c.name === d.speaker_name,
              );
              return {
                speaker_id: d.speaker_id || matchedCast?.id || "lead",
                speaker_name: d.speaker_name || matchedCast?.name || "主角",
                text_primary: d.text_primary || "",
                text_secondary: d.text_secondary || "",
                language: d.language || matchedCast?.voice_language || "zh",
                tts_engine: d.tts_engine || matchedCast?.tts_engine || "indextts2",
                voice_preset:
                  d.voice_preset || matchedCast?.voice_preset || "anime_zh_shonen",
                voice_prompt: d.voice_prompt || matchedCast?.voice_prompt || "",
                emotion_prompt: d.emotion_prompt || "",
              };
            })
          : [];
        return {
          shot_id: sh.shot_id || `shot_${String(idx + 1).padStart(2, "0")}`,
          scene_id: sh.scene_id || defSceneId,
          title: sh.title || `镜头 ${idx + 1}`,
          shot_type: (sh.shot_type || "talking_single") as ColabOneAnimeShotType,
          video_engine_override: sh.video_engine_override || "auto",
          cast_ids: castIds,
          scene_cast_id: sh.scene_cast_id || "",
          start_keyframe: sh.start_keyframe || "",
          end_keyframe: sh.end_keyframe || "",
          visual_prompt: sh.visual_prompt || "",
          camera_motion: normalizeCameraMotionValue(sh.camera_motion),
          duration_seconds: Number(sh.duration_seconds) || 4.0,
          dialogues,
          sfx_prompt: sh.sfx_prompt || "",
          anime_sfx_tags: Array.isArray(sh.anime_sfx_tags) ? sh.anime_sfx_tags : [],
          seed: Number(sh.seed) || 202601 + idx * 37,
        };
      });
    }
    goToStep("shots");
    emit(
      "notify",
      `AI 导演（${res.provider}${res.model ? `/${res.model}` : ""}）已拆解出 ${project.value.shots.length} 个分镜，已进入第 2 步「分镜与关键帧」`,
      "success",
    );
  } catch (err) {
    if (myGen !== projectSessionGen) return;
    emit(
      "notify",
      err instanceof Error ? err.message : "AI 导演拆解剧本失败",
      "error",
    );
  } finally {
    directorLoading.value = false;
  }
}

async function collectShotCharacterRefDataUrls(shot: ColabOneAnimeShotSpec): Promise<string[]> {
  const urls: string[] = [];
  for (const cid of shot.cast_ids || []) {
    const rec = castItems.value.find((c) => c.id === cid);
    if (!rec) continue;
    for (const img of (rec.images || []).slice(0, 3)) {
      const fname = img.filename || img.id;
      if (img.data_url) {
        urls.push(img.data_url);
      } else if (rec.id && fname) {
        try {
          const res = await colabOneGetAnimeCastImage(rec.id, fname);
          if (res?.data_url) urls.push(res.data_url);
        } catch {
          // ignore
        }
      }
    }
  }
  return urls.slice(0, 8);
}

async function resolveShotSceneRefDataUrl(shot: ColabOneAnimeShotSpec): Promise<string> {
  if (shot.scene_image && shot.scene_image.startsWith("data:")) {
    return shot.scene_image;
  }
  const matchingScene = (project.value.scenes || []).find(
    (sc) => sc.scene_id === shot.scene_id,
  );
  const scId =
    shot.scene_cast_id ||
    matchingScene?.location_cast_id ||
    project.value.scenes[0]?.location_cast_id ||
    "";
  if (!scId) return "";
  const scRec = castItems.value.find((c) => c.id === scId);
  const firstImg = scRec?.images?.[0];
  const fname = firstImg?.filename || firstImg?.id || "";
  if (scRec && fname) {
    try {
      const res = await colabOneGetAnimeCastImage(scRec.id, fname);
      if (res?.data_url) return res.data_url;
    } catch {
      // ignore
    }
  }
  return "";
}

async function collectCastReferenceDataUrls(shot: ColabOneAnimeShotSpec): Promise<string[]> {
  const charRefs = await collectShotCharacterRefDataUrls(shot);
  const sceneRef = await resolveShotSceneRefDataUrl(shot);
  return (sceneRef ? [...charRefs, sceneRef] : charRefs).slice(0, 10);
}

function ensureKeyframeEngineReady(): boolean {
  const eng = project.value.keyframe_engine || "qwen21";
  if (eng === "api_volcengine") {
    if (!volcImageReady.value) {
      emit("notify", "请先配置字节火山方舟 Seedream API Key", "warning");
      emit("open-provider-config", "volcengine");
      return false;
    }
    return true;
  }
  if (eng === "api_openai") {
    if (!openaiImageReady.value) {
      emit("notify", "请先配置 OpenAI 官方/兼容 API Key", "warning");
      emit("open-provider-config", "openai");
      return false;
    }
    return true;
  }
  if (!canUseGpu.value) {
    emit(
      "notify",
      "当前云端 GPU 未启动；你可以启动 GPU，或在「高级配置」中把关键帧引擎切换为 Seedream / OpenAI 零显卡生成关键帧。",
      "warning",
    );
    return false;
  }
  return true;
}

function findShotByIdOrIndex(shotRef: string | number): ColabOneAnimeShotSpec | undefined {
  if (typeof shotRef === "string") {
    return project.value.shots.find((s) => s.shot_id === shotRef);
  }
  return project.value.shots[shotRef];
}

async function handleGenerateShotKeyframe(
  shotRef: number | string,
  slot: "start" | "end" = "start",
): Promise<boolean> {
  if (!ensureKeyframeEngineReady()) return false;
  const shot = findShotByIdOrIndex(shotRef);
  if (!shot) return false;
  const shotId = shot.shot_id;
  const prompt = (shot.visual_prompt || shot.title || "").trim();
  if (!prompt) {
    emit("notify", "请先填写该镜头的画面描述", "warning");
    return false;
  }
  const myGen = projectSessionGen;
  shotBusyMap.value = { ...shotBusyMap.value, [shotId]: true };
  try {
    const refs = await collectCastReferenceDataUrls(shot);
    if (myGen !== projectSessionGen) return false;
    const liveShotBeforeGen = project.value.shots.find((s) => s.shot_id === shotId);
    if (!liveShotBeforeGen) return false;
    const res = await colabOneGenerateAnimeKeyframe({
      shot_id: shotId,
      engine: project.value.keyframe_engine || "qwen21",
      anime_style: project.value.anime_style,
      aspect_ratio: project.value.aspect_ratio,
      precision_mode: project.value.precision_mode,
      prompt:
        slot === "end"
          ? `${prompt}, final ending pose after action completes`
          : prompt,
      reference_images:
        slot === "end" && liveShotBeforeGen.start_keyframe
          ? [liveShotBeforeGen.start_keyframe, ...refs].slice(0, 10)
          : refs,
      seed: slot === "end" ? (liveShotBeforeGen.seed || 202601) + 99 : liveShotBeforeGen.seed || 202601,
    });
    if (myGen !== projectSessionGen) return false;
    const liveShotAfterGen = project.value.shots.find((s) => s.shot_id === shotId);
    if (!liveShotAfterGen) return false;
    if (res?.data_url) {
      if (slot === "end") {
        liveShotAfterGen.end_keyframe = res.data_url;
      } else {
        liveShotAfterGen.start_keyframe = res.data_url;
      }
      emit("notify", `分镜 ${shotId} 关键帧已生成`, "success");
      return true;
    }
    return false;
  } catch (err) {
    if (myGen !== projectSessionGen) return false;
    emit(
      "notify",
      err instanceof Error ? err.message : `分镜 ${shotId} 关键帧生成失败`,
      "error",
    );
    return false;
  } finally {
    if (myGen === projectSessionGen) {
      shotBusyMap.value = { ...shotBusyMap.value, [shotId]: false };
    }
  }
}

async function handleBatchGenerateMissingKeyframes() {
  if (storyboardBusy.value || !ensureKeyframeEngineReady()) return;
  const targetShotIds = project.value.shots
    .filter((s) => !s.start_keyframe && (s.visual_prompt || "").trim())
    .map((s) => s.shot_id);
  if (!targetShotIds.length) {
    emit("notify", "所有分镜已有关键帧（或缺少画面描述）", "info");
    return;
  }
  const myGen = projectSessionGen;
  batchKfLoading.value = true;
  let succeeded = 0;
  try {
    for (const shotId of targetShotIds) {
      if (myGen !== projectSessionGen) break;
      if (await handleGenerateShotKeyframe(shotId, "start")) {
        succeeded += 1;
      }
    }
    if (myGen !== projectSessionGen) return;
    if (succeeded === targetShotIds.length) {
      emit("notify", `已完成 ${succeeded} 个分镜的关键帧批量生成`, "success");
    } else if (succeeded > 0) {
      emit("notify", `已完成 ${succeeded}/${targetShotIds.length} 个分镜关键帧生成`, "warning");
    }
  } finally {
    batchKfLoading.value = false;
  }
}

async function openSurgicalEditModal(shotRef: number | string, slot: "start" | "end") {
  const shot = findShotByIdOrIndex(shotRef);
  if (!shot || !shot.start_keyframe) {
    emit("notify", "请先生成或上传该镜头的首帧关键帧后再进行局部精修", "warning");
    return;
  }
  const myGen = projectSessionGen;
  const shotId = shot.shot_id;
  const refs = (await collectCastReferenceDataUrls(shot)).slice(0, 2);
  if (myGen !== projectSessionGen) return;
  const liveShot = project.value.shots.find((s) => s.shot_id === shotId);
  if (!liveShot || !liveShot.start_keyframe) return;
  editModalShotId.value = shotId;
  editModalTargetSlot.value = slot;
  editModalSourceImage.value =
    slot === "end" && liveShot.end_keyframe ? liveShot.end_keyframe : liveShot.start_keyframe;
  editModalRefs.value = refs;
  editModalInitialInstruction.value =
    slot === "end"
      ? "保持同一角色与背景，将角色姿势调整为挥剑完成后的收势动作，飘落花瓣与动态风效"
      : "保持同一角色服装与背景，把人物表情改成震惊张口，并加上经典动漫额头汗滴";
  editModalOpen.value = true;
}

function handleApplyEditedKeyframe(dataUrl: string) {
  if (!editModalShotId.value || !dataUrl) return;
  const shot = project.value.shots.find((s) => s.shot_id === editModalShotId.value);
  if (!shot) return;
  if (editModalTargetSlot.value === "end") {
    shot.end_keyframe = dataUrl;
  } else {
    shot.start_keyframe = dataUrl;
  }
  emit("notify", "已应用微调后的分镜关键帧", "success");
}

function addShot() {
  if (storyboardBusy.value) return;
  if (project.value.shots.length >= 64) {
    emit("notify", "单个剧集最多支持 64 个分镜", "warning");
    return;
  }
  const defSceneId = project.value.scenes[0]?.scene_id || "scene_1";
  const nextId = nextUniqueShotId(project.value.shots);
  project.value.shots.push(createEmptyShot(project.value.shots.length, defSceneId, nextId));
}

function duplicateShot(idx: number) {
  if (storyboardBusy.value) return;
  if (project.value.shots.length >= 64) {
    emit("notify", "单个剧集最多支持 64 个分镜", "warning");
    return;
  }
  const src = project.value.shots[idx];
  if (!src) return;
  const clone: ColabOneAnimeShotSpec = JSON.parse(JSON.stringify(src));
  clone.shot_id = nextUniqueShotId(project.value.shots);
  clone.title = `${src.title || "镜头"} (副本)`;
  clone.seed = (src.seed || 202601) + 101;
  project.value.shots.splice(idx + 1, 0, clone);
}

function moveShot(idx: number, delta: -1 | 1) {
  if (storyboardBusy.value) return;
  const next = idx + delta;
  if (next < 0 || next >= project.value.shots.length) return;
  const [item] = project.value.shots.splice(idx, 1);
  project.value.shots.splice(next, 0, item);
}

function removeShot(idx: number) {
  if (storyboardBusy.value) return;
  if (project.value.shots.length <= 1) {
    emit("notify", "剧集至少需要保留 1 个分镜", "warning");
    return;
  }
  project.value.shots.splice(idx, 1);
}

function addDialogueLine(shot: ColabOneAnimeShotSpec) {
  if ((shot.dialogues || []).length >= 4) {
    emit("notify", "单个分镜最多添加 4 条角色对白", "warning");
    return;
  }
  const preferredCast =
    castItems.value.find((c) => (shot.cast_ids || []).includes(c.id)) ||
    characterCast.value[0];
  shot.dialogues.push({
    speaker_id: preferredCast?.id || `spk_${shot.dialogues.length + 1}`,
    speaker_name: preferredCast?.name || `角色 ${shot.dialogues.length + 1}`,
    text_primary: "",
    text_secondary: "",
    language: preferredCast?.voice_language || "zh",
    tts_engine: preferredCast?.tts_engine || "indextts2",
    voice_preset: preferredCast?.voice_preset || "anime_zh_shonen",
    voice_prompt: preferredCast?.voice_prompt || "",
    emotion_prompt: "",
  });
  if (shot.dialogues.length >= 2 && shot.shot_type === "talking_single") {
    shot.shot_type = "talking_dual";
  }
}

function onDialogueSpeakerChange(line: ColabOneAnimeDialogueLine, castId: string) {
  const rec = castItems.value.find((c) => c.id === castId);
  if (!rec) return;
  line.speaker_id = rec.id;
  line.speaker_name = rec.name;
  if (rec.tts_engine) line.tts_engine = rec.tts_engine;
  if (rec.voice_preset) line.voice_preset = rec.voice_preset;
  if (rec.voice_language) line.language = rec.voice_language;
  if (rec.voice_prompt) line.voice_prompt = rec.voice_prompt;
}

function toggleSfxTag(shot: ColabOneAnimeShotSpec, tagId: string) {
  const list = Array.isArray(shot.anime_sfx_tags) ? [...shot.anime_sfx_tags] : [];
  const idx = list.indexOf(tagId);
  if (idx >= 0) {
    list.splice(idx, 1);
  } else {
    list.push(tagId);
  }
  shot.anime_sfx_tags = list;
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("读取本地文件失败"));
    reader.readAsDataURL(file);
  });
}

function triggerKeyframeUpload(shotIdx: number, slot: "start" | "end") {
  const shotId = project.value.shots[shotIdx]?.shot_id || "";
  if (!shotId) return;
  kfUploadTarget.value = { shotId, slot, gen: projectSessionGen };
  kfUploadInputRef.value?.click();
}

async function onKeyframeUploadChange(evt: Event) {
  const input = evt.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  const target = kfUploadTarget.value;
  kfUploadTarget.value = null;
  if (!file || !target) return;
  try {
    const url = await readFileAsDataUrl(file);
    if (target.gen !== projectSessionGen) return;
    const shot = project.value.shots.find((s) => s.shot_id === target.shotId);
    if (shot) {
      if (target.slot === "end") {
        shot.end_keyframe = url;
      } else {
        shot.start_keyframe = url;
      }
    }
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "上传关键帧失败", "error");
  }
}

async function onCustomBgmUploadChange(evt: Event) {
  const input = evt.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  const myGen = projectSessionGen;
  if (!file || !project.value.scenes[0]) return;
  try {
    const dataUrl = await readFileAsDataUrl(file);
    if (myGen !== projectSessionGen || !project.value.scenes[0]) return;
    project.value.scenes[0].bgm_audio = dataUrl;
    project.value.scenes[0].bgm_filename = file.name;
    project.value.scenes[0].bgm_mode = "custom_audio";
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "读取自定义 BGM 失败", "error");
  }
}

function triggerSfxUpload(shotIdx: number) {
  const shotId = project.value.shots[shotIdx]?.shot_id || "";
  if (!shotId) return;
  sfxUploadTarget.value = { shotId, gen: projectSessionGen };
  sfxUploadInputRef.value?.click();
}

async function onCustomSfxUploadChange(evt: Event) {
  const input = evt.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  const target = sfxUploadTarget.value;
  sfxUploadTarget.value = null;
  if (!file || !target) return;
  try {
    const dataUrl = await readFileAsDataUrl(file);
    if (target.gen !== projectSessionGen) return;
    const shot = project.value.shots.find((s) => s.shot_id === target.shotId);
    if (!shot) return;
    shot.custom_sfx_audio = dataUrl;
    shot.custom_sfx_filename = file.name;
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "读取自定义音效失败", "error");
  }
}

async function openCacheManager() {
  cacheModalOpen.value = true;
  if (!canUseGpu.value) {
    cacheGroups.value = [];
    return;
  }
  cacheLoading.value = true;
  selectedCacheGroups.value = [];
  try {
    const res = await colabOneGetAnimeCacheStatus();
    cacheGroups.value = res.groups || [];
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "获取远端模型缓存失败", "error");
  } finally {
    cacheLoading.value = false;
  }
}

async function handleClearSelectedCache() {
  if (!selectedCacheGroups.value.length) return;
  cacheClearing.value = true;
  try {
    const res = await colabOneClearAnimeCache(selectedCacheGroups.value);
    emit(
      "notify",
      `已清理 ${res.removed_files} 个远端模型文件，释放 ${formatBytesGB(res.freed_bytes)} 空间`,
      "success",
    );
    await openCacheManager();
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "清理缓存失败", "error");
  } finally {
    cacheClearing.value = false;
  }
}

async function handleSyncAndRenderEpisode() {
  if (submitting.value) return;
  if (!project.value.shots.length) {
    emit("notify", "请至少添加 1 个分镜", "warning");
    return;
  }
  const myGen = projectSessionGen;
  submitInlineNotice.value = null;
  submitting.value = true;
  try {
    const saved = await handleSaveProject(true);
    if (myGen !== projectSessionGen) return;
    if (!canUseGpu.value) {
      const msg =
        "整集分镜已自动保存，但远端 Colab GPU 尚未就绪。请先启动 GPU 实例，再点击「同步分镜并一键渲染整集」。";
      submitInlineNotice.value = { tone: "warning", text: msg };
      emit("notify", msg, "warning");
      return;
    }
    const baseProj = saved || project.value;

    const rawScenes =
      Array.isArray(baseProj.scenes) && baseProj.scenes.length > 0
        ? baseProj.scenes
        : createDefaultProject().scenes;
    const seenSceneIds = new Set<string>();
    const cleanScenes: Array<Record<string, unknown>> = [];
    for (let si = 0; si < Math.min(rawScenes.length, 32); si += 1) {
      const sc = rawScenes[si];
      let scId = sanitizeSafeSlug(sc.scene_id, `scene_${si + 1}`);
      while (seenSceneIds.has(scId)) {
        scId = `scene_${si + 1}_${seenSceneIds.size + 1}`;
      }
      seenSceneIds.add(scId);
      const bgmMode =
        sc.bgm_mode === "custom_audio" || sc.bgm_mode === "none"
          ? sc.bgm_mode
          : "ace_step_1_5";
      const bpm = Math.max(40, Math.min(220, Math.round(Number(sc.bgm_bpm) || 96)));
      const bgmSeed = Math.max(
        0,
        Math.min(2147483647, Math.round(Number(sc.bgm_seed) || 1024)),
      );
      cleanScenes.push({
        scene_id: scId,
        title: String(sc.title || `场景 ${si + 1}`).slice(0, 160),
        location_image: String(sc.location_image || ""),
        bgm_mode: bgmMode,
        bgm_prompt: String(sc.bgm_prompt || "").slice(0, 800),
        bgm_bpm: bpm,
        bgm_audio: String(sc.bgm_audio || ""),
        bgm_seed: bgmSeed,
      });
    }
    const defaultSceneId = String(cleanScenes[0]?.scene_id || "scene_1");

    const validShotTypes = new Set([
      "talking_single",
      "talking_dual",
      "action_i2v",
      "action_flf2v",
      "parallax_25d",
      "establishing",
    ]);
    const validOverrides = new Set([
      "",
      "auto",
      "anisora_v32",
      "wan22_i2v",
      "wan22_s2v",
      "infinitetalk",
      "ltx23",
      "parallax_25d",
    ]);

    const seenShotIds = new Set<string>();
    const hydratedShots: Array<Record<string, unknown>> = [];
    for (let idx = 0; idx < Math.min(baseProj.shots.length, 64); idx += 1) {
      const shot = baseProj.shots[idx];
      let shotId = sanitizeSafeSlug(
        shot.shot_id,
        `shot_${String(idx + 1).padStart(2, "0")}`,
      );
      while (seenShotIds.has(shotId)) {
        shotId = `shot_${String(idx + 1).padStart(2, "0")}_${seenShotIds.size + 1}`;
      }
      seenShotIds.add(shotId);
      const scId = sanitizeSafeSlug(shot.scene_id, defaultSceneId);
      const castRefs = await collectShotCharacterRefDataUrls(shot);
      const sceneRef = await resolveShotSceneRefDataUrl(shot);
      const hydratedDialogues: Array<Record<string, unknown>> = [];
      for (const line of (shot.dialogues || []).slice(0, 4)) {
        if (!String(line.text_primary || "").trim()) continue;
        let voiceRefAudio = String(line.voice_ref_audio || "");
        const rec = castItems.value.find((c) => c.id === line.speaker_id);
        if (!voiceRefAudio && rec?.has_voice_ref && rec.voice_ref_filename) {
          try {
            const vres = await colabOneGetAnimeCastVoiceAudio(
              rec.id,
              rec.voice_ref_filename,
            );
            if (vres?.data_url) voiceRefAudio = vres.data_url;
          } catch {
            // fallback to preset
          }
        }
        const voiceRefText = String(
          line.voice_ref_text || (voiceRefAudio ? rec?.voice_ref_text || "" : ""),
        ).slice(0, 600);
        const lang =
          line.language === "ja" || line.language === "en" ? line.language : "zh";
        hydratedDialogues.push({
          speaker_id: String(line.speaker_id || "").slice(0, 80),
          speaker_name: String(line.speaker_name || "").slice(0, 120),
          text_primary: String(line.text_primary || "").slice(0, 1200),
          text_secondary: String(line.text_secondary || "").slice(0, 1200),
          language: lang,
          tts_engine: String(line.tts_engine || rec?.tts_engine || "indextts2").slice(0, 80),
          voice_preset: String(
            line.voice_preset || rec?.voice_preset || "anime_zh_shonen",
          ).slice(0, 64),
          voice_prompt: String(line.voice_prompt || rec?.voice_prompt || "").slice(0, 600),
          voice_ref_audio: voiceRefAudio,
          voice_ref_text: voiceRefText,
          emotion_prompt: String(line.emotion_prompt || "").slice(0, 240),
          emotion_ref_audio: String(line.emotion_ref_audio || ""),
        });
      }
      const rawOverride = String(shot.video_engine_override || "").trim().toLowerCase();
      const rawShotType = String(shot.shot_type || "action_i2v").trim().toLowerCase();
      const dur = Math.max(1.5, Math.min(20.0, Number(shot.duration_seconds) || 4.0));
      const seed = Math.max(
        0,
        Math.min(2147483647, Math.round(Number(shot.seed) || 202601 + idx * 37)),
      );
      hydratedShots.push({
        shot_id: shotId,
        scene_id: seenSceneIds.has(scId) ? scId : defaultSceneId,
        title: String(shot.title || `镜头 ${idx + 1}`).slice(0, 160),
        shot_type: validShotTypes.has(rawShotType) ? rawShotType : "action_i2v",
        video_engine_override: validOverrides.has(rawOverride) ? rawOverride : "auto",
        cast_ids: Array.isArray(shot.cast_ids) ? shot.cast_ids.slice(0, 8).map(String) : [],
        cast_images: castRefs.slice(0, 12),
        scene_image: sceneRef,
        start_keyframe: String(shot.start_keyframe || ""),
        end_keyframe: String(shot.end_keyframe || ""),
        visual_prompt: String(shot.visual_prompt || "").slice(0, 4000),
        camera_motion: String(shot.camera_motion || "auto").slice(0, 120),
        duration_seconds: dur,
        dialogues: hydratedDialogues,
        sfx_prompt: String(shot.sfx_prompt || "").slice(0, 600),
        anime_sfx_tags: Array.isArray(shot.anime_sfx_tags)
          ? shot.anime_sfx_tags.slice(0, 8).map(String)
          : [],
        custom_sfx_audio: String(shot.custom_sfx_audio || ""),
        seed,
      });
    }

    const episodePayload: Record<string, unknown> = {
      project_id: sanitizeSafeSlug(baseProj.id, `ep_${Date.now()}`),
      title: String(baseProj.title || "2D 动漫剧集").slice(0, 160),
      anime_style: baseProj.anime_style === "cn_cinematic" ? "cn_cinematic" : "jp_cel",
      aspect_ratio: baseProj.aspect_ratio === "9:16" ? "9:16" : "16:9",
      target_fps: Math.max(12, Math.min(30, Math.round(Number(baseProj.target_fps) || 24))),
      // Remote render schema accepts qwen21 | minimax_h3 | colab_flux2 for missing-keyframe synthesis;
      // shots that already pre-generated keyframes via Seedream/OpenAI use start_keyframe directly.
      keyframe_engine:
        baseProj.keyframe_engine === "minimax_h3"
          ? "minimax_h3"
          : baseProj.keyframe_engine === "colab_flux2"
            ? "colab_flux2"
            : "qwen21",
      video_engine: baseProj.video_engine || "wan_hybrid",
      precision_mode:
        baseProj.precision_mode === "bf16_hybrid" || baseProj.precision_mode === "fp8_fast"
          ? baseProj.precision_mode
          : "auto",
      sfx_engine:
        baseProj.sfx_engine === "hunyuan_foley" ||
        baseProj.sfx_engine === "mmaudio_v2" ||
        baseProj.sfx_engine === "off"
          ? baseProj.sfx_engine
          : "auto",
      upscale_mode:
        baseProj.upscale_mode === "flashvsr_plus" || baseProj.upscale_mode === "none"
          ? baseProj.upscale_mode
          : "anime_2x_sharp",
      deflicker_enabled: Boolean(baseProj.deflicker_enabled),
      subtitle_mode:
        baseProj.subtitle_mode === "zh" ||
        baseProj.subtitle_mode === "ja" ||
        baseProj.subtitle_mode === "none"
          ? baseProj.subtitle_mode
          : "bilingual_zh_ja",
      subtitle_burn_in: Boolean(baseProj.subtitle_burn_in),
      export_stems_pack: Boolean(baseProj.export_stems_pack),
      scenes: cleanScenes,
      shots: hydratedShots,
    };

    if (myGen !== projectSessionGen) return;
    emit("submit-episode", episodePayload);
    emit("update:open", false);
  } catch (err) {
    if (myGen !== projectSessionGen) return;
    emit("notify", err instanceof Error ? err.message : "同步剧集分镜失败", "error");
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <AModal
    :open="open"
    :width="'min(97vw, 1380px)'"
    :centered="true"
    :footer="null"
    :z-index="1055"
    wrap-class-name="co-anime-sb-modal-wrap"
    @update:open="(val) => emit('update:open', val)"
  >
    <template #title>
      <div class="co-sb-modal-head">
        <div class="co-sb-modal-head-left">
          <PhFilmSlate :size="19" weight="duotone" class="co-sb-accent-icon" />
          <span>{{ t("anime.storyboardTitle") }}</span>
          <ColabOneHelpBadge
            title="小白 3 步快速出片"
            content="按顶部步骤条顺序操作，3 步就能做出一集 2D 动漫："
            :items="[
              { label: '第 1 步 · 剧本与全局设定', desc: '选好画风与画幅，粘贴故事大纲（或点现成示例故事）让 AI 导演一键拆出分镜与台词。' },
              { label: '第 2 步 · 分镜与关键帧', desc: '为每个镜头绑定角色定妆照、生成或微调首帧关键帧，编辑对白与镜头动作。' },
              { label: '第 3 步 · 配乐与整集渲染', desc: '配置场景背景音乐并预览全集摘要，确认后一键渲染整集 MP4！' }
            ]"
            tip="已保存的历史剧集收纳在右上角「已保存剧集」抽屉中，随时打开切换或复用。"
          />
        </div>
        <div class="co-sb-modal-head-actions">
          <AButton
            size="small"
            class="co-sb-head-drawer-btn"
            data-testid="storyboard-open-projects-btn"
            @click="openProjectsDrawer"
          >
            <template #icon><PhStack :size="14" weight="duotone" /></template>
            <span>已保存剧集</span>
            <span class="co-sb-head-count-pill">{{ projectList.length }}</span>
          </AButton>
          <AButton
            size="small"
            type="primary"
            ghost
            data-testid="storyboard-open-cast-btn"
            @click="emit('open-cast', { category: 'character', startNew: false })"
          >
            <template #icon><PhUserFocus :size="14" /></template>
            <span>{{ t("anime.openCastStudioBtn") }}</span>
            <span class="co-sb-head-count-pill">{{ castItems.length }}</span>
          </AButton>
          <AButton v-if="!shareMode" size="small" @click="openCacheManager">
            <template #icon><PhHardDrives :size="14" /></template>
            {{ t("anime.cacheManageBtn") }}
          </AButton>
          <AButton
            v-if="!externalApiDisabled"
            size="small"
            @click="emit('open-provider-config')"
          >
            <template #icon><PhKey :size="13" /></template>
            配置第三方 API
          </AButton>
        </div>
      </div>
    </template>

    <div class="co-anime-sb-shell" data-testid="anime-storyboard-modal">
      <!-- Top Full-Width Guided Wizard Stepper -->
      <ColabOneWizardStepper
        :steps="wizardSteps"
        :active-id="activeStepId"
        test-id="anime-sb-stepper"
        step-test-id-prefix="anime-sb-step"
        @select="goToStep"
      />

      <AAlert
        v-if="submitInlineNotice"
        :type="submitInlineNotice.tone"
        show-icon
        closable
        :message="submitInlineNotice.text"
        style="margin: 8px 16px 0"
        data-testid="storyboard-submit-inline-notice"
        @close="submitInlineNotice = null"
      />

      <!-- Scrollable Region on Mobile (Episode Context Bar + Step Content); Desktop keeps Bar Fixed -->
      <div ref="sbMainScrollRef" class="co-anime-sb-main">
        <!-- Compact Episode Context Bar -->
        <header class="co-anime-sb-topbar">
        <div class="co-anime-sb-proj-controls">
          <span
            class="co-sb-mode-pill"
            :class="project.id ? 'is-edit' : 'is-new'"
          >
            {{ project.id ? "已保存剧集" : "新建剧集" }}
          </span>
          <AInput
            v-model:value="project.title"
            size="small"
            class="co-anime-sb-title-input"
            placeholder="剧集标题"
            data-testid="storyboard-title-input"
          />
          <span class="co-sb-step-progress-pill">
            第 {{ activeStepIndex + 1 }}/{{ wizardSteps.length }} 步 ·
            {{ activeStepMeta?.title }}
          </span>
        </div>

        <div class="co-anime-sb-top-actions">
          <AButton
            v-if="Boolean(project.id)"
            size="small"
            type="primary"
            ghost
            :disabled="storyboardBusy"
            data-testid="storyboard-new-project-btn"
            @click="requestNewProject(false)"
          >
            <template #icon><PhPlus :size="13" /></template>
            {{ t("anime.projectNewBtn") }}
          </AButton>
          <APopconfirm
            v-else-if="hasDraftContent"
            title="确定清空当前剧集草稿并重新开始吗？"
            ok-text="清空重置"
            cancel-text="取消"
            :ok-button-props="{ danger: true }"
            :overlay-style="{ zIndex: 1072 }"
            :disabled="storyboardBusy"
            @confirm="handleNewProject(false)"
          >
            <AButton
              size="small"
              type="text"
              :disabled="storyboardBusy"
              data-testid="storyboard-reset-draft-btn"
            >
              <template #icon><PhArrowCounterClockwise :size="13" /></template>
              重置草稿
            </AButton>
          </APopconfirm>
          <APopconfirm
            v-if="project.id"
            title="确定删除当前剧集工程？"
            ok-text="删除"
            cancel-text="取消"
            :ok-button-props="{ danger: true }"
            :overlay-style="{ zIndex: 1072 }"
            :disabled="storyboardBusy"
            @confirm="handleDeleteCurrentProject"
          >
            <AButton size="small" danger type="text" title="删除当前剧集" :disabled="storyboardBusy">
              <template #icon><PhTrash :size="13" /></template>
            </AButton>
          </APopconfirm>
        </div>
      </header>

      <div ref="scrollBodyRef" class="co-anime-sb-scroll-body">
        <!-- STEP 1: Script, Cast Readiness & Global Config -->
        <div
          v-if="activeStepId === 'script'"
          class="co-sb-step-panel"
          data-testid="storyboard-panel-script"
        >
        <!-- Core Beginner Global Config Bar (3 intuitive essentials + Collapsible Advanced Drawer) -->
        <section class="co-anime-sb-global-card">
          <div class="co-anime-sb-core-row">
            <div class="co-anime-sb-mini-field">
              <span class="co-sb-label-row">
                <span>2D 画风</span>
                <ColabOneHelpBadge
                  title="2D 画风怎么选？"
                  content="决定整集动漫的视觉绘画风格，后台会自动加入画风约束避免变成 3D 塑料感。"
                  :items="[
                    { label: '日系赛璐璐', desc: '最经典的日本 TV 番剧风格：线条锐利清晰、色块平涂干净明快（类似常见热血/日常日漫）。' },
                    { label: '国漫厚涂光影', desc: '精致国漫电影/壁纸风格：层层笔触与光影渐变、大片打光和氛围感强。' }
                  ]"
                  tip="新手推荐：想线条最稳不易糊，直接选默认的「日系赛璐璐」。"
                />
              </span>
              <ASelect
                v-model:value="project.anime_style"
                size="small"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="jp_cel">日系赛璐璐（清晰线稿 · 经典日漫风）</ASelectOption>
                <ASelectOption value="cn_cinematic">国漫厚涂光影（精致光影 · 电影质感）</ASelectOption>
              </ASelect>
            </div>

            <div class="co-anime-sb-mini-field">
              <span class="co-sb-label-row">
                <span>画幅</span>
                <ColabOneHelpBadge
                  title="视频画幅比例"
                  :items="[
                    { label: '16:9 横屏番剧', desc: '电脑/电视/B站/YouTube 常见横屏动画比例（1920×1080）。' },
                    { label: '9:16 竖屏漫剧', desc: '抖音/小红书/短视频平台全屏竖版漫剧比例（1080×1920）。' }
                  ]"
                />
              </span>
              <ASelect
                v-model:value="project.aspect_ratio"
                size="small"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="16:9">16:9 横屏番剧</ASelectOption>
                <ASelectOption value="9:16">9:16 竖屏漫剧</ASelectOption>
              </ASelect>
            </div>

            <div class="co-anime-sb-mini-field">
              <span class="co-sb-label-row">
                <span>字幕模式</span>
                <ColabOneHelpBadge
                  title="动漫描边字幕显示方式"
                  content="控制成品视频里的双语/单语字幕样式，会自动避开手机和横屏安全区。"
                />
              </span>
              <ASelect
                v-model:value="project.subtitle_mode"
                size="small"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="bilingual_zh_ja">中日双语</ASelectOption>
                <ASelectOption value="zh">仅中文</ASelectOption>
                <ASelectOption value="ja">仅日文</ASelectOption>
                <ASelectOption value="none">关闭字幕</ASelectOption>
              </ASelect>
            </div>

            <div class="co-sb-adv-trigger-col">
              <button
                type="button"
                class="co-sb-adv-toggle-btn"
                :class="{ 'is-open': globalAdvancedOpen }"
                data-testid="storyboard-global-advanced-toggle"
                @click="globalAdvancedOpen = !globalAdvancedOpen"
              >
                <PhSlidersHorizontal :size="14" />
                <span>高级配置</span>
                <PhCaretDown v-if="globalAdvancedOpen" :size="12" />
                <PhCaretRight v-else :size="12" />
              </button>
              <span class="co-sb-adv-summary" :title="globalAdvancedSummary">
                {{ globalAdvancedSummary }}
              </span>
            </div>
          </div>

          <!-- Collapsible Global Advanced Settings -->
          <div
            v-if="globalAdvancedOpen"
            class="co-anime-sb-global-advanced"
            data-testid="storyboard-global-advanced-body"
          >
            <div class="co-anime-sb-mini-field">
              <span class="co-sb-label-row">
                <span>关键帧引擎</span>
                <ColabOneHelpBadge
                  title="什么是关键帧引擎？"
                  content="每个镜头动起来之前，先画出第一张高精度 2D 定格画面（关键帧）。"
                  :items="[
                    { label: 'Qwen-Image-2.1（推荐）', desc: '云端开源，2D 线条极佳，支持多张定妆照同时锁脸。' },
                    { label: 'MiniMax-H3', desc: '云端 6 步极速出图，多人同框构图稳。' },
                    { label: 'FLUX.2 [dev]', desc: '云端开源，更偏电影厚涂与丰富光影细节。' },
                    { label: 'Seedream / OpenAI API', desc: '零 GPU 官方 API，不开显卡也能先预览精修每条分镜关键帧！' }
                  ]"
                />
              </span>
              <ASelect
                v-model:value="project.keyframe_engine"
                size="small"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="qwen21">Qwen-Image-2.1（云端默认）</ASelectOption>
                <ASelectOption value="minimax_h3">MiniMax-H3（云端极速）</ASelectOption>
                <ASelectOption value="colab_flux2">FLUX.2 [dev]（云端厚涂）</ASelectOption>
                <ASelectOption
                  v-if="!externalApiDisabled"
                  value="api_volcengine"
                >
                  火山方舟 Seedream（零 GPU API）
                </ASelectOption>
                <ASelectOption
                  v-if="!externalApiDisabled"
                  value="api_openai"
                >
                  OpenAI 官方/兼容（零 GPU API）
                </ASelectOption>
              </ASelect>
            </div>

            <div class="co-anime-sb-mini-field">
              <span class="co-sb-label-row">
                <span>视频路由</span>
                <ColabOneHelpBadge
                  title="视频路由策略是什么意思？"
                  content="不同镜头最擅长的 AI 视频模型不同。选「旗舰智能路由」时，系统会自动把打斗分给 AniSora、单人说话分给 Wan2.2-S2V、双人对话分给 InfiniteTalk，省心又稳。"
                />
              </span>
              <ASelect
                v-model:value="project.video_engine"
                size="small"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="wan_hybrid">旗舰智能路由（推荐）</ASelectOption>
                <ASelectOption value="anisora_v32">Index-AniSora V3.2</ASelectOption>
                <ASelectOption value="wan22_s2v">Wan2.2-S2V 14B</ASelectOption>
                <ASelectOption value="infinitetalk">InfiniteTalk</ASelectOption>
                <ASelectOption value="ltx23">LTX-2.3 22B（懒加载）</ASelectOption>
                <ASelectOption value="parallax_25d">2.5D 轻动态视差</ASelectOption>
              </ASelect>
            </div>

            <div class="co-anime-sb-mini-field">
              <span class="co-sb-label-row">
                <span>显存/内存协同</span>
                <ColabOneHelpBadge
                  title="显存与内存协同卸载"
                  content="自动根据你当前的 Colab GPU 显存大小切换满血 BF16 或省显存 FP8 精度，防止爆显存报错。一般保持「自动自适应」即可。"
                />
              </span>
              <ASelect
                v-model:value="project.precision_mode"
                size="small"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="auto">自动自适应（推荐）</ASelectOption>
                <ASelectOption value="bf16_hybrid">强制 BF16 内存卸载</ASelectOption>
                <ASelectOption value="fp8_fast">FP8 极速省显存</ASelectOption>
              </ASelect>
            </div>

            <div class="co-anime-sb-mini-field">
              <span class="co-sb-label-row">
                <span>拟音 SFX</span>
                <ColabOneHelpBadge
                  title="什么是拟音 SFX（Foley）？"
                  content="AI 根据画面自动配上的环境声与动作音效（如下雨声、拔剑金属声、脚步声），让动漫更有临场感。"
                />
              </span>
              <ASelect
                v-model:value="project.sfx_engine"
                size="small"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="auto">自动选择（推荐）</ASelectOption>
                <ASelectOption value="hunyuan_foley">HunyuanVideo-Foley</ASelectOption>
                <ASelectOption value="mmaudio_v2">MMAudio V2</ASelectOption>
                <ASelectOption value="off">关闭 AI 拟音</ASelectOption>
              </ASelect>
            </div>

            <div class="co-anime-sb-mini-field">
              <span class="co-sb-label-row">
                <span>2D 超分</span>
                <ColabOneHelpBadge
                  title="什么是 2D 超分（画质放大）？"
                  content="把视频模型生成的画面高清放大到 1080P，同时修复模糊边缘。"
                  :items="[
                    { label: '2x-AnimeSharpV4（推荐）', desc: '专为日漫赛璐璐优化，保护清晰线条不锯齿、速度极快。' },
                    { label: 'FlashVSR+ 扩散超分', desc: '偏国漫电影厚涂风格可选，光影质感更细腻但耗时稍长。' }
                  ]"
                />
              </span>
              <ASelect
                v-model:value="project.upscale_mode"
                size="small"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="anime_2x_sharp">2x-AnimeSharpV4（推荐）</ASelectOption>
                <ASelectOption value="flashvsr_plus">FlashVSR+（扩散超分）</ASelectOption>
                <ASelectOption value="none">关闭超分</ASelectOption>
              </ASelect>
            </div>

            <div class="co-anime-sb-toggles">
              <div class="co-anime-sb-toggle-item">
                <label>
                  <ASwitch v-model:checked="project.deflicker_enabled" size="small" />
                  <span>去闪烁</span>
                </label>
                <ColabOneHelpBadge
                  title="2D 去闪烁（Deflicker）"
                  content="平滑消除 AI 动画帧与帧之间色块和线条轻微抖动，建议保持开启。"
                />
              </div>
              <div class="co-anime-sb-toggle-item">
                <label>
                  <ASwitch v-model:checked="project.subtitle_burn_in" size="small" />
                  <span>烧录字幕</span>
                </label>
                <ColabOneHelpBadge
                  title="硬烧录动漫字幕"
                  content="开启后直接把动漫描边字幕压进 MP4 视频画面里，手机和网页播放都能直接看到。"
                />
              </div>
              <div class="co-anime-sb-toggle-item">
                <label>
                  <ASwitch v-model:checked="project.export_stems_pack" size="small" />
                  <span>导出分轨</span>
                </label>
                <ColabOneHelpBadge
                  title="导出单镜与四轨分轨音频"
                  content="除了整集成片 MP4 外，顺便打包每个独立镜头和「人声 / 音效 / 背景音乐」分轨 WAV，方便你导进剪映/PR 做二次精剪。"
                />
              </div>
            </div>
          </div>
        </section>

        <!-- Cast Readiness Summary Strip -->
        <section class="co-sb-cast-ready-strip">
          <div class="co-sb-cast-ready-left">
            <PhUserFocus :size="15" weight="duotone" class="co-sb-accent-icon" />
            <strong>已备定妆资产</strong>
            <span class="co-anime-sb-muted">
              角色 {{ characterCast.length }} · 场景 {{ sceneCast.length }} · 道具 {{ propCast.length }}
            </span>
            <span v-if="characterCast.length === 0" class="co-sb-cast-hint">
              （可选：先定妆主角，AI 拆镜时会自动把角色名与外观绑定进分镜）
            </span>
          </div>
          <AButton
            size="small"
            @click="emit('open-cast', { category: 'character', startNew: characterCast.length === 0 })"
          >
            <template #icon><PhUserPlus :size="13" /></template>
            {{ characterCast.length > 0 ? "管理角色与声优" : "去捏主角定妆" }}
          </AButton>
        </section>

        <!-- AI Director Script Breakdown -->
        <section class="co-anime-sb-director-box">
          <div class="co-anime-sb-director-head">
            <div class="co-anime-sb-director-title">
              <PhSparkle :size="15" weight="duotone" class="co-sb-accent-icon" />
              <strong>{{ t("anime.directorSectionTitle") }}</strong>
              <ColabOneHelpBadge
                title="AI 导演一键拆解剧本"
                content="把你的故事大纲或小说片段贴进来，AI 会自动帮你拆成多个分镜，写好每个镜头的画面、对白、情绪和配乐；就算没配置第三方 API 也可以离线拆解。"
              />
              <ATag :bordered="false" color="blue" class="co-anime-sb-director-tag">
                自动拆解画面、运镜、中日双语对白、情绪、SFX 与 BGM
              </ATag>
            </div>
          </div>

          <div class="co-anime-sb-director-body">
            <!-- Quick 1-Click Story Inspiration Chips for Beginners -->
            <div class="co-sb-story-chips-row">
              <span class="co-sb-story-chips-label">试试示例故事：</span>
              <button
                v-for="(preset, pIdx) in storyPresets"
                :key="pIdx"
                type="button"
                class="co-sb-story-chip"
                @click="applyStoryPreset(preset)"
              >
                {{ preset.title }}
              </button>
              <AButton
                v-if="!externalApiDisabled"
                size="small"
                type="link"
                :loading="aiStoriesLoading"
                @click="handleAIStoryIdeas"
              >
                <template #icon><PhSparkle :size="12" /></template>
                AI 换一批故事灵感
              </AButton>
            </div>

            <AInput.TextArea
              v-model:value="project.story_outline"
              :rows="5"
              placeholder="粘贴你的动漫大纲、漫剧剧本或小说片段（也可以直接点上方「试试示例故事」一键体验）"
            />
            <div class="co-anime-sb-director-bar">
              <label class="co-anime-sb-inline-ctrl">
                <span>分镜数</span>
                <AInputNumber
                  v-model:value="directorShotCount"
                  size="small"
                  :min="2"
                  :max="16"
                  style="width: 68px"
                />
              </label>
              <div class="co-anime-sb-inline-ctrl">
                <span>台词语言</span>
                <ASelect
                  v-model:value="directorLanguage"
                  size="small"
                  style="width: 120px"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption value="bilingual_zh_ja">中日双语</ASelectOption>
                  <ASelectOption value="zh">中文国漫</ASelectOption>
                  <ASelectOption value="ja">日语日番</ASelectOption>
                </ASelect>
              </div>
              <div class="co-anime-sb-inline-ctrl">
                <span class="co-sb-label-row">
                  <span>导演模型</span>
                  <ColabOneHelpBadge
                    title="导演拆镜模型"
                    content="选择谁来帮你的故事拆成分镜脚本：配置了 OpenAI 或火山方舟时会用大模型智能编剧，没配置时自动用内置离线拆解。"
                  />
                </span>
                <ASelect
                  v-model:value="directorProvider"
                  size="small"
                  style="width: 190px"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption value="auto" :disabled="externalApiDisabled">
                    自动（优先已配 LLM）
                  </ASelectOption>
                  <ASelectOption value="openai" :disabled="externalApiDisabled">
                    OpenAI
                  </ASelectOption>
                  <ASelectOption value="volcengine" :disabled="externalApiDisabled">
                    火山引擎 Ark
                  </ASelectOption>
                  <ASelectOption value="offline">内置离线拆解</ASelectOption>
                </ASelect>
              </div>
              <AButton
                type="primary"
                size="small"
                :loading="directorLoading"
                data-testid="storyboard-director-run-btn"
                @click="handleDirectorBreakdown"
              >
                <template #icon><PhMagicWand :size="14" /></template>
                {{ t("anime.directorRunBtn") }}
              </AButton>
            </div>
          </div>
        </section>
        </div>

        <!-- STEP 2: Storyboard Shot Timeline & Keyframes -->
        <div
          v-else-if="activeStepId === 'shots'"
          class="co-sb-step-panel"
          data-testid="storyboard-panel-shots"
        >
        <!-- Storyboard Shot List Toolbar -->
        <div class="co-anime-sb-shots-head">
          <div class="co-anime-sb-shots-meta">
            <PhFilmSlate :size="16" weight="duotone" class="co-sb-accent-icon" />
            <strong>
              分镜时间线（共 {{ project.shots.length }} 镜 · 已备
              {{ keyframesReadyCount }}/{{ project.shots.length }} 帧 · 预估约
              {{ totalEstimatedSeconds.toFixed(1) }} 秒）
            </strong>
          </div>
          <div class="co-anime-sb-shots-actions">
            <AButton
              size="small"
              :loading="batchKfLoading"
              :disabled="storyboardBusy && !batchKfLoading"
              @click="handleBatchGenerateMissingKeyframes"
            >
              <template #icon><PhImage :size="14" /></template>
              {{ t("anime.batchKeyframeBtn") }}
            </AButton>
            <AButton size="small" type="primary" ghost :disabled="storyboardBusy" @click="addShot">
              <template #icon><PhPlus :size="14" /></template>
              {{ t("anime.addShotBtn") }}
            </AButton>
          </div>
        </div>

        <!-- Shot Cards List -->
        <div class="co-anime-sb-shots-scroll">
          <article
            v-for="(shot, sIdx) in project.shots"
            :key="shot.shot_id + '_' + sIdx"
            class="co-anime-shot-card"
          >
            <!-- Left Visual Keyframe Preview Column -->
            <div class="co-anime-shot-visual">
              <div class="co-anime-shot-badge-row">
                <ATag color="blue" :bordered="false">
                  #{{ sIdx + 1 }} · {{ shot.shot_id }}
                </ATag>
                <div class="co-anime-shot-order-btns">
                  <AButton
                    size="small"
                    type="text"
                    :disabled="sIdx === 0 || storyboardBusy"
                    @click="moveShot(sIdx, -1)"
                  >
                    <template #icon><PhArrowUp :size="12" /></template>
                  </AButton>
                  <AButton
                    size="small"
                    type="text"
                    :disabled="sIdx === project.shots.length - 1 || storyboardBusy"
                    @click="moveShot(sIdx, 1)"
                  >
                    <template #icon><PhArrowDown :size="12" /></template>
                  </AButton>
                  <AButton
                    size="small"
                    type="text"
                    :disabled="storyboardBusy"
                    @click="duplicateShot(sIdx)"
                  >
                    <template #icon><PhCopy :size="12" /></template>
                  </AButton>
                  <AButton
                    size="small"
                    type="text"
                    danger
                    :disabled="storyboardBusy"
                    @click="removeShot(sIdx)"
                  >
                    <template #icon><PhTrash :size="12" /></template>
                  </AButton>
                </div>
              </div>

              <div class="co-anime-kf-frame">
                <img
                  v-if="shot.start_keyframe"
                  :src="shot.start_keyframe"
                  :alt="shot.title"
                  class="co-anime-kf-img"
                  @click="lightboxActiveKey = `start-${sIdx}`"
                />
                <div v-else class="co-anime-kf-placeholder">
                  <PhImage :size="24" />
                  <span>待生成 2D 首帧关键帧</span>
                </div>
              </div>

              <div class="co-anime-kf-btn-row">
                <AButton
                  size="small"
                  type="primary"
                  ghost
                  :loading="Boolean(shotBusyMap[shot.shot_id])"
                  @click="handleGenerateShotKeyframe(sIdx, 'start')"
                >
                  <template #icon><PhMagicWand :size="12" /></template>
                  {{ t("anime.genKeyframeBtn") }}
                </AButton>
                <AButton
                  size="small"
                  :disabled="!shot.start_keyframe"
                  @click="openSurgicalEditModal(sIdx, 'start')"
                >
                  <template #icon><PhPaintBrush :size="12" /></template>
                  微调 / 局部改图
                </AButton>
                <AButton
                  size="small"
                  title="上传本地图片作为首帧"
                  @click="triggerKeyframeUpload(sIdx, 'start')"
                >
                  <template #icon><PhUploadSimple :size="12" /></template>
                </AButton>
              </div>

              <!-- Optional End Keyframe (for FLF2V Start+End interpolation) -->
              <div
                v-if="shot.shot_type === 'action_flf2v'"
                class="co-anime-end-kf-box"
              >
                <div class="co-anime-end-kf-head">
                  <span class="co-sb-label-row">
                    <span>尾帧（首尾帧过渡）</span>
                    <ColabOneHelpBadge
                      title="什么是首尾帧（FLF2V）？"
                      content="同时给定这个镜头的开头画面（首帧）和结束画面（尾帧），AI 会自动生成中间流畅的过渡动画。"
                    />
                  </span>
                  <div class="co-anime-end-kf-actions">
                    <AButton
                      size="small"
                      type="link"
                      @click="openSurgicalEditModal(sIdx, 'end')"
                    >
                      AI 生成/微调尾帧
                    </AButton>
                    <AButton
                      size="small"
                      type="link"
                      @click="triggerKeyframeUpload(sIdx, 'end')"
                    >
                      上传
                    </AButton>
                  </div>
                </div>
                <img
                  v-if="shot.end_keyframe"
                  :src="shot.end_keyframe"
                  alt="尾帧"
                  class="co-anime-kf-img is-small"
                  @click="lightboxActiveKey = `end-${sIdx}`"
                />
              </div>
            </div>

            <!-- Right Shot Configuration Column (Core Up Front + Per-Card Advanced Drawer) -->
            <div class="co-anime-shot-config">
              <!-- Core Row: Cast Selection + Direct "Create Character" Button -->
              <div class="co-sb-shot-cast-row">
                <div class="co-anime-sb-mini-field" style="flex: 1">
                  <span class="co-sb-label-row">
                    <span>出场角色（绑定定妆照与声优）</span>
                    <ColabOneHelpBadge
                      title="绑定出场角色"
                      content="选中角色库里的主角后，系统会自动带入该角色的多视角定妆照（保持长相与服装一致）以及绑定的声优音色。"
                    />
                  </span>
                  <div class="co-sb-cast-picker-inline">
                    <ASelect
                      v-model:value="shot.cast_ids"
                      mode="multiple"
                      size="small"
                      placeholder="从角色库选择出场角色"
                      :max-tag-count="3"
                      :dropdown-match-select-width="false"
                      style="flex: 1"
                    >
                      <ASelectOption
                        v-for="c in characterCast"
                        :key="c.id"
                        :value="c.id"
                      >
                        {{ c.name }}
                      </ASelectOption>
                    </ASelect>
                    <AButton
                      size="small"
                      type="primary"
                      ghost
                      data-testid="shot-quick-create-cast-btn"
                      @click="
                        emit('open-cast', {
                          category: 'character',
                          startNew: true,
                          targetShotIdx: sIdx,
                        })
                      "
                    >
                      <template #icon><PhUserPlus :size="13" /></template>
                      捏新角色
                    </AButton>
                  </div>
                </div>
              </div>

              <!-- Core Visual Description -->
              <label class="co-anime-sb-mini-field">
                <span class="co-sb-label-row">
                  <span>画面与动作描述</span>
                  <ColabOneHelpBadge
                    title="画面描述怎么写效果最好？"
                    content="用大白话写清「谁 + 在哪 + 做什么动作 + 什么表情/光线」即可，中英文都支持。"
                  />
                </span>
                <AInput.TextArea
                  v-model:value="shot.visual_prompt"
                  :rows="2"
                  placeholder="例如：雨夜霓虹天台上，银发少女缓缓转头望向镜头，风吹起发丝，戏剧化逆光"
                />
              </label>

              <!-- Core Bilingual Dialogue Lines -->
              <div class="co-anime-shot-dialogue-box">
                <div class="co-anime-shot-subhead">
                  <span class="co-sb-label-row">
                    <span>角色对白与字幕（有对白自动配音对口型；加 2 条自动双人对手戏）</span>
                    <ColabOneHelpBadge
                      title="音频优先对口型"
                      content="系统会先按台词合成角色语音，再严格按语音节奏驱动角色嘴巴说话，并自动生成同步字幕。"
                    />
                  </span>
                  <AButton
                    size="small"
                    type="link"
                    @click="addDialogueLine(shot)"
                  >
                    <template #icon><PhPlus :size="12" /></template>
                    添加对白
                  </AButton>
                </div>

                <div
                  v-for="(line, dIdx) in shot.dialogues"
                  :key="dIdx"
                  class="co-anime-dialogue-row"
                >
                  <ASelect
                    :value="line.speaker_id"
                    size="small"
                    style="width: 120px"
                    placeholder="说话角色"
                    :dropdown-match-select-width="false"
                    @change="(val) => onDialogueSpeakerChange(line, String(val))"
                  >
                    <ASelectOption
                      v-for="c in characterCast"
                      :key="c.id"
                      :value="c.id"
                    >
                      {{ c.name }}
                    </ASelectOption>
                  </ASelect>
                  <AInput
                    v-model:value="line.text_primary"
                    size="small"
                    placeholder="主配音台词（中文或日文）"
                    style="flex: 1.4 1 160px; min-width: 140px"
                  />
                  <AInput
                    v-model:value="line.text_secondary"
                    size="small"
                    placeholder="双语对照副字幕（可选）"
                    style="flex: 1.1 1 140px; min-width: 120px"
                  />
                  <AInput
                    v-model:value="line.emotion_prompt"
                    size="small"
                    placeholder="语气情绪（如：激动/低语）"
                    style="width: 132px"
                  />
                  <AButton
                    size="small"
                    type="text"
                    danger
                    @click="shot.dialogues.splice(dIdx, 1)"
                  >
                    <template #icon><PhTrash :size="12" /></template>
                  </AButton>
                </div>
              </div>

              <!-- Collapsible Per-Shot Advanced Parameters -->
              <div class="co-sb-shot-adv-wrap">
                <button
                  type="button"
                  class="co-sb-shot-adv-toggle"
                  :data-testid="`shot-advanced-toggle-${sIdx}`"
                  @click="toggleShotAdvanced(shot.shot_id)"
                >
                  <span class="co-sb-shot-adv-left">
                    <PhCaretDown v-if="isShotAdvancedOpen(shot.shot_id)" :size="12" />
                    <PhCaretRight v-else :size="12" />
                    <span>进阶镜头设置（类型 / 场景 / 运镜 / 时长 / 拟音）</span>
                  </span>
                  <span class="co-sb-shot-adv-pills">
                    <ATag :bordered="false" class="co-sb-mini-tag">
                      {{ shotTypeShortLabel(shot.shot_type) }}
                    </ATag>
                    <ATag :bordered="false" class="co-sb-mini-tag">
                      {{ Number(shot.duration_seconds || 4).toFixed(1) }} 秒
                    </ATag>
                    <ATag :bordered="false" class="co-sb-mini-tag">
                      {{ cameraMotionShortLabel(shot.camera_motion) }}
                    </ATag>
                    <ATag
                      v-if="(shot.anime_sfx_tags || []).length > 0 || shot.sfx_prompt || shot.custom_sfx_filename"
                      color="purple"
                      :bordered="false"
                      class="co-sb-mini-tag"
                    >
                      含音效
                    </ATag>
                  </span>
                </button>

                <div
                  v-if="isShotAdvancedOpen(shot.shot_id)"
                  class="co-sb-shot-adv-body"
                  :data-testid="`shot-advanced-body-${sIdx}`"
                >
                  <div class="co-anime-shot-row-4">
                    <div class="co-anime-sb-mini-field">
                      <span class="co-sb-label-row">
                        <span>镜头类型与路由</span>
                        <ColabOneHelpBadge
                          title="镜头类型怎么选？"
                          :items="[
                            { label: '单人对白 / 双人对手戏', desc: '人物特写说话对口型专用。' },
                            { label: '动作/氛围', desc: '打斗、奔跑、风吹发丝等动态镜头。' },
                            { label: '首尾帧控制', desc: '固定开头和结尾两张图，中间自动过渡。' },
                            { label: '2.5D 轻动态视差', desc: '把 2D 插画分层做电影推拉，极速且零崩坏，适合旁白/漫剧。' }
                          ]"
                        />
                      </span>
                      <ASelect
                        v-model:value="shot.shot_type"
                        size="small"
                        :dropdown-match-select-width="false"
                      >
                        <ASelectOption
                          v-for="opt in shotTypeOptions"
                          :key="opt.value"
                          :value="opt.value"
                        >
                          {{ opt.label }}
                        </ASelectOption>
                      </ASelect>
                    </div>

                    <div class="co-anime-sb-mini-field">
                      <span class="co-sb-label-row">
                        <span>背景场景（可选）</span>
                        <ColabOneHelpBadge
                          title="绑定统一背景场景"
                          content="从场景库选一张背景图，同一场戏里多个镜头的建筑和天气就能保持完全一致。"
                        />
                      </span>
                      <div class="co-sb-cast-picker-inline">
                        <ASelect
                          v-model:value="shot.scene_cast_id"
                          size="small"
                          allow-clear
                          placeholder="默认场景"
                          :dropdown-match-select-width="false"
                          style="flex: 1"
                        >
                          <ASelectOption
                            v-for="sc in sceneCast"
                            :key="sc.id"
                            :value="sc.id"
                          >
                            {{ sc.name }}
                          </ASelectOption>
                        </ASelect>
                        <AButton
                          size="small"
                          type="text"
                          title="去场景库新建场景"
                          @click="
                            emit('open-cast', {
                              category: 'scene',
                              startNew: true,
                              targetShotIdx: sIdx,
                            })
                          "
                        >
                          <template #icon><PhPlus :size="12" /></template>
                        </AButton>
                      </div>
                    </div>

                    <div class="co-anime-sb-mini-field">
                      <span class="co-sb-label-row">
                        <span>运镜方式</span>
                        <ColabOneHelpBadge
                          title="什么是运镜？"
                          content="镜头摄像机的移动方式：比如慢慢推近特写、横向扫过场景，或环绕主角旋转。"
                        />
                      </span>
                      <ASelect
                        v-model:value="shot.camera_motion"
                        size="small"
                        :dropdown-match-select-width="false"
                      >
                        <ASelectOption
                          v-if="isCustomCameraMotion(shot.camera_motion)"
                          :value="shot.camera_motion"
                        >
                          自定义：{{ shot.camera_motion }}
                        </ASelectOption>
                        <ASelectOption
                          v-for="cm in cameraMotionPresets"
                          :key="cm.value"
                          :value="cm.value"
                        >
                          {{ cm.label }}
                        </ASelectOption>
                      </ASelect>
                    </div>

                    <label class="co-anime-sb-mini-field">
                      <span>时长(秒)</span>
                      <AInputNumber
                        v-model:value="shot.duration_seconds"
                        size="small"
                        :min="1.5"
                        :max="12"
                        :step="0.5"
                        style="width: 100%"
                      />
                    </label>
                  </div>

                  <!-- SFX Foley & Procedural Anime Cue Chips -->
                  <div class="co-anime-shot-sfx-row">
                    <AInput
                      v-model:value="shot.sfx_prompt"
                      size="small"
                      placeholder="AI 拟音提示词（如：rain on concrete, metallic sword draw）"
                      style="flex: 1; min-width: 180px"
                    />
                    <div class="co-anime-sfx-chips">
                      <button
                        v-for="tag in proceduralSfxOptions"
                        :key="tag.id"
                        type="button"
                        class="co-anime-sfx-chip"
                        :class="{
                          'is-active': (shot.anime_sfx_tags || []).includes(tag.id),
                        }"
                        @click="toggleSfxTag(shot, tag.id)"
                      >
                        {{ tag.label }}
                      </button>
                    </div>
                    <AButton size="small" @click="triggerSfxUpload(sIdx)">
                      <template #icon><PhUploadSimple :size="12" /></template>
                      {{ shot.custom_sfx_filename ? "已传音效" : "自定义音效" }}
                    </AButton>
                    <AButton
                      size="small"
                      type="link"
                      @click="openAudioLibraryForShotSfx(sIdx)"
                    >
                      <template #icon><PhMusicNotes :size="12" /></template>
                      {{ t("audioLib.pickFromLibraryShort") }}
                    </AButton>
                  </div>
                </div>
              </div>
            </div>
          </article>
        </div>
        </div>

        <!-- STEP 3: Scene BGM & Pre-Render Episode Review -->
        <div
          v-else-if="activeStepId === 'render'"
          class="co-sb-step-panel"
          data-testid="storyboard-panel-render"
        >
          <!-- Scene Continuous BGM Strip -->
          <section v-if="project.scenes[0]" class="co-anime-sb-bgm-strip">
            <div class="co-anime-sb-bgm-label">
              <PhMusicNotes :size="15" weight="duotone" class="co-sb-accent-icon" />
              <strong>场景背景音乐 BGM</strong>
              <ColabOneHelpBadge
                title="场景连续背景音乐"
                content="贯穿整个场景的连续纯音乐配乐，角色开口说话时系统会自动把背景音乐压低（专业闪避混音），不会盖住人声。"
              />
            </div>
            <ASelect
              v-model:value="project.scenes[0].bgm_mode"
              size="small"
              style="width: 196px"
              :dropdown-match-select-width="false"
            >
              <ASelectOption value="ace_step_1_5">
                AI 自动作曲（推荐）
              </ASelectOption>
              <ASelectOption value="custom_audio">上传自定义音乐</ASelectOption>
              <ASelectOption value="none">无背景音乐</ASelectOption>
            </ASelect>
            <AInput
              v-if="project.scenes[0].bgm_mode === 'ace_step_1_5'"
              v-model:value="project.scenes[0].bgm_prompt"
              size="small"
              class="co-anime-sb-bgm-input"
              placeholder="配乐风格，如：emotional piano and strings, anime soundtrack, instrumental"
            />
            <div
              v-if="project.scenes[0].bgm_mode === 'ace_step_1_5'"
              class="co-anime-sb-inline-ctrl"
            >
              <span class="co-sb-label-row">
                <span>节奏 BPM</span>
                <ColabOneHelpBadge
                  title="BPM（每分钟节拍数）"
                  content="数字越小越舒缓抒情（如 75-95），数字越大越紧凑热血（如 120-160）。"
                />
              </span>
              <AInputNumber
                v-model:value="project.scenes[0].bgm_bpm"
                size="small"
                :min="50"
                :max="200"
                style="width: 68px"
              />
            </div>
            <div
              v-if="project.scenes[0].bgm_mode === 'custom_audio'"
              class="co-anime-sb-inline-ctrl"
              style="flex: 1"
            >
              <AButton size="small" @click="bgmUploadInputRef?.click()">
                <template #icon><PhUploadSimple :size="13" /></template>
                选择音频文件
              </AButton>
              <AButton
                size="small"
                type="primary"
                ghost
                @click="openAudioLibraryForBgm"
              >
                <template #icon><PhMusicNotes :size="13" /></template>
                {{ t("audioLib.pickFromLibraryBtn") }}
              </AButton>
              <span class="co-anime-sb-muted">
                {{ project.scenes[0].bgm_filename || "未选择" }}
              </span>
            </div>
          </section>

          <!-- Pre-render Episode Summary & Keyframe Filmstrip -->
          <section class="co-sb-render-summary">
            <div class="co-sb-render-summary-head">
              <div class="co-sb-render-summary-title">
                <PhFilmSlate :size="16" weight="duotone" class="co-sb-accent-icon" />
                <strong>整集渲染前确认</strong>
              </div>
              <div class="co-sb-render-summary-links">
                <AButton size="small" type="link" @click="goToStep('script')">
                  <template #icon><PhPencilSimple :size="12" /></template>
                  调整画风与全局设定
                </AButton>
                <AButton size="small" type="link" @click="goToStep('shots')">
                  <template #icon><PhPencilSimple :size="12" /></template>
                  返回修改分镜
                </AButton>
              </div>
            </div>

            <div class="co-sb-metrics-grid">
              <div class="co-sb-metric-card">
                <span class="co-sb-metric-label">剧集与画风</span>
                <strong class="co-sb-metric-val">
                  {{ project.title || "未命名剧集" }}
                </strong>
                <span class="co-sb-metric-sub">
                  {{ project.anime_style === "cn_cinematic" ? "国漫厚涂光影" : "日系赛璐璐" }}
                  · {{ project.aspect_ratio }} · {{ project.target_fps || 24 }}fps
                </span>
              </div>
              <div class="co-sb-metric-card">
                <span class="co-sb-metric-label">分镜与总时长</span>
                <strong class="co-sb-metric-val">
                  {{ project.shots.length }} 个镜头
                </strong>
                <span class="co-sb-metric-sub">
                  预估约 {{ totalEstimatedSeconds.toFixed(1) }} 秒 ·
                  {{ totalDialogueLinesCount }} 条配音对白
                </span>
              </div>
              <div class="co-sb-metric-card">
                <span class="co-sb-metric-label">首帧关键帧就绪</span>
                <strong class="co-sb-metric-val">
                  {{ keyframesReadyCount }} / {{ project.shots.length }} 帧
                </strong>
                <span class="co-sb-metric-sub">
                  {{
                    keyframesReadyCount === project.shots.length
                      ? "全部镜头已锁图，直接合成视频"
                      : "未生成帧将在云端渲染时自动补画"
                  }}
                </span>
              </div>
              <div class="co-sb-metric-card">
                <span class="co-sb-metric-label">配乐与后期管线</span>
                <strong class="co-sb-metric-val">
                  {{ bgmModeShortLabel }}
                </strong>
                <span class="co-sb-metric-sub" :title="globalAdvancedSummary">
                  {{ globalAdvancedSummary }}
                </span>
              </div>
            </div>

            <AAlert
              v-if="!canUseGpu"
              type="warning"
              show-icon
              message="当前云端 GPU 尚未就绪：点击渲染前请先启动 Colab GPU 实例；现在可以先保存剧集草稿。"
            />
            <AAlert
              v-else-if="keyframesReadyCount < project.shots.length"
              type="info"
              show-icon
              :message="`还有 ${project.shots.length - keyframesReadyCount} 个分镜未预生成首帧关键帧：直接点击下方「同步分镜并一键渲染整集」会在云端自动补齐，也可以先回到第 2 步逐镜预画精修。`"
            />

            <div class="co-sb-filmstrip">
              <div
                v-for="(shot, idx) in project.shots"
                :key="shot.shot_id + '_rev_' + idx"
                class="co-sb-filmstrip-card"
              >
                <div class="co-sb-filmstrip-thumb">
                  <img
                    v-if="shot.start_keyframe"
                    :src="shot.start_keyframe"
                    :alt="shot.title"
                    class="co-anime-kf-img"
                    @click="lightboxActiveKey = `start-${idx}`"
                  />
                  <div v-else class="co-sb-filmstrip-empty">
                    <PhImage :size="18" />
                    <span>渲染时自动生成</span>
                  </div>
                  <span class="co-sb-filmstrip-badge">#{{ idx + 1 }}</span>
                </div>
                <div class="co-sb-filmstrip-meta">
                  <strong :title="shot.title || shot.shot_id">
                    {{ shot.title || `镜头 ${idx + 1}` }}
                  </strong>
                  <span>
                    {{ shotTypeShortLabel(shot.shot_type) }} ·
                    {{ Number(shot.duration_seconds || 4).toFixed(1) }}s
                  </span>
                </div>
              </div>
            </div>
          </section>
        </div>

        <input
          ref="kfUploadInputRef"
          type="file"
          accept="image/png,image/jpeg,image/webp"
          style="display: none"
          @change="onKeyframeUploadChange"
        />
        <input
          ref="sfxUploadInputRef"
          type="file"
          accept="audio/*"
          style="display: none"
          @change="onCustomSfxUploadChange"
        />
        <input
          ref="bgmUploadInputRef"
          type="file"
          accept="audio/*"
          style="display: none"
          @change="onCustomBgmUploadChange"
        />
      </div>
      </div>

      <!-- Pinned Stepper Footer -->
      <footer class="co-anime-sb-footer">
        <div class="co-anime-sb-footer-left">
          <AButton @click="emit('update:open', false)">关闭</AButton>
          <AButton
            :loading="savingProject"
            data-testid="storyboard-save-project-btn"
            @click="handleSaveProject(false)"
          >
            <template #icon><PhFloppyDisk :size="14" /></template>
            {{ t("anime.projectSaveBtn") }}
          </AButton>
        </div>
        <div class="co-anime-sb-footer-right">
          <AButton
            v-if="activeStepIndex > 0"
            data-testid="storyboard-prev-step-btn"
            @click="goPrevStep"
          >
            <template #icon><PhCaretLeft :size="14" /></template>
            上一步
          </AButton>
          <AButton
            v-if="activeStepId === 'shots' && project.shots.length > 0"
            :loading="submitting"
            data-testid="storyboard-quick-render-btn"
            @click="handleSyncAndRenderEpisode"
          >
            <template #icon><PhPlay :size="13" weight="fill" /></template>
            直接渲染整集
          </AButton>
          <AButton
            v-if="!isLastStep"
            type="primary"
            data-testid="storyboard-next-step-btn"
            @click="goNextStep"
          >
            下一步：{{ nextStepMeta?.title }}
            <PhCaretRight :size="14" style="margin-left: 4px" />
          </AButton>
          <AButton
            v-else
            type="primary"
            :loading="submitting"
            data-testid="storyboard-submit-episode-btn"
            @click="handleSyncAndRenderEpisode"
          >
            <template #icon><PhPlay :size="14" weight="fill" /></template>
            {{ t("anime.submitEpisodeBtn") }}
          </AButton>
        </div>
      </footer>
    </div>

    <!-- Slide-Over Saved Episodes Drawer -->
    <ADrawer
      v-model:open="projectsDrawerOpen"
      placement="right"
      :width="'min(92vw, 440px)'"
      :z-index="1062"
      :root-style="{ zIndex: 1062 }"
      root-class-name="co-anime-sb-projects-drawer-root"
    >
      <template #title>
        <div class="co-sb-drawer-title">
          <PhStack :size="17" weight="duotone" class="co-sb-accent-icon" />
          <span>已保存剧集工程</span>
          <span class="co-sb-head-count-pill">{{ projectList.length }}</span>
        </div>
      </template>
      <template #extra>
        <AButton
          size="small"
          type="primary"
          ghost
          :disabled="storyboardBusy"
          data-testid="storyboard-drawer-new-btn"
          @click="requestNewProject(true)"
        >
          <template #icon><PhPlus :size="13" /></template>
          {{ t("anime.projectNewBtn") }}
        </AButton>
      </template>

      <div class="co-sb-drawer-body" data-testid="storyboard-projects-drawer">
        <AInput
          v-model:value="projectSearchQuery"
          size="small"
          allow-clear
          placeholder="搜索已保存剧集标题或剧本..."
        >
          <template #prefix><PhMagnifyingGlass :size="13" /></template>
        </AInput>

        <div v-if="loadingProjects" class="co-sb-drawer-empty">
          正在加载剧集工程列表...
        </div>
        <div
          v-else-if="filteredProjectList.length === 0"
          class="co-sb-drawer-empty"
        >
          <PhWarningCircle :size="24" weight="duotone" />
          <p>
            {{
              projectList.length === 0
                ? "暂无已保存剧集。按顶部步骤完成剧本拆镜后，点击左下角「保存剧集」即可收纳到这里。"
                : "未找到匹配的剧集工程。"
            }}
          </p>
        </div>
        <div v-else class="co-sb-drawer-list">
          <div
            v-for="p in filteredProjectList"
            :key="p.id"
            class="co-sb-drawer-card"
            :class="{ 'is-active': p.id === project.id }"
            :data-testid="`storyboard-project-item-${p.id}`"
            @click="requestLoadProjectById(p.id, { closeDrawer: true, jumpToShots: true })"
          >
            <div class="co-sb-drawer-card-head">
              <strong class="co-sb-drawer-card-title" :title="p.title">
                {{ p.title || "未命名剧集" }}
              </strong>
              <div class="co-sb-drawer-card-ops" @click.stop>
                <ATag v-if="p.id === project.id" color="blue" :bordered="false" class="co-sb-mini-tag">
                  <PhCheck :size="11" /> 编辑中
                </ATag>
                <APopconfirm
                  title="确定删除该剧集工程？"
                  ok-text="删除"
                  cancel-text="取消"
                  :ok-button-props="{ danger: true }"
                  :overlay-style="{ zIndex: 1072 }"
                  @confirm="handleDeleteProjectById(p.id)"
                >
                  <AButton size="small" type="text" danger title="删除剧集">
                    <template #icon><PhTrash :size="13" /></template>
                  </AButton>
                </APopconfirm>
              </div>
            </div>
            <div class="co-sb-drawer-card-tags">
              <ATag class="co-sb-mini-tag">
                {{ p.shot_count ?? p.shots?.length ?? 0 }} 镜
              </ATag>
              <ATag class="co-sb-mini-tag">
                {{ p.anime_style === "cn_cinematic" ? "国漫厚涂" : "日系赛璐璐" }}
              </ATag>
              <ATag class="co-sb-mini-tag">{{ p.aspect_ratio || "16:9" }}</ATag>
            </div>
            <p v-if="p.story_outline" class="co-sb-drawer-card-desc">
              {{ p.story_outline }}
            </p>
          </div>
        </div>
      </div>
    </ADrawer>

    <ColabOneAudioLibraryModal
      v-model:open="audioLibPickerOpen"
      mode="picker"
      :initial-category="audioLibPickerCategory"
      :share-mode="shareMode"
      :z-index="1075"
      @select="handlePickedAudioLibraryAsset"
      @notify="(msg, kind) => emit('notify', msg, kind)"
    />

    <!-- Upgraded Keyframe Fine-Tune & Optional Brush-Mask Editor -->
    <ColabOneAnimeImageEditModal
      v-model:open="editModalOpen"
      :title="
        editModalTargetSlot === 'end'
          ? '基于首帧生成/微调 FLF2V 尾帧'
          : '分镜关键帧微调与画笔局部改图'
      "
      :source-image="editModalSourceImage"
      :anime-style="project.anime_style"
      :aspect-ratio="project.aspect_ratio"
      :precision-mode="project.precision_mode"
      :shot-id="editModalShotId || 'shot'"
      :reference-images="editModalRefs"
      :target-kind="editModalTargetSlot === 'end' ? 'endframe' : 'keyframe'"
      :initial-instruction="editModalInitialInstruction"
      :gpu-ready="gpuReady"
      :providers="providers"
      :allow-gpu-use="allowGpuUse"
      :allow-external-api="allowExternalApi"
      :z-index="1082"
      @apply="handleApplyEditedKeyframe"
      @open-provider-config="(pid) => emit('open-provider-config', pid)"
      @notify="(msg, kind) => emit('notify', msg, kind)"
    />

    <!-- Remote Colab Model Cache Manager Modal -->
    <AModal
      v-model:open="cacheModalOpen"
      :title="t('anime.cacheModalTitle')"
      :width="640"
      :centered="true"
      :footer="null"
      :z-index="1080"
    >
      <div class="co-anime-cache-body">
        <AAlert
          v-if="!canUseGpu"
          type="info"
          show-icon
          :message="t('anime.gpuRequiredHint')"
        />
        <div v-else-if="cacheLoading" class="co-anime-sb-muted">
          正在扫描远端 Colab 模型权重缓存...
        </div>
        <div v-else class="co-anime-cache-list">
          <div
            v-for="g in cacheGroups"
            :key="g.group"
            class="co-anime-cache-row"
          >
            <ACheckbox
              :checked="selectedCacheGroups.includes(g.group)"
              :disabled="g.cached_bytes <= 0"
              @change="
                (e: { target: { checked: boolean } }) => {
                  if (e.target.checked) {
                    selectedCacheGroups = [...selectedCacheGroups, g.group];
                  } else {
                    selectedCacheGroups = selectedCacheGroups.filter(
                      (x) => x !== g.group,
                    );
                  }
                }
              "
            >
              <strong>{{ g.group }}</strong>
              <span class="co-anime-sb-muted">
                （已缓存 {{ g.cached_files }}/{{ g.files }} · 占用
                {{ formatBytesGB(g.cached_bytes) }} / 完整约
                {{ formatBytesGB(g.expected_bytes) }}）
              </span>
            </ACheckbox>
          </div>
        </div>

        <div class="co-anime-cache-footer">
          <AButton @click="cacheModalOpen = false">关闭</AButton>
          <AButton
            danger
            type="primary"
            :disabled="!canUseGpu || selectedCacheGroups.length === 0"
            :loading="cacheClearing"
            @click="handleClearSelectedCache"
          >
            <template #icon><PhTrash :size="14" /></template>
            {{ t("anime.cacheClearSelected") }}
          </AButton>
        </div>
      </div>
    </AModal>

    <!-- Fullscreen Keyframe Preview Lightbox -->
    <ColabOneImageLightboxModal
      :open="keyframeLightboxOpen"
      title="预览分镜关键帧"
      :items="keyframeLightboxItems"
      :active-key="lightboxActiveKey"
      :z-index="1095"
      modal-test-id="anime-sb-preview-modal"
      test-id-prefix="anime-sb-preview"
      @update:active-key="(k) => (lightboxActiveKey = k)"
      @close="lightboxActiveKey = null"
    />
  </AModal>
</template>

<style scoped>
:global(.co-anime-sb-modal-wrap .ant-modal) {
  width: min(97vw, 1380px) !important;
  max-width: calc(100vw - 32px);
  padding-bottom: 0;
}

:global(.co-anime-sb-modal-wrap .ant-modal-content) {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: min(860px, calc(100vh - 32px));
  height: min(860px, calc(100dvh - 32px));
  max-height: calc(100vh - 32px);
  max-height: calc(100dvh - 32px);
  overflow: hidden;
  box-sizing: border-box;
}

:global(.co-anime-sb-modal-wrap .ant-modal-header) {
  flex-shrink: 0;
}

:global(.co-anime-sb-modal-wrap .ant-modal-body) {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden !important;
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  :global(.co-anime-sb-modal-wrap .ant-modal) {
    width: calc(100vw - 20px) !important;
    max-width: calc(100vw - 20px);
  }

  :global(.co-anime-sb-modal-wrap .ant-modal-content) {
    height: calc(100vh - 24px);
    height: calc(100dvh - 24px - var(--co-safe-top, 0px) - var(--co-safe-bottom, 0px));
    max-height: calc(100vh - 24px);
    max-height: calc(100dvh - 24px - var(--co-safe-top, 0px) - var(--co-safe-bottom, 0px));
  }
}

.co-sb-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-right: 28px;
}

.co-sb-modal-head-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.co-sb-modal-head-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-sb-head-drawer-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.co-sb-head-count-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 17px;
  padding: 0 5px;
  margin-left: 3px;
  border-radius: 999px;
  background: var(--co-soft-hover);
  color: var(--co-secondary-text);
  font-size: 11px;
  font-weight: 600;
}

.co-sb-mode-pill {
  display: inline-flex;
  align-items: center;
  height: 24px;
  padding: 0 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  flex-shrink: 0;
}

.co-sb-mode-pill.is-new {
  background: var(--co-selected);
  color: var(--co-accent-strong);
  border: 1px solid var(--co-accent);
}

.co-sb-mode-pill.is-edit {
  background: var(--co-soft-hover);
  color: var(--co-text);
  border: 1px solid var(--co-border);
}

.co-sb-step-progress-pill {
  font-size: 12px;
  color: var(--co-muted);
  white-space: nowrap;
}

.co-sb-step-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 0 auto;
  min-width: 0;
}

.co-sb-cast-ready-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  font-size: 12.5px;
}

.co-sb-cast-ready-left {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-sb-cast-hint {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-sb-render-summary {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 0 auto;
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-sb-render-summary-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-sb-render-summary-title,
.co-sb-render-summary-links {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.co-sb-metrics-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.co-sb-metric-card {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  min-width: 0;
}

.co-sb-metric-label {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-sb-metric-val {
  font-size: 13.5px;
  color: var(--co-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-sb-metric-sub {
  font-size: 11.5px;
  color: var(--co-secondary-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-sb-filmstrip {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
  gap: 10px;
}

.co-sb-filmstrip-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  min-width: 0;
}

.co-sb-filmstrip-thumb {
  position: relative;
  width: 100%;
  aspect-ratio: 16 / 9;
  border-radius: 6px;
  overflow: hidden;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  display: flex;
  align-items: center;
  justify-content: center;
}

.co-sb-filmstrip-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: var(--co-muted);
}

.co-sb-filmstrip-badge {
  position: absolute;
  top: 5px;
  left: 5px;
  padding: 1px 6px;
  border-radius: 4px;
  background: rgba(15, 23, 42, 0.72);
  color: #ffffff;
  font-size: 11px;
  font-weight: 600;
}

.co-sb-filmstrip-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-sb-filmstrip-meta strong {
  color: var(--co-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-anime-sb-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 10px;
  border-top: 1px solid var(--co-border);
  flex-shrink: 0;
}

.co-anime-sb-footer-left,
.co-anime-sb-footer-right {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-sb-drawer-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.co-sb-drawer-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-sb-drawer-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 36px 16px;
  text-align: center;
  color: var(--co-muted);
  font-size: 12.5px;
}

.co-sb-drawer-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-sb-drawer-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.co-sb-drawer-card:hover {
  border-color: var(--co-accent);
  background: var(--co-soft-hover);
}

.co-sb-drawer-card.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-sb-drawer-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-sb-drawer-card-title {
  font-size: 13.5px;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-sb-drawer-card-ops {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.co-sb-drawer-card-tags {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-sb-drawer-card-desc {
  margin: 0;
  font-size: 12px;
  color: var(--co-secondary-text);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.co-sb-accent-icon {
  color: var(--co-accent);
}

.co-sb-label-row {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.co-anime-sb-shell {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-anime-sb-main {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-anime-sb-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--co-border);
  flex-shrink: 0;
}

.co-anime-sb-scroll-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  scrollbar-gutter: stable;
  overscroll-behavior: contain;
  padding-right: 4px;
}

.co-anime-sb-proj-controls,
.co-anime-sb-top-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-anime-sb-project-select,
.co-anime-sb-title-input {
  width: 185px;
  max-width: 100%;
}

.co-anime-sb-bgm-input {
  flex: 1 1 200px;
  min-width: 160px;
}

.co-anime-sb-global-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  flex-shrink: 0;
  min-width: 0;
}

.co-anime-sb-core-row {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(0, 0.9fr) minmax(0, 0.85fr) minmax(0, 1.15fr);
  gap: 8px 12px;
  align-items: end;
}

.co-sb-adv-trigger-col {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
  min-width: 0;
}

.co-sb-adv-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 10px;
  border-radius: 7px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}

.co-sb-adv-toggle-btn:hover,
.co-sb-adv-toggle-btn.is-open {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-sb-adv-summary {
  max-width: 100%;
  font-size: 11px;
  color: var(--co-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-anime-sb-global-advanced {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--co-border);
}

.co-anime-sb-mini-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-anime-sb-mini-field :deep(.ant-select),
.co-anime-sb-mini-field :deep(.ant-input),
.co-anime-sb-mini-field :deep(.ant-input-number) {
  width: 100%;
  min-width: 0;
  max-width: 100%;
}

.co-anime-sb-toggles {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--co-secondary-text);
  padding-top: 6px;
  border-top: 1px dashed var(--co-border-secondary);
}

.co-anime-sb-toggle-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.co-anime-sb-toggles label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
}

.co-anime-sb-director-box {
  border: 1px solid var(--co-border);
  border-radius: 10px;
  padding: 10px 12px;
  background: var(--co-surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1 0 auto;
  min-width: 0;
}

.co-anime-sb-director-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-anime-sb-director-title {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
  font-size: 13px;
  color: var(--co-text);
}

.co-anime-sb-director-tag {
  max-width: 100%;
  white-space: normal;
  height: auto;
  line-height: 1.45;
  padding-block: 2px;
  margin-inline-end: 0;
}

.co-anime-sb-director-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.co-sb-story-chips-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.co-sb-story-chips-label {
  font-size: 12px;
  color: var(--co-muted);
}

.co-sb-story-chip {
  padding: 2px 9px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  color: var(--co-secondary-text);
  font-size: 11.5px;
  cursor: pointer;
  transition: all 0.14s ease;
}

.co-sb-story-chip:hover {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-anime-sb-director-bar {
  display: flex;
  align-items: center;
  gap: 10px 12px;
  flex-wrap: wrap;
  justify-content: flex-end;
  min-width: 0;
}

.co-anime-sb-inline-ctrl {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  max-width: 100%;
  min-width: 0;
  font-size: 12px;
  color: var(--co-secondary-text);
}

.co-anime-sb-bgm-strip {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  flex-shrink: 0;
  min-width: 0;
}

.co-anime-sb-bgm-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  color: var(--co-text);
}

.co-anime-sb-shots-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  flex-shrink: 0;
}

.co-anime-sb-shots-meta {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--co-text);
}

.co-anime-sb-shots-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.co-anime-sb-shots-scroll {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 0 auto;
  min-width: 0;
}

.co-anime-shot-card {
  display: grid;
  grid-template-columns: 270px minmax(0, 1fr);
  gap: 14px;
  padding: 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  min-width: 0;
}

.co-anime-shot-visual {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.co-anime-shot-badge-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.co-anime-shot-order-btns {
  display: flex;
  align-items: center;
  gap: 2px;
}

.co-anime-kf-frame {
  width: 100%;
  aspect-ratio: 16 / 9;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  display: flex;
  align-items: center;
  justify-content: center;
}

.co-anime-kf-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  cursor: zoom-in;
}

.co-anime-kf-img.is-small {
  height: 92px;
  border-radius: 6px;
}

.co-anime-kf-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--co-muted);
}

.co-anime-kf-btn-row {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.co-anime-end-kf-box {
  border-top: 1px dashed var(--co-border);
  padding-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-anime-end-kf-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-anime-shot-config {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.co-sb-shot-cast-row {
  display: flex;
  gap: 8px;
  align-items: flex-end;
}

.co-sb-cast-picker-inline {
  display: flex;
  align-items: center;
  gap: 6px;
}

.co-anime-shot-dialogue-box {
  border: 1px solid var(--co-border);
  border-radius: 8px;
  padding: 8px 10px;
  background: var(--co-subtle);
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.co-anime-shot-subhead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-anime-dialogue-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-sb-shot-adv-wrap {
  border: 1px dashed var(--co-border);
  border-radius: 8px;
  background: var(--co-subtle);
  overflow: hidden;
}

.co-sb-shot-adv-toggle {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding: 6px 10px;
  border: none;
  background: transparent;
  color: var(--co-secondary-text);
  font-size: 12px;
  cursor: pointer;
  text-align: left;
}

.co-sb-shot-adv-toggle:hover {
  background: var(--co-soft-hover);
  color: var(--co-text);
}

.co-sb-shot-adv-left {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-weight: 500;
}

.co-sb-shot-adv-pills {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}

.co-sb-mini-tag {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 1.4;
}

.co-sb-shot-adv-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 8px 10px 10px;
  border-top: 1px dashed var(--co-border);
}

.co-anime-shot-row-4 {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(0, 1.1fr) minmax(0, 1.1fr) minmax(0, 0.7fr);
  gap: 8px;
  min-width: 0;
}

.co-anime-shot-sfx-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-anime-sfx-chips {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}

.co-anime-sfx-chip {
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 11.5px;
  cursor: pointer;
  transition: all 0.14s ease;
}

.co-anime-sfx-chip.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-anime-sb-muted {
  font-size: 12px;
  color: var(--co-muted);
}

.co-anime-cache-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-anime-cache-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 50vh;
  overflow-y: auto;
}

.co-anime-cache-row {
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-anime-cache-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--co-border);
}

@media (max-width: 1080px) {
  .co-anime-sb-core-row,
  .co-anime-sb-global-advanced,
  .co-sb-metrics-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .co-sb-adv-trigger-col {
    align-items: flex-start;
  }

  .co-anime-shot-card,
  .co-anime-shot-row-4 {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 680px) {
  :global(body .ant-modal-wrap.co-anime-sb-modal-wrap .ant-modal .ant-modal-header) {
    padding: 12px 14px 8px 14px !important;
  }

  :global(body .ant-modal-wrap.co-anime-sb-modal-wrap .ant-modal .ant-modal-body) {
    padding: 8px 14px 12px !important;
  }

  .co-sb-modal-head {
    flex-direction: column;
    align-items: stretch;
    gap: 7px;
    padding-right: 0;
  }

  .co-sb-modal-head-left {
    padding-right: 34px;
    font-size: 14.5px;
    line-height: 1.3;
    min-width: 0;
  }

  .co-sb-modal-head-actions {
    display: flex;
    flex-wrap: nowrap;
    overflow-x: auto;
    overflow-y: hidden;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: none;
    gap: 6px;
    width: 100%;
    padding-bottom: 1px;
  }

  .co-sb-modal-head-actions::-webkit-scrollbar {
    display: none;
  }

  .co-sb-modal-head-actions > * {
    flex-shrink: 0;
  }
}

@media (pointer: coarse) and (max-height: 540px) and (min-width: 681px) {
  :global(body .ant-modal-wrap.co-anime-sb-modal-wrap .ant-modal .ant-modal-header) {
    padding: 8px 42px 6px 14px !important;
  }

  :global(body .ant-modal-wrap.co-anime-sb-modal-wrap .ant-modal .ant-modal-body) {
    padding: 6px 14px 10px !important;
  }

  .co-sb-modal-head {
    flex-wrap: nowrap;
    gap: 8px;
    padding-right: 0;
  }

  .co-sb-modal-head-left {
    flex-shrink: 0;
    font-size: 14px;
  }

  .co-sb-modal-head-actions {
    flex-wrap: nowrap;
    overflow-x: auto;
    overflow-y: hidden;
    scrollbar-width: none;
    min-width: 0;
  }

  .co-sb-modal-head-actions::-webkit-scrollbar {
    display: none;
  }

  .co-sb-modal-head-actions > * {
    flex-shrink: 0;
  }
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  .co-anime-sb-shell {
    gap: 8px;
  }

  .co-anime-sb-main {
    overflow-y: auto;
    overflow-x: hidden;
    overscroll-behavior: contain;
    -webkit-overflow-scrolling: touch;
    gap: 10px;
  }

  .co-anime-sb-scroll-body {
    flex: 0 0 auto;
    overflow: visible;
    padding-right: 0;
    scrollbar-gutter: auto;
  }

  .co-anime-sb-topbar {
    padding-bottom: 8px;
    gap: 6px 8px;
  }

  .co-anime-sb-proj-controls {
    width: 100%;
    flex-wrap: nowrap;
    gap: 6px;
  }

  .co-anime-sb-title-input {
    flex: 1 1 auto;
    width: auto;
    min-width: 0;
  }

  .co-sb-step-progress-pill {
    display: none;
  }

  .co-anime-sb-footer {
    gap: 6px 8px;
    padding-top: 8px;
  }

  .co-anime-sb-footer :deep(.ant-btn) {
    padding-inline: 10px;
    font-size: 13px;
  }

  .co-anime-sb-footer-left,
  .co-anime-sb-footer-right {
    gap: 6px;
  }

  .co-anime-sb-footer-right {
    flex: 1 1 auto;
    justify-content: flex-end;
  }
}

@media (max-width: 560px) {
  .co-anime-sb-core-row,
  .co-anime-sb-global-advanced,
  .co-sb-metrics-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .co-anime-sb-top-actions {
    width: 100%;
  }

  .co-anime-sb-project-select {
    flex: 1 1 100%;
    width: 100%;
  }
}
</style>
