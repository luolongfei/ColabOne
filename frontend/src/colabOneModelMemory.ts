import { t } from "./i18n";
import { isColabOneAuxiliaryModel } from "./modelCompatibility";
import { isModelActiveInVram } from "./modelLibrary";
import type {
  ColabOneEngineChoice,
  ColabOneHubRepoMeta,
  ColabOneKvCacheChoice,
  ColabOneLastModelDeploy,
  ColabOneModelDeployOptions,
  ColabOneSnapshot,
  ColabOneSpeculativeChoice,
  CommonRepo,
  ModelSpec,
  RuntimeStatus,
} from "./types";

export interface ColabOneResolvedLastDeploy {
  deploy: ColabOneLastModelDeploy;
  model: ModelSpec;
  options: ColabOneModelDeployOptions;
}

export interface ColabOneDeploySpecChip {
  key: "ctx_temp" | "engine" | "spec" | "kv" | "parallel";
  label: string;
  color?: string;
  mono?: boolean;
}

function clampTemperature(raw: unknown, fallback: number): number {
  const num = Number(raw);
  if (!Number.isFinite(num) || num < 0 || num > 2) return fallback;
  return Math.round(num * 10) / 10;
}

function clampContextLength(raw: unknown, fallback: number): number {
  const num = Number(raw);
  if (!Number.isFinite(num) || num < 512 || num > 1048576) return fallback;
  return Math.round(num);
}

function clampParallelSlots(raw: unknown, fallback: number): number {
  const num = Number(raw);
  if (!Number.isFinite(num) || num < 0 || num > 64) return fallback;
  return Math.round(num);
}

function normalizeEngine(
  raw: unknown,
  fallback: ColabOneEngineChoice,
): ColabOneEngineChoice {
  const s = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  if (
    s === "auto" ||
    s === "seppia" ||
    s === "strata" ||
    s === "sglang" ||
    s === "llama_cpp"
  ) {
    return s;
  }
  return fallback;
}

function normalizeSpec(
  raw: unknown,
  fallback: ColabOneSpeculativeChoice,
): ColabOneSpeculativeChoice {
  const s = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  if (s === "auto" || s === "dflash2" || s === "mtp" || s === "off") {
    return s;
  }
  return fallback;
}

function normalizeKv(
  raw: unknown,
  fallback: ColabOneKvCacheChoice,
): ColabOneKvCacheChoice {
  const s = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  if (
    s === "auto" ||
    s === "bf16" ||
    s === "q8_0" ||
    s === "seal4" ||
    s === "seal3" ||
    s === "seal2" ||
    s === "q4_0"
  ) {
    return s;
  }
  return fallback;
}

/**
 * Resolves effective deploy options for a model in priority order:
 * in-memory draft -> live active_options -> persisted model.saved_options -> model defaults.
 */
export function resolveColabOneModelDeployOptions(
  model: ModelSpec,
  activeOptions?: RuntimeStatus["active_options"] | null,
  draftOptions?: Partial<ColabOneModelDeployOptions> | null,
): ColabOneModelDeployOptions {
  const base: ColabOneModelDeployOptions = {
    context_length: clampContextLength(model.context_length, 8192),
    temperature: clampTemperature(model.temperature, 0.7),
    engine: normalizeEngine(model.engine, "auto"),
    speculative_mode: normalizeSpec(model.speculative_mode, "auto"),
    kv_cache_mode: normalizeKv(model.kv_cache_mode, "auto"),
    parallel_slots: clampParallelSlots(model.parallel_slots, 0),
  };
  const layers: Array<Partial<ColabOneModelDeployOptions> | null | undefined> = [
    model.saved_options,
    activeOptions,
    draftOptions,
  ];
  for (const layer of layers) {
    if (!layer) continue;
    if (layer.context_length !== undefined) {
      base.context_length = clampContextLength(
        layer.context_length,
        base.context_length,
      );
    }
    if (layer.temperature !== undefined) {
      base.temperature = clampTemperature(layer.temperature, base.temperature);
    }
    if (layer.engine !== undefined) {
      base.engine = normalizeEngine(layer.engine, base.engine);
    }
    if (layer.speculative_mode !== undefined) {
      base.speculative_mode = normalizeSpec(
        layer.speculative_mode,
        base.speculative_mode,
      );
    }
    if (layer.kv_cache_mode !== undefined) {
      base.kv_cache_mode = normalizeKv(layer.kv_cache_mode, base.kv_cache_mode);
    }
    if (layer.parallel_slots !== undefined) {
      base.parallel_slots = clampParallelSlots(
        layer.parallel_slots,
        base.parallel_slots,
      );
    }
  }
  return base;
}

