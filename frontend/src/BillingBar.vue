<script setup lang="ts">
import { computed, onBeforeUnmount, onUnmounted, ref, watch } from "vue";
import { t } from "./i18n";
import {
  Badge as ABadge,
  Button as AButton,
  Divider as ADivider,
  Tag as ATag,
} from "ant-design-vue";
import ColabOneTooltip from "./ColabOneTooltip.vue";
import {
  COLABONE_BILLING_COMPACT_RUN_BREAKPOINT,
  COLABONE_BILLING_TICKER_INTERVAL_MS,
  describeColabOneBilling,
  describeColabOneRunConsumption,
  formatColabOneCULimitValue,
  formatCountdownClock,
  formatIdlePolicyLabel,
  nextColabOneBillingTickerSlide,
  resolveColabOneBillingTickerSlides,
  type ColabOneBillingTickerSlide,
} from "./billing";
import ColabOneSkeleton from "./ColabOneSkeleton.vue";
import { colabOneBillingSkeletonState } from "./skeletonState";
import {
  COLABONE_DEFAULT_RELEASE_CU_LIMIT,
  type ColabOneReleaseMode,
  type ColabOneSnapshot,
  type RuntimeStatus,
} from "./types";
import {
  PhLightning,
  PhClock,
  PhCoins,
  PhFlame,
  PhTimer,
} from "@phosphor-icons/vue";

const props = defineProps<{
  account: ColabOneSnapshot["account"];
  setupColab?: boolean;
  runtimeState: string;
  runtimeId?: string;
  idle?: RuntimeStatus["idle"];
  idleRemaining: number;
  idleMinutes: number;
  releaseMode?: ColabOneReleaseMode;
  releaseCuLimit?: number;
  nowMs?: number;
  loading?: boolean;
  refreshing?: boolean;
  hasError?: boolean;
}>();
const emit = defineEmits<{
  touch: [];
}>();

const effectiveRuntimeId = computed(() =>
  props.runtimeState === "stopped" ? undefined : props.runtimeId,
);

const effectiveSetupColab = computed(() =>
  props.setupColab !== undefined
    ? props.setupColab
    : Boolean(props.account.logged_in),
);

const skeleton = computed(() =>
  colabOneBillingSkeletonState({
    account: props.account,
    setupColab: effectiveSetupColab.value,
    runtimeId: effectiveRuntimeId.value,
    loading: props.loading,
    refreshing: props.refreshing,
    hasError: props.hasError,
  }),
);

const overview = computed(() =>
  describeColabOneBilling(props.account, effectiveRuntimeId.value, props.nowMs),
);

const runOverview = computed(() =>
  describeColabOneRunConsumption(props.account, {
    setupColab: effectiveSetupColab.value,
    runtimeState: props.runtimeState,
    runtimeId: effectiveRuntimeId.value,
    nowMs: props.nowMs,
  }),
);

const effectiveReleaseMode = computed<ColabOneReleaseMode>(() => {
  if (
    props.releaseMode === "never" ||
    props.releaseMode === "cu_limit" ||
    props.releaseMode === "idle"
  ) {
    return props.releaseMode;
  }
  const idleMode = props.idle?.release_mode;
  if (idleMode === "never" || idleMode === "cu_limit") {
    return idleMode;
  }
  return "idle";
});

const effectiveCuLimit = computed(() =>
  typeof props.releaseCuLimit === "number" &&
  Number.isFinite(props.releaseCuLimit) &&
  props.releaseCuLimit > 0
    ? Math.round(props.releaseCuLimit * 100) / 100
    : COLABONE_DEFAULT_RELEASE_CU_LIMIT,
);

const effectiveCuConsumed = computed(() =>
  runOverview.value.active ? runOverview.value.consumed : 0,
);

const effectiveCuRemaining = computed(() =>
  Math.max(0, effectiveCuLimit.value - effectiveCuConsumed.value),
);

const showIdle = computed(
  () =>
    !props.loading &&
    props.runtimeState === "ready" &&
    (Boolean(props.idle) || effectiveReleaseMode.value !== "idle"),
);

const isIdlePillActionable = computed(
  () => effectiveReleaseMode.value === "idle",
);

function onIdlePillClick() {
  if (!isIdlePillActionable.value) return;
  emit("touch");
}

const showBilling = computed(
  () =>
    skeleton.value.capsule ||
    overview.value.loggedIn ||
    overview.value.active ||
    props.runtimeState !== "stopped",
);

const isIdleActive = computed(
  () =>
    effectiveReleaseMode.value === "idle" && props.idle?.phase === "active",
);

const countdownThreshold = computed(() =>
  typeof props.idle?.countdown_seconds === "number" &&
  Number.isFinite(props.idle.countdown_seconds) &&
  props.idle.countdown_seconds > 0
    ? props.idle.countdown_seconds
    : 60,
);

