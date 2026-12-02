<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Button as AButton,
  Popconfirm as APopconfirm,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhClock,
  PhListChecks,
  PhQueue,
  PhSpinnerGap,
  PhTrash,
  PhX,
} from "@phosphor-icons/vue";
import {
  resolveColabOneQueueAheadCount,
  resolveColabOneTaskWorkflowName,
} from "./colabOneWorkflowQueue";
import { t, tb } from "./i18n";
import type { TaskStatus, WorkflowTemplate } from "./types";

const props = withDefaults(
  defineProps<{
    runningTask?: TaskStatus | null;
    queuedTasks: TaskStatus[];
    workflows: WorkflowTemplate[];
    limit: number;
    globalPendingCount?: number;
    isShareMode?: boolean;
    hasOtherRunningWorkflow?: boolean;
    cancellingTaskId?: string | null;
    clearingQueue?: boolean;
    allowClearAll?: boolean;
    showRunningSection?: boolean;
    compact?: boolean;
    runningElapsedText?: string;
    runningPercent?: number;
  }>(),
  {
    runningTask: null,
    globalPendingCount: 0,
    isShareMode: false,
    hasOtherRunningWorkflow: false,
    cancellingTaskId: null,
    clearingQueue: false,
    allowClearAll: true,
    showRunningSection: true,
    compact: false,
    runningElapsedText: "",
    runningPercent: undefined,
  },
);

const emit = defineEmits<{
  cancelTask: [taskId: string];
  clearQueue: [];
}>();

const effectivePendingCount = computed(() =>
  props.isShareMode
    ? props.queuedTasks.length
    : Math.max(props.queuedTasks.length, props.globalPendingCount || 0),
);

const runningWorkflowTitle = computed(() => {
  if (!props.runningTask) return "";
  return tb(
    resolveColabOneTaskWorkflowName(
      props.runningTask,
      props.workflows,
      t("comfy.defaultWorkflowName"),
    ),
  );
});

const runningPercentDisplay = computed(() => {
  if (
    typeof props.runningPercent === "number" &&
    Number.isFinite(props.runningPercent)
  ) {
    return Math.max(0, Math.min(100, Math.round(props.runningPercent)));
  }
  const raw = props.runningTask?.progress;
  if (typeof raw === "number" && Number.isFinite(raw)) {
    return Math.max(0, Math.min(100, Math.round(raw * 100)));
  }
  return 0;
});

function taskWorkflowTitle(task: TaskStatus): string {
  return tb(
    resolveColabOneTaskWorkflowName(
      task,
      props.workflows,
      t("comfy.defaultWorkflowName"),
    ),
  );
}

function taskPositionNumber(task: TaskStatus, idx: number): number {
  if (props.isShareMode) {
    return idx + 1;
  }
  if (
    typeof task.queue_position === "number" &&
    Number.isFinite(task.queue_position) &&
    task.queue_position > 0
  ) {
    return Math.floor(task.queue_position);
  }
  return idx + 1;
}

function taskAheadCount(task: TaskStatus, idx: number): number {
  return resolveColabOneQueueAheadCount(
    task,
    idx,
    Boolean(props.runningTask) || Boolean(props.hasOtherRunningWorkflow),
  );
}

const clearConfirmOpen = ref(false);
let clearConfirmEscAttached = false;

function onClearConfirmEscape(e: KeyboardEvent) {
  if (e.key !== "Escape" || !clearConfirmOpen.value) return;
  e.preventDefault();
  e.stopImmediatePropagation();
  clearConfirmOpen.value = false;
}

function detachClearConfirmEscape() {
  if (!clearConfirmEscAttached || typeof window === "undefined") return;
  window.removeEventListener("keydown", onClearConfirmEscape, true);
  clearConfirmEscAttached = false;
}

watch(clearConfirmOpen, (open) => {
  if (typeof window === "undefined") return;
  if (open && !clearConfirmEscAttached) {
    window.addEventListener("keydown", onClearConfirmEscape, true);
    clearConfirmEscAttached = true;
  } else if (!open && clearConfirmEscAttached) {
    detachClearConfirmEscape();
  }
});

watch(
  [
    () => props.queuedTasks.length,
    () => Boolean(props.cancellingTaskId),
    () => props.clearingQueue,
    () => props.allowClearAll,
  ] as const,
  ([count, cancelling, clearing, allowClearAll]) => {
    if (count === 0 || cancelling || clearing || !allowClearAll) {
      clearConfirmOpen.value = false;
    }
  },
);

