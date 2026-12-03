"""Offline unit tests for the ColabOne AI Fashion Studio Try-On workflow (`fashion-tryon-h3`)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PIL import Image

from common.comfyui import ComfyCatalog, WorkflowRunRequest
from server.comfyui import ColabOneComfyWorkflowStore
from server.fashion_tryon import (
    COLABONE_FASHION_BF16_THRESHOLD_MIB,
    COLABONE_FASHION_BUILTIN_POSES,
    COLABONE_FASHION_GARMENT_SLOT_KEYS,
    COLABONE_FASHION_MAX_POSE_3D,
    COLABONE_FASHION_MAX_POSE_SHOTS,
    COLABONE_FASHION_MAX_REFS_PER_GROUP,
    COLABONE_FASHION_MODEL_SLOT_KEYS,
    COLABONE_FASHION_POSE_3D_SLOT_KEYS,
    COLABONE_FASHION_POSE_BY_ID,
    COLABONE_FASHION_POSE_REF_SLOT_KEYS,
    COLABONE_FASHION_POSE_SHOTS_KEY,
    ColabOneFashionTryOnRunner,
    auto_trim_ecommerce_borders,
    build_minimax_h3_tryon_prompt_text,
    build_minimax_h3_tryon_workflow,
    build_rmbg3_garment_matte_prompt,
    composite_soft_alpha_on_white,
    parse_colabone_fashion_photo_roles,
    plan_colabone_fashion_shots,
    resolve_colabone_fashion_dimensions,
    resolve_colabone_fashion_models,
    resolve_colabone_fashion_photo_entries,
    resolve_colabone_fashion_precision,
)

ROOT = Path(__file__).resolve().parents[1]


def _make_png(width: int, height: int, color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="PNG")
    return buf.getvalue()


def test_catalog_contains_valid_non_commercial_fashion_tryon_template():
    raw = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    catalog = ComfyCatalog.model_validate(raw)
    by_id = {tpl.id: tpl for tpl in catalog.templates}
    assert "fashion-tryon-h3" in by_id

    tpl = by_id["fashion-tryon-h3"]
    assert tpl.source == "builtin"
    assert tpl.commercial_ok is False
    assert "MiniMax-H3-Image" in tpl.license
    assert "RMBG 3.0" in tpl.license
    assert "非商" in tpl.license_notice
    assert tpl.pipeline is not None
    assert tpl.pipeline.kind == "fashion_tryon"
    assert tpl.min_vram_mib == 22528
    assert tpl.min_disk_mib == 53248

    basic_fields = [f for f in tpl.fields if f.group == "basic"]
    advanced_fields = [f for f in tpl.fields if f.group == "advanced"]
    basic_keys = [f.key for f in basic_fields]
    assert basic_keys == [
        *COLABONE_FASHION_MODEL_SLOT_KEYS,
        "pipeline.model_photo_roles",
        *COLABONE_FASHION_GARMENT_SLOT_KEYS,
        "pipeline.garment_photo_roles",
        COLABONE_FASHION_POSE_SHOTS_KEY,
        *COLABONE_FASHION_POSE_REF_SLOT_KEYS,
        *COLABONE_FASHION_POSE_3D_SLOT_KEYS,
        "pipeline.model_audience",
        "pipeline.scene_preset",
        "pipeline.shot_pack",
        "pipeline.aspect_preset",
    ]
    assert COLABONE_FASHION_MAX_POSE_3D == 12
    assert len(COLABONE_FASHION_POSE_3D_SLOT_KEYS) == 12
    by_key = {f.key: f for f in tpl.fields}
    assert by_key["1.image"].required is True
    assert by_key["2.image"].required is True
    assert by_key["pipeline.model_photo_2"].required is False
    assert by_key["pipeline.garment_photo_6"].required is False
    assert by_key[COLABONE_FASHION_POSE_SHOTS_KEY].required is False
    assert by_key[COLABONE_FASHION_POSE_SHOTS_KEY].default == ""
    assert by_key["pipeline.pose_ref_1"].required is False
    assert by_key["pipeline.pose_ref_6"].required is False
    assert by_key["pipeline.pose_3d_1"].required is False
    assert by_key["pipeline.pose_3d_12"].required is False
    assert by_key["pipeline.model_audience"].default == "auto"
    assert by_key["pipeline.hand_proportion_guard"].default == "auto"
    assert by_key["pipeline.hand_proportion_guard"].group == "advanced"
    assert by_key["pipeline.scene_preset"].default == "studio_light_gray"
    assert by_key["pipeline.shot_pack"].default == "full_6"
    assert by_key["pipeline.aspect_preset"].default == "3x4_2k"
    # Old scattered advanced photo slots are consolidated into the basic + galleries.
    advanced_keys = {f.key for f in advanced_fields}
    for removed in (
        "pipeline.model_extra_photo_1",
        "pipeline.model_extra_photo_2",
        "pipeline.garment_detail_photo",
        "pipeline.garment_back_photo",
    ):
        assert removed not in advanced_keys
    assert "pipeline.scene_ref_photo" in advanced_keys
    assert len(advanced_fields) >= 15


def test_multi_ref_photo_entries_respect_order_roles_cap_and_legacy_fallback(tmp_path):
    dummy = tmp_path / "dummy.png"
    dummy.write_bytes(_make_png(32, 32, (200, 200, 200)))

    # Order + role parsing with promoted primary slot and 6-photo cap.
    input_map = {
        "1.image": ("front.png", dummy),
        "pipeline.model_photo_2": ("side.png", dummy),
        "pipeline.model_photo_3": ("closeup.png", dummy),
        "pipeline.garment_photo_2": ("back.png", dummy),
        "pipeline.garment_photo_3": ("detail.png", dummy),
        "2.image": ("dress_front.png", dummy),
    }
    overrides = {
        "pipeline.model_photo_roles": json.dumps(
            {
                "order": ["pipeline.model_photo_2", "1.image", "pipeline.model_photo_3"],
                "roles": {
                    "pipeline.model_photo_2": "side",
                    "1.image": "front",
                    "pipeline.model_photo_3": "closeup",
                },
            }
        ),
        "pipeline.garment_photo_roles": json.dumps(
            {
                "order": ["2.image", "pipeline.garment_photo_2", "pipeline.garment_photo_3"],
                "roles": {
                    "2.image": "front",
                    "pipeline.garment_photo_2": "back",
                    "pipeline.garment_photo_3": "detail",
                },
            }
        ),
    }
    models, garments = resolve_colabone_fashion_photo_entries(input_map, overrides)
    assert [(m["key"], m["role"]) for m in models] == [
        ("pipeline.model_photo_2", "side"),
        ("1.image", "front"),
        ("pipeline.model_photo_3", "closeup"),
    ]
    assert [(g["key"], g["role"]) for g in garments] == [
        ("2.image", "front"),
        ("pipeline.garment_photo_2", "back"),
        ("pipeline.garment_photo_3", "detail"),
    ]

    # Malformed metadata degrades cleanly without crashing.
    order, roles = parse_colabone_fashion_photo_roles("{bad json", allowed_roles={"auto", "front"})
    assert order == []
    assert roles == {}

    # Cap at COLABONE_FASHION_MAX_REFS_PER_GROUP (6) even if legacy keys also supplied.
    many_inputs = {k: (f"{k}.png", dummy) for k in COLABONE_FASHION_MODEL_SLOT_KEYS}
    many_inputs["pipeline.model_extra_photo_1"] = ("legacy.png", dummy)
    capped_models, _ = resolve_colabone_fashion_photo_entries(many_inputs, {})
    assert len(capped_models) == COLABONE_FASHION_MAX_REFS_PER_GROUP


def test_precision_and_model_resolution_adapt_to_gpu_vram_and_cleanup():
    assert resolve_colabone_fashion_precision("auto", gpu_total_mib=98304) == "bf16"
    assert (
        resolve_colabone_fashion_precision(
            "auto", gpu_total_mib=COLABONE_FASHION_BF16_THRESHOLD_MIB
        )
        == "bf16"
    )
    assert resolve_colabone_fashion_precision("auto", gpu_total_mib=24576) == "int8"
    assert resolve_colabone_fashion_precision("auto", gpu_total_mib=None) == "int8"
    assert resolve_colabone_fashion_precision("bf16", gpu_total_mib=24576) == "bf16"
    assert resolve_colabone_fashion_precision("int8", gpu_total_mib=98304) == "int8"

    bf16_models, bf16_names = resolve_colabone_fashion_models("bf16", garment_cleanup="rmbg3")
    assert len(bf16_models) == 6
    assert bf16_names["minimax_dit"] == "minimax_h3_image_pruned_bf16.safetensors"
    assert bf16_names["minimax_clip"] == "qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
    assert bf16_names["rmbg3_dit"] == "rmbg3_bf16.safetensors"

    int8_models, int8_names = resolve_colabone_fashion_models("int8", garment_cleanup="rmbg3")
    assert len(int8_models) == 6
    assert int8_names["minimax_dit"] == "minimax_h3_image_pruned_int8_convrot.safetensors"
    assert int8_names["minimax_clip"] == "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
    assert int8_names["rmbg3_dit"] == "rmbg3_int8_convrot.safetensors"

    no_rmbg_models, no_rmbg_names = resolve_colabone_fashion_models(
        "int8", garment_cleanup="crop_only"
    )
    assert len(no_rmbg_models) == 3
    assert "rmbg3_dit" not in no_rmbg_names


def test_shot_planner_supports_full_6_core_4_hero_1_custom_and_custom_lines():
    assert len(plan_colabone_fashion_shots({})) == 6
    assert len(plan_colabone_fashion_shots({"pipeline.shot_pack": "core_4"})) == 4
    assert len(plan_colabone_fashion_shots({"pipeline.shot_pack": "hero_1"})) == 1

    custom_selected = plan_colabone_fashion_shots(
        {
            "pipeline.shot_pack": "custom",
            "pipeline.pose_1_enabled": True,
            "pipeline.pose_2_enabled": False,
            "pipeline.pose_3_enabled": False,
            "pipeline.pose_4_enabled": False,
            "pipeline.pose_5_enabled": True,
            "pipeline.pose_6_enabled": True,
        }
    )
    assert [s["id"] for s in custom_selected] == ["pose_1", "pose_5", "pose_6"]

    with pytest.raises(ValueError, match="至少需要勾选 1 个姿势"):
        plan_colabone_fashion_shots(
            {
                "pipeline.shot_pack": "custom",
                "pipeline.pose_1_enabled": False,
                "pipeline.pose_2_enabled": False,
                "pipeline.pose_3_enabled": False,
                "pipeline.pose_4_enabled": False,
                "pipeline.pose_5_enabled": False,
                "pipeline.pose_6_enabled": False,
            }
        )

    lines = plan_colabone_fashion_shots(
        {"pipeline.custom_pose_prompts": "正面微笑站姿\n完整背面展示\n半身领口特写"}
    )
    assert [s["view"] for s in lines] == ["front", "back", "detail"]
    assert resolve_colabone_fashion_dimensions("3x4_2k") == (1728, 2304)
    assert resolve_colabone_fashion_dimensions("3x4_4k") == (2304, 3072)


def test_border_trim_and_soft_alpha_compositing():
    # Create an image with pure-white top/bottom promo margins surrounding a blue dress block.
    canvas = Image.new("RGB", (200, 300), (255, 255, 255))
    for y in range(45, 255):
        for x in range(20, 180):
            canvas.putpixel((x, y), (110, 160, 220))
    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    trimmed = auto_trim_ecommerce_borders(buf.getvalue())
    with Image.open(io.BytesIO(trimmed)) as out_im:
        assert out_im.height < 260
        assert out_im.width <= 200

    # Soft grayscale alpha matte preserves translucent semi-gray pixel smoothly over white.
    fg = _make_png(120, 120, (100, 140, 220))
    matte = Image.new("L", (120, 120), 0)
    for y in range(20, 100):
        for x in range(20, 100):
            matte.putpixel((x, y), 128)
    m_buf = io.BytesIO()
    matte.save(m_buf, format="PNG")
    cleaned = composite_soft_alpha_on_white(fg, m_buf.getvalue())
    with Image.open(io.BytesIO(cleaned)) as comp:
        center = comp.getpixel((comp.width // 2, comp.height // 2))
        # Mid-gray matte blends (100,140,220) with white (255,255,255) -> around (177,197,237).
        assert 160 <= center[0] <= 195
        assert 220 <= center[2] <= 248


def test_native_comfy_graph_builders_match_comfyui_v046_nodes():
    rmbg = build_rmbg3_garment_matte_prompt(
        "garment_front.png",
        rmbg3_dit="rmbg3_bf16.safetensors",
        rmbg3_clip="qwen3vl_4b_bf16.safetensors",
        rmbg3_vae="flux2-vae.safetensors",
        garment_notes="keep 6 gems, exclude hanger pearls",
    )
    assert rmbg["2"]["inputs"]["type"] == "fibo2"
    assert rmbg["5"]["class_type"] == "TextEncodeFibo2"
    assert rmbg["5"]["inputs"]["images.image_1"] == ["4", 0]
    assert rmbg["6"]["inputs"]["steps"] == 4
    assert rmbg["6"]["inputs"]["cfg"] == 1.0

    prompt_txt = build_minimax_h3_tryon_prompt_text(
        shot=plan_colabone_fashion_shots({"pipeline.shot_pack": "hero_1"})[0],
        ref_roles=[(1, "model"), (2, "garment_front"), (3, "garment_detail")],
        scene_preset="studio_light_gray",
        garment_notes="keep 6 crystal gems",
    )
    assert "<Picture 1>" in prompt_txt
    assert "<Picture 2>" in prompt_txt
    assert "<Picture 3>" in prompt_txt
    assert "light-gray" in prompt_txt
    assert "clean, understated footwear" in prompt_txt

    keep_orig_prompt = build_minimax_h3_tryon_prompt_text(
        shot=plan_colabone_fashion_shots({"pipeline.shot_pack": "full_6"})[5],
        ref_roles=[(1, "model", "front"), (2, "garment_front", "front")],
        scene_preset="studio_light_gray",
        styling_match="keep_model_original",
    )
    assert "original shoes" in keep_orig_prompt
    assert "separate back reference photo" in keep_orig_prompt

    h3 = build_minimax_h3_tryon_workflow(
        reference_images=["model.png", "garment.png", "detail.png"],
        prompt_text=prompt_txt,
        width=1728,
        height=2304,
        minimax_dit="minimax_h3_image_pruned_bf16.safetensors",
        minimax_clip="qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
        minimax_vae="minimax_h3_image_vae_fp16.safetensors",
        steps=6,
        seed=42,
    )
    assert h3["2"]["inputs"]["type"] == "minimax"
    assert h3["30"]["class_type"] == "MiniMaxH3ImageConditioning"
    assert h3["30"]["inputs"]["images.image_0"] == ["10", 0]
    assert h3["30"]["inputs"]["images.image_1"] == ["11", 0]
    assert h3["30"]["inputs"]["images.image_2"] == ["12", 0]
    assert h3["31"]["class_type"] == "ConditioningZeroOut"
    assert h3["32"]["inputs"]["steps"] == 6
    assert h3["32"]["inputs"]["cfg"] == 1.0


def test_fashion_tryon_runner_end_to_end_6_shots_with_rmbg3_hero_anchor_and_back_view(
    tmp_path,
):
    raw = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    catalog = ComfyCatalog.model_validate(raw)
    wf = next(t.model_dump() for t in catalog.templates if t.id == "fashion-tryon-h3")

    store = ColabOneComfyWorkflowStore(tmp_path / "store", builtin_templates=catalog.templates)
    model_path = tmp_path / "model.png"
    garment_path = tmp_path / "garment.png"
    detail_path = tmp_path / "detail.png"
    back_path = tmp_path / "back.png"
    model_path.write_bytes(_make_png(128, 160, (230, 210, 200)))
    garment_path.write_bytes(_make_png(128, 160, (120, 175, 235)))
    detail_path.write_bytes(_make_png(128, 128, (140, 190, 245)))
    back_path.write_bytes(_make_png(128, 160, (115, 170, 230)))

    executed_prompts: list[dict] = []
    freed_calls: list[dict] = []
    downloaded_models: list[dict] = []

    fake_http = MagicMock()

    def _fake_post(url, json=None, timeout=None):
        if url.endswith("/free"):
            freed_calls.append(dict(json or {}))
        return SimpleNamespace(status_code=200, ok=True)

    fake_http.post.side_effect = _fake_post
    runtime = SimpleNamespace(
        gpu_info=lambda: {"name": "NVIDIA RTX PRO 6000", "total_mib": 98304},
        http=fake_http,
    )

    packs = MagicMock()
    packs.check_preflight.return_value = None
    packs.active_pack_signature = ""
    packs.needs_pip_restart.return_value = False

    def _fake_ensure_pack(task, wf_arg, hf_token="", progress_range=None):
        downloaded_models.extend(wf_arg.get("models") or [])
        return False

    packs.ensure_pack.side_effect = _fake_ensure_pack

    comfy = MagicMock()
    comfy.runtime = runtime
    comfy.store = store
    comfy.packs = packs
    comfy.base_url = "http://127.0.0.1:8188"
    comfy._loaded_pack_signature = ""
    comfy.io_out_dir = None
    comfy.is_running.return_value = True

    upload_counter = [0]

    def _fake_upload(fname, fpath):
        upload_counter[0] += 1
        return f"up_{upload_counter[0]}_{Path(fname).name}"

    comfy._upload_input_file.side_effect = _fake_upload

    def _fake_exec(task, wf_arg, prompt_payload, **kwargs):
        executed_prompts.append(prompt_payload)
        out_dir = Path(kwargs["output_dir"])
        out_path = out_dir / f"gen_{len(executed_prompts):02d}.png"
        if "5" in prompt_payload and prompt_payload["5"]["class_type"] == "TextEncodeFibo2":
            # Return bright soft matte for RMBG 3.0.
            Image.new("L", (128, 160), 220).save(out_path, format="PNG")
        else:
            out_path.write_bytes(_make_png(128, 160, (180, 190, 200)))
        return [{"path": str(out_path), "filename": out_path.name, "prompt_id": f"p{len(executed_prompts)}"}]

    comfy._execute_single_prompt.side_effect = _fake_exec

    notes_log: list[str] = []
    task = SimpleNamespace(
        progress=0.0,
        message="",
        outputs=[],
        lock=None,
        check=lambda: None,
        note=lambda msg, level="info": notes_log.append(str(msg)),
    )

    runner = ColabOneFashionTryOnRunner(comfy)
    req = WorkflowRunRequest(
        workflow_id="fashion-tryon-h3",
        overrides={
            "pipeline.scene_preset": "studio_light_gray",
            "pipeline.shot_pack": "full_6",
            "pipeline.aspect_preset": "3x4_2k",
            "pipeline.garment_cleanup": "rmbg3",
            "pipeline.save_cleaned_garment": True,
            "pipeline.styling_match": "keep_model_original",
            "pipeline.precision_mode": "auto",
            "pipeline.anchor_hero_shot": True,
            "pipeline.steps": 6,
            "pipeline.seed": 42,
            "pipeline.model_photo_roles": json.dumps(
                {
                    "order": ["1.image", "pipeline.model_photo_2"],
                    "roles": {"1.image": "front", "pipeline.model_photo_2": "side"},
                }
            ),
            "pipeline.garment_photo_roles": json.dumps(
                {
                    "order": [
                        "2.image",
                        "pipeline.garment_photo_2",
                        "pipeline.garment_photo_3",
                    ],
                    "roles": {
                        "2.image": "front",
                        "pipeline.garment_photo_2": "back",
                        "pipeline.garment_photo_3": "detail",
                    },
                }
            ),
        },
        inputs={},
    )
    model_side_path = tmp_path / "model_side.png"
    model_side_path.write_bytes(_make_png(128, 160, (225, 205, 195)))
    resolved_inputs = [
        ("1.image", "model.png", model_path),
        ("pipeline.model_photo_2", "model_side.png", model_side_path),
        ("2.image", "garment.png", garment_path),
        ("pipeline.garment_photo_2", "back.png", back_path),
        ("pipeline.garment_photo_3", "detail.png", detail_path),
    ]

    records = runner.run(task, wf, req, resolved_inputs)

    # 96 GB GPU auto-selected BF16 tier (3 MiniMax BF16 + 3 RMBG 3.0 BF16 + 3 Qwen-Image-Edit-2511 hand refiner = 9 weights).
    assert len(downloaded_models) == 9
    assert any("minimax_h3_image_pruned_bf16.safetensors" in m["path"] for m in downloaded_models)
    assert any("rmbg3_bf16.safetensors" in m["path"] for m in downloaded_models)
    assert any("qwen_image_edit_2511_int8_convrot.safetensors" in m["path"] for m in downloaded_models)

    # Detail close-up automatically skipped RMBG 3.0! So only 2 RMBG passes (front + back)
    # + VRAM /free before & after Stage 1 + 6 MiniMax-H3-Image shots = 8 prompts total.
    assert len(executed_prompts) == 8
    assert len(freed_calls) >= 2
    assert all(call == {"unload_models": True, "free_memory": True} for call in freed_calls)
    assert any("对「服装正面主图」执行软透明抠衣清洗" in m for m in notes_log)
    assert any("已保存 6 张高清多姿态成片与 2 张抠衣质检图" in m for m in notes_log)

    # Verify multi-angle model cues, styling option, Hero Master anchoring on shots 2..6, and back-view routing on shot 6.
    shot_1 = executed_prompts[2]
    shot_2 = executed_prompts[3]
    shot_6 = executed_prompts[7]
    assert shot_1["30"]["class_type"] == "MiniMaxH3ImageConditioning"
    assert "colabone_hero_master.png" not in shot_1["10"]["inputs"]["image"]
    assert "side / three-quarter profile" in shot_1["30"]["inputs"]["prompt"]
    assert "original shoes" in shot_1["30"]["inputs"]["prompt"]
    assert "colabone_hero_master.png" in shot_2["10"]["inputs"]["image"]
    assert "BACK VIEW GARMENT FIDELITY" in shot_6["30"]["inputs"]["prompt"]
    assert "detail.png" in shot_6["14"]["inputs"]["image"]

    # Verify 2 RMBG 3.0 cutout inspection previews (detail skipped!) + 6 high-res lookbook outputs.
    assert len(records) == 8
    assert len(task.outputs) == 8
    assert [r["filename"] for r in records] == [
        "00_抠衣质检_服装正面主图.png",
        "00_抠衣质检_服装背面参考图.png",
        "01_正面站姿.png",
        "02_轻提裙摆.png",
        "03_左侧微侧.png",
        "04_右侧回眸.png",
        "05_半身细节.png",
        "06_完整背面.png",
    ]
    assert task.progress == 1


def test_audit_regressions_multi_back_cold_start_rgba_and_inf_overrides(tmp_path):
    from server.fashion_tryon import _parse_int

    # 1. _parse_int handles non-finite strings safely without OverflowError.
    assert _parse_int("inf", 42, min_val=0, max_val=100) == 42
    assert _parse_int("-inf", 42, min_val=0, max_val=100) == 42
    assert _parse_int("1e400", 42, min_val=0, max_val=100) == 42

    # 2. RGBA transparent PNG with (0,0,0,0) exterior composites over white without black fringe.
    rgba = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
    for y in range(40, 80):
        for x in range(40, 80):
            rgba.putpixel((x, y), (120, 170, 230, 255))
    rgba_buf = io.BytesIO()
    rgba.save(rgba_buf, format="PNG")
    # Matte intentionally extends 10px past the original opaque region into (0,0,0,0) transparent pixels.
    matte = Image.new("L", (120, 120), 0)
    for y in range(30, 90):
        for x in range(30, 90):
            matte.putpixel((x, y), 255)
    m_buf = io.BytesIO()
    matte.save(m_buf, format="PNG")
    cleaned = composite_soft_alpha_on_white(rgba_buf.getvalue(), m_buf.getvalue())
    with Image.open(io.BytesIO(cleaned)) as comp:
        # Check border pixel inside matte but outside original alpha -> must be white, not black.
        sample = comp.getpixel((comp.width // 2, 10))
        assert sample[0] >= 245 and sample[1] >= 245 and sample[2] >= 245

    # 3. Cold-start ensure_ready calls start_server BEFORE mark_native_pack_ready,
    #    and INT8 + crop_only uses exact model size + 4 GiB headroom instead of 48 GiB floor.
    raw = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    catalog = ComfyCatalog.model_validate(raw)
    wf = next(t.model_dump() for t in catalog.templates if t.id == "fashion-tryon-h3")
    call_order: list[str] = []
    preflight_seen: list[dict] = []

    comfy = MagicMock()
    comfy.runtime = SimpleNamespace(
        gpu_info=lambda: {"name": "NVIDIA L4", "total_mib": 24576},
        http=MagicMock(),
    )
    comfy.is_running.return_value = False
    comfy.packs.check_preflight.side_effect = lambda payload: preflight_seen.append(dict(payload))
    comfy.prepare.side_effect = lambda task: call_order.append("prepare")
    comfy.start_server.side_effect = lambda task: call_order.append("start_server")
    comfy.mark_native_pack_ready.side_effect = lambda wid: call_order.append(f"mark:{wid}")

    task = SimpleNamespace(
        id="task-audit-1",
        progress=0.0,
        outputs=[],
        lock=None,
        check=lambda: None,
        note=lambda msg, level="info": None,
    )
    runner = ColabOneFashionTryOnRunner(comfy)
    precision, _ = runner.ensure_ready(
        task,
        wf,
        overrides={
            "pipeline.precision_mode": "auto",
            "pipeline.garment_cleanup": "crop_only",
            "pipeline.hand_refiner_engine": "colab_minimax",
        },
    )
    assert precision == "int8"
    assert call_order.index("start_server") < call_order.index("mark:fashion-tryon-h3")
    assert preflight_seen[0]["min_disk_mib"] < 44_000

    # 4. Multiple back-view garments produce distinct cleaned files, uploads, and task_id-tagged inspection records.
    store = ColabOneComfyWorkflowStore(tmp_path / "store2", builtin_templates=catalog.templates)
    model_p = tmp_path / "m.png"
    front_p = tmp_path / "f.png"
    back1_p = tmp_path / "b1.png"
    back2_p = tmp_path / "b2.png"
    for p, col in (
        (model_p, (220, 200, 190)),
        (front_p, (100, 150, 220)),
        (back1_p, (80, 130, 210)),
        (back2_p, (60, 110, 200)),
    ):
        p.write_bytes(_make_png(96, 128, col))

    uploaded_names: list[str] = []
    comfy2 = MagicMock()
    comfy2.runtime = SimpleNamespace(
        gpu_info=lambda: {"name": "NVIDIA L4", "total_mib": 24576},
        http=MagicMock(),
    )
    comfy2.store = store
    comfy2.packs = MagicMock()
    comfy2.base_url = "http://127.0.0.1:8188"
    comfy2.is_running.return_value = True
    comfy2._upload_input_file.side_effect = lambda fn, fp: (uploaded_names.append(fn) or fn)

    def _fake_exec2(t, wf_arg, prompt_payload, **kwargs):
        out_dir = Path(kwargs["output_dir"])
        out_p = out_dir / f"out_{len(uploaded_names)}.png"
        out_p.write_bytes(_make_png(96, 128, (180, 180, 180)))
        return [{"path": str(out_p), "filename": out_p.name, "prompt_id": "px"}]

    comfy2._execute_single_prompt.side_effect = _fake_exec2
    runner2 = ColabOneFashionTryOnRunner(comfy2)
    req2 = WorkflowRunRequest(
        workflow_id="fashion-tryon-h3",
        overrides={
            "pipeline.shot_pack": "hero_1",
            "pipeline.garment_cleanup": "crop_only",
            "pipeline.save_cleaned_garment": True,
            "pipeline.garment_photo_roles": json.dumps(
                {
                    "order": ["2.image", "pipeline.garment_photo_2", "pipeline.garment_photo_3"],
                    "roles": {
                        "2.image": "front",
                        "pipeline.garment_photo_2": "back",
                        "pipeline.garment_photo_3": "back",
                    },
                }
            ),
        },
        inputs={},
    )
    recs2 = runner2.run(
        task,
        wf,
        req2,
        [
            ("1.image", "m.png", model_p),
            ("2.image", "f.png", front_p),
            ("pipeline.garment_photo_2", "b1.png", back1_p),
            ("pipeline.garment_photo_3", "b2.png", back2_p),
        ],
    )
    # 3 distinct trimmed garment uploads (garment_01_trimmed.png, garment_02_trimmed.png, garment_03_trimmed.png)
    trimmed_uploads = [u for u in uploaded_names if u.endswith("_trimmed.png")]
    assert len(set(trimmed_uploads)) == 3
    inspect_recs = [r for r in recs2 if r["filename"].startswith("00_抠衣质检_")]
    assert len(inspect_recs) == 3
    assert len({r["filename"] for r in inspect_recs}) == 3
    assert all(r["task_id"] == "task-audit-1" for r in recs2)


def test_self_review_regressions_image_preprocess_back_detail_and_hero_anchor(tmp_path):
    # 1. RGBA transparent PNG flattens over white (never black) and trims transparent margins.
    rgba = Image.new("RGBA", (200, 260), (0, 0, 0, 0))
    for y in range(45, 215):
        for x in range(25, 175):
            rgba.putpixel((x, y), (40, 60, 110, 255))
    rgba_buf = io.BytesIO()
    rgba.save(rgba_buf, format="PNG")
    trimmed_rgba = auto_trim_ecommerce_borders(rgba_buf.getvalue())
    with Image.open(io.BytesIO(trimmed_rgba)) as out_im:
        assert out_im.format == "PNG"
        assert out_im.mode == "RGB"
        assert out_im.height < 220
        # Corner/margin pixels must never turn black (0, 0, 0).
        corner = out_im.getpixel((0, 0))
        assert corner[0] >= 35 and (corner == (255, 255, 255) or corner[2] >= 100)

    # 2. Untrimmed JPEG input still outputs valid PNG bytes (prevents save_output_file crash).
    jpeg_im = Image.new("RGB", (120, 120), (80, 110, 170))
    jpeg_buf = io.BytesIO()
    jpeg_im.save(jpeg_buf, format="JPEG", quality=92)
    trimmed_jpeg = auto_trim_ecommerce_borders(jpeg_buf.getvalue())
    assert trimmed_jpeg.startswith(b"\x89PNG\r\n\x1a\n")

    # 3. EXIF Orientation=6 (stored 160x100 landscape -> upright 100x160 portrait) transposes cleanly.
    raw_sensor = Image.new("RGB", (160, 100), (90, 140, 210))
    exif = raw_sensor.getexif()
    exif[274] = 6  # Rotate 90 CW -> 100x160 upright
    exif_buf = io.BytesIO()
    raw_sensor.save(exif_buf, format="JPEG", exif=exif.tobytes())
    upright_trimmed = auto_trim_ecommerce_borders(exif_buf.getvalue())
    with Image.open(io.BytesIO(upright_trimmed)) as up_im:
        assert up_im.size == (100, 160)
    portrait_matte = Image.new("L", (100, 160), 255)
    pm_buf = io.BytesIO()
    portrait_matte.save(pm_buf, format="PNG")
    comp_exif = composite_soft_alpha_on_white(exif_buf.getvalue(), pm_buf.getvalue())
    with Image.open(io.BytesIO(comp_exif)) as ce_im:
        assert ce_im.size == (100, 160)

    # 4. Palette P + tRNS transparency composites over white without dark fringe; 16-bit I;16 scales cleanly.
    pal = Image.new("P", (100, 100), 0)
    pal.putpalette([0, 0, 0, 100, 150, 220] + [0] * (768 - 6))
    for y in range(25, 75):
        for x in range(25, 75):
            pal.putpixel((x, y), 1)
    pal_buf = io.BytesIO()
    pal.save(pal_buf, format="PNG", transparency=0)
    pal_trimmed = auto_trim_ecommerce_borders(pal_buf.getvalue())
    with Image.open(io.BytesIO(pal_trimmed)) as pt_im:
        assert pt_im.mode == "RGB"
        assert pt_im.getpixel((0, 0)) == (255, 255, 255) or pt_im.getpixel((0, 0)) == (100, 150, 220)

    im16 = Image.new("I;16", (100, 100), 128 * 256)
    im16_buf = io.BytesIO()
    im16.save(im16_buf, format="PNG")
    trimmed_16 = auto_trim_ecommerce_borders(im16_buf.getvalue())
    with Image.open(io.BytesIO(trimmed_16)) as t16_im:
        mid = t16_im.getpixel((50, 50))
        assert 115 <= mid[0] <= 140

    # 5. Back-tagged garment + detail close-up (no front garment) retains back garment on front shot;
    #    single-shot hero_1 never uploads colabone_hero_master.png or emits misleading follow-up log.
    raw = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    catalog = ComfyCatalog.model_validate(raw)
    wf = next(t.model_dump() for t in catalog.templates if t.id == "fashion-tryon-h3")
    store = ColabOneComfyWorkflowStore(tmp_path / "store3", builtin_templates=catalog.templates)

    model_p = tmp_path / "m.png"
    back_jpg = tmp_path / "back.jpg"
    detail_p = tmp_path / "detail.png"
    model_p.write_bytes(_make_png(96, 128, (220, 200, 190)))
    back_jpg.write_bytes(jpeg_buf.getvalue())
    detail_p.write_bytes(_make_png(96, 96, (140, 180, 230)))

    uploaded_names: list[str] = []
    prompts_seen: list[dict] = []
    notes_seen: list[str] = []

    comfy = MagicMock()
    comfy.runtime = SimpleNamespace(
        gpu_info=lambda: {"name": "NVIDIA L4", "total_mib": 24576},
        http=MagicMock(),
    )
    comfy.store = store
    comfy.packs = MagicMock()
    comfy.base_url = "http://127.0.0.1:8188"
    comfy.is_running.return_value = True
    comfy._upload_input_file.side_effect = lambda fn, fp: (uploaded_names.append(fn) or fn)

    def _fake_exec(t, wf_arg, prompt_payload, **kwargs):
        prompts_seen.append(prompt_payload)
        out_dir = Path(kwargs["output_dir"])
        out_p = out_dir / f"gen_{len(prompts_seen)}.png"
        out_p.write_bytes(_make_png(96, 128, (180, 190, 200)))
        return [{"path": str(out_p), "filename": out_p.name, "prompt_id": f"p{len(prompts_seen)}"}]

    comfy._execute_single_prompt.side_effect = _fake_exec
    task = SimpleNamespace(
        id="task-self-review-1",
        progress=0.0,
        outputs=[],
        lock=None,
        check=lambda: None,
        note=lambda msg, level="info": notes_seen.append(str(msg)),
    )
    runner = ColabOneFashionTryOnRunner(comfy)
    req = WorkflowRunRequest(
        workflow_id="fashion-tryon-h3",
        overrides={
            "pipeline.shot_pack": "hero_1",
            "pipeline.garment_cleanup": "crop_only",
            "pipeline.save_cleaned_garment": True,
            "pipeline.anchor_hero_shot": True,
            "pipeline.garment_photo_roles": json.dumps(
                {
                    "order": ["2.image", "pipeline.garment_photo_2"],
                    "roles": {"2.image": "back", "pipeline.garment_photo_2": "detail"},
                }
            ),
        },
        inputs={},
    )
    recs = runner.run(
        task,
        wf,
        req,
        [
            ("1.image", "m.png", model_p),
            ("2.image", "back.jpg", back_jpg),
            ("pipeline.garment_photo_2", "detail.png", detail_p),
        ],
    )
    # JPEG back garment trimmed & saved cleanly as PNG inspection cutout without crashing.
    assert any(r["filename"].startswith("00_抠衣质检_") for r in recs)
    # Front shot still received model + trimmed back garment + detail close-up (3 LoadImage refs).
    shot_graph = prompts_seen[0]
    load_imgs = [
        node["inputs"]["image"]
        for node in shot_graph.values()
        if node.get("class_type") == "LoadImage"
    ]
    assert len(load_imgs) == 3
    assert any("garment_01_trimmed.png" in name for name in load_imgs)
    assert any("detail.png" in name for name in load_imgs)
    # Single-shot hero_1 did NOT waste a colabone_hero_master.png upload or emit anchor log.
    assert "colabone_hero_master.png" not in uploaded_names
    assert not any("视觉锚点" in n for n in notes_seen)

    # 6. Custom mode starting with detail (pose_5) + back (pose_6) does NOT anchor pose_6 to waist-up detail.
    uploaded_names.clear()
    prompts_seen.clear()
    notes_seen.clear()
    req_custom = WorkflowRunRequest(
        workflow_id="fashion-tryon-h3",
        overrides={
            "pipeline.shot_pack": "custom",
            "pipeline.pose_1_enabled": False,
            "pipeline.pose_2_enabled": False,
            "pipeline.pose_3_enabled": False,
            "pipeline.pose_4_enabled": False,
            "pipeline.pose_5_enabled": True,
            "pipeline.pose_6_enabled": True,
            "pipeline.garment_cleanup": "off",
            "pipeline.anchor_hero_shot": True,
        },
        inputs={},
    )
    runner.run(
        task,
        wf,
        req_custom,
        [
            ("1.image", "m.png", model_p),
            ("2.image", "back.jpg", back_jpg),
        ],
    )
    assert len(prompts_seen) == 2
    assert "colabone_hero_master.png" not in uploaded_names
    assert not any("视觉锚点" in n for n in notes_seen)

    # 7. Transparent RGBA model & detail close-up PNGs normalize to upright opaque RGB on white
    #    before uploading to ComfyUI LoadImage (preventing black transparent backgrounds), while
    #    standard opaque RGB images pass straight through untouched.
    rgba_model = tmp_path / "cutout_model.png"
    rgba_detail = tmp_path / "cutout_detail.png"
    for p, fg_rgb in ((rgba_model, (210, 175, 160, 255)), (rgba_detail, (130, 180, 235, 255))):
        im = Image.new("RGBA", (80, 100), (0, 0, 0, 0))
        for y in range(20, 80):
            for x in range(20, 60):
                im.putpixel((x, y), fg_rgb)
        im.save(p, format="PNG")

    uploaded_payloads: list[tuple[str, bytes]] = []
    comfy_rgba = MagicMock()
    comfy_rgba.runtime = SimpleNamespace(
        gpu_info=lambda: {"name": "NVIDIA L4", "total_mib": 24576},
        http=MagicMock(),
    )
    comfy_rgba.store = store
    comfy_rgba.packs = MagicMock()
    comfy_rgba.base_url = "http://127.0.0.1:8188"
    comfy_rgba.is_running.return_value = True
    comfy_rgba._upload_input_file.side_effect = lambda fn, fp: (
        uploaded_payloads.append((fn, Path(fp).read_bytes())) or fn
    )
    comfy_rgba._execute_single_prompt.side_effect = _fake_exec
    runner_rgba = ColabOneFashionTryOnRunner(comfy_rgba)
    runner_rgba.run(
        task,
        wf,
        WorkflowRunRequest(
            workflow_id="fashion-tryon-h3",
            overrides={
                "pipeline.shot_pack": "hero_1",
                "pipeline.garment_cleanup": "off",
                "pipeline.garment_photo_roles": json.dumps(
                    {"order": ["2.image"], "roles": {"2.image": "detail"}}
                ),
            },
            inputs={},
        ),
        [
            ("1.image", "cutout_model.png", rgba_model),
            ("2.image", "cutout_detail.png", rgba_detail),
        ],
    )
    assert len(uploaded_payloads) == 2
    for fname, raw_up in uploaded_payloads:
        assert fname.endswith("_rgb.png")
        with Image.open(io.BytesIO(raw_up)) as up_im:
            assert up_im.mode == "RGB"
            assert up_im.getpixel((0, 0)) == (255, 255, 255)


def test_white_garment_and_thin_strap_dress_preserved_in_crop_only_and_rmbg3(tmp_path):
    # 1. White garment (246, 246, 246) on pure-white (255, 255, 255) background:
    #    crop_only trims only the pure-white outer margin and keeps 100% of the white dress intact.
    white_dress = Image.new("RGB", (300, 300), (255, 255, 255))
    for y in range(24, 276):
        for x in range(70, 230):
            white_dress.putpixel((x, y), (246, 246, 246))
    wd_buf = io.BytesIO()
    white_dress.save(wd_buf, format="PNG")
    wd_trimmed = auto_trim_ecommerce_borders(wd_buf.getvalue())
    with Image.open(io.BytesIO(wd_trimmed)) as out_wd:
        # Must preserve the full 252px vertical dress span (y=24..276) and 160px width (x=70..230).
        assert out_wd.height >= 252
        assert out_wd.width >= 160

    # 2. Thin-strap dress (two 2px dark straps starting at y=10 on a 400x300 white canvas):
    #    full-width border inspection without coarse subsampling stops immediately at y=10.
    strap_im = Image.new("RGB", (400, 300), (255, 255, 255))
    for y in range(10, 110):
        for x in (140, 141, 258, 259):
            strap_im.putpixel((x, y), (50, 50, 65))
    for y in range(110, 280):
        for x in range(110, 290):
            strap_im.putpixel((x, y), (90, 120, 190))
    st_buf = io.BytesIO()
    strap_im.save(st_buf, format="PNG")
    st_trimmed = auto_trim_ecommerce_borders(st_buf.getvalue())
    with Image.open(io.BytesIO(st_trimmed)) as out_st:
        # Top trim must NOT slice into the 2px straps starting at y=10 (height >= 270).
        assert out_st.height >= 270
        # Verify strap pixels survive near the top of the trimmed image.
        top_band = [
            out_st.getpixel((x, y))
            for y in range(min(15, out_st.height))
            for x in range(out_st.width)
        ]
        assert any(px[0] < 100 and px[1] < 100 for px in top_band)

    # 3. In rmbg3 mode, _clean_garment_image SKIPS auto_trim_ecommerce_borders completely and
    #    uploads the full upright RGB image (preserving full 400x300 size) to RMBG 3.0.
    strap_path = tmp_path / "thin_strap.png"
    strap_path.write_bytes(st_buf.getvalue())

    uploaded_sizes: list[tuple[int, int]] = []
    comfy = MagicMock()
    comfy.runtime = SimpleNamespace(http=MagicMock(), gpu_info=lambda: {"total_mib": 24576})
    comfy.io_out_dir = None

    def _capture_upload(fname, fpath):
        with Image.open(fpath) as up_im:
            uploaded_sizes.append(up_im.size)
        return fname

    def _fake_rmbg_exec(task, wf_arg, prompt_payload, **kwargs):
        out_p = Path(kwargs["output_dir"]) / "matte.png"
        Image.new("L", (400, 300), 255).save(out_p, format="PNG")
        return [{"path": str(out_p), "filename": out_p.name, "prompt_id": "rmbg-1"}]

    comfy._upload_input_file.side_effect = _capture_upload
    comfy._execute_single_prompt.side_effect = _fake_rmbg_exec
    runner = ColabOneFashionTryOnRunner(comfy)
    task = SimpleNamespace(check=lambda: None, note=lambda msg, level="info": None)
    runner._clean_garment_image(
        task,
        {"id": "fashion-tryon-h3", "name": "Fashion"},
        src_path=strap_path,
        label="服装正面主图",
        file_stem="garment_01",
        work_dir=tmp_path,
        garment_cleanup="rmbg3",
        garment_notes="",
        filenames={"rmbg3_dit": "d.sft", "rmbg3_clip": "c.sft", "rmbg3_vae": "v.sft"},
        seed=42,
        progress_range=(0.24, 0.37),
    )
    assert uploaded_sizes == [(400, 300)]


def test_upfront_input_validation_rejects_audio_and_corrupt_images_before_ensure_ready(tmp_path):
    from server.fashion_tryon import _prepare_opaque_rgb_upload

    raw = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    catalog = ComfyCatalog.model_validate(raw)
    wf = next(t.model_dump() for t in catalog.templates if t.id == "fashion-tryon-h3")

    good_png = tmp_path / "good.png"
    good_png.write_bytes(_make_png(64, 64, (120, 150, 200)))
    audio_wav = tmp_path / "voice.wav"
    audio_wav.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
    corrupt_png = tmp_path / "corrupt.png"
    corrupt_png.write_bytes(b"\x89PNG\r\n\x1a\nNOT_A_REAL_PNG_BODY")

    comfy = MagicMock()
    comfy.runtime = SimpleNamespace(http=MagicMock(), gpu_info=lambda: {"total_mib": 24576})
    runner = ColabOneFashionTryOnRunner(comfy)
    ensure_ready_calls: list[str] = []
    runner.ensure_ready = lambda *a, **kw: ensure_ready_calls.append("called")  # type: ignore[method-assign]

    task = SimpleNamespace(
        id="t-val",
        progress=0.0,
        outputs=[],
        lock=None,
        check=lambda: None,
        note=lambda msg, level="info": None,
    )
    req = WorkflowRunRequest(workflow_id="fashion-tryon-h3", overrides={}, inputs={})

    # Audio file in model slot rejected immediately before ensure_ready.
    with pytest.raises(ValueError, match="仅支持 PNG、JPEG 或 WebP"):
        runner.run(
            task,
            wf,
            req,
            [("1.image", "voice.wav", audio_wav), ("2.image", "good.png", good_png)],
        )
    assert ensure_ready_calls == []

    # Corrupt PNG in garment slot rejected immediately before ensure_ready.
    with pytest.raises(ValueError, match="损坏|无法解码"):
        runner.run(
            task,
            wf,
            req,
            [("1.image", "good.png", good_png), ("2.image", "corrupt.png", corrupt_png)],
        )
    assert ensure_ready_calls == []

    # Corrupt scene_ref_photo rejected immediately before ensure_ready.
    with pytest.raises(ValueError, match="损坏|无法解码"):
        runner.run(
            task,
            wf,
            req,
            [
                ("1.image", "good.png", good_png),
                ("2.image", "good.png", good_png),
                ("pipeline.scene_ref_photo", "corrupt.png", corrupt_png),
            ],
        )
    assert ensure_ready_calls == []

    # _prepare_opaque_rgb_upload must raise ValueError on corrupt images instead of passing raw bytes through.
    with pytest.raises(ValueError, match="损坏|无法解码"):
        _prepare_opaque_rgb_upload("corrupt.png", corrupt_png, stem="bad", work_dir=tmp_path)


def test_fashion_tryon_pack_routing_vram_eviction_finally_matte_fallback_io_cleanup_and_prompt_caps(
    tmp_path,
):
    raw = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    catalog = ComfyCatalog.model_validate(raw)
    wf = next(t.model_dump() for t in catalog.templates if t.id == "fashion-tryon-h3")
    store = ColabOneComfyWorkflowStore(tmp_path / "store_hard", builtin_templates=catalog.templates)

    # 1. ensure_ready routes through packs.ensure_pack(), restarts ComfyUI when pack/pip/sig changed,
    #    and calls _free_comfy_vram when already running with unchanged pack.
    events: list[str] = []
    comfy_r = MagicMock()
    comfy_r.base_url = "http://127.0.0.1:8188"
    comfy_r.is_running.return_value = True
    comfy_r._loaded_pack_signature = "old-dh-sig"
    comfy_r.lock = None
    comfy_r.packs = SimpleNamespace(
        check_preflight=lambda _wf: events.append("preflight"),
        ensure_pack=lambda task, wf_arg, hf_token="", progress_range=None: (
            events.append(f"ensure_pack:{len(wf_arg.get('models') or [])}") or True
        ),
        needs_pip_restart=lambda: False,
        active_pack_signature="new-fashion-sig",
    )
    comfy_r.stop_server.side_effect = lambda: events.append("stop_server")
    comfy_r.start_server.side_effect = lambda task: events.append("start_server")
    comfy_r.mark_native_pack_ready.side_effect = lambda wid: events.append(f"mark:{wid}")
    comfy_r.runtime = SimpleNamespace(
        gpu_info=lambda: {"total_mib": 24576},
        http=SimpleNamespace(post=lambda *a, **kw: (events.append("free") or SimpleNamespace(status_code=200))),
    )
    t_note: list[tuple[str, str]] = []
    task = SimpleNamespace(
        id="t-hard-1",
        progress=0.0,
        outputs=[],
        lock=None,
        check=lambda: None,
        note=lambda msg, level="info": t_note.append((str(msg), str(level))),
    )
    runner_r = ColabOneFashionTryOnRunner(comfy_r)
    runner_r.ensure_ready(task, wf, overrides={"pipeline.garment_cleanup": "crop_only"})
    assert events == ["preflight", "ensure_pack:6", "stop_server", "start_server", "mark:fashion-tryon-h3"]

    # Legacy stub lacking ensure_pack falls back to _ensure_models and calls /free on already-running server.
    events.clear()
    comfy_legacy = MagicMock()
    comfy_legacy.base_url = "http://127.0.0.1:8188"
    comfy_legacy.is_running.return_value = True
    comfy_legacy._loaded_pack_signature = ""
    comfy_legacy.lock = None
    comfy_legacy.packs = SimpleNamespace(
        check_preflight=lambda _wf: events.append("preflight"),
        _ensure_models=lambda task, models, hf_token="", progress_range=None: events.append(
            f"ensure_models:{len(models)}"
        ),
    )
    comfy_legacy.runtime = SimpleNamespace(
        gpu_info=lambda: {"total_mib": 24576},
        http=SimpleNamespace(post=lambda *a, **kw: (events.append("free") or SimpleNamespace(status_code=200))),
    )
    comfy_legacy.mark_native_pack_ready.side_effect = lambda wid: events.append(f"mark:{wid}")
    ColabOneFashionTryOnRunner(comfy_legacy).ensure_ready(
        task, wf, overrides={"pipeline.garment_cleanup": "crop_only"}
    )
    assert events == ["preflight", "ensure_models:6", "free", "mark:fashion-tryon-h3"]

    # 2. _free_comfy_vram logs warnings on non-2xx HTTP status and on exceptions.
    warn_notes: list[tuple[str, str]] = []
    warn_task = SimpleNamespace(
        check=lambda: None,
        note=lambda msg, level="info": warn_notes.append((str(msg), str(level))),
    )
    comfy_err = MagicMock()
    comfy_err.base_url = "http://127.0.0.1:8188"
    comfy_err.runtime = SimpleNamespace(
        http=SimpleNamespace(post=lambda *a, **kw: SimpleNamespace(status_code=503))
    )
    ColabOneFashionTryOnRunner(comfy_err)._free_comfy_vram(warn_task)
    assert any(lvl == "warning" and "503" in msg for msg, lvl in warn_notes)

    warn_notes.clear()
    comfy_err.runtime = SimpleNamespace(
        http=SimpleNamespace(post=lambda *a, **kw: (_ for _ in ()).throw(OSError("conn refused")))
    )
    ColabOneFashionTryOnRunner(comfy_err)._free_comfy_vram(warn_task)
    assert any(lvl == "warning" and "conn refused" in msg for msg, lvl in warn_notes)

    # 3. Stage 1 RMBG 3.0 calls /free BEFORE Stage 1 AND STILL calls /free in finally on failure.
    model_p = tmp_path / "m.png"
    garment_p = tmp_path / "g.png"
    model_p.write_bytes(_make_png(96, 128, (220, 200, 190)))
    garment_p.write_bytes(_make_png(96, 128, (100, 140, 210)))

    stage1_trace: list[str] = []
    comfy_abort = MagicMock()
    comfy_abort.base_url = "http://127.0.0.1:8188"
    comfy_abort.store = store
    comfy_abort.io_out_dir = None
    comfy_abort.is_running.return_value = True
    comfy_abort._loaded_pack_signature = ""
    comfy_abort.lock = None
    comfy_abort.packs = SimpleNamespace(
        check_preflight=lambda _wf: None,
        ensure_pack=lambda *a, **kw: False,
        needs_pip_restart=lambda: False,
        active_pack_signature="",
    )
    comfy_abort.runtime = SimpleNamespace(
        gpu_info=lambda: {"total_mib": 24576},
        http=SimpleNamespace(
            post=lambda url, **kw: (stage1_trace.append("free") or SimpleNamespace(status_code=200))
        ),
    )
    comfy_abort._upload_input_file.side_effect = lambda fn, fp: fn

    def _boom_rmbg(*a, **kw):
        stage1_trace.append("rmbg_boom")
        raise RuntimeError("simulated RMBG OOM")

    comfy_abort._execute_single_prompt.side_effect = _boom_rmbg
    with pytest.raises(RuntimeError, match="simulated RMBG OOM"):
        ColabOneFashionTryOnRunner(comfy_abort).run(
            task,
            wf,
            WorkflowRunRequest(
                workflow_id="fashion-tryon-h3",
                overrides={"pipeline.garment_cleanup": "rmbg3", "pipeline.shot_pack": "hero_1"},
                inputs={},
            ),
            [("1.image", "m.png", model_p), ("2.image", "g.png", garment_p)],
        )
    # Must have freed BEFORE rmbg_boom AND in finally AFTER rmbg_boom!
    boom_idx = stage1_trace.index("rmbg_boom")
    assert "free" in stage1_trace[:boom_idx]
    assert "free" in stage1_trace[boom_idx + 1 :]

    # 4. Corrupt RMBG matte falls back gracefully to prepared image AND io_out_dir files are cleaned up
    #    (while symlinks / outside files are never touched).
    io_out = tmp_path / "io_out"
    io_out.mkdir()
    outside_target = tmp_path / "keep_outside.png"
    outside_target.write_bytes(_make_png(32, 32, (10, 20, 30)))
    sub_dir = io_out / "sub"
    sub_dir.mkdir()
    rmbg_io_file = sub_dir / "rmbg_matte_temp.png"
    rmbg_io_file.write_bytes(b"corrupt-matte-bytes")
    shot_io_file = io_out / "shot_01_temp.png"
    shot_io_file.write_bytes(_make_png(96, 128, (150, 160, 170)))
    sym_io_file = io_out / "sym_outside.png"
    sym_io_file.symlink_to(outside_target)

    fallback_notes: list[tuple[str, str]] = []
    fb_task = SimpleNamespace(
        id="t-fb-1",
        progress=0.0,
        outputs=[],
        lock=None,
        check=lambda: None,
        note=lambda msg, level="info": fallback_notes.append((str(msg), str(level))),
    )
    comfy_fb = MagicMock()
    comfy_fb.base_url = "http://127.0.0.1:8188"
    comfy_fb.store = store
    comfy_fb.io_out_dir = io_out
    comfy_fb.is_running.return_value = True
    comfy_fb._loaded_pack_signature = ""
    comfy_fb.lock = None
    comfy_fb.packs = SimpleNamespace(
        check_preflight=lambda _wf: None,
        ensure_pack=lambda *a, **kw: False,
        needs_pip_restart=lambda: False,
        active_pack_signature="",
    )
    comfy_fb.runtime = SimpleNamespace(
        gpu_info=lambda: {"total_mib": 24576},
        http=SimpleNamespace(post=lambda *a, **kw: SimpleNamespace(status_code=200)),
    )
    comfy_fb._upload_input_file.side_effect = lambda fn, fp: fn

    call_n = [0]

    def _exec_corrupt_matte_then_ok(t, wf_arg, prompt_payload, **kwargs):
        call_n[0] += 1
        out_dir = Path(kwargs["output_dir"])
        if call_n[0] == 1:
            corrupt_matte = out_dir / "bad_matte.png"
            corrupt_matte.write_bytes(b"not-a-valid-png")
            return [
                {
                    "path": str(corrupt_matte),
                    "filename": "rmbg_matte_temp.png",
                    "subfolder": "sub",
                    "type": "output",
                    "prompt_id": "p-rmbg",
                }
            ]
        gen_png = out_dir / "good_shot.png"
        gen_png.write_bytes(_make_png(96, 128, (150, 160, 170)))
        return [
            {
                "path": str(gen_png),
                "filename": "shot_01_temp.png",
                "subfolder": "",
                "type": "output",
                "prompt_id": "p-shot",
            },
            {
                "path": str(gen_png),
                "filename": "sym_outside.png",
                "subfolder": "",
                "type": "output",
                "prompt_id": "p-shot",
            },
        ]

    comfy_fb._execute_single_prompt.side_effect = _exec_corrupt_matte_then_ok
    recs_fb = ColabOneFashionTryOnRunner(comfy_fb).run(
        fb_task,
        wf,
        WorkflowRunRequest(
            workflow_id="fashion-tryon-h3",
            overrides={"pipeline.garment_cleanup": "rmbg3", "pipeline.shot_pack": "hero_1"},
            inputs={},
        ),
        [("1.image", "m.png", model_p), ("2.image", "g.png", garment_p)],
    )
    assert len(recs_fb) == 1
    assert any(lvl == "warning" and "遮罩图像异常" in msg for msg, lvl in fallback_notes)
    assert not rmbg_io_file.exists()
    assert not shot_io_file.exists()
    assert sym_io_file.is_symlink()
    assert outside_target.is_file()

    # 5. Prompt length caps (2000 chars) on garment_notes, custom_style_prompt, and custom_pose_prompts.
    huge_notes = "N" * 5000
    huge_style = "S" * 5000
    huge_pose = "P" * 5000
    capped_shots = plan_colabone_fashion_shots({"pipeline.custom_pose_prompts": huge_pose})
    assert len(capped_shots) == 1
    assert "P" * 2000 in capped_shots[0]["prompt"]
    assert "P" * 2001 not in capped_shots[0]["prompt"]

    rmbg_wf = build_rmbg3_garment_matte_prompt(
        "g.png",
        rmbg3_dit="d.sft",
        rmbg3_clip="c.sft",
        rmbg3_vae="v.sft",
        garment_notes=huge_notes,
    )
    rmbg_instruction = json.loads(rmbg_wf["5"]["inputs"]["prompt"])["edit_instruction"]
    assert "N" * 2000 in rmbg_instruction
    assert "N" * 2001 not in rmbg_instruction

    tryon_prompt = build_minimax_h3_tryon_prompt_text(
        shot=capped_shots[0],
        ref_roles=[(1, "model"), (2, "garment_front")],
        scene_preset="studio_light_gray",
        garment_notes=huge_notes,
        custom_style_prompt=huge_style,
    )
    assert "N" * 2000 in tryon_prompt and "N" * 2001 not in tryon_prompt
    assert "S" * 2000 in tryon_prompt and "S" * 2001 not in tryon_prompt
    assert "POSE & COMPOSITION:" in tryon_prompt


def test_builtin_30_pose_catalog_and_mixed_pose_shots_queue(tmp_path):
    assert len(COLABONE_FASHION_BUILTIN_POSES) == 30
    assert len(COLABONE_FASHION_POSE_BY_ID) == 30
    categories = {p["category"] for p in COLABONE_FASHION_BUILTIN_POSES}
    assert categories == {"front", "side", "back", "dynamic", "seated", "detail", "kids"}
    for p in COLABONE_FASHION_BUILTIN_POSES:
        assert p["id"].startswith("pose_")
        assert p["view"] in {"front", "side", "back", "detail"}
        assert p["label"].strip()
        assert p["prompt"].strip()

    # Kids 4-shot quick pack works cleanly.
    kids_shots = plan_colabone_fashion_shots({"pipeline.shot_pack": "kids_4"})
    assert [s["id"] for s in kids_shots] == ["pose_27", "pose_28", "pose_29", "pose_30"]

    # Explicitly empty structured queue raises clear error.
    with pytest.raises(ValueError, match="出图姿势清单不能为空"):
        plan_colabone_fashion_shots({COLABONE_FASHION_POSE_SHOTS_KEY: "[]"})

    # Mixed queue: preset + reference (isolated) + reference (borrow lighting, back view) + text.
    ref1 = tmp_path / "street_walk.png"
    ref2 = tmp_path / "back_look.png"
    ref1.write_bytes(_make_png(48, 64, (110, 120, 130)))
    ref2.write_bytes(_make_png(48, 64, (130, 140, 150)))
    input_map = {
        "pipeline.pose_ref_1": ("street_walk.png", ref1),
        "pipeline.pose_ref_2": ("back_look.png", ref2),
    }
    mixed_spec = [
        {"kind": "preset", "preset_id": "pose_27"},
        {
            "kind": "reference",
            "slot_key": "pipeline.pose_ref_1",
            "view": "front",
            "note": "自然微笑看镜头",
            "borrow_scene_lighting": False,
        },
        {
            "kind": "reference",
            "slot_key": "pipeline.pose_ref_2",
            "view": "back",
            "note": "",
            "borrow_scene_lighting": True,
        },
        {
            "kind": "text",
            "prompt": "双手轻提裙摆微微歪头笑",
            "view": "front",
        },
        # Missing reference slot should be pruned gracefully when input_map is supplied.
        {
            "kind": "reference",
            "slot_key": "pipeline.pose_ref_6",
            "view": "auto",
            "borrow_scene_lighting": False,
        },
    ]
    planned = plan_colabone_fashion_shots(
        {COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(mixed_spec, ensure_ascii=False)},
        input_map=input_map,
    )
    assert len(planned) == 4
    assert planned[0]["kind"] == "preset" and planned[0]["filename_stem"].startswith("01_")
    assert planned[1]["kind"] == "reference" and planned[1]["pose_ref_slot"] == "pipeline.pose_ref_1"
    assert planned[1]["borrow_scene_lighting"] is False
    assert "自然微笑看镜头" in planned[1]["prompt"]
    assert planned[2]["kind"] == "reference" and planned[2]["view"] == "back"
    assert planned[2]["borrow_scene_lighting"] is True
    assert planned[3]["kind"] == "text" and planned[3]["filename_stem"].startswith("04_")

    # Hard cap at 12 shots.
    too_many = [{"kind": "preset", "preset_id": f"pose_{i}"} for i in range(1, 20)]
    capped = plan_colabone_fashion_shots(
        {COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(too_many)}
    )
    assert len(capped) == COLABONE_FASHION_MAX_POSE_SHOTS


def test_pose_ref_prompt_isolation_vs_lighting_borrow_and_runner_15_ref_budget(tmp_path):
    # Prompt isolation vs lighting borrowing clauses.
    shot_iso = {
        "view": "front",
        "prompt": "Match pose reference.",
    }
    p_iso = build_minimax_h3_tryon_prompt_text(
        shot=shot_iso,
        ref_roles=[(1, "pose_ref", "front"), (2, "hero", "front"), (3, "model", "front"), (4, "garment_front", "front")],
        scene_preset="studio_light_gray",
    )
    assert "<Picture 1>" in p_iso
    assert "<Subject 1>" in p_iso
    assert "completely discarded" in p_iso
    assert "light-gray matte cyclorama" in p_iso

    p_light = build_minimax_h3_tryon_prompt_text(
        shot={"view": "back", "prompt": "Match back pose and mood."},
        ref_roles=[(1, "pose_ref_lighting", "back"), (2, "hero", "front"), (3, "model", "front"), (4, "garment_back", "back")],
        scene_preset="studio_light_gray",
    )
    assert "lighting mood and scene ambiance" in p_light
    assert "rear bodice design" in p_light
    assert "adapted naturally to <Picture 1>" in p_light
    assert "light-gray matte cyclorama" not in p_light

    # Full runner test with max refs (6 models + 6 garments + 1 scene + 1 pose_ref + 1 hero = 15 <= 16).
    io_in = tmp_path / "io_in"
    io_out = tmp_path / "io_out"
    io_in.mkdir()
    io_out.mkdir()
    store = ColabOneComfyWorkflowStore(tmp_path / "store")
    raw_cat = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    wf = next(t for t in raw_cat["templates"] if t["id"] == "fashion-tryon-h3")

    resolved_inputs: list[tuple[str, str, Path]] = []
    for i, mkey in enumerate(COLABONE_FASHION_MODEL_SLOT_KEYS, 1):
        mp = tmp_path / f"m{i}.png"
        mp.write_bytes(_make_png(40, 60, (200, 180, 170)))
        resolved_inputs.append((mkey, f"m{i}.png", mp))
    for i, gkey in enumerate(COLABONE_FASHION_GARMENT_SLOT_KEYS, 1):
        gp = tmp_path / f"g{i}.png"
        gp.write_bytes(_make_png(40, 60, (120, 150, 210)))
        resolved_inputs.append((gkey, f"g{i}.png", gp))
    sp = tmp_path / "scene.png"
    sp.write_bytes(_make_png(40, 60, (235, 235, 235)))
    resolved_inputs.append(("pipeline.scene_ref_photo", "scene.png", sp))

    pr1 = tmp_path / "pose1.png"
    pr2 = tmp_path / "pose2.png"
    pr1.write_bytes(_make_png(40, 60, (90, 90, 100)))
    pr2.write_bytes(_make_png(40, 60, (80, 80, 95)))
    resolved_inputs.append(("pipeline.pose_ref_1", "pose1.png", pr1))
    resolved_inputs.append(("pipeline.pose_ref_2", "pose2.png", pr2))

    garment_roles = json.dumps(
        {
            "order": list(COLABONE_FASHION_GARMENT_SLOT_KEYS),
            "roles": {
                "2.image": "front",
                "pipeline.garment_photo_2": "front",
                "pipeline.garment_photo_3": "side",
                "pipeline.garment_photo_4": "flatlay",
                "pipeline.garment_photo_5": "detail",
                "pipeline.garment_photo_6": "back",
            },
        }
    )
    pose_shots = json.dumps(
        [
            {"kind": "reference", "slot_key": "pipeline.pose_ref_1", "view": "front", "borrow_scene_lighting": True},
            {"kind": "preset", "preset_id": "pose_1"},
            {"kind": "reference", "slot_key": "pipeline.pose_ref_2", "view": "back", "borrow_scene_lighting": False},
        ]
    )

    captured_graphs: list[dict] = []
    comfy = MagicMock()
    comfy.base_url = "http://127.0.0.1:8188"
    comfy.store = store
    comfy.io_in_dir = io_in
    comfy.io_out_dir = io_out
    comfy.is_running.return_value = True
    comfy._loaded_pack_signature = ""
    comfy.lock = None
    comfy.packs = SimpleNamespace(
        check_preflight=lambda _wf: None,
        ensure_pack=lambda *a, **kw: False,
        needs_pip_restart=lambda: False,
        active_pack_signature="",
    )
    comfy.runtime = SimpleNamespace(
        gpu_info=lambda: {"total_mib": 24576},
        http=SimpleNamespace(post=lambda *a, **kw: SimpleNamespace(status_code=200)),
    )

    def _upload(fn, fp):
        dst = io_in / fn
        dst.write_bytes(Path(fp).read_bytes())
        return fn

    comfy._upload_input_file.side_effect = _upload

    def _exec(t, wf_arg, prompt_payload, **kwargs):
        captured_graphs.append(prompt_payload)
        out_dir = Path(kwargs["output_dir"])
        out_png = out_dir / f"gen_{len(captured_graphs)}.png"
        out_png.write_bytes(_make_png(64, 96, (170, 175, 180)))
        return [{"path": str(out_png), "filename": out_png.name, "subfolder": "", "type": "output", "prompt_id": f"p{len(captured_graphs)}"}]

    comfy._execute_single_prompt.side_effect = _exec
    task = SimpleNamespace(
        id="t-pose-refs",
        progress=0.0,
        outputs=[],
        lock=None,
        check=lambda: None,
        note=lambda msg, level="info": None,
    )

    recs = ColabOneFashionTryOnRunner(comfy).run(
        task,
        wf,
        WorkflowRunRequest(
            workflow_id="fashion-tryon-h3",
            overrides={
                "pipeline.garment_cleanup": "off",
                "pipeline.garment_photo_roles": garment_roles,
                COLABONE_FASHION_POSE_SHOTS_KEY: pose_shots,
                "pipeline.anchor_hero_shot": True,
            },
            inputs={},
        ),
        resolved_inputs,
    )
    assert len(recs) == 3
    assert len(captured_graphs) == 3
    # Shot 1 had borrow_scene_lighting=True -> should NOT lock Hero Master for Shot 2,
    # and places pose_ref FIRST at <Picture 1> (node "10") as the primary pose canvas.
    shot1_cond = captured_graphs[0]["30"]["inputs"]
    shot2_cond = captured_graphs[1]["30"]["inputs"]
    shot3_cond = captured_graphs[2]["30"]["inputs"]
    assert captured_graphs[0]["10"]["inputs"]["image"] == "pose1.png"
    assert "lighting mood and scene ambiance" in shot1_cond["prompt"]
    assert "editorial fashion lookbook photograph" in shot1_cond["prompt"]
    assert "colabone_hero_master.png" not in json.dumps(captured_graphs[1])
    # Shot 2 (pose_1, front, no lighting borrow) anchors Hero Master for Shot 3 (back pose_ref_2).
    assert captured_graphs[2]["10"]["inputs"]["image"] == "pose2.png"
    assert "colabone_hero_master.png" in json.dumps(captured_graphs[2])
    assert "completely discarded" in shot3_cond["prompt"]
    assert "rear bodice design" in shot3_cond["prompt"]
    # Verify ref count never exceeds MiniMax-H3-Image's 16-ref limit.
    for graph in captured_graphs:
        ref_nodes = [k for k, v in graph.items() if v.get("class_type") == "LoadImage"]
        assert len(ref_nodes) <= 16
    # All temporary uploaded pose refs and hero anchor must be cleaned up.
    assert list(io_in.iterdir()) == []


def test_pose_view_word_boundaries_and_middot_label_sanitization(tmp_path):
    from server.fashion_tryon import (
        COLABONE_FASHION_POSE_SHOTS_KEY,
        _infer_pose_view_from_text,
    )

    # Word-boundary view inference must not misclassify unrelated substrings like rearrange/background/outside.
    assert _infer_pose_view_from_text("rearrange_pose.png") == "front"
    assert _infer_pose_view_from_text("white_background.png") == "front"
    assert _infer_pose_view_from_text("outside_walk.png") == "front"
    assert _infer_pose_view_from_text("pose_back.png") == "back"
    assert _infer_pose_view_from_text("studio_rear_view.png") == "back"
    assert _infer_pose_view_from_text("side_profile.png") == "side"
    assert _infer_pose_view_from_text("collar_closeup.png") == "detail"

    # Filenames containing middots must be sanitized in shot labels so progress i18n splits stay unambiguous.
    ref_p = tmp_path / "杂志 · 街拍.png"
    ref_p.write_bytes(_make_png(64, 64, (120, 130, 140)))
    shots = plan_colabone_fashion_shots(
        {
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [
                    {
                        "kind": "reference",
                        "slot_key": "pipeline.pose_ref_1",
                        "view": "auto",
                        "note": "",
                        "borrow_scene_lighting": False,
                    }
                ]
            )
        },
        input_map={"pipeline.pose_ref_1": ("杂志 · 街拍.png", ref_p)},
    )
    assert len(shots) == 1
    assert shots[0]["label"] == "参考姿势 · 杂志 街拍"
    assert shots[0]["label"].count("·") == 1

    # Non-string garbage fields inside pose_shots JSON must never stringify into prompt text.
    sanitized_shots = plan_colabone_fashion_shots(
        {
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [
                    {"kind": "text", "prompt": ["should", "ignore"], "view": 123},
                    {
                        "kind": "reference",
                        "slot_key": "pipeline.pose_ref_1",
                        "view": ["bad"],
                        "note": {"bad": True},
                        "borrow_scene_lighting": False,
                    },
                ]
            )
        },
        input_map={"pipeline.pose_ref_1": ("clean_ref.png", ref_p)},
    )
    assert len(sanitized_shots) == 1
    assert sanitized_shots[0]["pose_note"] == ""
    assert sanitized_shots[0]["view"] == "auto"
    assert "bad" not in sanitized_shots[0]["prompt"]


def test_pose_3d_planning_prompt_isolation_and_runner_flow(tmp_path):
    p3d_1 = tmp_path / "pose3d_1.png"
    p3d_1.write_bytes(_make_png(128, 160, (185, 180, 174)))
    p3d_2 = tmp_path / "pose3d_2.png"
    p3d_2.write_bytes(_make_png(128, 160, (180, 175, 168)))

    shots = plan_colabone_fashion_shots(
        {
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [
                    {
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_1",
                        "view": "front",
                        "note": "大笑，特别开心",
                        "label": "轻提裙摆 · 精调",
                        "pose_summary": "Full-body view, dynamic mid-air horizontal straddle split jump with both arms outstretched wide horizontally.",
                        "pose_data": {"version": 1, "bodyType": "female", "joints": {"head": [0, 0.2, 0]}},
                    },
                    {
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_12",
                        "view": "back",
                        "note": "",
                        "label": "回眸背面",
                    },
                    {
                        # Invalid slot key outside 1..12 must be ignored.
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_99",
                        "view": "front",
                    },
                ]
            )
        },
        input_map={
            "pipeline.pose_3d_1": ("pose3d_1.png", p3d_1),
            "pipeline.pose_3d_12": ("pose3d_2.png", p3d_2),
        },
    )
    assert len(shots) == 2
    assert shots[0]["kind"] == "pose3d"
    assert shots[0]["pose_3d_slot"] == "pipeline.pose_3d_1"
    assert shots[0]["view"] == "front"
    assert shots[0]["label"] == "3D 姿势 · 轻提裙摆 精调"
    assert shots[0]["label"].count("·") == 1
    assert "大笑，特别开心" in shots[0]["prompt"]
    assert "horizontal straddle split jump" in shots[0]["pose_summary"]
    assert "pose_data" not in shots[0]
    assert shots[1]["pose_3d_slot"] == "pipeline.pose_3d_12"
    assert shots[1]["view"] == "back"

    # Prompt builder uses native MiniMax-H3-Image <Subject N> pose-transfer architecture.
    prompt_3d = build_minimax_h3_tryon_prompt_text(
        shot=shots[0],
        ref_roles=[
            (1, "pose_3d", "front"),
            (2, "model", "front"),
            (3, "garment_front", "front"),
        ],
        scene_preset="studio_light_gray",
        garment_notes="",
        keep_accessories=False,
        styling_match="auto_match",
        color_fidelity="strict",
        custom_style_prompt="",
    )
    assert "<Picture 1>" in prompt_3d
    assert "<Subject 1>" in prompt_3d and "<Subject 2>" in prompt_3d and "<Subject 3>" in prompt_3d
    assert "individual finger and hand gestures" in prompt_3d
    assert "completely replaces the gray articulated 3D mannequin" in prompt_3d
    assert "horizontal straddle split jump" in prompt_3d
    assert "大笑，特别开心" in prompt_3d
    assert "drape, stretch, spread, and move dynamically" in prompt_3d

    # Full runner uploads pose_3d slots, anchors hero on front 3D shot, switches to garment_back on back 3D shot, and cleans up.
    model_p = tmp_path / "model.png"
    model_p.write_bytes(_make_png(128, 160, (220, 190, 170)))
    garment_front_p = tmp_path / "garment_front.png"
    garment_front_p.write_bytes(_make_png(128, 160, (40, 80, 140)))
    garment_back_p = tmp_path / "garment_back.png"
    garment_back_p.write_bytes(_make_png(128, 160, (35, 75, 135)))

    store = ColabOneComfyWorkflowStore(tmp_path / "store")
    io_in = tmp_path / "comfy_in"
    io_in.mkdir()
    captured_graphs: list[dict] = []

    def _fake_upload(fname: str, fpath: Path) -> str:
        dest = io_in / fname
        dest.write_bytes(fpath.read_bytes())
        return fname

    def _fake_exec(task, wf, graph, *, progress_range, segment_label, save_to_store, output_dir):
        captured_graphs.append(graph)
        out_p = output_dir / f"gen_{len(captured_graphs)}.png"
        out_p.write_bytes(_make_png(128, 160, (100, 120, 140)))
        return [{"path": str(out_p), "prompt_id": f"pid-{len(captured_graphs)}"}]

    comfy = SimpleNamespace(
        runtime=SimpleNamespace(),
        store=store,
        _upload_input_file=_fake_upload,
        _execute_single_prompt=_fake_exec,
        is_running=lambda: True,
        comfy_dir=tmp_path,
    )
    runner = ColabOneFashionTryOnRunner(comfy)
    runner.ensure_ready = MagicMock(
        return_value=(
            "int8",
            {
                "minimax_dit": "dit.safetensors",
                "minimax_clip": "clip.safetensors",
                "minimax_vae": "vae.safetensors",
            },
        )
    )
    runner._free_comfy_vram = MagicMock()
    runner._cleanup_comfy_io_inputs = MagicMock(
        side_effect=lambda names: [
            (io_in / n).unlink(missing_ok=True) for n in names
        ]
    )
    runner._cleanup_comfy_io_output = MagicMock()

    task = SimpleNamespace(
        id="task-pose3d",
        outputs=[],
        progress=0.0,
        lock=None,
        check=lambda: None,
        note=lambda msg, level="info": None,
    )
    wf = {"id": "fashion-tryon-h3", "name": "AI 模特换装棚拍"}
    req = WorkflowRunRequest(
        workflow_id="fashion-tryon-h3",
        overrides={
            "pipeline.garment_cleanup": "off",
            "pipeline.garment_photo_roles": json.dumps(
                {"order": ["2.image", "pipeline.garment_photo_2"], "roles": {"2.image": "front", "pipeline.garment_photo_2": "back"}}
            ),
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [
                    {"kind": "pose3d", "slot_key": "pipeline.pose_3d_1", "view": "front", "note": "轻提裙摆"},
                    {"kind": "pose3d", "slot_key": "pipeline.pose_3d_12", "view": "back", "note": "回眸"},
                ]
            ),
        },
        inputs={
            "1.image": "a" * 32,
            "2.image": "b" * 32,
            "pipeline.garment_photo_2": "c" * 32,
            "pipeline.pose_3d_1": "d" * 32,
            "pipeline.pose_3d_12": "e" * 32,
        },
    )
    records = runner.run(
        task,
        wf,
        req,
        [
            ("1.image", "model.png", model_p),
            ("2.image", "garment_front.png", garment_front_p),
            ("pipeline.garment_photo_2", "garment_back.png", garment_back_p),
            ("pipeline.pose_3d_1", "pose3d_1.png", p3d_1),
            ("pipeline.pose_3d_12", "pose3d_2.png", p3d_2),
        ],
    )
    assert len(records) == 2
    assert len(captured_graphs) == 2
    shot1_cond = next(
        v["inputs"]
        for v in captured_graphs[0].values()
        if v.get("class_type") == "MiniMaxH3ImageConditioning"
    )
    shot2_cond = next(
        v["inputs"]
        for v in captured_graphs[1].values()
        if v.get("class_type") == "MiniMaxH3ImageConditioning"
    )
    # Both 3D pose shots MUST place their 3D mannequin guide FIRST at <Picture 1> (node "10").
    assert captured_graphs[0]["10"]["inputs"]["image"] == "pose3d_1.png"
    assert captured_graphs[1]["10"]["inputs"]["image"] == "pose3d_2.png"
    assert "completely replaces the gray articulated 3D mannequin" in shot1_cond["prompt"]
    assert "completely replaces the gray articulated 3D mannequin" in shot2_cond["prompt"]
    assert "rear bodice design" in shot2_cond["prompt"]
    assert list(io_in.iterdir()) == []


def test_fashion_pose3d_label_sanitizes_control_chars_and_trailing_space():
    shots = plan_colabone_fashion_shots(
        {
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [
                    {
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_1",
                        "view": "front",
                        "label": "\x00\x07\x1b\x7f\u0085",
                    },
                    {
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_2",
                        "view": "front",
                        "label": "abcdefghijklmno pqrst",
                    },
                ]
            )
        },
        input_map={
            "pipeline.pose_3d_1": ("p1.png", Path("/tmp/p1.png")),
            "pipeline.pose_3d_2": ("p2.png", Path("/tmp/p2.png")),
        },
    )
    assert len(shots) == 2
    assert shots[0]["label"] == "3D 人偶姿势 1"
    assert shots[1]["label"] == "3D 姿势 · abcdefghijklmno"
    assert not shots[1]["label"].endswith(" ")


def test_pose_transfer_prompt_hygiene_view_routing_and_hero_anchor_policy(tmp_path):
    p3d_1 = tmp_path / "p3d_1.png"
    p3d_2 = tmp_path / "p3d_2.png"
    p3d_3 = tmp_path / "p3d_3.png"
    for p in (p3d_1, p3d_2, p3d_3):
        p.write_bytes(_make_png(96, 128, (180, 175, 170)))

    # 1. Auto-view inference from unambiguous pose_summary phrases without false positives on "behind the back" / "front-to-back split"
    planned = plan_colabone_fashion_shots(
        {
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [
                    {
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_1",
                        "view": "auto",
                        "note": "大笑。",
                        "pose_summary": "Full-body eye-level view, upright torso turned in a rear three-quarter back view away from the camera, standing stance.",
                    },
                    {
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_2",
                        "view": "auto",
                        "note": ["bad-non-string"],
                        "pose_summary": "Close-up eye-level view, upright torso facing directly forward, hands poised near face",
                    },
                    {
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_3",
                        "view": "auto",
                        "note": "自然微笑\n不要乱加背景",
                        "pose_summary": "Full-body view, wide front-to-back split with both hands clasped behind the back.",
                    },
                ]
            )
        },
        input_map={
            "pipeline.pose_3d_1": ("p3d_1.png", p3d_1),
            "pipeline.pose_3d_2": ("p3d_2.png", p3d_2),
            "pipeline.pose_3d_3": ("p3d_3.png", p3d_3),
        },
    )
    assert [s["view"] for s in planned] == ["back", "detail", "auto"]
    assert planned[1]["pose_note"] == ""
    assert "\n" not in planned[2]["pose_note"]
    assert "。" in planned[0]["prompt"] and "。." not in planned[0]["prompt"]
    assert planned[1]["prompt"].endswith(".")

    # 2. Prompt hygiene across pose_3d, pose_ref, pose_ref_lighting + scene_ref, back view, detail view, empty pose_summary, and empty model/garment guards
    for ref_role, view, summary, note, extra_refs in (
        (
            "pose_3d",
            "front",
            "Full-body view, dynamic split.",
            "",
            [],
        ),
        (
            "pose_3d",
            "detail",
            "Close-up eye-level view, face and shoulders",
            "甜美微笑。",
            [],
        ),
        (
            "pose_3d",
            "back",
            "",
            "",
            [(4, "hero", "front")],
        ),
        (
            "pose_ref_lighting",
            "front",
            "",
            "自然表情!",
            [(4, "scene_ref", "auto")],
        ),
    ):
        prompt = build_minimax_h3_tryon_prompt_text(
            shot={
                "kind": "pose3d" if ref_role == "pose_3d" else "reference",
                "view": view,
                "pose_summary": summary,
                "pose_note": note,
                "prompt": "fallback",
            },
            ref_roles=[
                (1, ref_role, view),
                (2, "model", "front"),
                (3, "garment_back" if view == "back" else "garment_front", view),
                *extra_refs,
            ],
            scene_preset="soft_daylight_outdoor",
            garment_notes="保留领口六颗水钻。",
            styling_match="keep_model_original",
            custom_style_prompt="Clean editorial tone.",
        )
        assert ".." not in prompt
        assert "。." not in prompt
        assert ", are completely replaced" not in prompt
        assert "set in Softly" not in prompt
        assert "\n" not in prompt
        if view == "detail":
            assert "original footwear" not in prompt
            assert "understated footwear" not in prompt
        if view == "back":
            assert "whenever the face is visible" in prompt
            assert "deferring all rear garment design strictly to <Subject 3>" in prompt
            assert "visibly executes the exact 3D posture" in prompt
        if ref_role == "pose_ref_lighting":
            assert "subtle studio backdrop surface texture" in prompt
            assert "supplies the clean setting" not in prompt

    # Direct caller with empty model_pics/garment_pics and back view without garment_back_pics never emits broken grammar
    sparse_prompt = build_minimax_h3_tryon_prompt_text(
        shot={"kind": "pose3d", "view": "back", "pose_summary": "", "pose_note": ""},
        ref_roles=[(1, "pose_3d", "back"), (2, "garment_front", "front")],
        scene_preset="studio_light_gray",
    )
    assert "shown in  is <Subject" not in sparse_prompt
    assert "without copying front-only chest embellishments onto the back" in sparse_prompt

    # 3. Runner Hero Master policy & monotonic <Picture N> -> <Subject N> ordering:
    #    - Extreme pose3d (split jump) does NOT anchor Hero Master.
    #    - Mixed [standing pose3d, preset pose_1, back pose3d] lets canonical preset pose_1 anchor Hero Master,
    #      and places hero_comfy_name AFTER model and garment refs on Shot 3 so <Picture N> aligns monotonically with <Subject N>.
    model_p = tmp_path / "model.png"
    gfront_p = tmp_path / "gfront.png"
    gback_p = tmp_path / "gback.png"
    for p, col in ((model_p, (220, 195, 180)), (gfront_p, (60, 100, 170)), (gback_p, (55, 95, 165))):
        p.write_bytes(_make_png(96, 128, col))

    def _run_sequence(shot_defs: list[dict]) -> list[dict]:
        store = ColabOneComfyWorkflowStore(tmp_path / f"store_{len(shot_defs)}_{shot_defs[0].get('slot_key', 'p')}")
        io_in = tmp_path / f"io_{len(shot_defs)}_{shot_defs[0].get('slot_key', 'p')}"
        io_in.mkdir(exist_ok=True)
        graphs: list[dict] = []

        def _up(fn: str, fp: Path) -> str:
            (io_in / fn).write_bytes(fp.read_bytes())
            return fn

        def _ex(t, wf, graph, **kwargs):
            graphs.append(graph)
            out_p = Path(kwargs["output_dir"]) / f"out_{len(graphs)}.png"
            out_p.write_bytes(_make_png(96, 128, (150, 160, 170)))
            return [{"path": str(out_p), "prompt_id": f"pid-{len(graphs)}"}]

        comfy = SimpleNamespace(
            runtime=SimpleNamespace(),
            store=store,
            _upload_input_file=_up,
            _execute_single_prompt=_ex,
            is_running=lambda: True,
            comfy_dir=tmp_path,
        )
        runner = ColabOneFashionTryOnRunner(comfy)
        runner.ensure_ready = MagicMock(
            return_value=("int8", {"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"})
        )
        runner._free_comfy_vram = MagicMock()
        runner._cleanup_comfy_io_inputs = MagicMock(
            side_effect=lambda names: [(io_in / n).unlink(missing_ok=True) for n in names]
        )
        runner._cleanup_comfy_io_output = MagicMock()
        task = SimpleNamespace(
            id="task-hero-policy",
            outputs=[],
            progress=0.0,
            lock=None,
            check=lambda: None,
            note=lambda msg, level="info": None,
        )
        runner.run(
            task,
            {"id": "fashion-tryon-h3", "name": "AI 模特换装棚拍"},
            WorkflowRunRequest(
                workflow_id="fashion-tryon-h3",
                overrides={
                    "pipeline.garment_cleanup": "off",
                    "pipeline.anchor_hero_shot": True,
                    "pipeline.garment_photo_roles": json.dumps(
                        {
                            "order": ["2.image", "pipeline.garment_photo_2"],
                            "roles": {"2.image": "front", "pipeline.garment_photo_2": "back"},
                        }
                    ),
                    COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(shot_defs),
                },
                inputs={},
            ),
            [
                ("1.image", "model.png", model_p),
                ("2.image", "gfront.png", gfront_p),
                ("pipeline.garment_photo_2", "gback.png", gback_p),
                ("pipeline.pose_3d_1", "p3d_1.png", p3d_1),
                ("pipeline.pose_3d_2", "p3d_2.png", p3d_2),
            ],
        )
        assert list(io_in.iterdir()) == []
        return graphs

    # Case A: Extreme split pose3d followed by standing pose3d -> Shot 1 must NOT anchor Shot 2
    extreme_graphs = _run_sequence(
        [
            {
                "kind": "pose3d",
                "slot_key": "pipeline.pose_3d_1",
                "view": "front",
                "pose_summary": "Full-body view, dynamic mid-air horizontal straddle split jump.",
            },
            {
                "kind": "pose3d",
                "slot_key": "pipeline.pose_3d_2",
                "view": "back",
                "pose_summary": "Full-body view, standing rear back view.",
            },
        ]
    )
    assert "colabone_hero_master.png" not in json.dumps(extreme_graphs[1])

    # Case B: Mixed [standing pose3d, canonical preset pose_1, back pose3d] -> Shot 1 defers Hero Master to Shot 2,
    #         and Shot 3 places pose3d at node "10", model at "11", garment_back at "12", hero at "13" (monotonic!).
    mixed_graphs = _run_sequence(
        [
            {
                "kind": "pose3d",
                "slot_key": "pipeline.pose_3d_1",
                "view": "front",
                "pose_summary": "Full-body eye-level view, natural upright standing stance.",
            },
            {"kind": "preset", "preset_id": "pose_1"},
            {
                "kind": "pose3d",
                "slot_key": "pipeline.pose_3d_2",
                "view": "back",
                "pose_summary": "Full-body eye-level view, turned in a rear back view.",
            },
        ]
    )
    assert "colabone_hero_master.png" not in json.dumps(mixed_graphs[1])
    shot3_images = [
        mixed_graphs[2][str(nid)]["inputs"]["image"]
        for nid in (10, 11, 12, 13)
        if str(nid) in mixed_graphs[2]
    ]
    assert shot3_images == ["p3d_2.png", "model.png", "gback.png", "colabone_hero_master.png"]
    shot3_prompt = mixed_graphs[2]["30"]["inputs"]["prompt"]
    # Verify <Picture 1..4> appear in strictly ascending order matching <Subject 1..4>
    assert shot3_prompt.index("<Picture 1>") < shot3_prompt.index("<Picture 2>") < shot3_prompt.index("<Picture 3>") < shot3_prompt.index("<Picture 4>")


def test_pediatric_hand_age_prompts_mannequin_override_and_rmbg_hardening():
    from server.fashion_tryon import (
        COLABONE_FASHION_MODEL_AUDIENCES,
        COLABONE_RMBG3_GARMENT_MATTE_INSTRUCTION,
        build_colabone_fashion_hand_age_guidance,
    )

    # All 7 canonical audiences produce distinct age-matched guidance
    seen_guides = set()
    for aud in COLABONE_FASHION_MODEL_AUDIENCES:
        g = build_colabone_fashion_hand_age_guidance(aud)
        assert g and g not in seen_guides
        seen_guides.add(g)

    # RMBG 3.0 matte instruction explicitly strips wooden mannequin limbs behind sheer tulle & fingers on hangers
    assert "wooden articulated mannequin neck, arms, wrists, and hands" in COLABONE_RMBG3_GARMENT_MATTE_INSTRUCTION
    assert "visible behind sheer tulle" in COLABONE_RMBG3_GARMENT_MATTE_INSTRUCTION
    assert "fingers holding hangers" in COLABONE_RMBG3_GARMENT_MATTE_INSTRUCTION

    # Standard preset shot decouples fabric micro-texture from soft child skin
    std_prompt = build_minimax_h3_tryon_prompt_text(
        shot={"id": "pose_1", "view": "front", "prompt": "Full-body front standing pose."},
        ref_roles=[(1, "model", "front"), (2, "garment_front", "front")],
        scene_preset="studio_light_gray",
        model_audience="kids_young",
    )
    assert "HAND & SKIN AGE PROPORTION LOCK" in std_prompt
    assert "petite, softly rounded child hands" in std_prompt
    assert "crisp micro-texture on fabrics, soft natural age-appropriate skin finish" in std_prompt
    assert "sharp micro-texture on fabrics and skin" not in std_prompt

    # Adult mannequin used on pediatric audience triggers explicit CRITICAL HAND & BODY SCALE OVERRIDE
    p3d_shots = plan_colabone_fashion_shots(
        {
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [
                    {
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_1",
                        "view": "detail",
                        "body_type": "female",
                        "pose_summary": "Medium close-up upper-body eye-level view, left hand resting near chin.",
                    }
                ]
            )
        }
    )
    assert p3d_shots[0]["pose_body_type"] == "female"
    p3d_prompt = build_minimax_h3_tryon_prompt_text(
        shot=p3d_shots[0],
        ref_roles=[
            (1, "pose_3d", "detail"),
            (2, "model", "front"),
            (3, "garment_front", "front"),
            (4, "hero", "front"),
        ],
        scene_preset="studio_light_gray",
        model_audience="kids_young",
    )
    assert "strictly discarding" in p3d_prompt
    assert "palm size, wrist thickness, and finger length proportions" in p3d_prompt
    assert "CRITICAL HAND & BODY SCALE OVERRIDE" in p3d_prompt
    assert "Strict camera framing override" in p3d_prompt


def test_closeup_pose3d_uses_upper_body_hero_anchor_crop(tmp_path):
    raw_catalog = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    wf = next(t for t in raw_catalog["templates"] if t["id"] == "fashion-tryon-h3")
    model_path = tmp_path / "model.png"
    garment_path = tmp_path / "garment.png"
    pose3d_path = tmp_path / "chin_closeup.png"
    model_path.write_bytes(_make_png(384, 512, (215, 195, 185)))
    garment_path.write_bytes(_make_png(384, 512, (120, 175, 225)))
    pose3d_path.write_bytes(_make_png(384, 512, (180, 180, 180)))

    captured_graphs = []
    uploaded_names = []

    class _MockComfy:
        def __init__(self):
            self.runtime = SimpleNamespace(gpu_info=lambda: {"total_mib": 81920})
            self.packs = SimpleNamespace(
                check_preflight=lambda _wf: None,
                ensure_pack=lambda _t, _w, **_kw: False,
                needs_pip_restart=lambda: False,
                active_pack_signature="sig",
            )
            self.lock = None
            self._loaded_pack_signature = "sig"
            self.io_in_dir = tmp_path / "io_in"
            self.io_out_dir = tmp_path / "io_out"
            self.io_in_dir.mkdir(exist_ok=True)
            self.io_out_dir.mkdir(exist_ok=True)
            self.store = SimpleNamespace(
                save_output_file=lambda **kw: {
                    "id": f"out_{len(captured_graphs)}",
                    "filename": kw["filename"],
                    "path": str(kw["src_path"]),
                }
            )

        def is_running(self):
            return True

        def free_memory(self, **_kw):
            return None

        def mark_native_pack_ready(self, _wf_id):
            return None

        def _upload_input_file(self, filename, src_path):
            uploaded_names.append(filename)
            dest = self.io_in_dir / filename
            dest.write_bytes(Path(src_path).read_bytes())
            return filename

        def _execute_single_prompt(self, _task, _wf, graph, **kw):
            captured_graphs.append(graph)
            out_path = Path(kw["output_dir"]) / f"gen_{len(captured_graphs)}.png"
            out_path.write_bytes(_make_png(384, 512, (150, 170, 210)))
            return [{"path": str(out_path), "filename": out_path.name, "prompt_id": f"p_{len(captured_graphs)}"}]

    comfy = _MockComfy()
    runner = ColabOneFashionTryOnRunner(comfy)
    task = SimpleNamespace(
        id="t_upper_crop",
        check=lambda: None,
        note=lambda *_a, **_kw: None,
        outputs=[],
        progress=0,
        lock=None,
    )
    req = WorkflowRunRequest(
        workflow_id=wf["id"],
        overrides={
            "pipeline.garment_cleanup": "off",
            "pipeline.model_audience": "kids_young",
            "pipeline.hand_proportion_guard": "off",
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [
                    {"kind": "preset", "preset_id": "pose_1"},
                    {
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_1",
                        "view": "detail",
                        "body_type": "toddler",
                        "pose_summary": "Medium close-up upper-body eye-level view, left hand touching chin.",
                    },
                ]
            ),
        },
    )
    runner.run(
        task,
        wf,
        req,
        [
            ("1.image", "model.png", model_path),
            ("2.image", "garment.png", garment_path),
            ("pipeline.pose_3d_1", "chin_closeup.png", pose3d_path),
        ],
    )
    assert len(captured_graphs) == 2
    assert "colabone_hero_master.png" in uploaded_names
    assert "colabone_hero_upper_anchor.png" in uploaded_names
    # Shot 2 (close-up pose3d) receives the upper-body crop instead of full-body hero master
    shot2_images = [
        captured_graphs[1][str(nid)]["inputs"]["image"]
        for nid in (10, 11, 12, 13)
        if str(nid) in captured_graphs[1]
    ]
    assert "colabone_hero_upper_anchor.png" in shot2_images
    assert "colabone_hero_master.png" not in shot2_images


def test_hand_proportion_guard_audit_stitch_face_lock_and_rollback(tmp_path):
    from PIL import Image
    from server.fashion_hand_guard import (
        ColabOneFaceDetection,
        ColabOneFashionHandGuard,
        ColabOneFashionHandInspector,
        build_colabone_hand_detection_from_landmarks,
        compute_colabone_hand_refine_crop_box,
        evaluate_colabone_hand_proportions,
        stitch_colabone_refined_hand_patch,
    )
    from server.runtime import ColabOneCancelledError

    def _make_hand_landmarks(cx: float, cy: float, palm_len: float, finger_len: float):
        # Minimal valid 21-point hand skeleton with wrist=0, middle_mcp=9, middle_pip=10, dip=11, tip=12
        pts = [(cx, cy)] * 21
        pts[0] = (cx, cy + palm_len)  # wrist
        pts[9] = (cx, cy)  # middle_mcp
        pts[10] = (cx, cy - finger_len * 0.45)
        pts[11] = (cx, cy - finger_len * 0.78)
        pts[12] = (cx, cy - finger_len)
        pts[4] = (cx - palm_len * 0.55, cy + palm_len * 0.15)
        pts[8] = (cx - palm_len * 0.25, cy - finger_len * 0.90)
        pts[16] = (cx + palm_len * 0.25, cy - finger_len * 0.88)
        pts[20] = (cx + palm_len * 0.48, cy - finger_len * 0.65)
        return pts

    face = ColabOneFaceDetection(bbox=(420.0, 100.0, 580.0, 280.0))  # 160x180 child face
    adult_like_hand = build_colabone_hand_detection_from_landmarks(
        _make_hand_landmarks(520.0, 520.0, palm_len=95.0, finger_len=98.0),
        handedness="right",
    )
    petite_child_hand = build_colabone_hand_detection_from_landmarks(
        _make_hand_landmarks(520.0, 520.0, palm_len=58.0, finger_len=44.0),
        handedness="right",
    )

    bad_audit = evaluate_colabone_hand_proportions(
        face,
        [adult_like_hand],
        image_size=(1000, 1300),
        model_audience="kids_young",
        guard_mode="auto",
        detector_backend="test",
    )
    assert len(bad_audit.flagged) == 1
    assert bad_audit.max_severity > 0.3
    assert any("oversized_hand_vs_face" in r for r in bad_audit.flagged[0].reasons)
    assert any("elongated_fingers" in r for r in bad_audit.flagged[0].reasons)

    good_audit = evaluate_colabone_hand_proportions(
        face,
        [petite_child_hand],
        image_size=(1000, 1300),
        model_audience="kids_young",
        guard_mode="auto",
        detector_backend="test",
    )
    assert len(good_audit.flagged) == 0

    # BlazeFace calibration + rotation-invariance check:
    # A normal 4-year-old child hand (~0.80x BlazeFace box height, finger/palm ~0.76) rotated 45 deg
    # must have identical anatomical_area to the upright hand and ZERO false positives.
    import math

    upright_normal_pts = _make_hand_landmarks(520.0, 520.0, palm_len=82.0, finger_len=62.0)
    cos45 = math.cos(math.radians(45.0))
    sin45 = math.sin(math.radians(45.0))
    rotated_normal_pts = [
        (
            520.0 + (x - 520.0) * cos45 - (y - 520.0) * sin45,
            520.0 + (x - 520.0) * sin45 + (y - 520.0) * cos45,
        )
        for x, y in upright_normal_pts
    ]
    upright_normal_hand = build_colabone_hand_detection_from_landmarks(upright_normal_pts)
    rotated_normal_hand = build_colabone_hand_detection_from_landmarks(rotated_normal_pts)
    assert upright_normal_hand.anatomical_area > 0.0
    assert abs(upright_normal_hand.anatomical_area - rotated_normal_hand.anatomical_area) < 1e-4
    assert abs(upright_normal_hand.hand_len - rotated_normal_hand.hand_len) < 1e-4
    # Axis-aligned padded bbox area varies with rotation and inflates >2x over true hand polygon,
    # whereas anatomical_area and hand_len remain strictly rotation-invariant.
    assert abs(rotated_normal_hand.area - upright_normal_hand.area) > 100.0
    assert upright_normal_hand.area > upright_normal_hand.anatomical_area * 2.0
    tilted_audit = evaluate_colabone_hand_proportions(
        face,
        [upright_normal_hand, rotated_normal_hand],
        image_size=(1000, 1300),
        model_audience="kids_young",
        guard_mode="auto",
        detector_backend="test",
    )
    assert len(tilted_audit.flagged) == 0

    # Foreshortened palm check: when a normal child hand angles its palm away from the camera
    # (palm_len foreshortens to 45 px while knuckle-line palm_width stays 72 px and fingers stay 58 px),
    # palm_width stabilizes finger_to_palm so perspective foreshortening never causes false positives.
    foreshortened_pts = _make_hand_landmarks(520.0, 520.0, palm_len=45.0, finger_len=58.0)
    foreshortened_pts[5] = (520.0 - 36.0, 520.0)
    foreshortened_pts[17] = (520.0 + 36.0, 520.0)
    foreshortened_hand = build_colabone_hand_detection_from_landmarks(foreshortened_pts)
    assert foreshortened_hand.palm_width == pytest.approx(72.0)
    foreshortened_audit = evaluate_colabone_hand_proportions(
        None,
        [foreshortened_hand],
        image_size=(1000, 1300),
        model_audience="kids_young",
        guard_mode="auto",
        detector_backend="test",
    )
    assert len(foreshortened_audit.flagged) == 0

    # Corrupt NaN landmarks and degenerate crop boxes must fail safely without exceptions.
    nan_hand = build_colabone_hand_detection_from_landmarks([(float("nan"), 10.0)] * 21)
    assert nan_hand.area == 0.0
    safe_base = Image.new("RGB", (100, 100), (10, 20, 30))
    safe_stitched = stitch_colabone_refined_hand_patch(
        safe_base, safe_base, (50, 50, 50, 50), (40.0, 40.0, 60.0, 60.0)
    )
    assert safe_stitched.getpixel((50, 50)) == (10, 20, 30)

    # Stitch test: face pixels remain 100% untouched even when hand is right below chin,
    # outer perimeter stays original, and hand center picks up refined pixels.
    base_img = Image.new("RGB", (600, 800), (80, 120, 180))
    # Paint distinctive face area (220..380, 100..260) bright magenta
    for y in range(100, 260):
        for x in range(220, 380):
            base_img.putpixel((x, y), (240, 20, 200))
    near_chin_hand_bbox = (260.0, 262.0, 340.0, 352.0)
    near_face_bbox = (220.0, 100.0, 380.0, 260.0)
    crop_box = compute_colabone_hand_refine_crop_box(base_img.size, near_chin_hand_bbox)
    refined_patch = Image.new("RGB", (512, 512), (220, 185, 165))
    stitched = stitch_colabone_refined_hand_patch(
        base_img,
        refined_patch,
        crop_box,
        near_chin_hand_bbox,
        face_bbox=near_face_bbox,
    )
    # Center of face must remain byte-for-byte identical
    assert stitched.getpixel((300, 180)) == (240, 20, 200)
    assert stitched.getpixel((250, 150)) == (240, 20, 200)
    # Corner of crop perimeter must remain byte-for-byte identical (zero rectangular seam)
    assert stitched.getpixel((crop_box[0], crop_box[1])) == base_img.getpixel((crop_box[0], crop_box[1]))
    # Center of hand must be modified toward refined patch
    assert stitched.getpixel((300, 307)) != base_img.getpixel((300, 307))

    # End-to-end guard test 1: improves -> accepts stitched result
    shot_path = tmp_path / "shot.png"
    shot_path.write_bytes(_make_png(1000, 1300, (120, 140, 180)))

    class _FakeComfy:
        def __init__(self, work_root: Path):
            self.io_in_dir = work_root / "in"
            self.io_out_dir = work_root / "out"
            self.io_in_dir.mkdir(exist_ok=True)
            self.io_out_dir.mkdir(exist_ok=True)
            self.calls = 0

        def _upload_input_file(self, filename, src_path):
            dest = self.io_in_dir / filename
            dest.write_bytes(Path(src_path).read_bytes())
            return filename

        def _execute_single_prompt(self, _task, _wf, _graph, **kw):
            self.calls += 1
            out = Path(kw["output_dir"]) / f"refined_patch_{self.calls}.png"
            out.write_bytes(_make_png(1024, 1024, (190, 160, 145)))
            return [{"path": str(out), "filename": out.name}]

    def _detector_improves(path: Path):
        if "stitched" in path.name:
            return face, [petite_child_hand], "mock"
        return face, [adult_like_hand], "mock"

    fake_comfy = _FakeComfy(tmp_path)
    guard_ok = ColabOneFashionHandGuard(
        fake_comfy,
        inspector=ColabOneFashionHandInspector(allow_download=False, detector_fn=_detector_improves),
    )
    notes = []
    task_ok = SimpleNamespace(check=lambda: None, note=lambda m, *_a: notes.append(m))
    outcome_ok = guard_ok.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_7", "view": "detail", "label": "托腮特写"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
        primary_model_comfy_name="model.png",
    )
    assert outcome_ok.refined_count == 1
    assert outcome_ok.rolled_back_count == 0
    assert outcome_ok.image_path != shot_path
    assert outcome_ok.final_flagged == 0
    assert fake_comfy.calls == 1
    # Temp uploaded crop must be cleaned from io_in_dir
    assert list(fake_comfy.io_in_dir.iterdir()) == []

    # End-to-end guard test 2: refinement does NOT improve -> rolls back automatically to original!
    def _detector_no_improve(_path: Path):
        return face, [adult_like_hand], "mock"

    guard_rb = ColabOneFashionHandGuard(
        fake_comfy,
        inspector=ColabOneFashionHandInspector(allow_download=False, detector_fn=_detector_no_improve),
    )
    outcome_rb = guard_rb.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_8", "view": "front", "label": "正面"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
    )
    assert outcome_rb.refined_count == 0
    assert outcome_rb.rolled_back_count == 1
    assert outcome_rb.image_path == shot_path

    # End-to-end guard test 2b: accidental hand erasure (0 hands detected after edit) must ALSO roll back!
    def _detector_erases_hand(path: Path):
        if "stitched" in path.name:
            return face, [], "mock"
        return face, [adult_like_hand], "mock"

    guard_erase = ColabOneFashionHandGuard(
        fake_comfy,
        inspector=ColabOneFashionHandInspector(allow_download=False, detector_fn=_detector_erases_hand),
    )
    outcome_erase = guard_erase.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_8b", "view": "front", "label": "正面"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
    )
    assert outcome_erase.refined_count == 0
    assert outcome_erase.rolled_back_count == 1
    assert outcome_erase.image_path == shot_path

    # End-to-end guard test 2c (Colleague Finding #1): Two nearby hands where refinement erases
    # target hand A while untouched healthy hand B stays inside the old search radius -> MUST roll back
    # (1-to-1 hand correspondence forbids borrowing bystander hand B's 0.0 severity!).
    nearby_healthy_left = build_colabone_hand_detection_from_landmarks(
        _make_hand_landmarks(575.0, 520.0, palm_len=56.0, finger_len=42.0),
        handedness="left",
    )

    def _detector_erases_target_keeps_nearby_bystander(path: Path):
        if "stitched" in path.name:
            return face, [nearby_healthy_left], "mock"
        return face, [adult_like_hand, nearby_healthy_left], "mock"

    guard_bystander = ColabOneFashionHandGuard(
        fake_comfy,
        inspector=ColabOneFashionHandInspector(
            allow_download=False,
            detector_fn=_detector_erases_target_keeps_nearby_bystander,
        ),
    )
    outcome_bystander = guard_bystander.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_8c", "view": "front", "label": "近邻双手防抹手"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
    )
    assert outcome_bystander.refined_count == 0
    assert outcome_bystander.rolled_back_count == 1
    assert outcome_bystander.image_path == shot_path

    # End-to-end guard test 2d (Colleague Finding #1b): Refinement fixes target hand A but degrades
    # bystander hand B into an oversized adult hand -> MUST roll back!
    degraded_bystander_left = build_colabone_hand_detection_from_landmarks(
        _make_hand_landmarks(575.0, 520.0, palm_len=96.0, finger_len=96.0),
        handedness="left",
    )

    def _detector_degrades_bystander(path: Path):
        if "stitched" in path.name:
            return face, [petite_child_hand, degraded_bystander_left], "mock"
        return face, [adult_like_hand, nearby_healthy_left], "mock"

    guard_degrade = ColabOneFashionHandGuard(
        fake_comfy,
        inspector=ColabOneFashionHandInspector(
            allow_download=False, detector_fn=_detector_degrades_bystander
        ),
    )
    outcome_degrade = guard_degrade.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_8d", "view": "front", "label": "旁手防劣化"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
    )
    assert outcome_degrade.refined_count == 0
    assert outcome_degrade.rolled_back_count == 1
    assert outcome_degrade.image_path == shot_path

    # End-to-end guard test 2e (Colleague Finding #2): Hand flagged ONLY for oversized_hand_vs_face
    # (normal finger/palm ratio ~0.75); post-refinement re-audit misses face (after_face=None) while
    # hand stays oversized -> MUST reuse locked reference face box and roll back instead of scoring 0.0!
    oversized_only_hand = build_colabone_hand_detection_from_landmarks(
        _make_hand_landmarks(520.0, 520.0, palm_len=120.0, finger_len=90.0),
        handedness="right",
    )

    def _detector_misses_face_after_edit(path: Path):
        if "stitched" in path.name:
            return None, [oversized_only_hand], "mock"
        return face, [oversized_only_hand], "mock"

    guard_face_miss = ColabOneFashionHandGuard(
        fake_comfy,
        inspector=ColabOneFashionHandInspector(
            allow_download=False, detector_fn=_detector_misses_face_after_edit
        ),
    )
    outcome_face_miss = guard_face_miss.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_8e", "view": "front", "label": "人脸漏检防误判"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
    )
    assert outcome_face_miss.refined_count == 0
    assert outcome_face_miss.rolled_back_count == 1
    assert outcome_face_miss.image_path == shot_path

    # End-to-end guard test 2e-2 (Colleague Round-2 Finding #3): Slight BlazeFace box enlargement
    # (+12% height, inside old 0.80-1.25 band) with UNCHANGED hand size must NOT fake improvement;
    # unified reference face denominator keeps before/after strictly comparable and rolls back!
    small_face = ColabOneFaceDetection(bbox=(450.0, 100.0, 550.0, 200.0))  # 100x100
    jittered_larger_face = ColabOneFaceDetection(bbox=(444.0, 94.0, 556.0, 206.0))  # 112x112
    borderline_oversized_hand = build_colabone_hand_detection_from_landmarks(
        _make_hand_landmarks(520.0, 520.0, palm_len=58.0, finger_len=44.0),  # hand_len=102 -> 1.02 > 0.94
        handedness="right",
    )

    def _detector_face_jitter_no_hand_change(path: Path):
        if "stitched" in path.name:
            return jittered_larger_face, [borderline_oversized_hand], "mock"
        return small_face, [borderline_oversized_hand], "mock"

    guard_face_jitter = ColabOneFashionHandGuard(
        fake_comfy,
        inspector=ColabOneFashionHandInspector(
            allow_download=False, detector_fn=_detector_face_jitter_no_hand_change
        ),
    )
    outcome_face_jitter = guard_face_jitter.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_8e2", "view": "front", "label": "人脸框抖动防虚假改善"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
    )
    assert outcome_face_jitter.refined_count == 0
    assert outcome_face_jitter.rolled_back_count == 1
    assert outcome_face_jitter.image_path == shot_path

    # End-to-end guard test 2e-3 (Colleague Round-2 Finding #2): Refinement fixes target hand and keeps
    # bystander hand intact, BUT hallucinates an extra 3rd hand inside the edited crop -> MUST roll back!
    hallucinated_third_hand = build_colabone_hand_detection_from_landmarks(
        _make_hand_landmarks(470.0, 540.0, palm_len=48.0, finger_len=36.0),
        handedness="right",
    )

    def _detector_hallucinates_extra_hand(path: Path):
        if "stitched" in path.name:
            return face, [petite_child_hand, nearby_healthy_left, hallucinated_third_hand], "mock"
        return face, [adult_like_hand, nearby_healthy_left], "mock"

    guard_extra_hand = ColabOneFashionHandGuard(
        fake_comfy,
        inspector=ColabOneFashionHandInspector(
            allow_download=False, detector_fn=_detector_hallucinates_extra_hand
        ),
    )
    outcome_extra_hand = guard_extra_hand.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_8e3", "view": "front", "label": "多手幻觉回滚"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
    )
    assert outcome_extra_hand.refined_count == 0
    assert outcome_extra_hand.rolled_back_count == 1
    assert outcome_extra_hand.image_path == shot_path

    # End-to-end guard test 2f (Colleague Finding #3 + Round-3 SocketIO Timeout Regression):
    # Exercise REAL local 127.0.0.1 HTTP sockets (zero external network!) to verify:
    # 1. A >0.6s mid-stream network pause completes cleanly without poisoning CPython SocketIO.
    # 2. Cancelling during a stalled stream shuts down the real TCP socket in <1.5s, cleans up
    #    temp files, and leaves init state / retry cooldown untouched.
    # 3. A transient download failure applies retry cooldown WITHOUT permanently setting _tasks_failed,
    #    and recovers cleanly once the cooldown elapses.
    # 4. Cancelling during mediapipe pip subprocess terminates the child cleanly.
    import http.server as _http_server
    import os as _os
    import subprocess as _subprocess
    import sys as _sys
    import threading as _threading
    import time as _time
    import zipfile as _zipfile

    # Build structurally valid test payloads (> 12 KB): a real ZIP for .task and a real TFL3 FlatBuffer for .tflite.
    task_zip_buf = io.BytesIO()
    with _zipfile.ZipFile(task_zip_buf, "w", compression=_zipfile.ZIP_STORED) as zf:
        zf.writestr("hand_detector.tflite", b"\x18\x00\x00\x00TFL3" + b"H" * 16384)
    valid_task_bytes = task_zip_buf.getvalue()
    valid_tflite_bytes = b"\x18\x00\x00\x00TFL3" + b"F" * 16384

    server_mode = {"mode": "pause"}
    server_hits = {"count": 0}

    class _LoopbackAssetHandler(_http_server.BaseHTTPRequestHandler):
        def do_GET(self):
            server_hits["count"] += 1
            mode = server_mode["mode"]
            if mode == "fail_503":
                self.send_response(503)
                self.end_headers()
                return
            payload = valid_tflite_bytes if self.path.endswith(".tflite") else valid_task_bytes
            split_at = len(payload) // 2
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            try:
                if mode == "truncated_after_10kb":
                    # Declare full Content-Length (>16 KB), write >10 KB, then prematurely close connection!
                    self.wfile.write(payload[:12288])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                self.wfile.write(payload[:split_at])
                self.wfile.flush()
                if mode == "pause":
                    # Pause > 0.5s mid-body: previously poisoned SocketIO._timeout_occurred!
                    _time.sleep(0.65)
                    self.wfile.write(payload[split_at:])
                    self.wfile.flush()
                elif mode == "stall":
                    # Hold connection open so cancellation must actively shut down the TCP socket.
                    _time.sleep(10.0)
            except OSError:
                pass

        def log_message(self, *_args):
            return None

    httpd = _http_server.ThreadingHTTPServer(("127.0.0.1", 0), _LoopbackAssetHandler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    srv_thread = _threading.Thread(target=httpd.serve_forever, daemon=True)
    srv_thread.start()

    old_no_proxy = _os.environ.get("NO_PROXY")
    old_no_proxy_lo = _os.environ.get("no_proxy")
    _os.environ["NO_PROXY"] = "127.0.0.1,localhost"
    _os.environ["no_proxy"] = "127.0.0.1,localhost"
    try:
        task_url = f"http://127.0.0.1:{port}/hand_landmarker.task"
        face_url = f"http://127.0.0.1:{port}/blaze_face_short_range.tflite"
        cancel_inspector = ColabOneFashionHandInspector(
            models_dir=tmp_path / "mp_loopback",
            allow_download=True,
            allow_auto_pip=True,
        )

        # (1) Real >0.6s mid-stream pause succeeds cleanly!
        server_mode["mode"] = "pause"
        downloaded = cancel_inspector._ensure_model_asset(
            "hand_landmarker.task", task_url, cancel_check=lambda: None
        )
        assert downloaded is not None and downloaded.is_file()
        assert downloaded.stat().st_size == len(valid_task_bytes)
        assert cancel_inspector._tasks_failed is False

        # (2) Real stalled socket + cancellation aborts promptly (< 2.0s) and cleans tmp file.
        server_mode["mode"] = "stall"
        cancel_started = _time.monotonic()

        def _cancel_after_200ms():
            if _time.monotonic() - cancel_started >= 0.2:
                raise ColabOneCancelledError("stop_dl")

        with pytest.raises(ColabOneCancelledError):
            cancel_inspector._ensure_model_asset(
                "blaze_face_short_range.tflite",
                face_url,
                cancel_check=_cancel_after_200ms,
            )
        assert (_time.monotonic() - cancel_started) < 2.0
        assert cancel_inspector._tasks_failed is False
        assert "blaze_face_short_range.tflite" not in cancel_inspector._asset_retry_after
        mp_cache = tmp_path / "mp_loopback" / "colabone_hand_guard"
        assert not list(mp_cache.glob("*.tmp.*"))

        # (3) Truncated download (>10 KB transferred, shorter than declared Content-Length) must be
        # REJECTED (never committed to cache!) and recover cleanly once full file is served.
        server_mode["mode"] = "truncated_after_10kb"
        trunc_res = cancel_inspector._ensure_model_asset(
            "blaze_face_short_range.tflite", face_url, cancel_check=lambda: None
        )
        assert trunc_res is None
        assert not (mp_cache / "blaze_face_short_range.tflite").exists()
        assert not list(mp_cache.glob("*.tmp.*"))
        assert cancel_inspector._tasks_failed is False
        cancel_inspector._asset_retry_after.pop("blaze_face_short_range.tflite", None)

        # (4) Pre-existing corrupt cached .task file (>10 KB garbage) is evicted and re-downloaded cleanly.
        corrupt_task_path = mp_cache / "hand_landmarker.task"
        corrupt_task_path.write_bytes(b"CORRUPT_TRUNCATED_ZIP" * 1000)
        server_mode["mode"] = "pause"
        repaired_task = cancel_inspector._ensure_model_asset(
            "hand_landmarker.task", task_url, cancel_check=lambda: None
        )
        assert repaired_task is not None and repaired_task.stat().st_size == len(valid_task_bytes)

        # (5) Transient HTTP 503 failure sets cooldown WITHOUT poisoning _tasks_failed, and recovers!
        server_mode["mode"] = "fail_503"
        failed_path = cancel_inspector._ensure_model_asset(
            "blaze_face_short_range.tflite", face_url, cancel_check=lambda: None
        )
        assert failed_path is None
        assert cancel_inspector._tasks_failed is False
        assert "blaze_face_short_range.tflite" in cancel_inspector._asset_retry_after
        # Cooldown avoids hammering on immediate next shot
        hits_before_cooldown = server_hits["count"]
        assert (
            cancel_inspector._ensure_model_asset(
                "blaze_face_short_range.tflite", face_url, cancel_check=lambda: None
            )
            is None
        )
        assert server_hits["count"] == hits_before_cooldown
        # Once cooldown elapses and network recovers, retry succeeds cleanly!
        cancel_inspector._asset_retry_after["blaze_face_short_range.tflite"] = 0.0
        server_mode["mode"] = "pause"
        recovered = cancel_inspector._ensure_model_asset(
            "blaze_face_short_range.tflite", face_url, cancel_check=lambda: None
        )
        assert recovered is not None and recovered.is_file()
        assert recovered.stat().st_size == len(valid_tflite_bytes)
    finally:
        httpd.shutdown()
        httpd.server_close()
        if old_no_proxy is None:
            _os.environ.pop("NO_PROXY", None)
        else:
            _os.environ["NO_PROXY"] = old_no_proxy
        if old_no_proxy_lo is None:
            _os.environ.pop("no_proxy", None)
        else:
            _os.environ["no_proxy"] = old_no_proxy_lo

    # Mid-subprocess cancellation: spawn a sleeping child process and verify prompt termination.
    pip_checks = {"n": 0}

    def _cancel_while_pip_running():
        pip_checks["n"] += 1
        if pip_checks["n"] >= 4:
            raise ColabOneCancelledError("stop_pip")

    orig_popen = _subprocess.Popen
    spawned = []

    def _fake_pip_popen(_cmd, **kw):
        p = orig_popen([_sys.executable, "-c", "import time; time.sleep(30)"], **kw)
        spawned.append(p)
        return p

    import builtins as _builtins

    orig_import = _builtins.__import__

    def _block_mediapipe_import(name, *args, **kwargs):
        if name == "mediapipe":
            raise ImportError("no mediapipe")
        return orig_import(name, *args, **kwargs)

    try:
        _subprocess.Popen = _fake_pip_popen  # type: ignore[assignment]
        _builtins.__import__ = _block_mediapipe_import  # type: ignore[assignment]
        with pytest.raises(ColabOneCancelledError):
            cancel_inspector._load_mediapipe(cancel_check=_cancel_while_pip_running)
    finally:
        _subprocess.Popen = orig_popen  # type: ignore[assignment]
        _builtins.__import__ = orig_import  # type: ignore[assignment]
    assert len(spawned) == 1
    assert spawned[0].poll() is not None
    assert cancel_inspector._mp_checked is False
    assert cancel_inspector._pip_attempted is False

    # Boundary stitch test: hand touching the right image edge gets refined to the edge without leaving an unedited strip,
    # while interior left crop edge stays untouched.
    edge_base = Image.new("RGB", (500, 600), (70, 110, 170))
    edge_hand_bbox = (420.0, 260.0, 500.0, 350.0)
    edge_crop = compute_colabone_hand_refine_crop_box(edge_base.size, edge_hand_bbox)
    assert edge_crop[2] == 500
    edge_patch = Image.new("RGB", (512, 512), (215, 180, 155))
    edge_stitched = stitch_colabone_refined_hand_patch(edge_base, edge_patch, edge_crop, edge_hand_bbox)
    assert edge_stitched.getpixel((499, 305)) != edge_base.getpixel((499, 305))
    assert edge_stitched.getpixel((edge_crop[0], 305)) == edge_base.getpixel((edge_crop[0], 305))

    # End-to-end guard test 3b: 2 flagged hands resolved by pass #1 skip redundant pass #2;
    # and 2 separate hands each receive strictly monotonic progress_range slices.
    adult_hand_2 = build_colabone_hand_detection_from_landmarks(
        _make_hand_landmarks(620.0, 540.0, palm_len=92.0, finger_len=94.0),
        handedness="left",
    )
    petite_hand_2 = build_colabone_hand_detection_from_landmarks(
        _make_hand_landmarks(620.0, 540.0, palm_len=56.0, finger_len=42.0),
        handedness="left",
    )

    class _TrackingComfy(_FakeComfy):
        def __init__(self, work_root: Path):
            super().__init__(work_root)
            self.progress_ranges: list[tuple[float, float] | None] = []

        def _execute_single_prompt(self, _task, _wf, _graph, **kw):
            self.progress_ranges.append(kw.get("progress_range"))
            return super()._execute_single_prompt(_task, _wf, _graph, **kw)

    def _detector_pass1_fixes_both(path: Path):
        if "stitched" in path.name:
            return face, [petite_child_hand, petite_hand_2], "mock"
        return face, [adult_like_hand, adult_hand_2], "mock"

    track_skip = _TrackingComfy(tmp_path)
    guard_skip = ColabOneFashionHandGuard(
        track_skip,
        inspector=ColabOneFashionHandInspector(allow_download=False, detector_fn=_detector_pass1_fixes_both),
    )
    outcome_skip = guard_skip.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_9b", "view": "front", "label": "双手"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
        progress_range=(0.80, 0.90),
    )
    assert track_skip.calls == 1
    assert outcome_skip.refined_count == 1
    assert outcome_skip.final_flagged == 0

    def _detector_fixes_one_by_one(path: Path):
        if path.name.endswith("_1.png"):
            return face, [petite_child_hand, adult_hand_2], "mock"
        if path.name.endswith("_2.png"):
            return face, [petite_child_hand, petite_hand_2], "mock"
        return face, [adult_like_hand, adult_hand_2], "mock"

    track_two = _TrackingComfy(tmp_path)
    guard_two = ColabOneFashionHandGuard(
        track_two,
        inspector=ColabOneFashionHandInspector(allow_download=False, detector_fn=_detector_fixes_one_by_one),
    )
    outcome_two = guard_two.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_9c", "view": "front", "label": "双手分修"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
        progress_range=(0.80, 0.90),
    )
    assert track_two.calls == 2
    assert outcome_two.refined_count == 2
    assert track_two.progress_ranges[0] == pytest.approx((0.80, 0.8275))
    assert track_two.progress_ranges[1] == pytest.approx((0.85, 0.8775))

    # Effective pediatric audience inference: when model_audience is 'auto' but user explicitly authored
    # a toddler 3D mannequin, both prompt builder and hand refine prompt inherit young-child hand rules.
    from server.fashion_hand_guard import build_minimax_h3_hand_refine_prompt
    from server.fashion_tryon import (
        build_colabone_fashion_hand_age_guidance,
        plan_colabone_fashion_shots,
    )

    auto_toddler_guidance = build_colabone_fashion_hand_age_guidance(
        "auto", pose_body_type="toddler", is_pose3d=True
    )
    assert "3-6 year old child" in auto_toddler_guidance
    auto_toddler_refine = build_minimax_h3_hand_refine_prompt(
        "auto", bad_audit.flagged[0], pose_body_type="toddler"
    )
    assert "3-6 year old child" in auto_toddler_refine
    resolved_pref = plan_colabone_fashion_shots(
        {
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [
                    {
                        "kind": "pose3d",
                        "slot_key": "pipeline.pose_3d_1",
                        "view": "detail",
                        "body_type": "",
                        "pose_data": {"bodyType": "toddler"},
                    }
                ]
            )
        }
    )
    assert resolved_pref[0]["pose_body_type"] == "toddler"

    # End-to-end guard test 3: off mode skips cleanly; cancellation propagates immediately!
    outcome_off = guard_rb.maybe_refine_shot(
        task=task_ok,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "shot_9", "view": "front", "label": "正面"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="off",
    )
    assert outcome_off.detector_backend == "disabled"
    assert outcome_off.image_path == shot_path

    def _raise_cancel():
        raise ColabOneCancelledError("cancelled")

    task_cancel = SimpleNamespace(check=_raise_cancel, note=lambda *_a: None)
    with pytest.raises(ColabOneCancelledError):
        guard_rb.maybe_refine_shot(
            task=task_cancel,
            wf={"id": "fashion-tryon-h3", "name": "test"},
            shot={"id": "shot_10", "view": "front", "label": "正面"},
            image_path=shot_path,
            work_dir=tmp_path,
            filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
            model_audience="kids_young",
            guard_mode="auto",
        )


def test_hand_guard_task_validation_accepts_aligned_mediapipe_zip_and_rejects_corrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Official MediaPipe hand_landmarker.task starts with 00 00 PK\\x03\\x04 (2-byte preamble).
    Verify _is_valid_asset_file and _ensure_model_asset accept aligned valid ZIP bundles while
    still rejecting truncated or CRC-corrupted aligned bundles."""
    import io
    import random
    import threading
    import zipfile
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from server.fashion_hand_guard import ColabOneFashionHandInspector

    rng = random.Random(2026)
    payload_a = b"\x20\x00\x00\x00TFL3" + rng.randbytes(16_384)
    payload_b = b"\x20\x00\x00\x00TFL3" + rng.randbytes(16_384)

    # Case A: true zipalign-style MediaPipe .task bundle (2-byte leading alignment written
    # before entry 0 with absolute central directory offsets, ZIP_STORED for mmap).
    aligned_buf = io.BytesIO()
    aligned_buf.write(b"\x00\x00")
    with zipfile.ZipFile(aligned_buf, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("hand_detector.tflite", payload_a)
        zf.writestr("hand_landmarks_detector.tflite", payload_b)
    aligned_valid_bytes = aligned_buf.getvalue()
    assert len(aligned_valid_bytes) > 30_000
    assert aligned_valid_bytes[:6] == b"\x00\x00PK\x03\x04"

    valid_path = tmp_path / "hand_landmarker.task"
    valid_path.write_bytes(aligned_valid_bytes)
    assert ColabOneFashionHandInspector._is_valid_asset_file(
        "hand_landmarker.task", valid_path
    )

    # Case B: prepended-preamble ZIP (relative CD offsets shifted by 2-byte prefix, ZIP_DEFLATED).
    deflated_buf = io.BytesIO()
    with zipfile.ZipFile(deflated_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("hand_detector.tflite", payload_a)
        zf.writestr("hand_landmarks_detector.tflite", payload_b)
    prepended_valid_bytes = b"\x00\x00" + deflated_buf.getvalue()
    assert len(prepended_valid_bytes) > 30_000
    assert prepended_valid_bytes[:6] == b"\x00\x00PK\x03\x04"
    prepended_path = tmp_path / "hand_landmarker_prepended.task"
    prepended_path.write_bytes(prepended_valid_bytes)
    assert ColabOneFashionHandInspector._is_valid_asset_file(
        "hand_landmarker.task", prepended_path
    )

    # Truncated aligned ZIP (>10 KB, missing EOCD) must still be rejected.
    trunc_path = tmp_path / "hand_landmarker_trunc.task"
    trunc_path.write_bytes(aligned_valid_bytes[: max(11_000, len(aligned_valid_bytes) // 2)])
    assert not ColabOneFashionHandInspector._is_valid_asset_file(
        "hand_landmarker.task", trunc_path
    )

    # Bit-flipped payload inside aligned ZIP must fail CRC32 validation.
    corrupt_buf = bytearray(aligned_valid_bytes)
    corrupt_buf[len(corrupt_buf) // 3] ^= 0xFF
    corrupt_crc_path = tmp_path / "hand_landmarker_crc.task"
    corrupt_crc_path.write_bytes(bytes(corrupt_buf))
    assert not ColabOneFashionHandInspector._is_valid_asset_file(
        "hand_landmarker.task", corrupt_crc_path
    )

    # End-to-end download + cache reuse over loopback HTTP with aligned official format.
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    download_hits = 0

    class _AlignedTaskHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            nonlocal download_hits
            download_hits += 1
            self.send_response(200)
            self.send_header("Content-Length", str(len(aligned_valid_bytes)))
            self.end_headers()
            self.wfile.write(aligned_valid_bytes)

        def log_message(self, *_args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), _AlignedTaskHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        cache_dir = tmp_path / "cache"
        det = ColabOneFashionHandInspector(models_dir=cache_dir)
        url = f"http://127.0.0.1:{port}/hand_landmarker.task"
        p1 = det._ensure_model_asset("hand_landmarker.task", url)
        assert p1 is not None and p1.is_file()
        assert p1.read_bytes() == aligned_valid_bytes
        assert download_hits == 1
        # Second call reuses the valid aligned cache without deleting or re-downloading.
        p2 = det._ensure_model_asset("hand_landmarker.task", url)
        assert p2 == p1
        assert download_hits == 1
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=2.0)


def test_auto_model_reference_profile_infers_child_and_calibrates_pipeline(tmp_path: Path):
    """When model_audience='auto', backend anthropometrically infers pediatric tier and
    personalizes hand-to-face thresholds before generating Shot 1, bumps pediatric sampling
    steps to >=8, and enables mandatory pediatric baby-skin hand polish."""
    from server.fashion_hand_guard import (
        ColabOneFaceDetection,
        ColabOneFashionHandGuard,
        ColabOneFashionHandInspector,
        build_colabone_hand_detection_from_landmarks,
    )

    def _hanging_hand_pts(cx: float, wrist_y: float, palm_len: float, finger_len: float):
        pts = [(cx, wrist_y + palm_len)] * 21
        pts[0] = (cx, wrist_y)
        pts[9] = (cx, wrist_y + palm_len)
        pts[10] = (cx, wrist_y + palm_len + finger_len * 0.45)
        pts[11] = (cx, wrist_y + palm_len + finger_len * 0.78)
        pts[12] = (cx, wrist_y + palm_len + finger_len)
        pts[5] = (cx - palm_len * 0.40, wrist_y + palm_len)
        pts[17] = (cx + palm_len * 0.40, wrist_y + palm_len)
        pts[4] = (cx - palm_len * 0.50, wrist_y + palm_len * 0.85)
        pts[8] = (cx - palm_len * 0.25, wrist_y + palm_len + finger_len * 0.90)
        pts[16] = (cx + palm_len * 0.25, wrist_y + palm_len + finger_len * 0.88)
        pts[20] = (cx + palm_len * 0.45, wrist_y + palm_len + finger_len * 0.65)
        return pts

    model_img = tmp_path / "child_model.png"
    model_img.write_bytes(_make_png(1000, 1340, (215, 215, 218)))
    garment_img = tmp_path / "dress.png"
    garment_img.write_bytes(_make_png(800, 1000, (120, 175, 225)))

    # 4-year-old child (~5.35 heads tall, face_h=150, ankles at y=1210, hanging hands h2f=0.67)
    child_face = ColabOneFaceDetection(bbox=(425.0, 165.0, 575.0, 315.0))
    child_left_hand = build_colabone_hand_detection_from_landmarks(
        _hanging_hand_pts(370.0, 705.0, palm_len=56.0, finger_len=44.0), handedness="left"
    )
    child_right_hand = build_colabone_hand_detection_from_landmarks(
        _hanging_hand_pts(630.0, 705.0, palm_len=56.0, finger_len=44.0), handedness="right"
    )

    # Case 1: PoseLandmarker full-body stature -> kids_young
    child_pose_lms = [(500.0, 500.0, 0.9)] * 33
    child_pose_lms[11] = (400.0, 380.0, 0.95)
    child_pose_lms[12] = (600.0, 380.0, 0.95)
    child_pose_lms[23] = (430.0, 725.0, 0.95)
    child_pose_lms[24] = (570.0, 725.0, 0.95)
    child_pose_lms[25] = (435.0, 955.0, 0.95)
    child_pose_lms[26] = (565.0, 955.0, 0.95)
    child_pose_lms[27] = (440.0, 1185.0, 0.95)
    child_pose_lms[28] = (560.0, 1185.0, 0.95)
    child_pose_lms[29] = (440.0, 1210.0, 0.95)
    child_pose_lms[30] = (560.0, 1210.0, 0.95)

    insp_pose = ColabOneFashionHandInspector(
        allow_download=False,
        detector_fn=lambda _p: (child_face, [child_left_hand, child_right_hand], "mock"),
        pose_detector_fn=lambda _p: (child_pose_lms, "mock_pose"),
    )
    prof_child = insp_pose.infer_model_reference_profile([model_img])
    assert prof_child.inferred_audience == "kids_young"
    assert prof_child.heads_tall is not None and 5.0 <= prof_child.heads_tall <= 5.7
    assert prof_child.ref_hand_to_face is not None and 0.62 <= prof_child.ref_hand_to_face <= 0.72

    # Case 2: Adult stature (7.7 heads tall) -> MUST stay 'auto' (zero false pediatric classification!)
    adult_face = ColabOneFaceDetection(bbox=(450.0, 120.0, 550.0, 220.0))  # 100x100
    adult_pose_lms = [(500.0, 500.0, 0.9)] * 33
    adult_pose_lms[11] = (370.0, 280.0, 0.95)
    adult_pose_lms[12] = (630.0, 280.0, 0.95)
    adult_pose_lms[23] = (410.0, 620.0, 0.95)
    adult_pose_lms[24] = (590.0, 620.0, 0.95)
    adult_pose_lms[25] = (425.0, 870.0, 0.95)
    adult_pose_lms[26] = (575.0, 870.0, 0.95)
    adult_pose_lms[27] = (440.0, 1110.0, 0.95)
    adult_pose_lms[28] = (560.0, 1110.0, 0.95)
    adult_pose_lms[29] = (440.0, 1140.0, 0.95)
    adult_pose_lms[30] = (560.0, 1140.0, 0.95)
    insp_adult = ColabOneFashionHandInspector(
        allow_download=False,
        detector_fn=lambda _p: (adult_face, [], "mock"),
        pose_detector_fn=lambda _p: (adult_pose_lms, "mock_pose"),
    )
    prof_adult = insp_adult.infer_model_reference_profile([model_img])
    assert prof_adult.inferred_audience == "auto"

    # Case 2b: Seated adult (knees pulled up near hip height, ankles high) -> MUST stay 'auto'
    seated_adult_lms = list(adult_pose_lms)
    seated_adult_lms[25] = (415.0, 635.0, 0.95)
    seated_adult_lms[26] = (585.0, 635.0, 0.95)
    seated_adult_lms[27] = (430.0, 820.0, 0.95)
    seated_adult_lms[28] = (570.0, 820.0, 0.95)
    seated_adult_lms[29] = (430.0, 835.0, 0.95)
    seated_adult_lms[30] = (570.0, 835.0, 0.95)
    insp_seated_adult = ColabOneFashionHandInspector(
        allow_download=False,
        detector_fn=lambda _p: (adult_face, [], "mock"),
        pose_detector_fn=lambda _p: (seated_adult_lms, "mock_pose"),
    )
    prof_seated_adult = insp_seated_adult.infer_model_reference_profile([model_img])
    assert prof_seated_adult.inferred_audience == "auto"
    assert prof_seated_adult.heads_tall is None

    # Case 2c: Waist-cropped adult portrait (extrapolated hips near bottom border >=96% height) -> MUST stay 'auto'
    waist_cropped_adult_lms = [(500.0, 1400.0, 0.1)] * 33
    waist_cropped_adult_lms[11] = (340.0, 520.0, 0.95)
    waist_cropped_adult_lms[12] = (660.0, 520.0, 0.95)
    waist_cropped_adult_lms[23] = (390.0, 1300.0, 0.85)  # 97% of 1340px -> cropped off edge!
    waist_cropped_adult_lms[24] = (610.0, 1300.0, 0.85)
    cropped_adult_face = ColabOneFaceDetection(bbox=(400.0, 200.0, 600.0, 420.0))  # 200x220
    insp_cropped_adult = ColabOneFashionHandInspector(
        allow_download=False,
        detector_fn=lambda _p: (cropped_adult_face, [], "mock"),
        pose_detector_fn=lambda _p: (waist_cropped_adult_lms, "mock_pose"),
    )
    prof_cropped_adult = insp_cropped_adult.infer_model_reference_profile([model_img])
    assert prof_cropped_adult.inferred_audience == "auto"
    assert prof_cropped_adult.torso_to_face is None

    # Visibility extractor handles visibility=None with presence fallback safely
    assert ColabOneFashionHandInspector._extract_pose_visibility(SimpleNamespace(visibility=None, presence=0.82)) == pytest.approx(0.82)
    assert ColabOneFashionHandInspector._extract_pose_visibility(SimpleNamespace(visibility=None, presence=None)) == pytest.approx(1.0)
    assert ColabOneFashionHandInspector._extract_pose_visibility(SimpleNamespace(visibility=0.0, presence=0.9)) == pytest.approx(0.0)

    # Case 3: Half-body portrait (no ankles) infers child via torso_to_face + shoulder_to_face
    half_pose_lms = list(child_pose_lms)
    for idx in (27, 28, 29, 30):
        half_pose_lms[idx] = (500.0, 1335.0, 0.1)
    insp_half = ColabOneFashionHandInspector(
        allow_download=False,
        detector_fn=lambda _p: (child_face, [], "mock"),
        pose_detector_fn=lambda _p: (half_pose_lms, "mock_pose"),
    )
    prof_half = insp_half.infer_model_reference_profile([model_img])
    assert prof_half.inferred_audience == "kids_young"

    # Case 4: Zero-pose fallback infers child via hanging hands wrist drop + small h2f
    insp_fallback = ColabOneFashionHandInspector(
        allow_download=False,
        detector_fn=lambda _p: (child_face, [child_left_hand, child_right_hand], "mock"),
    )
    prof_fallback = insp_fallback.infer_model_reference_profile([model_img])
    assert prof_fallback.inferred_audience == "kids_young"

    # Case 5: Full runner with model_audience='auto' auto-upgrades to kids_young, bumps steps to 8,
    # and runs mandatory pediatric baby-skin polish on healthy child hands!
    raw_catalog = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    wf = next(t for t in raw_catalog["templates"] if t["id"] == "fashion-tryon-h3")
    captured_graphs: list[dict] = []

    class _MockComfy:
        def __init__(self):
            self.runtime = SimpleNamespace(gpu_info=lambda: {"total_mib": 81920})
            self.packs = SimpleNamespace(
                check_preflight=lambda _wf: None,
                ensure_pack=lambda _t, _w, **_kw: False,
                needs_pip_restart=lambda: False,
                active_pack_signature="sig",
            )
            self.lock = None
            self._loaded_pack_signature = "sig"
            self.io_in_dir = tmp_path / "io_in"
            self.io_out_dir = tmp_path / "io_out"
            self.io_in_dir.mkdir(exist_ok=True)
            self.io_out_dir.mkdir(exist_ok=True)
            self.store = SimpleNamespace(
                save_output_file=lambda **kw: {
                    "id": f"out_{len(captured_graphs)}",
                    "filename": kw["filename"],
                    "path": str(kw["src_path"]),
                }
            )

        def is_running(self):
            return True

        def free_memory(self, **_kw):
            return None

        def mark_native_pack_ready(self, _wf_id):
            return None

        def _upload_input_file(self, filename, src_path):
            dest = self.io_in_dir / filename
            dest.write_bytes(Path(src_path).read_bytes())
            return filename

        def _execute_single_prompt(self, _task, _wf, graph, **kw):
            captured_graphs.append(graph)
            out_path = Path(kw["output_dir"]) / f"gen_{len(captured_graphs)}.png"
            out_path.write_bytes(_make_png(1000, 1340, (160, 185, 220)))
            return [{"path": str(out_path), "filename": out_path.name, "prompt_id": f"p_{len(captured_graphs)}"}]

    comfy = _MockComfy()
    runner = ColabOneFashionTryOnRunner(comfy)
    runner.hand_guard = ColabOneFashionHandGuard(comfy, inspector=insp_pose)
    notes: list[str] = []
    task = SimpleNamespace(
        id="t_auto_child",
        check=lambda: None,
        note=lambda m, *_a: notes.append(m),
        outputs=[],
        progress=0,
        lock=None,
    )
    req = WorkflowRunRequest(
        workflow_id=wf["id"],
        overrides={
            "pipeline.garment_cleanup": "off",
            "pipeline.model_audience": "auto",
            "pipeline.hand_proportion_guard": "auto",
            "pipeline.hand_refiner_engine": "colab_minimax",
            "pipeline.steps": 6,
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps([{"kind": "preset", "preset_id": "pose_1"}]),
        },
    )
    runner.run(
        task,
        wf,
        req,
        [("1.image", "child_model.png", model_img), ("2.image", "dress.png", garment_img)],
    )
    # 1 main generation + 2 pediatric baby-skin polish passes (both visible hands on the child shot!)
    assert len(captured_graphs) == 3
    main_prompt = captured_graphs[0]["30"]["inputs"]["prompt"]
    assert "3-6 year old child" in main_prompt
    assert "ZERO dark 1-2px contour outline halos" in main_prompt
    assert captured_graphs[0]["32"]["inputs"]["steps"] == 8
    # Both polish passes received 3 references: <Picture 1> crop, <Picture 2> full shot scale/skin ref, <Picture 3> model ref
    assert "images.image_2" in captured_graphs[1]["30"]["inputs"]
    assert "SKIN & EDGE QUALITY LOCK" in captured_graphs[1]["30"]["inputs"]["prompt"]
    assert any("小童（3-6 岁）" in n for n in notes)


def test_erasure_guided_hand_refine_sleeve_guard_hull_stitch_and_multi_attempt(tmp_path: Path):
    """Verify:
    1. Sleeve-cuff / side-view palm foreshortening on tiny healthy child hands does not false-flag.
    2. Erasure-guided input crop clears giant distal fingertips to surrounding garment tone while
       preserving wrist anchor and protected face pixels.
    3. Convex-hull landmark stitch covers diagonal fingertips at solid alpha=255 with zero face drift.
    4. Trivial -0.01 severity jitter is rejected and multi-attempt loop converges to clean child hand.
    """
    from PIL import Image
    from server.fashion_hand_guard import (
        ColabOneFaceDetection,
        ColabOneFashionHandGuard,
        ColabOneFashionHandInspector,
        build_colabone_hand_detection_from_landmarks,
        compute_colabone_hand_refine_crop_box,
        evaluate_colabone_hand_proportions,
        prepare_colabone_hand_refine_input_crop,
        stitch_colabone_refined_hand_patch,
    )

    def _diag_hand_pts(wx: float, wy: float, palm_len: float, finger_len: float):
        # Horizontal-diagonal hand extending right-downward (mirrors Shot 7 lower hand!)
        ux, uy = 0.94, 0.34
        px, py = -uy, ux
        pts = [(wx + ux * palm_len, wy + uy * palm_len)] * 21
        pts[0] = (wx, wy)
        pts[9] = (wx + ux * palm_len, wy + uy * palm_len)
        pts[10] = (wx + ux * (palm_len + finger_len * 0.45), wy + uy * (palm_len + finger_len * 0.45))
        pts[11] = (wx + ux * (palm_len + finger_len * 0.78), wy + uy * (palm_len + finger_len * 0.78))
        pts[12] = (wx + ux * (palm_len + finger_len), wy + uy * (palm_len + finger_len))
        pts[5] = (pts[9][0] - px * palm_len * 0.42, pts[9][1] - py * palm_len * 0.42)
        pts[17] = (pts[9][0] + px * palm_len * 0.42, pts[9][1] + py * palm_len * 0.42)
        pts[4] = (wx + ux * palm_len * 0.85 - px * palm_len * 0.55, wy + uy * palm_len * 0.85 - py * palm_len * 0.55)
        pts[8] = (pts[12][0] - px * palm_len * 0.35, pts[12][1] - py * palm_len * 0.35)
        pts[16] = (pts[12][0] + px * palm_len * 0.35, pts[12][1] + py * palm_len * 0.35)
        pts[20] = (pts[11][0] + px * palm_len * 0.52, pts[11][1] + py * palm_len * 0.52)
        return pts

    face = ColabOneFaceDetection(bbox=(420.0, 120.0, 580.0, 280.0))  # 160x160

    # 1. Sleeve-cuff false-positive guard: tiny healthy hand (hand_to_face ~0.64) whose wrist
    #    is covered by a long sleeve (short palm_len=46, side-view palm_width=34, finger_len=50 -> f2p=1.09)
    #    must NOT false-flag in kids_young mode!
    sleeve_pts = [(500.0, 620.0)] * 21
    sleeve_pts[0] = (500.0, 574.0)
    sleeve_pts[9] = (500.0, 620.0)
    sleeve_pts[10] = (500.0, 642.0)
    sleeve_pts[11] = (500.0, 658.0)
    sleeve_pts[12] = (500.0, 670.0)
    sleeve_pts[5] = (483.0, 620.0)
    sleeve_pts[17] = (517.0, 620.0)
    sleeve_pts[4] = (482.0, 632.0)
    sleeve_pts[8] = (490.0, 666.0)
    sleeve_pts[16] = (509.0, 665.0)
    sleeve_pts[20] = (516.0, 654.0)
    sleeve_hand = build_colabone_hand_detection_from_landmarks(sleeve_pts)
    sleeve_audit = evaluate_colabone_hand_proportions(
        face,
        [sleeve_hand],
        image_size=(1000, 1300),
        model_audience="kids_young",
        guard_mode="auto",
        detector_backend="mock",
    )
    assert len(sleeve_audit.flagged) == 0

    # 2. Erasure-guided crop clears bright-pink giant fingertips to surrounding blue dress color
    #    while preserving wrist pixels and face pixels.
    giant_hand = build_colabone_hand_detection_from_landmarks(
        _diag_hand_pts(440.0, 560.0, palm_len=115.0, finger_len=125.0), handedness="right"
    )
    base_im = Image.new("RGB", (1000, 1300), (110, 165, 225))  # blue dress background
    # Paint giant hand region bright peach-pink so erasure contrast is unmistakable
    from PIL import ImageDraw

    d = ImageDraw.Draw(base_im)
    tip_x, tip_y = giant_hand.landmarks[12]
    wrist_x, wrist_y = giant_hand.landmarks[0]
    d.ellipse((wrist_x - 25, wrist_y - 25, tip_x + 25, tip_y + 25), fill=(245, 190, 175))
    d.rectangle((wrist_x - 16, wrist_y - 16, wrist_x + 16, wrist_y + 16), fill=(65, 105, 160))  # sleeve cuff
    crop_box = compute_colabone_hand_refine_crop_box(base_im.size, giant_hand.bbox, scale_factor=3.4)
    erased_crop = prepare_colabone_hand_refine_input_crop(
        base_im, crop_box, giant_hand, face_bbox=face.bbox, erase_oversized=True
    )
    # Fingertip pixel inside erased crop must shift strongly from peach-pink toward blue dress tone
    rel_tip = (int(round(tip_x - crop_box[0])), int(round(tip_y - crop_box[1])))
    r_t, _g_t, b_t = erased_crop.getpixel(rel_tip)
    assert b_t > r_t  # surrounding blue dress color replaced giant pink fingertip!
    # Wrist anchor pixel stays close to sleeve cuff blue (preserved!)
    rel_wrist = (int(round(wrist_x - crop_box[0])), int(round(wrist_y - crop_box[1])))
    wr_r, wr_g, wr_b = erased_crop.getpixel(rel_wrist)
    assert wr_b > wr_r and wr_g < 150

    # 3. Landmark convex-hull stitch paints diagonal fingertip solidly from refined patch!
    refined_patch = Image.new("RGB", (512, 512), (110, 165, 225))
    stitched = stitch_colabone_refined_hand_patch(
        base_im,
        refined_patch,
        crop_box,
        giant_hand.bbox,
        face_bbox=face.bbox,
        hand_landmarks=giant_hand.landmarks,
    )
    st_r, _st_g, st_b = stitched.getpixel((int(round(tip_x)), int(round(tip_y))))
    assert st_b > st_r  # old giant pink fingertip 100% replaced by clean blue dress with zero ghosting!

    # 4. Multi-attempt convergence: Attempt 1 only reduces severity by tiny 0.02 jitter (rejected!),
    #    Attempt 2 shrinks cleanly to petite child hand (accepted!).
    barely_shrunk_hand = build_colabone_hand_detection_from_landmarks(
        _diag_hand_pts(440.0, 560.0, palm_len=113.0, finger_len=123.0), handedness="right"
    )
    petite_child_hand = build_colabone_hand_detection_from_landmarks(
        _diag_hand_pts(440.0, 560.0, palm_len=58.0, finger_len=45.0), handedness="right"
    )
    shot_path = tmp_path / "shot7.png"
    base_im.save(shot_path, format="PNG")

    class _MultiAttemptComfy:
        def __init__(self):
            self.io_in_dir = tmp_path / "m_in"
            self.io_out_dir = tmp_path / "m_out"
            self.io_in_dir.mkdir(exist_ok=True)
            self.io_out_dir.mkdir(exist_ok=True)
            self.calls = 0
            self.prompts: list[str] = []
            self.progress_ranges: list[tuple[float, float] | None] = []
            self.shotref_tip_rgb: list[tuple[int, int, int]] = []

        def _upload_input_file(self, filename, src_path):
            dest = self.io_in_dir / filename
            dest.write_bytes(Path(src_path).read_bytes())
            if "shotref" in filename:
                with Image.open(dest) as ref_im:
                    rw, rh = ref_im.size
                    sx = int(round(tip_x * rw / base_im.size[0]))
                    sy = int(round(tip_y * rh / base_im.size[1]))
                    self.shotref_tip_rgb.append(ref_im.getpixel((sx, sy)))
            return filename

        def _execute_single_prompt(self, _task, _wf, graph, **kw):
            self.calls += 1
            self.prompts.append(graph["30"]["inputs"]["prompt"])
            self.progress_ranges.append(kw.get("progress_range"))
            out = Path(kw["output_dir"]) / f"patch_{self.calls}.png"
            out.write_bytes(_make_png(1024, 1024, (110, 165, 225)))
            return [{"path": str(out), "filename": out.name}]

    def _detector_attempt2_converges(path: Path):
        if "_a2_" in path.name:
            return face, [petite_child_hand], "mock"
        if "stitched" in path.name:
            return face, [barely_shrunk_hand], "mock"
        return face, [giant_hand], "mock"

    mc = _MultiAttemptComfy()
    guard = ColabOneFashionHandGuard(
        mc,
        inspector=ColabOneFashionHandInspector(
            allow_download=False, detector_fn=_detector_attempt2_converges
        ),
    )
    notes: list[str] = []
    task = SimpleNamespace(check=lambda: None, note=lambda m, *_a: notes.append(m))
    outcome = guard.maybe_refine_shot(
        task=task,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "pose3d_7", "view": "detail", "label": "托腮半身特写", "pose_body_type": "female"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
        primary_model_comfy_name="model.png",
        progress_range=(0.80, 0.90),
        ref_hand_to_face=0.67,
        polish_pediatric_hands=True,
    )
    assert mc.calls == 2
    assert outcome.refined_count == 1
    assert outcome.rolled_back_count == 0
    assert outcome.final_flagged == 0
    assert "_a2_" in outcome.image_path.name
    assert "softly smoothed patch extending from the intact sleeve cuff" in mc.prompts[0]
    # Progress ranges across Attempt 1 -> Attempt 2 are strictly monotonic (never jump backwards)
    assert mc.progress_ranges[0] == pytest.approx((0.80, 0.855))
    assert mc.progress_ranges[1] == pytest.approx((0.855, 0.90))
    # <Picture 2> full-shot reference ALSO had the giant pink fingertip neutralized to surrounding blue dress!
    assert len(mc.shotref_tip_rgb) == 2
    assert all(b > r for r, _g, b in mc.shotref_tip_rgb)
    assert list(mc.io_in_dir.iterdir()) == []
    assert any("已验收" in n for n in notes)

    # 5. Pediatric skin-polish span-drift guard: even when face is absent (side profile where
    #    BlazeFace missed the face), a skin-polish pass that inflates the healthy hand by +30%
    #    must be rolled back automatically!
    inflated_hand = build_colabone_hand_detection_from_landmarks(
        _diag_hand_pts(440.0, 560.0, palm_len=78.0, finger_len=60.0), handedness="right"
    )

    def _detector_faceless_polish_inflates(path: Path):
        if "stitched" in path.name:
            return None, [inflated_hand], "mock"
        return None, [petite_child_hand], "mock"

    mc_polish = _MultiAttemptComfy()
    guard_polish = ColabOneFashionHandGuard(
        mc_polish,
        inspector=ColabOneFashionHandInspector(
            allow_download=False, detector_fn=_detector_faceless_polish_inflates
        ),
    )
    polish_notes: list[str] = []
    polish_outcome = guard_polish.maybe_refine_shot(
        task=SimpleNamespace(check=lambda: None, note=lambda m, *_a: polish_notes.append(m)),
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "side_profile", "view": "side", "label": "侧身"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={"minimax_dit": "d", "minimax_clip": "c", "minimax_vae": "v"},
        model_audience="kids_young",
        guard_mode="auto",
        polish_pediatric_hands=True,
    )
    assert polish_outcome.refined_count == 0
    assert polish_outcome.rolled_back_count == 1
    assert polish_outcome.image_path == shot_path
    assert any("已自动回滚" in n for n in polish_notes)


def test_flux2_dev_and_qwen_image_edit_2511_engines_and_local_name_isolation(tmp_path: Path):
    """Verify Scheme C engines (FLUX.2-dev 32B & Qwen-Image-Edit-2511):
    1. Exact pinned HF weights resolve cleanly across BF16 and INT8/FP8 tiers.
    2. flux2_vae local_name='flux2-dev-vae.safetensors' never collides with RMBG 3.0's flux2-vae.safetensors.
    3. Native ComfyUI v0.46.0 API graphs emit valid node schemas for FLUX.2-dev & Qwen-Image-Edit-2511.
    """
    from server.comfy_packs import ColabOneComfyPackManager
    from server.fashion_tryon import (
        build_flux2_dev_tryon_prompt_text,
        build_flux2_dev_tryon_workflow,
        build_qwen_image_edit_tryon_prompt_text,
        build_qwen_image_edit_tryon_workflow,
        resolve_colabone_fashion_tryon_engine,
        select_qwen_image_edit_references,
    )

    assert resolve_colabone_fashion_tryon_engine("flux2_dev") == "flux2_dev"
    assert resolve_colabone_fashion_tryon_engine("colab_flux2") == "flux2_dev"
    assert resolve_colabone_fashion_tryon_engine("qwen_edit_2511") == "qwen_edit_2511"
    assert resolve_colabone_fashion_tryon_engine("colab_qwen_edit") == "qwen_edit_2511"
    assert resolve_colabone_fashion_tryon_engine("unknown") == "minimax_h3"

    flux2_models, flux2_names = resolve_colabone_fashion_models(
        "bf16",
        garment_cleanup="rmbg3",
        tryon_engine="flux2_dev",
        hand_refiner_engine="colab_flux2",
    )
    # Zero extra downloads when main engine and hand refiner share FLUX.2-dev weights!
    assert len(flux2_models) == 6
    assert flux2_names["flux2_dit"] == "flux2_dev_fp8mixed.safetensors"
    assert flux2_names["flux2_clip"] == "mistral_3_small_flux2_bf16.safetensors"
    assert flux2_names["flux2_vae"] == "flux2-dev-vae.safetensors"
    assert flux2_names["rmbg3_vae"] == "flux2-vae.safetensors"

    # Secondary FLUX.2-dev hand refiner alongside MiniMax-H3 + RMBG 3.0 uses FP8 clip + isolated VAE local_name
    mm_f2_models, mm_f2_names = resolve_colabone_fashion_models(
        "bf16",
        garment_cleanup="rmbg3",
        tryon_engine="minimax_h3",
        hand_refiner_engine="colab_flux2",
    )
    assert len(mm_f2_models) == 9
    assert mm_f2_names["flux2_dit"] == "flux2_dev_fp8mixed.safetensors"
    assert mm_f2_names["flux2_clip"] == "mistral_3_small_flux2_fp8.safetensors"
    assert mm_f2_names["flux2_vae"] == "flux2-dev-vae.safetensors"
    assert mm_f2_names["rmbg3_vae"] == "flux2-vae.safetensors"

    # Verify ColabOneComfyPackManager._deduplicate_models accepts FLUX.2 VAE + RMBG 3.0 VAE together with zero collision!
    install_dir = tmp_path / "comfy"
    models_dir = tmp_path / "models"
    install_dir.mkdir(parents=True, exist_ok=True)
    models_dir.mkdir(parents=True, exist_ok=True)
    packs = ColabOneComfyPackManager(SimpleNamespace(root=tmp_path), install_dir, models_dir)
    deduped = packs._deduplicate_models(mm_f2_models)
    target_names = [target.name for _, target in deduped]
    assert "flux2-dev-vae.safetensors" in target_names
    assert "flux2-vae.safetensors" in target_names
    assert len(deduped) == 9

    qwen_models, qwen_names = resolve_colabone_fashion_models(
        "int8",
        garment_cleanup="off",
        tryon_engine="qwen_edit_2511",
        hand_refiner_engine="colab_qwen_edit",
    )
    # Zero extra downloads when main engine and hand refiner share Qwen-Image-Edit-2511 weights!
    assert len(qwen_models) == 3
    assert qwen_names["qwen_edit_dit"] == "qwen_image_edit_2511_int8_convrot.safetensors"
    assert qwen_names["qwen_edit_clip"] == "qwen_2.5_vl_7b_fp8_scaled.safetensors"
    assert qwen_names["qwen_edit_vae"] == "qwen_image_vae.safetensors"

    # Build native FLUX.2-dev multi-reference graph
    shot = {"id": "pose_1", "view": "front", "kind": "preset", "label": "正面", "prompt": "standing pose"}
    ref_roles = [(1, "model", "front"), (2, "garment_front", "front")]
    f2_prompt = build_flux2_dev_tryon_prompt_text(
        shot=shot, ref_roles=ref_roles, scene_preset="studio_light_gray", model_audience="kids_young"
    )
    assert "<Picture" not in f2_prompt
    assert "Reference Image 1" in f2_prompt
    assert "STRICTLY ONE person" in f2_prompt
    f2_graph = build_flux2_dev_tryon_workflow(
        reference_images=["m1.png", "g1.png"],
        prompt_text=f2_prompt,
        width=1728,
        height=2304,
        flux2_dit=flux2_names["flux2_dit"],
        flux2_clip=flux2_names["flux2_clip"],
        flux2_vae=flux2_names["flux2_vae"],
        steps=20,
        seed=99,
    )
    assert f2_graph["2"]["inputs"]["type"] == "flux2"
    assert f2_graph["60"]["class_type"] == "EmptyFlux2LatentImage"
    assert f2_graph["61"]["class_type"] == "Flux2Scheduler"
    assert f2_graph["65"]["class_type"] == "SamplerCustomAdvanced"
    ref_latent_nodes = [n for n in f2_graph.values() if n["class_type"] == "ReferenceLatent"]
    assert len(ref_latent_nodes) == 2

    # Build native Qwen-Image-Edit-2511 graph with strict solo-person guard:
    # 1. Pose-guided shot keeps [pose3d, hero, garment] (at most ONE person!)
    sel_imgs, sel_roles = select_qwen_image_edit_references(
        ["pose3d.png", "m1.png", "m2.png", "g1.png", "hero.png"],
        [
            (1, "pose_3d", "front"),
            (2, "model", "front"),
            (3, "model", "side"),
            (4, "garment_front", "front"),
            (5, "hero", "front"),
        ],
        shot_view="front",
    )
    assert sel_imgs == ["pose3d.png", "hero.png", "g1.png"]
    # 2. Shot 1 with 2 model photos + 1 garment MUST drop the 2nd model photo (never two girls!)
    shot1_imgs, shot1_roles = select_qwen_image_edit_references(
        ["m1.png", "m2.png", "g1.png"],
        [(1, "model", "front"), (2, "model", "side"), (3, "garment_front", "front")],
        shot_view="front",
    )
    assert shot1_imgs == ["m1.png", "g1.png"]
    assert sum(1 for _, role, _ in shot1_roles if role in ("hero", "model")) == 1
    # 3. Shots 2..6 with hero + model + garment + detail MUST drop raw model photo (never [hero, model]!)
    shot2_imgs, shot2_roles = select_qwen_image_edit_references(
        ["hero.png", "m1.png", "m2.png", "g1.png", "detail.png"],
        [
            (1, "hero", "front"),
            (2, "model", "front"),
            (3, "model", "side"),
            (4, "garment_front", "front"),
            (5, "garment_detail", "detail"),
        ],
        shot_view="side",
    )
    assert shot2_imgs == ["hero.png", "g1.png", "detail.png"]
    assert sum(1 for _, role, _ in shot2_roles if role in ("hero", "model")) == 1
    # 4. Back view with back model photo selects ONLY the back model + back garment
    back_imgs, back_roles = select_qwen_image_edit_references(
        ["hero.png", "m_front.png", "m_back.png", "g_back.png"],
        [
            (1, "hero", "front"),
            (2, "model", "front"),
            (3, "model", "back"),
            (4, "garment_back", "back"),
        ],
        shot_view="back",
    )
    assert back_imgs == ["m_back.png", "g_back.png"]
    assert sum(1 for _, role, _ in back_roles if role in ("hero", "model")) == 1

    q_prompt = build_qwen_image_edit_tryon_prompt_text(
        shot=shot, ref_roles=sel_roles, scene_preset="studio_light_gray", model_audience="kids_toddler"
    )
    assert "<Picture" not in q_prompt
    assert "<Subject" not in q_prompt
    assert " is ." not in q_prompt
    assert " of  wearing " not in q_prompt
    # Matches ComfyUI v0.47.0 TextEncodeQwenImageEditPlus native "Picture 1..3" tokens + solo subject lock!
    assert "Picture 1" in q_prompt
    assert "Picture 3" in q_prompt
    assert "SOLO SUBJECT LOCK" in q_prompt
    # Verify FLUX.2-dev prompt on a 3D pose-guided shot also emits clean natural English (no dangling <Subject> gaps)
    f2_pose_prompt = build_flux2_dev_tryon_prompt_text(
        shot={**shot, "kind": "pose3d", "pose_body_type": "female"},
        ref_roles=[(1, "pose_3d", "front"), (2, "model", "front"), (3, "garment_front", "front")],
        scene_preset="studio_light_gray",
        model_audience="kids_young",
    )
    assert "<Picture" not in f2_pose_prompt
    assert "<Subject" not in f2_pose_prompt
    assert " is ." not in f2_pose_prompt
    assert " of  wearing " not in f2_pose_prompt
    assert "Reference Image 1" in f2_pose_prompt
    assert "Reference Image 2" in f2_pose_prompt
    assert "Reference Image 3" in f2_pose_prompt
    q_graph = build_qwen_image_edit_tryon_workflow(
        reference_images=sel_imgs,
        prompt_text=q_prompt,
        width=1728,
        height=2304,
        qwen_edit_dit=qwen_names["qwen_edit_dit"],
        qwen_edit_clip=qwen_names["qwen_edit_clip"],
        qwen_edit_vae=qwen_names["qwen_edit_vae"],
        steps=28,
        seed=101,
    )
    assert q_graph["2"]["class_type"] == "ModelSamplingAuraFlow"
    assert q_graph["3"]["class_type"] == "CFGNorm"
    assert q_graph["20"]["class_type"] == "TextEncodeQwenImageEditPlus"
    assert q_graph["22"]["inputs"]["reference_latents_method"] == "index_timestep_zero"
    assert q_graph["24"]["class_type"] == "EmptySD3LatentImage"


def test_flux_fill_sota_hand_refiner_3d_prior_face_landmarker_back_view_stage3_and_scheme_b(
    tmp_path: Path,
):
    """Verify 2026 SOTA VLM hand refiner guarantees (FLUX.2-dev 32B & Qwen-Image-Edit-2511):
    1. FaceLandmarker catches tiara-immune oversized hands, adult-wide palms, crab-claw fingers,
       AND back-view long adult fingers (hand_to_face=0.69 + finger_to_palm=1.12 no longer slips!).
    2. Joint two-hand clustering merges nearby/touching hands + face into ONE square crop with a
       generous smooth oval/bridge DifferentialDiffusion mask (0 on face/border, 255 over both hands).
    3. Bilateral symmetry hard constraint + best-of-3 rejects one-child/one-adult outputs and weak
       jitter, accepting only symmetrically converged petite child hands.
    4. Shot-level bilateral symmetry guard rolls back separated-hand partial refinement if one hand
       succeeded while the other failed, preventing asymmetric mutant outputs.
    5. Native ComfyUI v0.47.0 FLUX.2-dev and Qwen-Image-Edit-2511 hand inpaint graphs, back-view
       mandatory refinement, Stage-3 single VRAM swap (and zero swap when main engine matches!),
       and Scheme B ('api_openai') audit-only metadata emission.
    """
    from PIL import Image
    from server.fashion_hand_guard import (
        ColabOneFaceDetection,
        ColabOneFashionHandGuard,
        ColabOneFashionHandInspector,
        build_colabone_hand_detection_from_landmarks,
        compute_colabone_hand_asymmetry,
        compute_colabone_sota_hand_crop_box,
        compute_colabone_sota_render_size,
        evaluate_colabone_hand_proportions,
        group_colabone_hands_for_joint_refine,
        prepare_colabone_sota_hand_inpaint_inputs,
        resolve_colabone_hand_refiner_engine,
        stitch_colabone_refined_hands_patch,
    )

    assert resolve_colabone_hand_refiner_engine(None) == "colab_qwen_edit"
    assert resolve_colabone_hand_refiner_engine("colab_flux_fill") == "colab_qwen_edit"
    assert resolve_colabone_hand_refiner_engine("colab_qwen_edit") == "colab_qwen_edit"
    assert resolve_colabone_hand_refiner_engine("colab_flux2") == "colab_flux2"
    assert resolve_colabone_hand_refiner_engine("api_openai") == "api_openai"

    def _clean_hand(wx: float, wy: float, palm_len: float, palm_w: float, finger_len: float):
        pts = [(wx, wy)] * 21
        pts[0] = (wx, wy)
        pts[1] = (wx - palm_w * 0.45, wy - palm_len * 0.35)
        pts[2] = (wx - palm_w * 0.65, wy - palm_len * 0.65)
        pts[3] = (wx - palm_w * 0.78, wy - palm_len * 0.90)
        pts[4] = (wx - palm_w * 0.85, wy - palm_len * 1.10)
        for base, x_off, f_scale in ((5, -0.48, 0.92), (9, -0.14, 1.0), (13, 0.20, 0.94), (17, 0.50, 0.76)):
            mx = wx + palm_w * x_off
            my = wy - palm_len
            pts[base] = (mx, my)
            pts[base + 1] = (mx, my - finger_len * f_scale * 0.40)
            pts[base + 2] = (mx, my - finger_len * f_scale * 0.72)
            pts[base + 3] = (mx, my - finger_len * f_scale)
        return pts

    # 1a. FaceLandmarker catches wide adult palm & oversized hand
    lm_face = ColabOneFaceDetection(bbox=(400.0, 120.0, 560.0, 340.0), source="face_landmarker")  # 160w x 220h
    waving_adult_hand = build_colabone_hand_detection_from_landmarks(
        _clean_hand(660.0, 420.0, palm_len=100.0, palm_w=110.0, finger_len=82.0),
        handedness="left",
    )
    audit_wide = evaluate_colabone_hand_proportions(
        lm_face, [waving_adult_hand], image_size=(1024, 1360), model_audience="kids_toddler", guard_mode="auto"
    )
    assert len(audit_wide.flagged) == 1
    assert any(r.startswith("oversized_hand_vs_face") for r in audit_wide.flagged[0].reasons)
    assert any(r.startswith("wide_palm_vs_face") for r in audit_wide.flagged[0].reasons)

    # 1b. Back-view long-finger bug fix: hand_to_face ~0.71 + finger_to_palm=1.11 MUST be flagged!
    back_long_hand = build_colabone_hand_detection_from_landmarks(
        _clean_hand(500.0, 760.0, palm_len=74.0, palm_w=64.0, finger_len=83.0),  # f2p = 1.11, h2f ~ 0.71
        handedness="right",
    )
    audit_back_long = evaluate_colabone_hand_proportions(
        lm_face, [back_long_hand], image_size=(1024, 1360), model_audience="kids_young", guard_mode="auto"
    )
    assert len(audit_back_long.flagged) == 1
    assert any(r.startswith("elongated_fingers") for r in audit_back_long.flagged[0].reasons)
    assert audit_back_long.flagged[0].severity >= 0.20

    # 1b2. Long-sleeve wrist-occlusion false-alarm regression fix (Dec 2 Shots 3 & 4):
    #      compact hanging child hand with sleeve covering upper palm (h2f ~0.73, a2f ~0.23, f2p ~1.03)
    #      MUST NOT trigger false-positive elongated_fingers alarms in auto mode!
    narrow_sleeve_hand = build_colabone_hand_detection_from_landmarks(
        _clean_hand(500.0, 760.0, palm_len=78.0, palm_w=46.0, finger_len=80.0),  # h2f~0.72, a2f~0.19, f2p=1.03
        handedness="right",
    )
    audit_narrow_sleeve = evaluate_colabone_hand_proportions(
        lm_face, [narrow_sleeve_hand], image_size=(1024, 1360), model_audience="kids_young", guard_mode="auto"
    )
    assert len(audit_narrow_sleeve.flagged) == 0

    # 1b3. Aspect-adaptive 3:4 portrait face-contextual crop (Dec 2 Shot 5 half-body close-up 1728x2304):
    #      Old 1:1 square limit dropped the face (2050px > 1728px); new aspect-adaptive crop MUST
    #      include BOTH the child's face AND both hands with non-square 16-aligned portrait render size!
    shot5_face = (648.0, 240.0, 1080.0, 660.0)
    shot5_hands = [(580.0, 1660.0, 880.0, 2080.0), (890.0, 1660.0, 1180.0, 2100.0)]
    s5_crop, s5_inc_face = compute_colabone_sota_hand_crop_box(
        (1728, 2304), shot5_hands, face_bbox=shot5_face
    )
    assert s5_inc_face is True
    assert s5_crop[1] <= shot5_face[1] and s5_crop[3] >= shot5_hands[1][3]
    s5_rw, s5_rh = compute_colabone_sota_render_size(s5_crop)
    assert s5_rw % 32 == 0 and s5_rh % 32 == 0 and s5_rh > s5_rw

    # 1b4. Foreshortening safety guard: a heavily foreshortened camera-facing hand with tiny noisy
    #      wrist-to-knuckle projection (plen=7px vs palm_width=70px) MUST skip half-plane cuff clipping
    #      so palm pixels are NEVER accidentally sliced off by landmark jitter!
    foreshortened_pts = _clean_hand(500.0, 700.0, palm_len=7.0, palm_w=70.0, finger_len=60.0)
    foreshortened_hand = build_colabone_hand_detection_from_landmarks(foreshortened_pts, handedness="right")
    fs_crop, _ = compute_colabone_sota_hand_crop_box((1024, 1360), [foreshortened_hand.bbox])
    _, fs_mask = prepare_colabone_sota_hand_inpaint_inputs(
        Image.new("RGB", (1024, 1360), (210, 220, 235)),
        fs_crop,
        [foreshortened_hand],
        proportion_flags=[True],
    )
    fs_cx = int(round((foreshortened_hand.bbox[0] + foreshortened_hand.bbox[2]) * 0.5 - fs_crop[0]))
    fs_cy = int(round((foreshortened_hand.bbox[1] + foreshortened_hand.bbox[3]) * 0.5 - fs_crop[1]))
    assert fs_mask.getpixel((fs_cx, fs_cy)) >= 240

    # 1c. Crab-claw fused non-adjacent fingertips caught by detect_colabone_hand_malformation
    crab_pts = _clean_hand(500.0, 700.0, palm_len=64.0, palm_w=54.0, finger_len=52.0)
    crab_pts[16] = (crab_pts[8][0] + 1.0, crab_pts[8][1] + 1.0)
    crab_hand = build_colabone_hand_detection_from_landmarks(crab_pts, handedness="right")
    audit_crab = evaluate_colabone_hand_proportions(
        lm_face, [crab_hand], image_size=(1024, 1360), model_audience="kids_young", guard_mode="auto"
    )
    assert any(r.startswith("malformed_fingers") for r in audit_crab.flagged[0].reasons)

    # 2. Joint two-hand clustering + face-contextual crop + smooth oval/bridge DifferentialDiffusion mask
    canvas = Image.new("RGB", (1024, 1360), (210, 220, 235))
    giant_left = build_colabone_hand_detection_from_landmarks(
        _clean_hand(370.0, 820.0, palm_len=110.0, palm_w=96.0, finger_len=112.0), handedness="left"
    )
    giant_right = build_colabone_hand_detection_from_landmarks(
        _clean_hand(590.0, 820.0, palm_len=108.0, palm_w=94.0, finger_len=110.0), handedness="right"
    )
    joint_audit = evaluate_colabone_hand_proportions(
        lm_face, [giant_left, giant_right], image_size=canvas.size, model_audience="kids_young", guard_mode="auto"
    )
    assert len(joint_audit.flagged) == 2
    groups = group_colabone_hands_for_joint_refine(
        canvas.size, list(joint_audit.flagged), face_bbox=lm_face.bbox
    )
    assert len(groups) == 1 and len(groups[0]) == 2  # Merged into ONE joint single pass!
    crop_box, includes_face = compute_colabone_sota_hand_crop_box(
        canvas.size, [giant_left.bbox, giant_right.bbox], face_bbox=lm_face.bbox
    )
    assert includes_face is True
    assert crop_box[0] <= lm_face.bbox[0] and crop_box[2] >= lm_face.bbox[2]

    inpaint_crop, diff_mask = prepare_colabone_sota_hand_inpaint_inputs(
        canvas,
        crop_box,
        [giant_left, giant_right],
        face=lm_face,
        proportion_flags=[True, True],
        mask_expand=1.0,
    )
    assert inpaint_crop.size == diff_mask.size
    face_cx = int(round(480.0 - crop_box[0]))
    face_cy = int(round(230.0 - crop_box[1]))
    assert diff_mask.getpixel((face_cx, face_cy)) == 0  # Face strictly protected!
    # Default erase_flagged=False keeps input_crop 100% crisp & pixel-identical to original crop
    # (zero blurry fog pollution into Qwen-Edit VLM / FLUX.2 ReferenceLatent!).
    orig_ref_crop = canvas.crop(crop_box)
    assert inpaint_crop.tobytes() == orig_ref_crop.tobytes()
    # Both hand centers + bridge midpoint sit solidly in the mask (>=240)
    l_cx = int(round((giant_left.bbox[0] + giant_left.bbox[2]) * 0.5 - crop_box[0]))
    l_cy = int(round((giant_left.bbox[1] + giant_left.bbox[3]) * 0.5 - crop_box[1]))
    r_cx = int(round((giant_right.bbox[0] + giant_right.bbox[2]) * 0.5 - crop_box[0]))
    r_cy = int(round((giant_right.bbox[1] + giant_right.bbox[3]) * 0.5 - crop_box[1]))
    assert diff_mask.getpixel((l_cx, l_cy)) >= 240
    assert diff_mask.getpixel((r_cx, r_cy)) >= 240
    assert diff_mask.getpixel(((l_cx + r_cx) // 2, (l_cy + r_cy) // 2)) >= 200
    # Wrist sleeve-cuff half-plane hard lock: pixels behind wrist #0 (forearm/cuff side, y > 820
    # since _clean_hand points UP) MUST stay strictly 0 in BOTH diff_mask and stitch output!
    cuff_lx = int(round(370.0 - crop_box[0]))
    cuff_ly = int(round(836.0 - crop_box[1]))
    assert diff_mask.getpixel((cuff_lx, cuff_ly)) == 0
    neon_patch = Image.new("RGB", inpaint_crop.size, (10, 240, 20))
    cuff_stitched = stitch_colabone_refined_hands_patch(
        canvas, neon_patch, crop_box, [giant_left, giant_right], face_bbox=lm_face.bbox
    )
    assert cuff_stitched.getpixel((370, 836)) == (210, 220, 235)  # Velvet cuff strictly untouched!
    assert cuff_stitched.getpixel((int(round(370.0)), int(round(710.0))))[1] > 200  # Palm updated!

    # 3. Bilateral symmetry + best-of-3 on FLUX.2-dev:
    #    Attempt 1 = asymmetric (left child, right STILL giant adult -> REJECTED!)
    #    Attempt 2 = weak jitter (both still giant -> REJECTED!)
    #    Attempt 3 = BOTH hands symmetrically petite child size -> ACCEPTED!
    petite_left = build_colabone_hand_detection_from_landmarks(
        _clean_hand(370.0, 820.0, palm_len=66.0, palm_w=54.0, finger_len=52.0), handedness="left"
    )
    petite_right = build_colabone_hand_detection_from_landmarks(
        _clean_hand(590.0, 820.0, palm_len=65.0, palm_w=53.0, finger_len=51.0), handedness="right"
    )
    jitter_left = build_colabone_hand_detection_from_landmarks(
        _clean_hand(370.0, 820.0, palm_len=104.0, palm_w=92.0, finger_len=106.0), handedness="left"
    )
    jitter_right = build_colabone_hand_detection_from_landmarks(
        _clean_hand(590.0, 820.0, palm_len=103.0, palm_w=91.0, finger_len=105.0), handedness="right"
    )
    assert compute_colabone_hand_asymmetry([petite_left, giant_right]) > 0.50
    assert compute_colabone_hand_asymmetry([petite_left, petite_right]) < 0.05

    joint_shot_path = tmp_path / "shot5_joint.png"
    canvas.save(joint_shot_path, format="PNG")
    executed_f2: list[dict] = []
    comfy_f2 = MagicMock()
    comfy_f2.io_in_dir = tmp_path / "f2_in"
    comfy_f2.io_out_dir = tmp_path / "f2_out"
    comfy_f2.io_in_dir.mkdir()
    comfy_f2.io_out_dir.mkdir()
    comfy_f2._upload_input_file.side_effect = lambda fn, fp: fn

    def _exec_f2(_task, _wf, graph, **kw):
        executed_f2.append(graph)
        out = Path(kw["output_dir"]) / f"f2_{len(executed_f2)}.png"
        out.write_bytes(_make_png(1024, 1024, (215, 222, 232)))
        return [{"path": str(out), "filename": out.name}]

    comfy_f2._execute_single_prompt.side_effect = _exec_f2

    def _det_best_of_3(p: Path):
        if "_a3_" in p.name:
            return lm_face, [petite_left, petite_right], "mediapipe_tasks"
        if "_a2_" in p.name:
            return lm_face, [jitter_left, jitter_right], "mediapipe_tasks"
        if "stitched" in p.name:
            # Attempt 1 produces one child hand + one giant adult hand -> MUST BE REJECTED!
            return lm_face, [petite_left, giant_right], "mediapipe_tasks"
        return lm_face, [giant_left, giant_right], "mediapipe_tasks"

    guard_f2 = ColabOneFashionHandGuard(
        comfy_f2,
        inspector=ColabOneFashionHandInspector(allow_download=False, detector_fn=_det_best_of_3),
    )
    task = SimpleNamespace(check=lambda: None, note=lambda *_a: None)
    f2_out = guard_f2.maybe_refine_shot(
        task=task,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "pose_5", "view": "front", "label": "双手轻叠"},
        image_path=joint_shot_path,
        work_dir=tmp_path,
        filenames={
            "flux2_dit": "flux2_dev_fp8mixed.safetensors",
            "flux2_clip": "mistral_3_small_flux2_fp8.safetensors",
            "flux2_vae": "flux2-dev-vae.safetensors",
        },
        model_audience="kids_young",
        guard_mode="auto",
        refiner_engine="colab_flux2",
        polish_pediatric_hands=True,
    )
    assert len(executed_f2) == 3  # Rejected asymmetric a1 & jitter a2, accepted symmetric a3!
    assert "_a3_" in f2_out.image_path.name
    assert f2_out.refined_count == 2
    assert f2_out.rolled_back_count == 0
    assert f2_out.final_flagged == 0
    assert f2_out.refiner_engine == "colab_flux2"
    assert executed_f2[0]["2"]["class_type"] == "DifferentialDiffusion"
    assert executed_f2[0]["9"]["class_type"] == "ReferenceLatent"
    assert executed_f2[0]["12"]["class_type"] == "SetLatentNoiseMask"
    assert executed_f2[0]["13"]["class_type"] == "Flux2Scheduler"
    assert executed_f2[0]["13"]["inputs"]["height"] > executed_f2[0]["13"]["inputs"]["width"]
    assert executed_f2[0]["17"]["class_type"] == "SamplerCustomAdvanced"
    assert "BILATERAL SYMMETRY LOCK" in executed_f2[0]["5"]["inputs"]["text"]
    assert "SLEEVE CUFF & NATURAL POSE LOCK" in executed_f2[0]["5"]["inputs"]["text"]

    # 3b. Back-view pediatric shot with Qwen-Image-Edit-2511 native VLM inpaint graph
    shot_path = tmp_path / "back_child.png"
    canvas.save(shot_path, format="PNG")
    petite_hand = build_colabone_hand_detection_from_landmarks(
        _clean_hand(660.0, 420.0, palm_len=66.0, palm_w=54.0, finger_len=52.0),
        handedness="left",
    )
    executed_qe: list[dict] = []
    comfy_qe = MagicMock()
    comfy_qe.io_in_dir = tmp_path / "qe_in"
    comfy_qe.io_out_dir = tmp_path / "qe_out"
    comfy_qe.io_in_dir.mkdir()
    comfy_qe.io_out_dir.mkdir()
    comfy_qe._upload_input_file.side_effect = lambda fn, fp: fn

    def _exec_qe(_task, _wf, graph, **kw):
        executed_qe.append(graph)
        out = Path(kw["output_dir"]) / f"qe_{len(executed_qe)}.png"
        out.write_bytes(_make_png(1024, 1024, (215, 222, 232)))
        return [{"path": str(out), "filename": out.name}]

    comfy_qe._execute_single_prompt.side_effect = _exec_qe
    guard_qe = ColabOneFashionHandGuard(
        comfy_qe,
        inspector=ColabOneFashionHandInspector(
            allow_download=False,
            detector_fn=lambda p: (None, [petite_hand], "mock"),
        ),
    )
    back_out = guard_qe.maybe_refine_shot(
        task=task,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "pose_6", "view": "back", "label": "完整背面"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={
            "qwen_edit_dit": "qwen_image_edit_2511_int8_convrot.safetensors",
            "qwen_edit_clip": "qwen_2.5_vl_7b_fp8_scaled.safetensors",
            "qwen_edit_vae": "qwen_image_vae.safetensors",
        },
        model_audience="kids_toddler",
        guard_mode="auto",
        refiner_engine="colab_qwen_edit",
        polish_pediatric_hands=True,
    )
    assert back_out.refined_count == 1
    assert back_out.refiner_engine == "colab_qwen_edit"
    assert executed_qe[0]["4"]["class_type"] == "DifferentialDiffusion"
    assert executed_qe[0]["10"]["class_type"] == "TextEncodeQwenImageEditPlus"
    assert executed_qe[0]["15"]["class_type"] == "SetLatentNoiseMask"
    assert "Picture 1" in executed_qe[0]["10"]["inputs"]["prompt"]
    assert "fake white tulle or lace sleeve cuffs" in executed_qe[0]["11"]["inputs"]["prompt"]
    assert back_out.hand_audit is not None
    assert "palm_center" in back_out.hand_audit["hands"][0]

    # 3b2. guard_mode='always' on an already-healthy hand must log clean polish wording (never 0.00 -> 0.00!)
    always_notes: list[str] = []
    always_task = SimpleNamespace(check=lambda: None, note=lambda m, *_a: always_notes.append(m))
    guard_qe.maybe_refine_shot(
        task=always_task,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "pose_1", "view": "front", "label": "正面站姿"},
        image_path=shot_path,
        work_dir=tmp_path,
        filenames={
            "qwen_edit_dit": "qwen_image_edit_2511_int8_convrot.safetensors",
            "qwen_edit_clip": "qwen_2.5_vl_7b_fp8_scaled.safetensors",
            "qwen_edit_vae": "qwen_image_vae.safetensors",
        },
        model_audience="kids_young",
        guard_mode="always",
        refiner_engine="colab_qwen_edit",
        polish_pediatric_hands=False,
    )
    assert any("手部精修完成并已通过无回退校验" in n for n in always_notes)
    assert not any("由 0.00 降至 0.00" in n for n in always_notes)
    assert "retouching" in executed_qe[-1]["10"]["inputs"]["prompt"]
    assert "replace the oversized" not in executed_qe[-1]["10"]["inputs"]["prompt"]

    # 3c. Shot-level bilateral symmetry rollback guard when 2 far-apart hands run in 2 separate groups
    #     and Group 1 shrinks while Group 2 fails (prevents one-child/one-adult partial rollback!)
    wide_canvas = Image.new("RGB", (2000, 1200), (210, 220, 235))
    wide_shot = tmp_path / "wide_split.png"
    wide_canvas.save(wide_shot, format="PNG")
    far_left_giant = build_colabone_hand_detection_from_landmarks(
        _clean_hand(140.0, 900.0, palm_len=80.0, palm_w=68.0, finger_len=84.0), handedness="left"
    )
    far_right_giant = build_colabone_hand_detection_from_landmarks(
        _clean_hand(1860.0, 900.0, palm_len=80.0, palm_w=68.0, finger_len=84.0), handedness="right"
    )
    far_left_petite = build_colabone_hand_detection_from_landmarks(
        _clean_hand(140.0, 900.0, palm_len=46.0, palm_w=38.0, finger_len=38.0), handedness="left"
    )
    wide_face = ColabOneFaceDetection(bbox=(930.0, 120.0, 1070.0, 280.0), source="face_landmarker")
    split_notes: list[str] = []
    split_task = SimpleNamespace(check=lambda: None, note=lambda m, *_a: split_notes.append(m))

    def _det_partial_fail(p: Path):
        if "_1.png" in p.name:
            return wide_face, [far_left_petite, far_right_giant], "mediapipe_tasks"
        if "_2.png" in p.name:
            # Group 2 never improves (stays giant right hand)
            return wide_face, [far_left_petite, far_right_giant], "mediapipe_tasks"
        return wide_face, [far_left_giant, far_right_giant], "mediapipe_tasks"

    guard_split = ColabOneFashionHandGuard(
        comfy_f2,
        inspector=ColabOneFashionHandInspector(allow_download=False, detector_fn=_det_partial_fail),
    )
    split_out = guard_split.maybe_refine_shot(
        task=split_task,
        wf={"id": "fashion-tryon-h3", "name": "test"},
        shot={"id": "pose_wide", "view": "front", "label": "展开双臂"},
        image_path=wide_shot,
        work_dir=tmp_path,
        filenames={
            "flux2_dit": "flux2_dev_fp8mixed.safetensors",
            "flux2_clip": "mistral_3_small_flux2_fp8.safetensors",
            "flux2_vae": "flux2-dev-vae.safetensors",
        },
        model_audience="kids_young",
        guard_mode="auto",
        refiner_engine="colab_flux2",
        polish_pediatric_hands=True,
    )
    assert split_out.refined_count == 0
    assert split_out.image_path == wide_shot
    assert any("大小手" in n or "整张回滚" in n for n in split_notes)

    # 4 & 5. Full runner test: Stage-3 single VRAM swap for MiniMax -> FLUX.2-dev hand refiner,
    #        ZERO swap when main engine is already FLUX.2-dev, AND Scheme B audit-only metadata emission!
    raw_cat = json.loads((ROOT / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    catalog = ComfyCatalog.model_validate(raw_cat)
    wf_tpl = next(t.model_dump() for t in catalog.templates if t.id == "fashion-tryon-h3")
    store = ColabOneComfyWorkflowStore(tmp_path / "store_b", builtin_templates=catalog.templates)

    m_img = tmp_path / "m.png"
    g_img = tmp_path / "g.png"
    canvas.save(m_img, format="PNG")
    canvas.save(g_img, format="PNG")

    freed_notes: list[str] = []
    prompt_classes: list[str] = []
    comfy_r = MagicMock()
    comfy_r.runtime = SimpleNamespace(
        gpu_info=lambda: {"name": "A100", "total_mib": 81920},
        http=SimpleNamespace(post=lambda *a, **kw: SimpleNamespace(status_code=200, ok=True)),
    )
    comfy_r.store = store
    comfy_r.packs = MagicMock()
    comfy_r.packs.ensure_pack.return_value = False
    comfy_r.packs.needs_pip_restart.return_value = False
    comfy_r.packs.active_pack_signature = ""
    comfy_r._loaded_pack_signature = ""
    comfy_r.base_url = "http://127.0.0.1:8188"
    comfy_r.io_out_dir = None
    comfy_r.is_running.return_value = True
    comfy_r._upload_input_file.side_effect = lambda fn, fp: fn

    def _exec_r(_task, _wf, graph, **kw):
        classes = {n["class_type"] for n in graph.values()}
        prompt_classes.append("flux2_hand" if "SetLatentNoiseMask" in classes else "main")
        out = Path(kw["output_dir"]) / f"r_{len(prompt_classes)}.png"
        canvas.save(out, format="PNG")
        return [{"path": str(out), "filename": out.name, "prompt_id": f"pr{len(prompt_classes)}"}]

    comfy_r._execute_single_prompt.side_effect = _exec_r
    runner_s3 = ColabOneFashionTryOnRunner(comfy_r)
    runner_s3.hand_guard = ColabOneFashionHandGuard(
        comfy_r,
        inspector=ColabOneFashionHandInspector(
            allow_download=False,
            detector_fn=lambda p: (lm_face, [petite_hand], "mediapipe_tasks"),
        ),
    )
    orig_free = runner_s3._free_comfy_vram

    def _track_free(task_arg, note_msg="free"):
        freed_notes.append(note_msg)
        return orig_free(task_arg, note_msg)

    runner_s3._free_comfy_vram = _track_free  # type: ignore[method-assign]
    t_s3 = SimpleNamespace(
        id="t_s3", check=lambda: None, note=lambda *_a: None, outputs=[], progress=0.0, lock=None
    )
    req_s3 = WorkflowRunRequest(
        workflow_id="fashion-tryon-h3",
        overrides={
            "pipeline.garment_cleanup": "off",
            "pipeline.tryon_engine": "minimax_h3",
            "pipeline.model_audience": "kids_young",
            "pipeline.hand_proportion_guard": "auto",
            "pipeline.hand_refiner_engine": "colab_flux2",
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [{"kind": "preset", "preset_id": "pose_1"}, {"kind": "preset", "preset_id": "pose_6"}]
            ),
        },
    )
    recs_s3 = runner_s3.run(t_s3, wf_tpl, req_s3, [("1.image", "m.png", m_img), ("2.image", "g.png", g_img)])
    assert len(recs_s3) == 2
    # Both MiniMax main shots run FIRST, then ONE VRAM swap, then BOTH FLUX.2-dev hand refinements!
    assert prompt_classes == ["main", "main", "flux2_hand", "flux2_hand"]
    assert any("切换加载 FLUX.2-dev" in m for m in freed_notes)

    # Same-engine reuse: FLUX.2-dev main + colab_flux2 hand refiner runs inline with ZERO VRAM swaps!
    prompt_classes.clear()
    freed_notes.clear()
    req_reuse = WorkflowRunRequest(
        workflow_id="fashion-tryon-h3",
        overrides={
            "pipeline.garment_cleanup": "off",
            "pipeline.tryon_engine": "flux2_dev",
            "pipeline.model_audience": "kids_young",
            "pipeline.hand_proportion_guard": "auto",
            "pipeline.hand_refiner_engine": "colab_flux2",
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps(
                [{"kind": "preset", "preset_id": "pose_1"}, {"kind": "preset", "preset_id": "pose_6"}]
            ),
        },
    )
    recs_reuse = runner_s3.run(t_s3, wf_tpl, req_reuse, [("1.image", "m.png", m_img), ("2.image", "g.png", g_img)])
    assert len(recs_reuse) == 2
    assert prompt_classes == ["main", "flux2_hand", "main", "flux2_hand"]
    assert not any("切换加载" in m for m in freed_notes)

    # Scheme B ('api_openai'): ZERO hand prompts on Colab, hand_audit metadata persisted with refiner_pending=True!
    prompt_classes.clear()
    req_b = WorkflowRunRequest(
        workflow_id="fashion-tryon-h3",
        overrides={
            "pipeline.garment_cleanup": "off",
            "pipeline.model_audience": "kids_toddler",
            "pipeline.hand_proportion_guard": "auto",
            "pipeline.hand_refiner_engine": "api_openai",
            COLABONE_FASHION_POSE_SHOTS_KEY: json.dumps([{"kind": "preset", "preset_id": "pose_1"}]),
        },
    )
    recs_b = runner_s3.run(t_s3, wf_tpl, req_b, [("1.image", "m.png", m_img), ("2.image", "g.png", g_img)])
    assert prompt_classes == ["main"]
    assert len(recs_b) == 1
    ha = recs_b[0].get("hand_audit")
    assert isinstance(ha, dict)
    assert ha["refiner_pending"] is True
    assert ha["refiner_engine"] == "api_openai"
    assert ha["audience"] == "kids_toddler"
    assert len(ha["hands"]) == 1
    assert ha["face_source"] == "face_landmarker"


def test_fashion_inspect_hands_http_route_requires_auth_and_runs_cpu_only():
    """Verify POST /api/v1/comfyui/fashion/inspect-hands enforces auth and returns CPU landmark audit."""
    import base64
    from io import BytesIO
    from fastapi.testclient import TestClient
    from server.app import create_colabone_app

    buf = BytesIO()
    Image.new("RGB", (64, 64), (210, 200, 195)).save(buf, format="PNG")
    b64_png = base64.b64encode(buf.getvalue()).decode("ascii")

    mock_guard = SimpleNamespace(
        inspect_image_hand_audit_dict=MagicMock(
            return_value={
                "backend": "mediapipe_tasks",
                "audience": "kids_young",
                "face_source": "face_landmarker",
                "face": {"x1": 20, "y1": 8, "x2": 44, "y2": 32},
                "hands": [{"index": 0, "x1": 10, "y1": 36, "x2": 22, "y2": 48, "needs_refine": True}],
            }
        )
    )
    runtime_stub = SimpleNamespace(
        touch=MagicMock(),
        comfy=SimpleNamespace(fashion_tryon=SimpleNamespace(hand_guard=mock_guard)),
    )
    token = "offline-hand-inspect-test-token"
    client = TestClient(create_colabone_app(runtime_stub, token))
    unauth = client.post(
        "/api/v1/comfyui/fashion/inspect-hands",
        json={"data": b64_png, "audience": "kids_young"},
    )
    assert unauth.status_code == 401
    res = client.post(
        "/api/v1/comfyui/fashion/inspect-hands",
        headers={"Authorization": f"Bearer {token}"},
        json={"data": b64_png, "audience": "kids_young"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["backend"] == "mediapipe_tasks"
    assert body["face_source"] == "face_landmarker"
    assert len(body["hands"]) == 1
    mock_guard.inspect_image_hand_audit_dict.assert_called_once()
    assert mock_guard.inspect_image_hand_audit_dict.call_args.kwargs["model_audience"] == "kids_young"


def test_hand_guard_metric_comparability_and_nan_landmark_safety():
    """Verify _are_hand_metrics_comparable covers wide_palm_vs_face + malformed_fingers and NaN landmarks never crash."""
    from server.fashion_hand_guard import (
        ColabOneFaceDetection,
        ColabOneHandDetection,
        ColabOneHandIssue,
        _are_hand_metrics_comparable,
        prepare_colabone_flux_fill_hand_inputs,
    )

    hand_no_lms = ColabOneHandDetection(bbox=(40.0, 40.0, 90.0, 90.0), hand_len=50.0, palm_width=32.0)
    wide_issue = ColabOneHandIssue(
        hand=hand_no_lms,
        hand_to_face=0.7,
        finger_to_palm=0.8,
        area_to_face=0.5,
        severity=0.25,
        reasons=("wide_palm_vs_face(0.65>0.56)",),
    )
    assert _are_hand_metrics_comparable(wide_issue, None, hand_no_lms) is False
    assert (
        _are_hand_metrics_comparable(
            wide_issue, ColabOneFaceDetection(bbox=(10.0, 10.0, 70.0, 70.0)), hand_no_lms
        )
        is True
    )

    malformed_issue = ColabOneHandIssue(
        hand=hand_no_lms,
        hand_to_face=0.7,
        finger_to_palm=0.8,
        area_to_face=0.5,
        severity=0.4,
        reasons=("malformed_fingers(collapsed_non_adjacent_tips)",),
    )
    assert _are_hand_metrics_comparable(malformed_issue, None, hand_no_lms) is False

    nan_lms = tuple((float("nan") if i == 5 else 60.0 + i, 60.0 + i) for i in range(21))
    hand_nan = ColabOneHandDetection(
        bbox=(50.0, 50.0, 110.0, 110.0), landmarks=nan_lms, hand_len=60.0, palm_len=30.0
    )
    canvas = Image.new("RGB", (256, 256), (220, 210, 200))
    prior_img, diff_mask = prepare_colabone_flux_fill_hand_inputs(
        canvas, (0, 0, 256, 256), hand_nan, use_3d_prior=True
    )
    assert prior_img.size == (256, 256)
    assert diff_mask.size == (256, 256)



