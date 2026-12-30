<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { t, tb } from "./i18n";
import {
  Alert as AAlert,
  Button as AButton,
  Empty as AEmpty,
  Space as ASpace,
  Tag as ATag,
} from "ant-design-vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import ColabOneSkeleton from "./ColabOneSkeleton.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import {
  PhArrowSquareOut,
  PhCaretDown,
  PhCaretUp,
  PhCheck,
  PhDownloadSimple,
  PhInfo,
  PhPlay,
  PhPushPin,
  PhSlidersHorizontal,
  PhSparkle,
} from "@phosphor-icons/vue";
import RuntimeParamPresets from "./RuntimeParamPresets.vue";
import { colabOneOpenURL } from "./api";
import {
  recommendColabOneInferencePlan,
  scoreColabOneInferencePlanForVersionPicker,
  type ColabOneAdvisorModelInput,
} from "./colabOneEngineAdvisor";
import {
  describeColabOneRuntimeParams,
  evaluateColabOneTargetDiskFit,
  evaluateColabOneVramFit,
  formatColabOneFileSize,
  formatColabOneGb,
  hasLiveRuntimeGpu,
  planColabOneVersionOptions,
  resolveColabOneGpuTarget,
  type ColabOneFileDiskState,
  type ColabOneGpuTarget,
  type ColabOneGpuTargetId,
  type ColabOneHubCompanion,
  type ColabOneHubFile,
  type ColabOneVersionOption,
} from "./modelCompatibility";
import type {
  ColabOneEngineChoice,
  ColabOneKvCacheChoice,
  ColabOneSpeculativeChoice,
  RuntimeStatus,
} from "./types";

const props = defineProps<{
  repo: string;
  files: ColabOneHubFile[];
  companions?: ColabOneHubCompanion[];
  loading: boolean;
  error: string;
  actionError?: string;
  modality?: string;
  comfyOnly?: boolean;
  targetGpu: ColabOneGpuTarget;
  runtime?: RuntimeStatus;
  ready: boolean;
  disabled: boolean;
  installing: boolean;
  installingMode?: "load" | "download" | "save" | "";
  selectedFilename: string;
  preferredFilename?: string;
  contextLength: number;
  temperature: number;
  engine?: ColabOneEngineChoice;
  speculativeMode?: ColabOneSpeculativeChoice;
  kvCacheMode?: ColabOneKvCacheChoice;
  parallelSlots?: number;
  customName?: string;
  allowCustomName?: boolean;
  showSaveButton?: boolean;
  showUseLoaded?: boolean;
  loadedFilename?: string;
  savedTagForFile?: (filename: string) => string;
  fileDiskState?: (filename: string) => ColabOneFileDiskState | undefined;
  downloadDisabledReason?: string;
}>();

const emit = defineEmits<{
  "update:selectedFilename": [string];
  "update:contextLength": [number];
  "update:temperature": [number];
  "update:engine": [ColabOneEngineChoice];
  "update:speculativeMode": [ColabOneSpeculativeChoice];
  "update:kvCacheMode": [ColabOneKvCacheChoice];
  "update:parallelSlots": [number];
  "update:customName": [string];
  retry: [];
  install: [mode: "load" | "download" | "save"];
  useLoaded: [];
  switchGpu: [ColabOneGpuTargetId];
  goComfyui: [];
}>();

const showAllVersions = ref(false);
const showParams = ref(false);
const userManuallyPicked = ref(false);
const radioGroupRef = ref<HTMLElement | null>(null);

const PICKER_SKELETON_CARDS = [
  { titleW: 84, quantW: 62, fitW: 68, subW: "72%" },
  { titleW: 96, quantW: 54, fitW: 72, subW: "64%" },
  { titleW: 76, quantW: 58, fitW: 64, subW: "58%" },
] as const;

const isComfyOnly = computed(
  () =>
    !!props.comfyOnly ||
    props.modality === "image" ||
    props.modality === "video",
);

const savedFilenames = computed(() => {
  const set = new Set<string>();
  if (!props.savedTagForFile) return set;
  for (const f of props.files) {
    if (props.savedTagForFile(f.filename)) set.add(f.filename);
  }
  return set;
});

const fileDiskStates = computed(() => {
  const map = new Map<string, ColabOneFileDiskState>();
  if (!props.fileDiskState) return map;
  for (const f of props.files) {
    const st = props.fileDiskState(f.filename);
    if (st) map.set(f.filename, st);
  }
  return map;
});

function buildAdvisorInputForFile(
  file: ColabOneHubFile,
  ctxLength: number,
): ColabOneAdvisorModelInput {
  const isSafetensors =
    file.format === "safetensors" ||
    file.filename.toLowerCase().endsWith(".safetensors");
  return {
    name: props.repo.split("/").pop() || props.repo,
    repo: props.repo,
    filename: file.filename,
    format: isSafetensors ? "safetensors" : "gguf",
    size: file.size,
    shard_sizes: file.shard_sizes,
    context_length: ctxLength,
  };
}

const effectiveContextLength = computed(() =>
  props.ready ? props.contextLength : 8192,
);

const effectiveContextLabel = computed(() => {
  const ctx = effectiveContextLength.value;
  return ctx >= 1048576 ? "1M" : `${Math.round(ctx / 1024)}K`;
});

function formatCompanionItem(c: ColabOneHubCompanion): string {
  const fn = (c.filename || "").toLowerCase();
  let label = "";
  if (c.kind === "vision") {
    label = t("models.pickerCompanionKindVision");
  } else if (c.kind === "drafter") {
    const tag = fn.includes("dspark")
      ? "DSpark"
      : fn.includes("dflash")
        ? "DFlash"
        : fn.includes("eagle")
          ? "EAGLE"
          : fn.includes("mtp")
            ? "MTP"
            : "";
    label = tag
      ? `${t("models.pickerCompanionKindDrafter")} (${tag})`
      : t("models.pickerCompanionKindDrafter");
  } else if (c.kind === "lora") {
    label = t("models.pickerCompanionKindLora");
  } else if (c.kind === "table") {
    label = t("models.pickerCompanionKindTable");
  } else if (c.kind === "patch") {
    label = t("models.pickerCompanionKindPatch");
  } else if (c.kind === "imatrix") {
    label = t("models.pickerCompanionKindImatrix");
  } else if (c.kind === "tokenizer") {
    label = t("models.pickerCompanionKindTokenizer");
  } else {
    label = c.kind;
  }
  return c.count > 1 ? `${label} ×${c.count}` : label;
}

const companionSummaryText = computed(() => {
  const list = props.companions || [];
  if (!list.length) return "";
  const totalCount = list.reduce((sum, item) => sum + Math.max(1, item.count || 1), 0);
  const items = list.map(formatCompanionItem).join(" / ");
  return t("models.pickerCompanionsSummary", { count: totalCount, items });
});

