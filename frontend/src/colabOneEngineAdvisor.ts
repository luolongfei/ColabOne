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
  parallel_slots?: number;
}

export interface ColabOneEngineWarning {
  code:
    | "engine_unsupported_on_gpu"
    | "seppia_slow_quant_offload"
    | "seppia_heavy_offload"
    | "seppia_ple_ram_pressure"
    | "seppia_dflash2_offload_thrash"
    | "seppia_kv_starves_moe_cache"
    | "llama_mtp_offload_thrash"
    | "llama_parallel_kv_overflow";
  severity: "warning" | "error";
  message: string;
  action?: ColabOneEngineWarningAction;
  secondary_action?: ColabOneEngineWarningAction;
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
  parallel_slots: number;
  recommended_parallel_slots: number;
  requested_parallel_slots: number;
  engine_max_parallel_slots: number;
  kv_pool_tokens: number;
  recommended_context_length: number;
  speed_tier: "ultra" | "fast" | "balanced" | "hybrid";
  estimated_tps: string;
  reason: string;
  precision_note: string;
  peak_tip: string;
  tuning: {
    attention_backend: "fa3" | "flashinfer" | "sealkv_tc" | "strata_cuda" | "flash_attn";
    sglang_mem_fraction: number;
    sglang_chunked_prefill: number;
    sglang_max_running_requests: number;
    llama_batch_size: number;
    llama_ubatch_size: number;
    llama_parallel_slots: number;
    llama_kv_pool_tokens: number;
    llama_kv_per_slot_dedicated: boolean;
    llama_mtp_draft_n: number;
    seppia_embed_host: boolean;
    seppia_max_batch: number;
    strata_ple_io: "direct" | "auto";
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
    max_zero_eviction_ctx: number;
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
    is_exl3: boolean;
    has_native_mtp: boolean;
    has_dflash2_drafter: boolean;
    quantization: string;
    table_kind: "engram" | "ple" | "";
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
  shard_sizes?: number[];
  context_length?: number;
  cpu_moe_layers?: number;
  engine?: ColabOneEngineChoice;
  speculative_mode?: ColabOneSpeculativeChoice;
  kv_cache_mode?: ColabOneKvCacheChoice;
  parallel_slots?: number;
  files?: { repo?: string; path?: string; size?: number; role?: string }[];
}

const SEPPIA_COMPUTE_CAPS = new Set(["8.6", "8.9", "12.0"]);
const SEPPIA_MODEL_FAMILIES = new Set(["qwen4-35b-a3b", "inkling-2-mini"]);
const STRATA_MODEL_FAMILIES = new Set([
  "qwen4-35b-a3b",
  "qwen3.8",
  "inkling-2-mini",
]);
const ULTRA_LONG_CTX_FAMILIES = new Set([
  "qwen4-35b-a3b",
  "qwen4",
  "inkling-2-mini",
  "qwen3.8",
  "gemma-4",
  "deepseek-v4",
]);
const SEPPIA_FAST_SAFETENSORS_QUANTS = new Set([
  "EXL3",
  "NVFP4",
  "MXFP8",
  "FP8",
  "INT4",
  "INT8",
  "GPTQ",
]);
const STANDARD_CTX_LADDER = [
  8192, 16384, 32768, 65536, 131072, 262144, 524288, 1048576,
] as const;

const MOE_TOKEN_RE = /(?:^|[^a-z0-9])(moe|a\d+(?:\.\d+)?b)(?:[^a-z0-9]|$)/i;
const QWEN4_35B_RE = /qwen[-_.]?4[-_.\s]*35b[-_.\s]*a3b/i;
const INKLING_2_MINI_RE = /(?:inkling|caveling)[-_.\s]*2[-_.\s]*mini/i;
const EXL3_TOKEN_RE = /(?:^|[^a-z0-9])exl3(?:[^a-z0-9]|$)/i;
const COMPUTE_CAP_RE = /(\d+)\.(\d+)/;
const SM_RE = /sm_(\d{1,2})(\d)(?!\d)/i;
const SEPPIA_FAST_GGUF_RE =
  /(?:^|[^A-Z0-9])(?:UD-)?(?:IQ4_XS|Q[456]_K(?:_[A-Z0-9]+)?|NVFP4|MXFP8)(?:$|[^A-Z0-9])/i;
const SEPPIA_MIN_OFFLOAD_RESIDENCY = 0.65;
const LLAMA_MTP_MIN_OFFLOAD_RESIDENCY = 0.7;
const STRATA_DIRECT_PLE_RAM_CEILING_MIB = 36864;
const EXL3_BF16_PLE_BYTES = Math.round(40.96 * 1000 ** 3);
const ENGRAM_MODEL_RE = /deepseek[-_.\s]?v?4\.1|\bv4\.1\b|\bengram\b/i;
const PLE_OR_ENGRAM_TOKEN_RE = /(?:^|[^a-z0-9])(?:engram|ple)(?:$|[^a-z0-9])/i;
const TABLE_SHARD_TOKEN_RE = /(?:^|[^a-z0-9])(?:engram|ngram|ple)(?:$|[^a-z0-9])/i;
const ENGRAM_QUANT_RE =
  /(?:^|[^a-z0-9])engram[-_.]+((?:ud[-_])?(?:iq|q|tq)\d(?:_[01k](?:_[a-z0-9]+)?|_[a-z]{1,4})?|bf16|f16|fp8|mxfp[48]|nvfp4|q[2-8])(?:$|[^a-z0-9])/i;
const ENGRAM_COMPACT_QUANT_RE =
  /(?:^|[^a-z0-9])((?:iq|q|tq)\d(?:_[01k](?:_[a-z0-9]+)?|_[a-z]{1,4})?|bf16|f16|fp8|mxfp[48]|nvfp4|q[2-8])engram(?:$|[^a-z0-9])/i;
const SUBTABLE_QUANT_PREFIX_RE =
  /(^|[._-])(?:engram|ple|ngram)[._-](?:(?:ud[-_])?(?:iq|q|tq)\d(?:_[01k](?:_[a-z0-9]+)?|_[a-z]{1,4})?|mxfp[48]|nvfp4|fp8(?:_e4m3(?:fn)?|_e5m2)?|bf16|f16|f32|q[2-8])(?=$|[^a-z0-9])/gi;
const SUBTABLE_QUANT_COMPACT_RE =
  /(^|[._-])(?:(?:iq|q|tq)\d(?:_[01k](?:_[a-z0-9]+)?|_[a-z]{1,4})?|bf16|f16|f32|fp8|mxfp[48]|nvfp4|q[2-8])(?:ple|engram|ngram)(?=$|[^a-z0-9])/gi;
const QUANT_EXTRACT_PATTERNS: RegExp[] = [
  /(?<![A-Za-z0-9])(UD-(?:IQ|Q|TQ)\d[A-Za-z0-9_]*)(?![A-Za-z0-9])/gi,
  /(?<![A-Za-z0-9])((?:IQ|Q|TQ)\d(?:_[01K](?:_[A-Za-z0-9]+)?|_[A-Za-z]{1,4}))(?![A-Za-z0-9])/gi,
  /(?<![A-Za-z0-9])(EXL3|NVFP4|MXFP4(?:_MOE)?|MXFP8|FP8(?:_E4M3(?:FN)?|_E5M2)?|AWQ|GPTQ|BF16|F16|F32)(?![A-Za-z0-9])/gi,
  /(?<![A-Za-z0-9])(Q[2-8])(?![A-Za-z0-9])/gi,
];

function stripSubTableQuantClauses(text: string): string {
  return text
    .replace(SUBTABLE_QUANT_PREFIX_RE, "$1")
    .replace(SUBTABLE_QUANT_COMPACT_RE, "$1");
}

function estimateDeepseekEngramBytes(
  weightBytes: number,
  weightSizes: [string, number][],
  rawShardSizes: number[],
  fmt: ColabOneModelFormat,
  archLow: string,
): number {
  if (weightBytes <= 0) return 0;
  const gib = 1024 ** 3;
  const shardList =
    weightSizes.length >= 2
      ? weightSizes.map(([, sz]) => sz).filter((sz) => sz > 0)
      : rawShardSizes;
  if (fmt === "safetensors") {
    const namedBytes = weightSizes.reduce((acc, [fp, sz]) => {
      return TABLE_SHARD_TOKEN_RE.test(fp) ? acc + sz : acc;
    }, 0);
    if (namedBytes > 0 && namedBytes < weightBytes * 0.65) {
      return namedBytes;
    }
    if (shardList.length >= 3) {
      const ordered = [...shardList].sort((a, b) => a - b);
      const med = ordered[Math.floor(ordered.length / 2)]!;
      if (med < 15 * gib) {
        const outliers = ordered.filter((sz) => sz >= 80 * gib).reduce((a, b) => a + b, 0);
        if (outliers > 0 && outliers < weightBytes * 0.65) return outliers;
      }
    }
  } else {
    const largeShards = shardList.filter((sz) => sz >= gib).sort((a, b) => a - b);
    if (largeShards.length >= 3) {
      const maxShard = largeShards[largeShards.length - 1]!;
      const medShard = largeShards[Math.floor(largeShards.length / 2)]!;
      if (
        maxShard >= 50 * gib &&
        maxShard >= medShard * 1.25 &&
        maxShard < weightBytes * 0.6
      ) {
        return maxShard;
      }
    }
  }

  let est: number;
  const mEq = ENGRAM_QUANT_RE.exec(archLow) || ENGRAM_COMPACT_QUANT_RE.exec(archLow);
  if (mEq && mEq[1]) {
    const eq = mEq[1].toUpperCase();
    if (eq.includes("IQ1_M")) est = Math.round(42.0 * gib);
    else if (/IQ1|TQ1/.test(eq)) est = Math.round(36.5 * gib);
    else if (eq.includes("IQ2_XXS")) est = Math.round(48.0 * gib);
    else if (eq.includes("IQ2_XS")) est = Math.round(52.0 * gib);
    else if (/Q2|IQ2|TQ2/.test(eq)) est = Math.round(60.1 * gib);
    else if (/Q3|IQ3/.test(eq)) est = Math.round(78.7 * gib);
    else if (/Q4|IQ4|NVFP4|MXFP4/.test(eq)) est = Math.round(103.0 * gib);
    else if (eq.includes("Q5")) est = Math.round(125.9 * gib);
    else if (eq.includes("Q6")) est = Math.round(150.2 * gib);
    else if (/Q8|FP8|MXFP8/.test(eq)) est = Math.round(189.0 * gib);
    else if (/BF16|F16/.test(eq)) est = Math.round(366.0 * gib);
    else est = Math.round(103.0 * gib);
  } else if (weightBytes <= 265 * gib) {
    est = Math.round(103.0 * gib);
  } else if (weightBytes <= 360 * gib) {
    est = Math.round(125.9 * gib);
  } else if (weightBytes <= 470 * gib) {
    est = Math.round(150.2 * gib);
  } else if (weightBytes <= 680 * gib) {
    est = Math.round(189.0 * gib);
  } else {
    est = Math.round(weightBytes * 0.257);
  }
  return Math.min(est, Math.round(weightBytes * 0.52));
}

export function scoreColabOneInferencePlanForVersionPicker(
  rec: ColabOneEngineRecommendation,
): number {
  const effCand = rec.candidates.find((c) => c.id === rec.effective_engine);
  if (effCand && !effCand.available) return -100;
  if (rec.warnings.length > 0) return -15;
  if (rec.full_vram && rec.memory.seppia_fast_kernel && rec.memory.ple_fits_in_ram) {
    return 30;
  }
  if (
    rec.memory.ple_fits_in_ram &&
    rec.memory.moe_residency_pct >= 80 &&
    rec.memory.seppia_fast_kernel
  ) {
    return 18;
  }
  if (rec.memory.ple_fits_in_ram && rec.memory.moe_residency_pct >= 65) {
    return 8;
  }
  if (!rec.memory.ple_fits_in_ram && rec.effective_engine === "seppia") {
    return -15;
  }
  return 0;
}

export function isColabOneSeppiaFastQuant(
  fmt: ColabOneModelFormat | string,
  quantization: string,
): boolean {
  const normFmt = String(fmt || "").trim().toLowerCase();
  const normQuant = String(quantization || "").trim().toUpperCase();
  if (normFmt === "safetensors") {
    if (!normQuant || normQuant === "SAFETENSORS") return true;
    return SEPPIA_FAST_SAFETENSORS_QUANTS.has(normQuant);
  }
  return SEPPIA_FAST_GGUF_RE.test(normQuant);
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
      const maj = Number(m[1]);
      const min = Number(m[2]);
      if (maj >= 1 && maj <= 20 && min >= 0 && min <= 9) return `${maj}.${min}`;
    }
    const sm = SM_RE.exec(text);
    if (sm) {
      const maj = Number(sm[1]);
      const min = Number(sm[2]);
      if (maj >= 1 && maj <= 20 && min >= 0 && min <= 9) return `${maj}.${min}`;
    }
    if (/^\d{2,3}$/.test(text)) {
      const maj = Number(text.length === 3 ? text.slice(0, 2) : text.slice(0, 1));
      const min = Number(text.length === 3 ? text.slice(2) : text.slice(1));
      if (maj >= 1 && maj <= 20 && min >= 0 && min <= 9) return `${maj}.${min}`;
    }
  }
  const up = String(gpuName || "").toUpperCase();
  if (!up) return "";
  if (/PRO\s*6000|RTX\s*50|BLACKWELL|\bG4\b/.test(up)) return "12.0";
  if (/\b(?:B200|B100|GB200|GB10)\b/.test(up)) return "10.0";
  if (/H200|H100/.test(up)) return "9.0";
  if (/L40|RTX\s*40|\bADA\b|\bL4\b/.test(up)) return "8.9";
  if (/A100/.test(up)) return "8.0";
  if (/RTX\s*30|A6000|A5000|\bA10\b|\bA40\b/.test(up)) return "8.6";
  if (/\bT4\b/.test(up)) return "7.5";
  if (/\bV100\b/.test(up)) return "7.0";
  return "";
}

