<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  watch,
} from "vue";
import {
  Modal as AModal,
  Select as ASelect,
  SelectOption as ASelectOption,
  Switch as ASwitch,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowsClockwise,
  PhCaretLeft,
  PhCaretRight,
  PhCube,
  PhImage,
  PhMagnifyingGlassPlus,
  PhPencilSimple,
  PhPlus,
  PhShuffle,
  PhSparkle,
  PhSpinnerGap,
  PhSun,
  PhTextT,
  PhUploadSimple,
  PhUsersThree,
  PhWarning,
  PhX,
} from "@phosphor-icons/vue";
import { colabOneCommand } from "./api";
import {
  mixColabOnePoseChips,
  type ColabOneFashionPoseMixerCategory,
} from "./colabOneFashionPromptMixer";
import {
  COLABONE_FASHION_MAX_POSE_3D,
  COLABONE_FASHION_MAX_POSE_REFS,
  COLABONE_FASHION_MAX_POSE_SHOTS,
  COLABONE_FASHION_POSE_CATEGORIES,
  COLABONE_FASHION_POSE_PACKS,
  COLABONE_FASHION_POSE_PRESETS,
  COLABONE_FASHION_POSE_PRESET_BY_ID,
  COLABONE_FASHION_POSE_VIEW_IDS,
  buildColabOneFashionPackShots,
  inferColabOneFashionPoseView,
  type ColabOneFashionPoseCategoryId,
  type ColabOneFashionPosePackId,
  type ColabOneFashionPosePreset,
  type ColabOneFashionPoseShot,
  type ColabOneFashionPoseShotView,
} from "./colabOneFashionPoseCatalog";
import {
  createDefaultColabOnePose3DState,
  isColabOnePediatricAudience,
  isColabOnePediatricPose3DBodyType,
  type ColabOnePose3DBodyType,
  type ColabOnePose3DState,
} from "./colabOnePose3DTypes";
import { convertColabOnePose3DStateBodyType } from "./colabOnePose3DPresets";
import {
  colabOneLoadPose3DModule,
  ColabOnePose3DLoadError,
  type ColabOnePose3DLoadErrorInfo,
} from "./colabOnePose3DLoader";
import type { ColabOnePose3DConfirmPayload } from "./ColabOnePose3DModal.vue";
import {
  COLABONE_HORIZONTAL_SCROLL_DRAG_THRESHOLD_PX,
  computeColabOneHorizontalScrollMetrics,
  computeColabOneStripDragScrollLeft,
  computeColabOneThumbDragScrollLeft,
  computeColabOneTrackClickScrollLeft,
} from "./colabOneHorizontalScroll";
import { colabOneLocaleCode, t, type ColabOneMessageKey } from "./i18n";

const loadPose3DModal = () => import("./ColabOnePose3DModal.vue");
type ColabOnePose3DModalComponent = Awaited<
  ReturnType<typeof loadPose3DModal>
>["default"];
const loadedPose3DModal = shallowRef<ColabOnePose3DModalComponent | null>(null);
const pose3dModalLoading = ref(false);
const pose3dModalLoadError = ref<ColabOnePose3DLoadErrorInfo | null>(null);
let lastPose3dOpenContext: {
  opts?: { editingIdx?: number | null; bodyType?: ColabOnePose3DBodyType };
  targetSig: string | null;
  targetSlotKey: string | null;
} | null = null;
let pose3dOpenGen = 0;
let pose3dEditingTargetSignature: string | null = null;
let pose3dEditingTargetSlotKey: string | null = null;
let awaitingPose3dSave = false;

export interface ColabOneFashionPoseRefItem {
  key: string;
  filename: string;
  previewUrl?: string;
  uploading?: boolean;
  uploadedRemote?: boolean;
  hasPending?: boolean;
  hasDraft?: boolean;
}

const props = withDefaults(
  defineProps<{
    shots: ColabOneFashionPoseShot[];
    poseRefItems: ColabOneFashionPoseRefItem[];
    pose3dItems?: ColabOneFashionPoseRefItem[];
    aspectPreset?: string;
    defaultBodyType?: ColabOnePose3DBodyType;
    recommendedBodyType?: ColabOnePose3DBodyType | null;
    modelAudience?: string;
    pose3dSaving?: boolean;
    pose3dSavedSeq?: number;
    disabled?: boolean;
    active?: boolean;
    resetSeq?: number;
    studioId?: string;
    aiPromptReady?: boolean;
    allowAiPrompts?: boolean;
  }>(),
  {
    pose3dItems: () => [],
    aspectPreset: "3x4_2k",
    defaultBodyType: "female",
    recommendedBodyType: null,
    modelAudience: "auto",
    pose3dSaving: false,
    pose3dSavedSeq: 0,
    disabled: false,
    active: true,
    resetSeq: 0,
    studioId: "co-fashion-pose-studio",
    aiPromptReady: false,
    allowAiPrompts: true,
  },
);

const emit = defineEmits<{
  "update:shots": [shots: ColabOneFashionPoseShot[]];
  "add-ref-files": [files: File[], replaceIndex: number | null];
  "save-pose3d": [payload: ColabOnePose3DConfirmPayload];
  "open-ai-provider": [];
}>();

type PoseStudioTab = "library" | "pose3d" | "reference" | "text";

const activeTab = ref<PoseStudioTab>("library");
const activeCategory = ref<ColabOneFashionPoseCategoryId>("all");
const editingShotIndex = ref<number | null>(null);
const textDraft = ref("");
const textView = ref<ColabOneFashionPoseShotView>("auto");
const isDragging = ref(false);
const fileInputRef = ref<HTMLInputElement | null>(null);
const previewRefKey = ref<string | null>(null);

// 3D Mannequin Modal Workbench state (lazy-loaded on first open)
const pose3dModalOpen = ref(false);
const pose3dModalInitialState = ref<ColabOnePose3DState | null>(null);
const pose3dModalInitialView = ref<ColabOneFashionPoseShotView>("auto");
const pose3dModalInitialNote = ref("");
const pose3dModalInitialLabel = ref("");
const pose3dModalEditingIndex = ref<number | null>(null);

// Always-visible horizontal scrollbar & direct drag-to-scroll state for the shot queue strip.
const queueStripRef = ref<HTMLElement | null>(null);
const queueScrollbarTrackRef = ref<HTMLElement | null>(null);
const queueScrollbarRailRef = ref<HTMLElement | null>(null);
const queueScrollLeft = ref(0);
const queueScrollWidth = ref(0);
const queueClientWidth = ref(0);
const queueTrackWidth = ref(0);
const isQueueStripDragging = ref(false);
const isQueueThumbDragging = ref(false);

let queueMetricsRaf: number | null = null;
let queueActiveTimer: ReturnType<typeof setTimeout> | null = null;
let suppressClickTimer: ReturnType<typeof setTimeout> | null = null;
let suppressNextStripClick = false;

let stripDragPointerId: number | null = null;
let stripDragStartX = 0;
let stripDragStartScrollLeft = 0;
let stripDragActivated = false;

let thumbDragPointerId: number | null = null;
let thumbDragStartX = 0;
let thumbDragStartScrollLeft = 0;
let thumbDragMaxOffset = 0;
let thumbDragMaxScroll = 0;

const queueStripDomId = computed(() => `${props.studioId}-queue`);

const queueScrollMetrics = computed(() =>
  computeColabOneHorizontalScrollMetrics({
    scrollLeft: queueScrollLeft.value,
    scrollWidth: queueScrollWidth.value,
    clientWidth: queueClientWidth.value,
    trackWidth: queueTrackWidth.value,
  }),
);

const hasQueueOverflow = computed(() => queueScrollMetrics.value.hasOverflow);

const queueThumbStyle = computed(() => ({
  width: `${queueScrollMetrics.value.thumbWidth}px`,
  transform: `translate3d(${queueScrollMetrics.value.thumbOffset}px, 0, 0)`,
}));

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

function clearSuppressStripClick() {
  suppressNextStripClick = false;
  if (suppressClickTimer !== null) {
    clearTimeout(suppressClickTimer);
    suppressClickTimer = null;
  }
}

function armSuppressStripClick() {
  clearSuppressStripClick();
  suppressNextStripClick = true;
  suppressClickTimer = setTimeout(() => {
    suppressNextStripClick = false;
    suppressClickTimer = null;
  }, 80);
}

function syncQueueScrollMetrics() {
  const stripEl = queueStripRef.value;
  if (!stripEl) {
    queueScrollLeft.value = 0;
    queueScrollWidth.value = 0;
    queueClientWidth.value = 0;
    queueTrackWidth.value = 0;
    return;
  }
  queueScrollLeft.value = stripEl.scrollLeft;
  queueScrollWidth.value = stripEl.scrollWidth;
  queueClientWidth.value = stripEl.clientWidth;
  const railWidth = queueScrollbarRailRef.value?.clientWidth || 0;
  queueTrackWidth.value = railWidth > 0 ? railWidth : stripEl.clientWidth;
  if (!hasQueueOverflow.value && thumbDragPointerId !== null) {
    releaseQueueThumbDrag(undefined);
  }
}

function scheduleQueueMetricsSync() {
  if (typeof window === "undefined" || typeof window.requestAnimationFrame !== "function") {
    syncQueueScrollMetrics();
    return;
  }
  if (queueMetricsRaf !== null) {
    window.cancelAnimationFrame(queueMetricsRaf);
  }
  queueMetricsRaf = window.requestAnimationFrame(() => {
    queueMetricsRaf = null;
    syncQueueScrollMetrics();
  });
}

function attachStripWindowListeners() {
  if (typeof window === "undefined") return;
  window.addEventListener("pointermove", onQueueStripPointerMove);
  window.addEventListener("pointerup", onQueueStripPointerUp);
  window.addEventListener("pointercancel", onQueueStripPointerCancel);
}

function detachStripWindowListeners() {
  if (typeof window === "undefined") return;
  window.removeEventListener("pointermove", onQueueStripPointerMove);
  window.removeEventListener("pointerup", onQueueStripPointerUp);
  window.removeEventListener("pointercancel", onQueueStripPointerCancel);
}

function attachThumbWindowListeners() {
  if (typeof window === "undefined") return;
  window.addEventListener("pointermove", onQueueScrollbarPointerMove);
  window.addEventListener("pointerup", onQueueScrollbarPointerUp);
  window.addEventListener("pointercancel", onQueueScrollbarPointerUp);
}

function detachThumbWindowListeners() {
  if (typeof window === "undefined") return;
  window.removeEventListener("pointermove", onQueueScrollbarPointerMove);
  window.removeEventListener("pointerup", onQueueScrollbarPointerUp);
  window.removeEventListener("pointercancel", onQueueScrollbarPointerUp);
}

function releaseQueueStripDrag(pointerId?: number, suppressClick = false) {
  const stripEl = queueStripRef.value;
  const activePointerId = pointerId ?? stripDragPointerId;
  detachStripWindowListeners();
  if (stripDragActivated && suppressClick) {
    armSuppressStripClick();
  }
  if (stripEl && activePointerId !== null) {
    try {
      if (stripEl.hasPointerCapture?.(activePointerId)) {
        stripEl.releasePointerCapture(activePointerId);
      }
    } catch {
      // Ignore synthetic or detached pointer capture errors.
    }
  }
  stripDragPointerId = null;
  stripDragActivated = false;
  isQueueStripDragging.value = false;
}

function releaseQueueThumbDrag(pointerId?: number) {
  const trackEl = queueScrollbarTrackRef.value;
  const activePointerId = pointerId ?? thumbDragPointerId;
  detachThumbWindowListeners();
  if (trackEl && activePointerId !== null) {
    try {
      if (trackEl.hasPointerCapture?.(activePointerId)) {
        trackEl.releasePointerCapture(activePointerId);
      }
    } catch {
      // Ignore synthetic or detached pointer capture errors.
    }
  }
  thumbDragPointerId = null;
  isQueueThumbDragging.value = false;
}

function cancelAllQueueDrags() {
  releaseQueueStripDrag(undefined, false);
  releaseQueueThumbDrag(undefined);
  clearSuppressStripClick();
}

function scrollShotCardIntoView(idx: number) {
  const stripEl = queueStripRef.value;
  if (!stripEl) return;
  const cardEl = stripEl.querySelector<HTMLElement>(
    `[data-testid="comfy-fashion-shot-${idx}"]`,
  );
  if (!cardEl || typeof cardEl.scrollIntoView !== "function") return;
  cardEl.scrollIntoView({
    behavior: prefersReducedMotion() ? "auto" : "smooth",
    inline: "nearest",
    block: "nearest",
  });
}

function onQueueStripPointerDown(ev: PointerEvent) {
  if (ev.pointerType === "touch") return;
  if (ev.button !== 0 || stripDragPointerId !== null) return;
  const stripEl = queueStripRef.value;
  if (!stripEl) return;
  syncQueueScrollMetrics();
  if (!hasQueueOverflow.value) return;
  const target = ev.target as Element | null;
  if (target?.closest(".co-pose-mini-btn")) return;

  stripDragPointerId = ev.pointerId;
  stripDragStartX = ev.clientX;
  stripDragStartScrollLeft = stripEl.scrollLeft;
  stripDragActivated = false;
  attachStripWindowListeners();
}

function onQueueStripPointerMove(ev: PointerEvent) {
  if (stripDragPointerId === null || ev.pointerId !== stripDragPointerId) return;
  const stripEl = queueStripRef.value;
  if (!stripEl) {
    releaseQueueStripDrag(ev.pointerId, false);
    return;
  }
  if (ev.pointerType === "mouse" && ev.buttons === 0) {
    releaseQueueStripDrag(ev.pointerId, stripDragActivated);
    return;
  }

  const dx = ev.clientX - stripDragStartX;
  if (!stripDragActivated) {
    if (Math.abs(dx) < COLABONE_HORIZONTAL_SCROLL_DRAG_THRESHOLD_PX) return;
    stripDragActivated = true;
    isQueueStripDragging.value = true;
    try {
      stripEl.setPointerCapture?.(ev.pointerId);
    } catch {
      // Ignore environments without pointer capture support.
    }
  }

  const maxScroll = Math.max(0, stripEl.scrollWidth - stripEl.clientWidth);
  stripEl.scrollLeft = computeColabOneStripDragScrollLeft({
    startScrollLeft: stripDragStartScrollLeft,
    deltaX: dx,
    maxScroll,
  });
  syncQueueScrollMetrics();
}

function onQueueStripPointerUp(ev: PointerEvent) {
  if (stripDragPointerId === null || ev.pointerId !== stripDragPointerId) return;
  releaseQueueStripDrag(ev.pointerId, true);
}

function onQueueStripPointerCancel(ev: PointerEvent) {
  if (stripDragPointerId === null || ev.pointerId !== stripDragPointerId) return;
  releaseQueueStripDrag(ev.pointerId, false);
}

function onQueueStripLostPointerCapture() {
  if (stripDragPointerId !== null) {
    releaseQueueStripDrag(undefined, true);
  }
}

function onQueueStripClickCapture(ev: MouseEvent) {
  if (!suppressNextStripClick) return;
  ev.preventDefault();
  ev.stopPropagation();
  clearSuppressStripClick();
}

function onQueueScrollbarTrackPointerDown(ev: PointerEvent) {
  if (ev.pointerType === "mouse" && ev.button !== 0) return;
  if (thumbDragPointerId !== null) return;
  const stripEl = queueStripRef.value;
  const trackEl = queueScrollbarTrackRef.value;
  const railEl = queueScrollbarRailRef.value;
  if (!stripEl || !trackEl || !railEl) return;

  syncQueueScrollMetrics();
  const metrics = queueScrollMetrics.value;
  if (!metrics.hasOverflow) return;

  ev.preventDefault();
  const railRect = railEl.getBoundingClientRect();
  const clickOffsetX = ev.clientX - railRect.left;
  const target = ev.target as Element | null;
  const hitThumb =
    Boolean(target?.closest(".co-pose-queue-scrollbar-thumb")) ||
    (clickOffsetX >= metrics.thumbOffset &&
      clickOffsetX <= metrics.thumbOffset + metrics.thumbWidth);

  if (!hitThumb) {
    stripEl.scrollLeft = computeColabOneTrackClickScrollLeft({
      clickOffsetX,
      thumbWidth: metrics.thumbWidth,
      trackWidth: metrics.trackWidth,
      maxScroll: metrics.maxScroll,
    });
    syncQueueScrollMetrics();
  }

  thumbDragPointerId = ev.pointerId;
  thumbDragStartX = ev.clientX;
  thumbDragStartScrollLeft = stripEl.scrollLeft;
  thumbDragMaxOffset = queueScrollMetrics.value.maxThumbOffset;
  thumbDragMaxScroll = queueScrollMetrics.value.maxScroll;
  isQueueThumbDragging.value = true;
  attachThumbWindowListeners();

  try {
    trackEl.setPointerCapture?.(ev.pointerId);
  } catch {
    // Ignore environments without pointer capture support.
  }
}

