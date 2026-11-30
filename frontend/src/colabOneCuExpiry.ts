import { t, type ColabOneMessageKey } from "./i18n";
import type {
  ColabOneCuExpiryLot,
  ColabOneCuExpirySummary,
  ColabOneCuExpiryUrgency,
  ColabOneCuPlanPreset,
} from "./types";

export interface ColabOneCuPlanPresetOption {
  value: ColabOneCuPlanPreset;
  monthlyCu: number;
  labelKey: ColabOneMessageKey;
}

export const COLABONE_CU_PLAN_PRESETS: readonly ColabOneCuPlanPresetOption[] = [
  {
    value: "ultra_20x",
    monthlyCu: 2000,
    labelKey: "cuExpiry.presetUltra20x",
  },
  {
    value: "ultra_5x",
    monthlyCu: 1000,
    labelKey: "cuExpiry.presetUltra5x",
  },
  {
    value: "ai_pro",
    monthlyCu: 200,
    labelKey: "cuExpiry.presetAiPro",
  },
  {
    value: "ai_plus",
    monthlyCu: 50,
    labelKey: "cuExpiry.presetAiPlus",
  },
  {
    value: "colab_pro_plus",
    monthlyCu: 600,
    labelKey: "cuExpiry.presetColabProPlus",
  },
  {
    value: "colab_pro",
    monthlyCu: 100,
    labelKey: "cuExpiry.presetColabPro",
  },
  {
    value: "custom",
    monthlyCu: 0,
    labelKey: "cuExpiry.presetCustom",
  },
  {
    value: "none",
    monthlyCu: 0,
    labelKey: "cuExpiry.presetNone",
  },
];

export const COLABONE_CU_DEFAULT_VALIDITY_DAYS = 90;

export function getColabOneCuPlanPresetCu(preset: string): number | null {
  const found = COLABONE_CU_PLAN_PRESETS.find((item) => item.value === preset);
  if (!found || found.value === "custom") return null;
  return found.monthlyCu;
}

export function formatColabOneCuPresetLabel(preset?: string): string {
  const found = COLABONE_CU_PLAN_PRESETS.find((item) => item.value === preset);
  if (!found) return t("cuExpiry.presetCustom");
  return t(found.labelKey);
}

export function formatColabOneCuGrantSourceLabel(source?: string): string {
  switch (source) {
    case "plan_confirmed":
      return t("cuExpiry.sourcePlanConfirmed");
    case "plan_backfill":
      return t("cuExpiry.sourcePlanBackfill");
    case "plan_scheduled":
      return t("cuExpiry.sourcePlanScheduled");
    case "detected_topup":
      return t("cuExpiry.sourceDetectedTopup");
    case "manual_topup":
      return t("cuExpiry.sourceManualTopup");
    default:
      return t("cuExpiry.sourcePlanScheduled");
  }
}

export function formatColabOneCuDaysLeft(daysLeft: number): string {
  if (!Number.isFinite(daysLeft) || daysLeft <= 0) {
    return t("cuExpiry.daysLeftToday");
  }
  if (daysLeft === 1) {
    return t("cuExpiry.daysLeftTomorrow");
  }
  return t("cuExpiry.daysLeftCount", { days: Math.round(daysLeft) });
}

export function formatColabOneCuDaysUntil(daysUntil: number): string {
  if (!Number.isFinite(daysUntil) || daysUntil <= 0) {
    return t("cuExpiry.grantToday");
  }
  if (daysUntil === 1) {
    return t("cuExpiry.grantTomorrow");
  }
  return t("cuExpiry.grantInDays", { days: Math.round(daysUntil) });
}

export function colabOneCuLotRemainingPercent(lot: ColabOneCuExpiryLot): number {
  if (!lot || lot.amount <= 0 || lot.remaining_cu <= 0) return 0;
  const pct = (lot.remaining_cu / lot.amount) * 100;
  return Math.max(0, Math.min(100, Math.round(pct)));
}

export function formatColabOneCuCompactAmount(amount: number): string {
  if (!Number.isFinite(amount) || amount <= 0) return "0";
  const rounded = Math.round(amount * 100) / 100;
  if (Math.abs(rounded - Math.round(rounded)) < 0.005) {
    return String(Math.round(rounded));
  }
  return rounded.toFixed(2).replace(/\.?0+$/, "");
}

export function normalizeColabOneCuUrgency(
  raw?: string,
): ColabOneCuExpiryUrgency {
  if (raw === "critical" || raw === "warning" || raw === "healthy") {
    return raw;
  }
  return "none";
}

export interface ColabOneCuExpiryCardView {
  configured: boolean;
  text: string;
  tooltip: string;
  tooltipLines: string[];
  urgency: ColabOneCuExpiryUrgency;
  pendingCount: number;
}

