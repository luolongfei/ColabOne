from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from common.hub import collect_safetensors_checkpoint_files, infer_safetensors_quantization, model_files
from common.inference_engine import (
    format_colabone_sm_label,
    normalize_colabone_compute_cap,
    recommend_colabone_inference_plan,
)
from common.models import ModelFile, ModelSpec, resolve_import
from server.inference_engines import (
    ColabOneSeppiaAdapter,
    ColabOneSGLangAdapter,
    ColabOneStrataAdapter,
    load_colabone_engine_catalog,
    prepare_colabone_drafter,
)
from server.public_api import (
    ColabOnePublicGateway,
    _extract_seppia_stats_timings,
    _parse_llama_error,
)
from server.runtime import ColabOneRuntime, ColabOneTask
from server.telemetry import ColabOneResourceSampler

ROOT = Path(__file__).resolve().parent.parent


def _qwen4_gguf_spec(
    *,
    spec_id: str = "qwen4-35b-a3b-q8",
    name: str = "Qwen4-35B-A3B (Q8_0)",
    shard1_gb: float = 21.6,
    shard2_gb: float = 12.1,
    quant: str = "Q8_0",
    ctx: int = 16384,
) -> ModelSpec:
    sha = "a" * 64
    rev = "b" * 40
    return ModelSpec(
        id=spec_id,
        name=name,
        description=f"35B-A3B MoE + 20B PLE / {quant}",
        min_vram_mib=16000,
        context_length=ctx,
        format="gguf",
        files=[
            ModelFile(
                repo="unsloth/Qwen4-35B-A3B-GGUF",
                revision=rev,
                path=f"Qwen4-35B-A3B-{quant}-00001-of-00002.gguf",
                size=int(shard1_gb * 1024**3),
                sha256=sha,
                role="model",
            ),
            ModelFile(
                repo="unsloth/Qwen4-35B-A3B-GGUF",
                revision=rev,
                path=f"Qwen4-35B-A3B-{quant}-00002-of-00002.gguf",
                size=int(shard2_gb * 1024**3),
                sha256=sha,
                role="shard",
            ),
        ],
    )


def _qwen4_fp8_safetensors_spec(total_gb: float = 35.5) -> ModelSpec:
    sha = "c" * 64
    rev = "d" * 40
    half = int((total_gb / 2.0) * 1024**3)
    return ModelSpec(
        id="qwen4-35b-a3b-fp8",
        name="Qwen4-35B-A3B-FP8",
        description="Official FP8 Safetensors checkpoint",
        min_vram_mib=38000,
        context_length=32768,
        format="safetensors",
        files=[
            ModelFile(
                repo="Qwen/Qwen4-35B-A3B-FP8",
                revision=rev,
                path="model-00001-of-00002.safetensors",
                size=half,
                sha256=sha,
                role="model",
            ),
            ModelFile(
                repo="Qwen/Qwen4-35B-A3B-FP8",
                revision=rev,
                path="model-00002-of-00002.safetensors",
                size=half,
                sha256=sha,
                role="shard",
            ),
            ModelFile(
                repo="Qwen/Qwen4-35B-A3B-FP8",
                revision=rev,
                path="config.json",
                size=4096,
                sha256="",
                role="config",
            ),
            ModelFile(
                repo="Qwen/Qwen4-35B-A3B-FP8",
                revision=rev,
                path="tokenization_qwen4.py",
                size=8192,
                sha256="",
                role="config",
            ),
        ],
    )


def test_compute_cap_normalization_and_telemetry_8_columns():
    assert normalize_colabone_compute_cap("8.9") == "8.9"
    assert normalize_colabone_compute_cap("sm_120") == "12.0"
    assert normalize_colabone_compute_cap("75") == "7.5"
    assert normalize_colabone_compute_cap("", "NVIDIA L4") == "8.9"
    assert normalize_colabone_compute_cap("", "NVIDIA RTX PRO 6000 Blackwell") == "12.0"
    assert normalize_colabone_compute_cap("", "NVIDIA H100 80GB HBM3") == "9.0"
    assert normalize_colabone_compute_cap("", "NVIDIA A100-SXM4-40GB") == "8.0"
    assert normalize_colabone_compute_cap("", "Tesla T4") == "7.5"
    assert format_colabone_sm_label("8.9") == "sm_89"
    assert format_colabone_sm_label("12.0") == "sm_120"

    parsed = ColabOneResourceSampler.parse_nvidia_smi_line(
        "NVIDIA L4, 23034, 412, 18, 46, 35.2, 72.0, 8.9"
    )
    assert parsed["compute_cap"] == "8.9"
    assert parsed["total_mib"] == 23034
    assert parsed["name"] == "NVIDIA L4"

    # Legacy 7-col output stays backwards compatible without compute_cap key.
    legacy = ColabOneResourceSampler.parse_nvidia_smi_line(
        "NVIDIA L4, 23034, 412, 18, 46, 35.2, 72.0"
    )
    assert "compute_cap" not in legacy


def test_advisor_precision_first_matrix_across_gpu_tiers_and_formats():
    q8 = _qwen4_gguf_spec(quant="Q8_0", shard1_gb=35.6, shard2_gb=20.3)
    q6 = _qwen4_gguf_spec(
        spec_id="qwen4-35b-a3b-q6",
        name="Qwen4-35B-A3B (Q6_K)",
        quant="Q6_K",
        shard1_gb=27.0,
        shard2_gb=15.8,
    )
    q5 = _qwen4_gguf_spec(
        spec_id="qwen4-35b-a3b-q5",
        name="Qwen4-35B-A3B (Q5_K_M)",
        quant="Q5_K_M",
        shard1_gb=22.9,
        shard2_gb=13.7,
    )
    q4 = _qwen4_gguf_spec(
        spec_id="qwen4-35b-a3b-q4",
        name="Qwen4-35B-A3B (Q4_K_M)",
        quant="Q4_K_M",
        shard1_gb=19.6,
        shard2_gb=12.1,
    )
    iq4 = _qwen4_gguf_spec(
        spec_id="qwen4-35b-a3b-iq4",
        name="Qwen4-35B-A3B (UD-IQ4_XS)",
        quant="UD-IQ4_XS",
        shard1_gb=18.3,
        shard2_gb=11.4,
    )
    fp8 = _qwen4_fp8_safetensors_spec(total_gb=35.5)

    # 1. Qwen4 Q8_0 on L4 (24G sm_89): Q8_0 spills VRAM, lacks Seppia fast MoE kernel, and
    #    starves Host RAM for PLE prefaulting -> auto-routes to Strata (--ple-io direct) with llama_cpp fallback.
    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "used_mib": 300}
    g4_gpu = {"name": "NVIDIA RTX PRO 6000 Blackwell", "compute_cap": "12.0", "total_mib": 97887, "used_mib": 400}
    rec_l4_q8 = recommend_colabone_inference_plan(q8, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=16384)
    assert rec_l4_q8["effective_engine"] == "strata"
    assert rec_l4_q8["speculative_mode"] == "off"
    assert rec_l4_q8["tuning"]["strata_ple_io"] == "direct"
    assert rec_l4_q8["fallback_engines"] == ["llama_cpp"]
    assert rec_l4_q8["full_vram"] is False
    assert rec_l4_q8["memory"]["seppia_fast_kernel"] is False
    assert rec_l4_q8["warnings"] == []
    assert "Strata" in rec_l4_q8["precision_note"]
    assert "EXL3-24GB" in rec_l4_q8["peak_tip"]

    # Manual llama_cpp on L4 Q8_0 gates off MTP under heavy offload (< 70% residency) and calibrates moe_cache_mib=2048.
    rec_l4_q8_llama = recommend_colabone_inference_plan(
        q8,
        gpu=l4_gpu,
        host_ram_avail_mib=48000,
        context_length=16384,
        requested_engine="llama_cpp",
    )
    assert rec_l4_q8_llama["effective_engine"] == "llama_cpp"
    assert rec_l4_q8_llama["speculative_mode"] == "off"
    assert rec_l4_q8_llama["moe_cache_mib"] == 2048
    assert "18-35" in rec_l4_q8_llama["estimated_tps"]
    assert rec_l4_q8_llama["warnings"] == []

    # Forcing MTP on heavy-offload llama.cpp emits llama_mtp_offload_thrash with off + Strata actions.
    rec_l4_q8_llama_mtp = recommend_colabone_inference_plan(
        q8,
        gpu=l4_gpu,
        host_ram_avail_mib=48000,
        context_length=16384,
        requested_engine="llama_cpp",
        requested_speculative="mtp",
    )
    assert [w["code"] for w in rec_l4_q8_llama_mtp["warnings"]] == ["llama_mtp_offload_thrash"]
    assert rec_l4_q8_llama_mtp["warnings"][0]["action"]["speculative_mode"] == "off"
    assert rec_l4_q8_llama_mtp["warnings"][0]["secondary_action"]["engine"] == "strata"

    # Real Unsloth UD-Q6_K (27.18 + 20.27 GiB) exceeds L4 Seppia PLE RAM budget -> routes to Strata --ple-io direct.
    real_ud_q6 = _qwen4_gguf_spec(
        spec_id="qwen4-35b-a3b-ud-q6",
        name="Qwen4-35B-A3B (UD-Q6_K)",
        quant="UD-Q6_K",
        shard1_gb=27.18,
        shard2_gb=20.27,
    )
    rec_l4_real_q6 = recommend_colabone_inference_plan(
        real_ud_q6, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=16384
    )
    assert rec_l4_real_q6["effective_engine"] == "strata"
    assert rec_l4_real_q6["tuning"]["strata_ple_io"] == "direct"
    assert rec_l4_real_q6["memory"]["ple_fits_in_ram"] is True
    rec_l4_real_q6_seppia = recommend_colabone_inference_plan(
        real_ud_q6, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=16384, requested_engine="seppia"
    )
    assert rec_l4_real_q6_seppia["memory"]["ple_fits_in_ram"] is False
    assert "seppia_ple_ram_pressure" in {w["code"] for w in rec_l4_real_q6_seppia["warnings"]}

    # Official UD-Q4_K_XL preset (23.02 + 10.73 GiB) on L4 -> Seppia fast pool + RAM-resident PLE + MTP.
    q4xl = _qwen4_gguf_spec(
        spec_id="qwen4-35b-a3b-q4xl",
        name="Qwen4-35B-A3B (UD-Q4_K_XL)",
        quant="UD-Q4_K_XL",
        shard1_gb=23.02,
        shard2_gb=10.73,
    )
    rec_l4_q4xl = recommend_colabone_inference_plan(
        q4xl, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=32768
    )
    assert rec_l4_q4xl["effective_engine"] == "seppia"
    assert rec_l4_q4xl["speculative_mode"] == "mtp"
    assert rec_l4_q4xl["memory"]["ple_fits_in_ram"] is True
    assert rec_l4_q4xl["memory"]["moe_residency_pct"] >= 80
    assert rec_l4_q4xl["warnings"] == []

    # 1b. Near-lossless fast k-quant (Q6_K / Q5_K_M) on L4: Seppia fast kernel + RAM-resident PLE + native MTP.
    rec_l4_q6 = recommend_colabone_inference_plan(q6, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=16384)
    assert rec_l4_q6["effective_engine"] == "seppia"
    assert rec_l4_q6["speculative_mode"] == "mtp"
    assert rec_l4_q6["full_vram"] is False
    assert rec_l4_q6["memory"]["seppia_fast_kernel"] is True
    assert rec_l4_q6["memory"]["ple_fits_in_ram"] is True
    assert rec_l4_q6["memory"]["moe_residency_pct"] >= 65
    assert rec_l4_q6["speed_tier"] == "fast"
    assert "85-145" in rec_l4_q6["estimated_tps"]
    assert rec_l4_q6["warnings"] == []

    # Underscore-delimited quant filename parity with frontend TypeScript extractor.
    underscore_q6 = {
        "id": "hf-underscore-q6",
        "name": "Qwen4-35B-A3B",
        "format": "gguf",
        "files": [
            {
                "repo": "community/Qwen4-35B-A3B-GGUF",
                "path": "Qwen4_35B_A3B_Q6_K_00001-of-00002.gguf",
                "size": int(27.0 * 1024**3),
                "role": "model",
            },
            {
                "repo": "community/Qwen4-35B-A3B-GGUF",
                "path": "Qwen4_35B_A3B_Q6_K_00002-of-00002.gguf",
                "size": int(15.8 * 1024**3),
                "role": "shard",
            },
        ],
    }
    rec_underscore_q6 = recommend_colabone_inference_plan(
        underscore_q6, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=16384
    )
    assert rec_underscore_q6["model_profile"]["quantization"] == "Q6_K"
    assert rec_underscore_q6["memory"]["seppia_fast_kernel"] is True
    assert rec_underscore_q6["effective_engine"] == "seppia"

    # Auto at 256K on Q6_K selects seal4 (~1.5 GB) and must NOT emit a self-contradictory KV warning.
    rec_l4_q6_256k = recommend_colabone_inference_plan(
        q6, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=262144
    )
    assert rec_l4_q6_256k["effective_engine"] == "seppia"
    assert rec_l4_q6_256k["kv_cache_mode"] == "seal4"
    assert rec_l4_q6_256k["warnings"] == []

    # Manual seal4 at 1M on L4 Q4_K_M exceeds VRAM headroom even though boot fits -> warns with seal2 primary
    # action AND secondary_action to shrink to zero-eviction context + Compaction v2, while G4 96G has zero warnings.
    rec_l4_q4_1m_seal4 = recommend_colabone_inference_plan(
        q4,
        gpu=l4_gpu,
        host_ram_avail_mib=48000,
        context_length=1048576,
        requested_kv_cache="seal4",
    )
    assert [w["code"] for w in rec_l4_q4_1m_seal4["warnings"]] == ["seppia_kv_starves_moe_cache"]
    assert rec_l4_q4_1m_seal4["warnings"][0]["action"]["kv_cache_mode"] == "seal2"
    assert rec_l4_q4_1m_seal4["warnings"][0]["secondary_action"]["context_length"] == rec_l4_q4_1m_seal4["memory"]["max_zero_eviction_ctx"]
    assert rec_l4_q4_1m_seal4["memory"]["max_zero_eviction_ctx"] >= 16384
    rec_g4_q4_1m_seal4 = recommend_colabone_inference_plan(
        q4,
        gpu=g4_gpu,
        host_ram_avail_mib=150000,
        context_length=1048576,
        requested_kv_cache="seal4",
    )
    assert rec_g4_q4_1m_seal4["warnings"] == []

    # Fast-kernel heavy offload (< 65% residency, e.g. 16G sm_86 GPU + Q6_K) auto-routes to Strata,
    # and manual Seppia override emits seppia_heavy_offload warning.
    gpu_16g_sm86 = {"name": "NVIDIA RTX A4000", "compute_cap": "8.6", "total_mib": 16384, "used_mib": 300}
    rec_16g_q6_auto = recommend_colabone_inference_plan(
        q6, gpu=gpu_16g_sm86, host_ram_avail_mib=64000, context_length=16384
    )
    assert rec_16g_q6_auto["effective_engine"] == "strata"
    rec_16g_q6_forced = recommend_colabone_inference_plan(
        q6,
        gpu=gpu_16g_sm86,
        host_ram_avail_mib=64000,
        context_length=16384,
        requested_engine="seppia",
    )
    assert rec_16g_q6_forced["effective_engine"] == "seppia"
    assert rec_16g_q6_forced["speculative_mode"] == "off"
    assert "seppia_heavy_offload" in {w["code"] for w in rec_16g_q6_forced["warnings"]}

    rec_l4_q5 = recommend_colabone_inference_plan(q5, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=16384)
    assert rec_l4_q5["effective_engine"] == "seppia"
    assert rec_l4_q5["speculative_mode"] == "mtp"
    assert rec_l4_q5["full_vram"] is False
    assert rec_l4_q5["warnings"] == []

    # 2. Qwen4 Q4_K_M / UD-IQ4_XS on L4 (24G sm_89): Seppia + DFlash2 + full VRAM ultra speed tier.
    #    UD-IQ4_XS (18.3 GiB) leaves enough VRAM for 262144 ctx under SealKV 4-bit with zero eviction.
    for full_spec, expected_rec_ctx in ((q4, 131072), (iq4, 262144)):
        rec_full = recommend_colabone_inference_plan(full_spec, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=16384)
        assert rec_full["effective_engine"] == "seppia"
        assert rec_full["speculative_mode"] == "dflash2"
        assert rec_full["drafter_id"] == "qwen4-35b-a3b-dflash2"
        assert rec_full["full_vram"] is True
        assert rec_full["speed_tier"] == "ultra"
        assert "180-280" in rec_full["estimated_tps"]
        assert rec_full["recommended_context_length"] == expected_rec_ctx
        assert rec_full["warnings"] == []

    # 3. Qwen4 Q8_0 on G4 (96G sm_120): Seppia + DFlash2 + BF16 KV + full VRAM (honest generic Q8_0 band),
    #    while fast k-quant (Q4_K_M) reaches 450-850 tok/s on Blackwell.
    rec_g4_q8 = recommend_colabone_inference_plan(q8, gpu=g4_gpu, host_ram_avail_mib=150000, context_length=32768)
    assert rec_g4_q8["effective_engine"] == "seppia"
    assert rec_g4_q8["speculative_mode"] == "dflash2"
    assert rec_g4_q8["kv_cache_mode"] == "bf16"
    assert rec_g4_q8["full_vram"] is True
    assert "260-480" in rec_g4_q8["estimated_tps"]
    assert rec_g4_q8["warnings"] == []

    rec_g4_q4 = recommend_colabone_inference_plan(q4, gpu=g4_gpu, host_ram_avail_mib=150000, context_length=32768)
    assert rec_g4_q4["effective_engine"] == "seppia"
    assert rec_g4_q4["speculative_mode"] == "dflash2"
    assert "450-850" in rec_g4_q4["estimated_tps"]

    # 4. Qwen4 Q8_0 on H100 (sm_90) stays on llama_cpp + native MTP (100% VRAM),
    #    while T4 (sm_75, 16G VRAM / 12G avail RAM) routes to Strata --ple-io direct!
    h100_gpu = {"name": "NVIDIA H100 80GB HBM3", "compute_cap": "9.0", "total_mib": 81559, "used_mib": 500}
    rec_h100_q8 = recommend_colabone_inference_plan(q8, gpu=h100_gpu, host_ram_avail_mib=150000, context_length=16384)
    assert rec_h100_q8["effective_engine"] == "llama_cpp"
    assert rec_h100_q8["speculative_mode"] == "mtp"
    assert rec_h100_q8["full_vram"] is True

    t4_gpu = {"name": "Tesla T4", "compute_cap": "7.5", "total_mib": 15360, "used_mib": 256}
    rec_t4_q8 = recommend_colabone_inference_plan(q8, gpu=t4_gpu, host_ram_avail_mib=12000, context_length=8192)
    assert rec_t4_q8["effective_engine"] == "strata"
    assert rec_t4_q8["tuning"]["strata_ple_io"] == "direct"
    assert rec_t4_q8["speculative_mode"] == "off"
    assert "Strata" in rec_t4_q8["peak_tip"]
    rec_t4_q8_llama = recommend_colabone_inference_plan(
        q8,
        gpu=t4_gpu,
        host_ram_avail_mib=12000,
        context_length=8192,
        requested_engine="llama_cpp",
    )
    assert rec_t4_q8_llama["effective_engine"] == "llama_cpp"
    assert rec_t4_q8_llama["speculative_mode"] == "off"
    assert rec_t4_q8_llama["moe_cache_mib"] == 1536

    # 5. Qwen4 FP8 Safetensors on H100 & G4 -> SGLang + DFlash2 (with Seppia fallback on G4).
    rec_h100_fp8 = recommend_colabone_inference_plan(fp8, gpu=h100_gpu, host_ram_avail_mib=150000, context_length=32768)
    assert rec_h100_fp8["effective_engine"] == "sglang"
    assert rec_h100_fp8["speculative_mode"] == "dflash2"
    assert rec_h100_fp8["fallback_engines"] == []

    rec_g4_fp8 = recommend_colabone_inference_plan(fp8, gpu=g4_gpu, host_ram_avail_mib=150000, context_length=32768)
    assert rec_g4_fp8["effective_engine"] == "sglang"
    assert rec_g4_fp8["fallback_engines"] == ["seppia"]

    # 6. Qwen4 FP8 Safetensors on L4 (24G < 35.5G total, primary ~23.1G): SGLang VRAM overflow -> Seppia + native MTP (no DFlash2 offload thrash).
    rec_l4_fp8 = recommend_colabone_inference_plan(fp8, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=16384)
    assert rec_l4_fp8["effective_engine"] == "seppia"
    assert rec_l4_fp8["speculative_mode"] == "mtp"

    # 7. Manual overrides, pre-load guardrail warnings, & incompatible override rejection.
    forced_seppia_cliff = recommend_colabone_inference_plan(
        q8,
        gpu=l4_gpu,
        host_ram_avail_mib=48000,
        context_length=1048576,
        requested_engine="seppia",
        requested_speculative="dflash2",
        requested_kv_cache="seal4",
    )
    assert forced_seppia_cliff["effective_engine"] == "seppia"
    assert forced_seppia_cliff["override_rejected_reason"] == ""
    assert forced_seppia_cliff["speed_tier"] == "hybrid"
    assert "12-30" in forced_seppia_cliff["estimated_tps"]
    assert forced_seppia_cliff["memory"]["ple_fits_in_ram"] is False
    warn_codes = {w["code"] for w in forced_seppia_cliff["warnings"]}
    assert warn_codes == {
        "seppia_slow_quant_offload",
        "seppia_ple_ram_pressure",
        "seppia_dflash2_offload_thrash",
        "seppia_kv_starves_moe_cache",
    }
    for w in forced_seppia_cliff["warnings"]:
        assert w.get("action", {}).get("label")

    forced_llama = recommend_colabone_inference_plan(
        q6,
        gpu=l4_gpu,
        host_ram_avail_mib=48000,
        context_length=16384,
        requested_engine="llama_cpp",
    )
    assert forced_llama["effective_engine"] == "llama_cpp"
    assert forced_llama["override_rejected_reason"] == ""
    assert forced_llama["moe_cache_mib"] == 4096

    # Dynamic MoE LRU cache scaling across A100 40G / H100 80G / G4 96G on 137G MoE model
    glm_big = ModelSpec(
        id="glm53-flash",
        name="GLM-5.3-Flash",
        description="MoE 137G",
        min_vram_mib=24000,
        context_length=16384,
        files=[
            ModelFile(
                repo="GCSA-AiLab/GLM-5.3-Flash-GGUF",
                revision="a" * 40,
                path="GLM-5.3-Flash-Q4_K_M.gguf",
                size=137 * 1024**3,
                sha256="b" * 64,
                role="model",
            )
        ],
    )
    a100_40 = {"name": "NVIDIA A100-SXM4-40GB", "compute_cap": "8.0", "total_mib": 40960, "used_mib": 400}
    assert recommend_colabone_inference_plan(glm_big, gpu=a100_40)["moe_cache_mib"] == 8192
    assert recommend_colabone_inference_plan(glm_big, gpu=h100_gpu)["moe_cache_mib"] == 20480
    assert recommend_colabone_inference_plan(glm_big, gpu=g4_gpu)["moe_cache_mib"] == 24576
    assert recommend_colabone_inference_plan(q8, gpu=h100_gpu)["tuning"]["llama_batch_size"] == 4096
    assert recommend_colabone_inference_plan(q8, gpu=h100_gpu)["tuning"]["llama_ubatch_size"] == 512
    assert recommend_colabone_inference_plan(q8, gpu=h100_gpu)["parallel_slots"] == 16
    assert (
        recommend_colabone_inference_plan(q8, gpu=h100_gpu, requested_parallel_slots=1)["tuning"][
            "llama_ubatch_size"
        ]
        == 2048
    )
    assert recommend_colabone_inference_plan(q8, gpu=h100_gpu)["tuning"]["llama_mtp_draft_n"] == 4
    assert recommend_colabone_inference_plan(fp8, gpu=h100_gpu)["tuning"]["attention_backend"] == "fa3"
    assert recommend_colabone_inference_plan(fp8, gpu=g4_gpu)["tuning"]["attention_backend"] == "flashinfer"
    assert recommend_colabone_inference_plan(q8, gpu=l4_gpu)["peak_tip"] != ""
    assert recommend_colabone_inference_plan(q6, gpu=l4_gpu)["peak_tip"] != ""
    assert recommend_colabone_inference_plan(q8, gpu=t4_gpu)["peak_tip"] != ""

    rejected_sglang = recommend_colabone_inference_plan(
        q6,
        gpu=l4_gpu,
        host_ram_avail_mib=48000,
        context_length=16384,
        requested_engine="sglang",
    )
    assert rejected_sglang["effective_engine"] == "seppia"
    assert "Safetensors" in rejected_sglang["override_rejected_reason"]

    # 8. Generic non-Qwen4 GGUF on L4 -> llama_cpp.
    generic = ModelSpec(
        id="llama3-8b",
        name="Llama-3.1-8B-Instruct",
        min_vram_mib=6000,
        files=[
            ModelFile(
                repo="bartowski/Llama-3.1-8B-GGUF",
                revision="a" * 40,
                path="Llama-3.1-8B-Q4_K_M.gguf",
                size=5 * 1024**3,
                sha256="b" * 64,
                role="model",
            )
        ],
    )
    rec_generic = recommend_colabone_inference_plan(generic, gpu=l4_gpu, host_ram_avail_mib=48000)
    assert rec_generic["effective_engine"] == "llama_cpp"
    assert rec_generic["speculative_mode"] == "off"


