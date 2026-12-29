<script setup lang="ts">
import { Select as ASelect } from "ant-design-vue";
import { computed, ref } from "vue";
import {
  COLABONE_DRAMA_READING_LIMIT,
  colabOneDramaEditLineText,
  colabOneDramaReadingChoices,
  colabOneDramaSetReading,
} from "./colabOneDramaReadings";
import { colabOneDramaLineTypes } from "./colabOneDramaSpeech";
import type {
  ColabOneDramaLine,
  ColabOneDramaShot,
} from "./colabOneShortDrama";

const props = defineProps<{
  line: ColabOneDramaLine;
  shot: ColabOneDramaShot;
}>();
const emit = defineEmits<{
  checkpoint: [];
  edited: [];
  error: [message: string];
}>();
const selected = ref<number>();
// Keep Vue's native v-model IME handling. A cancelled composition must not
// erase the line's existing pronunciation choices.
const text = computed({
  get: () => props.line.text,
  set: (value: string) => {
    colabOneDramaEditLineText(props.shot, props.line, value);
    selected.value = undefined;
    emit("edited");
  },
});
const choices = computed(() => colabOneDramaReadingChoices(text.value));
const active = computed(
  () =>
    choices.value.find((entry) => entry.index === selected.value) ??
    choices.value[0],
);
const marked = computed(
  () => new Map(props.line.readings?.map((r) => [r.index, r.pinyin])),
);
const current = computed(() => marked.value.get(active.value?.index) ?? "");
const full = computed(() => marked.value.size >= COLABONE_DRAMA_READING_LIMIT);
function label(index: number, options: Record<string, string>) {
  return options[marked.value.get(index) ?? ""]?.split(" · ")[0];
}
const positions = computed(() =>
  choices.value.map(({ index, before, char, after, options }) => ({
    value: index,
    label:
      "第 " +
      (index + 1) +
      " 字 · " +
      before +
      "【" +
      char +
      "】" +
      after +
      " " +
      (label(index, options) || "自动"),
  })),
);
function selectPosition(value: unknown) {
  if (typeof value === "number" && !props.shot.locked) selected.value = value;
}
const summary = computed(() => {
  const marks = choices.value.flatMap(({ index, char, options }) => {
    const tone = label(index, options);
    return tone ? [char + " " + tone] : [];
  });
  if (marks.length > 3)
    return marks.slice(0, 2).join("、") + " 等 " + marks.length + " 处";
  return marks.join("、") || choices.value.length + " 处可选";
});
function choose(pinyin: string) {
  try {
    colabOneDramaSetReading(
      props.shot,
      props.line,
      active.value.index,
      pinyin,
      () => emit("checkpoint"),
    );
  } catch (error) {
    emit("error", error instanceof Error ? error.message : String(error));
  }
}
</script>

<template>
  <textarea
    class="co-line-text"
    :id="'co-drama-line-' + line.id"
    rows="1"
    aria-label="输入台词"
    :placeholder="'输入' + colabOneDramaLineTypes[line.delivery ?? 'dialogue']"
    maxlength="1200"
    :disabled="shot.locked"
    v-model="text"
    @blur="emit('edited')"
  />
  <details v-if="active" class="co-readings">
    <summary>
      多音字
      <span aria-live="polite" :class="{ 'is-set': marked.size }">{{
        summary
      }}</span>
    </summary>
    <div class="co-row co-gap co-reading-options">
      <ASelect
        v-if="choices.length > 1"
        class="co-reading-position"
        aria-label="选择多音字位置"
        :disabled="shot.locked"
        :value="active.index"
        :options="positions"
        :dropdown-match-select-width="false"
        @change="selectPosition"
      />
      <span v-else
        >第 {{ active.index + 1 }} 字 · {{ active.before
        }}<b>{{ active.char }}</b
        >{{ active.after }}</span
      >
      <div
        class="co-row co-gap"
        role="group"
        :aria-label="
          '第 ' + (active.index + 1) + ' 字「' + active.char + '」读音'
        "
      >
        <button
          type="button"
          class="co-btn co-small"
          :disabled="shot.locked"
          :aria-pressed="!current"
          :class="{ 'is-chosen': !current }"
          @click="choose('')"
        >
          自动
        </button>
        <button
          v-for="(name, value) in active.options"
          :key="value"
          type="button"
          class="co-btn co-small"
          :disabled="shot.locked || (full && !current)"
          :aria-pressed="current === value"
          :class="{ 'is-chosen': current === value }"
          @click="choose(value)"
        >
          {{ name }}
        </button>
      </div>
    </div>
    <small class="co-hint">
      <template v-if="full"
        >每句最多指定
        {{ COLABONE_DRAMA_READING_LIMIT }} 处，可将其他字改回自动。</template
      >
      仅提示 H3 发音，原文和字幕不变。修改本句会清空指定读音。
    </small>
  </details>
</template>

<style scoped>
.co-readings {
  margin-inline-start: 31px;
  color: var(--co-dim);
  font-size: 12px;
}
.co-readings summary {
  padding-block: 3px;
}
.co-readings summary span {
  margin-inline-start: 6px;
}
.co-readings .is-set,
.co-reading-options b {
  color: var(--co-action);
}
.co-reading-options {
  margin: 6px 0;
  font-size: 13px;
  color: var(--co-ink);
}
.co-reading-position {
  width: min(100%, 19em);
}
@container (max-width: 580px) {
  .co-readings {
    margin-inline-start: 0;
  }
  .co-reading-position {
    width: 100%;
  }
}
</style>
