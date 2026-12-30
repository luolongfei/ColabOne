<script setup lang="ts">
import { computed, ref } from "vue";
import { Select as ASelect } from "ant-design-vue";
import {
  PhClosedCaptioning,
  PhDownloadSimple,
  PhEye,
  PhScissors,
  PhSparkle,
  PhTextAa,
  PhUploadSimple,
  PhArrowsClockwise,
  PhArrowsMerge,
} from "@phosphor-icons/vue";
import {
  COLABONE_DRAMA_SUBTITLE_FONTS,
  COLABONE_DRAMA_SUBTITLE_PRESETS,
  colabOneBuildDramaASS,
  colabOneBuildDramaSRT,
  colabOneDownloadTextFile,
  colabOneDramaDefaultCardStyle,
  colabOneDramaDefaultSubtitles,
  colabOneDramaReadFontFile,
  colabOneDramaResolveCssFont,
  colabOneEstimateDramaCues,
  colabOneMergeSubtitleCues,
  colabOneNudgeSubtitleCue,
  colabOneSplitSubtitleCue,
  colabOneToggleWordEmphasis,
  colabOneUpdateSubtitleCueText,
  type ColabOneDramaCardStyle,
  type ColabOneDramaSubtitleConfig,
  type ColabOneDramaSubtitleCue,
  type ColabOneDramaSubtitleFontId,
  type ColabOneDramaSubtitleHighlightMode,
  type ColabOneDramaSubtitlePresetId,
} from "./colabOneDramaSubtitles";
import type { ColabOneDramaPlan } from "./colabOneShortDrama";

const props = withDefaults(
  defineProps<{
    plan: ColabOneDramaPlan;
    cues: ColabOneDramaSubtitleCue[];
    alignmentSource: string;
    outdated: boolean;
    upgrade: boolean;
    disabled: boolean;
    canRepackage: boolean;
    canDownload?: boolean;
    paid?: boolean;
    previewMode: "live" | "burned";
    hasBurnedMaster: boolean;
    hasCleanMaster: boolean;
    hasRemoteSrt: boolean;
    hasRemoteAss: boolean;
    showSafeZone: boolean;
  }>(),
  {
    canDownload: true,
  },
);

const emit = defineEmits<{
  checkpoint: [];
  updateSubtitles: [config: ColabOneDramaSubtitleConfig];
  updateCardStyle: [style: ColabOneDramaCardStyle];
  uploadFont: [payload: { id: string; url: string; family: string; target: "subtitle" | "card" }];
  repackage: [];
  upgrade: [];
  seekMs: [ms: number];
  setPreviewMode: [mode: "live" | "burned"];
  toggleSafeZone: [show: boolean];
  downloadArtifact: [role: "subtitled" | "clean" | "srt" | "ass"];
  resetCues: [];
}>();

const expanded = ref(false);
const activeTab = ref<"style" | "timeline" | "card">("style");
const fontError = ref("");
const fontUploading = ref(false);
const fontInput = ref<HTMLInputElement>();
const fontTarget = ref<"subtitle" | "card">("subtitle");

const cfg = computed<ColabOneDramaSubtitleConfig>(
  () => props.plan.subtitles ?? colabOneDramaDefaultSubtitles(props.plan.format),
);
const cardStyle = computed<ColabOneDramaCardStyle>(
  () => props.plan.cardStyle ?? colabOneDramaDefaultCardStyle(),
);
const enabled = computed(() => cfg.value.mode !== "off");

const totalDurationMs = computed(() =>
  Math.max(1000, props.plan.shots.reduce((acc, sh) => acc + sh.seconds * 1000, 0)),
);

const presetLabel = computed(() => {
  if (!enabled.value) return "已关闭";
  const found = COLABONE_DRAMA_SUBTITLE_PRESETS.find(
    (p) => p.id === cfg.value.style.preset,
  );
  return found?.label ?? "自定义";
});

const alignmentBadge = computed(() => {
  if (cfg.value.cuesEdited) return "人工精修";
  if (props.alignmentSource === "qwen3_forced_aligner") return "Qwen3 强制对齐";
  if (props.alignmentSource === "mixed") return "对齐 + 估算";
  if (props.alignmentSource === "fallback") return "节奏估算";
  return "本地实时预估";
});

const fontOptions = computed(() => {
  const list = COLABONE_DRAMA_SUBTITLE_FONTS.map((f) => ({
    value: f.id as ColabOneDramaSubtitleFontId,
    label: `${f.label} · ${f.tag}`,
  }));
  if (cfg.value.style.customFontKey) {
    list.push({
      value: "custom",
      label: `自定义 · ${cfg.value.style.customFontName || "已上传字体"}`,
    });
  }
  return list;
});

const cardFontOptions = computed(() => {
  const list = COLABONE_DRAMA_SUBTITLE_FONTS.map((f) => ({
    value: f.id as ColabOneDramaSubtitleFontId,
    label: `${f.label} · ${f.tag}`,
  }));
  if (cardStyle.value.customFontKey || cfg.value.style.customFontKey) {
    list.push({
      value: "custom",
      label: `自定义 · ${cardStyle.value.customFontName || cfg.value.style.customFontName || "已上传字体"}`,
    });
  }
  return list;
});

const highlightOptions: Array<{
  value: ColabOneDramaSubtitleHighlightMode;
  label: string;
}> = [
  { value: "none", label: "常规静态" },
  { value: "karaoke_fill", label: "卡拉 OK 逐字填色" },
  { value: "karaoke_pop", label: "逐字弹跳高亮" },
  { value: "keyword", label: "重点词高亮" },
];

const shotIndexById = computed(() => {
  const m = new Map<string, number>();
  props.plan.shots.forEach((sh, i) => m.set(sh.id, i + 1));
  return m;
});

