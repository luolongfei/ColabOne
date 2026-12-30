<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Checkbox as ACheckbox,
  Empty as AEmpty,
  Input as AInput,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Select as ASelect,
  SelectOption as ASelectOption,
  Tag as ATag,
  Textarea as ATextarea,
} from "ant-design-vue";
import {
  PhCheck,
  PhCloudArrowUp,
  PhFloppyDisk,
  PhFolderSimple,
  PhMagnifyingGlass,
  PhMusicNotes,
  PhPencilSimple,
  PhPlay,
  PhSparkle,
  PhStop,
  PhTrash,
  PhUploadSimple,
  PhWaveform,
} from "@phosphor-icons/vue";
import {
  colabOneDeleteAudioLibrary,
  colabOneGetAudioLibraryAsset,
  colabOneListAudioLibrary,
  colabOneSaveAudioLibrary,
  colabOneSyncAudioLibraryDrive,
  colabOneUpdateAudioLibrary,
} from "./api";
import {
  COLABONE_AUDIO_LIBRARY_CATEGORIES,
  dataUrlToColabOneAudioFile,
  formatColabOneMediaTime,
} from "./colabOneAudioExtract";
import { t } from "./i18n";
import type {
  ColabOneAudioAssetCategory,
  ColabOneAudioAssetRecord,
  ColabOneAudioLibraryAssetPayload,
} from "./types";

export interface ColabOnePickedAudioAsset {
  item: ColabOneAudioAssetRecord;
  data_url: string;
  filename: string;
  mime: string;
}

const props = defineProps<{
  open: boolean;
  mode?: "manage" | "picker";
  initialCategory?: ColabOneAudioAssetCategory | "all";
  shareMode?: boolean;
  zIndex?: number;
}>();

const emit = defineEmits<{
  "update:open": [boolean];
  select: [payload: ColabOnePickedAudioAsset];
  updated: [items: ColabOneAudioAssetRecord[]];
  notify: [message: string, kind?: "info" | "success" | "warning" | "error"];
}>();

const items = ref<ColabOneAudioAssetRecord[]>([]);
const counts = ref<Record<string, number>>({});
const maxCount = ref(300);
const canDriveSync = ref(false);
const loading = ref(false);
const syncingDrive = ref(false);
const savingUpload = ref(false);
const pickingId = ref("");
const deletingId = ref("");

const activeCategory = ref<string>("all");
const genderFilter = ref<string>("all");
const searchQuery = ref<string>("");

// Inline playback state (uses Blob ObjectURL so even 64 MiB lossless WAVs play smoothly)
const playingId = ref<string>("");
const loadingAudioId = ref<string>("");
let activeAudioEl: HTMLAudioElement | null = null;
const cachedAssets = new Map<string, ColabOneAudioLibraryAssetPayload>();
const cachedBlobUrls = new Map<string, string>();
let fetchSeq = 0;
let previewSeq = 0;
let disposed = false;
let skipNextFilterFetch = false;

// Edit state
const editingId = ref<string>("");
const editName = ref("");
const editCategory = ref<ColabOneAudioAssetCategory>("voice_clone");
const editGender = ref("unknown");
const editLanguage = ref("zh");
const editEmotion = ref("");
const editRefText = ref("");
const editTags = ref("");
const editNotes = ref("");
const savingEdit = ref(false);
const deleteDriveToo = ref(false);

// Upload input ref
const uploadInputRef = ref<HTMLInputElement | null>(null);
const uploadCategory = ref<ColabOneAudioAssetCategory>("voice_clone");

const isPicker = computed(() => props.mode === "picker");

const isMutating = computed(() =>
  Boolean(
    savingUpload.value ||
      savingEdit.value ||
      deletingId.value ||
      syncingDrive.value ||
      pickingId.value,
  ),
);

const modalTitle = computed(() =>
  isPicker.value ? t("audioLib.pickerTitle") : t("audioLib.title"),
);

