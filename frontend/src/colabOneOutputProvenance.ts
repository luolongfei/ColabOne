import {
  COLABONE_FASHION_POSE_PRESET_BY_ID,
  type ColabOneFashionPoseShot,
} from "./colabOneFashionPoseCatalog";
import {
  isColabOneInspectOutput,
  normalizeColabOneWorkflowDisplayName,
} from "./colabOneOutputGallery";
import { t } from "./i18n";
import type {
  ColabOneOutputRunConfig,
  ColabOneWorkflowPreset,
  WorkflowField,
  WorkflowOutput,
  WorkflowTemplate,
} from "./types";

export const COLABONE_WORKFLOW_CONFIG_FORMAT = "colabone-workflow-config";
export const COLABONE_WORKFLOW_CONFIG_VERSION = 1;

export interface ColabOnePortableWorkflowConfig {
  format: typeof COLABONE_WORKFLOW_CONFIG_FORMAT;
  version: typeof COLABONE_WORKFLOW_CONFIG_VERSION;
  exported_at: string;
  name?: string;
  note?: string;
  workflow_id: string;
  workflow_name?: string;
  engine?: string;
  engine_label?: string;
  model_name?: string;
  fashion_model_id?: string;
  fashion_model_name?: string;
  hand_refiner?: string;
  hand_refiner_label?: string;
  hand_guard?: string;
  quality_tier?: string;
  scene_preset?: string;
  aspect_preset?: string;
  steps?: number;
  seed?: number;
  tts_engine?: string;
  voice_preset?: string;
  vsr_engine?: string;
  params: Record<string, unknown>;
}

export interface ColabOneProvenanceBadge {
  key: string;
  kind: "engine" | "gpu" | "model" | "refiner" | "elapsed" | "param";
  label: string;
  value: string;
  tooltip?: string;
}

export interface ColabOneOutputTitleInfo {
  seqLabel: string;
  shortTime: string;
  engineShort: string;
  detailShort: string;
  compactTitle: string;
  fullTooltip: string;
}

export function formatColabOneOutputSeq(seq?: number): string {
  if (typeof seq !== "number" || !Number.isFinite(seq) || seq <= 0) {
    return "";
  }
  const n = Math.floor(seq);
  return `#${String(n).padStart(3, "0")}`;
}

