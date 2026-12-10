import { t } from "./i18n";
import type {
  ColabOneConcreteEngine,
  ColabOneEngineChoice,
  ColabOneKvCacheChoice,
  ColabOneModelFormat,
  ColabOneSpeculativeChoice,
  RuntimeStatus,
} from "./types";
import type { ColabOneGpuTarget } from "./modelCompatibility";

export interface ColabOneEngineCandidate {
  id: ColabOneConcreteEngine;
  name: string;
  available: boolean;
  recommended: boolean;
  reason: string;
}

export interface ColabOneEngineWarningAction {
  label: string;
  engine?: ColabOneEngineChoice;
  speculative_mode?: ColabOneSpeculativeChoice;
  kv_cache_mode?: ColabOneKvCacheChoice;
  context_length?: number;
}

export interface ColabOneEngineWarning {
  code:
    | "seppia_slow_quant_offload"
    | "seppia_heavy_offload"
    | "seppia_ple_ram_pressure"
    | "seppia_dflash2_offload_thrash"
    | "seppia_kv_starves_moe_cache";
  severity: "warning" | "error";
  message: string;
  action?: ColabOneEngineWarningAction;
}

export interface ColabOneEngineRecommendation {
  policy: "precision_first";
  recommended_engine: ColabOneConcreteEngine;
  effective_engine: ColabOneConcreteEngine;
  engine_label: string;
  requested_engine: ColabOneEngineChoice;
  override_rejected_reason: string;
  speculative_mode: "dflash2" | "mtp" | "off";
  drafter_id: string;
  kv_cache_mode: Exclude<ColabOneKvCacheChoice, "auto">;
  moe_cache_mib: number;
  full_vram: boolean;
  recommended_context_length: number;
  speed_tier: "ultra" | "fast" | "balanced" | "hybrid";
  estimated_tps: string;
  reason: string;
  precision_note: string;
  peak_tip: string;
  tuning: {
    attention_backend: "fa3" | "flashinfer" | "sealkv_tc" | "flash_attn";
    sglang_mem_fraction: number;
    sglang_chunked_prefill: number;
    llama_batch_size: number;
    llama_ubatch_size: number;
    llama_mtp_draft_n: number;
  };
  memory: {
    active_weight_mib: number;
    host_ple_mib: number;
    kv_cache_mib: number;
    kv_delta_from_8k_mib: number;
    drafter_mib: number;
    runtime_overhead_mib: number;
    estimated_vram_mib: number;
    elastic_kv: boolean;
    supports_ultra_long_ctx: boolean;
    seppia_fast_kernel: boolean;
    moe_residency_pct: number;
    pinned_moe_mib: number;
    ple_fits_in_ram: boolean;
  };
  warnings: ColabOneEngineWarning[];
  fallback_engines: ColabOneConcreteEngine[];
  gpu: {
    name: string;
    compute_cap: string;
    sm_label: string;
    vram_total_mib: number;
    vram_free_mib: number;
    host_ram_avail_mib: number;
    disk_free_mib: number;
  };
  model_profile: {
    format: ColabOneModelFormat;
    arch_family: string;
    is_moe: boolean;
    is_ple_hybrid: boolean;
    has_native_mtp: boolean;
    quantization: string;
    primary_mib: number;
    ple_mib: number;
    total_mib: number;
  };
  candidates: ColabOneEngineCandidate[];
}

export interface ColabOneAdvisorModelInput {
  id?: string;
  name?: string;
  description?: string;
  repo?: string;
  filename?: string;
  format?: ColabOneModelFormat;
  size?: number;
  context_length?: number;
  cpu_moe_layers?: number;
  engine?: ColabOneEngineChoice;
  speculative_mode?: ColabOneSpeculativeChoice;
  kv_cache_mode?: ColabOneKvCacheChoice;
  files?: { repo?: string; path?: string; size?: number; role?: string }[];
}

const SEPPIA_COMPUTE_CAPS = new Set(["8.6", "8.9", "12.0"]);
const SEPPIA_MODEL_FAMILIES = new Set(["qwen4-35b-a3b", "inkling-2-mini"]);
const ULTRA_LONG_CTX_FAMILIES = new Set([
  "qwen4-35b-a3b",
  "qwen4",
  "inkling-2-mini",
  "qwen3.8",
  "gemma-4",
  "deepseek-v4",
]);
const MOE_TOKEN_RE = /(?:^|[^a-z0-9])(moe|a\d+(?:\.\d+)?b)(?:[^a-z0-9]|$)/i;
const QWEN4_35B_RE = /qwen[-_.]?4[-_.\s]*35b[-_.\s]*a3b/i;
const INKLING_2_MINI_RE = /(?:inkling|caveling)[-_.\s]*2[-_.\s]*mini/i;
const COMPUTE_CAP_RE = /(\d+)\.(\d+)/;
const SM_RE = /sm_(\d{1,2})(\d)(?!\d)/i;
const SEPPIA_FAST_GGUF_RE =
  /(?:^|[^A-Z0-9])(?:UD-)?(?:IQ4_XS|Q[456]_K(?:_[A-Z0-9]+)?|NVFP4|MXFP8)(?:$|[^A-Z0-9])/i;
const SEPPIA_MIN_OFFLOAD_RESIDENCY = 0.65;
const QUANT_EXTRACT_PATTERNS: RegExp[] = [
  /(?<![A-Za-z0-9])(UD-(?:IQ|Q|TQ)\d(?:_[01K](?:_(?:XXS|XS|XL|S|M|L))?|_[A-Za-z]{1,4})?)(?![A-Za-z0-9])/i,
  /(?<![A-Za-z0-9])((?:IQ|Q|TQ)\d(?:_[01K](?:_(?:XXS|XS|XL|S|M|L))?|_[A-Za-z]{1,4}))(?![A-Za-z0-9])/i,
  /(?<![A-Za-z0-9])(NVFP4|MXFP4(?:_MOE)?|MXFP8|FP8(?:_E4M3(?:FN)?|_E5M2)?|AWQ|GPTQ|BF16|F16|F32)(?![A-Za-z0-9])/i,
  /(?<![A-Za-z0-9])(Q[2-8])(?![A-Za-z0-9])/i,
];

export function isColabOneSeppiaFastQuant(
  fmt: ColabOneModelFormat | string,
  quantization: string,
): boolean {
  if (String(fmt || "").trim().toLowerCase() === "safetensors") return true;
  return SEPPIA_FAST_GGUF_RE.test(String(quantization || "").trim().toUpperCase());
}

