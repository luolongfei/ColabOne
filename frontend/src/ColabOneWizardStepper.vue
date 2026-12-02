<script setup lang="ts">
import { computed } from "vue";
import { PhCheck, PhSpinnerGap } from "@phosphor-icons/vue";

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
    ariaLabel: "创建步骤",
    testId: undefined,
    stepTestIdPrefix: undefined,
    compact: false,
  },
);

const emit = defineEmits<{
  select: [id: string];
}>();

const activeIndex = computed(() => {
  const idx = props.steps.findIndex((s) => s.id === props.activeId);
  return idx >= 0 ? idx : 0;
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
    <div
      class="co-wizard-stepper"
      :class="{ 'is-compact': compact }"
      role="tablist"
      :aria-label="ariaLabel"
      :data-testid="testId"
    >
      <div
        v-for="(step, idx) in steps"
        :key="step.id"
        class="co-wizard-step-node"
        :class="{
          'is-last': idx === steps.length - 1,
          'is-active': activeId === step.id,
          'is-done': Boolean(step.done) && activeId !== step.id,
          'is-passed': idx < activeIndex || Boolean(step.done),
          'is-busy': Boolean(step.busy),
        }"
      >
        <button
          type="button"
          role="tab"
          class="co-wizard-step-item"
          :class="{
            'is-active': activeId === step.id,
            'is-done': Boolean(step.done) && activeId !== step.id,
            'is-busy': Boolean(step.busy),
          }"
          :tabindex="activeId === step.id ? 0 : -1"
          :aria-selected="activeId === step.id"
          :aria-current="activeId === step.id ? 'step' : undefined"
          :data-testid="stepTestIdPrefix ? `${stepTestIdPrefix}-${step.id}` : undefined"
          @click="emit('select', step.id)"
          @keydown="handleStepKeydown($event, idx)"
        >
          <span class="co-wizard-step-badge">
            <PhSpinnerGap v-if="step.busy" :size="compact ? 12 : 14" class="co-wizard-spin" />
            <PhCheck
              v-else-if="step.done && activeId !== step.id"
              :size="compact ? 12 : 14"
              weight="bold"
            />
            <span v-else>{{ idx + 1 }}</span>
          </span>
          <span class="co-wizard-step-text">
            <span class="co-wizard-step-title-row">
              <span class="co-wizard-step-title" :title="step.title">{{ step.title }}</span>
              <span v-if="step.optional" class="co-wizard-step-opt">
                {{ step.optionalLabel || "可选" }}
              </span>
            </span>
            <span v-if="step.subtitle" class="co-wizard-step-sub" :title="step.subtitle">
              {{ step.subtitle }}
            </span>
          </span>
        </button>
        <div
          v-if="idx < steps.length - 1"
          class="co-wizard-step-connector"
          :class="{ 'is-filled': Boolean(step.done) || idx < activeIndex }"
          aria-hidden="true"
        />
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

.co-wizard-stepper {
  display: flex;
  align-items: center;
  padding: 12px 16px;
  border-radius: 12px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
}

.co-wizard-stepper.is-compact {
  padding: 9px 12px;
  border-radius: 10px;
}

.co-wizard-step-node {
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  align-items: center;
}

.co-wizard-step-node.is-last {
  flex: 0 1 auto;
}

.co-wizard-step-item {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 5px 10px;
  margin: -5px -4px;
  border-radius: 9px;
  border: 1px solid transparent;
  background: transparent;
  cursor: pointer;
  text-align: left;
  min-width: 0;
  max-width: 100%;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    box-shadow 0.16s ease;
}

.co-wizard-stepper.is-compact .co-wizard-step-item {
  gap: 8px;
  padding: 4px 8px;
  margin: -4px -3px;
}

.co-wizard-step-item:hover {
  background: var(--co-soft-hover);
}

.co-wizard-step-item:focus-visible {
  outline: 2px solid var(--co-accent);
  outline-offset: 2px;
}