def test_seppia_and_sglang_launch_plans_and_drafter_cache(tmp_path):
    iq4 = _qwen4_gguf_spec(
        spec_id="qwen4-35b-a3b-iq4",
        name="Qwen4-35B-A3B (UD-IQ4_XS)",
        quant="UD-IQ4_XS",
        shard1_gb=18.3,
        shard2_gb=11.4,
        ctx=32768,
    )
    fp8 = _qwen4_fp8_safetensors_spec()
    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "used_mib": 300}
    h100_gpu = {"name": "NVIDIA H100 80GB HBM3", "compute_cap": "9.0", "total_mib": 81559, "used_mib": 500}

    # Seppia adapter launch plans (full-VRAM UD-IQ4_XS on L4 gets DFlash2)
    engine_base = tmp_path / "remote" / "engine"
    fake_bin = engine_base / "seppia-v0.6.4" / "seppia"
    fake_bin.parent.mkdir(parents=True, exist_ok=True)
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin.chmod(0o755)
    drafter_dir = tmp_path / "remote" / "drafters" / "qwen4-35b-a3b-dflash2"
    drafter_dir.mkdir(parents=True, exist_ok=True)
    (drafter_dir / "model.safetensors").write_bytes(b"fake")

    rec_sep = recommend_colabone_inference_plan(iq4, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=32768)
    plans = ColabOneSeppiaAdapter.build_launch_plans(
        fake_bin,
        "v0.6.4",
        iq4,
        tmp_path / "model.gguf",
        l4_gpu,
        rec_sep,
        drafter_dir=drafter_dir,
        base_env={},
        engine_base=engine_base,
    )
    assert len(plans) >= 2
    cmd0 = plans[0].args
    assert str(fake_bin) == cmd0[0]
    assert "serve" in cmd0
    assert "--embed-host" in cmd0 and "on" in cmd0
    assert "--kv-grow" in cmd0 and "on" in cmd0
    assert "--vram-budget" in cmd0 and "auto" in cmd0
    assert "--moe-host-mb" in cmd0 and "auto" in cmd0
    assert "--drafter" in cmd0 and "dflash2" in cmd0
    assert "--drafter-path" in cmd0 and str(drafter_dir) in cmd0
    assert "--no-banner" in cmd0
    assert plans[-1].speculative_mode == "off"

    # SGLang adapter launch plans (with custom tokenizer .py present -> --trust-remote-code)
    model_dir = tmp_path / "models" / fp8.id
    model_dir.mkdir(parents=True, exist_ok=True)
    entry_file = model_dir / "model-00001-of-00002.safetensors"
    entry_file.write_bytes(b"1")
    (model_dir / "tokenization_qwen4.py").write_text("# custom tokenizer\n", encoding="utf-8")
    fake_py = tmp_path / "remote" / "venvs" / "sglang" / "bin" / "python"
    fake_py.parent.mkdir(parents=True, exist_ok=True)
    fake_py.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_py.chmod(0o755)

    rec_sg = recommend_colabone_inference_plan(fp8, gpu=h100_gpu, host_ram_avail_mib=150000, context_length=32768)
    sg_plans = ColabOneSGLangAdapter.build_launch_plans(
        fake_py,
        "1.0.0",
        fp8,
        entry_file,
        h100_gpu,
        rec_sg,
        drafter_dir=drafter_dir,
        base_env={},
    )
    assert len(sg_plans) >= 2
    scmd0 = sg_plans[0].args
    assert scmd0[:3] == [str(fake_py), "-m", "sglang.launch_server"]
    assert "--attention-backend" in scmd0 and "fa3" in scmd0
    assert "--chunked-prefill-size" in scmd0 and "16384" in scmd0
    assert "--mem-fraction-static" in scmd0 and "0.90" in scmd0
    assert "--speculative-algorithm" in scmd0 and "DFLASH" in scmd0
    assert "--speculative-draft-model-path" in scmd0 and str(drafter_dir) in scmd0
    assert "--speculative-dflash-block-size" in scmd0 and "8" in scmd0
    assert "--speculative-draft-kv-cache-dtype" in scmd0 and "bf16" in scmd0
    assert "--speculative-use-block-verification" in scmd0
    assert "--reasoning-parser" in scmd0 and "qwen4" in scmd0
    assert "--tool-call-parser" in scmd0 and "qwen4" in scmd0
    assert "--trust-remote-code" in scmd0
    assert sg_plans[-1].speculative_mode == "off"

    # Blackwell G4 (sm_120) must select flashinfer (never fa3), and DeepSeek-V3/V4 gets NEXTN native MTP!
    g4_gpu = {"name": "NVIDIA RTX PRO 6000 Blackwell", "compute_cap": "12.0", "total_mib": 97887, "used_mib": 400}
    rec_g4_sg = recommend_colabone_inference_plan(fp8, gpu=g4_gpu, host_ram_avail_mib=150000, context_length=32768)
    g4_plans = ColabOneSGLangAdapter.build_launch_plans(
        fake_py,
        "1.0.0",
        fp8,
        entry_file,
        g4_gpu,
        rec_g4_sg,
        drafter_dir=drafter_dir,
        base_env={},
    )
    assert "--attention-backend" in g4_plans[0].args and "flashinfer" in g4_plans[0].args
    assert "fa3" not in g4_plans[0].args

    ds_fp8 = ModelSpec(
        id="deepseek-v3-fp8",
        name="DeepSeek-V3-FP8",
        format="safetensors",
        context_length=32768,
        files=[
            ModelFile(
                repo="deepseek-ai/DeepSeek-V3",
                revision="a" * 40,
                path="model-00001-of-00002.safetensors",
                size=30 * 1024**3,
                sha256="b" * 64,
                role="model",
            ),
            ModelFile(
                repo="deepseek-ai/DeepSeek-V3",
                revision="a" * 40,
                path="config.json",
                size=256,
                sha256="",
                role="config",
            ),
        ],
    )
    rec_ds = recommend_colabone_inference_plan(ds_fp8, gpu=h100_gpu, host_ram_avail_mib=150000, context_length=32768)
    assert rec_ds["effective_engine"] == "sglang"
    assert rec_ds["speculative_mode"] == "mtp"
    ds_plans = ColabOneSGLangAdapter.build_launch_plans(
        fake_py, "1.0.0", ds_fp8, entry_file, h100_gpu, rec_ds, drafter_dir=None, base_env={}
    )
    assert "--speculative-algorithm" in ds_plans[0].args and "NEXTN" in ds_plans[0].args

    # Drafter cache reuse (verifies SHA-256 against catalog/engine.json without network)
    catalog = load_colabone_engine_catalog(ROOT / "catalog")
    dr_cfg = catalog["drafters"]["qwen4-35b-a3b-dflash2"]
    mock_root = tmp_path / "drafter_cache_test"
    synth_cat = tmp_path / "synth_cat"
    synth_cat.mkdir()
    sample_a = b'{"model_type":"dflash2"}'
    sample_b = b"weights-bytes"
    (synth_cat / "engine.json").write_text(
        json.dumps(
            {
                "tag": "b13132",
                "assets": [],
                "drafters": [
                    {
                        "id": "qwen4-35b-a3b-dflash2",
                        "repo": dr_cfg["repo"],
                        "revision": dr_cfg["revision"],
                        "files": [
                            {
                                "path": "config.json",
                                "size": len(sample_a),
                                "sha256": hashlib.sha256(sample_a).hexdigest(),
                            },
                            {
                                "path": "model.safetensors",
                                "size": len(sample_b),
                                "sha256": hashlib.sha256(sample_b).hexdigest(),
                            },
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    cached_dir = mock_root / "drafters" / "qwen4-35b-a3b-dflash2"
    cached_dir.mkdir(parents=True, exist_ok=True)
    (cached_dir / "config.json").write_bytes(sample_a)
    (cached_dir / "model.safetensors").write_bytes(sample_b)
    class _FakeDrafterRuntime:
        root = mock_root
        catalog = synth_cat
        http = MagicMock()

        @staticmethod
        def sha256(path, task):
            return hashlib.sha256(path.read_bytes()).hexdigest()

    task = ColabOneTask("load", model_id="m1")
    out_dir = prepare_colabone_drafter(_FakeDrafterRuntime(), task, "qwen4-35b-a3b-dflash2")
    assert out_dir == cached_dir
    assert any("复用已缓存的 DFlash2" in ev["message"] for ev in task.logs)


def test_runtime_llama_qwen4_flags_and_seamless_seppia_fallback(tmp_path, monkeypatch):
    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog")
    q8 = _qwen4_gguf_spec(quant="Q8_0", shard1_gb=35.6, shard2_gb=20.3)
    iq4 = _qwen4_gguf_spec(
        spec_id="qwen4-35b-a3b-iq4",
        name="Qwen4-35B-A3B (UD-IQ4_XS)",
        quant="UD-IQ4_XS",
        shard1_gb=18.3,
        shard2_gb=11.4,
    )
    rt.models[q8.id] = q8
    rt.models[iq4.id] = iq4

    for spec in (q8, iq4):
        model_dir = rt.models_dir / spec.id
        model_dir.mkdir(parents=True, exist_ok=True)
        (model_dir / spec.files[0].path).write_bytes(b"GGUF")
        (model_dir / spec.files[1].path).write_bytes(b"GGUF")
    primary = rt.models_dir / q8.id / q8.files[0].path
    monkeypatch.setattr(rt, "installed", lambda spec: True)

    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "used_mib": 300}
    monkeypatch.setattr(rt, "gpu_info", lambda: dict(l4_gpu))
    monkeypatch.setattr(rt, "host_memory_mib", lambda: 48000)

    # 1. Verify enhanced llama.cpp flags for Qwen4 Q8_0 on L4 (PLE mmap + heavy-offload MTP gated off + calibrated 2048 MiB MoE LRU cache).
    needs_hybrid, plans = rt._build_llama_load_plans(
        Path("/fake/llama-server"),
        q8,
        primary,
        l4_gpu,
    )
    assert needs_hybrid is True
    cmd0 = plans[0][1]
    assert "--fit" in cmd0 and "on" in cmd0
    assert "--load-mode" in cmd0 and "mmap" in cmd0
    assert "--lazy-mode" in cmd0 and "on" in cmd0
    assert "--spec-type" not in cmd0
    assert "--moe-cache-mib" in cmd0 and "2048" in cmd0

    # 2. Verify automatic seamless fallback from Seppia -> Strata -> llama.cpp when Seppia & Strata fail to prepare.
    monkeypatch.setattr("server.runtime.prepare_colabone_drafter", lambda *a, **kw: None)
    monkeypatch.setattr(
        ColabOneSeppiaAdapter,
        "prepare",
        classmethod(lambda cls, runtime, task: (_ for _ in ()).throw(RuntimeError("Simulated Seppia CUDA error"))),
    )
    monkeypatch.setattr(
        ColabOneStrataAdapter,
        "prepare",
        classmethod(lambda cls, runtime, task: (_ for _ in ()).throw(RuntimeError("Simulated Strata error"))),
    )
    fake_llama_bin = tmp_path / "remote" / "engine" / "llama-server"
    fake_llama_bin.parent.mkdir(parents=True, exist_ok=True)
    fake_llama_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(rt, "prepare_engine", lambda task: fake_llama_bin)

    class _FakeProc:
        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    class _FakeResp200:
        status_code = 200

        def json(self):
            return {"status": "ok"}

    def _fake_start_engine(*a, **kw):
        proc = _FakeProc()
        rt.proc = proc
        return proc

    fake_http = MagicMock()
    fake_http.get.return_value = _FakeResp200()
    monkeypatch.setattr(rt, "_start_engine", _fake_start_engine)
    monkeypatch.setattr(rt, "_http_session", lambda: fake_http)
    monkeypatch.setattr(rt, "_warmup_llama", lambda *a, **kw: "")

    task = ColabOneTask("load", model_id=iq4.id)
    rt._load(task, iq4)
    assert rt.loaded == iq4.id
    assert rt.active_llm_engine is not None
    assert rt.active_llm_engine["id"] == "llama_cpp"
    assert "Simulated Seppia CUDA error" in rt.active_llm_engine["fallback_reason"]
    st = rt.status()
    assert st["loaded_model"] == iq4.id
    assert st["llm_engine"]["id"] == "llama_cpp"
    assert "llm_multi_engine" in st["capabilities"]


def test_public_api_skips_tokenize_for_seppia_sglang_and_maps_context_errors(tmp_path):
    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog")
    api = ColabOnePublicGateway(rt)
    called = {"post": 0}

    class _FailIfCalledHttp:
        async def post(self, *a, **kw):
            called["post"] += 1
            raise AssertionError("/tokenize must not be called for Seppia or SGLang")

    msgs = [{"role": "user", "content": "hello world"}]
    rt.active_llm_engine = {"id": "seppia", "name": "Seppia"}
    assert asyncio.run(api._probe_exact_prompt_tokens(_FailIfCalledHttp(), msgs, None)) is None
    rt.active_llm_engine = {"id": "strata", "name": "Strata"}
    assert asyncio.run(api._probe_exact_prompt_tokens(_FailIfCalledHttp(), msgs, None)) is None
    rt.active_llm_engine = {"id": "sglang", "name": "SGLang"}
    assert asyncio.run(api._probe_exact_prompt_tokens(_FailIfCalledHttp(), msgs, None)) is None
    assert called["post"] == 0

    err = _parse_llama_error(
        400,
        json.dumps({"error": {"message": "Input length exceeds maximum model length (32768)"}}).encode(),
    )
    assert err.status_code == 400
    assert err.error_code == "context_length_exceeded"


def test_safetensors_hub_discovery_and_model_validation(monkeypatch):
    sha_a = "1" * 64
    sha_b = "2" * 64
    rev = "e" * 40
    siblings = {
        "model-00001-of-00002.safetensors": {"rfilename": "model-00001-of-00002.safetensors", "size": 1000, "lfs": {"sha256": sha_a, "size": 1000}},
        "model-00002-of-00002.safetensors": {"rfilename": "model-00002-of-00002.safetensors", "size": 1200, "lfs": {"sha256": sha_b, "size": 1200}},
        "config.json": {"rfilename": "config.json", "size": 256},
        "tokenizer.json": {"rfilename": "tokenizer.json", "size": 512},
        "model.safetensors.index.json": {"rfilename": "model.safetensors.index.json", "size": 128},
    }
    assert infer_safetensors_quantization("Qwen/Qwen4-35B-A3B-FP8", "model-00001-of-00002.safetensors") == "FP8"
    assert infer_safetensors_quantization("nvidia/Qwen4-NVFP4") == "NVFP4"

    weights, configs = collect_safetensors_checkpoint_files(siblings)
    assert weights == ["model-00001-of-00002.safetensors", "model-00002-of-00002.safetensors"]
    assert set(configs) == {"config.json", "tokenizer.json", "model.safetensors.index.json"}

    files = [
        ModelFile(repo="Qwen/Qwen4-35B-A3B-FP8", revision=rev, path=weights[0], size=1000, sha256=sha_a, role="model"),
        ModelFile(repo="Qwen/Qwen4-35B-A3B-FP8", revision=rev, path=weights[1], size=1200, sha256=sha_b, role="shard"),
        ModelFile(repo="Qwen/Qwen4-35B-A3B-FP8", revision=rev, path="config.json", size=256, sha256="", role="config"),
    ]
    spec = ModelSpec(
        id="st-test",
        name="Qwen4-35B-A3B-FP8",
        format="safetensors",
        context_length=1048576,
        engine="sglang",
        speculative_mode="dflash2",
        kv_cache_mode="seal4",
        files=files,
    )
    assert spec.format == "safetensors"
    assert spec.context_length == 1048576

    with pytest.raises(ValueError, match="SHA-256"):
        ModelFile(
            repo="Qwen/Qwen4-35B-A3B-FP8",
            revision=rev,
            path=weights[1],
            size=1200,
            sha256="",
            role="shard",
        )

    # Hub model_files & resolve_import for Safetensors repos (offline mocked)
    payload = {
        "sha": rev,
        "pipeline_tag": "text-generation",
        "siblings": list(siblings.values()),
    }

    class _FakeResp:
        status_code = 200

        def json(self):
            return payload

        def raise_for_status(self):
            pass

    monkeypatch.setattr("common.hub.request", lambda *a, **kw: _FakeResp())
    mf = model_files("Qwen/Qwen4-35B-A3B-FP8")
    assert len(mf["files"]) == 1
    assert mf["files"][0]["format"] == "safetensors"
    assert mf["files"][0]["quantization"] == "FP8"
    assert mf["files"][0]["supported"] is True

    fake_sess = MagicMock()
    fake_sess.get.return_value = _FakeResp()
    resolved = resolve_import(
        "Qwen/Qwen4-35B-A3B-FP8",
        "model-00001-of-00002.safetensors",
        revision=rev,
        session=fake_sess,
    )
    assert resolved.format == "safetensors"
    assert len(resolved.files) == 5


def test_review_regressions_compute_cap_csv_kv_normalization_and_sglang_plan3(tmp_path):
    from server.app import ColabOneLoadOptions
    from server.inference_engines import ColabOneLlamaCppAdapter

    # 1. sm_121 parses to 12.1 (not 12.0), and watt numbers like 250.00 are rejected.
    assert normalize_colabone_compute_cap("sm_121") == "12.1"
    assert normalize_colabone_compute_cap("250.00") == ""

    # 2. Legacy 7-column CSV whose GPU name contains a comma must not shift columns.
    comma_legacy = ColabOneResourceSampler.parse_nvidia_smi_line(
        "NVIDIA, Inc. L4, 23034, 412, 18, 46, 35.2, 72.00"
    )
    assert comma_legacy["name"] == "NVIDIA, Inc. L4"
    assert comma_legacy["total_mib"] == 23034
    assert comma_legacy["power_limit_w"] == 72.0
    assert "compute_cap" not in comma_legacy

    # 3. 8-column CSV with comma in GPU name + compute_cap parses accurately.
    comma_8col = ColabOneResourceSampler.parse_nvidia_smi_line(
        "NVIDIA, Inc. L4, 23034, 412, 18, 46, 35.2, 72.00, 8.9",
        has_compute_cap=True,
    )
    assert comma_8col["name"] == "NVIDIA, Inc. L4"
    assert comma_8col["compute_cap"] == "8.9"
    assert comma_8col["power_limit_w"] == 72.0

    # 4. llama.cpp adapter normalizes f16 KV plans to valid ColabOneLoadOptions ('bf16').
    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog")
    q8 = _qwen4_gguf_spec(quant="Q8_0", ctx=16384)
    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "used_mib": 300}
    rec = recommend_colabone_inference_plan(q8, gpu=l4_gpu, requested_engine="llama_cpp")
    _, llama_plans = ColabOneLlamaCppAdapter.build_launch_plans(
        rt,
        tmp_path / "llama-server",
        "b13132",
        q8,
        tmp_path / "model.gguf",
        l4_gpu,
        rec,
        base_env={},
        engine_base=tmp_path,
    )
    assert len(llama_plans) >= 3
    for p in llama_plans:
        assert p.kv_cache_mode != "f16"
        validated = ColabOneLoadOptions(kv_cache_mode=p.kv_cache_mode)
        assert validated.kv_cache_mode == p.kv_cache_mode

    # 5. SGLang Plan 3 compatibility fallback uses Triton + PyTorch sampling without custom parsers.
    fp8 = _qwen4_fp8_safetensors_spec()
    model_dir = tmp_path / "models" / fp8.id
    model_dir.mkdir(parents=True, exist_ok=True)
    entry_file = model_dir / "model-00001-of-00002.safetensors"
    entry_file.write_bytes(b"x")
    h100_gpu = {"name": "NVIDIA H100 80GB HBM3", "compute_cap": "9.0", "total_mib": 81559, "used_mib": 500}
    rec_sg = recommend_colabone_inference_plan(fp8, gpu=h100_gpu, host_ram_avail_mib=150000, context_length=32768)
    sg_plans = ColabOneSGLangAdapter.build_launch_plans(
        tmp_path / "python", "1.0.0", fp8, entry_file, h100_gpu, rec_sg, drafter_dir=None, base_env={}
    )
    compat = sg_plans[-1]
    assert "--attention-backend" in compat.args and "triton" in compat.args
    assert "--sampling-backend" in compat.args and "pytorch" in compat.args
    assert "--reasoning-parser" not in compat.args
    assert "--tool-call-parser" not in compat.args


def test_drafter_download_initializes_and_clears_transfer_and_blocks_traversal(tmp_path):
    synth_cat = tmp_path / "cat"
    synth_cat.mkdir()
    payload_bytes = b'{"model_type":"dflash2"}'
    sha = hashlib.sha256(payload_bytes).hexdigest()
    (synth_cat / "engine.json").write_text(
        json.dumps(
            {
                "tag": "b13132",
                "assets": [],
                "drafters": [
                    {
                        "id": "demo-dflash2",
                        "repo": "RadixArk/demo",
                        "revision": "a" * 40,
                        "files": [
                            {
                                "path": "config.json",
                                "size": len(payload_bytes),
                                "sha256": sha,
                                "role": "config",
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (synth_cat / "presets.json").write_text("[]", encoding="utf-8")
    rt = ColabOneRuntime(tmp_path / "remote", synth_cat)
    task = ColabOneTask("load", "qwen4-35b-a3b-q8")
    assert task.transfer is None

    # Path traversal in drafter_id is rejected before touching disk.
    with pytest.raises(ValueError, match="草稿模型 ID 不合法"):
        prepare_colabone_drafter(rt, task, "../escape")

    # End-to-end offline HTTP download initializes task.transfer and clears it afterward.
    class _FakeStreamResp:
        status_code = 200
        headers = {"Content-Length": str(len(payload_bytes))}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size=1024):
            yield payload_bytes

    fake_http = MagicMock()
    fake_http.get.return_value = _FakeStreamResp()
    rt.http = fake_http
    out_dir = prepare_colabone_drafter(rt, task, "demo-dflash2", hf_token="hf_test_token")
    assert out_dir is not None
    assert (out_dir / "config.json").read_bytes() == payload_bytes
    assert task.transfer is None
    # Verify Authorization header forwarded when hf_token is given.
    call_headers = fake_http.get.call_args.kwargs.get("headers") or {}
    assert call_headers.get("Authorization") == "Bearer hf_test_token"


def test_seppia_startup_timeout_falls_back_to_llama_cpp_preserving_auto_options(
    tmp_path, monkeypatch
):
    from server.inference_engines import ColabOneEngineLaunchPlan

    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog")
    iq4 = _qwen4_gguf_spec(
        spec_id="qwen4-timeout-test",
        name="Qwen4-35B-A3B (UD-IQ4_XS)",
        quant="UD-IQ4_XS",
        shard1_gb=18.3,
        shard2_gb=11.4,
        ctx=16384,
    )
    rt.add_model(iq4.model_dump())
    model_dir = rt.models_dir / iq4.id
    model_dir.mkdir(parents=True, exist_ok=True)
    for f in iq4.files:
        p = model_dir / f.path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"GGUF")

    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "used_mib": 300}
    monkeypatch.setattr(rt, "gpu_info", lambda: dict(l4_gpu))
    monkeypatch.setattr(rt, "host_memory_mib", lambda: 48000)
    monkeypatch.setattr(rt, "_warmup_llama", lambda task, proc, mid: "")

    seppia_bin = tmp_path / "fake-seppia"
    seppia_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    seppia_bin.chmod(0o755)
    llama_bin = tmp_path / "fake-llama"
    llama_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    llama_bin.chmod(0o755)

    monkeypatch.setattr(
        "server.runtime.prepare_colabone_drafter", lambda *a, **kw: None
    )
    monkeypatch.setattr(
        "server.runtime.ColabOneSeppiaAdapter.prepare",
        classmethod(lambda cls, runtime, task: (seppia_bin, "v0.6.4")),
    )
    monkeypatch.setattr(
        "server.runtime.ColabOneSeppiaAdapter.build_launch_plans",
        classmethod(
            lambda cls, *a, **kw: [
                ColabOneEngineLaunchPlan(
                    engine_id="seppia",
                    engine_version="v0.6.4",
                    label="Seppia Hang Test",
                    args=[str(seppia_bin), "serve"],
                    env={},
                    effective_ctx=16384,
                    speculative_mode="mtp",
                    kv_cache_mode="q8_0",
                    startup_timeout_seconds=0,
                )
            ]
        ),
    )
    monkeypatch.setattr(
        "server.runtime.ColabOneStrataAdapter.prepare",
        classmethod(lambda cls, runtime, task: (_ for _ in ()).throw(RuntimeError("Simulated Strata unavailable"))),
    )
    monkeypatch.setattr(
        "server.runtime.ColabOneLlamaCppAdapter.prepare",
        classmethod(lambda cls, runtime, task: (llama_bin, "b13132")),
    )

    class _FakeProc:
        def __init__(self):
            self.terminated = False

        def poll(self):
            return None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return 0

        def kill(self):
            self.terminated = True

    started: list[tuple[str, _FakeProc]] = []

    def fake_start(task, args, **kwargs):
        p = _FakeProc()
        started.append((Path(args[0]).name, p))
        rt.proc = p
        return p

    monkeypatch.setattr(rt, "_start_engine", fake_start)

    class _HealthOk:
        status_code = 200

    class _FakeSession:
        def get(self, url, timeout=2):
            return _HealthOk()

    monkeypatch.setattr(rt, "_http_session", lambda: _FakeSession())

    task = ColabOneTask("load", iq4.id)
    rt._load(task, iq4)

    # First attempt was hung Seppia (timed out immediately with timeout=0), then fallback to llama.cpp succeeded.
    assert started[0][0] == "fake-seppia"
    assert started[0][1].terminated is True
    assert started[-1][0] == "fake-llama"
    assert rt.loaded == iq4.id
    # User's requested options remain 'auto', while llm_engine exposes concrete fallback metadata.
    assert rt.active_options["engine"] == "auto"
    assert rt.active_options["speculative_mode"] == "auto"
    assert rt.active_options["kv_cache_mode"] == "auto"
    st = rt.status()
    assert st["llm_engine"]["id"] == "llama_cpp"
    assert "超时" in st["llm_engine"]["fallback_reason"]
    rt.unload()
    assert rt.status()["llm_engine"] is None


def test_first_principles_physical_vram_and_ultra_long_context(tmp_path):
    q6 = _qwen4_gguf_spec(quant="Q6_K", shard1_gb=27.0, shard2_gb=15.8)
    q8 = _qwen4_gguf_spec(quant="Q8_0", shard1_gb=21.6, shard2_gb=12.1)
    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "used_mib": 300}
    h100_gpu = {"name": "NVIDIA H100 80GB HBM3", "compute_cap": "9.0", "total_mib": 81559, "used_mib": 500}

    # 1. Qwen4 Q6_K on L4: auto selects Seppia with 0-VRAM Host PLE (~15.8 GiB) excluded from active VRAM and elastic SealKV.
    rec_256k = recommend_colabone_inference_plan(q6, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=262144)
    assert rec_256k["effective_engine"] == "seppia"
    assert rec_256k["kv_cache_mode"] == "seal4"
    assert rec_256k["memory"]["elastic_kv"] is True
    assert rec_256k["memory"]["supports_ultra_long_ctx"] is True
    assert 15500 <= rec_256k["memory"]["host_ple_mib"] <= 16500
    assert 27000 <= rec_256k["memory"]["active_weight_mib"] <= 28200
    assert 1200 <= rec_256k["memory"]["kv_delta_from_8k_mib"] <= 1700

    rec_512k = recommend_colabone_inference_plan(q6, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=524288)
    assert rec_512k["kv_cache_mode"] == "seal3"
    assert 2000 <= rec_512k["memory"]["kv_delta_from_8k_mib"] <= 2600

    rec_1m = recommend_colabone_inference_plan(q6, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=1048576)
    assert rec_1m["kv_cache_mode"] == "seal2"
    assert 3000 <= rec_1m["memory"]["kv_delta_from_8k_mib"] <= 3700

    # 2. Single-file / Hub-summary Qwen4 UD-IQ4_XS (30 GiB total) splits ~35% Host PLE and fits full VRAM on L4.
    iq4_summary = {
        "id": "qwen4-iq4-summary",
        "name": "Qwen4-35B-A3B-UD-IQ4_XS",
        "repo": "unsloth/Qwen4-35B-A3B-GGUF",
        "filename": "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf",
        "format": "gguf",
        "size": int(30.0 * 1024**3),
    }
    rec_iq4_l4 = recommend_colabone_inference_plan(iq4_summary, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=8192)
    assert rec_iq4_l4["memory"]["host_ple_mib"] >= 10000
    assert rec_iq4_l4["memory"]["estimated_vram_mib"] < 23000
    assert rec_iq4_l4["full_vram"] is True

    # 3. llama.cpp unlocks ultra-long context for hybrid families and auto-selects Q4_0 KV for non-MLA >= 256K.
    rec_llama_512k = recommend_colabone_inference_plan(
        q8,
        gpu=h100_gpu,
        host_ram_avail_mib=150000,
        context_length=524288,
        requested_engine="llama_cpp",
        requested_kv_cache="auto",
    )
    assert rec_llama_512k["effective_engine"] == "llama_cpp"
    assert rec_llama_512k["kv_cache_mode"] == "q4_0"
    assert rec_llama_512k["memory"]["supports_ultra_long_ctx"] is True
    assert rec_llama_512k["memory"]["elastic_kv"] is False

    # Verify _build_llama_load_plans honors auto-selected q4_0 KV cache flags.
    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog")
    q8_512k = _qwen4_gguf_spec(quant="Q8_0", shard1_gb=21.6, shard2_gb=12.1, ctx=524288)
    _needs_hybrid, plans = rt._build_llama_load_plans(
        tmp_path / "llama-server",
        q8_512k,
        tmp_path / "model.gguf",
        h100_gpu,
    )
    assert "--cache-type-k" in plans[0][1]
    k_idx = plans[0][1].index("--cache-type-k")
    v_idx = plans[0][1].index("--cache-type-v")
    assert plans[0][1][k_idx + 1] == "q4_0"
    assert plans[0][1][v_idx + 1] == "q4_0"

    # 4. MLA models (DeepSeek-V4) stay on Q8_0 KV in llama.cpp even at 512K.
    ds_mla = {
        "id": "deepseek-v4-q4",
        "name": "DeepSeek-V4-Q4_K_M",
        "description": "DeepSeek-V4 MLA MoE",
        "format": "gguf",
        "size": int(45 * 1024**3),
    }
    rec_mla = recommend_colabone_inference_plan(
        ds_mla,
        gpu=h100_gpu,
        host_ram_avail_mib=150000,
        context_length=524288,
        requested_engine="llama_cpp",
        requested_kv_cache="auto",
    )
    assert rec_mla["kv_cache_mode"] == "q8_0"
    assert rec_mla["memory"]["supports_ultra_long_ctx"] is True


def test_seppia_stats_telemetry_extraction_and_fail_open(tmp_path):
    sample_stats = {
        "last_request": {
            "prompt_tokens": 11806,
            "reused_tokens": 1806,
            "generated_tokens": 64,
            "prefill_s": 4.0,
            "decode_s": 0.32,
            "ttft_s": 4.05,
            "prefill_tok_s": 2500.0,
            "decode_tok_s": 200.0,
            "spec_rounds": 16,
            "spec_accepted_tokens": 48,
            "spec_tokens_per_round": 4.0,
        }
    }
    parsed = _extract_seppia_stats_timings(
        sample_stats,
        expected_prompt_tokens=11806,
        expected_completion_tokens=64,
    )
    assert parsed["prompt_n"] == 10000
    assert parsed["cache_n"] == 1806
    assert parsed["predicted_n"] == 64
    assert parsed["prompt_per_second"] == 2500.0
    assert parsed["predicted_per_second"] == 200.0
    assert parsed["ttft_ms"] == pytest.approx(4050.0)
    assert parsed["spec_tokens_per_round"] == 4.0

    # Rejects stale mismatched stats when token counts diverge, missing prompt/gen when expected > 0, or zero-timing dicts.
    assert (
        _extract_seppia_stats_timings(
            sample_stats,
            expected_prompt_tokens=500,
            expected_completion_tokens=64,
        )
        == {}
    )
    assert (
        _extract_seppia_stats_timings(
            {"last_request": {"prefill_tok_s": 2500.0}},
            expected_prompt_tokens=500,
            expected_completion_tokens=10,
        )
        == {}
    )
    assert (
        _extract_seppia_stats_timings(
            {"last_request": {"prompt_tokens": 0, "reused_tokens": 0, "generated_tokens": 0}}
        )
        == {}
    )

    # Handles 100% KV cache hit (prefill_s == 0) + 1-token reply gracefully.
    cached_stats = {
        "last_request": {
            "prompt_tokens": 4096,
            "reused_tokens": 4096,
            "generated_tokens": 1,
            "prefill_s": 0.0,
            "decode_s": 0.0,
            "ttft_s": 0.04,
            "prefill_tok_s": 0.0,
            "decode_tok_s": 0.0,
        }
    }
    parsed_cached = _extract_seppia_stats_timings(
        cached_stats, expected_prompt_tokens=4096, expected_completion_tokens=1
    )
    assert parsed_cached["prompt_n"] == 0
    assert parsed_cached["cache_n"] == 4096
    assert "prompt_per_second" not in parsed_cached
    assert "predicted_per_second" not in parsed_cached
    assert parsed_cached["ttft_ms"] == pytest.approx(40.0)

    # Gateway fetches /v1/stats only for Seppia, populates _finalize_request metrics, and fails open on errors.
    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog")
    api = ColabOnePublicGateway(rt)

    class _FakeStatsResp:
        status_code = 200

        def json(self):
            return sample_stats

    class _FakeHttp:
        def __init__(self, should_fail: bool = False):
            self.calls = 0
            self.should_fail = should_fail

        async def get(self, url, timeout=1.5):
            self.calls += 1
            assert url == "http://127.0.0.1:8081/v1/stats"
            if self.should_fail:
                raise RuntimeError("connection refused")
            return _FakeStatsResp()

    # Non-Seppia engine skips HTTP call completely.
    rt.active_llm_engine = {"id": "llama_cpp", "name": "llama.cpp"}
    http_skip = _FakeHttp()
    assert (
        asyncio.run(
            api._fetch_seppia_last_request_timings(
                http_skip, expected_prompt_tokens=11806, expected_completion_tokens=64
            )
        )
        is None
    )
    assert http_skip.calls == 0

    # Seppia engine populates prompt_tokens_per_second, tokens_per_second, and ttft_ms via _finalize_request.
    rt.active_llm_engine = {"id": "seppia", "name": "Seppia"}
    http_ok = _FakeHttp()
    timings = asyncio.run(
        api._fetch_seppia_last_request_timings(
            http_ok, expected_prompt_tokens=11806, expected_completion_tokens=64
        )
    )
    assert http_ok.calls == 1
    assert timings is not None

    metric, acc = api._init_slot_metric("responses", "colabone/qwen4", False)
    slot = {"metric": metric, "acc": acc}
    api._finalize_request(
        slot,
        state="completed",
        usage_override={"prompt_tokens": 11806, "completion_tokens": 64},
        timings_override=timings,
    )
    assert metric["prompt_tokens_per_second"] == 2500.0
    assert metric["tokens_per_second"] == 200.0
    assert metric["ttft_ms"] == 4050
    assert metric["estimated"] is False

    # When usage_override is omitted, prompt_tokens recovers full prompt_n + cache_n.
    metric_no_usage, acc_no_usage = api._init_slot_metric("chat", "colabone/qwen4", False)
    api._finalize_request(
        {"metric": metric_no_usage, "acc": acc_no_usage},
        state="completed",
        timings_override=timings,
    )
    assert metric_no_usage["prompt_tokens"] == 11806

    # Fail-open when /v1/stats raises an error.
    http_err = _FakeHttp(should_fail=True)
    assert (
        asyncio.run(
            api._fetch_seppia_last_request_timings(
                http_err, expected_prompt_tokens=11806, expected_completion_tokens=64
            )
        )
        is None
    )
    assert http_err.calls == 1


def test_exl3_seppia_embed_host_and_strata_adapter_end_to_end(tmp_path, monkeypatch):
    sha = "e" * 64
    rev = "f" * 40
    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "used_mib": 300}
    g4_gpu = {"name": "NVIDIA RTX PRO 6000 Blackwell", "compute_cap": "12.0", "total_mib": 97887, "used_mib": 400}
    t4_gpu = {"name": "Tesla T4", "compute_cap": "7.5", "total_mib": 15360, "used_mib": 256}

    # 1. Mia-AiLab EXL3-24GB: 18.51 GiB GPU + 38.15 GiB BF16 Host PLE -> Seppia full-VRAM + DFlash2 (no native MTP).
    exl3 = ModelSpec(
        id="qwen4-35b-a3b-exl3",
        name="Qwen4-35B-A3B (EXL3-24GB)",
        description="35B-A3B MoE + 20B BF16 PLE / EXL3 4.0bpw",
        min_vram_mib=21000,
        context_length=131072,
        format="safetensors",
        files=[
            ModelFile(
                repo="Mia-AiLab/Qwen4-35B-A3B-EXL3-24GB",
                revision=rev,
                path="model-00001-of-00014.safetensors",
                size=int(56.66 * 1024**3),
                sha256=sha,
                role="model",
            ),
            ModelFile(
                repo="Mia-AiLab/Qwen4-35B-A3B-EXL3-24GB",
                revision=rev,
                path="config.json",
                size=4096,
                sha256="",
                role="config",
            ),
        ],
    )
    assert infer_safetensors_quantization("Mia-AiLab/Qwen4-35B-A3B-EXL3-24GB") == "EXL3"

    rec_l4_exl3 = recommend_colabone_inference_plan(exl3, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=131072)
    assert rec_l4_exl3["model_profile"]["quantization"] == "EXL3"
    assert rec_l4_exl3["model_profile"]["has_native_mtp"] is False
    assert rec_l4_exl3["effective_engine"] == "seppia"
    assert rec_l4_exl3["full_vram"] is True
    assert rec_l4_exl3["speculative_mode"] == "dflash2"
    assert rec_l4_exl3["speed_tier"] == "ultra"
    assert "180-280" in rec_l4_exl3["estimated_tps"]
    assert rec_l4_exl3["memory"]["host_ple_mib"] > 38000
    assert rec_l4_exl3["memory"]["active_weight_mib"] < 20000
    assert rec_l4_exl3["warnings"] == []

    # Low host RAM rejects EXL3 on Seppia (38.15 GiB BF16 PLE cannot fit in 12 GiB RAM); SGLang rejects EXL3 too.
    rec_low_ram_exl3 = recommend_colabone_inference_plan(exl3, gpu=l4_gpu, host_ram_avail_mib=12000, context_length=16384)
    cand_map = {c["id"]: c for c in rec_low_ram_exl3["candidates"]}
    assert cand_map["seppia"]["available"] is False
    assert cand_map["sglang"]["available"] is False

    # Plain BF16 Safetensors must NOT falsely register as a Seppia fast kernel.
    bf16_st = ModelSpec(
        id="qwen4-bf16",
        name="Qwen4-35B-A3B-BF16",
        format="safetensors",
        context_length=16384,
        files=[
            ModelFile(
                repo="Qwen/Qwen4-35B-A3B-BF16",
                revision=rev,
                path="model-00001-of-00002.safetensors",
                size=int(70 * 1024**3),
                sha256=sha,
                role="model",
            ),
        ],
    )
    rec_bf16_l4 = recommend_colabone_inference_plan(bf16_st, gpu=l4_gpu, host_ram_avail_mib=48000)
    assert rec_bf16_l4["memory"]["seppia_fast_kernel"] is False

    # 2. Dynamic Seppia --embed-host (off on spacious G4, on on tight L4) + Plan 2 seal3 -> Plan 3 seal2.
    fake_sep = tmp_path / "seppia"
    fake_sep.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_sep.chmod(0o755)
    q4 = _qwen4_gguf_spec(quant="Q4_K_M", shard1_gb=19.6, shard2_gb=12.1, ctx=32768)
    rec_g4_q4 = recommend_colabone_inference_plan(q4, gpu=g4_gpu, host_ram_avail_mib=150000, context_length=32768)
    assert rec_g4_q4["tuning"]["seppia_embed_host"] is False
    g4_sep_plans = ColabOneSeppiaAdapter.build_launch_plans(
        fake_sep, "v0.6.4", q4, tmp_path / "m.gguf", g4_gpu, rec_g4_q4, drafter_dir=None, base_env={}, engine_base=tmp_path
    )
    eh_idx = g4_sep_plans[0].args.index("--embed-host")
    assert g4_sep_plans[0].args[eh_idx + 1] == "off"
    assert any(p.kv_cache_mode == "seal3" for p in g4_sep_plans)
    assert g4_sep_plans[-1].kv_cache_mode == "seal2"

    rec_l4_q4 = recommend_colabone_inference_plan(q4, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=32768)
    assert rec_l4_q4["tuning"]["seppia_embed_host"] is True
    l4_sep_plans = ColabOneSeppiaAdapter.build_launch_plans(
        fake_sep, "v0.6.4", q4, tmp_path / "m.gguf", l4_gpu, rec_l4_q4, drafter_dir=None, base_env={}, engine_base=tmp_path
    )
    eh_idx_l4 = l4_sep_plans[0].args.index("--embed-host")
    assert l4_sep_plans[0].args[eh_idx_l4 + 1] == "on"

    # 3. ColabOneStrataAdapter: cached prepare reuse (100% offline), GGUF split/pack workspace, launch plans with --ple-io direct, fatal errors.
    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog")

    class _NoNetworkHttp:
        def get(self, *args, **kwargs):
            raise AssertionError("Unit test must stay 100% offline")

    rt.http = _NoNetworkHttp()
    strata_cat = load_colabone_engine_catalog(ROOT / "catalog")["engines"]["strata"]
    strata_tag = strata_cat["tag"]
    ctrl_dir = rt.root / "engine" / f"strata-control-{strata_tag}"
    (ctrl_dir / "serve").mkdir(parents=True, exist_ok=True)
    (ctrl_dir / "serve" / "server.py").write_text("# mock\n", encoding="utf-8")
    (ctrl_dir / "tools").mkdir(parents=True, exist_ok=True)
    (ctrl_dir / "tools" / "qwen4_split_gguf.py").write_text("# mock\n", encoding="utf-8")
    (ctrl_dir / "tools" / "iq_pack.py").write_text("# mock\n", encoding="utf-8")
    (ctrl_dir / ".complete").write_text("ok\n", encoding="utf-8")
    shape_dir = rt.root / "engine" / f"strata-q4_lite-{strata_tag}"
    shape_dir.mkdir(parents=True, exist_ok=True)
    # Upstream tarball ships both `strata-q4-lite` (.strata-only) and `strata` (GGUF);
    # verify _find_engine_binary strictly ignores `strata-q4-lite` and picks `strata`.
    wrong_bin = shape_dir / "strata-q4-lite"
    wrong_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    wrong_bin.chmod(0o755)
    assert ColabOneStrataAdapter._find_engine_binary(shape_dir) is None
    strata_bin = shape_dir / "strata"
    strata_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    strata_bin.chmod(0o755)
    (shape_dir / ".complete").write_text("ok\n", encoding="utf-8")
    # Bundled self-contained python inside strata-control is preferred over sys.executable.
    bundled_py = ctrl_dir / "python" / "bin" / "python3"
    bundled_py.parent.mkdir(parents=True, exist_ok=True)
    bundled_py.write_text("#!/bin/sh\n", encoding="utf-8")
    bundled_py.chmod(0o755)

    q8 = _qwen4_gguf_spec(quant="Q8_0", shard1_gb=35.6, shard2_gb=20.3, ctx=32768)
    task = ColabOneTask("load", model_id=q8.id)
    out_ctrl, out_bin, out_ver, out_shape = ColabOneStrataAdapter.prepare(
        rt, task, arch_family="qwen4-35b-a3b"
    )
    assert out_ctrl == ctrl_dir
    assert out_bin == strata_bin
    assert out_ver == strata_tag
    assert out_shape == "q4_lite"

    # Workspace prep runs mocked qwen4_split_gguf.py + iq_pack.py once, then reuses cached artifacts.
    model_dir = rt.models_dir / q8.id
    model_dir.mkdir(parents=True, exist_ok=True)
    s1 = model_dir / q8.files[0].path
    s2 = model_dir / q8.files[1].path
    s1.write_bytes(b"GGUF1")
    s2.write_bytes(b"GGUF2")
    prep_calls: list[list[str]] = []

    def _fake_run_cancellable(cmd, task, **kwargs):
        prep_calls.append(list(cmd))
        out_path = Path(cmd[cmd.index("--out") + 1])
        if str(cmd[1]).endswith("iq_pack.py"):
            out_path.mkdir(parents=True, exist_ok=True)
            (out_path / "native_experts.txt").write_text("ok\n", encoding="utf-8")
            (out_path / "tokenizer").mkdir(exist_ok=True)
        else:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(b"TRUNK")
        return 0, ""

    monkeypatch.setattr("server.inference_engines._run_cancellable_subprocess", _fake_run_cancellable)
    ws1 = ColabOneStrataAdapter.prepare_gguf_workspace(rt, task, out_ctrl, q8, s1, out_shape)
    assert ws1["trunk"] is not None and ws1["trunk"].exists()
    assert ws1["ple_shard"] == s2
    assert ws1["pack"] is not None and ws1["pack"].is_dir()
    assert ws1["tokenizer"] is not None and ws1["tokenizer"].is_dir()
    assert len(prep_calls) == 2
    # Second call hits cache with zero subprocess invocations.
    ws2 = ColabOneStrataAdapter.prepare_gguf_workspace(rt, task, out_ctrl, q8, s1, out_shape)
    assert ws2 == ws1
    assert len(prep_calls) == 2

    rec_t4_q8 = recommend_colabone_inference_plan(q8, gpu=t4_gpu, host_ram_avail_mib=12000, context_length=32768)
    assert rec_t4_q8["effective_engine"] == "strata"
    assert rec_t4_q8["tuning"]["strata_ple_io"] == "direct"
    strata_plans = ColabOneStrataAdapter.build_launch_plans(
        rt,
        out_ctrl,
        out_bin,
        out_ver,
        out_shape,
        q8,
        ws1,
        t4_gpu,
        rec_t4_q8,
        base_env={},
        engine_base=rt.root / "engine",
    )
    assert len(strata_plans) >= 2
    p0 = strata_plans[0]
    assert p0.engine_id == "strata"
    assert p0.args[0] == str(bundled_py)
    assert p0.args[1:6] == ["-m", "serve.server", "--engine", "strata", "--config"]
    assert "--no-api-key" in p0.args
    assert "--offline" in p0.args
    assert p0.speculative_mode == "off"
    assert prep_calls[0][0] == str(bundled_py)
    cfg_path = Path(p0.args[p0.args.index("--config") + 1])
    cfg_data = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert cfg_data["backend"] == "cuda"
    assert cfg_data["lib_dirs"] == [str(strata_bin.parent)]
    assert cfg_data["sampling"]["temperature"] == round(float(q8.temperature), 3)
    ea = cfg_data["args"]
    assert "--ple-io" in ea and "direct" in ea
    assert "--ple-gguf" in ea and str(s2) in ea
    assert "--pack" in ea and str(ws1["pack"]) in ea
    assert "--expert-cache" in ea and "auto" in ea
    assert p0.extra["ple_io"] == "direct"
    # Plan 3 fallback preserves --ple-io direct so T4 13G RAM is never OOMed.
    p2 = strata_plans[-1]
    p2_cfg = json.loads(Path(p2.args[p2.args.index("--config") + 1]).read_text(encoding="utf-8"))
    assert "--ple-io" in p2_cfg["args"] and "direct" in p2_cfg["args"]
    assert p2.extra["ple_io"] == "direct"
    assert ColabOneStrataAdapter.is_fatal_error("invalid gguf magic") is True
    assert ColabOneStrataAdapter.is_fatal_error("temporary cuda oom") is False


def test_forensic_review_strata_kv_disk_guard_exl3_unsupported_and_health_loaded(
    tmp_path, monkeypatch
):
    from collections import namedtuple
    from common.inference_engine import infer_colabone_model_profile
    from server.inference_engines import ColabOneEngineLaunchPlan

    # 1. Strata _map_kv_quant only emits real upstream `strata` GGUF `--kv` choices.
    valid_strata_kv = {"fp16", "int8", "k8v4", "fp8", "q4_0"}
    for mode in ("bf16", "q8_0", "seal4", "seal3", "seal2", "q4_0", "unknown"):
        assert ColabOneStrataAdapter._map_kv_quant(mode) in valid_strata_kv
    assert ColabOneStrataAdapter._map_kv_quant("seal4") == "k8v4"
    assert ColabOneStrataAdapter._map_kv_quant("seal3") == "q4_0"
    assert ColabOneStrataAdapter._map_kv_quant("seal2") == "q4_0"

    # 1b. Reversed 2-shard GGUF order still resolves exact shard1=primary, shard2=PLE.
    rev_q8 = ModelSpec(
        id="qwen4-reversed-shards",
        name="Qwen4-35B-A3B (Q8_0)",
        format="gguf",
        files=[
            ModelFile(
                repo="unsloth/Qwen4-35B-A3B-GGUF",
                revision="e" * 40,
                path="Q8_0/Qwen4-35B-A3B-Q8_0-00002-of-00002.gguf",
                size=int(20.0 * 1024**3),
                sha256="a" * 64,
                role="shard",
            ),
            ModelFile(
                repo="unsloth/Qwen4-35B-A3B-GGUF",
                revision="e" * 40,
                path="Q8_0/Qwen4-35B-A3B-Q8_0-00001-of-00002.gguf",
                size=int(35.0 * 1024**3),
                sha256="b" * 64,
                role="model",
            ),
        ],
    )
    rev_prof = infer_colabone_model_profile(rev_q8)
    assert rev_prof["primary_bytes"] == int(35.0 * 1024**3)
    assert rev_prof["ple_bytes"] == int(20.0 * 1024**3)

    # 1c. Seppia fallback Plans 2+ reclaim ~970 MiB VRAM with `--embed-host on`, and
    #     plain-decode (`speculative_mode="off"`) >32K still emits a 32K safety net.
    g4_gpu = {"name": "NVIDIA RTX PRO 6000 Blackwell", "compute_cap": "12.0", "total_mib": 97887, "used_mib": 500}
    q4_big = _qwen4_gguf_spec(spec_id="qwen4-g4-fb", quant="Q4_K_M", shard1_gb=19.6, shard2_gb=12.1, ctx=131072)
    q4_big = q4_big.model_copy(update={"speculative_mode": "off"})
    rec_g4_off = recommend_colabone_inference_plan(
        q4_big, gpu=g4_gpu, host_ram_avail_mib=150000, context_length=131072, requested_speculative="off"
    )
    assert rec_g4_off["tuning"]["seppia_embed_host"] is False
    sep_bin = tmp_path / "seppia-fb"
    sep_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    sep_bin.chmod(0o755)
    g4_plans = ColabOneSeppiaAdapter.build_launch_plans(
        sep_bin, "v0.6.4", q4_big, tmp_path / "m.gguf", g4_gpu, rec_g4_off, drafter_dir=None, base_env={}, engine_base=tmp_path
    )
    assert g4_plans[0].args[g4_plans[0].args.index("--embed-host") + 1] == "off"
    for fb_plan in g4_plans[1:]:
        assert fb_plan.args[fb_plan.args.index("--embed-host") + 1] == "on"
    assert g4_plans[-1].effective_ctx == 32768
    assert g4_plans[-1].kv_cache_mode == "seal2"

    # 2. EXL3 on unsupported GPUs (H100 / T4 / A100) stays on Seppia, emits engine_unsupported_on_gpu,
    #    clears estimated_tps / fallback_engines / precision_note, and runtime._load fails fast.
    sha = "d" * 64
    rev = "e" * 40
    exl3 = ModelSpec(
        id="qwen4-35b-a3b-exl3-test",
        name="Qwen4-35B-A3B (EXL3-24GB)",
        format="safetensors",
        context_length=131072,
        files=[
            ModelFile(
                repo="Mia-AiLab/Qwen4-35B-A3B-EXL3-24GB",
                revision=rev,
                path="model-00001-of-00004.safetensors",
                size=int(57.6 * 1024**3),
                sha256=sha,
                role="model",
            ),
        ],
    )
    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "used_mib": 300}
    h100_gpu = {"name": "NVIDIA H100 80GB HBM3", "compute_cap": "9.0", "total_mib": 81559, "used_mib": 500}
    t4_gpu = {"name": "Tesla T4", "compute_cap": "7.5", "total_mib": 15360, "used_mib": 300}

    # L4 + EXL3 @ 128K smoothly selects seal4 for safe CUDA allocator headroom; @ 32K keeps lossless bf16.
    rec_l4_128k = recommend_colabone_inference_plan(exl3, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=131072)
    assert rec_l4_128k["effective_engine"] == "seppia"
    assert rec_l4_128k["kv_cache_mode"] == "seal4"
    rec_l4_32k = recommend_colabone_inference_plan(exl3, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=32768)
    assert rec_l4_32k["kv_cache_mode"] == "bf16"

    for bad_gpu, ram in ((h100_gpu, 150000), (t4_gpu, 12000)):
        rec_bad = recommend_colabone_inference_plan(exl3, gpu=bad_gpu, host_ram_avail_mib=ram, context_length=32768)
        assert rec_bad["effective_engine"] == "seppia"
        assert all(not c["available"] for c in rec_bad["candidates"])
        assert rec_bad["estimated_tps"] == ""
        assert rec_bad["fallback_engines"] == []
        assert rec_bad["speculative_mode"] == "off"
        assert rec_bad["precision_note"] == ""
        assert [w["code"] for w in rec_bad["warnings"]] == ["engine_unsupported_on_gpu"]

    # runtime._load fails fast on EXL3 + H100 without attempting to prepare any engine.
    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog")
    rt.add_model(exl3.model_dump())
    exl3_path = rt.models_dir / exl3.id / exl3.files[0].path
    exl3_path.parent.mkdir(parents=True, exist_ok=True)
    exl3_path.write_bytes(b"ST")
    monkeypatch.setattr(rt, "gpu_info", lambda: dict(h100_gpu))
    monkeypatch.setattr(rt, "host_memory_mib", lambda: 150000)
    monkeypatch.setattr(
        ColabOneSeppiaAdapter,
        "prepare",
        classmethod(lambda cls, *a, **kw: (_ for _ in ()).throw(AssertionError("should fail fast"))),
    )
    with pytest.raises(RuntimeError, match="sm_86 / sm_89"):
        rt._load(ColabOneTask("load", model_id=exl3.id), exl3)

    # 3. Strata advisor reports speculative_mode == "off" and maps seal* KV cleanly.
    q8 = _qwen4_gguf_spec(
        spec_id="qwen4-35b-a3b-q8-strata-test",
        quant="Q8_0",
        shard1_gb=35.6,
        shard2_gb=20.3,
        ctx=32768,
    )
    rec_strata = recommend_colabone_inference_plan(
        q8,
        gpu=t4_gpu,
        host_ram_avail_mib=12000,
        requested_engine="strata",
        requested_speculative="mtp",
        requested_kv_cache="seal3",
    )
    assert rec_strata["effective_engine"] == "strata"
    assert rec_strata["speculative_mode"] == "off"
    assert rec_strata["kv_cache_mode"] == "q4_0"
    assert rec_strata["memory"]["elastic_kv"] is False

    # 4. Strata prepare_gguf_workspace disk-space pre-check, secret/env sanitization, and atomic cleanup.
    ctrl_dir = tmp_path / "ctrl"
    (ctrl_dir / "tools").mkdir(parents=True, exist_ok=True)
    (ctrl_dir / "tools" / "qwen4_split_gguf.py").write_text("# mock\n", encoding="utf-8")
    bundled_py = ctrl_dir / "python" / "bin" / "python3"
    bundled_py.parent.mkdir(parents=True, exist_ok=True)
    bundled_py.write_text("#!/bin/sh\n", encoding="utf-8")
    bundled_py.chmod(0o755)
    src_model = tmp_path / "m-00001-of-00002.gguf"
    src_model.write_bytes(b"X" * 4096)
    DiskUsage = namedtuple("DiskUsage", ["total", "used", "free"])
    monkeypatch.setattr(
        "server.inference_engines.shutil.disk_usage",
        lambda _p: DiskUsage(10**10, 9 * 10**9, 1024 * 1024),
    )
    with pytest.raises(RuntimeError, match="远端磁盘剩余空间不足"):
        ColabOneStrataAdapter.prepare_gguf_workspace(
            rt, ColabOneTask("load", q8.id), ctrl_dir, q8, src_model, "q4_lite"
        )

    # Disk space OK, secrets & PYTHONHOME stripped from subprocess env, and failed split cleans up tmp file.
    monkeypatch.setenv("COLABONE_REMOTE_CONFIG", '{"token":"super-secret"}')
    monkeypatch.setenv("HF_TOKEN", "hf_super_secret")
    monkeypatch.setenv("TUNNEL_TOKEN", "cf_tunnel_secret")
    monkeypatch.setenv("PYTHONHOME", "/bad/pythonhome")
    monkeypatch.setattr(
        "server.inference_engines.shutil.disk_usage",
        lambda _p: DiskUsage(10**12, 10**11, 9 * 10**11),
    )
    captured_prep_env: dict[str, str] = {}

    def _fail_split(cmd, task, **kwargs):
        captured_prep_env.update(kwargs.get("env") or {})
        out_p = Path(cmd[cmd.index("--out") + 1])
        out_p.write_bytes(b"PARTIAL")
        return 1, "simulated split crash"

    monkeypatch.setattr("server.inference_engines._run_cancellable_subprocess", _fail_split)
    with pytest.raises(RuntimeError, match="Strata 主干切分失败"):
        ColabOneStrataAdapter.prepare_gguf_workspace(
            rt, ColabOneTask("load", q8.id), ctrl_dir, q8, src_model, "q4_lite"
        )
    assert "COLABONE_REMOTE_CONFIG" not in captured_prep_env
    assert "HF_TOKEN" not in captured_prep_env
    assert "TUNNEL_TOKEN" not in captured_prep_env
    assert "PYTHONHOME" not in captured_prep_env
    assert captured_prep_env.get("PYTHONPATH") == str(ctrl_dir)
    prep_root = rt.root / "engine" / "strata-prep" / q8.id
    assert not (prep_root / "trunk40.tmp.gguf").exists()
    assert not (prep_root / "trunk40.gguf").exists()

    # 5. runtime._load waits for Strata `/health` JSON `loaded: true` (does not declare ready on `loaded: false`).
    q8_t4 = q8.model_copy(update={"min_vram_mib": 0})
    rt2 = ColabOneRuntime(tmp_path / "remote2", ROOT / "catalog")
    rt2.add_model(q8_t4.model_dump())
    for f in q8_t4.files:
        p = rt2.models_dir / q8_t4.id / f.path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"GGUF")
    monkeypatch.setattr(rt2, "gpu_info", lambda: dict(t4_gpu))
    monkeypatch.setattr(rt2, "host_memory_mib", lambda: 12000)
    monkeypatch.setattr(rt2, "_warmup_llama", lambda *a, **kw: "")
    monkeypatch.setattr(
        "server.runtime.ColabOneStrataAdapter.prepare",
        classmethod(lambda cls, *a, **kw: (ctrl_dir, tmp_path / "strata", "v0.2.29", "q4_lite")),
    )
    monkeypatch.setattr(
        "server.runtime.ColabOneStrataAdapter.prepare_gguf_workspace",
        classmethod(lambda cls, *a, **kw: {"trunk": tmp_path / "t.gguf", "ple_shard": None, "pack": None, "tokenizer": None}),
    )
    monkeypatch.setattr(
        "server.runtime.ColabOneStrataAdapter.build_launch_plans",
        classmethod(
            lambda cls, *a, **kw: [
                ColabOneEngineLaunchPlan(
                    engine_id="strata",
                    engine_version="v0.2.29",
                    label="Strata Loaded Wait Test",
                    args=["python3", "-m", "serve.server"],
                    env={},
                    effective_ctx=32768,
                    speculative_mode="off",
                    kv_cache_mode="q8_0",
                    startup_timeout_seconds=10,
                )
            ]
        ),
    )

    class _AliveProc:
        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    def _start_fake(task, args, **kw):
        p = _AliveProc()
        rt2.proc = p
        return p

    monkeypatch.setattr(rt2, "_start_engine", _start_fake)
    health_calls = {"n": 0}

    class _StrataHealthResp:
        def __init__(self, loaded: bool):
            self.status_code = 200
            self._loaded = loaded

        def json(self):
            return {"status": "ok", "loaded": self._loaded}

    class _StrataHealthHttp:
        def get(self, url, timeout=2):
            health_calls["n"] += 1
            return _StrataHealthResp(loaded=health_calls["n"] >= 2)

    monkeypatch.setattr(rt2, "_http_session", lambda: _StrataHealthHttp())
    task2 = ColabOneTask("load", q8_t4.id)
    monkeypatch.setattr(task2.cancel, "wait", lambda _t: False)
    rt2._load(task2, q8_t4)
    assert health_calls["n"] == 2
    assert rt2.loaded == q8_t4.id
    assert rt2.active_llm_engine is not None and rt2.active_llm_engine["id"] == "strata"
    st2 = rt2.status()
    assert "llm_strata_engine" in st2["capabilities"]
    assert "llm_seal3_kv" in st2["capabilities"]

    # 6. Deleting a model also frees its Strata prep workspace and plan configs (preventing 35 GiB leaks).
    rt2.unload()
    strata_prep_dir = rt2.root / "engine" / "strata-prep" / q8_t4.id
    strata_prep_dir.mkdir(parents=True, exist_ok=True)
    (strata_prep_dir / "trunk40.gguf").write_bytes(b"TRUNK")
    strata_cfg_dir = rt2.root / "engine" / "strata-configs"
    strata_cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_file = strata_cfg_dir / f"strata-{q8_t4.id}-plan1.json"
    cfg_file.write_text("{}", encoding="utf-8")
    rt2.delete(q8_t4.id)
    assert not (rt2.models_dir / q8_t4.id).exists()
    assert not strata_prep_dir.exists()
    assert not cfg_file.exists()


def _write_minimal_gguf(
    path: Path,
    *,
    kvs: dict[str, int | str] | None = None,
    tensor_names: list[str] | None = None,
) -> Path:
    """Write a minimal spec-compliant GGUF v3 header for offline parser & PLE discovery tests."""
    import struct

    kv_items = list((kvs or {}).items())
    tensors = list(tensor_names or [])
    buf = bytearray()
    buf.extend(b"GGUF")
    buf.extend(struct.pack("<IQQ", 3, len(tensors), len(kv_items)))
    for key, val in kv_items:
        kb = key.encode("utf-8")
        buf.extend(struct.pack("<Q", len(kb)))
        buf.extend(kb)
        if isinstance(val, str):
            vb = val.encode("utf-8")
            buf.extend(struct.pack("<IQ", 8, len(vb)))
            buf.extend(vb)
        else:
            buf.extend(struct.pack("<II", 4, int(val)))
    for tname in tensors:
        tb = tname.encode("utf-8")
        buf.extend(struct.pack("<Q", len(tb)))
        buf.extend(tb)
        # n_dims=1, dim0=4, type=0 (F32), offset=0
        buf.extend(struct.pack("<IQII", 1, 4, 0, 0))
        buf.extend(struct.pack("<I", 0))  # pad offset u64 upper 4 bytes
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf)
    return path


def test_strata_expert_profile_gguf_ple_discovery_and_memory_flags(tmp_path, monkeypatch):
    import struct

    # 1. Pure-Python GGUF v3 header parser & PLE shard discovery (1-shard, 2-shard, 3-shard).
    # Also verify vision/clip auxiliary keys (clip.vision.block_count) NEVER overwrite the LLM architecture's block_count.
    single = _write_minimal_gguf(
        tmp_path / "single" / "Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf",
        kvs={
            "general.architecture": "qwen4exp",
            "qwen4exp.block_count": 41,
            "qwen4exp.expert_count": 256,
            "qwen4exp.nextn_predict_layers": 1,
            "clip.vision.block_count": 27,
        },
        tensor_names=["token_embd.weight", "per_layer_token_embd.weight"],
    )
    info = ColabOneStrataAdapter._inspect_gguf_header(single)
    assert info is not None
    assert info["arch"] == "qwen4exp"
    assert info["block_count"] == 41
    assert info["expert_count"] == 256
    assert info["nextn_predict_layers"] == 1
    assert info["has_ple"] is True
    assert ColabOneStrataAdapter._find_ple_shard(single) == single

    # Symlink destination is refused by _write_uniform_strp_profile.
    sym_target = tmp_path / "sym_target.bin"
    sym_target.write_bytes(b"original")
    sym_dest = tmp_path / "sym_profile.bin"
    sym_dest.symlink_to(sym_target)
    with pytest.raises(ValueError, match="符号链接"):
        ColabOneStrataAdapter._write_uniform_strp_profile(sym_dest, 40, 256)
    assert sym_target.read_bytes() == b"original"

    # 3-shard GGUF where PLE lives in shard 3 (00003-of-00003).
    s3_dir = tmp_path / "three_shards"
    s3_1 = _write_minimal_gguf(
        s3_dir / "Qwen4-35B-A3B-Q8_0-00001-of-00003.gguf",
        kvs={"qwen35moe.block_count": 40, "qwen35moe.expert_count": 256},
        tensor_names=["blk.0.ffn_gate_exps.weight"],
    )
    _write_minimal_gguf(
        s3_dir / "Qwen4-35B-A3B-Q8_0-00002-of-00003.gguf",
        tensor_names=["blk.20.ffn_gate_exps.weight"],
    )
    s3_3 = _write_minimal_gguf(
        s3_dir / "Qwen4-35B-A3B-Q8_0-00003-of-00003.gguf",
        tensor_names=["per_layer_token_embd.weight"],
    )
    assert ColabOneStrataAdapter._find_ple_shard(s3_1) == s3_3

    # 2. STRP v1 expert profile resolution: reuses geometry-matched bundled profile, rejects mismatched one.
    ctrl_dir = tmp_path / "ctrl"
    prep_dir = tmp_path / "prep"
    (ctrl_dir / "data").mkdir(parents=True, exist_ok=True)
    # Write a mismatched 48x512 profile under qwen4_strp_ranks.bin -> must be rejected for 40x256 trunk.
    bad_bundled = ctrl_dir / "data" / "qwen4_strp_ranks.bin"
    ColabOneStrataAdapter._write_uniform_strp_profile(bad_bundled, 48, 512)
    gen_prof = ColabOneStrataAdapter._ensure_expert_profile(ctrl_dir, prep_dir, single, "q4_lite")
    assert gen_prof is not None
    assert gen_prof == prep_dir / "expert-profile-40x256.bin"
    assert gen_prof.stat().st_size == 24 + 40 * 256 * 8
    magic, ver, nl, ne, slots, n_ranked = struct.unpack("<4s5I", gen_prof.read_bytes()[:24])
    assert (magic, ver, nl, ne, slots, n_ranked) == (b"STRP", 1, 40, 256, 10240, 10240)

    # Now place a geometry-matched 40x256 bundled profile -> reused directly.
    good_bundled = ctrl_dir / "data" / "qwen4_strp_ranks.bin"
    ColabOneStrataAdapter._write_uniform_strp_profile(good_bundled, 40, 256)
    reused_prof = ColabOneStrataAdapter._ensure_expert_profile(ctrl_dir, prep_dir, single, "q4_lite")
    assert reused_prof == good_bundled
    assert ColabOneStrataAdapter._ensure_expert_profile(ctrl_dir, prep_dir, single, "inkling2") is None

    # 3. Launch plans on L4 24G + 48G RAM + 512K ctx: --expert-profile, --kv-resident 32768, --ram-keep-gib 4,
    #    dedicated C++ stderr log path, Plan 2 drops --kv-resident + caps ctx at 128K, Plan 3 uses mmap PLE.
    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog")
    bundled_py = ctrl_dir / "python" / "bin" / "python3"
    bundled_py.parent.mkdir(parents=True, exist_ok=True)
    bundled_py.write_text("#!/bin/sh\n", encoding="utf-8")
    bundled_py.chmod(0o755)
    strata_bin = tmp_path / "strata-bin" / "strata"
    strata_bin.parent.mkdir(parents=True, exist_ok=True)
    strata_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    strata_bin.chmod(0o755)

    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "free_mib": 22500}
    q8_512k = _qwen4_gguf_spec(
        spec_id="qwen4-l4-512k-test",
        quant="Q8_0",
        shard1_gb=35.6,
        shard2_gb=20.3,
        ctx=524288,
    )
    rec_l4 = recommend_colabone_inference_plan(
        q8_512k,
        gpu=l4_gpu,
        host_ram_avail_mib=48000,
        context_length=524288,
    )
    assert rec_l4["effective_engine"] == "strata"
    assert rec_l4["tuning"]["strata_ple_io"] == "direct"
    monkeypatch.setattr(ColabOneStrataAdapter, "_supports_direct_io", classmethod(lambda cls, p: True))
    ws_l4 = {
        "trunk": single,
        "ple_shard": s3_3,
        "pack": tmp_path / "pack",
        "tokenizer": tmp_path / "pack" / "tokenizer",
        "expert_profile": None,  # Verify build_launch_plans auto-ensures profile even when omitted
    }
    plans_l4 = ColabOneStrataAdapter.build_launch_plans(
        rt,
        ctrl_dir,
        strata_bin,
        "v0.2.29",
        "q4_lite",
        q8_512k,
        ws_l4,
        l4_gpu,
        rec_l4,
        base_env={},
        engine_base=rt.root / "engine",
    )
    assert len(plans_l4) == 3
    p1_cfg = json.loads(Path(plans_l4[0].args[plans_l4[0].args.index("--config") + 1]).read_text(encoding="utf-8"))
    p2_cfg = json.loads(Path(plans_l4[1].args[plans_l4[1].args.index("--config") + 1]).read_text(encoding="utf-8"))
    p3_cfg = json.loads(Path(plans_l4[2].args[plans_l4[2].args.index("--config") + 1]).read_text(encoding="utf-8"))
    assert plans_l4[0].env.get("STRATA_ARENA_RAM_WAIT_S") == "10"
    assert p1_cfg["log"] == plans_l4[0].extra["engine_stderr_log"]
    assert "--expert-profile" in p1_cfg["args"] and str(good_bundled) in p1_cfg["args"]
    assert "--kv-resident" in p1_cfg["args"] and p1_cfg["args"][p1_cfg["args"].index("--kv-resident") + 1] == "32768"
    assert "--ram-keep-gib" in p1_cfg["args"] and p1_cfg["args"][p1_cfg["args"].index("--ram-keep-gib") + 1] == "4"
    assert "--ple-io" in p1_cfg["args"] and p1_cfg["args"][p1_cfg["args"].index("--ple-io") + 1] == "direct"
    # Plan 2: drops --kv-resident (avoids RLIMIT_MEMLOCK), keeps q4_0 (never slow k8v4), caps ctx at 128K.
    assert "--kv-resident" not in p2_cfg["args"]
    assert p2_cfg["args"][p2_cfg["args"].index("--kv") + 1] == "q4_0"
    assert plans_l4[1].effective_ctx == 131072
    # Plan 3: 32K compatibility fallback switches PLE to mmap on 48 GiB host RAM.
    assert plans_l4[2].effective_ctx == 32768
    assert p3_cfg["args"][p3_cfg["args"].index("--kv") + 1] == "int8"
    assert p3_cfg["args"][p3_cfg["args"].index("--ple-io") + 1] == "mmap"
    assert plans_l4[2].extra["ple_io"] == "mmap"

    # 4. Medium RAM (28 GiB host RAM < 35.6 GiB trunk) pairs --mmap-experts with --resident-budget-gib.
    rec_mid = recommend_colabone_inference_plan(
        q8_512k, gpu=l4_gpu, host_ram_avail_mib=28000, context_length=65536
    )
    plans_mid = ColabOneStrataAdapter.build_launch_plans(
        rt, ctrl_dir, strata_bin, "v0.2.29", "q4_lite",
        q8_512k.model_copy(update={"context_length": 65536}),
        ws_l4, l4_gpu, rec_mid, base_env={}, engine_base=rt.root / "engine",
    )
    mid_cfg = json.loads(Path(plans_mid[0].args[plans_mid[0].args.index("--config") + 1]).read_text(encoding="utf-8"))
    assert "--mmap-experts" in mid_cfg["args"]
    assert "--resident-budget-gib" in mid_cfg["args"]
    assert int(mid_cfg["args"][mid_cfg["args"].index("--resident-budget-gib") + 1]) >= 8

    # 5. Low RAM (T4 12 GiB < 35.6 GiB trunk) emits --mmap-experts (no --resident-budget-gib) and keeps direct on Plan 3.
    t4_gpu = {"name": "Tesla T4", "compute_cap": "7.5", "total_mib": 15360, "free_mib": 14800}
    rec_low = recommend_colabone_inference_plan(
        q8_512k, gpu=t4_gpu, host_ram_avail_mib=12000, context_length=32768
    )
    plans_low = ColabOneStrataAdapter.build_launch_plans(
        rt, ctrl_dir, strata_bin, "v0.2.29", "q4_lite",
        q8_512k.model_copy(update={"context_length": 32768}),
        ws_l4, t4_gpu, rec_low, base_env={}, engine_base=rt.root / "engine",
    )
    low_p1 = json.loads(Path(plans_low[0].args[plans_low[0].args.index("--config") + 1]).read_text(encoding="utf-8"))
    low_p3 = json.loads(Path(plans_low[2].args[plans_low[2].args.index("--config") + 1]).read_text(encoding="utf-8"))
    assert "--mmap-experts" in low_p1["args"]
    assert "--resident-budget-gib" not in low_p1["args"]
    assert low_p3["args"][low_p3["args"].index("--ple-io") + 1] == "direct"

    # 6. Pre-flight O_DIRECT failure downgrades ple_io from direct to mmap and logs warning note.
    monkeypatch.setattr(ColabOneStrataAdapter, "_supports_direct_io", classmethod(lambda cls, p: False))
    warn_task = ColabOneTask("load", q8_512k.id)
    plans_nodirect = ColabOneStrataAdapter.build_launch_plans(
        rt, ctrl_dir, strata_bin, "v0.2.29", "q4_lite",
        q8_512k, ws_l4, l4_gpu, rec_l4, base_env={}, engine_base=rt.root / "engine", task=warn_task,
    )
    nd_cfg = json.loads(Path(plans_nodirect[0].args[plans_nodirect[0].args.index("--config") + 1]).read_text(encoding="utf-8"))
    assert nd_cfg["args"][nd_cfg["args"].index("--ple-io") + 1] == "mmap"
    assert plans_nodirect[0].extra["ple_io"] == "mmap"
    assert any("O_DIRECT" in str(n.get("message", "")) for n in warn_task.logs)


def test_strata_qwen38_multishard_and_inkling2_shapes(tmp_path, monkeypatch):
    rt = ColabOneRuntime(tmp_path / "remote", ROOT / "catalog")
    ctrl_dir = tmp_path / "ctrl"
    (ctrl_dir / "data").mkdir(parents=True, exist_ok=True)
    (ctrl_dir / "tools").mkdir(parents=True, exist_ok=True)
    (ctrl_dir / "tools" / "qwen4_split_gguf.py").write_text("# mock\n", encoding="utf-8")
    (ctrl_dir / "tools" / "iq_pack.py").write_text("# mock\n", encoding="utf-8")

    # 1. Binary discovery distinguishes `strata-inkling` (inkling2) from `strata` (q4_lite/qwen38) and rejects `strata-q4-lite`.
    bin_root = tmp_path / "bins"
    bin_root.mkdir()
    wrong_bin = bin_root / "strata-q4-lite"
    wrong_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    wrong_bin.chmod(0o755)
    assert ColabOneStrataAdapter._find_engine_binary(bin_root, shape="q4_lite") is None
    ink_bin = bin_root / "strata-inkling"
    ink_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    ink_bin.chmod(0o755)
    assert ColabOneStrataAdapter._find_engine_binary(bin_root, shape="inkling2") == ink_bin
    assert ColabOneStrataAdapter._find_engine_binary(bin_root, shape="q4_lite") is None
    main_bin = bin_root / "strata"
    main_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    main_bin.chmod(0o755)
    assert ColabOneStrataAdapter._find_engine_binary(bin_root, shape="q4_lite") == main_bin
    assert ColabOneStrataAdapter._find_engine_binary(bin_root, shape="inkling2") == ink_bin

    # 2. Inkling-2-Mini workspace skips split/iq_pack and launch plans use `inkling2_loop` + valid Inkling CUDA KV.
    ink_gguf = _write_minimal_gguf(tmp_path / "ink" / "Inkling-2-Mini-Q8_0.gguf")
    ink_spec = ModelSpec(
        id="inkling-2-mini-test",
        name="Inkling-2-Mini (Q8_0)",
        format="gguf",
        context_length=65536,
        files=[
            ModelFile(
                repo="example/Inkling-2-Mini-GGUF",
                revision="a" * 40,
                path="Inkling-2-Mini-Q8_0.gguf",
                size=int(6.0 * 1024**3),
                sha256="b" * 64,
                role="model",
            )
        ],
    )
    subproc_called = {"n": 0}
    monkeypatch.setattr(
        "server.inference_engines._run_cancellable_subprocess",
        lambda *a, **kw: (subproc_called.__setitem__("n", subproc_called["n"] + 1) or (0, "")),
    )
    ws_ink = ColabOneStrataAdapter.prepare_gguf_workspace(
        rt, ColabOneTask("load", ink_spec.id), ctrl_dir, ink_spec, ink_gguf, "inkling2"
    )
    assert subproc_called["n"] == 0
    assert ws_ink["trunk"] == ink_gguf
    assert ws_ink["pack"] is None and ws_ink["ple_shard"] is None and ws_ink["expert_profile"] is None

    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "free_mib": 22500}
    valid_ink_kv = {"fp16", "fp8", "k8v8", "k8v4"}
    for mode in ("bf16", "q8_0", "seal4", "seal3", "seal2", "q4_0", "unknown"):
        assert ColabOneStrataAdapter._map_kv_quant(mode, shape="inkling2") in valid_ink_kv
    ink_plans = ColabOneStrataAdapter.build_launch_plans(
        rt,
        ctrl_dir,
        ink_bin,
        "v0.2.29",
        "inkling2",
        ink_spec,
        ws_ink,
        l4_gpu,
        {"kv_cache_mode": "q4_0", "full_vram": True, "tuning": {}, "gpu": {"host_ram_avail_mib": 48000}},
        base_env={},
        engine_base=rt.root / "engine",
    )
    assert len(ink_plans) == 3
    for p in ink_plans:
        cfg = json.loads(Path(p.args[p.args.index("--config") + 1]).read_text(encoding="utf-8"))
        assert cfg["arch"] == "inkling2_loop"
        assert cfg["drafting"] == "off"
        assert "--draft" in cfg["args"] and cfg["args"][cfg["args"].index("--draft") + 1] == "off"
        assert cfg["args"][cfg["args"].index("--kv") + 1] in valid_ink_kv
        for forbidden in ("--pack", "--native-dense-gguf", "--expert-profile", "--spec", "--ple-gguf"):
            assert forbidden not in cfg["args"]

    # 3. Multi-shard qwen38 omits --native-dense-gguf and includes geometry-matched 48x512 expert profile
    # even when qwen35moe.nextn_predict_layers == 1 (MTP lives outside block_count on Qwen3.8).
    q38_dir = tmp_path / "q38"
    q38_s1 = _write_minimal_gguf(
        q38_dir / "Qwen3.8-Flash-Next-Q4_K_M-00001-of-00003.gguf",
        kvs={
            "general.architecture": "qwen35moe",
            "qwen35moe.block_count": 48,
            "qwen35moe.expert_count": 512,
            "qwen35moe.nextn_predict_layers": 1,
        },
    )
    _write_minimal_gguf(q38_dir / "Qwen3.8-Flash-Next-Q4_K_M-00002-of-00003.gguf")
    q38_s3 = _write_minimal_gguf(
        q38_dir / "Qwen3.8-Flash-Next-Q4_K_M-00003-of-00003.gguf",
        tensor_names=["per_layer_token_embd.weight"],
    )
    q38_spec = ModelSpec(
        id="qwen38-multishard-test",
        name="Qwen3.8-Flash-Next (Q4_K_M)",
        format="gguf",
        context_length=65536,
        files=[
            ModelFile(
                repo="example/Qwen3.8-Flash-Next-GGUF",
                revision="c" * 40,
                path=q38_s1.name,
                size=int(18.0 * 1024**3),
                sha256="d" * 64,
                role="model",
            )
        ],
    )
    q38_plans = ColabOneStrataAdapter.build_launch_plans(
        rt,
        ctrl_dir,
        main_bin,
        "v0.2.29",
        "qwen38",
        q38_spec,
        {"trunk": q38_s1, "ple_shard": q38_s3, "pack": tmp_path / "p38", "tokenizer": None, "expert_profile": None},
        l4_gpu,
        {"kv_cache_mode": "q8_0", "full_vram": False, "tuning": {"strata_ple_io": "auto"}, "gpu": {"host_ram_avail_mib": 48000}},
        base_env={},
        engine_base=rt.root / "engine",
    )
    q38_cfg = json.loads(Path(q38_plans[0].args[q38_plans[0].args.index("--config") + 1]).read_text(encoding="utf-8"))
    assert q38_cfg["arch"] == "qwen3.8"
    assert "--native-dense-gguf" not in q38_cfg["args"]
    assert "--expert-profile" in q38_cfg["args"]
    prof_path = Path(q38_cfg["args"][q38_cfg["args"].index("--expert-profile") + 1])
    assert prof_path.name == "expert-profile-48x512.bin"
    assert prof_path.stat().st_size == 24 + 48 * 512 * 8

    # 4. Small context (512 tokens) never formats Plan 3 label as "0K".
    tiny_plans = ColabOneStrataAdapter.build_launch_plans(
        rt,
        ctrl_dir,
        main_bin,
        "v0.2.29",
        "qwen38",
        q38_spec.model_copy(update={"context_length": 512}),
        {"trunk": q38_s1, "ple_shard": q38_s3, "pack": tmp_path / "p38", "tokenizer": None, "expert_profile": prof_path},
        l4_gpu,
        {"kv_cache_mode": "q8_0", "full_vram": False, "tuning": {"strata_ple_io": "auto"}, "gpu": {"host_ram_avail_mib": 48000}},
        base_env={},
        engine_base=rt.root / "engine",
    )
    assert "1K" in tiny_plans[-1].label and "0K" not in tiny_plans[-1].label


def test_strata_stderr_merging_fail_fast_direct_skip_progress_and_cleanup(tmp_path, monkeypatch):
    from server.inference_engines import ColabOneEngineLaunchPlan

    # 1. _summarize_engine_error surfaces real C++ Strata error over Python serve.server EngineDied traceback.
    combined_log = "\n".join(
        [
            "Traceback (most recent call last):",
            '  File "/opt/strata-control/serve/server.py", line 935, in start',
            '    raise EngineDied("the engine exited before it was ready")',
            "serve.server.EngineDied: the engine exited before it was ready",
            "strata serve: verify: needs the profile-filled VRAM expert tier (--expert-profile and --expert-cache)",
        ]
    )
    summary = ColabOneRuntime._summarize_engine_error(combined_log, returncode=1)
    assert "needs the profile-filled VRAM expert tier" in summary
    assert "Traceback" not in summary
    assert "EngineDied" not in summary
    assert ColabOneStrataAdapter.is_fatal_error(combined_log) is True
    # DirectFile O_DIRECT error is NOT fatal (allows mmap fallback recovery).
    assert ColabOneStrataAdapter.is_fatal_error("DirectFile: cannot open ple.gguf with O_DIRECT") is False

    # 2. Fatal Strata error fails fast on Attempt 1 (skips Plan 2 & Plan 3) and falls back to llama.cpp immediately.
    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "free_mib": 22500}
    q8 = _qwen4_gguf_spec(
        spec_id="qwen4-failfast-test", quant="Q8_0", shard1_gb=35.6, shard2_gb=20.3, ctx=524288
    ).model_copy(update={"min_vram_mib": 0})
    rt = ColabOneRuntime(tmp_path / "remote_ff", ROOT / "catalog")
    rt.add_model(q8.model_dump())
    for f in q8.files:
        p = rt.models_dir / q8.id / f.path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"GGUF")
    monkeypatch.setattr(rt, "gpu_info", lambda: dict(l4_gpu))
    monkeypatch.setattr(rt, "host_memory_mib", lambda: 48000)
    monkeypatch.setattr(rt, "_warmup_llama", lambda *a, **kw: "")

    strata_log_1 = rt.root / "engine" / "strata-logs" / f"strata-{q8.id}-plan1.log"
    strata_log_2 = rt.root / "engine" / "strata-logs" / f"strata-{q8.id}-plan2.log"
    strata_log_3 = rt.root / "engine" / "strata-logs" / f"strata-{q8.id}-plan3.log"

    monkeypatch.setattr(
        "server.runtime.ColabOneStrataAdapter.prepare",
        classmethod(lambda cls, *a, **kw: (tmp_path / "ctrl", tmp_path / "strata", "v0.2.29", "q4_lite")),
    )
    monkeypatch.setattr(
        "server.runtime.ColabOneStrataAdapter.prepare_gguf_workspace",
        classmethod(lambda cls, *a, **kw: {"trunk": tmp_path / "t.gguf", "ple_shard": None, "pack": None, "tokenizer": None, "expert_profile": None}),
    )
    monkeypatch.setattr(
        "server.runtime.ColabOneStrataAdapter.build_launch_plans",
        classmethod(
            lambda cls, *a, **kw: [
                ColabOneEngineLaunchPlan(
                    engine_id="strata", engine_version="v0.2.29", label="Strata Plan 1",
                    args=["strata-p1"], env={}, effective_ctx=524288, speculative_mode="off",
                    kv_cache_mode="q4_0", needs_hybrid=True, startup_timeout_seconds=10,
                    extra={"ple_io": "direct", "engine_stderr_log": str(strata_log_1)},
                ),
                ColabOneEngineLaunchPlan(
                    engine_id="strata", engine_version="v0.2.29", label="Strata Plan 2",
                    args=["strata-p2"], env={}, effective_ctx=131072, speculative_mode="off",
                    kv_cache_mode="q4_0", needs_hybrid=True, startup_timeout_seconds=10,
                    extra={"ple_io": "direct", "engine_stderr_log": str(strata_log_2)},
                ),
                ColabOneEngineLaunchPlan(
                    engine_id="strata", engine_version="v0.2.29", label="Strata Plan 3",
                    args=["strata-p3"], env={}, effective_ctx=32768, speculative_mode="off",
                    kv_cache_mode="q8_0", needs_hybrid=True, startup_timeout_seconds=10,
                    extra={"ple_io": "mmap", "engine_stderr_log": str(strata_log_3)},
                ),
            ]
        ),
    )
    monkeypatch.setattr(
        "server.runtime.ColabOneLlamaCppAdapter.prepare",
        classmethod(lambda cls, *a, **kw: (tmp_path / "llama-server", "b12977")),
    )
    monkeypatch.setattr(
        "server.runtime.ColabOneLlamaCppAdapter.build_launch_plans",
        classmethod(
            lambda cls, *a, **kw: (
                True,
                [
                    ColabOneEngineLaunchPlan(
                        engine_id="llama_cpp", engine_version="b12977", label="llama.cpp Fallback",
                        args=["llama-p1"], env={}, effective_ctx=524288, speculative_mode="off",
                        kv_cache_mode="q4_0", needs_hybrid=True, startup_timeout_seconds=10,
                    )
                ],
            )
        ),
    )

    started_cmds: list[str] = []
    seen_messages: list[str] = []

    class _FakeProc:
        def __init__(self, rc: int | None):
            self.returncode = rc

        def poll(self):
            return self.returncode

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    def _start_failfast(task, args, **kw):
        cmd0 = args[0]
        started_cmds.append(cmd0)
        seen_messages.append(task.message)
        if cmd0 == "strata-p1":
            (rt.root / "engine.log").write_text(
                "EngineDied: the engine exited before it was ready\n", encoding="utf-8"
            )
            strata_log_1.write_text(
                "strata serve: verify: needs the profile-filled VRAM expert tier (--expert-profile and --expert-cache)\n",
                encoding="utf-8",
            )
            p = _FakeProc(1)
        else:
            p = _FakeProc(None)
        rt.proc = p
        return p

    class _OkHttp:
        def get(self, url, timeout=2):
            class _R:
                status_code = 200

                def json(self):
                    return {"status": "ok", "loaded": True}

            return _R()

    monkeypatch.setattr(rt, "_start_engine", _start_failfast)
    monkeypatch.setattr(rt, "_http_session", lambda: _OkHttp())
    task_ff = ColabOneTask("load", q8.id)
    monkeypatch.setattr(task_ff.cancel, "wait", lambda _t: False)
    rt._load(task_ff, q8)

    # Plan 2 & Plan 3 of Strata were NEVER attempted; fell straight back to llama.cpp!
    assert started_cmds == ["strata-p1", "llama-p1"]
    assert rt.active_llm_engine is not None and rt.active_llm_engine["id"] == "llama_cpp"
    assert "needs the profile-filled VRAM expert tier" in rt.active_llm_engine["fallback_reason"]
    assert seen_messages[0] == "通过 Strata 混合装载到显存与内存"
    assert seen_messages[1] == "通过 llama.cpp 降级装载（方案 1/1）"

    # 3. DirectFile O_DIRECT error on Plan 1 skips redundant direct Plan 2 and jumps straight to mmap Plan 3.
    rt.unload()
    started_cmds.clear()

    def _start_direct_skip(task, args, **kw):
        cmd0 = args[0]
        started_cmds.append(cmd0)
        if cmd0 == "strata-p1":
            strata_log_1.write_text(
                "DirectFile: cannot open ple.gguf with O_DIRECT: Invalid argument\n",
                encoding="utf-8",
            )
            p = _FakeProc(1)
        else:
            p = _FakeProc(None)
        rt.proc = p
        return p

    monkeypatch.setattr(rt, "_start_engine", _start_direct_skip)
    task_ds = ColabOneTask("load", q8.id)
    monkeypatch.setattr(task_ds.cancel, "wait", lambda _t: False)
    rt._load(task_ds, q8)
    assert started_cmds == ["strata-p1", "strata-p3"]
    assert rt.active_llm_engine is not None and rt.active_llm_engine["id"] == "strata"

    # 4. Deleting the model also removes `engine/strata-logs/strata-{id}-plan*.log`.
    rt.unload()
    assert strata_log_1.exists()
    rt.delete(q8.id)
    assert not strata_log_1.exists()
    assert not strata_log_3.exists()


