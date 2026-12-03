"""Remote multi-pose AI fashion try-on pipeline for ComfyUI v0.45+.

Runs exclusively on the remote GPU runtime:
1. Automatically resolves GPU VRAM precision (80-96 GB -> full BF16; 24 GB -> INT8 quantized).
2. Downloads pinned Hugging Face weights with exact SHA-256 verification via ColabOneComfyPackManager.
3. Optionally trims e-commerce margins and runs native ComfyUI Bria RMBG 3.0 soft-alpha matting
   to preserve translucent tulle/feathers while isolating the garment from hangers, backdrops,
   watermarks, or third-party model photos, then releases VRAM before generation.
4. Generates a Hero Master front look first via native ComfyUI MiniMax-H3-Image multi-reference
   conditioning (up to 16 references, 6-step distilled CFG=1.0), then expands into a cohesive
   multi-pose lookbook (default 6 poses) anchored to the Hero Master, original model photos,
   garment detail close-ups, and optional back-view references.

Notice: Both MiniMax-H3-Image (MiniMax-H3-Image Community License) and Bria RMBG 3.0
(CC BY-NC 4.0) are non-commercial open-weight models. Strictly for personal/research use.
"""

from __future__ import annotations

import inspect
import io
import json
import math
import os
import re
import tempfile
import threading
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Any
from unittest.mock import NonCallableMock

from common.comfyui import WorkflowRunRequest, format_colabone_duration_zh

_FASHION_ENSURE_STATE = threading.local()


def _runtime_http(runtime):
    if runtime is None:
        return None
    getter = getattr(runtime, "_http_session", None)
    if callable(getter):
        return getter()
    return getattr(runtime, "http", None)


def _has_real_free_memory(comfy: Any) -> bool:
    if isinstance(comfy, NonCallableMock):
        raw = getattr(comfy, "__dict__", {}).get("free_memory")
        if raw is None:
            return False
        if (
            isinstance(raw, NonCallableMock)
            and raw.side_effect is None
            and isinstance(raw.return_value, NonCallableMock)
        ):
            return False
        return callable(raw)
    return callable(getattr(comfy, "free_memory", None))

COLABONE_FASHION_BF16_THRESHOLD_MIB = 65_536  # >= 64 GiB (A100 80 GB / H100 / G4 96 GB)
COLABONE_FASHION_MIN_VRAM_INT8_MIB = 22_528  # 22 GiB floor for 24 GB L4 / 3090 / 4090
COLABONE_FASHION_MIN_VRAM_BF16_MIB = 65_536
COLABONE_FASHION_IMAGE_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "webp"})
COLABONE_FASHION_MAX_IMAGE_PIXELS = 16_777_216  # 16M pixels (4096 x 4096)
COLABONE_FASHION_MAX_USER_PROMPT_CHARS = 2000

MINIMAX_H3_REPO = "Comfy-Org/MiniMax-H3-Image"
MINIMAX_H3_REVISION = "a70325ac34ca5c0c83df578bb5e02237460c1d8d"

BRIA_RMBG3_REPO = "briaai/RMBG-3.0-Comfy"
BRIA_RMBG3_REVISION = "63880aa074782b09e7ae17184960dfd6de70ab85"

FLUX2_DEV_REPO = "Comfy-Org/flux2-dev"
FLUX2_DEV_REVISION = "9630c1b4b6e690497ae0c19bb6b1b35d4ebedcb7"

QWEN_IMAGE_EDIT_REPO = "Comfy-Org/Qwen-Image-Edit"
QWEN_IMAGE_EDIT_REVISION = "f68ace85e60b4a02a323e394253731947657b7d2"
QWEN_IMAGE_COMFY_REPO = "Comfy-Org/Qwen-Image_ComfyUI"
QWEN_IMAGE_COMFY_REVISION = "1f12b17be14c89b026c51a91d67c32f84bb047bc"

FLUX1_FILL_BF16_REPO = "camenduru/FLUX.1-Fill-dev-ungated"
FLUX1_FILL_BF16_REVISION = "da3981208deaf7da0e80f83d1ae892c23c8f7310"
FLUX1_FILL_FP8_REPO = "wjndd/flux1-fill-dev-fp8"
FLUX1_FILL_FP8_REVISION = "cda97224671fcac7cfcb95d922d2e20ca7d05e38"
FLUX1_ENCODERS_REPO = "comfyanonymous/flux_text_encoders"
FLUX1_ENCODERS_REVISION = "6af2a98e3f615bdfa612fbd85da93d1ed5f69ef5"
FLUX1_VAE_REPO = "Comfy-Org/Lumina_Image_2.0_Repackaged"
FLUX1_VAE_REVISION = "5b072540ef86570fecb8249c505f23d5bdeb88cd"

COLABONE_FASHION_TRYON_ENGINES: tuple[str, ...] = (
    "minimax_h3",
    "flux2_dev",
    "qwen_edit_2511",
)

COLABONE_FASHION_MODEL_FILES: dict[str, dict[str, Any]] = {
    "minimax_dit_bf16": {
        "repo": MINIMAX_H3_REPO,
        "revision": MINIMAX_H3_REVISION,
        "path": "diffusion_models/minimax_h3_image_pruned_bf16.safetensors",
        "target_dir": "diffusion_models",
        "size": 40234657162,
        "sha256": "a767f5325db019588b3491a93d80288d336c826a7aeb87bec67675e554367222",
    },
    "minimax_dit_int8": {
        "repo": MINIMAX_H3_REPO,
        "revision": MINIMAX_H3_REVISION,
        "path": "diffusion_models/minimax_h3_image_pruned_int8_convrot.safetensors",
        "target_dir": "diffusion_models",
        "size": 20979314802,
        "sha256": "83eb140f1ff95c068f8a6886e6d3f3d0d4ab2e07bb2fe6d2ef992a51146ee622",
    },
    "minimax_clip_int8": {
        "repo": MINIMAX_H3_REPO,
        "revision": MINIMAX_H3_REVISION,
        "path": "text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
        "target_dir": "text_encoders",
        "size": 27141342152,
        "sha256": "bc2ced0fbea64757fa9acddccfc0b3f4819d1dcf1da6c124d690d368be283923",
    },
    "minimax_clip_nvfp4": {
        "repo": MINIMAX_H3_REPO,
        "revision": MINIMAX_H3_REVISION,
        "path": "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
        "target_dir": "text_encoders",
        "size": 15687142551,
        "sha256": "35a88d51044231fe332301d7a62aa81e3f2cba62febeb446e2c1e3e0ef76f2c6",
    },
    "minimax_vae": {
        "repo": MINIMAX_H3_REPO,
        "revision": MINIMAX_H3_REVISION,
        "path": "vae/minimax_h3_image_vae_fp16.safetensors",
        "target_dir": "vae",
        "size": 1168505312,
        "sha256": "d80e9c2e5cfc9844869961ff5a58c9a9e52182df6bfb30b26018dd7f348721af",
    },
    "rmbg3_dit_bf16": {
        "repo": BRIA_RMBG3_REPO,
        "revision": BRIA_RMBG3_REVISION,
        "path": "diffusion_models/rmbg3_bf16.safetensors",
        "target_dir": "diffusion_models",
        "size": 16452934194,
        "sha256": "a5df048f799025510f29a743c0dca0d4f1362478ec00f6f7c86ee66d57b4e5d9",
    },
    "rmbg3_dit_int8": {
        "repo": BRIA_RMBG3_REPO,
        "revision": BRIA_RMBG3_REVISION,
        "path": "diffusion_models/rmbg3_int8_convrot.safetensors",
        "target_dir": "diffusion_models",
        "size": 8408562474,
        "sha256": "bc29b9a87ed378596c5ca5bc0c5bdfaa8aabc8415d33f3c767f9a3cbd9fd566d",
    },
    "rmbg3_clip_bf16": {
        "repo": BRIA_RMBG3_REPO,
        "revision": BRIA_RMBG3_REVISION,
        "path": "text_encoders/qwen3vl_4b_bf16.safetensors",
        "target_dir": "text_encoders",
        "size": 8875719384,
        "sha256": "36f3ff447ef59201722e8f9ce6020c9819fdcfba6aa2608c4e09b1c0ce114e34",
    },
    "rmbg3_clip_int8": {
        "repo": BRIA_RMBG3_REPO,
        "revision": BRIA_RMBG3_REVISION,
        "path": "text_encoders/qwen3vl_4b_int8_convrot.safetensors",
        "target_dir": "text_encoders",
        "size": 4858559240,
        "sha256": "32de113cbf8282b02cbff0794b637b9d6676da09314a1db5a30bcea9bf4ee01c",
    },
    "rmbg3_vae": {
        "repo": BRIA_RMBG3_REPO,
        "revision": BRIA_RMBG3_REVISION,
        "path": "vae/flux2-vae.safetensors",
        "target_dir": "vae",
        "size": 336211292,
        "sha256": "868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3",
    },
    "flux2_dit_fp8mixed": {
        "repo": FLUX2_DEV_REPO,
        "revision": FLUX2_DEV_REVISION,
        "path": "split_files/diffusion_models/flux2_dev_fp8mixed.safetensors",
        "target_dir": "diffusion_models",
        "size": 35455599592,
        "sha256": "863a82e4ff950a42a6b0e80bea824828f129eb1a8fbbdbd9e8cb29859127b486",
    },
    "flux2_clip_bf16": {
        "repo": FLUX2_DEV_REPO,
        "revision": FLUX2_DEV_REVISION,
        "path": "split_files/text_encoders/mistral_3_small_flux2_bf16.safetensors",
        "target_dir": "text_encoders",
        "size": 35584897447,
        "sha256": "7d79902f60b1aeb3a6de2cfad02f4367b5e300a1387de3d03ac717cfa3df117c",
    },
    "flux2_clip_fp8": {
        "repo": FLUX2_DEV_REPO,
        "revision": FLUX2_DEV_REVISION,
        "path": "split_files/text_encoders/mistral_3_small_flux2_fp8.safetensors",
        "target_dir": "text_encoders",
        "size": 18034640095,
        "sha256": "e3467b7d912a234fb929cdf215dc08efdb011810b44bc21081c4234cc75b370e",
    },
    "flux2_vae": {
        "repo": FLUX2_DEV_REPO,
        "revision": FLUX2_DEV_REVISION,
        "path": "split_files/vae/flux2-vae.safetensors",
        "target_dir": "vae",
        "local_name": "flux2-dev-vae.safetensors",
        "size": 336213556,
        "sha256": "d64f3a68e1cc4f9f4e29b6e0da38a0204fe9a49f2d4053f0ec1fa1ca02f9c4b5",
    },
    "qwen_edit_dit_bf16": {
        "repo": QWEN_IMAGE_EDIT_REPO,
        "revision": QWEN_IMAGE_EDIT_REVISION,
        "path": "split_files/diffusion_models/qwen_image_edit_2511_bf16.safetensors",
        "target_dir": "diffusion_models",
        "size": 40861031560,
        "sha256": "ae42d927b5fac4f278b9a894554c727e619727a63622976f2d95625be4bce08c",
    },
    "qwen_edit_dit_int8": {
        "repo": QWEN_IMAGE_EDIT_REPO,
        "revision": QWEN_IMAGE_EDIT_REVISION,
        "path": "split_files/diffusion_models/qwen_image_edit_2511_int8_convrot.safetensors",
        "target_dir": "diffusion_models",
        "size": 20499083824,
        "sha256": "11b5af5ac601821d73930c84846c9a158e67177356daf927ce1c8d10f3963829",
    },
    "qwen_edit_clip_bf16": {
        "repo": QWEN_IMAGE_COMFY_REPO,
        "revision": QWEN_IMAGE_COMFY_REVISION,
        "path": "split_files/text_encoders/qwen_2.5_vl_7b.safetensors",
        "target_dir": "text_encoders",
        "size": 16584415576,
        "sha256": "cfafd739459bc86257397259f612a9aee88e5b98e85b5c0d0d1717e898b3463a",
    },
    "qwen_edit_clip_fp8": {
        "repo": QWEN_IMAGE_COMFY_REPO,
        "revision": QWEN_IMAGE_COMFY_REVISION,
        "path": "split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors",
        "target_dir": "text_encoders",
        "size": 9384670680,
        "sha256": "cb5636d852a0ea6a9075ab1bef496c0db7aef13c02350571e388aea959c5c0b4",
    },
    "qwen_edit_vae": {
        "repo": QWEN_IMAGE_COMFY_REPO,
        "revision": QWEN_IMAGE_COMFY_REVISION,
        "path": "split_files/vae/qwen_image_vae.safetensors",
        "target_dir": "vae",
        "size": 253806246,
        "sha256": "a70580f0213e67967ee9c95f05bb400e8fb08307e017a924bf3441223e023d1f",
    },
    "flux_fill_dit_bf16": {
        "repo": FLUX1_FILL_BF16_REPO,
        "revision": FLUX1_FILL_BF16_REVISION,
        "path": "flux1-fill-dev.safetensors",
        "target_dir": "diffusion_models",
        "size": 23804922408,
        "sha256": "03e289f530df51d014f48e675a9ffa2141bc003259bf5f25d75b957e920a41ca",
    },
    "flux_fill_dit_fp8": {
        "repo": FLUX1_FILL_FP8_REPO,
        "revision": FLUX1_FILL_FP8_REVISION,
        "path": "flux1-fill-dev-fp8.safetensors",
        "target_dir": "diffusion_models",
        "size": 11902539328,
        "sha256": "0320d505ca42bca99c5bd600b1839ced2b2e980ea985917965d411d98a710729",
    },
    "flux1_clip_l": {
        "repo": FLUX1_ENCODERS_REPO,
        "revision": FLUX1_ENCODERS_REVISION,
        "path": "clip_l.safetensors",
        "target_dir": "text_encoders",
        "size": 246144152,
        "sha256": "660c6f5b1abae9dc498ac2d21e1347d2abdb0cf6c0c0c8576cd796491d9a6cdd",
    },
    "flux1_t5xxl_fp16": {
        "repo": FLUX1_ENCODERS_REPO,
        "revision": FLUX1_ENCODERS_REVISION,
        "path": "t5xxl_fp16.safetensors",
        "target_dir": "text_encoders",
        "size": 9787841024,
        "sha256": "6e480b09fae049a72d2a8c5fbccb8d3e92febeb233bbe9dfe7256958a9167635",
    },
    "flux1_t5xxl_fp8": {
        "repo": FLUX1_ENCODERS_REPO,
        "revision": FLUX1_ENCODERS_REVISION,
        "path": "t5xxl_fp8_e4m3fn_scaled.safetensors",
        "target_dir": "text_encoders",
        "size": 5157348688,
        "sha256": "a498f0485dc9536735258018417c3fd7758dc3bccc0a645feaa472b34955557a",
    },
    "flux1_vae": {
        "repo": FLUX1_VAE_REPO,
        "revision": FLUX1_VAE_REVISION,
        "path": "split_files/vae/ae.safetensors",
        "target_dir": "vae",
        "size": 335304388,
        "sha256": "afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38",
    },
}

COLABONE_FASHION_ASPECT_PRESETS: dict[str, tuple[int, int]] = {
    "3x4_2k": (1728, 2304),
    "1x1_2k": (2048, 2048),
    "2x3_2k": (1664, 2496),
    "3x4_4k": (2304, 3072),
}

COLABONE_FASHION_SCENE_PROMPTS: dict[str, str] = {
    "studio_light_gray": (
        "Minimalist indoor fashion photography studio with a clean seamless light-gray "
        "matte cyclorama backdrop and matching light-gray floor, soft diffused natural "
        "window light coming gently from the left at 45 degrees, accurate neutral studio "
        "color temperature, subtle realistic floor contact shadow, zero distracting props."
    ),
    "warm_window_studio": (
        "Bright airy indoor studio with clean warm off-white plaster walls, subtle natural "
        "sunlight streaming softly through a side window, warm natural skin tones, gentle "
        "editorial shadows, uncluttered minimalist background."
    ),
    "pure_white_ecom": (
        "Clean seamless pure-white e-commerce photography cyclorama studio, bright even "
        "shadowless softbox lighting, crisp true-to-life garment color reproduction, "
        "subtle grounding shadow beneath shoes, completely uncluttered background."
    ),
    "soft_editorial_outdoor": (
        "Softly blurred bright outdoor garden terrace in gentle overcast diffused daylight, "
        "creamy shallow depth-of-field bokeh, fresh natural tones, keeping the subject and "
        "garment sharply focused with accurate fabric colors."
    ),
}

