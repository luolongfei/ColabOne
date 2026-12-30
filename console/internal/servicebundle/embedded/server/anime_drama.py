"""Remote end-to-end 2D Anime & Manga Drama (漫剧) orchestration engine for ComfyUI v0.47.0+.

Runs exclusively on the remote Colab GPU runtime with strict serial full-VRAM
stage handoff and Hybrid VRAM + Host RAM Offloading:

- Cast & Keyframe Stage: reuses pinned Qwen-Image-2.1 (16 refs), MiniMax-H3-Image
  (16 refs), Qwen-Image-Edit 2511 (surgical single-shot expression/pose edits),
  and Bria RMBG 3.0 (2.5D foreground/background parallax separation).
- Audio-First Stage: reuses ColabOne's 8-engine isolated remote TTS runner
  (with 12 bilingual CN/JP anime character voice presets + zero-shot cloning)
  to synthesize exact per-shot dialogue WAVs and millisecond subtitle timings
  before rendering talking shots.
- Shot-Routed Video Stage:
  * Action / FLF2V: Index-AniSora V3.2 FP8 Scaled (Kijai) / Wan2.2 I2V & FLF2V
  * Single-Speaker Dialogue: Wan2.2-S2V 14B (BF16/FP8) / InfiniteTalk-Single
  * Dual-Speaker Dialogue: InfiniteTalk-Multi (two audio tracks + spatial masks)
  * Optional Lazy-Loaded Fast Native A/V: LTX-2.3 22B (IA2V + IC-LoRA)
  * 2.5D Light-Motion Parallax: Bria RMBG 3.0 soft matting + FFmpeg parallax
- 2D Super-Resolution & Deflicker: native 2x-AnimeSharpV4 (line-preserving),
  optional FlashVSR+, and native ComfyUI optical-flow VideoDeflicker.
- Foley SFX & Scene BGM Stage: isolated HunyuanVideo-Foley (48 kHz) / MMAudio V2
  (44.1 kHz) workers + procedural royalty-free anime SFX cues + ComfyUI native
  ACE-Step v1.5 scene-continuous instrumental BGM.
- Mastering Stage: FFmpeg 4-track sidechain-ducking mixer (-14 LUFS / 48 kHz),
  bilingual CN/JP ASS anime subtitle burn-in (16:9 & 9:16 safe areas), and
  optional separated shot + WAV stems export.

All model resolvers, graph builders, cache hashers, ASS subtitle generators,
and FFmpeg filter builders are pure-Python and 100% offline unit-testable.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

from common.comfyui import (
    ColabOneAnimeEpisodeSpec,
    WorkflowRunRequest,
    format_colabone_duration_zh,
    validate_colabone_hf_token,
)
from common.files import atomic_json, colabone_sanitized_subprocess_env
from server.anime_sfx_engines import (
    ColabOneAnimeSfxRunner,
    normalize_anime_sfx_tags,
    resolve_colabone_sfx_engine,
    synthesize_colabone_anime_sfx_tag,
)
from server.digital_human import (
    _build_h264_encode_args,
    _probe_ffmpeg_nvenc_h264,
    _resolve_ffmpeg_cfr_args,
)
from server.fashion_model_gen import (
    build_flux2_dev_model_workflow,
    build_qwen_image_21_model_workflow,
    resolve_colabone_model_gen_models,
)
from server.fashion_tryon import (
    COLABONE_FASHION_MODEL_FILES,
    _prepare_opaque_rgb_upload,
    _validate_fashion_image_input,
    build_minimax_h3_tryon_workflow,
    build_qwen_image_edit_tryon_workflow,
    build_rmbg3_garment_matte_prompt,
)
from server.short_drama_subtitles import (
    build_colabone_ass_burn_vf,
    colabone_ensure_builtin_font,
)

# ---------------------------------------------------------------------------
# 1. Verified HF revisions, byte sizes, and SHA-256 registry (ComfyUI v0.47.0)
# ---------------------------------------------------------------------------

COLABONE_WAN22_REPO = "Comfy-Org/Wan_2.2_ComfyUI_Repackaged"
COLABONE_WAN22_REV = "5df3a4a3ed0628002308022198249dbbbd045d09"

COLABONE_KIJAI_WAN_FP8_REPO = "Kijai/WanVideo_comfy_fp8_scaled"
COLABONE_KIJAI_WAN_FP8_REV = "033a4e487f60220b3d6e469599a6aebc46e13cee"

COLABONE_LTX23_KIJAI_REPO = "Kijai/LTX2.3_comfy"
COLABONE_LTX23_KIJAI_REV = "6d980fde0d330f2fed6ff8dfdfddb06d88a004e5"

COLABONE_LTX2_COMFY_REPO = "Comfy-Org/ltx-2"
COLABONE_LTX2_COMFY_REV = "ccde4ba417d7900669fd56dd292a883cee11ff37"

COLABONE_LTX23_COMFY_REPO = "Comfy-Org/ltx-2.3"
COLABONE_LTX23_COMFY_REV = "f20f3a54378001e5e6d642acc84719cc78addf4b"

COLABONE_ACESTEP15_REPO = "Comfy-Org/ACE-Step-1.5"
COLABONE_ACESTEP15_REV = "371bb1680f8c88d8c1083f6ffb6330d3d55bff76"

COLABONE_ANIMESHARP_V4_REPO = "Kim2091/2x-AnimeSharpV4"
COLABONE_ANIMESHARP_V4_REV = "1a9339b5c308ab3990f6233be2c1169a75772878"

COLABONE_ANIME_MODEL_FILES: dict[str, dict[str, Any]] = {
    # Index-AniSora V3.2 (Apache-2.0, Wan2.2 A14B MoE 2D Anime Specialty, FP8 Scaled)
    "anisora_v32_high_fp8": {
        "repo": COLABONE_KIJAI_WAN_FP8_REPO,
        "revision": COLABONE_KIJAI_WAN_FP8_REV,
        "path": "I2V/AniSora/Wan2_2-I2V_AniSoraV3_2_HIGH_14B_fp8_e4m3fn_scaled_KJ.safetensors",
        "target_dir": "diffusion_models",
        "size": 15002999874,
        "sha256": "f7c0904ea138964f47c8cea732a8bae3e4268d6b6775572f6cbdd1316fe6f2eb",
        "engine_group": "anisora_v32",
    },
    "anisora_v32_low_fp8": {
        "repo": COLABONE_KIJAI_WAN_FP8_REPO,
        "revision": COLABONE_KIJAI_WAN_FP8_REV,
        "path": "I2V/AniSora/Wan2_2-I2V_AniSoraV3_2_LOW_14B_fp8_e4m3fn_scaled_KJ.safetensors",
        "target_dir": "diffusion_models",
        "size": 15002999866,
        "sha256": "6dceea0a08b2fab35824c89891eed6f3393796ef0d3b6ba46a3ebae33998a933",
        "engine_group": "anisora_v32",
    },
    # Wan2.2 I2V / FLF2V 14B (Apache-2.0)
    "wan22_i2v_high_fp8": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors",
        "target_dir": "diffusion_models",
        "size": 14294742832,
        "sha256": "6122e79d55e0f235698d11d657f3b196c5273c830da00b2b013c5a048d5e6a42",
        "engine_group": "wan22_i2v",
    },
    "wan22_i2v_low_fp8": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors",
        "target_dir": "diffusion_models",
        "size": 14294742832,
        "sha256": "5471a457b6ac404202a5fbe6c11595a3d5641fc766b00f38763f72303fffc21e",
        "engine_group": "wan22_i2v",
    },
    "wan22_i2v_high_fp16": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/diffusion_models/wan2.2_i2v_high_noise_14B_fp16.safetensors",
        "target_dir": "diffusion_models",
        "size": 28577914792,
        "sha256": "c21c21efa368d529a982a7d89dd11d86608b5937cae9a125d0ffe5491918a100",
        "engine_group": "wan22_i2v",
    },
    "wan22_i2v_low_fp16": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/diffusion_models/wan2.2_i2v_low_noise_14B_fp16.safetensors",
        "target_dir": "diffusion_models",
        "size": 28577914792,
        "sha256": "edb89340c8a6fbf1a70e76a839ae01eaf7d289f05ea1ebd6b1a3fc6f533826e9",
        "engine_group": "wan22_i2v",
    },
    "wan22_lightx2v_high_lora": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors",
        "target_dir": "loras",
        "size": 1226977424,
        "sha256": "d176c808d6fc461999b68e321efcb7501b20b8c3797523ed0df14f7d1deff11e",
        "engine_group": "wan22_shared",
    },
    "wan22_lightx2v_low_lora": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors",
        "target_dir": "loras",
        "size": 1226977424,
        "sha256": "024f21de095bc8fad9809ded3e9e49a2e170dcf27075da8145ba7d60d8aab7f9",
        "engine_group": "wan22_shared",
    },
    # Wan2.2-S2V 14B (Apache-2.0, cinematic audio-driven single-speaker acting)
    "wan22_s2v_bf16": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/diffusion_models/wan2.2_s2v_14B_bf16.safetensors",
        "target_dir": "diffusion_models",
        "size": 32591643778,
        "sha256": "a61c103c1e0118123a222af1b8bbd0bc5d6b6bda70e6b182c653c4a16908692e",
        "engine_group": "wan22_s2v",
    },
    "wan22_s2v_fp8": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/diffusion_models/wan2.2_s2v_14B_fp8_scaled.safetensors",
        "target_dir": "diffusion_models",
        "size": 16394832474,
        "sha256": "140e75af5534ac3d91e710d9df756f7032addd64b341ba2c1c70e3e6da9aa216",
        "engine_group": "wan22_s2v",
    },
    "wan22_wav2vec2": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/audio_encoders/wav2vec2_large_english_fp16.safetensors",
        "target_dir": "audio_encoders",
        "size": 630997322,
        "sha256": "f0017a43ea57ef6b3d4866be607844bbd8cada6d30966f7d70044ed0d63d3f9e",
        "engine_group": "wan22_s2v",
    },
    # Shared Wan2.2 / AniSora V3.2 Encoders & 16ch VAE
    "wan22_umt5_fp8": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        "target_dir": "text_encoders",
        "size": 6735906897,
        "sha256": "c3355d30191f1f066b26d93fba017ae9809dce6c627dda5f6a66eaa651204f68",
        "engine_group": "wan22_shared",
    },
    "wan22_umt5_fp16": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/text_encoders/umt5_xxl_fp16.safetensors",
        "target_dir": "text_encoders",
        "size": 11366399385,
        "sha256": "7b8850f1961e1cf8a77cca4c964a358d303f490833c6c087d0cff4b2f99db2af",
        "engine_group": "wan22_shared",
    },
    "wan21_vae": {
        "repo": COLABONE_WAN22_REPO,
        "revision": COLABONE_WAN22_REV,
        "path": "split_files/vae/wan_2.1_vae.safetensors",
        "target_dir": "vae",
        "size": 253815318,
        "sha256": "2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b",
        "engine_group": "wan22_shared",
    },
    # InfiniteTalk-Multi (two-speaker talking dialogue, shares Wan2.1 I2V + WanVideoWrapper)
    "infinitetalk_multi_fp8": {
        "repo": COLABONE_KIJAI_WAN_FP8_REPO,
        "revision": COLABONE_KIJAI_WAN_FP8_REV,
        "path": "InfiniteTalk/Wan2_1-InfiniteTalk-Multi_fp8_e4m3fn_scaled_KJ.safetensors",
        "target_dir": "diffusion_models",
        "size": 2712729090,
        "sha256": "4ded4f02f2bf312e7a68f2d75cd0c680a177aef6917c9960a1eddc34f70de26d",
        "engine_group": "infinitetalk_multi",
    },
    # Exact shared Wan2.1 I2V + LightX2V + Wav2Vec2 + UMT5 + VAE artifacts (deduplicated with digital-human-infinitetalk)
    "wan21_i2v_14b_fp8": {
        "repo": COLABONE_KIJAI_WAN_FP8_REPO,
        "revision": COLABONE_KIJAI_WAN_FP8_REV,
        "path": "I2V/Wan2_1-I2V-14B-480p_fp8_e4m3fn_scaled_KJ.safetensors",
        "target_dir": "diffusion_models",
        "size": 16643349018,
        "sha256": "2ff922282cd84589702e6e8c26e083d1160bfc2b217dd44e1ae2688441dc495d",
        "engine_group": "infinitetalk_multi",
    },
    "wav2vec2_cn_fp16": {
        "repo": "Kijai/wav2vec2_safetensors",
        "revision": "87847d3bc53702afda44078249e7c33e867827c4",
        "path": "wav2vec2-chinese-base_fp16.safetensors",
        "target_dir": "wav2vec2",
        "size": 190115368,
        "sha256": "000813e441020f18cff844c969d2d5d4adc2a5ce46b2db1f23950b05d88805b4",
        "engine_group": "infinitetalk_multi",
    },
    "wan21_umt5_fp8": {
        "repo": "Kijai/WanVideo_comfy",
        "revision": "8260d429d19fd7a72304cad059160b95d843913f",
        "path": "umt5-xxl-enc-fp8_e4m3fn.safetensors",
        "target_dir": "text_encoders",
        "size": 6731333792,
        "sha256": "3fe5173588270c22505d4f9158bb1644b78331b8614206a97e92760b960c9ffa",
        "engine_group": "infinitetalk_multi",
    },
    "wan21_lightx2v_lora": {
        "repo": "Kijai/WanVideo_comfy",
        "revision": "8260d429d19fd7a72304cad059160b95d843913f",
        "path": "Lightx2v/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors",
        "target_dir": "loras",
        "size": 738005744,
        "sha256": "85c4a61c30e0497aa44b91d93a893b624708461a56fe5485183b28fa07e2dfb3",
        "engine_group": "infinitetalk_multi",
    },
    "wan21_vae_bf16": {
        "repo": "Kijai/WanVideo_comfy",
        "revision": "8260d429d19fd7a72304cad059160b95d843913f",
        "path": "Wan2_1_VAE_bf16.safetensors",
        "target_dir": "vae",
        "size": 253806278,
        "sha256": "1ab9a32cc2c740f6e39d80d367ce5dcc28db8c71b79b28670546b8973e9d75f9",
        "engine_group": "infinitetalk_multi",
    },
    "wan21_clip_vision_h": {
        "repo": "Comfy-Org/Wan_2.1_ComfyUI_repackaged",
        "revision": "d6258323e18f14c60d37899da97ca555f3118259",
        "path": "split_files/clip_vision/clip_vision_h.safetensors",
        "target_dir": "clip_vision",
        "size": 1264219396,
        "sha256": "64a7ef761bfccbadbaa3da77366aac4185a6c58fa5de5f589b42a65bcc21f161",
        "engine_group": "infinitetalk_multi",
    },
    # Optional Lazy-Loaded LTX-2.3 22B Native Audio-Video Engine
    "ltx23_dit_bf16": {
        "repo": COLABONE_LTX23_KIJAI_REPO,
        "revision": COLABONE_LTX23_KIJAI_REV,
        "path": "diffusion_models/ltx-2.3-22b-distilled-1.1_transformer_only_bf16.safetensors",
        "target_dir": "diffusion_models",
        "size": 42020150120,
        "sha256": "cf9c5aafda70d495ff7c9bd3d591899b3cefe679a1a2458feee4c5b6ff9db249",
        "engine_group": "ltx23",
    },
    "ltx23_dit_fp8": {
        "repo": COLABONE_LTX23_KIJAI_REPO,
        "revision": COLABONE_LTX23_KIJAI_REV,
        "path": "diffusion_models/ltx-2.3-22b-distilled-1.1_transformer_only_fp8_scaled.safetensors",
        "target_dir": "diffusion_models",
        "size": 25226571988,
        "sha256": "0a1d7aac2b338e8ec7e832149f1dcf11c9323272482b1cca0673d229702370f0",
        "engine_group": "ltx23",
    },
    "ltx23_dit_int8": {
        "repo": COLABONE_LTX23_KIJAI_REPO,
        "revision": COLABONE_LTX23_KIJAI_REV,
        "path": "diffusion_models/ltx-2.3-22b-distilled-1.1_transformer_only_int8_convrot.safetensors",
        "target_dir": "diffusion_models",
        "size": 21505993424,
        "sha256": "30fe2173fdb18881eb2482ece17ca044bedb8f28a38550ea7230da796fb8b614",
        "engine_group": "ltx23",
    },
    # ComfyUI v0.47.0 LTXAVTextEncoderLoader reads ckpt_name from models/checkpoints/
    "ltx23_text_proj": {
        "repo": COLABONE_LTX23_KIJAI_REPO,
        "revision": COLABONE_LTX23_KIJAI_REV,
        "path": "text_encoders/ltx-2.3_text_projection_bf16.safetensors",
        "target_dir": "checkpoints",
        "size": 2312149072,
        "sha256": "911d59bb4cb7708179c9a0045ea0fe41212ecfb77aed3a02702b7c0a8274911f",
        "engine_group": "ltx23",
    },
    "ltx23_gemma3_fp8": {
        "repo": COLABONE_LTX2_COMFY_REPO,
        "revision": COLABONE_LTX2_COMFY_REV,
        "path": "split_files/text_encoders/gemma_3_12B_it_fp8_scaled.safetensors",
        "target_dir": "text_encoders",
        "size": 13205434827,
        "sha256": "60216ce97c01c3a8753c2dfd0a89fc76e16fbe446d1a32ef8f1b528ac8bae466",
        "engine_group": "ltx23",
    },
    "ltx23_video_vae": {
        "repo": COLABONE_LTX23_KIJAI_REPO,
        "revision": COLABONE_LTX23_KIJAI_REV,
        "path": "vae/LTX23_video_vae_bf16.safetensors",
        "target_dir": "vae",
        "size": 1452258578,
        "sha256": "01ea62d09bc139f95c5dee7b5c062ad6a3e6cd8be910a1983ac02e7eb5b8ee3b",
        "engine_group": "ltx23",
    },
    # ComfyUI v0.47.0 LTXVAudioVAELoader reads ckpt_name from models/checkpoints/
    "ltx23_audio_vae": {
        "repo": COLABONE_LTX23_KIJAI_REPO,
        "revision": COLABONE_LTX23_KIJAI_REV,
        "path": "vae/LTX23_audio_vae_bf16.safetensors",
        "target_dir": "checkpoints",
        "size": 364855188,
        "sha256": "5bc10fa4adecf99dda132d916e23048cbd56797702c5fa50eb5d2079048a38c3",
        "engine_group": "ltx23",
    },
    "ltx23_ic_lora": {
        "repo": COLABONE_LTX23_COMFY_REPO,
        "revision": COLABONE_LTX23_COMFY_REV,
        "path": "split_files/loras/ltx-2.3-22b-ic-lora-ingredients-0.9.safetensors",
        "target_dir": "loras",
        "size": 1308778338,
        "sha256": "515e4e139001ac6282357a5b35372e42e98b3affd5fcc886a52242abeed19559",
        "engine_group": "ltx23",
    },
    # 2D Line-Preserving Upscaler (2x-AnimeSharpV4, 29.91 MB)
    "anime_upscale_2x_sharp": {
        "repo": COLABONE_ANIMESHARP_V4_REPO,
        "revision": COLABONE_ANIMESHARP_V4_REV,
        "path": "2x-AnimeSharpV4_Fast_RCAN_PU.safetensors",
        "target_dir": "upscale_models",
        "size": 31359158,
        "sha256": "b641c9eb10b43f26538177aa8f0fef8b9fc2a153afd1431d0a062a84c49ce6d0",
        "engine_group": "anime_upscale",
    },
    # ACE-Step v1.5 Native ComfyUI BGM Models (Apache-2.0)
    "acestep_15_turbo_aio": {
        "repo": COLABONE_ACESTEP15_REPO,
        "revision": COLABONE_ACESTEP15_REV,
        "path": "checkpoints/ace_step_1.5_turbo_aio.safetensors",
        "target_dir": "checkpoints",
        "size": 10025478736,
        "sha256": "67b0f43aa5c51c840bd0228e6a935d8ff416ec87e5df2fc0637da17a561252bc",
        "engine_group": "acestep_bgm",
    },
}


# ---------------------------------------------------------------------------
# 2. Hybrid VRAM + Host RAM Offload & Shot Routing Pure Planners
# ---------------------------------------------------------------------------


def resolve_colabone_anime_runtime_profile(
    vram_mib: int,
    host_ram_mib: int = 0,
    precision_mode: str = "auto",
) -> dict[str, Any]:
    """Resolve adaptive precision and Hybrid VRAM + Host RAM offload settings."""
    vram = max(0, int(vram_mib or 0))
    ram = max(0, int(host_ram_mib or 0))
    pref = str(precision_mode or "auto").strip().lower()

    is_flagship = vram >= 65536
    force_bf16_hybrid = pref == "bf16_hybrid" and (is_flagship or ram == 0 or ram >= 48000)

    if pref == "fp8_fast":
        precision_tier = "fp8"
    elif is_flagship or force_bf16_hybrid:
        precision_tier = "bf16"
    else:
        precision_tier = "fp8"

    if is_flagship:
        clip_device = "default"
        wan_blocks_to_swap = 0
        vae_tiled = False
        hybrid_ram_offload = False
    elif vram >= 40000:
        clip_device = "cpu" if precision_tier == "bf16" else "default"
        wan_blocks_to_swap = 14 if precision_tier == "bf16" else 10
        vae_tiled = precision_tier == "bf16"
        hybrid_ram_offload = True
    else:
        clip_device = "cpu"
        wan_blocks_to_swap = 24 if precision_tier == "bf16" else 20
        vae_tiled = True
        hybrid_ram_offload = True

    return {
        "precision_tier": precision_tier,
        "clip_device": clip_device,
        "wan_blocks_to_swap": wan_blocks_to_swap,
        "vae_tiled": vae_tiled,
        "hybrid_ram_offload": hybrid_ram_offload,
        "sfx_engine_auto": resolve_colabone_sfx_engine("auto", vram),
        "vram_mib": vram,
        "host_ram_mib": ram,
    }


def resolve_colabone_anime_shot_engine(
    shot_type: str,
    episode_video_engine: str = "wan_hybrid",
    shot_override: str = "",
    *,
    dialogue_count: int = 0,
) -> str:
    """Route each shot to the highest-reputation specialized SOTA video engine."""
    override = str(shot_override or "").strip().lower()
    st = str(shot_type or "action_i2v").strip().lower()
    if override and override != "auto":
        if override == "infinitetalk":
            return "infinitetalk_multi" if (st == "talking_dual" or dialogue_count >= 2) else "infinitetalk_single"
        if override in ("wan22_i2v", "wan22_flf2v"):
            return "wan22_flf2v"
        return override

    ep_eng = str(episode_video_engine or "wan_hybrid").strip().lower()

    if ep_eng == "parallax_25d" or st == "parallax_25d":
        return "parallax_25d"
    if ep_eng == "ltx23":
        if st == "talking_dual" or dialogue_count >= 2:
            return "infinitetalk_multi"
        return "ltx23"
    if ep_eng == "anisora_v32":
        return "anisora_v32"
    if ep_eng == "wan22_s2v":
        return "wan22_s2v"
    if ep_eng == "infinitetalk":
        return "infinitetalk_multi" if (st == "talking_dual" or dialogue_count >= 2) else "infinitetalk_single"

    # Default smart hybrid routing ("wan_hybrid"):
    if st == "talking_dual" or dialogue_count >= 2:
        return "infinitetalk_multi"
    if st == "talking_single":
        return "wan22_s2v" if dialogue_count > 0 else "anisora_v32"
    if st == "action_flf2v":
        return "wan22_flf2v"
    if st == "establishing":
        return "anisora_v32"
    return "anisora_v32"


def anime_render_dimensions(aspect_ratio: str, *, for_keyframe: bool = False) -> tuple[int, int]:
    """Return 16-aligned (or 32-aligned for keyframes) dimensions matching 16:9, 9:16, 3:4, or 1:1."""
    ar = str(aspect_ratio or "16:9").strip()
    if for_keyframe:
        if ar == "9:16":
            return (896, 1536)
        if ar == "3:4":
            return (1024, 1344)
        if ar == "1:1":
            return (1024, 1024)
        return (1536, 896)
    # Video diffusion native base resolution (upscaled 2x by 2x-AnimeSharpV4 to 1080p+).
    return (480, 832) if ar == "9:16" else (832, 480)


def anime_final_dimensions(aspect_ratio: str) -> tuple[int, int]:
    return (1080, 1920) if str(aspect_ratio or "16:9").strip() == "9:16" else (1920, 1080)


def build_anime_style_prompt(
    user_prompt: str,
    anime_style: str = "jp_cel",
    camera_motion: str = "",
    *,
    is_video: bool = False,
) -> tuple[str, str]:
    """Inject 2D cel-shaded / cinematic donghua style guardrails to prevent 3D-ification."""
    base = str(user_prompt or "").strip()
    cam = str(camera_motion or "").strip()
    cam_frag = f", camera movement: {cam}" if (cam and cam.lower() != "auto") else ""

    if anime_style == "cn_cinematic":
        pos_prefix = (
            "2D Chinese cinematic donghua anime film frame, luminous atmospheric lighting, "
            "refined painted 2D anime brushwork, crisp facial lineart, rich color palette"
        )
        neg = (
            "photorealistic, 3D CGI render, plastic skin, blurry lineart, extra fingers, "
            "deformed face, flickering colors, watermark, text, low quality"
        )
    else:
        pos_prefix = (
            "2D Japanese TV anime cel-shaded style, clean sharp ink lineart, vibrant flat cel colors, "
            "authentic hand-drawn animation aesthetic, expressive anime eyes, Studio quality key visual"
        )
        neg = (
            "3D render, realistic photography, oil painting muddiness, realistic teeth, uncanny valley, "
            "blurry lines, morphing face, extra limbs, watermark, text, lowres"
        )

    if is_video:
        pos_prefix += ", smooth consistent 2D animation frames, strict character design consistency"
    pos = f"{pos_prefix}. {base}{cam_frag}".strip()
    return pos, neg


def compute_colabone_anime_stage_hash(payload: dict[str, Any]) -> str:
    """Deterministic SHA-256 fingerprint used for per-shot incremental caching."""
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


# ---------------------------------------------------------------------------
# 3. Verified ComfyUI v0.47.0 Native API Graph Builders (100% Offline Testable)
# ---------------------------------------------------------------------------


def build_anime_keyframe_graph(
    *,
    prompt_text: str,
    anime_style: str,
    aspect_ratio: str,
    engine: str = "qwen21",
    reference_images: list[str] | None = None,
    precision_tier: str = "bf16",
    seed: int = 202601,
    filename_prefix: str = "colabone_anime_kf",
) -> dict[str, Any]:
    """Build native ComfyUI v0.47.0 2D keyframe graph using Qwen-Image-2.1, MiniMax-H3, or FLUX.2 [dev]."""
    w, h = anime_render_dimensions(aspect_ratio, for_keyframe=True)
    pos_prompt, _ = build_anime_style_prompt(prompt_text, anime_style, is_video=False)
    refs = [str(r).strip() for r in (reference_images or []) if str(r).strip()][:16]
    eng = str(engine or "qwen21").strip().lower()

    if eng in ("minimax_h3", "colab_minimax_h3") and refs:
        dit_key = "minimax_dit_bf16" if precision_tier == "bf16" else "minimax_dit_int8"
        clip_key = "minimax_clip_int8" if precision_tier == "bf16" else "minimax_clip_nvfp4"
        return build_minimax_h3_tryon_workflow(
            prompt_text=pos_prompt,
            width=w,
            height=h,
            minimax_dit=Path(COLABONE_FASHION_MODEL_FILES[dit_key]["path"]).name,
            minimax_clip=Path(COLABONE_FASHION_MODEL_FILES[clip_key]["path"]).name,
            minimax_vae=Path(COLABONE_FASHION_MODEL_FILES["minimax_vae"]["path"]).name,
            reference_images=refs,
            seed=seed,
            steps=6,
            filename_prefix=filename_prefix,
        )

    if eng in ("flux2", "colab_flux2"):
        _, _, filenames = resolve_colabone_model_gen_models(
            "colab_flux2",
            precision_mode="bf16" if precision_tier == "bf16" else "auto",
        )
        return build_flux2_dev_model_workflow(
            prompt_text=pos_prompt,
            width=w,
            height=h,
            dit_name=filenames["dit"],
            clip_name=filenames["clip"],
            vae_name=filenames["vae"],
            reference_images=refs[:8],
            seed=seed,
            steps=28,
            filename_prefix=filename_prefix,
        )

    _, _, filenames = resolve_colabone_model_gen_models(
        "colab_qwen21",
        precision_mode="bf16" if precision_tier == "bf16" else "int8",
    )
    return build_qwen_image_21_model_workflow(
        prompt_text=pos_prompt,
        width=w,
        height=h,
        dit_name=filenames["dit"],
        clip_name=filenames["clip"],
        vae_name=filenames["vae"],
        reference_images=refs,
        seed=seed,
        steps=28,
        filename_prefix=filename_prefix,
    )


def build_anime_keyframe_edit_graph(
    *,
    source_image: str,
    edit_instruction: str,
    anime_style: str,
    aspect_ratio: str,
    extra_refs: list[str] | None = None,
    precision_tier: str = "bf16",
    seed: int = 202601,
    filename_prefix: str = "colabone_anime_edit",
) -> dict[str, Any]:
    """Build native ComfyUI v0.47.0 Qwen-Image-Edit-2511 surgical shot-edit graph."""
    w, h = anime_render_dimensions(aspect_ratio, for_keyframe=True)
    pos_prompt, neg_prompt = build_anime_style_prompt(edit_instruction, anime_style, is_video=False)
    dit_key = "qwen_edit_dit_bf16" if precision_tier == "bf16" else "qwen_edit_dit_int8"
    clip_key = "qwen_edit_clip_bf16" if precision_tier == "bf16" else "qwen_edit_clip_fp8"
    refs = [source_image, *(r for r in (extra_refs or []) if str(r).strip())][:3]
    return build_qwen_image_edit_tryon_workflow(
        prompt_text=pos_prompt,
        width=w,
        height=h,
        qwen_edit_dit=Path(COLABONE_FASHION_MODEL_FILES[dit_key]["path"]).name,
        qwen_edit_clip=Path(COLABONE_FASHION_MODEL_FILES[clip_key]["path"]).name,
        qwen_edit_vae=Path(COLABONE_FASHION_MODEL_FILES["qwen_edit_vae"]["path"]).name,
        reference_images=refs,
        seed=seed,
        steps=28,
        negative_prompt=neg_prompt,
        filename_prefix=filename_prefix,
    )


def build_anisora_v32_or_wan22_i2v_graph(
    *,
    start_image: str,
    prompt_text: str,
    anime_style: str,
    aspect_ratio: str,
    num_frames: int = 81,
    fps: int = 24,
    end_image: str = "",
    use_anisora: bool = True,
    runtime_profile: dict[str, Any] | None = None,
    deflicker: bool = True,
    seed: int = 202601,
    filename_prefix: str = "colabone_anime_vid",
) -> dict[str, Any]:
    """Build native ComfyUI v0.47.0 Index-AniSora V3.2 or Wan2.2 I2V/FLF2V dual-expert graph."""
    prof = runtime_profile or resolve_colabone_anime_runtime_profile(49152)
    w, h = anime_render_dimensions(aspect_ratio, for_keyframe=False)
    frames = max(17, ((int(num_frames) - 1) // 4) * 4 + 1)
    pos_prompt, neg_prompt = build_anime_style_prompt(prompt_text, anime_style, is_video=True)

    is_bf16 = prof.get("precision_tier") == "bf16"
    clip_device = str(prof.get("clip_device") or "default")
    vae_tiled = bool(prof.get("vae_tiled"))

    if use_anisora:
        high_name = Path(COLABONE_ANIME_MODEL_FILES["anisora_v32_high_fp8"]["path"]).name
        low_name = Path(COLABONE_ANIME_MODEL_FILES["anisora_v32_low_fp8"]["path"]).name
        steps = 8
        use_lightx2v = False
    else:
        high_key = "wan22_i2v_high_fp16" if is_bf16 else "wan22_i2v_high_fp8"
        low_key = "wan22_i2v_low_fp16" if is_bf16 else "wan22_i2v_low_fp8"
        high_name = Path(COLABONE_ANIME_MODEL_FILES[high_key]["path"]).name
        low_name = Path(COLABONE_ANIME_MODEL_FILES[low_key]["path"]).name
        steps = 8
        use_lightx2v = True

    umt5_key = "wan22_umt5_fp16" if (is_bf16 and clip_device != "cpu") else "wan22_umt5_fp8"
    umt5_name = Path(COLABONE_ANIME_MODEL_FILES[umt5_key]["path"]).name
    vae_name = Path(COLABONE_ANIME_MODEL_FILES["wan21_vae"]["path"]).name

    graph: dict[str, Any] = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": high_name, "weight_dtype": "default"}},
        "2": {"class_type": "UNETLoader", "inputs": {"unet_name": low_name, "weight_dtype": "default"}},
        "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": umt5_name, "type": "wan", "device": clip_device}},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": vae_name}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["3", 0], "text": pos_prompt}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["3", 0], "text": neg_prompt}},
        "7": {"class_type": "LoadImage", "inputs": {"image": start_image}},
    }

    high_ref: list[Any] = ["1", 0]
    low_ref: list[Any] = ["2", 0]
    if use_lightx2v:
        graph["8"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": high_ref,
                "lora_name": Path(COLABONE_ANIME_MODEL_FILES["wan22_lightx2v_high_lora"]["path"]).name,
                "strength_model": 1.0,
            },
        }
        graph["9"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": low_ref,
                "lora_name": Path(COLABONE_ANIME_MODEL_FILES["wan22_lightx2v_low_lora"]["path"]).name,
                "strength_model": 1.0,
            },
        }
        high_ref = ["8", 0]
        low_ref = ["9", 0]

    if end_image:
        graph["10"] = {"class_type": "LoadImage", "inputs": {"image": end_image}}
        graph["11"] = {
            "class_type": "WanFirstLastFrameToVideo",
            "inputs": {
                "positive": ["5", 0],
                "negative": ["6", 0],
                "vae": ["4", 0],
                "width": w,
                "height": h,
                "length": frames,
                "batch_size": 1,
                "start_image": ["7", 0],
                "end_image": ["10", 0],
            },
        }
    else:
        graph["11"] = {
            "class_type": "WanImageToVideo",
            "inputs": {
                "positive": ["5", 0],
                "negative": ["6", 0],
                "vae": ["4", 0],
                "width": w,
                "height": h,
                "length": frames,
                "batch_size": 1,
                "start_image": ["7", 0],
            },
        }

    half_step = max(2, steps // 2)
    graph["12"] = {
        "class_type": "KSamplerAdvanced",
        "inputs": {
            "model": high_ref,
            "add_noise": "enable",
            "noise_seed": int(seed),
            "steps": steps,
            "cfg": 1.0 if (use_lightx2v or use_anisora) else 3.5,
            "sampler_name": "euler",
            "scheduler": "simple",
            "positive": ["11", 0],
            "negative": ["11", 1],
            "latent_image": ["11", 2],
            "start_at_step": 0,
            "end_at_step": half_step,
            "return_with_leftover_noise": "enable",
        },
    }
    graph["13"] = {
        "class_type": "KSamplerAdvanced",
        "inputs": {
            "model": low_ref,
            "add_noise": "disable",
            "noise_seed": int(seed),
            "steps": steps,
            "cfg": 1.0 if (use_lightx2v or use_anisora) else 3.5,
            "sampler_name": "euler",
            "scheduler": "simple",
            "positive": ["11", 0],
            "negative": ["11", 1],
            "latent_image": ["12", 0],
            "start_at_step": half_step,
            "end_at_step": steps,
            "return_with_leftover_noise": "disable",
        },
    }

    if vae_tiled:
        graph["14"] = {
            "class_type": "VAEDecodeTiled",
            "inputs": {
                "samples": ["13", 0],
                "vae": ["4", 0],
                "tile_size": 512,
                "overlap": 64,
                "temporal_size": 64,
                "temporal_overlap": 8,
            },
        }
    else:
        graph["14"] = {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["13", 0], "vae": ["4", 0]},
        }

    graph["15"] = {
        "class_type": "VHS_VideoCombine",
        "inputs": {
            "images": ["14", 0],
            "frame_rate": int(fps),
            "loop_count": 0,
            "filename_prefix": filename_prefix,
            "format": "video/h264-mp4",
            "pix_fmt": "yuv420p",
            "crf": 16,
            "save_metadata": False,
            "pingpong": False,
            "save_output": True,
        },
    }
    return graph


def build_wan22_s2v_graph(
    *,
    ref_image: str,
    audio_file: str,
    prompt_text: str,
    anime_style: str,
    aspect_ratio: str,
    num_frames: int = 77,
    fps: int = 24,
    runtime_profile: dict[str, Any] | None = None,
    seed: int = 202601,
    filename_prefix: str = "colabone_anime_s2v",
) -> dict[str, Any]:
    """Build native ComfyUI v0.47.0 Wan2.2-S2V-14B audio-driven talking anime graph."""
    prof = runtime_profile or resolve_colabone_anime_runtime_profile(49152)
    w, h = anime_render_dimensions(aspect_ratio, for_keyframe=False)
    frames = max(17, ((int(num_frames) - 1) // 4) * 4 + 1)
    pos_prompt, neg_prompt = build_anime_style_prompt(prompt_text, anime_style, is_video=True)

    is_bf16 = prof.get("precision_tier") == "bf16"
    clip_device = str(prof.get("clip_device") or "default")
    vae_tiled = bool(prof.get("vae_tiled"))

    s2v_key = "wan22_s2v_bf16" if is_bf16 else "wan22_s2v_fp8"
    umt5_key = "wan22_umt5_fp16" if (is_bf16 and clip_device != "cpu") else "wan22_umt5_fp8"

    graph: dict[str, Any] = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": Path(COLABONE_ANIME_MODEL_FILES[s2v_key]["path"]).name, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": Path(COLABONE_ANIME_MODEL_FILES[umt5_key]["path"]).name, "type": "wan", "device": clip_device}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": Path(COLABONE_ANIME_MODEL_FILES["wan21_vae"]["path"]).name}},
        "4": {"class_type": "AudioEncoderLoader", "inputs": {"audio_encoder_name": Path(COLABONE_ANIME_MODEL_FILES["wan22_wav2vec2"]["path"]).name}},
        "5": {"class_type": "LoadImage", "inputs": {"image": ref_image}},
        "6": {"class_type": "LoadAudio", "inputs": {"audio": audio_file}},
        "7": {"class_type": "AudioEncoderEncode", "inputs": {"audio_encoder": ["4", 0], "audio": ["6", 0]}},
        "8": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": pos_prompt}},
        "9": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": neg_prompt}},
        "10": {
            "class_type": "WanSoundImageToVideo",
            "inputs": {
                "positive": ["8", 0],
                "negative": ["9", 0],
                "vae": ["3", 0],
                "width": w,
                "height": h,
                "length": frames,
                "batch_size": 1,
                "audio_encoder_output": ["7", 0],
                "ref_image": ["5", 0],
            },
        },
        "11": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "seed": int(seed),
                "steps": 20,
                "cfg": 3.5,
                "sampler_name": "uni_pc",
                "scheduler": "simple",
                "positive": ["10", 0],
                "negative": ["10", 1],
                "latent_image": ["10", 2],
                "denoise": 1.0,
            },
        },
    }

    if vae_tiled:
        graph["12"] = {
            "class_type": "VAEDecodeTiled",
            "inputs": {"samples": ["11", 0], "vae": ["3", 0], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8},
        }
    else:
        graph["12"] = {"class_type": "VAEDecode", "inputs": {"samples": ["11", 0], "vae": ["3", 0]}}

    graph["13"] = {
        "class_type": "VHS_VideoCombine",
        "inputs": {
            "images": ["12", 0],
            "audio": ["6", 0],
            "frame_rate": int(fps),
            "loop_count": 0,
            "filename_prefix": filename_prefix,
            "format": "video/h264-mp4",
            "pix_fmt": "yuv420p",
            "crf": 16,
            "save_metadata": False,
            "pingpong": False,
            "save_output": True,
        },
    }
    return graph


def build_infinitetalk_multi_graph(
    *,
    ref_image: str,
    audio_file_1: str,
    audio_file_2: str,
    mask_1_image: str,
    mask_2_image: str,
    prompt_text: str,
    anime_style: str,
    aspect_ratio: str,
    num_frames: int = 81,
    fps: int = 24,
    runtime_profile: dict[str, Any] | None = None,
    seed: int = 202601,
    filename_prefix: str = "colabone_anime_dual",
) -> dict[str, Any]:
    """Build WanVideoWrapper InfiniteTalk-Multi two-speaker dialogue graph with BlockSwap."""
    prof = runtime_profile or resolve_colabone_anime_runtime_profile(49152)
    w, h = anime_render_dimensions(aspect_ratio, for_keyframe=False)
    frames = max(21, ((int(num_frames) - 1) // 4) * 4 + 1)
    pos_prompt, neg_prompt = build_anime_style_prompt(prompt_text, anime_style, is_video=True)

    blocks_to_swap = int(prof.get("wan_blocks_to_swap") or 0)
    resident = not bool(prof.get("hybrid_ram_offload"))
    load_dev = "main_device" if resident else "offload_device"

    graph: dict[str, Any] = {
        "1": {"class_type": "LoadImage", "inputs": {"image": ref_image}},
        "2": {"class_type": "LoadAudio", "inputs": {"audio": audio_file_1}},
        "3": {"class_type": "LoadAudio", "inputs": {"audio": audio_file_2}},
        "4": {"class_type": "LoadImage", "inputs": {"image": mask_1_image}},
        "5": {"class_type": "LoadImage", "inputs": {"image": mask_2_image}},
        "20": {
            "class_type": "ImageResizeKJv2",
            "inputs": {
                "image": ["1", 0],
                "width": w,
                "height": h,
                "upscale_method": "lanczos",
                "keep_proportion": "crop",
                "pad_color": "0, 0, 0",
                "crop_position": "center",
                "divisible_by": 16,
                "device": "cpu",
            },
        },
        "21": {
            "class_type": "CLIPVisionLoader",
            "inputs": {
                "clip_name": Path(COLABONE_ANIME_MODEL_FILES["wan21_clip_vision_h"]["path"]).name,
            },
        },
        "22": {
            "class_type": "WanVideoClipVisionEncode",
            "inputs": {
                "clip_vision": ["21", 0],
                "image_1": ["20", 0],
                "strength_1": 1.0,
                "strength_2": 1.0,
                "crop": "center",
                "combine_embeds": "average",
                "force_offload": True,
                "tiles": 0,
                "ratio": 0.5,
            },
        },
        "6": {
            "class_type": "MultiTalkModelLoader",
            "inputs": {
                "model": Path(COLABONE_ANIME_MODEL_FILES["infinitetalk_multi_fp8"]["path"]).name,
            },
        },
        "19": {
            "class_type": "WanVideoLoraSelect",
            "inputs": {
                "lora": Path(COLABONE_ANIME_MODEL_FILES["wan21_lightx2v_lora"]["path"]).name,
                "strength": 1.0,
                "low_mem_load": False,
                "merge_loras": False,
            },
        },
        "8": {
            "class_type": "WanVideoModelLoader",
            "inputs": {
                "model": Path(COLABONE_ANIME_MODEL_FILES["wan21_i2v_14b_fp8"]["path"]).name,
                "base_precision": "bf16",
                "quantization": "fp8_e4m3fn_scaled",
                "load_device": load_dev,
                "attention_mode": "sdpa",
                "lora": ["19", 0],
                "multitalk_model": ["6", 0],
                "rms_norm_function": "default",
            },
        },
        "9": {
            "class_type": "Wav2VecModelLoader",
            "inputs": {
                "model": Path(COLABONE_ANIME_MODEL_FILES["wav2vec2_cn_fp16"]["path"]).name,
                "base_precision": "fp16",
                "load_device": load_dev,
            },
        },
        "17": {
            "class_type": "ImageBatch",
            "inputs": {
                "image1": ["4", 0],
                "image2": ["5", 0],
            },
        },
        "18": {
            "class_type": "ImageToMask",
            "inputs": {
                "image": ["17", 0],
                "channel": "red",
            },
        },
        "10": {
            "class_type": "MultiTalkWav2VecEmbeds",
            "inputs": {
                "wav2vec_model": ["9", 0],
                "audio_1": ["2", 0],
                "audio_2": ["3", 0],
                "ref_target_masks": ["18", 0],
                "normalize_loudness": True,
                "num_frames": frames,
                "fps": float(fps),
                "audio_scale": 1.0,
                "audio_cfg_scale": 1.0,
                "multi_audio_type": "para",
            },
        },
        "11": {
            "class_type": "WanVideoTextEncodeCached",
            "inputs": {
                "model_name": "umt5-xxl-enc-fp8_e4m3fn.safetensors",
                "precision": "bf16",
                "positive_prompt": pos_prompt,
                "negative_prompt": neg_prompt,
                "quantization": "fp8_e4m3fn",
                "use_disk_cache": False,
                "device": "cpu" if not resident else "gpu",
            },
        },
        "12": {
            "class_type": "WanVideoVAELoader",
            "inputs": {"model_name": "Wan2_1_VAE_bf16.safetensors", "precision": "bf16"},
        },
        "13": {
            "class_type": "WanVideoImageToVideoMultiTalk",
            "inputs": {
                "vae": ["12", 0],
                "width": ["20", 1],
                "height": ["20", 2],
                "frame_window_size": min(81, frames),
                "motion_frame": 9,
                "force_offload": not resident,
                "colormatch": "disabled",
                "start_image": ["20", 0],
                "clip_embeds": ["22", 0],
                "tiled_vae": bool(prof.get("vae_tiled")),
                "mode": "infinitetalk",
                "output_path": "",
            },
        },
        "14": {
            "class_type": "WanVideoSampler",
            "inputs": {
                "model": ["8", 0],
                "image_embeds": ["13", 0],
                "text_embeds": ["11", 0],
                "multitalk_embeds": ["10", 0],
                "steps": 6,
                "cfg": 1.0,
                "shift": 11.0,
                "seed": int(seed),
                "force_offload": not resident,
                "scheduler": "dpm++_sde",
                "riflex_freq_index": 0,
            },
        },
        "15": {
            "class_type": "WanVideoDecode",
            "inputs": {
                "vae": ["12", 0],
                "samples": ["14", 0],
                "enable_vae_tiling": bool(prof.get("vae_tiled")),
                "tile_x": 272,
                "tile_y": 272,
                "tile_stride_x": 144,
                "tile_stride_y": 128,
            },
        },
        "16": {
            "class_type": "VHS_VideoCombine",
            "inputs": {
                "images": ["15", 0],
                "frame_rate": int(fps),
                "loop_count": 0,
                "filename_prefix": filename_prefix,
                "format": "video/h264-mp4",
                "pix_fmt": "yuv420p",
                "crf": 16,
                "save_metadata": False,
                "pingpong": False,
                "save_output": True,
            },
        },
    }
    if blocks_to_swap > 0:
        graph["7"] = {
            "class_type": "WanVideoBlockSwap",
            "inputs": {
                "blocks_to_swap": blocks_to_swap,
                "offload_img_emb": not resident,
                "offload_txt_emb": not resident,
                "use_non_blocking": True,
                "vace_blocks_to_swap": 0,
            },
        }
        graph["8"]["inputs"]["block_swap_args"] = ["7", 0]
    return graph


def build_ltx23_ia2v_graph(
    *,
    start_image: str,
    prompt_text: str,
    anime_style: str,
    aspect_ratio: str,
    audio_file: str = "",
    num_frames: int = 97,
    fps: int = 24,
    use_ic_lora: bool = True,
    runtime_profile: dict[str, Any] | None = None,
    seed: int = 202601,
    filename_prefix: str = "colabone_anime_ltx23",
) -> dict[str, Any]:
    """Build native ComfyUI v0.47.0 LTX-2.3 22B I2V / IA2V audio-video graph (lazy-loaded)."""
    prof = runtime_profile or resolve_colabone_anime_runtime_profile(49152)
    raw_w, raw_h = anime_render_dimensions(aspect_ratio, for_keyframe=False)
    # ComfyUI v0.47.0 LTXVImgToVideo strictly enforces width/height multiples of 32.
    w = max(64, (int(raw_w) // 32) * 32)
    h = max(64, (int(raw_h) // 32) * 32)
    # LTX-2.3 frame length uses 8k + 1.
    frames = max(25, ((int(num_frames) - 1) // 8) * 8 + 1)
    pos_prompt, neg_prompt = build_anime_style_prompt(prompt_text, anime_style, is_video=True)

    is_bf16 = prof.get("precision_tier") == "bf16"
    vram = int(prof.get("vram_mib") or 0)
    dit_key = "ltx23_dit_bf16" if is_bf16 else ("ltx23_dit_fp8" if vram >= 36000 else "ltx23_dit_int8")

    graph: dict[str, Any] = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": Path(COLABONE_ANIME_MODEL_FILES[dit_key]["path"]).name, "weight_dtype": "default"}},
        "2": {
            "class_type": "LTXAVTextEncoderLoader",
            "inputs": {
                "text_encoder": Path(COLABONE_ANIME_MODEL_FILES["ltx23_gemma3_fp8"]["path"]).name,
                "ckpt_name": Path(COLABONE_ANIME_MODEL_FILES["ltx23_text_proj"]["path"]).name,
                "device": str(prof.get("clip_device") or "default"),
            },
        },
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": Path(COLABONE_ANIME_MODEL_FILES["ltx23_video_vae"]["path"]).name}},
        "4": {"class_type": "LTXVAudioVAELoader", "inputs": {"ckpt_name": Path(COLABONE_ANIME_MODEL_FILES["ltx23_audio_vae"]["path"]).name}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": pos_prompt}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": neg_prompt}},
        "7": {"class_type": "LoadImage", "inputs": {"image": start_image}},
        "8": {
            "class_type": "LTXVImgToVideo",
            "inputs": {
                "positive": ["5", 0],
                "negative": ["6", 0],
                "vae": ["3", 0],
                "image": ["7", 0],
                "width": w,
                "height": h,
                "length": frames,
                "batch_size": 1,
                "strength": 0.92,
            },
        },
    }

    model_ref: list[Any] = ["1", 0]
    if use_ic_lora:
        graph["9"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": model_ref,
                "lora_name": Path(COLABONE_ANIME_MODEL_FILES["ltx23_ic_lora"]["path"]).name,
                "strength_model": 0.85,
            },
        }
        model_ref = ["9", 0]

    if audio_file:
        graph["10"] = {"class_type": "LoadAudio", "inputs": {"audio": audio_file}}
        graph["11"] = {"class_type": "LTXVAudioVAEEncode", "inputs": {"audio": ["10", 0], "audio_vae": ["4", 0]}}
    else:
        graph["11"] = {"class_type": "LTXVEmptyLatentAudio", "inputs": {"frames_number": frames, "frame_rate": int(fps), "batch_size": 1, "audio_vae": ["4", 0]}}

    graph["12"] = {
        "class_type": "LTXVConcatAVLatent",
        "inputs": {"video_latent": ["8", 2], "audio_latent": ["11", 0]},
    }
    graph["13"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": model_ref,
            "seed": int(seed),
            "steps": 12,
            "cfg": 1.0,
            "sampler_name": "euler",
            "scheduler": "simple",
            "positive": ["8", 0],
            "negative": ["8", 1],
            "latent_image": ["12", 0],
            "denoise": 1.0,
        },
    }
    graph["14"] = {"class_type": "LTXVSeparateAVLatent", "inputs": {"av_latent": ["13", 0]}}
    graph["15"] = {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["3", 0]}}
    graph["16"] = {"class_type": "LTXVAudioVAEDecode", "inputs": {"samples": ["14", 1], "audio_vae": ["4", 0]}}
    graph["17"] = {
        "class_type": "VHS_VideoCombine",
        "inputs": {
            "images": ["15", 0],
            "audio": ["16", 0],
            "frame_rate": int(fps),
            "loop_count": 0,
            "filename_prefix": filename_prefix,
            "format": "video/h264-mp4",
            "pix_fmt": "yuv420p",
            "crf": 16,
            "save_metadata": False,
            "pingpong": False,
            "save_output": True,
        },
    }
    return graph


def build_acestep_15_bgm_graph(
    *,
    tags_prompt: str,
    duration_seconds: float,
    bpm: int = 96,
    seed: int = 1024,
    filename_prefix: str = "colabone_anime_bgm",
) -> dict[str, Any]:
    """Build native ComfyUI v0.47.0 ACE-Step v1.5 scene BGM generation graph (zero custom nodes)."""
    clean_tags = str(tags_prompt or "").strip() or (
        "emotional anime soundtrack, solo piano and warm strings, instrumental, no vocals"
    )
    if "instrumental" not in clean_tags.lower():
        clean_tags = f"{clean_tags}, instrumental, no vocals"
    dur = max(6.0, min(240.0, float(duration_seconds or 15.0)))
    aio_name = Path(COLABONE_ANIME_MODEL_FILES["acestep_15_turbo_aio"]["path"]).name

    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": aio_name}},
        "2": {
            "class_type": "TextEncodeAceStepAudio1.5",
            "inputs": {
                "clip": ["1", 1],
                "tags": clean_tags,
                "lyrics": "[instrumental]",
                "seed": int(seed),
                "bpm": max(40, min(220, int(bpm))),
                "duration": dur,
                "timesignature": "4",
                "language": "unknown",
                "keyscale": "C major",
                "generate_audio_codes": True,
                "cfg_scale": 2.0,
                "temperature": 0.85,
                "top_p": 0.9,
                "top_k": 0,
                "min_p": 0.0,
            },
        },
        "3": {
            "class_type": "TextEncodeAceStepAudio1.5",
            "inputs": {
                "clip": ["1", 1],
                "tags": "vocals, singing, speech, distortion, harsh noise",
                "lyrics": "",
                "seed": int(seed),
                "bpm": max(40, min(220, int(bpm))),
                "duration": dur,
                "timesignature": "4",
                "language": "unknown",
                "keyscale": "C major",
                "generate_audio_codes": False,
                "cfg_scale": 2.0,
                "temperature": 0.85,
                "top_p": 0.9,
                "top_k": 0,
                "min_p": 0.0,
            },
        },
        "4": {"class_type": "EmptyAceStep1.5LatentAudio", "inputs": {"seconds": dur, "batch_size": 1}},
        "5": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "seed": int(seed),
                "steps": 8,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "positive": ["2", 0],
                "negative": ["3", 0],
                "latent_image": ["4", 0],
                "denoise": 1.0,
            },
        },
        "6": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveAudio", "inputs": {"audio": ["6", 0], "filename_prefix": filename_prefix}},
    }


def build_anime_upscale_2x_graph(
    *,
    video_path_input: str,
    fps: int = 24,
    filename_prefix: str = "colabone_anime_up2x",
) -> dict[str, Any]:
    """Build native ComfyUI v0.47.0 2x-AnimeSharpV4 line-preserving 2D video upscaling graph."""
    upscaler = Path(COLABONE_ANIME_MODEL_FILES["anime_upscale_2x_sharp"]["path"]).name
    return {
        "1": {
            "class_type": "VHS_LoadVideo",
            "inputs": {
                "video": video_path_input,
                "force_rate": int(fps),
                "custom_width": 0,
                "custom_height": 0,
                "frame_load_cap": 0,
                "skip_first_frames": 0,
                "select_every_nth": 1,
            },
        },
        "2": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": upscaler}},
        "3": {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]}},
        "4": {
            "class_type": "VHS_VideoCombine",
            "inputs": {
                "images": ["3", 0],
                "frame_rate": int(fps),
                "loop_count": 0,
                "filename_prefix": filename_prefix,
                "format": "video/h264-mp4",
                "pix_fmt": "yuv420p",
                "crf": 16,
                "save_metadata": False,
                "pingpong": False,
                "save_output": True,
            },
        },
    }


# ---------------------------------------------------------------------------
# 4. 2.5D Parallax Renderer, Bilingual CN/JP ASS Subtitles & 4-Track Auto-Ducking
# ---------------------------------------------------------------------------


def build_colabone_rgba_cutout_from_matte(
    orig_image: Path,
    matte_image: Path,
    out_rgba: Path,
) -> Path | None:
    """Attach Bria RMBG 3.0's grayscale soft-alpha matte onto original RGB to create a true RGBA cutout."""
    from PIL import Image, ImageOps

    with Image.open(orig_image) as orig_im:
        orig_im.load()
        fg = ImageOps.exif_transpose(orig_im).convert("RGB")

    with Image.open(matte_image) as matte_im:
        matte_im.load()
        transposed = ImageOps.exif_transpose(matte_im)
        mode = str(getattr(transposed, "mode", "") or "")
        if mode == "I" or mode.startswith("I;16"):
            as_i = transposed if mode == "I" else transposed.convert("I")
            alpha = as_i.point(lambda v: v * (1.0 / 256.0)).convert("L")
        else:
            alpha = transposed.convert("L")

    if alpha.size != fg.size:
        alpha = alpha.resize(fg.size, Image.Resampling.LANCZOS)

    # Guard against empty/degenerate mattes (< 2% or > 99% foreground coverage).
    hist = alpha.histogram()
    total_px = max(1, fg.size[0] * fg.size[1])
    fg_px = sum(hist[32:])
    coverage = fg_px / total_px
    if coverage < 0.02 or coverage > 0.99:
        return None

    rgba = fg.copy()
    rgba.putalpha(alpha)
    out_rgba.parent.mkdir(parents=True, exist_ok=True)
    rgba.save(out_rgba, format="PNG")
    return out_rgba