function stopPlayback() {
  previewSeq += 1;
  loadingAudioId.value = "";
  if (activeAudioEl) {
    try {
      activeAudioEl.pause();
      activeAudioEl.currentTime = 0;
    } catch {
      // ignore
    }
    activeAudioEl = null;
  }
  playingId.value = "";
}

function evictCachedAsset(id: string) {
  cachedAssets.delete(id);
  const url = cachedBlobUrls.get(id);
  if (url) {
    URL.revokeObjectURL(url);
    cachedBlobUrls.delete(id);
  }
}

function clearAllCachedAssets() {
  cachedAssets.clear();
  for (const url of cachedBlobUrls.values()) {
    URL.revokeObjectURL(url);
  }
  cachedBlobUrls.clear();
}

async function fetchList() {
  const seq = ++fetchSeq;
  loading.value = true;
  try {
    const res = await colabOneListAudioLibrary({
      category: activeCategory.value,
      gender: genderFilter.value,
      query: searchQuery.value.trim(),
    });
    if (seq !== fetchSeq) return;
    items.value = Array.isArray(res?.items) ? res.items : [];
    counts.value = res?.counts || {};
    maxCount.value = Number(res?.max_count || 300);
    canDriveSync.value = Boolean(res?.can_drive_sync) && !props.shareMode;
    emit("updated", items.value);
  } catch (err) {
    if (seq !== fetchSeq) return;
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioLib.loadFailed"),
      "error",
    );
  } finally {
    if (seq === fetchSeq) {
      loading.value = false;
    }
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      const targetCategory = props.initialCategory || "all";
      if (activeCategory.value !== targetCategory) {
        skipNextFilterFetch = true;
        activeCategory.value = targetCategory;
      }
      if (props.initialCategory && props.initialCategory !== "all") {
        uploadCategory.value = props.initialCategory;
      }
      editingId.value = "";
      void fetchList();
    } else {
      if (searchTimer) {
        clearTimeout(searchTimer);
        searchTimer = null;
      }
      stopPlayback();
    }
  },
);

watch([activeCategory, genderFilter], () => {
  if (skipNextFilterFetch) {
    skipNextFilterFetch = false;
    return;
  }
  if (props.open) {
    void fetchList();
  }
});

let searchTimer: ReturnType<typeof setTimeout> | null = null;
watch(searchQuery, () => {
  if (!props.open) return;
  if (searchTimer) clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    searchTimer = null;
    if (!props.open) return;
    void fetchList();
  }, 220);
});

onBeforeUnmount(() => {
  disposed = true;
  stopPlayback();
  if (searchTimer) {
    clearTimeout(searchTimer);
    searchTimer = null;
  }
  clearAllCachedAssets();
});

async function loadAssetPayload(
  id: string,
): Promise<ColabOneAudioLibraryAssetPayload> {
  const cached = cachedAssets.get(id);
  if (cached) return cached;
  const payload = await colabOneGetAudioLibraryAsset(id);
  if (disposed) return payload;
  if (cachedAssets.size >= 16) {
    const firstKey = cachedAssets.keys().next().value;
    if (firstKey) evictCachedAsset(firstKey);
  }
  cachedAssets.set(id, payload);
  return payload;
}

function getOrCreateBlobUrl(
  id: string,
  payload: ColabOneAudioLibraryAssetPayload,
): string {
  const existing = cachedBlobUrls.get(id);
  if (existing) return existing;
  const file = dataUrlToColabOneAudioFile(
    payload.data_url,
    payload.filename || "audio.wav",
    payload.mime || "audio/wav",
  );
  const url = URL.createObjectURL(file);
  cachedBlobUrls.set(id, url);
  return url;
}