export function areColabOneDeployOptionsEqual(
  a: ColabOneModelDeployOptions,
  b: ColabOneModelDeployOptions,
): boolean {
  return (
    a.context_length === b.context_length &&
    clampTemperature(a.temperature, 0.7) ===
      clampTemperature(b.temperature, 0.7) &&
    a.engine === b.engine &&
    a.speculative_mode === b.speculative_mode &&
    a.kv_cache_mode === b.kv_cache_mode &&
    a.parallel_slots === b.parallel_slots
  );
}

export function resolveColabOneLastDeployedModel(
  state: ColabOneSnapshot,
): ColabOneResolvedLastDeploy | null {
  const deploy = state.last_model_deploy;
  if (!deploy?.model_id) return null;
  const model = state.models.find((m) => m.id === deploy.model_id);
  if (!model || isColabOneAuxiliaryModel(model).isAuxiliary) return null;
  const options = resolveColabOneModelDeployOptions(model, null, deploy);
  return { deploy, model, options };
}

export function formatColabOneDeployContextLabel(contextLength: number): string {
  if (!Number.isFinite(contextLength) || contextLength <= 0) return "8K";
  if (contextLength >= 1048576) return "1M";
  if (contextLength >= 1024) return `${Math.round(contextLength / 1024)}K`;
  return String(Math.round(contextLength));
}

export function formatColabOneEngineChoiceLabel(
  engine: ColabOneEngineChoice,
): string {
  switch (engine) {
    case "seppia":
      return "Seppia";
    case "strata":
      return "Strata";
    case "sglang":
      return "SGLang";
    case "llama_cpp":
      return "llama.cpp";
    default:
      return t("models.lastDeployEngineAuto");
  }
}

export function colabOneEngineChoiceColor(
  engine: ColabOneEngineChoice,
): string | undefined {
  switch (engine) {
    case "seppia":
      return "magenta";
    case "strata":
      return "green";
    case "sglang":
      return "cyan";
    case "llama_cpp":
      return "blue";
    default:
      return undefined;
  }
}

export function formatColabOneSpecChoiceLabel(
  spec: ColabOneSpeculativeChoice,
): string {
  switch (spec) {
    case "dflash2":
      return t("models.specOptionDflash2");
    case "mtp":
      return t("models.specOptionMtp");
    case "off":
      return t("models.lastDeploySpecOff");
    default:
      return "";
  }
}

export function formatColabOneKvChoiceLabel(
  kv: ColabOneKvCacheChoice,
): string {
  switch (kv) {
    case "bf16":
      return "BF16";
    case "q8_0":
      return "Q8_0";
    case "seal4":
      return "SealKV 4-bit";
    case "seal3":
      return "SealKV 3-bit";
    case "seal2":
      return "SealKV 2-bit";
    case "q4_0":
      return "Q4_0";
    default:
      return "";
  }
}

