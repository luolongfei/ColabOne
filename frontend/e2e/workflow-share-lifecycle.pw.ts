import { test, expect, type Page, type Route } from "@playwright/test";

type ColabOneShareFixture = ReturnType<typeof makeShare>;

async function waitForWorkflowShareModalReady(page: Page) {
  await expect(page.getByTestId("workflow-share-modal")).toBeVisible();
  await expect
    .poll(async () =>
      page.evaluate(async () => {
        await new Promise<void>((resolve) =>
          requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
        );
        const modal = document
          .querySelector<HTMLElement>('[data-testid="workflow-share-modal"]')
          ?.closest<HTMLElement>(".ant-modal");
        const content = modal?.querySelector<HTMLElement>(".ant-modal-content");
        if (!modal || !content || content.clientHeight < 200) return false;
        const cls = modal.className || "";
        if (/\bant-zoom-(?:enter|appear)(?:-active)?\b/.test(cls)) {
          return false;
        }
        const tf = window.getComputedStyle(modal).transform;
        if (tf && tf !== "none" && tf !== "matrix(1, 0, 0, 1, 0, 0)") {
          return false;
        }
        if (
          typeof modal.getAnimations === "function" &&
          modal.getAnimations().some((a) => a.playState === "running")
        ) {
          return false;
        }
        const rect = content.getBoundingClientRect();
        return (
          Math.abs(rect.width - content.clientWidth) <= 1 &&
          Math.abs(rect.height - content.clientHeight) <= 1
        );
      }),
    )
    .toBe(true);
}

function makeShare(id: string, cuLimit: number, status = "active") {
  return {
    id,
    label: `Share ${id}`,
    title: `Studio ${id}`,
    workflow_ids: [`wf-${id}`],
    ttl_mode: status === "used" ? "once" : "forever",
    single_use: status === "used",
    status,
    created_at: 1_800_000_000,
    expires_at: 0,
    active_sessions: 1,
    output_count: 0,
    uses_public_host: true,
    can_copy_link: status === "active",
    paused: false,
    allow_gpu_use: true,
    allow_gpu_start: false,
    cu_limit: cuLimit,
    cu_used: 12,
    allowed_gpus: ["T4"],
    idle_minutes: 30,
    release_mode: "idle",
    allow_external_api: true,
    allow_download_output: id !== "A",
    allow_delete_output: true,
    allow_drive_export: true,
    active_task_count: 0,
    owns_active_gpu: false,
    url: `http://127.0.0.1:4173/share/${id}`,
  };
}

function makeSnapshot() {
  return {
    runtime: {
      state: "stopped",
      id: "",
      protocol: 7,
      capabilities: ["comfyui", "comfyui_drive_export"],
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
    workflows: ["A", "B", "used"].map((id) => ({
      id: `wf-${id}`,
      name: `Workflow ${id}`,
      description: "Offline browser regression fixture",
      source: "builtin",
      fields: [],
      node_count: 1,
      min_vram_mib: 0,
    })),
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
      email: "fixture@example.invalid",
      balance: 100,
      rate: 0,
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

function detail(share: ColabOneShareFixture) {
  return {
    share,
    runtime_state: "stopped",
    active_tasks: [],
    works: [],
    guest_config: {
      openai_configured: false,
      volcengine_configured: false,
      fashion_model_count: 0,
    },
  };
}

async function json(route: Route, value: unknown) {
  await route.fulfill({ json: value });
}

async function mockHost(
  page: Page,
  initialShares: ColabOneShareFixture[],
  holdShare?: string,
) {
  const shares = new Map(initialShares.map((share) => [share.id, share]));
  const saves: Array<{ id: string; payload: Record<string, unknown> }> = [];
  const actions: Array<{ id: string; action: string }> = [];
  let releaseSave: (() => void) | undefined;
  const pendingSave = new Promise<void>((resolve) => {
    releaseSave = resolve;
  });
  const snapshot = makeSnapshot();

  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/web/capabilities") {
      await json(route, {
        runtime: "web",
        version: "0.1.35",
        can_manage_workflow_shares: true,
        can_manage_web_console: false,
        can_download_output: true,
      });
    } else if (path === "/api/snapshot") {
      await json(route, snapshot);
    } else if (path === "/api/workflow-shares") {
      await json(route, {
        shares: [...shares.values()],
        active_count: shares.size,
        total_active_sessions: shares.size,
      });
    } else if (path.startsWith("/api/workflow-shares/")) {
      const [, , , id, operation] = path.split("/");
      const share = shares.get(id);
      if (!share) {
        await route.fulfill({
          status: 404,
          json: { error: "Unknown fixture share" },
        });
        return;
      }
      if (operation === "detail") {
        await json(route, detail(share));
      } else if (operation === "action") {
        const body = request.postDataJSON() as { action: string };
        actions.push({ id, action: body.action });
        const updated = { ...share, paused: body.action === "pause" };
        shares.set(id, updated);
        await json(route, {
          ok: true,
          action: body.action,
          detail: detail(updated),
        });
      } else if (request.method() === "PATCH") {
        const payload = request.postDataJSON() as Record<string, unknown>;
        saves.push({ id, payload });
        const updated = { ...share, ...payload } as ColabOneShareFixture;
        shares.set(id, updated);
        if (id === holdShare) await pendingSave;
        await json(route, detail(updated));
      } else {
        await route.fulfill({ status: 405 });
      }
    } else if (path === "/api/output-shares") {
      await json(route, {
        shares: [],
        items: [],
        active_count: 0,
        total_active_sessions: 0,
      });
    } else {
      await json(route, { ok: true });
    }
  });
  return { saves, actions, releaseSave: () => releaseSave?.() };
}

async function openShareManager(page: Page, id: string) {
  await page.goto("/");
  await expect(page.getByTestId("nav-web-mode-badge")).toBeVisible();
  await page.getByRole("button", { name: "ComfyUI", exact: true }).click();
  await page.getByTestId("comfy-share-workflows-btn").click();
  await waitForWorkflowShareModalReady(page);
  await page.getByRole("tab", { name: /管理分享/ }).click();
  await page.getByTestId(`workflow-share-detail-${id}`).click();
  await expect(
    page.getByTestId("workflow-share-detail-policy-card"),
  ).toBeVisible();
}

test("late save from another share cannot replace the current draft or save target", async ({
  page,
}) => {
  const backend = await mockHost(
    page,
    [makeShare("A", 100), makeShare("B", 200)],
    "A",
  );
  await openShareManager(page, "A");
  const limit = page.getByTestId("workflow-share-edit-cu-limit");
  await limit.fill("111");
  await page.getByTestId("workflow-share-detail-save-btn").click();
  await expect.poll(() => backend.saves.length).toBe(1);

  await page.getByTestId("workflow-share-detail-back").click();
  await page.getByTestId("workflow-share-detail-B").click();
  await expect(limit).toHaveValue(/^200(?:\.00)?$/);
  await expect(limit).toBeEnabled();
  await limit.fill("250");
  const oldResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/workflow-shares/A") &&
      response.request().method() === "PATCH",
  );
  backend.releaseSave();
  await (await oldResponse).finished();
  await page.evaluate(
    () =>
      new Promise<void>((resolve) => {
        requestAnimationFrame(() => resolve());
      }),
  );
  await expect(limit).toHaveValue(/^250(?:\.00)?$/);
  await page.getByTestId("workflow-share-detail-save-btn").click();
  await expect.poll(() => backend.saves.length).toBe(2);
  expect(backend.saves[1]).toMatchObject({
    id: "B",
    payload: {
      cu_limit: 250,
      workflow_ids: ["wf-B"],
      allow_download_output: true,
    },
  });
  await expect(limit).toHaveValue(/^250(?:\.00)?$/);
});

test("a redeemed single-use share remains editable and can be paused", async ({
  page,
}) => {
  const backend = await mockHost(page, [makeShare("used", 100, "used")]);
  await openShareManager(page, "used");
  const limit = page.getByTestId("workflow-share-edit-cu-limit");
  await expect(limit).toBeEnabled();
  await limit.fill("300");
  await page.getByTestId("workflow-share-edit-allow-external-api").click();
  await page.getByTestId("workflow-share-detail-save-btn").click();
  await expect.poll(() => backend.saves.length).toBe(1);
  expect(backend.saves[0]).toMatchObject({
    id: "used",
    payload: { cu_limit: 300, allow_external_api: false },
  });
  const pause = page.getByTestId("workflow-share-detail-pause-btn");
  await expect(pause).toBeEnabled();
  await pause.click();
  await expect
    .poll(() => backend.actions)
    .toEqual([{ id: "used", action: "pause" }]);
  await expect(pause).toContainText("恢复");
});

