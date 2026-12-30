<script lang="ts">
export interface ColabOneImageLightboxItem {
  key: string;
  src: string;
  filename: string;
  primaryBadge?: string;
  secondaryBadge?: string;
  thumbLabel?: string;
}
</script>

<script setup lang="ts">
import { isColabOneReducedMotion } from "./colabOneMotion";
import {
  computed,
  nextTick,
  onBeforeUnmount,
  ref,
  watch,
} from "vue";
import {
  Button as AButton,
  Modal as AModal,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowsClockwise,
  PhArrowsIn,
  PhCaretLeft,
  PhCaretRight,
  PhMagnifyingGlassMinus,
  PhMagnifyingGlassPlus,
  PhWarningCircle,
  PhX,
} from "@phosphor-icons/vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import {
  COLABONE_IMAGE_MAX_ZOOM,
  COLABONE_IMAGE_MIN_ZOOM,
  COLABONE_IMAGE_ZOOM_STEP,
  createColabOneStageGestureController,
} from "./colabOneImageGestures";
import { registerColabOneOverlayBack } from "./colabOneMobileHistory";
import { t } from "./i18n";

defineOptions({
  name: "ColabOneImageLightboxModal",
});

const props = withDefaults(
  defineProps<{
    open: boolean;
    title: string;
    items: ColabOneImageLightboxItem[];
    activeKey?: string | null;
    zIndex?: number;
    modalTestId?: string;
    testIdPrefix?: string;
    filenameClass?: string;
    thumbBtnClass?: string;
  }>(),
  {
    activeKey: null,
    zIndex: 1070,
    modalTestId: "image-lightbox-modal",
    testIdPrefix: "image-lightbox",
    filenameClass: "",
    thumbBtnClass: "",
  },
);

const emit = defineEmits<{
  close: [];
  "update:activeKey": [key: string];
}>();

const modalRootRef = ref<HTMLElement | null>(null);
const stageRef = ref<HTMLElement | null>(null);
const stageImageRef = ref<HTMLImageElement | null>(null);
const thumbsRef = ref<HTMLElement | null>(null);
const immersiveChromeHidden = ref(false);
const imageError = ref(false);
const imageRetryNonce = ref(0);

let keyboardBound = false;
let releaseOverlayBack: (() => void) | null = null;
let lastHandledActiveKey: string | null = null;

const safeItems = computed<ColabOneImageLightboxItem[]>(() =>
  Array.isArray(props.items)
    ? props.items.filter((item) => Boolean(item && item.src))
    : [],
);

const activeIndex = computed<number>(() => {
  const list = safeItems.value;
  if (list.length === 0) return -1;
  if (props.activeKey) {
    const found = list.findIndex((item) => item.key === props.activeKey);
    if (found >= 0) return found;
  }
  return 0;
});

const activeItem = computed<ColabOneImageLightboxItem | null>(() => {
  const idx = activeIndex.value;
  return idx >= 0 ? (safeItems.value[idx] ?? null) : null;
});

const canSwitch = computed<boolean>(() => safeItems.value.length > 1);

const counterLabel = computed<string>(() => {
  const total = safeItems.value.length;
  if (total <= 0 || activeIndex.value < 0) return "";
  return t("outputGallery.counter", {
    current: activeIndex.value + 1,
    total,
  });
});

function isMobileViewport(): boolean {
  if (typeof window === "undefined") return false;
  return (
    window.innerWidth <= 720 ||
    (typeof window.matchMedia === "function" &&
      window.matchMedia(
        "(hover: none) and (pointer: coarse) and (max-height: 540px)",
      ).matches)
  );
}

function prefersReducedMotion(): boolean {
  return isColabOneReducedMotion();
}

function stepItem(delta: -1 | 1) {
  const list = safeItems.value;
  if (list.length <= 1 || activeIndex.value < 0) return;
  const nextIdx = (activeIndex.value + delta + list.length) % list.length;
  const next = list[nextIdx];
  if (next) {
    lastHandledActiveKey = next.key;
    gesture.resetTransform();
    emit("update:activeKey", next.key);
  }
}

