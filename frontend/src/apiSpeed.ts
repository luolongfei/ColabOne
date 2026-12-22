import { colabOneLocaleCode, t } from "./i18n";
import type { PublicAPIRequestMetric, PublicAPIStatus } from "./types";

export function formatTokenSpeed(
  tps?: number | null,
  estimated = false,
): string {
  if (typeof tps !== "number" || !Number.isFinite(tps) || tps <= 0) {
    return "—";
  }
  const rounded = tps >= 100 ? tps.toFixed(0) : tps.toFixed(1);
  return `${estimated ? "≈" : ""}${rounded} tokens/s`;
}

export function formatDurationMs(ms?: number | null): string {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) {
    return "—";
  }
  if (ms < 1000) {
    return `${Math.round(ms)}ms`;
  }
  return `${(ms / 1000).toFixed(2)}s`;
}

export function formatTokenCount(count?: number | null): string {
  if (typeof count !== "number" || !Number.isFinite(count) || count < 0) {
    return "0";
  }
  return Math.round(count).toLocaleString("en-US");
}

export function formatRequestClock(epochSeconds?: number | null): string {
  if (
    typeof epochSeconds !== "number" ||
    !Number.isFinite(epochSeconds) ||
    epochSeconds <= 0
  ) {
    return "--:--:--";
  }
  const date = new Date(epochSeconds * 1000);
  if (Number.isNaN(date.getTime())) {
    return "--:--:--";
  }
  return date.toLocaleTimeString(
    colabOneLocaleCode.value,
    {
      hour12: false,
    },
  );
}

export function requestKindLabel(kind: PublicAPIRequestMetric["kind"]): string {
  switch (kind) {
    case "responses":
      return "Responses";
    case "messages":
      return "Messages";
    case "compact":
      return "Compact";
    default:
      return "Chat";
  }
}

export function requestStateLabel(
  state: PublicAPIRequestMetric["state"],
): string {
  switch (state) {
    case "queued":
      return t("api.stateQueued");
    case "running":
      return t("api.stateRunning");
    case "completed":
      return t("api.stateCompleted");
    case "cancelled":
      return t("api.stateCancelled");
    case "failed":
      return t("api.stateFailed");
    default:
      return state;
  }
}

export function resolveSpeedSummary(api?: PublicAPIStatus | null): {
  live: boolean;
  latestTps: number | null;
  latestEstimated: boolean;
  aggregateTps: number | null;
  aggregateEstimated: boolean;
  activeCount: number;
  queuedCount: number;
  maxParallel: number;
  maxQueue: number;
  avgTps: number | null;
  completedWithSpeedCount: number;
  activeRequest: PublicAPIRequestMetric | null;
} {
  const recent = api?.recent_requests || [];
  const runningRequests = recent.filter((r) => r.state === "running");
  const runningWithSpeed = runningRequests.filter(
    (r) =>
      typeof r.tokens_per_second === "number" &&
      Number.isFinite(r.tokens_per_second) &&
      r.tokens_per_second > 0,
  );
  const activeRequest = runningWithSpeed[0] || runningRequests[0] || null;
  const activeCount = Math.max(api?.active || 0, runningRequests.length);
  const queuedCount = Math.max(
    api?.queued || 0,
    recent.filter((r) => r.state === "queued").length,
  );
  const maxParallel =
    typeof api?.max_parallel === "number" && api.max_parallel >= 1
      ? Math.round(api.max_parallel)
      : 1;
  const maxQueue =
    typeof api?.max_queue === "number" && api.max_queue >= 1
      ? Math.round(api.max_queue)
      : 32;
  const runningSpeeds = runningWithSpeed.map((r) => r.tokens_per_second as number);
  const computedAggregate =
    runningSpeeds.length > 0
      ? Number(runningSpeeds.reduce((acc, v) => acc + v, 0).toFixed(1))
      : null;
  const aggregateTps =
    typeof api?.aggregate_tokens_per_second === "number" &&
    api.aggregate_tokens_per_second > 0
      ? api.aggregate_tokens_per_second
      : computedAggregate;
  const aggregateEstimated = runningWithSpeed.some((r) => !!r.estimated);
  const completedWithSpeed = recent.filter(
    (r) =>
      r.state === "completed" &&
      typeof r.tokens_per_second === "number" &&
      r.tokens_per_second > 0,
  );
  const computedAvg =
    completedWithSpeed.length > 0
      ? Number(
          (
            completedWithSpeed.reduce(
              (acc, r) => acc + (r.tokens_per_second || 0),
              0,
            ) / completedWithSpeed.length
          ).toFixed(1),
        )
      : null;
  const avgTps =
    typeof api?.avg_tokens_per_second === "number" &&
    api.avg_tokens_per_second > 0
      ? api.avg_tokens_per_second
      : computedAvg;
  if (
    activeRequest &&
    typeof activeRequest.tokens_per_second === "number" &&
    activeRequest.tokens_per_second > 0
  ) {
    return {
      live: true,
      latestTps: activeRequest.tokens_per_second,
      latestEstimated: !!activeRequest.estimated,
      aggregateTps,
      aggregateEstimated,
      activeCount,
      queuedCount,
      maxParallel,
      maxQueue,
      avgTps,
      completedWithSpeedCount: completedWithSpeed.length,
      activeRequest,
    };
  }
  const latestCompleted = completedWithSpeed[0] || null;
  const latestTps =
    latestCompleted?.tokens_per_second ??
    (typeof api?.last_tokens_per_second === "number" &&
    api.last_tokens_per_second > 0
      ? api.last_tokens_per_second
      : null);
  return {
    live: activeCount > 0,
    latestTps,
    latestEstimated: !!latestCompleted?.estimated,
    aggregateTps,
    aggregateEstimated,
    activeCount,
    queuedCount,
    maxParallel,
    maxQueue,
    avgTps,
    completedWithSpeedCount: completedWithSpeed.length,
    activeRequest,
  };
}