const isImminentRelease = computed(() => {
  if (effectiveReleaseMode.value === "never") return false;
  if (effectiveReleaseMode.value === "cu_limit") {
    const limit = effectiveCuLimit.value;
    return (
      limit > 0 &&
      (effectiveCuRemaining.value <= 0.5 ||
        effectiveCuConsumed.value / limit >= 0.9)
    );
  }
  return (
    Boolean(props.idle) &&
    !isIdleActive.value &&
    props.idleRemaining <= countdownThreshold.value
  );
});

const countdownClock = computed(() =>
  formatCountdownClock(props.idleRemaining),
);

const idlePolicyLabel = computed(() =>
  formatIdlePolicyLabel(
    props.idleMinutes,
    effectiveReleaseMode.value,
    effectiveCuLimit.value,
  ),
);

const idleTooltip = computed(() => {
  if (effectiveReleaseMode.value === "never") {
    return t("billing.barReleaseNeverTooltip");
  }
  if (effectiveReleaseMode.value === "cu_limit") {
    return t("billing.barReleaseCuLimitTooltip", {
      consumed: effectiveCuConsumed.value.toFixed(2),
      limit: formatColabOneCULimitValue(effectiveCuLimit.value),
      remaining: effectiveCuRemaining.value.toFixed(2),
    });
  }
  if (isIdleActive.value) {
    return t("billing.barIdlePausedTooltip", { policy: idlePolicyLabel.value });
  }
  if (isImminentRelease.value) {
    return t("billing.barIdleImminentTooltip", {
      clock: countdownClock.value,
      policy: idlePolicyLabel.value,
    });
  }
  return t("billing.barIdleCountdownTooltip", {
    policy: idlePolicyLabel.value,
  });
});

const idleAriaLabel = computed(() => {
  if (effectiveReleaseMode.value === "never") {
    return t("billing.barReleaseNever");
  }
  if (effectiveReleaseMode.value === "cu_limit") {
    return t("billing.barReleaseCuLimit", {
      consumed: effectiveCuConsumed.value.toFixed(2),
      limit: formatColabOneCULimitValue(effectiveCuLimit.value),
    });
  }
  if (isIdleActive.value) {
    return t("billing.barIdlePaused");
  }
  if (isImminentRelease.value) {
    return t("billing.barIdleImminent", { clock: countdownClock.value });
  }
  return t("billing.barIdleCountdownAria", { clock: countdownClock.value });
});

const hasFiniteRate = computed(
  () =>
    typeof props.account.rate === "number" &&
    Number.isFinite(props.account.rate) &&
    props.account.rate >= 0,
);

const isSyncing = computed(
  () =>
    !overview.value.active &&
    overview.value.loggedIn &&
    (overview.value.instanceCount > 0 ||
      (overview.value.stale && !hasFiniteRate.value)),
);

const isStaleData = computed(
  () => overview.value.loggedIn && overview.value.stale,
);

const billingBarRef = ref<HTMLElement | null>(null);
const isCompactMobile = ref(false);
const isViewportRunColumnHidden = ref(false);
const isNarrowStatusContainer = ref(false);
const isRunColumnHidden = computed(
  () => isViewportRunColumnHidden.value || isNarrowStatusContainer.value,
);
let compactMobileMql: MediaQueryList | null = null;
let runColumnHiddenMql: MediaQueryList | null = null;
let statusContainerObserver: ResizeObserver | null = null;
const onCompactMobileChange = (event: MediaQueryListEvent) => {
  isCompactMobile.value = event.matches;
};
const onRunColumnHiddenChange = (event: MediaQueryListEvent) => {
  isViewportRunColumnHidden.value = event.matches;
};
if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
  compactMobileMql = window.matchMedia("(max-width: 680px)");
  isCompactMobile.value = compactMobileMql.matches;
  if (typeof compactMobileMql.addEventListener === "function") {
    compactMobileMql.addEventListener("change", onCompactMobileChange);
  } else if (typeof compactMobileMql.addListener === "function") {
    compactMobileMql.addListener(onCompactMobileChange);
  }

  runColumnHiddenMql = window.matchMedia(
    `(max-width: ${COLABONE_BILLING_COMPACT_RUN_BREAKPOINT}px)`,
  );
  isViewportRunColumnHidden.value = runColumnHiddenMql.matches;
  if (typeof runColumnHiddenMql.addEventListener === "function") {
    runColumnHiddenMql.addEventListener("change", onRunColumnHiddenChange);
  } else if (typeof runColumnHiddenMql.addListener === "function") {
    runColumnHiddenMql.addListener(onRunColumnHiddenChange);
  }
}

