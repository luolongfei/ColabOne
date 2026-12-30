<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Button as AButton,
  Modal as AModal,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowsClockwise,
  PhBookmarkSimple,
  PhCalendarBlank,
  PhCaretDown,
  PhCaretUp,
  PhCheck,
  PhClock,
  PhCode,
  PhCoins,
  PhCopy,
  PhExport,
  PhInfo,
  PhShareNetwork,
  PhSlidersHorizontal,
} from "@phosphor-icons/vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import { resolveColabOneProvenanceBrand } from "./colabOneBrandIcons";
import {
  buildColabOneOutputConfigDetail,
  buildColabOneOutputTitleInfo,
  buildColabOneProvenanceBadges,
  formatColabOneOutputSeq,
  resolveColabOneOutputRunConfig,
  type ColabOneConfigDetailFieldRow,
  type ColabOneConfigDetailPoseShot,
} from "./colabOneOutputProvenance";
import { normalizeColabOneWorkflowDisplayName } from "./colabOneOutputGallery";
import { registerColabOneOverlayBack } from "./colabOneMobileHistory";
import {
  formatOutputCreatedAt,
  formatOutputSize,
} from "./comfyui";
import { t, tb } from "./i18n";
import type { ColabOneMessageKey } from "./i18n/locales/zh-CN";
import type {
  ColabOneOutputRunConfig,
  WorkflowOutput,
  WorkflowTemplate,
} from "./types";

const props = withDefaults(
  defineProps<{
    open: boolean;
    item: WorkflowOutput | null;
    workflow?: WorkflowTemplate | null;
    titleHint?: string;
    totalSize?: number;
    totalElapsed?: number;
    cuBadge?: string;
    itemCount?: number;
    isShareMode?: boolean;
    disableReuse?: boolean;
    disableSavePreset?: boolean;
    formatElapsed?: (sec: number) => string;
  }>(),
  {
    workflow: null,
    titleHint: "",
    totalSize: 0,
    totalElapsed: 0,
    cuBadge: "",
    itemCount: 1,
    isShareMode: false,
    disableReuse: false,
    disableSavePreset: false,
    formatElapsed: undefined,
  },
);

const emit = defineEmits<{
  close: [];
  reuse: [item: WorkflowOutput, titleHint: string];
  exportConfig: [item: WorkflowOutput, titleHint: string];
  savePreset: [cfg: ColabOneOutputRunConfig, defaultName: string];
  copyText: [text: string, successToast?: string];
}>();

const rawJsonExpanded = ref(false);
const copiedKey = ref("");
let copyTimer: ReturnType<typeof setTimeout> | null = null;
let releaseOverlayBack: (() => void) | null = null;

function bindOverlayBack(isOpen: boolean) {
  releaseOverlayBack?.();
  releaseOverlayBack = null;
  if (isOpen) {
    releaseOverlayBack = registerColabOneOverlayBack(() => {
      emit("close");
    });
  }
}

watch(
  () => props.open,
  (isOpen) => {
    bindOverlayBack(isOpen);
  },
  { immediate: true },
);

watch(
  () => [props.open, props.item?.id],
  () => {
    rawJsonExpanded.value = false;
    copiedKey.value = "";
    if (copyTimer) {
      clearTimeout(copyTimer);
      copyTimer = null;
    }
  },
);

onBeforeUnmount(() => {
  bindOverlayBack(false);
  if (copyTimer) {
    clearTimeout(copyTimer);
    copyTimer = null;
  }
});

const resolvedRunConfig = computed(() =>
  resolveColabOneOutputRunConfig(props.item),
);

const titleInfo = computed(() =>
  buildColabOneOutputTitleInfo(
    props.item,
    props.workflow?.name
      ? tb(props.workflow.name)
      : props.item?.workflow_name
        ? tb(normalizeColabOneWorkflowDisplayName(props.item.workflow_name))
        : t("comfy.defaultWorkflowName"),
  ),
);

const displayTitle = computed(
  () => props.titleHint || titleInfo.value.compactTitle,
);

const seqBadge = computed(() =>
  formatColabOneOutputSeq(props.item?.output_seq),
);

const workflowDisplayName = computed(() => {
  if (props.workflow?.name) return tb(props.workflow.name);
  if (props.item?.workflow_name) {
    return tb(normalizeColabOneWorkflowDisplayName(props.item.workflow_name));
  }
  return resolvedRunConfig.value?.workflow_id || "";
});