const advisorByFile = computed(() => {
  const map = new Map<
    string,
    ReturnType<typeof recommendColabOneInferencePlan>
  >();
  if (isComfyOnly.value) return map;
  const effectiveCtx = effectiveContextLength.value;
  const gpu = props.targetGpu;
  const rt = gpu.id === "CURRENT" ? props.runtime : null;
  for (const file of props.files) {
    if (!file.supported) continue;
    map.set(
      file.filename,
      recommendColabOneInferencePlan(
        buildAdvisorInputForFile(file, effectiveCtx),
        gpu,
        rt,
        {
          context_length: effectiveCtx,
          engine: props.engine ?? "auto",
          speculative_mode: props.speculativeMode ?? "auto",
          kv_cache_mode: props.kvCacheMode ?? "auto",
          parallel_slots: props.parallelSlots ?? 0,
        },
      ),
    );
  }
  return map;
});

const plan = computed(() => {
  const effectiveCtx = effectiveContextLength.value;
  const gpu = props.targetGpu;
  const map = advisorByFile.value;
  return planColabOneVersionOptions(
    props.files,
    gpu,
    effectiveCtx,
    props.selectedFilename,
    savedFilenames.value,
    isComfyOnly.value,
    fileDiskStates.value,
    (file) => {
      if (!file.supported || file.size <= 0) return 0;
      return map.get(file.filename)?.memory.estimated_vram_mib ?? 0;
    },
    (file) => {
      if (!file.supported || file.size <= 0) return 0;
      const rec = map.get(file.filename);
      return rec ? scoreColabOneInferencePlanForVersionPicker(rec) : 0;
    },
    (file) => {
      if (!file.supported || file.size <= 0) return 0;
      return map.get(file.filename)?.memory.host_ple_mib ?? 0;
    },
  );
});

const visibleOptions = computed(() =>
  showAllVersions.value ? plan.value.all : plan.value.curated,
);

const selectedOption = computed<ColabOneVersionOption | undefined>(() =>
  plan.value.all.find((o) => o.file.filename === props.selectedFilename),
);

function buildAdvisorInputForOption(
  opt: ColabOneVersionOption,
): ColabOneAdvisorModelInput {
  return buildAdvisorInputForFile(
    opt.file,
    effectiveContextLength.value,
  );
}

const optionEngineByFile = advisorByFile;

const selectedAdvisorInput = computed<ColabOneAdvisorModelInput | null>(() => {
  if (!selectedOption.value || isComfyOnly.value) return null;
  return buildAdvisorInputForOption(selectedOption.value);
});

// Reset local state before auto-selecting when switching repositories
watch(
  () => props.repo,
  () => {
    showAllVersions.value = false;
    showParams.value = false;
    userManuallyPicked.value = false;
  },
);

// Auto-select recommended version on load or GPU change unless user manually picked a still-valid version
watch(
  () => [plan.value, isComfyOnly.value] as const,
  ([nextPlan, comfy]) => {
    if (comfy) {
      if (props.selectedFilename) emit("update:selectedFilename", "");
      return;
    }
    const current = nextPlan.all.find(
      (o) => o.file.filename === props.selectedFilename,
    );
    if (!current || current.disabled || !userManuallyPicked.value) {
      if (current?.disabled) userManuallyPicked.value = false;
      const preferredOpt = props.preferredFilename
        ? nextPlan.all.find(
            (o) => !o.disabled && o.file.filename === props.preferredFilename,
          )
        : undefined;
      const nextName =
        preferredOpt?.file.filename || nextPlan.recommendedFilename || "";
      if (nextName !== props.selectedFilename) {
        emit("update:selectedFilename", nextName);
      }
    }
  },
  { immediate: true },
);

const liveGpuTarget = computed(() =>
  hasLiveRuntimeGpu(props.runtime)
    ? resolveColabOneGpuTarget("CURRENT", props.runtime)
    : null,
);

const activeEvaluationGpu = computed(() =>
  props.ready && liveGpuTarget.value ? liveGpuTarget.value : props.targetGpu,
);

const activeSelectedAdvisor = computed(() => {
  const sel = selectedOption.value;
  if (!sel || !sel.file.supported || isComfyOnly.value) return null;
  const evalGpu = activeEvaluationGpu.value;
  if (evalGpu.id === props.targetGpu.id) {
    return advisorByFile.value.get(sel.file.filename) ?? null;
  }
  return recommendColabOneInferencePlan(
    buildAdvisorInputForOption(sel),
    evalGpu,
    evalGpu.id === "CURRENT" ? props.runtime : null,
    {
      context_length: effectiveContextLength.value,
      engine: props.engine ?? "auto",
      speculative_mode: props.speculativeMode ?? "auto",
      kv_cache_mode: props.kvCacheMode ?? "auto",
      parallel_slots: props.parallelSlots ?? 0,
    },
  );
});

const activeSelectedFit = computed(() => {
  if (!selectedOption.value) return null;
  if (props.ready && liveGpuTarget.value) {
    const rec = activeSelectedAdvisor.value;
    const estVramMib =
      rec && rec.memory.estimated_vram_mib > 0
        ? rec.memory.estimated_vram_mib
        : selectedOption.value.fit.estimatedVramMib;
    const hostTableGb =
      rec && rec.memory.host_ple_mib > 0 ? rec.memory.host_ple_mib / 1024 : 0;
    return evaluateColabOneVramFit(
      estVramMib,
      liveGpuTarget.value,
      isComfyOnly.value,
      hostTableGb,
    );
  }
  return selectedOption.value.fit;
});

const hybridNotice = computed<{
  type: "info" | "warning";
  message: string;
} | null>(() => {
  const fit = activeSelectedFit.value;
  const gpu = activeEvaluationGpu.value;
  if (!fit || !fit.requiresHybrid || gpu.vramMib <= 0) return null;
  if (fit.status === "hybrid") {
    return {
      type: "info",
      message:
        fit.overflowGb > 0
          ? t("models.pickerHybridAlert", {
              gpu: gpu.shortLabel,
              overflow: formatColabOneGb(fit.overflowGb),
            })
          : t("models.pickerHybridNearLimitAlert", {
              gpu: gpu.shortLabel,
            }),
    };
  }
  const selRec = activeSelectedAdvisor.value;
  const selHostTableGb =
    selRec && selRec.memory.host_ple_mib > 0 ? selRec.memory.host_ple_mib / 1024 : 0;
  return {
    type: "warning",
    message: t("models.pickerHeavyHybridAlert", {
      gb: formatColabOneGb(fit.estimatedVramGb + selHostTableGb),
      gpu: gpu.shortLabel,
      minGpu: fit.minGpu.label,
    }),
  };
});

const activeSelectedDiskFit = computed(() => {
  if (!selectedOption.value) return null;
  if (props.ready && liveGpuTarget.value) {
    return evaluateColabOneTargetDiskFit(
      selectedOption.value.file.size,
      liveGpuTarget.value,
      fileDiskStates.value.get(selectedOption.value.file.filename),
    );
  }
  return selectedOption.value.disk;
});

const diskNotice = computed<{
  type: "error" | "warning";
  message: string;
} | null>(() => {
  const disk = activeSelectedDiskFit.value;
  if (!disk || !disk.detail) return null;
  if (disk.insufficient) {
    return { type: "error", message: disk.detail };
  }
  if (disk.status === "tight") {
    return { type: "warning", message: disk.detail };
  }
  return null;
});

