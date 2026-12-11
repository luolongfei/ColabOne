import { test, expect, type Page, type Route } from "@playwright/test";

const IPHONE_SAFARI_UA =
  "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1";

async function json(route: Route, value: unknown) {
  await route.fulfill({ json: value });
}

function makeMobileShareSnapshot(locale: "zh-CN" | "en-US") {
  return {
    runtime: {
      state: "stopped",
      id: "",
      protocol: 7,
      capabilities: ["comfyui"],
      tasks: [],
      drive: { connected: false, mode: "disabled", pending: 0, error: "" },
      comfyui: {
        installed: false,
        running: false,
        state: "stopped",
        queue_running: 0,
        queue_pending: 0,
      },
    },
    share: {
      id: "mobile-safari-share",
      title: "",
      label: "Mobile Safari Share",
      workflow_ids: ["fashion-tryon-h3"],
      status: "active",
      paused: false,
      allow_gpu_use: true,
      allow_gpu_start: true,
      cu_limit: 20,
      cu_used: 3.45,
      allowed_gpus: ["T4", "L4"],
      idle_minutes: 30,
      release_mode: "idle",
      allow_external_api: true,
      allow_download_output: true,
      allow_delete_output: true,
      allow_drive_export: false,
      active_task_count: 0,
      owns_active_gpu: false,
    },
    ai_providers: {
      openai: {
        configured: false,
        base_url: "https://api.openai.com/v1",
        text_model: "gpt-6-luna",
        image_model: "gpt-image-2.6-sunburst",
        key_preview: "",
      },
      volcengine: {
        configured: false,
        base_url: "https://ark.cn-beijing.volces.com/api/v3",
        image_model: "doubao-seedream-5-5-261028",
        key_preview: "",
      },
    },
    models: [],
    workflows: [
      {
        id: "fashion-tryon-h3",
        name: "AI 服装模特试穿",
        description: "上传模特和服装照片，自动生成多姿势影棚级试穿大片。",
        source: "builtin",
        builtin_kind: "fashion_tryon",
        fields: [],
        node_count: 1,
        min_vram_mib: 21504,
        estimated_disk_gb: 18,
      },
    ],
    tts_engines: [],
    comfy_outputs: [],
    settings: { gpu: "L4", idle_minutes: 30, locale },
    account: {
      logged_in: true,
      email: "fixture@example.invalid",
      balance: 84.62,
      rate: 0,
    },
    setup: { colab: true, drive: false, drive_headless: false, hf: true },
    instances: [],
    active_endpoint: "",
    monitor_endpoint: "",
    operation: null,
    error: "",
    logs: [],
    activity: [],
  };
}

function makeMobileWebSnapshot() {
  return {
    runtime: {
      state: "stopped",
      id: "",
      protocol: 7,
      capabilities: ["comfyui"],
      tasks: [],
      drive: { connected: false, mode: "disabled", pending: 0, error: "" },
      comfyui: {
        installed: false,
        running: false,
        state: "stopped",
        queue_running: 0,
        queue_pending: 0,
      },
    },
    models: [],
    workflows: [
      {
        id: "fashion-tryon-h3",
        name: "AI 服装模特试穿",
        description: "上传模特和服装照片，自动生成多姿势影棚级试穿大片。",
        source: "builtin",
        builtin_kind: "fashion_tryon",
        fields: [],
        node_count: 1,
        min_vram_mib: 21504,
      },
      {
        id: "digital-human-v1",
        name: "AI 数字人播报与音色克隆",
        description: "输入脚本文案或上传参考音频，驱动数字人高清口型同步视频。",
        source: "builtin",
        builtin_kind: "digital_human",
        fields: [],
        node_count: 1,
        min_vram_mib: 12288,
      },
    ],
    tts_engines: [],
    comfy_outputs: [],
    settings: {
      gpu: "T4",
      idle_minutes: 30,
      locale: "zh-CN",
      comfy_show_studio_tab: true,
      comfy_show_builtin_workflows: true,
    },
    account: {
      logged_in: true,
      email: "alex.developer@example.invalid",
      balance: 84.62,
      rate: 0,
      cu_expiry: {
        plan_tier: "ultra_20x",
        monthly_allowance: 2000,
        billing_anchor_date: "2026-01-15",
        auto_renew: false,
        lots: [],
      },
    },
    setup: { colab: true, drive: true, drive_headless: true, hf: true },
    instances: [],
    active_endpoint: "",
    monitor_endpoint: "",
    operation: null,
    error: "",
    logs: [],
    activity: [],
  };
}

