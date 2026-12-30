<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Checkbox as ACheckbox,
  Modal as AModal,
} from "ant-design-vue";
import { PhPower, PhSignOut, PhStop, PhTray } from "@phosphor-icons/vue";
import { t } from "./i18n";
import type { ColabOneCloseAction } from "./api";

const props = withDefaults(
  defineProps<{
    open: boolean;
    defaultChoice?: ColabOneCloseAction;
    canBackground?: boolean;
    submitting?: boolean;
    hasActiveOperation?: boolean;
    suppressLeaveTransition?: boolean;
    runningGpuActive?: boolean;
    runningGpuManagedCount?: number;
    runningGpuRate?: number;
    runningGpuReleaseMode?: string;
  }>(),
  {
    defaultChoice: "quit",
    canBackground: true,
    submitting: false,
    hasActiveOperation: false,
    suppressLeaveTransition: false,
    runningGpuActive: false,
    runningGpuManagedCount: 0,
    runningGpuRate: 0,
    runningGpuReleaseMode: "",
  },
);

const emit = defineEmits<{
  (e: "update:open", value: boolean): void;
  (
    e: "confirm",
    payload: { action: ColabOneCloseAction; remember: boolean },
  ): void;
}>();

const selectedAction = ref<ColabOneCloseAction>("quit");
const rememberChoice = ref(false);
const modalBodyRef = ref<HTMLElement | null>(null);
const optionRefs: Record<ColabOneCloseAction, HTMLButtonElement | null> = {
  quit: null,
  background: null,
  release_and_quit: null,
};
const confirmBtnWrapRef = ref<HTMLElement | null>(null);

function setOptionRef(action: ColabOneCloseAction, el: unknown) {
  optionRefs[action] = el instanceof HTMLButtonElement ? el : null;
}
let focusRafA: number | null = null;
let focusRafB: number | null = null;

function cancelScheduledFocus() {
  if (typeof window === "undefined") return;
  if (focusRafA !== null) {
    window.cancelAnimationFrame(focusRafA);
    focusRafA = null;
  }
  if (focusRafB !== null) {
    window.cancelAnimationFrame(focusRafB);
    focusRafB = null;
  }
}

function scheduleConfirmFocus() {
  cancelScheduledFocus();
  const focusConfirm = () => {
    if (!props.open) return;
    const active =
      typeof document !== "undefined" ? document.activeElement : null;
    if (active && modalBodyRef.value?.contains(active)) {
      return;
    }
    const btn = confirmBtnWrapRef.value?.querySelector<HTMLButtonElement>(
      "button:not([disabled])",
    );
    btn?.focus({ preventScroll: true });
  };
  if (
    typeof window !== "undefined" &&
    typeof window.requestAnimationFrame === "function"
  ) {
    focusRafA = window.requestAnimationFrame(() => {
      focusRafA = null;
      focusRafB = window.requestAnimationFrame(() => {
        focusRafB = null;
        focusConfirm();
      });
    });
    return;
  }
  void nextTick(focusConfirm);
}

onUnmounted(() => {
  cancelScheduledFocus();
});

const modalWrapProps = {
  "data-testid": "close-modal",
};

const availableActions = computed<ColabOneCloseAction[]>(() => {
  if (props.runningGpuActive) {
    const list: ColabOneCloseAction[] = [];
    if (props.canBackground) list.push("background");
    list.push("release_and_quit");
    list.push("quit");
    return list;
  }
  const list: ColabOneCloseAction[] = ["quit"];
  if (props.canBackground) list.push("background");
  return list;
});

const runningGpuAlertMessage = computed(() => {
  if (!props.runningGpuActive) return "";
  if (props.runningGpuManagedCount > 0 && props.runningGpuRate > 0) {
    return t("close.runningGpuAlertWithRate", {
      count: String(props.runningGpuManagedCount),
      rate: props.runningGpuRate.toFixed(2),
    });
  }
  if (props.runningGpuManagedCount > 0) {
    return t("close.runningGpuAlertNoRate", {
      count: String(props.runningGpuManagedCount),
    });
  }
  return t("close.runningGpuAlertStarting");
});

