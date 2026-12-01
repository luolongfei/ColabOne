import { describe, expect, it } from "vitest";
import {
  COLABONE_BRAND_ICONS,
  resolveColabOneCuPlanBrand,
  resolveColabOneEngineBrand,
  resolveColabOneGpuBrand,
  resolveColabOneModelFamilyBrand,
  resolveColabOneOsBrand,
  resolveColabOneProvenanceBrand,
  resolveColabOneSmtpPresetBrand,
  scopeColabOneBrandSvgIds,
  type ColabOneBrandIconName,
} from "./colabOneBrandIcons";

describe("colabOneBrandIcons", () => {
  it("registers valid viewBox and non-empty SVG markup for every official brand icon", () => {
    const entries = Object.entries(COLABONE_BRAND_ICONS) as [
      ColabOneBrandIconName,
      (typeof COLABONE_BRAND_ICONS)[ColabOneBrandIconName],
    ][];
    expect(entries.length).toBeGreaterThanOrEqual(40);
    for (const [name, def] of entries) {
      expect(def.viewBox, `${name} viewBox`).toMatch(
        /^-?\d+(?:\.\d+)?\s+-?\d+(?:\.\d+)?\s+\d+(?:\.\d+)?\s+\d+(?:\.\d+)?$/,
      );
      expect(def.body.trim().length, `${name} body`).toBeGreaterThan(20);
      expect(def.body, `${name} must not contain script tags`).not.toMatch(
        /<script/i,
      );
      expect(def.body, `${name} must not embed <title>`).not.toMatch(/<title/i);
      const hasRawId = /\bid="/.test(def.body);
      expect(Boolean(def.hasIds), `${name} hasIds flag`).toBe(hasRawId);
    }
  });

  it("scopes SVG gradient and clipPath IDs uniquely per instance", () => {
    const sample = COLABONE_BRAND_ICONS.telegram.body;
    const scopedA = scopeColabOneBrandSvgIds(sample, "v-0-1");
    const scopedB = scopeColabOneBrandSvgIds(sample, "v-0-2");
    expect(scopedA).not.toBe(sample);
    expect(scopedA).not.toBe(scopedB);
    const idA = scopedA.match(/\bid="([^"]+)"/)?.[1];
    const idB = scopedB.match(/\bid="([^"]+)"/)?.[1];
    expect(idA).toBeTruthy();
    expect(idB).toBeTruthy();
    expect(idA).not.toBe(idB);
    expect(scopedA).toContain(`url(#${idA})`);
    expect(scopedB).toContain(`url(#${idB})`);
  });

  it("resolves AI provider, generation, TTS, and VSR engines to official brand icons", () => {
    expect(resolveColabOneEngineBrand("api_openai")).toBe("openai");
    expect(resolveColabOneEngineBrand("GPT-Image API")).toBe("openai");
    expect(resolveColabOneEngineBrand("OpenAI修手")).toBe("openai");
    expect(resolveColabOneEngineBrand("api_volcengine")).toBe("volcengine");
    expect(resolveColabOneEngineBrand("Seedream API")).toBe("volcengine");
    expect(resolveColabOneEngineBrand("火山修手")).toBe("volcengine");
    expect(resolveColabOneEngineBrand("colab_qwen21")).toBe("qwen");
    expect(resolveColabOneEngineBrand("qwen_edit_2511")).toBe("qwen");
    expect(resolveColabOneEngineBrand("qwen3_tts")).toBe("qwen");
    expect(resolveColabOneEngineBrand("colab_flux2")).toBe("flux");
    expect(resolveColabOneEngineBrand("colab_flux_fill")).toBe("flux");
    expect(resolveColabOneEngineBrand("minimax_h3")).toBe("minimax");
    expect(resolveColabOneEngineBrand("longcat_avatar_native")).toBe("longcat");
    expect(resolveColabOneEngineBrand("seedvr2_7b")).toBe("bytedance");
    expect(resolveColabOneEngineBrand("fish_drama3")).toBe("fishaudio");
    expect(resolveColabOneEngineBrand("fish_s2_pro")).toBe("fishaudio");
    expect(resolveColabOneEngineBrand("indextts2")).toBe("bilibili-index");
    expect(resolveColabOneEngineBrand("ming_3_tts")).toBe("antgroup");
    expect(resolveColabOneEngineBrand("rmbg3")).toBe("briaai");
    expect(resolveColabOneEngineBrand("codex")).toBe("codex");
    expect(resolveColabOneEngineBrand("unknown_custom_engine")).toBeNull();
    expect(resolveColabOneEngineBrand("metadata_processor")).toBeNull();
    expect(resolveColabOneEngineBrand("parameter_tuner")).toBeNull();
    expect(resolveColabOneEngineBrand("selfish_sampler")).toBeNull();
    expect(resolveColabOneEngineBrand("volcano_preset")).toBeNull();
  });

  it("resolves Hub model families and org repositories to official brand icons", () => {
    expect(resolveColabOneModelFamilyBrand("qwen")).toBe("qwen");
    expect(resolveColabOneModelFamilyBrand("qwen-image")).toBe("qwen");
    expect(resolveColabOneModelFamilyBrand("unsloth/Qwen3-32B-GGUF")).toBe("qwen");
    expect(
      resolveColabOneModelFamilyBrand("bartowski/Qwen2.5-14B-Instruct-GGUF"),
    ).toBe("qwen");
    expect(resolveColabOneModelFamilyBrand("deepseek")).toBe("deepseek");
    expect(
      resolveColabOneModelFamilyBrand(
        "bartowski/DeepSeek-R1-Distill-Qwen-14B-GGUF",
      ),
    ).toBe("deepseek");
    expect(
      resolveColabOneModelFamilyBrand("DeepSeek-R1-Distill-Llama-8B"),
    ).toBe("deepseek");
    expect(resolveColabOneModelFamilyBrand("glm")).toBe("zhipu");
    expect(resolveColabOneModelFamilyBrand("gemma")).toBe("gemma");
    expect(resolveColabOneModelFamilyBrand("llama")).toBe("meta");
    expect(resolveColabOneModelFamilyBrand("mistral")).toBe("mistral");
    expect(resolveColabOneModelFamilyBrand("minimax")).toBe("minimax");
    expect(resolveColabOneModelFamilyBrand("flux")).toBe("flux");
    expect(resolveColabOneModelFamilyBrand("sd")).toBe("stability");
    expect(
      resolveColabOneModelFamilyBrand("RunDiffusion/Juggernaut-XL-SDXL"),
    ).toBe("stability");
    expect(resolveColabOneModelFamilyBrand("stabilityai/sd3.5-large")).toBe(
      "stability",
    );
    expect(resolveColabOneModelFamilyBrand("wan")).toBe("alibaba");
    expect(resolveColabOneModelFamilyBrand("Kijai/WanVideo_comfy")).toBe(
      "alibaba",
    );
    expect(resolveColabOneModelFamilyBrand("Wan-AI/Wan2.2-TI2V-5B")).toBe(
      "alibaba",
    );
    expect(resolveColabOneModelFamilyBrand("ltx")).toBe("lightricks");
    expect(resolveColabOneModelFamilyBrand("hunyuan")).toBe("hunyuan");
    expect(resolveColabOneModelFamilyBrand("seedvr2")).toBe("bytedance");
    expect(resolveColabOneModelFamilyBrand("unrecognized")).toBeNull();
    expect(resolveColabOneModelFamilyBrand("taiwan-llm")).toBeNull();
    expect(resolveColabOneModelFamilyBrand("want-custom-model")).toBeNull();
    expect(resolveColabOneModelFamilyBrand("org/ssd-benchmark")).toBeNull();
    expect(resolveColabOneModelFamilyBrand("org/usd-scene")).toBeNull();
  });

  it("resolves provenance badges across gpu, engine, tts, vsr, and model kinds", () => {
    expect(
      resolveColabOneProvenanceBrand({ kind: "gpu", value: "NVIDIA L4" }),
    ).toBe("nvidia");
    expect(
      resolveColabOneProvenanceBrand({
        kind: "engine",
        value: "FLUX.2-dev",
      }),
    ).toBe("flux");
    expect(
      resolveColabOneProvenanceBrand({
        kind: "tts",
        value: "Fish Speech S2-Pro",
      }),
    ).toBe("fishaudio");
    expect(
      resolveColabOneProvenanceBrand({
        kind: "vsr",
        value: "SeedVR2 7B Sharp",
      }),
    ).toBe("bytedance");
    expect(
      resolveColabOneProvenanceBrand({ kind: "resolution", value: "1080p" }),
    ).toBeNull();
  });

  it("resolves NVIDIA GPUs, SMTP presets, OS platforms, and CU plan brands", () => {
    expect(resolveColabOneGpuBrand("NVIDIA L4")).toBe("nvidia");
    expect(resolveColabOneGpuBrand("Tesla T4")).toBe("nvidia");
    expect(resolveColabOneGpuBrand("A100")).toBe("nvidia");
    expect(resolveColabOneGpuBrand("RTX PRO 6000")).toBe("nvidia");
    expect(resolveColabOneGpuBrand("Blackwell Server Edition")).toBe("nvidia");
    expect(resolveColabOneGpuBrand("CPU")).toBeNull();

    expect(resolveColabOneSmtpPresetBrand("qq")).toBe("qq");
    expect(resolveColabOneSmtpPresetBrand("gmail")).toBe("gmail");
    expect(resolveColabOneSmtpPresetBrand("outlook")).toBe("outlook");
    expect(resolveColabOneSmtpPresetBrand("icloud")).toBe("icloud");
    expect(resolveColabOneSmtpPresetBrand("163")).toBeNull();

    expect(resolveColabOneOsBrand("windows")).toBe("windows");
    expect(resolveColabOneOsBrand("darwin")).toBe("apple");
    expect(resolveColabOneOsBrand("macOS")).toBe("apple");
    expect(resolveColabOneOsBrand("linux")).toBe("linux");

    expect(resolveColabOneCuPlanBrand("ultra_20x")).toBe("google");
    expect(resolveColabOneCuPlanBrand("ai_pro")).toBe("google");
    expect(resolveColabOneCuPlanBrand("colab_pro_plus")).toBe("google-colab");
    expect(resolveColabOneCuPlanBrand("custom")).toBeNull();
  });
});
