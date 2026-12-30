import { test, expect } from "@playwright/test";
import fs from "node:fs";
import { fileURLToPath } from "node:url";

const EXPECTED_APP_VERSION = `v${
  JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../console/mygo.json", import.meta.url)),
      "utf8",
    ),
  ).version
}`;

async function mock(page: any, ready = false, path = "/") {
  await page.addInitScript(
    ({ ready }: any) => {
      const state: any = {
        runtime: {
          state: ready ? "ready" : "stopped",
          protocol: 7,
          capabilities: ["public_api", "comfyui"],
          active_engine: null,
          gpu: ready
            ? { name: "NVIDIA T4", total_mib: 15360, used_mib: 700 }
            : undefined,
          location: ready
            ? {
                country: "US",
                country_name: "美国",
                region: "俄勒冈",
                zone: "us-west1-b",
              }
            : undefined,
          id: ready ? "test-runtime" : undefined,
          disk_free: 90 * 1024 ** 3,
          resources: ready
            ? {
                gpu: {
                  name: "NVIDIA T4",
                  total_mib: 15360,
                  used_mib: 700,
                  util_percent: 34,
                  temp_c: 56,
                  power_w: 42,
                  power_limit_w: 70,
                },
                memory: {
                  total_bytes: 12.7 * 1024 ** 3,
                  used_bytes: 4.2 * 1024 ** 3,
                  available_bytes: 8.5 * 1024 ** 3,
                  percent: 33.1,
                },
                disk: {
                  total_bytes: 112 * 1024 ** 3,
                  used_bytes: 22 * 1024 ** 3,
                  free_bytes: 90 * 1024 ** 3,
                  percent: 19.6,
                  read_bps: 12 * 1024 ** 2,
                  write_bps: 4 * 1024 ** 2,
                },
                cpu: {
                  cores: 2,
                  percent: 24.5,
                },
                history: [
                  {
                    t: Date.now() / 1000 - 2,
                    vram_pct: 4.6,
                    gpu_util: 20,
                    ram_pct: 31.5,
                    cpu_pct: 19,
                    disk_pct: 19.6,
                    disk_read_bps: 8 * 1024 ** 2,
                    disk_write_bps: 2 * 1024 ** 2,
                  },
                  {
                    t: Date.now() / 1000 - 1,
                    vram_pct: 4.6,
                    gpu_util: 34,
                    ram_pct: 33.1,
                    cpu_pct: 24.5,
                    disk_pct: 19.6,
                    disk_read_bps: 12 * 1024 ** 2,
                    disk_write_bps: 4 * 1024 ** 2,
                  },
                ],
              }
            : undefined,
          tasks: [],
          drive: {
            connected: ready,
            mode: ready ? "mount" : "disabled",
            remote_folder: "ColabOne_Drive",
            pending: 0,
            error: "",
          },
          comfyui: {
            installed: ready,
            running: false,
            state: "stopped",
            port: 8188,
            tag: "v0.46.0",
            queue_running: 0,
            queue_pending: 0,
            error: "",
            canvas: {
              state: "stopped",
              enabled: false,
              mode: "named",
              url: "",
              error: "",
              checked_at: 0,
              active_connections: 0,
            },
          },
        },
        models: [
          {
            id: "qwen",
            name: "Qwen2.5 · 0.5B",
            description: "轻量验收模型 · Q4_K_M",
            repo: "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
            common: true,
            custom: false,
            size: 491000000,
            min_vram_mib: 2048,
            downloaded: false,
            loaded: false,
            files: [],
          },
        ],
        common_repos: [],
        workflows: [],
        comfy_outputs: [],
        comfy_canvas_settings: {
          mode: "named",
          domain: "",
          has_token: false,
        },
        logs: [
          {
            id: 1,
            time: Date.now() / 1000,
            source: "客户端",
            level: "info",
            message: "已恢复本机保存的 Google 登录；到期自动续期",
          },
        ],
        account: {
          logged_in: ready,
          balance: 100,
          rate: ready ? 1.5 : 0,
          assignments: ready ? 1 : 0,
          checked_at: Date.now() / 1000,
        },
        operation: null,
        error: "",
        auth_url: "",
        setup: {
          colab: ready,
          drive: ready,
          drive_authorized: ready,
          hf: false,
        },
        settings: {
          gpu: "G4",
          idle_minutes: 30,
          idle_countdown_seconds: 60,
          auto_drive: true,
          auto_start_public_api: true,
          comfy_show_studio_tab: true,
          comfy_show_live_tab: true,
          comfy_show_builtin_workflows: true,
          download_threads: 16,
          assign_max_attempts: 30,
          assign_retry_interval_seconds: 0,
        },
      };
      const calls: any[] = [];
      const canvasOpenCalls: any[] = [];
      const exportCalls: any[] = [];
      const logDrawerCalls: any[] = [];
      const nativeLocales: string[] = [];
      const localeCommands: any[] = [];
      const billingUsageCalls: any[] = [];
      const repoMetaCalls: any[] = [];
      const defaultUpdateState: any = {
        status: "up_to_date",
        current_version: "0.1.6",
        available_version: "",
        is_prerelease: false,
        is_rollback: false,
        release_date: "",
        release_url: "https://github.com/luolongfei/ColabOne/releases",
        notes_raw: "",
        notes_zh: "",
        notes_en: "",
        downloaded_bytes: 0,
        total_bytes: 0,
        progress_percent: 0,
        speed_bps: 0,
        can_self_update: true,
        disabled_reason: "",
        auto_check: true,
        include_prerelease: false,
        skipped_version: "",
        last_checked_at: 0,
        error_code: "",
        error_message: "",
        rollback_versions: [],
      };
      const updateState: any = (window as any).__initialUpdateState
        ? { ...defaultUpdateState, ...(window as any).__initialUpdateState }
        : { ...defaultUpdateState };
      const rollbackVersions: any[] = Array.isArray(
        (window as any).__initialRollbackVersions,
      )
        ? [...(window as any).__initialRollbackVersions]
        : [];
      const updateCalls: any[] = [];
      const defaultCloseBehaviorState = {
        behavior: "ask",
        default_choice: "quit",
        can_background: true,
      };
      const closeBehaviorState: any = (window as any).__initialCloseBehaviorState
        ? {
            ...defaultCloseBehaviorState,
            ...(window as any).__initialCloseBehaviorState,
          }
        : { ...defaultCloseBehaviorState };
      const closeBehaviorCalls: any[] = [];
      const openedUrls: string[] = [];
      const mygoEventListeners = new Map<string, Set<(payload: any) => void>>();
      const subscribeMyGoEvent = (
        name: string,
        listener: (payload: any) => void,
      ) => {
        let listeners = mygoEventListeners.get(name);
        if (!listeners) {
          listeners = new Set();
          mygoEventListeners.set(name, listeners);
        }
        listeners.add(listener);
        return () => {
          listeners?.delete(listener);
        };
      };
      const savedSecrets: {
        apiTunnelToken: string;
        canvasTunnelToken: string;
        hfToken: string;
        assignProxy: string;
      } = {
        apiTunnelToken: "",
        canvasTunnelToken: "",
        hfToken: "",
        assignProxy: "",
      };
      (window as any).__state = state;
      (window as any).__calls = calls;
      (window as any).__savedSecrets = savedSecrets;
      (window as any).__canvasOpenCalls = canvasOpenCalls;
      (window as any).__exportCalls = exportCalls;
      (window as any).__logDrawerCalls = logDrawerCalls;
      (window as any).__nativeLocales = nativeLocales;
      (window as any).__localeCommands = localeCommands;
      (window as any).__billingUsageCalls = billingUsageCalls;
      (window as any).__repoMetaCalls = repoMetaCalls;
      (window as any).__updateState = updateState;
      (window as any).__updateCalls = updateCalls;
      (window as any).__closeBehaviorState = closeBehaviorState;
      (window as any).__closeBehaviorCalls = closeBehaviorCalls;
      const migrationCalls: any[] = [];
      (window as any).__migrationCalls = migrationCalls;
      (window as any).__openedUrls = openedUrls;
      (window as any).__emitMyGoEvent = (name: string, payload: any) => {
        const listeners = mygoEventListeners.get(name);
        if (!listeners) return;
        for (const listener of Array.from(listeners)) {
          listener(payload);
        }
      };
      (window as any).mygo = {
        call: async (method: string, ...args: any[]) => {
          const request = args[0];
          if (method === "ColabOneDesktop.OpenURL") {
            openedUrls.push(String(request ?? ""));
            return;
          }
          if (
            method === "ColabOneDesktop.GetMigrationExportSummary" ||
            method === "ColabOneDesktop.ExportMigrationFile" ||
            method === "ColabOneDesktop.PickMigrationFile" ||
            method === "ColabOneDesktop.DecryptMigrationPreview" ||
            method === "ColabOneDesktop.ApplyMigrationPreview" ||
            method === "ColabOneDesktop.CancelMigrationSession"
          ) {
            migrationCalls.push({ method, args });
            if (typeof (window as any).__onMigrationCall === "function") {
              const override = await (window as any).__onMigrationCall(
                method,
                args,
                state,
              );
              if (override !== undefined) {
                return override;
              }
            }
            if (method === "ColabOneDesktop.GetMigrationExportSummary") {
              return {
                app_version: "v0.1.8",
                source_os: "windows",
                has_active_operation: Boolean(state.operation),
                has_running_instances: state.runtime.state === "ready",
                modules: [
                  {
                    id: "account",
                    included: true,
                    has_data: Boolean(state.setup.colab),
                    account: {
                      has_login: Boolean(state.setup.colab),
                      persistent_login: Boolean(state.setup.persistent_login),
                      email: state.account?.email || "",
                      has_drive_scope: Boolean(state.setup.drive_authorized),
                      has_cloud_project: Boolean(state.setup.drive_headless),
                    },
                  },
                  {
                    id: "credentials",
                    included: true,
                    has_data: true,
                    credentials: {
                      has_hf_token: Boolean(state.setup.hf),
                      has_assign_proxy: Boolean(state.assign_proxy_settings?.has_proxy),
                      has_public_api: Boolean(state.api_settings?.domain),
                      public_api_domain: state.api_settings?.domain || "",
                      has_comfy_canvas: Boolean(state.comfy_canvas_settings?.domain),
                      comfy_canvas_domain: state.comfy_canvas_settings?.domain || "",
                      configured_count: 2,
                    },
                  },
                  {
                    id: "settings",
                    included: true,
                    has_data: true,
                    settings: {
                      gpu: state.settings.gpu || "G4",
                      idle_minutes: state.settings.idle_minutes || 30,
                      download_threads: state.settings.download_threads || 16,
                      auto_drive: Boolean(state.settings.auto_drive),
                      assign_proxy_enabled: Boolean(state.settings.assign_proxy_enabled),
                      locale: state.settings.locale || "zh-CN",
                      appearance: "light",
                      close_behavior: closeBehaviorState.behavior,
                      privacy_mask_default: false,
                    },
                  },
                  {
                    id: "library_workflows",
                    included: true,
                    has_data: true,
                    library_workflows: {
                      common_model_count: 2,
                      custom_model_count: 1,
                      common_repo_count: 3,
                      api_id_override_count: 1,
                      custom_workflow_count: 2,
                    },
                  },
                  {
                    id: "cu_usage",
                    included: true,
                    has_data: true,
                    cu_usage: { account_count: 1, bucket_count: 16, day_count: 5 },
                  },
                  {
                    id: "workflow_drafts",
                    included: true,
                    has_data: true,
                    workflow_drafts: { draft_count: 1, field_count: 3 },
                  },
                ],
              };
            }
            if (method === "ColabOneDesktop.ExportMigrationFile") {
              return {
                cancelled: false,
                filename: "ColabOne-Backup-20261124.colabone",
                size_bytes: 4096,
                modules: request?.modules || [],
              };
            }
            if (method === "ColabOneDesktop.PickMigrationFile") {
              return {
                cancelled: false,
                file_token: "file-tok-1",
                filename: "ColabOne-Backup-20261124.colabone",
                file_size: 4096,
                schema_version: 1,
              };
            }
            if (method === "ColabOneDesktop.DecryptMigrationPreview") {
              if (args[1] !== "secret123") {
                throw new Error("迁移密码错误或文件已被篡改，请重试");
              }
              return {
                preview_id: "prev-1",
                filename: "ColabOne-Backup-20261124.colabone",
                app_version: "v0.1.8",
                exported_at: "2026-11-24T12:00:00Z",
                source_os: "darwin",
                schema_version: 1,
                has_active_operation: Boolean(state.operation),
                has_running_instances: state.runtime.state === "ready",
                can_run_in_background: closeBehaviorState.can_background,
                modules: [
                  {
                    id: "account",
                    included: true,
                    has_data: true,
                    account: {
                      has_login: true,
                      persistent_login: true,
                      email: "migrated@example.com",
                      has_drive_scope: true,
                      has_cloud_project: true,
                    },
                  },
                  {
                    id: "credentials",
                    included: true,
                    has_data: true,
                    credentials: {
                      has_hf_token: true,
                      has_assign_proxy: false,
                      has_public_api: true,
                      public_api_domain: "api.migrated.dev",
                      has_comfy_canvas: false,
                      comfy_canvas_domain: "",
                      configured_count: 2,
                    },
                  },
                  {
                    id: "settings",
                    included: true,
                    has_data: true,
                    settings: {
                      gpu: "L4",
                      idle_minutes: 60,
                      download_threads: 32,
                      auto_drive: true,
                      assign_proxy_enabled: false,
                      locale: "zh-CN",
                      appearance: "dark",
                      close_behavior: "background",
                      privacy_mask_default: true,
                    },
                  },
                  {
                    id: "library_workflows",
                    included: true,
                    has_data: true,
                    library_workflows: {
                      common_model_count: 2,
                      custom_model_count: 1,
                      common_repo_count: 3,
                      api_id_override_count: 1,
                      custom_workflow_count: 2,
                    },
                  },
                  {
                    id: "cu_usage",
                    included: false,
                    has_data: false,
                  },
                  {
                    id: "workflow_drafts",
                    included: true,
                    has_data: true,
                    workflow_drafts: { draft_count: 1, field_count: 4 },
                  },
                ],
                warnings: state.runtime.state === "ready" ? ["active_instances_block_account"] : [],
              };
            }
            if (method === "ColabOneDesktop.ApplyMigrationPreview") {
              const mods = Array.isArray(request?.modules) ? request.modules : [];
              if (mods.includes("account")) {
                state.setup.colab = true;
                state.setup.persistent_login = true;
                state.account.logged_in = true;
                state.account.email = "migrated@example.com";
              }
              if (mods.includes("settings")) {
                state.settings.gpu = "L4";
                state.settings.idle_minutes = 60;
              }
              return {
                applied_modules: mods,
                account_imported: mods.includes("account"),
                account_logged_in: mods.includes("account"),
                account_email: mods.includes("account") ? "migrated@example.com" : "",
                applied_ui_prefs: mods.includes("settings")
                  ? {
                      appearance: "dark",
                      locale: "zh-CN",
                      privacy_mask_default: true,
                    }
                  : undefined,
                close_behavior: mods.includes("settings") ? "background" : "",
                warnings: [],
              };
            }
            return;
          }
          if (method === "ColabOneDesktop.GetCloseBehavior") {
            return { ...closeBehaviorState };
          }
          if (method === "ColabOneDesktop.SetCloseBehavior") {
            const nextBehavior = String(args[0] ?? "ask");
            closeBehaviorState.behavior = nextBehavior;
            closeBehaviorCalls.push({ method: "set", behavior: nextBehavior });
            const next = { ...closeBehaviorState };
            (window as any).__emitMyGoEvent("colabone-close-behavior", next);
            return next;
          }
          if (method === "ColabOneDesktop.ResolveCloseRequest") {
            const action = String(args[0] ?? "quit");
            const remember = Boolean(args[1]);
            closeBehaviorCalls.push({ method: "resolve", action, remember });
            if (remember && (action === "quit" || action === "background")) {
              closeBehaviorState.behavior = action;
              (window as any).__emitMyGoEvent("colabone-close-behavior", {
                ...closeBehaviorState,
              });
            }
            return;
          }
          if (
            method === "ColabOneDesktop.GetUpdateState" ||
            method === "ColabOneDesktop.CheckForUpdate" ||
            method === "ColabOneDesktop.StartUpdateInstall" ||
            method === "ColabOneDesktop.ListRollbackVersions" ||
            method === "ColabOneDesktop.StartUpdateRollback" ||
            method === "ColabOneDesktop.CancelUpdateInstall" ||
            method === "ColabOneDesktop.SkipUpdateVersion" ||
            method === "ColabOneDesktop.SetUpdatePreferences" ||
            method === "ColabOneDesktop.RelaunchForUpdate"
          ) {
            if (method === "ColabOneDesktop.CheckForUpdate") {
              updateCalls.push({ method: "check", manual: args[0] });
            } else if (method === "ColabOneDesktop.StartUpdateInstall") {
              updateCalls.push({ method: "install" });
            } else if (method === "ColabOneDesktop.ListRollbackVersions") {
              updateCalls.push({
                method: "listRollback",
                forceRefresh: Boolean(args[0]),
              });
            } else if (method === "ColabOneDesktop.StartUpdateRollback") {
              updateCalls.push({ method: "rollback", version: args[0] });
            } else if (method === "ColabOneDesktop.CancelUpdateInstall") {
              updateCalls.push({ method: "cancel" });
            } else if (method === "ColabOneDesktop.SkipUpdateVersion") {
              updateCalls.push({ method: "skip", version: args[0] });
            } else if (method === "ColabOneDesktop.SetUpdatePreferences") {
              updateCalls.push({
                method: "prefs",
                autoCheck: args[0],
                includePrerelease: args[1],
              });
            } else if (method === "ColabOneDesktop.RelaunchForUpdate") {
              updateCalls.push({ method: "relaunch" });
            }
            if (typeof (window as any).__onUpdateCall === "function") {
              const override = await (window as any).__onUpdateCall(
                method,
                args,
                updateState,
              );
              if (override !== undefined) {
                return override;
              }
            }
            if (method === "ColabOneDesktop.GetUpdateState") {
              return { ...updateState };
            }
            if (method === "ColabOneDesktop.ListRollbackVersions") {
              if (
                typeof (window as any).__onListRollbackVersions === "function"
              ) {
                return await (window as any).__onListRollbackVersions(
                  Boolean(args[0]),
                  rollbackVersions,
                );
              }
              return rollbackVersions.map((item) => ({ ...item }));
            }
            if (method === "ColabOneDesktop.CheckForUpdate") {
              if (typeof (window as any).__onCheckForUpdate === "function") {
                return await (window as any).__onCheckForUpdate(
                  args[0],
                  updateState,
                );
              }
              return { ...updateState };
            }
            if (method === "ColabOneDesktop.StartUpdateInstall") {
              if (typeof (window as any).__onStartUpdateInstall === "function") {
                return await (window as any).__onStartUpdateInstall(updateState);
              }
              updateState.status = "ready_to_restart";
              updateState.is_rollback = false;
              updateState.progress_percent = 100;
              const next = { ...updateState };
              (window as any).__emitMyGoEvent("colabone-update", next);
              return next;
            }
            if (method === "ColabOneDesktop.StartUpdateRollback") {
              if (
                typeof (window as any).__onStartUpdateRollback === "function"
              ) {
                return await (window as any).__onStartUpdateRollback(
                  args[0],
                  updateState,
                );
              }
              updateState.status = "ready_to_restart";
              updateState.is_rollback = true;
              updateState.available_version = String(args[0] ?? "");
              updateState.release_url = `https://github.com/luolongfei/ColabOne/releases/tag/v${updateState.available_version}`;
              updateState.progress_percent = 100;
              const next = { ...updateState };
              (window as any).__emitMyGoEvent("colabone-update", next);
              return next;
            }
            if (method === "ColabOneDesktop.CancelUpdateInstall") {
              if (updateState.is_rollback) {
                updateState.status = "up_to_date";
                updateState.is_rollback = false;
                updateState.available_version = "";
              } else {
                updateState.status = "available";
              }
              updateState.progress_percent = 0;
              const next = { ...updateState };
              (window as any).__emitMyGoEvent("colabone-update", next);
              return next;
            }
            if (method === "ColabOneDesktop.SkipUpdateVersion") {
              updateState.skipped_version = args[0];
              updateState.status = "up_to_date";
              updateState.available_version = "";
              const next = { ...updateState };
              (window as any).__emitMyGoEvent("colabone-update", next);
              return next;
            }
            if (method === "ColabOneDesktop.SetUpdatePreferences") {
              updateState.auto_check = Boolean(args[0]);
              updateState.include_prerelease = Boolean(args[1]);
              const next = { ...updateState };
              (window as any).__emitMyGoEvent("colabone-update", next);
              return next;
            }
            if (method === "ColabOneDesktop.RelaunchForUpdate") {
              return;
            }
          }
          if (method === "ColabOneDesktop.SetAppearance") {
            (window as any).__nativeAppearance = request;
            return;
          }
          if (method === "ColabOneDesktop.SystemAppearance") {
            return (window as any).__mockSystemAppearance ?? "";
          }
          if (method === "ColabOneDesktop.SetLocale") {
            nativeLocales.push(String(request ?? ""));
            return;
          }
          if (method === "ColabOneDesktop.GetLogDrawerState") {
            if (typeof (window as any).__onGetLogDrawerState === "function") {
              return await (window as any).__onGetLogDrawerState();
            }
            return { open: false, standalone: false, expanded: false, delta: 0 };
          }
          if (method === "ColabOneDesktop.SetLogDrawer") {
            const [open, width] = args;
            logDrawerCalls.push({ open, width });
            if (typeof (window as any).__onSetLogDrawer === "function") {
              return await (window as any).__onSetLogDrawer(!!open, width);
            }
            return { open: !!open, standalone: false, expanded: false, delta: 0 };
          }
          if (method === "ColabOneDesktop.OpenComfyCanvas") {
            canvasOpenCalls.push(request);
            return;
          }
          if (method === "ColabOneDesktop.ExportWorkflowOutput") {
            exportCalls.push(request);
            return "/tmp/exported-output.png";
          }
          if (method === "ColabOneDesktop.WriteClipboard") {
            (window as any).__clipboard = request;
            return;
          }
          if (method === "ColabOneDesktop.Snapshot") return JSON.stringify(state);
          if (method === "ColabOneDesktop.Command") {
            if (request.action === "runtime.activity") {
              (window as any).__activity =
                ((window as any).__activity || 0) + 1;
              return JSON.stringify({ ok: true });
            }
            if (request.action === "locale.set") {
              localeCommands.push(request.payload);
              if (request.payload?.persist && request.payload?.locale) {
                state.settings.locale = request.payload.locale;
              }
              return JSON.stringify({
                locale: request.payload?.locale || "zh-CN",
                persisted: !!request.payload?.persist,
              });
            }
            if (request.action === "billing.usage") {
              billingUsageCalls.push(request.payload || {});
              const loggedIn = !!(state.account?.logged_in || state.setup?.colab);
              const start = Number(request.payload?.start || Math.floor(Date.now() / 1000) - 86400);
              const end = Number(request.payload?.end || Math.floor(Date.now() / 1000));
              if (!loggedIn) {
                return JSON.stringify({
                  logged_in: false,
                  bucket_seconds: 1800,
                  retention_days: 365,
                  start,
                  end,
                  available_dates: [],
                  active_dates: [],
                  buckets: [],
                });
              }
              const customFn = (window as any).__onBillingUsage;
              if (typeof customFn === "function") {
                return JSON.stringify(customFn(request.payload || {}, state));
              }
              const nowSec = Math.floor(Date.now() / 1000);
              const alignedNow = nowSec - (nowSec % 1800);
              const allBuckets: any[] = Array.isArray((window as any).__billingUsageBuckets)
                ? (window as any).__billingUsageBuckets
                : [
                    {
                      ts: alignedNow - 7200,
                      duration: 1800,
                      consumed: 0.98,
                      topup: 0,
                      balance_start: 102.48,
                      balance_end: 101.5,
                      has_balance: true,
                      rate_avg: 1.96,
                      rate_max: 1.96,
                      active_seconds: 1800,
                      max_instances: 1,
                      samples: 60,
                      estimated: false,
                    },
                    {
                      ts: alignedNow - 3600,
                      duration: 1800,
                      consumed: 1.5,
                      topup: 0,
                      balance_start: 101.5,
                      balance_end: 100.0,
                      has_balance: true,
                      rate_avg: 3.0,
                      rate_max: 3.5,
                      active_seconds: 1800,
                      max_instances: 1,
                      samples: 60,
                      estimated: false,
                    },
                  ];
              const fmtDate = (sec: number) => {
                const d = new Date(sec * 1000);
                return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
              };
              const availDates = Array.from(new Set(allBuckets.map((b) => fmtDate(b.ts)))).sort();
              const activeDates = Array.from(
                new Set(allBuckets.filter((b) => b.consumed > 0).map((b) => fmtDate(b.ts))),
              ).sort();
              const filtered = allBuckets.filter((b) => b.ts + (b.duration || 1800) > start && b.ts < end);
              const prior = allBuckets.filter((b) => b.ts + (b.duration || 1800) <= start && b.has_balance);
              const initialBalance = prior.length ? prior[prior.length - 1].balance_end : 102.48;
              return JSON.stringify({
                logged_in: true,
                bucket_seconds: 1800,
                retention_days: 365,
                start,
                end,
                current_balance: state.account?.balance ?? 100,
                current_rate: state.account?.rate ?? 0,
                checked_at: state.account?.checked_at ?? nowSec,
                initial_balance: initialBalance,
                available_dates: availDates,
                active_dates: activeDates,
                buckets: filtered,
              });
            }
            if (request.action === "hub.repos_meta") {
              repoMetaCalls.push(request.payload || {});
              const customFn = (window as any).__onHubReposMeta;
              if (typeof customFn === "function") {
                return JSON.stringify(customFn(request.payload || {}, state));
              }
              return JSON.stringify({ items: {} });
            }
            calls.push(request);
            const { action, payload } = request;
            if (action === "account.type.save") {
              state.account.account_type = payload.account_type;
              for (const item of state.saved_accounts || []) {
                if (item.email && payload.email && item.email.toLowerCase() === String(payload.email).toLowerCase()) {
                  item.account_type = payload.account_type;
                }
              }
            }
            if (action === "account.switch") {
              const target = (state.saved_accounts || []).find((a: any) => a.id === payload?.account_id);
              if (target) {
                for (const item of state.saved_accounts || []) {
                  item.active = item.id === target.id;
                }
                state.setup.colab = true;
                state.setup.persistent_login = Boolean(target.persistent_login);
                state.account = {
                  logged_in: true,
                  account_id: target.id,
                  email: target.email,
                  name: target.name || "",
                  note: target.note || "",
                  account_type: target.account_type || "",
                  balance: state.account?.balance ?? 100,
                  rate: 0,
                  assignments: 0,
                  checked_at: Date.now() / 1000,
                };
              }
            }
            if (action === "account.logout") {
              for (const item of state.saved_accounts || []) {
                item.active = false;
              }
              state.setup.colab = false;
              state.account = { logged_in: false };
            }
            if (action === "account.remove") {
              const list = state.saved_accounts || [];
              const target = list.find((a: any) => a.id === payload?.account_id);
              state.saved_accounts = list.filter((a: any) => a.id !== payload?.account_id);
              if (target?.active) {
                state.setup.colab = false;
                state.account = { logged_in: false };
              }
            }
            if (action === "account.note.save") {
              const target = (state.saved_accounts || []).find((a: any) => a.id === payload?.account_id);
              if (target) {
                target.note = String(payload?.note || "").trim();
                if (target.active) {
                  state.account.note = target.note;
                }
              }
            }
            if (action === "auth.colab.cancel") {
              if (state.operation?.kind === "google_login" && state.operation?.cancellable) {
                state.operation = null;
                state.auth_url = "";
                return JSON.stringify({ ok: true, cancelled: true });
              }
              return JSON.stringify({ ok: true, cancelled: false });
            }
            if (action === "settings.save") {
              for (const k of [
                "gpu",
                "idle_minutes",
                "auto_drive",
                "auto_start_public_api",
                "comfy_show_studio_tab",
                "comfy_show_live_tab",
                "comfy_show_builtin_workflows",
                "download_threads",
                "assign_max_attempts",
                "assign_retry_interval_seconds",
              ]) {
                if (payload && k in payload) state.settings[k] = payload[k];
              }
              if (payload?.hf_token && String(payload.hf_token).trim()) {
                savedSecrets.hfToken = String(payload.hf_token).trim();
                state.setup.hf = true;
              }
              if (payload?.clear_assign_proxy) {
                savedSecrets.assignProxy = "";
                state.settings.assign_proxy_enabled = false;
                state.assign_proxy_settings = {
                  enabled: false,
                  has_proxy: false,
                  masked_url: "",
                  has_auth: false,
                };
              } else {
                if (payload?.assign_proxy && String(payload.assign_proxy).trim()) {
                  const rawUrl = String(payload.assign_proxy).trim();
                  savedSecrets.assignProxy = rawUrl;
                  let masked = rawUrl;
                  let hasAuth = false;
                  try {
                    const u = new URL(rawUrl);
                    hasAuth = Boolean(u.username || u.password);
                    masked = `${u.protocol}//${u.host}`;
                  } catch {
                    // keep raw
                  }
                  const enabled =
                    "assign_proxy_enabled" in payload
                      ? Boolean(payload.assign_proxy_enabled)
                      : true;
                  state.settings.assign_proxy_enabled = enabled;
                  state.assign_proxy_settings = {
                    enabled,
                    has_proxy: true,
                    masked_url: masked,
                    has_auth: hasAuth,
                  };
                } else if (payload && "assign_proxy_enabled" in payload) {
                  const enabled = Boolean(payload.assign_proxy_enabled);
                  state.settings.assign_proxy_enabled = enabled;
                  state.assign_proxy_settings = {
                    ...(state.assign_proxy_settings || {
                      has_proxy: Boolean(savedSecrets.assignProxy),
                      masked_url: "",
                      has_auth: false,
                    }),
                    enabled,
                  };
                }
              }
            }
            if (action === "settings.hf_token") {
              return JSON.stringify({ token: savedSecrets.hfToken });
            }
            if (action === "settings.assign_proxy") {
              return JSON.stringify({ url: savedSecrets.assignProxy || "" });
            }
            if (action === "settings.assign_proxy.test") {
              return JSON.stringify({ ok: true, latency_ms: 42, proxy: "MOCK" });
            }
            if (action === "api.save") {
              const rawDomain = (payload?.domain || "").trim();
              const normalized = rawDomain
                ? rawDomain.startsWith("https://")
                  ? rawDomain
                  : `https://${rawDomain}`
                : "";
              if (payload?.tunnel_token && String(payload.tunnel_token).trim()) {
                savedSecrets.apiTunnelToken = String(payload.tunnel_token).trim();
              }
              state.api_settings = {
                mode: "named",
                domain: normalized,
                has_token: !!savedSecrets.apiTunnelToken || !!state.api_settings?.has_token,
                has_key: !!state.api_settings?.has_key,
              };
              return JSON.stringify({ ok: true });
            }
            if (action === "api.tunnel_token") {
              return JSON.stringify({ token: savedSecrets.apiTunnelToken });
            }
            if (action === "api.key") {
              return JSON.stringify({ key: "sk-test-privacy-key-999" });
            }
            if (action === "api.compaction.save") {
              const mode = payload?.mode || "auto";
              const trigger_pct = Number(payload?.trigger_pct ?? 75);
              state.api_settings = {
                ...(state.api_settings || {
                  mode: "named",
                  domain: "",
                  has_token: false,
                  has_key: false,
                }),
                compaction_mode: mode,
                compaction_trigger_pct: trigger_pct,
                supports_compaction_v2: true,
              };
              if (state.runtime?.public_api) {
                state.runtime.public_api.compaction_policy = { mode, trigger_pct };
              }
              return JSON.stringify({
                ok: true,
                mode,
                trigger_pct,
                synced: state.runtime?.state === "ready",
              });
            }
            if (action === "api.reasoning.save") {
              const default_effort = payload?.default_effort || "high";
              const override_client =
                typeof payload?.override_client === "boolean"
                  ? payload.override_client
                  : true;
              state.api_settings = {
                ...(state.api_settings || {
                  mode: "named",
                  domain: "",
                  has_token: false,
                  has_key: false,
                }),
                reasoning_default_effort: default_effort,
                reasoning_override_client: override_client,
                supports_reasoning_policy: true,
              };
              if (state.runtime?.public_api) {
                state.runtime.public_api.reasoning_policy = {
                  default_effort,
                  override_client,
                };
              }
              return JSON.stringify({
                ok: true,
                default_effort,
                override_client,
                synced: state.runtime?.state === "ready",
              });
            }
            if (action === "api.compaction.detail") {
              const custom = (window as any).__compactionDetails?.[payload?.request_id];
              if (custom) return JSON.stringify(custom);
              return JSON.stringify({
                request_id: payload?.request_id || "req-cmp-1",
                seq: 1,
                kind: "responses",
                endpoint: "/v1/responses",
                model: "test-model",
                created_at: Math.floor(Date.now() / 1000),
                trigger: "proactive",
                policy_mode: "auto",
                header_override: false,
                stage: "summary",
                original_tokens: 28000,
                compacted_tokens: 6400,
                saved_tokens: 21600,
                saved_pct: 77.1,
                context_length: 32768,
                trigger_budget_tokens: 24576,
                duration_ms: 420,
                cache_hit: false,
                pruned_tool_outputs_count: 2,
                summarized_groups_count: 8,
                retained_groups_count: 3,
                chunks_count: 2,
                summary_text:
                  "## Primary Goal & Constraints\n- Upgrade compaction pipeline safely\n" +
                  "## Active State & Modified Artifacts\n- server/public_api.py\n" +
                  "## Verified Findings & Decisions\n- Keep KV cache prefix immutable\n" +
                  "## Failed Attempts & Dead Ends\n- None\n" +
                  "## Open Issues & Risks\n- None\n" +
                  "## Exact Next Step\n- Run offline checks",
                before_outline: {
                  total_messages: 18,
                  total_groups: 11,
                  roles_count: { system: 1, user: 6, assistant: 6, tool: 5 },
                  tool_calls_count: 5,
                  summarized_groups: 8,
                  retained_recent_groups: 3,
                  pruned_tools: [
                    {
                      name: "run_pytest",
                      orig_tokens: 3400,
                      pruned_tokens: 160,
                      preview: "FAILED tests/test_auth.py::test_refresh",
                    },
                  ],
                  segments: [
                    {
                      index: 0,
                      role: "system",
                      tokens: 420,
                      disposition: "system",
                      preview: "You are Codex.",
                    },
                    {
                      index: 1,
                      role: "user",
                      tokens: 900,
                      disposition: "summarized",
                      preview: "Upgrade compaction pipeline safely",
                    },
                    {
                      index: 11,
                      role: "user",
                      tokens: 220,
                      disposition: "kept",
                      preview: "Verify tests now",
                    },
                  ],
                },
              });
            }
            if (action === "runtime.start.cancel") {
              if (
                state.operation?.kind === "runtime_start" &&
                state.operation?.cancellable
              ) {
                if ((window as any).__deferStartCancel) {
                  state.operation = {
                    ...state.operation,
                    title: "正在取消 GPU 分配",
                    cancellable: false,
                    cancelling: true,
                    waiting_retry: false,
                    retry_at: 0,
                  };
                } else {
                  state.operation = null;
                  state.runtime = { state: "stopped" };
                }
                return JSON.stringify({ ok: true, cancelled: true });
              }
              return JSON.stringify({ ok: true, cancelled: false });
            }
            if (action === "runtime.release.preview")
              return JSON.stringify({
                id: "reviewed-plan",
                instances: state.account.instances || [
                  {
                    id: "test-runtime",
                    managed: true,
                    active: true,
                    accelerator: "T4",
                    shape: "HIGH_RAM",
                  },
                  {
                    id: "other-runtime",
                    managed: false,
                    active: false,
                    accelerator: "A100",
                    shape: "STANDARD",
                  },
                ],
              });
            if (action === "runtime.release.dismiss_force_prompt") {
              state.release_force_prompt = null;
              return JSON.stringify({ ok: true });
            }
            if (action === "runtime.release.all") {
              state.release_force_prompt = null;
              if (payload.endpoints?.length) {
                const removed = new Set(payload.endpoints);
                state.account.instances = (
                  state.account.instances || []
                ).filter((i: any) => !removed.has(i.id));
                state.account.assignments = state.account.instances.length;
              } else {
                state.runtime.state = "stopped";
                state.account.assignments = 0;
                state.account.rate = 0;
                state.account.instances = [];
              }
            }
            if (action === "runtime.select") {
              state.runtime.id = payload.endpoint;
              state.active_endpoint = payload.endpoint;
              for (const inst of state.account.instances || []) {
                inst.active = inst.id === payload.endpoint;
                if (inst.active) state.runtime.location = inst.location;
              }
            }
            if (action === "hub.search")
              return JSON.stringify({
                models: [
                  {
                    repo: "org/Qwen-GGUF",
                    downloads: 2000,
                    likes: 120,
                    gated: false,
                  },
                ],
                next_cursor: "",
              });
            if (action === "hub.files")
              return JSON.stringify({
                revision: "a".repeat(40),
                files: [
                  {
                    filename: "Qwen-Q4_K_M-00001-of-00002.gguf",
                    size: 4096000000,
                    shards: 2,
                    quantization: "Q4_K_M",
                    supported: true,
                    reason: "",
                  },
                ],
              });
            if (action === "logs.clear") state.logs = [];
            if (action === "model.download") {
              const target =
                state.models.find(
                  (m: any) => m.id === (payload?.id || state.models[0]?.id),
                ) || state.models[0];
              if (target) {
                target.downloaded = true;
                if (payload?.load) {
                  for (const m of state.models) m.loaded = false;
                  target.loaded = true;
                  state.runtime.loaded_model = target.id;
                  state.runtime.active_engine = "llama";
                  state.runtime.active_options = {
                    context_length:
                      payload.context_length || target.context_length || 8192,
                    temperature:
                      payload.temperature ?? target.temperature ?? 0.7,
                  };
                }
              }
            }
            if (action === "model.load") {
              const target =
                state.models.find(
                  (m: any) => m.id === (payload?.id || state.models[0]?.id),
                ) || state.models[0];
              if (target) {
                for (const m of state.models) m.loaded = false;
                target.loaded = true;
                state.runtime.loaded_model = target.id;
                state.runtime.active_engine = "llama";
                if (state.runtime.comfyui) {
                  state.runtime.comfyui.running = false;
                  state.runtime.comfyui.state = "stopped";
                }
                state.runtime.active_options = {
                  context_length:
                    payload?.context_length || target.context_length || 8192,
                  temperature:
                    payload?.temperature ?? target.temperature ?? 0.7,
                };
              }
            }
            if (action === "model.unload") {
              for (const m of state.models) m.loaded = false;
              state.runtime.loaded_model = undefined;
              state.runtime.active_engine = null;
            }
            if (action === "model.delete") {
              const target =
                state.models.find(
                  (m: any) => m.id === (payload?.id || state.models[0]?.id),
                ) || state.models[0];
              if (target) target.downloaded = false;
            }
            if (action === "model.common") {
              const target = state.models.find(
                (m: any) => m.id === (payload?.id || state.models[0]?.id),
              );
              if (target) {
                target.common = payload?.common ?? !target.common;
                return JSON.stringify({ ok: true, common: target.common });
              }
            }
            if (action === "model.remove_local") {
              state.models = state.models.filter(
                (m: any) => m.id !== payload?.id,
              );
            }
            if (action === "common_repo.save") {
              const idx = state.common_repos.findIndex(
                (b: any) =>
                  b.repo.toLowerCase() === String(payload.repo).toLowerCase(),
              );
              const exists = idx >= 0;
              if (exists && payload.toggle !== false) {
                state.common_repos.splice(idx, 1);
              } else {
                const entry = {
                  repo: payload.repo,
                  name: payload.name || payload.repo.split("/").pop(),
                  downloads: payload.downloads || 0,
                  likes: payload.likes || 0,
                };
                if (exists) state.common_repos[idx] = entry;
                else state.common_repos.unshift(entry);
              }
              return JSON.stringify({
                ok: true,
                common: exists && payload.toggle !== false ? false : true,
                repo: payload.repo,
              });
            }
            if (action === "common_repo.remove") {
              state.common_repos = state.common_repos.filter(
                (b: any) =>
                  b.repo.toLowerCase() !==
                  String(payload?.repo || "").toLowerCase(),
              );
            }
            if (action === "desktop.shortcuts") {
              const remove = !!payload?.remove;
              if (
                payload?.target === "start_menu" ||
                payload?.target === "both"
              )
                state.setup.start_menu_shortcut = !remove;
              if (payload?.target === "desktop" || payload?.target === "both")
                state.setup.desktop_shortcut = !remove;
              return JSON.stringify({
                ok: true,
                start_menu: !!state.setup.start_menu_shortcut,
                desktop: !!state.setup.desktop_shortcut,
              });
            }
            if (action === "hub.install") {
              if (payload?.load) {
                for (const m of state.models) m.loaded = false;
                state.runtime.loaded_model = "hf-installed";
              }
              state.models = state.models.filter(
                (m: any) => m.id !== "hf-installed",
              );
              state.models.push({
                id: "hf-installed",
                name: payload.name || payload.repo.split("/").pop(),
                description: payload.filename,
                repo: payload.repo,
                common: true,
                custom: true,
                downloaded: !!payload.download,
                loaded: !!payload.load,
                size: 4096000000,
                min_vram_mib: 4096,
                files: [{ repo: payload.repo, path: payload.filename }],
              });
            }
            if (action === "comfyui.start") {
              for (const m of state.models) m.loaded = false;
              state.runtime.loaded_model = undefined;
              state.runtime.active_engine = "comfyui";
              state.runtime.comfyui = {
                ...state.runtime.comfyui,
                installed: true,
                running: true,
                state: "ready",
                error: "",
              };
              return JSON.stringify({ id: "task-comfy-start", state: "completed" });
            }
            if (action === "comfyui.stop") {
              state.runtime.active_engine = null;
              state.runtime.comfyui = {
                ...state.runtime.comfyui,
                running: false,
                state: "stopped",
                queue_running: 0,
                queue_pending: 0,
                canvas: {
                  state: "stopped",
                  enabled: false,
                  mode: "named",
                  url: "",
                  error: "",
                  checked_at: 0,
                  active_connections: 0,
                },
              };
              return JSON.stringify({ ok: true });
            }
            if (action === "comfyui.free") {
              return JSON.stringify({ ok: true, running: true });
            }
            if (action === "comfyui.canvas.save") {
              const rawDomain = (payload?.domain || "").trim();
              const normalized = rawDomain
                ? rawDomain.startsWith("https://")
                  ? rawDomain
                  : `https://${rawDomain}`
                : "";
              if (payload?.tunnel_token && String(payload.tunnel_token).trim()) {
                savedSecrets.canvasTunnelToken = String(payload.tunnel_token).trim();
              }
              state.comfy_canvas_settings = {
                mode: "named",
                domain: normalized,
                has_token: !!savedSecrets.canvasTunnelToken || !!state.comfy_canvas_settings?.has_token,
              };
              return JSON.stringify({ ok: true });
            }
            if (action === "comfyui.canvas.tunnel_token") {
              return JSON.stringify({ token: savedSecrets.canvasTunnelToken });
            }
            if (action === "comfyui.canvas.start") {
              const rawDomain = (
                payload?.domain ||
                state.comfy_canvas_settings?.domain ||
                "comfy.example.com"
              ).trim();
              const url = rawDomain.startsWith("https://")
                ? rawDomain
                : `https://${rawDomain}`;
              state.runtime.comfyui.canvas = {
                state: "ready",
                enabled: true,
                mode: "named",
                url,
                error: "",
                checked_at: Date.now() / 1000,
                active_connections: 1,
              };
              return JSON.stringify(state.runtime.comfyui.canvas);
            }
            if (action === "comfyui.canvas.stop") {
              state.runtime.comfyui.canvas = {
                state: "stopped",
                enabled: false,
                mode: "named",
                url: "",
                error: "",
                checked_at: 0,
                active_connections: 0,
              };
              return JSON.stringify(state.runtime.comfyui.canvas);
            }
            if (action === "comfyui.canvas.url") {
              const base =
                state.runtime.comfyui?.canvas?.url ||
                "https://comfy.example.com";
              return JSON.stringify({
                url: `${base}/_colabone_auth?token=mock-secret-canvas-token`,
                base_url: base,
              });
            }
            if (action === "comfyui.workflow.import") {
              const wfObj = payload?.workflow || {};
              const fields: any[] = [];
              for (const [nid, node] of Object.entries<any>(wfObj)) {
                const inputs = node?.inputs || {};
                for (const [iname, val] of Object.entries<any>(inputs)) {
                  if (Array.isArray(val)) continue;
                  if (typeof val === "string" && iname === "text") {
                    fields.push({
                      key: `${nid}.${iname}`,
                      label: `${node?._meta?.title || node?.class_type} · 正向提示词`,
                      node_id: nid,
                      input_name: iname,
                      field_type: "textarea",
                      default: val,
                    });
                  } else if (typeof val === "number" && (iname === "seed" || iname === "steps")) {
                    fields.push({
                      key: `${nid}.${iname}`,
                      label: `${node?._meta?.title || node?.class_type} · ${iname === "seed" ? "随机种子" : "采样步数"}`,
                      node_id: nid,
                      input_name: iname,
                      field_type: "integer",
                      default: val,
                    });
                  }
                }
              }
              const item = {
                id: payload?.id || `wf-mock-${state.workflows.length + 1}`,
                name: payload?.name || "未命名工作流",
                description: payload?.description || "",
                source: "custom",
                min_vram_mib: 0,
                node_count: Object.keys(wfObj).length,
                fields,
                workflow: wfObj,
              };
              state.workflows = [item, ...state.workflows];
              return JSON.stringify(item);
            }
            if (action === "comfyui.workflow.delete") {
              state.workflows = state.workflows.filter(
                (w: any) => w.id !== payload?.id,
              );
              return JSON.stringify({ ok: true });
            }
            if (action === "comfyui.input.upload") {
              return JSON.stringify({
                id: calls.length.toString(16).padStart(32, "0"),
                filename: payload?.filename || "upload.bin",
              });
            }
            if (action === "comfyui.run") {
              return JSON.stringify({ id: "task-comfy-run", state: "running" });
            }
            if (action === "comfyui.output.delete") {
              state.comfy_outputs = state.comfy_outputs.filter(
                (o: any) => o.id !== payload?.id,
              );
              return JSON.stringify({ ok: true });
            }
            if (action === "comfyui.draft.get") {
              const wfId = String(payload?.workflow_id || "");
              const drafts = ((window as any).__drafts ||= {});
              return JSON.stringify({
                ok: true,
                draft: wfId && drafts[wfId] ? drafts[wfId] : null,
              });
            }
            if (action === "comfyui.draft.save") {
              const wfId = String(payload?.workflow_id || "");
              const drafts = ((window as any).__drafts ||= {});
              const prev = wfId && drafts[wfId] ? drafts[wfId] : null;
              const saved = {
                workflow_id: wfId,
                fields: { ...(payload?.fields || {}) },
                media: prev?.media ? { ...prev.media } : {},
                updated_at: Date.now() / 1000,
              };
              if (wfId) drafts[wfId] = saved;
              return JSON.stringify({ ok: true, draft: saved });
            }
            if (action === "comfyui.draft.clear") {
              const wfId = String(payload?.workflow_id || "");
              const drafts = ((window as any).__drafts ||= {});
              if (wfId) delete drafts[wfId];
              return JSON.stringify({ ok: true });
            }
            if (action === "workflow.presets.list") {
              const presets = ((window as any).__workflowPresets ||= []);
              return JSON.stringify({ presets: [...presets] });
            }
            if (action === "workflow.presets.save") {
              const presets = ((window as any).__workflowPresets ||= []);
              const entry = {
                id: String(payload?.id || `preset-mock-${presets.length + 1}`),
                name: String(payload?.name || ""),
                note: String(payload?.note || ""),
                workflow_id: String(payload?.workflow_id || ""),
                workflow_name: String(payload?.workflow_name || ""),
                created_at: Date.now() / 1000,
                updated_at: Date.now() / 1000,
                config: payload?.config || {},
              };
              const idx = presets.findIndex((p: any) => p.id === entry.id);
              if (idx >= 0) presets[idx] = entry;
              else presets.unshift(entry);
              return JSON.stringify({ preset: entry, presets: [...presets] });
            }
            if (action === "workflow.presets.delete") {
              const id = String(payload?.id || "");
              const prev = ((window as any).__workflowPresets ||= []);
              const next = prev.filter((p: any) => p.id !== id);
              (window as any).__workflowPresets = next;
              return JSON.stringify({ presets: [...next] });
            }
            if (action === "comfyui.output.export_drive") {
              const target = (state.comfy_outputs || []).find(
                (o: any) => o.id === payload?.id,
              );
              if (!state.setup?.drive) {
                throw new Error("当前实例尚未连接 Google 云盘，请先完成云盘授权与挂载");
              }
              const filename = target?.filename || "output.mp4";
              const folder = `${state.runtime.drive?.remote_folder || "ColabOne_Drive"}/outputs`;
              return JSON.stringify({
                ok: true,
                id: payload?.id || "",
                filename,
                remote_folder: folder,
                drive_path: `My Drive/${folder}/${filename}`,
                already_exists: false,
                size: target?.size || 1024,
                mode: state.runtime.drive?.mode || "colab_drivefs",
              });
            }
            return JSON.stringify({ ok: true });
          }
          return "";
        },
        callWith(method: string, args: any[] = []) {
          return this.call(method, ...args);
        },
        on(name: string, listener: (payload: any) => void) {
          return subscribeMyGoEvent(name, listener);
        },
        once(name: string, listener: (payload: any) => void) {
          const unsub = subscribeMyGoEvent(name, (payload: any) => {
            unsub();
            listener(payload);
          });
          return unsub;
        },
      };
    },
    { ready },
  );
  await page.goto(path);
}

function navItem(page: any, name: string) {
  return page
    .locator(".co-navbar nav")
    .getByRole("button", { name, exact: true });
}

function antSelect(scope: any, label: string) {
  return scope
    .locator(
      `.ant-select[aria-label="${label}"], .ant-select:has([aria-label="${label}"])`,
    )
    .first();
}

async function chooseAntOption(
  page: any,
  select: any,
  option: string | RegExp,
) {
  await select.click();
  const dropdown = page
    .locator(
      '.ant-select-dropdown:not(.ant-select-dropdown-hidden):not([class*="-leave"])',
    )
    .last();
  await expect(dropdown).toBeVisible();
  const target = dropdown
    .locator(".ant-select-item-option", { hasText: option })
    .first();
  if ((await target.count()) === 0) {
    const holder = dropdown.locator(".rc-virtual-list-holder").first();
    if ((await holder.count()) > 0) {
      const { scrollHeight, clientHeight } = await holder.evaluate(
        (el: HTMLElement) => ({
          scrollHeight: el.scrollHeight,
          clientHeight: el.clientHeight,
        }),
      );
      const step = Math.max(120, Math.floor(clientHeight * 0.7));
      for (let pos = 0; pos <= scrollHeight; pos += step) {
        await holder.evaluate((el: HTMLElement, y: number) => {
          el.scrollTop = y;
          el.dispatchEvent(new Event("scroll"));
        }, pos);
        if ((await target.count()) > 0) break;
      }
      if ((await target.count()) === 0) {
        await holder.evaluate((el: HTMLElement) => {
          el.scrollTop = el.scrollHeight;
          el.dispatchEvent(new Event("scroll"));
        });
      }
    }
  }
  await target.click();
  await expect(dropdown).toBeHidden();
}

function segmentedItem(scope: any, text: string | RegExp) {
  return scope.locator(".ant-segmented-item", { hasText: text });
}

async function openApiModelDrawer(page: any) {
  await navItem(page, "对外 API").click();
  await expect(
    page.getByRole("heading", { name: "对外 API", exact: true }),
  ).toBeVisible();
  await page
    .locator(".co-api-model-slot")
    .getByRole("button", { name: /选择模型|切换模型|查看模型/ })
    .click();
  const drawer = page.locator(".co-models-drawer");
  await expect(drawer).toBeVisible();
  return drawer;
}

test("disconnected client exposes 4-item navigation, opens model drawer from API page, and does not allocate on navigation", async ({
  page,
}) => {
  await mock(page);
  const nav = page.locator(".co-navbar nav");
  await expect(nav.getByRole("button")).toHaveText([
    "远端设备",
    "对外 API",
    "ComfyUI",
    "设置",
  ]);
  await expect(
    nav.getByRole("button", { name: "模型", exact: true }),
  ).toHaveCount(0);
  await expect(
    nav.getByRole("button", { name: "使用", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "启动 GPU", exact: true }),
  ).toBeDisabled();
  const drawer = await openApiModelDrawer(page);
  await expect(
    drawer.getByRole("button", { name: "下载并装载" }),
  ).toBeDisabled();
  await expect(
    drawer.getByRole("button", { name: "去启动 GPU" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(
    page.getByRole("button", { name: "开启 API 服务", exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "去启动 GPU" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "复制 API 地址", exact: true }),
  ).toBeDisabled();
  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "启动 ComfyUI", exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "去启动 GPU" }),
  ).toBeVisible();
  await expect(page.getByText("空空如也").first()).toBeVisible();
  await navItem(page, "设置").click();
  await expect(
    page.getByRole("heading", { name: "Google 云盘", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /查看 GPU|去启动 GPU|前往远端设备/ }),
  ).toHaveCount(0);
  await expect(page.getByText("ColabOne_Drive").first()).toBeVisible();
  expect(await page.evaluate(() => (window as any).__calls)).toEqual([]);
});

test("model deletion requires explicit confirmation", async ({ page }) => {
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.models[0].downloaded = true;
  });
  const drawer = await openApiModelDrawer(page);
  await drawer.getByRole("button", { name: "删除远端模型文件" }).click();
  expect(await page.evaluate(() => (window as any).__calls)).toEqual([]);
  await page
    .locator(".ant-modal")
    .getByRole("button", { name: /^取\s*消$/ })
    .click();
  await expect(drawer).toBeVisible();
});

test("compact desktop layout stays within viewport across all 4 sections", async ({
  page,
}) => {
  await page.setViewportSize({ width: 950, height: 700 });
  await mock(page, true);
  await expect(
    page.getByRole("heading", { name: "远端设备", exact: true }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () =>
        document.documentElement.scrollWidth <= window.innerWidth &&
        document.documentElement.scrollHeight <= window.innerHeight,
    ),
  ).toBe(true);
  await page.screenshot({
    path: fileURLToPath(new URL("../../work/device-ui.png", import.meta.url)),
    fullPage: true,
  });
  for (const vp of [
    { width: 1024, height: 640 },
    { width: 900, height: 580 },
  ]) {
    await page.setViewportSize(vp);
    await navItem(page, "ComfyUI").click();
    await page.mouse.move(700, 400);
    await page.mouse.wheel(0, 600);
    const metrics = await page.evaluate(() => {
      const shell = document
        .querySelector(".co-app-shell")!
        .getBoundingClientRect();
      return {
        scrollY: window.scrollY,
        docH: document.documentElement.scrollHeight,
        innerH: window.innerHeight,
        shellTop: Math.round(shell.top),
        shellBottom: Math.round(shell.bottom),
      };
    });
    expect(metrics).toEqual({
      scrollY: 0,
      docH: vp.height,
      innerH: vp.height,
      shellTop: 0,
      shellBottom: vp.height,
    });
  }
});

test("setup offers Google login and whole-page paste without API credentials", async ({
  page,
}) => {
  await mock(page);
  await navItem(page, "设置").click();
  await expect(page.getByText("OAuth Client ID")).toHaveCount(0);
  await expect(page.getByText("私有网络", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "登录 Google", exact: true }).click();
  await expect
    .poll(async () => (await page.evaluate(() => (window as any).__calls))[0]?.action)
    .toBe("auth.colab.auto");
  await page
    .getByText("授权页返回了一段内容？点此手动粘贴", { exact: true })
    .click();
  // Wait for Ant Design Collapse height/opacity transition to finish so the
  // submit button does not shift mid-click on macOS CI runners.
  await expect(
    page.locator(
      ".co-sr-collapse .ant-collapse-content-active:not(.ant-motion-collapse)",
    ),
  ).toBeVisible();
  const authInput = page.getByRole("textbox", { name: "Google 授权内容" });
  const authPayload =
    "Authorization complete\n4/test-code-long-enough-for-a-valid-parser-input";
  await authInput.fill(authPayload);
  await expect(authInput).toHaveValue(authPayload);
  const parseLoginBtn = page.getByRole("button", {
    name: "自动识别并登录",
    exact: true,
  });
  await expect(parseLoginBtn).toBeEnabled();
  await parseLoginBtn.click();
  await expect
    .poll(
      async () =>
        (await page.evaluate(() => (window as any).__calls)).find(
          (c: any) => c.action === "auth.colab.finish",
        )?.payload?.code,
    )
    .toContain("Authorization complete");
  await expect(
    page.getByRole("textbox", { name: "Google 授权内容" }),
  ).toHaveValue("");
  await expect(
    page.getByRole("button", { name: "保存设置", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "保存偏好", exact: true }),
  ).toHaveCount(0);
  await page.screenshot({
    path: fileURLToPath(new URL("../../work/setup-ui.png", import.meta.url)),
    fullPage: true,
  });
});

test("Google login alone enables GPU startup without any Drive authorization", async ({
  page,
}) => {
  await mock(page);
  await page.evaluate(() => {
    (window as any).__state.setup.colab = true;
  });
  await expect(
    page.getByRole("button", { name: "启动 GPU", exact: true }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "启动 GPU", exact: true }).click();
  expect(
    (await page.evaluate(() => (window as any).__calls)).map(
      (c: any) => c.action,
    ),
  ).toEqual(["settings.save", "runtime.start"]);
});

test("ColabOne_Drive status bar syncs immediately and settings handles hot mount and scope hint", async ({
  page,
}) => {
  await mock(page, true);
  await expect(page.locator(".co-sync-note")).toContainText(
    "My Drive / ColabOne_Drive",
  );
  await page.getByRole("button", { name: "立即同步", exact: true }).click();
  await navItem(page, "设置").click();
  await expect(page.getByText("已挂载 · ColabOne_Drive")).toBeVisible();
  await page.getByRole("button", { name: "立即同步云盘", exact: true }).click();
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.setup.drive = false;
    s.runtime.drive.connected = false;
  });
  await page.getByRole("button", { name: "立即挂载云盘", exact: true }).click();
  await page.evaluate(() => {
    (window as any).__state.setup.drive_authorized = false;
  });
  await expect(page.getByText("需重新登录一次授权")).toBeVisible();
  const actions = (await page.evaluate(() => (window as any).__calls)).map(
    (c: any) => c.action,
  );
  expect(actions).toEqual(["drive.sync", "drive.sync", "drive.connect"]);
});

test("multi-instance cards display separate specs, switch workspace, start new GPU and stop selected instance", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.account.assignments = 3;
    state.account.instances = [
      {
        id: "m-s-t4",
        managed: true,
        active: true,
        accelerator: "T4",
        shape: "HIGH_RAM",
        state: "ready",
        gpu_name: "NVIDIA T4",
        vram_used_mib: 1200,
        vram_total_mib: 15360,
        loaded_model: "Qwen2.5 · 0.5B",
        location: {
          country: "US",
          country_name: "美国",
          region: "俄勒冈",
          zone: "us-west1-b",
        },
      },
      {
        id: "m-s-a100",
        managed: true,
        active: false,
        accelerator: "A100",
        shape: "HIGH_RAM",
        state: "ready",
        gpu_name: "NVIDIA A100",
        vram_used_mib: 6400,
        vram_total_mib: 40960,
        loaded_model: "Gemma-4-31B",
        location: {
          country: "SG",
          country_name: "新加坡",
          region: "",
          zone: "asia-southeast1-a",
        },
      },
      {
        id: "m-s-external",
        managed: false,
        active: false,
        accelerator: "G4",
        shape: "STANDARD",
        location: {
          country: "TW",
          country_name: "台湾",
          region: "彰化",
          zone: "asia-east1-c",
        },
      },
    ];
    state.runtime.id = "m-s-t4";
  });
  await expect(page.locator(".co-status-bar .co-location-chip")).toContainText("美国");
  await expect(
    page.locator(".co-status-bar .co-location-chip svg.co-flag-icon"),
  ).toBeVisible();
  await expect(page.locator(".co-device-badges .co-location-tag")).toContainText(
    "美国 · 俄勒冈",
  );
  const list = page.getByRole("region", { name: "账户运行实例" });
  await expect(list).toContainText("本客户端管理 2 台 · 其他来源 1 台");
  await expect(list).toContainText("已装载 Gemma-4-31B");
  await expect(list).toContainText("其他来源");
  await expect(list).toContainText("新加坡");
  await expect(list).toContainText("台湾 · 彰化");
  await expect(list.locator("svg.co-flag-icon")).toHaveCount(3);
  await expect(antSelect(page, "当前工作实例")).toBeVisible();

  const a100Card = list.locator(".co-instance-card", { hasText: "m-s-a100" });
  await a100Card.getByRole("button", { name: "切换使用", exact: true }).click();
  await expect(page.locator(".co-device-title")).toContainText("m-s-a100");
  await expect(page.locator(".co-status-bar .co-location-chip")).toContainText("新加坡");

  await chooseAntOption(page, antSelect(page, "GPU 型号"), /^L4\b/);
  await page.getByRole("button", { name: "新增实例", exact: true }).click();

  const extCard = list.locator(".co-instance-card", { hasText: "m-s-external" });
  await extCard.getByRole("button", { name: "单独停止", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("台湾");
  await expect(dialog.locator("svg.co-flag-icon")).toHaveCount(3);
  await expect(
    dialog.getByRole("button", { name: "确认停止所选（1）" }),
  ).toBeVisible();
  await dialog.getByRole("button", { name: "确认停止所选（1）" }).click();
  await expect(list).not.toContainText("m-s-external");
  await expect(list).toContainText("m-s-t4");

  const calls = await page.evaluate(() => (window as any).__calls);
  expect(
    calls.find((c: any) => c.action === "runtime.select")?.payload,
  ).toEqual({ endpoint: "m-s-a100" });
  expect(calls.find((c: any) => c.action === "runtime.start")?.payload).toEqual(
    {
      new: true,
      gpu: "L4",
    },
  );
  expect(
    calls.find((c: any) => c.action === "runtime.release.all")?.payload
      .endpoints,
  ).toEqual(["m-s-external"]);
});

test("billing is prominent and stop all reviews every instance before submission", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    (window as any).__state.account.assignments = 2;
  });
  await expect(page.locator(".co-billing-pill")).toContainText("正在扣费");
  await expect(page.locator(".co-billing-pill")).toHaveCSS(
    "color",
    "rgb(220, 38, 38)",
  );
  await expect(page.locator(".co-device-page")).toContainText("正在扣费");
  await page
    .getByRole("button", { name: "停止全部（2 个实例）", exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("other-runtime");
  await expect(dialog).toContainText("其他来源的 Colab 实例");
  expect(
    (await page.evaluate(() => (window as any).__calls)).map(
      (x: any) => x.action,
    ),
  ).toEqual(["runtime.release.preview"]);
  await dialog.getByRole("button", { name: "确认停止全部（2）" }).click();
  await expect(page.locator(".co-billing-pill")).toContainText(/未扣费/);
  const calls = await page.evaluate(() => (window as any).__calls);
  expect(calls[1]).toEqual({
    action: "runtime.release.all",
    payload: { force: false, plan_id: "reviewed-plan" },
  });
});

test("stop modal removes manual force checkbox and auto-prompts on sync block or graceful timeout", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.account.assignments = 1;
    state.account.instances = [
      {
        id: "test-runtime",
        managed: true,
        active: true,
        accelerator: "G4",
        shape: "STANDARD",
        drive_connected: true,
        drive_pending: 2,
        active_task: "comfyui_run",
      },
    ];
  });

  await page.getByRole("button", { name: "停止实例", exact: true }).click();
  const stopDialog = page.getByRole("dialog");
  await expect(stopDialog).toContainText("待同步云盘");
  await expect(stopDialog).toContainText("任务运行中");
  await expect(stopDialog).not.toContainText("强制释放");
  await stopDialog.getByRole("button", { name: /^取\s*消$/ }).click();
  await expect(stopDialog).toBeHidden();

  // 1) Sync block prompt: verify reason, blocked endpoint, and dismiss action.
  await page.evaluate(() => {
    (window as any).__state.release_force_prompt = {
      id: "prompt-sync-1",
      mode: "release_all",
      plan_id: "reviewed-plan",
      endpoints: ["test-runtime"],
      partial: false,
      failed_endpoint: "test-runtime",
      reason: "作品正在同步至 Google 云盘，请稍后重试或选择强制释放",
      timed_out: false,
      timeout_seconds: 25,
    };
  });
  const forceModal = page.getByTestId("release-force-confirm-modal");
  await expect(forceModal).toBeVisible();
  await expect(page.getByRole("dialog")).toContainText(
    "远端收尾未完成，是否强制释放？",
  );
  await expect(forceModal).toContainText(
    "作品正在同步至 Google 云盘，请稍后重试或选择强制释放",
  );
  await expect(forceModal).toContainText("阻塞实例：test-runtime");
  await page.getByTestId("release-force-cancel-btn").click();
  await expect(forceModal).toBeHidden();
  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as any).__calls.some(
          (c: any) => c.action === "runtime.release.dismiss_force_prompt",
        ),
      ),
    )
    .toBe(true);

  // 2) Timeout prompt on multi-instance partial stop: verify retry sends force=false and confirm sends force=true.
  await page.evaluate(() => {
    (window as any).__calls.length = 0;
    (window as any).__state.release_force_prompt = {
      id: "prompt-timeout-2",
      mode: "release_all",
      plan_id: "reviewed-plan",
      endpoints: ["test-runtime", "other-runtime"],
      partial: true,
      failed_endpoint: "test-runtime",
      reason: "优雅释放已超过 25 秒仍未完成远端收尾与云盘同步",
      timed_out: true,
      timeout_seconds: 25,
    };
  });
  await expect(forceModal).toBeVisible();
  await expect(page.getByRole("dialog")).toContainText(
    "优雅释放已超时，是否强制释放？",
  );
  await expect(forceModal).toContainText(
    "优雅释放已超过 25 秒仍未完成远端收尾与云盘同步",
  );
  await expect(forceModal).toContainText("将强制停止以下 2 个实例");
  await page.getByTestId("release-force-retry-btn").click();
  await expect(forceModal).toBeHidden();
  expect(await page.evaluate(() => (window as any).__calls[0])).toEqual({
    action: "runtime.release.all",
    payload: {
      force: false,
      plan_id: "reviewed-plan",
      endpoints: ["test-runtime", "other-runtime"],
    },
  });

  // Trigger again and confirm Force Release.
  await page.evaluate(() => {
    (window as any).__calls.length = 0;
    (window as any).__state.release_force_prompt = {
      id: "prompt-timeout-3",
      mode: "release_all",
      plan_id: "reviewed-plan",
      endpoints: ["test-runtime"],
      partial: false,
      failed_endpoint: "test-runtime",
      reason: "优雅释放已超过 25 秒仍未完成远端收尾与云盘同步",
      timed_out: true,
      timeout_seconds: 25,
    };
  });
  await expect(forceModal).toBeVisible();
  await page.getByTestId("release-force-confirm-btn").click();
  await expect(forceModal).toBeHidden();
  expect(await page.evaluate(() => (window as any).__calls[0])).toEqual({
    action: "runtime.release.all",
    payload: {
      force: true,
      plan_id: "reviewed-plan",
    },
  });
  await expect(page.locator(".co-billing-pill")).toContainText(/未扣费/);
});

test("GPU allocation timeout banner distinguishes retry causes in both attempt modes", async ({ page }) => {
  await mock(page);
  const banner = page.locator(".co-op-banner");
  for (const unlimited of [false, true]) {
    for (const countingDown of [true, false]) {
      await page.evaluate(({ unlimited, countingDown }) => {
        (window as any).__state.operation = {
          kind: "runtime_start",
          running: true,
          cancellable: true,
          title: "正在分配 G4",
          waiting_retry: true,
          retry_kind: "timeout",
          retry_at: Date.now() / 1000 + (countingDown ? 60 : -1),
          gpu: "G4",
          attempt: 1,
          next_attempt: 2,
          total_attempts: unlimited ? 0 : 10,
          unlimited_attempts: unlimited,
        };
      }, { unlimited, countingDown });
      await expect(banner).toContainText("Google Colab 分配请求超时");
      await expect(banner).toContainText(unlimited ? "第 2 次" : "第 2/10 次");
      await expect(banner).toContainText(countingDown ? /\d+ 秒后自动重试分配 G4/ : "即将重试分配 G4");
      await expect(banner).not.toContainText("算力紧张");
    }
  }
  await page.evaluate(() => {
    (window as any).__state.operation.retry_kind = "capacity";
  });
  await expect(banner).toContainText("Google 算力紧张");
  await page.evaluate(() => {
    (window as any).__state.operation.retry_kind = "network";
  });
  await expect(banner).toContainText("分配请求未成功");
});

test("activity sidebar follows progress across pages and can filter clear and collapse", async ({
  page,
}) => {
  await mock(page, true);
  await expect(page.locator(".co-logs-trigger")).toHaveText("运行日志");
  await expect(page.locator(".co-logs-count")).toHaveCount(0);
  await page.getByRole("button", { name: "展开运行日志" }).click();
  const panel = page.getByRole("complementary", { name: "运行日志" });
  await expect(panel).toContainText("已恢复本机保存的 Google 登录");
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.operation = {
      title: "部署远端管理服务",
      running: true,
    };
    state.logs.push({
      id: 2,
      time: Date.now() / 1000,
      source: "GPU",
      level: "error",
      message: "连接中断，请重试",
    });
  });
  await expect(panel).toContainText("部署远端管理服务");
  const opBanner = page.locator(".co-op-banner");
  await expect(opBanner).toContainText("部署远端管理服务");
  await expect(opBanner.locator(".ant-spin")).toBeVisible();
  await expect(opBanner.locator(".ant-alert-icon")).toHaveCount(0);
  const bannerBox = await page.evaluate(() => {
    const banner = document
      .querySelector(".co-op-banner")
      ?.getBoundingClientRect();
    const content = document
      .querySelector(".co-page-inner")
      ?.getBoundingClientRect();
    const shell = document
      .querySelector(".co-banners")
      ?.getBoundingClientRect();
    return banner && content && shell
      ? {
          leftGap: Math.round(banner.left - shell.left),
          rightGap: Math.round(shell.right - banner.right),
          leftAlignDiff: Math.abs(Math.round(banner.left - content.left)),
          rightAlignDiff: Math.abs(Math.round(banner.right - content.right)),
        }
      : null;
  });
  expect(bannerBox).not.toBeNull();
  expect(bannerBox!.leftGap).toBeGreaterThanOrEqual(12);
  expect(bannerBox!.rightGap).toBeGreaterThanOrEqual(12);
  expect(bannerBox!.leftAlignDiff).toBeLessThanOrEqual(2);
  expect(bannerBox!.rightAlignDiff).toBeLessThanOrEqual(2);
  await navItem(page, "对外 API").click();
  await expect(panel).toBeVisible();
  await segmentedItem(
    panel.locator('.ant-segmented[aria-label="日志级别"]'),
    "仅错误",
  ).click();
  await expect(panel).toContainText("连接中断，请重试");
  await expect(panel).not.toContainText("已恢复本机保存");
  await panel.getByRole("button", { name: "清空日志", exact: true }).click();
  await expect(panel).toContainText("空空如也");
  await expect(panel.locator(".co-log-drawer-header")).toHaveCount(0);
  await page.getByRole("button", { name: "收起运行日志", exact: true }).click();
  await expect(panel).toBeHidden();
  await page.reload();
  await expect(panel).toHaveCount(0);
  await page.getByRole("button", { name: "展开运行日志" }).click();
  await expect(panel).toBeVisible();
});

test("desktop layout shows billing and activity without horizontal overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await mock(page, true);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.runtime.gpu.name = "NVIDIA RTX PRO 6000 Blackwell Server Edition";
    state.account.rate = 10.05;
    state.logs.push(
      ...[
        "正在分配 G4",
        "等待远端内核",
        "部署远端管理服务",
        "远端 GPU 已连接",
      ].map((message, index) => ({
        id: index + 2,
        time: Date.now() / 1000,
        level: "info",
        source: "GPU",
        message,
      })),
    );
  });
  await expect(
    page.getByRole("button", { name: "停止实例", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "仅停止当前实例", exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "展开运行日志" }).click();
  await expect(page.getByRole("log")).toContainText("远端 GPU 已连接");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: fileURLToPath(
      new URL("../../work/blue-activity-ui.png", import.meta.url),
    ),
    fullPage: true,
  });
});

test("log drawer expands independently to the right without covering workspace and closes with Escape", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await mock(page, true);
  const workspace = page.locator(".co-workspace");
  const panel = page.locator("#activity-panel");
  await expect(panel).toHaveCount(0);
  await page.getByRole("button", { name: "展开运行日志" }).click();
  await expect(panel).toBeVisible();

  // Poll until drawer transition settles into non-overlapping geometry.
  await expect
    .poll(async () => {
      const [wsBox, drawerBox, topbarBox, toggleBtnBox] = await Promise.all([
        workspace.boundingBox(),
        panel.boundingBox(),
        page.locator(".co-status-bar").boundingBox(),
        page
          .getByRole("button", { name: "收起运行日志", exact: true })
          .boundingBox(),
      ]);
      if (!wsBox || !drawerBox || !topbarBox || !toggleBtnBox) return null;
      return {
        drawerRightOfWorkspace: drawerBox.x >= wsBox.x + wsBox.width - 1,
        drawerWideEnough: drawerBox.width >= 300,
        topbarLeftOfDrawer: topbarBox.x + topbarBox.width <= drawerBox.x + 1,
        toggleLeftOfDrawer:
          toggleBtnBox.x + toggleBtnBox.width <= drawerBox.x + 1,
      };
    })
    .toEqual({
      drawerRightOfWorkspace: true,
      drawerWideEnough: true,
      topbarLeftOfDrawer: true,
      toggleLeftOfDrawer: true,
    });

  // Native window rightward expansion API was notified.
  expect(await page.evaluate(() => (window as any).__logDrawerCalls)).toEqual([
    { open: true, width: 420 },
  ]);

  // Escape closes inline fallback drawer and notifies native host.
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  expect(await page.evaluate(() => (window as any).__logDrawerCalls)).toEqual([
    { open: true, width: 420 },
    { open: false, width: 420 },
  ]);

  // Top navbar pill toggles drawer cleanly without an inner redundant header row.
  await page.getByRole("button", { name: "展开运行日志" }).click();
  await expect(panel).toBeVisible();
  await expect(panel.locator(".co-log-drawer-header")).toHaveCount(0);
  await page.getByRole("button", { name: "收起运行日志", exact: true }).click();
  await expect(panel).toHaveCount(0);
});

test("standalone native log window opens independently without resizing main window and syncs close state", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1200, height: 820 });
  await mock(page, true);
  await page.evaluate(() => {
    (window as any).__onSetLogDrawer = (open: boolean) => ({
      open,
      standalone: true,
      expanded: false,
      delta: 0,
    });
  });

  const beforeBox = (await page.locator(".co-workspace").boundingBox())!;
  await page.getByRole("button", { name: "展开运行日志" }).click();
  await expect(
    page.getByRole("button", { name: "收起运行日志", exact: true }),
  ).toHaveClass(/is-active/);
  // Standalone OS window handles logs; main window keeps zero inline drawer and zero width change.
  await expect(page.locator("#activity-panel")).toHaveCount(0);
  const openBox = (await page.locator(".co-workspace").boundingBox())!;
  expect(Math.round(openBox.width)).toBe(Math.round(beforeBox.width));

  // Closing the standalone OS log window via its native close button syncs main window toggle.
  await page.evaluate(() => {
    window.dispatchEvent(
      new CustomEvent("colabone:log-window-state", { detail: { open: false } }),
    );
  });
  await expect(
    page.getByRole("button", { name: "展开运行日志", exact: true }),
  ).not.toHaveClass(/is-active/);
});

test("standalone log window route (?view=logs) renders full-bleed log viewer without redundant header bar", async ({
  page,
}) => {
  await page.setViewportSize({ width: 440, height: 820 });
  await mock(page, true, "/?view=logs");
  await expect(page).toHaveTitle("运行日志 · ColabOne");
  const panel = page.locator("#activity-panel.is-standalone");
  await expect(panel).toBeVisible();
  await expect(panel.locator(".co-log-drawer-header")).toHaveCount(0);
  await expect(panel.locator(".co-log-resizer")).toHaveCount(0);
  await expect(panel).toContainText("GPU 已就绪，等待操作");
  await expect(panel).toContainText("已恢复本机保存的 Google 登录");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);

  await panel.getByRole("button", { name: "复制日志", exact: true }).click();
  await expect(page.locator(".co-toast")).toContainText("已复制");
  await panel.getByRole("button", { name: "清空日志", exact: true }).click();
  await expect(panel).toContainText("空空如也，开始操作后将在此实时显示");
  await page.screenshot({
    path: fileURLToPath(
      new URL("../../work/standalone-log-window.png", import.meta.url),
    ),
    fullPage: true,
  });
});

test("public API panel displays per-request token speed and live generation rate alongside right log drawer", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1480, height: 900 });
  await mock(page, true);
  const now = Math.floor(Date.now() / 1000);
  await page.evaluate((nowSec) => {
    const s = (window as any).__state;
    s.models[0].downloaded = true;
    s.models[0].loaded = true;
    s.runtime.loaded_model = "qwen";
    s.runtime.tasks = [
      {
        id: "req-3",
        kind: "public_responses",
        model_id: "qwen",
        state: "running",
        progress: 0,
        message: "",
        error: "",
      },
    ];
    s.runtime.public_api = {
      state: "ready",
      enabled: true,
      mode: "named",
      url: "https://api.example.com",
      error: "",
      streaming: true,
      checked_at: nowSec,
      requests: 3,
      active: 1,
      completed: 2,
      failed: 0,
      last_request: nowSec,
      last_tokens_per_second: 62.4,
      avg_tokens_per_second: 49.5,
      recent_requests: [
        {
          seq: 3,
          id: "req-3",
          kind: "responses",
          endpoint: "/v1/responses",
          model: "qwen",
          stream: true,
          state: "running",
          started_at: nowSec,
          duration_ms: 1450,
          ttft_ms: 210,
          prompt_tokens: 420,
          completion_tokens: 78,
          tokens_per_second: 62.4,
          estimated: true,
        },
        {
          seq: 2,
          id: "req-2",
          kind: "chat",
          endpoint: "/v1/chat/completions",
          model: "qwen",
          stream: true,
          state: "completed",
          started_at: nowSec - 20,
          finished_at: nowSec - 16,
          duration_ms: 3650,
          ttft_ms: 340,
          prompt_tokens: 1024,
          completion_tokens: 180,
          tokens_per_second: 54.2,
          prompt_tokens_per_second: 1420.0,
          estimated: false,
        },
        {
          seq: 1,
          id: "req-1",
          kind: "chat",
          endpoint: "/v1/chat/completions",
          model: "qwen",
          stream: false,
          state: "completed",
          started_at: nowSec - 60,
          finished_at: nowSec - 57,
          duration_ms: 2850,
          prompt_tokens: 128,
          completion_tokens: 128,
          tokens_per_second: 44.8,
          estimated: false,
        },
      ],
    };
    s.logs.push(
      {
        id: 2,
        time: nowSec - 57,
        source: "API",
        level: "info",
        message: "API 请求 #1 完成 · 44.8 tokens/s · 输出 128 tokens · 耗时 2.85s",
      },
      {
        id: 3,
        time: nowSec - 16,
        source: "API",
        level: "info",
        message:
          "API 请求 #2 完成 · 54.2 tokens/s · 输出 180 tokens · 首字 340ms · 耗时 3.65s",
      },
    );
  }, now);

  await navItem(page, "对外 API").click();
  await page.getByRole("button", { name: "展开运行日志" }).click();
  await page.waitForTimeout(250);

  const speedSection = page.getByRole("region", {
    name: "每次外部调用 Token 速度",
  });
  await expect(speedSection).toContainText("实时生成速度");
  await expect(speedSection).toContainText("≈62.4 tokens/s");
  await expect(speedSection).toContainText("均值 49.5 tokens/s");
  await expect(speedSection).toContainText("#3");
  await expect(speedSection).toContainText("Responses");
  await expect(speedSection).toContainText("#2");
  await expect(speedSection).toContainText("54.2 tokens/s");
  await expect(speedSection).toContainText("首字 340ms");
  await expect(speedSection).toContainText("预填充 1420 tokens/s");
  await expect(speedSection).toContainText("#1");
  await expect(speedSection).toContainText("44.8 tokens/s");

  // Right-side log drawer shows live speed & historical speed entries simultaneously without covering the API page.
  const panel = page.locator("#activity-panel");
  await expect(panel).toContainText("≈62.4 tokens/s");
  await expect(panel).toContainText("54.2 tokens/s");
  // Public API inference requests do not render the bottom task dock; cancel lives inline on the running request row.
  await expect(page.locator(".co-task-bar")).toHaveCount(0);
  const inlineCancelBtn = speedSection.getByRole("button", {
    name: "取消请求 #3",
  });
  await expect(inlineCancelBtn).toBeVisible();
  await inlineCancelBtn.click();
  await expect
    .poll(async () =>
      page.evaluate(() =>
        ((window as any).__calls || []).filter(
          (c: any) => c.action === "task.cancel",
        ),
      ),
    )
    .toEqual([{ action: "task.cancel", payload: { id: "req-3" } }]);

  await page.screenshot({
    path: fileURLToPath(
      new URL("../../work/api-speed-and-log-drawer.png", import.meta.url),
    ),
    fullPage: true,
  });

  // Concurrent non-API tasks (such as model download) still show the bottom task dock even when preceded by an API task.
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.tasks.push({
      id: "dl-concurrent-1",
      kind: "download",
      model_id: "qwen",
      state: "running",
      progress: 0.42,
      message: "正在下载模型权重",
      error: "",
    });
  });
  await expect(page.locator(".co-task-bar")).toBeVisible();
  await expect(page.locator(".co-task-bar")).toContainText("正在下载模型权重");
});

test("connected settings omits device jump buttons, keeps non-clickable billing strip, and preserves idle policy", async ({
  page,
}) => {
  await mock(page, true);
  await navItem(page, "设置").click();
  await expect(
    page.getByRole("button", { name: /查看 GPU|去启动 GPU|前往远端设备/ }),
  ).toHaveCount(0);
  // Clicking the topbar billing strip must NOT jump back to the device page.
  await page.locator(".co-billing-strip").click();
  await expect(
    page.getByRole("heading", { name: "设置", exact: true }),
  ).toBeVisible();
  await expect(page.getByText(/单次预算|单次 GPU 预算/)).toHaveCount(0);
  await expect(page.locator(".co-settings-page")).toContainText(
    /半小时|30\s*分钟/,
  );
  await expect(page.locator(".co-settings-page")).not.toContainText("闲置 3 分钟");
});

test("manual account type updates badges and shows the runtime notice only for free accounts", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await mock(page, true);
  await page.evaluate(() => {
    (window as any).__state.account.email = "member@example.com";
  });
  await navItem(page, "设置").click();
  const selector = page.getByTestId("account-type-select");
  await expect(selector).not.toHaveClass(/ant-select-disabled/);
  await expect(selector).toContainText("请选择账号类型");
  await expect(page.getByTestId("account-type-badge")).toHaveCount(0);
  await expect(page.getByTestId("free-runtime-limit-hint")).toHaveCount(0);

  for (const [value, label] of [["free", "免费账号"], ["pro", "Pro"], ["ultra", "Ultra"]]) {
    await selector.click();
    await page.locator(".ant-select-dropdown:visible .ant-select-item-option").getByText(label, { exact: true }).click();
    await expect(page.getByTestId("account-type-badge").first()).toHaveText(label);
    await expect(page.getByTestId("free-runtime-limit-hint")).toHaveCount(value === "free" ? 1 : 0);
    expect(await page.evaluate(() => (window as any).__calls.filter((c: any) => c.action === "account.type.save").at(-1))).toEqual({
      action: "account.type.save", payload: { email: "member@example.com", account_type: value },
    });
  }
  await page.screenshot({ path: fileURLToPath(new URL("../../work/account-type-settings.png", import.meta.url)), fullPage: true });
  await navItem(page, "远端设备").click();
  await expect(page.getByTestId("billing-account-subtitle").getByTestId("account-type-badge")).toHaveText("Ultra");
  await expect(page.getByTestId("free-runtime-limit-hint")).toHaveCount(0);
  await page.getByTestId("billing-cu-expiry-trigger").click();
  await expect(page.getByRole("dialog").getByTestId("account-type-badge")).toHaveText("Ultra");
  await page.getByRole("dialog").getByRole("button", { name: "Close", exact: true }).click();

  // A refreshed account identity must replace the old badge immediately.
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.account.email = "another@example.com";
    state.account.account_type = "";
  });
  await expect(page.getByTestId("account-type-badge")).toHaveCount(0);
  await navItem(page, "设置").click();
  await expect(selector).toContainText("请选择账号类型");
  await expect(page.getByTestId("free-runtime-limit-hint")).toHaveCount(0);
});

test("free account notice follows the selected type on the device page and disappears after logout", async ({ page }) => {
  await page.setViewportSize({ width: 900, height: 800 });
  await mock(page, true);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.account.email = "free@example.com";
    state.account.account_type = "free";
    state.runtime.state = "stopped";
    state.account.assignments = 0;
    state.account.rate = 0;
  });
  await expect(page.getByTestId("free-runtime-limit-hint")).toContainText("单次最多 4 小时");
  await expect(page.getByTestId("billing-account-subtitle").getByTestId("account-type-badge")).toHaveText("免费账号");
  await page.screenshot({ path: fileURLToPath(new URL("../../work/account-type-free-device.png", import.meta.url)), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2)).toBe(false);
  await page.evaluate(() => {
    (window as any).__state.setup.colab = false;
    (window as any).__state.account.logged_in = false;
  });
  await expect(page.getByTestId("free-runtime-limit-hint")).toHaveCount(0);
  await expect(page.getByTestId("account-type-badge")).toHaveCount(0);
  await navItem(page, "设置").click();
  await expect(page.getByTestId("account-type-select")).toHaveCount(0);
});

test("settings Google account switcher supports notes, switch, logout, remove, 5-account cap, and privacy masking", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await mock(page, false);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.setup.colab = true;
    state.setup.persistent_login = true;
    state.account = {
      logged_in: true,
      account_id: "sub_alice",
      email: "alice@example.org",
      name: "Alice Chen",
      note: "个人 Pro",
      account_type: "pro",
      balance: 200,
      rate: 0,
      assignments: 0,
      checked_at: Date.now() / 1000,
    };
    state.saved_accounts = [
      {
        id: "sub_alice",
        email: "alice@example.org",
        name: "Alice Chen",
        note: "个人 Pro",
        active: true,
        account_type: "pro",
        persistent_login: true,
        drive_authorized: true,
        drive_headless: true,
      },
      {
        id: "sub_bob",
        email: "bob@corp.org",
        name: "Bob Lin",
        note: "公司号",
        active: false,
        account_type: "ultra",
        persistent_login: true,
        drive_authorized: true,
        drive_headless: false,
      },
    ];
    state.saved_accounts_max = 5;
  });

  await navItem(page, "设置").click();
  const panel = page.getByTestId("saved-accounts-panel");
  await expect(panel).toBeVisible();
  await expect(page.getByTestId("saved-accounts-count")).toHaveText("2 / 5");
  await expect(page.getByTestId("saved-account-item")).toHaveCount(2);
  await expect(page.getByTestId("active-account-note-tag")).toHaveText("个人 Pro");

  // Privacy mode masks both display names and emails in the saved account list.
  await page.getByTestId("nav-privacy-toggle").click();
  await expect(panel).not.toContainText("Alice Chen");
  await expect(panel).not.toContainText("Bob Lin");
  await expect(panel).not.toContainText("alice@example.org");
  await expect(panel).not.toContainText("bob@corp.org");
  await expect(panel.locator('[data-privacy-masked="true"]').first()).toBeVisible();
  await page.getByTestId("nav-privacy-toggle").click();
  await expect(panel).toContainText("Alice Chen");

  // Running instance disables switch, logout, add, and active removal while keeping note editing available.
  await page.evaluate(() => {
    (window as any).__state.runtime.state = "ready";
  });
  await expect(page.getByTestId("add-google-account-btn")).toBeDisabled();
  await expect(page.getByTestId("logout-google-account-btn")).toBeDisabled();
  await expect(panel.locator('[data-account-id="sub_bob"]').getByTestId("saved-account-switch-btn")).toBeDisabled();
  await expect(panel.locator('[data-account-id="sub_alice"]').getByTestId("saved-account-remove-btn")).toBeDisabled();
  await expect(panel.locator('[data-account-id="sub_bob"]').getByTestId("saved-account-note-btn")).toBeEnabled();
  await page.evaluate(() => {
    (window as any).__state.runtime.state = "stopped";
  });

  // Edit local note on Bob's row.
  const bobRow = panel.locator('[data-account-id="sub_bob"]');
  await bobRow.getByTestId("saved-account-note-btn").click();
  const noteInput = bobRow.getByTestId("saved-account-note-input");
  await noteInput.fill("工作主力");
  await bobRow.getByTestId("saved-account-note-save").click();
  await expect(bobRow.getByTestId("saved-account-note-tag")).toHaveText("工作主力");

  // Switch to Bob.
  await bobRow.getByTestId("saved-account-switch-btn").click();
  await expect(bobRow).toHaveAttribute("data-active", "true");
  await expect(page.getByTestId("active-account-note-tag")).toHaveText("工作主力");

  // Logout keeps both saved accounts in list without auto-switching.
  await page.getByTestId("logout-google-account-btn").click();
  await expect(page.getByTestId("logout-google-account-btn")).toHaveCount(0);
  await expect(page.getByTestId("saved-account-item")).toHaveCount(2);
  await expect(panel.locator('[data-active="true"]')).toHaveCount(0);

  // Switch back to Alice, then remove active Alice -> signs out without auto-switching to Bob.
  const aliceRow = panel.locator('[data-account-id="sub_alice"]');
  await aliceRow.getByTestId("saved-account-switch-btn").click();
  await expect(aliceRow).toHaveAttribute("data-active", "true");
  await aliceRow.getByTestId("saved-account-remove-btn").click();
  await page.locator(".ant-popover:visible .ant-btn-dangerous").click();
  await expect(page.getByTestId("saved-account-item")).toHaveCount(1);
  await expect(panel.locator('[data-active="true"]')).toHaveCount(0);

  // At 5/5 saved accounts, Add Account button is disabled.
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.saved_accounts = [1, 2, 3, 4, 5].map((i) => ({
      id: `sub_${i}`,
      email: `user${i}@example.org`,
      name: `User ${i}`,
      note: "",
      active: i === 1,
      account_type: "free",
      persistent_login: true,
      drive_authorized: true,
      drive_headless: true,
    }));
  });
  await expect(page.getByTestId("saved-accounts-count")).toHaveText("5 / 5");
  await expect(page.getByTestId("add-google-account-btn")).toBeDisabled();
});

test("topbar Google-style account switcher dropdown switches accounts, guards active runtime, logs out, and respects privacy mode", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await mock(page, false);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.setup.colab = true;
    state.setup.persistent_login = true;
    state.setup.drive_headless = true;
    state.account = {
      logged_in: true,
      account_id: "sub_alice",
      email: "alice@example.org",
      name: "Alice Chen",
      note: "个人 Pro",
      account_type: "pro",
      balance: 200,
      rate: 0,
      assignments: 0,
      checked_at: Date.now() / 1000,
    };
    state.saved_accounts = [
      {
        id: "sub_alice",
        email: "alice@example.org",
        name: "Alice Chen",
        note: "个人 Pro",
        active: true,
        account_type: "pro",
        persistent_login: true,
        drive_authorized: true,
        drive_headless: true,
      },
      {
        id: "sub_bob",
        email: "bob@corp.org",
        name: "Bob Lin",
        note: "公司号",
        active: false,
        account_type: "ultra",
        persistent_login: true,
        drive_authorized: true,
        drive_headless: false,
      },
    ];
    state.saved_accounts_max = 5;
  });

  // Open Google-style dropdown directly from the main Device page topbar.
  const trigger = page.getByTestId("topbar-account-switcher-trigger");
  await expect(trigger).toBeVisible();
  await trigger.click();
  const menu = page.getByTestId("topbar-account-switcher-menu");
  await expect(menu).toBeVisible();
  await expect(menu).toContainText("Alice Chen");
  await expect(menu).toContainText("alice@example.org");
  await expect(menu.getByTestId("topbar-active-account-note")).toHaveText("个人 Pro");
  await expect(menu.getByTestId("topbar-account-count")).toHaveText("2 / 5");

  // One-click switch to Bob closes dropdown and updates active account.
  await menu.locator('[data-account-id="sub_bob"]').click();
  await expect(menu).toHaveCount(0);
  await trigger.click();
  await expect(menu).toContainText("Bob Lin");
  await expect(menu.getByTestId("topbar-active-account-note")).toHaveText("公司号");

  // Running instance shows guard banner and disables switch/logout/add in dropdown.
  await page.evaluate(() => {
    (window as any).__state.runtime.state = "ready";
  });
  await expect(menu.getByTestId("topbar-account-runtime-guard")).toBeVisible();
  await expect(menu.getByTestId("topbar-account-logout-btn")).toBeDisabled();
  await expect(menu.getByTestId("topbar-account-add-btn")).toBeDisabled();
  await expect(menu.locator('[data-account-id="sub_alice"]')).toBeDisabled();
  await page.evaluate(() => {
    (window as any).__state.runtime.state = "stopped";
  });

  // Privacy mode masks names and emails inside the dropdown card, and unhovering hides synthetic glyphs immediately.
  await trigger.click(); // close dropdown first
  await page.getByTestId("nav-privacy-toggle").click();
  await trigger.click();
  await expect(menu).not.toContainText("Bob Lin");
  await expect(menu).not.toContainText("bob@corp.org");
  await expect(menu).not.toContainText("Alice Chen");
  await expect(menu).not.toContainText("alice@example.org");
  const heroEmailMask = menu
    .locator(".co-acct-sw-hero-email [data-privacy-masked='true']")
    .first();
  await heroEmailMask.hover();
  await expect(heroEmailMask).toHaveAttribute("data-privacy-peeking", "true");
  await expect(menu).toContainText("bob@corp.org");
  await expect
    .poll(async () =>
      heroEmailMask.locator(".co-privacy-mask-glyphs").evaluate((el) => {
        const style = window.getComputedStyle(el);
        return style.color !== "rgba(0, 0, 0, 0)" && Number(style.opacity) > 0.9;
      }),
    )
    .toBe(true);
  await page.mouse.move(10, 10);
  await expect(heroEmailMask).not.toHaveAttribute("data-privacy-peeking", "true");
  await expect(menu).not.toContainText("bob@corp.org");
  const heroGlyphsAfterLeave = await heroEmailMask
    .locator(".co-privacy-mask-glyphs")
    .evaluate((el) => {
      const style = window.getComputedStyle(el);
      return {
        color: style.color,
        opacity: Number(style.opacity),
        running: el.getAnimations().filter((a) => a.playState === "running").length,
      };
    });
  expect(heroGlyphsAfterLeave).toEqual({
    color: "rgba(0, 0, 0, 0)",
    opacity: 0,
    running: 0,
  });
  await trigger.click(); // close dropdown
  await page.getByTestId("nav-privacy-toggle").click();

  // Escape closes an open dropdown even when focus stays on the trigger button.
  await trigger.click();
  await expect(menu).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);

  // Logout from dropdown preserves saved accounts, keeps manage shortcut visible,
  // and lets user sign back in with 1 click.
  await trigger.click();
  await menu.getByTestId("topbar-account-logout-btn").click();
  await trigger.click();
  await expect(menu.getByTestId("topbar-account-manage-btn")).toBeVisible();
  await expect(menu.getByTestId("topbar-account-option")).toHaveCount(2);
  await menu.locator('[data-account-id="sub_alice"]').click();
  await trigger.click();
  await expect(menu).toContainText("Alice Chen");

  // Manage accounts button jumps straight to Settings page.
  await menu.getByTestId("topbar-account-manage-btn").click();
  await expect(page.getByTestId("saved-accounts-panel")).toBeVisible();

  // Waiting for Google login banner renders a right-side Cancel button that exits cleanly.
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.auth_url = "https://accounts.google.com/o/oauth2/auth?state=e2e-cancel";
    state.operation = {
      title: "等待 Google 登录",
      running: true,
      kind: "google_login",
      cancellable: true,
      cancelling: false,
    };
  });
  const cancelLoginBtn = page.getByTestId("op-cancel-google-login-btn");
  await expect(cancelLoginBtn).toBeVisible();
  await expect(cancelLoginBtn).toHaveText("取消");
  await cancelLoginBtn.click();
  await expect(cancelLoginBtn).toHaveCount(0);
  await expect(page.locator(".co-op-banner")).toHaveCount(0);
  await expect
    .poll(async () =>
      (await page.evaluate(() => (window as any).__calls)).some(
        (c: any) => c.action === "auth.colab.cancel",
      ),
    )
    .toBe(true);
});

test("community search selects all shards and submits remote install with fixed revision", async ({
  page,
}) => {
  await mock(page, true);
  await navItem(page, "设置").click();
  const concurrencySeg = page.locator(
    '.ant-segmented[aria-label="下载并发线程"]',
  );
  await expect(segmentedItem(concurrencySeg, "16 线程")).toBeVisible();
  await expect(segmentedItem(concurrencySeg, "8 线程")).toHaveCount(0);
  await segmentedItem(concurrencySeg, "32 线程").click();
  const drawer = await openApiModelDrawer(page);
  await expect(
    drawer.locator('.ant-segmented[aria-label="下载并发线程"]'),
  ).toHaveCount(0);
  await drawer.getByRole("tab", { name: /^社\s*区$/ }).click();
  await drawer
    .getByRole("searchbox", { name: "搜索 Hugging Face 模型" })
    .fill("Qwen");
  await expect(
    drawer.getByRole("heading", { name: "org/Qwen-GGUF" }),
  ).toBeVisible();
  await drawer.getByRole("button", { name: "选择版本" }).click();
  await expect(
    drawer.getByRole("radiogroup", { name: "选择量化版本" }),
  ).toContainText(/2 个.*文件/);
  await drawer
    .locator(".co-hub-selection")
    .getByRole("button", { name: "仅下载" })
    .click();
  const calls = await page.evaluate(() => (window as any).__calls);
  expect(
    calls.find((c: any) => c.action === "settings.save").payload
      .download_threads,
  ).toBe(32);
  expect(calls.find((c: any) => c.action === "hub.install").payload).toEqual({
    repo: "org/Qwen-GGUF",
    filename: "Qwen-Q4_K_M-00001-of-00002.gguf",
    revision: "a".repeat(40),
    download: true,
  });
  await expect(drawer.getByRole("tab", { name: /^我\s*的/ })).toHaveAttribute(
    "aria-selected",
    "true",
  );
});

test("download telemetry shows actual rate bytes ETA and connections", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    (window as any).__state.runtime.tasks = [
      {
        id: "test",
        kind: "download",
        state: "running",
        progress: 0.25,
        message: "model.gguf",
        download: {
          downloaded_bytes: 1024 ** 3,
          total_bytes: 4 * 1024 ** 3,
          speed_bps: 128 * 1024 ** 2,
          eta_seconds: 24,
          threads: 32,
          connections: 24,
          phase: "downloading",
          file_index: 1,
          file_count: 2,
        },
      },
    ];
  });
  await expect(page.locator(".co-task-bar")).toContainText("128.0 MiB/s");
  await expect(page.locator(".co-task-bar")).toContainText("24/32 个连接");
  await expect(page.locator(".co-task-bar")).toContainText("预计剩余 0:24");
});

test("model search spans the row and results expose size range downloads and likes", async ({
  page,
}) => {
  await mock(page);
  await page.evaluate(() => {
    const original = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, request: any) => {
      const result = await original(method, request);
      if (request?.action !== "hub.files") return result;
      const detail = JSON.parse(result);
      detail.files.push({
        filename: "Qwen-Q8_0.gguf",
        size: 8 * 1024 ** 3,
        shards: 1,
        quantization: "Q8_0",
        supported: true,
        reason: "",
      });
      return JSON.stringify(detail);
    };
  });
  const drawer = await openApiModelDrawer(page);
  const localToolbar = drawer.locator(".co-list-toolbar");
  const localSearch = localToolbar.locator(".co-model-search");
  const localSort = localToolbar.locator(".co-my-sort-select");
  const toolbarBox = (await localToolbar.boundingBox())!;
  const searchBox = (await localSearch.boundingBox())!;
  const sortBox = (await localSort.boundingBox())!;
  expect(searchBox.width + sortBox.width).toBeGreaterThan(
    toolbarBox.width - 16,
  );
  expect(searchBox.width).toBeGreaterThan(toolbarBox.width * 0.65);
  await drawer.getByRole("tab", { name: /^社\s*区$/ }).click();
  const hubSearchBar = drawer.locator(".co-hub-search-bar");
  const hubBrowser = drawer.locator(".co-hub-browser");
  const hubSearchInput = drawer.locator(".co-hub-search-input");
  const barBox = (await hubSearchBar.boundingBox())!;
  const bodyBox = (await hubBrowser.boundingBox())!;
  const inputBox = (await hubSearchInput.boundingBox())!;
  expect(barBox.width).toBeGreaterThan(bodyBox.width - 20);
  expect(inputBox.width).toBeGreaterThan(barBox.width * 0.55);
  const facts = drawer.locator(".co-hub-facts");
  await expect(facts).toContainText(/3\.81 GB – 8\.00 GB/);
  await expect(facts).toContainText(/2,000/);
  await expect(facts).toContainText(/120/);
  await drawer.getByRole("button", { name: "选择版本" }).click();
  await expect(drawer.locator(".co-hub-download-summary")).toContainText("3.81 GB");
  await expect(drawer.locator(".co-hub-download-summary")).toContainText(
    "共 2 个文件",
  );
  await drawer
    .getByRole("radiogroup", { name: "选择量化版本" })
    .getByRole("radio", { name: /Qwen-Q8_0\.gguf/ })
    .click();
  await expect(drawer.locator(".co-hub-download-summary")).toContainText("8.00 GB");
  await expect(drawer.locator(".co-hub-download-summary")).toContainText(
    "共 1 个文件",
  );
  const calls = await page.evaluate(() => (window as any).__calls);
  expect(calls.filter((c: any) => c.action === "hub.files")).toHaveLength(1);
  expect(
    calls.every((c: any) => ["hub.search", "hub.files"].includes(c.action)),
  ).toBe(true);
});

test("loading more preserves pending size lookups and changed search clears selection", async ({
  page,
}) => {
  await mock(page);
  await page.evaluate(() => {
    const original = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, request: any) => {
      if (request?.action === "hub.search")
        return JSON.stringify({
          models: [
            {
              repo: request.payload.cursor ? "org/second" : "org/first",
              downloads: 10,
              likes: 2,
              gated: false,
            },
          ],
          next_cursor: request.payload.cursor ? "" : "page-2",
        });
      if (
        request?.action === "hub.files" &&
        request.payload.repo === "org/first"
      ) {
        await new Promise<void>((resolve) => {
          (window as any).__finishDetails = resolve;
        });
      }
      return original(method, request);
    };
  });
  const drawer = await openApiModelDrawer(page);
  await drawer.getByRole("tab", { name: /^社\s*区$/ }).click();
  await expect(drawer.locator(".co-hub-size")).toContainText("读取中");
  await drawer.getByRole("button", { name: "加载更多" }).click();
  await expect(drawer.locator(".co-hub-repo")).toHaveCount(2);
  await page.evaluate(() => (window as any).__finishDetails());
  await expect(drawer.locator(".co-hub-size strong")).toHaveText([
    "3.81 GB",
    "3.81 GB",
  ]);
  await drawer.getByRole("button", { name: "选择版本" }).first().click();
  await expect(
    drawer.getByRole("radiogroup", { name: "选择量化版本" }),
  ).toBeVisible();
  await drawer
    .getByRole("searchbox", { name: "搜索 Hugging Face 模型" })
    .fill("another");
  await expect(drawer.locator(".co-hub-selection")).toHaveCount(0);
});

test("idle countdown decrements locally and only real interaction resets remote activity", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    (window as any).__state.runtime.idle = {
      phase: "countdown",
      remaining_seconds: 60,
      countdown_seconds: 60,
      idle_seconds: 180,
      server_time: Date.now() / 1000,
    };
  });
  await expect(page.locator(".co-idle-timer")).toContainText(
    /(自动|即将)释放 1:00/,
  );
  await expect(page.locator(".co-idle-timer")).toContainText(/0:5[0-9]/, {
    timeout: 4000,
  });
  expect(await page.evaluate(() => (window as any).__activity || 0)).toBe(0);
  await page.locator(".co-idle-timer").click();
  expect(await page.evaluate(() => (window as any).__activity)).toBe(1);
  await page.evaluate(() => {
    (window as any).__state.runtime.idle = {
      phase: "active",
      remaining_seconds: 240,
      countdown_seconds: 60,
      idle_seconds: 0,
      server_time: Date.now() / 1000,
    };
  });
  await expect(page.locator(".co-idle-timer")).toContainText(/暂停(自动)?释放/);
});

test("API model switching accepts edited options during inference and reports pending, failure and completion", async ({ page }) => {
  await mock(page, true);
  await page.evaluate(() => {
    const w = window as any;
    const state = w.__state;
    state.models[0].downloaded = true;
    state.models[0].loaded = true;
    state.runtime.loaded_model = "qwen";
    state.runtime.active_options = { context_length: 8192, temperature: 0.7 };
    state.runtime.public_api = { enabled: true, state: "ready", base_url: "https://api.example.com/v1" };
    state.runtime.tasks = [{ id: "api-request", kind: "public_responses", state: "running", model_id: "qwen" }];
    const original = w.mygo.call;
    w.mygo.call = async (method: string, request: any) => {
      if (method === "ColabOneDesktop.Command" && request?.action === "model.load") {
        w.__calls.push(request);
        await new Promise<void>((resolve) => { w.__acceptModelSwitch = resolve; });
        const task = { id: `model-switch-${w.__calls.filter((call: any) => call.action === 'model.load').length}`, kind: "load", state: "running", model_id: request.payload.id,
          message: "正在等待当前 API 请求完成，随后应用所选模型配置" };
        state.runtime.tasks.push(task);
        return JSON.stringify(task);
      }
      return original(method, request);
    };
  });
  const drawer = await openApiModelDrawer(page);
  const config = drawer.locator(".co-model-config-drawer");
  await expect(config).toBeVisible();
  await config.getByRole("button", { name: "32K", exact: true }).click();
  const apply = drawer.locator(".co-vram-console").getByRole("button", { name: "应用并重新装载" });
  await expect(apply).toBeEnabled();
  await apply.click();
  await expect(drawer.locator(".co-model-switch-feedback")).toContainText("32K");
  await expect(apply).toHaveClass(/ant-btn-loading/);
  expect(await page.evaluate(() => (window as any).__calls.filter((c: any) => c.action === "model.load").length)).toBe(1);
  await page.evaluate(() => (window as any).__acceptModelSwitch());
  await expect(drawer.locator(".co-model-switch-feedback")).toContainText("等待当前 API 请求完成");
  // The current model remains loaded while the API response finishes, but the API card shows the pending operation.
  await expect(page.locator(".co-api-model-slot")).toContainText("等待当前 API 请求完成");
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.runtime.tasks[0].state = "completed";
    state.runtime.tasks[1].state = "failed";
    state.runtime.tasks[1].error = "模型加载失败";
  });
  await expect(drawer.locator(".co-model-switch-feedback")).toContainText("模型加载失败");
  await expect(config.getByRole("button", { name: "32K", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(apply).toBeEnabled();
  await page.evaluate(() => { (window as any).__state.runtime.tasks = []; });
  await config.getByRole("button", { name: "64K", exact: true }).click();
  await apply.click();
  await page.evaluate(() => (window as any).__acceptModelSwitch());
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.runtime.tasks[0].state = "completed";
    state.runtime.active_options = { context_length: 65536, temperature: 0.7 };
  });
  await expect(drawer.locator(".co-model-switch-feedback")).toContainText("配置已应用");
  const calls = await page.evaluate(() => (window as any).__calls.filter((c: any) => c.action === "model.load"));
  expect(calls.map((c: any) => c.payload)).toEqual([
    {
      id: "qwen",
      context_length: 32768,
      temperature: 0.7,
      engine: "auto",
      speculative_mode: "auto",
      kv_cache_mode: "auto",
      parallel_slots: 0,
    },
    {
      id: "qwen",
      context_length: 65536,
      temperature: 0.7,
      engine: "auto",
      speculative_mode: "auto",
      kv_cache_mode: "auto",
      parallel_slots: 0,
    },
  ]);
  await drawer.locator(".co-vram-console").getByRole("button", { name: "使用此模型" }).click();
  await expect(drawer).toBeHidden();
  await expect(page.locator(".co-api-model-slot")).toContainText("64K · 温度 0.7");
  await openApiModelDrawer(page);
  await config.getByRole("button", { name: "128K", exact: true }).click();
  await apply.click();
  await page.evaluate(() => (window as any).__acceptModelSwitch());
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.runtime.tasks.at(-1).state = "completed";
    state.runtime.active_options = { context_length: 32768, temperature: 0.7 };
  });
  await expect(drawer.locator(".co-model-switch-feedback")).toContainText("远端调整了上下文");
  await expect(drawer.locator(".co-model-switch-feedback")).toContainText("32K");
  await expect(config.getByRole("button", { name: "128K", exact: true })).toHaveAttribute("aria-pressed", "true");
});

test("model load options pass real context settings from API drawer and top capsule navbar adapts across viewports", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    (window as any).__state.models[0].downloaded = true;
  });
  const modelDrawer = await openApiModelDrawer(page);
  const qwenRow = modelDrawer.locator(".co-model-card, .co-model-row", {
    hasText: "Qwen2.5 · 0.5B",
  });
  await qwenRow.getByRole("button", { name: /^参\s*数$/ }).click();
  const configDrawer = modelDrawer.locator(".co-model-config-drawer");
  await expect(configDrawer).toBeVisible();
  await configDrawer.getByRole("button", { name: "16K", exact: true }).click();
  const tempSlider = configDrawer.getByRole("slider");
  await tempSlider.focus();
  for (let i = 0; i < 4; i++) {
    await page.keyboard.press("ArrowLeft");
  }
  await expect(configDrawer).toContainText("0.3");
  await configDrawer.getByRole("button", { name: "装载显存" }).click();
  const call = await page.evaluate(() =>
    (window as any).__calls.find((c: any) => c.action === "model.load"),
  );
  expect(call.payload).toEqual({
    id: "qwen",
    context_length: 16384,
    temperature: 0.3,
    engine: "auto",
    speculative_mode: "auto",
    kv_cache_mode: "auto",
    parallel_slots: 0,
  });
  await modelDrawer
    .locator(".co-vram-console")
    .getByRole("button", { name: "使用此模型" })
    .click();
  await expect(modelDrawer).toBeHidden();
  await expect(page.locator(".co-api-model-slot")).toContainText("Qwen2.5 · 0.5B");
  await expect(page.locator(".co-api-model-slot")).toContainText("16K · 温度 0.3");
  await expect(page.locator(".co-api-examples pre")).toContainText('"model": "qwen"');

  await expect(page.locator(".co-brand-icon svg")).toBeVisible();
  await expect(page.locator(".co-nav-pill-track")).toHaveCSS(
    "border-radius",
    "9999px",
  );
  await expect(
    page.locator(".co-navbar nav .co-nav-pill-item.is-active"),
  ).toHaveCSS("border-radius", "9999px");

  // Compact viewport collapses pill labels cleanly to icon pills without losing accessible names.
  await page.setViewportSize({ width: 720, height: 800 });
  await navItem(page, "远端设备").click();
  await expect(page.getByRole("heading", { name: "远端设备" })).toBeVisible();
  await navItem(page, "对外 API").click();
  await expect(
    page.getByRole("heading", { name: "对外 API", exact: true }),
  ).toBeVisible();
  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 820 });
});

test("model drawer in API page supports 我的 & 社区, inline repo version picking, removal, one-click download-and-load and quick unload", async ({
  page,
}) => {
  await mock(page, false);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.models[0].common = false;
    s.common_repos = [
      {
        repo: "huihui-ai/Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF",
        name: "Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF",
        note: "默认模型",
      },
      {
        repo: "huihui-ai/Huihui-DeepSeek-V4.1-Flash-1017-abliterated-GGUF",
        name: "Huihui-DeepSeek-V4.1-Flash-1017-abliterated-GGUF",
        note: "默认模型",
      },
      {
        repo: "JonathanColetti/Qwen3.8-27B-Uncensored",
        name: "Qwen3.8-27B-Uncensored",
        note: "默认模型",
      },
    ];
  });
  const drawer = await openApiModelDrawer(page);
  const sourceTabs = drawer.locator(".co-model-tabs").getByRole("tablist");
  await expect(sourceTabs.getByRole("tab")).toHaveCount(2);
  await expect(sourceTabs.getByRole("tab", { name: /^我\s*的/ })).toBeVisible();
  await expect(sourceTabs.getByRole("tab", { name: /^社\s*区$/ })).toBeVisible();
  // Default "我的" view shows only the 3 default repositories (no extra built-in presets shelf).
  await expect(drawer.locator(".co-common-repo-row")).toHaveCount(3);
  await expect(drawer.locator(".preset-shelf")).toHaveCount(0);
  await expect(drawer.getByRole("button", { name: /手动导入/ })).toHaveCount(0);

  // Clicking "选择版本" expands inline version picker right inside "我的".
  const firstDefaultRow = drawer.locator(".co-common-repo-row").first();
  await firstDefaultRow.getByRole("button", { name: "选择版本" }).click();
  await expect(firstDefaultRow.locator(".co-repo-picker")).toBeVisible();
  await expect(
    firstDefaultRow.getByRole("button", { name: "下载并装载" }),
  ).toBeDisabled();
  await firstDefaultRow.getByRole("button", { name: "收起" }).click();
  await expect(firstDefaultRow.locator(".co-repo-picker")).toHaveCount(0);

  // Switch to "社区", pin a repo to "我的", then remove it from "我的".
  await sourceTabs.getByRole("tab", { name: /^社\s*区$/ }).click();
  await expect(drawer.locator(".curated-card")).toHaveCount(0);
  const hubCard = drawer.locator(".co-hub-repo", { hasText: "org/Qwen-GGUF" });
  await expect(hubCard).toBeVisible();
  await hubCard.getByRole("button", { name: /加入我的/ }).click();
  await expect(hubCard.getByRole("button", { name: /移出我的/ })).toBeVisible();
  await sourceTabs.getByRole("tab", { name: /^我\s*的/ }).click();
  const addedRepoRow = drawer.locator(".co-common-repo-row", {
    hasText: "org/Qwen-GGUF",
  });
  await expect(addedRepoRow).toBeVisible();
  await addedRepoRow.getByRole("button", { name: /移出我的/ }).click();
  await expect(
    drawer.locator(".co-common-repo-row", { hasText: "org/Qwen-GGUF" }),
  ).toHaveCount(0);

  // Bring GPU online and verify one-click download-and-load + quick unload.
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.models[0].common = true;
    s.runtime.state = "ready";
    s.runtime.protocol = 7;
    s.runtime.gpu = { name: "NVIDIA T4", total_mib: 15360, used_mib: 700 };
  });
  const qwenCard = drawer.locator(".co-model-card", { hasText: "Qwen2.5 · 0.5B" });
  await qwenCard.getByRole("button", { name: "下载并装载" }).click();
  const dlCall = await page.evaluate(() =>
    (window as any).__calls.find((c: any) => c.action === "model.download"),
  );
  expect(dlCall?.payload).toMatchObject({ id: "qwen", load: true });
  await expect(qwenCard).toContainText("使用中");

  const vramConsole = drawer.locator(".co-vram-console");
  await expect(vramConsole).toContainText("当前使用：Qwen2.5 · 0.5B");
  await expect(
    vramConsole.getByRole("button", { name: "使用此模型" }),
  ).toBeVisible();
  await vramConsole.getByRole("button", { name: /^卸\s*载$/ }).click();
  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as any).__calls.some((c: any) => c.action === "model.unload"),
      ),
    )
    .toBe(true);
  await expect(vramConsole).toHaveCount(0);
  await expect(qwenCard).toContainText("已下载");
});

test("API setup uses fixed domain only, remains local until enabled, and includes Codex config", async ({
  page,
}) => {
  await mock(page);
  await navItem(page, "对外 API").click();
  await expect(
    page.getByRole("heading", { name: "对外 API", exact: true }),
  ).toBeVisible();
  // Service model bar is a flat top-level card (not nested inside another hero card).
  await expect(page.locator(".co-api-page .ant-card .ant-card")).toHaveCount(0);
  await expect(page.locator(".co-api-hero-card")).toHaveCount(0);
  await expect(page.locator(".co-api-model-slot")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "复制 API 地址", exact: true }),
  ).toBeDisabled();
  // Temporary/quick domain option is completely removed; fixed-domain inputs are immediately visible.
  await expect(page.locator(".co-api-connection")).not.toContainText("临时地址");
  await expect(page.getByLabel("API 域名", { exact: true })).toBeVisible();
  await expect(page.locator(".co-api-examples pre")).toContainText(
    '"stream": true',
  );
  await expect(page.locator(".co-api-examples pre")).toContainText(
    '"model": "YOUR-MODEL-ID"',
  );
  await page.getByLabel("API 域名", { exact: true }).fill("api.example.com");
  await page
    .getByLabel("Cloudflare 安装命令或 Tunnel Token", { exact: true })
    .fill("offline-placeholder");
  await page.getByRole("button", { name: "保存配置", exact: true }).click();
  expect(
    (await page.evaluate(() => (window as any).__calls)).map(
      (x: any) => x[0] || x.action,
    ),
  ).toContain("api.save");
  await segmentedItem(
    page.locator('.ant-segmented[aria-label="调用示例语言"]'),
    "Python",
  ).click();
  await expect(page.locator(".co-api-examples pre")).toContainText(
    "from openai import OpenAI",
  );
  await expect(page.locator(".co-api-examples pre")).toContainText(
    "client.chat.completions.create",
  );
  await segmentedItem(
    page.locator('.ant-segmented[aria-label="调用示例语言"]'),
    "Codex",
  ).click();
  await expect(page.locator(".co-api-examples pre").first()).toContainText(
    'wire_api = "responses"',
  );
  await expect(page.locator(".co-api-examples pre").first()).toContainText(
    'model_reasoning_effort = "high"',
  );
  await expect(page.locator(".co-api-examples pre").first()).toContainText(
    "model_auto_compact_token_limit",
  );
  const codexCatalogGuide = page.locator(".co-codex-catalog-guide");
  await expect(codexCatalogGuide).toBeVisible();
  await codexCatalogGuide.locator("summary").click();
  await expect(codexCatalogGuide.locator("pre")).toContainText(
    '"slug": "colabone/auto"',
  );
  await expect(codexCatalogGuide.locator("pre")).toContainText(
    '"supported_reasoning_levels"',
  );
  await expect(codexCatalogGuide.locator("pre")).toContainText(
    '"auto_compact_token_limit"',
  );
  const calls = await page.evaluate(() => (window as any).__calls);
  expect(JSON.stringify(calls)).not.toContain("runtime.start");
  expect(JSON.stringify(calls)).not.toContain("api.start");
});

test("API page starts and stops only the public service and preserves page width", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.api_settings = {
      mode: "named",
      domain: "https://api.example.com",
      has_token: true,
      has_key: true,
    };
    s.runtime.public_api = {
      state: "stopped",
      enabled: false,
      mode: "named",
      url: "",
      requests: 0,
      active: 0,
      completed: 0,
      failed: 0,
    };
  });
  await navItem(page, "对外 API").click();
  await page
    .getByRole("button", { name: "开启 API 服务", exact: true })
    .click();
  await page.evaluate(() => {
    (window as any).__state.runtime.public_api = {
      state: "ready",
      enabled: true,
      mode: "named",
      url: "https://api.example.com",
      requests: 2,
      active: 1,
      completed: 1,
      failed: 0,
    };
  });
  await expect(
    page.getByRole("button", { name: "关闭服务", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".co-api-access")).toContainText(
    "https://api.example.com/v1",
  );
  await expect(page.getByLabel("API 域名", { exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "关闭服务", exact: true }).click();
  const calls = JSON.stringify(
    await page.evaluate(() => (window as any).__calls),
  );
  expect(calls).toContain("api.start");
  expect(calls).toContain("api.stop");
  expect(calls).not.toContain("runtime.release");
  await page.setViewportSize({ width: 900, height: 800 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("ComfyUI Studio validates and imports API workflow offline, rejects canvas format, and runs with dynamic overrides", async ({
  page,
}) => {
  await mock(page, false);
  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();
  const tablist = page.getByRole("tablist", { name: "ComfyUI 模式" });
  await expect(tablist.getByRole("tab")).toHaveCount(3);
  await expect(
    tablist.getByRole("tab", { name: /^工作流工坊/ }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(
    tablist.getByRole("tab", { name: /^实时演播/ }),
  ).toBeVisible();

  // Outputs gallery is tucked inside a drawer by default; toolbar exposes the Outputs trigger button.
  await expect(page.locator(".co-comfy-outputs-drawer-root")).toHaveCount(0);
  await expect(page.locator(".co-comfy-param-drawer-root")).toHaveCount(0);
  await expect(page.locator(".co-comfy-gallery-card")).toHaveCount(0);
  await expect(page.locator(".co-comfy-param-card")).toHaveCount(0);
  const outputsTrigger = page.locator(".co-comfy-outputs-trigger");
  await expect(outputsTrigger).toBeVisible();
  await expect(outputsTrigger).toContainText("输出结果");

  // Empty workflow card renders cleanly on its own without any stretched side gallery.
  await expect(page.locator(".co-comfy-empty-card")).toBeVisible();

  // Open import modal while GPU is stopped (offline import).
  await page
    .getByRole("button", { name: "导入 API 工作流 (JSON)" })
    .click();
  const modal = page.getByRole("dialog", {
    name: "导入 ComfyUI 工作流 (API JSON)",
  });
  await expect(modal).toBeVisible();

  // Reject ComfyUI Canvas format JSON with actionable Save (API Format) hint.
  await modal.getByLabel("工作流名称").fill("画布误导出测试");
  await modal
    .getByLabel("API 工作流 JSON")
    .fill(JSON.stringify({ nodes: [{ id: 1, type: "KSampler" }], links: [] }));
  await expect(modal.getByRole("alert")).toContainText("Save (API Format)");
  await expect(
    modal.getByRole("button", { name: "导入工作流", exact: true }),
  ).toBeDisabled();

  // Valid API format JSON passes validation and imports offline.
  const apiWorkflow = {
    "3": {
      class_type: "CLIPTextEncode",
      _meta: { title: "Prompt" },
      inputs: { text: "ocean sunrise", clip: ["1", 0] },
    },
    "6": {
      class_type: "KSampler",
      _meta: { title: "Sampler" },
      inputs: { seed: 42, steps: 20, positive: ["3", 0] },
    },
  };
  await modal.getByLabel("工作流名称").fill("测试文生图工作流");
  await modal.getByLabel("API 工作流 JSON").fill(JSON.stringify(apiWorkflow));
  await expect(modal).toContainText("格式校验通过，检测到 2 个节点");
  await modal.getByRole("button", { name: "导入工作流", exact: true }).click();
  await expect(modal).toBeHidden();

  // Imported workflow appears in the workflow list and automatically opens its Parameter Configuration Drawer.
  const workflowCard = page
    .locator(".co-comfy-workflow-list .co-comfy-workflow-item", {
      hasText: "测试文生图工作流",
    })
    .first();
  await expect(workflowCard).toBeVisible();
  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();
  const promptArea = paramDrawer.locator(".co-comfy-param-form textarea").first();
  await expect(promptArea).toHaveValue("ocean sunrise");

  // Close the Parameter Configuration Drawer, bring GPU online, start ComfyUI, and reopen via the workflow card.
  await paramDrawer
    .locator(".ant-drawer-footer")
    .getByRole("button", { name: /^关\s*闭$/ })
    .click();
  await expect(paramDrawer).toBeHidden();

  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.state = "ready";
    s.runtime.gpu = { name: "NVIDIA T4", total_mib: 15360, used_mib: 700 };
  });
  await page
    .getByRole("button", { name: "启动 ComfyUI", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "停止 ComfyUI" }),
  ).toBeVisible();

  await workflowCard.click();
  await expect(paramDrawer).toBeVisible();
  await expect(promptArea).toHaveValue("ocean sunrise");

  // Edit prompt inside the drawer and submit -> verifies comfyui.run overrides and auto-close.
  await promptArea.fill("neon harbor rain");
  await paramDrawer.getByRole("button", { name: "运行工作流" }).click();
  await expect(paramDrawer).toBeHidden();

  const calls = await page.evaluate(() => (window as any).__calls);
  expect(
    calls.some((c: any) => c.action === "comfyui.workflow.import"),
  ).toBe(true);
  expect(calls.some((c: any) => c.action === "comfyui.start")).toBe(true);
  const runCall = calls.find((c: any) => c.action === "comfyui.run");
  expect(runCall?.payload?.overrides).toMatchObject({
    "3.text": "neon harbor rain",
    "6.seed": 42,
    "6.steps": 20,
  });

  // Clicking the Outputs trigger opens the Output Results Drawer showing the clean empty state.
  await outputsTrigger.click();
  const outputsDrawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(outputsDrawer).toBeVisible();
  await expect(outputsDrawer).toContainText("空空如也");
  await page.keyboard.press("Escape");
  await expect(outputsDrawer).toBeHidden();
});

test("ComfyUI Studio pins built-in and imported cards in a persistent group", async ({
  page,
}) => {
  const catalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page);
  async function openStudio() {
    await page.evaluate((cat) => {
      const state = (window as any).__state;
      state.workflows = [
        ...cat.templates,
        {
          id: "custom-photo",
          name: "人像修图",
          source: "custom",
          node_count: 3,
          fields: [],
        },
      ];
      state.tts_engines = cat.tts_engines;
    }, catalog);
    await navItem(page, "ComfyUI").click();
  }
  await openStudio();
  const studio = page.locator(".co-comfy-studio-section");
  const cards = studio.getByRole("listitem");
  const pinned = studio.getByRole("list", { name: "已置顶" });
  const others = studio.getByRole("list", { name: "其他工作流" });
  const titles = ".co-comfy-wf-card-title";
  await expect(cards).toHaveCount(6);
  const initialOrder = await cards.locator(titles).allTextContents();
  await expect(studio.getByRole("heading", { level: 3 })).toHaveCount(0);

  await studio.getByRole("button", { name: "置顶工作流 人像修图" }).click();
  await expect(pinned.locator(titles)).toHaveText(["人像修图"]);
  await expect(studio.locator(".co-comfy-wf-grip")).toHaveCount(0);
  await expect(others.getByRole("listitem")).toHaveCount(5);
  await others
    .getByRole("button", { name: "置顶工作流 口播数字人" })
    .press("Enter");
  const unpinHuman = pinned.getByRole("button", { name: "取消置顶 口播数字人" });
  await expect(unpinHuman).toBeFocused();
  await expect(unpinHuman).toHaveAttribute("aria-pressed", "true");
  await expect(pinned.locator(titles)).toHaveText(["口播数字人", "人像修图"]);
  await expect(studio.locator(".co-comfy-count-tag")).toHaveText("6 个工作流");
  await expect(page.locator(".co-comfy-param-drawer-root")).toBeHidden();
  await expect(cards).toHaveCount(6);

  await page.reload();
  await openStudio();
  await expect(pinned.locator(titles)).toHaveText(["口播数字人", "人像修图"]);
  await unpinHuman.click();
  await pinned.getByRole("button", { name: "取消置顶 人像修图" }).click();
  await expect(pinned).toHaveCount(0);
  await expect(others).toHaveCount(0);
  await expect(cards.locator(titles)).toHaveText(initialOrder);

  await studio.getByRole("button", { name: "置顶工作流 人像修图" }).click();
  await pinned.getByRole("button", { name: "删除自定义工作流" }).click();
  await page.getByRole("button", { name: "确认删除" }).click();
  await expect(cards).toHaveCount(5);
  await expect(pinned).toHaveCount(0);
  await page.reload();
  await openStudio();
  await expect(cards).toHaveCount(6);
  await expect(pinned).toHaveCount(0);
});

test("ComfyUI Studio reorders pinned workflows by drag and keyboard and restores their order", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1160, height: 1200 });
  await mock(page);
  async function openStudio() {
    await page.evaluate(() => {
      (window as any).__state.workflows = ["修图", "配音", "插画", "剪辑"].map(
        (name, i) => ({
          id: "custom-" + i,
          name,
          source: "custom",
          node_count: 2,
          fields: [],
        }),
      );
    });
    await navItem(page, "ComfyUI").click();
  }
  await openStudio();
  const studio = page.locator(".co-comfy-studio-section");
  const pinned = studio.getByRole("list", { name: "已置顶" });
  const others = studio.getByRole("list", { name: "其他工作流" });
  const cards = pinned.getByRole("listitem");
  const titles = cards.locator(".co-comfy-wf-card-title");
  const grip = (name: string) =>
    cards.filter({ hasText: name }).locator(".co-comfy-wf-grip");
  for (const name of ["插画", "配音", "修图"]) {
    await studio.getByRole("button", { name: "置顶工作流 " + name }).click();
  }
  await expect(titles).toHaveText(["修图", "配音", "插画"]);
  await expect(others.locator(".co-comfy-wf-grip")).toHaveCount(0);
  await grip("插画").dragTo(cards.first());
  await expect(titles).toHaveText(["插画", "修图", "配音"]);
  await cards.first().locator(".co-comfy-wf-card-trigger").dragTo(cards.nth(1));
  await expect(titles).toHaveText(["修图", "插画", "配音"]);
  await expect(page.locator(".co-comfy-param-drawer-root")).toBeHidden();

  await grip("配音").hover();
  await page.mouse.down();
  await cards.first().hover();
  await expect(cards.first()).toHaveClass(/is-drop-before/);
  await page.keyboard.press("Escape");
  await page.mouse.up();
  await expect(page.locator(".co-comfy-wf-drag-preview")).toHaveCount(0);
  await grip("配音").dragTo(others.getByRole("listitem"));
  await expect(titles).toHaveText(["修图", "插画", "配音"]);
  await expect(others.getByRole("listitem")).toHaveCount(1);
  await page.reload();
  await openStudio();
  await expect(titles).toHaveText(["修图", "插画", "配音"]);

  // The center gap of the two-column grid inserts between the first two cards.
  const gridWidth = await pinned.evaluate((list) => list.clientWidth);
  await grip("配音").dragTo(pinned, {
    targetPosition: { x: gridWidth / 2, y: 50 },
  });
  await expect(titles).toHaveText(["修图", "配音", "插画"]);
  await grip("配音").press("Home");
  await expect(grip("配音")).toBeFocused();
  await expect(titles).toHaveText(["配音", "修图", "插画"]);
  await page.keyboard.press("ArrowDown");
  await expect(titles).toHaveText(["修图", "配音", "插画"]);
  await pinned.getByRole("button", { name: "取消置顶 配音" }).click();
  await expect(titles).toHaveText(["修图", "插画"]);
  await expect(others.locator(".co-comfy-wf-card-title")).toHaveText([
    "配音",
    "剪辑",
  ]);
});

test("ComfyUI built-in digital human unified entry shows beginner essentials first, auto-selects InfiniteTalk on T4, and omits non-commercial badges and banners", async ({
  page,
}) => {
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
  }, comfyCatalog);

  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();

  const cards = page.locator(".co-comfy-workflow-list .co-comfy-workflow-item");
  await expect(cards).toHaveCount(5);
  await expect(page.locator(".co-comfy-count-tag")).toContainText("5 个工作流");
  await expect(page.locator(".co-comfy-tab-badge")).toContainText("5");

  const digitalHumanCard = cards.first();
  await expect(digitalHumanCard).toHaveAttribute(
    "data-workflow-entry-key",
    "colabone-digital-human-group",
  );
  await expect(cards.nth(1)).toHaveAttribute(
    "data-workflow-entry-key",
    "fashion-tryon-h3",
  );
  await expect(cards.nth(2)).toHaveAttribute(
    "data-workflow-entry-key",
    "short-drama-h3",
  );
  await expect(cards.nth(3)).toHaveAttribute(
    "data-workflow-entry-key",
    "anime-drama-2d",
  );
  await expect(cards.nth(4)).toHaveAttribute(
    "data-workflow-entry-key",
    "audio-extract-studio",
  );
  await expect(
    digitalHumanCard.locator(".co-comfy-wf-card-title"),
  ).toHaveText("口播数字人");
  await expect(
    digitalHumanCard.locator(".co-comfy-workflow-desc"),
  ).toContainText("长视频稳健");
  await expect(
    digitalHumanCard.locator(".co-comfy-workflow-desc"),
  ).toContainText("旗舰高清");
  await expect(
    digitalHumanCard.locator(".co-comfy-wf-io-strip .co-comfy-wf-io-row"),
  ).toHaveCount(2);
  await digitalHumanCard.click();

  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();
  await expect(
    paramDrawer.locator(".co-comfy-drawer-title-text"),
  ).toHaveText("口播数字人");

  // Dual-option video engine switcher auto-selects InfiniteTalk on T4 (15 GB < 48 GB).
  const engineSwitcher = paramDrawer.getByTestId(
    "comfy-digital-human-engine-switcher",
  );
  await expect(engineSwitcher).toBeVisible();
  const infiniteTalkOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-infinitetalk",
  );
  const longCatOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-longcat",
  );
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "true");
  await expect(infiniteTalkOpt).toContainText("长视频稳健");
  await expect(infiniteTalkOpt).toContainText("InfiniteTalk");
  await expect(infiniteTalkOpt).toContainText("40 GB+");
  // On T4 (15 GB < 40 GB min_vram_mib), auto-selection suppresses the "推荐" badge.
  await expect(infiniteTalkOpt).not.toContainText("推荐");
  await expect(longCatOpt).toHaveAttribute("aria-checked", "false");
  await expect(longCatOpt).toContainText("旗舰高清");
  await expect(longCatOpt).toContainText("LongCat 1.6");
  await expect(longCatOpt).toContainText("48 GB+");

  // Beginner-essential basic fields are visible by default; Advanced Settings starts collapsed.
  await expect(paramDrawer).toContainText("主播人像照片");
  await expect(paramDrawer.locator(".co-comfy-segmented")).toBeVisible();
  await expect(paramDrawer).toContainText("口播文稿");
  await expect(paramDrawer).toContainText("远端 TTS 语音引擎");
  await expect(paramDrawer).toContainText("内置音色与试听");
  await expect(paramDrawer).toContainText("输出画幅与清晰度");

  const advancedToggle = paramDrawer.locator(".co-comfy-advanced-toggle");
  await expect(advancedToggle).toBeVisible();
  await expect(advancedToggle).toHaveAttribute("aria-expanded", "false");
  await expect(paramDrawer.locator("#comfy-field-15_steps")).toBeHidden();
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_max_segment_seconds"),
  ).toBeHidden();

  // TTS strip stays clean without commercial/non-commercial badges or disclaimer banners.
  const ttsStrip = paramDrawer.locator(".co-comfy-tts-strip");
  await expect(ttsStrip).toContainText("MOSS-TTS v1.5");
  await expect(ttsStrip).not.toContainText("可商用开源");
  await expect(ttsStrip).not.toContainText("仅限非商用");
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);

  const ttsSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_tts_engine)",
  );
  await expect(ttsSelect).toBeVisible();
  await chooseAntOption(page, ttsSelect, /Fish Speech S2-Pro/);
  await expect(ttsStrip).toContainText("Fish Speech S2-Pro");
  await expect(ttsStrip).not.toContainText("仅非商用");
  await expect(ttsStrip).not.toContainText("仅限非商用");
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);

  // Expanding and collapsing Advanced Settings reveals engine-tuned defaults without license banners.
  await advancedToggle.click();
  await expect(advancedToggle).toHaveAttribute("aria-expanded", "true");
  await expect(paramDrawer.locator("#comfy-field-15_steps")).toHaveValue("8");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_max_segment_seconds"),
  ).toHaveValue("20");
  await advancedToggle.click();
  await expect(advancedToggle).toHaveAttribute("aria-expanded", "false");
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);
});

test("ComfyUI built-in digital human unified entry translates cleanly to Japanese across card, engine switcher, Parameter Drawer, and TTS engine", async ({
  page,
}) => {
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.runtime.active_engine = "comfyui";
    s.runtime.comfyui.running = true;
    s.runtime.comfyui.state = "ready";
  }, comfyCatalog);

  // Switch locale to ja-JP via the top navbar locale switcher.
  await page.getByTestId("topbar-locale-trigger").click();
  await page.locator('.co-locale-menu-item[data-locale="ja-JP"]').click();
  await expect(page.locator("html")).toHaveAttribute("lang", "ja-JP");

  // Open ComfyUI Studio and confirm localized header + single unified digital human card.
  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", {
      name: "ComfyUI ワークフローエンジン",
      exact: true,
    }),
  ).toBeVisible();

  const cards = page.locator(".co-comfy-workflow-list .co-comfy-workflow-item");
  await expect(cards).toHaveCount(5);
  await expect(page.locator(".co-comfy-count-tag")).toContainText(
    "5 件のワークフロー",
  );

  const digitalHumanCard = cards.first();
  await expect(digitalHumanCard).toHaveAttribute(
    "data-workflow-entry-key",
    "colabone-digital-human-group",
  );
  await expect(
    digitalHumanCard.locator(".co-comfy-wf-card-title"),
  ).toHaveText("トーキング・デジタルヒューマン");
  await expect(
    digitalHumanCard.locator(".co-comfy-workflow-desc"),
  ).toContainText("長尺安定");
  await expect(
    digitalHumanCard.locator(".co-comfy-workflow-desc"),
  ).toContainText("フラッグシップ HD");
  await expect(digitalHumanCard).not.toContainText("口播数字人");
  await expect(digitalHumanCard).not.toContainText("长视频稳健");
  await expect(digitalHumanCard).not.toContainText("旗舰高清");
  await expect(digitalHumanCard).not.toContainText("输入人像照片");
  await expect(digitalHumanCard).not.toContainText("默认采用");

  const cardIoRows = digitalHumanCard.locator(
    ".co-comfy-wf-io-strip .co-comfy-wf-io-row",
  );
  await expect(cardIoRows).toHaveCount(2);
  await expect(cardIoRows.nth(0)).toContainText("入力：人物写真 + 原稿または音声");
  await expect(cardIoRows.nth(1)).toContainText("出力：高画質音声付き動画 (MP4)");
  const [cardInputBox, cardOutputBox] = await Promise.all([
    cardIoRows.nth(0).boundingBox(),
    cardIoRows.nth(1).boundingBox(),
  ]);
  expect(cardInputBox).not.toBeNull();
  expect(cardOutputBox).not.toBeNull();
  expect(cardOutputBox!.y).toBeGreaterThanOrEqual(
    cardInputBox!.y + cardInputBox!.height - 1,
  );

  // Open the Parameter Drawer and verify Japanese header, engine switcher, guide/field descriptions, preflight strip, and TTS engine.
  await digitalHumanCard.click();
  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();
  await expect(
    paramDrawer.locator(".co-comfy-drawer-title-text"),
  ).toHaveText("トーキング・デジタルヒューマン");

  const engineSwitcher = paramDrawer.getByTestId(
    "comfy-digital-human-engine-switcher",
  );
  await expect(engineSwitcher).toBeVisible();
  await expect(
    engineSwitcher.locator(".co-comfy-engine-gpu-hint"),
  ).toContainText("に合わせて自動推奨");
  const infiniteTalkOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-infinitetalk",
  );
  const longCatOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-longcat",
  );
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "true");
  await expect(infiniteTalkOpt).toContainText("長尺安定");
  // On T4 (15 GB < 40 GB min_vram_mib), the recommended pill is suppressed.
  await expect(infiniteTalkOpt).not.toContainText("おすすめ");
  await expect(longCatOpt).toHaveAttribute("aria-checked", "false");
  await expect(longCatOpt).toContainText("フラッグシップ HD");
  await expect(longCatOpt).toContainText(
    "LongCat 1.6 ネイティブ 720p + SeedVR2 7B / FlashVSR+ 超解像",
  );
  await expect(longCatOpt).not.toContainText("非商用");

  const drawerIoRows = paramDrawer.locator(
    ".co-comfy-beginner-guide-io .co-comfy-beginner-guide-io-row",
  );
  await expect(drawerIoRows).toHaveCount(2);
  await expect(drawerIoRows.nth(0)).toContainText("入力：人物写真 + 原稿または音声");
  await expect(drawerIoRows.nth(1)).toContainText("出力：高画質音声付き動画 (MP4)");
  const [drawerInputBox, drawerOutputBox] = await Promise.all([
    drawerIoRows.nth(0).boundingBox(),
    drawerIoRows.nth(1).boundingBox(),
  ]);
  expect(drawerInputBox).not.toBeNull();
  expect(drawerOutputBox).not.toBeNull();
  expect(drawerOutputBox!.y).toBeGreaterThanOrEqual(
    drawerInputBox!.y + drawerInputBox!.height - 1,
  );
  await expect(
    paramDrawer.locator(".co-comfy-field-desc").first(),
  ).toContainText("正面または上半身");
  await expect(paramDrawer.locator(".co-comfy-segmented")).toContainText(
    "台本を入力（AI 自動音声）",
  );
  await expect(paramDrawer.locator(".co-comfy-segmented")).toContainText(
    "既存音声をアップロード",
  );

  // T4 (15 GB) preflight VRAM warning strip renders in Japanese inside the drawer.
  const preflightWarning = paramDrawer.locator(
    ".co-comfy-preflight-strip.is-warning",
  );
  await expect(preflightWarning).toBeVisible();
  await expect(preflightWarning).toContainText("GPU VRAM が不足しています");
  await expect(preflightWarning).toContainText("40 GB");
  await expect(preflightWarning).toContainText("15 GB");

  // Default TTS engine name & description (MOSS-TTS v1.5) render in Japanese.
  await expect(
    paramDrawer.locator(".co-comfy-tts-strip-name"),
  ).toHaveText(
    "MOSS-TTS v1.5（8B・31 言語長文フラッグシップ）",
  );
  await expect(
    paramDrawer.locator(".co-comfy-tts-strip-desc"),
  ).toContainText("長文音声モデル");

  // Switching to LongCat updates the preflight VRAM warning to 48 GB in Japanese.
  await longCatOpt.click();
  await expect(longCatOpt).toHaveAttribute("aria-checked", "true");
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "false");
  await expect(preflightWarning).toContainText("GPU VRAM が不足しています");
  await expect(preflightWarning).toContainText("48 GB");
  await expect(preflightWarning).toContainText("15 GB");

  // Expand Advanced Settings and confirm zero leaked Simplified Chinese labels/descriptions inside the drawer.
  await paramDrawer.locator(".co-comfy-advanced-toggle").click();
  await expect(paramDrawer).not.toContainText("口播数字人");
  await expect(paramDrawer).not.toContainText("长视频稳健");
  await expect(paramDrawer).not.toContainText("旗舰高清");
  await expect(paramDrawer).not.toContainText("视频生成引擎");
  await expect(paramDrawer).not.toContainText("输入人像照片");
  await expect(paramDrawer).not.toContainText("主播人像照片");
  await expect(paramDrawer).not.toContainText("商用推荐");
  await expect(paramDrawer).not.toContainText("仅非商用");
  await expect(paramDrawer).not.toContainText("面壁智能开源");

  // Switch to en-US to verify English plural workflow count ("5 workflows") and clean engine labels.
  await page.keyboard.press("Escape");
  await expect(paramDrawer).toBeHidden();
  await page.getByTestId("topbar-locale-trigger").click();
  await page.locator('.co-locale-menu-item[data-locale="en-US"]').click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en-US");
  await expect(page.locator(".co-comfy-count-tag")).toHaveText("5 workflows");
  await expect(
    digitalHumanCard.locator(".co-comfy-wf-card-title"),
  ).toHaveText("Talking Digital Human");
});

test("ComfyUI digital human validates audio source toggle, IndexTTS-2 required reference audio, T4 preflight VRAM warning, and LogDrawer Escape coordination", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.runtime.active_engine = "comfyui";
    s.runtime.comfyui.running = true;
    s.runtime.comfyui.state = "ready";
  }, comfyCatalog);

  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();

  // Open inline LogDrawer first so both LogDrawer and Parameter Drawer are active simultaneously.
  const logPanel = page.locator("#activity-panel");
  await page.getByRole("button", { name: "展开运行日志" }).click();
  await expect(logPanel).toBeVisible();

  const digitalHumanCard = page
    .locator(
      '.co-comfy-workflow-list .co-comfy-workflow-item[data-workflow-entry-key="colabone-digital-human-group"]',
    )
    .first();
  await expect(digitalHumanCard).toBeVisible();
  await expect(
    digitalHumanCard.locator(".co-comfy-wf-card-title"),
  ).toHaveText("口播数字人");
  await digitalHumanCard.click();

  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();
  await expect(logPanel).toBeVisible();
  await expect(
    paramDrawer.getByTestId("comfy-engine-option-digital-human-infinitetalk"),
  ).toHaveAttribute("aria-checked", "true");

  // 1. Preflight VRAM warning banner on T4 (15 GB) with InfiniteTalk + default MOSS-TTS v1.5 (40 GB required).
  const preflightWarning = paramDrawer.locator(
    ".co-comfy-preflight-strip.is-warning",
  );
  await expect(preflightWarning).toBeVisible();
  await expect(preflightWarning).toContainText(
    "当前 GPU 显存不足（需 40 GB，当前 15 GB）",
  );

  // 2. Escape coordination with LogDrawer: first Escape closes ONLY Parameter Drawer while keeping LogDrawer open.
  await page.keyboard.press("Escape");
  await expect(paramDrawer).toBeHidden();
  await expect(logPanel).toBeVisible();

  // Second Escape now closes LogDrawer cleanly.
  await page.keyboard.press("Escape");
  await expect(logPanel).toHaveCount(0);

  // Reopen Parameter Drawer for audio source toggle & IndexTTS-2 validation checks.
  await digitalHumanCard.click();
  await expect(paramDrawer).toBeVisible();

  // 3. Audio source toggle (tts / audio): switching to uploaded audio hides script_text,
  //    keeps drawer free of non-commercial license banners, and updates T4 preflight VRAM requirement to InfiniteTalk's 40 GB.
  const ttsSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_tts_engine)",
  );
  await expect(ttsSelect).toBeVisible();
  await chooseAntOption(page, ttsSelect, /Fish Speech S2-Pro/);
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);

  const audioModeBtn = paramDrawer.locator(
    '.co-comfy-segmented button[role="radio"]',
    { hasText: "上传现成音频" },
  );
  const ttsModeBtn = paramDrawer.locator(
    '.co-comfy-segmented button[role="radio"]',
    { hasText: "输入文稿（AI 自动配音）" },
  );
  await audioModeBtn.click();
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_script_text"),
  ).toHaveCount(0);
  await expect(paramDrawer.locator("#comfy-field-2_audio")).toHaveCount(1);
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);
  await expect(preflightWarning).toContainText(
    "当前 GPU 显存不足（需 40 GB，当前 15 GB）",
  );

  // 4. Switch back to TTS, provide portrait + script, pick IndexTTS-2:
  //    - Built-in named female voices (沈知意 / 林小满) do NOT require uploading voice_ref_audio.
  //    - Switching pipeline.voice_preset to custom (自定义音色) enforces required voice_ref_audio.
  await ttsModeBtn.click();
  const scriptInput = paramDrawer.locator("#comfy-field-pipeline_script_text");
  await expect(scriptInput).toBeVisible();
  await scriptInput.fill("大家好，这是一段用于离线回归验证的口播文稿。");

  // Upload a minimal PNG for the required presenter portrait.
  await paramDrawer.locator("#comfy-field-1_image").setInputFiles({
    name: "presenter.png",
    mimeType: "image/png",
    buffer: Buffer.from([
      0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d,
    ]),
  });
  await expect(paramDrawer).toContainText("presenter.png");

  const voicePresetSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_voice_preset)",
  );
  await expect(voicePresetSelect).toBeVisible();
  await expect(voicePresetSelect).toContainText("沈知意 · 知性女主播");

  await chooseAntOption(page, ttsSelect, /IndexTTS-2/);
  await expect(paramDrawer.locator(".co-comfy-tts-strip")).toContainText(
    "IndexTTS-2.5",
  );
  await expect(paramDrawer.locator(".co-comfy-tts-strip")).not.toContainText(
    "仅非商用",
  );
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);

  // With default built-in female voice (沈知意) or switching to 林小满, voice_ref_audio is NOT required.
  await expect(paramDrawer.locator(".co-comfy-field-required-hint")).toHaveCount(
    0,
  );
  await chooseAntOption(page, voicePresetSelect, /林小满 · 甜美活力/);
  await expect(paramDrawer.locator(".co-comfy-field-required-hint")).toHaveCount(
    0,
  );

  // Switching to custom voice enforces required voice_ref_audio on IndexTTS-2.5 and blocks run.
  await chooseAntOption(page, voicePresetSelect, /自定义音色/);
  await expect(
    paramDrawer.locator(".co-comfy-field-required-hint"),
  ).toContainText("IndexTTS-2.5 选择「自定义音色」时必须上传参考音色音频");

  await paramDrawer.locator(".co-comfy-drawer-run-btn").click();

  // Submission must be blocked: no comfyui.run emitted, drawer stays open, and error toast explains missing reference voice.
  const errorToast = page.locator(".co-toast.is-error .co-toast-message").last();
  await expect(errorToast).toBeVisible();
  await expect(errorToast).toContainText("请先填写或上传必填项：参考音色");
  await expect(errorToast).not.toContainText("（可选）");
  await expect(paramDrawer).toBeVisible();
  const blockedRunCalls = await page.evaluate(() =>
    ((window as any).__calls || []).filter((c: any) => c.action === "comfyui.run"),
  );
  expect(blockedRunCalls).toHaveLength(0);

  // Switching back to built-in female voice (林小满 · 甜美活力) clears the requirement and submits cleanly without uploading audio.
  await chooseAntOption(page, voicePresetSelect, /林小满 · 甜美活力/);
  await expect(paramDrawer.locator(".co-comfy-field-required-hint")).toHaveCount(
    0,
  );
  await paramDrawer.locator(".co-comfy-drawer-run-btn").click();
  await expect(paramDrawer).toBeHidden();
  const submittedRunCalls = await page.evaluate(() =>
    ((window as any).__calls || []).filter((c: any) => c.action === "comfyui.run"),
  );
  expect(submittedRunCalls).toHaveLength(1);
  expect(submittedRunCalls[0]?.payload?.workflow_id).toBe(
    "digital-human-infinitetalk",
  );
  expect(submittedRunCalls[0]?.payload?.overrides).toMatchObject({
    "pipeline.tts_engine": "indextts2",
    "pipeline.voice_preset": "lin_xiaoman",
  });
});

test("ComfyUI LongCat 1.6 native flagship engine auto-selects on G4 96 GB, exposes built-in voices, 96GB quality/framing/upscale defaults, clean drawer without license banners, and conditional sampling controls", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.runtime.active_engine = "comfyui";
    s.runtime.comfyui.running = true;
    s.runtime.comfyui.state = "ready";
    s.runtime.gpu = {
      name: "NVIDIA RTX PRO 6000 Blackwell",
      total_mib: 98304,
      used_mib: 1024,
    };
    if (s.runtime.resources?.gpu) {
      s.runtime.resources.gpu = {
        ...s.runtime.resources.gpu,
        name: "NVIDIA RTX PRO 6000 Blackwell",
        total_mib: 98304,
        used_mib: 1024,
      };
    }
  }, comfyCatalog);

  await navItem(page, "ComfyUI").click();
  const digitalHumanCard = page
    .locator(
      '.co-comfy-workflow-list .co-comfy-workflow-item[data-workflow-entry-key="colabone-digital-human-group"]',
    )
    .first();
  await expect(digitalHumanCard).toBeVisible();
  await expect(
    digitalHumanCard.locator(".co-comfy-wf-card-title"),
  ).toHaveText("口播数字人");
  await digitalHumanCard.click();

  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();
  await expect(
    paramDrawer.locator(".co-comfy-drawer-title-text"),
  ).toHaveText("口播数字人");

  // On G4 (96 GB >= 48 GB), opening the unified card auto-selects LongCat 1.6 flagship engine.
  const longCatOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-longcat",
  );
  const infiniteTalkOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-infinitetalk",
  );
  await expect(longCatOpt).toHaveAttribute("aria-checked", "true");
  await expect(longCatOpt).toContainText("推荐");
  await expect(longCatOpt).toContainText("LongCat 1.6");
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "false");

  // 1. Basic params display the built-in voice selector with all 5 named female voices + custom.
  await expect(paramDrawer).toContainText("内置音色与试听");
  const voicePresetSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_voice_preset)",
  );
  await expect(voicePresetSelect).toBeVisible();
  await expect(voicePresetSelect).toContainText("沈知意 · 知性女主播");

  await voicePresetSelect.click();
  const voiceDropdown = page
    .locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)")
    .last();
  await expect(voiceDropdown).toBeVisible();
  for (const voiceLabel of [
    "沈知意 · 知性女主播",
    "林小满 · 甜美活力",
    "苏晚晴 · 温柔治愈",
    "顾清岚 · 干练职场",
    "陆明薇 · 播音气质",
  ]) {
    await expect(voiceDropdown).toContainText(voiceLabel);
  }
  const voiceListHolder = voiceDropdown
    .locator(".rc-virtual-list-holder")
    .first();
  if ((await voiceListHolder.count()) > 0) {
    await voiceListHolder.evaluate((el: HTMLElement) => {
      el.scrollTop = el.scrollHeight;
      el.dispatchEvent(new Event("scroll"));
    });
  }
  await expect(voiceDropdown).toContainText("自定义音色");
  if ((await voiceListHolder.count()) > 0) {
    await voiceListHolder.evaluate((el: HTMLElement) => {
      el.scrollTop = 0;
      el.dispatchEvent(new Event("scroll"));
    });
  }
  await voiceDropdown
    .locator(".ant-select-item-option", { hasText: "苏晚晴 · 温柔治愈" })
    .first()
    .click();
  await expect(voicePresetSelect).toContainText("苏晚晴 · 温柔治愈");

  // 2. Basic flagship controls show 96GB native defaults (cinema_flagship, half_body_gestures, auto, 1920x1080).
  const qualityPresetSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_quality_preset)",
  );
  const framingStyleSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_framing_style)",
  );
  const upscaleSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_upscale_mode)",
  );
  const resolutionSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_target_resolution)",
  );

  await expect(qualityPresetSelect).toBeVisible();
  await expect(qualityPresetSelect).toContainText("电影级旗舰");
  await expect(framingStyleSelect).toBeVisible();
  await expect(framingStyleSelect).toContainText("半身自然手势");
  await expect(upscaleSelect).toBeVisible();
  await expect(upscaleSelect).toContainText("自动匹配");
  await expect(resolutionSelect).toBeVisible();
  await expect(resolutionSelect).toContainText("横屏全高清 1080p");

  // No non-commercial license banners in either TTS mode or uploaded audio mode.
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);

  const audioModeBtn = paramDrawer.locator(
    '.co-comfy-segmented button[role="radio"]',
    { hasText: "上传现成音频" },
  );
  const ttsModeBtn = paramDrawer.locator(
    '.co-comfy-segmented button[role="radio"]',
    { hasText: "输入文稿（AI 自动配音）" },
  );
  await audioModeBtn.click();
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);
  await ttsModeBtn.click();

  // Advanced controls stay collapsed until expanded.
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_sampling_mode"),
  ).toBeHidden();
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_num_inference_steps"),
  ).toBeHidden();

  // 3. Expand Advanced Settings and verify Cinema Flagship non-distilled defaults (50 steps, Audio CFG 4, CRF 16)
  //    and conditional visibility of Dual-LoRA controls when switching quality_preset to balanced_hd.
  const advancedToggle = paramDrawer.locator(".co-comfy-advanced-toggle");
  await advancedToggle.click();
  await expect(advancedToggle).toHaveAttribute("aria-expanded", "true");

  await expect(
    paramDrawer.locator("#comfy-field-pipeline_audio_guidance_scale"),
  ).toHaveValue("4.0");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_text_guidance_scale"),
  ).toHaveValue("4.0");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_num_inference_steps"),
  ).toHaveValue("50");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_ref_img_index"),
  ).toHaveValue("10");
  await expect(paramDrawer.locator("#comfy-field-pipeline_crf")).toHaveValue(
    "16",
  );
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_positive_prompt"),
  ).toHaveValue("");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_mix_steps"),
  ).toHaveCount(0);
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_mix_alpha"),
  ).toHaveCount(0);

  // Switching quality_preset to balanced_hd reveals Dual-LoRA mix controls and hides non-distilled CFG controls.
  await chooseAntOption(page, qualityPresetSelect, /高质均衡/);
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_mix_steps"),
  ).toHaveValue("4");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_mix_alpha"),
  ).toHaveValue("1.00");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_audio_guidance_scale"),
  ).toHaveCount(0);
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_num_inference_steps"),
  ).toHaveCount(0);

  // Switching back to cinema_flagship restores non-distilled CFG controls.
  await chooseAntOption(page, qualityPresetSelect, /电影级旗舰/);
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_num_inference_steps"),
  ).toHaveValue("50");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_mix_steps"),
  ).toHaveCount(0);
});

test("ComfyUI unified digital human card preserves common inputs across engine switch, resets engine-specific fields, and remembers manual choice across reload", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  const applyG4DigitalHumanState = (cat: any) => {
    const s = (window as any).__state;
    if (!s) return;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.runtime.active_engine = "comfyui";
    s.runtime.comfyui.running = true;
    s.runtime.comfyui.state = "ready";
    s.runtime.gpu = {
      name: "NVIDIA RTX PRO 6000 Blackwell",
      total_mib: 98304,
      used_mib: 1024,
    };
    if (s.runtime.resources?.gpu) {
      s.runtime.resources.gpu = {
        ...s.runtime.resources.gpu,
        name: "NVIDIA RTX PRO 6000 Blackwell",
        total_mib: 98304,
        used_mib: 1024,
      };
    }
  };

  await mock(page, true);
  await page.addInitScript(applyG4DigitalHumanState, comfyCatalog);
  await page.evaluate(applyG4DigitalHumanState, comfyCatalog);

  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();

  // 1. Built-in catalog collapses the 2 digital human engines into 1 unified card alongside AI Fashion Try-On, 2D Anime Drama, and Universal Audio Extract (count 4 in 2-column grid, half-grid width).
  const workflowList = page.locator(".co-comfy-workflow-list");
  const cards = workflowList.locator(".co-comfy-workflow-item");
  await expect(cards).toHaveCount(5);
  await expect(page.locator(".co-comfy-count-tag")).toContainText("5 个工作流");
  await expect(page.locator(".co-comfy-tab-badge")).toContainText("5");

  const unifiedCard = cards.first();
  await expect(unifiedCard).toHaveAttribute(
    "data-workflow-entry-key",
    "colabone-digital-human-group",
  );
  await expect(unifiedCard.locator(".co-comfy-wf-card-title")).toHaveText(
    "口播数字人",
  );
  const [listBox, cardBox] = await Promise.all([
    workflowList.boundingBox(),
    unifiedCard.boundingBox(),
  ]);
  expect(listBox).not.toBeNull();
  expect(cardBox).not.toBeNull();
  expect(cardBox!.width).toBeGreaterThan(listBox!.width * 0.45);
  expect(cardBox!.width).toBeLessThan(listBox!.width * 0.55);

  // 2. On G4 96 GB, opening the drawer auto-selects LongCat-Avatar with the recommended badge.
  await unifiedCard.click();
  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();
  await expect(
    paramDrawer.locator(".co-comfy-drawer-title-text"),
  ).toHaveText("口播数字人");

  const longCatOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-longcat",
  );
  const infiniteTalkOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-infinitetalk",
  );
  await expect(longCatOpt).toHaveAttribute("aria-checked", "true");
  await expect(longCatOpt).toContainText("推荐");
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "false");
  // Auto-selection does not persist a manual override, and re-clicking the active radio stays a no-op.
  expect(
    await page.evaluate(() =>
      window.localStorage.getItem("colabone.comfy.digital_human.engine"),
    ),
  ).toBeNull();
  await longCatOpt.click();
  expect(
    await page.evaluate(() =>
      window.localStorage.getItem("colabone.comfy.digital_human.engine"),
    ),
  ).toBeNull();

  // Keyboard navigation (ArrowLeft / ArrowRight) inside the radiogroup moves focus and switches engines.
  await longCatOpt.focus();
  await page.keyboard.press("ArrowLeft");
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "true");
  await expect(infiniteTalkOpt).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await expect(longCatOpt).toHaveAttribute("aria-checked", "true");
  await expect(longCatOpt).toBeFocused();

  // 3. Fill common inputs (portrait, script, voice preset, target resolution, pause) and LongCat 1.6 native-specific controls.
  const sampleScript =
    "大家好，这是一段用于双引擎切换无损迁移回归验证的口播文稿。";
  await paramDrawer.locator("#comfy-field-1_image").setInputFiles({
    name: "presenter.png",
    mimeType: "image/png",
    buffer: Buffer.from([
      0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d,
    ]),
  });
  await expect(paramDrawer).toContainText("presenter.png");

  const scriptInput = paramDrawer.locator("#comfy-field-pipeline_script_text");
  await scriptInput.fill(sampleScript);

  const voicePresetSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_voice_preset)",
  );
  await chooseAntOption(page, voicePresetSelect, /林小满 · 甜美活力/);
  await expect(voicePresetSelect).toContainText("林小满 · 甜美活力");

  const resolutionSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_target_resolution)",
  );
  await chooseAntOption(page, resolutionSelect, /竖屏全高清 1080p/);
  await expect(resolutionSelect).toContainText("竖屏全高清 1080p");

  const qualityPresetSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_quality_preset)",
  );
  const upscaleSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_upscale_mode)",
  );
  await chooseAntOption(page, qualityPresetSelect, /高质均衡/);
  await chooseAntOption(page, upscaleSelect, /SeedVR2 7B Sharp/);
  await expect(upscaleSelect).toContainText("SeedVR2 7B Sharp");

  const advancedToggle = paramDrawer.locator(".co-comfy-advanced-toggle");
  await advancedToggle.click();
  await expect(advancedToggle).toHaveAttribute("aria-expanded", "true");

  const pauseInput = paramDrawer.locator("#comfy-field-pipeline_pause_seconds");
  await pauseInput.click();
  await pauseInput.fill("0.42");
  await pauseInput.blur();
  await expect(pauseInput).toHaveValue("0.42");

  const nativeSeedInput = paramDrawer.locator("#comfy-field-pipeline_seed");
  await nativeSeedInput.click();
  await nativeSeedInput.fill("777");
  await nativeSeedInput.blur();
  await expect(nativeSeedInput).toHaveValue("777");

  // 4. Switch to InfiniteTalk: common inputs stay intact while engine-specific fields and incompatible upscale reset cleanly.
  await infiniteTalkOpt.click();
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "true");
  await expect(longCatOpt).toHaveAttribute("aria-checked", "false");
  expect(
    await page.evaluate(() =>
      window.localStorage.getItem("colabone.comfy.digital_human.engine"),
    ),
  ).toBe("digital-human-infinitetalk");

  // Preserved common inputs:
  await expect(paramDrawer).toContainText("presenter.png");
  await expect(scriptInput).toHaveValue(sampleScript);
  await expect(voicePresetSelect).toContainText("林小满 · 甜美活力");
  await expect(resolutionSelect).toContainText("1080p");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_pause_seconds"),
  ).toHaveValue("0.42");

  // Cleanly reset engine-specific advanced fields & updated preflight download size:
  await expect(paramDrawer.locator("#comfy-field-15_steps")).toHaveValue("8");
  await expect(paramDrawer.locator("#comfy-field-15_seed")).toHaveValue("42");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_max_segment_seconds"),
  ).toHaveValue("20");
  await expect(upscaleSelect).toContainText("AI 2x");
  await expect(upscaleSelect).not.toContainText("SeedVR2");
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_quality_preset"),
  ).toHaveCount(0);
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_framing_style"),
  ).toHaveCount(0);
  await expect(
    paramDrawer.locator("#comfy-field-pipeline_seed"),
  ).toHaveCount(0);
  await expect(paramDrawer.locator(".co-comfy-preflight-strip")).toContainText(
    "26.6 GB",
  );

  // 5. Reload page, return to ComfyUI, and reopen unified card: manual InfiniteTalk preference persists on G4 96 GB.
  await page.reload();
  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();
  await page
    .locator(
      '.co-comfy-workflow-list .co-comfy-workflow-item[data-workflow-entry-key="colabone-digital-human-group"]',
    )
    .first()
    .click();
  await expect(paramDrawer).toBeVisible();

  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "true");
  await expect(longCatOpt).toHaveAttribute("aria-checked", "false");
  await expect(longCatOpt).toContainText("推荐");
  await expect(paramDrawer.locator(".co-comfy-preflight-strip")).toContainText(
    "26.6 GB",
  );

  // Clicking "恢复默认" inside the header overflow menu resets form inputs while preserving the manually selected engine.
  await expect(paramDrawer.getByTestId("comfy-workflow-preset-bar")).toHaveCount(
    0,
  );
  await scriptInput.fill("恢复默认前临时口播内容");
  await expect(scriptInput).toHaveValue("恢复默认前临时口播内容");
  await paramDrawer.getByTestId("comfy-drawer-more-btn").click();
  const moreMenu = page.getByTestId("comfy-workflow-more-menu");
  await expect(moreMenu).toBeVisible();
  await expect(moreMenu.getByTestId("comfy-save-preset-btn")).toBeVisible();
  await expect(moreMenu.getByTestId("comfy-export-config-btn")).toBeVisible();
  await expect(moreMenu.getByTestId("comfy-import-config-btn")).toBeVisible();
  await moreMenu.getByTestId("comfy-reset-defaults-btn").click();
  await expect(moreMenu).toBeHidden();
  await expect(scriptInput).toHaveValue("");
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "true");
  await expect(longCatOpt).toHaveAttribute("aria-checked", "false");
  expect(
    await page.evaluate(() =>
      window.localStorage.getItem("colabone.comfy.digital_human.engine"),
    ),
  ).toBe("digital-human-infinitetalk");

  // 6. Submitting emits comfyui.run with workflow_id = digital-human-infinitetalk.
  await paramDrawer
    .locator("#comfy-field-pipeline_script_text")
    .fill(sampleScript);
  await paramDrawer.locator("#comfy-field-1_image").setInputFiles({
    name: "presenter.png",
    mimeType: "image/png",
    buffer: Buffer.from([
      0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d,
    ]),
  });
  await expect(paramDrawer).toContainText("presenter.png");
  await paramDrawer.locator(".co-comfy-drawer-run-btn").click();
  await expect(paramDrawer).toBeHidden();

  const submittedRunCalls = await page.evaluate(() =>
    ((window as any).__calls || []).filter((c: any) => c.action === "comfyui.run"),
  );
  expect(submittedRunCalls).toHaveLength(1);
  expect(submittedRunCalls[0]?.payload?.workflow_id).toBe(
    "digital-human-infinitetalk",
  );
});

test("ComfyUI param drawer header overflow menu supports Escape layering, preset save/apply/delete confirm, config import, and reset", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 860 });
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.runtime.active_engine = "comfyui";
    s.runtime.comfyui.running = true;
    s.runtime.comfyui.state = "ready";
    s.runtime.gpu = {
      name: "NVIDIA RTX PRO 6000 Blackwell",
      total_mib: 98304,
      used_mib: 1024,
    };
  }, comfyCatalog);

  await navItem(page, "ComfyUI").click();
  await page.locator(".co-comfy-workflow-item").first().click();
  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();
  await expect(paramDrawer.getByTestId("comfy-workflow-preset-bar")).toHaveCount(
    0,
  );

  const moreBtn = paramDrawer.getByTestId("comfy-drawer-more-btn");
  const moreMenu = page.getByTestId("comfy-workflow-more-menu");
  const scriptInput = paramDrawer.locator("#comfy-field-pipeline_script_text");

  // 1. Opening the overflow menu stays open across live snapshot refreshes, and pressing Escape closes only the menu, leaving the drawer open.
  await expect(moreBtn.getByTestId("comfy-drawer-more-dot")).toHaveCount(0);
  await moreBtn.click();
  await expect(moreMenu).toBeVisible();
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.gpu = {
      ...(s.runtime.gpu || {}),
      used_mib: ((s.runtime.gpu && s.runtime.gpu.used_mib) || 1024) + 128,
    };
  });
  await page.waitForTimeout(1400);
  await expect(moreMenu).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(moreMenu).toBeHidden();
  await expect(paramDrawer).toBeVisible();

  // 2. Save current parameters as a template via the header overflow menu.
  await scriptInput.fill("口播配置模板初始台词");
  await moreBtn.click();
  await expect(moreMenu).toBeVisible();
  await moreMenu.getByTestId("comfy-save-preset-btn").click();
  await expect(moreMenu).toBeHidden();

  const presetNameInput = page.getByTestId("comfy-save-preset-name-input");
  await expect(presetNameInput).toBeVisible();
  await presetNameInput.fill("旗舰口播常用模板");
  await page
    .locator(".ant-modal-wrap:visible")
    .getByRole("button", { name: /保\s*存/ })
    .click();
  await expect(presetNameInput).toBeHidden();
  await expect(moreBtn.getByTestId("comfy-drawer-more-dot")).toBeVisible();

  // 3. Modify form field, then reapply the saved template from the overflow menu.
  await scriptInput.fill("临时修改后的口播内容");
  await expect(scriptInput).toHaveValue("临时修改后的口播内容");
  await moreBtn.click();
  await expect(moreMenu).toBeVisible();
  await expect(moreMenu).toContainText("配置模板 (1)");
  await moreMenu.locator(".co-comfy-preset-apply").first().click();
  await expect(moreMenu).toBeHidden();
  await expect(scriptInput).toHaveValue("口播配置模板初始台词");

  // 4. Nested delete Popconfirm: stays inside viewport, yields active toasts below the menu so clicks never deadlock, Escape & Cancel close only Popconfirm while keeping menu open, and confirm deletes cleanly.
  const toastHost = page.locator(".co-toast-host");
  await expect(toastHost).toHaveAttribute("data-toast-under-popup", "false");
  await moreBtn.click();
  await expect(moreMenu).toBeVisible();
  await expect(toastHost).toHaveAttribute("data-toast-under-popup", "true");
  const stackingCheck = await page.evaluate(() => {
    const host = document.querySelector<HTMLElement>(".co-toast-host");
    const popover = document.querySelector<HTMLElement>(
      ".co-comfy-drawer-more-popover",
    );
    return {
      toastZ: host ? Number.parseInt(getComputedStyle(host).zIndex || "0", 10) : 0,
      popoverZ: popover
        ? Number.parseInt(getComputedStyle(popover).zIndex || "0", 10)
        : 0,
    };
  });
  expect(stackingCheck.popoverZ).toBeGreaterThan(stackingCheck.toastZ);
  expect(stackingCheck.toastZ).toBeGreaterThan(1160);

  await expect
    .poll(async () => {
      const box = await moreMenu.boundingBox();
      if (!box) return false;
      return box.x >= 0 && box.y >= 0 && box.x + box.width <= 1280;
    })
    .toBe(true);

  const deleteTrigger = moreMenu
    .locator(".co-comfy-preset-item")
    .first()
    .getByRole("button", { name: "删除" });
  await deleteTrigger.click();
  const popconfirm = moreMenu.locator(".ant-popconfirm");
  await expect(popconfirm).toBeVisible();
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.gpu = {
      ...(s.runtime.gpu || {}),
      used_mib: ((s.runtime.gpu && s.runtime.gpu.used_mib) || 1024) + 256,
    };
  });
  await page.waitForTimeout(1400);
  await expect(moreMenu).toBeVisible();
  await expect(popconfirm).toBeVisible();
  await expect
    .poll(async () => {
      const box = await popconfirm.boundingBox();
      if (!box) return false;
      return box.x >= 0 && box.y >= 0 && box.x + box.width <= 1280;
    })
    .toBe(true);

  await page.keyboard.press("Escape");
  await expect(popconfirm).toBeHidden();
  await expect(moreMenu).toBeVisible();

  await deleteTrigger.click();
  await expect(popconfirm).toBeVisible();
  await popconfirm.getByRole("button", { name: /取\s*消/ }).click();
  await expect(popconfirm).toBeHidden();
  await expect(moreMenu).toBeVisible();

  await deleteTrigger.click();
  await expect(popconfirm).toBeVisible();
  await popconfirm.getByRole("button", { name: /删\s*除/ }).click();
  await expect(popconfirm).toBeHidden();
  await expect(moreMenu).toBeVisible();
  await expect(moreMenu.locator(".co-comfy-preset-item")).toHaveCount(0);
  await expect(moreBtn.getByTestId("comfy-drawer-more-dot")).toHaveCount(0);

  // 5. Importing a JSON config file via the external file input works cleanly after closing the menu.
  const [fileChooser] = await Promise.all([
    page.waitForEvent("filechooser"),
    moreMenu.getByTestId("comfy-import-config-btn").click(),
  ]);
  await expect(moreMenu).toBeHidden();
  await expect(toastHost).toHaveAttribute("data-toast-under-popup", "false");
  const portableConfig = {
    format: "colabone.workflow_config",
    version: 1,
    name: "导入测试配置",
    workflow_id: "digital-human-longcat",
    params: {
      "pipeline.script_text": "通过配置文件导入的口播台词",
    },
  };
  await fileChooser.setFiles({
    name: "digital-human-config.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(portableConfig), "utf8"),
  });
  await expect(scriptInput).toHaveValue("通过配置文件导入的口播台词");

  // 6. Reset defaults closes the menu and clears the script input.
  await moreBtn.click();
  await expect(moreMenu).toBeVisible();
  await moreMenu.getByTestId("comfy-reset-defaults-btn").click();
  await expect(moreMenu).toBeHidden();
  await expect(scriptInput).toHaveValue("");
});

test("ComfyUI fresh-VM longcat_avatar_native runs directly while ComfyUI is stopped, shows processing status, prompts start for InfiniteTalk, and renders clean card specs and disk footprint", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.runtime.active_engine = "none";
    s.runtime.comfyui = {
      ...(s.runtime.comfyui || {}),
      installed: false,
      running: false,
      state: "stopped",
      active_pack: "",
      queue_running: 0,
      queue_pending: 0,
    };
    s.runtime.gpu = {
      name: "NVIDIA RTX PRO 6000 Blackwell",
      total_mib: 98304,
      used_mib: 1024,
    };
    s.runtime.resources = {
      ...(s.runtime.resources || {}),
      gpu: {
        ...(s.runtime.resources?.gpu || {}),
        name: "NVIDIA RTX PRO 6000 Blackwell",
        total_mib: 98304,
        used_mib: 1024,
      },
      disk: {
        total_bytes: 235 * 1024 ** 3,
        used_bytes: 40 * 1024 ** 3,
        free_bytes: 195 * 1024 ** 3,
        percent: 17.0,
      },
    };
  }, comfyCatalog);

  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();

  // Top Engine Status card starts in stopped state on a fresh GPU VM before any task is submitted.
  const engineCard = page.locator(".co-comfy-engine-card");
  await expect(engineCard.locator(".co-comfy-status-tag")).toContainText(
    "未启动",
  );

  // Workflow list uses role="list" / role="listitem" with clean cards free of non-commercial pills or suffixes.
  const workflowList = page.locator('.co-comfy-workflow-list[role="list"]');
  await expect(workflowList).toBeVisible();
  const cards = workflowList.locator('.co-comfy-workflow-item[role="listitem"]');
  await expect(cards).toHaveCount(5);

  const unifiedCard = cards.first();
  const cardSpecs = unifiedCard.locator(".co-comfy-wf-specs");
  await expect(
    cardSpecs.locator('.co-comfy-wf-spec-badge[data-spec-kind="vram"]'),
  ).toContainText("显存 40–48 GB+");
  await expect(
    cardSpecs.locator('.co-comfy-wf-spec-badge[data-spec-kind="engines"]'),
  ).toContainText("2 款引擎可选");
  await expect(unifiedCard.locator(".co-comfy-noncommercial-pill")).toHaveCount(0);
  await expect(unifiedCard).not.toContainText("非商用");

  const fashionCard = cards.nth(1);
  await expect(fashionCard.locator(".co-comfy-wf-card-title")).toHaveText(
    "AI 模特换装棚拍",
  );
  const fashionSpecs = fashionCard.locator(".co-comfy-wf-specs");
  await expect(
    fashionSpecs.locator('.co-comfy-wf-spec-badge[data-spec-kind="vram"]'),
  ).toContainText("显存 22 GB+");
  await expect(
    fashionSpecs.locator('.co-comfy-wf-spec-badge[data-spec-kind="disk"]'),
  ).toContainText("磁盘 约 52 GB");
  await expect(fashionCard.locator(".co-comfy-noncommercial-pill")).toHaveCount(0);
  await expect(fashionCard).not.toContainText("非商用");

  // Open the unified card: G4 96 GB auto-selects digital-human-longcat (longcat_avatar_native).
  await unifiedCard.click();
  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();

  const longCatOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-longcat",
  );
  const infiniteTalkOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-infinitetalk",
  );
  await expect(longCatOpt).toHaveAttribute("aria-checked", "true");

  // Native preflight disk footprint strip renders cleanly without non-commercial banners or license pills.
  const preflightInfo = paramDrawer.locator(".co-comfy-preflight-strip.is-info");
  await expect(preflightInfo).toBeVisible();
  await expect(preflightInfo).toContainText("78.0 GB");
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);

  const advancedToggle = paramDrawer.locator(".co-comfy-advanced-toggle");
  await advancedToggle.click();
  await expect(advancedToggle).toHaveAttribute("aria-expanded", "true");
  const specsStrip = paramDrawer.locator(".co-comfy-specs-pills");
  await expect(specsStrip).toContainText("推荐磁盘 约 78 GB");
  await expect(specsStrip).not.toContainText("非商用");

  // While ComfyUI is stopped on a fresh GPU VM, LongCat 1.6 native shows Run directly (NOT "Start ComfyUI first").
  const runBtn = paramDrawer.locator(".co-comfy-drawer-run-btn");
  await expect(runBtn).toBeEnabled();
  await expect(runBtn).toHaveText(/运行工作流/);
  await expect(runBtn).not.toContainText("先启动 ComfyUI");

  // Switching to InfiniteTalk while ComfyUI is stopped still prompts to start ComfyUI first.
  await infiniteTalkOpt.click();
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "true");
  await expect(runBtn).toContainText("先启动 ComfyUI 引擎");

  // Switch back to LongCat 1.6 native, provide portrait + script, and submit directly without comfyui.start.
  await longCatOpt.click();
  await expect(longCatOpt).toHaveAttribute("aria-checked", "true");
  await expect(runBtn).toHaveText(/运行工作流/);

  await paramDrawer.locator("#comfy-field-1_image").setInputFiles({
    name: "native_host.png",
    mimeType: "image/png",
    buffer: Buffer.from([
      0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d,
    ]),
  });
  await expect(paramDrawer).toContainText("native_host.png");
  await paramDrawer
    .locator("#comfy-field-pipeline_script_text")
    .fill("原生旗舰引擎免启动 ComfyUI 直接提交验证。");

  await runBtn.click();
  await expect(paramDrawer).toBeHidden();

  const recordedCalls = await page.evaluate(() => (window as any).__calls || []);
  const startCalls = recordedCalls.filter((c: any) => c.action === "comfyui.start");
  const runCalls = recordedCalls.filter((c: any) => c.action === "comfyui.run");
  expect(startCalls).toHaveLength(0);
  expect(runCalls).toHaveLength(1);
  expect(runCalls[0]?.payload?.workflow_id).toBe("digital-human-longcat");

  // While comfyRunTask is active and ComfyUI stays stopped, top Engine Status card shows active processing status instead of "未启动".
  await page.evaluate(() => {
    const s = (window as any).__state;
    const now = Date.now() / 1000;
    s.runtime.tasks = [
      {
        id: "task-comfy-run",
        kind: "comfyui_run",
        state: "running",
        model_id: "digital-human-longcat",
        progress: 0.42,
        message: "正在执行原生 720p LongCat 1.6 渲染",
        created_at: now,
        updated_at: now,
      },
    ];
  });

  const statusTag = engineCard.locator(".co-comfy-status-tag");
  await expect(statusTag).toContainText("队列运行中");
  await expect(statusTag).not.toContainText("未启动");
  await expect(
    statusTag.locator(".ant-badge-status-processing"),
  ).toBeVisible();
  await expect(engineCard.locator(".co-comfy-engine-sub")).toContainText(
    "正在执行原生引擎任务「口播数字人 · 96GB 电影级旗舰版」",
  );
});

test("ComfyUI Native Canvas manages authenticated tunnel and opens window or browser without exposing token", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.active_engine = "comfyui";
    s.runtime.comfyui.running = true;
    s.runtime.comfyui.state = "ready";
  });
  await navItem(page, "ComfyUI").click();
  await page
    .getByRole("tablist", { name: "ComfyUI 模式" })
    .getByRole("tab", { name: /^原生画布/ })
    .click();
  await expect(
    page.getByRole("heading", { name: "原生节点画布安全访问" }),
  ).toBeVisible();

  // Fixed-domain mode only: temporary option is removed and domain + token inputs are visible directly.
  const canvasSection = page.locator(".co-comfy-canvas-section");
  await expect(canvasSection).not.toContainText("临时安全地址");
  await expect(page.getByLabel("画布域名")).toBeVisible();
  await page.getByLabel("画布域名").fill("comfy.example.com");
  await page
    .getByLabel("Cloudflare 安装命令或 Tunnel Token")
    .fill("offline-placeholder");

  // Start authenticated canvas tunnel.
  await page.getByRole("button", { name: "开启原生画布" }).click();
  await expect(page.locator(".co-comfy-canvas-access")).toContainText(
    "comfy.example.com",
  );
  // Auth token must never be rendered in visible DOM.
  await expect(page.locator("body")).not.toContainText(
    "mock-secret-canvas-token",
  );

  // Launch in dedicated native window and system browser via Go bridge bindings.
  await page.getByRole("button", { name: "在独立窗口打开" }).click();
  await page.getByRole("button", { name: "在系统浏览器打开" }).click();
  expect(await page.evaluate(() => (window as any).__canvasOpenCalls)).toEqual([
    "window",
    "browser",
  ]);

  // Stop canvas tunnel.
  await page.getByRole("button", { name: "关闭画布隧道" }).first().click();
  const actions = (await page.evaluate(() => (window as any).__calls)).map(
    (c: any) => c.action,
  );
  expect(actions).toContain("comfyui.canvas.start");
  expect(actions).toContain("comfyui.canvas.stop");
});

test("appearance follows system, persists explicit choices and updates native chrome", async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await mock(page);
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await navItem(page, "设置").click();
  const choices = page.locator('.ant-segmented[aria-label="外观模式"]');
  await expect(segmentedItem(choices, "跟随系统")).toHaveClass(
    /ant-segmented-item-selected/,
  );
  await expect(
    segmentedItem(choices, "跟随系统").locator('input[type="radio"]'),
  ).toBeChecked();
  await segmentedItem(choices, "浅色").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect
    .poll(() => page.evaluate(() => (window as any).__nativeAppearance))
    .toBe("light");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await navItem(page, "设置").click();
  await expect(segmentedItem(choices, "浅色")).toHaveClass(
    /ant-segmented-item-selected/,
  );
  await expect(
    segmentedItem(choices, "浅色").locator('input[type="radio"]'),
  ).toBeChecked();
  await segmentedItem(choices, "跟随系统").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.emulateMedia({ colorScheme: "light" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "切换到深色模式" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(segmentedItem(choices, "深色")).toHaveClass(
    /ant-segmented-item-selected/,
  );
  await expect(
    segmentedItem(choices, "深色").locator('input[type="radio"]'),
  ).toBeChecked();
  expect(await page.evaluate(() => (window as any).__calls)).toEqual([]);
  await page
    .getByRole("button", { name: "添加到开始菜单", exact: true })
    .click();
  await expect(page.getByText("已加入开始菜单")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "更新开始菜单快捷方式", exact: true }),
  ).toBeVisible();
});

for (const appearance of ["light", "dark"] as const) {
  test(`${appearance} ColabOne capsule theme keeps high contrast, red billing and readable workspace controls`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: appearance });
    await mock(page, true);
    const bg = appearance === "dark" ? "rgb(21, 22, 27)" : "rgb(255, 255, 255)";
    const elevatedBg =
      appearance === "dark" ? "rgb(28, 30, 38)" : "rgb(255, 255, 255)";
    const brandColor =
      appearance === "dark" ? "rgb(244, 244, 245)" : "rgb(17, 24, 39)";
    const activePillBg =
      appearance === "dark" ? "rgb(255, 255, 255)" : "rgb(17, 24, 39)";
    const activePillText =
      appearance === "dark" ? "rgb(17, 24, 39)" : "rgb(255, 255, 255)";
    await expect(page.locator(".co-brand")).toHaveCSS("color", brandColor);
    const activeNav = page.locator(".co-navbar nav .co-nav-pill-item.is-active");
    await expect(activeNav).toHaveCSS("background-color", activePillBg);
    await expect(activeNav).toHaveCSS("color", activePillText);
    await expect(activeNav).toHaveCSS("border-radius", "9999px");
    await expect(page.locator(".co-device-panel")).toHaveCSS(
      "background-color",
      bg,
    );
    await expect(page.locator(".co-billing-pill")).toHaveCSS(
      "color",
      appearance === "dark" ? "rgb(248, 113, 113)" : "rgb(220, 38, 38)",
    );
    await expect(page.locator(".co-stop-all")).toHaveCSS(
      "color",
      "rgb(255, 255, 255)",
    );
    await page.getByRole("button", { name: "展开运行日志" }).click();
    await expect(page.locator(".co-log-drawer")).toHaveCSS(
      "background-color",
      elevatedBg,
    );
    await page.getByRole("button", { name: "收起运行日志", exact: true }).click();
    await page.evaluate(() => {
      (window as any).__state.models[0].downloaded = true;
    });
    const checkWorkspace = async (label: string) => {
      const problems = await page.evaluate(() => {
        const failures: string[] = [];
        const rgba = (value: string) => {
          const m = value.match(/[\d.]+/g)!.map(Number);
          return [m[0], m[1], m[2], m.length >= 4 ? m[3] : 1];
        };
        const blend = (fg: number[], bg: number[]) => {
          const a = fg[3];
          return [
            fg[0] * a + bg[0] * (1 - a),
            fg[1] * a + bg[1] * (1 - a),
            fg[2] * a + bg[2] * (1 - a),
            1,
          ];
        };
        const effectiveBg = (node: HTMLElement) => {
          const layers: number[][] = [];
          let cur: HTMLElement | null = node;
          while (cur) {
            const bg = rgba(getComputedStyle(cur).backgroundColor);
            if (bg[3] > 0) layers.push(bg);
            if (bg[3] >= 1) break;
            cur = cur.parentElement;
          }
          let acc = [255, 255, 255, 1];
          for (let i = layers.length - 1; i >= 0; i--) {
            acc = blend(layers[i], acc);
          }
          return acc;
        };
        const luminance = (c: number[]) =>
          c
            .slice(0, 3)
            .map((v) => {
              v /= 255;
              return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
            })
            .reduce(
              (sum, value, i) => sum + value * [0.2126, 0.7152, 0.0722][i],
              0,
            );
        for (const el of document.querySelectorAll<HTMLElement>(
          "input:not([type=range]):not([type=radio]):not([type=checkbox]), select, textarea, .ant-select-selector, .ant-card, .co-vram-console, .co-model-card, .co-model-config-drawer, .co-common-repo-row, .co-comfy-card, .ant-segmented-item-selected",
        )) {
          if (!el.offsetWidth || (el as HTMLInputElement).disabled) continue;
          const css = getComputedStyle(el),
            rawBg = rgba(css.backgroundColor);
          if (rawBg[3] === 0) continue;
          const bg = effectiveBg(el),
            fg = blend(rgba(css.color), bg);
          const a = luminance(fg),
            b = luminance(bg);
          if ((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) < 4.5)
            failures.push(`contrast ${el.className}`);
        }
        if (document.documentElement.scrollWidth > innerWidth)
          failures.push("horizontal overflow");
        if (document.documentElement.scrollHeight > innerHeight)
          failures.push("vertical document overflow");
        return failures;
      });
      expect(problems, label).toEqual([]);
    };
    for (const label of ["对外 API", "ComfyUI", "设置"] as const) {
      await navItem(page, label).click();
      await checkWorkspace(label);
      if (label === "对外 API") {
        await page
          .locator(".co-api-model-slot")
          .getByRole("button", { name: /选择模型|切换模型/ })
          .click();
        await expect(page.locator(".co-models-drawer")).toBeVisible();
        await checkWorkspace("对外 API - 模型抽屉");
        await page.keyboard.press("Escape");
        await expect(page.locator(".co-models-drawer")).toBeHidden();
      }
    }
    await page.screenshot({
      path: `../work/appearance-${appearance}.png`,
      fullPage: true,
    });
    await navItem(page, "远端设备").click();
    await page
      .getByRole("button", { name: "停止实例", exact: true })
      .click();
    await expect(page.locator(".ant-modal-content")).toHaveCSS(
      "background-color",
      elevatedBg,
    );
    expect(
      await page.evaluate(() => (window as any).__state.account.assignments),
    ).toBe(1);
  });
}

test("topbar and homepage display active billing, burn rate, balance, days-hours endurance, idle dropdown, and omit CU budget", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.account = {
      logged_in: true,
      balance: 2207.42,
      rate: 1.96,
      assignments: 1,
      checked_at: Date.now() / 1000,
    };
  });

  const topbar = page.locator(".co-status-bar");
  await expect(topbar).toContainText("正在扣费");
  await expect(topbar).toContainText("1.96");
  await expect(topbar).toContainText("2207.42");
  await expect(topbar).toContainText("46 天 22 小时");

  const devicePage = page.locator(".co-device-page");
  await expect(devicePage).toContainText("正在扣费");
  await expect(devicePage).toContainText("1.96");
  await expect(devicePage).toContainText("2207.42");
  await expect(devicePage).toContainText("46 天 22 小时");
  await expect(page.getByText(/单次预算|单次 GPU 预算/)).toHaveCount(0);

  const idleSelect = antSelect(devicePage, "空闲自动释放时长");
  await expect(idleSelect).toBeVisible();
  await expect(idleSelect).toContainText("30 分钟（默认）");

  await idleSelect.click();
  const dropdown = page
    .locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)")
    .last();
  await expect(dropdown).toBeVisible();
  await expect(dropdown).toContainText("30 分钟（默认）");
  await expect(dropdown).toContainText("45 分钟");
  await expect(dropdown).toContainText("1 小时");
  await dropdown
    .locator(".ant-select-item-option", { hasText: "45 分钟" })
    .first()
    .click();

  await expect
    .poll(() =>
      page.evaluate(
        () =>
          (window as any).__calls
            .filter((c: any) => c.action === "settings.save")
            .at(-1)?.payload,
      ),
    )
    .toMatchObject({ idle_minutes: 45 });
  await expect(idleSelect).toContainText("45 分钟");

  await chooseAntOption(page, idleSelect, "1 小时");
  await expect
    .poll(() =>
      page.evaluate(
        () =>
          (window as any).__calls
            .filter((c: any) => c.action === "settings.save")
            .at(-1)?.payload,
      ),
    )
    .toMatchObject({ idle_minutes: 60 });
  await expect(idleSelect).toContainText("1 小时");

  await navItem(page, "设置").click();
  await expect(page.getByText(/单次预算|单次 GPU 预算/)).toHaveCount(0);
});

test("homepage renders ColabOne real-time resource monitor charts for GPU VRAM, RAM, Disk, and CPU", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    const now = Date.now() / 1000;
    s.runtime.resources = {
      gpu: {
        name: "NVIDIA A100-SXM4-40GB",
        total_mib: 40960,
        used_mib: 16384,
        util_percent: 68,
        temp_c: 64,
        power_w: 185,
        power_limit_w: 400,
      },
      memory: {
        total_bytes: 83.5 * 1024 ** 3,
        used_bytes: 29.2 * 1024 ** 3,
        available_bytes: 54.3 * 1024 ** 3,
        percent: 35.0,
      },
      disk: {
        total_bytes: 200 * 1024 ** 3,
        used_bytes: 56 * 1024 ** 3,
        free_bytes: 144 * 1024 ** 3,
        percent: 28.0,
        read_bps: 36 * 1024 ** 2,
        write_bps: 14 * 1024 ** 2,
      },
      cpu: {
        cores: 12,
        percent: 42.0,
      },
      history: [
        {
          t: now - 2,
          vram_pct: 38,
          gpu_util: 55,
          ram_pct: 34,
          cpu_pct: 36,
          disk_pct: 28,
          disk_read_bps: 20 * 1024 ** 2,
          disk_write_bps: 10 * 1024 ** 2,
        },
        {
          t: now - 1,
          vram_pct: 40,
          gpu_util: 68,
          ram_pct: 35,
          cpu_pct: 42,
          disk_pct: 28,
          disk_read_bps: 36 * 1024 ** 2,
          disk_write_bps: 14 * 1024 ** 2,
        },
      ],
    };
  });

  const monitor = page.locator(".co-monitor");
  await expect(monitor).toBeVisible();
  await expect(monitor).toContainText("GPU 显存");
  await expect(monitor).toContainText("系统内存");
  await expect(monitor).toContainText("远端磁盘");
  await expect(monitor).toContainText("处理器");
  await expect(monitor).toContainText("NVIDIA A100-SXM4-40GB");
  await expect(monitor).toContainText("35%");
  await expect(monitor).toContainText("36.0 MB/s");
  await expect(monitor).toContainText("12 vCPU");
  await expect(monitor.locator("svg.co-rm-svg")).toHaveCount(4);

  // Layout switcher is icon-only and toggling to rows renders all 4 charts stacked simultaneously
  const layoutSwitch = monitor.locator(".co-rm-layout-segmented");
  await expect(layoutSwitch).toBeVisible();
  const visibleToggleText = await layoutSwitch.evaluate((el) =>
    Array.from(el.querySelectorAll(".co-rm-seg-label"))
      .map((node) => {
        const clone = node.cloneNode(true) as HTMLElement;
        clone.querySelectorAll(".co-rm-sr-only").forEach((n) => n.remove());
        return (clone.textContent || "").trim();
      })
      .join(""),
  );
  expect(visibleToggleText).toBe("");

  await layoutSwitch.locator(".ant-segmented-item").nth(1).click();
  await expect(monitor.locator(".co-rm-rows")).toBeVisible();
  await expect(monitor.locator(".co-rm-row")).toHaveCount(4);
  await expect(monitor.locator(".co-rm-row svg.co-rm-svg")).toHaveCount(4);
  await expect(monitor.locator(".co-rm-rows-axis-ticks")).toContainText("60 秒前");
  await expect(monitor.locator(".co-rm-rows-axis-ticks")).toContainText("现在");

  const rowGeometry = await monitor.evaluate((el) => {
    const rows = Array.from(el.querySelectorAll(".co-rm-row")).map((r) =>
      r.getBoundingClientRect(),
    );
    const plots = Array.from(el.querySelectorAll(".co-rm-row .co-rm-row-plot")).map(
      (p) => p.getBoundingClientRect(),
    );
    const axis = el
      .querySelector(".co-rm-rows-axis-ticks")
      ?.getBoundingClientRect();
    return {
      monitorHeight: Math.round(el.getBoundingClientRect().height),
      rows: rows.map((r) => ({ top: r.top, bottom: r.bottom, width: r.width })),
      plots: plots.map((p) => ({
        left: p.left,
        right: p.right,
        width: p.width,
        height: p.height,
      })),
      axis: axis ? { left: axis.left, right: axis.right } : null,
    };
  });

  // Compact vertical footprint: all 4 stacked rows stay crisp without dominating the viewport
  expect(rowGeometry.monitorHeight).toBeLessThanOrEqual(480);
  for (const row of rowGeometry.rows) {
    expect(row.bottom - row.top).toBeLessThanOrEqual(100);
  }
  // All 4 rows stacked vertically, non-overlapping
  for (let i = 1; i < rowGeometry.rows.length; i++) {
    expect(rowGeometry.rows[i].top).toBeGreaterThanOrEqual(
      rowGeometry.rows[i - 1].bottom,
    );
  }
  // All 4 charts share exact left/right X alignment with the synchronized timeline axis
  const basePlot = rowGeometry.plots[0];
  expect(basePlot.width).toBeGreaterThan(400);
  for (const plot of rowGeometry.plots) {
    expect(Math.abs(plot.left - basePlot.left)).toBeLessThanOrEqual(1);
    expect(Math.abs(plot.right - basePlot.right)).toBeLessThanOrEqual(1);
  }
  expect(rowGeometry.axis).not.toBeNull();
  expect(Math.abs(rowGeometry.axis!.left - basePlot.left)).toBeLessThanOrEqual(
    2,
  );
  expect(
    Math.abs(rowGeometry.axis!.right - basePlot.right),
  ).toBeLessThanOrEqual(2);
});

test("resource monitor shows connecting state before kernel telemetry and live curves during deployment", async ({
  page,
}) => {
  await mock(page, false);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.setup.colab = true;
    s.settings.gpu = "T4";
    s.runtime = { state: "starting" };
    s.operation = { title: "部署远端管理服务", running: true };
  });

  const monitor = page.locator(".co-monitor");
  await expect(monitor).toHaveClass(/is-connecting/);
  await expect(monitor).toContainText("正在连接");
  await expect(monitor).not.toContainText("待机预览");
  await expect(monitor).not.toContainText("20 MB/s");
  await expect(monitor).toContainText("正在初始化 T4 加速器");

  await page.evaluate(() => {
    const s = (window as any).__state;
    const now = Date.now() / 1000;
    s.runtime = {
      id: "gpu-t4-boot",
      state: "starting",
      gpu: {
        name: "Tesla T4",
        total_mib: 15360,
        used_mib: 512,
        util_percent: 12,
        temp_c: 40,
      },
      resources: {
        gpu: {
          name: "Tesla T4",
          total_mib: 15360,
          used_mib: 512,
          util_percent: 12,
          temp_c: 40,
        },
        memory: {
          total_bytes: 16 * 1024 ** 3,
          used_bytes: 4 * 1024 ** 3,
          available_bytes: 12 * 1024 ** 3,
          percent: 25,
        },
        disk: {
          total_bytes: 100 * 1024 ** 3,
          used_bytes: 30 * 1024 ** 3,
          free_bytes: 70 * 1024 ** 3,
          percent: 30,
          read_bps: 4 * 1024 ** 2,
          write_bps: 2 * 1024 ** 2,
        },
        cpu: { cores: 4, percent: 48 },
        history: [
          {
            t: now - 1.5,
            vram_pct: 3.3,
            gpu_util: 12,
            ram_pct: 25,
            cpu_pct: 48,
            disk_pct: 30,
            disk_read_bps: 4 * 1024 ** 2,
            disk_write_bps: 2 * 1024 ** 2,
          },
        ],
      },
    };
  });

  await expect(monitor).not.toHaveClass(/is-connecting/);
  await expect(monitor).not.toHaveClass(/is-offline/);
  await expect(monitor).toContainText("部署中 · 实时采样");
  await expect(monitor).toContainText("Tesla T4");
  await expect(monitor).toContainText("4 vCPU");
  await expect(monitor).toContainText("48%");
});

test("simplified 2-tab model library exposes only 我的 and 社区 and displays concise status badges", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.loaded_model = "model-vram";
    s.models = [
      {
        id: "model-vram",
        name: "Qwen2.5 · 7B Instruct",
        description: "主力对话模型 · Q4_K_M",
        repo: "Qwen/Qwen2.5-7B-Instruct-GGUF",
        common: true,
        custom: false,
        size: 4_700_000_000,
        min_vram_mib: 6144,
        downloaded: true,
        loaded: true,
        files: [],
      },
      {
        id: "model-disk",
        name: "DeepSeek-R1 · 8B",
        description: "推理模型 · 已缓存远端磁盘",
        repo: "unsloth/DeepSeek-R1-Distill-Llama-8B-GGUF",
        common: true,
        custom: true,
        size: 5_200_000_000,
        min_vram_mib: 6144,
        downloaded: true,
        loaded: false,
        files: [],
      },
      {
        id: "model-cloud",
        name: "Gemma 3 · 4B",
        description: "轻量多用途模型",
        repo: "bartowski/gemma-3-4b-it-GGUF",
        common: true,
        custom: true,
        size: 2_600_000_000,
        min_vram_mib: 4096,
        downloaded: false,
        loaded: false,
        files: [],
      },
    ];
  });

  const drawer = await openApiModelDrawer(page);
  const tablist = drawer.locator(".co-model-tabs").getByRole("tablist");
  await expect(tablist.getByRole("tab")).toHaveCount(2);
  await expect(tablist.getByRole("tab", { name: /^我\s*的/ })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(
    tablist.getByRole("tab", { name: /^社\s*区$/ }),
  ).toBeVisible();
  for (const legacyTab of [
    "常用模型",
    "常用",
    "在线开源社区",
    "当前收藏",
    "我的模型",
    "我的收藏",
    "已下载",
    "画图 / 视频",
    "在线搜索",
  ]) {
    await expect(tablist.getByRole("tab", { name: legacyTab, exact: true })).toHaveCount(0);
  }

  await expect(
    drawer.locator(".co-model-card", { hasText: "Qwen2.5 · 7B Instruct" }),
  ).toContainText("使用中");
  await expect(
    drawer.locator(".co-model-card", { hasText: "DeepSeek-R1 · 8B" }),
  ).toContainText("已下载");
  await expect(
    drawer.locator(".co-model-card", { hasText: "Gemma 3 · 4B" }),
  ).toContainText("下载并装载");
  await page.waitForTimeout(350);
  await page.screenshot({
    path: fileURLToPath(
      new URL("../../work/model-drawer-mine.png", import.meta.url),
    ),
    fullPage: true,
  });

  await tablist.getByRole("tab", { name: /^社\s*区$/ }).click();
  await expect(
    tablist.getByRole("tab", { name: /^社\s*区$/ }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(drawer.locator(".co-hub-browser")).toBeVisible();
  await expect(drawer.locator(".co-hub-repo").first()).toBeVisible();
  await page.screenshot({
    path: fileURLToPath(
      new URL("../../work/model-drawer-community.png", import.meta.url),
    ),
    fullPage: true,
  });
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();

  // Also verify "去选择模型" shortcut from 远端设备 jumps to 对外 API with the drawer open.
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.loaded_model = undefined;
    for (const m of s.models) m.loaded = false;
  });
  await navItem(page, "远端设备").click();
  await page.getByRole("button", { name: /去选择模型/ }).click();
  await expect(
    page.getByRole("heading", { name: "对外 API", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".co-models-drawer")).toBeVisible();
});

test("fullscreen widescreen layout aligns navbar, status bar and cards across all 4 sections", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 1040 });
  await mock(page, true);
  await expect(
    page.getByRole("heading", { name: "远端设备", exact: true }),
  ).toBeVisible();

  const checkRails = async (selector: string) => {
    const rails = await page.evaluate((sel) => {
      const brand = document.querySelector(".co-brand")?.getBoundingClientRect();
      const navRightEl = document
        .querySelector(".co-nav-right")
        ?.getBoundingClientRect();
      const statusLeft = document
        .querySelector(".co-topbar-left")
        ?.getBoundingClientRect();
      const statusRight = document
        .querySelector(".co-topbar-right")
        ?.getBoundingClientRect();
      const main = document.querySelector(sel)?.getBoundingClientRect();
      return {
        navLeft: brand ? Math.round(brand.left) : -1,
        navRight: navRightEl ? Math.round(navRightEl.right) : -1,
        statusLeft: statusLeft ? Math.round(statusLeft.left) : -1,
        statusRight: statusRight ? Math.round(statusRight.right) : -1,
        mainLeft: main ? Math.round(main.left) : -1,
        mainRight: main ? Math.round(main.right) : -1,
        mainWidth: main ? Math.round(main.width) : 0,
        overflowX: document.documentElement.scrollWidth - window.innerWidth,
      };
    }, selector);
    expect(rails.overflowX).toBe(0);
    expect(rails.mainWidth).toBeGreaterThanOrEqual(1600);
    expect(Math.abs(rails.navLeft - rails.statusLeft)).toBeLessThanOrEqual(2);
    expect(Math.abs(rails.navLeft - rails.mainLeft)).toBeLessThanOrEqual(2);
    expect(Math.abs(rails.navRight - rails.statusRight)).toBeLessThanOrEqual(2);
    expect(Math.abs(rails.navRight - rails.mainRight)).toBeLessThanOrEqual(2);
  };

  // Device: wide hero row (GPU Control + Billing side by side) + 4-column ResourceMonitor
  await checkRails(".co-device-hero-grid");
  const deviceLayout = await page.evaluate(() => {
    const deviceCard = document
      .querySelector(".co-device-card")!
      .getBoundingClientRect();
    const billingCard = document
      .querySelector(".co-billing-card")!
      .getBoundingClientRect();
    const rmCards = Array.from(document.querySelectorAll(".co-rm-card")).map((el) =>
      Math.round(el.getBoundingClientRect().top),
    );
    return {
      heroSideBySide:
        Math.abs(deviceCard.top - billingCard.top) <= 2 &&
        billingCard.left > deviceCard.right,
      rmRowCount: new Set(rmCards).size,
      rmCardCount: rmCards.length,
    };
  });
  expect(deviceLayout).toEqual({
    heroSideBySide: true,
    rmRowCount: 1,
    rmCardCount: 4,
  });

  // API page: wide aligned rails + 2-column form inputs + equal-height cards aligned at top
  await navItem(page, "对外 API").click();
  await expect(
    page.getByRole("heading", { name: "对外 API", exact: true }),
  ).toBeVisible();
  await checkRails(".co-api-model-slot");
  const apiLayout = await page.evaluate(() => {
    const grid = document.querySelector(".co-api-grid")!;
    const left = document
      .querySelector(".co-api-connection")!
      .getBoundingClientRect();
    const right = document
      .querySelector(".co-api-examples")!
      .getBoundingClientRect();
    const domain = document.querySelector("#api-domain")!.getBoundingClientRect();
    const tunnel = document.querySelector("#api-tunnel")!.getBoundingClientRect();
    return {
      topAligned: Math.abs(left.top - right.top) <= 2,
      sideBySide: right.left > left.right,
      gridAlignItems: window.getComputedStyle(grid).alignItems,
      formSideBySide:
        Math.abs(domain.top - tunnel.top) <= 6 && tunnel.left > domain.right,
    };
  });
  expect(apiLayout).toEqual({
    topAligned: true,
    sideBySide: true,
    gridAlignItems: "stretch",
    formSideBySide: true,
  });

  // ComfyUI page: wide aligned rails + vertically centered pill tabs
  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();
  await checkRails(".co-comfy-engine-card");
  const comfyTabAlign = await page.evaluate(() => {
    return Array.from(document.querySelectorAll(".co-comfy-tabs .ant-tabs-tab")).map(
      (tab) => {
        const t = tab.getBoundingClientRect();
        const label = tab
          .querySelector(".co-comfy-tab-label")!
          .getBoundingClientRect();
        const icon = tab
          .querySelector(".co-comfy-tab-label svg")!
          .getBoundingClientRect();
        const mid = (t.top + t.bottom) / 2;
        return {
          labelDelta: Math.abs((label.top + label.bottom) / 2 - mid),
          iconDelta: Math.abs((icon.top + icon.bottom) / 2 - mid),
        };
      },
    );
  });
  expect(comfyTabAlign.length).toBe(3);
  for (const item of comfyTabAlign) {
    expect(item.labelDelta).toBeLessThanOrEqual(1);
    expect(item.iconDelta).toBeLessThanOrEqual(1);
  }

  // Settings page: centered native single-column compact grouped setting rows (macOS / ChatGPT style)
  await navItem(page, "设置").click();
  await expect(
    page.getByRole("heading", { name: "设置", exact: true }),
  ).toBeVisible();
  const settingsLayout = await page.evaluate(() => {
    const inner = document
      .querySelector(".co-settings-inner")!
      .getBoundingClientRect();
    const shell = document
      .querySelector(".co-settings-page")!
      .getBoundingClientRect();
    const lists = Array.from(
      document.querySelectorAll(".co-settings-list"),
    );
    const rowCounts = lists.map(
      (list) => list.querySelectorAll(":scope > .co-settings-row").length,
    );
    return {
      overflowX: document.documentElement.scrollWidth - window.innerWidth,
      innerWidth: Math.round(inner.width),
      centeredDelta: Math.abs(
        Math.round((inner.left + inner.right) / 2 - (shell.left + shell.right) / 2),
      ),
      listCount: lists.length,
      rowCounts,
    };
  });
  expect(settingsLayout).toEqual({
    overflowX: 0,
    innerWidth: 840,
    centeredDelta: 0,
    listCount: 9,
    rowCounts: [4, 8, 2, 5, 4, 1, 1, 3, 1],
  });

  // Verify segmented control icons & labels stay vertically centered inside their pills (Theme + Motion controls)
  const segAlign = await page.evaluate(() => {
    return Array.from(
      document.querySelectorAll(".co-appearance-section .ant-segmented-item"),
    ).map((item) => {
      const r = item.getBoundingClientRect();
      const inner = item.querySelector(".co-seg-item")!.getBoundingClientRect();
      const icon = item.querySelector(".co-seg-item svg")!.getBoundingClientRect();
      const mid = (r.top + r.bottom) / 2;
      return {
        innerDelta: Math.abs((inner.top + inner.bottom) / 2 - mid),
        iconDelta: Math.abs((icon.top + icon.bottom) / 2 - mid),
      };
    });
  });
  expect(segAlign.length).toBe(6);
  for (const item of segAlign) {
    expect(item.innerDelta).toBeLessThanOrEqual(1);
    expect(item.iconDelta).toBeLessThanOrEqual(1);
  }
});

test("theme toggle expands a ~1s circular arc reveal from the click point in both directions", async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await mock(page);
  await navItem(page, "设置").click();

  await page.evaluate(() => {
    const calls: Array<{
      clipPath: string[];
      duration: number;
      pseudoElement?: string;
      fill?: string;
    }> = [];
    (window as any).__themeAnimCalls = calls;
    const orig = document.documentElement.animate.bind(document.documentElement);
    document.documentElement.animate = ((
      keyframes: any,
      options?: any,
    ) => {
      const clipPath = Array.isArray(keyframes)
        ? keyframes
            .map((frame: any) => frame?.clipPath)
            .filter((v: unknown): v is string => typeof v === "string")
        : Array.isArray(keyframes?.clipPath)
          ? keyframes.clipPath
          : [];
      if (clipPath.length >= 2) {
        calls.push({
          clipPath,
          duration: Number(options?.duration ?? 0),
          pseudoElement: options?.pseudoElement,
          fill: options?.fill,
        });
      }
      return orig(keyframes, options);
    }) as typeof document.documentElement.animate;
  });

  // Light -> Dark from top-right toggle button
  const toDarkBtn = page.getByRole("button", { name: "切换到深色模式" });
  const darkBox = (await toDarkBtn.boundingBox())!;
  const clickX = Math.round(darkBox.x + darkBox.width / 2);
  const clickY = Math.round(darkBox.y + darkBox.height / 2);
  await page.mouse.click(clickX, clickY);

  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect
    .poll(() => page.evaluate(() => (window as any).__themeAnimCalls.length))
    .toBe(1);

  const darkAnim = await page.evaluate(() => (window as any).__themeAnimCalls[0]);
  expect(darkAnim.pseudoElement).toBe("::view-transition-new(root)");
  expect(darkAnim.duration).toBe(1000);
  expect(darkAnim.fill).toBe("both");
  const darkStartMatch = darkAnim.clipPath[0].match(
    /^circle\(0% at ([\d.]+)% ([\d.]+)%\)$/,
  );
  expect(darkStartMatch).not.toBeNull();
  const vp = page.viewportSize()!;
  expect(Number(darkStartMatch![1])).toBeCloseTo((clickX / vp.width) * 100, 1);
  expect(Number(darkStartMatch![2])).toBeCloseTo((clickY / vp.height) * 100, 1);
  const darkEnd = darkAnim.clipPath[darkAnim.clipPath.length - 1];
  const darkEndMatch = darkEnd.match(/^circle\(([\d.]+)% at 100% 0%\)$/);
  expect(Number(darkEndMatch?.[1] ?? 0)).toBeGreaterThan(100);

  // Dark -> Light immediately (proves clicks are not blocked mid-transition and
  // both directions expand outward into a clean top-right corner arc).
  const toLightBtn = page.getByRole("button", { name: "切换到浅色模式" });
  await toLightBtn.click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect
    .poll(() => page.evaluate(() => (window as any).__themeAnimCalls.length))
    .toBe(2);

  const lightAnim = await page.evaluate(() => (window as any).__themeAnimCalls[1]);
  expect(lightAnim.pseudoElement).toBe("::view-transition-new(root)");
  expect(lightAnim.duration).toBe(1000);
  expect(lightAnim.fill).toBe("both");
  expect(lightAnim.clipPath[0]).toMatch(/^circle\(0% at [\d.]+% [\d.]+%\)$/);
  const lightEndMatch = lightAnim.clipPath[lightAnim.clipPath.length - 1].match(
    /^circle\(([\d.]+)% at 100% 0%\)$/,
  );
  expect(Number(lightEndMatch?.[1] ?? 0)).toBeGreaterThan(100);

  // Dark -> System (when WebView2 PreferredColorScheme echoes dark into prefers-color-scheme
  // while the real OS theme reported by SystemAppearance is light) must STILL run the circular arc.
  await page.getByRole("button", { name: "切换到深色模式" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect
    .poll(() => page.evaluate(() => (window as any).__themeAnimCalls.length))
    .toBe(3);

  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.evaluate(() => {
    (window as any).__mockSystemAppearance = "light";
  });
  const choices = page.locator('.ant-segmented[aria-label="外观模式"]');
  await segmentedItem(choices, "跟随系统").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect
    .poll(() => page.evaluate(() => (window as any).__themeAnimCalls.length))
    .toBe(4);
  const sysAnim = await page.evaluate(() => (window as any).__themeAnimCalls[3]);
  expect(sysAnim.pseudoElement).toBe("::view-transition-new(root)");
  expect(sysAnim.duration).toBe(1000);
});

test("GPU-dependent pages show quick jump to 远端设备 only when GPU is not started", async ({
  page,
}) => {
  // 1) When GPU is stopped, 对外 API / 模型抽屉 / ComfyUI expose a quick jump to 远端设备.
  await mock(page, false);

  await navItem(page, "对外 API").click();
  const apiJump = page.getByRole("button", { name: "去启动 GPU" });
  await expect(apiJump).toBeVisible();
  await apiJump.click();
  await expect(
    page.getByRole("heading", { name: "远端设备", exact: true }),
  ).toBeVisible();

  // From 模型抽屉 inside 对外 API: closes drawer and jumps to 远端设备.
  const drawer = await openApiModelDrawer(page);
  const drawerJump = drawer.getByRole("button", { name: "去启动 GPU" });
  await expect(drawerJump).toBeVisible();
  await drawerJump.click();
  await expect(drawer).toBeHidden();
  await expect(
    page.getByRole("heading", { name: "远端设备", exact: true }),
  ).toBeVisible();

  // From ComfyUI engine header & 原生画布 tab.
  await navItem(page, "ComfyUI").click();
  const comfyJump = page.getByRole("button", { name: "去启动 GPU" });
  await expect(comfyJump).toBeVisible();
  await comfyJump.click();
  await expect(
    page.getByRole("heading", { name: "远端设备", exact: true }),
  ).toBeVisible();

  await navItem(page, "ComfyUI").click();
  await page.getByRole("tab", { name: "原生画布" }).click();
  const canvasJump = page.getByRole("button", { name: "前往启动 GPU" });
  await expect(canvasJump).toBeVisible();
  await canvasJump.click();
  await expect(
    page.getByRole("heading", { name: "远端设备", exact: true }),
  ).toBeVisible();

  // Clicking quick jumps must never allocate a GPU automatically.
  expect(await page.evaluate(() => (window as any).__calls)).toEqual([]);

  // 2) Once GPU is ready, none of those GPU-dependent pages show the jump entry.
  await mock(page, true);

  await navItem(page, "对外 API").click();
  await expect(
    page.getByRole("button", { name: /去启动 GPU|前往启动 GPU|查看 GPU 启动进度/ }),
  ).toHaveCount(0);

  const readyDrawer = await openApiModelDrawer(page);
  await expect(
    readyDrawer.getByRole("button", {
      name: /去启动 GPU|前往启动 GPU|查看 GPU 启动进度/,
    }),
  ).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(readyDrawer).toBeHidden();

  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("button", { name: /去启动 GPU|前往启动 GPU|查看 GPU 启动进度/ }),
  ).toHaveCount(0);
  await page.getByRole("tab", { name: "原生画布" }).click();
  await expect(
    page.getByRole("button", { name: /去启动 GPU|前往启动 GPU|查看 GPU 启动进度/ }),
  ).toHaveCount(0);
});

test("switching or re-clicking top navbar tabs smoothly scrolls workspace content back to the top", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1024, height: 640 });
  await mock(page, true);
  await expect(
    page.getByRole("heading", { name: "远端设备", exact: true }),
  ).toBeVisible();

  const scrollDown = async (target: number) =>
    page.evaluate((top) => {
      const el = document.querySelector(".co-content") as HTMLElement;
      el.scrollTop = top;
      return {
        scrollTop: el.scrollTop,
        maxScroll: el.scrollHeight - el.clientHeight,
      };
    }, target);

  const readScrollTop = () =>
    page.evaluate(() => {
      const el = document.querySelector(".co-content") as HTMLElement;
      return el.scrollTop;
    });

  // 1) Scroll down on 远端设备, then switch to 对外 API and verify smooth multi-step glide to 0.
  const deviceScroll = await scrollDown(500);
  expect(deviceScroll.scrollTop).toBeGreaterThan(200);

  await page.evaluate(() => {
    const el = document.querySelector(".co-content") as HTMLElement;
    const history: number[] = [];
    (window as any).__scrollHistory = history;
    el.addEventListener("scroll", () => {
      history.push(Math.round(el.scrollTop));
    });
  });

  await navItem(page, "对外 API").click();
  await expect(
    page.getByRole("heading", { name: "对外 API", exact: true }),
  ).toBeVisible();
  await expect.poll(readScrollTop).toBe(0);
  // Wait for the browser's final async `scroll` event at scrollTop=0 to flush
  // (the animation sets scrollTop=0 inside rAF before the final scroll event fires).
  await expect
    .poll(() =>
      page.evaluate(() => {
        const h = (window as any).__scrollHistory as number[];
        return h.length ? h[h.length - 1] : -1;
      }),
    )
    .toBe(0);

  const apiHistory: number[] = await page.evaluate(
    () => (window as any).__scrollHistory,
  );
  // Smooth scroll emits intermediate scroll positions between the starting offset and 0.
  expect(apiHistory.some((y) => y > 0 && y < deviceScroll.scrollTop)).toBe(true);
  expect(apiHistory[apiHistory.length - 1]).toBe(0);

  // 2) Scroll down on 对外 API, then switch to ComfyUI and 设置; each returns to top.
  expect((await scrollDown(500)).scrollTop).toBeGreaterThan(150);
  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();
  await expect.poll(readScrollTop).toBe(0);

  expect((await scrollDown(500)).scrollTop).toBeGreaterThan(150);
  await navItem(page, "设置").click();
  await expect(
    page.getByRole("heading", { name: "设置", exact: true }),
  ).toBeVisible();
  await expect.poll(readScrollTop).toBe(0);

  // 3) Re-clicking the already-active tab scrolls smoothly back to the top.
  expect((await scrollDown(500)).scrollTop).toBeGreaterThan(200);
  await navItem(page, "设置").click();
  await expect.poll(readScrollTop).toBe(0);

  // 4) Keyboard tab shortcut (Alt+1) while scrolled down also returns to the top.
  expect((await scrollDown(500)).scrollTop).toBeGreaterThan(200);
  await page.keyboard.press("Alt+1");
  await expect(
    page.getByRole("heading", { name: "远端设备", exact: true }),
  ).toBeVisible();
  await expect.poll(readScrollTop).toBe(0);

  // 5) With in-app motion set to "system" and prefers-reduced-motion: reduce, tab switch resets immediately to top.
  await navItem(page, "设置").click();
  await expect(
    page.getByRole("heading", { name: "设置", exact: true }),
  ).toBeVisible();
  await page
    .getByTestId("settings-motion-segmented")
    .getByText("跟随系统", { exact: true })
    .click();
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect((await scrollDown(500)).scrollTop).toBeGreaterThan(200);
  await navItem(page, "对外 API").click();
  await expect(
    page.getByRole("heading", { name: "对外 API", exact: true }),
  ).toBeVisible();
  expect(await readScrollTop()).toBe(0);
});

test("resource monitor selector supports remote read-only GPU observation, switching, and pause/resume", async ({
  page,
}) => {
  await mock(page, false);

  await page.evaluate(() => {
    const s = (window as any).__state;
    const now = Date.now() / 1000;
    const remoteG4Runtime = {
      id: "gpu-g4-s-asso1c1-38s27c46byhtt",
      state: "ready",
      location: { country: "IN", country_name: "印度", region: "孟买" },
      gpu: {
        name: "NVIDIA RTX PRO 6000 Blackwell Server Edition",
        total_mib: 98304,
        used_mib: 24576,
        util_percent: 62,
        temp_c: 59,
        power_w: 185,
        power_limit_w: 300,
      },
      resources: {
        gpu: {
          name: "NVIDIA RTX PRO 6000 Blackwell Server Edition",
          total_mib: 98304,
          used_mib: 24576,
          util_percent: 62,
          temp_c: 59,
          power_w: 185,
          power_limit_w: 300,
        },
        memory: {
          total_bytes: 64 * 1024 ** 3,
          used_bytes: 20 * 1024 ** 3,
          available_bytes: 44 * 1024 ** 3,
          percent: 31.2,
        },
        disk: {
          total_bytes: 200 * 1024 ** 3,
          used_bytes: 48 * 1024 ** 3,
          free_bytes: 152 * 1024 ** 3,
          percent: 24.0,
          read_bps: 18 * 1024 ** 2,
          write_bps: 6 * 1024 ** 2,
        },
        cpu: { cores: 12, percent: 28.5 },
        history: [
          {
            t: now - 2,
            vram_pct: 24.5,
            gpu_util: 55,
            ram_pct: 30.0,
            cpu_pct: 25.0,
            disk_pct: 24.0,
          },
          {
            t: now - 1,
            vram_pct: 25.0,
            gpu_util: 62,
            ram_pct: 31.2,
            cpu_pct: 28.5,
            disk_pct: 24.0,
          },
        ],
      },
    };
    const localT4Runtime = {
      id: "gpu-t4-s-usw1b1-local001",
      state: "ready",
      location: { country: "US", country_name: "美国", region: "俄勒冈" },
      gpu: {
        name: "Tesla T4",
        total_mib: 15360,
        used_mib: 3840,
        util_percent: 18,
        temp_c: 46,
      },
      resources: {
        gpu: {
          name: "Tesla T4",
          total_mib: 15360,
          used_mib: 3840,
          util_percent: 18,
          temp_c: 46,
        },
        memory: {
          total_bytes: 16 * 1024 ** 3,
          used_bytes: 4 * 1024 ** 3,
          available_bytes: 12 * 1024 ** 3,
          percent: 25.0,
        },
        disk: {
          total_bytes: 112 * 1024 ** 3,
          used_bytes: 20 * 1024 ** 3,
          free_bytes: 92 * 1024 ** 3,
          percent: 17.9,
        },
        cpu: { cores: 4, percent: 12.0 },
        history: [
          {
            t: now - 1,
            vram_pct: 25.0,
            gpu_util: 18,
            ram_pct: 25.0,
            cpu_pct: 12.0,
            disk_pct: 17.9,
          },
        ],
      },
    };
    (window as any).__remoteG4Runtime = remoteG4Runtime;
    (window as any).__localT4Runtime = localT4Runtime;

    // 1) Local stopped, remote G4 running -> monitor defaults to remote G4
    s.setup.colab = true;
    s.runtime = { state: "stopped" };
    s.account = {
      logged_in: true,
      balance: 2116.33,
      rate: 10.05,
      assignments: 1,
      checked_at: now,
      instances: [
        {
          id: remoteG4Runtime.id,
          managed: false,
          active: false,
          accelerator: "G4",
          variant: "GPU",
          shape: "STANDARD",
          location: remoteG4Runtime.location,
        },
      ],
    };
    s.monitor = {
      mode: "auto",
      endpoint: remoteG4Runtime.id,
      managed: false,
      source: "remote_readonly",
      paused: false,
      error: "",
      runtime: remoteG4Runtime,
      loaded_model_name: "",
      drive_connected: false,
      drive_free_bytes: null,
      options: [
        {
          id: remoteG4Runtime.id,
          managed: false,
          active: false,
          accelerator: "G4",
          variant: "GPU",
          shape: "STANDARD",
          location: remoteG4Runtime.location,
          gpu_name: "NVIDIA RTX PRO 6000",
          loaded_model: "",
          source: "remote_readonly",
          state: "ready",
        },
      ],
    };

    const origCall = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.Command") {
        const req = args[0] || {};
        if (req.action === "monitor.pause") {
          (window as any).__calls.push(req);
          s.monitor = { ...s.monitor, paused: Boolean(req.payload?.paused) };
          return JSON.stringify({ ok: true, paused: s.monitor.paused });
        }
        if (req.action === "monitor.select") {
          (window as any).__calls.push(req);
          const ep = String(req.payload?.endpoint || "");
          const isLocal = ep === localT4Runtime.id;
          s.monitor = {
            ...s.monitor,
            mode: isLocal ? "auto" : "manual",
            endpoint: ep,
            managed: isLocal,
            source: isLocal ? "local" : "remote_readonly",
            paused: false,
            runtime: isLocal ? localT4Runtime : remoteG4Runtime,
          };
          return JSON.stringify({ ok: true, endpoint: ep });
        }
      }
      return origCall(method, ...args);
    };
  });

  const monitor = page.locator(".co-monitor");
  await expect(monitor).toContainText("远端只读 · 实时采样");
  await expect(monitor).toContainText("NVIDIA RTX PRO 6000");
  await expect(monitor).not.toContainText("待机预览");
  await expect(monitor.locator(".co-rm-instance-select")).toBeVisible();

  // Pause & resume external observation
  const pauseBtn = monitor.locator(".co-rm-pause-btn");
  await expect(pauseBtn).toContainText("暂停观测");
  await pauseBtn.click();
  await expect(monitor).toContainText("远端只读 · 已暂停");
  await expect(pauseBtn).toContainText("恢复观测");
  await pauseBtn.click();
  await expect(monitor).toContainText("远端只读 · 实时采样");

  // Switch to 4-row stacked layout and confirm compact vertical height, balanced header spacing, and live right-side percentages
  await monitor.locator(".co-rm-layout-segmented .ant-segmented-item").nth(1).click();
  await expect(monitor.locator(".co-rm-rows")).toBeVisible();
  const scaleCaps = await monitor.locator(".co-rm-row .co-rm-scale-cap").allTextContents();
  expect(scaleCaps.map((t) => t.trim())).toEqual([
    "25.0%",
    "31.2%",
    "24.0%",
    "28.5%",
  ]);
  const measureHeader = async () =>
    monitor.evaluate((el) => {
      const head = el.querySelector(".ant-card-head")!.getBoundingClientRect();
      const primary = el
        .querySelector(".co-rm-heading-primary")!
        .getBoundingClientRect();
      const pills = el.querySelector(".co-rm-hw-pills")!.getBoundingClientRect();
      const extra = el.querySelector(".ant-card-extra")!.getBoundingClientRect();
      const contentTop = Math.min(primary.top, pills.top);
      const contentBottom = Math.max(primary.bottom, pills.bottom);
      return {
        height: Math.round(el.getBoundingClientRect().height),
        topGap: Math.round(contentTop - head.top),
        bottomGap: Math.round(head.bottom - contentBottom),
        extraHeight: Math.round(extra.height),
        wrapped: pills.top >= primary.bottom,
        betweenGap: Math.round(pills.top - primary.bottom),
      };
    });

  const wideMetrics = await measureHeader();
  expect(wideMetrics.height).toBeLessThanOrEqual(480);
  expect(wideMetrics.topGap).toBeGreaterThanOrEqual(8);
  expect(wideMetrics.bottomGap).toBeGreaterThanOrEqual(8);
  expect(Math.abs(wideMetrics.topGap - wideMetrics.bottomGap)).toBeLessThanOrEqual(3);

  // Also verify balanced vertical spacing when long GPU pills wrap onto a second header line (~1024px)
  await page.setViewportSize({ width: 1024, height: 850 });
  const wrappedMetrics = await measureHeader();
  expect(wrappedMetrics.wrapped).toBe(true);
  expect(wrappedMetrics.height).toBeLessThanOrEqual(480);
  expect(wrappedMetrics.topGap).toBeGreaterThanOrEqual(8);
  expect(wrappedMetrics.bottomGap).toBeGreaterThanOrEqual(8);
  expect(wrappedMetrics.betweenGap).toBeGreaterThanOrEqual(6);
  expect(
    Math.abs(wrappedMetrics.topGap - wrappedMetrics.bottomGap),
  ).toBeLessThanOrEqual(3);
  await page.setViewportSize({ width: 1280, height: 850 });

  // 2) Both local T4 and remote G4 running -> monitor defaults to local T4; dropdown switches to G4
  await page.evaluate(() => {
    const s = (window as any).__state;
    const localRt = (window as any).__localT4Runtime;
    const remoteRt = (window as any).__remoteG4Runtime;
    s.runtime = localRt;
    s.active_endpoint = localRt.id;
    s.account.assignments = 2;
    s.account.instances = [
      {
        id: localRt.id,
        managed: true,
        active: true,
        accelerator: "T4",
        variant: "GPU",
        shape: "HIGH_RAM",
        location: localRt.location,
        state: "ready",
        gpu_name: "Tesla T4",
      },
      {
        id: remoteRt.id,
        managed: false,
        active: false,
        accelerator: "G4",
        variant: "GPU",
        shape: "STANDARD",
        location: remoteRt.location,
      },
    ];
    s.monitor = {
      mode: "auto",
      endpoint: localRt.id,
      managed: true,
      source: "local",
      paused: false,
      error: "",
      runtime: localRt,
      loaded_model_name: "",
      drive_connected: false,
      drive_free_bytes: null,
      options: [
        {
          id: localRt.id,
          managed: true,
          active: true,
          accelerator: "T4",
          variant: "GPU",
          shape: "HIGH_RAM",
          location: localRt.location,
          gpu_name: "Tesla T4",
          loaded_model: "",
          source: "local",
          state: "ready",
        },
        {
          id: remoteRt.id,
          managed: false,
          active: false,
          accelerator: "G4",
          variant: "GPU",
          shape: "STANDARD",
          location: remoteRt.location,
          gpu_name: "NVIDIA RTX PRO 6000",
          loaded_model: "",
          source: "remote_readonly",
          state: "ready",
        },
      ],
    };
  });

  await expect(monitor).toContainText("实时 60s 采样");
  await expect(monitor).toContainText("Tesla T4");
  await expect(pauseBtn).toBeHidden();

  // Switch via monitor dropdown to remote G4 without altering local active runtime
  await monitor.locator(".co-rm-instance-select").click();
  await page
    .locator(".ant-select-dropdown .ant-select-item-option")
    .filter({ hasText: "gpu-g4-s-asso1c1-38s27c46byhtt" })
    .click();

  await expect(monitor).toContainText("远端只读 · 实时采样");
  await expect(monitor).toContainText("NVIDIA RTX PRO 6000");
  await expect(page.locator(".co-device-card")).toContainText("Tesla T4");

  const calls: any[] = await page.evaluate(() => (window as any).__calls);
  expect(
    calls.some(
      (c) =>
        c.action === "monitor.select" &&
        c.payload?.endpoint === "gpu-g4-s-asso1c1-38s27c46byhtt",
    ),
  ).toBe(true);
  expect(calls.some((c) => c.action === "monitor.pause")).toBe(true);
});

test("model drawer supports GPU VRAM filtering, curated version cards, modality/family chips, ComfyUI-only guard, and parameter presets", async ({
  page,
}) => {
  await mock(page, false);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.settings.gpu = "T4";
    s.models[0].common = false;
    s.common_repos = [
      {
        repo: "huihui-ai/Huihui-Qwen3.8-27B-GGUF",
        name: "Huihui-Qwen3.8-27B-GGUF",
        note: "默认模型",
      },
    ];
    const original = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, request: any) => {
      if (request?.action === "hub.search") {
        (window as any).__calls.push(request);
        const mod = request.payload?.modality || "text";
        if (mod === "video") {
          return JSON.stringify({
            models: [
              {
                repo: "city96/Wan2.1-T2V-14B-gguf",
                downloads: 42000,
                likes: 980,
                gated: false,
                modality: "video",
                comfy_only: true,
                family: "Wan",
                params: "14B",
              },
            ],
            next_cursor: "",
          });
        }
        return JSON.stringify({
          models: [
            {
              repo: "unsloth/Qwen3-32B-GGUF",
              downloads: 88000,
              likes: 1500,
              gated: false,
              modality: "text",
              comfy_only: false,
              family: "Qwen",
              params: "32B",
            },
          ],
          next_cursor: "",
        });
      }
      if (request?.action === "hub.files") {
        (window as any).__calls.push(request);
        if (request.payload?.repo === "city96/Wan2.1-T2V-14B-gguf") {
          return JSON.stringify({
            revision: "c".repeat(40),
            modality: "video",
            comfy_only: true,
            files: [
              {
                filename: "wan2.1-t2v-14b-Q4_K_M.gguf",
                size: 11 * 1024 ** 3,
                shards: 1,
                quantization: "Q4_K_M",
                supported: true,
                reason: "",
              },
            ],
          });
        }
        return JSON.stringify({
          revision: "b".repeat(40),
          modality: "text",
          comfy_only: false,
          files: [
            {
              filename: "Model-IQ2_XXS.gguf",
              size: 10 * 1024 ** 3,
              shards: 1,
              quantization: "IQ2_XXS",
              supported: true,
              reason: "",
            },
            {
              filename: "Model-Q3_K_M.gguf",
              size: 15 * 1024 ** 3,
              shards: 1,
              quantization: "Q3_K_M",
              supported: true,
              reason: "",
            },
            {
              filename: "Model-UD-Q4_K_XL-00001-of-00002.gguf",
              size: 20 * 1024 ** 3,
              shards: 2,
              quantization: "UD-Q4_K_XL",
              supported: true,
              reason: "",
            },
            {
              filename: "Model-Q5_K_M.gguf",
              size: 24 * 1024 ** 3,
              shards: 1,
              quantization: "Q5_K_M",
              supported: true,
              reason: "",
            },
            {
              filename: "Model-Q8_0.gguf",
              size: 34 * 1024 ** 3,
              shards: 1,
              quantization: "Q8_0",
              supported: true,
              reason: "",
            },
            {
              filename: "Model-BF16.gguf",
              size: 62 * 1024 ** 3,
              shards: 2,
              quantization: "BF16",
              supported: true,
              reason: "",
            },
            {
              filename: "Model-F32-Huge.gguf",
              size: 108 * 1024 ** 3,
              shards: 4,
              quantization: "F32",
              supported: true,
              reason: "",
            },
          ],
        });
      }
      return original(method, request);
    };
  });

  const drawer = await openApiModelDrawer(page);
  const firstRepo = drawer.locator(".co-common-repo-row").first();
  await firstRepo.getByRole("button", { name: "选择版本" }).click();

  // On default T4 (16 GB): IQ2_XXS fits comfortably while Q4_K_XL / Q8_0 / BF16 overflow & disabled
  const radioGroup = firstRepo.getByRole("radiogroup", { name: "选择量化版本" });
  await expect(radioGroup).toBeVisible();
  // Curated view initially shows <= 4 cards and offers expand all
  expect(await radioGroup.getByRole("radio").count()).toBeLessThanOrEqual(4);
  await expect(
    firstRepo.getByRole("button", { name: /展开全部 7 个版本/ }),
  ).toBeVisible();
  // Offline browsing hides load-time runtime parameters
  await expect(firstRepo.getByText(/装载档位/)).toHaveCount(0);

  // Switch GPU target dropdown to G4 · 96 GB -> UD-Q4_K_XL becomes recommended & Q8_0 / BF16 unlock while 108 GiB F32 stays disabled
  await chooseAntOption(page, antSelect(drawer, "按 GPU 显存筛选"), "G4 · 96 GB");
  await expect(
    radioGroup.getByRole("radio", { name: /UD-Q4_K_XL/ }),
  ).toHaveAttribute("aria-checked", "true");
  await expect(
    radioGroup.getByRole("radio", { name: /UD-Q4_K_XL/ }),
  ).toContainText("推荐");
  await expect(
    radioGroup.getByRole("radio", { name: /UD-Q4_K_XL/ }),
  ).toContainText("适配 G4 96G");

  // Expand all 7 versions and verify 108 GiB F32 shows gray hybrid badge yet remains selectable
  await firstRepo.getByRole("button", { name: /展开全部 7 个版本/ }).click();
  await expect(radioGroup.getByRole("radio")).toHaveCount(7);
  const hugeRadio = radioGroup.getByRole("radio", {
    name: /Model-F32-Huge\.gguf/,
  });
  await expect(hugeRadio).toBeEnabled();
  await expect(hugeRadio).toContainText("混合装载 · 显存+内存");
  await hugeRadio.click();
  await expect(hugeRadio).toHaveAttribute("aria-checked", "true");
  await expect(firstRepo.locator(".co-vp-live-warn")).toContainText(
    "--fit on",
  );

  // Capture visual screenshot of redesigned beginner-friendly version picker in "我的"
  await page.screenshot({
    path: fileURLToPath(
      new URL("../../work/model-drawer-versions-g4.png", import.meta.url),
    ),
    fullPage: true,
  });

  // Switch to "社区" and verify family + modality chips and ComfyUI-only guard
  await drawer.getByRole("tab", { name: /^社\s*区$/ }).click();
  const familyGroup = drawer.getByRole("group", { name: "热门模型系列" });
  await familyGroup.getByRole("button", { name: "千问 Qwen" }).click();
  await expect(drawer.locator(".co-hub-repo").first()).toContainText(
    "适配 G4 96G",
  );
  await expect(drawer.locator(".co-hub-repo").first()).toContainText("32B");

  const modalityGroup = drawer.getByRole("group", { name: "模型类型筛选" });
  await modalityGroup.getByRole("button", { name: /视频生成/ }).click();
  await expect(drawer.locator(".co-comfy-modality-banner")).toContainText(
    "ComfyUI 专用",
  );
  // Popular video families including MiniMax H3 are exposed as quick filter chips
  for (const label of [
    "MiniMax H3",
    "Wan 万相",
    "LTX-Video",
    "混元视频",
    "SeedVR2",
    "SkyReels",
    "SCAIL",
  ]) {
    await expect(familyGroup.getByRole("button", { name: label })).toBeVisible();
  }
  await familyGroup.getByRole("button", { name: "MiniMax H3" }).click();
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const calls = (window as any).__calls as any[];
        return [...calls].reverse().find((c) => c.action === "hub.search")
          ?.payload;
      }),
    )
    .toMatchObject({
      modality: "video",
      family: "MiniMax-H3",
    });
  await familyGroup.getByRole("button", { name: "全部" }).click();
  const videoCard = drawer.locator(".co-hub-repo", {
    hasText: "Wan2.1-T2V-14B-gguf",
  });
  await expect(videoCard).toBeVisible();
  await expect(videoCard).toContainText("ComfyUI 专用");
  await expect(videoCard.getByRole("button", { name: /加入我的/ })).toHaveCount(
    0,
  );
  await videoCard.getByRole("button", { name: "查看显存" }).click();
  await expect(
    videoCard.getByRole("button", { name: /下载并装载|加入我的/ }),
  ).toHaveCount(0);
  await videoCard.getByRole("button", { name: /前往 ComfyUI 工作区/ }).click();
  await expect(drawer).toBeHidden();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();

  // Verify final-stage runtime parameter presets & oversized hybrid model loadability when GPU is ready
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.state = "ready";
    s.runtime.protocol = 7;
    s.runtime.gpu = {
      name: "NVIDIA RTX PRO 6000",
      total_mib: 98304,
      used_mib: 1024,
    };
    s.runtime.resources = {
      memory: {
        total_bytes: 170 * 1024 ** 3,
        used_bytes: 16 * 1024 ** 3,
      },
    };
    s.models[0].common = true;
    s.models[0].downloaded = true;
    s.models.push({
      id: "moe-111g",
      name: "Qwen3.8-Flash-Next · Q4",
      description: "111 GiB MoE hybrid model",
      size: 111 * 1024 ** 3,
      min_vram_mib: 0,
      context_length: 8192,
      temperature: 0.7,
      common: true,
      downloaded: true,
      loaded: false,
      custom: true,
    });
  });
  const readyDrawer = await openApiModelDrawer(page);
  const hybridCard = readyDrawer.locator(".co-model-card", {
    hasText: "Qwen3.8-Flash-Next · Q4",
  });
  await expect(hybridCard).toContainText("混合装载 · 显存+内存");
  await expect(hybridCard.locator(".co-model-vram-warning")).toContainText(
    "--fit on",
  );
  await expect(hybridCard.getByRole("button", { name: "装载" })).toBeEnabled();

  const savedCard = readyDrawer.locator(".co-model-card", {
    hasText: "Qwen2.5 · 0.5B",
  });
  await savedCard.getByRole("button", { name: /^参\s*数$/ }).click();
  const presetGroup = savedCard.getByRole("group", { name: "快捷参数档位" });
  await expect(presetGroup).toBeVisible();
  await presetGroup.getByRole("button", { name: /精准编程/ }).click();
  await expect(savedCard.locator(".co-param-effect-box")).toContainText(
    "16K 上下文",
  );
  await expect(savedCard.locator(".co-param-effect-box")).toContainText("严谨");
  await savedCard.getByRole("button", { name: "装载显存" }).click();
  const loadCall = await page.evaluate(() =>
    (window as any).__calls.find((c: any) => c.action === "model.load"),
  );
  expect(loadCall?.payload).toEqual({
    id: "qwen",
    context_length: 16384,
    temperature: 0.2,
    engine: "auto",
    speculative_mode: "auto",
    kv_cache_mode: "auto",
    parallel_slots: 0,
  });
});

test("multi-language switcher renders ready-made SVG flags and translates all 6 locales cleanly", async ({
  page,
}) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));

  await mock(page, true);

  // Verify topbar flag button renders a real loaded SVG image
  const trigger = page.getByTestId("topbar-locale-trigger");
  await expect(trigger).toBeVisible();
  const triggerImg = trigger.locator("img.co-locale-flag");
  await expect(triggerImg).toBeVisible();
  const triggerLoaded = await triggerImg.evaluate(
    (img: HTMLImageElement) => img.complete && img.naturalWidth > 0,
  );
  expect(triggerLoaded).toBe(true);

  const expectations = [
    {
      code: "en-US",
      deviceNav: "Devices",
      monitorTitle: "Live Hardware Monitor",
      apiHeading: "Public API",
      comfyHeading: "ComfyUI Workflow Engine",
      settingsTitle: "Settings",
      logsTitle: "Logs",
    },
    {
      code: "zh-TW",
      deviceNav: "遠端裝置",
      monitorTitle: "即時硬體監控",
      apiHeading: "對外 API",
      comfyHeading: "ComfyUI 工作流程引擎",
      settingsTitle: "設定",
      logsTitle: "執行日誌",
    },
    {
      code: "zh-HK",
      deviceNav: "遠端裝置",
      monitorTitle: "即時硬件監控",
      apiHeading: "對外 API",
      comfyHeading: "ComfyUI 工作流引擎",
      settingsTitle: "設定",
      logsTitle: "執行日誌",
    },
    {
      code: "ja-JP",
      deviceNav: "リモートデバイス",
      monitorTitle: "リアルタイムハードウェア監視",
      apiHeading: "外部 API",
      comfyHeading: "ComfyUI ワークフローエンジン",
      settingsTitle: "設定",
      logsTitle: "実行ログ",
    },
    {
      code: "ko-KR",
      deviceNav: "원격 기기",
      monitorTitle: "실시간 하드웨어 모니터",
      apiHeading: "외부 API",
      comfyHeading: "ComfyUI 워크플로 엔진",
      settingsTitle: "설정",
      logsTitle: "실행 로그",
    },
    {
      code: "zh-CN",
      deviceNav: "远端设备",
      monitorTitle: "实时硬件监控",
      apiHeading: "对外 API",
      comfyHeading: "ComfyUI 工作流引擎",
      settingsTitle: "设置",
      logsTitle: "运行日志",
    },
  ] as const;

  for (const spec of expectations) {
    await trigger.click();
    const menuItems = page.locator(".co-locale-menu-item");
    await expect(menuItems).toHaveCount(6);
    const targetItem = page.locator(
      `.co-locale-menu-item[data-locale="${spec.code}"]`,
    );
    const flagOk = await targetItem
      .locator("img.co-locale-flag")
      .evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0);
    expect(flagOk).toBe(true);
    await targetItem.click();

    await expect(page.locator("html")).toHaveAttribute("lang", spec.code);
    await expect(
      page.locator(".co-nav-pill-item").first(),
    ).toContainText(spec.deviceNav);
    await expect(page.locator(".co-monitor")).toContainText(spec.monitorTitle);

    // Check zero horizontal overflow on Device page
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow).toBeLessThanOrEqual(2);

    // Check API page & Model Drawer
    await page.locator(".co-nav-pill-item").nth(1).click();
    await expect(page.locator(".co-api-header-title h1")).toHaveText(
      spec.apiHeading,
    );

    // Check ComfyUI page
    await page.locator(".co-nav-pill-item").nth(2).click();
    await expect(page.locator(".co-comfy-engine-title-row h2")).toHaveText(
      spec.comfyHeading,
    );

    // Check Settings page & 6-flag radio grid
    await page.locator(".co-nav-pill-item").nth(3).click();
    await expect(page.locator(".co-page-title")).toHaveText(spec.settingsTitle);
    const settingsGrid = page.getByTestId("settings-locale-grid");
    await expect(settingsGrid.locator("button.co-locale-card-btn")).toHaveCount(
      6,
    );
    await expect(
      settingsGrid.locator(`button[data-locale="${spec.code}"]`),
    ).toHaveAttribute("aria-checked", "true");

    // Return to Device page for next locale
    await page.locator(".co-nav-pill-item").nth(0).click();
  }

  // Open inline logs drawer and confirm localized panel + native sync calls
  await page.locator(".co-logs-trigger").click();
  await expect(page.locator("#activity-panel")).toHaveAttribute(
    "aria-label",
    "运行日志",
  );
  await expect(page.locator("#activity-panel .co-eyebrow")).toHaveText(
    "当前状态",
  );

  const nativeLocales: string[] = await page.evaluate(
    () => (window as any).__nativeLocales,
  );
  expect(nativeLocales).toContain("en-US");
  expect(nativeLocales).toContain("zh-TW");
  expect(nativeLocales).toContain("zh-HK");
  expect(nativeLocales).toContain("ja-JP");
  expect(nativeLocales).toContain("ko-KR");
  expect(pageErrors).toEqual([]);
});

test("auto-detects system language by default and prioritizes manual override across reloads", async ({
  browser,
}) => {
  const cases = [
    { browserLocale: "en-US", expected: "en-US", navText: "Devices" },
    { browserLocale: "zh-TW", expected: "zh-TW", navText: "遠端裝置" },
    { browserLocale: "zh-HK", expected: "zh-HK", navText: "遠端裝置" },
    { browserLocale: "ja-JP", expected: "ja-JP", navText: "リモートデバイス" },
    { browserLocale: "ko-KR", expected: "ko-KR", navText: "원격 기기" },
    { browserLocale: "de-DE", expected: "en-US", navText: "Devices" },
  ] as const;

  for (const item of cases) {
    const ctx = await browser.newContext({ locale: item.browserLocale });
    const p = await ctx.newPage();
    await mock(p, false);
    await expect(p.locator("html")).toHaveAttribute("lang", item.expected);
    await expect(p.locator(".co-nav-pill-item").first()).toContainText(
      item.navText,
    );
    // Auto-detection must NOT persist a manual override to localStorage
    const stored = await p.evaluate(() =>
      window.localStorage.getItem("colabone.locale"),
    );
    expect(stored).toBeNull();
    await ctx.close();
  }

  // Now verify manual override takes strict priority over system locale across reloads
  const overrideCtx = await browser.newContext({ locale: "en-US" });
  const overridePage = await overrideCtx.newPage();
  await mock(overridePage, true);
  await expect(overridePage.locator("html")).toHaveAttribute("lang", "en-US");

  // User manually switches to Japanese via Settings language card
  await overridePage.locator(".co-nav-pill-item").nth(3).click();
  await overridePage
    .getByTestId("settings-locale-grid")
    .locator('button[data-locale="ja-JP"]')
    .click();
  await expect(overridePage.locator("html")).toHaveAttribute("lang", "ja-JP");
  expect(
    await overridePage.evaluate(() =>
      window.localStorage.getItem("colabone.locale"),
    ),
  ).toBe("ja-JP");

  const persistCall = await overridePage.evaluate(() =>
    (window as any).__localeCommands.find(
      (c: any) => c.locale === "ja-JP" && c.persist === true,
    ),
  );
  expect(persistCall).toBeTruthy();

  // Reload under the SAME en-US browser locale: manual ja-JP must win!
  await overridePage.reload();
  await expect(overridePage.locator("html")).toHaveAttribute("lang", "ja-JP");
  await expect(overridePage.locator(".co-nav-pill-item").first()).toContainText(
    "リモートデバイス",
  );

  // Standalone LogWindow in the same context inherits manual ja-JP immediately
  const logPage = await overrideCtx.newPage();
  await mock(logPage, true, "/?view=logs");
  await expect(logPage.locator("html")).toHaveAttribute("lang", "ja-JP");
  await expect(logPage).toHaveTitle("実行ログ · ColabOne");
  await expect(logPage.locator("#activity-panel")).toHaveAttribute(
    "aria-label",
    "実行ログ",
  );
  await expect(logPage.locator("#activity-panel .co-eyebrow")).toHaveText(
    "現在の状態",
  );

  await overrideCtx.close();
});

test("tooltips dismiss immediately on click, dropdown switch, blank click, and dynamic title changes", async ({
  page,
}) => {
  await mock(page, true);

  // 1. Language switcher: hover -> tooltip opens -> click -> dropdown opens & tooltip closes ->
  //    pick English -> move to blank space -> tooltip MUST NOT re-appear or stay stuck!
  const trigger = page.getByTestId("topbar-locale-trigger");
  await trigger.hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText(
    "当前语言：简体中文",
  );

  await trigger.click();
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);
  const enOption = page.locator('.co-locale-menu-item[data-locale="en-US"]');
  await expect(enOption).toBeVisible();
  await enOption.click();

  // Move to blank area and click blank area; verify zero stuck tooltips after settle
  await page.mouse.move(16, 16);
  await page.mouse.click(16, 16);
  await page.waitForTimeout(350);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);

  // Fresh hover shows updated English tooltip; moving away dismisses it cleanly
  await trigger.hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText(
    "Language: English",
  );
  await page.mouse.move(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);

  // 2. Topbar theme toggle & logs buttons dismiss tooltip immediately on click
  const themeBtn = page.locator(".co-nav-circle-btn").nth(1);
  await themeBtn.hover();
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(1);
  await themeBtn.click();
  await page.mouse.move(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);

  // 3. BillingBar #title-slot tooltip opens on hover and dismisses cleanly on leave / blank click
  const billingStrip = page.locator(".co-billing-strip");
  await billingStrip.hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText("Burn Rate");
  await page.mouse.click(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);

  // 4. Dynamic empty-title transition (disabled button -> enabled -> disabled) never latches tooltip
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.state = "stopped";
    s.runtime.gpu = undefined;
  });
  await page.locator(".co-nav-pill-item").nth(1).click();
  const disabledStartBtn = page
    .locator(".co-api-header-action .ant-tooltip-disabled-compatible-wrapper")
    .first();
  await disabledStartBtn.hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText(
    "Start a remote GPU first",
  );
  await page.mouse.move(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);
  // Simulate GPU becoming ready (:title -> "") and stopping again (:title -> non-empty) while hovered
  await disabledStartBtn.hover();
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(1);
  await page.evaluate(() => {
    (window as any).__state.runtime.state = "ready";
  });
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);
  await page.mouse.move(16, 16);
  await page.evaluate(() => {
    (window as any).__state.runtime.state = "stopped";
  });
  await page.waitForTimeout(300);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);

  // 5. ComfyUI APopconfirm + ColabOneTooltip on custom workflow delete icon never collide
  await page.evaluate(() => {
    (window as any).__state.workflows = [
      {
        id: "wf-custom-1",
        name: "Custom Flow",
        description: "Test",
        source: "custom",
        node_count: 2,
        min_vram_mib: 0,
        fields: [],
      },
    ];
  });
  await page.locator(".co-nav-pill-item").nth(2).click();
  const deleteBtn = page.getByRole("button", { name: "Delete custom workflow" });
  await deleteBtn.hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText(
    "Delete custom workflow",
  );
  await deleteBtn.click();
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);
  await expect(page.locator(".ant-popconfirm:visible")).toBeVisible();
  await page.mouse.click(16, 16);
  await page.waitForTimeout(250);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);
});

test("QA regressions: inline log drawer navbar layout, hub filter spacing, disabled tooltips, saved-repo loaded action, and live error banner translation", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1200, height: 800 });
  await mock(page, false);

  // Switch to English
  await page.getByTestId("topbar-locale-trigger").click();
  await page.locator('.co-locale-menu-item[data-locale="en-US"]').click();
  await expect(page.locator(".co-nav-pill-item").nth(3)).toContainText(
    "Settings",
  );

  // 1. Live error toast translates when switching languages
  await page.evaluate(() => {
    (window as any).__state.error = "Error: 请先完成 Google 登录";
  });
  await expect(page.locator(".co-toast.is-error")).toContainText(
    "Please sign in with Google first",
  );
  await page.getByTestId("topbar-locale-trigger").click();
  await page.locator('.co-locale-menu-item[data-locale="ja-JP"]').click();
  await expect(page.locator(".co-toast.is-error")).toContainText(
    "先に Google ログインを完了してください",
  );
  await page.getByTestId("topbar-locale-trigger").click();
  await page.locator('.co-locale-menu-item[data-locale="en-US"]').click();
  await expect(page.locator(".co-toast.is-error")).toContainText(
    "Please sign in with Google first",
  );
  await page.locator(".co-toast.is-error .co-toast-close").click();
  await expect(page.locator(".co-toast.is-error")).toHaveCount(0);

  // 2. Opening inline LogDrawer in English at 1200px causes zero navbar collisions or horizontal overflow
  await page.locator(".co-logs-trigger").click();
  await expect(page.locator(".co-log-drawer")).toBeVisible();
  const navBoxes = await page.evaluate(() => {
    const rect = (sel: string) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom };
    };
    return {
      left: rect(".co-nav-left"),
      center: rect(".co-nav-center"),
      right: rect(".co-nav-right"),
      overflow: document.documentElement.scrollWidth - window.innerWidth,
    };
  });
  expect(navBoxes.overflow).toBe(0);
  expect(navBoxes.left && navBoxes.center && navBoxes.right).toBeTruthy();
  expect(navBoxes.left!.right).toBeLessThanOrEqual(navBoxes.center!.left + 1);
  expect(navBoxes.center!.right).toBeLessThanOrEqual(navBoxes.right!.left + 1);
  await page.locator(".co-logs-trigger").click();

  // 3. ModelDrawer: saved repo with loaded model offers "Use Model" action, and HubBrowser shows no label overlap + disabled tooltip while busy
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.state = "ready";
    s.runtime.gpu = { name: "NVIDIA T4", total_mib: 15360, used_mib: 700 };
    s.models[0].downloaded = true;
    s.models[0].loaded = true;
    s.runtime.loaded_model = s.models[0].id;
    s.common_repos = [
      {
        repo: "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
        name: "Qwen2.5-0.5B-Instruct-GGUF",
        saved_at: Date.now() / 1000,
      },
    ];
  });
  await page.locator(".co-nav-pill-item").nth(1).click();
  await page.getByRole("button", { name: /Select Model|Switch Model/i }).first().click();
  await expect(page.locator(".ant-drawer-content")).toBeVisible();

  // Expand saved repo in Mine tab -> should render "Use Model" action button
  await page.locator(".co-common-repo-row").getByRole("button", { name: "Versions" }).click();
  await expect(
    page.locator(".co-repo-picker").getByRole("button", { name: "Use Model" }),
  ).toBeVisible();

  // Switch to Community Hub -> verify Family label does not overlap first chip, and disabled Download button has tooltip when another task is running
  await page.getByRole("tab", { name: /Community/i }).click();
  await expect(page.locator(".co-hub-filter-panel")).toBeVisible();
  const familyCollision = await page.evaluate(() => {
    const labels = Array.from(document.querySelectorAll(".co-filter-label"));
    for (const lbl of labels) {
      const next = lbl.nextElementSibling;
      if (!next) continue;
      if (lbl.getBoundingClientRect().right > next.getBoundingClientRect().left + 1) {
        return true;
      }
    }
    return false;
  });
  expect(familyCollision).toBe(false);

  // Set an active running task so Download & Load inside HubBrowser is disabled with reason tooltip
  await page.evaluate(() => {
    (window as any).__state.runtime.tasks = [
      {
        id: "t-busy",
        kind: "download",
        state: "running",
        progress: 0.5,
        message: "正在下载",
      },
    ];
  });
  await page
    .locator(".co-hub-repo")
    .first()
    .getByRole("button", { name: "Versions" })
    .click();
  const hubDisabledWrap = page
    .locator(
      ".co-hub-selection .co-hub-install-actions .ant-tooltip-disabled-compatible-wrapper",
    )
    .first();
  await expect(hubDisabledWrap).toBeVisible();
  await hubDisabledWrap.hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText(
    "Wait for the current task to finish",
  );
});

test("Countdown error toast (zero layout shift + hover pause + persistent connectivity banner) and unified code syntax highlighting", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 840 });
  await mock(page, true);

  await navItem(page, "对外 API").click();
  await expect(page.locator(".co-api-page-header")).toBeVisible();
  // Let the 160ms page entrance transform settle before measuring baseline top
  await page.waitForTimeout(240);

  // 1. Action validation error opens floating countdown toast with zero layout shift
  const headerTopBefore = await page
    .locator(".co-api-page-header")
    .evaluate((el) => Math.round(el.getBoundingClientRect().top));

  await page.evaluate(() => {
    const orig = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, ...args: any[]) => {
      if (
        method === "ColabOneDesktop.Command" &&
        args[0]?.action === "api.start"
      ) {
        throw new Error(
          "API 配置无效：请填写公网 HTTPS 固定域名，并粘贴有效的 Cloudflare Tunnel 安装命令或 Token",
        );
      }
      return orig(method, ...args);
    };
  });

  await page.getByRole("button", { name: "开启 API 服务", exact: true }).click();

  const errorToast = page.locator(".co-toast.is-error");
  await expect(errorToast).toBeVisible();
  await expect(errorToast).toContainText("API 配置无效");
  await expect(page.locator(".co-banners .ant-alert-error")).toHaveCount(0);

  const headerTopAfter = await page
    .locator(".co-api-page-header")
    .evaluate((el) => Math.round(el.getBoundingClientRect().top));
  expect(headerTopAfter).toBe(headerTopBefore);

  // Countdown progress bar is rendered & running, pauses cleanly on hover, resumes on mouse leave
  const progressBar = errorToast.locator(".co-toast-progress-bar");
  await expect(progressBar).toBeVisible();
  expect(
    await progressBar.evaluate(
      (el) => window.getComputedStyle(el).animationPlayState,
    ),
  ).toBe("running");

  await errorToast.hover();
  await expect(errorToast).toHaveAttribute("data-paused", "true");
  expect(
    await progressBar.evaluate(
      (el) => window.getComputedStyle(el).animationPlayState,
    ),
  ).toBe("paused");

  await page.mouse.move(12, 12);
  await expect(errorToast).toHaveAttribute("data-paused", "false");
  expect(
    await progressBar.evaluate(
      (el) => window.getComputedStyle(el).animationPlayState,
    ),
  ).toBe("running");

  await errorToast.locator(".co-toast-close").click();
  await expect(errorToast).toHaveCount(0);

  // Persistent connectivity monitor failure stays as top inline banner until resolved
  await page.evaluate(() => {
    (window as any).__state.error =
      "连接检查失败：ConnectionError。客户端会自动重试，请检查网络连接。";
  });
  await expect(page.locator(".co-banners .ant-alert-error")).toContainText(
    "连接检查失败",
  );
  await page.evaluate(() => {
    (window as any).__state.error = "";
  });
  await expect(page.locator(".co-banners .ant-alert-error")).toHaveCount(0);

  // 2. Unified dark-surface syntax highlighting across cURL (with embedded JSON), Python, Codex TOML, in both Light and Dark themes
  const codeBlock = page.locator(".co-api-examples pre.co-code-highlighted");
  await expect(codeBlock).toBeVisible();
  await expect(codeBlock).toHaveAttribute("data-language", "shellscript");

  const lightCurlColors = await codeBlock.evaluate((pre) => {
    const tokens = Array.from(pre.querySelectorAll(".co-code-tok"));
    const byText = (needle: string) => {
      const hit = tokens.find((el) => el.textContent?.trim() === needle);
      return hit ? window.getComputedStyle(hit).color : null;
    };
    return {
      bg: window.getComputedStyle(pre).backgroundColor,
      totalTokens: tokens.length,
      curl: byText("curl"),
      flag: byText("-H"),
      envVar: byText("$COLABONE_API_KEY"),
      jsonKey: byText('"model"'),
      jsonNumber: byText("512"),
      distinctCount: new Set(
        tokens
          .filter((el) => (el.textContent || "").trim().length > 0)
          .map((el) => window.getComputedStyle(el).color),
      ).size,
    };
  });
  // Light mode renders the code block on a deep dark surface with bright One Dark Pro syntax tokens
  expect(lightCurlColors.bg).toBe("rgb(17, 19, 24)");
  expect(lightCurlColors.totalTokens).toBeGreaterThan(15);
  expect(lightCurlColors.distinctCount).toBeGreaterThanOrEqual(5);
  expect(lightCurlColors.curl).not.toBe(lightCurlColors.flag);
  expect(lightCurlColors.curl).not.toBe(lightCurlColors.envVar);
  expect(lightCurlColors.jsonKey).not.toBe(lightCurlColors.jsonNumber);

  // Switch to Python & Codex TOML
  await segmentedItem(
    page.locator('.ant-segmented[aria-label="调用示例语言"]'),
    "Python",
  ).click();
  await expect(codeBlock).toHaveAttribute("data-language", "python");
  const pyDistinct = await codeBlock.evaluate((pre) => {
    const tokens = Array.from(pre.querySelectorAll(".co-code-tok"));
    return new Set(
      tokens
        .filter((el) => (el.textContent || "").trim().length > 0)
        .map((el) => window.getComputedStyle(el).color),
    ).size;
  });
  expect(pyDistinct).toBeGreaterThanOrEqual(5);

  await segmentedItem(
    page.locator('.ant-segmented[aria-label="调用示例语言"]'),
    "Codex",
  ).click();
  await expect(codeBlock).toHaveAttribute("data-language", "toml");
  const tomlDistinct = await codeBlock.evaluate((pre) => {
    const tokens = Array.from(pre.querySelectorAll(".co-code-tok"));
    return new Set(
      tokens
        .filter((el) => (el.textContent || "").trim().length > 0)
        .map((el) => window.getComputedStyle(el).color),
    ).size;
  });
  expect(tomlDistinct).toBeGreaterThanOrEqual(5);

  // Switch back to cURL and toggle Dark mode — verify dark surface and syntax palette stay consistent
  await segmentedItem(
    page.locator('.ant-segmented[aria-label="调用示例语言"]'),
    "cURL",
  ).click();
  await page.locator('button[aria-label="切换到深色模式"]').click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  const darkCurlState = await codeBlock.evaluate((pre) => {
    const hit = Array.from(pre.querySelectorAll(".co-code-tok")).find(
      (el) => el.textContent?.trim() === "curl",
    );
    return {
      bg: window.getComputedStyle(pre).backgroundColor,
      curl: hit ? window.getComputedStyle(hit).color : null,
    };
  });
  expect(darkCurlState.bg).toBe("rgb(17, 19, 24)");
  expect(darkCurlState.curl).toBe(lightCurlColors.curl);

  // 3. Narrow viewport (wrapped status bar) + active operation banner: toast dynamically clears top chrome
  await page.setViewportSize({ width: 960, height: 800 });
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.operation = {
      title: "部署远端管理服务",
      running: true,
    };
    s.error =
      "API 配置无效：请填写公网 HTTPS 固定域名，并粘贴有效的 Cloudflare Tunnel 安装命令或 Token";
  });
  await expect(page.locator(".co-op-banner")).toBeVisible();
  const narrowToast = page.locator(".co-toast.is-error");
  await expect(narrowToast).toBeVisible();
  const clearance = await page.evaluate(() => {
    const banner = document
      .querySelector(".co-op-banner")
      ?.getBoundingClientRect();
    const toast = document
      .querySelector(".co-toast.is-error")
      ?.getBoundingClientRect();
    return banner && toast
      ? {
          bannerBottom: Math.round(banner.bottom),
          toastTop: Math.round(toast.top),
        }
      : null;
  });
  expect(clearance).not.toBeNull();
  expect(clearance!.toastTop).toBeGreaterThanOrEqual(clearance!.bannerBottom);

  // Closing the state.error toast must not zombie-repop on subsequent 600ms polls
  await narrowToast.locator(".co-toast-close").click();
  await expect(narrowToast).toHaveCount(0);
  await page.waitForTimeout(800);
  await expect(narrowToast).toHaveCount(0);

  // Rapid locale switching deduplicates into a single language toast instead of stacking duplicates
  await page.getByTestId("topbar-locale-trigger").click();
  await page.locator('.co-locale-menu-item[data-locale="en-US"]').click();
  await page.getByTestId("topbar-locale-trigger").click();
  await page.locator('.co-locale-menu-item[data-locale="ja-JP"]').click();
  await expect(page.locator(".co-toast.is-success")).toHaveCount(1);
});

test("Toasts triggered inside ModelDrawer stay horizontally centered in the drawer across viewport widths and inline logs", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 840 });
  await mock(page, true);

  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.state = "ready";
    s.runtime.protocol = 7;
    s.runtime.loaded_model = "";
    s.models[0].common = true;
    s.models[0].downloaded = true;
    s.models[0].loaded = false;
  });

  await navItem(page, "对外 API").click();
  await expect(page.locator(".co-api-page-header")).toBeVisible();

  const drawer = await openApiModelDrawer(page);

  const firstCard = drawer.locator(".co-model-card").first();
  await firstCard.getByRole("button", { name: "装载", exact: true }).click();

  const toast = page.locator(".co-toast.is-success");
  await expect(toast).toBeVisible();
  await expect(toast).toContainText(/配置已应用|正在装载模型到显存/);

  const measureDrawerToast = () =>
    page.evaluate(() => {
      const content = document
        .querySelector(".co-model-drawer-root .ant-drawer-content")
        ?.getBoundingClientRect();
      const header = document
        .querySelector(".co-model-drawer-root .ant-drawer-header")
        ?.getBoundingClientRect();
      const toastEl = document
        .querySelector(".co-toast")
        ?.getBoundingClientRect();
      if (!content || !header || !toastEl) return null;
      return {
        drawerLeft: content.left,
        drawerRight: content.right,
        drawerCenterX: (content.left + content.right) / 2,
        headerBottom: header.bottom,
        toastLeft: toastEl.left,
        toastRight: toastEl.right,
        toastTop: toastEl.top,
        toastCenterX: (toastEl.left + toastEl.right) / 2,
        viewportCenterX: window.innerWidth / 2,
      };
    });

  await expect
    .poll(async () => {
      const m = await measureDrawerToast();
      if (!m) return null;
      return {
        centered: Math.abs(m.toastCenterX - m.drawerCenterX) <= 2,
        insideLeft: m.toastLeft >= m.drawerLeft + 15,
        insideRight: m.toastRight <= m.drawerRight - 15,
        belowHeader: m.toastTop >= m.headerBottom,
      };
    })
    .toEqual({
      centered: true,
      insideLeft: true,
      insideRight: true,
      belowHeader: true,
    });

  // Resizing to a narrower viewport keeps the toast centered inside the resized drawer
  await page.setViewportSize({ width: 640, height: 800 });
  await expect
    .poll(async () => {
      const m = await measureDrawerToast();
      if (!m) return null;
      return {
        centered: Math.abs(m.toastCenterX - m.drawerCenterX) <= 2,
        insideLeft: m.toastLeft >= m.drawerLeft + 15,
        insideRight: m.toastRight <= m.drawerRight - 15,
      };
    })
    .toEqual({
      centered: true,
      insideLeft: true,
      insideRight: true,
    });

  // Closing the toast does not accidentally dismiss the underlying ModelDrawer
  await toast.locator(".co-toast-close").click();
  await expect(toast).toHaveCount(0);
  await expect(drawer).toBeVisible();

  // Close drawer, open inline LogDrawer (web preview), then reopen ModelDrawer:
  // ModelDrawer overlay still centers toasts inside the drawer (ignoring inline LogDrawer behind backdrop)
  await page.setViewportSize({ width: 1280, height: 840 });
  await page.locator(".co-model-drawer-root .ant-drawer-close").click();
  await expect(drawer).toBeHidden();

  await page.locator('button[aria-label="展开运行日志"]').click();
  await expect(page.locator(".co-log-drawer")).toBeVisible();

  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.loaded_model = "";
    s.runtime.tasks = [];
    s.models[0].loaded = false;
  });

  const drawerWithLogs = await openApiModelDrawer(page);
  await drawerWithLogs
    .locator(".co-model-card")
    .first()
    .getByRole("button", { name: "装载", exact: true })
    .click();
  await expect(toast).toBeVisible();

  await expect
    .poll(async () => {
      const m = await measureDrawerToast();
      if (!m) return null;
      return Math.abs(m.toastCenterX - m.drawerCenterX) <= 2;
    })
    .toBe(true);

  // Closing the drawer while the toast is still visible re-centers it over the main workspace (left of inline LogDrawer)
  await page.locator(".co-model-drawer-root .ant-drawer-close").click();
  await expect(drawerWithLogs).toBeHidden();
  await expect(toast).toBeVisible();

  await expect
    .poll(async () => {
      const m = await page.evaluate(() => {
        const workspace = document
          .querySelector(".co-workspace")
          ?.getBoundingClientRect();
        const toastEl = document
          .querySelector(".co-toast")
          ?.getBoundingClientRect();
        if (!workspace || !toastEl) return null;
        return {
          workspaceCenterX: (workspace.left + workspace.right) / 2,
          toastCenterX: (toastEl.left + toastEl.right) / 2,
        };
      });
      if (!m) return null;
      return Math.abs(m.toastCenterX - m.workspaceCenterX) <= 3;
    })
    .toBe(true);
});

test("all frontend loading icons rotate at 4 seconds per revolution", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.operation = { title: "部署远端管理服务", detail: "" };
    state.account.checked_at = Math.floor(Date.now() / 1000);
  });

  // 1. Ant Design <ASpin> 4-dot spinner (.ant-spin-dot-spin)
  const spinDot = page.locator(".co-op-banner .ant-spin-dot-spin");
  await expect(spinDot).toBeVisible();
  const spinDotDuration = await spinDot.evaluate(
    (el) => window.getComputedStyle(el).animationDuration,
  );
  expect(spinDotDuration).toBe("4s");

  // Clear operation so navbar & billing refresh controls are enabled, then hold account.refresh in-flight.
  await page.evaluate(() => {
    (window as any).__state.operation = null;
    const origCall = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, ...args: any[]) => {
      if (
        method === "ColabOneDesktop.Command" &&
        args[0]?.action === "account.refresh"
      ) {
        await new Promise<void>((resolve) => {
          (window as any).__releaseRefresh = resolve;
        });
      }
      return origCall(method, ...args);
    };
  });

  const navRefreshBtn = page.locator('button[aria-label="刷新账户实例"]');
  await expect(navRefreshBtn).toBeEnabled();
  await navRefreshBtn.click();

  // 2. Top navbar refresh icon (.co-nav-circle-btn.is-spinning svg)
  const navSpinner = page.locator(".co-nav-circle-btn.is-spinning svg");
  await expect(navSpinner).toBeVisible();
  expect(
    await navSpinner.evaluate(
      (el) => window.getComputedStyle(el).animationDuration,
    ),
  ).toBe("4s");

  // 3. BillingCard refresh icon (.co-bc-refresh-btn .is-spinning)
  const billingSpinner = page.locator(".co-bc-refresh-btn .is-spinning");
  await expect(billingSpinner).toBeVisible();
  expect(
    await billingSpinner.evaluate(
      (el) => window.getComputedStyle(el).animationDuration,
    ),
  ).toBe("4s");

  // 4. Ant Design <AButton :loading> uses our 3/4-circle ring spinner (.anticon-spin)
  const btnSpinner = page.locator(".ant-btn-loading-icon .anticon-spin").first();
  await expect(btnSpinner).toBeVisible();
  expect(
    await btnSpinner.evaluate(
      (el) => window.getComputedStyle(el).animationDuration,
    ),
  ).toBe("4s");
  expect(
    await btnSpinner.evaluate((el) => {
      const afterStyle = window.getComputedStyle(el, "::after");
      const mask = afterStyle.maskImage || afterStyle.webkitMaskImage || "";
      const svgDisplay = el.querySelector("svg")
        ? window.getComputedStyle(el.querySelector("svg")!).display
        : "";
      return { mask, svgDisplay };
    }),
  ).toEqual({
    mask: expect.stringContaining("data:image/svg+xml"),
    svgDisplay: "none",
  });

  await page.evaluate(() => {
    (window as any).__releaseRefresh?.();
  });
  await expect(navSpinner).toHaveCount(0);
});

test("top-left brand displays app version badge beside ColabOne and adapts across themes and widths", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 820 });
  await mock(page, true);

  const brand = page.locator(".co-brand");
  const versionBadge = page.locator(".co-brand-version");
  await expect(brand).toBeVisible();
  await expect(versionBadge).toBeVisible();
  await expect(versionBadge).toHaveText(/^v\d+\.\d+\.\d+/);
  await expect(versionBadge).toHaveText(EXPECTED_APP_VERSION);
  await expect(versionBadge).toHaveAttribute(
    "aria-label",
    `ColabOne ${EXPECTED_APP_VERSION} · 点击检查更新`,
  );

  // Positioned cleanly to the right of ColabOne on the same top navbar row without overlapping center nav.
  const layout = await page.evaluate(() => {
    const b = document.querySelector(".co-brand")!.getBoundingClientRect();
    const v = document.querySelector(".co-brand-version")!.getBoundingClientRect();
    const nav = document.querySelector(".co-nav-pill-track")!.getBoundingClientRect();
    return {
      brandRight: b.right,
      brandMidY: (b.top + b.bottom) / 2,
      verLeft: v.left,
      verRight: v.right,
      verMidY: (v.top + v.bottom) / 2,
      navLeft: nav.left,
      overflowX: document.documentElement.scrollWidth - window.innerWidth,
    };
  });
  expect(layout.overflowX).toBe(0);
  expect(layout.verLeft).toBeGreaterThanOrEqual(layout.brandRight - 1);
  expect(layout.verRight).toBeLessThan(layout.navLeft - 8);
  expect(Math.abs(layout.verMidY - layout.brandMidY)).toBeLessThanOrEqual(8);

  // Version badge adapts cleanly in dark mode.
  await page.getByRole("button", { name: "切换到深色模式" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(versionBadge).toHaveCSS("color", "rgb(156, 163, 181)");

  // Compact desktop width (720px) keeps badge visible; narrow (<680px) collapses cleanly without overflow.
  await page.setViewportSize({ width: 720, height: 800 });
  await expect(versionBadge).toBeVisible();
  await page.setViewportSize({ width: 640, height: 800 });
  await expect(versionBadge).toBeHidden();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    ),
  ).toBe(0);
});

test("window activation auto-focus on top-left brand button is cleared while real Tab navigation keeps focus ring", async ({
  page,
}) => {
  const startupErrors: string[] = [];
  page.on("pageerror", (error) => startupErrors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") startupErrors.push(message.text());
  });
  await page.setViewportSize({ width: 1280, height: 820 });
  await mock(page, true);

  const brand = page.locator(".co-brand");
  await expect(brand).toBeVisible();

  // Simulate macOS WKWebView activating the window and auto-focusing the first tabbable button without user input.
  await page.evaluate(() => {
    window.dispatchEvent(new Event("blur"));
    window.dispatchEvent(new Event("focus"));
    const el = document.querySelector<HTMLButtonElement>(".co-brand");
    el?.focus();
  });

  await expect
    .poll(() =>
      page.evaluate(() => document.activeElement?.className ?? ""),
    )
    .not.toContain("co-brand");

  // Genuine user Tab navigation must immediately focus .co-brand and trigger its :focus-visible ring.
  await page.keyboard.press("Tab");
  await expect(brand).toBeFocused();
  expect(
    await page.evaluate(
      () => Boolean(document.querySelector(".co-brand:focus-visible")),
    ),
  ).toBe(true);
  expect(startupErrors).toEqual([]);
});

test("model drawer disk warning compares free disk against remaining download bytes", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const GIB = 1024 ** 3;
    const MIB = 1024 ** 2;
    const totalBytes = Math.round(175.3 * GIB);
    const downloadedBytes = Math.round(167.6 * GIB);
    const state = (window as any).__state;
    state.runtime.disk_free = Math.round(67.9 * GIB);
    state.runtime.gpu = {
      name: "NVIDIA RTX PRO 6000 Blackwell Server Edition",
      total_mib: 97887,
      used_mib: 0,
      util_percent: 0,
      temp_c: 29,
      power_w: 47,
      power_limit_w: 600,
    };
    state.runtime.resources = {
      gpu: state.runtime.gpu,
      memory: {
        total_bytes: Math.round(176.9 * GIB),
        used_bytes: Math.round(3.9 * GIB),
        available_bytes: Math.round(173.0 * GIB),
        percent: 2.2,
      },
      disk: {
        total_bytes: Math.round(235.7 * GIB),
        used_bytes: Math.round(167.8 * GIB),
        free_bytes: Math.round(67.9 * GIB),
        percent: 71.2,
      },
      cpu: { cores: 48, percent: 0.2 },
    };
    state.runtime.tasks = [
      {
        id: "dl-active",
        kind: "download",
        model_id: "downloading-big",
        state: "running",
        progress: 0.96,
        message: "Qwen3.8-Flash-Next-Q8_0-00006-of-00006.gguf",
        error: "",
        download: {
          downloaded_bytes: downloadedBytes,
          total_bytes: totalBytes,
          speed_bps: 229.9 * MIB,
          eta_seconds: 35,
          elapsed_seconds: 720,
          resumed_bytes: 0,
          threads: 32,
          connections: 32,
          phase: "downloading",
          filename: "unsloth-Q8_0/Qwen3.8-Flash-Next-Q8_0-00006-of-00006.gguf",
          file_index: 6,
          file_count: 6,
        },
      },
    ];
    state.models = [
      {
        id: "downloading-big",
        name: "Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF",
        description: "Q8_0 · unsloth-Q8_0",
        repo: "huihui-ai/Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF",
        common: true,
        custom: true,
        size: totalBytes,
        min_vram_mib: 185000,
        downloaded: false,
        loaded: false,
        files: [],
      },
      {
        id: "paused-partial",
        name: "Paused-Partial-Model-GGUF",
        description: "Q8_0",
        repo: "org/Paused-Partial-Model-GGUF",
        common: true,
        custom: true,
        size: totalBytes,
        cached_bytes: downloadedBytes,
        min_vram_mib: 185000,
        downloaded: false,
        loaded: false,
        files: [],
      },
      {
        id: "untouched-big",
        name: "Untouched-Huge-Model-GGUF",
        description: "Q8_0",
        repo: "org/Untouched-Huge-Model-GGUF",
        common: true,
        custom: true,
        size: totalBytes,
        min_vram_mib: 185000,
        downloaded: false,
        loaded: false,
        files: [],
      },
    ];
  });

  const drawer = await openApiModelDrawer(page);

  const activeCard = drawer.locator(".co-model-card", {
    hasText: "Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF",
  });
  await expect(activeCard).toBeVisible();
  await expect(activeCard).not.toContainText("远端可用磁盘");

  const pausedCard = drawer.locator(".co-model-card", {
    hasText: "Paused-Partial-Model-GGUF",
  });
  await expect(pausedCard).toBeVisible();
  await expect(pausedCard).not.toContainText("远端可用磁盘");

  const untouchedCard = drawer.locator(".co-model-card", {
    hasText: "Untouched-Huge-Model-GGUF",
  });
  await expect(untouchedCard).toContainText(
    "远端可用磁盘 67.9 GB 小于模型体积 175.3 GB",
  );

  // If free disk genuinely drops below the remaining 7.7 GB, both active and paused cards warn against remaining bytes.
  await page.evaluate(() => {
    const GIB = 1024 ** 3;
    const state = (window as any).__state;
    state.runtime.disk_free = Math.round(5.0 * GIB);
    state.runtime.resources.disk.free_bytes = Math.round(5.0 * GIB);
    state.runtime.resources.disk.used_bytes = Math.round(230.7 * GIB);
  });
  await expect(activeCard).toContainText(
    "远端可用磁盘 5.0 GB 小于剩余待下载体积 7.7 GB（已缓存 167.6 GB）",
  );
  await expect(pausedCard).toContainText(
    "远端可用磁盘 5.0 GB 小于剩余待下载体积 7.7 GB（已缓存 167.6 GB）",
  );
});

test("remote service upgrade banner stays clickable with confirmation modal when active, upgrades directly when idle, and supports dismissal", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.runtime.id = "gpu-g4-inst-1";
    state.runtime.protocol = 7;
    state.runtime.service_revision = "rev-before-fix";
    state.runtime.upgrade_available = true;
    state.runtime.loaded_model = "qwen";
    state.runtime.active_engine = "llama";
    state.models[0].downloaded = true;
    state.models[0].loaded = true;
  });

  const banner = page.locator(".co-upgrade-banner");
  await expect(banner).toBeVisible();
  await expect(banner).toContainText("远端服务有小版本更新，不影响当前正常使用");
  await expect(banner).toContainText("点击即可热更新并自动按当前配置恢复模型与服务");
  await expect(banner).not.toContainText("以启用实时硬件监控");

  const upgradeBtn = banner.getByRole("button", { name: "更新远端服务" });
  await expect(upgradeBtn).toBeEnabled();

  // Clicking while a model is loaded opens a confirmation modal listing active items.
  await upgradeBtn.click();
  const modal = page.locator(".ant-modal-content").filter({
    hasText: "确认热更新远端服务",
  });
  await expect(modal).toBeVisible();
  await expect(modal).toContainText("已装载模型：Qwen2.5 · 0.5B（更新后将按原规格自动重新装载）");
  await expect(modal).toContainText("已下载的模型权重、工作流、作品与参数配置都会完整保留");

  // Confirming sends runtime.upgrade with { force: true, restore: true }.
  await modal.getByRole("button", { name: "立即更新并自动恢复" }).click();
  await expect(modal).toBeHidden();
  const forceUpgradeCalls = await page.evaluate(() =>
    ((window as any).__calls || []).filter(
      (c: any) => c.action === "runtime.upgrade",
    ),
  );
  expect(forceUpgradeCalls).toEqual([
    { action: "runtime.upgrade", payload: { force: true, restore: true } },
  ]);

  // Optional update banner can be dismissed cleanly.
  const closeBtn = banner.locator(".ant-alert-close-icon");
  await expect(closeBtn).toBeVisible();
  await closeBtn.click();
  await expect(banner).toHaveCount(0);

  // Switching to a different instance re-displays the optional upgrade banner; when idle, clicking upgrades directly without modal.
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.runtime.id = "gpu-g4-inst-2";
    state.runtime.loaded_model = "";
    state.runtime.active_engine = null;
    state.models[0].loaded = false;
  });
  await expect(banner).toBeVisible();
  await expect(banner).toContainText("可随时热更新");
  await expect(upgradeBtn).toBeEnabled();
  await upgradeBtn.click();
  await expect(modal).toBeHidden();
  const allUpgradeCalls = await page.evaluate(() =>
    ((window as any).__calls || []).filter(
      (c: any) => c.action === "runtime.upgrade",
    ),
  );
  expect(allUpgradeCalls).toEqual([
    { action: "runtime.upgrade", payload: { force: true, restore: true } },
    { action: "runtime.upgrade", payload: {} },
  ]);

  // Legacy protocol (< 7) shows required protocol upgrade copy and cannot be dismissed.
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.runtime.protocol = 6;
    state.runtime.upgrade_available = true;
  });
  await expect(banner).toContainText(
    "当前实例需要更新远端服务，以启用实时硬件监控、对外 API 与 ComfyUI 工作流引擎",
  );
  await expect(banner.locator(".ant-alert-close-icon")).toHaveCount(0);
});

test("secret inputs auto-extract tokens on paste and reveal saved secrets on eye click across API, ComfyUI, and Settings", async ({
  page,
}) => {
  await mock(page, true);
  const apiToken = Buffer.from(
    JSON.stringify({ a: "acc-api-1", t: "tun-api-1", s: "sec-api-1" }),
  ).toString("base64");
  const canvasToken = Buffer.from(
    JSON.stringify({ a: "acc-comfy-2", t: "tun-comfy-2", s: "sec-comfy-2" }),
  ).toString("base64");
  const hfToken = "hf_ColabOneSecretToken1234567890";

  // 1) Public API Tunnel Token: paste install command -> auto-extract -> save -> reveal saved (stopped & running)
  await navItem(page, "对外 API").click();
  await page.getByLabel("API 域名", { exact: true }).fill("api.example.com");
  const apiTunnelInput = page.locator("#api-tunnel");
  await apiTunnelInput.evaluate((el, text) => {
    const dt = new DataTransfer();
    dt.setData("text/plain", text);
    el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
  }, `sudo cloudflared service install ${apiToken}`);
  await expect(apiTunnelInput).toHaveValue(apiToken);

  const apiEyeBtn = page.locator(".co-api-connection .co-secret-toggle");
  await apiEyeBtn.click();
  await expect(apiTunnelInput).toHaveAttribute("type", "text");
  await expect(apiTunnelInput).toHaveValue(apiToken);

  await page.getByRole("button", { name: "保存配置", exact: true }).click();
  await expect(apiTunnelInput).toHaveValue("");
  await expect(apiTunnelInput).toHaveAttribute("type", "password");
  await expect(apiTunnelInput).toHaveAttribute("placeholder", "已安全保存；留空继续使用");

  // Click eye button after saving -> loads and reveals saved tunnel token
  await apiEyeBtn.click();
  await expect(apiTunnelInput).toHaveAttribute("type", "text");
  await expect(apiTunnelInput).toHaveValue(apiToken);
  // Click eye again -> hides it back
  await apiEyeBtn.click();
  await expect(apiTunnelInput).toHaveAttribute("type", "password");
  await expect(apiTunnelInput).toHaveValue("");

  // Even while Public API is running (locked), clicking the eye reveals the saved token read-only
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.public_api = {
      state: "ready",
      enabled: true,
      mode: "named",
      url: "https://api.example.com",
      error: "",
      streaming: true,
      checked_at: Date.now() / 1000,
      requests: 0,
      active: 0,
      completed: 0,
      failed: 0,
      last_request: 0,
    };
  });
  await expect(apiTunnelInput).toBeDisabled();
  await expect(apiEyeBtn).toBeEnabled();
  await apiEyeBtn.click();
  await expect(apiTunnelInput).toHaveAttribute("readonly", "");
  await expect(apiTunnelInput).toHaveAttribute("type", "text");
  await expect(apiTunnelInput).toHaveValue(apiToken);
  await apiEyeBtn.click();
  await expect(apiTunnelInput).toBeDisabled();
  await expect(apiTunnelInput).toHaveValue("");

  // 2) ComfyUI Native Canvas Tunnel Token: paste install command -> auto-extract -> save -> reveal saved
  await navItem(page, "ComfyUI").click();
  await page.locator(".co-comfy-tabs .ant-tabs-tab", { hasText: "原生画布" }).click();
  await page.locator("#comfy-canvas-domain").fill("comfy.example.com");
  const canvasTokenInput = page.locator("#comfy-canvas-token");
  await canvasTokenInput.evaluate((el, text) => {
    const dt = new DataTransfer();
    dt.setData("text/plain", text);
    el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
  }, `docker run cloudflare/cloudflared:latest tunnel --no-autoupdate run --token ${canvasToken}`);
  await expect(canvasTokenInput).toHaveValue(canvasToken);
  await page.getByRole("button", { name: "保存配置", exact: true }).click();
  await expect(canvasTokenInput).toHaveValue("");

  const canvasEyeBtn = page.locator(".co-comfy-canvas-grid .co-secret-toggle");
  await canvasEyeBtn.click();
  await expect(canvasTokenInput).toHaveAttribute("type", "text");
  await expect(canvasTokenInput).toHaveValue(canvasToken);

  // 3) Settings Hugging Face Token: paste export snippet -> auto-extract -> save -> reveal saved without enabling Save button
  await navItem(page, "设置").click();
  const hfInput = page.locator("#settings-hf-token");
  const hfSaveBtn = page.getByRole("button", { name: "保存 Token", exact: true });
  await expect(hfSaveBtn).toBeDisabled();
  await hfInput.evaluate((el, text) => {
    const dt = new DataTransfer();
    dt.setData("text/plain", text);
    el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
  }, `export HF_TOKEN="${hfToken}"`);
  await expect(hfInput).toHaveValue(hfToken);
  await expect(hfSaveBtn).toBeEnabled();
  await hfSaveBtn.click();
  await expect(hfInput).toHaveValue("");
  await expect(hfSaveBtn).toBeDisabled();
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const calls = ((window as any).__calls || []).filter(
          (c: any) => c.action === "settings.save",
        );
        return calls.length ? calls[calls.length - 1].payload : null;
      }),
    )
    .toEqual({ hf_token: hfToken });

  const hfEyeBtn = page.locator(".co-hf-row .co-secret-toggle");
  await hfEyeBtn.click();
  await expect(hfInput).toHaveAttribute("type", "text");
  await expect(hfInput).toHaveValue(hfToken);
  // Viewing saved HF token does not dirty the draft or enable re-saving unchanged value
  await expect(hfSaveBtn).toBeDisabled();
  await hfEyeBtn.click();
  await expect(hfInput).toHaveAttribute("type", "password");
  await expect(hfInput).toHaveValue("");

  // Pressing Enter in HF token input submits only { hf_token } cleanly
  const hfTokenNext = "hf_NextTokenPressEnter9876543210abcd";
  await hfInput.fill(hfTokenNext);
  await expect(hfSaveBtn).toBeEnabled();
  await hfInput.press("Enter");
  await expect(hfInput).toHaveValue("");
  await expect(hfSaveBtn).toBeDisabled();
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const calls = ((window as any).__calls || []).filter(
          (c: any) => c.action === "settings.save",
        );
        return calls.length ? calls[calls.length - 1].payload : null;
      }),
    )
    .toEqual({ hf_token: hfTokenNext });
});

test("tunnel token inputs provide copy icon buttons with checkmark feedback, auto-revert, and toast across Public API and ComfyUI Canvas", async ({
  page,
}) => {
  await mock(page, true);
  const apiToken = Buffer.from(
    JSON.stringify({ a: "acc-copy-1", t: "tun-copy-1", s: "sec-copy-1" }),
  ).toString("base64");
  const canvasToken = Buffer.from(
    JSON.stringify({ a: "acc-copy-2", t: "tun-copy-2", s: "sec-copy-2" }),
  ).toString("base64");

  // 1) Public API Tunnel Token copy button
  await navItem(page, "对外 API").click();
  const apiTunnelInput = page.locator("#api-tunnel");
  const apiCopyBtn = page.locator(".co-api-connection .co-secret-copy-btn");
  await expect(apiCopyBtn).toBeVisible();
  await expect(apiCopyBtn).toHaveAttribute("aria-label", "复制 Tunnel Token");
  await expect(apiCopyBtn).toBeDisabled();

  // Paste install command -> auto-extract -> copy draft while input remains masked
  await page.getByLabel("API 域名", { exact: true }).fill("api.example.com");
  await apiTunnelInput.evaluate((el, text) => {
    const dt = new DataTransfer();
    dt.setData("text/plain", text);
    el.dispatchEvent(
      new ClipboardEvent("paste", {
        clipboardData: dt,
        bubbles: true,
        cancelable: true,
      }),
    );
  }, `sudo cloudflared service install ${apiToken}`);
  await expect(apiTunnelInput).toHaveValue(apiToken);
  await expect(apiCopyBtn).toBeEnabled();

  await apiCopyBtn.click();
  expect(await page.evaluate(() => (window as any).__clipboard)).toBe(apiToken);
  await expect(apiCopyBtn).toHaveAttribute("data-copied", "true");
  await expect(apiCopyBtn.locator(".co-secret-copy-check")).toHaveCount(1);
  await expect(apiTunnelInput).toHaveAttribute("type", "password");
  await expect(page.locator(".co-toast-host")).toContainText(
    "已复制 Tunnel Token",
  );
  // Editing the input immediately clears stale copied checkmark state
  await apiTunnelInput.fill(`${apiToken}X`);
  await expect(apiCopyBtn).not.toHaveAttribute("data-copied", "true");
  await apiTunnelInput.fill(apiToken);
  await apiCopyBtn.click();
  await expect(apiCopyBtn).toHaveAttribute("data-copied", "true");
  // Checkmark automatically reverts back to copy icon after ~1.8s
  await expect(apiCopyBtn).not.toHaveAttribute("data-copied", "true", {
    timeout: 3500,
  });
  await expect(apiCopyBtn.locator(".co-secret-copy-check")).toHaveCount(0);

  // Save config -> input clears -> copy button fetches saved token without revealing input
  await page.getByRole("button", { name: "保存配置", exact: true }).click();
  await expect(apiTunnelInput).toHaveValue("");
  await expect(apiCopyBtn).toBeEnabled();
  await page.evaluate(() => {
    (window as any).__clipboard = "";
  });
  await apiCopyBtn.click();
  expect(await page.evaluate(() => (window as any).__clipboard)).toBe(apiToken);
  await expect(apiCopyBtn).toHaveAttribute("data-copied", "true");
  await expect(apiTunnelInput).toHaveValue("");
  await expect(apiTunnelInput).toHaveAttribute("type", "password");
  await expect(apiCopyBtn).not.toHaveAttribute("data-copied", "true", {
    timeout: 3500,
  });

  // Even while Public API is running (input locked/disabled), copy button stays enabled
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.public_api = {
      state: "ready",
      enabled: true,
      mode: "named",
      url: "https://api.example.com",
      error: "",
      streaming: true,
      checked_at: Date.now() / 1000,
      requests: 0,
      active: 0,
      completed: 0,
      failed: 0,
      last_request: 0,
    };
    (window as any).__clipboard = "";
  });
  await expect(apiTunnelInput).toBeDisabled();
  await expect(apiCopyBtn).toBeEnabled();
  await apiCopyBtn.click();
  expect(await page.evaluate(() => (window as any).__clipboard)).toBe(apiToken);
  await expect(apiCopyBtn).toHaveAttribute("data-copied", "true");
  await expect(apiTunnelInput).toBeDisabled();

  // 2) ComfyUI Native Canvas Tunnel Token copy button
  await navItem(page, "ComfyUI").click();
  await page
    .locator(".co-comfy-tabs .ant-tabs-tab", { hasText: "原生画布" })
    .click();
  const canvasTokenInput = page.locator("#comfy-canvas-token");
  const canvasCopyBtn = page.locator(
    ".co-comfy-canvas-grid .co-secret-copy-btn",
  );
  await expect(canvasCopyBtn).toBeVisible();
  await expect(canvasCopyBtn).toHaveAttribute("aria-label", "复制 Tunnel Token");
  await expect(canvasCopyBtn).toBeDisabled();

  await page.locator("#comfy-canvas-domain").fill("comfy.example.com");
  await canvasTokenInput.evaluate((el, text) => {
    const dt = new DataTransfer();
    dt.setData("text/plain", text);
    el.dispatchEvent(
      new ClipboardEvent("paste", {
        clipboardData: dt,
        bubbles: true,
        cancelable: true,
      }),
    );
  }, `docker run cloudflare/cloudflared:latest tunnel --no-autoupdate run --token ${canvasToken}`);
  await expect(canvasTokenInput).toHaveValue(canvasToken);
  await expect(canvasCopyBtn).toBeEnabled();

  await page.evaluate(() => {
    (window as any).__clipboard = "";
  });
  await canvasCopyBtn.click();
  expect(await page.evaluate(() => (window as any).__clipboard)).toBe(
    canvasToken,
  );
  await expect(canvasCopyBtn).toHaveAttribute("data-copied", "true");
  await expect(canvasCopyBtn.locator(".co-secret-copy-check")).toHaveCount(1);
  await expect(page.locator(".co-toast-host")).toContainText(
    "已复制 Tunnel Token",
  );

  // Save config and copy saved token while ComfyUI Canvas is running (input disabled)
  await page.getByRole("button", { name: "保存配置", exact: true }).click();
  await expect(canvasTokenInput).toHaveValue("");
  await expect(canvasCopyBtn).not.toHaveAttribute("data-copied", "true", {
    timeout: 3500,
  });
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.comfyui = {
      ...(s.runtime.comfyui || {}),
      installed: true,
      running: true,
      state: "ready",
      canvas: {
        state: "ready",
        enabled: true,
        mode: "named",
        url: "https://comfy.example.com",
        error: "",
        checked_at: Date.now() / 1000,
      },
    };
    (window as any).__clipboard = "";
  });
  await expect(canvasTokenInput).toBeDisabled();
  await expect(canvasCopyBtn).toBeEnabled();
  await canvasCopyBtn.click();
  expect(await page.evaluate(() => (window as any).__clipboard)).toBe(
    canvasToken,
  );
  await expect(canvasCopyBtn).toHaveAttribute("data-copied", "true");
  await expect(canvasCopyBtn).not.toHaveAttribute("data-copied", "true", {
    timeout: 3500,
  });

  // 3) Non-tunnel secret inputs (e.g. HF Token) do not render an extra copy icon button
  await navItem(page, "设置").click();
  await expect(page.locator(".co-hf-row .co-secret-copy-btn")).toHaveCount(0);
});

test("allocation banner and device card show backoff countdown and cancel control without retry-now during congested startup", async ({
  page,
}) => {
  await mock(page, false);

  // 1) Initial allocation attempt: Cancel button visible & enabled in both banner and device card; no Retry Now button
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.setup.colab = true;
    s.settings.gpu = "G4";
    s.runtime = { state: "starting" };
    s.operation = {
      title: "正在分配 G4",
      running: true,
      kind: "runtime_start",
      cancellable: true,
      cancelling: false,
      waiting_retry: false,
      retry_at: 0,
      gpu: "G4",
    };
  });

  const opBanner = page.locator(".co-op-banner");
  await expect(opBanner).toContainText("正在分配 G4");
  const bannerCancel = opBanner.locator(".co-op-cancel-btn");
  const cardCancel = page.locator(".co-device-cancel-btn");
  await expect(bannerCancel).toBeVisible();
  await expect(bannerCancel).toBeEnabled();
  await expect(cardCancel).toBeVisible();
  await expect(cardCancel).toBeEnabled();
  await expect(opBanner.locator(".co-op-retry-btn")).toHaveCount(0);
  await expect(page.locator(".co-device-retry-btn")).toHaveCount(0);

  // 2) Capacity congestion enters automatic backoff countdown: countdown text + enabled Cancel appear, still no Retry Now button
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.operation = {
      title: "Google 算力紧张，正在排队分配 G4（第 8/10 次）",
      running: true,
      kind: "runtime_start",
      cancellable: true,
      cancelling: false,
      waiting_retry: true,
      retry_at: Date.now() / 1000 + 25,
      attempt: 8,
      next_attempt: 9,
      total_attempts: 10,
      retry_kind: "capacity",
      gpu: "G4",
    };
  });

  await expect(opBanner).toContainText(/Google 算力紧张，\d+ 秒后自动重试分配 G4（第 9\/10 次）/);
  await expect(opBanner.locator(".co-op-retry-btn")).toHaveCount(0);
  await expect(page.locator(".co-device-retry-btn")).toHaveCount(0);
  await expect(bannerCancel).toBeVisible();
  await expect(bannerCancel).toBeEnabled();
  await expect(cardCancel).toBeVisible();
  await expect(cardCancel).toBeEnabled();

  // Banner cancel stays reachable even when switched to another tab
  await navItem(page, "对外 API").click();
  await expect(bannerCancel).toBeVisible();
  await expect(opBanner.locator(".co-op-retry-btn")).toHaveCount(0);

  // 3) Click Cancel while in-flight (deferred completion): immediately displays cancelling state, then returns cleanly to stopped
  await navItem(page, "远端设备").click();
  await page.evaluate(() => {
    (window as any).__deferStartCancel = true;
  });
  await cardCancel.click();
  await expect(opBanner).toContainText("正在取消 GPU 分配");
  await expect(bannerCancel).toBeDisabled();
  await expect(bannerCancel).toContainText("正在取消…");
  await expect(opBanner.locator(".co-op-retry-btn")).toHaveCount(0);

  await page.evaluate(() => {
    const s = (window as any).__state;
    s.operation = null;
    s.runtime = { state: "stopped" };
  });
  await expect(opBanner).toHaveCount(0);
  await expect(page.getByRole("button", { name: "启动 GPU" })).toBeVisible();
  await expect(
    page.locator(".co-toast.is-info", { hasText: "已取消 GPU 分配" }),
  ).toBeVisible();
  await expect(page.locator(".co-toast.is-error")).toHaveCount(0);

  const actions = await page.evaluate(() =>
    ((window as any).__calls || []).map((c: any) => c.action),
  );
  expect(actions).not.toContain("runtime.start.retry");
  expect(actions).toContain("runtime.start.cancel");
});

test("settings page omits redundant global save bar and renders dedicated About section cleanly across scroll", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 760 });
  await mock(page, true);
  await navItem(page, "设置").click();
  await expect(
    page.getByRole("heading", { name: "设置", exact: true }),
  ).toBeVisible();

  const saveButtons = page.getByRole("button", { name: "保存设置", exact: true });
  const floatingBar = page.locator(".co-settings-floating-bar");

  // 1) At top and while scrolled mid-page: no global save button or floating bottom bar
  await expect(saveButtons).toHaveCount(0);
  await expect(floatingBar).toHaveCount(0);
  await page.evaluate(() => {
    const content = document.querySelector(".co-content") as HTMLElement;
    content.scrollTop = 320;
  });
  await expect(saveButtons).toHaveCount(0);
  await expect(floatingBar).toHaveCount(0);

  // 2) Scroll to the very bottom: dedicated About section renders non-commercial license notice
  //    (without a Help section) cleanly with zero horizontal overflow
  await page.evaluate(() => {
    const content = document.querySelector(".co-content") as HTMLElement;
    content.scrollTop = content.scrollHeight;
  });
  await expect(floatingBar).toHaveCount(0);
  const aboutSection = page.getByTestId("settings-about-section");
  await expect(aboutSection).toBeVisible();
  await expect(aboutSection.locator("#settings-sec-about")).toHaveText("关于");
  const aboutNotice = page.getByTestId("settings-about-noncommercial-notice");
  await expect(aboutNotice).toBeVisible();
  await expect(aboutNotice).toContainText("非商业");
  await expect(page.locator(".co-settings-section-label", { hasText: "帮助" })).toHaveCount(0);
  const layoutMetrics = await page.evaluate(() => ({
    overflowX: document.documentElement.scrollWidth - window.innerWidth,
  }));
  expect(layoutMetrics.overflowX).toBe(0);
});

test("status badge dots stay vertically centered without phantom empty-text gap across themes and locales", async ({
  page,
}) => {
  await mock(page, true);
  await page.goto("/");
  await expect(page.locator(".co-runtime-tag")).toBeVisible();

  const inspectBadge = async (selector: string) =>
    page.evaluate((sel) => {
      const el = document.querySelector(sel) as HTMLElement | null;
      if (!el) return null;
      const rect = el.getBoundingClientRect();
      const centerY = rect.top + rect.height / 2;
      const dot = el.querySelector(".ant-badge-status-dot") as HTMLElement | null;
      const dotRect = dot?.getBoundingClientRect() ?? null;
      const dotCs = dot ? getComputedStyle(dot) : null;
      const statusText = el.querySelector(".ant-badge-status-text") as HTMLElement | null;
      const statusTextCs = statusText ? getComputedStyle(statusText) : null;
      const label = el.querySelector(":scope > span:not(.ant-badge)") as HTMLElement | null;
      const labelRect = label?.getBoundingClientRect() ?? null;
      const tagCs = getComputedStyle(el);
      return {
        dotTop: dotCs?.top ?? null,
        dotWidth: dotCs?.width ?? null,
        dotHeight: dotCs?.height ?? null,
        dotDeltaY: dotRect ? Math.abs(dotRect.top + dotRect.height / 2 - centerY) : null,
        emptyTextDisplay:
          statusText && statusText.textContent === "" ? statusTextCs?.display ?? null : null,
        dotToLabelGap:
          dotRect && labelRect ? Math.round((labelRect.left - dotRect.right) * 10) / 10 : null,
        textBoxTrim: tagCs.textBoxTrim,
      };
    }, selector);

  const zhRuntime = await inspectBadge(".co-runtime-tag");
  expect(zhRuntime).not.toBeNull();
  expect(zhRuntime!.dotTop).toBe("0px");
  expect(zhRuntime!.dotWidth).toBe("6px");
  expect(zhRuntime!.dotHeight).toBe("6px");
  expect(zhRuntime!.dotDeltaY!).toBeLessThanOrEqual(0.5);
  expect(zhRuntime!.emptyTextDisplay).toBe("none");
  expect(zhRuntime!.dotToLabelGap!).toBeGreaterThanOrEqual(4);
  expect(zhRuntime!.dotToLabelGap!).toBeLessThanOrEqual(6);
  expect(zhRuntime!.textBoxTrim).toBe("none");

  const rmLive = await inspectBadge(".co-rm-live-badge");
  expect(rmLive).not.toBeNull();
  expect(rmLive!.dotTop).toBe("0px");
  expect(rmLive!.dotDeltaY!).toBeLessThanOrEqual(0.5);

  await navItem(page, "对外 API").click();
  await expect(page.locator(".co-api-status-tag")).toBeVisible();
  const apiStatus = await inspectBadge(".co-api-status-tag");
  expect(apiStatus).not.toBeNull();
  expect(apiStatus!.dotTop).toBe("0px");
  expect(apiStatus!.dotDeltaY!).toBeLessThanOrEqual(0.5);
  expect(apiStatus!.emptyTextDisplay).toBe("none");
  expect(apiStatus!.dotToLabelGap!).toBeLessThanOrEqual(6);

  // Switch to en-US and toggle theme to verify dynamic CSS-in-JS never regresses alignment
  await page.evaluate(() => {
    document.documentElement.lang = "en-US";
  });
  await page.getByRole("button", { name: /切换到深色模式|切换到浅色模式/ }).click();
  await page.waitForTimeout(150);

  const enApiStatus = await inspectBadge(".co-api-status-tag");
  expect(enApiStatus).not.toBeNull();
  expect(enApiStatus!.dotTop).toBe("0px");
  expect(enApiStatus!.dotDeltaY!).toBeLessThanOrEqual(0.5);
  expect(enApiStatus!.emptyTextDisplay).toBe("none");
  expect(enApiStatus!.textBoxTrim).toBe("trim-both");
});

test("CU consumption trend chart defaults to live 24h, supports calendar date selection, current time return, range drill-down, metric switching, and hover tooltip", async ({
  page,
}) => {
  await mock(page, true);
  const cuCard = page.locator(".co-cu-usage-card");
  await expect(cuCard).toBeVisible();
  await expect(cuCard).toContainText("计算单元消耗走势");
  await expect(cuCard.locator(".co-cu-window-tag")).toContainText("近 24 小时");
  // Default mock has 0.98 + 1.50 = 2.48 CU consumed across the last 24h
  await expect(cuCard.locator(".co-cu-kpi-strip")).toContainText("2.48");

  // Quick-jump icon on BillingCard scrolls to and highlights the CU chart
  await page.locator(".co-bc-trend-btn").click();
  await expect(cuCard).toHaveClass(/is-highlighted/);

  // Hovering on the chart shows tooltip and causes zero horizontal overflow
  const stage = cuCard.locator(".co-cu-plot-stage");
  await stage.scrollIntoViewIfNeeded();
  await stage.hover({ position: { x: 420, y: 100 } });
  await expect(cuCard.locator(".co-cu-tooltip")).toBeVisible();
  await expect(cuCard.locator(".co-cu-tooltip")).toContainText("本时段消耗");
  const overflowOnHover = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflowOnHover).toBe(0);
  await cuCard.locator(".co-cu-title").hover();

  // Switch metrics: 消耗量 -> 消耗速率 -> 余额走势 -> 消耗量
  const metricSeg = cuCard.locator('.ant-segmented[aria-label="切换统计指标"]');
  await segmentedItem(metricSeg, "消耗速率").click();
  await expect(cuCard.locator(".co-cu-rate-stroke")).toBeVisible();
  await segmentedItem(metricSeg, "余额走势").click();
  await expect(cuCard.locator(".co-cu-balance-stroke").first()).toBeVisible();
  await segmentedItem(metricSeg, "消耗量").click();
  await expect(cuCard.locator('.co-cu-bar:not([height="0"])').first()).toBeVisible();
  await expect(cuCard.locator(".co-cu-trend-stroke")).toBeVisible();

  // Open date picker popover, pick yesterday's date, then jump back to current time
  await cuCard.getByTestId("cu-date-trigger").click();
  const cal = page.locator(".co-cu-calendar");
  await expect(cal).toBeVisible();
  const yesterday = await page.evaluate(() => {
    const d = new Date();
    d.setDate(d.getDate() - 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  });
  const yBtn = cal.locator(`button[data-date="${yesterday}"]`);
  if ((await yBtn.count()) > 0) {
    await yBtn.click();
  } else {
    // Yesterday was in previous month
    await cal.locator('button[aria-label="上个月"]').click();
    await cal.locator(`button[data-date="${yesterday}"]`).click();
  }
  await expect(cuCard.locator(".co-cu-window-tag")).toContainText(yesterday);
  await expect(cuCard.getByTestId("cu-now-btn")).toContainText("回到当前");

  // Jump back to live current time (last 24h) and ensure only a single billing.usage RPC is sent (no duplicate fetch)
  const callsBeforeJump = await page.evaluate(
    () => (window as any).__billingUsageCalls.length,
  );
  await cuCard.getByTestId("cu-now-btn").click();
  await expect(cuCard.locator(".co-cu-window-tag")).toContainText("近 24 小时");
  await expect(cuCard.getByTestId("cu-now-btn")).toContainText("当前时间");
  const { callsAfterJump, lastPayload } = await page.evaluate(() => {
    const arr = (window as any).__billingUsageCalls as any[];
    return { callsAfterJump: arr.length, lastPayload: arr[arr.length - 1] };
  });
  expect(callsAfterJump - callsBeforeJump).toBe(1);
  expect(typeof lastPayload?.timezone).toBe("string");
  expect((lastPayload?.timezone || "").length).toBeGreaterThan(0);

  // Switch to Last 7d and verify 7 bars render cleanly
  const rangeSeg = cuCard.locator('.ant-segmented[aria-label="切换时间范围"]');
  await segmentedItem(rangeSeg, "近 7 天").click();
  await expect(cuCard.locator(".co-cu-bar")).toHaveCount(7);

  // Clicking today's bar drills down into that calendar day's hourly breakdown
  const stageBox7d = (await stage.boundingBox())!;
  await stage.click({
    position: {
      x: Math.max(80, Math.round(stageBox7d.width - 36)),
      y: Math.round(stageBox7d.height * 0.5),
    },
  });
  await expect(cuCard.locator(".co-cu-window-tag")).toContainText("全天");
  expect(await cuCard.locator(".co-cu-bar").count()).toBeGreaterThanOrEqual(23);

  // Return to live 24h and verify dark mode + narrow-viewport tooltip containment + zero overflow
  await cuCard.getByTestId("cu-now-btn").click();
  await page.getByRole("button", { name: /切换到深色模式|切换到浅色模式/ }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  const overflowDark = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflowDark).toBe(0);

  await page.setViewportSize({ width: 420, height: 820 });
  await stage.scrollIntoViewIfNeeded();
  const narrowBox = (await stage.boundingBox())!;
  await stage.hover({
    position: {
      x: Math.round(narrowBox.width * 0.52),
      y: Math.round(narrowBox.height * 0.5),
    },
  });
  const cuTooltip = cuCard.locator(".co-cu-tooltip");
  await expect(cuTooltip).toBeVisible();
  await expect
    .poll(async () => {
      const [stageBox, tipBox] = await Promise.all([
        stage.boundingBox(),
        cuTooltip.boundingBox(),
      ]);
      if (!stageBox || !tipBox) return null;
      return {
        withinLeft: tipBox.x >= stageBox.x - 1,
        withinRight: tipBox.x + tipBox.width <= stageBox.x + stageBox.width + 1,
      };
    })
    .toEqual({ withinLeft: true, withinRight: true });
});

test("default GPU selection is G4 across devices, settings, top bar, and model drawer", async ({
  page,
}) => {
  await mock(page, false);

  await expect(page.locator(".co-connection-gpu")).toContainText("预选 G4");
  await expect(antSelect(page, "GPU 型号")).toContainText(
    "G4 · 96 GB 显存（RTX PRO 6000）",
  );

  await navItem(page, "设置").click();
  await expect(antSelect(page, "默认 GPU 型号")).toContainText(
    "G4 · 96 GB 显存（RTX PRO 6000）",
  );

  const drawer = await openApiModelDrawer(page);
  await expect(antSelect(drawer, "按 GPU 显存筛选")).toContainText(
    "G4 · 96 GB",
  );
});

test("auto-update surfaces navbar badge, renders bilingual release notes safely, downloads, and respects active GPU/operation guards", async ({
  page,
}) => {
  const dialogs: string[] = [];
  page.on("dialog", async (dialog) => {
    dialogs.push(dialog.message());
    await dialog.dismiss();
  });

  const notesZh = [
    "### 本次更新",
    "- 新增应用内增量自动更新与签名校验",
    "- 安全测试：<script>alert(1)</script>",
  ].join("\n");
  const notesEn = [
    "### What's New",
    "- Added signed in-app delta auto-update support",
    "- Security test: <script>alert(1)</script>",
  ].join("\n");
  const notesRaw = `${notesZh}\n\n---\n\n${notesEn}`;

  await page.addInitScript(
    ({ notesRaw, notesZh, notesEn }) => {
      (window as any).__initialUpdateState = {
        status: "available",
        current_version: "0.1.6",
        available_version: "0.1.7",
        is_prerelease: false,
        release_date: "2026-11-24T00:00:00Z",
        release_url:
          "https://github.com/luolongfei/ColabOne/releases/tag/v0.1.7",
        notes_raw: notesRaw,
        notes_zh: notesZh,
        notes_en: notesEn,
        can_self_update: true,
        disabled_reason: "",
        auto_check: true,
        include_prerelease: false,
        last_checked_at: Math.floor(Date.now() / 1000) - 120,
      };
    },
    { notesRaw, notesZh, notesEn },
  );

  await mock(page, true);

  const versionBtn = page.getByTestId("nav-version-btn");
  const versionDot = page.getByTestId("nav-update-dot");
  await expect(versionBtn).toBeVisible();
  await expect(versionDot).toBeVisible();
  await expect(page.getByTestId("nav-update-pill")).toHaveCount(0);

  await versionBtn.click();
  // Opening the update popover must keep the red dot visible while the update remains uninstalled.
  await expect(versionDot).toBeVisible();
  const modal = page.getByTestId("update-modal");
  await expect(modal).toBeVisible();
  // Anchored compact popover under the version badge (no full-page dimmed modal backdrop).
  // Poll geometry until Ant Design Vue's vc-align finishes positioning the portal below the trigger.
  await expect(page.locator(".ant-modal-mask")).toHaveCount(0);
  await expect
    .poll(async () => {
      const [btnBox, popBox] = await Promise.all([
        versionBtn.boundingBox(),
        modal.boundingBox(),
      ]);
      if (!btnBox || !popBox) return null;
      return {
        widthOk: popBox.width <= 420,
        belowTrigger: popBox.y >= btnBox.y + btnBox.height - 2,
        closeBelow: popBox.y - (btnBox.y + btnBox.height) < 28,
        leftAligned: Math.abs(popBox.x - btnBox.x) < 48,
      };
    })
    .toEqual({
      widthOk: true,
      belowTrigger: true,
      closeBelow: true,
      leftAligned: true,
    });
  await expect(modal).toContainText("v0.1.6 至 v0.1.7");

  // Chinese notes render by default; attempted script tag renders as literal text with zero XSS.
  const notesBody = modal.getByTestId("update-notes-body");
  await expect(notesBody).toContainText("新增应用内增量自动更新与签名校验");
  await expect(notesBody).toContainText("<script>alert(1)</script>");
  await expect(notesBody).not.toContainText(
    "Added signed in-app delta auto-update support",
  );
  await expect(modal.locator("script")).toHaveCount(0);
  expect(dialogs).toEqual([]);

  // Toggling full bilingual notes displays both Chinese and English sections safely.
  await modal.getByRole("button", { name: "查看中英完整原文" }).click();
  await expect(notesBody).toContainText("新增应用内增量自动更新与签名校验");
  await expect(notesBody).toContainText(
    "Added signed in-app delta auto-update support",
  );
  await expect(modal.locator("script")).toHaveCount(0);
  expect(dialogs).toEqual([]);

  // Active GPU notice reassures the user that restarting the desktop client keeps the remote GPU alive.
  await expect(modal).toContainText("不会停止正在运行的远端 GPU");

  // Dismiss modal without updating: red dot must remain visible until updated or skipped.
  await modal.getByRole("button", { name: "稍后提醒" }).click();
  await expect(modal).toBeHidden();
  await expect(versionDot).toBeVisible();

  await navItem(page, "设置").click();
  const updateRow = page.getByTestId("settings-update-row");
  await updateRow.scrollIntoViewIfNeeded();
  await expect(updateRow).toBeVisible();
  await expect(updateRow).toContainText("有新版本 v0.1.7");

  const autoCheckSwitch = updateRow.getByTestId(
    "settings-update-auto-check-switch",
  );
  const prereleaseSwitch = updateRow.getByTestId(
    "settings-update-prerelease-switch",
  );
  await expect(autoCheckSwitch).toHaveAttribute("aria-checked", "true");
  await expect(prereleaseSwitch).toHaveAttribute("aria-checked", "false");

  await autoCheckSwitch.click();
  await expect(autoCheckSwitch).toHaveAttribute("aria-checked", "false");
  await expect(prereleaseSwitch).toBeEnabled();
  await prereleaseSwitch.click();
  await expect(prereleaseSwitch).toHaveAttribute("aria-checked", "true");

  const prefCalls = await page.evaluate(() =>
    (window as any).__updateCalls.filter((c: any) => c.method === "prefs"),
  );
  expect(prefCalls).toEqual([
    { method: "prefs", autoCheck: false, includePrerelease: false },
    { method: "prefs", autoCheck: false, includePrerelease: true },
  ]);

  // Clicking the Settings action button opens the anchored popover, and Escape dismisses it cleanly.
  await updateRow.getByTestId("settings-update-now-btn").click();
  await expect(modal).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(modal).toBeHidden();

  // Reopen update popover from version badge, install update, verify ready_to_restart + active operation guard + relaunch.
  await versionBtn.click();
  await expect(modal).toBeVisible();

  const installBtn = page.getByTestId("update-install-btn");
  await expect(installBtn).toBeVisible();
  await installBtn.click();

  const relaunchBtn = page.getByTestId("update-relaunch-btn");
  await expect(relaunchBtn).toBeVisible();
  await expect(relaunchBtn).toBeEnabled();
  await expect(modal).toContainText("更新已就绪");
  await expect(versionDot).toHaveCount(0);
  await expect(versionBtn).toContainText("重启更新");

  // Active local operation disables relaunch and warns the user until it finishes.
  await page.evaluate(() => {
    (window as any).__state.operation = {
      kind: "runtime_start",
      title: "部署远端管理服务",
      running: true,
    };
  });
  await expect(modal).toContainText("当前有正在执行的本地操作");
  await expect(relaunchBtn).toBeDisabled();

  // Clearing the active operation re-enables relaunch and invokes RelaunchForUpdate.
  await page.evaluate(() => {
    (window as any).__state.operation = null;
  });
  await expect(relaunchBtn).toBeEnabled();
  await relaunchBtn.click();

  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as any).__updateCalls.map((c: any) => c.method),
      ),
    )
    .toContain("relaunch");

  const updateCalls = await page.evaluate(() => (window as any).__updateCalls);
  expect(updateCalls).toContainEqual({ method: "install" });
  expect(updateCalls).toContainEqual({ method: "relaunch" });
});

test("auto-update read-only fallback opens GitHub Releases and skip version suppresses badge", async ({
  page,
}) => {
  const releaseUrl =
    "https://github.com/luolongfei/ColabOne/releases/tag/v0.1.7";

  await page.addInitScript(
    ({ releaseUrl }) => {
      (window as any).__initialUpdateState = {
        status: "available",
        current_version: "0.1.6",
        available_version: "0.1.7",
        is_prerelease: false,
        release_date: "2026-11-24T00:00:00Z",
        release_url: releaseUrl,
        notes_raw: "### 更新\n- 修复若干已知问题",
        notes_zh: "### 更新\n- 修复若干已知问题",
        notes_en: "### Changes\n- Fixed several issues",
        can_self_update: false,
        disabled_reason: "read_only_install",
        auto_check: true,
        include_prerelease: false,
        last_checked_at: Math.floor(Date.now() / 1000) - 60,
      };
    },
    { releaseUrl },
  );

  await mock(page, false);

  const versionBtn = page.getByTestId("nav-version-btn");
  const versionDot = page.getByTestId("nav-update-dot");
  await expect(versionBtn).toBeVisible();
  await expect(versionDot).toBeVisible();

  await versionBtn.click();
  await expect(versionDot).toBeVisible();
  const modal = page.getByTestId("update-modal");
  await expect(modal).toBeVisible();
  await expect(modal).toContainText("当前安装目录缺少写入权限");
  await expect(page.getByTestId("update-install-btn")).toHaveCount(0);

  const manualBtn = page.getByTestId("update-manual-btn");
  await expect(manualBtn).toBeVisible();
  await manualBtn.click();

  await expect
    .poll(() => page.evaluate(() => (window as any).__openedUrls))
    .toEqual([releaseUrl]);

  const skipBtn = page.getByTestId("update-skip-btn");
  await expect(skipBtn).toBeVisible();
  await skipBtn.click();

  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as any).__updateCalls.filter((c: any) => c.method === "skip"),
      ),
    )
    .toEqual([{ method: "skip", version: "0.1.7" }]);

  await expect(modal).toBeHidden();
  await expect(versionDot).toHaveCount(0);
  await expect(page.getByTestId("nav-update-pill")).toHaveCount(0);
  await expect(versionBtn).not.toContainText("重启更新");

  // Manually viewing a skipped version must not bring the red dot back.
  await page.evaluate(() => {
    (window as any).__emitMyGoEvent("colabone-update", {
      status: "available",
      current_version: "0.1.6",
      available_version: "0.1.7",
      skipped_version: "0.1.7",
      can_self_update: false,
      disabled_reason: "read_only_install",
      auto_check: true,
      include_prerelease: false,
    });
  });
  await expect(versionDot).toHaveCount(0);

  // A subsequent newer release brings the red dot back and keeps it visible until updated or skipped.
  await page.evaluate(() => {
    (window as any).__emitMyGoEvent("colabone-update", {
      status: "available",
      current_version: "0.1.6",
      available_version: "0.1.8",
      skipped_version: "0.1.7",
      can_self_update: true,
      auto_check: true,
      include_prerelease: false,
    });
  });
  await expect(versionDot).toBeVisible();
  await versionBtn.click();
  await expect(versionDot).toBeVisible();
});

test("clicking navbar version badge immediately auto-checks for updates and switches footer action to check again", async ({
  page,
}) => {
  await page.addInitScript(() => {
    (window as any).__initialUpdateState = {
      status: "up_to_date",
      current_version: "0.1.6",
      available_version: "",
      can_self_update: true,
      disabled_reason: "",
      auto_check: true,
      include_prerelease: false,
      last_checked_at: Math.floor(Date.now() / 1000) - 3600,
    };
    const pendingResolvers: Array<() => void> = [];
    (window as any).__resolveNextUpdateCheck = () => {
      const fn = pendingResolvers.shift();
      if (fn) fn();
    };
    (window as any).__onCheckForUpdate = (
      _manual: boolean,
      updateState: any,
    ) =>
      new Promise((resolve) => {
        pendingResolvers.push(() => {
          updateState.status = "up_to_date";
          updateState.last_checked_at = Math.floor(Date.now() / 1000);
          const next = { ...updateState };
          (window as any).__emitMyGoEvent("colabone-update", next);
          resolve(next);
        });
      });
  });

  await mock(page, false);

  const versionBtn = page.getByTestId("nav-version-btn");
  await expect(versionBtn).toBeVisible();

  await versionBtn.click();
  const modal = page.getByTestId("update-modal");
  await expect(modal).toBeVisible();

  // Immediately triggers an update check and shows checking state without flashing stale up-to-date state.
  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as any).__updateCalls.filter((c: any) => c.method === "check"),
      ),
    )
    .toEqual([{ method: "check", manual: true }]);
  await expect(modal.getByTestId("update-checking-status")).toBeVisible();
  const checkBtn = modal.getByTestId("update-check-btn");
  await expect(checkBtn).toBeDisabled();
  await expect(checkBtn).toHaveAttribute("aria-label", /正在检查/);

  // Once the check finishes as up-to-date, the minimalist hero displays "已是最新版本" and "查看发布",
  // and the top-right refresh button becomes enabled for checking again.
  await page.evaluate(() => (window as any).__resolveNextUpdateCheck());
  await expect(modal).toContainText("当前版本");
  await expect(modal).toContainText("v0.1.6");
  await expect(modal).toContainText("已是最新版本");
  await expect(modal.getByTestId("update-releases-link")).toContainText(
    "查看发布",
  );
  await expect(checkBtn).toBeEnabled();
  await expect(checkBtn).toHaveAttribute("aria-label", "再次检测");

  // Clicking the refresh icon triggers another check and returns cleanly when finished.
  await checkBtn.click();
  await expect
    .poll(() =>
      page.evaluate(
        () =>
          (window as any).__updateCalls.filter((c: any) => c.method === "check")
            .length,
      ),
    )
    .toBe(2);
  await expect(modal.getByTestId("update-checking-status")).toBeVisible();
  await expect(checkBtn).toBeDisabled();

  await page.evaluate(() => (window as any).__resolveNextUpdateCheck());
  await expect(modal).toContainText("已是最新版本");
  await expect(checkBtn).toBeEnabled();
  await expect(checkBtn).toHaveAttribute("aria-label", "再次检测");

  // Closing the popover while a check is still in flight keeps it closed if the result is up-to-date.
  await page.keyboard.press("Escape");
  await expect(modal).toBeHidden();
  await versionBtn.click();
  await expect(modal).toBeVisible();
  await expect
    .poll(() =>
      page.evaluate(
        () =>
          (window as any).__updateCalls.filter((c: any) => c.method === "check")
            .length,
      ),
    )
    .toBe(3);
  await page.keyboard.press("Escape");
  await expect(modal).toBeHidden();
  await page.evaluate(() => (window as any).__resolveNextUpdateCheck());
  await expect(modal).toBeHidden();
});

test("version rollback expands recent 3 releases, handles signed downgrade, manual fallback, and cancel restore", async ({
  page,
}) => {
  await page.addInitScript(() => {
    (window as any).__initialUpdateState = {
      status: "up_to_date",
      current_version: "0.2.24",
      available_version: "",
      can_self_update: true,
      disabled_reason: "",
      auto_check: true,
      include_prerelease: false,
      last_checked_at: Math.floor(Date.now() / 1000) - 60,
    };
    (window as any).__initialRollbackVersions = [
      {
        version: "0.2.23",
        tag: "v0.2.23",
        release_date: "2026-11-18T00:00:00Z",
        release_url:
          "https://github.com/luolongfei/ColabOne/releases/tag/v0.2.23",
        is_prerelease: false,
        can_rollback: true,
      },
      {
        version: "0.2.22",
        tag: "v0.2.22",
        release_date: "2026-11-17T00:00:00Z",
        release_url:
          "https://github.com/luolongfei/ColabOne/releases/tag/v0.2.22",
        is_prerelease: false,
        can_rollback: true,
      },
      {
        version: "0.2.21",
        tag: "v0.2.21",
        release_date: "2026-11-11T00:00:00Z",
        release_url:
          "https://github.com/luolongfei/ColabOne/releases/tag/v0.2.21",
        is_prerelease: false,
        can_rollback: false,
      },
    ];
    let rollbackCalls = 0;
    (window as any).__onStartUpdateRollback = (
      version: string,
      updateState: any,
    ) => {
      rollbackCalls += 1;
      if (rollbackCalls === 1) {
        updateState.status = "downloading";
        updateState.is_rollback = true;
        updateState.available_version = version;
        updateState.progress_percent = 35;
        updateState.downloaded_bytes = 3_500_000;
        updateState.total_bytes = 10_000_000;
        updateState.speed_bps = 1_500_000;
        const next = { ...updateState };
        (window as any).__emitMyGoEvent("colabone-update", next);
        return next;
      }
      updateState.status = "ready_to_restart";
      updateState.is_rollback = true;
      updateState.available_version = version;
      updateState.progress_percent = 100;
      const next = { ...updateState };
      (window as any).__emitMyGoEvent("colabone-update", next);
      return next;
    };
  });

  await mock(page, false);

  const versionBtn = page.getByTestId("nav-version-btn");
  await versionBtn.click();
  const modal = page.getByTestId("update-modal");
  await expect(modal).toBeVisible();
  await expect(modal).toContainText("v0.2.24");
  await expect(modal).toContainText("已是最新版本");

  // Expand collapsible "版本回退" panel and verify the 3 historical releases & dates.
  const rollbackToggle = modal.getByTestId("update-rollback-toggle");
  await expect(rollbackToggle).toBeVisible();
  await rollbackToggle.click();

  const rollbackPanel = modal.getByTestId("update-rollback-panel");
  await expect(rollbackPanel).toBeVisible();
  await expect(rollbackPanel).toContainText("选择要回退到的版本（近 3 个版本）");

  const opt23 = rollbackPanel.getByTestId("update-rollback-option-0.2.23");
  const opt22 = rollbackPanel.getByTestId("update-rollback-option-0.2.22");
  const opt21 = rollbackPanel.getByTestId("update-rollback-option-0.2.21");
  await expect(opt23).toContainText("v0.2.23");
  await expect(opt23).toContainText("2026/11/18");
  await expect(opt22).toContainText("2026/11/17");
  await expect(opt21).toContainText("2026/11/11");

  // Selecting an unsigned / non-self-rollbackable version offers manual GitHub download.
  await opt21.click();
  await expect(opt21).toHaveAttribute("aria-checked", "true");
  const manualRollbackBtn = rollbackPanel.getByTestId(
    "update-rollback-manual-btn",
  );
  await expect(manualRollbackBtn).toContainText("前往 GitHub 下载 v0.2.21");
  await manualRollbackBtn.click();
  await expect
    .poll(() => page.evaluate(() => (window as any).__openedUrls))
    .toEqual(["https://github.com/luolongfei/ColabOne/releases/tag/v0.2.21"]);

  // Selecting a signed version starts rollback download; cancelling restores cleanly to up-to-date.
  await opt23.click();
  const confirmBtn = rollbackPanel.getByTestId("update-rollback-confirm-btn");
  await expect(confirmBtn).toContainText("回退至 v0.2.23");
  await confirmBtn.click();

  await expect(modal).toContainText("正在下载回退版本 v0.2.23");
  await expect(versionBtn).toContainText("回退中 35%");
  await modal.getByTestId("update-cancel-btn").click();
  await expect(modal).toContainText("已是最新版本");
  await expect(modal.getByTestId("update-rollback-toggle")).toBeVisible();

  // Triggering rollback again completes to ready_to_restart with rollback restart CTA.
  await opt23.click();
  await rollbackPanel.getByTestId("update-rollback-confirm-btn").click();
  await expect(modal).toContainText("回退已就绪");
  await expect(modal).toContainText("重启客户端后即可回退到此版本");
  await expect(versionBtn).toContainText("重启回退");

  const relaunchBtn = modal.getByTestId("update-relaunch-btn");
  await expect(relaunchBtn).toContainText("立即重启完成回退");
  await relaunchBtn.click();

  const calls = await page.evaluate(() => (window as any).__updateCalls);
  expect(calls).toContainEqual({ method: "rollback", version: "0.2.23" });
  expect(calls).toContainEqual({ method: "relaunch" });
});

test("close window prompt defaults to quit, supports remember choice, and syncs with Settings", async ({
  page,
}) => {
  await mock(page, true);
  await expect(navItem(page, "设置")).toBeVisible();

  // Trigger native close-window request event (as sent by taskbar "Close window" or titlebar X).
  await page.evaluate(() => {
    (window as any).__emitMyGoEvent("colabone-close-request", {
      default_choice: "quit",
      can_background: true,
    });
  });

  const modal = page.getByTestId("close-modal");
  await expect(modal).toBeVisible();
  const quitOption = modal.getByTestId("close-option-quit");
  const bgOption = modal.getByTestId("close-option-background");
  const confirmBtn = modal.getByTestId("close-confirm-btn");
  const cancelBtn = modal.getByTestId("close-cancel-btn");
  const rememberBox = modal.getByTestId("close-remember-checkbox");

  // Quit is selected by default with clear "默认" badge and matching primary action label.
  await expect(quitOption).toHaveAttribute("aria-checked", "true");
  await expect(bgOption).toHaveAttribute("aria-checked", "false");
  await expect(quitOption).toContainText("默认");
  await expect(confirmBtn).toContainText("直接退出");

  // Active local operation shows warning only while Quit is selected.
  await page.evaluate(() => {
    (window as any).__state.operation = {
      kind: "runtime_start",
      title: "部署远端管理服务",
      running: true,
    };
  });
  await expect(modal).toContainText("直接退出会中断本地进度");
  await bgOption.click();
  await expect(bgOption).toHaveAttribute("aria-checked", "true");
  await expect(confirmBtn).toContainText("后台运行");
  await expect(modal).not.toContainText("直接退出会中断本地进度");

  // Cancel closes modal without dispatching ResolveCloseRequest.
  await cancelBtn.click();
  await expect(modal).toBeHidden();
  expect(
    await page.evaluate(() => (window as any).__closeBehaviorCalls.length),
  ).toBe(0);

  // Re-trigger close prompt: resets back to default Quit + unchecked Remember.
  await page.evaluate(() => {
    (window as any).__state.operation = null;
    (window as any).__emitMyGoEvent("colabone-close-request", {
      default_choice: "quit",
      can_background: true,
    });
  });
  await expect(modal).toBeVisible();
  await expect(quitOption).toHaveAttribute("aria-checked", "true");
  await expect(rememberBox).not.toBeChecked();

  // Select Background + check "记住我的选择" and confirm.
  await bgOption.click();
  await rememberBox.check();
  await confirmBtn.click();
  await expect(modal).toBeHidden();

  await expect
    .poll(() => page.evaluate(() => (window as any).__closeBehaviorCalls))
    .toEqual([{ method: "resolve", action: "background", remember: true }]);

  // Open Settings / Desktop & About: close behavior segmented control reflects remembered "后台运行".
  await navItem(page, "设置").click();
  const row = page.getByTestId("settings-close-behavior-row");
  await row.scrollIntoViewIfNeeded();
  await expect(row).toBeVisible();
  const seg = row.getByTestId("settings-close-behavior-segmented");
  await expect(seg.locator(".ant-segmented-item-selected")).toContainText(
    "后台运行",
  );

  // User can change close behavior anytime in Settings (to Quit and back to Ask).
  await segmentedItem(seg, "直接退出").click();
  await expect(seg.locator(".ant-segmented-item-selected")).toContainText(
    "直接退出",
  );
  await segmentedItem(seg, "每次询问").click();
  await expect(seg.locator(".ant-segmented-item-selected")).toContainText(
    "每次询问",
  );

  const setCalls = await page.evaluate(() =>
    (window as any).__closeBehaviorCalls.filter((c: any) => c.method === "set"),
  );
  expect(setCalls).toEqual([
    { method: "set", behavior: "quit" },
    { method: "set", behavior: "ask" },
  ]);

  // Confirm default Quit directly from modal without remembering (and test keyboard navigation + Escape guard + dark mode).
  await page.evaluate(() => {
    (window as any).__emitMyGoEvent("colabone-close-request", {
      default_choice: "quit",
      can_background: true,
    });
  });
  await expect(modal).toBeVisible();
  await expect(quitOption).toHaveAttribute("aria-checked", "true");
  await expect(quitOption).toHaveAttribute("tabindex", "0");
  await expect(bgOption).toHaveAttribute("tabindex", "-1");

  // Pressing Alt+1 while the close modal is open must NOT switch pages underneath.
  await page.keyboard.press("Alt+1");
  await expect(page.getByTestId("settings-close-behavior-row")).toBeVisible();

  // Roving-tabindex keyboard navigation moves both aria-checked and real DOM focus.
  await quitOption.focus();
  await expect(quitOption).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(bgOption).toHaveAttribute("aria-checked", "true");
  await expect(bgOption).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(quitOption).toHaveAttribute("aria-checked", "true");
  await expect(quitOption).toBeFocused();

  // Dark mode + zero horizontal overflow with modal open.
  const overflowModal = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflowModal).toBe(0);

  // Pressing Enter on the focused Quit radio option confirms immediately.
  await page.keyboard.press("Enter");
  await expect(modal).toBeHidden();

  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as any).__closeBehaviorCalls.filter(
          (c: any) => c.method === "resolve",
        ),
      ),
    )
    .toEqual([
      { method: "resolve", action: "background", remember: true },
      { method: "resolve", action: "quit", remember: false },
    ]);
});

test("privacy mask blurs personal info across Devices, API, ComfyUI, Settings, and Logs while keeping CU balance and real clipboard copy", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const st = (window as any).__state;
    st.account.email = "alex.chen@gmail.com";
    st.account.balance = 1975.28;
    st.api_settings = {
      mode: "named",
      domain: "https://colabone.acme.dev",
      has_token: true,
      has_key: true,
    };
    st.runtime.public_api = {
      state: "ready",
      enabled: true,
      mode: "named",
      url: "https://colabone.acme.dev",
      error: "",
      streaming: true,
      checked_at: Date.now() / 1000,
      requests: 3,
      active: 0,
      completed: 3,
      failed: 0,
      last_request: Date.now() / 1000,
    };
    st.comfy_canvas_settings = {
      mode: "named",
      domain: "comfy.acme.dev",
      has_token: true,
    };
    st.runtime.comfyui.running = true;
    st.runtime.comfyui.state = "ready";
    st.runtime.comfyui.canvas = {
      state: "ready",
      enabled: true,
      mode: "named",
      url: "https://comfy.acme.dev/?colabone_auth=secret",
      error: "",
      checked_at: Date.now() / 1000,
      active_connections: 1,
    };
    st.assign_proxy_settings = {
      enabled: true,
      has_proxy: true,
      masked_url: "socks5://***@10.24.0.8:1080",
      has_auth: true,
    };
    st.settings.assign_proxy_enabled = true;
    st.logs = [
      {
        id: 101,
        time: Date.now() / 1000 - 30,
        source: "登录",
        level: "info",
        message: "请在浏览器中使用 alex.chen@gmail.com 勾选全部云盘权限并点击允许（仅本实例确认一次）",
      },
      {
        id: 102,
        time: Date.now() / 1000 - 20,
        source: "云盘",
        level: "info",
        message: "已确认免弹窗云盘配额项目 (colabone-proj-8891)，后续所有实例免弹窗自动挂载",
      },
      {
        id: 103,
        time: Date.now() / 1000 - 10,
        source: "设置",
        level: "info",
        message: "已保存分配代理（socks5://***@10.24.0.8:1080）",
      },
      {
        id: 104,
        time: Date.now() / 1000 - 5,
        source: "API",
        level: "info",
        message: "对外 API 已就绪：https://colabone.acme.dev/v1",
      },
    ];
  });

  // Wait for updated snapshot to render on Devices page (initially unmasked).
  const billingSub = page.getByTestId("billing-account-subtitle");
  await expect(billingSub).toContainText("alex.chen@gmail.com");
  await expect(page.locator(".co-billing-card")).toContainText("1975.28");

  const privacyBtn = page.getByTestId("nav-privacy-toggle");
  await expect(privacyBtn).toHaveAttribute("aria-pressed", "false");

  // 1. Enable privacy mask via topbar quick toggle.
  await privacyBtn.click();
  await expect(privacyBtn).toHaveAttribute("aria-pressed", "true");
  await expect(privacyBtn).toHaveClass(/is-active/);

  // Devices page: email is frosted-masked with zero real characters in DOM text or title, while CU balance stays visible.
  const billingMask = billingSub.locator('[data-privacy-masked="true"]');
  await expect(billingMask).toBeVisible();
  await expect(billingSub).not.toContainText("alex.chen");
  await expect(billingSub).not.toContainText("gmail.com");
  expect(await billingSub.getAttribute("title")).toBeNull();
  await expect(page.locator(".co-billing-card")).toContainText("1975.28");

  // Hovering the mosaic automatically reveals the original email, preserves min-width (no shrink flicker),
  // collapses on window blur, and re-masks when the pointer moves away without ever flashing synthetic glyphs.
  const waitForGlyphsVisible = async (mask: ReturnType<typeof page.locator>) => {
    await expect
      .poll(async () =>
        mask.locator(".co-privacy-mask-glyphs").evaluate((el) => {
          const style = window.getComputedStyle(el);
          return style.color !== "rgba(0, 0, 0, 0)" && Number(style.opacity) > 0.9;
        }),
      )
      .toBe(true);
  };
  const assertGlyphsImmediatelyHidden = async (mask: ReturnType<typeof page.locator>) => {
    const state = await mask.locator(".co-privacy-mask-glyphs").evaluate((el) => {
      const style = window.getComputedStyle(el);
      const running = el
        .getAnimations()
        .filter((anim) => anim.playState === "running")
        .map((anim) => (anim as CSSTransition).transitionProperty ?? anim.animationName ?? "unknown");
      return {
        color: style.color,
        opacity: style.opacity,
        running,
      };
    });
    expect(state.color).toBe("rgba(0, 0, 0, 0)");
    expect(Number(state.opacity)).toBe(0);
    expect(state.running).toEqual([]);
  };

  const preHoverBox = (await billingMask.boundingBox())!;
  await billingMask.hover();
  await expect(billingMask).toHaveAttribute("data-privacy-peeking", "true");
  await expect(billingSub).toContainText("alex.chen@gmail.com");
  await waitForGlyphsVisible(billingMask);
  const peekingBox = (await billingMask.boundingBox())!;
  expect(peekingBox.width).toBeGreaterThanOrEqual(Math.floor(preHoverBox.width));
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  await expect(billingMask).not.toHaveAttribute("data-privacy-peeking", "true");
  await expect(billingSub).not.toContainText("alex.chen");
  await assertGlyphsImmediatelyHidden(billingMask);
  await page.mouse.move(10, 10);
  await billingMask.hover();
  await expect(billingSub).toContainText("alex.chen@gmail.com");
  await waitForGlyphsVisible(billingMask);
  await page.mouse.move(10, 10);
  await expect(billingMask).not.toHaveAttribute("data-privacy-peeking", "true");
  await expect(billingSub).not.toContainText("alex.chen");
  await assertGlyphsImmediatelyHidden(billingMask);

  // 2. Public API page: domain input is masked (never readonly), Base URL & code block blur ONLY the personal domain,
  //    hovering each mosaic peeks the original value, and Copy Base URL / Copy Code always copy real values.
  await navItem(page, "对外 API").click();
  const domainInput = page.locator("#api-domain");
  await expect(domainInput).not.toHaveAttribute("readonly", "");
  const maskedDomainVal = await domainInput.inputValue();
  expect(maskedDomainVal.startsWith("https://")).toBe(true);
  expect(maskedDomainVal).not.toContain("colabone.acme.dev");

  // Hovering the API domain input host reveals the real domain even while the input is disabled,
  // and moving the pointer away hides the synthetic input value immediately without a color fade flash.
  await domainInput.locator("..").hover();
  await expect(domainInput).toHaveValue("https://colabone.acme.dev");
  await expect
    .poll(async () =>
      domainInput.evaluate((el) => window.getComputedStyle(el).color !== "rgba(0, 0, 0, 0)"),
    )
    .toBe(true);
  await page.mouse.move(10, 10);
  expect(await domainInput.inputValue()).not.toContain("colabone.acme.dev");
  const maskedInputState = await domainInput.evaluate((el) => {
    const style = window.getComputedStyle(el);
    const running = el
      .getAnimations()
      .filter((anim) => anim.playState === "running")
      .map((anim) => (anim as CSSTransition).transitionProperty ?? anim.animationName ?? "unknown")
      .filter((prop) => prop === "color" || prop === "-webkit-text-fill-color" || prop === "caret-color");
    return {
      color: style.color,
      textFillColor: style.getPropertyValue("-webkit-text-fill-color"),
      running,
    };
  });
  expect(maskedInputState.color).toBe("rgba(0, 0, 0, 0)");
  expect(maskedInputState.textFillColor).toBe("rgba(0, 0, 0, 0)");
  expect(maskedInputState.running).toEqual([]);

  const baseUrlEl = page.getByTestId("api-base-url");
  const baseUrlMask = baseUrlEl.locator('[data-privacy-masked="true"]');
  await expect(baseUrlMask).toBeVisible();
  await expect(baseUrlEl).toContainText("https://");
  await expect(baseUrlEl).toContainText("/v1");
  await expect(baseUrlEl).not.toContainText("colabone.acme.dev");
  await baseUrlMask.hover();
  await expect(baseUrlEl).toContainText("https://colabone.acme.dev/v1");
  await waitForGlyphsVisible(baseUrlMask);
  await page.mouse.move(10, 10);
  await expect(baseUrlEl).not.toContainText("colabone.acme.dev");
  await assertGlyphsImmediatelyHidden(baseUrlMask);

  const codeBlock = page.locator(".co-api-code-block");
  const codeMask = codeBlock.locator('[data-privacy-masked="true"]');
  await expect(codeMask).toBeVisible();
  await expect(codeBlock).toContainText("https://");
  await expect(codeBlock).toContainText("/v1/chat/completions");
  await expect(codeBlock).not.toContainText("colabone.acme.dev");
  await codeMask.hover();
  await expect(codeMask).toHaveAttribute("data-privacy-peeking", "true");
  await expect(codeBlock).toContainText("https://colabone.acme.dev/v1/chat/completions");
  await waitForGlyphsVisible(codeMask);
  // Telemetry poll updates with unchanged domains must NOT drop an active hover peek.
  await page.evaluate(() => {
    (window as any).__state.runtime.gpu.used_mib += 64;
  });
  await page.waitForTimeout(1100);
  await expect(codeMask).toHaveAttribute("data-privacy-peeking", "true");
  await expect(codeBlock).toContainText("https://colabone.acme.dev/v1/chat/completions");
  await page.mouse.move(10, 10);
  await expect(codeBlock).not.toContainText("colabone.acme.dev");
  await assertGlyphsImmediatelyHidden(codeMask);

  // Auto-repeated Ctrl+Shift+M keydown events must be ignored (no rapid flicker).
  await page.evaluate(() => {
    window.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "M",
        code: "KeyM",
        ctrlKey: true,
        shiftKey: true,
        repeat: true,
        bubbles: true,
      }),
    );
  });
  await expect(privacyBtn).toHaveAttribute("aria-pressed", "true");

  // Copy Base URL & Copy Code still write the real URL to clipboard.
  await page.getByRole("button", { name: "复制 API 地址" }).click();
  await expect
    .poll(() => page.evaluate(() => (window as any).__clipboard))
    .toBe("https://colabone.acme.dev/v1");

  await page.getByRole("button", { name: "复制代码" }).click();
  await expect
    .poll(() => page.evaluate(() => (window as any).__clipboard))
    .toContain("https://colabone.acme.dev/v1/chat/completions");

  // Temporarily turn mask OFF via Ctrl+Shift+M, reveal API key, then turn mask back ON -> API key auto-collapses.
  await page.keyboard.press("Control+Shift+M");
  await expect(privacyBtn).toHaveAttribute("aria-pressed", "false");
  await expect(domainInput).toHaveValue("https://colabone.acme.dev");
  await page.getByRole("button", { name: "显示 API 密钥" }).click();
  await expect(page.locator(".co-api-access")).toContainText("sk-test-privacy-key-999");
  await privacyBtn.click();
  await expect(privacyBtn).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".co-api-access")).not.toContainText("sk-test-privacy-key-999");

  // 3. ComfyUI Canvas tab: canvas domain input and public host are masked (never readonly).
  await navItem(page, "ComfyUI").click();
  await page.getByRole("tab", { name: /原生画布/ }).click();
  const canvasDomainInput = page.locator("#comfy-canvas-domain");
  await expect(canvasDomainInput).not.toHaveAttribute("readonly", "");
  expect(await canvasDomainInput.inputValue()).not.toContain("comfy.acme.dev");
  const canvasHostEl = page.getByTestId("comfy-canvas-public-host");
  const canvasHostMask = canvasHostEl.locator('[data-privacy-masked="true"]');
  await expect(canvasHostMask).toBeVisible();
  await expect(canvasHostEl).not.toContainText("comfy.acme.dev");
  await canvasHostMask.hover();
  await expect(canvasHostEl).toContainText("comfy.acme.dev");
  await page.mouse.move(10, 10);
  await expect(canvasHostEl).not.toContainText("comfy.acme.dev");

  // 4. Logs drawer: emails, quota project IDs, proxy IPs, and custom domains are masked visually,
  //    hovering a mosaic peeks its original value, and Copy Logs copies the real text.
  await page.locator(".co-logs-trigger").click();
  const logFeed = page.locator(".co-log-feed");
  await expect(logFeed).toBeVisible();
  await expect(logFeed).not.toContainText("alex.chen@gmail.com");
  await expect(logFeed).not.toContainText("colabone-proj-8891");
  await expect(logFeed).not.toContainText("10.24.0.8");
  await expect(logFeed).not.toContainText("colabone.acme.dev");
  expect(await logFeed.locator('[data-privacy-masked="true"]').count()).toBeGreaterThanOrEqual(4);
  const firstLogMask = logFeed.locator('[data-privacy-masked="true"]').first();
  await firstLogMask.hover();
  await expect(logFeed).toContainText("alex.chen@gmail.com");
  await page.mouse.move(10, 10);
  await expect(logFeed).not.toContainText("alex.chen@gmail.com");

  await page.getByRole("button", { name: "复制日志" }).click();
  await expect
    .poll(() => page.evaluate(() => (window as any).__clipboard))
    .toContain("alex.chen@gmail.com");
  await page.locator(".co-logs-trigger").click();

  // 5. Settings page: email masked, expanded proxy hides masked_url IP, and startup default is decoupled from current session.
  await navItem(page, "设置").click();
  const googleRow = page.locator(".co-settings-row").first();
  await expect(googleRow.locator('[data-privacy-masked="true"]')).toBeVisible();
  await expect(googleRow).not.toContainText("alex.chen@gmail.com");

  await page.getByRole("button", { name: /^编\s*辑$/ }).click();
  const proxyInput = page.locator("#settings-assign-proxy");
  await expect(proxyInput).toBeVisible();
  expect(await proxyInput.getAttribute("placeholder")).not.toContain("10.24.0.8");

  const defaultRow = page.getByTestId("settings-privacy-default-row");
  await defaultRow.scrollIntoViewIfNeeded();
  await expect(defaultRow.getByTestId("settings-privacy-active-tag")).toBeVisible();
  const defaultSwitch = page.getByTestId("settings-privacy-default-switch");
  await expect(defaultSwitch).toHaveAttribute("aria-checked", "false");

  // Turn OFF active session first, then turn ON startup default -> active session must remain OFF (decoupled).
  await privacyBtn.click();
  await expect(privacyBtn).toHaveAttribute("aria-pressed", "false");
  await defaultSwitch.click();
  await expect(defaultSwitch).toHaveAttribute("aria-checked", "true");
  await expect(privacyBtn).toHaveAttribute("aria-pressed", "false");
  expect(
    await page.evaluate(() => window.localStorage.getItem("colabone.privacy.default")),
  ).toBe("1");

  // Reload (simulating app relaunch): boots into masked state automatically because startup default is ON.
  await page.reload();
  await expect(page.getByTestId("nav-privacy-toggle")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  // Toggling session OFF does NOT flip the startup default setting.
  await page.getByTestId("nav-privacy-toggle").click();
  await expect(page.getByTestId("nav-privacy-toggle")).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  expect(
    await page.evaluate(() => window.localStorage.getItem("colabone.privacy.default")),
  ).toBe("1");
});

test("privacy mask allows unrestricted pasting and editing across all domain and secret inputs", async ({
  page,
}) => {
  await mock(page, true);

  // Enable privacy mask while services are stopped so all configuration inputs are editable.
  const privacyBtn = page.getByTestId("nav-privacy-toggle");
  await privacyBtn.click();
  await expect(privacyBtn).toHaveAttribute("aria-pressed", "true");

  // Helper that simulates real browser clipboard paste into the active/focused input
  // (using execCommand/insertText fallback if clipboard permissions are restricted).
  const pasteViaShortcut = async (
    locator: ReturnType<typeof page.locator>,
    text: string,
    options?: { skipFocus?: boolean },
  ) => {
    if (!options?.skipFocus) {
      await locator.click();
    }
    await locator.evaluate((el, value) => {
      const input = el as HTMLInputElement;
      const dt = new DataTransfer();
      dt.setData("text/plain", value);
      const ev = new ClipboardEvent("paste", {
        clipboardData: dt,
        bubbles: true,
        cancelable: true,
      });
      const notPrevented = input.dispatchEvent(ev);
      if (notPrevented) {
        const start = input.selectionStart ?? input.value.length;
        const end = input.selectionEnd ?? input.value.length;
        input.setRangeText(value, start, end, "end");
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }
    }, text);
  };

  // 1. ComfyUI Native Canvas domain & tunnel token: empty -> paste -> mask on blur -> replace via paste -> save.
  await navItem(page, "ComfyUI").click();
  await page.getByRole("tab", { name: /原生画布/ }).click();

  const canvasDomainInput = page.locator("#comfy-canvas-domain");
  await expect(canvasDomainInput).toBeVisible();
  await expect(canvasDomainInput).toBeEnabled();
  await expect(canvasDomainInput).not.toHaveAttribute("readonly", "");

  await pasteViaShortcut(canvasDomainInput, "comfy.pasted.acme.dev");
  await expect(canvasDomainInput).toHaveValue("comfy.pasted.acme.dev");

  // Moving pointer away while still focused must NOT blur or block further editing/pasting.
  await page.mouse.move(10, 10);
  await expect(canvasDomainInput).toBeFocused();
  await expect(canvasDomainInput).toHaveValue("comfy.pasted.acme.dev");

  // Blurring while pointer is away immediately re-masks with zero real characters in DOM
  // and immediately hides the synthetic input value with no running color transition.
  await canvasDomainInput.blur();
  expect(await canvasDomainInput.inputValue()).not.toContain("comfy.pasted.acme.dev");
  const blurredInputState = await canvasDomainInput.evaluate((el) => {
    const style = window.getComputedStyle(el);
    const running = el
      .getAnimations()
      .filter((anim) => anim.playState === "running")
      .map((anim) => (anim as CSSTransition).transitionProperty ?? anim.animationName ?? "unknown")
      .filter((prop) => prop === "color" || prop === "-webkit-text-fill-color" || prop === "caret-color");
    return {
      color: style.color,
      textFillColor: style.getPropertyValue("-webkit-text-fill-color"),
      running,
    };
  });
  expect(blurredInputState).toEqual({
    color: "rgba(0, 0, 0, 0)",
    textFillColor: "rgba(0, 0, 0, 0)",
    running: [],
  });

  // Defensive paste directly on a masked, unhovered input must replace real value without mixing synthetic glyphs.
  await pasteViaShortcut(canvasDomainInput, "comfy2.pasted.acme.dev", {
    skipFocus: true,
  });
  await expect(canvasDomainInput).toHaveValue("comfy2.pasted.acme.dev");
  await expect(canvasDomainInput).toBeFocused();

  // Win+V / OS clipboard picker flow: select subdomain -> window blur masks DOM without dropping activeElement ->
  // window focus restores real value & selection -> paste splices cleanly without synthetic glyphs.
  await canvasDomainInput.evaluate((el) => {
    const input = el as HTMLInputElement;
    input.setSelectionRange(0, 6);
  });
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  expect(await canvasDomainInput.inputValue()).not.toContain("comfy2.pasted.acme.dev");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(canvasDomainInput).toHaveValue("comfy2.pasted.acme.dev");
  await pasteViaShortcut(canvasDomainInput, "studio", { skipFocus: true });
  await expect(canvasDomainInput).toHaveValue("studio.pasted.acme.dev");

  // Same-tick window.focus followed immediately by blur must NEVER leave real text behind in DOM.
  await canvasDomainInput.evaluate((el) => {
    window.dispatchEvent(new Event("blur"));
    window.dispatchEvent(new Event("focus"));
    (el as HTMLInputElement).blur();
  });
  expect(await canvasDomainInput.inputValue()).not.toContain("studio.pasted.acme.dev");

  // Keyboard focus (without mouse hover) must synchronously swap synthetic DOM text for real value before paste.
  await page.mouse.move(10, 10);
  await canvasDomainInput.evaluate((el) => {
    const input = el as HTMLInputElement;
    input.focus();
    input.setSelectionRange(0, input.value.length);
  });
  await expect(canvasDomainInput).toHaveValue("studio.pasted.acme.dev");
  await pasteViaShortcut(canvasDomainInput, "comfy2.pasted.acme.dev", {
    skipFocus: true,
  });
  await expect(canvasDomainInput).toHaveValue("comfy2.pasted.acme.dev");

  // Tunnel token input must also allow pasting install commands while privacy mask is ON.
  const canvasToken =
    "eyJhIjoiYWJjZGVmMDEyMzQ1Njc4OSIsInQiOiJ0dW5uZWwtcHJpdmFjeS10ZXN0IiwicyI6InNlY3JldC1wcml2YWN5In0=";
  const canvasTokenInput = page.locator("#comfy-canvas-token");
  await pasteViaShortcut(
    canvasTokenInput,
    `cloudflared.exe service install ${canvasToken}`,
  );
  await expect(canvasTokenInput).toHaveValue(canvasToken);

  await page.getByRole("button", { name: "保存配置", exact: true }).click();
  await expect
    .poll(async () => {
      const calls = await page.evaluate(() => (window as any).__calls);
      return calls.find((c: any) => c.action === "comfyui.canvas.save")?.payload;
    })
    .toMatchObject({
      domain: "comfy2.pasted.acme.dev",
      tunnel_token: canvasToken,
    });

  // 2. Public API domain input: paste while privacy mask is ON, verify save & re-masking on blur.
  await navItem(page, "对外 API").click();
  const apiDomainInput = page.locator("#api-domain");
  await expect(apiDomainInput).toBeVisible();
  await expect(apiDomainInput).toBeEnabled();
  await expect(apiDomainInput).not.toHaveAttribute("readonly", "");

  await pasteViaShortcut(apiDomainInput, "api.pasted.acme.dev");
  await expect(apiDomainInput).toHaveValue("api.pasted.acme.dev");
  await page.mouse.move(10, 10);
  await apiDomainInput.blur();
  expect(await apiDomainInput.inputValue()).not.toContain("api.pasted.acme.dev");

  await page.getByRole("button", { name: "保存配置", exact: true }).click();
  await expect
    .poll(async () => {
      const calls = await page.evaluate(() => (window as any).__calls);
      return calls.find((c: any) => c.action === "api.save")?.payload;
    })
    .toMatchObject({
      domain: "api.pasted.acme.dev",
    });

  // 3. Settings -> Remote Web Console public origin input: paste while privacy mask is ON & re-mask on blur.
  await navItem(page, "设置").click();
  const webConsoleExpand = page.getByTestId("settings-web-console-expand-btn");
  await webConsoleExpand.scrollIntoViewIfNeeded();
  await webConsoleExpand.click();
  const originInput = page.locator("#settings-web-console-public-origin");
  await expect(originInput).toBeVisible();
  await expect(originInput).toBeEnabled();
  await expect(originInput).not.toHaveAttribute("readonly", "");

  await pasteViaShortcut(originInput, "https://console.pasted.acme.dev");
  await expect(originInput).toHaveValue("https://console.pasted.acme.dev");
  await page.mouse.move(10, 10);
  await originInput.blur();
  expect(await originInput.inputValue()).not.toContain("console.pasted.acme.dev");

  // 4. Inner <input> inside affix-wrapped inputs & InputNumber must have 0px border-radius
  //    so the blinking text caret at x=0 is never clipped top/bottom by container corner radii (both light & dark).
  const passcodeInput = page.locator("#settings-web-console-passcode");
  const portInput = page.locator("#settings-web-console-port");
  const assertCleanInnerInputs = async () => {
    await passcodeInput.click();
    await expect(passcodeInput).toBeFocused();
    for (const selector of ["#settings-web-console-passcode", "#settings-web-console-public-origin"]) {
      const styles = await page.locator(selector).evaluate((el) => {
        const cs = window.getComputedStyle(el);
        return {
          borderRadius: cs.borderRadius,
          backgroundColor: cs.backgroundColor,
          boxShadow: cs.boxShadow,
        };
      });
      expect(styles.borderRadius).toBe("0px");
      expect(styles.boxShadow).toBe("none");
      expect(styles.backgroundColor).toBe("rgba(0, 0, 0, 0)");
    }
    const portRadius = await portInput.evaluate((el) => window.getComputedStyle(el).borderRadius);
    expect(portRadius).toBe("0px");
  };
  await assertCleanInnerInputs();
  // Verify dark mode :focus rule never bleeds background or border-radius onto inner affix <input>.
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "dark"));
  await assertCleanInnerInputs();
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
});

test("settings page customizes GPU allocation max attempts with 30 default and 1-100 clamping", async ({
  page,
}) => {
  await mock(page, true);
  await navItem(page, "设置").click();

  const attemptsInput = page.locator("#settings-assign-max-attempts");
  await expect(attemptsInput).toBeVisible();
  await expect(attemptsInput).toHaveValue("30");

  // Nearest-edge scroll (e.g. keyboard focus / Tab) keeps lower Settings inputs unobstructed with no floating bar
  await attemptsInput.evaluate((el) =>
    el.scrollIntoView({ block: "nearest" }),
  );
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const inputRect = document
          .querySelector("#settings-assign-max-attempts")
          ?.getBoundingClientRect();
        const contentRect = document
          .querySelector(".co-content")
          ?.getBoundingClientRect();
        const hasFloatingBar = Boolean(
          document.querySelector(".co-settings-floating-bar"),
        );
        if (!inputRect || !contentRect) return false;
        return !hasFloatingBar && inputRect.bottom <= contentRect.bottom + 1;
      }),
    )
    .toBe(true);

  // Enter custom value (32) and commit with Enter -> triggers settings.save immediately
  await attemptsInput.click();
  await attemptsInput.fill("32");
  await attemptsInput.press("Enter");
  await expect
    .poll(async () => {
      const calls = await page.evaluate(() => (window as any).__calls);
      return calls
        .filter((c: any) => c.action === "settings.save")
        .map((c: any) => c.payload?.assign_max_attempts);
    })
    .toContain(32);
  await expect(attemptsInput).toHaveValue("32");

  // Hover input to reveal stepper controls and click step-up without bypassing occlusion checks
  await attemptsInput.hover();
  const stepUp = page.locator(".co-sr-attempts-input .ant-input-number-handler-up");
  await expect(stepUp).toBeVisible();
  await stepUp.click();
  await expect
    .poll(async () => {
      const calls = await page.evaluate(() => (window as any).__calls);
      return calls
        .filter((c: any) => c.action === "settings.save")
        .map((c: any) => c.payload?.assign_max_attempts);
    })
    .toContain(33);
  await expect(attemptsInput).toHaveValue("33");

  // Out-of-range value clamps to 100 on blur
  await attemptsInput.click();
  await attemptsInput.fill("250");
  await attemptsInput.blur();
  await expect
    .poll(async () => {
      const calls = await page.evaluate(() => (window as any).__calls);
      return calls
        .filter((c: any) => c.action === "settings.save")
        .map((c: any) => c.payload?.assign_max_attempts);
    })
    .toContain(100);
  await expect(attemptsInput).toHaveValue("100");

  // Retry interval defaults to exponential backoff (input hidden until custom fixed interval is selected)
  const intervalRow = page.getByTestId("settings-assign-retry-interval-row");
  await expect(intervalRow).toBeVisible();
  const intervalModeSelect = page.getByTestId("settings-assign-retry-interval-mode-select");
  await expect(intervalModeSelect).toContainText("指数退避（默认）");
  const intervalInput = page.locator("#settings-assign-retry-interval");
  await expect(intervalInput).toHaveCount(0);

  // Switch to custom fixed interval -> saves default 10s and reveals seconds input
  await intervalModeSelect.click();
  await page.locator(".ant-select-item-option").filter({ hasText: "自定义固定间隔" }).click();
  await expect(intervalInput).toBeVisible();
  await expect(intervalInput).toHaveValue("10");
  await expect
    .poll(async () => {
      const calls = await page.evaluate(() => (window as any).__calls);
      return calls
        .filter((c: any) => c.action === "settings.save")
        .map((c: any) => c.payload?.assign_retry_interval_seconds);
    })
    .toContain(10);

  // Enter custom seconds (15) and commit with Enter -> saves 15
  await intervalInput.click();
  await intervalInput.fill("15");
  await intervalInput.press("Enter");
  await expect
    .poll(async () => {
      const calls = await page.evaluate(() => (window as any).__calls);
      return calls
        .filter((c: any) => c.action === "settings.save")
        .map((c: any) => c.payload?.assign_retry_interval_seconds);
    })
    .toContain(15);
  await expect(intervalInput).toHaveValue("15");

  // Step-up increments to 16
  await intervalInput.hover();
  const intervalStepUp = page.locator(".co-sr-retry-interval-input .ant-input-number-handler-up");
  await expect(intervalStepUp).toBeVisible();
  await intervalStepUp.click();
  await expect
    .poll(async () => {
      const calls = await page.evaluate(() => (window as any).__calls);
      return calls
        .filter((c: any) => c.action === "settings.save")
        .map((c: any) => c.payload?.assign_retry_interval_seconds);
    })
    .toContain(16);
  await expect(intervalInput).toHaveValue("16");

  // Out-of-range value clamps to 300 on blur
  await intervalInput.click();
  await intervalInput.fill("999");
  await intervalInput.blur();
  await expect
    .poll(async () => {
      const calls = await page.evaluate(() => (window as any).__calls);
      return calls
        .filter((c: any) => c.action === "settings.save")
        .map((c: any) => c.payload?.assign_retry_interval_seconds);
    })
    .toContain(300);
  await expect(intervalInput).toHaveValue("300");

  // Switch back to exponential backoff -> saves 0 and hides seconds input
  await intervalModeSelect.click();
  await page.locator(".ant-select-item-option").filter({ hasText: "指数退避（默认）" }).click();
  await expect(intervalInput).toHaveCount(0);
  await expect
    .poll(async () => {
      const calls = await page.evaluate(() => (window as any).__calls);
      return calls
        .filter((c: any) => c.action === "settings.save")
        .map((c: any) => c.payload?.assign_retry_interval_seconds);
    })
    .toContain(0);
});

test("displays human-friendly live and total task elapsed duration across ComfyUI banner, dock, outputs drawer, log drawer, and completion toast", async ({
  page,
}) => {
  await mock(page, true);

  // Seed a running digital human workflow (using legacy created_at + idle.server_time without elapsed_seconds
  // to verify immediate compatibility with already-running remote instances) plus a completed multi-hour output.
  await page.evaluate(() => {
    const s = (window as any).__state;
    const serverNow = 1_700_004_523;
    s.runtime.idle = {
      phase: "active",
      timeout_minutes: 30,
      remaining_seconds: 1800,
      server_time: serverNow,
    };
    s.runtime.comfyui = {
      ...s.runtime.comfyui,
      installed: true,
      running: true,
      state: "ready",
      queue_running: 1,
      queue_pending: 0,
    };
    s.workflows = [
      {
        id: "digital-human-longcat",
        name: "口播数字人 · 旗舰高清版",
        description: "原生 720p 数字人长视频",
        source: "builtin",
        min_vram_mib: 48000,
        node_count: 15,
        fields: [],
        workflow: {},
      },
    ];
    s.runtime.tasks = [
      {
        id: "task-dh-live",
        kind: "comfyui_run",
        model_id: "digital-human-longcat",
        state: "running",
        progress: 0.6,
        message: "第 3/6 段 · 口播数字人 · 旗舰高清版 · LongCat-Avatar 扩散采样器 · 采样 4/12",
        created_at: serverNow - 4523, // 1h 15m 23s ago
      },
    ];
    s.comfy_outputs = [
      {
        id: "out-prev-long",
        workflow_id: "digital-human-longcat",
        workflow_name: "口播数字人 · 旗舰高清版",
        filename: "longcat_prev.mp4",
        mime: "video/mp4",
        kind: "video",
        size: 12_400_000,
        created_at: serverNow - 9000,
        elapsed: 4523.4,
      },
      {
        id: "out-prev-short",
        workflow_id: "digital-human-longcat",
        workflow_name: "口播数字人 · 旗舰高清版",
        filename: "longcat_short.mp4",
        mime: "video/mp4",
        kind: "video",
        size: 2_100_000,
        created_at: serverNow - 9500,
        elapsed: 185.2,
      },
    ];
  });

  await navItem(page, "ComfyUI").click();

  // 1. ComfyUI active task banner and pinned bottom task dock both display human-friendly live elapsed time.
  const comfyElapsed = page.getByTestId("comfy-task-elapsed");
  const dockElapsed = page.getByTestId("dock-task-elapsed");
  await expect(comfyElapsed).toBeVisible();
  await expect(comfyElapsed).toContainText(/已耗时 1 小时 15 分 2[3-9] 秒/);
  await expect(dockElapsed).toBeVisible();
  await expect(dockElapsed).toContainText(/已耗时 1 小时 15 分 2[3-9] 秒/);

  // 2. Outputs drawer displays live generating card elapsed time and formatted historical output durations (not raw "4523.4 秒").
  await page.locator(".co-comfy-outputs-trigger").click();
  const outputsDrawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(outputsDrawer).toBeVisible();
  await expect(outputsDrawer.getByTestId("comfy-gen-elapsed")).toContainText(
    /已耗时 1 小时 15 分 2[3-9] 秒/,
  );
  const outputElapsedTags = outputsDrawer.getByTestId("comfy-output-elapsed");
  await expect(outputElapsedTags).toHaveCount(2);
  await expect(outputElapsedTags.nth(0)).toContainText("耗时 1 小时 15 分 23 秒");
  await expect(outputElapsedTags.nth(1)).toContainText("耗时 3 分 5 秒");
  await expect(outputsDrawer).not.toContainText("4523.4");
  await page.keyboard.press("Escape");
  await expect(outputsDrawer).toBeHidden();

  // 3. Log drawer displays live elapsed tag alongside status.
  await page.locator(".co-logs-trigger").click();
  const logElapsed = page.getByTestId("log-drawer-elapsed");
  await expect(logElapsed).toBeVisible();
  await expect(logElapsed).toContainText(/已耗时 1 小时 15 分 2[3-9] 秒/);
  await page.locator(".co-logs-trigger").click();

  // 4. When the running ComfyUI task completes, a success toast reports total elapsed duration.
  await page.evaluate(() => {
    const s = (window as any).__state;
    const serverDone = 1_700_005_320;
    s.runtime.idle = {
      ...s.runtime.idle,
      server_time: serverDone,
    };
    s.runtime.comfyui = {
      ...s.runtime.comfyui,
      queue_running: 0,
    };
    s.runtime.tasks = [
      {
        id: "task-dh-live",
        kind: "comfyui_run",
        model_id: "digital-human-longcat",
        state: "completed",
        progress: 1,
        message: "口播数字人 · 旗舰高清版 · 数字人长视频生成完成（共 6 段，33.0 秒，1280×720，总耗时 1 小时 28 分 40 秒）",
        created_at: 1_700_000_000,
        finished_at: serverDone,
        elapsed_seconds: 5320.2,
      },
    ];
  });

  await expect(page.locator(".co-toast-stack")).toContainText(
    "工作流「口播数字人 · 旗舰高清版」已完成 · 总耗时 1 小时 28 分 40 秒",
  );
});

test("ComfyUI outputs drawer renders full unclipped storage hint and supports Google Drive setup modal + direct cloud export", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1080, height: 760 });
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.setup.drive = false;
    s.setup.drive_authorized = true;
    s.setup.drive_headless = false;
    s.account.email = "creator@example.com";
    s.runtime.capabilities = [
      "public_api",
      "comfyui",
      "comfyui_hf_token",
      "comfyui_drive_export",
    ];
    s.runtime.comfyui = {
      installed: true,
      running: true,
      state: "ready",
      tag: "v0.46.0",
      queue_running: 0,
      queue_pending: 0,
      error: "",
    };
    s.comfy_outputs = [
      {
        id: "11111111111111111111111111111111",
        workflow_id: "digital-human-longcat",
        workflow_name: "口播数字人 · 旗舰高清版",
        kind: "video",
        filename: "digital-human-longcat_720x1280_1795517066.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 5_861_000,
        created_at: 1_700_005_000,
        elapsed: 3462,
      },
      {
        id: "22222222222222222222222222222222",
        workflow_id: "flux-demo",
        workflow_name: "Flux 高清文生图",
        kind: "image",
        filename: "flux_poster_0001.png",
        extension: "png",
        mime: "image/png",
        size: 820_000,
        created_at: 1_700_004_000,
        elapsed: 18,
      },
    ];
  });

  await navItem(page, "ComfyUI").click();
  await page.locator(".co-comfy-outputs-trigger").click();
  const outputsDrawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(outputsDrawer).toBeVisible();

  // 1. Storage notice is shown in full without ellipsis truncation and header pill is visible.
  const storageBar = outputsDrawer.getByTestId("comfy-outputs-storage-bar");
  await expect(storageBar).toBeVisible();
  await expect(storageBar).toContainText(
    "作品暂存在当前远端 GPU，建议在释放实例前导出到本地，或导出到 Google 云盘永久保存。",
  );
  const storageTextMetrics = await storageBar
    .locator(".co-comfy-outputs-storage-text")
    .evaluate((el) => {
      const style = window.getComputedStyle(el);
      return {
        scrollWidth: el.scrollWidth,
        clientWidth: el.clientWidth,
        textOverflow: style.textOverflow,
        whiteSpace: style.whiteSpace,
      };
    });
  expect(storageTextMetrics.textOverflow).not.toBe("ellipsis");
  expect(storageTextMetrics.whiteSpace).toBe("normal");
  expect(storageTextMetrics.scrollWidth).toBeLessThanOrEqual(
    storageTextMetrics.clientWidth + 1,
  );
  await expect(
    outputsDrawer.getByTestId("comfy-outputs-drive-pill"),
  ).toContainText("配置 Google 云盘");

  // 2. Clicking "导出到云盘" when Drive is NOT configured opens the Drive setup & authorization modal.
  const driveExportBtns = outputsDrawer.getByTestId("comfy-output-export-drive");
  await expect(driveExportBtns).toHaveCount(2);
  await expect(driveExportBtns.nth(0)).toContainText("导出到云盘");
  await driveExportBtns.nth(0).click();

  const driveModal = page.locator(".co-drive-export-modal-wrap .ant-modal-content");
  await expect(driveModal).toBeVisible();
  await expect(driveModal).toContainText("导出到 Google 云盘");
  await expect(driveModal).toContainText("digital-human-longcat_720x1280_1795517066.mp4");
  await expect(driveModal).toContainText("My Drive / ColabOne_Drive / outputs");

  // Trigger authorization & connection from inside the modal -> calls drive.connect.
  await driveModal.getByRole("button", { name: "授权并导出到云盘" }).click();
  await expect
    .poll(async () =>
      page.evaluate(() =>
        ((window as any).__calls || []).some((c: any) => c.action === "drive.connect"),
      ),
    )
    .toBe(true);

  // Simulate backend opening Google DriveFS consent URL -> modal shows in-place browser auth steps.
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.operation = {
      title: "正在通过 Colab 原生 DriveFS 挂载 Google 云盘 (ColabOne_Drive)",
      running: true,
    };
    s.auth_url = "https://accounts.google.com/o/oauth2/auth?mock=drivefs";
  });
  await expect(driveModal).toContainText("请在浏览器中完成 Google 云盘授权");
  await expect(driveModal).toContainText("creator@example.com");
  await driveModal.getByRole("button", { name: "我已完成授权" }).click();
  await expect
    .poll(async () =>
      page.evaluate(() =>
        ((window as any).__calls || []).some((c: any) => c.action === "drive.confirm"),
      ),
    )
    .toBe(true);

  // Simulate DriveFS mount completing -> modal automatically exports the queued artwork!
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.operation = null;
    s.auth_url = "";
    s.setup.drive = true;
    s.runtime.drive = {
      connected: true,
      mode: "colab_drivefs",
      remote_folder: "ColabOne_Drive",
      free_bytes: 50 * 1024 ** 3,
    };
  });
  await expect(driveModal).toContainText("已成功导出到 Google 云盘");
  await expect(driveModal).toContainText(
    "My Drive / ColabOne_Drive / outputs / digital-human-longcat_720x1280_1795517066.mp4",
  );
  await expect
    .poll(async () =>
      page.evaluate(() =>
        ((window as any).__calls || []).some(
          (c: any) =>
            c.action === "comfyui.output.export_drive" &&
            c.payload?.id === "11111111111111111111111111111111",
        ),
      ),
    )
    .toBe(true);

  // Close modal; outputs drawer remains open; first card now shows "已存云盘".
  await driveModal.getByRole("button", { name: /^完\s*成$/ }).click();
  await expect(driveModal).toBeHidden();
  await expect(outputsDrawer).toBeVisible();
  await expect(
    outputsDrawer.getByTestId("comfy-outputs-drive-pill"),
  ).toContainText("云盘已挂载");
  await expect(driveExportBtns.nth(0)).toContainText("已存云盘");

  // 3. Clicking "导出到云盘" on the second card when Drive IS mounted exports directly without opening the setup modal.
  await driveExportBtns.nth(1).click();
  await expect(driveModal).toBeHidden();
  await expect(driveExportBtns.nth(1)).toContainText("已存云盘");
  await expect(page.locator(".co-toast-stack")).toContainText(
    "My Drive / ColabOne_Drive / outputs / flux_poster_0001.png",
  );
});

test("ComfyUI Drive export modal handles async errors, non-drive operations, and upgrade confirm z-index above drawer", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1080, height: 760 });
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.setup.drive = false;
    s.setup.drive_authorized = true;
    s.setup.drive_headless = false;
    s.account.email = "creator@example.com";
    s.runtime.upgrade_available = true;
    s.runtime.capabilities = ["public_api", "comfyui", "comfyui_hf_token"];
    s.runtime.drive = {
      connected: false,
      mode: "disabled",
      remote_folder: "ColabOne_Drive",
    };
    s.runtime.comfyui = {
      state: "ready",
      running: true,
      installed: true,
      tag: "v0.46.0",
      queue_running: 0,
      queue_pending: 0,
      error: "",
      canvas: { enabled: false, state: "off" },
    };
    s.runtime.tasks = [];
    s.comfy_outputs = [
      {
        id: "33333333333333333333333333333333",
        workflow_id: "wf-longcat",
        workflow_name: "口播数字人 · 旗舰高清版",
        kind: "video",
        filename: "edge_case_video.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 4_200_000,
        created_at: 1_700_005_000,
        elapsed: 90,
      },
    ];
  });

  await navItem(page, "ComfyUI").click();
  await page.locator(".co-comfy-outputs-trigger").click();
  const outputsDrawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(outputsDrawer).toBeVisible();

  // Open Drive export modal from card.
  await outputsDrawer.getByTestId("comfy-output-export-drive").click();
  const driveModal = page.locator(".co-drive-export-modal-wrap .ant-modal-content");
  await expect(driveModal).toBeVisible();

  // 1. Running a non-Drive operation (e.g. drive.setup_headless) must NOT hijack the modal into "正在连接云盘".
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.operation = { title: "检测并开启云盘免弹窗模式", running: true };
  });
  await expect(driveModal).toContainText("授权并连接你的 Google 云盘");
  await expect(driveModal).not.toContainText("正在连接并挂载 Google 云盘");
  await expect(
    driveModal.getByRole("button", { name: "授权并导出到云盘" }),
  ).toBeDisabled();

  // Clear unrelated operation.
  await page.evaluate(() => {
    (window as any).__state.operation = null;
  });
  await expect(
    driveModal.getByRole("button", { name: "授权并导出到云盘" }),
  ).toBeEnabled();

  // 2. Async drive.connect failure populates the error alert inside the modal and does NOT stay stuck loading.
  await driveModal.getByRole("button", { name: "授权并导出到云盘" }).click();
  await expect(driveModal).toContainText("正在连接并挂载 Google 云盘");
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.operation = {
      title: "挂载 Google 云盘 (ColabOne_Drive)",
      running: true,
      kind: "drive_connect",
    };
  });
  await expect(driveModal).toContainText("挂载 Google 云盘 (ColabOne_Drive)");
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.operation = null;
    s.error = "Google 云盘连接失败：授权未完成";
  });
  await expect(driveModal).toContainText("Google 云盘连接失败：授权未完成");
  await expect(
    driveModal.getByRole("button", { name: "授权并导出到云盘" }),
  ).toBeVisible();

  // 3. Once Drive connects on a pre-upgrade runtime, clicking "立即热更新远端服务" opens the upgrade confirm modal ABOVE the outputs drawer (z-index > drawer).
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.error = "";
    s.setup.drive = true;
    s.runtime.drive = {
      connected: true,
      mode: "colab_drivefs",
      remote_folder: "ColabOne_Drive",
    };
  });
  await expect(driveModal).toContainText("立即热更新远端服务");
  await driveModal.getByRole("button", { name: "立即热更新远端服务" }).click();
  await expect(driveModal).toBeHidden();

  const upgradeConfirmWrap = page
    .locator(".ant-modal-wrap:not(.co-drive-export-modal-wrap)")
    .filter({ hasText: "确认热更新远端服务" })
    .first();
  await expect(upgradeConfirmWrap).toBeVisible();
  const zOrder = await page.evaluate(() => {
    const drawer = document.querySelector(".co-comfy-outputs-drawer-root .ant-drawer-content-wrapper")
      ?.parentElement as HTMLElement | null;
    const wraps = Array.from(
      document.querySelectorAll<HTMLElement>(".ant-modal-wrap:not(.co-drive-export-modal-wrap)"),
    ).filter((el) => (el.textContent || "").includes("确认热更新远端服务"));
    const modalWrap = wraps[0] || null;
    return {
      drawerZ: drawer ? Number(window.getComputedStyle(drawer).zIndex || 0) : 0,
      modalZ: modalWrap ? Number(window.getComputedStyle(modalWrap).zIndex || 0) : 0,
    };
  });
  expect(zOrder.modalZ).toBeGreaterThan(zOrder.drawerZ);
});

test("one-click encrypted migration supports selective export, unauthenticated quick import with wrong-password retry, and active-instance account guard", async ({
  page,
}) => {
  await mock(page, false);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.setup.colab = false;
    s.account.logged_in = false;
    s.account.email = "";
  });

  // 1. Brand-new unauthenticated home shows "导入迁移文件" quick entrypoint.
  const homeImportBtn = page.getByTestId("home-migration-import-btn");
  await expect(homeImportBtn).toBeVisible();
  await homeImportBtn.click();

  // Step 1: Unlock modal shows picked file; wrong password displays inline error without closing.
  const decryptModal = page.getByTestId("migration-import-decrypt-modal");
  await expect(decryptModal).toBeVisible();
  await expect(page.getByTestId("migration-picked-filename")).toContainText(
    "ColabOne-Backup-20261124.colabone",
  );
  await page.getByTestId("migration-import-password").fill("wrong-pw");
  await page.getByTestId("migration-decrypt-submit").click();
  await expect(page.getByTestId("migration-import-error")).toContainText(
    "迁移密码错误或文件已被篡改",
  );

  // Correct password unlocks redacted preview with unincluded cu_usage disabled.
  await page.getByTestId("migration-import-password").fill("secret123");
  await page.getByTestId("migration-decrypt-submit").click();
  const previewModal = page.getByTestId("migration-import-preview-modal");
  await expect(previewModal).toBeVisible();
  await expect(previewModal).toContainText("macOS");
  await expect(previewModal).toContainText("migrated@example.com");
  await expect(page.getByTestId("migration-import-mod-cu_usage")).toContainText(
    "未包含",
  );

  // Apply migration -> hot-applies account + dark theme + hides unauthenticated banner!
  await page.getByTestId("migration-apply-submit").click();
  await expect(previewModal).toBeHidden();
  await expect(homeImportBtn).toBeHidden();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  // 2. Settings / Data & Migration / Export modal with module presets and password checks.
  await navItem(page, "设置").click();
  const migRow = page.getByTestId("settings-migration-row");
  await expect(migRow).toBeVisible();
  await page.getByTestId("settings-migration-export-btn").click();

  const exportModal = page.getByTestId("migration-export-modal");
  await expect(exportModal).toBeVisible();

  // Quick toggle "仅配置与工作流" unchecks account & credentials; "全选" restores all.
  await page.getByTestId("migration-export-config-only").click();
  await expect(
    page.getByTestId("migration-export-mod-account").locator("input[type='checkbox']"),
  ).not.toBeChecked();
  await expect(
    page.getByTestId("migration-export-mod-settings").locator("input[type='checkbox']"),
  ).toBeChecked();
  await page.getByTestId("migration-export-select-all").click();
  await expect(
    page.getByTestId("migration-export-mod-account").locator("input[type='checkbox']"),
  ).toBeChecked();

  // Password validation enforces >= 6 chars and matching confirmation.
  const exportSubmit = page.getByTestId("migration-export-submit");
  await expect(exportSubmit).toBeDisabled();
  await page.getByTestId("migration-export-password").fill("12345");
  await page.getByTestId("migration-export-confirm").fill("12345");
  await expect(exportSubmit).toBeDisabled();
  await page.getByTestId("migration-export-password").fill("secret123");
  await page.getByTestId("migration-export-confirm").fill("secret999");
  await expect(exportSubmit).toBeDisabled();
  await page.getByTestId("migration-export-confirm").fill("secret123");
  await expect(exportSubmit).toBeEnabled();

  await exportSubmit.click();
  await expect(exportModal).toBeHidden();

  // 3. Running GPU instance auto-disables account module during Import preview.
  await page.evaluate(() => {
    (window as any).__state.runtime.state = "ready";
  });
  await page.getByTestId("settings-migration-import-btn").click();
  await page.getByTestId("migration-import-password").fill("secret123");
  await page.getByTestId("migration-decrypt-submit").click();
  await expect(page.getByTestId("migration-active-instances-alert")).toBeVisible();
  const accountCheckbox = page
    .getByTestId("migration-import-mod-account")
    .locator("input[type='checkbox']");
  await expect(accountCheckbox).toBeDisabled();
  await expect(accountCheckbox).not.toBeChecked();
});

test("A100 40 GB VM recommends InfiniteTalk with MOSS-TTS v1.5, checks combined fresh-VM disk preflight with cached_tts_engines, and switches cleanly to Fish Drama 3 without non-commercial banners", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.runtime.active_engine = "comfyui";
    s.runtime.drive = {
      connected: false,
      mode: "none",
      remote_folder: "ColabOne_Drive",
    };
    s.runtime.disk_free = 60 * 1024 ** 3;
    s.runtime.gpu = {
      name: "NVIDIA A100-SXM4-40GB",
      total_mib: 40960,
      used_mib: 1024,
    };
    s.runtime.comfyui = {
      ...(s.runtime.comfyui || {}),
      installed: true,
      running: true,
      state: "ready",
      active_pack: "",
      cached_tts_engines: [],
    };
    s.runtime.resources = {
      ...(s.runtime.resources || {}),
      gpu: {
        ...(s.runtime.resources?.gpu || {}),
        name: "NVIDIA A100-SXM4-40GB",
        total_mib: 40960,
        used_mib: 1024,
      },
      disk: {
        total_bytes: 120 * 1024 ** 3,
        used_bytes: 60 * 1024 ** 3,
        free_bytes: 60 * 1024 ** 3,
        percent: 50.0,
      },
    };
  }, comfyCatalog);

  await navItem(page, "ComfyUI").click();
  const unifiedCard = page
    .locator(
      '.co-comfy-workflow-list .co-comfy-workflow-item[data-workflow-entry-key="colabone-digital-human-group"]',
    )
    .first();
  await expect(unifiedCard).toBeVisible();
  await unifiedCard.click();

  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();

  // On A100 40 GB (>= 40 GB InfiniteTalk, < 48 GB LongCat 1.6), InfiniteTalk is auto-selected WITH "推荐" badge.
  const infiniteTalkOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-infinitetalk",
  );
  const longCatOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-longcat",
  );
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "true");
  await expect(infiniteTalkOpt).toContainText("推荐");
  await expect(longCatOpt).toHaveAttribute("aria-checked", "false");
  await expect(longCatOpt).not.toContainText("推荐");

  // Default MOSS-TTS v1.5 (20 GB VRAM) fits A100 40 GB with zero VRAM warning
  // and clean TTS strip (no commercial/non-commercial badges or disclaimer banners).
  const ttsStrip = paramDrawer.locator(".co-comfy-tts-strip");
  await expect(ttsStrip).toContainText("MOSS-TTS v1.5");
  await expect(ttsStrip).not.toContainText("可商用开源");
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);

  // Combined fresh-VM disk preflight sums wfDisk (45 GB) + uncached MOSS-TTS v1.5 (28 GB) = 73 GB > 60 GB.
  const preflightWarnings = paramDrawer.locator(
    ".co-comfy-preflight-strip.is-warning",
  );
  await expect(preflightWarnings).toHaveCount(1);
  await expect(preflightWarnings.first()).toContainText("远端可用磁盘不足");
  await expect(preflightWarnings.first()).toContainText("73 GB");
  await expect(preflightWarnings.first()).toContainText("60 GB");
  await expect(infiniteTalkOpt).not.toContainText("当前 GPU 显存不足");
  await expect(preflightWarnings.first()).not.toContainText("当前 GPU 显存不足");

  // Marking moss_tts_v1_5 as cached drops required disk to 45 GB <= 60 GB -> zero warnings!
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.comfyui = {
      ...s.runtime.comfyui,
      cached_tts_engines: ["moss_tts_v1_5"],
    };
  });
  await expect(preflightWarnings).toHaveCount(0);

  // Dynamically switching TTS to Fish Audio Drama 3 raises both 45 GB VRAM and 93 GB combined disk warnings
  // without rendering non-commercial pills or disclaimer banners.
  const ttsSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_tts_engine)",
  );
  await chooseAntOption(page, ttsSelect, /Fish Audio Drama 3/);
  await expect(ttsStrip).toContainText("Fish Audio Drama 3");
  await expect(ttsStrip).not.toContainText("仅非商用");
  await expect(ttsStrip).not.toContainText("仅限非商用");
  await expect(paramDrawer.locator(".co-comfy-license-alert")).toHaveCount(0);
  await expect(preflightWarnings).toHaveCount(2);
  await expect(paramDrawer).toContainText(
    "当前 GPU 显存不足（需 45 GB，当前 40 GB）",
  );
  await expect(paramDrawer).toContainText("93 GB");
});

test("peeking at InfiniteTalk after configuring LongCat 1.6 engine-specific settings preserves LongCat settings when switching back", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.runtime.active_engine = "comfyui";
    s.runtime.comfyui.running = true;
    s.runtime.comfyui.state = "ready";
    s.runtime.gpu = {
      name: "NVIDIA RTX PRO 6000 Blackwell",
      total_mib: 98304,
      used_mib: 1024,
    };
    if (s.runtime.resources?.gpu) {
      s.runtime.resources.gpu = {
        ...s.runtime.resources.gpu,
        name: "NVIDIA RTX PRO 6000 Blackwell",
        total_mib: 98304,
        used_mib: 1024,
      };
    }
  }, comfyCatalog);

  await navItem(page, "ComfyUI").click();
  await page
    .locator(
      '.co-comfy-workflow-list .co-comfy-workflow-item[data-workflow-entry-key="colabone-digital-human-group"]',
    )
    .first()
    .click();

  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();

  const longCatOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-longcat",
  );
  const infiniteTalkOpt = paramDrawer.getByTestId(
    "comfy-engine-option-digital-human-infinitetalk",
  );
  await expect(longCatOpt).toHaveAttribute("aria-checked", "true");

  // Configure LongCat 1.6 engine-specific settings only (quality_preset & framing_style).
  const qualityPresetSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_quality_preset)",
  );
  const framingStyleSelect = paramDrawer.locator(
    ".ant-select:has(#comfy-field-pipeline_framing_style)",
  );
  await chooseAntOption(page, qualityPresetSelect, /高质均衡/);
  await chooseAntOption(page, framingStyleSelect, /近景胸像口播/);
  await expect(qualityPresetSelect).toContainText("高质均衡");
  await expect(framingStyleSelect).toContainText("近景胸像口播");

  // Peek at InfiniteTalk without editing anything, then switch back to LongCat 1.6.
  await infiniteTalkOpt.click();
  await expect(infiniteTalkOpt).toHaveAttribute("aria-checked", "true");
  await longCatOpt.click();
  await expect(longCatOpt).toHaveAttribute("aria-checked", "true");

  // LongCat 1.6 engine-specific settings must remain intact rather than resetting to defaults.
  await expect(qualityPresetSelect).toContainText("高质均衡");
  await expect(framingStyleSelect).toContainText("近景胸像口播");
});

test("mid-run task.cancel on native LongCat 1.6 run updates App.vue nav live dot, Devices status, and recovers UI cleanly while ComfyUI stays stopped", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.runtime.active_engine = null;
    s.runtime.loaded_model = undefined;
    s.runtime.comfyui = {
      ...(s.runtime.comfyui || {}),
      installed: false,
      running: false,
      state: "stopped",
      active_pack: "",
      queue_running: 0,
      queue_pending: 0,
    };
    s.runtime.gpu = {
      name: "NVIDIA RTX PRO 6000 Blackwell",
      total_mib: 98304,
      used_mib: 1024,
    };
    s.runtime.resources = {
      ...(s.runtime.resources || {}),
      gpu: {
        ...(s.runtime.resources?.gpu || {}),
        name: "NVIDIA RTX PRO 6000 Blackwell",
        total_mib: 98304,
        used_mib: 1024,
      },
      disk: {
        total_bytes: 235 * 1024 ** 3,
        used_bytes: 40 * 1024 ** 3,
        free_bytes: 195 * 1024 ** 3,
        percent: 17.0,
      },
    };
  }, comfyCatalog);

  // Before native run starts: ComfyUI nav item has no live dot and Devices does not report ComfyUI running.
  const comfyNavBtn = navItem(page, "ComfyUI");
  const devicePage = page.locator(".co-device-page");
  await expect(comfyNavBtn.locator(".co-nav-live-dot")).toHaveCount(0);
  await expect(devicePage).not.toContainText("ComfyUI 工作流引擎运行中");

  // Submit a native LongCat 1.6 workflow run while ComfyUI server remains stopped.
  await comfyNavBtn.click();
  await page
    .locator(
      '.co-comfy-workflow-list .co-comfy-workflow-item[data-workflow-entry-key="colabone-digital-human-group"]',
    )
    .first()
    .click();
  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();
  await paramDrawer.locator("#comfy-field-1_image").setInputFiles({
    name: "native_cancel.png",
    mimeType: "image/png",
    buffer: Buffer.from([
      0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d,
    ]),
  });
  await paramDrawer
    .locator("#comfy-field-pipeline_script_text")
    .fill("原生任务运行中取消恢复验证。");
  await paramDrawer.locator(".co-comfy-drawer-run-btn").click();
  await expect(paramDrawer).toBeHidden();

  // Push running native comfyui_run task while runtime.comfyui.running stays false.
  await page.evaluate(() => {
    const s = (window as any).__state;
    const now = Date.now() / 1000;
    s.runtime.comfyui.running = false;
    s.runtime.comfyui.state = "stopped";
    s.runtime.tasks = [
      {
        id: "task-comfy-run",
        kind: "comfyui_run",
        state: "running",
        model_id: "digital-human-longcat",
        progress: 0.35,
        message: "正在执行原生 720p LongCat 1.6 渲染",
        created_at: now,
        updated_at: now,
      },
    ];
  });

  // 1. Navbar ComfyUI button displays live dot while ComfyUI server is stopped.
  await expect(comfyNavBtn.locator(".co-nav-live-dot")).toHaveCount(1);

  // 2. ComfyUI Engine Status card shows active processing status and Cancel Task button.
  const engineCard = page.locator(".co-comfy-engine-card");
  await expect(engineCard.locator(".co-comfy-status-tag")).toContainText(
    "队列运行中",
  );
  const cancelBtn = engineCard.getByRole("button", { name: "取消任务" });
  await expect(cancelBtn).toBeVisible();

  // 3. Devices page reflects comfyRuntimeBusy status and offers "前往 ComfyUI" shortcut.
  await navItem(page, "远端设备").click();
  await expect(devicePage).toContainText("ComfyUI 工作流引擎运行中");
  const goToComfyBtn = page.getByRole("button", { name: "前往 ComfyUI" });
  await expect(goToComfyBtn).toBeVisible();
  await goToComfyBtn.click();
  await expect(engineCard).toBeVisible();

  // 4. Mid-run cancel emits task.cancel with { id: "task-comfy-run" }.
  await cancelBtn.click();
  await expect
    .poll(async () =>
      page.evaluate(() =>
        ((window as any).__calls || []).filter(
          (c: any) => c.action === "task.cancel",
        ),
      ),
    )
    .toEqual([{ action: "task.cancel", payload: { id: "task-comfy-run" } }]);

  // 5. Simulate task transition to cancelled -> clean UI recovery across ComfyUI, navbar, and Devices.
  await page.evaluate(() => {
    const s = (window as any).__state;
    const now = Date.now() / 1000;
    s.runtime.tasks = [
      {
        id: "task-comfy-run",
        kind: "comfyui_run",
        state: "cancelled",
        model_id: "digital-human-longcat",
        progress: 0.35,
        message: "已取消",
        created_at: now - 10,
        updated_at: now,
      },
    ];
  });

  await expect(engineCard.locator(".co-comfy-status-tag")).toContainText(
    "未启动",
  );
  await expect(cancelBtn).toHaveCount(0);
  await expect(comfyNavBtn.locator(".co-nav-live-dot")).toHaveCount(0);

  await navItem(page, "远端设备").click();
  await expect(devicePage).not.toContainText("ComfyUI 工作流引擎运行中");

  // Re-opening Parameter Drawer confirms Run button is re-enabled and no Cancel Task button lingers.
  await comfyNavBtn.click();
  await page
    .locator(
      '.co-comfy-workflow-list .co-comfy-workflow-item[data-workflow-entry-key="colabone-digital-human-group"]',
    )
    .first()
    .click();
  await expect(paramDrawer).toBeVisible();
  await expect(paramDrawer.locator(".co-comfy-drawer-run-btn")).toBeEnabled();
  await expect(
    paramDrawer.getByRole("button", { name: "取消任务" }),
  ).toHaveCount(0);
});

test("BillingCard and BillingBar display real-time current-run CU consumption and preserve last-run totals after stop", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await mock(page, true);

  // 1. Active continuous run appears in BillingCard bottom strip and top BillingBar
  await page.evaluate(() => {
    const s = (window as any).__state;
    const now = Date.now() / 1000;
    s.account = {
      ...s.account,
      logged_in: true,
      balance: 95.48,
      rate: 3.6,
      assignments: 1,
      checked_at: now - 30,
      current_run: {
        active: true,
        started_at: now - 7500, // 2h 5m ago
        start_balance: 100.0,
        end_balance: 95.48,
        consumed: 4.52,
        unsettled: 0.0,
        last_sample_at: now - 30,
        last_rate: 3.6,
        peak_rate: 3.6,
        max_instances: 1,
        samples: 250,
      },
    };
  });

  const runInline = page.getByTestId("billing-run-inline");
  const runConsumed = page.getByTestId("billing-run-consumed");
  const runDurationInline = page.getByTestId("billing-run-duration-inline");
  const runDuration = page.getByTestId("billing-run-duration");
  const barRun = page.getByTestId("billing-bar-run");
  const barRateTicker = page.getByTestId("billing-bar-rate-ticker");
  const barRateSlide = page.getByTestId("billing-bar-rate-slide");
  const barDurationSlide = page.getByTestId("billing-bar-duration-slide");

  await expect(runInline).toBeVisible();
  await expect(runInline).toContainText("本次消耗");
  // 4.52 confirmed + ~0.03 live projection (30s @ 3.6 CU/h) = 4.55+ CU as wall clock advances during ticker waits
  await expect(runConsumed).toContainText(/4\.5[5-9] CU/);
  await expect(runDurationInline).toBeVisible();
  await expect(runDurationInline).toContainText("本次已用");
  await expect(runDuration).toContainText("2 小时 5 分");
  await expect(barRun).toBeVisible();
  await expect(barRun).toContainText("本次");
  await expect(barRun).toContainText(/4\.5[5-9] CU/);

  // 2. Hovering BillingCard inline run line and endurance duration line open breakdown tooltips
  await runInline.hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText(
    "本次持续运行明细",
  );
  await expect(page.locator(".ant-tooltip:visible")).toContainText("2 小时 5 分");
  await expect(page.locator(".ant-tooltip:visible")).toContainText("4.52 CU");
  await expect(page.locator(".ant-tooltip:visible")).toContainText("100.00 CU");
  await page.mouse.move(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);

  await runDurationInline.hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText(
    "本次持续运行明细",
  );
  await expect(page.locator(".ant-tooltip:visible")).toContainText("开始时间");
  await expect(page.locator(".ant-tooltip:visible")).toContainText("2 小时 5 分");
  await expect(page.locator(".ant-tooltip:visible")).toContainText(/4\.5[5-9] CU/);
  await page.mouse.move(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);

  // 3. Hovering BillingBar shows current run rows in tooltip
  await page.locator(".co-billing-strip").hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText("本次消耗");
  await expect(page.locator(".ant-tooltip:visible")).toContainText("持续时长");
  await page.mouse.move(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);

  // 3b. BillingBar hourly rate / session duration vertical ticker rotates every 3s without horizontal jitter
  await expect(barRateTicker).toBeVisible();
  await expect(barRateTicker).toHaveAttribute("data-rotating", "true");
  await expect(barRateSlide).toContainText("3.60 CU/小时");
  await expect(barDurationSlide).toContainText("持续");
  await expect(barDurationSlide).toContainText("2 小时 05 分");
  const initialSlide = await barRateTicker.getAttribute("data-active-slide");
  expect(initialSlide === "rate" || initialSlide === "duration").toBe(true);
  const nextSlide = initialSlide === "rate" ? "duration" : "rate";
  const tickerBoxBefore = await barRateTicker.boundingBox();
  expect(tickerBoxBefore).not.toBeNull();

  await expect(barRateTicker).toHaveAttribute("data-active-slide", nextSlide, {
    timeout: 4500,
  });
  await expect(
    nextSlide === "duration" ? barDurationSlide : barRateSlide,
  ).toHaveAttribute("data-active", "true");
  await expect(
    nextSlide === "duration" ? barRateSlide : barDurationSlide,
  ).toHaveAttribute("data-active", "false");
  const tickerBoxAfterSwap = await barRateTicker.boundingBox();
  expect(tickerBoxAfterSwap).not.toBeNull();
  expect(
    Math.abs(tickerBoxAfterSwap!.width - tickerBoxBefore!.width),
  ).toBeLessThanOrEqual(4);

  await expect(barRateTicker).toHaveAttribute(
    "data-active-slide",
    initialSlide!,
    {
      timeout: 4500,
    },
  );
  await expect(
    initialSlide === "duration" ? barDurationSlide : barRateSlide,
  ).toHaveAttribute("data-active", "true");

  // 4. Switching to API tab keeps top BillingBar run readout visible
  await navItem(page, "对外 API").click();
  await expect(barRun).toBeVisible();
  await expect(barRun).toContainText(/4\.5[5-9] CU/);

  // 4b. Narrow viewport (<= 1080px) hides inline run column and promotes run consumption into the 3-slide ticker
  await page.mouse.move(16, 16);
  await page.setViewportSize({ width: 1024, height: 800 });
  await expect(barRun).toBeHidden();
  const barConsumedSlide = page.getByTestId("billing-bar-consumed-slide");
  await expect(barRateTicker).toHaveAttribute("data-slide-count", "3");
  await expect(barConsumedSlide).toContainText("本次");
  await expect(barConsumedSlide).toContainText(/4\.5[5-9] CU/);
  const narrowTickerBoxBefore = await barRateTicker.boundingBox();
  expect(narrowTickerBoxBefore).not.toBeNull();
  const narrowSlidesSeen = new Set<string>();
  const firstNarrowSlide = await barRateTicker.getAttribute("data-active-slide");
  if (firstNarrowSlide) narrowSlidesSeen.add(firstNarrowSlide);
  const expectedNextMap: Record<string, string> = {
    rate: "consumed",
    consumed: "duration",
    duration: "rate",
  };
  let curNarrowSlide = firstNarrowSlide || "rate";
  for (let step = 0; step < 2; step += 1) {
    const expectedNext = expectedNextMap[curNarrowSlide];
    await expect(barRateTicker).toHaveAttribute(
      "data-active-slide",
      expectedNext,
      { timeout: 4500 },
    );
    narrowSlidesSeen.add(expectedNext);
    curNarrowSlide = expectedNext;
  }
  expect(Array.from(narrowSlidesSeen).sort()).toEqual([
    "consumed",
    "duration",
    "rate",
  ]);
  const narrowTickerBoxAfter = await barRateTicker.boundingBox();
  expect(narrowTickerBoxAfter).not.toBeNull();
  expect(
    Math.abs(narrowTickerBoxAfter!.width - narrowTickerBoxBefore!.width),
  ).toBeLessThanOrEqual(4);

  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);
  await page.locator(".co-billing-strip").hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText("本次消耗");
  await expect(page.locator(".ant-tooltip:visible")).toContainText(/4\.5[5-9] CU/);
  await page.mouse.move(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(barRun).toBeVisible();
  await expect(barRateTicker).toHaveAttribute("data-slide-count", "2");
  await expect(barConsumedSlide).toHaveCount(0);

  // 5. Stopping instances transitions to preserved Last Run inline readout on BillingCard and hides top-bar badge
  await navItem(page, "远端设备").click();
  await page.evaluate(() => {
    const s = (window as any).__state;
    const now = Date.now() / 1000;
    s.runtime.state = "stopped";
    s.runtime.id = undefined;
    s.account = {
      ...s.account,
      logged_in: true,
      balance: 95.44,
      rate: 0,
      assignments: 0,
      checked_at: now,
      current_run: {
        active: false,
        started_at: now - 7500,
        ended_at: now - 300, // exactly 2h total
        start_balance: 100.0,
        end_balance: 95.44,
        consumed: 4.56,
        last_sample_at: now,
        peak_rate: 3.6,
        max_instances: 1,
        samples: 251,
      },
    };
  });

  await expect(runInline).toContainText("上次消耗");
  await expect(runConsumed).toContainText("4.56 CU");
  await expect(runDurationInline).toContainText("上次时长");
  await expect(runDuration).toContainText("2 小时");
  await expect(barRun).toHaveCount(0);
  await expect(barRateTicker).toHaveCount(0);
  await expect(page.locator(".co-billing-rate")).toContainText("0.00 CU/小时");

  // Hovering inline Last Run lines shows frozen duration (2 小时) in tooltip
  await runInline.hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText("上次运行明细");
  await expect(page.locator(".ant-tooltip:visible")).toContainText("2 小时");
  await page.mouse.move(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);

  await runDurationInline.hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText("上次运行明细");
  await expect(page.locator(".ant-tooltip:visible")).toContainText("开始时间");
  await expect(page.locator(".ant-tooltip:visible")).toContainText("结束时间");
  await expect(page.locator(".ant-tooltip:visible")).toContainText("2 小时");
  await page.mouse.move(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);

  // Hovering top BillingBar while idle still shows Last Run summary in tooltip
  await page.locator(".co-billing-strip").hover();
  await expect(page.locator(".ant-tooltip:visible")).toContainText("上次消耗");
  await expect(page.locator(".ant-tooltip:visible")).toContainText("4.56 CU");
  await page.mouse.move(16, 16);
  await expect(page.locator(".ant-tooltip:visible")).toHaveCount(0);
});

test("workflow post-sync auto-release switch enforces Drive onboarding and outputs drawer shows Drive outputs after GPU release", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 820 });
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.setup.drive = false;
    s.setup.drive_authorized = true;
    s.setup.drive_headless = false;
    s.account.email = "sleep@example.com";
    s.runtime.capabilities = [
      "public_api",
      "comfyui",
      "comfyui_hf_token",
      "comfyui_drive_export",
      "comfyui_workflow_auto_release",
    ];
    s.runtime.comfyui = {
      installed: true,
      running: true,
      state: "ready",
      tag: "v0.46.0",
      queue_running: 0,
      queue_pending: 0,
      error: "",
      auto_release: {
        enabled: false,
        state: "idle",
      },
    };
    s.workflows = [
      {
        id: "flux-demo",
        name: "Flux 高清文生图",
        description: "用于自动同步释放回归测试",
        source: "builtin",
        min_vram_mib: 8192,
        node_count: 5,
        fields: [
          {
            key: "3.text",
            label: "提示词",
            node_id: "3",
            input_name: "text",
            field_type: "textarea",
            default: "night sky",
          },
        ],
      },
    ];
    const origCall = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.Command") {
        const req = args[0];
        if (req?.action === "comfyui.auto_release") {
          ((window as any).__calls ||= []).push(req);
          const enabled = Boolean(req?.payload?.enabled);
          s.runtime.comfyui.auto_release = {
            enabled,
            state: enabled ? "armed" : "idle",
          };
          return JSON.stringify(s.runtime.comfyui.auto_release);
        }
        if (req?.action === "comfyui.outputs.drive.sync") {
          ((window as any).__calls ||= []).push(req);
          return JSON.stringify({
            synced: true,
            can_direct_read: true,
            count: s.comfy_outputs.length,
          });
        }
      }
      return origCall(method, ...args);
    };
  });

  await navItem(page, "ComfyUI").click();

  // 1. Open a workflow parameter drawer when Drive is NOT mounted.
  await page.locator(".co-comfy-wf-card-trigger").first().click();
  const paramDrawer = page.locator(".co-comfy-param-drawer-root .ant-drawer-content");
  await expect(paramDrawer).toBeVisible();

  const drawerSwitch = paramDrawer.getByTestId("comfy-drawer-auto-release-switch");
  await expect(drawerSwitch).toBeVisible();
  await expect(drawerSwitch).toHaveAttribute("aria-checked", "false");

  // 2. Clicking the switch without Drive mounted must NOT arm it — must open Drive onboarding modal!
  await drawerSwitch.click();
  await expect(drawerSwitch).toHaveAttribute("aria-checked", "false");
  const driveModal = page.locator(".co-drive-export-modal-wrap .ant-modal-content");
  await expect(driveModal).toBeVisible();
  await expect(driveModal).toContainText("连接 Google 云盘以开启自动释放");
  await expect(
    driveModal.getByRole("button", { name: "授权挂载并开启自动释放" }),
  ).toBeVisible();

  // 3. Simulate completing Drive mount from modal -> auto-arms the switch!
  await driveModal.getByRole("button", { name: "授权挂载并开启自动释放" }).click();
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.operation = null;
    s.auth_url = "";
    s.setup.drive = true;
    s.runtime.drive = {
      connected: true,
      mode: "mount",
      remote_folder: "ColabOne_Drive",
    };
  });

  await expect(driveModal).toBeHidden();
  await expect(drawerSwitch).toHaveAttribute("aria-checked", "true");
  const callsAfterArm = await page.evaluate(() => (window as any).__calls || []);
  expect(
    callsAfterArm.some(
      (c: any) => c.action === "comfyui.auto_release" && c.payload?.enabled === true,
    ),
  ).toBe(true);

  // Close parameter drawer, simulate a running workflow task, verify running progress banner switch mirrors state & toggles off.
  await paramDrawer.locator(".ant-drawer-close").click();
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.tasks = [
      {
        id: "task-night-1",
        kind: "comfyui_run",
        model_id: "flux-demo",
        state: "running",
        progress: 0.42,
        message: "正在推理工作流…",
        error: "",
      },
    ];
  });
  const taskStrip = page.getByTestId("comfy-task-auto-release-strip");
  await expect(taskStrip).toBeVisible();
  await expect(taskStrip).toContainText("已开启 · 同步后自动释放");
  const taskSwitch = page.getByTestId("comfy-task-auto-release-switch");
  await expect(taskSwitch).toHaveAttribute("aria-checked", "true");
  await taskSwitch.click();
  await expect(taskSwitch).toHaveAttribute("aria-checked", "false");

  // 4. Simulate GPU released (stopped) with persisted Google Drive-linked outputs (one Drive API previewable, one DriveFS-only).
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime = { state: "stopped" };
    s.setup.drive = false;
    s.setup.drive_headless = true;
    s.drive_outputs_status = {
      syncing: false,
      can_direct_read: true,
      count: 2,
      error: "",
    };
    s.comfy_outputs = [
      {
        id: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        workflow_id: "digital-human-longcat",
        workflow_name: "口播数字人",
        kind: "video",
        filename: "overnight_avatar.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 12_345_678,
        created_at: 1_760_000_200,
        elapsed: 600,
        storage: "drive",
        drive_synced: true,
        drive_exported: true,
        drive_path: "My Drive/ColabOne_Drive/outputs/overnight_avatar.mp4",
        drive_file_id: "file-overnight-1",
        drive_web_view_link: "https://drive.google.com/file/d/file-overnight-1/view",
        drive_previewable: true,
      },
      {
        id: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        workflow_id: "flux-demo",
        workflow_name: "Flux 高清文生图",
        kind: "image",
        filename: "drivefs_only.png",
        extension: "png",
        mime: "image/png",
        size: 512_000,
        created_at: 1_760_000_100,
        elapsed: 15,
        storage: "drive",
        drive_synced: true,
        drive_exported: true,
        drive_path: "My Drive/ColabOne_Drive/outputs/drivefs_only.png",
        drive_previewable: false,
      },
    ];
  });

  // Outputs trigger button displays count even while GPU is stopped!
  await expect(page.locator(".co-comfy-outputs-trigger")).toContainText("2");
  await page.locator(".co-comfy-outputs-trigger").click();
  const outputsDrawer = page.locator(".co-comfy-outputs-drawer-root .ant-drawer-content");
  await expect(outputsDrawer).toBeVisible();
  await expect(outputsDrawer.getByTestId("comfy-outputs-drive-refresh")).toBeVisible();
  await expect(outputsDrawer.getByTestId("comfy-outputs-drive-pill")).toContainText("已关联 Google 云盘");
  await expect(outputsDrawer.getByTestId("comfy-outputs-storage-bar")).toContainText(
    "GPU 实例已释放",
  );

  // First card (Drive API previewable): preview button & Export Local enabled without GPU, plus "在云盘查看".
  const firstCard = outputsDrawer.locator(".co-comfy-output-item").nth(0);
  await expect(firstCard).toContainText("overnight_avatar.mp4");
  await expect(firstCard.getByTestId("comfy-output-drive-tag")).toContainText("已存至云盘");
  await expect(firstCard.locator(".co-comfy-preview-trigger")).toBeEnabled();
  await expect(firstCard.getByRole("button", { name: "导出到本地" })).toBeEnabled();
  await expect(firstCard.getByTestId("comfy-output-open-drive")).toContainText("在云盘查看");

  // Second card (DriveFS-only record): displays offline Drive frame instead of disabled preview trigger.
  const secondCard = outputsDrawer.locator(".co-comfy-output-item").nth(1);
  await expect(secondCard.getByTestId("comfy-output-drive-offline-frame")).toBeVisible();
  await expect(secondCard.getByTestId("comfy-output-drive-offline-frame")).toContainText(
    "已保存至 Google 云盘",
  );
  await expect(secondCard.getByRole("button", { name: "导出到本地" })).toBeDisabled();
});

test("outputs drawer streams large Drive videos without downloading and displays creation time and CU per card", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 820 });
  await mock(page, false);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.setup.colab = true;
    s.setup.drive = false;
    s.setup.drive_authorized = true;
    s.setup.drive_headless = true;
    s.account.logged_in = true;
    s.account.email = "creator@example.com";
    s.drive_outputs_status = {
      syncing: false,
      can_direct_read: true,
      count: 2,
      error: "",
    };
    s.comfy_outputs = [
      {
        id: "cccccccccccccccccccccccccccccccc",
        workflow_id: "digital-human-longcat",
        workflow_name: "口播数字人",
        kind: "video",
        filename: "large_hd_avatar.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 128_000_000, // 128 MB (> 48 MB legacy Blob cap!)
        created_at: 1_764_093_608,
        elapsed: 600,
        cu_consumed: 2.08,
        cu_rate: 12.48,
        gpu_name: "NVIDIA A100-SXM4-40GB",
        storage: "drive",
        drive_synced: true,
        drive_exported: true,
        drive_path: "My Drive/ColabOne_Drive/outputs/large_hd_avatar.mp4",
        drive_file_id: "file-large-hd-1",
        drive_web_view_link: "https://drive.google.com/file/d/file-large-hd-1/view",
        drive_previewable: true,
      },
      {
        id: "dddddddddddddddddddddddddddddddd",
        workflow_id: "flux-demo",
        workflow_name: "Flux 文生图",
        kind: "video",
        filename: "short_clip.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 8_500_000,
        created_at: 1_764_090_000,
        elapsed: 45,
        cu_consumed: 0.12,
        cu_rate: 9.6,
        cu_estimated: true,
        storage: "drive",
        drive_synced: true,
        drive_exported: true,
        drive_path: "My Drive/ColabOne_Drive/outputs/short_clip.mp4",
        drive_file_id: "file-short-2",
        drive_previewable: true,
      },
      {
        id: "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
        workflow_id: "flux-demo",
        workflow_name: "Flux 快速生图",
        kind: "image",
        filename: "tiny_cost.png",
        extension: "png",
        mime: "image/png",
        size: 120_000,
        created_at: 1_764_086_400,
        elapsed: 5,
        cu_consumed: 0.003,
        cu_rate: 1.96,
        cu_estimated: true,
        storage: "drive",
        drive_synced: true,
        drive_exported: true,
        drive_path: "My Drive/ColabOne_Drive/outputs/tiny_cost.png",
        drive_file_id: "file-tiny-3",
        drive_previewable: false,
      },
    ];

    const origCall = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.OutputPreviewURL") {
        const id = String(args[0] ?? "");
        ((window as any).__previewUrlCalls ||= []).push(id);
        return `http://127.0.0.1:49999/media/test-secret/outputs/${id}`;
      }
      if (method === "ColabOneDesktop.Command" && args[0]?.action === "comfyui.outputs.drive.sync") {
        return JSON.stringify({
          synced: true,
          can_direct_read: true,
          count: s.comfy_outputs.length,
        });
      }
      if (method === "ColabOneDesktop.Command" && args[0]?.action === "comfyui.output.asset") {
        ((window as any).__legacyAssetCalls ||= []).push(args[0]);
      }
      return origCall(method, ...args);
    };
  });

  await navItem(page, "ComfyUI").click();
  await page.locator(".co-comfy-outputs-trigger").click();
  const outputsDrawer = page.locator(".co-comfy-outputs-drawer-root .ant-drawer-content");
  await expect(outputsDrawer).toBeVisible();

  const firstCard = outputsDrawer.locator(".co-comfy-output-item").nth(0);
  const secondCard = outputsDrawer.locator(".co-comfy-output-item").nth(1);
  const thirdCard = outputsDrawer.locator(".co-comfy-output-item").nth(2);

  // 1. All cards show creation time (YYYY-MM-DD HH:mm:ss) and clean CU copy (no "约 < 0.01 CU")!
  await expect(firstCard.getByTestId("comfy-output-created-at")).toHaveText(
    /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/,
  );
  await expect(secondCard.getByTestId("comfy-output-created-at")).toHaveText(
    /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/,
  );
  await expect(firstCard.getByTestId("comfy-output-cu")).toContainText("2.08 CU");
  await expect(secondCard.getByTestId("comfy-output-cu")).toContainText("约 0.12 CU");
  await expect(thirdCard.getByTestId("comfy-output-cu")).toHaveText("< 0.01 CU");

  // 2. 128 MB Drive video is NOT blocked by 48 MB notice — offers direct Drive streaming preview!
  await expect(firstCard.locator(".co-comfy-preview-large-notice")).toHaveCount(0);
  const previewBtn = firstCard.locator(".co-comfy-preview-trigger");
  await expect(previewBtn).toBeEnabled();
  await expect(previewBtn).toContainText("云盘在线预览");

  // 3. Clicking preview streams via OutputPreviewURL (NO full-file comfyui.output.asset download)!
  let sawMediaRequest = false;
  let sawRangeHeader = "";
  let releaseMediaRoute: (() => void) | null = null;
  const mediaRouteDone = new Promise<void>((resolve) => {
    releaseMediaRoute = resolve;
  });
  await page.route(
    "http://127.0.0.1:49999/media/test-secret/outputs/*",
    async (route) => {
      sawMediaRequest = true;
      sawRangeHeader = route.request().headers()["range"] || "";
      await mediaRouteDone;
      await route.abort();
    },
  );
  await previewBtn.click();
  const videoEl = firstCard.locator("video");
  await expect(videoEl).toBeVisible();
  await expect(firstCard.getByTestId("comfy-output-stream-buffering")).toBeVisible();
  await expect(videoEl).toHaveAttribute(
    "src",
    "http://127.0.0.1:49999/media/test-secret/outputs/cccccccccccccccccccccccccccccccc",
  );
  await expect.poll(() => sawMediaRequest).toBe(true);
  expect(sawRangeHeader).toMatch(/^bytes=0-/);
  releaseMediaRoute?.();
  await expect(firstCard.getByTestId("comfy-output-stream-buffering")).toHaveCount(0);
  const [previewCalls, legacyAssetCalls] = await page.evaluate(() => [
    (window as any).__previewUrlCalls || [],
    (window as any).__legacyAssetCalls || [],
  ]);
  expect(previewCalls).toEqual(["cccccccccccccccccccccccccccccccc"]);
  expect(legacyAssetCalls).toHaveLength(0);
});

test("Fashion Try-On pose queue keeps horizontal scrollbar visible on overflow and supports direct drag-to-scroll on desktop and mobile", async ({
  page,
  browser,
}) => {
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
  }, comfyCatalog);

  await navItem(page, "ComfyUI").click();
  const fashionCard = page.locator(
    '.co-comfy-workflow-item[data-workflow-entry-key="fashion-tryon-h3"]',
  );
  await expect(fashionCard).toBeVisible();
  await fashionCard.click();

  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();

  const queueStrip = paramDrawer.getByTestId("comfy-fashion-pose-queue");
  const scrollbar = paramDrawer.getByTestId("comfy-fashion-pose-scrollbar");
  const thumb = paramDrawer.getByTestId("comfy-fashion-pose-scrollbar-thumb");
  const assertPointerHits = async (
    target: ReturnType<typeof page.locator>,
    x: number,
    y: number,
  ) => {
    expect(await target.evaluate(
      (element, point) => element.contains(document.elementFromPoint(point.x, point.y)),
      { x, y },
    )).toBe(true);
  };

  // 1. Default 6-pose pack overflows horizontally; always-visible scrollbar appears immediately.
  await expect(queueStrip).toBeVisible();
  await expect(scrollbar).toBeVisible();
  await expect(thumb).toBeVisible();
  const initialOverflow = await queueStrip.evaluate((el) => ({
    scrollWidth: el.scrollWidth,
    clientWidth: el.clientWidth,
    scrollLeft: el.scrollLeft,
  }));
  expect(initialOverflow.scrollWidth).toBeGreaterThan(initialOverflow.clientWidth);
  expect(initialOverflow.scrollLeft).toBe(0);

  // 2. Switching through all quick pack presets (including non-overflowing <-> overflowing
  // transitions) toggles the scrollbar cleanly and keeps every card's icon & text strictly
  // contained inside its own card border box (zero vertical/horizontal spillover).
  const assertAllPoseCardsContained = async () => {
    const violations = await paramDrawer.evaluate((drawerEl) => {
      const issues: string[] = [];
      const cards = drawerEl.querySelectorAll<HTMLElement>(".co-pose-shot-card");
      cards.forEach((card, idx) => {
        const cr = card.getBoundingClientRect();
        if (cr.width <= 0 || cr.height <= 0) {
          issues.push(`card[${idx}] has empty rect`);
          return;
        }
        const parts = card.querySelectorAll<HTMLElement>(
          ".co-pose-shot-top, .co-pose-shot-body, .co-pose-shot-visual, .co-pose-shot-label, .co-pose-shot-view",
        );
        parts.forEach((part) => {
          const pr = part.getBoundingClientRect();
          if (
            pr.top < cr.top - 0.5 ||
            pr.bottom > cr.bottom + 0.5 ||
            pr.left < cr.left - 0.5 ||
            pr.right > cr.right + 0.5
          ) {
            issues.push(
              `card[${idx}] ${part.className} spilled outside card rect (${JSON.stringify({
                card: { t: cr.top, b: cr.bottom, l: cr.left, r: cr.right },
                part: { t: pr.top, b: pr.bottom, l: pr.left, r: pr.right },
              })})`,
            );
          }
        });
      });
      const tabsEl = drawerEl.querySelector<HTMLElement>(".co-pose-tabs");
      if (tabsEl && tabsEl.scrollHeight - tabsEl.clientHeight > 1) {
        issues.push(
          `tabs vertical overflow: scrollHeight=${tabsEl.scrollHeight} clientHeight=${tabsEl.clientHeight}`,
        );
      }
      return issues;
    });
    expect(violations).toEqual([]);
  };

  await assertAllPoseCardsContained();
  await paramDrawer.getByTestId("comfy-fashion-pack-hero_1").click();
  await expect(scrollbar).toHaveCount(0);
  await assertAllPoseCardsContained();
  await paramDrawer.getByTestId("comfy-fashion-pack-full_6").click();
  await expect(scrollbar).toBeVisible();
  await assertAllPoseCardsContained();
  await paramDrawer.getByTestId("comfy-fashion-pack-core_4").click();
  await assertAllPoseCardsContained();
  await paramDrawer.getByTestId("comfy-fashion-pack-hero_1").click();
  await expect(scrollbar).toHaveCount(0);
  await paramDrawer.getByTestId("comfy-fashion-pack-kids_4").click();
  await assertAllPoseCardsContained();
  await paramDrawer.getByTestId("comfy-fashion-pose-clear").click();
  await expect(scrollbar).toHaveCount(0);
  await paramDrawer.getByTestId("comfy-fashion-pack-full_6").click();
  await expect(scrollbar).toBeVisible();
  await assertAllPoseCardsContained();

  // 3. Pack buttons can be visible while the track remains below the drawer
  // viewport. Bring the actual track into view before using real pointer input.
  await scrollbar.scrollIntoViewIfNeeded();
  await expect(scrollbar).toBeInViewport({ ratio: 1 });
  const barBox = await scrollbar.boundingBox();
  expect(barBox).not.toBeNull();
  await scrollbar.click({
    position: { x: barBox!.width * 0.85, y: barBox!.height / 2 },
  });
  const afterTrackClick = await queueStrip.evaluate((el) => el.scrollLeft);
  expect(afterTrackClick).toBeGreaterThan(80);
  await expect
    .poll(async () => Number(await scrollbar.getAttribute("aria-valuenow")))
    .toBeGreaterThan(30);

  // 4. Dragging the scrollbar thumb all the way left returns scrollLeft back to 0.
  const thumbBox = await thumb.boundingBox();
  expect(thumbBox).not.toBeNull();
  await assertPointerHits(thumb, thumbBox!.x + thumbBox!.width / 2, thumbBox!.y + thumbBox!.height / 2);
  await page.mouse.move(
    thumbBox!.x + thumbBox!.width / 2,
    thumbBox!.y + thumbBox!.height / 2,
  );
  await page.mouse.down();
  await page.mouse.move(barBox!.x + 4, thumbBox!.y + thumbBox!.height / 2, {
    steps: 8,
  });
  await page.mouse.up();
  await expect
    .poll(() => queueStrip.evaluate((el) => el.scrollLeft))
    .toBeLessThan(10);

  // 5. Direct grab-and-drag on pose cards scrolls horizontally without accidentally entering edit mode.
  const secondCard = paramDrawer.getByTestId("comfy-fashion-shot-1");
  await secondCard.scrollIntoViewIfNeeded();
  await expect(secondCard).toBeInViewport();
  const cardBox = await secondCard.boundingBox();
  expect(cardBox).not.toBeNull();
  await assertPointerHits(secondCard, cardBox!.x + cardBox!.width / 2, cardBox!.y + cardBox!.height / 2);
  await page.mouse.move(
    cardBox!.x + cardBox!.width / 2,
    cardBox!.y + cardBox!.height / 2,
  );
  await page.mouse.down();
  await page.mouse.move(
    cardBox!.x + cardBox!.width / 2 - 220,
    cardBox!.y + cardBox!.height / 2,
    { steps: 10 },
  );
  await page.mouse.up();
  const afterCardDrag = await queueStrip.evaluate((el) => el.scrollLeft);
  expect(afterCardDrag).toBeGreaterThan(150);
  await expect(secondCard).toHaveAttribute("aria-pressed", "false");

  // 6. Plain click on a pose card enters replace mode, and clicking a preset replaces it.
  const fifthCard = paramDrawer.getByTestId("comfy-fashion-shot-4");
  await fifthCard.click();
  await expect(fifthCard).toHaveAttribute("aria-pressed", "true");
  await paramDrawer.getByTestId("comfy-fashion-preset-pose_16").click();
  await expect(fifthCard).toHaveAttribute("aria-pressed", "false");
  await expect(fifthCard).toContainText("自然迈步迎面抓拍");

  // 6b. Dark theme keeps the scrollbar rail and thumb visibly contrasted without polluting html root.
  await page.evaluate(() => {
    document.documentElement.setAttribute("data-theme", "dark");
  });
  await expect
    .poll(() => thumb.evaluate((el) => getComputedStyle(el).backgroundColor))
    .toContain("255, 255, 255");
  await expect
    .poll(() =>
      scrollbar
        .locator(".co-pose-queue-scrollbar-rail")
        .evaluate((el) => getComputedStyle(el).backgroundColor),
    )
    .toContain("255, 255, 255");
  const darkRootBg = await page.evaluate(
    () => getComputedStyle(document.documentElement).backgroundColor,
  );
  expect(darkRootBg).toBe("rgb(11, 12, 14)");

  // 7. Mobile touch viewport (390x844, hasTouch + isMobile): real touch drag on pose cards,
  // touch drag on always-visible scrollbar, and tap-to-replace pose shots cleanly.
  const mobileCtx = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
    locale: "zh-CN",
  });
  try {
    const mobilePage = await mobileCtx.newPage();
    const cdp = await mobileCtx.newCDPSession(mobilePage);
    await mock(mobilePage, true);
    await mobilePage.evaluate((cat: any) => {
      const s = (window as any).__state;
      s.workflows = cat.templates;
      s.tts_engines = cat.tts_engines;
    }, comfyCatalog);

    await mobilePage
      .getByTestId("mobile-bottom-nav")
      .getByRole("button", { name: "ComfyUI", exact: true })
      .tap();
    const mobileFashionCard = mobilePage.locator(
      '.co-comfy-workflow-item[data-workflow-entry-key="fashion-tryon-h3"]',
    );
    await expect(mobileFashionCard).toBeVisible();
    await mobileFashionCard.tap();

    const mobileDrawer = mobilePage.locator(
      ".co-comfy-param-drawer-root .ant-drawer-content",
    );
    await expect(mobileDrawer).toBeVisible();

    const mobileQueue = mobileDrawer.getByTestId("comfy-fashion-pose-queue");
    const mobileScrollbar = mobileDrawer.getByTestId(
      "comfy-fashion-pose-scrollbar",
    );
    const mobileThumb = mobileDrawer.getByTestId(
      "comfy-fashion-pose-scrollbar-thumb",
    );
    await mobileQueue.scrollIntoViewIfNeeded();
    await expect(mobileScrollbar).toBeVisible();
    await expect(mobileThumb).toBeVisible();

    const mobileDocOverflow = await mobilePage.evaluate(
      () =>
        document.documentElement.scrollWidth -
        document.documentElement.clientWidth,
    );
    expect(mobileDocOverflow).toBeLessThanOrEqual(1);

    const touchDrag = async (
      startX: number,
      startY: number,
      endX: number,
      endY: number,
      steps = 10,
    ) => {
      await cdp.send("Input.dispatchTouchEvent", {
        type: "touchStart",
        touchPoints: [{ x: Math.round(startX), y: Math.round(startY), id: 1 }],
      });
      for (let i = 1; i <= steps; i += 1) {
        const ratio = i / steps;
        await cdp.send("Input.dispatchTouchEvent", {
          type: "touchMove",
          touchPoints: [
            {
              x: Math.round(startX + (endX - startX) * ratio),
              y: Math.round(startY + (endY - startY) * ratio),
              id: 1,
            },
          ],
        });
        await mobilePage.waitForTimeout(16);
      }
      await mobilePage.waitForTimeout(80);
      await cdp.send("Input.dispatchTouchEvent", {
        type: "touchEnd",
        touchPoints: [],
      });
    };

    // Real touch swipe directly on pose cards scrolls horizontally without toggling edit mode.
    const mobileCard1 = mobileDrawer.getByTestId("comfy-fashion-shot-1");
    await mobileCard1.scrollIntoViewIfNeeded();
    await expect(mobileCard1).toBeInViewport();
    const mCardBox = await mobileCard1.boundingBox();
    expect(mCardBox).not.toBeNull();
    await assertPointerHits(mobileCard1, mCardBox!.x + mCardBox!.width * 0.8, mCardBox!.y + mCardBox!.height / 2);
    await touchDrag(
      mCardBox!.x + mCardBox!.width * 0.8,
      mCardBox!.y + mCardBox!.height / 2,
      mCardBox!.x - 140,
      mCardBox!.y + mCardBox!.height / 2,
      10,
    );
    await expect
      .poll(() => mobileQueue.evaluate((el) => el.scrollLeft))
      .toBeGreaterThan(80);
    await expect(mobileCard1).toHaveAttribute("aria-pressed", "false");

    // Touch dragging the always-visible scrollbar thumb right then back left scrubs scrollLeft cleanly.
    await mobileScrollbar.scrollIntoViewIfNeeded();
    await expect(mobileScrollbar).toBeInViewport({ ratio: 1 });
    await expect(mobileThumb).toBeInViewport();
    const mBarBox = await mobileScrollbar.boundingBox();
    const mThumbBox = await mobileThumb.boundingBox();
    expect(mBarBox).not.toBeNull();
    expect(mThumbBox).not.toBeNull();
    await assertPointerHits(mobileThumb, mThumbBox!.x + mThumbBox!.width / 2, mThumbBox!.y + mThumbBox!.height / 2);
    await touchDrag(
      mThumbBox!.x + mThumbBox!.width / 2,
      mThumbBox!.y + mThumbBox!.height / 2,
      mBarBox!.x + mBarBox!.width - 6,
      mThumbBox!.y + mThumbBox!.height / 2,
      8,
    );
    const mobileMaxScrolled = await mobileQueue.evaluate((el) => el.scrollLeft);
    expect(mobileMaxScrolled).toBeGreaterThan(200);

    await expect(mobileThumb).toBeInViewport();
    const mThumbRightBox = await mobileThumb.boundingBox();
    expect(mThumbRightBox).not.toBeNull();
    await assertPointerHits(mobileThumb, mThumbRightBox!.x + mThumbRightBox!.width / 2, mThumbRightBox!.y + mThumbRightBox!.height / 2);
    await touchDrag(
      mThumbRightBox!.x + mThumbRightBox!.width / 2,
      mThumbRightBox!.y + mThumbRightBox!.height / 2,
      mBarBox!.x + 4,
      mThumbRightBox!.y + mThumbRightBox!.height / 2,
      8,
    );
    await expect
      .poll(() => mobileQueue.evaluate((el) => el.scrollLeft))
      .toBeLessThan(15);

    // Let any compositor fling momentum settle, then verify tapping a shot card selects it
    // cleanly for replacement (without triggering nearby promote/remove buttons) and replaces it.
    await mobilePage.waitForTimeout(350);
    await mobileCard1.tap();
    await expect(mobileCard1).toHaveAttribute("aria-pressed", "true");
    await mobileDrawer.getByTestId("comfy-fashion-preset-pose_16").tap();
    await expect(mobileCard1).toHaveAttribute("aria-pressed", "false");
    await expect(mobileCard1).toContainText("自然迈步迎面抓拍");
  } finally {
    await mobileCtx.close();
  }
});

test("Reference photo lightbox supports left/right switching and latest completed workflow banner deep-links into Outputs gallery", async ({
  page,
}) => {
  const tinyPng = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
    "base64",
  );
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.comfy_outputs = [];
    const origCall = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.OutputPreviewURL") {
        const id = String(args[0] ?? "");
        return `http://127.0.0.1:49998/media/test-secret/outputs/${id}`;
      }
      if (
        method === "ColabOneDesktop.Command" &&
        args[0]?.action === "comfyui.upload"
      ) {
        const name = String(args[0]?.payload?.filename || "ref.png");
        return JSON.stringify({ name });
      }
      return origCall(method, ...args);
    };
  }, comfyCatalog);

  await page.route(
    "http://127.0.0.1:49998/media/test-secret/outputs/*",
    async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "image/png",
        body: tinyPng,
      });
    },
  );

  await navItem(page, "ComfyUI").click();

  // 1. Open Fashion Try-On drawer and upload 3 model reference photos.
  const fashionCard = page.locator(
    '.co-comfy-workflow-item[data-workflow-entry-key="fashion-tryon-h3"]',
  );
  await expect(fashionCard).toBeVisible();
  await fashionCard.click();

  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();

  const modelGroup = paramDrawer.getByTestId("comfy-fashion-group-model");
  await modelGroup.locator('input[type="file"]').setInputFiles([
    { name: "model-1.png", mimeType: "image/png", buffer: tinyPng },
    { name: "model-2.png", mimeType: "image/png", buffer: tinyPng },
    { name: "model-3.png", mimeType: "image/png", buffer: tinyPng },
  ]);
  await expect(modelGroup.locator(".co-fashion-card")).toHaveCount(3);

  // Open full-size lightbox on photo #1 and verify left/right button + keyboard + thumbnail switching.
  await modelGroup
    .locator(".co-fashion-card")
    .nth(0)
    .locator(".co-fashion-thumb-trigger")
    .click();
  const modelPreviewModal = page.getByTestId("fashion-preview-modal-model");
  await expect(modelPreviewModal).toBeVisible();
  await expect(modelPreviewModal.getByTestId("fashion-preview-counter")).toHaveText(
    "1 / 3",
  );
  await expect(modelPreviewModal.locator(".co-fashion-preview-filename")).toHaveText(
    "model-1.png",
  );

  await modelPreviewModal.getByTestId("fashion-preview-next").click();
  await expect(modelPreviewModal.getByTestId("fashion-preview-counter")).toHaveText(
    "2 / 3",
  );
  await expect(modelPreviewModal.locator(".co-fashion-preview-filename")).toHaveText(
    "model-2.png",
  );

  await page.keyboard.press("ArrowRight");
  await expect(modelPreviewModal.getByTestId("fashion-preview-counter")).toHaveText(
    "3 / 3",
  );
  await expect(modelPreviewModal.locator(".co-fashion-preview-filename")).toHaveText(
    "model-3.png",
  );

  // Wraps around cleanly on next, and steps back cleanly on prev.
  await page.keyboard.press("ArrowRight");
  await expect(modelPreviewModal.getByTestId("fashion-preview-counter")).toHaveText(
    "1 / 3",
  );
  await modelPreviewModal.getByTestId("fashion-preview-prev").click();
  await expect(modelPreviewModal.getByTestId("fashion-preview-counter")).toHaveText(
    "3 / 3",
  );

  // Clicking thumbnail #2 jumps straight to photo #2.
  await modelPreviewModal
    .getByTestId("fashion-preview-thumbs")
    .locator(".co-fashion-preview-thumb-btn")
    .nth(1)
    .click();
  await expect(modelPreviewModal.getByTestId("fashion-preview-counter")).toHaveText(
    "2 / 3",
  );
  await expect(modelPreviewModal.locator(".co-fashion-preview-filename")).toHaveText(
    "model-2.png",
  );

  await page.keyboard.press("Escape");
  await expect(modelPreviewModal).toHaveCount(0);

  // 2. Upload 2 pose reference photos in Pose Studio and verify lightbox left/right switching too.
  await paramDrawer.getByTestId("comfy-fashion-pose-tab-reference").click();
  const poseStudio = paramDrawer.getByTestId("comfy-fashion-pose-studio");
  await poseStudio.locator('input[type="file"]').setInputFiles([
    { name: "pose-a.png", mimeType: "image/png", buffer: tinyPng },
    { name: "pose-b.png", mimeType: "image/png", buffer: tinyPng },
  ]);
  await expect(poseStudio.locator(".co-pose-ref-thumb-btn")).toHaveCount(2);
  await poseStudio.locator(".co-pose-ref-thumb-btn").nth(0).click();

  const posePreviewModal = page.getByTestId("pose-ref-preview-modal");
  await expect(posePreviewModal).toBeVisible();
  await expect(posePreviewModal.getByTestId("pose-ref-preview-counter")).toHaveText(
    "1 / 2",
  );
  await expect(posePreviewModal.locator(".co-pose-preview-filename")).toHaveText(
    "pose-a.png",
  );
  await posePreviewModal.getByTestId("pose-ref-preview-next").click();
  await expect(posePreviewModal.getByTestId("pose-ref-preview-counter")).toHaveText(
    "2 / 2",
  );
  await expect(posePreviewModal.locator(".co-pose-preview-filename")).toHaveText(
    "pose-b.png",
  );
  await page.keyboard.press("ArrowLeft");
  await expect(posePreviewModal.getByTestId("pose-ref-preview-counter")).toHaveText(
    "1 / 2",
  );

  await page.keyboard.press("Escape");
  await expect(posePreviewModal).toHaveCount(0);

  // Close parameter drawer to test the bottom-dock completion banner.
  await paramDrawer.locator(".ant-drawer-close").click();
  await expect(paramDrawer).not.toBeVisible();

  // 3. Running task shows bottom progress dock; completion replaces that exact bottom dock slot with the latest completed banner.
  const nowSec = Math.floor(Date.now() / 1000);
  const completedAtSec = nowSec;
  const expectedClock = await page.evaluate((sec: number) => {
    const d = new Date(sec * 1000);
    const p = (n: number) => String(n).padStart(2, "0");
    return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  }, completedAtSec);

  await page.evaluate((ts: number) => {
    const s = (window as any).__state;
    s.runtime.tasks = [
      {
        id: "task-fashion-e2e-1",
        kind: "comfyui_run",
        model_id: "fashion-tryon-h3",
        state: "running",
        progress: 0.45,
        message: "正在生成第 2/6 张姿势",
        created_at: ts - 20,
      },
    ];
  }, completedAtSec);

  const runningBottomDock = page.locator(".co-task-dock:not(.co-task-dock-completed)");
  await expect(runningBottomDock).toBeVisible();
  const runningDockBox = await runningBottomDock.boundingBox();
  expect(runningDockBox).not.toBeNull();
  await expect(page.getByTestId("comfy-latest-completed-banner")).toHaveCount(0);

  await page.evaluate((ts: number) => {
    const s = (window as any).__state;
    s.runtime.tasks = [
      {
        id: "task-fashion-e2e-1",
        kind: "comfyui_run",
        model_id: "fashion-tryon-h3",
        state: "completed",
        progress: 1,
        message: "已完成",
        created_at: ts - 20,
        finished_at: ts,
        elapsed_seconds: 20,
      },
    ];
    s.comfy_outputs = [
      {
        id: "11111111111111111111111111111111",
        workflow_id: "fashion-tryon-h3",
        workflow_name: "AI 模特换装棚拍",
        filename: "00_抠衣质检_正面主图.png",
        extension: "png",
        mime: "image/png",
        kind: "image",
        size: 1200,
        created_at: ts - 5,
        elapsed: 4,
        task_id: "task-fashion-e2e-1",
      },
      {
        id: "22222222222222222222222222222222",
        workflow_id: "fashion-tryon-h3",
        workflow_name: "AI 模特换装棚拍",
        filename: "01_正面标准站姿.png",
        extension: "png",
        mime: "image/png",
        kind: "image",
        size: 2400,
        created_at: ts - 2,
        elapsed: 8,
        task_id: "task-fashion-e2e-1",
      },
      {
        id: "33333333333333333333333333333333",
        workflow_id: "fashion-tryon-h3",
        workflow_name: "AI 模特换装棚拍",
        filename: "02_轻提裙摆.png",
        extension: "png",
        mime: "image/png",
        kind: "image",
        size: 2600,
        created_at: ts,
        elapsed: 8,
        task_id: "task-fashion-e2e-1",
      },
    ];
  }, completedAtSec);

  const completedBanner = page.getByTestId("comfy-latest-completed-banner");
  await expect(completedBanner).toBeVisible();
  // Verify the banner sits in the bottom `.co-task-dock` slot (NOT in the top engine card).
  await expect(completedBanner).toHaveClass(/co-task-dock-completed/);
  await expect(
    page.locator(".co-comfy-engine-card [data-testid='comfy-latest-completed-banner']"),
  ).toHaveCount(0);
  const completedDockBox = await completedBanner.boundingBox();
  expect(completedDockBox).not.toBeNull();
  expect(
    Math.abs((completedDockBox!.y + completedDockBox!.height) - (runningDockBox!.y + runningDockBox!.height)),
  ).toBeLessThanOrEqual(8);
  await expect(
    completedBanner.getByTestId("comfy-latest-completed-text"),
  ).toContainText(`${expectedClock} 已完成「AI 模特换装棚拍」`);
  await expect(
    completedBanner.getByTestId("comfy-latest-completed-count"),
  ).toHaveText("共 2 件作品");

  // 4. Clicking "查看" ONCE opens BOTH the Outputs drawer and the Output Gallery modal on the first deliverable AND immediately closes the bottom banner.
  await completedBanner.getByTestId("comfy-latest-completed-view-btn").click();
  await expect(completedBanner).toHaveCount(0);
  const outputsDrawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(outputsDrawer).toBeVisible();
  const galleryModal = page.getByTestId("output-gallery-modal");
  await expect(galleryModal).toBeVisible();
  await expect(galleryModal).toContainText("01_正面标准站姿.png");

  // Close gallery modal and outputs drawer; banner stays closed even when navigating away and back.
  await galleryModal.getByTestId("output-gallery-close").click();
  await expect(galleryModal).not.toBeVisible();
  await outputsDrawer.locator(".ant-drawer-close").click();
  await expect(outputsDrawer).not.toBeVisible();
  await expect(completedBanner).toHaveCount(0);

  // Switch to Settings, then complete a newer run -> bottom banner appears even on Settings, and clicking "忽略" ONCE closes it persistently.
  await navItem(page, "设置").click();
  await expect(completedBanner).toHaveCount(0);

  const newerSec = completedAtSec + 3;
  await page.evaluate((ts: number) => {
    const s = (window as any).__state;
    s.runtime.tasks = [
      {
        id: "task-digital-human-e2e-2",
        kind: "comfyui_run",
        model_id: "digital-human-infinitetalk",
        state: "completed",
        progress: 1,
        message: "已完成",
        created_at: ts - 15,
        finished_at: ts,
        elapsed_seconds: 15,
      },
    ];
    s.comfy_outputs = [
      {
        id: "44444444444444444444444444444444",
        workflow_id: "digital-human-infinitetalk",
        workflow_name: "口播数字人",
        filename: "avatar_talk.mp4",
        extension: "mp4",
        mime: "video/mp4",
        kind: "video",
        size: 512000,
        created_at: ts,
        elapsed: 15,
        task_id: "task-digital-human-e2e-2",
      },
      ...s.comfy_outputs,
    ];
  }, newerSec);
  await expect(completedBanner).toBeVisible();
  await expect(
    completedBanner.getByTestId("comfy-latest-completed-text"),
  ).toContainText("口播数字人");

  await completedBanner.getByTestId("comfy-latest-completed-dismiss-btn").click();
  await expect(completedBanner).toHaveCount(0);

  // Switching to ComfyUI keeps the dismissed banner hidden.
  await navItem(page, "ComfyUI").click();
  await expect(completedBanner).toHaveCount(0);

  // One more run completes while on Settings -> clicking "查看" jumps directly to ComfyUI Outputs + Gallery modal AND closes the banner!
  await navItem(page, "设置").click();
  const thirdSec = completedAtSec + 6;
  await page.evaluate((ts: number) => {
    const s = (window as any).__state;
    s.runtime.tasks = [
      {
        id: "task-digital-human-e2e-3",
        kind: "comfyui_run",
        model_id: "digital-human-infinitetalk",
        state: "completed",
        progress: 1,
        message: "已完成",
        created_at: ts - 10,
        finished_at: ts,
        elapsed_seconds: 10,
      },
    ];
    s.comfy_outputs = [
      {
        id: "55555555555555555555555555555555",
        workflow_id: "digital-human-infinitetalk",
        workflow_name: "口播数字人",
        filename: "avatar_jump.mp4",
        extension: "mp4",
        mime: "video/mp4",
        kind: "video",
        size: 612000,
        created_at: ts,
        elapsed: 10,
        task_id: "task-digital-human-e2e-3",
      },
      ...s.comfy_outputs,
    ];
  }, thirdSec);
  await expect(completedBanner).toBeVisible();
  await completedBanner.getByTestId("comfy-latest-completed-view-btn").click();
  await expect(completedBanner).toHaveCount(0);
  await expect(outputsDrawer).toBeVisible();
  await expect(galleryModal).toBeVisible();
  await expect(galleryModal).toContainText("avatar_jump.mp4");
});

test("Fashion Pose Studio 3D articulated mannequin workbench supports desktop and mobile posing, finger gestures, and lossless re-editing", async ({
  page,
}) => {
  test.setTimeout(60_000);
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat: any) => {
    const s = (window as any).__state;
    s.workflows = cat.templates;
    s.tts_engines = cat.tts_engines;
    s.comfy_outputs = [];
  }, comfyCatalog);

  await navItem(page, "ComfyUI").click();

  const fashionCard = page.locator(
    '.co-comfy-workflow-item[data-workflow-entry-key="fashion-tryon-h3"]',
  );
  await expect(fashionCard).toBeVisible();
  await fashionCard.click();

  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();

  // Switch to the 2nd "3D 人偶摆姿" tab and open the lazy-loaded 3D workbench modal.
  await paramDrawer.getByTestId("comfy-fashion-pose-tab-pose3d").click();
  const pose3dPanel = paramDrawer.getByTestId("comfy-fashion-pose-panel-pose3d");
  await expect(pose3dPanel).toBeVisible();

  await pose3dPanel.getByTestId("comfy-fashion-pose3d-open-btn").click();
  const canvasHost = page.getByTestId("pose3d-canvas-host");
  await expect(canvasHost).toBeVisible({ timeout: 15000 });

  // Switch to child body proportions, apply a starter pose, mirror, set peace hand gesture, and save.
  await page.getByTestId("pose3d-body-child").click();
  await expect(page.getByTestId("pose3d-body-child")).toHaveClass(/is-active/);
  await page.getByTestId("pose3d-preset-kids_wave").click();
  await page.getByTestId("pose3d-mirror-btn").click();

  await page.getByTestId("pose3d-tab-hands").click();
  await page.getByTestId("pose3d-hand-preset-peace").click();

  await page.getByTestId("pose3d-mode-fk").click();
  await expect(page.getByTestId("pose3d-mode-fk")).toHaveClass(/is-active/);
  await page.getByTestId("pose3d-mode-ik").click();
  await expect(page.getByTestId("pose3d-mode-ik")).toHaveClass(/is-active/);

  await page.getByTestId("pose3d-tab-output").click();
  await page.locator("#co-pose3d-label-input").fill("童模比耶挥手");
  await page.locator("#co-pose3d-note-input").fill("右手轻比耶，开心自然微笑");

  await page.getByTestId("pose3d-confirm-btn").click();
  await expect(canvasHost).toHaveCount(0);

  // Verify the saved 3D pose appears in the pose3d list and queue strip with rendered preview image.
  const savedRow = pose3dPanel.getByTestId("comfy-fashion-pose3d-row-pipeline.pose_3d_1");
  await expect(savedRow).toBeVisible();
  await expect(savedRow).toContainText("童模比耶挥手");
  await expect(savedRow.locator("img.co-pose-ref-thumb-img")).toBeVisible();

  const queueStrip = paramDrawer.getByTestId("comfy-fashion-pose-queue");
  await expect(queueStrip).toContainText("3D 人偶");
  await expect(queueStrip).toContainText("童模比耶挥手");

  // Re-open via "重新摆姿" and confirm saved child body proportions are restored losslessly,
  // and pressing Escape closes ONLY the 3D modal while keeping the Parameter Drawer open underneath.
  await pose3dPanel.getByTestId("comfy-fashion-pose3d-repose-pipeline.pose_3d_1").click();
  await expect(canvasHost).toBeVisible();
  await expect(page.getByTestId("pose3d-body-child")).toHaveClass(/is-active/);
  await page.keyboard.press("Escape");
  await expect(canvasHost).toHaveCount(0);
  await expect(paramDrawer).toBeVisible();

  // Verify mobile fullscreen workbench layout (< 900px) renders mobile confirm CTA cleanly.
  await page.setViewportSize({ width: 390, height: 844 });
  await pose3dPanel.getByTestId("comfy-fashion-pose3d-quick-male").click();
  await expect(canvasHost).toBeVisible();
  await expect(page.getByTestId("pose3d-body-male")).toHaveClass(/is-active/);
  await expect(page.getByTestId("pose3d-confirm-mobile-btn")).toBeVisible();
  await page.getByTestId("pose3d-confirm-mobile-btn").click();
  await expect(canvasHost).toHaveCount(0);
  await expect(
    pose3dPanel.getByTestId("comfy-fashion-pose3d-row-pipeline.pose_3d_2"),
  ).toBeVisible();
});

async function colabOnePrepareFashionAPIReview(page: any, ready: boolean) {
  const catalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, ready);
  await page.evaluate((cat: any) => {
    const w = window as any;
    const state = w.__state;
    state.workflows = cat.templates;
    state.tts_engines = cat.tts_engines;
    state.ai_providers = Object.fromEntries(
      ["openai", "volcengine"].map((provider_id) => [
        provider_id,
        {
          provider_id,
          configured: true,
          prompt_ready: provider_id === "openai",
          image_ready: true,
          base_url: "https://provider.invalid/v1",
          text_model: "text-model",
          image_model: "image-model",
          has_api_key: true,
          masked_api_key: "saved-key",
        },
      ]),
    );
    const previousCall = w.mygo.call;
    w.mygo.call = async (method: string, ...args: any[]) => {
      if (method !== "ColabOneDesktop.Command")
        return previousCall(method, ...args);
      const request = args[0];
      if (request?.action === "ai.providers.get") {
        w.__calls.push(request);
        return JSON.stringify({ providers: state.ai_providers });
      }
      if (request?.action === "fashion.tryon.run_api") {
        w.__calls.push(request);
        return JSON.stringify({
          ok: true,
          task: { id: "local-api-task", state: "running" },
        });
      }
      if (request?.action === "ai.prompts.generate") {
        w.__calls.push(request);
        return JSON.stringify({
          ok: true,
          chips: ["A full body pose", "A side view pose"],
        });
      }
      return previousCall(method, ...args);
    };
  }, catalog);
  await navItem(page, "ComfyUI").click();
  const card = page.locator(
    '.co-comfy-workflow-item[data-workflow-entry-key="fashion-tryon-h3"]',
  );
  await expect(card).toBeVisible();
  await card.click();
  const drawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(drawer).toBeVisible();
  return drawer;
}

for (const ready of [false, true]) {
  test(
    "Fashion API review submits local references without Colab upload with GPU " +
      (ready ? "online" : "offline"),
    async ({ page }) => {
      const drawer = await colabOnePrepareFashionAPIReview(page, ready);
      await drawer.getByTestId("fashion-run-engine-openai").click();
      const image = Buffer.from(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
        "base64",
      );
      for (const group of ["model", "garment"]) {
        const photoGroup = drawer.getByTestId("comfy-fashion-group-" + group);
        await photoGroup.locator('input[type="file"]').setInputFiles({
          name: group + "-api.png",
          mimeType: "image/png",
          buffer: image,
        });
        await expect(photoGroup.locator(".co-fashion-card")).toHaveCount(1);
      }
      const run = drawer.getByTestId("comfy-drawer-run-btn");
      await expect(run).toBeEnabled();
      await expect(run).toContainText("官方 API");
      await run.click();
      await expect
        .poll(async () =>
          page.evaluate(
            () =>
              (window as any).__calls.filter(
                (call: any) => call.action === "fashion.tryon.run_api",
              ).length,
          ),
        )
        .toBe(1);
      const result = await page.evaluate(() => {
        const calls = (window as any).__calls;
        return {
          payload: calls.find(
            (call: any) => call.action === "fashion.tryon.run_api",
          ).payload,
          remoteCalls: calls.filter((call: any) =>
            ["comfyui.input.upload", "comfyui.run", "runtime.start"].includes(
              call.action,
            ),
          ),
        };
      });
      expect(result.remoteCalls).toEqual([]);
      expect(result.payload.provider_id).toBe("openai");
      expect(result.payload.model_images).toHaveLength(1);
      expect(result.payload.model_images[0].filename).toBe("model-api.png");
      expect(result.payload.model_images[0].data_url).toBe(
        "data:image/png;base64," + image.toString("base64"),
      );
      expect(result.payload.garment_images).toHaveLength(1);
      expect(result.payload.garment_images[0].filename).toBe("garment-api.png");
      expect(result.payload.pose_shots.length).toBeGreaterThan(0);
      await expect(drawer).not.toBeVisible();
    },
  );
}

test("Fashion API review requires image capability instead of configured status", async ({
  page,
}) => {
  const drawer = await colabOnePrepareFashionAPIReview(page, false);
  await page.evaluate(() => {
    const provider = (window as any).__state.ai_providers.openai;
    provider.configured = true;
    provider.image_ready = false;
    provider.prompt_ready = false;
  });
  await drawer.getByTestId("fashion-run-engine-openai").click();
  await expect(drawer).toContainText("尚未配置该官方 API");
  await drawer.getByTestId("comfy-drawer-run-btn").click();
  const config = page.getByTestId("ai-provider-config-modal");
  await expect(config).toBeVisible();
  expect(
    await page.evaluate(
      () =>
        (window as any).__calls.filter(
          (call: any) => call.action === "fashion.tryon.run_api",
        ).length,
    ),
  ).toBe(0);
});

test("Fashion API review requires prompt capability for AI pose inspiration", async ({ page }) => {
  const drawer = await colabOnePrepareFashionAPIReview(page, false);
  await page.evaluate(() => {
    const provider = (window as any).__state.ai_providers.openai;
    provider.configured = true;
    provider.prompt_ready = false;
    provider.image_ready = false;
  });
  // Wait for the new snapshot before invoking the prompt-specific action.
  await drawer.getByTestId("fashion-run-engine-openai").click();
  await expect(drawer).toContainText("尚未配置该官方 API");
  await drawer.getByTestId("comfy-fashion-pose-tab-text").click();
  await drawer.getByTestId("fashion-pose-ai-chips-btn").click();
  await expect(page.getByTestId("ai-provider-config-modal")).toBeVisible();
  expect(
    await page.evaluate(
      () =>
        (window as any).__calls.filter(
          (call: any) => call.action === "ai.prompts.generate",
        ).length,
    ),
  ).toBe(0);
});

test("AI provider modal supports model dropdowns, custom input, and closes with toast on save", async ({
  page,
}) => {
  const drawer = await colabOnePrepareFashionAPIReview(page, false);
  await page.evaluate(() => {
    const w = window as any;
    w.__state.ai_providers.openai = {
      provider_id: "openai",
      configured: false,
      prompt_ready: false,
      image_ready: false,
      base_url: "https://api.openai.com/v1",
      text_model: "",
      image_model: "",
      has_api_key: false,
      masked_api_key: "",
    };
    const prev = w.mygo.call;
    w.mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.Command") {
        const req = args[0];
        if (req?.action === "ai.providers.save") {
          w.__calls.push(req);
          const pid = req.payload?.provider_id || "openai";
          w.__state.ai_providers[pid] = {
            ...w.__state.ai_providers[pid],
            configured: true,
            prompt_ready: true,
            image_ready: true,
            base_url: req.payload?.base_url || "https://api.openai.com/v1",
            text_model: req.payload?.text_model || "gpt-6.3-astra",
            image_model: req.payload?.image_model || "gpt-image-2",
            has_api_key: true,
            masked_api_key: "sk-***test",
          };
          return JSON.stringify({
            ok: true,
            providers: w.__state.ai_providers,
          });
        }
      }
      return prev(method, ...args);
    };
  });

  await drawer.getByTestId("fashion-run-engine-openai").click();
  await drawer.getByTestId("comfy-drawer-run-btn").click();
  const modal = page.getByTestId("ai-provider-config-modal");
  await expect(modal).toBeVisible();

  // Verify the External AI Provider modal is centered both horizontally and vertically and keeps action buttons visible inside the dialog bounds.
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const content = document.querySelector<HTMLElement>(
          ".co-ai-provider-modal-wrap .ant-modal-content",
        );
        const saveBtn = document.querySelector<HTMLElement>(
          '[data-testid="ai-provider-save-btn"]',
        );
        if (!content || !saveBtn) return null;
        const r = content.getBoundingClientRect();
        const sr = saveBtn.getBoundingClientRect();
        const vw = window.innerWidth;
        const vh = window.innerHeight;
        return {
          centeredX: Math.abs((r.left + r.right) / 2 - vw / 2) <= 2,
          centeredY: Math.abs((r.top + r.bottom) / 2 - vh / 2) <= 2,
          fitsViewport:
            r.top >= -1 &&
            r.bottom <= vh + 1 &&
            r.left >= -1 &&
            r.right <= vw + 1,
          saveFullyVisible:
            sr.top >= r.top && sr.bottom <= r.bottom + 1 && sr.bottom <= vh + 1,
        };
      }),
    )
    .toEqual({
      centeredX: true,
      centeredY: true,
      fitsViewport: true,
      saveFullyVisible: true,
    });

  const textSelect = modal.getByTestId("ai-provider-openai-text-model-select");
  await expect(textSelect).toContainText("gpt-6.3-astra");
  await textSelect.click();
  const visibleDropdown = page.locator(
    ".ant-select-dropdown:not(.ant-select-dropdown-hidden)",
  );
  for (const id of [
    "gpt-6.3-astra",
    "gpt-6.2-astra",
    "gpt-6.2-sol",
    "gpt-6.1-sol",
    "gpt-6-sol",
    "gpt-6-luna",
    "gpt-6.1-terra",
  ]) {
    await expect(
      visibleDropdown
        .locator(".ant-select-item-option")
        .filter({ hasText: new RegExp(`^${id.replace(".", "\\.")}$`) })
        .first(),
    ).toBeVisible();
  }
  await visibleDropdown
    .locator(".ant-select-item-option")
    .filter({ hasText: "自定义模型..." })
    .first()
    .click();

  const customTextInput = modal.getByTestId(
    "ai-provider-openai-text-model-custom-input",
  );
  await expect(customTextInput).toBeVisible();
  await customTextInput.fill("custom-gpt-6-relay");

  const imgSelect = modal.getByTestId("ai-provider-openai-image-model-select");
  await expect(imgSelect).toContainText("gpt-image-2");
  await imgSelect.click();
  await expect(
    visibleDropdown
      .locator(".ant-select-item-option")
      .filter({ hasText: /^gpt-image-2$/ })
      .first(),
  ).toBeVisible();
  await expect(
    visibleDropdown
      .locator(".ant-select-item-option")
      .filter({ hasText: /^gpt-image-2\.6-sunburst$/ })
      .first(),
  ).toBeVisible();
  await expect(
    visibleDropdown
      .locator(".ant-select-item-option")
      .filter({ hasText: /^gpt-image-2\.6-flare$/ })
      .first(),
  ).toBeVisible();
  await visibleDropdown
    .locator(".ant-select-item-option")
    .filter({ hasText: /^gpt-image-2\.6-flare$/ })
    .first()
    .click();

  await modal.getByTestId("ai-provider-save-btn").click();
  await expect(modal).not.toBeVisible();
  const toast = page.locator('.co-toast[data-toast-kind="success"]');
  await expect(toast).toBeVisible();
  await expect(toast).toContainText("已加密保存外部 AI 服务商配置");

  const savedPayload = await page.evaluate(() => {
    const calls = (window as any).__calls;
    return calls.find((call: any) => call.action === "ai.providers.save")
      ?.payload;
  });
  expect(savedPayload.text_model).toBe("custom-gpt-6-relay");
  expect(savedPayload.image_model).toBe("gpt-image-2.6-flare");
});

test("Model Studio separates original vs Chinese AI-expanded prompts and renders live deployment progress", async ({
  page,
}) => {
  const drawer = await colabOnePrepareFashionAPIReview(page, true);
  await page.evaluate(() => {
    const w = window as any;
    const prev = w.mygo.call;
    w.mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.Command") {
        const req = args[0];
        if (req?.action === "fashion.models.list") {
          return JSON.stringify({ ok: true, models: [] });
        }
        if (req?.action === "ai.prompts.generate" && req.payload?.mode === "expand") {
          return JSON.stringify({
            ok: true,
            summary_zh: "4岁江南甜美双麻花辫女童",
            prompt_zh:
              "四岁江南气质小女童全身正面棚拍定妆照，低扎双麻花辫，身穿纯浅灰无标修身纯棉打底套装与小白鞋。",
            view_prompts: {
              side: "四十五度微侧全身中文棚拍定妆照。",
            },
          });
        }
        if (req?.action === "fashion.model.generate_hero") {
          w.__state.runtime.tasks = [
            {
              id: "fashion-gen-live-1",
              kind: "comfyui_fashion_model_gen",
              model_id: "colab_qwen21",
              state: "running",
              progress: 0.45,
              message: "正在下载模型权重 qwen_image_2.1_bf16.safetensors...",
              error: "",
              started_at: Date.now() / 1000 - 12,
              download: {
                downloaded_bytes: 6 * 1024 * 1024 * 1024,
                total_bytes: 14 * 1024 * 1024 * 1024,
                speed_bps: 180 * 1024 * 1024,
                eta_seconds: 44,
                elapsed_seconds: 12,
                resumed_bytes: 0,
                threads: 4,
                connections: 4,
                phase: "downloading",
                filename: "qwen_image_2.1_bf16.safetensors",
                file_index: 1,
                file_count: 3,
              },
              logs: [
                {
                  seq: 1,
                  time: Date.now() / 1000,
                  message: "正在检查远端显存与部署 Qwen-Image-2.1（BF16 原生全精度）...",
                  level: "info",
                },
              ],
            },
          ];
          return await new Promise<string>((resolve) => {
            w.__finishFashionHero = () => {
              w.__state.runtime.tasks = [];
              resolve(
                JSON.stringify({
                  ok: true,
                  candidates: [
                    {
                      id: "cand-1",
                      role: "front",
                      filename: "hero_1.png",
                      mime: "image/png",
                      data_url:
                        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
                    },
                  ],
                }),
              );
            };
          });
        }
      }
      return prev(method, ...args);
    };
  });

  await drawer.getByTestId("fashion-open-model-studio-create").click();
  const studioModal = page.getByTestId("fashion-model-studio-modal");
  await expect(studioModal).toBeVisible();

  // Model Studio opens on Step 1 (merged setup + front portrait gacha) of the 2-step top wizard stepper.
  await expect(
    studioModal.locator('[data-testid="model-studio-stepper"] .co-wizard-step-item'),
  ).toHaveCount(2);
  await expect(studioModal.getByTestId("model-studio-step-hero")).toHaveClass(
    /is-active/,
  );

  // Inspiration Workshop modal opens strictly above Model Studio modal with directional style/vibe filters.
  await studioModal.getByTestId("model-studio-open-inspiration-btn").click();
  const modelInspModal = page.getByTestId("model-studio-inspiration-modal");
  await expect(modelInspModal).toBeVisible();
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const parentEl = document.querySelector<HTMLElement>(
          ".co-model-studio-modal-wrap",
        );
        const inspEl = document.querySelector<HTMLElement>(
          ".co-ms-insp-modal-wrap",
        );
        const parentZ = Number.parseInt(
          parentEl ? getComputedStyle(parentEl).zIndex || "0" : "0",
          10,
        );
        const inspZ = Number.parseInt(
          inspEl ? getComputedStyle(inspEl).zIndex || "0" : "0",
          10,
        );
        return inspZ > parentZ;
      }),
    )
    .toBe(true);
  await modelInspModal.getByTestId("model-studio-dir-style-korean").click();
  await modelInspModal.getByTestId("model-studio-insp-card-0").click();
  await expect(modelInspModal).not.toBeVisible();

  const origBlock = studioModal.getByTestId(
    "model-studio-prompt-original-block",
  );
  await expect(origBlock).toContainText("原版提示词");
  const origInput = studioModal.getByTestId("model-studio-prompt-input");
  await expect(origInput).toHaveValue(/韩系/);
  await origInput.fill("4岁江南小女童，低扎双麻花辫");

  await studioModal.getByTestId("model-studio-ai-expand-btn").click();
  const expandedBlock = studioModal.getByTestId(
    "model-studio-prompt-expanded-block",
  );
  await expect(expandedBlock).toBeVisible();
  await expect(expandedBlock).toContainText("AI 扩写后的提示词（中文专业版）");
  // Original prompt stays untouched in the top block; Chinese expanded version lives below.
  await expect(origInput).toHaveValue("4岁江南小女童，低扎双麻花辫");
  await expect(
    studioModal.getByTestId("model-studio-prompt-en-input"),
  ).toHaveValue(/四岁江南气质小女童全身正面棚拍定妆照/);

  // Roll front hero directly on Step 1 without switching steps, verify progress & rolling pool card.
  await studioModal.getByTestId("model-studio-gen-hero-btn").click();
  const progressCard = studioModal.getByTestId("model-studio-progress-card");
  await expect(progressCard).toBeVisible();
  await expect(progressCard).toContainText("qwen_image_2.1_bf16.safetensors");
  await expect(progressCard).toContainText("45%");
  await expect(
    studioModal.getByTestId("model-studio-progress-download"),
  ).toContainText("[1/3] qwen_image_2.1_bf16.safetensors");
  await expect(
    studioModal.getByTestId("model-studio-progress-logs"),
  ).toContainText("BF16 原生全精度");

  await page.evaluate(() => (window as any).__finishFashionHero());
  await expect(progressCard).not.toBeVisible();
  await expect(studioModal.getByTestId("model-studio-pool-count")).toContainText("1/20");
  await expect(studioModal.getByTestId("model-studio-hero-card-0")).toBeVisible();

  // Advance to Step 2 (多视角与应用) and verify modal width/height stay locked with zero jitter.
  const modelModalRectStep1 = await page
    .locator(".co-model-studio-modal-wrap .ant-modal-content")
    .evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { width: Math.round(r.width), height: Math.round(r.height) };
    });
  await studioModal.getByTestId("model-studio-next-step-btn").click();
  await expect(studioModal.getByTestId("model-studio-step-views")).toHaveClass(
    /is-active/,
  );
  const modelModalRectStep2 = await page
    .locator(".co-model-studio-modal-wrap .ant-modal-content")
    .evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { width: Math.round(r.width), height: Math.round(r.height) };
    });
  expect(Math.abs(modelModalRectStep2.width - modelModalRectStep1.width)).toBeLessThanOrEqual(1);
  expect(Math.abs(modelModalRectStep2.height - modelModalRectStep1.height)).toBeLessThanOrEqual(1);

  // Clicking "我的模特库" in the header opens the slide-over Model Library Drawer strictly above the modal.
  await page.getByTestId("model-studio-tab-library").click();
  const libDrawer = page.locator(".co-model-studio-library-drawer-root");
  await expect(
    libDrawer.getByTestId("model-studio-library-drawer"),
  ).toBeVisible();
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const modalEl = document.querySelector<HTMLElement>(
          ".co-model-studio-modal-wrap",
        );
        const drawerWrap =
          document.querySelector<HTMLElement>(
            ".ant-drawer.co-model-studio-library-drawer-root",
          ) ||
          document.querySelector<HTMLElement>(
            ".co-model-studio-library-drawer-root",
          );
        const drawerPanel = document.querySelector<HTMLElement>(
          ".co-model-studio-library-drawer-root .ant-drawer-content-wrapper",
        );
        const modalZ = Number.parseInt(
          modalEl ? getComputedStyle(modalEl).zIndex || "0" : "0",
          10,
        );
        const drawerZ = Number.parseInt(
          drawerWrap ? getComputedStyle(drawerWrap).zIndex || "0" : "0",
          10,
        );
        const r = drawerPanel?.getBoundingClientRect();
        const settled = Boolean(
          r && r.width > 240 && r.left >= 0 && r.right <= window.innerWidth + 2,
        );
        const hitEl =
          settled && r
            ? document.elementFromPoint(
                Math.min(window.innerWidth - 4, Math.max(4, r.left + r.width / 2)),
                Math.min(window.innerHeight - 4, Math.max(4, r.top + r.height / 2)),
              )
            : null;
        return {
          aboveModal: drawerZ > modalZ,
          visibleWidth: settled,
          hitOk: Boolean(hitEl && drawerPanel && drawerPanel.contains(hitEl)),
        };
      }),
    )
    .toEqual({ aboveModal: true, visibleWidth: true, hitOk: true });
  await libDrawer.locator(".ant-drawer-close").click();
  await expect(
    libDrawer.getByTestId("model-studio-library-drawer"),
  ).not.toBeVisible();

  // Model Studio also clamps cleanly inside a 390x844 mobile viewport with zero horizontal overflow.
  await page.setViewportSize({ width: 390, height: 844 });
  const mobileFits = await page.evaluate(() => {
    const content = document.querySelector<HTMLElement>(
      ".co-model-studio-modal-wrap .ant-modal-content",
    );
    const body = document.querySelector<HTMLElement>(
      '[data-testid="model-studio-step-body"]',
    );
    if (!content || !body) return false;
    const r = content.getBoundingClientRect();
    return (
      r.left >= -1 &&
      r.right <= window.innerWidth + 2 &&
      r.bottom <= window.innerHeight + 2 &&
      body.scrollWidth <= body.clientWidth + 2
    );
  });
  expect(mobileFits).toBe(true);
});

test("Model Studio auto-scrolls error banner into view with top gap when scrolled down", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 640 });
  const drawer = await colabOnePrepareFashionAPIReview(page, false);
  await page.evaluate(() => {
    const w = window as any;
    const prev = w.mygo.call;
    w.mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.Command") {
        const req = args[0];
        if (req?.action === "fashion.models.list") {
          return JSON.stringify({ ok: true, models: [] });
        }
      }
      return prev(method, ...args);
    };
  });

  await drawer.getByTestId("fashion-open-model-studio-create").click();
  const studioModal = page.getByTestId("fashion-model-studio-modal");
  await expect(studioModal).toBeVisible();

  const stepBody = studioModal.getByTestId("model-studio-step-body");
  const initialScroll = await stepBody.evaluate((el) => {
    el.scrollTop = el.scrollHeight;
    return el.scrollTop;
  });
  expect(initialScroll).toBeGreaterThan(80);

  await studioModal.getByTestId("model-studio-ai-expand-btn").click();
  const banner = studioModal.getByTestId("model-studio-feedback-banner");
  await expect(banner).toBeVisible();

  await expect
    .poll(async () =>
      studioModal.evaluate((root) => {
        const container = root.querySelector<HTMLElement>(
          '[data-testid="model-studio-step-body"]',
        );
        const stepper = root.querySelector<HTMLElement>(
          '[data-testid="model-studio-stepper"]',
        );
        const b = root.querySelector<HTMLElement>(
          '[data-testid="model-studio-feedback-banner"]',
        );
        if (!container || !stepper || !b) return false;
        const cRect = container.getBoundingClientRect();
        const sRect = stepper.getBoundingClientRect();
        const bRect = b.getBoundingClientRect();
        const visualTopGap = Math.round(bRect.top - sRect.bottom);
        return (
          bRect.top >= cRect.top - 1 &&
          bRect.bottom <= cRect.bottom + 1 &&
          visualTopGap >= 12
        );
      }),
    )
    .toBe(true);

  const metrics = await studioModal.evaluate((root) => {
    const container = root.querySelector<HTMLElement>(
      '[data-testid="model-studio-step-body"]',
    )!;
    const stepper = root.querySelector<HTMLElement>(
      '[data-testid="model-studio-stepper"]',
    )!;
    const b = root.querySelector<HTMLElement>(
      '[data-testid="model-studio-feedback-banner"]',
    )!;
    const sRect = stepper.getBoundingClientRect();
    const bRect = b.getBoundingClientRect();
    return {
      scrollTop: container.scrollTop,
      topGap: Math.round(bRect.top - sRect.bottom),
    };
  });
  expect(metrics.scrollTop).toBeLessThan(initialScroll);
  expect(metrics.topGap).toBeGreaterThanOrEqual(12);
});

test("Desktop status bar keeps long GPU name on a single line with ellipsis truncation", async ({
  page,
}) => {
  await page.setViewportSize({ width: 960, height: 760 });
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.settings.release_mode = "never";
    s.runtime.state = "ready";
    s.runtime.id = "rt-blackwell";
    s.runtime.started_at = Date.now() / 1000 - 5880;
    s.runtime.gpu = {
      name: "NVIDIA RTX PRO 6000 Blackwell Server Edition",
      used_mib: 12000,
      total_mib: 97887,
    };
    s.runtime.location = {
      country: "US",
      country_name: "United States",
      city: "Council Bluffs",
    };
    s.account = {
      logged_in: true,
      balance: 1617.64,
      rate: 11.2,
      assignments: 1,
      checked_at: Date.now() / 1000,
    };
  });

  await expect(page.locator(".co-status-bar .co-gpu-name")).toContainText(
    "NVIDIA RTX PRO 6000 Blackwell Server Edition",
  );
  await expect(page.locator(".co-status-bar .co-billing-strip")).toContainText(
    "1617.64",
  );

  const layout = await page.evaluate(() => {
    const rt = document
      .querySelector(".co-status-bar .co-runtime-tag")
      ?.getBoundingClientRect();
    const gpuEl = document.querySelector<HTMLElement>(
      ".co-status-bar .co-gpu-name",
    );
    const gpu = gpuEl?.getBoundingClientRect();
    const loc = document
      .querySelector(".co-status-bar .co-location-chip")
      ?.getBoundingClientRect();
    const billing = document
      .querySelector(".co-status-bar .co-billing-strip")
      ?.getBoundingClientRect();
    if (!rt || !gpuEl || !gpu || !loc || !billing) return null;
    const style = window.getComputedStyle(gpuEl);
    return {
      singleLine:
        Math.abs(rt.top - billing.top) <= 8 &&
        Math.abs(rt.top - loc.top) <= 8 &&
        Math.abs(rt.top - gpu.top) <= 8,
      gpuEllipsized:
        style.textOverflow === "ellipsis" &&
        style.overflow === "hidden" &&
        gpuEl.scrollWidth > gpuEl.clientWidth,
      noOverlap: loc.right <= billing.left + 1,
      fitsViewport: billing.right <= window.innerWidth + 1,
    };
  });

  expect(layout).toEqual({
    singleLine: true,
    gpuEllipsized: true,
    noOverlap: true,
    fitsViewport: true,
  });
});

test("bottom task progress dock truncates long header text with ellipsis on one line and reveals full copy on hover", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1000, height: 760 });
  await mock(page, true);

  const longMessage =
    "智能抠衣清洗（服装背面参考图） · AI 模特换装棚拍 · RMBG 3.0 采样生成软遮罩 · 采样 4/4";
  const shortMessage = "第 1/8 张 · 极速采样";

  await page.evaluate((msg) => {
    const s = (window as any).__state;
    const serverNow = 1_700_000_440;
    s.runtime.idle = {
      phase: "active",
      timeout_minutes: 30,
      remaining_seconds: 1800,
      server_time: serverNow,
    };
    s.runtime.comfyui = {
      ...s.runtime.comfyui,
      installed: true,
      running: true,
      state: "ready",
      queue_running: 1,
      queue_pending: 0,
    };
    s.runtime.tasks = [
      {
        id: "task-dock-ellipsis-1",
        kind: "comfyui_run",
        model_id: "fashion-model-studio",
        state: "running",
        progress: 0.35,
        message: msg,
        created_at: serverNow - 440,
      },
    ];
    s.comfy_outputs = [
      {
        id: "out-dock-ellipsis-1",
        workflow_id: "fashion-model-studio",
        workflow_name: "AI 模特换装棚拍",
        filename: "preview_01.png",
        mime: "image/png",
        kind: "image",
        size: 512_000,
        created_at: serverNow - 60,
      },
    ];
  }, longMessage);

  const dock = page.getByTestId("dock-task");
  const dockCopy = page.getByTestId("dock-task-copy");
  const dockElapsed = page.getByTestId("dock-task-elapsed");

  await expect(dock).toBeVisible();
  await expect(dockCopy).toHaveText(`正在远端运行 ComfyUI 工作流 ${longMessage}`);
  await expect(dockElapsed).toBeVisible();
  await expect(page.getByTestId("dock-task-outputs-btn")).toBeVisible();

  // The bundled font uses font-display: swap; visible text can still have
  // narrower fallback metrics before the real font and its layout are ready.
  await page.evaluate(async () => {
    await document.fonts.ready;
  });

  const longLayout = await page.evaluate(() => {
    const head = document.querySelector<HTMLElement>(
      '[data-testid="dock-task-head"]',
    );
    const copy = document.querySelector<HTMLElement>(
      '[data-testid="dock-task-copy"]',
    );
    const title = copy?.querySelector<HTMLElement>(".co-task-title");
    const msg = copy?.querySelector<HTMLElement>(".co-task-msg");
    const elapsed = document.querySelector<HTMLElement>(
      '[data-testid="dock-task-elapsed"]',
    );
    if (!head || !copy || !title || !msg || !elapsed) return null;
    const headRect = head.getBoundingClientRect();
    const copyRect = copy.getBoundingClientRect();
    const titleRect = title.getBoundingClientRect();
    const msgRect = msg.getBoundingClientRect();
    const elapsedRect = elapsed.getBoundingClientRect();
    const copyStyle = window.getComputedStyle(copy);
    const copyCenterY = copyRect.top + copyRect.height / 2;
    const elapsedCenterY = elapsedRect.top + elapsedRect.height / 2;
    const titleMsgGap = msgRect.left - titleRect.right;
    return {
      singleLine: Math.abs(copyCenterY - elapsedCenterY) <= 4,
      compactHeadHeight: headRect.height <= 32,
      ellipsized:
        copyStyle.textOverflow === "ellipsis" &&
        copyStyle.overflow === "hidden" &&
        copyStyle.whiteSpace === "nowrap" &&
        copy.scrollWidth > copy.clientWidth + 1,
      titleMsgGapInRange: titleMsgGap >= 6 && titleMsgGap <= 11,
      noOverlap: copyRect.right <= elapsedRect.left + 1,
      fitsHead: elapsedRect.right <= headRect.right + 1,
    };
  });

  expect(longLayout).toEqual({
    singleLine: true,
    compactHeadHeight: true,
    ellipsized: true,
    titleMsgGapInRange: true,
    noOverlap: true,
    fitsHead: true,
  });

  // Hovering the truncated copy reveals the full text in a tooltip.
  await dockCopy.hover();
  const tooltip = page.locator(".co-task-head-tooltip");
  await expect(tooltip).toBeVisible();
  await expect(tooltip).toContainText(`正在远端运行 ComfyUI 工作流 · ${longMessage}`);

  // Widening the viewport without changing text clears truncation via ResizeObserver and suppresses the tooltip.
  await page.mouse.move(10, 10);
  await expect(tooltip).toBeHidden();
  await page.setViewportSize({ width: 1600, height: 760 });
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const copy = document.querySelector<HTMLElement>(
          '[data-testid="dock-task-copy"]',
        );
        return copy ? copy.scrollWidth <= copy.clientWidth + 1 : false;
      }),
    )
    .toBe(true);
  await dockCopy.hover();
  await page.waitForTimeout(220);
  await expect(tooltip).toHaveCount(0);

  // Narrowing desktop right above the 680px breakpoint keeps a single non-wrapping line and re-enables the tooltip.
  await page.mouse.move(10, 10);
  await page.setViewportSize({ width: 700, height: 760 });
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const head = document.querySelector<HTMLElement>(
          '[data-testid="dock-task-head"]',
        );
        const copy = document.querySelector<HTMLElement>(
          '[data-testid="dock-task-copy"]',
        );
        const elapsed = document.querySelector<HTMLElement>(
          '[data-testid="dock-task-elapsed"]',
        );
        if (!head || !copy || !elapsed) return null;
        const headRect = head.getBoundingClientRect();
        const copyRect = copy.getBoundingClientRect();
        const elapsedRect = elapsed.getBoundingClientRect();
        return {
          singleLine:
            Math.abs(
              copyRect.top +
                copyRect.height / 2 -
                (elapsedRect.top + elapsedRect.height / 2),
            ) <= 4,
          compactHeadHeight: headRect.height <= 32,
          ellipsized: copy.scrollWidth > copy.clientWidth + 1,
          noOverlap: copyRect.right <= elapsedRect.left + 1,
          fitsHead: elapsedRect.right <= headRect.right + 1,
        };
      }),
    )
    .toEqual({
      singleLine: true,
      compactHeadHeight: true,
      ellipsized: true,
      noOverlap: true,
      fitsHead: true,
    });
  await dockCopy.hover();
  await expect(tooltip).toBeVisible();

  // Move pointer away, restore desktop width, and switch to a short message that fits cleanly without truncation.
  await page.mouse.move(10, 10);
  await expect(tooltip).toBeHidden();
  await page.setViewportSize({ width: 1000, height: 760 });

  await page.evaluate((msg) => {
    const s = (window as any).__state;
    s.runtime.tasks = [
      {
        ...s.runtime.tasks[0],
        progress: 0.44,
        message: msg,
      },
    ];
  }, shortMessage);

  await expect(dockCopy).toHaveText(`正在远端运行 ComfyUI 工作流 ${shortMessage}`);
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const head = document.querySelector<HTMLElement>(
          '[data-testid="dock-task-head"]',
        );
        const copy = document.querySelector<HTMLElement>(
          '[data-testid="dock-task-copy"]',
        );
        const elapsed = document.querySelector<HTMLElement>(
          '[data-testid="dock-task-elapsed"]',
        );
        if (!head || !copy || !elapsed) return null;
        const copyRect = copy.getBoundingClientRect();
        const elapsedRect = elapsed.getBoundingClientRect();
        return {
          singleLine:
            Math.abs(
              copyRect.top +
                copyRect.height / 2 -
                (elapsedRect.top + elapsedRect.height / 2),
            ) <= 4,
          notTruncated: copy.scrollWidth <= copy.clientWidth + 1,
        };
      }),
    )
    .toEqual({ singleLine: true, notTruncated: true });

  await dockCopy.hover();
  await page.waitForTimeout(220);
  await expect(tooltip).toHaveCount(0);
});

test("2D Anime storyboard uploads keyframes with valid workflow input keys", async ({ page }) => {
  const catalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  const template = catalog.templates.find((item: any) => item.id === "anime-drama-2d");
  await mock(page, true);
  await page.evaluate((template) => {
    const state = (window as any).__state;
    state.workflows = [{ ...template, built_in: true, source: "builtin" }];
    state.runtime.comfyui.running = true;
    state.runtime.gpu.total_mib = 98304;
    state.runtime.resources.gpu.total_mib = 98304;
  }, template);
  await navItem(page, "ComfyUI").click();
  await page.getByText("2D 动漫 / 漫剧工坊").first().click();
  await page.getByTestId("anime-open-storyboard-btn").click();
  const storyboard = page.locator(".co-anime-sb-modal-wrap");
  await storyboard.getByTestId("storyboard-next-step-btn").click();
  const chooser = page.waitForEvent("filechooser");
  await storyboard.getByTitle("上传本地图片作为首帧", { exact: true }).first().click();
  await (await chooser).setFiles({
    name: "keyframe.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=",
      "base64",
    ),
  });
  await expect(storyboard.locator(".co-anime-kf-img").first()).toBeVisible();
  await storyboard.getByTestId("storyboard-next-step-btn").click();
  await storyboard.getByTestId("storyboard-submit-episode-btn").click();
  await expect.poll(() => page.evaluate(() =>
    (window as any).__calls.filter((call: any) => call.action === "comfyui.run").length,
  )).toBe(1);
  const calls = await page.evaluate(() => (window as any).__calls);
  const run = calls.find((call: any) => call.action === "comfyui.run").payload;
  const uploads = calls.filter((call: any) => call.action === "comfyui.input.upload");
  expect(uploads).toHaveLength(1);
  expect(run.workflow_id).toBe("anime-drama-2d");
  const episode = JSON.parse(run.overrides["pipeline.episode_json"]);
  const reference = episode.shots[0].start_keyframe;
  expect(reference).toMatch(/^input:/);
  const key = reference.slice("input:".length);
  // The desktop and remote validators both require node_id.input_name keys.
  expect(key).toMatch(/^[A-Za-z0-9_-]+\.[^.]{1,80}$/);
  expect(Object.keys(run.inputs)).toEqual([key]);
  expect(run.inputs[key]).toBeTruthy();

  // A runtime switch must invalidate the uploaded episode, even though its JSON remains in the draft.
  await page.evaluate(() => {
    const runtime = (window as any).__state.runtime;
    runtime.id = "another-runtime";
    runtime.gpu.name = "Offline second GPU";
    runtime.resources.gpu.name = "Offline second GPU";
  });
  await expect(page.getByText("Offline second GPU", { exact: true }).first()).toBeVisible();
  await page.getByText("2D 动漫 / 漫剧工坊").first().click();
  await page.getByTestId("comfy-drawer-run-btn").click();
  await expect(page.getByText("整集分镜模式请先启动 GPU 并在分镜工作台点击「同步分镜并一键渲染整集」").first()).toBeVisible();
  expect(await page.evaluate(() =>
    (window as any).__calls.filter((call: any) => call.action === "comfyui.run").length,
  )).toBe(1);
});

test("2D Anime cast, storyboard, and audio library modals clamp cleanly inside viewport without overflow or z-index inversion", async ({
  page,
}) => {
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  const animeTemplate = (comfyCatalog.templates || []).find(
    (item: any) => item.id === "anime-drama-2d",
  );
  expect(animeTemplate).toBeTruthy();

  await page.setViewportSize({ width: 1024, height: 640 });
  await mock(page, false);

  await page.evaluate(
    ({ animeTemplate, ttsEngines }) => {
      const s = (window as any).__state;
      s.workflows = [
        {
          ...animeTemplate,
          built_in: true,
          source: "builtin",
          created_at: Date.now() / 1000,
          updated_at: Date.now() / 1000,
        },
      ];
      s.tts_engines = ttsEngines;
    },
    { animeTemplate, ttsEngines: comfyCatalog.tts_engines || [] },
  );

  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();

  // Wait for refreshed snapshot containing the injected built-in anime workflow.
  const animeCard = page.getByText("2D 动漫 / 漫剧工坊").first();
  await expect(animeCard).toBeVisible();
  await animeCard.click();

  const castBtn = page.getByTestId("anime-open-cast-btn");
  await expect(castBtn).toBeVisible();
  await castBtn.click();

  const castWrap = page.locator(".co-anime-cast-modal-wrap");
  await expect(castWrap.locator(".ant-modal-content")).toBeVisible();

  const assertModalFitsViewport = async (wrapSelector: string) => {
    await expect
      .poll(async () =>
        page.evaluate((sel) => {
          const wrap = document.querySelector<HTMLElement>(sel);
          const content = wrap?.querySelector<HTMLElement>(".ant-modal-content");
          const header = wrap?.querySelector<HTMLElement>(".ant-modal-header");
          const body = wrap?.querySelector<HTMLElement>(".ant-modal-body");
          if (!wrap || !content || !header || !body) {
            return { missing: true };
          }
          const vw = window.innerWidth;
          const vh = window.innerHeight;
          const cRect = content.getBoundingClientRect();
          const hRect = header.getBoundingClientRect();
          const overflowItems: string[] = [];

          const candidates = body.querySelectorAll<HTMLElement>(
            "aside, section, .co-anime-section-box, .co-anime-editor-footer, .co-anime-gpu-alert, .co-anime-field, .ant-select, .co-audio-lib-footer",
          );
          for (const el of candidates) {
            const r = el.getBoundingClientRect();
            if (r.width === 0 && r.height === 0) continue;
            let insideScrollClip = false;
            let p = el.parentElement;
            while (p && p !== content) {
              const cs = getComputedStyle(p);
              if (
                cs.overflowY === "auto" ||
                cs.overflowY === "scroll" ||
                cs.overflowY === "hidden"
              ) {
                const pr = p.getBoundingClientRect();
                if (r.bottom > pr.bottom + 2 || r.top < pr.top - 2) {
                  insideScrollClip = true;
                }
              }
              p = p.parentElement;
            }
            if (!insideScrollClip && r.bottom > cRect.bottom + 2) {
              overflowItems.push(`bottom:${el.className}`);
            }
            if (r.right > cRect.right + 2) {
              overflowItems.push(`right:${el.className}`);
            }
          }

          const editor = wrap.querySelector<HTMLElement>(".co-anime-cast-editor");
          const sbScroll = wrap.querySelector<HTMLElement>(
            ".co-anime-sb-scroll-body",
          );

          return {
            missing: false,
            contentWithinViewport:
              cRect.top >= -1 &&
              cRect.bottom <= vh + 1 &&
              cRect.left >= -1 &&
              cRect.right <= vw + 1,
            headerVisible: hRect.top >= -1 && hRect.height >= 20,
            editorHorizontalClean:
              !editor || editor.scrollWidth <= editor.clientWidth + 2,
            sbHorizontalClean:
              !sbScroll || sbScroll.scrollWidth <= sbScroll.clientWidth + 2,
            overflowItems,
          };
        }, wrapSelector),
      )
      .toEqual({
        missing: false,
        contentWithinViewport: true,
        headerVisible: true,
        editorHorizontalClean: true,
        sbHorizontalClean: true,
        overflowItems: [],
      });
  };

  // Compact desktop viewport (1024x640): modal header, left list, pinned stepper, right editor, and footer stay inside dialog bounds.
  await assertModalFitsViewport(".co-anime-cast-modal-wrap");

  // Active category tab uses real ColabOne accent border rather than falling back to black currentColor.
  const activeTabBorder = await castWrap
    .locator(".co-anime-cast-tab.is-active")
    .evaluate((el) => getComputedStyle(el).borderColor);
  expect(activeTabBorder).not.toBe("rgb(17, 24, 39)");
  expect(activeTabBorder).not.toBe("rgb(0, 0, 0)");

  // Empty cast library opens directly on Step 1 (merged setup + hero gacha) of the 3-step character wizard.
  await expect(castWrap.getByTestId("anime-cast-new-asset-btn")).toHaveCount(0);
  await expect(castWrap.getByTestId("anime-cast-reset-draft-btn")).toHaveCount(0);
  await expect(castWrap.locator(".co-wizard-step-item")).toHaveCount(3);
  await expect(castWrap.getByTestId("anime-cast-step-hero")).toHaveClass(/is-active/);

  // Top stepper sits above the category/mode strip and spans almost the full modal body width.
  const topStepperGeometry = await castWrap.evaluate((wrap) => {
    const shell = wrap.querySelector<HTMLElement>(".co-anime-cast-shell")!;
    const stepper = wrap.querySelector<HTMLElement>(
      '[data-testid="anime-cast-stepper"]',
    )!;
    const toolbar = wrap.querySelector<HTMLElement>(".co-anime-cast-toolbar")!;
    const sRect = shell.getBoundingClientRect();
    const stRect = stepper.getBoundingClientRect();
    const tbRect = toolbar.getBoundingClientRect();
    return {
      stepperAboveToolbar: stRect.bottom <= tbRect.top + 2,
      fullWidth: stRect.width >= sRect.width - 6,
      connectorCount: stepper.querySelectorAll(".co-wizard-step-connector").length,
    };
  });
  expect(topStepperGeometry).toEqual({
    stepperAboveToolbar: true,
    fullWidth: true,
    connectorCount: 2,
  });

  // Switching to Scene category switches the stepper to 2 steps (no character voice step); switching back restores 3 steps.
  await castWrap.locator(".co-anime-cast-tab").nth(1).click();
  await expect(castWrap.locator(".co-wizard-step-item")).toHaveCount(2);
  await expect(castWrap.getByTestId("anime-cast-step-voice")).toHaveCount(0);
  await castWrap.locator(".co-anime-cast-tab").first().click();
  await expect(castWrap.locator(".co-wizard-step-item")).toHaveCount(3);

  // Clicking "已保存资产库" opens the slide-over results Drawer strictly above the modal without clobbering the main draft.
  await castWrap.getByTestId("anime-cast-open-library-btn").click();
  const drawerRoot = page.locator(".co-anime-cast-drawer-root");
  await expect(drawerRoot.getByTestId("anime-cast-library-drawer")).toBeVisible();
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const castEl = document.querySelector<HTMLElement>(".co-anime-cast-modal-wrap");
        const drawerPanel = document.querySelector<HTMLElement>(
          ".co-anime-cast-drawer-root .ant-drawer-content-wrapper",
        );
        const drawerWrap =
          document.querySelector<HTMLElement>(".ant-drawer.co-anime-cast-drawer-root") ||
          document.querySelector<HTMLElement>(".co-anime-cast-drawer-root");
        const castZ = Number.parseInt(castEl ? getComputedStyle(castEl).zIndex || "0" : "0", 10);
        const drawerZ = Number.parseInt(
          drawerWrap ? getComputedStyle(drawerWrap).zIndex || "0" : "0",
          10,
        );
        const r = drawerPanel?.getBoundingClientRect();
        const settledInViewport = Boolean(
          r && r.width > 240 && r.left >= 0 && r.right <= window.innerWidth + 2,
        );
        const hitEl =
          settledInViewport && r
            ? document.elementFromPoint(
                Math.min(window.innerWidth - 4, Math.max(4, r.left + r.width / 2)),
                Math.min(window.innerHeight - 4, Math.max(4, r.top + r.height / 2)),
              )
            : null;
        return {
          aboveCast: drawerZ > castZ,
          visibleWidth: settledInViewport,
          hitOk: Boolean(hitEl && drawerPanel && drawerPanel.contains(hitEl)),
        };
      }),
    )
    .toEqual({ aboveCast: true, visibleWidth: true, hitOk: true });
  await drawerRoot.locator(".ant-drawer-close").click();
  await expect(drawerRoot.getByTestId("anime-cast-library-drawer")).not.toBeVisible();

  // Helper: clicking an AntD Select inside a high-z-index modal must open a visible dropdown
  // strictly above the modal that passes hit-testing via document.elementFromPoint.
  const assertSelectOpensClickableAboveModal = async (
    wrapSelector: string,
    selectLocator: ReturnType<typeof page.locator>,
    optionToPick?: RegExp,
  ) => {
    await selectLocator.scrollIntoViewIfNeeded();
    await selectLocator.click();
    await expect
      .poll(async () =>
        page.evaluate((sel) => {
          const wrap = document.querySelector<HTMLElement>(sel);
          const modalZ = Number.parseInt(
            wrap ? getComputedStyle(wrap).zIndex || "0" : "0",
            10,
          );
          const drops = Array.from(
            document.querySelectorAll<HTMLElement>(
              "body .ant-select-dropdown:not(.ant-select-dropdown-hidden)",
            ),
          ).filter((d) => {
            const r = d.getBoundingClientRect();
            return (
              getComputedStyle(d).display !== "none" &&
              r.width > 10 &&
              r.height > 10
            );
          });
          if (!drops.length) return { opened: false, aboveModal: false, hitOk: false };
          const drop = drops[drops.length - 1];
          const dropZ = Number.parseInt(getComputedStyle(drop).zIndex || "0", 10);
          const opt =
            drop.querySelector<HTMLElement>(".ant-select-item-option") || drop;
          const r = opt.getBoundingClientRect();
          const hitEl = document.elementFromPoint(
            Math.min(window.innerWidth - 2, Math.max(2, r.left + r.width / 2)),
            Math.min(window.innerHeight - 2, Math.max(2, r.top + r.height / 2)),
          );
          return {
            opened: true,
            aboveModal: dropZ > modalZ,
            hitOk: Boolean(hitEl && drop.contains(hitEl)),
          };
        }, wrapSelector),
      )
      .toEqual({ opened: true, aboveModal: true, hitOk: true });

    if (optionToPick) {
      await page
        .locator(
          "body .ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option",
        )
        .filter({ hasText: optionToPick })
        .first()
        .click();
    } else {
      await page.locator(`${wrapSelector} .ant-modal-title`).first().click({ force: true });
    }
  };

  // Cast Studio toolbar category tabs share a uniform 30px height.
  const castToolbarDelta = await castWrap.evaluate((wrap) => {
    const items = Array.from(
      wrap.querySelectorAll<HTMLElement>(".co-anime-cast-toolbar .co-anime-cast-tab"),
    ).map((el) => el.getBoundingClientRect().height);
    return Math.max(...items) - Math.min(...items);
  });
  expect(castToolbarDelta).toBeLessThanOrEqual(2);

  // Opening Directional Inspiration Workshop modal stacks strictly above Cast Studio modal; picking filters + card fills prompt and surfaces "重置草稿".
  await castWrap.getByTestId("anime-cast-open-inspiration-btn").click();
  const castInspModal = page.getByTestId("anime-cast-inspiration-modal");
  await expect(castInspModal).toBeVisible();
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const castEl = document.querySelector<HTMLElement>(".co-anime-cast-modal-wrap");
        const inspEl = document.querySelector<HTMLElement>(".co-ac-insp-modal-wrap");
        const castZ = Number.parseInt(castEl ? getComputedStyle(castEl).zIndex || "0" : "0", 10);
        const inspZ = Number.parseInt(inspEl ? getComputedStyle(inspEl).zIndex || "0" : "0", 10);
        return inspZ > castZ;
      }),
    )
    .toBe(true);
  await castInspModal.getByTestId("anime-cast-dir-gender-girl").click();
  await castInspModal.getByTestId("anime-cast-dir-world-cyber").click();
  await castInspModal.getByTestId("anime-cast-dir-vibe-aloof").click();
  await castInspModal.getByTestId("anime-cast-insp-keywords").fill("银发、太刀");
  await castInspModal.getByTestId("anime-cast-offline-chips-btn").click();
  await castInspModal.getByTestId("anime-cast-insp-card-0").click();
  await expect(castInspModal).not.toBeVisible();
  await expect(castWrap.getByTestId("anime-cast-prompt-zh")).toHaveValue(/银发、太刀/);
  await expect(castWrap.getByTestId("anime-cast-reset-draft-btn")).toBeVisible();

  // Verify Step 1 select dropdown stacking (engine select + hero count select).
  await assertSelectOpensClickableAboveModal(
    ".co-anime-cast-modal-wrap",
    castWrap.getByTestId("anime-cast-engine-select"),
  );
  await assertSelectOpensClickableAboveModal(
    ".co-anime-cast-modal-wrap",
    castWrap.locator(".co-anime-section-actions .ant-select").first(),
  );

  // Advance to Step 2 (多视角与微调) via footer "下一步" button and verify full-height prerequisite guide & zero modal resize jitter.
  const castModalRectStep1 = await castWrap
    .locator(".ant-modal-content")
    .evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { width: Math.round(r.width), height: Math.round(r.height) };
    });
  await castWrap.getByTestId("anime-cast-next-step-btn").click();
  await expect(castWrap.getByTestId("anime-cast-step-views")).toHaveClass(/is-active/);
  await expect(castWrap.locator(".co-ac-prereq-card")).toBeVisible();
  await assertModalFitsViewport(".co-anime-cast-modal-wrap");
  const castModalRectStep2 = await castWrap
    .locator(".ant-modal-content")
    .evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { width: Math.round(r.width), height: Math.round(r.height) };
    });
  expect(Math.abs(castModalRectStep2.width - castModalRectStep1.width)).toBeLessThanOrEqual(1);
  expect(Math.abs(castModalRectStep2.height - castModalRectStep1.height)).toBeLessThanOrEqual(1);
  const castStep2PrereqGap = await castWrap.evaluate((wrap) => {
    const body = wrap.querySelector<HTMLElement>(".co-ac-step-body")!;
    const prereq = wrap.querySelector<HTMLElement>(".co-ac-prereq-card")!;
    return Math.abs(body.getBoundingClientRect().bottom - prereq.getBoundingClientRect().bottom);
  });
  expect(castStep2PrereqGap).toBeLessThanOrEqual(4);

  // Stepping backwards via footer "上一步" also keeps modal width and height completely locked.
  await castWrap.getByTestId("anime-cast-prev-step-btn").click();
  await expect(castWrap.getByTestId("anime-cast-step-hero")).toHaveClass(/is-active/);
  const castModalRectBackToStep1 = await castWrap
    .locator(".ant-modal-content")
    .evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { width: Math.round(r.width), height: Math.round(r.height) };
    });
  expect(Math.abs(castModalRectBackToStep1.width - castModalRectStep1.width)).toBeLessThanOrEqual(1);
  expect(Math.abs(castModalRectBackToStep1.height - castModalRectStep1.height)).toBeLessThanOrEqual(1);

  // Jump to Step 3 (配音与保存) via stepper bar and verify voice selects fit horizontally and open above the modal.
  await castWrap.getByTestId("anime-cast-step-voice").click();
  await expect(castWrap.getByTestId("anime-cast-step-voice")).toHaveClass(/is-active/);
  await assertModalFitsViewport(".co-anime-cast-modal-wrap");
  const castModalRectStep3 = await castWrap
    .locator(".ant-modal-content")
    .evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { width: Math.round(r.width), height: Math.round(r.height) };
    });
  expect(Math.abs(castModalRectStep3.width - castModalRectStep1.width)).toBeLessThanOrEqual(1);
  expect(Math.abs(castModalRectStep3.height - castModalRectStep1.height)).toBeLessThanOrEqual(1);

  const voiceSection = castWrap
    .locator(".co-anime-section-box")
    .filter({ hasText: "角色专属配音" });
  const voiceSelectsFit = await castWrap.evaluate((wrap) => {
    const contentRect = wrap
      .querySelector<HTMLElement>(".ant-modal-content")!
      .getBoundingClientRect();
    const section = Array.from(
      wrap.querySelectorAll<HTMLElement>(".co-anime-section-box"),
    ).find((el) => el.textContent?.includes("角色专属配音"));
    const selects = Array.from(
      section?.querySelectorAll<HTMLElement>(".co-anime-form-row-2 .ant-select") ?? [],
    );
    return (
      selects.length === 2 &&
      selects.every((sel) => {
        const r = sel.getBoundingClientRect();
        return r.width >= 80 && r.right <= contentRect.right + 1;
      })
    );
  });
  expect(voiceSelectsFit).toBe(true);

  await assertSelectOpensClickableAboveModal(
    ".co-anime-cast-modal-wrap",
    voiceSection.locator(".co-anime-form-row-2 .ant-select").first(),
  );

  // Voice preset show-search filters by localized Chinese display label (not only internal ID).
  const voicePresetSelect = voiceSection
    .locator(".co-anime-form-row-2 .ant-select")
    .nth(1);
  await voicePresetSelect.click();
  await voicePresetSelect.locator("input").fill("凌炎");
  await expect(
    page
      .locator(
        "body .ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option",
      )
      .filter({ hasText: /凌炎/ })
      .first(),
  ).toBeVisible();
  await castWrap.locator(".ant-modal-title").first().click({ force: true });

  // Expanding advanced voice & cloning reveals voice engine select (opening above modal) and Audio Library picker trigger.
  await voiceSection
    .getByRole("button", { name: /高级配音引擎与声音克隆/ })
    .click();
  await assertSelectOpensClickableAboveModal(
    ".co-anime-cast-modal-wrap",
    voiceSection.locator(".co-ac-advanced-box .ant-select").first(),
  );

  // Clicking "从声音素材库选取" (uniquely resolved, not hijacked by an enclosing <label>) opens Audio Library above Cast Studio with no exposed native file input.
  await castWrap
    .getByRole("button", { name: "从声音素材库选取", exact: true })
    .click();
  const audioWrap = page.locator(".co-audio-lib-modal-wrap");
  await expect(audioWrap.locator(".ant-modal-content")).toBeVisible();
  await assertModalFitsViewport(".co-audio-lib-modal-wrap");

  // Audio Library (z-index 1075) toolbar search input, selects, and buttons share uniform height and its selects open above the modal.
  const audioToolbarDelta = await audioWrap.evaluate((wrap) => {
    const items = Array.from(
      wrap.querySelectorAll<HTMLElement>(
        ".co-audio-lib-actions > .ant-input-affix-wrapper, .co-audio-lib-actions > .ant-select, .co-audio-lib-actions > .ant-btn",
      ),
    ).map((el) => el.getBoundingClientRect().height);
    return Math.max(...items) - Math.min(...items);
  });
  expect(audioToolbarDelta).toBeLessThanOrEqual(2);
  await assertSelectOpensClickableAboveModal(
    ".co-audio-lib-modal-wrap",
    audioWrap.locator(".co-audio-lib-gender-sel"),
  );

  const audioStackCheck = await page.evaluate(() => {
    const castEl = document.querySelector<HTMLElement>(".co-anime-cast-modal-wrap");
    const audioEl = document.querySelector<HTMLElement>(".co-audio-lib-modal-wrap");
    const fileInput = audioEl?.querySelector<HTMLElement>('input[type="file"]');
    const fileRect = fileInput?.getBoundingClientRect();
    return {
      aboveCast:
        Number(getComputedStyle(audioEl!).zIndex || 0) >
        Number(getComputedStyle(castEl!).zIndex || 0),
      fileInputHidden:
        Boolean(fileRect) && fileRect!.width <= 2 && fileRect!.height <= 2,
    };
  });
  expect(audioStackCheck).toEqual({
    aboveCast: true,
    fileInputHidden: true,
  });

  await audioWrap.locator(".ant-modal-close").click();
  await expect(audioWrap.locator(".ant-modal-content")).toBeHidden();
  await castWrap.locator(".ant-modal-close").click();
  await expect(castWrap.locator(".ant-modal-content")).toBeHidden();

  // Storyboard Studio also stays clamped inside 1024x640 with a full-width top 3-step stepper, slide-over saved episodes drawer, and clickable selects above the modal.
  await page.getByTestId("anime-open-storyboard-btn").click();
  const sbWrap = page.locator(".co-anime-sb-modal-wrap");
  await expect(sbWrap.locator(".ant-modal-content")).toBeVisible();
  await assertModalFitsViewport(".co-anime-sb-modal-wrap");

  // Full-width top 3-step stepper sits directly above the episode context strip.
  await expect(
    sbWrap.locator('[data-testid="anime-sb-stepper"] .co-wizard-step-item'),
  ).toHaveCount(3);
  await expect(sbWrap.getByTestId("anime-sb-step-script")).toHaveClass(/is-active/);
  const sbStepperGeo = await sbWrap.evaluate((wrap) => {
    const shell = wrap.querySelector<HTMLElement>(".co-anime-sb-shell")!;
    const stepper = wrap.querySelector<HTMLElement>(
      '[data-testid="anime-sb-stepper"]',
    )!;
    const topbar = wrap.querySelector<HTMLElement>(".co-anime-sb-topbar")!;
    const sRect = shell.getBoundingClientRect();
    const stRect = stepper.getBoundingClientRect();
    const tbRect = topbar.getBoundingClientRect();
    return {
      stepperAboveTopbar: stRect.bottom <= tbRect.top + 2,
      fullWidth: stRect.width >= sRect.width - 6,
      connectorCount: stepper.querySelectorAll(".co-wizard-step-connector").length,
    };
  });
  expect(sbStepperGeo).toEqual({
    stepperAboveTopbar: true,
    fullWidth: true,
    connectorCount: 2,
  });

  // Clicking "已保存剧集" opens the slide-over Saved Episodes Drawer strictly above Storyboard Studio.
  await sbWrap.getByTestId("storyboard-open-projects-btn").click();
  const sbDrawerRoot = page.locator(".co-anime-sb-projects-drawer-root");
  await expect(
    sbDrawerRoot.getByTestId("storyboard-projects-drawer"),
  ).toBeVisible();
  await expect
    .poll(async () =>
      page.evaluate(() => {
        const sbEl = document.querySelector<HTMLElement>(
          ".co-anime-sb-modal-wrap",
        );
        const drawerWrap =
          document.querySelector<HTMLElement>(
            ".ant-drawer.co-anime-sb-projects-drawer-root",
          ) ||
          document.querySelector<HTMLElement>(
            ".co-anime-sb-projects-drawer-root",
          );
        const drawerPanel = document.querySelector<HTMLElement>(
          ".co-anime-sb-projects-drawer-root .ant-drawer-content-wrapper",
        );
        const sbZ = Number.parseInt(
          sbEl ? getComputedStyle(sbEl).zIndex || "0" : "0",
          10,
        );
        const drawerZ = Number.parseInt(
          drawerWrap ? getComputedStyle(drawerWrap).zIndex || "0" : "0",
          10,
        );
        const r = drawerPanel?.getBoundingClientRect();
        const settled = Boolean(
          r && r.width > 240 && r.left >= 0 && r.right <= window.innerWidth + 2,
        );
        const hitEl =
          settled && r
            ? document.elementFromPoint(
                Math.min(window.innerWidth - 4, Math.max(4, r.left + r.width / 2)),
                Math.min(window.innerHeight - 4, Math.max(4, r.top + r.height / 2)),
              )
            : null;
        return {
          aboveStoryboard: drawerZ > sbZ,
          visibleWidth: settled,
          hitOk: Boolean(hitEl && drawerPanel && drawerPanel.contains(hitEl)),
        };
      }),
    )
    .toEqual({ aboveStoryboard: true, visibleWidth: true, hitOk: true });
  await sbDrawerRoot.locator(".ant-drawer-close").click();
  await expect(
    sbDrawerRoot.getByTestId("storyboard-projects-drawer"),
  ).not.toBeVisible();

  const sbTopbarDelta = await sbWrap.evaluate((wrap) => {
    const items = Array.from(
      wrap.querySelectorAll<HTMLElement>(
        ".co-anime-sb-topbar .ant-select, .co-anime-sb-topbar .ant-input, .co-anime-sb-topbar .ant-btn",
      ),
    )
      .filter((el) => el.getBoundingClientRect().height > 0)
      .map((el) => el.getBoundingClientRect().height);
    if (items.length <= 1) return 0;
    return Math.max(...items) - Math.min(...items);
  });
  expect(sbTopbarDelta).toBeLessThanOrEqual(2);

  // Clicking the first global config select (2D 画风) opens above Storyboard Studio (z-index 1055) and commits the selected option.
  const styleSelect = sbWrap.locator(".co-anime-sb-core-row .ant-select").first();
  await assertSelectOpensClickableAboveModal(
    ".co-anime-sb-modal-wrap",
    styleSelect,
    /国漫厚涂光影/,
  );
  await expect(styleSelect).toContainText("国漫厚涂光影");

  // Expanding global advanced settings reveals single-row toggles without overflow.
  await sbWrap.getByTestId("storyboard-global-advanced-toggle").click();
  await expect(sbWrap.getByTestId("storyboard-global-advanced-body")).toBeVisible();
  const togglesSingleRow = await sbWrap
    .locator(".co-anime-sb-toggles")
    .evaluate((el) => el.getBoundingClientRect().height <= 42);
  expect(togglesSingleRow).toBe(true);

  // Step navigation advances cleanly through Step 2 (分镜与关键帧) and Step 3 (配乐与整集渲染) without modal size jitter.
  const sbModalRectStep1 = await sbWrap
    .locator(".ant-modal-content")
    .evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { width: Math.round(r.width), height: Math.round(r.height) };
    });
  await sbWrap.getByTestId("storyboard-next-step-btn").click();
  await expect(sbWrap.getByTestId("anime-sb-step-shots")).toHaveClass(/is-active/);
  await expect(sbWrap.getByTestId("storyboard-panel-shots")).toBeVisible();
  await assertModalFitsViewport(".co-anime-sb-modal-wrap");
  const sbModalRectStep2 = await sbWrap
    .locator(".ant-modal-content")
    .evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { width: Math.round(r.width), height: Math.round(r.height) };
    });
  expect(Math.abs(sbModalRectStep2.width - sbModalRectStep1.width)).toBeLessThanOrEqual(1);
  expect(Math.abs(sbModalRectStep2.height - sbModalRectStep1.height)).toBeLessThanOrEqual(1);

  await sbWrap.getByTestId("storyboard-next-step-btn").click();
  await expect(sbWrap.getByTestId("anime-sb-step-render")).toHaveClass(/is-active/);
  await expect(sbWrap.getByTestId("storyboard-panel-render")).toBeVisible();
  await assertModalFitsViewport(".co-anime-sb-modal-wrap");
  const sbModalRectStep3 = await sbWrap
    .locator(".ant-modal-content")
    .evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { width: Math.round(r.width), height: Math.round(r.height) };
    });
  expect(Math.abs(sbModalRectStep3.width - sbModalRectStep1.width)).toBeLessThanOrEqual(1);
  expect(Math.abs(sbModalRectStep3.height - sbModalRectStep1.height)).toBeLessThanOrEqual(1);

  // Mobile portrait viewport (390x844): Storyboard scroll body maintains zero horizontal overflow.
  await page.setViewportSize({ width: 390, height: 844 });
  await assertModalFitsViewport(".co-anime-sb-modal-wrap");
});

test("Public API compaction policy hot-sync, Codex stagger, detail modal, and privacy mask", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.state = "ready";
    s.runtime.capabilities = ["public_api", "public_api_compaction_v2"];
    s.runtime.active_options = { context_length: 32768, temperature: 0.7 };
    s.api_settings = {
      mode: "named",
      domain: "https://api.example.com",
      has_token: true,
      has_key: true,
      compaction_mode: "auto",
      compaction_trigger_pct: 75,
      supports_compaction_v2: true,
    };
    s.runtime.public_api = {
      state: "ready",
      enabled: true,
      mode: "named",
      url: "https://api.example.com",
      error: "",
      streaming: true,
      checked_at: Math.floor(Date.now() / 1000),
      requests: 2,
      active: 0,
      completed: 2,
      failed: 0,
      last_request: Math.floor(Date.now() / 1000),
      compaction_policy: { mode: "auto", trigger_pct: 75 },
      compaction_stats: { total: 2, cache_hits: 1, saved_tokens_total: 42000 },
      recent_requests: [
        {
          seq: 2,
          id: "req-cmp-2",
          kind: "responses",
          endpoint: "/v1/responses",
          model: "test-model",
          stream: true,
          state: "completed",
          started_at: Math.floor(Date.now() / 1000) - 5,
          duration_ms: 1450,
          ttft_ms: 480,
          prompt_tokens: 6400,
          original_prompt_tokens: 28000,
          compacted: true,
          compaction_stage: "summary",
          compaction_trigger: "proactive",
          compaction_cache_hit: false,
          compaction_duration_ms: 420,
          has_compaction_detail: true,
          completion_tokens: 180,
          tokens_per_second: 62.5,
          prompt_tokens_per_second: 910.0,
        },
      ],
    };
  });
  await navItem(page, "对外 API").click();

  // 1. Policy panel + aggregate stats pill visible; Codex snippet staggers limit at 70% (75% - 5%).
  const compSection = page.locator(".co-compaction-section");
  await expect(compSection).toBeVisible();
  await expect(compSection).toContainText("累计压缩 2 次");
  await segmentedItem(
    page.locator('.ant-segmented[aria-label="调用示例语言"]'),
    "Codex",
  ).click();
  await expect(page.locator(".co-api-examples pre")).toContainText(
    "model_auto_compact_token_limit = 22938",
  );

  // 2. Adjusting the trigger watermark slider via keyboard ArrowRight hot-syncs 80% -> 85% with
  //    monotonic token estimates (no 76% dead zone) and live Codex stagger updates.
  await expect(compSection.locator(".co-compaction-trigger-value")).toContainText("24,576");
  const sliderHandle = compSection.locator(".ant-slider-handle").first();
  await expect(sliderHandle).toBeVisible();
  await sliderHandle.focus();
  await page.keyboard.press("ArrowRight");
  await expect
    .poll(async () =>
      page.evaluate(() =>
        (window as any).__calls
          .filter((c: any) => c.action === "api.compaction.save")
          .map((c: any) => c.payload?.trigger_pct),
      ),
    )
    .toContain(80);
  await expect(compSection.locator(".co-compaction-trigger-value")).toContainText("26,214");
  await expect(page.locator(".co-api-examples pre")).toContainText(
    "model_auto_compact_token_limit = 24576",
  );
  await page.keyboard.press("ArrowRight");
  await expect
    .poll(async () =>
      page.evaluate(() =>
        (window as any).__calls
          .filter((c: any) => c.action === "api.compaction.save")
          .map((c: any) => c.payload?.trigger_pct),
      ),
    )
    .toContain(85);
  await expect(compSection.locator(".co-compaction-trigger-value")).toContainText("27,852");

  // 3. Switching compaction mode triggers api.compaction.save hot-sync and hides slider on "关闭".
  await segmentedItem(
    page.locator('.ant-segmented[aria-label="上下文压缩策略模式"]'),
    "仅裁剪工具",
  ).click();
  await expect
    .poll(async () =>
      page.evaluate(() =>
        (window as any).__calls
          .filter((c: any) => c.action === "api.compaction.save")
          .map((c: any) => c.payload?.mode),
      ),
    )
    .toContain("prune_only");

  await segmentedItem(
    page.locator('.ant-segmented[aria-label="上下文压缩策略模式"]'),
    "关闭",
  ).click();
  await expect(compSection.locator(".co-compaction-slider-row")).toHaveCount(0);

  // 4. Clicking the stage badge opens the centered compaction detail modal with summary & outline tabs.
  const stageBtn = page.locator(".co-api-compaction-tag-btn").first();
  await expect(stageBtn).toContainText("结构摘要");
  await stageBtn.click();
  const modal = page.locator(".co-compaction-detail-modal .ant-modal-content");
  await expect(modal).toBeVisible();
  await expect(modal).toContainText("Primary Goal & Constraints");
  await expect(modal).toContainText("server/public_api.py");

  // Switch to Pre-Compaction Outline tab.
  await modal.locator('.ant-tabs-tab:has-text("压缩前上下文轮廓")').click();
  await expect(modal).toContainText("run_pytest");
  await expect(modal).toContainText("FAILED tests/test_auth.py::test_refresh");

  // 4. Close modal, enable Privacy Mode, reopen modal -> summary and outline are masked.
  await modal.locator(".ant-modal-close").click();
  await expect(modal).toBeHidden();
  await page.getByTestId("nav-privacy-toggle").click();
  await stageBtn.click();
  await expect(modal).toBeVisible();
  await expect(modal).toContainText("已开启隐私保护模式");
  await expect(modal).not.toContainText("server/public_api.py");

  // 5. Default Reasoning Effort policy defaults to high + force-override, hot-syncs updates, and updates Codex snippet live.
  await modal.locator(".ant-modal-close").click();
  await expect(modal).toBeHidden();
  await page.getByTestId("nav-privacy-toggle").click();
  const reasoningSection = page.locator(".co-reasoning-section");
  await expect(reasoningSection).toBeVisible();
  await expect(reasoningSection).toContainText("强制覆盖");
  await expect(reasoningSection.locator(".co-reasoning-override-row")).toHaveCount(1);
  await expect(reasoningSection.locator('button[role="switch"]')).toHaveAttribute(
    "aria-checked",
    "true",
  );
  await expect(page.locator(".co-api-examples pre").first()).toContainText(
    'model_reasoning_effort = "high"',
  );
  await reasoningSection.locator('button[role="switch"]').click();
  await expect
    .poll(async () =>
      page.evaluate(() =>
        (window as any).__calls
          .filter((c: any) => c.action === "api.reasoning.save")
          .map((c: any) => ({
            default_effort: c.payload?.default_effort,
            override_client: c.payload?.override_client,
          })),
      ),
    )
    .toContainEqual({ default_effort: "high", override_client: false });
  await segmentedItem(
    page.locator('.ant-segmented[aria-label="对外 API 默认思考程度"]'),
    "中",
  ).click();
  await expect
    .poll(async () =>
      page.evaluate(() =>
        (window as any).__calls
          .filter((c: any) => c.action === "api.reasoning.save")
          .map((c: any) => ({
            default_effort: c.payload?.default_effort,
            override_client: c.payload?.override_client,
          })),
      ),
    )
    .toContainEqual({ default_effort: "medium", override_client: false });
  await expect(page.locator(".co-api-examples pre").first()).toContainText(
    'model_reasoning_effort = "medium"',
  );
  await segmentedItem(
    page.locator('.ant-segmented[aria-label="对外 API 默认思考程度"]'),
    "自动",
  ).click();
  await expect
    .poll(async () =>
      page.evaluate(() =>
        (window as any).__calls
          .filter((c: any) => c.action === "api.reasoning.save")
          .map((c: any) => ({
            default_effort: c.payload?.default_effort,
            override_client: c.payload?.override_client,
          })),
      ),
    )
    .toContainEqual({ default_effort: "auto", override_client: false });
  await expect(reasoningSection.locator(".co-reasoning-override-row")).toHaveCount(0);
});

test("multi-engine advisor recommends Seppia on L4, supports Safetensors Hub filter, and renders active engine telemetry", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.runtime.gpu = {
      name: "NVIDIA L4",
      compute_cap: "8.9",
      total_mib: 23034,
      used_mib: 400,
    };
    state.runtime.loaded_model = "qwen4-35b-a3b-iq4";
    state.runtime.llm_engine = {
      id: "seppia",
      label: "Seppia",
      version: "v0.6.4",
      speculative_mode: "dflash2",
      kv_cache_mode: "seal4",
      moe_cache_mib: 0,
      fallback_reason: "",
    };
    state.models.unshift({
      id: "qwen4-35b-a3b-iq4",
      api_id: "colabone/qwen4-35b-a3b-iq4",
      name: "Qwen4-35B-A3B (UD-IQ4_XS 24G 极速全显存)",
      description: "35B-A3B MoE + 20B PLE / UD-IQ4_XS / 24G 全显存 Seppia + DFlash2",
      min_vram_mib: 0,
      context_length: 16384,
      temperature: 0.7,
      format: "gguf",
      engine: "auto",
      speculative_mode: "auto",
      kv_cache_mode: "auto",
      size: 31_176_420_128,
      downloaded: true,
      loaded: true,
      common: true,
      files: [
        {
          repo: "unsloth/Qwen4-35B-A3B-GGUF",
          revision: "a".repeat(40),
          path: "UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf",
          size: 19_656_161_888,
          sha256: "b".repeat(64),
          role: "model",
        },
        {
          repo: "unsloth/Qwen4-35B-A3B-GGUF",
          revision: "a".repeat(40),
          path: "UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf",
          size: 11_520_258_240,
          sha256: "c".repeat(64),
          role: "shard",
        },
      ],
    });
  });

  // 1. Public API model banner shows Seppia + DFlash2 + SealKV 4-bit telemetry pills.
  await navItem(page, "对外 API").click();
  await expect(page.getByRole("heading", { name: "对外 API", exact: true })).toBeVisible();
  const modelBanner = page.locator(".co-api-model-slot");
  await expect(modelBanner).toContainText("Seppia");
  await expect(modelBanner).toContainText("DFlash2");
  await expect(modelBanner).toContainText("KV SealKV 4-bit");

  // 2. Model drawer renders the Hardware-Aware Recommendation Card with Seppia + DFlash2 + 256K/512K/1M context buttons.
  const drawer = await openApiModelDrawer(page);
  const advisorCard = drawer.locator(".co-engine-advisor-card").first();
  await expect(advisorCard).toBeVisible();
  await expect(advisorCard).toContainText("架构自动推荐");
  await expect(advisorCard).toContainText("精度优先");
  await expect(advisorCard).toContainText("Seppia");
  await expect(advisorCard).toContainText("DFlash2");
  await expect(advisorCard).toContainText("sm_89");
  await expect(drawer.locator(".co-model-config-drawer").getByRole("button", { name: "1M", exact: true })).toBeVisible();

  // 2b. Engine / Speculative / KV controls render hover help badges and per-option descriptions.
  const engineHelpBtn = advisorCard.getByRole("button", { name: "了解推理引擎选项区别" });
  const specHelpBtn = advisorCard.getByRole("button", { name: "了解投机解码选项区别" });
  const kvHelpBtn = advisorCard.getByRole("button", { name: "了解 KV 缓存选项区别" });
  await expect(engineHelpBtn).toBeVisible();
  await expect(specHelpBtn).toBeVisible();
  await expect(kvHelpBtn).toBeVisible();

  await kvHelpBtn.hover();
  const kvPopover = page
    .locator(".co-help-badge-popover:visible")
    .filter({ hasText: "KV 缓存精度（显存与记忆）" });
  await expect(kvPopover).toBeVisible();
  await expect(kvPopover).toContainText("SealKV 4-bit");
  await expect(kvPopover).toContainText("BF16");
  await expect(kvPopover).toContainText("新手建议");

  await engineHelpBtn.hover();
  const enginePopover = page
    .locator(".co-help-badge-popover:visible")
    .filter({ hasText: "推理引擎怎么选？" });
  await expect(enginePopover).toBeVisible();
  await expect(enginePopover).toContainText("Seppia");
  await expect(enginePopover).toContainText("Strata");
  await expect(enginePopover).toContainText("SGLang");
  await expect(enginePopover).toContainText("llama.cpp");

  const kvSelect = advisorCard.locator(".co-engine-select").nth(2);
  await kvSelect.click();
  const kvDropdown = page.locator(".co-engine-select-dropdown:visible");
  await expect(kvDropdown).toContainText("Seppia 4-bit 压缩");
  await expect(kvDropdown).toContainText("原始无损精度");
  await page.keyboard.press("Escape");

  // 3. Switching to Hub tab reveals the GGUF / Safetensors format filter chips and forwards format=safetensors.
  await drawer.locator('.ant-tabs-tab:has-text("社区")').click();
  const stChip = drawer.getByRole("button", { name: /Safetensors/ });
  await expect(stChip).toBeVisible();
  await stChip.click();
  await expect
    .poll(async () =>
      page.evaluate(() =>
        (window as any).__calls
          .filter((c: any) => c.action === "hub.search")
          .map((c: any) => c.payload?.format),
      ),
    )
    .toContain("safetensors");
});

test("first-principles physical VRAM preview accurately sizes 256K/512K/1M KV, separates Host PLE, unlocks llama.cpp, and warns on legacy remotes", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.runtime.gpu = {
      name: "NVIDIA L4",
      compute_cap: "8.9",
      total_mib: 23034,
      used_mib: 400,
    };
    state.runtime.capabilities = ["basic_runtime"];
    state.runtime.upgrade_available = true;
    state.runtime.loaded_model = "qwen4-35b-a3b-iq4";
    state.models.unshift({
      id: "qwen4-35b-a3b-iq4",
      api_id: "colabone/qwen4-35b-a3b-iq4",
      name: "Qwen4-35B-A3B (UD-IQ4_XS 24G 极速全显存)",
      description: "35B-A3B MoE + 20B PLE / UD-IQ4_XS / 24G 全显存 Seppia + DFlash2",
      min_vram_mib: 0,
      context_length: 8192,
      temperature: 0.7,
      format: "gguf",
      engine: "auto",
      speculative_mode: "auto",
      kv_cache_mode: "auto",
      size: 31_176_420_128,
      downloaded: true,
      loaded: true,
      common: true,
      files: [
        {
          repo: "unsloth/Qwen4-35B-A3B-GGUF",
          revision: "a".repeat(40),
          path: "UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf",
          size: 19_656_161_888,
          sha256: "b".repeat(64),
          role: "model",
        },
        {
          repo: "unsloth/Qwen4-35B-A3B-GGUF",
          revision: "a".repeat(40),
          path: "UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf",
          size: 11_520_258_240,
          sha256: "c".repeat(64),
          role: "shard",
        },
      ],
    });
  });

  await navItem(page, "对外 API").click();
  const drawer = await openApiModelDrawer(page);
  const cfg = drawer.locator(".co-model-config-drawer").first();
  await expect(cfg).toBeVisible();

  // 1. Clicking 256K shows physical ~1.4 GB elastic SealKV 4-bit delta (not inflated +77.5 GB) and 19万字 copy.
  await cfg.getByRole("button", { name: "256K", exact: true }).click();
  await expect(cfg.locator(".co-param-live-note")).toContainText("19 万");
  await expect(cfg.locator(".co-param-vram-delta")).toContainText("SealKV 4-bit");
  await expect(cfg.locator(".co-param-vram-delta")).toContainText("按需弹性分配");
  await expect(cfg.locator(".co-param-vram-delta")).not.toContainText("77.");
  await expect(cfg.locator(".co-param-effect-vram")).toContainText("Host PLE");
  await expect(cfg.locator(".co-param-legacy-ctx-alert")).toHaveCount(0);

  // 1b. Clicking 512K smoothly steps down to SealKV 3-bit before 1M SealKV 2-bit.
  await cfg.getByRole("button", { name: "512K", exact: true }).click();
  await expect(cfg.locator(".co-param-live-note")).toContainText("38 万");
  await expect(cfg.locator(".co-param-vram-delta")).toContainText("SealKV 3-bit");

  // 2. Clicking 1M switches to SealKV 2-bit (~3.3 GB delta), shows 1M (not 1024K), shows L4 prefill notice & legacy upgrade warning.
  await cfg.getByRole("button", { name: "1M", exact: true }).click();
  await expect(cfg.locator(".co-param-live-note")).toContainText("75 万");
  await expect(cfg.locator(".co-param-vram-delta")).toContainText("SealKV 2-bit");
  await expect(cfg.locator(".co-param-vram-delta")).not.toContainText("317.");
  await expect(cfg.locator(".co-param-prefill-hint")).toContainText("1M");
  await expect(cfg.locator(".co-param-prefill-hint")).toContainText("Prefill");
  await expect(cfg.locator(".co-param-legacy-ctx-alert")).toContainText("升级控制服务");
  await expect(cfg.locator(".co-param-effect-box")).toContainText("1M 上下文");
  await expect(cfg.locator(".co-param-effect-box")).not.toContainText("1024K");

  // 3. Switching engine to llama.cpp keeps 512K/1M buttons unlocked and auto-selects Q4_0 KV cache.
  const engineSelect = cfg.locator(".co-engine-select").nth(0);
  await engineSelect.click();
  await page.locator(".co-engine-select-dropdown:visible").getByText("llama.cpp", { exact: true }).click();
  await expect(cfg.getByRole("button", { name: "512K", exact: true })).toBeVisible();
  await expect(cfg.getByRole("button", { name: "1M", exact: true })).toBeVisible();
  await expect(cfg.locator(".co-param-vram-delta")).toContainText("Q4_0 KV");
});

test("Settings shows auto-start Public API after model load toggle enabled by default and persists changes", async ({
  page,
}) => {
  await mock(page, true);
  await navItem(page, "设置").click();

  const row = page.locator('[data-testid="settings-auto-start-public-api-row"]');
  await expect(row).toBeVisible();
  await expect(row).toContainText("装载模型后自动开启对外 API");

  const sw = page.locator('[data-testid="settings-auto-start-public-api-switch"]');
  await expect(sw).toBeVisible();
  await expect(sw).toHaveAttribute("aria-checked", "true");

  await sw.click();
  await expect(sw).toHaveAttribute("aria-checked", "false");
  await expect
    .poll(async () =>
      page.evaluate(() =>
        (window as any).__calls
          .filter((c: any) => c.action === "settings.save")
          .map((c: any) => c.payload?.auto_start_public_api),
      ),
    )
    .toContain(false);

  await sw.click();
  await expect(sw).toHaveAttribute("aria-checked", "true");
  await expect
    .poll(async () =>
      page.evaluate(() =>
        (window as any).__calls
          .filter((c: any) => c.action === "settings.save")
          .map((c: any) => c.payload?.auto_start_public_api),
      ),
    )
    .toEqual([false, true]);
});

test("Community hub search automatically recognizes Hugging Face collection URLs and renders collection banner", async ({
  page,
}) => {
  await mock(page, true);
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.runtime.gpu = {
      name: "NVIDIA L4",
      compute_cap: "8.9",
      total_mib: 23034,
      used_mib: 300,
    };
    const original = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, request: any) => {
      if (
        request?.action === "hub.search" &&
        String(request.payload?.query || "").includes(
          "collections/nokeepai/qwen4-35b-a3b-unbound",
        )
      ) {
        (window as any).__calls.push(request);
        return JSON.stringify({
          collection: {
            slug: "nokeepai/qwen4-35b-a3b-unbound-6b148161b7a2319cda1ecd64",
            title: "Qwen4-35B-A3B-Unbound",
            description: "Uncensored Qwen4-35B-A3B collection",
            owner: "nokeepai",
            url: "https://huggingface.co/collections/nokeepai/qwen4-35b-a3b-unbound",
            total_items: 2,
          },
          models: [
            {
              repo: "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
              downloads: 174043,
              likes: 300,
              gated: false,
              pipeline: "image-text-to-text",
              modality: "text",
              comfy_only: false,
              family: "Qwen",
              params: "35B-A3B",
            },
            {
              repo: "nokeepai/Qwen4-35B-A3B-Unbound-FP8",
              downloads: 238,
              likes: 2,
              gated: false,
              pipeline: "image-text-to-text",
              modality: "text",
              comfy_only: false,
              family: "Qwen",
              params: "35B-A3B",
            },
          ],
          next_cursor: "",
        });
      }
      if (
        request?.action === "hub.files" &&
        request.payload?.repo === "nokeepai/Qwen4-35B-A3B-Unbound-GGUF"
      ) {
        (window as any).__calls.push(request);
        return JSON.stringify({
          repo: "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
          revision: "b".repeat(40),
          modality: "text",
          comfy_only: false,
          files: [
            {
              filename: "IQ4_XS/Qwen4-35B-A3B-Unbound-IQ4_XS-00001-of-00002.gguf",
              format: "gguf",
              size: 32227348832,
              shards: 2,
              quantization: "IQ4_XS",
              supported: true,
              reason: "",
            },
          ],
        });
      }
      return original(method, request);
    };
  });

  await navItem(page, "对外 API").click();
  const drawer = await openApiModelDrawer(page);
  await drawer.locator('.ant-tabs-tab:has-text("社区")').click();

  const searchInput = drawer.getByLabel("搜索 Hugging Face 模型");
  await searchInput.fill(
    "https://huggingface.co/collections/nokeepai/qwen4-35b-a3b-unbound",
  );

  await expect(searchInput).toHaveValue(
    "collections/nokeepai/qwen4-35b-a3b-unbound",
  );
  const banner = drawer.locator(".co-hub-collection-banner");
  await expect(banner).toBeVisible();
  await expect(banner).toContainText("合集");
  await expect(banner).toContainText("Qwen4-35B-A3B-Unbound");
  await expect(banner).toContainText("共 2 个模型");
  await expect(drawer.locator(".co-hub-filter-panel")).toHaveCount(0);
  await expect(drawer.locator(".co-hub-repo")).toHaveCount(2);
  await expect(drawer.locator(".co-hub-repo").first()).toContainText(
    "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
  );

  await banner.getByRole("button", { name: "退出合集" }).click();
  await expect(searchInput).toHaveValue("");
  await expect(banner).toHaveCount(0);
  await expect(drawer.locator(".co-hub-filter-panel")).toBeVisible();
});

test("ComfyUI defaults to Workflow Studio and Native Canvas with built-in workflows hidden, and Settings controls tabs and built-in workflows", async ({
  page,
}) => {
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat) => {
    const state = (window as any).__state;
    state.workflows = cat.templates;
    state.tts_engines = cat.tts_engines;
    // Simulate real production defaults: Studio ON, Live OFF, Built-ins OFF.
    state.settings.comfy_show_studio_tab = true;
    state.settings.comfy_show_live_tab = false;
    state.settings.comfy_show_builtin_workflows = false;
  }, comfyCatalog);

  // 1. Default ComfyUI view shows Workflow Studio + Native Canvas (Live Studio hidden),
  //    with built-in workflows hidden and empty state offering a Settings shortcut.
  await navItem(page, "ComfyUI").click();
  await expect(
    page.getByRole("heading", { name: "ComfyUI 工作流引擎", exact: true }),
  ).toBeVisible();
  const comfyTabs = page.locator(".co-comfy-tabs .ant-tabs-tab");
  await expect(comfyTabs).toHaveCount(2);
  await expect(comfyTabs.nth(0)).toContainText("工作流工坊");
  await expect(comfyTabs.nth(1)).toContainText("原生画布");
  await expect(page.getByTestId("comfy-studio-empty-card")).toBeVisible();
  await expect(page.locator(".co-comfy-count-tag")).toContainText("0 个工作流");
  await expect(page.locator(".co-comfy-workflow-list")).toHaveCount(0);

  // Clicking the Settings link inside empty state jumps straight to Settings.
  await page.getByTestId("comfy-empty-open-settings-btn").click();
  const comfySection = page.getByTestId("settings-comfyui-section");
  await expect(comfySection).toBeVisible();

  // 2. Settings reflects defaults: Studio ON, Built-in Workflows OFF, Live Studio OFF.
  const studioSwitch = page.getByTestId("settings-comfy-studio-tab-switch");
  const builtinSwitch = page.getByTestId(
    "settings-comfy-builtin-workflows-switch",
  );
  const liveSwitch = page.getByTestId("settings-comfy-live-tab-switch");
  await expect(studioSwitch).toHaveAttribute("aria-checked", "true");
  await expect(builtinSwitch).toHaveAttribute("aria-checked", "false");
  await expect(liveSwitch).toHaveAttribute("aria-checked", "false");

  // 3. Disabling Workflow Studio tab hides it and shows ONLY Native Canvas without the Studio export tip.
  await studioSwitch.click();
  await expect(studioSwitch).toHaveAttribute("aria-checked", "false");

  await navItem(page, "ComfyUI").click();
  await expect(comfyTabs).toHaveCount(1);
  await expect(comfyTabs.first()).toContainText("原生画布");
  await expect(page.locator(".co-comfy-canvas-section")).toBeVisible();
  await expect(page.locator(".co-comfy-canvas-dev-tip")).toHaveCount(0);
  await expect(page.locator(".co-comfy-workflow-list")).toHaveCount(0);

  // 4. Enabling built-in workflows while Studio tab is off auto-enables Studio tab too and reveals all 5 built-in entries.
  await navItem(page, "设置").click();
  await builtinSwitch.click();
  await expect(builtinSwitch).toHaveAttribute("aria-checked", "true");
  await expect(studioSwitch).toHaveAttribute("aria-checked", "true");

  await navItem(page, "ComfyUI").click();
  const cards = page.locator(".co-comfy-workflow-list .co-comfy-workflow-item");
  await expect(cards).toHaveCount(5);
  await expect(page.locator(".co-comfy-count-tag")).toContainText("5 个工作流");

  // 5. Importing a custom workflow and hiding built-ins preserves ONLY the custom workflow.
  await page.evaluate(() => {
    const state = (window as any).__state;
    state.workflows = [
      ...state.workflows,
      {
        id: "custom-user-wf",
        name: "自定义文生图",
        description: "用户导入的测试工作流",
        source: "custom",
        node_count: 3,
        fields: [],
      },
    ];
  });
  await navItem(page, "设置").click();
  await builtinSwitch.click();
  await expect(builtinSwitch).toHaveAttribute("aria-checked", "false");

  await navItem(page, "ComfyUI").click();
  await expect(cards).toHaveCount(1);
  await expect(cards.first()).toContainText("自定义文生图");

  // 6. Hiding Studio tab while built-ins are enabled falls back to Native Canvas and shows the helper tag in Settings.
  await navItem(page, "设置").click();
  await builtinSwitch.click();
  await expect(builtinSwitch).toHaveAttribute("aria-checked", "true");
  await studioSwitch.click();
  await expect(studioSwitch).toHaveAttribute("aria-checked", "false");
  await expect(builtinSwitch).toHaveAttribute("aria-checked", "true");
  await expect(
    page.getByTestId("settings-comfy-builtin-need-studio-tag"),
  ).toBeVisible();

  await navItem(page, "ComfyUI").click();
  await expect(comfyTabs).toHaveCount(1);
  await expect(comfyTabs.first()).toContainText("原生画布");

  // 7. Live Studio tab toggle adds and removes the Live Studio tab cleanly.
  await navItem(page, "设置").click();
  await liveSwitch.click();
  await expect(liveSwitch).toHaveAttribute("aria-checked", "true");

  await navItem(page, "ComfyUI").click();
  await expect(comfyTabs).toHaveCount(2);
  await expect(comfyTabs.nth(0)).toContainText("实时演播");
  await expect(comfyTabs.nth(1)).toContainText("原生画布");

  await navItem(page, "设置").click();
  await liveSwitch.click();
  await expect(liveSwitch).toHaveAttribute("aria-checked", "false");

  await navItem(page, "ComfyUI").click();
  await expect(comfyTabs).toHaveCount(1);
  await expect(comfyTabs.first()).toContainText("原生画布");
});

test("ComfyUI with hidden built-ins preserves imported workflow drawer and historical output config reuse across snapshot polls", async ({
  page,
}) => {
  const comfyCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  await mock(page, true);
  await page.evaluate((cat) => {
    const state = (window as any).__state;
    state.workflows = cat.templates;
    state.tts_engines = cat.tts_engines;
    state.settings.comfy_show_studio_tab = true;
    state.settings.comfy_show_live_tab = false;
    state.settings.comfy_show_builtin_workflows = false;
    state.comfy_outputs = [
      {
        id: "out-hist-dh-1",
        task_id: "task-hist-dh-1",
        workflow_id: "digital-human-infinitetalk",
        workflow_name: "口播数字人 · 长视频推荐版",
        filename: "hist_dh.mp4",
        kind: "video",
        mime: "video/mp4",
        size: 1024,
        created_at: 1730000000,
        engine: "infinitetalk",
        gpu_name: "NVIDIA T4",
        elapsed_seconds: 12,
        run_config: {
          workflow_id: "digital-human-infinitetalk",
          workflow_name: "口播数字人 · 长视频推荐版",
          engine: "infinitetalk",
          gpu_name: "NVIDIA T4",
          params: {
            "pipeline.script_text": "历史口播复现文案",
          },
        },
      },
    ];
  }, comfyCatalog);

  await navItem(page, "ComfyUI").click();
  await expect(page.getByTestId("comfy-studio-empty-card")).toBeVisible();

  // 1. Import first custom workflow while built-ins are hidden -> drawer opens and survives polls.
  await page.getByRole("button", { name: "导入工作流 JSON", exact: true }).click();
  const modal = page.locator(".ant-modal-content:visible");
  await modal.getByLabel("工作流名称").fill("仅自定义导入");
  await modal.getByLabel("API 工作流 JSON").fill(
    JSON.stringify({
      "6": {
        class_type: "CLIPTextEncode",
        inputs: { text: "sunrise over mountains" },
      },
    }),
  );
  await modal.getByRole("button", { name: "导入工作流", exact: true }).click();
  const paramDrawer = page.locator(
    ".co-comfy-param-drawer-root .ant-drawer-content",
  );
  await expect(paramDrawer).toBeVisible();
  await expect(paramDrawer).toContainText("仅自定义导入");
  // Wait past a snapshot poll cycle and ensure the drawer stays open.
  await page.waitForTimeout(1800);
  await expect(paramDrawer).toBeVisible();
  await expect(paramDrawer).toContainText("仅自定义导入");
  await page.keyboard.press("Escape");
  await expect(paramDrawer).toBeHidden();

  // 2. Reuse run config from a historical built-in digital human output while built-ins remain hidden.
  await page.locator(".co-comfy-outputs-trigger").click();
  const outputsDrawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(outputsDrawer).toBeVisible();
  await outputsDrawer
    .getByRole("button", { name: /来源与配置/ })
    .first()
    .click();
  await outputsDrawer
    .getByTestId("comfy-output-view-config-btn")
    .first()
    .click();
  const configModal = page.locator(".ant-modal-content:visible");
  await expect(configModal).toBeVisible();
  await configModal.getByTestId("comfy-output-config-modal-reuse").click();

  await expect(paramDrawer).toBeVisible();
  await expect(
    paramDrawer.getByTestId("comfy-digital-human-engine-switcher"),
  ).toBeVisible();
  await page.waitForTimeout(1800);
  await expect(paramDrawer).toBeVisible();
  await expect(
    paramDrawer.getByTestId("comfy-digital-human-engine-switcher"),
  ).toBeVisible();
});

test("GPU allocation proxy supports structured fields, multi-format smart parsing, and load-saved editing", async ({
  page,
}) => {
  await mock(page, false);
  await page.goto("/");
  await navItem(page, "设置").click();

  // Open the GPU allocation proxy editor
  await page.getByRole("button", { name: "配置代理", exact: true }).click();
  await expect(page.getByTestId("settings-assign-proxy-editor")).toBeVisible();

  // 1. Parse host:port:user:pass with special chars ($&) via quick-parse box + Parse button
  const quickInput = page.locator("#settings-assign-proxy");
  const hostInput = page.locator("#settings-assign-proxy-host");
  const portInput = page.locator("#settings-assign-proxy-port");
  const userInput = page.locator("#settings-assign-proxy-username");
  const passInput = page.locator("#settings-assign-proxy-password");

  await quickInput.fill("proxyus.rola.vip:2000:SYS427032ekh_1:$&iaau");
  await page.getByTestId("settings-assign-proxy-parse-btn").click();

  await expect(quickInput).toHaveValue("");
  await expect(hostInput).toHaveValue("proxyus.rola.vip");
  await expect(portInput).toHaveValue("2000");
  await expect(userInput).toHaveValue("SYS427032ekh_1");
  await expect(passInput).toHaveValue("$&iaau");

  // Switch protocol to SOCKS5 and save -> canonical RFC 3986 URL sent to settings.save
  await page.getByTestId("settings-assign-proxy-scheme").click();
  await page.locator(".ant-select-item-option").filter({ hasText: /^SOCKS5$/ }).click();
  await page.getByTestId("settings-assign-proxy-save-btn").click();

  await expect
    .poll(async () => {
      const calls: any[] = await page.evaluate(() => (window as any).__calls);
      return calls.filter((c) => c.action === "settings.save").length;
    })
    .toBe(1);
  const saveCall = await page.evaluate(() => {
    const calls: any[] = (window as any).__calls;
    return calls.find((c) => c.action === "settings.save");
  });
  expect(saveCall.payload).toEqual({
    assign_proxy: "socks5://SYS427032ekh_1:%24%26iaau@proxyus.rola.vip:2000",
    assign_proxy_enabled: true,
  });

  // 2. Re-open editor and load saved proxy back into structured fields
  await page.getByRole("button", { name: /^编\s*辑$/ }).click();
  await page.getByTestId("settings-assign-proxy-load-saved-btn").click();
  await expect(hostInput).toHaveValue("proxyus.rola.vip");
  await expect(portInput).toHaveValue("2000");
  await expect(userInput).toHaveValue("SYS427032ekh_1");
  await expect(passInput).toHaveValue("$&iaau");

  // 3. Edit individual fields directly and test connectivity
  await portInput.fill("2001");
  await page.getByTestId("settings-assign-proxy-test-btn").click();
  await expect
    .poll(async () => {
      const calls: any[] = await page.evaluate(() => (window as any).__calls);
      return calls.filter((c) => c.action === "settings.assign_proxy.test").length;
    })
    .toBe(1);
  const testCall = await page.evaluate(() => {
    const calls: any[] = (window as any).__calls;
    return calls.find((c) => c.action === "settings.assign_proxy.test");
  });
  expect(testCall.payload).toEqual({
    assign_proxy: "socks5://SYS427032ekh_1:%24%26iaau@proxyus.rola.vip:2001",
  });

  // 4. Smart paste directly into Host input distributes all fields
  await hostInput.evaluate((el) => {
    const dt = new DataTransfer();
    dt.setData("text/plain", "http://alice:p@ss@10.0.0.9:7890");
    el.dispatchEvent(
      new ClipboardEvent("paste", {
        clipboardData: dt,
        bubbles: true,
        cancelable: true,
      }),
    );
  });
  await expect(hostInput).toHaveValue("10.0.0.9");
  await expect(portInput).toHaveValue("7890");
  await expect(userInput).toHaveValue("alice");
  await expect(passInput).toHaveValue("p@ss");
});

test("community version picker add-to-mine works while GPU is starting and shows install errors inline", async ({
  page,
}) => {
  await mock(page, false);
  await page.evaluate(() => {
    const s = (window as any).__state;
    s.runtime.state = "starting";
    s.runtime.gpu = { name: "NVIDIA L4", total_mib: 24576, used_mib: 0 };
    s.operation = {
      title: "启动远端 GPU",
      running: true,
      kind: "runtime_start",
      waiting_retry: true,
      gpu: "L4",
    };
    const origCall = (window as any).mygo.call;
    (window as any).__failNextHubInstall = true;
    (window as any).mygo.call = async (method: string, ...args: any[]) => {
      if (
        method === "ColabOneDesktop.Command" &&
        args[0]?.action === "hub.install" &&
        (window as any).__failNextHubInstall
      ) {
        (window as any).__failNextHubInstall = false;
        throw new Error("服务返回 HTTP 401，请检查授权和配置");
      }
      return origCall(method, ...args);
    };
  });

  const drawer = await openApiModelDrawer(page);
  await drawer.getByRole("tab", { name: /^社\s*区$/ }).click();
  const hubCard = drawer.locator(".co-hub-repo", { hasText: "org/Qwen-GGUF" });
  await expect(hubCard).toBeVisible();
  await hubCard.getByRole("button", { name: "选择版本" }).click();

  const picker = hubCard.locator(".co-hub-selection");
  const quantList = picker.getByRole("radiogroup", { name: "选择量化版本" });
  await expect(quantList).toBeVisible();

  const saveBtn = picker.getByRole("button", { name: "加入我的" });
  await expect(saveBtn).toBeEnabled();

  // First click simulates a backend error: error renders inline while keeping versions & save button visible.
  await saveBtn.click();
  await expect(picker.locator(".co-vp-action-error")).toContainText(
    "服务返回 HTTP 401，请检查授权和配置",
  );
  await expect(quantList).toBeVisible();
  await expect(saveBtn).toBeEnabled();

  // Second click succeeds while runtime_start operation is still active.
  await saveBtn.click();
  await expect(drawer.getByRole("tab", { name: /^我\s*的/ })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  const installCall = await page.evaluate(() =>
    (window as any).__calls.find((c: any) => c.action === "hub.install"),
  );
  expect(installCall?.payload).toMatchObject({
    repo: "org/Qwen-GGUF",
    download: false,
  });
});

async function openShortDramaStudio(
  page: import("@playwright/test").Page,
  create = true,
  finishCuts = false,
  score = false,
  narration = false,
  boards: "new" | "legacy" | "generate" = "new",
  readings = false,
) {
  const template = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  ).templates.find((t: any) => t.id === "short-drama-h3");
  await mock(page, true);
  const settings = { t: template, finishCuts, score, narration, boards, readings };
  await page.evaluate(({ t, finishCuts, score, narration, boards, readings }) => {
    const w = window as any;
    const state = w.__state;
    state.workflows = [t];
    if (score) state.runtime.capabilities.push("comfyui_short_drama_score");
    if (narration) state.runtime.capabilities.push("comfyui_short_drama_narration");
    if (readings) state.runtime.capabilities.push("comfyui_short_drama_readings");
    state.runtime.capabilities.push(
      "comfyui_short_drama_h3",
      "comfyui_short_drama_frames",
    );
    state.runtime.gpu.total_mib = 98304;
    state.runtime.resources.gpu.total_mib = 98304;
    state.ai_providers = {
      openai: {
        provider_id: "openai",
        prompt_ready: true,
        image_ready: boards === "generate",
        configured: true,
        text_model: "test",
      },
      volcengine: {},
    };
    const previous = w.mygo.call;
    w.mygo.call = async (method: string, ...args: any[]) => {
      const req = args[0];
      if (
        method === "ColabOneDesktop.Command" &&
        req.action === "short_drama.create"
      ) {
        w.__calls.push(req);
        if (["scene", "composition", "landing"].includes(req.payload.mode)) {
          if (boards !== "generate") throw new Error("Unexpected image request");
          const canvas = document.createElement("canvas");
          canvas.width = 90;
          canvas.height = 160;
          const ctx = canvas.getContext("2d")!;
          ctx.fillStyle = "hsl(" + w.__calls.length * 25 + " 55% 55%)";
          ctx.fillRect(0, 0, 90, 160);
          return JSON.stringify({ image: canvas.toDataURL() });
        }
        if (req.payload.mode === "choreography")
          return JSON.stringify({ needed:false, reason:"保持原有表演" });
        if (req.payload.mode === "choreography_stills")
          return JSON.stringify({ conflict:"两张图中的窗轴方向不同" });
        if (req.payload.mode === "direction") {
          const input = JSON.parse(req.payload.input);
          return JSON.stringify({
            direction: {
              action:
                "In the lobby, performer 1 turns toward the desk as the camera moves closer.",
              ambience: "A single ticking clock.",
              voices: input.dialogue.map(() => "Hushed and even."),
            },
          });
        }
        if (req.payload.mode === "frames")
          return JSON.stringify({ desc: "风吹起落叶，镜头移向渐亮的路灯。" });
        const { cast } = JSON.parse(req.payload.input);
        return JSON.stringify({
          title: "归途",
          shots: [
            {
              title: "重逢",
              desc: "车站，雨停了。",
              cast: cast.map((r: any) => r.id),
              seconds: 8,
              lines: [
                { who: cast[0].id, text: "还记得这里吗？" },
                { who: cast[1].id, text: "一直都记得。" },
              ],
            },
          ],
        });
      }
      if (
        method === "ColabOneDesktop.Command" &&
        req.action === "comfyui.run" &&
        req.payload.workflow_id === t.id
      ) {
        w.__calls.push(req);
        const id = "task-" + w.__calls.length;
        const cut = JSON.parse(req.payload.overrides["pipeline.episode_json"]);
        if (cut.quality === "final" && !finishCuts) {
          state.runtime.tasks.unshift({
            id,
            kind: "comfyui_run",
            state: "queued",
            workflow_id: t.id,
            message: "等待拍摄",
            progress: 0,
            created_at: Date.now() / 1000,
          });
          return JSON.stringify({ id, state: "queued" });
        }
        state.comfy_outputs.unshift({
          id: w.__calls.length.toString(16).padStart(32, "0"),
          workflow_id: t.id,
          workflow_name: t.name,
          task_id: id,
          kind: "video",
          extension: "mp4",
          mime: "video/mp4",
          filename:
            cut.quality === "final"
              ? (cut.delivery || "native") + ".mp4"
              : "rough.mp4",
          size: 256,
          created_at: Date.now() / 1000,
          storage: "runtime",
        });
        return JSON.stringify({ id, state: "completed" });
      }
      return previous(method, ...args);
    };
  }, settings);
  await navItem(page, "ComfyUI").click();
  const card = page
    .locator('[data-workflow-entry-key="short-drama-h3"]')
    .first();
  await card.click();
  const studio = page.getByTestId("short-drama-studio");
  await expect(studio.getByRole("heading", { name: "我的工程" })).toBeVisible();
  if (!create) return { studio, card };
  if (boards === "legacy") {
    // Exercise the real pre-board file importer for tests of historical
    // reference allocation and older productions with text-only actors.
    await studio.getByLabel("选择短剧工程").setInputFiles({
      name: "episode.colabone.json",
      mimeType: "application/json",
      buffer: Buffer.from(JSON.stringify({
        format: "colabone.short-drama.v1",
        plan: { id: "episode", title: "未命名短剧", story: "", style: "跟随参考图", format: "9:16", roles: [], shots: [] },
        media: {},
      })),
    });
  } else await studio.getByRole("button", { name: "新建工程" }).click();
  await expect(
    studio.getByRole("heading", { name: "选角与定妆" }),
  ).toBeVisible();
  return { studio, card };
}

async function approveShortDramaBoards(studio: import("@playwright/test").Locator) {
  await studio.getByRole("button", { name: "补图与审图" }).click();
  const panel = studio.getByRole("dialog", { name: "场景与分镜图" });
  const files = await panel.locator(".co-board-entry").evaluateAll((entries) =>
    entries.map((entry, i) => {
      const canvas = document.createElement("canvas");
      canvas.width = 90;
      canvas.height = 160;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = "hsl(" + i * 57 + " 55% 55%)";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      return {
        name: entry.getAttribute("title")!.split(" · ")[0] + ".png",
        base64: canvas.toDataURL().split(",")[1],
      };
    }),
  );
  expect(files.length).toBeGreaterThanOrEqual(2);
  await panel.getByLabel("批量选择场景与分镜图").setInputFiles(files.reverse().map((file) => ({
    name: file.name, mimeType: "image/png", buffer: Buffer.from(file.base64, "base64"),
  })));
  await panel.getByRole("button", { name: "确认导入" }).click();
  for (let i = 0; i < files.length; i++)
    await panel.getByRole("button", { name: "确认这张" }).click();
  await expect(panel.getByText("已确认 " + files.length + " / " + files.length)).toBeVisible();
  await panel.getByRole("button", { name: "关闭审图" }).click();
}

async function addShortDramaPortrait(studio: import("@playwright/test").Locator) {
  const chooser = studio.page().waitForEvent("filechooser");
  await studio.getByText("上传角色照片").click();
  await (await chooser).setFiles({
    name: "portrait.png",
    mimeType: "image/png",
    buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=", "base64"),
  });
  await expect(studio.getByText("参考图 · 1 张")).toBeVisible();
}

async function approveShortDramaDraft(studio: import("@playwright/test").Locator) {
  const review = studio.getByRole("checkbox", { name: /我已审看这版初剪/ });
  await expect(review).not.toBeChecked();
  await expect(
    studio.getByRole("button", { name: /确认初剪，制作正式版/ }),
  ).toBeDisabled();
  await review.check();
}

async function shootShortDramaSample(
  studio: import("@playwright/test").Locator,
) {
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  await click("剧本对白");
  await studio.getByLabel("整段剧情").fill("候车室里空无一人。");
  await click("按原文分镜");
  await approveShortDramaBoards(studio);
  await click("生成初剪");
  const choice = antSelect(studio, "成品规格");
  await expect(choice).toContainText("768P · H3 原画");
  await approveShortDramaDraft(studio);
  return {
    click,
    choice,
    submit: studio.getByRole("button", { name: /确认初剪，制作正式版/ }),
  };
}

test("Short Drama Studio pins an approved composition without generating or sending another image", async ({ page }) => {
  const { studio } = await openShortDramaStudio(page, true, true, true, false, "generate");
  const click = (name: string) => studio.getByRole("button", { name, exact: true }).click();
  await click("剧本对白");
  await studio.getByLabel("整段剧情").fill("内景 · 花房 · 夜\n一枚花瓣沿着玻璃落下。");
  await click("按原文分镜");
  await approveShortDramaBoards(studio);
  const counts = () => page.evaluate(() => (window as any).__calls
    .filter((c: any) => c.action === "short_drama.create" || c.action === "comfyui.run").length);
  const initial = await counts();
  await click("分镜构图");
  await click("将构图设为首帧");
  await click("恢复为构图参考");
  await click("将构图设为首帧");
  await click("关闭审图");
  await click("分镜构图");
  await expect(studio.getByText(/本图已固定为首帧/)).toBeVisible();
  await click("关闭审图");
  expect(await counts()).toBe(initial);
  await click("生成初剪");
  await expect(studio.getByRole("region", { name: "初剪验收" })).toBeVisible();
  const shot = await page.evaluate(() => JSON.parse((window as any).__calls
    .find((r: any) => r.action === "comfyui.run").payload.overrides["pipeline.episode_json"]).shots[0]);
  expect(shot.start_keyframe).toMatch(/^input:/);
  expect(shot.end_keyframe).toBeUndefined();
  expect(shot.scene_image).toBeUndefined();
});

test("Short Drama Studio reviews an optional closing pose separately and sends both approved frames", async ({ page }) => {
  const { studio } = await openShortDramaStudio(page, true, true, true, false, "generate");
  const click = (name: string) => studio.getByRole("button", { name, exact: true }).click();
  await click("剧本对白");
  await studio.getByLabel("整段剧情").fill("内景 · 茶室 · 日\n风吹开虚掩的窗。");
  await click("按原文分镜");
  await approveShortDramaBoards(studio);
  await click("分镜构图");
  const panel = studio.getByRole("dialog", { name: "场景与分镜图" });
  await panel.getByText("补一张动作落幅", { exact: true }).click();
  await panel.getByLabel("落幅要求").fill("窗扇已开至一半");
  await click("生成落幅");
  await expect(panel.getByText(/核对后再设为尾帧/)).toBeVisible();
  await click("确认生成");
  await expect(panel.getByRole("img", { name: "待确认的落幅" })).toBeVisible();
  await click("放弃这张");
  await expect(panel.getByText("已确认 2 / 2")).toBeVisible();
  await click("生成落幅");
  await click("确认生成");
  await click("确认首尾帧");
  await expect(panel.getByText("补一张动作落幅", { exact: true })).toHaveCount(0);
  await click("关闭审图");
  await click("生成初剪");
  await expect(studio.getByRole("region", { name: "初剪验收" })).toBeVisible();
  const result = await page.evaluate(() => {
    const calls = (window as any).__calls;
    return {
      frames: calls.filter((r: any) => r.action === "short_drama.create" && r.payload.mode === "landing")
        .map((r: any) => JSON.parse(r.payload.input).revision),
      shot: JSON.parse(calls.find((r: any) => r.action === "comfyui.run").payload.overrides["pipeline.episode_json"]).shots[0],
    };
  });
  expect(result.frames).toEqual(["窗扇已开至一半", "窗扇已开至一半"]);
  expect(result.shot.start_keyframe).toMatch(/^input:/);
  expect(result.shot.end_keyframe).toMatch(/^input:/);
  expect(result.shot.end_keyframe).not.toBe(result.shot.start_keyframe);
  expect(result.shot.scene_image).toBeUndefined();
});

test("Short Drama Studio sends only the reviewed picture after an explicit visual rehearsal request", async ({ page }) => {
  const { studio } = await openShortDramaStudio(page, true, false, false, false, "generate");
  await studio.getByRole("button", {name:"添加角色", exact:true}).click();
  await studio.getByLabel("角色名", {exact:true}).fill("沈棠");
  await addShortDramaPortrait(studio);
  await studio.getByRole("button", {name:"保存并加入本剧",exact:true}).click();
  await studio.getByRole("button", {name:"剧本对白",exact:true}).click();
  await studio.getByLabel("整段剧情").fill("风吹开虚掩的窗，沈棠走近窗边。\n沈棠：风起了。");
  await studio.getByRole("button", {name:"按原文分镜",exact:true}).click();
  await approveShortDramaBoards(studio);
  await studio.getByText(/白模预演与分拍审片/).click();
  await studio.getByText("让 AI 为本镜写脚本", {exact:true}).click();
  const requests = () => page.evaluate(() => (window as any).__calls
    .filter((c:any)=>c.action==="short_drama.create" && c.payload.mode==="choreography_stills")
    .map((c:any)=>c.payload));
  expect(await requests()).toEqual([]);
  await studio.getByRole("button", {name:"看图编排本镜",exact:true}).click();
  await expect(studio.getByText(/两张图中的窗轴方向不同/).first()).toBeVisible();
  const sent = await requests();
  expect(sent).toHaveLength(1);
  expect(Object.keys(sent[0].frames)).toEqual(["composition"]);
  expect(sent[0].frames.composition).toMatch(/^data:image\//);
  expect(sent[0].input).not.toContain("data:image");
  expect(sent[0].images).toBeUndefined();
});

test("Short Drama Studio reviews a set and composition before H3 and reuses just the set next episode", async ({ page }) => {
  const { studio } = await openShortDramaStudio(page, true, true, true, false, "generate");
  const click = (name: string) => studio.getByRole("button", { name, exact: true }).click();
  const panel = studio.getByRole("dialog", { name: "场景与分镜图" });
  const calls = () => page.evaluate(() => (window as any).__calls
    .filter((r: any) => r.action === "short_drama.create" && ["scene", "composition"].includes(r.payload.mode))
    .map((r: any) => r.payload));
  const script = "内景 · 茶室 · 日\n日光照在茶杯上。";
  await click("剧本对白");
  await studio.getByLabel("整段剧情").fill(script);
  await click("按原文分镜");
  await click("生成初剪");
  await expect(panel).toBeVisible();
  expect(await calls()).toEqual([]);
  expect(await page.evaluate(() => (window as any).__calls
    .some((r: any) => ["comfyui.input.upload", "comfyui.run"].includes(r.action)))).toBe(false);
  const generate = async () => {
    await panel.getByRole("button", { name: "批量补图 · 1 张" }).click();
    await expect(panel.getByText(/服务可能计费/)).toBeVisible();
    await click("确认生成");
    await expect(panel.getByRole("button", { name: "确认这张" })).toBeEnabled();
  };
  await generate();
  await expect(panel.getByRole("button", { name: "批量补图 · 0 张" })).toBeDisabled();
  await click("确认这张");
  await generate();
  await click("确认这张");
  await expect(panel.getByText("已确认 2 / 2")).toBeVisible();
  const generated = await calls();
  expect(generated.map((r: any) => r.mode)).toEqual(["scene", "composition"]);
  expect(generated[0].images).toEqual([]);
  expect(generated[1].image_roles[0]).toContain("空景");
  expect(generated[1].images).toHaveLength(1);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => panel.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await click("放大当前图片");
  await expect(panel.getByRole("button", { name: "收起大图" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 850 });
  await click("关闭审图");
  await studio.getByLabel("本镜画面").fill("茶杯静置，光线从桌面移过。");
  await click("生成初剪");
  await expect(panel).toBeVisible();
  await click("沿用原图重新送审");
  await click("确认这张");
  await click("关闭审图");
  await click("生成初剪");
  await expect(studio.getByRole("region", { name: "初剪验收" })).toBeVisible();
  const shot = await page.evaluate(() => JSON.parse((window as any).__calls
    .find((r: any) => r.action === "comfyui.run").payload.overrides["pipeline.episode_json"]).shots[0]);
  expect(shot.scene_image).toMatch(/^input:/);
  expect(shot.start_keyframe).toBeFalsy();
  expect(shot.cast_images).toEqual([]);
  await studio.locator(".co-project").click();
  await click("沿用本集开新一集");
  await studio.getByLabel("整段剧情").fill(script);
  await click("按原文分镜");
  await click("补图与审图");
  await expect(panel.getByText("已确认 1 / 2")).toBeVisible();
  await expect(panel.getByRole("button", { name: "批量补图 · 1 张" })).toBeEnabled();
  expect(await calls()).toHaveLength(2);
});

test("Short Drama Studio adds narration without roles and keeps unsupported services from speaking it on screen", async ({ page }) => {
  const { studio } = await openShortDramaStudio(page);
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  await click("剧本对白");
  await studio.getByLabel("整段剧情").fill("夜雨掠过空旷的站台。");
  await click("按原文分镜");
  await click("加一句旁白");
  await studio.getByLabel("输入台词").fill("末班车已经开走。");
  await expect(antSelect(studio, "台词类型")).toContainText("旁白");
  await expect(antSelect(studio, "说话人")).toHaveCount(0);
  await click("预演全片");
  await expect(studio.getByText(/本剧有旁白或内心独白/).first()).toBeVisible();
  await expect(studio.getByRole("button", { name: "生成初剪 · 480P" })).toBeDisabled();
  expect(
    await page.evaluate(() =>
      (window as any).__calls.some((c: any) => c.action === "comfyui.run"),
    ),
  ).toBe(false);
});

test("Short Drama Studio sends Mandarin readings per occurrence without changing the transcript", async ({ page }) => {
  const { studio } = await openShortDramaStudio(page, true, false, false, true, "new", true);
  const click = (name: string) => studio.getByRole("button", { name, exact: true }).click();
  await click("剧本对白");
  await studio.getByLabel("整段剧情").fill("雨落在空旷的巷子。");
  await click("按原文分镜");
  await click("加一句旁白");
  const input = studio.getByLabel("输入台词");
  const text = "银行门前有人横行。";
  await input.fill(text);
  const details = studio.locator(".co-readings");
  await details.locator("summary").click();
  await click("háng · 银行");
  await chooseAntOption(page, antSelect(details, "选择多音字位置"), "第 8 字");
  await click("xíng · 横行");
  await expect(input).toHaveValue(text);
  await input.fill("旧银行。");
  await expect(details.locator("summary")).toContainText("1 处可选");
  await input.fill(text);
  await click("háng · 银行");
  await chooseAntOption(page, antSelect(details, "选择多音字位置"), "第 8 字");
  await click("xíng · 横行");
  await approveShortDramaBoards(studio);
  await click("生成初剪");
  await expect(studio.getByRole("region", { name: "初剪验收" })).toBeVisible();
  const shot = await page.evaluate(() => JSON.parse((window as any).__calls
    .find((r: any) => r.action === "comfyui.run").payload.overrides["pipeline.episode_json"]).shots[0]);
  expect(shot.dialogues).toMatchObject([{
    text_primary: text, delivery: "narration",
    readings: [{ index: 1, char: "行", pinyin: "hang2" }, { index: 7, char: "行", pinyin: "xing2" }],
  }]);
});

test("Short Drama Studio switches line delivery without adding an offscreen actor", async ({ page }) => {
  const { studio } = await openShortDramaStudio(page, true, false, false, true);
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  await click("添加角色");
  await studio.getByLabel("角色名", { exact: true }).fill("沈棠");
  await studio.getByText("保存并加入本剧").click();
  await click("剧本对白");
  await studio.getByLabel("整段剧情").fill("雨水划过车窗。\n沈棠：不能让他发现。");
  await click("按原文分镜");
  const lines = studio.locator(".co-scriptline");
  const delivery = antSelect(lines.first(), "台词类型");
  await expect(delivery).toContainText("对白");
  const actor = studio.locator(".co-frame-cast").getByRole("button", { name: "沈棠" });
  await expect(actor).toBeDisabled();
  await expect(actor).toHaveClass(/is-chosen/);
  await chooseAntOption(page, delivery, "角色内心独白");
  await expect(actor).toBeEnabled();
  await expect(actor).not.toHaveClass(/is-chosen/);
  await expect(antSelect(lines.first(), "说话人")).toContainText("沈棠");
  await click("加一句旁白");
  await expect(studio.getByLabel("输入台词").last()).toBeFocused();
  await studio.getByLabel("输入台词").last().fill("天亮了。");
  await expect(antSelect(lines.last(), "说话人")).toHaveCount(0);
  await expect(antSelect(lines.last(), "台词类型")).toContainText("旁白");
  await approveShortDramaBoards(studio);
  await click("生成初剪");
  await expect(studio.getByRole("checkbox", { name: /我已审看这版初剪/ })).toBeVisible();
  const submitted = await page.evaluate(() => {
    const call = (window as any).__calls.find((v: any) => v.action === "comfyui.run");
    return JSON.parse(call.payload.overrides["pipeline.episode_json"]).shots[0];
  });
  expect(submitted.cast_images).toEqual([]);
  expect(submitted.dialogues).toMatchObject([
    { delivery: "inner", speaker_name: "沈棠", text_primary: "不能让他发现。" },
    { delivery: "narration", speaker_name: "Narrator", text_primary: "天亮了。" },
  ]);
});

test("Short Drama Studio previews silent motion locally and submits just its ordered sheets", async ({
  page,
}) => {
  const { studio } = await openShortDramaStudio(page);
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  await click("剧本对白");
  await click("手动写分镜");
  await studio.getByLabel("本镜画面").fill("左侧递出礼盒，右侧接稳后再松手。");
  await studio.getByText(/白模预演与分拍审片/).click();
  await click("礼盒交接示例");
  const player = studio.getByLabel("本镜白模预演");
  await expect(player).toBeVisible();
  await expect(studio.getByLabel("接稳秒数")).toHaveValue("2.35");
  await click("逐帧检查手部");
  const inspection = studio.getByRole("region", { name: "H3 运动参考逐帧检查" });
  await expect(inspection.getByText("白模参考", { exact: true })).toBeVisible();
  const slider = inspection.getByRole("slider", { name: "运动参考帧" });
  await expect(slider).toHaveValue("0");
  await inspection.getByRole("button", { name: "下一帧" }).click();
  await expect(slider).toHaveValue("1");
  await inspection.getByRole("button", { name: "落幅" }).click();
  await expect(slider).toHaveValue("123");
  await expect(inspection.getByText("白模参考", { exact: true })).toBeVisible();
  await inspection.getByLabel("运动参考画面").click();
  await expect(inspection.getByRole("button", { name: "2×" })).toHaveAttribute("aria-pressed", "true");
  await click("收起逐帧检查");
  await click("定位到 2.45 秒");
  await expect.poll(() => player.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeCloseTo(2.45);
  const motion = studio.getByLabel("用作 H3 运动参考");
  await expect(motion).not.toBeChecked();
  await motion.check();
  await expect(studio.getByText("请热更新远端服务后再提交运动参考。")).toBeVisible();
  await expect(studio.getByRole("button", { name: "预演全片" })).toBeVisible();
  await expect(studio.getByText("H3 · 运动参考")).toBeVisible();
  await page.evaluate(() =>
    (window as any).__state.runtime.capabilities.push("comfyui_short_drama_motion"),
  );
  const uploads = () => page.evaluate(() =>
    (window as any).__calls.filter((c: any) => c.action === "comfyui.input.upload").map((c: any) => c.payload.filename),
  );
  expect(await uploads()).toEqual([]);
  await studio.getByLabel("本镜画面").fill("左侧伸手递出礼盒，右侧接稳后再松手。");
  await click("确认沿用");
  await approveShortDramaBoards(studio);
  await click("生成初剪");
  await expect(antSelect(studio, "成品规格")).toBeVisible({timeout:30000});
  const raw = await page.evaluate(() =>
    (window as any).__calls.find((c: any) => c.action === "comfyui.run").payload.overrides["pipeline.episode_json"],
  );
  expect(raw).not.toContain("base64");
  expect(raw).not.toContain("motion_video");
  const shot = JSON.parse(raw).shots[0];
  expect(shot.motion_sheets).toHaveLength(4);
  expect(shot.cast_images).toEqual([]);
  expect(shot.scene_image).toMatch(/^input:/);
  expect(await uploads()).toHaveLength(5);
});

test("Short Drama Studio requires a capable runtime for 1080P and keeps legacy final payloads unchanged", async ({
  page,
}) => {
  const { studio } = await openShortDramaStudio(page);
  const { choice, submit } = await shootShortDramaSample(studio);
  await expect(studio.getByText(/当前实例只出原声/)).toBeVisible();
  await expect(studio.getByRole("button", { name: "给这版配乐" })).toHaveCount(
    0,
  );
  await chooseAntOption(page, choice, "Colab 超分");
  await expect(studio.getByText(/当前远端服务需热更新/)).toBeVisible();
  await expect(submit).toBeDisabled();
  await chooseAntOption(page, choice, "MiniMax 再生成");
  await expect(studio.getByLabel("MiniMax API Key")).toHaveCount(0);
  await expect(submit).toBeDisabled();
  await chooseAntOption(page, choice, "H3 原画");
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(studio.getByText("已加入拍摄队列")).toBeVisible();
  const cuts = await page.evaluate(() =>
    (window as any).__calls
      .filter((r: any) => r.action === "comfyui.run")
      .map((r: any) =>
        JSON.parse(r.payload.overrides["pipeline.episode_json"]),
      ),
  );
  expect(cuts.map((c: any) => c.quality)).toEqual(["draft", "final"]);
  for (const cut of cuts) {
    expect(cut).not.toHaveProperty("delivery");
    expect(cut).not.toHaveProperty("h3_confirmed");
    expect(cut).not.toHaveProperty("score");
  }
});

test("Short Drama Studio scores cuts by default and compares cached mixes without retaking or changing HD settings", async ({
  page,
}) => {
  const { studio, card } = await openShortDramaStudio(page, true, true, true);
  await page.evaluate(() => {
    (window as any).__state.runtime.capabilities.push(
      "comfyui_short_drama_1080p",
      "comfyui_short_drama_audio_guide",
    );
  });
  const { choice, click, submit } = await shootShortDramaSample(studio);
  const score = studio.getByRole("checkbox", { name: /AI 自动配乐/ });
  const versions = studio.locator(".co-versionbox .co-version");
  const calls = () =>
    page.evaluate(() =>
      (window as any).__calls
        .filter((r: any) => r.action === "comfyui.run")
        .map((r: any) =>
          JSON.parse(r.payload.overrides["pipeline.episode_json"]),
        ),
    );
  await expect(score).toBeChecked();
  await expect(studio.getByText(/对白时自动压低音乐/)).toBeVisible();
  await click("查看配乐设计");
  await expect(studio.getByLabel("配乐分段")).toContainText("00:00 · 第 1 镜");
  await expect(versions.first()).toContainText("已配乐");
  await score.uncheck();
  await click("制作原声版");
  await expect(versions).toHaveCount(2);
  await expect(versions.first()).toContainText("仅原声");
  await click("对比配乐版");
  await expect(studio.locator(".co-version.is-current")).toContainText(
    "已配乐",
  );
  await click("对比原声版");
  await chooseAntOption(page, choice, "Colab 超分");
  await approveShortDramaDraft(studio);
  await submit.click();
  await expect(versions).toHaveCount(3);
  await expect(versions.first()).toContainText("仅原声");
  await click("关闭短剧片场");
  await card.click();
  await studio.locator(".co-project-card.is-recent").click();
  await expect(score).not.toBeChecked();
  await score.check();
  await click("给这版配乐");
  await expect(versions).toHaveCount(4);
  await expect(versions.first()).toContainText("已配乐");
  await click("对比原声版");
  await expect(choice).toContainText("Colab 超分");
  await click("对比配乐版");
  const runs = await calls();
  expect(runs).toHaveLength(4);
  const [draft, dry, final, mixed] = runs;
  expect(draft.score).toMatchObject({ mode: "auto", cues: [{ start: 1 }] });
  expect(draft.score).not.toHaveProperty("remix_only");
  expect(dry).toEqual({ ...draft, score: { mode: "off", remix_only: true } });
  expect(final).toMatchObject({
    delivery: "sr1080",
    quality: "final",
    reuse_draft_audio: true,
    score: { mode: "off" },
  });
  expect(mixed).toEqual({
    ...final,
    score: { ...draft.score, remix_only: true },
  });
});

test("Short Drama Studio safely stops on a missing cache after upgrading a legacy dry project", async ({
  page,
}) => {
  const { studio, card } = await openShortDramaStudio(page);
  const { click } = await shootShortDramaSample(studio);
  await click("关闭短剧片场");
  await page.evaluate(() => {
    const w = window as any;
    w.__state.runtime.capabilities.push("comfyui_short_drama_score");
    const previous = w.mygo.call;
    w.mygo.call = async (method: string, ...args: any[]) => {
      const req = args[0];
      if (
        method === "ColabOneDesktop.Command" &&
        req.action === "comfyui.run"
      ) {
        w.__calls.push(req);
        const id = "missing-dry";
        w.__state.runtime.tasks.unshift({
          id,
          kind: "comfyui_run",
          state: "failed",
          workflow_id: req.payload.workflow_id,
          progress: 0,
          error: "缺少原声分镜缓存，未重拍。",
          created_at: Date.now() / 1000,
        });
        return JSON.stringify({ id, state: "failed" });
      }
      return previous(method, ...args);
    };
  });
  await card.click();
  await studio.locator(".co-project-card.is-recent").click();
  await expect(studio.locator(".co-version.is-current")).toContainText(
    "仅原声",
  );
  await click("给这版配乐");
  await expect(studio.getByText("混音失败，保留原版")).toBeVisible();
  await expect(studio.getByText("缺少原声分镜缓存，未重拍。")).toBeVisible();
  await click("返回原版");
  await expect(studio.locator(".co-version.is-current")).toContainText(
    "仅原声",
  );
  const calls = await page.evaluate(() =>
    (window as any).__calls
      .filter((call: any) => call.action === "comfyui.run")
      .map((call: any) =>
        JSON.parse(call.payload.overrides["pipeline.episode_json"]),
      ),
  );
  expect(calls).toHaveLength(2);
  expect(calls[0]).not.toHaveProperty("score");
  expect(calls[1]).toMatchObject({
    ...calls[0],
    score: { mode: "auto", remix_only: true },
  });
});

test("Short Drama Studio distinguishes 1080P deliveries and gates each paid run without storing the key", async ({
  page,
}) => {
  const { studio } = await openShortDramaStudio(page, true, true, true);
  await page.evaluate(() => {
    const w = window as any;
    w.__state.runtime.capabilities.push(
      "comfyui_short_drama_1080p",
      "comfyui_short_drama_audio_guide",
    );
    let configured = false,
      region = "cn";
    const previous = w.mygo.call;
    w.mygo.call = async (method: string, ...args: any[]) => {
      const req = args[0];
      if (
        method === "ColabOneDesktop.Command" &&
        req.action.startsWith("short_drama.h3_")
      ) {
        w.__calls.push(req);
        if (req.action === "short_drama.h3_configure") {
          configured = req.payload.api_key === "offline-test-value";
          region = req.payload.region;
        }
        if (req.action === "short_drama.h3_authorize")
          return JSON.stringify({ authorization: "single-use-test-value" });
        return JSON.stringify({ configured, region });
      }
      return previous(method, ...args);
    };
  });
  const calls = (action: string) =>
    page.evaluate(
      (a) =>
        (window as any).__calls
          .filter((r: any) => r.action === a)
          .map((r: any) => r.payload),
      action,
    );
  const { click, choice, submit } = await shootShortDramaSample(studio);
  const heading = (name: string) =>
    studio.getByRole("heading", { name, exact: true });
  await chooseAntOption(page, choice, "Colab 超分");
  await expect(submit).toContainText("1080P");
  await expect(
    studio.getByRole("checkbox", { name: /沿用初剪原声/ }),
  ).toBeChecked();
  await submit.click();
  await expect(heading("正式版 · 1080P 超分")).toBeVisible();
  await expect(
    studio.getByRole("button", { name: "保存正式版" }),
  ).toBeVisible();
  expect(await calls("short_drama.h3_status")).toHaveLength(0);
  await chooseAntOption(page, choice, "H3 原画");
  await expect(heading("初剪 · 480P")).toBeVisible();
  await expect(submit).toContainText("768P");
  await approveShortDramaDraft(studio);
  await submit.click();
  await expect(heading("正式版 · 768P")).toBeVisible();
  await chooseAntOption(page, choice, "MiniMax 再生成");
  await expect(submit).toBeDisabled();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() => studio.evaluate((el) => el.scrollWidth - el.clientWidth))
    .toBeLessThanOrEqual(1);
  await chooseAntOption(page, antSelect(studio, "MiniMax 站点"), "国际站");
  await studio.getByLabel("MiniMax API Key").fill("offline-test-value");
  await click("保存到本机");
  await expect(studio.getByText(/已配置 MiniMax 国际站/)).toBeVisible();
  await approveShortDramaDraft(studio);
  await submit.click();
  const dialog = studio.getByRole("dialog");
  await expect(dialog).toContainText("已送出的云端镜头取消后仍可能计费");
  await expect(dialog).toContainText("参考素材");
  await dialog.getByRole("button", { name: "取消" }).click();
  expect(await calls("short_drama.h3_authorize")).toHaveLength(0);
  expect(await calls("comfyui.run")).toHaveLength(3);
  await page.setViewportSize({ width: 1280, height: 850 });
  await submit.click();
  await click("确认本次付费生成");
  await expect(heading("正式版 · 1080P 再生成")).toBeVisible();
  const score = studio.getByRole("checkbox", { name: /AI 自动配乐/ });
  await score.uncheck();
  await expect(studio.getByText(/更改设置不会重新提交/)).toBeVisible();
  await expect(studio.getByRole("button", { name: "制作原声版" })).toHaveCount(
    0,
  );
  await score.check();
  await click("移除本机密钥");
  await expect(studio.getByLabel("MiniMax API Key")).toHaveValue("");
  expect(await calls("short_drama.h3_configure")).toEqual([
    { region: "global", api_key: "offline-test-value" },
    { region: "global", api_key: "" },
  ]);
  await chooseAntOption(page, choice, "Colab 超分");
  await expect(heading("正式版 · 1080P 超分")).toBeVisible();
  await click("对比初剪");
  await click("对比正式版");
  await expect(heading("正式版 · 1080P 超分")).toBeVisible();
  await studio.locator(".co-version").filter({ hasText: "再生成" }).click();
  await expect(choice).toContainText("MiniMax 再生成");
  const runs = await calls("comfyui.run");
  const [draft, upscaled, native, paid] = runs.map((r: any) =>
    JSON.parse(r.overrides["pipeline.episode_json"]),
  );
  expect(runs).toHaveLength(4);
  for (const cut of [draft, upscaled, native, paid]) {
    expect(cut.score).toMatchObject({ mode: "auto", cues: [{ start: 1 }] });
    expect(cut.score).not.toHaveProperty("remix_only");
  }
  expect(draft.quality).toBe("draft");
  expect(upscaled).toMatchObject({
    quality: "final",
    delivery: "sr1080",
    reuse_draft_audio: true,
    shots: draft.shots,
  });
  expect(upscaled).not.toHaveProperty("h3_confirmed");
  expect(native).not.toHaveProperty("delivery");
  expect(paid).toMatchObject({
    quality: "final",
    delivery: "h3_1080",
    h3_confirmed: true,
    reuse_draft_audio: true,
    shots: draft.shots,
  });
  for (const run of runs.slice(0, 3))
    expect(run).not.toHaveProperty("_h3_authorization");
  expect(await calls("short_drama.h3_authorize")).toEqual([
    {
      episode_json: runs[3].overrides["pipeline.episode_json"],
      inputs: runs[3].inputs,
    },
  ]);
  expect(runs[3]._h3_authorization).toBe("single-use-test-value");
  expect(JSON.stringify(runs)).not.toContain("offline-test-value");
  await studio.locator(".co-project").click();
  const saved = page.waitForEvent("download");
  await click("导出工程");
  const exported = fs.readFileSync((await (await saved).path())!, "utf8");
  expect(exported).not.toMatch(
    /offline-test-value|single-use-test-value|h3_confirmed|_h3_authorization/,
  );
  expect(Object.keys(JSON.parse(exported).links).sort()).toEqual([
    "draft",
    "final",
    "h3_1080",
    "sr1080",
  ]);
});

test("Short Drama Studio executing director edits an existing shot, retakes once and reviews the new cut", async ({
  page,
}) => {
  test.setTimeout(60_000);
  const { studio } = await openShortDramaStudio(page, true, false, true, false, "legacy");
  const director = studio.getByRole("region", { name: "AI 执行导演" });
  const button = (name: string) =>
    director.getByRole("button", { name, exact: true });
  const toggle = button("AI 执行导演");
  if ((await toggle.getAttribute("aria-expanded")) === "false")
    await toggle.click();
  const wish = director.getByLabel("给执行导演的要求");
  await expect(button("编排分镜")).toBeDisabled();
  await expect(button("只审当前初剪")).toBeDisabled();
  await expect(director.getByRole("checkbox", {name:/AI 自动配乐/})).toBeChecked();

  await page.evaluate(async () => {
    // Two distinct, seekable silent takes. The real decoder must sample the
    // replacement output on the second pass, not reuse the original frames.
    const urls = await Promise.all(
      [true, false].map(async (overshoot) => {
        const canvas = document.createElement("canvas");
        canvas.width = 160;
        canvas.height = 96;
        const ctx = canvas.getContext("2d")!;
        const stream = canvas.captureStream(12);
        const chunks: Blob[] = [];
        const recorder = new MediaRecorder(stream, {
          mimeType: "video/webm;codecs=vp8",
        });
        recorder.ondataavailable = (event) => chunks.push(event.data);
        const done = new Promise<void>((resolve, reject) => {
          recorder.onstop = () => resolve();
          recorder.onerror = reject;
        });
        recorder.start();
        const start = performance.now();
        do {
          const progress = Math.min(1, (performance.now() - start) / 2000);
          ctx.fillStyle = "#253445";
          ctx.fillRect(0, 0, 160, 96);
          ctx.fillStyle = "#f8ce52";
          ctx.fillRect(100, 0, 3, 96);
          ctx.fillStyle = "#eb443c";
          ctx.fillRect(progress * (overshoot ? 128 : 72), 42, 20, 12);
          await new Promise((resolve) => setTimeout(resolve, 80));
        } while (performance.now() - start < 5300);
        recorder.stop();
        await done;
        stream.getTracks().forEach((track) => track.stop());
        return URL.createObjectURL(new Blob(chunks, { type: "video/webm" }));
      }),
    );

    const w = window as any;
    const previous = w.mygo.call;
    const previews = new Map<string, string>();
    const direction = {
      action: "A red cart rolls right and stops just left of the yellow line.",
      ambience: "Quiet room tone.",
      voices: [],
    };
    let reviews = 0;
    w.mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.OutputPreviewURL") {
        if (!previews.has(args[0]))
          previews.set(args[0], urls[Math.min(previews.size, 1)]);
        return previews.get(args[0]);
      }
      const req = args[0];
      if (
        method !== "ColabOneDesktop.Command" ||
        req.action !== "short_drama.create"
      )
        return previous(method, ...args);
      w.__calls.push(req);
      const { mode } = req.payload;
      if (mode === "direction") return JSON.stringify({ direction });
      if (mode === "director") {
        const input = JSON.parse(req.payload.input);
        const prior = input.current[0];
        if (input.wish.includes("只改配乐"))
          return JSON.stringify({
            reply: "仅调整配乐。",
            shots: [
              {
                source_id: prior.source_id,
                unchanged: true,
                music: { mood: "playful", intensity: 2 },
              },
            ],
          });
        return JSON.stringify({
          reply: prior ? "已把停车位置改到黄线左侧。" : "已编排小车入场。",
          shots: [
            {
              source_id: prior?.source_id,
              title: "小车入场",
              music: { mood: "suspense", intensity: 3, brief: "Muted strings" },
              kind: "shot",
              desc: prior
                ? "红色小车向右行驶，停在黄线左侧。"
                : "红色小车向右行驶。",
              seconds: 5,
              cast: [],
              lines: [],
              direction,
              criteria: "小车在黄线左侧停下。",
            },
          ],
        });
      }
      if (mode !== "review") throw new Error("Unexpected director request");
      reviews++;
      return JSON.stringify(
        reviews === 2
          ? {
              verdict: "pass",
              reason: "复审确认车辆停在线内。",
              frame: 3,
              issues: [],
              fix: "",
            }
          : {
              verdict: "retake",
              reason: "车身越过黄线。",
              frame: 3,
              issues: ["走位不对"],
              fix: "提前停车。",
            },
      );
    };
  });

  await wish.fill("编排一个五秒镜头，红色小车向右行驶。");
  await button("编排分镜").click();
  await expect(director).toContainText("已编排小车入场。");
  await wish.fill("保持五秒，改为停在黄线左侧。");
  await button("编排分镜").click();
  await expect(director).toContainText("已把停车位置改到黄线左侧。");
  const calls = () =>
    page.evaluate(() => {
      const history = (window as any).__calls;
      const byMode = (mode: string) =>
        history.filter(
          (r: any) =>
            r.action === "short_drama.create" && r.payload.mode === mode,
        );
      return {
        plans: byMode("director").map((r: any) => JSON.parse(r.payload.input)),
        fixes: byMode("direction")
          .map((r: any) => JSON.parse(r.payload.input))
          .filter((input: any) => input.review_fix),
        films: history
          .filter((r: any) => r.action === "comfyui.run")
          .map((r: any) =>
            JSON.parse(r.payload.overrides["pipeline.episode_json"]),
          ),
        checks: byMode("review").map((r: any) => {
          const input = JSON.parse(r.payload.input);
          const images: string[] = r.payload.images;
          return {
            times: input.times,
            wish: input.wish,
            criteria: input.criteria,
            count: images.length,
            jpeg: images.every((image) =>
              image.startsWith("data:image/jpeg;base64,"),
            ),
            unique: new Set(images).size,
            last: images.at(-1),
          };
        }),
      };
    });
  const planned = await calls();
  expect(planned.films).toHaveLength(0);
  expect(planned.plans).toHaveLength(2);
  expect(planned.plans[0].current).toEqual([]);
  expect(planned.plans[1].current[0].desc).toBe("红色小车向右行驶。");
  await expect(wish).toHaveValue("");
  const permission = director.getByRole("checkbox", {name:/自动重拍一轮/});
  await expect(permission).not.toBeChecked();
  await permission.check();
  await button("拍初剪并审片").click();
  await expect(director).toContainText("复审确认车辆停在线内。", {
    timeout: 20_000,
  });
  await expect(button("只审当前初剪")).toBeEnabled();
  const { films, checks, fixes } = await calls();
  expect(films.map((film: any) => film.quality)).toEqual(["draft", "draft"]);
  for (const [i, film] of films.entries()) {
    expect(film.score).toEqual({
      mode: "auto",
      cues: [
        { start: 1, mood: "suspense", intensity: 3, brief: "Muted strings" },
      ],
    });
    expect(film.shots).toHaveLength(1);
    expect(film.shots[0]).toMatchObject({
      shot_id: planned.plans[1].current[0].source_id,
      duration_seconds: 5,
      take: i + 1,
    });
  }
  expect(films[1].shots[0].seed).not.toBe(films[0].shots[0].seed);
  expect(checks).toHaveLength(2);
  expect(fixes).toHaveLength(1);
  expect(fixes[0]).toMatchObject({
    review_fix: "提前停车。",
    review_time: checks[0].times[2],
  });
  for (const check of checks) {
    expect(check.criteria).toBe("小车在黄线左侧停下。");
    expect(check.jpeg).toBe(true);
    expect(check.unique).toBeGreaterThan(1);
    expect(check.count).toBeGreaterThanOrEqual(3);
    expect(check.count).toBeLessThanOrEqual(9);
    expect(check.times).toHaveLength(check.count);
    expect(
      check.times.every(
        (t: number, i: number) =>
          t >= 0 && t < 5 && (!i || t > check.times[i - 1]),
      ),
    ).toBe(true);
  }
  expect(checks[0].last).not.toBe(checks[1].last);

  // A pending checkbox cannot give the review-only action permission to shoot.
  await permission.check();
  await wish.fill("只检查停车位置。");
  await button("只审当前初剪").click();
  await expect(director.locator("article")).toContainText("车身越过黄线。");
  await expect(button("只审当前初剪")).toBeEnabled();
  const inspected = await calls();
  expect(inspected.films).toHaveLength(2);
  expect(inspected.checks).toHaveLength(3);
  expect(inspected.checks[2].wish).toContain("只检查停车位置。");
  await director.getByRole("button", { name: /查看第 1 镜第/ }).click();
  await expect
    .poll(() =>
      studio
        .locator("video")
        .evaluate((video: HTMLVideoElement) => video.currentTime),
    )
    .toBeCloseTo(inspected.checks[2].times[2], 1);

  // An unchanged shot with new music may only hit the dry cache, even
  // when the next review suggests a retake and a previous opt-in remains.
  await toggle.click();
  await permission.check();
  await wish.fill("只改配乐，轻松俏皮。");
  await button("拍初剪并审片").click();
  await expect(director).toContainText("仅调整配乐。");
  await expect(button("只审当前初剪")).toBeEnabled({ timeout: 20_000 });
  const remixed = await calls();
  expect(remixed.films).toHaveLength(3);
  expect(remixed.films[2]).toEqual({
    ...films[1],
    score: {
      mode: "auto",
      remix_only: true,
      cues: [{ start: 1, mood: "playful", intensity: 2 }],
    },
  });
  expect(remixed.checks).toHaveLength(4);
  expect(remixed.checks[3].criteria).toEqual(remixed.checks[2].criteria);
});

test("Short Drama Studio executing director stops before shooting when a plan is in flight", async ({
  page,
}) => {
  const { studio } = await openShortDramaStudio(page);
  await page.evaluate(() => {
    const w = window as any;
    const previous = w.mygo.call;
    w.mygo.call = async (method: string, ...args: any[]) => {
      const req = args[0];
      if (
        method !== "ColabOneDesktop.Command" ||
        req.action !== "short_drama.create" ||
        req.payload.mode !== "director"
      )
        return previous(method, ...args);
      w.__calls.push(req);
      await new Promise<void>((resolve) => {
        w.__finishDirector = resolve;
      });
      return JSON.stringify({
        shots: [
          {
            desc: "雨落在空荡的站台上。",
            seconds: 5,
            kind: "shot",
            lines: [],
            cast: [],
            direction: {
              action: "Rain falls on an empty platform.",
              ambience: "Soft rain.",
              voices: [],
            },
          },
        ],
      });
    };
  });
  const director = studio.getByRole("region", { name: "AI 执行导演" });
  const toggle = director.getByRole("button", { name: "AI 执行导演" });
  if ((await toggle.getAttribute("aria-expanded")) === "false")
    await toggle.click();
  const input = director.getByLabel("给执行导演的要求");
  await input.fill("拍一段五秒的雨夜空镜。");
  await director.getByRole("button", { name: "拍初剪并审片" }).click();
  await expect
    .poll(() => page.evaluate(() => typeof (window as any).__finishDirector))
    .toBe("function");
  await toggle.click();
  await expect(input).toBeHidden();
  await director.getByRole("button", { name: "停止后续" }).click();
  await page.evaluate(() => (window as any).__finishDirector());
  await expect(
    director.getByRole("button", { name: "设置 AI 服务" }),
  ).toBeEnabled();
  expect(
    await page.evaluate(() =>
      (window as any).__calls.filter((r: any) => r.action === "comfyui.run"),
    ),
  ).toHaveLength(0);
});

test("Short Drama Studio shows all actors before opening a project and isolates each production", async ({
  page,
}) => {
  const { studio, card } = await openShortDramaStudio(page, false);
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  const recent = studio.locator(".co-project-card.is-recent");
  const cards = studio.locator(".co-library-person");
  const cast = (name: string) => cards.filter({ hasText: name });
  await page.evaluate(() => {
    const w = window as any,
      prev = w.mygo.call;
    w.__libraryNames = ["小南", "许冬"];
    w.mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.DramaLibrary") {
        return {
          linked: true,
          skipped: 0,
          roles: w.__libraryNames.map((name: string, i: number) => ({
            id: "cast_" + i,
            name,
            age: 21,
            notes: "造型",
            heightCm: 170,
            personality: "沉着冷静",
            photos: [{ id: "ref_" + i, label: "01-头部环绕/01-正面.png" }],
          })),
        };
      }
      if (method === "ColabOneDesktop.DramaLibraryPhoto") {
        if (w.__broken === args[0]) throw new Error("照片暂不可用");
        return "data:image/jpeg;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
      }
      return prev(method, ...args);
    };
  });
  await expect(studio.locator(".co-project-card")).toHaveCount(0);
  await click("角色库");
  await expect(cards).toHaveCount(2);
  await expect(studio.getByText("加入本剧")).toHaveCount(0);
  await click("添加角色");
  await studio.getByLabel("角色名", { exact: true }).fill("林春");
  await click("保存到角色库");
  await expect(cards).toHaveCount(3);
  await click("返回我的工程");
  await expect(studio.locator(".co-project-card")).toHaveCount(0);
  await click("关闭短剧片场");
  await card.click();
  await click("新建工程");
  await studio.locator(".co-project").click();
  await studio.getByLabel("片名", { exact: true }).fill("雨后车票");
  await click("完成");
  await click("从角色库选");
  await expect(cards).toHaveCount(3);
  await cast("小南").getByText("加入本剧").click();
  await expect(cast("小南").getByText("本剧已选")).toBeVisible();
  await expect(cards).toHaveCount(3);
  await click("完成选择");
  await studio.locator(".co-cover").click();
  await studio.getByLabel("性格和说话方式").fill("只用于雨后车票");
  await click("保存本剧角色");
  await click("关闭短剧片场");
  await card.click();
  await expect(recent).toContainText("雨后车票");
  await expect(studio.locator(".co-project")).toHaveCount(0);
  await click("新建工程");
  await page.evaluate(() => {
    (window as any).__libraryNames.push("晓寒");
  });
  await click("角色库");
  await expect(cards).toHaveCount(4);
  await expect(studio.getByText("本剧已选 0 人")).toBeVisible();
  await cast("小南").getByText("加入本剧").click();
  await click("完成选择");
  await expect(studio.locator(".co-cover")).toContainText("沉着冷静");
  await click("角色库");
  await cast("小南").getByText("移出本剧").click();
  await expect(cards).toHaveCount(4);
  await click("返回工程列表");
  await expect(studio.locator(".co-project-card")).toHaveCount(2);
  await studio
    .locator(".co-project-card")
    .filter({ hasText: "雨后车票" })
    .click();
  await expect(studio.locator(".co-cover")).toContainText("只用于雨后车票");
  await click("角色库");
  await expect(cards).toHaveCount(4);
  await expect(studio.getByText("本剧已选 1 人")).toBeVisible();
  await page.evaluate(() => {
    const w = window as any;
    w.__libraryNames.push("晓雪");
    w.__broken = "ref_3";
  });
  await click("刷新角色库");
  await cast("晓雪").getByText("加入本剧").click();
  await expect(studio.getByRole("alert")).toContainText("照片暂不可用");
  await expect(studio.getByText("本剧已选 1 人")).toBeVisible();
  await expect(cards).toHaveCount(5);
});

test("Short Drama Studio returns to the shelf, confirms each deletion and keeps shared actors", async ({
  page,
}) => {
  const { studio, card } = await openShortDramaStudio(page);
  const button = (name: string) =>
    studio.getByRole("button", { name, exact: true });
  const click = (name: string) => button(name).click();
  const projects = studio.locator(".co-project-card");
  const dialog = studio.getByRole("dialog");
  const settings = studio.locator(".co-project");
  const nameProject = async (title: string) => {
    await settings.click();
    await studio.getByLabel("片名", { exact: true }).fill(title);
    await click("返回工程列表");
  };
  await click("添加角色");
  await studio.getByLabel("角色名", { exact: true }).fill("顾岚");
  await studio.getByText("保存并加入本剧").click();
  await nameProject("片场试拍");
  await expect(projects).toHaveCount(1);
  await click("新建工程");
  await nameProject("正片");
  await projects.filter({ hasText: "正片" }).click();
  await click("剧本对白");
  await studio.getByLabel("整段剧情").fill("清晨，街口的灯刚刚熄灭。");
  await click("返回工程列表");
  await expect(projects).toHaveCount(2);
  await click("更多操作：《片场试拍》");
  const remove = button("删除工程《片场试拍》");
  await remove.click();
  await expect(dialog).toHaveAccessibleName("删除工程《片场试拍》？");
  await expect(button("取消")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(remove).toBeFocused();
  await remove.click();
  await click("取消");
  await expect(projects).toHaveCount(2);
  await remove.click();
  await click("确认删除");
  await expect(projects).toHaveCount(1);
  await expect(projects).toContainText("正片");
  await expect(projects).toContainText("上次打开");
  await click("关闭短剧片场");
  await card.click();
  await expect(projects).toHaveCount(1);
  await projects.click();
  await expect(studio.getByLabel("整段剧情")).toHaveValue(
    "清晨，街口的灯刚刚熄灭。",
  );
  await settings.click();
  await click("删除工程");
  await expect(dialog).toHaveAccessibleName("删除工程《正片》？");
  await click("确认删除");
  await expect(studio.getByText("开始第一部短剧")).toBeVisible();
  await click("关闭短剧片场");
  await card.click();
  await expect(studio.getByText("开始第一部短剧")).toBeVisible();
  await click("角色库");
  await expect(studio.locator(".co-library-person")).toContainText("顾岚");
});

test("Short Drama Studio retries an aborted inbox transaction and respects a later deletion", async ({
  page,
}) => {
  const { studio, card } = await openShortDramaStudio(page);
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  const projects = studio.locator(".co-project-card");
  const reopen = async () => {
    await click("关闭短剧片场");
    await expect(studio).toBeHidden();
    await card.click();
    await expect(studio.getByText("我的工程", { exact: true })).toBeVisible();
  };
  await click("返回工程列表");
  await expect(studio.getByText("已保存到本机")).toBeVisible();
  await click("关闭短剧片场");
  await expect(studio).toBeHidden();
  await page.evaluate(async () => {
    const w = window as any;
    const archive = {
      format: "colabone.short-drama.v1",
      plan: {
        id: "episode",
        title: "山间来信",
        format: "16:9",
        story: "天亮时，一封信落在了山顶。",
        style: "",
        roles: [
          { id: "a", name: "夏叶", intro: "", personality: "", photos: ["p"] },
        ],
        shots: [],
      },
      media: {
        p: "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
      },
    };
    const bytes = new TextEncoder().encode(JSON.stringify(archive));
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    const sha256 = Array.from(new Uint8Array(digest), (b) =>
      b.toString(16).padStart(2, "0"),
    ).join("");
    const file = { name: "来信.colabone.json", size: bytes.length, sha256 };
    const release = new Promise<void>((ok) => (w.__releaseInbox = ok));
    const original = w.mygo.call;
    w.__inboxReads = 0;
    w.mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.DramaInbox")
        return { files: [file], skipped: 0 };
      if (method === "ColabOneDesktop.DramaInboxChunk") {
        await release;
        w.__inboxReads++;
        const offset = args[1];
        return btoa(String.fromCharCode(...bytes.slice(offset, offset + 86)));
      }
      return original(method, ...args);
    };
    const put = IDBObjectStore.prototype.put;
    IDBObjectStore.prototype.put = function (...args) {
      const request = put.apply(this, args);
      if (this.name === "photos") {
        IDBObjectStore.prototype.put = put;
        this.transaction.abort();
      }
      return request;
    };
  });
  await card.click();
  await expect(studio.getByRole("status")).toContainText("正在导入本机工程");
  await page.evaluate(() => (window as any).__releaseInbox());
  await expect(studio.getByRole("alert")).toContainText("未能导入");
  await expect(projects).toHaveCount(1);
  await reopen();
  await expect(projects).toHaveCount(2);
  await expect(projects.first()).toContainText("山间来信");
  await expect(projects.first()).toContainText("上次打开");
  const reads = () => page.evaluate(() => (window as any).__inboxReads);
  const transferred = await reads();
  await reopen();
  await expect(projects).toHaveCount(2);
  await expect(projects.first().locator("img")).toBeVisible();
  await click("更多操作：《山间来信》");
  await click("删除工程《山间来信》");
  await click("确认删除");
  await expect(projects).toHaveCount(1);
  await reopen();
  await expect(projects).toHaveCount(1);
  await expect(projects).toHaveText(/未命名短剧/);
  expect(await reads()).toBe(transferred);
});

test("Short Drama Studio keeps the project on disk when a confirmed delete fails", async ({
  page,
}) => {
  const { studio, card } = await openShortDramaStudio(page);
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  await click("返回工程列表");
  await expect(studio.getByText("已保存到本机")).toBeVisible();
  await page.evaluate(() => {
    const put = IDBObjectStore.prototype.put;
    IDBObjectStore.prototype.put = function (...args) {
      const request = put.apply(this, args);
      if (this.name === "desk" && args[0]?.projects?.length === 0) {
        IDBObjectStore.prototype.put = put;
        this.transaction.abort();
      }
      return request;
    };
  });
  await click("更多操作：《未命名短剧》");
  await click("删除工程《未命名短剧》");
  await click("确认删除");
  await expect(studio.getByRole("dialog").getByRole("alert")).toContainText(
    "工程已保留",
  );
  await click("取消");
  await click("关闭短剧片场");
  await card.click();
  await expect(studio.locator(".co-project-card")).toHaveCount(1);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() =>
      studio.locator(".co-project-item").evaluate((el) => {
        const button = el.querySelector(".co-project-more")!;
        const cover = el.querySelector(".co-project-cover")!;
        return (
          button.getBoundingClientRect().top >=
          cover.getBoundingClientRect().bottom
        );
      }),
    )
    .toBe(true);
  await click("更多操作：《未命名短剧》");
  await click("删除工程《未命名短剧》");
  await click("确认删除");
  await expect(studio.getByText("开始第一部短剧")).toBeVisible();
});

test("Short Drama Studio confirms character library deletions, preserves project casts and recovers from failed saves", async ({
  page,
}) => {
  const { studio, card } = await openShortDramaStudio(page);
  const button = (name: string) =>
    studio.getByRole("button", { name, exact: true });
  const click = (name: string) => button(name).click();
  const cards = studio.locator(".co-library-person");
  const cast = (name: string) => cards.filter({ hasText: name });
  const dialog = studio.getByRole("dialog");
  const png = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
    "base64",
  );
  await page.evaluate(() => {
    const w = window as any,
      prev = w.mygo.call;
    const tiny =
      "data:image/jpeg;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
    w.__linkedRoles = [
      {
        id: "cast_linked",
        name: "外部角色",
        age: 24,
        notes: "定妆库角色",
        heightCm: 170,
        personality: "沉稳",
        canDelete: true,
        photos: [{ id: "ref_linked", label: "01-头部环绕/01-正面.png" }],
      },
      {
        id: "cast_root_only",
        name: "单人根目录",
        age: 25,
        notes: "根目录角色",
        heightCm: 168,
        personality: "安静",
        canDelete: false,
        photos: [{ id: "ref_root", label: "01-头部环绕/01-正面.png" }],
      },
    ];
    w.__animeItems = [
      {
        id: "anime-sakura",
        kind: "character",
        name: "苏晚樱",
        thumbnail_data_url: tiny,
        views: [
          {
            filename: "front.png",
            sha256: "a".repeat(64),
            data_url: tiny,
          },
        ],
      },
    ];
    w.__deletedLinked = [];
    w.__deletedAnime = [];
    w.mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.DramaLibrary") {
        return {
          linked: true,
          skipped: 0,
          roles: w.__linkedRoles,
        };
      }
      if (method === "ColabOneDesktop.DeleteDramaLibraryRole") {
        w.__deletedLinked.push(args[0]);
        w.__linkedRoles = w.__linkedRoles.filter((r: any) => r.id !== args[0]);
        return {
          linked: true,
          skipped: 0,
          roles: w.__linkedRoles,
        };
      }
      if (method === "ColabOneDesktop.DramaLibraryPhoto") {
        return tiny;
      }
      if (method === "ColabOneDesktop.Command") {
        const req = args[0] || {};
        if (req.action === "anime.cast.list") {
          return JSON.stringify({ items: w.__animeItems });
        }
        if (req.action === "anime.cast.delete") {
          w.__deletedAnime.push(req.payload?.id);
          w.__animeItems = w.__animeItems.filter(
            (r: any) => r.id !== req.payload?.id,
          );
          return JSON.stringify({ deleted: true, id: req.payload?.id });
        }
      }
      return prev(method, ...args);
    };
  });
  await click("添加角色");
  await studio.getByLabel("角色名", { exact: true }).fill("顾岚");
  const choose = page.waitForEvent("filechooser");
  await studio.getByText("上传角色照片").click();
  await (await choose).setFiles({
    name: "portrait.png",
    mimeType: "image/png",
    buffer: png,
  });
  await expect(studio.getByText("参考图 · 1 张")).toBeVisible();
  await studio.getByText("保存并加入本剧").click();
  await click("返回工程列表");
  await click("角色库");
  for (const name of ["林春", "沈月", "周舟"]) {
    await click("添加角色");
    await studio.getByLabel("角色名", { exact: true }).fill(name);
    await click("保存到角色库");
  }
  await expect(cards).toHaveCount(7);
  await expect(cast("外部角色").locator(".co-card-more")).toHaveCount(1);
  await expect(
    cast("外部角色").getByRole("button", { name: "查看定妆" }),
  ).toBeVisible();
  await expect(cast("单人根目录").locator(".co-card-more")).toHaveCount(1);
  await expect(cast("苏晚樱").locator(".co-card-more")).toHaveCount(1);
  await expect(
    cast("苏晚樱").getByRole("button", { name: "查看定妆" }),
  ).toBeVisible();
  const deleteRole = async (name: string) => {
    await click("更多操作：" + name);
    await click("删除角色「" + name + "」");
  };
  await click("更多操作：林春");
  const removeBtn = button("删除角色「林春」");
  await removeBtn.click();
  await expect(dialog).toHaveAccessibleName("删除角色「林春」？");
  await expect(button("取消")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(removeBtn).toBeFocused();
  await removeBtn.click();
  await click("取消");
  await expect(cards).toHaveCount(7);
  await removeBtn.click();
  await click("确认删除");
  await expect(cards).toHaveCount(6);
  await expect(cast("林春")).toHaveCount(0);
  await studio.getByLabel("查看沈月的全部定妆照").click();
  await click("从角色库删除");
  await expect(dialog).toHaveAccessibleName("删除角色「沈月」？");
  await click("确认删除");
  await expect(cards).toHaveCount(5);
  await expect(cast("沈月")).toHaveCount(0);
  await cast("周舟").getByRole("button", { name: "编辑库中角色" }).click();
  await click("删除角色");
  await expect(dialog).toHaveAccessibleName("删除角色「周舟」？");
  await click("确认删除");
  await expect(cards).toHaveCount(4);
  await expect(cast("周舟")).toHaveCount(0);

  // Default delete on linked & anime roles removes them from Short Drama Studio without deleting sources.
  await deleteRole("外部角色");
  await expect(dialog).toHaveAccessibleName("删除角色「外部角色」？");
  const deleteDiskBox = dialog.getByRole("checkbox", {
    name: "同时永久删除磁盘上该角色的定妆库文件夹",
  });
  await expect(deleteDiskBox).not.toBeChecked();
  await click("确认删除");
  await expect(cast("外部角色")).toHaveCount(0);
  expect(await page.evaluate(() => (window as any).__deletedLinked)).toEqual([]);

  await deleteRole("苏晚樱");
  await expect(dialog).toHaveAccessibleName("删除角色「苏晚樱」？");
  const deleteAnimeBox = dialog.getByRole("checkbox", {
    name: "同时从漫剧工坊永久删除该角色",
  });
  await expect(deleteAnimeBox).not.toBeChecked();
  await click("确认删除");
  await expect(cast("苏晚樱")).toHaveCount(0);
  expect(await page.evaluate(() => (window as any).__deletedAnime)).toEqual([]);

  // Single-actor root role can still be removed from Short Drama Studio, without offering disk deletion.
  await deleteRole("单人根目录");
  await expect(dialog).toHaveAccessibleName("删除角色「单人根目录」？");
  await expect(dialog.getByRole("checkbox")).toHaveCount(0);
  await click("确认删除");
  await expect(cast("单人根目录")).toHaveCount(0);

  // Removed external roles remain hidden after reopen and can be restored from Manage Sources.
  await click("关闭短剧片场");
  await card.click();
  await click("角色库");
  await expect(cast("外部角色")).toHaveCount(0);
  await expect(cast("苏晚樱")).toHaveCount(0);
  await expect(cast("单人根目录")).toHaveCount(0);
  await button("管理角色来源").click();
  await click("恢复已移除角色（3）");
  await expect(cast("外部角色")).toHaveCount(1);
  await expect(cast("苏晚樱")).toHaveCount(1);
  await expect(cast("单人根目录")).toHaveCount(1);

  // Checking the permanent-delete checkbox removes the underlying source in 定妆库 / 漫剧工坊 too.
  await deleteRole("外部角色");
  await deleteDiskBox.check();
  await expect(dialog).toContainText("无法恢复");
  await click("确认删除");
  await expect(cast("外部角色")).toHaveCount(0);
  expect(await page.evaluate(() => (window as any).__deletedLinked)).toEqual([
    "cast_linked",
  ]);

  await deleteRole("苏晚樱");
  await deleteAnimeBox.check();
  await expect(dialog).toContainText("无法恢复");
  await click("确认删除");
  await expect(cast("苏晚樱")).toHaveCount(0);
  expect(await page.evaluate(() => (window as any).__deletedAnime)).toEqual([
    "anime-sakura",
  ]);

  await page.evaluate(() => {
    const put = IDBObjectStore.prototype.put;
    IDBObjectStore.prototype.put = function (...args) {
      const request = put.apply(this, args);
      if (this.name === "desk" && args[0]?.library?.length === 0) {
        IDBObjectStore.prototype.put = put;
        this.transaction.abort();
      }
      return request;
    };
  });
  await deleteRole("顾岚");
  await click("确认删除");
  await expect(dialog.getByRole("alert")).toContainText("角色已保留");
  await click("取消");
  await expect(cast("顾岚")).toHaveCount(1);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() => studio.evaluate((el) => el.scrollWidth - el.clientWidth))
    .toBeLessThanOrEqual(1);
  await expect
    .poll(() =>
      cast("顾岚").evaluate((el) => {
        const more = el.querySelector(".co-card-more")!;
        const photo = el.querySelector(".co-photo")!;
        return (
          more.getBoundingClientRect().top >= photo.getBoundingClientRect().bottom
        );
      }),
    )
    .toBe(true);
  await page.setViewportSize({ width: 1280, height: 850 });
  await click("返回我的工程");
  await studio.locator(".co-project-card.is-recent").click();
  await click("角色库");
  await expect(cast("顾岚").getByText("本剧已选")).toBeVisible();
  await expect(cast("顾岚").getByRole("button", { name: "移出本剧" })).toBeVisible();
  await deleteRole("顾岚");
  await expect(dialog).toHaveAccessibleName("删除角色「顾岚」？");
  await click("确认删除");
  await expect(cast("顾岚")).toHaveCount(0);
  await click("完成选择");
  await expect(studio.locator(".co-actor")).toContainText("顾岚");
  await expect(studio.locator(".co-actor .co-cover img")).toBeVisible();
  await click("关闭短剧片场");
  await card.click();
  await click("角色库");
  await expect(cast("顾岚")).toHaveCount(0);
  await expect(cast("外部角色")).toHaveCount(0);
  await expect(cast("苏晚樱")).toHaveCount(0);
  await expect(cast("单人根目录")).toHaveCount(1);
  await click("返回我的工程");
  await studio.locator(".co-project-card.is-recent").click();
  await expect(studio.locator(".co-actor")).toContainText("顾岚");
  await expect(studio.locator(".co-actor .co-cover img")).toBeVisible();
});

test("Short Drama Studio starts with a project, arranges a pasted story, adds a line in one click and submits only approved shots", async ({
  page,
}) => {
  const { studio, card } = await openShortDramaStudio(page, true, false, true, false, "legacy");
  for (const name of ["林安", "何夏", "周明"]) {
    await studio.getByRole("button", { name: "添加角色", exact: true }).click();
    await studio.getByLabel("角色名", { exact: true }).fill(name);
    await studio.getByLabel("性格和说话方式").fill("冷静克制");
    if (name === "林安") {
      const chooser = page.waitForEvent("filechooser");
      await studio.getByText("上传角色照片").click();
      const buffer = Buffer.from(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
        "base64",
      );
      await (
        await chooser
      ).setFiles(
        ["a", "b"].map((n) => ({
          name: n + ".png",
          mimeType: "image/png",
          buffer,
        })),
      );
      await expect(studio.getByText("参考图 · 2 张")).toBeVisible();
    }
    await studio.getByText("保存并加入本剧").click();
  }
  await studio
    .getByRole("button", { name: "试镜", exact: true })
    .first()
    .click();
  await studio.getByText("拍一条试镜").click();
  await expect(studio.getByText("林安试镜").first()).toBeVisible();
  await studio.getByText("返回创作").click();
  await studio.getByText("下一步，写剧本").click();
  const text = studio.getByLabel("整段剧情");
  await text.fill("林安和何夏在车站重逢，周明走过来。");
  await text.dispatchEvent("paste");
  await expect(studio.getByLabel("输入台词")).toHaveCount(2);
  const lineup = studio.locator(".co-still .co-ensemble-member");
  await expect(lineup).toHaveCount(3);
  await expect(lineup.first().getByAltText("林安")).toBeVisible();
  await expect(lineup.last()).toHaveText("周明");
  await expect(studio.locator(".co-thumb .co-ensemble-member")).toHaveCount(3);
  await studio.getByLabel("试演这一镜", { exact: true }).click();
  await expect(
    studio.locator(".co-drama-monitor .co-ensemble-member"),
  ).toHaveCount(3);
  await studio.getByRole("button", { name: "返回创作", exact: true }).click();
  await studio.getByRole("button", { name: "给周明加一句台词" }).click();
  await expect(studio.getByText("已添加")).toBeVisible();
  await expect(studio.getByLabel("输入台词").last()).toBeFocused();
  await page.keyboard.insertText("好久不见。");
  await studio.getByText(/场景衔接 · 首尾帧/).click();
  const chooseEnd = page.waitForEvent("filechooser");
  await studio.getByRole("button", { name: "上传尾帧" }).click();
  await (
    await chooseEnd
  ).setFiles({
    name: "ending.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
      "base64",
    ),
  });
  await studio.getByRole("button", { name: "角色不出镜" }).click();
  await expect(lineup).toHaveCount(0);
  await expect(studio.getByText("保留画外音，不带入角色照片。")).toBeVisible();
  await expect(studio.getByLabel("输入台词").last()).toHaveValue("好久不见。");
  await studio.getByLabel("在第 1 镜第 1 句后插入").click();
  await studio.getByRole("button", { name: "空镜过场" }).click();
  await studio.getByLabel("本镜画面").fill("清晨的铁轨。");
  await expect(studio.getByText(/3 镜 · 3 句对白/)).toBeVisible();
  await studio.getByText("连看前后").click();
  await expect(studio.getByText("参考图预演")).toBeVisible();
  await studio.getByRole("button", { name: "返回创作", exact: true }).click();
  await studio.getByRole("button", { name: "删除本镜" }).click();
  await expect(studio.getByLabel("输入台词")).toHaveCount(3);
  await studio.getByLabel("在第 1 镜第 1 句后插入").click();
  await studio.getByRole("button", { name: "时间字幕" }).click();
  await studio.getByLabel("时间字幕", { exact: true }).fill("一年后");
  await studio.getByRole("button", { name: "关闭短剧片场" }).click();
  await card.click();
  await studio.locator(".co-project-card.is-recent").click();
  await expect(studio.getByLabel("时间字幕", { exact: true })).toHaveValue(
    "一年后",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() => studio.evaluate((el) => el.scrollWidth - el.clientWidth))
    .toBeLessThanOrEqual(1);
  await expect
    .poll(() =>
      studio
        .getByRole("button", { name: "生成初剪" })
        .evaluate((el) => el.clientHeight),
    )
    .toBeLessThan(55);
  await page.setViewportSize({ width: 1280, height: 850 });
  await studio.getByRole("button", { name: "生成初剪" }).click();
  await studio.getByRole("button", { name: /第 1 镜 重逢/ }).click();
  await studio.getByRole("button", { name: "重拍本镜" }).click();
  await expect(studio.locator(".co-versionbox .co-version")).toHaveCount(2);
  await approveShortDramaDraft(studio);
  await studio.getByText(/确认初剪，制作正式版/).click();
  await expect(studio.getByText("已加入拍摄队列")).toBeVisible();
  await expect(studio.getByRole("button", { name: "拍摄中" })).toBeDisabled();
  await studio.getByRole("button", { name: "关闭短剧片场" }).click();
  await card.click();
  await studio.locator(".co-project-card.is-recent").click();
  await expect(studio.getByText("已加入拍摄队列")).toBeVisible();
  await studio.getByRole("button", { name: "返回工程列表" }).click();
  await studio.getByRole("button", { name: /更多操作/ }).click();
  await studio.getByRole("button", { name: /删除工程/ }).click();
  await expect(studio.getByRole("dialog")).toContainText("任务仍会继续");
  await studio.getByRole("button", { name: "取消", exact: true }).click();
  await studio.locator(".co-project-card.is-recent").click();
  await expect(studio.getByText("已加入拍摄队列")).toBeVisible();
  const [audition, ...runs] = await page.evaluate(() =>
    (window as any).__calls
      .filter((r: any) => r.action === "comfyui.run")
      .map((r: any) =>
        JSON.parse(r.payload.overrides["pipeline.episode_json"]),
      ),
  );
  expect(audition.score).toEqual({mode:"off"});
  for (const cut of runs) expect(cut.score.mode).toBe("auto");
  expect(audition.shots).toHaveLength(1);
  expect(audition.shots[0].cast_image_names).toEqual(["林安", "林安"]);
  expect(runs.map((r: any) => r.quality)).toEqual(["draft", "draft", "final"]);
  expect(runs[0].shots.map((r: any) => r.kind)).toEqual([
    "shot",
    "card",
    "shot",
  ]);
  expect(runs[0].shots[1].start_keyframe).toMatch(/^input:/);
  expect(runs[0].shots[0].offscreen).toBe(true);
  expect(runs[0].shots[0].cast_images).toEqual([]);
  expect(runs[0].shots[0].end_keyframe).toBeUndefined();
  expect(runs[0].shots[2].end_keyframe).toMatch(/^input:/);
  expect(runs[0].shots[2].dialogues[1].text_primary).toBe("好久不见。");
  expect(runs[1].shots.slice(1)).toEqual(runs[0].shots.slice(1));
  expect(runs[1].shots[0].take).toBe(2);
  expect(runs[2].shots).toEqual(runs[1].shots);
  expect(JSON.stringify(runs)).not.toContain("base64");
});

test("Short Drama Studio checks contact before accepting a handoff take", async ({
  page,
}) => {
  const { studio } = await openShortDramaStudio(page);
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  for (const name of ["何鸣", "周佳"]) {
    await click("添加角色");
    await studio.getByLabel("角色名", { exact: true }).fill(name);
    await addShortDramaPortrait(studio);
    await click("保存并加入本剧");
  }
  await click("剧本对白");
  await studio
    .getByLabel("整段剧情")
    .fill("内景 · 车站 · 夜\n何鸣把票递给周佳，周佳接过车票。\n何鸣：拿好了。");
  await click("按原文分镜");
  await approveShortDramaBoards(studio);
  await click("生成初剪");
  const panel = studio.getByRole("group", { name: "手部复核" });
  const hand = panel.getByRole("checkbox", { name: "已核对第 1 镜手部" });
  const approval = studio.getByRole("checkbox", { name: /我已审看这版初剪/ });
  const final = studio.getByRole("button", { name: /确认初剪，制作正式版/ });
  await expect(panel).toContainText("道具交接");
  await panel.getByRole("button", { name: "回看第 1 镜" }).click();
  await studio
    .locator(".co-take-review")
    .getByText("选用", { exact: true })
    .click();
  await expect(approval).toBeDisabled();
  await expect(final).toBeDisabled();
  await hand.check();
  await approval.check();
  await expect(final).toBeEnabled();
  await hand.uncheck();
  await expect(approval).not.toBeChecked();
  await expect(final).toBeDisabled();
  await hand.check();
  await click("道具穿帮");
  await expect(hand).not.toBeChecked();
  await expect(hand).toBeDisabled();
  await click("重拍标记的 1 镜");
  await expect(hand).toBeEnabled();
  await expect(hand).not.toBeChecked();
  await expect(approval).toBeDisabled();
});

test("Short Drama Studio preserves action blocking through the shot log, retake and previous-take comparison", async ({
  page,
}) => {
  const { studio } = await openShortDramaStudio(page);
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  for (const n of ["何鸣", "周佳"]) {
    await click("添加角色");
    await studio.getByLabel("角色名", { exact: true }).fill(n);
    await addShortDramaPortrait(studio);
    await click("保存并加入本剧");
  }
  await click("剧本对白");
  await studio
    .getByLabel("整段剧情")
    .fill("内景 · 车站 · 夜\n何鸣向周佳示警。\n何鸣：趴下！");
  await click("按原文分镜");
  await click("调整本镜");
  await studio.locator(".co-beats summary").click();
  await click("紧急避险");
  await expect(studio.getByText("喊话和闪避重叠")).toBeVisible();
  await chooseAntOption(page, antSelect(studio, "示警者"), "何鸣");
  await chooseAntOption(page, antSelect(studio, "避险者"), "周佳");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() => studio.evaluate((el) => el.scrollWidth - el.clientWidth))
    .toBeLessThanOrEqual(1);
  await page.setViewportSize({ width: 1280, height: 850 });
  await click("完成调整");
  await click("场记单");
  await studio.getByText(/补全 H3 指令/).click();
  await expect(studio.getByText("指令就绪", { exact: true })).toBeVisible();
  await click("编辑分镜");
  await approveShortDramaBoards(studio);
  await click("生成初剪");
  await click("动作太慢");
  await click("走位不对");
  await expect(studio.getByText(/确认初剪，制作正式版/)).toHaveCount(0);
  await expect(
    studio.getByRole("checkbox", { name: /我已审看这版初剪/ }),
  ).toBeDisabled();
  await click("重拍标记的 1 镜");
  await click("对比上一条");
  await expect(studio.getByText("正在看第 1 条")).toBeVisible();
  await expect(studio.getByRole("group", { name: "审片标记" })).toHaveCount(0);
  await click("回到当前条");
  await expect(
    studio.getByRole("button", { name: "动作太慢", exact: true }),
  ).toHaveAttribute("aria-pressed", "false");
  const shots = await page.evaluate(() =>
    (window as any).__calls
      .filter((c: any) => c.action === "comfyui.run")
      .map(
        (c: any) =>
          JSON.parse(c.payload.overrides["pipeline.episode_json"]).shots[0],
      ),
  );
  expect(shots).toHaveLength(2);
  expect(shots[1].take).toBe(2);
  expect(shots[1].seed).not.toBe(shots[0].seed);
  expect(shots[1].dialogues).toEqual(shots[0].dialogues);
  expect(shots[1].visual_prompt).toMatch(
    /performer 1.*performer 2.*taking cover/i,
  );
  expect(shots[1].visual_prompt).toContain("0.6 seconds");
});

test("Short Drama Studio loops the last shot when a seek clears the ended flag", async ({
  page,
}) => {
  const { studio } = await openShortDramaStudio(page);
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  await page.route("**/media/drama/outputs/*", (route) =>
    route.fulfill({ status: 204 }),
  );
  await page.evaluate(() => {
    const w = window as any;
    const previous = w.mygo.call;
    w.mygo.call = async (method: string, ...args: any[]) =>
      method === "ColabOneDesktop.OutputPreviewURL"
        ? location.origin + "/media/drama/outputs/" + args[0]
        : previous(method, ...args);
  });
  await click("剧本对白");
  await studio.getByLabel("整段剧情").fill("候车室里空无一人。");
  await click("按原文分镜");
  await approveShortDramaBoards(studio);
  await click("生成初剪");
  const video = studio.locator("video");
  await video.evaluate((v) => {
    let time = 0;
    Object.defineProperties(v, {
      readyState: { value: 4 },
      ended: { get: () => time >= 4.999 },
      currentTime: {
        get: () => time,
        set: (t: number) => { time = t; },
      },
      play: { value: async () => { v.dataset.plays = String(Number(v.dataset.plays || 0) + 1); } },
    });
  });
  await click("单镜循环");
  await expect(video).toHaveAttribute("data-plays", "1");
  for (const [i, time] of [5, 4.999].entries()) {
    const start = await video.evaluate((v: HTMLVideoElement, t) => {
      v.currentTime = t;
      v.dispatchEvent(new Event("timeupdate"));
      return v.currentTime;
    }, time);
    expect(start).toBe(0);
    await expect(video).toHaveAttribute("data-plays", String(i + 2));
  }
});

test("Short Drama Studio starts from frames alone and keeps both endpoints through inference, restore and shooting", async ({
  page,
}) => {
  const { studio, card } = await openShortDramaStudio(page);
  await studio.getByRole("button", { name: "先写剧情或传首尾帧" }).click();
  const photos = await page.evaluate(() =>
    ["#315a6f", "#dd9b47"].map((color) => {
      const canvas = document.createElement("canvas");
      canvas.width = 180;
      canvas.height = 320;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = color;
      ctx.fillRect(0, 0, 180, 320);
      return canvas.toDataURL().split(",")[1];
    }),
  );
  const chooser = page.waitForEvent("filechooser");
  await studio.getByRole("button", { name: "上传首帧" }).click();
  await (
    await chooser
  ).setFiles(
    photos.map((data, i) => ({
      name: i + ".png",
      mimeType: "image/png",
      buffer: Buffer.from(data, "base64"),
    })),
  );
  const first = studio.getByAltText("首帧", { exact: true });
  const last = studio.getByAltText("尾帧", { exact: true });
  await expect(first).toBeVisible();
  await expect(last).toBeVisible();
  const start = await first.getAttribute("src"),
    end = await last.getAttribute("src");
  expect(start).not.toEqual(end);
  expect(
    await page.evaluate(() =>
      (window as any).__calls.filter(
        (r: any) => r.action === "short_drama.create",
      ),
    ),
  ).toHaveLength(0);
  await studio.getByLabel("交换首尾帧").click();
  await expect(first).toHaveAttribute("src", end!);
  await studio.getByLabel("撤销上次修改").click();
  await expect(first).toHaveAttribute("src", start!);
  await studio.getByRole("button", { name: "AI 推演剧情" }).click();
  await expect(studio.getByLabel("本镜画面")).toHaveValue(/风吹起落叶/);
  const inference = await page.evaluate(
    () =>
      (window as any).__calls.find(
        (r: any) => r.action === "short_drama.create",
      ).payload,
  );
  expect(inference.frames).toEqual({ first: start, last: end });
  expect(JSON.parse(inference.input).cast).toEqual([]);
  await studio.getByLabel("本镜画面").fill("街灯一盏盏亮起来。");
  await studio.getByLabel("关闭短剧片场").click();
  await card.click();
  await studio.locator(".co-project-card.is-recent").click();
  await expect(last).toHaveAttribute("src", end!);
  await expect(studio.getByLabel("本镜画面")).toHaveValue("街灯一盏盏亮起来。");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() => studio.evaluate((el) => el.scrollWidth - el.clientWidth))
    .toBeLessThanOrEqual(1);
  await page.setViewportSize({ width: 1280, height: 850 });
  await studio.getByRole("button", { name: "加一镜", exact: true }).click();
  await studio.getByText(/场景衔接 · 首尾帧/).click();
  await studio.getByText("使用上镜指定的尾图").click();
  await expect(first).toHaveAttribute("src", end!);
  await approveShortDramaBoards(studio);
  await studio.getByRole("button", { name: "生成初剪" }).click();
  await expect(studio.getByText(/确认初剪，制作正式版/)).toBeVisible();
  const episode = await page.evaluate(() =>
    JSON.parse(
      (window as any).__calls.find((r: any) => r.action === "comfyui.run")
        .payload.overrides["pipeline.episode_json"],
    ),
  );
  expect(episode.shots[0].cast_images).toEqual([]);
  expect(episode.shots[0].start_keyframe).toBe("input:pipeline.drama_media_0");
  expect(episode.shots[0].end_keyframe).toBe("input:pipeline.drama_media_1");
  expect(episode.shots[1].start_keyframe).toEqual(
    episode.shots[0].end_keyframe,
  );
  expect(episode.shots[1].end_keyframe).toBeUndefined();
  expect(JSON.stringify(episode)).not.toContain("base64");
});

test("Short Drama Studio uses costumes for identity only and keeps the approved voices", async ({
  page,
}, testInfo) => {
  const { studio, card } = await openShortDramaStudio(page, true, false, false, false, "legacy");
  await page.evaluate(() =>
    (window as any).__state.runtime.capabilities.push(
      "comfyui_short_drama_audio_guide",
      "comfyui_short_drama_views",
    ),
  );
  const root = testInfo.outputPath("library");
  const png = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
    "base64",
  );
  for (const name of ["小米", "小安"]) {
    fs.mkdirSync(root + "/" + name + "/造型", { recursive: true });
    fs.writeFileSync(
      root + "/" + name + "/profile.json",
      JSON.stringify({ name, notes: "侦探", cover: "造型/选定肖像.png" }),
    );
    for (const n of ["选定肖像", "全身造型", "侧面"])
      fs.writeFileSync(root + "/" + name + "/造型/" + n + ".png", png);
  }
  const choose = page.waitForEvent("filechooser");
  await studio.getByRole("button", { name: "导入定妆文件夹" }).click();
  await (await choose).setFiles(root);
  await expect(studio.getByText("3 张参考图")).toHaveCount(2);
  await studio.getByText("下一步，写剧本").click();
  await studio.getByLabel("整段剧情").fill("小米：你迟到了！\n\n小安：是吗？");
  await studio.getByText("按原文分镜").click();
  await expect(studio.getByLabel("首尾帧", { exact: true })).toBeHidden();
  await expect(studio.getByLabel("输入台词").first()).toHaveValue("你迟到了！");
  await studio.getByLabel("关闭短剧片场").click();
  await card.click();
  await studio.locator(".co-project-card.is-recent").click();
  await studio.getByRole("button", { name: "生成初剪" }).click();
  await expect(
    studio.getByRole("checkbox", { name: /沿用初剪原声/ }),
  ).toBeChecked();
  await approveShortDramaDraft(studio);
  await studio.getByText(/确认初剪，制作正式版/).click();
  await expect(studio.getByText("已加入拍摄队列")).toBeVisible();
  const calls = await page.evaluate(() =>
    (window as any).__calls
      .filter((x: any) => x.action === "comfyui.run")
      .map((x: any) =>
        JSON.parse(x.payload.overrides["pipeline.episode_json"]),
      ),
  );
  for (const shot of calls[0].shots) {
    // The neutral side view is the only still without a posed costume label.
    expect(shot.cast_images).toHaveLength(1);
    expect(shot.cast_image_names).toHaveLength(1);
    expect(shot.start_keyframe).toBeFalsy();
    expect(shot.end_keyframe).toBeUndefined();
    expect(shot.scene_image).toBeUndefined();
  }
  expect(calls[0].reuse_draft_audio).toBeUndefined();
  expect(calls[1].reuse_draft_audio).toBe(true);
  expect(calls[1].shots).toEqual(calls[0].shots);
});

test("Short Drama Studio previews a new costume for an existing actor and can undo the update", async ({
  page,
}, testInfo) => {
  const { studio, card } = await openShortDramaStudio(page, true, false, false, false, "legacy");
  const root = testInfo.outputPath("wardrobe");
  fs.mkdirSync(root, { recursive: true });
  const png = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
    "base64",
  );
  function wardrobe(intro: string) {
    fs.writeFileSync(
      root + "/profile.json",
      JSON.stringify({ name: "小米", notes: intro }),
    );
  }
  const enter = async () => {
    const choose = page.waitForEvent("filechooser");
    await studio.getByRole("button", { name: "导入定妆文件夹" }).click();
    await (await choose).setFiles(root);
  };
  wardrobe("穿白衣");
  fs.writeFileSync(root + "/肖像.png", png);
  await enter();
  await expect(studio.getByText("1 张参考图")).toBeVisible();
  await studio.getByText("下一步，写剧本").click();
  await studio.getByLabel("整段剧情").fill("小米：我在等你。");
  await studio.getByText("按原文分镜").click();
  await studio.getByRole("button", { name: "选角定妆", exact: true }).click();
  wardrobe("穿蓝衣");
  fs.writeFileSync(root + "/侧脸.png", png);
  await enter();
  await expect(studio.getByAltText("小米新定妆")).toBeVisible();
  await studio.getByRole("button", { name: "取消导入" }).click();
  await expect(studio.getByText("1 张参考图")).toBeVisible();
  await enter();
  const syncLibrary = studio.getByRole("checkbox", {
    name: "同时更新本机角色库的定妆",
  });
  await expect(syncLibrary).not.toBeChecked();
  await syncLibrary.check();
  await studio.getByRole("checkbox", { name: /小传与妆造/ }).uncheck();
  await expect(
    studio.getByRole("region", { name: "更新定妆" }).getByText("穿白衣"),
  ).toBeVisible();
  await studio.getByText("使用新定妆").click();
  await expect(studio.getByText("2 张参考图")).toBeVisible();
  await studio.getByLabel("撤销上次修改").click();
  await expect(studio.getByText("1 张参考图")).toBeVisible();
  await studio.getByRole("button", { name: "角色库", exact: true }).click();
  await studio
    .getByRole("region", { name: "角色库" })
    .getByLabel("查看小米的全部定妆照")
    .click();
  await expect(studio.locator(".co-gallery-thumb")).toHaveCount(1);
  await studio.getByText("完成选择", { exact: true }).click();
  await enter();
  await studio.getByText("使用新定妆").click();
  await expect(studio.getByText("穿蓝衣")).toBeVisible();
  await enter();
  await expect(studio.getByText("本剧已在使用这些定妆照")).toBeVisible();
  // Reuse the actor in another production, then opt into its new photos here.
  await studio.locator(".co-project").click();
  await studio.getByText("新建空白短剧").click();
  await studio.getByRole("button", { name: "角色库", exact: true }).click();
  await studio.getByText("加入本剧", { exact: true }).click();
  await studio.getByText("返回创作", { exact: true }).click();
  wardrobe("穿灰衣");
  fs.writeFileSync(root + "/背面.png", png);
  await enter();
  await syncLibrary.check();
  await studio.getByText("使用新定妆").click();
  await studio.locator(".co-project").click();
  await studio.locator(".co-version").click();
  await expect(studio.getByText("2 张参考图")).toBeVisible();
  await studio.getByRole("button", { name: "角色库", exact: true }).click();
  await studio.getByText("更新本剧定妆").click();
  await expect(
    studio.getByRole("checkbox", { name: /小传与妆造/ }),
  ).not.toBeChecked();
  await studio.getByText("使用新定妆").click();
  await expect(studio.getByText("穿蓝衣")).toBeVisible();
  await studio.getByLabel("关闭短剧片场").click();
  await card.click();
  await studio.locator(".co-project-card.is-recent").click();
  await expect(studio.locator(".co-actor")).toHaveCount(1);
  await expect(studio.getByText("3 张参考图")).toBeVisible();
  await studio.getByText("返回分镜").click();
  await expect(studio.getByLabel("输入台词")).toHaveValue("我在等你。");
  await studio.getByRole("button", { name: "生成初剪" }).click();
  await expect(studio.getByText(/确认初剪，制作正式版/)).toBeVisible();
  const shot = await page.evaluate(
    () =>
      JSON.parse(
        (window as any).__calls.find((r: any) => r.action === "comfyui.run")
          .payload.overrides["pipeline.episode_json"],
      ).shots[0],
  );
  // The gallery keeps all three. A spoken shot uses the portrait and
  // profile without teaching the model to turn its back to camera.
  expect(shot.cast_image_names).toEqual(["小米", "小米"]);
  expect(shot.visual_prompt).toContain("穿蓝衣");
  expect(shot.visual_prompt).not.toContain("穿白衣");
  expect(shot.start_keyframe).toBeFalsy();
  expect(shot.end_keyframe).toBeUndefined();
});

test("Short Drama Studio links the casting gallery, scene script, H3 instructions, shot log and approved take", async ({
  page,
}, testInfo) => {
  const { studio } = await openShortDramaStudio(page, true, false, false, false, "legacy");
  await page.evaluate(() =>
    (window as any).__state.runtime.capabilities.push(
      "comfyui_short_drama_views",
    ),
  );
  const root = testInfo.outputPath("costumes");
  const png = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
    "base64",
  );
  for (const name of ["安宁", "林冬"]) {
    const base = root + "/" + name;
    for (const folder of ["01-头部环绕", "02-全身环绕"]) {
      fs.mkdirSync(base + "/" + folder, { recursive: true });
      for (const view of ["01-正面", "02-左侧90度", "03-正背"])
        fs.writeFileSync(base + "/" + folder + "/" + view + ".png", png);
    }
    fs.writeFileSync(
      base + "/profile.json",
      JSON.stringify({ name, cover: "01-头部环绕/01-正面.png" }),
    );
  }
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  const chooser = page.waitForEvent("filechooser");
  await click("导入定妆文件夹");
  await (await chooser).setFiles(root);
  await click("查看安宁的全部定妆照");
  await expect(studio.locator(".co-gallery-thumb")).toHaveCount(6);
  await click("头部环绕 3");
  await expect(studio.locator(".co-gallery-thumb")).toHaveCount(3);
  await studio.getByLabel("筛选定妆照").fill("正面");
  await expect(studio.locator(".co-gallery-thumb")).toHaveCount(1);
  await click("完成选择");
  await click("剧本对白");
  await studio
    .getByLabel("整段剧情")
    .fill("内景 · 大堂 · 夜\n安宁走向柜台。林冬在等她。\n安宁：来了。");
  await click("按原文分镜");
  await expect(studio.getByLabel("场次与地点")).toHaveValue("内景 · 大堂 · 夜");
  await click("调整本镜");
  await studio.getByLabel("构图", { exact: true }).fill("过肩镜头");
  await studio.getByLabel("焦点控制", { exact: true }).fill("前景移至后景");
  await studio.getByLabel("人物调度", { exact: true }).fill("林冬立于门前");
  await click("完成调整");
  await click("摄影设计");
  await studio.getByLabel("搜索摄影技法").fill("dolly in");
  await studio
    .getByLabel("摄影技法库")
    .getByRole("button", { name: /^推轨/ })
    .click();
  await studio
    .locator(".co-shot-right")
    .getByRole("button", { name: /张参考图/ })
    .click();
  await studio
    .locator(".co-gallery-person")
    .filter({ hasText: "安宁" })
    .click();
  await click("安宁 头部环绕 / 左侧90度");
  await click("优先这张，自动补齐");
  // Auto-fill only the two face views, preserving the manually preferred side.
  await expect(studio.locator(".co-refs img[alt='安宁']")).toHaveCount(2);
  await click("指定安宁 头部环绕 / 左侧90度");
  await expect(studio.locator(".co-refs img[alt='安宁']")).toHaveCount(1);
  await click("指定安宁 头部环绕 / 正面");
  await expect(studio.locator(".co-refs img[alt='安宁']")).toHaveCount(2);
  await click("完成");
  await click("剧本对白");
  await studio.getByLabel("输入台词").fill("你来了。");
  await click("场记单");
  await studio.getByText(/补全 H3 指令/).click();
  await expect(studio.getByText("H3 拍摄指令已就绪")).toBeVisible();
  const data = await page.evaluate(() =>
    JSON.parse(
      (window as any).__calls.find((c: any) => c.payload?.mode === "direction")
        .payload.input,
    ),
  );
  expect(data.setup).toMatchObject({
    composition: "过肩镜头",
    focus: "前景移至后景",
    blocking: "林冬立于门前",
  });
  expect(data.camera).toContain("沿光轴");
  const speaker = data.cast.find((r: any) => r.name === "安宁").alias;
  expect(data.references.slice(0, 3).map((r: any) => r.alias)).toEqual([
    "performer 1",
    "performer 2",
    speaker,
  ]);
  expect(JSON.stringify(data)).not.toContain("base64");
  await click("添加备注");
  await studio.getByLabel("场记备注").fill("注意眼神接戏");
  await studio
    .locator(".co-take-review")
    .getByText("待重拍", { exact: true })
    .click();
  const event = page.waitForEvent("download");
  await click("导出场记单");
  const csv = fs.readFileSync((await (await event).path())!, "utf8");
  for (const text of [
    "内景 · 大堂 · 夜",
    "注意眼神接戏",
    "待重拍",
    "左侧90度",
    "你来了。",
  ])
    expect(csv).toContain(text);
  await click("编辑分镜");
  await click("生成初剪");
  await expect(studio.getByRole("region", { name: "初剪验收" })).toBeVisible();
  await expect(studio.getByText(/确认初剪，制作正式版/)).toHaveCount(0);
  await studio
    .locator(".co-take-review")
    .getByText("选用", { exact: true })
    .click();
  await approveShortDramaDraft(studio);
  await studio.getByText(/确认初剪，制作正式版/).click();
  await expect(studio.getByText("已加入拍摄队列")).toBeVisible();
  const submitted = await page.evaluate(() =>
    (window as any).__calls
      .filter((c: any) => c.action === "comfyui.run")
      .map(
        (c: any) =>
          JSON.parse(c.payload.overrides["pipeline.episode_json"]).shots[0],
      ),
  );
  expect(submitted).toHaveLength(2);
  expect(submitted[0]).toEqual(submitted[1]);
  expect(
    submitted[0].cast_image_views[
      submitted[0].cast_image_names.indexOf(speaker)
    ],
  ).toBe("left profile portrait");
  expect(submitted[0].cast_image_views).toHaveLength(4);
  for (const view of submitted[0].cast_image_views)
    expect(view).toMatch(/^(frontal|left profile) portrait$/);
  expect(submitted[0].dialogues[0].text_primary).toBe("你来了。");
  expect(submitted[0].visual_prompt).toContain("performer 1");
  expect(submitted[0].start_keyframe).toBeFalsy();
  expect(JSON.stringify(submitted)).not.toContain("注意眼神接戏");
});

test("Short Drama Studio restores portable projects independently and suggests extra dialogue time", async ({
  page,
}, testInfo) => {
  const { studio } = await openShortDramaStudio(page);
  await studio.getByRole("button", { name: "添加角色", exact: true }).click();
  await studio.getByLabel("角色名", { exact: true }).fill("小叶");
  await studio.getByText("保存并加入本剧").click();
  await studio.getByText("下一步，写剧本").click();
  const first = "楼下的猫说它没有吃过我的鱼，嘴里却叼着一根鱼刺。";
  const story = "小叶：鱼呢？\n\n小叶：你说我能信它吗？";
  await studio.getByLabel("整段剧情").fill(story);
  await studio.getByText("按原文分镜").click();
  await studio.getByLabel("输入台词").fill(first);
  await studio.getByRole("button", { name: /延长到/ }).click();
  await expect(studio.getByText(/这段对白约需/)).toHaveCount(0);
  await studio.getByLabel("编辑整段剧情").click();
  await expect(studio.getByLabel("整段剧情", { exact: true })).toHaveValue(
    story,
  );
  await studio.getByText("收起剧情").click();
  await studio.getByText("下一镜", { exact: true }).click();
  await expect(studio.getByLabel("输入台词")).toHaveValue("你说我能信它吗？");
  await studio.getByText("上一镜", { exact: true }).click();
  await studio.locator(".co-project").click();
  const saved = page.waitForEvent("download");
  await studio.getByText("导出工程").click();
  const file = testInfo.outputPath("story.colabone.json");
  await (await saved).saveAs(file);
  const data = JSON.parse(fs.readFileSync(file, "utf8"));
  expect(data.plan.shots[0].seconds).toBeGreaterThan(5);
  expect(data.plan.shots[1].seconds).toBe(5);
  expect(data.plan.shots[0].lines[0].text).toBe(first);
  const output = "a".repeat(32);
  data.links = { draft: output };
  fs.writeFileSync(file, JSON.stringify(data));
  await page.evaluate((id) => {
    (window as any).__state.comfy_outputs.unshift({
      id,
      task_id: "restored-draft",
      workflow_id: "short-drama-h3",
      kind: "video",
      extension: "mp4",
      filename: "rough.mp4",
      size: 256,
      created_at: Date.now() / 1000,
      storage: "runtime",
    });
  }, output);
  const choose = page.waitForEvent("filechooser");
  await studio.getByText("打开工程").click();
  await (await choose).setFiles(file);
  await expect(studio.getByLabel("输入台词")).toHaveValue(first);
  await expect(studio.getByText("查看初剪", { exact: true })).toBeVisible();
  await studio.getByLabel("输入台词").fill("副本修改");
  await expect(studio.getByText("生成初剪", { exact: true })).toBeVisible();
  await studio.locator(".co-project").click();
  await studio.locator(".co-version").last().click();
  await expect(studio.getByLabel("输入台词")).toHaveValue(first);
});

test("Short Drama Studio applies camera choices to the render, suggests a whole sequence and undoes without changing the script", async ({
  page,
}) => {
  const { studio, card } = await openShortDramaStudio(page);
  await studio.getByText("先写剧情或传首尾帧").click();
  await studio.getByText("自动设计镜头").click();
  const story = "窗外，云影缓缓移动，天亮了。\n\n门口的纸条上落了一滴雨。";
  await studio.getByLabel("整段剧情").fill(story);
  await studio.getByText("按原文分镜").click();
  await expect(studio.getByText(/远景 · 延时摄影/)).toBeVisible();
  await studio.getByText("摄影设计", { exact: true }).click();
  const bank = studio.getByLabel("摄影技法库");
  await bank.getByText("视点与构图").click();
  await bank.getByRole("button", { name: /物件主观镜头/ }).click();
  await expect(studio.getByText(/远景 · 物件主观镜头/)).toBeVisible();
  await studio.getByText("摄影设计", { exact: true }).click();
  await bank.getByText("全片设计").click();
  await bank.getByText("应用到 2 镜").click();
  await expect(studio.getByText(/远景 · 延时摄影/)).toBeVisible();
  await studio.getByLabel("撤销上次修改").click();
  await expect(studio.getByText(/远景 · 物件主观镜头/)).toBeVisible();
  await studio.getByLabel("关闭短剧片场").click();
  await card.click();
  await studio.locator(".co-project-card.is-recent").click();
  await page.setViewportSize({ width: 390, height: 844 });
  await studio.getByText("摄影设计", { exact: true }).click();
  await expect(
    bank.getByRole("button", { name: /物件主观镜头/ }),
  ).toHaveAttribute("aria-pressed", "true");
  await expect
    .poll(() => studio.evaluate((el) => el.scrollWidth - el.clientWidth))
    .toBeLessThanOrEqual(1);
  await bank.getByLabel("收起摄影设计").click();
  await approveShortDramaBoards(studio);
  await studio.getByRole("button", { name: "生成初剪" }).click();
  await expect(studio.getByText(/确认初剪，制作正式版/)).toBeVisible();
  const episode = await page.evaluate(() =>
    JSON.parse(
      (window as any).__calls.find((r: any) => r.action === "comfyui.run")
        .payload.overrides["pipeline.episode_json"],
    ),
  );
  expect(episode.shots[0].camera_motion).toContain("关键物件边缘");
  expect(episode.shots[0].visual_prompt).toContain(story.split("\n")[0]);
  expect(episode.shots[1].camera_motion).toContain("焦点");
});
test("Short Drama Studio pauses a directed Blender shot and cancels without uploading", async ({
  page,
}) => {
  const { studio } = await openShortDramaStudio(page, false);
  const input = {
    format: "colabone.short-drama.v1",
    plan: {
      id: "preview-1",
      title: "交接",
      story: "快递员递交信封。",
      style: "",
      format: "9:16",
      roles: ["甲", "乙"].map((name, i) => ({
        id: "role" + i,
        name,
        intro: "",
        personality: "",
        photos: [],
      })),
      shots: [
        {
          id: "one",
          title: "信封",
          kind: "shot",
          desc: "甲把信封递给乙，乙接稳。",
          seconds: 5,
          frame: "全景",
          camera: "缓慢推近",
          scene: "室内",
          continuity: "",
          sound: "",
          cast: ["role0", "role1"],
          lines: [],
          image: "",
          priority: {},
          seed: 101,
          take: 1,
        },
      ],
    },
    media: {},
  };
  const choose = page.waitForEvent("filechooser");
  await studio.getByText("打开工程").click();
  await (
    await choose
  ).setFiles({
    name: "stage.colabone.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(input)),
  });
  await page.evaluate(() => {
    const w = window as any,
      previous = w.mygo.call;
    w.mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.DramaPrevis") {
        w.stagePlan = args[1];
        return new Promise(
          (_, reject) => (w.stopPrevis = () => reject(new Error("stopped"))),
        );
      }
      if (method === "ColabOneDesktop.CancelDramaPrevis") {
        w.stopped = true;
        w.stopPrevis();
        return;
      }
      if (
        method === "ColabOneDesktop.Command" &&
        args[0].payload?.mode === "choreography"
      ) {
        return JSON.stringify({
          needed: true,
          reason: "先接后放",
          movement: "甲递出信封，乙托住后收回。",
          camera: "缓推",
          beat: "道具交接",
          start: 44,
          end: 61,
          script: ["actor(1,(-0.5,0,0),0)", "actor(2,(0.5,0,0),180)", "camera((0,-5,1),(0,0,1),48)"],
        });
      }
      return previous(method, ...args);
    };
  });
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  await studio.getByText(/白模预演与分拍审片/).click();
  await click("判断并预演本镜");
  await expect
    .poll(() => page.evaluate(() => (window as any).stagePlan))
    .toMatchObject({
      script:expect.stringContaining("camera((0,-5,1)"),
      start:44,
      end:61,
      count:2,
    });
  await click("停止预演");
  await expect
    .poll(() => page.evaluate(() => (window as any).stopped))
    .toBe(true);
  await expect(studio.getByText("白模待确认", { exact: true })).toBeVisible();
  await expect(studio.getByText("确认白模用于 H3")).toHaveCount(0);
  await click("跳过本镜白模");
  await expect(studio.getByText("白模待确认", { exact: true })).toHaveCount(0);
  expect(
    await page.evaluate(() =>
      (window as any).__calls.filter((x: any) =>
        ["comfyui.input.upload", "comfyui.run"].includes(x.action),
      ),
    ),
  ).toEqual([]);
});

test("Short Drama Studio handles layered Escape navigation and full-bleed mobile layout cleanly", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(msg.text());
  });
  page.on("pageerror", (err) => errors.push(err.message));

  const { studio } = await openShortDramaStudio(page, false);
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();

  // Empty project shelf renders the onboarding block cleanly below the header.
  const emptyLayout = await studio.evaluate((el) => {
    const hero = el.querySelector(".co-project-shelf .co-hero")?.getBoundingClientRect();
    const start = el.querySelector(".co-project-start")?.getBoundingClientRect();
    return {
      heroBottom: hero ? Math.round(hero.bottom) : -1,
      startTop: start ? Math.round(start.top) : -1,
    };
  });
  expect(emptyLayout.startTop).toBeGreaterThanOrEqual(emptyLayout.heroBottom);

  // Add a local character with a photo so gallery lightbox & mobile cards can be exercised.
  await click("角色库");
  await click("添加角色");
  await studio.getByLabel("角色名", { exact: true }).fill("陈远");
  const png = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
    "base64",
  );
  const chooser = page.waitForEvent("filechooser");
  await studio.getByRole("button", { name: /上传照片|添加照片/ }).first().click();
  await (await chooser).setFiles({
    name: "portrait.png",
    mimeType: "image/png",
    buffer: png,
  });
  await click("保存到角色库");

  // Library search input leaves room for the leading search icon.
  const searchPadding = await studio
    .locator(".co-cast-search > input")
    .evaluate((el) => parseFloat(getComputedStyle(el).paddingLeft || "0"));
  expect(searchPadding).toBeGreaterThanOrEqual(28);

  // Escape inside the gallery lightbox closes ONLY the lightbox, keeping gallery and studio open.
  await studio.getByLabel("查看陈远的全部定妆照").click();
  await studio.locator(".co-gallery-hero").click();
  await expect(studio.locator(".co-gallery-dialog[open]")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(studio.locator(".co-gallery-dialog[open]")).toHaveCount(0);
  await expect(studio.getByRole("button", { name: "全部角色", exact: true })).toBeVisible();

  // Next Escape returns from role gallery to the character library list, then to project shelf.
  await page.keyboard.press("Escape");
  await expect(studio.locator(".co-library-person")).toHaveCount(1);
  await page.keyboard.press("Escape");
  await expect(studio.getByRole("heading", { name: "开始第一部短剧" })).toBeVisible();

  // Mobile 390x844 layout: full-bleed drawer body (padding 0), single-row shelf header, no overflow.
  await page.setViewportSize({ width: 390, height: 844 });
  const mobileDrawer = await page.evaluate(() => {
    const body = document.querySelector(".co-drama-drawer .ant-drawer-body");
    const top = document.querySelector("#co-short-drama .co-top");
    return {
      bodyPadTop: body ? parseFloat(getComputedStyle(body).paddingTop || "0") : -1,
      bodyPadLeft: body ? parseFloat(getComputedStyle(body).paddingLeft || "0") : -1,
      topHeight: top ? Math.round(top.getBoundingClientRect().height) : -1,
    };
  });
  expect(mobileDrawer.bodyPadTop).toBe(0);
  expect(mobileDrawer.bodyPadLeft).toBe(0);
  expect(mobileDrawer.topHeight).toBeLessThanOrEqual(62);

  await click("角色库");
  const mobileLibrary = await studio.evaluate((el) => {
    const btn = el.querySelector(".co-person-action .co-btn:not(.co-tool)");
    return {
      overflow: el.scrollWidth - el.clientWidth,
      btnHeight: btn ? Math.round(btn.getBoundingClientRect().height) : -1,
      btnClipped: btn ? btn.scrollWidth - btn.clientWidth : -1,
    };
  });
  expect(mobileLibrary.overflow).toBeLessThanOrEqual(1);
  expect(mobileLibrary.btnHeight).toBeLessThanOrEqual(46);
  expect(mobileLibrary.btnClipped).toBeLessThanOrEqual(2);

  // Escape leaves library back to shelf, then closes the studio drawer cleanly.
  await page.keyboard.press("Escape");
  await expect(studio.getByRole("heading", { name: "开始第一部短剧" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(studio).toBeHidden();
  expect(errors).toEqual([]);
});

test("Short Drama Studio dual-mode switcher persists pro NLE layout, falls back on narrow viewports, supports redo and preserves retake tags", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const { studio, card } = await openShortDramaStudio(page, true, true, true);
  const modeGroup = studio.getByRole("radiogroup", { name: "片场界面模式" });
  const stdBtn = modeGroup.getByRole("radio", { name: "标准" });
  const proBtn = modeGroup.getByRole("radio", { name: "专业" });

  // First entry always defaults to Standard Mode with 1160px drawer width.
  await expect(stdBtn).toBeChecked();
  await expect(proBtn).not.toBeChecked();
  const stdWidth = await page.evaluate(
    () =>
      document
        .querySelector(".co-drama-drawer .ant-drawer-content-wrapper")
        ?.getBoundingClientRect().width ?? 0,
  );
  expect(stdWidth).toBeLessThanOrEqual(1165);

  // Create two shots so Step 1 has a live storyboard.
  await studio.getByRole("button", { name: "剧本对白", exact: true }).click();
  await studio
    .getByLabel("整段剧情")
    .fill("雨夜站台，灯光拉长倒影。\n\n末班车缓缓驶离站台。");
  await studio.getByRole("button", { name: "按原文分镜", exact: true }).click();
  await expect(studio.locator(".co-drama-timeline.is-top")).toBeVisible();

  // Undo & Redo round-trip on shot edits.
  const desc = studio.getByLabel("本镜画面");
  await desc.fill("修改后的雨夜站台画面。");
  await desc.blur();
  await studio.getByLabel("撤销上次修改").click();
  await expect(desc).toHaveValue(/雨夜站台，灯光拉长倒影/);
  await studio.getByLabel("重做上次修改").click();
  await expect(desc).toHaveValue("修改后的雨夜站台画面。");

  // Switch to Pro Mode via Control 1 segmented capsule: drawer widens and mounts NLE cockpit.
  await proBtn.click();
  await expect(proBtn).toBeChecked();
  await expect(studio.locator(".co-nle-cockpit")).toBeVisible();
  await expect(studio.locator(".co-nle-outline")).toBeVisible();
  await expect(studio.locator(".co-nle-inspector")).toBeVisible();
  await expect(studio.locator(".co-nle-timeline")).toBeVisible();
  await expect(studio.locator(".co-score-ribbon")).toBeVisible();
  await expect
    .poll(() =>
      page.evaluate(
        () =>
          document
            .querySelector(".co-drama-drawer .ant-drawer-content-wrapper")
            ?.getBoundingClientRect().width ?? 0,
      ),
    )
    .toBeGreaterThan(1200);

  // Narrow viewport (< 960px) auto-falls back visually to Standard without overwriting saved pro preference.
  await page.setViewportSize({ width: 820, height: 844 });
  await expect(studio.locator(".co-nle-cockpit")).toHaveCount(0);
  await expect(studio.locator(".co-drama-timeline.is-top")).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(studio.locator(".co-nle-cockpit")).toBeVisible();

  // Persists Pro Mode across closing and reopening Short Drama Studio.
  await studio.getByLabel("关闭短剧片场").click();
  await expect(studio).toBeHidden();
  await card.click();
  await studio.locator(".co-project-card.is-recent").click();
  await expect(proBtn).toBeChecked();
  await expect(studio.locator(".co-nle-cockpit")).toBeVisible();

  // Alt+M toggles cleanly back to Standard Mode.
  await page.keyboard.press("Alt+m");
  await expect(stdBtn).toBeChecked();
  await expect(studio.locator(".co-nle-cockpit")).toHaveCount(0);

  // Sheet shows shot thumbnails and Review preserves retake reasons across retain -> retake toggles.
  await studio.getByRole("button", { name: "场记单", exact: true }).click();
  await expect(studio.locator(".co-sheet-thumb").first()).toBeVisible();
  const reviewBox = studio.locator(".co-take-review").first();
  await reviewBox.getByRole("button", { name: "待重拍", exact: true }).click();
  await reviewBox.getByRole("button", { name: "动作太慢", exact: true }).click();
  await expect(
    reviewBox.getByRole("button", { name: "动作太慢", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await reviewBox.getByRole("button", { name: "选用", exact: true }).click();
  await reviewBox.getByRole("button", { name: "待重拍", exact: true }).click();
  await expect(
    reviewBox.getByRole("button", { name: "动作太慢", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");

  // Regression guard: 1280x850 Pro Mode header stays single-row (<= 58px) with zero button overlap.
  await studio.getByRole("button", { name: "分镜调度", exact: true }).click();
  await proBtn.click();
  await page.setViewportSize({ width: 1280, height: 850 });
  await expect(studio.locator(".co-nle-cockpit")).toBeVisible();
  const pro1280Header = await studio.locator(".co-top").evaluate((top) => {
    const btns = Array.from(top.querySelectorAll("button")).filter((b) => {
      const r = b.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && !b.closest(".co-director-backdrop");
    });
    let overlap = false;
    for (let i = 0; i < btns.length; i++) {
      const a = btns[i].getBoundingClientRect();
      for (let j = i + 1; j < btns.length; j++) {
        const b = btns[j].getBoundingClientRect();
        if (
          Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
          Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1
        )
          overlap = true;
      }
    }
    return { height: top.getBoundingClientRect().height, overlap };
  });
  expect(pro1280Header.height).toBeLessThanOrEqual(58);
  expect(pro1280Header.overlap).toBe(false);

  // Regression guard: 390x844 Mobile header stays single-row with zero overlap, and Settings keeps mode switcher visible.
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(studio.locator(".co-nle-cockpit")).toHaveCount(0);
  const mobileHeader = await studio.locator(".co-top").evaluate((top) => {
    const btns = Array.from(top.querySelectorAll("button")).filter((b) => {
      const r = b.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && !b.closest(".co-director-backdrop");
    });
    let overlap = false;
    for (let i = 0; i < btns.length; i++) {
      const a = btns[i].getBoundingClientRect();
      for (let j = i + 1; j < btns.length; j++) {
        const b = btns[j].getBoundingClientRect();
        if (
          Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
          Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1
        )
          overlap = true;
      }
    }
    return { height: top.getBoundingClientRect().height, overlap };
  });
  expect(mobileHeader.height).toBeLessThanOrEqual(58);
  expect(mobileHeader.overlap).toBe(false);
  await studio.getByRole("button", { name: "创作设置", exact: true }).click();
  await expect(
    studio
      .getByRole("region", { name: "创作设置" })
      .getByRole("radiogroup", { name: "片场界面模式" }),
  ).toBeVisible();
  await studio.getByRole("button", { name: "关闭抽屉" }).click();

  // Regression guard: project overflow menu keeps horizontal layout (>= 110px wide, no single-char vertical wrapping).
  await page.setViewportSize({ width: 1280, height: 850 });
  await studio.getByRole("button", { name: "返回工程列表", exact: true }).click();
  await studio.getByRole("button", { name: /更多操作/ }).first().click();
  const menuWidth = await studio
    .locator(".co-project-menu")
    .first()
    .evaluate((el) => el.getBoundingClientRect().width);
  expect(menuWidth).toBeGreaterThanOrEqual(110);
});

test("Short Drama Subtitle Studio supports presets, live safe zone, cue edits, card styling, and zero-reshoot repackage", async ({
  page,
}) => {
  const { studio } = await openShortDramaStudio(page);
  await page.evaluate(() => {
    const w = window as any;
    const caps: string[] = w.__state.runtime.capabilities;
    for (const c of [
      "comfyui_short_drama_h3",
      "comfyui_short_drama_frames",
      "comfyui_short_drama_score",
      "comfyui_short_drama_subtitles",
    ]) {
      if (!caps.includes(c)) caps.push(c);
    }
  });
  const click = (name: string) =>
    studio.getByRole("button", { name, exact: true }).click();
  await click("添加角色");
  await studio.getByLabel("角色名", { exact: true }).fill("林岚");
  await studio.getByText("保存并加入本剧").click();
  await click("剧本对白");
  await studio
    .getByLabel("整段剧情")
    .fill("外景 · 雨夜街角 · 夜\n林岚回头喊住同伴。\n林岚：今晚别回头，快往前面跑！");
  await click("按原文分镜");
  await click("审片交付");

  const panel = studio.getByTestId("drama-subtitles-panel");
  await expect(panel).toBeVisible();
  await panel.getByTestId("drama-subtitles-expand").click();
  await expect(panel.getByTestId("drama-sub-preset-karaoke_pop")).toBeVisible();
  await panel.getByTestId("drama-sub-preset-karaoke_pop").click();
  await expect(panel.locator(".co-sub-pill")).toHaveText("卡拉 OK 高亮");

  await panel.getByTestId("drama-sub-safezone-toggle").check();
  await panel.getByTestId("drama-subtitles-tab-timeline").click();
  await expect(panel.getByTestId("drama-sub-cue-0")).toBeVisible();
  const cueInput = panel.getByLabel("编辑第 1 句字幕");
  await cueInput.fill("手工精修字幕！");
  await cueInput.blur();
  await panel.getByTestId("drama-sub-cue-0").locator(".co-sub-word-chip").first().click();
  await expect(
    panel.getByTestId("drama-sub-cue-0").locator(".co-sub-word-chip.is-emphasis"),
  ).toHaveCount(1);

  await panel.getByTestId("drama-subtitles-tab-card").click();
  await expect(panel.locator(".co-sub-card-preview")).toBeVisible();
});

test("outputs drawer defaults to cards, supports persistent list view with key fields, search, kind/unread filters, and column sorting", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 840 });
  await mock(page, false);
  const seedOutputs = async () => {
    await page.evaluate(() => {
      const s = (window as any).__state;
      s.setup.colab = true;
      s.setup.drive = false;
      s.setup.drive_authorized = true;
      s.setup.drive_headless = true;
      s.account.logged_in = true;
      s.account.email = "creator@example.com";
      s.drive_outputs_status = {
        syncing: false,
        can_direct_read: true,
        count: 4,
        error: "",
      };
      s.comfy_outputs = [
        {
          id: "list-out-v107",
          workflow_id: "short-drama-h3",
          workflow_name: "短剧片场",
          kind: "video",
          filename: "海棠藏锋 04 她嫁进顾家 06_480P_原声版.mp4",
          extension: "mp4",
          mime: "video/mp4",
          size: 7_361_000,
          created_at: 1_764_093_608,
          elapsed: 1333,
          cu_consumed: 4.85,
          cu_rate: 12.48,
          gpu_name: "NVIDIA A100-SXM4-40GB",
          engine: "minimax_h3",
          output_seq: 107,
          storage: "drive",
          drive_synced: true,
          drive_exported: true,
          drive_path: "My Drive/ColabOne_Drive/outputs/haitang_06.mp4",
          drive_file_id: "file-v107",
          drive_previewable: true,
        },
        {
          id: "list-out-album-1",
          task_id: "task-fashion-album",
          workflow_id: "fashion-tryon-h3",
          workflow_name: "AI 模特换装棚拍",
          kind: "image",
          filename: "look_01.png",
          extension: "png",
          mime: "image/png",
          size: 2_100_000,
          created_at: 1_764_091_000,
          elapsed: 85,
          cu_consumed: 1.25,
          gpu_name: "NVIDIA L4",
          prompt_id: "p-album",
          storage: "local_api",
        },
        {
          id: "list-out-album-2",
          task_id: "task-fashion-album",
          workflow_id: "fashion-tryon-h3",
          workflow_name: "AI 模特换装棚拍",
          kind: "image",
          filename: "look_02.png",
          extension: "png",
          mime: "image/png",
          size: 2_400_000,
          created_at: 1_764_091_010,
          elapsed: 85,
          cu_consumed: 1.25,
          gpu_name: "NVIDIA L4",
          prompt_id: "p-album",
          storage: "local_api",
        },
        {
          id: "list-out-old-audio",
          workflow_id: "audio-extract",
          workflow_name: "声音提取",
          kind: "audio",
          filename: "dialogue_master.wav",
          extension: "wav",
          mime: "audio/wav",
          size: 14_200_000,
          created_at: 1_764_080_000,
          elapsed: 22,
          cu_consumed: 0.08,
          gpu_name: "NVIDIA T4",
          storage: "drive",
          drive_synced: true,
          drive_exported: true,
          drive_file_id: "file-audio",
          drive_previewable: true,
        },
      ];
    });
  };
  await page.evaluate(() => {
    window.localStorage.removeItem("colabone.comfy.outputs.view_mode");
    window.localStorage.setItem(
      "colabone.outputs.read.v1",
      JSON.stringify({
        initialized: true,
        baselineTs: 1_764_000_000,
        readIds: ["list-out-old-audio"],
        unreadIds: ["list-out-v107"],
      }),
    );
  });
  await seedOutputs();

  await navItem(page, "ComfyUI").click();
  await page.locator(".co-comfy-outputs-trigger").click();
  const drawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(drawer).toBeVisible();

  // 1. Default view mode is Cards.
  await expect(drawer.getByTestId("comfy-outputs-card-view")).toBeVisible();
  await expect(drawer.getByTestId("comfy-outputs-list-view")).toHaveCount(0);

  // 2. Switch to List view and verify persistence key + key common fields.
  await drawer.getByTestId("comfy-outputs-view-list").click();
  await expect(drawer.getByTestId("comfy-outputs-list-view")).toBeVisible();
  await expect(drawer.getByTestId("comfy-outputs-card-view")).toHaveCount(0);
  const savedListMode = await page.evaluate(() =>
    window.localStorage.getItem("colabone.comfy.outputs.view_mode"),
  );
  expect(savedListMode).toBe("list");

  const rows = drawer.getByTestId("comfy-output-list-row");
  await expect(rows).toHaveCount(3);
  const firstRow = rows.nth(0);
  await expect(firstRow.getByTestId("comfy-output-smart-title")).toContainText(
    "#107",
  );
  await expect(firstRow).toContainText("海棠藏锋 04 她嫁进顾家 06_480P_原声版.mp4");
  await expect(firstRow).toContainText("视频");
  await expect(firstRow.getByTestId("comfy-output-size")).toContainText("MB");
  await expect(firstRow.getByTestId("comfy-output-elapsed")).toContainText("22");
  await expect(firstRow.getByTestId("comfy-output-cu")).toContainText("4.85 CU");
  await expect(firstRow.getByTestId("comfy-output-drive-tag")).toContainText(
    "已存至云盘",
  );
  await expect(firstRow.getByTestId("comfy-output-created-at")).toHaveText(
    /^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}$/,
  );

  // 3. Column sort (Size descending puts 14.2 MB audio first; clicking again reverses).
  await drawer.getByTestId("comfy-outputs-col-sort-size").click();
  await expect(rows.nth(0)).toContainText("dialogue_master.wav");
  await drawer.getByTestId("comfy-outputs-col-sort-size").click();
  await expect(rows.nth(0)).toContainText("AI 模特换装棚拍");

  // 4. Search & Unread filters work seamlessly in List view.
  await drawer.getByTestId("comfy-outputs-search-input").fill("海棠 原声");
  await expect(rows).toHaveCount(1);
  await expect(drawer.getByTestId("comfy-outputs-count-tag")).toContainText(
    "1 / 3 件",
  );
  await drawer.getByTestId("comfy-outputs-local-filter-reset").click();
  await expect(rows).toHaveCount(3);
  await expect(drawer.getByTestId("comfy-outputs-count-tag")).toContainText(
    "3 件",
  );

  await drawer.getByTestId("comfy-outputs-unread-filter").click();
  await expect(rows).toHaveCount(2);
  await expect(drawer).not.toContainText("dialogue_master.wav");
  await drawer.getByTestId("comfy-outputs-local-filter-reset").click();

  // 5. Provenance drawer expands cleanly right inside a list row.
  await firstRow.getByTestId("comfy-output-provenance-toggle").click();
  await expect(
    firstRow.getByTestId("comfy-output-provenance-drawer"),
  ).toBeVisible();

  // 6. Verify list view has zero horizontal overflow, zero CU pill bleed, unclipped drawer title, and readable mobile titles across desktop, compact desktop, and mobile viewports.
  for (const width of [1280, 960, 390, 360]) {
    await page.setViewportSize({ width, height: 840 });
    const metrics = await drawer.evaluate((el) => {
      const body = el.querySelector(".ant-drawer-body") as HTMLElement | null;
      const overflow = body ? body.scrollWidth - body.clientWidth : 0;
      const titleEl = el.querySelector(
        '[data-testid="comfy-outputs-drawer-title"]',
      ) as HTMLElement | null;
      const titleWidth = titleEl ? titleEl.getBoundingClientRect().width : 999;
      let cuBleed = 0;
      for (const cuCell of Array.from(
        el.querySelectorAll<HTMLElement>(".co-comfy-list-col-cu"),
      )) {
        const cr = cuCell.getBoundingClientRect();
        if (cr.width === 0) continue;
        const pill = cuCell.querySelector<HTMLElement>(".co-comfy-list-cu-pill");
        if (!pill) continue;
        const pr = pill.getBoundingClientRect();
        if (pr.left < cr.left - 2 || pr.right > cr.right + 2) {
          cuBleed += 1;
        }
      }
      let squeezedTitle = 0;
      for (const tBtn of Array.from(
        el.querySelectorAll<HTMLElement>(".co-comfy-list-title-btn"),
      )) {
        const tr = tBtn.getBoundingClientRect();
        if (tr.width > 0 && tr.width < 110 && tBtn.scrollWidth > tBtn.clientWidth + 2) {
          squeezedTitle += 1;
        }
      }
      return { overflow, titleWidth, cuBleed, squeezedTitle };
    });
    expect(metrics.overflow).toBeLessThanOrEqual(1);
    expect(metrics.titleWidth).toBeGreaterThanOrEqual(60);
    expect(metrics.cuBleed).toBe(0);
    expect(metrics.squeezedTitle).toBe(0);
  }
  await page.setViewportSize({ width: 1280, height: 840 });

  // 7. Remembered across drawer close + reopen AND full app reload!
  await drawer.getByTestId("comfy-outputs-drawer-close-btn").click();
  await expect(drawer).toBeHidden();
  await page.locator(".co-comfy-outputs-trigger").click();
  await expect(drawer.getByTestId("comfy-outputs-list-view")).toBeVisible();

  await page.reload();
  await seedOutputs();
  await navItem(page, "ComfyUI").click();
  await page.locator(".co-comfy-outputs-trigger").click();
  await expect(drawer.getByTestId("comfy-outputs-list-view")).toBeVisible();

  // 8. Switching back to Cards is also remembered on next open.
  await drawer.getByTestId("comfy-outputs-view-cards").click();
  await expect(drawer.getByTestId("comfy-outputs-card-view")).toBeVisible();
  expect(
    await page.evaluate(() =>
      window.localStorage.getItem("colabone.comfy.outputs.view_mode"),
    ),
  ).toBe("cards");
});

test("Outputs drawer and Short Drama Studio separate episode deliverables from nested intermediate collections", async ({
  page,
}) => {
  const dramaTemplate = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  ).templates.find((t: any) => t.id === "short-drama-h3");
  await page.setViewportSize({ width: 1280, height: 840 });
  await mock(page, false);
  await page.evaluate((t) => {
    window.localStorage.removeItem("colabone.comfy.outputs.view_mode");
    window.localStorage.removeItem("colabone.short_drama.review_status");
    const s = (window as any).__state;
    s.workflows = [t];
    s.setup.colab = true;
    s.setup.drive = false;
    s.setup.drive_authorized = true;
    s.setup.drive_headless = true;
    s.account.logged_in = true;
    s.account.email = "creator@example.com";
    s.drive_outputs_status = {
      syncing: false,
      can_direct_read: true,
      count: 6,
      error: "",
    };
    s.comfy_outputs = [
      {
        id: "ht-ep2-deliverable",
        workflow_id: "short-drama-h3",
        workflow_name: "短剧片场 · MiniMax H3",
        kind: "video",
        filename: "02-顾少爷买下整条花巷.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 39_000_000,
        created_at: 1_798_400_900,
        elapsed: 0,
        storage: "local_api",
        drama_series: "海棠藏锋",
        drama_episode: 2,
        drama_episode_title: "顾少爷买下整条花巷",
        drama_artifact_role: "episode",
        drama_cut_label: "480P 初剪",
      },
      {
        id: "ht-ep1-deliverable",
        workflow_id: "short-drama-h3",
        workflow_name: "短剧片场 · MiniMax H3",
        kind: "video",
        filename: "01-暴雨里的红玫瑰.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 38_000_000,
        created_at: 1_798_400_500,
        elapsed: 0,
        storage: "local_api",
        drama_series: "海棠藏锋",
        drama_episode: 1,
        drama_episode_title: "暴雨里的红玫瑰",
        drama_artifact_role: "episode",
        drama_cut_label: "480P 初剪",
      },
      {
        id: "ht-comp-5",
        workflow_id: "short-drama-h3",
        workflow_name: "短剧片场 · MiniMax H3",
        kind: "video",
        filename: "海棠藏锋-前5集-480P初剪.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 316_000_000,
        created_at: 1_798_401_000,
        elapsed: 0,
        storage: "local_api",
        drama_series: "海棠藏锋",
        drama_artifact_role: "compilation",
        drama_stage_label: "全剧合集 · 前 5 集",
        drama_cut_label: "480P 初剪",
      },
      {
        id: "ht-inter-ep1-pickup",
        workflow_id: "short-drama-h3",
        workflow_name: "短剧片场 · MiniMax H3",
        kind: "video",
        filename: "海棠藏锋  第一章  补拍 8-9_480P_原声版.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 2_270_000,
        created_at: 1_798_400_300,
        elapsed: 120,
        storage: "drive",
        drive_synced: true,
        drive_file_id: "file-p1",
        drive_previewable: true,
      },
      {
        id: "ht-inter-ep2-b01",
        workflow_id: "short-drama-h3",
        workflow_name: "短剧片场 · MiniMax H3",
        kind: "video",
        filename: "海棠藏锋  02 顾少爷买下整条花巷  01_480P_原声版.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 3_740_000,
        created_at: 1_798_400_700,
        elapsed: 180,
        storage: "drive",
        drive_synced: true,
        drive_file_id: "file-b1",
        drive_previewable: true,
      },
      {
        id: "ht-inter-ep2-b02",
        workflow_id: "short-drama-h3",
        workflow_name: "短剧片场 · MiniMax H3",
        kind: "video",
        filename: "海棠藏锋  02 顾少爷买下整条花巷  02_480P_原声版.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 2_930_000,
        created_at: 1_798_400_750,
        elapsed: 160,
        storage: "drive",
        drive_synced: true,
        drive_file_id: "file-b2",
        drive_previewable: true,
      },
    ];
  }, dramaTemplate);

  await navItem(page, "ComfyUI").click();
  await page.locator(".co-comfy-outputs-trigger").click();
  const drawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(drawer).toBeVisible();

  // Outer cards: Ep 1, Ep 2 (ascending order!), Compilation, and 1 Intermediate collection card
  const deliverableCards = drawer.getByTestId("comfy-drama-deliverable-card");
  await expect(deliverableCards).toHaveCount(3);
  await expect(
    deliverableCards.nth(0).getByTestId("comfy-output-smart-title"),
  ).toContainText("第 1 集 《暴雨里的红玫瑰》");
  await expect(
    deliverableCards.nth(1).getByTestId("comfy-output-smart-title"),
  ).toContainText("第 2 集 《顾少爷买下整条花巷》");
  await expect(
    deliverableCards.nth(2).getByTestId("comfy-output-smart-title"),
  ).toContainText("全剧合集 · 前 5 集");

  // Mark Ep 1 as approved and verify state persists and syncs to Short Drama Studio
  await deliverableCards.nth(0).getByTestId("comfy-drama-review-approved").click();
  await expect(
    deliverableCards.nth(0).getByTestId("comfy-drama-review-approved"),
  ).toHaveAttribute("aria-pressed", "true");

  // Open the single Intermediate collection card and verify nested 2-level list ("list of lists")
  const interCard = drawer.getByTestId("comfy-drama-intermediate-card");
  await expect(interCard).toHaveCount(1);
  await interCard.getByTestId("comfy-drama-intermediate-open-btn").click();
  const interModal = page.getByTestId("drama-intermediate-modal");
  await expect(interModal).toBeVisible();
  const nestedGroups = interModal.getByTestId("drama-intermediate-group");
  await expect(nestedGroups).toHaveCount(2);
  await expect(nestedGroups.nth(0)).toContainText("第 1 集 《暴雨里的红玫瑰》");
  await expect(nestedGroups.nth(1)).toContainText("第 2 集 《顾少爷买下整条花巷》");
  await interModal.getByTestId("drama-intermediate-toggle-all").click();
  await expect(interModal.getByTestId("drama-intermediate-item-row")).toHaveCount(3);
  await page.keyboard.press("Escape");
  await expect(interModal).toBeHidden();
  await drawer.getByTestId("comfy-outputs-drawer-close-btn").click();
  await expect(drawer).toBeHidden();

  // Open Short Drama Studio and verify shelf shows Ep 1, Ep 2, Compilation, 1 Intermediate card + synced Approved badge
  await page.locator('[data-workflow-entry-key="short-drama-h3"]').click();
  const studio = page.getByTestId("short-drama-studio");
  await expect(studio).toBeVisible();
  const shelfDeliverables = studio.getByTestId("drama-shelf-deliverable-card");
  await expect(shelfDeliverables).toHaveCount(2);
  await expect(shelfDeliverables.nth(0)).toContainText("第 1 集 《暴雨里的红玫瑰》");
  await expect(shelfDeliverables.nth(1)).toContainText("第 2 集 《顾少爷买下整条花巷》");
  await expect(
    studio.getByTestId("drama-shelf-compilation-card"),
  ).toContainText("全剧合集 · 前 5 集");
  await expect(
    studio.getByTestId("drama-shelf-intermediate-card"),
  ).toContainText("中间产物");
  // Synced review status from Outputs Drawer is immediately reflected on Ep 1 card in Drama Studio
  await expect(
    studio
      .locator(".co-project-item")
      .nth(0)
      .getByTestId("drama-shelf-review-approved"),
  ).toHaveAttribute("aria-pressed", "true");
});

test("Option B review and gallery video player prevents portrait clipping, keeps controls non-occluding, and supports review shortcuts", async ({
  page,
}) => {
  const dramaCatalog = JSON.parse(
    fs.readFileSync(
      fileURLToPath(new URL("../../catalog/comfyui.json", import.meta.url)),
      "utf8",
    ),
  );
  const dramaTemplate = dramaCatalog.templates.find(
    (t: any) => t.id === "short-drama-h3",
  );
  await mock(page, true);
  await page.evaluate(async (tpl: any) => {
    const s = (window as any).__state;
    s.workflows = tpl ? [tpl] : [];

    // Synthesize a real 480x854 9:16 portrait WebM blob URL in-browser so Chromium
    // decodes genuine vertical video dimensions and exercises layout constraints.
    const canvas = document.createElement("canvas");
    canvas.width = 480;
    canvas.height = 854;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#111827";
    ctx.fillRect(0, 0, 480, 854);
    ctx.fillStyle = "#b91c1c";
    ctx.fillRect(32, 160, 416, 120);
    const stream = canvas.captureStream(10);
    const chunks: BlobPart[] = [];
    const recorder = new MediaRecorder(stream, {
      mimeType: MediaRecorder.isTypeSupported("video/webm;codecs=vp8")
        ? "video/webm;codecs=vp8"
        : "video/webm",
    });
    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunks.push(ev.data);
    };
    const recorded = new Promise<string>((resolve) => {
      recorder.onstop = () => {
        stream.getTracks().forEach((tr) => tr.stop());
        const blob = new Blob(chunks, { type: "video/webm" });
        resolve(URL.createObjectURL(blob));
      };
    });
    recorder.start();
    await new Promise((r) => setTimeout(r, 320));
    recorder.stop();
    const portraitBlobUrl = await recorded;

    s.comfy_outputs = [
      {
        id: "vp-ep1-portrait",
        workflow_id: "short-drama-h3",
        workflow_name: "短剧片场 · MiniMax H3",
        kind: "video",
        filename: "01-暴雨里的红玫瑰.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 38_000_000,
        created_at: 1_798_400_500,
        elapsed: 0,
        storage: "local_api",
        drama_series: "海棠藏锋",
        drama_episode: 1,
        drama_episode_title: "暴雨里的红玫瑰",
        drama_artifact_role: "episode",
        drama_cut_label: "480P 初剪",
      },
      {
        id: "vp-ep2-portrait",
        workflow_id: "short-drama-h3",
        workflow_name: "短剧片场 · MiniMax H3",
        kind: "video",
        filename: "02-顾少爷买下整条花巷.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 42_000_000,
        created_at: 1_798_400_900,
        elapsed: 0,
        storage: "local_api",
        drama_series: "海棠藏锋",
        drama_episode: 2,
        drama_episode_title: "顾少爷买下整条花巷",
        drama_artifact_role: "episode",
        drama_cut_label: "480P 初剪",
      },
      {
        id: "vp-inter-clip",
        workflow_id: "short-drama-h3",
        workflow_name: "短剧片场 · MiniMax H3",
        kind: "video",
        filename: "海棠藏锋  第一章  补拍 8-9_480P_原声版.mp4",
        extension: "mp4",
        mime: "video/mp4",
        size: 2_270_000,
        created_at: 1_798_400_300,
        elapsed: 120,
        storage: "local_api",
      },
    ];

    const origCall = (window as any).mygo.call;
    (window as any).mygo.call = async (method: string, ...args: any[]) => {
      if (method === "ColabOneDesktop.OutputPreviewURL") {
        return portraitBlobUrl;
      }
      return origCall(method, ...args);
    };
  }, dramaTemplate);

  await navItem(page, "ComfyUI").click();
  await page.locator(".co-comfy-outputs-trigger").click();
  const drawer = page.locator(
    ".co-comfy-outputs-drawer-root .ant-drawer-content",
  );
  await expect(drawer).toBeVisible();

  // Open Ep 1 in the dedicated review player modal
  const deliverableCards = drawer.getByTestId("comfy-drama-deliverable-card");
  await expect(deliverableCards).toHaveCount(2);
  await deliverableCards
    .nth(0)
    .getByTestId("comfy-drama-review-play-btn")
    .click();

  const reviewModal = page.getByTestId("drama-review-player-modal");
  await expect(reviewModal).toBeVisible();

  const player = reviewModal.getByTestId("drama-review-video");
  const videoEl = reviewModal.getByTestId("drama-review-video-video");
  await expect(player).toBeVisible();
  await expect(videoEl).toBeVisible();

  // Wait for Chromium to decode genuine 480x854 portrait video metadata
  await expect
    .poll(async () =>
      videoEl.evaluate((el: HTMLVideoElement) => ({
        w: el.videoWidth,
        h: el.videoHeight,
        nativeControls: el.controls,
      })),
    )
    .toEqual({ w: 480, h: 854, nativeControls: false });

  // Portrait stage class is applied and resolution badge displays 480x854
  const stage = reviewModal.locator(".co-drama-review-stage");
  await expect(stage).toHaveClass(/is-portrait/);
  await expect(reviewModal).toContainText("480×854");

  // Crucial regression assertions:
  // 1. Video element never overflows canvas (replaces the old 872x1551px grid overflow bug)
  // 2. Non-occluding toolbar sits strictly below video canvas and stays inside stage bounds
  const boxes = await reviewModal.evaluate((root) => {
    const stageRect = root
      .querySelector(".co-drama-review-stage")!
      .getBoundingClientRect();
    const canvasRect = root
      .querySelector(".co-vp-canvas")!
      .getBoundingClientRect();
    const videoRect = root
      .querySelector(".co-vp-video")!
      .getBoundingClientRect();
    const controlsRect = root
      .querySelector(".co-vp-controls")!
      .getBoundingClientRect();
    return { stageRect, canvasRect, videoRect, controlsRect };
  });
  expect(boxes.videoRect.height).toBeLessThanOrEqual(
    boxes.canvasRect.height + 1,
  );
  expect(boxes.videoRect.bottom).toBeLessThanOrEqual(
    boxes.canvasRect.bottom + 1,
  );
  expect(boxes.controlsRect.top).toBeGreaterThanOrEqual(
    boxes.canvasRect.bottom - 1,
  );
  expect(boxes.controlsRect.bottom).toBeLessThanOrEqual(
    boxes.stageRect.bottom + 1,
  );
  expect(boxes.controlsRect.height).toBeGreaterThanOrEqual(40);

  // Playback rate popover updates playbackRate and Escape closes only the popover
  const rateBtn = reviewModal.getByTestId("drama-review-video-rate-btn");
  await rateBtn.click();
  const rateMenu = reviewModal.locator(".co-vp-rate-menu");
  await expect(rateMenu).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(rateMenu).toBeHidden();
  await expect(reviewModal).toBeVisible();

  await rateBtn.click();
  await rateMenu.getByRole("menuitemradio", { name: "1.5x" }).click();
  await expect(rateBtn).toHaveText("1.5x");
  await expect
    .poll(() =>
      videoEl.evaluate((el: HTMLVideoElement) => el.playbackRate),
    )
    .toBe(1.5);

  // Keyboard mute toggle and review shortcuts: ']' switches to Ep 2, '2' marks approved
  await page.keyboard.press("m");
  await expect
    .poll(() => videoEl.evaluate((el: HTMLVideoElement) => el.muted))
    .toBe(true);

  await page.keyboard.press("]");
  await expect(
    page.locator(".co-drama-review-title"),
  ).toContainText("顾少爷买下整条花巷");
  await page.keyboard.press("2");
  await expect(
    reviewModal.locator('[data-review-state="approved"]'),
  ).toHaveClass(/is-active/);

  // Close review modal, open intermediate clip in Output Gallery Modal, and verify Option B player there too
  await page.keyboard.press("Escape");
  await expect(reviewModal).toBeHidden();

  await drawer
    .getByTestId("comfy-drama-intermediate-card")
    .getByTestId("comfy-drama-intermediate-open-btn")
    .click();
  const interModal = page.getByTestId("drama-intermediate-modal");
  await expect(interModal).toBeVisible();
  await interModal.getByTestId("drama-intermediate-play-btn").first().click();

  const galleryModal = page.getByTestId("output-gallery-modal");
  await expect(galleryModal).toBeVisible();
  const galleryPlayer = galleryModal.getByTestId("output-gallery-video");
  const galleryVideo = galleryModal.getByTestId("output-gallery-video-video");
  await expect(galleryPlayer).toBeVisible();
  await expect
    .poll(() =>
      galleryVideo.evaluate((el: HTMLVideoElement) => el.videoHeight),
    )
    .toBe(854);

  const galleryBoxes = await galleryModal.evaluate((root) => {
    const wrapRect = root
      .querySelector(".co-gal-stage-video-wrap")!
      .getBoundingClientRect();
    const canvasRect = root
      .querySelector(".co-vp-canvas")!
      .getBoundingClientRect();
    const controlsRect = root
      .querySelector(".co-vp-controls")!
      .getBoundingClientRect();
    return { wrapRect, canvasRect, controlsRect };
  });
  expect(galleryBoxes.controlsRect.top).toBeGreaterThanOrEqual(
    galleryBoxes.canvasRect.bottom - 1,
  );
  expect(galleryBoxes.controlsRect.bottom).toBeLessThanOrEqual(
    galleryBoxes.wrapRect.bottom + 1,
  );

  // Mobile 375x667 portrait check: controls never overlap and gallery header/filmstrip never cover video
  await page.setViewportSize({ width: 375, height: 667 });
  await expect(galleryPlayer).toBeVisible();
  const mobileGalleryCheck = await galleryModal.evaluate((root) => {
    const vpRect = root.querySelector(".co-vp-root")!.getBoundingClientRect();
    const hdrRect = root
      .querySelector(".co-gal-modal-header")!
      .getBoundingClientRect();
    const leftGrp = root.querySelector(".co-vp-group-left")!;
    const rightGrp = root.querySelector(".co-vp-group-right")!;
    return {
      hdrBottom: hdrRect.bottom,
      vpTop: vpRect.top,
      leftScrollW: leftGrp.scrollWidth,
      leftClientW: leftGrp.clientWidth,
      leftRight: leftGrp.getBoundingClientRect().right,
      rightLeft: rightGrp.getBoundingClientRect().left,
    };
  });
  expect(mobileGalleryCheck.hdrBottom).toBeLessThanOrEqual(
    mobileGalleryCheck.vpTop + 2,
  );
  expect(mobileGalleryCheck.leftScrollW).toBeLessThanOrEqual(
    mobileGalleryCheck.leftClientW + 2,
  );
  expect(mobileGalleryCheck.leftRight).toBeLessThanOrEqual(
    mobileGalleryCheck.rightLeft + 2,
  );

  // Landscape 844x390 check: rate menu switches to horizontal bar and never clips at top of player
  await page.setViewportSize({ width: 844, height: 390 });
  const galleryRateBtn = galleryModal.getByTestId(
    "output-gallery-video-rate-btn",
  );
  await galleryRateBtn.click();
  const galleryRateMenu = galleryModal.locator(".co-vp-rate-menu");
  await expect(galleryRateMenu).toBeVisible();
  const landscapeRateCheck = await galleryModal.evaluate((root) => {
    const vpRect = root.querySelector(".co-vp-root")!.getBoundingClientRect();
    const menuRect = root
      .querySelector(".co-vp-rate-menu")!
      .getBoundingClientRect();
    return { vpTop: vpRect.top, menuTop: menuRect.top };
  });
  expect(landscapeRateCheck.menuTop).toBeGreaterThanOrEqual(
    landscapeRateCheck.vpTop - 2,
  );
});