def build_colabone_25d_parallax_ffmpeg_cmd(
    *,
    ffmpeg_bin: str,
    bg_image: Path,
    fg_rgba_image: Path | None,
    out_mp4: Path,
    duration_seconds: float,
    aspect_ratio: str = "16:9",
    fps: int = 24,
    camera_motion: str = "push_in",
    use_nvenc: bool = False,
) -> list[str]:
    """Construct an FFmpeg 2.5D multi-plane differential parallax command (zero character drift)."""
    w, h = anime_final_dimensions(aspect_ratio)
    dur = max(1.5, float(duration_seconds or 4.0))
    total_frames = max(24, int(round(dur * fps)))
    cfr_args = _resolve_ffmpeg_cfr_args(ffmpeg_bin)
    enc_args = _build_h264_encode_args(16, use_nvenc=use_nvenc)

    motion = str(camera_motion or "push_in").strip().lower()
    if "pan" in motion:
        bg_z = "1.06"
        fg_z = "1.12"
        bg_x = f"(iw-iw/zoom)*0.42+((iw-iw/zoom)*0.16)*(on/{total_frames})"
        fg_x = f"(iw-iw/zoom)*0.34+((iw-iw/zoom)*0.32)*(on/{total_frames})"
    else:
        bg_z = f"1.00+0.05*(on/{total_frames})"
        fg_z = f"1.00+0.11*(on/{total_frames})"
        bg_x = "iw/2-(iw/zoom/2)"
        fg_x = "iw/2-(iw/zoom/2)"

    if fg_rgba_image is not None and fg_rgba_image.is_file():
        # Feed a single still frame per input (no -loop 1) so zoompan emits d=total_frames
        # exactly once, and preserve RGBA alpha via split + alphaextract + alphamerge.
        filt = (
            f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
            f"zoompan=z='{bg_z}':x='{bg_x}':y='ih/2-(ih/zoom/2)':d={total_frames}:s={w}x{h}:fps={fps}[bg];"
            f"[1:v]format=rgba,scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},split=2[fg_src_rgb][fg_src_a];"
            f"[fg_src_rgb]format=rgb24,zoompan=z='{fg_z}':x='{fg_x}':y='ih/2-(ih/zoom/2)+sin(on*0.18)*2':d={total_frames}:s={w}x{h}:fps={fps},format=rgba[fg_rgb];"
            f"[fg_src_a]alphaextract,zoompan=z='{fg_z}':x='{fg_x}':y='ih/2-(ih/zoom/2)+sin(on*0.18)*2':d={total_frames}:s={w}x{h}:fps={fps},format=gray[fg_a];"
            f"[fg_rgb][fg_a]alphamerge[fg];"
            f"[bg][fg]overlay=0:0:shortest=1,format=yuv420p[vout]"
        )
        return [
            ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(bg_image),
            "-i", str(fg_rgba_image),
            "-filter_complex", filt,
            "-map", "[vout]",
            "-t", f"{dur:.3f}",
            *cfr_args, "-r", str(fps), "-pix_fmt", "yuv420p",
            *enc_args, "-movflags", "+faststart", str(out_mp4),
        ]

    filt = (
        f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
        f"zoompan=z='{fg_z}':x='{fg_x}':y='ih/2-(ih/zoom/2)':d={total_frames}:s={w}x{h}:fps={fps},"
        f"format=yuv420p[vout]"
    )
    return [
        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(bg_image),
        "-filter_complex", filt,
        "-map", "[vout]",
        "-t", f"{dur:.3f}",
        *cfr_args, "-r", str(fps), "-pix_fmt", "yuv420p",
        *enc_args, "-movflags", "+faststart", str(out_mp4),
    ]