function selectKey(key: string) {
  if (safeItems.value.some((item) => item.key === key)) {
    if (key !== activeItem.value?.key) {
      lastHandledActiveKey = key;
      gesture.resetTransform();
    }
    emit("update:activeKey", key);
  }
}

const gesture = createColabOneStageGestureController({
  getStageRect: () => stageRef.value?.getBoundingClientRect() ?? null,
  getImageSize: () => ({
    width: stageImageRef.value?.offsetWidth || 0,
    height: stageImageRef.value?.offsetHeight || 0,
  }),
  canZoom: () => Boolean(props.open && activeItem.value?.src && !imageError.value),
  canSwipe: () => Boolean(props.open && canSwitch.value),
  canDismiss: () => Boolean(props.open),
  minZoom: COLABONE_IMAGE_MIN_ZOOM,
  maxZoom: COLABONE_IMAGE_MAX_ZOOM,
  zoomStep: COLABONE_IMAGE_ZOOM_STEP,
  onStepItem: (delta) => {
    stepItem(delta);
  },
  onDismiss: () => {
    emit("close");
  },
  onSingleTap: () => {
    if (props.open && isMobileViewport()) {
      immersiveChromeHidden.value = !immersiveChromeHidden.value;
    }
  },
});

const zoom = gesture.zoom;
const panX = gesture.panX;
const panY = gesture.panY;
const isDragging = computed(
  () => gesture.isInteracting.value && gesture.activeMode.value === "pan",
);
const isPullDismissing = computed(
  () => gesture.activeMode.value === "pull-dismiss",
);
const zoomPercentLabel = computed(() => `${Math.round(zoom.value * 100)}%`);
const showMobileZoomPill = computed(
  () => Boolean(activeItem.value?.src) && Math.abs(zoom.value - 1) > 0.02,
);

const stageViewportStyle = computed<Record<string, string>>(() => {
  const tx =
    gesture.swipeOffsetX.value +
    gesture.slideEnterX.value +
    gesture.dismissOffsetX.value;
  const ty = gesture.dismissOffsetY.value;
  const sc = gesture.dismissScale.value;
  return {
    transform: `translate3d(${tx}px, ${ty}px, 0) scale(${sc})`,
    transition: gesture.isInteracting.value
      ? "none"
      : "transform 0.2s cubic-bezier(0.16, 1, 0.3, 1)",
  };
});

const stageImageStyle = computed<Record<string, string>>(() => ({
  transform: `translate3d(${panX.value}px, ${panY.value}px, 0) scale(${zoom.value})`,
  transition: gesture.isInteracting.value
    ? "none"
    : "transform 0.18s cubic-bezier(0.16, 1, 0.3, 1)",
}));

const modalPullStyle = computed<Record<string, string> | undefined>(() => {
  if (!isPullDismissing.value) return undefined;
  return {
    background: `color-mix(in srgb, var(--co-surface) ${Math.round(gesture.backdropOpacity.value * 100)}%, transparent)`,
  };
});

const stagePullStyle = computed<Record<string, string> | undefined>(() => {
  if (!isPullDismissing.value) return undefined;
  return {
    background: `color-mix(in srgb, var(--co-lb-stage-bg, var(--co-subtle)) ${Math.round(gesture.backdropOpacity.value * 100)}%, transparent)`,
  };
});

function syncModalMaskOpacity(opacity: number | null) {
  const root = modalRootRef.value;
  const wrap = root?.closest(".ant-modal-wrap");
  const mask = wrap?.parentElement?.querySelector<HTMLElement>(".ant-modal-mask");
  if (!mask) return;
  if (opacity === null || opacity >= 0.999) {
    mask.style.removeProperty("opacity");
    mask.style.removeProperty("transition");
  } else {
    mask.style.transition = "none";
    mask.style.opacity = String(opacity);
  }
}

watch(
  [() => gesture.backdropOpacity.value, isPullDismissing],
  ([opacity, pulling]) => {
    syncModalMaskOpacity(pulling ? opacity : null);
  },
);

function resetZoom() {
  gesture.resetTransform();
  syncModalMaskOpacity(null);
}

