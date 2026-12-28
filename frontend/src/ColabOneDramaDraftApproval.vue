<script setup lang="ts">
import { computed, ref, watch } from "vue";
import ColabOneDramaCutIssues from "./ColabOneDramaCutIssues.vue";
import {
  colabOneDramaCutCheck,
  type ColabOneDramaCutIssue,
} from "./colabOneDramaCutCheck";
import type { ColabOneDirectorReport } from "./colabOneDramaDirectorRun";
import type { ColabOneDramaShot } from "./colabOneShortDrama";

const props = defineProps<{
  source: string;
  current: boolean;
  disabled: boolean;
  shots: ColabOneDramaShot[];
  reports: readonly ColabOneDirectorReport[];
  media: (
    id: string,
    signal: AbortSignal,
  ) => Promise<{ url: string; release: () => void }>;
  portraits: (index: number) => string[];
}>();
const emit = defineEmits<{ draft: []; jump: [index: number] }>();
const approved = ref(false);
const checking = ref(false);
const retry = ref(0);
const progress = ref(0);
const unavailable = ref(false);
const issues = ref<ColabOneDramaCutIssue[]>([]);

watch(
  [() => props.source, retry],
  async ([id], _, cleanup) => {
    approved.value = false;
    issues.value = [];
    unavailable.value = false;
    progress.value = 0;
    checking.value = props.shots.length > 1;
    if (!checking.value) return;
    const abort = new AbortController();
    cleanup(() => abort.abort());
    const signal = abort.signal;
    let media: Awaited<ReturnType<typeof props.media>> | undefined;
    try {
      media = await props.media(id, signal);
      const found = await colabOneDramaCutCheck(
        media.url,
        props.shots,
        signal,
        (done) => {
          if (!signal.aborted) progress.value = done;
        },
        props.portraits,
      );
      if (!signal.aborted) issues.value = found;
    } catch {
      // Offline imports and older runtimes may only be playable in the library.
      // Never mark a failed scan as passed or forward a URL to an external service.
      if (!signal.aborted) unavailable.value = true;
    } finally {
      media?.release();
      if (!signal.aborted) checking.value = false;
    }
  },
  { immediate: true },
);

// Suggestions are not automatic retakes. A human may explicitly retain an
// intentional match cut. A manual retake always wins, even for locked shots.
const unresolved = computed(() => {
  const flagged = new Set(issues.value.map((issue) => issue.index));
  for (const report of props.reports) {
    if (report.verdict !== "pass") flagged.add(report.index);
  }
  return props.shots.flatMap((shot, i) =>
    shot.review === "retake" || (flagged.has(i) && shot.review !== "retain")
      ? [i]
      : [],
  );
});
watch([() => props.current, () => unresolved.value.length], () => {
  approved.value = false;
});
const eligible = computed(
  () => props.current && !checking.value && !unresolved.value.length,
);
defineExpose({ ready: computed(() => eligible.value && approved.value) });
</script>

<template>
  <section class="co-stack co-draft-approval" aria-label="初剪验收">
    <div class="co-row co-between">
      <strong>初剪验收 · 480P</strong>
      <span role="status" class="co-hint">
        <template v-if="checking"
          >正在核对镜头衔接 · {{ progress }} / {{ shots.length }}</template
        >
        <template v-else-if="unavailable"
          >无法自动核对，请手动逐镜查看
          <button
            type="button"
            class="co-btn co-small"
            :disabled="disabled"
            @click="retry++"
          >
            重试检查
          </button>
        </template>
        <template v-else-if="issues.length"
          >发现 {{ issues.length }} 处疑似跳帧或重复起幅</template
        >
        <template v-else-if="shots.length > 1"
          >抽帧未发现明显跳帧或重复起幅</template
        >
      </span>
    </div>
    <button
      v-if="!current"
      class="co-btn co-small"
      :disabled="disabled"
      @click="emit('draft')"
    >
      切回当前初剪再验收
    </button>
    <template v-else>
      <ColabOneDramaCutIssues
        v-if="issues.length"
        :issues="issues"
        @jump="(issue) => emit('jump', issue.index)"
      />
      <div v-if="unresolved.length" class="co-row co-gap">
        <span class="co-hint"
          >有 {{ unresolved.length }} 镜待复核，请重拍或核对后标为选用</span
        >
        <button
          type="button"
          class="co-btn co-small"
          :disabled="disabled"
          @click="emit('jump', unresolved[0])"
        >
          查看第 {{ unresolved[0] + 1 }} 镜
        </button>
      </div>
      <label class="co-row co-gap">
        <input
          type="checkbox"
          v-model="approved"
          :disabled="disabled || !eligible"
        />
        <span>我已审看这版初剪，确认动作、接戏和对白</span>
      </label>
    </template>
  </section>
</template>

<style scoped>
.co-draft-approval {
  margin-top: 16px;
  padding: 14px 16px;
  border: 1px solid var(--co-border-secondary);
  border-radius: var(--co-radius-lg, 16px);
  background: var(--co-surface);
}
.co-draft-approval label {
  font-size: 14px;
  font-weight: 550;
  cursor: pointer;
}
.co-draft-approval input[type="checkbox"] {
  flex: none;
  width: 17px;
  height: 17px;
  padding: 0;
  accent-color: var(--co-accent);
}
</style>
