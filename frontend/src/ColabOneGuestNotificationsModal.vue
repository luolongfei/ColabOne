<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Input as AInput,
  InputNumber as AInputNumber,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Select as ASelect,
  SelectOption as ASelectOption,
  Space as ASpace,
  Switch as ASwitch,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhBellRinging,
  PhCheckCircle,
  PhDeviceMobile,
  PhEnvelopeSimple,
  PhGlobe,
  PhLightning,
  PhWarningCircle,
} from "@phosphor-icons/vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import ColabOneSecretInput from "./ColabOneSecretInput.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import { colabOneCommand } from "./api";
import { resolveColabOneSmtpPresetBrand } from "./colabOneBrandIcons";
import type {
  ColabOneBrowserNotificationPermission,
  ColabOneBrowserNotificationPrefs,
} from "./colabOneBrowserNotifications";
import { registerColabOneOverlayBack } from "./colabOneMobileHistory";
import {
  COLABONE_BARK_LEVEL_VALUES,
  COLABONE_BARK_SOUND_VALUES,
  COLABONE_DEFAULT_BARK_GROUP,
  COLABONE_DEFAULT_BARK_SERVER_URL,
  COLABONE_DEFAULT_EMAIL_FROM_NAME,
  COLABONE_MAX_SMTP_PORT,
  COLABONE_MIN_SMTP_PORT,
  COLABONE_SMTP_PRESETS,
  buildBarkSavePayload,
  buildEmailSavePayload,
  buildTelegramSavePayload,
  canSaveBarkDraft,
  canSaveEmailDraft,
  canSaveTelegramDraft,
  colabOneDefaultPortForSmtpSecurity,
  colabOneMatchSmtpPreset,
  colabOneParseBarkEndpoint,
  colabOneParseBarkTargets,
  colabOneSplitEmailRecipients,
  colabOneSplitTelegramChatIds,
  createBarkDraftFromView,
  createEmailDraftFromView,
  createTelegramDraftFromView,
  getBarkValidationErrorKey,
  getEmailValidationErrorKey,
  getTelegramValidationErrorKey,
  isBarkDraftDirty,
  isColabOneDefaultSmtpPort,
  isEmailDraftDirty,
  isTelegramDraftDirty,
  normalizeColabOneNotificationSettings,
  normalizeColabOneSmtpSecurity,
  type ColabOneBarkDraft,
  type ColabOneEmailDraft,
  type ColabOneSmtpPreset,
  type ColabOneSmtpSecurity,
  type ColabOneTelegramDraft,
} from "./colabOneNotifications";
import type { ColabOneToastKind } from "./colabOneToast";
import { colabOneLocaleCode, t, tb } from "./i18n";
import {
  createColabOneDefaultNotificationSettings,
  type ColabOneNotificationSettings,
} from "./types";

const ATextarea = AInput.TextArea;

defineOptions({
  name: "ColabOneGuestNotificationsModal",
});

type RemoteChannel = "bark" | "telegram" | "email";

const props = withDefaults(
  defineProps<{
    open: boolean;
    settings?: ColabOneNotificationSettings | null;
    disabled?: boolean;
    browserPermission: ColabOneBrowserNotificationPermission;
    browserPrefs: ColabOneBrowserNotificationPrefs;
  }>(),
  {
    settings: null,
    disabled: false,
  },
);

const emit = defineEmits<{
  "update:open": [value: boolean];
  updated: [settings: ColabOneNotificationSettings];
  "toggle-browser": [enabled: boolean];
  "toggle-browser-unfocused": [onlyWhenUnfocused: boolean];
  "request-browser-permission": [];
  "test-browser": [];
  notify: [message: string, kind?: ColabOneToastKind];
}>();

const localSettings = ref<ColabOneNotificationSettings>(
  normalizeColabOneNotificationSettings(props.settings),
);
const loadingRemote = ref(false);
const savingPrefKey = ref("");
const savingChannel = ref<RemoteChannel | "">("");
const clearingChannel = ref<RemoteChannel | "">("");
const testingChannel = ref<RemoteChannel | "">("");
const statusError = ref("");

// Bark is prioritized and expanded by default; Telegram & Email start collapsed as optional channels.
const barkExpanded = ref(true);
const telegramExpanded = ref(false);
const emailExpanded = ref(false);

const barkDraft = ref<ColabOneBarkDraft>(
  createBarkDraftFromView(localSettings.value.bark),
);
const telegramDraft = ref<ColabOneTelegramDraft>(
  createTelegramDraftFromView(localSettings.value.telegram),
);
const emailDraft = ref<ColabOneEmailDraft>(
  createEmailDraftFromView(localSettings.value.email),
);

const barkTouched = ref(false);
const telegramTouched = ref(false);
const emailTouched = ref(false);

let isUnmounted = false;
let syncEpoch = 0;
let refreshSeq = 0;
let releaseOverlayBack: (() => void) | null = null;

onBeforeUnmount(() => {
  isUnmounted = true;
  releaseOverlayBack?.();
  releaseOverlayBack = null;
});

function syncDraftsFromSettings(
  next: ColabOneNotificationSettings,
  resetChannel?: RemoteChannel | "all",
) {
  localSettings.value = next;
  if (
    resetChannel === "all" ||
    resetChannel === "bark" ||
    !isBarkDraftDirty(barkDraft.value, next.bark)
  ) {
    barkDraft.value = createBarkDraftFromView(next.bark);
    barkTouched.value = false;
  }
  if (
    resetChannel === "all" ||
    resetChannel === "telegram" ||
    !isTelegramDraftDirty(telegramDraft.value, next.telegram)
  ) {
    telegramDraft.value = createTelegramDraftFromView(next.telegram);
    telegramTouched.value = false;
  }
  if (
    resetChannel === "all" ||
    resetChannel === "email" ||
    !isEmailDraftDirty(emailDraft.value, next.email)
  ) {
    emailDraft.value = createEmailDraftFromView(next.email);
    emailTouched.value = false;
  }
}

watch(
  () => props.settings,
  (next) => {
    if (!next) return;
    syncDraftsFromSettings(normalizeColabOneNotificationSettings(next));
  },
  { deep: true },
);

watch(
  () => props.open,
  (isOpen) => {
    syncEpoch += 1;
    releaseOverlayBack?.();
    releaseOverlayBack = null;
    if (!isOpen) {
      loadingRemote.value = false;
      return;
    }
    statusError.value = "";
    barkExpanded.value = true;
    telegramExpanded.value = false;
    emailExpanded.value = false;
    if (props.settings) {
      syncDraftsFromSettings(
        normalizeColabOneNotificationSettings(props.settings),
        "all",
      );
    }
    releaseOverlayBack = registerColabOneOverlayBack(() => {
      if (isBusyAny.value) return false;
      emit("update:open", false);
    });
    void refreshFromServer();
  },
  { immediate: true },
);

async function refreshFromServer() {
  const epoch = syncEpoch;
  const seq = ++refreshSeq;
  loadingRemote.value = true;
  try {
    const raw = await colabOneCommand<Partial<ColabOneNotificationSettings>>(
      "share.notifications.get",
      {},
    );
    if (isUnmounted || !props.open || epoch !== syncEpoch || seq !== refreshSeq) {
      return;
    }
    const normalized = normalizeColabOneNotificationSettings(
      raw || createColabOneDefaultNotificationSettings(),
    );
    const prevJson = JSON.stringify(localSettings.value);
    syncDraftsFromSettings(normalized);
    if (JSON.stringify(normalized) !== prevJson) {
      emit("updated", normalized);
    }
  } catch {
    // Keep existing snapshot settings if refresh fails transiently.
  } finally {
    if (!isUnmounted && seq === refreshSeq) {
      loadingRemote.value = false;
    }
  }
}

const isSavingAny = computed(
  () =>
    Boolean(savingPrefKey.value) ||
    Boolean(savingChannel.value) ||
    Boolean(clearingChannel.value),
);

const isBusyAny = computed(
  () => isSavingAny.value || Boolean(testingChannel.value),
);

function isChannelBusy(ch: RemoteChannel): boolean {
  return (
    savingChannel.value === ch ||
    clearingChannel.value === ch ||
    testingChannel.value === ch
  );
}