function onQueueScrollbarPointerMove(ev: PointerEvent) {
  if (thumbDragPointerId === null || ev.pointerId !== thumbDragPointerId) return;
  const stripEl = queueStripRef.value;
  if (!stripEl) {
    releaseQueueThumbDrag(ev.pointerId);
    return;
  }
  if (ev.pointerType === "mouse" && ev.buttons === 0) {
    releaseQueueThumbDrag(ev.pointerId);
    return;
  }

  stripEl.scrollLeft = computeColabOneThumbDragScrollLeft({
    startScrollLeft: thumbDragStartScrollLeft,
    deltaX: ev.clientX - thumbDragStartX,
    maxThumbOffset: thumbDragMaxOffset,
    maxScroll: thumbDragMaxScroll,
  });
  syncQueueScrollMetrics();
}

function onQueueScrollbarPointerUp(ev: PointerEvent) {
  if (thumbDragPointerId === null || ev.pointerId !== thumbDragPointerId) return;
  releaseQueueThumbDrag(ev.pointerId);
}

function onQueueScrollbarLostPointerCapture() {
  if (thumbDragPointerId !== null) {
    releaseQueueThumbDrag(undefined);
  }
}

function onQueueScrollbarKeydown(ev: KeyboardEvent) {
  if (ev.altKey || ev.ctrlKey || ev.metaKey) return;
  const stripEl = queueStripRef.value;
  if (!stripEl) return;
  syncQueueScrollMetrics();
  const { hasOverflow, maxScroll } = queueScrollMetrics.value;
  if (!hasOverflow) return;

  const step = 154;
  const page = Math.max(step, Math.round(stripEl.clientWidth * 0.8));
  let nextLeft: number | null = null;
  if (ev.key === "ArrowLeft") {
    nextLeft = Math.max(0, stripEl.scrollLeft - step);
  } else if (ev.key === "ArrowRight") {
    nextLeft = Math.min(maxScroll, stripEl.scrollLeft + step);
  } else if (ev.key === "PageUp") {
    nextLeft = Math.max(0, stripEl.scrollLeft - page);
  } else if (ev.key === "PageDown") {
    nextLeft = Math.min(maxScroll, stripEl.scrollLeft + page);
  } else if (ev.key === "Home") {
    nextLeft = 0;
  } else if (ev.key === "End") {
    nextLeft = maxScroll;
  }
  if (nextLeft === null) return;
  ev.preventDefault();
  stripEl.scrollLeft = nextLeft;
  syncQueueScrollMetrics();
}

watch(
  queueStripRef,
  (el, _, onCleanup) => {
    if (!el) {
      cancelAllQueueDrags();
      syncQueueScrollMetrics();
      return;
    }
    syncQueueScrollMetrics();
    scheduleQueueMetricsSync();
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(() => {
        syncQueueScrollMetrics();
      });
      observer.observe(el);
      onCleanup(() => observer.disconnect());
    }
  },
  { flush: "post" },
);

watch(
  queueScrollbarRailRef,
  (rail) => {
    if (rail) {
      syncQueueScrollMetrics();
    }
  },
  { flush: "post" },
);

let isStudioUnmounted = false;

function isSameFashionPoseShot(
  a: ColabOneFashionPoseShot | undefined,
  b: ColabOneFashionPoseShot | undefined,
): boolean {
  if (!a || !b || a.kind !== b.kind) return false;
  if (a.kind === "preset" && b.kind === "preset") {
    return a.preset_id === b.preset_id;
  }
  if (a.kind === "reference" && b.kind === "reference") {
    return (
      a.slot_key === b.slot_key &&
      a.view === b.view &&
      (a.note || "") === (b.note || "") &&
      Boolean(a.borrow_scene_lighting) === Boolean(b.borrow_scene_lighting)
    );
  }
  if (a.kind === "pose3d" && b.kind === "pose3d") {
    return (
      a.slot_key === b.slot_key &&
      a.view === b.view &&
      (a.note || "") === (b.note || "") &&
      (a.label || "") === (b.label || "") &&
      (a.pose_summary || "") === (b.pose_summary || "") &&
      JSON.stringify(a.pose_data ?? null) ===
        JSON.stringify(b.pose_data ?? null)
    );
  }
  if (a.kind === "text" && b.kind === "text") {
    return a.prompt === b.prompt && a.view === b.view;
  }
  return false;
}

let skipAppendAutoScroll = false;

watch(
  () => props.shots,
  async (next, prev) => {
    const shouldSkipScroll = skipAppendAutoScroll;
    skipAppendAutoScroll = false;
    await nextTick();
    if (isStudioUnmounted) return;
    syncQueueScrollMetrics();
    scheduleQueueMetricsSync();
    const appendedAtEnd =
      !shouldSkipScroll &&
      Array.isArray(prev) &&
      next.length > prev.length &&
      prev.every((shot, i) => isSameFashionPoseShot(next[i], shot));
    if (appendedAtEnd && queueStripRef.value) {
      const stripEl = queueStripRef.value;
      const maxScroll = Math.max(0, stripEl.scrollWidth - stripEl.clientWidth);
      if (maxScroll > 0) {
        if (typeof stripEl.scrollTo === "function") {
          stripEl.scrollTo({
            left: maxScroll,
            behavior: prefersReducedMotion() ? "auto" : "smooth",
          });
        } else {
          stripEl.scrollLeft = maxScroll;
        }
        syncQueueScrollMetrics();
      }
    }
  },
);

onMounted(() => {
  syncQueueScrollMetrics();
  scheduleQueueMetricsSync();
  if (typeof window !== "undefined") {
    window.addEventListener("resize", syncQueueScrollMetrics, {
      passive: true,
    });
  }
});

onBeforeUnmount(() => {
  isStudioUnmounted = true;
  cancelAllQueueDrags();
  bindRefPreviewKeydown(false);
  if (queueMetricsRaf !== null && typeof window !== "undefined") {
    window.cancelAnimationFrame(queueMetricsRaf);
    queueMetricsRaf = null;
  }
  if (queueActiveTimer !== null) {
    clearTimeout(queueActiveTimer);
    queueActiveTimer = null;
  }
  if (typeof window !== "undefined") {
    window.removeEventListener("resize", syncQueueScrollMetrics);
  }
});

const poseRefByKey = computed(() => {
  const map = new Map<string, ColabOneFashionPoseRefItem>();
  for (const item of props.poseRefItems) {
    map.set(item.key, item);
  }
  return map;
});

const pose3dByKey = computed(() => {
  const map = new Map<string, ColabOneFashionPoseRefItem>();
  for (const item of props.pose3dItems || []) {
    map.set(item.key, item);
  }
  return map;
});

const uploadingRefItems = computed(() =>
  props.poseRefItems.filter((item) => item.uploading),
);

const previewableRefEntries = computed(() => {
  const ordered: Array<{
    item: ColabOneFashionPoseRefItem;
    shotIdx: number;
    displayLabel: string;
  }> = [];
  const seen = new Set<string>();
  props.shots.forEach((shot, shotIdx) => {
    if (shot.kind === "reference" && !seen.has(shot.slot_key)) {
      const item = poseRefByKey.value.get(shot.slot_key);
      if (!item || !item.previewUrl || item.uploading) return;
      seen.add(shot.slot_key);
      ordered.push({ item, shotIdx, displayLabel: item.filename });
      return;
    }
    if (shot.kind === "pose3d" && !seen.has(shot.slot_key)) {
      const item = pose3dByKey.value.get(shot.slot_key);
      if (!item || !item.previewUrl || item.uploading) return;
      seen.add(shot.slot_key);
      ordered.push({
        item,
        shotIdx,
        displayLabel: shotDisplayLabel(shot, shotIdx),
      });
    }
  });
  for (const item of props.poseRefItems) {
    if (seen.has(item.key) || !item.previewUrl || item.uploading) continue;
    seen.add(item.key);
    ordered.push({ item, shotIdx: -1, displayLabel: item.filename });
  }
  for (const item of props.pose3dItems || []) {
    if (seen.has(item.key) || !item.previewUrl || item.uploading) continue;
    seen.add(item.key);
    ordered.push({ item, shotIdx: -1, displayLabel: item.filename });
  }
  return ordered;
});

const previewEntry = computed(() => {
  if (!previewRefKey.value) return null;
  const navIdx = previewableRefEntries.value.findIndex(
    (entry) => entry.item.key === previewRefKey.value,
  );
  if (navIdx < 0) return null;
  const current = previewableRefEntries.value[navIdx];
  return {
    item: current.item,
    shotIdx: current.shotIdx,
    displayLabel: current.displayLabel,
    navIdx,
    total: previewableRefEntries.value.length,
  };
});

const canSwitchRefPreview = computed(
  () => previewableRefEntries.value.length > 1,
);

let refPreviewTouchStartX = 0;
let refPreviewTouchStartY = 0;
let refPreviewTouchTracking = false;

function stepRefPreview(delta: -1 | 1) {
  const list = previewableRefEntries.value;
  if (list.length <= 1 || !previewEntry.value) return;
  const nextIdx = (previewEntry.value.navIdx + delta + list.length) % list.length;
  previewRefKey.value = list[nextIdx].item.key;
}

function selectRefPreviewKey(slotKey: string) {
  if (previewableRefEntries.value.some((entry) => entry.item.key === slotKey)) {
    previewRefKey.value = slotKey;
  }
}

const refPreviewThumbsRef = ref<HTMLElement | null>(null);

function onRefPreviewKeydown(ev: KeyboardEvent) {
  if (ev.defaultPrevented) return;
  if (!previewEntry.value || previewableRefEntries.value.length <= 1) return;
  if (ev.altKey || ev.ctrlKey || ev.metaKey) return;
  const target = ev.target as HTMLElement | null;
  if (
    target &&
    (target.tagName === "INPUT" ||
      target.tagName === "TEXTAREA" ||
      target.tagName === "SELECT" ||
      target.isContentEditable)
  ) {
    return;
  }
  if (ev.key === "ArrowLeft") {
    ev.preventDefault();
    stepRefPreview(-1);
  } else if (ev.key === "ArrowRight") {
    ev.preventDefault();
    stepRefPreview(1);
  }
}

function onRefPreviewTouchStart(ev: TouchEvent) {
  if (previewableRefEntries.value.length <= 1 || ev.touches.length !== 1) {
    refPreviewTouchTracking = false;
    return;
  }
  const touch = ev.touches[0];
  refPreviewTouchStartX = touch.clientX;
  refPreviewTouchStartY = touch.clientY;
  refPreviewTouchTracking = true;
}

function onRefPreviewTouchEnd(ev: TouchEvent) {
  if (!refPreviewTouchTracking || ev.changedTouches.length === 0) return;
  refPreviewTouchTracking = false;
  const touch = ev.changedTouches[0];
  const dx = touch.clientX - refPreviewTouchStartX;
  const dy = touch.clientY - refPreviewTouchStartY;
  if (Math.abs(dx) >= 40 && Math.abs(dx) > Math.abs(dy) * 1.2) {
    stepRefPreview(dx < 0 ? 1 : -1);
  }
}

function onRefPreviewTouchCancel() {
  refPreviewTouchTracking = false;
}

function bindRefPreviewKeydown(bind: boolean) {
  if (typeof window === "undefined") return;
  window.removeEventListener("keydown", onRefPreviewKeydown);
  if (bind) {
    window.addEventListener("keydown", onRefPreviewKeydown);
  }
}

watch(
  () => Boolean(previewEntry.value),
  (isOpen) => {
    bindRefPreviewKeydown(isOpen);
    if (!isOpen) {
      refPreviewTouchTracking = false;
    }
  },
);

watch(
  [refPreviewThumbsRef, () => previewEntry.value?.item.key],
  async ([container, activeKey]) => {
    if (!container || !activeKey) return;
    await nextTick();
    const activeBtn = container.querySelector<HTMLElement>(
      ".co-pose-preview-thumb-btn.is-active",
    );
    activeBtn?.scrollIntoView?.({
      behavior: prefersReducedMotion() ? "auto" : "smooth",
      inline: "nearest",
      block: "nearest",
    });
  },
  { flush: "post" },
);

watch(previewEntry, (entry) => {
  if (!entry && previewRefKey.value !== null) {
    previewRefKey.value = null;
  }
});

watch(
  () => props.active,
  (isActive) => {
    if (queueActiveTimer !== null) {
      clearTimeout(queueActiveTimer);
      queueActiveTimer = null;
    }
    if (!isActive) {
      isDragging.value = false;
      previewRefKey.value = null;
      pose3dOpenGen += 1;
      pose3dModalLoading.value = false;
      pose3dModalLoadError.value = null;
      lastPose3dOpenContext = null;
      awaitingPose3dSave = false;
      pose3dModalOpen.value = false;
      cancelAllQueueDrags();
      exitEditMode();
    } else {
      void nextTick(() => {
        syncQueueScrollMetrics();
        scheduleQueueMetricsSync();
      });
      queueActiveTimer = setTimeout(() => {
        queueActiveTimer = null;
        syncQueueScrollMetrics();
      }, 320);
    }
  },
);

watch(
  () => props.resetSeq,
  () => {
    editingShotIndex.value = null;
    textDraft.value = "";
    textView.value = "auto";
    isDragging.value = false;
    previewRefKey.value = null;
    pose3dOpenGen += 1;
    pose3dModalLoading.value = false;
    pose3dModalLoadError.value = null;
    lastPose3dOpenContext = null;
    awaitingPose3dSave = false;
    pose3dModalOpen.value = false;
  },
);

watch(
  () => props.pose3dSavedSeq,
  () => {
    if (!awaitingPose3dSave) return;
    awaitingPose3dSave = false;
    pose3dModalOpen.value = false;
    exitEditMode();
  },
);

watch(
  () => props.shots.length,
  (len) => {
    if (editingShotIndex.value !== null && editingShotIndex.value >= len) {
      editingShotIndex.value = null;
    }
  },
);

watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) {
      isDragging.value = false;
      pose3dOpenGen += 1;
      pose3dModalLoading.value = false;
    }
  },
);

const editingShot = computed(() => {
  if (
    editingShotIndex.value === null ||
    editingShotIndex.value < 0 ||
    editingShotIndex.value >= props.shots.length
  ) {
    return null;
  }
  return props.shots[editingShotIndex.value];
});

const referenceShotEntries = computed(() =>
  props.shots
    .map((shot, idx) => ({ shot, idx }))
    .filter(
      (
        entry,
      ): entry is {
        shot: Extract<ColabOneFashionPoseShot, { kind: "reference" }>;
        idx: number;
      } => entry.shot.kind === "reference",
    ),
);

const pose3dShotEntries = computed(() =>
  props.shots
    .map((shot, idx) => ({ shot, idx }))
    .filter(
      (
        entry,
      ): entry is {
        shot: Extract<ColabOneFashionPoseShot, { kind: "pose3d" }>;
        idx: number;
      } => entry.shot.kind === "pose3d",
    ),
);

const canAppendNewPose3d = computed(
  () =>
    !props.disabled &&
    !props.pose3dSaving &&
    !pose3dModalLoading.value &&
    props.shots.length < COLABONE_FASHION_MAX_POSE_SHOTS &&
    (props.pose3dItems?.length || 0) < COLABONE_FASHION_MAX_POSE_3D,
);

