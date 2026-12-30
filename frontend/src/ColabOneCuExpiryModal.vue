<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Input as AInput,
  InputNumber as AInputNumber,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Progress as AProgress,
  Select as ASelect,
  SelectOption as ASelectOption,
  Switch as ASwitch,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhCalendarCheck,
  PhCheck,
  PhClockCountdown,
  PhCoins,
  PhInfo,
  PhPlus,
  PhSlidersHorizontal,
  PhTrash,
  PhWarningCircle,
} from "@phosphor-icons/vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import ColabOneAccountTypeBadge from "./ColabOneAccountTypeBadge.vue";
import ColabOneDatePicker from "./ColabOneDatePicker.vue";
import { resolveColabOneCuPlanBrand } from "./colabOneBrandIcons";
import ColabOnePrivacyText from "./ColabOnePrivacyText.vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import { colabOneCommand } from "./api";
import {
  COLABONE_CU_DEFAULT_VALIDITY_DAYS,
  COLABONE_CU_PLAN_PRESETS,
  colabOneCuExpiryTimezonePayload,
  colabOneCuLotRemainingPercent,
  formatColabOneCuCompactAmount,
  formatColabOneCuDaysLeft,
  formatColabOneCuDaysUntil,
  formatColabOneCuGrantSourceLabel,
  formatColabOneTodayLocalDate,
  getColabOneCuPlanPresetCu,
  normalizeColabOneCuUrgency,
} from "./colabOneCuExpiry";
import { t, tb } from "./i18n";
import type {
  ColabOneCuExpirySummary,
  ColabOneCuPlanPreset,
  ColabOneSnapshot,
} from "./types";

const props = defineProps<{
  open: boolean;
  account: ColabOneSnapshot["account"];
  setupColab: boolean;
}>();

const emit = defineEmits<{
  "update:open": [value: boolean];
  updated: [summary: ColabOneCuExpirySummary];
  toast: [payload: { text: string; kind: "success" | "error" }];
}>();

function notifyToast(text: string, kind: "success" | "error") {
  emit("toast", { text, kind });
}

function formatBackendErr(err: unknown, fallback: string): string {
  const raw =
    err instanceof Error
      ? err.message
      : typeof err === "string"
        ? err
        : "";
  const cleaned = raw.trim();
  return cleaned ? tb(cleaned) : fallback;
}

const savingPlan = ref(false);
const clearingPlan = ref(false);
const addingLot = ref(false);
const mutatingLotId = ref("");
const isAnyMutating = computed(
  () =>
    savingPlan.value ||
    clearingPlan.value ||
    addingLot.value ||
    Boolean(mutatingLotId.value),
);
const showAddLotForm = ref(false);
const showExhaustedLots = ref(true);

const planPreset = ref<ColabOneCuPlanPreset>("ultra_20x");
const planMonthlyCu = ref<number | undefined>(2000);
const planStartDate = ref<string>(formatColabOneTodayLocalDate());
const planAutoRenew = ref<boolean>(true);

const manualGrantDate = ref<string>(formatColabOneTodayLocalDate());
const manualAmount = ref<number | undefined>(500);
const manualNote = ref<string>("");

const expiry = computed<ColabOneCuExpirySummary | null>(
  () => props.account.cu_expiry ?? null,
);

const activeLots = computed(() =>
  (expiry.value?.lots ?? []).filter((lot) => !lot.exhausted),
);

const exhaustedLots = computed(() =>
  (expiry.value?.lots ?? []).filter((lot) => lot.exhausted),
);

const pendingLots = computed(() => expiry.value?.pending_lots ?? []);

const hasConfiguredPlan = computed(() => {
  const p = expiry.value?.plan;
  return Boolean(p && p.preset && p.preset !== "none" && p.monthly_cu > 0);
});

const presetOptions = computed(() =>
  COLABONE_CU_PLAN_PRESETS.map((item) => ({
    value: item.value,
    label: t(item.labelKey),
  })),
);

const isCustomPreset = computed(() => planPreset.value === "custom");
const isNonePreset = computed(() => planPreset.value === "none");

const currentBalanceText = computed(() => {
  const bal = props.account.balance ?? expiry.value?.current_balance;
  if (typeof bal === "number" && Number.isFinite(bal)) {
    return `${bal.toFixed(2)} CU`;
  }
  return "--";
});

const nextExpiringUrgency = computed(() =>
  normalizeColabOneCuUrgency(expiry.value?.urgency),
);

const canSavePlan = computed(() => {
  if (!props.setupColab || isAnyMutating.value) return false;
  if (isNonePreset.value) return true;
  if (!planStartDate.value) return false;
  return (
    typeof planMonthlyCu.value === "number" &&
    Number.isFinite(planMonthlyCu.value) &&
    planMonthlyCu.value > 0
  );
});

