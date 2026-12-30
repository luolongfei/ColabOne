<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Input as AInput,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Select as ASelect,
  SelectOption as ASelectOption,
  Switch as ASwitch,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhCheckCircle,
  PhKey,
  PhPlugsConnected,
  PhShieldCheck,
  PhSpinnerGap,
  PhTrash,
} from "@phosphor-icons/vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import {
  colabOneCommand,
  isColabOneWebRuntime,
  isColabOneWorkflowShareActive,
} from "./api";
import { registerColabOneOverlayBack } from "./colabOneMobileHistory";
import { scheduleColabOneScrollBanner } from "./colabOneScrollBanner";
import ColabOneSecretInput from "./ColabOneSecretInput.vue";
import type { ColabOneToastKind } from "./colabOneToast";
import { t } from "./i18n";
import type { ColabOneAIProvidersState } from "./types";

const COLABONE_CUSTOM_MODEL_OPTION = "__custom__";

const COLABONE_DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1";
const COLABONE_DEFAULT_OPENAI_TEXT_MODEL = "gpt-6.3-astra";
const COLABONE_DEFAULT_OPENAI_IMAGE_MODEL = "gpt-image-2";

const COLABONE_DEFAULT_VOLC_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3";
const COLABONE_DEFAULT_VOLC_IMAGE_MODEL = "doubao-seedream-5-5-261028";

const COLABONE_OPENAI_TEXT_MODEL_OPTIONS = [
  "gpt-6.3-astra",
  "gpt-6.2-astra",
  "gpt-6.2-sol",
  "gpt-6.1-sol",
  "gpt-6-sol",
  "gpt-6-luna",
  "gpt-6.1-terra",
] as const;

const COLABONE_OPENAI_IMAGE_MODEL_OPTIONS = [
  "gpt-image-2",
  "gpt-image-2.6-sunburst",
  "gpt-image-2.6-flare",
  "gpt-image-2.5-sunburst",
  "gpt-image-2.5-flare",
  "gpt-image-1.5",
] as const;

const COLABONE_VOLC_IMAGE_MODEL_OPTIONS = [
  "doubao-seedream-5-5-261028",
  "doubao-seedream-5-0-260128",
  "doubao-seedream-5-0-lite",
  "doubao-seedream-4-5-251128",
] as const;

const props = defineProps<{
  open: boolean;
  providers?: ColabOneAIProvidersState | null;
  initialProvider?: "openai" | "volcengine";
  allowShareHostKeys?: boolean;
}>();

const emit = defineEmits<{
  "update:open": [boolean];
  updated: [ColabOneAIProvidersState];
  "share-policy-updated": [boolean];
  notify: [string, ColabOneToastKind?];
}>();

type ProviderTab = "volcengine" | "openai";

const activeTab = ref<ProviderTab>("volcengine");
const localProviders = ref<ColabOneAIProvidersState | null>(null);

const openaiBaseURL = ref(COLABONE_DEFAULT_OPENAI_BASE_URL);
const openaiKey = ref("");
const openaiTextModelPreset = ref<string>(COLABONE_DEFAULT_OPENAI_TEXT_MODEL);
const openaiTextModelCustom = ref("");
const openaiImageModelPreset = ref<string>(COLABONE_DEFAULT_OPENAI_IMAGE_MODEL);
const openaiImageModelCustom = ref("");

const volcBaseURL = ref(COLABONE_DEFAULT_VOLC_BASE_URL);
const volcKey = ref("");
const volcImageModelPreset = ref<string>(COLABONE_DEFAULT_VOLC_IMAGE_MODEL);
const volcImageModelCustom = ref("");

const isOpenaiTextModelCustom = computed(
  () => openaiTextModelPreset.value === COLABONE_CUSTOM_MODEL_OPTION,
);
const openaiTextModel = computed(() =>
  isOpenaiTextModelCustom.value
    ? openaiTextModelCustom.value.trim()
    : openaiTextModelPreset.value,
);

const isOpenaiImageModelCustom = computed(
  () => openaiImageModelPreset.value === COLABONE_CUSTOM_MODEL_OPTION,
);
const openaiImageModel = computed(() =>
  isOpenaiImageModelCustom.value
    ? openaiImageModelCustom.value.trim()
    : openaiImageModelPreset.value,
);

