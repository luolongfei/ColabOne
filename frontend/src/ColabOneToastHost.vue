<script setup lang="ts">
import {
  computed,
  onMounted,
  onUnmounted,
  reactive,
  ref,
  watch,
} from "vue";
import {
  PhCheckCircle,
  PhInfo,
  PhWarningCircle,
  PhX,
  PhXCircle,
} from "@phosphor-icons/vue";
import { t } from "./i18n";
import ColabOnePrivacyText from "./ColabOnePrivacyText.vue";
import {
  colabOnePrivacyActive,
  segmentColabOnePrivacyText,
  type ColabOnePrivacyContext,
} from "./colabOnePrivacy";
import {
  COLABONE_INTERACTIVE_POPUP_SELECTOR,
  hasColabOneVisibleInteractivePopup,
  measureColabOneTopmostOverlaySurface,
  resolveColabOneOverlayToastPlacement,
  resolveColabOneToastText,
  type ColabOneResolvedOverlayToastPlacement,
  type ColabOneToastItem,
} from "./colabOneToast";

const props = withDefaults(
  defineProps<{
    items: readonly ColabOneToastItem[];
    placement?: "top" | "bottom";
    topOffsetPx?: number;
    leftOffsetPx?: number;
    rightOffsetPx?: number;
    privacyContext?: ColabOnePrivacyContext;
  }>(),
  {
    placement: "top",
    topOffsetPx: 112,
    leftOffsetPx: 0,
    rightOffsetPx: 0,
    privacyContext: undefined,
  },
);

const emit = defineEmits<{
  pause: [id: number];
  resume: [id: number];
  dismiss: [id: number];
}>();

const hoveredIds = reactive(new Set<number>());
const focusedIds = reactive(new Set<number>());
const hostRef = ref<HTMLElement | null>(null);
const overlayPlacement = ref<ColabOneResolvedOverlayToastPlacement | null>(null);
const overlaySurfaceKind = ref<"modal" | "drawer" | null>(null);
const underInteractivePopup = ref(false);
const politeAnnouncement = ref("");
const assertiveAnnouncement = ref("");
const announcedRevisions = new Map<number, number>();
let politeToggle = false;
let assertiveToggle = false;

const OVERLAY_CONTAINER_SELECTOR = [
  ".ant-modal-root",
  ".ant-modal-wrap",
  ".ant-modal",
  ".ant-modal-content",
  ".ant-modal-header",
  ".ant-drawer",
  ".ant-drawer-content-wrapper",
  ".ant-drawer-content",
  ".ant-drawer-header",
  ".co-pose3d-backdrop",
  ".co-pose3d-dialog",
  ".co-pose3d-header",
  ".co-gal-modal",
  ".co-gal-modal-header",
  ".co-lightbox-modal",
  ".co-lightbox-header",
  "#activity-panel",
  ".co-log-mobile-bar",
].join(", ");

const OVERLAY_PORTAL_PARENT_SELECTOR =
  ".ant-modal-root, .ant-modal-wrap, .ant-drawer";

let bodyChildObserver: MutationObserver | null = null;
let portalObserver: MutationObserver | null = null;
let appOverlayObserver: MutationObserver | null = null;
let observedPortals = new WeakSet<Element>();
let appObserverConnected = false;
let surfaceSyncRaf: number | null = null;

function isOverlayContainerNode(node: Node | null): boolean {
  if (!node || typeof Element === "undefined" || !(node instanceof Element)) {
    return false;
  }
  if (hostRef.value && hostRef.value.contains(node)) return false;
  return node.matches(OVERLAY_CONTAINER_SELECTOR);
}

function isInteractivePopupNode(node: Node | null): boolean {
  if (!node || typeof Element === "undefined" || !(node instanceof Element)) {
    return false;
  }
  if (hostRef.value && hostRef.value.contains(node)) return false;
  return node.matches(COLABONE_INTERACTIVE_POPUP_SELECTOR);
}

function isRelevantChildMutationNode(node: Node | null, parent: Node | null): boolean {
  if (!node || typeof Element === "undefined" || !(node instanceof Element)) {
    return false;
  }
  if (hostRef.value && hostRef.value.contains(node)) return false;
  if (node.matches(OVERLAY_CONTAINER_SELECTOR)) return true;
  // Ant Design Vue teleports modals/drawers inside bare wrapper <div>s directly under document.body.
  if (parent === document.body) {
    return Boolean(node.querySelector(OVERLAY_CONTAINER_SELECTOR));
  }
  return false;
}