function onWindowResize() {
  if (!isMobileViewport() && immersiveChromeHidden.value) {
    immersiveChromeHidden.value = false;
  }
  if (props.open && zoom.value > 1) {
    gesture.clampCurrentPan();
  }
}

function onStageImageLoad() {
  imageError.value = false;
  if (props.open && zoom.value > 1) {
    gesture.clampCurrentPan();
  }
}

function onStageImageError() {
  imageError.value = true;
  resetZoom();
}

function retryStageImage() {
  imageError.value = false;
  imageRetryNonce.value += 1;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
}

function hasHigherVisibleOverlay(): boolean {
  if (typeof document === "undefined") return false;
  const popups = document.querySelectorAll<HTMLElement>(
    ".ant-popconfirm:not(.ant-popover-hidden), .ant-popover:not(.ant-popover-hidden)",
  );
  for (const el of popups) {
    if (/\bant-[\w-]+-leave(?:-active|-to)?\b/.test(el.className)) continue;
    const style = window.getComputedStyle(el);
    if (
      style.display !== "none" &&
      style.visibility !== "hidden" &&
      style.pointerEvents !== "none" &&
      el.getBoundingClientRect().height > 0
    ) {
      return true;
    }
  }
  const modals = document.querySelectorAll<HTMLElement>(
    ".ant-modal-wrap:not(.co-lightbox-modal-wrap)",
  );
  for (const el of modals) {
    if (/\bant-[\w-]+-leave(?:-active|-to)?\b/.test(el.className)) continue;
    const style = window.getComputedStyle(el);
    if (
      style.display !== "none" &&
      style.visibility !== "hidden" &&
      style.pointerEvents !== "none" &&
      el.getBoundingClientRect().height > 0
    ) {
      const z = Number.parseInt(style.zIndex || "0", 10);
      if (Number.isFinite(z) && z >= props.zIndex) {
        return true;
      }
    }
  }
  return false;
}

function onKeydown(ev: KeyboardEvent) {
  if (!props.open || !activeItem.value) return;
  if (
    ev.defaultPrevented ||
    ev.isComposing ||
    ev.keyCode === 229 ||
    ev.altKey ||
    ev.ctrlKey ||
    ev.metaKey
  ) {
    return;
  }
  if (hasHigherVisibleOverlay()) return;
  if (ev.key === "Escape") {
    if (typeof document !== "undefined") {
      const doc = document as Document & { webkitFullscreenElement?: Element | null };
      if (doc.fullscreenElement || doc.webkitFullscreenElement) return;
    }
    ev.preventDefault();
    ev.stopImmediatePropagation();
    emit("close");
    return;
  }
  if (isEditableTarget(ev.target)) return;
  if (ev.key === "ArrowLeft" && canSwitch.value) {
    ev.preventDefault();
    ev.stopPropagation();
    stepItem(-1);
  } else if (ev.key === "ArrowRight" && canSwitch.value) {
    ev.preventDefault();
    ev.stopPropagation();
    stepItem(1);
  } else if ((ev.key === "+" || ev.key === "=") && !imageError.value) {
    ev.preventDefault();
    ev.stopPropagation();
    gesture.zoomIn();
  } else if ((ev.key === "-" || ev.key === "_") && !imageError.value) {
    ev.preventDefault();
    ev.stopPropagation();
    gesture.zoomOut();
  } else if (ev.key === "0" && !imageError.value) {
    ev.preventDefault();
    ev.stopPropagation();
    resetZoom();
  }
}

function bindListeners(bind: boolean) {
  if (typeof window === "undefined") return;
  if (bind && !keyboardBound) {
    keyboardBound = true;
    window.addEventListener("keydown", onKeydown, true);
    window.addEventListener("resize", onWindowResize, { passive: true });
  } else if (!bind && keyboardBound) {
    keyboardBound = false;
    window.removeEventListener("keydown", onKeydown, true);
    window.removeEventListener("resize", onWindowResize);
  }
}

function bindOverlayBack(bind: boolean) {
  releaseOverlayBack?.();
  releaseOverlayBack = null;
  if (bind) {
    releaseOverlayBack = registerColabOneOverlayBack(() => {
      emit("close");
    });
  }
}