const canReplaceUniquePose3dSlot = computed(() => {
  const shot = editingShot.value;
  if (!shot || shot.kind !== "pose3d") return false;
  const item = pose3dByKey.value.get(shot.slot_key);
  if (item?.uploading) return false;
  let count = 0;
  for (const s of props.shots) {
    if (s.kind === "pose3d" && s.slot_key === shot.slot_key) {
      count += 1;
    }
  }
  return count === 1;
});

const canAddMorePose3d = computed(
  () =>
    !props.disabled &&
    !props.pose3dSaving &&
    !pose3dModalLoading.value &&
    canAddMoreShots.value &&
    ((props.pose3dItems?.length || 0) < COLABONE_FASHION_MAX_POSE_3D ||
      canReplaceUniquePose3dSlot.value),
);

const textShotEntries = computed(() =>
  props.shots
    .map((shot, idx) => ({ shot, idx }))
    .filter(
      (
        entry,
      ): entry is {
        shot: Extract<ColabOneFashionPoseShot, { kind: "text" }>;
        idx: number;
      } => entry.shot.kind === "text",
    ),
);

const canAddMoreShots = computed(
  () =>
    !props.disabled &&
    (editingShotIndex.value !== null ||
      props.shots.length < COLABONE_FASHION_MAX_POSE_SHOTS),
);

const canReplaceUniqueRefSlot = computed(() => {
  const shot = editingShot.value;
  if (!shot || shot.kind !== "reference") return false;
  const refItem = poseRefByKey.value.get(shot.slot_key);
  if (refItem?.uploading) return false;
  let count = 0;
  for (const s of props.shots) {
    if (s.kind === "reference" && s.slot_key === shot.slot_key) {
      count += 1;
    }
  }
  return count === 1;
});

const canAddMoreRefs = computed(
  () =>
    !props.disabled &&
    canAddMoreShots.value &&
    (props.poseRefItems.length < COLABONE_FASHION_MAX_POSE_REFS ||
      canReplaceUniqueRefSlot.value),
);

const activePackId = computed<ColabOneFashionPosePackId | null>(() => {
  for (const pack of COLABONE_FASHION_POSE_PACKS) {
    if (props.shots.length !== pack.presetIds.length) continue;
    const match = props.shots.every(
      (s, i) => s.kind === "preset" && s.preset_id === pack.presetIds[i],
    );
    if (match) return pack.id;
  }
  return null;
});

const visiblePresets = computed(() => {
  if (activeCategory.value === "all") {
    return COLABONE_FASHION_POSE_PRESETS;
  }
  return COLABONE_FASHION_POSE_PRESETS.filter(
    (p) => p.category === activeCategory.value,
  );
});

const presetQueueIndices = computed(() => {
  const map = new Map<string, number[]>();
  props.shots.forEach((shot, idx) => {
    if (shot.kind === "preset") {
      const list = map.get(shot.preset_id) || [];
      list.push(idx + 1);
      map.set(shot.preset_id, list);
    }
  });
  return map;
});

const viewOptions = computed(() =>
  COLABONE_FASHION_POSE_VIEW_IDS.map((id) => ({
    id,
    label: viewLabel(id),
  })),
);

const poseChipCategory = ref<ColabOneFashionPoseMixerCategory>("all");
const dynamicPoseChips = ref<string[]>([]);
const recentPoseChipHistory = ref<string[]>([]);
const aiPoseChipsLoading = ref(false);
const aiPoseChipsError = ref("");
let aiPoseRequestGen = 0;

function invalidateAIPoseChips() {
  aiPoseRequestGen += 1;
  aiPoseChipsLoading.value = false;
}

watch(
  () => [props.active, props.resetSeq, colabOneLocaleCode.value],
  () => {
    invalidateAIPoseChips();
    dynamicPoseChips.value = [];
    aiPoseChipsError.value = "";
  },
);
onBeforeUnmount(invalidateAIPoseChips);

const poseChipCategoryOptions: {
  id: ColabOneFashionPoseMixerCategory;
  labelKey: ColabOneMessageKey;
}[] = [
  { id: "all", labelKey: "comfy.fashionPoseCatAll" },
  { id: "kids", labelKey: "comfy.fashionPoseCatKids" },
  { id: "adult_female", labelKey: "comfy.fashionModelAudAdultFemale" },
  { id: "adult_male", labelKey: "comfy.fashionModelAudAdultMale" },
  { id: "detail", labelKey: "comfy.fashionPoseCatDetail" },
];

const defaultStaticInspirationChips = computed(() => [
  t("comfy.fashionPoseChipWaist"),
  t("comfy.fashionPoseChipCollar"),
  t("comfy.fashionPoseChipBack"),
  t("comfy.fashionPoseChipWalk"),
  t("comfy.fashionPoseChipKidsSkirt"),
  t("comfy.fashionPoseChipKidsWave"),
]);

const textInspirationChips = computed(() =>
  dynamicPoseChips.value.length > 0
    ? dynamicPoseChips.value
    : defaultStaticInspirationChips.value,
);

function shuffleOfflinePoseChips() {
  invalidateAIPoseChips();
  aiPoseChipsError.value = "";
  const next = mixColabOnePoseChips({
    category: poseChipCategory.value,
    count: 6,
    exclude: recentPoseChipHistory.value.slice(-18),
    locale: colabOneLocaleCode.value,
  });
  if (next.length > 0) {
    dynamicPoseChips.value = next;
    recentPoseChipHistory.value = [
      ...recentPoseChipHistory.value.slice(-18),
      ...next,
    ];
  }
}

async function refreshAIPoseChips() {
  if (!props.allowAiPrompts || props.disabled || aiPoseChipsLoading.value)
    return;
  if (!props.aiPromptReady) {
    emit("open-ai-provider");
    return;
  }
  const requestGen = ++aiPoseRequestGen;
  aiPoseChipsLoading.value = true;
  aiPoseChipsError.value = "";
  try {
    const audienceMap: Record<ColabOneFashionPoseMixerCategory, string> = {
      all: "all",
      kids: "kids_all",
      adult_female: "adult_female",
      adult_male: "adult_male",
      detail: "all",
    };
    const res = await colabOneCommand<{ ok?: boolean; chips?: string[] }>(
      "ai.prompts.generate",
      {
        mode: "chips",
        domain: "pose",
        audience: audienceMap[poseChipCategory.value],
        user_input:
          poseChipCategory.value === "detail"
            ? "Garment detail close-up poses"
            : "",
        count: 6,
        exclude: recentPoseChipHistory.value.slice(-12),
      },
    );
    if (requestGen !== aiPoseRequestGen) return;
    if (res?.chips?.length) {
      dynamicPoseChips.value = res.chips;
      recentPoseChipHistory.value = [
        ...recentPoseChipHistory.value.slice(-18),
        ...res.chips,
      ];
    }
  } catch (err: unknown) {
    if (requestGen === aiPoseRequestGen) {
      aiPoseChipsError.value = err instanceof Error ? err.message : String(err);
    }
  } finally {
    if (requestGen === aiPoseRequestGen) aiPoseChipsLoading.value = false;
  }
}

function selectPoseChipCategory(cat: ColabOneFashionPoseMixerCategory) {
  poseChipCategory.value = cat;
  shuffleOfflinePoseChips();
}

function categoryLabel(id: ColabOneFashionPoseCategoryId): string {
  switch (id) {
    case "front":
      return t("comfy.fashionPoseCatFront");
    case "side":
      return t("comfy.fashionPoseCatSide");
    case "back":
      return t("comfy.fashionPoseCatBack");
    case "dynamic":
      return t("comfy.fashionPoseCatDynamic");
    case "seated":
      return t("comfy.fashionPoseCatSeated");
    case "detail":
      return t("comfy.fashionPoseCatDetail");
    case "kids":
      return t("comfy.fashionPoseCatKids");
    default:
      return t("comfy.fashionPoseCatAll");
  }
}

function viewLabel(view: ColabOneFashionPoseShotView): string {
  switch (view) {
    case "front":
      return t("comfy.fashionPoseViewFront");
    case "side":
      return t("comfy.fashionPoseViewSide");
    case "back":
      return t("comfy.fashionPoseViewBack");
    case "detail":
      return t("comfy.fashionPoseViewDetail");
    default:
      return t("comfy.fashionPoseViewAuto");
  }
}

function sourceLabel(kind: ColabOneFashionPoseShot["kind"]): string {
  if (kind === "pose3d") return t("comfy.fashionPoseSourcePose3d");
  if (kind === "reference") return t("comfy.fashionPoseSourceReference");
  if (kind === "text") return t("comfy.fashionPoseSourceText");
  return t("comfy.fashionPoseSourcePreset");
}

function presetLabel(preset: ColabOneFashionPosePreset): string {
  return t(preset.labelKey) || preset.fallbackLabel;
}

function shotDisplayLabel(shot: ColabOneFashionPoseShot, idx: number): string {
  if (shot.kind === "preset") {
    const preset = COLABONE_FASHION_POSE_PRESET_BY_ID.get(shot.preset_id);
    return preset ? presetLabel(preset) : shot.preset_id;
  }
  if (shot.kind === "pose3d") {
    return (
      shot.label?.trim() ||
      t("comfy.pose3dShotFallbackLabel", { index: idx + 1 })
    );
  }
  if (shot.kind === "reference") {
    const refItem = poseRefByKey.value.get(shot.slot_key);
    const fname = refItem?.filename || "";
    const stem = fname.replace(/\.[^.]+$/, "").trim();
    return stem || t("comfy.fashionPoseRefFallbackLabel", { index: idx + 1 });
  }
  return shot.prompt.trim();
}

function shotDisplayView(
  shot: ColabOneFashionPoseShot,
): ColabOneFashionPoseShotView {
  if (shot.kind === "preset") {
    return (
      COLABONE_FASHION_POSE_PRESET_BY_ID.get(shot.preset_id)?.view || "front"
    );
  }
  return shot.view || "auto";
}

function shotSvgSpec(shot: ColabOneFashionPoseShot) {
  if (shot.kind !== "preset") return null;
  return COLABONE_FASHION_POSE_PRESET_BY_ID.get(shot.preset_id)?.svg || null;
}

function emitShots(next: ColabOneFashionPoseShot[]) {
  emit("update:shots", next.slice(0, COLABONE_FASHION_MAX_POSE_SHOTS));
}

function applyPack(packId: ColabOneFashionPosePackId) {
  if (props.disabled) return;
  exitEditMode();
  skipAppendAutoScroll = true;
  emitShots(buildColabOneFashionPackShots(packId));
  void nextTick(() => {
    if (queueStripRef.value) {
      queueStripRef.value.scrollLeft = 0;
    }
    syncQueueScrollMetrics();
  });
}

function clearAllShots() {
  if (props.disabled) return;
  exitEditMode();
  emitShots([]);
}

function exitEditMode() {
  const current = editingShot.value;
  if (current && current.kind === "text" && textDraft.value === current.prompt) {
    textDraft.value = "";
    textView.value = "auto";
  }
  editingShotIndex.value = null;
}

function selectShotForEdit(idx: number) {
  if (props.disabled) return;
  if (editingShotIndex.value === idx) {
    exitEditMode();
    return;
  }
  editingShotIndex.value = idx;
  scrollShotCardIntoView(idx);
  const target = props.shots[idx];
  if (!target) return;
  if (target.kind === "text") {
    textDraft.value = target.prompt;
    textView.value = target.view || "auto";
    activeTab.value = "text";
  } else if (target.kind === "pose3d") {
    activeTab.value = "pose3d";
  } else if (target.kind === "reference") {
    activeTab.value = "reference";
  } else {
    activeTab.value = "library";
  }
}

function promoteShot(idx: number) {
  if (props.disabled || idx <= 0 || idx >= props.shots.length) return;
  const next = [...props.shots];
  const [moved] = next.splice(idx, 1);
  next.unshift(moved);
  if (editingShotIndex.value === idx) {
    editingShotIndex.value = 0;
  } else if (editingShotIndex.value !== null && editingShotIndex.value < idx) {
    editingShotIndex.value += 1;
  }
  emitShots(next);
}

function removeShot(idx: number) {
  if (props.disabled || idx < 0 || idx >= props.shots.length) return;
  const target = props.shots[idx];
  if (editingShotIndex.value === idx && target?.kind === "text" && textDraft.value === target.prompt) {
    textDraft.value = "";
    textView.value = "auto";
  }
  const next = props.shots.filter((_, i) => i !== idx);
  if (editingShotIndex.value === idx) {
    editingShotIndex.value = null;
  } else if (editingShotIndex.value !== null && editingShotIndex.value > idx) {
    editingShotIndex.value -= 1;
  }
  emitShots(next);
}

function onPresetCardClick(preset: ColabOneFashionPosePreset) {
  if (props.disabled) return;
  if (editingShotIndex.value !== null && editingShotIndex.value < props.shots.length) {
    const targetIdx = editingShotIndex.value;
    const next = [...props.shots];
    next[targetIdx] = { kind: "preset", preset_id: preset.id };
    exitEditMode();
    emitShots(next);
    return;
  }
  const existingIdx = props.shots.findIndex(
    (s) => s.kind === "preset" && s.preset_id === preset.id,
  );
  if (existingIdx >= 0) {
    removeShot(existingIdx);
    return;
  }
  if (props.shots.length >= COLABONE_FASHION_MAX_POSE_SHOTS) return;
  emitShots([...props.shots, { kind: "preset", preset_id: preset.id }]);
}

function updateReferenceShot(
  idx: number,
  patch: Partial<Pick<Extract<ColabOneFashionPoseShot, { kind: "reference" }>, "view" | "note" | "borrow_scene_lighting">>,
) {
  if (props.disabled) return;
  const current = props.shots[idx];
  if (!current || current.kind !== "reference") return;
  const next = [...props.shots];
  next[idx] = { ...current, ...patch };
  emitShots(next);
}

function updatePose3dShot(
  idx: number,
  patch: Partial<Pick<Extract<ColabOneFashionPoseShot, { kind: "pose3d" }>, "view" | "note" | "label">>,
) {
  if (props.disabled) return;
  const current = props.shots[idx];
  if (!current || current.kind !== "pose3d") return;
  const next = [...props.shots];
  next[idx] = { ...current, ...patch };
  emitShots(next);
}

function getPose3dShotBodyType(
  shot: Extract<ColabOneFashionPoseShot, { kind: "pose3d" }>,
): ColabOnePose3DBodyType {
  return shot.pose_data?.bodyType || shot.body_type || "female";
}

function isPose3dShotBodyMismatch(
  shot: Extract<ColabOneFashionPoseShot, { kind: "pose3d" }>,
): boolean {
  if (!isColabOnePediatricAudience(props.modelAudience)) return false;
  return !isColabOnePediatricPose3DBodyType(getPose3dShotBodyType(shot));
}

const mismatchedPose3dEntries = computed(() =>
  pose3dShotEntries.value.filter(({ shot }) => isPose3dShotBodyMismatch(shot)),
);

const firstFixableMismatchedPose3dEntry = computed(
  () =>
    mismatchedPose3dEntries.value.find(
      ({ shot }) => !pose3dByKey.value.get(shot.slot_key)?.uploading,
    ) ?? null,
);

const resolvedRecommendedBodyType = computed<ColabOnePose3DBodyType>(
  () => props.recommendedBodyType || props.defaultBodyType || "female",
);

const explicitRecommendedBodyType = computed<ColabOnePose3DBodyType | null>(() => {
  if (props.recommendedBodyType) return props.recommendedBodyType;
  const aud = String(props.modelAudience || "").trim().toLowerCase();
  if (aud && aud !== "auto") return props.defaultBodyType || "female";
  return null;
});