test("offline guests can export local API works to host Drive without enabling remote works", async ({
  page,
}) => {
  const localID = "11111111111111111111111111111111";
  const remoteID = "22222222222222222222222222222222";
  const exports: string[] = [];
  const snapshot = {
    ...makeSnapshot(),
    share: {
      ...makeShare("guest", 100),
      allow_gpu_use: false,
      allow_gpu_start: false,
      drive_export_ready: false,
      local_api_drive_export_ready: true,
    },
    comfy_outputs: [
      {
        id: localID,
        filename: "local-api.png",
        workflow_id: "wf-local",
        storage: "local_api",
      },
      {
        id: remoteID,
        filename: "remote-gpu.png",
        workflow_id: "wf-remote",
        storage: "runtime",
      },
    ].map((output, index) => ({
      ...output,
      workflow_name: output.filename,
      task_id: `task-${index}`,
      kind: "image",
      extension: "png",
      mime: "image/png",
      size: 128,
      created_at: 1_800_000_000 - index * 60,
    })),
  };
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/share/capabilities") {
      await json(route, {
        runtime: "web-share",
        version: "0.1.35",
        share_id: "guest",
        title: "Offline API studio",
        allowed_workflow_ids: ["wf-local", "wf-remote"],
        allow_external_api: true,
        allow_gpu_use: false,
        allow_gpu_start: false,
        paused: false,
        can_download_output: true,
        can_delete_output: true,
        can_export_to_host_drive: true,
      });
    } else if (path === "/api/share/snapshot") {
      await json(route, snapshot);
    } else if (path === "/api/share/command") {
      const body = route.request().postDataJSON() as {
        action: string;
        payload: { id?: string };
      };
      if (body.action === "comfyui.output.export_drive") {
        exports.push(body.payload.id || "");
        await json(route, { ok: true, filename: "local-api.png", size: 128 });
      } else {
        await json(route, { ok: true });
      }
    } else if (path.startsWith("/api/share/outputs/")) {
      await route.fulfill({
        contentType: "image/png",
        body: Buffer.from(
          "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==",
          "base64",
        ),
      });
    } else {
      await json(route, { ok: true });
    }
  });
  await page.goto("/share");
  await page.getByTestId("workflow-share-outputs-btn").click();
  const drawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  const localCard = drawer
    .locator(".co-comfy-output-item")
    .filter({ hasText: "local-api.png" });
  const remoteCard = drawer
    .locator(".co-comfy-output-item")
    .filter({ hasText: "remote-gpu.png" });
  await expect(localCard).toBeVisible();
  await expect(remoteCard).toBeVisible();
  await expect(
    remoteCard.getByTestId("comfy-share-output-save-host-drive"),
  ).toHaveCount(0);
  const exportButton = localCard.getByTestId(
    "comfy-share-output-save-host-drive",
  );
  await expect(exportButton).toBeEnabled();
  await exportButton.click();
  await expect.poll(() => exports).toEqual([localID]);
  await expect(
    localCard.getByTestId("comfy-share-output-saved-host-drive"),
  ).toBeVisible();
});

test("workflow share detail renders country flag before country code and IP across logs, sessions, and blocklist", async ({
  page,
}) => {
  const share = makeShare("geo", 100);
  const snapshot = makeSnapshot();
  const nowSec = Math.floor(Date.now() / 1000);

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
        shares: [share],
        active_count: 1,
        total_active_sessions: 2,
      });
    } else if (path === "/api/workflow-shares/geo/detail") {
      await json(route, {
        ...detail(share),
        sessions: [
          {
            session_id: "sess-us",
            client_ip: "51.81.154.195",
            ip_source: "cf-connecting-ip",
            country: "us",
            device: "Safari · iOS",
            online: true,
            created_at: nowSec - 120,
            last_seen: nowSec - 3,
            last_action: "更新共享 GPU 自动释放设置",
          },
          {
            session_id: "sess-lan",
            client_ip: "192.168.1.10",
            ip_source: "remote-addr",
            country: "",
            device: "Chrome · Windows",
            online: false,
            created_at: nowSec - 300,
            last_seen: nowSec - 90,
          },
        ],
        blocked_ips: [
          {
            ip: "101.207.32.70",
            blocked_at: nowSec - 60,
            country: "CN",
            reason: "Rate limit",
          },
        ],
        logs: [
          {
            id: "log-us",
            timestamp: nowSec - 10,
            actor: "guest",
            category: "gpu",
            action: "gpu.idle.update",
            outcome: "ok",
            client_ip: "51.81.154.195",
            country: "US",
            summary: "更新共享 GPU 自动释放设置",
          },
          {
            id: "log-cn",
            timestamp: nowSec - 20,
            actor: "guest",
            category: "access",
            action: "share.activate",
            outcome: "ok",
            client_ip: "101.207.32.70",
            country: "CN",
            summary: "访客激活链接进入工作流分享",
          },
          {
            id: "log-lan",
            timestamp: nowSec - 30,
            actor: "guest",
            category: "access",
            action: "share.activate",
            outcome: "ok",
            client_ip: "192.168.1.10",
            country: "XX",
            summary: "局域网访客访问",
          },
        ],
      });
    } else if (path === "/api/output-shares") {
      await json(route, {
        shares: [],
        items: [],
        active_count: 0,
        total_active_sessions: 0,
      });
    } else {
      await json(route, { ok: true });
    }
  });

  await openShareManager(page, "geo");
  const logList = page.getByTestId("workflow-share-log-list");
  await expect(logList).toBeVisible();

  const layoutAudit = await page.evaluate(() => {
    const checkOrder = (
      container: Element | null,
      ccSelector: string,
      ipSelector: string,
    ) => {
      if (!container) return null;
      const flag = container.querySelector<SVGElement>("svg.co-flag-icon");
      const cc = container.querySelector<HTMLElement>(ccSelector);
      const ip = container.querySelector<HTMLElement>(ipSelector);
      if (!flag || !cc || !ip) return { missing: true };
      const fr = flag.getBoundingClientRect();
      const cr = cc.getBoundingClientRect();
      const ir = ip.getBoundingClientRect();
      return {
        flagCode: flag.getAttribute("data-flag-code"),
        ccText: (cc.textContent || "").trim(),
        ipText: (ip.textContent || "").trim(),
        flagVisible: fr.width >= 10 && fr.height >= 7,
        flagBeforeCc: fr.right <= cr.left + 1,
        ccBeforeIp: cr.right <= ir.left + 1,
      };
    };

    const logBtns = Array.from(
      document.querySelectorAll<HTMLElement>(
        '[data-testid="workflow-share-log-list"] .co-ws-log-ip',
      ),
    );
    const sessionPills = Array.from(
      document.querySelectorAll<HTMLElement>(".co-ws-ip-pill"),
    );
    const blockedChip = document.querySelector<HTMLElement>(
      '[data-testid="workflow-share-blocked-101.207.32.70"]',
    );

    return {
      logUS: checkOrder(logBtns[0] || null, ".co-ws-log-cc", ".co-ws-log-ip-addr"),
      logCN: checkOrder(logBtns[1] || null, ".co-ws-log-cc", ".co-ws-log-ip-addr"),
      logLanHasGeo: Boolean(logBtns[2]?.querySelector(".co-ws-ip-geo, svg.co-flag-icon")),
      logLanIp: (logBtns[2]?.querySelector(".co-ws-log-ip-addr")?.textContent || "").trim(),
      sessionUS: checkOrder(sessionPills[0] || null, ".co-ws-ip-cc", ".co-ws-ip-addr"),
      sessionLanHasGeo: Boolean(
        sessionPills[1]?.querySelector(".co-ws-ip-geo, svg.co-flag-icon"),
      ),
      blockedCN: checkOrder(blockedChip, ".co-ws-blocked-cc", ":scope > .co-ws-ip-addr"),
    };
  });

  expect(layoutAudit.logUS).toEqual({
    flagCode: "US",
    ccText: "US",
    ipText: "51.81.154.195",
    flagVisible: true,
    flagBeforeCc: true,
    ccBeforeIp: true,
  });
  expect(layoutAudit.logCN).toEqual({
    flagCode: "CN",
    ccText: "CN",
    ipText: "101.207.32.70",
    flagVisible: true,
    flagBeforeCc: true,
    ccBeforeIp: true,
  });
  expect(layoutAudit.logLanHasGeo).toBe(false);
  expect(layoutAudit.logLanIp).toBe("192.168.1.10");

  expect(layoutAudit.sessionUS).toEqual({
    flagCode: "US",
    ccText: "US",
    ipText: "51.81.154.195",
    flagVisible: true,
    flagBeforeCc: true,
    ccBeforeIp: true,
  });
  expect(layoutAudit.sessionLanHasGeo).toBe(false);

  expect(layoutAudit.blockedCN).toEqual({
    flagCode: "CN",
    ccText: "CN",
    ipText: "101.207.32.70",
    flagVisible: true,
    flagBeforeCc: true,
    ccBeforeIp: true,
  });

  // Clicking the log IP pill still filters logs strictly by IP address.
  await logList.locator(".co-ws-log-ip").nth(1).click();
  await expect(page.getByTestId("workflow-share-logs-search")).toHaveValue(
    "101.207.32.70",
  );
  await expect(logList.locator(".co-ws-log-row")).toHaveCount(1);
});

