"""Remote dual-engine open-source AI fashion model generator for ComfyUI v0.46.0+.

Supports two built-in official open-weight engines on the remote Colab GPU runtime:
1. ``colab_qwen21`` (Default): ``Comfy-Org/Qwen-Image-2.1`` (Qwen Research License) —
   excels at East Asian & kidswear aesthetics, natural facial features, and native
   multi-image reference editing via ``TextEncodeQwenImage21`` (1-indexed ``images.image_1``).
   Skips Qwen's optional PE prompt-rewrite node so user prompts are preserved verbatim.
2. ``colab_flux2`` (Optional): ``Comfy-Org/flux2-dev`` (FLUX.2 [dev] Non-Commercial) —
   high-end photorealistic studio skin & lighting texture with native ``ReferenceLatent``
   multi-view identity anchoring, reusing ``vae/flux2-vae.safetensors`` from RMBG 3.0
   to eliminate duplicate downloads and SHA-256 collisions.

Runs exclusively on the remote GPU runtime via POST /api/v1/comfyui/fashion/model-generate.
"""

from __future__ import annotations

import base64
import hashlib
import random
import tempfile
from pathlib import Path
from typing import Any

from server.fashion_tryon import (
    COLABONE_FASHION_MODEL_FILES,
    _prepare_opaque_rgb_upload,
    _validate_fashion_image_input,
)

COLABONE_QWEN_IMAGE_21_REPO = "Comfy-Org/Qwen-Image-2.1"
COLABONE_QWEN_IMAGE_21_REVISION = "aacf31a6d48e707f352ecba714cee0680da3479b"

COLABONE_FLUX2_DEV_REPO = "Comfy-Org/flux2-dev"
COLABONE_FLUX2_DEV_REVISION = "9630c1b4b6e690497ae0c19bb6b1b35d4ebedcb7"

COLABONE_MODEL_GEN_QWEN21_BF16_THRESHOLD_MIB = 46_080  # >= 45 GiB (L40S 48G / A100 80G / G4 96G)
COLABONE_MODEL_GEN_FLUX2_BF16_CLIP_THRESHOLD_MIB = 76_000  # >= 76 GiB (A100 80G / H100 / G4 96G)
COLABONE_MODEL_GEN_MIN_VRAM_MIB = 22_528  # 22 GiB floor for 24 GB L4 / 3090 / 4090
COLABONE_MODEL_GEN_MAX_IMAGE_BYTES = 24 * 1024 * 1024

