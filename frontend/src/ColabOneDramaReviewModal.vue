<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { Button as AButton, Modal as AModal, Tag as ATag } from "ant-design-vue";
import {
  PhCaretLeft,
  PhCaretRight,
  PhCheckCircle,
  PhClock,
  PhDownloadSimple,
  PhPencilSimple,
  PhWarningCircle,
} from "@phosphor-icons/vue";
import ColabOneVideoPlayer from "./ColabOneVideoPlayer.vue";
import type { ColabOneVideoMetadata } from "./colabOneVideoPlayer";
import { colabOneOutputPreviewURL } from "./api";
import type { ColabOneDramaVersionCut } from "./colabOneDramaArtifacts";
import {
  colabOneDramaReviewStatusMap,
  setColabOneDramaReviewStatus,
  type ColabOneDramaReviewState,
} from "./colabOneDramaReviewStatus";
import { formatOutputSize, outputBlobURL } from "./comfyui";
import type { WorkflowOutput } from "./types";

export interface ColabOneDramaReviewEntry {
  id: string;
  title: string;
  shortLabel: string;
  seriesName: string;
  reviewKey: string;
  projectId?: string;
  outputs: WorkflowOutput[];
  versionCuts?: ColabOneDramaVersionCut[];
}

defineOptions({
  name: "ColabOneDramaReviewModal",
});

const props = withDefaults(
  defineProps<{
    open: boolean;
    entries: ColabOneDramaReviewEntry[];
    activeEntryId: string;
    initialOutputId?: string;
    allowDownload?: boolean;
    showDownload?: boolean;
    downloadingOutputIds?: Record<string, boolean>;
  }>(),
  {
    initialOutputId: "",
    allowDownload: true,
    showDownload: false,
    downloadingOutputIds: () => ({}),
  },
);

const emit = defineEmits<{
  close: [];
  "select-entry": [entryId: string];
  "edit-project": [projectId: string];
  "download-output": [item: WorkflowOutput];
}>();

const selectedCutByEntry = ref<Record<string, string>>({});
const mediaUrl = ref("");
const loadedOutputId = ref("");
const mediaLoading = ref(false);
const mediaError = ref("");
const videoMeta = ref<ColabOneVideoMetadata | null>(null);
const playerRef = ref<{ reload?: () => void } | null>(null);
let loadController: AbortController | null = null;
let keyboardBound = false;
let activeObjectUrl = "";

function revokeActiveObjectUrl() {
  if (!activeObjectUrl) return;
  URL.revokeObjectURL(activeObjectUrl);
  activeObjectUrl = "";
}

function handleVideoMetadata(info: ColabOneVideoMetadata) {
  videoMeta.value = info;
}

const activeIndex = computed(() => {
  const idx = props.entries.findIndex((e) => e.id === props.activeEntryId);
  return idx >= 0 ? idx : 0;
});

const activeEntry = computed<ColabOneDramaReviewEntry | null>(
  () => props.entries[activeIndex.value] ?? null,
);

const activeOutput = computed<WorkflowOutput | null>(() => {
  const entry = activeEntry.value;
  if (!entry || entry.outputs.length === 0) return null;
  const chosenId = selectedCutByEntry.value[entry.id];
  if (chosenId) {
    const found = entry.outputs.find((o) => o.id === chosenId);
    if (found) return found;
  }
  return entry.outputs[0] ?? null;
});

const activeReviewState = computed<ColabOneDramaReviewState>(() => {
  const key = activeEntry.value?.reviewKey || "";
  if (!key) return "pending";
  return colabOneDramaReviewStatusMap.value[key] ?? "pending";
});

function entryReviewState(entry: ColabOneDramaReviewEntry): ColabOneDramaReviewState {
  if (!entry.reviewKey) return "pending";
  return colabOneDramaReviewStatusMap.value[entry.reviewKey] ?? "pending";
}

function setReview(state: ColabOneDramaReviewState) {
  const key = activeEntry.value?.reviewKey;
  if (!key) return;
  setColabOneDramaReviewStatus(key, state);
}

