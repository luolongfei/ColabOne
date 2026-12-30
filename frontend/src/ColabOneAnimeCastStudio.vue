<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Checkbox as ACheckbox,
  Drawer as ADrawer,
  Input as AInput,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Select as ASelect,
  SelectOption as ASelectOption,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowCounterClockwise,
  PhArrowsClockwise,
  PhCaretDown,
  PhCaretLeft,
  PhCaretRight,
  PhCheck,
  PhCheckCircle,
  PhCopy,
  PhFloppyDisk,
  PhImage,
  PhKey,
  PhMagicWand,
  PhMagnifyingGlass,
  PhMagnifyingGlassPlus,
  PhMicrophone,
  PhMusicNotes,
  PhPaintBrush,
  PhPencilSimple,
  PhPlay,
  PhPlus,
  PhShuffle,
  PhSlidersHorizontal,
  PhSparkle,
  PhStack,
  PhStar,
  PhStop,
  PhTrash,
  PhUploadSimple,
  PhUserFocus,
  PhWarningCircle,
  PhX,
} from "@phosphor-icons/vue";
import ColabOneAnimeImageEditModal from "./ColabOneAnimeImageEditModal.vue";
import ColabOneAudioLibraryModal, {
  type ColabOnePickedAudioAsset,
} from "./ColabOneAudioLibraryModal.vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import ColabOneHelpBadge from "./ColabOneHelpBadge.vue";
import ColabOneImageLightboxModal, {
  type ColabOneImageLightboxItem,
} from "./ColabOneImageLightboxModal.vue";
import ColabOneWizardStepper from "./ColabOneWizardStepper.vue";
import {
  colabOneCommand,
  colabOneDeleteAnimeCast,
  colabOneGenerateAnimeCastViews,
  colabOneGetAnimeCastImage,
  colabOneGetAnimeCastVoiceAudio,
  colabOneListAnimeCast,
  colabOneSaveAnimeCast,
  colabOneSnapshot,
} from "./api";
import {
  COLABONE_ANIME_GENDER_AGE_OPTIONS,
  COLABONE_ANIME_PROP_EFFECT_OPTIONS,
  COLABONE_ANIME_PROP_TYPE_OPTIONS,
  COLABONE_ANIME_SCENE_LIGHTING_OPTIONS,
  COLABONE_ANIME_SCENE_SETTING_OPTIONS,
  COLABONE_ANIME_VIBE_OPTIONS,
  COLABONE_ANIME_WORLD_THEME_OPTIONS,
  formatColabOneAnimeDirectionPrompt,
  mixColabOneAnimeChips,
  resolveColabOneAnimeArchetypeHint,
  type ColabOneAnimeDirectionFilter,
  type ColabOneAnimeGenderAgeId,
  type ColabOneAnimeMixedChip,
  type ColabOneAnimePropEffectId,
  type ColabOneAnimePropTypeId,
  type ColabOneAnimeSceneLightingId,
  type ColabOneAnimeSceneSettingId,
  type ColabOneAnimeVibeId,
  type ColabOneAnimeWorldThemeId,
} from "./colabOneAnimePromptMixer";
import type { ColabOneBrandIconName } from "./colabOneBrandIcons";
import { t } from "./i18n";
import type {
  ColabOneAIProvidersState,
  ColabOneAnimeCastCategory,
  ColabOneAnimeCastImageItem,
  ColabOneAnimeCastRecord,
  ComfyTtsEngineSpec,
} from "./types";

export interface ColabOneAppliedAnimeCastPayload {
  cast: ColabOneAnimeCastRecord;
  images: Array<{ role: string; filename: string; data_url: string }>;
  voiceRef?: { filename: string; data_url: string } | null;
}

type CastEngineId =
  | "colab_qwen21"
  | "colab_minimax_h3"
  | "colab_flux2"
  | "api_volcengine"
  | "api_openai";

type CastWizardStepId = "hero" | "views" | "voice";

interface CastHeroCandidate extends ColabOneAnimeCastImageItem {
  data_url: string;
  engineId?: CastEngineId;
  engineTitle?: string;
  promptZh?: string;
  promptEn?: string;
  style?: "jp_cel" | "cn_cinematic";
  aspectRatio?: "3:4" | "9:16" | "1:1" | "16:9";
  batchSeq?: number;
}

const MAX_HERO_CANDIDATE_POOL = 20;

interface CastWizardStepItem {
  id: CastWizardStepId;
  index: number;
  title: string;
  subtitle: string;
  optional?: boolean;
  done: boolean;
  busy: boolean;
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
    initialCategory?: ColabOneAnimeCastCategory;
    startNewDraft?: boolean;
    pickModeLabel?: string;
  }>(),
  {
    providers: null,
    shareMode: false,
    allowGpuUse: true,
    allowExternalApi: true,
    initialCategory: "character",
    startNewDraft: false,
    pickModeLabel: "",
  },
);

const emit = defineEmits<{
  "update:open": [boolean];
  updated: [items: ColabOneAnimeCastRecord[]];
  "apply-to-quick": [payload: ColabOneAppliedAnimeCastPayload];
  "pick-cast": [item: ColabOneAnimeCastRecord];
  "open-provider-config": [provider?: "openai" | "volcengine"];
  notify: [message: string, kind?: "info" | "success" | "warning" | "error"];
  sync: [];
}>();

const activeCategory = ref<ColabOneAnimeCastCategory>("character");
const searchQuery = ref("");
const castItems = ref<ColabOneAnimeCastRecord[]>([]);
const loadingList = ref(false);
const saving = ref(false);
const auditionLoading = ref(false);
const auditionPlaying = ref(false);
let auditionAudioEl: HTMLAudioElement | null = null;
let auditionGen = 0;

// Editable asset draft state
const editId = ref("");
const editName = ref("");
const editCategory = ref<ColabOneAnimeCastCategory>("character");
const editStyle = ref<"jp_cel" | "cn_cinematic">("jp_cel");
const editPromptZh = ref("");
const editPromptEn = ref("");
const editViewPrompts = ref<Record<string, string>>({});
const editAspectRatio = ref<"3:4" | "9:16" | "1:1" | "16:9">("3:4");
const editTtsEngine = ref("indextts2");
const editVoicePreset = ref("anime_zh_shonen");
const editVoiceLanguage = ref<"zh" | "ja">("zh");
const editVoicePrompt = ref("");
const editVoiceRefText = ref("");
const editVoiceRefFilename = ref("");
const editVoiceRefDataUrl = ref("");
const editHasVoiceRef = ref(false);
const editClearVoiceRef = ref(false);
const editImages = ref<Array<ColabOneAnimeCastImageItem & { data_url?: string }>>([]);

// Progressive disclosure, guided stepper & library drawer state
const advancedPromptOpen = ref(false);
const advancedVoiceOpen = ref(false);
const currentStep = ref<CastWizardStepId>("hero");
const editorBodyRef = ref<HTMLElement | null>(null);
const castMainScrollRef = ref<HTMLElement | null>(null);

function scrollEditorToTop() {
  if (editorBodyRef.value) {
    editorBodyRef.value.scrollTop = 0;
  }
  if (castMainScrollRef.value) {
    castMainScrollRef.value.scrollTop = 0;
  }
}
const libraryDrawerOpen = ref(false);
const drawerCategory = ref<ColabOneAnimeCastCategory>("character");
let suppressedCategoryTarget: ColabOneAnimeCastCategory | null = null;
const applyingCastId = ref("");
let applyCastReqId = 0;

function setActiveCategorySilently(cat: ColabOneAnimeCastCategory) {
  if (activeCategory.value === cat) return;
  suppressedCategoryTarget = cat;
  activeCategory.value = cat;
}

// 5-Engine selection & Single-Screen Gacha Pool state
const selectedEngine = ref<CastEngineId>("colab_qwen21");
const heroCount = ref<number>(2);
const heroGenerating = ref(false);
const heroCandidates = ref<CastHeroCandidate[]>([]);
const selectedHeroId = ref("");
const heroBatchSeq = ref(0);
const targetViews = ref<string[]>(["side", "back", "expression_happy"]);
const viewsGenerating = ref(false);
const regenViewIdx = ref<number>(-1);
const viewUploadRole = ref("front");

// Dual-track directional prompt inspiration modal state
const inspirationModalOpen = ref(false);
const dirGenderAge = ref<ColabOneAnimeGenderAgeId>("all");
const dirWorldTheme = ref<ColabOneAnimeWorldThemeId>("all");
const dirVibe = ref<ColabOneAnimeVibeId>("all");
const dirSceneLighting = ref<ColabOneAnimeSceneLightingId>("all");
const dirSceneSetting = ref<ColabOneAnimeSceneSettingId>("all");
const dirPropType = ref<ColabOneAnimePropTypeId>("all");
const dirPropEffect = ref<ColabOneAnimePropEffectId>("all");
const dirKeywords = ref("");
const inspirationChips = ref<ColabOneAnimeMixedChip[]>([]);
const recentChipsHistory = ref<string[]>([]);
const aiChipsLoading = ref(false);
const aiExpandLoading = ref(false);
const inspFeedback = ref<{ tone: "info" | "success" | "warning" | "error"; text: string } | null>(null);
const feedback = ref<{ tone: "info" | "success" | "warning" | "error"; text: string } | null>(null);

function onUserEditPromptZh(val: string) {
  editPromptZh.value = val;
  // Clear stale AI-expanded English prompt & turnaround overrides whenever user manually tweaks promptZh.
  editPromptEn.value = "";
  editViewPrompts.value = {};
}

function onUserEditPromptEn(val: string) {
  editPromptEn.value = val;
  editViewPrompts.value = {};
}

function heroAspectClass(ratio?: string): string {
  const r = ratio || editAspectRatio.value;
  if (r === "16:9") return "is-aspect-16-9";
  if (r === "1:1") return "is-aspect-1-1";
  if (r === "9:16") return "is-aspect-9-16";
  return "";
}

// Sub-modals & file inputs
const imageFileInputRef = ref<HTMLInputElement | null>(null);
const voiceFileInputRef = ref<HTMLInputElement | null>(null);
const audioLibPickerOpen = ref(false);
const lightboxSource = ref<"hero" | "views" | null>(null);
const lightboxActiveKey = ref<string | null>(null);

// Surgical / Brush-mask edit modal state
const imageEditOpen = ref(false);
const imageEditSource = ref("");
const imageEditTarget = ref<{ kind: "hero"; id: string } | { kind: "view"; idx: number } | null>(null);
const imageEditTitle = ref("定妆照微调与局部改图");

const canUseGpu = computed(() => props.gpuReady && props.allowGpuUse !== false);
const externalApiAllowed = computed(() => props.allowExternalApi !== false);
const volcImageReady = computed(() => Boolean(props.providers?.volcengine?.image_ready));
const openaiImageReady = computed(() => Boolean(props.providers?.openai?.image_ready));
const anyPromptLLMReady = computed(
  () =>
    Boolean(props.providers?.openai?.prompt_ready) ||
    Boolean(props.providers?.volcengine?.prompt_ready),
);

const generationBusy = computed(
  () => heroGenerating.value || viewsGenerating.value || regenViewIdx.value >= 0,
);

const categoryCounts = computed(() => {
  const counts = { character: 0, scene: 0, prop: 0 };
  for (const item of castItems.value) {
    const cat = (item.category || "character") as ColabOneAnimeCastCategory;
    if (cat in counts) counts[cat] += 1;
  }
  return counts;
});

const filteredCastItems = computed(() => {
  const q = searchQuery.value.trim().toLowerCase();
  return castItems.value.filter((item) => {
    if ((item.category || "character") !== activeCategory.value) return false;
    if (!q) return true;
    const hay = `${item.name || ""} ${item.appearance_prompt_zh || ""} ${item.appearance_prompt_en || ""}`.toLowerCase();
    return hay.includes(q);
  });
});

const drawerFilteredCastItems = computed(() => {
  const q = searchQuery.value.trim().toLowerCase();
  return castItems.value.filter((item) => {
    if ((item.category || "character") !== drawerCategory.value) return false;
    if (!q) return true;
    const hay = `${item.name || ""} ${item.appearance_prompt_zh || ""} ${item.appearance_prompt_en || ""}`.toLowerCase();
    return hay.includes(q);
  });
});

function openLibraryDrawer() {
  drawerCategory.value = activeCategory.value;
  libraryDrawerOpen.value = true;
}

async function selectCastItemFromDrawer(item: ColabOneAnimeCastRecord) {
  if (generationBusy.value) return;
  if (!(await confirmDiscardIfDirty("打开其他资产"))) return;
  const cat = (item.category || "character") as ColabOneAnimeCastCategory;
  setActiveCategorySilently(cat);
  libraryDrawerOpen.value = false;
  await selectCastItem(item);
}

async function duplicateCastItemFromDrawer(item: ColabOneAnimeCastRecord) {
  if (generationBusy.value) return;
  if (!(await confirmDiscardIfDirty("复制其他资产"))) return;
  const cat = (item.category || "character") as ColabOneAnimeCastCategory;
  setActiveCategorySilently(cat);
  libraryDrawerOpen.value = false;
  await duplicateCastItem(item);
}

async function startNewAssetFromDrawer(cat: ColabOneAnimeCastCategory = drawerCategory.value) {
  if (generationBusy.value) return;
  if (!(await confirmDiscardIfDirty("新建空白资产"))) return;
  setActiveCategorySilently(cat);
  libraryDrawerOpen.value = false;
  resetDraft(cat);
}

async function switchCategoryTab(cat: ColabOneAnimeCastCategory) {
  if (generationBusy.value || activeCategory.value === cat) return;
  if (!(await confirmDiscardIfDirty("切换分类"))) return;
  activeCategory.value = cat;
}

async function handleNewAssetClick() {
  if (generationBusy.value) return;
  if (!(await confirmDiscardIfDirty("新建空白资产"))) return;
  resetDraft(activeCategory.value);
}

const availableTtsEngines = computed<ComfyTtsEngineSpec[]>(() =>
  Array.isArray(props.ttsEngines) ? props.ttsEngines : [],
);

const currentTtsEngineSpec = computed(
  () =>
    availableTtsEngines.value.find((e) => e.id === editTtsEngine.value) ||
    availableTtsEngines.value[0] ||
    null,
);

const sortedVoicePresets = computed(() => {
  const presets = currentTtsEngineSpec.value?.voice_presets || [];
  return [...presets].sort((a, b) => {
    const aAnime = a.id.startsWith("anime_") ? 0 : 1;
    const bAnime = b.id.startsWith("anime_") ? 0 : 1;
    return aAnime - bAnime;
  });
});

const engineOptions = computed(() => {
  const all: Array<{
    id: CastEngineId;
    brand: ColabOneBrandIconName;
    title: string;
    badge: string;
    desc: string;
    ready: boolean;
    isApi: boolean;
  }> = [
    {
      id: "colab_qwen21",
      brand: "qwen",
      title: "Qwen-Image-2.1",
      badge: "默认推荐",
      desc: "云端开源 · 2D 线稿极稳、多图锁脸一致",
      ready: canUseGpu.value,
      isApi: false,
    },
    {
      id: "colab_minimax_h3",
      brand: "minimax",
      title: "MiniMax-H3",
      badge: "6 步极速",
      desc: "云端开源 · 第 1 步 Qwen 起稿，第 2 步 6 步极速多视角",
      ready: canUseGpu.value,
      isApi: false,
    },
    {
      id: "colab_flux2",
      brand: "flux",
      title: "FLUX.2 [dev]",
      badge: "厚涂光影",
      desc: "云端开源 · 华丽电影光影与插画细节",
      ready: canUseGpu.value,
      isApi: false,
    },
    {
      id: "api_volcengine",
      brand: "volcengine",
      title: "火山方舟 Seedream",
      badge: "零 GPU",
      desc: "官方高速 2K API · 无需开显卡直接捏角色",
      ready: volcImageReady.value,
      isApi: true,
    },
    {
      id: "api_openai",
      brand: "openai",
      title: "OpenAI 官方/兼容",
      badge: "零 GPU",
      desc: "官方 API · 复杂设定理解与多视角还原极准",
      ready: openaiImageReady.value,
      isApi: true,
    },
  ];
  return all.filter((e) =>
    e.isApi ? externalApiAllowed.value : props.allowGpuUse !== false,
  );
});

const roleLabelMap: Record<string, string> = {
  front: "正面立绘",
  side: "45° 侧面",
  back: "背面视图",
  closeup: "面部特写",
  expression_happy: "表情 · 开心",
  expression_angry: "表情 · 战斗/愤怒",
  expression_sad: "表情 · 悲伤/特写",
  scene_wide: "场景全景",
  prop_main: "道具主视图",
  prop_detail: "道具细节特写",
};

const step2AngleOptions = computed(() => {
  if (editCategory.value === "scene") {
    return [{ id: "scene_wide", label: "补充同场景不同机位全景" }];
  }
  if (editCategory.value === "prop") {
    return [{ id: "prop_detail", label: "道具细节与纹饰特写" }];
  }
  return [
    { id: "side", label: "45° 侧面" },
    { id: "back", label: "背面视图" },
    { id: "expression_happy", label: "开心表情" },
    { id: "expression_angry", label: "战斗/愤怒" },
    { id: "expression_sad", label: "悲伤/特写" },
    { id: "closeup", label: "面部高清特写" },
  ];
});

const selectedHero = computed(() => {
  if (!heroCandidates.value.length) return null;
  return (
    heroCandidates.value.find((c) => c.id === selectedHeroId.value) ||
    heroCandidates.value[0]
  );
});

// Always treat the active gallery's primary cover / front view as the single source
// of truth so fine-tuning or promoting a view immediately updates the Step 2 anchor.
const primaryAnchorImage = computed(() => {
  if (editImages.value[0]?.data_url) return editImages.value[0].data_url;
  const front = editImages.value.find(
    (i) =>
      i.data_url &&
      (i.role === "front" || i.role === "scene_wide" || i.role === "prop_main"),
  );
  return (
    front?.data_url ||
    editImages.value.find((i) => i.data_url)?.data_url ||
    selectedHero.value?.data_url ||
    ""
  );
});

const primaryAnchorViewIndex = computed(() => {
  if (editImages.value[0]?.data_url) return 0;
  const frontIdx = editImages.value.findIndex(
    (i) =>
      Boolean(i.data_url) &&
      (i.role === "front" || i.role === "scene_wide" || i.role === "prop_main"),
  );
  if (frontIdx >= 0) return frontIdx;
  return editImages.value.findIndex((i) => Boolean(i.data_url));
});

const selectedEngineSpec = computed(
  () =>
    engineOptions.value.find((e) => e.id === selectedEngine.value) ||
    engineOptions.value[0] ||
    null,
);

const selectedEngineTitle = computed(
  () => selectedEngineSpec.value?.title || selectedEngine.value,
);

const categoryLabel = computed(() =>
  editCategory.value === "scene"
    ? "场景"
    : editCategory.value === "prop"
      ? "道具"
      : "角色",
);

const newAssetBtnLabel = computed(() =>
  activeCategory.value === "scene"
    ? "新建场景"
    : activeCategory.value === "prop"
      ? "新建道具"
      : "捏一个新角色",
);