async function togglePreview(item: ColabOneAudioAssetRecord) {
  if (playingId.value === item.id) {
    stopPlayback();
    return;
  }
  stopPlayback();
  const seq = ++previewSeq;
  loadingAudioId.value = item.id;
  try {
    const payload = await loadAssetPayload(item.id);
    if (disposed || !props.open || seq !== previewSeq) return;
    const playbackUrl = getOrCreateBlobUrl(item.id, payload);
    if (disposed || !props.open || seq !== previewSeq) return;
    const el = new Audio(playbackUrl);
    el.onended = () => {
      if (seq === previewSeq && playingId.value === item.id) {
        playingId.value = "";
      }
    };
    el.onerror = () => {
      if (seq === previewSeq && playingId.value === item.id) {
        playingId.value = "";
      }
    };
    activeAudioEl = el;
    playingId.value = item.id;
    await el.play();
    if (disposed || !props.open || seq !== previewSeq) {
      try {
        el.pause();
        el.currentTime = 0;
      } catch {
        // ignore
      }
      if (activeAudioEl === el) activeAudioEl = null;
      if (playingId.value === item.id) playingId.value = "";
    }
  } catch (err) {
    if (disposed || !props.open || seq !== previewSeq) return;
    if (playingId.value === item.id) playingId.value = "";
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioLib.playFailed"),
      "error",
    );
  } finally {
    if (seq === previewSeq) {
      loadingAudioId.value = "";
    }
  }
}

async function pickAsset(item: ColabOneAudioAssetRecord) {
  if (pickingId.value) return;
  pickingId.value = item.id;
  try {
    const payload = await loadAssetPayload(item.id);
    if (disposed) return;
    emit("select", {
      item: payload.item || item,
      data_url: payload.data_url,
      filename: payload.filename || item.filename,
      mime: payload.mime || item.mime,
    });
    emit("update:open", false);
  } catch (err) {
    if (disposed) return;
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioLib.loadFailed"),
      "error",
    );
  } finally {
    pickingId.value = "";
  }
}

function beginEdit(item: ColabOneAudioAssetRecord) {
  editingId.value = item.id;
  editName.value = item.name;
  editCategory.value = item.category;
  editGender.value = item.gender || "unknown";
  editLanguage.value = item.language || "zh";
  editEmotion.value = item.emotion || "";
  editRefText.value = item.ref_text || "";
  editTags.value = (item.tags || []).join(", ");
  editNotes.value = item.notes || "";
}

async function saveEdit() {
  if (savingEdit.value || !editingId.value || !editName.value.trim()) return;
  savingEdit.value = true;
  try {
    await colabOneUpdateAudioLibrary({
      id: editingId.value,
      name: editName.value.trim(),
      category: editCategory.value,
      gender: editGender.value,
      language: editLanguage.value,
      emotion: editEmotion.value.trim(),
      ref_text: editRefText.value.trim(),
      tags: editTags.value,
      notes: editNotes.value.trim(),
    });
    evictCachedAsset(editingId.value);
    editingId.value = "";
    emit("notify", t("audioLib.savedToast"), "success");
    await fetchList();
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioLib.saveFailed"),
      "error",
    );
  } finally {
    savingEdit.value = false;
  }
}

async function removeItem(item: ColabOneAudioAssetRecord) {
  if (deletingId.value) return;
  deletingId.value = item.id;
  try {
    if (playingId.value === item.id) stopPlayback();
    const shouldDeleteDrive = !props.shareMode && deleteDriveToo.value;
    deleteDriveToo.value = false;
    await colabOneDeleteAudioLibrary(item.id, shouldDeleteDrive);
    evictCachedAsset(item.id);
    if (editingId.value === item.id) editingId.value = "";
    emit("notify", t("audioLib.deletedToast", { name: item.name }), "info");
    await fetchList();
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioLib.deleteFailed"),
      "error",
    );
  } finally {
    deletingId.value = "";
  }
}

function triggerUploadFile() {
  if (savingUpload.value) return;
  uploadInputRef.value?.click();
}

function probeLocalAudioDuration(file: File): Promise<number> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const el = new Audio();
    let settled = false;
    const done = (dur: number) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      el.onloadedmetadata = null;
      el.onerror = null;
      try {
        el.removeAttribute("src");
        el.load();
      } catch {
        // ignore
      }
      URL.revokeObjectURL(url);
      resolve(Number.isFinite(dur) && dur > 0 ? Math.round(dur * 100) / 100 : 0);
    };
    const timer = setTimeout(() => done(0), 5000);
    el.onloadedmetadata = () => done(el.duration);
    el.onerror = () => done(0);
    el.src = url;
  });
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error(t("audioLib.uploadReadFailed")));
    reader.readAsDataURL(file);
  });
}