test("create workflow share starts unselected, stays clickable, and smoothly scrolls to workflow picker with red error on empty submit", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1180, height: 680 });
  const createdPayloads: Array<Record<string, unknown>> = [];
  const snapshot = makeSnapshot();

  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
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
    } else if (path === "/api/workflow-shares" && request.method() === "GET") {
      await json(route, {
        shares: [],
        active_count: 0,
        total_active_sessions: 0,
      });
    } else if (path === "/api/workflow-shares" && request.method() === "POST") {
      const payload = (request.postDataJSON() || {}) as Record<string, unknown>;
      createdPayloads.push(payload);
      await json(route, {
        ...makeShare("created01", 100),
        workflow_ids: Array.isArray(payload.workflow_ids)
          ? payload.workflow_ids
          : [],
      });
    } else if (path === "/api/output-shares") {
      await json(route, {
        shares: [],
        items: [],
        active_count: 0,
        total_active_sessions: 0,
      });
    } else {
      await json(route, { ok: true });
    }
  });

  await page.goto("/");
  await expect(page.getByTestId("nav-web-mode-badge")).toBeVisible();
  await page.getByRole("button", { name: "ComfyUI", exact: true }).click();
  await page.getByTestId("comfy-share-workflows-btn").click();
  await waitForWorkflowShareModalReady(page);

  // No workflow is pre-selected by default.
  for (const wfId of ["wf-A", "wf-B", "wf-used"]) {
    const item = page.getByTestId(`workflow-share-wf-${wfId}`);
    await expect(item).toBeVisible();
    await expect(item).not.toHaveClass(/is-selected/);
    await expect(item.locator('input[type="checkbox"]')).not.toBeChecked();
  }

  // Create CTA remains clickable even when no workflow is selected.
  const createBtn = page.getByTestId("workflow-share-create-btn");
  await expect(createBtn).toBeEnabled();
  await expect(page.getByTestId("workflow-share-validation-error")).toHaveCount(
    0,
  );

  // Scroll down inside the create form so the workflow section is above the viewport,
  // and spy on smooth scrollTo calls on the scroll container.
  const preScroll = await page.evaluate(() => {
    const scroller = document.querySelector<HTMLElement>(
      '[data-testid="workflow-share-create-panel"]',
    );
    const section = document.querySelector<HTMLElement>(
      '[data-testid="workflow-share-workflow-section"]',
    );
    if (!scroller || !section) return null;
    const scrollCalls: Array<{ top: number | null; behavior: string }> = [];
    const origScrollTo = scroller.scrollTo.bind(scroller);
    (window as unknown as { __wsScrollCalls?: typeof scrollCalls }).__wsScrollCalls =
      scrollCalls;
    scroller.scrollTo = ((
      arg1: ScrollToOptions | number,
      arg2?: number,
    ) => {
      if (typeof arg1 === "object" && arg1 !== null) {
        scrollCalls.push({
          top: typeof arg1.top === "number" ? arg1.top : null,
          behavior: arg1.behavior || "",
        });
        origScrollTo(arg1);
      } else {
        scrollCalls.push({
          top: typeof arg2 === "number" ? arg2 : null,
          behavior: "",
        });
        origScrollTo(arg1, arg2 ?? 0);
      }
    }) as typeof scroller.scrollTo;
    scroller.scrollTop = scroller.scrollHeight;
    const scrollerRect = scroller.getBoundingClientRect();
    const sectionRect = section.getBoundingClientRect();
    return {
      scrollTop: scroller.scrollTop,
      sectionAboveViewport: sectionRect.top < scrollerRect.top - 20,
    };
  });

  expect(preScroll).not.toBeNull();
  expect(preScroll!.scrollTop).toBeGreaterThan(80);
  expect(preScroll!.sectionAboveViewport).toBe(true);

  await createBtn.click();

  const errorEl = page.getByTestId("workflow-share-validation-error");
  await expect(errorEl).toBeVisible();
  await expect(errorEl).toContainText("请至少选择一个要分享的工作流");
  expect(createdPayloads).toHaveLength(0);

  // Smooth scroll brings the workflow section + red error back into the visible scroll viewport.
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const scroller = document.querySelector<HTMLElement>(
          '[data-testid="workflow-share-create-panel"]',
        );
        return scroller ? scroller.scrollTop : -1;
      }),
    )
    .toBeLessThanOrEqual(2);

  const errorAudit = await page.evaluate(() => {
    const scroller = document.querySelector<HTMLElement>(
      '[data-testid="workflow-share-create-panel"]',
    );
    const section = document.querySelector<HTMLElement>(
      '[data-testid="workflow-share-workflow-section"]',
    );
    const err = document.querySelector<HTMLElement>(
      '[data-testid="workflow-share-validation-error"]',
    );
    const calls =
      (
        window as unknown as {
          __wsScrollCalls?: Array<{ top: number | null; behavior: string }>;
        }
      ).__wsScrollCalls || [];
    if (!scroller || !section || !err) return null;
    const scrollerRect = scroller.getBoundingClientRect();
    const sectionRect = section.getBoundingClientRect();
    const errRect = err.getBoundingClientRect();
    const color = window.getComputedStyle(err).color;
    return {
      scrollCalls: calls,
      errorInsideSection: section.contains(err),
      sectionInView:
        sectionRect.top >= scrollerRect.top - 1 &&
        sectionRect.bottom <= scrollerRect.bottom + 1,
      errorInView:
        errRect.top >= scrollerRect.top - 1 &&
        errRect.bottom <= scrollerRect.bottom + 1,
      color,
    };
  });

  expect(errorAudit).not.toBeNull();
  expect(errorAudit!.errorInsideSection).toBe(true);
  expect(errorAudit!.sectionInView).toBe(true);
  expect(errorAudit!.errorInView).toBe(true);
  expect(errorAudit!.scrollCalls.length).toBeGreaterThanOrEqual(1);
  expect(errorAudit!.scrollCalls[errorAudit!.scrollCalls.length - 1]).toEqual({
    top: 0,
    behavior: "smooth",
  });
  // Verify the red danger text color (rgb channels have red strongly dominant).
  const rgbMatch = errorAudit!.color.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
  expect(rgbMatch).not.toBeNull();
  expect(Number(rgbMatch![1])).toBeGreaterThan(Number(rgbMatch![2]) + 60);
  expect(Number(rgbMatch![1])).toBeGreaterThan(Number(rgbMatch![3]) + 60);

  // Scrolling back down without selecting a workflow and clicking again triggers smooth scroll again.
  await page.evaluate(() => {
    const scroller = document.querySelector<HTMLElement>(
      '[data-testid="workflow-share-create-panel"]',
    );
    if (scroller) scroller.scrollTop = scroller.scrollHeight;
  });
  await createBtn.click();
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const scroller = document.querySelector<HTMLElement>(
          '[data-testid="workflow-share-create-panel"]',
        );
        return scroller ? scroller.scrollTop : -1;
      }),
    )
    .toBeLessThanOrEqual(2);
  const secondScrollCount = await page.evaluate(
    () =>
      (
        window as unknown as {
          __wsScrollCalls?: Array<{ top: number | null; behavior: string }>;
        }
      ).__wsScrollCalls?.length || 0,
  );
  expect(secondScrollCount).toBeGreaterThanOrEqual(2);

  // Selecting a workflow immediately clears the error and allows creating the share.
  await page.getByTestId("workflow-share-wf-wf-B").click();
  await expect(errorEl).toHaveCount(0);
  await createBtn.click();
  await expect.poll(() => createdPayloads.length).toBe(1);
  expect(createdPayloads[0].workflow_ids).toEqual(["wf-B"]);
});

