<script setup lang="ts">
import { computed } from "vue";
import { t } from "./i18n";

export interface ColabOneWizardStepItem {
  id: string;
  title: string;
  subtitle?: string;
  optional?: boolean;
  optionalLabel?: string;
  done?: boolean;
  busy?: boolean;
}

const props = withDefaults(
  defineProps<{
    steps: ColabOneWizardStepItem[];
    activeId: string;
    ariaLabel?: string;
    testId?: string;
    stepTestIdPrefix?: string;
    compact?: boolean;
  }>(),
  {
    ariaLabel: "",
    testId: undefined,
    stepTestIdPrefix: undefined,
    compact: false,
  },
);

const resolvedAriaLabel = computed(
  () => props.ariaLabel || t("common.wizardSteps"),
);

const defaultOptionalLabel = computed(() => t("common.optional"));

const emit = defineEmits<{
  select: [id: string];
}>();

const activeIndex = computed(() => {
  const idx = props.steps.findIndex((s) => s.id === props.activeId);
  return idx >= 0 ? idx : 0;
});

const activeStep = computed(() => {
  return props.steps[activeIndex.value] ?? props.steps[0] ?? null;
});

function handleStepKeydown(evt: KeyboardEvent, idx: number) {
  if (!props.steps.length) return;
  let nextIdx = -1;
  if (evt.key === "ArrowLeft") {
    nextIdx = (idx - 1 + props.steps.length) % props.steps.length;
  } else if (evt.key === "ArrowRight") {
    nextIdx = (idx + 1) % props.steps.length;
  } else if (evt.key === "Home") {
    nextIdx = 0;
  } else if (evt.key === "End") {
    nextIdx = props.steps.length - 1;
  }
  if (nextIdx < 0) return;
  evt.preventDefault();
  const nextStep = props.steps[nextIdx];
  if (nextStep) {
    emit("select", nextStep.id);
    const list = (evt.currentTarget as HTMLElement | null)?.closest(
      '[role="tablist"]',
    );
    const tabs = list?.querySelectorAll<HTMLElement>('[role="tab"]');
    tabs?.[nextIdx]?.focus();
  }
}
</script>

<template>
  <div class="co-wizard-stepper-host">
    <div class="co-wizard-stepper-frame">
      <div
        class="co-wizard-stepper"
        :class="{ 'is-compact': compact }"
        role="tablist"
        :aria-label="resolvedAriaLabel"
        :data-testid="testId"
      >
        <button
          v-for="(step, idx) in steps"
          :key="step.id"
          type="button"
          role="tab"
          class="co-wizard-step-item"
          :class="{
            'is-last': idx === steps.length - 1,
            'is-active': activeId === step.id,
            'is-done': Boolean(step.done) && activeId !== step.id && !step.busy,
            'is-passed': idx < activeIndex || Boolean(step.done),
            'is-busy': Boolean(step.busy),
          }"
          :tabindex="activeId === step.id ? 0 : -1"
          :aria-selected="activeId === step.id"
          :aria-current="activeId === step.id ? 'step' : undefined"
          :data-testid="stepTestIdPrefix ? `${stepTestIdPrefix}-${step.id}` : undefined"
          @click="emit('select', step.id)"
          @keydown="handleStepKeydown($event, idx)"
        >
          <span class="co-wizard-step-badge" aria-hidden="true">
            <svg
              v-if="step.busy"
              class="co-wizard-spin"
              :width="compact ? 13 : 15"
              :height="compact ? 13 : 15"
              viewBox="0 0 1024 1024"
              fill="currentColor"
            >
              <path
                d="M988 548c-19.9 0-36-16.1-36-36 0-59.4-11.6-117-34.6-171.3a440.45 440.45 0 00-94.3-139.9 437.71 437.71 0 00-139.9-94.3C629 83.6 571.4 72 512 72c-19.9 0-36-16.1-36-36s16.1-36 36-36c69.1 0 136.2 13.5 199.3 40.3C772.3 66 827 103 874 150c47 47 83.9 101.8 109.7 162.7 26.7 63.1 40.2 130.2 40.2 199.3.1 19.9-16 36-35.9 36z"
              />
            </svg>
            <svg
              v-else-if="step.done && activeId !== step.id"
              :width="compact ? 12 : 14"
              :height="compact ? 12 : 14"
              viewBox="64 64 896 896"
              fill="currentColor"
            >
              <path
                d="M912 190h-69.9c-9.8 0-19.1 4.5-25.1 12.2L404.7 724.5 207 474a32 32 0 00-25.1-12.2H112c-6.7 0-10.4 7.7-6.3 12.9l273.9 347c12.8 16.2 37.4 16.2 50.3 0l488.4-618.9c4.1-5.1.4-12.8-6.3-12.8z"
              />
            </svg>
            <span v-else>{{ idx + 1 }}</span>
          </span>
          <span class="co-wizard-step-content">
            <span class="co-wizard-step-head">
              <span class="co-wizard-step-title" :title="step.title">{{ step.title }}</span>
              <span v-if="step.optional" class="co-wizard-step-opt">
                {{ step.optionalLabel || defaultOptionalLabel }}
              </span>
              <span
                v-if="idx < steps.length - 1"
                class="co-wizard-step-connector"
                :class="{ 'is-filled': Boolean(step.done) || idx < activeIndex }"
                aria-hidden="true"
              >
                <span class="co-wizard-step-connector-fill" />
              </span>
            </span>
            <span v-if="step.subtitle" class="co-wizard-step-sub" :title="step.subtitle">
              {{ step.subtitle }}
            </span>
          </span>
        </button>
      </div>

      <div
        v-if="activeStep && (activeStep.subtitle || activeStep.optional)"
        class="co-wizard-mobile-summary"
        :class="{ 'is-busy': Boolean(activeStep.busy) }"
        :aria-label="
          [
            `${activeIndex + 1}/${steps.length}`,
            activeStep.optional
              ? activeStep.optionalLabel || defaultOptionalLabel
              : '',
            activeStep.subtitle || '',
          ]
            .filter(Boolean)
            .join(' · ')
        "
        :data-testid="testId ? `${testId}-mobile-summary` : undefined"
      >
        <span class="co-wizard-mobile-counter">
          {{ activeIndex + 1 }}/{{ steps.length }}
        </span>
        <span v-if="activeStep.optional" class="co-wizard-mobile-opt">
          {{ activeStep.optionalLabel || defaultOptionalLabel }}
        </span>
        <span
          v-if="activeStep.subtitle"
          class="co-wizard-mobile-sub"
          :title="activeStep.subtitle"
        >
          {{ activeStep.subtitle }}
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.co-wizard-stepper-host {
  container-type: inline-size;
  width: 100%;
  min-width: 0;
  flex-shrink: 0;
}

