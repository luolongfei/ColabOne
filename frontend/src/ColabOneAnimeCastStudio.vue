<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Input as AInput,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Select as ASelect,
  SelectOption as ASelectOption,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhCheck,
  PhFloppyDisk,
  PhImage,
  PhMagicWand,
  PhMicrophone,
  PhMusicNotes,
  PhPlay,
  PhPlus,
  PhSparkle,
  PhStop,
  PhTrash,
  PhUploadSimple,
  PhUserFocus,
} from "@phosphor-icons/vue";
import ColabOneAudioLibraryModal, {
  type ColabOnePickedAudioAsset,
} from "./ColabOneAudioLibraryModal.vue";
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
import { t } from "./i18n";
import type {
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

const props = defineProps<{
  open: boolean;
  gpuReady: boolean;
  ttsEngines: ComfyTtsEngineSpec[];
  shareMode?: boolean;
  allowGpuUse?: boolean;
}>();

const emit = defineEmits<{
  "update:open": [boolean];
  updated: [items: ColabOneAnimeCastRecord[]];
  "apply-to-quick": [payload: ColabOneAppliedAnimeCastPayload];
  notify: [message: string, kind?: "info" | "success" | "warning" | "error"];
}>();

const activeCategory = ref<ColabOneAnimeCastCategory>("character");
const castItems = ref<ColabOneAnimeCastRecord[]>([]);
const loadingList = ref(false);
const saving = ref(false);
const generatingViews = ref(false);
const auditionLoading = ref(false);
const auditionPlaying = ref(false);
let auditionAudioEl: HTMLAudioElement | null = null;
const previewImageUrl = ref("");

// Editable draft state
const editId = ref("");
const editName = ref("");
const editCategory = ref<ColabOneAnimeCastCategory>("character");
const editStyle = ref<"jp_cel" | "cn_cinematic">("jp_cel");
const editPromptZh = ref("");
const editPromptEn = ref("");
const editTtsEngine = ref("indextts2");
const editVoicePreset = ref("anime_zh_shonen");
const editVoiceLanguage = ref<"zh" | "ja">("zh");
const editVoicePrompt = ref("");
const editVoiceRefText = ref("");
const editVoiceRefFilename = ref("");
const editVoiceRefDataUrl = ref("");
const editHasVoiceRef = ref(false);
const editClearVoiceRef = ref(false);
let auditionGen = 0;
const editImages = ref<Array<ColabOneAnimeCastImageItem & { data_url?: string }>>([]);
const viewGenEngine = ref<"qwen21" | "minimax_h3">("qwen21");
const viewUploadRole = ref("front");

const imageFileInputRef = ref<HTMLInputElement | null>(null);
const voiceFileInputRef = ref<HTMLInputElement | null>(null);
const audioLibPickerOpen = ref(false);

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
  emit(
    "notify",
    t("audioLib.pickedAppliedToast", { name: picked.item.name }),
    "success",
  );
}

const canUseGpu = computed(
  () => props.gpuReady && props.allowGpuUse !== false,
);

const filteredCastItems = computed(() =>
  castItems.value.filter(
    (item) => (item.category || "character") === activeCategory.value,
  ),
);

const availableTtsEngines = computed<ComfyTtsEngineSpec[]>(() =>
  Array.isArray(props.ttsEngines) ? props.ttsEngines : [],
);

const currentTtsEngineSpec = computed(() =>
  availableTtsEngines.value.find((e) => e.id === editTtsEngine.value) ||
  availableTtsEngines.value[0] ||
  null,
);

const sortedVoicePresets = computed(() => {
  const presets = currentTtsEngineSpec.value?.voice_presets || [];
  // Float bilingual 2D anime character presets to the top for instant discovery.
  return [...presets].sort((a, b) => {
    const aAnime = a.id.startsWith("anime_") ? 0 : 1;
    const bAnime = b.id.startsWith("anime_") ? 0 : 1;
    return aAnime - bAnime;
  });
});

