<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import {
  Button as AButton,
  Input as AInput,
  Popconfirm as APopconfirm,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhCheck,
  PhCloudCheck,
  PhInfo,
  PhNotePencil,
  PhTrash,
  PhUser,
  PhUserPlus,
  PhUserSwitch,
  PhWarningCircle,
  PhX,
} from "@phosphor-icons/vue";
import ColabOneAccountTypeBadge from "./ColabOneAccountTypeBadge.vue";
import ColabOnePrivacyText from "./ColabOnePrivacyText.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import { colabOnePrivacyActive } from "./colabOnePrivacy";
import {
  colabOneAccountAvatarInitial,
  colabOneAccountAvatarTone,
  resolveColabOneSavedAccountsMax,
  validateColabOneAccountNote,
} from "./colabOneGoogleAccounts";
import { t } from "./i18n";
import {
  COLABONE_ACCOUNT_NOTE_MAX_LENGTH,
  type ColabOneSavedAccount,
} from "./types";

defineOptions({
  name: "ColabOneGoogleAccountsPanel",
});

const props = withDefaults(
  defineProps<{
    accounts: ColabOneSavedAccount[];
    maxAccounts?: number;
    runtimeStopped: boolean;
    busy: boolean;
    operationRunning: boolean;
  }>(),
  {
    maxAccounts: undefined,
  },
);

const emit = defineEmits<{
  add: [];
  switch: [accountId: string];
  remove: [accountId: string];
  saveNote: [
    payload: {
      accountId: string;
      note: string;
      done?: (saved: boolean) => void;
    },
  ];
}>();

const effectiveMax = computed(() =>
  resolveColabOneSavedAccountsMax(props.maxAccounts),
);

const isAtMax = computed(() => props.accounts.length >= effectiveMax.value);
const switchBlockedByRuntime = computed(() => !props.runtimeStopped);
const actionsLocked = computed(() => props.busy || props.operationRunning);
const canAddAccount = computed(
  () => !actionsLocked.value && !switchBlockedByRuntime.value && !isAtMax.value,
);

const addButtonTooltip = computed(() => {
  if (switchBlockedByRuntime.value) {
    return t("settings.accountsReleaseFirstHint");
  }
  if (isAtMax.value) {
    return t("settings.accountsLimitReachedHint", { max: effectiveMax.value });
  }
  return "";
});

const editingAccountId = ref<string | null>(null);
const savingNote = ref(false);
const noteDraft = ref("");
const noteError = ref("");
const noteInputRef = ref<
  { focus?: () => void } | Array<{ focus?: () => void }> | null
>(null);

watch(
  () => props.accounts.map((item) => item.id).join(","),
  () => {
    if (
      editingAccountId.value &&
      !props.accounts.some((item) => item.id === editingAccountId.value)
    ) {
      cancelEditNote();
    }
  },
);

function startEditNote(account: ColabOneSavedAccount) {
  editingAccountId.value = account.id;
  noteDraft.value = account.note || "";
  noteError.value = "";
  void nextTick(() => {
    const raw = noteInputRef.value;
    const target = Array.isArray(raw) ? raw[0] : raw;
    target?.focus?.();
  });
}

function cancelEditNote() {
  savingNote.value = false;
  editingAccountId.value = null;
  noteDraft.value = "";
  noteError.value = "";
}

function onEditNoteEscape(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  event.stopPropagation();
  event.preventDefault();
  if (props.busy || savingNote.value) return;
  cancelEditNote();
}

