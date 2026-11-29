<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Input as AInput,
  Modal as AModal,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhCheckCircle,
  PhCloudCheck,
  PhKey,
  PhPlugsConnected,
  PhShieldCheck,
  PhSparkle,
  PhSpinnerGap,
  PhTrash,
} from "@phosphor-icons/vue";
import { colabOneCommand, isColabOneWebRuntime } from "./api";
import ColabOneSecretInput from "./ColabOneSecretInput.vue";
import { t } from "./i18n";
import type { ColabOneAIProvidersState } from "./types";

const props = defineProps<{
  open: boolean;
  providers?: ColabOneAIProvidersState | null;
  initialProvider?: "openai" | "volcengine";
}>();

const emit = defineEmits<{
  "update:open": [boolean];
  updated: [ColabOneAIProvidersState];
}>();

type ProviderTab = "volcengine" | "openai";

const activeTab = ref<ProviderTab>("volcengine");
const localProviders = ref<ColabOneAIProvidersState | null>(null);

const openaiBaseURL = ref("https://api.openai.com/v1");
const openaiKey = ref("");
const openaiTextModel = ref("gpt-5-nano");
const openaiImageModel = ref("gpt-image-2");

const volcBaseURL = ref("https://ark.cn-beijing.volces.com/api/v3");
const volcKey = ref("");
const volcImageModel = ref("doubao-seedream-5-5-261028");

const saving = ref(false);
const testing = ref(false);
const clearing = ref(false);
const loading = ref(false);
const webRuntime = computed(() => isColabOneWebRuntime());
const busy = computed(() => saving.value || testing.value || clearing.value);
let session = 0;
let disposed = false;
const statusBanner = ref<{ tone: "success" | "error"; text: string } | null>(
  null,
);