def _format_ass_ts(seconds: float) -> str:
    s = max(0.0, float(seconds))
    total_cs = int(round(s * 100.0))
    cs = total_cs % 100
    total_s = total_cs // 100
    sec = total_s % 60
    total_m = total_s // 60
    mins = total_m % 60
    hrs = total_m // 60
    return f"{hrs}:{mins:02d}:{sec:02d}.{cs:02d}"


_ASS_SPEAKER_UNSAFE_RE = re.compile(r"[,\r\n{}\\\x00-\x1f\x7f]+")


def _sanitize_ass_speaker(raw: Any) -> str:
    cleaned = _ASS_SPEAKER_UNSAFE_RE.sub(" ", str(raw or "")).strip()
    return re.sub(r"\s+", " ", cleaned)[:80]


def build_colabone_anime_dialogue_concat_cmd(
    *,
    ffmpeg_bin: str,
    wav_paths: list[Path],
    out_wav: Path,
    pause_seconds: float = 0.25,
) -> list[str]:
    """Build FFmpeg command concatenating multiple dialogue WAVs with normalized 48 kHz stereo and turn gaps."""
    cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
    filters: list[str] = []
    labels: list[str] = []
    input_idx = 0
    for i, wp in enumerate(wav_paths):
        cmd.extend(["-i", str(wp)])
        speech_idx = input_idx
        input_idx += 1
        filters.append(f"[{speech_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo[l{i}]")
        labels.append(f"[l{i}]")
        if i < len(wav_paths) - 1:
            cmd.extend(["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={pause_seconds:.3f}"])
            sil_idx = input_idx
            input_idx += 1
            filters.append(f"[{sil_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo[p{i}]")
            labels.append(f"[p{i}]")
    filters.append(f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1[out]")
    cmd.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[out]",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
        str(out_wav),
    ])
    return cmd