async function mockWorkflowSharePage(page: Page, locale: "zh-CN" | "en-US") {
  const snapshot = makeMobileShareSnapshot(locale);
  await page.addInitScript((loc) => {
    try {
      localStorage.setItem("colabone.locale", loc);
    } catch {
      // Ignore storage failures.
    }
  }, locale);

  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/share/capabilities") {
      await json(route, {
        runtime: "web-share",
        version: "0.1.38",
        share_id: "mobile-safari-share",
        title: "",
        allowed_workflow_ids: ["fashion-tryon-h3"],
        allow_external_api: true,
        allow_gpu_use: true,
        allow_gpu_start: true,
        paused: false,
        can_download_output: true,
        can_delete_output: true,
        can_export_to_host_drive: false,
      });
    } else if (path === "/api/share/snapshot") {
      await json(route, snapshot);
    } else if (path === "/api/share/command") {
      const body = route.request().postDataJSON() as { action?: string };
      if (body?.action === "ai.providers.get") {
        await json(route, { ok: true, providers: snapshot.ai_providers });
      } else {
        await json(route, { ok: true });
      }
    } else {
      await json(route, { ok: true });
    }
  });
}

for (const locale of ["zh-CN", "en-US"] as const) {
  test(`mobile Safari workflow share header, AI provider modal layout, and dropdown close guard (${locale})`, async ({
    browser,
  }) => {
    const ctx = await browser.newContext({
      viewport: { width: 375, height: 667 },
      hasTouch: true,
      isMobile: true,
      locale,
      userAgent: IPHONE_SAFARI_UA,
    });
    try {
      const page = await ctx.newPage();
      await mockWorkflowSharePage(page, locale);
      await page.goto("/share");

      const apiBtn = page.getByTestId("workflow-share-api-config-btn");
      await expect(apiBtn).toBeVisible();
      await expect(page.getByTestId("workflow-share-status-pill")).toBeVisible();

      // 1. Mobile header: brand group, status pill, and icon API button must not overflow or collide.
      const headerAudit = await page.evaluate(() => {
        const vw = window.innerWidth;
        const brandGroup = document.querySelector<HTMLElement>(".co-share-brand-group");
        const statusPill = document.querySelector<HTMLElement>(".co-share-status-pill");
        const apiButton = document.querySelector<HTMLElement>(
          '[data-testid="workflow-share-api-config-btn"]',
        );
        const docOverflow = document.documentElement.scrollWidth - vw;
        const brandRect = brandGroup?.getBoundingClientRect();
        const statusRect = statusPill?.getBoundingClientRect();
        const apiRect = apiButton?.getBoundingClientRect();
        return {
          docOverflow,
          brandOverflow: brandGroup ? brandGroup.scrollWidth - brandGroup.clientWidth : -1,
          apiWidth: apiRect ? Math.round(apiRect.width) : -1,
          apiRight: apiRect ? Math.round(apiRect.right) : -1,
          statusOverlapsApi:
            statusRect && apiRect ? statusRect.right > apiRect.left + 1 : true,
          brandOverlapsApi:
            brandRect && apiRect ? brandRect.right > apiRect.left + 1 : true,
          vw,
        };
      });
      expect(headerAudit.docOverflow).toBeLessThanOrEqual(1);
      expect(headerAudit.brandOverflow).toBeLessThanOrEqual(1);
      expect(headerAudit.apiWidth).toBeLessThanOrEqual(38);
      expect(headerAudit.apiRight).toBeLessThanOrEqual(headerAudit.vw);
      expect(headerAudit.statusOverlapsApi).toBe(false);
      expect(headerAudit.brandOverlapsApi).toBe(false);

      // 2. Open AI Provider Config Modal: verify viewport fit, stacked left-aligned tabs, and no overflow.
      await apiBtn.click();
      const modalBody = page.getByTestId("ai-provider-config-modal");
      await expect(modalBody).toBeVisible();

      const modalAudit = await page.evaluate(() => {
        const vw = window.innerWidth;
        const vh = window.innerHeight;
        const modalContent = document.querySelector<HTMLElement>(
          ".co-ai-provider-modal-wrap .ant-modal-content",
        );
        const tabsWrap = document.querySelector<HTMLElement>(".co-aip-tabs");
        const tabs = Array.from(document.querySelectorAll<HTMLElement>(".co-aip-tab"));
        const inputs = Array.from(
          document.querySelectorAll<HTMLElement>(
            ".co-ai-provider-modal-wrap input:not([type='checkbox']):not([type='radio'])",
          ),
        );
        const mcRect = modalContent?.getBoundingClientRect();
        return {
          docOverflow: document.documentElement.scrollWidth - vw,
          modalTop: mcRect ? Math.round(mcRect.top) : -1,
          modalBottom: mcRect ? Math.round(mcRect.bottom) : -1,
          modalRight: mcRect ? Math.round(mcRect.right) : -1,
          vh,
          vw,
          tabsOverflow: tabsWrap ? tabsWrap.scrollWidth - tabsWrap.clientWidth : -1,
          tabCount: tabs.length,
          tabsStackedVertically:
            tabs.length >= 2
              ? tabs[1].getBoundingClientRect().top >=
                tabs[0].getBoundingClientRect().bottom - 1
              : false,
          tabMaxOverflow: Math.max(
            0,
            ...tabs.map((el) => el.scrollWidth - el.clientWidth),
          ),
          tabAligns: tabs.map((el) => getComputedStyle(el).textAlign),
          minInputFontSize: Math.min(
            ...inputs.map((el) => parseFloat(getComputedStyle(el).fontSize) || 0),
          ),
        };
      });
      expect(modalAudit.docOverflow).toBeLessThanOrEqual(1);
      expect(modalAudit.modalTop).toBeGreaterThanOrEqual(0);
      expect(modalAudit.modalRight).toBeLessThanOrEqual(modalAudit.vw);
      expect(modalAudit.modalBottom).toBeLessThanOrEqual(modalAudit.vh);
      expect(modalAudit.tabsOverflow).toBeLessThanOrEqual(1);
      expect(modalAudit.tabCount).toBe(2);
      expect(modalAudit.tabsStackedVertically).toBe(true);
      expect(modalAudit.tabMaxOverflow).toBeLessThanOrEqual(1);
      for (const align of modalAudit.tabAligns) {
        expect(["left", "start"]).toContain(align);
      }
      expect(modalAudit.minInputFontSize).toBeGreaterThanOrEqual(16);

      // 3. Open Select dropdown, select option to close, verify inert state + unobstructed Save button + reopen.
      const modelSelect = modalBody.locator(".ant-select").first();
      await modelSelect.click();
      const dropdown = page.locator(".ant-select-dropdown").first();
      await expect(dropdown).toBeVisible();

      const openDropdownAudit = await page.evaluate(() => {
        const dd = document.querySelector<HTMLElement>(".ant-select-dropdown");
        if (!dd) return null;
        const rect = dd.getBoundingClientRect();
        const cs = getComputedStyle(dd);
        return {
          right: Math.round(rect.right),
          vw: window.innerWidth,
          pointerEvents: cs.pointerEvents,
          visibility: cs.visibility,
        };
      });
      expect(openDropdownAudit).not.toBeNull();
      expect(openDropdownAudit!.right).toBeLessThanOrEqual(openDropdownAudit!.vw);
      expect(openDropdownAudit!.pointerEvents).toBe("auto");
      expect(openDropdownAudit!.visibility).toBe("visible");

      // Pick second model option so dropdown closes naturally.
      await dropdown.locator(".ant-select-item-option").nth(1).click();
      await expect(dropdown).toBeHidden();

      // Verify closed popup is inert (pointer-events: none, visibility: hidden), root scroll is 0,
      // and Save button is unobstructed under document.elementFromPoint.
      const saveBtn = modalBody.locator(".co-aip-actions .ant-btn-primary");
      await saveBtn.scrollIntoViewIfNeeded();
      await expect.poll(async () => {
        return page.evaluate(() => {
          const dd = document.querySelector<HTMLElement>(".ant-select-dropdown");
          const btn = document.querySelector<HTMLElement>(
            '[data-testid="ai-provider-config-modal"] .co-aip-actions .ant-btn-primary',
          );
          if (!dd || !btn) return null;
          const ddStyle = getComputedStyle(dd);
          const btnRect = btn.getBoundingClientRect();
          const hit = document.elementFromPoint(
            btnRect.left + btnRect.width / 2,
            btnRect.top + btnRect.height / 2,
          );
          return {
            pointerEvents: ddStyle.pointerEvents,
            visibility: ddStyle.visibility,
            scrollY: window.scrollY,
            hitIsSaveBtn: Boolean(hit && (hit === btn || btn.contains(hit))),
            btnRight: Math.round(btnRect.right),
            vw: window.innerWidth,
          };
        });
      }).toEqual({
        pointerEvents: "none",
        visibility: "hidden",
        scrollY: 0,
        hitIsSaveBtn: true,
        btnRight: expect.any(Number),
        vw: 375,
      });

      const actionsRight = await page.evaluate(() => {
        const actions = document.querySelector<HTMLElement>(".co-aip-actions");
        if (!actions) return 9999;
        return Math.round(actions.getBoundingClientRect().right);
      });
      expect(actionsRight).toBeLessThanOrEqual(375);

      // Reopen Select a second time to prove Safari inert override is cleanly released.
      await modelSelect.scrollIntoViewIfNeeded();
      await modelSelect.click();
      await expect(dropdown).toBeVisible();
      const reopenedStyle = await page.evaluate(() => {
        const dd = document.querySelector<HTMLElement>(".ant-select-dropdown");
        if (!dd) return null;
        const cs = getComputedStyle(dd);
        return { pointerEvents: cs.pointerEvents, visibility: cs.visibility };
      });
      expect(reopenedStyle).toEqual({
        pointerEvents: "auto",
        visibility: "visible",
      });
      // Close the reopened Select by picking the first option (without closing the modal).
      await dropdown.locator(".ant-select-item-option").first().click();
      await expect(dropdown).toBeHidden();

      // 4. Switch to OpenAI tab and confirm 2-field selects stack with zero overflow.
      await modalBody.locator(".co-aip-tab").nth(1).scrollIntoViewIfNeeded();
      await modalBody.locator(".co-aip-tab").nth(1).click();
      const openaiAudit = await page.evaluate(() => {
        const vw = window.innerWidth;
        const row = document.querySelector<HTMLElement>(".co-aip-field-row");
        const fields = row
          ? Array.from(row.querySelectorAll<HTMLElement>(":scope > .co-aip-field"))
          : [];
        return {
          docOverflow: document.documentElement.scrollWidth - vw,
          rowOverflow: row ? row.scrollWidth - row.clientWidth : -1,
          stackedVertically:
            fields.length >= 2
              ? fields[1].getBoundingClientRect().top >=
                fields[0].getBoundingClientRect().bottom - 1
              : false,
        };
      });
      expect(openaiAudit.docOverflow).toBeLessThanOrEqual(1);
      expect(openaiAudit.rowOverflow).toBeLessThanOrEqual(1);
      expect(openaiAudit.stackedVertically).toBe(true);

      // 5. Close modal and verify LanguageSwitcher <ADropdown> opens, closes cleanly, and reopens.
      await page.locator(".co-ai-provider-modal-wrap .ant-modal-close").click();
      await expect(modalBody).toBeHidden();

      const localeTrigger = page.getByTestId("topbar-locale-trigger");
      await expect(localeTrigger).toBeVisible();
      await localeTrigger.click();
      const localeMenu = page.locator(".co-locale-dropdown .co-locale-menu");
      await expect(localeMenu).toBeVisible();
      const dropdownOpenAudit = await page.evaluate(() => {
        const dd = document.querySelector<HTMLElement>(".co-locale-dropdown");
        if (!dd) return null;
        const rect = dd.getBoundingClientRect();
        const cs = getComputedStyle(dd);
        return {
          right: Math.round(rect.right),
          vw: window.innerWidth,
          pointerEvents: cs.pointerEvents,
          visibility: cs.visibility,
        };
      });
      expect(dropdownOpenAudit).not.toBeNull();
      expect(dropdownOpenAudit!.right).toBeLessThanOrEqual(dropdownOpenAudit!.vw);
      expect(dropdownOpenAudit!.pointerEvents).toBe("auto");
      expect(dropdownOpenAudit!.visibility).toBe("visible");

      // Pick the current locale to close cleanly and ensure underlying API button is unobstructed.
      await localeMenu.locator(`.co-locale-menu-item[data-locale="${locale}"]`).click();
      await expect(localeMenu).toBeHidden();
      const afterLocaleHit = await page.evaluate(() => {
        const btn = document.querySelector<HTMLElement>(
          '[data-testid="workflow-share-api-config-btn"]',
        );
        if (!btn) return false;
        const r = btn.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return Boolean(hit && (hit === btn || btn.contains(hit)));
      });
      expect(afterLocaleHit).toBe(true);

      // Reopen locale dropdown to confirm destroyPopupOnHide + guard reopen cleanly.
      await localeTrigger.click();
      await expect(localeMenu).toBeVisible();
      await localeMenu.locator(`.co-locale-menu-item[data-locale="${locale}"]`).click();
      await expect(localeMenu).toBeHidden();
    } finally {
      await ctx.close();
    }
  });
}