export function formatColabOneShortOutputTime(epochSeconds?: number): string {
  if (
    typeof epochSeconds !== "number" ||
    !Number.isFinite(epochSeconds) ||
    epochSeconds <= 0
  ) {
    return "";
  }
  const d = new Date(epochSeconds * 1000);
  if (Number.isNaN(d.getTime())) {
    return "";
  }
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  const mmdd = `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const hhmm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  if (d.getFullYear() !== now.getFullYear()) {
    return `${String(d.getFullYear()).slice(-2)}-${mmdd} ${hhmm}`;
  }
  return `${mmdd} ${hhmm}`;
}

export function formatColabOneShortEngineName(
  engine?: string,
  engineLabel?: string,
): string {
  const key = String(engine || "")
    .trim()
    .toLowerCase();
  switch (key) {
    case "minimax_h3":
      return "MiniMax-H3";
    case "flux2_dev":
      return "FLUX.2-dev";
    case "qwen_edit_2511":
      return "Qwen-Edit-2511";
    case "api_volcengine":
    case "volcengine":
      return "Seedream API";
    case "api_openai":
    case "openai":
      return "GPT-Image API";
    case "infinitetalk":
      return "InfiniteTalk";
    case "longcat":
    case "longcat_avatar_native":
      return "LongCat";
    default: {
      const label = String(engineLabel || "").trim();
      if (label && label.toLowerCase() !== "comfyui") {
        return label;
      }
      return key && key !== "comfyui" ? key : "";
    }
  }
}

export function formatColabOneShortHandRefiner(
  refiner?: string,
  refinerLabel?: string,
  handGuard?: string,
): string {
  const guard = String(handGuard || "")
    .trim()
    .toLowerCase();
  const key = String(refiner || "")
    .trim()
    .toLowerCase();
  if (guard === "off" || key === "off" || key === "none" || key === "disabled") {
    return "";
  }
  switch (key) {
    case "colab_flux2":
    case "flux2":
    case "flux2_dev":
      return t("outputProvenance.handRefinerShort", { engine: "FLUX.2" });
    case "colab_qwen_edit":
    case "qwen_edit":
    case "qwen_edit_2511":
      return t("outputProvenance.handRefinerShort", { engine: "Qwen" });
    case "colab_minimax":
    case "minimax":
    case "minimax_h3":
      return t("outputProvenance.handRefinerShort", { engine: "H3" });
    case "colab_flux_fill":
    case "flux_fill":
      return t("outputProvenance.handRefinerShort", { engine: "FLUX" });
    case "api_openai":
    case "openai":
      return t("outputProvenance.handRefinerShort", { engine: "OpenAI" });
    case "api_volcengine":
    case "volcengine":
      return t("outputProvenance.handRefinerShort", {
        engine: t("outputProvenance.volcengineShort"),
      });
    default: {
      const label = String(refinerLabel || "").trim();
      return label;
    }
  }
}

export function formatColabOneShortGPUName(gpuName?: string): string {
  const raw = String(gpuName || "").trim();
  if (!raw) return "";
  if (/RTX\s+PRO\s+6000/i.test(raw)) return "RTX PRO 6000";
  if (/H100/i.test(raw)) return "H100";
  if (/A100/i.test(raw)) return "A100";
  if (/L4\b/i.test(raw)) return "L4";
  if (/T4\b/i.test(raw)) return "T4";
  if (/G4\b/i.test(raw)) return "G4";
  return raw.replace(/^NVIDIA\s+/i, "").trim();
}

export function resolveColabOneOutputRunConfig(
  item: Partial<WorkflowOutput> | null | undefined,
): ColabOneOutputRunConfig | null {
  if (!item) return null;
  const rc = item.run_config;
  const workflowId =
    String(rc?.workflow_id || item.workflow_id || "").trim();
  const engine = String(rc?.engine || item.engine || "").trim();
  const engineLabel = String(rc?.engine_label || item.engine_label || "").trim();
  const modelName = String(rc?.model_name || item.model_name || "").trim();
  const fashionModelId = String(
    rc?.fashion_model_id || item.fashion_model_id || "",
  ).trim();
  const fashionModelName = String(
    rc?.fashion_model_name || item.fashion_model_name || "",
  ).trim();
  const handRefiner = String(rc?.hand_refiner || item.hand_refiner || "").trim();
  const handRefinerLabel = String(
    rc?.hand_refiner_label || item.hand_refiner_label || "",
  ).trim();
  const handGuard = String(rc?.hand_guard || item.hand_guard || "").trim();
  const gpuName = String(
    rc?.gpu_name || item.gpu_name || item.provider_name || "",
  ).trim();
  const providerName = String(
    rc?.provider_name || item.provider_name || "",
  ).trim();
  const params =
    rc?.params && typeof rc.params === "object" && !Array.isArray(rc.params)
      ? { ...rc.params }
      : {};

  if (
    !workflowId &&
    !engine &&
    !modelName &&
    !handRefiner &&
    !gpuName &&
    Object.keys(params).length === 0
  ) {
    return null;
  }

  return {
    schema_version: 1,
    workflow_id: workflowId,
    ...(rc?.workflow_name || item.workflow_name
      ? {
          workflow_name: String(
            rc?.workflow_name || item.workflow_name || "",
          ).trim(),
        }
      : {}),
    ...(engine ? { engine } : {}),
    ...(engineLabel ? { engine_label: engineLabel } : {}),
    ...(modelName ? { model_name: modelName } : {}),
    ...(fashionModelId ? { fashion_model_id: fashionModelId } : {}),
    ...(fashionModelName ? { fashion_model_name: fashionModelName } : {}),
    ...(handRefiner ? { hand_refiner: handRefiner } : {}),
    ...(handRefinerLabel ? { hand_refiner_label: handRefinerLabel } : {}),
    ...(handGuard ? { hand_guard: handGuard } : {}),
    ...(gpuName ? { gpu_name: gpuName } : {}),
    ...(providerName ? { provider_name: providerName } : {}),
    ...(rc?.quality_tier ? { quality_tier: String(rc.quality_tier).trim() } : {}),
    ...(rc?.scene_preset ? { scene_preset: String(rc.scene_preset).trim() } : {}),
    ...(rc?.aspect_preset
      ? { aspect_preset: String(rc.aspect_preset).trim() }
      : {}),
    ...(typeof rc?.steps === "number" && Number.isFinite(rc.steps) && rc.steps > 0
      ? { steps: Math.floor(rc.steps) }
      : {}),
    ...(typeof rc?.seed === "number" && Number.isFinite(rc.seed)
      ? { seed: Math.floor(rc.seed) }
      : {}),
    ...(rc?.tts_engine ? { tts_engine: String(rc.tts_engine).trim() } : {}),
    ...(rc?.voice_preset ? { voice_preset: String(rc.voice_preset).trim() } : {}),
    ...(rc?.vsr_engine ? { vsr_engine: String(rc.vsr_engine).trim() } : {}),
    ...(Object.keys(params).length > 0 ? { params } : {}),
  };
}

export function buildColabOneOutputTitleInfo(
  item: Partial<WorkflowOutput> | null | undefined,
  fallbackWorkflowName = "",
): ColabOneOutputTitleInfo {
  const rc = resolveColabOneOutputRunConfig(item);
  const seqLabel = formatColabOneOutputSeq(item?.output_seq);
  const shortTime = formatColabOneShortOutputTime(item?.created_at);
  const engineShort = formatColabOneShortEngineName(
    rc?.engine,
    rc?.engine_label,
  );
  const refinerShort = formatColabOneShortHandRefiner(
    rc?.hand_refiner,
    rc?.hand_refiner_label,
    rc?.hand_guard,
  );

  const rawWfName = normalizeColabOneWorkflowDisplayName(
    String(item?.workflow_name || rc?.workflow_name || fallbackWorkflowName || "").trim(),
  );

  let detailShort = "";
  if (refinerShort) {
    detailShort = refinerShort;
  } else if (rc?.vsr_engine && rc.vsr_engine !== "off" && rc.vsr_engine !== "none") {
    detailShort = rc.vsr_engine;
  } else if (rc?.fashion_model_name) {
    detailShort = rc.fashion_model_name;
  } else if (
    rc?.model_name &&
    rc.model_name.toLowerCase() !== engineShort.toLowerCase()
  ) {
    detailShort = rc.model_name;
  }

  const parts: string[] = [];
  if (seqLabel) parts.push(seqLabel);
  if (engineShort) {
    parts.push(engineShort);
  } else if (rawWfName) {
    parts.push(rawWfName);
  }
  if (detailShort) {
    parts.push(detailShort);
  }

  const compactTitle =
    parts.length > 0
      ? parts.join(" · ")
      : rawWfName || t("outputProvenance.fallbackOutput");
  const tooltipParts = [
    seqLabel,
    rawWfName,
    engineShort ? `${engineShort}` : "",
    rc?.model_name && rc.model_name !== engineShort ? rc.model_name : "",
    refinerShort,
    rc?.gpu_name ? formatColabOneShortGPUName(rc.gpu_name) : "",
    shortTime,
  ].filter(Boolean);

  return {
    seqLabel,
    shortTime,
    engineShort,
    detailShort,
    compactTitle,
    fullTooltip: tooltipParts.join(" · ") || compactTitle,
  };
}

export function buildColabOneProvenanceBadges(
  item: Partial<WorkflowOutput> | null | undefined,
  labels: {
    engine: string;
    gpu: string;
    model: string;
    aiModel: string;
    handRefiner: string;
    elapsed: string;
    aspect: string;
    scene: string;
    steps: string;
    seed: string;
    tts: string;
    vsr: string;
  },
  formatDuration?: (seconds: number) => string,
): ColabOneProvenanceBadge[] {
  const badges: ColabOneProvenanceBadge[] = [];
  if (!item) return badges;
  const rc = resolveColabOneOutputRunConfig(item);

  const engineDisplay =
    formatColabOneShortEngineName(rc?.engine, rc?.engine_label) ||
    String(rc?.engine_label || rc?.engine || "").trim();
  if (engineDisplay) {
    badges.push({
      key: "engine",
      kind: "engine",
      label: labels.engine,
      value: engineDisplay,
    });
  }

  const gpuRaw = String(rc?.gpu_name || item.gpu_name || item.provider_name || "").trim();
  if (gpuRaw) {
    badges.push({
      key: "gpu",
      kind: "gpu",
      label: labels.gpu,
      value: formatColabOneShortGPUName(gpuRaw),
      tooltip: gpuRaw,
    });
  }

  if (rc?.model_name) {
    badges.push({
      key: "model",
      kind: "model",
      label: labels.model,
      value: rc.model_name,
    });
  }

  if (rc?.fashion_model_name) {
    badges.push({
      key: "fashion_model",
      kind: "model",
      label: labels.aiModel,
      value: rc.fashion_model_name,
    });
  }

  if (rc?.hand_refiner || rc?.hand_refiner_label) {
    const refVal =
      String(rc.hand_refiner_label || "").trim() ||
      formatColabOneShortHandRefiner(
        rc.hand_refiner,
        rc.hand_refiner_label,
        rc.hand_guard,
      );
    if (refVal) {
      badges.push({
        key: "hand_refiner",
        kind: "refiner",
        label: labels.handRefiner,
        value: refVal,
      });
    }
  }

  if (
    typeof item.elapsed === "number" &&
    Number.isFinite(item.elapsed) &&
    item.elapsed > 0
  ) {
    badges.push({
      key: "elapsed",
      kind: "elapsed",
      label: labels.elapsed,
      value: formatDuration
        ? formatDuration(item.elapsed)
        : `${item.elapsed.toFixed(1)}s`,
    });
  }

  if (rc?.aspect_preset) {
    badges.push({
      key: "aspect",
      kind: "param",
      label: labels.aspect,
      value: rc.aspect_preset,
    });
  }
  if (rc?.scene_preset) {
    badges.push({
      key: "scene",
      kind: "param",
      label: labels.scene,
      value: rc.scene_preset,
    });
  }
  if (typeof rc?.steps === "number" && rc.steps > 0) {
    badges.push({
      key: "steps",
      kind: "param",
      label: labels.steps,
      value: String(rc.steps),
    });
  }
  if (typeof rc?.seed === "number") {
    badges.push({
      key: "seed",
      kind: "param",
      label: labels.seed,
      value: String(rc.seed),
    });
  }
  if (rc?.tts_engine) {
    badges.push({
      key: "tts",
      kind: "param",
      label: labels.tts,
      value: rc.voice_preset
        ? `${rc.tts_engine} / ${rc.voice_preset}`
        : rc.tts_engine,
    });
  }
  if (rc?.vsr_engine && rc.vsr_engine !== "off" && rc.vsr_engine !== "none") {
    badges.push({
      key: "vsr",
      kind: "param",
      label: labels.vsr,
      value: rc.vsr_engine,
    });
  }

  return badges;
}

export function buildPortableWorkflowConfig(
  cfg: ColabOneOutputRunConfig,
  meta?: { name?: string; note?: string },
): ColabOnePortableWorkflowConfig {
  const cleanParams: Record<string, unknown> = {};
  if (cfg.params && typeof cfg.params === "object") {
    for (const [k, v] of Object.entries(cfg.params)) {
      const key = String(k || "").trim();
      if (!key || key.startsWith("_")) continue;
      const lower = key.toLowerCase();
      if (
        lower.includes("api_key") ||
        lower.includes("token") ||
        lower.includes("secret") ||
        lower.includes("password") ||
        lower.includes("cookie") ||
        lower.includes("proxy") ||
        lower.includes("data_url") ||
        lower.includes("base64") ||
        key === "pipeline.photo_meta" ||
        key === "pipeline.model_photo_roles" ||
        key === "pipeline.garment_photo_roles" ||
        key.startsWith("pipeline.pose_ref_") ||
        key.startsWith("pipeline.pose_3d_")
      ) {
        continue;
      }
      if (typeof v === "string" && /^data:(image|audio|video)\//i.test(v)) {
        continue;
      }
      cleanParams[key] = v;
    }
  }
  return {
    format: COLABONE_WORKFLOW_CONFIG_FORMAT,
    version: COLABONE_WORKFLOW_CONFIG_VERSION,
    exported_at: new Date().toISOString(),
    ...(meta?.name?.trim() ? { name: meta.name.trim() } : {}),
    ...(meta?.note?.trim() ? { note: meta.note.trim() } : {}),
    workflow_id: String(cfg.workflow_id || "").trim(),
    ...(cfg.workflow_name ? { workflow_name: cfg.workflow_name } : {}),
    ...(cfg.engine ? { engine: cfg.engine } : {}),
    ...(cfg.engine_label ? { engine_label: cfg.engine_label } : {}),
    ...(cfg.model_name ? { model_name: cfg.model_name } : {}),
    ...(cfg.fashion_model_id ? { fashion_model_id: cfg.fashion_model_id } : {}),
    ...(cfg.fashion_model_name
      ? { fashion_model_name: cfg.fashion_model_name }
      : {}),
    ...(cfg.hand_refiner ? { hand_refiner: cfg.hand_refiner } : {}),
    ...(cfg.hand_refiner_label
      ? { hand_refiner_label: cfg.hand_refiner_label }
      : {}),
    ...(cfg.hand_guard ? { hand_guard: cfg.hand_guard } : {}),
    ...(cfg.quality_tier ? { quality_tier: cfg.quality_tier } : {}),
    ...(cfg.scene_preset ? { scene_preset: cfg.scene_preset } : {}),
    ...(cfg.aspect_preset ? { aspect_preset: cfg.aspect_preset } : {}),
    ...(typeof cfg.steps === "number" && cfg.steps > 0
      ? { steps: cfg.steps }
      : {}),
    ...(typeof cfg.seed === "number" ? { seed: cfg.seed } : {}),
    ...(cfg.tts_engine ? { tts_engine: cfg.tts_engine } : {}),
    ...(cfg.voice_preset ? { voice_preset: cfg.voice_preset } : {}),
    ...(cfg.vsr_engine ? { vsr_engine: cfg.vsr_engine } : {}),
    params: cleanParams,
  };
}

export function parseImportedWorkflowConfig(
  rawText: string,
): { config: ColabOneOutputRunConfig; name?: string; note?: string } {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawText);
  } catch {
    throw new Error(t("outputProvenance.errInvalidJson"));
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error(t("outputProvenance.errInvalidFormat"));
  }
  const obj = parsed as Record<string, unknown>;
  // Accept portable config envelope, preset record, or bare run_config.
  const nested =
    obj.config && typeof obj.config === "object" && !Array.isArray(obj.config)
      ? (obj.config as Record<string, unknown>)
      : obj;

  const workflowId = String(
    nested.workflow_id || obj.workflow_id || "",
  ).trim();
  if (!workflowId) {
    throw new Error(t("outputProvenance.errMissingWorkflowId"));
  }
  const rawParams =
    nested.params &&
    typeof nested.params === "object" &&
    !Array.isArray(nested.params)
      ? (nested.params as Record<string, unknown>)
      : obj.overrides &&
          typeof obj.overrides === "object" &&
          !Array.isArray(obj.overrides)
        ? (obj.overrides as Record<string, unknown>)
        : {};

  const cfg: ColabOneOutputRunConfig = {
    schema_version: 1,
    workflow_id: workflowId,
    ...(typeof nested.workflow_name === "string" && nested.workflow_name.trim()
      ? { workflow_name: nested.workflow_name.trim() }
      : {}),
    ...(typeof nested.engine === "string" && nested.engine.trim()
      ? { engine: nested.engine.trim() }
      : {}),
    ...(typeof nested.engine_label === "string" && nested.engine_label.trim()
      ? { engine_label: nested.engine_label.trim() }
      : {}),
    ...(typeof nested.model_name === "string" && nested.model_name.trim()
      ? { model_name: nested.model_name.trim() }
      : {}),
    ...(typeof nested.fashion_model_id === "string" &&
    nested.fashion_model_id.trim()
      ? { fashion_model_id: nested.fashion_model_id.trim() }
      : {}),
    ...(typeof nested.fashion_model_name === "string" &&
    nested.fashion_model_name.trim()
      ? { fashion_model_name: nested.fashion_model_name.trim() }
      : {}),
    ...(typeof nested.hand_refiner === "string" && nested.hand_refiner.trim()
      ? { hand_refiner: nested.hand_refiner.trim() }
      : {}),
    ...(typeof nested.hand_refiner_label === "string" &&
    nested.hand_refiner_label.trim()
      ? { hand_refiner_label: nested.hand_refiner_label.trim() }
      : {}),
    ...(typeof nested.hand_guard === "string" && nested.hand_guard.trim()
      ? { hand_guard: nested.hand_guard.trim() }
      : {}),
    ...(typeof nested.quality_tier === "string" && nested.quality_tier.trim()
      ? { quality_tier: nested.quality_tier.trim() }
      : {}),
    ...(typeof nested.scene_preset === "string" && nested.scene_preset.trim()
      ? { scene_preset: nested.scene_preset.trim() }
      : {}),
    ...(typeof nested.aspect_preset === "string" && nested.aspect_preset.trim()
      ? { aspect_preset: nested.aspect_preset.trim() }
      : {}),
    ...(typeof nested.steps === "number" &&
    Number.isFinite(nested.steps) &&
    nested.steps > 0
      ? { steps: Math.floor(nested.steps) }
      : {}),
    ...(typeof nested.seed === "number" && Number.isFinite(nested.seed)
      ? { seed: Math.floor(nested.seed) }
      : {}),
    ...(typeof nested.tts_engine === "string" && nested.tts_engine.trim()
      ? { tts_engine: nested.tts_engine.trim() }
      : {}),
    ...(typeof nested.voice_preset === "string" && nested.voice_preset.trim()
      ? { voice_preset: nested.voice_preset.trim() }
      : {}),
    ...(typeof nested.vsr_engine === "string" && nested.vsr_engine.trim()
      ? { vsr_engine: nested.vsr_engine.trim() }
      : {}),
    params: buildPortableWorkflowConfig({
      schema_version: 1,
      workflow_id: workflowId,
      params: rawParams,
    }).params,
  };

  return {
    config: cfg,
    ...(typeof obj.name === "string" && obj.name.trim()
      ? { name: obj.name.trim() }
      : {}),
    ...(typeof obj.note === "string" && obj.note.trim()
      ? { note: obj.note.trim() }
      : {}),
  };
}

export function triggerColabOneJsonDownload(
  data: unknown,
  filename: string,
): void {
  if (typeof document === "undefined" || typeof URL === "undefined") {
    return;
  }
  const safeName =
    String(filename || "colabone-config.json")
      .replace(/[\\/:*?"<>|]/g, "-")
      .trim() || "colabone-config.json";
  const finalName = safeName.toLowerCase().endsWith(".json")
    ? safeName
    : `${safeName}.json`;
  const blob =
    data instanceof Blob
      ? data
      : new Blob([JSON.stringify(data, null, 2)], {
          type: "application/json;charset=utf-8",
        });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = finalName;
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, 1500);
}

export function normalizeColabOneWorkflowPresetList(
  raw: unknown,
): ColabOneWorkflowPreset[] {
  const list = Array.isArray(raw)
    ? raw
    : raw &&
        typeof raw === "object" &&
        Array.isArray((raw as Record<string, unknown>).presets)
      ? ((raw as Record<string, unknown>).presets as unknown[])
      : [];
  const out: ColabOneWorkflowPreset[] = [];
  const seen = new Set<string>();
  for (const item of list) {
    if (!item || typeof item !== "object" || Array.isArray(item)) continue;
    const rec = item as Record<string, unknown>;
    const id = typeof rec.id === "string" ? rec.id.trim() : "";
    const name = typeof rec.name === "string" ? rec.name.trim() : "";
    const workflowId =
      typeof rec.workflow_id === "string" ? rec.workflow_id.trim() : "";
    if (!id || !name || !workflowId || seen.has(id)) continue;
    seen.add(id);
    const cfgRaw =
      rec.config &&
      typeof rec.config === "object" &&
      !Array.isArray(rec.config)
        ? (rec.config as ColabOneOutputRunConfig)
        : ({
            schema_version: 1,
            workflow_id: workflowId,
          } as ColabOneOutputRunConfig);
    out.push({
      id,
      name,
      ...(typeof rec.note === "string" && rec.note.trim()
        ? { note: rec.note.trim() }
        : {}),
      workflow_id: workflowId,
      ...(typeof rec.workflow_name === "string" && rec.workflow_name.trim()
        ? { workflow_name: rec.workflow_name.trim() }
        : {}),
      config: {
        ...cfgRaw,
        schema_version: 1,
        workflow_id: cfgRaw.workflow_id || workflowId,
      },
      created_at:
        typeof rec.created_at === "number" && Number.isFinite(rec.created_at)
          ? rec.created_at
          : 0,
      updated_at:
        typeof rec.updated_at === "number" && Number.isFinite(rec.updated_at)
          ? rec.updated_at
          : 0,
    });
  }
  return out;
}

// ---------------------------------------------------------------------------
// Outputs Drawer Read / Unread State (localStorage, host & per-share isolated)
// ---------------------------------------------------------------------------

export interface ColabOneOutputsReadState {
  version: 1;
  initialized: boolean;
  baselineAt: number;
  readIds: string[];
  unreadIds: string[];
}

const COLABONE_OUTPUTS_READ_MAX_IDS = 2000;

export function getColabOneOutputsReadStorageKey(shareId = ""): string {
  const cleanShare = String(shareId || "").trim();
  if (cleanShare) {
    return `colabone.share.${cleanShare}.outputs.read.v1`;
  }
  return "colabone.outputs.read.v1";
}

export function createEmptyColabOneOutputsReadState(): ColabOneOutputsReadState {
  return {
    version: 1,
    initialized: false,
    baselineAt: 0,
    readIds: [],
    unreadIds: [],
  };
}

function normalizeReadIdList(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  const out: string[] = [];
  const seen = new Set<string>();
  for (const item of raw) {
    const id = typeof item === "string" ? item.trim().toLowerCase() : "";
    if (!id || seen.has(id)) continue;
    seen.add(id);
    out.push(id);
  }
  if (out.length > COLABONE_OUTPUTS_READ_MAX_IDS) {
    return out.slice(out.length - COLABONE_OUTPUTS_READ_MAX_IDS);
  }
  return out;
}

export function loadColabOneOutputsReadState(
  storageKey: string,
): ColabOneOutputsReadState {
  if (typeof window === "undefined" || !window.localStorage) {
    return createEmptyColabOneOutputsReadState();
  }
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (!raw) return createEmptyColabOneOutputsReadState();
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    if (!parsed || typeof parsed !== "object") {
      return createEmptyColabOneOutputsReadState();
    }
    const baselineAt =
      typeof parsed.baselineAt === "number" &&
      Number.isFinite(parsed.baselineAt) &&
      parsed.baselineAt >= 0
        ? parsed.baselineAt
        : 0;
    return {
      version: 1,
      initialized: Boolean(parsed.initialized),
      baselineAt,
      readIds: normalizeReadIdList(parsed.readIds),
      unreadIds: normalizeReadIdList(parsed.unreadIds),
    };
  } catch {
    return createEmptyColabOneOutputsReadState();
  }
}

export function saveColabOneOutputsReadState(
  storageKey: string,
  state: ColabOneOutputsReadState,
): void {
  if (typeof window === "undefined" || !window.localStorage) {
    return;
  }
  try {
    const compact: ColabOneOutputsReadState = {
      version: 1,
      initialized: Boolean(state.initialized),
      baselineAt: Number.isFinite(state.baselineAt) ? state.baselineAt : 0,
      readIds: normalizeReadIdList(state.readIds),
      unreadIds: normalizeReadIdList(state.unreadIds),
    };
    window.localStorage.setItem(storageKey, JSON.stringify(compact));
  } catch {
    // Ignore storage quota or private mode errors.
  }
}

export function initializeColabOneOutputsReadBaseline(
  state: ColabOneOutputsReadState,
  existingOutputs: ReadonlyArray<Pick<WorkflowOutput, "id" | "created_at">>,
  nowSec: number = Math.floor(Date.now() / 1000),
): ColabOneOutputsReadState {
  if (state.initialized) {
    return state;
  }
  let maxCreated = 0;
  for (const item of existingOutputs) {
    if (
      typeof item.created_at === "number" &&
      Number.isFinite(item.created_at) &&
      item.created_at > maxCreated
    ) {
      maxCreated = item.created_at;
    }
  }
  const baselineAt = maxCreated > 0 ? maxCreated : nowSec;
  return {
    version: 1,
    initialized: true,
    baselineAt,
    readIds: [...state.readIds],
    unreadIds: [...state.unreadIds],
  };
}

export function isColabOneOutputUnread(
  item: Pick<WorkflowOutput, "id" | "created_at"> | null | undefined,
  state: ColabOneOutputsReadState,
): boolean {
  if (!item?.id || !state.initialized) return false;
  const id = item.id.trim().toLowerCase();
  if (!id) return false;
  if (state.unreadIds.includes(id)) return true;
  if (state.readIds.includes(id)) return false;
  const created =
    typeof item.created_at === "number" && Number.isFinite(item.created_at)
      ? item.created_at
      : 0;
  return created > state.baselineAt;
}

export function isColabOneOutputGroupUnread(
  items: ReadonlyArray<
    Pick<WorkflowOutput, "id" | "created_at" | "is_inspect"> & {
      filename?: string;
    }
  >,
  state: ColabOneOutputsReadState,
): boolean {
  if (!items.length || !state.initialized) return false;
  const primary = items.filter((it) => !isColabOneInspectOutput(it));
  const target = primary.length > 0 ? primary : items;
  return target.some((it) => isColabOneOutputUnread(it, state));
}

export function markColabOneOutputsRead(
  state: ColabOneOutputsReadState,
  ids: readonly string[],
): ColabOneOutputsReadState {
  const cleanIds = ids
    .map((id) => String(id || "").trim().toLowerCase())
    .filter(Boolean);
  if (!cleanIds.length) return state;
  const idSet = new Set(cleanIds);
  const nextUnread = state.unreadIds.filter((id) => !idSet.has(id));
  const nextRead = [...state.readIds];
  const existingRead = new Set(nextRead);
  for (const id of cleanIds) {
    if (!existingRead.has(id)) {
      nextRead.push(id);
      existingRead.add(id);
    }
  }
  return {
    ...state,
    initialized: true,
    readIds: normalizeReadIdList(nextRead),
    unreadIds: normalizeReadIdList(nextUnread),
  };
}

export function markColabOneOutputsUnread(
  state: ColabOneOutputsReadState,
  ids: readonly string[],
): ColabOneOutputsReadState {
  const cleanIds = ids
    .map((id) => String(id || "").trim().toLowerCase())
    .filter(Boolean);
  if (!cleanIds.length) return state;
  const idSet = new Set(cleanIds);
  const nextRead = state.readIds.filter((id) => !idSet.has(id));
  const nextUnread = [...state.unreadIds];
  const existingUnread = new Set(nextUnread);
  for (const id of cleanIds) {
    if (!existingUnread.has(id)) {
      nextUnread.push(id);
      existingUnread.add(id);
    }
  }
  return {
    ...state,
    initialized: true,
    readIds: normalizeReadIdList(nextRead),
    unreadIds: normalizeReadIdList(nextUnread),
  };
}

export function markAllColabOneOutputsRead(
  state: ColabOneOutputsReadState,
  existingOutputs: ReadonlyArray<Pick<WorkflowOutput, "id" | "created_at">>,
  nowSec: number = Math.floor(Date.now() / 1000),
): ColabOneOutputsReadState {
  let maxCreated = Math.max(state.baselineAt, nowSec);
  for (const item of existingOutputs) {
    if (
      typeof item.created_at === "number" &&
      Number.isFinite(item.created_at) &&
      item.created_at > maxCreated
    ) {
      maxCreated = item.created_at;
    }
  }
  return {
    version: 1,
    initialized: true,
    baselineAt: maxCreated,
    readIds: [],
    unreadIds: [],
  };
}

// ---------------------------------------------------------------------------
// Full Workflow Config Details Inspector Builder (Human-Readable Parameter View)
// ---------------------------------------------------------------------------

export interface ColabOneConfigDetailPoseShot {
  index: number;
  kind: "preset" | "pose3d" | "reference" | "text";
  title: string;
  view?: string;
  note?: string;
  borrowSceneLighting?: boolean;
}

export interface ColabOneConfigDetailFieldRow {
  key: string;
  label: string;
  displayValue: string;
  rawValue?: string;
  kind: "text" | "longtext" | "boolean" | "number" | "poses";
  boolValue?: boolean;
  poseShots?: ColabOneConfigDetailPoseShot[];
  section: "basic" | "advanced" | "extra";
  isCopyable?: boolean;
}

export interface ColabOneOutputConfigDetailView {
  hasDetailedParams: boolean;
  basicRows: ColabOneConfigDetailFieldRow[];
  advancedRows: ColabOneConfigDetailFieldRow[];
  extraRows: ColabOneConfigDetailFieldRow[];
  totalParamCount: number;
  portableJson: string;
}

export interface ColabOneConfigDetailFormatOptions {
  translateKey: (key: string) => string;
  translateBackend: (raw: string) => string;
  boolOn: string;
  boolOff: string;
  titleHint?: string;
  fallbackLabels?: Record<string, string>;
}

const OPTIONAL_FIELD_SUFFIX_RE =
  /\s*(?:[（(]\s*(?:可选|可選|選填|任意|선택|optional)\s*[）)])\s*$/i;

const ADVANCED_FALLBACK_KEYS = new Set<string>([
  "pipeline.steps",
  "pipeline.num_inference_steps",
  "15.steps",
  "pipeline.seed",
  "15.seed",
  "pipeline.precision",
  "pipeline.precision_mode",
  "pipeline.cfg",
  "pipeline.hand_proportion_guard",
  "pipeline.hand_refiner_engine",
  "pipeline.color_fidelity",
  "pipeline.keep_accessories",
  "pipeline.styling_match",
  "pipeline.vsr_engine",
  "pipeline.upscale_mode",
  "pipeline.quality_preset",
]);

const LEGACY_POSE_TOGGLE_KEYS = new Set<string>([
  "pipeline.pose_1_enabled",
  "pipeline.pose_2_enabled",
  "pipeline.pose_3_enabled",
  "pipeline.pose_4_enabled",
  "pipeline.pose_5_enabled",
  "pipeline.pose_6_enabled",
]);

function stripOptionalLabelSuffix(label: string): string {
  const clean = label.replace(OPTIONAL_FIELD_SUFFIX_RE, "").trim();
  return clean || label.trim();
}

export function parseColabOneConfigPoseShots(
  raw: unknown,
  translateKey: (key: string) => string,
): ColabOneConfigDetailPoseShot[] {
  let list: unknown[] = [];
  if (Array.isArray(raw)) {
    list = raw;
  } else if (typeof raw === "string" && raw.trim()) {
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        list = parsed;
      }
    } catch {
      return [];
    }
  }
  const out: ColabOneConfigDetailPoseShot[] = [];
  for (let i = 0; i < list.length; i += 1) {
    const entry = list[i];
    if (!entry || typeof entry !== "object") continue;
    const shot = entry as Partial<ColabOneFashionPoseShot> & Record<string, unknown>;
    const kind = String(shot.kind || "").trim();
    const viewRaw = typeof shot.view === "string" ? shot.view.trim() : "";
    if (kind === "preset" || (typeof shot.preset_id === "string" && shot.preset_id)) {
      const presetId = String(shot.preset_id || "").trim();
      const preset = COLABONE_FASHION_POSE_PRESET_BY_ID.get(presetId);
      const title = preset
        ? translateKey(preset.labelKey) || preset.fallbackLabel || presetId
        : presetId || `#${i + 1}`;
      out.push({
        index: out.length + 1,
        kind: "preset",
        title,
        view: preset?.view || viewRaw || undefined,
      });
    } else if (kind === "pose3d") {
      const label =
        (typeof shot.label === "string" && shot.label.trim()) ||
        (typeof shot.pose_summary === "string" && shot.pose_summary.trim()) ||
        (typeof shot.note === "string" && shot.note.trim()) ||
        t("outputProvenance.pose3dItem", { index: out.length + 1 });
      const note =
        typeof shot.note === "string" && shot.note.trim() && shot.note.trim() !== label
          ? shot.note.trim()
          : typeof shot.pose_summary === "string" &&
              shot.pose_summary.trim() &&
              shot.pose_summary.trim() !== label
            ? shot.pose_summary.trim()
            : undefined;
      out.push({
        index: out.length + 1,
        kind: "pose3d",
        title: label,
        view: viewRaw || undefined,
        note,
      });
    } else if (kind === "reference") {
      const note = typeof shot.note === "string" ? shot.note.trim() : "";
      const slot = typeof shot.slot_key === "string" ? shot.slot_key.trim() : "";
      out.push({
        index: out.length + 1,
        kind: "reference",
        title:
          note ||
          slot ||
          t("outputProvenance.refItem", { index: out.length + 1 }),
        view: viewRaw || undefined,
        borrowSceneLighting: Boolean(shot.borrow_scene_lighting),
      });
    } else if (kind === "text" || typeof shot.prompt === "string") {
      const prompt = typeof shot.prompt === "string" ? shot.prompt.trim() : "";
      if (!prompt) continue;
      out.push({
        index: out.length + 1,
        kind: "text",
        title: prompt,
        view: viewRaw || undefined,
      });
    }
  }
  return out;
}

