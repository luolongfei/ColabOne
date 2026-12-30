import { describe, expect, it } from "vitest";
import {
  COLABONE_WORKFLOW_CONFIG_FORMAT,
  COLABONE_WORKFLOW_CONFIG_VERSION,
  buildColabOneOutputConfigDetail,
  buildColabOneOutputTitleInfo,
  buildColabOneProvenanceBadges,
  buildPortableWorkflowConfig,
  createEmptyColabOneOutputsReadState,
  formatColabOneOutputSeq,
  formatColabOneShortEngineName,
  formatColabOneShortGPUName,
  formatColabOneShortHandRefiner,
  formatColabOneShortOutputTime,
  getColabOneOutputsReadStorageKey,
  initializeColabOneOutputsReadBaseline,
  isColabOneOutputGroupUnread,
  isColabOneOutputUnread,
  markAllColabOneOutputsRead,
  markColabOneOutputsRead,
  markColabOneOutputsUnread,
  normalizeColabOneWorkflowPresetList,
  parseColabOneConfigPoseShots,
  parseImportedWorkflowConfig,
  resolveColabOneOutputRunConfig,
} from "./colabOneOutputProvenance";
import type { ColabOneOutputRunConfig, WorkflowOutput, WorkflowTemplate } from "./types";

const TEST_LABELS = {
  engine: "引擎",
  gpu: "算力",
  model: "模型",
  aiModel: "AI 模特",
  handRefiner: "修手",
  elapsed: "耗时",
  aspect: "比例",
  scene: "场景",
  steps: "步数",
  seed: "种子",
  tts: "语音",
  vsr: "超分",
};

