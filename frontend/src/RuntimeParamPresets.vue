<script setup lang="ts">
import { computed, watch } from "vue";
import { t } from "./i18n";
import {
  Alert as AAlert,
  Button as AButton,
  Input as AInput,
  Select as ASelect,
  SelectOption as ASelectOption,
  Slider as ASlider,
  Space as ASpace,
  Tag as ATag,
} from "ant-design-vue";
import { PhCheck, PhCpu, PhInfo, PhLightning, PhSparkle } from "@phosphor-icons/vue";
import ColabOneHelpBadge, {
  type ColabOneHelpBadgeItem,
} from "./ColabOneHelpBadge.vue";
import {
  recommendColabOneInferencePlan,
  type ColabOneAdvisorModelInput,
  type ColabOneEngineWarningAction,
} from "./colabOneEngineAdvisor";
import {
  COLABONE_CONTEXT_OPTIONS,
  COLABONE_PARAM_PRESETS,
  describeColabOneRuntimeParams,
  estimateColabOneKvCacheMib,
  estimateColabOneVramMib,
  formatColabOneFileSize,
  formatColabOneGb,
  type ColabOneGpuTarget,
  type ColabOneParamPreset,
} from "./modelCompatibility";
import type {
  ColabOneEngineChoice,
  ColabOneKvCacheChoice,
  ColabOneSpeculativeChoice,
  RuntimeStatus,
} from "./types";

let runtimeParamPresetsUid = 0;

const props = defineProps<{
  contextLength: number;
  temperature: number;
  modelBytes?: number;
  targetGpu?: ColabOneGpuTarget | null;
  runtime?: RuntimeStatus | null;
  modelInput?: ColabOneAdvisorModelInput | null;
  engine?: ColabOneEngineChoice;
  speculativeMode?: ColabOneSpeculativeChoice;
  kvCacheMode?: ColabOneKvCacheChoice;
  parallelSlots?: number;
  customName?: string;
  customNamePlaceholder?: string;
  allowCustomName?: boolean;
}>();

const emit = defineEmits<{
  "update:contextLength": [number];
  "update:temperature": [number];
  "update:customName": [string];
  "update:engine": [ColabOneEngineChoice];
  "update:speculativeMode": [ColabOneSpeculativeChoice];
  "update:kvCacheMode": [ColabOneKvCacheChoice];
  "update:parallelSlots": [number];
}>();

const fieldIdPrefix = `co-rpm-${++runtimeParamPresetsUid}`;

const engineRecommendation = computed(() => {
  if (!props.modelInput) return null;
  return recommendColabOneInferencePlan(
    props.modelInput,
    props.targetGpu,
    props.runtime,
    {
      context_length: props.contextLength,
      engine: props.engine ?? "auto",
      speculative_mode: props.speculativeMode ?? "auto",
      kv_cache_mode: props.kvCacheMode ?? "auto",
      parallel_slots: props.parallelSlots ?? 0,
    },
  );
});

const visibleContextOptions = computed(() => {
  const rec = engineRecommendation.value;
  const eff = rec?.effective_engine;
  const allowUltraLong =
    Boolean(rec?.memory.supports_ultra_long_ctx) ||
    eff === "seppia" ||
    eff === "strata" ||
    eff === "sglang" ||
    props.contextLength > 131072;
  if (allowUltraLong) return COLABONE_CONTEXT_OPTIONS;
  return COLABONE_CONTEXT_OPTIONS.filter((opt) => opt.value <= 131072);
});

const engineSelectValue = computed<ColabOneEngineChoice>(
  () => props.engine ?? "auto",
);
const specSelectValue = computed<ColabOneSpeculativeChoice>(
  () => props.speculativeMode ?? "auto",
);
const kvSelectValue = computed<ColabOneKvCacheChoice>(
  () => props.kvCacheMode ?? "auto",
);
const parallelSelectValue = computed<number>(() => {
  const n = Number(props.parallelSlots ?? 0);
  return Number.isFinite(n) && n >= 0 ? Math.min(64, Math.round(n)) : 0;
});

const hasManualEngineOverrides = computed(
  () =>
    (props.engine !== undefined && engineSelectValue.value !== "auto") ||
    (props.speculativeMode !== undefined && specSelectValue.value !== "auto") ||
    (props.kvCacheMode !== undefined && kvSelectValue.value !== "auto") ||
    (props.parallelSlots !== undefined && parallelSelectValue.value !== 0),
);

const autoEngineRecommendation = computed(() => {
  if (!props.modelInput) return null;
  if (!hasManualEngineOverrides.value) {
    return engineRecommendation.value;
  }
  return recommendColabOneInferencePlan(
    props.modelInput,
    props.targetGpu,
    props.runtime,
    {
      context_length: props.contextLength,
      engine: "auto",
      speculative_mode: "auto",
      kv_cache_mode: "auto",
      parallel_slots: 0,
    },
  );
});

const recommendedTargetCtx = computed(
  () =>
    autoEngineRecommendation.value?.recommended_context_length ??
    engineRecommendation.value?.recommended_context_length ??
    props.contextLength,
);

const showApplyRecommendedButton = computed(() => {
  if (!engineRecommendation.value) return false;
  return (
    hasManualEngineOverrides.value ||
    recommendedTargetCtx.value !== props.contextLength
  );
});

const PARALLEL_SLOT_PRESETS = [1, 2, 4, 6, 8, 12, 16, 24, 32, 48, 64] as const;