const runningGpuAlertDesc = computed(() =>
  props.runningGpuActive && props.runningGpuReleaseMode === "never"
    ? t("close.runningGpuNeverReleaseNote")
    : undefined,
);

const showActiveOpWarning = computed(
  () => props.hasActiveOperation && selectedAction.value === "quit",
);

const showRememberChoice = computed(
  () => selectedAction.value !== "release_and_quit",
);

const confirmLabel = computed(() => {
  if (selectedAction.value === "background") {
    return t("close.confirmBackgroundBtn");
  }
  if (selectedAction.value === "release_and_quit") {
    return props.submitting
      ? t("close.confirmReleaseAndQuitLoadingBtn")
      : t("close.confirmReleaseAndQuitBtn");
  }
  return props.runningGpuActive
    ? t("close.confirmQuitOnlyBtn")
    : t("close.confirmQuitBtn");
});

function resolveInitialAction(): ColabOneCloseAction {
  if (
    props.defaultChoice === "background" &&
    props.canBackground
  ) {
    return "background";
  }
  if (
    props.defaultChoice === "release_and_quit" &&
    props.runningGpuActive
  ) {
    return "release_and_quit";
  }
  return "quit";
}

watch(
  () => props.open,
  (isOpen, wasOpen) => {
    if (isOpen && !wasOpen) {
      selectedAction.value = resolveInitialAction();
      rememberChoice.value = false;
      scheduleConfirmFocus();
    } else if (!isOpen) {
      cancelScheduledFocus();
    }
  },
  { immediate: true },
);

watch(
  () => props.canBackground,
  (canBg) => {
    if (!canBg && selectedAction.value === "background") {
      selectedAction.value = props.runningGpuActive
        ? "release_and_quit"
        : "quit";
    }
  },
);

watch(
  () => props.runningGpuActive,
  (active) => {
    if (!active && selectedAction.value === "release_and_quit") {
      selectedAction.value =
        props.defaultChoice === "background" && props.canBackground
          ? "background"
          : "quit";
    }
  },
);

function selectAction(action: ColabOneCloseAction) {
  if (props.submitting) return;
  if (action === "background" && !props.canBackground) return;
  if (action === "release_and_quit" && !props.runningGpuActive) return;
  selectedAction.value = action;
  if (action === "release_and_quit") {
    rememberChoice.value = false;
  }
}

function focusOptionRef(action: ColabOneCloseAction) {
  optionRefs[action]?.focus();
}

function handleOptionKeydown(e: KeyboardEvent, current: ColabOneCloseAction) {
  if (props.submitting) return;
  if (
    e.key === "ArrowDown" ||
    e.key === "ArrowUp" ||
    e.key === "ArrowLeft" ||
    e.key === "ArrowRight"
  ) {
    const actions = availableActions.value;
    if (actions.length <= 1) return;
    e.preventDefault();
    const idx = actions.indexOf(current);
    const delta = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : -1;
    const next = actions[(idx + delta + actions.length) % actions.length];
    selectAction(next);
    void nextTick(() => focusOptionRef(next));
    return;
  }
  if (e.key === "Enter") {
    e.preventDefault();
    handleConfirm();
  }
}

function handleOpenChange(next: boolean) {
  if (!next && props.submitting) {
    return;
  }
  emit("update:open", next);
}

function handleCancel() {
  handleOpenChange(false);
}

function handleConfirm() {
  if (props.submitting) return;
  let action: ColabOneCloseAction = "quit";
  if (selectedAction.value === "background" && props.canBackground) {
    action = "background";
  } else if (
    selectedAction.value === "release_and_quit" &&
    props.runningGpuActive
  ) {
    action = "release_and_quit";
  }
  emit("confirm", {
    action,
    remember: action === "release_and_quit" ? false : rememberChoice.value,
  });
}
</script>