watch(
  () => Boolean(props.open && activeItem.value),
  (isOpen) => {
    bindListeners(isOpen);
    bindOverlayBack(isOpen);
    immersiveChromeHidden.value = false;
    imageError.value = false;
    imageRetryNonce.value = 0;
    resetZoom();
  },
  { immediate: true },
);

watch(
  () => [activeItem.value?.key ?? "", activeItem.value?.src ?? ""] as const,
  async ([nextKey, nextSrc], prev) => {
    const prevKey = prev?.[0] ?? "";
    const prevSrc = prev?.[1] ?? "";
    if (nextKey !== prevKey || nextSrc !== prevSrc) {
      imageError.value = false;
      imageRetryNonce.value = 0;
    }
    if (nextKey && prevKey && nextKey !== prevKey) {
      if (lastHandledActiveKey === nextKey) {
        lastHandledActiveKey = null;
      } else {
        gesture.resetTransform();
      }
    } else if (nextKey === prevKey && nextSrc && prevSrc && nextSrc !== prevSrc) {
      gesture.resetTransform();
    } else if (lastHandledActiveKey === nextKey) {
      lastHandledActiveKey = null;
    }
    if (!thumbsRef.value || !nextKey) return;
    await nextTick();
    const activeBtn = thumbsRef.value.querySelector<HTMLElement>(
      ".co-lightbox-thumb-btn.is-active",
    );
    activeBtn?.scrollIntoView?.({
      behavior: prefersReducedMotion() ? "auto" : "smooth",
      inline: "center",
      block: "nearest",
    });
  },
  { flush: "post" },
);

onBeforeUnmount(() => {
  bindListeners(false);
  bindOverlayBack(false);
  syncModalMaskOpacity(null);
  gesture.dispose();
});
</script>