const canAddManualLot = computed(() => {
  if (!props.setupColab || isAnyMutating.value) return false;
  return (
    Boolean(manualGrantDate.value) &&
    typeof manualAmount.value === "number" &&
    Number.isFinite(manualAmount.value) &&
    manualAmount.value > 0
  );
});

function syncFormFromSummary(summary: ColabOneCuExpirySummary | null) {
  const plan = summary?.plan;
  if (plan && plan.preset) {
    const matched = COLABONE_CU_PLAN_PRESETS.find(
      (item) => item.value === plan.preset,
    );
    planPreset.value = matched ? matched.value : "custom";
    planMonthlyCu.value =
      plan.monthly_cu > 0
        ? plan.monthly_cu
        : (getColabOneCuPlanPresetCu(planPreset.value) ?? 0);
    planStartDate.value = plan.start_date || formatColabOneTodayLocalDate();
    planAutoRenew.value = Boolean(plan.auto_renew);
  } else {
    planPreset.value = "ultra_20x";
    planMonthlyCu.value = 2000;
    planStartDate.value = formatColabOneTodayLocalDate();
    planAutoRenew.value = true;
  }
  manualGrantDate.value = formatColabOneTodayLocalDate();
  manualAmount.value = 500;
  manualNote.value = "";
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      syncFormFromSummary(expiry.value);
      showAddLotForm.value =
        isNonePreset.value ||
        Boolean(expiry.value && expiry.value.unattributed_cu > 0.01);
    }
  },
  { immediate: true },
);

watch(
  () => props.account.email,
  () => {
    if (props.open) {
      syncFormFromSummary(expiry.value);
      showAddLotForm.value = false;
    }
  },
);

function onPresetChange(val: unknown) {
  const next = String(val || "ultra_20x") as ColabOneCuPlanPreset;
  planPreset.value = next;
  const presetCu = getColabOneCuPlanPresetCu(next);
  if (presetCu !== null) {
    planMonthlyCu.value = presetCu;
  } else if (!planMonthlyCu.value || planMonthlyCu.value <= 0) {
    planMonthlyCu.value = 500;
  }
  if (next === "none") {
    planAutoRenew.value = false;
    showAddLotForm.value = true;
  } else if (!planStartDate.value) {
    planStartDate.value = formatColabOneTodayLocalDate();
  }
}

function progressStrokeColor(urgency: string): string {
  if (urgency === "critical") return "var(--co-danger)";
  if (urgency === "warning") return "var(--co-warning)";
  return "var(--co-accent)";
}

async function savePlan() {
  if (!canSavePlan.value) return;
  savingPlan.value = true;
  try {
    const tz = colabOneCuExpiryTimezonePayload();
    const res = await colabOneCommand("billing.expiry.plan.save", {
      preset: planPreset.value,
      monthly_cu: isNonePreset.value ? 0 : Number(planMonthlyCu.value || 0),
      start_date: isNonePreset.value ? "" : planStartDate.value,
      auto_renew: isNonePreset.value ? false : planAutoRenew.value,
      validity_days: COLABONE_CU_DEFAULT_VALIDITY_DAYS,
      ...tz,
    });
    const nextSummary = (res?.cu_expiry ?? null) as ColabOneCuExpirySummary | null;
    if (nextSummary) {
      emit("updated", nextSummary);
    }
    notifyToast(t("cuExpiry.toastPlanSaved"), "success");
  } catch (err) {
    notifyToast(
      formatBackendErr(err, t("cuExpiry.toastSaveFailed")),
      "error",
    );
  } finally {
    savingPlan.value = false;
  }
}

async function clearPlan() {
  if (!props.setupColab || isAnyMutating.value) return;
  clearingPlan.value = true;
  try {
    const tz = colabOneCuExpiryTimezonePayload();
    const res = await colabOneCommand("billing.expiry.plan.clear", {
      clear_lots: false,
      ...tz,
    });
    const nextSummary = (res?.cu_expiry ?? null) as ColabOneCuExpirySummary | null;
    if (nextSummary) {
      emit("updated", nextSummary);
      syncFormFromSummary(nextSummary);
      showAddLotForm.value = false;
    }
    notifyToast(t("cuExpiry.toastPlanCleared"), "success");
  } catch (err) {
    notifyToast(
      formatBackendErr(err, t("cuExpiry.toastSaveFailed")),
      "error",
    );
  } finally {
    clearingPlan.value = false;
  }
}