const isVolcImageModelCustom = computed(
  () => volcImageModelPreset.value === COLABONE_CUSTOM_MODEL_OPTION,
);
const volcImageModel = computed(() =>
  isVolcImageModelCustom.value
    ? volcImageModelCustom.value.trim()
    : volcImageModelPreset.value,
);

const saving = ref(false);
const testing = ref(false);
const clearing = ref(false);
const loading = ref(false);
const savingSharePolicy = ref(false);
const localAllowShareHostKeys = ref(Boolean(props.allowShareHostKeys));
watch(
  () => props.allowShareHostKeys,
  (next) => {
    if (typeof next === "boolean") {
      localAllowShareHostKeys.value = next;
    }
  },
);
const isShareMode = computed(
  () =>
    typeof isColabOneWorkflowShareActive === "function" &&
    isColabOneWorkflowShareActive(),
);
const webRuntime = computed(
  () => isColabOneWebRuntime() && !isShareMode.value,
);
const busy = computed(
  () => saving.value || testing.value || clearing.value || savingSharePolicy.value,
);
let session = 0;
let disposed = false;
const statusBanner = ref<{ tone: "success" | "error"; text: string } | null>(
  null,
);
const statusBannerRef = ref<HTMLElement | null>(null);
let cancelBannerScroll: (() => void) | null = null;
let releaseProviderBack: (() => void) | null = null;

watch(
  () => statusBanner.value,
  (next) => {
    cancelBannerScroll?.();
    cancelBannerScroll = null;
    if (!next) return;
    cancelBannerScroll = scheduleColabOneScrollBanner(
      () => statusBannerRef.value,
      { topGapPx: 18, bottomGapPx: 16 },
    );
  },
  { flush: "post" },
);

onBeforeUnmount(() => {
  disposed = true;
  session++;
  releaseProviderBack?.();
  releaseProviderBack = null;
  cancelBannerScroll?.();
  cancelBannerScroll = null;
  openaiKey.value = "";
  volcKey.value = "";
});

const effectiveProviders = computed<ColabOneAIProvidersState | null>(
  () => localProviders.value || props.providers || null,
);

const openaiSummary = computed(() => effectiveProviders.value?.openai || null);
const volcSummary = computed(
  () => effectiveProviders.value?.volcengine || null,
);
const activeSummary = computed(() =>
  activeTab.value === "openai" ? openaiSummary.value : volcSummary.value,
);
const activeUsingHostKey = computed(() =>
  Boolean(isShareMode.value && activeSummary.value?.using_host_key),
);
const activeKeyInputDraft = computed(() =>
  activeTab.value === "openai" ? openaiKey.value.trim() : volcKey.value.trim(),
);
const canClearActiveProvider = computed(() => {
  if (isShareMode.value) {
    return Boolean(activeSummary.value?.has_api_key);
  }
  return true;
});

function applyModelSelection(
  raw: string | undefined,
  presets: readonly string[],
  fallback: string,
  presetRef: { value: string },
  customRef: { value: string },
) {
  const trimmed = (raw || "").trim();
  if (!trimmed) {
    presetRef.value = fallback;
    customRef.value = "";
    return;
  }
  if (presets.includes(trimmed)) {
    presetRef.value = trimmed;
    customRef.value = "";
    return;
  }
  presetRef.value = COLABONE_CUSTOM_MODEL_OPTION;
  customRef.value = trimmed;
}

function hydrateFormFromSummary(
  state: ColabOneAIProvidersState | null,
  provider?: ProviderTab,
) {
  if (!provider || provider === "openai") {
    const oa = state?.openai;
    openaiBaseURL.value = oa?.base_url || COLABONE_DEFAULT_OPENAI_BASE_URL;
    applyModelSelection(
      oa?.text_model,
      COLABONE_OPENAI_TEXT_MODEL_OPTIONS,
      COLABONE_DEFAULT_OPENAI_TEXT_MODEL,
      openaiTextModelPreset,
      openaiTextModelCustom,
    );
    applyModelSelection(
      oa?.image_model,
      COLABONE_OPENAI_IMAGE_MODEL_OPTIONS,
      COLABONE_DEFAULT_OPENAI_IMAGE_MODEL,
      openaiImageModelPreset,
      openaiImageModelCustom,
    );
    openaiKey.value = "";
  }
  if (!provider || provider === "volcengine") {
    const vc = state?.volcengine;
    volcBaseURL.value = vc?.base_url || COLABONE_DEFAULT_VOLC_BASE_URL;
    applyModelSelection(
      vc?.image_model,
      COLABONE_VOLC_IMAGE_MODEL_OPTIONS,
      COLABONE_DEFAULT_VOLC_IMAGE_MODEL,
      volcImageModelPreset,
      volcImageModelCustom,
    );
    volcKey.value = "";
  }
}