<template>
  <AModal
    :open="open && !!activeItem"
    :footer="null"
    :closable="false"
    :keyboard="false"
    :width="820"
    centered
    :z-index="zIndex"
    wrap-class-name="co-lightbox-modal-wrap"
    @cancel="emit('close')"
  >
    <div
      v-if="open && activeItem"
      ref="modalRootRef"
      class="co-lightbox-modal"
      :class="{
        'is-mobile-immersive': immersiveChromeHidden,
        'is-pull-dismissing': isPullDismissing,
        'has-filmstrip': canSwitch,
      }"
      :style="modalPullStyle"
      :data-immersive="immersiveChromeHidden ? 'true' : 'false'"
      :data-testid="modalTestId"
    >
      <!-- Lightbox Header -->
      <header class="co-lightbox-header">
        <div class="co-lightbox-title-stack">
          <div class="co-lightbox-title-row">
            <h2 class="co-lightbox-title" :title="title">{{ title }}</h2>
            <span
              v-if="canSwitch"
              class="co-lightbox-counter"
              :data-testid="`${testIdPrefix}-counter`"
            >
              {{ counterLabel }}
            </span>
          </div>
          <div class="co-lightbox-meta-row">
            <ATag
              v-if="activeItem.primaryBadge"
              color="blue"
              :bordered="false"
              class="co-lightbox-tag"
            >
              {{ activeItem.primaryBadge }}
            </ATag>
            <ATag
              v-if="activeItem.secondaryBadge"
              :bordered="false"
              class="co-lightbox-tag"
            >
              {{ activeItem.secondaryBadge }}
            </ATag>
            <span
              class="co-lightbox-filename"
              :class="filenameClass"
              :title="activeItem.filename"
            >
              {{ activeItem.filename }}
            </span>
          </div>
        </div>

        <div class="co-lightbox-controls">
          <div class="co-lightbox-zoom-group">
            <ColabOneTooltip
              :title="t('outputGallery.zoomOut')"
              :overlay-style="{ zIndex: Math.max(zIndex + 20, 1190) }"
            >
              <AButton
                size="small"
                type="text"
                class="co-lightbox-tool-btn"
                :disabled="zoom <= COLABONE_IMAGE_MIN_ZOOM"
                :aria-label="t('outputGallery.zoomOut')"
                @click="gesture.zoomOut()"
              >
                <template #icon><PhMagnifyingGlassMinus :size="15" /></template>
              </AButton>
            </ColabOneTooltip>

            <ColabOneTooltip
              :title="t('outputGallery.zoomReset')"
              :overlay-style="{ zIndex: Math.max(zIndex + 20, 1190) }"
            >
              <button
                type="button"
                class="co-lightbox-zoom-pct"
                :aria-label="t('outputGallery.zoomReset')"
                @click="resetZoom"
              >
                {{ zoomPercentLabel }}
              </button>
            </ColabOneTooltip>

            <ColabOneTooltip
              :title="t('outputGallery.zoomIn')"
              :overlay-style="{ zIndex: Math.max(zIndex + 20, 1190) }"
            >
              <AButton
                size="small"
                type="text"
                class="co-lightbox-tool-btn"
                :disabled="zoom >= COLABONE_IMAGE_MAX_ZOOM"
                :aria-label="t('outputGallery.zoomIn')"
                @click="gesture.zoomIn()"
              >
                <template #icon><PhMagnifyingGlassPlus :size="15" /></template>
              </AButton>
            </ColabOneTooltip>
          </div>

          <ColabOneTooltip
            :title="t('common.close')"
            :overlay-style="{ zIndex: Math.max(zIndex + 20, 1190) }"
          >
            <AButton
              size="small"
              type="text"
              class="co-lightbox-close-btn"
              :aria-label="t('common.close')"
              :data-testid="`${testIdPrefix}-close`"
              @click="emit('close')"
            >
              <template #icon><PhX :size="18" /></template>
            </AButton>
          </ColabOneTooltip>
        </div>
      </header>

      <!-- Interactive Zoom / Swipe Stage -->
      <div
        ref="stageRef"
        class="co-lightbox-stage"
        :class="{
          'has-nav': canSwitch,
          'is-zoomed': zoom > 1,
          'is-dragging': isDragging,
        }"
        :style="stagePullStyle"
        :data-testid="`${testIdPrefix}-stage`"
        @wheel.prevent="gesture.onWheel"
        @dblclick="gesture.onDblClick"
        @pointerdown="gesture.onPointerDown"
        @pointermove="gesture.onPointerMove"
        @pointerup="gesture.onPointerEnd"
        @pointercancel="gesture.onPointerEnd"
        @lostpointercapture="gesture.onPointerEnd"
      >
        <button
          v-if="canSwitch"
          type="button"
          class="co-lightbox-nav is-prev"
          :title="t('outputGallery.prevItem')"
          :aria-label="t('outputGallery.prevItem')"
          :data-testid="`${testIdPrefix}-prev`"
          @click="stepItem(-1)"
        >
          <PhCaretLeft :size="20" weight="bold" aria-hidden="true" />
        </button>

        <div class="co-lightbox-viewport" :style="stageViewportStyle">
          <div
            v-if="imageError"
            class="co-lightbox-error"
            role="alert"
            :data-testid="`${testIdPrefix}-error`"
          >
            <PhWarningCircle :size="32" weight="duotone" class="co-lightbox-error-icon" />
            <p class="co-lightbox-error-text">{{ t("outputGallery.loadFailedRetry") }}</p>
            <AButton
              size="small"
              type="primary"
              ghost
              :data-testid="`${testIdPrefix}-retry`"
              @click.stop="retryStageImage"
            >
              <template #icon><PhArrowsClockwise :size="14" /></template>
              {{ t("outputGallery.retryLoadBtn") }}
            </AButton>
          </div>
          <img
            v-else
            ref="stageImageRef"
            :key="`${activeItem.key}:${activeItem.src}${imageRetryNonce ? `:${imageRetryNonce}` : ''}`"
            :src="activeItem.src"
            :alt="activeItem.filename"
            draggable="false"
            class="co-lightbox-img"
            :style="stageImageStyle"
            :data-testid="`${testIdPrefix}-img`"
            @load="onStageImageLoad"
            @error="onStageImageError"
          />
        </div>

        <button
          v-if="canSwitch"
          type="button"
          class="co-lightbox-nav is-next"
          :title="t('outputGallery.nextItem')"
          :aria-label="t('outputGallery.nextItem')"
          :data-testid="`${testIdPrefix}-next`"
          @click="stepItem(1)"
        >
          <PhCaretRight :size="20" weight="bold" aria-hidden="true" />
        </button>

        <button
          v-if="showMobileZoomPill"
          type="button"
          class="co-lightbox-mobile-zoom-pill"
          :aria-label="t('outputGallery.zoomReset')"
          :data-testid="`${testIdPrefix}-mobile-zoom-pill`"
          @click.stop="resetZoom"
        >
          <span>{{ zoomPercentLabel }}</span>
          <PhArrowsIn :size="13" aria-hidden="true" />
        </button>
      </div>

      <!-- Thumbnail Filmstrip -->
      <footer
        v-if="canSwitch"
        ref="thumbsRef"
        class="co-lightbox-thumbs"
        :aria-label="title"
        :data-testid="`${testIdPrefix}-thumbs`"
      >
        <div class="co-lightbox-thumbs-track">
          <button
            v-for="(item, idx) in safeItems"
            :key="item.key"
            type="button"
            class="co-lightbox-thumb-btn"
            :class="[thumbBtnClass, { 'is-active': item.key === activeItem.key }]"
            :aria-label="`${item.thumbLabel || `#${idx + 1}`}: ${item.filename}`"
            :aria-current="item.key === activeItem.key ? 'true' : undefined"
            :title="item.filename"
            :data-testid="`${testIdPrefix}-thumb-${item.key}`"
            @click="selectKey(item.key)"
          >
            <img
              :src="item.src"
              :alt="item.filename"
              loading="lazy"
              decoding="async"
              draggable="false"
              class="co-lightbox-thumb-img"
            />
            <span v-if="item.thumbLabel" class="co-lightbox-thumb-num">
              {{ item.thumbLabel }}
            </span>
          </button>
        </div>
      </footer>
    </div>
  </AModal>