const paramSummary = computed(() =>
  describeColabOneRuntimeParams(props.contextLength, props.temperature),
);

const effectiveLoadDisabledReason = computed(() => {
  if (!selectedOption.value) return t("models.pickerSelectVersionHint");
  if (selectedOption.value.disabled) {
    return (
      tb(selectedOption.value.disabledReason) || t("models.pickerUnavailable")
    );
  }
  if (props.downloadDisabledReason) return props.downloadDisabledReason;
  if (props.disabled) return t("models.disabledWaitTask");
  return "";
});

const effectiveSaveDisabledReason = computed(() => {
  if (!selectedOption.value) return t("models.pickerSelectVersionHint");
  if (selectedOption.value.disabled) {
    return (
      tb(selectedOption.value.disabledReason) || t("models.pickerUnavailable")
    );
  }
  return "";
});

const canDownloadOrLoad = computed(
  () =>
    props.ready &&
    !props.disabled &&
    !props.installing &&
    !!selectedOption.value &&
    !selectedOption.value.disabled,
);

const canSave = computed(
  () =>
    !props.installing &&
    !!selectedOption.value &&
    !selectedOption.value.disabled,
);

const isLoadSubmitting = computed(
  () =>
    props.installing &&
    (!props.installingMode || props.installingMode === "load"),
);

const isDownloadSubmitting = computed(
  () => props.installing && props.installingMode === "download",
);

const isSaveSubmitting = computed(
  () =>
    props.installing &&
    (props.installingMode
      ? props.installingMode === "save"
      : !props.ready),
);

const canUseLoaded = computed(
  () =>
    props.showUseLoaded &&
    (!props.loadedFilename || props.selectedFilename === props.loadedFilename) &&
    props.contextLength === (props.runtime?.active_options?.context_length || 8192) &&
    props.temperature === (props.runtime?.active_options?.temperature ?? 0.7) &&
    (!props.engine ||
      props.engine === (props.runtime?.active_options?.engine || "auto")) &&
    (!props.speculativeMode ||
      props.speculativeMode ===
        (props.runtime?.active_options?.speculative_mode || "auto")) &&
    (!props.kvCacheMode ||
      props.kvCacheMode ===
        (props.runtime?.active_options?.kv_cache_mode || "auto")) &&
    (props.parallelSlots === undefined ||
      props.parallelSlots ===
        (props.runtime?.active_options?.parallel_slots ?? 0)),
);

const enabledVisibleOptions = computed(() =>
  visibleOptions.value.filter((o) => !o.disabled),
);

const tabbableFilename = computed(() => {
  const enabled = enabledVisibleOptions.value;
  if (!enabled.length) return "";
  if (enabled.some((o) => o.file.filename === props.selectedFilename)) {
    return props.selectedFilename;
  }
  return enabled[0]!.file.filename;
});

function selectOption(opt: ColabOneVersionOption) {
  if (opt.disabled || isComfyOnly.value) return;
  userManuallyPicked.value = true;
  emit("update:selectedFilename", opt.file.filename);
}

function focusRadioOption(filename: string) {
  const root = radioGroupRef.value;
  if (!root) return;
  const buttons = root.querySelectorAll<HTMLButtonElement>('[role="radio"]');
  for (const btn of buttons) {
    if (btn.dataset.coFilename === filename) {
      btn.focus();
      return;
    }
  }
}

function onRadioKeydown(event: KeyboardEvent, currentOpt: ColabOneVersionOption) {
  const enabled = enabledVisibleOptions.value;
  if (!enabled.length) return;
  let nextIdx = -1;
  const curIdx = enabled.findIndex(
    (o) => o.file.filename === currentOpt.file.filename,
  );
  if (event.key === "ArrowDown" || event.key === "ArrowRight") {
    nextIdx = curIdx >= 0 ? (curIdx + 1) % enabled.length : 0;
  } else if (event.key === "ArrowUp" || event.key === "ArrowLeft") {
    nextIdx =
      curIdx >= 0
        ? (curIdx - 1 + enabled.length) % enabled.length
        : enabled.length - 1;
  } else if (event.key === "Home") {
    nextIdx = 0;
  } else if (event.key === "End") {
    nextIdx = enabled.length - 1;
  } else {
    return;
  }
  const target = enabled[nextIdx];
  if (!target) return;
  event.preventDefault();
  selectOption(target);
  void nextTick(() => focusRadioOption(target.file.filename));
}

function fitTagColor(opt: ColabOneVersionOption): string {
  if (!opt.file.supported) return "default";
  if (opt.fit.status === "comfortable") return "success";
  if (opt.fit.status === "tight") return "warning";
  if (opt.fit.status === "hybrid" || opt.fit.status === "heavy_hybrid") {
    return "default";
  }
  return "blue";
}

function diskTagColor(opt: ColabOneVersionOption): string {
  if (opt.disk.insufficient) return "error";
  if (opt.disk.status === "tight") {
    return "warning";
  }
  return "default";
}

function savedTag(filename: string): string {
  return props.savedTagForFile ? props.savedTagForFile(filename) : "";
}

function buildRepoHomeURL(repo: string): string {
  const encodedPath = String(repo || "")
    .trim()
    .split("/")
    .filter((segment) => segment.length > 0)
    .map((segment) => encodeURIComponent(segment))
    .join("/");
  return encodedPath
    ? `https://huggingface.co/${encodedPath}`
    : "https://huggingface.co/";
}

async function openRepoHome() {
  try {
    await colabOneOpenURL(buildRepoHomeURL(props.repo));
  } catch (err) {
    console.warn("[ColabOne] Failed to open repository URL:", err);
  }
}
</script>