export function buildColabOneDeploySpecChips(
  options: ColabOneModelDeployOptions,
): ColabOneDeploySpecChip[] {
  const chips: ColabOneDeploySpecChip[] = [
    {
      key: "ctx_temp",
      label: t("models.lastDeployCtxTemp", {
        ctx: formatColabOneDeployContextLabel(options.context_length),
        temp: clampTemperature(options.temperature, 0.7).toFixed(1),
      }),
    },
    {
      key: "engine",
      label: formatColabOneEngineChoiceLabel(options.engine),
      color: colabOneEngineChoiceColor(options.engine),
    },
  ];
  if (options.speculative_mode !== "auto") {
    chips.push({
      key: "spec",
      label: formatColabOneSpecChoiceLabel(options.speculative_mode),
      color: options.speculative_mode === "off" ? undefined : "gold",
    });
  }
  if (options.kv_cache_mode !== "auto") {
    chips.push({
      key: "kv",
      label: t("api.engineKvTag", {
        mode: formatColabOneKvChoiceLabel(options.kv_cache_mode),
      }),
      mono: true,
    });
  }
  if (options.parallel_slots > 0) {
    chips.push({
      key: "parallel",
      label: t("api.engineParallelTag", { slots: options.parallel_slots }),
      color: "cyan",
    });
  }
  return chips;
}

export function formatColabOneDeploySummaryLine(
  options: ColabOneModelDeployOptions,
): string {
  return buildColabOneDeploySpecChips(options)
    .map((chip) => chip.label)
    .join(" · ");
}

export function formatColabOneLastDeployGpuLabel(
  deploy?: ColabOneLastModelDeploy | null,
): string {
  const gpu = (deploy?.gpu || "").trim().toUpperCase();
  if (!gpu) return "";
  const vram = Number(deploy?.gpu_vram_mib || 0);
  if (gpu === "A100" && vram > 0) {
    return vram >= 70000 ? "A100 80G" : "A100 40G";
  }
  return gpu;
}

export function findColabOneRememberedRepoConfig(
  state: ColabOneSnapshot,
  repo: string,
): { filename: string; options: ColabOneModelDeployOptions } | null {
  const target = (repo || "").trim().toLowerCase();
  if (!target) return null;
  const last = resolveColabOneLastDeployedModel(state);
  if (last) {
    const lastRepo = (
      last.deploy.repo ||
      last.model.repo ||
      last.model.files?.[0]?.repo ||
      ""
    )
      .trim()
      .toLowerCase();
    if (lastRepo === target) {
      const filename =
        last.deploy.filename ||
        last.model.files?.find(
          (f) =>
            f.path.toLowerCase().endsWith(".gguf") ||
            f.path.toLowerCase().endsWith(".safetensors"),
        )?.path ||
        last.model.files?.[0]?.path ||
        "";
      return { filename, options: last.options };
    }
  }
  const savedModel = state.models.find((m) => {
    const mRepo = (m.repo || m.files?.[0]?.repo || "").trim().toLowerCase();
    return mRepo === target && !!m.saved_options;
  });
  if (!savedModel) return null;
  const filename =
    savedModel.files?.find(
      (f) =>
        f.path.toLowerCase().endsWith(".gguf") ||
        f.path.toLowerCase().endsWith(".safetensors"),
    )?.path ||
    savedModel.files?.[0]?.path ||
    "";
  return {
    filename,
    options: resolveColabOneModelDeployOptions(savedModel),
  };
}

export type ColabOneMyModelsSort = "default" | "downloads" | "likes" | "updated";

export interface ColabOneResolvedRepoCommunityMeta {
  repo: string;
  downloads: number;
  likes: number;
  hasStats: boolean;
  updated: string;
  updatedDate: string;
  updatedMs: number;
  gated: boolean;
  params: string;
  license: string;
  fetchedAt: number;
}

const REPO_SLUG_RE = /^[\w.-]+\/[\w.-]+$/;
const PARAMS_BADGE_RE =
  /(?:^|[-_/.])(\d+(?:\.\d+)?[BM](?:-A\d+(?:\.\d+)?[BM])?)(?:$|[-_/.])/i;