watch(
  billingBarRef,
  (el) => {
    statusContainerObserver?.disconnect();
    statusContainerObserver = null;
    if (!el) {
      isNarrowStatusContainer.value = false;
      return;
    }
    const statusContainer = el.closest<HTMLElement>(".co-status-bar");
    if (!statusContainer) {
      isNarrowStatusContainer.value = false;
      return;
    }
    const initialWidth = statusContainer.getBoundingClientRect().width;
    isNarrowStatusContainer.value = initialWidth > 0 && initialWidth <= 680;
    if (typeof ResizeObserver !== "undefined") {
      statusContainerObserver = new ResizeObserver((entries) => {
        const entry = entries[entries.length - 1];
        if (!entry) return;
        const width = entry.contentRect.width;
        isNarrowStatusContainer.value = width > 0 && width <= 680;
      });
      statusContainerObserver.observe(statusContainer);
    }
  },
  { flush: "post", immediate: true },
);

const enduranceLabel = computed(() => {
  const { active, endurance } = overview.value;
  if (!active) {
    return endurance.shortText;
  }
  if (endurance.hours === 0) {
    return t("billing.enduranceExhaustedBar");
  }
  if (isCompactMobile.value) {
    return endurance.shortText;
  }
  if (endurance.hours !== null && endurance.hours > 0) {
    return t("billing.enduranceAvailableApprox", { text: endurance.text });
  }
  return endurance.text;
});

const idleButtonLabel = computed(() => {
  if (effectiveReleaseMode.value === "never") {
    return isCompactMobile.value
      ? t("billing.barReleaseNeverShort")
      : t("billing.barReleaseNever");
  }
  if (effectiveReleaseMode.value === "cu_limit") {
    const limit = formatColabOneCULimitValue(effectiveCuLimit.value);
    return isCompactMobile.value
      ? t("billing.barReleaseCuLimitShort", {
          consumed: effectiveCuConsumed.value.toFixed(1),
          limit,
        })
      : t("billing.barReleaseCuLimit", {
          consumed: effectiveCuConsumed.value.toFixed(2),
          limit,
        });
  }
  if (isCompactMobile.value) {
    if (isIdleActive.value) {
      return t("billing.barIdlePausedShort");
    }
    if (isImminentRelease.value) {
      return t("billing.barIdleImminentShort", { clock: countdownClock.value });
    }
    return t("billing.barIdleCountdownShort", { clock: countdownClock.value });
  }
  if (isIdleActive.value) {
    return t("billing.barIdlePaused");
  }
  if (isImminentRelease.value) {
    return t("billing.barIdleImminent", { clock: countdownClock.value });
  }
  return t("billing.barIdleCountdown", { clock: countdownClock.value });
});

const billingAriaLabel = computed(() => {
  const o = overview.value;
  const parts = [
    t("billing.barSummaryAria", {
      status: o.statusText,
      rate: o.rateText,
      balance: o.balanceText,
      endurance: enduranceLabel.value,
      count: o.instanceCount,
    }),
  ];
  if (runOverview.value.active) {
    parts.push(
      `${t("billing.barRunConsumed")} ${runOverview.value.consumedText}`,
    );
  } else if (
    runOverview.value.phase === "completed" &&
    runOverview.value.hasRecord
  ) {
    parts.push(
      `${t("billing.barLastRunConsumed")} ${runOverview.value.consumedText}`,
    );
  }
  if (isStaleData.value) {
    parts.push(t("billing.barStaleAria"));
  }
  return parts.join(", ");
});

const tickerSlides = computed<ColabOneBillingTickerSlide[]>(() =>
  resolveColabOneBillingTickerSlides({
    rateLoading: skeleton.value.rate,
    runLoading: skeleton.value.run,
    balanceLoading: skeleton.value.balance,
    runActive: runOverview.value.active,
    hasCompactDuration: Boolean(runOverview.value.compactDurationText),
    inlineRunHidden: isRunColumnHidden.value,
  }),
);

const canRotateTicker = computed(() => tickerSlides.value.length > 1);

const activeTickerSlide = ref<ColabOneBillingTickerSlide>("rate");
const previousTickerSlide = ref<ColabOneBillingTickerSlide | null>(null);
let tickerTimer: ReturnType<typeof setInterval> | null = null;

function tickerSlideClasses(slide: ColabOneBillingTickerSlide) {
  return {
    "is-current": activeTickerSlide.value === slide,
    "is-entering":
      previousTickerSlide.value !== null && activeTickerSlide.value === slide,
    "is-leaving":
      previousTickerSlide.value === slide && activeTickerSlide.value !== slide,
    "is-standby":
      activeTickerSlide.value !== slide && previousTickerSlide.value !== slide,
  };
}

function stopTicker() {
  if (tickerTimer !== null) {
    clearInterval(tickerTimer);
    tickerTimer = null;
  }
}

function startTicker() {
  stopTicker();
  tickerTimer = setInterval(() => {
    if (typeof document !== "undefined" && document.hidden) {
      return;
    }
    const current = activeTickerSlide.value;
    const next = nextColabOneBillingTickerSlide(tickerSlides.value, current);
    if (next !== current) {
      previousTickerSlide.value = current;
      activeTickerSlide.value = next;
    }
  }, COLABONE_BILLING_TICKER_INTERVAL_MS);
}