async function addManualLot() {
  if (!canAddManualLot.value) return;
  addingLot.value = true;
  try {
    const tz = colabOneCuExpiryTimezonePayload();
    const res = await colabOneCommand("billing.expiry.lot.add", {
      grant_date: manualGrantDate.value,
      amount: Number(manualAmount.value || 0),
      validity_days: COLABONE_CU_DEFAULT_VALIDITY_DAYS,
      note: manualNote.value.trim(),
      ...tz,
    });
    const nextSummary = (res?.cu_expiry ?? null) as ColabOneCuExpirySummary | null;
    if (nextSummary) {
      emit("updated", nextSummary);
    }
    manualNote.value = "";
    notifyToast(t("cuExpiry.toastLotAdded"), "success");
  } catch (err) {
    notifyToast(
      formatBackendErr(err, t("cuExpiry.toastSaveFailed")),
      "error",
    );
  } finally {
    addingLot.value = false;
  }
}

async function confirmPendingLot(lotId: string) {
  if (!lotId || isAnyMutating.value) return;
  mutatingLotId.value = lotId;
  try {
    const tz = colabOneCuExpiryTimezonePayload();
    const res = await colabOneCommand("billing.expiry.lot.confirm", {
      lot_id: lotId,
      ...tz,
    });
    const nextSummary = (res?.cu_expiry ?? null) as ColabOneCuExpirySummary | null;
    if (nextSummary) {
      emit("updated", nextSummary);
    }
    notifyToast(t("cuExpiry.toastLotConfirmed"), "success");
  } catch (err) {
    notifyToast(
      formatBackendErr(err, t("cuExpiry.toastSaveFailed")),
      "error",
    );
  } finally {
    mutatingLotId.value = "";
  }
}

async function deleteLot(lotId: string) {
  if (!lotId || isAnyMutating.value) return;
  mutatingLotId.value = lotId;
  try {
    const tz = colabOneCuExpiryTimezonePayload();
    const res = await colabOneCommand("billing.expiry.lot.delete", {
      lot_id: lotId,
      ...tz,
    });
    const nextSummary = (res?.cu_expiry ?? null) as ColabOneCuExpirySummary | null;
    if (nextSummary) {
      emit("updated", nextSummary);
    }
    notifyToast(t("cuExpiry.toastLotDeleted"), "success");
  } catch (err) {
    notifyToast(
      formatBackendErr(err, t("cuExpiry.toastSaveFailed")),
      "error",
    );
  } finally {
    mutatingLotId.value = "";
  }
}

function closeModal() {
  if (isAnyMutating.value) return;
  emit("update:open", false);
}
</script>