watch(
  () => props.open,
  async (isOpen) => {
    const currentSession = ++session;
    releaseProviderBack?.();
    releaseProviderBack = null;
    openaiKey.value = "";
    volcKey.value = "";
    loading.value = false;
    saving.value = false;
    testing.value = false;
    clearing.value = false;
    savingSharePolicy.value = false;
    if (!isOpen) {
      cancelBannerScroll?.();
      cancelBannerScroll = null;
      return;
    }
    releaseProviderBack = registerColabOneOverlayBack(() => {
      if (busy.value) return false;
      closeModal();
    });
    statusBanner.value = null;
    localProviders.value = props.providers || null;
    if (props.initialProvider) {
      activeTab.value = props.initialProvider;
    }
    hydrateFormFromSummary(props.providers || null);
    const originalOpenai = JSON.stringify(buildPayload("openai"));
    const originalVolc = JSON.stringify(buildPayload("volcengine"));
    loading.value = true;
    try {
      const res = await colabOneCommand<{
        ok?: boolean;
        providers?: ColabOneAIProvidersState;
        allow_share_host_ai_keys?: boolean;
      }>("ai.providers.get");
      if (disposed || currentSession !== session) return;
      if (
        !isShareMode.value &&
        typeof res?.allow_share_host_ai_keys === "boolean"
      ) {
        localAllowShareHostKeys.value = res.allow_share_host_ai_keys;
      }
      if (res?.providers) {
        localProviders.value = res.providers;
        if (originalOpenai === JSON.stringify(buildPayload("openai"))) {
          hydrateFormFromSummary(res.providers, "openai");
        }
        if (originalVolc === JSON.stringify(buildPayload("volcengine"))) {
          hydrateFormFromSummary(res.providers, "volcengine");
        }
      }
    } catch {
      // Keep snapshot summary on transient error
    } finally {
      if (currentSession === session) loading.value = false;
    }
  },
  { immediate: true },
);

function closeModal(force = false) {
  if (!force && busy.value) return;
  emit("update:open", false);
}

function validateCustomModels(pid: ProviderTab): string | null {
  if (pid === "openai") {
    if (isOpenaiTextModelCustom.value && !openaiTextModelCustom.value.trim()) {
      return t("comfy.aiProviderCustomModelRequired");
    }
    if (
      isOpenaiImageModelCustom.value &&
      !openaiImageModelCustom.value.trim()
    ) {
      return t("comfy.aiProviderCustomModelRequired");
    }
    return null;
  }
  if (isVolcImageModelCustom.value && !volcImageModelCustom.value.trim()) {
    return t("comfy.aiProviderCustomModelRequired");
  }
  return null;
}

function buildPayload(pid: ProviderTab): Record<string, unknown> {
  if (pid === "openai") {
    return {
      provider_id: "openai",
      base_url: openaiBaseURL.value.trim(),
      api_key: openaiKey.value.trim(),
      text_model: openaiTextModel.value,
      image_model: openaiImageModel.value,
    };
  }
  return {
    provider_id: "volcengine",
    base_url: volcBaseURL.value.trim(),
    api_key: volcKey.value.trim(),
    image_model: volcImageModel.value,
  };
}

async function handleSave() {
  if (busy.value || loading.value || webRuntime.value) return;
  const currentSession = session;
  const provider = activeTab.value;
  const customErr = validateCustomModels(provider);
  if (customErr) {
    statusBanner.value = { tone: "error", text: customErr };
    return;
  }
  saving.value = true;
  statusBanner.value = null;
  try {
    const res = await colabOneCommand<{
      ok?: boolean;
      providers?: ColabOneAIProvidersState;
    }>("ai.providers.save", buildPayload(provider));
    if (!res?.providers) throw new Error(t("comfy.aiProviderResponseInvalid"));
    if (disposed) return;
    emit("updated", res.providers);
    if (disposed || currentSession !== session) return;
    localProviders.value = res.providers;
    hydrateFormFromSummary(res.providers, provider);
    emit("notify", t("comfy.aiProviderSavedSuccess"), "success");
    closeModal(true);
  } catch (err: unknown) {
    if (disposed || currentSession !== session) return;
    statusBanner.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    if (currentSession === session) {
      saving.value = false;
    }
  }
}

