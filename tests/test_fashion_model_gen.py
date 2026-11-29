"""Offline unit tests for remote dual-engine AI fashion model generation."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from unittest.mock import MagicMock, Mock
import asyncio
import threading

import pytest
from fastapi.testclient import TestClient

from server.app import create_colabone_app
from server.runtime import ColabOneTask, ColabOneCancelledError, ColabOneConflictError

from PIL import Image

from server.fashion_model_gen import (
    COLABONE_FASHION_MODEL_GEN_FILES,
    ColabOneFashionModelGenRunner,
    build_flux2_dev_model_workflow,
    build_qwen_image_21_model_workflow,
    resolve_colabone_model_gen_models,
)
from server.fashion_tryon import COLABONE_FASHION_MODEL_FILES


def _make_png_bytes(color=(180, 200, 220)) -> bytes:
    img = Image.new("RGB", (64, 64), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_flux2_vae_reuses_rmbg3_pinned_artifact_without_collision():
    assert COLABONE_FASHION_MODEL_GEN_FILES["flux2_vae"] == COLABONE_FASHION_MODEL_FILES["rmbg3_vae"]
    assert COLABONE_FASHION_MODEL_GEN_FILES["flux2_vae"]["sha256"] == (
        "868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3"
    )


def test_resolve_model_gen_precision_auto_tiers():
    # Qwen-Image-2.1 defaults to BF16 on >= 48 GB GPUs and INT8 on 24 GB GPUs.
    tier_a100, models_a100, names_a100 = resolve_colabone_model_gen_models(
        "colab_qwen21", gpu_total_mib=81920
    )
    assert tier_a100 == "bf16"
    assert len(models_a100) == 3
    assert names_a100["dit"] == "qwen_image_2.1_bf16.safetensors"
    assert names_a100["clip"] == "qwen3vl_8b_bf16.safetensors"

    tier_l4, _, names_l4 = resolve_colabone_model_gen_models(
        "colab_qwen21", gpu_total_mib=24576
    )
    assert tier_l4 == "int8"
    assert names_l4["dit"] == "qwen_image_2.1_int8_convrot.safetensors"
    assert names_l4["clip"] == "qwen3vl_8b_int8_convrot.safetensors"

    # FLUX.2 [dev] uses FP8 DiT + BF16 Mistral on 80 GB+, FP8 Mistral on 24-48 GB.
    f_tier_80, _, f_names_80 = resolve_colabone_model_gen_models(
        "colab_flux2", gpu_total_mib=81920
    )
    assert f_tier_80 == "fp8_bf16"
    assert f_names_80["clip"] == "mistral_3_small_flux2_bf16.safetensors"
    assert f_names_80["vae"] == "flux2-vae.safetensors"

    f_tier_24, _, f_names_24 = resolve_colabone_model_gen_models(
        "colab_flux2", gpu_total_mib=24576
    )
    assert f_tier_24 == "fp8"
    assert f_names_24["clip"] == "mistral_3_small_flux2_fp8.safetensors"


def test_qwen21_workflow_graph_matches_comfyui_v046_schema_and_skips_pe():
    graph = build_qwen_image_21_model_workflow(
        prompt_text="5-year-old East Asian girl model, plain gray cotton basewear",
        width=1024,
        height=1344,
        dit_name="qwen_image_2.1_bf16.safetensors",
        clip_name="qwen3vl_8b_bf16.safetensors",
        vae_name="qwen_image_2.1_vae_bf16.safetensors",
        reference_images=["hero_front.png"],
        seed=12345,
    )
    class_types = {node["class_type"] for node in graph.values()}
    assert "QwenImage21Cache" in class_types
    assert "TextEncodeQwenImage21" in class_types
    # Intentionally skip Qwen PE rewrite node so user prompt is never truncated/refused.
    assert "QwenImage21PE" not in class_types
    assert "TextEncodeQwenImage21PE" not in class_types

    enc = graph["5"]["inputs"]
    assert "images.image_1" in enc
    assert "images.image_0" not in enc
    assert graph["3"]["inputs"]["type"] == "qwen_image"
    assert graph["7"]["inputs"]["cfg"] == 1.0
    assert graph["7"]["inputs"]["steps"] == 32
    assert graph["7"]["inputs"]["latent_image"] == ["5", 2]
    assert graph["6"]["inputs"]["width"] % 32 == 0
    assert graph["6"]["inputs"]["height"] % 32 == 0


def test_flux2_workflow_graph_chains_reference_latents():
    graph = build_flux2_dev_model_workflow(
        prompt_text="Three-quarter side view preserving exact identity",
        width=1024,
        height=1344,
        dit_name="flux2_dev_fp8mixed.safetensors",
        clip_name="mistral_3_small_flux2_fp8.safetensors",
        vae_name="flux2-vae.safetensors",
        reference_images=["hero_front.png"],
        seed=777,
    )
    class_types = {node["class_type"] for node in graph.values()}
    assert "FluxGuidance" in class_types
    assert "ReferenceLatent" in class_types
    assert "EmptyFlux2LatentImage" in class_types
    assert "Flux2Scheduler" in class_types
    assert "SamplerCustomAdvanced" in class_types
    assert graph["2"]["inputs"]["type"] == "flux2"
    assert graph["7"]["inputs"]["steps"] == 28
    assert graph["111"]["inputs"]["megapixels"] == 1.5
    # BasicGuider must receive the chained ReferenceLatent output, not raw FluxGuidance.
    assert graph["10"]["inputs"]["conditioning"] != ["5", 0]


def test_model_gen_runner_hero_and_views_offline():
    png_bytes = _make_png_bytes((150, 180, 210))
    comfy = MagicMock()
    comfy.runtime = MagicMock()
    comfy.runtime.gpu_info.return_value = {"total_mib": 81920}
    comfy.runtime.stopping = MagicMock()
    comfy.runtime.stopping.is_set.return_value = False
    comfy.is_running.return_value = True
    comfy.packs = MagicMock()
    comfy._upload_input_file.return_value = "uploaded_hero.png"
    comfy.fashion_tryon = MagicMock()

    seen_progress_ranges = []
    seen_segment_labels = []

    def _fake_exec(task, wf_stub, graph, *, progress_range, segment_label, save_to_store, output_dir):
        seen_progress_ranges.append(progress_range)
        seen_segment_labels.append(segment_label)
        out_path = Path(output_dir) / f"{segment_label.replace(' ', '_').replace('/', '_')}.png"
        out_path.write_bytes(png_bytes)
        return [{"path": str(out_path)}]

    comfy._execute_single_prompt.side_effect = _fake_exec

    runner = ColabOneFashionModelGenRunner(comfy)

    # Step 1: Hero generation with default Qwen-Image-2.1
    hero_res = runner.generate(
        {
            "step": "hero",
            "engine": "colab_qwen21",
            "prompt": "5yo East Asian girl studio lookbook",
            "count": 2,
            "width": 1024,
            "height": 1344,
            "seed": 0,
        }, task=ColabOneTask("comfyui_fashion_model_gen"),
    )
    assert hero_res["ok"] is True
    assert hero_res["engine"] == "colab_qwen21"
    assert hero_res["precision"] == "bf16"
    assert len(hero_res["candidates"]) == 2
    assert hero_res["candidates"][0]["seed"] == 0
    assert hero_res["candidates"][0]["data_url"].startswith("data:image/png;base64,")
    assert comfy.ensure_template_ready.call_args.kwargs["progress_range"] == (0.04, 0.45)
    assert seen_progress_ranges[0][0] >= 0.48
    assert seen_progress_ranges[1][0] >= seen_progress_ranges[0][1]

    # Step 2: Multi-view turnaround with FLUX.2 [dev]
    hero_b64 = base64.b64encode(png_bytes).decode("ascii")
    views_res = runner.generate(
        {
            "step": "views",
            "engine": "colab_flux2",
            "hero_data_url": f"data:image/png;base64,{hero_b64}",
            "views": ["side", "back", "closeup"],
            "view_prompts": {
                "side": "45 deg side view",
                "back": "rear back view",
                "closeup": "face closeup",
            },
        }, task=ColabOneTask("comfyui_fashion_model_gen"),
    )
    assert views_res["ok"] is True
    assert views_res["engine"] == "colab_flux2"
    assert [v["role"] for v in views_res["views"]] == ["side", "back", "closeup"]
    assert any("侧面全身" in lbl for lbl in seen_segment_labels)
    assert any("背面全身" in lbl for lbl in seen_segment_labels)
    assert any("面部与发型特写" in lbl for lbl in seen_segment_labels)
    assert comfy.free_memory.called
    assert comfy.fashion_tryon._cleanup_comfy_io_output.call_count == 5
    comfy.fashion_tryon._cleanup_comfy_io_inputs.assert_called_once_with(["uploaded_hero.png"])


def test_model_generation_reserves_runtime_task_and_blocks_conflicting_work(runtime, monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    errors = []

    def generate(payload, *, task):
        assert isinstance(task, ColabOneTask)
        assert runtime.tasks[task.id] is task
        assert runtime.busy()
        assert runtime._has_non_workflow_blocker_locked()
        entered.set()
        release.wait(5)
        task.check()
        return {"ok": True}

    monkeypatch.setattr(runtime.comfy.fashion_model_gen, "generate", generate)

    def run():
        try:
            runtime.run_fashion_model_generation({"prompt": "test"})
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    try:
        assert entered.wait(5)
        task = next(iter(runtime.tasks.values()))
        assert len(task.id) == 32
        with pytest.raises(ColabOneConflictError):
            runtime.submit("load", "", lambda task: None)
        with pytest.raises(ColabOneConflictError):
            runtime.run_fashion_model_generation({"prompt": "second"})
        runtime.cancel_task(task.id)
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive()
    assert len(errors) == 1 and isinstance(errors[0], ColabOneCancelledError)
    assert task.state == "cancelled"
    assert not runtime.busy()


@pytest.mark.parametrize("kind", ["comfyui_run", "download", "comfyui_tts_preview"])
def test_model_gen_rejects_other_runtime_tasks(runtime, monkeypatch, kind):
    running = ColabOneTask(kind)
    runtime.tasks[running.id] = running
    execute = Mock()
    monkeypatch.setattr(runtime.comfy.fashion_model_gen, "generate", execute)
    with pytest.raises(ColabOneConflictError):
        runtime.run_fashion_model_generation({"prompt": "test"})
    execute.assert_not_called()


def test_model_generation_uses_real_comfy_prompt_execution(runtime, monkeypatch):
    png = _make_png_bytes()
    http = Mock()
    http.post.return_value.status_code = 200
    http.post.return_value.json.return_value = {"prompt_id": "model-prompt-123"}
    http.get.return_value.json.return_value = {
        "model-prompt-123": {
            "status": {"status_str": "success", "completed": True},
            "outputs": {"9": {"images": [{"filename": "model.png", "type": "output"}]}},
        },
    }
    monkeypatch.setattr(runtime, "_http_session", lambda: http)
    monkeypatch.setattr(runtime.comfy, "ensure_template_ready", Mock())
    monkeypatch.setattr(runtime.comfy, "free_memory", Mock())
    runtime.comfy.io_out_dir.mkdir(parents=True, exist_ok=True)
    original_output = runtime.comfy.io_out_dir / "model.png"
    original_output.write_bytes(png)
    monkeypatch.setattr(
        runtime.comfy, "_fetch_output_to_path",
        lambda task, name, dest, **kwargs: Path(dest).write_bytes(png),
    )
    result = runtime.run_fashion_model_generation({"prompt": "studio model", "count": 1, "seed": 0})
    assert result["candidates"][0]["seed"] == 0
    assert base64.b64decode(result["candidates"][0]["data_url"].split(",", 1)[1]) == png
    task = next(iter(runtime.tasks.values()))
    assert task.state == "completed"
    assert task.cancel_hook is None
    assert not original_output.exists()
    assert not runtime.busy()


@pytest.mark.parametrize("payload", [
    {"step": "hero", "prompt": " "},
    {"step": "views", "hero_data_url": "invalid"},
    {"step": "views", "hero_data_url": "aGVsbG8="},
    {"step": "views", "views": ["../../escape"]},
    {"step": "hero", "prompt": "x" * 8001},
    {"step": "views", "view_prompts": {"side": "x" * 8001}},
])
def test_model_gen_rejects_bad_input_before_preparation(payload):
    comfy = MagicMock()
    runner = ColabOneFashionModelGenRunner(comfy)
    with pytest.raises(ValueError):
        runner.generate(payload, task=ColabOneTask("comfyui_fashion_model_gen"))
    comfy.ensure_template_ready.assert_not_called()
    comfy.free_memory.assert_not_called()


def test_model_gen_cleans_gpu_if_preparation_fails():
    comfy = MagicMock()
    comfy.ensure_template_ready.side_effect = RuntimeError("preparation failed")
    runner = ColabOneFashionModelGenRunner(comfy)
    with pytest.raises(RuntimeError, match="preparation failed"):
        runner.generate({"prompt": "studio model"}, task=ColabOneTask("comfyui_fashion_model_gen"))
    comfy.free_memory.assert_called_once_with(unload_models=True)


def test_model_gen_schema_and_authenticated_route(runtime, monkeypatch):
    execute = Mock(return_value={"ok": True})
    monkeypatch.setattr(runtime, "run_fashion_model_generation", execute)
    token = "model-generation-offline-control-token"
    client = TestClient(create_colabone_app(runtime, token))
    url = "/api/v1/comfyui/fashion/model-generate"
    headers = {"Authorization": "Bearer " + token}
    assert client.post(url, json={"prompt": "test"}).status_code == 401
    for invalid in (
        {"prompt": " "},
        {"step": "views"},
        {"step": "views", "hero_data_url": "aGVsbG8=", "views": ["../../escape"]},
        {"prompt": "test", "view_prompts": {"side": "x" * 8001}},
    ):
        assert client.post(url, headers=headers, json=invalid).status_code == 422
    execute.assert_not_called()
    assert client.post(url, headers=headers, json={"prompt": "test"}).json() == {"ok": True}
    assert not execute.call_args.kwargs["cancel_event"].is_set()


def test_model_gen_http_disconnect_cancels_worker(runtime, monkeypatch):
    entered = threading.Event()
    cancelled = threading.Event()

    def execute(payload, *, cancel_event):
        entered.set()
        assert cancel_event.wait(5)
        cancelled.set()
        raise ColabOneCancelledError("cancelled")

    monkeypatch.setattr(runtime, "run_fashion_model_generation", execute)
    app = create_colabone_app(runtime, "model-generation-offline-control-token")
    endpoint = next(route.endpoint for route in app.routes if route.path.endswith("/fashion/model-generate"))
    from server.app import ColabOneFashionModelGenRequest

    class DisconnectedRequest:
        async def is_disconnected(self):
            return entered.is_set()

    async def invoke():
        with pytest.raises(ColabOneCancelledError):
            await endpoint(ColabOneFashionModelGenRequest(prompt="test"), DisconnectedRequest())

    asyncio.run(invoke())
    assert cancelled.is_set()


@pytest.mark.parametrize("stop_method", ["stop_comfyui", "_stop_comfy_process_only"])
def test_stopping_comfy_cancels_model_generation(runtime, monkeypatch, stop_method):
    entered = threading.Event()
    errors = []

    def generate(payload, *, task):
        entered.set()
        assert task.cancel.wait(5)
        task.check()

    monkeypatch.setattr(runtime.comfy.fashion_model_gen, "generate", generate)
    monkeypatch.setattr(runtime.comfy, "stop_server", Mock())

    def run():
        try:
            runtime.run_fashion_model_generation({"prompt": "test"})
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    assert entered.wait(5)
    getattr(runtime, stop_method)()
    thread.join(5)
    assert not thread.is_alive()
    assert len(errors) == 1 and isinstance(errors[0], ColabOneCancelledError)
    assert next(iter(runtime.tasks.values())).state == "cancelled"
