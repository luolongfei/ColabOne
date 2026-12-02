<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Checkbox as ACheckbox,
  Input as AInput,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Select as ASelect,
  SelectOption as ASelectOption,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowsClockwise,
  PhCaretDown,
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
  PhPlay,
  PhPlus,
  PhShuffle,
  PhSlidersHorizontal,
  PhSparkle,
  PhSpinnerGap,
  PhStar,
  PhStop,
  PhTrash,
  PhUploadSimple,
  PhUserFocus,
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
  mixColabOneAnimeChips,
  type ColabOneAnimeArchetypeId,
  type ColabOneAnimeMixedChip,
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

// Progressive disclosure toggles
const advancedPromptOpen = ref(false);
const advancedVoiceOpen = ref(false);

// 5-Engine selection & Two-step character creation state
const selectedEngine = ref<CastEngineId>("colab_qwen21");
const heroCount = ref<number>(2);
const heroGenerating = ref(false);
const heroCandidates = ref<Array<ColabOneAnimeCastImageItem & { data_url: string }>>([]);
const selectedHeroId = ref("");
const targetViews = ref<string[]>(["side", "back", "expression_happy"]);
const viewsGenerating = ref(false);
const regenViewIdx = ref<number>(-1);
const viewUploadRole = ref("front");

// Dual-track prompt inspiration state
const selectedArchetype = ref<ColabOneAnimeArchetypeId>("all");
const inspirationChips = ref<ColabOneAnimeMixedChip[]>([]);
const recentChipsHistory = ref<string[]>([]);
const aiChipsLoading = ref(false);
const aiExpandLoading = ref(false);
const feedback = ref<{ tone: "info" | "success" | "warning" | "error"; text: string } | null>(null);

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

const archetypeOptions: Array<{ id: ColabOneAnimeArchetypeId; label: string }> = [
  { id: "all", label: "全部随机" },
  { id: "shonen", label: "热血少年" },
  { id: "heroine", label: "高颜少女" },
  { id: "guofeng", label: "古风仙侠" },
  { id: "cyber", label: "赛博都市" },
  { id: "mystery", label: "高冷气场" },
  { id: "cute", label: "元气萌系" },
];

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

const selectedEngineTitle = computed(
  () =>
    engineOptions.value.find((e) => e.id === selectedEngine.value)?.title ||
    selectedEngine.value,
);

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
    archetype: selectedArchetype.value,
    count: 6,
    exclude: recentChipsHistory.value.slice(-18),
  });
  inspirationChips.value = mixed;
  recentChipsHistory.value = [
    ...recentChipsHistory.value.slice(-18),
    ...mixed.map((m) => m.text),
  ];
}

async function refreshAIInspirations() {
  if (aiChipsLoading.value || generationBusy.value) return;
  if (!anyPromptLLMReady.value) {
    feedback.value = {
      tone: "warning",
      text: "请先在「外部 AI 服务商配置」中填写 OpenAI 或火山方舟 API Key，即可让大模型源源不断生成新灵感",
    };
    emit("open-provider-config");
    return;
  }
  aiChipsLoading.value = true;
  feedback.value = null;
  try {
    const domain =
      editCategory.value === "scene"
        ? "anime_scene"
        : editCategory.value === "prop"
          ? "anime_prop"
          : "anime_character";
    const res = await colabOneCommand<{ ok?: boolean; chips?: string[] }>(
      "ai.prompts.generate",
      {
        provider_id: "auto",
        mode: "chips",
        domain,
        audience: selectedArchetype.value,
        style: editStyle.value,
        count: 6,
        exclude: recentChipsHistory.value.slice(-12),
      },
    );
    const chips = Array.isArray(res?.chips) ? res.chips.filter(Boolean) : [];
    if (!chips.length) {
      throw new Error("大模型未返回有效灵感词，请重试");
    }
    inspirationChips.value = chips.map((text, idx) => ({
      text,
      suggestedName: `${editCategory.value === "scene" ? "AI 场景" : editCategory.value === "prop" ? "AI 道具" : "AI 角色"} ${idx + 1}`,
    }));
    recentChipsHistory.value = [...recentChipsHistory.value.slice(-18), ...chips];
    feedback.value = {
      tone: "success",
      text: `大模型已生成 ${chips.length} 条全新 2D 动漫灵感，点击任意一条即可直接填入`,
    };
  } catch (err) {
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : "调用 AI 生成灵感失败",
    };
  } finally {
    aiChipsLoading.value = false;
  }
}