<template>
  <AModal
    :open="open"
    :width="680"
    :footer="null"
    :closable="!isAnyMutating"
    :mask-closable="!isAnyMutating"
    :keyboard="!isAnyMutating"
    centered
    destroy-on-close
    wrap-class-name="co-cu-expiry-modal-wrap"
    @update:open="(v: boolean) => { if (!v && isAnyMutating) return; emit('update:open', v); }"
    @cancel="closeModal"
  >
    <template #title>
      <div class="co-ce-modal-title">
        <span class="co-ce-modal-title-icon" aria-hidden="true">
          <PhCalendarCheck :size="17" weight="duotone" />
        </span>
        <div class="co-ce-modal-title-copy">
          <span class="co-ce-modal-heading">{{ t("cuExpiry.modalTitle") }}</span>
          <small v-if="account.email" class="co-ce-modal-email">
            <ColabOnePrivacyText :text="account.email" kind="email" />
            <ColabOneAccountTypeBadge v-if="setupColab" :account-type="account.account_type" />
          </small>
        </div>
      </div>
    </template>

    <div class="co-ce-body">
      <!-- Live 3-Metric Overview Strip -->
      <div class="co-ce-overview">
        <div class="co-ce-kpi">
          <span class="co-ce-kpi-label">
            <PhCoins :size="13" aria-hidden="true" />
            <span>{{ t("cuExpiry.kpiRealBalance") }}</span>
          </span>
          <strong class="co-ce-kpi-value co-ce-mono">{{
            currentBalanceText
          }}</strong>
          <small class="co-ce-kpi-sub">{{ t("cuExpiry.kpiRealBalanceSub") }}</small>
        </div>

        <div
          class="co-ce-kpi"
          :class="[`is-${nextExpiringUrgency}`]"
        >
          <span class="co-ce-kpi-label">
            <PhClockCountdown :size="13" aria-hidden="true" />
            <span>{{ t("cuExpiry.kpiNextExpiring") }}</span>
          </span>
          <template v-if="expiry?.next_expiring">
            <strong class="co-ce-kpi-value co-ce-mono">{{
              expiry.next_expiring.expires_date
            }}</strong>
            <small class="co-ce-kpi-sub">
              {{ formatColabOneCuDaysLeft(expiry.next_expiring.days_left) }} ·
              {{ expiry.next_expiring.remaining_cu.toFixed(2) }} CU
            </small>
          </template>
          <template v-else>
            <strong class="co-ce-kpi-value is-muted">--</strong>
            <small class="co-ce-kpi-sub">{{
              t("cuExpiry.kpiNextExpiringEmpty")
            }}</small>
          </template>
        </div>

        <div class="co-ce-kpi">
          <span class="co-ce-kpi-label">
            <PhCalendarCheck :size="13" aria-hidden="true" />
            <span>{{ t("cuExpiry.kpiNextGrant") }}</span>
          </span>
          <template v-if="expiry?.next_grant">
            <strong class="co-ce-kpi-value co-ce-mono">{{
              expiry.next_grant.date
            }}</strong>
            <small class="co-ce-kpi-sub">
              +{{ formatColabOneCuCompactAmount(expiry.next_grant.amount) }} CU ·
              {{ formatColabOneCuDaysUntil(expiry.next_grant.days_until) }}
            </small>
          </template>
          <template v-else>
            <strong class="co-ce-kpi-value is-muted">--</strong>
            <small class="co-ce-kpi-sub">{{
              t("cuExpiry.kpiNextGrantDisabled")
            }}</small>
          </template>
        </div>
      </div>

      <!-- Pending Verification Alert Banner -->
      <div
        v-if="pendingLots.length > 0"
        class="co-ce-pending-box"
        role="status"
      >
        <div class="co-ce-pending-head">
          <PhWarningCircle :size="16" weight="fill" aria-hidden="true" />
          <span>{{ t("cuExpiry.pendingTitle") }}</span>
        </div>
        <p class="co-ce-pending-desc">{{ t("cuExpiry.pendingDesc") }}</p>
        <div class="co-ce-pending-list">
          <div
            v-for="lot in pendingLots"
            :key="lot.id"
            class="co-ce-pending-row"
          >
            <div class="co-ce-pending-info">
              <span class="co-ce-mono co-ce-pending-date">{{
                lot.cycle_date || lot.grant_date
              }}</span>
              <ATag :bordered="false" class="co-ce-pending-amt-tag">
                +{{ formatColabOneCuCompactAmount(lot.amount) }} CU
              </ATag>
            </div>
            <div class="co-ce-pending-actions">
              <AButton
                size="small"
                type="primary"
                :loading="mutatingLotId === lot.id"
                :disabled="isAnyMutating"
                @click="confirmPendingLot(lot.id)"
              >
                <template #icon><PhCheck :size="12" weight="bold" /></template>
                {{ t("cuExpiry.pendingConfirmBtn") }}
              </AButton>
              <AButton
                size="small"
                :loading="mutatingLotId === lot.id"
                :disabled="isAnyMutating"
                @click="deleteLot(lot.id)"
              >
                {{ t("cuExpiry.pendingDismissBtn") }}
              </AButton>
            </div>
          </div>
        </div>
      </div>

      <!-- Section 1: Subscription Plan Settings -->
      <section class="co-ce-section">
        <div class="co-ce-section-head">
          <div class="co-ce-section-title">
            <PhSlidersHorizontal :size="15" weight="duotone" aria-hidden="true" />
            <span>{{ t("cuExpiry.planSectionTitle") }}</span>
          </div>
          <APopconfirm
            v-if="hasConfiguredPlan"
            placement="topRight"
            :title="t('cuExpiry.clearPlanConfirm')"
            :ok-text="t('cuExpiry.clearPlanBtn')"
            :cancel-text="t('common.cancel')"
            :disabled="isAnyMutating"
            @confirm="clearPlan"
          >
            <AButton
              size="small"
              type="text"
              danger
              :loading="clearingPlan"
              :disabled="isAnyMutating"
            >
              {{ t("cuExpiry.clearPlanBtn") }}
            </AButton>
          </APopconfirm>
        </div>

        <p class="co-ce-membership-note">{{ t("cuExpiry.planMembershipNote") }}</p>

        <div class="co-ce-form-grid">
          <div class="co-ce-field">
            <span class="co-ce-field-label">{{ t("cuExpiry.planPresetLabel") }}</span>
            <ASelect
              :value="planPreset"
              class="co-ce-select"
              :disabled="!setupColab || isAnyMutating"
              @change="onPresetChange"
            >
              <ASelectOption
                v-for="opt in presetOptions"
                :key="opt.value"
                :value="opt.value"
                :title="opt.label"
              >
                <span class="co-brand-inline-opt">
                  <ColabOneBrandIcon
                    v-if="resolveColabOneCuPlanBrand(opt.value)"
                    :name="resolveColabOneCuPlanBrand(opt.value)!"
                    :size="13"
                  />
                  <span>{{ opt.label }}</span>
                </span>
              </ASelectOption>
            </ASelect>
          </div>

          <label v-if="!isNonePreset" class="co-ce-field">
            <span class="co-ce-field-label">{{
              t("cuExpiry.planMonthlyCuLabel")
            }}</span>
            <AInputNumber
              v-model:value="planMonthlyCu"
              :min="1"
              :max="1000000"
              :step="100"
              :disabled="!setupColab || isAnyMutating || !isCustomPreset"
              class="co-ce-number-input"
              addon-after="CU"
            />
          </label>

          <div v-if="!isNonePreset" class="co-ce-field">
            <label for="co-ce-plan-start-date" class="co-ce-field-label">{{
              t("cuExpiry.planStartDateLabel")
            }}</label>
            <ColabOneDatePicker
              id="co-ce-plan-start-date"
              v-model:value="planStartDate"
              :disable-future="true"
              :disabled="!setupColab || isAnyMutating"
            />
          </div>

          <div v-if="!isNonePreset" class="co-ce-field co-ce-switch-field">
            <span class="co-ce-field-label">{{
              t("cuExpiry.planAutoRenewLabel")
            }}</span>
            <div class="co-ce-switch-row">
              <ASwitch
                v-model:checked="planAutoRenew"
                size="small"
                :disabled="!setupColab || isAnyMutating"
              />
              <span class="co-ce-switch-hint">{{
                planAutoRenew
                  ? t("cuExpiry.planAutoRenewOnHint")
                  : t("cuExpiry.planAutoRenewOffHint")
              }}</span>
            </div>
          </div>
        </div>

        <div class="co-ce-plan-actions">
          <span class="co-ce-rule-note">{{ t("cuExpiry.planValidityNote") }}</span>
          <AButton
            type="primary"
            size="small"
            :loading="savingPlan"
            :disabled="!canSavePlan"
            @click="savePlan"
          >
            {{ t("cuExpiry.savePlanBtn") }}
          </AButton>
        </div>
      </section>

      <!-- Section 2: Active & Exhausted Lots Breakdown -->
      <section class="co-ce-section">
        <div class="co-ce-section-head">
          <div class="co-ce-section-title">
            <PhClockCountdown :size="15" weight="duotone" aria-hidden="true" />
            <span>{{ t("cuExpiry.lotsSectionTitle") }}</span>
            <ATag v-if="activeLots.length > 0" :bordered="false" class="co-ce-count-tag">
              {{ t("cuExpiry.activeBatchCount", { count: activeLots.length }) }}
            </ATag>
          </div>
          <AButton
            size="small"
            :type="showAddLotForm ? 'default' : 'dashed'"
            @click="showAddLotForm = !showAddLotForm"
          >
            <template #icon><PhPlus :size="13" weight="bold" /></template>
            {{ t("cuExpiry.addTopupToggleBtn") }}
          </AButton>
        </div>

        <!-- Collapsible Manual One-off Top-up Form -->
        <div v-if="showAddLotForm" class="co-ce-add-lot-card">
          <div class="co-ce-add-lot-grid">
            <div class="co-ce-field">
              <label for="co-ce-manual-grant-date" class="co-ce-field-label">{{
                t("cuExpiry.manualDateLabel")
              }}</label>
              <ColabOneDatePicker
                id="co-ce-manual-grant-date"
                v-model:value="manualGrantDate"
                :disable-future="true"
                :disabled="!setupColab || isAnyMutating"
              />
            </div>

            <label class="co-ce-field">
              <span class="co-ce-field-label">{{
                t("cuExpiry.manualAmountLabel")
              }}</span>
              <div class="co-ce-amount-with-chips">
                <AInputNumber
                  v-model:value="manualAmount"
                  :min="1"
                  :max="1000000"
                  :step="50"
                  class="co-ce-number-input"
                  :disabled="!setupColab || isAnyMutating"
                  addon-after="CU"
                />
                <div class="co-ce-quick-chips">
                  <button
                    type="button"
                    class="co-ce-quick-chip"
                    :disabled="!setupColab || isAnyMutating"
                    @click="manualAmount = 100"
                  >
                    +100
                  </button>
                  <button
                    type="button"
                    class="co-ce-quick-chip"
                    :disabled="!setupColab || isAnyMutating"
                    @click="manualAmount = 500"
                  >
                    +500
                  </button>
                </div>
              </div>
            </label>

            <label class="co-ce-field co-ce-field-full">
              <span class="co-ce-field-label">{{
                t("cuExpiry.manualNoteLabel")
              }}</span>
              <AInput
                v-model:value="manualNote"
                :maxlength="120"
                :placeholder="t('cuExpiry.manualNotePlaceholder')"
                :disabled="!setupColab || isAnyMutating"
              />
            </label>
          </div>
          <div class="co-ce-add-lot-actions">
            <AButton
              size="small"
              :disabled="isAnyMutating"
              @click="showAddLotForm = false"
            >
              {{ t("common.cancel") }}
            </AButton>
            <AButton
              type="primary"
              size="small"
              :loading="addingLot"
              :disabled="!canAddManualLot"
              @click="addManualLot"
            >
              {{ t("cuExpiry.addTopupSubmitBtn") }}
            </AButton>
          </div>
        </div>

        <!-- Unattributed Surplus Hint -->
        <AAlert
          v-if="expiry && expiry.unattributed_cu > 0.01"
          type="info"
          show-icon
          class="co-ce-unattributed-alert"
          :message="
            t('cuExpiry.unattributedAlert', {
              cu: expiry.unattributed_cu.toFixed(2),
            })
          "
        />

        <!-- Active Lots List -->
        <div v-if="activeLots.length > 0" class="co-ce-lot-list">
          <div
            v-for="lot in activeLots"
            :key="lot.id"
            class="co-ce-lot-row"
            :class="[`is-${normalizeColabOneCuUrgency(lot.urgency)}`]"
          >
            <div class="co-ce-lot-top">
              <div class="co-ce-lot-meta">
                <span class="co-ce-lot-grant co-ce-mono">
                  {{ t("cuExpiry.lotGrantedOn", { date: lot.grant_date }) }}
                </span>
                <ATag
                  :bordered="false"
                  class="co-ce-source-tag"
                  :class="`is-${lot.source}`"
                >
                  {{ formatColabOneCuGrantSourceLabel(lot.source) }}
                </ATag>
                <span v-if="lot.note" class="co-ce-lot-note" :title="lot.note">
                  {{ lot.note }}
                </span>
              </div>

              <div class="co-ce-lot-right">
                <span
                  class="co-ce-days-pill"
                  :class="`is-${normalizeColabOneCuUrgency(lot.urgency)}`"
                >
                  {{ lot.expires_date }} · {{ formatColabOneCuDaysLeft(lot.days_left) }}
                </span>
                <APopconfirm
                  placement="topRight"
                  :title="t('cuExpiry.deleteLotTooltip')"
                  :ok-text="t('common.delete')"
                  :cancel-text="t('common.cancel')"
                  :ok-button-props="{ danger: true }"
                  :disabled="isAnyMutating"
                  @confirm="deleteLot(lot.id)"
                >
                  <ColabOneTooltip :title="t('cuExpiry.deleteLotTooltip')" placement="top">
                    <AButton
                      size="small"
                      type="text"
                      class="co-ce-del-btn"
                      :loading="mutatingLotId === lot.id"
                      :disabled="isAnyMutating"
                      :aria-label="t('cuExpiry.deleteLotTooltip')"
                    >
                      <template #icon><PhTrash :size="13" /></template>
                    </AButton>
                  </ColabOneTooltip>
                </APopconfirm>
              </div>
            </div>

            <div class="co-ce-lot-progress-row">
              <AProgress
                :percent="colabOneCuLotRemainingPercent(lot)"
                :show-info="false"
                :stroke-width="6"
                :stroke-color="progressStrokeColor(lot.urgency)"
                trail-color="var(--co-track)"
                class="co-ce-lot-bar"
              />
              <span class="co-ce-lot-nums co-ce-mono">
                <strong>{{
                  expiry?.current_balance != null
                    ? lot.remaining_cu.toFixed(2)
                    : "--"
                }}</strong>
                <span> / {{ formatColabOneCuCompactAmount(lot.amount) }} CU</span>
              </span>
            </div>
          </div>
        </div>

        <div
          v-else-if="exhaustedLots.length === 0"
          class="co-ce-empty-lots"
        >
          {{ t("cuExpiry.lotsEmptyHint") }}
        </div>

        <!-- Exhausted Unexpired Lots (FIFO context) -->
        <div v-if="exhaustedLots.length > 0" class="co-ce-exhausted-block">
          <button
            type="button"
            class="co-ce-exhausted-toggle"
            @click="showExhaustedLots = !showExhaustedLots"
          >
            <span>{{
              t("cuExpiry.exhaustedSectionToggle", {
                count: exhaustedLots.length,
              })
            }}</span>
          </button>
          <div v-if="showExhaustedLots" class="co-ce-lot-list is-exhausted">
            <div
              v-for="lot in exhaustedLots"
              :key="lot.id"
              class="co-ce-lot-row is-exhausted"
            >
              <div class="co-ce-lot-top">
                <div class="co-ce-lot-meta">
                  <span class="co-ce-lot-grant co-ce-mono">
                    {{ t("cuExpiry.lotGrantedOn", { date: lot.grant_date }) }}
                  </span>
                  <ATag :bordered="false" class="co-ce-source-tag">
                    {{ formatColabOneCuGrantSourceLabel(lot.source) }}
                  </ATag>
                  <ATag :bordered="false" class="co-ce-exhausted-tag">
                    {{ t("cuExpiry.lotExhaustedTag") }}
                  </ATag>
                </div>
                <div class="co-ce-lot-right">
                  <span class="co-ce-lot-nums co-ce-mono">
                    0.00 / {{ formatColabOneCuCompactAmount(lot.amount) }} CU
                  </span>
                  <APopconfirm
                    placement="topRight"
                    :title="t('cuExpiry.deleteLotTooltip')"
                    :ok-text="t('common.delete')"
                    :cancel-text="t('common.cancel')"
                    :ok-button-props="{ danger: true }"
                    :disabled="isAnyMutating"
                    @confirm="deleteLot(lot.id)"
                  >
                    <ColabOneTooltip :title="t('cuExpiry.deleteLotTooltip')" placement="top">
                      <AButton
                        size="small"
                        type="text"
                        class="co-ce-del-btn"
                        :loading="mutatingLotId === lot.id"
                        :disabled="isAnyMutating"
                        :aria-label="t('cuExpiry.deleteLotTooltip')"
                      >
                        <template #icon><PhTrash :size="13" /></template>
                      </AButton>
                    </ColabOneTooltip>
                  </APopconfirm>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- Disclaimer Footer -->
      <div class="co-ce-disclaimer">
        <PhInfo :size="14" aria-hidden="true" />
        <span>{{ t("cuExpiry.modalDisclaimer") }}</span>
      </div>
    </div>
  </AModal>
