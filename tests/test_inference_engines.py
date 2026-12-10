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
    #    starves Host RAM for PLE prefaulting -> auto-routes to llama.cpp + native MTP + MoE LRU cache.
    l4_gpu = {"name": "NVIDIA L4", "compute_cap": "8.9", "total_mib": 23034, "used_mib": 300}
    g4_gpu = {"name": "NVIDIA RTX PRO 6000 Blackwell", "compute_cap": "12.0", "total_mib": 97887, "used_mib": 400}
    rec_l4_q8 = recommend_colabone_inference_plan(q8, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=16384)
    assert rec_l4_q8["effective_engine"] == "llama_cpp"
    assert rec_l4_q8["speculative_mode"] == "mtp"
    assert rec_l4_q8["moe_cache_mib"] == 4096
    assert rec_l4_q8["full_vram"] is False
    assert rec_l4_q8["memory"]["seppia_fast_kernel"] is False
    assert rec_l4_q8["warnings"] == []
    assert "精度优先" in rec_l4_q8["precision_note"]
    assert "Q6_K" in rec_l4_q8["peak_tip"]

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

    # Manual seal4 at 1M on L4 Q4_K_M exceeds VRAM headroom even though boot fits -> warns with seal2 action,
    # whereas on G4 96G it fits comfortably with zero warnings.
    rec_l4_q4_1m_seal4 = recommend_colabone_inference_plan(
        q4,
        gpu=l4_gpu,
        host_ram_avail_mib=48000,
        context_length=1048576,
        requested_kv_cache="seal4",
    )
    assert [w["code"] for w in rec_l4_q4_1m_seal4["warnings"]] == ["seppia_kv_starves_moe_cache"]
    rec_g4_q4_1m_seal4 = recommend_colabone_inference_plan(
        q4,
        gpu=g4_gpu,
        host_ram_avail_mib=150000,
        context_length=1048576,
        requested_kv_cache="seal4",
    )
    assert rec_g4_q4_1m_seal4["warnings"] == []

    # Fast-kernel heavy offload (< 65% residency, e.g. 16G sm_86 GPU + Q6_K) auto-routes to llama_cpp,
    # and manual Seppia override emits seppia_heavy_offload warning.
    gpu_16g_sm86 = {"name": "NVIDIA RTX A4000", "compute_cap": "8.6", "total_mib": 16384, "used_mib": 300}
    rec_16g_q6_auto = recommend_colabone_inference_plan(
        q6, gpu=gpu_16g_sm86, host_ram_avail_mib=64000, context_length=16384
    )
    assert rec_16g_q6_auto["effective_engine"] == "llama_cpp"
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
    for full_spec in (q4, iq4):
        rec_full = recommend_colabone_inference_plan(full_spec, gpu=l4_gpu, host_ram_avail_mib=48000, context_length=16384)
        assert rec_full["effective_engine"] == "seppia"
        assert rec_full["speculative_mode"] == "dflash2"
        assert rec_full["drafter_id"] == "qwen4-35b-a3b-dflash2"
        assert rec_full["full_vram"] is True
        assert rec_full["speed_tier"] == "ultra"
        assert "180-280" in rec_full["estimated_tps"]
        assert rec_full["recommended_context_length"] == 131072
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

    # 4. Qwen4 Q8_0 on H100 (sm_90) or T4 (sm_75): Seppia fatbin does not cover sm_90/sm_75 -> llama_cpp + native MTP.
    h100_gpu = {"name": "NVIDIA H100 80GB HBM3", "compute_cap": "9.0", "total_mib": 81559, "used_mib": 500}
    rec_h100_q8 = recommend_colabone_inference_plan(q8, gpu=h100_gpu, host_ram_avail_mib=150000, context_length=16384)
    assert rec_h100_q8["effective_engine"] == "llama_cpp"
    assert rec_h100_q8["speculative_mode"] == "mtp"
    assert rec_h100_q8["full_vram"] is True

    t4_gpu = {"name": "Tesla T4", "compute_cap": "7.5", "total_mib": 15360, "used_mib": 256}
    rec_t4_q8 = recommend_colabone_inference_plan(q8, gpu=t4_gpu, host_ram_avail_mib=12000, context_length=8192)
    assert rec_t4_q8["effective_engine"] == "llama_cpp"
    assert rec_t4_q8["speculative_mode"] == "mtp"
    assert rec_t4_q8["moe_cache_mib"] == 1536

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
    assert recommend_colabone_inference_plan(q8, gpu=h100_gpu)["tuning"]["llama_ubatch_size"] == 2048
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

    # 1. Verify enhanced llama.cpp flags for Qwen4 Q8_0 on L4 (PLE mmap + native MTP + MoE LRU cache).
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
    assert "--spec-type" in cmd0 and "draft-mtp" in cmd0
    assert "--moe-cache-mib" in cmd0 and "4096" in cmd0

    # 2. Verify automatic seamless fallback from Seppia -> llama.cpp when Seppia fails to prepare.
    monkeypatch.setattr("server.runtime.prepare_colabone_drafter", lambda *a, **kw: None)
    monkeypatch.setattr(
        ColabOneSeppiaAdapter,
        "prepare",
        classmethod(lambda cls, runtime, task: (_ for _ in ()).throw(RuntimeError("Simulated Seppia CUDA error"))),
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
    assert rec_512k["kv_cache_mode"] == "seal2"
    assert 1400 <= rec_512k["memory"]["kv_delta_from_8k_mib"] <= 1900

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