function formatConfigFieldValue(
  key: string,
  val: unknown,
  field: WorkflowField | undefined,
  rc: ColabOneOutputRunConfig,
  opts: ColabOneConfigDetailFormatOptions,
): {
  kind: ColabOneConfigDetailFieldRow["kind"];
  displayValue: string;
  rawValue?: string;
  boolValue?: boolean;
  poseShots?: ColabOneConfigDetailPoseShot[];
  isCopyable?: boolean;
} {
  if (key === "pipeline.pose_shots") {
    const shots = parseColabOneConfigPoseShots(val, opts.translateKey);
    if (shots.length > 0) {
      return {
        kind: "poses",
        displayValue: `${shots.length}`,
        poseShots: shots,
      };
    }
  }

  if (typeof val === "boolean" || field?.field_type === "boolean") {
    const b =
      typeof val === "boolean"
        ? val
        : String(val || "").trim().toLowerCase() === "true";
    return {
      kind: "boolean",
      boolValue: b,
      displayValue: b ? opts.boolOn : opts.boolOff,
    };
  }

  if (typeof val === "number" && Number.isFinite(val)) {
    return {
      kind: "number",
      displayValue: String(val),
    };
  }

  const str = String(val ?? "").trim();
  if (field?.option_labels && Object.prototype.hasOwnProperty.call(field.option_labels, str)) {
    const translated = opts.translateBackend(field.option_labels[str]);
    return {
      kind: "text",
      displayValue: translated || str,
      rawValue: translated && translated !== str ? str : undefined,
    };
  }

  if (key === "pipeline.tryon_engine") {
    const eng = formatColabOneShortEngineName(str, rc.engine_label);
    if (eng) {
      return {
        kind: "text",
        displayValue: eng,
        rawValue: eng !== str ? str : undefined,
      };
    }
  }
  if (key === "pipeline.hand_refiner_engine") {
    const refiner =
      str === "off" || str === "none"
        ? opts.boolOff
        : formatColabOneShortHandRefiner(str, rc.hand_refiner_label, rc.hand_guard);
    if (refiner) {
      return {
        kind: "text",
        displayValue: refiner,
        rawValue: refiner !== str ? str : undefined,
      };
    }
  }

  const isLong =
    field?.field_type === "textarea" || str.includes("\n") || str.length > 64;
  return {
    kind: isLong ? "longtext" : "text",
    displayValue: str,
    isCopyable: isLong || str.length > 24,
  };
}