</template>

<style scoped>
.co-ce-modal-title {
  display: flex;
  align-items: center;
  gap: 10px;
}

.co-ce-modal-title-icon {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--co-selected);
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-ce-modal-title-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.co-ce-modal-heading {
  font-size: 15px;
  font-weight: 620;
  color: var(--co-text);
  line-height: 1.25;
}

.co-ce-modal-email {
  font-size: 12px;
  font-weight: 450;
  color: var(--co-muted);
  line-height: 1.3;
}

.co-ce-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding-top: 6px;
  min-width: 0;
}

.co-ce-mono {
  font-variant-numeric: tabular-nums;
  font-family: var(--co-font-mono);
}

.co-ce-overview {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.co-ce-kpi {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 11px 13px;
  border-radius: 12px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
}

.co-ce-kpi.is-warning {
  background: var(--co-warning-bg);
  border-color: var(--co-warning-border);
}

.co-ce-kpi.is-critical {
  background: var(--co-danger-bg);
  border-color: var(--co-danger-border);
}

.co-ce-kpi-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--co-muted);
}

.co-ce-kpi-value {
  font-size: 16px;
  font-weight: 650;
  color: var(--co-text);
  line-height: 1.3;
}

.co-ce-kpi.is-warning .co-ce-kpi-value {
  color: var(--co-warning-text);
}

