<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { ColabOneDramaCutIssue } from "./colabOneDramaCutCheck";

const props = defineProps<{ issues: readonly ColabOneDramaCutIssue[] }>();
const emit = defineEmits<{ jump: [issue: ColabOneDramaCutIssue] }>();
const selected = ref(0);
watch(
  () => props.issues,
  () => (selected.value = 0),
);
const current = computed(() => props.issues[selected.value] ?? props.issues[0]);
const labels = computed(() =>
  current.value?.kind === "reset"
    ? [
        "上镜末尾",
        "本镜起幅",
        "本镜稍后",
        current.value.matchIndex === undefined
          ? "定妆照"
          : `第 ${current.value.matchIndex + 1} 镜起幅`,
      ]
    : current.value?.kind === "internal"
      ? ["切换前一帧", "构图变化", "后三帧", "定妆照"]
      : ["跳变前", "疑似闪帧", "恢复后"],
);
function jump(issue: ColabOneDramaCutIssue, i: number) {
  selected.value = i;
  emit("jump", issue);
}
</script>

<template>
  <section v-if="current" class="co-cut-review" aria-label="接戏复核">
    <div class="co-cut-actions">
      <button
        v-for="(issue, i) in issues"
        :key="`${issue.shotId}-${issue.kind}-${issue.seconds}`"
        class="co-btn co-small"
        type="button"
        :aria-pressed="current === issue"
        @click="jump(issue, i)"
      >
        第 {{ issue.index + 1 }} 镜 · {{ issue.seconds.toFixed(2) }} 秒
      </button>
    </div>
    <div aria-live="polite">
      <b>第 {{ current.index + 1 }} 镜</b> · {{ current.reason }}
    </div>
    <div class="co-cut-stills">
      <figure
        v-for="(src, i) in [
          current.before,
          current.opening,
          current.after,
          current.reference,
        ].filter(Boolean)"
        :key="i"
      >
        <img :src="src" :alt="labels[i]" />
        <figcaption>{{ labels[i] }}</figcaption>
      </figure>
    </div>
  </section>
</template>

<style scoped>
.co-cut-review {
  display: grid;
  gap: 8px;
  min-width: 0;
  padding: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  border-radius: var(--co-radius-md, 12px);
  color: var(--co-text);
  font-size: 13px;
  line-height: 1.55;
}
.co-cut-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  max-height: 96px;
  overflow-y: auto;
}
.co-cut-actions button[aria-pressed="true"] {
  background: var(--co-selected);
  color: var(--co-accent-strong);
  border-color: currentColor;
}
.co-cut-stills {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  gap: 8px;
}
.co-cut-stills figure {
  margin: 0;
  text-align: center;
  font-size: 12px;
  color: var(--co-secondary-text);
}
.co-cut-stills img {
  display: block;
  width: 100%;
  max-height: 152px;
  object-fit: contain;
  border-radius: 4px;
  margin-bottom: 4px;
}
</style>