const parallelOptions = computed(() => {
  const rec = engineRecommendation.value;
  const recSlots = rec?.recommended_parallel_slots ?? 1;
  const maxSlots = rec?.engine_max_parallel_slots ?? 32;
  const list: { value: number; label: string; subtitle: string; disabled?: boolean }[] = [
    {
      value: 0,
      label: t("models.parallelOptionAuto", { slots: recSlots }),
      subtitle: t("models.parallelOptAutoSub"),
    },
  ];
  const presetValues = new Set<number>(PARALLEL_SLOT_PRESETS);
  if (parallelSelectValue.value > 0) {
    presetValues.add(parallelSelectValue.value);
  }
  const sortedPresets = Array.from(presetValues).sort((a, b) => a - b);
  for (const n of sortedPresets) {
    if (n > maxSlots && parallelSelectValue.value !== n) continue;
    let subtitle = t("models.parallelOptBalancedSub");
    if (n === 1) subtitle = t("models.parallelOptSingleSub");
    else if (n >= 16) subtitle = t("models.parallelOptHighSub");
    else if (n <= 2) subtitle = t("models.parallelOptLowSub");
    list.push({
      value: n,
      label: t("models.parallelOptionManual", { slots: n }),
      subtitle,
      disabled: n > maxSlots,
    });
  }
  return list;
});

const parallelHelpItems = computed<ColabOneHelpBadgeItem[]>(() => [
  {
    label: t("models.parallelHelpAutoLabel"),
    desc: t("models.parallelHelpAutoDesc"),
  },
  {
    label: t("models.parallelHelpQueueLabel"),
    desc: t("models.parallelHelpQueueDesc"),
  },
  {
    label: t("models.parallelHelpKvLabel"),
    desc: t("models.parallelHelpKvDesc"),
  },
]);

function formatSpecModeLabel(mode: "dflash2" | "mtp" | "off"): string {
  if (mode === "dflash2") return t("models.specOptionDflash2");
  if (mode === "mtp") return t("models.specOptionMtp");
  return t("models.specOptionOff");
}

function formatKvModeLabel(mode: string): string {
  switch (mode) {
    case "bf16":
      return "BF16";
    case "q8_0":
      return "Q8_0";
    case "seal4":
      return "SealKV 4-bit";
    case "seal3":
      return "SealKV 3-bit";
    case "seal2":
      return "SealKV 2-bit";
    case "q4_0":
      return "Q4_0";
    default:
      return mode.toUpperCase();
  }
}

const engineAutoLabel = computed(() => {
  const rec = engineRecommendation.value;
  if (!rec) return "";
  const matched = rec.candidates.find((c) => c.id === rec.recommended_engine);
  return t("models.engineOptionAuto", {
    engine: matched?.name || rec.engine_label,
  });
});

function engineCandidateSubtitle(cand: {
  id: string;
  available: boolean;
  reason: string;
}): string {
  if (!cand.available && cand.reason) {
    return cand.reason;
  }
  if (cand.id === "seppia") return t("models.engineOptSeppiaSub");
  if (cand.id === "strata") return t("models.engineOptStrataSub");
  if (cand.id === "sglang") return t("models.engineOptSglangSub");
  return t("models.engineOptLlamaSub");
}

const engineHelpItems = computed<ColabOneHelpBadgeItem[]>(() => [
  {
    label: t("models.engineHelpAutoLabel"),
    desc: t("models.engineHelpAutoDesc"),
  },
  {
    label: "Seppia",
    desc: t("models.engineHelpSeppiaDesc"),
  },
  {
    label: "Strata",
    desc: t("models.engineHelpStrataDesc"),
  },
  {
    label: "SGLang",
    desc: t("models.engineHelpSglangDesc"),
  },
  {
    label: "llama.cpp",
    desc: t("models.engineHelpLlamaDesc"),
  },
]);

const specOptions = computed(() => {
  const rec = engineRecommendation.value;
  const eff = rec?.effective_engine;
  const autoMode = rec?.speculative_mode || "off";
  const dflashUnsupportedByEngine = eff === "llama_cpp" || eff === "strata";
  const dflashUnsupportedByModel = Boolean(rec && !rec.model_profile.has_dflash2_drafter);
  const dflashDisabled = dflashUnsupportedByEngine || dflashUnsupportedByModel;
  const mtpUnsupportedByEngine = eff === "strata";
  const mtpUnsupportedByModel = Boolean(rec && !rec.model_profile.has_native_mtp);
  const mtpDisabled = mtpUnsupportedByEngine || mtpUnsupportedByModel;
  return [
    {
      value: "auto" as ColabOneSpeculativeChoice,
      label: t("models.specOptionAuto", {
        mode: formatSpecModeLabel(autoMode),
      }),
      subtitle: t("models.specOptAutoSub"),
      disabled: false,
    },
    {
      value: "dflash2" as ColabOneSpeculativeChoice,
      label: t("models.specOptionDflash2"),
      subtitle: dflashUnsupportedByEngine
        ? t("models.specOptDflash2UnavailableSub")
        : dflashUnsupportedByModel
          ? t("models.pickerUnavailable")
          : t("models.specOptDflash2Sub"),
      disabled: dflashDisabled,
    },
    {
      value: "mtp" as ColabOneSpeculativeChoice,
      label: t("models.specOptionMtp"),
      subtitle: mtpUnsupportedByEngine
        ? t("models.specOptMtpUnavailableSub")
        : mtpUnsupportedByModel
          ? t("models.pickerUnavailable")
          : t("models.specOptMtpSub"),
      disabled: mtpDisabled,
    },
    {
      value: "off" as ColabOneSpeculativeChoice,
      label: t("models.specOptionOff"),
      subtitle: t("models.specOptOffSub"),
      disabled: false,
    },
  ];
});

const specHelpItems = computed<ColabOneHelpBadgeItem[]>(() => [
  {
    label: t("models.specHelpAutoLabel"),
    desc: t("models.specHelpAutoDesc"),
  },
  {
    label: t("models.specOptionDflash2"),
    desc: t("models.specHelpDflash2Desc"),
  },
  {
    label: t("models.specOptionMtp"),
    desc: t("models.specHelpMtpDesc"),
  },
  {
    label: t("models.specOptionOff"),
    desc: t("models.specHelpOffDesc"),
  },
]);