function applyInspirationChip(chip: ColabOneAnimeMixedChip) {
  if (generationBusy.value) return;
  editPromptZh.value = chip.text;
  editPromptEn.value = "";
  editViewPrompts.value = {};
  if (!editName.value.trim() && chip.suggestedName) {
    editName.value = chip.suggestedName;
  }
}

async function handleAIExpandPrompt() {
  if (aiExpandLoading.value || generationBusy.value) return;
  const raw = editPromptZh.value.trim();
  if (!raw) {
    feedback.value = {
      tone: "warning",
      text: "请先输入简单想法（或点击上方一条灵感胶囊），再点 AI 智能扩写",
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
      audience: selectedArchetype.value,
      style: editStyle.value,
      user_input: raw,
      target_engine: selectedEngine.value,
    });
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

function resetDraft(category: ColabOneAnimeCastCategory = activeCategory.value) {
  selectItemReqId += 1;
  stopAudition();
  editId.value = "";
  editName.value = "";
  editCategory.value = category;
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
  refreshOfflineInspirations();
}

let selectItemReqId = 0;

async function selectCastItem(item: ColabOneAnimeCastRecord) {
  const reqId = ++selectItemReqId;
  stopAudition();
  editId.value = item.id;
  editName.value = item.name || "";
  editCategory.value = (item.category || "character") as ColabOneAnimeCastCategory;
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
  heroCandidates.value = [];
  selectedHeroId.value = "";
  feedback.value = null;
  advancedVoiceOpen.value = Boolean(item.has_voice_ref || item.voice_prompt);

  const hydrated: Array<ColabOneAnimeCastImageItem & { data_url?: string }> = [];
  for (const img of item.images || []) {
    if (reqId !== selectItemReqId) return;
    let dataUrl = img.data_url || "";
    const fname = img.filename || img.id;
    if (!dataUrl && item.id && fname) {
      try {
        const res = await colabOneGetAnimeCastImage(item.id, fname);
        if (reqId !== selectItemReqId) return;
        dataUrl = res?.data_url || "";
      } catch {
        dataUrl = "";
      }
    }
    hydrated.push({ ...img, data_url: dataUrl });
  }
  if (reqId !== selectItemReqId) return;
  editImages.value = hydrated;
  refreshOfflineInspirations();
}

async function duplicateCastItem(item: ColabOneAnimeCastRecord) {
  await selectCastItem(item);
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
    if (isOpen) {
      if (props.initialCategory) {
        activeCategory.value = props.initialCategory;
      }
      pickSmartDefaultEngine();
      await refreshList();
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
      stopAudition();
      closeLightbox();
    }
  },
);