const pose3dLoadErrorView = computed(() => {
  const err = pose3dModalLoadError.value;
  if (!err) return null;
  switch (err.kind) {
    case "stale_bundle":
      return {
        kind: err.kind,
        tag: t("comfy.pose3dLoadErrTagStale"),
        message: t("comfy.pose3dLoadErrHintStale"),
        primaryAction: "reload" as const,
        showRetry: true,
        showReload: true,
      };
    case "auth_expired":
      return {
        kind: err.kind,
        tag: t("comfy.pose3dLoadErrTagAuth"),
        message: t("comfy.pose3dLoadErrHintAuth"),
        primaryAction: "reload" as const,
        showRetry: false,
        showReload: true,
      };
    case "unsupported_browser":
      return {
        kind: err.kind,
        tag: t("comfy.pose3dLoadErrTagUnsupported"),
        message: t("comfy.pose3dLoadErrHintUnsupported"),
        primaryAction: "retry" as const,
        showRetry: true,
        showReload: false,
      };
    case "network":
      return {
        kind: err.kind,
        tag: t("comfy.pose3dLoadErrTagNetwork"),
        message: t("comfy.pose3dLoadErrHintNetwork"),
        primaryAction: "retry" as const,
        showRetry: true,
        showReload: true,
      };
    default:
      return {
        kind: err.kind,
        tag: t("comfy.pose3dLoadErrTagUnknown"),
        message: t("comfy.pose3dLoadErrHintUnknown"),
        primaryAction: "retry" as const,
        showRetry: true,
        showReload: true,
      };
  }
});

function retryOpenPose3dWorkbench() {
  const ctx = lastPose3dOpenContext;
  if (!ctx) {
    void openPose3dWorkbench();
    return;
  }
  const origOpts = ctx.opts;
  if (origOpts && "editingIdx" in origOpts && origOpts.editingIdx !== null && origOpts.editingIdx !== undefined) {
    // Re-resolve the live index in case shots were reordered or removed while the error banner was shown.
    let resolvedIdx: number | null = null;
    if (
      origOpts.editingIdx >= 0 &&
      origOpts.editingIdx < props.shots.length &&
      ctx.targetSig !== null &&
      JSON.stringify(props.shots[origOpts.editingIdx]) === ctx.targetSig
    ) {
      resolvedIdx = origOpts.editingIdx;
    } else if (ctx.targetSig !== null) {
      const bySig = props.shots.findIndex(
        (s) => JSON.stringify(s) === ctx.targetSig,
      );
      if (bySig >= 0) resolvedIdx = bySig;
    }
    if (resolvedIdx === null && ctx.targetSlotKey) {
      const bySlot = props.shots.findIndex(
        (s) => s.kind === "pose3d" && s.slot_key === ctx.targetSlotKey,
      );
      if (bySlot >= 0) resolvedIdx = bySlot;
    }
    void openPose3dWorkbench({
      ...origOpts,
      editingIdx: resolvedIdx,
    });
    return;
  }
  void openPose3dWorkbench(origOpts);
}

function reloadPageForPose3d() {
  if (typeof window !== "undefined" && typeof window.location?.reload === "function") {
    window.location.reload();
  }
}

async function openPose3dWorkbench(opts?: {
  editingIdx?: number | null;
  bodyType?: ColabOnePose3DBodyType;
}) {
  if (props.disabled || props.pose3dSaving || pose3dModalLoading.value) return;
  const fallbackBodyType = opts?.bodyType || props.defaultBodyType || "female";
  const targetIdx =
    opts && "editingIdx" in opts
      ? (opts.editingIdx ?? null)
      : editingShotIndex.value;
  let openTargetSig: string | null = null;
  let openTargetSlotKey: string | null = null;
  let nextInitialState: ColabOnePose3DState;
  let nextInitialView: ColabOneFashionPoseShotView = "auto";
  let nextInitialNote = "";
  let nextInitialLabel = "";
  let isEditingExisting = false;

  if (targetIdx !== null && targetIdx >= 0 && targetIdx < props.shots.length) {
    const existing = props.shots[targetIdx];
    isEditingExisting = true;
    openTargetSig = existing ? JSON.stringify(existing) : null;
    if (existing && existing.kind === "pose3d") {
      if (pose3dByKey.value.get(existing.slot_key)?.uploading) return;
      const sameSlotCount = props.shots.filter(
        (s) => s.kind === "pose3d" && s.slot_key === existing.slot_key,
      ).length;
      if (
        (props.pose3dItems?.length || 0) >= COLABONE_FASHION_MAX_POSE_3D &&
        sameSlotCount !== 1
      ) {
        return;
      }
      openTargetSlotKey = existing.slot_key;
      if (existing.pose_data) {
        nextInitialState = opts?.bodyType
          ? convertColabOnePose3DStateBodyType(existing.pose_data, opts.bodyType)
          : existing.pose_data;
      } else {
        nextInitialState = createDefaultColabOnePose3DState(fallbackBodyType);
      }
      nextInitialView = existing.view || "auto";
      nextInitialNote = existing.note || "";
      nextInitialLabel = existing.label || "";
    } else {
      if ((props.pose3dItems?.length || 0) >= COLABONE_FASHION_MAX_POSE_3D) {
        return;
      }
      nextInitialState = createDefaultColabOnePose3DState(fallbackBodyType);
    }
  } else {
    if (!canAppendNewPose3d.value) return;
    nextInitialState = createDefaultColabOnePose3DState(fallbackBodyType);
  }

  lastPose3dOpenContext = {
    opts: opts ? { ...opts } : undefined,
    targetSig: openTargetSig,
    targetSlotKey: openTargetSlotKey,
  };
  pose3dModalLoadError.value = null;
  const openGen = ++pose3dOpenGen;
  const isLoadCancelled = () =>
    isStudioUnmounted ||
    !props.active ||
    props.disabled ||
    props.pose3dSaving ||
    openGen !== pose3dOpenGen;
  const cachedModal = loadedPose3DModal.value;
  if (!cachedModal) {
    pose3dModalLoading.value = true;
    try {
      const mod = await colabOneLoadPose3DModule(loadPose3DModal, {
        isCancelled: isLoadCancelled,
      });
      if (isLoadCancelled()) {
        return;
      }
      loadedPose3DModal.value = mod.default;
    } catch (err) {
      if (!isLoadCancelled()) {
        if (err instanceof ColabOnePose3DLoadError) {
          pose3dModalLoadError.value = {
            kind: err.kind,
            needsReload: err.needsReload,
            detail: err.detail,
          };
        } else {
          pose3dModalLoadError.value = {
            kind: "unknown",
            needsReload: true,
            detail: err instanceof Error ? err.message : String(err ?? ""),
          };
        }
      }
      return;
    } finally {
      if (openGen === pose3dOpenGen) {
        pose3dModalLoading.value = false;
      }
    }
  }
  if (isLoadCancelled()) {
    return;
  }

  // Re-resolve the live shot index after async chunk load so queue mutations cannot target a shifted shot
  let resolvedIdx: number | null = null;
  if (isEditingExisting) {
    if (
      targetIdx !== null &&
      targetIdx >= 0 &&
      targetIdx < props.shots.length &&
      openTargetSig !== null &&
      JSON.stringify(props.shots[targetIdx]) === openTargetSig
    ) {
      resolvedIdx = targetIdx;
    } else if (openTargetSig !== null) {
      const bySig = props.shots.findIndex(
        (s) => JSON.stringify(s) === openTargetSig,
      );
      if (bySig >= 0) resolvedIdx = bySig;
    }
    if (resolvedIdx === null && openTargetSlotKey) {
      const bySlot = props.shots.findIndex(
        (s) => s.kind === "pose3d" && s.slot_key === openTargetSlotKey,
      );
      if (bySlot >= 0) resolvedIdx = bySlot;
    }
    if (resolvedIdx === null) {
      // The shot was removed while loading the workbench chunk; abort safely instead of clobbering another shot
      return;
    }
  } else if (!canAppendNewPose3d.value) {
    return;
  }

  pose3dModalEditingIndex.value = resolvedIdx;
  pose3dEditingTargetSignature = openTargetSig;
  pose3dEditingTargetSlotKey = openTargetSlotKey;
  pose3dModalInitialState.value = nextInitialState;
  pose3dModalInitialView.value = nextInitialView;
  pose3dModalInitialNote.value = nextInitialNote;
  pose3dModalInitialLabel.value = nextInitialLabel;
  awaitingPose3dSave = false;
  pose3dModalOpen.value = true;
}

function closePose3dModal() {
  awaitingPose3dSave = false;
  pose3dModalOpen.value = false;
}

function onPose3dModalConfirm(payload: ColabOnePose3DConfirmPayload) {
  awaitingPose3dSave = true;
  emit("save-pose3d", {
    ...payload,
    editingTargetSignature: pose3dEditingTargetSignature,
    editingTargetSlotKey: pose3dEditingTargetSlotKey,
  });
}

function openRefPicker() {
  if (!canAddMoreRefs.value) return;
  fileInputRef.value?.click();
}

function onRefInputChange(ev: Event) {
  const input = ev.target as HTMLInputElement | null;
  const files = input?.files ? Array.from(input.files) : [];
  if (input) {
    input.value = "";
  }
  if (files.length > 0 && !props.disabled) {
    const replaceIdx = editingShotIndex.value;
    exitEditMode();
    emit("add-ref-files", files, replaceIdx);
  }
}

function hasFileDragPayload(ev: DragEvent): boolean {
  const dt = ev.dataTransfer;
  if (!dt) return false;
  if (dt.types && dt.types.length > 0) {
    return Array.from(dt.types).includes("Files");
  }
  return Boolean(dt.files && dt.files.length > 0);
}

function onDragOver(ev: DragEvent) {
  const hasFiles = hasFileDragPayload(ev);
  if (hasFiles) {
    ev.preventDefault();
    if (ev.dataTransfer) {
      ev.dataTransfer.dropEffect = canAddMoreRefs.value ? "copy" : "none";
    }
  }
  isDragging.value = Boolean(canAddMoreRefs.value && hasFiles);
}

function onDragLeave(ev: DragEvent) {
  const current = ev.currentTarget as HTMLElement | null;
  const related = ev.relatedTarget as Node | null;
  if (current && related && current.contains(related)) return;
  isDragging.value = false;
}

function onDrop(ev: DragEvent) {
  isDragging.value = false;
  if (!hasFileDragPayload(ev)) return;
  ev.preventDefault();
  if (!canAddMoreRefs.value) return;
  const files = ev.dataTransfer?.files ? Array.from(ev.dataTransfer.files) : [];
  if (files.length > 0) {
    const replaceIdx = editingShotIndex.value;
    exitEditMode();
    emit("add-ref-files", files, replaceIdx);
  }
}

function openRefPreview(slotKey: string) {
  const item = poseRefByKey.value.get(slotKey) ?? pose3dByKey.value.get(slotKey);
  if (!item?.previewUrl || item.uploading) return;
  previewRefKey.value = slotKey;
}

function closeRefPreview() {
  refPreviewTouchTracking = false;
  previewRefKey.value = null;
}

function submitTextPose() {
  if (props.disabled) return;
  const raw = textDraft.value.trim();
  if (!raw) return;

  if (editingShotIndex.value !== null && editingShotIndex.value < props.shots.length) {
    const singleLine = raw.replace(/\r?\n+/g, " ").trim();
    if (!singleLine) return;
    const resolvedView =
      textView.value === "auto"
        ? inferColabOneFashionPoseView(singleLine, "auto")
        : textView.value;
    const next = [...props.shots];
    next[editingShotIndex.value] = {
      kind: "text",
      prompt: singleLine,
      view: resolvedView,
    };
    editingShotIndex.value = null;
    textDraft.value = "";
    textView.value = "auto";
    emitShots(next);
    return;
  }

  const lines = raw
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  if (!lines.length) return;
  const remaining = COLABONE_FASHION_MAX_POSE_SHOTS - props.shots.length;
  if (remaining <= 0) return;

  const additions: ColabOneFashionPoseShot[] = lines
    .slice(0, remaining)
    .map((line) => ({
      kind: "text",
      prompt: line,
      view:
        textView.value === "auto"
          ? inferColabOneFashionPoseView(line, "auto")
          : textView.value,
    }));
  textDraft.value = "";
  textView.value = "auto";
  emitShots([...props.shots, ...additions]);
}

function applyTextChip(chip: string) {
  if (props.disabled) return;
  textDraft.value = chip;
}
</script>