watch(
  () => tickerSlides.value.join(","),
  () => {
    const slides = tickerSlides.value;
    if (slides.length <= 1) {
      stopTicker();
      activeTickerSlide.value = slides[0] ?? "rate";
      previousTickerSlide.value = null;
      return;
    }
    let resetActiveSlide = false;
    if (!slides.includes(activeTickerSlide.value)) {
      activeTickerSlide.value = slides[0];
      previousTickerSlide.value = null;
      resetActiveSlide = true;
    } else if (
      previousTickerSlide.value !== null &&
      !slides.includes(previousTickerSlide.value)
    ) {
      previousTickerSlide.value = null;
    }
    if (tickerTimer === null || resetActiveSlide) {
      startTicker();
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  statusContainerObserver?.disconnect();
  statusContainerObserver = null;
});

onUnmounted(() => {
  stopTicker();
  if (compactMobileMql) {
    if (typeof compactMobileMql.removeEventListener === "function") {
      compactMobileMql.removeEventListener("change", onCompactMobileChange);
    } else if (typeof compactMobileMql.removeListener === "function") {
      compactMobileMql.removeListener(onCompactMobileChange);
    }
    compactMobileMql = null;
  }
  if (runColumnHiddenMql) {
    if (typeof runColumnHiddenMql.removeEventListener === "function") {
      runColumnHiddenMql.removeEventListener("change", onRunColumnHiddenChange);
    } else if (typeof runColumnHiddenMql.removeListener === "function") {
      runColumnHiddenMql.removeListener(onRunColumnHiddenChange);
    }
    runColumnHiddenMql = null;
  }
});
</script>

<template>
  <div
    v-if="showIdle || showBilling"
    ref="billingBarRef"
    class="co-billing-bar"
    role="group"
    :aria-label="t('billing.barAria')"
  >
    <ColabOneTooltip v-if="showIdle" :title="idleTooltip" placement="bottom">
      <AButton
        size="small"
        :danger="isImminentRelease"
        :class="[
          'co-idle-timer',
          {
            counting: isImminentRelease,
            busy: isIdleActive,
            'is-static': !isIdlePillActionable,
          },
        ]"
        :tabindex="isIdlePillActionable ? 0 : -1"
        :aria-label="idleAriaLabel"
        @click="onIdlePillClick"
      >
        <span class="co-idle-timer-inner">
          <PhClock
            :size="13"
            :weight="isImminentRelease ? 'fill' : 'regular'"
            :class="['co-idle-icon', { 'co-clock-pulse': isImminentRelease }]"
            aria-hidden="true"
          />
          <span>{{ idleButtonLabel }}</span>
        </span>
      </AButton>
    </ColabOneTooltip>

    <div
      v-if="showBilling && skeleton.capsule"
      class="co-billing-strip is-loading"
      role="status"
      aria-busy="true"
      :aria-label="t('billing.statusSyncingAccount')"
    >
      <span class="co-billing-strip-inner co-billing-strip-sk">
        <ColabOneSkeleton variant="pill" :width="64" :height="20" :delay="0" />
        <ColabOneSkeleton variant="text" :width="56" :height="12" :delay="70" />
        <ADivider type="vertical" class="co-strip-divider" aria-hidden="true" />
        <ColabOneSkeleton variant="text" :width="72" :height="12" :delay="140" />
        <ColabOneSkeleton variant="pill" :width="54" :height="20" :delay="210" />
        <span class="co-sr-only">{{ t("billing.statusSyncingAccount") }}</span>
      </span>
    </div>

    <ColabOneTooltip v-else-if="showBilling" placement="bottom">
      <template #title>
        <div class="co-billing-tip">
          <div class="co-billing-tip-title">
            {{
              t("billing.barStatusInstances", {
                status: overview.statusText,
                count: overview.instanceCount,
              })
            }}
          </div>
          <div class="co-billing-tip-row">
            <span>{{ t("billing.barBurnRate") }}</span>
            <b>{{ overview.rateText }}</b>
          </div>
          <div class="co-billing-tip-row">
            <span>{{ t("billing.barRemainingBalance") }}</span>
            <b>{{ overview.balanceText }}</b>
          </div>
          <div class="co-billing-tip-row">
            <span>{{ t("billing.barEstimatedAvailable") }}</span>
            <b>{{ overview.endurance.text }}</b>
          </div>
          <template v-if="runOverview.active">
            <div class="co-billing-tip-divider" aria-hidden="true" />
            <div class="co-billing-tip-row">
              <span>{{ t("billing.barRunConsumed") }}</span>
              <b>{{ runOverview.consumedText }}</b>
            </div>
            <div v-if="runOverview.durationText" class="co-billing-tip-row">
              <span>{{ t("billing.barRunDuration") }}</span>
              <b>{{ runOverview.durationText }}</b>
            </div>
          </template>
          <template v-else-if="runOverview.phase === 'completed'">
            <div class="co-billing-tip-divider" aria-hidden="true" />
            <div class="co-billing-tip-row">
              <span>{{ t("billing.barLastRunConsumed") }}</span>
              <b>{{ runOverview.consumedText }}</b>
            </div>
            <div v-if="runOverview.durationText" class="co-billing-tip-row">
              <span>{{ t("billing.barLastRunDuration") }}</span>
              <b>{{ runOverview.durationText }}</b>
            </div>
          </template>
          <div v-if="isStaleData" class="co-billing-tip-stale">
            {{ t("billing.barStaleHint") }}
          </div>
        </div>
      </template>

      <div
        :class="[
          'co-billing-strip co-sk-reveal',
          {
            'is-active': overview.active,
            'is-idle': !overview.active,
            'is-stale': isStaleData,
          },
        ]"
        role="region"
        tabindex="0"
        :aria-label="billingAriaLabel"
      >
        <span class="co-billing-strip-inner">
          <ATag
            :bordered="false"
            :class="[
              'co-billing-pill',
              { active: overview.active, syncing: isSyncing },
            ]"
          >
            <ABadge
              :status="overview.active || isSyncing ? 'processing' : 'default'"
              :color="
                overview.active
                  ? 'var(--co-danger)'
                  : isSyncing
                    ? 'var(--co-accent)'
                    : undefined
              "
              class="co-billing-dot-badge"
              aria-hidden="true"
            />
            <PhLightning
              v-if="overview.active"
              class="co-billing-pulse"
              :size="12"
              weight="fill"
              aria-hidden="true"
            />
            <span>{{ overview.statusText }}</span>
          </ATag>

          <span
            class="co-billing-metric co-billing-rate"
            :class="{ 'is-rotating': canRotateTicker }"
          >
            <template v-if="skeleton.rate">
              <ColabOneSkeleton variant="text" :width="56" :height="12" inline />
              <span class="co-sr-only">{{ overview.rateText }}</span>
            </template>
            <span
              v-else-if="canRotateTicker"
              class="co-billing-rate-ticker"
              data-testid="billing-bar-rate-ticker"
              data-rotating="true"
              :data-slide-count="tickerSlides.length"
              :data-active-slide="activeTickerSlide"
            >
              <span
                :class="[
                  'co-billing-rate-slide co-billing-rate-slide-rate',
                  tickerSlideClasses('rate'),
                ]"
                data-testid="billing-bar-rate-slide"
                :data-active="activeTickerSlide === 'rate' ? 'true' : 'false'"
                :aria-hidden="activeTickerSlide !== 'rate' ? 'true' : undefined"
                >{{ overview.rateText }}</span
              >
              <span
                v-if="tickerSlides.includes('consumed')"
                :class="[
                  'co-billing-rate-slide co-billing-rate-slide-consumed',
                  { 'is-active': overview.active },
                  tickerSlideClasses('consumed'),
                ]"
                data-testid="billing-bar-consumed-slide"
                :data-active="
                  activeTickerSlide === 'consumed' ? 'true' : 'false'
                "
                :aria-hidden="
                  activeTickerSlide !== 'consumed' ? 'true' : undefined
                "
              >
                <PhFlame
                  class="co-run-flame-icon"
                  :size="12"
                  :weight="overview.active ? 'fill' : 'duotone'"
                  aria-hidden="true"
                />
                <span class="co-billing-consumed-prefix">{{
                  t("billing.barRunPrefix")
                }}</span>
                <b>{{ runOverview.consumedText }}</b>
              </span>
              <span
                v-if="tickerSlides.includes('duration')"
                :class="[
                  'co-billing-rate-slide co-billing-rate-slide-duration',
                  tickerSlideClasses('duration'),
                ]"
                data-testid="billing-bar-duration-slide"
                :data-active="
                  activeTickerSlide === 'duration' ? 'true' : 'false'
                "
                :aria-hidden="
                  activeTickerSlide !== 'duration' ? 'true' : undefined
                "
              >
                <PhTimer
                  class="co-run-timer-icon"
                  :size="12"
                  weight="duotone"
                  aria-hidden="true"
                />
                <span class="co-billing-duration-prefix">{{
                  t("billing.barRunDurationPrefix")
                }}</span>
                <b>{{ runOverview.compactDurationText }}</b>
              </span>
            </span>
            <template v-else>{{ overview.rateText }}</template>
          </span>

          <ADivider type="vertical" class="co-strip-divider" aria-hidden="true" />

          <span class="co-billing-metric co-billing-balance">
            <PhCoins
              class="co-coins-icon"
              :size="13"
              weight="duotone"
              aria-hidden="true"
            />
            <template v-if="skeleton.balance">
              <span class="co-billing-balance-prefix">{{ t("billing.barBalancePrefix") }}</span>
              <ColabOneSkeleton variant="text" :width="52" :height="12" :delay="90" inline />
              <span class="co-sr-only">{{ overview.balanceText }}</span>
            </template>
            <span v-else
              ><span class="co-billing-balance-prefix">{{ t("billing.barBalancePrefix") }}{{ " " }}</span
              ><b>{{ overview.balanceText }}</b></span
            >
          </span>

          <template v-if="runOverview.active && !skeleton.balance && !skeleton.rate && !skeleton.run">
            <ADivider
              type="vertical"
              class="co-strip-divider co-billing-run-divider"
              aria-hidden="true"
            />
            <span
              class="co-billing-metric co-billing-run"
              :class="{ 'is-active': overview.active }"
              data-testid="billing-bar-run"
            >
              <PhFlame
                class="co-run-flame-icon"
                :size="12"
                :weight="overview.active ? 'fill' : 'duotone'"
                aria-hidden="true"
              />
              <span
                >{{ t("billing.barRunPrefix") }}
                <b>{{ runOverview.consumedText }}</b></span
              >
            </span>
          </template>

          <span v-if="skeleton.endurance" class="co-endurance-sk">
            <ColabOneSkeleton variant="pill" :width="52" :height="20" :delay="160" />
            <span class="co-sr-only">{{ enduranceLabel }}</span>
          </span>
          <ATag
            v-else
            :bordered="false"
            :class="['co-endurance-tag', `co-level-${overview.endurance.level}`]"
          >
            {{ enduranceLabel }}
          </ATag>

          <ABadge
            v-if="isStaleData"
            status="warning"
            class="co-stale-dot-badge"
            :aria-label="t('billing.barStaleAria')"
          />
        </span>
      </div>
    </ColabOneTooltip>
  </div>