const summaryBadges = computed(() => {
  if (!props.item) return [];
  const elapsed =
    props.totalElapsed && props.totalElapsed > 0
      ? props.totalElapsed
      : props.item.elapsed;
  return buildColabOneProvenanceBadges(
    elapsed && elapsed > 0 ? { ...props.item, elapsed } : props.item,
    {
      engine: t("outputProvenance.labelEngine"),
      gpu: t("outputProvenance.labelGpu"),
      model: t("outputProvenance.labelModel"),
      aiModel: t("outputProvenance.labelAiModel"),
      handRefiner: t("outputProvenance.labelHandRefiner"),
      elapsed: t("outputProvenance.labelElapsed"),
      aspect: t("outputProvenance.labelAspect"),
      scene: t("outputProvenance.labelScene"),
      steps: t("outputProvenance.labelSteps"),
      seed: t("outputProvenance.labelSeed"),
      tts: t("outputProvenance.labelTts"),
      vsr: t("outputProvenance.labelVsr"),
    },
    props.formatElapsed,
  );
});

const coreSummaryBadges = computed(() =>
  summaryBadges.value.filter((b) =>
    ["engine", "gpu", "model", "fashion_model", "hand_refiner"].includes(b.key),
  ),
);

const fallbackParamLabels = computed<Record<string, string>>(() => ({
  "pipeline.tryon_engine": t("outputProvenance.labelEngine"),
  "pipeline.hand_refiner_engine": t("outputProvenance.labelHandRefiner"),
  "pipeline.hand_proportion_guard": t("outputProvenance.fieldHandGuard"),
  "pipeline.scene_preset": t("outputProvenance.labelScene"),
  "pipeline.aspect_preset": t("outputProvenance.labelAspect"),
  "pipeline.precision": t("outputProvenance.fieldQuality"),
  "pipeline.precision_mode": t("outputProvenance.fieldQuality"),
  "pipeline.quality_preset": t("outputProvenance.fieldQuality"),
  "pipeline.steps": t("outputProvenance.labelSteps"),
  "pipeline.num_inference_steps": t("outputProvenance.labelSteps"),
  "15.steps": t("outputProvenance.labelSteps"),
  "pipeline.seed": t("outputProvenance.labelSeed"),
  "15.seed": t("outputProvenance.labelSeed"),
  "pipeline.tts_engine": t("outputProvenance.labelTts"),
  "pipeline.voice_preset": t("outputProvenance.fieldVoicePreset"),
  "pipeline.vsr_engine": t("outputProvenance.labelVsr"),
  "pipeline.upscale_mode": t("outputProvenance.labelVsr"),
  "pipeline.pose_shots": t("outputProvenance.fieldPoseShots"),
  "pipeline.model_audience": t("outputProvenance.fieldModelAudience"),
  "pipeline.garment_notes": t("outputProvenance.fieldGarmentNotes"),
  "pipeline.keep_accessories": t("outputProvenance.fieldKeepAccessories"),
  "pipeline.styling_match": t("outputProvenance.fieldStylingMatch"),
  "pipeline.color_fidelity": t("outputProvenance.fieldColorFidelity"),
  "pipeline.custom_style_prompt": t("outputProvenance.fieldCustomStyle"),
}));

const configDetail = computed(() =>
  buildColabOneOutputConfigDetail(props.item, props.workflow, {
    translateKey: (key) => t(key as ColabOneMessageKey),
    translateBackend: (raw) => tb(raw),
    boolOn: t("outputProvenance.valueEnabled"),
    boolOff: t("outputProvenance.valueDisabled"),
    titleHint: displayTitle.value,
    fallbackLabels: fallbackParamLabels.value,
  }),
);

const paramSections = computed(() => {
  const sections: Array<{
    key: string;
    title: string;
    rows: ColabOneConfigDetailFieldRow[];
  }> = [];
  if (configDetail.value.basicRows.length > 0) {
    sections.push({
      key: "basic",
      title: "",
      rows: configDetail.value.basicRows,
    });
  }
  if (configDetail.value.advancedRows.length > 0) {
    sections.push({
      key: "advanced",
      title: t("outputProvenance.configSectionAdvanced"),
      rows: configDetail.value.advancedRows,
    });
  }
  if (configDetail.value.extraRows.length > 0) {
    sections.push({
      key: "extra",
      title: t("outputProvenance.configSectionExtra"),
      rows: configDetail.value.extraRows,
    });
  }
  return sections;
});

const effectiveSize = computed(() =>
  props.totalSize && props.totalSize > 0
    ? props.totalSize
    : props.item?.size || 0,
);

