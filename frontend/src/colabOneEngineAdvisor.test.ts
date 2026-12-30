import { describe, expect, it } from "vitest";
import {
  formatColabOneSmLabel,
  normalizeColabOneComputeCap,
  recommendColabOneInferencePlan,
  type ColabOneAdvisorModelInput,
} from "./colabOneEngineAdvisor";
import {
  describeColabOneQuantization,
  describeColabOneRuntimeParams,
  planColabOneVersionOptions,
  resolveColabOneGpuTarget,
  type ColabOneHubFile,
} from "./modelCompatibility";
import {
  setColabOneLocale,
  translateColabOneBackendText,
  type ColabOneLocale,
} from "./i18n";

const ALL_LOCALES: ColabOneLocale[] = [
  "zh-CN",
  "en-US",
  "zh-TW",
  "zh-HK",
  "ja-JP",
  "ko-KR",
];

function makeQwen4Gguf(
  quant: string,
  shard1Gb: number,
  shard2Gb: number,
): ColabOneAdvisorModelInput {
  return {
    id: `qwen4-35b-a3b-${quant.toLowerCase()}`,
    name: `Qwen4-35B-A3B (${quant})`,
    description: `35B-A3B MoE + 20B PLE / ${quant}`,
    format: "gguf",
    context_length: 16384,
    files: [
      {
        repo: "unsloth/Qwen4-35B-A3B-GGUF",
        path: `Qwen4-35B-A3B-${quant}-00001-of-00002.gguf`,
        size: Math.round(shard1Gb * 1024 ** 3),
        role: "model",
      },
      {
        repo: "unsloth/Qwen4-35B-A3B-GGUF",
        path: `Qwen4-35B-A3B-${quant}-00002-of-00002.gguf`,
        size: Math.round(shard2Gb * 1024 ** 3),
        role: "shard",
      },
    ],
  };
}

function makeQwen4Fp8(totalGb = 35.5): ColabOneAdvisorModelInput {
  const half = Math.round((totalGb / 2) * 1024 ** 3);
  return {
    id: "qwen4-35b-a3b-fp8",
    name: "Qwen4-35B-A3B-FP8",
    format: "safetensors",
    context_length: 32768,
    files: [
      {
        repo: "Qwen/Qwen4-35B-A3B-FP8",
        path: "model-00001-of-00002.safetensors",
        size: half,
        role: "model",
      },
      {
        repo: "Qwen/Qwen4-35B-A3B-FP8",
        path: "model-00002-of-00002.safetensors",
        size: half,
        role: "shard",
      },
    ],
  };
}