<template>
  <div class="co-version-picker" :aria-label="t('models.pickerAria')">
    <div
      v-if="loading"
      class="co-vp-skeleton"
      role="status"
      aria-busy="true"
    >
      <span class="co-sr-only">{{ t("models.pickerLoading") }}</span>
      <div class="co-vp-header-bar">
        <ColabOneSkeleton :width="180" :height="13" variant="text" tone="subtle" />
        <ColabOneSkeleton :width="68" :height="13" variant="text" tone="subtle" :delay="60" />
      </div>
      <div class="co-version-grid">
        <div
          v-for="(card, idx) in PICKER_SKELETON_CARDS"
          :key="idx"
          class="co-version-card co-version-card-skeleton"
        >
          <div class="co-vc-top">
            <ColabOneSkeleton
              :width="16"
              :height="16"
              variant="circle"
              tone="subtle"
              :delay="idx * 70"
            />
            <ColabOneSkeleton
              :width="card.titleW"
              :height="14"
              variant="text"
              :delay="idx * 70 + 30"
            />
            <ColabOneSkeleton
              :width="card.quantW"
              :height="18"
              variant="tag"
              :delay="idx * 70 + 60"
            />
            <ColabOneSkeleton
              :width="card.fitW"
              :height="18"
              variant="tag"
              tone="subtle"
              :delay="idx * 70 + 90"
            />
          </div>
          <div class="co-vc-metrics">
            <ColabOneSkeleton
              :width="card.subW"
              :height="12"
              variant="text"
              tone="subtle"
              :delay="idx * 70 + 110"
            />
          </div>
        </div>
      </div>
    </div>

    <AAlert
      v-else-if="error"
      type="error"
      show-icon
      :message="tb(error)"
      role="alert"
    >
      <template #action>
        <AButton size="small" @click="emit('retry')">{{ t("common.retry") }}</AButton>
      </template>
    </AAlert>

    <template v-else-if="isComfyOnly">
      <AAlert
        type="warning"
        show-icon
        :message="
          modality === 'video'
            ? t('models.pickerComfyVideoTitle')
            : t('models.pickerComfyImageTitle')
        "
        :description="t('models.pickerComfyDesc')"
        class="co-vp-comfy-alert"
      />

      <div class="co-vp-comfy-actions">
        <AButton type="primary" size="small" @click="emit('goComfyui')">
          <template #icon><ColabOneBrandIcon name="comfyui" :size="14" /></template>
          {{ t("models.pickerGoComfyWorkspace") }}
        </AButton>
        <AButton
          type="link"
          size="small"
          class="co-inline-link"
          @click="openRepoHome"
        >
          <ColabOneBrandIcon name="huggingface" :size="13" />
          {{ t("models.pickerRepoHome") }}
          <PhArrowSquareOut :size="12" />
        </AButton>
      </div>

      <div v-if="plan.totalCount > 0" class="co-vp-readonly-block">
        <div class="co-vp-header-bar">
          <span class="co-vp-header-meta">
            {{
              t("models.pickerComfyFileCount", {
                count: plan.totalCount,
                gpu: targetGpu.shortLabel,
              })
            }}
          </span>
        </div>
        <div class="co-version-grid">
          <div
            v-for="opt in visibleOptions"
            :key="opt.file.filename"
            class="co-version-card is-readonly"
            :class="{ 'is-hybrid': opt.fit.requiresHybrid }"
          >
            <div class="co-vc-top">
              <strong class="co-vc-title">{{ opt.quant.title }}</strong>
              <ATag color="blue" :bordered="false" class="co-vc-quant">
                {{ opt.quant.code }}
              </ATag>
              <ATag
                :color="fitTagColor(opt)"
                :bordered="false"
                class="co-vc-fit-tag"
              >
                {{ opt.fit.label }}
              </ATag>
              <ATag
                v-if="opt.file.supported && opt.disk.label"
                :color="diskTagColor(opt)"
                :bordered="false"
                class="co-vc-disk-tag"
              >
                {{ opt.disk.label }}
              </ATag>
            </div>
            <div class="co-vc-metrics co-tabular">
              <span
                class="co-vc-disk"
                :class="{
                  'is-disk-danger': opt.disk.insufficient,
                  'is-disk-warn': opt.disk.status === 'tight',
                }"
              >
                {{ t("models.pickerDiskLabel") }}
                <strong>{{ formatColabOneFileSize(opt.file.size) }}</strong><template v-if="opt.disk.status === 'cached'">{{ t("models.pickerDiskCachedInline") }}</template><template
                  v-else-if="
                    opt.file.size > 0 &&
                    (targetGpu.diskFreeGb > 0 || targetGpu.isLiveDisk)
                  "
                >{{ " " }}{{
                    targetGpu.isLiveDisk
                      ? t("models.pickerDiskAvailLive", {
                          avail: formatColabOneGb(targetGpu.diskFreeGb),
                        })
                      : t("models.pickerDiskAvailApprox", {
                          avail: formatColabOneGb(targetGpu.diskFreeGb),
                        })
                  }}</template>
              </span>
              <span class="co-sep-dot">·</span>
              <span>
                {{ t("models.pickerEstVramLabel") }} {{
                  t("common.approxSize", {
                    size: formatColabOneGb(opt.fit.estimatedVramGb),
                  })
                }}<template v-if="targetGpu.vramGb > 0">
                  / {{ targetGpu.vramGb }} GB</template
                >
              </span>
              <span class="co-sep-dot">·</span>
              <span>
                {{
                  opt.file.shards > 1
                    ? t("models.pickerShards", { count: opt.file.shards })
                    : t("models.pickerSingleFile")
                }}
              </span>
            </div>
            <div class="co-vc-file" :title="opt.file.filename">
              {{ opt.file.filename }}
            </div>
          </div>
        </div>
        <AButton
          v-if="plan.hasHidden"
          type="link"
          size="small"
          class="co-vp-expand-btn"
          @click="showAllVersions = !showAllVersions"
        >
          <PhCaretUp v-if="showAllVersions" :size="13" />
          <PhCaretDown v-else :size="13" />
          <span>
            {{
              showAllVersions
                ? t("models.pickerCollapseFiles")
                : t("models.pickerExpandAllFiles", { count: plan.totalCount })
            }}
          </span>
        </AButton>
      </div>
    </template>

    <template v-else-if="plan.totalCount > 0">
      <div class="co-vp-header-bar">
        <div class="co-vp-header-meta">
          <span>{{
            plan.totalCount === 1
              ? t("models.pickerTotalVersionsSingle", { count: plan.totalCount })
              : t("models.pickerTotalVersions", { count: plan.totalCount })
          }}</span>
          <span class="co-sep-dot">·</span>
          <span>
            {{ t("models.pickerEvalBy", { gpu: targetGpu.shortLabel }) }}
          </span>
          <template
            v-if="
              targetGpu.vramMib > 0 &&
              (plan.fullVramCount > 0 ||
                plan.hybridCount > 0 ||
                plan.diskExceedsVmCount > 0)
            "
          >
            <span class="co-sep-dot">·</span>
            <span class="co-vp-fit-summary">
              <span
                v-if="plan.fullVramCount > 0"
                class="co-vp-fit-ok"
              >
                {{ t("models.pickerFullVramCount", { count: plan.fullVramCount }) }}
              </span>
              <template v-if="plan.fullVramCount > 0 && plan.hybridCount > 0">
                <span>/</span>
              </template>
              <span
                v-if="plan.hybridCount > 0"
                class="co-vp-fit-hybrid"
              >
                {{ t("models.pickerHybridCount", { count: plan.hybridCount }) }}
              </span>
              <template
                v-if="
                  (plan.fullVramCount > 0 || plan.hybridCount > 0) &&
                  plan.diskExceedsVmCount > 0
                "
              >
                <span>/</span>
              </template>
              <span
                v-if="plan.diskExceedsVmCount > 0"
                class="co-vp-fit-disk-warn"
              >
                {{
                  t("models.pickerDiskExceedsCount", {
                    count: plan.diskExceedsVmCount,
                  })
                }}
              </span>
            </span>
          </template>
        </div>

        <AButton
          type="link"
          size="small"
          class="co-inline-link"
          :aria-label="t('models.pickerRepoHomeAria', { repo })"
          @click="openRepoHome"
        >
          <ColabOneBrandIcon name="huggingface" :size="13" />
          {{ t("models.pickerRepoHomeShort") }}
          <PhArrowSquareOut :size="12" />
        </AButton>
      </div>

      <div
        v-if="companionSummaryText"
        class="co-vp-companions-hint"
        role="note"
      >
        <PhInfo :size="13" class="co-vp-info-icon" />
        <span>{{ companionSummaryText }}</span>
      </div>

      <!-- Warning banner when all versions exceed target GPU disk capacity -->
      <div
        v-if="
          plan.diskFittingCount === 0 &&
          plan.diskExceedsVmCount > 0 &&
          (targetGpu.diskFreeGb > 0 || targetGpu.isLiveDisk)
        "
        class="co-vp-hybrid-banner co-vp-disk-banner"
        role="status"
      >
        <div class="co-vp-hybrid-banner-text">
          <PhInfo :size="15" class="co-vp-info-icon is-warn" />
          <span>
            {{
              t("models.pickerAllDiskOverflowNotice", {
                gpu: targetGpu.label,
                avail: formatColabOneGb(targetGpu.diskFreeGb),
              })
            }}
          </span>
        </div>
        <ASpace v-if="plan.suggestedDiskGpuId" :size="6" wrap>
          <AButton
            size="small"
            @click="emit('switchGpu', plan.suggestedDiskGpuId)"
          >
            {{
              t("models.pickerSwitchLargerDisk", {
                gpu: plan.suggestedDiskGpuLabel,
                avail: formatColabOneGb(plan.suggestedDiskAvailGb),
              })
            }}
          </AButton>
        </ASpace>
      </div>

      <!-- Helpful tip when all versions exceed pure VRAM but are runnable via hybrid GPU+RAM offload -->
      <div
        v-else-if="
          plan.fullVramCount === 0 &&
          plan.hybridCount > 0 &&
          targetGpu.vramMib > 0
        "
        class="co-vp-hybrid-banner"
        role="status"
      >
        <div class="co-vp-hybrid-banner-text">
          <PhInfo :size="15" class="co-vp-info-icon" />
          <span>
            {{ t("models.pickerAllHybridNotice", { gpu: targetGpu.label }) }}
          </span>
        </div>
        <ASpace v-if="plan.suggestedGpuId" :size="6" wrap>
          <AButton
            size="small"
            @click="emit('switchGpu', plan.suggestedGpuId)"
          >
            {{
              t("models.pickerSwitchFullVram", { gpu: plan.suggestedGpuLabel })
            }}
          </AButton>
        </ASpace>
      </div>

      <!-- Beginner-Friendly Curated / Full Version Cards -->
      <div
        ref="radioGroupRef"
        class="co-version-grid co-sk-reveal"
        role="radiogroup"
        :aria-label="t('models.pickerQuantListAria')"
      >
        <button
          v-for="opt in visibleOptions"
          :key="opt.file.filename"
          type="button"
          role="radio"
          :data-co-filename="opt.file.filename"
          class="co-version-card"
          :class="{
            'is-selected': selectedFilename === opt.file.filename,
            'is-recommended': opt.recommended,
            'is-tight': opt.fit.status === 'tight' && !opt.disabled,
            'is-hybrid':
              opt.fit.status === 'hybrid' &&
              !opt.disabled &&
              selectedFilename !== opt.file.filename,
            'is-heavy-hybrid':
              opt.fit.status === 'heavy_hybrid' &&
              !opt.disabled &&
              selectedFilename !== opt.file.filename,
            'is-disk-overflow':
              opt.disk.exceedsVm &&
              !opt.disabled &&
              selectedFilename !== opt.file.filename,
            'is-disabled': opt.disabled,
          }"
          :disabled="opt.disabled"
          :tabindex="
            opt.disabled
              ? -1
              : opt.file.filename === tabbableFilename
                ? 0
                : -1
          "
          :aria-checked="selectedFilename === opt.file.filename"
          :aria-disabled="opt.disabled"
          @click="selectOption(opt)"
          @keydown="onRadioKeydown($event, opt)"
        >
          <div class="co-vc-top">
            <span
              class="co-vc-radio"
              :class="{
                checked: selectedFilename === opt.file.filename,
                disabled: opt.disabled,
              }"
              aria-hidden="true"
            >
              <PhCheck
                v-if="selectedFilename === opt.file.filename"
                :size="10"
                weight="bold"
              />
            </span>

            <strong class="co-vc-title">{{ opt.quant.title }}</strong>

            <ATag color="blue" :bordered="false" class="co-vc-quant">
              {{ opt.quant.code }}
            </ATag>

            <ATag
              v-if="opt.quant.tableLabel"
              color="geekblue"
              :bordered="false"
              class="co-vc-quant"
            >
              {{ opt.quant.tableLabel }}
            </ATag>

            <ATag
              v-if="
                opt.file.format === 'safetensors' ||
                opt.file.filename.toLowerCase().endsWith('.safetensors')
              "
              color="cyan"
              :bordered="false"
              class="co-vc-quant"
            >
              {{ t("models.pickerFormatSafetensors") }}
            </ATag>

            <ATag
              v-if="optionEngineByFile.get(opt.file.filename)?.estimated_tps"
              :color="
                optionEngineByFile.get(opt.file.filename)!.effective_engine === 'seppia'
                  ? 'magenta'
                  : optionEngineByFile.get(opt.file.filename)!.effective_engine === 'strata'
                    ? 'green'
                    : optionEngineByFile.get(opt.file.filename)!.effective_engine === 'sglang'
                      ? 'purple'
                      : 'default'
              "
              :bordered="false"
              class="co-vc-fit-tag"
            >
              {{
                t("models.pickerRecommendedEngineTag", {
                  engine: optionEngineByFile.get(opt.file.filename)!.engine_label,
                  tps: optionEngineByFile.get(opt.file.filename)!.estimated_tps,
                })
              }}
            </ATag>

            <ATag
              v-if="opt.recommended"
              color="processing"
              :bordered="false"
              class="co-vc-rec-tag"
            >
              <PhSparkle :size="10" weight="fill" />
              <span>{{ t("common.recommended") }}</span>
            </ATag>

            <ATag
              :color="fitTagColor(opt)"
              :bordered="false"
              class="co-vc-fit-tag"
            >
              {{
                opt.file.supported
                  ? opt.fit.label
                  : t("models.pickerUnavailable")
              }}
            </ATag>

            <ATag
              v-if="opt.file.supported && opt.disk.label"
              :color="diskTagColor(opt)"
              :bordered="false"
              class="co-vc-disk-tag"
            >
              {{ opt.disk.label }}
            </ATag>

            <ATag
              v-if="savedTag(opt.file.filename)"
              color="cyan"
              :bordered="false"
              class="co-vc-saved-tag"
            >
              {{ savedTag(opt.file.filename) }}
            </ATag>
          </div>

          <div class="co-vc-metrics co-tabular">
            <span
              class="co-vc-size co-vc-disk"
              :class="{
                'is-disk-danger': opt.disk.insufficient,
                'is-disk-warn': opt.disk.status === 'tight',
              }"
            >
              {{ t("models.pickerDiskLabel") }}
              <strong>{{ formatColabOneFileSize(opt.file.size) }}</strong><template v-if="opt.disk.status === 'cached'">{{ t("models.pickerDiskCachedInline") }}</template><template
                v-else-if="
                  opt.file.size > 0 &&
                  (targetGpu.diskFreeGb > 0 || targetGpu.isLiveDisk)
                "
              >{{ " " }}{{
                  targetGpu.isLiveDisk
                    ? t("models.pickerDiskAvailLive", {
                        avail: formatColabOneGb(targetGpu.diskFreeGb),
                      })
                    : t("models.pickerDiskAvailApprox", {
                        avail: formatColabOneGb(targetGpu.diskFreeGb),
                      })
                }}</template>
            </span>
            <span class="co-sep-dot">·</span>
            <span class="co-vc-vram">
              {{ t("models.pickerEstVramLabel") }}
              <strong>{{
                t("common.approxSize", {
                  size: formatColabOneGb(opt.fit.estimatedVramGb),
                })
              }}</strong>
              <template v-if="targetGpu.vramGb > 0">
                / {{ targetGpu.vramGb }} GB
                <template v-if="opt.fit.requiresHybrid">
                  {{
                    opt.fit.overflowGb > 0
                      ? t("models.pickerOverflowToRamInline", {
                          overflow: formatColabOneGb(opt.fit.overflowGb),
                        })
                      : t("models.pickerNearLimitToRamInline")
                  }}
                </template>
              </template>
              <template v-if="effectiveContextLength > 8192">
                {{ " " }}{{ t("models.pickerCtxInline", { ctx: effectiveContextLabel }) }}
              </template>
              <template
                v-if="
                  (optionEngineByFile.get(opt.file.filename)?.memory.host_ple_mib || 0) > 0
                "
              >{{ " " }}{{
                  t(
                    optionEngineByFile.get(opt.file.filename)?.model_profile.table_kind === "engram"
                      ? "models.pickerHostEngramInline"
                      : "models.pickerHostPleInline",
                    {
                      gb: formatColabOneGb(
                        optionEngineByFile.get(opt.file.filename)!.memory.host_ple_mib / 1024,
                      ),
                    },
                  )
                }}</template>
            </span>
            <span class="co-sep-dot">·</span>
            <span>
              {{
                opt.file.shards > 1
                  ? t("models.pickerShardsTotal", { count: opt.file.shards })
                  : t("models.pickerSingleFile")
              }}
            </span>
          </div>

          <div class="co-vc-bottom">
            <span
              class="co-vc-desc"
              :class="{
                'is-danger': opt.disk.insufficient && !opt.disabled,
                'is-warn':
                  (opt.fit.status === 'tight' ||
                    opt.fit.status === 'heavy_hybrid') &&
                  !opt.disabled &&
                  !opt.disk.insufficient,
                'is-hybrid-note':
                  opt.fit.status === 'hybrid' &&
                  !opt.disk.insufficient &&
                  !opt.disabled,
                'is-disabled-reason': opt.disabled,
              }"
            >
              {{
                opt.disabled
                  ? tb(opt.disabledReason)
                  : opt.disk.insufficient
                    ? opt.disk.detail
                    : opt.fit.requiresHybrid
                      ? opt.fit.detail
                      : opt.fit.status === "tight"
                        ? t("models.pickerTightSuffix", { desc: opt.quant.desc })
                        : opt.quant.desc
              }}
            </span>
            <span class="co-vc-file" :title="opt.file.filename">
              {{ opt.file.filename }}
            </span>
          </div>
        </button>
      </div>

      <!-- Expand/Collapse All Versions Toggle -->
      <div v-if="plan.hasHidden" class="co-vp-expand-row">
        <AButton
          type="link"
          size="small"
          class="co-vp-expand-btn"
          @click="showAllVersions = !showAllVersions"
        >
          <PhCaretUp v-if="showAllVersions" :size="13" />
          <PhCaretDown v-else :size="13" />
          <span>
            {{
              showAllVersions
                ? t("models.pickerCollapseCurated", {
                    count: plan.curated.length,
                  })
                : plan.hiddenHybridCount
                  ? t("models.pickerExpandVersionsHybrid", {
                      count: plan.totalCount,
                      hidden: plan.hiddenHybridCount,
                    })
                  : t("models.pickerExpandVersions", {
                      count: plan.totalCount,
                    })
            }}
          </span>
        </AButton>
      </div>

      <!-- Selected Summary + Load-Time Parameter Preset Toggle (only shown when GPU ready) -->
      <div v-if="selectedOption" class="co-hub-download-summary co-vp-summary">
        <div class="co-summary-meta">
          <ATag color="blue" :bordered="false">
            {{ selectedOption.quant.code }}
          </ATag>
          <ATag
            v-if="selectedOption.quant.tableLabel"
            color="geekblue"
            :bordered="false"
          >
            {{ selectedOption.quant.tableLabel }}
          </ATag>
          <span
            class="co-tabular"
            :class="{
              'is-disk-danger': !!activeSelectedDiskFit?.insufficient,
              'is-disk-warn': activeSelectedDiskFit?.status === 'tight',
            }"
          >
            {{ t("models.pickerDiskLabel") }}
            <strong>{{
              formatColabOneFileSize(selectedOption.file.size)
            }}</strong><template v-if="activeSelectedDiskFit?.status === 'cached'">{{ t("models.pickerDiskCachedInline") }}</template><template
              v-else-if="
                selectedOption.file.size > 0 &&
                (activeEvaluationGpu.diskFreeGb > 0 ||
                  activeEvaluationGpu.isLiveDisk)
              "
            >{{ " " }}{{
                activeEvaluationGpu.isLiveDisk
                  ? t("models.pickerDiskAvailLive", {
                      avail: formatColabOneGb(activeEvaluationGpu.diskFreeGb),
                    })
                  : t("models.pickerDiskAvailApprox", {
                      avail: formatColabOneGb(activeEvaluationGpu.diskFreeGb),
                    })
              }}</template>
          </span>
          <span class="co-sep-dot">·</span>
          <span>
            {{
              selectedOption.file.shards > 1
                ? t("models.pickerFilesTotal", {
                    count: selectedOption.file.shards,
                  })
                : t("models.pickerSingleFileTotal")
            }}
          </span>
          <span class="co-sep-dot">·</span>
          <span class="co-tabular">
            {{
              t("models.estimatedVram", {
                gb: formatColabOneGb(
                  (activeSelectedFit ?? selectedOption.fit).estimatedVramGb,
                ),
              })
            }}<template v-if="effectiveContextLength > 8192">{{ " " }}{{
                t("models.pickerCtxInline", { ctx: effectiveContextLabel })
              }}</template><template
              v-if="(activeSelectedAdvisor?.memory.host_ple_mib || 0) > 0"
            >{{ " " }}{{
                t(
                  activeSelectedAdvisor?.model_profile.table_kind === "engram"
                    ? "models.pickerHostEngramInline"
                    : "models.pickerHostPleInline",
                  {
                    gb: formatColabOneGb(
                      activeSelectedAdvisor!.memory.host_ple_mib / 1024,
                    ),
                  },
                )
              }}</template>
          </span>
          <ATag
            v-if="savedTag(selectedOption.file.filename)"
            color="cyan"
            :bordered="false"
          >
            {{ savedTag(selectedOption.file.filename) }}
          </ATag>
        </div>

        <AButton
          v-if="ready"
          type="link"
          size="small"
          class="co-inline-link co-advanced-toggle"
          @click="showParams = !showParams"
        >
          <PhSlidersHorizontal :size="13" />
          <span>
            {{
              showParams
                ? t("models.pickerCollapseParams")
                : t("models.pickerLoadPreset", {
                    title: paramSummary.presetTitle,
                  })
            }}
          </span>
        </AButton>
      </div>

      <!-- Load-Time Runtime Parameters (ONLY when GPU is ready, collapsed to recommended preset by default) -->
      <div
        v-if="ready && showParams && selectedOption"
        class="co-vp-param-drawer"
      >
        <RuntimeParamPresets
          :context-length="contextLength"
          :temperature="temperature"
          :model-bytes="selectedOption.file.size"
          :target-gpu="liveGpuTarget || targetGpu"
          :runtime="runtime"
          :model-input="selectedAdvisorInput"
          :engine="engine ?? 'auto'"
          :speculative-mode="speculativeMode ?? 'auto'"
          :kv-cache-mode="kvCacheMode ?? 'auto'"
          :parallel-slots="parallelSlots ?? 0"
          :custom-name="customName"
          :custom-name-placeholder="repo.split('/').pop()"
          :allow-custom-name="allowCustomName"
          @update:context-length="(v) => emit('update:contextLength', v)"
          @update:temperature="(v) => emit('update:temperature', v)"
          @update:engine="(v) => emit('update:engine', v)"
          @update:speculative-mode="(v) => emit('update:speculativeMode', v)"
          @update:kv-cache-mode="(v) => emit('update:kvCacheMode', v)"
          @update:parallel-slots="(v) => emit('update:parallelSlots', v)"
          @update:custom-name="(v) => emit('update:customName', v)"
        />
      </div>

      <!-- Clear hybrid-offload notice (never blocks selection or loading!) -->
      <AAlert
        v-if="hybridNotice"
        :type="hybridNotice.type"
        show-icon
        :message="hybridNotice.message"
        class="co-vp-live-warn"
      />

      <!-- Remote disk capacity notice -->
      <AAlert
        v-if="diskNotice"
        :type="diskNotice.type"
        show-icon
        :message="diskNotice.message"
        class="co-vp-disk-warn"
      />

      <!-- Action error (keeps loaded version cards visible so user can retry or switch versions) -->
      <AAlert
        v-if="actionError"
        type="error"
        show-icon
        :message="tb(actionError)"
        role="alert"
        class="co-vp-action-error"
      />

      <!-- Action Buttons -->
      <ASpace wrap :size="8" class="co-hub-install-actions">
        <template v-if="ready">
          <ColabOneTooltip :title="effectiveLoadDisabledReason">
            <AButton
              type="primary"
              size="small"
              :loading="isLoadSubmitting"
              :disabled="!canDownloadOrLoad"
              @click="emit('install', 'load')"
            >
              <template #icon><PhPlay :size="13" weight="fill" /></template>
              {{
                isLoadSubmitting
                  ? t("common.submitting")
                  : t("models.downloadAndLoad")
              }}
            </AButton>
          </ColabOneTooltip>
          <ColabOneTooltip :title="effectiveLoadDisabledReason">
            <AButton
              size="small"
              :loading="isDownloadSubmitting"
              :disabled="!canDownloadOrLoad"
              @click="emit('install', 'download')"
            >
              <template #icon><PhDownloadSimple :size="14" /></template>
              {{ t("models.downloadOnly") }}
            </AButton>
          </ColabOneTooltip>
          <ColabOneTooltip
            v-if="showSaveButton"
            :title="effectiveSaveDisabledReason"
          >
            <AButton
              size="small"
              :loading="isSaveSubmitting"
              :disabled="!canSave"
              @click="emit('install', 'save')"
            >
              <template #icon><PhPushPin :size="14" /></template>
              {{ t("models.addToMine") }}
            </AButton>
          </ColabOneTooltip>
          <AButton
            v-if="canUseLoaded"
            type="primary"
            ghost
            size="small"
            @click="emit('useLoaded')"
          >
            <template #icon><PhCheck :size="13" /></template>
            {{ t("models.useThisModel") }}
          </AButton>
        </template>
        <template v-else>
          <template v-if="showSaveButton">
            <ColabOneTooltip :title="effectiveSaveDisabledReason">
              <AButton
                type="primary"
                size="small"
                :loading="isSaveSubmitting"
                :disabled="!canSave"
                @click="emit('install', 'save')"
              >
                <template #icon><PhPushPin :size="14" /></template>
                {{ t("models.addToMine") }}
              </AButton>
            </ColabOneTooltip>
          </template>
          <template v-else>
            <ColabOneTooltip
              :title="
                effectiveLoadDisabledReason || t('models.disabledStartGpu')
              "
            >
              <AButton
                type="primary"
                size="small"
                :loading="isLoadSubmitting"
                :disabled="true"
                @click="emit('install', 'load')"
              >
                <template #icon><PhPlay :size="13" weight="fill" /></template>
                {{ t("models.downloadAndLoad") }}
              </AButton>
            </ColabOneTooltip>
          </template>
        </template>
      </ASpace>
    </template>

    <template v-else>
      <div
        v-if="companionSummaryText"
        class="co-vp-companions-hint"
        role="note"
      >
        <PhInfo :size="13" class="co-vp-info-icon" />
        <span>{{ companionSummaryText }}</span>
      </div>
      <AEmpty
        :description="t('models.pickerNoGguf')"
        class="co-picker-empty"
      />
    </template>
  </div>