async function handleToggleAllowShareHostKeys(next: boolean) {
  if (isShareMode.value || savingSharePolicy.value) return;
  const currentSession = session;
  const prev = localAllowShareHostKeys.value;
  localAllowShareHostKeys.value = next;
  savingSharePolicy.value = true;
  statusBanner.value = null;
  try {
    await colabOneCommand("settings.save", {
      allow_share_host_ai_keys: next,
    });
    if (disposed) return;
    emit("share-policy-updated", next);
    emit(
      "notify",
      next
        ? t("comfy.aiProviderAllowShareHostKeysToastOn")
        : t("comfy.aiProviderAllowShareHostKeysToastOff"),
      "success",
    );
  } catch (err: unknown) {
    if (disposed || currentSession !== session) return;
    localAllowShareHostKeys.value = prev;
    statusBanner.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    if (currentSession === session) {
      savingSharePolicy.value = false;
    }
  }
}

async function handleTest() {
  if (busy.value || loading.value) return;
  const currentSession = session;
  const testHostSharedOnly =
    activeUsingHostKey.value && !activeKeyInputDraft.value;
  if (!webRuntime.value && !testHostSharedOnly) {
    const customErr = validateCustomModels(activeTab.value);
    if (customErr) {
      statusBanner.value = { tone: "error", text: customErr };
      return;
    }
  }
  testing.value = true;
  statusBanner.value = null;
  try {
    const res = await colabOneCommand<{
      ok?: boolean;
      latency_ms?: number;
    }>(
      "ai.providers.test",
      webRuntime.value || testHostSharedOnly
        ? { provider_id: activeTab.value }
        : buildPayload(activeTab.value),
    );
    if (disposed || currentSession !== session) return;
    if (res?.ok !== true) throw new Error(t("comfy.aiProviderResponseInvalid"));
    statusBanner.value = {
      tone: "success",
      text: t("comfy.aiProviderTestSuccess", {
        ms: String(res?.latency_ms ?? 0),
      }),
    };
  } catch (err: unknown) {
    if (disposed || currentSession !== session) return;
    statusBanner.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    if (currentSession === session) {
      testing.value = false;
    }
  }
}

async function handleClear() {
  if (
    busy.value ||
    loading.value ||
    webRuntime.value ||
    !canClearActiveProvider.value
  ) {
    return;
  }
  const currentSession = session;
  const provider = activeTab.value;
  clearing.value = true;
  statusBanner.value = null;
  try {
    const res = await colabOneCommand<{
      ok?: boolean;
      providers?: ColabOneAIProvidersState;
    }>("ai.providers.clear", { provider_id: provider });
    if (!res?.providers) throw new Error(t("comfy.aiProviderResponseInvalid"));
    if (disposed) return;
    emit("updated", res.providers);
    if (disposed || currentSession !== session) return;
    if (res?.providers) {
      localProviders.value = res.providers;
      hydrateFormFromSummary(res.providers, provider);
    }
    statusBanner.value = {
      tone: "success",
      text: t("comfy.aiProviderClearedSuccess"),
    };
  } catch (err: unknown) {
    if (disposed || currentSession !== session) return;
    statusBanner.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    if (currentSession === session) {
      clearing.value = false;
    }
  }
}
</script>