function selectCut(outputId: string) {
  const entry = activeEntry.value;
  if (!entry) return;
  selectedCutByEntry.value = {
    ...selectedCutByEntry.value,
    [entry.id]: outputId,
  };
}

function stepEntry(delta: number) {
  const nextIdx = activeIndex.value + delta;
  if (nextIdx < 0 || nextIdx >= props.entries.length) return;
  emit("select-entry", props.entries[nextIdx].id);
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
}

function onKeydown(event: KeyboardEvent) {
  if (!props.open || event.repeat || event.defaultPrevented) return;
  if (event.isComposing || event.keyCode === 229) return;
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const fsEl =
    typeof document !== "undefined"
      ? document.fullscreenElement ||
        (document as Document & { webkitFullscreenElement?: Element | null })
          .webkitFullscreenElement
      : null;
  if (fsEl) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    emit("close");
    return;
  }
  if (isEditableTarget(event.target)) return;

  if (event.key === "[") {
    if (props.entries.length > 1) {
      event.preventDefault();
      stepEntry(-1);
    }
  } else if (event.key === "]") {
    if (props.entries.length > 1) {
      event.preventDefault();
      stepEntry(1);
    }
  } else if (event.key === "1") {
    if (activeEntry.value?.reviewKey) {
      event.preventDefault();
      setReview("pending");
    }
  } else if (event.key === "2") {
    if (activeEntry.value?.reviewKey) {
      event.preventDefault();
      setReview("approved");
    }
  } else if (event.key === "3") {
    if (activeEntry.value?.reviewKey) {
      event.preventDefault();
      setReview("needs_revision");
    }
  }
}

function bindKeyboard() {
  if (keyboardBound || typeof window === "undefined") return;
  keyboardBound = true;
  window.addEventListener("keydown", onKeydown);
}

function unbindKeyboard() {
  if (!keyboardBound || typeof window === "undefined") return;
  keyboardBound = false;
  window.removeEventListener("keydown", onKeydown);
}

const hasReviewStatus = computed(() => Boolean(activeEntry.value?.reviewKey));

async function resolveVideoUrl(
  output: WorkflowOutput | null,
  force = false,
) {
  if (
    !force &&
    props.open &&
    output &&
    output.id === loadedOutputId.value &&
    (mediaUrl.value || mediaLoading.value) &&
    !mediaError.value
  ) {
    return;
  }
  loadController?.abort();
  loadController = null;
  const prevUrl = mediaUrl.value;
  mediaError.value = "";
  videoMeta.value = null;
  if (!props.open || !output) {
    revokeActiveObjectUrl();
    loadedOutputId.value = "";
    mediaUrl.value = "";
    mediaLoading.value = false;
    return;
  }
  const ac = new AbortController();
  loadController = ac;
  loadedOutputId.value = output.id;
  mediaLoading.value = true;
  revokeActiveObjectUrl();
  mediaUrl.value = "";
  try {
    let url = await colabOneOutputPreviewURL(output.id, ac.signal);
    if (ac.signal.aborted) return;
    if (!url) {
      const blobUrl = await outputBlobURL(output.id, ac.signal);
      if (ac.signal.aborted) {
        if (blobUrl.startsWith("blob:")) URL.revokeObjectURL(blobUrl);
        return;
      }
      if (blobUrl.startsWith("blob:")) activeObjectUrl = blobUrl;
      url = blobUrl;
    }
    if (!url) {
      loadedOutputId.value = "";
      mediaError.value = "暂无可用的视频播放地址，请稍后重试。";
      return;
    }
    mediaUrl.value = url;
    if (url && url === prevUrl) {
      await nextTick();
      playerRef.value?.reload?.();
    }
  } catch (err) {
    if (ac.signal.aborted) return;
    revokeActiveObjectUrl();
    loadedOutputId.value = "";
    mediaError.value =
      err instanceof Error && err.message
        ? err.message
        : "视频地址获取失败，请稍后重试。";
  } finally {
    if (!ac.signal.aborted) {
      mediaLoading.value = false;
    }
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      bindKeyboard();
    } else {
      unbindKeyboard();
    }
  },
  { immediate: true },
);