</template>

<style scoped>
.co-version-picker {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}

.co-vp-skeleton {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-version-card-skeleton {
  cursor: default;
  pointer-events: none;
}

.co-vp-header-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-vp-header-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  font-size: 12px;
  color: var(--co-muted);
}

.co-vp-header-meta strong {
  color: var(--co-text);
  font-weight: 600;
}

.co-vp-fit-summary {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}

.co-vp-fit-ok {
  color: var(--co-success-text);
  font-weight: 500;
}

.co-vp-fit-hybrid {
  color: var(--co-secondary-text);
  font-weight: 500;
}

.co-vp-fit-disk-warn {
  color: var(--co-warning-text);
  font-weight: 500;
}

.co-vp-disk-banner {
  border-color: var(--co-warning-border, var(--co-border));
}

.co-vp-info-icon.is-warn {
  color: var(--co-warning-text);
}

.co-version-card.is-disk-overflow {
  background: var(--co-subtle);
  border-style: dashed;
  opacity: 0.7;
}

.co-vc-disk.is-disk-warn,
.co-vc-disk.is-disk-warn strong,
.co-summary-meta .is-disk-warn,
.co-summary-meta .is-disk-warn strong {
  color: var(--co-warning-text);
}

.co-vc-disk.is-disk-danger,
.co-vc-disk.is-disk-danger strong,
.co-summary-meta .is-disk-danger,
.co-summary-meta .is-disk-danger strong,
.co-vc-desc.is-danger {
  color: var(--co-danger-text, var(--co-danger, #cf1322));
}

.co-vp-companions-hint {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 6px 10px;
  border-radius: 7px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-secondary-text);
}

.co-vp-hybrid-banner {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  font-size: 12px;
  color: var(--co-text);
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}

.co-vp-hybrid-banner :deep(.ant-space),
.co-vp-disk-banner :deep(.ant-space) {
  max-width: 100%;
}

.co-vp-hybrid-banner :deep(.ant-space-item),
.co-vp-disk-banner :deep(.ant-space-item) {
  min-width: 0;
  max-width: 100%;
}

.co-vp-hybrid-banner :deep(.ant-btn),
.co-vp-disk-banner :deep(.ant-btn) {
  max-width: 100%;
  height: auto;
  min-height: 30px;
  padding-block: 5px;
  white-space: normal;
  text-align: left;
  line-height: 1.35;
}

.co-vp-hybrid-banner :deep(.ant-btn > span),
.co-vp-disk-banner :deep(.ant-btn > span) {
  max-width: 100%;
  overflow-wrap: break-word;
}

.co-vp-hybrid-banner-text {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  line-height: 1.45;
}

.co-vp-info-icon {
  color: var(--co-accent);
  flex-shrink: 0;
  margin-top: 2px;
}

.co-version-grid {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
  max-width: 100%;
}

.co-version-card {
  appearance: none;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  overflow: hidden;
  text-align: left;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  color: var(--co-text);
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 5px;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease,
    box-shadow 0.14s ease,
    opacity 0.14s ease;
}

.co-version-card:hover:not(:disabled):not(.is-readonly):not(.is-selected) {
  border-color: var(--co-border);
  background: var(--co-soft-hover);
  opacity: 1;
}

.co-version-card.is-hybrid {
  background: var(--co-subtle);
  border-style: dashed;
  opacity: 0.88;
}

.co-version-card.is-heavy-hybrid {
  background: var(--co-subtle);
  border-style: dashed;
  opacity: 0.74;
}

.co-version-card.is-selected {
  border-color: var(--co-accent);
  border-style: solid;
  background: var(--co-selected);
  box-shadow: 0 0 0 1px var(--co-focus-ring);
  opacity: 1;
}

.co-version-card.is-selected :deep(.ant-tag-blue),
.co-version-card.is-selected :deep(.ant-tag-blue.ant-tag-borderless),
.co-version-card.is-selected :deep(.ant-tag-processing),
.co-version-card.is-selected :deep(.ant-tag-processing.ant-tag-borderless) {
  background: var(--co-surface);
  border-color: rgba(59, 130, 246, 0.28);
}

:root[data-theme="dark"] .co-version-card.is-selected :deep(.ant-tag-blue),
:root[data-theme="dark"] .co-version-card.is-selected :deep(.ant-tag-blue.ant-tag-borderless),
:root[data-theme="dark"] .co-version-card.is-selected :deep(.ant-tag-processing),
:root[data-theme="dark"] .co-version-card.is-selected :deep(.ant-tag-processing.ant-tag-borderless) {
  background: rgba(59, 130, 246, 0.24);
  border-color: rgba(96, 165, 250, 0.42);
}

.co-version-card.is-disabled {
  opacity: 0.5;
  background: var(--co-subtle);
  border-style: dashed;
  cursor: not-allowed;
}

.co-version-card.is-readonly {
  cursor: default;
  background: var(--co-subtle);
}

.co-vc-top {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
}

.co-vc-radio {
  width: 16px;
  height: 16px;
  border-radius: 9999px;
  border: 1.5px solid var(--co-input-border);
  background: var(--co-surface);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  color: var(--co-on-accent);
}

.co-vc-radio.checked {
  border-color: var(--co-accent);
  background: var(--co-accent);
}

.co-vc-radio.disabled {
  border-color: var(--co-border);
  background: var(--co-track);
}

.co-vc-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
}