</template>

<style>
.co-lightbox-modal-wrap .ant-modal {
  max-width: 92vw;
  padding-bottom: 0;
}

.co-lightbox-modal-wrap .ant-modal-content {
  padding: 0 !important;
  border-radius: 16px;
  overflow: hidden;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.34);
}

.co-lightbox-modal-wrap
  .ant-modal-content:has(.co-lightbox-modal.is-pull-dismissing) {
  background: transparent !important;
  box-shadow: none !important;
  border-color: transparent !important;
}

.co-lightbox-modal-wrap .ant-modal-body {
  padding: 0 !important;
}

@media (max-width: 720px),
  (hover: none) and (pointer: coarse) and (max-height: 540px) {
  body .ant-modal-wrap.co-lightbox-modal-wrap {
    overflow: hidden;
  }

  body .ant-modal-wrap.co-lightbox-modal-wrap .ant-modal {
    width: 100vw !important;
    max-width: 100vw !important;
    margin: 0 !important;
    top: 0 !important;
    padding: 0 !important;
  }

  body .ant-modal-wrap.co-lightbox-modal-wrap .ant-modal-content {
    border-radius: 0 !important;
    border: 0 !important;
    box-shadow: none !important;
    background: transparent !important;
  }
}
</style>

<style scoped>
.co-lightbox-modal {
  display: flex;
  flex-direction: column;
  height: min(84vh, 780px);
  min-height: min(380px, 84dvh);
  background: var(--co-surface);
  color: var(--co-text);
  overflow: hidden;
}

.co-lightbox-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  flex-shrink: 0;
}

.co-lightbox-title-stack {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  flex: 1 1 auto;
}