const heroActionLabel = computed(() => {
  if (heroCandidates.value.length > 0) {
    return `继续抽 ${heroCount.value} 张`;
  }
  return editCategory.value === "scene"
    ? "生成主场景候选"
    : editCategory.value === "prop"
      ? "生成道具主图候选"
      : "抽一批正面定妆";
});

const currentDirectionFilter = computed<ColabOneAnimeDirectionFilter>(() => ({
  genderAge: dirGenderAge.value,
  worldTheme: dirWorldTheme.value,
  vibe: dirVibe.value,
  sceneLighting: dirSceneLighting.value,
  sceneSetting: dirSceneSetting.value,
  propType: dirPropType.value,
  propEffect: dirPropEffect.value,
  keywords: dirKeywords.value.trim(),
}));

const activeDirectionCount = computed(() => {
  let count = 0;
  if (editCategory.value === "character") {
    if (dirGenderAge.value !== "all") count += 1;
    if (dirWorldTheme.value !== "all") count += 1;
    if (dirVibe.value !== "all") count += 1;
  } else if (editCategory.value === "scene") {
    if (dirSceneLighting.value !== "all") count += 1;
    if (dirSceneSetting.value !== "all") count += 1;
  } else {
    if (dirPropType.value !== "all") count += 1;
    if (dirPropEffect.value !== "all") count += 1;
  }
  if (dirKeywords.value.trim()) count += 1;
  return count;
});

function resetDirectionFilters() {
  dirGenderAge.value = "all";
  dirWorldTheme.value = "all";
  dirVibe.value = "all";
  dirSceneLighting.value = "all";
  dirSceneSetting.value = "all";
  dirPropType.value = "all";
  dirPropEffect.value = "all";
  dirKeywords.value = "";
  inspFeedback.value = null;
  refreshOfflineInspirations();
}

function openInspirationModal() {
  inspFeedback.value = null;
  if (!inspirationChips.value.length) {
    refreshOfflineInspirations();
  }
  inspirationModalOpen.value = true;
}

const hasDraftContent = computed(() =>
  Boolean(
    editName.value.trim() ||
      editPromptZh.value.trim() ||
      editPromptEn.value.trim() ||
      editImages.value.length > 0 ||
      heroCandidates.value.length > 0 ||
      editHasVoiceRef.value ||
      editVoicePrompt.value.trim(),
  ),
);

const lastCleanFingerprint = ref("");

function summarizeUrlForFingerprint(val?: string): string {
  const s = String(val || "");
  if (s.length <= 96) return s;
  return `${s.length}:${s.slice(0, 32)}:${s.slice(-24)}`;
}

function computeDraftFingerprint(): string {
  return JSON.stringify({
    id: editId.value,
    category: editCategory.value,
    name: editName.value.trim(),
    style: editStyle.value,
    promptZh: editPromptZh.value.trim(),
    promptEn: editPromptEn.value.trim(),
    aspectRatio: editAspectRatio.value,
    ttsEngine: editTtsEngine.value,
    voicePreset: editVoicePreset.value,
    voiceLanguage: editVoiceLanguage.value,
    voicePrompt: editVoicePrompt.value.trim(),
    voiceRefText: editVoiceRefText.value.trim(),
    hasVoiceRef: editHasVoiceRef.value,
    clearVoiceRef: editClearVoiceRef.value,
    voiceRefData: summarizeUrlForFingerprint(editVoiceRefDataUrl.value),
    images: editImages.value.map((img) => ({
      id: img.id,
      role: img.role,
      filename: img.filename,
      data: summarizeUrlForFingerprint(img.data_url),
    })),
    candidates: heroCandidates.value.map((c) => c.id),
  });
}

function markDraftClean() {
  lastCleanFingerprint.value = computeDraftFingerprint();
}

const isDirty = computed(
  () =>
    Boolean(lastCleanFingerprint.value) &&
    computeDraftFingerprint() !== lastCleanFingerprint.value,
);

function confirmDiscardIfDirty(actionLabel: string): Promise<boolean> {
  if (!isDirty.value) return Promise.resolve(true);
  const confirmFn = (AModal as unknown as { confirm?: (opts: Record<string, unknown>) => void })?.confirm;
  if (typeof confirmFn !== "function") return Promise.resolve(true);
  return new Promise<boolean>((resolve) => {
    confirmFn({
      title: "当前草稿尚未保存",
      content: `检测到未保存的定妆修改，确定放弃当前修改并${actionLabel}吗？`,
      okText: "放弃并继续",
      cancelText: "取消",
      okButtonProps: { danger: true },
      zIndex: 1090,
      onOk: () => resolve(true),
      onCancel: () => resolve(false),
    });
  });
}

const selectedVoicePresetLabel = computed(() => {
  const found = sortedVoicePresets.value.find(
    (p) => p.id === editVoicePreset.value,
  );
  return found?.name || editVoicePreset.value || "默认音色";
});

const wizardSteps = computed<CastWizardStepItem[]>(() => {
  const isCharacter = editCategory.value === "character";
  const hasPrompt = Boolean(editPromptZh.value.trim() || editPromptEn.value.trim());
  const hasName = Boolean(editName.value.trim());
  const hasAnchor = Boolean(primaryAnchorImage.value);
  const imageCount = editImages.value.filter((i) => Boolean(i.data_url)).length;
  const poolCount = heroCandidates.value.length;

  const steps: CastWizardStepItem[] = [
    {
      id: "hero",
      index: 0,
      title:
        editCategory.value === "scene"
          ? "设定与主场景图"
          : editCategory.value === "prop"
            ? "设定与道具主图"
            : "设定与主定妆",
      subtitle: heroGenerating.value
        ? `正在用 ${selectedEngineTitle.value} 抽卡...`
        : aiChipsLoading.value || aiExpandLoading.value
          ? "正在生成 AI 灵感..."
          : hasAnchor
            ? poolCount > 0
              ? `已选主锚点 · 池中 ${poolCount}/${MAX_HERO_CANDIDATE_POOL}`
              : `已锁定主图 · ${selectedEngineTitle.value}`
            : hasName || hasPrompt
              ? `${editName.value.trim() || "已填设定"} · ${selectedEngineTitle.value}`
              : `设定、选模型并抽主图`,
      done: hasAnchor,
      busy: heroGenerating.value || aiChipsLoading.value || aiExpandLoading.value,
    },
    {
      id: "views",
      index: 1,
      title:
        editCategory.value === "scene"
          ? "多机位与保存"
          : editCategory.value === "prop"
            ? "细节图与保存"
            : "多视角与微调",
      subtitle:
        viewsGenerating.value || regenViewIdx.value >= 0
          ? "正在绘制视角..."
          : imageCount >= 2
            ? `已收集 ${imageCount}/8 张`
            : imageCount === 1
              ? isCharacter
                ? "1/8 张 · 可跳过"
                : "已收集 1/8 张"
              : isCharacter
                ? "锁脸扩图与画廊"
                : "补充视角与画廊",
      optional: isCharacter,
      done: Boolean(imageCount >= 2 || (editId.value && imageCount >= 1)),
      busy: viewsGenerating.value || regenViewIdx.value >= 0,
    },
  ];

  if (isCharacter) {
    steps.push({
      id: "voice",
      index: 2,
      title: "配音与保存",
      subtitle: editHasVoiceRef.value
        ? "已绑定克隆干声"
        : `${editVoiceLanguage.value === "ja" ? "日语" : "中文"} · ${selectedVoicePresetLabel.value}`,
      done: Boolean(editId.value),
      busy: auditionLoading.value || saving.value,
    });
  }

  return steps;
});

const activeStepId = computed<CastWizardStepId>(() => {
  if (wizardSteps.value.some((s) => s.id === currentStep.value)) {
    return currentStep.value;
  }
  return wizardSteps.value[wizardSteps.value.length - 1]?.id || "hero";
});

const activeStepIndex = computed(() => {
  const idx = wizardSteps.value.findIndex((s) => s.id === activeStepId.value);
  return idx >= 0 ? idx : 0;
});

const activeStepSpec = computed(
  () => wizardSteps.value[activeStepIndex.value] || wizardSteps.value[0] || null,
);

const prevStepSpec = computed(
  () => wizardSteps.value[activeStepIndex.value - 1] || null,
);

const nextStepSpec = computed(
  () => wizardSteps.value[activeStepIndex.value + 1] || null,
);

const isFirstStep = computed(() => activeStepIndex.value <= 0);
const isLastStep = computed(
  () => activeStepIndex.value >= wizardSteps.value.length - 1,
);

const validImageCount = computed(
  () => editImages.value.filter((i) => Boolean(i.data_url)).length,
);

const canQuickSave = computed(
  () => !isLastStep.value && validImageCount.value > 0,
);

function goToStep(stepId: CastWizardStepId) {
  if (!wizardSteps.value.some((s) => s.id === stepId)) return;
  currentStep.value = stepId;
  scrollEditorToTop();
}

function goPrevStep() {
  if (prevStepSpec.value) {
    goToStep(prevStepSpec.value.id);
  }
}

function goNextStep() {
  if (nextStepSpec.value) {
    goToStep(nextStepSpec.value.id);
  }
}

const generationStatusMessage = computed(() => {
  if (heroGenerating.value) {
    return `正在通过 ${selectedEngineTitle.value} 生成 ${heroCount.value} 张主定妆候选，请稍候...`;
  }
  if (viewsGenerating.value) {
    return `正在通过 ${selectedEngineTitle.value} 锁定主图生成 ${targetViews.value.length} 个多视角定妆照，请稍候...`;
  }
  if (regenViewIdx.value >= 0) {
    const role = editImages.value[regenViewIdx.value]?.role || "";
    return `正在通过 ${selectedEngineTitle.value} 重绘「${roleLabelMap[role] || role || "当前视角"}」...`;
  }
  return "";
});

const lightboxItems = computed<ColabOneImageLightboxItem[]>(() => {
  if (lightboxSource.value === "hero") {
    return heroCandidates.value.map((cand, idx) => ({
      key: cand.id || `hero-${idx}`,
      src: cand.data_url,
      filename: cand.filename || `候选 #${idx + 1}`,
      primaryBadge: selectedHero.value?.id === cand.id ? "已选主图" : `候选 #${idx + 1}`,
      secondaryBadge: cand.engineTitle || undefined,
      thumbLabel: `#${idx + 1}`,
    }));
  }
  if (lightboxSource.value === "views") {
    return editImages.value
      .map((img, idx) => ({ img, idx }))
      .filter(({ img }) => Boolean(img.data_url))
      .map(({ img, idx }) => ({
        key: `view-${idx}`,
        src: img.data_url || "",
        filename: img.filename || roleLabelMap[img.role] || `视图 ${idx + 1}`,
        primaryBadge: roleLabelMap[img.role] || img.role,
        secondaryBadge: idx === 0 ? "主封面" : undefined,
        thumbLabel: roleLabelMap[img.role] || `#${idx + 1}`,
      }));
  }
  return [];
});

const lightboxOpen = computed(
  () =>
    Boolean(lightboxSource.value && lightboxActiveKey.value) &&
    lightboxItems.value.some((i) => i.key === lightboxActiveKey.value),
);

function openLightbox(source: "hero" | "views", key: string) {
  lightboxSource.value = source;
  lightboxActiveKey.value = key;
}

function closeLightbox() {
  lightboxSource.value = null;
  lightboxActiveKey.value = null;
}

function pickSmartDefaultEngine() {
  const opts = engineOptions.value;
  if (!opts.length) return;
  if (opts.some((o) => o.id === selectedEngine.value && o.ready)) return;
  if (canUseGpu.value && opts.some((o) => o.id === "colab_qwen21")) {
    selectedEngine.value = "colab_qwen21";
    return;
  }
  const firstReady = opts.find((o) => o.ready);
  if (firstReady) {
    selectedEngine.value = firstReady.id;
    return;
  }
  selectedEngine.value = opts[0].id;
}

function refreshOfflineInspirations() {
  const mixed = mixColabOneAnimeChips({
    category: editCategory.value,
    direction: currentDirectionFilter.value,
    count: 6,
    exclude: recentChipsHistory.value.slice(-18),
  });
  inspirationChips.value = mixed;
  recentChipsHistory.value = [
    ...recentChipsHistory.value.slice(-18),
    ...mixed.map((m) => m.text),
  ];
}

function onInspKeywordsPressEnter(ev?: KeyboardEvent) {
  if (ev && (ev.isComposing || ev.keyCode === 229)) return;
  refreshOfflineInspirations();
}

async function refreshAIInspirations() {
  if (aiChipsLoading.value || generationBusy.value) return;
  if (!anyPromptLLMReady.value) {
    const warn = {
      tone: "warning" as const,
      text: "请先在「外部 AI 服务商配置」中填写 OpenAI 或火山方舟 API Key，即可让大模型按选定方向源源不断生成新灵感",
    };
    inspFeedback.value = warn;
    feedback.value = warn;
    emit("open-provider-config");
    return;
  }
  const myDraftGen = draftSessionGen;
  const snapCategory = editCategory.value;
  aiChipsLoading.value = true;
  inspFeedback.value = null;
  try {
    const domain =
      snapCategory === "scene"
        ? "anime_scene"
        : snapCategory === "prop"
          ? "anime_prop"
          : "anime_character";
    const directionText = formatColabOneAnimeDirectionPrompt(
      snapCategory,
      currentDirectionFilter.value,
    );
    const audienceHint =
      snapCategory === "character"
        ? resolveColabOneAnimeArchetypeHint(currentDirectionFilter.value)
        : "all";
    const res = await colabOneCommand<{ ok?: boolean; chips?: string[] }>(
      "ai.prompts.generate",
      {
        provider_id: "auto",
        mode: "chips",
        domain,
        audience: audienceHint,
        style: editStyle.value,
        user_input: directionText,
        count: 6,
        exclude: recentChipsHistory.value.slice(-12),
      },
    );
    if (myDraftGen !== draftSessionGen || !props.open) return;
    const chips = Array.isArray(res?.chips) ? res.chips.filter(Boolean) : [];
    if (!chips.length) {
      throw new Error("大模型未返回有效灵感词，请重试");
    }
    const dirLabel = activeDirectionCount.value > 0 ? "AI 定向" : "AI 灵感";
    inspirationChips.value = chips.map((text, idx) => ({
      text,
      suggestedName: `${snapCategory === "scene" ? "AI 场景" : snapCategory === "prop" ? "AI 道具" : "AI 角色"} ${idx + 1}`,
      styleTag: dirLabel,
    }));
    recentChipsHistory.value = [...recentChipsHistory.value.slice(-18), ...chips];
    inspFeedback.value = {
      tone: "success",
      text: `AI 已按当前方向生成 ${chips.length} 条全新灵感，点卡片填入提示词或直接「填入并抽一批」`,
    };
  } catch (err) {
    if (myDraftGen !== draftSessionGen || !props.open) return;
    inspFeedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : "调用 AI 生成灵感失败",
    };
  } finally {
    aiChipsLoading.value = false;
  }
}

function applyInspirationChip(chip: ColabOneAnimeMixedChip, closeModal = true) {
  if (generationBusy.value) return;
  editPromptZh.value = chip.text;
  editPromptEn.value = "";
  editViewPrompts.value = {};
  if (!editName.value.trim() && chip.suggestedName) {
    editName.value = chip.suggestedName;
  }
  if (closeModal) {
    inspirationModalOpen.value = false;
  }
}

async function applyInspirationAndGenerate(chip: ColabOneAnimeMixedChip) {
  if (generationBusy.value) return;
  applyInspirationChip(chip, true);
  await handleGenerateHeroCandidates();
}

async function handleAIExpandPrompt() {
  if (aiExpandLoading.value || generationBusy.value) return;
  const raw = editPromptZh.value.trim();
  if (!raw) {
    feedback.value = {
      tone: "warning",
      text: "请先输入简单想法（或点「灵感工坊」挑选一条提示词），再点 AI 智能扩写",
    };
    return;
  }
  if (!anyPromptLLMReady.value) {
    feedback.value = {
      tone: "warning",
      text: "请先配置 OpenAI 或火山方舟 API Key 后再使用 AI 智能扩写",
    };
    emit("open-provider-config");
    return;
  }
  const myDraftGen = draftSessionGen;
  aiExpandLoading.value = true;
  feedback.value = null;
  try {
    const domain =
      editCategory.value === "scene"
        ? "anime_scene"
        : editCategory.value === "prop"
          ? "anime_prop"
          : "anime_character";
    const res = await colabOneCommand<{
      summary_zh?: string;
      prompt_zh?: string;
      prompt_en?: string;
      view_prompts?: Record<string, string>;
    }>("ai.prompts.generate", {
      provider_id: "auto",
      mode: "expand",
      domain,
      audience:
        editCategory.value === "character"
          ? resolveColabOneAnimeArchetypeHint(currentDirectionFilter.value)
          : "all",
      style: editStyle.value,
      user_input: raw,
      target_engine: selectedEngine.value,
    });
    if (myDraftGen !== draftSessionGen || !props.open) return;
    if (res?.summary_zh && !editName.value.trim()) {
      editName.value = res.summary_zh.trim();
    }
    if (res?.prompt_zh) {
      editPromptZh.value = res.prompt_zh.trim();
    }
    if (res?.prompt_en) {
      editPromptEn.value = res.prompt_en.trim();
    }
    if (res?.view_prompts && typeof res.view_prompts === "object") {
      editViewPrompts.value = { ...res.view_prompts };
    }
    feedback.value = {
      tone: "success",
      text: "AI 已完成人设细节扩写与中英双语提示词润色，现在可以直接生成定妆照！",
    };
  } catch (err) {
    if (myDraftGen !== draftSessionGen || !props.open) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : "AI 扩写提示词失败",
    };
  } finally {
    aiExpandLoading.value = false;
  }
}

function handlePickedVoiceFromLibrary(picked: ColabOnePickedAudioAsset) {
  if ((picked.item.size || 0) > 32 * 1024 * 1024) {
    emit("notify", t("audioLib.animeCastTooLarge"), "warning");
    return;
  }
  editVoiceRefDataUrl.value = picked.data_url;
  editVoiceRefFilename.value = picked.filename || `${picked.item.name}.wav`;
  editHasVoiceRef.value = true;
  editClearVoiceRef.value = false;
  if (picked.item.ref_text && picked.item.ref_text.trim()) {
    editVoiceRefText.value = picked.item.ref_text.trim();
  }
  if (picked.item.language === "ja" || picked.item.language === "zh") {
    editVoiceLanguage.value = picked.item.language;
  }
  emit("notify", t("audioLib.pickedAppliedToast", { name: picked.item.name }), "success");
}

function stopAudition() {
  auditionGen += 1;
  if (auditionAudioEl) {
    try {
      auditionAudioEl.pause();
      auditionAudioEl.src = "";
    } catch {
      // ignore
    }
    auditionAudioEl = null;
  }
  auditionPlaying.value = false;
  auditionLoading.value = false;
}

onBeforeUnmount(() => {
  stopAudition();
});

async function refreshList() {
  loadingList.value = true;
  try {
    const items = await colabOneListAnimeCast();
    castItems.value = items;
    emit("updated", items);
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : "加载角色与场景资产库失败",
      "error",
    );
  } finally {
    loadingList.value = false;
  }
}

