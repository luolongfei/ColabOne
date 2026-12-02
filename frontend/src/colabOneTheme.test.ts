import { describe, expect, it } from "vitest";
import { theme } from "ant-design-vue";
import {
  COLABONE_BUTTON_RADIUS,
  COLABONE_CARD_RADIUS,
  COLABONE_PILL_RADIUS,
  COLABONE_UI_FONT_FAMILY,
  COLABONE_Z_INDEX_IMAGE_PREVIEW,
  COLABONE_Z_INDEX_POPCONFIRM,
  COLABONE_Z_INDEX_POPOVER,
  COLABONE_Z_INDEX_POPUP,
  COLABONE_Z_INDEX_TOOLTIP,
  buildColabOneTheme,
  colabOneLocale,
} from "./colabOneTheme";

describe("colabOneTheme", () => {
  it("uses standard defaultAlgorithm / darkAlgorithm without compactAlgorithm so desktop typography stays readable", () => {
    const light = buildColabOneTheme("light");
    const dark = buildColabOneTheme("dark");

    expect(light.algorithm).toBe(theme.defaultAlgorithm);
    expect(dark.algorithm).toBe(theme.darkAlgorithm);
    expect(light.token?.fontSize).toBeGreaterThanOrEqual(14);
    expect(dark.token?.fontSize).toBeGreaterThanOrEqual(14);
    expect(light.token?.controlHeight).toBeGreaterThanOrEqual(34);
  });

  it("uses ColabOne rounded cards, crisp buttons, and full capsule pills for segmented/tag controls", () => {
    expect(COLABONE_BUTTON_RADIUS).toBe(10);
    expect(COLABONE_PILL_RADIUS).toBe(9999);
    expect(COLABONE_CARD_RADIUS).toBe(16);

    for (const mode of ["light", "dark"] as const) {
      const cfg = buildColabOneTheme(mode);

      expect(cfg.components?.Button?.borderRadius).toBe(10);
      expect(cfg.components?.Button?.borderRadiusSM).toBe(8);
      expect(cfg.components?.Button?.borderRadiusLG).toBe(12);
      expect(cfg.components?.Button?.borderRadiusXS).toBe(6);

      expect(cfg.components?.Card?.borderRadiusLG).toBe(16);
      expect(cfg.components?.Modal?.borderRadiusLG).toBe(16);
      expect(cfg.components?.Segmented?.borderRadius).toBe(9999);
      expect(cfg.components?.Tag?.borderRadiusSM).toBe(9999);
      expect(cfg.components?.Menu?.radiusItem).toBe(9999);
    }
  });

  it("returns ColabOne light (#fafbfc) and deep obsidian dark (#0b0c0e) surface tokens", () => {
    const light = buildColabOneTheme("light");
    const dark = buildColabOneTheme("dark");

    expect(light.token?.colorPrimary).toBe("#3b82f6");
    expect(dark.token?.colorPrimary).toBe("#3b82f6");

    expect(light.token?.colorBgLayout).toBe("#fafbfc");
    expect(dark.token?.colorBgLayout).toBe("#0b0c0e");
    expect(light.token?.colorBgLayout).not.toBe(dark.token?.colorBgLayout);

    expect(light.token?.colorBgContainer).toBe("#ffffff");
    expect(dark.token?.colorBgContainer).toBe("#15161b");
    expect(light.token?.colorBgContainer).not.toBe(
      dark.token?.colorBgContainer,
    );

    expect(light.token?.colorBgElevated).toBe("#ffffff");
    expect(dark.token?.colorBgElevated).toBe("#1c1e26");

    expect(light.components?.Layout?.colorBgHeader).toBe("#fafbfc");
    expect(dark.components?.Layout?.colorBgHeader).toBe("#0b0c0e");
    expect(light.components?.Layout?.colorBgBody).toBe("#fafbfc");
    expect(dark.components?.Layout?.colorBgBody).toBe("#0b0c0e");
  });

  it("exports Chinese (zh-cn) ColabOne UI locale", () => {
    expect(colabOneLocale.locale).toBe("zh-cn");
  });

  it("uses bundled Sarasa UI SC as the primary Chinese-optimized UI typeface", () => {
    for (const mode of ["light", "dark"] as const) {
      const cfg = buildColabOneTheme(mode);
      expect(cfg.token?.fontFamily).toBe(COLABONE_UI_FONT_FAMILY);
      expect(cfg.token?.fontFamily?.startsWith('"Sarasa UI SC"')).toBe(true);
    }
  });

  it("uses pure Ant Design button click wave with theme-consistent colors and no active shrink", async () => {
    const fsSpecifier = "node:fs";
    const { readFileSync } = (await import(
      /* @vite-ignore */ fsSpecifier
    )) as {
      readFileSync: (path: URL, encoding: string) => string;
    };
    const css = readFileSync(new URL("./style.css", import.meta.url), "utf8");
    expect(css).not.toMatch(/\.ant-btn:active:not\(:disabled\)\s*\{[^}]*transform:\s*scale\(/s);
    expect(css).not.toContain(".ant-btn .ant-wave.wave-motion-appear");
    expect(css).toContain(".ant-btn-default:not(.ant-btn-dangerous) .ant-wave");
    expect(css).toContain(
      ':root[data-theme="dark"] .ant-btn-default:not(.ant-btn-dangerous) .ant-wave',
    );
    expect(css).toContain(".ant-btn.ant-btn-dangerous .ant-wave");
    expect(css).toContain(":active:not(:disabled):not(.ant-btn-loading)");
    expect(css).not.toContain("@media (prefers-reduced-motion: reduce)");
    expect(css).toMatch(
      /:root\[data-motion="reduce"\]\s+\.ant-wave\s*\{\s*display:\s*none;\s*\}/,
    );
  });

  it("stacks all Ant Design transient popups above every modal (<= 1160) and below toasts (1200)", () => {
    for (const mode of ["light", "dark"] as const) {
      const cfg = buildColabOneTheme(mode);
      const popoverZ = cfg.components?.Popover?.zIndexPopup ?? 0;
      const selectZ = cfg.components?.Select?.zIndexPopup ?? 0;
      const dropdownZ = cfg.components?.Dropdown?.zIndexPopup ?? 0;
      const datePickerZ = cfg.components?.DatePicker?.zIndexPopup ?? 0;
      const popconfirmZ = cfg.components?.Popconfirm?.zIndexPopup ?? 0;
      const tooltipZ = cfg.components?.Tooltip?.zIndexPopup ?? 0;
      const imageZ = cfg.components?.Image?.zIndexPopup ?? 0;

      expect(popoverZ).toBe(COLABONE_Z_INDEX_POPOVER);
      expect(selectZ).toBe(COLABONE_Z_INDEX_POPUP);
      expect(dropdownZ).toBe(COLABONE_Z_INDEX_POPUP);
      expect(datePickerZ).toBe(COLABONE_Z_INDEX_POPUP);
      expect(popconfirmZ).toBe(COLABONE_Z_INDEX_POPCONFIRM);
      expect(tooltipZ).toBe(COLABONE_Z_INDEX_TOOLTIP);
      expect(imageZ).toBe(COLABONE_Z_INDEX_IMAGE_PREVIEW);

      // Strictly above highest modal (1160) and below Toast host (1200)
      expect(popoverZ).toBeGreaterThan(1160);
      expect(selectZ).toBeGreaterThan(1160);
      expect(popconfirmZ).toBeGreaterThan(popoverZ);
      expect(tooltipZ).toBeGreaterThan(popconfirmZ);
      expect(imageZ).toBeLessThan(1200);
    }
  });
});