test("guest workflow share notifications modal prioritizes Bark multi-recipient and triggers browser notifications on GPU allocation and task completion", async ({
  page,
}) => {
  await page.addInitScript(() => {
    try {
      localStorage.setItem("colabone.locale", "zh-CN");
      localStorage.removeItem(
        "colabone.workflow_share.browser_notifications.share-notif-e2e",
      );
      localStorage.removeItem(
        "colabone.workflow_share.browser_notifications.default",
      );
    } catch {
      // Ignore storage errors.
    }

    const state = {
      permission: "default" as NotificationPermission,
      requestCount: 0,
      sent: [] as Array<{ title: string; body: string; tag: string }>,
      lastInstance: null as { onclick: ((ev: Event) => void) | null } | null,
    };

    class FakeNotification {
      static get permission() {
        return state.permission;
      }
      static async requestPermission(): Promise<NotificationPermission> {
        state.requestCount += 1;
        state.permission = "granted";
        return "granted";
      }
      onclick: ((ev: Event) => void) | null = null;
      constructor(title: string, options?: NotificationOptions) {
        state.sent.push({
          title,
          body: String(options?.body ?? ""),
          tag: String(options?.tag ?? ""),
        });
        state.lastInstance = this;
      }
      close() {}
    }

    Object.defineProperty(window, "Notification", {
      configurable: true,
      writable: true,
      value: FakeNotification,
    });
    (
      window as unknown as {
        __fakeNotifState?: typeof state;
        __clickLastFakeNotif?: () => boolean;
      }
    ).__fakeNotifState = state;
    (
      window as unknown as {
        __clickLastFakeNotif?: () => boolean;
      }
    ).__clickLastFakeNotif = () => {
      if (!state.lastInstance?.onclick) return false;
      state.lastInstance.onclick(new Event("click"));
      return true;
    };
  });

  const savedCommands: Array<{ action: string; payload: Record<string, unknown> }> = [];
  let guestNotifications = {
    notify_gpu: true,
    notify_task: true,
    notify_alert: true,
    system_only_when_unfocused: false,
    remote_only_when_unfocused: false,
    system: { enabled: false, supported: false },
    bark: {
      enabled: false,
      configured: false,
      server_url: "https://api.day.app",
      has_device_key: false,
      masked_device_key: "",
      recipient_count: 0,
      group: "ColabOne",
      sound: "",
      level: "",
    },
    telegram: {
      enabled: false,
      configured: false,
      has_bot_token: false,
      masked_bot_token: "",
      chat_id: "",
      recipient_count: 0,
      api_base_url: "",
      has_proxy: false,
      masked_proxy_url: "",
      send_preview_image: true,
    },
    email: {
      enabled: false,
      configured: false,
      smtp_host: "",
      smtp_port: 465,
      security: "tls",
      username: "",
      has_password: false,
      from_address: "",
      from_name: "ColabOne",
      to_addresses: "",
      recipient_count: 0,
      embed_preview_image: true,
    },
  };

  let phase: "stopped" | "starting" | "ready_running" | "ready_done" = "stopped";
  let snapshotFetchesAfterStart = 0;

  function buildShareSnapshot() {
    const isStarting = phase === "starting";
    const isReady = phase === "ready_running" || phase === "ready_done";
    const tasks =
      phase === "ready_running"
        ? [
            {
              id: "task-guest-1",
              kind: "comfyui_run",
              model_id: "wf-demo",
              workflow_name: "口播数字人",
              state: "running",
              progress: 55,
              message: "running",
              error: "",
            },
          ]
        : phase === "ready_done"
          ? [
              {
                id: "task-guest-1",
                kind: "comfyui_run",
                model_id: "wf-demo",
                workflow_name: "口播数字人",
                state: "completed",
                progress: 100,
                message: "done",
                error: "",
              },
            ]
          : [];
    const outputs =
      phase === "ready_done"
        ? [
            {
              id: "out-guest-1",
              task_id: "task-guest-1",
              workflow_id: "wf-demo",
              workflow_name: "口播数字人",
              filename: "result.mp4",
              extension: "mp4",
              mime: "video/mp4",
              kind: "video",
              size: 4096,
              elapsed: 12,
              created_at: 1_800_000_050,
            },
          ]
        : [];
    return {
      runtime: {
        state: isReady ? "ready" : isStarting ? "starting" : "stopped",
        id: isReady ? "ep-guest-l4" : "",
        protocol: 7,
        gpu: isReady
          ? { name: "NVIDIA L4", total_mib: 23034, used_mib: 1200 }
          : undefined,
        capabilities: ["comfyui"],
        tasks,
        drive: { connected: false, mode: "disabled", pending: 0, error: "" },
        comfyui: {
          installed: isReady,
          running: isReady,
          state: isReady ? "ready" : "stopped",
          queue_running: phase === "ready_running" ? 1 : 0,
          queue_pending: 0,
        },
        ...(isStarting
          ? {
              operation: {
                active: true,
                title: "正在分配 L4",
                detail: "",
                progress: 30,
                cancellable: true,
              },
            }
          : {}),
      },
      share: {
        id: "share-notif-e2e",
        title: "通知测试工坊",
        label: "Notify Share",
        workflow_ids: ["wf-demo"],
        status: "active",
        paused: false,
        allow_gpu_use: true,
        allow_gpu_start: true,
        cu_limit: 20,
        cu_used: 1.5,
        allowed_gpus: ["L4", "T4"],
        idle_minutes: 30,
        release_mode: "idle",
        allow_external_api: false,
        allow_download_output: true,
        allow_delete_output: true,
        allow_drive_export: false,
        active_task_count: phase === "ready_running" ? 1 : 0,
        owns_active_gpu: isReady,
        can_stop_gpu: isReady && phase !== "ready_running",
        starting_by_this_share: isStarting,
        host_account_logged_in: true,
      },
      notifications: guestNotifications,
      models: [],
      workflows: [
        {
          id: "wf-demo",
          name: "口播数字人",
          description: "Offline share notification E2E fixture",
          source: "builtin",
          fields: [],
          node_count: 1,
          min_vram_mib: 0,
        },
      ],
      tts_engines: [],
      comfy_outputs: outputs,
      settings: { gpu: "L4", idle_minutes: 30, locale: "zh-CN" },
      account: {
        logged_in: true,
        email: "",
        balance: 0,
        rate: 0,
      },
      setup: { colab: true, drive: false, drive_headless: false, hf: true },
      instances: [],
      active_endpoint: "",
      monitor_endpoint: "",
      operation: isStarting
        ? {
            kind: "runtime_start",
            gpu: "L4",
            title: "正在分配 L4",
            detail: "",
            progress: 30,
            cancellable: true,
            cancelling: false,
          }
        : null,
      error: "",
      logs: [],
      activity: [],
    };
  }

  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/share/capabilities") {
      await json(route, {
        runtime: "web-share",
        version: "0.1.38",
        share_id: "share-notif-e2e",
        title: "通知测试工坊",
        allowed_workflow_ids: ["wf-demo"],
        allow_external_api: false,
        allow_gpu_use: true,
        allow_gpu_start: true,
        paused: false,
        can_download_output: true,
        can_delete_output: true,
        can_export_to_host_drive: false,
      });
    } else if (path === "/api/share/snapshot") {
      if (phase === "starting") {
        snapshotFetchesAfterStart += 1;
        if (snapshotFetchesAfterStart >= 2) {
          phase = "ready_running";
        }
      }
      await json(route, buildShareSnapshot());
    } else if (path === "/api/share/command") {
      const body = (route.request().postDataJSON() || {}) as {
        action?: string;
        payload?: Record<string, unknown>;
      };
      const action = String(body.action || "");
      const payload = (body.payload || {}) as Record<string, unknown>;
      savedCommands.push({ action, payload });

      if (action === "share.notifications.get") {
        await json(route, guestNotifications);
      } else if (action === "share.notifications.save") {
        if (typeof payload.notify_gpu === "boolean") {
          guestNotifications = {
            ...guestNotifications,
            notify_gpu: payload.notify_gpu,
          };
        }
        if (typeof payload.notify_task === "boolean") {
          guestNotifications = {
            ...guestNotifications,
            notify_task: payload.notify_task,
          };
        }
        if (typeof payload.notify_alert === "boolean") {
          guestNotifications = {
            ...guestNotifications,
            notify_alert: payload.notify_alert,
          };
        }
        if (payload.bark && typeof payload.bark === "object") {
          const b = payload.bark as Record<string, unknown>;
          const rawKeys = String(b.device_key || "");
          const count = rawKeys
            ? rawKeys.split(/[,;\n\r]+/).filter((s) => s.trim()).length
            : guestNotifications.bark.recipient_count;
          guestNotifications = {
            ...guestNotifications,
            bark: {
              ...guestNotifications.bark,
              enabled:
                typeof b.enabled === "boolean"
                  ? b.enabled
                  : true,
              configured: count > 0,
              has_device_key: count > 0,
              masked_device_key: count > 1 ? `KeyA…56 (+${count - 1})` : "KeyA…56",
              recipient_count: count,
              server_url: String(b.server_url || guestNotifications.bark.server_url),
            },
          };
        }
        if (payload.telegram && typeof payload.telegram === "object") {
          const tg = payload.telegram as Record<string, unknown>;
          const chatId = String(tg.chat_id ?? guestNotifications.telegram.chat_id);
          const count = chatId
            ? chatId.split(/[,;\n\r]+/).filter((s) => s.trim()).length
            : 0;
          guestNotifications = {
            ...guestNotifications,
            telegram: {
              ...guestNotifications.telegram,
              enabled:
                typeof tg.enabled === "boolean"
                  ? tg.enabled
                  : true,
              configured: count > 0,
              has_bot_token: Boolean(tg.bot_token) || guestNotifications.telegram.has_bot_token,
              masked_bot_token: "1234…abcd",
              chat_id: chatId,
              recipient_count: count,
            },
          };
        }
        // Match real Go handleShareNotificationsSave flat response envelope.
        await json(route, guestNotifications);
      } else if (action === "share.notifications.test") {
        await json(route, {
          ok: true,
          channel: payload.channel,
          message: "测试通知已发送",
        });
      } else if (action === "runtime.start") {
        phase = "starting";
        snapshotFetchesAfterStart = 0;
        await json(route, { ok: true, reused: false });
      } else {
        await json(route, { ok: true });
      }
    } else {
      await json(route, { ok: true });
    }
  });

  await page.goto("/share");
  await expect(page.getByTestId("workflow-share-notifications-btn")).toBeVisible();

  // 1. Open Guest Notifications Modal -> verify Bark prioritized #1 & expanded, Telegram/Email collapsed.
  await page.getByTestId("workflow-share-notifications-btn").click();
  await expect(page.getByTestId("guest-notifications-modal")).toBeVisible();
  await expect(page.getByTestId("guest-notif-bark-panel")).toBeVisible();
  await expect(page.getByTestId("guest-notif-telegram-panel")).toHaveCount(0);
  await expect(page.getByTestId("guest-notif-email-panel")).toHaveCount(0);

  const channelOrder = await page.evaluate(() => {
    const bark = document.querySelector('[data-testid="guest-notif-bark-card"]');
    const tg = document.querySelector('[data-testid="guest-notif-telegram-card"]');
    const email = document.querySelector('[data-testid="guest-notif-email-card"]');
    if (!bark || !tg || !email) return null;
    return {
      barkBeforeTg: Boolean(
        bark.compareDocumentPosition(tg) & Node.DOCUMENT_POSITION_FOLLOWING,
      ),
      tgBeforeEmail: Boolean(
        tg.compareDocumentPosition(email) & Node.DOCUMENT_POSITION_FOLLOWING,
      ),
    };
  });
  expect(channelOrder).toEqual({ barkBeforeTg: true, tgBeforeEmail: true });

  // 2. Configure multi-recipient Bark (mixed key + custom full URL) and verify toggling an event pref preserves unsaved Bark draft.
  await page
    .getByTestId("guest-notif-bark-keys-input")
    .fill("KeyAlpha123456\nhttps://bark.example.com/KeyBeta987654");
  await expect(page.getByTestId("guest-notif-bark-parsed-count")).toContainText(
    "2 位接收人",
  );
  await page.getByTestId("guest-notif-event-alert").click();
  await expect(page.getByTestId("guest-notif-bark-keys-input")).toHaveValue(
    "KeyAlpha123456\nhttps://bark.example.com/KeyBeta987654",
  );
  await page.getByTestId("guest-notif-event-alert").click();
  await page.getByTestId("guest-notif-bark-save-btn").click();
  await expect(page.getByTestId("guest-notif-bark-count-tag")).toContainText(
    "2 位接收人",
  );
  await page.getByTestId("guest-notif-bark-test-btn").click();
  await expect
    .poll(() =>
      savedCommands.some(
        (c) => c.action === "share.notifications.test" && c.payload.channel === "bark",
      ),
    )
    .toBe(true);

  // 3. Expand optional Telegram channel & save multiple UIDs.
  await page.getByTestId("guest-notif-telegram-expand-btn").click();
  await expect(page.getByTestId("guest-notif-telegram-panel")).toBeVisible();
  await page.locator("#co-gn-tg-token").fill("123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11");
  await page
    .getByTestId("guest-notif-telegram-chat-ids-input")
    .fill("123456789\n-1009876543210");
  await expect(page.getByTestId("guest-notif-telegram-parsed-count")).toContainText(
    "2 位接收人",
  );
  await page.getByTestId("guest-notif-telegram-save-btn").click();
  await expect(page.getByTestId("guest-notif-telegram-count-tag")).toContainText(
    "2 位接收人",
  );

  // Close modal via close button.
  await page.locator(".co-guest-notif-modal-wrap .ant-modal-close").click();
  await expect(page.getByTestId("guest-notifications-modal")).not.toBeVisible();

  // 4. Click Start GPU -> browser notification permission auto-requested -> GPU ready alert fires.
  await page.getByTestId("workflow-share-gpu-start-btn").click();
  await expect
    .poll(() =>
      page.evaluate(
        () =>
          (window as unknown as { __fakeNotifState?: { requestCount: number } })
            .__fakeNotifState?.requestCount ?? 0,
      ),
    )
    .toBe(1);

  await expect
    .poll(
      () =>
        page.evaluate(
          () =>
            (
              window as unknown as {
                __fakeNotifState?: { sent: Array<{ title: string }> };
              }
            ).__fakeNotifState?.sent.map((n) => n.title) ?? [],
        ),
      { timeout: 8000 },
    )
    .toEqual(expect.arrayContaining([expect.stringContaining("L4")]));

  // 5. Advance workflow task to completed -> browser notification fires & clicking opens outputs drawer.
  phase = "ready_done";
  await expect
    .poll(
      () =>
        page.evaluate(
          () =>
            (
              window as unknown as {
                __fakeNotifState?: { sent: Array<{ title: string }> };
              }
            ).__fakeNotifState?.sent.map((n) => n.title) ?? [],
        ),
      { timeout: 8000 },
    )
    .toEqual(expect.arrayContaining([expect.stringContaining("口播数字人")]));

  const clicked = await page.evaluate(() =>
    Boolean(
      (
        window as unknown as { __clickLastFakeNotif?: () => boolean }
      ).__clickLastFakeNotif?.(),
    ),
  );
  expect(clicked).toBe(true);
  await expect(
    page.locator(".co-comfy-outputs-drawer-root .ant-drawer-content"),
  ).toBeVisible();
});