let selectItemReqId = 0;
let draftSessionGen = 0;
let openReqGen = 0;

function resetDraft(category: ColabOneAnimeCastCategory = activeCategory.value) {
  selectItemReqId += 1;
  draftSessionGen += 1;
  stopAudition();
  const prevCategory = editCategory.value;
  editId.value = "";
  editName.value = "";
  editCategory.value = category;
  if (prevCategory !== category) {
    dirKeywords.value = "";
  }
  editStyle.value = "jp_cel";
  editPromptZh.value = "";
  editPromptEn.value = "";
  editViewPrompts.value = {};
  editAspectRatio.value = category === "scene" ? "16:9" : category === "prop" ? "1:1" : "3:4";
  editTtsEngine.value = availableTtsEngines.value[0]?.id || "indextts2";
  editVoicePreset.value = "anime_zh_shonen";
  editVoiceLanguage.value = "zh";
  editVoicePrompt.value = "";
  editVoiceRefText.value = "";
  editVoiceRefFilename.value = "";
  editVoiceRefDataUrl.value = "";
  editHasVoiceRef.value = false;
  editClearVoiceRef.value = false;
  editImages.value = [];
  heroCandidates.value = [];
  selectedHeroId.value = "";
  heroBatchSeq.value = 0;
  inspirationModalOpen.value = false;
  inspFeedback.value = null;
  feedback.value = null;
  advancedVoiceOpen.value = false;
  targetViews.value =
    category === "scene"
      ? ["scene_wide"]
      : category === "prop"
        ? ["prop_detail"]
        : ["side", "back", "expression_happy"];
  viewUploadRole.value =
    category === "scene" ? "scene_wide" : category === "prop" ? "prop_main" : "front";
  currentStep.value = "hero";
  scrollEditorToTop();
  refreshOfflineInspirations();
  markDraftClean();
}

async function selectCastItem(item: ColabOneAnimeCastRecord): Promise<boolean> {
  const reqId = ++selectItemReqId;
  draftSessionGen += 1;
  stopAudition();
  const prevCategory = editCategory.value;
  editId.value = item.id;
  editName.value = item.name || "";
  editCategory.value = (item.category || "character") as ColabOneAnimeCastCategory;
  if (prevCategory !== editCategory.value) {
    dirKeywords.value = "";
  }
  editStyle.value = item.style === "cn_cinematic" ? "cn_cinematic" : "jp_cel";
  editPromptZh.value = item.appearance_prompt_zh || "";
  editPromptEn.value = item.appearance_prompt_en || "";
  editViewPrompts.value = {};
  editAspectRatio.value =
    editCategory.value === "scene" ? "16:9" : editCategory.value === "prop" ? "1:1" : "3:4";
  editTtsEngine.value = item.tts_engine || "indextts2";
  editVoicePreset.value = item.voice_preset || "anime_zh_shonen";
  editVoiceLanguage.value = item.voice_language === "ja" ? "ja" : "zh";
  editVoicePrompt.value = item.voice_prompt || "";
  editVoiceRefText.value = item.voice_ref_text || "";
  editVoiceRefFilename.value = item.voice_ref_filename || "";
  editVoiceRefDataUrl.value = "";
  editHasVoiceRef.value = Boolean(item.has_voice_ref);
  editClearVoiceRef.value = false;
  editImages.value = [];
  heroCandidates.value = [];
  selectedHeroId.value = "";
  heroBatchSeq.value = 0;
  inspirationModalOpen.value = false;
  inspFeedback.value = null;
  feedback.value = null;
  advancedVoiceOpen.value = Boolean(item.has_voice_ref || item.voice_prompt);
  targetViews.value =
    editCategory.value === "scene"
      ? ["scene_wide"]
      : editCategory.value === "prop"
        ? ["prop_detail"]
        : ["side", "back", "expression_happy"];
  viewUploadRole.value =
    editCategory.value === "scene"
      ? "scene_wide"
      : editCategory.value === "prop"
        ? "prop_main"
        : "front";
  currentStep.value = "views";
  scrollEditorToTop();
  markDraftClean();

  const hydrated: Array<ColabOneAnimeCastImageItem & { data_url?: string }> = [];
  for (const img of item.images || []) {
    if (reqId !== selectItemReqId) return false;
    let dataUrl = img.data_url || "";
    const fname = img.filename || img.id;
    if (!dataUrl && item.id && fname) {
      try {
        const res = await colabOneGetAnimeCastImage(item.id, fname);
        if (reqId !== selectItemReqId) return false;
        dataUrl = res?.data_url || "";
      } catch {
        dataUrl = "";
      }
    }
    hydrated.push({ ...img, data_url: dataUrl });
  }
  if (reqId !== selectItemReqId) return false;
  editImages.value = hydrated;
  refreshOfflineInspirations();
  markDraftClean();
  return true;
}

async function duplicateCastItem(item: ColabOneAnimeCastRecord) {
  const ok = await selectCastItem(item);
  if (!ok) return;
  editId.value = "";
  editName.value = `${item.name || "角色"}（副本）`;
  feedback.value = {
    tone: "info",
    text: `已基于「${item.name}」创建新副本，可直接微调定妆照或换装后点「保存资产」`,
  };
}

watch(
  () => props.open,
  async (isOpen) => {
    const myOpenGen = ++openReqGen;
    if (isOpen) {
      if (props.initialCategory) {
        setActiveCategorySilently(props.initialCategory);
      }
      pickSmartDefaultEngine();
      await refreshList();
      if (!props.open || myOpenGen !== openReqGen) return;
      if (props.startNewDraft) {
        resetDraft(activeCategory.value);
      } else {
        const first = filteredCastItems.value[0];
        if (first && !editId.value) {
          await selectCastItem(first);
        } else if (!editId.value) {
          resetDraft(activeCategory.value);
        } else if (!inspirationChips.value.length) {
          refreshOfflineInspirations();
        }
      }
    } else {
      draftSessionGen += 1;
      selectItemReqId += 1;
      stopAudition();
      closeLightbox();
      libraryDrawerOpen.value = false;
      inspirationModalOpen.value = false;
      applyCastReqId += 1;
      applyingCastId.value = "";
    }
  },
);

watch(activeCategory, async (cat) => {
  if (suppressedCategoryTarget === cat) {
    suppressedCategoryTarget = null;
    return;
  }
  if (!props.open || generationBusy.value) return;
  if (editCategory.value !== cat) {
    const firstInCat = castItems.value.find(
      (item) => (item.category || "character") === cat,
    );
    if (firstInCat) {
      await selectCastItem(firstInCat);
    } else {
      resetDraft(cat);
    }
  } else if (!editId.value) {
    resetDraft(cat);
  }
});

watch(editTtsEngine, () => {
  const presets = sortedVoicePresets.value;
  if (presets.length > 0 && !presets.some((p) => p.id === editVoicePreset.value)) {
    editVoicePreset.value = presets[0].id;
  }
});

watch(
  [
    dirGenderAge,
    dirWorldTheme,
    dirVibe,
    dirSceneLighting,
    dirSceneSetting,
    dirPropType,
    dirPropEffect,
  ],
  () => {
    refreshOfflineInspirations();
  },
);

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("读取本地文件失败"));
    reader.readAsDataURL(file);
  });
}

async function onUploadImagesChange(evt: Event) {
  const input = evt.target as HTMLInputElement;
  const files = Array.from(input.files || []);
  input.value = "";
  if (!files.length) return;
  const primaryRole =
    editCategory.value === "scene"
      ? "scene_wide"
      : editCategory.value === "prop"
        ? "prop_main"
        : "front";
  const uploadRole = viewUploadRole.value || primaryRole;
  const uploadAsHero = activeStepId.value === "hero" && uploadRole === primaryRole;

  for (const f of files) {
    if (!uploadAsHero && editImages.value.length >= 8) break;
    try {
      const dataUrl = await readFileAsDataUrl(f);
      const itemId = `local_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
      if (uploadAsHero) {
        const uploadedHero: CastHeroCandidate = {
          id: itemId,
          role: primaryRole,
          filename: f.name,
          mime: f.type || "image/png",
          data_url: dataUrl,
          engineTitle: "本地上传",
          promptZh: editPromptZh.value,
          promptEn: editPromptEn.value,
          style: editStyle.value,
          aspectRatio: editAspectRatio.value,
        };
        heroCandidates.value = mergeHeroCandidatePool(
          [uploadedHero],
          heroCandidates.value,
          itemId,
        );
        selectedHeroId.value = itemId;
        syncHeroIntoEditImages(uploadedHero);
      } else {
        editImages.value.push({
          id: itemId,
          role: uploadRole,
          filename: f.name,
          mime: f.type || "image/png",
          data_url: dataUrl,
        });
      }
    } catch (err) {
      emit("notify", err instanceof Error ? err.message : "图片读取失败", "error");
    }
  }
}

async function onUploadVoiceRefChange(evt: Event) {
  const input = evt.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  try {
    editVoiceRefDataUrl.value = await readFileAsDataUrl(file);
    editVoiceRefFilename.value = file.name;
    editHasVoiceRef.value = true;
    editClearVoiceRef.value = false;
    emit("notify", `已加载角色克隆参考音：${file.name}`, "success");
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "音频读取失败", "error");
  }
}

function handleClearVoiceRef() {
  editVoiceRefDataUrl.value = "";
  editVoiceRefFilename.value = "";
  editVoiceRefText.value = "";
  editHasVoiceRef.value = false;
  editClearVoiceRef.value = true;
}

function ensureSelectedEngineReady(): boolean {
  const eng = selectedEngine.value;
  if (eng === "api_volcengine" && !volcImageReady.value) {
    feedback.value = {
      tone: "warning",
      text: "请先在「外部 AI 服务商配置」中填写字节火山方舟 Seedream API Key",
    };
    emit("open-provider-config", "volcengine");
    return false;
  }
  if (eng === "api_openai" && !openaiImageReady.value) {
    feedback.value = {
      tone: "warning",
      text: "请先在「外部 AI 服务商配置」中填写 OpenAI 官方/兼容 API Key",
    };
    emit("open-provider-config", "openai");
    return false;
  }
  if (eng.startsWith("colab_") && !canUseGpu.value) {
    feedback.value = {
      tone: "warning",
      text: "当前云端 Colab GPU 未启动。你可以先启动 GPU，或直接点击上方「火山方舟 Seedream / OpenAI」零显卡捏角色！",
    };
    return false;
  }
  return true;
}

function syncHeroIntoEditImages(hero: CastHeroCandidate) {
  const primaryRole =
    editCategory.value === "scene"
      ? "scene_wide"
      : editCategory.value === "prop"
        ? "prop_main"
        : "front";
  const heroItem = {
    id: hero.id || `hero_${Date.now()}`,
    role: primaryRole,
    filename: hero.filename || `${primaryRole}.png`,
    mime: hero.mime || "image/png",
    data_url: hero.data_url,
  };
  const idx = editImages.value.findIndex((i) => i.role === primaryRole);
  if (idx >= 0) {
    editImages.value = [
      ...editImages.value.slice(0, idx),
      heroItem,
      ...editImages.value.slice(idx + 1),
    ];
  } else {
    editImages.value = [heroItem, ...editImages.value].slice(0, 8);
  }
}

function selectHeroCandidate(cand: CastHeroCandidate) {
  if (generationBusy.value) return;
  selectedHeroId.value = cand.id || "";
  syncHeroIntoEditImages(cand);
}

function mergeHeroCandidatePool(
  incoming: CastHeroCandidate[],
  existing: CastHeroCandidate[],
  lockedId: string,
): CastHeroCandidate[] {
  const combined = [...incoming, ...existing];
  if (combined.length <= MAX_HERO_CANDIDATE_POOL) return combined;
  const sliced = combined.slice(0, MAX_HERO_CANDIDATE_POOL);
  if (lockedId && !sliced.some((c) => c.id === lockedId)) {
    const locked = existing.find((c) => c.id === lockedId);
    if (locked) {
      sliced[MAX_HERO_CANDIDATE_POOL - 1] = locked;
    }
  }
  return sliced;
}

function reuseHeroCandidateSettings(cand: CastHeroCandidate) {
  if (generationBusy.value) return;
  if (cand.promptZh !== undefined) editPromptZh.value = cand.promptZh;
  if (cand.promptEn !== undefined) editPromptEn.value = cand.promptEn;
  editViewPrompts.value = {};
  if (cand.style) editStyle.value = cand.style;
  if (cand.aspectRatio) editAspectRatio.value = cand.aspectRatio;
  if (cand.engineId && engineOptions.value.some((e) => e.id === cand.engineId)) {
    selectedEngine.value = cand.engineId;
  }
  feedback.value = {
    tone: "info",
    text: `已回填「${cand.engineTitle || selectedEngineTitle.value}」对应的提示词与模型设定，可直接微调并继续抽卡`,
  };
}

function removeHeroCandidate(candId: string) {
  if (generationBusy.value) return;
  const idx = heroCandidates.value.findIndex((c) => c.id === candId);
  if (idx < 0) return;
  const wasSelected = selectedHeroId.value === candId;
  const nextPool = [
    ...heroCandidates.value.slice(0, idx),
    ...heroCandidates.value.slice(idx + 1),
  ];
  heroCandidates.value = nextPool;
  if (wasSelected) {
    if (nextPool.length > 0) {
      const fallback = nextPool[Math.min(idx, nextPool.length - 1)];
      selectedHeroId.value = fallback.id;
      syncHeroIntoEditImages(fallback);
    } else {
      selectedHeroId.value = "";
      editImages.value = editImages.value.filter((img) => img.id !== candId);
    }
  }
}

function clearHeroCandidatePool() {
  if (generationBusy.value) return;
  const poolIds = new Set(heroCandidates.value.map((c) => c.id));
  heroCandidates.value = [];
  selectedHeroId.value = "";
  heroBatchSeq.value = 0;
  editImages.value = editImages.value.filter((img) => !poolIds.has(img.id));
}

// Step 1: Roll 2-4 front hero candidates and retain up to 20 rolling history cards.
async function handleGenerateHeroCandidates() {
  if (generationBusy.value || !ensureSelectedEngineReady()) return;
  const prompt = (editPromptEn.value || editPromptZh.value || editName.value).trim();
  if (!prompt) {
    feedback.value = {
      tone: "warning",
      text: "请先输入外貌/场景描述，或点「灵感工坊」挑选一条提示词后再抽卡！",
    };
    return;
  }
  const myDraftGen = draftSessionGen;
  const snapEngineId = selectedEngine.value;
  const snapEngineTitle = selectedEngineTitle.value;
  const snapPromptZh = editPromptZh.value;
  const snapPromptEn = editPromptEn.value;
  const snapStyle = editStyle.value;
  const snapAspectRatio = editAspectRatio.value;
  const nextBatch = heroBatchSeq.value + 1;

  heroGenerating.value = true;
  feedback.value = null;
  emit("sync");
  try {
    const res = await colabOneGenerateAnimeCastViews({
      step: "hero",
      engine: snapEngineId,
      category: editCategory.value,
      anime_style: snapStyle,
      aspect_ratio: snapAspectRatio,
      prompt,
      view_prompts: editViewPrompts.value,
      count: heroCount.value,
      seed: Math.floor(Math.random() * 900000) + 10000,
    });
    if (myDraftGen !== draftSessionGen || !props.open) return;
    const ts = Date.now();
    const list: CastHeroCandidate[] = (res?.views || [])
      .filter((v) => Boolean(v.data_url))
      .map((v, idx) => ({
        id: `hero_${ts}_${nextBatch}_${idx}_${Math.random().toString(36).slice(2, 6)}`,
        role: v.role || "front",
        filename: v.filename || `hero_${nextBatch}_${idx + 1}.png`,
        mime: v.mime || "image/png",
        data_url: v.data_url,
        engineId: snapEngineId,
        engineTitle: snapEngineTitle,
        promptZh: snapPromptZh,
        promptEn: snapPromptEn,
        style: snapStyle,
        aspectRatio: snapAspectRatio,
        batchSeq: nextBatch,
      }));
    if (!list.length) {
      throw new Error("未收到主定妆候选图，请重试");
    }
    heroBatchSeq.value = nextBatch;
    const prevLockedId = selectedHeroId.value;
    const hadLocked = Boolean(
      prevLockedId && heroCandidates.value.some((c) => c.id === prevLockedId),
    );
    const merged = mergeHeroCandidatePool(list, heroCandidates.value, prevLockedId);
    heroCandidates.value = merged;
    if (!hadLocked) {
      selectedHeroId.value = list[0].id;
      syncHeroIntoEditImages(list[0]);
    }
    feedback.value =
      list.length < heroCount.value
        ? {
            tone: "warning",
            text: `本次请求 ${heroCount.value} 张，实际返回 ${list.length} 张（已追加到候选池，共 ${merged.length}/${MAX_HERO_CANDIDATE_POOL} 张）。你可以直接微调提示词或切换模型继续抽卡。`,
          }
        : {
            tone: "success",
            text: `已用 ${snapEngineTitle} 新抽 ${list.length} 张候选（候选池共 ${merged.length}/${MAX_HERO_CANDIDATE_POOL} 张）！点选最满意的 1 张锁定主锚点，或继续改词/换模型抽卡。`,
          };
  } catch (err) {
    if (myDraftGen !== draftSessionGen || !props.open) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : "生成主定妆候选失败",
    };
  } finally {
    heroGenerating.value = false;
    emit("sync");
  }
}

// Step 2: Lock chosen primary anchor and generate selected turnaround/expression views.
async function handleGenerateTurnaroundViews() {
  if (generationBusy.value || !ensureSelectedEngineReady()) return;
  const anchor = primaryAnchorImage.value;
  const prompt = (editPromptEn.value || editPromptZh.value || editName.value).trim();
  if (!anchor && !prompt) {
    feedback.value = {
      tone: "warning",
      text: "请先在第 1 步生成或上传 1 张主定妆照作为锁脸锚点",
    };
    goToStep("hero");
    return;
  }
  const roles = [...targetViews.value];
  if (!roles.length) {
    feedback.value = { tone: "warning", text: "请至少勾选 1 个需要生成的视角" };
    return;
  }
  const myDraftGen = draftSessionGen;
  viewsGenerating.value = true;
  feedback.value = null;
  emit("sync");
  try {
    const res = await colabOneGenerateAnimeCastViews({
      step: "views",
      engine: selectedEngine.value,
      category: editCategory.value,
      anime_style: editStyle.value,
      aspect_ratio: editAspectRatio.value,
      prompt,
      view_prompts: editViewPrompts.value,
      roles,
      reference_images: anchor ? [anchor] : [],
      seed: Math.floor(Math.random() * 900000) + 10000,
    });
    if (myDraftGen !== draftSessionGen || !props.open) return;
    const views = Array.isArray(res?.views) ? res.views : [];
    for (const v of views) {
      if (!v.data_url) continue;
      const roleKey = v.role || "side";
      const nextItem = {
        id: `gen_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        role: roleKey,
        filename: v.filename || `${roleKey}.png`,
        mime: v.mime || "image/png",
        data_url: v.data_url,
      };
      const existingIdx = editImages.value.findIndex((i) => i.role === roleKey);
      if (existingIdx >= 0 && editCategory.value === "character") {
        editImages.value.splice(existingIdx, 1, nextItem);
      } else if (editImages.value.length < 8) {
        editImages.value.push(nextItem);
      }
    }
    feedback.value = {
      tone: "success",
      text:
        editCategory.value === "character"
          ? `已锁定主定妆照生成 ${views.length} 张多视角定妆！可以点「下一步」配置配音，或直接保存资产。`
          : `已锁定主图生成 ${views.length} 张补充视角！满意后点右下角「保存资产」即可入库。`,
    };
  } catch (err) {
    if (myDraftGen !== draftSessionGen || !props.open) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : "AI 生成多视角定妆照失败",
    };
  } finally {
    viewsGenerating.value = false;
    emit("sync");
  }
}

