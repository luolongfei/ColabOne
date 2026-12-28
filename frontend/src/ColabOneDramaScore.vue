<script setup lang="ts">
import { computed, ref } from "vue";
import { PhMusicNotes } from "@phosphor-icons/vue";
import {
  colabOneDramaMusicLabels,
  colabOneDramaMusicPlan,
} from "./colabOneDramaMusic";
import type { ColabOneDramaPlan } from "./colabOneShortDrama";

const props = withDefaults(
  defineProps<{
    plan: ColabOneDramaPlan;
    outdated: boolean;
    upgrade: boolean;
    disabled: boolean;
    remix?: string;
    canRemix?: boolean;
    compare?: string;
    paid?: boolean;
    variant?: "bar" | "ribbon";
  }>(),
  { variant: "bar" },
);
const emit = defineEmits<{
  upgrade: [];
  change: [mode: "off" | "auto"];
  remix: [];
  compare: [];
  seek: [index: number];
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
      shotIndex: Math.max(0, cue.start - 1),
      time: clock(start),
      duration: Math.max(1, t - start),
      level: cue.mood === "silence" ? 0 : Math.max(1, Math.min(5, cue.intensity)),
      shots:
        cue.start === end
          ? "第 " + end + " 镜"
          : "第 " + cue.start + " 至 " + end + " 镜",
    };
  });
});
</script>
<template>
  <div
    v-if="variant === 'ribbon'"
    class="co-score-ribbon"
    role="group"
    aria-label="全片配乐"
  >
    <label class="co-score-ribbon-toggle" :title="enabled ? '点击关闭自动配乐' : '点击开启 AI 自动配乐'">
      <input
        type="checkbox"
        :checked="enabled"
        :disabled="disabled"
        @change="emit('change', enabled ? 'off' : 'auto')"
      />
      <PhMusicNotes :size="14" />
      <span>{{ enabled ? "AI 配乐" : "仅原声" }}</span>
    </label>
    <div class="co-score-ribbon-track" aria-label="配乐分段">
      <div v-if="enabled && outdated" class="co-score-ribbon-seg" data-level="0" style="flex: 1 1 0">
        <span>当前实例仅出原声，热更新后可配乐</span>
      </div>
      <template v-else-if="enabled">
        <button
          v-for="s in segments"
          :key="s.start"
          type="button"
          class="co-score-ribbon-seg"
          :data-level="s.level"
          :style="{ flex: s.duration + ' 1 0' }"
          :title="
            s.time +
            ' · ' +
            s.shots +
            ' · ' +
            colabOneDramaMusicLabels[s.mood] +
            (s.mood === 'silence' ? '' : '（' + intensity[s.intensity] + '）')
          "
          @click="emit('seek', s.shotIndex)"
        >
          <span>{{
            s.mood === "silence" ? "仅原声" : colabOneDramaMusicLabels[s.mood]
          }}</span>
        </button>
      </template>
      <div v-else class="co-score-ribbon-seg" data-level="0" style="flex: 1 1 0">
        <span>已关闭自动配乐 · 仅保留对白与环境声</span>
      </div>
    </div>
    <button
      v-if="outdated && enabled && upgrade"
      type="button"
      class="co-btn co-small"
      :disabled="disabled"
      @click="emit('upgrade')"
    >
      热更新
    </button>
  </div>

  <div v-else class="co-score" role="group" aria-label="全片配乐">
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
          v-if="enabled"
          type="button"
          class="co-btn co-quiet co-small"
          :aria-expanded="expanded"
          @click="expanded = !expanded"
        >
          {{ expanded ? "收起乐段" : "查看配乐设计" }}
        </button>
        <button
          v-if="outdated && enabled && upgrade"
          type="button"
          class="co-btn co-small"
          :disabled="disabled"
          @click="emit('upgrade')"
        >
          热更新配乐功能
        </button>
        <button
          v-if="compare"
          type="button"
          class="co-btn co-small"
          :disabled="disabled"
          @click="emit('compare')"
        >
          {{ compare }}
        </button>
        <button
          v-if="remix"
          type="button"
          class="co-btn co-small co-ai"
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
        <button
          v-for="s in segments"
          :key="s.start"
          type="button"
          class="co-score-cue"
          :data-level="s.level"
          :style="{ flexGrow: s.duration }"
          @click="emit('seek', s.shotIndex)"
        >
          <span class="co-hint">{{ s.time }} · {{ s.shots }}</span>
          <b>{{ colabOneDramaMusicLabels[s.mood] }}</b>
          <span class="co-hint">{{
            s.mood === "silence" ? "仅原声" : intensity[s.intensity]
          }}</span>
        </button>
      </div>
      <p class="co-hint">
        初剪与正式版使用这份设计，点击乐段可跳转对应镜头。试镜和单镜试演只保留原声。
      </p>
    </template>
  </div>