const cardPreviewStyle = computed(() => {
  const cs = cardStyle.value;
  const st = cfg.value.style;
  const follow = cs.followSubtitle;
  const textColor = follow ? st.primaryColor : cs.textColor;
  const outlineColor = follow ? st.outlineColor : cs.outlineColor;
  const outlineW = follow ? st.outlineWidth : cs.outlineWidth;
  const family = follow
    ? colabOneDramaResolveCssFont(st)
    : colabOneDramaResolveCssFont({
        fontId: cs.fontId,
        customFontName: cs.customFontName,
      });
  return {
    backgroundColor: cs.bgColor,
    color: textColor,
    fontFamily: family,
    fontSize: `${Math.round(18 * cs.fontScale)}px`,
    alignItems: cs.align === "lower" ? "flex-end" : "center",
    paddingBottom: cs.align === "lower" ? "18px" : "0px",
    textShadow:
      outlineW > 0
        ? `0 0 ${Math.max(1, outlineW * 0.8)}px ${outlineColor}, 1px 1px 0 ${outlineColor}, -1px -1px 0 ${outlineColor}`
        : "none",
  };
});

let continuousCheckpointed = false;
function beginContinuousEdit() {
  if (continuousCheckpointed) return;
  continuousCheckpointed = true;
  emit("checkpoint");
}
function endContinuousEdit() {
  continuousCheckpointed = false;
}

function patchConfig(partial: Partial<ColabOneDramaSubtitleConfig>) {
  emit("checkpoint");
  emit("updateSubtitles", {
    ...cfg.value,
    ...partial,
  });
}

function patchStyle(
  partial: Partial<ColabOneDramaSubtitleConfig["style"]>,
  markCustom = true,
  withCheckpoint = true,
) {
  if (withCheckpoint) emit("checkpoint");
  emit("updateSubtitles", {
    ...cfg.value,
    style: {
      ...cfg.value.style,
      ...partial,
      ...(markCustom ? { preset: "custom" as ColabOneDramaSubtitlePresetId } : {}),
    },
  });
}

function applyPreset(presetId: Exclude<ColabOneDramaSubtitlePresetId, "custom">) {
  const found = COLABONE_DRAMA_SUBTITLE_PRESETS.find((p) => p.id === presetId);
  if (!found) return;
  const built = found.build(props.plan.format);
  emit("checkpoint");
  emit("updateSubtitles", {
    ...cfg.value,
    mode: "auto",
    style: {
      ...built,
      ...(cfg.value.style.customFontKey
        ? {
            customFontKey: cfg.value.style.customFontKey,
            customFontName: cfg.value.style.customFontName,
          }
        : {}),
    },
  });
}

function patchCard(
  partial: Partial<ColabOneDramaCardStyle>,
  withCheckpoint = true,
) {
  if (withCheckpoint) emit("checkpoint");
  emit("updateCardStyle", {
    ...cardStyle.value,
    ...partial,
  });
}

function onSelectCardFont(fontId: ColabOneDramaSubtitleFontId) {
  if (fontId === "custom") {
    const key = cardStyle.value.customFontKey || cfg.value.style.customFontKey;
    const name =
      cardStyle.value.customFontName || cfg.value.style.customFontName;
    patchCard({
      fontId: key ? "custom" : "noto_sans_cjk",
      ...(key ? { customFontKey: key, customFontName: name } : {}),
    });
    return;
  }
  patchCard({ fontId });
}

function pickFont(target: "subtitle" | "card") {
  fontTarget.value = target;
  fontError.value = "";
  fontInput.value?.click();
}

async function onFontFileSelected(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  fontError.value = "";
  fontUploading.value = true;
  try {
    const loaded = await colabOneDramaReadFontFile(file);
    emit("checkpoint");
    emit("uploadFont", {
      id: loaded.id,
      url: loaded.url,
      family: loaded.family,
      target: fontTarget.value,
    });
    if (!loaded.browserLoaded) {
      fontError.value = "字体已保存用于云端渲染，但浏览器本地预览加载失败。";
    }
  } catch (err) {
    fontError.value = err instanceof Error ? err.message : "字体加载失败";
  } finally {
    fontUploading.value = false;
  }
}

function commitCues(next: ColabOneDramaSubtitleCue[]) {
  emit("checkpoint");
  emit("updateSubtitles", {
    ...cfg.value,
    cues: next,
    cuesEdited: true,
    alignmentSource: "manual",
  });
}

function editCueText(cueId: string, event: Event) {
  const input = event.target as HTMLInputElement;
  const next = colabOneUpdateSubtitleCueText(props.cues, cueId, input.value);
  input.value = next.find((cue) => cue.id === cueId)?.text ?? "";
  commitCues(next);
}

function nudgeCue(cue: ColabOneDramaSubtitleCue, dStart: number, dEnd: number) {
  commitCues(
    colabOneNudgeSubtitleCue(
      props.cues,
      cue.id,
      cue.startMs + dStart,
      cue.endMs + dEnd,
      totalDurationMs.value,
    ),
  );
}

function setCueMs(cue: ColabOneDramaSubtitleCue, field: "startMs" | "endMs", event: Event) {
  const input = event.target as HTMLInputElement;
  const raw = Number(input.value);
  if (!Number.isFinite(raw)) {
    input.value = String(cue[field]);
    return;
  }
  const start = field === "startMs" ? raw : cue.startMs;
  const end = field === "endMs" ? raw : cue.endMs;
  const next = colabOneNudgeSubtitleCue(
    props.cues,
    cue.id,
    start,
    end,
    totalDurationMs.value,
  );
  const updated = next.find((item) => item.id === cue.id);
  input.value = String(updated ? updated[field] : cue[field]);
  if (
    updated &&
    (updated.startMs !== cue.startMs || updated.endMs !== cue.endMs)
  ) {
    commitCues(next);
  }
}

