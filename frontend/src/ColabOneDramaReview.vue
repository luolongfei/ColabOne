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

// Preserve tagged retake reasons per shot/take so switching to "选用" and back
// never silently wipes the director's already checked retake reasons.
const stashedRetakeIssues = new Map<string, readonly string[]>();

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
function stashKey() {
  return props.shot.id + ":" + props.shot.take;
}
function mark(action: Parameters<typeof colabOneDramaReviewChange>[1]) {
  const key = stashKey();
  const prevIssues = note.value.issues;
  const wasRetake = props.shot.review === "retake";
  const update = colabOneDramaReviewChange(props.shot, action);
  if (!update) return;
  emit("pause");
  emit("checkpoint");
  if (wasRetake && update.review !== "retake" && prevIssues.length) {
    stashedRetakeIssues.set(key, [...prevIssues]);
  }
  if (update.review) props.shot.review = update.review;
  else delete props.shot.review;
  if (update.memo) props.shot.memo = update.memo;
  else delete props.shot.memo;

  // Restore stashed reasons seamlessly when switching back to "待重拍".
  if (action === "retake" && props.shot.review === "retake") {
    const saved = stashedRetakeIssues.get(key);
    if (saved?.length) {
      for (const issue of saved) {
        const next = colabOneDramaReviewChange(
          props.shot,
          issue as (typeof colabOneDramaReviewIssues)[number],
        );
        if (next) {
          if (next.review) props.shot.review = next.review;
          if (next.memo) props.shot.memo = next.memo;
        }
      }
    }
  } else if (
    action !== "retain" &&
    action !== "retake" &&
    props.shot.review === "retake"
  ) {
    const current = colabOneDramaReviewNote(props.shot).issues;
    if (current.length) stashedRetakeIssues.set(key, [...current]);
    else stashedRetakeIssues.delete(key);
  }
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
function onMemoKeydown(event: KeyboardEvent) {
  if (event.isComposing) return;
  if (event.key === "Escape") {
    event.stopPropagation();
    event.preventDefault();
    writing.value = false;
    return;
  }
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    writing.value = false;
  }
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
        type="button"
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
        type="button"
        class="co-btn co-quiet co-small"
        :aria-expanded="writing"
        @click="writing ? (writing = false) : editMemo()"
      >
        <PhNotePencil />{{
          writing ? "完成备注" : memo ? "编辑备注" : "添加备注"
        }}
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
        type="button"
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
      placeholder="记下接戏问题或重拍要求（Ctrl / ⌘ + Enter 完成），不影响已生成的视频"
      @keydown="onMemoKeydown"
    />
    <button
      v-else-if="memo"
      type="button"
      class="co-take-memo"
      @click="editMemo()"
    >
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
          type="button"
          class="co-btn co-small co-quiet"
          :title="'上一处待重拍 · 第 ' + (nav.previous + 1) + ' 镜'"
          @click="jump(nav.previous)"
        >
          上一处
        </button>
        <button
          type="button"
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