async function onUploadFileChange(evt: Event) {
  const input = evt.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || savingUpload.value) return;
  if (file.size <= 0) {
    emit("notify", t("audioLib.uploadReadFailed"), "warning");
    return;
  }
  if (file.size > 64 * 1024 * 1024) {
    emit("notify", t("audioLib.fileTooLarge"), "warning");
    return;
  }
  savingUpload.value = true;
  try {
    const [dataUrl, durationSec] = await Promise.all([
      readFileAsDataUrl(file),
      probeLocalAudioDuration(file),
    ]);
    const stemName = file.name.replace(/\.[^.]+$/, "").trim() || file.name;
    await colabOneSaveAudioLibrary({
      name: stemName,
      category: uploadCategory.value,
      filename: file.name,
      data: dataUrl,
      duration_sec: durationSec,
      source_label: t("audioLib.localUploadSource"),
    });
    emit("notify", t("audioLib.uploadedToast", { name: stemName }), "success");
    await fetchList();
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioLib.saveFailed"),
      "error",
    );
  } finally {
    savingUpload.value = false;
  }
}

async function syncDrive() {
  if (props.shareMode || syncingDrive.value) return;
  syncingDrive.value = true;
  try {
    const res = await colabOneSyncAudioLibraryDrive();
    items.value = Array.isArray(res?.items) ? res.items : items.value;
    counts.value = res?.counts || counts.value;
    emit(
      "notify",
      t("audioLib.driveSyncDone", {
        uploaded: res?.uploaded ?? 0,
        downloaded: res?.downloaded ?? 0,
      }),
      "success",
    );
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioLib.driveSyncFailed"),
      "error",
    );
  } finally {
    syncingDrive.value = false;
  }
}

function categoryLabel(cat: string): string {
  const entry = COLABONE_AUDIO_LIBRARY_CATEGORIES.find((c) => c.key === cat);
  return entry ? t(entry.labelKey) : cat;
}

function categoryColor(cat: string): string {
  switch (cat) {
    case "voice_clone":
      return "purple";
    case "bgm":
      return "blue";
    case "sfx":
      return "cyan";
    case "instrument":
      return "gold";
    case "dialogue":
      return "green";
    default:
      return "default";
  }
}

function genderLabel(g?: string): string {
  if (g === "male") return t("audioLib.genderMale");
  if (g === "female") return t("audioLib.genderFemale");
  if (g === "mixed") return t("audioLib.genderMixed");
  return "";
}
</script>