.co-vc-top .co-vc-quant,
.co-vc-top .co-vc-rec-tag,
.co-vc-top .co-vc-fit-tag,
.co-vc-top .co-vc-disk-tag,
.co-vc-top .co-vc-saved-tag,
.co-summary-meta :deep(.ant-tag) {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 1.4;
  padding: 1px 7px;
  min-height: 20px;
  white-space: nowrap;
  flex-shrink: 0;
}

.co-vc-rec-tag {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-weight: 600;
}

.co-vc-metrics {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  font-size: 12px;
  color: var(--co-secondary-text);
  padding-left: 22px;
}

.co-version-card.is-readonly .co-vc-metrics,
.co-version-card.is-readonly .co-vc-file {
  padding-left: 0;
}

.co-vc-metrics strong {
  color: var(--co-text);
  font-weight: 600;
}

.co-vc-bottom {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-left: 22px;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}

.co-vc-desc {
  font-size: 11.5px;
  line-height: 1.4;
  color: var(--co-muted);
  overflow-wrap: anywhere;
}

.co-vc-desc.is-warn {
  color: var(--co-warning-text);
}

.co-vc-desc.is-hybrid-note {
  color: var(--co-secondary-text);
}

.co-vc-desc.is-disabled-reason {
  color: var(--co-muted);
}