function splitCue(cueId: string) {
  commitCues(colabOneSplitSubtitleCue(props.cues, cueId));
}

function mergeCue(cueId: string) {
  commitCues(colabOneMergeSubtitleCues(props.cues, cueId));
}

function toggleEmphasis(cueId: string, wordIndex: number) {
  const next = colabOneToggleWordEmphasis(props.cues, cueId, wordIndex);
  emit("checkpoint");
  const nextStyle =
    cfg.value.style.highlightMode === "none"
      ? { ...cfg.value.style, highlightMode: "keyword" as const }
      : cfg.value.style;
  emit("updateSubtitles", {
    ...cfg.value,
    style: nextStyle,
    cues: next,
    cuesEdited: true,
    alignmentSource: "manual",
  });
}

function exportLocal(kind: "srt" | "ass") {
  if (!props.canDownload) return;
  const activeCues = props.cues.length
    ? props.cues
    : colabOneEstimateDramaCues(props.plan);
  const safeTitle =
    props.plan.title.replace(/[^\p{L}\p{N}_-]+/gu, "_").slice(0, 40) || "短剧";
  if (kind === "srt") {
    colabOneDownloadTextFile(`${safeTitle}.srt`, colabOneBuildDramaSRT(activeCues));
  } else {
    colabOneDownloadTextFile(
      `${safeTitle}.ass`,
      colabOneBuildDramaASS(activeCues, cfg.value.style, props.plan.format, {
        projectId: props.plan.id,
        alignmentSource: props.alignmentSource,
      }),
    );
  }
}

function formatClockMs(ms: number) {
  const totalS = Math.max(0, ms) / 1000;
  const m = Math.floor(totalS / 60);
  const s = (totalS % 60).toFixed(2).padStart(5, "0");
  return `${String(m).padStart(2, "0")}:${s}`;
}
</script>

