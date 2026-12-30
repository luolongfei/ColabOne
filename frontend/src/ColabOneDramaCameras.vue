<script setup lang="ts">
import { computed, ref } from "vue";
import { PhCheck, PhX, PhFilmSlate } from "@phosphor-icons/vue";
import type { ColabOneDramaShot } from "./colabOneShortDrama";
import {
  colabOneDramaCameras,
  colabOneDramaCameraGroups,
  colabOneDramaCameraBlock,
  colabOneDramaCameraPlan,
  colabOneDramaCameraFor,
  colabOneDramaCameraSelected,
  type ColabOneDramaCamera,
} from "./colabOneDramaCameras";

const props = defineProps<{ shots: ColabOneDramaShot[]; index: number }>();
const emit = defineEmits<{
  close: [];
  apply: [
    items: { shot: ColabOneDramaShot; camera: ColabOneDramaCamera }[],
    sequence?: boolean,
  ];
}>();
const shot = computed(() => props.shots[props.index]);
const suggestions = computed(() => colabOneDramaCameraPlan(props.shots));
const recommended = computed(
  () => suggestions.value.find((v) => v.index === props.index)?.camera,
);
const selected = computed(() => colabOneDramaCameraFor(shot.value));
const group = ref<string>(
  selected.value?.group ||
    recommended.value?.group ||
    colabOneDramaCameraGroups[0],
);
const all = ref(!recommended.value);
const search = ref("");
const items = computed(() =>
  colabOneDramaCameras.filter((c) =>
    search.value.trim()
      ? [c.name, c.english, c.intent]
          .join(" ")
          .toLowerCase()
          .includes(search.value.trim().toLowerCase())
      : c.group === group.value,
  ),
);
const inspected = ref<ColabOneDramaCamera>();
const example = computed(
  () =>
    inspected.value ||
    items.value.find((c) => c === selected.value) ||
    items.value.find((c) => c === recommended.value) ||
    items.value[0],
);
function onBankKeydown(event: KeyboardEvent) {
  if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  event.stopPropagation();
  emit("close");
}
</script>
<template>
  <section
    class="co-camera-bank"
    aria-label="摄影技法库"
    @keydown="onBankKeydown"
  >
    <div class="co-row co-between">
      <div class="co-row co-gap">
        <button
          class="co-btn co-small"
          :aria-pressed="!all"
          :class="{ 'is-chosen': !all }"
          @click="all = false"
        >
          第 {{ index + 1 }} 镜
        </button>
        <button
          class="co-btn co-small"
          :aria-pressed="all"
          :class="{ 'is-chosen': all }"
          @click="all = true"
        >
          全片设计
        </button>
      </div>
      <button
        class="co-btn co-quiet co-tool"
        aria-label="收起摄影设计"
        @click="emit('close')"
      >
        <PhX />
      </button>
    </div>
    <template v-if="all">
      <p>
        依据场面调度与动作选择拍法，保留已锁定的镜头和字幕卡。应用前可按镜号核对。
      </p>
      <div class="co-camera-plan" v-if="suggestions.length">
        <span v-for="item in suggestions" :key="item.shot.id">
          <b>{{ String(item.index + 1).padStart(2, "0") }}</b>{{
            item.camera.name
          }}
        </span>
      </div>
      <div class="co-row co-between">
        <span class="co-hint">{{
          suggestions.length
            ? "只应用拍法，保留景别、对白、时长和首尾帧，可撤销。"
            : "没有可调整的镜头。"
        }}</span>
        <button
          class="co-btn co-small co-primary"
          :disabled="!suggestions.length"
          @click="emit('apply', suggestions, true)"
        >
          <PhFilmSlate />应用到 {{ suggestions.length }} 镜
        </button>
      </div>
    </template>
    <p v-else-if="shot.locked || shot.kind === 'card'">
      {{ shot.locked ? "请先解锁本镜，再选运镜。" : "时间字幕不使用运镜。" }}
    </p>
    <template v-else>
      <input
        type="search"
        class="co-tech-search"
        aria-label="搜索摄影技法"
        v-model="search"
        placeholder="搜索运镜名或目的，如推轨、Dolly"
      />
      <div class="co-row co-gap co-camera-groups">
        <button
          v-for="g in colabOneDramaCameraGroups"
          :key="g"
          :aria-pressed="!search.trim() && group === g"
          @click="
            search = String();
            group = g;
            inspected = undefined;
          "
        >
          {{ g }}
        </button>
      </div>
      <div class="co-camera-grid" @mouseleave="inspected = undefined">
        <button
          v-for="c in items"
          :key="c.name"
          :class="{ 'is-chosen': colabOneDramaCameraSelected(shot, c) }"
          :aria-pressed="colabOneDramaCameraSelected(shot, c)"
          :disabled="!!colabOneDramaCameraBlock(c, shot)"
          :title="c.movement"
          @mouseenter="inspected = c"
          @focus="inspected = c"
          @click="emit('apply', [{ shot, camera: c }])"
        >
          <strong
            >{{ c.name
            }}<PhCheck v-if="colabOneDramaCameraSelected(shot, c)" /><small
              v-else-if="c === recommended"
              >推荐</small
            ></strong
          >
          <small lang="en">{{ c.english }}</small>
          <span>{{ colabOneDramaCameraBlock(c, shot) || c.intent }}</span>
        </button>
      </div>
      <p v-if="!example">没有匹配的技法，可改用类别浏览。</p>
      <p v-else class="co-camera-example">
        <b>{{ example.name }}</b>{{ example.movement }}
      </p>
      <span class="co-hint"
        >构图、角度与移焦可以和推轨等运动组合。可在「调整本镜」中分别修改或清空。{{
          shot.firstFrame || shot.lastFrame
            ? "优先保留指定画面，建议选择与首尾构图相符的拍法。"
            : ""
        }}</span
      >
    </template>
  </section>