<template>
  <AModal
    :open="open"
    :width="640"
    :centered="true"
    :footer="null"
    :closable="!busy"
    :mask-closable="!busy"
    :keyboard="!busy"
    :z-index="1105"
    destroy-on-close
    wrap-class-name="co-ai-provider-modal-wrap"
    @cancel="closeModal()"
  >
    <template #title>
      <div class="co-aip-head">
        <PhKey :size="18" weight="duotone" class="co-aip-head-icon" />
        <span>{{ t("comfy.aiProviderModalTitle") }}</span>
      </div>
    </template>

    <div class="co-aip-body" data-testid="ai-provider-config-modal">
      <div class="co-aip-scroll">
        <div class="co-aip-privacy-strip">
        <PhShieldCheck :size="15" weight="fill" class="co-aip-privacy-icon" />
        <span>{{
          isShareMode
            ? t("workflowShare.guestApiPrivacyNote")
            : t("comfy.aiProviderPrivacyNote")
        }}</span>
      </div>

      <AAlert
        v-if="webRuntime"
        type="info"
        show-icon
        :message="t('comfy.aiProviderDesktopOnly')"
      />

      <!-- Admin Global Switch: Allow/Block Shared Workflows Using Admin API Keys -->
      <div
        v-if="!isShareMode"
        class="co-aip-share-policy-card"
        :class="{ 'is-allowed': localAllowShareHostKeys }"
        data-testid="ai-provider-share-host-keys-card"
      >
        <div class="co-aip-share-policy-copy">
          <div class="co-aip-share-policy-title-row">
            <span class="co-aip-share-policy-title">
              {{ t("comfy.aiProviderAllowShareHostKeysTitle") }}
            </span>
            <ATag
              :color="localAllowShareHostKeys ? 'success' : 'default'"
              :bordered="false"
              class="co-aip-status-tag"
            >
              {{
                localAllowShareHostKeys
                  ? t("comfy.aiProviderAllowShareHostKeysOn")
                  : t("comfy.aiProviderAllowShareHostKeysOff")
              }}
            </ATag>
          </div>
          <span class="co-aip-share-policy-desc">
            {{ t("comfy.aiProviderAllowShareHostKeysDesc") }}
          </span>
        </div>
        <ASwitch
          :checked="localAllowShareHostKeys"
          :loading="savingSharePolicy"
          :disabled="busy || loading"
          data-testid="ai-provider-allow-share-host-keys-switch"
          @change="(val) => handleToggleAllowShareHostKeys(Boolean(val))"
        />
      </div>

      <div class="co-aip-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          :disabled="busy"
          class="co-aip-tab"
          :class="{ 'is-active': activeTab === 'volcengine' }"
          :aria-selected="activeTab === 'volcengine'"
          data-testid="ai-provider-tab-volcengine"
          @click="
            activeTab = 'volcengine';
            statusBanner = null;
          "
        >
          <span class="co-aip-tab-main">
            <ColabOneBrandIcon name="volcengine" :size="16" />
            <span>{{ t("comfy.aiProviderVolcTitle") }}</span>
          </span>
          <ATag
            v-if="isShareMode && volcSummary?.using_host_key"
            color="processing"
            class="co-aip-status-tag"
          >
            {{ t("comfy.aiProviderHostSharedBadge") }}
          </ATag>
          <ATag
            v-else-if="volcSummary?.configured"
            color="success"
            class="co-aip-status-tag"
          >
            {{ t("comfy.aiProviderConfiguredBadge") }}
          </ATag>
          <ATag v-else class="co-aip-status-tag">
            {{ t("comfy.aiProviderUnconfiguredBadge") }}
          </ATag>
        </button>

        <button
          type="button"
          role="tab"
          :disabled="busy"
          class="co-aip-tab"
          :class="{ 'is-active': activeTab === 'openai' }"
          :aria-selected="activeTab === 'openai'"
          data-testid="ai-provider-tab-openai"
          @click="
            activeTab = 'openai';
            statusBanner = null;
          "
        >
          <span class="co-aip-tab-main">
            <ColabOneBrandIcon name="openai" :size="16" />
            <span>{{ t("comfy.aiProviderOpenAITitle") }}</span>
          </span>
          <ATag
            v-if="isShareMode && openaiSummary?.using_host_key"
            color="processing"
            class="co-aip-status-tag"
          >
            {{ t("comfy.aiProviderHostSharedBadge") }}
          </ATag>
          <ATag
            v-else-if="openaiSummary?.configured"
            color="success"
            class="co-aip-status-tag"
          >
            {{ t("comfy.aiProviderConfiguredBadge") }}
          </ATag>
          <ATag v-else class="co-aip-status-tag">
            {{ t("comfy.aiProviderUnconfiguredBadge") }}
          </ATag>
        </button>
      </div>

      <AAlert
        v-if="activeUsingHostKey"
        type="info"
        show-icon
        :message="t('workflowShare.guestUsingHostKeyBanner')"
        class="co-aip-host-shared-alert"
        data-testid="ai-provider-host-shared-banner"
      />

      <!-- Volcengine Ark (Seedream) Form -->
      <div v-if="activeTab === 'volcengine'" class="co-aip-form">
        <p class="co-aip-desc">{{ t("comfy.aiProviderVolcDesc") }}</p>

        <div class="co-aip-field">
          <label class="co-aip-label" for="co-aip-volc-url">
            {{ t("comfy.aiProviderBaseUrlLabel") }}
          </label>
          <AInput
            :disabled="busy || webRuntime"
            id="co-aip-volc-url"
            v-model:value="volcBaseURL"
            placeholder="https://ark.cn-beijing.volces.com/api/v3"
          />
        </div>

        <div class="co-aip-field">
          <label class="co-aip-label" for="co-aip-volc-key">
            {{ t("comfy.aiProviderApiKeyLabel") }}
            <span v-if="volcSummary?.masked_api_key" class="co-aip-saved-hint">
              ({{ volcSummary.masked_api_key }})
            </span>
          </label>
          <ColabOneSecretInput
            :disabled="busy || webRuntime"
            id="co-aip-volc-key"
            v-model:value="volcKey"
            :has-saved="Boolean(volcSummary?.has_api_key)"
            :placeholder="
              isShareMode && volcSummary?.using_host_key
                ? t('workflowShare.guestHostKeyInputPlaceholder')
                : t('comfy.aiProviderKeyPlaceholder')
            "
            :saved-placeholder="t('comfy.aiProviderKeySavedPlaceholder')"
            input-test-id="ai-provider-volc-key-input"
          />
        </div>

        <div class="co-aip-field">
          <label class="co-aip-label" for="co-aip-volc-img-model">
            {{ t("comfy.aiProviderImageModelLabel") }}
          </label>
          <ASelect
            id="co-aip-volc-img-model"
            v-model:value="volcImageModelPreset"
            :disabled="busy || webRuntime"
            :aria-label="t('comfy.aiProviderImageModelLabel')"
            :dropdown-match-select-width="false"
            class="co-aip-select"
            data-testid="ai-provider-volc-image-model-select"
          >
            <ASelectOption
              v-for="modelId in COLABONE_VOLC_IMAGE_MODEL_OPTIONS"
              :key="modelId"
              :value="modelId"
            >
              {{ modelId }}
            </ASelectOption>
            <ASelectOption :value="COLABONE_CUSTOM_MODEL_OPTION">
              {{ t("comfy.aiProviderCustomModelOption") }}
            </ASelectOption>
          </ASelect>
          <AInput
            v-if="isVolcImageModelCustom"
            id="co-aip-volc-img-model-custom"
            v-model:value="volcImageModelCustom"
            :disabled="busy || webRuntime"
            :placeholder="t('comfy.aiProviderCustomVolcImgPlaceholder')"
            class="co-aip-custom-model-input"
            data-testid="ai-provider-volc-image-model-custom-input"
          />
          <span class="co-aip-field-hint">{{
            t("comfy.aiProviderVolcModelHint")
          }}</span>
        </div>
      </div>

      <!-- OpenAI Official API Form -->
      <div v-else class="co-aip-form">
        <p class="co-aip-desc">{{ t("comfy.aiProviderOpenAIDesc") }}</p>

        <div class="co-aip-field">
          <label class="co-aip-label" for="co-aip-openai-url">
            {{ t("comfy.aiProviderBaseUrlLabel") }}
          </label>
          <AInput
            :disabled="busy || webRuntime"
            id="co-aip-openai-url"
            v-model:value="openaiBaseURL"
            placeholder="https://api.openai.com/v1"
          />
        </div>

        <div class="co-aip-field">
          <label class="co-aip-label" for="co-aip-openai-key">
            {{ t("comfy.aiProviderApiKeyLabel") }}
            <span
              v-if="openaiSummary?.masked_api_key"
              class="co-aip-saved-hint"
            >
              ({{ openaiSummary.masked_api_key }})
            </span>
          </label>
          <ColabOneSecretInput
            :disabled="busy || webRuntime"
            id="co-aip-openai-key"
            v-model:value="openaiKey"
            :has-saved="Boolean(openaiSummary?.has_api_key)"
            :placeholder="
              isShareMode && openaiSummary?.using_host_key
                ? t('workflowShare.guestHostKeyInputPlaceholder')
                : t('comfy.aiProviderKeyPlaceholder')
            "
            :saved-placeholder="t('comfy.aiProviderKeySavedPlaceholder')"
            input-test-id="ai-provider-openai-key-input"
          />
        </div>

        <div class="co-aip-field-row">
          <div class="co-aip-field">
            <label class="co-aip-label" for="co-aip-openai-text-model">
              {{ t("comfy.aiProviderTextModelLabel") }}
            </label>
            <ASelect
              id="co-aip-openai-text-model"
              v-model:value="openaiTextModelPreset"
              :disabled="busy || webRuntime"
              :aria-label="t('comfy.aiProviderTextModelLabel')"
              :dropdown-match-select-width="false"
              class="co-aip-select"
              data-testid="ai-provider-openai-text-model-select"
            >
              <ASelectOption
                v-for="modelId in COLABONE_OPENAI_TEXT_MODEL_OPTIONS"
                :key="modelId"
                :value="modelId"
              >
                {{ modelId }}
              </ASelectOption>
              <ASelectOption :value="COLABONE_CUSTOM_MODEL_OPTION">
                {{ t("comfy.aiProviderCustomModelOption") }}
              </ASelectOption>
            </ASelect>
            <AInput
              v-if="isOpenaiTextModelCustom"
              id="co-aip-openai-text-model-custom"
              v-model:value="openaiTextModelCustom"
              :disabled="busy || webRuntime"
              :placeholder="t('comfy.aiProviderCustomTextModelPlaceholder')"
              class="co-aip-custom-model-input"
              data-testid="ai-provider-openai-text-model-custom-input"
            />
            <span class="co-aip-field-hint">{{
              t("comfy.aiProviderTextModelHint")
            }}</span>
          </div>

          <div class="co-aip-field">
            <label class="co-aip-label" for="co-aip-openai-img-model">
              {{ t("comfy.aiProviderImageModelLabel") }}
            </label>
            <ASelect
              id="co-aip-openai-img-model"
              v-model:value="openaiImageModelPreset"
              :disabled="busy || webRuntime"
              :aria-label="t('comfy.aiProviderImageModelLabel')"
              :dropdown-match-select-width="false"
              class="co-aip-select"
              data-testid="ai-provider-openai-image-model-select"
            >
              <ASelectOption
                v-for="modelId in COLABONE_OPENAI_IMAGE_MODEL_OPTIONS"
                :key="modelId"
                :value="modelId"
              >
                {{ modelId }}
              </ASelectOption>
              <ASelectOption :value="COLABONE_CUSTOM_MODEL_OPTION">
                {{ t("comfy.aiProviderCustomModelOption") }}
              </ASelectOption>
            </ASelect>
            <AInput
              v-if="isOpenaiImageModelCustom"
              id="co-aip-openai-img-model-custom"
              v-model:value="openaiImageModelCustom"
              :disabled="busy || webRuntime"
              :placeholder="t('comfy.aiProviderCustomOpenAIImgPlaceholder')"
              class="co-aip-custom-model-input"
              data-testid="ai-provider-openai-image-model-custom-input"
            />
            <span class="co-aip-field-hint">{{
              t("comfy.aiProviderOpenAIImgHint")
            }}</span>
          </div>
        </div>
      </div>

      <div
        v-if="statusBanner"
        ref="statusBannerRef"
        class="co-aip-alert-wrap"
        data-testid="ai-provider-status-banner"
      >
        <AAlert
          :type="statusBanner.tone"
          show-icon
          :message="statusBanner.text"
          class="co-aip-alert"
        />
      </div>
      </div>

      <div class="co-aip-actions">
        <APopconfirm
          v-if="canClearActiveProvider && !busy && !loading && !webRuntime"
          placement="topLeft"
          :title="t('comfy.aiProviderClearBtn')"
          :ok-text="t('common.clear')"
          :cancel-text="t('common.cancel')"
          :ok-button-props="{ danger: true }"
          @confirm="handleClear"
        >
          <AButton
            danger
            type="text"
            :loading="clearing"
          >
            <template #icon>
              <PhTrash :size="14" />
            </template>
            {{ t("comfy.aiProviderClearBtn") }}
          </AButton>
        </APopconfirm>
        <AButton
          v-else
          danger
          type="text"
          :loading="clearing"
          disabled
        >
          <template #icon>
            <PhTrash :size="14" />
          </template>
          {{ t("comfy.aiProviderClearBtn") }}
        </AButton>

        <div class="co-aip-actions-right">
          <AButton
            :loading="testing"
            :disabled="busy || loading"
            data-testid="ai-provider-test-btn"
            @click="handleTest"
          >
            <template #icon>
              <PhSpinnerGap v-if="testing" :size="14" class="co-spin" />
              <PhPlugsConnected v-else :size="14" />
            </template>
            {{ t("comfy.aiProviderTestBtn") }}
          </AButton>
          <AButton
            type="primary"
            :loading="saving"
            :disabled="busy || loading || webRuntime"
            data-testid="ai-provider-save-btn"
            @click="handleSave"
          >
            <template #icon>
              <PhCheckCircle :size="14" />
            </template>
            {{ t("comfy.aiProviderSaveBtn") }}
          </AButton>
        </div>
      </div>
    </div>
  </AModal>