COLABONE_FASHION_MODEL_GEN_FILES: dict[str, dict[str, Any]] = {
    "qwen21_dit_bf16": {
        "repo": COLABONE_QWEN_IMAGE_21_REPO,
        "revision": COLABONE_QWEN_IMAGE_21_REVISION,
        "path": "diffusion_models/qwen_image_2.1_bf16.safetensors",
        "target_dir": "diffusion_models",
        "size": 14230280616,
        "sha256": "89f4158d066cc33906a199fca85634f766892dd78f49b6698dabf187ac86c4bc",
    },
    "qwen21_dit_int8": {
        "repo": COLABONE_QWEN_IMAGE_21_REPO,
        "revision": COLABONE_QWEN_IMAGE_21_REVISION,
        "path": "diffusion_models/qwen_image_2.1_int8_convrot.safetensors",
        "target_dir": "diffusion_models",
        "size": 7256783064,
        "sha256": "cb74113cb03faecd79611b01fd7fd642f0aa60d6f0b95086abee214d75eaa57d",
    },
    "qwen21_clip_bf16": {
        "repo": COLABONE_QWEN_IMAGE_21_REPO,
        "revision": COLABONE_QWEN_IMAGE_21_REVISION,
        "path": "text_encoders/qwen3vl_8b_bf16.safetensors",
        "target_dir": "text_encoders",
        "size": 17534334616,
        "sha256": "68bdc82bc1b66851162ae656225e7e2068166b603db19bd5d5a3b90eb12669a9",
    },
    "qwen21_clip_int8": {
        "repo": COLABONE_QWEN_IMAGE_21_REPO,
        "revision": COLABONE_QWEN_IMAGE_21_REVISION,
        "path": "text_encoders/qwen3vl_8b_int8_convrot.safetensors",
        "target_dir": "text_encoders",
        "size": 9350798360,
        "sha256": "8bfd0f6e12abf2d2d697ecc888e5e90b0d6741d6708f05799f53afa560452e8f",
    },
    "qwen21_vae": {
        "repo": COLABONE_QWEN_IMAGE_21_REPO,
        "revision": COLABONE_QWEN_IMAGE_21_REVISION,
        "path": "vae/qwen_image_2.1_vae_bf16.safetensors",
        "target_dir": "vae",
        "size": 675509688,
        "sha256": "bb21f7473051e1ac368515dd3f2e15cd44d7a11748ee8823e1ddca3e4876b7c9",
    },
    "flux2_dit_fp8": {
        "repo": COLABONE_FLUX2_DEV_REPO,
        "revision": COLABONE_FLUX2_DEV_REVISION,
        "path": "split_files/diffusion_models/flux2_dev_fp8mixed.safetensors",
        "target_dir": "diffusion_models",
        "size": 35455599592,
        "sha256": "863a82e4ff950a42a6b0e80bea824828f129eb1a8fbbdbd9e8cb29859127b486",
    },
    "flux2_clip_bf16": {
        "repo": COLABONE_FLUX2_DEV_REPO,
        "revision": COLABONE_FLUX2_DEV_REVISION,
        "path": "split_files/text_encoders/mistral_3_small_flux2_bf16.safetensors",
        "target_dir": "text_encoders",
        "size": 35584897447,
        "sha256": "7d79902f60b1aeb3a6de2cfad02f4367b5e300a1387de3d03ac717cfa3df117c",
    },
    "flux2_clip_fp8": {
        "repo": COLABONE_FLUX2_DEV_REPO,
        "revision": COLABONE_FLUX2_DEV_REVISION,
        "path": "split_files/text_encoders/mistral_3_small_flux2_fp8.safetensors",
        "target_dir": "text_encoders",
        "size": 18034640095,
        "sha256": "e3467b7d912a234fb929cdf215dc08efdb011810b44bc21081c4234cc75b370e",
    },
    # Reuse the exact pinned Bria RMBG 3.0 flux2-vae.safetensors artifact so
    # models/vae/flux2-vae.safetensors never collides on SHA-256 verification.
    "flux2_vae": dict(COLABONE_FASHION_MODEL_FILES["rmbg3_vae"]),
}