</template>
<style scoped>
#co-short-drama .co-camera-bank {
  display: grid;
  gap: 12px;
  padding: 16px;
  margin: 12px 0 16px;
  border: 1px solid var(--co-border-secondary);
  border-radius: var(--co-radius-lg, 16px);
  background: var(--co-surface);
  box-shadow: var(--co-card-shadow);
  & .co-camera-groups {
    flex-wrap: nowrap;
    overflow-x: auto;
    gap: clamp(8px, 1.8cqi, 20px);
    border-bottom: 1px solid var(--co-border-secondary);
    scrollbar-width: none;
  }
  & .co-camera-groups button {
    flex: none;
    white-space: nowrap;
    border-bottom: 2px solid transparent;
    color: var(--co-dim);
    font-size: 13px;
    padding: 4px 2px 8px;
  }
  & .co-camera-groups button[aria-pressed="true"] {
    color: var(--co-action);
    border-color: var(--co-accent);
    font-weight: 600;
  }
  & .co-camera-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(146px, 100%), 1fr));
    gap: 8px;
  }
  & .co-camera-grid button {
    background: var(--co-elevated);
    border: 1px solid var(--co-border-secondary);
    padding: 10px 12px;
    text-align: left;
    border-radius: var(--co-radius, 10px);
    display: flex;
    gap: 5px;
    flex-direction: column;
  }
  & .co-camera-grid button:hover:enabled,
  & .co-camera-grid button.is-chosen {
    border-color: var(--co-accent);
    background: var(--co-soft);
  }
  & .co-camera-grid strong {
    display: flex;
    align-items: center;
    gap: 7px;
    font-size: 14px;
    font-weight: 610;
  }
  & .co-camera-grid small {
    font-size: 11px;
    color: var(--co-action);
    white-space: nowrap;
  }
  & .co-camera-grid small[lang] {
    font-size: 11px;
    color: var(--co-dim);
    white-space: normal;
  }
  & .co-camera-grid span {
    color: var(--co-dim);
    font-size: 12px;
  }
  & p,
  & .co-camera-example {
    font-size: 13px;
    line-height: 1.7;
  }
  & .co-camera-example {
    min-height: 3.4em;
    padding: 10px 12px;
    border-left: 3px solid var(--co-accent);
    border-radius: 0 var(--co-radius-sm, 8px) var(--co-radius-sm, 8px) 0;
    background: var(--co-subtle);
  }
  & .co-camera-example b {
    margin-right: 9px;
  }
  & .co-camera-plan {
    display: flex;
    gap: 7px;
    flex-wrap: wrap;
    max-height: 185px;
    overflow: auto;
  }
  & .co-camera-plan span {
    padding: 6px 10px;
    background: var(--co-bg);
    border: 1px solid var(--co-line);
    border-radius: 9px;
    font-size: 13px;
  }
  & .co-camera-plan b {
    margin-right: 7px;
    color: var(--co-action);
    font-variant-numeric: tabular-nums;
  }
  @container (max-width:510px) {
    padding: 11px;
    & .co-camera-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
    & .co-camera-grid button {
      padding: 9px;
    }
    & .co-camera-groups {
      gap: 9px;
      justify-content: space-between;
    }
    & .co-camera-groups button {
      font-size: 12px;
    }
  }
}
</style>