</template>

<style scoped>
.co-billing-bar {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
  max-width: 100%;
  flex-shrink: 0;
}

.co-billing-bar .co-idle-timer {
  height: 30px;
  padding: 0 12px;
  border-radius: 9999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  box-shadow: var(--co-card-shadow);
  display: inline-flex;
  align-items: center;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    color 0.16s ease;
}

.co-billing-bar .co-idle-timer:hover {
  background: var(--co-soft-hover);
  border-color: var(--co-input-border);
  color: var(--co-text);
}

.co-billing-bar .co-idle-timer.is-static {
  cursor: default;
}

.co-billing-bar .co-idle-timer.is-static:hover {
  background: var(--co-surface);
  border-color: var(--co-border);
  color: var(--co-secondary-text);
}

.co-billing-bar .co-idle-timer.is-static.counting:hover {
  background: var(--co-danger-bg);
  border-color: var(--co-danger-border);
  color: var(--co-danger-text);
}

.co-billing-bar .co-idle-timer.busy {
  background: var(--co-selected);
  border-color: rgba(59, 130, 246, 0.32);
  color: var(--co-accent-strong);
}

.co-billing-bar .co-idle-timer.busy:hover {
  background: var(--co-selected);
  border-color: var(--co-accent);
  color: var(--co-accent-strong);
}