const roleLabelMap: Record<string, string> = {
  front: "正面立绘",
  side: "45度侧面",
  back: "背面视图",
  expression_happy: "表情 · 开心",
  expression_angry: "表情 · 战斗/愤怒",
  expression_sad: "表情 · 悲伤/特写",
  scene_wide: "场景全景",
  prop_main: "道具主视图",
};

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
  stopAudition();
  editId.value = "";
  editName.value = "";
  editCategory.value = category;
  editStyle.value = "jp_cel";
  editPromptZh.value = "";
  editPromptEn.value = "";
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
  viewUploadRole.value =
    category === "scene"
      ? "scene_wide"
      : category === "prop"
        ? "prop_main"
        : "front";
}

async function selectCastItem(item: ColabOneAnimeCastRecord) {
  stopAudition();
  editId.value = item.id;
  editName.value = item.name || "";
  editCategory.value = (item.category || "character") as ColabOneAnimeCastCategory;
  editStyle.value = item.style === "cn_cinematic" ? "cn_cinematic" : "jp_cel";
  editPromptZh.value = item.appearance_prompt_zh || "";
  editPromptEn.value = item.appearance_prompt_en || "";
  editTtsEngine.value = item.tts_engine || "indextts2";
  editVoicePreset.value = item.voice_preset || "anime_zh_shonen";
  editVoiceLanguage.value = item.voice_language === "ja" ? "ja" : "zh";
  editVoicePrompt.value = item.voice_prompt || "";
  editVoiceRefText.value = item.voice_ref_text || "";
  editVoiceRefFilename.value = item.voice_ref_filename || "";
  editVoiceRefDataUrl.value = "";
  editHasVoiceRef.value = Boolean(item.has_voice_ref);
  editClearVoiceRef.value = false;

  const hydrated: Array<ColabOneAnimeCastImageItem & { data_url?: string }> = [];
  for (const img of item.images || []) {
    let dataUrl = img.data_url || "";
    const fname = img.filename || img.id;
    if (!dataUrl && item.id && fname) {
      try {
        const res = await colabOneGetAnimeCastImage(item.id, fname);
        dataUrl = res?.data_url || "";
      } catch {
        dataUrl = "";
      }
    }
    hydrated.push({ ...img, data_url: dataUrl });
  }
  editImages.value = hydrated;
}

watch(
  () => props.open,
  async (isOpen) => {
    if (isOpen) {
      await refreshList();
      const first = filteredCastItems.value[0];
      if (first && !editId.value) {
        await selectCastItem(first);
      } else if (!editId.value) {
        resetDraft(activeCategory.value);
      }
    } else {
      stopAudition();
    }
  },
);