def test_deepseek_v41_engram_memory_split_residency_speed_and_auxiliary_load_guard(tmp_path):
    from server.runtime import ColabOneConflictError

    gib = 1024**3
    g4_gpu = {
        "name": "NVIDIA RTX PRO 6000 Blackwell",
        "compute_cap": "12.0",
        "total_mib": 97887,
        "used_mib": 300,
    }

    # 1. DeepSeek-V4.1 IQ2_XXS-Engram-Q3_K (7 shards, shard 3 = 78.68 GiB Engram table).
    ds_xxs_q3 = {
        "name": "DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        "repo": "AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        "filename": "DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ2_XXS-Engram-Q3_K-00001-of-00007.gguf",
        "format": "gguf",
        "size": int(207.57 * gib),
        "shard_sizes": [
            int(0.01 * gib),
            int(0.42 * gib),
            int(78.68 * gib),
            int(35.26 * gib),
            int(34.72 * gib),
            int(34.23 * gib),
            int(24.25 * gib),
        ],
    }
    rec_xxs_q3 = recommend_colabone_inference_plan(
        ds_xxs_q3, gpu=g4_gpu, host_ram_avail_mib=154000, context_length=8192
    )
    assert rec_xxs_q3["model_profile"]["quantization"] == "IQ2_XXS"
    assert rec_xxs_q3["model_profile"]["table_kind"] == "engram"
    assert rec_xxs_q3["model_profile"]["has_native_mtp"] is False
    assert rec_xxs_q3["speculative_mode"] == "off"
    assert 79500 <= rec_xxs_q3["memory"]["host_ple_mib"] <= 81500
    assert 130000 <= rec_xxs_q3["memory"]["active_weight_mib"] <= 133500
    assert rec_xxs_q3["memory"]["ple_fits_in_ram"] is True
    assert rec_xxs_q3["estimated_tps"] == "18-35 tok/s"

    # 2. DeepSeek-V4.1 IQ2_XS-Engram-Q2_K (169.1 GiB backbone + 60.08 GiB Engram) -> ~49% VRAM residency -> 10-22 tok/s.
    ds_xs_q2 = {
        "name": "DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        "repo": "AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        "filename": "DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ2_XS-Engram-Q2_K-00001-of-00007.gguf",
        "format": "gguf",
        "size": int(229.18 * gib),
        "shard_sizes": [
            int(0.01 * gib),
            int(0.42 * gib),
            int(60.08 * gib),
            int(44.90 * gib),
            int(44.99 * gib),
            int(44.42 * gib),
            int(34.36 * gib),
        ],
    }
    rec_xs_q2 = recommend_colabone_inference_plan(
        ds_xs_q2, gpu=g4_gpu, host_ram_avail_mib=154000, context_length=8192
    )
    assert rec_xs_q2["model_profile"]["quantization"] == "IQ2_XS"
    assert 60500 <= rec_xs_q2["memory"]["host_ple_mib"] <= 62500
    assert rec_xs_q2["memory"]["ple_fits_in_ram"] is True
    assert rec_xs_q2["estimated_tps"] == "10-22 tok/s"

    # 3. DeepSeek-V4.1 IQ2_XS (169.1 GiB backbone + 103.0 GiB Engram) overflows G4 host RAM -> 2-6 tok/s.
    ds_xs_full = {
        "name": "DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        "repo": "AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        "filename": "DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ2_XS-00001-of-00007.gguf",
        "format": "gguf",
        "size": int(272.10 * gib),
        "shard_sizes": [
            int(0.01 * gib),
            int(0.42 * gib),
            int(103.00 * gib),
            int(44.90 * gib),
            int(44.99 * gib),
            int(44.42 * gib),
            int(34.36 * gib),
        ],
    }
    rec_xs_full = recommend_colabone_inference_plan(
        ds_xs_full, gpu=g4_gpu, host_ram_avail_mib=154000, context_length=8192
    )
    assert rec_xs_full["memory"]["ple_fits_in_ram"] is False
    assert rec_xs_full["estimated_tps"] == "2-6 tok/s"

    # 4. Fallback without shard_sizes estimates Engram from filename token; DeepSeek-V4-Flash-0731 has NO Engram.
    ds_no_shards = {k: v for k, v in ds_xxs_q3.items() if k != "shard_sizes"}
    rec_no_shards = recommend_colabone_inference_plan(
        ds_no_shards, gpu=g4_gpu, host_ram_avail_mib=154000, context_length=8192
    )
    assert 79500 <= rec_no_shards["memory"]["host_ple_mib"] <= 81500

    # Compact Q3_KEngram and 1-bit Engram-IQ1_M estimates must match calibrated Engram table sizes
    rec_compact_engram = recommend_colabone_inference_plan(
        {
            "name": "DeepSeek-V4.1-Flash",
            "repo": "community/DeepSeek-V4.1-GGUF",
            "filename": "DeepSeek-V4.1-IQ2_XXS-Q3_KEngram.gguf",
            "format": "gguf",
            "size": int(207.57 * gib),
        },
        gpu=g4_gpu,
        host_ram_avail_mib=154000,
        context_length=8192,
    )
    assert 79500 <= rec_compact_engram["memory"]["host_ple_mib"] <= 81500

    rec_iq1_engram = recommend_colabone_inference_plan(
        {
            "name": "DeepSeek-V4.1-Flash",
            "repo": "community/DeepSeek-V4.1-GGUF",
            "filename": "DeepSeek-V4.1-IQ2_XXS-Engram-IQ1_M.gguf",
            "format": "gguf",
            "size": int(170.0 * gib),
        },
        gpu=g4_gpu,
        host_ram_avail_mib=154000,
        context_length=8192,
    )
    assert 42000 <= rec_iq1_engram["memory"]["host_ple_mib"] <= 44000

    for quant_name, size_gib in (("Q4_K_M", 145.0), ("Q8_0", 302.0), ("BF16", 568.0)):
        ds_v4_0731 = {
            "name": f"DeepSeek-V4-Flash-0731-{quant_name}",
            "repo": "unsloth/DeepSeek-V4-Flash-0731-GGUF",
            "filename": f"DeepSeek-V4-Flash-0731-{quant_name}-00001-of-00008.gguf",
            "format": "gguf",
            "size": int(size_gib * gib),
        }
        rec_v4_0731 = recommend_colabone_inference_plan(
            ds_v4_0731, gpu=g4_gpu, host_ram_avail_mib=154000, context_length=8192
        )
        assert rec_v4_0731["memory"]["host_ple_mib"] == 0
        assert rec_v4_0731["model_profile"]["table_kind"] == ""

    # Ordinary English words containing "ple" (e.g. Simple / Apple) must NOT trigger is_ple_hybrid
    rec_simple = recommend_colabone_inference_plan(
        {
            "name": "Simple-Apple-Llama-70B-Q4_K_M",
            "repo": "community/Simple-Apple-Llama-70B-GGUF",
            "filename": "Simple-Apple-Llama-70B-Q4_K_M.gguf",
            "format": "gguf",
            "size": int(42.0 * gib),
        },
        gpu=g4_gpu,
        host_ram_avail_mib=154000,
        context_length=8192,
    )
    assert rec_simple["model_profile"]["is_ple_hybrid"] is False

    # 5. Runtime refuses to load a previously saved auxiliary GGUF (e.g. DSpark drafter).
    rt = ColabOneRuntime(tmp_path / "remote_aux", ROOT / "catalog")
    dspark_spec = ModelSpec(
        id="saved-dspark-legacy",
        name="DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        description="GGUF",
        format="gguf",
        files=[
            ModelFile(
                repo="AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
                revision="a" * 40,
                path="DeepSeek-V4.1-Flash-1214-DSpark.gguf",
                size=int(7.92 * gib),
                sha256="b" * 64,
                role="model",
            )
        ],
    )
    rt.models[dspark_spec.id] = dspark_spec
    aux_path = rt.models_dir / dspark_spec.id / dspark_spec.files[0].path
    aux_path.parent.mkdir(parents=True, exist_ok=True)
    aux_path.write_bytes(b"GGUF")
    with pytest.raises(ColabOneConflictError, match="辅助权重（投机草稿模型）"):
        rt.load(dspark_spec.id)
    with pytest.raises(ColabOneConflictError, match="辅助权重（投机草稿模型）"):
        rt._load(ColabOneTask("load", dspark_spec.id), dspark_spec)


