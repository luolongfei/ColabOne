<script setup lang="ts">
import { Select as ASelect } from "ant-design-vue";
import { computed } from "vue";
import type {
  ColabOneDramaRole,
  ColabOneDramaShot,
} from "./colabOneShortDrama";
import {
  colabOneDramaBeats,
  colabOneDramaBeatFor,
  colabOneDramaBeatCast,
  colabOneDramaBeatExtras,
} from "./colabOneDramaBeats";
const props = defineProps<{
  shot: ColabOneDramaShot;
  roles: ColabOneDramaRole[];
}>();
const emit = defineEmits<{ checkpoint: [] }>();
const beat = computed(() => colabOneDramaBeatFor(props.shot));
const choice = computed(() => props.shot.setup?.blockingBeat || "自动");
const items = ["自动", ...colabOneDramaBeats.map((b) => b.name), "不套用"];
const parts = ["起幅", "动作接点", "落幅"];
const cast = computed(() =>
  colabOneDramaBeatCast(props.shot, props.roles).map((r) => r.name),
);
const positions = ["initiator", "recipient"] as const;
type Position = (typeof positions)[number];
function options(at: Position) {
  const other =
    props.shot.setup?.[at === "recipient" ? "initiator" : "recipient"];
  const extra = colabOneDramaBeatExtras(beat.value?.name || "", at);
  return [
    { value: "", label: "按剧本" },
    ...[...new Set([...cast.value, ...extra])].map((n) => ({
      value: n,
      label: n,
      disabled: n === other,
    })),
  ];
}
function choose(name: string) {
  if (props.shot.locked || name === choice.value) return;
  emit("checkpoint");
  const setup = (props.shot.setup ??= {});
  setup.pace ||= "自动";
  if (name === "自动") delete setup.blockingBeat;
  else setup.blockingBeat = name;
  delete setup.initiator;
  delete setup.recipient;
}
function assign(at: Position, value: unknown) {
  if (props.shot.locked || !beat.value || typeof value !== "string") return;
  if (
    !options(at).some(
      (o) => o.value === value && !("disabled" in o && o.disabled),
    )
  )
    return;
  emit("checkpoint");
  const setup = (props.shot.setup ??= {});
  setup.pace ||= "自动";
  setup.blockingBeat = beat.value.name;
  if (value) setup[at] = value;
  else delete setup[at];
}
</script>
<template>
  <details
    v-if="shot.kind !== 'cutaway' && shot.kind !== 'card' && !shot.excludeCast"
    class="co-notes co-beats"
  >
    <summary>
      动作分拍 ·
      {{ choice === "自动" && beat ? "自动识别" + beat.name : choice }}
      <span v-if="beat" class="co-hint">{{ beat.term }}</span>
    </summary>
    <div class="co-stack">
      <div class="co-row co-gap" role="group" aria-label="动作分拍">
        <button
          v-for="name in items"
          :key="name"
          type="button"
          class="co-btn co-small"
          :class="{ 'is-chosen': choice === name }"
          :aria-pressed="choice === name"
          :disabled="shot.locked"
          @click="choose(name)"
        >
          {{ name }}
        </button>
      </div>
      <template v-if="beat">
        <div class="co-beat-parts" aria-live="polite">
          <div v-for="(part, i) in beat.parts" :key="parts[i]">
            <small>{{ parts[i] }}</small><span>{{ part }}</span>
          </div>
        </div>
        <div class="co-director-fields">
          <div
            v-for="at in positions.slice(0, beat.b ? 2 : 1)"
            :key="at"
            class="co-field"
          >
            <span>{{ at === "initiator" ? beat.a : beat.b }}</span>
            <ASelect
              :aria-label="at === 'initiator' ? beat.a : beat.b"
              :disabled="shot.locked"
              :value="
                options(at).find((o) => o.value === shot.setup?.[at])?.value ||
                ''
              "
              :options="options(at)"
              @change="(v: unknown) => assign(at, v)"
            />
          </div>
        </div>
        <small class="co-hint"
          >同一镜内连续完成。选定人物会固定这组分拍，未指定的动作按剧本执行。</small
        >
      </template>
      <small v-else class="co-hint">{{
        choice === "不套用"
          ? "只按剧本和节奏安排动作。"
          : "按本镜画面识别动作。也可以选一种拍法，指定谁先动、谁接应。"
      }}</small>
    </div>
  </details>
</template>
<style>
#co-short-drama .co-app .co-beats {
  & .co-beat-parts {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px;
  }
  & .co-beat-parts div {
    background: var(--co-subtle);
    border: 1px solid var(--co-border-secondary);
    border-radius: var(--co-radius-sm, 8px);
    padding: 8px 10px;
    line-height: 1.55;
    font-size: 12.5px;
  }
  & .co-beat-parts small {
    display: block;
    color: var(--co-dim);
    font-size: 12px;
    font-weight: 500;
  }
  & .co-row {
    flex-wrap: wrap;
  }
}
</style>