describe("ColabOne hardware-aware multi-engine advisor", () => {
  it("normalizes CUDA compute capabilities and SM labels consistently", () => {
    expect(normalizeColabOneComputeCap("8.9")).toBe("8.9");
    expect(normalizeColabOneComputeCap("sm_120")).toBe("12.0");
    expect(normalizeColabOneComputeCap("75")).toBe("7.5");
    expect(normalizeColabOneComputeCap("", "NVIDIA L4")).toBe("8.9");
    expect(normalizeColabOneComputeCap("", "NVIDIA RTX PRO 6000 Blackwell")).toBe("12.0");
    expect(normalizeColabOneComputeCap("", "NVIDIA H100")).toBe("9.0");
    expect(normalizeColabOneComputeCap("", "Tesla T4")).toBe("7.5");
    expect(formatColabOneSmLabel("8.9")).toBe("sm_89");
    expect(formatColabOneSmLabel("12.0")).toBe("sm_120");
  });

  it("recommends precision-first Seppia, SGLang, and llama.cpp stacks across all Colab GPUs", () => {
    const q8 = makeQwen4Gguf("Q8_0", 35.6, 20.3);
    const q6 = makeQwen4Gguf("Q6_K", 27.0, 15.8);
    const q5 = makeQwen4Gguf("Q5_K_M", 22.9, 13.7);
    const q4 = makeQwen4Gguf("Q4_K_M", 19.6, 12.1);
    const iq4 = makeQwen4Gguf("UD-IQ4_XS", 18.3, 11.4);
    const fp8 = makeQwen4Fp8(35.5);

    const l4 = resolveColabOneGpuTarget("L4");
    const g4 = resolveColabOneGpuTarget("G4");
    const h100 = resolveColabOneGpuTarget("H100");
    const t4 = resolveColabOneGpuTarget("T4");

    // L4 + Qwen4 Q8_0 -> auto-routes to Strata (--ple-io direct) to avoid Seppia Q8 offload/PLE cliff
    const l4Q8 = recommendColabOneInferencePlan(q8, l4);
    expect(l4Q8.effective_engine).toBe("strata");
    expect(l4Q8.speculative_mode).toBe("off");
    expect(l4Q8.tuning.strata_ple_io).toBe("direct");
    expect(l4Q8.fallback_engines).toEqual(["llama_cpp"]);
    expect(l4Q8.full_vram).toBe(false);
    expect(l4Q8.memory.seppia_fast_kernel).toBe(false);
    expect(l4Q8.warnings).toEqual([]);

    // Manual llama_cpp on L4 Q8_0 disables MTP under heavy offload and sets moe_cache_mib=2048
    const l4Q8Llama = recommendColabOneInferencePlan(q8, l4, null, {
      engine: "llama_cpp",
    });
    expect(l4Q8Llama.effective_engine).toBe("llama_cpp");
    expect(l4Q8Llama.speculative_mode).toBe("off");
    expect(l4Q8Llama.moe_cache_mib).toBe(2048);
    expect(l4Q8Llama.estimated_tps).toContain("18-35");
    expect(l4Q8Llama.warnings).toEqual([]);

    // Forcing MTP on heavy-offload llama.cpp emits llama_mtp_offload_thrash with off + Strata actions
    const l4Q8LlamaMtp = recommendColabOneInferencePlan(q8, l4, null, {
      engine: "llama_cpp",
      speculative_mode: "mtp",
    });
    expect(l4Q8LlamaMtp.warnings.map((w) => w.code)).toEqual([
      "llama_mtp_offload_thrash",
    ]);
    expect(l4Q8LlamaMtp.warnings[0].action?.speculative_mode).toBe("off");
    expect(l4Q8LlamaMtp.warnings[0].secondary_action?.engine).toBe("strata");

    // Real Unsloth UD-Q6_K (27.18 + 20.27 GiB) exceeds L4 Seppia PLE RAM budget -> routes to Strata --ple-io direct
    const realUdQ6 = makeQwen4Gguf("UD-Q6_K", 27.18, 20.27);
    const l4RealQ6 = recommendColabOneInferencePlan(realUdQ6, l4);
    expect(l4RealQ6.effective_engine).toBe("strata");
    expect(l4RealQ6.tuning.strata_ple_io).toBe("direct");
    expect(l4RealQ6.memory.ple_fits_in_ram).toBe(true);
    const l4RealQ6ForcedSeppia = recommendColabOneInferencePlan(realUdQ6, l4, null, {
      engine: "seppia",
    });
    expect(l4RealQ6ForcedSeppia.memory.ple_fits_in_ram).toBe(false);
    expect(l4RealQ6ForcedSeppia.warnings.map((w) => w.code)).toContain("seppia_ple_ram_pressure");

    // Official UD-Q4_K_XL (23.02 + 10.73 GiB) on L4 -> Seppia fast pool + MTP + RAM-resident PLE
    const q4xl = makeQwen4Gguf("UD-Q4_K_XL", 23.02, 10.73);
    const l4Q4xl = recommendColabOneInferencePlan(q4xl, l4);
    expect(l4Q4xl.effective_engine).toBe("seppia");
    expect(l4Q4xl.speculative_mode).toBe("mtp");
    expect(l4Q4xl.memory.ple_fits_in_ram).toBe(true);
    expect(l4Q4xl.memory.moe_residency_pct).toBeGreaterThanOrEqual(80);
    expect(l4Q4xl.warnings).toEqual([]);

    // Official Mia-AiLab EXL3-24GB (18.51 GiB GPU + 38.15 GiB BF16 Host PLE) on L4 -> Seppia full-VRAM + DFlash2
    const exl3Spec: ColabOneAdvisorModelInput = {
      id: "qwen4-35b-a3b-exl3",
      name: "Qwen4-35B-A3B (EXL3-24GB)",
      description: "EXL3 4.0bpw / 18.5G VRAM + 38.2G BF16 PLE",
      format: "safetensors",
      context_length: 131072,
      files: [
        {
          repo: "Mia-AiLab/Qwen4-35B-A3B-EXL3-24GB",
          path: "model-00001-of-00014.safetensors",
          size: Math.round(56.66 * 1024 ** 3),
          role: "model",
        },
      ],
    };
    const l4Exl3 = recommendColabOneInferencePlan(exl3Spec, l4);
    expect(l4Exl3.model_profile.quantization).toBe("EXL3");
    expect(l4Exl3.model_profile.has_native_mtp).toBe(false);
    expect(l4Exl3.effective_engine).toBe("seppia");
    expect(l4Exl3.full_vram).toBe(true);
    expect(l4Exl3.speculative_mode).toBe("dflash2");
    expect(l4Exl3.speed_tier).toBe("ultra");
    expect(l4Exl3.estimated_tps).toContain("180-280");
    expect(l4Exl3.memory.host_ple_mib).toBeGreaterThan(38000);
    expect(l4Exl3.memory.active_weight_mib).toBeLessThan(20000);
    expect(l4Exl3.warnings).toEqual([]);
    // SGLang rejects EXL3
    const sglangExl3 = recommendColabOneInferencePlan(exl3Spec, g4, null, {
      engine: "sglang",
    });
    expect(sglangExl3.effective_engine).toBe("seppia");
    expect(sglangExl3.override_rejected_reason).toContain("EXL3");
    // Dynamic --embed-host: off on spacious G4, on on tight L4 (UD-Q4_K_XL or long-context Q4)
    expect(recommendColabOneInferencePlan(q4, g4).tuning.seppia_embed_host).toBe(false);
    expect(recommendColabOneInferencePlan(q4xl, l4).tuning.seppia_embed_host).toBe(true);
    expect(
      recommendColabOneInferencePlan(q4, l4, null, { context_length: 262144 }).tuning
        .seppia_embed_host,
    ).toBe(true);

    // L4 + Qwen4 Q6_K / Q5_K_M -> near-lossless fast k-quant -> Seppia fast pool + RAM-resident PLE + native MTP
    const l4Q6 = recommendColabOneInferencePlan(q6, l4);
    expect(l4Q6.effective_engine).toBe("seppia");
    expect(l4Q6.speculative_mode).toBe("mtp");
    expect(l4Q6.full_vram).toBe(false);
    expect(l4Q6.memory.seppia_fast_kernel).toBe(true);
    expect(l4Q6.memory.ple_fits_in_ram).toBe(true);
    expect(l4Q6.memory.moe_residency_pct).toBeGreaterThanOrEqual(65);
    expect(l4Q6.speed_tier).toBe("fast");
    expect(l4Q6.estimated_tps).toContain("85-145");
    expect(l4Q6.warnings).toEqual([]);

    // Auto at 256K on Q6_K picks seal4 (~1.5 GB) with zero self-contradictory warnings
    const l4Q6_256k = recommendColabOneInferencePlan(q6, l4, null, {
      context_length: 262144,
    });
    expect(l4Q6_256k.effective_engine).toBe("seppia");
    expect(l4Q6_256k.kv_cache_mode).toBe("seal4");
    expect(l4Q6_256k.warnings).toEqual([]);

    // Underscore-delimited quant filenames must extract identically to Python
    const underscoreQ6: ColabOneAdvisorModelInput = {
      id: "hf-underscore-q6",
      name: "Qwen4-35B-A3B",
      format: "gguf",
      files: [
        {
          repo: "community/Qwen4-35B-A3B-GGUF",
          path: "Qwen4_35B_A3B_Q6_K_00001-of-00002.gguf",
          size: Math.round(27.0 * 1024 ** 3),
          role: "model",
        },
        {
          repo: "community/Qwen4-35B-A3B-GGUF",
          path: "Qwen4_35B_A3B_Q6_K_00002-of-00002.gguf",
          size: Math.round(15.8 * 1024 ** 3),
          role: "shard",
        },
      ],
    };
    const recUnderscoreQ6 = recommendColabOneInferencePlan(underscoreQ6, l4);
    expect(recUnderscoreQ6.model_profile.quantization).toBe("Q6_K");
    expect(recUnderscoreQ6.memory.seppia_fast_kernel).toBe(true);
    expect(recUnderscoreQ6.effective_engine).toBe("seppia");

    // Manual seal4 at 1M on L4 Q4_K_M warns even when boot fits (with secondary zero-eviction action), while G4 96G does not
    const l4Q4_1mSeal4 = recommendColabOneInferencePlan(q4, l4, null, {
      context_length: 1048576,
      kv_cache_mode: "seal4",
    });
    expect(l4Q4_1mSeal4.warnings.map((w) => w.code)).toEqual([
      "seppia_kv_starves_moe_cache",
    ]);
    expect(l4Q4_1mSeal4.warnings[0].action?.kv_cache_mode).toBe("seal2");
    expect(l4Q4_1mSeal4.warnings[0].secondary_action?.context_length).toBe(
      l4Q4_1mSeal4.memory.max_zero_eviction_ctx,
    );
    expect(l4Q4_1mSeal4.memory.max_zero_eviction_ctx).toBeGreaterThanOrEqual(16384);
    const g4Q4_1mSeal4 = recommendColabOneInferencePlan(q4, g4, null, {
      context_length: 1048576,
      kv_cache_mode: "seal4",
    });
    expect(g4Q4_1mSeal4.warnings).toEqual([]);

    const l4Q5 = recommendColabOneInferencePlan(q5, l4);
    expect(l4Q5.effective_engine).toBe("seppia");
    expect(l4Q5.speculative_mode).toBe("mtp");
    expect(l4Q5.warnings).toEqual([]);

    // L4 + Qwen4 Q4_K_M / UD-IQ4_XS: Seppia + DFlash2 + full VRAM ultra speed.
    // UD-IQ4_XS (18.3 GiB) leaves enough headroom for 256K Seal4 zero-eviction,
    // while Q4_K_M (19.6 GiB) stays at 128K.
    for (const [fullSpec, expectedCtx] of [
      [q4, 131072],
      [iq4, 262144],
    ] as const) {
      const rec = recommendColabOneInferencePlan(fullSpec, l4);
      expect(rec.effective_engine).toBe("seppia");
      expect(rec.speculative_mode).toBe("dflash2");
      expect(rec.drafter_id).toBe("qwen4-35b-a3b-dflash2");
      expect(rec.full_vram).toBe(true);
      expect(rec.speed_tier).toBe("ultra");
      expect(rec.estimated_tps).toContain("180-280");
      expect(rec.recommended_context_length).toBe(expectedCtx);
      expect(rec.warnings).toEqual([]);
    }

    // G4 + Qwen4 Q8_0 -> Seppia + DFlash2 + BF16 KV + full VRAM (honest generic Q8_0 band)
    const g4Q8 = recommendColabOneInferencePlan(q8, g4);
    expect(g4Q8.effective_engine).toBe("seppia");
    expect(g4Q8.speculative_mode).toBe("dflash2");
    expect(g4Q8.kv_cache_mode).toBe("bf16");
    expect(g4Q8.full_vram).toBe(true);
    expect(g4Q8.estimated_tps).toContain("260-480");
    expect(g4Q8.warnings).toEqual([]);

    // G4 + Qwen4 Q4_K_M -> full Blackwell fast k-quant band
    const g4Q4 = recommendColabOneInferencePlan(q4, g4);
    expect(g4Q4.estimated_tps).toContain("450-850");

    // H100 + Qwen4 Q8_0 -> llama.cpp + native MTP; T4 (16G VRAM / 13G RAM) -> Strata --ple-io direct
    const h100Q8 = recommendColabOneInferencePlan(q8, h100);
    expect(h100Q8.effective_engine).toBe("llama_cpp");
    expect(h100Q8.speculative_mode).toBe("mtp");

    const t4Q8 = recommendColabOneInferencePlan(q8, t4);
    expect(t4Q8.effective_engine).toBe("strata");
    expect(t4Q8.tuning.strata_ple_io).toBe("direct");
    expect(t4Q8.speculative_mode).toBe("off");
    const t4Q8Llama = recommendColabOneInferencePlan(q8, t4, null, {
      engine: "llama_cpp",
    });
    expect(t4Q8Llama.effective_engine).toBe("llama_cpp");
    expect(t4Q8Llama.speculative_mode).toBe("off");
    expect(t4Q8Llama.moe_cache_mib).toBe(1536);

    // H100 & G4 + Qwen4 FP8 Safetensors -> SGLang + DFlash2
    const h100Fp8 = recommendColabOneInferencePlan(fp8, h100);
    expect(h100Fp8.effective_engine).toBe("sglang");
    expect(h100Fp8.speculative_mode).toBe("dflash2");

    const g4Fp8 = recommendColabOneInferencePlan(fp8, g4);
    expect(g4Fp8.effective_engine).toBe("sglang");
    expect(g4Fp8.fallback_engines).toEqual(["seppia"]);

    // L4 + Qwen4 FP8 Safetensors -> SGLang overflows 24G VRAM -> Seppia hot-expert pool + native MTP (no DFlash2 thrash)
    const l4Fp8 = recommendColabOneInferencePlan(fp8, l4);
    expect(l4Fp8.effective_engine).toBe("seppia");
    expect(l4Fp8.speculative_mode).toBe("mtp");

    // Incompatible override rejected cleanly
    const rejected = recommendColabOneInferencePlan(q6, l4, null, {
      engine: "sglang",
    });
    expect(rejected.effective_engine).toBe("seppia");
    expect(rejected.override_rejected_reason).toContain("Safetensors");

    // Manual override to slow cliff surfaces all 4 pre-load guardrail warnings with 1-click fixes
    const forcedCliff = recommendColabOneInferencePlan(q8, l4, null, {
      engine: "seppia",
      speculative_mode: "dflash2",
      kv_cache_mode: "seal4",
      context_length: 1048576,
    });
    expect(forcedCliff.effective_engine).toBe("seppia");
    expect(forcedCliff.speed_tier).toBe("hybrid");
    expect(forcedCliff.estimated_tps).toContain("12-30");
    expect(forcedCliff.memory.ple_fits_in_ram).toBe(false);
    expect(forcedCliff.warnings.map((w) => w.code).sort()).toEqual([
      "seppia_dflash2_offload_thrash",
      "seppia_kv_starves_moe_cache",
      "seppia_ple_ram_pressure",
      "seppia_slow_quant_offload",
    ]);
    for (const w of forcedCliff.warnings) {
      expect(w.action?.label.length).toBeGreaterThan(0);
    }

    // Live runtime with an already-loaded model or running ComfyUI must compute clean post-unload VRAM/RAM headroom
    const liveRuntime = {
      loaded_model: "qwen4-35b-a3b-q8",
      gpu: {
        name: "NVIDIA L4",
        compute_cap: "8.9",
        total_mib: 23034,
        used_mib: 21700,
      },
      resources: {
        memory: {
          total_bytes: 53 * 1024 ** 3,
          available_bytes: 16 * 1024 ** 3,
        },
      },
    } as never;
    const switchToIq4 = recommendColabOneInferencePlan(iq4, null, liveRuntime);
    expect(switchToIq4.effective_engine).toBe("seppia");
    expect(switchToIq4.full_vram).toBe(true);
    expect(switchToIq4.speculative_mode).toBe("dflash2");
    expect(switchToIq4.gpu.host_ram_avail_mib).toBeGreaterThan(45000);

    const comfyLiveRuntime = {
      loaded_model: "",
      active_engine: "comfyui",
      comfyui: { running: true },
      gpu: {
        name: "NVIDIA L4",
        compute_cap: "8.9",
        total_mib: 23034,
        used_mib: 18500,
      },
      resources: {
        memory: {
          total_bytes: 53 * 1024 ** 3,
          available_bytes: 30 * 1024 ** 3,
        },
      },
    } as never;
    const fromComfyToQ6 = recommendColabOneInferencePlan(q6, null, comfyLiveRuntime);
    expect(fromComfyToQ6.effective_engine).toBe("seppia");
    expect(fromComfyToQ6.memory.ple_fits_in_ram).toBe(true);

    // Fast-kernel heavy offload (< 65% residency) auto-routes to Strata and warns when Seppia is manually forced
    const sm86_16gRuntime = {
      loaded_model: "",
      gpu: {
        name: "NVIDIA RTX A4000",
        compute_cap: "8.6",
        total_mib: 16384,
        used_mib: 300,
      },
      resources: {
        memory: {
          total_bytes: 64 * 1024 ** 3,
          available_bytes: 56 * 1024 ** 3,
        },
      },
    } as never;
    expect(recommendColabOneInferencePlan(q6, null, sm86_16gRuntime).effective_engine).toBe("strata");
    const forcedHeavy = recommendColabOneInferencePlan(q6, null, sm86_16gRuntime, {
      engine: "seppia",
    });
    expect(forcedHeavy.effective_engine).toBe("seppia");
    expect(forcedHeavy.warnings.map((w) => w.code)).toContain("seppia_heavy_offload");

    // Compatible override honored + dynamic per-GPU peak tuning
    const forcedLlama = recommendColabOneInferencePlan(q6, l4, null, {
      engine: "llama_cpp",
    });
    expect(forcedLlama.effective_engine).toBe("llama_cpp");
    expect(forcedLlama.override_rejected_reason).toBe("");
    expect(forcedLlama.moe_cache_mib).toBe(4096);

    // Per-GPU attention backends & peak tips
    expect(h100Fp8.tuning.attention_backend).toBe("fa3");
    expect(h100Fp8.tuning.sglang_mem_fraction).toBe(0.9);
    expect(h100Fp8.tuning.sglang_chunked_prefill).toBe(16384);
    expect(g4Fp8.tuning.attention_backend).toBe("flashinfer");
    expect(h100Q8.tuning.llama_batch_size).toBe(4096);
    expect(h100Q8.tuning.llama_ubatch_size).toBe(512);
    expect(h100Q8.parallel_slots).toBe(16);
    expect(
      recommendColabOneInferencePlan(q8, h100, null, { parallel_slots: 1 }).tuning
        .llama_ubatch_size,
    ).toBe(2048);
    expect(h100Q8.tuning.llama_mtp_draft_n).toBe(4);
    expect(h100Q8.peak_tip.length).toBeGreaterThan(0);
    expect(l4Q8.peak_tip.length).toBeGreaterThan(0);
    expect(l4Q6.peak_tip.length).toBeGreaterThan(0);
    expect(t4Q8.peak_tip.length).toBeGreaterThan(0);
  });

  it("describes Safetensors quantization tags and translates multi-engine backend messages across all 6 locales", () => {
    expect(describeColabOneQuantization("FP8").code).toBe("FP8");
    expect(describeColabOneQuantization("NVFP4").code).toBe("NVFP4");
    expect(describeColabOneQuantization("EXL3").code).toBe("EXL3");
    expect(
      describeColabOneQuantization("", "model-00001-of-00002.safetensors").code,
    ).toBe("SAFETENSORS");

    const cjkRe = /[\u3400-\u9fff\uf900-\ufaff]/;
    expect(normalizeColabOneComputeCap("sm_121")).toBe("12.1");
    expect(normalizeColabOneComputeCap("250.00")).toBe("");
    const samples = [
      "35B-A3B MoE + 20B PLE / Q8_0 / Seppia DFlash2 热专家缓存",
      "35B-A3B MoE + 20B PLE / Q8_0 / 40G+ 全显存极速 · 24G Strata 零内存 PLE / llama.cpp",
      "35B-A3B MoE + 20B PLE / UD-IQ4_XS / 24G 全显存 + SealKV 1M 上下文",
      "35B-A3B MoE + 20B BF16 PLE / EXL3 4.0bpw / 18.5G 显存近 BF16 无损 (+0.07% PPL) + Seppia DFlash2",
      "35B-A3B MoE + 20B PLE / UD-Q4_K_XL / 24G 高常驻 Seppia 快核 · 10.7G 轻量 PLE",
      "性能风险提示：Seppia 对 Q8_0 量化缺少快速 CUDA 核且显存溢出（仅约 54% 专家在显存），首字与生成速度会显著下降；保留无损精度建议切用 Strata / llama.cpp，或改用 EXL3-24GB / UD-Q4_K_XL / UD-IQ4_XS。",
      "性能风险提示：当前 llama.cpp 仅约 54% MoE 专家在显存，开启 MTP 并行验证会放大跨总线/CPU 专家读取约 3-4 倍，建议关闭投机或改用 Strata。",
      "硬件自适应推荐引擎：Strata（MIT 开源 + --ple-io direct 零内存 PLE 直读（把宿主机内存 100% 留给 MoE 专家）+ 全架构 CUDA 热专家缓存；预计速度 40-75 tok/s）",
      "Strata CUDA 12 预编译核需 sm_70 及以上显卡，当前为 sm_61",
      "首次使用 Strata，正在切分 Qwen4 主干视图（一次性缓存）…",
      "Strata Control v0.2.29 安装完成",
      "Strata (q4_lite) v0.2.29 引擎安装完成",
      "性能风险提示：Seppia 对 Q8_0 量化缺少快速 CUDA 核且显存溢出（仅约 54% 专家在显存），首字与生成速度会显著下降；保留无损精度建议切用 llama.cpp，或改用 Q6_K / Q5_K_M / Q4_K_M。",
      "性能风险提示：Seppia 当前显存仅能常驻约 48% MoE 专家，跨 PCIe 换入开销高，首字与生成速度会显著下降；建议切换为 llama.cpp 混合装配或改选更小量化。",
      "性能风险提示：Seppia 锁定约 32.0 GB 宿主机内存存放 MoE 专家后，剩余内存不足以预热 20.3 GB PLE 词表，长提示词首字可能触发频繁磁盘随机读取。",
      "性能风险提示：当前专家未全显存常驻（约 54%），开启 DFlash2 并行验证 8 个 token 会放大跨 PCIe 缓存缺失约 6 倍，拖慢出字速度。",
      "性能风险提示：在显存紧张状态下配置 1M 上下文与 KV SEAL4（峰值约 5.7 GB），对话变长后会自动挤占 MoE 热专家显存槽位导致越聊越慢。",
      "硬件自适应推荐引擎：llama.cpp（全显卡通用 + 原生全格式 CUDA 核 + 原生 MTP 投机解码 + --moe-cache-mib 热专家显存 LRU 缓存；预计速度 45-85 tok/s）",
      "硬件自适应推荐引擎：Seppia（0-VRAM Host PLE + Seppia 快核热专家显存池（约 74% 常驻）+ 原生 MTP，近无损且避免 PCIe 抖动；预计速度 85-145 tok/s）",
      "硬件自适应推荐引擎：SGLang（RadixAttention 自动前缀缓存 + Continuous Batching + DFlash2 块并行验证，高并发与长会话最强；预计速度 140-260 tok/s (单流) / 850+ tok/s (并发)）",
      "手动指定引擎不适用于当前环境（Seppia 预编译核仅覆盖 sm_86 / sm_89 (L4) / sm_120 (G4)，当前显卡为 sm_90），已自动切换至 llama.cpp",
      "手动指定引擎不适用于当前环境（SGLang 需要 Safetensors (FP8 / NVFP4 / BF16 / AWQ) 权重格式，当前为 GGUF），已自动切换至 Seppia",
      "手动指定引擎不适用于当前环境（模型主干体积超出当前显存，SGLang 无法自动热专家卸载（请换大显存卡或使用 Seppia/GGUF）），已自动切换至 Seppia",
      "Seppia 对 Q8_0 量化缺少快核且显存溢出（约 54% 常驻），当前显卡更适合 llama.cpp 保留精度",
      "Seppia 锁定 MoE 专家后会挤占 PLE 词表内存触发磁盘缺页，当前显卡更适合 llama.cpp",
      "显存仅能常驻约 48% MoE 专家，Seppia 跨 PCIe 搬运开销过大，建议换 llama.cpp 或 Q5_K_M / Q6_K",
      "模型加载成功，远端 Seppia 推理服务已就绪",
      "通过 SGLang 加载到远端显存",
      "Seppia 未能完成装载（CUDA OOM），自动无缝回退至 llama.cpp…",
      "上下文长度需在 512 到 1048576 之间",
      "当前远端服务版本暂不支持 Safetensors 格式，请先在「远端设备」升级远端服务",
      "模型加载超过超时上限",
      "装载模型后自动开启对外 API 设置不合法",
      "已开启装载模型后自动启动对外 API",
      "已关闭装载模型后自动启动对外 API",
      "模型已装载，因尚未配置对外 API 固定域名或 Cloudflare Tunnel Token，已跳过自动开启对外 API",
      "模型已装载，正在按系统设置自动开启对外 API 服务与公网隧道",
      "模型已装载完成，已自动开启对外 API 服务与公网隧道",
      "模型已装载，自动开启对外 API 失败，请手动开启：tunnel token invalid",
      "远端磁盘剩余空间不足以构建 Strata 主干视图，将自动回退至 llama.cpp",
      "当前远端 GPU 不支持该模型格式或量化版本",
      "当前远端服务尚未升级，已将 Strata 自动降级为自动推荐引擎（升级远端服务后生效）",
      "当前远端服务尚未升级，已将 SealKV 3-bit 自动降级为 SealKV 4-bit（升级远端服务后生效）",
      "catalog/engine.json 缺少 Strata q4_lite 架构包配置",
      "Strata (q4_lite) 安装包中未找到可执行文件",
      "Strata 主干切分失败（退出码 1）：out of memory",
      "Strata 专家索引构建失败（退出码 2）：bad gguf",
      "启动 Strata：Strata 装载（零内存 PLE 直读 · KV int8 · 热专家缓存）",
      "启动 Strata：Strata 稳定兼容装载（32K · KV int8）",
      "启动 Strata：Strata 稳定兼容装载（32K · KV fp8）",
      "启动 Seppia：Seppia SealKV 均衡装载（DFlash2 · KV seal3 · 0-VRAM PLE）",
      "Strata 准备失败（远端磁盘剩余空间不足以构建 Strata 主干视图，将自动回退至 llama.cpp），正在自动回退至 llama.cpp…",
      "切分 Strata 主干视图（一次性缓存）",
      "构建 Strata 专家索引与分词器",
      "Strata Inkling 分词器构建超时",
      "当前文件系统不支持 O_DIRECT 直读，Strata PLE 自动切换为 mmap 映射模式",
      "通过 Strata 加载到远端显存（已耗时 20 秒）",
      "通过 Strata 混合装载到显存与内存",
      "通过 Strata 混合装载到显存与内存（已耗时 45 秒）",
      "通过 llama.cpp 降级装载（方案 1/3）",
      "通过 Strata 降级装载（方案 2/3 · 已耗时 30 秒）",
      "默认思考程度无效，仅支持 auto、none、low、medium 或 high",
      "强制覆盖开关必须为布尔值",
      "override_client 必须为布尔值",
      "已保存本地默认思考程度，但热同步至远端失败：connection refused",
      "已更新对外 API 默认思考程度：跟随客户端",
      "已更新对外 API 默认思考程度：高（客户端未传时兜底）",
      "已更新对外 API 默认思考程度：关闭思考（强制覆盖客户端参数）",
      "Strata 专家画像路径不能是符号链接",
    ];
    for (const locale of ALL_LOCALES) {
      setColabOneLocale(locale, { persist: false, syncNative: false });
      for (const sample of samples) {
        const out = translateColabOneBackendText(sample, locale);
        expect(out.length).toBeGreaterThan(0);
        if (locale === "en-US" || locale === "ko-KR") {
          expect(cjkRe.test(out), `${locale}: ${out}`).toBe(false);
        }
        if (locale === "zh-TW") {
          expect(out).not.toContain("顯存");
        }
      }
    }
    setColabOneLocale("zh-CN", { persist: false, syncNative: false });
  });

  it("computes first-principles physical VRAM, Host PLE separation, and 256K/512K/1M context descriptions across all engines", () => {
    const l4 = resolveColabOneGpuTarget("L4");
    const h100 = resolveColabOneGpuTarget("H100");
    const q6: ColabOneAdvisorModelInput = {
      id: "qwen4-q6",
      name: "Qwen4-35B-A3B (Q6_K)",
      description: "35B-A3B MoE + 20B PLE / Q6_K",
      format: "gguf",
      files: [
        { path: "Qwen4-35B-A3B-Q6_K-00001-of-00002.gguf", size: 27.0 * 1024 ** 3 },
        { path: "Qwen4-35B-A3B-Q6_K-00002-of-00002.gguf", size: 15.8 * 1024 ** 3 },
      ],
    };
    const q8: ColabOneAdvisorModelInput = {
      id: "qwen4-q8",
      name: "Qwen4-35B-A3B (Q8_0)",
      description: "35B-A3B MoE + 20B PLE / Q8_0",
      format: "gguf",
      files: [
        { path: "Qwen4-35B-A3B-Q8_0-00001-of-00002.gguf", size: 21.6 * 1024 ** 3 },
        { path: "Qwen4-35B-A3B-Q8_0-00002-of-00002.gguf", size: 12.1 * 1024 ** 3 },
      ],
    };

    const rec256 = recommendColabOneInferencePlan(q6, l4, null, { context_length: 262144 });
    expect(rec256.effective_engine).toBe("seppia");
    expect(rec256.kv_cache_mode).toBe("seal4");
    expect(rec256.memory.elastic_kv).toBe(true);
    expect(rec256.memory.supports_ultra_long_ctx).toBe(true);
    expect(rec256.memory.host_ple_mib).toBeGreaterThan(15500);
    expect(rec256.memory.kv_delta_from_8k_mib).toBeGreaterThan(1200);
    expect(rec256.memory.kv_delta_from_8k_mib).toBeLessThan(1700);

    const rec512 = recommendColabOneInferencePlan(q6, l4, null, { context_length: 524288 });
    expect(rec512.kv_cache_mode).toBe("seal3");
    expect(rec512.memory.kv_delta_from_8k_mib).toBeGreaterThan(2000);
    expect(rec512.memory.kv_delta_from_8k_mib).toBeLessThan(2600);

    const rec1m = recommendColabOneInferencePlan(q6, l4, null, { context_length: 1048576 });
    expect(rec1m.kv_cache_mode).toBe("seal2");
    expect(rec1m.memory.kv_delta_from_8k_mib).toBeGreaterThan(3000);
    expect(rec1m.memory.kv_delta_from_8k_mib).toBeLessThan(3700);

    // Version picker using physical VRAM recognizes Qwen4 UD-IQ4_XS (~30 GiB total = ~19.5 GiB core + ~10.5 GiB Host PLE) as full VRAM on L4 24G.
    const iq4File: ColabOneHubFile = {
      filename: "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf",
      quantization: "UD-IQ4_XS",
      size: Math.round(30 * 1024 ** 3),
      shards: 2,
      supported: true,
      reason: "",
    };
    const versionPlan = planColabOneVersionOptions(
      [iq4File],
      l4,
      8192,
      "",
      undefined,
      false,
      undefined,
      (file, ctx) =>
        recommendColabOneInferencePlan(
          {
            name: "Qwen4-35B-A3B-GGUF",
            repo: "unsloth/Qwen4-35B-A3B-GGUF",
            filename: file.filename,
            format: "gguf",
            size: file.size,
            context_length: ctx,
          },
          l4,
          null,
          { context_length: ctx },
        ).memory.estimated_vram_mib,
    );
    expect(versionPlan.fullVramCount).toBe(1);
    expect(versionPlan.all[0].fit.requiresHybrid).toBe(false);

    // llama.cpp unlocks ultra-long contexts on hybrid families and auto-selects q4_0 KV for non-MLA >= 256K, but preserves q8_0 for MLA.
    const llama512 = recommendColabOneInferencePlan(q8, h100, null, {
      engine: "llama_cpp",
      context_length: 524288,
      kv_cache_mode: "auto",
    });
    expect(llama512.effective_engine).toBe("llama_cpp");
    expect(llama512.kv_cache_mode).toBe("q4_0");
    expect(llama512.memory.supports_ultra_long_ctx).toBe(true);
    expect(llama512.memory.elastic_kv).toBe(false);

    const dsMla = recommendColabOneInferencePlan(
      {
        name: "DeepSeek-V4-Q4_K_M",
        description: "DeepSeek-V4 MLA MoE",
        format: "gguf",
        size: 45 * 1024 ** 3,
      },
      h100,
      null,
      { engine: "llama_cpp", context_length: 524288, kv_cache_mode: "auto" },
    );
    expect(dsMla.kv_cache_mode).toBe("q8_0");
    expect(dsMla.memory.supports_ultra_long_ctx).toBe(true);

    // 256K / 512K / 1M runtime param descriptions are distinct and 1M never renders "1024K".
    setColabOneLocale("zh-CN", { persist: false, syncNative: false });
    const d256 = describeColabOneRuntimeParams(262144, 0.7);
    const d512 = describeColabOneRuntimeParams(524288, 0.7);
    const d1m = describeColabOneRuntimeParams(1048576, 0.7);
    expect(d256.contextEffect).toContain("19 万");
    expect(d512.contextEffect).toContain("38 万");
    expect(d1m.contextEffect).toContain("75 万");
    expect(d1m.combinedEffect).toContain("1M 上下文");
    expect(d1m.combinedEffect).not.toContain("1024K");
  });

  it("guards unbootable EXL3 on unsupported GPUs, tunes L4 EXL3 128K KV headroom, and keeps Strata speculative mode honest", () => {
    const l4 = resolveColabOneGpuTarget("L4");
    const h100 = resolveColabOneGpuTarget("H100");
    const t4 = resolveColabOneGpuTarget("T4");
    const exl3: ColabOneAdvisorModelInput = {
      id: "qwen4-35b-a3b-exl3",
      name: "Qwen4-35B-A3B (EXL3-24GB)",
      format: "safetensors",
      files: [
        {
          repo: "Mia-AiLab/Qwen4-35B-A3B-EXL3-24GB",
          path: "model-00001-of-00004.safetensors",
          size: Math.round(57.6 * 1024 ** 3),
          role: "model",
        },
      ],
    };

    const l4Exl3_128k = recommendColabOneInferencePlan(exl3, l4, null, {
      context_length: 131072,
    });
    expect(l4Exl3_128k.effective_engine).toBe("seppia");
    expect(l4Exl3_128k.kv_cache_mode).toBe("seal4");
    expect(l4Exl3_128k.full_vram).toBe(true);

    const l4Exl3_32k = recommendColabOneInferencePlan(exl3, l4, null, {
      context_length: 32768,
    });
    expect(l4Exl3_32k.kv_cache_mode).toBe("bf16");

    for (const gpu of [h100, t4]) {
      const rec = recommendColabOneInferencePlan(exl3, gpu, null, {
        context_length: 32768,
      });
      expect(rec.effective_engine).toBe("seppia");
      expect(rec.candidates.every((c) => !c.available)).toBe(true);
      expect(rec.estimated_tps).toBe("");
      expect(rec.fallback_engines).toEqual([]);
      expect(rec.speculative_mode).toBe("off");
      expect(rec.precision_note).toBe("");
      expect(rec.warnings.map((w) => w.code)).toEqual(["engine_unsupported_on_gpu"]);
    }

    const q8: ColabOneAdvisorModelInput = {
      id: "qwen4-q8",
      name: "Qwen4-35B-A3B (Q8_0)",
      format: "gguf",
      files: [
        { path: "Qwen4-35B-A3B-Q8_0-00001-of-00002.gguf", size: Math.round(35.6 * 1024 ** 3) },
        { path: "Qwen4-35B-A3B-Q8_0-00002-of-00002.gguf", size: Math.round(20.3 * 1024 ** 3) },
      ],
    };
    const strataT4 = recommendColabOneInferencePlan(q8, t4, null, {
      engine: "strata",
      speculative_mode: "mtp",
      kv_cache_mode: "seal3",
    });
    expect(strataT4.effective_engine).toBe("strata");
    expect(strataT4.speculative_mode).toBe("off");
    expect(strataT4.kv_cache_mode).toBe("q4_0");
    expect(strataT4.memory.elastic_kv).toBe(false);

    // Reversed 2-shard GGUF order resolves exact primary + PLE bytes.
    const revQ8: ColabOneAdvisorModelInput = {
      id: "qwen4-q8-rev",
      name: "Qwen4-35B-A3B (Q8_0)",
      format: "gguf",
      files: [
        { path: "Q8_0/Qwen4-35B-A3B-Q8_0-00002-of-00002.gguf", size: Math.round(20.0 * 1024 ** 3), role: "shard" },
        { path: "Q8_0/Qwen4-35B-A3B-Q8_0-00001-of-00002.gguf", size: Math.round(35.0 * 1024 ** 3), role: "model" },
      ],
    };
    const revRec = recommendColabOneInferencePlan(revQ8, h100, null, { context_length: 32768 });
    expect(revRec.memory.active_weight_mib).toBe(35 * 1024);
    expect(revRec.memory.host_ple_mib).toBe(20 * 1024);

    // Unbootable option (scoreOption <= -100, e.g. EXL3 on H100) must never outrank a bootable option
    // even if VRAM fit looks "comfortable", and an unbootable-only list must not badge "recommended".
    const exl3Hub: ColabOneHubFile = {
      filename: "model-00001-of-00014.safetensors",
      format: "safetensors",
      quantization: "EXL3",
      size: Math.round(57.6 * 1024 ** 3),
      shards: 14,
      supported: true,
      reason: "",
    };
    const ggufHub: ColabOneHubFile = {
      filename: "Qwen4-35B-A3B-Q8_0-00001-of-00002.gguf",
      format: "gguf",
      quantization: "Q8_0",
      size: Math.round(55.9 * 1024 ** 3),
      shards: 2,
      supported: true,
      reason: "",
    };
    const mixedPlan = planColabOneVersionOptions(
      [exl3Hub, ggufHub],
      h100,
      32768,
      "",
      undefined,
      false,
      undefined,
      (file) => (file.format === "safetensors" ? 20000 : 85000),
      (file) => (file.format === "safetensors" ? -100 : 8),
    );
    expect(mixedPlan.recommendedFilename).toBe(ggufHub.filename);

    const exl3OnlyOnH100 = planColabOneVersionOptions(
      [exl3Hub],
      h100,
      32768,
      "",
      undefined,
      false,
      undefined,
      () => 20000,
      () => -100,
    );
    expect(exl3OnlyOnH100.all[0].recommended).toBe(false);
  });

  it("splits DeepSeek-V4.1 Engram host-RAM tables, calibrates llama.cpp hybrid speeds by residency, and translates auxiliary load guard errors", () => {
    const g4 = resolveColabOneGpuTarget("G4");
    const gib = 1024 ** 3;

    const dsXxsQ3: ColabOneAdvisorModelInput = {
      name: "DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
      repo: "AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
      filename: "DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ2_XXS-Engram-Q3_K-00001-of-00007.gguf",
      format: "gguf",
      size: Math.round(207.57 * gib),
      shard_sizes: [
        Math.round(0.01 * gib),
        Math.round(0.42 * gib),
        Math.round(78.68 * gib),
        Math.round(35.26 * gib),
        Math.round(34.72 * gib),
        Math.round(34.23 * gib),
        Math.round(24.25 * gib),
      ],
    };
    const recXxsQ3 = recommendColabOneInferencePlan(dsXxsQ3, g4, null, {
      context_length: 8192,
    });
    expect(recXxsQ3.model_profile.quantization).toBe("IQ2_XXS");
    expect(recXxsQ3.model_profile.table_kind).toBe("engram");
    expect(recXxsQ3.model_profile.has_native_mtp).toBe(false);
    expect(recXxsQ3.speculative_mode).toBe("off");
    expect(recXxsQ3.memory.host_ple_mib).toBeGreaterThan(79500);
    expect(recXxsQ3.memory.host_ple_mib).toBeLessThan(81500);
    expect(recXxsQ3.memory.active_weight_mib).toBeGreaterThan(130000);
    expect(recXxsQ3.memory.active_weight_mib).toBeLessThan(133500);
    expect(recXxsQ3.memory.ple_fits_in_ram).toBe(true);
    expect(recXxsQ3.estimated_tps).toBe("18-35 tok/s");

    const dsXsQ2: ColabOneAdvisorModelInput = {
      name: "DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
      repo: "AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
      filename: "DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ2_XS-Engram-Q2_K-00001-of-00007.gguf",
      format: "gguf",
      size: Math.round(229.18 * gib),
      shard_sizes: [
        Math.round(0.01 * gib),
        Math.round(0.42 * gib),
        Math.round(60.08 * gib),
        Math.round(44.9 * gib),
        Math.round(44.99 * gib),
        Math.round(44.42 * gib),
        Math.round(34.36 * gib),
      ],
    };
    const recXsQ2 = recommendColabOneInferencePlan(dsXsQ2, g4, null, {
      context_length: 8192,
    });
    expect(recXsQ2.model_profile.quantization).toBe("IQ2_XS");
    expect(recXsQ2.memory.ple_fits_in_ram).toBe(true);
    expect(recXsQ2.estimated_tps).toBe("10-22 tok/s");

    const dsXsFull: ColabOneAdvisorModelInput = {
      name: "DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
      repo: "AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
      filename: "DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ2_XS-00001-of-00007.gguf",
      format: "gguf",
      size: Math.round(272.1 * gib),
      shard_sizes: [
        Math.round(0.01 * gib),
        Math.round(0.42 * gib),
        Math.round(103.0 * gib),
        Math.round(44.9 * gib),
        Math.round(44.99 * gib),
        Math.round(44.42 * gib),
        Math.round(34.36 * gib),
      ],
    };
    const recXsFull = recommendColabOneInferencePlan(dsXsFull, g4, null, {
      context_length: 8192,
    });
    expect(recXsFull.memory.ple_fits_in_ram).toBe(false);
    expect(recXsFull.estimated_tps).toBe("2-6 tok/s");

    // DeepSeek-V4-Flash-0731 (284B, no Engram) must keep host_ple_mib == 0 even at Q8_0 (302 GiB) and BF16 (568 GiB)
    for (const [quantName, sizeGib] of [
      ["Q4_K_M", 145],
      ["Q8_0", 302],
      ["BF16", 568],
    ] as const) {
      const recV4_0731 = recommendColabOneInferencePlan(
        {
          name: `DeepSeek-V4-Flash-0731-${quantName}`,
          repo: "unsloth/DeepSeek-V4-Flash-0731-GGUF",
          filename: `DeepSeek-V4-Flash-0731-${quantName}-00001-of-00008.gguf`,
          format: "gguf",
          size: Math.round(sizeGib * gib),
        },
        g4,
        null,
        { context_length: 8192 },
      );
      expect(recV4_0731.memory.host_ple_mib).toBe(0);
      expect(recV4_0731.model_profile.table_kind).toBe("");
    }

    // Ordinary English words containing "ple" (Simple/Apple) must NOT trigger is_ple_hybrid,
    // and compact IQ sub-table suffixes (IQ4_NLPLE / IQ2_XXSEngram) strip cleanly.
    const recSimple = recommendColabOneInferencePlan(
      {
        name: "Simple-Apple-Llama-70B-Q4_K_M",
        repo: "community/Simple-Apple-Llama-70B-GGUF",
        filename: "Simple-Apple-Llama-70B-Q4_K_M.gguf",
        format: "gguf",
        size: Math.round(42 * gib),
      },
      g4,
      null,
      { context_length: 8192 },
    );
    expect(recSimple.model_profile.is_ple_hybrid).toBe(false);

    const recCompactPle = recommendColabOneInferencePlan(
      {
        name: "Qwen4-35B-A3B",
        repo: "community/Qwen4-35B-A3B-GGUF",
        filename: "UD-Q8_0/Qwen4-35B-A3B-Q6_K-IQ4_NLPLE.gguf",
        format: "gguf",
        size: Math.round(32 * gib),
      },
      g4,
      null,
      { context_length: 8192 },
    );
    expect(recCompactPle.model_profile.quantization).toBe("Q6_K");

    const recCompactEngram = recommendColabOneInferencePlan(
      {
        name: "DeepSeek-V4.1-Flash",
        repo: "community/DeepSeek-V4.1-GGUF",
        filename: "DeepSeek-V4.1-IQ2_XXS-Q3_KEngram.gguf",
        format: "gguf",
        size: Math.round(207.57 * gib),
      },
      g4,
      null,
      { context_length: 8192 },
    );
    expect(recCompactEngram.memory.host_ple_mib).toBeGreaterThan(79500);
    expect(recCompactEngram.memory.host_ple_mib).toBeLessThan(81500);

    const recIq1Engram = recommendColabOneInferencePlan(
      {
        name: "DeepSeek-V4.1-Flash",
        repo: "community/DeepSeek-V4.1-GGUF",
        filename: "DeepSeek-V4.1-IQ2_XXS-Engram-IQ1_M.gguf",
        format: "gguf",
        size: Math.round(170 * gib),
      },
      g4,
      null,
      { context_length: 8192 },
    );
    expect(recIq1Engram.memory.host_ple_mib).toBeGreaterThan(42000);
    expect(recIq1Engram.memory.host_ple_mib).toBeLessThan(44000);

    // Auxiliary load guard message translates cleanly across all 6 locales (both Chinese label and legacy code)
    const cjkRe = /[\u3400-\u9fff\uf900-\ufaff]/;
    for (const auxErr of [
      "该文件（DeepSeek-V4.1-Flash-1214-DSpark.gguf）属于辅助权重（投机草稿模型），不能作为主模型单独装载，请在模型列表中移除并改选完整主模型权重",
      "该文件（DeepSeek-V4.1-Flash-1214-DSpark.gguf）属于辅助权重（drafter），不能作为主模型单独装载，请在模型列表中移除并改选完整主模型权重",
    ]) {
      for (const locale of ALL_LOCALES) {
        const translated = translateColabOneBackendText(auxErr, locale);
        expect(translated).toContain("DeepSeek-V4.1-Flash-1214-DSpark.gguf");
        if (locale === "en-US" || locale === "ko-KR") {
          expect(cjkRe.test(translated), `${locale}: ${translated}`).toBe(false);
        }
        if (locale === "en-US") {
          expect(translated).toContain("speculative drafter");
        }
      }
    }
  });

  it("computes adaptive parallel slots, unified KV pool, and llama ubatch tuning in parity with Python", () => {
    const gib = 1024 ** 3;
    const g4 = resolveColabOneGpuTarget("G4");
    const l4 = resolveColabOneGpuTarget("L4");
    const h100 = resolveColabOneGpuTarget("H100");

    // 207.57 GiB hybrid-offload DeepSeek-V4.1-Flash on G4 96G -> 6 parallel slots with symmetric Q4_0 KV and hybrid ubatch 1024
    const deepseekHybrid: ColabOneAdvisorModelInput = {
      id: "deepseek-v4-1-flash-iq2",
      name: "DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
      format: "gguf",
      context_length: 524288,
      files: [
        {
          repo: "community/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
          path: "DeepSeek-V4.1-Flash-IQ2_XXS-Engram-Q3_K-00001-of-00007.gguf",
          size: Math.round(207.57 * gib),
          role: "model",
        },
      ],
    };
    const hybridPlan = recommendColabOneInferencePlan(deepseekHybrid, g4, null, {
      context_length: 524288,
    });
    expect(hybridPlan.effective_engine).toBe("llama_cpp");
    expect(hybridPlan.full_vram).toBe(false);
    expect(hybridPlan.parallel_slots).toBe(6);
    expect(hybridPlan.recommended_parallel_slots).toBe(6);
    expect(hybridPlan.kv_cache_mode).toBe("q4_0");
    expect(hybridPlan.kv_pool_tokens).toBe(524288);
    expect(hybridPlan.tuning.llama_ubatch_size).toBe(1024);
    expect(hybridPlan.tuning.llama_parallel_slots).toBe(6);
    expect(hybridPlan.warnings).toEqual([]);

    // 1M context with auto 6 slots fits cleanly via symmetric Q4_0; 16 slots @ 1M emits overflow guardrail warning
    const hybrid1m = recommendColabOneInferencePlan(deepseekHybrid, g4, null, {
      context_length: 1048576,
    });
    expect(hybrid1m.parallel_slots).toBe(6);
    expect(hybrid1m.kv_cache_mode).toBe("q4_0");
    expect(hybrid1m.tuning.llama_ubatch_size).toBe(1024);
    expect(hybrid1m.tuning.llama_kv_per_slot_dedicated).toBe(true);
    expect(hybrid1m.warnings).toEqual([]);

    const hybrid1m16 = recommendColabOneInferencePlan(deepseekHybrid, g4, null, {
      context_length: 1048576,
      parallel_slots: 16,
    });
    expect(hybrid1m16.warnings.map((w) => w.code)).toContain("llama_parallel_kv_overflow");
    const ovWarn = hybrid1m16.warnings.find((w) => w.code === "llama_parallel_kv_overflow");
    expect(ovWarn?.action?.parallel_slots).toBeGreaterThanOrEqual(1);
    expect(ovWarn?.action?.parallel_slots).toBeLessThanOrEqual(8);
    expect(ovWarn?.secondary_action?.context_length).toBe(524288);

    // 16 slots + explicit Q8_0 keeps primary action transparent (no silent kv_cache_mode flip) and offers Q4_0 as secondary
    const hybrid1m16Q8 = recommendColabOneInferencePlan(deepseekHybrid, g4, null, {
      context_length: 1048576,
      parallel_slots: 16,
      kv_cache_mode: "q8_0",
    });
    const ovWarnQ8 = hybrid1m16Q8.warnings.find((w) => w.code === "llama_parallel_kv_overflow");
    expect(ovWarnQ8?.action?.parallel_slots).toBe(4);
    expect(ovWarnQ8?.action?.kv_cache_mode).toBeUndefined();
    expect(ovWarnQ8?.secondary_action?.kv_cache_mode).toBe("q4_0");

    // Full-VRAM DeepSeek-V4 (45G on 80G H100 @ 512K) auto slots must NOT emit false overflow warning
    const ds45g: ColabOneAdvisorModelInput = {
      id: "ds-v4-45g-full",
      name: "DeepSeek-V4-45G-IQ4",
      format: "gguf",
      context_length: 524288,
      files: [
        {
          repo: "org/ds4",
          path: "DeepSeek-V4-IQ4_XS.gguf",
          size: Math.round(45 * gib),
          role: "model",
        },
      ],
    };
    const ds45Full = recommendColabOneInferencePlan(ds45g, h100, null, {
      context_length: 524288,
    });
    expect(ds45Full.full_vram).toBe(true);
    expect(ds45Full.tuning.llama_kv_per_slot_dedicated).toBe(true);
    expect(ds45Full.warnings.map((w) => w.code)).not.toContain("llama_parallel_kv_overflow");

    // Manual override = 1 keeps hybrid ubatch=1024 and Q8_0 KV; excessive manual override clamps to llama_cpp max 32
    const hybridSingle = recommendColabOneInferencePlan(deepseekHybrid, g4, null, {
      context_length: 524288,
      parallel_slots: 1,
    });
    expect(hybridSingle.parallel_slots).toBe(1);
    expect(hybridSingle.kv_cache_mode).toBe("q8_0");
    expect(hybridSingle.tuning.llama_ubatch_size).toBe(1024);

    // Full-VRAM single-slot keeps full ubatch=2048
    const q4ForSingle = makeQwen4Gguf("Q4_K_M", 19.6, 12.1);
    const fullVramSingle = recommendColabOneInferencePlan(q4ForSingle, g4, null, {
      engine: "llama_cpp",
      context_length: 32768,
      parallel_slots: 1,
    });
    expect(fullVramSingle.parallel_slots).toBe(1);
    expect(fullVramSingle.tuning.llama_ubatch_size).toBe(2048);

    const hybridClamped = recommendColabOneInferencePlan(deepseekHybrid, g4, null, {
      context_length: 524288,
      parallel_slots: 64,
    });
    expect(hybridClamped.parallel_slots).toBe(32);
    expect(hybridClamped.engine_max_parallel_slots).toBe(32);

    // Full-VRAM Qwen4 Q4_K_M on G4 96G -> Seppia 16 slots, llama.cpp 16 slots with expanded unified KV pool, SGLang FP8 32 slots
    const q4 = makeQwen4Gguf("Q4_K_M", 19.6, 12.1);
    const g4Seppia = recommendColabOneInferencePlan(q4, g4, null, {
      context_length: 32768,
    });
    expect(g4Seppia.effective_engine).toBe("seppia");
    expect(g4Seppia.parallel_slots).toBe(16);
    expect(g4Seppia.tuning.seppia_max_batch).toBe(16);

    const g4Llama = recommendColabOneInferencePlan(q4, g4, null, {
      engine: "llama_cpp",
      context_length: 32768,
    });
    expect(g4Llama.effective_engine).toBe("llama_cpp");
    expect(g4Llama.full_vram).toBe(true);
    expect(g4Llama.parallel_slots).toBe(16);
    expect(g4Llama.kv_pool_tokens).toBeGreaterThan(32768);
    expect(g4Llama.tuning.llama_ubatch_size).toBe(512);

    const fp8 = makeQwen4Fp8(35.5);
    const g4Sglang = recommendColabOneInferencePlan(fp8, g4, null, {
      context_length: 32768,
    });
    expect(g4Sglang.effective_engine).toBe("sglang");
    expect(g4Sglang.parallel_slots).toBe(32);
    expect(g4Sglang.tuning.sglang_max_running_requests).toBe(32);

    // Strata caps engine concurrency at 1 (gateway queue handles burst)
    const q8 = makeQwen4Gguf("Q8_0", 35.6, 20.3);
    const l4Strata = recommendColabOneInferencePlan(q8, l4, null, {
      parallel_slots: 8,
    });
    expect(l4Strata.effective_engine).toBe("strata");
    expect(l4Strata.parallel_slots).toBe(1);
    expect(l4Strata.engine_max_parallel_slots).toBe(1);

    // H100 full-VRAM llama.cpp scales to 16 parallel slots with ubatch 512
    const h100Llama = recommendColabOneInferencePlan(q8, h100);
    expect(h100Llama.effective_engine).toBe("llama_cpp");
    expect(h100Llama.parallel_slots).toBe(16);
    expect(h100Llama.tuning.llama_ubatch_size).toBe(512);
  });

  it("maps q4_0 KV cache to seal4 on Seppia, exposes model_profile.has_dflash2_drafter, and converges recommended_context_length in one click", () => {
    const l4 = resolveColabOneGpuTarget("L4");
    const exl3: ColabOneAdvisorModelInput = {
      id: "qwen4-35b-a3b-exl3",
      name: "Qwen4-35B-A3B (EXL3-24GB)",
      format: "safetensors",
      context_length: 8192,
      files: [
        {
          repo: "Mia-AiLab/Qwen4-35B-A3B-EXL3-24GB",
          path: "model-00001-of-00014.safetensors",
          size: Math.round(56.66 * 1024 ** 3),
          role: "model",
        },
      ],
    };

    // A13-5: q4_0 requested on Seppia normalizes to seal4 (matching SeppiaEngine._map_kv_quant)
    const seppiaQ4Kv = recommendColabOneInferencePlan(exl3, l4, null, {
      engine: "seppia",
      kv_cache_mode: "q4_0",
      context_length: 65536,
    });
    expect(seppiaQ4Kv.effective_engine).toBe("seppia");
    expect(seppiaQ4Kv.kv_cache_mode).toBe("seal4");
    expect(seppiaQ4Kv.model_profile.has_dflash2_drafter).toBe(true);

    // Non-Qwen4 model reports has_dflash2_drafter = false and has_native_mtp = false
    const llama3 = recommendColabOneInferencePlan(
      {
        id: "llama3-8b",
        name: "Llama-3.1-8B-Instruct",
        format: "gguf",
        size: Math.round(4.9 * 1024 ** 3),
        files: [{ repo: "bartowski/Meta-Llama-3.1-8B-Instruct-GGUF", path: "Meta-Llama-3.1-8B-Instruct-Q4_K_M.gguf" }],
      },
      l4,
    );
    expect(llama3.model_profile.has_dflash2_drafter).toBe(false);
    expect(llama3.model_profile.has_native_mtp).toBe(false);

    // A13-6: Apply Recommended Context converges idempotently in 1 click across the ladder
    const initial = recommendColabOneInferencePlan(exl3, l4, null, {
      context_length: 8192,
      kv_cache_mode: "auto",
    });
    expect(initial.effective_engine).toBe("seppia");
    expect(initial.full_vram).toBe(true);
    const appliedOnce = recommendColabOneInferencePlan(exl3, l4, null, {
      context_length: initial.recommended_context_length,
      kv_cache_mode: "auto",
    });
    expect(appliedOnce.recommended_context_length).toBe(
      initial.recommended_context_length,
    );
    for (const startCtx of [16384, 32768, 131072, 262144, 1048576]) {
      const plan = recommendColabOneInferencePlan(exl3, l4, null, {
        context_length: startCtx,
        kv_cache_mode: "auto",
      });
      expect(plan.recommended_context_length).toBe(
        initial.recommended_context_length,
      );
    }

    // Also verify idempotence on UD-IQ4_XS GGUF on L4
    const iq4 = makeQwen4Gguf("UD-IQ4_XS", 18.3, 11.4);
    const iq4At8k = recommendColabOneInferencePlan(iq4, l4, null, {
      context_length: 8192,
      kv_cache_mode: "auto",
    });
    const iq4Applied = recommendColabOneInferencePlan(iq4, l4, null, {
      context_length: iq4At8k.recommended_context_length,
      kv_cache_mode: "auto",
    });
    expect(iq4Applied.recommended_context_length).toBe(
      iq4At8k.recommended_context_length,
    );
  });
});