def build_colabone_anime_video_concat_cmd(
    *,
    ffmpeg_bin: str,
    shot_clips: list[tuple[Path, float]],
    out_mp4: Path,
    width: int,
    height: int,
    target_fps: int,
    deflicker_enabled: bool = False,
    use_nvenc: bool = False,
) -> list[str]:
    """Normalize every shot clip to its exact timeline duration before concatenating so A/V never drifts."""
    cfr_args = _resolve_ffmpeg_cfr_args(ffmpeg_bin)
    enc_args = _build_h264_encode_args(16, use_nvenc=use_nvenc)
    cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
    filters: list[str] = []
    labels: list[str] = []
    for idx, (clip_path, dur) in enumerate(shot_clips):
        safe_dur = max(0.1, float(dur))
        cmd.extend(["-i", str(clip_path)])
        filters.append(
            f"[{idx}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={int(target_fps)},"
            f"tpad=stop_mode=clone:stop_duration={safe_dur:.3f},"
            f"trim=duration={safe_dur:.3f},setpts=PTS-STARTPTS[v{idx}]"
        )
        labels.append(f"[v{idx}]")
    tail = f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0"
    if deflicker_enabled:
        tail += ",deflicker=mode=pm:size=5"
    tail += ",format=yuv420p[vout]"
    filters.append(tail)
    cmd.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[vout]",
        *cfr_args, "-r", str(int(target_fps)), "-pix_fmt", "yuv420p",
        *enc_args, "-an", str(out_mp4),
    ])
    return cmd


def _escape_ass_text(text: str) -> str:
    return (
        str(text or "")
        .replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\r\n", "\n")
        .replace("\n", r"\N")
        .strip()
    )


