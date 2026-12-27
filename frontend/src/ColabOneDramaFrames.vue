<script setup lang="ts">
import { ref } from "vue";
import {
  PhArrowsClockwise,
  PhImage,
  PhSparkle,
  PhX,
} from "@phosphor-icons/vue";
import type { ColabOneDramaShot } from "./colabOneShortDrama";

const props = defineProps<{
  shot?: ColabOneDramaShot;
  photos: Record<string, string>;
  previous?: string;
  provider?: string;
  allowExternal: boolean;
}>();
const emit = defineEmits<{
  upload: [side: "firstFrame" | "lastFrame", files: File[]];
  update: [first?: string, last?: string];
  infer: [];
  settings: [];
}>();
const slots = [
  { key: "firstFrame", name: "首帧" },
  { key: "lastFrame", name: "尾帧" },
] as const;
const input = ref<HTMLInputElement>();
const selected = ref<"firstFrame" | "lastFrame">("firstFrame");
function pick(key: typeof selected.value) {
  selected.value = key;
  input.value?.click();
}
function upload(key: typeof selected.value, files?: FileList | null) {
  if (!files?.length || props.shot?.locked) return;
  emit("upload", key, Array.from(files));
  if (input.value) input.value.value = "";
}
function clear(key: typeof selected.value) {
  emit(
    "update",
    key === "firstFrame" ? undefined : props.shot?.firstFrame,
    key === "lastFrame" ? undefined : props.shot?.lastFrame,
  );
}
</script>
<template>
  <fieldset class="co-frame-pair" :disabled="shot?.locked" aria-label="首尾帧">
    <input
      hidden
      ref="input"
      type="file"
      multiple
      accept="image/png,image/jpeg,image/webp"
      @change="upload(selected, input?.files)"
    />
    <div class="co-frame-slots">
      <div
        v-for="slot in slots"
        :key="slot.key"
        class="co-frame-slot"
        :class="{ 'is-filled': shot?.[slot.key] }"
        @dragover.prevent
        @drop.prevent="upload(slot.key, $event.dataTransfer?.files)"
      >
        <button
          class="co-pick-frame"
          :aria-label="(shot?.[slot.key] ? '替换' : '上传') + slot.name"
          :title="'点选或拖入' + slot.name + '，同时选两张可按顺序放入首尾帧'"
          @click="pick(slot.key)"
        >
          <img
            v-if="shot?.[slot.key]"
            :src="photos[shot[slot.key]!]"
            :alt="slot.name"
          />
          <PhImage v-else :size="21" />
          <span
            ><b>{{ slot.name }}</b
            ><small>{{ shot?.[slot.key] ? "点击替换" : "可选" }}</small></span
          >
        </button>
        <button
          v-if="shot?.[slot.key]"
          class="co-btn co-tool co-clear-frame"
          :aria-label="'移除' + slot.name"
          :title="'移除' + slot.name"
          @click="clear(slot.key)"
        >
          <PhX />
        </button>
      </div>
      <button
        v-if="shot?.firstFrame || shot?.lastFrame"
        class="co-btn co-tool co-swap-frames"
        aria-label="交换首尾帧"
        title="交换首尾帧"
        @click="emit('update', shot.lastFrame, shot.firstFrame)"
      >
        <PhArrowsClockwise :size="18" />
      </button>
    </div>
    <div v-if="previous && !shot?.firstFrame" class="co-row">
      <button
        class="co-btn co-quiet co-small co-use-previous"
        @click="emit('update', previous, shot?.lastFrame)"
      >
        <img :src="photos[previous]" alt="" />用上镜尾帧接拍
      </button>
    </div>
    <div
      v-if="shot?.firstFrame || shot?.lastFrame"
      class="co-row co-between co-frame-infer"
    >
      <span class="co-hint">{{
        provider
          ? "点推演时会将所选图片和剧情上下文发给" + provider + "。"
          : "可直接拍摄，也可以自己写画面变化。"
      }}</span>
      <button
        v-if="provider"
        class="co-btn co-small co-ai"
        @click="emit('infer')"
      >
        <PhSparkle />AI 推演剧情
      </button>
      <button
        v-else-if="allowExternal"
        class="co-btn co-small"
        @click="emit('settings')"
      >
        设置看图模型
      </button>
    </div>
  </fieldset>
</template>
