<script lang="ts">
export interface ColabOneGalleryModalItem {
  id: string;
  filename: string;
  kind: "image" | "video" | "audio" | "subtitle";
  size: number;
  created_at?: number;
  workflow_name?: string;
  is_inspect?: boolean;
  available?: boolean;
  elapsed?: number;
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
  Popconfirm as APopconfirm,
  Popover as APopover,
  Segmented as ASegmented,
  Select as ASelect,
  SelectOption as ASelectOption,
  Spin as ASpin,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowsClockwise,
  PhArrowsIn,
  PhCaretLeft,
  PhCaretRight,
  PhClosedCaptioning,
  PhCornersOut,
  PhDownloadSimple,
  PhExport,
  PhFileArchive,
  PhImage,
  PhKey,
  PhMagnifyingGlassMinus,
  PhMagnifyingGlassPlus,
  PhShareNetwork,
  PhSlidersHorizontal,
  PhSparkle,
  PhTrash,
  PhVideoCamera,
  PhWarningCircle,
  PhWaveform,
  PhWifiSlash,
  PhX,
} from "@phosphor-icons/vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import ColabOneSkeleton from "./ColabOneSkeleton.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import ColabOneVideoPlayer from "./ColabOneVideoPlayer.vue";
import {
  COLABONE_IMAGE_MAX_ZOOM,
  COLABONE_IMAGE_MIN_ZOOM,
  COLABONE_IMAGE_ZOOM_STEP,
  createColabOneStageGestureController,
} from "./colabOneImageGestures";
import { registerColabOneOverlayBack } from "./colabOneMobileHistory";
import { isColabOneInspectOutput } from "./colabOneOutputGallery";
import { teardownColabOneVideoElement } from "./colabOneVideoPlayer";
import { formatOutputSize } from "./comfyui";
import { t, tb } from "./i18n";

defineOptions({
  name: "ColabOneOutputGalleryModal",
});

const props = withDefaults(
  defineProps<{
    open: boolean;
    title: string;
    items: ColabOneGalleryModalItem[];
    initialItemId?: string;
    initialMode?: "stage" | "grid";
    resolveMediaSrc: (item: ColabOneGalleryModalItem) => string;
    isItemLoading?: (item: ColabOneGalleryModalItem) => boolean;
    isItemAvailable?: (item: ColabOneGalleryModalItem) => boolean;
    getItemError?: (item: ColabOneGalleryModalItem) => string;
    isItemDownloading?: (item: ColabOneGalleryModalItem) => boolean;
    isItemDeleting?: (item: ColabOneGalleryModalItem) => boolean;
    canDeleteItem?: (item: ColabOneGalleryModalItem) => boolean;
    allowDownload?: boolean;
    allowZipDownload?: boolean;
    allowDelete?: boolean;
    allowShare?: boolean;
    allowViewConfig?: boolean;
    allowExportConfig?: boolean;
    downloadingItemId?: string;
    downloadingZip?: boolean;
    deletingItemId?: string;
    allowHandRefine?: boolean;
    handRefineOpenaiReady?: boolean;
    handRefineVolcReady?: boolean;
    isItemRefiningHands?: (item: ColabOneGalleryModalItem) => boolean;
  }>(),
  {
    initialItemId: "",
    initialMode: "stage",
    isItemLoading: undefined,
    isItemAvailable: undefined,
    getItemError: undefined,
    isItemDownloading: undefined,
    isItemDeleting: undefined,
    canDeleteItem: undefined,
    allowDownload: true,
    allowZipDownload: true,
    allowDelete: false,
    allowShare: false,
    allowViewConfig: false,
    allowExportConfig: false,
    downloadingItemId: "",
    downloadingZip: false,
    deletingItemId: "",
    allowHandRefine: false,
    handRefineOpenaiReady: false,
    handRefineVolcReady: false,
    isItemRefiningHands: undefined,
  },
);

const emit = defineEmits<{
  close: [];
  "active-change": [itemId: string];
  "request-load": [
    item: ColabOneGalleryModalItem,
    priority?: "active" | "prefetch",
  ];
  "retry-load": [item: ColabOneGalleryModalItem];
  "media-error": [item: ColabOneGalleryModalItem];
  "download-item": [item: ColabOneGalleryModalItem];
  "download-zip": [];
  "delete-item": [item: ColabOneGalleryModalItem];
  "share-album": [];
  "view-config": [];
  "export-config": [];
  "refine-hands": [
    item: ColabOneGalleryModalItem,
    providerId: "openai" | "volcengine",
    audience: string,
  ];
  "open-ai-provider-config": [providerId: "openai" | "volcengine"];
  "after-close": [];
}>();

const MIN_ZOOM = COLABONE_IMAGE_MIN_ZOOM;
const MAX_ZOOM = COLABONE_IMAGE_MAX_ZOOM;
const ZOOM_STEP = COLABONE_IMAGE_ZOOM_STEP;

const viewMode = ref<"stage" | "grid">("stage");
const activeIndex = ref(0);
const naturalWidth = ref(0);
const naturalHeight = ref(0);
const stageImageLoaded = ref(false);
const stageImageError = ref(false);
const deleteConfirmOpen = ref(false);
const refineHandsPopoverOpen = ref(false);
const refineHandsProvider = ref<"openai" | "volcengine">("openai");
const refineHandsAudience = ref<string>("auto");
const pendingInitialItemId = ref("");
const immersiveChromeHidden = ref(false);

const modalRootRef = ref<HTMLElement | null>(null);
const stageRef = ref<HTMLElement | null>(null);
const imageWrapRef = ref<HTMLElement | null>(null);
const stageImageRef = ref<HTMLImageElement | null>(null);
const filmstripRef = ref<HTMLElement | null>(null);
const thumbElements = new Map<string, HTMLElement>();

let keyboardBound = false;
let lastEmittedActiveId = "";
let releaseOverlayBack: (() => void) | null = null;