def _snap_dim(val: int, *, multiple: int = 32, min_val: int = 512, max_val: int = 2048) -> int:
    clamped = max(min_val, min(max_val, int(val)))
    return max(min_val, (clamped // multiple) * multiple)


def resolve_colabone_model_gen_engine(raw: str | None) -> str:
    val = str(raw or "").strip().lower()
    if val in ("colab_flux2", "flux2", "flux.2"):
        return "colab_flux2"
    return "colab_qwen21"


def resolve_colabone_model_gen_models(
    engine: str,
    *,
    precision_mode: str = "auto",
    gpu_total_mib: int | None = None,
) -> tuple[str, list[dict[str, Any]], dict[str, str]]:
    """Resolve pinned HF weights and local ComfyUI filenames for the chosen model engine."""
    eng = resolve_colabone_model_gen_engine(engine)
    pref = str(precision_mode or "auto").strip().lower()

    if eng == "colab_flux2":
        use_bf16_clip = (
            pref == "bf16"
            or (
                pref == "auto"
                and gpu_total_mib is not None
                and gpu_total_mib >= COLABONE_MODEL_GEN_FLUX2_BF16_CLIP_THRESHOLD_MIB
            )
        )
        dit_spec = dict(COLABONE_FASHION_MODEL_GEN_FILES["flux2_dit_fp8"])
        clip_spec = dict(
            COLABONE_FASHION_MODEL_GEN_FILES[
                "flux2_clip_bf16" if use_bf16_clip else "flux2_clip_fp8"
            ]
        )
        vae_spec = dict(COLABONE_FASHION_MODEL_GEN_FILES["flux2_vae"])
        resolved_tier = "fp8_bf16" if use_bf16_clip else "fp8"
        models = [dit_spec, clip_spec, vae_spec]
        filenames = {
            "dit": Path(dit_spec["path"]).name,
            "clip": Path(clip_spec["path"]).name,
            "vae": Path(vae_spec["path"]).name,
        }
        return resolved_tier, models, filenames

    # Default: Qwen-Image-2.1, distributed under the Qwen Research License.
    use_bf16 = (
        pref == "bf16"
        or (
            pref == "auto"
            and gpu_total_mib is not None
            and gpu_total_mib >= COLABONE_MODEL_GEN_QWEN21_BF16_THRESHOLD_MIB
        )
    )
    dit_spec = dict(
        COLABONE_FASHION_MODEL_GEN_FILES[
            "qwen21_dit_bf16" if use_bf16 else "qwen21_dit_int8"
        ]
    )
    clip_spec = dict(
        COLABONE_FASHION_MODEL_GEN_FILES[
            "qwen21_clip_bf16" if use_bf16 else "qwen21_clip_int8"
        ]
    )
    vae_spec = dict(COLABONE_FASHION_MODEL_GEN_FILES["qwen21_vae"])
    resolved_tier = "bf16" if use_bf16 else "int8"
    models = [dit_spec, clip_spec, vae_spec]
    filenames = {
        "dit": Path(dit_spec["path"]).name,
        "clip": Path(clip_spec["path"]).name,
        "vae": Path(vae_spec["path"]).name,
    }
    return resolved_tier, models, filenames


def build_qwen_image_21_model_workflow(
    *,
    prompt_text: str,
    width: int,
    height: int,
    dit_name: str,
    clip_name: str,
    vae_name: str,
    reference_images: list[str] | None = None,
    seed: int = 42,
    steps: int = 32,
    filename_prefix: str = "colabone_model_qwen21",
) -> dict[str, Any]:
    """Build native ComfyUI v0.46.0 Qwen-Image-2.1 API graph (skipping PE rewrite node)."""
    w = _snap_dim(width, multiple=32)
    h = _snap_dim(height, multiple=32)
    refs = [str(r).strip() for r in (reference_images or []) if str(r).strip()][:16]

    graph: dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": dit_name,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "QwenImage21Cache",
            "inputs": {
                "model": ["1", 0],
                "device": "auto",
                "dtype": "default",
            },
        },
        "3": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": clip_name,
                "type": "qwen_image",
                "device": "default",
            },
        },
        "4": {
            "class_type": "VAELoader",
            "inputs": {
                "vae_name": vae_name,
            },
        },
    }

    enc_inputs: dict[str, Any] = {
        "clip": ["3", 0],
        "prompt": str(prompt_text or "").strip(),
        "negative_prompt": "",
        "vae": ["4", 0],
        "resolution": 1024,
    }
    for idx, img_name in enumerate(refs, start=1):
        load_id = str(100 + idx)
        graph[load_id] = {
            "class_type": "LoadImage",
            "inputs": {"image": img_name},
        }
        # Verified ComfyUI v0.46.0 schema: TextEncodeQwenImage21 uses 1-indexed images.image_1..image_16
        enc_inputs[f"images.image_{idx}"] = [load_id, 0]

    graph["5"] = {
        "class_type": "TextEncodeQwenImage21",
        "inputs": enc_inputs,
    }
    graph["6"] = {
        "class_type": "EmptyLatentImage",
        "inputs": {
            "width": w,
            "height": h,
            "batch_size": 1,
        },
    }
    graph["7"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": ["2", 0],
            "positive": ["5", 0],
            "negative": ["5", 1],
            # Editing must use the latent dimensions returned by the reference encoder.
            "latent_image": ["5", 2] if refs else ["6", 0],
            "seed": int(seed) % 2_147_483_648,
            "steps": max(10, min(50, int(steps))),
            "cfg": 1.0,
            "sampler_name": "euler",
            "scheduler": "simple",
            "denoise": 1.0,
        },
    }
    graph["8"] = {
        "class_type": "VAEDecode",
        "inputs": {
            "samples": ["7", 0],
            "vae": ["4", 0],
        },
    }
    graph["9"] = {
        "class_type": "SaveImage",
        "inputs": {
            "images": ["8", 0],
            "filename_prefix": filename_prefix,
        },
    }
    return graph