def test_deployment_page_cache_prewarm_mincore_and_guards(tmp_path, monkeypatch):
    import os
    import sys
    import server.runtime as rt_mod
    from server.inference_engines import ColabOneEngineLaunchPlan
    from server.runtime import (
        ColabOneCancelledError,
        ColabOneRuntime,
        ColabOneTask,
        _colabone_probe_cold_file_spans,
    )

    monkeypatch.setattr(rt_mod, "_COLABONE_PAGE_CACHE_MIN_FILE_BYTES", 256 * 1024)
    rt = ColabOneRuntime(tmp_path / "remote_prewarm", ROOT / "catalog")
    monkeypatch.setattr(rt, "host_memory_mib", lambda: 64000)

    class _AliveProc:
        returncode = None

        def poll(self):
            return None

    proc = _AliveProc()
    model_dir = rt.models_dir / "hybrid-moe"
    model_dir.mkdir(parents=True, exist_ok=True)
    shard1 = model_dir / "model-00001-of-00002.gguf"
    shard2 = model_dir / "model-00002-of-00002.gguf"
    # Build minimal valid GGUF headers with >= 2 MiB payload so mincore spans multiple pages.
    _write_minimal_gguf(shard1, kvs={"general.architecture": "qwen4exp"}, tensor_names=["blk.0.ffn_gate_exps.weight"])
    with shard1.open("ab") as fh:
        fh.write(b"\x11" * (2 * 1024 * 1024))
        fh.flush()
        os.fsync(fh.fileno())
    _write_minimal_gguf(shard2, tensor_names=["per_layer_token_embd.weight"])
    with shard2.open("ab") as fh:
        fh.write(b"\x22" * (2 * 1024 * 1024))
        fh.flush()
        os.fsync(fh.fileno())

    model = ModelSpec(
        id="hybrid-moe",
        name="Qwen4-35B-A3B",
        description="hybrid test",
        format="gguf",
        files=[
            ModelFile(
                repo="org/repo",
                revision="a" * 40,
                path=shard1.name,
                size=shard1.stat().st_size,
                sha256="b" * 64,
                role="model",
            ),
            ModelFile(
                repo="org/repo",
                revision="a" * 40,
                path=shard2.name,
                size=shard2.stat().st_size,
                sha256="c" * 64,
                role="shard",
            ),
        ],
    )
    eng_rec = {"model_profile": {"format": "gguf", "ple_bytes": shard2.stat().st_size, "is_exl3": False}}

    def _evict_file(path: Path, offset: int = 0, length: int | None = None) -> None:
        fadvise = getattr(os, "posix_fadvise", None)
        dontneed = getattr(os, "POSIX_FADV_DONTNEED", None)
        if fadvise is None or dontneed is None:
            return
        with path.open("rb") as fh:
            evict_len = (path.stat().st_size - offset) if length is None else length
            fadvise(fh.fileno(), offset, max(0, evict_len), dontneed)

    # 1. Full-VRAM + PLE model: only warms PLE shard2, never touches backbone shard1.
    _evict_file(shard1)
    _evict_file(shard2)
    plan_full_ple = ColabOneEngineLaunchPlan(
        engine_id="llama_cpp",
        engine_version="b13409",
        label="full+ple",
        args=["llama-server"],
        env={},
        effective_ctx=32768,
        needs_hybrid=False,
    )
    task1 = ColabOneTask("load", model.id)
    warmed1 = rt._prewarm_model_page_cache(task1, proc, model, shard1, plan_full_ple, eng_rec)
    # `_find_ple_shard` reads the GGUF header (typically 4-32 KiB readahead), so mincore skips
    # those already-hot head pages and warms the entire cold body of shard2 only.
    assert shard2.stat().st_size - 256 * 1024 <= warmed1 <= shard2.stat().st_size
    assert any("权重内存缓存预热完成" in lg["message"] for lg in task1.logs)

    # 2. On Linux with mincore, immediately re-running prewarm sees 0 cold bytes and skips in <50ms,
    #    and partially cold files read ONLY the evicted cold tail while skipping hot head pages.
    if sys.platform.startswith("linux"):
        with shard2.open("rb") as fh:
            probed = _colabone_probe_cold_file_spans(fh.fileno(), shard2.stat().st_size)
        assert probed is not None and probed[0] == 0
        task_hot = ColabOneTask("load", model.id)
        warmed_hot = rt._prewarm_model_page_cache(task_hot, proc, model, shard1, plan_full_ple, eng_rec)
        assert warmed_hot == 0

        # Evict only the second half (~1 MiB) of shard2; first 1 MiB stays hot in page cache.
        _evict_file(shard2, offset=1024 * 1024)
        warmed_partial = rt._prewarm_model_page_cache(
            ColabOneTask("load", model.id), proc, model, shard1, plan_full_ple, eng_rec
        )
        assert 512 * 1024 <= warmed_partial <= (shard2.stat().st_size - 512 * 1024)

    # 3. Full-VRAM with zero PLE skips completely (0 I/O).
    _evict_file(shard1)
    _evict_file(shard2)
    warmed_no_ple = rt._prewarm_model_page_cache(
        ColabOneTask("load", model.id),
        proc,
        model,
        shard1,
        plan_full_ple,
        {"model_profile": {"format": "gguf", "ple_bytes": 0}},
    )
    assert warmed_no_ple == 0

    # 4. Hybrid mode warms BOTH cold backbone and cold PLE shard.
    _evict_file(shard1)
    _evict_file(shard2)
    plan_hybrid = ColabOneEngineLaunchPlan(
        engine_id="llama_cpp",
        engine_version="b13409",
        label="hybrid",
        args=["llama-server"],
        env={},
        effective_ctx=32768,
        needs_hybrid=True,
    )
    warmed_hybrid = rt._prewarm_model_page_cache(
        ColabOneTask("load", model.id), proc, model, shard1, plan_hybrid, eng_rec
    )
    assert warmed_hybrid >= (shard1.stat().st_size + shard2.stat().st_size - 512 * 1024)

    # 5. Strata with `--ple-io direct` NEVER warms the O_DIRECT PLE shard; with `--mmap-experts` warms trunk.
    #    Strata in RAM-arena mode (`mmap_experts=False` and no mmap fallback in stderr log) skips trunk.
    _evict_file(shard1)
    _evict_file(shard2)
    strata_aux_log = rt.root / "engine" / "strata-logs" / "strata-arena.log"
    strata_aux_log.parent.mkdir(parents=True, exist_ok=True)
    strata_aux_log.write_text("strata: loaded RAM arena successfully\n", encoding="utf-8")
    plan_strata_arena = ColabOneEngineLaunchPlan(
        engine_id="strata",
        engine_version="v0.2.33",
        label="strata-arena",
        args=["strata"],
        env={},
        effective_ctx=32768,
        needs_hybrid=True,
        extra={
            "ple_io": "direct",
            "mmap_experts": False,
            "engine_stderr_log": str(strata_aux_log),
            "ple_shard_path": str(shard2),
            "trunk_paths": [str(shard1)],
        },
    )
    assert rt._prewarm_model_page_cache(
        ColabOneTask("load", model.id), proc, model, shard1, plan_strata_arena, eng_rec
    ) == 0

    # If Strata logs runtime fallback to FileExpertSource, trunk IS pre-warmed (PLE still excluded for direct).
    strata_aux_log.write_text("strata: RAM headroom low, switching to FileExpertSource\n", encoding="utf-8")
    warmed_strata_fb = rt._prewarm_model_page_cache(
        ColabOneTask("load", model.id), proc, model, shard1, plan_strata_arena, eng_rec
    )
    assert (shard1.stat().st_size - 256 * 1024) <= warmed_strata_fb <= shard1.stat().st_size

    _evict_file(shard1)
    _evict_file(shard2)
    plan_strata_direct = ColabOneEngineLaunchPlan(
        engine_id="strata",
        engine_version="v0.2.33",
        label="strata-direct",
        args=["strata"],
        env={},
        effective_ctx=32768,
        needs_hybrid=True,
        extra={
            "ple_io": "direct",
            "mmap_experts": True,
            "ple_shard_path": str(shard2),
            "trunk_paths": [str(shard1)],
        },
    )
    warmed_strata = rt._prewarm_model_page_cache(
        ColabOneTask("load", model.id), proc, model, shard1, plan_strata_direct, eng_rec
    )
    assert (shard1.stat().st_size - 256 * 1024) <= warmed_strata <= shard1.stat().st_size

    # 5b. Path containment guard: external files outside rt.root are never opened or pre-warmed.
    outside_file = tmp_path / "outside.gguf"
    outside_file.write_bytes(b"\x33" * (2 * 1024 * 1024))
    _evict_file(outside_file)
    plan_escape = ColabOneEngineLaunchPlan(
        engine_id="strata",
        engine_version="v0.2.33",
        label="strata-escape",
        args=["strata"],
        env={},
        effective_ctx=32768,
        needs_hybrid=True,
        extra={
            "ple_io": "mmap",
            "mmap_experts": True,
            "ple_shard_path": str(outside_file),
            "trunk_paths": [str(outside_file)],
        },
    )
    assert rt._prewarm_model_page_cache(
        ColabOneTask("load", model.id), proc, model, shard1, plan_escape, eng_rec
    ) == 0

    # 5c. DeepSeek-V4.1 multi-shard Engram naming: all 7 shard names contain "Engram", so filename
    #     matching must NOT classify every shard as PLE; backbone shards stay prioritized in backbone_paths.
    ds_dir = rt.models_dir / "ds-v41-engram"
    ds_dir.mkdir(parents=True, exist_ok=True)
    ds_files: list[ModelFile] = []
    ds_paths: list[Path] = []
    for idx in range(1, 5):
        p = ds_dir / f"DeepSeek-V4.1-Flash-Engram-Q3_K-0000{idx}-of-00004.gguf"
        p.write_bytes(b"GGUF" + b"\x00" * 1024)
        ds_paths.append(p)
        ds_files.append(
            ModelFile(
                repo="org/ds",
                revision="a" * 40,
                path=p.name,
                size=p.stat().st_size,
                sha256="b" * 64,
                role="model" if idx == 1 else "shard",
            )
        )
    ds_model = ModelSpec(
        id="ds-v41-engram",
        name="DeepSeek-V4.1-Flash-Engram",
        description="engram",
        format="gguf",
        files=ds_files,
    )
    bb_ds, ple_ds = rt._collect_page_cache_prewarm_targets(
        ds_model,
        ds_paths[0],
        plan_hybrid,
        {"model_profile": {"format": "gguf", "ple_bytes": 78 * 1024**3, "is_exl3": False}},
    )
    assert len(bb_ds) == 4 and len(ple_ds) == 0

    # 5d. Single-file full-VRAM model with embedded host Engram/PLE table (no per_layer_token_embd header):
    #     still returns that file in ple_paths on Linux (where mincore skips GPU tensors already read).
    if sys.platform.startswith("linux"):
        single_engram_dir = rt.models_dir / "single-engram"
        single_engram_dir.mkdir(parents=True, exist_ok=True)
        single_engram = single_engram_dir / "DeepSeek-V4.1-Engram.gguf"
        single_engram.write_bytes(b"GGUF" + b"\x00" * 1024)
        single_model = ModelSpec(
            id="single-engram",
            name="DeepSeek-V4.1-Engram",
            description="single engram",
            format="gguf",
            files=[
                ModelFile(
                    repo="org/ds",
                    revision="a" * 40,
                    path=single_engram.name,
                    size=single_engram.stat().st_size,
                    sha256="b" * 64,
                    role="model",
                )
            ],
        )
        bb_single, ple_single = rt._collect_page_cache_prewarm_targets(
            single_model,
            single_engram,
            plan_full_ple,
            {"model_profile": {"format": "gguf", "ple_bytes": 40 * 1024**3, "is_exl3": False}},
        )
        assert bb_single == [] and ple_single == [single_engram]

    # 6. SGLang skips page-cache prewarm (weights are 100% VRAM resident).
    _evict_file(shard1)
    plan_sglang = ColabOneEngineLaunchPlan(
        engine_id="sglang",
        engine_version="1.0.0",
        label="sglang",
        args=["python", "-m", "sglang.launch_server"],
        env={},
        effective_ctx=32768,
        needs_hybrid=False,
    )
    assert rt._prewarm_model_page_cache(
        ColabOneTask("load", model.id), proc, model, shard1, plan_sglang, eng_rec
    ) == 0

    # 7. Tight RAM (< reserve) skips safely without error, and task cancellation aborts cleanly.
    _evict_file(shard1)
    monkeypatch.setattr(rt, "host_memory_mib", lambda: 4096)
    assert rt._prewarm_model_page_cache(
        ColabOneTask("load", model.id), proc, model, shard1, plan_hybrid, eng_rec
    ) == 0
    monkeypatch.setattr(rt, "host_memory_mib", lambda: 64000)
    cancelled_task = ColabOneTask("load", model.id)
    cancelled_task.request_cancel()
    with pytest.raises(ColabOneCancelledError):
        rt._prewarm_model_page_cache(cancelled_task, proc, model, shard1, plan_hybrid, eng_rec)