onBeforeUnmount(() => {
  clearConfirmOpen.value = false;
  detachClearConfirmEscape();
});

function handleClearConfirm() {
  clearConfirmOpen.value = false;
  emit("clearQueue");
}
</script>

<template>
  <div
    class="co-wf-queue-panel"
    :class="{ 'is-compact': compact }"
    data-testid="workflow-queue-panel"
  >
    <!-- Currently Running Section -->
    <section
      v-if="showRunningSection && runningTask"
      class="co-wf-queue-section"
      data-testid="workflow-queue-running-section"
    >
      <div class="co-wf-queue-section-head">
        <span class="co-wf-queue-section-label">
          <PhSpinnerGap
            :size="13"
            class="co-wf-queue-spin-icon"
            aria-hidden="true"
          />
          <span>{{ t("comfy.queueRunningSection") }}</span>
        </span>
      </div>
      <div class="co-wf-queue-item is-running" data-testid="workflow-queue-running-item">
        <div class="co-wf-queue-item-main">
          <div class="co-wf-queue-item-title-row">
            <strong class="co-wf-queue-item-title">{{ runningWorkflowTitle }}</strong>
            <ATag
              v-if="!isShareMode && runningTask.guest_share"
              color="purple"
              :bordered="false"
              class="co-wf-queue-tag"
            >
              {{ t("comfy.queueGuestTag") }}
            </ATag>
          </div>
          <p v-if="runningTask.summary" class="co-wf-queue-item-summary">
            {{ tb(runningTask.summary) }}
          </p>
          <div class="co-wf-queue-item-meta">
            <span class="co-wf-queue-mono">{{ runningPercentDisplay }}%</span>
            <template v-if="runningElapsedText">
              <span class="co-wf-queue-dot" aria-hidden="true">·</span>
              <span class="co-wf-queue-elapsed co-wf-queue-mono">
                <PhClock :size="11" aria-hidden="true" />
                <span>{{ runningElapsedText }}</span>
              </span>
            </template>
          </div>
        </div>
        <div class="co-wf-queue-item-actions">
          <AButton
            size="small"
            danger
            :loading="cancellingTaskId === runningTask.id"
            :disabled="Boolean(cancellingTaskId) || clearingQueue"
            data-testid="workflow-queue-stop-current-btn"
            @click="emit('cancelTask', runningTask.id)"
          >
            {{ t("comfy.queueStopCurrent") }}
          </AButton>
        </div>
      </div>
    </section>

    <!-- Waiting Queue Section -->
    <section
      class="co-wf-queue-section"
      data-testid="workflow-queue-pending-section"
    >
      <div class="co-wf-queue-section-head">
        <span class="co-wf-queue-section-label">
          <PhQueue :size="13" weight="duotone" aria-hidden="true" />
          <span>{{
            t("comfy.queuePendingSection", {
              count: effectivePendingCount,
              limit,
            })
          }}</span>
        </span>
        <APopconfirm
          v-if="allowClearAll && queuedTasks.length > 0"
          v-model:open="clearConfirmOpen"
          :title="t('comfy.queueClearConfirm', { count: queuedTasks.length })"
          :ok-text="t('common.confirm')"
          :cancel-text="t('common.cancel')"
          ok-type="danger"
          placement="topRight"
          :disabled="Boolean(cancellingTaskId) || clearingQueue"
          :z-index="1060"
          :destroy-tooltip-on-hide="true"
          @confirm="handleClearConfirm"
        >
          <AButton
            type="link"
            size="small"
            danger
            class="co-wf-queue-clear-btn"
            :loading="clearingQueue"
            :disabled="Boolean(cancellingTaskId) || clearingQueue"
            data-testid="workflow-queue-clear-all-btn"
          >
            <template #icon><PhTrash :size="13" /></template>
            {{ t("comfy.queueClearAll") }}
          </AButton>
        </APopconfirm>
      </div>

      <div v-if="queuedTasks.length === 0" class="co-wf-queue-empty">
        <PhListChecks :size="15" aria-hidden="true" />
        <span>{{ t("workflowShare.guestQueueEmptyHint") }}</span>
      </div>

      <ul v-else class="co-wf-queue-list" role="list">
        <li
          v-for="(item, idx) in queuedTasks"
          :key="item.id"
          class="co-wf-queue-item is-queued"
          :data-queue-task-id="item.id"
          data-testid="workflow-queue-pending-item"
        >
          <span class="co-wf-queue-pos co-wf-queue-mono">
            #{{ taskPositionNumber(item, idx) }}
          </span>
          <div class="co-wf-queue-item-main">
            <div class="co-wf-queue-item-title-row">
              <strong class="co-wf-queue-item-title">
                {{ taskWorkflowTitle(item) }}
              </strong>
              <ATag
                v-if="!isShareMode && item.guest_share"
                color="purple"
                :bordered="false"
                class="co-wf-queue-tag"
              >
                {{ t("comfy.queueGuestTag") }}
              </ATag>
            </div>
            <p v-if="item.summary" class="co-wf-queue-item-summary">
              {{ tb(item.summary) }}
            </p>
            <div class="co-wf-queue-item-meta">
              <span v-if="isShareMode && taskAheadCount(item, idx) > 0">
                {{ t("comfy.queueAheadHint", { count: taskAheadCount(item, idx) }) }}
              </span>
              <span v-else-if="idx === 0 && !hasOtherRunningWorkflow">
                {{ t("comfy.queueNextWillStartHint") }}
              </span>
              <span v-else>
                {{ t("comfy.queuePositionTag", { position: taskPositionNumber(item, idx) }) }}
              </span>
            </div>
          </div>
          <div class="co-wf-queue-item-actions">
            <AButton
              size="small"
              type="text"
              danger
              class="co-wf-queue-remove-btn"
              :loading="cancellingTaskId === item.id"
              :disabled="Boolean(cancellingTaskId) || clearingQueue"
              :aria-label="t('comfy.queueRemoveItem')"
              data-testid="workflow-queue-remove-btn"
              @click="emit('cancelTask', item.id)"
            >
              <template #icon><PhX :size="13" weight="bold" /></template>
              <span class="co-wf-queue-remove-text">{{ t("comfy.queueRemoveItem") }}</span>
            </AButton>
          </div>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.co-wf-queue-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 300px;
  max-width: 420px;
  color: var(--co-text);
}