function isRelevantPopupChildMutationNode(node: Node | null): boolean {
  if (!node || typeof Element === "undefined" || !(node instanceof Element)) {
    return false;
  }
  if (hostRef.value && hostRef.value.contains(node)) return false;
  if (node.matches(COLABONE_INTERACTIVE_POPUP_SELECTOR)) return true;
  if (node.childElementCount > 0) {
    return Boolean(node.querySelector(COLABONE_INTERACTIVE_POPUP_SELECTOR));
  }
  return false;
}

function releaseHoveredToastHolds() {
  if (hoveredIds.size === 0) return;
  const ids = Array.from(hoveredIds);
  hoveredIds.clear();
  for (const id of ids) {
    syncHoldState(id);
  }
}

function syncInteractivePopupStacking() {
  if (typeof window === "undefined" || typeof document === "undefined") {
    if (underInteractivePopup.value) underInteractivePopup.value = false;
    return;
  }
  const next = hasColabOneVisibleInteractivePopup(document, window);
  if (underInteractivePopup.value !== next) {
    underInteractivePopup.value = next;
    if (next) {
      releaseHoveredToastHolds();
    }
  }
}

function syncTopmostOverlayPlacement() {
  syncInteractivePopupStacking();
  if (
    props.placement !== "top" ||
    typeof window === "undefined" ||
    typeof document === "undefined"
  ) {
    if (overlayPlacement.value !== null) overlayPlacement.value = null;
    if (overlaySurfaceKind.value !== null) overlaySurfaceKind.value = null;
    return;
  }
  const surface = measureColabOneTopmostOverlaySurface(document, window);
  if (!surface) {
    if (overlayPlacement.value !== null) overlayPlacement.value = null;
    if (overlaySurfaceKind.value !== null) overlaySurfaceKind.value = null;
    return;
  }
  if (overlaySurfaceKind.value !== surface.kind) {
    overlaySurfaceKind.value = surface.kind;
  }
  const next = resolveColabOneOverlayToastPlacement({
    surface,
    viewportWidth: window.innerWidth,
    viewportHeight: window.innerHeight,
  });
  const prev = overlayPlacement.value;
  if (
    !prev ||
    prev.leftOffsetPx !== next.leftOffsetPx ||
    prev.rightOffsetPx !== next.rightOffsetPx ||
    prev.topOffsetPx !== next.topOffsetPx
  ) {
    overlayPlacement.value = next;
  }
}

function scheduleTopmostOverlaySync() {
  if (typeof window === "undefined") return;
  if (surfaceSyncRaf !== null) return;
  surfaceSyncRaf = window.requestAnimationFrame(() => {
    surfaceSyncRaf = null;
    syncTopmostOverlayPlacement();
  });
}

function onOverlayMotionEnd(event: Event) {
  const target = event.target as Node | null;
  if (isInteractivePopupNode(target)) {
    syncInteractivePopupStacking();
  }
  if (isOverlayContainerNode(target)) {
    scheduleTopmostOverlaySync();
  }
}

function handleSurfaceMutations(records: MutationRecord[]) {
  let overlayChanged = false;
  let popupChanged = false;
  for (const rec of records) {
    if (rec.type === "attributes") {
      if (!overlayChanged && isOverlayContainerNode(rec.target)) {
        overlayChanged = true;
      }
      if (!popupChanged && isInteractivePopupNode(rec.target)) {
        popupChanged = true;
      }
      if (overlayChanged && popupChanged) break;
      continue;
    }
    if (rec.type === "childList") {
      if (
        !overlayChanged &&
        rec.target instanceof Element &&
        rec.target.matches(OVERLAY_PORTAL_PARENT_SELECTOR)
      ) {
        overlayChanged = true;
      }
      for (const added of rec.addedNodes) {
        if (!overlayChanged && isRelevantChildMutationNode(added, rec.target)) {
          overlayChanged = true;
        }
        if (!popupChanged && isRelevantPopupChildMutationNode(added)) {
          popupChanged = true;
        }
        if (overlayChanged && popupChanged) break;
      }
      if (!(overlayChanged && popupChanged)) {
        for (const removed of rec.removedNodes) {
          if (
            !overlayChanged &&
            isRelevantChildMutationNode(removed, rec.target)
          ) {
            overlayChanged = true;
          }
          if (!popupChanged && isRelevantPopupChildMutationNode(removed)) {
            popupChanged = true;
          }
          if (overlayChanged && popupChanged) break;
        }
      }
      if (overlayChanged && popupChanged) break;
    }
  }
  if (popupChanged) {
    syncInteractivePopupStacking();
  }
  if (overlayChanged) {
    scheduleTopmostOverlaySync();
  }
}