.co-ce-kpi.is-critical .co-ce-kpi-value {
  color: var(--co-danger-text);
}

.co-ce-kpi-value.is-muted {
  color: var(--co-muted);
}

.co-ce-kpi-sub {
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-ce-pending-box {
  padding: 12px 14px;
  border-radius: 12px;
  background: var(--co-warning-bg);
  border: 1px solid var(--co-warning-border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-ce-pending-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--co-warning-text);
}

.co-ce-pending-desc {
  margin: 0;
  font-size: 12px;
  color: var(--co-secondary-text);
  line-height: 1.45;
}

.co-ce-pending-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-ce-pending-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 10px;
  border-radius: 9px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
}

.co-ce-pending-info {
  display: flex;
  align-items: center;
  gap: 8px;
}

.co-ce-pending-date {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ce-pending-amt-tag {
  margin: 0;
  font-weight: 600;
  background: var(--co-warning-bg);
  color: var(--co-warning-text);
}

.co-ce-pending-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.co-ce-section {
  display: flex;
  flex-direction: column;
  gap: 11px;
  padding: 13px 14px;
  border-radius: 13px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
}

.co-ce-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.co-ce-section-title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ce-count-tag {
  margin: 0;
  font-size: 11.5px;
  border-radius: 9999px;
}

.co-ce-form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 14px;
}