const kvOptions = computed(() => {
  const eff = engineRecommendation.value?.effective_engine;
  const autoMode = engineRecommendation.value?.kv_cache_mode || "q8_0";
  const base: {
    value: ColabOneKvCacheChoice;
    label: string;
    subtitle: string;
  }[] = [
    {
      value: "auto",
      label: t("models.kvOptionAuto", { mode: formatKvModeLabel(autoMode) }),
      subtitle: t("models.kvOptAutoSub"),
    },
    { value: "bf16", label: "BF16", subtitle: t("models.kvOptBf16Sub") },
    { value: "q8_0", label: "Q8_0", subtitle: t("models.kvOptQ8Sub") },
  ];
  if (eff === "seppia") {
    base.push(
      {
        value: "seal4",
        label: "SealKV 4-bit",
        subtitle: t("models.kvOptSeal4Sub"),
      },
      {
        value: "seal3",
        label: "SealKV 3-bit",
        subtitle: t("models.kvOptSeal3Sub"),
      },
      {
        value: "seal2",
        label: "SealKV 2-bit",
        subtitle: t("models.kvOptSeal2Sub"),
      },
    );
  } else if (eff === "strata") {
    base.push({
      value: "q4_0",
      label: "Q4_0",
      subtitle: t("models.kvOptQ4Sub"),
    });
  } else if (eff === "llama_cpp") {
    base.push({
      value: "q4_0",
      label: "Q4_0",
      subtitle: t("models.kvOptQ4Sub"),
    });
  }
  return base;
});

const kvHelpItems = computed<ColabOneHelpBadgeItem[]>(() => {
  const eff = engineRecommendation.value?.effective_engine;
  const items: ColabOneHelpBadgeItem[] = [
    {
      label: t("models.kvHelpAutoLabel"),
      desc: t("models.kvHelpAutoDesc"),
    },
    {
      label: "BF16",
      desc: t("models.kvHelpBf16Desc"),
    },
    {
      label: "Q8_0",
      desc: t("models.kvHelpQ8Desc"),
    },
  ];
  if (eff === "seppia") {
    items.push(
      {
        label: "SealKV 4-bit",
        desc: t("models.kvHelpSeal4Desc"),
      },
      {
        label: "SealKV 3-bit",
        desc: t("models.kvHelpSeal3Desc"),
      },
      {
        label: "SealKV 2-bit",
        desc: t("models.kvHelpSeal2Desc"),
      },
    );
  } else if (eff === "llama_cpp" || eff === "strata") {
    items.push({
      label: "Q4_0",
      desc: t("models.kvHelpQ4Desc"),
    });
  }
  return items;
});

function formatCtxKLabel(ctx: number): string {
  if (ctx >= 1048576) return "1M";
  return `${Math.round(ctx / 1024)}K`;
}

function sanitizeOptionsForEngine(nextEngine: ColabOneEngineChoice) {
  const rec = engineRecommendation.value;
  const resolvedEngine =
    nextEngine === "auto"
      ? autoEngineRecommendation.value?.recommended_engine ??
        rec?.effective_engine
      : nextEngine;
  if (!resolvedEngine) return;

  if (
    props.speculativeMode === "dflash2" &&
    (resolvedEngine === "llama_cpp" ||
      resolvedEngine === "strata" ||
      (rec && !rec.model_profile.has_dflash2_drafter))
  ) {
    emit("update:speculativeMode", "auto");
  } else if (
    props.speculativeMode === "mtp" &&
    (resolvedEngine === "strata" || (rec && !rec.model_profile.has_native_mtp))
  ) {
    emit("update:speculativeMode", "auto");
  }

  if (resolvedEngine === "llama_cpp" || resolvedEngine === "strata") {
    if (
      props.kvCacheMode === "seal4" ||
      props.kvCacheMode === "seal3" ||
      props.kvCacheMode === "seal2"
    ) {
      emit("update:kvCacheMode", "auto");
    }
  } else if (resolvedEngine === "seppia") {
    if (props.kvCacheMode === "q4_0") {
      emit("update:kvCacheMode", "auto");
    }
  } else if (resolvedEngine === "sglang") {
    if (
      props.kvCacheMode === "seal4" ||
      props.kvCacheMode === "seal3" ||
      props.kvCacheMode === "seal2" ||
      props.kvCacheMode === "q4_0"
    ) {
      emit("update:kvCacheMode", "auto");
    }
  }

  const curParallel = Number(props.parallelSlots ?? 0);
  if (curParallel > 0) {
    const nextMax =
      resolvedEngine === "strata"
        ? 1
        : resolvedEngine === "llama_cpp"
          ? 32
          : 64;
    if (curParallel > nextMax) {
      emit("update:parallelSlots", 0);
    }
  }
}

watch(
  () => [
    engineRecommendation.value?.effective_engine,
    engineRecommendation.value?.model_profile.has_native_mtp,
    engineRecommendation.value?.model_profile.has_dflash2_drafter,
  ] as const,
  ([eff]) => {
    if (eff && props.engine !== undefined) {
      sanitizeOptionsForEngine(eff);
    }
  },
);

function onEngineChange(raw: unknown) {
  const val = String(raw || "auto") as ColabOneEngineChoice;
  emit("update:engine", val);
  sanitizeOptionsForEngine(val);
}

function onSpecChange(raw: unknown) {
  const val = String(raw || "auto") as ColabOneSpeculativeChoice;
  emit("update:speculativeMode", val);
}

function onKvChange(raw: unknown) {
  const val = String(raw || "auto") as ColabOneKvCacheChoice;
  emit("update:kvCacheMode", val);
}

function onParallelChange(raw: unknown) {
  const parsed = Number(raw);
  const clamped = Number.isFinite(parsed)
    ? Math.max(0, Math.min(64, Math.round(parsed)))
    : 0;
  emit("update:parallelSlots", clamped);
}