.co-wf-queue-panel.is-compact {
  min-width: 0;
  max-width: none;
  gap: 8px;
}

.co-wf-queue-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-wf-queue-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-wf-queue-section-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--co-secondary-text);
}

.co-wf-queue-spin-icon {
  color: var(--co-accent);
  animation: co-wf-queue-spin 1.1s linear infinite;
}

@keyframes co-wf-queue-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

:root[data-motion="reduce"] .co-wf-queue-spin-icon {
  animation: none;
}

.co-wf-queue-clear-btn {
  padding: 0 4px;
  height: auto;
  font-size: 12px;
}

.co-wf-queue-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 260px;
  overflow-y: auto;
}

.co-wf-queue-panel.is-compact .co-wf-queue-list {
  max-height: 220px;
}

.co-wf-queue-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  transition: border-color 0.16s ease, background-color 0.16s ease;
}

.co-wf-queue-item.is-running {
  background: var(--co-selected);
  border-color: var(--co-focus-ring);
}

.co-wf-queue-item.is-queued:hover {
  border-color: var(--co-input-border);
}

.co-wf-queue-pos {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 26px;
  height: 22px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--co-track);
  color: var(--co-secondary-text);
  font-size: 11.5px;
  font-weight: 600;
}

.co-wf-queue-item-main {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-wf-queue-item-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.co-wf-queue-item-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-wf-queue-tag {
  margin: 0;
  font-size: 11px;
  line-height: 16px;
  padding: 0 6px;
  flex: 0 0 auto;
}

.co-wf-queue-item-summary {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.35;
  color: var(--co-secondary-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-wf-queue-item-meta {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: var(--co-muted);
}

.co-wf-queue-elapsed {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.co-wf-queue-dot {
  opacity: 0.55;
}

.co-wf-queue-item-actions {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
}

.co-wf-queue-remove-btn {
  padding: 0 6px;
  font-size: 12px;
}

.co-wf-queue-empty {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--co-subtle);
  color: var(--co-muted);
  font-size: 12px;
}

.co-wf-queue-mono {
  font-variant-numeric: tabular-nums;
}

@media (max-width: 520px) {
  .co-wf-queue-panel {
    min-width: min(260px, calc(100vw - 48px));
    max-width: calc(100vw - 44px);
  }
  .co-wf-queue-remove-text {
    display: none;
  }
}
</style>