describe("output provenance title & badge formatting", () => {
  it("formats global output sequence numbers cleanly", () => {
    expect(formatColabOneOutputSeq(undefined)).toBe("");
    expect(formatColabOneOutputSeq(0)).toBe("");
    expect(formatColabOneOutputSeq(-5)).toBe("");
    expect(formatColabOneOutputSeq(4)).toBe("#004");
    expect(formatColabOneOutputSeq(24.9)).toBe("#024");
    expect(formatColabOneOutputSeq(1024)).toBe("#1024");
  });

  it("formats short engine, hand refiner, and GPU display labels", () => {
    expect(formatColabOneShortEngineName("minimax_h3")).toBe("MiniMax-H3");
    expect(formatColabOneShortEngineName("flux2_dev")).toBe("FLUX.2-dev");
    expect(formatColabOneShortEngineName("api_volcengine")).toBe("Seedream API");
    expect(formatColabOneShortEngineName("longcat")).toBe("LongCat");
    expect(formatColabOneShortEngineName("comfyui", "ComfyUI")).toBe("");

    expect(formatColabOneShortHandRefiner("colab_flux2")).toBe("FLUX.2修手");
    expect(formatColabOneShortHandRefiner("colab_qwen_edit")).toBe("Qwen修手");
    expect(formatColabOneShortHandRefiner("colab_minimax")).toBe("H3修手");
    expect(formatColabOneShortHandRefiner("colab_flux_fill")).toBe("FLUX修手");
    expect(formatColabOneShortHandRefiner("api_openai")).toBe("OpenAI修手");
    expect(formatColabOneShortHandRefiner("colab_flux2", "", "off")).toBe("");
    expect(formatColabOneShortHandRefiner("colab_flux_fill", "", "off")).toBe("");
    expect(formatColabOneShortHandRefiner("off")).toBe("");

    expect(
      formatColabOneShortGPUName("NVIDIA RTX PRO 6000 Blackwell Server Edition"),
    ).toBe("RTX PRO 6000");
    expect(formatColabOneShortGPUName("NVIDIA H100 80GB HBM3")).toBe("H100");
    expect(formatColabOneShortGPUName("NVIDIA L4")).toBe("L4");
  });

  it("builds smart output titles with serial, engine, and hand refiner without timestamp clutter", () => {
    const nowSec = Math.floor(Date.now() / 1000);
    const shortTime = formatColabOneShortOutputTime(nowSec);
    const item: Partial<WorkflowOutput> = {
      id: "out-1",
      output_seq: 24,
      created_at: nowSec,
      workflow_id: "fashion-tryon-h3",
      workflow_name: "AI 模特换装棚拍",
      engine: "minimax_h3",
      hand_refiner: "colab_flux_fill",
      gpu_name: "NVIDIA RTX PRO 6000 Blackwell Server Edition",
    };

    const info = buildColabOneOutputTitleInfo(item);
    expect(info.seqLabel).toBe("#024");
    expect(info.shortTime).toBe(shortTime);
    expect(info.engineShort).toBe("MiniMax-H3");
    expect(info.detailShort).toBe("FLUX修手");
    expect(info.compactTitle).toBe("#024 · MiniMax-H3 · FLUX修手");
    expect(info.compactTitle).not.toContain(shortTime);
    expect(info.fullTooltip).toContain("RTX PRO 6000");
    expect(info.fullTooltip).toContain(shortTime);
  });

  it("falls back cleanly to workflow display name for legacy outputs without engine metadata", () => {
    const nowSec = Math.floor(Date.now() / 1000);
    const shortTime = formatColabOneShortOutputTime(nowSec);
    const legacy: Partial<WorkflowOutput> = {
      id: "legacy-1",
      output_seq: 3,
      created_at: nowSec,
      workflow_id: "custom-wf",
      workflow_name: "Custom Studio",
    };

    const info = buildColabOneOutputTitleInfo(legacy);
    expect(info.compactTitle).toBe("#003 · Custom Studio");
    expect(info.fullTooltip).toContain(shortTime);
  });

  it("builds ordered provenance badges including engine, GPU, models, refiner, elapsed, and params", () => {
    const item: Partial<WorkflowOutput> = {
      id: "out-2",
      workflow_id: "fashion-tryon-h3",
      elapsed: 125.4,
      gpu_name: "NVIDIA H100 80GB HBM3",
      run_config: {
        schema_version: 1,
        workflow_id: "fashion-tryon-h3",
        engine: "minimax_h3",
        model_name: "MiniMax-Remover-H3",
        fashion_model_id: "mdl-1",
        fashion_model_name: "童装小模特A",
        hand_refiner: "colab_flux_fill",
        hand_refiner_label: "FLUX.1-Fill-dev 修手",
        aspect_preset: "3:4",
        scene_preset: "studio_white",
        steps: 8,
        seed: 424242,
      },
    };

    const badges = buildColabOneProvenanceBadges(
      item,
      TEST_LABELS,
      (sec) => `${Math.round(sec)}s`,
    );
    expect(badges.map((b) => b.key)).toEqual([
      "engine",
      "gpu",
      "model",
      "fashion_model",
      "hand_refiner",
      "elapsed",
      "aspect",
      "scene",
      "steps",
      "seed",
    ]);
    expect(badges.find((b) => b.key === "gpu")?.value).toBe("H100");
    expect(badges.find((b) => b.key === "fashion_model")?.value).toBe(
      "童装小模特A",
    );
    expect(badges.find((b) => b.key === "elapsed")?.value).toBe("125s");
  });
});

