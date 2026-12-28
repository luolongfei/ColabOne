<script setup lang="ts">
import { Select as ASelect } from "ant-design-vue";
import { computed, ref, watch } from "vue";
import {
  colabOneDramaAction,
  colabOneDramaActionIssues,
  colabOneDramaPaces,
} from "./colabOneDramaAction";
import {
  colabOneDramaCameraGroups,
  colabOneDramaCameraFor,
  colabOneDramaCameras,
  colabOneDramaCameraBlock,
  colabOneDramaDirectCamera,
} from "./colabOneDramaCameras";
import {
  colabOneDramaDirection,
  colabOneDramaSetupFields,
  type ColabOneDramaPlan,
  type ColabOneDramaShot,
  type ColabOneDramaSetup,
} from "./colabOneShortDrama";

const props = defineProps<{
  shot: ColabOneDramaShot;
  plan?: ColabOneDramaPlan;
  previous?: ColabOneDramaShot;
}>();
const emit = defineEmits<{ checkpoint: [] }>();
const camera = computed(() => colabOneDramaCameraFor(props.shot));
const custom = ref(false);
watch(
  () => [props.shot.id, props.shot.camera],
  () => {
    if (camera.value) custom.value = false;
  },
);
const presets = {
  angle: [
    "平视",
    "高机位俯拍",
    "低机位仰拍",
    "垂直俯拍",
    "贴地机位",
    "齐肩机位",
    "腰平机位",
  ],
  composition: [
    "三分法构图",
    "中心构图",
    "对称构图",
    "过肩镜头",
    "双人镜头",
    "多人群像",
    "框式构图",
    "纵深构图",
    "负空间构图",
    "倾斜构图",
  ],
  lens: [
    "18 mm",
    "24 mm",
    "28 mm",
    "35 mm",
    "40 mm",
    "50 mm",
    "65 mm",
    "85 mm",
    "100 mm 微距",
    "135 mm",
  ],
  focus: [
    "定焦点",
    "跟焦",
    "移焦（前景至后景）",
    "移焦（后景至前景）",
    "浅景深",
    "深焦摄影",
  ],
  lighting: [
    "自然光",
    "高调照明",
    "低调照明",
    "侧光",
    "逆光",
    "侧逆光",
    "顶光",
    "柔光",
    "硬光",
    "实景光源",
  ],
  blocking: [],
  props: [],
};
type Key = keyof ColabOneDramaSetup;
const fields = Object.keys(presets) as (keyof typeof presets)[];
const value = (e: Event) => (e.target as HTMLInputElement).value;
function set(field: Key, v: string) {
  if (props.shot.locked) return;
  const next = { ...props.shot.setup };
  if (v.trim()) next[field] = v;
  else delete next[field];
  if (Object.keys(next).length) props.shot.setup = next;
  else delete props.shot.setup;
}
const direction = computed(() =>
  props.plan
    ? colabOneDramaDirection(props.shot, props.plan)
    : props.shot.direction,
);
const action = computed(() =>
  colabOneDramaAction(props.shot, direction.value ?? null),
);
const activeIssues = computed(() => colabOneDramaActionIssues(props.shot));
const oldTake = computed(
  () =>
    !!direction.value &&
    !props.shot.setup?.pace &&
    !props.shot.setup?.propContinuity &&
    !props.shot.setup?.blockingBeat &&
    !activeIssues.value.length,
);
const paceHint = computed(() => {
  if (oldTake.value) return "沿用原指令。选一种节奏即可调整本镜。";
  if (action.value.pace === "迅速")
    return action.value.drop
      ? "警示一响就压低身体，约 0.6 秒内完成躲避。"
      : "立即起动，约 0.7 秒内完成第一个动作。";
  return action.value.pace === "舒缓"
    ? "动作舒展，保留对白原速。"
    : "按正常速度表演。";
});
const previousProp = computed(() => {
  const prev = props.previous;
  if (
    !prev ||
    prev.kind === "card" ||
    (prev.scene.trim() &&
      props.shot.scene.trim() &&
      prev.scene.trim() !== props.shot.scene.trim())
  )
    return "";
  return (prev.setup?.propContinuity || prev.setup?.props || "")
    .trim()
    .slice(0, 180);
});
function changePace(pace: string) {
  if (props.shot.locked || props.shot.setup?.pace === pace) return;
  emit("checkpoint");
  set("pace", pace);
  if (pace !== "迅速" && activeIssues.value.includes("动作太慢"))
    set(
      "retakeIssues",
      activeIssues.value.filter((v) => v !== "动作太慢").join("、"),
    );
}
function clearIssue(issue: string) {
  if (props.shot.locked) return;
  emit("checkpoint");
  set("retakeIssues", activeIssues.value.filter((v) => v !== issue).join("、"));
  if (issue === "动作太慢" && props.shot.setup?.pace === "迅速")
    set("pace", "自动");
}
function copyProp() {
  if (props.shot.locked || !previousProp.value) return;
  emit("checkpoint");
  set("propContinuity", previousProp.value);
}
const options = computed(() => [
  { label: "自定义", value: "" },
  ...colabOneDramaCameraGroups.map((group) => ({
    label: group,
    options: colabOneDramaCameras
      .filter((c) => c.group === group)
      .map((c) => ({
        label: c.name + " · " + c.english,
        value: c.name,
        disabled: !!colabOneDramaCameraBlock(c, props.shot),
      })),
  })),
]);
function choose(v: unknown) {
  const selected = colabOneDramaCameras.find((c) => c.name === v);
  if (selected) {
    emit("checkpoint");
    colabOneDramaDirectCamera(props.shot, selected);
    custom.value = false;
  } else custom.value = true;
}
function inherit() {
  const prev = props.previous;
  if (!prev) return;
  emit("checkpoint");
  props.shot.scene = prev.scene;
  for (const field of ["lighting", "props"] as const)
    if (prev.setup?.[field]) set(field, prev.setup[field]);
}
</script>
<template>
  <div class="co-row co-between">
    <strong>摄影与场面调度</strong>
    <button
      v-if="
        previous &&
        (previous.scene || previous.setup?.lighting || previous.setup?.props)
      "
      class="co-btn co-small"
      @click="inherit"
    >
      沿用上镜场景、光线与服化道
    </button>
  </div>
  <div class="co-director-fields">
    <label class="co-field"
      ><span>景别</span
      ><input
        aria-label="景别"
        list="co-drama-frames"
        maxlength="120"
        v-model="shot.frame" />
      <datalist id="co-drama-frames">
        <option
          v-for="v of [
            '大远景',
            '远景',
            '全景',
            '中远景',
            '中景',
            '中近景',
            '近景',
            '特写',
            '大特写',
          ]"
          :key="v"
          :value="v"
        /></datalist
    ></label>
    <div class="co-field">
      <span>摄影技法</span>
      <ASelect
        aria-label="摄影技法"
        :disabled="shot.locked"
        :value="
          custom
            ? ''
            : camera?.name || (shot.camera === '固定' ? '固定镜头' : '')
        "
        :options="options"
        @change="choose"
      />
    </div>
    <div
      v-if="shot.kind !== 'cutaway' && !shot.excludeCast"
      class="co-field co-span"
    >
      <span>动作节奏</span>
      <div class="co-row co-gap" role="group" aria-label="动作节奏">
        <button
          v-for="pace in colabOneDramaPaces"
          :key="pace"
          type="button"
          class="co-btn co-small"
          :class="{
            'is-chosen': !oldTake && (shot.setup?.pace || '自动') === pace,
          }"
          :aria-pressed="!oldTake && (shot.setup?.pace || '自动') === pace"
          :disabled="shot.locked"
          @click="changePace(pace)"
        >
          {{ pace }}
        </button>
      </div>
      <small class="co-hint" aria-live="polite">{{ paceHint }}</small>
    </div>
    <label
      v-if="custom || (!camera && shot.camera !== '固定')"
      class="co-field co-span"
      ><span>自定义摄影说明</span>
      <textarea
        v-model="shot.camera"
        maxlength="240"
        rows="2"
        placeholder="写清起幅、运动路径、快慢和落幅"
      />
    </label>
    <label
      v-for="field of fields"
      :key="field"
      class="co-field"
      :class="{ 'co-span': !presets[field].length || field === 'lighting' }"
    >
      <span>{{ colabOneDramaSetupFields[field] }}</span>
      <input
        :list="presets[field].length ? 'co-drama-' + field : undefined"
        :value="shot.setup?.[field]"
        maxlength="180"
        :placeholder="
          field === 'blocking'
            ? '人物方位、走位、视线和动作接点'
            : field === 'props'
              ? '服装、妆发、布景和道具外观'
              : '自动或自定义'
        "
        @input="set(field, value($event))"
      />
      <datalist v-if="presets[field].length" :id="'co-drama-' + field">
        <option v-for="v of presets[field]" :key="v" :value="v" />
      </datalist>
    </label>
    <div class="co-field co-span">
      <div class="co-row co-between co-gap">
        <label class="co-field-label" for="co-prop-continuity">道具接戏</label>
        <button
          v-if="previousProp && previousProp !== shot.setup?.propContinuity"
          type="button"
          class="co-btn co-small"
          :disabled="shot.locked"
          :title="previousProp"
          @click="copyProp"
        >
          沿用上镜道具
        </button>
      </div>
      <input
        id="co-prop-continuity"
        :disabled="shot.locked"
        maxlength="180"
        placeholder="右手握着红伞，进门后交给同伴"
        :value="shot.setup?.propContinuity"
        @input="set('propContinuity', value($event))"
      />
      <small
        v-if="!oldTake && (action.handheld || shot.setup?.propContinuity)"
        class="co-hint"
      >
        保持道具和手位，忽略定妆照中的杂物。复杂交接请用「{{
          direction ? "细化本镜指令" : "编写本镜指令"
        }}」。
      </small>
    </div>
    <div v-if="activeIssues.length" class="co-field co-span">
      <span>补拍要求</span>
      <div class="co-row co-gap">
        <button
          v-for="item in activeIssues"
          :key="item"
          type="button"
          class="co-btn co-small is-chosen"
          :aria-label="'移除补拍要求' + item"
          :disabled="shot.locked"
          @click="clearIssue(item)"
        >
          {{ item }} ×
        </button>
      </div>
    </div>
  </div>
</template>