function inferDefaultHostRamAvailMib(vramTotalMib: number): number {
  if (vramTotalMib >= 90000) return 150000;
  if (vramTotalMib >= 70000) return 145000;
  if (vramTotalMib >= 36000) return 74000;
  if (vramTotalMib >= 20000) return 48000;
  if (vramTotalMib >= 12000) return 11500;
  return 0;
}

export function normalizeColabOneComputeCap(
  rawCap?: string | null,
  gpuName = "",
): string {
  const text = String(rawCap || "").trim();
  if (text) {
    const m = COMPUTE_CAP_RE.exec(text);
    if (m) {
      const major = Number(m[1]);
      const minor = Number(m[2]);
      if (major >= 1 && major <= 20 && minor >= 0 && minor <= 9) {
        return `${major}.${minor}`;
      }
    }
    const mSm = SM_RE.exec(text);
    if (mSm) {
      const major = Number(mSm[1]);
      const minor = Number(mSm[2]);
      if (major >= 1 && major <= 20 && minor >= 0 && minor <= 9) {
        return `${major}.${minor}`;
      }
    }
    if (/^\d{2,3}$/.test(text)) {
      const major =
        text.length === 3 ? Number(text.slice(0, 2)) : Number(text[0]);
      const minor =
        text.length === 3 ? Number(text.slice(2)) : Number(text[1]);
      if (major >= 1 && major <= 20 && minor >= 0 && minor <= 9) {
        return `${major}.${minor}`;
      }
    }
  }
  const name = String(gpuName || "").toUpperCase();
  if (!name) return "";
  if (
    name.includes("RTX PRO 6000") ||
    name.includes("RTX 50") ||
    name.includes("BLACKWELL") ||
    /\bG4\b/.test(name)
  ) {
    return "12.0";
  }
  if (name.includes("B200") || name.includes("B100") || name.includes("GB200") || name.includes("GB10")) {
    return "10.0";
  }
  if (name.includes("H200") || name.includes("H100")) return "9.0";
  if (name.includes("L40") || /\bL4\b/.test(name) || name.includes("RTX 40") || name.includes("ADA")) {
    return "8.9";
  }
  if (
    name.includes("RTX 30") ||
    /\bA10\b/.test(name) ||
    /\bA40\b/.test(name) ||
    name.includes("A6000") ||
    name.includes("A5000")
  ) {
    return "8.6";
  }
  if (name.includes("A100")) return "8.0";
  if (/\bT4\b/.test(name)) return "7.5";
  if (/\bV100\b/.test(name)) return "7.0";
  return "";
}

function computeCapTuple(cap: string): [number, number] {
  const m = /^(\d+)\.(\d+)$/.exec((cap || "").trim());
  if (!m) return [0, 0];
  return [Number(m[1]), Number(m[2])];
}

export function formatColabOneSmLabel(cap: string): string {
  const [major, minor] = computeCapTuple(cap);
  return major > 0 ? `sm_${major}${minor}` : "";
}

function inferModelProfile(model: ColabOneAdvisorModelInput) {
  const mid = String(model.id || "");
  const name = String(model.name || "");
  const desc = String(model.description || "");
  const rawFiles = Array.isArray(model.files) ? model.files : [];
  const filePaths: string[] = [];
  const repos: string[] = [];
  if (model.filename) filePaths.push(model.filename);
  if (model.repo) repos.push(model.repo);

  let totalBytes = 0;
  let hasSafetensors = false;
  let hasGguf = false;
  const weightSizes: [string, number][] = [];

  for (const f of rawFiles) {
    const fp = String(f?.path || "");
    const rp = String(f?.repo || "");
    const sz = Number(f?.size || 0);
    const role = String(f?.role || "model");
    if (fp) {
      filePaths.push(fp);
      const low = fp.toLowerCase();
      if (low.endsWith(".safetensors")) hasSafetensors = true;
      else if (low.endsWith(".gguf")) hasGguf = true;
    }
    if (rp) repos.push(rp);
    if (sz > 0) {
      totalBytes += sz;
      if (role === "model" || role === "shard") weightSizes.push([fp, sz]);
    }
  }
  if (model.filename) {
    const low = model.filename.toLowerCase();
    if (low.endsWith(".safetensors")) hasSafetensors = true;
    else if (low.endsWith(".gguf")) hasGguf = true;
  }
  if (totalBytes <= 0) totalBytes = Number(model.size || 0);

  let format: ColabOneModelFormat = "gguf";
  if (model.format === "safetensors" || model.format === "gguf") {
    format = model.format;
  } else if (hasSafetensors && !hasGguf) {
    format = "safetensors";
  }

  const archParts = [name, desc, ...repos, ...filePaths];
  if (mid && !mid.toLowerCase().startsWith("hf-")) archParts.unshift(mid);
  const archText = archParts.join(" ");
  const archLow = archText.toLowerCase();

  let archFamily = "generic";
  if (QWEN4_35B_RE.test(archText)) archFamily = "qwen4-35b-a3b";
  else if (INKLING_2_MINI_RE.test(archText)) archFamily = "inkling-2-mini";
  else if (
    archLow.includes("qwen3.8") ||
    archLow.includes("qwen3_8") ||
    archLow.includes("flash-next") ||
    archLow.includes("flash_next")
  ) {
    archFamily = "qwen3.8";
  } else if (archLow.includes("qwen4") || archLow.includes("qwen-4") || archLow.includes("qwen_4")) {
    archFamily = "qwen4";
  } else if (archLow.includes("glm-5") || archLow.includes("glm5")) {
    archFamily = "glm-5";
  } else if (archLow.includes("deepseek-v4") || archLow.includes("deepseek_v4") || archLow.includes("deepseek4")) {
    archFamily = "deepseek-v4";
  } else if (archLow.includes("deepseek-v3") || archLow.includes("deepseek_v3") || archLow.includes("deepseek-r1")) {
    archFamily = "deepseek-v3";
  } else if (archLow.includes("gemma-4") || archLow.includes("gemma4")) {
    archFamily = "gemma-4";
  } else if (archLow.includes("qwen")) {
    archFamily = "qwen";
  }

  const isMoe =
    Number(model.cpu_moe_layers || 0) > 0 ||
    ["qwen4-35b-a3b", "qwen4", "qwen3.8", "glm-5", "deepseek-v4", "deepseek-v3", "inkling-2-mini"].includes(
      archFamily,
    ) ||
    MOE_TOKEN_RE.test(archLow) ||
    ["mixtral", "qwen3-next", "qwen3_next", "kimi-k2", "kimi_k2"].some((t) => archLow.includes(t));

  const isMla =
    ["deepseek-v3", "deepseek-v4", "glm-5"].includes(archFamily) ||
    archLow.includes("kimi") ||
    archLow.includes("mla");

  const isPleHybrid =
    ["qwen4-35b-a3b", "qwen4", "qwen3.8", "deepseek-v4", "gemma-4"].includes(archFamily) ||
    ["flash-next", "flash_next", "engram", "ple"].some((t) => archLow.includes(t));

  const hasNativeMtp = ["qwen4-35b-a3b", "qwen4", "deepseek-v3", "deepseek-v4", "glm-5"].includes(
    archFamily,
  );
  const dflash2DrafterId = archFamily === "qwen4-35b-a3b" ? "qwen4-35b-a3b-dflash2" : "";

  let primaryBytes = totalBytes;
  let pleBytes = 0;
  if (
    format === "gguf" &&
    (archFamily === "qwen4-35b-a3b" || archFamily === "qwen4") &&
    weightSizes.length === 2 &&
    weightSizes[0][1] > 0 &&
    weightSizes[1][1] > 0
  ) {
    primaryBytes = weightSizes[0][1];
    pleBytes = weightSizes[1][1];
  } else if (
    (archFamily === "qwen4-35b-a3b" || archFamily === "qwen4") &&
    totalBytes > 0
  ) {
    // 2-shard Qwen4 GGUF from Hub file summary (total size only) or Safetensors: ~35% is host PLE.
    pleBytes = Math.round(totalBytes * 0.35);
    primaryBytes = Math.max(1, totalBytes - pleBytes);
  }

  let quantization = format === "safetensors" ? "BF16" : "GGUF";
  const quantCandidates = [...filePaths, desc, name, ...repos].filter(Boolean);
  outerQuant: for (const candidate of quantCandidates) {
    const cleaned = candidate.replace(/(?:[-_]\d{5}-of-\d{5})?\.gguf$/i, "");
    for (const pat of QUANT_EXTRACT_PATTERNS) {
      const m = pat.exec(cleaned);
      if (m && m[1]) {
        quantization = m[1].toUpperCase();
        break outerQuant;
      }
    }
  }

  return {
    format,
    arch_family: archFamily,
    is_moe: isMoe,
    is_mla: isMla,
    is_ple_hybrid: isPleHybrid,
    has_native_mtp: hasNativeMtp,
    dflash2_drafter_id: dflash2DrafterId,
    seppia_supported_model: SEPPIA_MODEL_FAMILIES.has(archFamily),
    total_bytes: totalBytes,
    primary_bytes: primaryBytes,
    ple_bytes: pleBytes,
    quantization,
  };
}