.co-billing-bar .co-idle-timer.counting {
  background: var(--co-danger-bg);
  border-color: var(--co-danger-border);
  color: var(--co-danger-text);
  font-weight: 600;
}

.co-billing-bar .co-idle-timer.counting:hover {
  background: var(--co-danger-bg);
  border-color: var(--co-danger);
  color: var(--co-danger-text);
}

.co-idle-timer-inner {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  line-height: 1;
}

.co-idle-icon {
  flex-shrink: 0;
}

.co-billing-bar .co-billing-strip {
  height: 30px;
  padding: 0 6px 0 5px;
  border-radius: 9999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 12px;
  line-height: 1;
  box-shadow: var(--co-card-shadow);
  display: inline-flex;
  align-items: center;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  overflow: hidden;
  cursor: default;
  user-select: none;
}

.co-billing-bar .co-billing-strip:focus-visible {
  outline: 2px solid var(--co-focus);
  outline-offset: 2px;
}

.co-billing-bar .co-billing-strip.is-active {
  background: var(--co-surface);
  border-color: var(--co-danger-border);
}

.co-billing-bar .co-billing-strip.is-loading {
  border-color: var(--co-border-secondary);
}

.co-billing-strip-sk {
  gap: 8px;
}

.co-endurance-sk {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
}

.co-billing-strip-inner {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  line-height: 1;
  min-width: 0;
  max-width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: none;
}

.co-billing-strip-inner::-webkit-scrollbar {
  display: none;
}

.co-billing-bar .co-billing-pill {
  margin: 0;
  height: 22px;
  padding: 0 9px;
  border-radius: 9999px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  font-weight: 560;
  line-height: 1;
  color: var(--co-secondary-text);
  background: var(--co-track);
  border: none;
  white-space: nowrap;
  flex-shrink: 0;
}

.co-billing-bar .co-billing-pill.syncing {
  background: var(--co-selected);
  color: var(--co-accent);
}

.co-billing-bar .co-billing-pill.active {
  background: var(--co-danger-bg);
  color: var(--co-danger-text);
  font-weight: 600;
}

.co-billing-pill.active .co-billing-dot-badge :deep(.ant-badge-status-processing::after) {
  border-color: var(--co-danger);
}

