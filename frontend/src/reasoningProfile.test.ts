import { describe, expect, it } from "vitest";
import {
  colabOneEffortToCodexLevel,
  colabOneLegacyWireEffort,
  colabOneReasoningEffortToInt,
  describeColabOneAdaptedWire,
  isColabOneLegacyWireEffort,
  parseColabOneReasoningEffort,
  resolveColabOneReasoningProfile,
} from "./reasoningProfile";

describe("reasoningProfile", () => {
  it("parses presets, 0..100 numeric values, and custom effort identifiers", () => {
    expect(parseColabOneReasoningEffort(" AUTO ")).toBe("auto");
    expect(parseColabOneReasoningEffort("off")).toBe("none");
    expect(parseColabOneReasoningEffort("0")).toBe("none");
    expect(parseColabOneReasoningEffort(0)).toBe("none");
    expect(parseColabOneReasoningEffort("075")).toBe("75");
    expect(parseColabOneReasoningEffort(85)).toBe("85");
    expect(parseColabOneReasoningEffort("MAX")).toBe("max");
    expect(parseColabOneReasoningEffort("xhigh")).toBe("xhigh");
    expect(parseColabOneReasoningEffort("minimal")).toBe("minimal");
    expect(parseColabOneReasoningEffort("think_hard")).toBe("think_hard");

    expect(parseColabOneReasoningEffort("auto", false)).toBeNull();
    expect(parseColabOneReasoningEffort("")).toBeNull();
    expect(parseColabOneReasoningEffort("101")).toBeNull();
    expect(parseColabOneReasoningEffort(-1)).toBeNull();
    expect(parseColabOneReasoningEffort(1.5)).toBeNull();
    expect(parseColabOneReasoningEffort("bad value!")).toBeNull();
    expect(parseColabOneReasoningEffort("99abc")).toBeNull();
  });

  it("resolves adaptive profiles for DeepSeek-V4.1, DeepSeek-V3.2, DeepSeek-R1, Qwen4, GPT-OSS, and non-reasoning models", () => {
    const v41 = resolveColabOneReasoningProfile({
      id: "deepseek-v4.1-flash-uncensored",
      name: "DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
      repo: "AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
      files: [{ path: "DeepSeek-V4.1-Flash-1214-DSpark.gguf" }],
    });
    expect(v41.family).toBe("deepseek-v4.1");
    expect(v41.mode).toBe("numeric");
    expect(v41.supports_numeric).toBe(true);
    expect(v41.rejects_medium).toBe(true);
    expect(v41.presets.map((p) => p.value)).toEqual([
      "auto",
      "none",
      "low",
      "high",
      "max",
    ]);

    const v32 = resolveColabOneReasoningProfile({
      id: "deepseek-v3.2",
      name: "DeepSeek-V3.2-Exp",
      repo: "deepseek-ai/DeepSeek-V3.2-Exp",
      files: [],
    });
    expect(v32.mode).toBe("binary");
    expect(v32.presets.map((p) => p.value)).toEqual(["auto", "none", "high"]);

    const r1 = resolveColabOneReasoningProfile({
      id: "deepseek-r1",
      name: "DeepSeek-R1-0528",
      repo: "deepseek-ai/DeepSeek-R1-0528",
      files: [],
    });
    expect(r1.mode).toBe("fixed_on");

    const gptOss = resolveColabOneReasoningProfile({
      id: "gpt-oss-120b",
      name: "GPT-OSS 120B",
      repo: "openai/gpt-oss-120b",
      files: [],
    });
    expect(gptOss.mode).toBe("multi_tier");
    expect(gptOss.supports_disable).toBe(false);
    expect(gptOss.presets.map((p) => p.value)).toEqual([
      "auto",
      "low",
      "medium",
      "high",
    ]);

    const qwen4 = resolveColabOneReasoningProfile({
      id: "qwen4-35b-a3b",
      name: "Qwen4-35B-A3B",
      repo: "Qwen/Qwen4-35B-A3B",
      files: [],
    });
    expect(qwen4.mode).toBe("multi_tier");
    expect(qwen4.supports_disable).toBe(true);

    const llama3 = resolveColabOneReasoningProfile({
      id: "llama-3.3-70b",
      name: "Llama-3.3-70B-Instruct",
      repo: "meta-llama/Llama-3.3-70B-Instruct",
      files: [],
    });
    expect(llama3.mode).toBe("none_native");
  });

  it("describes adaptive wire mapping previews accurately", () => {
    const v41 = resolveColabOneReasoningProfile({
      id: "deepseek-v4.1-flash",
      name: "DeepSeek-V4.1-Flash",
      repo: "deepseek-ai/DeepSeek-V4.1-Flash",
      files: [],
    });
    expect(describeColabOneAdaptedWire("85", v41)).toEqual({
      kind: "numeric_exact",
      wireExpr: "reasoning_effort = 85",
      mappedValue: "85",
    });
    expect(describeColabOneAdaptedWire("medium", v41)).toEqual({
      kind: "numeric_mapped",
      wireExpr: "reasoning_effort = 62",
      mappedValue: "62",
    });
    expect(describeColabOneAdaptedWire("none", v41)).toEqual({
      kind: "off",
      wireExpr: "enable_thinking = false",
      mappedValue: "none",
    });

    const v32 = resolveColabOneReasoningProfile({
      id: "deepseek-v3.2",
      name: "DeepSeek-V3.2",
      repo: "deepseek-ai/DeepSeek-V3.2",
      files: [],
    });
    expect(describeColabOneAdaptedWire("high", v32)).toEqual({
      kind: "binary_on",
      wireExpr: "enable_thinking = true",
      mappedValue: "true",
    });

    const gptOss = resolveColabOneReasoningProfile({
      id: "gpt-oss-20b",
      name: "GPT-OSS-20B",
      repo: "openai/gpt-oss-20b",
      files: [],
    });
    expect(describeColabOneAdaptedWire("none", gptOss)).toEqual({
      kind: "tier_mapped",
      wireExpr: 'reasoning_effort = "low"',
      mappedValue: "low",
    });
  });

  it("maps extended/numeric efforts cleanly for legacy remotes and Codex", () => {
    expect(colabOneReasoningEffortToInt("85")).toBe(85);
    expect(colabOneReasoningEffortToInt("high")).toBeNull();
    expect(isColabOneLegacyWireEffort("high")).toBe(true);
    expect(isColabOneLegacyWireEffort("max")).toBe(false);
    expect(isColabOneLegacyWireEffort("85")).toBe(false);
    expect(colabOneLegacyWireEffort("max")).toBe("high");
    expect(colabOneLegacyWireEffort("25")).toBe("low");
    expect(colabOneLegacyWireEffort("55")).toBe("medium");
    expect(colabOneLegacyWireEffort("85")).toBe("high");
    expect(colabOneEffortToCodexLevel("max")).toBe("xhigh");
    expect(colabOneEffortToCodexLevel("95")).toBe("xhigh");
    expect(colabOneEffortToCodexLevel("62")).toBe("medium");
    expect(colabOneEffortToCodexLevel("25")).toBe("low");

    // Profile-aware Codex snapping guarantees default_reasoning_level is in supported_efforts.
    const v41 = resolveColabOneReasoningProfile({
      id: "deepseek-v4-1-flash",
      name: "DeepSeek-V4-1",
    });
    expect(v41.family).toBe("deepseek-v4.1");
    expect(colabOneEffortToCodexLevel("62", "medium", v41)).toBe("high");
    expect(colabOneEffortToCodexLevel("medium", "medium", v41)).toBe("high");

    const gptOss = resolveColabOneReasoningProfile({
      id: "gpt_oss_120b",
      name: "gpt_oss_120b",
    });
    expect(gptOss.family).toBe("gpt-oss");
    expect(colabOneEffortToCodexLevel("none", "medium", gptOss)).toBe("low");

    const qwen3 = resolveColabOneReasoningProfile({
      id: "qwen3_30b_a3b",
    });
    expect(qwen3.mode).toBe("binary");
    expect(colabOneEffortToCodexLevel("medium", "medium", qwen3)).toBe("high");

    // Stale remoteProfile must NOT leak when model is unloaded/stopped or model_id mismatches.
    expect(resolveColabOneReasoningProfile(undefined, v41).family).toBe("generic");
    expect(
      resolveColabOneReasoningProfile(
        { id: "qwen3_30b_a3b", name: "Qwen3-30B" },
        v41,
      ).mode,
    ).toBe("binary");
  });
});