test("mobile Safari web console modals fit 375x667 viewport with 16px touch inputs, datepicker guard, and clipped brand selects", async ({
  browser,
}) => {
  const ctx = await browser.newContext({
    viewport: { width: 375, height: 667 },
    hasTouch: true,
    isMobile: true,
    locale: "zh-CN",
    userAgent: IPHONE_SAFARI_UA,
  });
  try {
    const page = await ctx.newPage();
    const snapshot = makeMobileWebSnapshot();

    await page.route("**/api/**", async (route) => {
      const path = new URL(route.request().url()).pathname;
      if (path === "/api/web/capabilities") {
        await json(route, {
          runtime: "web",
          version: "0.1.38",
          can_manage_workflow_shares: true,
          can_manage_web_console: false,
          can_download_output: true,
        });
      } else if (path === "/api/snapshot") {
        await json(route, snapshot);
      } else if (path === "/api/workflow-shares") {
        await json(route, {
          active_count: 0,
          total_active_sessions: 0,
          shares: [],
        });
      } else if (path === "/api/output-shares") {
        await json(route, {
          active_count: 0,
          total_active_sessions: 0,
          shares: [],
          items: [],
        });
      } else if (path.startsWith("/api/telemetry")) {
        await json(route, { samples: [] });
      } else {
        await json(route, { ok: true });
      }
    });

    await page.goto("/");

    // 1. Open CU Expiry Modal: verify viewport fit, brand-icon Select ellipsis, and >= 16px datepicker input.
    const cuExpiryBtn = page.getByTestId("billing-cu-expiry-trigger");
    await expect(cuExpiryBtn).toBeVisible();
    await cuExpiryBtn.click();
    const cuModal = page.locator(".co-cu-expiry-modal-wrap .ant-modal-content");
    await expect(cuModal).toBeVisible();

    const cuAudit = await page.evaluate(() => {
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const mc = document.querySelector<HTMLElement>(
        ".co-cu-expiry-modal-wrap .ant-modal-content",
      );
      const sel = document.querySelector<HTMLElement>(
        ".co-cu-expiry-modal-wrap .ant-select-selector",
      );
      const brandLabel = document.querySelector<HTMLElement>(
        ".co-cu-expiry-modal-wrap .co-brand-inline-opt",
      );
      const arrow = document.querySelector<HTMLElement>(
        ".co-cu-expiry-modal-wrap .ant-select-arrow",
      );
      const dateInput = document.querySelector<HTMLElement>(
        "#co-ce-plan-start-date",
      );
      const mcRect = mc?.getBoundingClientRect();
      const brandRect = brandLabel?.getBoundingClientRect();
      const arrowRect = arrow?.getBoundingClientRect();
      return {
        docOverflow: document.documentElement.scrollWidth - vw,
        modalBottom: mcRect ? Math.round(mcRect.bottom) : -1,
        modalRight: mcRect ? Math.round(mcRect.right) : -1,
        vh,
        vw,
        selectorOverflow: sel ? sel.scrollWidth - sel.clientWidth : -1,
        brandOverlapsArrow:
          brandRect && arrowRect ? brandRect.right > arrowRect.left + 2 : false,
        dateInputFontSize: dateInput
          ? parseFloat(getComputedStyle(dateInput).fontSize)
          : 0,
      };
    });
    expect(cuAudit.docOverflow).toBeLessThanOrEqual(1);
    expect(cuAudit.modalRight).toBeLessThanOrEqual(cuAudit.vw);
    expect(cuAudit.modalBottom).toBeLessThanOrEqual(cuAudit.vh);
    expect(cuAudit.selectorOverflow).toBeLessThanOrEqual(1);
    expect(cuAudit.brandOverlapsArrow).toBe(false);
    expect(cuAudit.dateInputFontSize).toBeGreaterThanOrEqual(16);

    // Open ColabOneDatePicker inside CU Expiry Modal, verify bounded width, pick a day, verify inert close, and reopen.
    const dateInputLoc = page.locator("#co-ce-plan-start-date");
    await dateInputLoc.scrollIntoViewIfNeeded();
    await dateInputLoc.click();
    const pickerDropdown = page.locator(".ant-picker-dropdown").first();
    await expect(pickerDropdown).toBeVisible();
    const pickerOpenAudit = await page.evaluate(() => {
      const dd = document.querySelector<HTMLElement>(".ant-picker-dropdown");
      if (!dd) return null;
      const r = dd.getBoundingClientRect();
      const cs = getComputedStyle(dd);
      return {
        left: Math.round(r.left),
        right: Math.round(r.right),
        vw: window.innerWidth,
        pointerEvents: cs.pointerEvents,
        visibility: cs.visibility,
      };
    });
    expect(pickerOpenAudit).not.toBeNull();
    expect(pickerOpenAudit!.left).toBeGreaterThanOrEqual(0);
    expect(pickerOpenAudit!.right).toBeLessThanOrEqual(pickerOpenAudit!.vw);
    expect(pickerOpenAudit!.pointerEvents).toBe("auto");
    expect(pickerOpenAudit!.visibility).toBe("visible");

    await pickerDropdown
      .locator(".ant-picker-cell-in-view:not(.ant-picker-cell-disabled)")
      .first()
      .click();
    await expect(pickerDropdown).toBeHidden();
    await expect.poll(async () =>
      page.evaluate(() => {
        const dd = document.querySelector<HTMLElement>(".ant-picker-dropdown");
        if (!dd) return { pointerEvents: "none", visibility: "hidden" };
        const cs = getComputedStyle(dd);
        return { pointerEvents: cs.pointerEvents, visibility: cs.visibility };
      }),
    ).toEqual({ pointerEvents: "none", visibility: "hidden" });

    // Reopen DatePicker to confirm overrides release cleanly.
    await dateInputLoc.click();
    await expect(pickerDropdown).toBeVisible();
    await pickerDropdown.locator(".ant-picker-today-btn").click();
    await expect(pickerDropdown).toBeHidden();

    await page.locator(".co-cu-expiry-modal-wrap .ant-modal-close").click();
    await expect(cuModal).toBeHidden();

    // 2. Navigate to ComfyUI tab and open Workflow Share Modal: must stay inside 375x667 viewport.
    await page
      .getByTestId("mobile-bottom-nav")
      .getByRole("button", { name: "ComfyUI" })
      .click();
    await page.getByTestId("comfy-share-workflows-btn").click();
    const wsModal = page.locator(
      ".co-workflow-share-modal-wrap .ant-modal-content",
    );
    await expect(wsModal).toBeVisible();

    const wsAudit = await page.evaluate(() => {
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const mc = document.querySelector<HTMLElement>(
        ".co-workflow-share-modal-wrap .ant-modal-content",
      );
      const mcRect = mc?.getBoundingClientRect();
      return {
        docOverflow: document.documentElement.scrollWidth - vw,
        modalTop: mcRect ? Math.round(mcRect.top) : -1,
        modalBottom: mcRect ? Math.round(mcRect.bottom) : -1,
        modalRight: mcRect ? Math.round(mcRect.right) : -1,
        vh,
        vw,
      };
    });
    expect(wsAudit.docOverflow).toBeLessThanOrEqual(1);
    expect(wsAudit.modalTop).toBeGreaterThanOrEqual(0);
    expect(wsAudit.modalRight).toBeLessThanOrEqual(wsAudit.vw);
    expect(wsAudit.modalBottom).toBeLessThanOrEqual(wsAudit.vh);
  } finally {
    await ctx.close();
  }
});