.co-wizard-stepper-frame {
  width: 100%;
  min-width: 0;
}

.co-wizard-mobile-summary {
  display: none;
}

.co-wizard-stepper {
  display: flex;
  align-items: flex-start;
  width: 100%;
  min-width: 0;
  padding: 4px 2px 12px;
  border-bottom: 1px solid var(--co-border-secondary);
  background: transparent;
  box-sizing: border-box;
}

.co-wizard-stepper.is-compact {
  padding: 2px 2px 9px;
}

.co-wizard-step-item {
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 0 0 0 16px;
  margin: 0;
  border: 0;
  border-radius: 6px;
  background: transparent;
  cursor: pointer;
  text-align: left;
  outline: none;
  box-sizing: border-box;
  touch-action: manipulation;
  -webkit-tap-highlight-color: transparent;
}

.co-wizard-step-item:first-child {
  padding-left: 0;
}

.co-wizard-step-item.is-last {
  flex: 0 1 auto;
}

.co-wizard-stepper.is-compact .co-wizard-step-item {
  gap: 8px;
  padding-left: 12px;
}

.co-wizard-stepper.is-compact .co-wizard-step-item:first-child {
  padding-left: 0;
}

.co-wizard-step-item:focus-visible {
  outline: 2px solid var(--co-accent);
  outline-offset: 3px;
}

.co-wizard-step-badge {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  box-sizing: border-box;
  border-radius: 999px;
  border: 1px solid var(--co-step-wait-border, var(--co-input-border));
  background: transparent;
  color: var(--co-muted);
  font-size: 14px;
  font-weight: 500;
  line-height: 1;
  flex-shrink: 0;
  transition:
    background-color 0.24s ease,
    border-color 0.24s ease,
    color 0.24s ease;
}

.co-wizard-stepper.is-compact .co-wizard-step-badge {
  width: 24px;
  height: 24px;
  font-size: 12px;
}

.co-wizard-step-item.is-active .co-wizard-step-badge {
  background: var(--co-accent);
  border-color: var(--co-accent);
  color: var(--co-on-accent);
}

.co-wizard-step-item.is-done .co-wizard-step-badge {
  background: transparent;
  border-color: var(--co-accent);
  color: var(--co-accent);
}

