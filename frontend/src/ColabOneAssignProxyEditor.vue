<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import {
  Button as AButton,
  Input as AInput,
  Select as ASelect,
  SelectOption as ASelectOption,
  Space as ASpace,
} from "ant-design-vue";
import {
  PhDownloadSimple,
  PhMagicWand,
  PhSpinnerGap,
} from "@phosphor-icons/vue";
import ColabOnePrivacyInput from "./ColabOnePrivacyInput.vue";
import ColabOneSecretInput from "./ColabOneSecretInput.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import { colabOnePrivacyActive } from "./colabOnePrivacy";
import {
  COLABONE_ASSIGN_PROXY_DEFAULT_PORTS,
  COLABONE_ASSIGN_PROXY_SCHEMES,
  colabOneBuildAssignProxyUrl,
  colabOneHasAssignProxyDraft,
  colabOneParseAssignProxyInput,
  colabOneShouldAutoParseProxyPaste,
  createEmptyColabOneAssignProxyFields,
  type ColabOneAssignProxyErrorCode,
  type ColabOneAssignProxyFields,
  type ColabOneAssignProxyScheme,
} from "./colabOneAssignProxy";
import { t } from "./i18n";

defineOptions({
  name: "ColabOneAssignProxyEditor",
});

const props = withDefaults(
  defineProps<{
    quickInput: string;
    fields: ColabOneAssignProxyFields;
    hasSaved: boolean;
    savedPlaceholder: string;
    canEdit: boolean;
    canTest: boolean;
    testNeedsSaveFirst: boolean;
    testDisabled: boolean;
    disabled: boolean;
    saving: boolean;
    clearing: boolean;
    testing: boolean;
    mutating: boolean;
    loadSaved?: () => Promise<string>;
  }>(),
  {
    loadSaved: undefined,
  },
);

const emit = defineEmits<{
  "update:quickInput": [string];
  "update:fields": [ColabOneAssignProxyFields];
  save: [string];
  test: [string];
  clear: [];
  "parsed-notice": [string];
  error: [string];
}>();

const quickInputRef = ref<InstanceType<typeof ColabOneSecretInput> | null>(
  null,
);
const passwordInputRef = ref<InstanceType<typeof ColabOneSecretInput> | null>(
  null,
);
const loadingSavedToFields = ref(false);
const inlineError = ref("");
const justParsed = ref(false);
let parsedHighlightTimer: ReturnType<typeof setTimeout> | undefined;
let loadSavedSeq = 0;
let unmounted = false;

const editorDisabled = computed(() => props.disabled || !props.canEdit);

const hasDraft = computed(() =>
  colabOneHasAssignProxyDraft(props.fields, props.quickInput),
);

const defaultPortPlaceholder = computed(() =>
  String(COLABONE_ASSIGN_PROXY_DEFAULT_PORTS[props.fields.scheme] ?? 80),
);

const canLoadSavedToFields = computed(
  () =>
    props.hasSaved &&
    props.canEdit &&
    Boolean(props.loadSaved) &&
    !props.disabled &&
    !colabOnePrivacyActive.value,
);

const saveDisabled = computed(
  () =>
    editorDisabled.value ||
    !hasDraft.value ||
    props.mutating ||
    props.testing,
);

function formatProxyError(
  code: ColabOneAssignProxyErrorCode,
  detail?: string,
): string {
  switch (code) {
    case "empty":
      return t("settings.assignProxyErrEmpty");
    case "unsupported_scheme":
      return t("settings.assignProxyErrUnsupportedScheme", {
        scheme: detail || "",
      });
    case "invalid_host":
      return t("settings.assignProxyErrInvalidHost");
    case "invalid_port":
      return t("settings.assignProxyErrInvalidPort");
    case "path_not_allowed":
      return t("settings.assignProxyErrPathNotAllowed");
    case "socks5_credentials_too_long":
      return t("settings.assignProxyErrSocks5CredTooLong");
    case "control_chars":
      return t("settings.assignProxyErrControlChars");
    default:
      return t("settings.assignProxyErrUnrecognized");
  }
}