test("web console Settings shows Browser Notifications row, orders Bark before Telegram, and displays multi-recipient badges", async ({
  page,
}) => {
  await page.addInitScript(() => {
    try {
      localStorage.setItem("colabone.locale", "zh-CN");
      localStorage.removeItem("colabone.web.browser_notifications");
    } catch {
      // Ignore storage errors.
    }

    const state = {
      permission: "default" as NotificationPermission,
      requestCount: 0,
      sent: [] as Array<{ title: string; body: string }>,
    };

    class FakeNotification {
      static get permission() {
        return state.permission;
      }
      static async requestPermission(): Promise<NotificationPermission> {
        state.requestCount += 1;
        state.permission = "granted";
        return "granted";
      }
      onclick: ((ev: Event) => void) | null = null;
      constructor(title: string, options?: NotificationOptions) {
        state.sent.push({ title, body: String(options?.body ?? "") });
      }
      close() {}
    }

    Object.defineProperty(window, "Notification", {
      configurable: true,
      writable: true,
      value: FakeNotification,
    });
    (
      window as unknown as { __webNotifState?: typeof state }
    ).__webNotifState = state;
  });

  const snapshot = {
    ...makeSnapshot(),
    notification_settings: {
      notify_gpu: true,
      notify_task: true,
      notify_alert: true,
      system_only_when_unfocused: false,
      remote_only_when_unfocused: false,
      system: { enabled: true, supported: true },
      bark: {
        enabled: true,
        configured: true,
        server_url: "https://api.day.app",
        has_device_key: true,
        masked_device_key: "KeyA…56 (+1)",
        recipient_count: 2,
        group: "ColabOne",
        sound: "",
        level: "",
      },
      telegram: {
        enabled: true,
        configured: true,
        has_bot_token: true,
        masked_bot_token: "1234…abcd",
        chat_id: "111, 222, 333",
        recipient_count: 3,
        api_base_url: "",
        has_proxy: false,
        masked_proxy_url: "",
        send_preview_image: true,
      },
      email: {
        enabled: false,
        configured: false,
        smtp_host: "",
        smtp_port: 465,
        security: "tls",
        username: "",
        has_password: false,
        from_address: "",
        from_name: "ColabOne",
        to_addresses: "",
        recipient_count: 0,
        embed_preview_image: true,
      },
    },
  };

  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/web/capabilities") {
      await json(route, {
        runtime: "web",
        version: "0.1.38",
        can_manage_workflow_shares: true,
        can_manage_web_console: false,
        can_reveal_host_secrets: false,
        can_download_output: true,
      });
    } else if (path === "/api/snapshot") {
      await json(route, snapshot);
    } else if (path === "/api/workflow-shares") {
      await json(route, {
        shares: [],
        active_count: 0,
        total_active_sessions: 0,
      });
    } else if (path === "/api/output-shares") {
      await json(route, {
        shares: [],
        items: [],
        active_count: 0,
        total_active_sessions: 0,
      });
    } else {
      await json(route, { ok: true });
    }
  });

  await page.goto("/");
  await expect(page.getByTestId("nav-web-mode-badge")).toBeVisible();
  await page.getByRole("button", { name: "设置", exact: true }).click();
  await expect(page.getByTestId("settings-notifications-card")).toBeVisible();
  await expect(page.getByTestId("settings-notifications-browser-row")).toBeVisible();
  await expect(page.getByTestId("notif-bark-recipients-tag")).toContainText("2 位接收人");
  await expect(page.getByTestId("notif-telegram-recipients-tag")).toContainText("3 位接收人");

  // Bark row appears before Telegram row.
  const barkBeforeTelegram = await page.evaluate(() => {
    const bark = document.querySelector(
      '[data-testid="settings-notifications-bark-row"]',
    );
    const tg = document.querySelector(
      '[data-testid="settings-notifications-telegram-row"]',
    );
    if (!bark || !tg) return false;
    return Boolean(
      bark.compareDocumentPosition(tg) & Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });
  expect(barkBeforeTelegram).toBe(true);

  // Request browser notification permission and send a test alert.
  await page.getByTestId("notif-browser-request-btn").click();
  await expect(page.getByTestId("notif-browser-test-btn")).toBeVisible();
  await page.getByTestId("notif-browser-test-btn").click();

  const notifState = await page.evaluate(
    () =>
      (
        window as unknown as {
          __webNotifState?: {
            requestCount: number;
            sent: Array<{ title: string }>;
          };
        }
      ).__webNotifState,
  );
  expect(notifState?.requestCount).toBe(1);
  expect(notifState?.sent.length).toBe(1);
  expect(notifState?.sent[0].title).toContain("ColabOne");
});