function isMobileGalleryViewport(): boolean {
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

const gesture = createColabOneStageGestureController({
  getStageRect: () => stageRef.value?.getBoundingClientRect() ?? null,
  getContentRect: () =>
    imageWrapRef.value?.getBoundingClientRect() ??
    stageRef.value?.getBoundingClientRect() ??
    null,
  getImageSize: () => ({
    width: stageImageRef.value?.offsetWidth || 0,
    height: stageImageRef.value?.offsetHeight || 0,
  }),
  canZoom: () => canZoomActiveImage.value,
  canSwipe: () =>
    viewMode.value === "stage" &&
    safeItems.value.length > 1 &&
    !deleteConfirmOpen.value &&
    !isActiveItemDeleting.value,
  canDismiss: () =>
    viewMode.value === "stage" &&
    !deleteConfirmOpen.value &&
    !isActiveItemDeleting.value,
  minZoom: MIN_ZOOM,
  maxZoom: MAX_ZOOM,
  zoomStep: ZOOM_STEP,
  onStepItem: (delta) => {
    selectIndex(activeIndex.value + delta);
  },
  onDismiss: () => {
    if (!isActiveItemDeleting.value) {
      emit("close");
    }
  },
  onSingleTap: () => {
    if (
      viewMode.value === "stage" &&
      activeItem.value?.kind !== "video" &&
      !deleteConfirmOpen.value &&
      isMobileGalleryViewport()
    ) {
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
const showMobileZoomPill = computed(
  () => canZoomActiveImage.value && Math.abs(zoom.value - 1) > 0.02,
);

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

function onWindowResize() {
  if (!isMobileGalleryViewport() && immersiveChromeHidden.value) {
    immersiveChromeHidden.value = false;
  }
  if (props.open && viewMode.value === "stage" && zoom.value > 1) {
    gesture.clampCurrentPan();
  }
}

function onProtectedContextMenu(event: Event) {
  if (!props.allowDownload) {
    event.preventDefault();
  }
}

const safeItems = computed<ColabOneGalleryModalItem[]>(() =>
  Array.isArray(props.items) ? props.items : [],
);

const activeItem = computed<ColabOneGalleryModalItem | null>(() => {
  const list = safeItems.value;
  if (list.length === 0) return null;
  const idx = Math.max(0, Math.min(activeIndex.value, list.length - 1));
  return list[idx] ?? null;
});

const activeItemSrc = computed<string>(() =>
  activeItem.value ? (props.resolveMediaSrc(activeItem.value) || "") : "",
);

const activeItemAvailable = computed<boolean>(() =>
  activeItem.value ? checkItemAvailable(activeItem.value) : false,
);

const activeItemLoading = computed<boolean>(() =>
  activeItem.value ? checkItemLoading(activeItem.value) : false,
);

const activeItemError = computed<string>(() =>
  activeItem.value && props.getItemError
    ? props.getItemError(activeItem.value) || ""
    : "",
);

const isActiveItemDownloading = computed<boolean>(() => {
  if (!activeItem.value) return false;
  if (props.isItemDownloading) {
    return Boolean(props.isItemDownloading(activeItem.value));
  }
  return props.downloadingItemId === activeItem.value.id;
});

const isActiveItemDeleting = computed<boolean>(() => {
  if (!activeItem.value) return false;
  if (props.isItemDeleting) {
    return Boolean(props.isItemDeleting(activeItem.value));
  }
  return props.deletingItemId === activeItem.value.id;
});

const canDeleteActiveItem = computed<boolean>(() => {
  if (!props.allowDelete || !activeItem.value) return false;
  if (props.canDeleteItem) {
    return Boolean(props.canDeleteItem(activeItem.value));
  }
  return true;
});

const activeItemIsInspect = computed<boolean>(() =>
  activeItem.value ? isColabOneInspectOutput(activeItem.value) : false,
);

const canRefineHandsActiveItem = computed<boolean>(
  () =>
    Boolean(props.allowHandRefine) &&
    viewMode.value === "stage" &&
    activeItem.value?.kind === "image" &&
    !activeItemIsInspect.value &&
    activeItemAvailable.value,
);

const isActiveItemRefiningHands = computed<boolean>(() =>
  activeItem.value && props.isItemRefiningHands
    ? Boolean(props.isItemRefiningHands(activeItem.value))
    : false,
);

const selectedRefineProviderReady = computed<boolean>(() =>
  refineHandsProvider.value === "openai"
    ? Boolean(props.handRefineOpenaiReady)
    : Boolean(props.handRefineVolcReady),
);

function openRefineHandsPopover() {
  if (!props.handRefineOpenaiReady && props.handRefineVolcReady) {
    refineHandsProvider.value = "volcengine";
  } else if (props.handRefineOpenaiReady) {
    refineHandsProvider.value = "openai";
  }
}

function submitRefineHands() {
  if (!activeItem.value || isActiveItemRefiningHands.value) return;
  if (!selectedRefineProviderReady.value) {
    refineHandsPopoverOpen.value = false;
    emit("open-ai-provider-config", refineHandsProvider.value);
    return;
  }
  refineHandsPopoverOpen.value = false;
  emit(
    "refine-hands",
    activeItem.value,
    refineHandsProvider.value,
    refineHandsAudience.value,
  );
}

const canZoomActiveImage = computed<boolean>(
  () =>
    viewMode.value === "stage" &&
    activeItem.value?.kind === "image" &&
    activeItemAvailable.value &&
    Boolean(activeItemSrc.value) &&
    !stageImageError.value &&
    !activeItemError.value,
);

const zoomPercentLabel = computed<string>(
  () => `${Math.round(zoom.value * 100)}%`,
);

const counterLabel = computed<string>(() => {
  const total = safeItems.value.length;
  if (total === 0) return "0 / 0";
  const current = Math.min(activeIndex.value + 1, total);
  return t("outputGallery.counter", {
    current,
    index: current,
    idx: current,
    total,
  });
});

const modeOptions = computed<
  Array<{ value: "stage" | "grid"; label: string }>
>(() => [
  { value: "stage", label: t("outputGallery.viewModeStage") },
  { value: "grid", label: t("outputGallery.viewModeGrid") },
]);

const displayTitle = computed<string>(() =>
  props.title ? tb(props.title) : "",
);

const stageViewportStyle = computed<Record<string, string>>(() => {
  const tx =
    gesture.swipeOffsetX.value +
    gesture.slideEnterX.value +
    gesture.dismissOffsetX.value;
  const ty = gesture.dismissOffsetY.value;
  const sc = gesture.dismissScale.value;
  const style: Record<string, string> = {
    transform: `translate3d(${tx}px, ${ty}px, 0) scale(${sc})`,
    transition: gesture.isInteracting.value
      ? "none"
      : "transform 0.2s cubic-bezier(0.16, 1, 0.3, 1)",
  };
  return style;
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
    background: `color-mix(in srgb, var(--co-gal-stage-bg, var(--co-subtle)) ${Math.round(gesture.backdropOpacity.value * 100)}%, transparent)`,
  };
});

function checkItemAvailable(item: ColabOneGalleryModalItem): boolean {
  if (props.isItemAvailable) {
    return Boolean(props.isItemAvailable(item));
  }
  return item.available !== false;
}

function checkItemLoading(item: ColabOneGalleryModalItem): boolean {
  if (props.isItemLoading) {
    return Boolean(props.isItemLoading(item));
  }
  return false;
}

function getMediaSrc(item: ColabOneGalleryModalItem): string {
  return props.resolveMediaSrc(item) || "";
}

function setThumbRef(id: string, el: unknown) {
  if (el instanceof HTMLElement) {
    thumbElements.set(id, el);
  } else {
    thumbElements.delete(id);
  }
}

function pauseStageMedia(teardown = false) {
  const root = stageRef.value;
  if (!root) return;
  root.querySelectorAll<HTMLMediaElement>("video, audio").forEach((el) => {
    if (teardown && el instanceof HTMLVideoElement) {
      teardownColabOneVideoElement(el);
      return;
    }
    try {
      el.pause();
      if (teardown) {
        el.removeAttribute("src");
        el.load();
      }
    } catch {
      // Ignore media elements not yet initialized.
    }
  });
}

function resetZoom() {
  gesture.resetTransform();
  syncModalMaskOpacity(null);
}

function setZoomLevel(next: number) {
  gesture.setZoomLevel(next);
}

function zoomIn() {
  gesture.zoomIn();
}

function zoomOut() {
  gesture.zoomOut();
}

function syncStageImageNaturalSize() {
  const img = stageImageRef.value;
  if (!img || !img.complete) return;
  if (img.naturalWidth > 0) {
    naturalWidth.value = img.naturalWidth;
    naturalHeight.value = img.naturalHeight;
    stageImageLoaded.value = true;
    stageImageError.value = false;
  } else if (activeItemSrc.value) {
    stageImageLoaded.value = false;
    stageImageError.value = true;
  }
}

function setActualZoom() {
  if (!canZoomActiveImage.value) return;
  syncStageImageNaturalSize();
  const imgEl = stageImageRef.value;
  const renderedW = imgEl?.offsetWidth || 0;
  if (renderedW > 0 && naturalWidth.value > 0) {
    const ratio = naturalWidth.value / renderedW;
    const target = ratio > 1.02 ? ratio : 2;
    panX.value = 0;
    panY.value = 0;
    setZoomLevel(target);
    return;
  }
  const stageEl = stageRef.value;
  if (stageEl && naturalWidth.value > 0 && naturalHeight.value > 0) {
    const rect = stageEl.getBoundingClientRect();
    const availW = Math.max(1, rect.width - 48);
    const availH = Math.max(1, rect.height - 48);
    const fitScale = Math.min(
      availW / naturalWidth.value,
      availH / naturalHeight.value,
      1,
    );
    const target = fitScale < 1 ? 1 / fitScale : 2;
    panX.value = 0;
    panY.value = 0;
    setZoomLevel(target);
    return;
  }
  panX.value = 0;
  panY.value = 0;
  setZoomLevel(2);
}

function onStageImageLoad(event: Event) {
  const img = (event.target as HTMLImageElement | null) || stageImageRef.value;
  if (!img) return;
  naturalWidth.value = img.naturalWidth || 0;
  naturalHeight.value = img.naturalHeight || 0;
  stageImageLoaded.value = true;
  stageImageError.value = false;
  if (props.open && viewMode.value === "stage" && zoom.value > 1) {
    gesture.clampCurrentPan();
  }
}

function onStageImageError(item: ColabOneGalleryModalItem) {
  stageImageLoaded.value = false;
  stageImageError.value = true;
  emit("media-error", item);
}

function handleStageRetry(item: ColabOneGalleryModalItem) {
  stageImageError.value = false;
  stageImageLoaded.value = false;
  emit("retry-load", item);
  if (props.open && viewMode.value === "stage") {
    void nextTick(syncStageImageNaturalSize);
  }
}

function onStageWheel(event: WheelEvent) {
  gesture.onWheel(event);
}

function onStageDblClick(event: MouseEvent) {
  gesture.onDblClick(event);
}

function onStagePointerDown(event: PointerEvent) {
  gesture.onPointerDown(event);
}

function onStagePointerMove(event: PointerEvent) {
  gesture.onPointerMove(event);
}

function onStagePointerEnd(event: PointerEvent) {
  gesture.onPointerEnd(event);
}

function emitActiveChangeIfNeeded(itemId: string) {
  if (!props.open || !itemId || itemId === lastEmittedActiveId) return;
  lastEmittedActiveId = itemId;
  emit("active-change", itemId);
}

function requestLoadIfNeeded(
  item: ColabOneGalleryModalItem | undefined | null,
  priority: "active" | "prefetch" = "prefetch",
) {
  if (!item || !props.open) return;
  if (item.kind === "subtitle") return;
  if (!checkItemAvailable(item)) return;
  if (props.getItemError && props.getItemError(item)) return;
  if (getMediaSrc(item) || checkItemLoading(item)) return;
  emit("request-load", item, priority);
}

function requestActiveAndNeighborMedia() {
  const list = safeItems.value;
  if (!props.open || list.length === 0) return;
  if (viewMode.value === "grid") {
    for (const item of list) {
      if (item.kind === "image") {
        requestLoadIfNeeded(item, "prefetch");
      }
    }
    return;
  }
  const idx = activeIndex.value;
  requestLoadIfNeeded(list[idx], "active");
  if (list.length > 1) {
    requestLoadIfNeeded(list[(idx + 1) % list.length], "prefetch");
    requestLoadIfNeeded(list[(idx - 1 + list.length) % list.length], "prefetch");
  }
  if (list.length > 2) {
    requestLoadIfNeeded(list[(idx + 2) % list.length], "prefetch");
  }
}

function scrollActiveThumbIntoView() {
  const item = activeItem.value;
  if (!item || viewMode.value !== "stage") return;
  void nextTick(() => {
    const el = thumbElements.get(item.id);
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({
        behavior: prefersReducedMotion() ? "auto" : "smooth",
        inline: "center",
        block: "nearest",
      });
    }
  });
}

function selectIndex(idx: number, switchToStage = false) {
  const total = safeItems.value.length;
  if (total === 0) return;
  const normalized = ((idx % total) + total) % total;
  if (normalized !== activeIndex.value) {
    pauseStageMedia();
    deleteConfirmOpen.value = false;
    refineHandsPopoverOpen.value = false;
    activeIndex.value = normalized;
    naturalWidth.value = 0;
    naturalHeight.value = 0;
    stageImageError.value = false;
    resetZoom();
  }
  if (switchToStage) {
    viewMode.value = "stage";
  }
  const nextActive = safeItems.value[normalized];
  if (nextActive?.id) {
    emitActiveChangeIfNeeded(nextActive.id);
  }
  requestActiveAndNeighborMedia();
  scrollActiveThumbIntoView();
}

function prevItem() {
  if (safeItems.value.length <= 1) return;
  selectIndex(activeIndex.value - 1);
}

function nextItem() {
  if (safeItems.value.length <= 1) return;
  selectIndex(activeIndex.value + 1);
}

function onViewModeChange(val: string | number) {
  if (val === "stage" || val === "grid") {
    viewMode.value = val;
  }
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  const tag = target.tagName;
  if (tag === "TEXTAREA" || tag === "SELECT") return true;
  if (tag === "INPUT") {
    const type = ((target as HTMLInputElement).type || "").toLowerCase();
    return (
      type !== "radio" &&
      type !== "checkbox" &&
      type !== "button" &&
      type !== "submit" &&
      type !== "reset"
    );
  }
  return false;
}

function hasHigherVisibleOverlay(): boolean {
  if (typeof document === "undefined") return false;
  const popconfirms = document.querySelectorAll<HTMLElement>(
    ".ant-popconfirm:not(.ant-popover-hidden)",
  );
  for (const el of popconfirms) {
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
    ".ant-modal-wrap:not(.co-gallery-modal-wrap)",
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
      if (Number.isFinite(z) && z >= 1060) {
        return true;
      }
    }
  }
  return false;
}

function isArrowKeyControlTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === "VIDEO" || tag === "AUDIO") return true;
  if (tag === "INPUT" && ((target as HTMLInputElement).type || "").toLowerCase() === "range") {
    return true;
  }
  return Boolean(
    target.closest(
      "video, audio, .ant-segmented, [role='radiogroup'], [role='radio'], [role='slider'], input[type='range']",
    ),
  );
}