describe("portable workflow config export/import & preset normalization", () => {
  it("sanitizes secrets and inline binary data while keeping 3D pose shots and model refs", () => {
    const poseShotsJson = JSON.stringify([
      { id: "shot-1", pose_id: "standing_front", yaw: 15 },
    ]);
    const cfg: ColabOneOutputRunConfig = {
      schema_version: 1,
      workflow_id: "fashion-tryon-h3",
      workflow_name: "AI 模特换装棚拍",
      engine: "minimax_h3",
      fashion_model_id: "mdl-kid-1",
      fashion_model_name: "糖果童模",
      hand_refiner: "colab_flux_fill",
      steps: 8,
      seed: 123456,
      params: {
        "pipeline.tryon_engine": "minimax_h3",
        "pipeline.pose_shots": poseShotsJson,
        "pipeline.api_key": "sk-must-be-stripped",
        "pipeline.proxy_url": "http://127.0.0.1:7890",
        "pipeline.raw_photo": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUg==",
        _internal_meta: "strip-me",
      },
    };

    const exported = buildPortableWorkflowConfig(cfg, {
      name: "童装常用模板",
      note: "FLUX修手 + 3:4",
    });

    expect(exported.format).toBe(COLABONE_WORKFLOW_CONFIG_FORMAT);
    expect(exported.version).toBe(COLABONE_WORKFLOW_CONFIG_VERSION);
    expect(exported.name).toBe("童装常用模板");
    expect(exported.fashion_model_id).toBe("mdl-kid-1");
    expect(exported.params["pipeline.pose_shots"]).toBe(poseShotsJson);
    expect(exported.params["pipeline.api_key"]).toBeUndefined();
    expect(exported.params["pipeline.proxy_url"]).toBeUndefined();
    expect(exported.params["pipeline.raw_photo"]).toBeUndefined();
    expect(exported.params["_internal_meta"]).toBeUndefined();

    const imported = parseImportedWorkflowConfig(JSON.stringify(exported));
    expect(imported.name).toBe("童装常用模板");
    expect(imported.note).toBe("FLUX修手 + 3:4");
    expect(imported.config.workflow_id).toBe("fashion-tryon-h3");
    expect(imported.config.engine).toBe("minimax_h3");
    expect(imported.config.fashion_model_id).toBe("mdl-kid-1");
    expect(imported.config.params?.["pipeline.pose_shots"]).toBe(poseShotsJson);
  });

  it("rejects malformed JSON and missing workflow_id on import", () => {
    expect(() => parseImportedWorkflowConfig("{bad json")).toThrow();
    expect(() => parseImportedWorkflowConfig("[]")).toThrow();
    expect(() =>
      parseImportedWorkflowConfig(JSON.stringify({ engine: "minimax_h3" })),
    ).toThrow();
  });

  it("resolves run_config from flat output fields and normalizes preset lists safely", () => {
    const resolved = resolveColabOneOutputRunConfig({
      workflow_id: "digital-human-longcat",
      engine: "longcat",
      gpu_name: "NVIDIA RTX PRO 6000",
    });
    expect(resolved?.workflow_id).toBe("digital-human-longcat");
    expect(resolved?.engine).toBe("longcat");
    expect(resolved?.gpu_name).toBe("NVIDIA RTX PRO 6000");
    expect(resolveColabOneOutputRunConfig({})).toBeNull();

    const presets = normalizeColabOneWorkflowPresetList({
      presets: [
        {
          id: "preset_1",
          name: "模板 A",
          workflow_id: "fashion-tryon-h3",
          config: { schema_version: 1, workflow_id: "fashion-tryon-h3", engine: "minimax_h3" },
          created_at: 1700000000,
          updated_at: 1700000100,
        },
        {
          id: "preset_1",
          name: "Duplicate ID",
          workflow_id: "fashion-tryon-h3",
        },
        { id: "", name: "Invalid", workflow_id: "fashion-tryon-h3" },
      ],
    });
    expect(presets).toHaveLength(1);
    expect(presets[0].id).toBe("preset_1");
    expect(presets[0].config.engine).toBe("minimax_h3");
  });
});

