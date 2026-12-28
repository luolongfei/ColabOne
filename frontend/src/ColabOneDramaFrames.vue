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
  continuationIssue?: string;
  provider?: string;
  allowExternal: boolean;
}>();
const emit = defineEmits<{
  upload: [side: "firstFrame" | "lastFrame", files: File[]];
  update: [first?: string, last?: string];
  continuation: [use: boolean];
  infer: [];
  settings: [];
}>();
const slots = [
  { key: "firstFrame", name: "首帧" },
  { key: "lastFrame", name: "尾帧" },
] as const;
const input = ref<HTMLInputElement>();
const selected = ref<"firstFrame" | "lastFrame">("firstFrame");
const dragOver = ref<"" | "firstFrame" | "lastFrame">("");
function pick(key: typeof selected.value) {
  selected.value = key;
  input.value?.click();
}
function upload(key: typeof selected.value, files?: FileList | null) {
  dragOver.value = "";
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
    <div
      v-if="shot?.firstFrame || shot?.lastFrame"
      class="co-row co-between co-frame-head"
    >
      <span class="co-hint">拖入两张图可按顺序同时填充首尾帧</span>
      <button
        type="button"
        class="co-btn co-small co-quiet co-swap-frames"
        aria-label="交换首尾帧"
        title="交换首尾帧"
        @click="emit('update', shot.lastFrame, shot.firstFrame)"
      >
        <PhArrowsClockwise :size="15" />交换首尾
      </button>
    </div>
    <div class="co-frame-slots">
      <div
        v-for="slot in slots"
        :key="slot.key"
        class="co-frame-slot"
        :class="{
          'is-filled': shot?.[slot.key],
          'is-dragover': dragOver === slot.key,
        }"
        @dragover.prevent="dragOver = slot.key"
        @dragleave="if (dragOver === slot.key) dragOver = '';"
        @drop.prevent="upload(slot.key, $event.dataTransfer?.files)"
      >
        <button
          type="button"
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
          <PhImage v-else :size="20" />
          <span
            ><b>{{ slot.name }}</b
            ><small>{{ shot?.[slot.key] ? "点击替换" : "可选" }}</small></span
          >
        </button>
        <button
          v-if="shot?.[slot.key]"
          type="button"
          class="co-btn co-tool co-clear-frame"
          :aria-label="'移除' + slot.name"
          :title="'移除' + slot.name"
          @click="clear(slot.key)"
        >
          <PhX />
        </button>
      </div>
    </div>
    <template v-if="shot && continuationIssue !== undefined">
      <label v-if="shot.continueFrom || !continuationIssue" class="co-row">
        <input
          type="checkbox"
          :checked="!!shot.continueFrom"
          :disabled="shot.locked"
          @change="emit('continuation', !shot.continueFrom)"
        />
        同机位接拍，沿用上镜实拍尾帧
      </label>
      <p v-if="shot.continueFrom" class="co-hint">
        {{ continuationIssue || "拍摄时读取上一镜的干净尾帧。若改拍上一镜，后续接拍镜头也会更新。" }}
      </p>
      <p v-else-if="continuationIssue" class="co-hint">本镜{{ continuationIssue }}</p>
    </template>
    <div v-if="previous && !shot?.firstFrame && !shot?.continueFrom" class="co-row">
      <button
        type="button"
        class="co-btn co-quiet co-small co-use-previous"
        @click="emit('update', previous, shot?.lastFrame)"
      >
        <img :src="photos[previous]" alt="" />使用上镜指定的尾图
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
        type="button"
        class="co-btn co-small co-ai"
        @click="emit('infer')"
      >
        <PhSparkle />AI 推演剧情
      </button>
      <button
        v-else-if="allowExternal"
        type="button"
        class="co-btn co-small"
        @click="emit('settings')"
      >
        设置看图模型
      </button>
    </div>
  </fieldset>
</template>