function submitEditNote(
  account: ColabOneSavedAccount,
  event?: KeyboardEvent,
) {
  if (event && (event.isComposing || event.keyCode === 229)) return;
  if (props.busy || savingNote.value) return;
  const checked = validateColabOneAccountNote(noteDraft.value);
  if (!checked.valid) {
    noteError.value =
      checked.reason === "too_long"
        ? t("settings.accountNoteTooLong", {
            max: COLABONE_ACCOUNT_NOTE_MAX_LENGTH,
          })
        : t("settings.accountNoteInvalid");
    return;
  }
  noteError.value = "";
  if (checked.value === String(account.note || "").trim()) {
    editingAccountId.value = null;
    return;
  }
  const targetAccountId = account.id;
  savingNote.value = true;
  emit("saveNote", {
    accountId: targetAccountId,
    note: checked.value,
    done: (saved: boolean) => {
      savingNote.value = false;
      if (saved && editingAccountId.value === targetAccountId) {
        editingAccountId.value = null;
        noteDraft.value = "";
        noteError.value = "";
      }
    },
  });
}

function removeConfirmTitle(account: ColabOneSavedAccount): string {
  return account.active
    ? t("settings.accountRemoveActiveConfirm")
    : t("settings.accountRemoveConfirm");
}

function canSwitchTo(account: ColabOneSavedAccount): boolean {
  return !account.active && !actionsLocked.value && !switchBlockedByRuntime.value;
}

function canRemove(account: ColabOneSavedAccount): boolean {
  if (actionsLocked.value) return false;
  if (account.active && switchBlockedByRuntime.value) return false;
  return true;
}

function removeButtonTooltip(account: ColabOneSavedAccount): string {
  if (account.active && switchBlockedByRuntime.value) {
    return t("settings.accountRemoveActiveReleaseHint");
  }
  return t("settings.accountRemoveAction");
}
</script>