function hasActiveFullscreen(): boolean {
  if (typeof document === "undefined") return false;
  const doc = document as Document & {
    webkitFullscreenElement?: Element | null;
  };
  return Boolean(doc.fullscreenElement || doc.webkitFullscreenElement);
}

function onKeydown(event: KeyboardEvent) {
  if (!props.open) return;
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.key === "Escape" && refineHandsPopoverOpen.value) {
    event.preventDefault();
    event.stopImmediatePropagation();
    refineHandsPopoverOpen.value = false;
    return;
  }
  if (event.key === "Escape" && deleteConfirmOpen.value) {
    if (!isActiveItemDeleting.value) {
      event.preventDefault();
      event.stopImmediatePropagation();
      deleteConfirmOpen.value = false;
    }
    return;
  }
  if (
    refineHandsPopoverOpen.value ||
    deleteConfirmOpen.value ||
    isActiveItemDeleting.value ||
    hasHigherVisibleOverlay()
  ) {
    return;
  }

  if (event.key === "Escape") {
    if (hasActiveFullscreen()) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    emit("close");
    return;
  }

  if (isEditableTarget(event.target)) return;
  if (viewMode.value !== "stage") return;

  if (
    (event.key === "ArrowLeft" || event.key === "ArrowRight") &&
    isArrowKeyControlTarget(event.target)
  ) {
    return;
  }

  if (event.key === "ArrowLeft" && safeItems.value.length > 1) {
    event.preventDefault();
    prevItem();
  } else if (event.key === "ArrowRight" && safeItems.value.length > 1) {
    event.preventDefault();
    nextItem();
  } else if ((event.key === "+" || event.key === "=") && canZoomActiveImage.value) {
    event.preventDefault();
    zoomIn();
  } else if ((event.key === "-" || event.key === "_") && canZoomActiveImage.value) {
    event.preventDefault();
    zoomOut();
  } else if (event.key === "0" && canZoomActiveImage.value) {
    event.preventDefault();
    resetZoom();
  }
}

function bindKeyboard() {
  if (keyboardBound || typeof window === "undefined") return;
  keyboardBound = true;
  window.addEventListener("keydown", onKeydown, true);
  window.addEventListener("resize", onWindowResize, { passive: true });
}

function unbindKeyboard() {
  if (!keyboardBound || typeof window === "undefined") return;
  keyboardBound = false;
  window.removeEventListener("keydown", onKeydown, true);
  window.removeEventListener("resize", onWindowResize);
}

function bindOverlayBack() {
  releaseOverlayBack?.();
  releaseOverlayBack = registerColabOneOverlayBack(() => {
    if (refineHandsPopoverOpen.value) {
      refineHandsPopoverOpen.value = false;
      return false;
    }
    if (deleteConfirmOpen.value && !isActiveItemDeleting.value) {
      deleteConfirmOpen.value = false;
      return false;
    }
    if (isActiveItemDeleting.value) {
      return false;
    }
    emit("close");
  });
}

function unbindOverlayBack() {
  releaseOverlayBack?.();
  releaseOverlayBack = null;
}

function syncInitialSelection() {
  const list = safeItems.value;
  if (list.length === 0) {
    activeIndex.value = 0;
    return;
  }
  if (props.initialItemId) {
    const found = list.findIndex((item) => item.id === props.initialItemId);
    activeIndex.value = found >= 0 ? found : 0;
  } else {
    activeIndex.value = 0;
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      viewMode.value =
        safeItems.value.length > 1 ? props.initialMode || "stage" : "stage";
      immersiveChromeHidden.value = false;
      naturalWidth.value = 0;
      naturalHeight.value = 0;
      stageImageLoaded.value = false;
      stageImageError.value = false;
      deleteConfirmOpen.value = false;
      refineHandsPopoverOpen.value = false;
      pendingInitialItemId.value = "";
      resetZoom();
      syncInitialSelection();
      if (activeItem.value?.id) {
        emitActiveChangeIfNeeded(activeItem.value.id);
      }
      bindKeyboard();
      bindOverlayBack();
      requestActiveAndNeighborMedia();
      scrollActiveThumbIntoView();
      if (viewMode.value === "stage") {
        void nextTick(syncStageImageNaturalSize);
      }
    } else {
      lastEmittedActiveId = "";
      immersiveChromeHidden.value = false;
      stageImageError.value = false;
      pauseStageMedia(true);
      deleteConfirmOpen.value = false;
      refineHandsPopoverOpen.value = false;
      pendingInitialItemId.value = "";
      unbindKeyboard();
      unbindOverlayBack();
      resetZoom();
    }
  },
  { immediate: true },
);

watch(
  () => [props.initialItemId ?? "", props.initialMode ?? "stage"] as const,
  ([nextInitialId, nextMode]) => {
    if (!props.open) return;
    if (nextInitialId && !safeItems.value.some((item) => item.id === nextInitialId)) {
      // Wait for async sync to deliver the newly created item (e.g., refined hand twin)
      // instead of clobbering the user's currently viewed photo back to index 0.
      pendingInitialItemId.value = nextInitialId;
      return;
    }
    pendingInitialItemId.value = "";
    pauseStageMedia();
    viewMode.value = safeItems.value.length > 1 ? nextMode : "stage";
    deleteConfirmOpen.value = false;
    refineHandsPopoverOpen.value = false;
    naturalWidth.value = 0;
    naturalHeight.value = 0;
    stageImageLoaded.value = false;
    stageImageError.value = false;
    resetZoom();
    syncInitialSelection();
    if (activeItem.value?.id) {
      emitActiveChangeIfNeeded(activeItem.value.id);
    }
    requestActiveAndNeighborMedia();
    scrollActiveThumbIntoView();
    if (viewMode.value === "stage") {
      void nextTick(syncStageImageNaturalSize);
    }
  },
);

watch(activeItemAvailable, (avail, prevAvail) => {
  if (!props.open || !avail || prevAvail !== false) return;
  stageImageError.value = false;
  stageImageLoaded.value = false;
  requestActiveAndNeighborMedia();
  if (viewMode.value === "stage") {
    void nextTick(syncStageImageNaturalSize);
  }
});

watch(
  [
    () => activeItem.value?.id ?? "",
    activeItemSrc,
    viewMode,
    () => props.open,
  ],
  () => {
    stageImageLoaded.value = false;
    stageImageError.value = false;
    if (props.open && viewMode.value === "stage") {
      void nextTick(syncStageImageNaturalSize);
    }
  },
);

