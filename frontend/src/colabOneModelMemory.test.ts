import { afterEach, describe, expect, it } from "vitest";
import { setColabOneLocale } from "./i18n";
import {
  areColabOneDeployOptionsEqual,
  buildColabOneDeploySpecChips,
  collectColabOneMyModelRepos,
  extractColabOneModelRepo,
  findColabOneRememberedRepoConfig,
  formatColabOneDeployContextLabel,
  formatColabOneDeploySummaryLine,
  formatColabOneLastDeployGpuLabel,
  formatColabOneRepoUpdatedDate,
  inferColabOneParamsBadge,
  isValidColabOneRepoSlug,
  resolveColabOneLastDeployedModel,
  resolveColabOneModelDeployOptions,
  resolveColabOneRepoCommunityMeta,
  sortColabOneMyModels,
  sortColabOneMyRepos,
} from "./colabOneModelMemory";
import { filterCommonModels } from "./modelLibrary";
import { createColabOneSnapshot, type ColabOneHubRepoMeta, type CommonRepo, type ModelSpec } from "./types";

const makeModel = (overrides: Partial<ModelSpec> = {}): ModelSpec => ({
  id: "qwen4-35b-q8",
  kind: "chat",
  name: "Qwen4-35B-A3B-Uncensored-GGUF",
  description: "Q8_0 · Qwen4-35B-A3B-Uncensored-Q8_0-00001-of-00002.gguf",
  repo: "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
  common: true,
  custom: true,
  downloaded: false,
  loaded: false,
  size: 59_000_000_000,
  min_vram_mib: 0,
  files: [
    {
      repo: "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
      path: "Q8_0/Qwen4-35B-A3B-Uncensored-Q8_0-00001-of-00002.gguf",
    },
  ],
  ...overrides,
});

afterEach(() => {
  setColabOneLocale("zh-CN", { persist: false, syncNative: false });
});

