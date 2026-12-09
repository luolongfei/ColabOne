<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Dropdown as ADropdown } from "ant-design-vue";
import {
  PhCaretDown,
  PhCloudCheck,
  PhGearSix,
  PhSignOut,
  PhUser,
  PhUserPlus,
  PhWarning,
} from "@phosphor-icons/vue";
import ColabOneAccountTypeBadge from "./ColabOneAccountTypeBadge.vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import ColabOnePrivacyText from "./ColabOnePrivacyText.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import { colabOnePrivacyActive } from "./colabOnePrivacy";
import {
  colabOneAccountAvatarInitial,
  colabOneAccountAvatarTone,
  resolveColabOneSavedAccountsMax,
} from "./colabOneGoogleAccounts";
import { t } from "./i18n";
import type { ColabOneSavedAccount, ColabOneSnapshot } from "./types";

defineOptions({
  name: "ColabOneGoogleAccountSwitcher",
});

const props = withDefaults(
  defineProps<{
    account: ColabOneSnapshot["account"];
    setupColab: boolean;
    driveHeadless?: boolean;
    savedAccounts: ColabOneSavedAccount[];
    maxAccounts?: number;
    runtimeStopped: boolean;
    busy: boolean;
    operationRunning: boolean;
    snapshotLoaded: boolean;
  }>(),
  {
    driveHeadless: false,
    maxAccounts: undefined,
  },
);

const emit = defineEmits<{
  switch: [accountId: string];
  add: [];
  signIn: [];
  logout: [];
  manage: [];
}>();

const dropdownOpen = ref(false);
const triggerRef = ref<HTMLButtonElement | null>(null);

function closeDropdown(restoreFocus = false) {
  dropdownOpen.value = false;
  if (restoreFocus) {
    triggerRef.value?.focus();
  }
}

function onWindowBlur() {
  closeDropdown(false);
}

function onWindowKeydown(event: KeyboardEvent) {
  if (!dropdownOpen.value || event.key !== "Escape") return;
  event.preventDefault();
  event.stopPropagation();
  closeDropdown(true);
}

onMounted(() => {
  window.addEventListener("blur", onWindowBlur);
  window.addEventListener("keydown", onWindowKeydown);
});

onBeforeUnmount(() => {
  window.removeEventListener("blur", onWindowBlur);
  window.removeEventListener("keydown", onWindowKeydown);
});

const effectiveMax = computed(() =>
  resolveColabOneSavedAccountsMax(props.maxAccounts),
);

const isSignedIn = computed(
  () => Boolean(props.setupColab || props.account.logged_in),
);

const activeSavedAccount = computed<ColabOneSavedAccount | null>(() => {
  const fromList = props.savedAccounts.find((item) => item.active);
  if (fromList) return fromList;
  if (!isSignedIn.value) return null;
  const email = String(props.account.email ?? "").trim();
  const name = String(props.account.name ?? "").trim();
  if (!email && !name) return null;
  return {
    id: String(props.account.account_id || email || "active"),
    email,
    name,
    note: String(props.account.note ?? "").trim(),
    active: true,
    account_type: props.account.account_type || "",
    persistent_login: true,
    drive_authorized: Boolean(props.driveHeadless),
    drive_headless: Boolean(props.driveHeadless),
  };
});

const switchableAccounts = computed(() =>
  isSignedIn.value
    ? props.savedAccounts.filter((item) => !item.active)
    : props.savedAccounts,
);

const isAtMax = computed(
  () => props.savedAccounts.length >= effectiveMax.value,
);
const switchBlockedByRuntime = computed(() => !props.runtimeStopped);
const actionsLocked = computed(() => props.busy || props.operationRunning);
const canMutateActiveAccount = computed(
  () => !actionsLocked.value && !switchBlockedByRuntime.value,
);
const canAddAnother = computed(
  () => canMutateActiveAccount.value && !isAtMax.value,
);

const triggerTooltip = computed(() => {
  if (!props.snapshotLoaded) return t("common.loading");
  if (!isSignedIn.value) return t("nav.accountSwitcherSignedOutTooltip");
  const note = String(
    activeSavedAccount.value?.note || props.account.note || "",
  ).trim();
  if (note) {
    return `${t("nav.accountSwitcherTooltip")} · ${note}`;
  }
  return t("nav.accountSwitcherTooltip");
});