def test_deployment_warmup_prefill_retries_fallback_sglang_pass2_and_jit_env(tmp_path, monkeypatch):
    import requests as req_lib
    from server.runtime import ColabOneRuntime, ColabOneTask

    rt = ColabOneRuntime(tmp_path / "remote_warmup", ROOT / "catalog")
    rt._warmup_retry_delay_seconds = 0.0

    class _AliveProc:
        returncode = None

        def poll(self):
            return None

    class _Resp:
        def __init__(self, status_code: int, text: str = "{}"):
            self.status_code = status_code
            self.text = text

    proc = _AliveProc()

    # 1. llama.cpp on 96G Blackwell: sends ~1024-token diverse prefill, max_tokens=8, cache_prompt=False,
    #    retries transient 503 + ConnectionError cleanly, and logs completion only after HTTP 200.
    calls: list[dict] = []
    responses = [
        req_lib.ConnectionError("starting"),
        _Resp(503, '{"error":{"message":"Loading model"}}'),
        _Resp(200, '{"choices":[{"message":{"content":"summary"}}]}'),
    ]

    class _MockHttp:
        def post(self, url, json=None, timeout=None):
            calls.append({"url": url, "json": json, "timeout": timeout})
            nxt = responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt

    rt.http = _MockHttp()
    rt._warmup_local.context = {
        "engine_id": "llama_cpp",
        "engine_label": "llama.cpp",
        "effective_ctx": 32768,
        "gpu_total_mib": 97887,
        "needs_hybrid": True,
        "speculative_mode": "off",
    }
    task1 = ColabOneTask("load", "glm53-flash")
    fatal = rt._warmup_llama(task1, proc, "glm53-flash")
    rt._warmup_local.context = None
    assert fatal == ""
    assert len(calls) == 3
    p1 = calls[0]["json"]
    assert p1["model"] == "glm53-flash"
    assert p1["max_tokens"] == 8
    assert p1["cache_prompt"] is False
    assert p1["stream"] is False
    # Single user-only message (no system role) for universal strict Jinja template compatibility.
    assert len(p1["messages"]) == 1
    assert p1["messages"][0]["role"] == "user"
    assert len(p1["messages"][0]["content"]) > 1500
    assert any("CUDA 推理内核预热完成" in lg["message"] for lg in task1.logs)

    # 2. SGLang: pure OpenAI payload (no llama-only cache_prompt) + Pass 2 RadixAttention prefix reuse.
    sg_calls: list[dict] = []

    class _MockSGLangHttp:
        def post(self, url, json=None, timeout=None):
            sg_calls.append(json)
            return _Resp(200, '{"choices":[{"message":{"content":"ok"}}]}')

    rt.http = _MockSGLangHttp()
    rt._warmup_local.context = {
        "engine_id": "sglang",
        "engine_label": "SGLang",
        "effective_ctx": 65536,
        "gpu_total_mib": 97887,
        "needs_hybrid": False,
        "speculative_mode": "dflash2",
    }
    task_sg = ColabOneTask("load", "qwen-fp8")
    assert rt._warmup_llama(task_sg, proc, "qwen-fp8") == ""
    rt._warmup_local.context = None
    assert len(sg_calls) == 2
    assert "cache_prompt" not in sg_calls[0]
    assert sg_calls[0]["max_tokens"] == 8
    # Pass 2 shares Pass 1's exact user prefix and alternates user/assistant/user cleanly.
    assert sg_calls[1]["messages"][:1] == sg_calls[0]["messages"]
    assert [m["role"] for m in sg_calls[1]["messages"]] == ["user", "assistant", "user"]
    assert sg_calls[1]["max_tokens"] == 4
    assert any("RadixAttention / FlashInfer" in lg["message"] for lg in task_sg.logs)

    # 2b. SGLang Pass 2 ReadTimeout logs timeout warning instead of falsely claiming completion.
    sg_to_resps = [_Resp(200, '{"choices":[{"message":{"content":"ok"}}]}'), req_lib.ReadTimeout("p2")]

    class _MockSGLangPass2TimeoutHttp:
        def post(self, url, json=None, timeout=None):
            nxt = sg_to_resps.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt

    rt.http = _MockSGLangPass2TimeoutHttp()
    rt._warmup_local.context = {
        "engine_id": "sglang",
        "engine_label": "SGLang",
        "effective_ctx": 65536,
        "gpu_total_mib": 97887,
    }
    task_sg_to = ColabOneTask("load", "qwen-fp8")
    assert rt._warmup_llama(task_sg_to, proc, "qwen-fp8") == ""
    rt._warmup_local.context = None
    assert any("预热超时" in lg["message"] and lg["level"] == "warning" for lg in task_sg_to.logs)
    assert not any("CUDA 推理内核预热完成" in lg["message"] for lg in task_sg_to.logs)

    # 2c. SGLang Pass 2 non-200 HTTP 500 (non-fatal) logs HTTP warning instead of claiming completion.
    sg_500_resps = [_Resp(200, '{"choices":[{"message":{"content":"ok"}}]}'), _Resp(500, "cascade hiccup")]

    class _MockSGLangPass2Http500:
        def post(self, url, json=None, timeout=None):
            return sg_500_resps.pop(0)

    rt.http = _MockSGLangPass2Http500()
    rt._warmup_local.context = {
        "engine_id": "sglang",
        "engine_label": "SGLang",
        "effective_ctx": 65536,
        "gpu_total_mib": 97887,
    }
    task_sg_500 = ColabOneTask("load", "qwen-fp8")
    assert rt._warmup_llama(task_sg_500, proc, "qwen-fp8") == ""
    rt._warmup_local.context = None
    assert any("HTTP 500" in lg["message"] and lg["level"] == "warning" for lg in task_sg_500.logs)
    assert not any("CUDA 推理内核预热完成" in lg["message"] for lg in task_sg_500.logs)

    # 3. HTTP 400/422 first strips optional `cache_prompt` while preserving the full prefill prompt,
    #    then falls back to minimal 1-token prompt if still rejected.
    fb_calls: list[dict] = []
    fb_resps = [_Resp(422, '{"error":"unknown field cache_prompt"}'), _Resp(422, '{"error":"too long"}'), _Resp(200, "{}")]

    class _MockFallbackHttp:
        def post(self, url, json=None, timeout=None):
            fb_calls.append(json)
            return fb_resps.pop(0)

    rt.http = _MockFallbackHttp()
    rt._warmup_local.context = {
        "engine_id": "llama_cpp",
        "engine_label": "llama.cpp",
        "effective_ctx": 16384,
        "gpu_total_mib": 24576,
    }
    task_fb = ColabOneTask("load", "qwen4")
    assert rt._warmup_llama(task_fb, proc, "qwen4") == ""
    rt._warmup_local.context = None
    assert len(fb_calls) == 3
    assert fb_calls[0].get("cache_prompt") is False
    assert "cache_prompt" not in fb_calls[1] and len(fb_calls[1]["messages"][0]["content"]) > 800
    assert fb_calls[2]["messages"] == [{"role": "user", "content": "."}]
    assert fb_calls[2]["max_tokens"] == 1

    # 4. Fatal CUDA OOM during prefill warmup returns fatal error so `_load()` retries safer plan.
    class _MockOomHttp:
        def post(self, url, json=None, timeout=None):
            return _Resp(500, "cudaMalloc failed: out of memory")

    rt.http = _MockOomHttp()
    oom_reason = rt._warmup_llama(ColabOneTask("load", "m"), proc, "m")
    assert "out of memory" in oom_reason.lower()

    # 5. Non-fatal non-200 logs an honest warning instead of falsely claiming warmup completed.
    class _Mock500Http:
        def post(self, url, json=None, timeout=None):
            return _Resp(500, "internal template hiccup")

    rt.http = _Mock500Http()
    task_warn = ColabOneTask("load", "m")
    assert rt._warmup_llama(task_warn, proc, "m") == ""
    assert any("HTTP 500" in lg["message"] and lg["level"] == "warning" for lg in task_warn.logs)
    assert not any("CUDA 推理内核预热完成" in lg["message"] for lg in task_warn.logs)

    # 6. `_load()` propagates persistent CUDA/FlashInfer/Triton JIT cache env vars.
    captured_envs: list[dict[str, str]] = []
    rt2 = ColabOneRuntime(tmp_path / "remote_jit_env", ROOT / "catalog")
    sf_model = ModelSpec(
        id="fp8-sglang-test",
        name="Qwen4-35B-A3B-FP8",
        description="Safetensors FP8",
        format="safetensors",
        context_length=32768,
        files=[
            ModelFile(
                repo="org/qwen4-fp8",
                revision="a" * 40,
                path="model.safetensors",
                size=16 * 1024**3,
                sha256="b" * 64,
                role="model",
            )
        ],
    )
    rt2.models[sf_model.id] = sf_model
    sf_file = rt2.models_dir / sf_model.id / "model.safetensors"
    sf_file.parent.mkdir(parents=True, exist_ok=True)
    sf_file.write_bytes(b"SF")
    monkeypatch.setattr(
        rt2,
        "gpu_info",
        lambda: {"name": "NVIDIA RTX PRO 6000 Blackwell", "compute_cap": "12.0", "total_mib": 97887, "used_mib": 200},
    )
    monkeypatch.setattr(rt2, "host_memory_mib", lambda: 150000)
    monkeypatch.setattr(
        "server.runtime.ColabOneSGLangAdapter.prepare",
        classmethod(lambda cls, *a, **kw: (tmp_path / "sglang-py", "1.0.0")),
    )

    def _cap_start(task, args, **kw):
        captured_envs.append(dict(kw.get("env") or {}))
        p = _AliveProc()
        rt2.proc = p
        return p

    class _Health200:
        def get(self, url, timeout=2):
            return _Resp(200, "ok")

    monkeypatch.setattr(rt2, "_start_engine", _cap_start)
    monkeypatch.setattr(rt2, "_http_session", lambda: _Health200())
    # Also verify 3-arg monkeypatch of `_warmup_llama` stays 100% compatible!
    monkeypatch.setattr(rt2, "_warmup_llama", lambda task, proc, mid: "")
    rt2._load(ColabOneTask("load", sf_model.id), sf_model)
    assert len(captured_envs) == 1
    env0 = captured_envs[0]
    assert env0["CUDA_CACHE_DISABLE"] == "0"
    assert env0["CUDA_CACHE_MAXSIZE"] == str(2 * 1024**3)
    assert env0["CUDA_CACHE_PATH"].endswith("engine/jit-cache/cuda")
    assert env0["FLASHINFER_CACHE_DIR"].endswith("engine/jit-cache/flashinfer")
    assert env0["TRITON_CACHE_DIR"].endswith("engine/jit-cache/triton")