<template>
  <div
    :id="studioId"
    tabindex="-1"
    class="co-comfy-field co-fashion-pose-studio"
    :class="{ 'is-disabled': disabled }"
    role="group"
    :aria-label="t('comfy.fashionPoseStudioTitle')"
    data-testid="comfy-fashion-pose-studio"
  >
    <input
      ref="fileInputRef"
      type="file"
      accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp"
      :multiple="editingShot === null"
      class="co-pose-hidden-input"
      @change="onRefInputChange"
    />

    <!-- Header + Quick Shot Packs -->
    <div class="co-pose-head">
      <div class="co-pose-head-main">
        <span class="co-pose-title">{{ t("comfy.fashionPoseStudioTitle") }}</span>
        <span
          class="co-pose-count-pill"
          :class="{ 'is-empty': shots.length === 0 }"
          data-testid="comfy-fashion-pose-count"
        >
          {{
            t("comfy.fashionPoseCountBadge", {
              count: shots.length,
              max: COLABONE_FASHION_MAX_POSE_SHOTS,
            })
          }}
        </span>
      </div>

      <div class="co-pose-pack-bar">
        <button
          v-for="pack in COLABONE_FASHION_POSE_PACKS"
          :key="pack.id"
          type="button"
          class="co-pose-pack-btn"
          :class="{ 'is-active': activePackId === pack.id }"
          :disabled="disabled"
          :data-testid="`comfy-fashion-pack-${pack.id}`"
          @click="applyPack(pack.id)"
        >
          {{ t(pack.labelKey) }}
        </button>
        <button
          v-if="shots.length > 0"
          type="button"
          class="co-pose-clear-btn"
          :disabled="disabled"
          data-testid="comfy-fashion-pose-clear"
          @click="clearAllShots"
        >
          {{ t("comfy.fashionPoseClearBtn") }}
        </button>
      </div>
    </div>

    <!-- Unified Per-Shot Queue Strip -->
    <div class="co-pose-queue-wrap">
      <div
        v-if="shots.length === 0"
        class="co-pose-queue-empty"
        role="status"
        data-testid="comfy-fashion-pose-empty"
      >
        {{ t("comfy.fashionPoseQueueEmptyHint") }}
      </div>
      <div
        v-else
        class="co-pose-queue-scroller"
        :class="{
          'is-overflowing': hasQueueOverflow,
          'is-dragging': isQueueStripDragging || isQueueThumbDragging,
        }"
      >
        <div
          class="co-pose-queue-stage"
          :class="{
            'can-scroll-left': queueScrollMetrics.canScrollLeft,
            'can-scroll-right': queueScrollMetrics.canScrollRight,
          }"
        >
          <div
            :id="queueStripDomId"
            ref="queueStripRef"
            class="co-pose-queue-strip"
            :class="{
              'is-draggable': hasQueueOverflow,
              'is-dragging': isQueueStripDragging,
            }"
            data-testid="comfy-fashion-pose-queue"
            @scroll.passive="syncQueueScrollMetrics"
            @pointerdown="onQueueStripPointerDown"
            @lostpointercapture="onQueueStripLostPointerCapture"
            @click.capture="onQueueStripClickCapture"
            @dragstart.prevent
          >
            <div
              v-for="(shot, idx) in shots"
              :key="`${shot.kind}-${idx}-${shot.kind === 'preset' ? shot.preset_id : shot.kind === 'reference' || shot.kind === 'pose3d' ? shot.slot_key : shot.prompt.slice(0, 12)}`"
              class="co-pose-shot-card"
              :class="{
                'is-editing': editingShotIndex === idx,
                'is-hero': idx === 0,
              }"
              role="button"
              tabindex="0"
              :aria-pressed="editingShotIndex === idx"
              :data-testid="`comfy-fashion-shot-${idx}`"
              @click="selectShotForEdit(idx)"
              @keydown.self.enter.prevent="selectShotForEdit(idx)"
              @keydown.self.space.prevent="selectShotForEdit(idx)"
            >
              <div class="co-pose-shot-top">
                <div class="co-pose-shot-meta">
                  <span class="co-pose-shot-num" :class="{ 'is-hero': idx === 0 }">
                    #{{ String(idx + 1).padStart(2, "0") }}
                    <template v-if="idx === 0">{{ t("comfy.fashionPoseHeroShort") }}</template>
                  </span>
                  <span class="co-pose-shot-source" :class="`is-${shot.kind}`">
                    {{ sourceLabel(shot.kind) }}
                  </span>
                  <span
                    v-if="shot.kind === 'reference' && shot.borrow_scene_lighting"
                    class="co-pose-shot-light-tag"
                    :title="t('comfy.fashionPoseBorrowLightingLabel')"
                  >
                    <PhSun :size="11" weight="bold" aria-hidden="true" />
                  </span>
                </div>
                <div class="co-pose-shot-actions">
                  <button
                    v-if="idx > 0"
                    type="button"
                    class="co-pose-mini-btn"
                    :disabled="disabled"
                    :title="t('comfy.fashionPosePromoteTitle')"
                    @click.stop="promoteShot(idx)"
                  >
                    {{ t("comfy.fashionPromoteBtn") }}
                  </button>
                  <button
                    type="button"
                    class="co-pose-mini-btn is-danger"
                    :disabled="disabled"
                    :title="t('comfy.fashionPoseRemoveShotTitle')"
                    :aria-label="`${t('comfy.fashionPoseRemoveShotTitle')} #${idx + 1}`"
                    @click.stop="removeShot(idx)"
                  >
                    <PhX :size="11" weight="bold" aria-hidden="true" />
                  </button>
                </div>
              </div>

              <button
                type="button"
                class="co-pose-shot-body"
                tabindex="-1"
                :disabled="disabled"
                @click.stop="selectShotForEdit(idx)"
              >
                <span v-if="shot.kind === 'preset' && shotSvgSpec(shot)" class="co-pose-shot-visual">
                  <svg viewBox="0 0 48 56" class="co-pose-svg co-pose-svg-sm" aria-hidden="true">
                    <rect
                      v-for="(r, ri) in shotSvgSpec(shot)!.rects || []"
                      :key="`r-${ri}`"
                      :x="r.x"
                      :y="r.y"
                      :width="r.width"
                      :height="r.height"
                      :rx="r.rx || 0"
                      :stroke-dasharray="r.dashed ? '3 2' : undefined"
                      :stroke-opacity="r.muted ? 0.35 : 1"
                    />
                    <circle
                      v-for="(c, ci) in shotSvgSpec(shot)!.circles"
                      :key="`c-${ci}`"
                      :cx="c.cx"
                      :cy="c.cy"
                      :r="c.r"
                      :stroke-dasharray="c.dashed ? '2.5 2' : undefined"
                    />
                    <path
                      v-for="(p, pi) in shotSvgSpec(shot)!.paths"
                      :key="`p-${pi}`"
                      :d="p.d"
                      :stroke-dasharray="p.dashed ? '2.5 2' : undefined"
                      :stroke-opacity="p.muted ? 0.45 : 1"
                    />
                  </svg>
                </span>
                <span v-else-if="shot.kind === 'pose3d'" class="co-pose-shot-visual is-photo is-pose3d">
                  <img
                    v-if="pose3dByKey.get(shot.slot_key)?.previewUrl"
                    :src="pose3dByKey.get(shot.slot_key)!.previewUrl"
                    :alt="shotDisplayLabel(shot, idx)"
                    class="co-pose-shot-photo-img"
                    draggable="false"
                  />
                  <PhCube v-else :size="15" weight="duotone" aria-hidden="true" />
                </span>
                <span v-else-if="shot.kind === 'reference'" class="co-pose-shot-visual is-photo">
                  <img
                    v-if="poseRefByKey.get(shot.slot_key)?.previewUrl"
                    :src="poseRefByKey.get(shot.slot_key)!.previewUrl"
                    :alt="shotDisplayLabel(shot, idx)"
                    class="co-pose-shot-photo-img"
                    draggable="false"
                  />
                  <PhImage v-else :size="15" weight="duotone" aria-hidden="true" />
                </span>
                <span v-else class="co-pose-shot-visual is-text">
                  <PhTextT :size="15" weight="bold" aria-hidden="true" />
                </span>

                <span class="co-pose-shot-copy">
                  <span class="co-pose-shot-label" :title="shotDisplayLabel(shot, idx)">
                    {{ shotDisplayLabel(shot, idx) }}
                  </span>
                  <span class="co-pose-shot-view">
                    {{ viewLabel(shotDisplayView(shot)) }}
                  </span>
                </span>
              </button>
            </div>
          </div>
        </div>

        <div
          v-if="hasQueueOverflow"
          ref="queueScrollbarTrackRef"
          class="co-pose-queue-scrollbar"
          :class="{ 'is-dragging': isQueueThumbDragging }"
          role="scrollbar"
          aria-orientation="horizontal"
          :aria-label="t('comfy.fashionPoseStudioTitle')"
          :aria-controls="queueStripDomId"
          :aria-valuenow="queueScrollMetrics.percent"
          aria-valuemin="0"
          aria-valuemax="100"
          tabindex="0"
          data-testid="comfy-fashion-pose-scrollbar"
          @pointerdown="onQueueScrollbarTrackPointerDown"
          @lostpointercapture="onQueueScrollbarLostPointerCapture"
          @keydown="onQueueScrollbarKeydown"
        >
          <div ref="queueScrollbarRailRef" class="co-pose-queue-scrollbar-rail">
            <div
              class="co-pose-queue-scrollbar-thumb"
              :class="{ 'is-dragging': isQueueThumbDragging }"
              :style="queueThumbStyle"
              data-testid="comfy-fashion-pose-scrollbar-thumb"
            />
          </div>
        </div>
      </div>

      <!-- Mode Indicator Banner -->
      <div class="co-pose-mode-banner" :class="{ 'is-editing': editingShot !== null }">
        <span class="co-pose-mode-text">
          <template v-if="editingShot !== null && editingShotIndex !== null">
            {{
              t("comfy.fashionPoseEditingBanner", {
                index: String(editingShotIndex + 1).padStart(2, "0"),
                label: shotDisplayLabel(editingShot, editingShotIndex),
              })
            }}
          </template>
          <template v-else>
            {{ t("comfy.fashionPoseAppendBanner") }}
          </template>
        </span>
        <button
          v-if="editingShot !== null"
          type="button"
          class="co-pose-exit-edit-btn"
          @click="exitEditMode"
        >
          {{ t("comfy.fashionPoseExitEditBtn") }}
        </button>
      </div>
    </div>

    <!-- Pediatric vs Adult 3D Mannequin Mismatch Alert -->
    <div
      v-if="mismatchedPose3dEntries.length > 0"
      class="co-pose-3d-mismatch-banner"
      role="alert"
      data-testid="comfy-fashion-pose3d-mismatch-banner"
    >
      <div class="co-pose-3d-mismatch-copy">
        <PhWarning :size="15" weight="fill" aria-hidden="true" />
        <span>
          {{
            t("comfy.pose3dQueueMismatchWarn", {
              count: String(mismatchedPose3dEntries.length),
              target: t(`comfy.pose3dBody_${resolvedRecommendedBodyType}`),
            })
          }}
        </span>
      </div>
      <button
        type="button"
        class="co-pose-3d-mismatch-fix-btn"
        :disabled="
          disabled ||
          pose3dSaving ||
          pose3dModalLoading ||
          !firstFixableMismatchedPose3dEntry
        "
        data-testid="comfy-fashion-pose3d-mismatch-fix-btn"
        @click="
          if (firstFixableMismatchedPose3dEntry) {
            activeTab = 'pose3d';
            openPose3dWorkbench({
              editingIdx: firstFixableMismatchedPose3dEntry.idx,
              bodyType: resolvedRecommendedBodyType,
            });
          }
        "
      >
        {{
          t("comfy.pose3dRowMismatchFixBtn", {
            target: t(`comfy.pose3dBody_${resolvedRecommendedBodyType}`),
          })
        }}
      </button>
    </div>

    <!-- 4-Tab Mode Selector -->
    <div class="co-pose-tabs" role="tablist">
      <button
        type="button"
        role="tab"
        class="co-pose-tab"
        :class="{ 'is-active': activeTab === 'library' }"
        :aria-selected="activeTab === 'library'"
        data-testid="comfy-fashion-pose-tab-library"
        @click="activeTab = 'library'"
      >
        <PhUsersThree :size="14" weight="duotone" aria-hidden="true" />
        <span>{{
          t("comfy.fashionPoseTabLibrary", {
            count: COLABONE_FASHION_POSE_PRESETS.length,
          })
        }}</span>
      </button>
      <button
        type="button"
        role="tab"
        class="co-pose-tab"
        :class="{ 'is-active': activeTab === 'pose3d' }"
        :aria-selected="activeTab === 'pose3d'"
        data-testid="comfy-fashion-pose-tab-pose3d"
        @click="activeTab = 'pose3d'"
      >
        <PhCube :size="14" weight="duotone" aria-hidden="true" />
        <span>{{ t("comfy.fashionPoseTabPose3d") }}</span>
        <span v-if="pose3dShotEntries.length > 0" class="co-pose-tab-badge">
          {{ pose3dShotEntries.length }}
        </span>
      </button>
      <button
        type="button"
        role="tab"
        class="co-pose-tab"
        :class="{ 'is-active': activeTab === 'reference' }"
        :aria-selected="activeTab === 'reference'"
        data-testid="comfy-fashion-pose-tab-reference"
        @click="activeTab = 'reference'"
      >
        <PhImage :size="14" weight="duotone" aria-hidden="true" />
        <span>{{ t("comfy.fashionPoseTabReference") }}</span>
        <span v-if="referenceShotEntries.length > 0" class="co-pose-tab-badge">
          {{ referenceShotEntries.length }}
        </span>
      </button>
      <button
        type="button"
        role="tab"
        class="co-pose-tab"
        :class="{ 'is-active': activeTab === 'text' }"
        :aria-selected="activeTab === 'text'"
        data-testid="comfy-fashion-pose-tab-text"
        @click="activeTab = 'text'"
      >
        <PhTextT :size="14" weight="duotone" aria-hidden="true" />
        <span>{{ t("comfy.fashionPoseTabText") }}</span>
        <span v-if="textShotEntries.length > 0" class="co-pose-tab-badge">
          {{ textShotEntries.length }}
        </span>
      </button>
    </div>

    <!-- Tab 1: Curated 30-Pose SVG Library -->
    <div v-if="activeTab === 'library'" class="co-pose-panel" data-testid="comfy-fashion-pose-panel-library">
      <div class="co-pose-cats" role="group" :aria-label="t('comfy.fashionPoseCategoryAria')">
        <button
          v-for="cat in COLABONE_FASHION_POSE_CATEGORIES"
          :key="cat"
          type="button"
          class="co-pose-cat-pill"
          :class="{ 'is-active': activeCategory === cat }"
          :data-testid="`comfy-fashion-pose-cat-${cat}`"
          @click="activeCategory = cat"
        >
          {{ categoryLabel(cat) }}
        </button>
      </div>

      <div class="co-pose-preset-grid">
        <button
          v-for="preset in visiblePresets"
          :key="preset.id"
          type="button"
          class="co-pose-preset-card"
          :class="{
            'is-selected': (presetQueueIndices.get(preset.id)?.length || 0) > 0,
          }"
          :disabled="
            disabled ||
            (editingShotIndex === null &&
              !(presetQueueIndices.get(preset.id)?.length || 0) &&
              shots.length >= COLABONE_FASHION_MAX_POSE_SHOTS)
          "
          :data-testid="`comfy-fashion-preset-${preset.id}`"
          @click="onPresetCardClick(preset)"
        >
          <span
            v-if="presetQueueIndices.get(preset.id)?.length"
            class="co-pose-preset-badge"
          >
            #{{ presetQueueIndices.get(preset.id)![0] }}<template v-if="presetQueueIndices.get(preset.id)!.length > 1"> +{{ presetQueueIndices.get(preset.id)!.length - 1 }}</template>
          </span>
          <svg viewBox="0 0 48 56" class="co-pose-svg co-pose-svg-lg" aria-hidden="true">
            <rect
              v-for="(r, ri) in preset.svg.rects || []"
              :key="`r-${ri}`"
              :x="r.x"
              :y="r.y"
              :width="r.width"
              :height="r.height"
              :rx="r.rx || 0"
              :stroke-dasharray="r.dashed ? '3 2' : undefined"
              :stroke-opacity="r.muted ? 0.35 : 1"
            />
            <circle
              v-for="(c, ci) in preset.svg.circles"
              :key="`c-${ci}`"
              :cx="c.cx"
              :cy="c.cy"
              :r="c.r"
              :stroke-dasharray="c.dashed ? '2.5 2' : undefined"
            />
            <path
              v-for="(p, pi) in preset.svg.paths"
              :key="`p-${pi}`"
              :d="p.d"
              :stroke-dasharray="p.dashed ? '2.5 2' : undefined"
              :stroke-opacity="p.muted ? 0.45 : 1"
            />
          </svg>
          <span class="co-pose-preset-name" :title="presetLabel(preset)">
            {{ presetLabel(preset) }}
          </span>
        </button>
      </div>
    </div>

    <!-- Tab 2: Interactive 3D Articulated Mannequin Posing -->
    <div
      v-else-if="activeTab === 'pose3d'"
      class="co-pose-panel"
      data-testid="comfy-fashion-pose-panel-pose3d"
    >
      <button
        type="button"
        class="co-pose-ref-dropzone co-pose-3d-launch-card"
        :disabled="!canAddMorePose3d"
        data-testid="comfy-fashion-pose3d-open-btn"
        @click="openPose3dWorkbench()"
      >
        <span class="co-pose-ref-drop-icon co-pose-3d-launch-icon" aria-hidden="true">
          <PhCube :size="18" weight="duotone" />
        </span>
        <span class="co-pose-ref-drop-copy">
          <strong class="co-pose-ref-drop-title">
            {{
              editingShot !== null && editingShotIndex !== null
                ? editingShot.kind === "pose3d"
                  ? t("comfy.pose3dLaunchEditTitle", {
                      index: String(editingShotIndex + 1).padStart(2, "0"),
                    })
                  : t("comfy.pose3dLaunchReplaceTitle", {
                      index: String(editingShotIndex + 1).padStart(2, "0"),
                    })
                : t("comfy.pose3dLaunchNewTitle")
            }}
          </strong>
          <span class="co-pose-ref-drop-sub">
            {{
              t("comfy.pose3dLaunchDesc", {
                count: pose3dShotEntries.length,
                max: COLABONE_FASHION_MAX_POSE_3D,
              })
            }}
          </span>
        </span>
        <span class="co-pose-ref-drop-cta" aria-hidden="true">
          <PhSpinnerGap v-if="pose3dModalLoading" :size="14" class="co-pose-spin" />
          <PhPlus v-else :size="14" weight="bold" />
        </span>
      </button>

      <!-- Quick body-proportion launchers -->
      <div class="co-pose-chips-row">
        <span class="co-pose-chips-label">{{ t("comfy.pose3dQuickStartLabel") }}</span>
        <button
          type="button"
          class="co-pose-chip-btn"
          :class="{ 'is-recommended': explicitRecommendedBodyType === 'female' }"
          :disabled="!canAppendNewPose3d"
          data-testid="comfy-fashion-pose3d-quick-female"
          @click="openPose3dWorkbench({ editingIdx: null, bodyType: 'female' })"
        >
          {{ t("comfy.pose3dBody_female") }}
        </button>
        <button
          type="button"
          class="co-pose-chip-btn"
          :class="{ 'is-recommended': explicitRecommendedBodyType === 'male' }"
          :disabled="!canAppendNewPose3d"
          data-testid="comfy-fashion-pose3d-quick-male"
          @click="openPose3dWorkbench({ editingIdx: null, bodyType: 'male' })"
        >
          {{ t("comfy.pose3dBody_male") }}
        </button>
        <button
          type="button"
          class="co-pose-chip-btn"
          :class="{ 'is-recommended': explicitRecommendedBodyType === 'child' }"
          :disabled="!canAppendNewPose3d"
          data-testid="comfy-fashion-pose3d-quick-child"
          @click="openPose3dWorkbench({ editingIdx: null, bodyType: 'child' })"
        >
          {{ t("comfy.pose3dBody_child") }}
        </button>
        <button
          type="button"
          class="co-pose-chip-btn"
          :class="{ 'is-recommended': explicitRecommendedBodyType === 'toddler' }"
          :disabled="!canAppendNewPose3d"
          data-testid="comfy-fashion-pose3d-quick-toddler"
          @click="openPose3dWorkbench({ editingIdx: null, bodyType: 'toddler' })"
        >
          {{ t("comfy.pose3dBody_toddler") }}
        </button>
      </div>

      <div
        v-if="pose3dLoadErrorView"
        class="co-pose-3d-load-err"
        role="alert"
        :data-error-kind="pose3dLoadErrorView.kind"
        data-testid="comfy-fashion-pose3d-load-error"
      >
        <div class="co-pose-3d-load-err-body">
          <div class="co-pose-3d-load-err-head">
            <PhWarning :size="14" weight="fill" aria-hidden="true" class="co-pose-3d-load-err-icon" />
            <span
              class="co-pose-3d-load-err-tag"
              data-testid="comfy-fashion-pose3d-load-error-tag"
            >
              {{ pose3dLoadErrorView.tag }}
            </span>
          </div>
          <p class="co-pose-3d-load-err-msg">
            {{ pose3dLoadErrorView.message }}
          </p>
        </div>
        <div class="co-pose-3d-load-err-actions">
          <button
            v-if="pose3dLoadErrorView.showReload && pose3dLoadErrorView.primaryAction === 'reload'"
            type="button"
            class="co-pose-3d-load-err-btn is-primary"
            :disabled="pose3dModalLoading"
            data-testid="comfy-fashion-pose3d-reload-btn"
            @click="reloadPageForPose3d"
          >
            <PhArrowsClockwise :size="13" weight="bold" aria-hidden="true" />
            <span>{{ t("comfy.pose3dLoadReloadBtn") }}</span>
          </button>
          <button
            v-if="pose3dLoadErrorView.showRetry"
            type="button"
            class="co-pose-3d-load-err-btn"
            :class="{ 'is-primary': pose3dLoadErrorView.primaryAction === 'retry' }"
            :disabled="pose3dModalLoading || disabled || pose3dSaving"
            data-testid="comfy-fashion-pose3d-retry-btn"
            @click="retryOpenPose3dWorkbench"
          >
            <PhArrowsClockwise :size="13" weight="bold" aria-hidden="true" />
            <span>{{ t("comfy.pose3dLoadRetryBtn") }}</span>
          </button>
          <button
            v-if="pose3dLoadErrorView.showReload && pose3dLoadErrorView.primaryAction !== 'reload'"
            type="button"
            class="co-pose-3d-load-err-btn"
            :disabled="pose3dModalLoading"
            data-testid="comfy-fashion-pose3d-reload-btn"
            @click="reloadPageForPose3d"
          >
            <span>{{ t("comfy.pose3dLoadReloadBtn") }}</span>
          </button>
        </div>
      </div>

      <!-- Posed 3D shots list -->
      <div v-if="pose3dShotEntries.length > 0" class="co-pose-ref-list">
        <div
          v-for="{ shot, idx } in pose3dShotEntries"
          :key="`${shot.slot_key}-${idx}`"
          class="co-pose-ref-row"
          :class="{ 'is-editing': editingShotIndex === idx }"
          :data-testid="`comfy-fashion-pose3d-row-${shot.slot_key}`"
        >
          <button
            type="button"
            class="co-pose-ref-thumb-btn"
            :disabled="!pose3dByKey.get(shot.slot_key)?.previewUrl"
            :title="t('comfy.fashionPreviewClickHint')"
            @click="openRefPreview(shot.slot_key)"
          >
            <img
              v-if="pose3dByKey.get(shot.slot_key)?.previewUrl"
              :src="pose3dByKey.get(shot.slot_key)!.previewUrl"
              :alt="shotDisplayLabel(shot, idx)"
              class="co-pose-ref-thumb-img"
              draggable="false"
            />
            <PhCube v-else :size="18" weight="duotone" aria-hidden="true" />
            <span
              v-if="pose3dByKey.get(shot.slot_key)?.previewUrl"
              class="co-pose-ref-zoom"
              aria-hidden="true"
            >
              <PhMagnifyingGlassPlus :size="12" weight="bold" />
            </span>
          </button>

          <div class="co-pose-ref-fields">
            <div class="co-pose-ref-row-head">
              <div class="co-pose-ref-name-wrap">
                <span class="co-pose-shot-num">#{{ String(idx + 1).padStart(2, "0") }}</span>
                <span class="co-pose-ref-filename" :title="shotDisplayLabel(shot, idx)">
                  {{ shotDisplayLabel(shot, idx) }}
                </span>
              </div>
              <div class="co-pose-3d-row-actions">
                <button
                  v-if="isPose3dShotBodyMismatch(shot)"
                  type="button"
                  class="co-pose-mini-btn co-pose-3d-mismatch-row-btn"
                  :disabled="
                    disabled ||
                    pose3dSaving ||
                    pose3dModalLoading ||
                    Boolean(pose3dByKey.get(shot.slot_key)?.uploading)
                  "
                  :data-testid="`comfy-fashion-pose3d-fix-body-${shot.slot_key}`"
                  @click="
                    openPose3dWorkbench({
                      editingIdx: idx,
                      bodyType: resolvedRecommendedBodyType,
                    })
                  "
                >
                  <PhWarning :size="11" weight="fill" aria-hidden="true" />
                  <span>
                    {{
                      t("comfy.pose3dRowMismatchFixBtn", {
                        target: t(`comfy.pose3dBody_${resolvedRecommendedBodyType}`),
                      })
                    }}
                  </span>
                </button>
                <button
                  type="button"
                  class="co-pose-mini-btn co-pose-3d-repose-btn"
                  :disabled="
                    disabled ||
                    pose3dSaving ||
                    pose3dModalLoading ||
                    Boolean(pose3dByKey.get(shot.slot_key)?.uploading)
                  "
                  :data-testid="`comfy-fashion-pose3d-repose-${shot.slot_key}`"
                  @click="openPose3dWorkbench({ editingIdx: idx })"
                >
                  <PhPencilSimple :size="11" weight="bold" aria-hidden="true" />
                  <span>{{ t("comfy.pose3dReposeBtn") }}</span>
                </button>
                <button
                  type="button"
                  class="co-pose-mini-btn is-danger"
                  :disabled="disabled"
                  :title="t('comfy.fashionRemovePhotoTitle')"
                  @click="removeShot(idx)"
                >
                  <PhX :size="12" weight="bold" aria-hidden="true" />
                </button>
              </div>
            </div>

            <div class="co-pose-ref-controls">
              <ASelect
                :value="shot.view"
                size="small"
                class="co-pose-ref-view-select"
                :disabled="disabled"
                :dropdown-match-select-width="false"
                @update:value="
                  (val) =>
                    typeof val === 'string' &&
                    updatePose3dShot(idx, {
                      view: val as ColabOneFashionPoseShotView,
                    })
                "
              >
                <ASelectOption
                  v-for="opt in viewOptions"
                  :key="opt.id"
                  :value="opt.id"
                >
                  {{ opt.label }}
                </ASelectOption>
              </ASelect>

              <input
                type="text"
                class="co-pose-ref-note-input"
                maxlength="500"
                :value="shot.note"
                :disabled="disabled"
                :placeholder="t('comfy.pose3dShotNotePlaceholder')"
                @input="
                  (ev) =>
                    updatePose3dShot(idx, {
                      note: (ev.target as HTMLInputElement).value,
                    })
                "
                @blur="
                  (ev) => {
                    const trimmed = (ev.target as HTMLInputElement).value.trim();
                    if (trimmed !== shot.note) {
                      updatePose3dShot(idx, { note: trimmed });
                    }
                  }
                "
              />
            </div>
          </div>
        </div>
      </div>

      <p class="co-pose-ref-foot-hint">
        {{ t("comfy.pose3dStudioFootHint") }}
      </p>
    </div>

    <!-- Tab 3: Pose Reference Photos -->
    <div
      v-else-if="activeTab === 'reference'"
      class="co-pose-panel"
      :class="{ 'is-dragover': isDragging }"
      data-testid="comfy-fashion-pose-panel-reference"
      @dragover="onDragOver"
      @dragleave="onDragLeave"
      @drop="onDrop"
    >
      <button
        type="button"
        class="co-pose-ref-dropzone"
        :disabled="!canAddMoreRefs"
        data-testid="comfy-fashion-pose-ref-upload"
        @click="openRefPicker"
      >
        <span class="co-pose-ref-drop-icon" aria-hidden="true">
          <PhUploadSimple :size="17" weight="duotone" />
        </span>
        <span class="co-pose-ref-drop-copy">
          <strong class="co-pose-ref-drop-title">
            {{
              editingShot !== null && editingShotIndex !== null
                ? t("comfy.fashionPoseRefReplaceTitle", {
                    index: String(editingShotIndex + 1).padStart(2, "0"),
                  })
                : t("comfy.fashionPoseRefUploadTitle")
            }}
          </strong>
          <span class="co-pose-ref-drop-sub">
            {{
              t("comfy.fashionPoseRefUploadDesc", {
                count: poseRefItems.length,
                max: COLABONE_FASHION_MAX_POSE_REFS,
              })
            }}
          </span>
        </span>
        <span class="co-pose-ref-drop-cta" aria-hidden="true">
          <PhPlus :size="14" weight="bold" />
        </span>
      </button>

      <!-- Uploading placeholders -->
      <div v-if="uploadingRefItems.length > 0" class="co-pose-ref-uploading">
        <div
          v-for="up in uploadingRefItems"
          :key="up.key"
          class="co-pose-ref-uploading-row"
          role="status"
        >
          <PhSpinnerGap :size="14" class="co-pose-spin" aria-hidden="true" />
          <span class="co-pose-ref-uploading-name">{{ up.filename }}</span>
        </div>
      </div>

      <!-- Uploaded pose reference shot controls -->
      <div v-if="referenceShotEntries.length > 0" class="co-pose-ref-list">
        <div
          v-for="{ shot, idx } in referenceShotEntries"
          :key="`${shot.slot_key}-${idx}`"
          class="co-pose-ref-row"
          :class="{ 'is-editing': editingShotIndex === idx }"
          :data-testid="`comfy-fashion-pose-ref-row-${shot.slot_key}`"
        >
          <button
            type="button"
            class="co-pose-ref-thumb-btn"
            :disabled="!poseRefByKey.get(shot.slot_key)?.previewUrl"
            :title="t('comfy.fashionPreviewClickHint')"
            @click="openRefPreview(shot.slot_key)"
          >
            <img
              v-if="poseRefByKey.get(shot.slot_key)?.previewUrl"
              :src="poseRefByKey.get(shot.slot_key)!.previewUrl"
              :alt="shotDisplayLabel(shot, idx)"
              class="co-pose-ref-thumb-img"
              draggable="false"
            />
            <PhImage v-else :size="18" weight="duotone" aria-hidden="true" />
            <span
              v-if="poseRefByKey.get(shot.slot_key)?.previewUrl"
              class="co-pose-ref-zoom"
              aria-hidden="true"
            >
              <PhMagnifyingGlassPlus :size="12" weight="bold" />
            </span>
          </button>

          <div class="co-pose-ref-fields">
            <div class="co-pose-ref-row-head">
              <div class="co-pose-ref-name-wrap">
                <span class="co-pose-shot-num">#{{ String(idx + 1).padStart(2, "0") }}</span>
                <span
                  class="co-pose-ref-filename"
                  :title="poseRefByKey.get(shot.slot_key)?.filename || shot.slot_key"
                >
                  {{ poseRefByKey.get(shot.slot_key)?.filename || shot.slot_key }}
                </span>
              </div>
              <button
                type="button"
                class="co-pose-mini-btn is-danger"
                :disabled="disabled"
                :title="t('comfy.fashionRemovePhotoTitle')"
                @click="removeShot(idx)"
              >
                <PhX :size="12" weight="bold" aria-hidden="true" />
              </button>
            </div>

            <div class="co-pose-ref-controls">
              <ASelect
                :value="shot.view"
                size="small"
                class="co-pose-ref-view-select"
                :disabled="disabled"
                :dropdown-match-select-width="false"
                @update:value="
                  (val) =>
                    typeof val === 'string' &&
                    updateReferenceShot(idx, {
                      view: val as ColabOneFashionPoseShotView,
                    })
                "
              >
                <ASelectOption
                  v-for="opt in viewOptions"
                  :key="opt.id"
                  :value="opt.id"
                >
                  {{ opt.label }}
                </ASelectOption>
              </ASelect>

              <input
                type="text"
                class="co-pose-ref-note-input"
                maxlength="500"
                :value="shot.note"
                :disabled="disabled"
                :placeholder="t('comfy.fashionPoseRefNotePlaceholder')"
                @input="
                  (ev) =>
                    updateReferenceShot(idx, {
                      note: (ev.target as HTMLInputElement).value,
                    })
                "
                @blur="
                  (ev) => {
                    const trimmed = (ev.target as HTMLInputElement).value.trim();
                    if (trimmed !== shot.note) {
                      updateReferenceShot(idx, { note: trimmed });
                    }
                  }
                "
              />
            </div>

            <label class="co-pose-ref-light-toggle">
              <ASwitch
                size="small"
                :checked="shot.borrow_scene_lighting"
                :disabled="disabled"
                @update:checked="
                  (checked) =>
                    updateReferenceShot(idx, {
                      borrow_scene_lighting: Boolean(checked),
                    })
                "
              />
              <span class="co-pose-ref-light-label">
                {{ t("comfy.fashionPoseBorrowLightingLabel") }}
              </span>
            </label>
          </div>
        </div>
      </div>

      <p class="co-pose-ref-foot-hint">
        {{ t("comfy.fashionPoseRefIsolationHint") }}
      </p>
    </div>

    <!-- Tab 3: Text Pose Description -->
    <div v-else class="co-pose-panel" data-testid="comfy-fashion-pose-panel-text">
      <div class="co-pose-text-composer">
        <textarea
          v-model="textDraft"
          rows="3"
          maxlength="2000"
          class="co-pose-textarea"
          :disabled="disabled"
          :placeholder="t('comfy.fashionPoseTextPlaceholder')"
          data-testid="comfy-fashion-pose-textarea"
          @keydown.ctrl.enter.prevent="submitTextPose"
          @keydown.meta.enter.prevent="submitTextPose"
        />
        <div class="co-pose-text-side">
          <ASelect
            :value="textView"
            size="small"
            class="co-pose-text-view-select"
            :disabled="disabled"
            @update:value="
              (val) => {
                if (typeof val === 'string') {
                  textView = val as ColabOneFashionPoseShotView;
                }
              }
            "
          >
            <ASelectOption
              v-for="opt in viewOptions"
              :key="opt.id"
              :value="opt.id"
            >
              {{ opt.label }}
            </ASelectOption>
          </ASelect>
          <button
            type="button"
            class="co-pose-text-submit"
            :disabled="disabled || !textDraft.trim() || !canAddMoreShots"
            data-testid="comfy-fashion-pose-text-submit"
            @click="submitTextPose"
          >
            {{
              editingShot !== null && editingShotIndex !== null
                ? t("comfy.fashionPoseTextReplaceBtn", {
                    index: String(editingShotIndex + 1).padStart(2, "0"),
                  })
                : t("comfy.fashionPoseTextAddBtn")
            }}
          </button>
        </div>
      </div>

      <div class="co-pose-chips-shell">
        <div class="co-pose-chips-toolbar">
          <span class="co-pose-chips-label">{{
            t("comfy.fashionPoseChipsLabel")
          }}</span>
          <div class="co-pose-chips-cats">
            <button
              v-for="cat in poseChipCategoryOptions"
              :key="cat.id"
              type="button"
              class="co-pose-chip-cat-btn"
              :class="{ 'is-active': poseChipCategory === cat.id }"
              :disabled="disabled"
              @click="selectPoseChipCategory(cat.id)"
            >
              {{ t(cat.labelKey) }}
            </button>
          </div>
          <div class="co-pose-chips-actions">
            <button
              type="button"
              class="co-pose-chip-tool-btn"
              :disabled="disabled"
              data-testid="fashion-pose-shuffle-chips-btn"
              @click="shuffleOfflinePoseChips"
            >
              <PhShuffle :size="12" aria-hidden="true" />
              <span>{{ t("comfy.fashionPromptShuffleBtn") }}</span>
            </button>
            <button
              type="button"
              v-if="allowAiPrompts"
              class="co-pose-chip-tool-btn is-ai"
              :disabled="disabled || aiPoseChipsLoading"
              data-testid="fashion-pose-ai-chips-btn"
              @click="refreshAIPoseChips"
            >
              <PhSpinnerGap
                v-if="aiPoseChipsLoading"
                :size="12"
                class="co-spin"
                aria-hidden="true"
              />
              <PhSparkle v-else :size="12" weight="fill" aria-hidden="true" />
              <span>{{ t("comfy.fashionPromptAiRefreshBtn") }}</span>
            </button>
          </div>
        </div>
        <p v-if="aiPoseChipsError" class="co-pose-chips-error">
          {{ aiPoseChipsError }}
        </p>
        <div class="co-pose-chips-row">
          <button
            v-for="(chip, ci) in textInspirationChips"
            :key="ci"
            type="button"
            class="co-pose-chip-btn"
            :disabled="disabled"
            @click="applyTextChip(chip)"
          >
            {{ chip }}
          </button>
        </div>
      </div>

      <div v-if="textShotEntries.length > 0" class="co-pose-text-list">
        <div
          v-for="{ shot, idx } in textShotEntries"
          :key="`txt-${idx}`"
          class="co-pose-text-item"
          :class="{ 'is-editing': editingShotIndex === idx }"
        >
          <span class="co-pose-shot-num">#{{ String(idx + 1).padStart(2, "0") }}</span>
          <span class="co-pose-text-item-body" :title="shot.prompt">{{ shot.prompt }}</span>
          <span class="co-pose-text-item-view">{{ viewLabel(shot.view) }}</span>
          <button
            type="button"
            class="co-pose-mini-btn"
            :disabled="disabled"
            @click="selectShotForEdit(idx)"
          >
            {{ t("comfy.fashionPoseEditBtn") }}
          </button>
          <button
            type="button"
            class="co-pose-mini-btn is-danger"
            :disabled="disabled"
            :aria-label="`${t('comfy.fashionPoseRemoveShotTitle')} #${idx + 1}`"
            @click="removeShot(idx)"
          >
            <PhX :size="11" weight="bold" aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>

    <!-- Full-Size Pose Reference Lightbox -->
    <AModal
      :open="!!previewEntry"
      :footer="null"
      :width="680"
      centered
      :z-index="1060"
      :title="t('comfy.fashionPoseRefPreviewTitle')"
      @cancel="closeRefPreview"
    >
      <div
        v-if="previewEntry"
        class="co-pose-preview-modal"
        data-testid="pose-ref-preview-modal"
      >
        <div class="co-pose-preview-meta">
          <ATag v-if="previewEntry.shotIdx >= 0" color="blue" :bordered="false">
            #{{ String(previewEntry.shotIdx + 1).padStart(2, "0") }}
          </ATag>
          <span class="co-pose-preview-filename" :title="previewEntry.displayLabel">
            {{ previewEntry.displayLabel }}
          </span>
          <span
            v-if="canSwitchRefPreview"
            class="co-pose-preview-counter"
            data-testid="pose-ref-preview-counter"
          >
            {{
              t("outputGallery.counter", {
                current: previewEntry.navIdx + 1,
                total: previewEntry.total,
              })
            }}
          </span>
        </div>
        <div
          class="co-pose-preview-stage"
          :class="{ 'has-nav': canSwitchRefPreview }"
          @touchstart.passive="onRefPreviewTouchStart"
          @touchend.passive="onRefPreviewTouchEnd"
          @touchcancel.passive="onRefPreviewTouchCancel"
        >
          <button
            v-if="canSwitchRefPreview"
            type="button"
            class="co-pose-preview-nav is-prev"
            :title="t('outputGallery.prevItem')"
            :aria-label="t('outputGallery.prevItem')"
            data-testid="pose-ref-preview-prev"
            @click="stepRefPreview(-1)"
          >
            <PhCaretLeft :size="20" weight="bold" aria-hidden="true" />
          </button>
          <img
            :src="previewEntry.item.previewUrl"
            :alt="previewEntry.displayLabel"
            draggable="false"
            class="co-pose-preview-full-img"
            data-testid="pose-ref-preview-img"
          />
          <button
            v-if="canSwitchRefPreview"
            type="button"
            class="co-pose-preview-nav is-next"
            :title="t('outputGallery.nextItem')"
            :aria-label="t('outputGallery.nextItem')"
            data-testid="pose-ref-preview-next"
            @click="stepRefPreview(1)"
          >
            <PhCaretRight :size="20" weight="bold" aria-hidden="true" />
          </button>
        </div>
        <div
          v-if="canSwitchRefPreview"
          ref="refPreviewThumbsRef"
          class="co-pose-preview-thumbs"
          :aria-label="t('comfy.fashionPoseRefPreviewTitle')"
          data-testid="pose-ref-preview-thumbs"
        >
          <button
            v-for="(entry, tIdx) in previewableRefEntries"
            :key="entry.item.key"
            type="button"
            class="co-pose-preview-thumb-btn"
            :class="{ 'is-active': entry.item.key === previewEntry.item.key }"
            :aria-label="`#${entry.shotIdx >= 0 ? entry.shotIdx + 1 : tIdx + 1}: ${entry.displayLabel}`"
            :aria-current="entry.item.key === previewEntry.item.key ? 'true' : undefined"
            :title="entry.displayLabel"
            :data-testid="`pose-ref-preview-thumb-${entry.item.key}`"
            @click="selectRefPreviewKey(entry.item.key)"
          >
            <img
              :src="entry.item.previewUrl"
              :alt="entry.displayLabel"
              draggable="false"
              class="co-pose-preview-thumb-img"
            />
            <span class="co-pose-preview-thumb-num">
              #{{
                String(
                  entry.shotIdx >= 0 ? entry.shotIdx + 1 : tIdx + 1,
                ).padStart(2, "0")
              }}
            </span>
          </button>
        </div>
      </div>
    </AModal>

    <!-- Lazy-Loaded 3D Articulated Mannequin Workbench Modal (stays mounted once loaded for clean focus restoration) -->
    <component
      :is="loadedPose3DModal"
      v-if="loadedPose3DModal"
      :open="pose3dModalOpen"
      :initial-state="pose3dModalInitialState"
      :initial-view="pose3dModalInitialView"
      :initial-note="pose3dModalInitialNote"
      :initial-label="pose3dModalInitialLabel"
      :editing-index="pose3dModalEditingIndex"
      :aspect-preset="aspectPreset"
      :recommended-body-type="explicitRecommendedBodyType"
      :model-audience="modelAudience"
      :saving="pose3dSaving"
      @close="closePose3dModal"
      @confirm="onPose3dModalConfirm"
    />
  </div>