.co-wizard-step-item.is-busy .co-wizard-step-badge {
  background: transparent;
  border-color: var(--co-accent);
  color: var(--co-accent);
}

@media (hover: hover) {
  .co-wizard-step-item:not(.is-active):hover .co-wizard-step-badge {
    border-color: var(--co-accent);
    color: var(--co-accent);
  }
}

.co-wizard-step-content {
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.co-wizard-step-item.is-last .co-wizard-step-content {
  flex: 0 1 auto;
}

.co-wizard-step-head {
  display: flex;
  align-items: center;
  min-height: 32px;
  min-width: 0;
}

.co-wizard-stepper.is-compact .co-wizard-step-head {
  min-height: 24px;
}

.co-wizard-step-title {
  font-size: 14px;
  font-weight: 500;
  line-height: 1.4;
  color: var(--co-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: color 0.22s ease;
}

.co-wizard-stepper.is-compact .co-wizard-step-title {
  font-size: 13px;
}

.co-wizard-step-item.is-active .co-wizard-step-title {
  color: var(--co-text);
  font-weight: 600;
}

.co-wizard-step-item.is-done .co-wizard-step-title,
.co-wizard-step-item.is-busy .co-wizard-step-title {
  color: var(--co-text);
  font-weight: 500;
}

.co-wizard-step-item.is-active.is-busy .co-wizard-step-title {
  font-weight: 600;
}

@media (hover: hover) {
  .co-wizard-step-item:not(.is-active):hover .co-wizard-step-title,
  .co-wizard-step-item:not(.is-active):hover .co-wizard-step-opt,
  .co-wizard-step-item:not(.is-active):hover .co-wizard-step-sub {
    color: var(--co-accent);
  }
}

.co-wizard-step-opt {
  margin-left: 6px;
  color: var(--co-muted);
  font-size: 12px;
  font-weight: 400;
  line-height: 1.4;
  white-space: nowrap;
  flex-shrink: 0;
  transition: color 0.22s ease;
}

.co-wizard-step-sub {
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 210px;
  margin-top: 2px;
  transition: color 0.22s ease;
}

.co-wizard-stepper.is-compact .co-wizard-step-sub {
  max-width: 150px;
}

.co-wizard-step-item.is-active .co-wizard-step-sub,
.co-wizard-step-item.is-busy .co-wizard-step-sub {
  color: var(--co-secondary-text);
}

.co-wizard-step-connector {
  position: relative;
  flex: 1 1 20px;
  min-width: 18px;
  height: 1px;
  margin-left: 14px;
  border-radius: 999px;
  background: var(--co-border);
  overflow: hidden;
}

.co-wizard-stepper.is-compact .co-wizard-step-connector {
  min-width: 12px;
  margin-left: 10px;
}

.co-wizard-step-connector-fill {
  position: absolute;
  inset: 0;
  background: var(--co-accent);
  transform-origin: left center;
  transform: scaleX(0);
  transition: transform 0.34s cubic-bezier(0.23, 1, 0.32, 1);
}

:root[data-motion="reduce"] .co-wizard-step-connector-fill {
  transition: none;
}

.co-wizard-step-connector.is-filled .co-wizard-step-connector-fill {
  transform: scaleX(1);
}

.co-wizard-spin {
  display: inline-block;
  animation: co-wizard-spin var(--co-spin-duration, 4s) linear infinite;
  animation-play-state: running;
}

@keyframes co-wizard-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

@container (max-width: 960px) {
  .co-wizard-step-item {
    gap: 8px;
  }

  .co-wizard-step-item:not(:first-child) {
    padding-left: 12px;
  }

  .co-wizard-step-sub {
    max-width: 136px;
  }

  .co-wizard-step-connector {
    margin-left: 10px;
    min-width: 12px;
  }
}

@container (max-width: 680px) {
  .co-wizard-stepper-frame {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding-bottom: 8px;
    border-bottom: 1px solid var(--co-border-secondary);
  }

  .co-wizard-stepper,
  .co-wizard-stepper.is-compact {
    display: grid;
    grid-auto-flow: column;
    grid-auto-columns: minmax(0, 1fr);
    align-items: start;
    gap: 0;
    padding: 2px 0 0;
    border-bottom: 0;
  }

  .co-wizard-step-item,
  .co-wizard-step-item:first-child,
  .co-wizard-step-item:not(:first-child),
  .co-wizard-step-item.is-last,
  .co-wizard-stepper.is-compact .co-wizard-step-item,
  .co-wizard-stepper.is-compact .co-wizard-step-item:first-child,
  .co-wizard-stepper.is-compact .co-wizard-step-item:not(:first-child) {
    position: relative;
    flex: initial;
    width: 100%;
    flex-direction: column;
    align-items: center;
    gap: 5px;
    padding: 2px 4px 0;
    text-align: center;
  }

  .co-wizard-step-item:focus-visible {
    outline-offset: -1px;
  }

  .co-wizard-step-badge,
  .co-wizard-stepper.is-compact .co-wizard-step-badge {
    width: 24px;
    height: 24px;
    font-size: 12px;
    z-index: 2;
  }

  .co-wizard-step-badge svg {
    width: 12px;
    height: 12px;
  }

  .co-wizard-step-content,
  .co-wizard-step-item.is-last .co-wizard-step-content {
    flex: none;
    width: 100%;
    align-items: center;
  }

  .co-wizard-step-head,
  .co-wizard-stepper.is-compact .co-wizard-step-head {
    min-height: 0;
    width: 100%;
    justify-content: center;
    gap: 3px;
  }

  .co-wizard-step-title,
  .co-wizard-stepper.is-compact .co-wizard-step-title {
    font-size: 11.5px;
    line-height: 1.3;
    text-align: center;
    max-width: 100%;
  }

  .co-wizard-step-opt {
    display: none;
  }

  .co-wizard-step-sub,
  .co-wizard-stepper.is-compact .co-wizard-step-sub {
    display: none;
  }

  .co-wizard-step-connector,
  .co-wizard-stepper.is-compact .co-wizard-step-connector {
    display: block;
    position: absolute;
    top: 13px;
    left: calc(50% + 16px);
    right: calc(-50% + 16px);
    height: 2px;
    margin-left: 0;
    min-width: 0;
    flex: none;
    z-index: 1;
    pointer-events: none;
  }

  .co-wizard-mobile-summary {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    min-width: 0;
    padding: 4px 10px;
    border-radius: 999px;
    background: var(--co-subtle);
    border: 1px solid var(--co-border-secondary);
    font-size: 11.5px;
    line-height: 1.35;
    color: var(--co-secondary-text);
  }

  .co-wizard-mobile-summary.is-busy {
    border-color: var(--co-accent);
    color: var(--co-text);
  }

  .co-wizard-mobile-counter {
    font-weight: 600;
    color: var(--co-accent);
    flex-shrink: 0;
    font-variant-numeric: tabular-nums;
  }

  .co-wizard-mobile-opt {
    padding: 0 5px;
    border-radius: 999px;
    background: var(--co-surface);
    border: 1px solid var(--co-border);
    color: var(--co-muted);
    font-size: 10.5px;
    line-height: 1.4;
    flex-shrink: 0;
  }

  .co-wizard-mobile-sub {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

@container (max-width: 340px) {
  .co-wizard-step-item,
  .co-wizard-step-item:first-child,
  .co-wizard-step-item:not(:first-child),
  .co-wizard-step-item.is-last,
  .co-wizard-stepper.is-compact .co-wizard-step-item,
  .co-wizard-stepper.is-compact .co-wizard-step-item:first-child,
  .co-wizard-stepper.is-compact .co-wizard-step-item:not(:first-child) {
    gap: 4px;
    padding: 2px 2px 0;
  }

  .co-wizard-step-badge,
  .co-wizard-stepper.is-compact .co-wizard-step-badge {
    width: 22px;
    height: 22px;
    font-size: 11px;
  }

  .co-wizard-step-badge svg {
    width: 11px;
    height: 11px;
  }

  .co-wizard-step-connector,
  .co-wizard-stepper.is-compact .co-wizard-step-connector {
    top: 12px;
    left: calc(50% + 14px);
    right: calc(-50% + 14px);
  }

  .co-wizard-step-title,
  .co-wizard-stepper.is-compact .co-wizard-step-title {
    font-size: 11px;
  }

  .co-wizard-mobile-summary {
    padding: 3px 8px;
    font-size: 11px;
  }
}

@media (pointer: coarse) and (max-height: 540px) {
  .co-wizard-stepper {
    padding: 0 2px 6px;
  }

  .co-wizard-step-badge {
    width: 24px;
    height: 24px;
    font-size: 12px;
  }

  .co-wizard-step-head {
    min-height: 24px;
  }

  .co-wizard-step-title {
    font-size: 13px;
  }

  .co-wizard-step-sub {
    display: none;
  }
}
</style>