.co-lightbox-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.co-lightbox-title {
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-lightbox-counter {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  height: 21px;
  padding: 0 8px;
  border-radius: 9999px;
  background: var(--co-track);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-secondary-text);
  font-family: var(--co-font-mono);
  font-size: 11.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.co-lightbox-meta-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.co-lightbox-tag {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 18px;
  border-radius: var(--co-radius-pill);
  flex-shrink: 0;
}

.co-lightbox-filename {
  font-size: 12px;
  color: var(--co-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
  flex: 1 1 auto;
}

.co-lightbox-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.co-lightbox-zoom-group {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px 4px;
  border-radius: 9px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
}

.co-lightbox-tool-btn {
  width: 26px;
  height: 26px;
  padding: 0;
  color: var(--co-secondary-text);
}

.co-lightbox-zoom-pct {
  min-width: 44px;
  height: 24px;
  padding: 0 4px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--co-text);
  font-family: var(--co-font-mono);
  font-size: 11.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
}

.co-lightbox-zoom-pct:hover {
  background: var(--co-soft-hover);
}

.co-lightbox-close-btn {
  width: 30px;
  height: 30px;
  padding: 0;
  color: var(--co-secondary-text);
}

.co-lightbox-close-btn:hover {
  color: var(--co-text);
  background: var(--co-soft-hover);
}

/* Stage */
.co-lightbox-stage {
  --co-lb-stage-bg: var(--co-subtle);
  position: relative;
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--co-lb-stage-bg);
  overflow: hidden;
  user-select: none;
  touch-action: none;
  cursor: zoom-in;
}

:root[data-theme="dark"] .co-lightbox-stage {
  --co-lb-stage-bg: #0c0e13;
}

.co-lightbox-stage.is-zoomed {
  cursor: grab;
}

.co-lightbox-stage.is-dragging {
  cursor: grabbing;
}

.co-lightbox-viewport {
  width: 100%;
  height: 100%;
  padding: 16px 56px;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  will-change: transform;
}

.co-lightbox-stage:not(.has-nav) .co-lightbox-viewport {
  padding: 16px;
}

.co-lightbox-img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  display: block;
  border-radius: 6px;
  user-select: none;
  will-change: transform;
}

.co-lightbox-error {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 20px;
  text-align: center;
  color: var(--co-secondary-text);
}

.co-lightbox-error-icon {
  color: var(--co-muted);
}

.co-lightbox-error-text {
  margin: 0;
  font-size: 13px;
}