<template>
  <AModal
    :open="props.open"
    :width="468"
    :z-index="1150"
    :closable="!props.submitting"
    :mask-closable="!props.submitting"
    :keyboard="!props.submitting"
    :footer="null"
    :transition-name="props.suppressLeaveTransition ? '' : undefined"
    :mask-transition-name="props.suppressLeaveTransition ? '' : undefined"
    destroy-on-close
    :wrap-props="modalWrapProps"
    wrap-class-name="co-close-modal-wrap"
    centered
    @update:open="handleOpenChange"
  >
    <template #title>
      <div class="co-close-title">
        <span class="co-close-title-icon" aria-hidden="true">
          <PhPower :size="18" weight="duotone" />
        </span>
        <span class="co-close-title-text">{{ t("close.modalTitle") }}</span>
      </div>
    </template>

    <div
      ref="modalBodyRef"
      class="co-close-modal-body"
      @focusin="cancelScheduledFocus"
    >
      <AAlert
        v-if="props.runningGpuActive"
        type="warning"
        show-icon
        :message="runningGpuAlertMessage"
        :description="runningGpuAlertDesc"
        data-testid="close-running-gpu-alert"
      />

      <p class="co-close-lead">{{ t("close.modalLead") }}</p>

      <div
        class="co-close-options"
        role="radiogroup"
        :aria-label="t('close.modalLead')"
      >
        <template v-for="action in availableActions" :key="action">
          <button
            v-if="action === 'background'"
            :ref="(el) => setOptionRef('background', el)"
            type="button"
            role="radio"
            class="co-close-option"
            :class="{ 'is-selected': selectedAction === 'background' }"
            :aria-checked="selectedAction === 'background'"
            :tabindex="selectedAction === 'background' ? 0 : -1"
            :disabled="props.submitting"
            data-testid="close-option-background"
            @click="selectAction('background')"
            @keydown="handleOptionKeydown($event, 'background')"
          >
            <span class="co-close-radio" aria-hidden="true">
              <span class="co-close-radio-dot" />
            </span>
            <span class="co-close-option-icon is-background" aria-hidden="true">
              <PhTray :size="17" weight="duotone" />
            </span>
            <span class="co-close-option-copy">
              <span class="co-close-option-head">
                <span class="co-close-option-title">{{
                  props.runningGpuActive
                    ? t("close.optionBackgroundMonitorTitle")
                    : t("close.optionBackgroundTitle")
                }}</span>
                <span
                  v-if="props.runningGpuActive"
                  class="co-close-default-pill is-recommended"
                  >{{ t("close.recommendedTag") }}</span
                >
              </span>
              <span class="co-close-option-desc">{{
                props.runningGpuActive
                  ? t("close.optionBackgroundMonitorDesc")
                  : t("close.optionBackgroundDesc")
              }}</span>
            </span>
          </button>

          <button
            v-else-if="action === 'release_and_quit'"
            :ref="(el) => setOptionRef('release_and_quit', el)"
            type="button"
            role="radio"
            class="co-close-option"
            :class="{ 'is-selected': selectedAction === 'release_and_quit' }"
            :aria-checked="selectedAction === 'release_and_quit'"
            :tabindex="selectedAction === 'release_and_quit' ? 0 : -1"
            :disabled="props.submitting"
            data-testid="close-option-release-quit"
            @click="selectAction('release_and_quit')"
            @keydown="handleOptionKeydown($event, 'release_and_quit')"
          >
            <span class="co-close-radio" aria-hidden="true">
              <span class="co-close-radio-dot" />
            </span>
            <span class="co-close-option-icon is-release" aria-hidden="true">
              <PhStop :size="17" weight="duotone" />
            </span>
            <span class="co-close-option-copy">
              <span class="co-close-option-head">
                <span class="co-close-option-title">{{
                  t("close.optionReleaseAndQuitTitle")
                }}</span>
              </span>
              <span class="co-close-option-desc">{{
                t("close.optionReleaseAndQuitDesc")
              }}</span>
            </span>
          </button>

          <button
            v-else
            :ref="(el) => setOptionRef('quit', el)"
            type="button"
            role="radio"
            class="co-close-option"
            :class="{ 'is-selected': selectedAction === 'quit' }"
            :aria-checked="selectedAction === 'quit'"
            :tabindex="selectedAction === 'quit' ? 0 : -1"
            :disabled="props.submitting"
            data-testid="close-option-quit"
            @click="selectAction('quit')"
            @keydown="handleOptionKeydown($event, 'quit')"
          >
            <span class="co-close-radio" aria-hidden="true">
              <span class="co-close-radio-dot" />
            </span>
            <span class="co-close-option-icon is-quit" aria-hidden="true">
              <PhSignOut :size="17" weight="duotone" />
            </span>
            <span class="co-close-option-copy">
              <span class="co-close-option-head">
                <span class="co-close-option-title">{{
                  props.runningGpuActive
                    ? t("close.optionQuitOnlyTitle")
                    : t("close.optionQuitTitle")
                }}</span>
                <span
                  v-if="!props.runningGpuActive"
                  class="co-close-default-pill"
                  >{{ t("close.defaultTag") }}</span
                >
              </span>
              <span class="co-close-option-desc">{{
                props.runningGpuActive
                  ? t("close.optionQuitOnlyDesc")
                  : t("close.optionQuitDesc")
              }}</span>
            </span>
          </button>
        </template>
      </div>

      <AAlert
        v-if="showActiveOpWarning"
        type="warning"
        show-icon
        :message="t('close.activeOpWarning')"
      />

      <div v-if="showRememberChoice" class="co-close-remember">
        <ACheckbox
          v-model:checked="rememberChoice"
          :disabled="props.submitting"
          data-testid="close-remember-checkbox"
        >
          <span class="co-close-remember-label">{{
            t("close.rememberLabel")
          }}</span>
        </ACheckbox>
        <p class="co-close-remember-hint">{{ t("close.rememberHint") }}</p>
      </div>

      <div class="co-close-footer">
        <AButton
          :disabled="props.submitting"
          data-testid="close-cancel-btn"
          @click="handleCancel"
        >
          {{ t("common.cancel") }}
        </AButton>
        <span ref="confirmBtnWrapRef" class="co-close-confirm-wrap">
          <AButton
            type="primary"
            :danger="selectedAction === 'release_and_quit'"
            :loading="props.submitting"
            data-testid="close-confirm-btn"
            @click="handleConfirm"
          >
            <template v-if="!props.submitting" #icon>
              <PhTray
                v-if="selectedAction === 'background'"
                :size="15"
                weight="bold"
              />
              <PhStop
                v-else-if="selectedAction === 'release_and_quit'"
                :size="15"
                weight="bold"
              />
              <PhSignOut v-else :size="15" weight="bold" />
            </template>
            {{ confirmLabel }}
          </AButton>
        </span>
      </div>
    </div>
  </AModal>
