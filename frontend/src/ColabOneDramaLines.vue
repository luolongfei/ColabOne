<script setup lang="ts">
import { Select as ASelect } from "ant-design-vue";
import { computed, nextTick, ref } from "vue";
import {
  PhCaretDown,
  PhCaretUp,
  PhCheck,
  PhMicrophone,
  PhUser,
  PhUserPlus,
  PhSparkle,
  PhX,
} from "@phosphor-icons/vue";
import ColabOneDramaInsert from "./ColabOneDramaInsert.vue";
import {
  colabOneDramaIsDialogue,
  colabOneDramaLineDelivery,
  colabOneDramaLineTypes,
  colabOneDramaSetDelivery,
} from "./colabOneDramaSpeech";
import {
  colabOneDramaLineCue,
  colabOneDramaLineCues,
} from "./colabOneDramaAction";
import {
  colabOneDramaAddLine,
  colabOneDramaDirection,
  colabOneDramaSpeechSeconds,
  type ColabOneDramaLine,
  type ColabOneDramaPlan,
  type ColabOneDramaRole,
  type ColabOneDramaShot,
  type ColabOneDramaKind,
} from "./colabOneShortDrama";
const props = defineProps<{
  roles: ColabOneDramaRole[];
  photos: Record<string, string>;
  shot: ColabOneDramaShot;
  plan?: ColabOneDramaPlan;
  index: number;
}>();
const emit = defineEmits<{
  library: [];
  rewrite: [];
  insert: [kind: ColabOneDramaKind, offset: number];
  checkpoint: [];
  error: [text: string];
}>();
const options = computed(() =>
  props.roles.map((r) => ({ value: r.id, label: r.name })),
);
const deliveries = computed(() =>
  Object.entries(colabOneDramaLineTypes).map(([value, label]) => ({
    value,
    label,
    disabled: value !== "narration" && !props.roles.length,
  })),
);
const voiceover = computed(() =>
  props.shot.lines.some((l) => !colabOneDramaIsDialogue(l)),
);
// A narrator has no actor ID in the saved project. Keep the recent choice
// available if the editor switches back during this edit.
const previousSpeaker = new WeakMap<ColabOneDramaLine, string>();
function chooseDelivery(line: ColabOneDramaLine, value: unknown) {
  if (props.shot.locked) return;
  const delivery = colabOneDramaLineDelivery(value);
  if (line.who) previousSpeaker.set(line, line.who);
  const speaker =
    [line.who, previousSpeaker.get(line), ...props.shot.cast].find((id) =>
      props.roles.some((r) => r.id === id),
    ) || props.roles[0]?.id;
  if (!speaker && delivery !== "narration") return;
  emit("checkpoint");
  colabOneDramaSetDelivery(props.shot, line, delivery, speaker || "");
}
function chooseSpeaker(line: ColabOneDramaLine, value: unknown) {
  if (props.shot.locked || typeof value !== "string") return;
  emit("checkpoint");
  colabOneDramaSetDelivery(
    props.shot,
    line,
    line.delivery ?? "dialogue",
    value,
  );
}
const added = ref("");
const speechSeconds = computed(() =>
  colabOneDramaSpeechSeconds(props.shot.lines),
);
const cue = computed(() => props.shot.setup?.lineCue || "自动");
const automatic = computed(() => {
  const s = props.shot;
  const direction = props.plan
    ? colabOneDramaDirection(s, props.plan)
    : s.direction;
  return colabOneDramaLineCue(s, direction ?? null);
});
const cueHint = computed(() => {
  if (cue.value === "起幅即说") return "第一帧就起声，动作和首句可同时开始。";
  if (cue.value === "动作后说") return "先完成主要动作，再说第一句。";
  return automatic.value === "start"
    ? "首句是紧急口令，第一帧就开口。"
    : "按剧情安排首句，后续台词保持原顺序。";
});
function chooseCue(value: (typeof colabOneDramaLineCues)[number]) {
  if (props.shot.locked || cue.value === value) return;
  emit("checkpoint");
  (props.shot.setup ??= {}).lineCue = value;
}
const avatar = (id: string) =>
  props.photos[props.roles.find((r) => r.id === id)?.photos[0] || ""];
