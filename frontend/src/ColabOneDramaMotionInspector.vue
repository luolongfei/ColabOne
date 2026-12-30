<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import {
  colabOneDramaMotionFrames,
  colabOneDramaReferenceTime,
  type ColabOneDramaBeatRange,
} from "./colabOneDramaMotion";
import { colabOneDramaMotionSize } from "./colabOneDramaMotionUpload";

const props = defineProps<{
  video: HTMLVideoElement;
  seconds: number;
  format: ColabOneDramaFormat;
  range?: ColabOneDramaBeatRange;
  anchor?: string;
  ending?: string;
}>();
type ColabOneDramaFormat = "9:16" | "16:9";
const count = computed(() => colabOneDramaMotionFrames(props.seconds));
const canvas = ref<HTMLCanvasElement>();
const selected = ref(0);
const plate = computed(() =>
  selected.value === 0
    ? props.anchor
    : selected.value === count.value - 1
      ? props.ending
      : undefined,
);
const ready = ref(false);
const failed = ref(false);
const zoom = ref(1);
const center = ref([0.5, 0.5]);
const size = computed(() => colabOneDramaMotionSize(props.format));
const time = computed(() =>
  colabOneDramaReferenceTime(props.video.duration, count.value, selected.value),
);
const targets = computed(() => {
  const [start, end] = props.range ?? [40, 60];
  return [0, start, (start + end) / 2, end, 100].map((percent, i) => ({
    label: ["起幅", "动作前段", "动作中段", "动作后段", "落幅"][i],
    frame: Math.round((percent / 100) * (count.value - 1)),
  }));
});

let seekTimer: ReturnType<typeof setTimeout> | null = null;

function clearSeekTimer() {
  if (seekTimer !== null) {
    clearTimeout(seekTimer);
    seekTimer = null;
  }
}

function drawFrame(force = false) {
  const clip = props.video;
  if (clip.seeking || clip.readyState < 2) return;
  if (!force && Math.abs(clip.currentTime - time.value) > 0.08) return;
  const el = canvas.value;
  const ctx = el?.getContext("2d", { alpha: false });
  if (!el || !ctx) {
    clearSeekTimer();
    failed.value = true;
    return;
  }
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(clip, 0, 0, el.width, el.height);
  clearSeekTimer();
  failed.value = false;
  ready.value = true;
}
function onSeeked() {
  drawFrame(true);
}
function onLoadedData() {
  drawFrame(false);
}
function onVideoError() {
  clearSeekTimer();
  ready.value = false;
  failed.value = true;
}
function seek(index: number) {
  const clip = props.video;
  clip.pause();
  clearSeekTimer();
  selected.value = Math.min(count.value - 1, Math.max(0, index));
  ready.value = false;
  failed.value = false;
  if (!clip.seeking && clip.readyState >= 2 && Math.abs(clip.currentTime - time.value) < 0.0001) {
    drawFrame(true);
    return;
  }
  clip.currentTime = time.value;
  seekTimer = setTimeout(() => {
    seekTimer = null;
    if (ready.value) return;
    if (clip.readyState >= 2 && !clip.seeking) {
      drawFrame(true);
    } else {
      failed.value = true;
    }
  }, 2500);
}
function magnify(event: MouseEvent) {
  const rect = canvas.value?.getBoundingClientRect();
  if (!rect) return;
  center.value = [
    (event.clientX - rect.left) / rect.width,
    (event.clientY - rect.top) / rect.height,
  ];
  if (zoom.value === 1) zoom.value = 2;
}
const transform = computed(() => {
  const z = zoom.value;
  const [x, y] = center.value.map(
    (n) => Math.min(0, Math.max(1 - z, 0.5 - n * z)) * 100,
  );
  return { transform: "translate(" + x + "%, " + y + "%) scale(" + z + ")" };
});
onMounted(() => {
  props.video.addEventListener("seeked", onSeeked);
  props.video.addEventListener("loadeddata", onLoadedData);
  props.video.addEventListener("error", onVideoError);
  seek(0);
});
onUnmounted(() => {
  clearSeekTimer();
  props.video.removeEventListener("seeked", onSeeked);
  props.video.removeEventListener("loadeddata", onLoadedData);
  props.video.removeEventListener("error", onVideoError);
});
</script>