.co-billing-pill.syncing .co-billing-dot-badge :deep(.ant-badge-status-processing::after) {
  border-color: var(--co-accent);
}

.co-billing-pulse,
.co-clock-pulse {
  animation: status-pulse 1.6s ease-in-out infinite;
  flex-shrink: 0;
}

@keyframes status-pulse {
  50% {
    opacity: 0.4;
  }
}

.co-billing-metric {
  display: inline-flex;
  align-items: center;
  font-variant-numeric: tabular-nums;
}

.co-billing-rate {
  font-weight: 560;
  color: var(--co-secondary-text);
}

.co-billing-strip.is-active .co-billing-rate {
  color: var(--co-danger-text);
  font-weight: 600;
}

.co-billing-rate-ticker {
  position: relative;
  display: inline-grid;
  align-items: center;
  height: 22px;
  overflow: hidden;
  vertical-align: middle;
}

.co-billing-rate-slide {
  grid-area: 1 / 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  height: 22px;
  line-height: 22px;
  white-space: nowrap;
  will-change: transform, opacity;
}

.co-billing-rate-slide.is-current {
  transform: translateY(0);
  opacity: 1;
}

.co-billing-rate-slide.is-standby {
  transform: translateY(100%);
  opacity: 0;
  pointer-events: none;
}

.co-billing-rate-slide.is-entering {
  animation: co-billing-ticker-in 0.38s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}

.co-billing-rate-slide.is-leaving {
  pointer-events: none;
  animation: co-billing-ticker-out 0.38s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}

@keyframes co-billing-ticker-in {
  0% {
    transform: translateY(100%);
    opacity: 0;
  }
  100% {
    transform: translateY(0);
    opacity: 1;
  }
}

@keyframes co-billing-ticker-out {
  0% {
    transform: translateY(0);
    opacity: 1;
  }
  100% {
    transform: translateY(-100%);
    opacity: 0;
  }
}

.co-billing-rate-slide-consumed {
  color: var(--co-muted);
  font-weight: 500;
}

.co-billing-rate-slide-consumed b {
  color: var(--co-text);
  font-weight: 600;
}

.co-billing-rate-slide-consumed.is-active .co-run-flame-icon,
.co-billing-rate-slide-consumed.is-active b {
  color: var(--co-warning-text);
}

.co-billing-rate-slide-duration {
  color: var(--co-muted);
  font-weight: 500;
}

.co-billing-rate-slide-duration .co-run-timer-icon,
.co-billing-rate-slide-duration b {
  color: var(--co-success-text);
}

.co-billing-rate-slide-duration b {
  font-weight: 600;
}

.co-run-timer-icon {
  flex-shrink: 0;
}

.co-strip-divider {
  margin: 0;
  height: 13px;
  border-inline-start-color: var(--co-border);
  flex-shrink: 0;
}

.co-billing-balance {
  gap: 4px;
  color: var(--co-muted);
}

.co-billing-balance b {
  color: var(--co-text);
  font-weight: 600;
}

.co-coins-icon {
  color: var(--co-muted);
  flex-shrink: 0;
}

.co-billing-run {
  gap: 3px;
  color: var(--co-muted);
}

.co-billing-run b {
  color: var(--co-text);
  font-weight: 600;
}

.co-billing-run.is-active b {
  color: var(--co-warning-text);
}

.co-run-flame-icon {
  color: var(--co-muted);
  flex-shrink: 0;
}

.co-billing-run.is-active .co-run-flame-icon {
  color: var(--co-warning-text);
}

.co-endurance-tag {
  margin: 0;
  height: 22px;
  padding: 0 9px;
  border-radius: 9999px;
  display: inline-flex;
  align-items: center;
  font-size: 12px;
  line-height: 1;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}

.co-endurance-tag.co-level-idle,
.co-endurance-tag.co-level-unknown {
  background: var(--co-track);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-muted);
  font-weight: 500;
}

.co-endurance-tag.co-level-healthy {
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-weight: 600;
}

.co-endurance-tag.co-level-low {
  background: var(--co-danger-bg);
  border: 1px solid var(--co-danger-border);
  color: var(--co-danger-text);
  font-weight: 600;
}

.co-endurance-tag.co-level-critical {
  background: var(--co-danger);
  color: var(--co-on-danger);
  font-weight: 650;
}

.co-stale-dot-badge {
  margin-left: -2px;
}

.co-billing-tip {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 13px;
  min-width: 204px;
  font-variant-numeric: tabular-nums;
}

.co-billing-tip-title {
  font-weight: 600;
  padding-bottom: 4px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.16);
}

.co-billing-tip-row {
  display: flex;
  justify-content: space-between;
  gap: 14px;
}

.co-billing-tip-row span {
  opacity: 0.78;
}

.co-billing-tip-divider {
  margin: 2px 0;
  border-top: 1px solid rgba(255, 255, 255, 0.14);
}

.co-billing-tip-stale {
  margin-top: 2px;
  color: #fbbf24;
  font-size: 12px;
}