const PORTAL_OBSERVER_OPTIONS: MutationObserverInit = {
  childList: true,
  subtree: true,
  attributes: true,
  attributeFilter: ["class", "style", "data-co-safari-inert-popup"],
};

function observePortalElement(node: Node) {
  if (
    !portalObserver ||
    typeof Element === "undefined" ||
    !(node instanceof Element)
  ) {
    return;
  }
  if (node.id === "app") return;
  if (hostRef.value && (node === hostRef.value || hostRef.value.contains(node))) {
    return;
  }
  if (observedPortals.has(node)) return;
  observedPortals.add(node);
  portalObserver.observe(node, PORTAL_OBSERVER_OPTIONS);
}

function syncAppOverlayObserver(active: boolean) {
  if (typeof document === "undefined" || !appOverlayObserver) return;
  if (active) {
    if (appObserverConnected) return;
    const appRoot = document.getElementById("app");
    if (!appRoot) return;
    appOverlayObserver.observe(appRoot, PORTAL_OBSERVER_OPTIONS);
    appObserverConnected = true;
  } else if (appObserverConnected) {
    appOverlayObserver.disconnect();
    appObserverConnected = false;
  }
}

function onWindowBlur() {
  releaseHoveredToastHolds();
}

function onDocumentVisibilityChange() {
  if (typeof document !== "undefined" && document.visibilityState === "hidden") {
    releaseHoveredToastHolds();
  }
}

onMounted(() => {
  syncTopmostOverlayPlacement();
  if (typeof window === "undefined" || typeof document === "undefined") return;
  window.addEventListener("resize", scheduleTopmostOverlaySync, {
    passive: true,
  });
  window.addEventListener("blur", onWindowBlur);
  document.addEventListener("visibilitychange", onDocumentVisibilityChange);
  document.addEventListener("transitionend", onOverlayMotionEnd, true);
  document.addEventListener("animationend", onOverlayMotionEnd, true);
  if (typeof MutationObserver !== "undefined" && document.body) {
    portalObserver = new MutationObserver(handleSurfaceMutations);
    appOverlayObserver = new MutationObserver(handleSurfaceMutations);
    for (const child of Array.from(document.body.children)) {
      observePortalElement(child);
    }
    bodyChildObserver = new MutationObserver((records) => {
      for (const rec of records) {
        for (const added of rec.addedNodes) {
          observePortalElement(added);
        }
      }
      handleSurfaceMutations(records);
    });
    bodyChildObserver.observe(document.body, { childList: true });
    syncAppOverlayObserver(props.items.length > 0);
  }
});

onUnmounted(() => {
  if (surfaceSyncRaf !== null && typeof window !== "undefined") {
    window.cancelAnimationFrame(surfaceSyncRaf);
    surfaceSyncRaf = null;
  }
  if (typeof window !== "undefined") {
    window.removeEventListener("resize", scheduleTopmostOverlaySync);
    window.removeEventListener("blur", onWindowBlur);
  }
  if (typeof document !== "undefined") {
    document.removeEventListener("visibilitychange", onDocumentVisibilityChange);
    document.removeEventListener("transitionend", onOverlayMotionEnd, true);
    document.removeEventListener("animationend", onOverlayMotionEnd, true);
  }
  bodyChildObserver?.disconnect();
  bodyChildObserver = null;
  portalObserver?.disconnect();
  portalObserver = null;
  appOverlayObserver?.disconnect();
  appOverlayObserver = null;
  appObserverConnected = false;
  observedPortals = new WeakSet<Element>();
});

watch(
  () => [
    props.items.length,
    props.placement,
    props.topOffsetPx,
    props.leftOffsetPx,
    props.rightOffsetPx,
  ],
  () => {
    syncAppOverlayObserver(props.items.length > 0);
    syncTopmostOverlayPlacement();
  },
  { flush: "post" },
);

