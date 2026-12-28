<script setup lang="ts">
import { computed } from "vue";
import { colabOneDramaBeatFor } from "./colabOneDramaBeats";
import { colabOneDramaSampleTimes } from "./colabOneDramaEvidence";
import {
  colabOneDramaBeatRange,
  colabOneDramaBeatTimes,
} from "./colabOneDramaMotion";
import type { ColabOneDramaShot } from "./colabOneShortDrama";

const props = defineProps<{
  shot: ColabOneDramaShot;
  enabled: boolean;
  currentTime?: number;
}>();
const emit = defineEmits<{ seek: [seconds: number] }>();
const range = computed(() => colabOneDramaBeatRange(props.shot));
const times = computed(() =>
  range.value
    ? colabOneDramaBeatTimes(props.shot.seconds, range.value)
    : colabOneDramaBeatFor(props.shot)
      ? colabOneDramaSampleTimes(props.shot.seconds, true)
      : [],
);
const activeIndex = computed(() => {
  if (props.currentTime === undefined || !times.value.length) return -1;
  let best = -1;
  let minDiff = 0.28;
  times.value.forEach((t, i) => {
    const diff = Math.abs(t - props.currentTime!);
    if (diff < minDiff) {
      minDiff = diff;
      best = i;
    }
  });
  return best;
});
</script>
<template>
  <div v-if="times.length" class="co-beat-strip-wrap">
    <div v-if="range" class="co-beat-strip-legend co-hint">
      <span>审片取样点</span>
      <span><i class="co-beat-dot" aria-hidden="true" />高亮格为动作接点</span>
    </div>
    <div class="co-motion-times" role="group" aria-label="审片取样时间">
      <button
        v-for="(t, i) in times"
        :key="i"
        type="button"
        :disabled="!enabled"
        :class="{
          'is-contact': range && (i === 4 || i === 5),
          'is-active': activeIndex === i,
        }"
        @click="emit('seek', t)"
        :aria-label="'定位到 ' + t + ' 秒'"
      >
        {{ t.toFixed(2) }}
      </button>
    </div>
  </div>
</template>
<style>
#co-short-drama .co-app {
  .co-beat-strip-wrap {
    container-type: inline-size;
    display: grid;
    gap: 6px;
    margin: 8px 0;
  }
  .co-beat-strip-legend {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 11.5px;
  }
  .co-beat-dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--co-accent);
    margin-right: 5px;
    vertical-align: -1px;
  }
  .co-motion-times {
    display: grid;
    grid-template-columns: repeat(9, minmax(0, 1fr));
    gap: 4px;
  }
  .co-motion-times button {
    padding: 6px 0;
    min-height: 28px;
    border-radius: var(--co-radius-sm, 8px);
    background: var(--co-subtle);
    border: 1px solid var(--co-border-secondary);
    font-size: 11.5px;
    text-align: center;
    color: var(--co-secondary-text);
    font-variant-numeric: tabular-nums;
  }
  .co-motion-times button.is-contact,
  .co-motion-times button:enabled:hover {
    color: var(--co-action);
    border-color: color-mix(in srgb, var(--co-accent) 44%, transparent);
    background: var(--co-soft);
  }
  .co-motion-times button.is-active {
    background: var(--co-accent);
    border-color: var(--co-accent);
    color: var(--co-on-accent);
    font-weight: 600;
  }
  .co-motion-times button:enabled {
    cursor: pointer;
  }
  @container (max-width: 390px) {
    .co-motion-times {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }
}
</style>
