import {
  COLABONE_DEFAULT_GPU,
  type ColabOneOneShotWorkflowState,
  type ColabOneOperation,
} from "./types";

export type ColabOneOneShotBlockReason =
  | ""
  | "active_one_shot"
  | "operation_busy"
  | "uploading"
  | "submitting";

export function isColabOneOneShotActive(
  oneShot: ColabOneOneShotWorkflowState | null | undefined,
): boolean {
  if (!oneShot) return false;
  return (
    oneShot.state === "waiting_gpu" ||
    oneShot.state === "mounting_drive" ||
    oneShot.state === "uploading" ||
    oneShot.state === "submitting"
  );
}

export function isColabOneOneShotFailed(
  oneShot: ColabOneOneShotWorkflowState | null | undefined,
): boolean {
  return Boolean(oneShot && oneShot.state === "failed" && oneShot.error);
}

export function isHostRuntimeStartAttachable(
  op: ColabOneOperation | null | undefined,
): boolean {
  if (!op) return false;
  if (op.kind !== "runtime_start") return false;
  if (op.cancelling) return false;
  if (String(op.share_id || "").trim() !== "") return false;
  return true;
}

export function canCancelHostGpuStartForOneShot(
  op: ColabOneOperation | null | undefined,
): boolean {
  return Boolean(isHostRuntimeStartAttachable(op) && op?.cancellable);
}

export function resolveColabOneOneShotTargetGpu(opts: {
  operation: ColabOneOperation | null | undefined;
  defaultGpu: string | null | undefined;
  oneShot?: ColabOneOneShotWorkflowState | null;
}): string {
  const activeOneShotGpu = String(opts.oneShot?.target_gpu || "").trim();
  if (activeOneShotGpu && isColabOneOneShotActive(opts.oneShot)) {
    return activeOneShotGpu;
  }
  if (isHostRuntimeStartAttachable(opts.operation)) {
    const opGpu = String(opts.operation?.gpu || "").trim();
    if (opGpu) return opGpu;
  }
  const fallback = String(opts.defaultGpu || "").trim();
  return fallback || COLABONE_DEFAULT_GPU;
}

export function shouldShowColabOneOneShotButton(opts: {
  isShareMode: boolean;
  gpuReady: boolean;
  isExternalApiMode: boolean;
  hasSelectedWorkflow: boolean;
}): boolean {
  return (
    !opts.isShareMode &&
    !opts.gpuReady &&
    !opts.isExternalApiMode &&
    opts.hasSelectedWorkflow
  );
}

export function evaluateColabOneOneShotAvailability(opts: {
  isShareMode: boolean;
  gpuReady: boolean;
  isExternalApiMode: boolean;
  hasSelectedWorkflow: boolean;
  oneShot: ColabOneOneShotWorkflowState | null | undefined;
  operation: ColabOneOperation | null | undefined;
  submitting: boolean;
  uploading: boolean;
}): {
  canClick: boolean;
  blockReason: ColabOneOneShotBlockReason;
  attachingToStartingGpu: boolean;
} {
  const attaching = isHostRuntimeStartAttachable(opts.operation);
  if (
    !shouldShowColabOneOneShotButton({
      isShareMode: opts.isShareMode,
      gpuReady: opts.gpuReady,
      isExternalApiMode: opts.isExternalApiMode,
      hasSelectedWorkflow: opts.hasSelectedWorkflow,
    })
  ) {
    return { canClick: false, blockReason: "", attachingToStartingGpu: false };
  }
  if (opts.submitting) {
    return {
      canClick: false,
      blockReason: "submitting",
      attachingToStartingGpu: attaching,
    };
  }
  if (opts.uploading) {
    return {
      canClick: false,
      blockReason: "uploading",
      attachingToStartingGpu: attaching,
    };
  }
  if (isColabOneOneShotActive(opts.oneShot)) {
    return {
      canClick: false,
      blockReason: "active_one_shot",
      attachingToStartingGpu: attaching,
    };
  }
  if (opts.operation && !attaching) {
    return {
      canClick: false,
      blockReason: "operation_busy",
      attachingToStartingGpu: false,
    };
  }
  return {
    canClick: true,
    blockReason: "",
    attachingToStartingGpu: attaching,
  };
}