async function handleRegenerateSingleView(idx: number) {
  const item = editImages.value[idx];
  if (!item || generationBusy.value || !ensureSelectedEngineReady()) return;
  const prompt = (editPromptEn.value || editPromptZh.value || editName.value).trim();
  const anchor = idx === 0 ? "" : primaryAnchorImage.value;
  const myDraftGen = draftSessionGen;
  regenViewIdx.value = idx;
  feedback.value = null;
  try {
    const res = await colabOneGenerateAnimeCastViews({
      step: "views",
      engine: selectedEngine.value,
      category: editCategory.value,
      anime_style: editStyle.value,
      aspect_ratio: editAspectRatio.value,
      prompt,
      view_prompts: editViewPrompts.value,
      roles: [item.role || "front"],
      reference_images: anchor ? [anchor] : [],
      seed: Math.floor(Math.random() * 900000) + 10000,
    });
    if (myDraftGen !== draftSessionGen || !props.open) return;
    const next = res?.views?.[0];
    if (next?.data_url) {
      const targetIdx = editImages.value.findIndex((img) => img.id === item.id);
      const writeIdx = targetIdx >= 0 ? targetIdx : idx;
      if (writeIdx < 0 || writeIdx >= editImages.value.length) return;
      editImages.value.splice(writeIdx, 1, {
        ...item,
        id: item.id || `regen_${Date.now()}`,
        filename: next.filename || item.filename,
        mime: next.mime || "image/png",
        data_url: next.data_url,
      });
      if (writeIdx === 0 && selectedHero.value && item.id === selectedHero.value.id) {
        const hIdx = heroCandidates.value.findIndex((c) => c.id === selectedHero.value?.id);
        if (hIdx >= 0) {
          heroCandidates.value.splice(hIdx, 1, {
            ...heroCandidates.value[hIdx],
            data_url: next.data_url,
          });
        }
      }
      feedback.value = {
        tone: "success",
        text: `已重新绘制「${roleLabelMap[item.role] || item.role}」`,
      };
    }
  } catch (err) {
    if (myDraftGen !== draftSessionGen || !props.open) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : "单视角重绘失败",
    };
  } finally {
    regenViewIdx.value = -1;
  }
}

function setAsPrimaryCover(idx: number) {
  if (idx <= 0 || idx >= editImages.value.length) return;
  const [picked] = editImages.value.splice(idx, 1);
  editImages.value.unshift(picked);
  emit("notify", "已设为主封面定妆照", "info");
}

function openHeroFineTune(cand: CastHeroCandidate) {
  imageEditSource.value = cand.data_url;
  imageEditTarget.value = { kind: "hero", id: cand.id };
  imageEditTitle.value = "微调主定妆候选（自然语言 / 画笔局部改图）";
  imageEditOpen.value = true;
}

function openViewFineTune(idx: number) {
  const item = editImages.value[idx];
  if (!item?.data_url) return;
  imageEditSource.value = item.data_url;
  imageEditTarget.value = { kind: "view", idx };
  imageEditTitle.value = `微调「${roleLabelMap[item.role] || item.role}」（自然语言 / 画笔局部改图）`;
  imageEditOpen.value = true;
}

function handleApplyFineTunedImage(newDataUrl: string) {
  const target = imageEditTarget.value;
  if (!target || !newDataUrl) return;
  if (target.kind === "hero") {
    const idx = heroCandidates.value.findIndex((c) => c.id === target.id);
    if (idx >= 0) {
      const updated = { ...heroCandidates.value[idx], data_url: newDataUrl };
      heroCandidates.value.splice(idx, 1, updated);
      if (selectedHeroId.value === target.id) {
        syncHeroIntoEditImages(updated);
      }
    }
  } else {
    const existing = editImages.value[target.idx];
    if (existing) {
      editImages.value.splice(target.idx, 1, {
        ...existing,
        id: existing.id || `edited_${Date.now()}`,
        data_url: newDataUrl,
      });
      if (target.idx === 0 && selectedHero.value && existing.id === selectedHero.value.id) {
        const hIdx = heroCandidates.value.findIndex((c) => c.id === selectedHero.value?.id);
        if (hIdx >= 0) {
          heroCandidates.value.splice(hIdx, 1, {
            ...heroCandidates.value[hIdx],
            data_url: newDataUrl,
          });
        }
      }
    }
  }
  feedback.value = {
    tone: "success",
    text: "已应用微调后的定妆照，记得点击右下角「保存资产」",
  };
}

function handleSaveFineTunedAsNewView(newDataUrl: string) {
  if (!newDataUrl || editImages.value.length >= 8) {
    emit("notify", "最多保存 8 张定妆视图，请先移除一张再添加", "warning");
    return;
  }
  editImages.value.push({
    id: `variant_${Date.now()}`,
    role:
      editCategory.value === "scene"
        ? "scene_wide"
        : editCategory.value === "prop"
          ? "prop_detail"
          : "expression_happy",
    filename: `anime_variant_${Date.now()}.png`,
    mime: "image/png",
    data_url: newDataUrl,
  });
  feedback.value = {
    tone: "success",
    text: "已将微调版本另存为新视图，你可以随时调整其视角标签",
  };
}

function toggleTargetView(roleId: string, checked: boolean) {
  if (checked) {
    if (!targetViews.value.includes(roleId)) {
      targetViews.value = [...targetViews.value, roleId];
    }
  } else {
    targetViews.value = targetViews.value.filter((r) => r !== roleId);
  }
}

async function handleSaveAsset(pickAfterSave = false): Promise<ColabOneAnimeCastRecord | null> {
  const cleanName = editName.value.trim();
  if (!cleanName) {
    feedback.value = {
      tone: "warning",
      text: "请先给角色/场景起个名字（如：林渊 · 银发剑士）",
    };
    if (activeStepId.value !== "hero") {
      goToStep("hero");
    }
    return null;
  }
  const validImages = editImages.value.filter((i) => i.data_url);
  if (!validImages.length) {
    feedback.value = {
      tone: "warning",
      text: "请至少先生成或上传 1 张定妆照",
    };
    if (activeStepId.value !== "hero") {
      goToStep("hero");
    }
    return null;
  }
  saving.value = true;
  try {
    const payload: Record<string, unknown> = {
      id: editId.value || undefined,
      name: cleanName,
      category: editCategory.value,
      style: editStyle.value,
      engine: selectedEngine.value,
      appearance_prompt_zh: editPromptZh.value.trim(),
      appearance_prompt_en: editPromptEn.value.trim(),
      tts_engine: editTtsEngine.value,
      voice_preset: editVoicePreset.value,
      voice_language: editVoiceLanguage.value,
      voice_prompt: editVoicePrompt.value.trim(),
      voice_ref_text: editVoiceRefText.value.trim(),
      images: validImages.map((img) => ({
        id: img.id,
        role: img.role || "front",
        filename: img.filename || "ref.png",
        mime: img.mime || "image/png",
        data_url: img.data_url,
      })),
    };
    if (editVoiceRefDataUrl.value) {
      payload.voice_ref_data_url = editVoiceRefDataUrl.value;
      payload.voice_ref_filename = editVoiceRefFilename.value || "voice_ref.wav";
    } else if (editClearVoiceRef.value) {
      payload.clear_ref_audio = true;
    }
    const res = await colabOneSaveAnimeCast(payload);
    if (Array.isArray(res?.items)) {
      castItems.value = res.items;
      emit("updated", res.items);
    }
    if (res?.item?.id) {
      editId.value = res.item.id;
      editClearVoiceRef.value = false;
      editVoiceRefDataUrl.value = "";
      editHasVoiceRef.value = Boolean(res.item.has_voice_ref);
      editVoiceRefFilename.value = res.item.voice_ref_filename || "";
      markDraftClean();
    }
    emit("notify", `已保存资产「${cleanName}」`, "success");
    if (pickAfterSave && res?.item) {
      emit("pick-cast", res.item);
      emit("update:open", false);
    } else {
      feedback.value = {
        tone: "success",
        text: `已保存资产「${cleanName}」到资产库！你可以继续微调，或点击右上角「已保存资产库」查看与调用全部成果。`,
      };
    }
    return res?.item || null;
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : "保存资产失败",
      "error",
    );
    return null;
  } finally {
    saving.value = false;
  }
}

async function handleDeleteAsset(id: string) {
  try {
    const res = await colabOneDeleteAnimeCast(id);
    if (Array.isArray(res?.items)) {
      castItems.value = res.items;
      emit("updated", res.items);
    }
    if (editId.value === id) {
      resetDraft(activeCategory.value);
    }
    emit("notify", "已删除该资产", "info");
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "删除失败", "error");
  }
}

async function handleAuditionVoice() {
  if (auditionPlaying.value || auditionLoading.value) {
    stopAudition();
    return;
  }
  if (!canUseGpu.value) {
    emit("notify", t("anime.gpuRequiredHint"), "warning");
    return;
  }
  const myGen = ++auditionGen;
  auditionLoading.value = true;
  try {
    let refAudioInputId = "";
    let refDataUrl = editVoiceRefDataUrl.value;
    if (!refDataUrl && editHasVoiceRef.value && editId.value && editVoiceRefFilename.value) {
      try {
        const fetched = await colabOneGetAnimeCastVoiceAudio(
          editId.value,
          editVoiceRefFilename.value,
        );
        if (fetched?.data_url) refDataUrl = fetched.data_url;
      } catch {
        // fall back to preset audition
      }
    }
    if (myGen !== auditionGen) return;
    if (refDataUrl) {
      const m = /^data:([^;]+);base64,(.+)$/s.exec(refDataUrl.trim());
      if (m) {
        const up = await colabOneCommand<{ id?: string }>("comfyui.input.upload", {
          filename: editVoiceRefFilename.value || "anime_voice_ref.wav",
          data: m[2],
        });
        if (myGen !== auditionGen) return;
        refAudioInputId = String(up?.id || "").trim();
      }
    }
    const sampleText =
      editVoiceLanguage.value === "ja"
        ? "絶対に諦めない！この手で未来を切り開いてみせる！"
        : "放心吧，无论前面有多危险，我都会陪你一起走到最后！";
    const res = await colabOneCommand<{
      cached?: boolean;
      preview_id?: string;
      data?: string;
      mime?: string;
      task?: { id?: string; state?: string; error?: string };
    }>("comfyui.tts.preview", {
      engine_id: editTtsEngine.value || "indextts2",
      voice_preset: editVoicePreset.value || "anime_zh_shonen",
      preview_text: sampleText,
      voice_prompt: editVoicePrompt.value.trim(),
      emotion_prompt: "",
      ref_audio_input_id: refAudioInputId,
      ref_text: refAudioInputId ? editVoiceRefText.value.trim() : "",
      emotion_ref_input_id: "",
    });
    if (myGen !== auditionGen) return;

    let b64 = typeof res?.data === "string" ? res.data.trim() : "";
    let mime = res?.mime || "audio/wav";
    const previewId = typeof res?.preview_id === "string" ? res.preview_id.trim() : "";
    const taskId = typeof res?.task?.id === "string" ? res.task.id.trim() : "";

    if (!b64 && taskId && !res?.cached && res?.task?.state !== "completed") {
      const deadline = Date.now() + 120_000;
      while (myGen === auditionGen && Date.now() < deadline) {
        await new Promise((resolve) => setTimeout(resolve, 1200));
        if (myGen !== auditionGen) return;
        const snap = await colabOneSnapshot();
        const task = (snap?.runtime?.tasks || []).find((tk) => tk.id === taskId);
        if (!task) break;
        if (task.state === "completed") break;
        if (task.state === "failed" || task.state === "cancelled") {
          throw new Error(task.error || "远端 TTS 试听任务失败或已取消");
        }
      }
    }
    if (myGen !== auditionGen) return;

    if (!b64 && previewId) {
      const asset = await colabOneCommand<{ data?: string; mime?: string }>(
        "comfyui.tts.preview.asset",
        { preview_id: previewId },
      );
      if (myGen !== auditionGen) return;
      b64 = typeof asset?.data === "string" ? asset.data.trim() : "";
      if (asset?.mime) mime = asset.mime;
    }
    if (!b64) {
      throw new Error("远端 TTS 试听未返回音频数据");
    }
    const audio = new Audio(`data:${mime};base64,${b64}`);
    auditionAudioEl = audio;
    audio.onended = () => {
      if (auditionAudioEl === audio) auditionPlaying.value = false;
    };
    audio.onerror = () => {
      if (auditionAudioEl === audio) auditionPlaying.value = false;
    };
    await audio.play();
    if (myGen === auditionGen && auditionAudioEl === audio) {
      auditionPlaying.value = true;
    } else {
      try {
        audio.pause();
        audio.src = "";
      } catch {
        // ignore
      }
    }
  } catch (err) {
    if (myGen === auditionGen) {
      stopAudition();
      emit(
        "notify",
        err instanceof Error ? err.message : "试听角色声线失败",
        "error",
      );
    }
  } finally {
    if (myGen === auditionGen) {
      auditionLoading.value = false;
    }
  }
}

async function handleApplyCardAction(item: ColabOneAnimeCastRecord) {
  if (applyingCastId.value) return;
  if (props.pickModeLabel) {
    libraryDrawerOpen.value = false;
    emit("pick-cast", item);
    emit("update:open", false);
    return;
  }
  const reqId = ++applyCastReqId;
  applyingCastId.value = item.id;
  try {
    const imgs: Array<{ role: string; filename: string; data_url: string }> = [];
    for (const img of (item.images || []).slice(0, 4)) {
      const fname = img.filename || img.id;
      if (!fname) continue;
      try {
        const res = await colabOneGetAnimeCastImage(item.id, fname);
        if (reqId !== applyCastReqId || !props.open) return;
        if (res?.data_url) {
          imgs.push({
            role: img.role || "front",
            filename: img.filename || "cast.png",
            data_url: res.data_url,
          });
        }
      } catch {
        // skip missing
      }
    }
    let voiceRef: { filename: string; data_url: string } | null = null;
    if (item.has_voice_ref && item.voice_ref_filename) {
      try {
        const vres = await colabOneGetAnimeCastVoiceAudio(
          item.id,
          item.voice_ref_filename,
        );
        if (reqId !== applyCastReqId || !props.open) return;
        if (vres?.data_url) {
          voiceRef = {
            filename: vres.filename || item.voice_ref_filename || "voice_ref.wav",
            data_url: vres.data_url,
          };
        }
      } catch {
        voiceRef = null;
      }
    }
    if (reqId !== applyCastReqId || !props.open) return;
    libraryDrawerOpen.value = false;
    emit("apply-to-quick", { cast: item, images: imgs, voiceRef });
    emit("update:open", false);
  } finally {
    if (reqId === applyCastReqId) {
      applyingCastId.value = "";
    }
  }
}

function filterVoicePresetOption(
  input: string,
  option?: { label?: unknown; value?: unknown },
): boolean {
  const query = String(input || "").trim().toLowerCase();
  if (!query) return true;
  const hay = `${option?.label ?? ""} ${option?.value ?? ""}`.toLowerCase();
  return hay.includes(query);
}
</script>