@media (max-width: 1240px) {
  .co-billing-run .co-run-flame-icon {
    display: none;
  }
}

@media (max-width: 1180px) {
  .co-billing-bar {
    gap: 6px;
  }

  .co-billing-bar .co-idle-timer {
    padding: 0 8px;
  }

  .co-billing-bar .co-billing-strip {
    padding: 0 5px 0 3px;
  }

  .co-billing-strip-inner {
    gap: 5px;
  }

  .co-billing-bar .co-billing-pill,
  .co-endurance-tag {
    padding: 0 6px;
  }

  .co-coins-icon {
    display: none;
  }
}

@media (max-width: 1080px) {
  .co-billing-run-divider,
  .co-billing-run {
    display: none;
  }
}

@container co-status-bar (max-width: 680px) {
  .co-billing-bar {
    gap: 6px;
  }

  .co-billing-bar .co-idle-timer {
    height: 26px;
    padding: 0 8px;
    font-size: 11.5px;
  }

  .co-billing-bar .co-billing-strip {
    height: 26px;
    padding: 0 5px 0 4px;
  }

  .co-billing-strip-inner {
    gap: 5px;
  }

  .co-billing-bar .co-billing-pill,
  .co-endurance-tag {
    height: 20px;
    padding: 0 6px;
    font-size: 11.5px;
  }

  .co-billing-run-divider,
  .co-billing-run,
  .co-coins-icon,
  .co-run-flame-icon,
  .co-run-timer-icon {
    display: none;
  }

  .co-billing-rate,
  .co-billing-balance {
    font-size: 11.5px;
    flex-shrink: 0;
    white-space: nowrap;
  }
}

@media (max-width: 680px) {
  .co-billing-bar {
    display: contents;
  }

  .co-billing-bar .co-idle-timer {
    grid-column: 2 / 3;
    grid-row: 1;
    justify-self: end;
    height: 22px;
    min-height: 22px;
    padding: 0 7px;
    font-size: 11px;
    flex-shrink: 0;
  }

  .co-idle-timer-inner {
    gap: 4px;
  }

  .co-billing-bar .co-billing-strip {
    grid-column: 1 / -1;
    grid-row: 2;
    width: 100%;
    max-width: 100%;
    box-sizing: border-box;
    height: 26px;
    min-height: 26px;
    padding: 0 6px 0 4px;
    border-radius: 9999px;
    white-space: nowrap;
    overflow: hidden;
  }

  .co-billing-strip-inner {
    display: flex;
    align-items: center;
    flex-wrap: nowrap;
    gap: 6px;
    width: 100%;
    min-width: 0;
    overflow-x: auto;
    overflow-y: hidden;
    scrollbar-width: none;
    -webkit-overflow-scrolling: touch;
  }

  .co-billing-strip-inner::-webkit-scrollbar {
    display: none;
  }

  .co-billing-bar .co-billing-pill,
  .co-endurance-tag {
    height: 19px;
    min-height: 19px;
    padding: 0 6px;
    font-size: 11px;
    flex-shrink: 0;
  }

  .co-billing-pill.active .co-billing-dot-badge,
  .co-run-flame-icon,
  .co-run-timer-icon {
    display: none;
  }

  .co-endurance-tag,
  .co-endurance-sk,
  .co-billing-strip-sk > :nth-last-child(2) {
    margin-left: auto;
  }

  .co-billing-rate,
  .co-billing-balance {
    height: 19px;
    line-height: 19px;
    font-size: 11px;
    flex-shrink: 0;
    white-space: nowrap;
  }

  .co-billing-rate-ticker,
  .co-billing-rate-slide {
    height: 19px;
    line-height: 19px;
  }

  .co-strip-divider {
    height: 10px;
    margin: 0 -1px;
  }
}

@media (max-width: 440px) {
  .co-billing-bar .co-billing-strip {
    padding: 0 5px 0 4px;
  }

  .co-billing-strip-inner {
    gap: 3px;
  }

  .co-billing-bar .co-billing-pill,
  .co-endurance-tag {
    padding: 0 4px;
    font-size: 10.5px;
  }

  .co-billing-pill > svg,
  .co-billing-pill :deep(svg) {
    display: none;
  }

  .co-billing-pill.active .co-billing-dot-badge {
    display: inline-flex;
  }

  .co-billing-rate,
  .co-billing-balance {
    font-size: 10.5px;
  }

  .co-billing-balance {
    gap: 3px;
  }

  .co-billing-balance-prefix {
    display: none;
  }
}

:root[data-motion="reduce"] .co-billing-pulse,
:root[data-motion="reduce"] .co-clock-pulse,
:root[data-motion="reduce"] .co-billing-rate-slide.is-entering,
:root[data-motion="reduce"] .co-billing-rate-slide.is-leaving {
  animation: none;
}

:root[data-motion="reduce"] .co-billing-rate-slide.is-leaving {
  transform: translateY(-100%);
  opacity: 0;
}
</style>