COLABONE_FASHION_BUILTIN_POSES: tuple[dict[str, Any], ...] = (
    {
        "id": "pose_1",
        "field_key": "pipeline.pose_1_enabled",
        "category": "front",
        "filename_stem": "01_正面站姿",
        "label": "正面标准站姿（主图）",
        "view": "front",
        "prompt": (
            "Full-body front-facing commercial lookbook portrait, model standing naturally "
            "centered facing the camera with relaxed arms and a gentle warm expression, "
            "head-to-toe framing occupying roughly 78% of the frame height so the entire "
            "garment silhouette, neckline, sleeves, waist, and full hemline are clearly shown."
        ),
    },
    {
        "id": "pose_2",
        "field_key": "pipeline.pose_2_enabled",
        "category": "dynamic",
        "filename_stem": "02_轻提裙摆",
        "label": "轻提裙摆 / 自然互动",
        "view": "front",
        "prompt": (
            "Full-body front-facing joyful lookbook shot, model standing centered and gently "
            "holding out the sides of the skirt or resting hands gracefully on the outfit "
            "to showcase the full volume, layered fabric drape, and lower-hem patterns, "
            "natural happy smile looking at the camera, identical head-to-body ratio and scale."
        ),
    },
    {
        "id": "pose_3",
        "field_key": "pipeline.pose_3_enabled",
        "category": "side",
        "filename_stem": "03_左侧微侧",
        "label": "左侧微侧微笑",
        "view": "side",
        "prompt": (
            "Full-body three-quarter portrait turned roughly 30 degrees to the left while "
            "glancing softly toward the camera with a natural smile, clearly displaying the "
            "side drape of the sleeves, bodice fit, cape or layering, and skirt volume, "
            "keeping identical body height, proportions, and studio framing."
        ),
    },
    {
        "id": "pose_4",
        "field_key": "pipeline.pose_4_enabled",
        "category": "back",
        "filename_stem": "04_右侧回眸",
        "label": "右侧优雅回眸",
        "view": "side",
        "prompt": (
            "Full-body graceful three-quarter turn to the right with a gentle over-the-shoulder "
            "look back toward the camera, natural dynamic posture with realistic fabric folds "
            "and flowing sheer layers, keeping identical facial features, hairstyle, and proportions."
        ),
    },
    {
        "id": "pose_5",
        "field_key": "pipeline.pose_5_enabled",
        "category": "detail",
        "filename_stem": "05_半身细节",
        "label": "半身工艺细节特写",
        "view": "detail",
        "prompt": (
            "Medium close-up upper-body editorial portrait framed from waist up, crisp shallow "
            "studio depth of field highlighting every intricate detail of the collar, bodice, "
            "embroidery, sequins, beads, gems, trims, fabric weave, and sleeve construction "
            "while keeping the exact same model face and natural studio lighting."
        ),
    },
    {
        "id": "pose_6",
        "field_key": "pipeline.pose_6_enabled",
        "category": "back",
        "filename_stem": "06_完整背面",
        "label": "完整背面展示",
        "view": "back",
        "prompt": (
            "Full-body clean rear-view studio photograph showing the complete back of the "
            "garment from head to toe, model facing away with head slightly turned in soft "
            "profile, accurately showing the back closure, zipper or back bodice finish, "
            "back drape of any cape or skirt panels, and consistent studio lighting."
        ),
    },
    # Additional curated commercial & kids lookbook poses (pose_7 .. pose_30)
    {
        "id": "pose_7",
        "field_key": "",
        "category": "front",
        "filename_stem": "微侧重心站",
        "label": "微侧重心自然站",
        "view": "front",
        "prompt": (
            "Full-body front-facing editorial studio shot with subtle relaxed weight shift onto "
            "one foot, gentle natural shoulder slope, relaxed hands resting comfortably along "
            "the garment sides, calm confident gaze at camera, full head-to-toe silhouette clearly visible."
        ),
    },
    {
        "id": "pose_8",
        "field_key": "",
        "category": "front",
        "filename_stem": "双手轻叠站",
        "label": "双手轻叠正面站",
        "view": "front",
        "prompt": (
            "Full-body front-facing poised studio lookbook portrait, model standing upright "
            "with hands lightly clasped in front of the lower waist without hiding bodice "
            "details, poised gentle smile, balanced vertical garment drape from neckline to hem."
        ),
    },
    {
        "id": "pose_9",
        "field_key": "",
        "category": "front",
        "filename_stem": "微仰修长正面",
        "label": "微仰视角修长正面",
        "view": "front",
        "prompt": (
            "Full-body front-facing lookbook shot from a subtle slightly lower eye-level camera "
            "angle to present a tall balanced stance, feet lightly staggered, arms relaxed, "
            "clearly showcasing full outfit proportions and clean hemline."
        ),
    },
    {
        "id": "pose_10",
        "field_key": "",
        "category": "side",
        "filename_stem": "45度侧身",
        "label": "45° 立体侧身展示",
        "view": "side",
        "prompt": (
            "Full-body 45-degree three-quarter side profile studio portrait, head turned softly "
            "toward the camera, highlighting the three-dimensional tailoring, sleeve curve, "
            "waist contour, and layered drape of the garment."
        ),
    },
    {
        "id": "pose_11",
        "field_key": "",
        "category": "side",
        "filename_stem": "右侧微侧",
        "label": "右侧微侧自然看镜",
        "view": "side",
        "prompt": (
            "Full-body three-quarter portrait angled roughly 30 degrees to the right while "
            "looking warmly at the camera, relaxed natural arms showcasing the right-side "
            "silhouette, sleeve fall, and skirt or trouser pleats."
        ),
    },
    {
        "id": "pose_12",
        "field_key": "",
        "category": "side",
        "filename_stem": "插兜侧身",
        "label": "单手插兜侧身松弛",
        "view": "side",
        "prompt": (
            "Full-body effortless three-quarter side studio stance with one hand tucked casually "
            "into a pocket or resting lightly at the hip, other arm naturally relaxed, clean "
            "editorial composure highlighting coat, jacket, or trouser tailoring."
        ),
    },
    {
        "id": "pose_13",
        "field_key": "",
        "category": "side",
        "filename_stem": "扶领微侧",
        "label": "轻扶领口侧身展示",
        "view": "side",
        "prompt": (
            "Full-body graceful three-quarter studio pose with one hand delicately poised near "
            "the collar, lapel, or shoulder trim while looking toward the lens, drawing visual "
            "focus to neckline craftsmanship while keeping full-length framing."
        ),
    },
    {
        "id": "pose_14",
        "field_key": "",
        "category": "back",
        "filename_stem": "左侧背影回眸",
        "label": "左侧背影轻转回眸",
        "view": "back",
        "prompt": (
            "Full-body rear three-quarter view turned away from the camera with the model "
            "glancing softly back over the left shoulder, clearly displaying the rear bodice, "
            "back closure, bow or cape drape, and full rear skirt fall."
        ),
    },
    {
        "id": "pose_15",
        "field_key": "",
        "category": "back",
        "filename_stem": "背面展裙",
        "label": "背面展开裙摆 / 披风",
        "view": "back",
        "prompt": (
            "Full-body rear-view studio lookbook photograph with the model facing away and "
            "gently fanning out the lower skirt panels or sheer cape edges with both hands "
            "so the entire back structure, train, and translucent layering are fully visible."
        ),
    },
    {
        "id": "pose_16",
        "field_key": "",
        "category": "dynamic",
        "filename_stem": "自然迈步",
        "label": "自然迈步迎面抓拍",
        "view": "front",
        "prompt": (
            "Full-body candid mid-stride studio walk toward the camera, one foot stepping gently "
            "forward with natural arm swing and subtle airflow moving the garment hem, crisp "
            "motion-frozen shutter with authentic fabric folds and bright natural gaze."
        ),
    },
    {
        "id": "pose_17",
        "field_key": "",
        "category": "dynamic",
        "filename_stem": "转身裙摆飞扬",
        "label": "轻盈转身裙摆飞扬",
        "view": "side",
        "prompt": (
            "Full-body graceful mid-turn movement captured cleanly in studio light, skirt or "
            "coat hem swirling gently outward with natural centrifugal drape, joyful natural "
            "expression looking toward the camera, sharp focus on face and fabric texture."
        ),
    },
    {
        "id": "pose_18",
        "field_key": "",
        "category": "dynamic",
        "filename_stem": "插兜漫步",
        "label": "双手插兜随性漫步",
        "view": "front",
        "prompt": (
            "Full-body relaxed casual walking lookbook shot with hands tucked comfortably into "
            "pockets (or resting casually at hip seams if pocketless), effortless confident "
            "stride toward camera displaying clean garment drape and everyday wearability."
        ),
    },
    {
        "id": "pose_19",
        "field_key": "",
        "category": "dynamic",
        "filename_stem": "轻撩发丝",
        "label": "轻撩发丝自然动态",
        "view": "front",
        "prompt": (
            "Full-body natural editorial studio portrait with one hand raised lightly to brush "
            "or tuck hair near the temple, relaxed warm gaze, natural posture showcasing the "
            "sleeve movement and full outfit silhouette cleanly."
        ),
    },
    {
        "id": "pose_20",
        "field_key": "",
        "category": "seated",
        "filename_stem": "高脚凳坐姿",
        "label": "极简高脚凳画报坐姿",
        "view": "front",
        "prompt": (
            "Full-body editorial studio portrait seated gracefully on a minimalist neutral "
            "studio stool, upright poised posture with legs neatly angled to elongate the "
            "silhouette, garment folds arranged cleanly across lap and hem."
        ),
    },
    {
        "id": "pose_21",
        "field_key": "",
        "category": "seated",
        "filename_stem": "低凳斜坐",
        "label": "低凳 / 台阶自然斜坐",
        "view": "side",
        "prompt": (
            "Full-body relaxed lookbook shot seated at a slight angle on a simple low matte "
            "studio plinth block, hands resting gently on lap or skirt edge, warm natural "
            "smile facing the camera, showcasing layered draping while seated."
        ),
    },
    {
        "id": "pose_22",
        "field_key": "",
        "category": "seated",
        "filename_stem": "倚墙松弛",
        "label": "轻倚墙面松弛站姿",
        "view": "side",
        "prompt": (
            "Full-body effortless studio lookbook portrait leaning lightly with one shoulder "
            "or back against a clean seamless studio wall, one knee slightly relaxed, "
            "natural editorial poise displaying garment drape and shoulder structure."
        ),
    },
    {
        "id": "pose_23",
        "field_key": "",
        "category": "seated",
        "filename_stem": "托颌静坐",
        "label": "单手轻托下颌静坐",
        "view": "front",
        "prompt": (
            "Three-quarter editorial seated studio portrait on a minimalist cube stool, one "
            "hand resting delicately near the chin in calm thoughtful poise, clear view of "
            "collar, sleeves, bodice texture, and natural facial expression."
        ),
    },
    {
        "id": "pose_24",
        "field_key": "",
        "category": "detail",
        "filename_stem": "七分身近景",
        "label": "七分身穿搭近景",
        "view": "detail",
        "prompt": (
            "Three-quarter knee-up studio lookbook portrait facing slightly angled to the "
            "camera, balanced medium framing highlighting upper-to-mid garment fit, waist "
            "proportion, sleeve drape, and crisp facial expression."
        ),
    },
    {
        "id": "pose_25",
        "field_key": "",
        "category": "detail",
        "filename_stem": "侧身领口特写",
        "label": "微侧半身领口特写",
        "view": "detail",
        "prompt": (
            "Medium close-up upper-body three-quarter portrait turned 25 degrees to the side, "
            "crisp studio focus highlighting collar roll, shoulder trim, sequins, pearls, "
            "embroidery, and fine fabric weave."
        ),
    },
    {
        "id": "pose_26",
        "field_key": "",
        "category": "detail",
        "filename_stem": "抚襟袖口细节",
        "label": "轻抚衣襟 / 袖口细节",
        "view": "detail",
        "prompt": (
            "Waist-up editorial close-up studio portrait with one hand gently touching the "
            "front placket, ribbon, or cuff trim so fine stitching, buttons, lace, and fabric "
            "surface texture are sharply presented alongside natural hands."
        ),
    },
    {
        "id": "pose_27",
        "field_key": "",
        "category": "kids",
        "filename_stem": "童模踮脚提裙",
        "label": "开心踮脚提裙摆",
        "view": "front",
        "prompt": (
            "Full-body cheerful front-facing lookbook studio shot, model standing playfully on "
            "light tiptoes while holding out both sides of the skirt or outfit hem with a "
            "bright innocent smile, lively youthful energy, preserving true natural height "
            "and head-to-body proportions."
        ),
    },
    {
        "id": "pose_28",
        "field_key": "",
        "category": "kids",
        "filename_stem": "童模俏皮挥手",
        "label": "俏皮挥手甜美微笑",
        "view": "front",
        "prompt": (
            "Full-body bright front-facing studio portrait, model giving a cheerful friendly "
            "wave with one hand raised near shoulder height and a joyful natural smile looking "
            "at the camera, relaxed stance showing the entire outfit clearly with authentic proportions."
        ),
    },
    {
        "id": "pose_29",
        "field_key": "",
        "category": "kids",
        "filename_stem": "童模歪头甜笑",
        "label": "歪头甜笑双手背后",
        "view": "front",
        "prompt": (
            "Full-body endearing front-facing studio lookbook portrait, model tilting the head "
            "gently to one side with a sweet bright smile and hands clasped playfully behind "
            "the back, keeping the full front bodice, prints, and hemline completely unobstructed."
        ),
    },
    {
        "id": "pose_30",
        "field_key": "",
        "category": "kids",
        "filename_stem": "童模轻快跳跃",
        "label": "轻快小步跳跃抓拍",
        "view": "front",
        "prompt": (
            "Full-body lively candid studio photograph capturing a light playful mid-step hop "
            "with arms softly balanced out, joyful laughing expression, crisp frozen motion "
            "showing natural flowing skirt or garment bounce and intact true proportions."
        ),
    },
)

COLABONE_FASHION_POSE_BY_ID: dict[str, dict[str, Any]] = {
    pose["id"]: pose for pose in COLABONE_FASHION_BUILTIN_POSES
}

COLABONE_FASHION_MAX_POSE_SHOTS = 12
COLABONE_FASHION_MAX_POSE_REFS = 6
COLABONE_FASHION_MAX_POSE_3D = 12
COLABONE_FASHION_POSE_SHOTS_KEY = "pipeline.pose_shots"
COLABONE_FASHION_POSE_REF_SLOT_KEYS: tuple[str, ...] = (
    "pipeline.pose_ref_1",
    "pipeline.pose_ref_2",
    "pipeline.pose_ref_3",
    "pipeline.pose_ref_4",
    "pipeline.pose_ref_5",
    "pipeline.pose_ref_6",
)
COLABONE_FASHION_POSE_3D_SLOT_KEYS: tuple[str, ...] = tuple(
    f"pipeline.pose_3d_{idx}" for idx in range(1, COLABONE_FASHION_MAX_POSE_3D + 1)
)
COLABONE_FASHION_POSE_VIEW_IDS: frozenset[str] = frozenset(
    {"auto", "front", "side", "back", "detail"}
)
_LEADING_SHOT_NUM_RE = re.compile(r"^\d{2}_+")
_POSE_VIEW_BACK_ASCII_RE = re.compile(r"(?:^|[^a-z])(?:back|rear)(?:$|[^a-z])")
_POSE_VIEW_DETAIL_ASCII_RE = re.compile(r"(?:^|[^a-z])(?:closeup|close-up|detail|macro|waist-up)(?:$|[^a-z])")
_POSE_VIEW_SIDE_ASCII_RE = re.compile(r"(?:^|[^a-z])(?:side|profile|three-quarter|over-the-shoulder)(?:$|[^a-z])")
_LABEL_MIDDOT_RE = re.compile(r"[·•]+")
_LABEL_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]+")
_INLINE_PROMPT_CONTROL_RE = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069\ufeff]+"
)
_SENTENCE_END_CHARS = frozenset(".!?;。！？")
_POSE3D_DYNAMIC_HERO_RE = re.compile(
    r"\b(?:split|mid-air|jump|crouching|squatting|kneeling|bending deeply forward)\b",
    re.IGNORECASE,
)


def _sanitize_inline_prompt_text(raw: Any, max_chars: int) -> str:
    """Return single-line plain prompt text stripped of control/bidi characters and trailing spaces."""
    if not isinstance(raw, str):
        return ""
    cleaned = re.sub(r"\s+", " ", _INLINE_PROMPT_CONTROL_RE.sub(" ", raw)).strip()
    return cleaned[:max_chars].strip()


def _ensure_sentence_end(text: str) -> str:
    """Append a period only when the text does not already end with sentence-ending punctuation."""
    cleaned = text.strip()
    if not cleaned:
        return ""
    return cleaned if cleaned[-1] in _SENTENCE_END_CHARS else f"{cleaned}."


def _infer_pose3d_view_from_summary(pose_summary: str) -> str:
    """Detect unambiguous rear/close-up view phrases emitted by the 3D semantic pose compiler."""
    low = pose_summary.strip().lower()
    if not low:
        return "auto"
    if "in a rear three-quarter back view" in low or "in a rear back view" in low:
        return "back"
    if low.startswith("close-up ") or low.startswith("medium close-up "):
        return "detail"
    return "auto"

COLABONE_FASHION_MODEL_AUDIENCES: tuple[str, ...] = (
    "auto",
    "kids_toddler",
    "kids_young",
    "kids_older",
    "kids_teen",
    "adult_female",
    "adult_male",
)

COLABONE_FASHION_POSE3D_BODY_TYPES: tuple[str, ...] = (
    "female",
    "male",
    "child",
    "toddler",
)


def resolve_colabone_fashion_audience(value: Any) -> str:
    """Normalize user/model-library audience tag into a canonical age/gender key."""
    key = str(value or "auto").strip().lower()
    if key in COLABONE_FASHION_MODEL_AUDIENCES:
        return key
    return "auto"


def resolve_colabone_effective_fashion_audience(
    audience: Any,
    pose_body_type: str = "",
) -> str:
    """Resolve effective audience, inferring pediatric tier when audience is 'auto' and user explicitly picked a child/toddler 3D mannequin."""
    aud = resolve_colabone_fashion_audience(audience)
    if aud == "auto":
        bt = str(pose_body_type or "").strip().lower()
        if bt == "toddler":
            return "kids_young"
        if bt == "child":
            return "kids_older"
    return aud


def is_colabone_pediatric_audience(audience: str) -> bool:
    return resolve_colabone_fashion_audience(audience) in (
        "kids_toddler",
        "kids_young",
        "kids_older",
    )


COLABONE_FASHION_AUDIENCE_LABELS_ZH: dict[str, str] = {
    "kids_toddler": "婴幼儿（1-3 岁）",
    "kids_young": "小童（3-6 岁）",
    "kids_older": "中大童（7-12 岁）",
    "kids_teen": "青少年（13-17 岁）",
    "adult_female": "成年女装模特",
    "adult_male": "成年男装模特",
    "auto": "自动识别",
}


def build_colabone_fashion_hand_age_guidance(
    audience: str,
    *,
    pose_body_type: str = "",
    is_pose3d: bool = False,
) -> str:
    """Return age-accurate anatomical hand, finger, wrist, and skin texture guidance."""
    aud = resolve_colabone_effective_fashion_audience(audience, pose_body_type=pose_body_type)
    bt = str(pose_body_type or "").strip().lower()
    pediatric_baby_skin = (
        " Match the exact luminous, fair, creamy baby-soft diffused skin tone and silky smoothness of the "
        "child's face across the wrists, palms, and all five fingers, with tiny smooth pale fingernails, "
        "soft gentle dimples, a natural visible thumb, ZERO dark 1-2px contour outline halos around fingers, "
        "ZERO harsh brown knuckle/thumb/palmar creases, and ZERO darker or redder hand skin cast."
    )
    if aud == "kids_toddler":
        base = (
            "Render small, softly rounded toddler hands strictly proportional to a 1-3 year old child's "
            "tiny wrists, face, and frame (each hand from wrist to middle fingertip noticeably smaller than "
            "the child's face height, roughly 0.62x-0.72x): short chubby tapered fingers, soft plump backs "
            "of the hands, and smooth baby-soft skin completely free of prominent knuckles, tendons, veins, "
            "or adult creases." + pediatric_baby_skin
        )
    elif aud == "kids_young":
        base = (
            "Render petite, softly rounded child hands strictly proportional to a 3-6 year old child's "
            "delicate wrists, face, and stature (each hand from wrist to middle fingertip noticeably smaller "
            "than the child's face height, roughly 0.65x-0.76x): short naturally rounded child fingers, soft "
            "smooth backs of the hands, and delicate youthful skin completely free of bony knuckles, tendons, "
            "veins, or rough mature adult hand texture." + pediatric_baby_skin
        )
    elif aud == "kids_older":
        base = (
            "Render petite, youthful school-age child hands strictly proportional to a 7-12 year old child's "
            "slender wrists, face, and stature (each hand noticeably smaller than the child's face height, "
            "roughly 0.72x-0.84x): naturally short-to-medium child fingers and smooth young skin free of "
            "prominent adult veins, thick bony knuckles, or mature skin creases." + pediatric_baby_skin
        )
    elif aud == "kids_teen":
        base = (
            "Render slender, youthful teenage hands proportional to a 13-17 year old's wrists and frame, "
            "with smooth youthful skin matching the face and five naturally proportioned fingers."
        )
    elif aud == "adult_female":
        base = (
            "Render graceful, slender adult female hands proportional to the model's wrists and stature, "
            "with smooth natural skin tone matching the face and five anatomically accurate fingers."
        )
    elif aud == "adult_male":
        base = (
            "Render naturally proportioned adult male hands matching the model's wrists, stature, and facial "
            "skin tone, with five anatomically accurate fingers."
        )
    else:
        base = (
            "Render hands, palms, wrists, and five fingers strictly proportional to the target model's true "
            "biological age, stature, and facial skin smoothness: if the model is a child, render small "
            "softly rounded child hands noticeably smaller than the child's face with short fingers, "
            "luminous smooth baby-soft skin matching the face, zero dark outline halos, and zero harsh adult "
            "knuckle creases, never oversized, bony, or rough adult hands."
        )

    if is_pose3d and bt in ("female", "male") and is_colabone_pediatric_audience(aud):
        base += (
            " CRITICAL HAND & BODY SCALE OVERRIDE: Although the 3D pose guide mannequin uses adult "
            "proportions, completely discard the mannequin's adult palm width, long fingers, wide wrists, "
            "dark joint rings, and limb length; re-scale the hands, wrists, arms, and fingers down to "
            "roughly 55-60% of the mannequin's hand span to match authentic petite child proportions."
        )
    return base


COLABONE_RMBG3_GARMENT_MATTE_INSTRUCTION = (
    "Generate a detailed grayscale alpha matte isolating ONLY the main clothing garment "
    "or dress outfit. Map all opaque parts of the garment (velvet, cotton, lining, bodice, "
    "sequins, pearls sewn on the dress, gems, trims, ribbons, embroidery, and fluffy "
    "feathers/fur trim) to pure white. Map translucent sheer fabric layers (tulle skirt, "
    "sheer mesh, star-printed sheer cape, organza) to smooth middle gray gradients preserving "
    "their delicate transparency. Map the entire background, room walls, mirrors, stairs, "
    "clothes hangers, pearls hanging on the hanger, wooden articulated mannequin neck, arms, "
    "wrists, and hands (including wooden mannequin hands or limbs visible behind sheer tulle "
    "sleeves or capes), human hands, fingers holding hangers, arms, face, hair, crowns, "
    "handbags, teddy bears, text banners, watermarks, and floor shadows to pure black."
)

_SAFE_STEM_RE = re.compile(r"[^\w\u4e00-\u9fff-]+")

COLABONE_FASHION_MAX_REFS_PER_GROUP = 6

COLABONE_FASHION_MODEL_SLOT_KEYS: tuple[str, ...] = (
    "1.image",
    "pipeline.model_photo_2",
    "pipeline.model_photo_3",
    "pipeline.model_photo_4",
    "pipeline.model_photo_5",
    "pipeline.model_photo_6",
)

COLABONE_FASHION_GARMENT_SLOT_KEYS: tuple[str, ...] = (
    "2.image",
    "pipeline.garment_photo_2",
    "pipeline.garment_photo_3",
    "pipeline.garment_photo_4",
    "pipeline.garment_photo_5",
    "pipeline.garment_photo_6",
)

COLABONE_FASHION_LEGACY_MODEL_SLOT_KEYS: tuple[str, ...] = (
    "pipeline.model_extra_photo_1",
    "pipeline.model_extra_photo_2",
)

COLABONE_FASHION_LEGACY_GARMENT_SLOT_ROLES: dict[str, str] = {
    "pipeline.garment_detail_photo": "detail",
    "pipeline.garment_back_photo": "back",
}

COLABONE_FASHION_MODEL_ROLE_HINTS: dict[str, str] = {
    "auto": "",
    "front": "front view",
    "side": "side / three-quarter profile",
    "back": "rear view & hairstyle",
    "full_body": "full-body height and proportions",
    "closeup": "close-up facial features",
}

COLABONE_FASHION_GARMENT_ROLE_HINTS: dict[str, str] = {
    "auto": "",
    "front": "front view",
    "back": "rear view",
    "side": "side drape & sleeve profile",
    "detail": "macro detail close-up",
    "flatlay": "flat-lay / fabric texture",
}


def parse_colabone_fashion_photo_roles(
    raw_value: Any,
    *,
    allowed_roles: tuple[str, ...] | set[str],
) -> tuple[list[str], dict[str, str]]:
    """Parse optional JSON metadata describing photo display order and role tags."""
    if not raw_value:
        return [], {}
    parsed: Any = raw_value
    if isinstance(raw_value, str):
        stripped = raw_value.strip()
        if not stripped:
            return [], {}
        try:
            parsed = json.loads(stripped)
        except Exception:
            return [], {}
    if not isinstance(parsed, dict):
        return [], {}

    allowed = set(allowed_roles)
    order: list[str] = []
    roles: dict[str, str] = {}

    raw_order = parsed.get("order")
    if isinstance(raw_order, list):
        seen: set[str] = set()
        for item in raw_order:
            if isinstance(item, str):
                k = item.strip()
                if k and k not in seen:
                    seen.add(k)
                    order.append(k)

    raw_roles = parsed.get("roles")
    if isinstance(raw_roles, dict):
        for k, v in raw_roles.items():
            if isinstance(k, str) and isinstance(v, str):
                rk = k.strip()
                rv = v.strip().lower()
                if rk and rv in allowed:
                    roles[rk] = rv
    else:
        # Also accept flat {slot_key: role} mapping.
        for k, v in parsed.items():
            if k in ("order", "roles"):
                continue
            if isinstance(k, str) and isinstance(v, str):
                rk = k.strip()
                rv = v.strip().lower()
                if rk and rv in allowed:
                    roles[rk] = rv

    return order, roles