<template>
  <section
    class="co-stack co-motion-inspection"
    aria-label="H3 运动参考逐帧检查"
  >
    <div class="co-row co-gap">
      <strong>运动参考 · 第 {{ selected + 1 }} / {{ count }} 帧</strong>
      <span class="co-hint"
        >{{ ((selected * seconds) / (count - 1)).toFixed(2) }} 秒</span
      >
    </div>
    <p class="co-hint">
      H3 会参考画面里的手和道具。{{
        anchor ? "先对照首帧，核对手的数量和持物位置。" : ""
      }}点击画面放大，逐帧检查手指、手腕与接触点。放大不影响上传。
    </p>
    <div class="co-motion-stills">
      <figure v-if="plate">
        <img
          :src="plate"
          :alt="selected === 0 ? '本镜首帧对照' : '本镜尾帧对照'"
        />
        <figcaption>{{ selected === 0 ? "拍摄首帧" : "拍摄尾帧" }}</figcaption>
      </figure>
      <figure>
        <div class="co-motion-window" :aria-busy="!ready">
          <canvas
            ref="canvas"
            :width="size.w"
            :height="size.h"
            :style="transform"
            aria-label="运动参考画面"
            @click="magnify"
          />
        </div>
        <figcaption>
          {{ failed ? "画面读取失败" : ready ? "白模参考" : "定位中" }}
        </figcaption>
      </figure>
    </div>
    <input
      type="range"
      min="0"
      :max="count - 1"
      :value="selected"
      step="1"
      aria-label="运动参考帧"
      :aria-valuetext="'第 ' + (selected + 1) + ' 帧'"
      @input="seek(($event.target as HTMLInputElement).valueAsNumber)"
    />
    <div class="co-row co-gap">
      <button
        type="button"
        class="co-btn co-small"
        :disabled="selected === 0"
        @click="seek(selected - 1)"
      >
        上一帧
      </button>
      <button
        type="button"
        class="co-btn co-small"
        :disabled="selected === count - 1"
        @click="seek(selected + 1)"
      >
        下一帧
      </button>
      <button
        v-for="z in [1, 2, 4]"
        :key="z"
        type="button"
        class="co-btn co-small"
        :class="{ 'is-chosen': zoom === z }"
        :aria-pressed="zoom === z"
        @click="zoom = z"
      >
        {{ z }}×
      </button>
    </div>
    <div class="co-row co-gap">
      <button
        v-for="target in targets"
        :key="target.label"
        type="button"
        class="co-btn co-small co-quiet"
        @click="seek(target.frame)"
      >
        {{ target.label }}
      </button>
    </div>
  </section>
</template>

<style>
#co-short-drama .co-app .co-motion-inspection {
  & .co-motion-stills {
    display: flex;
    gap: 8px;
    justify-content: center;
    align-items: flex-end;
  }
  & figure {
    min-width: 0;
    margin: 0;
    text-align: center;
    color: var(--co-muted);
    font-size: 12px;
  }
  & .co-motion-window {
    overflow: hidden;
    border-radius: var(--co-radius-sm, 8px);
    background: var(--co-cinema);
  }
  & canvas,
  & img {
    display: block;
    max-width: 100%;
    max-height: min(52vh, 480px);
    width: auto;
    height: auto;
    margin: auto;
  }
  & canvas {
    cursor: zoom-in;
    transform-origin: top left;
  }
  & [aria-busy="true"] canvas {
    visibility: hidden;
  }
  & input[type="range"] {
    width: 100%;
    accent-color: var(--co-accent);
  }
}
</style>