watch(
  safeItems,
  (nextList, prevList) => {
    if (!props.open) return;
    if (nextList.length === 0) {
      emit("close");
      return;
    }
    if (nextList.length <= 1 && viewMode.value === "grid") {
      viewMode.value = "stage";
    }
    if (!prevList || prevList.length === 0) {
      syncInitialSelection();
      if (activeItem.value?.id) {
        emitActiveChangeIfNeeded(activeItem.value.id);
      }
      stageImageLoaded.value = false;
      stageImageError.value = false;
      requestActiveAndNeighborMedia();
      scrollActiveThumbIntoView();
      if (viewMode.value === "stage") {
        void nextTick(syncStageImageNaturalSize);
      }
      return;
    }
    if (pendingInitialItemId.value) {
      const targetIdx = nextList.findIndex(
        (item) => item.id === pendingInitialItemId.value,
      );
      if (targetIdx >= 0) {
        pendingInitialItemId.value = "";
        pauseStageMedia();
        activeIndex.value = targetIdx;
        deleteConfirmOpen.value = false;
        refineHandsPopoverOpen.value = false;
        naturalWidth.value = 0;
        naturalHeight.value = 0;
        stageImageLoaded.value = false;
        stageImageError.value = false;
        resetZoom();
        if (activeItem.value?.id) {
          emitActiveChangeIfNeeded(activeItem.value.id);
        }
        requestActiveAndNeighborMedia();
        scrollActiveThumbIntoView();
        if (viewMode.value === "stage") {
          void nextTick(syncStageImageNaturalSize);
        }
        return;
      }
    }
    const prevById = new Map(prevList.map((item) => [item.id, item]));
    const availabilityRecovered = nextList.some((item) => {
      const prevItem = prevById.get(item.id);
      return prevItem?.available === false && item.available !== false;
    });
    const prevId = prevList[activeIndex.value]?.id;
    if (prevId) {
      const sameIdx = nextList.findIndex((item) => item.id === prevId);
      if (sameIdx >= 0) {
        activeIndex.value = sameIdx;
        const listChanged =
          availabilityRecovered ||
          nextList.length !== prevList.length ||
          nextList.some((item, i) => item.id !== prevList[i]?.id);
        if (listChanged) {
          requestActiveAndNeighborMedia();
        }
        return;
      }
    }
    pauseStageMedia();
    if (props.initialItemId && nextList.some((item) => item.id === props.initialItemId)) {
      syncInitialSelection();
    } else if (activeIndex.value >= nextList.length) {
      activeIndex.value = nextList.length - 1;
    }
    deleteConfirmOpen.value = false;
    refineHandsPopoverOpen.value = false;
    naturalWidth.value = 0;
    naturalHeight.value = 0;
    stageImageLoaded.value = false;
    stageImageError.value = false;
    resetZoom();
    if (activeItem.value?.id) {
      emitActiveChangeIfNeeded(activeItem.value.id);
    }
    requestActiveAndNeighborMedia();
    scrollActiveThumbIntoView();
    if (viewMode.value === "stage") {
      void nextTick(syncStageImageNaturalSize);
    }
  },
);

watch(
  () => [props.open, activeItem.value?.id ?? ""] as const,
  ([isOpen, itemId]) => {
    if (!isOpen) {
      lastEmittedActiveId = "";
      return;
    }
    if (itemId) {
      emitActiveChangeIfNeeded(itemId);
    }
  },
  { immediate: true },
);

watch([canDeleteActiveItem, isActiveItemDeleting], ([canDel, deleting]) => {
  if (!canDel || deleting) {
    deleteConfirmOpen.value = false;
  }
});

watch(viewMode, (mode) => {
  if (!props.open) return;
  immersiveChromeHidden.value = false;
  if (mode === "grid") {
    pauseStageMedia();
    deleteConfirmOpen.value = false;
    refineHandsPopoverOpen.value = false;
    resetZoom();
    requestActiveAndNeighborMedia();
  } else {
    requestActiveAndNeighborMedia();
    scrollActiveThumbIntoView();
  }
});

function handleAfterClose() {
  emit("after-close");
}

onBeforeUnmount(() => {
  pauseStageMedia(true);
  unbindKeyboard();
  unbindOverlayBack();
  syncModalMaskOpacity(null);
  gesture.dispose();
  thumbElements.clear();
});
</script>