export function describeColabOneCuExpiryCard(
  expiry?: ColabOneCuExpirySummary | null,
): ColabOneCuExpiryCardView {
  if (!expiry || !expiry.configured) {
    const setupTip = t("cuExpiry.cardSetupTooltip");
    return {
      configured: false,
      text: t("cuExpiry.cardSetupCta"),
      tooltip: setupTip,
      tooltipLines: [setupTip],
      urgency: "none",
      pendingCount: 0,
    };
  }

  const pendingCount = Array.isArray(expiry.pending_lots)
    ? expiry.pending_lots.length
    : 0;
  const next = expiry.next_expiring ?? null;
  const nextGrant = expiry.next_grant ?? null;
  const urgency = normalizeColabOneCuUrgency(expiry.urgency);

  const tooltipLines: string[] = [];
  if (next) {
    const daysText = formatColabOneCuDaysLeft(next.days_left);
    const labelKey =
      expiry.active_batch_count > 1
        ? "cuExpiry.cardSummaryEarliest"
        : "cuExpiry.cardSummarySingle";
    const text = t(labelKey, {
      date: next.expires_date,
      days: daysText,
    });
    tooltipLines.push(
      t("cuExpiry.cardTooltipExpiring", {
        cu: next.remaining_cu.toFixed(2),
        grantDate: next.grant_date,
        expiresDate: next.expires_date,
      }),
    );
    if (expiry.active_batch_count > 1) {
      tooltipLines.push(
        t("cuExpiry.cardTooltipBatches", { count: expiry.active_batch_count }),
      );
    }
    if (nextGrant) {
      tooltipLines.push(
        t("cuExpiry.cardTooltipNextGrant", {
          date: nextGrant.date,
          amount: formatColabOneCuCompactAmount(nextGrant.amount),
        }),
      );
    }
    if (pendingCount > 0) {
      tooltipLines.push(
        t("cuExpiry.cardTooltipPending", { count: pendingCount }),
      );
    }
    tooltipLines.push(t("cuExpiry.cardTooltipClickHint"));
    return {
      configured: true,
      text,
      tooltip: tooltipLines.join("\n"),
      tooltipLines,
      urgency: pendingCount > 0 && urgency === "healthy" ? "warning" : urgency,
      pendingCount,
    };
  }

  if (pendingCount > 0) {
    const lines = [
      t("cuExpiry.cardTooltipPending", { count: pendingCount }),
      t("cuExpiry.cardTooltipClickHint"),
    ];
    return {
      configured: true,
      text: t("cuExpiry.cardPendingOnly", { count: pendingCount }),
      tooltip: lines.join("\n"),
      tooltipLines: lines,
      urgency: "warning",
      pendingCount,
    };
  }

  if (nextGrant) {
    const compactAmount = formatColabOneCuCompactAmount(nextGrant.amount);
    const lines = [
      t("cuExpiry.cardTooltipNextGrant", {
        date: nextGrant.date,
        amount: compactAmount,
      }),
      t("cuExpiry.cardTooltipClickHint"),
    ];
    return {
      configured: true,
      text: t("cuExpiry.cardNextGrantOnly", {
        date: nextGrant.date,
        amount: compactAmount,
      }),
      tooltip: lines.join("\n"),
      tooltipLines: lines,
      urgency: "none",
      pendingCount: 0,
    };
  }

  if (expiry.unattributed_cu > 0.01) {
    const hint = t("cuExpiry.cardTooltipClickHint");
    return {
      configured: true,
      text: t("cuExpiry.cardUnattributedOnly", {
        cu: expiry.unattributed_cu.toFixed(2),
      }),
      tooltip: hint,
      tooltipLines: [hint],
      urgency: "none",
      pendingCount: 0,
    };
  }

  const fallbackHint = t("cuExpiry.cardTooltipClickHint");
  return {
    configured: true,
    text: t("cuExpiry.cardManageFallback"),
    tooltip: fallbackHint,
    tooltipLines: [fallbackHint],
    urgency: "none",
    pendingCount: 0,
  };
}

export function colabOneCuExpiryTimezonePayload(): {
  timezone?: string;
  utc_offset_seconds: number;
} {
  let tz = "";
  try {
    tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
  } catch {
    tz = "";
  }
  const offsetSec = -new Date().getTimezoneOffset() * 60;
  return tz
    ? { timezone: tz, utc_offset_seconds: offsetSec }
    : { utc_offset_seconds: offsetSec };
}

export function formatColabOneTodayLocalDate(nowMs: number = Date.now()): string {
  const d = new Date(nowMs);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}
