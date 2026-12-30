<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  PhCaretLeft,
  PhCaretRight,
  PhCheck,
  PhMagnifyingGlassPlus,
  PhX,
} from "@phosphor-icons/vue";
import {
  colabOneDramaChosenViews,
  colabOneDramaMinimumRefs,
  colabOneDramaRefs,
  type ColabOneDramaPlan,
  type ColabOneDramaRole,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import {
  colabOneDramaNeutralViews,
  colabOneDramaPhotoRisk,
  colabOneDramaPreferNeutral,
} from "./colabOneDramaViews";
const props = defineProps<{
  plan?: ColabOneDramaPlan;
  roles: ColabOneDramaRole[];
  photos: Record<string, string>;
  initial?: string;
  initialPhoto?: string;
  shot?: ColabOneDramaShot;
}>();
const emit = defineEmits<{ checkpoint: []; error: [message: string] }>();
const selected = ref(props.initial),
  group = ref<string | null>(""),
  query = ref(""),
  active = ref(props.initialPhoto || "");
const dialog = ref<HTMLDialogElement>();
const wall = ref<HTMLElement>();
const role = computed(
  () => props.roles.find((r) => r.id === selected.value) || props.roles[0],
);
const available = computed(
  () =>
    role.value?.photos.map((key, i) => {
      const title = role.value.photoLabels?.[key] || "定妆照 " + (i + 1);
      const [category, ...rest] = title.split(" / ");
      return {
        key,
        index: i,
        caption: rest.join(" / ") || title,
        group: rest.length ? category : "未分组",
        risk: colabOneDramaPhotoRisk(title),
        title,
      };
    }) || [],
);
const groups = computed(() => {
  const map = new Map<string, number>();
  for (const item of available.value)
    map.set(item.group, (map.get(item.group) || 0) + 1);
  return [...map];
});
const used = computed(
  () =>
    new Set(
      props.shot
        ? colabOneDramaRefs(props.shot, props.roles, props.plan)
            .filter((r) => r.name === role.value?.name)
            .map((r) => r.photo)
        : [],
    ),
);
const shown = computed(() => {
  const items = available.value.filter(
    (v) =>
      (group.value === null
        ? used.value.has(v.key)
        : !group.value || group.value === v.group) &&
      v.title.toLowerCase().includes(query.value.trim().toLowerCase()),
  );
  if (group.value !== null) return items;
  // Match the actor's reference order in the actual render request.
  const keys = [...used.value];
  return items.sort((a, b) => keys.indexOf(a.key) - keys.indexOf(b.key));
});
const index = computed(() =>
  Math.max(
    0,
    shown.value.findIndex((item) => item.key === active.value),
  ),
);
const image = computed(() => shown.value[index.value]);
const chosen = computed(() =>
  props.shot && role.value
    ? colabOneDramaChosenViews(props.shot, role.value)
    : [],
);
const riskyCount = computed(
  () => available.value.filter((v) => v.risk && used.value.has(v.key)).length,
);
const alternatives = computed(() => {
  const sh = props.shot,
    who = role.value;
  if (!sh || !who || !riskyCount.value) return [];
  // Reuse the normal allocation so switching one role can never crowd out
  // scene anchors, other cast members, or their director-selected photos.
  const views = { ...sh.views },
    priority = { ...sh.priority };
  delete views[who.id];
  delete priority[who.id];
  const auto = { ...sh, views, priority };
  const slots = colabOneDramaRefs(auto, props.roles, props.plan).filter(
    (ref) => ref.name === who.name,
  ).length;
  const neutral = colabOneDramaNeutralViews(auto, who);
  const keep = [...chosen.value, sh.priority[who.id]].filter((key) =>
    neutral.includes(key),
  );
  return [...new Set([...keep, ...neutral])].slice(
    0,
    Math.max(slots, chosen.value.length),
  );
});
let backdropPressed = false;
function onDialogPointerdown(event: PointerEvent) {
  backdropPressed = event.target === event.currentTarget;
}
function onDialogClick(event: MouseEvent) {
  const shouldClose = backdropPressed && event.target === event.currentTarget;
  backdropPressed = false;
  if (shouldClose) dialog.value?.close();
}
watch(
  () => [props.initial, props.initialPhoto] as const,
  ([nextInitial, nextPhoto]) => {
    if (nextInitial !== undefined) selected.value = nextInitial;
    group.value = "";
    query.value = "";
    active.value = nextPhoto || "";
  },
);
watch(
  () => role.value?.id,
  () => {
    group.value = query.value = "";
  },
);
watch([() => role.value?.id, group, query], () => {
  if (active.value && !shown.value.some((item) => item.key === active.value)) {
    active.value = "";
  }
  if (wall.value) wall.value.scrollTop = 0;
});
function step(delta: number) {
  const i = (index.value + shown.value.length + delta) % shown.value.length;
  active.value = shown.value[i].key;
  wall.value?.children[i]?.scrollIntoView({ block: "nearest" });
}
function assign(key?: string, primary = false) {
  const sh = props.shot,
    who = role.value;
  if (!sh || sh.locked || !who) return;
  if (key && [sh.firstFrame, sh.lastFrame, sh.image].includes(key))
    return emit("error", "这张图片已用于场景，请选择其他定妆照。");
  // Reset back to automatic selection.
  if (!key) {
    apply([], undefined);
    return;
  }
  const currentPriority = who.photos.includes(sh.priority[who.id])
    ? sh.priority[who.id]
    : undefined;
  if (primary) {
    // Decoupled: setting primary preserves pinned photos (moving primary first),
    // or stays in auto-fill mode if no photos were manually pinned yet.
    const nextKeys = chosen.value.length
      ? [key, ...chosen.value.filter((k) => k !== key)]
      : [];
    apply(nextKeys, key);
    return;
  }
  // Toggling a pin preserves the primary photo cleanly without wiping it.
  const removing = chosen.value.includes(key);
  const nextKeys = removing
    ? chosen.value.filter((k) => k !== key)
    : [...chosen.value, key];
  const nextPriority = removing
    ? currentPriority === key
      ? nextKeys[0]
      : currentPriority
    : currentPriority || key;
  apply(nextKeys, nextPriority);
}
function apply(keys: string[], priority?: string) {
  const sh = props.shot,
    who = role.value;
  if (!sh || sh.locked || !who) return;
  const views = { ...sh.views };
  if (keys.length) views[who.id] = keys;
  else delete views[who.id];
  if (
    keys.length > chosen.value.length &&
    colabOneDramaMinimumRefs({ ...sh, views }, props.roles, props.plan) > 9
  )
    return emit(
      "error",
      "本镜最多 9 张，已为其他出场人物和场景预留图片。请先取消一张指定照片。",
    );
  emit("error", "");
  emit("checkpoint");
  if (Object.keys(views).length) sh.views = views;
  else delete sh.views;
  if (priority) sh.priority[who.id] = priority;
  else delete sh.priority[who.id];
}
function showUsed() {
  group.value = null;
  query.value = "";
}
function switchViews() {
  if (!alternatives.value.length || props.shot?.locked) return;
  apply(alternatives.value);
  showUsed();
}
</script>
<template>
  <div v-if="role" class="co-gallery co-stack" aria-label="定妆图库">
    <div class="co-row co-between">
      <div class="co-row co-gap">
        <button
          v-for="r of roles"
          :key="r.id"
          class="co-btn co-gallery-person"
          :aria-pressed="role.id === r.id"
          :class="{ 'is-chosen': role.id === r.id }"
          @click="selected = r.id"
        >
          <img v-if="photos[r.photos[0]]" :src="photos[r.photos[0]]" alt="" />{{
            r.name
          }}
          <span>{{ r.photos.length }}</span>
        </button>
      </div>
      <span class="co-meta"
        >{{ roles.length }} 人 · 共
        {{ roles.reduce((n, r) => n + r.photos.length, 0) }} 张</span
      >
    </div>
    <div class="co-gallery-body">
      <div class="co-stack co-loupe">
        <template v-if="image">
          <button
            class="co-gallery-hero"
            @click="dialog?.showModal()"
            :aria-label="'放大查看' + role.name + image.title"
          >
            <img
              :src="photos[image.key]"
              :alt="image.title"
            /><PhMagnifyingGlassPlus />
          </button>
          <div class="co-row co-between">
            <button
              class="co-btn co-tool"
              aria-label="上一张"
              @click="step(-1)"
            >
              <PhCaretLeft />
            </button>
            <b>{{ index + 1 }} / {{ shown.length }}</b>
            <button class="co-btn co-tool" aria-label="下一张" @click="step(1)">
              <PhCaretRight />
            </button>
          </div>
          <strong
            >{{ image.title }}
            <span v-if="shot && image.risk" class="co-meta"
              >留意手中道具和背景</span
            >
          </strong>
          <button
            v-if="shot"
            type="button"
            class="co-btn co-primary"
            :disabled="shot.locked || shot.priority[role.id] === image.key"
            @click="assign(image.key, true)"
          >
            {{
              shot.priority[role.id] === image.key
                ? chosen.length
                  ? "已设为主图（保留手选）"
                  : "已优先，自动补齐"
                : chosen.length
                  ? "设为主图（保留已选）"
                  : "优先这张，自动补齐"
            }}
          </button>
          <button
            v-if="shot"
            type="button"
            class="co-btn"
            :disabled="shot.locked"
            @click="assign(image.key)"
          >
            {{
              chosen.includes(image.key)
                ? "取消本镜指定"
                : chosen.length
                  ? "追加指定这张"
                  : "只用手选照片"
            }}
          </button>
        </template>
        <h3 v-else>{{ role.name }}</h3>
        <slot :role="role" :photo="image?.key" :index="image?.index || 0" />
      </div>
      <div class="co-stack co-gallery-right">
        <div class="co-row co-between">
          <div v-if="shot" class="co-row co-gap">
            <b>{{
              chosen.length
                ? "已指定 " + chosen.length + " 张"
                : shot.priority[role.id]
                  ? "优先图与自动补图"
                  : "自动选图"
            }}</b>
            <button
              v-if="chosen.length || shot.priority[role.id]"
              class="co-btn co-small"
              :disabled="shot.locked"
              @click="assign()"
            >
              恢复自动
            </button>
          </div>
          <b v-else>{{ role.name }} · {{ role.photos.length }} 张定妆照</b>
          <label class="co-gallery-search"
            ><input
              v-model="query"
              aria-label="筛选定妆照"
              type="search"
              placeholder="搜索角度、表情或服装"
          /></label>
        </div>
        <div v-if="groups.length > 1 || shot" class="co-row co-gap">
          <button
            class="co-btn co-small co-quiet"
            :class="{ 'is-chosen': group === '' }"
            @click="group = ''"
          >
            全部 {{ available.length }}
          </button>
          <button
            v-if="shot && used.size"
            class="co-btn co-small co-quiet"
            :class="{ 'is-chosen': group === null }"
            :aria-pressed="group === null"
            @click="showUsed"
          >
            本镜 {{ used.size }}
          </button>
          <template v-if="groups.length > 1">
            <button
              class="co-btn co-small co-quiet"
              v-for="[name, n] of groups"
              :key="name"
              type="button"
              :class="{ 'is-chosen': group === name }"
              @click="group = name"
            >
              {{ name }} {{ n }}
            </button>
          </template>
        </div>
        <div v-if="shot && riskyCount" class="co-row co-between co-hint">
          <span
            >本镜有 {{ riskyCount }} 张可能带入原有道具或背景。{{
              alternatives.length ? "" : "可补充空手的正面或侧面照。"
            }}</span
          >
          <button
            v-if="alternatives.length"
            class="co-btn co-small"
            :disabled="shot.locked"
            @click="switchViews"
          >
            {{
              alternatives.length === 1
                ? "改用 1 张标准照"
                : "改用 " + alternatives.length + " 张多角度照"
            }}
          </button>
        </div>
        <div v-else-if="shot" class="co-hint">
          {{
            chosen.length
              ? "只用指定照片，取消最后一张即恢复自动。"
              : colabOneDramaPreferNeutral(shot)
                ? "动作镜头优先选多角度照。点缩略图右上角可手选。"
                : "按景别和动作自动搭配。点击缩略图右上角可指定多张。"
          }}
        </div>
        <div v-if="shown.length" ref="wall" class="co-gallery-wall">
          <div
            v-for="item of shown"
            :key="item.key"
            class="co-gallery-tile"
            :class="{ 'is-active': image?.key === item.key }"
          >
            <button
              :title="item.title"
              class="co-gallery-thumb"
              :aria-label="role.name + ' ' + item.title"
              @click="active = item.key"
              @dblclick="dialog?.showModal()"
            >
              <img
                :src="photos[item.key]"
                loading="lazy"
                decoding="async"
                alt=""
              />
              <span>{{ item.caption }}</span>
            </button>
            <small v-if="shot && used.has(item.key)"
              >{{
                shot.priority[role.id] === item.key
                  ? "优先"
                  : chosen.includes(item.key)
                    ? "指定"
                    : "自动"
              }}{{ item.risk ? " · 核对道具" : "" }}</small
            >
            <button
              v-if="shot"
              class="co-pin"
              :aria-label="'指定' + role.name + ' ' + item.title"
              :aria-pressed="chosen.includes(item.key)"
              :disabled="shot.locked"
              @click="
                active = item.key;
                assign(item.key);
              "
            >
              <PhCheck v-if="chosen.includes(item.key)" weight="bold" />
            </button>
          </div>
        </div>
        <p v-else>
          {{
            role.photos.length
              ? "没有符合条件的照片。"
              : "这位角色还没有定妆照，可在编辑角色时上传。"
          }}
        </p>
      </div>
    </div>
    <dialog
      ref="dialog"
      class="co-gallery-dialog"
      role="dialog"
      aria-modal="true"
      aria-label="大图查看"
      @keydown.left.prevent="step(-1)"
      @keydown.right.prevent="step(1)"
      @cancel.stop
      @pointerdown="onDialogPointerdown"
      @click="onDialogClick"
    >
      <template v-if="image && dialog">
        <img :src="photos[image.key]" :alt="image.title" />
        <div class="co-row co-between">
          <button class="co-btn" @click="step(-1)">上一张</button
          ><span
            >{{ role.name }} · {{ image.title }} · {{ index + 1 }} /
            {{ shown.length }}</span
          ><button class="co-btn" @click="step(1)">下一张</button>
        </div>
      </template>
      <button
        aria-label="关闭大图"
        class="co-btn co-dialog-close"
        @click="dialog?.close()"
      >
        <PhX />
      </button>
    </dialog>
  </div>
</template>