function applyEngineWarningAction(action?: ColabOneEngineWarningAction) {
  if (!action) return;
  if (action.engine) {
    emit("update:engine", action.engine);
    sanitizeOptionsForEngine(action.engine);
  }
  if (action.speculative_mode) {
    emit("update:speculativeMode", action.speculative_mode);
  }
  if (action.kv_cache_mode) {
    emit("update:kvCacheMode", action.kv_cache_mode);
  }
  if (action.context_length) {
    emit("update:contextLength", action.context_length);
  }
  if (action.parallel_slots !== undefined) {
    emit("update:parallelSlots", action.parallel_slots);
  }
}

const paramInfo = computed(() =>
  describeColabOneRuntimeParams(props.contextLength, props.temperature),
);

const activePresetId = computed(() => paramInfo.value.preset?.id || "");

const currentKvDeltaGb = computed(() => {
  const rec = engineRecommendation.value;
  if (rec) {
    return rec.memory.kv_delta_from_8k_mib / 1024;
  }
  const bytes = props.modelBytes || 0;
  if (bytes <= 0 || props.contextLength <= 8192) return 0;
  const baseKv = estimateColabOneKvCacheMib(bytes, 8192);
  const deltaMib = Math.max(
    0,
    estimateColabOneKvCacheMib(bytes, props.contextLength) - baseKv,
  );
  return deltaMib / 1024;
});

function formatKvDeltaSize(deltaGb: number): string {
  if (!Number.isFinite(deltaGb) || deltaGb <= 0) return "";
  if (deltaGb < 0.1) {
    return `${Math.max(1, Math.round(deltaGb * 1024))} MB`;
  }
  return formatColabOneGb(deltaGb);
}

const currentKvDeltaLabel = computed(() => {
  const deltaGb = currentKvDeltaGb.value;
  if (deltaGb <= 0) return "";
  const formatted = formatKvDeltaSize(deltaGb);
  const rec = engineRecommendation.value;
  if (rec) {
    const kv = formatKvModeLabel(rec.kv_cache_mode);
    if (rec.memory.elastic_kv) {
      return t("models.paramExtraVramElastic", {
        gb: formatted,
        kv,
      });
    }
    return t("models.paramExtraVramWithKv", {
      gb: formatted,
      kv,
    });
  }
  return t("models.paramExtraVram", { gb: formatted });
});

const estimatedTotalGb = computed(() => {
  const rec = engineRecommendation.value;
  if (rec && rec.memory.estimated_vram_mib > 0) {
    return rec.memory.estimated_vram_mib / 1024;
  }
  if (!props.modelBytes || props.modelBytes <= 0) return 0;
  return estimateColabOneVramMib(props.modelBytes, props.contextLength) / 1024;
});

const hostPleGb = computed(() => {
  const rec = engineRecommendation.value;
  if (!rec || rec.memory.host_ple_mib <= 0) return 0;
  return rec.memory.host_ple_mib / 1024;
});

const ultraLongPrefillHint = computed(() => {
  if (props.contextLength < 524288) return "";
  const vramMib =
    engineRecommendation.value?.gpu.vram_total_mib ||
    props.targetGpu?.vramMib ||
    0;
  if (vramMib <= 0 || vramMib > 26000) return "";
  return t("models.paramUltraLongPrefillHint", {
    ctx: formatCtxKLabel(props.contextLength),
  });
});

const legacyRemoteBlocksUltraLong = computed(() => {
  if (props.contextLength <= 262144) return false;
  const rt = props.runtime;
  if (!rt || rt.state !== "ready") return false;
  const caps = Array.isArray(rt.capabilities) ? rt.capabilities : [];
  if (caps.includes("llm_multi_engine")) return false;
  return caps.length > 0 || Boolean(rt.upgrade_available);
});

function applyPreset(preset: ColabOneParamPreset) {
  emit("update:contextLength", preset.context_length);
  emit("update:temperature", preset.temperature);
}

function setContext(value: number) {
  if (Number.isFinite(value) && value > 0) {
    emit("update:contextLength", value);
  }
}

function applyRecommendedConfig() {
  if (props.engine !== undefined && engineSelectValue.value !== "auto") {
    emit("update:engine", "auto");
  }
  if (props.speculativeMode !== undefined && specSelectValue.value !== "auto") {
    emit("update:speculativeMode", "auto");
  }
  if (props.kvCacheMode !== undefined && kvSelectValue.value !== "auto") {
    emit("update:kvCacheMode", "auto");
  }
  if (props.parallelSlots !== undefined && parallelSelectValue.value !== 0) {
    emit("update:parallelSlots", 0);
  }
  const targetCtx = recommendedTargetCtx.value;
  if (Number.isFinite(targetCtx) && targetCtx > 0 && targetCtx !== props.contextLength) {
    emit("update:contextLength", targetCtx);
  }
}

function setTemp(raw: unknown) {
  const num = Array.isArray(raw) ? Number(raw[0]) : Number(raw);
  if (Number.isFinite(num)) {
    emit("update:temperature", Math.min(2, Math.max(0, Math.round(num * 10) / 10)));
  }
}
</script>