function schemeLabel(scheme: ColabOneAssignProxyScheme): string {
  return (
    COLABONE_ASSIGN_PROXY_SCHEMES.find((item) => item.value === scheme)
      ?.label ?? scheme.toUpperCase()
  );
}

function triggerParsedHighlight() {
  justParsed.value = true;
  if (parsedHighlightTimer !== undefined) {
    clearTimeout(parsedHighlightTimer);
  }
  parsedHighlightTimer = setTimeout(() => {
    justParsed.value = false;
    parsedHighlightTimer = undefined;
  }, 1100);
}

function updateField<K extends keyof ColabOneAssignProxyFields>(
  key: K,
  value: ColabOneAssignProxyFields[K],
) {
  inlineError.value = "";
  emit("update:fields", {
    ...props.fields,
    [key]: value,
  });
}

function onQuickInputUpdate(next: string) {
  inlineError.value = "";
  emit("update:quickInput", next);
}

function applyParsedFields(
  raw: string,
  options: { silentSuccess?: boolean; clearQuick?: boolean } = {},
): ColabOneAssignProxyFields | null {
  const parsed = colabOneParseAssignProxyInput(raw, props.fields.scheme);
  if (!parsed.ok) {
    const msg = formatProxyError(parsed.errorCode, parsed.detail);
    inlineError.value = msg;
    return null;
  }

  inlineError.value = "";
  const nextFields: ColabOneAssignProxyFields = {
    scheme: parsed.schemeExplicit ? parsed.fields.scheme : props.fields.scheme,
    host: parsed.fields.host,
    port: parsed.fields.port,
    username: parsed.fields.username,
    password: parsed.fields.password,
  };
  emit("update:fields", nextFields);
  if (options.clearQuick !== false) {
    emit("update:quickInput", "");
    quickInputRef.value?.hide();
  }
  passwordInputRef.value?.hide();
  triggerParsedHighlight();

  if (!options.silentSuccess) {
    const label = schemeLabel(nextFields.scheme);
    emit(
      "parsed-notice",
      parsed.schemeExplicit
        ? t("settings.assignProxyParsedToast", { scheme: label })
        : t("settings.assignProxyParsedNoSchemeToast", { scheme: label }),
    );
  }
  return nextFields;
}

function onQuickPaste(event: ClipboardEvent) {
  if (editorDisabled.value) return;
  const pasted =
    event.clipboardData?.getData("text/plain") ||
    event.clipboardData?.getData("text") ||
    "";
  if (!pasted.trim()) return;
  const parsed = colabOneParseAssignProxyInput(pasted, props.fields.scheme);
  if (!parsed.ok) {
    return;
  }
  event.preventDefault();
  applyParsedFields(pasted, { clearQuick: true });
}

function onHostPaste(event: ClipboardEvent) {
  if (editorDisabled.value) return;
  const pasted =
    event.clipboardData?.getData("text/plain") ||
    event.clipboardData?.getData("text") ||
    "";
  if (!pasted.trim()) return;
  if (!colabOneShouldAutoParseProxyPaste(pasted, props.fields.scheme)) {
    return;
  }
  event.preventDefault();
  applyParsedFields(pasted, { clearQuick: true });
}

function onPortPaste(event: ClipboardEvent) {
  if (editorDisabled.value) return;
  const pasted =
    event.clipboardData?.getData("text/plain") ||
    event.clipboardData?.getData("text") ||
    "";
  const trimmed = pasted.trim();
  if (!trimmed) return;
  if (colabOneShouldAutoParseProxyPaste(trimmed, props.fields.scheme)) {
    event.preventDefault();
    applyParsedFields(trimmed, { clearQuick: true });
    return;
  }
  // If user pasted a port padded with whitespace (e.g. " 2000 "), insert the clean trimmed digits
  if (trimmed !== pasted && /^\d+$/.test(trimmed)) {
    event.preventDefault();
    updateField("port", trimmed);
  }
}

