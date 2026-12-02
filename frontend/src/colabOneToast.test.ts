import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  COLABONE_Z_INDEX_TOAST_UNDER_POPUP,
  computeColabOneModelDrawerWidth,
  computeColabOneToastDuration,
  createColabOneToastManager,
  hasColabOneVisibleInteractivePopup,
  isPersistentColabOneError,
  pickColabOneTopmostOverlaySurface,
  resolveColabOneOverlayToastPlacement,
  resolveColabOneToastHorizontalBounds,
  resolveColabOneToastText,
} from "./colabOneToast";
import { COLABONE_Z_INDEX_POPOVER } from "./colabOneTheme";

describe("ColabOne toast duration & classification", () => {
  it("classifies persistent connectivity errors separately from one-shot action errors", () => {
    expect(isPersistentColabOneError("Failed to fetch")).toBe(true);
    expect(isPersistentColabOneError("WebSocket connection was lost")).toBe(
      true,
    );
    expect(
      isPersistentColabOneError(
        "连接检查失败：ConnectionError。客户端会自动重试，请检查网络连接。",
      ),
    ).toBe(true);
    expect(
      isPersistentColabOneError(
        "本地加密凭据库读写失败：Access is denied.。请检查本机目录权限或安全软件拦截，客户端会自动重试。",
      ),
    ).toBe(true);
    expect(
      isPersistentColabOneError("Google 授权已失效，请在设置中重新登录"),
    ).toBe(true);
    expect(isPersistentColabOneError("mygo: runtime not found")).toBe(true);

    expect(
      isPersistentColabOneError(
        "API 配置无效：请填写公网 HTTPS 固定域名，并粘贴有效的 Cloudflare Tunnel 安装命令或 Token",
      ),
    ).toBe(false);
    expect(isPersistentColabOneError("Error: 请先完成 Google 登录")).toBe(
      false,
    );
    expect(isPersistentColabOneError("服务返回 HTTP 403，请检查授权和配置")).toBe(
      false,
    );
    expect(isPersistentColabOneError("")).toBe(false);
  });

  it("scales reading duration by severity and message length within safe bounds", () => {
    const shortSuccess = computeColabOneToastDuration("success", "已复制");
    const shortError = computeColabOneToastDuration("error", "请先登录");
    const longApiError = computeColabOneToastDuration(
      "error",
      "API 配置无效：请填写公网 HTTPS 固定域名，并粘贴有效的 Cloudflare Tunnel 安装命令或 Token",
    );
    const hugeError = computeColabOneToastDuration("error", "x".repeat(500));

    expect(shortSuccess).toBe(3200);
    expect(shortError).toBe(6000);
    expect(longApiError).toBeGreaterThan(shortError);
    expect(longApiError).toBeLessThan(10000);
    expect(hugeError).toBe(10000);
  });
});