const browserIsActive = computed(
  () => props.browserPermission === "granted" && props.browserPrefs.enabled,
);

const browserCanToggle = computed(
  () =>
    props.browserPermission === "granted" ||
    props.browserPermission === "default",
);

const browserStatusTag = computed(() => {
  switch (props.browserPermission) {
    case "granted":
      return {
        color: props.browserPrefs.enabled ? "success" : "default",
        label: props.browserPrefs.enabled
          ? t("notifications.statusEnabled")
          : t("notifications.browserStatusGranted"),
      };
    case "default":
      return {
        color: "blue",
        label: t("notifications.browserStatusDefault"),
      };
    case "denied":
      return {
        color: "error",
        label: t("notifications.browserStatusDenied"),
      };
    case "insecure":
      return {
        color: "warning",
        label: t("notifications.browserStatusInsecure"),
      };
    default:
      return {
        color: "default",
        label: t("notifications.browserStatusUnsupported"),
      };
  }
});

const activeNotifyCount = computed(() => {
  let count = 0;
  if (browserIsActive.value) count += 1;
  if (localSettings.value.bark.configured && localSettings.value.bark.enabled) {
    count += 1;
  }
  if (
    localSettings.value.telegram.configured &&
    localSettings.value.telegram.enabled
  ) {
    count += 1;
  }
  if (
    localSettings.value.email.configured &&
    localSettings.value.email.enabled
  ) {
    count += 1;
  }
  return count;
});

const barkDirty = computed(() =>
  isBarkDraftDirty(barkDraft.value, localSettings.value.bark),
);
const telegramDirty = computed(() =>
  isTelegramDraftDirty(telegramDraft.value, localSettings.value.telegram),
);
const emailDirty = computed(() =>
  isEmailDraftDirty(emailDraft.value, localSettings.value.email),
);

const barkValidationErrorKey = computed(() =>
  getBarkValidationErrorKey(barkDraft.value, localSettings.value.bark),
);
const telegramValidationErrorKey = computed(() =>
  getTelegramValidationErrorKey(
    telegramDraft.value,
    localSettings.value.telegram,
  ),
);
const emailValidationErrorKey = computed(() =>
  getEmailValidationErrorKey(emailDraft.value, localSettings.value.email),
);

const canSaveBark = computed(() =>
  canSaveBarkDraft(barkDraft.value, localSettings.value.bark),
);
const canSaveTelegram = computed(() =>
  canSaveTelegramDraft(telegramDraft.value, localSettings.value.telegram),
);
const canSaveEmail = computed(() =>
  canSaveEmailDraft(emailDraft.value, localSettings.value.email),
);

const barkSaveTooltip = computed(() => {
  if (!canSaveBark.value && barkValidationErrorKey.value) {
    return t(barkValidationErrorKey.value);
  }
  return "";
});

const telegramSaveTooltip = computed(() => {
  if (!canSaveTelegram.value && telegramValidationErrorKey.value) {
    return t(telegramValidationErrorKey.value);
  }
  return "";
});

const emailSaveTooltip = computed(() => {
  if (!canSaveEmail.value && emailValidationErrorKey.value) {
    return t(emailValidationErrorKey.value);
  }
  return "";
});

const barkTestTooltip = computed(() => {
  if (!localSettings.value.bark.configured) {
    return t("notifications.testNeedConfigHint");
  }
  if (barkDirty.value) {
    return t("notifications.testSaveFirstHint");
  }
  return "";
});

const telegramTestTooltip = computed(() => {
  if (!localSettings.value.telegram.configured) {
    return t("notifications.testNeedConfigHint");
  }
  if (telegramDirty.value) {
    return t("notifications.testSaveFirstHint");
  }
  return "";
});

const emailTestTooltip = computed(() => {
  if (!localSettings.value.email.configured) {
    return t("notifications.testNeedConfigHint");
  }
  if (emailDirty.value) {
    return t("notifications.testSaveFirstHint");
  }
  return "";
});

const barkParsedDraftCount = computed(() => {
  if (!barkDraft.value.device_key.trim()) {
    return localSettings.value.bark.recipient_count || 0;
  }
  return colabOneParseBarkTargets(
    barkDraft.value.device_key,
    barkDraft.value.server_url || COLABONE_DEFAULT_BARK_SERVER_URL,
  ).targets.length;
});

const telegramParsedDraftCount = computed(
  () => colabOneSplitTelegramChatIds(telegramDraft.value.chat_id).length,
);

const emailParsedDraftCount = computed(
  () => colabOneSplitEmailRecipients(emailDraft.value.to_addresses).length,
);

const barkKeySavedPlaceholder = computed(() => {
  const mask = localSettings.value.bark.masked_device_key;
  return mask
    ? t("notifications.barkKeySavedWithMask", { mask })
    : t("notifications.barkKeySavedPlaceholder");
});

const telegramBotTokenSavedPlaceholder = computed(() => {
  const mask = localSettings.value.telegram.masked_bot_token;
  return mask
    ? t("notifications.telegramBotTokenSavedWithMask", { mask })
    : t("notifications.telegramBotTokenSavedPlaceholder");
});

const telegramProxySavedPlaceholder = computed(() => {
  const mask = localSettings.value.telegram.masked_proxy_url;
  return mask
    ? t("notifications.telegramProxySavedWithMask", { mask })
    : t("notifications.telegramProxySavedPlaceholder");
});

const barkSoundOptions = computed(() =>
  COLABONE_BARK_SOUND_VALUES.map((val) => ({
    value: val,
    label: val ? val : t("notifications.barkSoundDefault"),
  })),
);

const barkLevelOptions = computed(() =>
  COLABONE_BARK_LEVEL_VALUES.map((val) => {
    const labelMap: Record<string, string> = {
      "": t("notifications.barkLevelAuto"),
      active: t("notifications.barkLevelActive"),
      timeSensitive: t("notifications.barkLevelTimeSensitive"),
      passive: t("notifications.barkLevelPassive"),
    };
    return { value: val, label: labelMap[val] || val };
  }),
);

const matchedEmailPresetId = computed(() =>
  colabOneMatchSmtpPreset(
    emailDraft.value.smtp_host,
    emailDraft.value.smtp_port,
    emailDraft.value.security,
  ),
);

function channelDisplayName(ch: RemoteChannel): string {
  if (ch === "bark") return t("notifications.barkTitle");
  if (ch === "telegram") return t("notifications.telegramTitle");
  return t("notifications.emailTitle");
}

function formatErr(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err || "");
  return tb(raw) || raw;
}

async function saveSharePatch(
  payload: Record<string, unknown>,
  resetChannel?: RemoteChannel | "all",
): Promise<ColabOneNotificationSettings> {
  syncEpoch += 1;
  statusError.value = "";
  const res = await colabOneCommand<
    | Partial<ColabOneNotificationSettings>
    | { notification_settings?: Partial<ColabOneNotificationSettings> }
  >("share.notifications.save", {
    ...payload,
    locale: colabOneLocaleCode.value,
  });
  const unwrapped =
    res &&
    typeof res === "object" &&
    "notification_settings" in res &&
    res.notification_settings
      ? res.notification_settings
      : (res as Partial<ColabOneNotificationSettings>);
  const normalized = normalizeColabOneNotificationSettings(unwrapped);
  syncDraftsFromSettings(normalized, resetChannel);
  emit("updated", normalized);
  return normalized;
}

async function toggleEventPref(
  key: "notify_gpu" | "notify_task" | "notify_alert",
  checked: boolean,
) {
  if (props.disabled || isSavingAny.value) return;
  savingPrefKey.value = key;
  try {
    await saveSharePatch({ [key]: Boolean(checked) });
    emit("notify", t("notifications.toastSaved"), "success");
  } catch (err) {
    const msg = formatErr(err);
    statusError.value = msg;
    emit("notify", msg, "error");
  } finally {
    if (!isUnmounted) savingPrefKey.value = "";
  }
}

function onScenarioCardClick(
  key: "notify_gpu" | "notify_task" | "notify_alert",
  event: MouseEvent,
) {
  const target = event.target as HTMLElement | null;
  if (target?.closest(".ant-switch, button, a, input")) return;
  void toggleEventPref(key, !localSettings.value[key]);
}

