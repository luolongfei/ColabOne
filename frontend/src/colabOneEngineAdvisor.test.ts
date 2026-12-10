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
    const q8 = makeQwen4Gguf("Q8_0", 21.6, 12.1);
    const iq4 = makeQwen4Gguf("UD-IQ4_XS", 12.8, 6.9);
    const fp8 = makeQwen4Fp8(35.5);

    const l4 = resolveColabOneGpuTarget("L4");
    const g4 = resolveColabOneGpuTarget("G4");
    const h100 = resolveColabOneGpuTarget("H100");
    const t4 = resolveColabOneGpuTarget("T4");

    // L4 + Qwen4 Q8_0 -> Seppia + DFlash2 + hot-expert pool (precision-first)
    const l4Q8 = recommendColabOneInferencePlan(q8, l4);
    expect(l4Q8.effective_engine).toBe("seppia");
    expect(l4Q8.speculative_mode).toBe("dflash2");
    expect(l4Q8.drafter_id).toBe("qwen4-35b-a3b-dflash2");
    expect(l4Q8.full_vram).toBe(false);
    expect(l4Q8.fallback_engines).toEqual(["llama_cpp"]);

    // L4 + Qwen4 UD-IQ4_XS -> Seppia + DFlash2 + full VRAM ultra speed
    const l4Iq4 = recommendColabOneInferencePlan(iq4, l4);
    expect(l4Iq4.effective_engine).toBe("seppia");
    expect(l4Iq4.full_vram).toBe(true);
    expect(l4Iq4.speed_tier).toBe("ultra");
    expect(l4Iq4.estimated_tps).toContain("180-280");
    expect(l4Iq4.recommended_context_length).toBe(131072);

    // G4 + Qwen4 Q8_0 -> Seppia + DFlash2 + BF16 KV + full VRAM
    const g4Q8 = recommendColabOneInferencePlan(q8, g4);
    expect(g4Q8.effective_engine).toBe("seppia");
    expect(g4Q8.kv_cache_mode).toBe("bf16");
    expect(g4Q8.full_vram).toBe(true);
    expect(g4Q8.estimated_tps).toContain("450-850");

    // H100 / T4 + Qwen4 Q8_0 -> llama.cpp + native MTP (+ MoE LRU cache on T4)
    const h100Q8 = recommendColabOneInferencePlan(q8, h100);
    expect(h100Q8.effective_engine).toBe("llama_cpp");
    expect(h100Q8.speculative_mode).toBe("mtp");

    const t4Q8 = recommendColabOneInferencePlan(q8, t4);
    expect(t4Q8.effective_engine).toBe("llama_cpp");
    expect(t4Q8.speculative_mode).toBe("mtp");
    expect(t4Q8.moe_cache_mib).toBe(1536);

    // H100 & G4 + Qwen4 FP8 Safetensors -> SGLang + DFlash2
    const h100Fp8 = recommendColabOneInferencePlan(fp8, h100);
    expect(h100Fp8.effective_engine).toBe("sglang");
    expect(h100Fp8.speculative_mode).toBe("dflash2");

    const g4Fp8 = recommendColabOneInferencePlan(fp8, g4);
    expect(g4Fp8.effective_engine).toBe("sglang");
    expect(g4Fp8.fallback_engines).toEqual(["seppia"]);

    // L4 + Qwen4 FP8 Safetensors -> SGLang overflows 24G VRAM -> Seppia hot-expert pool
    const l4Fp8 = recommendColabOneInferencePlan(fp8, l4);
    expect(l4Fp8.effective_engine).toBe("seppia");
    expect(l4Fp8.speculative_mode).toBe("dflash2");

    // Incompatible override rejected cleanly
    const rejected = recommendColabOneInferencePlan(q8, l4, null, {
      engine: "sglang",
    });
    expect(rejected.effective_engine).toBe("seppia");
    expect(rejected.override_rejected_reason).toContain("Safetensors");

    // Compatible override honored + dynamic per-GPU peak tuning
    const forcedLlama = recommendColabOneInferencePlan(q8, l4, null, {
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
    expect(h100Q8.tuning.llama_ubatch_size).toBe(2048);
    expect(h100Q8.tuning.llama_mtp_draft_n).toBe(4);
    expect(h100Q8.peak_tip.length).toBeGreaterThan(0);
    expect(l4Q8.peak_tip.length).toBeGreaterThan(0);
    expect(t4Q8.peak_tip.length).toBeGreaterThan(0);
  });

  it("describes Safetensors quantization tags and translates multi-engine backend messages across all 6 locales", () => {
    expect(describeColabOneQuantization("FP8").code).toBe("FP8");
    expect(describeColabOneQuantization("NVFP4").code).toBe("NVFP4");
    expect(
      describeColabOneQuantization("", "model-00001-of-00002.safetensors").code,
    ).toBe("SAFETENSORS");

    const cjkRe = /[\u3400-\u9fff\uf900-\ufaff]/;
    expect(normalizeColabOneComputeCap("sm_121")).toBe("12.1");
    expect(normalizeColabOneComputeCap("250.00")).toBe("");
    const samples = [
      "35B-A3B MoE + 20B PLE / Q8_0 / Seppia DFlash2 热专家缓存",
      "35B-A3B MoE + 20B PLE / UD-IQ4_XS / 24G 全显存 + SealKV 1M 上下文",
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

    const rec256 = recommendColabOneInferencePlan(q8, l4, null, { context_length: 262144 });
    expect(rec256.kv_cache_mode).toBe("seal4");
    expect(rec256.memory.elastic_kv).toBe(true);
    expect(rec256.memory.supports_ultra_long_ctx).toBe(true);
    expect(rec256.memory.host_ple_mib).toBeGreaterThan(11500);
    expect(rec256.memory.kv_delta_from_8k_mib).toBeGreaterThan(1200);
    expect(rec256.memory.kv_delta_from_8k_mib).toBeLessThan(1700);

    const rec512 = recommendColabOneInferencePlan(q8, l4, null, { context_length: 524288 });
    expect(rec512.kv_cache_mode).toBe("seal2");
    expect(rec512.memory.kv_delta_from_8k_mib).toBeGreaterThan(1400);
    expect(rec512.memory.kv_delta_from_8k_mib).toBeLessThan(1900);

    const rec1m = recommendColabOneInferencePlan(q8, l4, null, { context_length: 1048576 });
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
});