</template>

<style scoped>
.co-fashion-pose-studio {
  container-type: inline-size;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border-radius: var(--co-radius-md, 12px);
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  outline: none;
}

.co-fashion-pose-studio:focus-visible {
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-pose-hidden-input {
  display: none;
}

.co-pose-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-pose-head-main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.co-pose-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
}

.co-pose-count-pill {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 8px;
  border-radius: 9999px;
  font-variant-numeric: tabular-nums;
  color: var(--co-accent-strong);
  background: var(--co-selected);
  border: 1px solid color-mix(in srgb, var(--co-accent) 28%, transparent);
}

.co-pose-count-pill.is-empty {
  color: var(--co-danger, #dc2626);
  background: color-mix(in srgb, var(--co-danger, #dc2626) 10%, transparent);
  border-color: color-mix(in srgb, var(--co-danger, #dc2626) 30%, transparent);
}

.co-pose-pack-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.co-pose-pack-btn {
  font-size: 12px;
  line-height: 1.3;
  padding: 3px 9px;
  border-radius: 7px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  cursor: pointer;
  transition:
    border-color 140ms ease,
    background-color 140ms ease,
    color 140ms ease;
}

.co-pose-pack-btn:hover:not(:disabled) {
  border-color: var(--co-accent);
  color: var(--co-accent-strong);
}

.co-pose-pack-btn.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-weight: 600;
}

.co-pose-pack-btn:disabled,
.co-pose-clear-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.co-pose-clear-btn {
  font-size: 12px;
  padding: 3px 6px;
  border: none;
  background: transparent;
  color: var(--co-muted);
  cursor: pointer;
}

.co-pose-clear-btn:hover:not(:disabled) {
  color: var(--co-danger, #dc2626);
}

/* Shot Queue Strip */
.co-pose-queue-wrap {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex-shrink: 0;
  min-width: 0;
  max-width: 100%;
}

.co-pose-queue-empty {
  padding: 14px 12px;
  border-radius: var(--co-radius, 10px);
  border: 1.5px dashed var(--co-input-border);
  background: var(--co-surface);
  color: var(--co-muted);
  font-size: 12px;
  text-align: center;
}

.co-pose-queue-scroller {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex-shrink: 0;
  min-width: 0;
  max-width: 100%;
}

.co-pose-queue-stage {
  position: relative;
  flex-shrink: 0;
  min-width: 0;
  max-width: 100%;
}

.co-pose-queue-stage::before,
.co-pose-queue-stage::after {
  content: "";
  position: absolute;
  top: 0;
  bottom: 0;
  width: 18px;
  pointer-events: none;
  z-index: 2;
  opacity: 0;
  transition: opacity 150ms ease;
}

.co-pose-queue-stage::before {
  left: 0;
  background: linear-gradient(90deg, var(--co-subtle) 0%, transparent 100%);
}

.co-pose-queue-stage::after {
  right: 0;
  background: linear-gradient(270deg, var(--co-subtle) 0%, transparent 100%);
}

.co-pose-queue-stage.can-scroll-left::before,
.co-pose-queue-stage.can-scroll-right::after {
  opacity: 1;
}

.co-pose-queue-strip {
  display: flex;
  align-items: stretch;
  gap: 8px;
  flex-shrink: 0;
  min-width: 0;
  max-width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 2px;
  scrollbar-width: none;
  -ms-overflow-style: none;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior-x: contain;
  touch-action: pan-x pan-y;
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
}

.co-pose-queue-strip::-webkit-scrollbar {
  display: none;
  width: 0;
  height: 0;
}

@media (hover: hover) and (pointer: fine) {
  .co-pose-queue-strip.is-draggable,
  .co-pose-queue-strip.is-draggable .co-pose-shot-card,
  .co-pose-queue-strip.is-draggable .co-pose-shot-body {
    cursor: grab;
  }

  .co-pose-queue-strip.is-dragging,
  .co-pose-queue-strip.is-dragging .co-pose-shot-card,
  .co-pose-queue-strip.is-dragging .co-pose-shot-body {
    cursor: grabbing;
  }
}

.co-pose-queue-scrollbar {
  position: relative;
  width: 100%;
  padding: 5px 0 2px;
  cursor: pointer;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
  outline: none;
}

.co-pose-queue-scrollbar-rail {
  position: relative;
  width: 100%;
  height: 8px;
  border-radius: 9999px;
  background: var(--co-scrollbar-rail, rgba(15, 23, 42, 0.09));
  overflow: hidden;
  transition:
    background-color 140ms ease,
    box-shadow 140ms ease;
}

.co-pose-queue-scrollbar:hover .co-pose-queue-scrollbar-rail,
.co-pose-queue-scrollbar.is-dragging .co-pose-queue-scrollbar-rail {
  background: var(--co-scrollbar-rail-hover, rgba(15, 23, 42, 0.14));
}

.co-pose-queue-scrollbar:focus-visible .co-pose-queue-scrollbar-rail {
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-pose-queue-scrollbar-thumb {
  position: absolute;
  top: 0;
  left: 0;
  height: 100%;
  border-radius: 9999px;
  background: var(--co-scrollbar-thumb, rgba(100, 116, 139, 0.56));
  cursor: grab;
  will-change: transform;
  transition: background-color 140ms ease;
}

.co-pose-queue-scrollbar:hover .co-pose-queue-scrollbar-thumb {
  background: var(--co-scrollbar-thumb-hover, rgba(71, 85, 105, 0.78));
}

.co-pose-queue-scrollbar-thumb.is-dragging,
.co-pose-queue-scrollbar.is-dragging .co-pose-queue-scrollbar-thumb {
  cursor: grabbing;
  background: var(--co-scrollbar-thumb-active, rgba(51, 65, 85, 0.9));
}

.co-pose-shot-card {
  width: 164px;
  min-height: max-content;
  box-sizing: border-box;
  flex-shrink: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 6px;
  padding: 8px;
  border-radius: var(--co-radius, 10px);
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  cursor: pointer;
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
  transition:
    border-color 150ms ease,
    box-shadow 150ms ease,
    background-color 150ms ease;
}

.co-pose-shot-card:hover {
  border-color: color-mix(in srgb, var(--co-accent) 60%, var(--co-border));
}

.co-pose-shot-card.is-editing {
  border-color: var(--co-accent);
  background: var(--co-selected);
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-pose-shot-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  flex-shrink: 0;
  min-width: 0;
}

.co-pose-shot-meta {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
}

.co-pose-shot-num {
  font-size: 11px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--co-muted);
  white-space: nowrap;
  flex-shrink: 0;
}

.co-pose-shot-num.is-hero {
  color: var(--co-accent-strong);
}

.co-pose-shot-source {
  font-size: 10.5px;
  padding: 0 5px;
  border-radius: 5px;
  background: var(--co-track);
  color: var(--co-muted);
  white-space: nowrap;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-pose-shot-source.is-reference {
  color: var(--co-accent-strong);
  background: var(--co-selected);
}

.co-pose-shot-light-tag {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  color: var(--co-warning, #d97706);
}

.co-pose-shot-actions {
  display: flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}

.co-pose-mini-btn {
  border: none;
  background: transparent;
  color: var(--co-muted);
  font-size: 11px;
  line-height: 1;
  padding: 3px 4px;
  border-radius: 5px;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.co-pose-mini-btn:hover:not(:disabled) {
  background: var(--co-track);
  color: var(--co-accent-strong);
}

.co-pose-mini-btn.is-danger:hover:not(:disabled) {
  color: var(--co-danger, #dc2626);
}

.co-pose-shot-body {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-shrink: 0;
  width: 100%;
  min-width: 0;
  margin: 0;
  padding: 0;
  border: none;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  appearance: none;
  outline: none;
}

.co-pose-shot-body:disabled {
  cursor: not-allowed;
}

.co-pose-shot-visual {
  width: 28px;
  height: 34px;
  border-radius: 6px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
  color: var(--co-accent);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  overflow: hidden;
  pointer-events: none;
  user-select: none;
  -webkit-user-select: none;
  -webkit-user-drag: none;
}

.co-pose-shot-visual.is-text {
  color: var(--co-text);
}

.co-pose-shot-photo-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  pointer-events: none;
  -webkit-user-drag: none;
  -webkit-touch-callout: none;
}

.co-pose-shot-copy {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
  flex: 1;
  overflow: hidden;
}

.co-pose-shot-label {
  display: block;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.35;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-pose-shot-view {
  display: block;
  font-size: 11px;
  line-height: 1.3;
  color: var(--co-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-pose-mode-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  font-size: 12px;
  color: var(--co-muted);
}

.co-pose-mode-banner.is-editing {
  border-color: color-mix(in srgb, var(--co-accent) 45%, var(--co-border));
  background: var(--co-selected);
  color: var(--co-text);
}

.co-pose-mode-text {
  line-height: 1.45;
  min-width: 0;
  flex: 1 1 auto;
  overflow-wrap: anywhere;
}

.co-pose-exit-edit-btn {
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 500;
  padding: 3px 9px;
  border-radius: 6px;
  border: 1px solid var(--co-accent);
  background: var(--co-accent);
  color: #fff;
  cursor: pointer;
}

/* 3 Tabs */
.co-pose-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  box-shadow: inset 0 -1px 0 var(--co-border);
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.co-pose-tabs::-webkit-scrollbar {
  display: none;
}

.co-pose-tab {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 7px 11px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--co-muted);
  border: none;
  border-bottom: 2px solid transparent;
  background: transparent;
  cursor: pointer;
  margin-bottom: 0;
  white-space: nowrap;
  flex-shrink: 0;
  transition:
    color 140ms ease,
    border-color 140ms ease;
}

.co-pose-tab:hover {
  color: var(--co-text);
}

.co-pose-tab.is-active {
  color: var(--co-accent-strong);
  border-bottom-color: var(--co-accent);
  font-weight: 600;
}

.co-pose-tab-badge {
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  padding: 0 5px;
  border-radius: 9999px;
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

/* Panels */
.co-pose-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-pose-panel.is-dragover .co-pose-ref-dropzone {
  border-color: var(--co-accent);
  background: var(--co-selected);
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-pose-cats {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-pose-cat-pill {
  font-size: 12px;
  padding: 3px 9px;
  border-radius: 9999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-muted);
  cursor: pointer;
  transition:
    border-color 140ms ease,
    background-color 140ms ease,
    color 140ms ease;
}

.co-pose-cat-pill:hover {
  color: var(--co-text);
  border-color: color-mix(in srgb, var(--co-accent) 50%, var(--co-border));
}

.co-pose-cat-pill.is-active {
  background: var(--co-accent);
  border-color: var(--co-accent);
  color: #fff;
  font-weight: 500;
}

.co-pose-preset-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  align-content: start;
  grid-auto-rows: max-content;
  gap: 8px;
  max-height: 256px;
  overflow-y: auto;
  padding-right: 2px;
}

@container (max-width: 480px) {
  .co-pose-preset-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@container (max-width: 340px) {
  .co-pose-preset-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.co-pose-preset-card {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 5px;
  width: 100%;
  min-width: 0;
  overflow: hidden;
  padding: 9px 6px 8px;
  border-radius: var(--co-radius, 10px);
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  cursor: pointer;
  transition:
    border-color 140ms ease,
    background-color 140ms ease,
    transform 120ms ease;
}

.co-pose-preset-card:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--co-accent) 65%, var(--co-border));
}

.co-pose-preset-card.is-selected {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-pose-preset-card:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.co-pose-preset-badge {
  position: absolute;
  top: 5px;
  right: 5px;
  font-size: 10.5px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  padding: 0 5px;
  border-radius: 9999px;
  background: var(--co-accent);
  color: #fff;
}

.co-pose-svg {
  stroke: currentColor;
  fill: none;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
  display: block;
  flex-shrink: 0;
}

.co-pose-svg-sm {
  width: 22px;
  height: 26px;
}

.co-pose-svg-lg {
  width: 38px;
  height: 46px;
}

.co-pose-preset-name {
  font-size: 12px;
  font-weight: 500;
  line-height: 1.25;
  text-align: center;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* Tab 2: Pose Reference */
.co-pose-ref-dropzone {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 12px;
  border-radius: var(--co-radius, 10px);
  border: 1.5px dashed var(--co-input-border);
  background: var(--co-surface);
  color: var(--co-text);
  text-align: left;
  cursor: pointer;
  transition:
    border-color 140ms ease,
    background-color 140ms ease;
}

.co-pose-ref-dropzone:hover:not(:disabled) {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-pose-ref-dropzone:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.co-pose-ref-drop-icon {
  width: 34px;
  height: 34px;
  border-radius: 9px;
  background: var(--co-selected);
  color: var(--co-accent);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.co-pose-ref-drop-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-pose-ref-drop-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-pose-ref-drop-sub {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-pose-ref-drop-cta {
  width: 26px;
  height: 26px;
  border-radius: 7px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
  color: var(--co-accent);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.co-pose-ref-uploading {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.co-pose-ref-uploading-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  border-radius: 8px;
  background: var(--co-surface);
  border: 1px solid var(--co-border);
  font-size: 12px;
  color: var(--co-muted);
  min-width: 0;
}

.co-pose-ref-uploading-name {
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-pose-spin {
  animation: co-pose-spin-kf var(--co-spin-duration, 4s) linear infinite;
}

@keyframes co-pose-spin-kf {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

.co-pose-ref-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-pose-ref-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 9px;
  border-radius: var(--co-radius, 10px);
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-pose-ref-row.is-editing {
  border-color: var(--co-accent);
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-pose-ref-thumb-btn {
  position: relative;
  width: 58px;
  height: 76px;
  padding: 0;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-track);
  color: var(--co-muted);
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  cursor: zoom-in;
}

.co-pose-ref-thumb-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.co-pose-ref-zoom {
  position: absolute;
  right: 4px;
  bottom: 4px;
  width: 20px;
  height: 20px;
  border-radius: 5px;
  background: color-mix(in srgb, var(--co-surface) 88%, transparent);
  color: var(--co-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  opacity: 0;
  transition: opacity 140ms ease;
}

.co-pose-ref-thumb-btn:hover .co-pose-ref-zoom {
  opacity: 1;
}

.co-pose-ref-fields {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-pose-ref-row-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.co-pose-ref-name-wrap {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.co-pose-ref-filename {
  font-size: 12px;
  font-weight: 500;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-pose-ref-controls {
  display: flex;
  align-items: center;
  gap: 6px;
}

.co-pose-ref-view-select {
  width: 104px;
  flex-shrink: 0;
}

.co-pose-ref-note-input {
  flex: 1;
  min-width: 0;
  height: 24px;
  padding: 2px 8px;
  font-size: 12px;
  border-radius: 6px;
  border: 1px solid var(--co-input-border);
  background: var(--co-subtle);
  color: var(--co-text);
}

.co-pose-ref-note-input:focus {
  outline: none;
  border-color: var(--co-accent);
  background: var(--co-surface);
}

.co-pose-ref-light-toggle {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  cursor: pointer;
  width: fit-content;
}

.co-pose-ref-light-label {
  font-size: 12px;
  color: var(--co-muted);
}

.co-pose-ref-foot-hint {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--co-muted);
}

/* Tab 3: Text Pose */
.co-pose-text-composer {
  display: flex;
  gap: 8px;
  align-items: stretch;
}

.co-pose-textarea {
  flex: 1;
  min-width: 0;
  padding: 8px 10px;
  font-size: 12.5px;
  line-height: 1.5;
  border-radius: var(--co-radius, 10px);
  border: 1px solid var(--co-input-border);
  background: var(--co-surface);
  color: var(--co-text);
  resize: vertical;
  font-family: inherit;
}

.co-pose-textarea:focus {
  outline: none;
  border-color: var(--co-accent);
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-pose-text-side {
  width: 112px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-pose-text-view-select {
  width: 100%;
}

.co-pose-text-submit {
  flex: 1;
  min-height: 32px;
  border: none;
  border-radius: 8px;
  background: var(--co-accent);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  padding: 6px 8px;
  transition: opacity 140ms ease;
}

.co-pose-text-submit:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.co-pose-chips-shell {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-pose-chips-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-pose-chips-cats,
.co-pose-chips-actions {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}

.co-pose-chip-cat-btn {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 9999px;
  border: 1px solid var(--co-border);
  background: transparent;
  color: var(--co-muted);
  cursor: pointer;
}

.co-pose-chip-cat-btn.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected, rgba(22, 119, 255, 0.1));
  color: var(--co-accent);
  font-weight: 600;
}

.co-pose-chip-tool-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 9999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  cursor: pointer;
}

.co-pose-chip-tool-btn.is-ai {
  border-color: var(--co-accent);
  color: var(--co-accent);
}

.co-pose-chips-error {
  margin: 0;
  font-size: 11.5px;
  color: #ef4444;
}

.co-pose-chips-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.co-pose-chips-label {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-pose-chip-btn {
  font-size: 11.5px;
  padding: 2px 8px;
  border-radius: 9999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-muted);
  cursor: pointer;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-pose-chip-btn:hover:not(:disabled) {
  border-color: var(--co-accent);
  color: var(--co-accent-strong);
}

.co-pose-text-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.co-pose-text-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  font-size: 12px;
}

.co-pose-text-item.is-editing {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-pose-text-item-body {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--co-text);
}

.co-pose-text-item-view {
  font-size: 11px;
  color: var(--co-muted);
  flex-shrink: 0;
}

/* Preview Modal */
.co-pose-preview-modal {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-pose-preview-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.co-pose-preview-filename {
  font-size: 12.5px;
  color: var(--co-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
  flex: 1 1 120px;
}

.co-pose-preview-counter {
  margin-left: auto;
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  padding: 2px 8px;
  border-radius: 9999px;
  color: var(--co-secondary-text);
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
}

.co-pose-preview-stage {
  position: relative;
  min-height: 220px;
  max-height: 70vh;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
  border-radius: 10px;
  padding: 12px;
  touch-action: pan-y;
}

.co-pose-preview-stage.has-nav {
  padding-left: 52px;
  padding-right: 52px;
}

.co-pose-preview-full-img {
  max-width: 100%;
  max-height: 62vh;
  object-fit: contain;
  border-radius: 6px;
  display: block;
  user-select: none;
}

.co-pose-preview-nav {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  width: 36px;
  height: 36px;
  border-radius: 9999px;
  border: 1px solid var(--co-border);
  background: color-mix(in srgb, var(--co-surface) 92%, transparent);
  color: var(--co-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  z-index: 2;
  backdrop-filter: blur(6px);
  box-shadow: 0 2px 8px color-mix(in srgb, #000000 18%, transparent);
  transition:
    color 140ms ease,
    border-color 140ms ease,
    background-color 140ms ease;
}

.co-pose-preview-nav.is-prev {
  left: 10px;
}

.co-pose-preview-nav.is-next {
  right: 10px;
}

.co-pose-preview-nav:hover,
.co-pose-preview-nav:focus-visible {
  color: var(--co-accent);
  border-color: var(--co-accent);
  background: var(--co-surface);
  outline: none;
}

.co-pose-preview-nav:focus-visible {
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-pose-preview-thumbs {
  display: flex;
  align-items: center;
  justify-content: safe center;
  flex-wrap: nowrap;
  gap: 8px;
  overflow-x: auto;
  overflow-y: hidden;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior-x: contain;
  padding: 2px 2px 4px;
}

.co-pose-preview-thumb-btn {
  position: relative;
  flex: 0 0 auto;
  width: 50px;
  height: 50px;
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

.co-pose-preview-thumb-btn:hover,
.co-pose-preview-thumb-btn:focus-visible {
  opacity: 1;
  border-color: var(--co-accent);
  outline: none;
}

.co-pose-preview-thumb-btn.is-active {
  opacity: 1;
  border-color: var(--co-accent);
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-pose-preview-thumb-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.co-pose-preview-thumb-num {
  position: absolute;
  left: 2px;
  bottom: 2px;
  padding: 0 4px;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 600;
  line-height: 1.4;
  color: #ffffff;
  background: color-mix(in srgb, #000000 66%, transparent);
}

@media (max-width: 520px) {
  .co-pose-preview-stage.has-nav {
    padding-left: 12px;
    padding-right: 12px;
  }

  .co-pose-preview-nav {
    width: 38px;
    height: 38px;
    background: color-mix(in srgb, var(--co-surface) 84%, transparent);
  }
}

@container (max-width: 380px) {
  .co-pose-mode-banner {
    flex-wrap: wrap;
  }

  .co-pose-tab {
    padding: 7px 8px;
    font-size: 12px;
  }

  .co-pose-ref-controls {
    flex-wrap: wrap;
  }

  .co-pose-text-composer {
    flex-direction: column;
  }

  .co-pose-text-side {
    width: 100%;
    flex-direction: row;
  }

  .co-pose-text-view-select {
    width: 112px;
    flex-shrink: 0;
  }
}

.co-pose-3d-row-actions {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
}

.co-pose-3d-repose-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  color: var(--co-accent-strong);
}

.co-pose-shot-source.is-pose3d {
  background: color-mix(in srgb, #0d9488 14%, transparent);
  color: #0f766e;
}

:root[data-theme="dark"] .co-pose-shot-source.is-pose3d {
  background: color-mix(in srgb, #14b8a6 20%, transparent);
  color: #5eead4;
}

.co-pose-3d-launch-icon {
  color: #0d9488;
}

:root[data-theme="dark"] .co-pose-3d-launch-icon {
  color: #2dd4bf;
}

.co-pose-3d-load-err {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px 10px;
  flex-wrap: wrap;
  margin: 0;
  padding: 9px 11px;
  border-radius: 10px;
  border: 1px solid rgba(220, 38, 38, 0.28);
  border: 1px solid color-mix(in srgb, var(--co-danger, #dc2626) 28%, transparent);
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-danger, #dc2626);
  background: rgba(220, 38, 38, 0.08);
  background: color-mix(in srgb, var(--co-danger, #dc2626) 8%, transparent);
}

.co-pose-3d-load-err-body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  flex: 1 1 200px;
}

.co-pose-3d-load-err-head {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.co-pose-3d-load-err-icon {
  flex-shrink: 0;
}

.co-pose-3d-load-err-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.45;
  background: rgba(220, 38, 38, 0.14);
  background: color-mix(in srgb, var(--co-danger, #dc2626) 14%, transparent);
  color: var(--co-danger, #dc2626);
}

.co-pose-3d-load-err-msg {
  margin: 0;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-text);
  overflow-wrap: break-word;
}

.co-pose-3d-load-err-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  flex-shrink: 0;
}

.co-pose-3d-load-err-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 30px;
  padding: 0 11px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.14s ease, border-color 0.14s ease, opacity 0.14s ease;
}

.co-pose-3d-load-err-btn:hover:not(:disabled) {
  background: var(--co-soft-hover, var(--co-hover));
}

.co-pose-3d-load-err-btn.is-primary {
  border-color: var(--co-danger, #dc2626);
  background: var(--co-danger, #dc2626);
  color: var(--co-on-danger, #ffffff);
}

.co-pose-3d-load-err-btn.is-primary:hover:not(:disabled) {
  border-color: var(--co-danger-hover, var(--co-danger, #dc2626));
  background: var(--co-danger-hover, var(--co-danger, #dc2626));
}

.co-pose-3d-load-err-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.co-pose-3d-mismatch-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding: 7px 10px;
  border-radius: 9px;
  border: 1px solid rgba(217, 119, 6, 0.36);
  background: rgba(217, 119, 6, 0.1);
  font-size: 12px;
  line-height: 1.4;
}

.co-pose-3d-mismatch-copy {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: #b45309;
  font-weight: 500;
  min-width: 0;
  flex: 1 1 auto;
}

:root[data-theme="dark"] .co-pose-3d-mismatch-copy {
  color: #fbbf24;
}

.co-pose-3d-mismatch-fix-btn,
.co-pose-3d-mismatch-row-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 1px solid rgba(217, 119, 6, 0.45);
  background: rgba(217, 119, 6, 0.16);
  color: #92400e;
  font-size: 11.5px;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
}

:root[data-theme="dark"] .co-pose-3d-mismatch-fix-btn,
:root[data-theme="dark"] .co-pose-3d-mismatch-row-btn {
  color: #fde68a;
}

.co-pose-chip-btn.is-recommended {
  border-color: var(--co-accent);
  color: var(--co-accent-strong);
  font-weight: 600;
}

@media (pointer: coarse) {
  .co-pose-queue-scrollbar {
    padding: 7px 0 4px;
  }

  .co-pose-queue-scrollbar-rail {
    height: 9px;
  }

  .co-pose-shot-card {
    gap: 8px;
  }

  .co-pose-mini-btn {
    min-width: 22px;
    min-height: 20px;
    padding: 3px 5px;
  }
}
</style>
