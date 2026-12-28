<script setup lang="ts">
import { computed, ref } from "vue";
import { Select as ASelect } from "ant-design-vue";
import {
  PhCheckCircle,
  PhFileCsv,
  PhImage,
  PhLock,
  PhPencilSimple,
  PhPlay,
  PhSparkle,
  PhWarningCircle,
} from "@phosphor-icons/vue";
import {
  colabOneDramaClock,
  colabOneDramaFilterSheet,
  colabOneDramaProduction,
  colabOneDramaProductionCsv,
  colabOneDramaSheetFilters,
  type ColabOneDramaSheetFilter,
} from "./colabOneDramaProduction";
import {
  colabOneDramaCast,
  colabOneDramaSetupFields,
  type ColabOneDramaPlan,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import ColabOneDramaReview from "./ColabOneDramaReview.vue";
import "./colabOneDramaProduction.css";
import "./colabOneDramaReview.css";
const props = withDefaults(
  defineProps<{
    plan: ColabOneDramaPlan;
    photos?: Record<string, string>;
    hasAi: boolean;
    canExport?: boolean;
  }>(),
  { canExport: true },
);
function thumbOf(shot: ColabOneDramaShot): string {
  const map = props.photos;
  if (!map || shot.kind === "card") return "";
  for (const key of [shot.firstFrame, shot.image, shot.lastFrame]) {
    if (key && map[key]) return map[key];
  }
  if (!shot.excludeCast) {
    for (const id of colabOneDramaCast(shot)) {
      const role = props.plan.roles.find((r) => r.id === id);
      const key =
        (role && shot.priority[role.id]) ||
        (role && shot.views?.[role.id]?.[0]) ||
        role?.photos[0];
      if (key && map[key]) return map[key];
    }
  }
  return "";
}
const emit = defineEmits<{
  edit: [index: number];
  review: [index: number];
  refs: [index: number];
  prepare: [];
  checkpoint: [];
}>();
const sheet = computed(() => colabOneDramaProduction(props.plan));
const actor = ref("");
const actorOptions = computed(() => [
  { value: "", label: "全部角色" },
  ...props.plan.roles.map((r) => ({ value: r.id, label: r.name })),
]);
const filter = ref<ColabOneDramaSheetFilter>("all");
const filtered = computed(() =>
  colabOneDramaFilterSheet(sheet.value.scenes, actor.value, filter.value),
);
const firstShot = computed(() => filtered.value.visible[0]?.rows[0]?.index);
const warnings = computed(() =>
  sheet.value.scenes.reduce(
    (total, scene) =>
      total + scene.rows.filter((row) => row.issues.length).length,
    0,
  ),
);
function reviewFiltered() {
  if (firstShot.value !== undefined) emit("review", firstShot.value);
}
function showWarnings() {
  actor.value = "";
  filter.value = "attention";
}
function exportSheet() {
  if (props.canExport === false) return;
  const data = new Blob([colabOneDramaProductionCsv(props.plan)], {
    type: "text/csv;charset=utf-8",
  });
  const link = document.createElement("a");
  link.download =
    (props.plan.title.trim() || "短剧").replace(/[\\/:*?"<>|]/g, "-") +
    "-场记单.csv";
  link.href = URL.createObjectURL(data);
  link.hidden = true;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1500);
}
</script>
<template>
  <section class="co-drama-sheet" aria-label="全片场记单">
    <div class="co-row co-between co-hero">
      <div>
        <h2>场记单</h2>
        <p>
          {{ sheet.scenes.length }} 场 · {{ plan.shots.length }} 镜 ·
          {{ sheet.lines }} 句对白 · {{ colabOneDramaClock(sheet.seconds) }}
        </p>
      </div>
      <div class="co-row co-gap">
        <button
          v-if="canExport !== false"
          class="co-btn"
          title="导出全部镜头的 CSV 表格"
          @click="exportSheet"
        >
          <PhFileCsv />导出场记单
        </button>
        <button
          class="co-btn co-primary"
          :disabled="firstShot === undefined"
          :title="
            firstShot === undefined
              ? '没有符合条件的镜头'
              : '从第 ' + (firstShot + 1) + ' 镜开始审片'
          "
          @click="reviewFiltered"
        >
          <PhPlay />{{ filter === "retake" ? "查看待重拍" : "进入审片" }}
        </button>
      </div>
    </div>
    <div class="co-sheet-check co-row co-between" v-if="sheet.missing">
      <div>
        <b>全片有 {{ sheet.missing }} 镜缺少有效的 H3 拍摄指令</b>
        <p>
          <template v-if="sheet.preparable"
            >AI 文字服务会补写缺失或失效的指令，保留原剧本和对白。</template
          >
          <template v-if="sheet.locked"
            >跳过已锁定的 {{ sheet.locked }} 镜。</template
          >
          <template v-if="sheet.incomplete"
            >{{ sheet.incomplete }} 镜需先填写画面或指定场景帧。</template
          >
        </p>
      </div>
      <button
        v-if="sheet.preparable"
        class="co-btn co-ai"
        @click="emit('prepare')"
      >
        <PhSparkle />{{
          hasAi ? "补全 H3 指令 · " + sheet.preparable + " 镜" : "设置文字服务"
        }}
      </button>
    </div>
    <div
      v-else-if="
        !warnings && (sheet.lines || plan.shots.some((s) => s.kind !== 'card'))
      "
      class="co-row co-gap co-sheet-ready"
    >
      <PhCheckCircle /> H3 拍摄指令已就绪
    </div>
    <button
      v-if="warnings"
      class="co-btn co-quiet co-small co-sheet-warnings"
      @click="showWarnings"
    >
      <PhWarningCircle />全片有 {{ warnings }} 镜需检查画面、定妆或对白
    </button>
    <div class="co-row co-between co-sheet-filters">
      <div class="co-row co-gap" role="group" aria-label="按状态筛选场记">
        <button
          v-for="(label, key) in colabOneDramaSheetFilters"
          :key="key"
          class="co-btn co-small co-quiet"
          :class="{ 'is-chosen': key === filter }"
          :aria-pressed="key === filter"
          @click="filter = key"
        >
          {{ label }} {{ filtered.counts[key] }}
        </button>
      </div>
      <div v-if="plan.roles.length" @focusin.stop>
        <ASelect
          v-model:value="actor"
          :options="actorOptions"
          aria-label="按角色筛选场记"
        />
      </div>
    </div>
    <div v-if="!filtered.visible.length" class="co-empty">
      <p>
        {{
          filter === "unmarked" && filtered.counts.all
            ? "当前镜头都已标记"
            : "没有符合条件的镜头"
        }}
      </p>
      <button
        class="co-btn co-small"
        @click="
          actor = '';
          filter = 'all';
        "
      >
        显示全部
      </button>
    </div>
    <section
      v-for="scene in filtered.visible"
      :key="scene.number"
      class="co-sheet-scene"
    >
      <header class="co-row co-between">
        <h3>
          <span>场 {{ String(scene.number).padStart(2, "0") }}</span
          >{{ scene.name }}
        </h3>
        <span class="co-meta">全场 {{ scene.seconds }} 秒</span>
      </header>
      <article
        v-for="row in scene.rows"
        :key="row.shot.id"
        class="co-sheet-shot"
        :class="{
          'is-retake': row.shot.review === 'retake',
          'is-retain': row.shot.review === 'retain',
        }"
        :aria-label="'第 ' + (row.index + 1) + ' 镜'"
      >
        <div class="co-sheet-slate">
          <div v-if="photos" class="co-sheet-thumb" aria-hidden="true">
            <img
              v-if="thumbOf(row.shot)"
              :src="thumbOf(row.shot)"
              alt=""
              loading="lazy"
              decoding="async"
            />
            <span v-else class="co-sheet-thumb-text">{{
              row.shot.kind === "card"
                ? row.shot.desc || "字幕"
                : row.shot.title || "镜 " + (row.index + 1)
            }}</span>
          </div>
          <b
            >镜 {{ String(row.index + 1).padStart(2, "0") }}
            <PhLock v-if="row.shot.locked" aria-label="已锁定"
          /></b>
          <span>第 {{ row.shot.take }} 条</span>
          <span
            >{{ colabOneDramaClock(row.start) }} ·
            {{ row.shot.seconds }} 秒</span
          >
        </div>
        <div class="co-sheet-info">
          <div class="co-row co-gap">
            <strong>{{ row.shot.title || "未命名镜头" }}</strong><span
              v-if="row.cast"
              class="co-meta"
              >{{ row.cast }}</span
            ><span v-if="row.voiceover" class="co-meta"
              >画外音 {{ row.voiceover }}</span
            >
          </div>
          <div v-if="row.description" class="co-sheet-desc">
            {{ row.description }}
          </div>
          <div v-if="row.shot.kind !== 'card'" class="co-sheet-lens">
            <span>{{
              [row.shot.frame, row.camera, row.shot.setup?.lens]
                .filter(Boolean)
                .join(" · ")
            }}</span>
            <span :class="{ 'is-missing': row.missing }">{{
              row.directionStatus
            }}</span>
          </div>
          <div v-if="row.issues.length" class="co-sheet-issue">
            <PhWarningCircle />{{ row.issues.join("，") }}
          </div>
          <details v-if="row.shot.kind !== 'card'" class="co-sheet-detail">
            <summary>
              {{
                row.dialogue.length ? row.dialogue.length + " 句对白 · " : ""
              }}拍摄与接戏记录
            </summary>
            <dl>
              <dt>画面</dt>
              <dd>{{ row.description || "未填写" }}</dd>
              <template v-if="row.dialogue.length">
                <dt>{{ row.voiceover ? "画外音" : "对白" }}</dt>
                <dd>
                  {{ row.dialogue.join("\n") }}
                  <div class="co-hint">预计 {{ row.speech }} 秒</div>
                </dd>
              </template>
              <template v-if="row.shot.camera"
                ><dt>摄影</dt>
                <dd>{{ row.shot.frame }} · {{ row.shot.camera }}</dd></template
              >
              <template
                v-for="(label, key) in colabOneDramaSetupFields"
                :key="key"
              >
                <template v-if="row.shot.setup?.[key]"
                  ><dt>{{ label }}</dt>
                  <dd>{{ row.shot.setup[key] }}</dd></template
                >
              </template>
              <dt>接戏</dt>
              <dd>{{ row.shot.continuity || "未填写" }}</dd>
              <template v-if="row.shot.sound"
                ><dt>环境声</dt>
                <dd>{{ row.shot.sound }}</dd></template
              >
              <template v-if="row.anchors.length"
                ><dt>场景参考</dt>
                <dd>{{ row.anchors.join("、") }}</dd></template
              >
              <template v-if="row.photos.length"
                ><dt>定妆参考</dt>
                <dd>{{ row.photos.join("\n") }}</dd></template
              >
              <template v-if="row.cue && !row.shot.setup?.lineCue"
                ><dt>首句起声</dt>
                <dd>{{ row.cue }}</dd></template
              >
              <template v-if="row.action">
                <dt>H3 指令</dt>
                <dd lang="en">
                  {{
                    [
                      row.action,
                      row.direction?.ambience,
                      ...(row.direction?.voices || []),
                    ]
                      .filter(Boolean)
                      .join("\n")
                  }}
                </dd>
              </template>
            </dl>
          </details>
          <ColabOneDramaReview
            :shot="row.shot"
            @checkpoint="emit('checkpoint')"
          />
        </div>
        <div class="co-sheet-actions">
          <button class="co-btn co-small" @click="emit('edit', row.index)">
            <PhPencilSimple />编辑分镜
          </button>
          <button class="co-btn co-small" @click="emit('review', row.index)">
            <PhPlay />本镜审片
          </button>
          <button
            class="co-btn co-small co-quiet"
            v-if="row.shot.kind !== 'card'"
            @click="emit('refs', row.index)"
          >
            <PhImage />{{ row.images }} 张参考图
          </button>
        </div>
      </article>
    </section>
  </section>
</template>