<template>
  <AModal
    :open="open"
    :width="'min(95vw, 1220px)'"
    :centered="true"
    :footer="null"
    :z-index="1065"
    wrap-class-name="co-anime-cast-modal-wrap"
    @update:open="(val) => emit('update:open', val)"
  >
    <template #title>
      <div class="co-ac-modal-head">
        <div class="co-ac-modal-head-left">
          <PhUserFocus :size="19" weight="duotone" class="co-ac-accent-icon" />
          <span>{{ t("anime.castStudioTitle") }}</span>
          <ColabOneHelpBadge
            title="为什么要先建角色定妆照？"
            content="先给主角捏一套正面/侧面/背面/表情定妆照并绑定声音，后面生成几十个镜头时 AI 都会参照这套定妆照画图和配音，保证全集不换脸、不串音。"
            tip="新手推荐：跟着最顶部步骤条一步步操作即可；已保存的成果随时点右上角「已保存资产库」抽屉查看。"
          />
        </div>
        <div class="co-ac-modal-head-actions">
          <AButton
            size="small"
            :type="castItems.length > 0 ? 'primary' : 'default'"
            :ghost="castItems.length > 0"
            class="co-ac-head-lib-btn"
            data-testid="anime-cast-open-library-btn"
            @click="openLibraryDrawer"
          >
            <template #icon><PhStack :size="13" /></template>
            <span>已保存资产库</span>
            <span class="co-ac-head-lib-count">{{ castItems.length }}</span>
          </AButton>
          <AButton
            v-if="externalApiAllowed"
            size="small"
            data-testid="anime-cast-open-api-config"
            @click="emit('open-provider-config')"
          >
            <template #icon><PhKey :size="13" /></template>
            配置第三方 API
          </AButton>
        </div>
      </div>
    </template>

    <div class="co-anime-cast-shell" data-testid="anime-cast-studio-modal">
      <input
        ref="imageFileInputRef"
        type="file"
        accept="image/png,image/jpeg,image/webp"
        multiple
        style="display: none"
        @change="onUploadImagesChange"
      />

      <!-- Full-Width Top Hero Stepper -->
      <ColabOneWizardStepper
        :steps="wizardSteps"
        :active-id="activeStepId"
        test-id="anime-cast-stepper"
        step-test-id-prefix="anime-cast-step"
        @select="(id) => goToStep(id as CastWizardStepId)"
      />

      <!-- Scrollable Region on Mobile (Toolbar + Step Content); Desktop keeps Toolbar Fixed -->
      <div ref="castMainScrollRef" class="co-anime-cast-main">
        <!-- Compact Category & Mode Strip -->
        <div class="co-anime-cast-toolbar">
        <div class="co-ac-toolbar-left">
          <div class="co-anime-cast-tabs" role="tablist">
            <button
              type="button"
              class="co-anime-cast-tab"
              :class="{ 'is-active': activeCategory === 'character' }"
              :disabled="generationBusy"
              @click="switchCategoryTab('character')"
            >
              <PhUserFocus :size="14" />
              <span>{{ t("anime.castTabCharacter") }}</span>
              <span class="co-ac-tab-count">{{ categoryCounts.character }}</span>
            </button>
            <button
              type="button"
              class="co-anime-cast-tab"
              :class="{ 'is-active': activeCategory === 'scene' }"
              :disabled="generationBusy"
              @click="switchCategoryTab('scene')"
            >
              <PhImage :size="14" />
              <span>{{ t("anime.castTabScene") }}</span>
              <span class="co-ac-tab-count">{{ categoryCounts.scene }}</span>
            </button>
            <button
              type="button"
              class="co-anime-cast-tab"
              :class="{ 'is-active': activeCategory === 'prop' }"
              :disabled="generationBusy"
              @click="switchCategoryTab('prop')"
            >
              <PhSparkle :size="14" />
              <span>{{ t("anime.castTabProp") }}</span>
              <span class="co-ac-tab-count">{{ categoryCounts.prop }}</span>
            </button>
          </div>

          <span
            class="co-ac-mode-pill"
            :class="editId ? 'is-edit' : 'is-new'"
          >
            {{ editId ? `编辑中 · ${editName.trim() || categoryLabel}` : `新建${categoryLabel}` }}
          </span>

          <ATag
            v-if="pickModeLabel"
            color="blue"
            :bordered="false"
            class="co-ac-toolbar-pick-tag"
          >
            选择模式 · {{ pickModeLabel }}
          </ATag>
        </div>

        <div class="co-ac-toolbar-right">
          <AButton
            v-if="Boolean(editId)"
            type="primary"
            ghost
            size="small"
            :disabled="generationBusy"
            data-testid="anime-cast-new-asset-btn"
            @click="handleNewAssetClick"
          >
            <template #icon><PhPlus :size="13" /></template>
            {{ newAssetBtnLabel }}
          </AButton>

          <APopconfirm
            v-else-if="hasDraftContent"
            title="确定清空当前草稿并重新开始吗？"
            ok-text="清空重置"
            cancel-text="取消"
            :ok-button-props="{ danger: true }"
            :overlay-style="{ zIndex: 1082 }"
            @confirm="resetDraft(activeCategory)"
          >
            <AButton
              size="small"
              type="text"
              class="co-ac-reset-draft-btn"
              :disabled="generationBusy"
              data-testid="anime-cast-reset-draft-btn"
            >
              <template #icon><PhArrowCounterClockwise :size="13" /></template>
              重置草稿
            </AButton>
          </APopconfirm>
        </div>
      </div>

      <!-- Full-Width Focused Step Content -->
      <section class="co-anime-cast-editor">
        <div v-if="generationStatusMessage || feedback" class="co-ac-banners">
          <AAlert
            v-if="generationStatusMessage"
            type="info"
            show-icon
            :message="generationStatusMessage"
          />
          <AAlert
            v-if="feedback"
            :type="feedback.tone"
            show-icon
            closable
            :message="feedback.text"
            @close="feedback = null"
          />
        </div>

        <div ref="editorBodyRef" class="co-ac-step-body">
            <!-- STEP 1: Unified Setup, Model Switcher & Rolling Gacha Candidate Pool -->
            <template v-if="activeStepId === 'hero'">
              <!-- Compact Casting Workbench -->
              <div class="co-anime-section-box co-ac-workbench">
                <div class="co-ac-wb-meta-row">
                  <label class="co-anime-field">
                    <span class="co-ac-label-row">
                      <span>{{
                        editCategory === "scene"
                          ? "场景名称"
                          : editCategory === "prop"
                            ? "道具名称"
                            : "角色名称"
                      }}</span>
                    </span>
                    <AInput
                      v-model:value="editName"
                      placeholder="例如：林渊（银发剑士）/ 可留空自动填"
                      data-testid="anime-cast-name-input"
                    />
                  </label>

                  <div class="co-anime-field">
                    <span class="co-ac-label-row">
                      <span>2D 画风</span>
                      <ColabOneHelpBadge
                        title="2D 画风锚点是什么意思？"
                        content="决定生成定妆照和后续分镜的整体绘画风格，不会跑偏成 3D 塑料感。"
                        :items="[
                          { label: '日系赛璐璐', desc: '经典日本 TV 番剧风格：线条锐利清晰、色块平涂干净明快。' },
                          { label: '国漫厚涂光影', desc: '精致国漫电影/壁纸风格：强调层次笔触、氛围光效与景深质感。' }
                        ]"
                      />
                    </span>
                    <ASelect
                      v-model:value="editStyle"
                      style="width: 100%"
                      :disabled="generationBusy"
                      :dropdown-match-select-width="false"
                    >
                      <ASelectOption value="jp_cel">日系赛璐璐（经典番剧）</ASelectOption>
                      <ASelectOption value="cn_cinematic">国漫厚涂光影（电影氛围）</ASelectOption>
                    </ASelect>
                  </div>

                  <div class="co-anime-field">
                    <span class="co-ac-label-row">
                      <span>画幅</span>
                    </span>
                    <ASelect
                      v-model:value="editAspectRatio"
                      style="width: 100%"
                      :disabled="generationBusy"
                      :dropdown-match-select-width="false"
                    >
                      <ASelectOption value="3:4">3:4 竖版立绘</ASelectOption>
                      <ASelectOption value="9:16">9:16 竖屏</ASelectOption>
                      <ASelectOption value="1:1">1:1 方图</ASelectOption>
                      <ASelectOption value="16:9">16:9 横屏</ASelectOption>
                    </ASelect>
                  </div>

                  <div class="co-anime-field">
                    <span class="co-ac-label-row co-ac-engine-label-row">
                      <span class="co-ac-label-row">
                        <span>生图引擎</span>
                        <ColabOneHelpBadge
                          title="随时切换引擎抽卡对比"
                          :items="[
                            { label: 'Qwen-Image-2.1（默认）', desc: '云端开源免费跑，2D 线条极稳、多图锁脸一致。' },
                            { label: 'MiniMax-H3', desc: '云端 6 步极速出图，适合快速批量多视角。' },
                            { label: 'FLUX.2 [dev]', desc: '云端开源，华丽厚涂与电影光影插画质感。' },
                            { label: '火山方舟 Seedream', desc: '零 GPU 高速 2K API，无需启动云端显卡。' },
                            { label: 'OpenAI 官方/兼容', desc: '零 GPU 官方 API，复杂人设细节理解极准。' }
                          ]"
                        />
                      </span>
                      <button
                        v-if="selectedEngineSpec && !selectedEngineSpec.ready && selectedEngineSpec.isApi"
                        type="button"
                        class="co-ac-inline-config-link"
                        @click="
                          emit(
                            'open-provider-config',
                            selectedEngineSpec.id === 'api_openai' ? 'openai' : 'volcengine',
                          )
                        "
                      >
                        去配置 API Key
                      </button>
                    </span>
                    <ASelect
                      v-model:value="selectedEngine"
                      style="width: 100%"
                      :disabled="generationBusy"
                      :dropdown-match-select-width="false"
                      data-testid="anime-cast-engine-select"
                    >
                      <ASelectOption
                        v-for="eng in engineOptions"
                        :key="eng.id"
                        :value="eng.id"
                      >
                        <div class="co-ac-engine-opt">
                          <span class="co-ac-engine-opt-left">
                            <ColabOneBrandIcon :name="eng.brand" :size="14" />
                            <span>{{ eng.title }}</span>
                          </span>
                          <span class="co-ac-engine-opt-right">
                            <span class="co-ac-engine-opt-badge">{{ eng.badge }}</span>
                            <span
                              class="co-ac-engine-dot"
                              :class="eng.ready ? 'is-ready' : 'is-pending'"
                              :title="eng.ready ? '已就绪' : eng.isApi ? '需配置 API Key' : '需启动云端 GPU'"
                            />
                          </span>
                        </div>
                      </ASelectOption>
                    </ASelect>
                  </div>
                </div>

                <!-- Prompt Editor & Quick Inspiration Workshop Entry -->
                <div class="co-ac-wb-prompt-block">
                  <div class="co-ac-wb-prompt-head">
                    <span class="co-ac-label-row">
                      <strong>{{
                        editCategory === "scene"
                          ? "场景画面提示词"
                          : editCategory === "prop"
                            ? "道具外形提示词"
                            : "角色外貌与服装提示词"
                      }}</strong>
                      <ATag
                        v-if="editPromptEn.trim()"
                        color="success"
                        :bordered="false"
                        class="co-ac-mini-tag"
                      >
                        已含英文精细词
                      </ATag>
                    </span>

                    <div class="co-ac-wb-prompt-actions">
                      <AButton
                        size="small"
                        type="primary"
                        ghost
                        :disabled="generationBusy"
                        data-testid="anime-cast-open-inspiration-btn"
                        @click="openInspirationModal"
                      >
                        <template #icon><PhSparkle :size="13" /></template>
                        <span>灵感工坊</span>
                        <span v-if="activeDirectionCount > 0" class="co-ac-dir-count">
                          {{ activeDirectionCount }}
                        </span>
                      </AButton>
                      <AButton
                        v-if="externalApiAllowed"
                        size="small"
                        :loading="aiExpandLoading"
                        :disabled="generationBusy"
                        data-testid="anime-cast-ai-expand-btn"
                        @click="handleAIExpandPrompt"
                      >
                        <template v-if="!aiExpandLoading" #icon>
                          <PhMagicWand :size="13" />
                        </template>
                        AI 智能扩写
                      </AButton>
                      <button
                        type="button"
                        class="co-ac-collapse-btn"
                        @click="advancedPromptOpen = !advancedPromptOpen"
                      >
                        <PhCaretDown v-if="advancedPromptOpen" :size="12" />
                        <PhCaretRight v-else :size="12" />
                        <span>高级英文词</span>
                      </button>
                    </div>
                  </div>

                  <AInput.TextArea
                    :value="editPromptZh"
                    :rows="2"
                    :disabled="generationBusy"
                    placeholder="直接输入或微调发型发色、瞳色、服装配色后立即抽卡（也可以点右侧「灵感工坊」按方向挑词或让 AI 定向发散）"
                    data-testid="anime-cast-prompt-zh"
                    @update:value="onUserEditPromptZh"
                  />

                  <div v-if="advancedPromptOpen" class="co-ac-advanced-box">
                    <div class="co-anime-field">
                      <span class="co-ac-label-row">
                        <span>英文精细提示词（可选，留空自动使用上方中文）</span>
                        <ColabOneHelpBadge
                          title="为什么提供英文提示词？"
                          content="部分生图模型对英文细节词还原更稳；你只需写中文，点「AI 智能扩写」会自动同步生成英文词，也可以在这里手动微调。"
                        />
                      </span>
                      <AInput.TextArea
                        :value="editPromptEn"
                        :rows="2"
                        :disabled="generationBusy"
                        placeholder="silver high ponytail anime girl, amber eyes, black and gold coat"
                        @update:value="onUserEditPromptEn"
                      />
                    </div>
                  </div>
                </div>
              </div>

              <!-- Full-Height Rolling Gacha Candidate Pool -->
              <div class="co-anime-section-box co-ac-fill-section">
                <div class="co-anime-section-head">
                  <strong class="co-ac-label-row">
                    <span>{{
                      editCategory === "scene"
                        ? "主场景候选池"
                        : editCategory === "prop"
                          ? "道具主图候选池"
                          : "主定妆候选池"
                    }}</span>
                    <ATag
                      v-if="heroCandidates.length > 0"
                      :bordered="false"
                      color="blue"
                      class="co-ac-mini-tag"
                      data-testid="anime-cast-pool-count"
                    >
                      已抽 {{ heroCandidates.length }}/{{ MAX_HERO_CANDIDATE_POOL }}
                    </ATag>
                    <ColabOneHelpBadge
                      title="怎么高效抽卡选角色？"
                      content="每次抽卡都会追加保留在候选池中（最多保留最近 20 张），并标记所用模型。随时改提示词或换模型继续抽，点击卡片底部「复用设定」可一键回填那张图的提示词与引擎；点选最满意的 1 张锁定为主锚点后即可进入下一步扩展多视角。"
                    />
                  </strong>
                  <div class="co-anime-section-actions">
                    <ASelect
                      v-model:value="heroCount"
                      size="small"
                      style="width: 96px"
                      :disabled="generationBusy"
                      :dropdown-match-select-width="false"
                    >
                      <ASelectOption :value="2">生成 2 张</ASelectOption>
                      <ASelectOption :value="3">生成 3 张</ASelectOption>
                      <ASelectOption :value="4">生成 4 张</ASelectOption>
                    </ASelect>
                    <AButton
                      size="small"
                      type="primary"
                      :loading="heroGenerating"
                      :disabled="generationBusy"
                      data-testid="anime-cast-gen-hero-btn"
                      @click="handleGenerateHeroCandidates"
                    >
                      <template v-if="!heroGenerating" #icon>
                        <PhSparkle :size="13" />
                      </template>
                      {{ heroActionLabel }}
                    </AButton>
                    <span class="co-ac-action-sep">或</span>
                    <ASelect
                      v-model:value="viewUploadRole"
                      size="small"
                      style="width: 112px"
                      :dropdown-match-select-width="false"
                    >
                      <ASelectOption
                        v-for="(lbl, key) in roleLabelMap"
                        :key="key"
                        :value="key"
                      >
                        {{ lbl }}
                      </ASelectOption>
                    </ASelect>
                    <AButton
                      size="small"
                      :disabled="generationBusy"
                      @click="imageFileInputRef?.click()"
                    >
                      <template #icon><PhUploadSimple :size="13" /></template>
                      上传定妆照
                    </AButton>
                    <APopconfirm
                      v-if="heroCandidates.length > 0"
                      title="确定清空当前候选池中的所有抽卡记录吗？"
                      ok-text="清空"
                      cancel-text="取消"
                      :ok-button-props="{ danger: true }"
                      :overlay-style="{ zIndex: 1082 }"
                      @confirm="clearHeroCandidatePool"
                    >
                      <AButton
                        size="small"
                        type="text"
                        danger
                        :disabled="generationBusy"
                        data-testid="anime-cast-clear-pool-btn"
                      >
                        清空池
                      </AButton>
                    </APopconfirm>
                  </div>
                </div>

                <!-- Rolling History Candidate Grid -->
                <div v-if="heroCandidates.length > 0" class="co-ac-hero-strip">
                  <div class="co-ac-hero-strip-sub">
                    点选最满意的 1 张锁定为主锚点；可随时修改上方提示词或切换引擎继续抽卡对比（新批次排在最前）：
                  </div>
                  <div
                    class="co-ac-hero-grid"
                    :class="{ 'is-scene': editCategory === 'scene' }"
                    data-testid="anime-cast-hero-grid"
                  >
                    <div
                      v-for="(cand, idx) in heroCandidates"
                      :key="cand.id || idx"
                      class="co-ac-hero-card"
                      :class="{ 'is-selected': selectedHero?.id === cand.id }"
                      :data-testid="`anime-cast-hero-card-${idx}`"
                      @click="selectHeroCandidate(cand)"
                    >
                      <div class="co-ac-hero-media">
                        <img
                          :src="cand.data_url"
                          :alt="cand.filename"
                          class="co-ac-hero-img"
                          :class="heroAspectClass(cand.aspectRatio)"
                        />
                        <span
                          v-if="selectedHero?.id === cand.id"
                          class="co-ac-hero-picked"
                        >
                          <PhCheck :size="12" weight="bold" />
                          主锚点
                        </span>
                        <span
                          v-else-if="heroBatchSeq > 1 && cand.batchSeq === heroBatchSeq"
                          class="co-ac-hero-new-pill"
                        >
                          最新
                        </span>
                        <button
                          type="button"
                          class="co-ac-hero-remove-btn"
                          title="从候选池移除"
                          :disabled="generationBusy"
                          data-testid="anime-cast-hero-remove-btn"
                          @click.stop="removeHeroCandidate(cand.id)"
                        >
                          <PhX :size="12" weight="bold" />
                        </button>
                      </div>
                      <div class="co-ac-hero-meta-bar" @click.stop>
                        <span
                          class="co-ac-hero-engine-tag"
                          :title="`${cand.engineTitle || selectedEngineTitle}${cand.promptZh ? ' · ' + cand.promptZh : ''}`"
                        >
                          {{ cand.engineTitle || selectedEngineTitle }}
                        </span>
                        <div class="co-ac-hero-card-actions">
                          <button
                            type="button"
                            class="co-ac-card-mini-btn"
                            title="复用此图的提示词与模型设定"
                            :disabled="generationBusy"
                            data-testid="anime-cast-hero-reuse-btn"
                            @click="reuseHeroCandidateSettings(cand)"
                          >
                            <PhArrowCounterClockwise :size="12" />
                          </button>
                          <button
                            type="button"
                            class="co-ac-card-mini-btn"
                            title="微调 / 局部改图"
                            :disabled="generationBusy"
                            @click="openHeroFineTune(cand)"
                          >
                            <PhPaintBrush :size="12" />
                          </button>
                          <button
                            type="button"
                            class="co-ac-card-mini-btn"
                            title="放大预览"
                            @click="openLightbox('hero', cand.id || `hero-${idx}`)"
                          >
                            <PhMagnifyingGlassPlus :size="12" />
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>

                <!-- Locked Uploaded / Existing Primary Portrait Showcase -->
                <div v-else-if="primaryAnchorImage" class="co-ac-locked-hero-card">
                  <div class="co-ac-locked-hero-media">
                    <img
                      :src="primaryAnchorImage"
                      alt="主定妆照"
                      class="co-ac-locked-hero-img"
                      @click="
                        primaryAnchorViewIndex >= 0 &&
                          openLightbox('views', `view-${primaryAnchorViewIndex}`)
                      "
                    />
                    <span class="co-ac-hero-picked">
                      <PhCheck :size="12" weight="bold" />
                      当前主锚点
                    </span>
                  </div>
                  <div class="co-ac-locked-hero-meta">
                    <strong>已锁定主定妆照</strong>
                    <p>
                      {{
                        validImageCount > 1
                          ? `画廊共收集 ${validImageCount} 张视角图。你可以直接进入「下一步」继续扩展或管理多视角，也可以在上方微调提示词或换引擎继续抽一批新候选。`
                          : "这张主图将作为锁脸锚点。你可以先局部微调，或直接点右下角「下一步」生成多视角与表情。"
                      }}
                    </p>
                    <div class="co-ac-locked-hero-btns">
                      <AButton
                        v-if="primaryAnchorViewIndex >= 0"
                        size="small"
                        @click="openLightbox('views', `view-${primaryAnchorViewIndex}`)"
                      >
                        <template #icon><PhMagnifyingGlassPlus :size="13" /></template>
                        放大预览
                      </AButton>
                      <AButton
                        v-if="primaryAnchorViewIndex >= 0"
                        size="small"
                        :disabled="generationBusy"
                        @click="openViewFineTune(primaryAnchorViewIndex)"
                      >
                        <template #icon><PhPaintBrush :size="13" /></template>
                        局部微调
                      </AButton>
                      <AButton
                        v-if="primaryAnchorViewIndex >= 0"
                        size="small"
                        :loading="regenViewIdx === primaryAnchorViewIndex"
                        :disabled="generationBusy"
                        @click="handleRegenerateSingleView(primaryAnchorViewIndex)"
                      >
                        <template v-if="regenViewIdx !== primaryAnchorViewIndex" #icon>
                          <PhArrowsClockwise :size="13" />
                        </template>
                        单图重绘
                      </AButton>
                    </div>
                  </div>
                </div>

                <!-- Empty State before First Roll -->
                <div v-else class="co-anime-views-empty">
                  <span>
                    还没有主定妆照：直接编辑上方提示词（或点「灵感工坊」按方向挑词）后点击「{{ heroActionLabel }}」抽一批候选，也可以点击「上传定妆照」导入本地图片。
                  </span>
                </div>

                <div v-if="primaryAnchorImage" class="co-ac-ready-hint">
                  <PhCheckCircle :size="14" weight="fill" />
                  <span>
                    主定妆照已就绪！可以继续改词或换模型抽更多候选对比，满意后点右下角「下一步」扩多视角或「直接保存」。
                  </span>
                </div>
              </div>
            </template>

            <!-- STEP 2: Turnaround Views & Active Gallery -->
            <template v-else-if="activeStepId === 'views'">
              <!-- Missing Anchor Guide -->
              <div v-if="!primaryAnchorImage" class="co-ac-prereq-card">
                <PhWarningCircle :size="24" weight="duotone" class="co-ac-prereq-icon" />
                <div class="co-ac-prereq-text">
                  <strong>还没有锁定主定妆照</strong>
                  <p>
                    请先在第 1 步抽卡生成或上传至少 1 张主图作为锁脸锚点，再在这里一键扩展侧面、背面与表情定妆照。
                  </p>
                </div>
                <div class="co-ac-prereq-actions">
                  <AButton type="primary" size="small" @click="goToStep('hero')">
                    前往第 1 步：{{
                      editCategory === "scene"
                        ? "设定与主场景图"
                        : editCategory === "prop"
                          ? "设定与道具主图"
                          : "设定与主定妆"
                    }}
                  </AButton>
                  <AButton size="small" @click="imageFileInputRef?.click()">
                    <template #icon><PhUploadSimple :size="13" /></template>
                    直接上传图片
                  </AButton>
                </div>
              </div>

              <template v-else>
                <!-- Locked Anchor Reference Bar -->
                <div class="co-ac-anchor-bar">
                  <div class="co-ac-anchor-left">
                    <img
                      :src="primaryAnchorImage"
                      alt="锁脸主锚点"
                      class="co-ac-anchor-thumb"
                      @click="
                        primaryAnchorViewIndex >= 0 &&
                          openLightbox('views', `view-${primaryAnchorViewIndex}`)
                      "
                    />
                    <div class="co-ac-anchor-meta">
                      <span class="co-ac-anchor-title">当前锁脸主锚点</span>
                      <span class="co-ac-anchor-sub">
                        后续生成的新视角将严格保持这张图的五官、发色与服装设定
                      </span>
                    </div>
                  </div>
                  <div class="co-ac-anchor-actions">
                    <ASelect
                      v-model:value="selectedEngine"
                      size="small"
                      class="co-ac-inline-engine-select"
                      :disabled="generationBusy"
                      :dropdown-match-select-width="false"
                    >
                      <ASelectOption
                        v-for="eng in engineOptions"
                        :key="eng.id"
                        :value="eng.id"
                      >
                        {{ eng.title }}{{ eng.ready ? "" : "（未就绪）" }}
                      </ASelectOption>
                    </ASelect>
                    <AButton
                      v-if="primaryAnchorViewIndex >= 0"
                      size="small"
                      :disabled="generationBusy"
                      @click="openViewFineTune(primaryAnchorViewIndex)"
                    >
                      <template #icon><PhPaintBrush :size="12" /></template>
                      微调主图
                    </AButton>
                    <AButton size="small" type="link" @click="goToStep('hero')">
                      更换主图
                    </AButton>
                  </div>
                </div>

                <!-- Batch Turnaround Generator -->
                <div class="co-anime-section-box">
                  <div class="co-anime-section-head">
                    <strong class="co-ac-label-row">
                      <span>{{
                        editCategory === "scene"
                          ? "锁定主场景，补充不同机位全景（可选）"
                          : editCategory === "prop"
                            ? "锁定主道具，生成细节与纹饰特写（可选）"
                            : "锁定主图，一键生成其余多视角 / 表情（可选）"
                      }}</span>
                      <ColabOneHelpBadge
                        title="多视角定妆照有什么用？"
                        content="给 AI 提供正面+侧面+背面+常用表情后，角色在分镜里转身、侧脸对话、情绪爆发时依然稳定保持同一张脸和同一套衣服。"
                      />
                    </strong>
                    <AButton
                      size="small"
                      type="primary"
                      :loading="viewsGenerating"
                      :disabled="generationBusy || !targetViews.length"
                      data-testid="anime-cast-gen-views-btn"
                      @click="handleGenerateTurnaroundViews"
                    >
                      <template v-if="!viewsGenerating" #icon>
                        <PhArrowsClockwise :size="13" />
                      </template>
                      锁定主图生成所选视角（{{ targetViews.length }}）
                    </AButton>
                  </div>
                  <div class="co-ac-angle-checks">
                    <ACheckbox
                      v-for="opt in step2AngleOptions"
                      :key="opt.id"
                      :checked="targetViews.includes(opt.id)"
                      :disabled="generationBusy"
                      @change="(e: any) => toggleTargetView(opt.id, Boolean(e.target?.checked))"
                    >
                      {{ opt.label }}
                    </ACheckbox>
                  </div>
                </div>

                <!-- Active Views Gallery -->
                <div class="co-anime-section-box co-ac-fill-section">
                  <div class="co-anime-section-head">
                    <strong class="co-ac-label-row">
                      <span>当前定妆照画廊（已收集 {{ editImages.length }}/8 · 点画笔可随时局部微调）</span>
                    </strong>
                    <div class="co-anime-section-actions">
                      <ASelect
                        v-model:value="viewUploadRole"
                        size="small"
                        style="width: 112px"
                        :dropdown-match-select-width="false"
                      >
                        <ASelectOption
                          v-for="(lbl, key) in roleLabelMap"
                          :key="key"
                          :value="key"
                        >
                          {{ lbl }}
                        </ASelectOption>
                      </ASelect>
                      <AButton
                        size="small"
                        :disabled="generationBusy || editImages.length >= 8"
                        @click="imageFileInputRef?.click()"
                      >
                        <template #icon><PhUploadSimple :size="13" /></template>
                        上传补充图
                      </AButton>
                    </div>
                  </div>

                  <div class="co-anime-views-grid">
                    <div
                      v-for="(img, idx) in editImages"
                      :key="img.id || idx"
                      class="co-anime-view-tile"
                      :class="{ 'is-primary': idx === 0 }"
                    >
                      <div class="co-ac-view-media">
                        <img
                          v-if="img.data_url"
                          :src="img.data_url"
                          :alt="img.role"
                          class="co-anime-view-img"
                          @click="openLightbox('views', `view-${idx}`)"
                        />
                        <span v-if="idx === 0" class="co-ac-cover-badge">
                          <PhStar :size="11" weight="fill" />
                          主封面
                        </span>
                        <div class="co-ac-view-overlay-btns">
                          <button
                            v-if="idx > 0"
                            type="button"
                            class="co-ac-icon-pill"
                            title="设为主封面"
                            @click.stop="setAsPrimaryCover(idx)"
                          >
                            <PhStar :size="12" />
                          </button>
                          <button
                            type="button"
                            class="co-ac-icon-pill"
                            title="放大预览"
                            @click.stop="openLightbox('views', `view-${idx}`)"
                          >
                            <PhMagnifyingGlassPlus :size="12" />
                          </button>
                        </div>
                      </div>
                      <div class="co-ac-view-controls">
                        <ASelect
                          v-model:value="img.role"
                          size="small"
                          class="co-ac-role-select"
                          :dropdown-match-select-width="false"
                        >
                          <ASelectOption
                            v-for="(lbl, key) in roleLabelMap"
                            :key="key"
                            :value="key"
                          >
                            {{ lbl }}
                          </ASelectOption>
                        </ASelect>
                        <div class="co-ac-view-btn-row">
                          <AButton
                            size="small"
                            type="link"
                            :disabled="generationBusy"
                            @click="openViewFineTune(idx)"
                          >
                            <template #icon><PhPaintBrush :size="12" /></template>
                            微调
                          </AButton>
                          <AButton
                            size="small"
                            type="link"
                            :loading="regenViewIdx === idx"
                            :disabled="generationBusy"
                            @click="handleRegenerateSingleView(idx)"
                          >
                            <template v-if="regenViewIdx !== idx" #icon>
                              <PhArrowsClockwise :size="12" />
                            </template>
                            重绘
                          </AButton>
                          <AButton
                            size="small"
                            type="text"
                            danger
                            :disabled="generationBusy"
                            aria-label="移除视图"
                            @click="editImages.splice(idx, 1)"
                          >
                            <template #icon><PhTrash :size="12" /></template>
                          </AButton>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>

                <!-- Inline Name Completion for Scene / Prop Final Step -->
                <div
                  v-if="editCategory !== 'character' && !editName.trim()"
                  class="co-ac-inline-name-bar"
                >
                  <PhWarningCircle :size="15" weight="fill" class="co-ac-warn-icon" />
                  <span>保存前请给{{ categoryLabel }}起个名字：</span>
                  <AInput
                    v-model:value="editName"
                    size="small"
                    class="co-ac-inline-name-input"
                    :placeholder="
                      editCategory === 'scene'
                        ? '例如：樱花天台 · 黄昏'
                        : '例如：星陨长剑'
                    "
                  />
                </div>
              </template>
            </template>

            <!-- STEP 4: Character Voice Binding & Final Review (Character Only) -->
            <template v-else-if="activeStepId === 'voice' && editCategory === 'character'">
              <!-- Pre-save Review Strip -->
              <div class="co-ac-review-bar">
                <div class="co-ac-review-left">
                  <div v-if="validImageCount > 0" class="co-ac-review-thumbs">
                    <img
                      v-for="(img, idx) in editImages.filter((i) => i.data_url).slice(0, 4)"
                      :key="img.id || idx"
                      :src="img.data_url"
                      :alt="img.role"
                      class="co-ac-review-thumb"
                      @click="openLightbox('views', `view-${idx}`)"
                    />
                  </div>
                  <div v-else class="co-ac-review-empty-thumb">
                    <PhWarningCircle :size="18" />
                  </div>

                  <div class="co-ac-review-meta">
                    <div class="co-ac-review-title-row">
                      <template v-if="editName.trim()">
                        <strong>{{ editName.trim() }}</strong>
                      </template>
                      <AInput
                        v-else
                        v-model:value="editName"
                        size="small"
                        class="co-ac-inline-name-input"
                        placeholder="保存前请输入角色名称..."
                      />
                      <ATag :bordered="false" class="co-ac-mini-tag">
                        {{ editStyle === "cn_cinematic" ? "国漫厚涂" : "日系赛璐璐" }}
                      </ATag>
                      <ATag
                        :bordered="false"
                        :color="validImageCount > 0 ? 'blue' : 'warning'"
                        class="co-ac-mini-tag"
                      >
                        {{
                          validImageCount > 0
                            ? `${validImageCount} 张定妆照`
                            : "尚未添加定妆照"
                        }}
                      </ATag>
                    </div>
                    <span class="co-ac-review-sub">
                      {{
                        validImageCount > 0
                          ? "选好角色专属声线后，点击右下角「保存资产」即可入库复用。"
                          : "保存前还需要至少 1 张定妆照，可先返回第 1 步抽卡生成或上传。"
                      }}
                    </span>
                  </div>
                </div>
                <AButton
                  size="small"
                  type="link"
                  @click="goToStep(validImageCount > 0 ? 'views' : 'hero')"
                >
                  {{ validImageCount > 0 ? "管理定妆照" : "去添加定妆照" }}
                </AButton>
              </div>

              <!-- Character Voice Binding -->
              <div class="co-anime-section-box co-ac-fill-section">
                <div class="co-anime-section-head">
                  <strong class="co-ac-label-row">
                    <PhMicrophone :size="14" class="co-ac-accent-icon" />
                    <span>角色专属配音</span>
                    <ColabOneHelpBadge
                      title="角色专属配音怎么用？"
                      content="给角色选好默认语言和声优音色后，只要这个角色在分镜里说话，系统就会自动用同一副声音配音。需要更像某段真人/动漫声线时，展开下方「高级配音与声音克隆」即可上传 3-10 秒干声。"
                    />
                  </strong>
                  <div class="co-anime-section-actions">
                    <AButton
                      size="small"
                      :loading="auditionLoading"
                      :disabled="!canUseGpu"
                      @click="handleAuditionVoice"
                    >
                      <template v-if="!auditionLoading" #icon>
                        <PhStop v-if="auditionPlaying" :size="13" />
                        <PhPlay v-else :size="13" />
                      </template>
                      {{ auditionPlaying ? "停止试听" : t("anime.castAuditionBtn") }}
                    </AButton>
                  </div>
                </div>

                <div class="co-anime-form-row-2">
                  <div class="co-anime-field">
                    <span>默认配音语种</span>
                    <ASelect
                      v-model:value="editVoiceLanguage"
                      style="width: 100%"
                      :dropdown-match-select-width="false"
                    >
                      <ASelectOption value="zh">中文（国漫配音）</ASelectOption>
                      <ASelectOption value="ja">日语（日番声优）</ASelectOption>
                    </ASelect>
                  </div>

                  <div class="co-anime-field">
                    <span>声优音色预设</span>
                    <ASelect
                      v-model:value="editVoicePreset"
                      show-search
                      :filter-option="filterVoicePresetOption"
                      style="width: 100%"
                      :dropdown-match-select-width="false"
                    >
                      <ASelectOption
                        v-for="p in sortedVoicePresets"
                        :key="p.id"
                        :value="p.id"
                        :label="`${p.name}${p.style ? ` · ${p.style}` : ''}`"
                      >
                        {{ p.name }}{{ p.style ? ` · ${p.style}` : "" }}
                      </ASelectOption>
                    </ASelect>
                  </div>
                </div>

                <div class="co-ac-adv-toggle-row">
                  <button
                    type="button"
                    class="co-ac-collapse-btn"
                    @click="advancedVoiceOpen = !advancedVoiceOpen"
                  >
                    <PhSlidersHorizontal :size="13" />
                    <span>高级配音引擎与声音克隆</span>
                    <ATag
                      v-if="editHasVoiceRef"
                      color="purple"
                      :bordered="false"
                      class="co-ac-mini-tag"
                    >
                      已绑定克隆干声
                    </ATag>
                    <PhCaretDown v-if="advancedVoiceOpen" :size="12" />
                    <PhCaretRight v-else :size="12" />
                  </button>
                </div>

                <div v-if="advancedVoiceOpen" class="co-ac-advanced-box">
                  <div class="co-anime-form-row-2">
                    <div class="co-anime-field">
                      <span class="co-ac-label-row">
                        <span>配音引擎</span>
                        <ColabOneHelpBadge
                          title="配音引擎是什么？"
                          content="决定用哪套 AI 语音合成模型给角色配音。默认引擎对中日二次元情绪表现很稳，通常无需修改。"
                        />
                      </span>
                      <ASelect
                        v-model:value="editTtsEngine"
                        style="width: 100%"
                        :dropdown-match-select-width="false"
                      >
                        <ASelectOption
                          v-for="eng in availableTtsEngines"
                          :key="eng.id"
                          :value="eng.id"
                        >
                          {{ eng.name }}
                        </ASelectOption>
                      </ASelect>
                    </div>

                    <div class="co-anime-field">
                      <span class="co-ac-label-row">
                        <span>声线风格补充（可选）</span>
                        <ColabOneHelpBadge
                          title="声线风格补充"
                          content="用简短中文描述说话气质（如清冷、语速偏慢、带笑意），让配音更有角色辨识度。"
                        />
                      </span>
                      <AInput
                        v-model:value="editVoicePrompt"
                        placeholder="例如：清冷少年音、语速克制、带轻微呼吸感"
                      />
                    </div>
                  </div>

                  <div class="co-anime-field">
                    <span class="co-ac-label-row">
                      <span>专属声音克隆参考音频（可选 3-10 秒无背景音干声）</span>
                      <ColabOneHelpBadge
                        title="什么是声音克隆参考干声？"
                        content="上传一段 3 到 10 秒没有背景音乐的清晰人声，AI 会直接复刻这个音色来念所有台词；也可以从 ColabOne 声音素材库直接选取。"
                      />
                    </span>
                    <div class="co-anime-voice-upload-row">
                      <AButton size="small" @click="voiceFileInputRef?.click()">
                        <template #icon><PhUploadSimple :size="13" /></template>
                        {{ editHasVoiceRef ? "更换参考音" : "上传参考音 WAV/MP3" }}
                      </AButton>
                      <AButton
                        size="small"
                        type="primary"
                        ghost
                        @click="audioLibPickerOpen = true"
                      >
                        <template #icon><PhMusicNotes :size="13" /></template>
                        {{ t("audioLib.pickFromLibraryBtn") }}
                      </AButton>
                      <AButton
                        v-if="editHasVoiceRef"
                        size="small"
                        type="text"
                        danger
                        @click="handleClearVoiceRef"
                      >
                        清除参考音
                      </AButton>
                      <span class="co-anime-voice-fname">
                        {{
                          editVoiceRefFilename ||
                          (editHasVoiceRef ? "已绑定参考音" : "未上传（使用上方声优预设）")
                        }}
                      </span>
                      <input
                        ref="voiceFileInputRef"
                        type="file"
                        accept="audio/wav,audio/mpeg,audio/mp3,audio/flac,audio/ogg,audio/mp4"
                        style="display: none"
                        @change="onUploadVoiceRefChange"
                      />
                    </div>
                  </div>

                  <label v-if="editHasVoiceRef" class="co-anime-field">
                    <span>参考音对应台词文本（声音克隆引擎必填）</span>
                    <AInput
                      v-model:value="editVoiceRefText"
                      placeholder="请逐字填写上传的 3-10 秒参考音频中所说的完整台词"
                    />
                  </label>
                </div>
              </div>
            </template>
        </div>
      </section>
      </div>

      <div class="co-anime-editor-footer">
        <AButton @click="emit('update:open', false)">关闭</AButton>
        <div class="co-ac-footer-right">
          <AButton
            v-if="!isFirstStep"
            :disabled="saving"
            data-testid="anime-cast-prev-step-btn"
            @click="goPrevStep"
          >
            <template #icon><PhCaretLeft :size="13" /></template>
            上一步
          </AButton>

          <template v-if="!isLastStep">
            <AButton
              v-if="canQuickSave && !editId"
              :loading="saving"
              :disabled="generationBusy"
              data-testid="anime-cast-quick-save-btn"
              @click="handleSaveAsset(Boolean(pickModeLabel))"
            >
              <template v-if="!saving" #icon>
                <PhCheck v-if="pickModeLabel" :size="14" />
                <PhFloppyDisk v-else :size="14" />
              </template>
              {{ pickModeLabel ? `直接保存并${pickModeLabel}` : "直接保存" }}
            </AButton>

            <AButton
              :type="editId && canQuickSave ? 'default' : 'primary'"
              :disabled="saving"
              data-testid="anime-cast-next-step-btn"
              @click="goNextStep"
            >
              <span class="co-ac-btn-inline">
                <span>下一步：{{ nextStepSpec?.title }}</span>
                <PhCaretRight :size="13" />
              </span>
            </AButton>

            <AButton
              v-if="editId && canQuickSave"
              type="primary"
              :loading="saving"
              :disabled="generationBusy"
              data-testid="anime-cast-save-btn"
              @click="handleSaveAsset(Boolean(pickModeLabel))"
            >
              <template v-if="!saving" #icon>
                <PhCheck v-if="pickModeLabel" :size="14" />
                <PhFloppyDisk v-else :size="14" />
              </template>
              {{ pickModeLabel ? `保存并${pickModeLabel}` : t("anime.castSaveBtn") }}
            </AButton>
          </template>

          <template v-else>
            <AButton
              v-if="pickModeLabel"
              :loading="saving"
              :disabled="generationBusy"
              @click="handleSaveAsset(false)"
            >
              <template v-if="!saving" #icon><PhFloppyDisk :size="15" /></template>
              仅保存
            </AButton>
            <AButton
              v-if="pickModeLabel"
              type="primary"
              :loading="saving"
              :disabled="generationBusy"
              data-testid="anime-cast-save-btn"
              @click="handleSaveAsset(true)"
            >
              <template v-if="!saving" #icon><PhCheck :size="15" /></template>
              保存并{{ pickModeLabel }}
            </AButton>
            <AButton
              v-else
              type="primary"
              :loading="saving"
              :disabled="generationBusy"
              data-testid="anime-cast-save-btn"
              @click="handleSaveAsset(false)"
            >
              <template v-if="!saving" #icon><PhFloppyDisk :size="15" /></template>
              {{ t("anime.castSaveBtn") }}
            </AButton>
          </template>
        </div>
      </div>
    </div>

    <!-- Slide-Over Saved Assets / Results Drawer -->
    <ADrawer
      :open="libraryDrawerOpen"
      placement="right"
      :width="'min(92vw, 440px)'"
      :z-index="1072"
      :root-style="{ zIndex: 1072 }"
      :header-style="{ padding: '14px 18px' }"
      :body-style="{ padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: '10px', overflow: 'hidden' }"
      root-class-name="co-anime-cast-drawer-root"
      @update:open="(val) => (libraryDrawerOpen = val)"
    >
      <template #title>
        <div class="co-ac-drawer-title">
          <div class="co-ac-drawer-title-left">
            <PhStack :size="17" weight="duotone" class="co-ac-accent-icon" />
            <span>已保存资产库</span>
            <span class="co-ac-tab-count">{{ castItems.length }}</span>
          </div>
          <AButton
            v-if="Boolean(editId)"
            size="small"
            type="primary"
            ghost
            @click="startNewAssetFromDrawer(drawerCategory)"
          >
            <template #icon><PhPlus :size="13" /></template>
            {{
              drawerCategory === "scene"
                ? "新建场景"
                : drawerCategory === "prop"
                  ? "新建道具"
                  : "捏一个新角色"
            }}
          </AButton>
        </div>
      </template>

      <div class="co-ac-drawer-shell" data-testid="anime-cast-library-drawer">
        <div class="co-anime-cast-tabs" role="tablist">
          <button
            type="button"
            class="co-anime-cast-tab"
            :class="{ 'is-active': drawerCategory === 'character' }"
            @click="drawerCategory = 'character'"
          >
            <PhUserFocus :size="14" />
            <span>{{ t("anime.castTabCharacter") }}</span>
            <span class="co-ac-tab-count">{{ categoryCounts.character }}</span>
          </button>
          <button
            type="button"
            class="co-anime-cast-tab"
            :class="{ 'is-active': drawerCategory === 'scene' }"
            @click="drawerCategory = 'scene'"
          >
            <PhImage :size="14" />
            <span>{{ t("anime.castTabScene") }}</span>
            <span class="co-ac-tab-count">{{ categoryCounts.scene }}</span>
          </button>
          <button
            type="button"
            class="co-anime-cast-tab"
            :class="{ 'is-active': drawerCategory === 'prop' }"
            @click="drawerCategory = 'prop'"
          >
            <PhSparkle :size="14" />
            <span>{{ t("anime.castTabProp") }}</span>
            <span class="co-ac-tab-count">{{ categoryCounts.prop }}</span>
          </button>
        </div>

        <div class="co-ac-search-wrap">
          <AInput
            v-model:value="searchQuery"
            size="small"
            allow-clear
            placeholder="搜索已保存资产..."
          >
            <template #prefix>
              <PhMagnifyingGlass :size="13" style="opacity: 0.55" />
            </template>
          </AInput>
        </div>

        <div v-if="loadingList" class="co-anime-cast-empty">
          正在加载资产库...
        </div>
        <div
          v-else-if="drawerFilteredCastItems.length === 0"
          class="co-anime-cast-empty co-ac-drawer-empty"
        >
          <PhStack :size="28" weight="duotone" class="co-ac-drawer-empty-icon" />
          <p>
            {{
              searchQuery.trim()
                ? "没有匹配的资产，试试换个关键词。"
                : t("anime.castEmpty")
            }}
          </p>
        </div>
        <div v-else class="co-anime-cast-cards">
          <div
            v-for="item in drawerFilteredCastItems"
            :key="item.id"
            class="co-anime-cast-card"
            :class="{ 'is-selected': editId === item.id }"
            @click="selectCastItemFromDrawer(item)"
          >
            <img
              v-if="item.thumbnail_data_url"
              :src="item.thumbnail_data_url"
              :alt="item.name"
              class="co-anime-cast-thumb"
            />
            <div v-else class="co-anime-cast-thumb is-placeholder">
              <PhUserFocus :size="22" />
            </div>
            <div class="co-anime-cast-card-meta">
              <strong class="co-anime-cast-card-name" :title="item.name">
                {{ item.name }}
              </strong>
              <div class="co-anime-cast-card-tags">
                <ATag :bordered="false" color="blue" class="co-ac-mini-tag">
                  {{ (item.images || []).length }} 视角
                </ATag>
                <ATag :bordered="false" class="co-ac-mini-tag">
                  {{ item.style === "cn_cinematic" ? "国漫厚涂" : "日系赛璐璐" }}
                </ATag>
                <ATag
                  v-if="(item.category || 'character') === 'character' && item.has_voice_ref"
                  :bordered="false"
                  color="purple"
                  class="co-ac-mini-tag"
                >
                  克隆声线
                </ATag>
              </div>
              <div class="co-anime-cast-card-actions" @click.stop>
                <AButton
                  size="small"
                  type="link"
                  :loading="applyingCastId === item.id"
                  :disabled="Boolean(applyingCastId) && applyingCastId !== item.id"
                  @click="handleApplyCardAction(item)"
                >
                  <template v-if="applyingCastId !== item.id" #icon><PhCheck :size="12" /></template>
                  {{ pickModeLabel || t("anime.castApplyQuickBtn") }}
                </AButton>
                <div class="co-ac-card-icon-btns">
                  <AButton
                    size="small"
                    type="text"
                    title="打开编辑"
                    :disabled="generationBusy"
                    @click="selectCastItemFromDrawer(item)"
                  >
                    <template #icon><PhPencilSimple :size="12" /></template>
                  </AButton>
                  <AButton
                    size="small"
                    type="text"
                    title="复制一份创建变体"
                    :disabled="generationBusy"
                    @click="duplicateCastItemFromDrawer(item)"
                  >
                    <template #icon><PhCopy :size="12" /></template>
                  </AButton>
                  <APopconfirm
                    title="确定删除这项动漫资产吗？"
                    ok-text="删除"
                    cancel-text="取消"
                    :ok-button-props="{ danger: true }"
                    :overlay-style="{ zIndex: 1082 }"
                    @confirm="handleDeleteAsset(item.id)"
                  >
                    <AButton size="small" type="text" danger>
                      <template #icon><PhTrash :size="12" /></template>
                    </AButton>
                  </APopconfirm>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </ADrawer>

    <!-- Directional Prompt Inspiration Workshop Modal -->
    <AModal
      :open="inspirationModalOpen"
      :width="'min(92vw, 760px)'"
      :centered="true"
      :footer="null"
      :z-index="1085"
      wrap-class-name="co-ac-insp-modal-wrap"
      @update:open="(val) => (inspirationModalOpen = val)"
    >
      <template #title>
        <div class="co-ac-insp-modal-title">
          <PhSparkle :size="17" weight="duotone" class="co-ac-accent-icon" />
          <span>{{
            editCategory === "scene"
              ? "2D 场景灵感工坊"
              : editCategory === "prop"
                ? "2D 道具灵感工坊"
                : "2D 角色灵感工坊"
          }}</span>
          <ATag v-if="activeDirectionCount > 0" :bordered="false" color="blue" class="co-ac-mini-tag">
            已选 {{ activeDirectionCount }} 项方向
          </ATag>
        </div>
      </template>

      <div class="co-ac-insp-body" data-testid="anime-cast-inspiration-modal">
        <!-- Direction Controls -->
        <div class="co-ac-insp-filters">
          <template v-if="editCategory === 'character'">
            <div class="co-ac-insp-filter-row">
              <span class="co-ac-insp-filter-label">性别与年龄</span>
              <div class="co-ac-pill-row">
                <button
                  v-for="opt in COLABONE_ANIME_GENDER_AGE_OPTIONS"
                  :key="opt.id"
                  type="button"
                  class="co-ac-arch-pill"
                  :class="{ 'is-active': dirGenderAge === opt.id }"
                  :data-testid="`anime-cast-dir-gender-${opt.id}`"
                  @click="dirGenderAge = opt.id"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>

            <div class="co-ac-insp-filter-row">
              <span class="co-ac-insp-filter-label">题材世界观</span>
              <div class="co-ac-pill-row">
                <button
                  v-for="opt in COLABONE_ANIME_WORLD_THEME_OPTIONS"
                  :key="opt.id"
                  type="button"
                  class="co-ac-arch-pill"
                  :class="{ 'is-active': dirWorldTheme === opt.id }"
                  :data-testid="`anime-cast-dir-world-${opt.id}`"
                  @click="dirWorldTheme = opt.id"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>

            <div class="co-ac-insp-filter-row">
              <span class="co-ac-insp-filter-label">性格与气质</span>
              <div class="co-ac-pill-row">
                <button
                  v-for="opt in COLABONE_ANIME_VIBE_OPTIONS"
                  :key="opt.id"
                  type="button"
                  class="co-ac-arch-pill"
                  :class="{ 'is-active': dirVibe === opt.id }"
                  :data-testid="`anime-cast-dir-vibe-${opt.id}`"
                  @click="dirVibe = opt.id"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>
          </template>

          <template v-else-if="editCategory === 'scene'">
            <div class="co-ac-insp-filter-row">
              <span class="co-ac-insp-filter-label">时间与光影</span>
              <div class="co-ac-pill-row">
                <button
                  v-for="opt in COLABONE_ANIME_SCENE_LIGHTING_OPTIONS"
                  :key="opt.id"
                  type="button"
                  class="co-ac-arch-pill"
                  :class="{ 'is-active': dirSceneLighting === opt.id }"
                  @click="dirSceneLighting = opt.id"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>

            <div class="co-ac-insp-filter-row">
              <span class="co-ac-insp-filter-label">场景类型</span>
              <div class="co-ac-pill-row">
                <button
                  v-for="opt in COLABONE_ANIME_SCENE_SETTING_OPTIONS"
                  :key="opt.id"
                  type="button"
                  class="co-ac-arch-pill"
                  :class="{ 'is-active': dirSceneSetting === opt.id }"
                  @click="dirSceneSetting = opt.id"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>
          </template>

          <template v-else>
            <div class="co-ac-insp-filter-row">
              <span class="co-ac-insp-filter-label">道具类别</span>
              <div class="co-ac-pill-row">
                <button
                  v-for="opt in COLABONE_ANIME_PROP_TYPE_OPTIONS"
                  :key="opt.id"
                  type="button"
                  class="co-ac-arch-pill"
                  :class="{ 'is-active': dirPropType === opt.id }"
                  @click="dirPropType = opt.id"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>

            <div class="co-ac-insp-filter-row">
              <span class="co-ac-insp-filter-label">材质与特效</span>
              <div class="co-ac-pill-row">
                <button
                  v-for="opt in COLABONE_ANIME_PROP_EFFECT_OPTIONS"
                  :key="opt.id"
                  type="button"
                  class="co-ac-arch-pill"
                  :class="{ 'is-active': dirPropEffect === opt.id }"
                  @click="dirPropEffect = opt.id"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>
          </template>

          <div class="co-ac-insp-filter-row">
            <span class="co-ac-insp-filter-label">自定义关键词</span>
            <AInput
              v-model:value="dirKeywords"
              size="small"
              allow-clear
              :placeholder="
                editCategory === 'scene'
                  ? '可选：如 樱花瓣、积水倒影、浮空轨道（按回车刷新内置词，或点 AI 定向换一批）'
                  : editCategory === 'prop'
                    ? '可选：如 星蓝结晶、黑金雕花、发光符文（按回车刷新内置词，或点 AI 定向换一批）'
                    : '可选：如 银发、太刀、蓝白配、猫耳耳机（按回车刷新内置词，或点 AI 定向换一批）'
              "
              data-testid="anime-cast-insp-keywords"
              @press-enter="onInspKeywordsPressEnter"
            />
          </div>

          <div class="co-ac-insp-toolbar">
            <AButton
              v-if="activeDirectionCount > 0"
              size="small"
              type="text"
              data-testid="anime-cast-insp-reset-btn"
              @click="resetDirectionFilters"
            >
              <template #icon><PhArrowCounterClockwise :size="13" /></template>
              重置方向
            </AButton>
            <span v-else class="co-ac-insp-hint">
              可多维度组合筛选，再点右侧按钮免费洗牌或让 AI 按方向创作
            </span>
            <div class="co-anime-section-actions">
              <AButton
                size="small"
                :disabled="generationBusy"
                data-testid="anime-cast-offline-chips-btn"
                @click="refreshOfflineInspirations"
              >
                <template #icon><PhShuffle :size="13" /></template>
                内置换一批
              </AButton>
              <AButton
                v-if="externalApiAllowed"
                size="small"
                type="primary"
                :loading="aiChipsLoading"
                :disabled="generationBusy"
                data-testid="anime-cast-ai-chips-btn"
                @click="refreshAIInspirations"
              >
                <template v-if="!aiChipsLoading" #icon><PhSparkle :size="13" /></template>
                AI 定向换一批
              </AButton>
            </div>
          </div>
        </div>

        <AAlert
          v-if="inspFeedback"
          :type="inspFeedback.tone"
          show-icon
          closable
          :message="inspFeedback.text"
          @close="inspFeedback = null"
        />

        <!-- Inspiration Cards Grid -->
        <div class="co-ac-insp-cards" data-testid="anime-cast-inspiration-chips">
          <div
            v-for="(chip, idx) in inspirationChips"
            :key="idx"
            class="co-ac-insp-card"
            :data-testid="`anime-cast-insp-card-${idx}`"
            @click="applyInspirationChip(chip, true)"
          >
            <div class="co-ac-insp-card-head">
              <strong class="co-ac-insp-card-name">
                {{ chip.suggestedName || `方案 #${idx + 1}` }}
              </strong>
              <ATag v-if="chip.styleTag" :bordered="false" color="blue" class="co-ac-mini-tag">
                {{ chip.styleTag }}
              </ATag>
            </div>
            <p class="co-ac-insp-card-text">{{ chip.text }}</p>
            <div class="co-ac-insp-card-actions" @click.stop>
              <AButton
                size="small"
                type="text"
                :disabled="generationBusy"
                @click="applyInspirationChip(chip, true)"
              >
                填入提示词
              </AButton>
              <AButton
                size="small"
                type="primary"
                ghost
                :disabled="generationBusy"
                data-testid="anime-cast-insp-apply-roll-btn"
                @click="applyInspirationAndGenerate(chip)"
              >
                <template #icon><PhSparkle :size="12" /></template>
                填入并抽一批
              </AButton>
            </div>
          </div>
        </div>
      </div>
    </AModal>

    <ColabOneAudioLibraryModal
      v-model:open="audioLibPickerOpen"
      mode="picker"
      initial-category="voice_clone"
      :share-mode="shareMode"
      :z-index="1075"
      @select="handlePickedVoiceFromLibrary"
      @notify="(msg, kind) => emit('notify', msg, kind)"
    />

    <ColabOneAnimeImageEditModal
      v-model:open="imageEditOpen"
      :title="imageEditTitle"
      :source-image="imageEditSource"
      :anime-style="editStyle"
      :aspect-ratio="editAspectRatio"
      :target-kind="editCategory"
      :allow-save-as-new="imageEditTarget?.kind === 'view'"
      :gpu-ready="gpuReady"
      :providers="providers"
      :allow-gpu-use="allowGpuUse"
      :allow-external-api="allowExternalApi"
      :z-index="1088"
      @apply="handleApplyFineTunedImage"
      @save-as-new="handleSaveFineTunedAsNewView"
      @open-provider-config="(pid) => emit('open-provider-config', pid)"
      @notify="(msg, kind) => emit('notify', msg, kind)"
    />

    <ColabOneImageLightboxModal
      :open="lightboxOpen"
      title="预览 2D 动漫定妆照"
      :items="lightboxItems"
      :active-key="lightboxActiveKey"
      :z-index="1092"
      modal-test-id="anime-cast-preview-modal"
      test-id-prefix="anime-cast-preview"
      @update:active-key="(k) => (lightboxActiveKey = k)"
      @close="closeLightbox"
    />
  </AModal>