<template>
  <AModal
    :open="open"
    :title="modalTitle"
    :width="'min(94vw, 920px)'"
    :centered="true"
    :footer="null"
    :closable="!isMutating"
    :mask-closable="!isMutating"
    :keyboard="!isMutating"
    :z-index="zIndex ?? 1075"
    destroy-on-close
    class="co-audio-lib-modal"
    wrap-class-name="co-audio-lib-modal-wrap"
    @update:open="(v: boolean) => { if (!v && isMutating) return; emit('update:open', v); }"
  >
    <div class="co-audio-lib-shell">
      <div class="co-audio-lib-toolbar">
        <div class="co-audio-lib-tabs">
          <button
            type="button"
            class="co-audio-lib-tab"
            :class="{ 'is-active': activeCategory === 'all' }"
            @click="activeCategory = 'all'"
          >
            {{ t("audioLib.catAll") }}
            <span class="co-audio-lib-tab-count">{{ counts.all ?? 0 }}</span>
          </button>
          <button
            v-for="cat in COLABONE_AUDIO_LIBRARY_CATEGORIES"
            :key="cat.key"
            type="button"
            class="co-audio-lib-tab"
            :class="{ 'is-active': activeCategory === cat.key }"
            @click="activeCategory = cat.key"
          >
            {{ t(cat.labelKey) }}
            <span class="co-audio-lib-tab-count">{{
              counts[cat.key] ?? 0
            }}</span>
          </button>
        </div>

        <div class="co-audio-lib-actions">
          <AInput
            v-model:value="searchQuery"
            :placeholder="t('audioLib.searchPlaceholder')"
            allow-clear
            size="small"
            class="co-audio-lib-search"
          >
            <template #prefix>
              <PhMagnifyingGlass :size="14" />
            </template>
          </AInput>

          <ASelect
            v-model:value="genderFilter"
            size="small"
            class="co-audio-lib-gender-sel"
            :dropdown-match-select-width="false"
          >
            <ASelectOption value="all">{{
              t("audioLib.genderAll")
            }}</ASelectOption>
            <ASelectOption value="male">{{
              t("audioLib.genderMale")
            }}</ASelectOption>
            <ASelectOption value="female">{{
              t("audioLib.genderFemale")
            }}</ASelectOption>
          </ASelect>

          <input
            ref="uploadInputRef"
            type="file"
            accept=".wav,.flac,.mp3,.ogg,.m4a,audio/*"
            class="co-visually-hidden"
            @change="onUploadFileChange"
          />
          <ASelect
            v-model:value="uploadCategory"
            size="small"
            class="co-audio-lib-upload-cat"
            :dropdown-match-select-width="false"
          >
            <ASelectOption
              v-for="cat in COLABONE_AUDIO_LIBRARY_CATEGORIES"
              :key="cat.key"
              :value="cat.key"
            >
              {{ t(cat.labelKey) }}
            </ASelectOption>
          </ASelect>
          <AButton
            size="small"
            :loading="savingUpload"
            @click="triggerUploadFile"
          >
            <template #icon><PhUploadSimple :size="14" /></template>
            {{ t("audioLib.uploadLocal") }}
          </AButton>

          <AButton
            v-if="!shareMode"
            size="small"
            type="default"
            :loading="syncingDrive"
            :disabled="!canDriveSync"
            :title="
              canDriveSync
                ? t('audioLib.driveSyncHint')
                : t('audioLib.driveSyncNeedAuth')
            "
            @click="syncDrive"
          >
            <template #icon><PhCloudArrowUp :size="14" /></template>
            {{ t("audioLib.driveSyncBtn") }}
          </AButton>
        </div>
      </div>

      <AAlert
        v-if="isPicker"
        type="info"
        show-icon
        :message="t('audioLib.pickerTip')"
        class="co-audio-lib-tip"
      />

      <div class="co-audio-lib-body">
        <div v-if="loading && !items.length" class="co-audio-lib-empty">
          {{ t("common.loading") }}
        </div>
        <AEmpty
          v-else-if="!items.length"
          :description="t('audioLib.emptyHint')"
          class="co-audio-lib-empty"
        />
        <div v-else class="co-audio-lib-grid">
          <div
            v-for="item in items"
            :key="item.id"
            class="co-audio-lib-card"
            :class="{
              'is-playing': playingId === item.id,
              'is-editing': editingId === item.id,
            }"
          >
            <div class="co-audio-lib-card-head">
              <AButton
                shape="circle"
                size="small"
                :type="playingId === item.id ? 'primary' : 'default'"
                :loading="loadingAudioId === item.id"
                @click="togglePreview(item)"
              >
                <template #icon>
                  <PhStop v-if="playingId === item.id" :size="13" />
                  <PhPlay v-else :size="13" />
                </template>
              </AButton>

              <div class="co-audio-lib-card-title-wrap">
                <strong class="co-audio-lib-card-name" :title="item.name">{{
                  item.name
                }}</strong>
                <div class="co-audio-lib-badges">
                  <ATag :color="categoryColor(item.category)">
                    {{ categoryLabel(item.category) }}
                  </ATag>
                  <ATag v-if="item.is_golden_clip" color="magenta">
                    <PhSparkle :size="11" /> {{ t("audioLib.goldenTag") }}
                  </ATag>
                  <ATag v-if="genderLabel(item.gender)">
                    {{ genderLabel(item.gender) }}
                  </ATag>
                  <ATag v-if="item.language">
                    {{ String(item.language).toUpperCase() }}
                  </ATag>
                  <ATag v-if="item.emotion && item.emotion !== 'neutral'">
                    {{ item.emotion }}
                  </ATag>
                  <ATag v-if="item.duration_sec">
                    {{ formatColabOneMediaTime(item.duration_sec) }}
                  </ATag>
                  <ATag v-if="item.snr_db">
                    SNR {{ item.snr_db.toFixed(1) }} dB
                  </ATag>
                  <ATag v-if="item.drive_synced" color="success">
                    Drive
                  </ATag>
                </div>
              </div>

              <div class="co-audio-lib-card-ops">
                <AButton
                  v-if="isPicker"
                  type="primary"
                  size="small"
                  :loading="pickingId === item.id"
                  :disabled="Boolean(pickingId) && pickingId !== item.id"
                  @click="pickAsset(item)"
                >
                  <template #icon><PhCheck :size="14" /></template>
                  {{ t("audioLib.pickUseBtn") }}
                </AButton>
                <AButton
                  size="small"
                  type="text"
                  :title="t('audioLib.editBtn')"
                  :aria-label="t('audioLib.editBtn')"
                  @click="beginEdit(item)"
                >
                  <template #icon><PhPencilSimple :size="14" /></template>
                </AButton>
                <APopconfirm
                  :title="t('audioLib.deleteConfirm')"
                  @open-change="
                    (vis: boolean) => {
                      if (vis) deleteDriveToo = false;
                    }
                  "
                  @confirm="removeItem(item)"
                >
                  <template v-if="!shareMode && item.drive_synced" #description>
                    <ACheckbox v-model:checked="deleteDriveToo">
                      {{ t("audioLib.deleteDriveCopy") }}
                    </ACheckbox>
                  </template>
                  <AButton
                    size="small"
                    type="text"
                    danger
                    :loading="deletingId === item.id"
                    :disabled="Boolean(deletingId)"
                    :aria-label="t('common.delete')"
                    :title="t('common.delete')"
                  >
                    <template #icon><PhTrash :size="14" /></template>
                  </AButton>
                </APopconfirm>
              </div>
            </div>

            <div v-if="item.ref_text" class="co-audio-lib-reftext">
              <span class="co-audio-lib-reftext-label">{{
                t("audioLib.refTextLabel")
              }}</span>
              <span>{{ item.ref_text }}</span>
            </div>

            <div v-if="editingId === item.id" class="co-audio-lib-editor">
              <div class="co-audio-lib-editor-row">
                <AInput
                  v-model:value="editName"
                  size="small"
                  :placeholder="t('audioLib.namePlaceholder')"
                />
                <ASelect
                  v-model:value="editCategory"
                  size="small"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption
                    v-for="cat in COLABONE_AUDIO_LIBRARY_CATEGORIES"
                    :key="cat.key"
                    :value="cat.key"
                  >
                    {{ t(cat.labelKey) }}
                  </ASelectOption>
                </ASelect>
                <ASelect
                  v-model:value="editGender"
                  size="small"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption value="unknown">{{
                    t("audioLib.genderUnknown")
                  }}</ASelectOption>
                  <ASelectOption value="male">{{
                    t("audioLib.genderMale")
                  }}</ASelectOption>
                  <ASelectOption value="female">{{
                    t("audioLib.genderFemale")
                  }}</ASelectOption>
                  <ASelectOption value="mixed">{{
                    t("audioLib.genderMixed")
                  }}</ASelectOption>
                </ASelect>
                <ASelect
                  v-model:value="editLanguage"
                  size="small"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption value="zh">ZH</ASelectOption>
                  <ASelectOption value="ja">JA</ASelectOption>
                  <ASelectOption value="en">EN</ASelectOption>
                  <ASelectOption value="ko">KO</ASelectOption>
                  <ASelectOption value="other">Other</ASelectOption>
                </ASelect>
              </div>
              <ATextarea
                v-model:value="editRefText"
                :rows="2"
                :placeholder="t('audioLib.refTextPlaceholder')"
              />
              <div class="co-audio-lib-editor-row">
                <AInput
                  v-model:value="editTags"
                  size="small"
                  :placeholder="t('audioLib.tagsPlaceholder')"
                />
                <AInput
                  v-model:value="editEmotion"
                  size="small"
                  :placeholder="t('audioLib.emotionPlaceholder')"
                />
                <AButton size="small" @click="editingId = ''">{{
                  t("common.cancel")
                }}</AButton>
                <AButton
                  size="small"
                  type="primary"
                  :loading="savingEdit"
                  :disabled="!editName.trim() || savingEdit"
                  @click="saveEdit"
                >
                  <template #icon><PhFloppyDisk :size="14" /></template>
                  {{ t("common.save") }}
                </AButton>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="co-audio-lib-footer">
        <span class="co-audio-lib-quota">
          <PhFolderSimple :size="14" />
          {{
            t("audioLib.quotaSummary", {
              used: counts.all ?? 0,
              max: maxCount,
            })
          }}
        </span>
        <span class="co-audio-lib-quota-hint">
          <PhMusicNotes :size="14" />
          <PhWaveform :size="14" />
          {{ t("audioLib.crossWorkflowHint") }}
        </span>
      </div>
    </div>
  </AModal>