async function speak(who: string, position?: number) {
  emit("checkpoint");
  try {
    added.value = colabOneDramaAddLine(props.shot, who, position) || "";
    await nextTick();
    const el = document.getElementById("co-drama-line-" + added.value);
    el?.focus({ preventScroll: true });
    el?.scrollIntoView({ block: "nearest" });
  } catch (e) {
    emit("error", String(e));
  }
}
function moveLine(j: number, delta: -1 | 1) {
  const next = j + delta;
  if (props.shot.locked || next < 0 || next >= props.shot.lines.length) return;
  emit("checkpoint");
  const list = props.shot.lines;
  [list[j], list[next]] = [list[next], list[j]];
  delete props.shot.music;
}
</script>
<template>
  <fieldset
    v-if="shot.kind !== 'card'"
    class="co-stack"
    :disabled="shot.locked"
  >
    <div class="co-row co-gap co-add-speech" role="group" aria-label="加台词">
      <span class="co-meta">{{
        shot.excludeCast ? "加画外音" : "加台词"
      }}</span>
      <div class="co-row co-gap co-speaker-picks">
        <button
          type="button"
          class="co-person"
          aria-label="加一句旁白"
          title="添加画外旁白，无需选择角色"
          @click="speak('')"
        >
          <span class="co-blank"><PhMicrophone /></span>旁白
        </button>
        <button
          v-for="a in roles"
          :key="a.id"
          type="button"
          class="co-person"
          :aria-label="'给' + a.name + '加一句台词'"
          @click="speak(a.id)"
        >
          <span v-if="avatar(a.id)" class="co-img"
            ><img :src="avatar(a.id)" alt=""
          /></span>
          <span class="co-blank" v-else><PhUser /></span>{{ a.name }}
        </button>
        <button
          type="button"
          class="co-btn"
          :class="roles.length ? 'co-tool' : 'co-small'"
          title="添加出场角色"
          aria-label="添加出场角色"
          @click="emit('library')"
        >
          <PhUserPlus :size="16" /><span v-if="!roles.length">添加角色</span>
        </button>
      </div>
      <button
        type="button"
        class="co-btn co-quiet co-small co-spark"
        v-if="roles.length || shot.lines.length"
        @click="emit('rewrite')"
      >
        <PhSparkle />AI 改台词
      </button>
    </div>
    <template v-for="(l, j) in shot.lines" :key="l.id">
      <ColabOneDramaInsert
        v-if="j > 0 && !shot.locked"
        inline
        :label="'在第 ' + (index + 1) + ' 镜第 ' + j + ' 句后插入'"
        :roles="roles"
        :photos="photos"
        @insert="emit('insert', $event, j)"
        @speak="speak($event, j)"
      />
      <div class="co-scriptline">
        <div class="co-row co-between">
          <div class="co-row co-gap co-line-source">
            <span
              v-if="l.delivery === 'narration'"
              class="co-blank co-face-small"
              ><PhMicrophone
            /></span>
            <span v-else-if="avatar(l.who)" class="co-img co-face-small"
              ><img :src="avatar(l.who)" alt=""
            /></span>
            <span v-else class="co-blank co-face-small"><PhUser /></span>
            <ASelect
              size="small"
              class="co-line-delivery"
              :disabled="shot.locked"
              :value="l.delivery ?? 'dialogue'"
              aria-label="台词类型"
              :options="deliveries"
              :dropdown-match-select-width="false"
              @change="chooseDelivery(l, $event)"
            />
            <ASelect
              v-if="l.delivery !== 'narration'"
              size="small"
              :disabled="shot.locked"
              :value="l.who"
              aria-label="说话人"
              :options="options"
              @change="chooseSpeaker(l, $event)"
            />
            <input
              v-model="l.mood"
              aria-label="语气"
              class="co-mood"
              maxlength="100"
              placeholder="语气"
              @input="
                l.keep = true;
                delete shot.music;
              "
            />
            <span class="co-line-added" v-if="added === l.id" role="status"
              ><PhCheck />已添加</span
            >
          </div>
          <div class="co-row co-line-tools">
            <button
              v-if="shot.lines.length > 1 && !shot.locked"
              type="button"
              class="co-btn co-tool"
              :disabled="j === 0"
              aria-label="上移台词"
              title="上移台词"
              @click="moveLine(j, -1)"
            >
              <PhCaretUp />
            </button>
            <button
              v-if="shot.lines.length > 1 && !shot.locked"
              type="button"
              class="co-btn co-tool"
              :disabled="j === shot.lines.length - 1"
              aria-label="下移台词"
              title="下移台词"
              @click="moveLine(j, 1)"
            >
              <PhCaretDown />
            </button>
            <button
              type="button"
              class="co-btn co-tool"
              aria-label="移除台词"
              title="移除台词"
              @click="
                emit('checkpoint');
                shot.lines.splice(j, 1);
                delete shot.music;
              "
            >
              <PhX />
            </button>
          </div>
        </div>
        <textarea
          class="co-line-text"
          :id="'co-drama-line-' + l.id"
          rows="1"
          aria-label="输入台词"
          :placeholder="
            '输入' + colabOneDramaLineTypes[l.delivery ?? 'dialogue']
          "
          maxlength="1200"
          v-model="l.text"
          @input="
            added = '';
            delete shot.music;
            l.keep = true;
          "
          @blur="added = ''"
        />
      </div>
    </template>
    <p v-if="voiceover" class="co-hint">
      H3 随画面生成对白、旁白和内心独白。旁白和内心独白只发声，画面人物不对口型。要拍角色的反应，请在分镜中选择出场角色。
    </p>
    <p v-if="!shot.lines.length" class="co-quiet-beat">
      这一镜没有台词，保留环境声。
    </p>
    <div
      v-else-if="speechSeconds > shot.seconds"
      class="co-row co-between co-speech-time"
    >
      <span
        >这段{{ voiceover ? "台词" : "对白" }}约需
        {{ speechSeconds }} 秒，当前只有 {{ shot.seconds }} 秒。</span
      >
      <button
        v-if="!shot.locked && speechSeconds <= 15"
        type="button"
        class="co-btn co-small"
        @click="
          emit('checkpoint');
          shot.seconds = speechSeconds;
        "
      >
        延长到 {{ speechSeconds }} 秒
      </button>
      <span v-else-if="speechSeconds > 15">建议拆成两镜或缩短台词。</span>
    </div>
    <details v-if="speechSeconds" class="co-notes">
      <summary>
        起声时机 · {{ cue
        }}<span v-if="cue === '自动'" class="co-hint"
          >（{{ automatic === "start" ? "起幅即说" : "按剧情" }}）</span
        >
      </summary>
      <div class="co-stack">
        <div class="co-row co-gap" role="group" aria-label="首句起声时机">
          <button
            v-for="item in colabOneDramaLineCues"
            :key="item"
            type="button"
            class="co-btn co-small"
            :class="{ 'is-chosen': cue === item }"
            :aria-pressed="cue === item"
            :disabled="shot.locked"
            @click="chooseCue(item)"
          >
            {{ item }}
          </button>
        </div>
        <small class="co-hint" aria-live="polite">{{ cueHint }}</small>
      </div>
    </details>
  </fieldset>
  <ColabOneDramaInsert
    label="在本镜后插入"
    :photos="photos"
    @insert="emit('insert', $event, -1)"
  />
</template>