</template>

<style scoped>
:global(.co-ai-provider-modal-wrap .ant-modal-body) {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.co-aip-head {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

.co-aip-head-icon {
  color: var(--co-accent);
}

.co-aip-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-aip-scroll {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  padding-right: 4px;
}

.co-aip-privacy-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
  font-size: 12px;
  color: var(--co-secondary-text);
  min-width: 0;
}

.co-aip-privacy-strip > span {
  min-width: 0;
  overflow-wrap: anywhere;
}

.co-aip-privacy-icon {
  color: var(--co-success);
  flex-shrink: 0;
}

.co-aip-share-policy-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
}

.co-aip-share-policy-card.is-allowed {
  border-color: color-mix(in srgb, var(--co-success) 36%, var(--co-border));
  background: color-mix(in srgb, var(--co-success) 6%, transparent);
}

.co-aip-share-policy-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.co-aip-share-policy-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.co-aip-share-policy-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
}

.co-aip-share-policy-desc {
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-secondary-text);
}

.co-aip-host-shared-alert {
  font-size: 12px;
}

.co-aip-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  width: 100%;
  min-width: 0;
}

.co-aip-tab {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  text-align: left;
  overflow: hidden;
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.co-aip-tab:hover {
  border-color: var(--co-accent);
}

.co-aip-tab.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-aip-tab-main {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: 1 1 auto;
  min-width: 0;
  text-align: left;
  font-weight: 600;
  font-size: 13px;
}

.co-aip-tab-main :deep(svg),
.co-aip-tab-main :deep(.co-brand-mark),
.co-aip-tab-main :deep(.co-brand-mark-badge) {
  flex-shrink: 0;
}

.co-aip-tab-main > span:not(.co-brand-mark-badge) {
  min-width: 0;
  overflow-wrap: anywhere;
  line-height: 1.35;
}

.co-aip-status-tag {
  flex-shrink: 0;
  margin-inline-end: 0;
  font-size: 11px;
}

.co-aip-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.co-aip-desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--co-secondary-text);
}