const effectiveElapsed = computed(() =>
  props.totalElapsed && props.totalElapsed > 0
    ? props.totalElapsed
    : props.item?.elapsed || 0,
);

function poseKindLabel(kind: ColabOneConfigDetailPoseShot["kind"]): string {
  switch (kind) {
    case "pose3d":
      return t("outputProvenance.poseKind3d");
    case "reference":
      return t("outputProvenance.poseKindRef");
    case "text":
      return t("outputProvenance.poseKindText");
    default:
      return t("outputProvenance.poseKindPreset");
  }
}

function poseViewLabel(view?: string): string {
  switch (String(view || "").toLowerCase()) {
    case "front":
      return t("comfy.fashionPoseCatFront");
    case "side":
      return t("comfy.fashionPoseCatSide");
    case "back":
      return t("comfy.fashionPoseCatBack");
    case "detail":
      return t("comfy.fashionPoseCatDetail");
    default:
      return "";
  }
}

function copyValue(key: string, text: string) {
  if (!text) return;
  emit("copyText", text, t("outputProvenance.toastCopiedValue"));
  copiedKey.value = key;
  if (copyTimer) clearTimeout(copyTimer);
  copyTimer = setTimeout(() => {
    copiedKey.value = "";
  }, 1600);
}

function rowIsWide(row: ColabOneConfigDetailFieldRow): boolean {
  return row.kind === "longtext" || row.kind === "poses";
}

function handleReuse() {
  if (!props.item) return;
  emit("reuse", props.item, displayTitle.value);
  emit("close");
}

function handleExport() {
  if (!props.item) return;
  emit("exportConfig", props.item, displayTitle.value);
}

function handleSavePreset() {
  if (!resolvedRunConfig.value) return;
  emit("savePreset", resolvedRunConfig.value, displayTitle.value);
}
</script>