describe("ColabOne toast manager lifecycle", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-20T12:00:00Z"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("auto-dismisses after duration and invokes onDismiss once", () => {
    const manager = createColabOneToastManager({
      now: () => Date.now(),
    });
    const onDismiss = vi.fn();

    const id = manager.push({
      kind: "error",
      message: "API 配置无效",
      durationMs: 6500,
      onDismiss,
    });
    expect(id).not.toBeNull();
    expect(manager.items.value).toHaveLength(1);

    vi.advanceTimersByTime(6499);
    expect(manager.items.value).toHaveLength(1);
    expect(onDismiss).not.toHaveBeenCalled();

    vi.advanceTimersByTime(1);
    expect(manager.items.value).toHaveLength(0);
    expect(onDismiss).toHaveBeenCalledTimes(1);

    // Extra dismiss calls are idempotent
    manager.dismiss(id!);
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("pauses countdown on hover/focus and resumes with exact remaining time", () => {
    const manager = createColabOneToastManager({
      now: () => Date.now(),
    });
    const id = manager.push({
      kind: "error",
      message: "请填写固定域名",
      durationMs: 6000,
    })!;

    vi.advanceTimersByTime(2200);
    manager.pause(id);
    expect(manager.items.value[0].paused).toBe(true);
    expect(manager.items.value[0].remainingMs).toBe(3800);

    // Stays visible indefinitely while paused
    vi.advanceTimersByTime(30000);
    expect(manager.items.value).toHaveLength(1);

    manager.resume(id);
    expect(manager.items.value[0].paused).toBe(false);

    vi.advanceTimersByTime(3799);
    expect(manager.items.value).toHaveLength(1);

    vi.advanceTimersByTime(1);
    expect(manager.items.value).toHaveLength(0);
  });

  it("deduplicates matching keys by bumping revision and resetting countdown", () => {
    const manager = createColabOneToastManager({
      now: () => Date.now(),
    });
    const firstId = manager.push({
      kind: "error",
      message: "API 配置无效",
      dedupeKey: "api-invalid",
      durationMs: 6000,
    })!;

    vi.advanceTimersByTime(4000);
    const secondId = manager.push({
      kind: "error",
      message: "API 配置无效",
      dedupeKey: "api-invalid",
      durationMs: 6000,
    })!;

    expect(secondId).toBe(firstId);
    expect(manager.items.value).toHaveLength(1);
    expect(manager.items.value[0].revision).toBe(2);

    // Original timer would have expired at +2000ms; refreshed timer lasts full 6000ms
    vi.advanceTimersByTime(5999);
    expect(manager.items.value).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(manager.items.value).toHaveLength(0);
  });

  it("respects maxVisible while preserving paused toasts and supports group dismissal", () => {
    const manager = createColabOneToastManager({
      maxVisible: 2,
      now: () => Date.now(),
    });
    const id1 = manager.push({
      kind: "error",
      message: "第一个错误",
      group: "state-error",
      durationMs: 8000,
    })!;
    manager.pause(id1);

    const id2 = manager.push({
      kind: "error",
      message: "第二个错误",
      group: "action-error",
      durationMs: 8000,
    })!;

    const id3 = manager.push({
      kind: "success",
      message: "第三个提示",
      durationMs: 4000,
    })!;

    // id1 is paused so id2 (oldest non-paused) was evicted
    expect(manager.items.value.map((item) => item.id)).toEqual([id1, id3]);
    expect(id2).toBeGreaterThan(0);

    manager.dismissGroup("state-error");
    expect(manager.items.value.map((item) => item.id)).toEqual([id3]);
  });

  it("keeps a paused duplicate toast paused on refresh and resumes for full refreshed duration", () => {
    const manager = createColabOneToastManager({
      now: () => Date.now(),
    });
    const id = manager.push({
      kind: "error",
      message: "API 配置无效",
      dedupeKey: "api-invalid",
      durationMs: 6000,
    })!;

    vi.advanceTimersByTime(3500);
    manager.pause(id);
    expect(manager.items.value[0].remainingMs).toBe(2500);

    // Duplicate error fires while user is hovering the toast
    manager.push({
      kind: "error",
      message: "API 配置无效",
      dedupeKey: "api-invalid",
      durationMs: 6000,
    });
    expect(manager.items.value[0].paused).toBe(true);
    expect(manager.items.value[0].revision).toBe(2);
    expect(manager.items.value[0].remainingMs).toBe(6000);

    // Must not expire while still paused
    vi.advanceTimersByTime(15000);
    expect(manager.items.value).toHaveLength(1);

    // Resuming runs the full refreshed 6000ms window
    manager.resume(id);
    vi.advanceTimersByTime(5999);
    expect(manager.items.value).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(manager.items.value).toHaveLength(0);
  });

  it("ignores blank messages safely without inserting empty toasts", () => {
    const manager = createColabOneToastManager({
      now: () => Date.now(),
    });
    expect(manager.push({ kind: "error", message: "   " })).toBeNull();
    expect(
      manager.push({ kind: "info", resolveText: () => "\n\t " }),
    ).toBeNull();
    expect(manager.items.value).toHaveLength(0);
  });

  it("resolves live reactive text getters for dynamic locale switching", () => {
    const manager = createColabOneToastManager({
      now: () => Date.now(),
    });
    let lang = "en";
    manager.push({
      kind: "error",
      dedupeKey: "live-err",
      resolveText: () => (lang === "en" ? "Sign in first" : "请先登录"),
      durationMs: 6000,
    });

    expect(resolveColabOneToastText(manager.items.value[0])).toBe(
      "Sign in first",
    );
    lang = "zh";
    expect(resolveColabOneToastText(manager.items.value[0])).toBe("请先登录");
  });
});