def build_colabone_bilingual_ass(
    entries: list[dict[str, Any]],
    *,
    aspect_ratio: str = "16:9",
    subtitle_mode: str = "bilingual_zh_ja",
) -> str:
    """Build broadcast-grade bilingual CN/JP ASS anime subtitle script with 16:9 / 9:16 safe zones."""
    w, h = anime_final_dimensions(aspect_ratio)
    vertical = w < h
    # Vertical 9:16 raises bottom safe margin to clear TikTok/Douyin/Shorts UI chrome.
    margin_v_primary = 260 if vertical else 58
    margin_v_secondary = 195 if vertical else 24
    font_primary = 52 if vertical else 56
    font_secondary = 34 if vertical else 36
    margin_lr = 64 if vertical else 96

    header = "\n".join([
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {w}",
        f"PlayResY: {h}",
        "WrapStyle: 1",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: AnimePrimary,Noto Sans CJK SC,{font_primary},&H00FFFFFF,&H000000FF,&H00181210,&H80000000,1,0,0,0,100,100,1,0,1,3.2,1.6,2,{margin_lr},{margin_lr},{margin_v_primary},1",
        f"Style: AnimeSecondary,Noto Sans CJK JP,{font_secondary},&H00C8ECFF,&H000000FF,&H00181210,&H80000000,0,0,0,0,100,100,0.5,0,1,2.2,1.2,2,{margin_lr},{margin_lr},{margin_v_secondary},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])

    if subtitle_mode == "none":
        return header + "\n"

    # Subtle speaker outline accents (ASS BGR hex format).
    speaker_outlines = ("&H00181210", "&H00482010", "&H00103248", "&H00381642")
    speaker_map: dict[str, str] = {}
    events: list[str] = []

    for item in entries:
        start = _format_ass_ts(float(item.get("start", 0.0)))
        end = _format_ass_ts(float(item.get("end", 0.0)))
        if start == end:
            continue
        speaker = _sanitize_ass_speaker(item.get("speaker"))
        if speaker and speaker not in speaker_map:
            speaker_map[speaker] = speaker_outlines[len(speaker_map) % len(speaker_outlines)]
        outline_tag = f"{{\\3c{speaker_map[speaker]}}}" if speaker in speaker_map else ""

        p_text = _escape_ass_text(item.get("text_primary") or "")
        s_text = _escape_ass_text(item.get("text_secondary") or "")

        if subtitle_mode == "zh":
            line = p_text or s_text
            if line:
                events.append(f"Dialogue: 1,{start},{end},AnimePrimary,{speaker},0,0,0,,{outline_tag}{line}")
        elif subtitle_mode == "ja":
            lang = str(item.get("language") or "zh").lower()
            line = p_text if lang == "ja" else (s_text or p_text)
            if line:
                events.append(f"Dialogue: 1,{start},{end},AnimePrimary,{speaker},0,0,0,,{outline_tag}{line}")
        else:
            # bilingual_zh_ja
            if p_text:
                events.append(f"Dialogue: 1,{start},{end},AnimePrimary,{speaker},0,0,0,,{outline_tag}{p_text}")
            if s_text:
                events.append(f"Dialogue: 0,{start},{end},AnimeSecondary,{speaker},0,0,0,,{s_text}")

    return header + "\n" + "\n".join(events) + "\n"


def build_colabone_anime_mix_cmd(
    *,
    ffmpeg_bin: str,
    dialogue_wav: Path | None,
    sfx_wav: Path | None,
    bgm_wav: Path | None,
    out_master_wav: Path,
    total_duration: float,
) -> list[str]:
    """Build 48 kHz 4-track FFmpeg sidechain-ducking & -14 LUFS mastering command."""
    dur = max(1.0, float(total_duration))
    cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
    inputs: list[tuple[str, Path]] = []
    if dialogue_wav is not None and dialogue_wav.is_file():
        inputs.append(("dlg", dialogue_wav))
    if sfx_wav is not None and sfx_wav.is_file():
        inputs.append(("sfx", sfx_wav))
    if bgm_wav is not None and bgm_wav.is_file():
        inputs.append(("bgm", bgm_wav))

    if not inputs:
        return [
            ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={dur:.3f}",
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_master_wav),
        ]

    for _, path in inputs:
        cmd.extend(["-i", str(path)])

    idx_map = {name: idx for idx, (name, _) in enumerate(inputs)}
    chains: list[str] = []
    mix_labels: list[str] = []

    if "dlg" in idx_map:
        i = idx_map["dlg"]
        if "bgm" in idx_map:
            chains.append(
                f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur={dur:.3f},"
                f"atrim=0:{dur:.3f},loudnorm=I=-16:TP=-1.5:LRA=9,asplit=2[dlg_mix][dlg_sc]"
            )
        else:
            chains.append(
                f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur={dur:.3f},"
                f"atrim=0:{dur:.3f},loudnorm=I=-16:TP=-1.5:LRA=9[dlg_mix]"
            )
        mix_labels.append("[dlg_mix]")

    if "sfx" in idx_map:
        i = idx_map["sfx"]
        chains.append(
            f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur={dur:.3f},"
            f"atrim=0:{dur:.3f},volume=0.75[sfx_mix]"
        )
        mix_labels.append("[sfx_mix]")

    if "bgm" in idx_map:
        i = idx_map["bgm"]
        chains.append(
            f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur={dur:.3f},"
            f"atrim=0:{dur:.3f},volume=0.45[bgm_raw]"
        )
        if "dlg" in idx_map:
            chains.append(
                "[bgm_raw][dlg_sc]sidechaincompress=threshold=0.025:ratio=6:attack=30:release=300:makeup=1[bgm_mix]"
            )
            mix_labels.append("[bgm_mix]")
        else:
            mix_labels.append("[bgm_raw]")

    if len(mix_labels) == 1:
        chains.append(f"{mix_labels[0]}loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
    else:
        chains.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
            f"loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        )

    cmd.extend([
        "-filter_complex", ";".join(chains),
        "-map", "[aout]",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
        str(out_master_wav),
    ])
    return cmd


# ---------------------------------------------------------------------------
# 5. Remote 2D Anime & Manga Drama Runner
# ---------------------------------------------------------------------------


def _read_wav_duration_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate() or 48000
        return float(frames) / float(rate)


class ColabOneAnimeDramaRunner:
    """Orchestrates remote 2D Anime / Manga Drama cast generation, keyframes, and full episode rendering."""

    def __init__(self, comfy: Any, tts: Any) -> None:
        self.comfy = comfy
        self.tts = tts
        self.sfx = ColabOneAnimeSfxRunner(comfy.runtime.root, runtime=comfy.runtime)
        self.projects_root = Path(comfy.runtime.root) / "anime-projects"

    def _runtime_profile(self, precision_mode: str = "auto") -> dict[str, Any]:
        from server.comfyui import colabone_detect_host_ram_mib

        gpu = self.comfy.runtime.gpu_info() or {}
        vram_mib = int(gpu.get("total_mib") or 0)
        ram_mib = colabone_detect_host_ram_mib()
        return resolve_colabone_anime_runtime_profile(vram_mib, ram_mib, precision_mode)

    def _build_wf_stub(
        self,
        model_keys: list[str] | None = None,
        *,
        extra_models: list[dict[str, Any]] | None = None,
        custom_nodes: list[dict[str, Any]] | None = None,
        node_patches: list[dict[str, Any]] | None = None,
        stub_id: str = "anime-drama-2d-stage",
        stub_name: str = "2D 动漫 / 漫剧制作",
    ) -> dict[str, Any]:
        refs: list[dict[str, Any]] = []
        seen: set[str] = set()
        for key in model_keys or []:
            if key in seen:
                continue
            seen.add(key)
            if key in COLABONE_ANIME_MODEL_FILES:
                spec = dict(COLABONE_ANIME_MODEL_FILES[key])
                spec.pop("engine_group", None)
                refs.append(spec)
            elif key in COLABONE_FASHION_MODEL_FILES:
                refs.append(dict(COLABONE_FASHION_MODEL_FILES[key]))
        for m in extra_models or []:
            if isinstance(m, dict):
                spec = dict(m)
                spec.pop("engine_group", None)
                refs.append(spec)
        total_bytes = sum(int(m.get("size") or 0) for m in refs)
        return {
            "id": stub_id,
            "name": stub_name,
            "models": refs,
            "custom_nodes": list(custom_nodes or []),
            "node_patches": list(node_patches or []),
            "pip_packages": [],
            "min_vram_mib": 22_528,
            "min_disk_mib": int(total_bytes // (1024 * 1024)) + 4096,
        }

    def _ensure_stage_ready(
        self,
        task: Any,
        model_keys: list[str] | None = None,
        *,
        extra_models: list[dict[str, Any]] | None = None,
        custom_nodes: list[dict[str, Any]] | None = None,
        node_patches: list[dict[str, Any]] | None = None,
        hf_token: str = "",
        stub_id: str = "anime-drama-2d-stage",
        stub_name: str = "2D 动漫 / 漫剧制作",
    ) -> dict[str, Any]:
        wf_stub = self._build_wf_stub(
            model_keys,
            extra_models=extra_models,
            custom_nodes=custom_nodes,
            node_patches=node_patches,
            stub_id=stub_id,
            stub_name=stub_name,
        )
        pref_keep = getattr(self, "_active_episode_preferred_keep", None)
        ensure_fn = self.comfy.ensure_template_ready
        ensure_kwargs: dict[str, Any] = {"hf_token": hf_token}
        if pref_keep is not None:
            try:
                import inspect as _inspect

                sig = _inspect.signature(ensure_fn)
                if "preferred_keep" in sig.parameters or any(
                    p.kind == _inspect.Parameter.VAR_KEYWORD
                    for p in sig.parameters.values()
                ):
                    ensure_kwargs["preferred_keep"] = pref_keep
            except (TypeError, ValueError):
                pass
        ensure_fn(task, wf_stub, **ensure_kwargs)
        return wf_stub

    def inspect_model_cache(self) -> dict[str, Any]:
        """Inspect cached 2D anime model disk usage grouped by engine family."""
        models_dir = Path(self.comfy.models_dir)
        groups: dict[str, dict[str, Any]] = {}
        for key, spec in COLABONE_ANIME_MODEL_FILES.items():
            grp = str(spec.get("engine_group") or "other")
            fname = spec.get("local_name") or Path(spec["path"]).name
            fpath = models_dir / spec["target_dir"] / fname
            entry = groups.setdefault(grp, {"group": grp, "files": 0, "cached_files": 0, "cached_bytes": 0, "expected_bytes": 0})
            entry["files"] += 1
            entry["expected_bytes"] += int(spec.get("size") or 0)
            if fpath.is_file():
                entry["cached_files"] += 1
                entry["cached_bytes"] += fpath.stat().st_size

        # Include isolated SFX engine weights.
        for sfx_id in ("hunyuan_foley", "mmaudio_v2"):
            sdir = self.sfx.models_dir / sfx_id
            total_b = sum(p.stat().st_size for p in sdir.rglob("*") if p.is_file()) if sdir.is_dir() else 0
            groups[f"sfx_{sfx_id}"] = {
                "group": f"sfx_{sfx_id}",
                "files": 1,
                "cached_files": 1 if total_b > 0 else 0,
                "cached_bytes": total_b,
                "expected_bytes": 12_000_000_000 if sfx_id == "hunyuan_foley" else 5_000_000_000,
            }
        return {"groups": list(groups.values())}

    def clear_model_cache(self, engine_groups: list[str] | None = None) -> dict[str, Any]:
        """Selectively delete cached weights for chosen idle anime engine groups to reclaim Colab disk."""
        targets = {str(g or "").strip().lower() for g in (engine_groups or []) if str(g or "").strip()}
        if not targets:
            return {"freed_bytes": 0, "removed_files": 0}
        models_dir = Path(self.comfy.models_dir)
        freed = 0
        removed = 0
        for spec in COLABONE_ANIME_MODEL_FILES.values():
            grp = str(spec.get("engine_group") or "").lower()
            if grp not in targets:
                continue
            fname = spec.get("local_name") or Path(spec["path"]).name
            fpath = models_dir / spec["target_dir"] / fname
            if fpath.is_file() and not fpath.is_symlink():
                sz = fpath.stat().st_size
                fpath.unlink()
                freed += sz
                removed += 1
        for sfx_id in ("hunyuan_foley", "mmaudio_v2"):
            if f"sfx_{sfx_id}" in targets:
                sdir = self.sfx.models_dir / sfx_id
                if sdir.is_dir():
                    sz = sum(p.stat().st_size for p in sdir.rglob("*") if p.is_file())
                    shutil.rmtree(sdir, ignore_errors=True)
                    freed += sz
                    removed += 1
        return {"freed_bytes": freed, "removed_files": removed}

    def _upload_b64_to_comfy(self, raw_data_url: str, name_hint: str, work_dir: Path) -> str:
        from server.comfyui import _decode_input_b64

        raw = _decode_input_b64(raw_data_url, 24 * 1024 * 1024)
        stem = Path(name_hint).stem or "anime_ref"
        src_path = work_dir / f"{stem}_raw.png"
        src_path.write_bytes(raw)
        _validate_fashion_image_input(src_path, f"动漫参考图({name_hint})")
        up_fn, up_fp = _prepare_opaque_rgb_upload(
            name_hint, src_path, stem=stem, work_dir=work_dir
        )
        return self.comfy._upload_input_file(up_fn, up_fp)

    def _upload_local_file_to_comfy(self, src_path: Path, name_hint: str, work_dir: Path, *, is_image: bool = True) -> str:
        if is_image:
            _validate_fashion_image_input(src_path, f"动漫素材({name_hint})")
            up_fn, up_fp = _prepare_opaque_rgb_upload(
                name_hint, src_path, stem=Path(name_hint).stem or "anime_img", work_dir=work_dir
            )
            return self.comfy._upload_input_file(up_fn, up_fp)
        return self.comfy._upload_input_file(name_hint, src_path)

    def _execute_image_graph_and_read_b64(
        self,
        task: Any,
        wf_stub: dict[str, Any],
        graph: dict[str, Any],
        work_dir: Path,
        *,
        segment_label: str = "",
    ) -> dict[str, Any]:
        outputs = self.comfy._execute_single_prompt(
            task,
            wf_stub,
            graph,
            segment_label=segment_label,
            save_to_store=False,
            output_dir=work_dir,
        )
        for out in outputs:
            fpath = Path(out["path"])
            if fpath.is_file():
                raw = fpath.read_bytes()
                sha = hashlib.sha256(raw).hexdigest()
                return {
                    "filename": fpath.name,
                    "mime": "image/png",
                    "size": len(raw),
                    "sha256": sha,
                    "data_url": "data:image/png;base64," + base64.b64encode(raw).decode("ascii"),
                }
        raise RuntimeError("ComfyUI 未返回生成的 2D 动漫图像")

    def generate_cast_views(self, task: Any, payload: dict[str, Any]) -> dict[str, Any]:
        """Generate 2D anime hero candidates or multi-view turnaround / expression sheets."""
        hf_token = validate_colabone_hf_token(str(payload.get("hf_token") or ""))
        raw_engine = str(payload.get("engine") or "qwen21").strip().lower()
        engine = (
            "minimax_h3"
            if raw_engine in ("minimax_h3", "colab_minimax_h3")
            else "flux2"
            if raw_engine in ("flux2", "colab_flux2")
            else "qwen21"
        )
        anime_style = str(payload.get("anime_style") or "jp_cel").strip().lower()
        category = str(payload.get("category") or "character").strip().lower()
        aspect_ratio = str(payload.get("aspect_ratio") or ("16:9" if category == "scene" else "3:4")).strip()
        base_prompt = str(payload.get("prompt") or "").strip()
        step = str(payload.get("step") or "views").strip().lower()
        count = max(1, min(4, int(payload.get("count") or 2)))
        roles = list(payload.get("roles") or ["front", "side", "back", "expression_happy"])[:6]
        raw_view_prompts = payload.get("view_prompts") if isinstance(payload.get("view_prompts"), dict) else {}
        seed = int(payload.get("seed") or 202601)
        prof = self._runtime_profile(str(payload.get("precision_mode") or "auto"))
        raw_refs = [str(r).strip() for r in list(payload.get("reference_images") or [])[:4] if str(r).strip()]
        effective_engine = engine if (engine != "minimax_h3" or raw_refs) else "qwen21"

        try:
            with tempfile.TemporaryDirectory(prefix="colabone-anime-cast-") as tmp_str:
                work_dir = Path(tmp_str)
                if effective_engine == "minimax_h3":
                    keys = (
                        ["minimax_dit_bf16", "minimax_clip_int8", "minimax_vae"]
                        if prof["precision_tier"] == "bf16"
                        else ["minimax_dit_int8", "minimax_clip_nvfp4", "minimax_vae"]
                    )
                    wf_stub = self._ensure_stage_ready(
                        task, keys, hf_token=hf_token, stub_id="anime-cast-minimax", stub_name="2D 动漫定妆照生成"
                    )
                elif effective_engine == "flux2":
                    _, models, _ = resolve_colabone_model_gen_models(
                        "colab_flux2",
                        precision_mode="bf16" if prof["precision_tier"] == "bf16" else "auto",
                    )
                    wf_stub = self._ensure_stage_ready(
                        task, extra_models=models, hf_token=hf_token, stub_id="anime-cast-flux2", stub_name="2D 动漫定妆照生成"
                    )
                else:
                    _, models, _ = resolve_colabone_model_gen_models(
                        "colab_qwen21",
                        precision_mode="bf16" if prof["precision_tier"] == "bf16" else "int8",
                    )
                    wf_stub = self._ensure_stage_ready(
                        task, extra_models=models, hf_token=hf_token, stub_id="anime-cast-qwen21", stub_name="2D 动漫定妆照生成"
                    )

                uploaded_refs: list[str] = []
                for idx, ref_url in enumerate(raw_refs, start=1):
                    uploaded_refs.append(self._upload_b64_to_comfy(ref_url, f"anime_cast_ref_{idx}.png", work_dir))

                role_prompts = {
                    "front": "character reference sheet, front full-body standing view, clean neutral white studio background, symmetrical design",
                    "side": "same exact 2D anime character from reference image, clean 45-degree side profile full-body view, exact same hair and outfit, neutral background",
                    "back": "same exact 2D anime character from reference image, full-body back view showing hair back and costume details, neutral background",
                    "closeup": "same exact 2D anime character close-up bust portrait facing camera, crisp anime eyes and hair detail, neutral background",
                    "expression_happy": "same exact 2D anime character close-up bust portrait, bright cheerful joyful smile expression, clean anime eyes, neutral background",
                    "expression_angry": "same exact 2D anime character close-up bust portrait, fierce determined angry battle expression, sharp eyebrows, neutral background",
                    "expression_sad": "same exact 2D anime character close-up bust portrait, gentle melancholic teary expression, soft dramatic shading, neutral background",
                    "scene_wide": "wide establishing 2D anime background art, no characters, atmospheric lighting, rich architectural detail",
                    "prop_main": "centered 2D anime prop design sheet, clean neutral studio background, crisp silhouette and glowing material details",
                    "prop_detail": "close-up 2D anime prop detail sheet highlighting engravings, materials, and texture accents, neutral background",
                }

                views_out: list[dict[str, Any]] = []
                if step == "hero":
                    primary_role = (
                        "scene_wide" if category == "scene" else "prop_main" if category == "prop" else "front"
                    )
                    override = str(raw_view_prompts.get(primary_role) or "").strip()
                    desc = f"{base_prompt}, {override or role_prompts.get(primary_role, role_prompts['front'])}".strip(", ")
                    for idx in range(count):
                        task.check()
                        graph = build_anime_keyframe_graph(
                            prompt_text=desc,
                            anime_style=anime_style,
                            aspect_ratio=aspect_ratio,
                            engine=effective_engine,
                            reference_images=uploaded_refs,
                            precision_tier=prof["precision_tier"],
                            seed=seed + idx * 97,
                            filename_prefix=f"colabone_cast_hero_{idx + 1}",
                        )
                        res = self._execute_image_graph_and_read_b64(
                            task, wf_stub, graph, work_dir, segment_label=f"主定妆候选 ({idx + 1}/{count})"
                        )
                        res["id"] = f"hero_{idx + 1}_{str(res.get('sha256') or '')[:8]}"
                        res["role"] = primary_role
                        views_out.append(res)
                    return {"views": views_out, "engine": effective_engine, "precision_tier": prof["precision_tier"]}

                for idx, role in enumerate(roles):
                    task.check()
                    rkey = str(role or "front").strip().lower()
                    override = str(raw_view_prompts.get(rkey) or "").strip()
                    desc = f"{base_prompt}, {override or role_prompts.get(rkey, role_prompts['front'])}".strip(", ")
                    graph = build_anime_keyframe_graph(
                        prompt_text=desc,
                        anime_style=anime_style,
                        aspect_ratio=aspect_ratio,
                        engine=effective_engine,
                        reference_images=uploaded_refs,
                        precision_tier=prof["precision_tier"],
                        seed=seed + idx * 31,
                        filename_prefix=f"colabone_cast_{rkey}",
                    )
                    res = self._execute_image_graph_and_read_b64(
                        task, wf_stub, graph, work_dir, segment_label=f"定妆视图 {rkey} ({idx + 1}/{len(roles)})"
                    )
                    res["id"] = f"view_{rkey}_{str(res.get('sha256') or '')[:8]}"
                    res["role"] = rkey
                    views_out.append(res)
                    if idx == 0 and not uploaded_refs:
                        uploaded_refs.append(self._upload_b64_to_comfy(res["data_url"], "anime_cast_anchor.png", work_dir))

                return {"views": views_out, "engine": effective_engine, "precision_tier": prof["precision_tier"]}
        finally:
            try:
                self.comfy.free_memory(unload_models=True)
            except Exception:
                pass

    def generate_shot_keyframe(self, task: Any, payload: dict[str, Any]) -> dict[str, Any]:
        """Generate a single storyboard shot's 2D start (and optional end) keyframe for pre-render review."""
        hf_token = validate_colabone_hf_token(str(payload.get("hf_token") or ""))
        raw_engine = str(payload.get("engine") or "qwen21").strip().lower()
        engine = (
            "minimax_h3"
            if raw_engine in ("minimax_h3", "colab_minimax_h3")
            else "flux2"
            if raw_engine in ("flux2", "colab_flux2")
            else "qwen21"
        )
        anime_style = str(payload.get("anime_style") or "jp_cel").strip().lower()
        aspect_ratio = str(payload.get("aspect_ratio") or "16:9").strip()
        prompt_text = str(payload.get("prompt") or "").strip()
        seed = int(payload.get("seed") or 202601)
        prof = self._runtime_profile(str(payload.get("precision_mode") or "auto"))
        raw_refs = [str(r).strip() for r in list(payload.get("reference_images") or [])[:12] if str(r).strip()]
        effective_engine = engine if (engine != "minimax_h3" or raw_refs) else "qwen21"

        try:
            with tempfile.TemporaryDirectory(prefix="colabone-anime-kf-") as tmp_str:
                work_dir = Path(tmp_str)
                if effective_engine == "minimax_h3":
                    keys = (
                        ["minimax_dit_bf16", "minimax_clip_int8", "minimax_vae"]
                        if prof["precision_tier"] == "bf16"
                        else ["minimax_dit_int8", "minimax_clip_nvfp4", "minimax_vae"]
                    )
                    wf_stub = self._ensure_stage_ready(
                        task, keys, hf_token=hf_token, stub_id="anime-kf-minimax", stub_name="2D 分镜关键帧生成"
                    )
                elif effective_engine == "flux2":
                    _, models, _ = resolve_colabone_model_gen_models(
                        "colab_flux2",
                        precision_mode="bf16" if prof["precision_tier"] == "bf16" else "auto",
                    )
                    wf_stub = self._ensure_stage_ready(
                        task, extra_models=models, hf_token=hf_token, stub_id="anime-kf-flux2", stub_name="2D 分镜关键帧生成"
                    )
                else:
                    _, models, _ = resolve_colabone_model_gen_models(
                        "colab_qwen21",
                        precision_mode="bf16" if prof["precision_tier"] == "bf16" else "int8",
                    )
                    wf_stub = self._ensure_stage_ready(
                        task, extra_models=models, hf_token=hf_token, stub_id="anime-kf-qwen21", stub_name="2D 分镜关键帧生成"
                    )

                refs: list[str] = []
                for idx, ref_url in enumerate(raw_refs, start=1):
                    refs.append(self._upload_b64_to_comfy(ref_url, f"anime_kf_ref_{idx}.png", work_dir))

                graph = build_anime_keyframe_graph(
                    prompt_text=prompt_text,
                    anime_style=anime_style,
                    aspect_ratio=aspect_ratio,
                    engine=effective_engine,
                    reference_images=refs,
                    precision_tier=prof["precision_tier"],
                    seed=seed,
                    filename_prefix=f"colabone_kf_{payload.get('shot_id', 'shot')}",
                )
                img = self._execute_image_graph_and_read_b64(
                    task, wf_stub, graph, work_dir, segment_label=f"分镜关键帧 {payload.get('shot_id', '')}"
                )
                img["shot_id"] = str(payload.get("shot_id") or "")
                return img
        finally:
            try:
                self.comfy.free_memory(unload_models=True)
            except Exception:
                pass

    def edit_shot_keyframe(self, task: Any, payload: dict[str, Any]) -> dict[str, Any]:
        """Surgically refine a shot's 2D keyframe (expression/pose/end-frame) via Qwen-Image-Edit 2511."""
        hf_token = validate_colabone_hf_token(str(payload.get("hf_token") or ""))
        anime_style = str(payload.get("anime_style") or "jp_cel").strip().lower()
        aspect_ratio = str(payload.get("aspect_ratio") or "16:9").strip()
        instruction = str(payload.get("instruction") or "").strip()
        seed = int(payload.get("seed") or 202601)
        prof = self._runtime_profile(str(payload.get("precision_mode") or "auto"))

        src_url = str(payload.get("source_image") or "").strip()
        if not src_url:
            raise ValueError("请先提供需要局部精修的原始分镜关键帧")

        try:
            with tempfile.TemporaryDirectory(prefix="colabone-anime-edit-") as tmp_str:
                work_dir = Path(tmp_str)
                keys = (
                    ["qwen_edit_dit_bf16", "qwen_edit_clip_bf16", "qwen_edit_vae"]
                    if prof["precision_tier"] == "bf16"
                    else ["qwen_edit_dit_int8", "qwen_edit_clip_fp8", "qwen_edit_vae"]
                )
                wf_stub = self._ensure_stage_ready(
                    task, keys, hf_token=hf_token, stub_id="anime-kf-edit", stub_name="2D 分镜局部精修"
                )

                src_name = self._upload_b64_to_comfy(src_url, "anime_edit_src.png", work_dir)
                extra_refs: list[str] = []
                for idx, ref_url in enumerate(list(payload.get("reference_images") or [])[:2], start=1):
                    if str(ref_url or "").strip():
                        extra_refs.append(self._upload_b64_to_comfy(str(ref_url), f"anime_edit_ref_{idx}.png", work_dir))

                graph = build_anime_keyframe_edit_graph(
                    source_image=src_name,
                    edit_instruction=instruction,
                    anime_style=anime_style,
                    aspect_ratio=aspect_ratio,
                    extra_refs=extra_refs,
                    precision_tier=prof["precision_tier"],
                    seed=seed,
                    filename_prefix=f"colabone_edit_{payload.get('shot_id', 'shot')}",
                )
                img = self._execute_image_graph_and_read_b64(
                    task, wf_stub, graph, work_dir, segment_label=f"分镜精修 {payload.get('shot_id', '')}"
                )
                img["shot_id"] = str(payload.get("shot_id") or "")
                return img
        finally:
            try:
                self.comfy.free_memory(unload_models=True)
            except Exception:
                pass

    def ensure_ready(self, task: Any, wf: dict[str, Any], hf_token: str = "", progress_range: tuple[float, float] | None = None) -> None:
        """Preflight hardware & ensure custom nodes (WanVideoWrapper/VHS) are ready."""
        wf_stub = {
            "id": str(wf.get("id") or "anime-drama-2d"),
            "name": str(wf.get("name") or "2D 动漫 / 漫剧一键制作"),
            "models": [],
            "custom_nodes": list(wf.get("custom_nodes") or []),
            "node_patches": list(wf.get("node_patches") or []),
            "pip_packages": list(wf.get("pip_packages") or []),
            "min_vram_mib": int(wf.get("min_vram_mib") or 22_528),
            "min_disk_mib": int(wf.get("min_disk_mib") or 40_960),
        }
        self.comfy.ensure_template_ready(
            task, wf_stub, hf_token=hf_token, progress_range=progress_range
        )

    def _parse_episode_from_request(
        self,
        req: WorkflowRunRequest,
        input_files: dict[str, Path],
    ) -> ColabOneAnimeEpisodeSpec:
        ov = dict(req.overrides or {})
        work_mode = str(ov.get("pipeline.work_mode") or "quick_shot").strip().lower()
        raw_ep_json = str(ov.get("pipeline.episode_json") or "").strip()

        if work_mode == "storyboard" and raw_ep_json:
            parsed = json.loads(raw_ep_json)
            return ColabOneAnimeEpisodeSpec.model_validate(parsed)

        # Build a clean 1-shot EpisodeSpec from Quick Single-Shot form fields.
        cast_imgs = [
            f"input:{k}"
            for k in ("1.image", "pipeline.cast_photo_2", "pipeline.cast_photo_3", "pipeline.cast_photo_4")
            if k in input_files
        ]
        scene_img = "input:2.image" if "2.image" in input_files else ""
        dialogue_text = str(ov.get("pipeline.quick_dialogue") or "").strip()
        dialogues = []
        if dialogue_text:
            dialogues.append({
                "speaker_id": "quick_lead",
                "speaker_name": "主角",
                "text_primary": dialogue_text,
                "text_secondary": str(ov.get("pipeline.quick_dialogue_sub") or "").strip(),
                "language": str(ov.get("pipeline.quick_language") or "zh").strip().lower(),
                "tts_engine": str(ov.get("pipeline.tts_engine") or "indextts2").strip(),
                "voice_preset": str(ov.get("pipeline.voice_preset") or "anime_zh_shonen").strip(),
                "voice_prompt": str(ov.get("pipeline.voice_prompt") or "").strip(),
                "voice_ref_audio": "input:pipeline.voice_ref_audio" if "pipeline.voice_ref_audio" in input_files else "",
                "voice_ref_text": str(ov.get("pipeline.voice_ref_text") or "").strip(),
                "emotion_ref_audio": "input:pipeline.emotion_ref_audio" if "pipeline.emotion_ref_audio" in input_files else "",
                "emotion_prompt": str(ov.get("pipeline.emotion_prompt") or "").strip(),
            })

        return ColabOneAnimeEpisodeSpec.model_validate({
            "project_id": str(ov.get("pipeline.project_id") or "quick_episode").strip() or "quick_episode",
            "title": "快捷 2D 动漫单镜",
            "anime_style": str(ov.get("pipeline.anime_style") or "jp_cel").strip(),
            "aspect_ratio": str(ov.get("pipeline.aspect_ratio") or "16:9").strip(),
            "target_fps": 24,
            "keyframe_engine": str(ov.get("pipeline.keyframe_engine") or "qwen21").strip(),
            "video_engine": str(ov.get("pipeline.video_engine") or "wan_hybrid").strip(),
            "precision_mode": str(ov.get("pipeline.precision_mode") or "auto").strip(),
            "sfx_engine": str(ov.get("pipeline.sfx_engine") or "auto").strip(),
            "upscale_mode": str(ov.get("pipeline.upscale_mode") or "anime_2x_sharp").strip(),
            "deflicker_enabled": bool(ov.get("pipeline.deflicker_enabled", True)),
            "subtitle_mode": str(ov.get("pipeline.subtitle_mode") or "bilingual_zh_ja").strip(),
            "subtitle_burn_in": bool(ov.get("pipeline.subtitle_burn_in", True)),
            "export_stems_pack": bool(ov.get("pipeline.export_stems_pack", True)),
            "scenes": [{
                "scene_id": "scene_1",
                "title": "主场景",
                "location_image": scene_img,
                "bgm_mode": str(ov.get("pipeline.bgm_mode") or "ace_step_1_5").strip(),
                "bgm_prompt": str(ov.get("pipeline.bgm_prompt") or "").strip(),
                "bgm_bpm": int(ov.get("pipeline.bgm_bpm") or 96),
                "bgm_audio": "input:pipeline.bgm_audio" if "pipeline.bgm_audio" in input_files else "",
                "bgm_seed": int(ov.get("pipeline.seed") or 1024),
            }],
            "shots": [{
                "shot_id": "shot_01",
                "scene_id": "scene_1",
                "title": "主镜头",
                "shot_type": str(ov.get("pipeline.quick_shot_type") or "talking_single").strip(),
                "cast_images": cast_imgs,
                "scene_image": scene_img,
                "visual_prompt": str(ov.get("pipeline.quick_prompt") or "").strip(),
                "duration_seconds": float(ov.get("pipeline.quick_duration") or 4.0),
                "dialogues": dialogues,
                "sfx_prompt": str(ov.get("pipeline.sfx_prompt") or "").strip(),
                "anime_sfx_tags": normalize_anime_sfx_tags(ov.get("pipeline.anime_sfx_tags")),
                "custom_sfx_audio": "input:pipeline.custom_sfx_audio" if "pipeline.custom_sfx_audio" in input_files else "",
                "seed": int(ov.get("pipeline.seed") or 202601),
            }],
        })

    def _is_trusted_media_path(self, candidate: Path, dest_dir: Path) -> bool:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            return False
        trusted_roots: list[Path] = [dest_dir, self.projects_root]
        store = getattr(self.comfy, "store", None)
        inputs_dir = getattr(store, "inputs_dir", None) if store is not None else None
        if inputs_dir is not None:
            trusted_roots.append(Path(inputs_dir))
        for root in trusted_roots:
            try:
                root_res = root.resolve()
                if resolved == root_res or root_res in resolved.parents:
                    return True
            except OSError:
                continue
        return False

    def _resolve_media_ref(
        self,
        raw_ref: str,
        input_files: dict[str, Path],
        dest_dir: Path,
        fallback_name: str,
        *,
        max_bytes: int = 24 * 1024 * 1024,
    ) -> Path | None:
        ref = str(raw_ref or "").strip()
        if not ref:
            return None
        if ref.startswith("input_id:"):
            asset_id = ref[9:].strip()
            store = getattr(self.comfy, "store", None)
            if asset_id and store is not None:
                try:
                    _fn, fpath = store.input_file(asset_id)
                    if hasattr(store, "touch_inputs"):
                        store.touch_inputs([asset_id])
                    return Path(fpath)
                except (KeyError, FileNotFoundError, ValueError) as exc:
                    raise ValueError("分镜素材已失效，请在分镜工作台重新同步素材") from exc
            raise ValueError("分镜素材已失效，请在分镜工作台重新同步素材")
        if ref.startswith("input:"):
            if ref[6:] not in input_files:
                raise ValueError("分镜素材引用已失效，请在分镜工作台重新同步素材")
            return input_files[ref[6:]]
        if ref in input_files:
            return input_files[ref]
        if ref.startswith("data:"):
            from server.comfyui import _decode_input_b64

            raw = _decode_input_b64(ref, max_bytes)
            out_path = dest_dir / fallback_name
            out_path.write_bytes(raw)
            return out_path
        p = Path(ref)
        if p.is_file() and not p.is_symlink() and self._is_trusted_media_path(p, dest_dir):
            return p
        return None

    def _write_dual_speaker_masks(self, shot_dir: Path, width: int, height: int) -> tuple[Path, Path]:
        from PIL import Image

        w = max(64, int(width))
        h = max(64, int(height))
        half = w // 2
        left_img = Image.new("RGB", (w, h), (0, 0, 0))
        right_img = Image.new("RGB", (w, h), (0, 0, 0))
        white_l = Image.new("RGB", (half, h), (255, 255, 255))
        white_r = Image.new("RGB", (w - half, h), (255, 255, 255))
        left_img.paste(white_l, (0, 0))
        right_img.paste(white_r, (half, 0))
        p_left = shot_dir / "mask_left.png"
        p_right = shot_dir / "mask_right.png"
        left_img.save(p_left, format="PNG")
        right_img.save(p_right, format="PNG")
        return p_left, p_right

    def run(
        self,
        task: Any,
        wf: dict[str, Any],
        req: WorkflowRunRequest,
        resolved_inputs: list[tuple[str, str, Path]],
    ) -> list[dict[str, Any]]:
        """Execute full 6-stage serial full-VRAM 2D Anime / Manga Drama production pipeline."""
        prev_keep = getattr(self, "_active_episode_preferred_keep", None)
        try:
            from server.disk_reclaim import colabone_infer_workflow_keep_set

            self._active_episode_preferred_keep = colabone_infer_workflow_keep_set(
                self.comfy, wf, req
            )
        except Exception:
            self._active_episode_preferred_keep = None
        try:
            return self._run_episode_body(task, wf, req, resolved_inputs)
        finally:
            self._active_episode_preferred_keep = prev_keep

    def _run_episode_body(
        self,
        task: Any,
        wf: dict[str, Any],
        req: WorkflowRunRequest,
        resolved_inputs: list[tuple[str, str, Path]],
    ) -> list[dict[str, Any]]:
        started = time.monotonic()
        hf_token = str(getattr(req, "hf_token", "") or "")
        input_files = {field_key: Path(fpath) for field_key, _fname, fpath in resolved_inputs}
        episode = self._parse_episode_from_request(req, input_files)
        prof = self._runtime_profile(episode.precision_mode)
        custom_nodes = list(wf.get("custom_nodes") or [])

        proj_dir = self.projects_root / episode.project_id
        proj_dir.mkdir(parents=True, exist_ok=True)
        cache_path = proj_dir / "cache_manifest.json"
        cache_manifest: dict[str, dict[str, Any]] = {}
        if cache_path.is_file():
            try:
                cache_manifest = json.loads(cache_path.read_text(encoding="utf-8"))
            except Exception:
                cache_manifest = {}

        ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
        use_nvenc = _probe_ffmpeg_nvenc_h264(ffmpeg_bin)
        env = colabone_sanitized_subprocess_env()

        task.note(
            f"Stage 0/6 预检完成（{len(episode.shots)} 镜 · 精度 {prof['precision_tier']} · "
            f"混合内存卸载={'开启' if prof['hybrid_ram_offload'] else '关闭'}）"
        )

        # Stage 1: Audio-First per-shot TTS synthesis (single & dual-speaker + incremental cache).
        shot_audio_paths: dict[str, Path] = {}
        shot_dual_audio_paths: dict[str, tuple[Path, Path]] = {}
        shot_durations: dict[str, float] = {}
        subtitle_entries: list[dict[str, Any]] = []
        cursor_t = 0.0

        # Free ComfyUI before isolated TTS workers so TTS owns full VRAM cleanly.
        if self.comfy.is_running():
            try:
                self.comfy.free_memory(unload_models=True)
            except Exception:
                pass

        for idx, shot in enumerate(episode.shots):
            task.check()
            shot_dir = proj_dir / "shots" / shot.shot_id
            shot_dir.mkdir(parents=True, exist_ok=True)
            if not shot.dialogues:
                shot_durations[shot.shot_id] = float(shot.duration_seconds)
                cursor_t += shot_durations[shot.shot_id]
                continue

            audio_hash = compute_colabone_anime_stage_hash({
                "stage": "dialogue",
                "dialogues": [d.model_dump() for d in shot.dialogues],
            })
            cached_wav = shot_dir / "dialogue.wav"
            cached_meta = shot_dir / "dialogue_timing.json"
            spk1_wav = shot_dir / "speaker_0.wav"
            spk2_wav = shot_dir / "speaker_1.wav"
            shot_cache = cache_manifest.setdefault(shot.shot_id, {})

            line_timings: list[dict[str, Any]] = []
            if shot_cache.get("audio_hash") == audio_hash and cached_wav.is_file() and cached_meta.is_file():
                dur = _read_wav_duration_seconds(cached_wav)
                try:
                    line_timings = json.loads(cached_meta.read_text(encoding="utf-8"))
                except Exception:
                    line_timings = []
                if spk1_wav.is_file() and spk2_wav.is_file():
                    shot_dual_audio_paths[shot.shot_id] = (spk1_wav, spk2_wav)
                task.note(f"Stage 1/6 配音缓存命中：分镜 {shot.shot_id}（{dur:.1f}s）")
            else:
                task.note(f"Stage 1/6 正在合成分镜 {idx + 1}/{len(episode.shots)} 角色配音")
                line_wavs: list[tuple[Any, Path, float]] = []
                for didx, line in enumerate(shot.dialogues):
                    task.check()
                    eng_id = line.tts_engine or "indextts2"
                    ref_aud = self._resolve_media_ref(
                        line.voice_ref_audio, input_files, shot_dir, f"voice_ref_{didx}.wav"
                    )
                    emo_aud = self._resolve_media_ref(
                        line.emotion_ref_audio, input_files, shot_dir, f"emo_ref_{didx}.wav"
                    )
                    tts_out = self.tts.synthesize(
                        task,
                        engine_id=eng_id,
                        script_text=line.text_primary,
                        work_dir=shot_dir / f"tts_line_{didx}",
                        ref_audio_path=ref_aud,
                        ref_text=line.voice_ref_text,
                        voice_prompt=line.voice_prompt,
                        emotion_ref_path=emo_aud,
                        emotion_prompt=line.emotion_prompt,
                        hf_token=hf_token,
                        voice_preset=line.voice_preset or "anime_zh_shonen",
                        target_sr=48000,
                    )
                    out_audio = Path(tts_out["audio_path"])
                    l_dur = float(tts_out.get("duration") or _read_wav_duration_seconds(out_audio))
                    line_wavs.append((line, out_audio, l_dur))

                if len(line_wavs) == 1:
                    line0, wav0, d0 = line_wavs[0]
                    shutil.copy2(wav0, cached_wav)
                    dur = d0
                    line_timings = [{
                        "offset": 0.0,
                        "duration": d0,
                        "speaker": line0.speaker_name or line0.speaker_id,
                        "text_primary": line0.text_primary,
                        "text_secondary": line0.text_secondary,
                        "language": line0.language,
                    }]
                else:
                    # Sequential alternating dialogue with 0.25s natural turn gap + aligned dual speaker tracks.
                    pause = 0.25
                    offset = 0.0
                    for i, (ln, _wp, ld) in enumerate(line_wavs):
                        line_timings.append({
                            "offset": offset,
                            "duration": ld,
                            "speaker": ln.speaker_name or ln.speaker_id,
                            "text_primary": ln.text_primary,
                            "text_secondary": ln.text_secondary,
                            "language": ln.language,
                        })
                        offset += ld
                        if i < len(line_wavs) - 1:
                            offset += pause
                    cmd = build_colabone_anime_dialogue_concat_cmd(
                        ffmpeg_bin=ffmpeg_bin,
                        wav_paths=[wp for _, wp, _ in line_wavs],
                        out_wav=cached_wav,
                        pause_seconds=pause,
                    )
                    subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, env=env)
                    dur = _read_wav_duration_seconds(cached_wav)

                    # Build aligned dual-speaker stems (speaker 0 vs speaker 1) for InfiniteTalk-Multi,
                    # supporting 2, 3, or more alternating turns by placing each line at its exact turn offset.
                    spk_buckets: list[list[tuple[Path, int]]] = [[], []]
                    spk_order: list[str] = []
                    turn_cursor = 0.0
                    for idx_l, (ln, wp, ld) in enumerate(line_wavs):
                        sk = str(ln.speaker_id or ln.speaker_name or f"spk_{idx_l % 2}").strip()
                        if sk not in spk_order:
                            spk_order.append(sk)
                        bucket_idx = 0 if spk_order.index(sk) % 2 == 0 else 1
                        if len(spk_order) == 1 and idx_l % 2 == 1:
                            bucket_idx = 1
                        spk_buckets[bucket_idx].append((wp, max(0, int(round(turn_cursor * 1000)))))
                        turn_cursor += ld + pause
                    for b_idx, out_spk_wav in enumerate((spk1_wav, spk2_wav)):
                        entries_b = spk_buckets[b_idx]
                        if not entries_b:
                            subprocess.run(
                                [
                                    ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                                    "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={dur:.3f}",
                                    "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_spk_wav),
                                ],
                                check=True, stdin=subprocess.DEVNULL, env=env,
                            )
                        elif len(entries_b) == 1:
                            wp0, dms0 = entries_b[0]
                            delay_f = f"adelay={dms0}|{dms0}," if dms0 > 0 else ""
                            subprocess.run(
                                [
                                    ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                                    "-i", str(wp0),
                                    "-af", f"aformat=sample_rates=48000:channel_layouts=stereo,{delay_f}apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}",
                                    "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_spk_wav),
                                ],
                                check=True, stdin=subprocess.DEVNULL, env=env,
                            )
                        else:
                            scmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
                            sf_parts: list[str] = []
                            slbls: list[str] = []
                            for si, (wpi, dmsi) in enumerate(entries_b):
                                scmd.extend(["-i", str(wpi)])
                                df = f"adelay={dmsi}|{dmsi}," if dmsi > 0 else ""
                                sf_parts.append(
                                    f"[{si}:a]aformat=sample_rates=48000:channel_layouts=stereo,{df}apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}[t{si}]"
                                )
                                slbls.append(f"[t{si}]")
                            sf_parts.append(f"{''.join(slbls)}amix=inputs={len(slbls)}:duration=first:normalize=0[sout]")
                            scmd.extend(["-filter_complex", ";".join(sf_parts), "-map", "[sout]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_spk_wav)])
                            subprocess.run(scmd, check=True, stdin=subprocess.DEVNULL, env=env)
                    shot_dual_audio_paths[shot.shot_id] = (spk1_wav, spk2_wav)

                atomic_json(cached_meta, line_timings)
                shot_cache["audio_hash"] = audio_hash
                atomic_json(cache_path, cache_manifest)

            padded_dur = max(2.0, dur + 0.40)
            shot_audio_paths[shot.shot_id] = cached_wav
            shot_durations[shot.shot_id] = padded_dur
            for lt in line_timings:
                st_t = cursor_t + float(lt.get("offset") or 0.12)
                ed_t = st_t + float(lt.get("duration") or dur)
                subtitle_entries.append({
                    "start": st_t,
                    "end": ed_t,
                    "speaker": str(lt.get("speaker") or ""),
                    "text_primary": str(lt.get("text_primary") or ""),
                    "text_secondary": str(lt.get("text_secondary") or ""),
                    "language": str(lt.get("language") or "zh"),
                })
            cursor_t += padded_dur

        # Stage 2: Ensure 2D Keyframes (reuse user-approved keyframes when present).
        shot_keyframes: dict[str, Path] = {}
        shot_videos: dict[str, Path] = {}

        for idx, shot in enumerate(episode.shots):
            task.check()
            shot_dir = proj_dir / "shots" / shot.shot_id
            kf_path = shot_dir / "start.png"
            existing_kf = self._resolve_media_ref(
                shot.start_keyframe, input_files, shot_dir, "approved_start.png"
            )
            if existing_kf is not None and existing_kf.is_file():
                if existing_kf != kf_path:
                    shutil.copy2(existing_kf, kf_path)
                shot_cache = cache_manifest.setdefault(shot.shot_id, {})
                shot_cache["keyframe_hash"] = "approved:" + hashlib.sha256(kf_path.read_bytes()).hexdigest()
                atomic_json(cache_path, cache_manifest)
                shot_keyframes[shot.shot_id] = kf_path
                continue
            kf_hash = compute_colabone_anime_stage_hash({
                "stage": "keyframe",
                "prompt": shot.visual_prompt,
                "cast": shot.cast_images,
                "scene": shot.scene_image,
                "style": episode.anime_style,
                "aspect": episode.aspect_ratio,
                "engine": episode.keyframe_engine,
                "seed": shot.seed,
            })
            shot_cache = cache_manifest.setdefault(shot.shot_id, {})
            if shot_cache.get("keyframe_hash") == kf_hash and kf_path.is_file():
                shot_keyframes[shot.shot_id] = kf_path
                continue

            task.note(f"Stage 2/6 正在生成分镜 {idx + 1}/{len(episode.shots)} 2D 关键帧")
            ref_paths: list[Path] = []
            for ridx, raw_ref in enumerate([*shot.cast_images, *([shot.scene_image] if shot.scene_image else [])][:12], start=1):
                rp = self._resolve_media_ref(raw_ref, input_files, shot_dir, f"ref_{ridx}.png")
                if rp is not None and rp.is_file():
                    ref_paths.append(rp)

            raw_kf_engine = str(episode.keyframe_engine or "qwen21").strip().lower()
            norm_kf_engine = (
                "minimax_h3"
                if raw_kf_engine in ("minimax_h3", "colab_minimax_h3")
                else "flux2"
                if raw_kf_engine in ("flux2", "colab_flux2")
                else "qwen21"
            )
            eff_kf_engine = norm_kf_engine if (norm_kf_engine != "minimax_h3" or ref_paths) else "qwen21"
            if eff_kf_engine == "minimax_h3":
                kf_keys = (
                    ["minimax_dit_bf16", "minimax_clip_int8", "minimax_vae"]
                    if prof["precision_tier"] == "bf16"
                    else ["minimax_dit_int8", "minimax_clip_nvfp4", "minimax_vae"]
                )
                kf_stub = self._ensure_stage_ready(
                    task, kf_keys, custom_nodes=custom_nodes, hf_token=hf_token, stub_id="anime-stage-kf-minimax"
                )
            elif eff_kf_engine == "flux2":
                _, f_models, _ = resolve_colabone_model_gen_models(
                    "colab_flux2",
                    precision_mode="bf16" if prof["precision_tier"] == "bf16" else "auto",
                )
                kf_stub = self._ensure_stage_ready(
                    task, extra_models=f_models, custom_nodes=custom_nodes, hf_token=hf_token, stub_id="anime-stage-kf-flux2"
                )
            else:
                _, q_models, _ = resolve_colabone_model_gen_models(
                    "colab_qwen21",
                    precision_mode="bf16" if prof["precision_tier"] == "bf16" else "int8",
                )
                kf_stub = self._ensure_stage_ready(
                    task, extra_models=q_models, custom_nodes=custom_nodes, hf_token=hf_token, stub_id="anime-stage-kf-qwen21"
                )

            refs: list[str] = []
            for ridx, rp in enumerate(ref_paths, start=1):
                refs.append(self._upload_local_file_to_comfy(rp, f"{shot.shot_id}_ref_{ridx}.png", shot_dir, is_image=True))

            graph = build_anime_keyframe_graph(
                prompt_text=shot.visual_prompt,
                anime_style=episode.anime_style,
                aspect_ratio=episode.aspect_ratio,
                engine=eff_kf_engine,
                reference_images=refs,
                precision_tier=prof["precision_tier"],
                seed=shot.seed,
                filename_prefix=f"colabone_kf_{shot.shot_id}",
            )
            outs = self.comfy._execute_single_prompt(
                task, kf_stub, graph, segment_label=f"分镜关键帧 {idx + 1}/{len(episode.shots)}", save_to_store=False, output_dir=shot_dir
            )
            if not outs:
                raise RuntimeError(f"分镜 {shot.shot_id} 关键帧生成失败")
            shutil.copy2(outs[0]["path"], kf_path)
            shot_keyframes[shot.shot_id] = kf_path
            shot_cache["keyframe_hash"] = kf_hash
            atomic_json(cache_path, cache_manifest)

        # Stage 3 & 4: Shot-Routed Video Rendering + 2D Upscaling (with incremental shot cache).
        for idx, shot in enumerate(episode.shots):
            task.check()
            shot_dir = proj_dir / "shots" / shot.shot_id
            final_shot_mp4 = shot_dir / "shot_final.mp4"
            dur = shot_durations[shot.shot_id]
            engine_choice = resolve_colabone_anime_shot_engine(
                shot.shot_type,
                episode.video_engine,
                shot.video_engine_override,
                dialogue_count=len(shot.dialogues),
            )
            end_kf_p = self._resolve_media_ref(shot.end_keyframe, input_files, shot_dir, "approved_end.png")
            end_kf_hash = (
                hashlib.sha256(end_kf_p.read_bytes()).hexdigest()
                if (end_kf_p is not None and end_kf_p.is_file())
                else ""
            )
            vid_hash = compute_colabone_anime_stage_hash({
                "stage": "video",
                "engine": engine_choice,
                "kf_hash": cache_manifest.get(shot.shot_id, {}).get("keyframe_hash", ""),
                "end_kf_hash": end_kf_hash,
                "audio_hash": cache_manifest.get(shot.shot_id, {}).get("audio_hash", ""),
                "prompt": shot.visual_prompt,
                "camera_motion": shot.camera_motion,
                "anime_style": episode.anime_style,
                "aspect_ratio": episode.aspect_ratio,
                "dur": round(dur, 2),
                "upscale": episode.upscale_mode,
                "seed": shot.seed,
            })
            shot_cache = cache_manifest.setdefault(shot.shot_id, {})
            if shot_cache.get("video_hash") == vid_hash and final_shot_mp4.is_file():
                task.note(f"Stage 3/6 视频缓存命中：分镜 {shot.shot_id}（跳过重渲）")
                shot_videos[shot.shot_id] = final_shot_mp4
                continue

            kf_path = shot_keyframes[shot.shot_id]
            if engine_choice == "parallax_25d":
                task.note(f"Stage 3/6 正在渲染分镜 {idx + 1}/{len(episode.shots)}（2.5D 轻动态视差）")
                fg_rgba: Path | None = None
                try:
                    rmbg_keys = (
                        ["rmbg3_dit_bf16", "rmbg3_clip_bf16", "rmbg3_vae"]
                        if prof["precision_tier"] == "bf16"
                        else ["rmbg3_dit_int8", "rmbg3_clip_int8", "rmbg3_vae"]
                    )
                    rmbg_stub = self._ensure_stage_ready(
                        task, rmbg_keys, custom_nodes=custom_nodes, hf_token=hf_token, stub_id="anime-stage-rmbg3"
                    )
                    up_kf = self._upload_local_file_to_comfy(kf_path, f"{shot.shot_id}_rmbg.png", shot_dir, is_image=True)
                    rmbg_graph = build_rmbg3_garment_matte_prompt(
                        up_kf,
                        rmbg3_dit=Path(COLABONE_FASHION_MODEL_FILES[rmbg_keys[0]]["path"]).name,
                        rmbg3_clip=Path(COLABONE_FASHION_MODEL_FILES[rmbg_keys[1]]["path"]).name,
                        rmbg3_vae=Path(COLABONE_FASHION_MODEL_FILES[rmbg_keys[2]]["path"]).name,
                        garment_notes="Isolate the foreground 2D anime character cleanly with transparent background.",
                        seed=shot.seed,
                    )
                    rmbg_outs = self.comfy._execute_single_prompt(
                        task, rmbg_stub, rmbg_graph, segment_label=f"2.5D 抠图 {idx + 1}/{len(episode.shots)}", save_to_store=False, output_dir=shot_dir
                    )
                    if rmbg_outs:
                        fg_rgba = build_colabone_rgba_cutout_from_matte(
                            kf_path,
                            Path(rmbg_outs[0]["path"]),
                            shot_dir / "fg_rgba.png",
                        )
                except Exception:
                    fg_rgba = None

                cmd = build_colabone_25d_parallax_ffmpeg_cmd(
                    ffmpeg_bin=ffmpeg_bin,
                    bg_image=kf_path,
                    fg_rgba_image=fg_rgba,
                    out_mp4=final_shot_mp4,
                    duration_seconds=dur,
                    aspect_ratio=episode.aspect_ratio,
                    fps=episode.target_fps,
                    camera_motion=shot.camera_motion,
                    use_nvenc=use_nvenc,
                )
                subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, env=env)
            else:
                task.note(f"Stage 3/6 正在渲染分镜 {idx + 1}/{len(episode.shots)}（引擎：{engine_choice}）")
                n_frames = max(25, int(round(dur * episode.target_fps)) + 1)

                if engine_choice == "infinitetalk_multi" and shot.shot_id in shot_dual_audio_paths:
                    v_stub = self._ensure_stage_ready(
                        task,
                        [
                            "infinitetalk_multi_fp8",
                            "wan21_i2v_14b_fp8",
                            "wav2vec2_cn_fp16",
                            "wan21_umt5_fp8",
                            "wan21_vae_bf16",
                            "wan21_lightx2v_lora",
                            "wan21_clip_vision_h",
                        ],
                        custom_nodes=custom_nodes,
                        node_patches=[
                            {
                                "node_name": "ComfyUI-WanVideoWrapper",
                                "kind": "wav2vec2_hidden_states_hook",
                            }
                        ],
                        hf_token=hf_token,
                        stub_id="anime-stage-infinitetalk-multi",
                    )
                    up_kf = self._upload_local_file_to_comfy(kf_path, f"{shot.shot_id}_start.png", shot_dir, is_image=True)
                    a1_p, a2_p = shot_dual_audio_paths[shot.shot_id]
                    up_a1 = self._upload_local_file_to_comfy(a1_p, f"{shot.shot_id}_spk0.wav", shot_dir, is_image=False)
                    up_a2 = self._upload_local_file_to_comfy(a2_p, f"{shot.shot_id}_spk1.wav", shot_dir, is_image=False)
                    rw, rh = anime_render_dimensions(episode.aspect_ratio, for_keyframe=False)
                    m1_p, m2_p = self._write_dual_speaker_masks(shot_dir, rw, rh)
                    up_m1 = self._upload_local_file_to_comfy(m1_p, f"{shot.shot_id}_m1.png", shot_dir, is_image=True)
                    up_m2 = self._upload_local_file_to_comfy(m2_p, f"{shot.shot_id}_m2.png", shot_dir, is_image=True)
                    v_graph = build_infinitetalk_multi_graph(
                        ref_image=up_kf,
                        audio_file_1=up_a1,
                        audio_file_2=up_a2,
                        mask_1_image=up_m1,
                        mask_2_image=up_m2,
                        prompt_text=shot.visual_prompt,
                        anime_style=episode.anime_style,
                        aspect_ratio=episode.aspect_ratio,
                        num_frames=n_frames,
                        fps=episode.target_fps,
                        runtime_profile=prof,
                        seed=shot.seed,
                        filename_prefix=f"colabone_dual_{shot.shot_id}",
                    )
                elif engine_choice in ("wan22_s2v", "infinitetalk_single") and shot.shot_id in shot_audio_paths:
                    s2v_key = "wan22_s2v_bf16" if prof["precision_tier"] == "bf16" else "wan22_s2v_fp8"
                    umt5_key = "wan22_umt5_fp16" if (prof["precision_tier"] == "bf16" and prof["clip_device"] != "cpu") else "wan22_umt5_fp8"
                    v_stub = self._ensure_stage_ready(
                        task, [s2v_key, umt5_key, "wan21_vae", "wan22_wav2vec2"], custom_nodes=custom_nodes, hf_token=hf_token, stub_id="anime-stage-s2v"
                    )
                    up_kf = self._upload_local_file_to_comfy(kf_path, f"{shot.shot_id}_start.png", shot_dir, is_image=True)
                    up_aud = self._upload_local_file_to_comfy(shot_audio_paths[shot.shot_id], f"{shot.shot_id}_dlg.wav", shot_dir, is_image=False)
                    v_graph = build_wan22_s2v_graph(
                        ref_image=up_kf,
                        audio_file=up_aud,
                        prompt_text=shot.visual_prompt,
                        anime_style=episode.anime_style,
                        aspect_ratio=episode.aspect_ratio,
                        num_frames=n_frames,
                        fps=episode.target_fps,
                        runtime_profile=prof,
                        seed=shot.seed,
                        filename_prefix=f"colabone_s2v_{shot.shot_id}",
                    )
                elif engine_choice == "ltx23":
                    dit_key = "ltx23_dit_bf16" if prof["precision_tier"] == "bf16" else ("ltx23_dit_fp8" if prof["vram_mib"] >= 36000 else "ltx23_dit_int8")
                    v_stub = self._ensure_stage_ready(
                        task,
                        [dit_key, "ltx23_text_proj", "ltx23_gemma3_fp8", "ltx23_video_vae", "ltx23_audio_vae", "ltx23_ic_lora"],
                        custom_nodes=custom_nodes,
                        hf_token=hf_token,
                        stub_id="anime-stage-ltx23",
                    )
                    up_kf = self._upload_local_file_to_comfy(kf_path, f"{shot.shot_id}_start.png", shot_dir, is_image=True)
                    up_aud = self._upload_local_file_to_comfy(shot_audio_paths[shot.shot_id], f"{shot.shot_id}_ltx.wav", shot_dir, is_image=False) if shot.shot_id in shot_audio_paths else ""
                    v_graph = build_ltx23_ia2v_graph(
                        start_image=up_kf,
                        prompt_text=shot.visual_prompt,
                        anime_style=episode.anime_style,
                        aspect_ratio=episode.aspect_ratio,
                        audio_file=up_aud,
                        num_frames=n_frames,
                        fps=episode.target_fps,
                        runtime_profile=prof,
                        seed=shot.seed,
                        filename_prefix=f"colabone_ltx23_{shot.shot_id}",
                    )
                else:
                    use_anisora = engine_choice != "wan22_flf2v"
                    umt5_key = (
                        "wan22_umt5_fp16"
                        if (prof["precision_tier"] == "bf16" and prof["clip_device"] != "cpu")
                        else "wan22_umt5_fp8"
                    )
                    if use_anisora:
                        req_keys = ["anisora_v32_high_fp8", "anisora_v32_low_fp8", umt5_key, "wan21_vae"]
                    else:
                        h_k = "wan22_i2v_high_fp16" if prof["precision_tier"] == "bf16" else "wan22_i2v_high_fp8"
                        l_k = "wan22_i2v_low_fp16" if prof["precision_tier"] == "bf16" else "wan22_i2v_low_fp8"
                        req_keys = [h_k, l_k, "wan22_lightx2v_high_lora", "wan22_lightx2v_low_lora", umt5_key, "wan21_vae"]
                    v_stub = self._ensure_stage_ready(
                        task, req_keys, custom_nodes=custom_nodes, hf_token=hf_token, stub_id="anime-stage-wan"
                    )
                    up_kf = self._upload_local_file_to_comfy(kf_path, f"{shot.shot_id}_start.png", shot_dir, is_image=True)
                    up_end = self._upload_local_file_to_comfy(end_kf_p, f"{shot.shot_id}_end.png", shot_dir, is_image=True) if (end_kf_p is not None and end_kf_p.is_file()) else ""
                    v_graph = build_anisora_v32_or_wan22_i2v_graph(
                        start_image=up_kf,
                        end_image=up_end,
                        prompt_text=shot.visual_prompt,
                        anime_style=episode.anime_style,
                        aspect_ratio=episode.aspect_ratio,
                        num_frames=n_frames,
                        fps=episode.target_fps,
                        use_anisora=use_anisora,
                        runtime_profile=prof,
                        deflicker=episode.deflicker_enabled,
                        seed=shot.seed,
                        filename_prefix=f"colabone_vid_{shot.shot_id}",
                    )

                v_outs = self.comfy._execute_single_prompt(
                    task, v_stub, v_graph, segment_label=f"分镜视频 {idx + 1}/{len(episode.shots)}", save_to_store=False, output_dir=shot_dir
                )
                if not v_outs:
                    raise RuntimeError(f"分镜 {shot.shot_id} 视频生成未返回 MP4")
                raw_mp4 = shot_dir / "raw.mp4"
                shutil.copy2(v_outs[0]["path"], raw_mp4)

                # Stage 4: 2D Upscaling (2x-AnimeSharpV4 line-preserving or FlashVSR+ diffusion upscale)
                if episode.upscale_mode == "flashvsr_plus":
                    upscaled_ok = False
                    try:
                        avatar_engines = self.comfy.digital_human.get_avatar_engines()
                        if avatar_engines is not None and callable(getattr(avatar_engines, "run_diffusion_vsr", None)):
                            try:
                                self.comfy.free_memory(unload_models=True)
                            except Exception:
                                pass
                            vsr_paths = avatar_engines.ensure_vsr_ready(
                                task, engine="flashvsr_plus", hf_token=hf_token
                            )
                            rw, rh = anime_render_dimensions(episode.aspect_ratio, for_keyframe=False)
                            tw, th = anime_final_dimensions(episode.aspect_ratio)
                            vsr_out = shot_dir / "vsr_flash.mkv"
                            vsr_cfg: dict[str, Any] = {
                                "engine": "flashvsr_plus",
                                "work_dir": str(shot_dir),
                                "input_video_path": str(raw_mp4),
                                "output_video_path": str(vsr_out),
                                "output_manifest_path": str(shot_dir / "vsr_manifest.json"),
                                "source_width": rw,
                                "source_height": rh,
                                "target_width": tw,
                                "target_height": th,
                                "fps": int(episode.target_fps),
                                "exact_frames": n_frames,
                                "seed": int(shot.seed),
                                "color_correction": "lab",
                                "ffmpeg_bin": ffmpeg_bin,
                                "attention_mode": "auto",
                                "compile_dit": "auto",
                                "compile_vae": "auto",
                                "output_format": "auto",
                                "batch_size": "auto",
                                "vram_mib": prof["vram_mib"],
                            }
                            if isinstance(vsr_paths, dict):
                                if vsr_paths.get("repo_dir"):
                                    vsr_cfg["repo_dir"] = str(vsr_paths["repo_dir"])
                                if vsr_paths.get("weights_dir"):
                                    vsr_cfg["weights_dir"] = str(vsr_paths["weights_dir"])
                                if vsr_paths.get("python"):
                                    vsr_cfg["python_bin"] = str(vsr_paths["python"])
                            vsr_res = avatar_engines.run_diffusion_vsr(
                                task, config=vsr_cfg, runtime_paths=vsr_paths, work_dir=shot_dir
                            )
                            cand = Path(
                                (vsr_res or {}).get("output_video_path")
                                or (vsr_res or {}).get("output_path")
                                or str(vsr_out)
                            )
                            if cand.is_file() and cand.stat().st_size > 0:
                                subprocess.run(
                                    [
                                        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                                        "-i", str(cand), "-pix_fmt", "yuv420p",
                                        *_build_h264_encode_args(16, use_nvenc=use_nvenc),
                                        "-an", str(final_shot_mp4),
                                    ],
                                    check=True, stdin=subprocess.DEVNULL, env=env,
                                )
                                upscaled_ok = True
                    except Exception:
                        upscaled_ok = False
                    if not upscaled_ok:
                        up_stub = self._ensure_stage_ready(
                            task, ["anime_upscale_2x_sharp"], custom_nodes=custom_nodes, hf_token=hf_token, stub_id="anime-stage-up2x"
                        )
                        up_raw_vid = self._upload_local_file_to_comfy(raw_mp4, f"{shot.shot_id}_raw.mp4", shot_dir, is_image=False)
                        up_graph = build_anime_upscale_2x_graph(
                            video_path_input=up_raw_vid,
                            fps=episode.target_fps,
                            filename_prefix=f"colabone_up_{shot.shot_id}",
                        )
                        up_outs = self.comfy._execute_single_prompt(
                            task, up_stub, up_graph, segment_label=f"2D 线条超分 {idx + 1}/{len(episode.shots)}", save_to_store=False, output_dir=shot_dir
                        )
                        shutil.copy2(up_outs[0]["path"] if up_outs else raw_mp4, final_shot_mp4)
                elif episode.upscale_mode == "anime_2x_sharp":
                    up_stub = self._ensure_stage_ready(
                        task, ["anime_upscale_2x_sharp"], custom_nodes=custom_nodes, hf_token=hf_token, stub_id="anime-stage-up2x"
                    )
                    up_raw_vid = self._upload_local_file_to_comfy(raw_mp4, f"{shot.shot_id}_raw.mp4", shot_dir, is_image=False)
                    up_graph = build_anime_upscale_2x_graph(
                        video_path_input=up_raw_vid,
                        fps=episode.target_fps,
                        filename_prefix=f"colabone_up_{shot.shot_id}",
                    )
                    up_outs = self.comfy._execute_single_prompt(
                        task, up_stub, up_graph, segment_label=f"2D 线条超分 {idx + 1}/{len(episode.shots)}", save_to_store=False, output_dir=shot_dir
                    )
                    shutil.copy2(up_outs[0]["path"] if up_outs else raw_mp4, final_shot_mp4)
                else:
                    shutil.copy2(raw_mp4, final_shot_mp4)

            shot_videos[shot.shot_id] = final_shot_mp4
            shot_cache["video_hash"] = vid_hash
            atomic_json(cache_path, cache_manifest)

        # Stage 5: Scene-continuous BGM (multi-scene ACE-Step 1.5 transcoded cleanly to 48kHz PCM WAV) + Foley SFX.
        total_dur = sum(shot_durations[s.shot_id] for s in episode.shots)
        bgm_master = self._build_episode_bgm_master(
            task=task,
            episode=episode,
            shot_durations=shot_durations,
            proj_dir=proj_dir,
            cache_path=cache_path,
            cache_manifest=cache_manifest,
            custom_nodes=custom_nodes,
            hf_token=hf_token,
            ffmpeg_bin=ffmpeg_bin,
            env=env,
            input_files=input_files,
        )

        # Free ComfyUI before isolated V2A Foley worker.
        sfx_eff = resolve_colabone_sfx_engine(episode.sfx_engine, prof["vram_mib"])
        foley_jobs: list[dict[str, Any]] = []
        foley_pending_hashes: dict[str, str] = {}
        for shot in episode.shots:
            s_dir = proj_dir / "shots" / shot.shot_id
            s_wav = s_dir / "foley.wav"
            shot_cache = cache_manifest.setdefault(shot.shot_id, {})
            f_prompt = shot.sfx_prompt or shot.visual_prompt[:240]
            foley_hash = compute_colabone_anime_stage_hash({
                "stage": "foley",
                "engine": sfx_eff,
                "prompt": f_prompt,
                "video_hash": shot_cache.get("video_hash", ""),
                "dur": round(shot_durations[shot.shot_id], 2),
                "seed": shot.seed,
            })
            if sfx_eff != "off" and not (shot_cache.get("foley_hash") == foley_hash and s_wav.is_file()):
                foley_jobs.append({
                    "shot_id": shot.shot_id,
                    "video_path": str(shot_videos[shot.shot_id]),
                    "prompt": f_prompt,
                    "duration_seconds": shot_durations[shot.shot_id],
                    "output_wav": str(s_wav),
                    "seed": shot.seed,
                })
                foley_pending_hashes[shot.shot_id] = foley_hash
        if foley_jobs and sfx_eff != "off":
            try:
                self.comfy.free_memory(unload_models=True)
            except Exception:
                pass
            task.note(f"Stage 5/6 正在运行隔离拟音引擎（{sfx_eff} · 共 {len(foley_jobs)} 镜）")
            self.sfx.run_foley_jobs(task, sfx_eff, foley_jobs, hf_token=hf_token, vram_mib=prof["vram_mib"])
            for j in foley_jobs:
                sid = str(j["shot_id"])
                if Path(j["output_wav"]).is_file():
                    cache_manifest.setdefault(sid, {})["foley_hash"] = foley_pending_hashes[sid]
            atomic_json(cache_path, cache_manifest)

        # Stage 6: Assemble dialogue track, SFX track (Foley + procedural cues + custom), 4-track ducking mix & bilingual ASS burn-in.
        task.note("Stage 6/6 正在执行四轨自动闪避混音、双语 ASS 字幕烧录与成片封装")
        out_dir = proj_dir / "output"
        out_dir.mkdir(parents=True, exist_ok=True)

        raw_video_concat = out_dir / "episode_video_only.mp4"
        w_out, h_out = anime_final_dimensions(episode.aspect_ratio)
        enc_args = _build_h264_encode_args(16, use_nvenc=use_nvenc)

        video_concat_cmd = build_colabone_anime_video_concat_cmd(
            ffmpeg_bin=ffmpeg_bin,
            shot_clips=[(shot_videos[s.shot_id], shot_durations[s.shot_id]) for s in episode.shots],
            out_mp4=raw_video_concat,
            width=w_out,
            height=h_out,
            target_fps=episode.target_fps,
            deflicker_enabled=episode.deflicker_enabled,
            use_nvenc=use_nvenc,
        )
        subprocess.run(
            video_concat_cmd,
            check=True,
            stdin=subprocess.DEVNULL,
            env=env,
        )

        # Assemble master stems.
        dlg_stem = self._concat_shot_audio_stem(ffmpeg_bin, env, episode, shot_durations, lambda s: shot_audio_paths.get(s.shot_id), out_dir / "stem_dialogue.wav")
        sfx_stem = self._assemble_sfx_stem(
            ffmpeg_bin,
            env,
            episode,
            shot_durations,
            proj_dir,
            out_dir / "stem_sfx.wav",
            input_files=input_files,
            include_foley=(sfx_eff != "off"),
        )
        master_wav = out_dir / "master_audio.wav"
        mix_cmd = build_colabone_anime_mix_cmd(
            ffmpeg_bin=ffmpeg_bin,
            dialogue_wav=dlg_stem,
            sfx_wav=sfx_stem,
            bgm_wav=bgm_master,
            out_master_wav=master_wav,
            total_duration=total_dur,
        )
        subprocess.run(mix_cmd, check=True, stdin=subprocess.DEVNULL, env=env)

        ass_path = out_dir / "subtitles.ass"
        ass_text = build_colabone_bilingual_ass(
            subtitle_entries,
            aspect_ratio=episode.aspect_ratio,
            subtitle_mode=episode.subtitle_mode,
        )
        ass_path.write_text(ass_text, encoding="utf-8")

        final_mp4 = out_dir / f"anime_episode_{episode.project_id}.mp4"
        mux_cmd = [
            ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw_video_concat),
            "-i", str(master_wav),
        ]
        if episode.subtitle_burn_in and episode.subtitle_mode != "none" and subtitle_entries:
            fonts_dir = self._resolve_subtitle_fonts_dir(task, out_dir)
            vf_ass = build_colabone_ass_burn_vf(ass_path, fonts_dir)
            mux_cmd.extend(["-vf", vf_ass, *enc_args, "-pix_fmt", "yuv420p"])
        else:
            mux_cmd.extend(["-c:v", "copy"])
        mux_cmd.extend([
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            "-shortest", "-movflags", "+faststart", str(final_mp4),
        ])
        subprocess.run(mux_cmd, check=True, stdin=subprocess.DEVNULL, env=env)

        elapsed = max(0.1, time.monotonic() - started)
        outputs: list[dict[str, Any]] = []
        outputs.append(
            self.comfy.store.save_output_file(
                src_path=final_mp4,
                workflow_id=wf["id"],
                workflow_name=wf["name"],
                filename=final_mp4.name,
                elapsed=elapsed,
                task_id=task.id,
                run_config={
                    "pipeline": "anime_drama",
                    "project_id": episode.project_id,
                    "anime_style": episode.anime_style,
                    "aspect_ratio": episode.aspect_ratio,
                    "shots": len(episode.shots),
                    "precision_tier": prof["precision_tier"],
                    "hybrid_ram_offload": prof["hybrid_ram_offload"],
                },
            )
        )

        # Publish separated stems & per-shot clips into the same task album for 1-click ZIP export.
        if episode.export_stems_pack:
            for stem_p in (dlg_stem, sfx_stem, bgm_master):
                if stem_p is not None and stem_p.is_file() and stem_p.stat().st_size > 44:
                    outputs.append(
                        self.comfy.store.save_output_file(
                            src_path=stem_p,
                            workflow_id=wf["id"],
                            workflow_name=wf["name"],
                            filename=stem_p.name,
                            elapsed=elapsed,
                            task_id=task.id,
                        )
                    )
            if len(episode.shots) > 1:
                for shot in episode.shots:
                    sp = shot_videos.get(shot.shot_id)
                    if sp is not None and sp.is_file():
                        outputs.append(
                            self.comfy.store.save_output_file(
                                src_path=sp,
                                workflow_id=wf["id"],
                                workflow_name=wf["name"],
                                filename=f"{shot.shot_id}.mp4",
                                elapsed=elapsed,
                                task_id=task.id,
                            )
                        )

        task.note(f"2D 动漫成片完成（{len(episode.shots)} 镜 · 耗时 {format_colabone_duration_zh(elapsed)}）")
        return outputs

    def _build_episode_bgm_master(
        self,
        *,
        task: Any,
        episode: ColabOneAnimeEpisodeSpec,
        shot_durations: dict[str, float],
        proj_dir: Path,
        cache_path: Path,
        cache_manifest: dict[str, dict[str, Any]],
        custom_nodes: list[dict[str, Any]],
        hf_token: str,
        ffmpeg_bin: str,
        env: dict[str, str],
        input_files: dict[str, Path],
    ) -> Path | None:
        """Synthesize/resolve continuous BGM per scene (transcoding SaveAudio FLAC to 48kHz PCM WAV)."""
        if not episode.scenes:
            return None
        scene_by_id = {sc.scene_id: sc for sc in episode.scenes}
        default_scene = episode.scenes[0]

        # Group consecutive shots sharing a scene_id into continuous music blocks.
        blocks: list[tuple[Any, float]] = []
        for shot in episode.shots:
            sc = scene_by_id.get(shot.scene_id, default_scene)
            dur = float(shot_durations[shot.shot_id])
            if blocks and blocks[-1][0].scene_id == sc.scene_id:
                blocks[-1] = (sc, blocks[-1][1] + dur)
            else:
                blocks.append((sc, dur))

        seg_paths: list[tuple[Path | None, float]] = []
        has_any_bgm = False
        for b_idx, (sc, seg_dur) in enumerate(blocks):
            task.check()
            if sc.bgm_mode == "ace_step_1_5":
                bgm_wav = proj_dir / f"bgm_{sc.scene_id}_{b_idx}.wav"
                bgm_hash = compute_colabone_anime_stage_hash({
                    "stage": "bgm",
                    "prompt": sc.bgm_prompt,
                    "bpm": sc.bgm_bpm,
                    "dur": round(seg_dur, 1),
                    "seed": sc.bgm_seed,
                })
                sc_cache = cache_manifest.setdefault(f"__scene_{sc.scene_id}_{b_idx}", {})
                if sc_cache.get("bgm_hash") == bgm_hash and bgm_wav.is_file():
                    seg_paths.append((bgm_wav, seg_dur))
                    has_any_bgm = True
                    continue
                task.note(f"Stage 5/6 正在使用 ACE-Step v1.5 生成场景 {sc.title or sc.scene_id} 连续纯音乐 BGM")
                bgm_stub = self._ensure_stage_ready(
                    task, ["acestep_15_turbo_aio"], custom_nodes=custom_nodes, hf_token=hf_token, stub_id="anime-stage-acestep"
                )
                bgm_graph = build_acestep_15_bgm_graph(
                    tags_prompt=sc.bgm_prompt,
                    duration_seconds=seg_dur + 2.0,
                    bpm=sc.bgm_bpm,
                    seed=sc.bgm_seed,
                    filename_prefix=f"colabone_bgm_{sc.scene_id}_{b_idx}",
                )
                b_outs = self.comfy._execute_single_prompt(
                    task, bgm_stub, bgm_graph, segment_label=f"场景 BGM ({b_idx + 1}/{len(blocks)})", save_to_store=False, output_dir=proj_dir
                )
                if b_outs and Path(b_outs[0]["path"]).is_file():
                    # SaveAudio outputs FLAC; transcode cleanly to 48kHz stereo PCM WAV.
                    subprocess.run(
                        [
                            ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                            "-i", str(b_outs[0]["path"]),
                            "-af", f"aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur={seg_dur:.3f},atrim=0:{seg_dur:.3f},afade=t=out:st={max(0.0, seg_dur - 0.6):.3f}:d=0.6",
                            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(bgm_wav),
                        ],
                        check=True, stdin=subprocess.DEVNULL, env=env,
                    )
                    sc_cache["bgm_hash"] = bgm_hash
                    atomic_json(cache_path, cache_manifest)
                    seg_paths.append((bgm_wav, seg_dur))
                    has_any_bgm = True
                else:
                    seg_paths.append((None, seg_dur))
            elif sc.bgm_mode == "custom_audio":
                custom_bgm = self._resolve_media_ref(sc.bgm_audio, input_files, proj_dir, f"custom_bgm_{b_idx}.audio")
                if custom_bgm is not None and custom_bgm.is_file():
                    norm_wav = proj_dir / f"bgm_custom_{sc.scene_id}_{b_idx}.wav"
                    subprocess.run(
                        [
                            ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                            "-stream_loop", "-1", "-i", str(custom_bgm),
                            "-af", f"aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:{seg_dur:.3f},afade=t=out:st={max(0.0, seg_dur - 0.6):.3f}:d=0.6",
                            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(norm_wav),
                        ],
                        check=True, stdin=subprocess.DEVNULL, env=env,
                    )
                    seg_paths.append((norm_wav, seg_dur))
                    has_any_bgm = True
                else:
                    seg_paths.append((None, seg_dur))
            else:
                seg_paths.append((None, seg_dur))

        if not has_any_bgm:
            return None
        if len(seg_paths) == 1 and seg_paths[0][0] is not None:
            return seg_paths[0][0]

        master_bgm = proj_dir / "bgm_episode_master.wav"
        cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
        filters: list[str] = []
        labels: list[str] = []
        for idx, (sp, dur) in enumerate(seg_paths):
            if sp is not None and sp.is_file():
                cmd.extend(["-i", str(sp)])
                filters.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}[b{idx}]")
            else:
                cmd.extend(["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={dur:.3f}"])
                filters.append(f"[{idx}:a]atrim=0:{dur:.3f}[b{idx}]")
            labels.append(f"[b{idx}]")
        filters.append(f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1[out]")
        cmd.extend(["-filter_complex", ";".join(filters), "-map", "[out]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(master_bgm)])
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, env=env)
        return master_bgm

    def _concat_shot_audio_stem(
        self,
        ffmpeg_bin: str,
        env: dict[str, str],
        episode: ColabOneAnimeEpisodeSpec,
        shot_durations: dict[str, float],
        getter: Any,
        out_wav: Path,
    ) -> Path | None:
        has_any = any(getter(s) is not None and Path(getter(s)).is_file() for s in episode.shots)
        if not has_any:
            return None
        cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
        filters: list[str] = []
        labels: list[str] = []
        for idx, shot in enumerate(episode.shots):
            dur = shot_durations[shot.shot_id]
            p = getter(shot)
            if p is not None and Path(p).is_file():
                cmd.extend(["-i", str(p)])
                filters.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}[s{idx}]")
            else:
                cmd.extend(["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={dur:.3f}"])
                filters.append(f"[{idx}:a]atrim=0:{dur:.3f}[s{idx}]")
            labels.append(f"[s{idx}]")
        filters.append(f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1[out]")
        cmd.extend(["-filter_complex", ";".join(filters), "-map", "[out]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)])
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, env=env)
        return out_wav

    def _resolve_subtitle_fonts_dir(self, task: Any, out_dir: Path) -> Path | None:
        """Stage Noto Sans CJK SC into a dedicated fontsdir for libass burn-in, falling back safely."""
        try:
            fonts_cache = Path(self.comfy.runtime.root) / "short-drama-fonts"
            _, font_file = colabone_ensure_builtin_font(task, "noto_sans_cjk", fonts_cache)
            staged_dir = out_dir / "sub_fonts"
            if not staged_dir.is_symlink():
                staged_dir.mkdir(parents=True, exist_ok=True)
                staged_font = staged_dir / font_file.name
                if not staged_font.exists():
                    shutil.copyfile(font_file, staged_font)
                return staged_dir
        except Exception:
            pass
        sys_fonts = Path("/usr/share/fonts")
        return sys_fonts if sys_fonts.is_dir() else None

    def _assemble_sfx_stem(
        self,
        ffmpeg_bin: str,
        env: dict[str, str],
        episode: ColabOneAnimeEpisodeSpec,
        shot_durations: dict[str, float],
        proj_dir: Path,
        out_wav: Path,
        *,
        input_files: dict[str, Path] | None = None,
        include_foley: bool | None = None,
    ) -> Path | None:
        per_shot_sfx: dict[str, Path] = {}
        in_map = input_files or {}
        use_foley = (
            bool(include_foley)
            if include_foley is not None
            else str(episode.sfx_engine or "auto").strip().lower() not in ("off", "none", "disabled")
        )
        for shot in episode.shots:
            s_dir = proj_dir / "shots" / shot.shot_id
            layers: list[Path] = []
            foley = s_dir / "foley.wav"
            if use_foley and foley.is_file():
                layers.append(foley)
            for tag in normalize_anime_sfx_tags(shot.anime_sfx_tags):
                tag_wav = s_dir / f"cue_{tag}.wav"
                synthesize_colabone_anime_sfx_tag(tag, tag_wav, sample_rate=48000)
                layers.append(tag_wav)
            custom_sfx = self._resolve_media_ref(shot.custom_sfx_audio, in_map, s_dir, "custom_sfx.wav")
            if custom_sfx is not None and custom_sfx.is_file():
                layers.append(custom_sfx)
            if not layers:
                continue
            if len(layers) == 1:
                per_shot_sfx[shot.shot_id] = layers[0]
            else:
                merged = s_dir / "sfx_merged.wav"
                dur = shot_durations[shot.shot_id]
                cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
                fparts = []
                lbls = []
                for i, lp in enumerate(layers):
                    cmd.extend(["-i", str(lp)])
                    fparts.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}[l{i}]")
                    lbls.append(f"[l{i}]")
                fparts.append(
                    f"{''.join(lbls)}amix=inputs={len(lbls)}:duration=first:normalize=0,"
                    f"alimiter=limit=0.95:attack=3:release=40[m]"
                )
                cmd.extend(["-filter_complex", ";".join(fparts), "-map", "[m]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(merged)])
                subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, env=env)
                per_shot_sfx[shot.shot_id] = merged

        return self._concat_shot_audio_stem(ffmpeg_bin, env, episode, shot_durations, lambda s: per_shot_sfx.get(s.shot_id), out_wav)