describe("outputs drawer read / unread state", () => {
  it("isolates storage keys between host and individual shared workflows", () => {
    expect(getColabOneOutputsReadStorageKey("")).toBe("colabone.outputs.read.v1");
    expect(getColabOneOutputsReadStorageKey("share-abc")).toBe(
      "colabone.share.share-abc.outputs.read.v1",
    );
  });

  it("initializes baseline so historical outputs start read while newly produced outputs show unread", () => {
    const oldItem = { id: "out-old", created_at: 1000 };
    const newItem = { id: "out-new", created_at: 1005 };

    let state = createEmptyColabOneOutputsReadState();
    expect(isColabOneOutputUnread(oldItem, state)).toBe(false);

    state = initializeColabOneOutputsReadBaseline(state, [oldItem], 1002);
    expect(state.initialized).toBe(true);
    expect(state.baselineAt).toBe(1000);
    expect(isColabOneOutputUnread(oldItem, state)).toBe(false);
    expect(isColabOneOutputUnread(newItem, state)).toBe(true);

    // Mark new item read -> becomes read.
    state = markColabOneOutputsRead(state, [newItem.id]);
    expect(isColabOneOutputUnread(newItem, state)).toBe(false);

    // Manually toggle historical old item unread -> becomes unread despite created_at <= baselineAt.
    state = markColabOneOutputsUnread(state, [oldItem.id]);
    expect(isColabOneOutputUnread(oldItem, state)).toBe(true);

    // Group unread check ignores inspect-only items (explicit flag or filename heuristic) when primary items exist.
    expect(
      isColabOneOutputGroupUnread(
        [
          { id: "out-new", created_at: 1005, is_inspect: false },
          { id: "out-inspect", created_at: 1010, is_inspect: true },
        ],
        state,
      ),
    ).toBe(false);
    expect(
      isColabOneOutputGroupUnread(
        [
          { id: "out-new", created_at: 1005, filename: "final_01.png" },
          { id: "out-inspect-name", created_at: 1010, filename: "00_抠衣质检_garment.png" },
        ],
        state,
      ),
    ).toBe(false);
    expect(
      isColabOneOutputGroupUnread(
        [
          { id: "out-old", created_at: 1000, is_inspect: false },
          { id: "out-new", created_at: 1005, is_inspect: false },
        ],
        state,
      ),
    ).toBe(true);

    // Mark all read clears manual unread flags and advances baseline.
    state = markAllColabOneOutputsRead(state, [oldItem, newItem], 1010);
    expect(isColabOneOutputUnread(oldItem, state)).toBe(false);
    expect(isColabOneOutputUnread(newItem, state)).toBe(false);
    expect(isColabOneOutputUnread({ id: "out-future", created_at: 1015 }, state)).toBe(
      true,
    );
  });
});