function tryAutoSplitBarkServer() {
  if (barkDraft.value.device_key.trim()) return;
  const raw = barkDraft.value.server_url.trim();
  if (!raw || !/^https?:\/\//i.test(raw)) return;
  const savedServer = (
    localSettings.value.bark.server_url || COLABONE_DEFAULT_BARK_SERVER_URL
  )
    .trim()
    .replace(/\/+$/, "");
  if (
    localSettings.value.bark.has_device_key &&
    !raw.includes("?") &&
    raw.replace(/\/+$/, "") === savedServer
  ) {
    return;
  }
  const parsed = colabOneParseBarkEndpoint(raw);
  if (!parsed.hasEmbeddedKey || !parsed.deviceKey) return;
  barkDraft.value.server_url =
    parsed.serverUrl || COLABONE_DEFAULT_BARK_SERVER_URL;
  barkDraft.value.device_key = parsed.deviceKey;
  if (parsed.group) barkDraft.value.group = parsed.group;
  if (
    parsed.sound &&
    (COLABONE_BARK_SOUND_VALUES as readonly string[]).includes(parsed.sound)
  ) {
    barkDraft.value.sound = parsed.sound;
  }
  if (
    parsed.level &&
    (COLABONE_BARK_LEVEL_VALUES as readonly string[]).includes(parsed.level)
  ) {
    barkDraft.value.level = parsed.level;
  }
  barkTouched.value = true;
  emit("notify", t("notifications.barkSplitToast"), "info");
}

async function onRemoteSwitch(ch: RemoteChannel, checked: boolean) {
  if (props.disabled || isSavingAny.value || isChannelBusy(ch)) return;
  const view = localSettings.value[ch];
  if (checked && !view.configured) {
    if (ch === "bark") barkExpanded.value = true;
    if (ch === "telegram") telegramExpanded.value = true;
    if (ch === "email") emailExpanded.value = true;
    emit(
      "notify",
      t("notifications.toastConfigureFirst", {
        channel: channelDisplayName(ch),
      }),
      "info",
    );
    return;
  }
  savingChannel.value = ch;
  try {
    await saveSharePatch({ [ch]: { enabled: Boolean(checked) } });
    emit(
      "notify",
      checked
        ? t("notifications.toastChannelEnabled", {
            channel: channelDisplayName(ch),
          })
        : t("notifications.toastChannelDisabled", {
            channel: channelDisplayName(ch),
          }),
      "success",
    );
  } catch (err) {
    const msg = formatErr(err);
    statusError.value = msg;
    emit("notify", msg, "error");
  } finally {
    if (!isUnmounted) savingChannel.value = "";
  }
}

async function saveBark() {
  barkTouched.value = true;
  if (props.disabled || isSavingAny.value || !canSaveBark.value) return;
  savingChannel.value = "bark";
  try {
    await saveSharePatch(
      {
        bark: buildBarkSavePayload(barkDraft.value, localSettings.value.bark),
      },
      "bark",
    );
    emit(
      "notify",
      t("notifications.toastChannelSaved", {
        channel: channelDisplayName("bark"),
      }),
      "success",
    );
  } catch (err) {
    const msg = formatErr(err);
    statusError.value = msg;
    emit("notify", msg, "error");
  } finally {
    if (!isUnmounted) savingChannel.value = "";
  }
}

async function saveTelegram() {
  telegramTouched.value = true;
  if (props.disabled || isSavingAny.value || !canSaveTelegram.value) return;
  savingChannel.value = "telegram";
  try {
    await saveSharePatch(
      {
        telegram: buildTelegramSavePayload(
          telegramDraft.value,
          localSettings.value.telegram,
        ),
      },
      "telegram",
    );
    emit(
      "notify",
      t("notifications.toastChannelSaved", {
        channel: channelDisplayName("telegram"),
      }),
      "success",
    );
  } catch (err) {
    const msg = formatErr(err);
    statusError.value = msg;
    emit("notify", msg, "error");
  } finally {
    if (!isUnmounted) savingChannel.value = "";
  }
}

async function saveEmail() {
  emailTouched.value = true;
  if (props.disabled || isSavingAny.value || !canSaveEmail.value) return;
  savingChannel.value = "email";
  try {
    await saveSharePatch(
      {
        email: buildEmailSavePayload(emailDraft.value, localSettings.value.email),
      },
      "email",
    );
    emit(
      "notify",
      t("notifications.toastChannelSaved", {
        channel: channelDisplayName("email"),
      }),
      "success",
    );
  } catch (err) {
    const msg = formatErr(err);
    statusError.value = msg;
    emit("notify", msg, "error");
  } finally {
    if (!isUnmounted) savingChannel.value = "";
  }
}

async function clearChannel(ch: RemoteChannel) {
  if (props.disabled || isSavingAny.value || isChannelBusy(ch)) return;
  clearingChannel.value = ch;
  try {
    await saveSharePatch({ [ch]: { clear: true } }, ch);
    emit(
      "notify",
      t("notifications.toastChannelCleared", {
        channel: channelDisplayName(ch),
      }),
      "success",
    );
  } catch (err) {
    const msg = formatErr(err);
    statusError.value = msg;
    emit("notify", msg, "error");
  } finally {
    if (!isUnmounted) clearingChannel.value = "";
  }
}

async function testChannel(ch: RemoteChannel) {
  if (props.disabled || isBusyAny.value) return;
  testingChannel.value = ch;
  statusError.value = "";
  try {
    await colabOneCommand("share.notifications.test", {
      channel: ch,
      locale: colabOneLocaleCode.value,
    });
    emit(
      "notify",
      t("notifications.toastTestSent", { channel: channelDisplayName(ch) }),
      "success",
    );
  } catch (err) {
    const msg = formatErr(err);
    statusError.value = msg;
    emit("notify", msg, "error");
  } finally {
    if (!isUnmounted) testingChannel.value = "";
  }
}

function applyEmailPreset(preset: ColabOneSmtpPreset) {
  emailDraft.value.smtp_host = preset.host;
  emailDraft.value.smtp_port = preset.port;
  emailDraft.value.security = preset.security;
  emailTouched.value = true;
}

function onEmailSecurityChange(val: unknown) {
  const nextSec: ColabOneSmtpSecurity = normalizeColabOneSmtpSecurity(val);
  const prevPort = emailDraft.value.smtp_port;
  emailDraft.value.security = nextSec;
  if (!prevPort || isColabOneDefaultSmtpPort(prevPort)) {
    emailDraft.value.smtp_port = colabOneDefaultPortForSmtpSecurity(nextSec);
  }
  emailTouched.value = true;
}
</script>

<template>
  <AModal
    :open="open"
    :width="680"
    :style="{ maxWidth: 'calc(100vw - 24px)' }"
    :centered="true"
    :footer="null"
    :closable="!isBusyAny"
    :mask-closable="!isBusyAny"
    :keyboard="!isBusyAny"
    :z-index="1060"
    destroy-on-close
    wrap-class-name="co-guest-notif-modal-wrap"
    @cancel="emit('update:open', false)"
  >
    <template #title>
      <div class="co-gn-title">
        <span class="co-gn-title-icon" aria-hidden="true">
          <PhBellRinging :size="17" weight="duotone" />
        </span>
        <span class="co-gn-title-text">
          {{ t("workflowShare.guestNotifyModalTitle") }}
        </span>
        <ATag
          v-if="activeNotifyCount > 0"
          color="blue"
          :bordered="false"
          class="co-gn-title-tag"
          data-testid="guest-notif-active-tag"
        >
          {{
            t("workflowShare.guestNotifyActiveCount", {
              count: activeNotifyCount,
            })
          }}
        </ATag>
      </div>
    </template>

    <div class="co-gn-body" data-testid="guest-notifications-modal">
      <p class="co-gn-lead">
        {{ t("workflowShare.guestNotifyModalDesc") }}
      </p>

      <AAlert
        v-if="statusError"
        type="error"
        show-icon
        closable
        :message="statusError"
        class="co-gn-error-alert"
        data-testid="guest-notif-error-alert"
        @close="statusError = ''"
      />

      <!-- 1. Event Scope Toggles -->
      <div class="co-gn-scenario-grid" data-testid="guest-notif-events">
        <div
          class="co-gn-scenario-pill"
          :class="{ 'is-active': localSettings.notify_gpu }"
          @click="onScenarioCardClick('notify_gpu', $event)"
        >
          <span class="co-gn-pill-icon is-blue" aria-hidden="true">
            <PhLightning :size="14" weight="duotone" />
          </span>
          <span class="co-gn-pill-copy">
            <span class="co-gn-pill-title">
              {{ t("notifications.eventGpuTitle") }}
            </span>
            <span class="co-gn-pill-desc">
              {{ t("workflowShare.guestNotifyEventGpuDesc") }}
            </span>
          </span>
          <ASwitch
            size="small"
            :checked="localSettings.notify_gpu"
            :loading="savingPrefKey === 'notify_gpu'"
            :disabled="disabled || (isSavingAny && savingPrefKey !== 'notify_gpu')"
            :aria-label="t('notifications.eventGpuTitle')"
            data-testid="guest-notif-event-gpu"
            @update:checked="(v) => toggleEventPref('notify_gpu', Boolean(v))"
          />
        </div>

        <div
          class="co-gn-scenario-pill"
          :class="{ 'is-active': localSettings.notify_task }"
          @click="onScenarioCardClick('notify_task', $event)"
        >
          <span class="co-gn-pill-icon is-emerald" aria-hidden="true">
            <PhCheckCircle :size="14" weight="duotone" />
          </span>
          <span class="co-gn-pill-copy">
            <span class="co-gn-pill-title">
              {{ t("notifications.eventTaskTitle") }}
            </span>
            <span class="co-gn-pill-desc">
              {{ t("workflowShare.guestNotifyEventTaskDesc") }}
            </span>
          </span>
          <ASwitch
            size="small"
            :checked="localSettings.notify_task"
            :loading="savingPrefKey === 'notify_task'"
            :disabled="
              disabled || (isSavingAny && savingPrefKey !== 'notify_task')
            "
            :aria-label="t('notifications.eventTaskTitle')"
            data-testid="guest-notif-event-task"
            @update:checked="(v) => toggleEventPref('notify_task', Boolean(v))"
          />
        </div>

        <div
          class="co-gn-scenario-pill"
          :class="{ 'is-active': localSettings.notify_alert }"
          @click="onScenarioCardClick('notify_alert', $event)"
        >
          <span class="co-gn-pill-icon is-amber" aria-hidden="true">
            <PhWarningCircle :size="14" weight="duotone" />
          </span>
          <span class="co-gn-pill-copy">
            <span class="co-gn-pill-title">
              {{ t("notifications.eventAlertTitle") }}
            </span>
            <span class="co-gn-pill-desc">
              {{ t("workflowShare.guestNotifyEventAlertDesc") }}
            </span>
          </span>
          <ASwitch
            size="small"
            :checked="localSettings.notify_alert"
            :loading="savingPrefKey === 'notify_alert'"
            :disabled="
              disabled || (isSavingAny && savingPrefKey !== 'notify_alert')
            "
            :aria-label="t('notifications.eventAlertTitle')"
            data-testid="guest-notif-event-alert"
            @update:checked="(v) => toggleEventPref('notify_alert', Boolean(v))"
          />
        </div>
      </div>

      <!-- 2. Browser Notifications -->
      <section class="co-gn-card" data-testid="guest-notif-browser-card">
        <div class="co-gn-card-head">
          <div class="co-gn-card-info">
            <div class="co-gn-card-title-row">
              <span class="co-gn-pill-icon is-blue" aria-hidden="true">
                <PhGlobe :size="14" weight="duotone" />
              </span>
              <h3 class="co-gn-card-title">
                {{ t("notifications.browserTitle") }}
              </h3>
              <ATag
                :color="browserStatusTag.color"
                :bordered="false"
                data-testid="guest-notif-browser-status"
              >
                {{ browserStatusTag.label }}
              </ATag>
            </div>
            <p class="co-gn-card-desc">
              {{ t("notifications.browserDesc") }}
            </p>
          </div>
          <div class="co-gn-card-controls">
            <AButton
              v-if="browserPermission === 'default'"
              size="small"
              type="primary"
              ghost
              data-testid="guest-notif-browser-request-btn"
              @click="emit('request-browser-permission')"
            >
              {{ t("notifications.browserRequestBtn") }}
            </AButton>
            <AButton
              v-else-if="browserPermission === 'granted'"
              size="small"
              data-testid="guest-notif-browser-test-btn"
              @click="emit('test-browser')"
            >
              {{ t("notifications.browserTestBtn") }}
            </AButton>
            <ASwitch
              size="small"
              :checked="browserIsActive"
              :disabled="!browserCanToggle"
              :aria-label="t('notifications.browserSwitchAria')"
              data-testid="guest-notif-browser-switch"
              @update:checked="(v) => emit('toggle-browser', Boolean(v))"
            />
          </div>
        </div>

        <p
          v-if="browserPermission === 'insecure'"
          class="co-gn-inline-note is-warn"
          data-testid="guest-notif-browser-insecure-hint"
        >
          {{ t("notifications.browserInsecureHint") }}
        </p>
        <p
          v-else-if="browserPermission === 'denied'"
          class="co-gn-inline-note is-danger"
          data-testid="guest-notif-browser-denied-hint"
        >
          {{ t("notifications.browserDeniedHint") }}
        </p>
        <p
          v-else-if="browserPermission === 'unsupported'"
          class="co-gn-inline-note"
        >
          {{ t("notifications.browserUnsupportedHint") }}
        </p>

        <div
          v-if="browserPermission === 'granted' && browserPrefs.enabled"
          class="co-gn-subrow"
        >
          <div class="co-gn-subrow-copy">
            <span class="co-gn-subrow-title">
              {{ t("notifications.browserUnfocusedTitle") }}
            </span>
            <span class="co-gn-subrow-desc">
              {{ t("notifications.browserUnfocusedDesc") }}
            </span>
          </div>
          <ASwitch
            size="small"
            :checked="browserPrefs.onlyWhenUnfocused"
            :aria-label="t('notifications.browserUnfocusedTitle')"
            data-testid="guest-notif-browser-unfocused-switch"
            @update:checked="(v) => emit('toggle-browser-unfocused', Boolean(v))"
          />
        </div>
      </section>

      <!-- 3. Remote Push Channels Header -->
      <div class="co-gn-section-divider">
        <span>{{ t("workflowShare.guestNotifyRemoteSectionTitle") }}</span>
      </div>

      <!-- 3a. Bark Push (Prioritized #1 & Expanded by Default) -->
      <section
        class="co-gn-card is-priority"
        data-testid="guest-notif-bark-card"
      >
        <div class="co-gn-card-head">
          <div class="co-gn-card-info">
            <div class="co-gn-card-title-row">
              <span class="co-gn-pill-icon is-amber" aria-hidden="true">
                <PhDeviceMobile :size="14" weight="duotone" />
              </span>
              <h3 class="co-gn-card-title">
                {{ t("notifications.barkTitle") }}
              </h3>
              <ATag color="blue" :bordered="false">
                {{ t("notifications.barkPriorityTag") }}
              </ATag>
              <ATag
                v-if="localSettings.bark.configured && localSettings.bark.enabled"
                color="success"
                :bordered="false"
              >
                {{ t("notifications.statusEnabled") }}
              </ATag>
              <ATag
                v-else-if="localSettings.bark.configured"
                :bordered="false"
              >
                {{ t("notifications.statusConfigured") }}
              </ATag>
              <ATag
                v-if="(localSettings.bark.recipient_count || 0) > 1"
                color="geekblue"
                :bordered="false"
                data-testid="guest-notif-bark-count-tag"
              >
                {{
                  t("notifications.recipientsCountTag", {
                    count: localSettings.bark.recipient_count || 0,
                  })
                }}
              </ATag>
            </div>
            <p class="co-gn-card-desc">
              {{ t("notifications.barkDesc") }}
            </p>
          </div>
          <div class="co-gn-card-controls">
            <ASwitch
              size="small"
              :checked="localSettings.bark.enabled"
              :loading="savingChannel === 'bark'"
              :disabled="disabled || isChannelBusy('bark') || isSavingAny"
              :aria-label="t('notifications.barkSwitchAria')"
              data-testid="guest-notif-bark-switch"
              @update:checked="(v) => onRemoteSwitch('bark', Boolean(v))"
            />
            <AButton
              size="small"
              :disabled="disabled"
              data-testid="guest-notif-bark-expand-btn"
              @click="barkExpanded = !barkExpanded"
            >
              {{
                barkExpanded
                  ? t("common.collapse")
                  : localSettings.bark.configured
                    ? t("notifications.editBtn")
                    : t("notifications.configureBtn")
              }}
            </AButton>
          </div>
        </div>

        <div
          v-if="barkExpanded"
          class="co-gn-form"
          data-testid="guest-notif-bark-panel"
        >
          <div class="co-gn-field">
            <div class="co-gn-label-row">
              <label for="co-gn-bark-keys" class="co-gn-label">
                {{ t("notifications.barkKeyLabel") }}
              </label>
              <span
                v-if="barkParsedDraftCount > 0"
                class="co-gn-count-pill"
                data-testid="guest-notif-bark-parsed-count"
              >
                {{
                  t("notifications.recipientsCountTag", {
                    count: barkParsedDraftCount,
                  })
                }}
              </span>
            </div>
            <ATextarea
              id="co-gn-bark-keys"
              v-model:value="barkDraft.device_key"
              :auto-size="{ minRows: 2, maxRows: 4 }"
              :disabled="disabled || isChannelBusy('bark') || isSavingAny"
              :placeholder="
                localSettings.bark.has_device_key
                  ? barkKeySavedPlaceholder
                  : t('notifications.barkMultiKeyPlaceholder')
              "
              data-testid="guest-notif-bark-keys-input"
              @update:value="barkTouched = true"
            />
            <span class="co-gn-hint">
              {{ t("notifications.barkMultiKeyHint") }}
            </span>
          </div>

          <div class="co-gn-grid-2">
            <div class="co-gn-field">
              <label for="co-gn-bark-server" class="co-gn-label">
                {{ t("notifications.barkServerLabel") }}
              </label>
              <AInput
                id="co-gn-bark-server"
                v-model:value="barkDraft.server_url"
                :disabled="disabled || isChannelBusy('bark') || isSavingAny"
                :placeholder="COLABONE_DEFAULT_BARK_SERVER_URL"
                autocomplete="off"
                data-testid="guest-notif-bark-server-input"
                @update:value="barkTouched = true"
                @blur="tryAutoSplitBarkServer"
              />
            </div>

            <div class="co-gn-field">
              <label for="co-gn-bark-group" class="co-gn-label">
                {{ t("notifications.barkGroupLabel") }}
              </label>
              <AInput
                id="co-gn-bark-group"
                v-model:value="barkDraft.group"
                :disabled="disabled || isChannelBusy('bark') || isSavingAny"
                :placeholder="COLABONE_DEFAULT_BARK_GROUP"
                autocomplete="off"
                @update:value="barkTouched = true"
              />
            </div>
          </div>

          <div class="co-gn-grid-2">
            <div class="co-gn-field">
              <label for="co-gn-bark-sound" class="co-gn-label">
                {{ t("notifications.barkSoundLabel") }}
              </label>
              <ASelect
                id="co-gn-bark-sound"
                :value="barkDraft.sound"
                :disabled="disabled || isChannelBusy('bark') || isSavingAny"
                @change="
                  (v) => {
                    barkDraft.sound = String(v ?? '');
                    barkTouched = true;
                  }
                "
              >
                <ASelectOption
                  v-for="opt in barkSoundOptions"
                  :key="opt.value || 'default'"
                  :value="opt.value"
                >
                  {{ opt.label }}
                </ASelectOption>
              </ASelect>
            </div>

            <div class="co-gn-field">
              <label for="co-gn-bark-level" class="co-gn-label">
                {{ t("notifications.barkLevelLabel") }}
              </label>
              <ASelect
                id="co-gn-bark-level"
                :value="barkDraft.level"
                :disabled="disabled || isChannelBusy('bark') || isSavingAny"
                @change="
                  (v) => {
                    barkDraft.level = String(v ?? '');
                    barkTouched = true;
                  }
                "
              >
                <ASelectOption
                  v-for="opt in barkLevelOptions"
                  :key="opt.value || 'auto'"
                  :value="opt.value"
                >
                  {{ opt.label }}
                </ASelectOption>
              </ASelect>
            </div>
          </div>

          <p
            v-if="barkTouched && barkValidationErrorKey"
            class="co-gn-validation"
            role="status"
          >
            {{ t(barkValidationErrorKey) }}
          </p>

          <ASpace :size="8" wrap class="co-gn-actions">
            <ColabOneTooltip
              :title="barkSaveTooltip"
              :disabled="!barkSaveTooltip"
              placement="top"
            >
              <span class="co-gn-tooltip-wrap">
                <AButton
                  type="primary"
                  size="small"
                  :loading="savingChannel === 'bark'"
                  :disabled="
                    disabled ||
                    isChannelBusy('bark') ||
                    isSavingAny ||
                    !canSaveBark
                  "
                  data-testid="guest-notif-bark-save-btn"
                  @click="saveBark"
                >
                  {{ t("notifications.saveBtn") }}
                </AButton>
              </span>
            </ColabOneTooltip>
            <ColabOneTooltip
              :title="barkTestTooltip"
              :disabled="!barkTestTooltip"
              placement="top"
            >
              <span class="co-gn-tooltip-wrap">
                <AButton
                  size="small"
                  :loading="testingChannel === 'bark'"
                  :disabled="
                    disabled ||
                    !localSettings.bark.configured ||
                    barkDirty ||
                    isBusyAny
                  "
                  data-testid="guest-notif-bark-test-btn"
                  @click="testChannel('bark')"
                >
                  {{ t("notifications.testBtn") }}
                </AButton>
              </span>
            </ColabOneTooltip>
            <APopconfirm
              v-if="localSettings.bark.configured"
              placement="topRight"
              :title="
                t('notifications.clearConfirmTitle', {
                  channel: channelDisplayName('bark'),
                })
              "
              :description="t('notifications.clearConfirmDesc')"
              :ok-text="t('notifications.clearBtn')"
              :cancel-text="t('common.cancel')"
              :ok-button-props="{ danger: true }"
              :disabled="disabled || isBusyAny"
              @confirm="clearChannel('bark')"
            >
              <AButton
                size="small"
                type="link"
                danger
                :loading="clearingChannel === 'bark'"
                :disabled="disabled || isBusyAny"
                data-testid="guest-notif-bark-clear-btn"
              >
                {{ t("notifications.clearBtn") }}
              </AButton>
            </APopconfirm>
          </ASpace>
        </div>
      </section>

      <div class="co-gn-optional-label">
        {{ t("workflowShare.guestNotifyOtherChannelsHint") }}
      </div>

      <!-- 3b. Telegram Bot (Optional, Collapsed by Default) -->
      <section class="co-gn-card" data-testid="guest-notif-telegram-card">
        <div class="co-gn-card-head">
          <div class="co-gn-card-info">
            <div class="co-gn-card-title-row">
              <span class="co-gn-pill-icon is-sky" aria-hidden="true">
                <ColabOneBrandIcon name="telegram" :size="14" />
              </span>
              <h3 class="co-gn-card-title">
                {{ t("notifications.telegramTitle") }}
              </h3>
              <ATag
                v-if="
                  localSettings.telegram.configured &&
                  localSettings.telegram.enabled
                "
                color="success"
                :bordered="false"
              >
                {{ t("notifications.statusEnabled") }}
              </ATag>
              <ATag
                v-else-if="localSettings.telegram.configured"
                :bordered="false"
              >
                {{ t("notifications.statusConfigured") }}
              </ATag>
              <ATag v-else :bordered="false">{{ t("common.optional") }}</ATag>
              <ATag
                v-if="(localSettings.telegram.recipient_count || 0) > 1"
                color="geekblue"
                :bordered="false"
                data-testid="guest-notif-telegram-count-tag"
              >
                {{
                  t("notifications.recipientsCountTag", {
                    count: localSettings.telegram.recipient_count || 0,
                  })
                }}
              </ATag>
            </div>
            <p class="co-gn-card-desc">
              {{ t("notifications.telegramDesc") }}
            </p>
          </div>
          <div class="co-gn-card-controls">
            <ASwitch
              size="small"
              :checked="localSettings.telegram.enabled"
              :loading="savingChannel === 'telegram'"
              :disabled="disabled || isChannelBusy('telegram') || isSavingAny"
              :aria-label="t('notifications.telegramSwitchAria')"
              data-testid="guest-notif-telegram-switch"
              @update:checked="(v) => onRemoteSwitch('telegram', Boolean(v))"
            />
            <AButton
              size="small"
              :disabled="disabled"
              data-testid="guest-notif-telegram-expand-btn"
              @click="telegramExpanded = !telegramExpanded"
            >
              {{
                telegramExpanded
                  ? t("common.collapse")
                  : localSettings.telegram.configured
                    ? t("notifications.editBtn")
                    : t("notifications.configureBtn")
              }}
            </AButton>
          </div>
        </div>

        <div
          v-if="telegramExpanded"
          class="co-gn-form"
          data-testid="guest-notif-telegram-panel"
        >
          <div class="co-gn-field">
            <label for="co-gn-tg-token" class="co-gn-label">
              {{ t("notifications.telegramBotTokenLabel") }}
            </label>
            <ColabOneSecretInput
              id="co-gn-tg-token"
              v-model:value="telegramDraft.bot_token"
              :has-saved="localSettings.telegram.has_bot_token"
              :disabled="disabled || isChannelBusy('telegram') || isSavingAny"
              autocomplete="new-password"
              :aria-label="t('notifications.telegramBotTokenLabel')"
              :placeholder="t('notifications.telegramBotTokenPlaceholder')"
              :saved-placeholder="telegramBotTokenSavedPlaceholder"
              @update:value="telegramTouched = true"
            />
          </div>

          <div class="co-gn-field">
            <div class="co-gn-label-row">
              <label for="co-gn-tg-chat-ids" class="co-gn-label">
                {{ t("notifications.telegramChatIdLabel") }}
              </label>
              <span
                v-if="telegramParsedDraftCount > 0"
                class="co-gn-count-pill"
                data-testid="guest-notif-telegram-parsed-count"
              >
                {{
                  t("notifications.recipientsCountTag", {
                    count: telegramParsedDraftCount,
                  })
                }}
              </span>
            </div>
            <ATextarea
              id="co-gn-tg-chat-ids"
              v-model:value="telegramDraft.chat_id"
              :auto-size="{ minRows: 2, maxRows: 4 }"
              :disabled="disabled || isChannelBusy('telegram') || isSavingAny"
              :placeholder="t('notifications.telegramMultiChatIdPlaceholder')"
              data-testid="guest-notif-telegram-chat-ids-input"
              @update:value="telegramTouched = true"
            />
            <span class="co-gn-hint">
              {{ t("notifications.telegramMultiChatIdHint") }}
            </span>
          </div>

          <div class="co-gn-grid-2">
            <div class="co-gn-field">
              <label for="co-gn-tg-api" class="co-gn-label">
                {{ t("notifications.telegramApiBaseLabel") }}
              </label>
              <AInput
                id="co-gn-tg-api"
                v-model:value="telegramDraft.api_base_url"
                :disabled="disabled || isChannelBusy('telegram') || isSavingAny"
                :placeholder="t('notifications.telegramApiBasePlaceholder')"
                autocomplete="off"
                @update:value="telegramTouched = true"
              />
            </div>

            <div class="co-gn-field">
              <div class="co-gn-label-row">
                <label for="co-gn-tg-proxy" class="co-gn-label">
                  {{ t("notifications.telegramProxyLabel") }}
                </label>
                <button
                  v-if="
                    localSettings.telegram.has_proxy &&
                    !telegramDraft.proxy_url.trim()
                  "
                  type="button"
                  class="co-gn-inline-link"
                  :disabled="disabled || isChannelBusy('telegram') || isSavingAny"
                  @click="
                    telegramDraft.clear_proxy = !telegramDraft.clear_proxy;
                    telegramTouched = true;
                  "
                >
                  {{
                    telegramDraft.clear_proxy
                      ? t("notifications.telegramUndoClearProxyBtn")
                      : t("notifications.telegramClearProxyBtn")
                  }}
                </button>
              </div>
              <ColabOneSecretInput
                id="co-gn-tg-proxy"
                v-model:value="telegramDraft.proxy_url"
                :has-saved="
                  localSettings.telegram.has_proxy && !telegramDraft.clear_proxy
                "
                :disabled="disabled || isChannelBusy('telegram') || isSavingAny"
                autocomplete="new-password"
                :aria-label="t('notifications.telegramProxyLabel')"
                :placeholder="t('notifications.telegramProxyPlaceholder')"
                :saved-placeholder="telegramProxySavedPlaceholder"
                @update:value="
                  (v) => {
                    telegramTouched = true;
                    if (v.trim()) telegramDraft.clear_proxy = false;
                  }
                "
              />
            </div>
          </div>

          <div class="co-gn-subrow">
            <div class="co-gn-subrow-copy">
              <span class="co-gn-subrow-title">
                {{ t("notifications.telegramPreviewTitle") }}
              </span>
              <span class="co-gn-subrow-desc">
                {{ t("notifications.telegramPreviewDesc") }}
              </span>
            </div>
            <ASwitch
              size="small"
              :checked="telegramDraft.send_preview_image"
              :disabled="disabled || isChannelBusy('telegram') || isSavingAny"
              @update:checked="
                (v) => {
                  telegramDraft.send_preview_image = Boolean(v);
                  telegramTouched = true;
                }
              "
            />
          </div>

          <p
            v-if="telegramTouched && telegramValidationErrorKey"
            class="co-gn-validation"
            role="status"
          >
            {{ t(telegramValidationErrorKey) }}
          </p>

          <ASpace :size="8" wrap class="co-gn-actions">
            <ColabOneTooltip
              :title="telegramSaveTooltip"
              :disabled="!telegramSaveTooltip"
              placement="top"
            >
              <span class="co-gn-tooltip-wrap">
                <AButton
                  type="primary"
                  size="small"
                  :loading="savingChannel === 'telegram'"
                  :disabled="
                    disabled ||
                    isChannelBusy('telegram') ||
                    isSavingAny ||
                    !canSaveTelegram
                  "
                  data-testid="guest-notif-telegram-save-btn"
                  @click="saveTelegram"
                >
                  {{ t("notifications.saveBtn") }}
                </AButton>
              </span>
            </ColabOneTooltip>
            <ColabOneTooltip
              :title="telegramTestTooltip"
              :disabled="!telegramTestTooltip"
              placement="top"
            >
              <span class="co-gn-tooltip-wrap">
                <AButton
                  size="small"
                  :loading="testingChannel === 'telegram'"
                  :disabled="
                    disabled ||
                    !localSettings.telegram.configured ||
                    telegramDirty ||
                    isBusyAny
                  "
                  data-testid="guest-notif-telegram-test-btn"
                  @click="testChannel('telegram')"
                >
                  {{ t("notifications.testBtn") }}
                </AButton>
              </span>
            </ColabOneTooltip>
            <APopconfirm
              v-if="localSettings.telegram.configured"
              placement="topRight"
              :title="
                t('notifications.clearConfirmTitle', {
                  channel: channelDisplayName('telegram'),
                })
              "
              :description="t('notifications.clearConfirmDesc')"
              :ok-text="t('notifications.clearBtn')"
              :cancel-text="t('common.cancel')"
              :ok-button-props="{ danger: true }"
              :disabled="disabled || isBusyAny"
              @confirm="clearChannel('telegram')"
            >
              <AButton
                size="small"
                type="link"
                danger
                :loading="clearingChannel === 'telegram'"
                :disabled="disabled || isBusyAny"
                data-testid="guest-notif-telegram-clear-btn"
              >
                {{ t("notifications.clearBtn") }}
              </AButton>
            </APopconfirm>
          </ASpace>
        </div>
      </section>

      <!-- 3c. Email SMTP (Optional, Collapsed by Default) -->
      <section class="co-gn-card" data-testid="guest-notif-email-card">
        <div class="co-gn-card-head">
          <div class="co-gn-card-info">
            <div class="co-gn-card-title-row">
              <span class="co-gn-pill-icon is-emerald" aria-hidden="true">
                <PhEnvelopeSimple :size="14" weight="duotone" />
              </span>
              <h3 class="co-gn-card-title">
                {{ t("notifications.emailTitle") }}
              </h3>
              <ATag
                v-if="
                  localSettings.email.configured && localSettings.email.enabled
                "
                color="success"
                :bordered="false"
              >
                {{ t("notifications.statusEnabled") }}
              </ATag>
              <ATag
                v-else-if="localSettings.email.configured"
                :bordered="false"
              >
                {{ t("notifications.statusConfigured") }}
              </ATag>
              <ATag v-else :bordered="false">{{ t("common.optional") }}</ATag>
              <ATag
                v-if="(localSettings.email.recipient_count || 0) > 1"
                color="geekblue"
                :bordered="false"
              >
                {{
                  t("notifications.recipientsCountTag", {
                    count: localSettings.email.recipient_count || 0,
                  })
                }}
              </ATag>
            </div>
            <p class="co-gn-card-desc">
              {{ t("notifications.emailDesc") }}
            </p>
          </div>
          <div class="co-gn-card-controls">
            <ASwitch
              size="small"
              :checked="localSettings.email.enabled"
              :loading="savingChannel === 'email'"
              :disabled="disabled || isChannelBusy('email') || isSavingAny"
              :aria-label="t('notifications.emailSwitchAria')"
              data-testid="guest-notif-email-switch"
              @update:checked="(v) => onRemoteSwitch('email', Boolean(v))"
            />
            <AButton
              size="small"
              :disabled="disabled"
              data-testid="guest-notif-email-expand-btn"
              @click="emailExpanded = !emailExpanded"
            >
              {{
                emailExpanded
                  ? t("common.collapse")
                  : localSettings.email.configured
                    ? t("notifications.editBtn")
                    : t("notifications.configureBtn")
              }}
            </AButton>
          </div>
        </div>

        <div
          v-if="emailExpanded"
          class="co-gn-form"
          data-testid="guest-notif-email-panel"
        >
          <div class="co-gn-preset-row">
            <span class="co-gn-label">
              {{ t("notifications.emailPresetsLabel") }}
            </span>
            <div class="co-gn-presets">
              <button
                v-for="preset in COLABONE_SMTP_PRESETS"
                :key="preset.id"
                type="button"
                class="co-gn-preset-chip"
                :class="{ 'is-active': matchedEmailPresetId === preset.id }"
                :disabled="disabled || isChannelBusy('email') || isSavingAny"
                @click="applyEmailPreset(preset)"
              >
                <ColabOneBrandIcon
                  v-if="resolveColabOneSmtpPresetBrand(preset.id)"
                  :name="resolveColabOneSmtpPresetBrand(preset.id)!"
                  :size="13"
                />
                <PhEnvelopeSimple v-else :size="13" aria-hidden="true" />
                <span>{{ t(preset.labelKey) }}</span>
              </button>
            </div>
          </div>

          <div class="co-gn-grid-3">
            <div class="co-gn-field">
              <label for="co-gn-email-host" class="co-gn-label">
                {{ t("notifications.emailHostLabel") }}
              </label>
              <AInput
                id="co-gn-email-host"
                v-model:value="emailDraft.smtp_host"
                :disabled="disabled || isChannelBusy('email') || isSavingAny"
                :placeholder="t('notifications.emailHostPlaceholder')"
                autocomplete="off"
                @update:value="emailTouched = true"
              />
            </div>

            <div class="co-gn-field">
              <label for="co-gn-email-port" class="co-gn-label">
                {{ t("notifications.emailPortLabel") }}
              </label>
              <AInputNumber
                id="co-gn-email-port"
                :value="emailDraft.smtp_port ?? undefined"
                :min="COLABONE_MIN_SMTP_PORT"
                :max="COLABONE_MAX_SMTP_PORT"
                :step="1"
                :precision="0"
                :disabled="disabled || isChannelBusy('email') || isSavingAny"
                style="width: 100%"
                @update:value="
                  (raw) => {
                    if (raw === null || raw === '') {
                      emailDraft.smtp_port = null;
                    } else {
                      const num = typeof raw === 'number' ? raw : Number(raw);
                      emailDraft.smtp_port = Number.isFinite(num)
                        ? Math.trunc(num)
                        : null;
                    }
                    emailTouched = true;
                  }
                "
              />
            </div>

            <div class="co-gn-field">
              <label for="co-gn-email-sec" class="co-gn-label">
                {{ t("notifications.emailSecurityLabel") }}
              </label>
              <ASelect
                id="co-gn-email-sec"
                :value="emailDraft.security"
                :disabled="disabled || isChannelBusy('email') || isSavingAny"
                @change="onEmailSecurityChange"
              >
                <ASelectOption value="tls">
                  {{ t("notifications.emailSecurityTls") }}
                </ASelectOption>
                <ASelectOption value="starttls">
                  {{ t("notifications.emailSecurityStarttls") }}
                </ASelectOption>
                <ASelectOption value="none">
                  {{ t("notifications.emailSecurityNone") }}
                </ASelectOption>
              </ASelect>
            </div>
          </div>

          <div class="co-gn-grid-2">
            <div class="co-gn-field">
              <label for="co-gn-email-user" class="co-gn-label">
                {{ t("notifications.emailUsernameLabel") }}
              </label>
              <AInput
                id="co-gn-email-user"
                v-model:value="emailDraft.username"
                :disabled="disabled || isChannelBusy('email') || isSavingAny"
                :placeholder="t('notifications.emailUsernamePlaceholder')"
                autocomplete="off"
                @update:value="emailTouched = true"
              />
            </div>

            <div class="co-gn-field">
              <div class="co-gn-label-row">
                <label for="co-gn-email-pass" class="co-gn-label">
                  {{ t("notifications.emailPasswordLabel") }}
                </label>
                <button
                  v-if="localSettings.email.has_password && !emailDraft.password"
                  type="button"
                  class="co-gn-inline-link"
                  :disabled="disabled || isChannelBusy('email') || isSavingAny"
                  @click="
                    emailDraft.clear_password = !emailDraft.clear_password;
                    emailTouched = true;
                  "
                >
                  {{
                    emailDraft.clear_password
                      ? t("notifications.emailUndoClearPasswordBtn")
                      : t("notifications.emailClearPasswordBtn")
                  }}
                </button>
              </div>
              <ColabOneSecretInput
                id="co-gn-email-pass"
                v-model:value="emailDraft.password"
                :has-saved="
                  localSettings.email.has_password && !emailDraft.clear_password
                "
                :disabled="disabled || isChannelBusy('email') || isSavingAny"
                autocomplete="new-password"
                :aria-label="t('notifications.emailPasswordLabel')"
                :placeholder="t('notifications.emailPasswordPlaceholder')"
                :saved-placeholder="
                  t('notifications.emailPasswordSavedPlaceholder')
                "
                @update:value="
                  (v) => {
                    emailTouched = true;
                    if (v) emailDraft.clear_password = false;
                  }
                "
              />
            </div>
          </div>

          <div class="co-gn-grid-2">
            <div class="co-gn-field">
              <label for="co-gn-email-from" class="co-gn-label">
                {{ t("notifications.emailFromAddressLabel") }}
              </label>
              <AInput
                id="co-gn-email-from"
                v-model:value="emailDraft.from_address"
                :disabled="disabled || isChannelBusy('email') || isSavingAny"
                :placeholder="t('notifications.emailFromAddressPlaceholder')"
                autocomplete="off"
                @update:value="emailTouched = true"
              />
            </div>

            <div class="co-gn-field">
              <label for="co-gn-email-from-name" class="co-gn-label">
                {{ t("notifications.emailFromNameLabel") }}
              </label>
              <AInput
                id="co-gn-email-from-name"
                v-model:value="emailDraft.from_name"
                :disabled="disabled || isChannelBusy('email') || isSavingAny"
                :placeholder="COLABONE_DEFAULT_EMAIL_FROM_NAME"
                autocomplete="off"
                @update:value="emailTouched = true"
              />
            </div>
          </div>

          <div class="co-gn-field">
            <div class="co-gn-label-row">
              <label for="co-gn-email-to" class="co-gn-label">
                {{ t("notifications.emailToLabel") }}
              </label>
              <span v-if="emailParsedDraftCount > 0" class="co-gn-count-pill">
                {{
                  t("notifications.recipientsCountTag", {
                    count: emailParsedDraftCount,
                  })
                }}
              </span>
            </div>
            <ATextarea
              id="co-gn-email-to"
              v-model:value="emailDraft.to_addresses"
              :auto-size="{ minRows: 2, maxRows: 3 }"
              :disabled="disabled || isChannelBusy('email') || isSavingAny"
              :placeholder="t('notifications.emailToPlaceholder')"
              @update:value="emailTouched = true"
            />
            <span class="co-gn-hint">{{ t("notifications.emailToHint") }}</span>
          </div>

          <div class="co-gn-subrow">
            <div class="co-gn-subrow-copy">
              <span class="co-gn-subrow-title">
                {{ t("notifications.emailEmbedPreviewTitle") }}
              </span>
              <span class="co-gn-subrow-desc">
                {{ t("notifications.emailEmbedPreviewDesc") }}
              </span>
            </div>
            <ASwitch
              size="small"
              :checked="emailDraft.embed_preview_image"
              :disabled="disabled || isChannelBusy('email') || isSavingAny"
              @update:checked="
                (v) => {
                  emailDraft.embed_preview_image = Boolean(v);
                  emailTouched = true;
                }
              "
            />
          </div>

          <p
            v-if="emailTouched && emailValidationErrorKey"
            class="co-gn-validation"
            role="status"
          >
            {{ t(emailValidationErrorKey) }}
          </p>

          <ASpace :size="8" wrap class="co-gn-actions">
            <ColabOneTooltip
              :title="emailSaveTooltip"
              :disabled="!emailSaveTooltip"
              placement="top"
            >
              <span class="co-gn-tooltip-wrap">
                <AButton
                  type="primary"
                  size="small"
                  :loading="savingChannel === 'email'"
                  :disabled="
                    disabled ||
                    isChannelBusy('email') ||
                    isSavingAny ||
                    !canSaveEmail
                  "
                  data-testid="guest-notif-email-save-btn"
                  @click="saveEmail"
                >
                  {{ t("notifications.saveBtn") }}
                </AButton>
              </span>
            </ColabOneTooltip>
            <ColabOneTooltip
              :title="emailTestTooltip"
              :disabled="!emailTestTooltip"
              placement="top"
            >
              <span class="co-gn-tooltip-wrap">
                <AButton
                  size="small"
                  :loading="testingChannel === 'email'"
                  :disabled="
                    disabled ||
                    !localSettings.email.configured ||
                    emailDirty ||
                    isBusyAny
                  "
                  data-testid="guest-notif-email-test-btn"
                  @click="testChannel('email')"
                >
                  {{ t("notifications.testBtn") }}
                </AButton>
              </span>
            </ColabOneTooltip>
            <APopconfirm
              v-if="localSettings.email.configured"
              placement="topRight"
              :title="
                t('notifications.clearConfirmTitle', {
                  channel: channelDisplayName('email'),
                })
              "
              :description="t('notifications.clearConfirmDesc')"
              :ok-text="t('notifications.clearBtn')"
              :cancel-text="t('common.cancel')"
              :ok-button-props="{ danger: true }"
              :disabled="disabled || isBusyAny"
              @confirm="clearChannel('email')"
            >
              <AButton
                size="small"
                type="link"
                danger
                :loading="clearingChannel === 'email'"
                :disabled="disabled || isBusyAny"
                data-testid="guest-notif-email-clear-btn"
              >
                {{ t("notifications.clearBtn") }}
              </AButton>
            </APopconfirm>
          </ASpace>
        </div>
      </section>

      <p class="co-gn-security-foot">
        {{ t("workflowShare.guestNotifyPublicEndpointHint") }}
      </p>
    </div>
  </AModal>
</template>

<style scoped>
.co-gn-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.co-gn-title-icon {
  width: 26px;
  height: 26px;
  border-radius: 8px;
  display: grid;
  place-items: center;
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-gn-title-text {
  font-size: 15px;
  font-weight: 600;
  color: var(--co-text);
}

.co-gn-title-tag {
  margin-inline-end: 0;
  border-radius: var(--co-radius-pill);
  font-size: 11px;
}

.co-gn-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.co-gn-lead {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--co-muted);
}

.co-gn-error-alert {
  border-radius: 10px;
}

.co-gn-scenario-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.co-gn-scenario-pill {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 10px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.co-gn-scenario-pill.is-active {
  border-color: rgba(59, 130, 246, 0.34);
  background: var(--co-selected);
}

.co-gn-pill-icon {
  width: 24px;
  height: 24px;
  border-radius: 7px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.co-gn-pill-icon.is-blue {
  background: rgba(59, 130, 246, 0.12);
  color: var(--co-accent);
}

.co-gn-pill-icon.is-emerald {
  background: rgba(16, 185, 129, 0.14);
  color: #10b981;
}

.co-gn-pill-icon.is-amber {
  background: rgba(245, 158, 11, 0.14);
  color: #f59e0b;
}

.co-gn-pill-icon.is-sky {
  background: rgba(14, 165, 233, 0.14);
  color: #0ea5e9;
}

.co-gn-pill-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.co-gn-pill-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--co-text);
  line-height: 1.3;
}

.co-gn-pill-desc {
  font-size: 11px;
  color: var(--co-muted);
  line-height: 1.3;
}

.co-gn-section-divider {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--co-secondary-text);
  margin-top: 2px;
}

.co-gn-optional-label {
  font-size: 11.5px;
  font-weight: 500;
  color: var(--co-muted);
  margin-top: 2px;
}

.co-gn-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 13px;
  border-radius: 12px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
}