test("workflow card quick-share button sits left of Configure and skips workflow selection", async ({
  page,
}) => {
  const snapshot = {
    ...makeSnapshot(),
    workflows: [
      {
        id: "digital-human-infinitetalk",
        name: "口播数字人 · 长视频推荐版",
        description: "InfiniteTalk 长视频数字人",
        source: "builtin",
        fields: [],
        node_count: 1,
        min_vram_mib: 16384,
        pipeline: {
          kind: "digital_human",
          video_backend: "infinitetalk",
        },
      },
      {
        id: "digital-human-longcat",
        name: "口播数字人 · 96GB 电影级旗舰版",
        description: "LongCat 旗舰数字人",
        source: "builtin",
        fields: [],
        node_count: 1,
        min_vram_mib: 81920,
        pipeline: {
          kind: "digital_human",
          video_backend: "longcat_avatar_native",
        },
      },
      {
        id: "fashion-tryon-h3",
        name: "AI 模特换装棚拍",
        description: "模特与服装一键棚拍换装",
        source: "builtin",
        fields: [],
        node_count: 1,
        min_vram_mib: 16384,
        pipeline: {
          kind: "fashion_tryon",
        },
      },
      {
        id: "wf-custom-portrait",
        name: "自定义人像工作流",
        description: "用户导入的自定义 ComfyUI 工作流",
        source: "custom",
        fields: [],
        node_count: 4,
        min_vram_mib: 0,
      },
    ],
  };

  const createdRequests: Array<Record<string, unknown>> = [];
  const shares: ColabOneShareFixture[] = [];

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === "/api/web/capabilities") {
      await json(route, {
        runtime: "web",
        version: "0.1.38",
        can_manage_workflow_shares: true,
        can_manage_web_console: false,
        can_reveal_host_secrets: false,
        can_download_output: true,
        public_origin: "https://share.example.invalid",
      });
    } else if (path === "/api/snapshot") {
      await json(route, snapshot);
    } else if (path === "/api/workflow-shares") {
      if (req.method() === "POST") {
        const body = JSON.parse(req.postData() || "{}") as Record<
          string,
          unknown
        >;
        createdRequests.push(body);
        const created = {
          ...makeShare(`quick-${createdRequests.length}`, 100),
          label: String(body.label || ""),
          title: String(body.title || ""),
          workflow_ids: Array.isArray(body.workflow_ids)
            ? body.workflow_ids.map(String)
            : [],
          url: `https://share.example.invalid/share/s_quick_${createdRequests.length}`,
        };
        shares.unshift(created);
        await json(route, created);
      } else {
        await json(route, {
          shares,
          active_count: shares.length,
          total_active_sessions: 0,
        });
      }
    } else if (path === "/api/output-shares") {
      await json(route, {
        shares: [],
        items: [],
        active_count: 0,
        total_active_sessions: 0,
      });
    } else {
      await json(route, { ok: true });
    }
  });

  await page.goto("/");
  await expect(page.getByTestId("nav-web-mode-badge")).toBeVisible();
  await page.getByRole("button", { name: "ComfyUI", exact: true }).click();

  // 1. Verify quick-share button sits immediately to the left of the Configure button on a single workflow card.
  const fashionCard = page.locator(
    '.co-comfy-workflow-item[data-workflow-entry-key="fashion-tryon-h3"]',
  );
  await expect(fashionCard).toBeVisible();
  const quickShareFashionBtn = fashionCard.getByTestId(
    "comfy-wf-quick-share-fashion-tryon-h3",
  );
  const configureFashionBtn = fashionCard.locator(".co-comfy-wf-cta");
  await expect(quickShareFashionBtn).toBeVisible();
  await expect(configureFashionBtn).toBeVisible();

  const shareBox = await quickShareFashionBtn.boundingBox();
  const configBox = await configureFashionBtn.boundingBox();
  expect(shareBox).not.toBeNull();
  expect(configBox).not.toBeNull();
  expect(shareBox!.x + shareBox!.width).toBeLessThanOrEqual(configBox!.x + 1);
  expect(Math.abs(shareBox!.y - configBox!.y)).toBeLessThan(12);

  // 2. Clicking quick-share does not open the parameter drawer, hides workflow selection, and submits directly for that workflow.
  await quickShareFashionBtn.click();
  await expect(
    page.locator(".co-comfy-param-drawer-root .ant-drawer-content"),
  ).toBeHidden();
  await waitForWorkflowShareModalReady(page);
  await expect(
    page.getByTestId("workflow-share-workflow-section"),
  ).toHaveCount(0);
  const scopedSection = page.getByTestId("workflow-share-scoped-workflow");
  await expect(scopedSection).toBeVisible();
  await expect(scopedSection).toContainText("AI 模特换装棚拍");
  await expect(scopedSection.locator('input[type="checkbox"]')).toHaveCount(0);

  await page.getByTestId("workflow-share-label-input").fill("快捷分享模特换装");
  await page.getByTestId("workflow-share-create-btn").click();
  await expect(page.getByTestId("workflow-share-created-card")).toBeVisible();
  await expect(page.getByTestId("workflow-share-created-card")).toContainText(
    "https://share.example.invalid/share/s_quick_1",
  );
  expect(createdRequests).toHaveLength(1);
  expect(createdRequests[0]).toMatchObject({
    label: "快捷分享模特换装",
    workflow_ids: ["fashion-tryon-h3"],
  });

  // Close modal
  await page
    .getByRole("dialog", { name: "分享工作流" })
    .getByRole("button", { name: "Close", exact: true })
    .click();
  await expect(page.getByTestId("workflow-share-modal")).toBeHidden();

  // 3. Clicking quick-share on the unified Digital Human group card scopes to colabone-digital-human-group.
  const dhQuickShareBtn = page.getByTestId(
    "comfy-wf-quick-share-colabone-digital-human-group",
  );
  await expect(dhQuickShareBtn).toBeVisible();
  await dhQuickShareBtn.click();
  await waitForWorkflowShareModalReady(page);
  await expect(
    page.getByTestId("workflow-share-scoped-colabone-digital-human-group"),
  ).toBeVisible();
  await expect(
    page.getByTestId("workflow-share-workflow-section"),
  ).toHaveCount(0);
  await page.getByTestId("workflow-share-create-btn").click();
  await expect(page.getByTestId("workflow-share-created-card")).toContainText(
    "https://share.example.invalid/share/s_quick_2",
  );
  expect(createdRequests).toHaveLength(2);
  expect(createdRequests[1]).toMatchObject({
    workflow_ids: ["colabone-digital-human-group"],
  });

  await page
    .getByRole("dialog", { name: "分享工作流" })
    .getByRole("button", { name: "Close", exact: true })
    .click();
  await expect(page.getByTestId("workflow-share-modal")).toBeHidden();

  // 4. Custom workflow card: clicking quick-share dismisses any open delete Popconfirm and scopes cleanly.
  const customCard = page.locator(
    '.co-comfy-workflow-item[data-workflow-entry-key="wf-custom-portrait"]',
  );
  await expect(customCard).toBeVisible();
  await customCard.locator(".co-comfy-wf-delete-btn").click();
  await expect(page.locator(".ant-popconfirm:visible")).toHaveCount(1);
  await customCard.getByTestId("comfy-wf-quick-share-wf-custom-portrait").click();
  await expect(page.locator(".ant-popconfirm:visible")).toHaveCount(0);
  await waitForWorkflowShareModalReady(page);
  await expect(
    page.getByTestId("workflow-share-scoped-wf-custom-portrait"),
  ).toBeVisible();
  await page
    .getByRole("dialog", { name: "分享工作流" })
    .getByRole("button", { name: "Close", exact: true })
    .click();
  await expect(page.getByTestId("workflow-share-modal")).toBeHidden();

  // 5. Clicking the Configure button still opens the parameter drawer cleanly.
  await configureFashionBtn.click();
  await expect(
    page.locator(".co-comfy-param-drawer-root .ant-drawer-content"),
  ).toBeVisible();
  await page.getByTestId("comfy-param-drawer-close-btn").click();
  await expect(
    page.locator(".co-comfy-param-drawer-root .ant-drawer-content"),
  ).toBeHidden();

  // 6. Re-opening via the top toolbar button restores the full multi-select workflow checklist.
  await page.getByTestId("comfy-share-workflows-btn").click();
  await waitForWorkflowShareModalReady(page);
  await expect(page.getByTestId("workflow-share-scoped-workflow")).toHaveCount(
    0,
  );
  await expect(
    page.getByTestId("workflow-share-workflow-section"),
  ).toBeVisible();
  await expect(
    page
      .getByTestId("workflow-share-wf-fashion-tryon-h3")
      .locator('input[type="checkbox"]'),
  ).not.toBeChecked();
});