describe("output workflow config detail inspector builder", () => {
  it("resolves human-readable labels, option names, booleans, pose shots, and sections from workflow schema", () => {
    const poseShotsJson = JSON.stringify([
      { kind: "preset", preset_id: "pose_1" },
      { kind: "pose3d", slot_key: "pipeline.pose_3d_1", view: "side", label: "侧身微仰3D摆姿", note: "展示袖口剪裁" },
      { kind: "text", view: "detail", prompt: "半身特写展示领口刺绣细节" },
    ]);
    const wf = {
      id: "fashion-tryon-h3",
      name: "AI 模特换装棚拍",
      description: "",
      source: "builtin",
      min_vram_mib: 22528,
      fields: [
        {
          key: "pipeline.tryon_engine",
          label: "生成引擎",
          node_id: "n1",
          input_name: "engine",
          field_type: "select",
          option_labels: { flux2_dev: "FLUX.2-dev 高保真" },
        },
        {
          key: "pipeline.scene_preset",
          label: "棚拍场景（可选）",
          node_id: "n2",
          input_name: "scene",
          field_type: "select",
          option_labels: { studio_white: "纯白棚拍" },
        },
        {
          key: "pipeline.keep_accessories",
          label: "保留配饰",
          node_id: "n3",
          input_name: "keep_accessories",
          field_type: "boolean",
        },
        {
          key: "pipeline.pose_shots",
          label: "拍摄姿势清单",
          node_id: "n4",
          input_name: "pose_shots",
          field_type: "textarea",
        },
        {
          key: "pipeline.steps",
          label: "采样步数",
          node_id: "n5",
          input_name: "steps",
          field_type: "integer",
          group: "advanced",
        },
      ],
    } as unknown as WorkflowTemplate;

    const item: Partial<WorkflowOutput> = {
      id: "out-cfg-1",
      workflow_id: "fashion-tryon-h3",
      workflow_name: "AI 模特换装棚拍",
      run_config: {
        schema_version: 1,
        workflow_id: "fashion-tryon-h3",
        engine: "flux2_dev",
        scene_preset: "studio_white",
        steps: 20,
        params: {
          "pipeline.tryon_engine": "flux2_dev",
          "pipeline.scene_preset": "studio_white",
          "pipeline.keep_accessories": true,
          "pipeline.pose_shots": poseShotsJson,
          "pipeline.pose_1_enabled": true,
          "pipeline.model_photo_roles": '{"order":["1.image"],"roles":{"1.image":"front"}}',
          "pipeline.garment_photo_roles": '{"order":["2.image"],"roles":{"2.image":"front"}}',
          "pipeline.steps": 20,
          "pipeline.custom_extra": "暖光柔和人像",
          "pipeline.pose_3d_1": "temp_upload_should_skip.png",
        },
      },
    };

    const detail = buildColabOneOutputConfigDetail(item, wf, {
      translateKey: (k) => (k === "comfy.fashionPose1" ? "正面站姿" : k),
      translateBackend: (s) => s,
      boolOn: "已开启",
      boolOff: "已关闭",
      titleHint: "#026 · FLUX.2-dev",
    });

    expect(detail.hasDetailedParams).toBe(true);
    expect(detail.basicRows.map((r) => r.key)).toEqual([
      "pipeline.tryon_engine",
      "pipeline.scene_preset",
      "pipeline.pose_shots",
    ]);
    expect(detail.basicRows[0].displayValue).toBe("FLUX.2-dev 高保真");
    expect(detail.basicRows[1].label).toBe("棚拍场景");
    expect(detail.basicRows[1].displayValue).toBe("纯白棚拍");
    expect(detail.basicRows[2].kind).toBe("poses");
    expect(detail.basicRows[2].poseShots).toHaveLength(3);
    expect(detail.basicRows[2].poseShots?.[1].title).toBe("侧身微仰3D摆姿");
    expect(detail.basicRows[2].poseShots?.[2].title).toBe("半身特写展示领口刺绣细节");

    expect(detail.advancedRows.map((r) => r.key)).toEqual([
      "pipeline.keep_accessories",
      "pipeline.steps",
    ]);
    expect(detail.advancedRows[0].displayValue).toBe("已开启");
    expect(detail.advancedRows[1].displayValue).toBe("20");

    expect(detail.extraRows.map((r) => r.key)).toEqual(["pipeline.custom_extra"]);
    expect(detail.portableJson).toContain('"workflow_id": "fashion-tryon-h3"');
    expect(detail.portableJson).not.toContain("model_photo_roles");
    expect(detail.portableJson).not.toContain("garment_photo_roles");
    const allKeys = [
      ...detail.basicRows,
      ...detail.advancedRows,
      ...detail.extraRows,
    ].map((r) => r.key);
    expect(allKeys).not.toContain("pipeline.pose_1_enabled");
    expect(allKeys).not.toContain("pipeline.model_photo_roles");
    expect(allKeys).not.toContain("pipeline.garment_photo_roles");

    const parsedShots = parseColabOneConfigPoseShots(poseShotsJson, (k) => k);
    expect(parsedShots).toHaveLength(3);
  });

  it("handles legacy outputs with only GPU/runtime metadata gracefully", () => {
    const legacy: Partial<WorkflowOutput> = {
      id: "legacy-gpu-only",
      workflow_id: "fashion-tryon-h3",
      gpu_name: "NVIDIA RTX PRO 6000",
    };
    const detail = buildColabOneOutputConfigDetail(legacy, null, {
      translateKey: (k) => k,
      translateBackend: (s) => s,
      boolOn: "On",
      boolOff: "Off",
    });
    expect(detail.hasDetailedParams).toBe(false);
    expect(detail.totalParamCount).toBe(0);
    expect(detail.portableJson).toContain("fashion-tryon-h3");
  });
});