.co-aip-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
  max-width: 100%;
}

.co-aip-field-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  align-items: start;
  min-width: 0;
}

.co-aip-select {
  width: 100%;
  min-width: 0;
  max-width: 100%;
}

.co-aip-custom-model-input {
  margin-top: 2px;
}

.co-aip-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
  overflow-wrap: anywhere;
}

.co-aip-saved-hint {
  font-weight: 400;
  font-family: var(--co-font-mono, monospace);
  color: var(--co-secondary-text);
  font-size: 11.5px;
  margin-left: 6px;
}

.co-aip-field-hint {
  font-size: 11.5px;
  color: var(--co-muted);
  overflow-wrap: anywhere;
}

.co-aip-alert-wrap {
  flex-shrink: 0;
}

.co-aip-alert {
  margin-top: 2px;
}

.co-aip-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--co-border);
  flex-shrink: 0;
  min-width: 0;
}

.co-aip-actions-right {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  .co-aip-scroll {
    padding-right: 0;
  }
}

@media (max-width: 600px) {
  .co-aip-tabs {
    grid-template-columns: 1fr;
    gap: 8px;
  }

  .co-aip-field-row {
    grid-template-columns: 1fr;
    gap: 12px;
  }
}

@media (max-width: 560px) {
  .co-aip-actions {
    flex-direction: column-reverse;
    align-items: stretch;
    gap: 8px;
  }

  .co-aip-actions > :deep(.ant-btn) {
    align-self: center;
    max-width: 100%;
  }

  .co-aip-actions-right {
    display: flex;
    flex-wrap: nowrap;
    width: 100%;
    gap: 8px;
  }

  .co-aip-actions-right :deep(.ant-btn) {
    flex: 1 1 0;
    min-width: 0;
    overflow: hidden;
  }

  .co-aip-actions-right :deep(
    .ant-btn > span:not(.ant-btn-icon):not(.ant-btn-loading-icon)
  ) {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.co-spin {
  animation: co-aip-spin 1s linear infinite;
}

@keyframes co-aip-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