<template>
  <AModal
    :open="open"
    :width="680"
    :z-index="1140"
    centered
    destroy-on-close
    class="co-output-cfg-modal"
    data-testid="comfy-output-config-modal"
    @cancel="emit('close')"
  >
    <template #title>
      <div class="co-output-cfg-head">
        <span class="co-output-cfg-icon" aria-hidden="true">
          <PhSlidersHorizontal :size="16" weight="duotone" />
        </span>
        <span class="co-output-cfg-head-title">
          {{ t("outputProvenance.configDetailModalTitle") }}
        </span>
        <ATag v-if="seqBadge" color="blue" :bordered="false" class="co-output-cfg-seq">
          {{ seqBadge }}
        </ATag>
      </div>
    </template>

    <div v-if="item" class="co-output-cfg-body">
      <!-- Top Identity & Execution Strip -->
      <div class="co-output-cfg-hero">
        <div class="co-output-cfg-hero-title-row">
          <strong class="co-output-cfg-hero-title">{{ displayTitle }}</strong>
          <ATag
            v-if="workflowDisplayName"
            :bordered="false"
            class="co-output-cfg-wf-tag"
          >
            {{ workflowDisplayName }}
          </ATag>
          <ATag
            v-if="!isShareMode && item.share_id"
            color="purple"
            :bordered="false"
            class="co-output-cfg-wf-tag"
          >
            <PhShareNetwork :size="11" aria-hidden="true" />
            <span>{{
              item.share_label
                ? `${t("comfy.outputTagShared")} · ${item.share_label}`
                : t("comfy.outputTagShared")
            }}</span>
          </ATag>
        </div>

        <div class="co-output-cfg-hero-meta">
          <span v-if="formatOutputCreatedAt(item.created_at)" class="co-output-cfg-meta-item">
            <PhCalendarBlank :size="12" aria-hidden="true" />
            <span class="co-output-cfg-mono">{{ formatOutputCreatedAt(item.created_at) }}</span>
          </span>
          <span v-if="effectiveSize > 0" class="co-output-cfg-meta-item">
            <span>{{ formatOutputSize(effectiveSize) }}</span>
            <span v-if="itemCount > 1">· {{ itemCount }}</span>
          </span>
          <span v-if="effectiveElapsed > 0" class="co-output-cfg-meta-item">
            <PhClock :size="12" aria-hidden="true" />
            <span>{{
              formatElapsed
                ? formatElapsed(effectiveElapsed)
                : `${effectiveElapsed.toFixed(1)}s`
            }}</span>
          </span>
          <span v-if="!isShareMode && cuBadge" class="co-output-cfg-meta-item is-cu">
            <PhCoins :size="12" weight="duotone" aria-hidden="true" />
            <span class="co-output-cfg-mono">{{ cuBadge }}</span>
          </span>
        </div>
      </div>

      <!-- Section 1: Runtime & Model Provenance Summary -->
      <section v-if="coreSummaryBadges.length > 0" class="co-output-cfg-section">
        <h4 class="co-output-cfg-section-title">
          {{ t("outputProvenance.configSectionRuntime") }}
        </h4>
        <div class="co-output-cfg-summary-grid">
          <div
            v-for="badge in coreSummaryBadges"
            :key="badge.key"
            class="co-output-cfg-summary-card"
            :class="`is-${badge.kind}`"
            :title="badge.tooltip || `${badge.label}: ${badge.value}`"
          >
            <span class="co-output-cfg-k">{{ badge.label }}</span>
            <span class="co-output-cfg-v">
              <ColabOneBrandIcon
                v-if="resolveColabOneProvenanceBrand(badge)"
                :name="resolveColabOneProvenanceBrand(badge)!"
                :size="13"
              />
              <span>{{ badge.tooltip || badge.value }}</span>
            </span>
          </div>
        </div>
      </section>

      <!-- Section 2: Full Workflow Parameters (Basic / Advanced / Extra) -->
      <section class="co-output-cfg-section">
        <div class="co-output-cfg-section-head">
          <h4 class="co-output-cfg-section-title">
            {{ t("outputProvenance.configSectionParams") }}
          </h4>
          <span
            v-if="configDetail.totalParamCount > 0"
            class="co-output-cfg-count-hint"
          >
            {{
              t("outputProvenance.configParamCountHint", {
                count: configDetail.totalParamCount,
              })
            }}
          </span>
        </div>

        <div
          v-if="!configDetail.hasDetailedParams"
          class="co-output-cfg-empty-notice"
          data-testid="comfy-output-config-legacy-notice"
        >
          <PhInfo :size="15" aria-hidden="true" />
          <span>{{ t("outputProvenance.configDetailLegacyEmpty") }}</span>
        </div>

        <template v-else>
          <template v-for="section in paramSections" :key="section.key">
            <h5 v-if="section.title" class="co-output-cfg-sub-title">
              {{ section.title }}
            </h5>
            <div class="co-output-cfg-param-grid">
              <div
                v-for="row in section.rows"
                :key="row.key"
                class="co-output-cfg-param-card"
                :class="{ 'is-wide': rowIsWide(row) }"
                :data-param-key="row.key"
              >
                <div class="co-output-cfg-param-top">
                  <span class="co-output-cfg-param-label">{{ row.label }}</span>
                  <button
                    v-if="row.isCopyable"
                    type="button"
                    class="co-output-cfg-copy-btn"
                    @click="copyValue(row.key, row.displayValue)"
                  >
                    <PhCheck v-if="copiedKey === row.key" :size="12" />
                    <PhCopy v-else :size="12" />
                    <span>{{
                      copiedKey === row.key
                        ? t("common.copied")
                        : t("common.copy")
                    }}</span>
                  </button>
                </div>

                <div
                  v-if="row.kind === 'poses' && row.poseShots?.length"
                  class="co-output-cfg-pose-list"
                >
                  <div
                    v-for="shot in row.poseShots"
                    :key="shot.index"
                    class="co-output-cfg-pose-item"
                  >
                    <span class="co-output-cfg-pose-idx co-output-cfg-mono">
                      #{{ shot.index }}
                    </span>
                    <ATag
                      :color="
                        shot.kind === 'pose3d'
                          ? 'cyan'
                          : shot.kind === 'text'
                            ? 'purple'
                            : 'default'
                      "
                      :bordered="false"
                      class="co-output-cfg-pose-kind"
                    >
                      {{ poseKindLabel(shot.kind) }}
                    </ATag>
                    <ATag
                      v-if="poseViewLabel(shot.view)"
                      :bordered="false"
                      class="co-output-cfg-pose-view"
                    >
                      {{ poseViewLabel(shot.view) }}
                    </ATag>
                    <div class="co-output-cfg-pose-text">
                      <span>{{ shot.title }}</span>
                      <small v-if="shot.note" class="co-output-cfg-pose-note">
                        {{ shot.note }}
                      </small>
                    </div>
                  </div>
                </div>

                <div
                  v-else-if="row.kind === 'boolean'"
                  class="co-output-cfg-param-val"
                >
                  <ATag
                    :color="row.boolValue ? 'success' : 'default'"
                    :bordered="false"
                  >
                    {{ row.displayValue }}
                  </ATag>
                </div>

                <div
                  v-else-if="row.kind === 'longtext'"
                  class="co-output-cfg-longtext"
                >
                  {{ row.displayValue }}
                </div>

                <div v-else class="co-output-cfg-param-val">
                  <span :class="{ 'co-output-cfg-mono': row.kind === 'number' }">
                    {{ row.displayValue }}
                  </span>
                  <code v-if="row.rawValue" class="co-output-cfg-raw-code">
                    {{ row.rawValue }}
                  </code>
                </div>
              </div>
            </div>
          </template>
        </template>
      </section>

      <!-- Section 3: Collapsible Portable JSON Inspector -->
      <section v-if="configDetail.portableJson" class="co-output-cfg-raw-wrap">
        <div class="co-output-cfg-raw-bar">
          <button
            type="button"
            class="co-output-cfg-raw-toggle"
            data-testid="comfy-output-config-raw-toggle"
            @click="rawJsonExpanded = !rawJsonExpanded"
          >
            <PhCode :size="14" aria-hidden="true" />
            <span>{{
              rawJsonExpanded
                ? t("outputProvenance.hideRawJsonBtn")
                : t("outputProvenance.showRawJsonBtn")
            }}</span>
            <PhCaretUp v-if="rawJsonExpanded" :size="12" />
            <PhCaretDown v-else :size="12" />
          </button>
          <button
            v-if="rawJsonExpanded"
            type="button"
            class="co-output-cfg-copy-btn"
            data-testid="comfy-output-config-copy-json"
            @click="copyValue('__raw_json__', configDetail.portableJson)"
          >
            <PhCheck v-if="copiedKey === '__raw_json__'" :size="12" />
            <PhCopy v-else :size="12" />
            <span>{{
              copiedKey === "__raw_json__"
                ? t("common.copied")
                : t("outputProvenance.copyRawJsonBtn")
            }}</span>
          </button>
        </div>
        <pre
          v-if="rawJsonExpanded"
          class="co-output-cfg-raw-pre co-output-cfg-mono"
        >{{ configDetail.portableJson }}</pre>
      </section>
    </div>

    <template #footer>
      <div class="co-output-cfg-footer">
        <div class="co-output-cfg-footer-left">
          <AButton
            v-if="resolvedRunConfig"
            type="primary"
            :disabled="disableReuse || !configDetail.hasDetailedParams"
            data-testid="comfy-output-config-modal-reuse"
            @click="handleReuse"
          >
            <template #icon><PhArrowsClockwise :size="14" /></template>
            {{ t("outputProvenance.reuseConfigBtn") }}
          </AButton>
          <AButton
            v-if="resolvedRunConfig"
            data-testid="comfy-output-config-modal-export"
            @click="handleExport"
          >
            <template #icon><PhExport :size="14" /></template>
            {{ t("outputProvenance.exportConfigShort") }}
          </AButton>
          <AButton
            v-if="resolvedRunConfig"
            :disabled="disableSavePreset || !configDetail.hasDetailedParams"
            data-testid="comfy-output-config-modal-save-preset"
            @click="handleSavePreset"
          >
            <template #icon><PhBookmarkSimple :size="14" /></template>
            {{ t("outputProvenance.savePresetShort") }}
          </AButton>
        </div>
        <AButton @click="emit('close')">
          {{ t("common.close") }}
        </AButton>
      </div>
    </template>
  </AModal>