<template>
  <div
    class="co-accounts-panel"
    data-testid="saved-accounts-panel"
  >
    <div class="co-accounts-head">
      <div class="co-accounts-head-title">
        <span class="co-accounts-heading">{{
          t("settings.savedAccountsTitle")
        }}</span>
        <span
          v-if="accounts.length > 0"
          class="co-accounts-count"
          data-testid="saved-accounts-count"
        >
          {{ accounts.length }} / {{ effectiveMax }}
        </span>
      </div>

      <ColabOneTooltip :title="addButtonTooltip">
        <span class="co-accounts-btn-wrap">
          <AButton
            size="small"
            :disabled="!canAddAccount"
            data-testid="add-google-account-btn"
            @click="emit('add')"
          >
            <template #icon>
              <PhUserPlus :size="14" />
            </template>
            {{ t("settings.addGoogleAccount") }}
          </AButton>
        </span>
      </ColabOneTooltip>
    </div>

    <div
      v-if="accounts.length > 0"
      class="co-accounts-list"
      role="list"
    >
      <div
        v-for="item in accounts"
        :key="item.id"
        class="co-account-row"
        :class="{ 'is-active': item.active }"
        role="listitem"
        data-testid="saved-account-item"
        :data-account-id="item.id"
        :data-active="item.active ? 'true' : 'false'"
      >
        <div
          class="co-account-avatar"
          :class="[`is-${colabOneAccountAvatarTone(item)}`, { 'is-privacy': colabOnePrivacyActive }]"
          aria-hidden="true"
        >
          <PhUser
            v-if="colabOnePrivacyActive"
            :size="15"
          />
          <span v-else>{{ colabOneAccountAvatarInitial(item) }}</span>
        </div>

        <div class="co-account-body">
          <div class="co-account-primary">
            <span
              v-if="item.name"
              class="co-account-name"
            >
              <ColabOnePrivacyText
                :text="item.name"
                kind="name"
              />
            </span>
            <span
              v-else
              class="co-account-name is-email-primary"
            >
              <ColabOnePrivacyText
                :text="item.email"
                kind="email"
              />
            </span>

            <ATag
              v-if="item.active"
              color="success"
              class="co-account-pill"
              data-testid="saved-account-active-tag"
            >
              {{ t("settings.accountCurrentTag") }}
            </ATag>

            <ColabOneAccountTypeBadge
              v-if="item.account_type"
              :account-type="item.account_type"
              class="co-account-type-inline"
            />

            <span
              v-if="item.note"
              class="co-account-note-tag"
              data-testid="saved-account-note-tag"
            >
              {{ item.note }}
            </span>
          </div>

          <div class="co-account-secondary">
            <span
              v-if="item.name && item.email"
              class="co-account-email"
            >
              <ColabOnePrivacyText
                :text="item.email"
                kind="email"
              />
            </span>

            <span
              v-if="item.drive_headless"
              class="co-account-meta is-ok"
            >
              <PhCloudCheck :size="12" />
              <span>{{ t("settings.accountDriveReadyMeta") }}</span>
            </span>
            <span
              v-else-if="!item.persistent_login"
              class="co-account-meta is-warn"
            >
              <PhWarningCircle :size="12" />
              <span>{{ t("settings.accountNeedsReauthMeta") }}</span>
            </span>
          </div>

          <div
            v-if="editingAccountId === item.id"
            class="co-account-note-editor"
            data-testid="saved-account-note-editor"
          >
            <AInput
              ref="noteInputRef"
              v-model:value="noteDraft"
              size="small"
              :disabled="busy || savingNote"
              :maxlength="COLABONE_ACCOUNT_NOTE_MAX_LENGTH"
              :placeholder="t('settings.accountNotePlaceholder')"
              :aria-label="t('settings.accountNoteAria')"
              class="co-account-note-input"
              data-testid="saved-account-note-input"
              @press-enter="submitEditNote(item, $event)"
              @keydown.esc="onEditNoteEscape($event)"
            />
            <AButton
              type="primary"
              size="small"
              :loading="savingNote"
              :disabled="busy || savingNote"
              data-testid="saved-account-note-save"
              @click="submitEditNote(item)"
            >
              <template #icon>
                <PhCheck :size="13" />
              </template>
              {{ t("common.save") }}
            </AButton>
            <AButton
              size="small"
              :disabled="busy || savingNote"
              data-testid="saved-account-note-cancel"
              @click="cancelEditNote"
            >
              <template #icon>
                <PhX :size="13" />
              </template>
              {{ t("common.cancel") }}
            </AButton>
            <span
              v-if="noteError"
              class="co-account-note-error"
              role="alert"
            >
              {{ noteError }}
            </span>
          </div>
        </div>

        <div class="co-account-actions">
          <ColabOneTooltip :title="t('settings.accountEditNoteTooltip')">
            <AButton
              size="small"
              type="text"
              class="co-account-icon-btn"
              :disabled="busy"
              :aria-label="t('settings.accountEditNoteTooltip')"
              data-testid="saved-account-note-btn"
              @click="
                editingAccountId === item.id
                  ? cancelEditNote()
                  : startEditNote(item)
              "
            >
              <template #icon>
                <PhNotePencil :size="14" />
              </template>
            </AButton>
          </ColabOneTooltip>

          <ColabOneTooltip
            v-if="!item.active"
            :title="
              switchBlockedByRuntime
                ? t('settings.accountsReleaseFirstHint')
                : ''
            "
          >
            <span class="co-accounts-btn-wrap">
              <AButton
                size="small"
                :disabled="!canSwitchTo(item)"
                data-testid="saved-account-switch-btn"
                @click="emit('switch', item.id)"
              >
                <template #icon>
                  <PhUserSwitch :size="14" />
                </template>
                {{ t("settings.accountSwitchAction") }}
              </AButton>
            </span>
          </ColabOneTooltip>

          <APopconfirm
            v-if="canRemove(item)"
            :title="removeConfirmTitle(item)"
            :ok-text="t('settings.accountRemoveAction')"
            :cancel-text="t('common.cancel')"
            ok-type="danger"
            placement="topRight"
            @confirm="emit('remove', item.id)"
          >
            <ColabOneTooltip :title="t('settings.accountRemoveAction')">
              <AButton
                size="small"
                type="text"
                danger
                class="co-account-icon-btn"
                :aria-label="t('settings.accountRemoveAction')"
                data-testid="saved-account-remove-btn"
              >
                <template #icon>
                  <PhTrash :size="14" />
                </template>
              </AButton>
            </ColabOneTooltip>
          </APopconfirm>
          <ColabOneTooltip
            v-else
            :title="removeButtonTooltip(item)"
          >
            <span class="co-accounts-btn-wrap">
              <AButton
                size="small"
                type="text"
                danger
                disabled
                class="co-account-icon-btn"
                :aria-label="t('settings.accountRemoveAction')"
                data-testid="saved-account-remove-btn"
              >
                <template #icon>
                  <PhTrash :size="14" />
                </template>
              </AButton>
            </span>
          </ColabOneTooltip>
        </div>
      </div>
    </div>

    <div class="co-accounts-compliance">
      <PhInfo
        :size="13"
        class="co-accounts-compliance-icon"
      />
      <span>{{ t("settings.accountsComplianceNotice") }}</span>
    </div>
  </div>