.co-lightbox-nav {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  width: 38px;
  height: 38px;
  border-radius: 9999px;
  border: 1px solid var(--co-border);
  background: color-mix(in srgb, var(--co-surface) 90%, transparent);
  color: var(--co-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  z-index: 4;
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  box-shadow: 0 3px 12px rgba(15, 23, 42, 0.16);
  transition:
    color 140ms ease,
    border-color 140ms ease,
    background-color 140ms ease,
    transform 120ms ease;
}

.co-lightbox-nav.is-prev {
  left: 12px;
}

.co-lightbox-nav.is-next {
  right: 12px;
}

.co-lightbox-nav:hover,
.co-lightbox-nav:focus-visible {
  color: var(--co-accent);
  border-color: var(--co-accent);
  background: var(--co-surface);
  outline: none;
}

.co-lightbox-nav:active {
  transform: translateY(-50%) scale(0.94);
}

.co-lightbox-mobile-zoom-pill {
  display: none;
  position: absolute;
  left: 50%;
  bottom: 16px;
  transform: translateX(-50%);
  z-index: 6;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 13px;
  border-radius: 9999px;
  border: 1px solid color-mix(in srgb, var(--co-border) 80%, transparent);
  background: color-mix(in srgb, var(--co-surface) 88%, transparent);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  color: var(--co-text);
  font-family: var(--co-font-mono);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  box-shadow: 0 4px 16px rgba(15, 23, 42, 0.22);
  cursor: pointer;
  touch-action: manipulation;
  transition:
    bottom 0.2s cubic-bezier(0.16, 1, 0.3, 1),
    opacity 0.16s ease,
    transform 0.12s ease;
}

.co-lightbox-mobile-zoom-pill:active {
  transform: translateX(-50%) scale(0.95);
}

/* Filmstrip */
.co-lightbox-thumbs {
  flex-shrink: 0;
  padding: 9px 14px;
  border-top: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  overflow-x: auto;
  overflow-y: hidden;
  overscroll-behavior-x: contain;
}

.co-lightbox-thumbs-track {
  display: flex;
  align-items: center;
  justify-content: safe center;
  gap: 8px;
  min-width: max-content;
  padding: 2px 0;
}

.co-lightbox-thumb-btn {
  position: relative;
  flex: 0 0 auto;
  width: 52px;
  height: 52px;
  padding: 0;
  border-radius: 8px;
  overflow: hidden;
  border: 2px solid var(--co-border);
  background: var(--co-track);
  cursor: pointer;
  opacity: 0.72;
  transition:
    opacity 140ms ease,
    border-color 140ms ease,
    box-shadow 140ms ease;
}

.co-lightbox-thumb-btn:hover,
.co-lightbox-thumb-btn:focus-visible {
  opacity: 1;
  border-color: var(--co-accent);
  outline: none;
}

.co-lightbox-thumb-btn.is-active {
  opacity: 1;
  border-color: var(--co-accent);
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-lightbox-thumb-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.co-lightbox-thumb-num {
  position: absolute;
  left: 2px;
  bottom: 2px;
  padding: 0 4px;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 600;
  line-height: 1.4;
  color: #ffffff;
  background: rgba(15, 23, 42, 0.72);
}

.co-lightbox-modal.is-pull-dismissing .co-lightbox-header,
.co-lightbox-modal.is-pull-dismissing .co-lightbox-thumbs {
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.16s ease;
}

/* Mobile Fullscreen Immersive Album Layout (portrait & landscape phones) */
@media (max-width: 720px),
  (hover: none) and (pointer: coarse) and (max-height: 540px) {
  .co-lightbox-modal {
    position: relative;
    width: 100vw;
    height: 100vh;
    height: 100dvh;
    min-height: 0;
  }

  .co-lightbox-header {
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    z-index: 8;
    padding: calc(10px + var(--co-safe-top, 0px))
      calc(12px + var(--co-safe-right, 0px)) 10px
      calc(12px + var(--co-safe-left, 0px));
    background: color-mix(in srgb, var(--co-surface) 88%, transparent);
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
    transition:
      transform 0.22s cubic-bezier(0.16, 1, 0.3, 1),
      opacity 0.2s ease;
  }

  .co-lightbox-thumbs {
    position: absolute;
    bottom: 0;
    left: 0;
    right: 0;
    z-index: 8;
    padding: 8px calc(12px + var(--co-safe-right, 0px))
      calc(10px + var(--co-safe-bottom, 0px))
      calc(12px + var(--co-safe-left, 0px));
    background: color-mix(in srgb, var(--co-surface) 88%, transparent);
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
    transition:
      transform 0.22s cubic-bezier(0.16, 1, 0.3, 1),
      opacity 0.2s ease;
  }

  .co-lightbox-modal.is-mobile-immersive .co-lightbox-header,
  .co-lightbox-modal.is-pull-dismissing .co-lightbox-header {
    transform: translateY(-100%);
    opacity: 0;
    pointer-events: none;
  }

  .co-lightbox-modal.is-mobile-immersive .co-lightbox-thumbs,
  .co-lightbox-modal.is-pull-dismissing .co-lightbox-thumbs {
    transform: translateY(100%);
    opacity: 0;
    pointer-events: none;
  }

  .co-lightbox-zoom-group,
  .co-lightbox-nav {
    display: none !important;
  }

  .co-lightbox-close-btn {
    width: 34px;
    height: 34px;
  }

  .co-lightbox-viewport,
  .co-lightbox-stage:not(.has-nav) .co-lightbox-viewport {
    padding: 0;
  }

  .co-lightbox-img {
    border-radius: 0;
  }

  .co-lightbox-mobile-zoom-pill {
    display: inline-flex;
    bottom: calc(18px + var(--co-safe-bottom, 0px));
  }

  .co-lightbox-modal.has-filmstrip:not(.is-mobile-immersive):not(
      .is-pull-dismissing
    )
    .co-lightbox-mobile-zoom-pill {
    bottom: calc(82px + var(--co-safe-bottom, 0px));
  }

  .co-lightbox-modal.is-pull-dismissing .co-lightbox-mobile-zoom-pill {
    opacity: 0;
    pointer-events: none;
  }
}

:root[data-motion="reduce"] .co-lightbox-header,
:root[data-motion="reduce"] .co-lightbox-thumbs,
:root[data-motion="reduce"] .co-lightbox-mobile-zoom-pill {
  transition: opacity 0.14s ease !important;
}
</style>