test("desktop 1280x850 preserves two-column AI provider modal layout and normal select behavior", async ({
  page,
}) => {
  await mockWorkflowSharePage(page, "zh-CN");
  await page.goto("/share");
  const apiBtn = page.getByTestId("workflow-share-api-config-btn");
  await expect(apiBtn).toBeVisible();
  await apiBtn.click();

  const modalBody = page.getByTestId("ai-provider-config-modal");
  await expect(modalBody).toBeVisible();

  const desktopAudit = await page.evaluate(() => {
    const tabs = Array.from(document.querySelectorAll<HTMLElement>(".co-aip-tab"));
    const clearBtn = document.querySelector<HTMLElement>(".co-aip-actions > .ant-btn");
    const saveBtn = document.querySelector<HTMLElement>(
      ".co-aip-actions-right .ant-btn-primary",
    );
    return {
      tabsSideBySide:
        tabs.length >= 2
          ? Math.abs(
              tabs[0].getBoundingClientRect().top -
                tabs[1].getBoundingClientRect().top,
            ) < 4
          : false,
      actionsSingleRow:
        clearBtn && saveBtn
          ? Math.abs(
              clearBtn.getBoundingClientRect().top -
                saveBtn.getBoundingClientRect().top,
            ) < 6
          : false,
    };
  });
  expect(desktopAudit.tabsSideBySide).toBe(true);
  expect(desktopAudit.actionsSingleRow).toBe(true);

  // Switch to OpenAI tab and confirm 2-column selects remain side by side on desktop.
  await modalBody.locator(".co-aip-tab").nth(1).click();
  const openaiDesktopSideBySide = await page.evaluate(() => {
    const fields = Array.from(
      document.querySelectorAll<HTMLElement>(".co-aip-field-row > .co-aip-field"),
    );
    return (
      fields.length >= 2 &&
      Math.abs(
        fields[0].getBoundingClientRect().top -
          fields[1].getBoundingClientRect().top,
      ) < 4
    );
  });
  expect(openaiDesktopSideBySide).toBe(true);

  // Verify desktop Select open, choose, close, and reopen works smoothly.
  const firstSelect = modalBody.locator(".ant-select").first();
  await firstSelect.click();
  const dd = page.locator(".ant-select-dropdown").first();
  await expect(dd).toBeVisible();
  await dd.locator(".ant-select-item-option").nth(1).click();
  await expect(dd).toBeHidden();
  await firstSelect.click();
  await expect(dd).toBeVisible();

  // Verify desktop fine-pointer scrollbar activator still sets data-scrolling="true" on scroll.
  const desktopDataScrolling = await page.evaluate(() => {
    const scroll = document.querySelector<HTMLElement>(".co-share-scroll");
    if (!scroll) return null;
    scroll.dispatchEvent(new Event("scroll", { bubbles: false }));
    return scroll.getAttribute("data-scrolling");
  });
  expect(desktopDataScrolling).toBe("true");
});