watch(
  [
    () => props.open,
    () => props.activeEntryId,
    () => props.initialOutputId,
  ] as const,
  ([isOpen, entryId, outId]) => {
    if (isOpen && entryId && outId) {
      selectedCutByEntry.value = {
        ...selectedCutByEntry.value,
        [entryId]: outId,
      };
    }
  },
  { immediate: true },
);

watch(
  [() => props.open, () => activeOutput.value?.id] as const,
  () => {
    void resolveVideoUrl(activeOutput.value);
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  unbindKeyboard();
  loadController?.abort();
  revokeActiveObjectUrl();
});
</script>

<template>
  <AModal
    :open="open"
    :width="920"
    :centered="true"
    :footer="null"
    :keyboard="false"
    :z-index="1150"
    :destroy-on-close="true"
    wrap-class-name="co-drama-review-modal-wrap"
    @cancel="emit('close')"
  >
    <template #title>
      <div class="co-drama-review-head">
        <div class="co-drama-review-title-wrap">
          <ATag v-if="activeEntry?.seriesName" color="blue">
            《{{ activeEntry.seriesName }}》
          </ATag>
          <strong class="co-drama-review-title">
            {{ activeEntry?.title || "成片审片" }}
          </strong>
        </div>
        <div
          v-if="activeEntry?.versionCuts && activeEntry.versionCuts.length > 1"
          class="co-drama-review-cuts"
        >
          <button
            v-for="cut in activeEntry.versionCuts"
            :key="cut.itemId"
            type="button"
            class="co-drama-review-cut-pill"
            :class="{ 'is-active': activeOutput?.id === cut.itemId }"
            @click="selectCut(cut.itemId)"
          >
            {{ cut.cutLabel }}
          </button>
        </div>
      </div>
    </template>

    <div
      v-if="open"
      class="co-drama-review-body"
      data-testid="drama-review-player-modal"
    >
      <div
        class="co-drama-review-stage"
        :class="{ 'is-portrait': videoMeta?.aspect === 'portrait' }"
      >
        <ColabOneVideoPlayer
          ref="playerRef"
          :src="mediaUrl"
          :loading="mediaLoading"
          loading-text="正在加载成片视频…"
          :error="mediaError"
          empty-text="暂无可播放视频"
          :allow-download="allowDownload"
          :avoid-black-first-frame="true"
          :keyboard-active="open"
          :arrow-keys-seek="true"
          test-id-prefix="drama-review-video"
          @retry="resolveVideoUrl(activeOutput, true)"
          @metadata="handleVideoMetadata"
        />
      </div>

      <div class="co-drama-review-controls">
        <div
          v-if="hasReviewStatus"
          class="co-drama-review-status-group"
          role="group"
          aria-label="审片结论"
        >
          <span class="co-drama-review-label">审片结论</span>
          <button
            type="button"
            class="co-drama-review-state-btn"
            :class="{ 'is-active': activeReviewState === 'pending' }"
            data-review-state="pending"
            @click="setReview('pending')"
          >
            <PhClock :size="14" />待审
          </button>
          <button
            type="button"
            class="co-drama-review-state-btn is-approved"
            :class="{ 'is-active': activeReviewState === 'approved' }"
            data-review-state="approved"
            @click="setReview('approved')"
          >
            <PhCheckCircle :size="14" />已通过
          </button>
          <button
            type="button"
            class="co-drama-review-state-btn is-revision"
            :class="{ 'is-active': activeReviewState === 'needs_revision' }"
            data-review-state="needs_revision"
            @click="setReview('needs_revision')"
          >
            <PhWarningCircle :size="14" />需修改
          </button>
        </div>

        <div class="co-drama-review-nav-actions">
          <span v-if="activeOutput" class="co-drama-review-meta">
            <span>{{ formatOutputSize(activeOutput.size) }}</span>
            <span v-if="videoMeta && videoMeta.width > 0 && videoMeta.height > 0">
              · {{ videoMeta.width }}×{{ videoMeta.height }}
            </span>
          </span>
          <AButton
            v-if="allowDownload && showDownload && activeOutput"
            size="small"
            :loading="Boolean(downloadingOutputIds[activeOutput.id])"
            data-testid="drama-review-download-btn"
            @click="emit('download-output', activeOutput)"
          >
            <template #icon><PhDownloadSimple :size="14" /></template>
            下载成片
          </AButton>
          <AButton
            v-if="activeEntry?.projectId"
            size="small"
            @click="emit('edit-project', activeEntry.projectId)"
          >
            <template #icon><PhPencilSimple :size="14" /></template>
            进入工程修改
          </AButton>
          <div v-if="entries.length > 1" class="co-drama-review-step-group">
            <AButton
              size="small"
              :disabled="activeIndex <= 0"
              @click="stepEntry(-1)"
            >
              <template #icon><PhCaretLeft :size="14" /></template>
              {{ hasReviewStatus ? "上一集" : "上一条" }}
            </AButton>
            <AButton
              size="small"
              type="primary"
              :disabled="activeIndex >= entries.length - 1"
              @click="stepEntry(1)"
            >
              <span class="co-drama-review-btn-content">
                <span>{{ hasReviewStatus ? "下一集" : "下一条" }}</span>
                <PhCaretRight :size="14" class="co-drama-review-btn-trail-icon" />
              </span>
            </AButton>
          </div>
        </div>
      </div>

      <div
        v-if="entries.length > 1"
        class="co-drama-review-strip"
        role="tablist"
        :aria-label="hasReviewStatus ? '逐集切换' : '逐条切换'"
      >
        <button
          v-for="entry in entries"
          :key="entry.id"
          type="button"
          role="tab"
          class="co-drama-review-chip"
          :class="[
            { 'is-active': entry.id === activeEntry?.id },
            'is-state-' + entryReviewState(entry),
          ]"
          :aria-selected="entry.id === activeEntry?.id"
          @click="emit('select-entry', entry.id)"
        >
          <span
            v-if="entry.reviewKey"
            class="co-drama-review-dot"
            aria-hidden="true"
          />
          <span>{{ entry.shortLabel }}</span>
        </button>
      </div>

      <div class="co-drama-review-shortcuts" aria-hidden="true">
        空格 播放/暂停 · 左右键 ±5s · ,/. 单帧<template v-if="entries.length > 1">
          · [/] {{ hasReviewStatus ? "切集" : "切换" }}</template><template v-if="hasReviewStatus">
          · 1/2/3 审片</template>
      </div>
    </div>
  </AModal>