</template>

<style scoped>
:global(.co-audio-lib-modal-wrap .ant-modal) {
  max-width: calc(100vw - 32px);
  padding-bottom: 0;
}

:global(.co-audio-lib-modal-wrap .ant-modal-content) {
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - 32px);
  max-height: calc(100dvh - 32px);
  overflow: hidden;
}

:global(.co-audio-lib-modal-wrap .ant-modal-header) {
  flex-shrink: 0;
}

:global(.co-audio-lib-modal-wrap .ant-modal-body) {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.co-audio-lib-shell {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-audio-lib-toolbar {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex-shrink: 0;
}

.co-audio-lib-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-audio-lib-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  color: var(--co-secondary-text);
  font-size: 12px;
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    color 0.16s ease;
}

.co-audio-lib-tab:hover {
  border-color: var(--co-input-border);
  background: var(--co-soft-hover);
  color: var(--co-text);
}

.co-audio-lib-tab.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-weight: 600;
}

.co-audio-lib-tab-count {
  font-size: 11px;
  opacity: 0.78;
}

.co-audio-lib-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.co-audio-lib-search {
  flex: 1 1 200px;
  min-width: 160px;
}

.co-audio-lib-gender-sel {
  width: 96px;
}

.co-audio-lib-upload-cat {
  width: 124px;
}