</template>

<style scoped>
:global(.co-anime-cast-modal-wrap .ant-modal) {
  width: min(95vw, 1220px) !important;
  max-width: calc(100vw - 32px);
  padding-bottom: 0;
}

:global(.co-anime-cast-modal-wrap .ant-modal-content) {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: min(820px, calc(100vh - 32px));
  height: min(820px, calc(100dvh - 32px));
  max-height: calc(100vh - 32px);
  max-height: calc(100dvh - 32px);
  overflow: hidden;
  box-sizing: border-box;
}

:global(.co-anime-cast-modal-wrap .ant-modal-header) {
  flex-shrink: 0;
}

:global(.co-anime-cast-modal-wrap .ant-modal-body) {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden !important;
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  :global(.co-anime-cast-modal-wrap .ant-modal) {
    width: calc(100vw - 20px) !important;
    max-width: calc(100vw - 20px);
  }

  :global(.co-anime-cast-modal-wrap .ant-modal-content) {
    height: calc(100vh - 24px);
    height: calc(100dvh - 24px - var(--co-safe-top, 0px) - var(--co-safe-bottom, 0px));
    max-height: calc(100vh - 24px);
    max-height: calc(100dvh - 24px - var(--co-safe-top, 0px) - var(--co-safe-bottom, 0px));
  }
}