function estimateKvMib(
  archFamily: string,
  isPleHybrid: boolean,
  primaryMib: number,
  ctx: number,
  kvMode: string,
): number {
  const safeCtx = Math.max(512, ctx || 8192);
  let bf16Per8k: number;
  let constStateMib: number;
  if (["qwen4-35b-a3b", "qwen4", "inkling-2-mini"].includes(archFamily)) {
    // 10 QSA layers (2 KV heads x 256 head_dim + block-4 MQA indexer) ~ 20.6 KiB/tok BF16 (~165 MiB / 8K)
    // + 30 Gated DeltaNet linear-attention layers ~ 32 MiB O(1) constant state
    bf16Per8k = 165;
    constStateMib = 32;
  } else if (["qwen3.8", "deepseek-v4", "deepseek-v3", "glm-5"].includes(archFamily)) {
    bf16Per8k = 280;
    constStateMib = 32;
  } else if (archFamily === "gemma-4") {
    bf16Per8k = 240;
    constStateMib = 192;
  } else if (isPleHybrid) {
    bf16Per8k = 280;
    constStateMib = 32;
  } else {
    constStateMib = 0;
    if (primaryMib < 4096) bf16Per8k = 160;
    else if (primaryMib < 12288) bf16Per8k = 320;
    else if (primaryMib < 30720) bf16Per8k = 512;
    else bf16Per8k = 1024;
  }
  const scale: Record<string, number> = {
    bf16: 1.0,
    q8_0: 0.53,
    seal4: 0.28,
    q4_0: 0.29,
    seal2: 0.16,
  };
  return Math.max(
    32,
    Math.round(constStateMib + (safeCtx / 8192) * bf16Per8k * (scale[kvMode] ?? 0.53)),
  );
}

function estimateRuntimeOverheadMib(primaryMib: number): number {
  if (primaryMib <= 0) return 0;
  if (primaryMib < 512) return Math.round(primaryMib * 0.15 + 128);
  return Math.round(Math.min(1536, Math.max(384, primaryMib * 0.04 + 384)));
}

function computeLlamaMoeCacheMib(
  vramTotalMib: number,
  vramFreeMib: number,
  primaryMib: number,
  kvMib: number,
): number {
  if (vramFreeMib <= 0 || primaryMib <= 0) return 0;
  if (primaryMib * 1.06 + kvMib + 1280 <= vramFreeMib) return 0;
  const roundGib = (mib: number) => Math.max(1024, Math.round(mib / 1024) * 1024);
  if (vramTotalMib >= 90000) return Math.min(24576, Math.max(12288, roundGib(vramFreeMib * 0.28)));
  if (vramTotalMib >= 75000) return Math.min(20480, Math.max(12288, roundGib(vramFreeMib * 0.25)));
  if (vramTotalMib >= 36000) return Math.min(8192, Math.max(6144, roundGib(vramFreeMib * 0.22)));
  if (vramTotalMib >= 20000) return Math.min(4096, Math.max(3072, roundGib(vramFreeMib * 0.18)));
  if (vramTotalMib >= 12000) return 1536;
  return 0;
}