def test_adaptive_parallel_slots_and_llama_ubatch_tuning_across_engines(tmp_path):
    g4_gpu = {
        "name": "NVIDIA RTX PRO 6000 Blackwell Server Edition",
        "compute_cap": "12.0",
        "total_mib": 97887,
        "used_mib": 300,
    }
    # 1. 207.6 GiB hybrid offload DeepSeek-V4.1-Flash @ 512K & 1M ctx on 96G Blackwell:
    #    llama_kv_cache_dsv4 allocates dedicated KV per slot, so auto picks 6 slots with symmetric
    #    Q4_0 KV to fit 1M x 6 cleanly inside VRAM + 170G host RAM, while keeping --ubatch-size 1024
    #    so hybrid CPU-offloaded MoE prefill never gets halved.
    ds_hybrid = ModelSpec(
        id="ds-v41-flash",
        name="DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        description="IQ2_XXS Engram hybrid 207.6 GiB",
        context_length=524288,
        files=[
            ModelFile(
                repo="AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
                revision="a" * 40,
                path="DeepSeek-V4.1-Flash-IQ2_XXS-Engram-Q3_K-00001-of-00002.gguf",
                size=129 * 1024**3,
                sha256="b" * 64,
                role="model",
            ),
            ModelFile(
                repo="AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
                revision="a" * 40,
                path="DeepSeek-V4.1-Flash-IQ2_XXS-Engram-Q3_K-00002-of-00002.gguf",
                size=78 * 1024**3,
                sha256="c" * 64,
                role="shard",
            ),
        ],
    )
    rec_ds = recommend_colabone_inference_plan(
        ds_hybrid, gpu=g4_gpu, host_ram_avail_mib=170000, context_length=524288
    )
    assert rec_ds["effective_engine"] == "llama_cpp"
    assert rec_ds["full_vram"] is False
    assert rec_ds["parallel_slots"] == 6
    assert rec_ds["recommended_parallel_slots"] == 6
    assert rec_ds["kv_cache_mode"] == "q4_0"
    assert rec_ds["kv_pool_tokens"] == 524288
    assert rec_ds["tuning"]["llama_batch_size"] == 2048
    assert rec_ds["tuning"]["llama_ubatch_size"] == 1024
    assert rec_ds["warnings"] == []

    # 1M context with auto concurrency (6 slots) and manual 8 slots fit cleanly with symmetric Q4_0;
    # manual 16 slots @ 1M emits llama_parallel_kv_overflow with actionable one-click downgrade.
    rec_ds_1m = recommend_colabone_inference_plan(
        ds_hybrid, gpu=g4_gpu, host_ram_avail_mib=170000, context_length=1048576
    )
    assert rec_ds_1m["parallel_slots"] == 6
    assert rec_ds_1m["kv_cache_mode"] == "q4_0"
    assert rec_ds_1m["tuning"]["llama_ubatch_size"] == 1024
    assert rec_ds_1m["memory"]["ple_fits_in_ram"] is True
    assert rec_ds_1m["warnings"] == []

    rec_ds_1m_8 = recommend_colabone_inference_plan(
        ds_hybrid,
        gpu=g4_gpu,
        host_ram_avail_mib=170000,
        context_length=1048576,
        requested_parallel_slots=8,
    )
    assert rec_ds_1m_8["parallel_slots"] == 8
    assert rec_ds_1m_8["kv_cache_mode"] == "q4_0"
    assert rec_ds_1m_8["memory"]["ple_fits_in_ram"] is True
    assert rec_ds_1m_8["warnings"] == []

    rec_ds_1m_16 = recommend_colabone_inference_plan(
        ds_hybrid,
        gpu=g4_gpu,
        host_ram_avail_mib=170000,
        context_length=1048576,
        requested_parallel_slots=16,
    )
    assert rec_ds_1m_16["parallel_slots"] == 16
    assert "llama_parallel_kv_overflow" in {w["code"] for w in rec_ds_1m_16["warnings"]}
    w_ov = next(w for w in rec_ds_1m_16["warnings"] if w["code"] == "llama_parallel_kv_overflow")
    assert 1 <= w_ov["action"]["parallel_slots"] <= 8
    assert w_ov["secondary_action"]["context_length"] == 524288

    # Forcing Q8_0 KV with 6 slots @ 1M triggers overflow warning suggesting Q4_0 KV as primary fix.
    rec_ds_1m_6_q8 = recommend_colabone_inference_plan(
        ds_hybrid,
        gpu=g4_gpu,
        host_ram_avail_mib=170000,
        context_length=1048576,
        requested_parallel_slots=6,
        requested_kv_cache="q8_0",
    )
    assert "llama_parallel_kv_overflow" in {w["code"] for w in rec_ds_1m_6_q8["warnings"]}
    w_q8 = next(w for w in rec_ds_1m_6_q8["warnings"] if w["code"] == "llama_parallel_kv_overflow")
    assert w_q8["action"]["kv_cache_mode"] == "q4_0"

    rt = ColabOneRuntime(tmp_path / "rt", Path("catalog"))
    rt.host_memory_mib = lambda: 170000
    ds_1m = ModelSpec.model_validate(ds_hybrid.model_dump() | {"context_length": 1048576})
    needs_hybrid, plans = rt._build_llama_load_plans(
        tmp_path / "llama-server", ds_1m, tmp_path / "ds.gguf", g4_gpu
    )
    assert needs_hybrid is True
    primary_label, primary_args = plans[0]
    assert "6 并发" in primary_label
    assert primary_args[primary_args.index("--parallel") + 1] == "6"
    assert primary_args[primary_args.index("--ctx-size") + 1] == "1048576"
    assert primary_args[primary_args.index("--ubatch-size") + 1] == "1024"
    assert primary_args[primary_args.index("--cache-type-k") + 1] == "q4_0"
    assert primary_args[primary_args.index("--cache-type-v") + 1] == "q4_0"
    assert "--kv-unified" in primary_args
    # Minimal compat fallback still keeps --parallel 1 (without --kv-unified).
    assert plans[-1][1][plans[-1][1].index("--parallel") + 1] == "1"

    # Manual override to parallel_slots=2 keeps --ubatch-size 1024 and preserves Q8_0 KV at 1M.
    ds_low = ModelSpec.model_validate(ds_1m.model_dump() | {"parallel_slots": 2})
    _, plans_low = rt._build_llama_load_plans(
        tmp_path / "llama-server", ds_low, tmp_path / "ds.gguf", g4_gpu
    )
    assert plans_low[0][1][plans_low[0][1].index("--parallel") + 1] == "2"
    assert plans_low[0][1][plans_low[0][1].index("--ubatch-size") + 1] == "1024"
    assert plans_low[0][1][plans_low[0][1].index("--cache-type-k") + 1] == "q8_0"

    # 2. Full-VRAM Qwen4-35B-A3B on 96G Blackwell expands unified KV pool and scales slots per engine.
    q8 = _qwen4_gguf_spec(quant="Q8_0", shard1_gb=35.6, shard2_gb=20.3)
    rec_q8_llama = recommend_colabone_inference_plan(
        q8,
        gpu=g4_gpu,
        host_ram_avail_mib=170000,
        context_length=32768,
        requested_engine="llama_cpp",
    )
    assert rec_q8_llama["full_vram"] is True
    assert rec_q8_llama["parallel_slots"] == 16
    assert rec_q8_llama["kv_pool_tokens"] == 131072  # 4x 32K unified pool with generous VRAM headroom
    assert rec_q8_llama["tuning"]["llama_ubatch_size"] == 512

    rec_q8_seppia = recommend_colabone_inference_plan(
        q8,
        gpu=g4_gpu,
        host_ram_avail_mib=170000,
        context_length=32768,
        requested_engine="seppia",
    )
    assert rec_q8_seppia["parallel_slots"] == 16
    sep_plans = ColabOneSeppiaAdapter.build_launch_plans(
        tmp_path / "seppia",
        "v0.7.0",
        q8,
        tmp_path / "q8.gguf",
        g4_gpu,
        rec_q8_seppia,
        drafter_dir=None,
        base_env={},
        engine_base=tmp_path,
    )
    assert sep_plans[0].parallel_slots == 16
    assert sep_plans[0].args[sep_plans[0].args.index("--max-batch") + 1] == "16"
    assert "--max-batch" not in sep_plans[-1].args

    fp8 = _qwen4_fp8_safetensors_spec(total_gb=35.5)
    rec_fp8_sglang = recommend_colabone_inference_plan(
        fp8, gpu=g4_gpu, host_ram_avail_mib=170000, context_length=32768
    )
    assert rec_fp8_sglang["effective_engine"] == "sglang"
    assert rec_fp8_sglang["parallel_slots"] == 32
    sg_plans = ColabOneSGLangAdapter.build_launch_plans(
        tmp_path / "python",
        "1.0.0",
        fp8,
        tmp_path / "model.safetensors",
        g4_gpu,
        rec_fp8_sglang,
        drafter_dir=None,
        base_env={},
    )
    assert sg_plans[0].parallel_slots == 32
    assert sg_plans[0].args[sg_plans[0].args.index("--max-running-requests") + 1] == "32"
    assert "--max-running-requests" not in sg_plans[-1].args


