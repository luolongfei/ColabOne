import { describe, expect, it } from "vitest";
import {
  COLABONE_CU_PLAN_PRESETS,
  colabOneCuLotRemainingPercent,
  describeColabOneCuExpiryCard,
  formatColabOneCuCompactAmount,
  formatColabOneCuDaysLeft,
  formatColabOneCuDaysUntil,
  getColabOneCuPlanPresetCu,
} from "./colabOneCuExpiry";
import { setColabOneLocale } from "./i18n";
import type { ColabOneCuExpirySummary } from "./types";

describe("colabOneCuExpiry helpers", () => {
  it("resolves official preset monthly CU allotments", () => {
    expect(getColabOneCuPlanPresetCu("ultra_20x")).toBe(2000);
    expect(getColabOneCuPlanPresetCu("ultra_5x")).toBe(1000);
    expect(getColabOneCuPlanPresetCu("ai_pro")).toBe(200);
    expect(getColabOneCuPlanPresetCu("ai_plus")).toBe(50);
    expect(getColabOneCuPlanPresetCu("colab_pro_plus")).toBe(600);
    expect(getColabOneCuPlanPresetCu("colab_pro")).toBe(100);
    expect(getColabOneCuPlanPresetCu("none")).toBe(0);
    expect(getColabOneCuPlanPresetCu("custom")).toBeNull();
    expect(COLABONE_CU_PLAN_PRESETS.length).toBe(8);
  });

  it("renders unconfigured CTA cleanly", () => {
    setColabOneLocale("zh-CN");
    const view = describeColabOneCuExpiryCard(null);
    expect(view.configured).toBe(false);
    expect(view.urgency).toBe("none");
    expect(view.text).toContain("估算");
  });

  it("renders single-batch and multi-batch expiry summaries with urgency", () => {
    setColabOneLocale("zh-CN");
    const singleSummary: ColabOneCuExpirySummary = {
      configured: true,
      today_date: "2026-11-29",
      current_balance: 1612.05,
      active_batch_count: 1,
      unattributed_cu: 0,
      urgency: "healthy",
      next_expiring: {
        id: "plan:2026-11-08",
        source: "plan_backfill",
        grant_date: "2026-11-08",
        amount: 2000,
        remaining_cu: 1612.05,
        used_cu: 387.95,
        expires_date: "2027-02-06",
        days_left: 69,
        confirmed: false,
        calibrated: false,
        pending_verify: false,
        exhausted: false,
        urgency: "healthy",
      },
      next_grant: {
        date: "2026-12-08",
        amount: 2000,
        days_until: 9,
      },
      lots: [],
      pending_lots: [],
    };
    const singleView = describeColabOneCuExpiryCard(singleSummary);
    expect(singleView.configured).toBe(true);
    expect(singleView.urgency).toBe("healthy");
    expect(singleView.text).toContain("2027-02-06");
    expect(singleView.text).toContain("69");
    expect(singleView.tooltip).toContain("1612.05");
    expect(singleView.tooltip).toContain("2026-12-08");

    const criticalMulti: ColabOneCuExpirySummary = {
      ...singleSummary,
      active_batch_count: 2,
      urgency: "critical",
      next_expiring: {
        ...singleSummary.next_expiring!,
        expires_date: "2027-01-06",
        days_left: 2,
        urgency: "critical",
      },
    };
    const multiView = describeColabOneCuExpiryCard(criticalMulti);
    expect(multiView.urgency).toBe("critical");
    expect(multiView.text).toContain("最早");
    expect(multiView.text).toContain("2027-01-06");
  });

  it("escalates pending monthly verification to warning", () => {
    setColabOneLocale("en-US");
    const pendingSummary: ColabOneCuExpirySummary = {
      configured: true,
      today_date: "2026-12-08",
      active_batch_count: 0,
      unattributed_cu: 0,
      urgency: "none",
      lots: [],
      pending_lots: [
        {
          id: "plan:2026-12-08",
          source: "plan_scheduled",
          cycle_date: "2026-12-08",
          grant_date: "2026-12-08",
          amount: 2000,
          remaining_cu: 0,
          used_cu: 0,
          expires_date: "2027-03-08",
          days_left: 90,
          confirmed: false,
          calibrated: false,
          pending_verify: true,
          exhausted: false,
          urgency: "none",
        },
      ],
    };
    const view = describeColabOneCuExpiryCard(pendingSummary);
    expect(view.urgency).toBe("warning");
    expect(view.pendingCount).toBe(1);
    expect(view.text).toContain("1");
  });

  it("computes remaining percentages and day labels across boundary values", () => {
    setColabOneLocale("en-US");
    expect(formatColabOneCuDaysLeft(0)).toBe("Expires today");
    expect(formatColabOneCuDaysLeft(1)).toBe("Expires tomorrow");
    expect(formatColabOneCuDaysLeft(14)).toBe("14d left");
    expect(formatColabOneCuDaysUntil(0)).toBe("Expected today");
    expect(formatColabOneCuDaysUntil(1)).toBe("Tomorrow");
    expect(formatColabOneCuDaysUntil(9)).toBe("In 9d");
    expect(
      colabOneCuLotRemainingPercent({
        id: "a",
        source: "manual_topup",
        grant_date: "2026-11-08",
        amount: 2000,
        remaining_cu: 1612.05,
        used_cu: 387.95,
        expires_date: "2027-02-06",
        days_left: 69,
        confirmed: true,
        calibrated: false,
        pending_verify: false,
        exhausted: false,
        urgency: "healthy",
      }),
    ).toBe(81);
  });

  it("formats integer and fractional CU amounts cleanly and exposes structured tooltipLines", () => {
    expect(formatColabOneCuCompactAmount(2000)).toBe("2000");
    expect(formatColabOneCuCompactAmount(100.0)).toBe("100");
    expect(formatColabOneCuCompactAmount(12.5)).toBe("12.5");
    expect(formatColabOneCuCompactAmount(100.25)).toBe("100.25");
    expect(formatColabOneCuCompactAmount(0)).toBe("0");
    expect(formatColabOneCuCompactAmount(-5)).toBe("0");
    expect(formatColabOneCuCompactAmount(Number.NaN)).toBe("0");

    setColabOneLocale("en-US");
    const fractionalNextGrant: ColabOneCuExpirySummary = {
      configured: true,
      today_date: "2026-11-29",
      active_batch_count: 0,
      unattributed_cu: 0,
      urgency: "none",
      next_grant: {
        date: "2026-12-08",
        amount: 12.5,
        days_until: 9,
      },
      lots: [],
      pending_lots: [],
    };
    const view = describeColabOneCuExpiryCard(fractionalNextGrant);
    expect(view.text).toContain("12.5");
    expect(view.tooltipLines.length).toBe(2);
    expect(view.tooltipLines.join("\n")).toBe(view.tooltip);
  });
});