.co-wizard-step-item.is-active {
  background: var(--co-surface);
  border-color: var(--co-accent);
  box-shadow: var(--co-card-shadow);
}

.co-wizard-step-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 999px;
  border: 1.5px solid var(--co-input-border);
  background: var(--co-surface);
  color: var(--co-muted);
  font-size: 12.5px;
  font-weight: 700;
  flex-shrink: 0;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    color 0.16s ease,
    box-shadow 0.16s ease;
}

.co-wizard-stepper.is-compact .co-wizard-step-badge {
  width: 24px;
  height: 24px;
  font-size: 11.5px;
}

.co-wizard-step-item.is-active .co-wizard-step-badge {
  background: var(--co-accent);
  border-color: var(--co-accent);
  color: var(--co-on-accent);
  box-shadow: 0 0 0 3px var(--co-focus-ring);
}

.co-wizard-step-item.is-done .co-wizard-step-badge {
  background: var(--co-success);
  border-color: var(--co-success);
  color: #ffffff;
}

.co-wizard-step-item.is-busy .co-wizard-step-badge {
  background: var(--co-selected);
  border-color: var(--co-accent);
  color: var(--co-accent-strong);
}

.co-wizard-step-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.co-wizard-step-title-row {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.co-wizard-step-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--co-secondary-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-wizard-stepper.is-compact .co-wizard-step-title {
  font-size: 12px;
}

.co-wizard-step-item.is-active .co-wizard-step-title,
.co-wizard-step-item.is-done .co-wizard-step-title {
  color: var(--co-text);
  font-weight: 700;
}

.co-wizard-step-opt {
  padding: 0 5px;
  border-radius: 4px;
  background: var(--co-soft-hover);
  color: var(--co-muted);
  font-size: 10px;
  line-height: 1.5;
  flex-shrink: 0;
}

.co-wizard-step-sub {
  font-size: 11.5px;
  color: var(--co-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 170px;
}

.co-wizard-stepper.is-compact .co-wizard-step-sub {
  font-size: 11px;
  max-width: 120px;
}

.co-wizard-step-item.is-active .co-wizard-step-sub {
  color: var(--co-accent-strong);
}

.co-wizard-step-connector {
  flex: 1 1 20px;
  height: 2px;
  min-width: 14px;
  margin: 0 12px;
  border-radius: 999px;
  background: var(--co-border);
  transition: background-color 0.2s ease;
}

.co-wizard-stepper.is-compact .co-wizard-step-connector {
  margin: 0 8px;
  min-width: 10px;
}

.co-wizard-step-connector.is-filled {
  background: var(--co-accent);
}

.co-wizard-step-node.is-done .co-wizard-step-connector.is-filled {
  background: var(--co-success);
}

.co-wizard-spin {
  animation: co-wizard-spin 1s linear infinite;
}

@keyframes co-wizard-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

@container (max-width: 980px) {
  .co-wizard-stepper {
    padding: 10px 12px;
  }

  .co-wizard-step-item {
    gap: 8px;
    padding: 4px 8px;
  }

  .co-wizard-step-sub {
    max-width: 116px;
  }

  .co-wizard-step-connector {
    margin: 0 8px;
    min-width: 12px;
  }
}

@container (max-width: 720px) {
  .co-wizard-stepper {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
    align-items: stretch;
  }

  .co-wizard-step-node,
  .co-wizard-step-node.is-last {
    flex: initial;
    width: 100%;
  }

  .co-wizard-step-item,
  .co-wizard-stepper.is-compact .co-wizard-step-item {
    width: 100%;
    margin: 0;
  }

  .co-wizard-step-connector {
    display: none;
  }

  .co-wizard-step-sub,
  .co-wizard-stepper.is-compact .co-wizard-step-sub {
    max-width: none;
  }
}

@container (max-width: 340px) {
  .co-wizard-stepper {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