test("workflow outputs support per-card locked drawer entry and global workflow filter dropdown", async ({
  page,
}) => {
  const png1x1 = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==",
    "base64",
  );
  const baseOutputs = [
    {
      id: "out-dh-it",
      workflow_id: "digital-human-infinitetalk",
      workflow_name: "口播数字人 · 长视频推荐版",
      task_id: "task-dh-1",
      kind: "video",
      filename: "dh_infinitetalk.mp4",
      extension: "mp4",
      mime: "video/mp4",
      size: 2048,
      created_at: 1_800_000_100,
      elapsed: 18,
      storage: "runtime",
    },
    {
      id: "out-dh-lc",
      workflow_id: "digital-human-longcat",
      workflow_name: "口播数字人 · 96GB 电影级旗舰版",
      task_id: "task-dh-2",
      kind: "video",
      filename: "dh_longcat.mp4",
      extension: "mp4",
      mime: "video/mp4",
      size: 4096,
      created_at: 1_800_000_200,
      elapsed: 24,
      storage: "runtime",
    },
    {
      id: "out-fashion-1",
      workflow_id: "fashion-tryon-h3",
      workflow_name: "AI 模特换装棚拍",
      task_id: "task-ft-1",
      kind: "image",
      filename: "fashion_look_1.png",
      extension: "png",
      mime: "image/png",
      size: 1024,
      created_at: 1_800_000_300,
      elapsed: 12,
      storage: "local_api",
    },
    {
      id: "out-deleted-custom",
      workflow_id: "wf-removed-legacy",
      workflow_name: "已删除历史工作流",
      task_id: "task-old-1",
      kind: "image",
      filename: "legacy_custom.png",
      extension: "png",
      mime: "image/png",
      size: 1024,
      created_at: 1_800_000_050,
      elapsed: 9,
      storage: "local_api",
    },
  ];
  let liveOutputs = [...baseOutputs];

  const snapshotBase = {
    ...makeSnapshot(),
    runtime: {
      ...makeSnapshot().runtime,
      state: "ready",
      id: "rt-outputs-filter",
      tasks: [
        {
          id: "task-fashion-running",
          kind: "comfyui_run",
          state: "running",
          model_id: "fashion-tryon-h3",
          summary: "AI 模特换装棚拍",
          progress: 42,
          message: "正在生成服装棚拍成片",
          elapsed_seconds: 15,
        },
        {
          id: "task-dh-queued",
          kind: "comfyui_run",
          state: "queued",
          model_id: "digital-human-infinitetalk",
          workflow_name: "口播数字人 · 长视频推荐版",
          summary: "排队中",
          queue_position: 1,
          created_at: 1_800_000_400,
        },
        {
          id: "task-fashion-queued",
          kind: "comfyui_run",
          state: "queued",
          model_id: "fashion-tryon-h3",
          workflow_name: "AI 模特换装棚拍",
          summary: "排队中",
          queue_position: 2,
          created_at: 1_800_000_410,
        },
      ],
      capabilities: ["comfyui_workflow_queue"],
      comfyui: {
        installed: true,
        running: true,
        state: "ready",
        queue_running: 1,
        queue_pending: 2,
      },
    },
    workflows: [
      {
        id: "digital-human-infinitetalk",
        name: "口播数字人 · 长视频推荐版",
        description: "InfiniteTalk 长视频数字人",
        source: "builtin",
        fields: [],
        node_count: 1,
        min_vram_mib: 16384,
        pipeline: { kind: "digital_human", video_backend: "infinitetalk" },
      },
      {
        id: "digital-human-longcat",
        name: "口播数字人 · 96GB 电影级旗舰版",
        description: "LongCat 旗舰数字人",
        source: "builtin",
        fields: [],
        node_count: 1,
        min_vram_mib: 81920,
        pipeline: {
          kind: "digital_human",
          video_backend: "longcat_avatar_native",
        },
      },
      {
        id: "fashion-tryon-h3",
        name: "AI 模特换装棚拍",
        description: "模特与服装一键棚拍换装",
        source: "builtin",
        fields: [],
        node_count: 1,
        min_vram_mib: 16384,
        pipeline: { kind: "fashion_tryon" },
      },
      {
        id: "anime-drama-2d",
        name: "2D 动漫 / 漫剧工坊",
        description: "2D 动漫分镜与视频生成",
        source: "builtin",
        fields: [],
        node_count: 1,
        min_vram_mib: 16384,
        pipeline: { kind: "anime_drama" },
      },
    ],
  };

  // Seed read baseline so dh_longcat + fashion_look_1 start unread while dh_infinitetalk + legacy are already read via baselineAt.
  await page.addInitScript(() => {
    window.localStorage.setItem(
      "colabone.outputs.read.v1",
      JSON.stringify({
        version: 1,
        initialized: true,
        baselineAt: 1_800_000_150,
        readIds: [],
        unreadIds: [],
      }),
    );
  });

  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/web/capabilities") {
      await json(route, {
        runtime: "web",
        version: "0.1.39",
        can_manage_workflow_shares: true,
        can_manage_web_console: false,
        can_download_output: true,
      });
    } else if (path === "/api/snapshot") {
      await json(route, { ...snapshotBase, comfy_outputs: liveOutputs });
    } else if (path === "/api/workflow-shares") {
      await json(route, { shares: [], active_count: 0, total_active_sessions: 0 });
    } else if (path === "/api/output-shares") {
      await json(route, {
        shares: [],
        items: [],
        active_count: 0,
        total_active_sessions: 0,
      });
    } else if (path.startsWith("/api/outputs/")) {
      await route.fulfill({ contentType: "image/png", body: png1x1 });
    } else {
      await json(route, { ok: true });
    }
  });

  await page.goto("/");
  await expect(page.getByTestId("nav-web-mode-badge")).toBeVisible();
  await page.getByRole("button", { name: "ComfyUI", exact: true }).click();

  // 1. Verify card outputs entry sits left of Share & Configure, merges digital human engines, and shows unread dots.
  const dhCard = page.locator(
    '.co-comfy-workflow-item[data-workflow-entry-key="colabone-digital-human-group"]',
  );
  const dhOutputsBtn = dhCard.getByTestId(
    "comfy-wf-outputs-colabone-digital-human-group",
  );
  const dhShareBtn = dhCard.getByTestId(
    "comfy-wf-quick-share-colabone-digital-human-group",
  );
  await expect(dhOutputsBtn).toBeVisible();
  await expect(
    dhCard.getByTestId("comfy-wf-outputs-count-colabone-digital-human-group"),
  ).toHaveText("2");
  await expect(
    dhCard.getByTestId("comfy-wf-outputs-unread-colabone-digital-human-group"),
  ).toBeVisible();
  const outBox = await dhOutputsBtn.boundingBox();
  const shareBox = await dhShareBtn.boundingBox();
  expect(outBox).not.toBeNull();
  expect(shareBox).not.toBeNull();
  expect(outBox!.x + outBox!.width).toBeLessThanOrEqual(shareBox!.x + 1);

  const fashionCard = page.locator(
    '.co-comfy-workflow-item[data-workflow-entry-key="fashion-tryon-h3"]',
  );
  await expect(
    fashionCard.getByTestId("comfy-wf-outputs-count-fashion-tryon-h3"),
  ).toHaveText("1");
  await expect(
    fashionCard.getByTestId("comfy-wf-outputs-unread-fashion-tryon-h3"),
  ).toBeVisible();

  const animeCard = page.locator(
    '.co-comfy-workflow-item[data-workflow-entry-key="anime-drama-2d"]',
  );
  await expect(
    animeCard.getByTestId("comfy-wf-outputs-count-anime-drama-2d"),
  ).toHaveCount(0);

  // 2. Opening Digital Human outputs locks drawer to that workflow, hides filter dropdown, and excludes unrelated fashion items/running card.
  await dhOutputsBtn.click();
  const drawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(drawer).toBeVisible();
  await expect(drawer.getByTestId("comfy-outputs-drawer-title")).toContainText(
    "口播数字人 · 输出结果",
  );
  await expect(drawer.getByTestId("comfy-outputs-count-tag")).toContainText(
    "2 件",
  );
  await expect(drawer.getByTestId("comfy-outputs-filter-bar")).toHaveCount(0);
  await expect(drawer.locator(".co-comfy-output-generating")).toHaveCount(0);
  await expect(drawer.locator(".co-comfy-output-item")).toHaveCount(2);
  await expect(drawer).toContainText("dh_infinitetalk.mp4");
  await expect(drawer).toContainText("dh_longcat.mp4");
  await expect(drawer).not.toContainText("fashion_look_1.png");

  // Scoped queue strip shows ONLY this workflow's 1 queued task and hides global Clear All so hidden workflows' tasks cannot be wiped.
  const queueStrip = drawer.getByTestId("comfy-outputs-queue-strip");
  await expect(queueStrip).toBeVisible();
  await queueStrip.getByTestId("comfy-outputs-queue-strip-toggle").click();
  await expect(queueStrip.getByTestId("workflow-queue-pending-item")).toHaveCount(1);
  await expect(queueStrip).toContainText("1/10");
  await expect(
    queueStrip.getByTestId("workflow-queue-clear-all-btn"),
  ).toHaveCount(0);

  // Scoped Mark-All-Read clears ONLY Digital Human unread state without bloating readIds with already-read items, leaving Fashion unread intact.
  await drawer.getByTestId("comfy-outputs-mark-all-read").click();
  await expect(drawer.getByTestId("comfy-outputs-unread-badge")).toHaveCount(0);
  const storedReadAfterScoped = await page.evaluate(() =>
    JSON.parse(window.localStorage.getItem("colabone.outputs.read.v1") || "{}"),
  );
  expect(storedReadAfterScoped.readIds).toEqual(["out-dh-lc"]);
  await drawer.locator(".ant-drawer-close").click();
  await expect(drawer).toBeHidden();
  await expect(
    dhCard.getByTestId("comfy-wf-outputs-unread-colabone-digital-human-group"),
  ).toHaveCount(0);
  await expect(
    fashionCard.getByTestId("comfy-wf-outputs-unread-fashion-tryon-h3"),
  ).toBeVisible();

  // 3. Opening a workflow with 0 outputs shows scoped empty state with direct Configure CTA.
  await animeCard.getByTestId("comfy-wf-outputs-anime-drama-2d").click();
  await expect(drawer).toBeVisible();
  await expect(drawer.getByTestId("comfy-outputs-filter-bar")).toHaveCount(0);
  await expect(drawer.getByTestId("comfy-outputs-empty-state")).toContainText(
    "「2D 动漫 / 漫剧工坊」暂无输出结果",
  );
  await drawer.getByTestId("comfy-outputs-empty-configure-btn").click();
  await expect(
    page.locator(".co-comfy-param-drawer-root .ant-drawer-content"),
  ).toBeVisible();
  await page.getByTestId("comfy-param-drawer-close-btn").click();

  // 4. Opening global Outputs Drawer shows filter dropdown, all workflows + deleted legacy outputs, and switches cleanly.
  await page.locator(".co-comfy-outputs-trigger").click();
  await expect(drawer).toBeVisible();
  await expect(drawer.getByTestId("comfy-outputs-drawer-title")).toContainText(
    "作品输出区",
  );
  await expect(drawer.getByTestId("comfy-outputs-count-tag")).toContainText(
    "4 件",
  );
  const filterBar = drawer.getByTestId("comfy-outputs-filter-bar");
  await expect(filterBar).toBeVisible();
  await expect(drawer.locator(".co-comfy-output-generating")).toHaveCount(1);
  await expect(drawer).toContainText("legacy_custom.png");
  // Global queue strip shows all 2 queued tasks and allows Clear All.
  await queueStrip.getByTestId("comfy-outputs-queue-strip-toggle").click();
  await expect(queueStrip.getByTestId("workflow-queue-pending-item")).toHaveCount(2);
  await expect(
    queueStrip.getByTestId("workflow-queue-clear-all-btn"),
  ).toBeVisible();

  // Filter to Fashion Try-On via dropdown; expanded queue strip collapses & hides Clear All since Digital Human also has a queued task.
  await filterBar.getByTestId("comfy-outputs-workflow-filter").click();
  const dropdown = page.locator(
    ".ant-select-dropdown:not(.ant-select-dropdown-hidden)",
  );
  await expect(dropdown).toBeVisible();
  await dropdown
    .locator(".ant-select-item-option")
    .filter({ hasText: "AI 模特换装棚拍" })
    .click();
  await expect(drawer.getByTestId("comfy-outputs-count-tag")).toContainText(
    "1 件",
  );
  await expect(drawer.locator(".co-comfy-output-generating")).toHaveCount(1);
  await expect(drawer).toContainText("fashion_look_1.png");
  await expect(drawer).not.toContainText("dh_longcat.mp4");
  await expect(drawer).not.toContainText("legacy_custom.png");
  await expect(
    queueStrip.getByTestId("comfy-outputs-queue-strip-toggle"),
  ).toHaveAttribute("aria-expanded", "false");
  await queueStrip.getByTestId("comfy-outputs-queue-strip-toggle").click();
  await expect(queueStrip.getByTestId("workflow-queue-pending-item")).toHaveCount(1);
  await expect(
    queueStrip.getByTestId("workflow-queue-clear-all-btn"),
  ).toHaveCount(0);

  // Reset filter via quick reset button
  await filterBar.getByTestId("comfy-outputs-filter-reset").click();
  await expect(drawer.getByTestId("comfy-outputs-count-tag")).toContainText(
    "4 件",
  );
  await expect(drawer).toContainText("dh_longcat.mp4");
  await expect(drawer).toContainText("legacy_custom.png");
});