def build_flux2_dev_model_workflow(
    *,
    prompt_text: str,
    width: int,
    height: int,
    dit_name: str,
    clip_name: str,
    vae_name: str,
    reference_images: list[str] | None = None,
    seed: int = 42,
    steps: int = 28,
    guidance: float = 4.0,
    filename_prefix: str = "colabone_model_flux2",
) -> dict[str, Any]:
    """Build native ComfyUI v0.46.0 FLUX.2 [dev] API graph with ReferenceLatent anchoring."""
    w = _snap_dim(width, multiple=32)
    h = _snap_dim(height, multiple=32)
    refs = [str(r).strip() for r in (reference_images or []) if str(r).strip()][:8]

    graph: dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": dit_name,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": clip_name,
                "type": "flux2",
                "device": "default",
            },
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {
                "vae_name": vae_name,
            },
        },
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "clip": ["2", 0],
                "text": str(prompt_text or "").strip(),
            },
        },
        "5": {
            "class_type": "FluxGuidance",
            "inputs": {
                "conditioning": ["4", 0],
                "guidance": float(guidance),
            },
        },
    }

    cond_ref: list[Any] = ["5", 0]
    for idx, img_name in enumerate(refs, start=1):
        base_id = 100 + idx * 10
        load_id = str(base_id)
        scale_id = str(base_id + 1)
        enc_id = str(base_id + 2)
        ref_id = str(base_id + 3)
        graph[load_id] = {
            "class_type": "LoadImage",
            "inputs": {"image": img_name},
        }
        graph[scale_id] = {
            "class_type": "ImageScaleToTotalPixels",
            "inputs": {
                "image": [load_id, 0],
                "upscale_method": "lanczos",
                "megapixels": 1.5,
                "resolution_steps": 1,
            },
        }
        graph[enc_id] = {
            "class_type": "VAEEncode",
            "inputs": {
                "pixels": [scale_id, 0],
                "vae": ["3", 0],
            },
        }
        graph[ref_id] = {
            "class_type": "ReferenceLatent",
            "inputs": {
                "conditioning": cond_ref,
                "latent": [enc_id, 0],
            },
        }
        cond_ref = [ref_id, 0]

    graph["6"] = {
        "class_type": "EmptyFlux2LatentImage",
        "inputs": {
            "width": w,
            "height": h,
            "batch_size": 1,
        },
    }
    graph["7"] = {
        "class_type": "Flux2Scheduler",
        "inputs": {
            "steps": max(10, min(45, int(steps))),
            "width": w,
            "height": h,
        },
    }
    graph["8"] = {
        "class_type": "KSamplerSelect",
        "inputs": {
            "sampler_name": "euler",
        },
    }
    graph["9"] = {
        "class_type": "RandomNoise",
        "inputs": {
            "noise_seed": int(seed) % 2_147_483_648,
        },
    }
    graph["10"] = {
        "class_type": "BasicGuider",
        "inputs": {
            "model": ["1", 0],
            "conditioning": cond_ref,
        },
    }
    graph["11"] = {
        "class_type": "SamplerCustomAdvanced",
        "inputs": {
            "noise": ["9", 0],
            "guider": ["10", 0],
            "sampler": ["8", 0],
            "sigmas": ["7", 0],
            "latent_image": ["6", 0],
        },
    }
    graph["12"] = {
        "class_type": "VAEDecode",
        "inputs": {
            "samples": ["11", 0],
            "vae": ["3", 0],
        },
    }
    graph["13"] = {
        "class_type": "SaveImage",
        "inputs": {
            "images": ["12", 0],
            "filename_prefix": filename_prefix,
        },
    }
    return graph