function onParseButtonClick() {
  if (editorDisabled.value) return;
  const raw = props.quickInput.trim();
  if (!raw) return;
  applyParsedFields(raw, { clearQuick: true });
}

async function onLoadSavedToFields() {
  if (!canLoadSavedToFields.value || loadingSavedToFields.value || !props.loadSaved) {
    return;
  }
  const seq = ++loadSavedSeq;
  loadingSavedToFields.value = true;
  inlineError.value = "";
  try {
    const saved = await props.loadSaved();
    if (
      unmounted ||
      seq !== loadSavedSeq ||
      colabOnePrivacyActive.value ||
      !props.hasSaved ||
      !props.canEdit
    ) {
      return;
    }
    if (!saved.trim()) {
      inlineError.value = t("settings.assignProxyErrEmpty");
      return;
    }
    const filled = applyParsedFields(saved, {
      silentSuccess: true,
      clearQuick: true,
    });
    if (filled) {
      emit("parsed-notice", t("settings.assignProxyLoadedSavedToast"));
    }
  } catch (err) {
    if (!unmounted && seq === loadSavedSeq) {
      emit("error", String(err));
    }
  } finally {
    if (seq === loadSavedSeq) {
      loadingSavedToFields.value = false;
    }
  }
}

function hasStructuredFields(fields: ColabOneAssignProxyFields): boolean {
  return Boolean(
    fields.host.trim() ||
      fields.port.trim() ||
      fields.username.trim() ||
      fields.password.trim(),
  );
}

function resolveFieldsForAction(): ColabOneAssignProxyFields | null {
  const pendingQuick = props.quickInput.trim();
  if (pendingQuick && !hasStructuredFields(props.fields)) {
    return applyParsedFields(pendingQuick, {
      silentSuccess: true,
      clearQuick: true,
    });
  }
  return props.fields;
}

function onSaveClick() {
  if (saveDisabled.value) return;
  const activeFields = resolveFieldsForAction();
  if (!activeFields) return;
  const built = colabOneBuildAssignProxyUrl(activeFields);
  if (!built.ok) {
    inlineError.value = formatProxyError(built.errorCode, built.detail);
    return;
  }
  inlineError.value = "";
  emit("save", built.url);
}

function onTestClick() {
  if (props.testDisabled) return;
  if (!props.canEdit) {
    emit("test", "");
    return;
  }
  if (!hasDraft.value) {
    emit("test", "");
    return;
  }
  const activeFields = resolveFieldsForAction();
  if (!activeFields) return;
  const built = colabOneBuildAssignProxyUrl(activeFields);
  if (!built.ok) {
    inlineError.value = formatProxyError(built.errorCode, built.detail);
    return;
  }
  inlineError.value = "";
  emit("test", built.url);
}

function onResetDraftClick() {
  if (editorDisabled.value) return;
  loadSavedSeq += 1;
  loadingSavedToFields.value = false;
  inlineError.value = "";
  emit("update:quickInput", "");
  emit("update:fields", createEmptyColabOneAssignProxyFields(props.fields.scheme));
  quickInputRef.value?.hide();
  passwordInputRef.value?.hide();
}

function onSubmitEnter() {
  if (!saveDisabled.value) {
    onSaveClick();
  }
}

function hideSecrets() {
  loadSavedSeq += 1;
  loadingSavedToFields.value = false;
  inlineError.value = "";
  quickInputRef.value?.hide();
  passwordInputRef.value?.hide();
}

onBeforeUnmount(() => {
  unmounted = true;
  loadSavedSeq += 1;
  if (parsedHighlightTimer !== undefined) {
    clearTimeout(parsedHighlightTimer);
  }
});

defineExpose({
  hide: hideSecrets,
});
</script>