</template>

<style scoped>
.co-output-cfg-head {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.co-output-cfg-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 8px;
  background: color-mix(in srgb, var(--co-accent, #3b82f6) 14%, transparent);
  color: var(--co-accent, #3b82f6);
}

.co-output-cfg-head-title {
  font-size: 15px;
  font-weight: 650;
  color: var(--co-text);
}

.co-output-cfg-seq {
  margin-inline-end: 0;
  font-family: var(--co-font-mono);
  font-weight: 600;
}

.co-output-cfg-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
  padding: 4px 2px 2px;
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  .co-output-cfg-body {
    max-height: none;
    overflow: visible;
    padding: 4px 0 2px;
  }
}

.co-output-cfg-hero {
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-output-cfg-hero-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.co-output-cfg-hero-title {
  font-size: 14px;
  font-weight: 650;
  color: var(--co-text);
}

.co-output-cfg-wf-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-inline-end: 0;
  font-size: 11.5px;
}

.co-output-cfg-hero-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 12px;
  color: var(--co-secondary-text);
}

.co-output-cfg-meta-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.co-output-cfg-meta-item.is-cu {
  color: var(--co-warning-text);
}

.co-output-cfg-mono {
  font-family: var(--co-font-mono);
  font-variant-numeric: tabular-nums;
}

.co-output-cfg-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-output-cfg-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-output-cfg-section-title {
  margin: 0;
  font-size: 12.5px;
  font-weight: 650;
  color: var(--co-text);
}

.co-output-cfg-count-hint {
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-output-cfg-sub-title {
  margin: 6px 0 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--co-secondary-text);
}

.co-output-cfg-summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(180px, 100%), 1fr));
  gap: 8px;
}

