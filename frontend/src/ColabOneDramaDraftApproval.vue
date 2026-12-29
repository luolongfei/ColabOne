<script setup lang="ts">
import { computed, ref, watch } from "vue";
import ColabOneDramaCutIssues from "./ColabOneDramaCutIssues.vue";
import {
  colabOneDramaCutCheck,
  type ColabOneDramaCutIssue,
} from "./colabOneDramaCutCheck";
import { colabOneDramaHandReviews } from "./colabOneDramaHandReview";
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
const emit = defineEmits<{
  draft: [];
  jump: [index: number, seconds?: number];
}>();
const approved = ref(false);
const checking = ref(false);
const retry = ref(0);
const progress = ref(0);
const coverage = ref("");
const unavailable = ref(false);
const issues = ref<ColabOneDramaCutIssue[]>([]);

watch(
  [
    () => props.source,
    retry,
    () => JSON.stringify(props.shots.map((s) => [s.id, s.kind, s.seconds])),
  ],
  async ([id], _, cleanup) => {
    approved.value = false;
    issues.value = [];
    unavailable.value = false;
    progress.value = 0;
    coverage.value = "";
    checking.value = props.shots.some((s) => s.kind !== "card");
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
        (full) => {
          if (!signal.aborted) coverage.value = full ? "连续解码" : "间隔抽帧";
        },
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
// Keep explicit hand checks local to this draft. A general retain mark or
// an automated verdict cannot attest to the frames between AI samples.
const handReviews = computed(() =>
  colabOneDramaHandReviews(props.shots, props.reports),
);
const confirmedHands = ref<string[]>([]);
watch(
  () => props.source,
  () => {
    confirmedHands.value = [];
  },
);
watch(handReviews, (rows) => {
  confirmedHands.value = confirmedHands.value.filter((key) =>
    rows.some((row) => row.key === key && !row.retake),
  );
});
const allHandsChecked = computed(() =>
  handReviews.value.every(
    (row) => !row.retake && confirmedHands.value.includes(row.key),
  ),
);
const eligible = computed(
  () =>
    props.current &&
    !checking.value &&
    !unresolved.value.length &&
    allHandsChecked.value,
);
watch(eligible, () => {
  approved.value = false;
});
defineExpose({ ready: computed(() => eligible.value && approved.value) });
</script>

<template>
  <section class="co-stack co-draft-approval" aria-label="初剪验收">
    <div class="co-row co-between">
      <strong>初剪验收 · 480P</strong>
      <span role="status" class="co-hint">
        <template v-if="checking && !coverage">正在读取初剪画面</template>
        <template v-else-if="checking"
          >{{ coverage }} · 正在核对镜内变化和镜头衔接 · {{ progress }} /
          {{ shots.length }}</template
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
          >{{ coverage }} · 发现
          {{ issues.length }} 处疑似跳切、闪帧或重复起幅</template
        >
        <template v-else-if="shots.some((s) => s.kind !== 'card')"
          >{{ coverage }} · 未发现明显跳切、闪帧或重复起幅</template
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
        @jump="(issue) => emit('jump', issue.index, issue.seconds)"
      />
      <slot v-if="!checking" name="neighbors" />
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
      <div
        v-if="handReviews.length"
        class="co-hand-review"
        role="group"
        aria-label="手部复核"
      >
        <strong
          >手部复核 · 已人工确认 {{ confirmedHands.length }} /
          {{ handReviews.length }} 镜</strong
        >
        <p class="co-hint">
          抽帧可能漏掉手部变形。请用「逐帧检查」查看接触前后，核对手形、手指数量和抓握位置，检查手指是否穿过人物或道具。交接时确认接稳后再松手。
        </p>
        <div v-for="row in handReviews" :key="row.key" class="co-hand-row">
          <button
            type="button"
            class="co-btn co-small"
            :disabled="disabled"
            @click="emit('jump', row.index)"
          >
            回看第 {{ row.index + 1 }} 镜
          </button>
          <span class="co-hint">{{ row.focus }} · {{ row.status }}</span>
          <label class="co-row co-gap">
            <input
              type="checkbox"
              v-model="confirmedHands"
              :value="row.key"
              :aria-label="`已核对第 ${row.index + 1} 镜手部`"
              :disabled="disabled || row.retake"
            />
            {{ row.retake ? "待重拍" : "已人工核对" }}
          </label>
        </div>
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
.co-hand-review {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.co-hand-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 12px;
  padding-block: 6px;
  border-top: 1px solid var(--co-border-secondary);
}
.co-hand-row label {
  margin-inline-start: auto;
}
</style>