test("landscape iPhone Safari 844x390 clamps AI provider modal cleanly inside 390px height", async ({
  browser,
}) => {
  const ctx = await browser.newContext({
    viewport: { width: 844, height: 390 },
    hasTouch: true,
    isMobile: true,
    locale: "zh-CN",
    userAgent: IPHONE_SAFARI_UA,
  });
  try {
    const page = await ctx.newPage();
    await mockWorkflowSharePage(page, "zh-CN");
    await page.goto("/share");
    const apiBtn = page.getByTestId("workflow-share-api-config-btn");
    await expect(apiBtn).toBeVisible();
    await apiBtn.click();

    const modalBody = page.getByTestId("ai-provider-config-modal");
    await expect(modalBody).toBeVisible();

    const landscapeAudit = await page.evaluate(() => {
      const mc = document.querySelector<HTMLElement>(
        ".co-ai-provider-modal-wrap .ant-modal-content",
      );
      const r = mc?.getBoundingClientRect();
      return {
        docOverflow: document.documentElement.scrollWidth - window.innerWidth,
        modalTop: r ? Math.round(r.top) : -1,
        modalBottom: r ? Math.round(r.bottom) : -1,
        vh: window.innerHeight,
      };
    });
    expect(landscapeAudit.docOverflow).toBeLessThanOrEqual(1);
    expect(landscapeAudit.modalTop).toBeGreaterThanOrEqual(0);
    expect(landscapeAudit.modalBottom).toBeLessThanOrEqual(landscapeAudit.vh);

    const saveBtn = modalBody.locator(".co-aip-actions .ant-btn-primary");
    await saveBtn.scrollIntoViewIfNeeded();
    await expect(saveBtn).toBeVisible();
  } finally {
    await ctx.close();
  }
});