</template>

<style scoped>
.co-drama-review-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-right: 28px;
}
.co-drama-review-title-wrap {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.co-drama-review-title {
  font-size: 15.5px;
  font-weight: 600;
}
.co-drama-review-cuts {
  display: inline-flex;
  gap: 4px;
}
.co-drama-review-cut-pill {
  padding: 2px 10px;
  border-radius: 9999px;
  border: 1px solid var(--co-border-secondary, rgba(148, 163, 184, 0.3));
  background: transparent;
  color: var(--co-secondary-text, inherit);
  font-size: 12px;
  cursor: pointer;
}
.co-drama-review-cut-pill.is-active {
  background: var(--co-selected, rgba(59, 130, 246, 0.14));
  border-color: color-mix(in srgb, var(--co-accent, #2563eb) 48%, transparent);
  color: var(--co-accent-strong, var(--co-accent, #2563eb));
  font-weight: 600;
}
.co-drama-review-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: calc(100dvh - 120px);
  overflow-y: auto;
}
.co-drama-review-stage {
  position: relative;
  display: flex;
  flex-direction: column;
  flex: 0 0 auto;
  min-height: 0;
  width: 100%;
  height: min(58vh, 520px);
  border-radius: 12px;
  background: #07090e;
  overflow: hidden;
}
.co-drama-review-stage.is-portrait {
  height: min(68vh, 640px);
}
.co-drama-review-stage > * {
  flex: 1 1 auto;
  min-height: 0;
  width: 100%;
  height: 100%;
}
.co-drama-review-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.co-drama-review-status-group {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.co-drama-review-label {
  font-size: 12.5px;
  color: var(--co-secondary-text, rgba(148, 163, 184, 0.9));
  margin-right: 2px;
}
.co-drama-review-state-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 9999px;
  border: 1px solid var(--co-border-secondary, rgba(148, 163, 184, 0.28));
  background: transparent;
  color: var(--co-secondary-text, inherit);
  font-size: 12.5px;
  cursor: pointer;
  transition: all 0.14s ease;
}
.co-drama-review-state-btn.is-active {
  background: var(--co-track, rgba(148, 163, 184, 0.16));
  border-color: var(--co-border, rgba(148, 163, 184, 0.55));
  color: var(--co-text, inherit);
  font-weight: 600;
}
.co-drama-review-state-btn.is-approved.is-active {
  background: var(--co-success-bg, rgba(34, 197, 94, 0.14));
  border-color: var(--co-success-border, rgba(34, 197, 94, 0.5));
  color: var(--co-success-text, #15803d);
}
.co-drama-review-state-btn.is-revision.is-active {
  background: var(--co-warning-bg, rgba(245, 158, 11, 0.14));
  border-color: var(--co-warning-border, rgba(245, 158, 11, 0.5));
  color: var(--co-warning-text, #b45309);
}
.co-drama-review-nav-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.co-drama-review-step-group {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.co-drama-review-btn-content {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.co-drama-review-btn-trail-icon {
  flex-shrink: 0;
}
.co-drama-review-meta {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--co-secondary-text, rgba(148, 163, 184, 0.9));
  font-variant-numeric: tabular-nums;
}
.co-drama-review-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 8px;
  border-top: 1px solid var(--co-border-secondary, rgba(148, 163, 184, 0.18));
}
.co-drama-review-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  border-radius: 9999px;
  border: 1px solid var(--co-border-secondary, rgba(148, 163, 184, 0.25));
  background: transparent;
  color: var(--co-secondary-text, inherit);
  font-size: 12.5px;
  cursor: pointer;
}
.co-drama-review-chip.is-active {
  background: var(--co-selected, rgba(59, 130, 246, 0.14));
  border-color: color-mix(in srgb, var(--co-accent, #2563eb) 55%, transparent);
  color: var(--co-accent-strong, var(--co-text, inherit));
  font-weight: 600;
}
.co-drama-review-dot {
  width: 7px;
  height: 7px;
  border-radius: 9999px;
  background: rgba(148, 163, 184, 0.55);
}
.co-drama-review-chip.is-state-approved .co-drama-review-dot {
  background: var(--co-success-text, #16a34a);
}
.co-drama-review-chip.is-state-needs_revision .co-drama-review-dot {
  background: var(--co-warning-text, #d97706);
}
.co-drama-review-shortcuts {
  font-size: 11.5px;
  line-height: 1.4;
  color: var(--co-secondary-text, rgba(148, 163, 184, 0.78));
  text-align: center;
  user-select: none;
}
@media (max-width: 640px) {
  .co-drama-review-stage {
    height: min(44vh, 340px);
  }
  .co-drama-review-stage.is-portrait {
    height: min(54vh, 440px);
  }
  .co-drama-review-controls {
    gap: 8px;
  }
  .co-drama-review-nav-actions {
    width: 100%;
    justify-content: flex-end;
  }
  .co-drama-review-meta {
    margin-right: auto;
  }
  .co-drama-review-shortcuts {
    display: none;
  }
}
@media (max-width: 640px) and (max-height: 700px) {
  .co-drama-review-body {
    gap: 8px;
  }
  .co-drama-review-stage.is-portrait {
    height: min(46vh, 310px);
  }
}
@media (pointer: coarse) and (max-height: 540px) {
  .co-drama-review-stage,
  .co-drama-review-stage.is-portrait {
    height: min(64dvh, 250px);
  }
  .co-drama-review-shortcuts {
    display: none;
  }
}
</style>