const triggerAvatarTone = computed(() =>
  colabOneAccountAvatarTone(
    activeSavedAccount.value || {
      id: props.account.account_id || "",
      email: props.account.email || "",
    },
  ),
);

const triggerAvatarInitial = computed(() =>
  colabOneAccountAvatarInitial(
    activeSavedAccount.value || {
      name: props.account.name || "",
      email: props.account.email || "",
    },
  ),
);

const addButtonHint = computed(() => {
  if (switchBlockedByRuntime.value) {
    return t("settings.accountsReleaseFirstHint");
  }
  if (isAtMax.value) {
    return t("settings.accountsLimitReachedHint", { max: effectiveMax.value });
  }
  return "";
});

function handleSwitch(accountId: string) {
  if (!canMutateActiveAccount.value) return;
  dropdownOpen.value = false;
  emit("switch", accountId);
}

function handleAddAnother() {
  if (!canAddAnother.value) return;
  dropdownOpen.value = false;
  emit("add");
}

function handleSignInPrimary() {
  if (!canMutateActiveAccount.value) return;
  dropdownOpen.value = false;
  emit("signIn");
}

function handleLogout() {
  if (!canMutateActiveAccount.value) return;
  dropdownOpen.value = false;
  emit("logout");
}

function handleManage() {
  dropdownOpen.value = false;
  emit("manage");
}
</script>