def test_proc_maps_unmapped_eviction_memory_details_and_protected_backbone_prewarm(
    tmp_path, monkeypatch
):
    import os
    from server.inference_engines import ColabOneEngineLaunchPlan, ColabOneLlamaCppAdapter
    from server.runtime import (
        ColabOneRuntime,
        ColabOneTask,
        _colabone_evict_unmapped_file_pages,
        _colabone_read_proc_mapped_ranges,
    )
    from server.telemetry import ColabOneResourceSampler

    # 1. memory_details parses extended /proc/meminfo counters accurately.
    meminfo = tmp_path / "meminfo"
    meminfo.write_text(
        "\n".join(
            [
                "MemTotal:       185000000 kB",
                "MemFree:         20000000 kB",
                "MemAvailable:   170000000 kB",
                "Buffers:          1000000 kB",
                "Cached:         140000000 kB",
                "Active(file):    70000000 kB",
                "Inactive(file):  68000000 kB",
                "SReclaimable:     4000000 kB",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    det = ColabOneResourceSampler.memory_details(meminfo)
    assert det["total_bytes"] == 185000000 * 1024
    assert det["free_bytes"] == 20000000 * 1024
    assert det["available_bytes"] == 170000000 * 1024
    assert det["active_file_bytes"] == 70000000 * 1024
    assert det["inactive_file_bytes"] == 68000000 * 1024
    assert det["cached_bytes"] == 140000000 * 1024

    # 2. _colabone_read_proc_mapped_ranges + _colabone_evict_unmapped_file_pages evicts ONLY
    #    inward-aligned unmapped gaps and never touches mapped CPU backbone bytes.
    rt = ColabOneRuntime(tmp_path / "rt", ROOT / "catalog")
    model_dir = rt.models_dir / "ds-evict"
    model_dir.mkdir(parents=True, exist_ok=True)
    shard_gpu_only = model_dir / "model-00001-of-00002.gguf"
    shard_mixed = model_dir / "model-00002-of-00002.gguf"
    shard_gpu_only.write_bytes(b"\x11" * (64 * 1024))
    shard_mixed.write_bytes(b"\x22" * (128 * 1024))

    st_mixed = os.stat(shard_mixed)
    dev_maj = os.major(st_mixed.st_dev) if hasattr(os, "major") else 0
    dev_min = os.minor(st_mixed.st_dev) if hasattr(os, "minor") else 0
    # shard_gpu_only has 0 VMAs (100% uploaded to GPU & unmapped);
    # shard_mixed has [16 KiB, 64 KiB) mapped (leaving [0, 16 KiB) and [64 KiB, 128 KiB) unmapped).
    fake_maps = tmp_path / "proc_maps"
    fake_maps.write_text(
        f"7f0000004000-7f0000010000 r--p 00004000 {dev_maj:02x}:{dev_min:02x} {st_mixed.st_ino} {shard_mixed.resolve()}\n",
        encoding="utf-8",
    )
    mapped = _colabone_read_proc_mapped_ranges(
        12345,
        [shard_gpu_only, shard_mixed],
        root_resolved=rt.root.resolve(),
        proc_maps_path=fake_maps,
    )
    assert mapped is not None
    assert mapped[shard_gpu_only] == []
    assert mapped[shard_mixed] == [(16 * 1024, 64 * 1024)]

    advise_calls: list[tuple[int, int, str]] = []
    monkeypatch.setattr(
        "server.runtime._colabone_fadvise",
        lambda fd, off, length, name: advise_calls.append((off, length, name)),
    )
    evicted, total_mapped, mapped_out = _colabone_evict_unmapped_file_pages(
        12345,
        [shard_gpu_only, shard_mixed],
        root_resolved=rt.root.resolve(),
        proc_maps_path=fake_maps,
    )
    assert total_mapped == 48 * 1024
    assert evicted == 64 * 1024 + 16 * 1024 + 64 * 1024
    assert mapped_out == mapped
    assert (0, 64 * 1024, "POSIX_FADV_DONTNEED") in advise_calls
    assert (0, 16 * 1024, "POSIX_FADV_DONTNEED") in advise_calls
    assert (64 * 1024, 64 * 1024, "POSIX_FADV_DONTNEED") in advise_calls
    # Mapped interval [16 KiB, 64 KiB) must NEVER be advised DONTNEED.
    for off, length, _ in advise_calls:
        if length != 64 * 1024 or off != 0:
            assert off + length <= 16 * 1024 or off >= 64 * 1024

    # 2b. Safety gate: when /proc/<pid>/maps has ZERO mappings across all target files (e.g.,
    #     Strata Python wrapper PID, --no-mmap, or non-mmap engine), NEVER call fadvise DONTNEED.
    empty_maps = tmp_path / "proc_maps_empty"
    empty_maps.write_text("7f0000000000-7f0000001000 r-xp 00000000 00:00 0 [vdso]\n", encoding="utf-8")
    advise_empty: list[tuple[int, int, str]] = []
    monkeypatch.setattr(
        "server.runtime._colabone_fadvise",
        lambda fd, off, length, name: advise_empty.append((off, length, name)),
    )
    evicted_e, total_mapped_e, mapped_out_e = _colabone_evict_unmapped_file_pages(
        12345,
        [shard_gpu_only, shard_mixed],
        root_resolved=rt.root.resolve(),
        proc_maps_path=empty_maps,
    )
    assert evicted_e == 0
    assert total_mapped_e == -1
    assert mapped_out_e is None
    assert advise_empty == []

    # 2c. Full-VRAM DeepSeek-V4 (45G on 80G H100 @ 512K) auto-slots must NOT emit false
    #     llama_parallel_kv_overflow warning, and 16 slots + explicit Q8_0 must keep
    #     primary_action transparent (parallel_slots=4, no silent kv_cache_mode mutation)
    #     while offering Q4_0 as secondary_action.
    h100_gpu = {"name": "NVIDIA H100 80GB HBM3", "total_mib": 81559, "used_mib": 1000, "compute_cap": "9.0"}
    ds_45g = ModelSpec(
        id="ds-v4-45g-full",
        name="DeepSeek-V4-45G-IQ4",
        description="full vram dsv4",
        format="gguf",
        files=[
            ModelFile(
                repo="org/ds4",
                revision="a" * 40,
                path="DeepSeek-V4-IQ4_XS.gguf",
                size=45 * 1024**3,
                sha256="d" * 64,
                role="model",
            )
        ],
    )
    rec_dsv4_full = recommend_colabone_inference_plan(
        ds_45g, gpu=h100_gpu, host_ram_avail_mib=170000, context_length=524288
    )
    assert rec_dsv4_full["full_vram"] is True
    assert rec_dsv4_full["tuning"]["llama_kv_per_slot_dedicated"] is True
    assert all(w["code"] != "llama_parallel_kv_overflow" for w in rec_dsv4_full["warnings"])

    ds_207g = ModelSpec(
        id="ds-v41-207g-q8-16",
        name="DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        description="engram",
        format="gguf",
        files=[
            ModelFile(
                repo="org/ds41",
                revision="a" * 40,
                path="DeepSeek-V4.1-Flash-IQ2_XXS-Engram-Q3_K-00001-of-00007.gguf",
                size=int(207.57 * 1024**3),
                sha256="e" * 64,
                role="model",
            )
        ],
    )
    g4_gpu = {"name": "NVIDIA RTX PRO 6000 Blackwell", "total_mib": 97887, "used_mib": 800, "compute_cap": "12.0"}
    rec_16_q8 = recommend_colabone_inference_plan(
        ds_207g,
        gpu=g4_gpu,
        host_ram_avail_mib=170000,
        context_length=1048576,
        requested_kv_cache="q8_0",
        requested_parallel_slots=16,
    )
    ov_q8 = next(w for w in rec_16_q8["warnings"] if w["code"] == "llama_parallel_kv_overflow")
    assert ov_q8["action"]["parallel_slots"] == 4
    assert "kv_cache_mode" not in ov_q8["action"]
    assert ov_q8["secondary_action"]["kv_cache_mode"] == "q4_0"

    # 2d. ColabOneLlamaCppAdapter propagates kv_per_slot_dedicated into plan.extra.
    rt_adapter = ColabOneRuntime(tmp_path / "rt_ad", ROOT / "catalog")
    monkeypatch.setattr(rt_adapter, "host_memory_mib", lambda: 170000)
    _, dsv4_plans = ColabOneLlamaCppAdapter.build_launch_plans(
        rt_adapter,
        tmp_path / "llama-server",
        "b13409",
        ds_207g.model_copy(update={"context_length": 1048576}),
        tmp_path / "ds.gguf",
        g4_gpu,
        rec_16_q8,
        base_env={},
        engine_base=tmp_path,
    )
    assert dsv4_plans[0].extra["kv_per_slot_dedicated"] is True

    # 3. _prewarm_model_page_cache reserves live CPU-offloaded backbone before warming PLE so
    #    MemAvailable double-counting never evicts active CPU MoE weights.
    monkeypatch.undo()
    monkeypatch.setattr("server.runtime._COLABONE_PAGE_CACHE_MIN_FILE_BYTES", 256 * 1024)
    rt2 = ColabOneRuntime(tmp_path / "rt2", ROOT / "catalog")
    d2 = rt2.models_dir / "ds-protect"
    d2.mkdir(parents=True, exist_ok=True)
    bb_file = d2 / "DeepSeek-V4.1-Flash-00001-of-00002.gguf"
    ple_file = d2 / "DeepSeek-V4.1-Flash-00002-of-00002.gguf"
    bb_file.write_bytes(b"GGUF" + b"\x01" * (2 * 1024 * 1024))
    ple_file.write_bytes(b"GGUF" + b"\x02" * (2 * 1024 * 1024))
    spec = ModelSpec(
        id="ds-protect",
        name="DeepSeek-V4.1-Flash-Engram",
        description="engram",
        format="gguf",
        files=[
            ModelFile(
                repo="org/ds",
                revision="a" * 40,
                path=bb_file.name,
                size=bb_file.stat().st_size,
                sha256="b" * 64,
                role="model",
            ),
            ModelFile(
                repo="org/ds",
                revision="a" * 40,
                path=ple_file.name,
                size=ple_file.stat().st_size,
                sha256="c" * 64,
                role="shard",
            ),
        ],
    )
    plan_hybrid = ColabOneEngineLaunchPlan(
        engine_id="llama_cpp",
        engine_version="b13409",
        label="hybrid",
        args=["llama-server"],
        env={},
        effective_ctx=1048576,
        moe_cache_mib=24576,
        needs_hybrid=True,
    )

    class _AliveProc:
        returncode = None

        def poll(self):
            return None

    # Simulate 100 GiB host RAM available where 120 GiB CPU backbone is already resident
    # -> 0 headroom left after protecting CPU backbone -> skips PLE prewarm with warning!
    monkeypatch.setattr(rt2, "host_memory_mib", lambda: 102400)
    monkeypatch.setattr(
        rt2,
        "gpu_info",
        lambda: {"name": "RTX PRO 6000", "total_mib": 97887, "used_mib": 95000},
    )
    # Mark backbone hot (0 cold) and PLE cold (2 MiB cold).
    monkeypatch.setattr(
        "server.runtime._colabone_probe_cold_file_spans",
        lambda fd, fsize, **kw: (
            (0, []) if os.fstat(fd).st_ino == os.stat(bb_file).st_ino else (fsize, [(0, fsize)])
        ),
    )
    eng_rec_overloaded = {
        "model_profile": {
            "format": "gguf",
            "primary_bytes": 129 * 1024**3,
            "ple_bytes": 78 * 1024**3,
            "is_exl3": False,
        },
        "memory": {
            "kv_cache_mib": 60000,
            "runtime_overhead_mib": 1536,
        },
        "gpu": {"vram_free_mib": 96687},
    }
    task_skip = ColabOneTask("load", spec.id)
    warmed_skip = rt2._prewarm_model_page_cache(
        task_skip, _AliveProc(), spec, bb_file, plan_hybrid, eng_rec_overloaded
    )
    assert warmed_skip == 0
    assert any("已跳过 Engram/PLE 预读以避免驱逐主干权重" in lg["message"] for lg in task_skip.logs)

    # With 170 GiB host RAM and healthy 15.6 GiB Q4_0 KV (~54 GiB static GPU, ~75 GiB CPU backbone),
    # remaining budget (~81 GiB) cleanly allows warming the cold PLE shard!
    monkeypatch.setattr(rt2, "host_memory_mib", lambda: 174080)
    eng_rec_healthy = {
        "model_profile": {
            "format": "gguf",
            "primary_bytes": 129 * 1024**3,
            "ple_bytes": 78 * 1024**3,
            "is_exl3": False,
        },
        "memory": {
            "kv_cache_mib": 15972,
            "runtime_overhead_mib": 1536,
        },
        "gpu": {"vram_free_mib": 96687},
    }
    task_ok = ColabOneTask("load", spec.id)
    warmed_ok = rt2._prewarm_model_page_cache(
        task_ok, _AliveProc(), spec, bb_file, plan_hybrid, eng_rec_healthy
    )
    assert warmed_ok == ple_file.stat().st_size
    assert any("权重内存缓存预热完成" in lg["message"] for lg in task_ok.logs)

    # 4. Non-llama engines (e.g. strata wrapper PID) must NEVER invoke /proc/<pid>/maps eviction.
    evict_called = []
    monkeypatch.setattr(
        "server.runtime._colabone_evict_unmapped_file_pages",
        lambda *a, **kw: (evict_called.append(a), (0, -1, None))[1],
    )
    plan_strata = ColabOneEngineLaunchPlan(
        engine_id="strata",
        engine_version="v1",
        label="strata",
        args=["python", "-m", "serve.server"],
        env={},
        effective_ctx=131072,
        needs_hybrid=True,
        extra={
            "mmap_experts": True,
            "trunk_paths": [str(bb_file)],
            "ple_shard_path": str(ple_file),
            "ple_io": "auto",
        },
    )

    class _AlivePidProc:
        pid = 99999
        returncode = None

        def poll(self):
            return None

    task_strata = ColabOneTask("load", spec.id)
    rt2._prewarm_model_page_cache(
        task_strata, _AlivePidProc(), spec, bb_file, plan_strata, eng_rec_healthy
    )
    assert evict_called == []


def test_seppia_q4_kv_maps_to_seal4_and_recommended_ctx_is_single_click_idempotent():
    """Verify A13-5 & A13-6:
    - Seppia maps requested_kv_cache='q4_0' to 'seal4' (matching adapter _map_kv_quant).
    - recommended_context_length evaluates each ladder step with _resolve_kv_for_ctx(step)
      so applying recommended_context_length once is idempotent.
    """
    model = {
        "id": "qwen4-35b-a3b-iq4",
        "name": "Qwen4-35B-A3B (UD-IQ4_XS)",
        "repo": "unsloth/Qwen4-35B-A3B-GGUF",
        "kind": "chat",
        "arch_family": "qwen4-35b-a3b",
        "context_length": 8192,
        "files": [
            {
                "path": "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf",
                "size": int(18.3 * 1024**3),
                "sha256": "a" * 64,
            },
            {
                "path": "Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf",
                "size": int(11.4 * 1024**3),
                "sha256": "b" * 64,
            },
        ],
    }
    gpu = {
        "name": "NVIDIA L4",
        "total_mib": 23034,
        "used_mib": 300,
        "compute_cap": "8.9",
    }

    # A13-5: q4_0 requested on Seppia resolves to seal4.
    q4_plan = recommend_colabone_inference_plan(
        model,
        gpu=gpu,
        host_ram_avail_mib=48000,
        requested_engine="seppia",
        requested_kv_cache="q4_0",
        context_length=65536,
    )
    assert q4_plan["effective_engine"] == "seppia"
    assert q4_plan["kv_cache_mode"] == "seal4"

    # A13-6: Starting from 16K auto KV, recommended_context_length must be idempotent on reapply.
    plan_16k = recommend_colabone_inference_plan(
        model,
        gpu=gpu,
        host_ram_avail_mib=48000,
        requested_engine="seppia",
        requested_kv_cache="auto",
        context_length=16384,
    )
    rec_ctx = plan_16k["recommended_context_length"]
    assert rec_ctx == 262144
    plan_applied = recommend_colabone_inference_plan(
        model,
        gpu=gpu,
        host_ram_avail_mib=48000,
        requested_engine="seppia",
        requested_kv_cache="auto",
        context_length=rec_ctx,
    )
    assert plan_applied["recommended_context_length"] == rec_ctx
    assert plan_applied["warnings"] == []


def test_sglang_prepare_sanitizes_subprocess_env(tmp_path, monkeypatch):
    """Verify A07-7: SGLang prepare passes sanitized env to venv/pip/import subprocesses."""
    from types import SimpleNamespace
    import server.tts_environment as tts_env

    monkeypatch.setenv("COLABONE_REMOTE_CONFIG", "/content/colabone-boot.json")
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "127.0.0.1:9999")
    monkeypatch.setenv("PIP_EXTRA_INDEX_URL", "https://evil.example/simple")
    monkeypatch.setenv("HF_TOKEN", "hf_secret_should_not_leak")

    captured_envs: list[dict[str, str] | None] = []

    def _fake_run(cmd, **kwargs):
        captured_envs.append(kwargs.get("env"))
        # Create fake venv site-packages & python binary so prepare proceeds.
        env_dir = Path(cmd[-1])
        (env_dir / "bin").mkdir(parents=True, exist_ok=True)
        (env_dir / "bin" / "python").write_text("#!/bin/sh\n", encoding="utf-8")
        (env_dir / "lib" / "python3.12" / "site-packages").mkdir(parents=True, exist_ok=True)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def _fake_cancellable(cmd, *, task, timeout, timeout_error, env=None):
        captured_envs.append(dict(env) if env is not None else None)
        return 0, "0.5.0\n"

    monkeypatch.setattr("server.inference_engines.subprocess.run", _fake_run)
    monkeypatch.setattr("server.inference_engines._run_cancellable_subprocess", _fake_cancellable)
    monkeypatch.setattr(tts_env, "colabone_collect_shared_torch", lambda required=False: [])
    monkeypatch.setattr(tts_env, "colabone_seed_pip", lambda _site: None)

    rt = SimpleNamespace(root=tmp_path, catalog=ROOT / "catalog")
    task = ColabOneTask("load", "demo")
    py_bin, ver = ColabOneSGLangAdapter.prepare(rt, task)
    assert py_bin.name == "python"
    assert ver
    assert len(captured_envs) == 3
    for env_dict in captured_envs:
        assert isinstance(env_dict, dict)
        assert "COLABONE_REMOTE_CONFIG" not in env_dict
        assert "TBE_RUNTIME_ADDR" not in env_dict
        assert "PIP_EXTRA_INDEX_URL" not in env_dict
        assert "HF_TOKEN" not in env_dict