<template>
  <div class="co-param-presets-panel" :aria-label="t('models.paramPanelAria')">
    <div v-if="allowCustomName" class="co-param-name-row">
      <label class="co-param-field-label" :for="`${fieldIdPrefix}-name`">{{ t("models.paramDisplayName") }}</label>
      <AInput
        :id="`${fieldIdPrefix}-name`"
        :value="customName || ''"
        size="small"
        :placeholder="customNamePlaceholder || t('models.paramDisplayNamePlaceholder')"
        :aria-label="t('models.paramDisplayNameAria')"
        allow-clear
        @update:value="(v) => emit('update:customName', String(v || ''))"
      />
    </div>

    <div v-if="engineRecommendation" class="co-engine-advisor-card">
      <div class="co-engine-advisor-head">
        <div class="co-engine-advisor-title-wrap">
          <PhSparkle :size="14" weight="fill" class="co-engine-advisor-icon" />
          <strong class="co-engine-advisor-title">{{
            t("models.engineAdvisorTitle")
          }}</strong>
          <ATag color="purple" :bordered="false" class="co-engine-pill">
            {{ t("models.engineAdvisorPolicyBadge") }}
          </ATag>
        </div>
        <span
          v-if="engineRecommendation.gpu.name || engineRecommendation.gpu.sm_label"
          class="co-engine-advisor-gpu co-tabular"
        >
          <PhCpu :size="12" />
          <span>{{
            engineRecommendation.gpu.sm_label && engineRecommendation.gpu.name
              ? t("models.engineAdvisorGpuMeta", {
                  gpu: engineRecommendation.gpu.name,
                  sm: engineRecommendation.gpu.sm_label,
                })
              : engineRecommendation.gpu.name || engineRecommendation.gpu.sm_label
          }}</span>
        </span>
      </div>

      <div class="co-engine-advisor-tags">
        <ATag
          :color="
            engineRecommendation.effective_engine === 'seppia'
              ? 'magenta'
              : engineRecommendation.effective_engine === 'strata'
                ? 'green'
                : engineRecommendation.effective_engine === 'sglang'
                  ? 'cyan'
                  : 'blue'
          "
          :bordered="false"
          class="co-engine-pill"
        >
          {{ engineRecommendation.engine_label }}
        </ATag>
        <ATag
          v-if="
            engineRecommendation.effective_engine === 'strata' &&
            engineRecommendation.tuning.strata_ple_io === 'direct'
          "
          color="lime"
          :bordered="false"
          class="co-engine-pill"
        >
          {{ t("models.engineTagPleDirect") }}
        </ATag>
        <ATag
          v-if="engineRecommendation.tuning.attention_backend === 'fa3'"
          color="volcano"
          :bordered="false"
          class="co-engine-pill"
        >
          FA3
        </ATag>
        <ATag
          v-else-if="engineRecommendation.tuning.attention_backend === 'flashinfer'"
          color="geekblue"
          :bordered="false"
          class="co-engine-pill"
        >
          FlashInfer
        </ATag>
        <ATag
          v-if="engineRecommendation.speculative_mode !== 'off'"
          color="gold"
          :bordered="false"
          class="co-engine-pill"
        >
          <PhLightning :size="10" weight="fill" />
          <span>{{ formatSpecModeLabel(engineRecommendation.speculative_mode) }}</span>
        </ATag>
        <ATag :bordered="false" class="co-engine-pill co-mono">
          {{ t("api.engineKvTag", { mode: formatKvModeLabel(engineRecommendation.kv_cache_mode) }) }}
        </ATag>
        <ATag
          v-if="engineRecommendation.parallel_slots > 0"
          color="cyan"
          :bordered="false"
          class="co-engine-pill co-tabular"
        >
          {{ t("api.engineParallelTag", { slots: engineRecommendation.parallel_slots }) }}
        </ATag>
        <ATag
          v-if="engineRecommendation.moe_cache_mib > 0"
          color="geekblue"
          :bordered="false"
          class="co-engine-pill co-tabular"
        >
          {{ t("api.engineMoeCacheTag", { mib: engineRecommendation.moe_cache_mib }) }}
        </ATag>
        <ATag
          v-if="engineRecommendation.estimated_tps"
          :color="
            engineRecommendation.speed_tier === 'ultra'
              ? 'success'
              : engineRecommendation.speed_tier === 'fast'
                ? 'processing'
                : 'default'
          "
          :bordered="false"
          class="co-engine-pill co-tabular"
        >
          {{ t("models.engineEstSpeed", { tps: engineRecommendation.estimated_tps }) }}
        </ATag>
        <AButton
          v-if="showApplyRecommendedButton"
          type="link"
          size="small"
          class="co-engine-apply-ctx"
          data-testid="engine-apply-recommended-btn"
          @click="applyRecommendedConfig"
        >
          {{
            t(
              hasManualEngineOverrides
                ? "models.engineAdvisorApplyRecommended"
                : "models.engineAdvisorApplyCtx",
              {
                ctx: formatCtxKLabel(recommendedTargetCtx),
              },
            )
          }}
        </AButton>
      </div>

      <div class="co-engine-advisor-reason">
        {{ engineRecommendation.reason }}
      </div>
      <div
        v-if="engineRecommendation.precision_note"
        class="co-engine-advisor-precision"
      >
        {{ engineRecommendation.precision_note }}
      </div>
      <div
        v-if="engineRecommendation.peak_tip"
        class="co-engine-advisor-peak-tip"
      >
        {{ engineRecommendation.peak_tip }}
      </div>

      <AAlert
        v-if="engineRecommendation.override_rejected_reason"
        type="warning"
        show-icon
        :message="
          t('models.engineOverrideNotice', {
            engine: engineRecommendation.engine_label,
            reason: engineRecommendation.override_rejected_reason,
          })
        "
        class="co-engine-override-alert"
      />

      <div
        v-if="engineRecommendation.warnings.length > 0"
        class="co-engine-warnings-list"
      >
        <AAlert
          v-for="warn in engineRecommendation.warnings"
          :key="warn.code"
          :type="warn.severity === 'error' ? 'error' : 'warning'"
          show-icon
          class="co-engine-warning-alert"
        >
          <template #message>
            <div class="co-engine-warning-body">
              <span class="co-engine-warning-text">{{ warn.message }}</span>
              <div
                v-if="warn.action || warn.secondary_action"
                class="co-engine-warning-actions"
              >
                <AButton
                  v-if="warn.action"
                  type="link"
                  size="small"
                  class="co-engine-warning-action"
                  @click="applyEngineWarningAction(warn.action)"
                >
                  {{ warn.action.label }}
                </AButton>
                <AButton
                  v-if="warn.secondary_action"
                  type="link"
                  size="small"
                  class="co-engine-warning-action"
                  @click="applyEngineWarningAction(warn.secondary_action)"
                >
                  {{ warn.secondary_action.label }}
                </AButton>
              </div>
            </div>
          </template>
        </AAlert>
      </div>

      <div v-if="engine !== undefined" class="co-engine-controls-grid">
        <div class="co-engine-control-item">
          <div class="co-engine-control-label-row">
            <label class="co-engine-control-label" :for="`${fieldIdPrefix}-engine`">{{ t("models.engineFieldLabel") }}</label>
            <ColabOneHelpBadge
              :title="t('models.engineHelpTitle')"
              :content="t('models.engineHelpContent')"
              :items="engineHelpItems"
              :tip="t('models.engineHelpTip')"
              :aria-label="t('models.engineHelpAria')"
              :size="11"
            />
          </div>
          <ASelect
            :id="`${fieldIdPrefix}-engine`"
            :value="engineSelectValue"
            :aria-label="t('models.engineFieldLabel')"
            size="small"
            class="co-engine-select"
            option-label-prop="label"
            popup-class-name="co-engine-select-dropdown"
            :dropdown-match-select-width="false"
            @change="onEngineChange"
          >
            <ASelectOption value="auto" :label="engineAutoLabel">
              <div
                class="co-engine-opt-row"
                :data-co-full-title="`${engineAutoLabel} · ${t('models.engineOptAutoSub')}`"
              >
                <span class="co-engine-opt-label">{{ engineAutoLabel }}</span>
                <span class="co-engine-opt-sub">{{ t("models.engineOptAutoSub") }}</span>
              </div>
            </ASelectOption>
            <ASelectOption
              v-for="cand in engineRecommendation.candidates"
              :key="cand.id"
              :value="cand.id"
              :label="cand.name"
              :disabled="!cand.available"
            >
              <div
                class="co-engine-opt-row"
                :data-co-full-title="`${cand.name} · ${engineCandidateSubtitle(cand)}`"
              >
                <span class="co-engine-opt-label">{{ cand.name }}</span>
                <span class="co-engine-opt-sub">{{ engineCandidateSubtitle(cand) }}</span>
              </div>
            </ASelectOption>
          </ASelect>
        </div>

        <div class="co-engine-control-item">
          <div class="co-engine-control-label-row">
            <label class="co-engine-control-label" :for="`${fieldIdPrefix}-spec`">{{ t("models.specFieldLabel") }}</label>
            <ColabOneHelpBadge
              :title="t('models.specHelpTitle')"
              :content="t('models.specHelpContent')"
              :items="specHelpItems"
              :tip="t('models.specHelpTip')"
              :aria-label="t('models.specHelpAria')"
              :size="11"
            />
          </div>
          <ASelect
            :id="`${fieldIdPrefix}-spec`"
            :value="specSelectValue"
            :aria-label="t('models.specFieldLabel')"
            size="small"
            class="co-engine-select"
            option-label-prop="label"
            popup-class-name="co-engine-select-dropdown"
            :dropdown-match-select-width="false"
            @change="onSpecChange"
          >
            <ASelectOption
              v-for="opt in specOptions"
              :key="opt.value"
              :value="opt.value"
              :label="opt.label"
              :disabled="opt.disabled"
            >
              <div
                class="co-engine-opt-row"
                :data-co-full-title="`${opt.label} · ${opt.subtitle}`"
              >
                <span class="co-engine-opt-label">{{ opt.label }}</span>
                <span class="co-engine-opt-sub">{{ opt.subtitle }}</span>
              </div>
            </ASelectOption>
          </ASelect>
        </div>

        <div class="co-engine-control-item">
          <div class="co-engine-control-label-row">
            <label class="co-engine-control-label" :for="`${fieldIdPrefix}-kv`">{{ t("models.kvFieldLabel") }}</label>
            <ColabOneHelpBadge
              :title="t('models.kvHelpTitle')"
              :content="t('models.kvHelpContent')"
              :items="kvHelpItems"
              :tip="t('models.kvHelpTip')"
              :aria-label="t('models.kvHelpAria')"
              :size="11"
            />
          </div>
          <ASelect
            :id="`${fieldIdPrefix}-kv`"
            :value="kvSelectValue"
            :aria-label="t('models.kvFieldLabel')"
            size="small"
            class="co-engine-select"
            option-label-prop="label"
            popup-class-name="co-engine-select-dropdown"
            :dropdown-match-select-width="false"
            @change="onKvChange"
          >
            <ASelectOption
              v-for="opt in kvOptions"
              :key="opt.value"
              :value="opt.value"
              :label="opt.label"
            >
              <div
                class="co-engine-opt-row"
                :data-co-full-title="`${opt.label} · ${opt.subtitle}`"
              >
                <span class="co-engine-opt-label">{{ opt.label }}</span>
                <span class="co-engine-opt-sub">{{ opt.subtitle }}</span>
              </div>
            </ASelectOption>
          </ASelect>
        </div>

        <div class="co-engine-control-item">
          <div class="co-engine-control-label-row">
            <label class="co-engine-control-label" :for="`${fieldIdPrefix}-parallel`">{{ t("models.parallelFieldLabel") }}</label>
            <ColabOneHelpBadge
              :title="t('models.parallelHelpTitle')"
              :content="t('models.parallelHelpContent')"
              :items="parallelHelpItems"
              :tip="t('models.parallelHelpTip')"
              :aria-label="t('models.parallelHelpAria')"
              :size="11"
            />
          </div>
          <ASelect
            :id="`${fieldIdPrefix}-parallel`"
            :value="parallelSelectValue"
            :aria-label="t('models.parallelFieldLabel')"
            size="small"
            class="co-engine-select"
            option-label-prop="label"
            popup-class-name="co-engine-select-dropdown"
            :dropdown-match-select-width="false"
            @change="onParallelChange"
          >
            <ASelectOption
              v-for="opt in parallelOptions"
              :key="opt.value"
              :value="opt.value"
              :label="opt.label"
              :disabled="opt.disabled"
            >
              <div
                class="co-engine-opt-row"
                :data-co-full-title="`${opt.label} · ${opt.subtitle}`"
              >
                <span class="co-engine-opt-label">{{ opt.label }}</span>
                <span class="co-engine-opt-sub">{{ opt.subtitle }}</span>
              </div>
            </ASelectOption>
          </ASelect>
        </div>
      </div>
    </div>

    <div class="co-param-section">
      <div class="co-param-section-head">
        <span class="co-param-field-label">{{ t("models.paramQuickPresets") }}</span>
        <span class="co-param-sub-hint">{{ t("models.paramQuickHint") }}</span>
      </div>

      <div class="co-preset-grid" role="group" :aria-label="t('models.paramPresetGroupAria')">
        <button
          v-for="preset in COLABONE_PARAM_PRESETS"
          :key="preset.id"
          type="button"
          class="co-preset-card"
          :class="{ active: activePresetId === preset.id }"
          :aria-pressed="activePresetId === preset.id"
          @click="applyPreset(preset)"
        >
          <div class="co-preset-card-top">
            <span class="co-preset-name">{{ preset.label }}</span>
            <ATag
              v-if="preset.badge"
              color="blue"
              :bordered="false"
              class="co-preset-badge"
            >
              <PhSparkle :size="10" weight="fill" />
              <span>{{ preset.badge }}</span>
            </ATag>
            <PhCheck
              v-if="activePresetId === preset.id"
              :size="13"
              weight="bold"
              class="co-preset-check"
            />
          </div>
          <div class="co-preset-specs co-tabular">
            {{
              t("models.paramContextTempSummary", {
                ctx: Math.round(preset.context_length / 1024),
                temp: preset.temperature.toFixed(1),
              })
            }}
          </div>
          <div class="co-preset-summary">{{ preset.summary }}</div>
        </button>
      </div>
    </div>

    <div class="co-param-section">
      <div class="co-param-row-head">
        <span class="co-param-field-label">{{ t("models.paramContextLength") }}</span>
        <span class="co-param-live-note">{{ paramInfo.contextEffect }}</span>
      </div>
      <ASpace :size="6" wrap>
        <AButton
          v-for="opt in visibleContextOptions"
          :key="opt.value"
          size="small"
          :type="contextLength === opt.value ? 'primary' : 'default'"
          :aria-pressed="contextLength === opt.value"
          @click="setContext(opt.value)"
        >
          {{ opt.label }}
        </AButton>
      </ASpace>
      <div
        v-if="currentKvDeltaLabel"
        class="co-param-vram-delta co-tabular"
      >
        {{ currentKvDeltaLabel }}
      </div>
      <div
        v-if="ultraLongPrefillHint"
        class="co-param-prefill-hint"
      >
        {{ ultraLongPrefillHint }}
      </div>
      <AAlert
        v-if="legacyRemoteBlocksUltraLong"
        type="warning"
        show-icon
        :message="t('models.paramLegacyRemoteUltraLongWarn')"
        class="co-param-legacy-ctx-alert"
      />
    </div>

    <div class="co-param-section">
      <div class="co-param-row-head">
        <span class="co-param-field-label">{{ t("models.paramTemperature") }}</span>
        <strong class="co-tabular co-param-temp-val">{{
          temperature.toFixed(1)
        }}</strong>
      </div>
      <ASlider
        :value="temperature"
        :min="0"
        :max="2"
        :step="0.1"
        :aria-label="t('models.paramTemperature')"
        @update:value="setTemp"
      />
      <div class="co-temp-scale">
        <span class="co-temp-tick-low">{{ t("models.paramTempLow") }}</span>
        <span class="co-temp-tick-mid">{{ t("models.paramTempMid") }}</span>
        <span class="co-temp-tick-high">{{ t("models.paramTempHigh") }}</span>
      </div>
    </div>

    <div class="co-param-effect-box" role="status">
      <PhInfo :size="14" class="co-param-effect-icon" />
      <div class="co-param-effect-text">
        <span>
          <strong>{{ t("models.paramCurrentEffect") }}</strong>{{ paramInfo.combinedEffect }}
        </span>
        <span v-if="estimatedTotalGb > 0" class="co-param-effect-vram co-tabular">
          {{ t("models.paramEstTotalVram", { gb: formatColabOneGb(estimatedTotalGb) }) }}<template v-if="targetGpu && targetGpu.vramGb > 0">
            / {{ targetGpu.vramGb }} GB ({{ targetGpu.shortLabel }})</template
          ><template v-if="hostPleGb > 0">{{ " " }}{{
            t(
              engineRecommendation?.model_profile.table_kind === "engram"
                ? "models.paramHostEngramInline"
                : "models.paramHostPleInline",
              { gb: formatColabOneGb(hostPleGb) },
            )
          }}</template>
          <template v-if="modelBytes && modelBytes > 0">
            {{ " " }}{{ t("models.paramEstDisk", { gb: formatColabOneFileSize(modelBytes) }) }}<template
              v-if="targetGpu && (targetGpu.diskFreeGb > 0 || targetGpu.isLiveDisk)"
            >
              {{ " " }}{{
                targetGpu.isLiveDisk
                  ? t("models.pickerDiskAvailLive", {
                      avail: formatColabOneGb(targetGpu.diskFreeGb),
                    })
                  : t("models.pickerDiskAvailApprox", {
                      avail: formatColabOneGb(targetGpu.diskFreeGb),
                    })
              }}
            </template>
          </template>
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.co-param-presets-panel {
  container-type: inline-size;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-param-name-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.co-param-section {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-param-section-head,
.co-param-row-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-param-field-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--co-text);
  white-space: nowrap;
}