.co-ac-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-right: 28px;
  flex-wrap: wrap;
}

.co-ac-modal-head-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.co-ac-modal-head-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.co-ac-head-lib-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.co-ac-head-lib-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 17px;
  padding: 0 5px;
  border-radius: 999px;
  background: var(--co-soft-hover);
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
}

.co-ac-accent-icon {
  color: var(--co-accent);
}

.co-anime-cast-shell {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-anime-cast-main {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-anime-cast-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--co-border);
  flex-shrink: 0;
}

.co-ac-toolbar-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.co-ac-toolbar-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.co-anime-cast-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-anime-cast-tab {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 11px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  cursor: pointer;
  font-size: 12.5px;
  font-weight: 500;
  line-height: 1;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    color 0.16s ease;
}

.co-anime-cast-tab:hover {
  border-color: var(--co-input-border);
  background: var(--co-soft-hover);
  color: var(--co-text);
}

.co-anime-cast-tab.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-weight: 600;
}

.co-ac-tab-count {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--co-subtle);
  font-size: 11px;
  color: var(--co-muted);
}

.co-ac-toolbar-pick-tag {
  margin-inline-end: 0;
  font-size: 12px;
  line-height: 1.5;
}

.co-ac-drawer-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.co-ac-drawer-title-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.co-ac-drawer-shell {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-ac-drawer-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 40px 18px;
}