<template>
  <section class="co-sub-card" data-testid="drama-subtitles-panel">
    <input
      ref="fontInput"
      type="file"
      accept=".ttf,.otf"
      class="co-sub-hidden"
      @change="onFontFileSelected"
    />

    <div class="co-sub-bar">
      <div class="co-sub-bar-left">
        <label class="co-sub-switch">
          <input
            type="checkbox"
            :checked="enabled"
            :disabled="disabled"
            data-testid="drama-subtitles-toggle"
            @change="patchConfig({ mode: enabled ? 'off' : 'auto' })"
          />
          <PhClosedCaptioning :size="16" />
          <strong>字幕</strong>
        </label>
        <span class="co-sub-pill">{{ presetLabel }}</span>
        <span v-if="enabled" class="co-sub-meta">
          {{ alignmentBadge }} · {{ cues.length }} 句
        </span>
      </div>

      <div class="co-sub-bar-actions">
        <div v-if="enabled && hasBurnedMaster && hasCleanMaster" class="co-sub-seg">
          <button
            type="button"
            class="co-btn co-small"
            :class="{ 'co-primary': previewMode === 'live' }"
            data-testid="drama-subtitles-preview-live"
            @click="emit('setPreviewMode', 'live')"
          >
            <PhEye :size="13" />净版实时预览
          </button>
          <button
            type="button"
            class="co-btn co-small"
            :class="{ 'co-primary': previewMode === 'burned' }"
            data-testid="drama-subtitles-preview-burned"
            @click="emit('setPreviewMode', 'burned')"
          >
            硬字幕成品
          </button>
        </div>

        <button
          v-if="outdated && upgrade"
          type="button"
          class="co-btn co-small"
          @click="emit('upgrade')"
        >
          热更新以支持字幕
        </button>

        <button
          v-if="enabled && canRepackage && !outdated && !paid"
          type="button"
          class="co-btn co-small co-primary"
          :disabled="disabled"
          data-testid="drama-subtitles-repackage"
          @click="emit('repackage')"
        >
          <PhArrowsClockwise :size="13" />{{
            hasBurnedMaster ? "更新硬字幕" : "生成硬字幕版"
          }}
        </button>

        <button
          type="button"
          class="co-btn co-small"
          data-testid="drama-subtitles-expand"
          @click="expanded = !expanded"
        >
          <PhTextAa :size="14" />{{ expanded ? "收起样式台" : "样式与时间轴" }}
        </button>
      </div>
    </div>

    <div v-if="expanded" class="co-sub-body">
      <div class="co-sub-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          class="co-sub-tab"
          :class="{ 'is-active': activeTab === 'style' }"
          :aria-selected="activeTab === 'style'"
          data-testid="drama-subtitles-tab-style"
          @click="activeTab = 'style'"
        >
          样式与配色
        </button>
        <button
          type="button"
          role="tab"
          class="co-sub-tab"
          :class="{ 'is-active': activeTab === 'timeline' }"
          :aria-selected="activeTab === 'timeline'"
          data-testid="drama-subtitles-tab-timeline"
          @click="activeTab = 'timeline'"
        >
          单句与时间轴 ({{ cues.length }})
        </button>
        <button
          type="button"
          role="tab"
          class="co-sub-tab"
          :class="{ 'is-active': activeTab === 'card' }"
          :aria-selected="activeTab === 'card'"
          data-testid="drama-subtitles-tab-card"
          @click="activeTab = 'card'"
        >
          时间字幕卡样式
        </button>
      </div>

      <!-- TAB 1: Style & Presets -->
      <div v-if="activeTab === 'style'" class="co-sub-section">
        <div class="co-sub-presets">
          <button
            v-for="preset in COLABONE_DRAMA_SUBTITLE_PRESETS"
            :key="preset.id"
            type="button"
            class="co-sub-preset-btn"
            :class="{ 'is-active': enabled && cfg.style.preset === preset.id }"
            :disabled="disabled"
            :data-testid="'drama-sub-preset-' + preset.id"
            @click="applyPreset(preset.id)"
          >
            <b>{{ preset.label }}</b>
            <small>{{ preset.desc }}</small>
          </button>
        </div>

        <div class="co-sub-grid">
          <div class="co-sub-field">
            <span class="co-sub-label">字幕字体（开源可商用 / 自定义）</span>
            <div class="co-sub-inline">
              <ASelect
                class="co-sub-select"
                :value="cfg.style.fontId"
                :options="fontOptions"
                :disabled="disabled"
                aria-label="字幕字体"
                @change="(v: any) => patchStyle({ fontId: v })"
              />
              <button
                type="button"
                class="co-btn co-small"
                :disabled="disabled || fontUploading"
                data-testid="drama-sub-upload-font"
                @click="pickFont('subtitle')"
              >
                <PhUploadSimple :size="13" />上传 TTF/OTF
              </button>
            </div>
            <small v-if="fontError" class="co-sub-err">{{ fontError }}</small>
          </div>

          <div class="co-sub-field">
            <span class="co-sub-label">动效与高亮模式</span>
            <ASelect
              class="co-sub-select"
              :value="cfg.style.highlightMode"
              :options="highlightOptions"
              :disabled="disabled"
              aria-label="动效与高亮模式"
              @change="(v: any) => patchStyle({ highlightMode: v })"
            />
          </div>

          <div class="co-sub-field">
            <span class="co-sub-label">字号 ({{ cfg.style.fontSize }}px · 1080p 基准)</span>
            <input
              type="range"
              min="20"
              max="140"
              step="1"
              :value="cfg.style.fontSize"
              :disabled="disabled"
              @pointerdown="beginContinuousEdit"
              @focus="beginContinuousEdit"
              @change="endContinuousEdit"
              @blur="endContinuousEdit"
              @input="(e: Event) => patchStyle({ fontSize: Number((e.target as HTMLInputElement).value) }, true, false)"
            />
          </div>

          <div class="co-sub-field">
            <span class="co-sub-label">底部安全高度 ({{ cfg.style.marginVPct }}%)</span>
            <input
              type="range"
              min="3"
              max="40"
              step="1"
              :value="cfg.style.marginVPct"
              :disabled="disabled"
              @pointerdown="beginContinuousEdit"
              @focus="beginContinuousEdit"
              @change="endContinuousEdit"
              @blur="endContinuousEdit"
              @input="(e: Event) => patchStyle({ marginVPct: Number((e.target as HTMLInputElement).value) }, true, false)"
            />
          </div>

          <div class="co-sub-field">
            <span class="co-sub-label">单行上限 ({{ cfg.style.maxCharsPerLine }} 字)</span>
            <input
              type="range"
              min="6"
              max="32"
              step="1"
              :value="cfg.style.maxCharsPerLine"
              :disabled="disabled"
              @pointerdown="beginContinuousEdit"
              @focus="beginContinuousEdit"
              @change="endContinuousEdit"
              @blur="endContinuousEdit"
              @input="(e: Event) => patchStyle({ maxCharsPerLine: Number((e.target as HTMLInputElement).value) }, true, false)"
            />
          </div>

          <div class="co-sub-field">
            <span class="co-sub-label">字距 ({{ cfg.style.letterSpacing }}px)</span>
            <input
              type="range"
              min="-2"
              max="10"
              step="0.5"
              :value="cfg.style.letterSpacing"
              :disabled="disabled"
              @pointerdown="beginContinuousEdit"
              @focus="beginContinuousEdit"
              @change="endContinuousEdit"
              @blur="endContinuousEdit"
              @input="(e: Event) => patchStyle({ letterSpacing: Number((e.target as HTMLInputElement).value) }, true, false)"
            />
          </div>

          <div class="co-sub-field">
            <span class="co-sub-label">配色（主字 / 高亮 / 描边）</span>
            <div class="co-sub-colors">
              <label class="co-sub-color">
                <input
                  type="color"
                  :value="cfg.style.primaryColor"
                  :disabled="disabled"
                  @pointerdown="beginContinuousEdit"
                  @focus="beginContinuousEdit"
                  @change="endContinuousEdit"
                  @blur="endContinuousEdit"
                  @input="(e: Event) => patchStyle({ primaryColor: (e.target as HTMLInputElement).value }, true, false)"
                />
                <span>主色</span>
              </label>
              <label class="co-sub-color">
                <input
                  type="color"
                  :value="cfg.style.highlightColor"
                  :disabled="disabled"
                  @pointerdown="beginContinuousEdit"
                  @focus="beginContinuousEdit"
                  @change="endContinuousEdit"
                  @blur="endContinuousEdit"
                  @input="(e: Event) => patchStyle({ highlightColor: (e.target as HTMLInputElement).value }, true, false)"
                />
                <span>高亮</span>
              </label>
              <label class="co-sub-color">
                <input
                  type="color"
                  :value="cfg.style.outlineColor"
                  :disabled="disabled"
                  @pointerdown="beginContinuousEdit"
                  @focus="beginContinuousEdit"
                  @change="endContinuousEdit"
                  @blur="endContinuousEdit"
                  @input="(e: Event) => patchStyle({ outlineColor: (e.target as HTMLInputElement).value }, true, false)"
                />
                <span>描边</span>
              </label>
            </div>
          </div>

          <div class="co-sub-field">
            <span class="co-sub-label">描边粗细 ({{ cfg.style.outlineWidth }}) · 阴影 ({{ cfg.style.shadowDepth }})</span>
            <div class="co-sub-inline">
              <input
                type="range"
                min="0"
                max="10"
                step="0.2"
                :value="cfg.style.outlineWidth"
                :disabled="disabled || cfg.style.bgEnabled"
                @pointerdown="beginContinuousEdit"
                @focus="beginContinuousEdit"
                @change="endContinuousEdit"
                @blur="endContinuousEdit"
                @input="(e: Event) => patchStyle({ outlineWidth: Number((e.target as HTMLInputElement).value) }, true, false)"
              />
              <input
                type="range"
                min="0"
                max="8"
                step="0.2"
                :value="cfg.style.shadowDepth"
                :disabled="disabled || cfg.style.bgEnabled"
                @pointerdown="beginContinuousEdit"
                @focus="beginContinuousEdit"
                @change="endContinuousEdit"
                @blur="endContinuousEdit"
                @input="(e: Event) => patchStyle({ shadowDepth: Number((e.target as HTMLInputElement).value) }, true, false)"
              />
            </div>
          </div>
        </div>

        <div class="co-sub-toggles">
          <label class="co-sub-check">
            <input
              type="checkbox"
              :checked="cfg.style.bold"
              :disabled="disabled"
              @change="patchStyle({ bold: !cfg.style.bold })"
            />
            <span>加粗</span>
          </label>
          <label class="co-sub-check">
            <input
              type="checkbox"
              :checked="cfg.style.italic"
              :disabled="disabled"
              @change="patchStyle({ italic: !cfg.style.italic })"
            />
            <span>斜体</span>
          </label>
          <label class="co-sub-check">
            <input
              type="checkbox"
              :checked="cfg.style.bgEnabled"
              :disabled="disabled"
              @change="patchStyle({ bgEnabled: !cfg.style.bgEnabled })"
            />
            <span>半透明底框</span>
          </label>
          <template v-if="cfg.style.bgEnabled">
            <label class="co-sub-color">
              <input
                type="color"
                :value="cfg.style.bgColor"
                :disabled="disabled"
                @pointerdown="beginContinuousEdit"
                @focus="beginContinuousEdit"
                @change="endContinuousEdit"
                @blur="endContinuousEdit"
                @input="(e: Event) => patchStyle({ bgColor: (e.target as HTMLInputElement).value }, true, false)"
              />
              <span>底色</span>
            </label>
            <label class="co-sub-inline-range">
              <span>不透明度 {{ Math.round(cfg.style.bgOpacity * 100) }}%</span>
              <input
                type="range"
                min="0.15"
                max="1"
                step="0.05"
                :value="cfg.style.bgOpacity"
                :disabled="disabled"
                @pointerdown="beginContinuousEdit"
                @focus="beginContinuousEdit"
                @change="endContinuousEdit"
                @blur="endContinuousEdit"
                @input="(e: Event) => patchStyle({ bgOpacity: Number((e.target as HTMLInputElement).value) }, true, false)"
              />
            </label>
          </template>
          <label class="co-sub-check">
            <input
              type="checkbox"
              :checked="showSafeZone"
              data-testid="drama-sub-safezone-toggle"
              @change="emit('toggleSafeZone', !showSafeZone)"
            />
            <span>显示平台安全区参考线</span>
          </label>
        </div>

        <div class="co-sub-delivery-row">
          <label class="co-sub-check">
            <input
              type="checkbox"
              :checked="cfg.burnInDraft"
              :disabled="disabled"
              @change="patchConfig({ burnInDraft: !cfg.burnInDraft })"
            />
            <span>初剪也压硬字幕（默认初剪只出净版 + 实时预览）</span>
          </label>
          <label class="co-sub-check">
            <input
              type="checkbox"
              :checked="cfg.burnInFinal"
              :disabled="disabled"
              @change="patchConfig({ burnInFinal: !cfg.burnInFinal })"
            />
            <span>正式版烧录硬字幕</span>
          </label>
          <label class="co-sub-check">
            <input
              type="checkbox"
              :checked="cfg.exportCleanMaster"
              :disabled="disabled"
              @change="patchConfig({ exportCleanMaster: !cfg.exportCleanMaster })"
            />
            <span>同时交付无字幕净版 MP4</span>
          </label>
        </div>
      </div>

      <!-- TAB 2: Cue & Timeline Fine-Tuning -->
      <div v-else-if="activeTab === 'timeline'" class="co-sub-section">
        <div class="co-sub-tl-head">
          <span class="co-sub-meta">
            点击词语可标记重点高亮；点击时间可跳转审看。
          </span>
          <button
            v-if="cfg.cuesEdited"
            type="button"
            class="co-btn co-small"
            :disabled="disabled"
            @click="emit('resetCues')"
          >
            恢复自动对齐
          </button>
        </div>

        <div v-if="!cues.length" class="co-sub-empty">
          当前分镜暂无人物对白字幕。在剧本中添加台词并生成后，将自动通过 Qwen3-ForcedAligner 生成字级时间轴。
        </div>
        <div v-else class="co-sub-cue-list">
          <div
            v-for="(cue, ci) in cues"
            :key="cue.id"
            class="co-sub-cue-row"
            :data-testid="'drama-sub-cue-' + ci"
          >
            <div class="co-sub-cue-top">
              <button
                type="button"
                class="co-sub-time-btn"
                @click="emit('seekMs', cue.startMs)"
              >
                <span v-if="shotIndexById.get(cue.shotId)" class="co-sub-shot-tag"
                  >镜 {{ shotIndexById.get(cue.shotId) }}</span
                >
                <span>{{ formatClockMs(cue.startMs) }} - {{ formatClockMs(cue.endMs) }}</span>
              </button>
              <span v-if="cue.speaker" class="co-sub-speaker">{{ cue.speaker }}</span>
              <div class="co-sub-cue-tools">
                <button
                  type="button"
                  class="co-btn co-small"
                  title="起点提前 50ms"
                  :disabled="disabled"
                  @click="nudgeCue(cue, -50, 0)"
                >
                  起-50ms
                </button>
                <button
                  type="button"
                  class="co-btn co-small"
                  title="起点推迟 50ms"
                  :disabled="disabled"
                  @click="nudgeCue(cue, 50, 0)"
                >
                  起+50ms
                </button>
                <button
                  type="button"
                  class="co-btn co-small"
                  title="终点提前 50ms"
                  :disabled="disabled"
                  @click="nudgeCue(cue, 0, -50)"
                >
                  终-50ms
                </button>
                <button
                  type="button"
                  class="co-btn co-small"
                  title="终点推迟 50ms"
                  :disabled="disabled"
                  @click="nudgeCue(cue, 0, 50)"
                >
                  终+50ms
                </button>
                <button
                  type="button"
                  class="co-btn co-small"
                  title="拆分此句"
                  :disabled="disabled || [...cue.text].length < 2"
                  @click="splitCue(cue.id)"
                >
                  <PhScissors :size="12" />拆分
                </button>
                <button
                  v-if="ci < cues.length - 1"
                  type="button"
                  class="co-btn co-small"
                  title="与下一句合并"
                  :disabled="disabled"
                  @click="mergeCue(cue.id)"
                >
                  <PhArrowsMerge :size="12" />合并
                </button>
              </div>
            </div>

            <div class="co-sub-cue-edit-row">
              <input
                type="text"
                class="co-sub-text-input"
                :value="cue.text"
                :disabled="disabled"
                :aria-label="'编辑第 ' + (ci + 1) + ' 句字幕'"
                @change="editCueText(cue.id, $event)"
              />
              <input
                type="number"
                class="co-sub-ms-input"
                :value="cue.startMs"
                :disabled="disabled"
                min="0"
                step="50"
                title="开始毫秒"
                @change="setCueMs(cue, 'startMs', $event)"
              />
              <input
                type="number"
                class="co-sub-ms-input"
                :value="cue.endMs"
                :disabled="disabled"
                min="80"
                step="50"
                title="结束毫秒"
                @change="setCueMs(cue, 'endMs', $event)"
              />
            </div>

            <div v-if="cue.words.length" class="co-sub-word-chips">
              <button
                v-for="(w, wi) in cue.words"
                :key="wi"
                type="button"
                class="co-sub-word-chip"
                :class="{ 'is-emphasis': !!w.emphasis }"
                :disabled="disabled"
                :title="w.emphasis ? '取消重点高亮' : '设为重点高亮词'"
                @click="toggleEmphasis(cue.id, wi)"
              >
                <PhSparkle v-if="w.emphasis" :size="11" weight="fill" />{{ w.text }}
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- TAB 3: Title Card Style -->
      <div v-else class="co-sub-section">
        <div class="co-sub-card-layout">
          <div class="co-sub-card-controls">
            <label class="co-sub-check">
              <input
                type="checkbox"
                :checked="cardStyle.followSubtitle"
                :disabled="disabled"
                @change="patchCard({ followSubtitle: !cardStyle.followSubtitle })"
              />
              <span>跟随全片字幕的字体、主色与描边</span>
            </label>

            <div class="co-sub-grid">
              <div class="co-sub-field">
                <span class="co-sub-label">卡片底色与文字色</span>
                <div class="co-sub-colors">
                  <label class="co-sub-color">
                    <input
                      type="color"
                      :value="cardStyle.bgColor"
                      :disabled="disabled"
                      @pointerdown="beginContinuousEdit"
                      @focus="beginContinuousEdit"
                      @change="endContinuousEdit"
                      @blur="endContinuousEdit"
                      @input="(e: Event) => patchCard({ bgColor: (e.target as HTMLInputElement).value }, false)"
                    />
                    <span>底色</span>
                  </label>
                  <label v-if="!cardStyle.followSubtitle" class="co-sub-color">
                    <input
                      type="color"
                      :value="cardStyle.textColor"
                      :disabled="disabled"
                      @pointerdown="beginContinuousEdit"
                      @focus="beginContinuousEdit"
                      @change="endContinuousEdit"
                      @blur="endContinuousEdit"
                      @input="(e: Event) => patchCard({ textColor: (e.target as HTMLInputElement).value }, false)"
                    />
                    <span>字色</span>
                  </label>
                  <label v-if="!cardStyle.followSubtitle" class="co-sub-color">
                    <input
                      type="color"
                      :value="cardStyle.outlineColor"
                      :disabled="disabled"
                      @pointerdown="beginContinuousEdit"
                      @focus="beginContinuousEdit"
                      @change="endContinuousEdit"
                      @blur="endContinuousEdit"
                      @input="(e: Event) => patchCard({ outlineColor: (e.target as HTMLInputElement).value }, false)"
                    />
                    <span>描边</span>
                  </label>
                </div>
              </div>

              <div v-if="!cardStyle.followSubtitle" class="co-sub-field">
                <span class="co-sub-label">卡片字体</span>
                <div class="co-sub-inline">
                  <ASelect
                    class="co-sub-select"
                    :value="cardStyle.fontId"
                    :options="cardFontOptions"
                    :disabled="disabled"
                    aria-label="时间字幕卡字体"
                    @change="(v: any) => onSelectCardFont(v)"
                  />
                  <button
                    type="button"
                    class="co-btn co-small"
                    :disabled="disabled || fontUploading"
                    @click="pickFont('card')"
                  >
                    <PhUploadSimple :size="13" />上传
                  </button>
                </div>
                <small v-if="fontError" class="co-sub-err">{{ fontError }}</small>
              </div>

              <div v-if="!cardStyle.followSubtitle" class="co-sub-field">
                <span class="co-sub-label">卡片描边 ({{ cardStyle.outlineWidth.toFixed(1) }}px)</span>
                <input
                  type="range"
                  min="0"
                  max="8"
                  step="0.5"
                  :value="cardStyle.outlineWidth"
                  :disabled="disabled"
                  @pointerdown="beginContinuousEdit"
                  @focus="beginContinuousEdit"
                  @change="endContinuousEdit"
                  @blur="endContinuousEdit"
                  @input="(e: Event) => patchCard({ outlineWidth: Number((e.target as HTMLInputElement).value) }, false)"
                />
              </div>

              <div class="co-sub-field">
                <span class="co-sub-label">字号倍率 ({{ cardStyle.fontScale.toFixed(1) }}x)</span>
                <input
                  type="range"
                  min="0.6"
                  max="1.6"
                  step="0.1"
                  :value="cardStyle.fontScale"
                  :disabled="disabled"
                  @pointerdown="beginContinuousEdit"
                  @focus="beginContinuousEdit"
                  @change="endContinuousEdit"
                  @blur="endContinuousEdit"
                  @input="(e: Event) => patchCard({ fontScale: Number((e.target as HTMLInputElement).value) }, false)"
                />
              </div>

              <div class="co-sub-field">
                <span class="co-sub-label">文字位置</span>
                <div class="co-sub-inline">
                  <button
                    type="button"
                    class="co-btn co-small"
                    :class="{ 'co-primary': cardStyle.align === 'center' }"
                    :disabled="disabled"
                    @click="patchCard({ align: 'center' })"
                  >
                    居中
                  </button>
                  <button
                    type="button"
                    class="co-btn co-small"
                    :class="{ 'co-primary': cardStyle.align === 'lower' }"
                    :disabled="disabled"
                    @click="patchCard({ align: 'lower' })"
                  >
                    偏下三分线
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div
            class="co-sub-card-preview"
            :class="plan.format === '9:16' ? 'is-vertical' : 'is-horizontal'"
            :style="cardPreviewStyle"
          >
            <span>五分钟前，雨夜街角</span>
          </div>
        </div>
      </div>

      <!-- Footer: Offline & Cloud Export Actions -->
      <div v-if="canDownload" class="co-sub-footer">
        <div class="co-sub-footer-group">
          <button
            type="button"
            class="co-btn co-small"
            data-testid="drama-sub-export-srt"
            @click="exportLocal('srt')"
          >
            <PhDownloadSimple :size="13" />离线导出 .srt
          </button>
          <button
            type="button"
            class="co-btn co-small"
            data-testid="drama-sub-export-ass"
            @click="exportLocal('ass')"
          >
            <PhDownloadSimple :size="13" />离线导出 .ass
          </button>
        </div>

        <div class="co-sub-footer-group">
          <button
            v-if="hasBurnedMaster"
            type="button"
            class="co-btn co-small"
            @click="emit('downloadArtifact', 'subtitled')"
          >
            下载硬字幕 MP4
          </button>
          <button
            v-if="hasCleanMaster"
            type="button"
            class="co-btn co-small"
            @click="emit('downloadArtifact', 'clean')"
          >
            下载无字幕净版 MP4
          </button>
          <button
            v-if="hasRemoteSrt"
            type="button"
            class="co-btn co-small"
            @click="emit('downloadArtifact', 'srt')"
          >
            云端 .srt
          </button>
          <button
            v-if="hasRemoteAss"
            type="button"
            class="co-btn co-small"
            @click="emit('downloadArtifact', 'ass')"
          >
            云端 .ass
          </button>
        </div>
      </div>
    </div>
  </section>