function formatAnnouncementText(item: ColabOneToastItem): string {
  const raw = resolveColabOneToastText(item);
  if (!colabOnePrivacyActive.value) return raw;
  return segmentColabOnePrivacyText(raw, props.privacyContext)
    .map((seg) => seg.text)
    .join("");
}

watch(
  () => props.items.map((item) => `${item.id}:${item.revision}`),
  () => {
    const activeIds = new Set<number>();
    let hasPolite = false;
    let hasAssertive = false;
    let latestPolite: ColabOneToastItem | null = null;
    let latestAssertive: ColabOneToastItem | null = null;

    for (const item of props.items) {
      activeIds.add(item.id);
      const assertive = isAssertive(item);
      if (assertive) {
        hasAssertive = true;
      } else {
        hasPolite = true;
      }
      const prevRev = announcedRevisions.get(item.id);
      if (prevRev !== item.revision) {
        announcedRevisions.set(item.id, item.revision);
        if (assertive) {
          latestAssertive = item;
        } else {
          latestPolite = item;
        }
      }
    }

    for (const id of Array.from(announcedRevisions.keys())) {
      if (!activeIds.has(id)) {
        announcedRevisions.delete(id);
      }
    }

    if (!hasPolite) {
      politeAnnouncement.value = "";
    } else if (latestPolite) {
      const next = formatAnnouncementText(latestPolite);
      politeToggle = !politeToggle;
      politeAnnouncement.value =
        politeAnnouncement.value === next
          ? `${next}${politeToggle ? "\u200B" : ""}`
          : next;
    }

    if (!hasAssertive) {
      assertiveAnnouncement.value = "";
    } else if (latestAssertive) {
      const next = formatAnnouncementText(latestAssertive);
      assertiveToggle = !assertiveToggle;
      assertiveAnnouncement.value =
        assertiveAnnouncement.value === next
          ? `${next}${assertiveToggle ? "\u200B" : ""}`
          : next;
    }
  },
  { immediate: true, flush: "post" },
);

watch(
  () => props.items,
  (list) => {
    const activeIds = new Set(list.map((item) => item.id));
    for (const id of Array.from(hoveredIds)) {
      if (!activeIds.has(id)) hoveredIds.delete(id);
    }
    for (const id of Array.from(focusedIds)) {
      if (!activeIds.has(id)) focusedIds.delete(id);
    }
  },
  { flush: "post" },
);

const effectiveSurfaceKind = computed<"modal" | "drawer" | "workspace">(
  () => overlaySurfaceKind.value ?? "workspace",
);

const hostStyle = computed(() => {
  const style: Record<string, string> = {};
  const activeOverlay =
    props.placement === "top" ? overlayPlacement.value : null;
  const resolvedTop = activeOverlay
    ? activeOverlay.topOffsetPx
    : props.topOffsetPx;
  const resolvedLeft = activeOverlay
    ? activeOverlay.leftOffsetPx
    : props.leftOffsetPx;
  const resolvedRight = activeOverlay
    ? activeOverlay.rightOffsetPx
    : props.rightOffsetPx;

  if (props.placement === "top" && Number.isFinite(resolvedTop)) {
    style["--co-toast-top-offset"] = `${Math.max(12, Math.round(resolvedTop))}px`;
  }
  if (Number.isFinite(resolvedLeft) && resolvedLeft > 0) {
    style["--co-toast-left-offset"] = `${Math.round(resolvedLeft)}px`;
  }
  if (Number.isFinite(resolvedRight) && resolvedRight > 0) {
    style["--co-toast-right-offset"] = `${Math.round(resolvedRight)}px`;
  }
  return Object.keys(style).length ? style : undefined;
});

function hasActiveItem(id: number): boolean {
  return props.items.some((item) => item.id === id);
}

function syncHoldState(id: number) {
  if (!hasActiveItem(id)) {
    hoveredIds.delete(id);
    focusedIds.delete(id);
    return;
  }
  if (hoveredIds.has(id) || focusedIds.has(id)) {
    emit("pause", id);
  } else {
    emit("resume", id);
  }
}

function onPointerEnter(id: number, event?: PointerEvent) {
  if (event?.pointerType === "touch") return;
  if (!hasActiveItem(id)) return;
  hoveredIds.add(id);
  syncHoldState(id);
}