.co-gn-card.is-priority {
  border-color: rgba(59, 130, 246, 0.34);
  background: color-mix(in srgb, var(--co-selected) 36%, var(--co-subtle));
}

.co-gn-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.co-gn-card-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.co-gn-card-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.co-gn-card-title {
  margin: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-gn-card-desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-gn-card-controls {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.co-gn-inline-note {
  margin: 0;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-gn-inline-note.is-warn {
  color: #d97706;
}

.co-gn-inline-note.is-danger {
  color: var(--co-danger-text);
}

.co-gn-subrow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 10px;
  border-radius: 9px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
}

.co-gn-subrow-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.co-gn-subrow-title {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--co-text);
}

.co-gn-subrow-desc {
  font-size: 11.5px;
  color: var(--co-muted);
  line-height: 1.4;
}

.co-gn-form {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 8px;
  border-top: 1px solid var(--co-border-secondary);
}

.co-gn-grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.co-gn-grid-3 {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(0, 0.7fr) minmax(0, 0.9fr);
  gap: 10px;
}

.co-gn-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.co-gn-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-gn-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--co-text);
}

.co-gn-count-pill {
  font-size: 11px;
  font-weight: 600;
  color: var(--co-accent-strong);
  background: var(--co-selected);
  padding: 1px 7px;
  border-radius: var(--co-radius-pill);
}

.co-gn-hint {
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-gn-inline-link {
  border: none;
  background: transparent;
  padding: 0;
  font-size: 11.5px;
  color: var(--co-danger-text);
  cursor: pointer;
}

.co-gn-inline-link:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.co-gn-preset-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-gn-presets {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-gn-preset-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 9px;
  border-radius: var(--co-radius-pill);
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  color: var(--co-text);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.co-gn-preset-chip.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-gn-validation {
  margin: 0;
  font-size: 12px;
  color: var(--co-danger-text);
}

.co-gn-actions {
  margin-top: 2px;
}

.co-gn-tooltip-wrap {
  display: inline-flex;
}

.co-gn-security-foot {
  margin: 2px 0 0;
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-muted);
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  .co-gn-body {
    max-height: none;
    overflow: visible;
    padding-right: 0;
  }
}

@media (max-width: 640px) {
  .co-gn-scenario-grid,
  .co-gn-grid-2,
  .co-gn-grid-3 {
    grid-template-columns: 1fr;
  }

  .co-gn-card-head {
    flex-direction: column;
    align-items: stretch;
  }

  .co-gn-card-controls {
    justify-content: flex-end;
  }
}
</style>