.co-vc-file {
  display: block;
  min-width: 0;
  max-width: 100%;
  font-size: 11px;
  font-family: var(--co-font-mono);
  color: var(--co-muted);
  opacity: 0.78;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

@media (max-width: 640px) {
  .co-sep-dot {
    display: none;
  }

  .co-vc-metrics,
  .co-vp-header-meta,
  .co-summary-meta {
    column-gap: 10px;
  }
}

@media (max-width: 560px) {
  .co-vc-metrics,
  .co-vc-bottom {
    padding-left: 0;
  }
}

.co-vp-expand-row {
  display: flex;
  justify-content: flex-start;
  margin-top: -2px;
}

.co-vp-expand-btn {
  padding: 0 4px !important;
  height: auto !important;
  font-size: 12px !important;
  display: inline-flex !important;
  align-items: center;
  gap: 4px;
}

.co-vp-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
  color: var(--co-secondary-text);
  padding-top: 2px;
}

.co-summary-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.co-summary-meta strong {
  color: var(--co-text);
  font-weight: 600;
}

.co-advanced-toggle {
  font-size: 12px !important;
  color: var(--co-accent-strong);
  display: inline-flex !important;
  align-items: center;
  gap: 4px;
}

.co-vp-param-drawer {
  padding: 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
}

.co-vp-live-warn,
.co-vp-disk-warn,
.co-vp-action-error,
.co-vp-comfy-alert {
  border-radius: 8px;
}

.co-vp-comfy-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.co-vp-readonly-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-hub-install-actions {
  padding-top: 2px;
}

.co-picker-empty {
  margin: 8px 0;
}
</style>