function estimateSpeedBand(
  engine: ColabOneConcreteEngine,
  specMode: "dflash2" | "mtp" | "off",
  cap: string,
  fullVram: boolean,
  isMoe: boolean,
  gpuName: string,
  seppiaFastKernel = true,
  seppiaMoeResidency = 1.0,
  seppiaPleFitsInRam = true,
): ["ultra" | "fast" | "balanced" | "hybrid", string] {
  const nameUp = (gpuName || "").toUpperCase();
  const isL4 = /\bL4\b/.test(nameUp) && !nameUp.includes("L40");
  const isT4 = /\bT4\b/.test(nameUp);
  const isBlackwell = cap === "12.0" || cap === "10.0" || /\bG4\b/.test(nameUp) || nameUp.includes("PRO 6000");
  const isHopper = cap === "9.0" || nameUp.includes("H100") || nameUp.includes("H200");
  const isA100 = cap === "8.0" || nameUp.includes("A100");

  if (engine === "seppia") {
    const seppiaCliff =
      !fullVram &&
      (!seppiaFastKernel ||
        seppiaMoeResidency < SEPPIA_MIN_OFFLOAD_RESIDENCY ||
        !seppiaPleFitsInRam);
    if (isBlackwell) {
      if (fullVram) {
        if (!seppiaFastKernel) {
          if (specMode === "dflash2") return ["ultra", "260-480 tok/s"];
          if (specMode === "mtp") return ["fast", "190-340 tok/s"];
          return ["fast", "130-220 tok/s"];
        }
        if (specMode === "dflash2") return ["ultra", "450-850 tok/s"];
        if (specMode === "mtp") return ["ultra", "320-600 tok/s"];
        return ["fast", "200-340 tok/s"];
      }
      if (seppiaCliff) return ["hybrid", "25-65 tok/s"];
      return ["fast", specMode === "mtp" ? "180-320 tok/s" : "140-260 tok/s"];
    }
    if (isL4) {
      if (fullVram) {
        if (!seppiaFastKernel) {
          if (specMode === "dflash2") return ["fast", "110-180 tok/s"];
          if (specMode === "mtp") return ["fast", "80-130 tok/s"];
          return ["balanced", "55-90 tok/s"];
        }
        if (specMode === "dflash2") return ["ultra", "180-280 tok/s"];
        if (specMode === "mtp") return ["fast", "120-185 tok/s"];
        return ["fast", "80-120 tok/s"];
      }
      if (seppiaCliff) return ["hybrid", "12-30 tok/s"];
      if (specMode === "mtp") return ["fast", "85-145 tok/s"];
      if (specMode === "dflash2") return ["balanced", "55-100 tok/s"];
      return ["balanced", "55-95 tok/s"];
    }
    if (fullVram) {
      if (!seppiaFastKernel) {
        return ["fast", specMode !== "off" ? "180-340 tok/s" : "110-180 tok/s"];
      }
      if (specMode === "dflash2") return ["ultra", "350-750 tok/s"];
      if (specMode === "mtp") return ["ultra", "280-550 tok/s"];
      return ["fast", "160-260 tok/s"];
    }
    if (seppiaCliff) return ["hybrid", "15-40 tok/s"];
    return [
      "fast",
      specMode === "mtp"
        ? "105-200 tok/s"
        : specMode === "dflash2"
          ? "75-150 tok/s"
          : "65-120 tok/s",
    ];
  }

  if (engine === "sglang") {
    if (isBlackwell || isHopper) {
      if (specMode === "dflash2") return ["ultra", "350-900+ tok/s"];
      if (specMode === "mtp") return ["ultra", "220-480 tok/s"];
      return [
        "ultra",
        t("models.engineSpeedSingleBatch", {
          single: "140-260 tok/s",
          batch: "850+ tok/s",
        }),
      ];
    }
    if (isA100) {
      if (specMode === "dflash2") return ["ultra", "200-420 tok/s"];
      if (specMode === "mtp") return ["fast", "140-280 tok/s"];
      return [
        "fast",
        t("models.engineSpeedSingleBatch", {
          single: "95-160 tok/s",
          batch: "500+ tok/s",
        }),
      ];
    }
    if (isL4) {
      if (specMode === "dflash2") return ["fast", "140-230 tok/s"];
      if (specMode === "mtp") return ["fast", "100-170 tok/s"];
      return ["balanced", "65-110 tok/s"];
    }
    return ["fast", "100-220 tok/s"];
  }

  if (fullVram) {
    if (isBlackwell || isHopper) {
      return [specMode === "mtp" ? "ultra" : "fast", specMode === "mtp" ? "180-320 tok/s" : "110-190 tok/s"];
    }
    if (isA100) {
      return ["fast", specMode === "mtp" ? "110-190 tok/s" : "75-130 tok/s"];
    }
    if (isL4) {
      return [specMode === "mtp" ? "fast" : "balanced", specMode === "mtp" ? "105-165 tok/s" : "75-115 tok/s"];
    }
    if (isT4) return ["balanced", "40-75 tok/s"];
    return ["fast", "80-150 tok/s"];
  }
  if (isMoe) {
    if (isBlackwell || isHopper || isA100) {
      return ["balanced", specMode === "mtp" ? "55-110 tok/s" : "40-80 tok/s"];
    }
    if (isL4) {
      return ["balanced", specMode === "mtp" ? "45-85 tok/s" : "35-60 tok/s"];
    }
  }
  return ["hybrid", "15-40 tok/s"];
}

const STATIC_TIER_USABLE_VRAM_MIB: Record<string, number> = {
  G4: 97887,
  H100: 81559,
  A100_80: 81920,
  A100_40: 40960,
  L4: 23034,
  T4: 15360,
};