<template>
  <AModal
    :open="open"
    :footer="null"
    :closable="false"
    :z-index="1060"
    :keyboard="false"
    :destroy-on-close="true"
    :after-close="handleAfterClose"
    :mask-closable="!isActiveItemDeleting"
    centered
    width="94vw"
    wrap-class-name="co-gallery-modal-wrap"
    @cancel="!isActiveItemDeleting && emit('close')"
  >
    <div
      v-if="open"
      ref="modalRootRef"
      class="co-gal-modal"
      :class="{
        'is-mobile-immersive':
          immersiveChromeHidden &&
          viewMode === 'stage' &&
          activeItem?.kind !== 'video',
        'is-pull-dismissing': isPullDismissing,
        'is-stage-mode': viewMode === 'stage',
        'is-video-stage': viewMode === 'stage' && activeItem?.kind === 'video',
        'is-grid-mode': viewMode === 'grid',
        'has-filmstrip': viewMode === 'stage' && safeItems.length > 1,
        'is-download-protected': !allowDownload,
      }"
      :style="modalPullStyle"
      :data-immersive="immersiveChromeHidden && viewMode === 'stage' ? 'true' : 'false'"
      data-testid="output-gallery-modal"
      @contextmenu="onProtectedContextMenu"
    >
      <!-- Studio Header Toolbar -->
      <header class="co-gal-modal-header">
        <div class="co-gal-modal-title-group">
          <div class="co-gal-modal-title-line">
            <h2 class="co-gal-modal-title" :title="displayTitle">
              {{ displayTitle }}
            </h2>
            <span
              v-if="safeItems.length > 0"
              class="co-gal-modal-counter"
              data-testid="output-gallery-counter"
            >
              {{ counterLabel }}
            </span>
            <ATag
              v-if="viewMode === 'stage' && activeItemIsInspect"
              color="orange"
              :bordered="false"
              class="co-gal-inspect-tag"
            >
              {{ t("outputGallery.inspectBadge") }}
            </ATag>
          </div>
          <div
            v-if="viewMode === 'stage' && activeItem"
            class="co-gal-modal-meta-line"
          >
            <span class="co-gal-modal-filename" :title="activeItem.filename">
              {{ activeItem.filename }}
            </span>
            <span v-if="activeItem.size > 0" class="co-gal-modal-dot" aria-hidden="true">·</span>
            <span v-if="activeItem.size > 0" class="co-gal-modal-size">
              {{ formatOutputSize(activeItem.size) }}
            </span>
          </div>
        </div>

        <div class="co-gal-modal-controls">
          <!-- Stage / Grid Mode Switch -->
          <ASegmented
            v-if="safeItems.length > 1"
            :value="viewMode"
            :options="modeOptions"
            size="small"
            class="co-gal-mode-switch"
            data-testid="output-gallery-mode-switch"
            @change="onViewModeChange"
          />

          <!-- Zoom Controls (Stage Image Mode) -->
          <div
            v-if="canZoomActiveImage"
            class="co-gal-zoom-group"
            data-testid="output-gallery-zoom-controls"
          >
            <ColabOneTooltip
              :title="t('outputGallery.zoomOut')"
            >
              <AButton
                size="small"
                type="text"
                class="co-gal-tool-btn"
                :disabled="zoom <= MIN_ZOOM"
                :aria-label="t('outputGallery.zoomOut')"
                data-testid="output-gallery-zoom-out"
                @click="zoomOut"
              >
                <template #icon><PhMagnifyingGlassMinus :size="16" /></template>
              </AButton>
            </ColabOneTooltip>

            <ColabOneTooltip
              :title="t('outputGallery.zoomReset')"
            >
              <button
                type="button"
                class="co-gal-zoom-pct"
                :aria-label="t('outputGallery.zoomReset')"
                data-testid="output-gallery-zoom-pct"
                @click="resetZoom"
              >
                {{ zoomPercentLabel }}
              </button>
            </ColabOneTooltip>

            <ColabOneTooltip
              :title="t('outputGallery.zoomIn')"
            >
              <AButton
                size="small"
                type="text"
                class="co-gal-tool-btn"
                :disabled="zoom >= MAX_ZOOM"
                :aria-label="t('outputGallery.zoomIn')"
                data-testid="output-gallery-zoom-in"
                @click="zoomIn"
              >
                <template #icon><PhMagnifyingGlassPlus :size="16" /></template>
              </AButton>
            </ColabOneTooltip>

            <ColabOneTooltip
              :title="t('outputGallery.zoomReset')"
            >
              <AButton
                size="small"
                type="text"
                class="co-gal-tool-btn"
                :aria-label="t('outputGallery.zoomReset')"
                data-testid="output-gallery-zoom-fit"
                @click="resetZoom"
              >
                <template #icon><PhArrowsIn :size="15" /></template>
              </AButton>
            </ColabOneTooltip>

            <ColabOneTooltip
              :title="t('outputGallery.zoomActual')"
            >
              <AButton
                size="small"
                type="text"
                class="co-gal-tool-btn"
                :aria-label="t('outputGallery.zoomActual')"
                data-testid="output-gallery-zoom-actual"
                @click="setActualZoom"
              >
                <template #icon><PhCornersOut :size="15" /></template>
              </AButton>
            </ColabOneTooltip>
          </div>

          <!-- Item & Album Actions -->
          <div class="co-gal-action-group">
            <APopover
              v-if="canRefineHandsActiveItem && activeItem"
              v-model:open="refineHandsPopoverOpen"
              trigger="click"
              placement="bottomRight"
              @open-change="(v: boolean) => v && openRefineHandsPopover()"
            >
              <template #content>
                <div class="co-gal-refine-pop" data-testid="output-gallery-refine-hands-popover">
                  <div class="co-gal-refine-head">
                    <span class="co-gal-refine-title">{{ t("outputGallery.refineHandsTitle") }}</span>
                    <span class="co-gal-refine-badge">{{ t("outputGallery.refineHandsLocalKeyBadge") }}</span>
                  </div>
                  <div class="co-gal-refine-desc">{{ t("outputGallery.refineHandsDesc") }}</div>
                  <div class="co-gal-refine-providers" role="radiogroup">
                    <button
                      type="button"
                      role="radio"
                      class="co-gal-refine-pill"
                      :class="{ 'is-selected': refineHandsProvider === 'openai' }"
                      :aria-checked="refineHandsProvider === 'openai'"
                      data-testid="output-gallery-refine-provider-openai"
                      @click="refineHandsProvider = 'openai'"
                    >
                      <span class="co-gal-refine-pill-name">
                        <ColabOneBrandIcon name="openai" :size="13" />
                        <span>{{ t("comfy.fashionRunEngineOpenAI") }}</span>
                      </span>
                      <span class="co-gal-refine-pill-sub">
                        {{ handRefineOpenaiReady ? t("outputGallery.refineHandsAlphaMaskSub") : t("outputGallery.refineHandsNeedKey") }}
                      </span>
                    </button>
                    <button
                      type="button"
                      role="radio"
                      class="co-gal-refine-pill"
                      :class="{ 'is-selected': refineHandsProvider === 'volcengine' }"
                      :aria-checked="refineHandsProvider === 'volcengine'"
                      data-testid="output-gallery-refine-provider-volcengine"
                      @click="refineHandsProvider = 'volcengine'"
                    >
                      <span class="co-gal-refine-pill-name">
                        <ColabOneBrandIcon name="volcengine" :size="13" />
                        <span>{{ t("comfy.fashionRunEngineVolc") }}</span>
                      </span>
                      <span class="co-gal-refine-pill-sub">
                        {{ handRefineVolcReady ? t("outputGallery.refineHandsLocalEditSub") : t("outputGallery.refineHandsNeedKey") }}
                      </span>
                    </button>
                  </div>
                  <div class="co-gal-refine-field">
                    <span>{{ t("outputGallery.refineHandsAudienceLabel") }}</span>
                    <ASelect
                      v-model:value="refineHandsAudience"
                      size="small"
                      class="co-gal-refine-select"
                      :dropdown-match-select-width="false"
                      data-testid="output-gallery-refine-audience"
                    >
                      <ASelectOption value="auto">{{ t("outputGallery.refineHandsAudAuto") }}</ASelectOption>
                      <ASelectOption value="kids_toddler">{{ t("outputGallery.refineHandsAudToddler") }}</ASelectOption>
                      <ASelectOption value="kids_young">{{ t("outputGallery.refineHandsAudYoung") }}</ASelectOption>
                      <ASelectOption value="kids_older">{{ t("outputGallery.refineHandsAudOlder") }}</ASelectOption>
                      <ASelectOption value="adult_female">{{ t("outputGallery.refineHandsAudAdultFemale") }}</ASelectOption>
                      <ASelectOption value="adult_male">{{ t("outputGallery.refineHandsAudAdultMale") }}</ASelectOption>
                    </ASelect>
                  </div>
                  <div class="co-gal-refine-foot">
                    <AButton
                      v-if="!selectedRefineProviderReady"
                      size="small"
                      block
                      data-testid="output-gallery-refine-config-key"
                      @click="submitRefineHands"
                    >
                      <template #icon><PhKey :size="14" /></template>
                      <span>{{ t("outputGallery.refineHandsConfigureKeyBtn") }}</span>
                    </AButton>
                    <AButton
                      v-else
                      size="small"
                      type="primary"
                      block
                      :loading="isActiveItemRefiningHands"
                      data-testid="output-gallery-refine-submit"
                      @click="submitRefineHands"
                    >
                      <template #icon><PhSparkle :size="14" /></template>
                      <span>{{ t("outputGallery.refineHandsRunBtn") }}</span>
                    </AButton>
                  </div>
                </div>
              </template>
              <AButton
                size="small"
                :loading="isActiveItemRefiningHands"
                :disabled="isActiveItemDeleting"
                data-testid="output-gallery-refine-hands-btn"
              >
                <template #icon><PhSparkle :size="15" /></template>
                <span class="co-gal-btn-label">{{ t("outputGallery.refineHandsBtn") }}</span>
              </AButton>
            </APopover>

            <AButton
              v-if="allowShare && safeItems.length > 0"
              size="small"
              data-testid="output-gallery-share-btn"
              @click="emit('share-album')"
            >
              <template #icon><PhShareNetwork :size="15" /></template>
              <span class="co-gal-btn-label">{{ t("outputGallery.shareBtn") }}</span>
            </AButton>

            <AButton
              v-if="allowViewConfig && safeItems.length > 0"
              size="small"
              data-testid="output-gallery-view-config-btn"
              @click="emit('view-config')"
            >
              <template #icon><PhSlidersHorizontal :size="15" /></template>
              <span class="co-gal-btn-label">{{ t("outputProvenance.viewConfigDetailBtn") }}</span>
            </AButton>

            <AButton
              v-if="allowExportConfig && safeItems.length > 0"
              size="small"
              data-testid="output-gallery-export-config-btn"
              @click="emit('export-config')"
            >
              <template #icon><PhExport :size="15" /></template>
              <span class="co-gal-btn-label">{{ t("outputProvenance.exportConfigShort") }}</span>
            </AButton>

            <AButton
              v-if="allowDownload && activeItem && activeItemAvailable && viewMode === 'stage'"
              size="small"
              :loading="isActiveItemDownloading"
              :disabled="isActiveItemDeleting"
              data-testid="output-gallery-download-current"
              @click="emit('download-item', activeItem)"
            >
              <template #icon><PhDownloadSimple :size="15" /></template>
              <span class="co-gal-btn-label">{{ t("outputGallery.downloadCurrent") }}</span>
            </AButton>

            <AButton
              v-if="allowDownload && allowZipDownload && safeItems.length > 1"
              size="small"
              type="primary"
              ghost
              :loading="downloadingZip"
              :disabled="isActiveItemDeleting"
              data-testid="output-gallery-download-zip"
              @click="emit('download-zip')"
            >
              <template #icon><PhFileArchive :size="15" /></template>
              <span class="co-gal-btn-label">{{ t("outputGallery.downloadAlbumZip") }}</span>
            </AButton>

            <APopconfirm
              v-if="canDeleteActiveItem && activeItem && viewMode === 'stage'"
              v-model:open="deleteConfirmOpen"
              placement="bottomRight"
              :title="
                t('outputGallery.deleteItemConfirm', {
                  name: activeItem.filename,
                })
              "
              :ok-text="t('common.delete')"
              :cancel-text="t('common.cancel')"
              :ok-button-props="{ danger: true }"
              :disabled="isActiveItemDeleting"
              @confirm="emit('delete-item', activeItem)"
            >
              <ColabOneTooltip
                :title="t('common.delete')"
                :disabled="deleteConfirmOpen"
              >
                <AButton
                  size="small"
                  danger
                  :loading="isActiveItemDeleting"
                  :aria-label="t('common.delete')"
                  data-testid="output-gallery-delete-current"
                >
                  <template #icon><PhTrash :size="15" /></template>
                </AButton>
              </ColabOneTooltip>
            </APopconfirm>

            <ColabOneTooltip
              :title="t('common.close')"
            >
              <AButton
                size="small"
                type="text"
                class="co-gal-close-btn"
                :disabled="isActiveItemDeleting"
                :aria-label="t('common.close')"
                data-testid="output-gallery-close"
                @click="emit('close')"
              >
                <template #icon><PhX :size="18" /></template>
              </AButton>
            </ColabOneTooltip>
          </div>
        </div>
      </header>

      <!-- Main Stage Mode -->
      <div
        v-if="viewMode === 'stage'"
        ref="stageRef"
        class="co-gal-stage"
        :class="{
          'is-interacting': gesture.isInteracting.value,
          'is-pull-dismissing': isPullDismissing,
          'is-download-protected': !allowDownload,
        }"
        :style="stagePullStyle"
        data-testid="output-gallery-stage"
        @wheel.prevent="onStageWheel"
        @dblclick="onStageDblClick"
        @pointerdown="onStagePointerDown"
        @pointermove="onStagePointerMove"
        @pointerup="onStagePointerEnd"
        @pointercancel="onStagePointerEnd"
        @lostpointercapture="onStagePointerEnd"
      >
        <button
          v-if="safeItems.length > 1"
          type="button"
          class="co-gal-nav-btn is-prev"
          :aria-label="t('outputGallery.prevItem')"
          data-testid="output-gallery-prev"
          @click="prevItem"
        >
          <PhCaretLeft :size="22" weight="bold" />
        </button>

        <div class="co-gal-stage-viewport" :style="stageViewportStyle">
          <template v-if="activeItem">
            <!-- Unavailable / Offline State -->
            <div
              v-if="!activeItemAvailable"
              class="co-gal-stage-state"
              data-testid="output-gallery-offline"
            >
              <PhWifiSlash :size="36" weight="duotone" class="co-gal-state-icon" />
              <p>{{ t("outputGallery.itemOfflineNotice") }}</p>
            </div>

            <!-- Subtitle File (never requires media stream loading) -->
            <div v-else-if="activeItem.kind === 'subtitle'" class="co-gal-stage-audio">
              <div class="co-gal-audio-emblem">
                <PhClosedCaptioning :size="36" weight="duotone" />
              </div>
              <strong class="co-gal-audio-name">{{ activeItem.filename }}</strong>
              <AButton
                v-if="allowDownload"
                type="primary"
                @click="emit('download-item', activeItem)"
              >
                <template #icon><PhDownloadSimple :size="15" /></template>
                {{ t("outputGallery.downloadCurrent") }}
              </AButton>
            </div>

            <!-- Load Error State with Retry -->
            <div
              v-else-if="stageImageError || activeItemError"
              class="co-gal-stage-state"
              role="alert"
              data-testid="output-gallery-error"
            >
              <PhWarningCircle
                :size="36"
                weight="duotone"
                class="co-gal-state-icon"
              />
              <p>{{ activeItemError || t("outputGallery.loadFailedRetry") }}</p>
              <AButton
                size="small"
                type="primary"
                ghost
                data-testid="output-gallery-retry-btn"
                @click="handleStageRetry(activeItem)"
              >
                <template #icon><PhArrowsClockwise :size="14" /></template>
                {{ t("outputGallery.retryLoadBtn") }}
              </AButton>
            </div>

            <!-- Loading State -->
            <div
              v-else-if="!activeItemSrc || activeItemLoading"
              class="co-gal-stage-state"
              role="status"
              aria-busy="true"
            >
              <ASpin size="large" />
              <p>{{ t("comfy.loadingOutput") }}</p>
            </div>

            <!-- Interactive Zoomable Image -->
            <div
              v-else-if="activeItem.kind === 'image'"
              ref="imageWrapRef"
              class="co-gal-image-wrap"
              :class="{
                'is-zoomed': zoom > 1,
                'is-dragging': isDragging,
                'is-loading': !stageImageLoaded,
              }"
            >
              <div
                v-if="!stageImageLoaded"
                class="co-gal-stage-state co-gal-stage-loading-overlay"
                role="status"
                aria-busy="true"
              >
                <ASpin size="large" />
                <p>{{ t("comfy.loadingOutput") }}</p>
              </div>
              <img
                ref="stageImageRef"
                :key="activeItem.id"
                :src="activeItemSrc"
                :alt="activeItem.filename"
                class="co-gal-stage-image"
                :class="{ 'is-pending': !stageImageLoaded }"
                :style="stageImageStyle"
                draggable="false"
                @load="onStageImageLoad"
                @error="onStageImageError(activeItem)"
              />
            </div>

            <!-- Video Player -->
            <div
              v-else-if="activeItem.kind === 'video'"
              class="co-gal-stage-video-wrap"
              :class="{ 'is-single': safeItems.length <= 1 }"
              @pointerdown.stop
              @dblclick.stop
            >
              <ColabOneVideoPlayer
                :key="activeItem.id"
                :src="activeItemSrc"
                :allow-download="allowDownload"
                :keyboard-active="
                  open &&
                  viewMode === 'stage' &&
                  !deleteConfirmOpen &&
                  !refineHandsPopoverOpen
                "
                :arrow-keys-seek="false"
                test-id-prefix="output-gallery-video"
                @error="emit('media-error', activeItem)"
                @retry="emit('retry-load', activeItem)"
              />
            </div>

            <!-- Audio Player -->
            <div v-else class="co-gal-stage-audio">
              <div class="co-gal-audio-emblem">
                <PhWaveform :size="36" weight="duotone" />
              </div>
              <strong class="co-gal-audio-name">{{ activeItem.filename }}</strong>
              <audio
                :key="activeItem.id"
                :src="activeItemSrc"
                controls
                :controlslist="!allowDownload ? 'nodownload' : undefined"
                @error="emit('media-error', activeItem)"
              />
            </div>
          </template>
        </div>

        <button
          v-if="safeItems.length > 1"
          type="button"
          class="co-gal-nav-btn is-next"
          :aria-label="t('outputGallery.nextItem')"
          data-testid="output-gallery-next"
          @click="nextItem"
        >
          <PhCaretRight :size="22" weight="bold" />
        </button>

        <!-- Mobile Floating Zoom Reset Pill (appears when zoomed != 100%) -->
        <button
          v-if="showMobileZoomPill"
          type="button"
          class="co-gal-mobile-zoom-pill"
          :aria-label="t('outputGallery.zoomReset')"
          data-testid="output-gallery-mobile-zoom-pill"
          @click.stop="resetZoom"
        >
          <span>{{ zoomPercentLabel }}</span>
          <PhArrowsIn :size="13" aria-hidden="true" />
        </button>

        <div class="co-gal-keyboard-hint" aria-hidden="true">
          {{ t("outputGallery.keyboardHint") }}
        </div>
      </div>

      <!-- Grid Overview Mode -->
      <div
        v-else
        class="co-gal-grid-overview"
        data-testid="output-gallery-grid"
      >
        <div
          v-for="(item, idx) in safeItems"
          :key="item.id"
          class="co-gal-grid-tile"
          :class="{ 'is-active': idx === activeIndex }"
          :data-testid="`output-gallery-grid-item-${item.id}`"
          @click="selectIndex(idx, true)"
        >
          <div class="co-gal-grid-thumb">
            <span class="co-gal-grid-idx">#{{ idx + 1 }}</span>
            <span
              v-if="isColabOneInspectOutput(item)"
              class="co-gal-grid-inspect-pill"
            >
              {{ t("outputGallery.inspectBadge") }}
            </span>

            <div
              v-if="!checkItemAvailable(item)"
              class="co-gal-grid-placeholder"
            >
              <PhWifiSlash :size="24" weight="duotone" />
              <span>{{ t("outputGallery.itemOfflineNotice") }}</span>
            </div>
            <div
              v-else-if="props.getItemError && props.getItemError(item)"
              class="co-gal-grid-placeholder is-error"
              role="alert"
            >
              <PhWarningCircle :size="22" weight="duotone" />
              <span class="co-gal-grid-error-text">{{
                props.getItemError(item) || t("outputGallery.loadFailedRetry")
              }}</span>
              <AButton
                size="small"
                type="primary"
                ghost
                :data-testid="`output-gallery-grid-retry-${item.id}`"
                @click.stop="emit('retry-load', item)"
              >
                <template #icon><PhArrowsClockwise :size="13" /></template>
                {{ t("outputGallery.retryLoadBtn") }}
              </AButton>
            </div>
            <img
              v-else-if="item.kind === 'image' && getMediaSrc(item)"
              :src="getMediaSrc(item)"
              :alt="item.filename"
              loading="lazy"
              decoding="async"
              @error="emit('media-error', item)"
            />
            <div
              v-else-if="item.kind === 'video'"
              class="co-gal-grid-placeholder"
            >
              <PhVideoCamera :size="26" weight="duotone" />
            </div>
            <div
              v-else-if="item.kind === 'audio'"
              class="co-gal-grid-placeholder"
            >
              <PhWaveform :size="26" weight="duotone" />
            </div>
            <div
              v-else-if="item.kind === 'subtitle'"
              class="co-gal-grid-placeholder"
            >
              <PhClosedCaptioning :size="26" weight="duotone" />
            </div>
            <ColabOneSkeleton
              v-else
              width="100%"
              height="100%"
              :radius="0"
              variant="rect"
              tone="subtle"
            />
          </div>
          <button
            type="button"
            class="co-gal-grid-meta"
            @click.stop="selectIndex(idx, true)"
          >
            <span class="co-gal-grid-name" :title="item.filename">
              {{ item.filename }}
            </span>
            <span class="co-gal-grid-size">{{ formatOutputSize(item.size) }}</span>
          </button>
        </div>
      </div>

      <!-- Bottom Filmstrip (Stage Mode, Multi-Item Albums) -->
      <footer
        v-if="viewMode === 'stage' && safeItems.length > 1"
        ref="filmstripRef"
        class="co-gal-filmstrip"
        data-testid="output-gallery-filmstrip"
      >
        <div class="co-gal-filmstrip-track">
          <button
            v-for="(item, idx) in safeItems"
            :key="item.id"
            :ref="(el) => setThumbRef(item.id, el)"
            type="button"
            class="co-gal-thumb"
            :class="{
              'is-active': idx === activeIndex,
              'is-inspect': isColabOneInspectOutput(item),
            }"
            :title="item.filename"
            :aria-label="`${idx + 1}: ${item.filename}`"
            :aria-current="idx === activeIndex ? 'true' : undefined"
            @click="selectIndex(idx)"
          >
            <img
              v-if="
                item.kind === 'image' &&
                checkItemAvailable(item) &&
                !(props.getItemError && props.getItemError(item)) &&
                getMediaSrc(item)
              "
              :src="getMediaSrc(item)"
              :alt="item.filename"
              loading="lazy"
              decoding="async"
              @error="emit('media-error', item)"
            />
            <span v-else-if="!checkItemAvailable(item)" class="co-gal-thumb-icon">
              <PhWifiSlash :size="18" />
            </span>
            <span
              v-else-if="props.getItemError && props.getItemError(item)"
              class="co-gal-thumb-icon"
            >
              <PhWarningCircle :size="18" />
            </span>
            <span v-else-if="item.kind === 'video'" class="co-gal-thumb-icon">
              <PhVideoCamera :size="18" />
            </span>
            <span v-else-if="item.kind === 'audio'" class="co-gal-thumb-icon">
              <PhWaveform :size="18" />
            </span>
            <span v-else-if="item.kind === 'subtitle'" class="co-gal-thumb-icon">
              <PhClosedCaptioning :size="18" />
            </span>
            <span v-else class="co-gal-thumb-icon">
              <PhImage :size="18" />
            </span>

            <span class="co-gal-thumb-index">{{ idx + 1 }}</span>
            <span
              v-if="isColabOneInspectOutput(item)"
              class="co-gal-thumb-inspect-dot"
              :title="t('outputGallery.inspectBadge')"
            />
          </button>
        </div>
      </footer>
    </div>
  </AModal>