export function buildColabOneOutputConfigDetail(
  item: Partial<WorkflowOutput> | null | undefined,
  workflow: WorkflowTemplate | null | undefined,
  opts: ColabOneConfigDetailFormatOptions,
): ColabOneOutputConfigDetailView {
  const rc = resolveColabOneOutputRunConfig(item);
  if (!rc) {
    return {
      hasDetailedParams: false,
      basicRows: [],
      advancedRows: [],
      extraRows: [],
      totalParamCount: 0,
      portableJson: "",
    };
  }

  const mergedParams: Record<string, unknown> = { ...(rc.params || {}) };
  const wfId = rc.workflow_id || workflow?.id || "";

  // Backfill structured provenance fields into mergedParams if missing so compact/API records
  // still display every known selection clearly.
  if (wfId === "fashion-tryon-h3") {
    if (rc.engine && mergedParams["pipeline.tryon_engine"] === undefined) {
      mergedParams["pipeline.tryon_engine"] = rc.engine;
    }
    if (rc.hand_guard && mergedParams["pipeline.hand_proportion_guard"] === undefined) {
      mergedParams["pipeline.hand_proportion_guard"] = rc.hand_guard;
    }
    if (rc.hand_refiner && mergedParams["pipeline.hand_refiner_engine"] === undefined) {
      mergedParams["pipeline.hand_refiner_engine"] = rc.hand_refiner;
    }
    if (rc.scene_preset && mergedParams["pipeline.scene_preset"] === undefined) {
      mergedParams["pipeline.scene_preset"] = rc.scene_preset;
    }
    if (rc.aspect_preset && mergedParams["pipeline.aspect_preset"] === undefined) {
      mergedParams["pipeline.aspect_preset"] = rc.aspect_preset;
    }
    if (
      rc.quality_tier &&
      mergedParams["pipeline.precision_mode"] === undefined &&
      mergedParams["pipeline.precision"] === undefined
    ) {
      mergedParams["pipeline.precision_mode"] = rc.quality_tier;
    }
    if (typeof rc.steps === "number" && rc.steps > 0 && mergedParams["pipeline.steps"] === undefined) {
      mergedParams["pipeline.steps"] = rc.steps;
    }
    if (typeof rc.seed === "number" && mergedParams["pipeline.seed"] === undefined) {
      mergedParams["pipeline.seed"] = rc.seed;
    }
  } else if (
    wfId === "digital-human-infinitetalk" ||
    wfId === "digital-human-longcat"
  ) {
    if (rc.tts_engine && mergedParams["pipeline.tts_engine"] === undefined) {
      mergedParams["pipeline.tts_engine"] = rc.tts_engine;
    }
    if (rc.voice_preset && mergedParams["pipeline.voice_preset"] === undefined) {
      mergedParams["pipeline.voice_preset"] = rc.voice_preset;
    }
    if (
      rc.vsr_engine &&
      mergedParams["pipeline.upscale_mode"] === undefined &&
      mergedParams["pipeline.vsr_engine"] === undefined
    ) {
      mergedParams["pipeline.upscale_mode"] = rc.vsr_engine;
    }
    if (rc.quality_tier && mergedParams["pipeline.quality_preset"] === undefined) {
      mergedParams["pipeline.quality_preset"] = rc.quality_tier;
    }
    const stepsKey =
      wfId === "digital-human-longcat"
        ? "pipeline.num_inference_steps"
        : "15.steps";
    if (
      typeof rc.steps === "number" &&
      rc.steps > 0 &&
      mergedParams[stepsKey] === undefined &&
      mergedParams["pipeline.steps"] === undefined
    ) {
      mergedParams[stepsKey] = rc.steps;
    }
    const seedKey = wfId === "digital-human-longcat" ? "pipeline.seed" : "15.seed";
    if (
      typeof rc.seed === "number" &&
      mergedParams[seedKey] === undefined &&
      mergedParams["pipeline.seed"] === undefined
    ) {
      mergedParams[seedKey] = rc.seed;
    }
  }

  const hasStructuredPoseShots =
    parseColabOneConfigPoseShots(
      mergedParams["pipeline.pose_shots"],
      opts.translateKey,
    ).length > 0;

  const basicRows: ColabOneConfigDetailFieldRow[] = [];
  const advancedRows: ColabOneConfigDetailFieldRow[] = [];
  const extraRows: ColabOneConfigDetailFieldRow[] = [];
  const consumedKeys = new Set<string>();

  const shouldSkipKey = (key: string) =>
    !key ||
    key.startsWith("_") ||
    key === "pipeline.photo_meta" ||
    key === "pipeline.model_photo_roles" ||
    key === "pipeline.garment_photo_roles" ||
    key.startsWith("pipeline.pose_ref_") ||
    key.startsWith("pipeline.pose_3d_") ||
    (hasStructuredPoseShots && LEGACY_POSE_TOGGLE_KEYS.has(key));

  const isPresentValue = (v: unknown) => {
    if (v === undefined || v === null) return false;
    if (typeof v === "string") return v.trim().length > 0;
    return true;
  };

  if (workflow?.fields?.length) {
    for (const field of workflow.fields) {
      if (field.field_type === "image" || field.field_type === "audio") continue;
      if (shouldSkipKey(field.key)) continue;
      if (!Object.prototype.hasOwnProperty.call(mergedParams, field.key)) continue;
      const val = mergedParams[field.key];
      if (!isPresentValue(val)) continue;
      consumedKeys.add(field.key);

      const formatted = formatConfigFieldValue(field.key, val, field, rc, opts);
      const isAdv =
        String(field.group || "").toLowerCase() === "advanced" ||
        ADVANCED_FALLBACK_KEYS.has(field.key);
      const row: ColabOneConfigDetailFieldRow = {
        key: field.key,
        label: stripOptionalLabelSuffix(opts.translateBackend(field.label || field.key)),
        ...formatted,
        section: isAdv ? "advanced" : "basic",
      };
      if (isAdv) {
        advancedRows.push(row);
      } else {
        basicRows.push(row);
      }
    }
  }

  // Remaining keys (e.g. workflow schema unavailable, renamed, or extra recorded keys)
  for (const key of Object.keys(mergedParams).sort()) {
    if (consumedKeys.has(key) || shouldSkipKey(key)) continue;
    const val = mergedParams[key];
    if (!isPresentValue(val)) continue;
    const formatted = formatConfigFieldValue(key, val, undefined, rc, opts);
    const label =
      opts.fallbackLabels?.[key] ||
      key.replace(/^pipeline\./, "").replace(/_/g, " ");
    const isAdv = ADVANCED_FALLBACK_KEYS.has(key);
    const row: ColabOneConfigDetailFieldRow = {
      key,
      label,
      ...formatted,
      section: workflow?.fields?.length ? "extra" : isAdv ? "advanced" : "basic",
    };
    if (row.section === "basic") {
      basicRows.push(row);
    } else if (row.section === "advanced") {
      advancedRows.push(row);
    } else {
      extraRows.push(row);
    }
  }

  const totalParamCount = basicRows.length + advancedRows.length + extraRows.length;
  const portable = buildPortableWorkflowConfig(rc, {
    name: opts.titleHint || rc.workflow_name || rc.workflow_id || undefined,
  });

  return {
    hasDetailedParams: totalParamCount > 0,
    basicRows,
    advancedRows,
    extraRows,
    totalParamCount,
    portableJson: JSON.stringify(portable, null, 2),
  };
}