export function recommendColabOneInferencePlan(
  model: ColabOneAdvisorModelInput,
  targetGpu?: ColabOneGpuTarget | null,
  runtime?: RuntimeStatus | null,
  overrides?: {
    context_length?: number;
    engine?: ColabOneEngineChoice;
    speculative_mode?: ColabOneSpeculativeChoice;
    kv_cache_mode?: ColabOneKvCacheChoice;
  },
): ColabOneEngineRecommendation {
  const useLiveGpu =
    (!targetGpu || targetGpu.id === "CURRENT") &&
    Boolean(runtime?.gpu?.total_mib && runtime.gpu.total_mib > 0);
  const gpuName = useLiveGpu
    ? String(runtime?.gpu?.name || "")
    : String(targetGpu?.label || targetGpu?.shortLabel || targetGpu?.id || "");
  const vramTotalMib = useLiveGpu
    ? Math.max(0, Number(runtime?.gpu?.total_mib || 0))
    : Math.max(
        0,
        Number(
          (targetGpu?.id && STATIC_TIER_USABLE_VRAM_MIB[targetGpu.id]) ||
            targetGpu?.vramMib ||
            0,
        ),
      );
  const hasReleasableWorkload =
    useLiveGpu &&
    Boolean(
      runtime?.loaded_model ||
        runtime?.active_engine === "llama" ||
        runtime?.active_engine === "comfyui" ||
        runtime?.comfyui?.running,
    );
  const vramUsedMib = useLiveGpu
    ? hasReleasableWorkload
      ? Math.min(350, Math.max(0, Number(runtime?.gpu?.used_mib || 0)))
      : Math.max(0, Number(runtime?.gpu?.used_mib || 0))
    : 300;
  const vramFreeMib = vramTotalMib > 0 ? Math.max(0, vramTotalMib - vramUsedMib) : 0;
  const liveTotalRamBytes = Number(runtime?.resources?.memory?.total_bytes || 0);
  const liveAvailRamBytes = Number(runtime?.resources?.memory?.available_bytes || 0);
  const hostRamAvailMib = useLiveGpu
    ? Math.round(
        (hasReleasableWorkload && liveTotalRamBytes > 0
          ? Math.max(liveAvailRamBytes, liveTotalRamBytes * 0.88)
          : liveAvailRamBytes > 0
            ? liveAvailRamBytes
            : liveTotalRamBytes * 0.88) /
          (1024 * 1024),
      )
    : Math.round(Number(targetGpu?.hostRamGb || 0) * 0.9 * 1024);
  const diskFreeMib = useLiveGpu
    ? Math.round(Number(runtime?.disk_free || 0) / (1024 * 1024))
    : Math.round(Number(targetGpu?.diskFreeGb || 0) * 1024);
  const computeCap = normalizeColabOneComputeCap(
    useLiveGpu ? runtime?.gpu?.compute_cap : "",
    gpuName,
  );
  const capTuple = computeCapTuple(computeCap);

  const profile = inferModelProfile(model);
  const fmt = profile.format;
  const primaryMib = profile.primary_bytes / (1024 * 1024);
  const totalMib = profile.total_bytes / (1024 * 1024);
  const pleMib = profile.ple_bytes / (1024 * 1024);

  const ctx = Math.max(
    512,
    Number(overrides?.context_length ?? model.context_length ?? 8192),
  );
  const reqEngine: ColabOneEngineChoice =
    overrides?.engine ?? model.engine ?? "auto";
  const reqSpec: ColabOneSpeculativeChoice =
    overrides?.speculative_mode ?? model.speculative_mode ?? "auto";
  const reqKv: ColabOneKvCacheChoice =
    overrides?.kv_cache_mode ?? model.kv_cache_mode ?? "auto";

  // First-principles 3-tier storage + operator fast-path evaluation for Seppia.
  const quantLabel = String(profile.quantization || "");
  const seppiaFastKernel = isColabOneSeppiaFastQuant(fmt, quantLabel);
  const effHostRamMib =
    hostRamAvailMib > 0 ? hostRamAvailMib : inferDefaultHostRamAvailMib(vramTotalMib);
  const usableVramMib = vramFreeMib > 0 ? Math.max(0, vramFreeMib - 512) : 0;
  const seppiaInitKvMode =
    reqKv === "bf16" || reqKv === "q8_0" || reqKv === "seal4" || reqKv === "seal2"
      ? reqKv
      : ctx > 262144
        ? "seal2"
        : primaryMib + 1536 > usableVramMib
          ? "seal4"
          : "q8_0";
  const seppiaInitKvMib = estimateKvMib(
    profile.arch_family,
    profile.is_ple_hybrid,
    primaryMib,
    Math.min(ctx, 16384),
    seppiaInitKvMode,
  );
  const seppiaMoeRatio = profile.is_moe ? 0.88 : 0;
  const moeTotalMib = primaryMib * seppiaMoeRatio;
  const denseNonExpertMib = primaryMib - moeTotalMib;
  const seppiaInitFullVram =
    vramFreeMib > 0 &&
    primaryMib > 0 &&
    primaryMib + seppiaInitKvMib + 768 <= usableVramMib;
  const seppiaFullVramWithDflash2 =
    vramFreeMib > 0 &&
    primaryMib > 0 &&
    primaryMib + seppiaInitKvMib + 768 + 768 <= usableVramMib;
  let seppiaMoeResidencyBase = 1.0;
  if (vramFreeMib > 0 && moeTotalMib > 0 && !seppiaInitFullVram) {
    const vramForMoe = Math.max(
      0,
      usableVramMib - denseNonExpertMib - seppiaInitKvMib - 768,
    );
    seppiaMoeResidencyBase = Math.min(1.0, vramForMoe / moeTotalMib);
  }
  const seppiaPinnedMoeBaseMib = seppiaInitFullVram ? 0 : Math.round(moeTotalMib);
  const seppiaEmbedPinnedMib = profile.is_ple_hybrid ? 970 : 0;
  const seppiaPleFitsInRam =
    pleMib <= 0 || effHostRamMib <= 0
      ? true
      : effHostRamMib - seppiaPinnedMoeBaseMib - seppiaEmbedPinnedMib >= pleMib + 4096;

  let seppiaOk = false;
  let seppiaAutoSuitable = false;
  let seppiaReason = "";
  if (!profile.seppia_supported_model) {
    seppiaReason = t("models.engineReasonSeppiaUnsupportedModel");
  } else if (computeCap && !SEPPIA_COMPUTE_CAPS.has(computeCap)) {
    seppiaReason = t("models.engineReasonSeppiaUnsupportedGpu", {
      sm: formatColabOneSmLabel(computeCap) || computeCap,
    });
  } else if (!computeCap && vramTotalMib > 0) {
    seppiaReason = t("models.engineReasonSeppiaUnknownGpu");
  } else {
    seppiaOk = true;
    seppiaAutoSuitable = true;
    if (vramFreeMib > 0 && primaryMib > 0 && !seppiaInitFullVram) {
      const hasCliff =
        !seppiaFastKernel ||
        seppiaMoeResidencyBase < SEPPIA_MIN_OFFLOAD_RESIDENCY ||
        !seppiaPleFitsInRam;
      const pct = Math.round(seppiaMoeResidencyBase * 100);
      if (fmt === "gguf" && hasCliff) {
        seppiaAutoSuitable = false;
        seppiaReason = !seppiaFastKernel
          ? t("models.engineReasonSeppiaSlowQuantOffload", {
              quant: quantLabel || "GGUF",
              pct,
            })
          : !seppiaPleFitsInRam
            ? t("models.engineReasonSeppiaPleRamCliff")
            : t("models.engineReasonSeppiaHeavyOffload", { pct });
      } else {
        seppiaReason = t("models.engineReasonSeppiaFastPool", { pct });
      }
    } else {
      seppiaReason = t("models.engineReasonSeppiaFullVram");
    }
  }

  let sglangOk = false;
  let sglangReason = "";
  if (fmt !== "safetensors") {
    sglangReason = t("models.engineReasonSglangNeedSafetensors");
  } else if (computeCap && capTuple[0] < 8) {
    sglangReason = t("models.engineReasonSglangNeedAmpere", {
      sm: formatColabOneSmLabel(computeCap),
    });
  } else if (vramTotalMib > 0 && primaryMib > 0 && primaryMib * 1.05 > vramTotalMib) {
    sglangReason = t("models.engineReasonSglangNeedVram");
  } else {
    sglangOk = true;
    sglangReason = t("models.engineReasonSglangReady");
  }

  const llamaOk = fmt === "gguf";
  const llamaReason = !llamaOk
    ? t("models.engineReasonLlamaNeedGguf")
    : profile.is_moe && vramFreeMib > 0 && primaryMib * 1.06 + 1536 > vramFreeMib
      ? t("models.engineReasonLlamaMoeCache")
      : profile.has_native_mtp
        ? t("models.engineReasonLlamaMtp")
        : t("models.engineReasonLlamaUniversal");

  let recommendedEngine: ColabOneConcreteEngine;
  if (fmt === "safetensors") {
    if (sglangOk && (vramTotalMib >= 36000 || !seppiaOk)) {
      recommendedEngine = "sglang";
    } else if (seppiaOk) {
      recommendedEngine = "seppia";
    } else {
      recommendedEngine = "sglang";
    }
  } else {
    recommendedEngine = seppiaAutoSuitable ? "seppia" : "llama_cpp";
  }

  const okMap: Record<ColabOneConcreteEngine, boolean> = {
    seppia: seppiaOk,
    sglang: sglangOk,
    llama_cpp: llamaOk,
  };
  const reasonMap: Record<ColabOneConcreteEngine, string> = {
    seppia: seppiaReason,
    sglang: sglangReason,
    llama_cpp: llamaReason,
  };

  let overrideRejectedReason = "";
  let effectiveEngine: ColabOneConcreteEngine = recommendedEngine;
  if (reqEngine !== "auto") {
    if (okMap[reqEngine]) {
      effectiveEngine = reqEngine;
    } else {
      overrideRejectedReason = reasonMap[reqEngine];
      effectiveEngine = recommendedEngine;
    }
  }

  let effectiveSpec: "dflash2" | "mtp" | "off" = "off";
  let drafterId = "";
  if (reqSpec === "off") {
    effectiveSpec = "off";
  } else if (effectiveEngine === "seppia") {
    if (reqSpec === "dflash2") {
      if (profile.dflash2_drafter_id) {
        effectiveSpec = "dflash2";
        drafterId = profile.dflash2_drafter_id;
      } else if (profile.has_native_mtp) {
        effectiveSpec = "mtp";
      }
    } else if (reqSpec === "mtp") {
      if (profile.has_native_mtp) effectiveSpec = "mtp";
    } else {
      const canFullVramDflash2 = vramFreeMib <= 0 || seppiaFullVramWithDflash2;
      if (canFullVramDflash2 && profile.dflash2_drafter_id) {
        effectiveSpec = "dflash2";
        drafterId = profile.dflash2_drafter_id;
      } else if (
        profile.has_native_mtp &&
        (vramFreeMib <= 0 || seppiaMoeResidencyBase >= SEPPIA_MIN_OFFLOAD_RESIDENCY)
      ) {
        effectiveSpec = "mtp";
      } else {
        effectiveSpec = "off";
      }
    }
  } else if (effectiveEngine === "sglang") {
    if ((reqSpec === "auto" || reqSpec === "dflash2") && profile.dflash2_drafter_id) {
      effectiveSpec = "dflash2";
      drafterId = profile.dflash2_drafter_id;
    } else if ((reqSpec === "auto" || reqSpec === "mtp") && profile.has_native_mtp) {
      effectiveSpec = "mtp";
    }
  } else if (profile.has_native_mtp) {
    effectiveSpec = "mtp";
  }

  const runtimeOverheadMib = estimateRuntimeOverheadMib(primaryMib);
  const drafterVramMib = effectiveSpec === "dflash2" ? 760 : 0;
  const headroomMib = Math.max(0, vramFreeMib - primaryMib - drafterVramMib - runtimeOverheadMib);

  const resolveKvForCtx = (targetCtx: number): Exclude<ColabOneKvCacheChoice, "auto"> => {
    if (reqKv !== "auto") {
      let chosen: Exclude<ColabOneKvCacheChoice, "auto"> = reqKv;
      if (effectiveEngine === "llama_cpp" && (chosen === "seal4" || chosen === "seal2")) {
        chosen = chosen === "seal4" ? "q8_0" : "q4_0";
      } else if (
        effectiveEngine === "sglang" &&
        (chosen === "seal4" || chosen === "seal2" || chosen === "q4_0")
      ) {
        chosen = "q8_0";
      }
      return chosen;
    }
    if (effectiveEngine === "seppia") {
      const bf16Need = estimateKvMib(profile.arch_family, profile.is_ple_hybrid, primaryMib, targetCtx, "bf16");
      const q8Need = estimateKvMib(profile.arch_family, profile.is_ple_hybrid, primaryMib, targetCtx, "q8_0");
      if (headroomMib >= bf16Need && targetCtx <= 65536) return "bf16";
      if (headroomMib >= q8Need && targetCtx <= 262144) return "q8_0";
      if (targetCtx <= 262144) return "seal4";
      return "seal2";
    }
    if (effectiveEngine === "sglang") {
      const bf16Need = estimateKvMib(profile.arch_family, profile.is_ple_hybrid, primaryMib, targetCtx, "bf16");
      return headroomMib >= bf16Need || capTuple[0] < 8 || (capTuple[0] === 8 && capTuple[1] < 9)
        ? "bf16"
        : "q8_0";
    }
    const q8Need = estimateKvMib(profile.arch_family, profile.is_ple_hybrid, primaryMib, targetCtx, "q8_0");
    if (
      !profile.is_mla &&
      (targetCtx >= 262144 || (vramFreeMib > 0 && headroomMib < q8Need && targetCtx >= 131072))
    ) {
      return "q4_0";
    }
    return "q8_0";
  };

  const effectiveKv = resolveKvForCtx(ctx);
  const kvMib = estimateKvMib(profile.arch_family, profile.is_ple_hybrid, primaryMib, ctx, effectiveKv);
  const baseKv8kMib = estimateKvMib(
    profile.arch_family,
    profile.is_ple_hybrid,
    primaryMib,
    8192,
    resolveKvForCtx(8192),
  );
  const kvDeltaFrom8kMib = ctx > 8192 ? Math.max(0, kvMib - baseKv8kMib) : 0;
  const activeWeightMib = Math.round(primaryMib);
  const hostPleMib = Math.round(pleMib);
  const estimatedVramMib =
    activeWeightMib > 0
      ? activeWeightMib + kvMib + drafterVramMib + runtimeOverheadMib
      : 0;
  const supportsUltraLongCtx =
    effectiveEngine === "seppia" ||
    effectiveEngine === "sglang" ||
    ULTRA_LONG_CTX_FAMILIES.has(profile.arch_family) ||
    profile.is_ple_hybrid;
  const fullVram =
    effectiveEngine === "seppia"
      ? effectiveSpec === "dflash2"
        ? seppiaFullVramWithDflash2
        : seppiaInitFullVram
      : vramFreeMib > 0 && estimatedVramMib > 0 && estimatedVramMib <= vramFreeMib;
  let seppiaMoeResidencyEff = fullVram ? 1.0 : seppiaMoeResidencyBase;
  if (effectiveEngine === "seppia" && vramFreeMib > 0 && moeTotalMib > 0 && !fullVram) {
    const vramForMoeEff = Math.max(
      0,
      usableVramMib -
        denseNonExpertMib -
        seppiaInitKvMib -
        768 -
        (effectiveSpec === "dflash2" ? 768 : 0),
    );
    seppiaMoeResidencyEff = Math.min(1.0, vramForMoeEff / moeTotalMib);
  }
  const moeResidencyPct = Math.round(
    Math.max(0, Math.min(1, seppiaMoeResidencyEff)) * 100,
  );
  const pinnedMoeMib =
    effectiveEngine !== "seppia" || fullVram ? 0 : Math.round(moeTotalMib);
  const pleFitsInRam =
    effectiveEngine !== "seppia" || pleMib <= 0 || effHostRamMib <= 0
      ? true
      : effHostRamMib - pinnedMoeMib - seppiaEmbedPinnedMib >= pleMib + 4096;
  const moeCacheMib =
    effectiveEngine === "llama_cpp" && profile.is_moe && !fullVram
      ? computeLlamaMoeCacheMib(vramTotalMib, vramFreeMib, primaryMib, kvMib)
      : 0;

  let recommendedCtx = 16384;
  if (effectiveEngine === "seppia") recommendedCtx = fullVram ? 131072 : 32768;
  else if (effectiveEngine === "sglang") recommendedCtx = vramTotalMib >= 75000 ? 131072 : 32768;
  else if (fullVram && vramTotalMib >= 36000) recommendedCtx = 65536;
  else if ((fullVram || profile.is_ple_hybrid) && vramTotalMib >= 20000) recommendedCtx = 32768;
  else recommendedCtx = vramTotalMib >= 20000 ? 16384 : 8192;

  const [speedTier, estimatedTps] = estimateSpeedBand(
    effectiveEngine,
    effectiveSpec,
    computeCap,
    fullVram,
    profile.is_moe,
    gpuName,
    seppiaFastKernel,
    seppiaMoeResidencyEff,
    pleFitsInRam,
  );

  const precisionNote =
    !fullVram && profile.is_moe
      ? effectiveEngine === "seppia"
        ? t("models.enginePrecisionSeppiaPoolPct", { pct: moeResidencyPct })
        : moeCacheMib > 0
          ? t("models.enginePrecisionLlamaCache", { mib: moeCacheMib })
          : t("models.enginePrecisionHybrid")
      : t("models.enginePrecisionFullVram");

  const warnings: ColabOneEngineWarning[] = [];
  if (effectiveEngine === "seppia" && vramFreeMib > 0 && primaryMib > 0) {
    if (!fullVram && !seppiaFastKernel) {
      warnings.push({
        code: "seppia_slow_quant_offload",
        severity: "warning",
        message: t("models.engineWarnSeppiaSlowQuantOffload", {
          quant: quantLabel || "GGUF",
          pct: moeResidencyPct,
        }),
        action: llamaOk
          ? {
              label: t("models.engineWarnActionSwitchLlama"),
              engine: "llama_cpp",
            }
          : undefined,
      });
    }
    if (
      !fullVram &&
      seppiaFastKernel &&
      seppiaMoeResidencyEff < SEPPIA_MIN_OFFLOAD_RESIDENCY
    ) {
      warnings.push({
        code: "seppia_heavy_offload",
        severity: "warning",
        message: t("models.engineWarnSeppiaHeavyOffload", {
          pct: moeResidencyPct,
        }),
        action: llamaOk
          ? {
              label: t("models.engineWarnActionSwitchLlama"),
              engine: "llama_cpp",
            }
          : undefined,
      });
    }
    if (!fullVram && !pleFitsInRam && pinnedMoeMib > 0) {
      warnings.push({
        code: "seppia_ple_ram_pressure",
        severity: "warning",
        message: t("models.engineWarnSeppiaPleRamPressure", {
          pinnedGb: (pinnedMoeMib / 1024).toFixed(1),
          pleGb: (pleMib / 1024).toFixed(1),
        }),
        action: llamaOk
          ? {
              label: t("models.engineWarnActionSwitchLlama"),
              engine: "llama_cpp",
            }
          : undefined,
      });
    }
    if (!fullVram && effectiveSpec === "dflash2") {
      const fallbackSpec: ColabOneSpeculativeChoice =
        profile.has_native_mtp &&
        seppiaMoeResidencyEff >= SEPPIA_MIN_OFFLOAD_RESIDENCY
          ? "mtp"
          : "off";
      warnings.push({
        code: "seppia_dflash2_offload_thrash",
        severity: "warning",
        message: t("models.engineWarnSeppiaDflash2Thrash", {
          pct: moeResidencyPct,
        }),
        action: {
          label:
            fallbackSpec === "mtp"
              ? t("models.engineWarnActionUseMtp")
              : t("models.engineWarnActionDisableSpec"),
          speculative_mode: fallbackSpec,
        },
      });
    }
    const kvExceedsVramHeadroom =
      !fullVram || primaryMib + kvMib + drafterVramMib + 768 > usableVramMib;
    if (kvExceedsVramHeadroom && effectiveKv !== "seal2" && kvMib >= 2048) {
      const ctxLabel = ctx >= 1048576 ? "1M" : `${Math.round(ctx / 1024)}K`;
      warnings.push({
        code: "seppia_kv_starves_moe_cache",
        severity: "warning",
        message: t("models.engineWarnSeppiaKvStarvesMoe", {
          ctx: ctxLabel,
          kv: effectiveKv.toUpperCase(),
          kvGb: (kvMib / 1024).toFixed(1),
        }),
        action: {
          label: t("models.engineWarnActionUseSeal2"),
          kv_cache_mode: "seal2",
        },
      });
    }
  }

  const gpuNameUp = gpuName.toUpperCase();
  const isHopperGpu = capTuple[0] === 9 || gpuNameUp.includes("H100") || gpuNameUp.includes("H200");
  const isBlackwellGpu =
    capTuple[0] >= 10 || gpuNameUp.includes("PRO 6000") || /\bG4\b/.test(gpuNameUp);
  const isL4Gpu = /\bL4\b/.test(gpuNameUp) && !gpuNameUp.includes("L40");
  const isT4Gpu =
    (capTuple[0] === 7 && capTuple[1] === 5) || /\bT4\b/.test(gpuNameUp);

  const attentionBackend: "fa3" | "flashinfer" | "sealkv_tc" | "flash_attn" =
    effectiveEngine === "sglang"
      ? isHopperGpu
        ? "fa3"
        : "flashinfer"
      : effectiveEngine === "seppia"
        ? "sealkv_tc"
        : "flash_attn";

  let sgMemFrac = 0.85;
  let sgChunked = 4096;
  if (vramTotalMib >= 75000) {
    sgMemFrac = isHopperGpu || isBlackwellGpu ? 0.9 : 0.88;
    sgChunked = isHopperGpu || isBlackwellGpu ? 16384 : 8192;
  } else if (vramTotalMib >= 36000) {
    sgMemFrac = effectiveSpec === "dflash2" ? 0.82 : 0.86;
    sgChunked = 8192;
  } else {
    sgMemFrac = effectiveSpec === "dflash2" ? 0.81 : 0.85;
    sgChunked = 4096;
  }

  let llamaBatchSize = 0;
  let llamaUbatchSize = 0;
  if (fullVram && vramTotalMib >= 75000 && headroomMib >= 8192) {
    llamaBatchSize = 4096;
    llamaUbatchSize = 2048;
  } else if (fullVram && vramTotalMib >= 20000 && headroomMib >= 4096) {
    llamaBatchSize = 2048;
    llamaUbatchSize = 1024;
  } else if (!fullVram && profile.is_moe && vramTotalMib >= 75000 && ctx >= 8192) {
    llamaBatchSize = 2048;
    llamaUbatchSize = 1024;
  }
  const llamaMtpDraftN = fullVram && vramTotalMib >= 75000 ? 4 : 3;

  let peakTip = "";
  if (
    fmt === "gguf" &&
    effectiveEngine === "llama_cpp" &&
    vramTotalMib >= 75000 &&
    capTuple[0] >= 8
  ) {
    peakTip =
      isHopperGpu || isBlackwellGpu
        ? t("models.enginePeakTipHighEndFp8")
        : t("models.enginePeakTipA100Sglang");
  } else if (
    isL4Gpu &&
    !fullVram &&
    profile.arch_family === "qwen4-35b-a3b"
  ) {
    if (effectiveEngine === "llama_cpp" && !seppiaFastKernel) {
      peakTip = t("models.enginePeakTipL4Q8Llama", {
        quant: quantLabel || "Q8_0",
      });
    } else if (effectiveEngine === "seppia") {
      peakTip = t("models.enginePeakTipL4Speed");
    }
  } else if (isT4Gpu) {
    peakTip = t("models.enginePeakTipT4Safe");
  }

  const fallbackEngines: ColabOneConcreteEngine[] = [];
  if (effectiveEngine === "seppia" && llamaOk) fallbackEngines.push("llama_cpp");
  else if (effectiveEngine === "sglang" && seppiaOk) fallbackEngines.push("seppia");

  const labels: Record<ColabOneConcreteEngine, string> = {
    seppia: "Seppia",
    sglang: "SGLang",
    llama_cpp: "llama.cpp",
  };

  return {
    policy: "precision_first",
    recommended_engine: recommendedEngine,
    effective_engine: effectiveEngine,
    engine_label: labels[effectiveEngine],
    requested_engine: reqEngine,
    override_rejected_reason: overrideRejectedReason,
    speculative_mode: effectiveSpec,
    drafter_id: drafterId,
    kv_cache_mode: effectiveKv,
    moe_cache_mib: moeCacheMib,
    full_vram: fullVram,
    recommended_context_length: recommendedCtx,
    speed_tier: speedTier,
    estimated_tps: estimatedTps,
    reason: reasonMap[effectiveEngine],
    precision_note: precisionNote,
    peak_tip: peakTip,
    tuning: {
      attention_backend: attentionBackend,
      sglang_mem_fraction: sgMemFrac,
      sglang_chunked_prefill: sgChunked,
      llama_batch_size: llamaBatchSize,
      llama_ubatch_size: llamaUbatchSize,
      llama_mtp_draft_n: llamaMtpDraftN,
    },
    memory: {
      active_weight_mib: activeWeightMib,
      host_ple_mib: hostPleMib,
      kv_cache_mib: kvMib,
      kv_delta_from_8k_mib: kvDeltaFrom8kMib,
      drafter_mib: drafterVramMib,
      runtime_overhead_mib: runtimeOverheadMib,
      estimated_vram_mib: estimatedVramMib,
      elastic_kv: effectiveEngine === "seppia",
      supports_ultra_long_ctx: supportsUltraLongCtx,
      seppia_fast_kernel: seppiaFastKernel,
      moe_residency_pct: moeResidencyPct,
      pinned_moe_mib: pinnedMoeMib,
      ple_fits_in_ram: pleFitsInRam,
    },
    warnings,
    fallback_engines: fallbackEngines,
    gpu: {
      name: gpuName,
      compute_cap: computeCap,
      sm_label: formatColabOneSmLabel(computeCap),
      vram_total_mib: vramTotalMib,
      vram_free_mib: vramFreeMib,
      host_ram_avail_mib: hostRamAvailMib,
      disk_free_mib: diskFreeMib,
    },
    model_profile: {
      format: fmt,
      arch_family: profile.arch_family,
      is_moe: profile.is_moe,
      is_ple_hybrid: profile.is_ple_hybrid,
      has_native_mtp: profile.has_native_mtp,
      quantization: profile.quantization,
      primary_mib: Math.round(primaryMib * 10) / 10,
      ple_mib: Math.round(pleMib * 10) / 10,
      total_mib: Math.round(totalMib * 10) / 10,
    },
    candidates: (["seppia", "sglang", "llama_cpp"] as const).map((id) => ({
      id,
      name: labels[id],
      available: okMap[id],
      recommended: id === recommendedEngine,
      reason: reasonMap[id],
    })),
  };
}