def _decode_data_url_bytes(raw: str) -> bytes:
    trimmed = str(raw or "").strip()
    if not trimmed:
        raise ValueError("缺少参考图像内容")
    b64 = trimmed
    if trimmed.startswith("data:"):
        comma = trimmed.find(",")
        if comma <= 5 or not trimmed[:comma].lower().endswith(";base64"):
            raise ValueError("参考图像 Data URL 格式不合法")
        b64 = trimmed[comma + 1 :].strip()
    if len(b64) > ((COLABONE_MODEL_GEN_MAX_IMAGE_BYTES + 2) // 3) * 4:
        raise ValueError("参考图像超过 24 MB 上限")
    try:
        data = base64.b64decode(b64, validate=True)
    except Exception as exc:
        raise ValueError(f"解码参考图像失败：{exc}") from exc
    if not data:
        raise ValueError("参考图像为空")
    if len(data) > COLABONE_MODEL_GEN_MAX_IMAGE_BYTES:
        raise ValueError("参考图像超过 24 MB 上限")
    return data


class ColabOneFashionModelGenRunner:
    """Remote dual-engine open-source AI model generator (Qwen-Image-2.1 & FLUX.2 [dev])."""

    def __init__(self, comfy_manager: Any):
        self.comfy = comfy_manager
        self.runtime = comfy_manager.runtime

    def _detect_gpu_total_mib(self) -> int | None:
        gpu_fn = getattr(self.runtime, "gpu_info", None)
        if not callable(gpu_fn):
            return None
        try:
            info = gpu_fn() or {}
            total = info.get("total_mib")
            if isinstance(total, (int, float)) and total > 0:
                return int(total)
        except Exception:
            pass
        return None

    def ensure_ready(
        self,
        task: Any,
        *,
        engine: str,
        precision_mode: str = "auto",
        hf_token: str = "",
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        """Preflight hardware, download/verify pinned weights, and ensure ComfyUI is running."""
        eng = resolve_colabone_model_gen_engine(engine)
        gpu_mib = self._detect_gpu_total_mib()
        tier, required_models, filenames = resolve_colabone_model_gen_models(
            eng, precision_mode=precision_mode, gpu_total_mib=gpu_mib
        )
        total_bytes = sum(int(m["size"]) for m in required_models)
        wf_stub: dict[str, Any] = {
            "id": f"fashion-model-gen-{eng}",
            "name": (
                "AI 模特生成 · Qwen-Image-2.1"
                if eng == "colab_qwen21"
                else "AI 模特生成 · FLUX.2 [dev]"
            ),
            "models": required_models,
            "custom_nodes": [],
            "node_patches": [],
            "pip_packages": [],
            "min_vram_mib": COLABONE_MODEL_GEN_MIN_VRAM_MIB,
            "min_disk_mib": int(total_bytes // (1024 * 1024)) + 4096,
        }
        tier_label_map = {
            "bf16": "BF16 原生全精度",
            "int8": "INT8 旋转校准精度",
            "fp8_bf16": "FP8 DiT + BF16 文本编码器",
            "fp8": "FP8 高效精度",
        }
        tier_label = tier_label_map.get(tier, tier.upper())
        eng_title = (
            "Qwen-Image-2.1" if eng == "colab_qwen21" else "FLUX.2 [dev]"
        )
        prep_msg = f"正在检查远端显存与部署 {eng_title}（{tier_label}）..."
        task.update(progress=0.04, message=prep_msg, monotonic_progress=True)
        task.note(prep_msg)
        self.comfy.ensure_template_ready(
            task,
            wf_stub,
            hf_token=hf_token,
            progress_range=(0.04, 0.45),
        )
        task.check()
        ready_msg = f"{eng_title}（{tier_label}）模型与 ComfyUI 引擎部署就绪"
        task.update(
            progress=0.46,
            message=ready_msg,
            transfer=None,
            monotonic_progress=True,
        )
        task.note(ready_msg)
        return tier, filenames, wf_stub

    def generate(self, payload: dict[str, Any], *, task: Any) -> dict[str, Any]:
        """Generate using a real task reserved by the runtime's GPU lifecycle gate."""
        step = str(payload.get("step") or "hero").strip().lower()
        if step not in ("hero", "views"):
            raise ValueError("不支持的模特生成步骤，仅支持 hero 或 views")
        prompt = str(payload.get("prompt") or "").strip()
        if len(prompt) > 8000 or (step == "hero" and not prompt):
            raise ValueError("模特生成提示词不能为空，且不能超过 8000 字符")
        roles = payload.get("views") or ["side", "back", "closeup"]
        allowed_roles = {"front", "side", "back", "closeup", "full_body", "auto"}
        if not isinstance(roles, list) or len(roles) > 6 or any(
            not isinstance(role, str) or role not in allowed_roles for role in roles
        ):
            raise ValueError("模特视角参数不合法")
        prompts = payload.get("view_prompts") or {}
        if not isinstance(prompts, dict) or len(prompts) > 6 or any(
            role not in allowed_roles or not isinstance(value, str) or len(value) > 8000
            for role, value in prompts.items()
        ):
            raise ValueError("视角提示词参数不合法")
        payload = dict(payload, views=list(dict.fromkeys(roles)))
        engine = resolve_colabone_model_gen_engine(payload.get("engine"))
        precision_mode = str(payload.get("precision_mode") or "auto").strip().lower()
        hf_token = str(payload.get("hf_token") or "").strip()
        width = _snap_dim(int(payload.get("width") or 1152), multiple=32)
        height = _snap_dim(int(payload.get("height") or 1536), multiple=32)
        task.check()
        uploaded_io_inputs: list[str] = []
        with tempfile.TemporaryDirectory(prefix="colabone-modelgen-") as tmp_str:
            work_dir = Path(tmp_str)
            # Reject invalid image data before downloading weights or touching the GPU.
            if step == "views":
                hero_src = work_dir / "hero_anchor.png"
                hero_src.write_bytes(_decode_data_url_bytes(str(payload.get("hero_data_url") or "")))
                _validate_fashion_image_input(hero_src, "正面定妆锚点图")
            try:
                tier, filenames, wf_stub = self.ensure_ready(
                    task, engine=engine, precision_mode=precision_mode, hf_token=hf_token
                )
                args = dict(
                    task=task, wf_stub=wf_stub, engine=engine, tier=tier,
                    filenames=filenames, payload=payload, width=width,
                    height=height, work_dir=work_dir,
                )
                if step == "hero":
                    return self._run_hero(**args)
                return self._run_views(**args, uploaded_tracker=uploaded_io_inputs)
            finally:
                try:
                    if uploaded_io_inputs:
                        self.comfy.fashion_tryon._cleanup_comfy_io_inputs(uploaded_io_inputs)
                except Exception:
                    task.note("清理临时参考图失败", "warning")
                finally:
                    try:
                        self.comfy.free_memory(unload_models=True)
                    except Exception:
                        pass

    def _build_graph(
        self,
        *,
        engine: str,
        prompt_text: str,
        width: int,
        height: int,
        filenames: dict[str, str],
        reference_images: list[str] | None,
        seed: int,
        filename_prefix: str,
        steps: int | None = None,
    ) -> dict[str, Any]:
        if engine == "colab_flux2":
            eff_steps = int(steps) if steps is not None else 28
            return build_flux2_dev_model_workflow(
                prompt_text=prompt_text,
                width=width,
                height=height,
                dit_name=filenames["dit"],
                clip_name=filenames["clip"],
                vae_name=filenames["vae"],
                reference_images=reference_images,
                seed=seed,
                steps=eff_steps,
                filename_prefix=filename_prefix,
            )
        eff_steps = int(steps) if steps is not None else 32
        return build_qwen_image_21_model_workflow(
            prompt_text=prompt_text,
            width=width,
            height=height,
            dit_name=filenames["dit"],
            clip_name=filenames["clip"],
            vae_name=filenames["vae"],
            reference_images=reference_images,
            seed=seed,
            steps=eff_steps,
            filename_prefix=filename_prefix,
        )

    def _encode_result(
        self, raw_outputs: list[dict[str, Any]], *, role: str, filename: str, seed: int,
    ) -> dict[str, Any]:
        try:
            output_path = Path(raw_outputs[0]["path"])
            if output_path.stat().st_size > COLABONE_MODEL_GEN_MAX_IMAGE_BYTES:
                raise RuntimeError("生成图像超过 24 MB 上限")
            image_bytes = output_path.read_bytes()
            if not image_bytes:
                raise RuntimeError("生成图像为空")
            return {
                "id": hashlib.sha256(image_bytes).hexdigest()[:12],
                "role": role,
                "filename": filename,
                "mime": "image/png",
                "data_url": "data:image/png;base64," + base64.b64encode(image_bytes).decode("ascii"),
                "seed": seed,
            }
        finally:
            self.comfy.fashion_tryon._cleanup_comfy_io_output(raw_outputs)

    def _run_hero(
        self,
        *,
        task: Any,
        wf_stub: dict[str, Any],
        engine: str,
        tier: str,
        filenames: dict[str, str],
        payload: dict[str, Any],
        width: int,
        height: int,
        work_dir: Path,
    ) -> dict[str, Any]:
        prompt_text = str(payload.get("prompt") or "").strip()
        if not prompt_text:
            raise ValueError("模特生成提示词不能为空")
        count = max(1, min(4, int(payload.get("count") or 2)))
        steps = int(payload["steps"]) if payload.get("steps") is not None else None
        base_seed = int(payload["seed"]) if payload.get("seed") is not None else random.randint(1000, 999_999_999)

        candidates: list[dict[str, Any]] = []
        for idx in range(count):
            task.check()
            seed = (base_seed + idx * 7919) % 2_147_483_648
            seg_lo = 0.48 + 0.48 * (idx / count)
            seg_hi = 0.48 + 0.48 * ((idx + 1) / count)
            task.update(
                progress=seg_lo,
                message=f"正在生成正面定妆候选 {idx + 1}/{count}（{width}×{height}）...",
                transfer=None,
                monotonic_progress=True,
            )
            graph = self._build_graph(
                engine=engine,
                prompt_text=prompt_text,
                width=width,
                height=height,
                filenames=filenames,
                reference_images=None,
                seed=seed,
                filename_prefix=f"colabone_model_hero_{idx + 1}",
                steps=steps,
            )
            raw_out = self.comfy._execute_single_prompt(
                task,
                wf_stub,
                graph,
                progress_range=(seg_lo, seg_hi),
                segment_label=f"定妆候选 {idx + 1}/{count}",
                save_to_store=False,
                output_dir=work_dir,
            )
            if not raw_out:
                continue
            candidates.append(self._encode_result(
                raw_out, role="front", filename=f"model_hero_{idx + 1}.png", seed=seed,
            ))
        if not candidates:
            raise RuntimeError("远端开源模型未返回定妆候选图，请稍后重试")
        return {
            "ok": True,
            "engine": engine,
            "precision": tier,
            "prompt_en": prompt_text,
            "candidates": candidates,
        }

    def _run_views(
        self,
        *,
        task: Any,
        wf_stub: dict[str, Any],
        engine: str,
        tier: str,
        filenames: dict[str, str],
        payload: dict[str, Any],
        width: int,
        height: int,
        work_dir: Path,
        uploaded_tracker: list[str],
    ) -> dict[str, Any]:
        hero_bytes = _decode_data_url_bytes(str(payload.get("hero_data_url") or ""))
        hero_src = work_dir / "hero_anchor.png"
        hero_src.write_bytes(hero_bytes)
        _validate_fashion_image_input(hero_src, "正面定妆锚点图")
        up_fn, up_fp = _prepare_opaque_rgb_upload(
            str(payload.get("hero_filename") or "hero_anchor.png"),
            hero_src,
            stem="model_hero_anchor",
            work_dir=work_dir,
        )
        uploaded_hero_name = self.comfy._upload_input_file(up_fn, up_fp)
        if not uploaded_hero_name:
            raise RuntimeError("正面定妆锚点图上传失败")
        uploaded_tracker.append(uploaded_hero_name)

        raw_views = payload.get("views") or ["side", "back", "closeup"]
        roles = [str(v).strip().lower() for v in raw_views if str(v).strip()][:6]
        if not roles:
            roles = ["side", "back", "closeup"]
        view_prompts = payload.get("view_prompts") or {}
        base_prompt = str(payload.get("prompt") or "").strip()
        steps = int(payload["steps"]) if payload.get("steps") is not None else None
        base_seed = int(payload["seed"]) if payload.get("seed") is not None else random.randint(1000, 999_999_999)

        role_labels_zh = {
            "front": "正面全身",
            "side": "45度侧面全身",
            "back": "背面全身",
            "closeup": "面部与发型特写",
            "full_body": "全身自然姿态",
        }
        results: list[dict[str, Any]] = []
        total = len(roles)
        for idx, role in enumerate(roles):
            task.check()
            role_label = role_labels_zh.get(role, role)
            vp = str(view_prompts.get(role) or base_prompt).strip()
            if not vp:
                vp = f"严格保持参考图同一人物，生成{role_label}棚拍定妆照。"
            vw, vh = (1152, 1440) if role == "closeup" else (width, height)
            seed = (base_seed + (idx + 1) * 4219) % 2_147_483_648
            seg_lo = 0.48 + 0.48 * (idx / total)
            seg_hi = 0.48 + 0.48 * ((idx + 1) / total)
            task.update(
                progress=seg_lo,
                message=f"正在锚定正面形象生成多视角 {idx + 1}/{total}（{role_label} · {vw}×{vh}）...",
                transfer=None,
                monotonic_progress=True,
            )
            graph = self._build_graph(
                engine=engine,
                prompt_text=vp,
                width=vw,
                height=vh,
                filenames=filenames,
                reference_images=[uploaded_hero_name],
                seed=seed,
                filename_prefix=f"colabone_model_{role}",
                steps=steps,
            )
            raw_out = self.comfy._execute_single_prompt(
                task,
                wf_stub,
                graph,
                progress_range=(seg_lo, seg_hi),
                segment_label=f"多视角 {role_label} ({idx + 1}/{total})",
                save_to_store=False,
                output_dir=work_dir,
            )
            if not raw_out:
                continue
            results.append(self._encode_result(
                raw_out, role=role, filename=f"model_{role}.png", seed=seed,
            ))
        if not results:
            raise RuntimeError("远端开源模型未返回多视角图像，请稍后重试")
        return {
            "ok": True,
            "engine": engine,
            "precision": tier,
            "views": results,
        }