<template>
  <ADropdown
    v-model:open="dropdownOpen"
    :trigger="['click']"
    placement="bottomRight"
    overlay-class-name="co-acct-sw-dropdown"
    :destroy-popup-on-hide="true"
  >
    <span class="co-acct-sw-anchor">
      <ColabOneTooltip
        :title="triggerTooltip"
        :disabled="dropdownOpen"
        placement="bottom"
      >
        <button
          ref="triggerRef"
          type="button"
          class="co-acct-sw-trigger"
          :class="{
            'is-open': dropdownOpen,
            'is-signed-in': snapshotLoaded && isSignedIn,
          }"
          :disabled="!snapshotLoaded"
          :aria-label="t('nav.accountSwitcherAria')"
          :aria-expanded="dropdownOpen"
          aria-haspopup="dialog"
          data-testid="topbar-account-switcher-trigger"
        >
          <span
            v-if="snapshotLoaded && isSignedIn"
            class="co-acct-sw-trigger-avatar"
            :class="[
              `is-${triggerAvatarTone}`,
              { 'is-privacy': colabOnePrivacyActive },
            ]"
            aria-hidden="true"
          >
            <PhUser v-if="colabOnePrivacyActive" :size="14" />
            <span v-else>{{ triggerAvatarInitial }}</span>
            <span class="co-acct-sw-status-dot" />
          </span>
          <span
            v-else
            class="co-acct-sw-trigger-avatar is-guest"
            aria-hidden="true"
          >
            <ColabOneBrandIcon name="google" :size="14" />
          </span>
          <PhCaretDown :size="12" class="co-acct-sw-caret" aria-hidden="true" />
        </button>
      </ColabOneTooltip>
    </span>

    <template #overlay>
      <div
        class="co-acct-sw-card"
        role="dialog"
        :aria-label="t('nav.accountSwitcherAria')"
        data-testid="topbar-account-switcher-menu"
        @keydown.esc.stop.prevent="closeDropdown(true)"
      >
        <!-- Active account hero card (Google-style) -->
        <div v-if="isSignedIn" class="co-acct-sw-hero">
          <div class="co-acct-sw-hero-main">
            <div
              class="co-acct-sw-avatar-lg"
              :class="[
                `is-${triggerAvatarTone}`,
                { 'is-privacy': colabOnePrivacyActive },
              ]"
              aria-hidden="true"
            >
              <PhUser v-if="colabOnePrivacyActive" :size="20" />
              <span v-else>{{ triggerAvatarInitial }}</span>
            </div>

            <div class="co-acct-sw-hero-info">
              <div class="co-acct-sw-hero-title">
                <span
                  v-if="activeSavedAccount?.name || account.name"
                  class="co-acct-sw-hero-name"
                >
                  <ColabOnePrivacyText
                    :text="activeSavedAccount?.name || account.name || ''"
                    kind="name"
                  />
                </span>
                <span
                  v-else-if="activeSavedAccount?.email || account.email"
                  class="co-acct-sw-hero-name is-email"
                >
                  <ColabOnePrivacyText
                    :text="activeSavedAccount?.email || account.email || ''"
                    kind="email"
                  />
                </span>
                <span v-else class="co-acct-sw-hero-name">
                  {{ t("settings.googleCardTitle") }}
                </span>

                <ColabOneAccountTypeBadge
                  v-if="account.account_type"
                  :account-type="account.account_type"
                  class="co-acct-sw-type-inline"
                />
                <span
                  v-if="activeSavedAccount?.note || account.note"
                  class="co-acct-sw-note-pill"
                  data-testid="topbar-active-account-note"
                >
                  {{ activeSavedAccount?.note || account.note }}
                </span>
              </div>

              <div
                v-if="
                  (activeSavedAccount?.name || account.name) &&
                  (activeSavedAccount?.email || account.email)
                "
                class="co-acct-sw-hero-email"
              >
                <ColabOnePrivacyText
                  :text="activeSavedAccount?.email || account.email || ''"
                  kind="email"
                />
              </div>

              <div class="co-acct-sw-hero-meta">
                <span class="co-acct-sw-active-indicator">
                  <span class="co-acct-sw-active-dot" />
                  <span>{{ t("nav.accountActiveSession") }}</span>
                </span>
                <span
                  v-if="activeSavedAccount?.drive_headless || driveHeadless"
                  class="co-acct-sw-drive-meta"
                >
                  <PhCloudCheck :size="12" />
                  <span>{{ t("settings.accountDriveReadyMeta") }}</span>
                </span>
              </div>
            </div>
          </div>

          <div class="co-acct-sw-hero-actions">
            <button
              type="button"
              class="co-acct-sw-pill-btn"
              data-testid="topbar-account-manage-btn"
              @click="handleManage"
            >
              <PhGearSix :size="14" aria-hidden="true" />
              <span>{{ t("nav.accountManageBtn") }}</span>
            </button>

            <button
              type="button"
              class="co-acct-sw-pill-btn"
              :disabled="!canMutateActiveAccount"
              :title="
                switchBlockedByRuntime
                  ? t('settings.accountsReleaseFirstHint')
                  : ''
              "
              data-testid="topbar-account-logout-btn"
              @click="handleLogout"
            >
              <PhSignOut :size="14" aria-hidden="true" />
              <span>{{ t("settings.logout") }}</span>
            </button>
          </div>
        </div>

        <!-- Signed-out hero card -->
        <div v-else class="co-acct-sw-hero is-signed-out">
          <div class="co-acct-sw-hero-main">
            <div class="co-acct-sw-avatar-lg is-guest" aria-hidden="true">
              <ColabOneBrandIcon name="google" :size="20" />
            </div>
            <div class="co-acct-sw-hero-info">
              <div class="co-acct-sw-hero-name">
                {{ t("nav.accountSignedOutTitle") }}
              </div>
              <div class="co-acct-sw-hero-email">
                {{
                  savedAccounts.length > 0
                    ? t("nav.accountSignedOutDesc")
                    : t("nav.accountSignedOutEmptyDesc")
                }}
              </div>
            </div>
          </div>

          <div
            v-if="savedAccounts.length > 0"
            class="co-acct-sw-hero-actions is-single"
          >
            <button
              type="button"
              class="co-acct-sw-pill-btn"
              data-testid="topbar-account-manage-btn"
              @click="handleManage"
            >
              <PhGearSix :size="14" aria-hidden="true" />
              <span>{{ t("nav.accountManageBtn") }}</span>
            </button>
          </div>
        </div>

        <!-- Running instance guard notice -->
        <div
          v-if="switchBlockedByRuntime"
          class="co-acct-sw-guard"
          role="status"
          data-testid="topbar-account-runtime-guard"
        >
          <PhWarning :size="14" class="co-acct-sw-guard-icon" aria-hidden="true" />
          <span>{{ t("nav.accountReleaseBanner") }}</span>
        </div>

        <!-- Saved accounts switcher card -->
        <div class="co-acct-sw-section">
          <div
            v-if="savedAccounts.length > 0"
            class="co-acct-sw-section-head"
          >
            <span class="co-acct-sw-section-title">
              {{ t("nav.accountSwitchSection") }}
            </span>
            <span
              class="co-acct-sw-count"
              data-testid="topbar-account-count"
            >
              {{ savedAccounts.length }} / {{ effectiveMax }}
            </span>
          </div>

          <div
            v-if="switchableAccounts.length > 0"
            class="co-acct-sw-list"
            role="group"
            :aria-label="t('nav.accountSwitchSection')"
          >
            <button
              v-for="item in switchableAccounts"
              :key="item.id"
              type="button"
              class="co-acct-sw-option"
              :disabled="!canMutateActiveAccount"
              :title="
                switchBlockedByRuntime
                  ? t('settings.accountsReleaseFirstHint')
                  : ''
              "
              data-testid="topbar-account-option"
              :data-account-id="item.id"
              @click="handleSwitch(item.id)"
            >
              <span
                class="co-acct-sw-avatar-sm"
                :class="[
                  `is-${colabOneAccountAvatarTone(item)}`,
                  { 'is-privacy': colabOnePrivacyActive },
                ]"
                aria-hidden="true"
              >
                <PhUser v-if="colabOnePrivacyActive" :size="14" />
                <span v-else>{{ colabOneAccountAvatarInitial(item) }}</span>
              </span>

              <span class="co-acct-sw-option-body">
                <span class="co-acct-sw-option-top">
                  <span
                    v-if="item.name"
                    class="co-acct-sw-option-name"
                  >
                    <ColabOnePrivacyText :text="item.name" kind="name" />
                  </span>
                  <span v-else class="co-acct-sw-option-name is-email">
                    <ColabOnePrivacyText :text="item.email" kind="email" />
                  </span>

                  <ColabOneAccountTypeBadge
                    v-if="item.account_type"
                    :account-type="item.account_type"
                    class="co-acct-sw-type-inline"
                  />
                  <span v-if="item.note" class="co-acct-sw-note-pill">
                    {{ item.note }}
                  </span>
                </span>

                <span
                  v-if="item.name && item.email"
                  class="co-acct-sw-option-email"
                >
                  <ColabOnePrivacyText :text="item.email" kind="email" />
                </span>
              </span>

              <span class="co-acct-sw-option-cta">
                {{
                  isSignedIn
                    ? t("settings.accountSwitchAction")
                    : t("nav.accountUseThisAction")
                }}
              </span>
            </button>
          </div>

          <!-- Add another account / primary sign-in action -->
          <button
            v-if="savedAccounts.length > 0 || isSignedIn"
            type="button"
            class="co-acct-sw-add-btn"
            :class="{ 'has-divider': switchableAccounts.length > 0 }"
            :disabled="!canAddAnother"
            :title="addButtonHint"
            data-testid="topbar-account-add-btn"
            @click="handleAddAnother"
          >
            <span class="co-acct-sw-add-icon" aria-hidden="true">
              <PhUserPlus :size="15" />
            </span>
            <span class="co-acct-sw-add-label">
              {{
                isAtMax
                  ? t("settings.accountsLimitReachedHint", {
                      max: effectiveMax,
                    })
                  : t("nav.accountAddAnother")
              }}
            </span>
          </button>

          <button
            v-else
            type="button"
            class="co-acct-sw-signin-btn"
            :disabled="!canMutateActiveAccount"
            data-testid="topbar-account-signin-btn"
            @click="handleSignInPrimary"
          >
            <ColabOneBrandIcon name="google" :size="15" />
            <span>{{ t("device.signInGoogle") }}</span>
          </button>
        </div>

        <div class="co-acct-sw-footer">
          {{ t("nav.accountSingleActiveHint") }}
        </div>
      </div>
    </template>
  </ADropdown>
