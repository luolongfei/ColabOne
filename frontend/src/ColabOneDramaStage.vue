<script setup lang="ts">
import { Select as ASelect } from "ant-design-vue";
import { computed } from "vue";
import type {
  ColabOneDramaShot,
  ColabOneDramaPlan,
} from "./colabOneShortDrama";
import {
  colabOneStageActors,
  colabOneStageEligible,
  colabOneStageOptions,
  colabOneStagePair,
} from "./colabOneDramaStage";
import {
  colabOneDramaMotionSource,
  colabOneDramaStageReady,
} from "./colabOneDramaMotion";
const props = defineProps<{
  shot: ColabOneDramaShot;
  plan: ColabOneDramaPlan;
  native: boolean;
  ai: boolean;
  loaded: boolean;
}>();
const emit = defineEmits<{
  checkpoint: [];
  stage: [mode: "decide" | "render"];
}>();
const actors = computed(() => colabOneStageActors(props.shot, props.plan));
const eligible = computed(
  () => props.native && colabOneStageEligible(props.shot, props.plan),
);
const stage = computed(() => props.shot.stage);
const layout = computed(() => stage.value?.layout);
const rendered = computed(() =>
  colabOneDramaStageReady(props.shot, props.plan),
);
const fresh = computed(
  () =>
    stage.value?.source === colabOneDramaMotionSource(props.shot, props.plan),
);
const approved = computed(
  () => rendered.value && stage.value?.use && props.shot.motion?.enabled,
);
const fields = {
  action: "表演",
  side: "主角起位",
  setting: "空间",
  prop: "道具",
  framing: "景别",
  camera: "运镜",
};
type Choice = keyof typeof fields;
const visible = computed(() =>
  (Object.keys(fields) as Choice[]).filter(
    (k) =>
      k !== "prop" ||
      ["handoff", "place", "draw"].includes(layout.value?.action || ""),
  ),
);
function edit() {
  emit("checkpoint");
  if (props.shot.motion?.generated) props.shot.motion.enabled = false;
  stage.value!.use = true;
  return layout.value!;
}
const castOptions = computed(() =>
  actors.value.map((a, i) => ({ label: a.name, value: i + 1 })),
);
function choices(k: Choice) {
  return Object.entries(colabOneStageOptions[k]).map(([value, label]) => ({
    value,
    label,
    disabled:
      k === "action" &&
      actors.value.length === 1 &&
      colabOneStagePair.includes(value),
  }));
}
function change(k: Choice, value: unknown) {
  const v = String(value);
  if (!Object.hasOwn(colabOneStageOptions[k], v)) return;
  const l = edit();
  l[k] = v;
  if (l.action === "handoff") l.gap = Math.min(l.gap, 125);
  if (k === "camera") l.move = v === "static" ? 0 : l.move || 38;
  if (k === "action" && ["cross", "walk"].includes(v)) l.travel ||= 120;
}
function assign(k: "lead" | "partner", value: unknown) {
  const index = Number(value);
  if (!Number.isInteger(index) || index < 1 || index > actors.value.length)
    return;
  const l = edit();
  const other = k === "lead" ? "partner" : "lead";
  if (l[other] === index) l[other] = l[k];
  l[k] = index;
}
function number(k: "gap" | "move" | "travel" | "start" | "end", event: Event) {
  const el = event.target as HTMLInputElement;
  const time = k === "start" || k === "end";
  if (Number.isFinite(el.valueAsNumber)) {
    const l = edit();
    const v = Math.round(
      el.valueAsNumber * (time ? 100 / props.shot.seconds : 1),
    );
    const min = k === "start" ? 10 : k === "end" ? l.start + 4 : Number(el.min);
    const max = k === "start" ? l.end - 4 : k === "end" ? 90 : Number(el.max);
    l[k] = Math.max(min, Math.min(max, v));
  }
  el.value = time ? seconds(k) : String(layout.value![k]);
}
function seconds(k: "start" | "end") {
  return ((props.shot.seconds * layout.value![k]) / 100).toFixed(2);
}
function use(on: boolean) {
  if (on && (!rendered.value || !props.loaded)) return;
  emit("checkpoint");
  stage.value!.use = on;
  if (props.shot.motion?.generated) props.shot.motion.enabled = on;
}
</script>
<template>
  <section class="co-stage co-stack" aria-label="导演白模调度">
    <div class="co-row co-gap">
      <strong>{{ ai ? "AI 导演" : "本地调度" }}</strong>
      <button
        v-if="eligible"
        class="co-btn co-small"
        @click="emit('stage', 'decide')"
      >
        {{ stage ? "重新判断本镜" : "判断并预演本镜" }}
      </button>
      <button
        v-if="eligible && (!stage || (!stage.use && !rendered))"
        class="co-btn co-small co-quiet"
        @click="emit('stage', 'render')"
      >
        直接生成白模
      </button>
      <span v-if="stage" class="co-hint">{{
        approved
          ? "已确认"
          : !stage.use
            ? "已跳过"
            : rendered
              ? "待确认"
              : "待生成"
      }}</span>
    </div>
    <p v-if="!eligible && native && !shot.locked" class="co-hint">
      自动预演支持 1 至 4 名出镜角色、2 至 14 秒且有画面描述的人物镜头。
    </p>
    <p v-if="stage" class="co-hint">
      {{ stage.method === "ai" ? "导演判断" : "本地判断" }} · {{ stage.reason }}
    </p>
    <p v-else-if="eligible" class="co-hint">
      {{ ai ? "仅发送分镜文字给创作服务。" : "按分镜动作和摄影设置判断。" }}本机
      Blender 渲染，确认后才用于拍摄。
    </p>
    <template v-if="stage && layout">
      <p v-if="!fresh" class="co-hint">分镜已修改，请重新判断本镜。</p>
      <template v-else-if="stage.use || rendered">
        <p v-if="stage.use" class="co-hint">
          {{ actors[layout.lead - 1]?.name }}从{{
            layout.side === "left" ? "左" : "右"
          }}侧起位{{
            layout.partner ? "，对手为" + actors[layout.partner - 1]?.name : ""
          }}
          ·
          {{
            colabOneStageOptions.action[
              layout.action as keyof typeof colabOneStageOptions.action
            ]
          }}
          ·
          {{
            colabOneStageOptions.camera[
              layout.camera as keyof typeof colabOneStageOptions.camera
            ]
          }}
        </p>
        <details v-if="eligible" class="co-stage-edit">
          <summary>调整走位、动作与机位</summary>
          <div class="co-stage-fields">
            <div
              class="co-stage-field"
              v-for="key in actors.length > 1
                ? (['lead', 'partner'] as const)
                : (['lead'] as const)"
              :key="key"
            >
              <span>{{ key === "lead" ? "发起角色" : "对手角色" }}</span>
              <ASelect
                :aria-label="key === 'lead' ? '发起角色' : '对手角色'"
                :value="layout[key]"
                :options="castOptions"
                @change="assign(key, $event)"
              />
            </div>
            <div class="co-stage-field" v-for="k in visible" :key="k">
              <span>{{ fields[k] }}</span>
              <ASelect
                :aria-label="fields[k]"
                :value="layout[k]"
                :options="choices(k)"
                @change="change(k, $event)"
              />
            </div>
            <label v-if="actors.length > 1"
              >间距（厘米）<input
                type="number"
                :value="layout.gap"
                min="85"
                :max="layout.action === 'handoff' ? 125 : 220"
                @change="number('gap', $event)"
            /></label>
            <label
              v-if="
                [
                  'cross',
                  'walk',
                  'handoff',
                  'impact',
                  'protect',
                  'kick',
                  'embrace',
                ].includes(layout.action)
              "
              >移动（厘米）<input
                type="number"
                :value="layout.travel"
                min="0"
                max="250"
                @change="number('travel', $event)"
            /></label>
            <label v-if="layout.camera !== 'static'"
              >运镜幅度（%）<input
                type="number"
                min="0"
                max="100"
                :value="layout.move"
                @change="number('move', $event)"
            /></label>
            <template v-if="!['hold', 'cross', 'walk'].includes(layout.action)">
              <label v-for="k in ['start', 'end'] as const" :key="k"
                >{{
                  layout.action === "handoff"
                    ? k === "start"
                      ? "接稳"
                      : "撤手"
                    : k === "start"
                      ? "动作开始"
                      : "动作结束"
                }}（秒）
                <input
                  type="number"
                  :step="shot.seconds / 100"
                  :value="seconds(k)"
                  @change="number(k, $event)"
              /></label>
            </template>
          </div>
          <p class="co-hint">修改后请重新生成。下方审片时间仅用于抽帧。</p>
        </details>
      </template>
      <div class="co-row co-gap">
        <button
          v-if="eligible && fresh && stage.use && !rendered"
          class="co-btn co-small co-primary"
          @click="emit('stage', 'render')"
        >
          按调度生成白模
        </button>
        <button
          v-if="rendered && !approved"
          class="co-btn co-small co-primary"
          :disabled="!loaded"
          @click="use(true)"
        >
          确认白模用于 H3
        </button>
        <button v-if="stage.use" class="co-btn co-small" @click="use(false)">
          跳过本镜白模
        </button>
      </div>
    </template>
  </section>
</template>
<style scoped>
.co-stage {
  padding: 10px;
  border: 1px solid var(--co-line);
  border-radius: 9px;
}
.co-stage-edit summary {
  cursor: pointer;
  font-weight: 600;
  padding-block: 4px;
}
.co-stage-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(135px, 100%), 1fr));
  gap: 8px;
  margin: 7px 0;
}
.co-stage-field,
.co-stage-fields label {
  display: grid;
  gap: 3px;
  min-width: 0;
  font-size: 12px;
}
.co-stage-fields input {
  width: 100%;
  min-width: 0;
  min-height: 31px;
  color: inherit;
  font: inherit;
  border: 1px solid var(--co-line);
  background: var(--co-bg);
  border-radius: 6px;
  padding: 4px 6px;
}
</style>
