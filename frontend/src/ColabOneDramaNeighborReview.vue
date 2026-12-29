<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from "vue";
import {
  colabOneDramaNeighborFrames,
  type ColabOneDramaNeighborFrames,
} from "./colabOneDramaNeighborFrames";
import type { ColabOneDramaShot } from "./colabOneShortDrama";

const props = defineProps<{
  source: string;
  index: number;
  issue: string;
  shots: readonly ColabOneDramaShot[];
  disabled: boolean;
  media: (
    id: string,
    signal: AbortSignal,
  ) => Promise<{ url: string; release: () => void }>;
}>();
const emit = defineEmits<{
  pause: [];
  apply: [index: number, source: string, pair: ColabOneDramaNeighborFrames];
}>();
const frames = ref<ColabOneDramaNeighborFrames>();
const error = ref("");
const loading = ref(false);
const confirmed = ref(false);
let request: AbortController | undefined;
function clear() {
  request?.abort();
  request = undefined;
  error.value = "";
  frames.value = undefined;
  confirmed.value = loading.value = false;
}
watch(
  [
    () => props.index,
    () => props.source,
    () => props.issue,
    () => props.disabled,
    () =>
      JSON.stringify(
        props.shots.map((s) => [
          s.id,
          s.take,
          s.seconds,
          s.review,
          s.firstFrame,
          s.lastFrame,
          s.continueFrom,
        ]),
      ),
  ],
  clear,
  { flush: "sync" },
);
onBeforeUnmount(clear);

async function read() {
  if (loading.value || props.disabled || !props.source) return;
  clear();
  emit("pause");
  const controller = (request = new AbortController());
  const { signal } = controller;
  loading.value = true;
  let local: Awaited<ReturnType<typeof props.media>> | undefined;
  try {
    local = await props.media(props.source, signal);
    signal.throwIfAborted();
    const pair = await colabOneDramaNeighborFrames(
      local.url,
      props.shots,
      props.index,
      signal,
    );
    if (!signal.aborted) frames.value = pair;
  } catch (e) {
    if (!signal.aborted)
      error.value = e instanceof Error ? e.message : "本地净版取帧失败。";
  } finally {
    local?.release();
    if (request === controller) loading.value = false;
  }
}
function apply() {
  if (
    !props.disabled &&
    confirmed.value &&
    frames.value &&
    props.source &&
    !props.issue
  )
    emit("apply", props.index, props.source, frames.value);
}
</script>

<template>
  <section
    v-if="index > 0 && index + 1 < shots.length"
    class="co-neighbor"
    aria-label="相邻镜头接戏"
  >
    <div class="co-row co-between">
      <strong>第 {{ index + 1 }} 镜 · 接戏对照</strong>
      <button
        v-if="frames || loading"
        class="co-btn co-small"
        type="button"
        @click="clear"
      >
        {{ loading ? "取消取帧" : "收起对照" }}
      </button>
      <button
        v-else-if="source"
        type="button"
        class="co-btn co-small"
        :disabled="disabled"
        @click="read"
      >
        对照前后实拍
      </button>
    </div>
    <p v-if="!source" class="co-hint">缺少已核实的无字幕净版，无法取帧。</p>
    <p v-else-if="loading" class="co-hint" role="status">
      正在本地核对净版帧序
    </p>
    <p v-else-if="error" class="co-hint" role="alert">{{ error }}</p>
    <template v-else-if="frames">
      <div class="co-neighbor-frames">
        <figure
          v-for="[label, url] in [
            ['上镜末帧', frames.previousLast],
            ['本镜首帧', frames.currentFirst],
            ['本镜末帧', frames.currentLast],
            ['下镜首帧', frames.nextFirst],
          ]"
          :key="label"
        >
          <img :src="url" :alt="label" />
          <figcaption>{{ label }}</figcaption>
        </figure>
      </div>
      <p v-if="issue" class="co-hint">{{ issue }}</p>
      <template v-else>
        <p class="co-hint">
          用上镜末帧和下镜首帧固定本镜两端，替换本镜原首尾帧和自动接拍，标为待重拍。邻镜后续修改时请重新取帧。可撤销，不会发起拍摄。
        </p>
        <p v-if="shots[index]?.motion?.enabled" class="co-hint">
          应用后还需按新首尾帧复核白模。
        </p>
        <label class="co-row co-gap">
          <input v-model="confirmed" type="checkbox" :disabled="disabled" />
          已核对机位、站位、发型和道具交接
        </label>
        <button
          class="co-btn co-small"
          type="button"
          :disabled="disabled || !confirmed"
          @click="apply"
        >
          设为本镜首尾帧并标记重拍
        </button>
      </template>
    </template>
  </section>
</template>

<style scoped>
.co-neighbor {
  display: grid;
  gap: 8px;
  min-width: 0;
}
.co-neighbor-frames {
  display: grid;
  gap: 10px 6px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.co-neighbor-frames figure {
  display: grid;
  margin: 0;
  min-width: 0;
  gap: 4px;
}
.co-neighbor-frames img {
  width: 100%;
  max-height: 210px;
  object-fit: contain;
  background: var(--co-bg);
  border-radius: 6px;
}
.co-neighbor-frames figcaption {
  text-align: center;
  font-size: 12px;
}
</style>