function capTuple(cap: string): [number, number] {
  const m = /^(\d+)\.(\d+)$/.exec(cap);
  if (!m) return [0, 0];
  return [Number(m[1]), Number(m[2])];
}

export function formatColabOneSmLabel(cap: string): string {
  const [maj, min] = capTuple(cap);
  return maj > 0 ? `sm_${maj}${min}` : "";
}

function extractQuantHint(candidates: string[], fmt: ColabOneModelFormat): string {
  for (const raw of candidates) {
    if (EXL3_TOKEN_RE.test(raw || "")) return "EXL3";
  }
  for (const raw of candidates) {
    const normalized = (raw || "").replace(/\\/g, "/");
    const parts = normalized.split("/").filter(Boolean);
    if (!parts.length) continue;
    const baseClean = parts[parts.length - 1]!.replace(
      /(?:[-_]\d{5}-of-\d{5})?\.(?:gguf|safetensors)$/i,
      "",
    );
    const parent = parts.length > 1 ? parts.slice(0, -1).join("/") : "";
    for (const seg of parent ? [baseClean, parent] : [baseClean]) {
      const stripped = stripSubTableQuantClauses(seg);
      for (const target of stripped !== seg ? [stripped, seg] : [seg]) {
        for (const re of QUANT_EXTRACT_PATTERNS) {
          const matches = [...target.matchAll(re)];
          const last = matches.length ? matches[matches.length - 1]?.[1] : "";
          if (last) return last.toUpperCase();
        }
      }
    }
  }
  const joined = candidates.join(" ").toLowerCase();
  if (joined.includes("nvfp4")) return "NVFP4";
  if (joined.includes("mxfp8")) return "MXFP8";
  if (joined.includes("fp8")) return "FP8";
  if (joined.includes("awq")) return "AWQ";
  if (joined.includes("gptq")) return "GPTQ";
  if (joined.includes("bf16")) return "BF16";
  if (joined.includes("f16") || joined.includes("fp16")) return "F16";
  return fmt === "safetensors" ? "SAFETENSORS" : "GGUF";
}

