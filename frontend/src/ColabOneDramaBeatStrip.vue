<script setup lang="ts">
import { computed } from "vue";
import { colabOneDramaBeatFor } from "./colabOneDramaBeats";
import { colabOneDramaSampleTimes } from "./colabOneDramaEvidence";
import {
  colabOneDramaBeatRange,
  colabOneDramaBeatTimes,
} from "./colabOneDramaMotion";
import type { ColabOneDramaShot } from "./colabOneShortDrama";
const props = defineProps<{ shot: ColabOneDramaShot; enabled: boolean }>();
const emit = defineEmits<{ seek: [seconds: number] }>();
const range = computed(() => colabOneDramaBeatRange(props.shot));
const times = computed(() =>
  range.value
    ? colabOneDramaBeatTimes(props.shot.seconds, range.value)
    : colabOneDramaBeatFor(props.shot)
      ? colabOneDramaSampleTimes(props.shot.seconds, true)
      : [],
);
</script>
<template>
  <div
    v-if="times.length"
    class="co-motion-times"
    role="group"
    aria-label="审片取样时间"
  >
    <button
      v-for="(t, i) in times"
      :key="i"
      :disabled="!enabled"
      :class="{ 'is-contact': range && (i === 4 || i === 5) }"
      @click="emit('seek', t)"
      :aria-label="'定位到 ' + t + ' 秒'"
    >
      {{ t.toFixed(2) }}
    </button>
  </div>
</template>
<style>
#co-short-drama .co-app {
  .co-motion-times {
    display: grid;
    grid-template-columns: repeat(9, minmax(0, 1fr));
    margin: 7px 0;
    gap: 3px;
  }
  .co-motion-times button {
    padding: 6px 0;
    border-radius: 4px;
    background: transparent;
    border: 1px solid var(--co-line);
    font-size: 11px;
    text-align: center;
    color: inherit;
    font-variant-numeric: tabular-nums;
  }
  .co-motion-times button.is-contact,
  .co-motion-times button:enabled:hover {
    color: var(--co-action);
    border-color: currentColor;
    background: var(--co-soft);
  }
  .co-motion-times button:enabled {
    cursor: pointer;
  }

  @container (max-width:350px) {
    .co-motion-times {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }
}
</style>
