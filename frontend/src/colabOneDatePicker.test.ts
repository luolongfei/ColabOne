import dayjs from "dayjs";
import localeData from "dayjs/plugin/localeData";
import { describe, expect, it, vi } from "vitest";
import { createRenderer, h, reactive, ssrContextKey, type Component } from "vue";
import ColabOneDatePicker from "./ColabOneDatePicker.vue";
import {
  isColabOneDateDisabled,
  isValidColabOneDateString,
  normalizeColabOneIsoDate,
} from "./colabOneDatePicker";

vi.mock("ant-design-vue", async (importOriginal) => {
  const actual = await importOriginal<typeof import("ant-design-vue")>();
  return {
    ...actual,
    DatePicker: {},
  };
});
vi.mock("@phosphor-icons/vue", () => ({ PhCalendarBlank: {} }));
import { buildColabOneTheme, COLABONE_Z_INDEX_POPUP } from "./colabOneTheme";
import {
  COLABONE_DAYJS_LOCALES,
  setColabOneLocale,
  type ColabOneLocale,
} from "./i18n";

dayjs.extend(localeData);

describe("colabOneDatePicker helpers", () => {
  it("normalizes valid ISO date keys and rejects malformed or impossible calendar dates", () => {
    expect(normalizeColabOneIsoDate("2026-11-29")).toBe("2026-11-29");
    expect(normalizeColabOneIsoDate("  2026-10-08  ")).toBe("2026-10-08");
    expect(normalizeColabOneIsoDate("2028-02-29")).toBe("2028-02-29");
    expect(normalizeColabOneIsoDate("2026-02-29")).toBe("");
    expect(normalizeColabOneIsoDate("2026-02-31")).toBe("");
    expect(normalizeColabOneIsoDate("2026-04-31")).toBe("");
    expect(normalizeColabOneIsoDate("2026-13-01")).toBe("");
    expect(normalizeColabOneIsoDate("11/29/2026")).toBe("");
    expect(normalizeColabOneIsoDate("")).toBe("");
    expect(normalizeColabOneIsoDate(null)).toBe("");

    expect(isValidColabOneDateString("2026-11-29")).toBe(true);
    expect(isValidColabOneDateString("2026-02-30")).toBe(false);
    expect(isValidColabOneDateString("2026/11/29", "YYYY/MM/DD")).toBe(true);
    expect(isValidColabOneDateString("2026/02/30", "YYYY/MM/DD")).toBe(false);
    expect(isValidColabOneDateString("   ")).toBe(false);
  });

  it("configures DatePicker theme tokens above modals in both light and dark modes", () => {
    for (const mode of ["light", "dark"] as const) {
      const cfg = buildColabOneTheme(mode, "zh-CN");
      expect(cfg.components?.DatePicker?.zIndexPopup).toBe(
        COLABONE_Z_INDEX_POPUP,
      );
      expect(cfg.components?.DatePicker?.borderRadius).toBe(10);
    }
  });

  it("enforces disableFuture, minDate, and maxDate inclusive calendar boundaries", () => {
    expect(
      isColabOneDateDisabled("2026-11-29", {
        disableFuture: true,
        todayDate: "2026-11-29",
      }),
    ).toBe(false);
    expect(
      isColabOneDateDisabled("2026-10-08", {
        disableFuture: true,
        todayDate: "2026-11-29",
      }),
    ).toBe(false);
    expect(
      isColabOneDateDisabled("2026-11-30", {
        disableFuture: true,
        todayDate: "2026-11-29",
      }),
    ).toBe(true);

    // Explicit min/max bounds
    expect(
      isColabOneDateDisabled("2026-01-01", {
        minDate: "2026-01-01",
        maxDate: "2026-12-31",
      }),
    ).toBe(false);
    expect(
      isColabOneDateDisabled("2025-12-31", {
        minDate: "2026-01-01",
        maxDate: "2026-12-31",
      }),
    ).toBe(true);
    expect(
      isColabOneDateDisabled("2027-01-01", {
        minDate: "2026-01-01",
        maxDate: "2026-12-31",
      }),
    ).toBe(true);

    // Combined disableFuture + maxDate picks tighter upper bound
    expect(
      isColabOneDateDisabled("2026-11-25", {
        disableFuture: true,
        todayDate: "2026-11-29",
        maxDate: "2026-11-20",
      }),
    ).toBe(true);
    expect(
      isColabOneDateDisabled("2026-11-30", {
        disableFuture: true,
        todayDate: "2026-11-29",
        maxDate: "2026-12-15",
      }),
    ).toBe(true);
  });

  it("keeps dayjs active locale registered and synchronized across all 6 UI locales", () => {
    const locales: ColabOneLocale[] = [
      "zh-CN",
      "zh-TW",
      "zh-HK",
      "en-US",
      "ja-JP",
      "ko-KR",
    ];
    for (const loc of locales) {
      setColabOneLocale(loc, { persist: false, syncNative: false });
      const expected = COLABONE_DAYJS_LOCALES[loc];
      expect(dayjs.locale()).toBe(expected);
      expect(dayjs.Ls[expected]).toBeDefined();
      const wd = dayjs().locale(expected).localeData().weekdaysMin();
      expect(wd).toHaveLength(7);
    }
    // Verify localized weekday labels actually match each language
    expect(dayjs().locale("zh-cn").localeData().weekdaysMin()[0]).toBe("日");
    expect(dayjs().locale("en").localeData().weekdaysMin()[0]).toBe("Su");
    expect(dayjs().locale("ja").localeData().weekdaysMin()[1]).toBe("月");
    expect(dayjs().locale("ko").localeData().weekdaysMin()[0]).toBe("일");
  });

  it("emits valueFormat from handleChange matching handleUpdateValue when format differs from valueFormat", () => {
    const renderer = createRenderer<object, object>({
      patchProp() {},
      insert() {},
      remove() {},
      createElement: () => ({}),
      createText: () => ({}),
      createComment: () => ({}),
      setText() {},
      setElementText() {},
      parentNode: () => null,
      nextSibling: () => null,
    });
    const emittedUpdate: string[] = [];
    const emittedChange: string[] = [];
    const props = reactive({
      format: "YYYY/MM/DD",
      valueFormat: "YYYY-MM-DD",
      "onUpdate:value": (v: string) => emittedUpdate.push(v),
      onChange: (v: string) => emittedChange.push(v),
    });
    const bare: Component = { ...ColabOneDatePicker, render: () => null };
    const app = renderer.createApp({ render: () => h(bare, props) });
    app.provide(ssrContextKey, { modules: new Set() });
    app.mount({});
    const setupState = (app as any)._instance.subTree.component.setupState;

    const sample = dayjs("2026-11-29");
    setupState.handleUpdateValue(sample);
    setupState.handleChange(sample, "2026/11/29");

    expect(emittedUpdate).toEqual(["2026-11-29"]);
    expect(emittedChange).toEqual(["2026-11-29"]);
    app.unmount();
  });
});