onBeforeUnmount(() => {
  disposed = true;
  session++;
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

function hydrateFormFromSummary(
  state: ColabOneAIProvidersState | null,
  provider?: ProviderTab,
) {
  if (!state) return;
  if (state.openai && (!provider || provider === "openai")) {
    openaiBaseURL.value = state.openai.base_url || "https://api.openai.com/v1";
    openaiTextModel.value = state.openai.text_model || "gpt-5-nano";
    openaiImageModel.value = state.openai.image_model || "gpt-image-2";
    openaiKey.value = "";
  }
  if (state.volcengine && (!provider || provider === "volcengine")) {
    volcBaseURL.value =
      state.volcengine.base_url || "https://ark.cn-beijing.volces.com/api/v3";
    volcImageModel.value =
      state.volcengine.image_model || "doubao-seedream-5-5-261028";
    volcKey.value = "";
  }
}

watch(
  () => props.open,
  async (isOpen) => {
    const currentSession = ++session;
    openaiKey.value = "";
    volcKey.value = "";
    loading.value = false;
    if (!isOpen) return;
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
      }>("ai.providers.get");
      if (disposed || currentSession !== session) return;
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

function closeModal() {
  emit("update:open", false);
}

function buildPayload(pid: ProviderTab): Record<string, unknown> {
  if (pid === "openai") {
    return {
      provider_id: "openai",
      base_url: openaiBaseURL.value.trim(),
      api_key: openaiKey.value.trim(),
      text_model: openaiTextModel.value.trim(),
      image_model: openaiImageModel.value.trim(),
    };
  }
  return {
    provider_id: "volcengine",
    base_url: volcBaseURL.value.trim(),
    api_key: volcKey.value.trim(),
    image_model: volcImageModel.value.trim(),
  };
}

async function handleSave() {
  if (busy.value || loading.value || webRuntime.value) return;
  const currentSession = session;
  const provider = activeTab.value;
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
    if (res?.providers) {
      localProviders.value = res.providers;
      hydrateFormFromSummary(res.providers, provider);
    }
    statusBanner.value = {
      tone: "success",
      text: t("comfy.aiProviderSavedSuccess"),
    };
  } catch (err: unknown) {
    if (disposed || currentSession !== session) return;
    statusBanner.value = {
      tone: "error",
      text: err instanceof Error ? err.message : String(err),
    };
  } finally {
    saving.value = false;
  }
}

async function handleTest() {
  if (busy.value || loading.value) return;
  const currentSession = session;
  testing.value = true;
  statusBanner.value = null;
  try {
    const res = await colabOneCommand<{
      ok?: boolean;
      latency_ms?: number;
    }>(
      "ai.providers.test",
      webRuntime.value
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
    testing.value = false;
  }
}

async function handleClear() {
  if (busy.value || loading.value || webRuntime.value) return;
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
    clearing.value = false;
  }
}
</script>

<template>
  <AModal
    :open="open"
    :width="640"
    :footer="null"
    :mask-closable="true"
    destroy-on-close
    wrap-class-name="co-ai-provider-modal-wrap"
    @cancel="closeModal"
  >
    <template #title>
      <div class="co-aip-head">
        <PhKey :size="18" weight="duotone" class="co-aip-head-icon" />
        <span>{{ t("comfy.aiProviderModalTitle") }}</span>
      </div>
    </template>

    <div class="co-aip-body" data-testid="ai-provider-config-modal">
      <div class="co-aip-privacy-strip">
        <PhShieldCheck :size="15" weight="fill" class="co-aip-privacy-icon" />
        <span>{{ t("comfy.aiProviderPrivacyNote") }}</span>
      </div>

      <AAlert
        v-if="webRuntime"
        type="info"
        show-icon
        :message="t('comfy.aiProviderDesktopOnly')"
      />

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
            <PhSparkle :size="15" weight="duotone" />
            <span>{{ t("comfy.aiProviderVolcTitle") }}</span>
          </span>
          <ATag
            v-if="volcSummary?.configured"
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
            <PhCloudCheck :size="15" weight="duotone" />
            <span>{{ t("comfy.aiProviderOpenAITitle") }}</span>
          </span>
          <ATag
            v-if="openaiSummary?.configured"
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
            :placeholder="t('comfy.aiProviderKeyPlaceholder')"
            :saved-placeholder="t('comfy.aiProviderKeySavedPlaceholder')"
            input-test-id="ai-provider-volc-key-input"
          />
        </div>

        <div class="co-aip-field">
          <label class="co-aip-label" for="co-aip-volc-img-model">
            {{ t("comfy.aiProviderImageModelLabel") }}
          </label>
          <AInput
            :disabled="busy || webRuntime"
            id="co-aip-volc-img-model"
            v-model:value="volcImageModel"
            placeholder="doubao-seedream-5-5-261028"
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
            :placeholder="t('comfy.aiProviderKeyPlaceholder')"
            :saved-placeholder="t('comfy.aiProviderKeySavedPlaceholder')"
            input-test-id="ai-provider-openai-key-input"
          />
        </div>

        <div class="co-aip-field-row">
          <div class="co-aip-field">
            <label class="co-aip-label" for="co-aip-openai-text-model">
              {{ t("comfy.aiProviderTextModelLabel") }}
            </label>
            <AInput
              :disabled="busy || webRuntime"
              id="co-aip-openai-text-model"
              v-model:value="openaiTextModel"
              placeholder="gpt-5-nano"
            />
            <span class="co-aip-field-hint">{{
              t("comfy.aiProviderTextModelHint")
            }}</span>
          </div>

          <div class="co-aip-field">
            <label class="co-aip-label" for="co-aip-openai-img-model">
              {{ t("comfy.aiProviderImageModelLabel") }}
            </label>
            <AInput
              :disabled="busy || webRuntime"
              id="co-aip-openai-img-model"
              v-model:value="openaiImageModel"
              placeholder="gpt-image-2"
            />
            <span class="co-aip-field-hint">{{
              t("comfy.aiProviderOpenAIImgHint")
            }}</span>
          </div>
        </div>
      </div>

      <AAlert
        v-if="statusBanner"
        :type="statusBanner.tone"
        show-icon
        :message="statusBanner.text"
        class="co-aip-alert"
      />

      <div class="co-aip-actions">
        <AButton
          danger
          type="text"
          :loading="clearing"
          :disabled="busy || loading || webRuntime"
          @click="handleClear"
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
.co-aip-head {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

.co-aip-head-icon {
  color: var(--co-accent, #1677ff);
}

.co-aip-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.co-aip-privacy-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--co-surface-subtle, rgba(0, 0, 0, 0.03));
  border: 1px solid var(--co-border);
  font-size: 12px;
  color: var(--co-text-secondary);
}

.co-aip-privacy-icon {
  color: #10b981;
  flex-shrink: 0;
}

.co-aip-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.co-aip-tab {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.co-aip-tab:hover {
  border-color: var(--co-accent, #1677ff);
}

.co-aip-tab.is-active {
  border-color: var(--co-accent, #1677ff);
  background: var(--co-accent-soft, rgba(22, 119, 255, 0.08));
}

.co-aip-tab-main {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  font-size: 13px;
}

.co-aip-status-tag {
  margin-inline-end: 0;
  font-size: 11px;
}

.co-aip-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-aip-desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--co-text-secondary);
}

.co-aip-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.co-aip-field-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.co-aip-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-aip-saved-hint {
  font-weight: 400;
  font-family: var(--co-font-mono, monospace);
  color: var(--co-text-secondary);
  font-size: 11.5px;
  margin-left: 6px;
}

.co-aip-field-hint {
  font-size: 11.5px;
  color: var(--co-text-tertiary, var(--co-text-secondary));
}

.co-aip-alert {
  margin-top: 2px;
}

.co-aip-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 8px;
  border-top: 1px solid var(--co-border);
}

.co-aip-actions-right {
  display: inline-flex;
  align-items: center;
  gap: 8px;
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