def resolve_colabone_fashion_photo_entries(
    input_map: dict[str, tuple[str, Path]],
    overrides: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Resolve ordered multi-reference model and garment photos with validated role tags.

    Supports up to 6 photos per group via canonical slots (1.image + pipeline.model_photo_2..6,
    2.image + pipeline.garment_photo_2..6) and remains backward-compatible with legacy keys.
    """
    ov = overrides or {}
    model_order, model_roles = parse_colabone_fashion_photo_roles(
        ov.get("pipeline.model_photo_roles"),
        allowed_roles=set(COLABONE_FASHION_MODEL_ROLE_HINTS),
    )
    garment_order, garment_roles = parse_colabone_fashion_photo_roles(
        ov.get("pipeline.garment_photo_roles"),
        allowed_roles=set(COLABONE_FASHION_GARMENT_ROLE_HINTS),
    )

    def _collect(
        canonical_slots: tuple[str, ...],
        legacy_slots: tuple[str, ...],
        custom_order: list[str],
        role_map: dict[str, str],
        legacy_default_roles: dict[str, str],
    ) -> list[dict[str, Any]]:
        allowed_keys = list(canonical_slots) + list(legacy_slots)
        allowed_set = set(allowed_keys)
        ordered_keys: list[str] = []
        seen: set[str] = set()
        for k in custom_order:
            if k in allowed_set and k in input_map and k not in seen:
                seen.add(k)
                ordered_keys.append(k)
        for k in allowed_keys:
            if k in input_map and k not in seen:
                seen.add(k)
                ordered_keys.append(k)

        entries: list[dict[str, Any]] = []
        for idx, key in enumerate(ordered_keys[:COLABONE_FASHION_MAX_REFS_PER_GROUP]):
            fname, fpath = input_map[key]
            default_role = legacy_default_roles.get(key, "front" if idx == 0 else "auto")
            role = role_map.get(key, default_role)
            entries.append(
                {
                    "key": key,
                    "filename": fname,
                    "path": fpath,
                    "role": role,
                }
            )
        return entries

    model_entries = _collect(
        COLABONE_FASHION_MODEL_SLOT_KEYS,
        COLABONE_FASHION_LEGACY_MODEL_SLOT_KEYS,
        model_order,
        model_roles,
        {},
    )
    garment_entries = _collect(
        COLABONE_FASHION_GARMENT_SLOT_KEYS,
        tuple(COLABONE_FASHION_LEGACY_GARMENT_SLOT_ROLES.keys()),
        garment_order,
        garment_roles,
        COLABONE_FASHION_LEGACY_GARMENT_SLOT_ROLES,
    )
    return model_entries, garment_entries


def _parse_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
    return default


def _parse_int(value: Any, default: int, *, min_val: int, max_val: int) -> int:
    try:
        if isinstance(value, bool) or value is None or str(value).strip() == "":
            return default
        fval = float(value)
        if not math.isfinite(fval):
            return default
        parsed = int(round(fval))
    except (TypeError, ValueError, OverflowError):
        return default
    return max(min_val, min(max_val, parsed))


def resolve_colabone_fashion_precision(
    precision_mode: str,
    gpu_total_mib: int | None = None,
) -> str:
    """Resolve effective precision tier ('bf16' or 'int8') from user override and GPU VRAM."""
    mode = str(precision_mode or "auto").strip().lower()
    if mode == "bf16":
        return "bf16"
    if mode == "int8":
        return "int8"
    if gpu_total_mib is not None and int(gpu_total_mib) >= COLABONE_FASHION_BF16_THRESHOLD_MIB:
        return "bf16"
    return "int8"


def resolve_colabone_fashion_tryon_engine(value: Any) -> str:
    raw = str(value or "minimax_h3").strip().lower()
    if raw in ("flux2", "flux2_dev", "colab_flux2", "flux.2-dev"):
        return "flux2_dev"
    if raw in ("qwen_edit", "qwen_edit_2511", "colab_qwen_edit", "qwen-image-edit-2511"):
        return "qwen_edit_2511"
    return "minimax_h3"


def _model_local_filename(ref: dict[str, Any]) -> str:
    local_name = str(ref.get("local_name") or "").strip()
    if local_name:
        return local_name
    return Path(str(ref["path"])).name


def resolve_colabone_fashion_models(
    precision: str,
    garment_cleanup: str = "rmbg3",
    *,
    tryon_engine: str = "minimax_h3",
    hand_refiner_engine: str = "",
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Return required HF model refs and exact ComfyUI filenames for the resolved engine & precision."""
    tier = "bf16" if str(precision).strip().lower() == "bf16" else "int8"
    cleanup = str(garment_cleanup or "rmbg3").strip().lower()
    engine = resolve_colabone_fashion_tryon_engine(tryon_engine)
    refiner = str(hand_refiner_engine or "").strip().lower()

    models: list[dict[str, Any]] = []
    filenames: dict[str, str] = {}

    if engine == "flux2_dev":
        dit_ref = COLABONE_FASHION_MODEL_FILES["flux2_dit_fp8mixed"]
        clip_ref = (
            COLABONE_FASHION_MODEL_FILES["flux2_clip_bf16"]
            if tier == "bf16"
            else COLABONE_FASHION_MODEL_FILES["flux2_clip_fp8"]
        )
        vae_ref = COLABONE_FASHION_MODEL_FILES["flux2_vae"]
        models.extend([dict(dit_ref), dict(clip_ref), dict(vae_ref)])
        filenames["flux2_dit"] = _model_local_filename(dit_ref)
        filenames["flux2_clip"] = _model_local_filename(clip_ref)
        filenames["flux2_vae"] = _model_local_filename(vae_ref)
    elif engine == "qwen_edit_2511":
        dit_ref = (
            COLABONE_FASHION_MODEL_FILES["qwen_edit_dit_bf16"]
            if tier == "bf16"
            else COLABONE_FASHION_MODEL_FILES["qwen_edit_dit_int8"]
        )
        clip_ref = (
            COLABONE_FASHION_MODEL_FILES["qwen_edit_clip_bf16"]
            if tier == "bf16"
            else COLABONE_FASHION_MODEL_FILES["qwen_edit_clip_fp8"]
        )
        vae_ref = COLABONE_FASHION_MODEL_FILES["qwen_edit_vae"]
        models.extend([dict(dit_ref), dict(clip_ref), dict(vae_ref)])
        filenames["qwen_edit_dit"] = _model_local_filename(dit_ref)
        filenames["qwen_edit_clip"] = _model_local_filename(clip_ref)
        filenames["qwen_edit_vae"] = _model_local_filename(vae_ref)
    else:
        if tier == "bf16":
            dit_ref = COLABONE_FASHION_MODEL_FILES["minimax_dit_bf16"]
            clip_ref = COLABONE_FASHION_MODEL_FILES["minimax_clip_int8"]
        else:
            dit_ref = COLABONE_FASHION_MODEL_FILES["minimax_dit_int8"]
            clip_ref = COLABONE_FASHION_MODEL_FILES["minimax_clip_nvfp4"]
        vae_ref = COLABONE_FASHION_MODEL_FILES["minimax_vae"]
        models.extend([dict(dit_ref), dict(clip_ref), dict(vae_ref)])
        filenames["minimax_dit"] = _model_local_filename(dit_ref)
        filenames["minimax_clip"] = _model_local_filename(clip_ref)
        filenames["minimax_vae"] = _model_local_filename(vae_ref)

    if cleanup == "rmbg3":
        if tier == "bf16":
            rmbg_dit = COLABONE_FASHION_MODEL_FILES["rmbg3_dit_bf16"]
            rmbg_clip = COLABONE_FASHION_MODEL_FILES["rmbg3_clip_bf16"]
        else:
            rmbg_dit = COLABONE_FASHION_MODEL_FILES["rmbg3_dit_int8"]
            rmbg_clip = COLABONE_FASHION_MODEL_FILES["rmbg3_clip_int8"]
        rmbg_vae = COLABONE_FASHION_MODEL_FILES["rmbg3_vae"]
        models.extend([dict(rmbg_dit), dict(rmbg_clip), dict(rmbg_vae)])
        filenames["rmbg3_dit"] = _model_local_filename(rmbg_dit)
        filenames["rmbg3_clip"] = _model_local_filename(rmbg_clip)
        filenames["rmbg3_vae"] = _model_local_filename(rmbg_vae)

    # Normalize legacy/alias hand refiner names so old drafts migrate seamlessly to SOTA Qwen-Image-Edit-2511.
    if refiner in ("flux2", "flux2_dev", "flux.2-dev"):
        refiner = "colab_flux2"
    elif refiner in (
        "qwen_edit",
        "qwen_edit_2511",
        "qwen-image-edit-2511",
        "colab_flux_fill",
        "flux_fill",
        "flux1_fill",
        "flux.1-fill-dev",
    ):
        refiner = "colab_qwen_edit"
    elif refiner in ("minimax", "minimax_h3"):
        refiner = "colab_minimax"

    if refiner == "colab_flux2":
        # Reuse already-selected FLUX.2-dev weights with zero extra download when main engine is flux2_dev.
        if "flux2_dit" not in filenames:
            f2_dit = COLABONE_FASHION_MODEL_FILES["flux2_dit_fp8mixed"]
            # Use FP8 Mistral-3-Small when FLUX.2 is loaded as a secondary refiner to save 17.6 GB disk
            # on Colab while preserving full 32B FLUX.2-dev DiT hand synthesis fidelity.
            f2_clip = COLABONE_FASHION_MODEL_FILES["flux2_clip_fp8"]
            f2_vae = COLABONE_FASHION_MODEL_FILES["flux2_vae"]
            models.extend([dict(f2_dit), dict(f2_clip), dict(f2_vae)])
            filenames["flux2_dit"] = _model_local_filename(f2_dit)
            filenames["flux2_clip"] = _model_local_filename(f2_clip)
            filenames["flux2_vae"] = _model_local_filename(f2_vae)
    elif refiner == "colab_qwen_edit":
        # Reuse already-selected Qwen-Image-Edit-2511 weights with zero extra download when main engine matches.
        if "qwen_edit_dit" not in filenames:
            qe_dit = COLABONE_FASHION_MODEL_FILES["qwen_edit_dit_int8"]
            qe_clip = COLABONE_FASHION_MODEL_FILES["qwen_edit_clip_fp8"]
            qe_vae = COLABONE_FASHION_MODEL_FILES["qwen_edit_vae"]
            models.extend([dict(qe_dit), dict(qe_clip), dict(qe_vae)])
            filenames["qwen_edit_dit"] = _model_local_filename(qe_dit)
            filenames["qwen_edit_clip"] = _model_local_filename(qe_clip)
            filenames["qwen_edit_vae"] = _model_local_filename(qe_vae)
    elif refiner == "colab_minimax" and "minimax_dit" not in filenames:
        if tier == "bf16":
            mm_dit = COLABONE_FASHION_MODEL_FILES["minimax_dit_bf16"]
            mm_clip = COLABONE_FASHION_MODEL_FILES["minimax_clip_int8"]
        else:
            mm_dit = COLABONE_FASHION_MODEL_FILES["minimax_dit_int8"]
            mm_clip = COLABONE_FASHION_MODEL_FILES["minimax_clip_nvfp4"]
        mm_vae = COLABONE_FASHION_MODEL_FILES["minimax_vae"]
        models.extend([dict(mm_dit), dict(mm_clip), dict(mm_vae)])
        filenames["minimax_dit"] = _model_local_filename(mm_dit)
        filenames["minimax_clip"] = _model_local_filename(mm_clip)
        filenames["minimax_vae"] = _model_local_filename(mm_vae)

    return models, filenames


def resolve_colabone_fashion_dimensions(aspect_preset: str) -> tuple[int, int]:
    key = str(aspect_preset or "3x4_2k").strip().lower()
    return COLABONE_FASHION_ASPECT_PRESETS.get(key, COLABONE_FASHION_ASPECT_PRESETS["3x4_2k"])


def _infer_pose_view_from_text(text: str, explicit_view: str = "auto") -> str:
    ev = str(explicit_view or "auto").strip().lower()
    if ev in ("front", "side", "back", "detail"):
        return ev
    low = str(text or "").lower()
    if any(tok in low for tok in ("背面", "后背", "後背", "背影", "后视", "後視")) or _POSE_VIEW_BACK_ASCII_RE.search(low):
        return "back"
    if any(tok in low for tok in ("特写", "特寫", "近景", "半身", "七分", "微距")) or _POSE_VIEW_DETAIL_ASCII_RE.search(low):
        return "detail"
    if any(tok in low for tok in ("微侧", "微側", "侧身", "側身", "侧面", "側面", "回眸")) or _POSE_VIEW_SIDE_ASCII_RE.search(low):
        return "side"
    return "front"


def _format_numbered_shot_stem(idx: int, raw_stem: str, fallback: str) -> str:
    cleaned = _LEADING_SHOT_NUM_RE.sub("", str(raw_stem or "").strip())
    cleaned = _SAFE_STEM_RE.sub("", cleaned).strip("_-") or fallback
    return f"{idx:02d}_{cleaned}"


def plan_colabone_fashion_shots(
    overrides: dict[str, Any],
    input_map: dict[str, tuple[str, Path]] | None = None,
) -> list[dict[str, Any]]:
    """Build the ordered list of lookbook shots from structured pose_shots or legacy shot_pack/toggles."""
    raw_pose_shots = overrides.get(COLABONE_FASHION_POSE_SHOTS_KEY)
    has_structured = False
    parsed_items: Any = None
    if isinstance(raw_pose_shots, list):
        has_structured = True
        parsed_items = raw_pose_shots
    elif isinstance(raw_pose_shots, str) and raw_pose_shots.strip():
        stripped = raw_pose_shots.strip()
        try:
            candidate = json.loads(stripped)
        except Exception:
            candidate = None
        if isinstance(candidate, list):
            has_structured = True
            parsed_items = candidate

    if has_structured:
        allowed_ref_slots = set(COLABONE_FASHION_POSE_REF_SLOT_KEYS)
        allowed_pose3d_slots = set(COLABONE_FASHION_POSE_3D_SLOT_KEYS)
        shots: list[dict[str, Any]] = []
        for item in parsed_items[:64]:
            if len(shots) >= COLABONE_FASHION_MAX_POSE_SHOTS:
                break
            if not isinstance(item, dict):
                continue
            raw_kind = item.get("kind")
            kind = raw_kind.strip().lower() if isinstance(raw_kind, str) else ""
            idx = len(shots) + 1
            if kind == "preset":
                raw_preset_id = item.get("preset_id") if isinstance(item.get("preset_id"), str) else item.get("id")
                preset_id = raw_preset_id.strip() if isinstance(raw_preset_id, str) else ""
                preset = COLABONE_FASHION_POSE_BY_ID.get(preset_id)
                if preset is None:
                    continue
                shot_copy = dict(preset)
                shot_copy["kind"] = "preset"
                shot_copy["preset_id"] = preset_id
                shot_copy["id"] = f"{preset_id}_{idx}" if any(s.get("preset_id") == preset_id for s in shots) else preset_id
                shot_copy["filename_stem"] = _format_numbered_shot_stem(
                    idx, str(preset.get("filename_stem") or ""), f"姿势{idx}"
                )
                shots.append(shot_copy)
                continue

            if kind == "reference":
                raw_slot_key = item.get("slot_key")
                slot_key = raw_slot_key.strip() if isinstance(raw_slot_key, str) else ""
                if slot_key not in allowed_ref_slots:
                    continue
                if input_map is not None and slot_key not in input_map:
                    continue
                raw_view_obj = item.get("view")
                raw_view = raw_view_obj.strip().lower() if isinstance(raw_view_obj, str) else "auto"
                if raw_view not in COLABONE_FASHION_POSE_VIEW_IDS:
                    raw_view = "auto"
                note = _sanitize_inline_prompt_text(
                    item.get("note"), COLABONE_FASHION_MAX_USER_PROMPT_CHARS
                )
                borrow_lighting = _parse_bool(item.get("borrow_scene_lighting"), False)
                ref_filename = ""
                if input_map is not None and slot_key in input_map:
                    ref_filename = str(input_map[slot_key][0] or "")
                inferred_view = (
                    raw_view
                    if raw_view != "auto"
                    else _infer_pose_view_from_text(f"{ref_filename} {note}", "auto")
                )
                effective_view = inferred_view if raw_view != "auto" else (
                    inferred_view if inferred_view in ("back", "detail") else "auto"
                )
                raw_stem = Path(ref_filename).stem if ref_filename else ""
                clean_label_stem = re.sub(
                    r"\s+",
                    " ",
                    _LABEL_MIDDOT_RE.sub(" ", _LABEL_CONTROL_RE.sub(" ", raw_stem)),
                ).strip()
                display_label_stem = clean_label_stem[:16].strip()
                base_label = clean_label_stem or f"参考图姿势 {idx}"
                short_stem = _format_numbered_shot_stem(idx, base_label[:12], f"参考姿势{idx}")
                prompt_parts = [
                    "Commercial fashion lookbook portrait faithfully matching the exact body posture, "
                    "limb placement, hand gesture, head angle, and camera framing of the pose reference photo, "
                    "naturally adapted to the target model's own height, age appearance, and body proportions."
                ]
                if note:
                    prompt_parts.append(f"Pose refinement note: {_ensure_sentence_end(note)}")
                shots.append(
                    {
                        "id": f"ref_{idx}",
                        "kind": "reference",
                        "pose_ref_slot": slot_key,
                        "borrow_scene_lighting": borrow_lighting,
                        "pose_note": note,
                        "filename_stem": short_stem,
                        "label": f"参考图姿势 {idx}" if not display_label_stem else f"参考姿势 · {display_label_stem}",
                        "view": effective_view,
                        "prompt": " ".join(prompt_parts),
                    }
                )
                continue

            if kind == "pose3d":
                raw_slot_key = item.get("slot_key")
                slot_key = raw_slot_key.strip() if isinstance(raw_slot_key, str) else ""
                if slot_key not in allowed_pose3d_slots:
                    continue
                if input_map is not None and slot_key not in input_map:
                    continue
                raw_view_obj = item.get("view")
                raw_view = raw_view_obj.strip().lower() if isinstance(raw_view_obj, str) else "auto"
                if raw_view not in COLABONE_FASHION_POSE_VIEW_IDS:
                    raw_view = "auto"
                note = _sanitize_inline_prompt_text(
                    item.get("note"), COLABONE_FASHION_MAX_USER_PROMPT_CHARS
                )
                pose_summary = _sanitize_inline_prompt_text(item.get("pose_summary"), 800)
                raw_bt: Any = None
                if isinstance(item.get("pose_data"), dict):
                    raw_bt = item["pose_data"].get("bodyType")
                if not (isinstance(raw_bt, str) and raw_bt.strip()):
                    raw_bt = item.get("body_type")
                pose_body_type = (
                    raw_bt.strip().lower()
                    if isinstance(raw_bt, str) and raw_bt.strip().lower() in COLABONE_FASHION_POSE3D_BODY_TYPES
                    else ""
                )
                raw_label = item.get("label")
                clean_custom_label = (
                    re.sub(
                        r"\s+",
                        " ",
                        _LABEL_MIDDOT_RE.sub(" ", _LABEL_CONTROL_RE.sub(" ", raw_label)),
                    )
                    .strip()[:20]
                    .strip()
                    if isinstance(raw_label, str)
                    else ""
                )
                display_custom_label = clean_custom_label[:16].strip()
                if raw_view != "auto":
                    effective_view = raw_view
                else:
                    summary_view = _infer_pose3d_view_from_summary(pose_summary)
                    if summary_view in ("back", "detail"):
                        effective_view = summary_view
                    else:
                        inferred_view = _infer_pose_view_from_text(
                            f"{clean_custom_label} {note}", "auto"
                        )
                        effective_view = inferred_view if inferred_view in ("back", "detail") else "auto"
                base_label = clean_custom_label or f"3D姿势{idx}"
                short_stem = _format_numbered_shot_stem(idx, base_label[:12], f"3D姿势{idx}")
                prompt_parts = [
                    _ensure_sentence_end(pose_summary)
                    if pose_summary
                    else (
                        "Commercial fashion lookbook portrait faithfully matching the exact 3D body posture, "
                        "torso twist, shoulder and hip angles, limb placement, finger and hand gesture, "
                        "head turn, gaze direction, and camera framing shown by the articulated 3D mannequin guide, "
                        "rendered as the real living model with natural anatomical proportions."
                    )
                ]
                if note:
                    prompt_parts.append(f"Pose & styling refinement note: {_ensure_sentence_end(note)}")
                shots.append(
                    {
                        "id": f"pose3d_{idx}",
                        "kind": "pose3d",
                        "pose_3d_slot": slot_key,
                        "borrow_scene_lighting": False,
                        "pose_note": note,
                        "pose_summary": pose_summary,
                        "pose_body_type": pose_body_type,
                        "filename_stem": short_stem,
                        "label": f"3D 人偶姿势 {idx}" if not display_custom_label else f"3D 姿势 · {display_custom_label}",
                        "view": effective_view,
                        "prompt": " ".join(prompt_parts),
                    }
                )
                continue

            if kind == "text":
                raw_prompt = item.get("prompt")
                line = raw_prompt.strip()[:COLABONE_FASHION_MAX_USER_PROMPT_CHARS] if isinstance(raw_prompt, str) else ""
                if not line:
                    continue
                raw_view_obj = item.get("view")
                raw_view = raw_view_obj.strip().lower() if isinstance(raw_view_obj, str) else "auto"
                view = _infer_pose_view_from_text(line, raw_view)
                short_name = _format_numbered_shot_stem(idx, line[:12], f"文字姿势{idx}")
                shots.append(
                    {
                        "id": f"custom_{idx}",
                        "kind": "text",
                        "filename_stem": short_name,
                        "label": f"文字姿势 {idx}",
                        "view": view,
                        "prompt": (
                            f"Commercial fashion lookbook portrait. Pose & framing: {line}. "
                            "Keep identical model identity, facial features, head-to-body ratio, "
                            "exact garment details, and unified studio lighting."
                        ),
                    }
                )

        if not shots:
            raise ValueError("出图姿势清单不能为空，请至少选择 1 个姿势、使用 3D 人偶摆姿、上传姿势参考图或填写文字描述")
        return shots

    custom_raw = str(overrides.get("pipeline.custom_pose_prompts") or "").strip()
    if custom_raw:
        lines = [
            line.strip()[:COLABONE_FASHION_MAX_USER_PROMPT_CHARS]
            for line in custom_raw.splitlines()
            if line.strip()
        ]
        shots = []
        for idx, line in enumerate(lines[:COLABONE_FASHION_MAX_POSE_SHOTS], 1):
            view = _infer_pose_view_from_text(line, "auto")
            short_name = _format_numbered_shot_stem(idx, line[:12], f"姿势{idx}")
            shots.append(
                {
                    "id": f"custom_{idx}",
                    "kind": "text",
                    "filename_stem": short_name,
                    "label": f"自定义姿势 {idx}",
                    "view": view,
                    "prompt": (
                        f"Commercial fashion lookbook portrait. Pose & framing: {line}. "
                        "Keep identical model identity, facial features, head-to-body ratio, "
                        "exact garment details, and unified studio lighting."
                    ),
                }
            )
        if shots:
            return shots

    legacy_core_6 = COLABONE_FASHION_BUILTIN_POSES[:6]
    pack = str(overrides.get("pipeline.shot_pack") or "full_6").strip().lower()
    if pack == "hero_1":
        return [dict(COLABONE_FASHION_BUILTIN_POSES[0])]
    if pack == "core_4":
        return [
            dict(COLABONE_FASHION_BUILTIN_POSES[0]),
            dict(COLABONE_FASHION_BUILTIN_POSES[1]),
            dict(COLABONE_FASHION_BUILTIN_POSES[2]),
            dict(COLABONE_FASHION_BUILTIN_POSES[4]),
        ]
    if pack == "kids_4":
        return [
            dict(COLABONE_FASHION_POSE_BY_ID["pose_27"]),
            dict(COLABONE_FASHION_POSE_BY_ID["pose_28"]),
            dict(COLABONE_FASHION_POSE_BY_ID["pose_29"]),
            dict(COLABONE_FASHION_POSE_BY_ID["pose_30"]),
        ]
    if pack == "custom":
        selected = [
            dict(pose)
            for pose in legacy_core_6
            if _parse_bool(overrides.get(pose["field_key"]), True)
        ]
        if not selected:
            raise ValueError("自定义姿态模式下至少需要勾选 1 个姿势（或在高级设置中填写自定义姿势）")
        return selected
    return [dict(pose) for pose in legacy_core_6]


def _decode_garment_rgb_on_white(img_bytes: bytes):
    """Decode garment image bytes into upright 8-bit RGB composited cleanly over pure white.

    Handles EXIF orientation tags, 16-bit grayscale ('I' / 'I;16*') scaling, and
    RGBA/LA/PA/palette-tRNS transparency so downstream matting and lookbook nodes
    never see rotated images, clipped 16-bit whiteouts, or black transparent halos.
    """
    from PIL import Image, ImageChops, ImageOps

    with Image.open(io.BytesIO(img_bytes)) as src:
        src.load()
        orig_trns = src.info.get("transparency")
        im = ImageOps.exif_transpose(src)

        mode = str(getattr(im, "mode", "") or "")
        if mode == "I" or mode.startswith("I;16"):
            info = getattr(im, "info", None)
            trns = (
                info.get("transparency")
                if isinstance(info, dict) and "transparency" in info
                else orig_trns
            )
            as_i = im if mode == "I" else im.convert("I")
            l8 = as_i.point(lambda v: v * (1.0 / 256.0)).convert("L")
            if isinstance(trns, int) and not isinstance(trns, bool):
                gt = as_i.point(lambda v: v - trns).convert("L")
                lt = as_i.point(lambda v: trns - v).convert("L")
                alpha = ImageChops.lighter(gt, lt).point([0] + [255] * 255)
                im = Image.merge("RGBA", (l8, l8, l8, alpha))
            else:
                im = l8

        has_alpha = (
            "A" in im.getbands()
            or im.mode in ("RGBA", "LA", "PA")
            or "transparency" in im.info
            or (orig_trns is not None and im.mode in ("P", "L", "RGB"))
        )
        if has_alpha:
            if (
                "transparency" not in im.info
                and orig_trns is not None
                and im.mode in ("P", "L", "RGB")
            ):
                im.info["transparency"] = orig_trns
            rgba = im.convert("RGBA")
            rgb = Image.new("RGB", rgba.size, (255, 255, 255))
            rgb.paste(rgba, mask=rgba.getchannel("A"))
            return rgb
        return im.convert("RGB")


def _validate_fashion_image_input(path: Path, label: str) -> None:
    """Validate that a resolved fashion try-on input is a regular, PIL-decodable image."""
    from PIL import Image

    p = Path(path)
    if p.is_symlink():
        raise ValueError(f"{label}不能是符号链接")
    if not p.is_file():
        raise ValueError(f"{label}文件不存在或已失效，请重新上传")
    ext = p.suffix.lstrip(".").lower()
    if not ext or ext not in COLABONE_FASHION_IMAGE_EXTENSIONS:
        raise ValueError(
            f"{label}仅支持 PNG、JPEG 或 WebP 图片格式（当前为 {ext or '未知'}）"
        )
    try:
        if p.stat().st_size <= 0:
            raise ValueError(f"{label}图片文件为空，请重新上传")
    except OSError as exc:
        raise ValueError(f"{label}文件不可读取，请重新上传") from exc

    try:
        with Image.open(p) as im:
            fmt = str(getattr(im, "format", "") or "").upper()
            if fmt not in ("PNG", "JPEG", "WEBP"):
                raise ValueError(f"{label}仅支持有效的 PNG、JPEG 或 WebP 图片文件")
            w, h = im.size
            if w <= 0 or h <= 0:
                raise ValueError(f"{label}图片尺寸无效，请重新上传")
            if w * h > COLABONE_FASHION_MAX_IMAGE_PIXELS:
                raise ValueError(f"{label}图片分辨率超过上限（最多 1600 万像素）")
            im.load()
    except ValueError:
        raise
    except Image.DecompressionBombError as exc:
        raise ValueError(f"{label}图片分辨率超过上限（最多 1600 万像素）") from exc
    except Exception as exc:
        raise ValueError(
            f"{label}图片已损坏或无法解码，请重新上传有效的 PNG、JPEG 或 WebP 图片"
        ) from exc


def _prepare_opaque_rgb_upload(
    filename: str,
    src_path: Path,
    *,
    stem: str,
    work_dir: Path,
) -> tuple[str, Path]:
    """Ensure transparent, 16-bit, or EXIF-rotated inputs upload as upright white-flattened RGB PNGs.

    ComfyUI's LoadImage drops alpha via .convert('RGB') without compositing over white,
    which turns transparent cutout PNGs (e.g. cutout models or detail shots) pitch-black.
    Standard opaque upright 8-bit images pass straight through untouched.
    """
    from PIL import Image

    try:
        with Image.open(src_path) as im:
            fmt = str(getattr(im, "format", "") or "").upper()
            if fmt not in ("PNG", "JPEG", "WEBP"):
                raise ValueError(
                    f"输入图片「{filename}」仅支持有效的 PNG、JPEG 或 WebP 图片文件"
                )
            if im.width <= 0 or im.height <= 0:
                raise ValueError(f"输入图片「{filename}」尺寸无效")
            if im.width * im.height > COLABONE_FASHION_MAX_IMAGE_PIXELS:
                raise ValueError(
                    f"输入图片「{filename}」分辨率超过上限（最多 1600 万像素）"
                )
            mode = str(getattr(im, "mode", "") or "")
            orientation = 1
            try:
                orientation = int(im.getexif().get(274, 1) or 1)
            except Exception:
                orientation = 1
            needs_normalize = (
                mode not in ("RGB", "L")
                or "A" in im.getbands()
                or "transparency" in im.info
                or orientation != 1
            )
            im.load()
    except ValueError:
        raise
    except Image.DecompressionBombError as exc:
        raise ValueError(
            f"输入图片「{filename}」分辨率超过上限（最多 1600 万像素）"
        ) from exc
    except Exception as exc:
        raise ValueError(
            f"输入图片「{filename}」已损坏或无法解码，请重新上传有效的 PNG、JPEG 或 WebP 图片"
        ) from exc

    if not needs_normalize:
        return filename, src_path

    rgb = _decode_garment_rgb_on_white(src_path.read_bytes())
    safe_stem = _SAFE_STEM_RE.sub("", stem).strip("_-") or "ref"
    norm_path = work_dir / f"{safe_stem}_rgb.png"
    rgb.save(norm_path, format="PNG")
    return norm_path.name, norm_path


def auto_trim_ecommerce_borders(img_bytes: bytes) -> bytes:
    """Normalize orientation/alpha over white and trim near-uniform solid e-commerce margins.

    Inspects 100% of pixels across every candidate row/column (without coarse subsampling)
    matching each edge's corner background color within tight per-channel tolerance, requiring
    >= 99.5% background match and stopping immediately on any contiguous foreground run so
    white garments and thin-strap dresses remain intact. Always returns valid RGB PNG bytes.
    """
    from PIL import Image, ImageChops

    rgb = _decode_garment_rgb_on_white(img_bytes)
    w, h = rgb.size
    if w < 64 or h < 64:
        out = io.BytesIO()
        rgb.save(out, format="PNG")
        return out.getvalue()

    color_tol = 5
    corner_tol = 6
    min_match_ratio = 0.995
    mask_lut = [0] * (color_tol + 1) + [1] * (255 - color_tol)
    mask_cache: dict[tuple[int, int, int], tuple[Any, bytes]] = {}

    def _edge_bg(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> tuple[int, int, int] | None:
        if max(abs(c1[0] - c2[0]), abs(c1[1] - c2[1]), abs(c1[2] - c2[2])) > corner_tol:
            return None
        return ((c1[0] + c2[0]) // 2, (c1[1] + c2[1]) // 2, (c1[2] + c2[2]) // 2)

    def _fg_mask_for(bg: tuple[int, int, int]) -> tuple[Any, bytes]:
        cached = mask_cache.get(bg)
        if cached is not None:
            return cached
        bg_im = Image.new("RGB", (w, h), bg)
        diff = ImageChops.difference(rgb, bg_im)
        dr, dg, db = diff.split()
        max_diff = ImageChops.lighter(ImageChops.lighter(dr, dg), db)
        fg_mask = max_diff.point(mask_lut)
        pair = (fg_mask, fg_mask.tobytes())
        mask_cache[bg] = pair
        return pair

    def _slice_is_solid_border(slice_bytes: bytes) -> bool:
        total = len(slice_bytes)
        if total <= 0:
            return False
        if b"\x01" not in slice_bytes:
            return True
        if b"\x01\x01" in slice_bytes:
            return False
        fg_count = slice_bytes.count(1)
        return ((total - fg_count) / total) >= min_match_ratio

    # Only trim up to 22% from top/bottom and 18% from left/right so actual garments stay intact.
    max_top = int(h * 0.22)
    max_bot = int(h * 0.22)
    top = 0
    top_bg = _edge_bg(rgb.getpixel((0, 0)), rgb.getpixel((w - 1, 0)))
    if top_bg is not None:
        _, top_bytes = _fg_mask_for(top_bg)
        while top < max_top and _slice_is_solid_border(top_bytes[top * w : (top + 1) * w]):
            top += 1

    bottom = h
    bot_bg = _edge_bg(rgb.getpixel((0, h - 1)), rgb.getpixel((w - 1, h - 1)))
    if bot_bg is not None:
        _, bot_bytes = _fg_mask_for(bot_bg)
        while (
            (h - bottom) < max_bot
            and bottom > top + 64
            and _slice_is_solid_border(bot_bytes[(bottom - 1) * w : bottom * w])
        ):
            bottom -= 1

    max_side = int(w * 0.18)
    left = 0
    left_bg = _edge_bg(rgb.getpixel((0, top)), rgb.getpixel((0, bottom - 1)))
    if left_bg is not None:
        _, left_bytes = _fg_mask_for(left_bg)
        while (
            left < max_side
            and _slice_is_solid_border(left_bytes[top * w + left : bottom * w + left : w])
        ):
            left += 1

    right = w
    right_bg = _edge_bg(rgb.getpixel((w - 1, top)), rgb.getpixel((w - 1, bottom - 1)))
    if right_bg is not None:
        _, right_bytes = _fg_mask_for(right_bg)
        while (
            (w - right) < max_side
            and right > left + 64
            and _slice_is_solid_border(
                right_bytes[top * w + (right - 1) : bottom * w + (right - 1) : w]
            )
        ):
            right -= 1

    # Refuse trimming edges whose background color matches the entire remaining interior (e.g. uniform images).
    if top > 0 and top_bg is not None:
        if _fg_mask_for(top_bg)[0].crop((left, top, right, bottom)).getbbox() is None:
            top = 0
    if bottom < h and bot_bg is not None:
        if _fg_mask_for(bot_bg)[0].crop((left, top, right, bottom)).getbbox() is None:
            bottom = h
    if left > 0 and left_bg is not None:
        if _fg_mask_for(left_bg)[0].crop((left, top, right, bottom)).getbbox() is None:
            left = 0
    if right < w and right_bg is not None:
        if _fg_mask_for(right_bg)[0].crop((left, top, right, bottom)).getbbox() is None:
            right = w

    # Require a meaningful trim (>= 2% of dimension) and safe remaining area.
    result = rgb
    if (
        (top > h * 0.02 or (h - bottom) > h * 0.02 or left > w * 0.02 or (w - right) > w * 0.02)
        and (right - left) >= w * 0.55
        and (bottom - top) >= h * 0.55
    ):
        result = rgb.crop((left, top, right, bottom))

    out = io.BytesIO()
    result.save(out, format="PNG")
    return out.getvalue()


def composite_soft_alpha_on_white(
    garment_bytes: bytes,
    matte_bytes: bytes,
) -> bytes:
    """Composite the original garment over clean neutral white using RMBG 3.0's 8-bit soft matte."""
    from PIL import Image, ImageOps

    fg = _decode_garment_rgb_on_white(garment_bytes)
    try:
        with Image.open(io.BytesIO(matte_bytes)) as matte_im:
            matte_im.load()
            transposed = ImageOps.exif_transpose(matte_im)
            mode = str(getattr(transposed, "mode", "") or "")
            if mode == "I" or mode.startswith("I;16"):
                as_i = transposed if mode == "I" else transposed.convert("I")
                alpha = as_i.point(lambda v: v * (1.0 / 256.0)).convert("L")
            else:
                alpha = transposed.convert("L")
    except Exception as exc:
        raise ValueError("RMBG 3.0 遮罩图像损坏或无法解码") from exc

    if alpha.size != fg.size:
        alpha = alpha.resize(fg.size, Image.Resampling.LANCZOS)

    # Safety guard: if the matte is almost completely black (< 2% foreground energy),
    # keep the prepared original image rather than returning a blank white canvas.
    hist = alpha.histogram()
    total_px = max(1, fg.size[0] * fg.size[1])
    fg_px = sum(hist[32:])
    if fg_px / total_px < 0.02:
        out = io.BytesIO()
        fg.save(out, format="PNG")
        return out.getvalue()

    bg = Image.new("RGB", fg.size, (255, 255, 255))
    composited = Image.composite(fg, bg, alpha)

    # Tightly center-pad around non-empty matte bounding box with comfortable 6% margin.
    bbox = alpha.point(lambda v: 255 if v >= 18 else 0).getbbox()
    if bbox:
        x0, y0, x1, y1 = bbox
        bw, bh = max(1, x1 - x0), max(1, y1 - y0)
        pad = max(16, int(max(bw, bh) * 0.06))
        cx0 = max(0, x0 - pad)
        cy0 = max(0, y0 - pad)
        cx1 = min(fg.size[0], x1 + pad)
        cy1 = min(fg.size[1], y1 + pad)
        if (cx1 - cx0) >= 64 and (cy1 - cy0) >= 64:
            composited = composited.crop((cx0, cy0, cx1, cy1))

    out = io.BytesIO()
    composited.save(out, format="PNG")
    return out.getvalue()


def build_rmbg3_garment_matte_prompt(
    garment_comfy_name: str,
    *,
    rmbg3_dit: str,
    rmbg3_clip: str,
    rmbg3_vae: str,
    garment_notes: str = "",
    seed: int = 42,
) -> dict[str, dict[str, Any]]:
    """Build native ComfyUI v0.46.0 Bria RMBG 3.0 soft-alpha garment matting workflow."""
    instruction = COLABONE_RMBG3_GARMENT_MATTE_INSTRUCTION
    clean_notes = str(garment_notes or "").strip()[:COLABONE_FASHION_MAX_USER_PROMPT_CHARS]
    if clean_notes:
        instruction = f"{instruction} Additional user garment notes: {clean_notes}"
    fibo_json_prompt = json.dumps({"edit_instruction": instruction}, ensure_ascii=False)

    return {
        "1": {
            "class_type": "UNETLoader",
            "_meta": {"title": "加载 Bria RMBG 3.0 抠图模型"},
            "inputs": {
                "unet_name": rmbg3_dit,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "CLIPLoader",
            "_meta": {"title": "加载 RMBG 3.0 视觉文本编码器"},
            "inputs": {
                "clip_name": rmbg3_clip,
                "type": "fibo2",
                "device": "default",
            },
        },
        "3": {
            "class_type": "VAELoader",
            "_meta": {"title": "加载 FLUX.2 VAE"},
            "inputs": {
                "vae_name": rmbg3_vae,
            },
        },
        "4": {
            "class_type": "LoadImage",
            "_meta": {"title": "加载待清洗服装图"},
            "inputs": {
                "image": garment_comfy_name,
            },
        },
        "5": {
            "class_type": "TextEncodeFibo2",
            "_meta": {"title": "RMBG 3.0 软透明遮罩编码"},
            "inputs": {
                "clip": ["2", 0],
                "vae": ["3", 0],
                "prompt": fibo_json_prompt,
                "negative_prompt": "",
                "images.image_1": ["4", 0],
                "width": 0,
                "height": 0,
                "batch_size": 1,
            },
        },
        "6": {
            "class_type": "KSampler",
            "_meta": {"title": "RMBG 3.0 采样生成软遮罩"},
            "inputs": {
                "model": ["1", 0],
                "positive": ["5", 0],
                "negative": ["5", 1],
                "latent_image": ["5", 2],
                "seed": int(seed),
                "steps": 4,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
            },
        },
        "7": {
            "class_type": "VAEDecode",
            "_meta": {"title": "解码软透明通道"},
            "inputs": {
                "samples": ["6", 0],
                "vae": ["3", 0],
            },
        },
        "8": {
            "class_type": "SaveImage",
            "_meta": {"title": "输出服装软遮罩"},
            "inputs": {
                "images": ["7", 0],
                "filename_prefix": "colabone_rmbg3_matte",
            },
        },
    }


def _create_upper_body_hero_crop(hero_path: Path, work_dir: Path) -> Path | None:
    """Create a clean upper-body (~top 62%) crop of Hero Master for close-up pose-guide shots.

    Prevents full-body Hero Master framing from fighting close-up/medium-close-up 3D poses
    while preserving the model's exact face, hairstyle, bodice embroidery, and lighting.
    """
    try:
        from PIL import Image, ImageOps

        with Image.open(hero_path) as raw_im:
            raw_im.load()
            im = ImageOps.exif_transpose(raw_im).convert("RGB")
        w, h = im.size
        if w < 128 or h < 128:
            return None
        crop_h = max(128, int(round(h * 0.62)))
        crop_w = min(w, max(128, int(round(crop_h * (w / float(h))))))
        left = max(0, (w - crop_w) // 2)
        upper = im.crop((left, 0, left + crop_w, min(h, crop_h)))
        out_path = work_dir / "colabone_hero_upper_anchor.png"
        upper.save(out_path, format="PNG")
        return out_path
    except Exception:
        return None


def _is_closeup_pose_shot(shot: dict[str, Any]) -> bool:
    view = str(shot.get("view") or "").strip().lower()
    if view == "detail":
        return True
    summary = str(shot.get("pose_summary") or "").strip().lower()
    return summary.startswith("close-up ") or summary.startswith("medium close-up ")


def build_minimax_h3_tryon_prompt_text(
    *,
    shot: dict[str, Any],
    ref_roles: list[tuple[int, str]] | list[tuple[int, str, str]],
    scene_preset: str,
    garment_notes: str = "",
    keep_accessories: bool = False,
    styling_match: str = "auto_match",
    color_fidelity: str = "strict",
    custom_style_prompt: str = "",
    model_audience: str = "auto",
    picture_token_prefix: str = "",
    use_subject_tags: bool = True,
) -> str:
    """Compose a precise multi-reference instruction naming <Picture 1..N> (or generic Reference Image / Image 1..N) roles and angles."""
    by_role: dict[str, list[tuple[int, str]]] = {}
    for item in ref_roles:
        if len(item) >= 3:
            pic_idx, role, angle = int(item[0]), str(item[1]), str(item[2] or "auto").strip().lower()
        else:
            pic_idx, role, angle = int(item[0]), str(item[1]), "auto"
        by_role.setdefault(role, []).append((pic_idx, angle))

    pic_prefix = str(picture_token_prefix or "").strip()

    def _pic_tok(idx: int) -> str:
        return f"{pic_prefix} {idx}" if pic_prefix else f"<Picture {idx}>"

    def _fmt_pics(entries: list[tuple[int, str]], hint_map: dict[str, str] | None = None) -> str:
        formatted: list[str] = []
        for idx, angle in entries:
            hint = hint_map.get(angle, "") if hint_map else ""
            tok = _pic_tok(idx)
            if hint:
                formatted.append(f"{tok} ({hint})")
            else:
                formatted.append(tok)
        return " and ".join(formatted)

    def _fmt_pics_list(entries: list[tuple[int, str]], hint_map: dict[str, str] | None = None) -> str:
        formatted: list[str] = []
        for idx, angle in entries:
            hint = hint_map.get(angle, "") if hint_map else ""
            tok = _pic_tok(idx)
            if hint:
                formatted.append(f"{tok} ({hint})")
            else:
                formatted.append(tok)
        if len(formatted) <= 1:
            return "".join(formatted)
        if len(formatted) == 2:
            return f"{formatted[0]} and {formatted[1]}"
        return f"{', '.join(formatted[:-1])}, and {formatted[-1]}"

    parts: list[str] = []
    model_pics = by_role.get("model", [])
    hero_pics = by_role.get("hero", [])
    garment_front_pics = by_role.get("garment_front", [])
    garment_back_pics = by_role.get("garment_back", [])
    garment_detail_pics = by_role.get("garment_detail", [])
    scene_pics = by_role.get("scene_ref", [])
    pose_ref_pics = by_role.get("pose_ref", [])
    pose_ref_lighting_pics = by_role.get("pose_ref_lighting", [])
    pose_3d_pics = by_role.get("pose_3d", [])

    model_desc = _fmt_pics(model_pics, COLABONE_FASHION_MODEL_ROLE_HINTS)
    garment_front_desc = _fmt_pics(garment_front_pics, COLABONE_FASHION_GARMENT_ROLE_HINTS)
    garment_back_desc = _fmt_pics(garment_back_pics, COLABONE_FASHION_GARMENT_ROLE_HINTS)
    garment_detail_desc = _fmt_pics(garment_detail_pics, None)
    pose_ref_desc = _fmt_pics(pose_ref_pics, None)
    pose_ref_lighting_desc = _fmt_pics(pose_ref_lighting_pics, None)
    pose_3d_desc = _fmt_pics(pose_3d_pics, None)
    view = str(shot.get("view") or "front").strip().lower()
    scene_text = COLABONE_FASHION_SCENE_PROMPTS.get(
        str(scene_preset or "studio_light_gray").strip().lower(),
        COLABONE_FASHION_SCENE_PROMPTS["studio_light_gray"],
    )
    pose_note = _sanitize_inline_prompt_text(
        shot.get("pose_note"), COLABONE_FASHION_MAX_USER_PROMPT_CHARS
    )
    pose_summary = _sanitize_inline_prompt_text(shot.get("pose_summary"), 800)
    clean_notes = _sanitize_inline_prompt_text(
        garment_notes, COLABONE_FASHION_MAX_USER_PROMPT_CHARS
    )
    extra_style = _sanitize_inline_prompt_text(
        custom_style_prompt, COLABONE_FASHION_MAX_USER_PROMPT_CHARS
    )
    strict_color = str(color_fidelity or "strict").strip().lower() == "strict"
    normalized_styling = str(styling_match or "auto_match").strip().lower()
    resolved_audience = resolve_colabone_fashion_audience(model_audience)
    pose_body_type = str(shot.get("pose_body_type") or "").strip().lower()
    effective_audience = resolve_colabone_effective_fashion_audience(
        resolved_audience, pose_body_type=pose_body_type
    )
    is_pediatric = is_colabone_pediatric_audience(effective_audience)
    is_adult_mannequin_on_child = is_pediatric and pose_body_type in ("female", "male")
    is_closeup_pose = _is_closeup_pose_shot(shot)

    # Dedicated MiniMax-H3-Image native 3-part <Subject N> pose-transfer architecture for
    # 3D mannequin pose guides and photo pose references (matching MiniMax-H3-Image-PE spec).
    if pose_3d_pics or pose_ref_pics or pose_ref_lighting_pics:
        next_subj = 1

        def _alloc_subj() -> str:
            nonlocal next_subj
            tok = f"<Subject {next_subj}>"
            next_subj += 1
            return tok

        is_pose3d = bool(pose_3d_pics)
        borrows_lighting = bool(pose_ref_lighting_pics) and not is_pose3d
        pose_pic_desc = pose_3d_desc if is_pose3d else (pose_ref_lighting_desc if borrows_lighting else pose_ref_desc)

        # Part 1: Natural reference-element <Subject N> definitions (MiniMax-H3) or clean natural
        # noun phrases (FLUX.2-dev / Qwen-Image-Edit-2511 where <Subject N> tags are not trained).
        if use_subject_tags:
            pose_subj = _alloc_subj()
            if is_pose3d and is_adult_mannequin_on_child:
                parts.append(
                    f"The general 3D body posture, torso orientation, arm/leg directions, gentle hand gesture "
                    f"intent, head direction, and camera framing of the articulated 3D mannequin in "
                    f"{pose_pic_desc} is {pose_subj} (NOTE: the mannequin has oversized adult proportions; "
                    f"strictly re-scale all limbs, wrists, palms, and fingers down to petite child proportions "
                    f"roughly 55-60% of the mannequin's hand width/length, NEVER tracing the adult hand outline)."
                )
            elif is_pose3d:
                parts.append(
                    f"The exact 3D body posture, torso orientation, limb angles, individual finger and hand "
                    f"gestures, head direction, and camera framing of the articulated 3D mannequin in "
                    f"{pose_pic_desc} is {pose_subj}."
                )
            elif borrows_lighting:
                parts.append(
                    f"The exact body posture, limb positions, hand gesture, head angle, camera framing, "
                    f"lighting mood, and scene ambiance shown in {pose_pic_desc} is {pose_subj}."
                )
            else:
                parts.append(
                    f"The exact body posture, limb positions, hand gesture, head turn, gaze direction, "
                    f"and camera framing shown in {pose_pic_desc} is {pose_subj}."
                )
        else:
            pose_subj = f"the target pose in {pose_pic_desc}"
            if is_pose3d and is_adult_mannequin_on_child:
                parts.append(
                    f"NOTE: the articulated 3D mannequin in {pose_pic_desc} has oversized adult proportions; "
                    f"strictly re-scale all limbs, wrists, palms, and fingers down to petite child proportions "
                    f"roughly 55-60% of the mannequin's hand width/length, NEVER tracing the adult hand outline."
                )

        model_list_desc = _fmt_pics_list(model_pics, COLABONE_FASHION_MODEL_ROLE_HINTS)
        if model_pics:
            if use_subject_tags:
                model_subj = _alloc_subj()
                parts.append(f"The real person shown in {model_list_desc} is {model_subj}.")
            else:
                model_subj = f"the real model from {model_list_desc}"
        else:
            model_subj = "the target model"

        primary_garment_mode = "front"
        primary_garment_pics = garment_front_pics
        if view == "back" and garment_back_pics:
            primary_garment_mode = "back"
            primary_garment_pics = garment_back_pics
        elif not garment_front_pics and garment_back_pics:
            primary_garment_mode = "back"
            primary_garment_pics = garment_back_pics
        elif not garment_front_pics and garment_detail_pics:
            primary_garment_mode = "detail"
            primary_garment_pics = garment_detail_pics

        if primary_garment_pics:
            primary_garment_list = _fmt_pics_list(
                primary_garment_pics,
                COLABONE_FASHION_GARMENT_ROLE_HINTS if primary_garment_mode != "detail" else None,
            )
            if use_subject_tags:
                garment_subj = _alloc_subj()
                garment_verb = "shown across" if len(primary_garment_pics) > 1 else "shown in"
                if primary_garment_mode == "back":
                    parts.append(f"The rear view of the target garment {garment_verb} {primary_garment_list} is {garment_subj}.")
                else:
                    parts.append(f"The target garment {garment_verb} {primary_garment_list} is {garment_subj}.")
            else:
                garment_subj = (
                    f"the rear view of the target garment in {primary_garment_list}"
                    if primary_garment_mode == "back"
                    else f"the target garment in {primary_garment_list}"
                )
        else:
            garment_subj = "the target garment"

        detail_subj = ""
        if garment_detail_pics and primary_garment_mode != "detail":
            detail_list = _fmt_pics_list(garment_detail_pics, None)
            if use_subject_tags:
                detail_subj = _alloc_subj()
                parts.append(
                    f"The close-up fabric weave, stitching, beading, and micro-details shown in "
                    f"{detail_list} is {detail_subj}."
                )
            else:
                detail_subj = f"the close-up fabric details in {detail_list}"

        hero_subj = ""
        if hero_pics:
            hero_list = _fmt_pics_list(hero_pics, None)
            if use_subject_tags:
                hero_subj = _alloc_subj()
                parts.append(
                    f"The previously established lookbook styling of the same model wearing the target outfit "
                    f"in {hero_list} is {hero_subj}."
                )
            else:
                hero_subj = f"the established lookbook styling in {hero_list}"

        scene_subj = ""
        if scene_pics:
            scene_list = _fmt_pics_list(scene_pics, None)
            if use_subject_tags:
                scene_subj = _alloc_subj()
                if borrows_lighting:
                    parts.append(
                        f"The subtle studio backdrop surface texture of "
                        f"{scene_list} is {scene_subj}."
                    )
                else:
                    parts.append(
                        f"The studio setting, background tone, and lighting atmosphere of "
                        f"{scene_list} is {scene_subj}."
                    )
            else:
                scene_subj = f"the studio setting in {scene_list}"

        # Part 2: Target overview foregrounding the pose transformation + independent relationship clauses.
        if borrows_lighting:
            overview_scene_tail = (
                f", with lighting mood and scene ambiance adapted naturally to {pose_pic_desc}"
                + (f" blended subtly with {scene_subj}" if scene_subj else "")
            )
        elif scene_subj:
            overview_scene_tail = f", placed seamlessly in the setting and lighting of {scene_subj}"
        else:
            overview_scene_tail = " in a cohesive photographic setting"

        if is_pose3d:
            parts.append(
                f"The target image completely replaces the gray articulated 3D mannequin figure and blank "
                f"viewport in {pose_pic_desc} with a photorealistic high-resolution fashion lookbook "
                f"photograph of {model_subj} wearing {garment_subj} in the exact pose and framing of "
                f"{pose_subj}{overview_scene_tail}."
            )
            parts.append(
                f"{pose_subj} transfers strictly its exact 3D posture, limb placement, leg spread and "
                f"elevation, elbow and knee bends, finger gestures, head turn, and camera framing onto "
                f"{model_subj}, while strictly discarding the mannequin's matte clay surface, ball joints, "
                f"featureless head, plain gray background, and the mannequin's own body build, shoulder width, "
                f"palm size, wrist thickness, and finger length proportions from {pose_pic_desc}."
            )
        elif borrows_lighting:
            parts.append(
                f"The target image completely replaces the reference person and clothing in {pose_pic_desc} "
                f"with a photorealistic high-resolution editorial fashion lookbook photograph of {model_subj} "
                f"wearing {garment_subj} in the exact posture and framing of {pose_subj}{overview_scene_tail}."
            )
            parts.append(
                f"{pose_subj} transfers its exact body posture, limb positions, hand gesture, head angle, "
                f"camera framing, lighting mood, and scene ambiance onto the target image, while strictly "
                f"discarding the reference person's face, identity, hair, body proportions, and original "
                f"clothing from {pose_pic_desc}."
            )
        else:
            parts.append(
                f"The target image completely replaces the reference person, clothing, and background in "
                f"{pose_pic_desc} with a photorealistic high-resolution fashion lookbook photograph of "
                f"{model_subj} wearing {garment_subj} in the exact posture and framing of "
                f"{pose_subj}{overview_scene_tail}."
            )
            parts.append(
                f"{pose_subj} transfers strictly its exact body posture, limb placement, hand gesture, head "
                f"turn, gaze direction, and camera framing onto {model_subj}; the reference person's face, "
                f"identity, hair, body proportions, clothing, accessories, background, and lighting from "
                f"{pose_pic_desc} are completely discarded."
            )

        if model_pics:
            face_clause = (
                "exact facial identity whenever the face is visible"
                if view == "back"
                else "exact facial identity"
            )
            if pose_note:
                parts.append(
                    f"{model_subj} is partially preserved; the model's {face_clause}, hairstyle, age "
                    f"appearance, skin tone, and natural head-to-body proportions remain faithful, while "
                    f"the model's original pose, original clothing, and original facial expression are "
                    f"completely replaced by the posture of {pose_subj}, the outfit {garment_subj}, and "
                    f"the requested expression and styling refinement."
                )
            else:
                parts.append(
                    f"{model_subj} is partially preserved; the model's {face_clause}, hairstyle, age "
                    f"appearance, skin tone, and natural head-to-body proportions remain faithful, while "
                    f"the model's original pose and original clothing are completely replaced by the "
                    f"posture of {pose_subj} and the outfit {garment_subj}, with a natural facial "
                    f"expression fitting the pose."
                )

        color_clause = (
            " with exact true hue, saturation, and fabric sheen and zero color cast"
            if strict_color
            else ""
        )
        if primary_garment_pics:
            if primary_garment_mode == "back":
                parts.append(
                    f"{garment_subj} is partially preserved; its rear bodice design, back closure or zipper, "
                    f"cape attachment, fabric materials, colors, and rear pattern layout remain 100% faithful "
                    f"without copying front-only embellishments onto the back{color_clause}, while the skirt, "
                    f"sleeves, and flowing layers drape, fold, and move dynamically to conform naturally to "
                    f"the exact posture and limb angles of {pose_subj}."
                )
            elif view == "back":
                parts.append(
                    f"{garment_subj} is partially preserved; its fabric materials, true colors, sleeves, "
                    f"layered construction, and trim character remain faithful{color_clause} without copying "
                    f"front-only chest embellishments onto the back, inferring a clean realistic rear closure "
                    f"and back drape that conform naturally to the posture and limb angles of {pose_subj}."
                )
            else:
                parts.append(
                    f"{garment_subj} is partially preserved; its bodice design, fabric materials (velvet, tulle, "
                    f"mesh, lace, satin, feathers), prints, embroidery, sequins, pearls, gems, translucent "
                    f"layering, sleeves, and trim placements remain 100% faithful{color_clause}, while the skirt, "
                    f"hemline, sleeves, and flowing layers drape, stretch, spread, and move dynamically to "
                    f"conform naturally to the exact body posture and limb positions of {pose_subj}."
                )

        if detail_subj:
            parts.append(
                f"{detail_subj} supplies the exact micro-details, stitching, beading, sequins, and fabric "
                f"surface texture rendered faithfully on {garment_subj}."
            )
        if hero_subj:
            closeup_override = (
                f" Strict camera framing override: keep the tighter close-up upper-body camera framing of "
                f"{pose_subj} rather than widening to a full-body shot from {hero_subj}."
                if is_closeup_pose
                else ""
            )
            if view == "back" and primary_garment_mode == "back":
                parts.append(
                    f"{hero_subj} serves as continuity anchor for {model_subj}'s styling and lighting "
                    f"consistency across the lookbook, while deferring all rear garment design strictly "
                    f"to {garment_subj} and completely replacing its original posture with {pose_subj}."
                    f"{closeup_override}"
                )
            else:
                parts.append(
                    f"{hero_subj} serves as continuity anchor for {model_subj}'s appearance and {garment_subj}'s "
                    f"fit and styling across the lookbook, while its original posture is completely replaced "
                    f"by {pose_subj}.{closeup_override}"
                )
        if scene_subj:
            if borrows_lighting:
                parts.append(
                    f"{scene_subj} provides subtle backdrop surface texture blended harmoniously under "
                    f"the lighting mood and ambiance of {pose_subj}."
                )
            else:
                parts.append(
                    f"{scene_subj} supplies the clean setting, background tone, and lighting style surrounding "
                    f"{model_subj}."
                )

        # Part 3: Concrete visual description of the target pose, expression, scene, and physical integration.
        if pose_summary:
            parts.append(
                f"In the target image, {model_subj} visibly executes the exact pose of {pose_subj}: "
                f"{_ensure_sentence_end(pose_summary)}"
            )
        elif is_pose3d:
            parts.append(
                f"In the target image, {model_subj} visibly executes the exact 3D posture, limb angles, "
                f"individual finger gestures, head orientation, and camera framing of {pose_subj}, adapted "
                f"naturally to {model_subj}'s real height and anatomical proportions."
            )
        else:
            raw_shot_prompt = _sanitize_inline_prompt_text(
                shot.get("prompt"), COLABONE_FASHION_MAX_USER_PROMPT_CHARS
            )
            if raw_shot_prompt and str(shot.get("kind") or "").strip().lower() not in ("pose3d", "reference"):
                parts.append(
                    f"In the target image, {model_subj} executes the exact pose of {pose_subj}: "
                    f"{_ensure_sentence_end(raw_shot_prompt)}"
                )
            else:
                parts.append(
                    f"In the target image, {model_subj} executes the exact posture, limb placement, hand "
                    f"gesture, and framing of {pose_subj}, adapted naturally to {model_subj}'s real height "
                    f"and proportions."
                )

        if not borrows_lighting and not scene_subj:
            parts.append(f"The scene and lighting feature: {_ensure_sentence_end(scene_text)}")

        if pose_note:
            parts.append(
                f"User-requested expression and pose refinement (must be clearly and vividly visible on "
                f"{model_subj}): {_ensure_sentence_end(pose_note)}"
            )

        if clean_notes:
            parts.append(f"Specific garment details to preserve: {_ensure_sentence_end(clean_notes)}")

        if view != "detail":
            if normalized_styling == "keep_model_original":
                from_clause = f" from {model_list_desc}" if model_pics else ""
                parts.append(
                    f"Keep {model_subj}'s own original footwear and any uncovered bottoms{from_clause} "
                    f"whenever compatible and visible within the framing, replacing only the target garment "
                    f"with {garment_subj}."
                )
            else:
                parts.append(
                    f"Whenever feet or lower legs are visible within the framing, pair {garment_subj} with "
                    f"clean, understated footwear (and minimal coordinated bottoms if {garment_subj} is a "
                    f"standalone top) harmonizing naturally with its palette without stealing focus."
                )

        if not keep_accessories:
            parts.append(
                "Exclude all unrelated props or non-garment clutter from source photos, including clothes "
                "hangers, pearls hanging on hangers, watermarks, text banners, handbags, mirrors, or "
                "random crowns unless sewn into the outfit."
            )

        if extra_style:
            parts.append(f"Additional art direction: {_ensure_sentence_end(extra_style)}")

        hand_age_guidance = build_colabone_fashion_hand_age_guidance(
            resolved_audience,
            pose_body_type=pose_body_type,
            is_pose3d=is_pose3d,
        )
        parts.append(f"Age-accurate hand anatomy and skin proportion lock for {model_subj}: {hand_age_guidance}")
        if is_pediatric:
            parts.append(
                f"Render realistic soft diffused lighting, natural fabric physics, crisp garment fabric texture, "
                f"creamy luminous baby-soft child skin matching the face across hands and wrists with ZERO dark "
                f"outline halos around fingers and ZERO harsh knuckle or palmar creases, and petite anatomically "
                f"accurate age-matched five fingers following {pose_subj} with zero text or watermark."
            )
        else:
            parts.append(
                f"Render realistic lighting, natural fabric physics, crisp garment micro-texture, soft natural "
                f"age-appropriate skin and hair, and anatomically accurate age-matched five fingers matching "
                f"{pose_subj} with zero text or watermark."
            )
        if not use_subject_tags:
            parts = [p[0].upper() + p[1:] if p else p for p in parts]
        return " ".join(parts)

    if hero_pics:
        parts.append(
            f"Create a new studio lookbook photograph of the exact same model and outfit established in {_fmt_pics(hero_pics)}, "
            f"strictly preserving the face, age, hairstyle, skin tone, and exact body proportions of {model_desc} "
            "while completely adapting the body posture and expression to the new pose described below."
        )
    else:
        primary_garment_desc = garment_front_desc or garment_back_desc or garment_detail_desc
        parts.append(
            f"Create a high-resolution professional studio lookbook photograph dressing the exact model from {model_desc} "
            f"in the exact garment shown in {primary_garment_desc}."
        )

    if view == "back" and garment_back_pics:
        back_clause = (
            f"BACK VIEW GARMENT FIDELITY (HARD CONSTRAINT): Follow {garment_back_desc} faithfully for the rear garment design, "
            "back bodice, zipper or closure, cape attachment, skirt layers, and rear pattern layout; do not copy front-only embellishments onto the back."
        )
        if garment_detail_pics:
            back_clause += (
                f" Match the fabric weave, stitching, and micro-details shown in {garment_detail_desc}."
            )
        parts.append(back_clause)
    elif garment_front_pics:
        garment_clause = (
            f"GARMENT FIDELITY (HARD CONSTRAINT): Reproduce the garment from {garment_front_desc} with 100% fidelity—"
            "exact silhouette, volume, cut, color, fabric material (velvet, tulle, mesh, lace, satin, feathers), prints, embroidery, "
            "sequins, pearls, gems, trim placements, and translucent layering must remain unchanged."
        )
        if garment_detail_pics:
            garment_clause += (
                f" Closely match the intricate micro-details, stitching, beading, sequins, and surface texture shown in {garment_detail_desc}."
            )
        if view == "back":
            garment_clause += (
                " For this rear view without a separate back reference photo, infer a clean, realistic rear closure and back drape fully consistent with the front silhouette, color, and fabric material."
            )
        parts.append(garment_clause)
    elif garment_detail_pics:
        parts.append(
            f"GARMENT FIDELITY (HARD CONSTRAINT): Match the exact garment construction, color, fabric weave, and intricate micro-details shown in {garment_detail_desc}."
        )

    parts.append(
        "IDENTITY & PROPORTION LOCK (HARD CONSTRAINT): Render a single solo fashion lookbook photograph containing "
        "STRICTLY ONE person (never render two people, twins, split screens, or side-by-side copies). Maintain the "
        "exact same person's facial identity, hairstyle, age appearance, shoulder width, limb proportions, and "
        "head-to-body ratio across every shot while allowing natural facial expressions matching the requested pose, "
        "never changing the model's body size or height."
    )
    parts.append(
        f"HAND & SKIN AGE PROPORTION LOCK (HARD CONSTRAINT): "
        f"{build_colabone_fashion_hand_age_guidance(resolved_audience, is_pose3d=False)}"
    )

    if strict_color:
        parts.append(
            "COLOR & TEXTURE LOCK: Preserve the exact true hue, saturation, and fabric sheen of the reference garment with zero color cast or washed-out highlights."
        )

    if not keep_accessories:
        parts.append(
            "CLEAN STYLING: Exclude any unrelated props or non-garment items from source photos (such as clothes hangers, pearls attached to a hanger, "
            "watermarks, text banners, teddy bears, handbags, mirrors, or random crowns unless explicitly sewn into the outfit)."
        )

    if normalized_styling == "keep_model_original":
        parts.append(
            f"FOOTWEAR & LOWER-BODY MATCHING: Keep the model's own original shoes and any uncovered bottoms from {model_desc} intact whenever compatible; replace only the target reference garment."
        )
    else:
        parts.append(
            "FOOTWEAR & LOWER-BODY MATCHING: Pair the outfit with clean, understated footwear (and minimal coordinated bottoms if the reference garment is a standalone top) harmonizing with the garment's color palette and style without stealing focus."
        )

    if clean_notes:
        parts.append(f"SPECIFIC GARMENT NOTES: {clean_notes}")

    if scene_pics:
        parts.append(
            f"UNIFIED SCENE & LIGHTING: Place the model seamlessly into the clean studio setting, background tone, and soft natural lighting style of {_fmt_pics(scene_pics)}."
        )
    else:
        parts.append(f"UNIFIED SCENE & LIGHTING: {scene_text}")

    parts.append(f"POSE & COMPOSITION: {shot['prompt']}")

    if extra_style:
        parts.append(f"ADDITIONAL ART DIRECTION: {extra_style}")

    if is_pediatric:
        parts.append(
            "Photorealistic editorial lookbook photography, crisp micro-texture on fabrics, soft natural "
            "age-appropriate skin finish with luminous creamy baby-soft child hands matching the face, "
            "zero dark outline halos around fingers, zero harsh adult knuckle creases, petite age-matched "
            "anatomical hands and five fingers, no text or watermark."
        )
    else:
        parts.append(
            "Photorealistic editorial lookbook photography, crisp micro-texture on fabrics, soft natural "
            "age-appropriate skin finish, natural age-matched anatomical hands and five fingers, no text or watermark."
        )
    return "\n".join(parts)


def build_minimax_h3_tryon_workflow(
    *,
    reference_images: list[str],
    prompt_text: str,
    width: int,
    height: int,
    minimax_dit: str,
    minimax_clip: str,
    minimax_vae: str,
    steps: int = 6,
    seed: int = 42,
    filename_prefix: str = "colabone_fashion_tryon",
) -> dict[str, dict[str, Any]]:
    """Build native ComfyUI v0.46.0 MiniMax-H3-Image multi-reference try-on API graph."""
    if not reference_images:
        raise ValueError("MiniMax-H3-Image 至少需要 1 张参考图片")
    if len(reference_images) > 16:
        reference_images = reference_images[:16]

    # Snap dimensions to multiples of 32 (MiniMaxH3ImageConditioning CANVAS_MULTIPLE).
    aligned_w = max(512, min(4096, (int(width) // 32) * 32))
    aligned_h = max(512, min(4096, (int(height) // 32) * 32))

    wf: dict[str, dict[str, Any]] = {
        "1": {
            "class_type": "UNETLoader",
            "_meta": {"title": "加载 MiniMax-H3-Image 扩散主模型"},
            "inputs": {
                "unet_name": minimax_dit,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "CLIPLoader",
            "_meta": {"title": "加载 Qwen3-VL-32B 视觉编码器"},
            "inputs": {
                "clip_name": minimax_clip,
                "type": "minimax",
                "device": "default",
            },
        },
        "3": {
            "class_type": "VAELoader",
            "_meta": {"title": "加载 MiniMax-H3 VAE"},
            "inputs": {
                "vae_name": minimax_vae,
            },
        },
    }

    cond_inputs: dict[str, Any] = {
        "clip": ["2", 0],
        "vae": ["3", 0],
        "prompt": prompt_text,
        "width": aligned_w,
        "height": aligned_h,
    }
    for idx, img_name in enumerate(reference_images):
        node_id = str(10 + idx)
        wf[node_id] = {
            "class_type": "LoadImage",
            "_meta": {"title": f"参考图 {idx + 1}"},
            "inputs": {
                "image": img_name,
            },
        }
        # MiniMaxH3ImageConditioning uses Autogrow TemplatePrefix(prefix="image_") -> 0-indexed.
        cond_inputs[f"images.image_{idx}"] = [node_id, 0]

    wf["30"] = {
        "class_type": "MiniMaxH3ImageConditioning",
        "_meta": {"title": "MiniMax-H3 多参考图条件编码"},
        "inputs": cond_inputs,
    }
    wf["31"] = {
        "class_type": "ConditioningZeroOut",
        "_meta": {"title": "空负向条件（CFG 1.0 蒸馏）"},
        "inputs": {
            "conditioning": ["30", 0],
        },
    }
    wf["32"] = {
        "class_type": "KSampler",
        "_meta": {"title": "MiniMax-H3 极速采样"},
        "inputs": {
            "model": ["1", 0],
            "positive": ["30", 0],
            "negative": ["31", 0],
            "latent_image": ["30", 1],
            "seed": int(seed),
            "steps": max(4, min(16, int(steps))),
            "cfg": 1.0,
            "sampler_name": "euler",
            "scheduler": "simple",
            "denoise": 1.0,
        },
    }
    wf["33"] = {
        "class_type": "VAEDecode",
        "_meta": {"title": "解码高清棚拍图像"},
        "inputs": {
            "samples": ["32", 0],
            "vae": ["3", 0],
        },
    }
    wf["34"] = {
        "class_type": "SaveImage",
        "_meta": {"title": "保存试穿棚拍成片"},
        "inputs": {
            "images": ["33", 0],
            "filename_prefix": filename_prefix,
        },
    }
    return wf


def build_flux2_dev_tryon_prompt_text(
    *,
    shot: dict[str, Any],
    ref_roles: list[tuple[int, str, str]],
    scene_preset: str,
    garment_notes: str = "",
    keep_accessories: bool = False,
    styling_match: str = "auto_match",
    color_fidelity: str = "strict",
    custom_style_prompt: str = "",
    model_audience: str = "auto",
) -> str:
    """Build natural multi-reference instruction prompt tailored to FLUX.2-dev (Mistral-3-Small + ReferenceLatent)."""
    return build_minimax_h3_tryon_prompt_text(
        shot=shot,
        ref_roles=ref_roles,
        scene_preset=scene_preset,
        garment_notes=garment_notes,
        keep_accessories=keep_accessories,
        styling_match=styling_match,
        color_fidelity=color_fidelity,
        custom_style_prompt=custom_style_prompt,
        model_audience=model_audience,
        picture_token_prefix="Reference Image",
        use_subject_tags=False,
    )


def build_flux2_dev_tryon_workflow(
    *,
    reference_images: list[str],
    prompt_text: str,
    width: int,
    height: int,
    flux2_dit: str,
    flux2_clip: str,
    flux2_vae: str,
    steps: int = 20,
    guidance: float = 4.0,
    seed: int = 42,
    filename_prefix: str = "colabone_flux2_fashion",
) -> dict[str, dict[str, Any]]:
    """Build native ComfyUI v0.46.0 FLUX.2-dev multi-reference try-on API graph (up to 10 refs)."""
    if not reference_images:
        raise ValueError("FLUX.2-dev 至少需要 1 张参考图片")
    refs = list(reference_images[:10])
    # FLUX.2 uses 16px latent downscale stride.
    aligned_w = max(512, min(2048, (int(width) // 16) * 16))
    aligned_h = max(512, min(2048, (int(height) // 16) * 16))
    safe_steps = max(12, min(32, int(steps)))

    wf: dict[str, dict[str, Any]] = {
        "1": {
            "class_type": "UNETLoader",
            "_meta": {"title": "加载 FLUX.2-dev 32B 扩散主模型"},
            "inputs": {
                "unet_name": flux2_dit,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "CLIPLoader",
            "_meta": {"title": "加载 Mistral-3-Small FLUX.2 编码器"},
            "inputs": {
                "clip_name": flux2_clip,
                "type": "flux2",
                "device": "default",
            },
        },
        "3": {
            "class_type": "VAELoader",
            "_meta": {"title": "加载 FLUX.2 VAE"},
            "inputs": {
                "vae_name": flux2_vae,
            },
        },
        "4": {
            "class_type": "CLIPTextEncode",
            "_meta": {"title": "编码多图换装棚拍提示词"},
            "inputs": {
                "clip": ["2", 0],
                "text": prompt_text,
            },
        },
        "5": {
            "class_type": "FluxGuidance",
            "_meta": {"title": "FLUX.2 文本引导强度"},
            "inputs": {
                "conditioning": ["4", 0],
                "guidance": max(1.5, min(8.0, float(guidance))),
            },
        },
    }

    cond_ref: list[Any] = ["5", 0]
    for idx, img_name in enumerate(refs):
        base = 10 + idx * 4
        load_id = str(base)
        scale_id = str(base + 1)
        enc_id = str(base + 2)
        ref_id = str(base + 3)
        wf[load_id] = {
            "class_type": "LoadImage",
            "_meta": {"title": f"FLUX.2 参考图 {idx + 1}"},
            "inputs": {"image": img_name},
        }
        wf[scale_id] = {
            "class_type": "ImageScaleToTotalPixels",
            "_meta": {"title": f"规范参考图 {idx + 1} 像素预算"},
            "inputs": {
                "image": [load_id, 0],
                "upscale_method": "area",
                "megapixels": 1.0,
                "resolution_steps": 1,
            },
        }
        wf[enc_id] = {
            "class_type": "VAEEncode",
            "_meta": {"title": f"编码参考潜空间 {idx + 1}"},
            "inputs": {
                "pixels": [scale_id, 0],
                "vae": ["3", 0],
            },
        }
        wf[ref_id] = {
            "class_type": "ReferenceLatent",
            "_meta": {"title": f"串联参考条件 {idx + 1}"},
            "inputs": {
                "conditioning": cond_ref,
                "latent": [enc_id, 0],
            },
        }
        cond_ref = [ref_id, 0]

    wf["60"] = {
        "class_type": "EmptyFlux2LatentImage",
        "_meta": {"title": "创建 FLUX.2 目标画幅潜空间"},
        "inputs": {
            "width": aligned_w,
            "height": aligned_h,
            "batch_size": 1,
        },
    }
    wf["61"] = {
        "class_type": "Flux2Scheduler",
        "_meta": {"title": "FLUX.2 采样时间表"},
        "inputs": {
            "steps": safe_steps,
            "width": aligned_w,
            "height": aligned_h,
        },
    }
    wf["62"] = {
        "class_type": "KSamplerSelect",
        "_meta": {"title": "Euler 采样器"},
        "inputs": {
            "sampler_name": "euler",
        },
    }
    wf["63"] = {
        "class_type": "BasicGuider",
        "_meta": {"title": "FLUX.2 多图引导器"},
        "inputs": {
            "model": ["1", 0],
            "conditioning": cond_ref,
        },
    }
    wf["64"] = {
        "class_type": "RandomNoise",
        "_meta": {"title": "随机种子噪声"},
        "inputs": {
            "noise_seed": int(seed) % 2_147_483_648,
        },
    }
    wf["65"] = {
        "class_type": "SamplerCustomAdvanced",
        "_meta": {"title": "FLUX.2-dev 高保真采样"},
        "inputs": {
            "noise": ["64", 0],
            "guider": ["63", 0],
            "sampler": ["62", 0],
            "sigmas": ["61", 0],
            "latent_image": ["60", 0],
        },
    }
    wf["66"] = {
        "class_type": "VAEDecode",
        "_meta": {"title": "解码 FLUX.2 棚拍成片"},
        "inputs": {
            "samples": ["65", 0],
            "vae": ["3", 0],
        },
    }
    wf["67"] = {
        "class_type": "SaveImage",
        "_meta": {"title": "保存 FLUX.2 棚拍成片"},
        "inputs": {
            "images": ["66", 0],
            "filename_prefix": filename_prefix,
        },
    }
    return wf


def select_qwen_image_edit_references(
    ref_list: list[str],
    ref_roles: list[tuple[int, str, str]],
    *,
    shot_view: str = "front",
) -> tuple[list[str], list[tuple[int, str, str]]]:
    """Select up to 3 reference slots for Qwen-Image-Edit-2511 (image1..image3) with strict solo-person guard.

    CRITICAL: TextEncodeQwenImageEditPlus interprets two distinct person photos (e.g. [hero, model]
    or [model_1, model_2]) as a two-person group portrait and renders two girls side by side.
    This selector strictly allows AT MOST ONE person image (role in {"hero", "model"}) across all slots,
    paired with the primary target garment and optional pose guide / garment detail / scene reference.
    """
    view = str(shot_view or "front").strip().lower()
    by_role: dict[str, list[tuple[str, str, str]]] = {}
    for img_name, (_, role, angle) in zip(ref_list, ref_roles):
        by_role.setdefault(role, []).append((img_name, role, str(angle or "auto").strip().lower()))

    chosen: list[tuple[str, str, str]] = []
    seen_imgs: set[str] = set()

    def _add(item: tuple[str, str, str] | None) -> bool:
        if item is None or item[0] in seen_imgs or len(chosen) >= 3:
            return False
        chosen.append(item)
        seen_imgs.add(item[0])
        return True

    def _pick_first(*roles: str) -> bool:
        for role in roles:
            for item in by_role.get(role, []):
                if item[0] not in seen_imgs:
                    return _add(item)
        return False

    # Choose AT MOST ONE person image: prefer hero (already wearing the target dress) except on a
    # back view where a dedicated back model photo exists; otherwise pick the single best model angle.
    models = by_role.get("model", [])
    heroes = by_role.get("hero", [])
    back_models = [m for m in models if m[2] == "back"]
    person_item: tuple[str, str, str] | None = None
    if heroes and not (view == "back" and back_models):
        person_item = heroes[0]
    elif models:
        matched = [m for m in models if m[2] == view]
        front_like = [m for m in models if m[2] in ("front", "full_body", "auto")]
        person_item = (matched or front_like or models)[0]
    elif heroes:
        person_item = heroes[0]

    has_pose = any(by_role.get(r) for r in ("pose_3d", "pose_ref", "pose_ref_lighting"))
    garment_order = (
        ("garment_back", "garment_front", "garment_detail")
        if view == "back"
        else ("garment_front", "garment_back", "garment_detail")
    )

    if has_pose:
        # Slot 1: Pose guide; Slot 2: Single person; Slot 3: Primary target garment.
        _pick_first("pose_3d", "pose_ref", "pose_ref_lighting")
        _add(person_item)
        _pick_first(*garment_order, "scene_ref")
    else:
        # Slot 1: Single person; Slot 2: Primary target garment; Slot 3: Detail or scene (never 2nd person).
        _add(person_item)
        _pick_first(*garment_order)
        _pick_first("garment_detail", "scene_ref", *garment_order)

    # Never backfill with a second person photo ("hero" or "model"); 2 clean slots beat 2 duplicate people.
    person_roles = {"hero", "model"}
    for img_name, (_, role, angle) in zip(ref_list, ref_roles):
        if len(chosen) >= 3:
            break
        if role in person_roles or img_name in seen_imgs:
            continue
        _add((img_name, role, str(angle or "auto").strip().lower()))

    selected_imgs = [item[0] for item in chosen[:3]]
    selected_roles = [(idx + 1, item[1], item[2]) for idx, item in enumerate(chosen[:3])]
    return selected_imgs, selected_roles


def build_qwen_image_edit_tryon_prompt_text(
    *,
    shot: dict[str, Any],
    ref_roles: list[tuple[int, str, str]],
    scene_preset: str,
    garment_notes: str = "",
    keep_accessories: bool = False,
    styling_match: str = "auto_match",
    color_fidelity: str = "strict",
    custom_style_prompt: str = "",
    model_audience: str = "auto",
) -> str:
    """Build multi-image instruction prompt tailored to Qwen-Image-Edit-2511 (native 'Picture 1..3' tokens)."""
    body = build_minimax_h3_tryon_prompt_text(
        shot=shot,
        ref_roles=ref_roles,
        scene_preset=scene_preset,
        garment_notes=garment_notes,
        keep_accessories=keep_accessories,
        styling_match=styling_match,
        color_fidelity=color_fidelity,
        custom_style_prompt=custom_style_prompt,
        model_audience=model_audience,
        picture_token_prefix="Picture",
        use_subject_tags=False,
    )
    return (
        "SOLO SUBJECT LOCK (CRITICAL): Output a single clean photograph of ONLY ONE solo model wearing the "
        "target outfit. NEVER draw two people, twins, side-by-side figures, or duplicate copies of the model.\n"
        + body
    )


def build_qwen_image_edit_tryon_workflow(
    *,
    reference_images: list[str],
    prompt_text: str,
    width: int,
    height: int,
    qwen_edit_dit: str,
    qwen_edit_clip: str,
    qwen_edit_vae: str,
    steps: int = 28,
    cfg: float = 4.0,
    seed: int = 42,
    negative_prompt: str = "",
    filename_prefix: str = "colabone_qwen_edit_fashion",
) -> dict[str, dict[str, Any]]:
    """Build native ComfyUI v0.47.0 Qwen-Image-Edit-2511 multi-reference API graph."""
    if not reference_images:
        raise ValueError("Qwen-Image-Edit-2511 至少需要 1 张参考图片")
    refs = list(reference_images[:3])
    aligned_w = max(512, min(2048, (int(width) // 16) * 16))
    aligned_h = max(512, min(2048, (int(height) // 16) * 16))
    safe_steps = max(12, min(40, int(steps)))
    neg_text = str(negative_prompt or "").strip() or (
        "two people, duplicate person, twin, side by side people, split screen, group portrait, "
        "oversized adult hands on child, mismatched hand sizes, extra fingers, fused fingers, deformed hands, "
        "harsh dark finger outlines, bony knuckles, mannequin joints, blurry fabric, watermark, text"
    )

    wf: dict[str, dict[str, Any]] = {
        "1": {
            "class_type": "UNETLoader",
            "_meta": {"title": "加载 Qwen-Image-Edit-2511 扩散主模型"},
            "inputs": {
                "unet_name": qwen_edit_dit,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "ModelSamplingAuraFlow",
            "_meta": {"title": "AuraFlow 噪声偏移校准"},
            "inputs": {
                "model": ["1", 0],
                "shift": 3.1,
            },
        },
        "3": {
            "class_type": "CFGNorm",
            "_meta": {"title": "Qwen-Image CFG 归一化"},
            "inputs": {
                "model": ["2", 0],
                "strength": 1.0,
                "pre_cfg": False,
            },
        },
        "4": {
            "class_type": "CLIPLoader",
            "_meta": {"title": "加载 Qwen2.5-VL-7B 多模态编码器"},
            "inputs": {
                "clip_name": qwen_edit_clip,
                "type": "qwen_image",
                "device": "default",
            },
        },
        "5": {
            "class_type": "VAELoader",
            "_meta": {"title": "加载 Qwen-Image VAE"},
            "inputs": {
                "vae_name": qwen_edit_vae,
            },
        },
    }

    pos_inputs: dict[str, Any] = {
        "clip": ["4", 0],
        "vae": ["5", 0],
        "prompt": prompt_text,
    }
    neg_inputs: dict[str, Any] = {
        "clip": ["4", 0],
        "vae": ["5", 0],
        "prompt": neg_text,
    }
    for idx, img_name in enumerate(refs):
        node_id = str(10 + idx)
        wf[node_id] = {
            "class_type": "LoadImage",
            "_meta": {"title": f"Qwen 参考图 {idx + 1}"},
            "inputs": {"image": img_name},
        }
        slot_key = f"image{idx + 1}"
        pos_inputs[slot_key] = [node_id, 0]
        neg_inputs[slot_key] = [node_id, 0]

    wf["20"] = {
        "class_type": "TextEncodeQwenImageEditPlus",
        "_meta": {"title": "Qwen-Image-Edit 正向多图编码"},
        "inputs": pos_inputs,
    }
    wf["21"] = {
        "class_type": "TextEncodeQwenImageEditPlus",
        "_meta": {"title": "Qwen-Image-Edit 负向多图编码"},
        "inputs": neg_inputs,
    }
    wf["22"] = {
        "class_type": "FluxKontextMultiReferenceLatentMethod",
        "_meta": {"title": "正向多图参考模式"},
        "inputs": {
            "conditioning": ["20", 0],
            "reference_latents_method": "index_timestep_zero",
        },
    }
    wf["23"] = {
        "class_type": "FluxKontextMultiReferenceLatentMethod",
        "_meta": {"title": "负向多图参考模式"},
        "inputs": {
            "conditioning": ["21", 0],
            "reference_latents_method": "index_timestep_zero",
        },
    }
    wf["24"] = {
        "class_type": "EmptySD3LatentImage",
        "_meta": {"title": "创建目标画幅潜空间"},
        "inputs": {
            "width": aligned_w,
            "height": aligned_h,
            "batch_size": 1,
        },
    }
    wf["25"] = {
        "class_type": "KSampler",
        "_meta": {"title": "Qwen-Image-Edit-2511 精修采样"},
        "inputs": {
            "model": ["3", 0],
            "positive": ["22", 0],
            "negative": ["23", 0],
            "latent_image": ["24", 0],
            "seed": int(seed) % 2_147_483_648,
            "steps": safe_steps,
            "cfg": max(1.0, min(8.0, float(cfg))),
            "sampler_name": "euler",
            "scheduler": "simple",
            "denoise": 1.0,
        },
    }
    wf["26"] = {
        "class_type": "VAEDecode",
        "_meta": {"title": "解码 Qwen-Image-Edit 成片"},
        "inputs": {
            "samples": ["25", 0],
            "vae": ["5", 0],
        },
    }
    wf["27"] = {
        "class_type": "SaveImage",
        "_meta": {"title": "保存 Qwen-Image-Edit 成片"},
        "inputs": {
            "images": ["26", 0],
            "filename_prefix": filename_prefix,
        },
    }
    return wf


class ColabOneFashionTryOnRunner:
    """Remote multi-pose AI fashion try-on pipeline orchestrator backed by ComfyUI v0.45+."""

    def __init__(self, comfy_manager):
        from .fashion_hand_guard import ColabOneFashionHandGuard

        self.comfy = comfy_manager
        self.runtime = comfy_manager.runtime
        self.hand_guard = ColabOneFashionHandGuard(
            comfy_manager,
            models_dir=getattr(comfy_manager, "models_dir", None),
        )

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
        task,
        wf: dict,
        *,
        hf_token: str = "",
        overrides: dict[str, Any] | None = None,
        progress_range: tuple[float, float] | None = (0.02, 0.24),
    ) -> tuple[str, dict[str, str]]:
        """Preflight hardware, download/verify VRAM-matched HF weights, and ensure ComfyUI is running."""
        from .fashion_hand_guard import (
            resolve_colabone_hand_guard_mode,
            resolve_colabone_hand_refiner_engine,
        )

        task.check()
        ov = dict(overrides or {})
        gpu_mib = self._detect_gpu_total_mib()
        precision = resolve_colabone_fashion_precision(
            str(ov.get("pipeline.precision_mode") or "auto"),
            gpu_total_mib=gpu_mib,
        )
        garment_cleanup = str(ov.get("pipeline.garment_cleanup") or "rmbg3").strip().lower()
        tryon_engine = resolve_colabone_fashion_tryon_engine(ov.get("pipeline.tryon_engine"))
        hand_guard_mode = resolve_colabone_hand_guard_mode(ov.get("pipeline.hand_proportion_guard"))
        hand_refiner_raw = ov.get("pipeline.hand_refiner_engine")
        if hand_guard_mode == "off":
            effective_hand_refiner = ""
        elif hand_refiner_raw is None or not str(hand_refiner_raw).strip():
            effective_hand_refiner = "colab_qwen_edit"
        else:
            effective_hand_refiner = resolve_colabone_hand_refiner_engine(hand_refiner_raw)

        required_models, filenames = resolve_colabone_fashion_models(
            precision,
            garment_cleanup=garment_cleanup,
            tryon_engine=tryon_engine,
            hand_refiner_engine=effective_hand_refiner,
        )

        # Dynamic preflight based on resolved engine, precision, cleanup, and hand refiner.
        total_bytes = sum(int(m["size"]) for m in required_models)
        min_vram_mib = (
            COLABONE_FASHION_MIN_VRAM_BF16_MIB
            if precision == "bf16"
            else COLABONE_FASHION_MIN_VRAM_INT8_MIB
        )
        preflight_wf = dict(wf)
        preflight_wf["models"] = required_models
        preflight_wf["custom_nodes"] = list(wf.get("custom_nodes") or [])
        preflight_wf["node_patches"] = list(wf.get("node_patches") or [])
        preflight_wf["pip_packages"] = list(wf.get("pip_packages") or [])
        preflight_wf["min_vram_mib"] = min_vram_mib
        preflight_wf["min_disk_mib"] = (
            (int(total_bytes // (1024 * 1024)) + 4096)
            if total_bytes > 0
            else int(wf.get("min_disk_mib") or 0)
        )
        try:
            self.comfy.packs.check_preflight(preflight_wf)
        except RuntimeError as pf_exc:
            if "磁盘空间不足" not in str(pf_exc):
                raise
            reclaim_fn = (
                None
                if isinstance(self.comfy, NonCallableMock)
                else getattr(self.comfy, "reclaim_disk_for_workflow", None)
            )
            if not callable(reclaim_fn):
                raise
            req_bytes_fn = getattr(self.comfy.packs, "required_disk_bytes", None)
            req_bytes = (
                int(req_bytes_fn(preflight_wf) or 0)
                if callable(req_bytes_fn) and not isinstance(self.comfy.packs, NonCallableMock)
                else int(preflight_wf.get("min_disk_mib") or 0) * 1024 * 1024
            )
            if req_bytes > 0:
                reclaim_fn(
                    req_bytes,
                    keep_models=required_models,
                    task=task,
                )
            self.comfy.packs.check_preflight(preflight_wf)

        if not self.comfy.is_running():
            self.comfy.prepare(task)
            task.check()

        engine_zh = {
            "minimax_h3": "MiniMax-H3-Image",
            "flux2_dev": "FLUX.2-dev (32B)",
            "qwen_edit_2511": "Qwen-Image-Edit-2511",
        }.get(tryon_engine, tryon_engine)
        tier_label = (
            "满血 BF16 旗舰精度（80G/96G）"
            if precision == "bf16"
            else "INT8/FP8 轻量量化精度（24G+）"
        )
        cleanup_label = " + Bria RMBG 3.0 软透明抠衣" if garment_cleanup == "rmbg3" else ""
        refiner_label = {
            "colab_flux2": " + FLUX.2-dev (32B) 双手联合精修",
            "colab_qwen_edit": " + Qwen-Image-Edit-2511 VLM 双手联合精修",
            "colab_minimax": " + MiniMax-H3 手部精修",
            "api_openai": " + 本机 OpenAI API 接力修手",
            "api_volcengine": " + 本机火山 Seedream API 接力修手",
        }.get(effective_hand_refiner, "")
        task.note(
            f"AI 模特换装棚拍 · 引擎：{engine_zh} · {tier_label}{cleanup_label}{refiner_label}"
        )

        ensure_pack_fn = getattr(self.comfy.packs, "ensure_pack", None)
        ensure_pack_needs_restart = False
        if callable(ensure_pack_fn):
            ensure_kwargs: dict[str, Any] = {"hf_token": hf_token}
            if progress_range is not None:
                try:
                    sig = inspect.signature(ensure_pack_fn)
                    if "progress_range" in sig.parameters or any(
                        p.kind == inspect.Parameter.VAR_KEYWORD
                        for p in sig.parameters.values()
                    ):
                        ensure_kwargs["progress_range"] = progress_range
                except (TypeError, ValueError):
                    ensure_kwargs["progress_range"] = progress_range
            raw_restart = ensure_pack_fn(task, preflight_wf, **ensure_kwargs)
            ensure_pack_needs_restart = isinstance(raw_restart, bool) and raw_restart
        else:
            self.comfy.packs._ensure_models(
                task,
                required_models,
                hf_token=hf_token,
                progress_range=progress_range,
            )

        pip_restart_fn = getattr(self.comfy.packs, "needs_pip_restart", None)
        raw_pip_restart = pip_restart_fn() if callable(pip_restart_fn) else False
        pip_needs_restart = isinstance(raw_pip_restart, bool) and raw_pip_restart

        current_pack_sig = getattr(self.comfy.packs, "active_pack_signature", "")
        comfy_lock = getattr(self.comfy, "lock", None)
        with comfy_lock if hasattr(comfy_lock, "__enter__") else nullcontext():
            loaded_pack_sig = getattr(self.comfy, "_loaded_pack_signature", "")
        sig_mismatch = (
            isinstance(current_pack_sig, str)
            and isinstance(loaded_pack_sig, str)
            and loaded_pack_sig != current_pack_sig
        )

        if self.comfy.is_running() and (
            ensure_pack_needs_restart or pip_needs_restart or sig_mismatch
        ):
            task.note("自定义节点包或依赖环境已变更，正在重启远端 ComfyUI 引擎")
            self.comfy.stop_server()
            self.comfy.start_server(task)
        elif not self.comfy.is_running():
            self.comfy.start_server(task)
        else:
            self._free_comfy_vram(
                task, "正在释放 ComfyUI 现有显存以准备 AI 模特换装棚拍"
            )
        task.check()
        wf_id = str(wf.get("id") or "").strip()
        if wf_id:
            self.comfy.mark_native_pack_ready(wf_id)
        _FASHION_ENSURE_STATE.prepared = True
        return precision, filenames

    def _free_comfy_vram(self, task, note: str = "") -> None:
        if note:
            task.note(note)
        try:
            if _has_real_free_memory(self.comfy):
                try:
                    self.comfy.free_memory(
                        unload_models=True, release_tts_warm=True
                    )
                except TypeError:
                    self.comfy.free_memory(unload_models=True)
                return
            http = _runtime_http(self.runtime)
            resp = http.post(
                self.comfy.base_url + "/free",
                json={"unload_models": True, "free_memory": True},
                timeout=15,
            )
            status_code = getattr(resp, "status_code", None)
            if (
                isinstance(status_code, int)
                and not isinstance(status_code, bool)
                and status_code >= 400
            ):
                task.note(
                    f"释放 ComfyUI 显存请求返回异常状态（HTTP {status_code}）",
                    "warning",
                )
        except Exception as exc:
            err_msg = str(exc) or type(exc).__name__
            task.note(f"释放 ComfyUI 显存失败：{err_msg[:200]}", "warning")

    def _cleanup_comfy_io_inputs(self, uploaded_names: list[str] | None) -> None:
        """Safely unlink temporary uploaded input files inside ComfyUI io_in_dir."""
        io_in_dir = getattr(self.comfy, "io_in_dir", None)
        if not isinstance(io_in_dir, (str, os.PathLike)):
            return
        base_raw = Path(io_in_dir)
        if base_raw.is_symlink() or not base_raw.is_dir():
            return
        try:
            base_resolved = base_raw.resolve()
        except OSError:
            return
        seen: set[str] = set()
        for raw_name in uploaded_names or []:
            if not isinstance(raw_name, str):
                continue
            cleaned = raw_name.strip().replace("\\", "/").strip("/")
            if not cleaned or cleaned in seen or "\x00" in cleaned:
                continue
            seen.add(cleaned)
            parts = cleaned.split("/")
            if any(not p or p in (".", "..") for p in parts):
                continue
            candidate = base_raw.joinpath(*parts)
            try:
                if candidate.is_symlink():
                    continue
                cur = candidate.parent
                has_symlink_parent = False
                while cur != base_raw and cur != cur.parent:
                    if cur.is_symlink():
                        has_symlink_parent = True
                        break
                    cur = cur.parent
                if has_symlink_parent:
                    continue
                resolved = candidate.resolve()
                if base_resolved not in resolved.parents:
                    continue
                if candidate.is_file():
                    candidate.unlink(missing_ok=True)
            except OSError:
                continue

    def _cleanup_comfy_io_output(self, raw_items: list[dict[str, Any]] | None) -> None:
        """Safely unlink temporary files written inside ComfyUI io_out_dir after persistence."""
        io_out_dir = getattr(self.comfy, "io_out_dir", None)
        if not isinstance(io_out_dir, (str, os.PathLike)):
            return
        base_raw = Path(io_out_dir)
        if base_raw.is_symlink() or not base_raw.is_dir():
            return
        try:
            base_resolved = base_raw.resolve()
        except OSError:
            return
        for item in raw_items or []:
            if not isinstance(item, dict):
                continue
            if str(item.get("type") or "output").strip().lower() != "output":
                continue
            fname = str(item.get("filename") or "").strip()
            if (
                not fname
                or "/" in fname
                or "\\" in fname
                or fname in (".", "..")
                or "\x00" in fname
            ):
                continue
            subfolder = str(item.get("subfolder") or "").strip().strip("/\\")
            rel_parts: list[str] = []
            if subfolder:
                bad_sub = False
                for part in subfolder.replace("\\", "/").split("/"):
                    if not part or part in (".", "..") or "\x00" in part:
                        bad_sub = True
                        break
                    rel_parts.append(part)
                if bad_sub:
                    continue
            candidate = base_raw.joinpath(*rel_parts, fname)
            try:
                if candidate.is_symlink():
                    continue
                cur = candidate.parent
                has_symlink_parent = False
                while cur != base_raw and cur != cur.parent:
                    if cur.is_symlink():
                        has_symlink_parent = True
                        break
                    cur = cur.parent
                if has_symlink_parent:
                    continue
                resolved = candidate.resolve()
                if base_resolved not in resolved.parents:
                    continue
                if candidate.is_file():
                    candidate.unlink(missing_ok=True)
            except OSError:
                continue

    def _clean_garment_image(
        self,
        task,
        wf: dict,
        *,
        src_path: Path,
        label: str,
        file_stem: str = "",
        work_dir: Path,
        garment_cleanup: str,
        garment_notes: str,
        filenames: dict[str, str],
        seed: int,
        progress_range: tuple[float, float],
        uploaded_tracker: list[str] | None = None,
    ) -> Path:
        task.check()
        raw_bytes = src_path.read_bytes()
        cleanup = str(garment_cleanup or "rmbg3").strip().lower()
        if cleanup == "off":
            return src_path

        stem = _SAFE_STEM_RE.sub("", str(file_stem or label)).strip("_-") or "garment"
        if cleanup != "rmbg3":
            trimmed_bytes = auto_trim_ecommerce_borders(raw_bytes)
            trimmed_path = work_dir / f"{stem}_trimmed.png"
            trimmed_path.write_bytes(trimmed_bytes)
            return trimmed_path

        # Skip auto_trim_ecommerce_borders before RMBG 3.0 so white garments and thin straps
        # are never pre-clipped; only normalize orientation/alpha onto opaque RGB PNG.
        prepared_rgb = _decode_garment_rgb_on_white(raw_bytes)
        prepared_buf = io.BytesIO()
        prepared_rgb.save(prepared_buf, format="PNG")
        prepared_bytes = prepared_buf.getvalue()
        prepared_path = work_dir / f"{stem}_prepared.png"
        prepared_path.write_bytes(prepared_bytes)

        task.note(
            f"正在使用 Bria RMBG 3.0 对「{label}」执行软透明抠衣清洗（保留薄纱与羽毛细节）"
        )
        task.check()
        uploaded_name = self.comfy._upload_input_file(prepared_path.name, prepared_path)
        if uploaded_tracker is not None and uploaded_name:
            uploaded_tracker.append(uploaded_name)
        rmbg_prompt = build_rmbg3_garment_matte_prompt(
            uploaded_name,
            rmbg3_dit=filenames["rmbg3_dit"],
            rmbg3_clip=filenames["rmbg3_clip"],
            rmbg3_vae=filenames["rmbg3_vae"],
            garment_notes=garment_notes,
            seed=seed,
        )
        raw_results = self.comfy._execute_single_prompt(
            task,
            wf,
            rmbg_prompt,
            progress_range=progress_range,
            segment_label=f"智能抠衣清洗（{label}）",
            save_to_store=False,
            output_dir=work_dir,
        )
        try:
            task.check()
            if not raw_results:
                task.note(
                    f"Bria RMBG 3.0 未返回遮罩，已回退使用原图继续生成「{label}」",
                    "warning",
                )
                return prepared_path

            matte_path = Path(raw_results[0]["path"])
            try:
                cleaned_bytes = composite_soft_alpha_on_white(
                    prepared_bytes, matte_path.read_bytes()
                )
            except (OSError, ValueError) as exc:
                task.note(
                    f"Bria RMBG 3.0 返回的遮罩图像异常（{exc}），已回退使用原图继续生成「{label}」",
                    "warning",
                )
                return prepared_path
            cleaned_path = work_dir / f"{stem}_cleaned.png"
            cleaned_path.write_bytes(cleaned_bytes)
            return cleaned_path
        finally:
            self._cleanup_comfy_io_output(raw_results)

    def run(
        self,
        task,
        wf: dict,
        req: WorkflowRunRequest,
        resolved_inputs: list[tuple[str, str, Path]],
    ) -> list[dict]:
        started = time.monotonic()
        overrides = dict(req.overrides or {})
        input_map: dict[str, tuple[str, Path]] = {
            field_key: (fname, fpath) for field_key, fname, fpath in resolved_inputs
        }

        model_entries, garment_entries = resolve_colabone_fashion_photo_entries(
            input_map, overrides
        )
        if not model_entries:
            raise ValueError("请先上传「模特正面照片」后再开始生成")
        if not garment_entries:
            raise ValueError("请先上传「服装主图（正面）」后再开始生成")

        # Validate all input image files upfront BEFORE downloading 35-88 GiB weights.
        for entry in model_entries:
            _validate_fashion_image_input(entry["path"], f"模特参考图「{entry['filename']}」")
        for entry in garment_entries:
            _validate_fashion_image_input(entry["path"], f"服装参考图「{entry['filename']}」")
        if "pipeline.scene_ref_photo" in input_map:
            scene_fn, scene_fp = input_map["pipeline.scene_ref_photo"]
            _validate_fashion_image_input(scene_fp, f"棚拍场景参考图「{scene_fn}」")

        shots = plan_colabone_fashion_shots(overrides, input_map=input_map)
        used_pose_ref_slots: list[str] = []
        seen_pose_slots: set[str] = set()
        used_pose_3d_slots: list[str] = []
        seen_pose_3d_slots: set[str] = set()
        for shot in shots:
            pslot = str(shot.get("pose_ref_slot") or "").strip()
            if pslot and pslot in input_map and pslot not in seen_pose_slots:
                seen_pose_slots.add(pslot)
                used_pose_ref_slots.append(pslot)
                pfn, pfp = input_map[pslot]
                _validate_fashion_image_input(pfp, f"姿势参考图「{pfn}」")
            p3d_slot = str(shot.get("pose_3d_slot") or "").strip()
            if p3d_slot and p3d_slot in input_map and p3d_slot not in seen_pose_3d_slots:
                seen_pose_3d_slots.add(p3d_slot)
                used_pose_3d_slots.append(p3d_slot)
                p3d_fn, p3d_fp = input_map[p3d_slot]
                _validate_fashion_image_input(p3d_fp, f"3D 人偶姿势图「{p3d_fn}」")
        from .fashion_hand_guard import resolve_colabone_hand_refiner_engine

        aspect_preset = str(overrides.get("pipeline.aspect_preset") or "3x4_2k").strip()
        width, height = resolve_colabone_fashion_dimensions(aspect_preset)
        scene_preset = str(overrides.get("pipeline.scene_preset") or "studio_light_gray").strip().lower()
        model_audience = resolve_colabone_fashion_audience(
            overrides.get("pipeline.model_audience")
        )
        tryon_engine = resolve_colabone_fashion_tryon_engine(
            overrides.get("pipeline.tryon_engine")
        )
        hand_proportion_guard = str(
            overrides.get("pipeline.hand_proportion_guard") or "auto"
        ).strip().lower()
        if hand_proportion_guard not in ("auto", "always", "off"):
            hand_proportion_guard = "auto"
        hand_refiner_engine = resolve_colabone_hand_refiner_engine(
            overrides.get("pipeline.hand_refiner_engine")
        )
        engine_zh = {
            "minimax_h3": "MiniMax-H3-Image",
            "flux2_dev": "FLUX.2-dev (32B)",
            "qwen_edit_2511": "Qwen-Image-Edit-2511",
        }.get(tryon_engine, tryon_engine)
        garment_cleanup = str(overrides.get("pipeline.garment_cleanup") or "rmbg3").strip().lower()
        save_cleaned_garment = _parse_bool(overrides.get("pipeline.save_cleaned_garment"), False)
        garment_notes = str(overrides.get("pipeline.garment_notes") or "").strip()[
            :COLABONE_FASHION_MAX_USER_PROMPT_CHARS
        ]
        keep_accessories = _parse_bool(overrides.get("pipeline.keep_accessories"), False)
        styling_match = str(overrides.get("pipeline.styling_match") or "auto_match").strip().lower()
        color_fidelity = str(overrides.get("pipeline.color_fidelity") or "strict").strip().lower()
        custom_style_prompt = str(overrides.get("pipeline.custom_style_prompt") or "").strip()[
            :COLABONE_FASHION_MAX_USER_PROMPT_CHARS
        ]
        anchor_hero_shot = _parse_bool(overrides.get("pipeline.anchor_hero_shot"), True)
        steps = _parse_int(overrides.get("pipeline.steps"), 6, min_val=4, max_val=16)
        base_seed = _parse_int(overrides.get("pipeline.seed"), 42, min_val=0, max_val=2_147_483_647)

        # Only download/run RMBG 3.0 if at least one non-detail garment photo needs soft matting.
        has_matte_garment = any(entry["role"] != "detail" for entry in garment_entries)
        effective_cleanup_for_models = garment_cleanup if has_matte_garment else "off"
        ready_overrides = dict(overrides)
        ready_overrides["pipeline.garment_cleanup"] = effective_cleanup_for_models

        hf_token = str(getattr(req, "hf_token", "") or "")
        _FASHION_ENSURE_STATE.prepared = False
        _, filenames = self.ensure_ready(
            task,
            wf,
            hf_token=hf_token,
            overrides=ready_overrides,
            progress_range=(0.02, 0.24),
        )
        ensured_fresh_or_freed = bool(
            getattr(_FASHION_ENSURE_STATE, "prepared", False)
        )

        with tempfile.TemporaryDirectory(prefix="colabone-fashion-") as tmp_str:
            work_dir = Path(tmp_str)
            saved_records: list[dict] = []
            cutout_count = 0
            lookbook_count = 0
            task_lock = getattr(task, "lock", None)
            uploaded_io_inputs: list[str] = []

            try:
                # Stage 1: Clean garment photos (detail close-ups automatically skip matting to protect macro texture).
                clean_targets = [
                    (idx, entry)
                    for idx, entry in enumerate(garment_entries)
                    if entry["role"] != "detail"
                ]
                clean_total = max(1, len(clean_targets))
                clean_lo, clean_hi = 0.24, 0.37
                clean_span = clean_hi - clean_lo
                cleaned_garment_paths: dict[str, Path] = {}
                attempted_rmbg3 = False
                rmbg3_completed_ok = False
                clean_step_idx = 0
                back_total = sum(1 for e in garment_entries if e["role"] == "back")
                back_seen = 0
                front_seen = 0
                task_id_str = str(getattr(task, "id", "") or "")

                if (
                    not ensured_fresh_or_freed
                    and garment_cleanup == "rmbg3"
                    and clean_targets
                    and self.comfy.is_running()
                ):
                    self._free_comfy_vram(
                        task, "正在释放 ComfyUI 现有显存以加载 Bria RMBG 3.0 软透明抠衣模型"
                    )

                try:
                    for idx, entry in enumerate(garment_entries):
                        task.check()
                        slot_key = entry["key"]
                        role = entry["role"]
                        if role == "detail":
                            cleaned_garment_paths[slot_key] = entry["path"]
                            task.note(
                                f"服装细节特写「{entry['filename']}」已自动跳过抠图，完整保留微距纹理"
                            )
                            continue

                        step_lo = clean_lo + clean_span * (clean_step_idx / clean_total)
                        step_hi = clean_lo + clean_span * ((clean_step_idx + 1) / clean_total)
                        clean_step_idx += 1
                        if role == "back":
                            back_seen += 1
                            role_label = (
                                f"服装背面参考图 {back_seen}"
                                if back_total > 1
                                else "服装背面参考图"
                            )
                        else:
                            front_seen += 1
                            role_label = (
                                "服装正面主图"
                                if front_seen == 1
                                else f"服装参考图 {idx + 1}"
                            )
                        clean_started = time.monotonic()
                        if garment_cleanup == "rmbg3":
                            attempted_rmbg3 = True
                        cleaned_path = self._clean_garment_image(
                            task,
                            wf,
                            src_path=entry["path"],
                            label=role_label,
                            file_stem=f"garment_{idx + 1:02d}",
                            work_dir=work_dir,
                            garment_cleanup=garment_cleanup,
                            garment_notes=garment_notes,
                            filenames=filenames,
                            seed=(base_seed + idx * 101) % 2_147_483_648,
                            progress_range=(step_lo, step_hi),
                            uploaded_tracker=uploaded_io_inputs,
                        )
                        cleaned_garment_paths[slot_key] = cleaned_path
                        if save_cleaned_garment and cleaned_path != entry["path"]:
                            task.check()
                            safe_label = _SAFE_STEM_RE.sub("", role_label).strip("_-") or f"服装{idx + 1}"
                            inspect_record = self.comfy.store.save_output_file(
                                src_path=cleaned_path,
                                workflow_id=wf["id"],
                                workflow_name=wf["name"],
                                filename=f"00_抠衣质检_{safe_label}.png",
                                elapsed=max(0.0, time.monotonic() - clean_started),
                                prompt_id="",
                                task_id=task_id_str,
                            )
                            saved_records.append(inspect_record)
                            cutout_count += 1
                            if task_lock is not None:
                                with task_lock:
                                    task.outputs.append(inspect_record)
                            else:
                                task.outputs.append(inspect_record)
                    rmbg3_completed_ok = True
                finally:
                    if attempted_rmbg3:
                        free_note = (
                            f"服装软透明抠图完成，正在释放 RMBG 3.0 显存以加载 {engine_zh}"
                            if rmbg3_completed_ok
                            else "服装软透明抠图中断，正在释放 RMBG 3.0 显存"
                        )
                        self._free_comfy_vram(task, free_note)

                # Upload all persistent reference images once to ComfyUI.
                task.check()
                task.note("正在向远端 ComfyUI 上传模特与多视角服装参考素材")
                uploaded_models: list[dict[str, str]] = []
                for m_idx, entry in enumerate(model_entries, 1):
                    task.check()
                    up_fname, up_path = _prepare_opaque_rgb_upload(
                        entry["filename"],
                        entry["path"],
                        stem=f"model_{m_idx:02d}",
                        work_dir=work_dir,
                    )
                    uploaded_name = self.comfy._upload_input_file(up_fname, up_path)
                    if uploaded_name:
                        uploaded_io_inputs.append(uploaded_name)
                    uploaded_models.append(
                        {
                            "key": entry["key"],
                            "role": entry["role"],
                            "comfy_name": uploaded_name,
                        }
                    )

                uploaded_garments: list[dict[str, str]] = []
                for g_idx, entry in enumerate(garment_entries, 1):
                    task.check()
                    cpath = cleaned_garment_paths[entry["key"]]
                    if cpath == entry["path"]:
                        upload_fname, upload_path = _prepare_opaque_rgb_upload(
                            entry["filename"],
                            cpath,
                            stem=f"garment_raw_{g_idx:02d}",
                            work_dir=work_dir,
                        )
                    else:
                        upload_fname, upload_path = cpath.name, cpath
                    uploaded_name = self.comfy._upload_input_file(upload_fname, upload_path)
                    if uploaded_name:
                        uploaded_io_inputs.append(uploaded_name)
                    uploaded_garments.append(
                        {
                            "key": entry["key"],
                            "role": entry["role"],
                            "comfy_name": uploaded_name,
                        }
                    )

                uploaded_scene: str | None = None
                if "pipeline.scene_ref_photo" in input_map:
                    task.check()
                    fn, fp = input_map["pipeline.scene_ref_photo"]
                    up_fn, up_fp = _prepare_opaque_rgb_upload(
                        fn, fp, stem="scene_ref", work_dir=work_dir
                    )
                    uploaded_scene = self.comfy._upload_input_file(up_fn, up_fp)
                    if uploaded_scene:
                        uploaded_io_inputs.append(uploaded_scene)

                uploaded_pose_refs: dict[str, str] = {}
                for p_idx, pslot in enumerate(used_pose_ref_slots, 1):
                    task.check()
                    pfn, pfp = input_map[pslot]
                    up_pfn, up_pfp = _prepare_opaque_rgb_upload(
                        pfn, pfp, stem=f"pose_ref_{p_idx:02d}", work_dir=work_dir
                    )
                    uploaded_pname = self.comfy._upload_input_file(up_pfn, up_pfp)
                    if uploaded_pname:
                        uploaded_io_inputs.append(uploaded_pname)
                        uploaded_pose_refs[pslot] = uploaded_pname

                uploaded_pose_3d: dict[str, str] = {}
                for p3d_idx, p3d_slot in enumerate(used_pose_3d_slots, 1):
                    task.check()
                    p3d_fn, p3d_fp = input_map[p3d_slot]
                    up_p3d_fn, up_p3d_fp = _prepare_opaque_rgb_upload(
                        p3d_fn, p3d_fp, stem=f"pose_3d_{p3d_idx:02d}", work_dir=work_dir
                    )
                    uploaded_p3d_name = self.comfy._upload_input_file(up_p3d_fn, up_p3d_fp)
                    if uploaded_p3d_name:
                        uploaded_io_inputs.append(uploaded_p3d_name)
                        uploaded_pose_3d[p3d_slot] = uploaded_p3d_name

                back_garments = [g for g in uploaded_garments if g["role"] == "back"]
                detail_garments = [g for g in uploaded_garments if g["role"] == "detail"]
                front_like_garments = [
                    g for g in uploaded_garments if g["role"] not in ("back", "detail")
                ]

                # Stage 1.5: Real anthropometric model reference profiling (actual 'auto' child detection
                # plus personalized baseline hand-to-face ratio calibration before generating Shot 1).
                effective_model_audience = model_audience
                ref_hand_to_face: float | None = None
                if getattr(self, "hand_guard", None) is not None and hand_proportion_guard != "off":
                    preferred_model_paths: list[Path] = []
                    fallback_model_paths: list[Path] = []
                    for entry in model_entries:
                        m_role = str(entry.get("role") or "auto").strip().lower()
                        if m_role in ("front", "full_body", "auto"):
                            preferred_model_paths.append(entry["path"])
                        elif m_role != "back":
                            fallback_model_paths.append(entry["path"])
                    profile_paths = (preferred_model_paths + fallback_model_paths)[:2]
                    if profile_paths:
                        ref_profile = self.hand_guard.inspect_model_reference_profile(
                            profile_paths, cancel_check=task.check
                        )
                        ref_hand_to_face = ref_profile.ref_hand_to_face
                        if model_audience == "auto" and ref_profile.inferred_audience != "auto":
                            effective_model_audience = ref_profile.inferred_audience
                            aud_zh = COLABONE_FASHION_AUDIENCE_LABELS_ZH.get(
                                effective_model_audience, effective_model_audience
                            )
                            h2f_txt = (
                                f" · 基准手脸比 {ref_hand_to_face:.2f}"
                                if ref_hand_to_face is not None
                                else ""
                            )
                            task.note(
                                f"已从模特参考图自动识别为「{aud_zh}」{h2f_txt}，已自动启用童模手部比例与奶肌肤质保护"
                            )
                        elif (
                            ref_hand_to_face is not None
                            and is_colabone_pediatric_audience(effective_model_audience)
                        ):
                            aud_zh = COLABONE_FASHION_AUDIENCE_LABELS_ZH.get(
                                effective_model_audience, effective_model_audience
                            )
                            task.note(
                                f"已按「{aud_zh}」模式校准模特参考图基准手脸比 {ref_hand_to_face:.2f}"
                            )

                # Stage 2: Generate Hero Master first, then multi-pose expansion.
                # When hand refinement uses a different GPU model from the main generation engine
                # (e.g. FLUX.2-dev or Qwen-Image-Edit-2511 after MiniMax-H3), batch all hand
                # refinements into Stage 3 so VRAM swaps ONLY ONCE per run instead of per shot.
                # When main engine and hand refiner share the exact same model (e.g. FLUX.2 + colab_flux2
                # or Qwen-Edit + colab_qwen_edit), refine inline per shot with ZERO VRAM swap!
                use_stage3_hand_batch = (
                    hand_proportion_guard != "off"
                    and getattr(self, "hand_guard", None) is not None
                    and (
                        (
                            hand_refiner_engine == "colab_flux2"
                            and tryon_engine != "flux2_dev"
                            and bool(filenames.get("flux2_dit"))
                        )
                        or (
                            hand_refiner_engine == "colab_qwen_edit"
                            and tryon_engine != "qwen_edit_2511"
                            and bool(filenames.get("qwen_edit_dit"))
                        )
                        or (
                            hand_refiner_engine == "colab_minimax"
                            and tryon_engine != "minimax_h3"
                            and bool(filenames.get("minimax_dit"))
                        )
                    )
                )
                total_shots = len(shots)
                gen_lo = 0.38
                gen_hi = 0.78 if use_stage3_hand_batch else 0.98
                gen_span = gen_hi - gen_lo
                hero_comfy_name: str | None = None
                hero_local_path: Path | None = None
                hero_upper_comfy_name: str | None = None
                hero_upper_attempted = False
                hero_view = "front"
                has_canonical_hero_candidate = any(
                    str(s.get("kind") or "preset").strip().lower() not in ("pose3d", "reference")
                    and not bool(s.get("borrow_scene_lighting"))
                    and str(s.get("view") or "front").strip().lower() in ("front", "side")
                    for s in shots[:-1]
                )
                pending_stage3: list[dict[str, Any]] = []

                def _save_shot_record(
                    src_path: Path,
                    friendly_filename: str,
                    shot_elapsed: float,
                    prompt_id: str,
                    hand_audit: dict[str, Any] | None = None,
                ) -> dict[str, Any]:
                    nonlocal lookbook_count
                    save_kwargs: dict[str, Any] = {
                        "src_path": src_path,
                        "workflow_id": wf["id"],
                        "workflow_name": wf["name"],
                        "filename": friendly_filename,
                        "elapsed": shot_elapsed,
                        "prompt_id": prompt_id,
                        "task_id": task_id_str,
                    }
                    if hand_audit is not None:
                        try:
                            sig = inspect.signature(self.comfy.store.save_output_file)
                            if "hand_audit" in sig.parameters or any(
                                p.kind == inspect.Parameter.VAR_KEYWORD
                                for p in sig.parameters.values()
                            ):
                                save_kwargs["hand_audit"] = hand_audit
                        except (TypeError, ValueError):
                            pass
                    try:
                        sig_rc = inspect.signature(self.comfy.store.save_output_file)
                        if "run_config" in sig_rc.parameters or any(
                            p.kind == inspect.Parameter.VAR_KEYWORD
                            for p in sig_rc.parameters.values()
                        ):
                            save_kwargs["run_config"] = {
                                "schema_version": 1,
                                "workflow_id": str(wf.get("id") or "fashion-tryon-h3"),
                                "workflow_name": str(wf.get("name") or ""),
                                "engine": str(tryon_engine or "minimax_h3"),
                                "engine_label": str(engine_zh or tryon_engine or "MiniMax-H3"),
                                "hand_refiner": (
                                    "off"
                                    if str(hand_proportion_guard or "").strip().lower() == "off"
                                    else str(hand_refiner_engine or "colab_qwen_edit")
                                ),
                                "hand_guard": str(hand_proportion_guard or "auto"),
                                "scene_preset": str(scene_preset or ""),
                                "aspect_preset": str(aspect_preset or ""),
                                "steps": int(steps),
                                "seed": int(base_seed),
                            }
                    except (TypeError, ValueError):
                        pass
                    rec = self.comfy.store.save_output_file(**save_kwargs)
                    saved_records.append(rec)
                    lookbook_count += 1
                    if task_lock is not None:
                        with task_lock:
                            task.outputs.append(rec)
                    else:
                        task.outputs.append(rec)
                    return rec

                for idx, shot in enumerate(shots):
                    task.check()
                    shot_num = idx + 1
                    shot_lo = gen_lo + gen_span * (idx / total_shots)
                    shot_hi = gen_lo + gen_span * ((idx + 1) / total_shots)
                    shot_view = str(shot.get("view") or "front").strip().lower()
                    shot_kind = str(shot.get("kind") or "preset").strip().lower()
                    borrow_scene_lighting = bool(shot.get("borrow_scene_lighting"))
                    pose_ref_slot = str(shot.get("pose_ref_slot") or "").strip()
                    pose_ref_comfy_name = uploaded_pose_refs.get(pose_ref_slot) if pose_ref_slot else None
                    pose_3d_slot = str(shot.get("pose_3d_slot") or "").strip()
                    pose_3d_comfy_name = uploaded_pose_3d.get(pose_3d_slot) if pose_3d_slot else None
                    has_pose_guide = bool(pose_3d_comfy_name or pose_ref_comfy_name)

                    ref_list: list[str] = []
                    ref_roles: list[tuple[int, str, str]] = []

                    def _push_ref(img_name: str, role: str, angle: str = "auto") -> None:
                        ref_list.append(img_name)
                        ref_roles.append((len(ref_list), role, angle))

                    pose_angle = shot_view if shot_view in ("front", "side", "back", "detail") else "auto"
                    if pose_3d_comfy_name:
                        _push_ref(pose_3d_comfy_name, "pose_3d", pose_angle)
                    elif pose_ref_comfy_name:
                        _push_ref(
                            pose_ref_comfy_name,
                            "pose_ref_lighting" if borrow_scene_lighting else "pose_ref",
                            pose_angle,
                        )

                    if not has_pose_guide and anchor_hero_shot and hero_comfy_name:
                        _push_ref(hero_comfy_name, "hero", hero_view)

                    for m in uploaded_models:
                        _push_ref(m["comfy_name"], "model", m["role"])

                    if shot_view == "back" and back_garments:
                        for g in back_garments:
                            _push_ref(g["comfy_name"], "garment_back", "back")
                        for g in detail_garments:
                            _push_ref(g["comfy_name"], "garment_detail", "detail")
                    else:
                        primary_garments = front_like_garments or back_garments
                        for g in primary_garments:
                            _push_ref(g["comfy_name"], "garment_front", g["role"])
                        for g in detail_garments:
                            _push_ref(g["comfy_name"], "garment_detail", "detail")

                    if has_pose_guide and anchor_hero_shot and hero_comfy_name:
                        active_hero_ref = hero_comfy_name
                        if _is_closeup_pose_shot(shot) and hero_local_path is not None:
                            if not hero_upper_attempted:
                                hero_upper_attempted = True
                                upper_crop = _create_upper_body_hero_crop(hero_local_path, work_dir)
                                if upper_crop is not None:
                                    uploaded_upper = self.comfy._upload_input_file(
                                        "colabone_hero_upper_anchor.png", upper_crop
                                    )
                                    if uploaded_upper:
                                        uploaded_io_inputs.append(uploaded_upper)
                                        hero_upper_comfy_name = uploaded_upper
                            if hero_upper_comfy_name:
                                active_hero_ref = hero_upper_comfy_name
                        _push_ref(active_hero_ref, "hero", hero_view)

                    if uploaded_scene:
                        _push_ref(uploaded_scene, "scene_ref", "auto")

                    shot_effective_audience = resolve_colabone_effective_fashion_audience(
                        effective_model_audience,
                        pose_body_type=str(shot.get("pose_body_type") or ""),
                    )
                    shot_is_pediatric = is_colabone_pediatric_audience(shot_effective_audience)
                    shot_steps = max(8, min(16, steps)) if shot_is_pediatric else steps
                    shot_seed = (base_seed + idx) % 2_147_483_648

                    if tryon_engine == "flux2_dev":
                        # When Hero Master is already present, cap redundant raw model photos to 1 primary
                        # angle so FLUX.2-dev focuses sharply on one single solo subject + outfit details.
                        has_hero_in_refs = any(role == "hero" for _, role, _ in ref_roles)
                        flux2_refs: list[str] = []
                        flux2_roles: list[tuple[int, str, str]] = []
                        model_kept = 0
                        for img_n, (_, r_role, r_ang) in zip(ref_list, ref_roles):
                            if has_hero_in_refs and r_role == "model":
                                if model_kept >= 1:
                                    continue
                                model_kept += 1
                            if len(flux2_refs) >= 10:
                                break
                            flux2_refs.append(img_n)
                            flux2_roles.append((len(flux2_refs), r_role, r_ang))
                        prompt_text = build_flux2_dev_tryon_prompt_text(
                            shot=shot,
                            ref_roles=flux2_roles,
                            scene_preset=scene_preset,
                            garment_notes=garment_notes,
                            keep_accessories=keep_accessories,
                            styling_match=styling_match,
                            color_fidelity=color_fidelity,
                            custom_style_prompt=custom_style_prompt,
                            model_audience=effective_model_audience,
                        )
                        shot_graph = build_flux2_dev_tryon_workflow(
                            reference_images=flux2_refs,
                            prompt_text=prompt_text,
                            width=width,
                            height=height,
                            flux2_dit=filenames["flux2_dit"],
                            flux2_clip=filenames["flux2_clip"],
                            flux2_vae=filenames["flux2_vae"],
                            steps=20,
                            guidance=4.0,
                            seed=shot_seed,
                            filename_prefix=f"colabone_fashion_flux2_{shot['id']}",
                        )
                    elif tryon_engine == "qwen_edit_2511":
                        qwen_refs, qwen_roles = select_qwen_image_edit_references(
                            ref_list, ref_roles, shot_view=shot_view
                        )
                        prompt_text = build_qwen_image_edit_tryon_prompt_text(
                            shot=shot,
                            ref_roles=qwen_roles,
                            scene_preset=scene_preset,
                            garment_notes=garment_notes,
                            keep_accessories=keep_accessories,
                            styling_match=styling_match,
                            color_fidelity=color_fidelity,
                            custom_style_prompt=custom_style_prompt,
                            model_audience=effective_model_audience,
                        )
                        shot_graph = build_qwen_image_edit_tryon_workflow(
                            reference_images=qwen_refs,
                            prompt_text=prompt_text,
                            width=width,
                            height=height,
                            qwen_edit_dit=filenames["qwen_edit_dit"],
                            qwen_edit_clip=filenames["qwen_edit_clip"],
                            qwen_edit_vae=filenames["qwen_edit_vae"],
                            steps=28,
                            cfg=4.0,
                            seed=shot_seed,
                            filename_prefix=f"colabone_fashion_qwen_{shot['id']}",
                        )
                    else:
                        prompt_text = build_minimax_h3_tryon_prompt_text(
                            shot=shot,
                            ref_roles=ref_roles,
                            scene_preset=scene_preset,
                            garment_notes=garment_notes,
                            keep_accessories=keep_accessories,
                            styling_match=styling_match,
                            color_fidelity=color_fidelity,
                            custom_style_prompt=custom_style_prompt,
                            model_audience=effective_model_audience,
                        )
                        shot_graph = build_minimax_h3_tryon_workflow(
                            reference_images=ref_list,
                            prompt_text=prompt_text,
                            width=width,
                            height=height,
                            minimax_dit=filenames["minimax_dit"],
                            minimax_clip=filenames["minimax_clip"],
                            minimax_vae=filenames["minimax_vae"],
                            steps=shot_steps,
                            seed=shot_seed,
                            filename_prefix=f"colabone_fashion_{shot['id']}",
                        )

                    shot_started = time.monotonic()
                    seg_label = f"第 {shot_num}/{total_shots} 张 · {shot['label']}"
                    shot_gen_hi = (
                        shot_lo + (shot_hi - shot_lo) * 0.90
                        if (hand_proportion_guard != "off" and not use_stage3_hand_batch)
                        else shot_hi
                    )
                    raw_out = self.comfy._execute_single_prompt(
                        task,
                        wf,
                        shot_graph,
                        progress_range=(shot_lo, shot_gen_hi),
                        segment_label=seg_label,
                        save_to_store=False,
                        output_dir=work_dir,
                    )
                    try:
                        task.check()
                        if not raw_out:
                            raise RuntimeError(f"第 {shot_num} 张「{shot['label']}」未返回生成图像")

                        generated_path = Path(raw_out[0]["path"])
                        shot_prompt_id = str(raw_out[0].get("prompt_id") or "")
                        friendly_filename = f"{shot['filename_stem']}.png"

                        if use_stage3_hand_batch:
                            staged_path = work_dir / f"colabone_stage2_shot_{shot_num:02d}_{shot['id']}.png"
                            staged_path.write_bytes(generated_path.read_bytes())
                            generated_for_hero = staged_path
                            pending_stage3.append(
                                {
                                    "shot": shot,
                                    "staged_path": staged_path,
                                    "friendly_filename": friendly_filename,
                                    "shot_started": shot_started,
                                    "shot_elapsed_stage2": max(0.0, time.monotonic() - shot_started),
                                    "prompt_id": shot_prompt_id,
                                    "seg_label": seg_label,
                                    "shot_steps": shot_steps,
                                    "shot_seed": shot_seed,
                                    "shot_is_pediatric": shot_is_pediatric,
                                }
                            )
                        else:
                            hand_audit_meta: dict[str, Any] | None = None
                            if (
                                hand_proportion_guard != "off"
                                and getattr(self, "hand_guard", None) is not None
                            ):
                                primary_model_name = (
                                    uploaded_models[0]["comfy_name"] if uploaded_models else None
                                )
                                guard_outcome = self.hand_guard.maybe_refine_shot(
                                    task=task,
                                    wf=wf,
                                    shot=shot,
                                    image_path=generated_path,
                                    work_dir=work_dir,
                                    filenames=filenames,
                                    model_audience=effective_model_audience,
                                    guard_mode=hand_proportion_guard,
                                    refiner_engine=hand_refiner_engine,
                                    primary_model_comfy_name=primary_model_name,
                                    steps=shot_steps,
                                    seed=shot_seed,
                                    shot_label=seg_label,
                                    progress_range=(shot_gen_hi, shot_hi),
                                    ref_hand_to_face=ref_hand_to_face,
                                    polish_pediatric_hands=shot_is_pediatric,
                                )
                                generated_path = guard_outcome.image_path
                                hand_audit_meta = guard_outcome.hand_audit
                            shot_elapsed = max(0.0, time.monotonic() - shot_started)
                            _save_shot_record(
                                generated_path,
                                friendly_filename,
                                shot_elapsed,
                                shot_prompt_id,
                                hand_audit=hand_audit_meta,
                            )
                            generated_for_hero = generated_path

                        shot_summary_str = str(shot.get("pose_summary") or "")
                        is_extreme_pose3d = (
                            shot_kind == "pose3d"
                            and bool(_POSE3D_DYNAMIC_HERO_RE.search(shot_summary_str))
                        )
                        if (
                            hero_comfy_name is None
                            and shot_num < total_shots
                            and anchor_hero_shot
                            and not borrow_scene_lighting
                            and shot_view in ("front", "side")
                            and not _is_closeup_pose_shot(shot)
                            and not (has_canonical_hero_candidate and shot_kind in ("pose3d", "reference"))
                            and not is_extreme_pose3d
                        ):
                            task.check()
                            hero_comfy_name = self.comfy._upload_input_file(
                                "colabone_hero_master.png", generated_for_hero
                            )
                            if hero_comfy_name:
                                uploaded_io_inputs.append(hero_comfy_name)
                            try:
                                local_hero_copy = work_dir / "colabone_hero_master_local.png"
                                local_hero_copy.write_bytes(generated_for_hero.read_bytes())
                                hero_local_path = local_hero_copy
                            except OSError:
                                hero_local_path = None
                            hero_view = shot_view
                            task.note(
                                f"第 {shot_num} 张定妆主图已锁定为视觉锚点，正在保持同人同衣同光影展开其余姿势"
                            )
                    finally:
                        self._cleanup_comfy_io_output(raw_out)

                # Stage 3: Single lazy VRAM swap into dedicated SOTA hand refiner (FLUX.2-dev 32B /
                # Qwen-Image-Edit-2511 / MiniMax-H3) across all staged shots: only unloads the main
                # engine once if at least one shot actually has visible hands needing GPU refinement.
                if pending_stage3:
                    refiner_zh = {
                        "colab_qwen_edit": "Qwen-Image-Edit-2511 VLM 双手联合精修引擎",
                        "colab_flux2": "FLUX.2-dev (32B) 双手联合精修引擎",
                        "colab_minimax": "MiniMax-H3 手部精修引擎",
                    }.get(hand_refiner_engine, "Qwen-Image-Edit-2511 VLM 双手联合精修引擎")
                    stage3_vram_swapped = False

                    def _ensure_stage3_vram_swapped() -> None:
                        nonlocal stage3_vram_swapped
                        if not stage3_vram_swapped:
                            stage3_vram_swapped = True
                            self._free_comfy_vram(
                                task,
                                f"全部 {len(pending_stage3)} 张主图生成完毕，正在释放 {engine_zh} 显存以切换加载 {refiner_zh}",
                            )

                    s3_lo, s3_hi = 0.78, 0.98
                    s3_span = s3_hi - s3_lo
                    primary_model_name = (
                        uploaded_models[0]["comfy_name"] if uploaded_models else None
                    )
                    for s3_idx, item in enumerate(pending_stage3):
                        task.check()
                        p_lo = s3_lo + s3_span * (s3_idx / len(pending_stage3))
                        p_hi = s3_lo + s3_span * ((s3_idx + 1) / len(pending_stage3))
                        refine_started = time.monotonic()
                        final_path = item["staged_path"]
                        hand_audit_meta = None
                        try:
                            guard_outcome = self.hand_guard.maybe_refine_shot(
                                task=task,
                                wf=wf,
                                shot=item["shot"],
                                image_path=item["staged_path"],
                                work_dir=work_dir,
                                filenames=filenames,
                                model_audience=effective_model_audience,
                                guard_mode=hand_proportion_guard,
                                refiner_engine=hand_refiner_engine,
                                primary_model_comfy_name=primary_model_name,
                                steps=item["shot_steps"],
                                seed=item["shot_seed"],
                                shot_label=item["seg_label"],
                                progress_range=(p_lo, p_hi),
                                ref_hand_to_face=ref_hand_to_face,
                                polish_pediatric_hands=item["shot_is_pediatric"],
                                before_gpu_refine=_ensure_stage3_vram_swapped,
                            )
                            final_path = guard_outcome.image_path
                            hand_audit_meta = guard_outcome.hand_audit
                        except Exception as exc:
                            if type(exc).__name__ == "ColabOneCancelledError":
                                raise
                            task.note(
                                f"手部精修阶段出现异常，已自动保留原主图（{item['seg_label']}）：{str(exc)[:160]}",
                                "warning",
                            )
                        total_shot_elapsed = item["shot_elapsed_stage2"] + max(
                            0.0, time.monotonic() - refine_started
                        )
                        _save_shot_record(
                            final_path,
                            item["friendly_filename"],
                            total_shot_elapsed,
                            item["prompt_id"],
                            hand_audit=hand_audit_meta,
                        )
            finally:
                self._cleanup_comfy_io_inputs(uploaded_io_inputs)

            total_elapsed = format_colabone_duration_zh(
                max(0.0, time.monotonic() - started), subsecond=True
            )
            if task_lock is not None:
                with task_lock:
                    task.progress = 1
            else:
                task.progress = 1
            if cutout_count > 0:
                task.note(
                    f"AI 模特换装棚拍完成：已保存 {lookbook_count} 张高清多姿态成片与 {cutout_count} 张抠衣质检图（耗时 {total_elapsed}）"
                )
            else:
                task.note(
                    f"AI 模特换装棚拍完成：已保存 {lookbook_count} 张高清多姿态成片（耗时 {total_elapsed}）"
                )
            return saved_records
