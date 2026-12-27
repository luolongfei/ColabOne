<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import {
  PhCheck,
  PhArrowsClockwise,
  PhNotePencil,
  PhX,
} from "@phosphor-icons/vue";
import { colabOneDramaReviewStates } from "./colabOneDramaProduction";
import type { ColabOneDramaShot } from "./colabOneShortDrama";
import "./colabOneDramaProduction.css";

const props = defineProps<{ shot: ColabOneDramaShot }>();
const emit = defineEmits<{ checkpoint: [] }>();
const writing = ref(false);
const input = ref<HTMLTextAreaElement>();
watch(
  () => props.shot.id,
  () => {
    writing.value = false;
  },
);
function mark(state: keyof typeof colabOneDramaReviewStates) {
  emit("checkpoint");
  if (props.shot.review === state) delete props.shot.review;
  else props.shot.review = state;
}
async function editMemo() {
  writing.value = true;
  await nextTick();
  input.value?.focus();
}
</script>
<template>
  <div class="co-take-review" role="group" aria-label="审片标记">
    <div class="co-row co-gap">
      <button
        v-for="(label, state) in colabOneDramaReviewStates"
        :key="state"
        class="co-btn co-small"
        :class="{
          'is-chosen': shot.review === state,
          'is-retain': state === 'retain',
        }"
        :aria-pressed="shot.review === state"
        :title="shot.review === state ? '取消标记' : label"
        @click="mark(state)"
      >
        <PhCheck v-if="state === 'retain'" /><PhArrowsClockwise v-else />{{
          label
        }}<PhX v-if="shot.review === state" :size="11" />
      </button>
      <button
        class="co-btn co-quiet co-small"
        :aria-expanded="writing"
        @click="writing ? (writing = false) : editMemo()"
      >
        <PhNotePencil />{{
          writing ? "收起" : shot.memo ? "编辑备注" : "添加备注"
        }}
      </button>
    </div>
    <textarea
      v-if="writing"
      :key="shot.id"
      ref="input"
      v-model="shot.memo"
      rows="2"
      maxlength="1000"
      aria-label="场记备注"
      placeholder="记下接戏问题或重拍要求，不影响已生成的视频"
      @keydown.esc.stop.prevent="writing = false"
      @keydown.ctrl.enter.prevent="writing = false"
    />
    <button v-else-if="shot.memo" class="co-take-memo" @click="editMemo()">
      {{ shot.memo }}
    </button>
  </div>
</template>