</template>

<style scoped>
.co-accounts-panel {
  margin-top: 2px;
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-subtle);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-accounts-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.co-accounts-head-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.co-accounts-heading {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-secondary-text);
}

.co-accounts-count {
  display: inline-flex;
  align-items: center;
  padding: 0 7px;
  height: 18px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--co-muted);
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
}

.co-accounts-btn-wrap {
  display: inline-flex;
}

.co-accounts-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-account-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.co-account-row.is-active {
  border-color: color-mix(in srgb, var(--co-success-text) 38%, var(--co-border-secondary));
  background: color-mix(in srgb, var(--co-success-bg) 35%, var(--co-surface));
}

.co-account-avatar {
  width: 30px;
  height: 30px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 1px;
  font-size: 12.5px;
  font-weight: 700;
  line-height: 1;
  user-select: none;
}

.co-account-avatar.is-blue {
  background: var(--co-selected);
  color: var(--co-accent);
}

.co-account-avatar.is-emerald {
  background: var(--co-success-bg);
  color: var(--co-success-text);
}

.co-account-avatar.is-violet {
  background: color-mix(in srgb, light-dark(#7c3aed, #a78bfa) 14%, transparent);
  color: light-dark(#6d28d9, #c4b5fd);
}

.co-account-avatar.is-amber {
  background: var(--co-warning-bg);
  color: var(--co-warning-text);
}

.co-account-avatar.is-rose {
  background: color-mix(in srgb, light-dark(#e11d48, #fb7185) 14%, transparent);
  color: light-dark(#be123c, #fda4af);
}

.co-account-avatar.is-privacy {
  background: var(--co-track);
  color: var(--co-muted);
}

.co-account-body {
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.co-account-primary {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.co-account-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
  line-height: 1.35;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
}

.co-account-name.is-email-primary {
  font-weight: 500;
}

.co-account-pill {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 18px;
  padding: 0 6px;
}

.co-account-type-inline {
  margin-inline-start: 0 !important;
}

.co-account-note-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: 5px;
  font-size: 11px;
  font-weight: 500;
  line-height: 18px;
  color: var(--co-secondary-text);
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-account-secondary {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  font-size: 12px;
  line-height: 1.45;
  color: var(--co-muted);
}

.co-account-email {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-account-meta {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11.5px;
}

.co-account-meta.is-ok {
  color: var(--co-success-text);
}

.co-account-meta.is-warn {
  color: var(--co-warning-text);
}

.co-account-note-editor {
  margin-top: 6px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.co-account-note-input {
  width: 210px;
  max-width: 100%;
}

.co-account-note-error {
  width: 100%;
  font-size: 11.5px;
  color: var(--co-danger-text, #ef4444);
}

.co-account-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.co-account-icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.co-accounts-compliance {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--co-muted);
}

.co-accounts-compliance-icon {
  flex-shrink: 0;
  margin-top: 2px;
  opacity: 0.85;
}

@media (max-width: 600px) {
  .co-account-row {
    flex-wrap: wrap;
  }

  .co-account-actions {
    width: 100%;
    justify-content: flex-end;
    padding-top: 4px;
    border-top: 1px dashed var(--co-border-secondary);
  }
}
</style>