</template>

<style scoped>
.co-acct-sw-anchor {
  display: inline-flex;
  align-items: center;
}

.co-acct-sw-trigger {
  height: 40px;
  padding: 0 9px 0 6px;
  border-radius: 9999px;
  border: 1px solid transparent;
  background: var(--co-track);
  color: var(--co-secondary-text);
  display: inline-flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
  flex-shrink: 0;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    color 0.16s ease,
    transform 0.12s ease;
}

:root[data-theme="dark"] .co-acct-sw-trigger {
  border-color: var(--co-border-secondary);
}

.co-acct-sw-trigger:hover,
.co-acct-sw-trigger.is-open {
  background: var(--co-hover);
  color: var(--co-text);
}

.co-acct-sw-trigger:active:not(:disabled) {
  transform: scale(0.96);
}

.co-acct-sw-trigger:disabled {
  opacity: 0.55;
  cursor: wait;
}

.co-acct-sw-trigger:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: 2px;
}

.co-acct-sw-trigger-avatar {
  position: relative;
  width: 28px;
  height: 28px;
  border-radius: 9999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  line-height: 1;
  flex-shrink: 0;
  user-select: none;
}

.co-acct-sw-trigger-avatar.is-guest {
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
}

.co-acct-sw-status-dot {
  position: absolute;
  right: -1px;
  bottom: -1px;
  width: 8px;
  height: 8px;
  border-radius: 9999px;
  background: var(--co-success);
  box-shadow: 0 0 0 2px var(--co-track);
}

