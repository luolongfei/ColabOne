import { afterEach, describe, expect, it, vi } from "vitest";
import {
  COLABONE_MOTION_OPTIONS,
  colabOneAntdWave,
  colabOneEffectiveMotion,
  colabOneMotionPreference,
  colabOneReducedMotion,
  isColabOneReducedMotion,
  parseColabOneMotionPreference,
  resolveColabOneMotion,
  setColabOneMotionPreference,
  syncColabOneSystemReducedMotion,
} from "./colabOneMotion";
import { COLABONE_MESSAGES, type ColabOneLocale } from "./i18n";

describe("colabOneMotion", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    setColabOneMotionPreference("full", { fromStorage: true });
  });

  it("defaults to full motion regardless of OS reduced-motion setting", () => {
    expect(parseColabOneMotionPreference(null)).toBe("full");
    expect(parseColabOneMotionPreference("")).toBe("full");
    expect(parseColabOneMotionPreference("unknown")).toBe("full");
    expect(parseColabOneMotionPreference("system")).toBe("system");
    expect(parseColabOneMotionPreference("reduce")).toBe("reduce");

    expect(resolveColabOneMotion("full", true)).toBe("full");
    expect(resolveColabOneMotion("full", false)).toBe("full");
    expect(resolveColabOneMotion("system", true)).toBe("reduce");
    expect(resolveColabOneMotion("system", false)).toBe("full");
    expect(resolveColabOneMotion("reduce", false)).toBe("reduce");
    expect(resolveColabOneMotion("reduce", true)).toBe("reduce");
  });

  it("updates reactive state, AntD wave toggle, and isColabOneReducedMotion consistently", () => {
    setColabOneMotionPreference("full", { fromStorage: true });
    expect(colabOneMotionPreference.value).toBe("full");
    expect(colabOneEffectiveMotion.value).toBe("full");
    expect(colabOneReducedMotion.value).toBe(false);
    expect(colabOneAntdWave.value).toEqual({ disabled: false });
    expect(isColabOneReducedMotion()).toBe(false);

    setColabOneMotionPreference("reduce", { fromStorage: true });
    expect(colabOneMotionPreference.value).toBe("reduce");
    expect(colabOneEffectiveMotion.value).toBe("reduce");
    expect(colabOneReducedMotion.value).toBe(true);
    expect(colabOneAntdWave.value).toEqual({ disabled: true });
    expect(isColabOneReducedMotion()).toBe(true);
  });

  it("re-syncs live OS reduced-motion state when switching to or querying system mode", () => {
    let osReduced = true;
    vi.stubGlobal("window", {
      matchMedia: () => ({ matches: osReduced }),
    });

    setColabOneMotionPreference("system", { fromStorage: true });
    expect(colabOneEffectiveMotion.value).toBe("reduce");
    expect(colabOneAntdWave.value).toEqual({ disabled: true });
    expect(isColabOneReducedMotion()).toBe(true);

    osReduced = false;
    expect(syncColabOneSystemReducedMotion()).toBe(false);
    expect(colabOneEffectiveMotion.value).toBe("full");
    expect(colabOneAntdWave.value).toEqual({ disabled: false });
    expect(isColabOneReducedMotion()).toBe(false);
  });

  it("exposes all three segmented options backed by all 6 locale catalogs without coupling colabOneMotion to i18n", () => {
    expect(COLABONE_MOTION_OPTIONS.map((o) => o.value)).toEqual([
      "full",
      "system",
      "reduce",
    ]);
    for (const locale of Object.keys(COLABONE_MESSAGES) as ColabOneLocale[]) {
      for (const option of COLABONE_MOTION_OPTIONS) {
        expect(COLABONE_MESSAGES[locale][option.labelKey].trim().length).toBeGreaterThan(0);
      }
    }
  });
});