test("guest share enables per-workflow outputs entry and filter dropdown for multi-workflow shares and hides them for single-workflow shares", async ({
  page,
}) => {
  const png1x1 = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==",
    "base64",
  );
  let workflowsForGuest = [
    {
      id: "fashion-tryon-h3",
      name: "AI 模特换装棚拍",
      description: "模特与服装一键棚拍换装",
      source: "builtin",
      fields: [],
      node_count: 1,
      min_vram_mib: 16384,
      pipeline: { kind: "fashion_tryon" },
    },
    {
      id: "anime-drama-2d",
      name: "2D 动漫 / 漫剧工坊",
      description: "2D 动漫分镜与视频生成",
      source: "builtin",
      fields: [],
      node_count: 1,
      min_vram_mib: 16384,
      pipeline: { kind: "anime_drama" },
    },
  ];
  let guestOutputs = [
    {
      id: "g-out-ft",
      workflow_id: "fashion-tryon-h3",
      workflow_name: "AI 模特换装棚拍",
      task_id: "gt-1",
      kind: "image",
      filename: "guest_fashion.png",
      extension: "png",
      mime: "image/png",
      size: 256,
      created_at: 1_800_000_200,
      storage: "local_api",
    },
    {
      id: "g-out-anime",
      workflow_id: "anime-drama-2d",
      workflow_name: "2D 动漫 / 漫剧工坊",
      task_id: "gt-2",
      kind: "image",
      filename: "guest_anime.png",
      extension: "png",
      mime: "image/png",
      size: 256,
      created_at: 1_800_000_100,
      storage: "local_api",
    },
  ];

  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/share/capabilities") {
      await json(route, {
        runtime: "web-share",
        version: "0.1.39",
        share_id: "guest-filter-test",
        title: "访客筛选测试空间",
        allowed_workflow_ids: workflowsForGuest.map((w) => w.id),
        allow_external_api: true,
        allow_gpu_use: false,
        allow_gpu_start: false,
        paused: false,
        can_download_output: true,
        can_delete_output: true,
      });
    } else if (path === "/api/share/snapshot") {
      await json(route, {
        ...makeSnapshot(),
        workflows: workflowsForGuest,
        comfy_outputs: guestOutputs,
        share: {
          id: "guest-filter-test",
          title: "访客筛选测试空间",
          allowed_workflow_ids: workflowsForGuest.map((w) => w.id),
          allow_gpu_use: false,
          allow_external_api: true,
          can_download_output: true,
          can_delete_output: true,
          paused: false,
        },
      });
    } else if (path.startsWith("/api/share/outputs/")) {
      await route.fulfill({ contentType: "image/png", body: png1x1 });
    } else {
      await json(route, { ok: true });
    }
  });

  // 1. Multi-workflow guest share: shows per-card outputs entry + global filter dropdown.
  await page.goto("/share");
  const guestFashionOutputsBtn = page.getByTestId(
    "comfy-wf-outputs-fashion-tryon-h3",
  );
  await expect(guestFashionOutputsBtn).toBeVisible();
  await expect(
    page.getByTestId("comfy-wf-outputs-count-fashion-tryon-h3"),
  ).toHaveText("1");
  await guestFashionOutputsBtn.click();
  const drawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(drawer).toBeVisible();
  await expect(drawer.getByTestId("comfy-outputs-drawer-title")).toContainText(
    "AI 模特换装棚拍 · 输出结果",
  );
  await expect(drawer.getByTestId("comfy-outputs-filter-bar")).toHaveCount(0);
  await expect(drawer).toContainText("guest_fashion.png");
  await expect(drawer).not.toContainText("guest_anime.png");
  await drawer.locator(".ant-drawer-close").click();
  await expect(drawer).toBeHidden();

  // Global guest outputs drawer shows filter bar and filters to 2D Anime.
  await page.getByTestId("workflow-share-outputs-btn").click();
  await expect(drawer).toBeVisible();
  await expect(drawer.getByTestId("comfy-outputs-filter-bar")).toBeVisible();
  await drawer.getByTestId("comfy-outputs-workflow-filter").click();
  await page
    .locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option")
    .filter({ hasText: "2D 动漫 / 漫剧工坊" })
    .click();
  await expect(drawer).toContainText("guest_anime.png");
  await expect(drawer).not.toContainText("guest_fashion.png");
  await drawer.locator(".ant-drawer-close").click();

  // 2. Single-workflow guest share: hides redundant card outputs button & global filter bar.
  workflowsForGuest = [workflowsForGuest[0]];
  guestOutputs = [guestOutputs[0]];
  await page.goto("/share");
  await expect(
    page.locator('.co-comfy-workflow-item[data-workflow-entry-key="fashion-tryon-h3"]'),
  ).toBeVisible();
  await expect(
    page.getByTestId("comfy-wf-outputs-fashion-tryon-h3"),
  ).toHaveCount(0);
  await page.getByTestId("workflow-share-outputs-btn").click();
  await expect(drawer).toBeVisible();
  await expect(drawer.getByTestId("comfy-outputs-filter-bar")).toHaveCount(0);
  await expect(drawer).toContainText("guest_fashion.png");
});