<template>
  <div class="co-assign-proxy-editor" data-testid="settings-assign-proxy-editor">
    <!-- Smart Quick Parse Row -->
    <div class="co-assign-proxy-parse-block">
      <div class="co-assign-proxy-section-head">
        <span class="co-assign-proxy-section-title">
          {{ t("settings.assignProxyQuickParseLabel") }}
        </span>
        <span class="co-assign-proxy-section-hint">
          {{ t("settings.assignProxyQuickParseHint") }}
        </span>
        <AButton
          v-if="hasSaved && canEdit"
          size="small"
          type="link"
          class="co-assign-proxy-load-btn"
          :disabled="!canLoadSavedToFields || loadingSavedToFields"
          data-testid="settings-assign-proxy-load-saved-btn"
          @click="onLoadSavedToFields"
        >
          <template #icon>
            <PhSpinnerGap
              v-if="loadingSavedToFields"
              :size="13"
              class="co-assign-proxy-spin"
              aria-hidden="true"
            />
            <PhDownloadSimple v-else :size="13" aria-hidden="true" />
          </template>
          {{ t("settings.assignProxyLoadSavedBtn") }}
        </AButton>
      </div>

      <div class="co-assign-proxy-input-row">
        <ColabOneSecretInput
          ref="quickInputRef"
          id="settings-assign-proxy"
          :value="props.quickInput"
          :has-saved="props.hasSaved"
          :disabled="editorDisabled"
          autocomplete="new-password"
          :aria-label="t('settings.assignProxyTitle')"
          :placeholder="t('settings.assignProxyQuickParsePlaceholder')"
          :saved-placeholder="props.savedPlaceholder"
          :load-saved="props.canEdit ? props.loadSaved : undefined"
          @update:value="onQuickInputUpdate"
          @paste="onQuickPaste"
          @press-enter="onParseButtonClick"
          @error="emit('error', $event)"
        />
        <AButton
          :disabled="editorDisabled || !props.quickInput.trim()"
          data-testid="settings-assign-proxy-parse-btn"
          @click="onParseButtonClick"
        >
          <template #icon>
            <PhMagicWand :size="14" aria-hidden="true" />
          </template>
          {{ t("settings.assignProxyParseBtn") }}
        </AButton>
      </div>
    </div>

    <!-- Structured Fields Grid -->
    <div
      class="co-assign-proxy-fields"
      :class="{ 'is-just-parsed': justParsed }"
      data-testid="settings-assign-proxy-fields"
    >
      <div class="co-assign-proxy-endpoint-grid">
        <div class="co-assign-proxy-field">
          <label
            class="co-assign-proxy-field-label"
            for="settings-assign-proxy-scheme"
          >
            {{ t("settings.assignProxyFieldScheme") }}
          </label>
          <ASelect
            id="settings-assign-proxy-scheme"
            :value="props.fields.scheme"
            :disabled="editorDisabled"
            :aria-label="t('settings.assignProxyFieldScheme')"
            data-testid="settings-assign-proxy-scheme"
            class="co-assign-proxy-scheme-select"
            @update:value="
              (val: unknown) =>
                updateField(
                  'scheme',
                  String(val || 'http') as ColabOneAssignProxyScheme,
                )
            "
          >
            <ASelectOption
              v-for="item in COLABONE_ASSIGN_PROXY_SCHEMES"
              :key="item.value"
              :value="item.value"
            >
              {{ item.label }}
            </ASelectOption>
          </ASelect>
        </div>

        <div class="co-assign-proxy-field">
          <label
            class="co-assign-proxy-field-label"
            for="settings-assign-proxy-host"
          >
            {{ t("settings.assignProxyFieldHost") }}
          </label>
          <ColabOnePrivacyInput
            id="settings-assign-proxy-host"
            :value="props.fields.host"
            :disabled="editorDisabled"
            :placeholder="t('settings.assignProxyFieldHostPlaceholder')"
            :aria-label="t('settings.assignProxyFieldHost')"
            autocomplete="off"
            data-testid="settings-assign-proxy-host"
            @update:value="updateField('host', $event)"
            @paste="onHostPaste"
            @press-enter="onSubmitEnter"
          />
        </div>

        <div class="co-assign-proxy-field">
          <label
            class="co-assign-proxy-field-label"
            for="settings-assign-proxy-port"
          >
            {{ t("settings.assignProxyFieldPort") }}
          </label>
          <AInput
            id="settings-assign-proxy-port"
            :value="props.fields.port"
            :disabled="editorDisabled"
            :placeholder="defaultPortPlaceholder"
            :aria-label="t('settings.assignProxyFieldPort')"
            inputmode="numeric"
            autocomplete="off"
            spellcheck="false"
            data-testid="settings-assign-proxy-port"
            @update:value="updateField('port', $event)"
            @paste="onPortPaste"
            @press-enter="onSubmitEnter"
          />
        </div>
      </div>

      <div class="co-assign-proxy-auth-grid">
        <div class="co-assign-proxy-field">
          <label
            class="co-assign-proxy-field-label"
            for="settings-assign-proxy-username"
          >
            {{ t("settings.assignProxyFieldUsername") }}
          </label>
          <ColabOnePrivacyInput
            id="settings-assign-proxy-username"
            :value="props.fields.username"
            :disabled="editorDisabled"
            :placeholder="t('settings.assignProxyFieldUsernamePlaceholder')"
            :aria-label="t('settings.assignProxyFieldUsername')"
            autocomplete="off"
            data-testid="settings-assign-proxy-username"
            @update:value="updateField('username', $event)"
            @press-enter="onSubmitEnter"
          />
        </div>

        <div class="co-assign-proxy-field">
          <label
            class="co-assign-proxy-field-label"
            for="settings-assign-proxy-password"
          >
            {{ t("settings.assignProxyFieldPassword") }}
          </label>
          <ColabOneSecretInput
            ref="passwordInputRef"
            id="settings-assign-proxy-password"
            :value="props.fields.password"
            :disabled="editorDisabled"
            :placeholder="t('settings.assignProxyFieldPasswordPlaceholder')"
            :aria-label="t('settings.assignProxyFieldPassword')"
            autocomplete="new-password"
            input-test-id="settings-assign-proxy-password"
            @update:value="updateField('password', $event)"
            @press-enter="onSubmitEnter"
          />
        </div>
      </div>
    </div>

    <p
      v-if="inlineError"
      class="co-assign-proxy-error"
      role="alert"
      data-testid="settings-assign-proxy-error"
    >
      {{ inlineError }}
    </p>

    <!-- Actions Footer -->
    <div class="co-assign-proxy-footer">
      <ASpace :size="8" wrap class="co-assign-proxy-actions">
        <AButton
          type="primary"
          size="small"
          :loading="props.saving"
          :disabled="saveDisabled"
          data-testid="settings-assign-proxy-save-btn"
          @click="onSaveClick"
        >
          {{ t("settings.assignProxySaveBtn") }}
        </AButton>

        <ColabOneTooltip
          v-if="props.canTest"
          :title="
            props.testNeedsSaveFirst
              ? t('settings.assignProxyTestSaveFirstHint')
              : ''
          "
          :disabled="!props.testNeedsSaveFirst"
          placement="top"
        >
          <span
            class="co-assign-proxy-test-wrap"
            data-testid="settings-assign-proxy-test-wrap"
          >
            <AButton
              size="small"
              :loading="props.testing"
              :disabled="props.testDisabled"
              data-testid="settings-assign-proxy-test-btn"
              @click="onTestClick"
            >
              {{ t("settings.assignProxyTestBtn") }}
            </AButton>
          </span>
        </ColabOneTooltip>

        <AButton
          v-if="hasDraft && props.canEdit"
          size="small"
          type="text"
          :disabled="props.disabled || props.mutating || props.testing"
          data-testid="settings-assign-proxy-reset-draft-btn"
          @click="onResetDraftClick"
        >
          {{ t("settings.assignProxyResetDraftBtn") }}
        </AButton>
      </ASpace>

      <AButton
        v-if="props.hasSaved && props.canEdit"
        size="small"
        type="link"
        danger
        :loading="props.clearing"
        :disabled="props.disabled || props.mutating || props.testing"
        data-testid="settings-assign-proxy-clear-btn"
        @click="emit('clear')"
      >
        {{ t("settings.assignProxyClearBtn") }}
      </AButton>
    </div>
  </div>