describe("ColabOne toast horizontal bounds & drawer centering", () => {
  it("computes ModelDrawer width consistently across wide, medium, and mobile phone viewports", () => {
    expect(computeColabOneModelDrawerWidth(1280)).toBe(720);
    expect(computeColabOneModelDrawerWidth(1000)).toBe(720);
    expect(computeColabOneModelDrawerWidth(768)).toBe(720);
    expect(computeColabOneModelDrawerWidth(600)).toBe(552);
    expect(computeColabOneModelDrawerWidth(440)).toBe(440);
    expect(computeColabOneModelDrawerWidth(428)).toBe(428);
    expect(computeColabOneModelDrawerWidth(390)).toBe(390);
    expect(computeColabOneModelDrawerWidth(340)).toBe(340);
  });

  it("centers toasts within the right-hand ModelDrawer region when open", () => {
    // 1280px viewport, 720px drawer at [560, 1280] -> leftOffset=560, rightOffset=0
    expect(
      resolveColabOneToastHorizontalBounds({
        viewportWidth: 1280,
        modelDrawerOpen: true,
        inlineLogDrawerOpen: false,
        inlineLogDrawerWidthPx: 420,
      }),
    ).toEqual({ leftOffsetPx: 560, rightOffsetPx: 0 });

    // Even if inline LogDrawer is open behind the backdrop, ModelDrawer takes precedence
    expect(
      resolveColabOneToastHorizontalBounds({
        viewportWidth: 1280,
        modelDrawerOpen: true,
        inlineLogDrawerOpen: true,
        inlineLogDrawerWidthPx: 420,
      }),
    ).toEqual({ leftOffsetPx: 560, rightOffsetPx: 0 });

    // Narrow 600px viewport -> drawer width 552px at [48, 600]
    expect(
      resolveColabOneToastHorizontalBounds({
        viewportWidth: 600,
        modelDrawerOpen: true,
        inlineLogDrawerOpen: false,
        inlineLogDrawerWidthPx: 0,
      }),
    ).toEqual({ leftOffsetPx: 48, rightOffsetPx: 0 });

    // Ultra-narrow viewport clamps cleanly without negative offset
    expect(
      resolveColabOneToastHorizontalBounds({
        viewportWidth: 340,
        modelDrawerOpen: true,
        inlineLogDrawerOpen: false,
        inlineLogDrawerWidthPx: 0,
      }),
    ).toEqual({ leftOffsetPx: 0, rightOffsetPx: 0 });
  });

  it("centers toasts over the main workspace when ModelDrawer is closed", () => {
    expect(
      resolveColabOneToastHorizontalBounds({
        viewportWidth: 1280,
        modelDrawerOpen: false,
        inlineLogDrawerOpen: false,
        inlineLogDrawerWidthPx: 420,
      }),
    ).toEqual({ leftOffsetPx: 0, rightOffsetPx: 0 });

    expect(
      resolveColabOneToastHorizontalBounds({
        viewportWidth: 1280,
        modelDrawerOpen: false,
        inlineLogDrawerOpen: true,
        inlineLogDrawerWidthPx: 420,
      }),
    ).toEqual({ leftOffsetPx: 0, rightOffsetPx: 420 });
  });

  it("prioritizes a centered foreground modal over a right-docked drawer behind it", () => {
    const winner = pickColabOneTopmostOverlaySurface([
      {
        kind: "drawer",
        zIndex: 1010,
        domOrder: 0,
        left: 560,
        right: 1280,
        top: 0,
        bottom: 800,
        headerBottom: 56,
      },
      {
        kind: "modal",
        zIndex: 1050,
        domOrder: 1,
        left: 320,
        right: 960,
        top: 120,
        bottom: 680,
        headerBottom: 172,
      },
    ]);
    expect(winner?.kind).toBe("modal");
    expect(
      resolveColabOneOverlayToastPlacement({
        surface: winner!,
        viewportWidth: 1280,
        viewportHeight: 800,
      }),
    ).toEqual({
      leftOffsetPx: 320,
      rightOffsetPx: 320,
      topOffsetPx: 182,
    });
  });

  it("uses DOM stacking order to break ties between overlays with identical z-index", () => {
    const winner = pickColabOneTopmostOverlaySurface([
      {
        kind: "modal",
        zIndex: 1050,
        domOrder: 0,
        left: 150,
        right: 1130,
        top: 60,
        bottom: 740,
      },
      {
        kind: "modal",
        zIndex: 1050,
        domOrder: 1,
        left: 320,
        right: 960,
        top: 140,
        bottom: 620,
        headerBottom: 194,
      },
    ]);
    expect(winner?.left).toBe(320);
    expect(
      resolveColabOneOverlayToastPlacement({
        surface: winner!,
        viewportWidth: 1280,
        viewportHeight: 800,
      }),
    ).toEqual({
      leftOffsetPx: 320,
      rightOffsetPx: 320,
      topOffsetPx: 204,
    });
  });

  it("keeps narrow confirmation dialogs centered without crushing toast width", () => {
    const placement = resolveColabOneOverlayToastPlacement({
      surface: {
        kind: "modal",
        zIndex: 1150,
        domOrder: 0,
        left: 520,
        right: 760, // 240px wide centered at x=640
        top: 260,
        bottom: 520,
      },
      viewportWidth: 1280,
      viewportHeight: 800,
    });
    // Centered at 640 with half-width 180 -> [460, 820]
    expect(placement.leftOffsetPx).toBe(460);
    expect(placement.rightOffsetPx).toBe(460);
    expect(placement.topOffsetPx).toBe(274);
  });

  it("ignores stale out-of-bounds headerBottom and clamps fullscreen mobile modal placement cleanly", () => {
    const placement = resolveColabOneOverlayToastPlacement({
      surface: {
        kind: "modal",
        zIndex: 1060,
        domOrder: 0,
        left: 0,
        right: 390,
        top: 0,
        bottom: 844,
        headerBottom: -12, // header transformed off-screen during immersive hide
      },
      viewportWidth: 390,
      viewportHeight: 844,
    });
    expect(placement).toEqual({
      leftOffsetPx: 0,
      rightOffsetPx: 0,
      topOffsetPx: 14,
    });
  });

  it("detects visible interactive popups so passive toasts yield below open menus without blocking clicks", () => {
    expect(COLABONE_Z_INDEX_TOAST_UNDER_POPUP).toBeGreaterThan(1160);
    expect(COLABONE_Z_INDEX_TOAST_UNDER_POPUP).toBeLessThan(
      COLABONE_Z_INDEX_POPOVER,
    );

    type FakePopupNode = {
      className: string;
      attrs?: Record<string, string>;
      style?: Partial<CSSStyleDeclaration>;
    };

    const makeEnv = (nodes: FakePopupNode[]) => {
      const elements = nodes.map((n) => ({
        className: n.className,
        getAttribute: (name: string) => n.attrs?.[name] ?? null,
        __style: {
          display: "block",
          visibility: "visible",
          pointerEvents: "auto",
          opacity: "1",
          ...(n.style ?? {}),
        },
      }));
      const doc = {
        querySelectorAll: () => elements,
      } as unknown as Document;
      const win = {
        getComputedStyle: (el: { __style: Partial<CSSStyleDeclaration> }) =>
          el.__style as CSSStyleDeclaration,
      } as unknown as Window;
      return { doc, win };
    };

    // No open interactive popups
    const emptyEnv = makeEnv([]);
    expect(
      hasColabOneVisibleInteractivePopup(emptyEnv.doc, emptyEnv.win),
    ).toBe(false);

    // Hidden, leaving, display:none, pointer-events:none, and Safari-inert popups are ignored
    const hiddenEnv = makeEnv([
      { className: "ant-popover ant-popover-hidden" },
      { className: "ant-popover ant-zoom-big-leave ant-zoom-big-leave-active" },
      { className: "ant-select-dropdown ant-select-dropdown-hidden" },
      { className: "ant-dropdown", style: { display: "none" } },
      { className: "ant-picker-dropdown", style: { pointerEvents: "none" } },
      {
        className: "ant-popover",
        attrs: { "data-co-safari-inert-popup": "1" },
      },
      { className: "ant-popover", style: { opacity: "0" } },
    ]);
    expect(
      hasColabOneVisibleInteractivePopup(hiddenEnv.doc, hiddenEnv.win),
    ).toBe(false);

    // Open Popover / Popconfirm / Select / Dropdown immediately yields toasts
    for (const cls of [
      "ant-popover co-comfy-drawer-more-popover",
      "ant-popover ant-popconfirm",
      "ant-select-dropdown",
      "ant-dropdown",
      "ant-picker-dropdown",
    ]) {
      const env = makeEnv([{ className: cls }]);
      expect(hasColabOneVisibleInteractivePopup(env.doc, env.win)).toBe(true);
    }

    // Frame-0 entering animation (opacity: 0 during enter-prepare/enter) still yields immediately
    const enteringEnv = makeEnv([
      {
        className: "ant-popover ant-zoom-big-enter ant-zoom-big-enter-prepare",
        style: { opacity: "0" },
      },
    ]);
    expect(
      hasColabOneVisibleInteractivePopup(enteringEnv.doc, enteringEnv.win),
    ).toBe(true);
  });
});