function inferModelProfile(model: ColabOneAdvisorModelInput) {
  const files = Array.isArray(model.files) ? model.files : [];
  const rawShardSizes = Array.isArray(model.shard_sizes)
    ? model.shard_sizes.map((x) => Number(x || 0)).filter((x) => Number.isFinite(x) && x > 0)
    : [];
  const filePaths: string[] = [];
  const repos: string[] = [];
  const weightSizes: [string, number][] = [];
  let totalBytes = 0;
  let weightBytes = 0;
  let hasSt = false;
  let hasGguf = false;

  if (model.filename) {
    filePaths.push(model.filename);
    if (model.filename.toLowerCase().endsWith(".safetensors")) hasSt = true;
    else if (model.filename.toLowerCase().endsWith(".gguf")) hasGguf = true;
  }
  if (model.repo) repos.push(model.repo);

  for (const f of files) {
    const fp = String(f.path || "");
    const rp = String(f.repo || "");
    const sz = Number(f.size || 0);
    const role = String(f.role || "model");
    if (fp) {
      filePaths.push(fp);
      const low = fp.toLowerCase();
      if (low.endsWith(".safetensors")) hasSt = true;
      else if (low.endsWith(".gguf")) hasGguf = true;
    }
    if (rp) repos.push(rp);
    if (sz > 0) {
      totalBytes += sz;
      if (role === "model" || role === "shard") {
        weightBytes += sz;
        weightSizes.push([fp, sz]);
      }
    }
  }
  if (totalBytes <= 0 && Number(model.size || 0) > 0) {
    totalBytes = Number(model.size || 0);
  }
  if (weightBytes <= 0) {
    weightBytes = totalBytes;
  }

  const fmt: ColabOneModelFormat =
    model.format === "safetensors" || model.format === "gguf"
      ? model.format
      : hasSt && !hasGguf
        ? "safetensors"
        : "gguf";

  const archParts = [
    model.name || "",
    model.description || "",
    ...repos,
    ...filePaths,
  ];
  if (model.id && !model.id.toLowerCase().startsWith("hf-")) {
    archParts.unshift(model.id);
  }
  const archText = archParts.join(" ");
  const low = archText.toLowerCase();

  let archFamily = "generic";
  if (QWEN4_35B_RE.test(archText)) archFamily = "qwen4-35b-a3b";
  else if (INKLING_2_MINI_RE.test(archText)) archFamily = "inkling-2-mini";
  else if (/qwen3[._]?8|flash[-_]next/.test(low)) archFamily = "qwen3.8";
  else if (/qwen[-_]?4/.test(low)) archFamily = "qwen4";
  else if (/glm[-_]?5/.test(low)) archFamily = "glm-5";
  else if (/deepseek[-_]?v?4/.test(low)) archFamily = "deepseek-v4";
  else if (/deepseek[-_]?v3|deepseek[-_]?r1/.test(low)) archFamily = "deepseek-v3";
  else if (/gemma[-_]?4/.test(low)) archFamily = "gemma-4";
  else if (low.includes("qwen")) archFamily = "qwen";

  const quantization = extractQuantHint(
    [...filePaths, ...repos, model.name || "", model.description || ""],
    fmt,
  );
  const isExl3 = quantization === "EXL3" || EXL3_TOKEN_RE.test(archText);

  const isMoe =
    Number(model.cpu_moe_layers || 0) > 0 ||
    ["qwen4-35b-a3b", "qwen4", "qwen3.8", "glm-5", "deepseek-v4", "deepseek-v3", "inkling-2-mini"].includes(archFamily) ||
    MOE_TOKEN_RE.test(low) ||
    /mixtral|qwen3[-_]next|kimi[-_]k2/.test(low);
  const isMla = /deepseek|glm[-_]?5|kimi|\bmla\b/.test(low);
  const hasEngramTable =
    archFamily === "deepseek-v4" && ENGRAM_MODEL_RE.test(low);
  const isPleHybrid =
    ["qwen4-35b-a3b", "qwen4", "qwen3.8", "gemma-4"].includes(archFamily) ||
    hasEngramTable ||
    /flash[-_]next/.test(low) ||
    PLE_OR_ENGRAM_TOKEN_RE.test(low);
  const hasNativeMtp =
    (["qwen4-35b-a3b", "qwen4", "deepseek-v3", "glm-5"].includes(archFamily) ||
      (archFamily === "deepseek-v4" && fmt !== "gguf")) &&
    !isExl3;
  const dflash2DrafterId = archFamily === "qwen4-35b-a3b" ? "qwen4-35b-a3b-dflash2" : "";

  let primaryBytes = weightBytes;
  let pleBytes = 0;
  if (
    fmt === "gguf" &&
    (archFamily === "qwen4-35b-a3b" || archFamily === "qwen4") &&
    weightSizes.length === 2 &&
    weightSizes[0]![1] > 0 &&
    weightSizes[1]![1] > 0
  ) {
    const m1 = /^(.+)[-_](\d{5})-of-(\d{5})\.gguf$/i.exec(weightSizes[0]![0]);
    const m2 = /^(.+)[-_](\d{5})-of-(\d{5})\.gguf$/i.exec(weightSizes[1]![0]);
    if (m1 && m2 && m1[2] === "00001" && m2[2] === "00002") {
      primaryBytes = weightSizes[0]![1];
      pleBytes = weightSizes[1]![1];
    } else if (m1 && m2 && m1[2] === "00002" && m2[2] === "00001") {
      primaryBytes = weightSizes[1]![1];
      pleBytes = weightSizes[0]![1];
    } else if (weightBytes > 0) {
      pleBytes = Math.round(weightBytes * 0.35);
      primaryBytes = Math.max(1, weightBytes - pleBytes);
    }
  } else if (
    fmt === "gguf" &&
    (archFamily === "qwen4-35b-a3b" || archFamily === "qwen4") &&
    weightSizes.length === 0 &&
    rawShardSizes.length === 2 &&
    rawShardSizes[0]! > 0 &&
    rawShardSizes[1]! > 0
  ) {
    primaryBytes = rawShardSizes[0]!;
    pleBytes = rawShardSizes[1]!;
  } else if (
    fmt === "safetensors" &&
    isExl3 &&
    (archFamily === "qwen4-35b-a3b" || archFamily === "qwen4") &&
    weightBytes > 0
  ) {
    const ngramBytes = weightSizes.reduce((acc, [fp, sz]) => {
      return TABLE_SHARD_TOKEN_RE.test(fp) ? acc + sz : acc;
    }, 0);
    if (ngramBytes > 0 && ngramBytes < weightBytes) {
      pleBytes = ngramBytes;
      primaryBytes = Math.max(1, weightBytes - pleBytes);
    } else if (weightBytes >= 48 * 1024 ** 3) {
      pleBytes = Math.min(EXL3_BF16_PLE_BYTES, Math.round(weightBytes * 0.68));
      const embedHostBytes = Math.round(1.02 * 1000 ** 3);
      primaryBytes = Math.max(1, weightBytes - pleBytes - embedHostBytes);
    } else {
      pleBytes = Math.round(weightBytes * 0.34);
      primaryBytes = Math.max(1, weightBytes - pleBytes);
    }
  } else if (
    (archFamily === "qwen4-35b-a3b" || archFamily === "qwen4") &&
    weightBytes > 0
  ) {
    pleBytes = Math.round(weightBytes * 0.35);
    primaryBytes = Math.max(1, weightBytes - pleBytes);
  } else if (hasEngramTable && weightBytes > 0) {
    pleBytes = estimateDeepseekEngramBytes(
      weightBytes,
      weightSizes,
      rawShardSizes,
      fmt,
      low,
    );
    primaryBytes = Math.max(1, weightBytes - pleBytes);
  }

  const tableKind: "engram" | "ple" | "" =
    pleBytes > 0 && (hasEngramTable || low.includes("engram"))
      ? "engram"
      : pleBytes > 0
        ? "ple"
        : "";

  return {
    format: fmt,
    arch_family: archFamily,
    is_moe: isMoe,
    is_mla: isMla,
    is_ple_hybrid: isPleHybrid,
    is_exl3: isExl3,
    has_native_mtp: hasNativeMtp,
    dflash2_drafter_id: dflash2DrafterId,
    seppia_supported_model: SEPPIA_MODEL_FAMILIES.has(archFamily),
    strata_supported_model: STRATA_MODEL_FAMILIES.has(archFamily),
    total_bytes: totalBytes,
    primary_bytes: primaryBytes,
    ple_bytes: pleBytes,
    table_kind: tableKind,
    quantization,
  };
}

function estimateKvMib(
  profile: ReturnType<typeof inferModelProfile>,
  ctxTokens: number,
  kvMode: string,
): number {
  const ctx = Math.max(512, Math.round(ctxTokens || 8192));
  const arch = profile.arch_family;
  const primaryMib = profile.primary_bytes / (1024 * 1024);
  let bf16Per8k = 512;
  let constStateMib = 0;
  if (["qwen4-35b-a3b", "qwen4", "inkling-2-mini"].includes(arch)) {
    bf16Per8k = 165;
    constStateMib = 32;
  } else if (arch === "deepseek-v4") {
    bf16Per8k = 70;
    constStateMib = 64;
  } else if (["qwen3.8", "deepseek-v3", "glm-5"].includes(arch)) {
    bf16Per8k = 280;
    constStateMib = 32;
  } else if (arch === "gemma-4") {
    bf16Per8k = 240;
    constStateMib = 192;
  } else if (profile.is_ple_hybrid) {
    bf16Per8k = 280;
    constStateMib = 32;
  } else if (primaryMib < 4096) {
    bf16Per8k = 160;
  } else if (primaryMib < 12288) {
    bf16Per8k = 320;
  } else if (primaryMib < 30720) {
    bf16Per8k = 512;
  } else {
    bf16Per8k = 1024;
  }
  const scaleMap: Record<string, number> = {
    bf16: 1.0,
    q8_0: 0.53,
    seal4: 0.28,
    seal3: 0.22,
    q4_0: 0.29,
    seal2: 0.16,
  };
  const scale = scaleMap[kvMode] ?? 0.53;
  return Math.max(32, Math.round(constStateMib + (ctx / 8192) * bf16Per8k * scale));
}

function computeMaxZeroEvictionCtx(
  profile: ReturnType<typeof inferModelProfile>,
  usableVramMib: number,
  primaryMib: number,
  drafterVramMib: number,
  kvModeOrResolver: string | ((stepCtx: number) => string),
): number {
  if (usableVramMib <= 0 || primaryMib <= 0) return 0;
  const freeForKv = usableVramMib - primaryMib - drafterVramMib - 768;
  if (freeForKv <= 0) return 0;
  let best = 0;
  for (const step of STANDARD_CTX_LADDER) {
    const kvMode =
      typeof kvModeOrResolver === "function"
        ? kvModeOrResolver(step)
        : kvModeOrResolver;
    if (estimateKvMib(profile, step, kvMode) <= freeForKv) {
      best = step;
    } else if (typeof kvModeOrResolver !== "function") {
      break;
    }
  }
  return best;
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
  moeResidency = 1.0,
  hostRamHeadroomMib: number | null = null,
): number {
  if (vramFreeMib <= 0 || primaryMib <= 0) return 0;
  if (primaryMib * 1.06 + kvMib + 1280 <= vramFreeMib) return 0;
  const roundGib = (mib: number) => Math.max(1024, Math.round(mib / 1024) * 1024);
  const vramAfterKvMib = Math.max(0, vramFreeMib - Math.max(0, kvMib - 2048));
  let cacheMib = 0;
  if (vramTotalMib >= 90000) {
    cacheMib =
      vramAfterKvMib < 24576
        ? vramAfterKvMib >= 12288
          ? roundGib(vramAfterKvMib * 0.25)
          : 0
        : Math.min(24576, Math.max(8192, roundGib(vramAfterKvMib * 0.28)));
  } else if (vramTotalMib >= 75000) {
    cacheMib =
      vramAfterKvMib < 20480
        ? vramAfterKvMib >= 12288
          ? roundGib(vramAfterKvMib * 0.22)
          : 0
        : Math.min(20480, Math.max(8192, roundGib(vramAfterKvMib * 0.25)));
  } else if (vramTotalMib >= 36000) {
    cacheMib =
      vramAfterKvMib < 12288
        ? 0
        : Math.min(8192, Math.max(4096, roundGib(vramAfterKvMib * 0.22)));
  } else if (vramTotalMib >= 20000) {
    cacheMib =
      moeResidency < 0.65
        ? 2048
        : Math.min(4096, Math.max(2048, roundGib(vramAfterKvMib * 0.18)));
  } else if (vramTotalMib >= 12000) {
    cacheMib = 1536;
  }
  if (cacheMib > 0 && hostRamHeadroomMib !== null) {
    if (hostRamHeadroomMib < 2048) return 0;
    const ramCapMib = Math.max(1024, Math.floor(hostRamHeadroomMib / 1024) * 1024);
    cacheMib = Math.min(cacheMib, ramCapMib);
  }
  return cacheMib;
}