function onPointerLeave(id: number) {
  hoveredIds.delete(id);
  syncHoldState(id);
}

function onFocusIn(id: number) {
  if (!hasActiveItem(id)) return;
  focusedIds.add(id);
  syncHoldState(id);
}

function onFocusOut(id: number, event: FocusEvent) {
  const current = event.currentTarget as HTMLElement | null;
  const next = event.relatedTarget as Node | null;
  if (current && next && current.contains(next)) return;
  focusedIds.delete(id);
  syncHoldState(id);
}

function onDismiss(id: number) {
  hoveredIds.delete(id);
  focusedIds.delete(id);
  emit("dismiss", id);
}

function isAssertive(item: ColabOneToastItem): boolean {
  return item.kind === "error" || item.kind === "warning";
}
</script>

<template>
  <section
    ref="hostRef"
    class="co-toast-host"
    :class="[
      `is-${props.placement}`,
      { 'is-under-popup': underInteractivePopup },
    ]"
    :style="hostStyle"
    :data-toast-surface="effectiveSurfaceKind"
    :data-toast-under-popup="underInteractivePopup ? 'true' : 'false'"
    :aria-label="t('common.notificationsAria')"
  >
    <div
      class="co-visually-hidden"
      role="status"
      aria-live="polite"
      aria-atomic="true"
    >
      {{ politeAnnouncement }}
    </div>
    <div
      class="co-visually-hidden"
      role="alert"
      aria-live="assertive"
      aria-atomic="true"
    >
      {{ assertiveAnnouncement }}
    </div>

    <TransitionGroup name="co-toast-stack" tag="div" class="co-toast-stack">
      <div
        v-for="item in props.items"
        :key="item.id"
        class="co-toast"
        :class="[`is-${item.kind}`, { 'is-paused': item.paused }]"
        :data-toast-kind="item.kind"
        :data-toast-id="item.id"
        :data-toast-revision="item.revision"
        :data-paused="item.paused ? 'true' : 'false'"
        @pointerenter="onPointerEnter(item.id, $event)"
        @pointerleave="onPointerLeave(item.id)"
        @pointercancel="onPointerLeave(item.id)"
        @focusin="onFocusIn(item.id)"
        @focusout="onFocusOut(item.id, $event)"
      >
        <span class="co-toast-icon" aria-hidden="true">
          <PhXCircle v-if="item.kind === 'error'" :size="18" weight="fill" />
          <PhWarningCircle
            v-else-if="item.kind === 'warning'"
            :size="18"
            weight="fill"
          />
          <PhInfo v-else-if="item.kind === 'info'" :size="18" weight="fill" />
          <PhCheckCircle v-else :size="18" weight="fill" />
        </span>

        <span class="co-toast-message">
          <ColabOnePrivacyText
            :text="resolveColabOneToastText(item)"
            :context="props.privacyContext"
          />
        </span>

        <button
          type="button"
          class="co-toast-close"
          :aria-label="t('common.close')"
          @click="onDismiss(item.id)"
        >
          <PhX :size="14" weight="bold" aria-hidden="true" />
        </button>

        <span class="co-toast-progress" aria-hidden="true">
          <span
            :key="`${item.id}-${item.revision}`"
            class="co-toast-progress-bar"
            :style="{
              animationDuration: `${item.durationMs}ms`,
              animationPlayState: item.paused ? 'paused' : 'running',
            }"
          />
        </span>
      </div>
    </TransitionGroup>
  </section>
</template>