export function isValidColabOneRepoSlug(repo?: string | null): boolean {
  const clean = (repo || "").trim().replace(/^\/+|\/+$/g, "");
  if (!REPO_SLUG_RE.test(clean)) return false;
  const [owner, name] = clean.split("/");
  return (
    !!owner &&
    !!name &&
    owner !== "." &&
    owner !== ".." &&
    name !== "." &&
    name !== ".."
  );
}

export function extractColabOneModelRepo(
  model?: Pick<ModelSpec, "repo" | "files"> | null,
): string {
  const raw = (model?.repo || model?.files?.[0]?.repo || "").trim().replace(/^\/+|\/+$/g, "");
  return isValidColabOneRepoSlug(raw) ? raw : "";
}

export function inferColabOneParamsBadge(text?: string | null): string {
  const trimmed = (text || "").trim();
  if (!trimmed) return "";
  const short = trimmed.includes("/")
    ? trimmed.slice(trimmed.lastIndexOf("/") + 1)
    : trimmed;
  const match = PARAMS_BADGE_RE.exec(short);
  return match?.[1] ? match[1].toUpperCase() : "";
}

export function parseColabOneRepoUpdatedMs(updated?: string | null): number {
  const s = (updated || "").trim();
  if (!s) return 0;
  const ms = Date.parse(s);
  return Number.isFinite(ms) && ms > 0 ? ms : 0;
}

export function formatColabOneRepoUpdatedDate(updated?: string | null): string {
  const s = (updated || "").trim();
  if (!s) return "";
  const isoPrefix = /^(\d{4}-\d{2}-\d{2})/.exec(s);
  if (isoPrefix?.[1]) return isoPrefix[1];
  const ms = parseColabOneRepoUpdatedMs(s);
  if (!ms) return "";
  const d = new Date(ms);
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, "0");
  const day = String(d.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function resolveColabOneRepoCommunityMeta(
  repo: string,
  snapshotMeta?: Record<string, ColabOneHubRepoMeta> | null,
  liveMeta?: Record<string, ColabOneHubRepoMeta> | null,
  fallbackRepo?: Pick<CommonRepo, "repo" | "downloads" | "likes"> | null,
): ColabOneResolvedRepoCommunityMeta | null {
  const cleanRepo = (repo || "").trim().replace(/^\/+|\/+$/g, "");
  if (!isValidColabOneRepoSlug(cleanRepo)) return null;
  const key = cleanRepo.toLowerCase();
  const live = liveMeta?.[key];
  const snap = snapshotMeta?.[key];
  const primary =
    live && snap
      ? (live.fetched_at || 0) >= (snap.fetched_at || 0)
        ? live
        : snap
      : live || snap;

  if (primary) {
    const downloads = Math.max(0, Math.round(Number(primary.downloads || 0)));
    const likes = Math.max(0, Math.round(Number(primary.likes || 0)));
    const updated = (primary.updated || "").trim();
    return {
      repo: primary.repo || cleanRepo,
      downloads,
      likes,
      hasStats: true,
      updated,
      updatedDate: formatColabOneRepoUpdatedDate(updated),
      updatedMs: parseColabOneRepoUpdatedMs(updated),
      gated: Boolean(primary.gated),
      params: (primary.params || "").trim() || inferColabOneParamsBadge(cleanRepo),
      license: (primary.license || "").trim(),
      fetchedAt: Number(primary.fetched_at || 0),
    };
  }

  const fbDownloads = Math.max(0, Math.round(Number(fallbackRepo?.downloads || 0)));
  const fbLikes = Math.max(0, Math.round(Number(fallbackRepo?.likes || 0)));
  const hasFallbackStats = fbDownloads > 0 || fbLikes > 0;
  return {
    repo: cleanRepo,
    downloads: fbDownloads,
    likes: fbLikes,
    hasStats: hasFallbackStats,
    updated: "",
    updatedDate: "",
    updatedMs: 0,
    gated: false,
    params: inferColabOneParamsBadge(cleanRepo),
    license: "",
    fetchedAt: 0,
  };
}

export function collectColabOneMyModelRepos(
  models: ModelSpec[],
  commonRepos?: CommonRepo[] | null,
  lastDeploy?: ColabOneLastModelDeploy | null,
  lastDeployedModel?: ModelSpec | null,
): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  const push = (raw?: string | null) => {
    const clean = (raw || "").trim().replace(/^\/+|\/+$/g, "");
    if (!isValidColabOneRepoSlug(clean)) return;
    const key = clean.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    out.push(clean);
  };
  for (const m of models) {
    push(extractColabOneModelRepo(m));
  }
  for (const bm of commonRepos || []) {
    push(bm.repo);
  }
  if (lastDeployedModel) {
    push(extractColabOneModelRepo(lastDeployedModel));
  }
  if (lastDeploy?.repo) {
    push(lastDeploy.repo);
  }
  return out.slice(0, 40);
}