function formatCtxLabel(ctx: number): string {
  return ctx >= 1048576 ? "1M" : `${Math.round(ctx / 1024)}K`;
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
  strataPleDirect = false,
  primaryMib = 0,
  weightResidency = 1.0,
  hostRamFits = true,
): ["ultra" | "fast" | "balanced" | "hybrid", string] {
  const up = (gpuName || "").toUpperCase();
  const isL4 = up.includes("L4") && !up.includes("L40");
  const isT4 = up.includes("T4");
  const isBlackwell = cap === "12.0" || cap === "10.0" || up.includes("G4") || up.includes("PRO 6000");
  const isHopper = cap === "9.0" || up.includes("H100") || up.includes("H200");
  const isA100 = cap === "8.0" || up.includes("A100");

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
      return specMode === "mtp" ? ["fast", "180-320 tok/s"] : ["fast", "140-260 tok/s"];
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
      if (seppiaMoeResidency >= 0.82) {
        if (specMode === "mtp") return ["fast", "95-155 tok/s"];
        if (specMode === "dflash2") return ["balanced", "65-115 tok/s"];
        return ["balanced", "65-105 tok/s"];
      }
      if (specMode === "mtp") return ["fast", "85-145 tok/s"];
      if (specMode === "dflash2") return ["balanced", "55-100 tok/s"];
      return ["balanced", "55-95 tok/s"];
    }
    if (fullVram) {
      if (!seppiaFastKernel) {
        return ["fast", specMode === "dflash2" || specMode === "mtp" ? "180-340 tok/s" : "110-180 tok/s"];
      }
      if (specMode === "dflash2") return ["ultra", "350-750 tok/s"];
      if (specMode === "mtp") return ["ultra", "280-550 tok/s"];
      return ["fast", "160-260 tok/s"];
    }
    if (seppiaCliff) return ["hybrid", "15-40 tok/s"];
    return [
      "fast",
      specMode === "mtp" ? "105-200 tok/s" : specMode === "dflash2" ? "75-150 tok/s" : "65-120 tok/s",
    ];
  }
  if (engine === "strata") {
    if (isBlackwell || isHopper) {
      if (fullVram) return ["ultra", specMode === "mtp" ? "240-420 tok/s" : "160-260 tok/s"];
      return ["fast", specMode === "mtp" ? "95-170 tok/s" : "70-125 tok/s"];
    }
    if (isA100) {
      if (fullVram) return ["fast", specMode === "mtp" ? "165-280 tok/s" : "110-180 tok/s"];
      return ["fast", specMode === "mtp" ? "80-140 tok/s" : "55-95 tok/s"];
    }
    if (isL4) {
      if (fullVram) return ["fast", specMode === "mtp" ? "110-175 tok/s" : "75-115 tok/s"];
      if (strataPleDirect) return ["balanced", specMode === "mtp" ? "45-85 tok/s" : "38-68 tok/s"];
      return ["balanced", specMode === "mtp" ? "55-95 tok/s" : "45-75 tok/s"];
    }
    if (isT4) {
      if (fullVram) return ["balanced", specMode === "mtp" ? "55-90 tok/s" : "40-65 tok/s"];
      return ["balanced", strataPleDirect ? "32-60 tok/s" : "24-45 tok/s"];
    }
    return ["fast", fullVram ? "90-160 tok/s" : "55-110 tok/s"];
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
      if (!isMoe && primaryMib > 50000) return ["balanced", "25-45 tok/s"];
      if (!isMoe && primaryMib > 24000) return ["fast", "50-90 tok/s"];
      return [specMode === "mtp" ? "ultra" : "fast", specMode === "mtp" ? "180-320 tok/s" : "110-190 tok/s"];
    }
    if (isA100) {
      if (!isMoe && primaryMib > 50000) return ["balanced", "20-38 tok/s"];
      if (!isMoe && primaryMib > 24000) return ["balanced", "40-70 tok/s"];
      return ["fast", specMode === "mtp" ? "110-190 tok/s" : "75-130 tok/s"];
    }
    if (isL4) {
      if (!isMoe && primaryMib > 14000) return ["balanced", "15-28 tok/s"];
      return [specMode === "mtp" ? "fast" : "balanced", specMode === "mtp" ? "105-165 tok/s" : "75-115 tok/s"];
    }
    if (isT4) {
      if (!isMoe && primaryMib > 8000) return ["balanced", "18-35 tok/s"];
      return ["balanced", "40-75 tok/s"];
    }
    return ["fast", "80-150 tok/s"];
  }
  if (!hostRamFits) {
    return ["hybrid", isMoe ? "2-6 tok/s" : "1-4 tok/s"];
  }
  if (isMoe) {
    if (isBlackwell || isHopper || isA100) {
      if (weightResidency >= 0.8) {
        return ["balanced", specMode === "mtp" ? "40-70 tok/s" : "30-55 tok/s"];
      }
      if (weightResidency >= 0.62) {
        return ["balanced", specMode === "mtp" ? "25-45 tok/s" : "18-35 tok/s"];
      }
      if (weightResidency >= 0.45) {
        return ["hybrid", specMode === "mtp" ? "15-28 tok/s" : "10-22 tok/s"];
      }
      return ["hybrid", "6-14 tok/s"];
    }
    if (isL4) {
      if (weightResidency >= 0.4) {
        return ["hybrid", specMode === "mtp" ? "22-42 tok/s" : "18-35 tok/s"];
      }
      return ["hybrid", "6-14 tok/s"];
    }
    return ["hybrid", weightResidency >= 0.4 ? "10-24 tok/s" : "4-10 tok/s"];
  }
  return ["hybrid", weightResidency >= 0.65 ? "10-22 tok/s" : "3-10 tok/s"];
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
    parallel_slots?: number;
  },
): ColabOneEngineRecommendation {
  const useLive = Boolean(
    runtime &&
      runtime.gpu &&
      runtime.gpu.total_mib > 0 &&
      (!targetGpu || targetGpu.id === "CURRENT" || targetGpu.isLive),
  );
  const gpuName = useLive
    ? String(runtime?.gpu?.name || targetGpu?.label || "")
    : String(targetGpu && targetGpu.id !== "ALL" ? targetGpu.shortLabel || targetGpu.label : "");
  const vramTotalMib = useLive
    ? Math.max(0, Number(runtime?.gpu?.total_mib || 0))
    : Math.max(
        0,
        Number(
          (targetGpu?.id && STATIC_TIER_USABLE_VRAM_MIB[targetGpu.id]) ||
            targetGpu?.vramMib ||
            0,
        ),
      );
  const hasReleasableWorkload = Boolean(
    useLive &&
      (runtime?.loaded_model ||
        runtime?.active_engine === "llama" ||
        runtime?.active_engine === "comfyui" ||
        runtime?.comfyui?.running),
  );
  const vramUsedMib = useLive
    ? hasReleasableWorkload
      ? Math.min(350, Math.max(0, Number(runtime?.gpu?.used_mib || 0)))
      : Math.max(0, Number(runtime?.gpu?.used_mib || 0))
    : vramTotalMib > 0
      ? 300
      : 0;
  const vramFreeMib = vramTotalMib > 0 ? Math.max(0, vramTotalMib - vramUsedMib) : 0;
  const rawCap = useLive ? runtime?.gpu?.compute_cap : "";
  const computeCap = normalizeColabOneComputeCap(rawCap, gpuName);
  const [capMaj, capMin] = capTuple(computeCap);
  const liveTotalRamBytes = Number(runtime?.resources?.memory?.total_bytes || 0);
  const liveAvailRamBytes = Number(runtime?.resources?.memory?.available_bytes || 0);
  const hostRamAvailMib = useLive
    ? Math.round(
        (hasReleasableWorkload && liveTotalRamBytes > 0
          ? Math.max(liveAvailRamBytes, liveTotalRamBytes * 0.88)
          : liveAvailRamBytes > 0
            ? liveAvailRamBytes
            : liveTotalRamBytes * 0.88) /
          (1024 * 1024),
      )
    : Math.round(Math.max(0, Number(targetGpu?.hostRamGb || 0)) * 1024 * 0.885);
  const diskFreeMib = useLive
    ? Math.round(
        Number(runtime?.disk_free || runtime?.resources?.disk?.free_bytes || 0) /
          (1024 * 1024),
      )
    : Math.round(Math.max(0, Number(targetGpu?.diskFreeGb || 0)) * 1024);

  const profile = inferModelProfile(model);
  const fmt = profile.format;
  const isExl3 = profile.is_exl3;
  const primaryMib = profile.primary_bytes / (1024 * 1024);
  const totalMib = profile.total_bytes / (1024 * 1024);
  const pleMib = profile.ple_bytes / (1024 * 1024);
  const ctx = Math.max(512, Math.round(overrides?.context_length || model.context_length || 8192));
  const reqEngine: ColabOneEngineChoice = overrides?.engine ?? model.engine ?? "auto";
  const reqSpec: ColabOneSpeculativeChoice =
    overrides?.speculative_mode ?? model.speculative_mode ?? "auto";
  const reqKv: ColabOneKvCacheChoice =
    overrides?.kv_cache_mode ?? model.kv_cache_mode ?? "auto";
  const rawReqParallel =
    overrides?.parallel_slots !== undefined
      ? overrides.parallel_slots
      : (model.parallel_slots ?? 0);
  const reqParallel =
    Number.isFinite(Number(rawReqParallel))
      ? Math.max(0, Math.min(64, Math.round(Number(rawReqParallel))))
      : 0;

  const quantLabel = profile.quantization;
  const seppiaFastKernel = isColabOneSeppiaFastQuant(fmt, quantLabel);
  const effHostRamMib =
    hostRamAvailMib > 0
      ? hostRamAvailMib
      : inferDefaultHostRamAvailMib(vramTotalMib);
  const usableVramMib = vramFreeMib > 0 ? Math.max(0, vramFreeMib - 512) : 0;
  const seppiaInitKvMode =
    reqKv === "q4_0"
      ? "seal4"
      : reqKv === "bf16" ||
          reqKv === "q8_0" ||
          reqKv === "seal4" ||
          reqKv === "seal3" ||
          reqKv === "seal2"
        ? reqKv
        : ctx > 524288
          ? "seal2"
          : ctx > 262144
            ? "seal3"
            : primaryMib + 1536 > usableVramMib
              ? "seal4"
              : "q8_0";
  const seppiaInitKvMib = estimateKvMib(profile, Math.min(ctx, 16384), seppiaInitKvMode);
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
  const seppiaMoeResidencyBase =
    vramFreeMib > 0 && moeTotalMib > 0
      ? seppiaInitFullVram
        ? 1.0
        : Math.min(
            1.0,
            Math.max(
              0,
              usableVramMib - denseNonExpertMib - seppiaInitKvMib - 768,
            ) / moeTotalMib,
          )
      : 1.0;
  const seppiaPinnedMoeBaseMib = seppiaInitFullVram ? 0 : Math.round(moeTotalMib);
  const seppiaEmbedPinnedMib =
    profile.is_ple_hybrid && (!seppiaInitFullVram || usableVramMib - primaryMib < 2560)
      ? 970
      : 0;
  const seppiaPleFitsInRam =
    pleMib <= 0 || effHostRamMib <= 0
      ? true
      : effHostRamMib - seppiaPinnedMoeBaseMib - seppiaEmbedPinnedMib >= pleMib + 4096;

  // Evaluate each of the 4 engines.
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
  } else if (isExl3 && vramFreeMib > 0 && primaryMib > 0 && !seppiaInitFullVram) {
    seppiaReason = t("models.engineReasonSeppiaExl3NeedFullVram");
  } else if (isExl3 && !seppiaPleFitsInRam) {
    seppiaReason = t("models.engineReasonSeppiaExl3NeedRam");
  } else {
    seppiaOk = true;
    seppiaAutoSuitable = true;
    if (vramFreeMib > 0 && primaryMib > 0 && !seppiaInitFullVram) {
      const hasCliff =
        !seppiaFastKernel ||
        seppiaMoeResidencyBase < SEPPIA_MIN_OFFLOAD_RESIDENCY ||
        !seppiaPleFitsInRam;
      if (fmt === "gguf" && hasCliff) {
        seppiaAutoSuitable = false;
        const pct = Math.round(seppiaMoeResidencyBase * 100);
        if (!seppiaFastKernel) {
          seppiaReason = t("models.engineReasonSeppiaSlowQuantOffload", {
            quant: quantLabel || "GGUF",
            pct,
          });
        } else if (!seppiaPleFitsInRam) {
          seppiaReason = t("models.engineReasonSeppiaPleRamCliff");
        } else {
          seppiaReason = t("models.engineReasonSeppiaHeavyOffload", { pct });
        }
      } else if (fmt === "safetensors" && !seppiaFastKernel) {
        seppiaAutoSuitable = false;
        seppiaReason = t("models.engineReasonSeppiaSlowSafetensors", {
          quant: quantLabel || "Safetensors",
        });
      } else {
        seppiaReason = t("models.engineReasonSeppiaFastPool", {
          pct: Math.round(seppiaMoeResidencyBase * 100),
        });
      }
    } else if (isExl3) {
      seppiaReason = t("models.engineReasonSeppiaExl3FullVram");
    } else {
      seppiaReason = t("models.engineReasonSeppiaFullVram");
    }
  }

  let strataOk = false;
  let strataReason = "";
  const strataSpillMib =
    vramFreeMib > 0 && primaryMib > 0 ? Math.max(0, primaryMib - usableVramMib) : 0;
  const strataNeedsDirectPle = Boolean(
    profile.is_ple_hybrid &&
      pleMib > 0 &&
      effHostRamMib > 0 &&
      (effHostRamMib <= STRATA_DIRECT_PLE_RAM_CEILING_MIB ||
        !seppiaPleFitsInRam ||
        effHostRamMib - strataSpillMib < pleMib + 4096),
  );
  if (fmt !== "gguf") {
    strataReason = t("models.engineReasonStrataNeedGguf");
  } else if (!profile.strata_supported_model) {
    strataReason = t("models.engineReasonStrataUnsupportedModel");
  } else if (computeCap && capMaj < 7) {
    strataReason = t("models.engineReasonStrataNeedSm70", {
      sm: formatColabOneSmLabel(computeCap) || computeCap,
    });
  } else {
    strataOk = true;
    strataReason = strataNeedsDirectPle
      ? t("models.engineReasonStrataDirectPle")
      : t("models.engineReasonStrataReady");
  }

  let sglangOk = false;
  let sglangReason = "";
  if (fmt !== "safetensors") {
    sglangReason = t("models.engineReasonSglangNeedSafetensors");
  } else if (isExl3) {
    sglangReason = t("models.engineReasonSglangNoExl3");
  } else if (computeCap && capMaj < 8) {
    sglangReason = t("models.engineReasonSglangNeedAmpere", {
      sm: formatColabOneSmLabel(computeCap) || computeCap,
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
    if (isExl3) recommendedEngine = "seppia";
    else if (sglangOk && (vramTotalMib >= 36000 || !seppiaAutoSuitable)) recommendedEngine = "sglang";
    else if (seppiaAutoSuitable) recommendedEngine = "seppia";
    else if (sglangOk) recommendedEngine = "sglang";
    else if (seppiaOk) recommendedEngine = "seppia";
    else recommendedEngine = "sglang";
  } else {
    const strataPreferredForGguf =
      strataOk &&
      !seppiaAutoSuitable &&
      (strataNeedsDirectPle || strataSpillMib > 0);
    if (seppiaAutoSuitable) recommendedEngine = "seppia";
    else if (strataPreferredForGguf) recommendedEngine = "strata";
    else recommendedEngine = "llama_cpp";
  }

  const okMap: Record<ColabOneConcreteEngine, boolean> = {
    seppia: seppiaOk,
    strata: strataOk,
    sglang: sglangOk,
    llama_cpp: llamaOk,
  };
  const reasonMap: Record<ColabOneConcreteEngine, string> = {
    seppia: seppiaReason,
    strata: strataReason,
    sglang: sglangReason,
    llama_cpp: llamaReason,
  };

  let overrideRejectedReason = "";
  let effectiveEngine: ColabOneConcreteEngine = recommendedEngine;
  if (reqEngine !== "auto") {
    if (okMap[reqEngine]) effectiveEngine = reqEngine;
    else overrideRejectedReason = reasonMap[reqEngine];
  }
  const effectiveEngineAvailable = Boolean(okMap[effectiveEngine]);

  const runtimeOverheadMib = estimateRuntimeOverheadMib(primaryMib);
  const kvPerSlotDedicated =
    effectiveEngine === "llama_cpp" && profile.arch_family === "deepseek-v4";
  const engineMaxParallelMap: Record<ColabOneConcreteEngine, number> = {
    sglang: 64,
    seppia: 64,
    llama_cpp: 32,
    strata: 1,
  };
  const engineMaxParallelSlots = engineMaxParallelMap[effectiveEngine];
  let recommendedParallelSlots = 1;
  let effectiveParallelSlots = 1;
  let prelimDsv4FullVram = false;
  if (kvPerSlotDedicated) {
    const prelimKvMode: Exclude<ColabOneKvCacheChoice, "auto"> =
      reqKv === "bf16"
        ? "bf16"
        : reqKv === "q4_0" || reqKv === "seal3" || reqKv === "seal2"
          ? "q4_0"
          : "q8_0";
    const prelimSingleKvMib = estimateKvMib(profile, ctx, prelimKvMode);
    const prelimEstVramMib =
      primaryMib > 0 ? Math.round(primaryMib) + prelimSingleKvMib + runtimeOverheadMib : 0;
    prelimDsv4FullVram =
      vramFreeMib > 0 && prelimEstVramMib > 0 && prelimEstVramMib <= vramFreeMib;
    const prelimSpareVramMib =
      usableVramMib > 0 ? Math.max(0, usableVramMib - prelimEstVramMib) : 0;
    if (prelimDsv4FullVram) {
      let baseLlamaRec = 2;
      if (vramTotalMib >= 75000) {
        baseLlamaRec =
          prelimSpareVramMib >= 28000
            ? 16
            : prelimSpareVramMib >= 12000
              ? 8
              : 4;
      } else if (vramTotalMib >= 36000) {
        baseLlamaRec = prelimSpareVramMib >= 12000 ? 8 : 4;
      } else if (vramTotalMib >= 20000) {
        baseLlamaRec = prelimSpareVramMib >= 4000 ? 4 : 2;
      }
      if (vramFreeMib > 0) {
        const dsv4PlanKvMode =
          reqKv === "auto" || reqKv === "q8_0" || reqKv === "seal4"
            ? "q8_0"
            : reqKv === "bf16"
              ? "bf16"
              : "q4_0";
        const dsv4UnitKv = Math.max(1, estimateKvMib(profile, ctx, dsv4PlanKvMode));
        const dsv4VramCap = Math.max(
          0,
          usableVramMib - primaryMib - runtimeOverheadMib - 6144,
        );
        const maxSafeDsv4 = Math.max(1, Math.floor(dsv4VramCap / dsv4UnitKv));
        recommendedParallelSlots = Math.max(1, Math.min(baseLlamaRec, maxSafeDsv4));
      } else {
        recommendedParallelSlots = baseLlamaRec;
      }
    } else if (vramFreeMib > 0) {
      const dsv4PlanKvMode =
        reqKv === "auto" || reqKv === "q4_0" || reqKv === "seal3" || reqKv === "seal2"
          ? "q4_0"
          : reqKv === "bf16"
            ? "bf16"
            : "q8_0";
      const dsv4UnitKv = Math.max(1, estimateKvMib(profile, ctx, dsv4PlanKvMode));
      const dsv4VramCap = usableVramMib * 0.28;
      let dsv4SafeKvBudget = dsv4VramCap;
      if (effHostRamMib > 0) {
        const baseSpillZeroKv = Math.max(0, primaryMib + runtimeOverheadMib - vramFreeMib);
        const dsv4RamCap = Math.max(
          0,
          effHostRamMib - pleMib - 10240 - baseSpillZeroKv,
        );
        dsv4SafeKvBudget = Math.min(dsv4VramCap, dsv4RamCap);
      }
      const maxSafeDsv4 = Math.max(1, Math.floor(dsv4SafeKvBudget / dsv4UnitKv));
      const tierCap =
        vramTotalMib >= 75000
          ? 6
          : vramTotalMib >= 36000
            ? 3
            : vramTotalMib >= 20000
              ? 2
              : 1;
      recommendedParallelSlots = Math.max(1, Math.min(tierCap, maxSafeDsv4));
    } else {
      recommendedParallelSlots =
        vramTotalMib >= 75000
          ? 4
          : vramTotalMib >= 36000
            ? 3
            : vramTotalMib >= 20000
              ? 2
              : 1;
    }
    effectiveParallelSlots =
      reqParallel > 0
        ? Math.max(1, Math.min(engineMaxParallelSlots, reqParallel))
        : recommendedParallelSlots;
  }
  const kvStreamMultiplier = kvPerSlotDedicated ? effectiveParallelSlots : 1;

  const prelimDrafterVramMib =
    (effectiveEngine === "seppia" || effectiveEngine === "sglang") &&
    (reqSpec === "auto" || reqSpec === "dflash2") &&
    profile.dflash2_drafter_id &&
    (effectiveEngine === "sglang" || vramFreeMib <= 0 || seppiaFullVramWithDflash2)
      ? 760
      : 0;
  let headroomMib = Math.max(
    0,
    vramFreeMib - primaryMib - prelimDrafterVramMib - runtimeOverheadMib,
  );

  const resolveKvForCtx = (targetCtx: number): Exclude<ColabOneKvCacheChoice, "auto"> => {
    if (reqKv !== "auto") {
      if (effectiveEngine === "seppia" && reqKv === "q4_0") {
        return "seal4";
      }
      if (
        (effectiveEngine === "llama_cpp" || effectiveEngine === "strata") &&
        (reqKv === "seal4" || reqKv === "seal3" || reqKv === "seal2")
      ) {
        return reqKv === "seal4" ? "q8_0" : "q4_0";
      }
      if (effectiveEngine === "sglang" && (reqKv === "seal4" || reqKv === "seal3" || reqKv === "seal2" || reqKv === "q4_0")) {
        return "q8_0";
      }
      return reqKv;
    }
    if (effectiveEngine === "seppia") {
      const bf16Need = estimateKvMib(profile, targetCtx, "bf16");
      const q8Need = estimateKvMib(profile, targetCtx, "q8_0");
      const seal4Need = estimateKvMib(profile, targetCtx, "seal4");
      const seal3Need = estimateKvMib(profile, targetCtx, "seal3");
      if (headroomMib >= bf16Need + 512 && targetCtx <= 65536) return "bf16";
      if (headroomMib >= q8Need + 512 && targetCtx <= 262144) return "q8_0";
      if (headroomMib >= seal4Need || targetCtx <= 262144) return "seal4";
      if (headroomMib >= seal3Need || targetCtx <= 524288) return "seal3";
      return "seal2";
    }
    if (effectiveEngine === "strata") {
      const bf16Need = estimateKvMib(profile, targetCtx, "bf16");
      const q8Need = estimateKvMib(profile, targetCtx, "q8_0");
      if (headroomMib >= bf16Need && targetCtx <= 65536) return "bf16";
      if (headroomMib >= q8Need || targetCtx <= 262144) return "q8_0";
      return "q4_0";
    }
    if (effectiveEngine === "sglang") {
      const bf16Need = estimateKvMib(profile, targetCtx, "bf16");
      return headroomMib >= bf16Need || capMaj < 8 || (capMaj === 8 && capMin < 9) ? "bf16" : "q8_0";
    }
    const q8NeedSingle = estimateKvMib(profile, targetCtx, "q8_0");
    if (kvPerSlotDedicated) {
      const q8TotalNeed = q8NeedSingle * kvStreamMultiplier;
      if (vramFreeMib > 0) {
        const kvComfortMib = prelimDsv4FullVram
          ? Math.max(4096, usableVramMib - primaryMib - runtimeOverheadMib - 6144)
          : Math.max(4096, Math.min(14336, usableVramMib * 0.16));
        if (q8TotalNeed > kvComfortMib) return "q4_0";
      }
      return "q8_0";
    }
    if (
      !profile.is_mla &&
      (targetCtx >= 262144 || (vramFreeMib > 0 && headroomMib < q8NeedSingle && targetCtx >= 131072))
    ) {
      return "q4_0";
    }
    return "q8_0";
  };

  const effectiveKv = resolveKvForCtx(ctx);
  const perStreamKvMib = estimateKvMib(profile, ctx, effectiveKv);
  const kvMib = perStreamKvMib * kvStreamMultiplier;
  const baseKv8kMib = estimateKvMib(profile, 8192, resolveKvForCtx(8192)) * kvStreamMultiplier;
  const kvDeltaFrom8kMib = ctx > 8192 ? Math.max(0, kvMib - baseKv8kMib) : 0;

  const genericMoeResidency =
    vramFreeMib > 0 && moeTotalMib > 0
      ? primaryMib + kvMib + runtimeOverheadMib <= vramFreeMib
        ? 1.0
        : Math.min(
            1.0,
            Math.max(
              0,
              vramFreeMib - denseNonExpertMib - kvMib - runtimeOverheadMib,
            ) / moeTotalMib,
          )
      : 1.0;

  let effectiveSpec: "dflash2" | "mtp" | "off" = "off";
  let drafterId = "";
  if (!effectiveEngineAvailable || reqSpec === "off") {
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
      effectiveSpec = profile.has_native_mtp ? "mtp" : "off";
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
  } else if (effectiveEngine === "strata") {
    effectiveSpec = "off";
  } else if (effectiveEngine === "sglang") {
    if ((reqSpec === "auto" || reqSpec === "dflash2") && profile.dflash2_drafter_id) {
      effectiveSpec = "dflash2";
      drafterId = profile.dflash2_drafter_id;
    } else if ((reqSpec === "auto" || reqSpec === "mtp") && profile.has_native_mtp) {
      effectiveSpec = "mtp";
    }
  } else {
    if (!profile.has_native_mtp) {
      effectiveSpec = "off";
    } else if (reqSpec === "auto") {
      effectiveSpec =
        !profile.is_moe ||
        vramFreeMib <= 0 ||
        genericMoeResidency >= LLAMA_MTP_MIN_OFFLOAD_RESIDENCY
          ? "mtp"
          : "off";
    } else {
      effectiveSpec = "mtp";
    }
  }

  const drafterVramMib = effectiveSpec === "dflash2" ? 760 : 0;
  headroomMib = Math.max(0, vramFreeMib - primaryMib - drafterVramMib - runtimeOverheadMib);
  const activeWeightMib = Math.round(primaryMib);
  const hostPleMib = Math.round(pleMib);
  const estimatedVramMib =
    activeWeightMib > 0 ? activeWeightMib + kvMib + drafterVramMib + runtimeOverheadMib : 0;
  const supportsUltraLongCtx =
    effectiveEngine === "seppia" ||
    effectiveEngine === "strata" ||
    effectiveEngine === "sglang" ||
    ULTRA_LONG_CTX_FAMILIES.has(profile.arch_family) ||
    profile.is_ple_hybrid;
  const fullVram =
    effectiveEngine === "seppia"
      ? effectiveSpec === "dflash2"
        ? seppiaFullVramWithDflash2
        : seppiaInitFullVram
      : vramFreeMib > 0 && estimatedVramMib > 0 && estimatedVramMib <= vramFreeMib;
  const effectiveMoeResidency =
    effectiveEngine === "seppia" && vramFreeMib > 0 && moeTotalMib > 0 && !fullVram
      ? Math.min(
          1.0,
          Math.max(
            0,
            usableVramMib -
              denseNonExpertMib -
              seppiaInitKvMib -
              768 -
              (effectiveSpec === "dflash2" ? 768 : 0),
          ) / moeTotalMib,
        )
      : (effectiveEngine === "llama_cpp" || effectiveEngine === "strata") && !fullVram && moeTotalMib > 0
        ? genericMoeResidency
        : fullVram
          ? 1.0
          : seppiaMoeResidencyBase;
  const moeResidencyPct = Math.round(Math.max(0, Math.min(1, effectiveMoeResidency)) * 100);
  const pinnedMoeMib =
    effectiveEngine !== "seppia" || fullVram ? 0 : Math.round(moeTotalMib);
  const baseLlamaSpillMib =
    vramFreeMib > 0 && estimatedVramMib > 0
      ? Math.max(0, estimatedVramMib - vramFreeMib)
      : 0;
  const moeCacheRamCapMib =
    effHostRamMib > 0 &&
    pleMib > 0 &&
    baseLlamaSpillMib + pleMib + 4096 < effHostRamMib
      ? effHostRamMib - baseLlamaSpillMib - pleMib - 4096
      : null;
  const moeCacheMib =
    effectiveEngine === "llama_cpp" && profile.is_moe && !fullVram
      ? computeLlamaMoeCacheMib(
          vramTotalMib,
          vramFreeMib,
          primaryMib,
          kvMib,
          effectiveMoeResidency,
          moeCacheRamCapMib,
        )
      : 0;
  const llamaSpillMib =
    vramFreeMib > 0 && estimatedVramMib > 0
      ? Math.max(0, estimatedVramMib + moeCacheMib - vramFreeMib)
      : 0;
  const llamaHostRamFits =
    effHostRamMib <= 0
      ? true
      : llamaSpillMib + pleMib + 2048 <= effHostRamMib;
  const pleFitsInRam =
    effectiveEngine === "strata" && strataNeedsDirectPle
      ? true
      : pleMib <= 0 || effHostRamMib <= 0
        ? true
        : effectiveEngine === "seppia"
          ? effHostRamMib - pinnedMoeMib - seppiaEmbedPinnedMib >= pleMib + 4096
          : llamaHostRamFits;
  const weightResidency = profile.is_moe
    ? effectiveMoeResidency
    : fullVram || vramFreeMib <= 0 || primaryMib <= 0
      ? 1.0
      : Math.min(1.0, Math.max(0, vramFreeMib - kvMib - runtimeOverheadMib) / primaryMib);
  const maxZeroEvictionCtx = computeMaxZeroEvictionCtx(
    profile,
    usableVramMib,
    primaryMib,
    drafterVramMib,
    resolveKvForCtx,
  );

  let recommendedCtx = 8192;
  if (effectiveEngine === "seppia") {
    recommendedCtx = fullVram
      ? Math.max(131072, Math.min(262144, maxZeroEvictionCtx || 131072))
      : effectiveMoeResidency >= 0.8
        ? 65536
        : 32768;
  } else if (effectiveEngine === "strata") {
    recommendedCtx = fullVram ? 131072 : vramTotalMib >= 20000 ? 65536 : 32768;
  } else if (effectiveEngine === "sglang") {
    recommendedCtx = vramTotalMib >= 75000 ? 131072 : 32768;
  } else if (fullVram && vramTotalMib >= 36000) recommendedCtx = 65536;
  else if (fullVram && vramTotalMib >= 20000) recommendedCtx = 32768;
  else if (profile.is_ple_hybrid && vramTotalMib >= 20000) recommendedCtx = 32768;
  else recommendedCtx = vramTotalMib >= 20000 ? 16384 : 8192;

  const [speedTier, estimatedTps]: ["ultra" | "fast" | "balanced" | "hybrid", string] =
    effectiveEngineAvailable
      ? estimateSpeedBand(
          effectiveEngine,
          effectiveSpec,
          computeCap,
          fullVram,
          profile.is_moe,
          gpuName,
          seppiaFastKernel,
          effectiveMoeResidency,
          pleFitsInRam,
          strataNeedsDirectPle,
          primaryMib,
          weightResidency,
          llamaHostRamFits,
        )
      : ["hybrid", ""];

  let precisionNote = effectiveEngineAvailable ? t("models.enginePrecisionFullVram") : "";
  if (!effectiveEngineAvailable) {
    precisionNote = "";
  } else if (!fullVram && profile.is_moe) {
    if (effectiveEngine === "seppia") {
      precisionNote = t("models.enginePrecisionSeppiaPoolPct", { pct: moeResidencyPct });
    } else if (effectiveEngine === "strata") {
      precisionNote = strataNeedsDirectPle
        ? t("models.enginePrecisionStrataDirectPle")
        : t("models.enginePrecisionStrataPoolPct", { pct: moeResidencyPct });
    } else if (moeCacheMib > 0) {
      precisionNote = t("models.enginePrecisionLlamaCache", { mib: moeCacheMib });
    } else {
      precisionNote = t("models.enginePrecisionHybrid");
    }
  } else if (isExl3 && effectiveEngine === "seppia") {
    precisionNote = t("models.enginePrecisionExl3FullVram");
  }

  const warnings: ColabOneEngineWarning[] = [];
  const preferredOffloadEngine: ColabOneConcreteEngine | null = strataOk
    ? "strata"
    : llamaOk
      ? "llama_cpp"
      : null;
  const preferredOffloadLabel =
    preferredOffloadEngine === "strata"
      ? t("models.engineWarnActionSwitchStrata")
      : t("models.engineWarnActionSwitchLlama");

  if (!effectiveEngineAvailable) {
    warnings.push({
      code: "engine_unsupported_on_gpu",
      severity: "error",
      message: reasonMap[effectiveEngine],
    });
  } else if (effectiveEngine === "seppia" && vramFreeMib > 0 && primaryMib > 0) {
    if (!fullVram && !seppiaFastKernel) {
      warnings.push({
        code: "seppia_slow_quant_offload",
        severity: "warning",
        message: t("models.engineWarnSeppiaSlowQuantOffload", {
          quant: quantLabel || "GGUF",
          pct: moeResidencyPct,
        }),
        action: preferredOffloadEngine
          ? { label: preferredOffloadLabel, engine: preferredOffloadEngine }
          : undefined,
      });
    }
    if (!fullVram && seppiaFastKernel && effectiveMoeResidency < SEPPIA_MIN_OFFLOAD_RESIDENCY) {
      warnings.push({
        code: "seppia_heavy_offload",
        severity: "warning",
        message: t("models.engineWarnSeppiaHeavyOffload", { pct: moeResidencyPct }),
        action: preferredOffloadEngine
          ? { label: preferredOffloadLabel, engine: preferredOffloadEngine }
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
        action: preferredOffloadEngine
          ? {
              label:
                preferredOffloadEngine === "strata"
                  ? t("models.engineWarnActionSwitchStrataDirect")
                  : t("models.engineWarnActionSwitchLlama"),
              engine: preferredOffloadEngine,
            }
          : undefined,
      });
    }
    if (!fullVram && effectiveSpec === "dflash2") {
      const fallbackSpec: ColabOneSpeculativeChoice =
        profile.has_native_mtp && effectiveMoeResidency >= SEPPIA_MIN_OFFLOAD_RESIDENCY
          ? "mtp"
          : "off";
      warnings.push({
        code: "seppia_dflash2_offload_thrash",
        severity: "warning",
        message: t("models.engineWarnSeppiaDflash2Thrash", { pct: moeResidencyPct }),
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
      const ctxLbl = formatCtxLabel(ctx);
      const freeForKv = Math.max(0, usableVramMib - primaryMib - drafterVramMib - 768);
      let nextKv: "seal4" | "seal3" | "seal2" = "seal2";
      if (effectiveKv === "bf16" || effectiveKv === "q8_0") {
        if (estimateKvMib(profile, ctx, "seal4") <= freeForKv) nextKv = "seal4";
        else if (estimateKvMib(profile, ctx, "seal3") <= freeForKv || ctx <= 524288) nextKv = "seal3";
        else nextKv = "seal2";
      } else if (effectiveKv === "seal4") {
        nextKv =
          estimateKvMib(profile, ctx, "seal3") <= freeForKv || ctx <= 524288 ? "seal3" : "seal2";
      }
      const nextKvActionLabel =
        nextKv === "seal4"
          ? t("models.engineWarnActionUseSeal4")
          : nextKv === "seal3"
            ? t("models.engineWarnActionUseSeal3")
            : t("models.engineWarnActionUseSeal2");
      const kvWarn: ColabOneEngineWarning = {
        code: "seppia_kv_starves_moe_cache",
        severity: "warning",
        message: t("models.engineWarnSeppiaKvStarvesMoe", {
          ctx: ctxLbl,
          kv: effectiveKv.toUpperCase(),
          kvGb: (kvMib / 1024).toFixed(1),
        }),
        action: {
          label: nextKvActionLabel,
          kv_cache_mode: nextKv,
        },
      };
      if (maxZeroEvictionCtx >= 16384 && maxZeroEvictionCtx < ctx) {
        kvWarn.secondary_action = {
          label: t("models.engineWarnActionShrinkZeroEvict", {
            ctx: formatCtxLabel(maxZeroEvictionCtx),
          }),
          context_length: maxZeroEvictionCtx,
        };
      }
      warnings.push(kvWarn);
    }
  }

  if (
    effectiveEngineAvailable &&
    effectiveEngine === "llama_cpp" &&
    profile.is_moe &&
    !fullVram &&
    effectiveSpec === "mtp" &&
    effectiveMoeResidency < LLAMA_MTP_MIN_OFFLOAD_RESIDENCY
  ) {
    const llamaWarn: ColabOneEngineWarning = {
      code: "llama_mtp_offload_thrash",
      severity: "warning",
      message: t("models.engineWarnLlamaMtpThrash", { pct: moeResidencyPct }),
      action: {
        label: t("models.engineWarnActionDisableSpec"),
        speculative_mode: "off",
      },
    };
    if (strataOk) {
      llamaWarn.secondary_action = {
        label: t("models.engineWarnActionSwitchStrata"),
        engine: "strata",
      };
    }
    warnings.push(llamaWarn);
  }

  if (!kvPerSlotDedicated) {
    const spareForConcurrencyMib =
      usableVramMib > 0 ? Math.max(0, usableVramMib - estimatedVramMib) : 0;
    if (effectiveEngine === "sglang") {
      if (vramTotalMib >= 75000) {
        recommendedParallelSlots =
          spareForConcurrencyMib >= 30000
            ? 32
            : spareForConcurrencyMib >= 14000
              ? 16
              : 8;
      } else if (vramTotalMib >= 36000) {
        recommendedParallelSlots = spareForConcurrencyMib >= 12000 ? 16 : 8;
      } else if (vramTotalMib >= 20000) {
        recommendedParallelSlots = spareForConcurrencyMib >= 4000 ? 8 : 4;
      } else {
        recommendedParallelSlots = 4;
      }
    } else if (effectiveEngine === "seppia") {
      if (fullVram) {
        if (vramTotalMib >= 75000) {
          recommendedParallelSlots = spareForConcurrencyMib >= 24000 ? 16 : 8;
        } else if (vramTotalMib >= 36000) {
          recommendedParallelSlots = spareForConcurrencyMib >= 10000 ? 8 : 4;
        } else {
          recommendedParallelSlots = 4;
        }
      } else {
        recommendedParallelSlots =
          vramTotalMib >= 75000 ? 4 : vramTotalMib >= 20000 ? 2 : 1;
      }
    } else if (effectiveEngine === "strata") {
      recommendedParallelSlots = 1;
    } else {
      if (fullVram) {
        if (vramTotalMib >= 75000) {
          recommendedParallelSlots =
            spareForConcurrencyMib >= 28000
              ? 16
              : spareForConcurrencyMib >= 12000
                ? 8
                : 4;
        } else if (vramTotalMib >= 36000) {
          recommendedParallelSlots = spareForConcurrencyMib >= 12000 ? 8 : 4;
        } else if (vramTotalMib >= 20000) {
          recommendedParallelSlots = spareForConcurrencyMib >= 4000 ? 4 : 2;
        } else {
          recommendedParallelSlots = 2;
        }
      } else {
        recommendedParallelSlots =
          vramTotalMib >= 75000
            ? 4
            : vramTotalMib >= 36000
              ? 3
              : vramTotalMib >= 20000
                ? 2
                : 1;
      }
    }
    effectiveParallelSlots =
      reqParallel > 0
        ? Math.max(1, Math.min(engineMaxParallelSlots, reqParallel))
        : recommendedParallelSlots;
  }

  if (
    effectiveEngineAvailable &&
    effectiveEngine === "llama_cpp" &&
    kvPerSlotDedicated &&
    effectiveParallelSlots > 1 &&
    vramFreeMib > 0 &&
    primaryMib > 0
  ) {
    const kvVramHeavy =
      (!fullVram || estimatedVramMib > usableVramMib) && kvMib >= usableVramMib * 0.28;
    const ramOverflowFromKv = !fullVram && !llamaHostRamFits && kvMib >= 4096;
    if (kvVramHeavy || ramOverflowFromKv) {
      const ctxLbl = formatCtxLabel(ctx);
      const q4UnitKv = estimateKvMib(profile, ctx, "q4_0");
      const q4CurSlotsKv = q4UnitKv * kvStreamMultiplier;
      const q4FixesCurSlots =
        effectiveKv !== "q4_0" &&
        q4CurSlotsKv < usableVramMib * 0.28 &&
        (effHostRamMib <= 0 ||
          Math.max(0, primaryMib + q4CurSlotsKv + runtimeOverheadMib - vramFreeMib) +
            pleMib +
            6144 <=
            effHostRamMib);
      const unitForSafe = reqKv === "auto" || reqKv === "q4_0" ? q4UnitKv : perStreamKvMib;
      let safeSlots = 1;
      for (const candSlots of [8, 6, 4, 2, 1]) {
        if (candSlots >= effectiveParallelSlots) continue;
        const candKv = unitForSafe * candSlots;
        const candSpill = Math.max(0, primaryMib + candKv + runtimeOverheadMib - vramFreeMib);
        const candRamOk =
          effHostRamMib <= 0 || candSpill + pleMib + 6144 <= effHostRamMib;
        if (candKv < usableVramMib * 0.28 && candRamOk) {
          safeSlots = candSlots;
          break;
        }
      }
      const parallelWarn: ColabOneEngineWarning = {
        code: "llama_parallel_kv_overflow",
        severity: "warning",
        message: t("models.engineWarnLlamaDsv4ParallelKvOverflow", {
          slots: effectiveParallelSlots,
          ctx: ctxLbl,
          kv: effectiveKv.toUpperCase(),
          kvGb: (kvMib / 1024).toFixed(1),
        }),
      };
      if (q4FixesCurSlots) {
        parallelWarn.action = {
          label: t("models.engineWarnActionUseQ4"),
          kv_cache_mode: "q4_0",
        };
        if (safeSlots < effectiveParallelSlots) {
          parallelWarn.secondary_action = {
            label: t("models.engineWarnActionLowerParallel", { slots: safeSlots }),
            parallel_slots: safeSlots,
          };
        }
      } else {
        parallelWarn.action = {
          label: t("models.engineWarnActionSetSafeParallel", { slots: safeSlots }),
          parallel_slots: safeSlots,
        };
        if (effectiveKv !== "q4_0" && q4UnitKv < perStreamKvMib) {
          parallelWarn.secondary_action = {
            label: t("models.engineWarnActionUseQ4"),
            kv_cache_mode: "q4_0",
          };
        } else if (ctx > 262144) {
          const nextCtx = ctx > 524288 ? 524288 : 262144;
          parallelWarn.secondary_action = {
            label: t("models.engineWarnActionShrinkCtx", { ctx: formatCtxLabel(nextCtx) }),
            context_length: nextCtx,
          };
        }
      }
      warnings.push(parallelWarn);
    }
  }

  const nameUp = gpuName.toUpperCase();
  const isHopperGpu = (capMaj === 9 && capMin === 0) || /H100|H200/.test(nameUp);
  const isBlackwellGpu = capMaj >= 10 || /PRO\s*6000|\bG4\b/.test(nameUp);
  const isL4Gpu = /\bL4\b/.test(nameUp) && !nameUp.includes("L40");
  const isT4Gpu = (capMaj === 7 && capMin === 5) || /\bT4\b/.test(nameUp);

  const attentionBackend =
    effectiveEngine === "sglang"
      ? isHopperGpu
        ? "fa3"
        : "flashinfer"
      : effectiveEngine === "seppia"
        ? "sealkv_tc"
        : effectiveEngine === "strata"
          ? "strata_cuda"
          : "flash_attn";
  const sgMemFrac =
    vramTotalMib >= 75000
      ? isHopperGpu || isBlackwellGpu
        ? 0.9
        : 0.88
      : vramTotalMib >= 36000
        ? effectiveSpec === "dflash2"
          ? 0.82
          : 0.86
        : effectiveSpec === "dflash2"
          ? 0.81
          : 0.85;
  const sgChunked =
    vramTotalMib >= 75000
      ? isHopperGpu || isBlackwellGpu
        ? 16384
        : 8192
      : vramTotalMib >= 36000
        ? 8192
        : 4096;

  let kvPoolTokens = ctx;
  if (
    effectiveEngine === "llama_cpp" &&
    fullVram &&
    !kvPerSlotDedicated &&
    effectiveParallelSlots > 1 &&
    usableVramMib > 0 &&
    activeWeightMib > 0
  ) {
    const kvBudgetMib =
      usableVramMib - activeWeightMib - drafterVramMib - runtimeOverheadMib - 4096;
    const maxPoolCap = Math.min(1048576, ctx * Math.min(effectiveParallelSlots, 4));
    if (kvBudgetMib > kvMib && maxPoolCap > ctx) {
      let bestPool = ctx;
      for (const mult of [2, 3, 4]) {
        const cand = Math.min(1048576, ctx * mult);
        if (cand > maxPoolCap) break;
        if (estimateKvMib(profile, cand, effectiveKv) <= kvBudgetMib) {
          bestPool = cand;
        } else {
          break;
        }
      }
      kvPoolTokens = bestPool;
    }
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
  if (
    effectiveEngine === "llama_cpp" &&
    fullVram &&
    effectiveParallelSlots >= 4 &&
    llamaUbatchSize > 512
  ) {
    llamaUbatchSize = 512;
  }
  const llamaMtpDraftN =
    fullVram && vramTotalMib >= 75000
      ? 4
      : fullVram
        ? 3
        : effectiveMoeResidency >= LLAMA_MTP_MIN_OFFLOAD_RESIDENCY
          ? 2
          : 1;
  const seppiaEmbedHost = !(
    fullVram &&
    vramFreeMib > 0 &&
    usableVramMib - primaryMib - drafterVramMib - kvMib >= 2048
  );
  const strataPleIo: "direct" | "auto" = strataNeedsDirectPle ? "direct" : "auto";

  let peakTip = "";
  if (!effectiveEngineAvailable) {
    peakTip = "";
  } else if (fmt === "gguf" && effectiveEngine === "llama_cpp" && vramTotalMib >= 75000 && capMaj >= 8) {
    peakTip =
      isHopperGpu || isBlackwellGpu
        ? t("models.enginePeakTipHighEndFp8")
        : t("models.enginePeakTipA100Sglang");
  } else if (isL4Gpu && profile.arch_family === "qwen4-35b-a3b" && !fullVram) {
    if (effectiveEngine === "strata") {
      peakTip = t("models.enginePeakTipL4Strata", { quant: quantLabel || "GGUF" });
    } else if (effectiveEngine === "llama_cpp" && !seppiaFastKernel) {
      peakTip = t("models.enginePeakTipL4Q8Llama", { quant: quantLabel || "GGUF" });
    } else if (effectiveEngine === "seppia") {
      peakTip = t("models.enginePeakTipL4Speed");
    }
  } else if (isT4Gpu) {
    peakTip =
      effectiveEngine === "strata"
        ? t("models.enginePeakTipT4Strata")
        : t("models.enginePeakTipT4Safe");
  }

  const fallbackEngines: ColabOneConcreteEngine[] = [];
  if (!effectiveEngineAvailable) {
    // No compatible fallback engine exists for this model format on the selected GPU.
  } else if (effectiveEngine === "seppia") {
    if (strataOk) fallbackEngines.push("strata");
    if (llamaOk) fallbackEngines.push("llama_cpp");
  } else if (effectiveEngine === "strata") {
    if (seppiaOk && seppiaAutoSuitable) fallbackEngines.push("seppia");
    if (llamaOk) fallbackEngines.push("llama_cpp");
  } else if (effectiveEngine === "sglang" && seppiaOk) {
    fallbackEngines.push("seppia");
  }

  const labels: Record<ColabOneConcreteEngine, string> = {
    seppia: "Seppia",
    strata: "Strata",
    sglang: "SGLang",
    llama_cpp: "llama.cpp",
  };
  const candidates: ColabOneEngineCandidate[] = (
    ["seppia", "strata", "sglang", "llama_cpp"] as const
  ).map((id) => ({
    id,
    name: labels[id],
    available: okMap[id],
    recommended: id === recommendedEngine,
    reason: reasonMap[id],
  }));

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
    parallel_slots: effectiveParallelSlots,
    recommended_parallel_slots: recommendedParallelSlots,
    requested_parallel_slots: reqParallel,
    engine_max_parallel_slots: engineMaxParallelSlots,
    kv_pool_tokens: kvPoolTokens,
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
      sglang_max_running_requests: effectiveEngine === "sglang" ? effectiveParallelSlots : 0,
      llama_batch_size: llamaBatchSize,
      llama_ubatch_size: llamaUbatchSize,
      llama_parallel_slots: effectiveEngine === "llama_cpp" ? effectiveParallelSlots : 0,
      llama_kv_pool_tokens: effectiveEngine === "llama_cpp" ? kvPoolTokens : 0,
      llama_kv_per_slot_dedicated: kvPerSlotDedicated,
      llama_mtp_draft_n: llamaMtpDraftN,
      seppia_embed_host: seppiaEmbedHost,
      seppia_max_batch: effectiveEngine === "seppia" ? effectiveParallelSlots : 0,
      strata_ple_io: strataPleIo,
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
      max_zero_eviction_ctx: maxZeroEvictionCtx,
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
      is_exl3: isExl3,
      has_native_mtp: profile.has_native_mtp,
      has_dflash2_drafter: Boolean(profile.dflash2_drafter_id),
      quantization: profile.quantization,
      table_kind: profile.table_kind,
      primary_mib: Math.round(primaryMib * 10) / 10,
      ple_mib: Math.round(pleMib * 10) / 10,
      total_mib: Math.round(totalMib * 10) / 10,
    },
    candidates,
  };
}