.co-output-cfg-summary-card {
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.co-output-cfg-summary-card.is-engine {
  border-color: color-mix(in srgb, #38bdf8 40%, var(--co-border-secondary));
}

.co-output-cfg-summary-card.is-gpu {
  border-color: color-mix(in srgb, #22c55e 40%, var(--co-border-secondary));
}

.co-output-cfg-summary-card.is-refiner {
  border-color: color-mix(in srgb, #a855f7 40%, var(--co-border-secondary));
}

.co-output-cfg-k {
  font-size: 11px;
  color: var(--co-secondary-text);
}

.co-output-cfg-v {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-output-cfg-empty-notice {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 9px;
  border: 1px dashed var(--co-border);
  background: var(--co-subtle);
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--co-secondary-text);
}

.co-output-cfg-empty-notice svg {
  flex-shrink: 0;
  margin-top: 2px;
  color: var(--co-accent, #3b82f6);
}

.co-output-cfg-param-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

@media (max-width: 560px) {
  .co-output-cfg-param-grid {
    grid-template-columns: 1fr;
  }
}

.co-output-cfg-param-card {
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.co-output-cfg-param-card.is-wide {
  grid-column: 1 / -1;
}

.co-output-cfg-param-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.co-output-cfg-param-label {
  font-size: 11.5px;
  color: var(--co-secondary-text);
  font-weight: 500;
}

.co-output-cfg-param-val {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-output-cfg-raw-code {
  font-size: 11px;
  font-weight: 400;
  color: var(--co-muted);
  background: var(--co-subtle);
  padding: 1px 5px;
  border-radius: 4px;
}

.co-output-cfg-longtext {
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--co-text);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  max-height: 140px;
  overflow-y: auto;
  padding: 6px 8px;
  border-radius: 6px;
  background: var(--co-subtle);
}

.co-output-cfg-pose-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
  max-height: 220px;
  overflow-y: auto;
}

.co-output-cfg-pose-item {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 6px;
  padding: 5px 8px;
  border-radius: 6px;
  background: var(--co-subtle);
  font-size: 12px;
  line-height: 1.4;
}

.co-output-cfg-pose-idx {
  font-size: 11px;
  font-weight: 600;
  color: var(--co-secondary-text);
  margin-top: 1px;
}

.co-output-cfg-pose-kind,
.co-output-cfg-pose-view {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 16px;
}

.co-output-cfg-pose-text {
  flex: 1;
  min-width: min(140px, 100%);
  display: flex;
  flex-direction: column;
  gap: 2px;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-output-cfg-pose-note {
  font-size: 11px;
  color: var(--co-secondary-text);
}

.co-output-cfg-copy-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 6px;
  border-radius: 5px;
  border: 1px solid var(--co-border-secondary);
  background: transparent;
  color: var(--co-secondary-text);
  font-size: 11px;
  cursor: pointer;
  transition: border-color 0.14s ease, color 0.14s ease;
}

.co-output-cfg-copy-btn:hover {
  border-color: var(--co-accent, #3b82f6);
  color: var(--co-text);
}

.co-output-cfg-raw-wrap {
  border-top: 1px dashed var(--co-border-secondary);
  padding-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-output-cfg-raw-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-output-cfg-raw-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 0;
  border: none;
  background: transparent;
  color: var(--co-secondary-text);
  font-size: 12px;
  cursor: pointer;
}

.co-output-cfg-raw-toggle:hover {
  color: var(--co-text);
}

.co-output-cfg-raw-pre {
  margin: 0;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  color: var(--co-text);
  font-size: 11.5px;
  line-height: 1.5;
  max-height: 220px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
}

.co-output-cfg-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}

.co-output-cfg-footer-left {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