</template>

<style scoped>
.co-close-title {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.co-close-title-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  background: var(--co-selected);
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-close-title-text {
  font-size: 16px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--co-text);
}

.co-close-modal-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding-top: 6px;
}

.co-close-lead {
  margin: 0;
  font-size: 13px;
  line-height: 1.5;
  color: var(--co-secondary-text);
}

.co-close-options {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-close-option {
  width: 100%;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 13px 14px;
  border-radius: var(--co-radius-md);
  border: 1.5px solid var(--co-border);
  background: var(--co-surface);
  text-align: left;
  font-family: inherit;
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    box-shadow 0.16s ease,
    transform 0.12s ease;
}

.co-close-option:hover:not(:disabled):not(.is-selected) {
  border-color: var(--co-accent);
  background: var(--co-subtle);
}

.co-close-option:active:not(:disabled) {
  transform: scale(0.992);
}

.co-close-option:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: 2px;
}

.co-close-option:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.co-close-option.is-selected {
  border-color: var(--co-accent);
  background: var(--co-selected);
  box-shadow: 0 0 0 1px var(--co-focus-ring);
}

.co-close-radio {
  width: 18px;
  height: 18px;
  margin-top: 3px;
  border-radius: 9999px;
  border: 1.5px solid var(--co-input-border);
  background: var(--co-surface);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.co-close-option.is-selected .co-close-radio {
  border-color: var(--co-accent);
  background: var(--co-accent);
}

.co-close-radio-dot {
  width: 6px;
  height: 6px;
  border-radius: 9999px;
  background: var(--co-on-accent);
  transform: scale(0);
  transition: transform 0.15s ease;
}

.co-close-option.is-selected .co-close-radio-dot {
  transform: scale(1);
}

.co-close-option-icon {
  width: 32px;
  height: 32px;
  border-radius: 9px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 1px;
}

.co-close-option-icon.is-quit {
  background: var(--co-track);
  color: var(--co-secondary-text);
}

.co-close-option.is-selected .co-close-option-icon.is-quit {
  background: var(--co-surface);
  color: var(--co-accent);
}

.co-close-option-icon.is-background {
  background: var(--co-track);
  color: var(--co-secondary-text);
}

.co-close-option.is-selected .co-close-option-icon.is-background {
  background: var(--co-surface);
  color: var(--co-accent);
}

.co-close-option-icon.is-release {
  background: var(--co-track);
  color: var(--co-danger);
}

.co-close-option.is-selected .co-close-option-icon.is-release {
  background: var(--co-surface);
  color: var(--co-danger);
}

.co-close-default-pill.is-recommended {
  background: var(--co-selected);
  border-color: rgba(59, 130, 246, 0.34);
  color: var(--co-accent-strong);
}

.co-close-option-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  flex: 1;
}