test("iOS WebKit / Telegram in-app browser share shells avoid sticky+backdrop-filter scroll tile tearing", async ({
  browser,
}) => {
  const ctx = await browser.newContext({
    viewport: { width: 393, height: 852 },
    hasTouch: true,
    isMobile: true,
    locale: "zh-CN",
    userAgent: IPHONE_SAFARI_UA,
  });
  try {
    const page = await ctx.newPage();
    await mockWorkflowSharePage(page, "zh-CN");
    await page.goto("/share");

    const startGpuBtn = page.getByTestId("workflow-share-gpu-start-btn");
    const idleSelect = page.getByTestId("workflow-share-idle-select");
    await expect(startGpuBtn).toBeVisible();
    await expect(idleSelect).toBeVisible();

    const shareShellAudit = await page.evaluate(() => {
      const shell = document.querySelector<HTMLElement>(".co-share-shell");
      const header = document.querySelector<HTMLElement>(".co-share-header");
      const scroll = document.querySelector<HTMLElement>(".co-share-scroll");
      const ambient = document.querySelector<HTMLElement>(".co-share-ambient");
      const shellCs = shell ? getComputedStyle(shell) : null;
      const headerCs = header ? getComputedStyle(header) : null;
      const scrollCs = scroll ? getComputedStyle(scroll) : null;
      const headerRect = header?.getBoundingClientRect();
      const scrollRect = scroll?.getBoundingClientRect();
      return {
        hasAmbientNode: Boolean(ambient),
        shellOverflowY: shellCs?.overflowY || "",
        shellIsolation: shellCs?.isolation || "",
        headerPosition: headerCs?.position || "",
        headerBackdropFilter: headerCs?.backdropFilter || "",
        scrollOverflowY: scrollCs?.overflowY || "",
        scrollZIndex: scrollCs?.zIndex || "",
        scrollBackgroundAttachment: scrollCs?.backgroundAttachment || "",
        headerPinnedAboveScroll:
          Boolean(headerRect && scrollRect) &&
          Math.round(headerRect!.top) === 0 &&
          Math.round(scrollRect!.top) >= Math.round(headerRect!.bottom) - 1,
        headerContainsScroll: Boolean(scroll && header && scroll.contains(header)),
      };
    });

    expect(shareShellAudit.hasAmbientNode).toBe(false);
    expect(shareShellAudit.shellOverflowY).toBe("hidden");
    expect(shareShellAudit.shellIsolation).toBe("auto");
    expect(shareShellAudit.headerPosition).not.toBe("sticky");
    expect(shareShellAudit.headerBackdropFilter).toBe("none");
    expect(shareShellAudit.scrollOverflowY).toBe("auto");
    expect(shareShellAudit.scrollZIndex).toBe("auto");
    expect(shareShellAudit.scrollBackgroundAttachment).toContain("local");
    expect(shareShellAudit.headerPinnedAboveScroll).toBe(true);
    expect(shareShellAudit.headerContainsScroll).toBe(false);

    // Simulate swiping down and back up inside the dedicated scroll viewport
    // (the exact Telegram iOS WKWebView gesture that previously tore GPU tiles).
    const scrollResult = await page.evaluate(async () => {
      const scroll = document.querySelector<HTMLElement>(".co-share-scroll");
      const header = document.querySelector<HTMLElement>(".co-share-header");
      const startBtn = document.querySelector<HTMLElement>(
        '[data-testid="workflow-share-gpu-start-btn"]',
      );
      const idleSel = document.querySelector<HTMLElement>(
        '[data-testid="workflow-share-idle-select"]',
      );
      if (!scroll || !header || !startBtn || !idleSel) return null;

      const maxScroll = Math.max(0, scroll.scrollHeight - scroll.clientHeight);
      scroll.scrollTop = Math.min(180, maxScroll);
      scroll.dispatchEvent(new Event("scroll", { bubbles: false }));
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      const headerTopDuringScroll = Math.round(header.getBoundingClientRect().top);
      const dataScrollingDuringScroll = scroll.getAttribute("data-scrolling");

      scroll.scrollTop = 0;
      scroll.dispatchEvent(new Event("scroll", { bubbles: false }));
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));

      const btnRect = startBtn.getBoundingClientRect();
      const selRect = idleSel.getBoundingClientRect();
      const btnHit = document.elementFromPoint(
        btnRect.left + btnRect.width / 2,
        btnRect.top + btnRect.height / 2,
      );
      const selHit = document.elementFromPoint(
        selRect.left + selRect.width / 2,
        selRect.top + selRect.height / 2,
      );
      return {
        windowScrollY: window.scrollY,
        headerTopDuringScroll,
        dataScrollingDuringScroll,
        btnUnobstructed: Boolean(btnHit && startBtn.contains(btnHit)),
        selUnobstructed: Boolean(selHit && idleSel.contains(selHit)),
        docOverflow: document.documentElement.scrollWidth - window.innerWidth,
      };
    });

    expect(scrollResult).not.toBeNull();
    expect(scrollResult!.windowScrollY).toBe(0);
    expect(scrollResult!.headerTopDuringScroll).toBe(0);
    expect(scrollResult!.dataScrollingDuringScroll).toBeNull();
    expect(scrollResult!.btnUnobstructed).toBe(true);
    expect(scrollResult!.selUnobstructed).toBe(true);
    expect(scrollResult!.docOverflow).toBeLessThanOrEqual(1);

    // Also verify Output Share (/gallery) uses the same WebKit-safe non-scrolling flex shell.
    await page.route("**/api/gallery/**", async (route) => {
      await json(route, {
        ok: true,
        share_id: "gal-share-1",
        title: "Mobile Gallery Share",
        allow_download: true,
        expires_at: 0,
        items: [],
      });
    });
    await page.goto("/gallery");
    await expect(page.getByTestId("output-share-guest-title")).toBeVisible();

    const galShellAudit = await page.evaluate(() => {
      const shell = document.querySelector<HTMLElement>(".co-gal-shell");
      const header = document.querySelector<HTMLElement>(".co-gal-header");
      const scroll = document.querySelector<HTMLElement>(".co-gal-scroll");
      const ambient = document.querySelector<HTMLElement>(".co-gal-ambient");
      const shellCs = shell ? getComputedStyle(shell) : null;
      const headerCs = header ? getComputedStyle(header) : null;
      const scrollCs = scroll ? getComputedStyle(scroll) : null;
      return {
        hasAmbientNode: Boolean(ambient),
        shellOverflowY: shellCs?.overflowY || "",
        shellIsolation: shellCs?.isolation || "",
        headerPosition: headerCs?.position || "",
        headerBackdropFilter: headerCs?.backdropFilter || "",
        scrollOverflowY: scrollCs?.overflowY || "",
        scrollZIndex: scrollCs?.zIndex || "",
        scrollBackgroundAttachment: scrollCs?.backgroundAttachment || "",
      };
    });

    expect(galShellAudit.hasAmbientNode).toBe(false);
    expect(galShellAudit.shellOverflowY).toBe("hidden");
    expect(galShellAudit.shellIsolation).toBe("auto");
    expect(galShellAudit.headerPosition).not.toBe("sticky");
    expect(galShellAudit.headerBackdropFilter).toBe("none");
    expect(galShellAudit.scrollOverflowY).toBe("auto");
    expect(galShellAudit.scrollZIndex).toBe("auto");
    expect(galShellAudit.scrollBackgroundAttachment).toContain("local");
  } finally {
    await ctx.close();
  }
});