watch(activeCategory, async (cat) => {
  if (!props.open) return;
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

watch(selectedArchetype, () => {
  if (editCategory.value === "character") {
    refreshOfflineInspirations();
  }
});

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
  for (const f of files) {
    if (editImages.value.length >= 8) break;
    try {
      const dataUrl = await readFileAsDataUrl(f);
      editImages.value.push({
        id: `local_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        role: viewUploadRole.value || "front",
        filename: f.name,
        mime: f.type || "image/png",
        data_url: dataUrl,
      });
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

function syncHeroIntoEditImages(hero: ColabOneAnimeCastImageItem & { data_url: string }) {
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

function selectHeroCandidate(cand: ColabOneAnimeCastImageItem & { data_url: string }) {
  if (generationBusy.value) return;
  selectedHeroId.value = cand.id || "";
  syncHeroIntoEditImages(cand);
}

// Step 1: Generate 2-4 front hero candidates so the user can pick their favorite face/design.
async function handleGenerateHeroCandidates() {
  if (generationBusy.value || !ensureSelectedEngineReady()) return;
  const prompt = (editPromptEn.value || editPromptZh.value || editName.value).trim();
  if (!prompt) {
    feedback.value = {
      tone: "warning",
      text: "请先填写外貌/场景描述，或点选上方一条灵感胶囊！",
    };
    return;
  }
  heroGenerating.value = true;
  feedback.value = null;
  emit("sync");
  try {
    const res = await colabOneGenerateAnimeCastViews({
      step: "hero",
      engine: selectedEngine.value,
      category: editCategory.value,
      anime_style: editStyle.value,
      aspect_ratio: editAspectRatio.value,
      prompt,
      view_prompts: editViewPrompts.value,
      count: heroCount.value,
      seed: Math.floor(Math.random() * 900000) + 10000,
    });
    const list = (res?.views || [])
      .filter((v) => Boolean(v.data_url))
      .map((v, idx) => ({
        id: (v as { id?: string }).id || `hero_${Date.now()}_${idx}`,
        role: v.role || "front",
        filename: v.filename || `hero_${idx + 1}.png`,
        mime: v.mime || "image/png",
        data_url: v.data_url,
      }));
    if (!list.length) {
      throw new Error("未收到主定妆候选图，请重试");
    }
    heroCandidates.value = list;
    selectedHeroId.value = list[0].id;
    syncHeroIntoEditImages(list[0]);
    feedback.value = {
      tone: "success",
      text: `已生成 ${list.length} 张主定妆候选！点选最满意的 1 张（可先局部微调），再点击下方「② 锁定生成其余多视角」。`,
    };
  } catch (err) {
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
      text: "请先完成第 1 步生成/上传 1 张主定妆照作为锁脸锚点",
    };
    return;
  }
  const roles = [...targetViews.value];
  if (!roles.length) {
    feedback.value = { tone: "warning", text: "请至少勾选 1 个需要生成的视角" };
    return;
  }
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
      text: `已锁定主定妆照生成 ${views.length} 张多视角定妆！满意后别忘了点右下角「保存资产」。`,
    };
  } catch (err) {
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
    const next = res?.views?.[0];
    if (next?.data_url) {
      editImages.value.splice(idx, 1, {
        ...item,
        id: `regen_${Date.now()}`,
        filename: next.filename || item.filename,
        mime: next.mime || "image/png",
        data_url: next.data_url,
      });
      feedback.value = {
        tone: "success",
        text: `已重新绘制「${roleLabelMap[item.role] || item.role}」`,
      };
    }
  } catch (err) {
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

function openHeroFineTune(cand: ColabOneAnimeCastImageItem & { data_url: string }) {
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
        id: `edited_${Date.now()}`,
        data_url: newDataUrl,
      });
      if (target.idx === 0 && selectedHero.value) {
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
    return null;
  }
  const validImages = editImages.value.filter((i) => i.data_url);
  if (!validImages.length) {
    feedback.value = {
      tone: "warning",
      text: "请至少先生成或上传 1 张定妆照",
    };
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
    }
    emit("notify", `已保存资产「${cleanName}」`, "success");
    if (pickAfterSave && res?.item) {
      emit("pick-cast", res.item);
      emit("update:open", false);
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
    auditionPlaying.value = true;
    audio.onended = () => {
      if (auditionAudioEl === audio) auditionPlaying.value = false;
    };
    audio.onerror = () => {
      if (auditionAudioEl === audio) auditionPlaying.value = false;
    };
    await audio.play();
  } catch (err) {
    if (myGen === auditionGen) {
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
  if (props.pickModeLabel) {
    emit("pick-cast", item);
    emit("update:open", false);
    return;
  }
  const imgs: Array<{ role: string; filename: string; data_url: string }> = [];
  for (const img of (item.images || []).slice(0, 4)) {
    const fname = img.filename || img.id;
    if (!fname) continue;
    try {
      const res = await colabOneGetAnimeCastImage(item.id, fname);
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
  emit("apply-to-quick", { cast: item, images: imgs, voiceRef });
  emit("update:open", false);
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
            tip="新手推荐：点一条现成灵感，用云端模型或第三方 API 两步就能捏出专属主角！"
          />
        </div>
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
    </template>

    <div class="co-anime-cast-shell" data-testid="anime-cast-studio-modal">
      <!-- Category Tabs + New Button -->
      <div class="co-anime-cast-toolbar">
        <div class="co-anime-cast-tabs" role="tablist">
          <button
            type="button"
            class="co-anime-cast-tab"
            :class="{ 'is-active': activeCategory === 'character' }"
            @click="activeCategory = 'character'"
          >
            <PhUserFocus :size="15" />
            <span>{{ t("anime.castTabCharacter") }}</span>
            <span class="co-ac-tab-count">{{ categoryCounts.character }}</span>
          </button>
          <button
            type="button"
            class="co-anime-cast-tab"
            :class="{ 'is-active': activeCategory === 'scene' }"
            @click="activeCategory = 'scene'"
          >
            <PhImage :size="15" />
            <span>{{ t("anime.castTabScene") }}</span>
            <span class="co-ac-tab-count">{{ categoryCounts.scene }}</span>
          </button>
          <button
            type="button"
            class="co-anime-cast-tab"
            :class="{ 'is-active': activeCategory === 'prop' }"
            @click="activeCategory = 'prop'"
          >
            <PhSparkle :size="15" />
            <span>{{ t("anime.castTabProp") }}</span>
            <span class="co-ac-tab-count">{{ categoryCounts.prop }}</span>
          </button>
        </div>

        <AButton
          type="primary"
          size="small"
          @click="resetDraft(activeCategory)"
        >
          <template #icon><PhPlus :size="14" /></template>
          {{
            activeCategory === "scene"
              ? "新建场景"
              : activeCategory === "prop"
                ? "新建道具"
                : "捏一个新角色"
          }}
        </AButton>
      </div>

      <div class="co-anime-cast-grid">
        <!-- Left Sidebar: Saved Cast Library -->
        <aside class="co-anime-cast-list-pane">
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
            v-else-if="filteredCastItems.length === 0"
            class="co-anime-cast-empty"
          >
            {{
              searchQuery.trim()
                ? "没有匹配的资产，试试换个关键词。"
                : t("anime.castEmpty")
            }}
          </div>
          <div v-else class="co-anime-cast-cards">
            <div
              v-for="item in filteredCastItems"
              :key="item.id"
              class="co-anime-cast-card"
              :class="{ 'is-selected': editId === item.id }"
              @click="selectCastItem(item)"
            >
              <img
                v-if="item.thumbnail_data_url"
                :src="item.thumbnail_data_url"
                :alt="item.name"
                class="co-anime-cast-thumb"
              />
              <div v-else class="co-anime-cast-thumb is-placeholder">
                <PhUserFocus :size="20" />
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
                </div>
                <div class="co-anime-cast-card-actions" @click.stop>
                  <AButton
                    size="small"
                    type="link"
                    @click="handleApplyCardAction(item)"
                  >
                    <template #icon><PhCheck :size="12" /></template>
                    {{ pickModeLabel || t("anime.castApplyQuickBtn") }}
                  </AButton>
                  <AButton
                    size="small"
                    type="text"
                    title="复制一份创建变体"
                    @click="duplicateCastItem(item)"
                  >
                    <template #icon><PhCopy :size="12" /></template>
                  </AButton>
                  <APopconfirm
                    title="确定删除这项动漫资产吗？"
                    ok-text="删除"
                    cancel-text="取消"
                    :ok-button-props="{ danger: true }"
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
        </aside>

        <!-- Right Editor Pane -->
        <section class="co-anime-cast-editor">
          <AAlert
            v-if="feedback"
            :type="feedback.tone"
            show-icon
            closable
            :message="feedback.text"
            @close="feedback = null"
          />

          <!-- Basic Identity Row -->
          <div class="co-anime-form-row-2">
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
                placeholder="例如：林渊（银发剑士）/ 樱花天台"
              />
            </label>
            <div class="co-anime-field">
              <span class="co-ac-label-row">
                <span>2D 画风锚点</span>
                <ColabOneHelpBadge
                  title="2D 画风锚点是什么意思？"
                  content="决定生成定妆照和后续分镜的整体绘画风格，不会跑偏成 3D 塑料感。"
                  :items="[
                    { label: '日系赛璐璐', desc: '经典日本 TV 番剧风格：线条锐利清晰、色块平涂干净明快（类似常见热血/日常日漫）。' },
                    { label: '国漫厚涂光影', desc: '精致国漫电影/壁纸风格：强调层次笔触、氛围光效、景深与大片打光质感。' }
                  ]"
                  tip="新手推荐：想人物线条最稳定不易糊，选默认的「日系赛璐璐」。"
                />
              </span>
              <ASelect
                v-model:value="editStyle"
                style="width: 100%"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="jp_cel">
                  日系赛璐璐（清晰线条 · 经典日漫番剧风）
                </ASelectOption>
                <ASelectOption value="cn_cinematic">
                  国漫厚涂光影（精致笔触 · 电影氛围光效）
                </ASelectOption>
              </ASelect>
            </div>
          </div>

          <!-- Dual-Track Prompt Inspiration Workshop -->
          <div class="co-anime-section-box">
            <div class="co-anime-section-head">
              <strong class="co-ac-label-row">
                <PhSparkle :size="14" weight="duotone" class="co-ac-accent-icon" />
                <span>{{
                  editCategory === "scene"
                    ? "场景画面设定与灵感工坊"
                    : editCategory === "prop"
                      ? "道具外形设定与灵感工坊"
                      : "角色人设与提示词灵感工坊"
                }}</span>
                <ColabOneHelpBadge
                  title="不知道怎么写人设描述？"
                  content="点选下方现成灵感胶囊就会自动填入；点「内置换一换」可免费无限刷新组合，点「AI 换一批」可调用已配置的大模型 API 创作全新设定。"
                  tip="写好大致想法后，还可以点「AI 智能扩写」一键润色成更稳的中英双语生图提示词。"
                />
              </strong>
              <div class="co-anime-section-actions">
                <AButton
                  size="small"
                  :disabled="generationBusy"
                  @click="refreshOfflineInspirations"
                >
                  <template #icon><PhShuffle :size="13" /></template>
                  内置换一换
                </AButton>
                <AButton
                  v-if="externalApiAllowed"
                  size="small"
                  type="primary"
                  ghost
                  :loading="aiChipsLoading"
                  :disabled="generationBusy"
                  data-testid="anime-cast-ai-chips-btn"
                  @click="refreshAIInspirations"
                >
                  <template #icon><PhSparkle :size="13" /></template>
                  AI 换一批
                </AButton>
              </div>
            </div>

            <!-- Archetype Filter Pills (for Characters) -->
            <div v-if="editCategory === 'character'" class="co-ac-pill-row">
              <button
                v-for="arch in archetypeOptions"
                :key="arch.id"
                type="button"
                class="co-ac-arch-pill"
                :class="{ 'is-active': selectedArchetype === arch.id }"
                :disabled="generationBusy"
                @click="selectedArchetype = arch.id"
              >
                {{ arch.label }}
              </button>
            </div>

            <!-- Clickable Inspiration Chips -->
            <div class="co-ac-chips-wrap" data-testid="anime-cast-inspiration-chips">
              <button
                v-for="(chip, idx) in inspirationChips"
                :key="idx"
                type="button"
                class="co-ac-chip-btn"
                :disabled="generationBusy"
                @click="applyInspirationChip(chip)"
              >
                {{ chip.text }}
              </button>
            </div>

            <!-- Main Chinese Prompt -->
            <AInput.TextArea
              v-model:value="editPromptZh"
              :rows="2"
              :disabled="generationBusy"
              placeholder="输入发型发色、瞳色、服装配色与配饰（或直接点选上方一条灵感胶囊填入）"
              data-testid="anime-cast-prompt-zh"
            />

            <div class="co-ac-prompt-tools-bar">
              <div class="co-ac-prompt-tools-left">
                <AButton
                  v-if="externalApiAllowed"
                  size="small"
                  :loading="aiExpandLoading"
                  :disabled="generationBusy"
                  data-testid="anime-cast-ai-expand-btn"
                  @click="handleAIExpandPrompt"
                >
                  <template #icon><PhMagicWand :size="13" /></template>
                  AI 智能扩写提示词
                </AButton>
                <ATag v-if="editPromptEn.trim()" color="success" :bordered="false" class="co-ac-mini-tag">
                  已含英文精细词
                </ATag>
              </div>

              <button
                type="button"
                class="co-ac-collapse-btn"
                @click="advancedPromptOpen = !advancedPromptOpen"
              >
                <PhCaretDown v-if="advancedPromptOpen" :size="12" />
                <PhCaretRight v-else :size="12" />
                <span>高级提示词与画幅（{{ editAspectRatio }}）</span>
              </button>
            </div>

            <div v-if="advancedPromptOpen" class="co-ac-advanced-box">
              <div class="co-anime-form-row-2">
                <label class="co-anime-field">
                  <span class="co-ac-label-row">
                    <span>英文提示词（可选，留空自动用上方中文）</span>
                    <ColabOneHelpBadge
                      title="为什么提供英文提示词？"
                      content="部分生图模型对英文细节词还原更稳；你只需写中文，点「AI 智能扩写」会自动同步生成英文词，也可以在这里微调。"
                    />
                  </span>
                  <AInput.TextArea
                    v-model:value="editPromptEn"
                    :rows="2"
                    placeholder="silver high ponytail anime girl, amber eyes, black and gold coat"
                  />
                </label>
                <div class="co-anime-field">
                  <span class="co-ac-label-row">
                    <span>定妆照画幅比例</span>
                    <ColabOneHelpBadge
                      title="定妆照画幅怎么选？"
                      content="人物立绘推荐 3:4 或 9:16 竖图（从头到脚构图最完整），场景背景推荐 16:9 横图，道具推荐 1:1 方图。"
                    />
                  </span>
                  <ASelect
                    v-model:value="editAspectRatio"
                    style="width: 100%"
                    :dropdown-match-select-width="false"
                  >
                    <ASelectOption value="3:4">3:4 竖版全身立绘（推荐）</ASelectOption>
                    <ASelectOption value="9:16">9:16 漫剧竖屏</ASelectOption>
                    <ASelectOption value="1:1">1:1 居中方图</ASelectOption>
                    <ASelectOption value="16:9">16:9 横屏场景</ASelectOption>
                  </ASelect>
                </div>
              </div>
            </div>
          </div>

          <!-- 5-Engine Selector -->
          <div class="co-anime-section-box">
            <div class="co-anime-section-head">
              <strong class="co-ac-label-row">
                <span>选择捏角色生图引擎（支持 SOTA 开源模型与零 GPU 第三方 API）</span>
                <ColabOneHelpBadge
                  title="5 款生图引擎有什么区别？"
                  :items="[
                    { label: 'Qwen-Image-2.1（默认）', desc: '云端 Colab 开源免费跑，2D 二次元线条最稳、多图锁脸能力极佳。' },
                    { label: 'MiniMax-H3', desc: '云端 6 步极速出图，适合已有参考图时快速批量生成多视角。' },
                    { label: 'FLUX.2 [dev]', desc: '云端开源，画风更偏华丽厚涂、电影光效与精细质感。' },
                    { label: '火山方舟 Seedream', desc: '第三方官方 API，不用开 GPU，秒出 2K 高清 2D 动漫定妆照。' },
                    { label: 'OpenAI 官方/兼容', desc: '第三方官方 API，听懂复杂穿搭和细节设定，零显卡即点即用。' }
                  ]"
                  tip="没启动云端 GPU 时，直接选「火山方舟 Seedream」或「OpenAI」就能立即捏角色！"
                />
              </strong>
            </div>

            <div class="co-ac-engine-grid">
              <button
                v-for="eng in engineOptions"
                :key="eng.id"
                type="button"
                class="co-ac-engine-card"
                :class="{ 'is-selected': selectedEngine === eng.id }"
                :disabled="generationBusy"
                :data-testid="`anime-cast-engine-${eng.id}`"
                @click="selectedEngine = eng.id"
              >
                <div class="co-ac-engine-top">
                  <span class="co-ac-engine-name">
                    <ColabOneBrandIcon :name="eng.brand" :size="14" />
                    <span>{{ eng.title }}</span>
                  </span>
                  <ATag
                    :bordered="false"
                    :color="eng.isApi ? 'green' : eng.id === 'colab_qwen21' ? 'blue' : 'default'"
                    class="co-ac-mini-tag"
                  >
                    {{ eng.badge }}
                  </ATag>
                </div>
                <p class="co-ac-engine-desc">{{ eng.desc }}</p>
                <div class="co-ac-engine-foot">
                  <span
                    class="co-ac-engine-status"
                    :class="eng.ready ? 'is-ready' : 'is-pending'"
                    @click.stop="
                      !eng.ready && eng.isApi
                        ? emit(
                            'open-provider-config',
                            eng.id === 'api_openai' ? 'openai' : 'volcengine',
                          )
                        : (selectedEngine = eng.id)
                    "
                  >
                    <PhCheckCircle v-if="eng.ready" :size="12" weight="fill" />
                    <span>
                      {{
                        eng.ready
                          ? "已就绪"
                          : eng.isApi
                            ? "去配置 API Key"
                            : "需先启动云端 GPU"
                      }}
                    </span>
                  </span>
                </div>
              </button>
            </div>
          </div>

          <!-- Two-Step Curated Portrait Generation Studio -->
          <div class="co-anime-section-box">
            <AAlert
              v-if="generationStatusMessage"
              type="info"
              show-icon
              :message="generationStatusMessage"
            />
            <!-- Step 1: Pick Hero Candidate or Upload -->
            <div class="co-anime-section-head">
              <strong class="co-ac-label-row">
                <span>第 1 步：生成主定妆候选（或上传已有定妆照）</span>
                <ColabOneHelpBadge
                  title="为什么要先挑 1 张主定妆照？"
                  content="像电影选角一样，先出 2 到 4 张正面方案挑出最满意的颜值与服装（还可以先局部微调头发、瞳色或服饰），锁定它之后再生成侧面、背面和表情，全套人物才不会长变样。"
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
                  <template #icon>
                    <PhSpinnerGap v-if="heroGenerating" :size="13" class="co-spin" />
                    <PhSparkle v-else :size="13" />
                  </template>
                  ① 生成正面定妆候选
                </AButton>
                <ASelect
                  v-model:value="viewUploadRole"
                  size="small"
                  style="width: 118px"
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
                <AButton size="small" @click="imageFileInputRef?.click()">
                  <template #icon><PhUploadSimple :size="13" /></template>
                  上传定妆照
                </AButton>
              </div>
              <input
                ref="imageFileInputRef"
                type="file"
                accept="image/png,image/jpeg,image/webp"
                multiple
                style="display: none"
                @change="onUploadImagesChange"
              />
            </div>

            <!-- Hero Candidates Selection Strip -->
            <div v-if="heroCandidates.length > 0" class="co-ac-hero-strip">
              <div class="co-ac-hero-strip-sub">
                点选最满意的 1 张作为锁脸主定妆照（可点画笔先做局部微调，再进入第 2 步）：
              </div>
              <div class="co-ac-hero-grid">
                <div
                  v-for="(cand, idx) in heroCandidates"
                  :key="cand.id || idx"
                  class="co-ac-hero-card"
                  :class="{ 'is-selected': selectedHero?.id === cand.id }"
                  @click="selectHeroCandidate(cand)"
                >
                  <img
                    :src="cand.data_url"
                    :alt="cand.filename"
                    class="co-ac-hero-img"
                  />
                  <span
                    v-if="selectedHero?.id === cand.id"
                    class="co-ac-hero-picked"
                  >
                    <PhCheck :size="12" weight="bold" />
                    主锚点
                  </span>
                  <div class="co-ac-hero-float-actions" @click.stop>
                    <button
                      type="button"
                      class="co-ac-icon-pill"
                      title="放大预览"
                      @click="openLightbox('hero', cand.id || `hero-${idx}`)"
                    >
                      <PhMagnifyingGlassPlus :size="13" />
                    </button>
                    <button
                      type="button"
                      class="co-ac-icon-pill"
                      title="微调 / 局部改图"
                      @click="openHeroFineTune(cand)"
                    >
                      <PhPaintBrush :size="13" />
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <!-- Step 2: Anchor Primary Image & Generate Turnaround / Expressions -->
            <div v-if="primaryAnchorImage" class="co-ac-step2-box">
              <div class="co-anime-section-head">
                <strong class="co-ac-label-row">
                  <span>第 2 步：锁定主图，一键生成其余多视角 / 表情</span>
                  <ColabOneHelpBadge
                    title="多视角定妆照有什么用？"
                    content="给 AI 提供正面+侧面+背面+常用表情后，角色在分镜里转身、侧脸对话、情绪爆发时依然稳定保持同一张脸和同一套衣服。"
                  />
                </strong>
                <AButton
                  size="small"
                  type="primary"
                  ghost
                  :loading="viewsGenerating"
                  :disabled="generationBusy || !targetViews.length"
                  data-testid="anime-cast-gen-views-btn"
                  @click="handleGenerateTurnaroundViews"
                >
                  <template #icon><PhArrowsClockwise :size="13" /></template>
                  ② 锁定主图生成所选视角（{{ targetViews.length }}）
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

            <!-- Saved / Active Views Gallery -->
            <div class="co-ac-gallery-head">
              <span>当前定妆照画廊（已收集 {{ editImages.length }}/8 · 点画笔可随时局部微调）</span>
            </div>
            <div
              v-if="editImages.length === 0"
              class="co-anime-views-empty"
            >
              还没有定妆照：点上方「① 生成正面定妆候选」开始捏角色，或直接点击「上传定妆照」。
            </div>
            <div v-else class="co-anime-views-grid">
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
                      <template #icon><PhArrowsClockwise :size="12" /></template>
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

          <!-- Character Voice Binding (Beginner Simple + Collapsible Advanced Cloning) -->
          <div
            v-if="editCategory === 'character'"
            class="co-anime-section-box"
          >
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
                  <template #icon>
                    <PhStop v-if="auditionPlaying" :size="13" />
                    <PhPlay v-else :size="13" />
                  </template>
                  {{ auditionPlaying ? "停止试听" : t("anime.castAuditionBtn") }}
                </AButton>
              </div>
            </div>

            <!-- Simple Primary Voice Row -->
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

            <!-- Collapsible Advanced Voice & Cloning Section -->
            <div class="co-ac-adv-toggle-row">
              <button
                type="button"
                class="co-ac-collapse-btn"
                @click="advancedVoiceOpen = !advancedVoiceOpen"
              >
                <PhSlidersHorizontal :size="13" />
                <span>高级配音引擎与声音克隆</span>
                <ATag v-if="editHasVoiceRef" color="purple" :bordered="false" class="co-ac-mini-tag">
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

                <label class="co-anime-field">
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
                </label>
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
        </section>
      </div>

      <div class="co-anime-editor-footer">
        <AButton @click="emit('update:open', false)">关闭</AButton>
        <div class="co-ac-footer-right">
          <AButton
            v-if="pickModeLabel"
            :loading="saving"
            :disabled="generationBusy"
            @click="handleSaveAsset(false)"
          >
            <template #icon><PhFloppyDisk :size="15" /></template>
            仅保存
          </AButton>
          <AButton
            v-if="pickModeLabel"
            type="primary"
            :loading="saving"
            :disabled="generationBusy"
            @click="handleSaveAsset(true)"
          >
            <template #icon><PhCheck :size="15" /></template>
            保存并{{ pickModeLabel }}
          </AButton>
          <AButton
            v-else
            type="primary"
            :loading="saving"
            :disabled="generationBusy"
            @click="handleSaveAsset(false)"
          >
            <template #icon><PhFloppyDisk :size="15" /></template>
            {{ t("anime.castSaveBtn") }}
          </AButton>
        </div>
      </div>
    </div>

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
  max-width: calc(100vw - 32px);
  padding-bottom: 0;
}

:global(.co-anime-cast-modal-wrap .ant-modal-content) {
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - 32px);
  max-height: calc(100dvh - 32px);
  overflow: hidden;
}

:global(.co-anime-cast-modal-wrap .ant-modal-header) {
  flex-shrink: 0;
}

:global(.co-anime-cast-modal-wrap .ant-modal-body) {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.co-ac-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-right: 28px;
}

.co-ac-modal-head-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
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

.co-anime-cast-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--co-border);
  flex-shrink: 0;
}

.co-anime-cast-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.co-anime-cast-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  cursor: pointer;
  font-size: 13px;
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

.co-anime-cast-grid {
  display: grid;
  grid-template-columns: 268px minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  gap: 16px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-anime-cast-list-pane {
  border: 1px solid var(--co-border);
  border-radius: 10px;
  background: var(--co-subtle);
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-ac-search-wrap {
  flex-shrink: 0;
}

.co-anime-cast-empty {
  padding: 24px 12px;
  text-align: center;
  font-size: 12.5px;
  color: var(--co-muted);
  line-height: 1.5;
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
  gap: 10px;
  padding: 8px;
  border-radius: 9px;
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
  width: 54px;
  height: 70px;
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
  font-size: 13px;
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
  gap: 2px;
  margin-top: auto;
}

.co-anime-cast-card-actions :deep(.ant-btn-link) {
  padding-inline: 2px;
  height: auto;
  font-size: 12px;
}

.co-anime-cast-editor {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  padding-right: 4px;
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

.co-ac-hero-strip {
  display: flex;
  flex-direction: column;
  gap: 8px;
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
  grid-template-columns: repeat(auto-fill, minmax(136px, 1fr));
  gap: 10px;
}

.co-ac-hero-card {
  position: relative;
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

.co-ac-hero-img {
  display: block;
  width: 100%;
  aspect-ratio: 3 / 4;
  object-fit: cover;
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

.co-ac-hero-float-actions {
  position: absolute;
  right: 6px;
  bottom: 6px;
  display: flex;
  gap: 4px;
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

.co-ac-step2-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border-radius: 8px;
  border: 1px dashed var(--co-accent);
  background: var(--co-surface);
}

.co-ac-angle-checks {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
}

.co-ac-gallery-head {
  font-size: 12px;
  color: var(--co-secondary-text);
  font-weight: 500;
}

.co-anime-views-empty {
  padding: 18px 12px;
  text-align: center;
  font-size: 12.5px;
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

@media (max-width: 1080px) {
  .co-ac-engine-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 820px) {
  .co-anime-cast-grid {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr);
  }

  .co-anime-cast-list-pane {
    max-height: 190px;
  }

  .co-anime-form-row-2 {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