function compareCommunityMetric(
  aMeta: ColabOneResolvedRepoCommunityMeta | null,
  bMeta: ColabOneResolvedRepoCommunityMeta | null,
  sortMode: Exclude<ColabOneMyModelsSort, "default">,
): number {
  const aHas = aMeta?.hasStats ? 1 : 0;
  const bHas = bMeta?.hasStats ? 1 : 0;
  if (sortMode === "downloads") {
    const diff = (bMeta?.downloads || 0) - (aMeta?.downloads || 0);
    if (diff !== 0) return diff;
    const likesDiff = (bMeta?.likes || 0) - (aMeta?.likes || 0);
    if (likesDiff !== 0) return likesDiff;
    return bHas - aHas;
  }
  if (sortMode === "likes") {
    const diff = (bMeta?.likes || 0) - (aMeta?.likes || 0);
    if (diff !== 0) return diff;
    const dlDiff = (bMeta?.downloads || 0) - (aMeta?.downloads || 0);
    if (dlDiff !== 0) return dlDiff;
    return bHas - aHas;
  }
  const timeDiff = (bMeta?.updatedMs || 0) - (aMeta?.updatedMs || 0);
  if (timeDiff !== 0) return timeDiff;
  const dlDiff = (bMeta?.downloads || 0) - (aMeta?.downloads || 0);
  if (dlDiff !== 0) return dlDiff;
  return bHas - aHas;
}

export function sortColabOneMyModels(
  models: ModelSpec[],
  runtime: RuntimeStatus,
  sortMode: ColabOneMyModelsSort,
  getMeta: (repo: string) => ColabOneResolvedRepoCommunityMeta | null,
): ModelSpec[] {
  if (sortMode === "default" || models.length <= 1) return models;
  const isTaskActive = (m: ModelSpec) =>
    !!runtime.tasks?.some(
      (t) =>
        t.state === "running" &&
        t.model_id === m.id &&
        (t.kind === "download" || t.kind === "load"),
    );
  return [...models].sort((a, b) => {
    const activeDiff =
      Number(isModelActiveInVram(b, runtime)) -
      Number(isModelActiveInVram(a, runtime));
    if (activeDiff !== 0) return activeDiff;
    const taskDiff = Number(isTaskActive(b)) - Number(isTaskActive(a));
    if (taskDiff !== 0) return taskDiff;
    return compareCommunityMetric(
      getMeta(extractColabOneModelRepo(a)),
      getMeta(extractColabOneModelRepo(b)),
      sortMode,
    );
  });
}

export function sortColabOneMyRepos(
  repos: CommonRepo[],
  sortMode: ColabOneMyModelsSort,
  getMeta: (repo: string, fallback?: CommonRepo) => ColabOneResolvedRepoCommunityMeta | null,
): CommonRepo[] {
  if (sortMode === "default" || repos.length <= 1) return repos;
  return [...repos].sort((a, b) =>
    compareCommunityMetric(
      getMeta(a.repo, a),
      getMeta(b.repo, b),
      sortMode,
    ),
  );
}
