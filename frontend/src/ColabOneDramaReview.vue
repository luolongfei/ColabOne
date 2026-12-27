<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { PhCheck, PhArrowsClockwise, PhNotePencil } from "@phosphor-icons/vue";
import {
  colabOneDramaRetakeNav,
  colabOneDramaReviewChange,
  colabOneDramaReviewIssues,
  colabOneDramaReviewNote,
  colabOneDramaReviewStates,
} from "./colabOneDramaProduction";
import type { ColabOneDramaShot } from "./colabOneShortDrama";
import "./colabOneDramaProduction.css";
import "./colabOneDramaReview.css";

const props = defineProps<{
  shot: ColabOneDramaShot;
  shots?: ColabOneDramaShot[];
}>();
const emit = defineEmits<{
  checkpoint: [];
  pause: [];
  seek: [index: number];
}>();
const writing = ref(false);
const input = ref<HTMLTextAreaElement>();
const note = computed(() => colabOneDramaReviewNote(props.shot));
const memo = computed({
  get: () => note.value.note,
  set: (value: string) => {
    const text = [note.value.header, value].filter(Boolean).join("\n");
    if (text) props.shot.memo = text;
    else delete props.shot.memo;
  },
});
const options = computed(() =>
  colabOneDramaReviewIssues.map((issue) => ({
    issue,
    selected: note.value.issues.includes(issue),
    disabled: !colabOneDramaReviewChange(props.shot, issue),
  })),
);
const nav = computed(() =>
  props.shots ? colabOneDramaRetakeNav(props.shots, props.shot.id) : null,
);
watch(
  () => props.shot.id,
  () => {
    writing.value = false;
  },
);
function mark(action: Parameters<typeof colabOneDramaReviewChange>[1]) {
  const update = colabOneDramaReviewChange(props.shot, action);
  if (!update) return;
  emit("pause");
  emit("checkpoint");
  if (update.review) props.shot.review = update.review;
  else delete props.shot.review;
  if (update.memo) props.shot.memo = update.memo;
  else delete props.shot.memo;
}
function jump(index?: number) {
  if (index === undefined) return;
  emit("pause");
  emit("seek", index);
}
async function editMemo() {
  emit("pause");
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
        v-show="
          state !== 'retake' || shot.kind !== 'card' || shot.review === 'retake'
        "
        :key="state"
        class="co-btn co-small"
        :class="{
          'is-chosen': shot.review === state,
          'is-retain': state === 'retain',
        }"
        :aria-pressed="shot.review === state"
        :title="shot.review === state ? '取消“' + label + '”标记' : label"
        @click="mark(state)"
      >
        <PhCheck v-if="state === 'retain'" /><PhArrowsClockwise v-else />{{
          label
        }}
      </button>
      <button
        class="co-btn co-quiet co-small"
        :aria-expanded="writing"
        @click="writing ? (writing = false) : editMemo()"
      >
        <PhNotePencil />{{ writing ? "收起" : memo ? "编辑备注" : "添加备注" }}
      </button>
    </div>
    <div
      v-if="
        shot.kind !== 'card' && (shots || writing || shot.review === 'retake')
      "
      class="co-take-issues"
      role="group"
      aria-label="快速标记重拍原因"
    >
      <span class="co-hint co-take-label">{{
        shot.review === "retake" ? "重拍原因，可多选" : "点选即标为待重拍"
      }}</span>
      <button
        v-for="{ issue, selected, disabled } in options"
        :key="issue"
        class="co-btn co-small"
        :class="{ 'is-chosen': selected }"
        :aria-pressed="selected"
        :disabled="disabled"
        :title="
          disabled
            ? '请先精简备注'
            : selected
              ? '移除此原因，保留待重拍标记'
              : '标记待重拍并记录原因'
        "
        @click="mark(issue)"
      >
        {{ issue }}
      </button>
      <span
        v-if="options.some((item) => item.disabled)"
        class="co-hint"
        role="status"
      >
        备注已接近字数上限，请精简后再添加原因。
      </span>
    </div>
    <span v-if="shot.review === 'retake' && shot.locked" class="co-hint"
      >本镜已锁定，解锁后才能重拍。</span
    >
    <textarea
      v-if="writing"
      :key="shot.id"
      ref="input"
      v-model="memo"
      rows="2"
      :maxlength="note.limit"
      aria-label="场记备注"
      placeholder="记下接戏问题或重拍要求，不影响已生成的视频"
      @keydown.esc.stop.prevent="!$event.isComposing && (writing = false)"
      @keydown.ctrl.enter.prevent="!$event.isComposing && (writing = false)"
    />
    <button v-else-if="memo" class="co-take-memo" @click="editMemo()">
      {{ memo }}
    </button>
    <div
      v-if="nav && nav.next !== undefined"
      class="co-row co-between co-take-nav"
      role="group"
      aria-label="待重拍镜头导航"
    >
      <span class="co-hint"
        >待重拍
        {{
          nav.position ? nav.position + "/" + nav.count : nav.count + " 镜"
        }}</span
      >
      <div class="co-row">
        <button
          v-if="nav.previous !== nav.next && nav.previous !== undefined"
          class="co-btn co-small co-quiet"
          :title="'上一处待重拍 · 第 ' + (nav.previous + 1) + ' 镜'"
          @click="jump(nav.previous)"
        >
          上一处
        </button>
        <button
          class="co-btn co-small co-quiet"
          :title="'下一处待重拍 · 第 ' + (nav.next + 1) + ' 镜'"
          @click="jump(nav.next)"
        >
          {{
            nav.previous === nav.next
              ? "查看第 " + (nav.next + 1) + " 镜"
              : "下一处"
          }}
        </button>
      </div>
    </div>
  </div>
</template>