.co-acct-sw-caret {
  opacity: 0.72;
  flex-shrink: 0;
  transition: transform 0.16s ease;
}

.co-acct-sw-trigger.is-open .co-acct-sw-caret {
  transform: rotate(180deg);
}

@media (max-width: 680px) {
  .co-acct-sw-trigger {
    width: 34px;
    height: 34px;
    padding: 0;
    justify-content: center;
    gap: 0;
  }

  .co-acct-sw-caret {
    display: none;
  }

  .co-acct-sw-trigger-avatar {
    width: 26px;
    height: 26px;
    font-size: 11.5px;
  }
}

@media (max-width: 420px) {
  .co-acct-sw-trigger {
    width: 30px;
    height: 30px;
  }

  .co-acct-sw-trigger-avatar {
    width: 24px;
    height: 24px;
    font-size: 11px;
  }
}
</style>

<style>
.co-acct-sw-dropdown {
  z-index: 1060;
}

.co-acct-sw-card {
  width: 326px;
  max-width: calc(100vw - 24px);
  padding: 14px;
  border-radius: 16px;
  background: var(--co-elevated);
  border: 1px solid var(--co-border);
  box-shadow: var(--co-toast-shadow);
  color: var(--co-text);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-acct-sw-hero {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 2px 2px 4px;
}

.co-acct-sw-hero-main {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.co-acct-sw-avatar-lg,
.co-acct-sw-avatar-sm {
  border-radius: 9999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-weight: 700;
  line-height: 1;
  user-select: none;
}

.co-acct-sw-avatar-lg {
  width: 42px;
  height: 42px;
  font-size: 16px;
}

.co-acct-sw-avatar-sm {
  width: 30px;
  height: 30px;
  font-size: 12.5px;
}

.co-acct-sw-trigger-avatar.is-blue,
.co-acct-sw-avatar-lg.is-blue,
.co-acct-sw-avatar-sm.is-blue {
  background: var(--co-selected);
  color: var(--co-accent);
}

.co-acct-sw-trigger-avatar.is-emerald,
.co-acct-sw-avatar-lg.is-emerald,
.co-acct-sw-avatar-sm.is-emerald {
  background: var(--co-success-bg);
  color: var(--co-success-text);
}

.co-acct-sw-trigger-avatar.is-violet,
.co-acct-sw-avatar-lg.is-violet,
.co-acct-sw-avatar-sm.is-violet {
  background: color-mix(in srgb, light-dark(#7c3aed, #a78bfa) 14%, transparent);
  color: light-dark(#6d28d9, #c4b5fd);
}

.co-acct-sw-trigger-avatar.is-amber,
.co-acct-sw-avatar-lg.is-amber,
.co-acct-sw-avatar-sm.is-amber {
  background: var(--co-warning-bg);
  color: var(--co-warning-text);
}

.co-acct-sw-trigger-avatar.is-rose,
.co-acct-sw-avatar-lg.is-rose,
.co-acct-sw-avatar-sm.is-rose {
  background: color-mix(in srgb, light-dark(#e11d48, #fb7185) 14%, transparent);
  color: light-dark(#be123c, #fda4af);
}

.co-acct-sw-trigger-avatar.is-privacy,
.co-acct-sw-avatar-lg.is-privacy,
.co-acct-sw-avatar-sm.is-privacy {
  background: var(--co-track);
  color: var(--co-muted);
}

.co-acct-sw-avatar-lg.is-guest {
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
}

.co-acct-sw-hero-info {
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-acct-sw-hero-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  min-width: 0;
}

.co-acct-sw-hero-name {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--co-text);
  line-height: 1.35;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.co-acct-sw-hero-name.is-email {
  font-weight: 500;
}

.co-acct-sw-hero-email {
  font-size: 12px;
  color: var(--co-muted);
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-acct-sw-hero-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 2px;
  font-size: 11px;
  color: var(--co-muted);
}

.co-acct-sw-active-indicator {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--co-success-text);
  font-weight: 500;
}

.co-acct-sw-active-dot {
  width: 6px;
  height: 6px;
  border-radius: 9999px;
  background: var(--co-success);
}

.co-acct-sw-drive-meta {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  color: var(--co-secondary-text);
}

.co-acct-sw-type-inline {
  margin-inline-start: 0 !important;
}

.co-acct-sw-note-pill {
  display: inline-flex;
  align-items: center;
  padding: 0 6px;
  height: 18px;
  border-radius: 5px;
  font-size: 11px;
  font-weight: 500;
  color: var(--co-secondary-text);
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-acct-sw-hero-actions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.co-acct-sw-hero-actions.is-single {
  grid-template-columns: minmax(0, 1fr);
}

.co-acct-sw-pill-btn {
  height: 32px;
  padding: 0 10px;
  border-radius: 9999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  cursor: pointer;
  transition:
    background-color 0.15s ease,
    border-color 0.15s ease;
}

.co-acct-sw-pill-btn:hover:not(:disabled) {
  background: var(--co-soft-hover);
  border-color: var(--co-input-border);
}

.co-acct-sw-pill-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.co-acct-sw-pill-btn:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: 2px;
}

.co-acct-sw-guard {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  padding: 8px 10px;
  border-radius: 10px;
  background: var(--co-warning-bg);
  border: 1px solid var(--co-warning-border);
  color: var(--co-warning-text);
  font-size: 11.5px;
  line-height: 1.45;
}

.co-acct-sw-guard-icon {
  flex-shrink: 0;
  margin-top: 1px;
}

.co-acct-sw-section {
  border-radius: 12px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  overflow: hidden;
}

.co-acct-sw-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px 6px;
  border-bottom: 1px solid var(--co-border-secondary);
}

.co-acct-sw-section-title {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--co-secondary-text);
}

.co-acct-sw-count {
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--co-muted);
}

.co-acct-sw-list {
  display: flex;
  flex-direction: column;
}

.co-acct-sw-option {
  width: 100%;
  border: none;
  background: transparent;
  padding: 9px 12px;
  display: flex;
  align-items: center;
  gap: 10px;
  text-align: left;
  color: var(--co-text);
  font-family: inherit;
  cursor: pointer;
  transition: background-color 0.14s ease;
}

.co-acct-sw-option + .co-acct-sw-option {
  border-top: 1px solid var(--co-border-secondary);
}

.co-acct-sw-option:hover:not(:disabled) {
  background: var(--co-soft-hover);
}

.co-acct-sw-option:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.co-acct-sw-option:focus-visible,
.co-acct-sw-add-btn:focus-visible,
.co-acct-sw-signin-btn:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: -2px;
}

.co-acct-sw-option-body {
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.co-acct-sw-option-top {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  min-width: 0;
}

.co-acct-sw-option-name {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
  line-height: 1.35;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.co-acct-sw-option-name.is-email {
  font-weight: 500;
}

.co-acct-sw-option-email {
  font-size: 11.5px;
  color: var(--co-muted);
  line-height: 1.35;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-acct-sw-option-cta {
  font-size: 11.5px;
  font-weight: 500;
  color: var(--co-accent);
  flex-shrink: 0;
  padding: 2px 8px;
  border-radius: 9999px;
  background: var(--co-selected);
}

.co-acct-sw-add-btn {
  width: 100%;
  border: none;
  background: transparent;
  padding: 10px 12px;
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--co-text);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.14s ease;
}

.co-acct-sw-add-btn.has-divider {
  border-top: 1px solid var(--co-border-secondary);
}

.co-acct-sw-add-btn:hover:not(:disabled) {
  background: var(--co-soft-hover);
}

.co-acct-sw-add-btn:disabled {
  opacity: 0.52;
  cursor: not-allowed;
}

.co-acct-sw-add-icon {
  width: 30px;
  height: 30px;
  border-radius: 9999px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-secondary-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.co-acct-sw-add-label {
  flex: 1 1 0;
  min-width: 0;
  line-height: 1.35;
}

.co-acct-sw-signin-btn {
  width: 100%;
  height: 38px;
  border: none;
  background: var(--co-accent);
  color: var(--co-on-accent);
  font-family: inherit;
  font-size: 13px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.co-acct-sw-signin-btn:hover:not(:disabled) {
  background: var(--co-accent-hover);
}

.co-acct-sw-signin-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.co-acct-sw-footer {
  font-size: 11px;
  line-height: 1.45;
  color: var(--co-muted);
  text-align: center;
  padding: 0 4px;
}
</style>
