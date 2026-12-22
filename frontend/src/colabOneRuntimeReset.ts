import type { ColabOneResetPreview } from "./types";

const KIB = 1024;
const MIB = 1024 * 1024;
const GIB = 1024 * 1024 * 1024;

export function colabOneFormatResetVram(mib?: number | null): string {
  if (mib === null || mib === undefined || !Number.isFinite(mib) || mib <= 0) {
    return "0.0 GiB";
  }
  return `${(mib / 1024).toFixed(1)} GiB`;
}

export function colabOneFormatResetVramUsage(
  usedMiB?: number | null,
  totalMiB?: number | null,
): string {
  const used = colabOneFormatResetVram(usedMiB);
  if (
    totalMiB === null ||
    totalMiB === undefined ||
    !Number.isFinite(totalMiB) ||
    totalMiB <= 0
  ) {
    return used;
  }
  return `${used} / ${(totalMiB / 1024).toFixed(1)} GiB`;
}

export function colabOneFormatResetDiskBytes(bytes?: number | null): string {
  if (
    bytes === null ||
    bytes === undefined ||
    !Number.isFinite(bytes) ||
    bytes <= 0
  ) {
    return "0 B";
  }
  if (bytes >= GIB) {
    return `${(bytes / GIB).toFixed(1)} GiB`;
  }
  if (bytes >= MIB) {
    return `${(bytes / MIB).toFixed(1)} MiB`;
  }
  if (bytes >= KIB) {
    return `${(bytes / KIB).toFixed(1)} KiB`;
  }
  return `${Math.round(bytes)} B`;
}

export function colabOneEstimateResetReclaimBytes(
  preview: ColabOneResetPreview | null | undefined,
  keepOutputs: boolean,
): number {
  if (!preview) return 0;
  const base = Math.max(0, Number(preview.reclaimable_disk_bytes || 0));
  const outputs = keepOutputs
    ? 0
    : Math.max(0, Number(preview.outputs_bytes || 0));
  return base + outputs;
}

export function colabOneHasActiveResetWorkload(
  preview: ColabOneResetPreview | null | undefined,
): boolean {
  if (!preview) return false;
  return Boolean(
    preview.live_has_active_clients ||
      (preview.running_tasks_count || 0) > 0 ||
      (preview.queued_tasks_count || 0) > 0,
  );
}

export function colabOneResetRequiresUpgrade(errorMessage: string): boolean {
  const text = String(errorMessage || "").trim();
  if (!text) return false;
  const lower = text.toLowerCase();
  return (
    text.includes("立即热更新") ||
    text.includes("原地重置实例") ||
    text.includes("立即熱更新") ||
    text.includes("原地重設執行個體") ||
    text.includes("原地重設實例") ||
    text.includes("今すぐ更新") ||
    text.includes("インプレースリセット") ||
    text.includes("핫 업데이트") ||
    text.includes("제자리 초기화") ||
    lower.includes("hot update") ||
    lower.includes("in-place instance reset")
  );
}

export function colabOneFormatResetEngineLabel(
  preview: ColabOneResetPreview | null | undefined,
): string {
  const eng = String(preview?.active_engine || "").trim();
  if (!eng) return "";
  switch (eng) {
    case "llama":
      return "LLM";
    case "comfyui":
      return "ComfyUI";
    case "live_studio":
      return "Live Studio";
    case "llama+live_studio":
      return "LLM + Live Studio";
    default:
      return eng;
  }
}