</template>

<style>
.co-gallery-modal-wrap .ant-modal {
  max-width: 1480px;
  padding-bottom: 0;
}

.co-gallery-modal-wrap .ant-modal-content {
  padding: 0 !important;
  border-radius: 16px;
  overflow: hidden;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.36);
}

.co-gallery-modal-wrap .ant-modal-content:has(.co-gal-modal.is-pull-dismissing) {
  background: transparent !important;
  box-shadow: none !important;
  border-color: transparent !important;
}

.co-gallery-modal-wrap .ant-modal-body {
  padding: 0 !important;
}

@media (max-width: 720px),
  (hover: none) and (pointer: coarse) and (max-height: 540px) {
  body .ant-modal-wrap.co-gallery-modal-wrap {
    overflow: hidden;
  }

  body .ant-modal-wrap.co-gallery-modal-wrap .ant-modal {
    width: 100vw !important;
    max-width: 100vw !important;
    margin: 0 !important;
    top: 0 !important;
    padding: 0 !important;
  }

  body .ant-modal-wrap.co-gallery-modal-wrap .ant-modal-content {
    border-radius: 0 !important;
    border: 0 !important;
    box-shadow: none !important;
    background: transparent !important;
  }
}
</style>

<style scoped>
.co-gal-modal {
  display: flex;
  flex-direction: column;
  height: min(90vh, 920px);
  min-height: min(460px, 90vh);
  min-height: min(460px, 90dvh);
  background: var(--co-surface);
  color: var(--co-text);
  overflow: hidden;
}

