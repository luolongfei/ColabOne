<script setup lang="ts">
import { Select as ASelect } from "ant-design-vue";
import { computed, ref, watch } from "vue";
import {
  colabOneDramaCameraGroups,
  colabOneDramaCameraFor,
  colabOneDramaCameras,
  colabOneDramaCameraBlock,
  colabOneDramaDirectCamera,
} from "./colabOneDramaCameras";
import {
  colabOneDramaSetupFields,
  type ColabOneDramaShot,
  type ColabOneDramaSetup,
} from "./colabOneShortDrama";

const props = defineProps<{
  shot: ColabOneDramaShot;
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
const fields = Object.keys(presets) as Key[];
const value = (e: Event) => (e.target as HTMLInputElement).value;
function set(field: Key, v: string) {
  const next = { ...props.shot.setup };
  if (v.trim()) next[field] = v;
  else delete next[field];
  if (Object.keys(next).length) props.shot.setup = next;
  else delete props.shot.setup;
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
      :class="{ 'co-span': !presets[field].length }"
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
              ? '服装、妆发、道具位置和状态'
              : '自动，可输入或选择'
        "
        @input="set(field, value($event))"
      />
      <datalist v-if="presets[field].length" :id="'co-drama-' + field">
        <option v-for="v of presets[field]" :key="v" :value="v" />
      </datalist>
    </label>
  </div>
</template>