</template>

<style>
#co-short-drama .co-app .co-score {
  margin: 0 0 14px;
  padding: 10px 14px;
  background: var(--co-surface);
  border-radius: var(--co-radius-md, 12px);
  border: 1px solid var(--co-border-secondary);
  box-shadow: var(--co-card-shadow);
  & .co-score-choice {
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }
  & .co-score-choice input[type="checkbox"] {
    width: 16px;
    height: 16px;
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
    gap: 8px;
    max-height: 164px;
    overflow: auto;
  }
  & .co-score-cue {
    flex-basis: 136px;
    text-align: left;
    border: 1px solid var(--co-border-secondary);
    border-top: 2.5px solid var(--co-action);
    background: var(--co-soft);
    padding: 8px 10px;
    border-radius: var(--co-radius-sm, 8px);
    &[data-level="0"] {
      border-top-color: var(--co-border);
      background: var(--co-track);
    }
    &[data-level="1"],
    &[data-level="2"] {
      background: color-mix(in srgb, var(--co-accent) 9%, var(--co-surface));
    }
    &[data-level="3"],
    &[data-level="4"] {
      background: color-mix(in srgb, var(--co-accent) 16%, var(--co-surface));
    }
    &[data-level="5"] {
      border-top-color: var(--co-accent);
      background: color-mix(in srgb, var(--co-accent) 24%, var(--co-surface));
    }
    &:hover {
      border-color: color-mix(in srgb, var(--co-accent) 48%, var(--co-border));
    }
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

#co-short-drama .co-app .co-score-ribbon {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 26px;
  & .co-score-ribbon-toggle {
    flex: none;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 26px;
    padding: 0 9px;
    border-radius: var(--co-radius-sm, 8px);
    border: 1px solid var(--co-border-secondary);
    background: var(--co-subtle);
    color: var(--co-secondary-text);
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
    & input {
      width: 13px;
      height: 13px;
      margin: 0;
      accent-color: var(--co-accent);
      cursor: pointer;
    }
    &:has(input:checked) {
      background: var(--co-selected);
      border-color: color-mix(in srgb, var(--co-accent) 30%, transparent);
      color: var(--co-accent-strong);
    }
  }
  & .co-score-ribbon-track {
    flex: 1 1 auto;
    min-width: 0;
    display: flex;
    align-items: stretch;
    gap: 4px;
    height: 24px;
  }
  & .co-score-ribbon-seg {
    min-width: 36px;
    padding: 0 8px;
    border-radius: 6px;
    border: 1px solid transparent;
    font-size: 11.5px;
    font-weight: 500;
    display: flex;
    align-items: center;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
    color: var(--co-secondary-text);
    & span {
      overflow: hidden;
      text-overflow: ellipsis;
    }
    &[data-level="0"] {
      background: var(--co-track);
      color: var(--co-muted);
    }
    &[data-level="1"],
    &[data-level="2"] {
      background: color-mix(in srgb, var(--co-accent) 12%, var(--co-surface));
      color: var(--co-accent-strong);
    }
    &[data-level="3"],
    &[data-level="4"] {
      background: color-mix(in srgb, var(--co-accent) 22%, var(--co-surface));
      color: var(--co-accent-strong);
    }
    &[data-level="5"] {
      background: color-mix(in srgb, var(--co-accent) 34%, var(--co-surface));
      color: var(--co-accent-strong);
      font-weight: 600;
    }
    &:hover {
      border-color: color-mix(in srgb, var(--co-accent) 45%, transparent);
    }
  }
}
</style>