</template>

<style scoped>
.co-assign-proxy-editor {
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: 100%;
}

.co-assign-proxy-parse-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-assign-proxy-section-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 8px;
  min-height: 22px;
}

.co-assign-proxy-section-title {
  font-size: 12px;
  font-weight: 560;
  color: var(--co-text);
}

.co-assign-proxy-section-hint {
  font-size: 11.5px;
  color: var(--co-muted);
  flex: 1 1 180px;
  min-width: 0;
}

.co-assign-proxy-load-btn {
  padding-inline: 4px;
  height: 22px;
  font-size: 12px;
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.co-assign-proxy-spin {
  animation: co-assign-proxy-spin 0.9s linear infinite;
}

@keyframes co-assign-proxy-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

.co-assign-proxy-input-row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}

.co-assign-proxy-input-row > :first-child {
  flex: 1 1 0;
  min-width: 0;
}

.co-assign-proxy-fields {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--co-border-secondary);
  border-radius: 6px;
  transition: background-color 0.25s ease;
}

.co-assign-proxy-fields.is-just-parsed :deep(.ant-input),
.co-assign-proxy-fields.is-just-parsed :deep(.ant-input-affix-wrapper),
.co-assign-proxy-fields.is-just-parsed :deep(.ant-select-selector) {
  border-color: var(--co-accent, #1677ff);
}

.co-assign-proxy-endpoint-grid {
  display: grid;
  grid-template-columns: 118px minmax(0, 1fr) 104px;
  gap: 8px 10px;
  align-items: end;
}

.co-assign-proxy-auth-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 10px;
  align-items: end;
}