.co-param-sub-hint,
.co-param-live-note {
  font-size: 11px;
  color: var(--co-muted);
}

.co-preset-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.co-preset-card {
  appearance: none;
  text-align: left;
  padding: 9px 10px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  color: var(--co-text);
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease,
    box-shadow 0.14s ease;
}

.co-preset-card:hover {
  border-color: var(--co-border);
  background: var(--co-soft-hover);
}

.co-preset-card:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: 2px;
}

.co-preset-card.active {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-preset-card.active .co-preset-summary {
  color: var(--co-secondary-text);
}

.co-preset-card.active :deep(.ant-tag-blue) {
  background: var(--co-surface);
  border-color: rgba(59, 130, 246, 0.28);
}

:root[data-theme="dark"] .co-preset-card.active :deep(.ant-tag-blue) {
  background: rgba(59, 130, 246, 0.24);
  border-color: rgba(96, 165, 250, 0.42);
}

.co-preset-card-top {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.co-preset-name {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-preset-badge {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  font-size: 10.5px;
  line-height: 1.3;
  padding: 0 5px;
  margin-inline-end: 0;
  white-space: nowrap;
  flex-shrink: 0;
}

.co-preset-check {
  margin-left: auto;
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-preset-specs {
  font-size: 11px;
  font-weight: 500;
  color: var(--co-accent-strong);
}

.co-preset-summary {
  font-size: 11px;
  line-height: 1.4;
  color: var(--co-muted);
}

.co-param-vram-delta {
  font-size: 11px;
  color: var(--co-warning-text);
}

.co-param-prefill-hint {
  font-size: 11px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-param-legacy-ctx-alert {
  padding: 6px 9px;
  font-size: 11px;
}

.co-param-temp-val {
  font-size: 12px;
  color: var(--co-text);
}

.co-temp-scale {
  position: relative;
  height: 16px;
  font-size: 10.5px;
  line-height: 16px;
  color: var(--co-muted);
  margin-top: -4px;
}

.co-temp-tick-low {
  position: absolute;
  left: 0;
  white-space: nowrap;
}

.co-temp-tick-mid {
  position: absolute;
  left: 35%;
  transform: translateX(-50%);
  white-space: nowrap;
}

.co-temp-tick-high {
  position: absolute;
  right: 0;
  white-space: nowrap;
}

.co-param-effect-box {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--co-secondary-text);
}

.co-param-effect-icon {
  color: var(--co-accent);
  flex-shrink: 0;
  margin-top: 2px;
}

.co-param-effect-text {
  min-width: 0;
}

.co-param-effect-text strong {
  color: var(--co-text);
}

.co-engine-advisor-card {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 10px 11px;
  border-radius: 9px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
}

.co-engine-advisor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-engine-advisor-title-wrap {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.co-engine-advisor-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-engine-advisor-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--co-text);
}

.co-engine-advisor-gpu {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: var(--co-muted);
}

.co-engine-advisor-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
}

.co-engine-pill {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 1.4;
}

.co-engine-apply-ctx {
  padding-inline: 4px;
  height: 20px;
  font-size: 11px;
}

.co-engine-advisor-reason {
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-text);
}

.co-engine-advisor-precision {
  font-size: 11px;
  line-height: 1.4;
  color: var(--co-muted);
}

.co-engine-advisor-peak-tip {
  font-size: 11px;
  line-height: 1.45;
  color: var(--co-accent-strong);
}

.co-engine-override-alert {
  padding: 5px 8px;
  font-size: 11px;
}

.co-engine-warnings-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.co-engine-warning-alert {
  padding: 5px 8px;
  font-size: 11px;
  line-height: 1.45;
}

.co-engine-warning-body {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-engine-warning-text {
  flex: 1 1 200px;
  min-width: 0;
}

.co-engine-warning-actions {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  flex-shrink: 0;
}

.co-engine-warning-action {
  padding-inline: 4px;
  height: 20px;
  font-size: 11px;
  font-weight: 600;
  flex-shrink: 0;
}

.co-engine-controls-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  padding-top: 4px;
  border-top: 1px dashed var(--co-border-secondary);
}

.co-engine-control-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.co-engine-control-label-row {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  min-width: 0;
}

.co-engine-control-label-row :deep(.co-help-badge-btn) {
  width: 15px;
  height: 15px;
  vertical-align: 0;
}

.co-engine-control-label {
  font-size: 10.5px;
  font-weight: 600;
  color: var(--co-muted);
}

.co-engine-select {
  width: 100%;
}

.co-param-effect-vram {
  color: var(--co-text);
  font-weight: 500;
}

@container (max-width: 340px) {
  .co-engine-controls-grid {
    grid-template-columns: 1fr;
  }
  .co-temp-scale {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    column-gap: 6px;
    row-gap: 2px;
    position: static;
    height: auto;
  }

  .co-temp-tick-low,
  .co-temp-tick-mid,
  .co-temp-tick-high {
    position: static;
    transform: none;
  }
}

@media (max-width: 480px) {
  .co-param-name-row {
    flex-direction: column;
    align-items: stretch;
    gap: 4px;
  }

  .co-preset-grid {
    grid-template-columns: 1fr;
  }
}
</style>

<style>
body .ant-select-dropdown.co-engine-select-dropdown {
  min-width: min(296px, calc(100vw - 24px)) !important;
  max-width: min(360px, calc(100vw - 24px));
}

body .ant-select-dropdown.co-engine-select-dropdown .ant-select-item-option-content {
  white-space: normal;
}

body .ant-select-dropdown.co-engine-select-dropdown .co-engine-opt-row {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 2px 0;
  min-width: 0;
}

body .ant-select-dropdown.co-engine-select-dropdown .co-engine-opt-label {
  font-size: 12.5px;
  font-weight: 500;
  line-height: 1.35;
  color: var(--co-text);
}

body .ant-select-dropdown.co-engine-select-dropdown .co-engine-opt-sub {
  font-size: 11px;
  line-height: 1.35;
  color: var(--co-muted);
  white-space: normal;
  overflow-wrap: anywhere;
}

body .ant-select-dropdown.co-engine-select-dropdown .ant-select-item-option-disabled .co-engine-opt-label,
body .ant-select-dropdown.co-engine-select-dropdown .ant-select-item-option-disabled .co-engine-opt-sub {
  color: inherit;
  opacity: 0.72;
}
</style>