.co-ce-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin: 0;
  min-width: 0;
}

.co-ce-field-full {
  grid-column: 1 / -1;
}

.co-ce-field-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--co-secondary-text);
}

.co-ce-select,
.co-ce-number-input {
  width: 100%;
}

.co-ce-switch-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 36px;
}

.co-ce-switch-hint {
  font-size: 12px;
  color: var(--co-muted);
  line-height: 1.35;
}

.co-ce-plan-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 4px;
  border-top: 1px dashed var(--co-border-secondary);
}

.co-ce-rule-note {
  font-size: 11.5px;
  color: var(--co-muted);
}

.co-ce-membership-note {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--co-secondary-text);
}

.co-ce-add-lot-card {
  padding: 11px 12px;
  border-radius: 10px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-ce-add-lot-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 12px;
}

.co-ce-amount-with-chips {
  display: flex;
  align-items: center;
  gap: 6px;
}

.co-ce-quick-chips {
  display: inline-flex;
  gap: 4px;
  flex-shrink: 0;
}

.co-ce-quick-chip {
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  border-radius: 6px;
  padding: 3px 7px;
  font-size: 11.5px;
  font-family: var(--co-font-mono);
  cursor: pointer;
  transition: border-color 0.16s ease, color 0.16s ease;
}

.co-ce-quick-chip:hover {
  border-color: var(--co-accent);
  color: var(--co-accent);
}

