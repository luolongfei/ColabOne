<script setup lang="ts">
import { computed, ref } from "vue";
import { PhMusicNotes } from "@phosphor-icons/vue";
import {
  colabOneDramaMusicLabels,
  colabOneDramaMusicPlan,
} from "./colabOneDramaMusic";
import type { ColabOneDramaPlan } from "./colabOneShortDrama";

const props = defineProps<{
  plan: ColabOneDramaPlan;
  outdated: boolean;
  upgrade: boolean;
  disabled: boolean;
  remix?: string;
  canRemix?: boolean;
  compare?: string;
  paid?: boolean;
}>();
const emit = defineEmits<{
  upgrade: [];
  change: [mode: "off" | "auto"];
  remix: [];
  compare: [];
}>();
const expanded = ref(false);
const enabled = computed(() => props.plan.scoreMode !== "off");
const intensity = ["", "极轻", "轻柔", "适中", "强烈", "高潮"];
const clock = (n: number) =>
  String(Math.floor(n / 60)).padStart(2, "0") +
  ":" +
  String(n % 60).padStart(2, "0");
const segments = computed(() => {
  const { cues } = colabOneDramaMusicPlan(props.plan);
  let t = 0;
  return cues.map((cue, i) => {
    const next = cues[i + 1];
    const end = next ? next.start - 1 : props.plan.shots.length;
    const start = t;
    for (let j = cue.start - 1; j < end; ++j) t += props.plan.shots[j].seconds;
    return {
      ...cue,
      time: clock(start),
      duration: t - start,
      shots:
        cue.start === end
          ? "第 " + end + " 镜"
          : "第 " + cue.start + " 至 " + end + " 镜",
    };
  });
});
</script>
<template>
  <div class="co-score" role="group" aria-label="全片配乐">
    <div class="co-row co-between">
      <div class="co-row">
        <label class="co-row co-gap co-score-choice">
          <input
            type="checkbox"
            :checked="enabled"
            :disabled="disabled"
            @change="emit('change', enabled ? 'off' : 'auto')"
          />
          <PhMusicNotes />AI 自动配乐
        </label>
        <span class="co-meta" v-if="outdated && enabled"
          >当前实例只出原声，热更新后可自动配乐。</span
        >
        <span class="co-meta" v-else-if="enabled"
          >根据剧情衔接乐段，对白时自动压低音乐。</span
        >
        <span class="co-meta" v-else>下次出片仅保留对白和环境声。</span>
      </div>
      <div class="co-row co-gap co-score-actions">
        <button
          class="co-btn co-quiet co-small"
          v-if="enabled"
          :aria-expanded="expanded"
          @click="expanded = !expanded"
        >
          {{ expanded ? "收起乐段" : "查看配乐设计" }}
        </button>
        <button
          class="co-btn co-small"
          v-if="outdated && enabled && upgrade"
          :disabled="disabled"
          @click="emit('upgrade')"
        >
          热更新配乐功能
        </button>
        <button
          class="co-btn co-small"
          v-if="compare"
          :disabled="disabled"
          @click="emit('compare')"
        >
          {{ compare }}
        </button>
        <button
          class="co-btn co-small co-ai"
          v-if="remix"
          :disabled="disabled || !canRemix"
          @click="emit('remix')"
        >
          {{ remix }}
        </button>
      </div>
    </div>
    <p v-if="remix" class="co-hint">
      只用当前实例已缓存的分镜混音，缺少缓存会停止。保留本版，不重拍。
    </p>
    <p v-else-if="paid" class="co-hint">
      云端付费版只在生成时混音。更改设置不会重新提交。
    </p>
    <template v-if="expanded && enabled">
      <div class="co-score-cues" aria-label="配乐分段">
        <div
          class="co-score-cue"
          v-for="s in segments"
          :key="s.start"
          :style="{ flexGrow: s.duration }"
        >
          <span class="co-hint">{{ s.time }} · {{ s.shots }}</span>
          <b>{{ colabOneDramaMusicLabels[s.mood] }}</b>
          <span class="co-hint">{{
            s.mood === "silence" ? "仅原声" : intensity[s.intensity]
          }}</span>
        </div>
      </div>
      <p class="co-hint">
        初剪与正式版使用这份设计。试镜和单镜试演只保留原声。
      </p>
    </template>
  </div>
</template>

<style>
#co-short-drama .co-app .co-score {
  margin: 0 0 14px;
  padding: 10px 14px;
  background: var(--co-surface);
  border-radius: var(--co-radius, 10px);
  border: 1px solid var(--co-border);
  box-shadow: var(--co-card-shadow);
  & .co-score-choice {
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }
  & .co-score-choice input[type="checkbox"] {
    width: 17px;
    height: 17px;
    padding: 0;
    cursor: pointer;
    accent-color: var(--co-accent);
  }
  & .co-score-choice svg {
    color: var(--co-action);
  }
  & .co-score-cues {
    margin-top: 10px;
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    max-height: 158px;
    overflow: auto;
  }
  & .co-score-cue {
    flex-basis: 136px;
    border-top: 2px solid var(--co-action);
    background: var(--co-soft);
    padding: 6px 9px;
    border-radius: 4px 4px 7px 7px;
  }
  & .co-score-cue span:first-child {
    display: block;
  }
  & .co-score-cue b {
    margin-right: 6px;
  }
  & p.co-hint {
    margin-top: 6px;
    font-size: 12px;
  }
  @container (max-width: 600px) {
    & .co-score-actions {
      width: 100%;
      margin-top: 2px;
    }
    & .co-score-actions .co-quiet {
      padding-inline: 2px;
    }
  }
}
</style>