watch(activeCategory, (cat) => {
  if (!editId.value) {
    editCategory.value = cat;
    viewUploadRole.value =
      cat === "scene" ? "scene_wide" : cat === "prop" ? "prop_main" : "front";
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

async function handleGenerateTurnaroundViews() {
  if (!canUseGpu.value) {
    emit("notify", t("anime.gpuRequiredHint"), "warning");
    return;
  }
  const prompt = (editPromptEn.value || editPromptZh.value || editName.value).trim();
  if (!prompt) {
    emit("notify", "请先填写角色/场景外貌设定提示词或上传一张正面参考图", "warning");
    return;
  }
  generatingViews.value = true;
  try {
    const existingRefs = editImages.value
      .map((img) => img.data_url || "")
      .filter(Boolean)
      .slice(0, 2);
    const roles =
      editCategory.value === "scene"
        ? ["scene_wide"]
        : editCategory.value === "prop"
          ? ["prop_main"]
          : ["front", "side", "back", "expression_happy"];
    const res = await colabOneGenerateAnimeCastViews({
      engine: viewGenEngine.value,
      anime_style: editStyle.value,
      aspect_ratio: editCategory.value === "scene" ? "16:9" : "9:16",
      prompt,
      roles,
      reference_images: existingRefs,
      seed: Math.floor(Math.random() * 900000) + 10000,
    });
    const views = Array.isArray(res?.views) ? res.views : [];
    for (const v of views) {
      if (v.data_url && editImages.value.length < 8) {
        editImages.value.push({
          id: `gen_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
          role: v.role || "front",
          filename: v.filename || `${v.role || "view"}.png`,
          mime: v.mime || "image/png",
          data_url: v.data_url,
        });
      }
    }
    emit("notify", `AI 已生成 ${views.length} 张 2D 动漫定妆视图，记得点击「保存资产」`, "success");
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : "AI 生成多视角定妆照失败",
      "error",
    );
  } finally {
    generatingViews.value = false;
  }
}

async function handleSaveAsset() {
  const cleanName = editName.value.trim();
  if (!cleanName) {
    emit("notify", "请先填写资产名称（如：林渊 / 雨夜天台）", "warning");
    return;
  }
  const validImages = editImages.value.filter((i) => i.data_url);
  if (!validImages.length) {
    emit("notify", "请至少上传或 AI 生成 1 张参考图", "warning");
    return;
  }
  saving.value = true;
  try {
    const payload: Record<string, unknown> = {
      id: editId.value || undefined,
      name: cleanName,
      category: editCategory.value,
      style: editStyle.value,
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
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : "保存资产失败",
      "error",
    );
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

async function handleApplyCastToQuick(item: ColabOneAnimeCastRecord) {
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
    :title="t('anime.castStudioTitle')"
    :width="'min(94vw, 1140px)'"
    :centered="true"
    :footer="null"
    :z-index="1065"
    wrap-class-name="co-anime-cast-modal-wrap"
    @update:open="(val) => emit('update:open', val)"
  >
    <div class="co-anime-cast-shell">
      <!-- Category Tabs + Toolbar -->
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
          </button>
          <button
            type="button"
            class="co-anime-cast-tab"
            :class="{ 'is-active': activeCategory === 'scene' }"
            @click="activeCategory = 'scene'"
          >
            <PhImage :size="15" />
            <span>{{ t("anime.castTabScene") }}</span>
          </button>
          <button
            type="button"
            class="co-anime-cast-tab"
            :class="{ 'is-active': activeCategory === 'prop' }"
            @click="activeCategory = 'prop'"
          >
            <PhSparkle :size="15" />
            <span>{{ t("anime.castTabProp") }}</span>
          </button>
        </div>

        <AButton
          type="primary"
          size="small"
          @click="resetDraft(activeCategory)"
        >
          <template #icon><PhPlus :size="14" /></template>
          {{ t("anime.castNewBtn") }}
        </AButton>
      </div>

      <div class="co-anime-cast-grid">
        <!-- Left Sidebar: Saved Cast List -->
        <aside class="co-anime-cast-list-pane">
          <div v-if="loadingList" class="co-anime-cast-empty">
            正在加载资产库...
          </div>
          <div
            v-else-if="filteredCastItems.length === 0"
            class="co-anime-cast-empty"
          >
            {{ t("anime.castEmpty") }}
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
                <strong class="co-anime-cast-card-name">{{ item.name }}</strong>
                <div class="co-anime-cast-card-tags">
                  <ATag :bordered="false" color="blue">
                    {{ (item.images || []).length }} 视角
                  </ATag>
                  <ATag
                    v-if="item.category === 'character' && item.voice_preset"
                    :bordered="false"
                    color="purple"
                  >
                    {{ item.voice_language === "ja" ? "JP" : "CN" }} ·
                    {{ item.voice_preset }}
                  </ATag>
                </div>
                <div class="co-anime-cast-card-actions" @click.stop>
                  <AButton
                    size="small"
                    type="link"
                    @click="handleApplyCastToQuick(item)"
                  >
                    <template #icon><PhCheck :size="12" /></template>
                    {{ t("anime.castApplyQuickBtn") }}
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
          <div class="co-anime-form-row-2">
            <label class="co-anime-field">
              <span>名称</span>
              <AInput
                v-model:value="editName"
                placeholder="例如：林渊（银发剑士）/ 樱花天台"
              />
            </label>
            <div class="co-anime-field">
              <span>2D 画风锚点</span>
              <ASelect
                v-model:value="editStyle"
                style="width: 100%"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="jp_cel">
                  日系赛璐璐（平涂锐利线条）
                </ASelectOption>
                <ASelectOption value="cn_cinematic">
                  国漫电影厚涂光影
                </ASelectOption>
              </ASelect>
            </div>
          </div>

          <div class="co-anime-form-row-2">
            <label class="co-anime-field">
              <span>外貌 / 服装设定（中文）</span>
              <AInput.TextArea
                v-model:value="editPromptZh"
                :rows="2"
                placeholder="银色长马尾、琥珀色瞳孔、黑金学院风剑士外套、腰间佩挂发光太刀"
              />
            </label>
            <label class="co-anime-field">
              <span>外貌英文提示词（可选，AI 生图更稳）</span>
              <AInput.TextArea
                v-model:value="editPromptEn"
                :rows="2"
                placeholder="silver high ponytail anime girl, amber eyes, black and gold academy coat, glowing katana"
              />
            </label>
          </div>

          <!-- Multi-view Reference Sheet Area -->
          <div class="co-anime-section-box">
            <div class="co-anime-section-head">
              <strong>
                多视角定妆图（已添加 {{ editImages.length }}/8 · 建议正面/侧面/背面/表情）
              </strong>
              <div class="co-anime-section-actions">
                <ASelect
                  v-model:value="viewUploadRole"
                  size="small"
                  style="width: 136px"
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
                  @click="imageFileInputRef?.click()"
                >
                  <template #icon><PhUploadSimple :size="13" /></template>
                  {{ t("anime.castUploadViewBtn") }}
                </AButton>
                <ASelect
                  v-model:value="viewGenEngine"
                  size="small"
                  style="width: 156px"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption value="qwen21">Qwen-Image-2.1</ASelectOption>
                  <ASelectOption value="minimax_h3">MiniMax-H3</ASelectOption>
                </ASelect>
                <AButton
                  size="small"
                  type="primary"
                  :loading="generatingViews"
                  :disabled="!canUseGpu"
                  @click="handleGenerateTurnaroundViews"
                >
                  <template #icon><PhMagicWand :size="13" /></template>
                  {{ t("anime.castGenerateViewsBtn") }}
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

            <div
              v-if="editImages.length === 0"
              class="co-anime-views-empty"
            >
              上传已有定妆照，或输入上方外貌设定后点击「AI 一键生成 4 视角定妆」。
            </div>
            <div v-else class="co-anime-views-grid">
              <div
                v-for="(img, idx) in editImages"
                :key="img.id || idx"
                class="co-anime-view-tile"
              >
                <img
                  v-if="img.data_url"
                  :src="img.data_url"
                  :alt="img.role"
                  class="co-anime-view-img"
                  @click="previewImageUrl = img.data_url || ''"
                />
                <div class="co-anime-view-foot">
                  <span>{{ roleLabelMap[img.role] || img.role }}</span>
                  <button
                    type="button"
                    class="co-anime-view-del"
                    aria-label="移除视图"
                    @click="editImages.splice(idx, 1)"
                  >
                    <PhTrash :size="12" />
                  </button>
                </div>
              </div>
            </div>
          </div>

          <!-- Character Voice Binding (Bilingual CN/JP + Cloning) -->
          <div
            v-if="editCategory === 'character'"
            class="co-anime-section-box"
          >
            <div class="co-anime-section-head">
              <strong>
                <PhMicrophone :size="14" style="vertical-align: -2px" />
                {{ t("anime.castVoiceSection") }}
              </strong>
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

            <div class="co-anime-form-row-3">
              <div class="co-anime-field">
                <span>配音引擎</span>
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
                <span>二次元 / 声优音色预设</span>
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
            </div>

            <div class="co-anime-form-row-2">
              <div class="co-anime-field">
                <span>专属声音克隆参考音频（可选 3-10 秒干声）</span>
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

              <label class="co-anime-field">
                <span>声线风格补充（可选）</span>
                <AInput
                  v-model:value="editVoicePrompt"
                  placeholder="例如：清冷少年音、语速克制、带轻微呼吸感"
                />
              </label>
            </div>

            <label v-if="editHasVoiceRef" class="co-anime-field">
              <span>参考音对应台词文本（零样本声音克隆引擎必填）</span>
              <AInput
                v-model:value="editVoiceRefText"
                placeholder="请逐字填写上传的 3-10 秒参考音频中所说的完整台词"
              />
            </label>
          </div>

          <AAlert
            v-if="!canUseGpu"
            class="co-anime-gpu-alert"
            type="info"
            show-icon
            :message="t('anime.gpuRequiredHint')"
          />
        </section>
      </div>

      <div class="co-anime-editor-footer">
        <AButton @click="emit('update:open', false)">关闭</AButton>
        <AButton
          type="primary"
          :loading="saving"
          @click="handleSaveAsset"
        >
          <template #icon><PhFloppyDisk :size="15" /></template>
          {{ t("anime.castSaveBtn") }}
        </AButton>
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

    <!-- Fullscreen View Lightbox -->
    <AModal
      :open="Boolean(previewImageUrl)"
      title="预览定妆照"
      :footer="null"
      :width="760"
      :centered="true"
      :z-index="1090"
      @cancel="previewImageUrl = ''"
    >
      <img
        v-if="previewImageUrl"
        :src="previewImageUrl"
        alt="预览定妆照"
        style="width: 100%; max-height: 78vh; object-fit: contain; border-radius: 8px"
      />
    </AModal>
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
  padding: 0 13px;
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

.co-anime-cast-grid {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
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
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
}

.co-anime-cast-empty {
  color: var(--co-muted);
  font-size: 12.5px;
  text-align: center;
  padding: 36px 12px;
  line-height: 1.6;
}

.co-anime-cast-cards {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-anime-cast-card {
  display: flex;
  gap: 10px;
  padding: 8px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  cursor: pointer;
  transition: border-color 0.15s ease;
}

.co-anime-cast-card:hover {
  border-color: var(--co-input-border);
}

.co-anime-cast-card.is-selected {
  border-color: var(--co-accent);
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--co-accent) 35%, transparent);
}

.co-anime-cast-thumb {
  width: 54px;
  height: 70px;
  border-radius: 6px;
  object-fit: cover;
  flex-shrink: 0;
  background: var(--co-border);
}

.co-anime-cast-thumb.is-placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--co-muted);
}

.co-anime-cast-card-meta {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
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

.co-anime-cast-card-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: auto;
}

.co-anime-cast-editor {
  display: flex;
  flex-direction: column;
  gap: 10px;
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

.co-anime-form-row-3 {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1.25fr) minmax(0, 0.85fr);
  gap: 10px;
  min-width: 0;
}

.co-anime-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
  font-size: 12.5px;
  color: var(--co-secondary-text);
}

.co-anime-field :deep(.ant-select),
.co-anime-field :deep(.ant-input),
.co-anime-field :deep(.ant-input-affix-wrapper) {
  width: 100%;
  min-width: 0;
  max-width: 100%;
}

.co-anime-section-box {
  border: 1px solid var(--co-border);
  border-radius: 10px;
  padding: 10px 12px;
  background: var(--co-surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  flex-shrink: 0;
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
  min-width: 0;
}

.co-anime-views-empty {
  font-size: 12.5px;
  color: var(--co-muted);
  text-align: center;
  padding: 14px 16px;
  border: 1px dashed var(--co-border);
  border-radius: 8px;
}

.co-anime-views-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: 10px;
}

.co-anime-view-tile {
  border: 1px solid var(--co-border);
  border-radius: 8px;
  overflow: hidden;
  background: var(--co-subtle);
}

.co-anime-view-img {
  width: 100%;
  height: 140px;
  object-fit: cover;
  display: block;
  cursor: zoom-in;
}

.co-anime-view-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 8px;
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-anime-view-del {
  border: none;
  background: transparent;
  color: var(--co-muted);
  cursor: pointer;
  padding: 2px;
}

.co-anime-view-del:hover {
  color: var(--co-danger);
}

.co-anime-voice-upload-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 8px;
  min-width: 0;
}

.co-anime-voice-fname {
  flex: 1 1 140px;
  min-width: 0;
  max-width: 100%;
  font-size: 12px;
  color: var(--co-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-anime-gpu-alert {
  flex-shrink: 0;
}

.co-anime-editor-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--co-border);
  flex-shrink: 0;
}

@media (hover: none) and (pointer: coarse), (pointer: coarse) and (max-width: 1024px) {
  .co-anime-cast-tab {
    height: 32px;
  }
}

@media (max-width: 820px) {
  .co-anime-cast-grid {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto auto;
    overflow-y: auto;
    overflow-x: hidden;
    overscroll-behavior: contain;
    padding-right: 2px;
  }

  .co-anime-cast-list-pane {
    max-height: 200px;
  }

  .co-anime-cast-editor {
    overflow-y: visible;
    padding-right: 0;
  }

  .co-anime-form-row-2,
  .co-anime-form-row-3 {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
