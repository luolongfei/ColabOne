import { test, expect, type Page, type Route } from "@playwright/test";

type ColabOneShareFixture = ReturnType<typeof makeShare>;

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
    settings: { gpu: "T4", idle_minutes: 30, locale: "zh-CN" },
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