.co-assign-proxy-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.co-assign-proxy-field-label {
  font-size: 11.5px;
  font-weight: 500;
  color: var(--co-secondary-text);
  line-height: 1.3;
  user-select: none;
}

.co-assign-proxy-scheme-select {
  width: 100%;
}

.co-assign-proxy-error {
  margin: -2px 0 0;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-danger, #ff4d4f);
}

.co-assign-proxy-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding-top: 2px;
}

.co-assign-proxy-actions {
  margin-top: 0;
}

.co-assign-proxy-test-wrap {
  display: inline-flex;
}

@media (max-width: 640px) {
  .co-assign-proxy-endpoint-grid {
    grid-template-columns: 112px minmax(0, 1fr);
  }

  .co-assign-proxy-endpoint-grid > :last-child {
    grid-column: 1 / -1;
  }

  .co-assign-proxy-auth-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@container co-settings (max-width: 520px) {
  .co-assign-proxy-endpoint-grid {
    grid-template-columns: 112px minmax(0, 1fr);
  }

  .co-assign-proxy-endpoint-grid > :last-child {
    grid-column: 1 / -1;
  }

  .co-assign-proxy-auth-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 480px) {
  .co-assign-proxy-input-row {
    flex-direction: column;
    align-items: stretch;
  }

  .co-assign-proxy-input-row > :first-child {
    flex: none;
    width: 100%;
  }
}

@container co-settings (max-width: 440px) {
  .co-assign-proxy-input-row {
    flex-direction: column;
    align-items: stretch;
  }

  .co-assign-proxy-input-row > :first-child {
    flex: none;
    width: 100%;
  }
}
</style>
