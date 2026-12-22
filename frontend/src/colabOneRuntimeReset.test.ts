import appVueSource from "./App.vue?raw";
import { describe, expect, it } from "vitest";
import {
  colabOneEstimateResetReclaimBytes,
  colabOneFormatResetDiskBytes,
  colabOneFormatResetEngineLabel,
  colabOneFormatResetVram,
  colabOneFormatResetVramUsage,
  colabOneHasActiveResetWorkload,
  colabOneResetRequiresUpgrade,
} from "./colabOneRuntimeReset";
import { translateColabOneBackendText } from "./i18n/backendMessages";
import type { ColabOneLocale } from "./i18n/flags";
import type { ColabOneResetPreview } from "./types";

const ALL_LOCALES: ColabOneLocale[] = [
  "zh-CN",
  "en-US",
  "zh-TW",
  "zh-HK",
  "ja-JP",
  "ko-KR",
];

describe("colabOneRuntimeReset helpers", () => {
  it("formats VRAM and disk byte figures cleanly", () => {
    expect(colabOneFormatResetVram(0)).toBe("0.0 GiB");
    expect(colabOneFormatResetVram(null)).toBe("0.0 GiB");
    expect(colabOneFormatResetVram(40960)).toBe("40.0 GiB");
    expect(colabOneFormatResetVramUsage(24576, 81920)).toBe("24.0 GiB / 80.0 GiB");
    expect(colabOneFormatResetVramUsage(1024, 0)).toBe("1.0 GiB");

    expect(colabOneFormatResetDiskBytes(0)).toBe("0 B");
    expect(colabOneFormatResetDiskBytes(512)).toBe("512 B");
    expect(colabOneFormatResetDiskBytes(2048)).toBe("2.0 KiB");
    expect(colabOneFormatResetDiskBytes(5 * 1024 * 1024)).toBe("5.0 MiB");
    expect(colabOneFormatResetDiskBytes(52.5 * 1024 * 1024 * 1024)).toBe("52.5 GiB");
  });

  it("estimates reclaimable bytes based on keepOutputs option", () => {
    const preview: ColabOneResetPreview = {
      endpoint: "m-s-demo",
      reclaimable_disk_bytes: 50 * 1024 ** 3,
      outputs_bytes: 2 * 1024 ** 3,
      outputs_count: 4,
      unsaved_outputs_count: 2,
    };
    expect(colabOneEstimateResetReclaimBytes(preview, false)).toBe(52 * 1024 ** 3);
    expect(colabOneEstimateResetReclaimBytes(preview, true)).toBe(50 * 1024 ** 3);
    expect(colabOneEstimateResetReclaimBytes(null, false)).toBe(0);
  });

  it("detects active workloads, engine labels, and hot-upgrade hints in all 6 locales", () => {
    expect(colabOneHasActiveResetWorkload(null)).toBe(false);
    expect(
      colabOneHasActiveResetWorkload({
        endpoint: "m-s-1",
        running_tasks_count: 0,
        queued_tasks_count: 0,
        live_has_active_clients: false,
      }),
    ).toBe(false);
    expect(
      colabOneHasActiveResetWorkload({
        endpoint: "m-s-1",
        running_tasks_count: 1,
      }),
    ).toBe(true);
    expect(
      colabOneHasActiveResetWorkload({
        endpoint: "m-s-1",
        live_has_active_clients: true,
      }),
    ).toBe(true);

    expect(colabOneFormatResetEngineLabel({ endpoint: "m-s-1", active_engine: "llama" })).toBe("LLM");
    expect(colabOneFormatResetEngineLabel({ endpoint: "m-s-1", active_engine: "comfyui" })).toBe("ComfyUI");
    expect(
      colabOneFormatResetEngineLabel({ endpoint: "m-s-1", active_engine: "llama+live_studio" }),
    ).toBe("LLM + Live Studio");

    const upgradeRaw =
      "当前远端服务版本暂不支持原地重置实例，请先点击顶部「立即热更新」升级远端服务后再试";
    for (const locale of ALL_LOCALES) {
      const localized = translateColabOneBackendText(upgradeRaw, locale);
      expect(colabOneResetRequiresUpgrade(localized)).toBe(true);
    }
    expect(colabOneResetRequiresUpgrade("网络连接失败")).toBe(false);
  });

  it("localizes all dynamic reset activity logs cleanly across 6 locales without CJK leaks or arrows", () => {
    const samples = [
      "重置远端实例 m-s-demo123",
      "正在重置远端实例 m-s-demo123（保留 GPU 租约，卸载显存并清理模型与环境缓存）",
      "远端实例重置完成：显存由 40.0 GiB 降至 0.0 GiB，释放磁盘 50.0 GiB，GPU 实例保持在线",
      "重置提示：部分远端任务停止超时，已强制继续清理",
      "重置提示：停止推理引擎时出现异常：RuntimeError",
      "重置已完成，但刷新远端状态失败：目标实例未由当前客户端托管或已释放",
    ];
    for (const raw of samples) {
      for (const locale of ALL_LOCALES) {
        const out = translateColabOneBackendText(raw, locale);
        expect(out).not.toContain("\u2192");
        if (locale !== "zh-CN") {
          expect(out).not.toBe(raw);
        }
        if (locale === "en-US" || locale === "ko-KR") {
          expect(out).not.toMatch(/[\u4e00-\u9fff]/);
        }
        if (locale === "zh-TW") {
          expect(out).not.toContain("顯存");
        }
      }
    }
    expect(translateColabOneBackendText("重置远端实例 m-s-1", "zh-TW")).toContain("執行個體");
    expect(translateColabOneBackendText("重置远端实例 m-s-1", "zh-HK")).toContain("實例");
    expect(
      translateColabOneBackendText(
        "远端实例重置完成：显存由 40.0 GiB 降至 0.0 GiB，释放磁盘 50.0 GiB，GPU 实例保持在线",
        "zh-TW",
      ),
    ).toContain("顯示卡記憶體");
  });

  it("wires reset button, safeguard buttons, snapshotLoaded guard, and default keep_outputs=false in App.vue", () => {
    const src = appVueSource;
    expect(src).toContain('data-testid="reset-instance-btn"');
    expect(src).toContain(':data-testid="`reset-instance-btn-${inst.id}`"');
    expect(src).toContain('data-testid="reset-instance-modal"');
    expect(src).toContain('data-testid="reset-open-gallery-btn"');
    expect(src).toContain('data-testid="reset-sync-drive-btn"');
    expect(src).toContain('data-testid="reset-keep-outputs-checkbox"');
    expect(src).toContain('data-testid="reset-confirm-btn"');
    expect(src).toContain("const resetKeepOutputs = ref(false);");
    expect(src).toContain("[() => snapshotLoaded.value, () => state.value.last_reset?.id || \"\"]");
    expect(src).toContain("resetCanUpgradeFromModal");
    expect(src).toContain('v-if="!resetPreview.share_id"');
    expect(src).toContain("(!inst.active || state.runtime.state === 'ready')");
    expect(src).toContain("!!state.runtime.resetting");
    expect(src).toContain("const sessionSeq = resetPreviewSeq;");
  });
});