/* Header Toolbar */
.co-gal-modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  flex-shrink: 0;
  flex-wrap: wrap;
}

.co-gal-modal-title-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1 1 220px;
}

.co-gal-modal-title-line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: nowrap;
}

.co-gal-modal-title {
  margin: 0;
  flex: 0 1 auto;
  min-width: 0;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: min(340px, 100%);
}

.co-gal-modal-counter {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 9px;
  border-radius: 9999px;
  background: var(--co-track);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-secondary-text);
  font-family: var(--co-font-mono);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}

.co-gal-inspect-tag {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 18px;
  white-space: nowrap;
  flex-shrink: 0;
  border-radius: var(--co-radius-pill);
}

.co-gal-modal-meta-line {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  font-size: 12px;
  color: var(--co-muted);
}

.co-gal-modal-filename {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: min(340px, 100%);
  font-family: var(--co-font-mono);
}

.co-gal-modal-dot {
  opacity: 0.6;
}

.co-gal-modal-size {
  flex-shrink: 0;
  font-variant-numeric: tabular-nums;
}

.co-gal-modal-controls {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.co-gal-mode-switch {
  flex-shrink: 0;
}

.co-gal-zoom-group {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px 4px;
  border-radius: 10px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
}

.co-gal-tool-btn {
  width: 28px;
  height: 28px;
  padding: 0;
  color: var(--co-secondary-text);
}

.co-gal-tool-btn:hover:not(:disabled) {
  color: var(--co-text);
  background: var(--co-soft-hover);
}

.co-gal-zoom-pct {
  min-width: 48px;
  height: 26px;
  padding: 0 6px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--co-text);
  font-family: var(--co-font-mono);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
  transition: background-color 0.14s ease;
}

.co-gal-zoom-pct:hover {
  background: var(--co-soft-hover);
}

.co-gal-action-group {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.co-gal-close-btn {
  width: 30px;
  height: 30px;
  padding: 0;
  color: var(--co-secondary-text);
}

.co-gal-close-btn:hover {
  color: var(--co-text);
  background: var(--co-soft-hover);
}

/* Stage Viewport */
.co-gal-stage {
  --co-gal-stage-bg: var(--co-subtle);
  position: relative;
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--co-gal-stage-bg);
  overflow: hidden;
  user-select: none;
  touch-action: none;
}

:root[data-theme="dark"] .co-gal-stage {
  --co-gal-stage-bg: #0c0e13;
}

.co-gal-modal.is-download-protected img,
.co-gal-modal.is-download-protected video,
.co-gal-modal.is-download-protected audio,
.co-gal-stage.is-download-protected {
  -webkit-touch-callout: none;
  -webkit-user-select: none;
  user-select: none;
}

.co-gal-stage-viewport {
  width: 100%;
  height: 100%;
  padding: 20px 64px 36px;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  will-change: transform;
}

.co-gal-image-wrap {
  position: relative;
  width: 100%;
  height: 100%;
  max-width: 100%;
  max-height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: zoom-in;
  touch-action: none;
}

.co-gal-stage-loading-overlay {
  position: absolute;
  inset: 0;
  z-index: 2;
  pointer-events: none;
}

.co-gal-stage-image.is-pending {
  opacity: 0;
}

.co-gal-image-wrap.is-zoomed {
  cursor: grab;
}

.co-gal-image-wrap.is-dragging {
  cursor: grabbing;
}

.co-gal-stage-image {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  display: block;
  border-radius: 6px;
  box-shadow: 0 8px 30px rgba(15, 23, 42, 0.14);
  background-color: #ffffff;
  background-image:
    linear-gradient(45deg, rgba(148, 163, 184, 0.16) 25%, transparent 25%),
    linear-gradient(-45deg, rgba(148, 163, 184, 0.16) 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, rgba(148, 163, 184, 0.16) 75%),
    linear-gradient(-45deg, transparent 75%, rgba(148, 163, 184, 0.16) 75%);
  background-size: 16px 16px;
  background-position:
    0 0,
    0 8px,
    8px -8px,
    -8px 0;
  will-change: transform;
}

:root[data-theme="dark"] .co-gal-stage-image {
  background-color: #161820;
  box-shadow: 0 12px 42px rgba(0, 0, 0, 0.52);
  background-image:
    linear-gradient(45deg, rgba(255, 255, 255, 0.06) 25%, transparent 25%),
    linear-gradient(-45deg, rgba(255, 255, 255, 0.06) 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, rgba(255, 255, 255, 0.06) 75%),
    linear-gradient(-45deg, transparent 75%, rgba(255, 255, 255, 0.06) 75%);
}

.co-gal-stage-video-wrap {
  width: min(100%, 1080px);
  height: 100%;
  max-width: 100%;
  max-height: 100%;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  border-radius: 10px;
  overflow: hidden;
  background: #000000;
  box-shadow: 0 10px 32px rgba(0, 0, 0, 0.28);
  touch-action: auto;
}

.co-gal-stage-video-wrap.is-single {
  width: min(100%, 1160px);
  height: 100%;
}

.co-gal-stage-video-wrap > * {
  flex: 1 1 auto;
  min-height: 0;
  width: 100%;
  height: 100%;
}

.co-gal-stage-audio {
  width: min(460px, 100%);
  padding: 28px 24px;
  box-sizing: border-box;
  border-radius: 16px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  box-shadow: var(--co-card-shadow);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 14px;
  touch-action: auto;
}

.co-gal-audio-emblem {
  width: 64px;
  height: 64px;
  border-radius: 18px;
  background: var(--co-selected);
  color: var(--co-accent);
  display: grid;
  place-items: center;
}

.co-gal-audio-name {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--co-text);
  word-break: break-all;
  text-align: center;
}

.co-gal-stage-audio audio {
  width: 100%;
}

.co-gal-stage-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: var(--co-secondary-text);
  text-align: center;
  padding: 24px;
}

.co-gal-stage-state p {
  margin: 0;
  font-size: 13.5px;
}

.co-gal-state-icon {
  color: var(--co-muted);
}

/* Floating Prev / Next Buttons */
.co-gal-nav-btn {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  z-index: 4;
  width: 42px;
  height: 42px;
  padding: 0;
  border-radius: 9999px;
  border: 1px solid var(--co-border);
  background: color-mix(in srgb, var(--co-surface) 88%, transparent);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  color: var(--co-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  box-shadow: 0 4px 16px rgba(15, 23, 42, 0.14);
  transition:
    background-color 0.15s ease,
    border-color 0.15s ease,
    transform 0.12s ease;
}

.co-gal-nav-btn svg {
  flex-shrink: 0;
}

.co-gal-nav-btn.is-prev {
  left: 14px;
}

.co-gal-nav-btn.is-next {
  right: 14px;
}

.co-gal-nav-btn:hover {
  background: var(--co-surface);
  border-color: var(--co-accent);
  color: var(--co-accent);
}

.co-gal-nav-btn:active {
  transform: translateY(-50%) scale(0.94);
}

.co-gal-nav-btn:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: 2px;
}

.co-gal-keyboard-hint {
  position: absolute;
  bottom: 10px;
  right: 14px;
  padding: 3px 10px;
  border-radius: 9999px;
  background: color-mix(in srgb, var(--co-surface) 78%, transparent);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-muted);
  font-size: 11.5px;
  pointer-events: none;
}

.co-gal-mobile-zoom-pill {
  display: none;
  position: absolute;
  left: 50%;
  bottom: 14px;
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

.co-gal-mobile-zoom-pill:active {
  transform: translateX(-50%) scale(0.95);
}

/* Grid Overview Mode */
.co-gal-grid-overview {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 18px 20px 24px;
  background: var(--co-subtle);
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(186px, 1fr));
  grid-auto-rows: max-content;
  gap: 14px;
  align-content: start;
}

.co-gal-grid-tile {
  display: flex;
  flex-direction: column;
  align-self: start;
  min-width: 0;
  padding: 0;
  border-radius: 12px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  overflow: hidden;
  cursor: pointer;
  text-align: left;
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease,
    transform 0.12s ease;
}

.co-gal-grid-tile:hover {
  border-color: var(--co-accent);
  box-shadow: var(--co-card-shadow-hover);
  transform: translateY(-1px);
}