<style scoped>
.co-toast-host {
  position: fixed;
  left: var(--co-toast-left-offset, 0px);
  right: var(--co-toast-right-offset, 0px);
  z-index: 1200;
  padding-inline: 16px;
  box-sizing: border-box;
  pointer-events: none;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.co-toast-host.is-under-popup {
  z-index: 1165;
}

.co-toast-host.is-top {
  top: max(var(--co-toast-top-offset, 112px), calc(var(--co-safe-top, 0px) + 10px));
}

.co-toast-host.is-bottom {
  bottom: calc(62px + var(--co-safe-bottom, 0px));
}

.co-toast-stack {
  position: relative;
  width: min(560px, 100%);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.co-toast {
  --co-toast-accent: var(--co-success);
  --co-toast-border: var(--co-success-border);
  --co-toast-track: rgba(16, 185, 129, 0.14);

  position: relative;
  pointer-events: auto;
  display: inline-flex;
  align-items: flex-start;
  gap: 10px;
  max-width: 100%;
  min-width: 220px;
  padding: 11px 12px 13px 14px;
  border-radius: 12px;
  background: var(--co-toast-bg);
  color: var(--co-text);
  border: 1px solid var(--co-toast-border);
  box-shadow: var(--co-toast-shadow);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  overflow: hidden;
  font-size: 13.5px;
  line-height: 1.5;
  font-weight: 500;
}

.co-toast.is-error {
  --co-toast-accent: var(--co-danger);
  --co-toast-border: var(--co-danger-border);
  --co-toast-track: rgba(239, 68, 68, 0.14);
}

.co-toast.is-warning {
  --co-toast-accent: var(--co-warning);
  --co-toast-border: var(--co-warning-border);
  --co-toast-track: rgba(245, 158, 11, 0.16);
}

.co-toast.is-info {
  --co-toast-accent: var(--co-accent);
  --co-toast-border: rgba(59, 130, 246, 0.32);
  --co-toast-track: rgba(59, 130, 246, 0.14);
}

.co-toast.is-success {
  --co-toast-accent: var(--co-success);
  --co-toast-border: var(--co-success-border);
  --co-toast-track: rgba(16, 185, 129, 0.14);
}

.co-toast-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 1px;
  color: var(--co-toast-accent);
}

.co-toast-message {
  flex: 1 1 auto;
  min-width: 0;
  color: var(--co-text);
  word-break: break-word;
  user-select: text;
}

.co-toast-close {
  flex-shrink: 0;
  width: 22px;
  height: 22px;
  margin: -1px -2px 0 2px;
  padding: 0;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--co-muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition:
    background-color 0.14s ease,
    color 0.14s ease;
}

.co-toast-close:hover {
  background: var(--co-soft-hover);
  color: var(--co-text);
}

.co-toast-close:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: 1px;
}

.co-toast-progress {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 3px;
  background: var(--co-toast-track);
  pointer-events: none;
}

.co-toast-progress-bar {
  display: block;
  width: 100%;
  height: 100%;
  border-radius: 0 999px 999px 0;
  background: var(--co-toast-accent);
  transform-origin: left center;
  animation-name: co-toast-countdown;
  animation-timing-function: linear;
  animation-fill-mode: forwards;
  will-change: transform;
  opacity: 0.9;
}

.co-toast.is-paused .co-toast-progress-bar {
  opacity: 1;
}

@keyframes co-toast-countdown {
  from {
    transform: scaleX(1);
  }
  to {
    transform: scaleX(0);
  }
}

.co-toast-stack-enter-active,
.co-toast-stack-leave-active {
  transition:
    opacity 0.2s cubic-bezier(0.16, 1, 0.3, 1),
    transform 0.22s cubic-bezier(0.16, 1, 0.3, 1);
}

.co-toast-stack-leave-active {
  pointer-events: none;
  position: absolute;
}

.co-toast-stack-move {
  transition: transform 0.22s cubic-bezier(0.16, 1, 0.3, 1);
}

.co-toast-host.is-top .co-toast-stack-enter-from {
  opacity: 0;
  transform: translateY(-10px) scale(0.98);
}

.co-toast-host.is-top .co-toast-stack-leave-to {
  opacity: 0;
  transform: translateY(-6px) scale(0.98);
}

.co-toast-host.is-bottom .co-toast-stack-enter-from,
.co-toast-host.is-bottom .co-toast-stack-leave-to {
  opacity: 0;
  transform: translateY(8px) scale(0.98);
}

:root[data-motion="reduce"] .co-toast-stack-enter-active,
:root[data-motion="reduce"] .co-toast-stack-leave-active,
:root[data-motion="reduce"] .co-toast-stack-move {
  transition: opacity 0.14s ease;
}

:root[data-motion="reduce"] .co-toast-host.is-top .co-toast-stack-enter-from,
:root[data-motion="reduce"] .co-toast-host.is-top .co-toast-stack-leave-to,
:root[data-motion="reduce"] .co-toast-host.is-bottom .co-toast-stack-enter-from,
:root[data-motion="reduce"] .co-toast-host.is-bottom .co-toast-stack-leave-to {
  transform: none;
}
</style>