.co-ce-add-lot-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.co-ce-unattributed-alert {
  border-radius: 9px;
  font-size: 12px;
}

.co-ce-lot-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-ce-lot-row {
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border-secondary);
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.co-ce-lot-row.is-warning {
  border-color: var(--co-warning-border);
  background: color-mix(in srgb, var(--co-warning-bg) 55%, var(--co-subtle));
}

.co-ce-lot-row.is-critical {
  border-color: var(--co-danger-border);
  background: color-mix(in srgb, var(--co-danger-bg) 60%, var(--co-subtle));
}

.co-ce-lot-row.is-exhausted {
  opacity: 0.68;
  padding: 8px 12px;
}

.co-ce-lot-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-ce-lot-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-ce-lot-grant {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ce-source-tag {
  margin: 0;
  font-size: 11px;
  line-height: 18px;
  border-radius: 6px;
}

.co-ce-source-tag.is-plan_confirmed {
  background: var(--co-success-bg);
  color: var(--co-success-text);
}

.co-ce-source-tag.is-detected_topup,
.co-ce-source-tag.is-manual_topup {
  background: var(--co-selected);
  color: var(--co-accent);
}

.co-ce-exhausted-tag {
  margin: 0;
  font-size: 11px;
  line-height: 18px;
  border-radius: 6px;
}

.co-ce-lot-note {
  font-size: 11.5px;
  color: var(--co-muted);
  max-width: min(180px, 100%);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-ce-lot-right {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.co-ce-days-pill {
  font-size: 11.5px;
  font-weight: 600;
  font-family: var(--co-font-mono);
  padding: 2px 8px;
  border-radius: 9999px;
  background: var(--co-surface);
  border: 1px solid var(--co-border);
  color: var(--co-secondary-text);
}

.co-ce-days-pill.is-warning {
  background: var(--co-warning-bg);
  border-color: var(--co-warning-border);
  color: var(--co-warning-text);
}

.co-ce-days-pill.is-critical {
  background: var(--co-danger-bg);
  border-color: var(--co-danger-border);
  color: var(--co-danger-text);
}

.co-ce-del-btn {
  color: var(--co-muted);
}

.co-ce-del-btn:hover {
  color: var(--co-danger-text);
}

.co-ce-lot-progress-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.co-ce-lot-bar {
  flex: 1;
  margin: 0;
}

.co-ce-lot-nums {
  font-size: 12px;
  color: var(--co-muted);
  white-space: nowrap;
}

.co-ce-lot-nums strong {
  color: var(--co-text);
  font-weight: 620;
}

.co-ce-empty-lots {
  font-size: 12.5px;
  color: var(--co-muted);
  text-align: center;
  padding: 14px 8px;
  border-radius: 9px;
  border: 1px dashed var(--co-border);
}

.co-ce-exhausted-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 2px;
}

.co-ce-exhausted-toggle {
  align-self: flex-start;
  background: transparent;
  border: 0;
  padding: 2px 0;
  font-size: 12px;
  color: var(--co-muted);
  cursor: pointer;
}

.co-ce-exhausted-toggle:hover {
  color: var(--co-text);
}

.co-ce-disclaimer {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--co-muted);
  padding: 4px 2px 0;
}

.co-ce-disclaimer svg {
  flex-shrink: 0;
  margin-top: 2px;
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  .co-ce-body {
    max-height: none;
    overflow: visible;
    padding-right: 0;
  }
}

@media (max-width: 640px) {
  .co-ce-overview,
  .co-ce-form-grid,
  .co-ce-add-lot-grid {
    grid-template-columns: 1fr;
  }

  .co-ce-pending-row,
  .co-ce-section-head,
  .co-ce-plan-actions,
  .co-ce-amount-with-chips,
  .co-ce-add-lot-actions {
    flex-wrap: wrap;
  }

  .co-ce-pending-info {
    flex-wrap: wrap;
    min-width: 0;
  }

  .co-ce-pending-actions {
    margin-left: auto;
  }

  .co-ce-amount-with-chips .co-ce-number-input {
    flex: 1 1 140px;
    min-width: 0;
  }
}
</style>