.co-gal-grid-tile.is-active {
  border-color: var(--co-accent);
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-gal-grid-thumb {
  position: relative;
  flex: 0 0 auto;
  width: 100%;
  aspect-ratio: 4 / 3;
  background: var(--co-track);
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}

.co-gal-grid-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.co-gal-grid-idx {
  position: absolute;
  top: 7px;
  left: 7px;
  z-index: 2;
  padding: 1px 7px;
  border-radius: 9999px;
  background: rgba(15, 23, 42, 0.72);
  color: #ffffff;
  font-family: var(--co-font-mono);
  font-size: 11px;
  font-weight: 600;
}

.co-gal-grid-inspect-pill {
  position: absolute;
  top: 7px;
  right: 7px;
  z-index: 2;
  padding: 1px 7px;
  border-radius: 9999px;
  background: #b45309;
  color: #ffffff;
  font-size: 10.5px;
  font-weight: 600;
}

.co-gal-grid-placeholder {
  width: 100%;
  height: 100%;
  padding: 12px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: var(--co-muted);
  font-size: 11.5px;
  text-align: center;
}

.co-gal-grid-placeholder.is-error {
  color: var(--co-secondary-text);
}

.co-gal-grid-error-text {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  max-width: 100%;
  word-break: break-word;
}

.co-gal-grid-meta {
  width: 100%;
  border: 0;
  background: transparent;
  cursor: pointer;
  text-align: left;
  padding: 9px 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.co-gal-grid-meta:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: -2px;
}

.co-gal-grid-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  font-weight: 500;
  color: var(--co-text);
}

.co-gal-grid-size {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--co-muted);
  font-variant-numeric: tabular-nums;
}

/* Bottom Thumbnail Filmstrip */
.co-gal-filmstrip {
  flex-shrink: 0;
  padding: 10px 16px;
  border-top: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  overflow-x: auto;
  overflow-y: hidden;
  overscroll-behavior-x: contain;
}

.co-gal-filmstrip-track {
  display: flex;
  align-items: center;
  justify-content: safe center;
  gap: 8px;
  min-width: max-content;
  padding: 2px 0;
}

.co-gal-thumb {
  position: relative;
  width: 62px;
  height: 62px;
  padding: 0;
  border-radius: 10px;
  border: 2px solid transparent;
  background: var(--co-track);
  overflow: hidden;
  cursor: pointer;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  opacity: 0.74;
  transition:
    opacity 0.14s ease,
    border-color 0.14s ease,
    transform 0.12s ease;
}

.co-gal-thumb:hover {
  opacity: 0.96;
}

.co-gal-thumb.is-active {
  opacity: 1;
  border-color: var(--co-accent);
  box-shadow: 0 0 0 2px var(--co-focus-ring);
}

.co-gal-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.co-gal-thumb-icon {
  color: var(--co-muted);
  display: grid;
  place-items: center;
}

.co-gal-thumb-index {
  position: absolute;
  bottom: 3px;
  left: 4px;
  padding: 0 4px;
  border-radius: 4px;
  background: rgba(15, 23, 42, 0.72);
  color: #ffffff;
  font-family: var(--co-font-mono);
  font-size: 10px;
  font-weight: 600;
  line-height: 14px;
}

.co-gal-thumb-inspect-dot {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 7px;
  height: 7px;
  border-radius: 9999px;
  background: #f59e0b;
  box-shadow: 0 0 0 1.5px rgba(255, 255, 255, 0.9);
}

.co-gal-modal.is-pull-dismissing .co-gal-modal-header,
.co-gal-modal.is-pull-dismissing .co-gal-filmstrip {
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.16s ease;
}

@media (max-width: 720px),
  (hover: none) and (pointer: coarse) and (max-height: 540px) {
  .co-gal-modal {
    position: relative;
    width: 100vw;
    height: 100vh;
    height: 100dvh;
    min-height: 0;
  }

  .co-gal-modal-header {
    position: relative;
    padding: calc(10px + var(--co-safe-top, 0px))
      calc(12px + var(--co-safe-right, 0px)) 10px
      calc(12px + var(--co-safe-left, 0px));
    gap: 8px;
    transition:
      transform 0.22s cubic-bezier(0.16, 1, 0.3, 1),
      opacity 0.2s ease;
  }

  .co-gal-modal.is-stage-mode .co-gal-modal-header {
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    z-index: 8;
    background: color-mix(in srgb, var(--co-surface) 88%, transparent);
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
  }

  .co-gal-modal.is-stage-mode .co-gal-filmstrip {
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

  .co-gal-modal.is-mobile-immersive .co-gal-modal-header,
  .co-gal-modal.is-pull-dismissing .co-gal-modal-header {
    transform: translateY(-100%);
    opacity: 0;
    pointer-events: none;
  }

  .co-gal-modal.is-mobile-immersive .co-gal-filmstrip,
  .co-gal-modal.is-pull-dismissing .co-gal-filmstrip {
    transform: translateY(100%);
    opacity: 0;
    pointer-events: none;
  }

  .co-gal-modal-title-group {
    flex: 1 1 100%;
    min-width: 0;
    min-height: 28px;
    justify-content: center;
    padding-right: 40px;
  }

  .co-gal-close-btn {
    position: absolute;
    top: calc(8px + var(--co-safe-top, 0px));
    right: calc(8px + var(--co-safe-right, 0px));
    width: 34px;
    height: 34px;
    z-index: 2;
  }

  .co-gal-modal-controls {
    width: 100%;
    justify-content: space-between;
    gap: 8px;
  }

  .co-gal-zoom-group,
  .co-gal-nav-btn,
  .co-gal-btn-label,
  .co-gal-keyboard-hint {
    display: none !important;
  }

  .co-gal-action-group {
    margin-left: auto;
    gap: 8px;
  }

  .co-gal-action-group:not(:has(> :not(.co-gal-close-btn))) {
    display: contents;
  }

  .co-gal-modal-controls:not(
      :has(> :not(.co-gal-action-group):not(.co-gal-zoom-group))
    ):not(:has(.co-gal-action-group > :not(.co-gal-close-btn))) {
    display: contents;
  }

  .co-gal-action-group :deep(.ant-btn:not(.co-gal-close-btn)) {
    width: 34px;
    min-width: 34px;
    height: 32px;
    padding-inline: 0 !important;
    gap: 0;
  }

  .co-gal-stage-viewport {
    padding: 0;
  }

  .co-gal-stage-image {
    border-radius: 0;
    box-shadow: none;
  }

  .co-gal-modal.is-stage-mode.is-video-stage .co-gal-modal-header {
    position: relative;
    top: auto;
    left: auto;
    right: auto;
    flex: 0 0 auto;
    background: var(--co-surface);
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
  }

  .co-gal-modal.is-stage-mode.is-video-stage .co-gal-filmstrip {
    position: relative;
    bottom: auto;
    left: auto;
    right: auto;
    flex: 0 0 auto;
    background: var(--co-surface);
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
  }

  .co-gal-stage-video-wrap,
  .co-gal-stage-video-wrap.is-single {
    width: calc(100% - 16px);
    height: calc(100% - 16px);
    max-height: 100%;
    border-radius: 8px;
  }

  .co-gal-stage-audio {
    margin-inline: 16px;
    padding: 20px 14px;
    gap: 10px;
  }

  .co-gal-mobile-zoom-pill {
    display: inline-flex;
    bottom: calc(18px + var(--co-safe-bottom, 0px));
  }

  .co-gal-modal.has-filmstrip:not(.is-mobile-immersive):not(.is-pull-dismissing)
    .co-gal-mobile-zoom-pill {
    bottom: calc(86px + var(--co-safe-bottom, 0px));
  }

  .co-gal-modal.is-pull-dismissing .co-gal-mobile-zoom-pill {
    opacity: 0;
    pointer-events: none;
  }

  .co-gal-thumb {
    width: 52px;
    height: 52px;
    border-radius: 8px;
  }

  .co-gal-grid-overview {
    padding: 12px 12px calc(24px + var(--co-safe-bottom, 0px));
    gap: 10px;
  }
}

@media (max-width: 720px) {
  .co-gal-grid-overview {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 420px) {
  .co-gal-modal-header {
    padding: calc(8px + var(--co-safe-top, 0px))
      calc(10px + var(--co-safe-right, 0px)) 8px
      calc(10px + var(--co-safe-left, 0px));
    gap: 6px;
  }

  .co-gal-modal-title {
    font-size: 14px;
    line-height: 1.25;
  }

  .co-gal-modal-counter {
    height: 20px;
    padding: 0 7px;
    font-size: 11px;
  }

  .co-gal-modal-controls {
    gap: 6px;
  }

  .co-gal-mode-switch :deep(.ant-segmented-item-label) {
    padding-inline: 8px;
    font-size: 12px;
  }

  .co-gal-action-group {
    gap: 6px;
  }

  .co-gal-action-group :deep(.ant-btn:not(.co-gal-close-btn)) {
    width: 32px;
    min-width: 32px;
    height: 30px;
  }
}

:root[data-motion="reduce"] .co-gal-modal-header,
:root[data-motion="reduce"] .co-gal-filmstrip,
:root[data-motion="reduce"] .co-gal-mobile-zoom-pill {
  transition: opacity 0.14s ease !important;
}

.co-gal-refine-pop {
  width: min(288px, calc(100vw - 48px));
  max-width: 100%;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-gal-refine-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-gal-refine-title {
  font-size: 13px;
  font-weight: 700;
  color: var(--co-text);
}

.co-gal-refine-badge {
  font-size: 10.5px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(22, 119, 255, 0.12);
  color: var(--co-accent, #1677ff);
}

.co-gal-refine-desc {
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-secondary-text);
}

.co-gal-refine-providers {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}

.co-gal-refine-pill {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  overflow: hidden;
  padding: 7px 8px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  text-align: left;
  cursor: pointer;
}

.co-gal-refine-pill.is-selected {
  border-color: var(--co-accent, #1677ff);
  box-shadow: 0 0 0 1px var(--co-accent, #1677ff);
  background: rgba(22, 119, 255, 0.08);
}

.co-gal-refine-pill-name {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  font-weight: 700;
}

.co-gal-refine-pill-sub {
  font-size: 10.5px;
  color: var(--co-secondary-text);
}

.co-gal-refine-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-gal-refine-select {
  width: 100%;
}

.co-gal-refine-foot {
  padding-top: 2px;
}
</style>