describe("ColabOne model deploy memory helpers", () => {
  it("resolves model deploy options with strict priority: draft > active > saved > model defaults", () => {
    const model = makeModel({
      context_length: 32768,
      temperature: 1.0,
      saved_options: {
        context_length: 65536,
        temperature: 0.6,
        engine: "seppia",
        speculative_mode: "dflash2",
        kv_cache_mode: "seal4",
        parallel_slots: 4,
      },
    });

    // 1. Saved options override model spec defaults.
    expect(resolveColabOneModelDeployOptions(model)).toEqual({
      context_length: 65536,
      temperature: 0.6,
      engine: "seppia",
      speculative_mode: "dflash2",
      kv_cache_mode: "seal4",
      parallel_slots: 4,
    });

    // 2. Active live options override saved options.
    expect(
      resolveColabOneModelDeployOptions(model, {
        context_length: 131072,
        temperature: 0.3,
        engine: "strata",
      }),
    ).toEqual({
      context_length: 131072,
      temperature: 0.3,
      engine: "strata",
      speculative_mode: "dflash2",
      kv_cache_mode: "seal4",
      parallel_slots: 4,
    });

    // 3. In-memory draft overrides both active and saved options.
    expect(
      resolveColabOneModelDeployOptions(
        model,
        { context_length: 131072, temperature: 0.3 },
        { context_length: 1048576, parallel_slots: 8 },
      ),
    ).toEqual({
      context_length: 1048576,
      temperature: 0.3,
      engine: "seppia",
      speculative_mode: "dflash2",
      kv_cache_mode: "seal4",
      parallel_slots: 8,
    });
  });

  it("compares deploy options accurately across all 6 fields", () => {
    const base = {
      context_length: 65536,
      temperature: 0.6,
      engine: "seppia" as const,
      speculative_mode: "auto" as const,
      kv_cache_mode: "seal4" as const,
      parallel_slots: 4,
    };
    expect(areColabOneDeployOptionsEqual(base, { ...base, temperature: 0.600001 })).toBe(true);
    expect(areColabOneDeployOptionsEqual(base, { ...base, parallel_slots: 2 })).toBe(false);
    expect(areColabOneDeployOptionsEqual(base, { ...base, engine: "llama_cpp" })).toBe(false);
  });

  it("resolves last deployed model safely and ignores missing or auxiliary files", () => {
    const snap = createColabOneSnapshot();
    const valid = makeModel();
    const aux = makeModel({
      id: "mmproj-only",
      name: "mmproj-BF16.gguf",
      files: [{ repo: "org/repo", path: "mmproj-BF16.gguf" }],
    });
    snap.models = [valid, aux];

    expect(resolveColabOneLastDeployedModel(snap)).toBeNull();

    snap.last_model_deploy = {
      model_id: "missing-id",
      context_length: 65536,
      temperature: 0.6,
      engine: "seppia",
      speculative_mode: "auto",
      kv_cache_mode: "seal4",
      parallel_slots: 4,
    };
    expect(resolveColabOneLastDeployedModel(snap)).toBeNull();

    snap.last_model_deploy = {
      model_id: aux.id,
      context_length: 8192,
      temperature: 0.7,
      engine: "auto",
      speculative_mode: "auto",
      kv_cache_mode: "auto",
      parallel_slots: 0,
    };
    expect(resolveColabOneLastDeployedModel(snap)).toBeNull();

    snap.last_model_deploy = {
      model_id: valid.id,
      model_name: valid.name,
      repo: valid.repo,
      filename: valid.files[0].path,
      context_length: 65536,
      temperature: 0.6,
      engine: "seppia",
      speculative_mode: "dflash2",
      kv_cache_mode: "seal4",
      parallel_slots: 4,
      gpu: "G4",
      deployed_at: 1_700_000_000,
    };
    const resolved = resolveColabOneLastDeployedModel(snap);
    expect(resolved?.model.id).toBe(valid.id);
    expect(resolved?.options).toEqual({
      context_length: 65536,
      temperature: 0.6,
      engine: "seppia",
      speculative_mode: "dflash2",
      kv_cache_mode: "seal4",
      parallel_slots: 4,
    });
  });

  it("formats deploy spec chips, context labels, GPU labels, and summaries across locales", () => {
    expect(formatColabOneDeployContextLabel(8192)).toBe("8K");
    expect(formatColabOneDeployContextLabel(1048576)).toBe("1M");

    const customChips = buildColabOneDeploySpecChips({
      context_length: 65536,
      temperature: 0.6,
      engine: "seppia",
      speculative_mode: "dflash2",
      kv_cache_mode: "seal4",
      parallel_slots: 4,
    });
    expect(customChips.map((c) => c.label)).toEqual([
      "64K · 温度 0.6",
      "Seppia",
      "DFlash2",
      "KV SealKV 4-bit",
      "4 并发",
    ]);

    const defaultChips = buildColabOneDeploySpecChips({
      context_length: 8192,
      temperature: 0.7,
      engine: "auto",
      speculative_mode: "auto",
      kv_cache_mode: "auto",
      parallel_slots: 0,
    });
    expect(defaultChips.map((c) => c.label)).toEqual([
      "8K · 温度 0.7",
      "自动引擎",
    ]);

    expect(
      formatColabOneDeploySummaryLine({
        context_length: 1048576,
        temperature: 0.5,
        engine: "llama_cpp",
        speculative_mode: "off",
        kv_cache_mode: "q8_0",
        parallel_slots: 0,
      }),
    ).toBe("1M · 温度 0.5 · llama.cpp · 关闭投机解码 · KV Q8_0");

    setColabOneLocale("en-US", { persist: false, syncNative: false });
    expect(
      formatColabOneDeploySummaryLine({
        context_length: 65536,
        temperature: 0.6,
        engine: "auto",
        speculative_mode: "off",
        kv_cache_mode: "seal4",
        parallel_slots: 4,
      }),
    ).toBe("64K · Temp 0.6 · Auto Engine · Speculative Off · KV SealKV 4-bit · 4 parallel");

    expect(
      formatColabOneLastDeployGpuLabel({
        model_id: "m1",
        context_length: 8192,
        temperature: 0.7,
        engine: "auto",
        speculative_mode: "auto",
        kv_cache_mode: "auto",
        parallel_slots: 0,
        gpu: "G4",
        gpu_vram_mib: 98304,
      }),
    ).toBe("G4");
    expect(
      formatColabOneLastDeployGpuLabel({
        model_id: "m1",
        context_length: 8192,
        temperature: 0.7,
        engine: "auto",
        speculative_mode: "auto",
        kv_cache_mode: "auto",
        parallel_slots: 0,
        gpu: "A100",
        gpu_vram_mib: 81920,
      }),
    ).toBe("A100 80G");
  });

  it("recalls remembered repo filename and options when reopening saved community repos", () => {
    const snap = createColabOneSnapshot();
    const model = makeModel();
    snap.models = [model];
    snap.last_model_deploy = {
      model_id: model.id,
      repo: "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
      filename: "Q8_0/Qwen4-35B-A3B-Uncensored-Q8_0-00001-of-00002.gguf",
      context_length: 65536,
      temperature: 0.4,
      engine: "seppia",
      speculative_mode: "dflash2",
      kv_cache_mode: "seal4",
      parallel_slots: 4,
    };

    const remembered = findColabOneRememberedRepoConfig(
      snap,
      "NOKEEPAI/qwen4-35b-a3b-unbound-gguf",
    );
    expect(remembered).toEqual({
      filename: "Q8_0/Qwen4-35B-A3B-Uncensored-Q8_0-00001-of-00002.gguf",
      options: {
        context_length: 65536,
        temperature: 0.4,
        engine: "seppia",
        speculative_mode: "dflash2",
        kv_cache_mode: "seal4",
        parallel_slots: 4,
      },
    });
  });

  it("prioritizes the last deployed model at the top of My Models when nothing is loaded", () => {
    const first = makeModel({ id: "deepseek-v4", name: "DeepSeek-V4.1-Flash" });
    const lastUsed = makeModel({ id: "qwen4-35b", name: "Qwen4-35B-A3B" });
    const loaded = makeModel({ id: "gemma4-31b", name: "Gemma-4-31B", loaded: true, downloaded: true });

    const stoppedOrder = filterCommonModels(
      [first, lastUsed],
      "",
      { state: "starting" },
      lastUsed.id,
    );
    expect(stoppedOrder.map((m) => m.id)).toEqual([lastUsed.id, first.id]);

    const readyOrder = filterCommonModels(
      [first, lastUsed, loaded],
      "",
      { state: "ready", loaded_model: loaded.id },
      lastUsed.id,
    );
    expect(readyOrder.map((m) => m.id)).toEqual([loaded.id, lastUsed.id, first.id]);
  });

  it("resolves community repo metadata with live > snapshot > fallback priority and formats dates/params", () => {
    expect(inferColabOneParamsBadge("nokeepai/Qwen4-35B-A3B-Unbound-GGUF")).toBe("35B-A3B");
    expect(formatColabOneRepoUpdatedDate("2026-12-18T08:30:00.000Z")).toBe("2026-12-18");
    expect(extractColabOneModelRepo(makeModel())).toBe("nokeepai/Qwen4-35B-A3B-Unbound-GGUF");

    const snapMeta: Record<string, ColabOneHubRepoMeta> = {
      "nokeepai/qwen4-35b-a3b-unbound-gguf": {
        repo: "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
        downloads: 1000,
        likes: 50,
        updated: "2026-12-01T00:00:00Z",
        license: "apache-2.0",
        fetched_at: 100,
      },
    };
    const liveMeta: Record<string, ColabOneHubRepoMeta> = {
      "nokeepai/qwen4-35b-a3b-unbound-gguf": {
        repo: "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
        downloads: 25000,
        likes: 420,
        updated: "2026-12-18T12:00:00Z",
        gated: true,
        params: "35B-A3B",
        license: "mit",
        fetched_at: 200,
      },
    };

    const resolved = resolveColabOneRepoCommunityMeta(
      "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
      snapMeta,
      liveMeta,
    );
    expect(resolved?.hasStats).toBe(true);
    expect(resolved?.downloads).toBe(25000);
    expect(resolved?.likes).toBe(420);
    expect(resolved?.updatedDate).toBe("2026-12-18");
    expect(resolved?.gated).toBe(true);
    expect(resolved?.license).toBe("mit");

    // Seeded repo with zero fallback counts reports hasStats=false until live meta arrives.
    const unseeded = resolveColabOneRepoCommunityMeta(
      "unsloth/DeepSeek-V4.1-Flash-1214-GGUF",
      {},
      {},
      { repo: "unsloth/DeepSeek-V4.1-Flash-1214-GGUF", downloads: 0, likes: 0 },
    );
    expect(unseeded?.hasStats).toBe(false);
    expect(unseeded?.downloads).toBe(0);
  });

  it("collects unique repos and sorts My Models / My Repos by downloads, likes, or updated", () => {
    const mA = makeModel({ id: "m-a", repo: "org/Model-A-7B", files: [{ repo: "org/Model-A-7B", path: "a.gguf" }] });
    const mB = makeModel({ id: "m-b", repo: "org/Model-B-35B", files: [{ repo: "org/Model-B-35B", path: "b.gguf" }] });
    const mLoaded = makeModel({
      id: "m-loaded",
      repo: "org/Model-C-14B",
      loaded: true,
      downloaded: true,
      files: [{ repo: "org/Model-C-14B", path: "c.gguf" }],
    });

    const repos: CommonRepo[] = [
      { repo: "org/Model-A-7B", name: "Model-A" },
      { repo: "org/Model-B-35B", name: "Model-B" },
    ];
    expect(collectColabOneMyModelRepos([mA, mB], repos)).toEqual([
      "org/Model-A-7B",
      "org/Model-B-35B",
    ]);

    const metaMap: Record<string, ColabOneHubRepoMeta> = {
      "org/model-a-7b": { repo: "org/Model-A-7B", downloads: 50000, likes: 120, updated: "2026-11-01T00:00:00Z", fetched_at: 10 },
      "org/model-b-35b": { repo: "org/Model-B-35B", downloads: 12000, likes: 900, updated: "2026-12-20T00:00:00Z", fetched_at: 10 },
      "org/model-c-14b": { repo: "org/Model-C-14B", downloads: 100, likes: 5, updated: "2026-01-01T00:00:00Z", fetched_at: 10 },
    };
    const getMeta = (repo: string) =>
      resolveColabOneRepoCommunityMeta(repo, metaMap, null);

    // Active loaded model stays pinned #1 even when sorting by downloads or likes.
    expect(
      sortColabOneMyModels([mA, mB, mLoaded], { state: "ready", loaded_model: mLoaded.id }, "downloads", getMeta).map((m) => m.id),
    ).toEqual(["m-loaded", "m-a", "m-b"]);
    expect(
      sortColabOneMyModels([mA, mB, mLoaded], { state: "ready", loaded_model: mLoaded.id }, "likes", getMeta).map((m) => m.id),
    ).toEqual(["m-loaded", "m-b", "m-a"]);
    expect(
      sortColabOneMyModels([mA, mB], { state: "stopped" }, "updated", getMeta).map((m) => m.id),
    ).toEqual(["m-b", "m-a"]);

    expect(
      sortColabOneMyRepos(repos, "likes", (r) => getMeta(r)).map((r) => r.repo),
    ).toEqual(["org/Model-B-35B", "org/Model-A-7B"]);
    expect(
      sortColabOneMyRepos(repos, "downloads", (r) => getMeta(r)).map((r) => r.repo),
    ).toEqual(["org/Model-A-7B", "org/Model-B-35B"]);
  });

  it("rejects dot-segment repo slugs and tracks lastDeployedModel repo fallback", () => {
    expect(isValidColabOneRepoSlug("unsloth/Qwen4-GGUF")).toBe(true);
    expect(isValidColabOneRepoSlug("../etc")).toBe(false);
    expect(isValidColabOneRepoSlug("org/..")).toBe(false);
    expect(isValidColabOneRepoSlug("./model")).toBe(false);
    expect(isValidColabOneRepoSlug("org/.")).toBe(false);
    expect(
      resolveColabOneRepoCommunityMeta("../etc", {}, {}),
    ).toBeNull();

    const unpinnedLast = makeModel({
      id: "unpinned-last",
      common: false,
      repo: "owner/Unpinned-Last-Model",
      files: [{ repo: "owner/Unpinned-Last-Model", path: "m.gguf" }],
    });
    expect(
      collectColabOneMyModelRepos(
        [],
        [],
        {
          model_id: unpinnedLast.id,
          context_length: 8192,
          temperature: 0.7,
          engine: "auto",
          speculative_mode: "auto",
          kv_cache_mode: "auto",
          parallel_slots: 0,
        },
        unpinnedLast,
      ),
    ).toEqual(["owner/Unpinned-Last-Model"]);
  });
});