.co-close-option-head {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-close-option-title {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--co-text);
}

.co-close-default-pill {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: 9999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.45;
  background: var(--co-surface);
  border: 1px solid var(--co-border);
  color: var(--co-secondary-text);
}

.co-close-option.is-selected .co-close-default-pill {
  border-color: rgba(59, 130, 246, 0.34);
  color: var(--co-accent-strong);
}

:root[data-theme="dark"]
  .co-close-option.is-selected
  .co-close-default-pill {
  border-color: rgba(96, 165, 250, 0.42);
}

.co-close-option-desc {
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--co-secondary-text);
}

.co-close-remember {
  padding: 10px 12px;
  border-radius: var(--co-radius-md);
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.co-close-remember-label {
  font-size: 13px;
  font-weight: 500;
  color: var(--co-text);
}

.co-close-remember-hint {
  margin: 0;
  padding-left: 24px;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-close-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 2px;
}

.co-close-confirm-wrap {
  display: inline-flex;
}

:global(.co-close-modal-wrap .ant-modal-content) {
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - 24px);
  max-height: calc(100dvh - 24px);
}

:global(.co-close-modal-wrap .ant-modal-header) {
  flex-shrink: 0;
}

:global(.co-close-modal-wrap .ant-modal-body) {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}

@media (max-width: 680px) {
  .co-close-modal-body {
    gap: 10px;
  }

  .co-close-modal-body > * {
    flex-shrink: 0;
  }

  .co-close-options {
    gap: 8px;
  }

  .co-close-option {
    padding: 10px 12px;
    gap: 10px;
  }

  .co-close-remember {
    padding: 8px 10px;
  }

  .co-close-footer {
    flex-wrap: nowrap;
  }

  .co-close-footer > :first-child {
    flex-shrink: 0;
  }

  .co-close-confirm-wrap {
    flex: 1 1 0;
    min-width: 0;
  }

  .co-close-confirm-wrap > .ant-btn {
    width: 100%;
    min-width: 0;
  }
}
</style>