</template>

<style>
#co-short-drama .co-app .co-sub-card {
  flex: none;
  border: 1px solid var(--co-border-secondary);
  border-radius: var(--co-radius-md, 12px);
  background: var(--co-surface);
  box-shadow: var(--co-card-shadow);
  margin: 0 0 14px;
  overflow: hidden;

  & .co-sub-hidden {
    display: none;
  }

  & .co-sub-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px 12px;
    padding: 10px 14px;
  }

  & .co-sub-bar-left,
  & .co-sub-bar-actions,
  & .co-sub-seg,
  & .co-sub-inline,
  & .co-sub-colors,
  & .co-sub-toggles,
  & .co-sub-delivery-row,
  & .co-sub-footer,
  & .co-sub-footer-group {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 12px;
  }

  & .co-sub-bar-actions,
  & .co-sub-seg,
  & .co-sub-inline,
  & .co-sub-footer-group {
    gap: 8px;
  }

  & .co-sub-switch {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-weight: 600;
    white-space: nowrap;
    cursor: pointer;
    & strong {
      white-space: nowrap;
    }
    & svg {
      color: var(--co-action);
    }
  }

  & .co-sub-switch input[type="checkbox"],
  & .co-sub-check input[type="checkbox"] {
    width: 16px;
    height: 16px;
    min-width: 16px;
    margin: 0;
    padding: 0;
    flex: none;
    cursor: pointer;
    accent-color: var(--co-accent);
  }

  & .co-sub-pill {
    font-size: 12px;
    padding: 2px 9px;
    border-radius: 999px;
    background: var(--co-selected);
    color: var(--co-accent-strong);
    font-weight: 600;
    white-space: nowrap;
  }

  & .co-sub-meta {
    font-size: 12px;
    color: var(--co-muted);
  }

  & .co-sub-body {
    border-top: 1px solid var(--co-border-secondary);
    padding: 14px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  & .co-sub-tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    border-bottom: 1px solid var(--co-border-secondary);
    padding-bottom: 10px;
  }

  & .co-sub-tab {
    border: 1px solid transparent;
    background: transparent;
    color: var(--co-secondary-text);
    padding: 5px 12px;
    border-radius: var(--co-radius-sm, 8px);
    font-size: 13px;
    font-weight: 500;
    white-space: nowrap;
    cursor: pointer;
    &:hover {
      background: var(--co-soft-hover);
      color: var(--co-text);
    }
    &.is-active {
      background: var(--co-selected);
      border-color: color-mix(in srgb, var(--co-accent) 44%, transparent);
      color: var(--co-accent-strong);
      font-weight: 600;
    }
  }

  & .co-sub-section {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  & .co-sub-presets {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 8px;
  }

  & .co-sub-preset-btn {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 3px;
    padding: 9px 12px;
    border-radius: var(--co-radius, 10px);
    border: 1px solid var(--co-border-secondary);
    background: var(--co-subtle);
    color: var(--co-text);
    cursor: pointer;
    text-align: left;
    & strong {
      font-size: 13px;
      color: var(--co-text);
    }
    & small {
      font-size: 11.5px;
      line-height: 1.4;
      color: var(--co-muted);
    }
    &:hover {
      background: var(--co-soft-hover);
      border-color: color-mix(in srgb, var(--co-accent) 36%, var(--co-border));
    }
    &.is-active {
      border-color: var(--co-accent);
      background: var(--co-selected);
      & strong {
        color: var(--co-accent-strong);
      }
    }
  }

  & .co-sub-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
    gap: 12px 16px;
  }

  & .co-sub-field {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }

  & .co-sub-label {
    font-size: 12.5px;
    font-weight: 500;
    color: var(--co-secondary-text);
  }

  & .co-sub-select {
    width: 100%;
    flex: none;
  }

  & .co-sub-inline .co-sub-select {
    width: auto;
    min-width: 140px;
    flex: 1 1 140px;
  }

  & .co-sub-field > input[type="range"],
  & .co-sub-field > .co-sub-inline > input[type="range"] {
    width: 100%;
    flex: 1 1 120px;
    accent-color: var(--co-accent);
  }

  & .co-sub-color {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12.5px;
    color: var(--co-text);
    white-space: nowrap;
    cursor: pointer;
    & input[type="color"] {
      width: 28px;
      height: 24px;
      min-width: 28px;
      flex: none;
      padding: 1px;
      border-radius: 6px;
      border: 1px solid var(--co-border);
      background: var(--co-elevated);
      cursor: pointer;
    }
  }

  & .co-sub-check {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12.5px;
    color: var(--co-text);
    cursor: pointer;
    & span {
      line-height: 1.4;
    }
  }

  & .co-sub-toggles .co-sub-check {
    white-space: nowrap;
  }

  & .co-sub-inline-range {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 12.5px;
    color: var(--co-secondary-text);
    white-space: nowrap;
    & input[type="range"] {
      width: 110px;
    }
  }

  & .co-sub-delivery-row {
    padding-top: 10px;
    border-top: 1px dashed var(--co-border-secondary);
    gap: 10px 18px;
  }

  & .co-sub-err {
    color: var(--co-danger-text);
    font-size: 12px;
  }

  & .co-sub-tl-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }

  & .co-sub-empty {
    padding: 18px;
    text-align: center;
    font-size: 13px;
    color: var(--co-muted);
    background: var(--co-subtle);
    border-radius: var(--co-radius, 10px);
  }

  & .co-sub-cue-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-height: 320px;
    overflow-y: auto;
    padding-right: 4px;
  }

  & .co-sub-cue-row {
    border: 1px solid var(--co-border-secondary);
    border-radius: var(--co-radius, 10px);
    padding: 10px 12px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    background: var(--co-subtle);
  }

  & .co-sub-cue-top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
  }

  & .co-sub-time-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    border: none;
    background: transparent;
    color: var(--co-accent-strong);
    font-size: 12px;
    font-family: monospace;
    font-variant-numeric: tabular-nums;
    cursor: pointer;
    padding: 0;
  }

  & .co-sub-shot-tag {
    background: var(--co-selected);
    color: var(--co-accent-strong);
    padding: 1px 6px;
    border-radius: 5px;
    font-weight: 600;
  }

  & .co-sub-speaker {
    font-size: 12px;
    font-weight: 500;
    color: var(--co-secondary-text);
  }

  & .co-sub-cue-tools {
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
  }

  & .co-sub-cue-edit-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }

  & .co-sub-text-input {
    flex: 1 1 260px;
    width: auto;
    min-width: 180px;
    padding: 6px 10px;
    border-radius: var(--co-radius-sm, 8px);
    border: 1px solid var(--co-input-border);
    background: var(--co-input-bg);
    color: var(--co-text);
    font-size: 13px;
  }

  & .co-sub-ms-input {
    flex: none;
    width: 86px;
    padding: 6px 8px;
    border-radius: var(--co-radius-sm, 8px);
    border: 1px solid var(--co-input-border);
    background: var(--co-input-bg);
    color: var(--co-text);
    font-size: 12px;
    font-family: monospace;
    font-variant-numeric: tabular-nums;
  }

  & .co-sub-word-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
  }

  & .co-sub-word-chip {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    padding: 3px 8px;
    font-size: 12px;
    line-height: 1.35;
    border-radius: 6px;
    border: 1px solid var(--co-border-secondary);
    background: var(--co-surface);
    color: var(--co-text);
    cursor: pointer;
    &:hover {
      background: var(--co-soft-hover);
      border-color: color-mix(in srgb, var(--co-accent) 40%, var(--co-border));
    }
    &.is-emphasis {
      border-color: var(--co-warning-border);
      background: var(--co-warning-bg);
      color: var(--co-warning-text);
      font-weight: 600;
    }
  }

  & .co-sub-card-layout {
    display: flex;
    flex-wrap: wrap;
    gap: 16px;
    align-items: stretch;
  }

  & .co-sub-card-controls {
    flex: 1 1 280px;
    min-width: 260px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }

  & .co-sub-card-preview {
    display: flex;
    justify-content: center;
    border-radius: var(--co-radius, 10px);
    border: 1px solid var(--co-border);
    padding: 12px;
    text-align: center;
    flex-shrink: 0;
    &.is-vertical {
      width: 126px;
      height: 224px;
    }
    &.is-horizontal {
      width: 240px;
      height: 135px;
    }
  }

  & .co-sub-footer {
    justify-content: space-between;
    padding-top: 10px;
    border-top: 1px solid var(--co-border-secondary);
  }
}
</style>