.co-ac-drawer-empty-icon {
  color: var(--co-muted);
  opacity: 0.65;
}

.co-ac-drawer-empty p {
  margin: 0;
}

.co-ac-search-wrap {
  flex-shrink: 0;
}

.co-anime-cast-empty {
  padding: 24px 12px;
  text-align: center;
  font-size: 12.5px;
  color: var(--co-muted);
  line-height: 1.55;
}

.co-anime-cast-cards {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.co-anime-cast-card {
  display: flex;
  gap: 11px;
  padding: 9px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.co-anime-cast-card:hover {
  border-color: var(--co-input-border);
}

.co-anime-cast-card.is-selected {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-anime-cast-thumb {
  width: 60px;
  height: 78px;
  border-radius: 7px;
  object-fit: cover;
  flex-shrink: 0;
  background: var(--co-subtle);
}

.co-anime-cast-thumb.is-placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--co-muted);
}

.co-anime-cast-card-meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex: 1;
  min-width: 0;
}

.co-anime-cast-card-name {
  font-size: 13.5px;
  color: var(--co-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-anime-cast-card-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.co-ac-mini-tag {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 1.45;
}

.co-anime-cast-card-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  margin-top: auto;
}

.co-ac-card-icon-btns {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.co-anime-cast-card-actions :deep(.ant-btn-link) {
  padding-inline: 2px;
  height: auto;
  font-size: 12px;
}

.co-anime-cast-editor {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-ac-banners {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex-shrink: 0;
}

.co-ac-mode-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.45;
  flex-shrink: 0;
  max-width: 240px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-ac-mode-pill.is-new {
  background: var(--co-selected);
  color: var(--co-accent-strong);
  border: 1px solid var(--co-accent);
}

.co-ac-mode-pill.is-edit {
  background: var(--co-surface);
  color: var(--co-secondary-text);
  border: 1px solid var(--co-border);
}

.co-ac-reset-draft-btn {
  color: var(--co-muted);
  flex-shrink: 0;
}

.co-ac-reset-draft-btn:hover {
  color: var(--co-danger-text, #ef4444);
}

.co-ac-btn-inline {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.co-ac-step-body {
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

.co-ac-context-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 11px;
  border-radius: 9px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  min-width: 0;
}

.co-ac-context-info {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1 1 240px;
}

.co-ac-context-prompt {
  font-size: 12px;
  color: var(--co-secondary-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}

.co-ac-context-prompt.is-empty {
  color: var(--co-muted);
  font-style: italic;
}

.co-ac-context-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.co-ac-inline-engine-select {
  width: 162px;
}

.co-ac-action-sep {
  font-size: 12px;
  color: var(--co-muted);
  padding: 0 2px;
}

.co-ac-locked-hero-card {
  display: flex;
  align-items: center;
  gap: 16px;
  flex: 1 0 auto;
  padding: 16px;
  border-radius: 9px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-ac-locked-hero-media {
  position: relative;
  width: 148px;
  flex-shrink: 0;
  border-radius: 8px;
  overflow: hidden;
  border: 2px solid var(--co-accent);
  background: var(--co-subtle);
}

.co-ac-locked-hero-img {
  display: block;
  width: 100%;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  cursor: zoom-in;
}

.co-ac-locked-hero-meta {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  flex: 1;
}

.co-ac-locked-hero-meta strong {
  font-size: 13.5px;
  color: var(--co-text);
}

.co-ac-locked-hero-meta p {
  margin: 0;
  font-size: 12.5px;
  color: var(--co-secondary-text);
  line-height: 1.55;
}

.co-ac-locked-hero-btns {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ac-ready-hint {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--co-success-border);
  background: var(--co-success-bg);
  color: var(--co-success-text);
  font-size: 12px;
}

.co-ac-prereq-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 10px;
  flex: 1 0 auto;
  min-height: 220px;
  padding: 30px 20px;
  border-radius: 10px;
  border: 1px dashed var(--co-border);
  background: var(--co-subtle);
}

.co-ac-prereq-icon {
  color: var(--co-warning);
}

.co-ac-prereq-text {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-width: 440px;
}

.co-ac-prereq-text strong {
  font-size: 14px;
  color: var(--co-text);
}

.co-ac-prereq-text p {
  margin: 0;
  font-size: 12.5px;
  color: var(--co-secondary-text);
  line-height: 1.5;
}

.co-ac-prereq-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ac-anchor-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 8px 11px;
  border-radius: 9px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-ac-anchor-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1 1 220px;
}

.co-ac-anchor-thumb {
  width: 40px;
  height: 52px;
  border-radius: 6px;
  object-fit: cover;
  border: 1.5px solid var(--co-accent);
  cursor: zoom-in;
  flex-shrink: 0;
}

.co-ac-anchor-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.co-ac-anchor-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ac-anchor-sub {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-ac-anchor-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-ac-review-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-ac-review-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex: 1 1 260px;
}

.co-ac-review-thumbs {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.co-ac-review-thumb {
  width: 38px;
  height: 50px;
  border-radius: 6px;
  object-fit: cover;
  border: 1px solid var(--co-border);
  cursor: zoom-in;
}

.co-ac-review-empty-thumb {
  width: 40px;
  height: 50px;
  border-radius: 6px;
  border: 1px dashed var(--co-warning-border);
  background: var(--co-warning-bg);
  color: var(--co-warning-text);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.co-ac-review-meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  flex: 1;
}

.co-ac-review-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 13.5px;
  color: var(--co-text);
}

.co-ac-review-sub {
  font-size: 12px;
  color: var(--co-muted);
}

.co-ac-inline-name-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 9px 12px;
  border-radius: 9px;
  border: 1px solid var(--co-warning-border);
  background: var(--co-warning-bg);
  color: var(--co-warning-text);
  font-size: 12.5px;
}

.co-ac-warn-icon {
  color: var(--co-warning);
  flex-shrink: 0;
}

.co-ac-inline-name-input {
  width: 220px;
  max-width: 100%;
}

.co-spin {
  animation: co-ac-spin 1s linear infinite;
}

@keyframes co-ac-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

.co-anime-form-row-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  min-width: 0;
}

.co-anime-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  font-size: 12px;
  color: var(--co-secondary-text);
}

.co-ac-label-row {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.co-anime-section-box {
  border: 1px solid var(--co-border);
  border-radius: 10px;
  padding: 12px;
  background: var(--co-subtle);
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  flex-shrink: 0;
}

.co-anime-section-box.co-ac-fill-section {
  flex: 1 0 auto;
}

.co-anime-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
  color: var(--co-text);
}

.co-anime-section-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-ac-pill-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-ac-arch-pill {
  padding: 3px 10px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.co-ac-arch-pill.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-weight: 600;
}

.co-ac-chips-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-ac-chip-btn {
  max-width: 100%;
  padding: 4px 10px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 12px;
  line-height: 1.4;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease,
    color 0.15s ease;
}

.co-ac-chip-btn:hover {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-text);
}

.co-ac-prompt-tools-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ac-prompt-tools-left {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ac-collapse-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 6px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--co-secondary-text);
  font-size: 12px;
  cursor: pointer;
}

.co-ac-collapse-btn:hover {
  background: var(--co-soft-hover);
  color: var(--co-text);
}

.co-ac-advanced-box {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 8px;
  border-top: 1px dashed var(--co-border);
}

.co-ac-engine-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
}

.co-ac-engine-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 9px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  text-align: left;
  cursor: pointer;
  min-width: 0;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.co-ac-engine-card:hover {
  border-color: var(--co-input-border);
}

.co-ac-engine-card.is-selected {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-ac-engine-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  flex-wrap: wrap;
}

.co-ac-engine-name {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ac-engine-desc {
  margin: 0;
  font-size: 11px;
  color: var(--co-secondary-text);
  line-height: 1.38;
}

.co-ac-engine-foot {
  margin-top: auto;
  padding-top: 2px;
}

.co-ac-engine-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
}

.co-ac-engine-status.is-ready {
  color: var(--co-success, #22c55e);
}

.co-ac-engine-status.is-pending {
  color: var(--co-warning, #f59e0b);
}

.co-ac-workbench {
  padding: 10px 12px;
  gap: 8px;
}

.co-ac-wb-meta-row {
  display: grid;
  grid-template-columns: minmax(150px, 1.25fr) minmax(155px, 1.05fr) minmax(110px, 0.72fr) minmax(195px, 1.35fr);
  gap: 10px;
  align-items: end;
  min-width: 0;
}

.co-ac-engine-label-row {
  width: 100%;
  justify-content: space-between;
}

.co-ac-inline-config-link {
  border: none;
  background: transparent;
  padding: 0;
  color: var(--co-accent);
  font-size: 11px;
  cursor: pointer;
}

.co-ac-inline-config-link:hover {
  text-decoration: underline;
}

.co-ac-engine-opt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.co-ac-engine-opt-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-ac-engine-opt-right {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
}

.co-ac-engine-opt-badge {
  font-size: 10.5px;
  color: var(--co-muted);
}

.co-ac-engine-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}

.co-ac-engine-dot.is-ready {
  background: var(--co-success, #22c55e);
}

.co-ac-engine-dot.is-pending {
  background: var(--co-warning, #f59e0b);
}

.co-ac-wb-prompt-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-ac-wb-prompt-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12.5px;
  color: var(--co-text);
}

.co-ac-wb-prompt-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.co-ac-dir-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  margin-left: 3px;
  border-radius: 999px;
  background: var(--co-accent);
  color: #fff;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1;
}

.co-ac-hero-strip {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1 0 auto;
  padding: 10px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-ac-hero-strip-sub {
  font-size: 12px;
  color: var(--co-secondary-text);
}

.co-ac-hero-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(176px, 1fr));
  gap: 10px;
}

.co-ac-hero-grid.is-scene {
  grid-template-columns: repeat(auto-fill, minmax(236px, 1fr));
}

.co-ac-hero-card {
  display: flex;
  flex-direction: column;
  border-radius: 8px;
  overflow: hidden;
  border: 2px solid var(--co-border);
  cursor: pointer;
  background: var(--co-subtle);
  transition: border-color 0.16s ease;
}

.co-ac-hero-card.is-selected {
  border-color: var(--co-accent);
}

.co-ac-hero-media {
  position: relative;
  overflow: hidden;
  background: var(--co-subtle);
}

.co-ac-hero-img {
  display: block;
  width: 100%;
  aspect-ratio: 3 / 4;
  object-fit: cover;
}

.co-ac-hero-img.is-aspect-16-9 {
  aspect-ratio: 16 / 9;
}

.co-ac-hero-img.is-aspect-1-1 {
  aspect-ratio: 1 / 1;
}

.co-ac-hero-img.is-aspect-9-16 {
  aspect-ratio: 9 / 16;
}

.co-ac-hero-picked {
  position: absolute;
  top: 6px;
  left: 6px;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--co-accent);
  color: #fff;
  font-size: 11px;
  font-weight: 600;
}

.co-ac-hero-new-pill {
  position: absolute;
  top: 6px;
  left: 6px;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.72);
  color: #fff;
  font-size: 10.5px;
  font-weight: 600;
}

.co-ac-hero-remove-btn {
  position: absolute;
  top: 6px;
  right: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.24);
  background: rgba(15, 23, 42, 0.65);
  color: #fff;
  cursor: pointer;
  opacity: 0;
  transition: opacity 0.15s ease, background-color 0.15s ease;
}

.co-ac-hero-card:hover .co-ac-hero-remove-btn,
.co-ac-hero-remove-btn:focus-visible {
  opacity: 1;
}

.co-ac-hero-remove-btn:hover {
  background: #ef4444;
}

@media (hover: none), (pointer: coarse) {
  .co-ac-hero-remove-btn {
    opacity: 0.9;
  }
}

.co-ac-hero-meta-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  padding: 5px 7px;
  border-top: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-ac-hero-engine-tag {
  font-size: 11px;
  color: var(--co-secondary-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}

.co-ac-hero-card-actions {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}

.co-ac-card-mini-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 5px;
  border: none;
  background: transparent;
  color: var(--co-secondary-text);
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.co-ac-card-mini-btn:hover {
  background: var(--co-soft-hover);
  color: var(--co-accent);
}

.co-ac-insp-modal-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.co-ac-insp-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: min(72vh, 620px);
  overflow-y: auto;
  padding-right: 2px;
}

.co-ac-insp-filters {
  display: flex;
  flex-direction: column;
  gap: 9px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
}

.co-ac-insp-filter-row {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr);
  align-items: center;
  gap: 8px;
}

.co-ac-insp-filter-label {
  font-size: 12px;
  color: var(--co-secondary-text);
  font-weight: 500;
}

.co-ac-insp-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 4px;
  border-top: 1px dashed var(--co-border);
}

.co-ac-insp-hint {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-ac-insp-cards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.co-ac-insp-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 11px;
  border-radius: 9px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.co-ac-insp-card:hover {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-ac-insp-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.co-ac-insp-card-name {
  font-size: 12.5px;
  color: var(--co-text);
}

.co-ac-insp-card-text {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--co-secondary-text);
  flex: 1 1 auto;
}

.co-ac-insp-card-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  padding-top: 4px;
}

.co-ac-icon-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.2);
  background: rgba(15, 23, 42, 0.72);
  color: #fff;
  cursor: pointer;
}

.co-ac-icon-pill:hover {
  background: var(--co-accent);
}

.co-ac-angle-checks {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
}

.co-anime-views-empty {
  flex: 1 1 auto;
  min-height: 180px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 24px 16px;
  text-align: center;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--co-muted);
  border: 1px dashed var(--co-border);
  border-radius: 8px;
  background: var(--co-surface);
}

.co-anime-views-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(156px, 1fr));
  gap: 10px;
}

.co-anime-view-tile {
  border: 1px solid var(--co-border);
  border-radius: 8px;
  overflow: hidden;
  background: var(--co-surface);
  display: flex;
  flex-direction: column;
}

.co-anime-view-tile.is-primary {
  border-color: var(--co-accent);
}

.co-ac-view-media {
  position: relative;
}

.co-anime-view-img {
  display: block;
  width: 100%;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  cursor: zoom-in;
}

.co-ac-cover-badge {
  position: absolute;
  top: 6px;
  left: 6px;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(245, 158, 11, 0.92);
  color: #fff;
  font-size: 10.5px;
  font-weight: 600;
}

.co-ac-view-overlay-btns {
  position: absolute;
  top: 6px;
  right: 6px;
  display: flex;
  gap: 4px;
}

.co-ac-view-controls {
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.co-ac-role-select {
  width: 100%;
}

.co-ac-view-btn-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.co-ac-view-btn-row :deep(.ant-btn-link) {
  padding-inline: 2px;
  height: auto;
  font-size: 11.5px;
}

.co-ac-adv-toggle-row {
  display: flex;
  align-items: center;
}

.co-anime-voice-upload-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-anime-voice-fname {
  font-size: 12px;
  color: var(--co-muted);
}

.co-anime-editor-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--co-border);
  flex-shrink: 0;
}

.co-ac-footer-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

@media (max-width: 900px) {
  .co-ac-wb-meta-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .co-ac-engine-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 820px) {
  .co-ac-locked-hero-card {
    flex-direction: column;
  }

  .co-anime-form-row-2,
  .co-ac-insp-cards {
    grid-template-columns: minmax(0, 1fr);
  }

  .co-ac-insp-filter-row {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 680px) {
  :global(body .ant-modal-wrap.co-anime-cast-modal-wrap .ant-modal .ant-modal-header) {
    padding: 12px 14px 8px 14px !important;
  }

  :global(body .ant-modal-wrap.co-anime-cast-modal-wrap .ant-modal .ant-modal-body) {
    padding: 8px 14px 12px !important;
  }

  .co-ac-modal-head {
    flex-direction: column;
    align-items: stretch;
    gap: 7px;
    padding-right: 0;
  }

  .co-ac-modal-head-left {
    padding-right: 34px;
    font-size: 14.5px;
    line-height: 1.3;
    min-width: 0;
  }

  .co-ac-modal-head-actions {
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

  .co-ac-modal-head-actions::-webkit-scrollbar {
    display: none;
  }

  .co-ac-modal-head-actions > * {
    flex-shrink: 0;
  }
}

@media (pointer: coarse) and (max-height: 540px) and (min-width: 681px) {
  :global(body .ant-modal-wrap.co-anime-cast-modal-wrap .ant-modal .ant-modal-header) {
    padding: 8px 42px 6px 14px !important;
  }

  :global(body .ant-modal-wrap.co-anime-cast-modal-wrap .ant-modal .ant-modal-body) {
    padding: 6px 14px 10px !important;
  }

  .co-ac-modal-head {
    flex-wrap: nowrap;
    gap: 8px;
    padding-right: 0;
  }

  .co-ac-modal-head-left {
    flex-shrink: 0;
    font-size: 14px;
  }

  .co-ac-modal-head-actions {
    flex-wrap: nowrap;
    overflow-x: auto;
    overflow-y: hidden;
    scrollbar-width: none;
    min-width: 0;
  }

  .co-ac-modal-head-actions::-webkit-scrollbar {
    display: none;
  }

  .co-ac-modal-head-actions > * {
    flex-shrink: 0;
  }
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  .co-anime-cast-shell {
    gap: 8px;
  }

  .co-anime-cast-main {
    overflow-y: auto;
    overflow-x: hidden;
    overscroll-behavior: contain;
    -webkit-overflow-scrolling: touch;
    gap: 8px;
  }

  .co-anime-cast-editor {
    flex: 0 0 auto;
    overflow: visible;
  }

  .co-ac-step-body {
    flex: 0 0 auto;
    overflow: visible;
    padding-right: 0;
    scrollbar-gutter: auto;
  }

  .co-anime-cast-toolbar {
    padding-bottom: 6px;
    gap: 6px 8px;
  }

  .co-ac-toolbar-left {
    width: 100%;
    gap: 6px;
  }

  .co-anime-cast-tabs {
    flex-wrap: nowrap;
    overflow-x: auto;
    overflow-y: hidden;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: none;
    width: 100%;
    padding-bottom: 1px;
  }

  .co-anime-cast-tabs::-webkit-scrollbar {
    display: none;
  }

  .co-anime-cast-tab {
    flex-shrink: 0;
  }

  .co-anime-editor-footer {
    flex-wrap: wrap;
    gap: 6px 8px;
    padding-top: 8px;
  }

  .co-anime-editor-footer :deep(.ant-btn) {
    padding-inline: 10px;
    font-size: 13px;
  }

  .co-ac-footer-right {
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 6px;
    flex: 1 1 auto;
  }
}

@media (max-width: 480px) {
  .co-ac-wb-meta-row {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