.co-audio-lib-tip {
  flex-shrink: 0;
}

.co-audio-lib-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  padding-right: 4px;
}

.co-audio-lib-empty {
  padding: 36px 0;
  text-align: center;
  color: var(--co-muted);
}

.co-audio-lib-grid {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-audio-lib-card {
  padding: 12px;
  border-radius: 12px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.16s ease;
}

.co-audio-lib-card.is-playing {
  border-color: var(--co-accent);
}

.co-audio-lib-card-head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.co-audio-lib-card-title-wrap {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.co-audio-lib-card-name {
  font-size: 14px;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-audio-lib-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.co-audio-lib-card-ops {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.co-audio-lib-reftext {
  font-size: 12px;
  padding: 6px 10px;
  border-radius: 8px;
  background: var(--co-track);
  color: var(--co-secondary-text);
  line-height: 1.5;
}

.co-audio-lib-reftext-label {
  font-weight: 600;
  margin-right: 6px;
  color: var(--co-text);
}

.co-audio-lib-editor {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--co-border);
}

.co-audio-lib-editor-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.co-audio-lib-editor-row > :first-child {
  flex: 1 1 160px;
}

.co-audio-lib-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
  color: var(--co-muted);
  padding-top: 8px;
  border-top: 1px solid var(--co-border);
  flex-shrink: 0;
}

.co-audio-lib-quota,
.co-audio-lib-quota-hint {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
</style>
