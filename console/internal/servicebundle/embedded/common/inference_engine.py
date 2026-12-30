"""Hardware-aware, precision-first multi-engine inference advisor for ColabOne."""

from __future__ import annotations

import re
from typing import Any, Callable, Literal, Mapping

ColabOneEngineChoice = Literal["auto", "seppia", "strata", "sglang", "llama_cpp"]
ColabOneConcreteEngine = Literal["seppia", "strata", "sglang", "llama_cpp"]
ColabOneSpeculativeChoice = Literal["auto", "dflash2", "mtp", "off"]
ColabOneKvCacheChoice = Literal["auto", "bf16", "q8_0", "seal4", "seal3", "seal2", "q4_0"]
ColabOneModelFormat = Literal["gguf", "safetensors"]

COLABONE_ENGINE_CHOICES = ("auto", "seppia", "strata", "sglang", "llama_cpp")
COLABONE_CONCRETE_ENGINES = ("seppia", "strata", "sglang", "llama_cpp")
COLABONE_SPECULATIVE_CHOICES = ("auto", "dflash2", "mtp", "off")
COLABONE_KV_CACHE_CHOICES = ("auto", "bf16", "q8_0", "seal4", "seal3", "seal2", "q4_0")
COLABONE_MODEL_FORMATS = ("gguf", "safetensors")

COLABONE_SEPPIA_COMPUTE_CAPS = frozenset({"8.6", "8.9", "12.0"})
COLABONE_SEPPIA_MODEL_FAMILIES = frozenset({"qwen4-35b-a3b", "inkling-2-mini"})
COLABONE_STRATA_MODEL_FAMILIES = frozenset({"qwen4-35b-a3b", "qwen3.8", "inkling-2-mini"})
COLABONE_ULTRA_LONG_CTX_FAMILIES = frozenset(
    {"qwen4-35b-a3b", "qwen4", "inkling-2-mini", "qwen3.8", "gemma-4", "deepseek-v4"}
)
COLABONE_DFLASH2_DRAFTER_BY_FAMILY = {
    "qwen4-35b-a3b": "qwen4-35b-a3b-dflash2",
}
COLABONE_SEPPIA_FAST_SAFETENSORS_QUANTS = frozenset(
    {"EXL3", "NVFP4", "MXFP8", "FP8", "INT4", "INT8", "GPTQ"}
)
COLABONE_STANDARD_CTX_LADDER = (
    8192,
    16384,
    32768,
    65536,
    131072,
    262144,
    524288,
    1048576,
)

_MOE_TOKEN_RE = re.compile(r"(?:^|[^a-z0-9])(moe|a\d+(?:\.\d+)?b)(?:[^a-z0-9]|$)", re.I)
_QWEN4_35B_RE = re.compile(r"qwen[-_.]?4[-_.\s]*35b[-_.\s]*a3b", re.I)
_INKLING_2_MINI_RE = re.compile(r"(?:inkling|caveling)[-_.\s]*2[-_.\s]*mini", re.I)
_EXL3_TOKEN_RE = re.compile(r"(?:^|[^a-z0-9])exl3(?:[^a-z0-9]|$)", re.I)
_COMPUTE_CAP_NUM_RE = re.compile(r"(\d+)\.(\d+)")
_SM_RE = re.compile(r"sm_(\d{1,2})(\d)(?!\d)", re.I)
_SPLIT_GGUF_RE = re.compile(r"^(.+)[-_](\d{5})-of-(\d{5})\.gguf$", re.I)
_ENGRAM_MODEL_RE = re.compile(r"deepseek[-_.\s]?v?4\.1|\bv4\.1\b|\bengram\b", re.I)
_PLE_OR_ENGRAM_TOKEN_RE = re.compile(r"(?:^|[^a-z0-9])(?:engram|ple)(?:$|[^a-z0-9])", re.I)
_TABLE_SHARD_TOKEN_RE = re.compile(r"(?:^|[^a-z0-9])(?:engram|ngram|ple)(?:$|[^a-z0-9])", re.I)
_ENGRAM_QUANT_RE = re.compile(
    r"(?:^|[^a-z0-9])engram[-_.]+("
    r"(?:ud[-_])?(?:iq|q|tq)\d(?:_[01k](?:_[a-z0-9]+)?|_[a-z]{1,4})?"
    r"|bf16|f16|fp8|mxfp[48]|nvfp4|q[2-8]"
    r")(?:$|[^a-z0-9])",
    re.I,
)
_ENGRAM_COMPACT_QUANT_RE = re.compile(
    r"(?:^|[^a-z0-9])("
    r"(?:iq|q|tq)\d(?:_[01k](?:_[a-z0-9]+)?|_[a-z]{1,4})?"
    r"|bf16|f16|fp8|mxfp[48]|nvfp4|q[2-8]"
    r")engram(?:$|[^a-z0-9])",
    re.I,
)
_SEPPIA_FAST_GGUF_RE = re.compile(
    r"(?:^|[^A-Z0-9])(?:UD-)?(?:IQ4_XS|Q[456]_K(?:_[A-Z0-9]+)?|NVFP4|MXFP8)(?:$|[^A-Z0-9])",
    re.I,
)
COLABONE_SEPPIA_MIN_OFFLOAD_RESIDENCY = 0.65
COLABONE_LLAMA_MTP_MIN_OFFLOAD_RESIDENCY = 0.70
COLABONE_STRATA_DIRECT_PLE_RAM_CEILING_MIB = 36864
_EXL3_BF16_PLE_BYTES = int(round(40.96 * 1000**3))


def is_colabone_seppia_fast_quant(fmt: str, quantization: str) -> bool:
    """Return True when Seppia v0.6.4 has a fast specialized MoE CUDA kernel (not generic fallback)."""
    norm_fmt = str(fmt or "").strip().lower()
    norm_quant = str(quantization or "").strip().upper()
    if norm_fmt == "safetensors":
        if not norm_quant or norm_quant == "SAFETENSORS":
            return True
        return norm_quant in COLABONE_SEPPIA_FAST_SAFETENSORS_QUANTS
    return bool(_SEPPIA_FAST_GGUF_RE.search(norm_quant))


def _infer_default_host_ram_avail_mib(vram_total_mib: int) -> int:
    if vram_total_mib >= 90000:
        return 150000
    if vram_total_mib >= 70000:
        return 145000
    if vram_total_mib >= 36000:
        return 74000
    if vram_total_mib >= 20000:
        return 48000
    if vram_total_mib >= 12000:
        return 11500
    return 0


def normalize_colabone_compute_cap(raw_cap: Any, gpu_name: str = "") -> str:
    """Normalize NVIDIA compute capability to 'major.minor' (e.g. '8.9', '12.0')."""
    text = str(raw_cap or "").strip()
    if text:
        m = _COMPUTE_CAP_NUM_RE.search(text)
        if m:
            major, minor = int(m.group(1)), int(m.group(2))
            if 1 <= major <= 20 and 0 <= minor <= 9:
                return f"{major}.{minor}"
        m_sm = _SM_RE.search(text)
        if m_sm:
            major, minor = int(m_sm.group(1)), int(m_sm.group(2))
            if 1 <= major <= 20 and 0 <= minor <= 9:
                return f"{major}.{minor}"
        if text.isdigit() and len(text) in (2, 3):
            major = int(text[:2]) if len(text) == 3 else int(text[0])
            minor = int(text[2:]) if len(text) == 3 else int(text[1])
            if 1 <= major <= 20 and 0 <= minor <= 9:
                return f"{major}.{minor}"
    name = str(gpu_name or "").upper()
    if not name:
        return ""
    if any(tok in name for tok in ("RTX PRO 6000", "RTX 50", "BLACKWELL")) or re.search(r"\bG4\b", name):
        return "12.0"
    if any(tok in name for tok in ("B200", "B100", "GB200", "GB10")):
        return "10.0"
    if any(tok in name for tok in ("H200", "H100")):
        return "9.0"
    if any(tok in name for tok in ("L40", "RTX 40", "ADA")) or re.search(r"\bL4\b", name):
        return "8.9"
    if "A100" in name:
        return "8.0"
    if (
        any(tok in name for tok in ("RTX 30", "A6000", "A5000"))
        or re.search(r"\bA10\b", name)
        or re.search(r"\bA40\b", name)
    ):
        return "8.6"
    if re.search(r"\bT4\b", name):
        return "7.5"
    if re.search(r"\bV100\b", name):
        return "7.0"
    return ""


def compute_cap_tuple(cap: str) -> tuple[int, int]:
    m = _COMPUTE_CAP_NUM_RE.fullmatch(str(cap or "").strip())
    if not m:
        return (0, 0)
    return (int(m.group(1)), int(m.group(2)))


def format_colabone_sm_label(cap: str) -> str:
    major, minor = compute_cap_tuple(cap)
    if major <= 0:
        return ""
    return f"sm_{major}{minor}"


def _attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _estimate_deepseek_engram_bytes(
    weight_bytes: int,
    weight_sizes: list[tuple[str, int]],
    raw_shard_sizes: list[int],
    fmt: str,
    arch_low: str,
) -> int:
    """Estimate host-RAM Engram conditional memory table size for DeepSeek-V4.1+ models."""
    if weight_bytes <= 0:
        return 0
    gib = 1024**3
    shard_list = [sz for _, sz in weight_sizes if sz > 0] if len(weight_sizes) >= 2 else list(raw_shard_sizes)
    if fmt == "safetensors":
        named_bytes = sum(
            sz for fp, sz in weight_sizes if _TABLE_SHARD_TOKEN_RE.search(fp)
        )
        if 0 < named_bytes < int(weight_bytes * 0.65):
            return named_bytes
        if len(shard_list) >= 3:
            ordered = sorted(shard_list)
            med = ordered[len(ordered) // 2]
            if med < 15 * gib:
                outliers = sum(sz for sz in ordered if sz >= 80 * gib)
                if 0 < outliers < int(weight_bytes * 0.65):
                    return outliers
    else:
        large_shards = sorted(sz for sz in shard_list if sz >= gib)
        if len(large_shards) >= 3:
            max_shard = large_shards[-1]
            med_shard = large_shards[len(large_shards) // 2]
            if max_shard >= 50 * gib and max_shard >= med_shard * 1.25 and max_shard < int(weight_bytes * 0.60):
                return max_shard

    m_eq = _ENGRAM_QUANT_RE.search(arch_low) or _ENGRAM_COMPACT_QUANT_RE.search(arch_low)
    if m_eq:
        eq = m_eq.group(1).upper()
        if "IQ1_M" in eq:
            est = int(round(42.0 * gib))
        elif any(tok in eq for tok in ("IQ1", "TQ1")):
            est = int(round(36.5 * gib))
        elif "IQ2_XXS" in eq:
            est = int(round(48.0 * gib))
        elif "IQ2_XS" in eq:
            est = int(round(52.0 * gib))
        elif any(tok in eq for tok in ("Q2", "IQ2", "TQ2")):
            est = int(round(60.1 * gib))
        elif any(tok in eq for tok in ("Q3", "IQ3")):
            est = int(round(78.7 * gib))
        elif any(tok in eq for tok in ("Q4", "IQ4", "NVFP4", "MXFP4")):
            est = int(round(103.0 * gib))
        elif "Q5" in eq:
            est = int(round(125.9 * gib))
        elif "Q6" in eq:
            est = int(round(150.2 * gib))
        elif any(tok in eq for tok in ("Q8", "FP8", "MXFP8")):
            est = int(round(189.0 * gib))
        elif any(tok in eq for tok in ("BF16", "F16")):
            est = int(round(366.0 * gib))
        else:
            est = int(round(103.0 * gib))
    elif weight_bytes <= 265 * gib:
        est = int(round(103.0 * gib))
    elif weight_bytes <= 360 * gib:
        est = int(round(125.9 * gib))
    elif weight_bytes <= 470 * gib:
        est = int(round(150.2 * gib))
    elif weight_bytes <= 680 * gib:
        est = int(round(189.0 * gib))
    else:
        est = int(round(weight_bytes * 0.257))
    return min(est, int(round(weight_bytes * 0.52)))


def infer_colabone_model_profile(model: Any) -> dict[str, Any]:
    """Extract normalized architecture, format, precision, and shard layout from a ModelSpec or dict."""
    mid = str(_attr_or_key(model, "id", "") or "")
    name = str(_attr_or_key(model, "name", "") or "")
    desc = str(_attr_or_key(model, "description", "") or "")
    explicit_fmt = str(_attr_or_key(model, "format", "") or "").strip().lower()
    cpu_moe_layers = int(_attr_or_key(model, "cpu_moe_layers", 0) or 0)
    raw_files = list(_attr_or_key(model, "files", None) or [])
    raw_shard_sizes = [
        int(x) for x in (_attr_or_key(model, "shard_sizes", None) or []) if int(x or 0) > 0
    ]

    file_paths: list[str] = []
    repos: list[str] = []
    total_bytes = 0
    weight_bytes = 0
    weight_sizes: list[tuple[str, int]] = []
    has_safetensors = False
    has_gguf = False

    explicit_repo = str(_attr_or_key(model, "repo", "") or "")
    explicit_filename = str(_attr_or_key(model, "filename", "") or "")
    if explicit_repo:
        repos.append(explicit_repo)
    if explicit_filename:
        file_paths.append(explicit_filename)
        low_ef = explicit_filename.lower()
        if low_ef.endswith(".safetensors"):
            has_safetensors = True
        elif low_ef.endswith(".gguf"):
            has_gguf = True

    for f in raw_files:
        fp = str(_attr_or_key(f, "path", "") or "")
        rp = str(_attr_or_key(f, "repo", "") or "")
        sz = int(_attr_or_key(f, "size", 0) or 0)
        role = str(_attr_or_key(f, "role", "model") or "model")
        if fp:
            file_paths.append(fp)
            low_fp = fp.lower()
            if low_fp.endswith(".safetensors"):
                has_safetensors = True
            elif low_fp.endswith(".gguf"):
                has_gguf = True
        if rp:
            repos.append(rp)
        if sz > 0:
            total_bytes += sz
            if role in ("model", "shard"):
                weight_bytes += sz
                weight_sizes.append((fp, sz))

    if total_bytes <= 0:
        total_bytes = int(_attr_or_key(model, "size", 0) or 0)
    if weight_bytes <= 0:
        weight_bytes = total_bytes

    if explicit_fmt in COLABONE_MODEL_FORMATS:
        fmt: ColabOneModelFormat = explicit_fmt  # type: ignore[assignment]
    elif has_safetensors and not has_gguf:
        fmt = "safetensors"
    else:
        fmt = "gguf"

    # Avoid random hf-<16-hex> custom import IDs leaking false architecture tokens like "a3b".
    arch_parts = [name, desc, *repos, *file_paths]
    if mid and not mid.lower().startswith("hf-"):
        arch_parts.insert(0, mid)
    arch_text = " ".join(arch_parts)
    arch_low = arch_text.lower()

    if _QWEN4_35B_RE.search(arch_text):
        arch_family = "qwen4-35b-a3b"
    elif _INKLING_2_MINI_RE.search(arch_text):
        arch_family = "inkling-2-mini"
    elif any(tok in arch_low for tok in ("qwen3.8", "qwen3_8", "flash-next", "flash_next")):
        arch_family = "qwen3.8"
    elif any(tok in arch_low for tok in ("qwen4", "qwen-4", "qwen_4")):
        arch_family = "qwen4"
    elif any(tok in arch_low for tok in ("glm-5", "glm5")):
        arch_family = "glm-5"
    elif any(tok in arch_low for tok in ("deepseek-v4", "deepseek_v4", "deepseek4")):
        arch_family = "deepseek-v4"
    elif any(tok in arch_low for tok in ("deepseek-v3", "deepseek_v3", "deepseek-r1")):
        arch_family = "deepseek-v3"
    elif any(tok in arch_low for tok in ("gemma-4", "gemma4")):
        arch_family = "gemma-4"
    elif "qwen" in arch_low:
        arch_family = "qwen"
    else:
        arch_family = "generic"

    from common.hub import extract_quantization

    quant_hint = ""
    if _EXL3_TOKEN_RE.search(arch_text):
        quant_hint = "EXL3"
    if not quant_hint:
        for candidate in (*file_paths, *repos, name, desc):
            q = extract_quantization(candidate)
            if q and q != "GGUF":
                quant_hint = q
                break
    if not quant_hint:
        if "nvfp4" in arch_low:
            quant_hint = "NVFP4"
        elif "mxfp8" in arch_low:
            quant_hint = "MXFP8"
        elif "fp8" in arch_low:
            quant_hint = "FP8"
        elif "awq" in arch_low:
            quant_hint = "AWQ"
        elif "gptq" in arch_low:
            quant_hint = "GPTQ"
        elif "bf16" in arch_low:
            quant_hint = "BF16"
        elif "f16" in arch_low or "fp16" in arch_low:
            quant_hint = "F16"
        else:
            quant_hint = "SAFETENSORS" if fmt == "safetensors" else "GGUF"

    is_exl3 = quant_hint == "EXL3" or bool(_EXL3_TOKEN_RE.search(arch_text))
    is_moe = (
        cpu_moe_layers > 0
        or arch_family in ("qwen4-35b-a3b", "qwen4", "qwen3.8", "glm-5", "deepseek-v4", "deepseek-v3", "inkling-2-mini")
        or bool(_MOE_TOKEN_RE.search(arch_low))
        or any(tok in arch_low for tok in ("mixtral", "qwen3-next", "qwen3_next", "kimi-k2", "kimi_k2"))
    )
    is_mla = any(tok in arch_low for tok in ("deepseek", "glm-5", "glm5", "kimi", "mla"))
    has_engram_table = (
        arch_family == "deepseek-v4"
        and bool(_ENGRAM_MODEL_RE.search(arch_low))
    )
    is_ple_hybrid = (
        arch_family in ("qwen4-35b-a3b", "qwen4", "qwen3.8", "gemma-4")
        or has_engram_table
        or any(tok in arch_low for tok in ("flash-next", "flash_next"))
        or bool(_PLE_OR_ENGRAM_TOKEN_RE.search(arch_low))
    )
    # Seppia v0.6.4 disables native MTP on EXL3 checkpoints (`exl3_mtp_disabled = true`); use DFlash2 instead.
    # DeepSeek-V4/V4.1 GGUFs rely on external DSpark drafters rather than llama.cpp embedded MTP.
    has_native_mtp = (
        (
            arch_family in ("qwen4-35b-a3b", "qwen4", "deepseek-v3", "glm-5")
            or (arch_family == "deepseek-v4" and fmt != "gguf")
        )
        and not is_exl3
    )
    dflash2_drafter_id = COLABONE_DFLASH2_DRAFTER_BY_FAMILY.get(arch_family, "")

    # Multi-tier host-RAM lookup table accounting (Qwen4 PLE / DeepSeek-V4.1 Engram):
    # - Qwen4 2-shard GGUF: shard 1 = backbone + MTP, shard 2 = 20.5B PLE n-gram table.
    # - Qwen4 EXL3 Safetensors: GPU weights + BF16/quantized Engram PLE on host RAM.
    # - DeepSeek-V4.1+: 552B MoE backbone + 196B Engram conditional memory table in host RAM (0 VRAM).
    primary_bytes = weight_bytes
    ple_bytes = 0
    if (
        fmt == "gguf"
        and arch_family in ("qwen4-35b-a3b", "qwen4")
        and len(weight_sizes) == 2
        and weight_sizes[0][1] > 0
        and weight_sizes[1][1] > 0
    ):
        m1 = _SPLIT_GGUF_RE.fullmatch(weight_sizes[0][0])
        m2 = _SPLIT_GGUF_RE.fullmatch(weight_sizes[1][0])
        if m1 and m2 and m1.group(2) == "00001" and m2.group(2) == "00002":
            primary_bytes = weight_sizes[0][1]
            ple_bytes = weight_sizes[1][1]
        elif m1 and m2 and m1.group(2) == "00002" and m2.group(2) == "00001":
            primary_bytes = weight_sizes[1][1]
            ple_bytes = weight_sizes[0][1]
        elif weight_bytes > 0:
            ple_bytes = int(round(weight_bytes * 0.35))
            primary_bytes = max(1, weight_bytes - ple_bytes)
    elif (
        fmt == "gguf"
        and arch_family in ("qwen4-35b-a3b", "qwen4")
        and len(weight_sizes) == 0
        and len(raw_shard_sizes) == 2
        and raw_shard_sizes[0] > 0
        and raw_shard_sizes[1] > 0
    ):
        primary_bytes = raw_shard_sizes[0]
        ple_bytes = raw_shard_sizes[1]
    elif fmt == "safetensors" and is_exl3 and arch_family in ("qwen4-35b-a3b", "qwen4") and weight_bytes > 0:
        ngram_bytes = sum(
            sz for fp, sz in weight_sizes if _TABLE_SHARD_TOKEN_RE.search(fp)
        )
        if 0 < ngram_bytes < weight_bytes:
            ple_bytes = ngram_bytes
            primary_bytes = max(1, weight_bytes - ple_bytes)
        elif weight_bytes >= int(48 * 1024**3):
            # Full BF16 PLE Engram table (~40.96 GB / 38.15 GiB) + ~1 GB embed_tokens kept on host RAM.
            ple_bytes = min(_EXL3_BF16_PLE_BYTES, int(round(weight_bytes * 0.68)))
            embed_host_bytes = int(round(1.02 * 1000**3))
            primary_bytes = max(1, weight_bytes - ple_bytes - embed_host_bytes)
        else:
            ple_bytes = int(round(weight_bytes * 0.34))
            primary_bytes = max(1, weight_bytes - ple_bytes)
    elif arch_family in ("qwen4-35b-a3b", "qwen4") and weight_bytes > 0:
        ple_bytes = int(round(weight_bytes * 0.35))
        primary_bytes = max(1, weight_bytes - ple_bytes)
    elif has_engram_table and weight_bytes > 0:
        ple_bytes = _estimate_deepseek_engram_bytes(
            weight_bytes, weight_sizes, raw_shard_sizes, fmt, arch_low
        )
        primary_bytes = max(1, weight_bytes - ple_bytes)

    table_kind = "engram" if (ple_bytes > 0 and (has_engram_table or "engram" in arch_low)) else ("ple" if ple_bytes > 0 else "")

    return {
        "format": fmt,
        "arch_family": arch_family,
        "is_moe": is_moe,
        "is_mla": is_mla,
        "is_ple_hybrid": is_ple_hybrid,
        "is_exl3": is_exl3,
        "has_native_mtp": has_native_mtp,
        "dflash2_drafter_id": dflash2_drafter_id,
        "seppia_supported_model": arch_family in COLABONE_SEPPIA_MODEL_FAMILIES,
        "strata_supported_model": arch_family in COLABONE_STRATA_MODEL_FAMILIES,
        "total_bytes": total_bytes,
        "primary_bytes": primary_bytes,
        "ple_bytes": ple_bytes,
        "table_kind": table_kind,
        "quantization": quant_hint,
        "cpu_moe_layers": cpu_moe_layers,
    }


def _estimate_kv_mib(profile: dict[str, Any], ctx_tokens: int, kv_mode: str) -> int:
    """First-principles VRAM footprint (MiB) of KV cache + constant linear-attention state.

    Physical equations:
    - Qwen4-35B-A3B (40 layers = 30 Gated DeltaNet + 10 QSA, 2 KV heads x 256 head_dim + block-4 indexer):
      ~20.6 KiB/token in BF16 (~165 MiB / 8K) + ~32 MiB O(1) linear-attention state.
      SealKV 4-bit (~4.41 bit/val, 4K KL 0.00106) -> ~1.5 GiB @ 256K, ~2.9 GiB @ 512K.
      SealKV 3-bit (~3.41 bit/val, 4K KL 0.00205) -> ~1.1 GiB @ 256K, ~2.3 GiB @ 512K.
      SealKV 2-bit (~2.41 bit/val, 4K KL 0.00465) -> ~1.7 GiB @ 512K, ~3.3 GiB @ 1M.
    - Hybrid MLA / DeltaNet (Qwen3.8, DeepSeek-V3/V4, GLM-5): ~280 MiB / 8K BF16 + 32 MiB state.
    - Hybrid SWA (Gemma-4): ~240 MiB / 8K BF16 + 192 MiB sliding-window state.
    - Generic dense/MoE GQA: scaled by active non-PLE weights instead of total disk bytes.
    """
    ctx = max(512, int(ctx_tokens or 8192))
    arch = str(profile.get("arch_family") or "generic")
    primary_mib = float(profile.get("primary_bytes") or 0) / (1024 * 1024)
    if arch in ("qwen4-35b-a3b", "qwen4", "inkling-2-mini"):
        bf16_per_8k = 165.0
        const_state_mib = 32.0
    elif arch == "deepseek-v4":
        # DeepSeek-V4 / V4.1 CSA2 + HCA cross-layer compressed KV (~4.7 GiB/1M Q8_0, ~2.6 GiB/1M Q4_0 per stream).
        bf16_per_8k = 70.0
        const_state_mib = 64.0
    elif arch in ("qwen3.8", "deepseek-v3", "glm-5"):
        bf16_per_8k = 280.0
        const_state_mib = 32.0
    elif arch == "gemma-4":
        bf16_per_8k = 240.0
        const_state_mib = 192.0
    elif profile.get("is_ple_hybrid"):
        bf16_per_8k = 280.0
        const_state_mib = 32.0
    else:
        const_state_mib = 0.0
        if primary_mib < 4096:
            bf16_per_8k = 160.0
        elif primary_mib < 12288:
            bf16_per_8k = 320.0
        elif primary_mib < 30720:
            bf16_per_8k = 512.0
        else:
            bf16_per_8k = 1024.0
    scale = {
        "bf16": 1.0,
        "q8_0": 0.53,
        "seal4": 0.28,
        "seal3": 0.22,
        "q4_0": 0.29,
        "seal2": 0.16,
    }.get(kv_mode, 0.53)
    return max(32, int(round(const_state_mib + (ctx / 8192.0) * bf16_per_8k * scale)))


estimate_colabone_kv_mib = _estimate_kv_mib


def _compute_max_zero_eviction_ctx(
    profile: dict[str, Any],
    usable_vram_mib: float,
    primary_mib: float,
    drafter_vram_mib: float,
    kv_mode: str | Callable[[int], str],
) -> int:
    """Return the largest standard context length fitting in VRAM without evicting any MoE expert."""
    if usable_vram_mib <= 0 or primary_mib <= 0:
        return 0
    free_for_kv = usable_vram_mib - primary_mib - drafter_vram_mib - 768.0
    if free_for_kv <= 0:
        return 0
    best = 0
    for step in COLABONE_STANDARD_CTX_LADDER:
        step_kv = kv_mode(step) if callable(kv_mode) else kv_mode
        if _estimate_kv_mib(profile, step, step_kv) <= free_for_kv:
            best = step
        elif not callable(kv_mode):
            break
    return best


def _estimate_runtime_overhead_mib(primary_mib: float) -> int:
    if primary_mib <= 0:
        return 0
    if primary_mib < 512:
        return int(round(primary_mib * 0.15 + 128.0))
    return int(round(min(1536.0, max(384.0, primary_mib * 0.04 + 384.0))))


def _compute_llama_moe_cache_mib(
    vram_total_mib: int,
    vram_free_mib: int,
    primary_mib: float,
    kv_mib: int,
    *,
    moe_residency: float = 1.0,
    host_ram_headroom_mib: float | None = None,
) -> int:
    """Compute a dynamic GPU LRU MoE expert cache budget (MiB) without starving static layers or host RAM."""
    if vram_free_mib <= 0 or primary_mib <= 0:
        return 0
    # Full residency does not need a host-to-GPU MoE LRU cache.
    if primary_mib * 1.06 + kv_mib + 1280 <= vram_free_mib:
        return 0

    def _round_gib(mib: float) -> int:
        return max(1024, int(round(mib / 1024.0)) * 1024)

    # Deduct KV footprint beyond the ~2 GiB baseline margin so multi-stream / ultra-long KV
    # never combines with a fixed 24 GiB MoE cache to evict static backbone layers onto CPU RAM.
    vram_after_kv_mib = max(0.0, float(vram_free_mib) - max(0.0, float(kv_mib) - 2048.0))
    if vram_total_mib >= 90000:
        if vram_after_kv_mib < 24576.0:
            cache_mib = _round_gib(vram_after_kv_mib * 0.25) if vram_after_kv_mib >= 12288.0 else 0
        else:
            cache_mib = min(24576, max(8192, _round_gib(vram_after_kv_mib * 0.28)))
    elif vram_total_mib >= 75000:
        if vram_after_kv_mib < 20480.0:
            cache_mib = _round_gib(vram_after_kv_mib * 0.22) if vram_after_kv_mib >= 12288.0 else 0
        else:
            cache_mib = min(20480, max(8192, _round_gib(vram_after_kv_mib * 0.25)))
    elif vram_total_mib >= 36000:
        if vram_after_kv_mib < 12288.0:
            cache_mib = 0
        else:
            cache_mib = min(8192, max(4096, _round_gib(vram_after_kv_mib * 0.22)))
    elif vram_total_mib >= 20000:
        # Under heavy spill (<65% residency) on L4 24G, keep LRU cache lean (2 GiB) so static layers
        # stay on GPU during long Prefill instead of spilling onto 6-core host CPU.
        if moe_residency < 0.65:
            cache_mib = 2048
        else:
            cache_mib = min(4096, max(2048, _round_gib(vram_after_kv_mib * 0.18)))
    elif vram_total_mib >= 12000:
        cache_mib = 1536
    else:
        cache_mib = 0

    if cache_mib > 0 and host_ram_headroom_mib is not None:
        if host_ram_headroom_mib < 2048.0:
            return 0
        ram_cap_mib = max(1024, int(host_ram_headroom_mib // 1024.0) * 1024)
        cache_mib = min(cache_mib, ram_cap_mib)
    return cache_mib


def _estimate_speed_band(
    engine: ColabOneConcreteEngine,
    spec_mode: str,
    cap: str,
    vram_total_mib: int,
    full_vram: bool,
    is_moe: bool,
    gpu_name: str,
    *,
    seppia_fast_kernel: bool = True,
    seppia_moe_residency: float = 1.0,
    seppia_ple_fits_in_ram: bool = True,
    strata_ple_direct: bool = False,
    primary_mib: float = 0.0,
    weight_residency: float = 1.0,
    host_ram_fits: bool = True,
) -> tuple[str, str]:
    """Return (speed_tier, estimated_tps_range) calibrated to hardware bandwidth, kernels, & 3-tier residency."""
    name_up = str(gpu_name or "").upper()
    is_l4 = "L4" in name_up and "L40" not in name_up
    is_t4 = "T4" in name_up
    is_blackwell = cap in ("12.0", "10.0") or "G4" in name_up or "PRO 6000" in name_up
    is_hopper = cap == "9.0" or "H100" in name_up or "H200" in name_up
    is_a100 = cap == "8.0" or "A100" in name_up

    if engine == "seppia":
        seppia_cliff = (
            (not full_vram)
            and (
                (not seppia_fast_kernel)
                or seppia_moe_residency < COLABONE_SEPPIA_MIN_OFFLOAD_RESIDENCY
                or (not seppia_ple_fits_in_ram)
            )
        )
        if is_blackwell:
            if full_vram:
                if not seppia_fast_kernel:
                    if spec_mode == "dflash2":
                        return ("ultra", "260-480 tok/s")
                    if spec_mode == "mtp":
                        return ("fast", "190-340 tok/s")
                    return ("fast", "130-220 tok/s")
                if spec_mode == "dflash2":
                    return ("ultra", "450-850 tok/s")
                if spec_mode == "mtp":
                    return ("ultra", "320-600 tok/s")
                return ("fast", "200-340 tok/s")
            if seppia_cliff:
                return ("hybrid", "25-65 tok/s")
            if spec_mode == "mtp":
                return ("fast", "180-320 tok/s")
            return ("fast", "140-260 tok/s")
        if is_l4:
            if full_vram:
                if not seppia_fast_kernel:
                    if spec_mode == "dflash2":
                        return ("fast", "110-180 tok/s")
                    if spec_mode == "mtp":
                        return ("fast", "80-130 tok/s")
                    return ("balanced", "55-90 tok/s")
                if spec_mode == "dflash2":
                    return ("ultra", "180-280 tok/s")
                if spec_mode == "mtp":
                    return ("fast", "120-185 tok/s")
                return ("fast", "80-120 tok/s")
            if seppia_cliff:
                return ("hybrid", "12-30 tok/s")
            # Fast k-quant light/moderate MoE offload (e.g. UD-Q4_K_XL / UD-Q5_K_M) with PLE in RAM.
            if seppia_moe_residency >= 0.82:
                if spec_mode == "mtp":
                    return ("fast", "95-155 tok/s")
                if spec_mode == "dflash2":
                    return ("balanced", "65-115 tok/s")
                return ("balanced", "65-105 tok/s")
            if spec_mode == "mtp":
                return ("fast", "85-145 tok/s")
            if spec_mode == "dflash2":
                return ("balanced", "55-100 tok/s")
            return ("balanced", "55-95 tok/s")
        # RTX 3090/4090 or other sm_86/sm_89 workstation GPUs
        if full_vram:
            if not seppia_fast_kernel:
                return ("fast", "180-340 tok/s" if spec_mode in ("dflash2", "mtp") else "110-180 tok/s")
            if spec_mode == "dflash2":
                return ("ultra", "350-750 tok/s")
            if spec_mode == "mtp":
                return ("ultra", "280-550 tok/s")
            return ("fast", "160-260 tok/s")
        if seppia_cliff:
            return ("hybrid", "15-40 tok/s")
        return ("fast", "105-200 tok/s" if spec_mode == "mtp" else ("75-150 tok/s" if spec_mode == "dflash2" else "65-120 tok/s"))

    if engine == "strata":
        if is_blackwell or is_hopper:
            if full_vram:
                return ("ultra", "240-420 tok/s" if spec_mode == "mtp" else "160-260 tok/s")
            return ("fast", "95-170 tok/s" if spec_mode == "mtp" else "70-125 tok/s")
        if is_a100:
            if full_vram:
                return ("fast", "165-280 tok/s" if spec_mode == "mtp" else "110-180 tok/s")
            return ("fast", "80-140 tok/s" if spec_mode == "mtp" else "55-95 tok/s")
        if is_l4:
            if full_vram:
                return ("fast", "110-175 tok/s" if spec_mode == "mtp" else "75-115 tok/s")
            if strata_ple_direct:
                return ("balanced", "45-85 tok/s" if spec_mode == "mtp" else "38-68 tok/s")
            return ("balanced", "55-95 tok/s" if spec_mode == "mtp" else "45-75 tok/s")
        if is_t4:
            if full_vram:
                return ("balanced", "55-90 tok/s" if spec_mode == "mtp" else "40-65 tok/s")
            return ("balanced", "32-60 tok/s" if strata_ple_direct else "24-45 tok/s")
        return ("fast", "90-160 tok/s" if full_vram else "55-110 tok/s")

    if engine == "sglang":
        if is_blackwell or is_hopper:
            if spec_mode == "dflash2":
                return ("ultra", "350-900+ tok/s")
            if spec_mode == "mtp":
                return ("ultra", "220-480 tok/s")
            return ("ultra", "140-260 tok/s (单流) / 850+ tok/s (并发)")
        if is_a100:
            if spec_mode == "dflash2":
                return ("ultra", "200-420 tok/s")
            if spec_mode == "mtp":
                return ("fast", "140-280 tok/s")
            return ("fast", "95-160 tok/s (单流) / 500+ tok/s (并发)")
        if is_l4:
            if spec_mode == "dflash2":
                return ("fast", "140-230 tok/s")
            if spec_mode == "mtp":
                return ("fast", "100-170 tok/s")
            return ("balanced", "65-110 tok/s")
        return ("fast", "100-220 tok/s")

    # llama_cpp
    if full_vram:
        if is_blackwell or is_hopper:
            if not is_moe and primary_mib > 50000:
                return ("balanced", "25-45 tok/s")
            if not is_moe and primary_mib > 24000:
                return ("fast", "50-90 tok/s")
            return ("ultra" if spec_mode == "mtp" else "fast", "180-320 tok/s" if spec_mode == "mtp" else "110-190 tok/s")
        if is_a100:
            if not is_moe and primary_mib > 50000:
                return ("balanced", "20-38 tok/s")
            if not is_moe and primary_mib > 24000:
                return ("balanced", "40-70 tok/s")
            return ("fast", "110-190 tok/s" if spec_mode == "mtp" else "75-130 tok/s")
        if is_l4:
            if not is_moe and primary_mib > 14000:
                return ("balanced", "15-28 tok/s")
            return ("fast" if spec_mode == "mtp" else "balanced", "105-165 tok/s" if spec_mode == "mtp" else "75-115 tok/s")
        if is_t4:
            if not is_moe and primary_mib > 8000:
                return ("balanced", "18-35 tok/s")
            return ("balanced", "40-75 tok/s")
        return ("fast", "80-150 tok/s")

    # Hybrid / CPU-offloaded llama_cpp (calibrated to VRAM residency % + host RAM fit)
    if not host_ram_fits:
        return ("hybrid", "2-6 tok/s" if is_moe else "1-4 tok/s")
    if is_moe:
        if is_blackwell or is_hopper or is_a100:
            if weight_residency >= 0.80:
                return ("balanced", "40-70 tok/s" if spec_mode == "mtp" else "30-55 tok/s")
            if weight_residency >= 0.62:
                return ("balanced", "25-45 tok/s" if spec_mode == "mtp" else "18-35 tok/s")
            if weight_residency >= 0.45:
                return ("hybrid", "15-28 tok/s" if spec_mode == "mtp" else "10-22 tok/s")
            return ("hybrid", "6-14 tok/s")
        if is_l4:
            if weight_residency >= 0.40:
                return ("hybrid", "22-42 tok/s" if spec_mode == "mtp" else "18-35 tok/s")
            return ("hybrid", "6-14 tok/s")
        return ("hybrid", "10-24 tok/s" if weight_residency >= 0.40 else "4-10 tok/s")
    return ("hybrid", "10-22 tok/s" if weight_residency >= 0.65 else "3-10 tok/s")


def _format_ctx_label(ctx: int) -> str:
    if ctx >= 1048576:
        return "1M"
    return f"{round(ctx / 1024)}K"


def recommend_colabone_inference_plan(
    model: Any,
    gpu: Mapping[str, Any] | None = None,
    *,
    host_ram_avail_mib: int = 0,
    disk_free_mib: int = 0,
    context_length: int | None = None,
    requested_engine: str | None = None,
    requested_speculative: str | None = None,
    requested_kv_cache: str | None = None,
    requested_parallel_slots: int | None = None,
) -> dict[str, Any]:
    """Compute precision-first, 4-engine hardware-aware inference recommendation."""
    gpu_map = dict(gpu or {})
    gpu_name = str(gpu_map.get("name") or "")
    vram_total_mib = max(0, int(gpu_map.get("total_mib") or 0))
    vram_used_mib = max(0, int(gpu_map.get("used_mib") or 0))
    vram_free_mib = max(0, vram_total_mib - vram_used_mib) if vram_total_mib > 0 else 0
    compute_cap = normalize_colabone_compute_cap(gpu_map.get("compute_cap"), gpu_name)
    cap_tuple = compute_cap_tuple(compute_cap)

    profile = infer_colabone_model_profile(model)
    fmt: ColabOneModelFormat = profile["format"]
    is_exl3 = bool(profile.get("is_exl3"))
    primary_mib = profile["primary_bytes"] / (1024 * 1024)
    total_mib = profile["total_bytes"] / (1024 * 1024)
    ple_mib = profile["ple_bytes"] / (1024 * 1024)

    ctx = int(
        context_length
        if context_length is not None and int(context_length) > 0
        else (_attr_or_key(model, "context_length", 8192) or 8192)
    )
    req_engine = str(
        requested_engine
        if requested_engine is not None
        else (_attr_or_key(model, "engine", "auto") or "auto")
    ).strip().lower()
    if req_engine not in COLABONE_ENGINE_CHOICES:
        req_engine = "auto"

    req_spec = str(
        requested_speculative
        if requested_speculative is not None
        else (_attr_or_key(model, "speculative_mode", "auto") or "auto")
    ).strip().lower()
    if req_spec not in COLABONE_SPECULATIVE_CHOICES:
        req_spec = "auto"

    req_kv = str(
        requested_kv_cache
        if requested_kv_cache is not None
        else (_attr_or_key(model, "kv_cache_mode", "auto") or "auto")
    ).strip().lower()
    if req_kv not in COLABONE_KV_CACHE_CHOICES:
        req_kv = "auto"

    raw_req_parallel = (
        requested_parallel_slots
        if requested_parallel_slots is not None
        else _attr_or_key(model, "parallel_slots", 0)
    )
    try:
        req_parallel = int(raw_req_parallel or 0)
    except (TypeError, ValueError):
        req_parallel = 0
    req_parallel = max(0, min(64, req_parallel))

    # First-principles 3-tier storage + operator fast-path evaluation.
    quant_label = str(profile.get("quantization") or "")
    seppia_fast_kernel = is_colabone_seppia_fast_quant(fmt, quant_label)
    eff_host_ram_mib = (
        max(0, int(host_ram_avail_mib or 0))
        if int(host_ram_avail_mib or 0) > 0
        else _infer_default_host_ram_avail_mib(vram_total_mib)
    )
    usable_vram_mib = max(0.0, vram_free_mib - 512.0) if vram_free_mib > 0 else 0.0
    seppia_init_kv_mode = (
        "seal4"
        if req_kv == "q4_0"
        else req_kv
        if req_kv in ("bf16", "q8_0", "seal4", "seal3", "seal2")
        else (
            "seal2"
            if ctx > 524288
            else (
                "seal3"
                if ctx > 262144
                else ("seal4" if primary_mib + 1536.0 > usable_vram_mib else "q8_0")
            )
        )
    )
    seppia_init_kv_mib = _estimate_kv_mib(profile, min(ctx, 16384), seppia_init_kv_mode)
    seppia_moe_ratio = 0.88 if profile["is_moe"] else 0.0
    moe_total_mib = primary_mib * seppia_moe_ratio
    dense_non_expert_mib = primary_mib - moe_total_mib
    seppia_init_full_vram = (
        vram_free_mib > 0
        and primary_mib > 0
        and (primary_mib + seppia_init_kv_mib + 768.0 <= usable_vram_mib)
    )
    seppia_full_vram_with_dflash2 = (
        vram_free_mib > 0
        and primary_mib > 0
        and (primary_mib + seppia_init_kv_mib + 768.0 + 768.0 <= usable_vram_mib)
    )
    if vram_free_mib > 0 and moe_total_mib > 0:
        if seppia_init_full_vram:
            seppia_moe_residency_base = 1.0
        else:
            vram_for_moe = max(
                0.0,
                usable_vram_mib - dense_non_expert_mib - seppia_init_kv_mib - 768.0,
            )
            seppia_moe_residency_base = min(1.0, vram_for_moe / moe_total_mib)
    else:
        seppia_moe_residency_base = 1.0
    seppia_pinned_moe_base_mib = (
        0 if seppia_init_full_vram else int(round(moe_total_mib))
    )
    seppia_embed_pinned_mib = (
        970
        if (profile["is_ple_hybrid"] and (not seppia_init_full_vram or usable_vram_mib - primary_mib < 2560.0))
        else 0
    )
    seppia_ple_fits_in_ram = (
        True
        if (ple_mib <= 0 or eff_host_ram_mib <= 0)
        else (
            eff_host_ram_mib - seppia_pinned_moe_base_mib - seppia_embed_pinned_mib
            >= ple_mib + 4096.0
        )
    )

    # Evaluate each of the 4 engines against hardware + model physics.
    seppia_ok = False
    seppia_auto_suitable = False
    seppia_reason = ""
    if not profile["seppia_supported_model"]:
        seppia_reason = "Seppia 当前仅专精 Qwen4-35B-A3B 与 Inkling-2-Mini 架构"
    elif fmt not in ("gguf", "safetensors"):
        seppia_reason = "模型格式不受 Seppia 支持"
    elif compute_cap and compute_cap not in COLABONE_SEPPIA_COMPUTE_CAPS:
        seppia_reason = (
            f"Seppia 预编译核仅覆盖 sm_86 / sm_89 (L4) / sm_120 (G4)，当前显卡为 {format_colabone_sm_label(compute_cap) or compute_cap}"
        )
    elif not compute_cap and vram_total_mib > 0:
        seppia_reason = "未能确认当前显卡是否支持 Seppia（需 sm_86 / sm_89 / sm_120）"
    elif is_exl3 and vram_free_mib > 0 and primary_mib > 0 and not seppia_init_full_vram:
        seppia_reason = "Seppia 原生 EXL3 格点核要求主干全显存常驻（当前显存不足以完整装下 EXL3 专家权重）"
    elif is_exl3 and not seppia_ple_fits_in_ram:
        seppia_reason = "当前宿主机可用内存不足以常驻 EXL3 的 BF16 PLE 词表（建议 L4 53G 及以上内存或换用 GGUF + Strata）"
    else:
        seppia_ok = True
        seppia_auto_suitable = True
        if vram_free_mib > 0 and primary_mib > 0 and not seppia_init_full_vram:
            has_cliff = (
                (not seppia_fast_kernel)
                or (seppia_moe_residency_base < COLABONE_SEPPIA_MIN_OFFLOAD_RESIDENCY)
                or (not seppia_ple_fits_in_ram)
            )
            if fmt == "gguf" and has_cliff:
                seppia_auto_suitable = False
                if not seppia_fast_kernel:
                    seppia_reason = (
                        f"Seppia 对 {quant_label or '当前'} 量化缺少快核且显存溢出（约 {int(round(seppia_moe_residency_base * 100))}% 常驻），小内存下更适合 Strata 零内存 PLE 或 llama.cpp"
                    )
                elif not seppia_ple_fits_in_ram:
                    seppia_reason = "Seppia 锁定 MoE 专家后会挤占 PLE 词表内存触发磁盘缺页，更适合 Strata (--ple-io direct) 或 llama.cpp"
                else:
                    seppia_reason = (
                        f"显存仅能常驻约 {int(round(seppia_moe_residency_base * 100))}% MoE 专家，Seppia 跨 PCIe 搬运开销过大，建议换 Strata 或 UD-Q4_K_XL / UD-IQ4_XS"
                    )
            elif fmt == "safetensors" and not seppia_fast_kernel:
                seppia_auto_suitable = False
                seppia_reason = f"Seppia 缺少 {quant_label or '当前'} Safetensors 专用快核，建议使用 SGLang 或 EXL3 / NVFP4"
            else:
                seppia_reason = (
                    f"0-VRAM Host PLE + Seppia 快核热专家显存池（约 {int(round(seppia_moe_residency_base * 100))}% 常驻）+ 原生 MTP，近无损且避免 PCIe 抖动"
                )
        elif is_exl3:
            seppia_reason = "原生 EXL3 格点量化快核（全显存常驻 + 近 BF16 无损精度 + 0-VRAM PLE）+ SealKV（最高 1M）+ DFlash2 极速解码"
        elif not seppia_fast_kernel and fmt == "gguf":
            seppia_reason = "全显存常驻 + 0-VRAM Host PLE + SealKV（最高 1M 上下文）+ DFlash2 极速解码"
        else:
            seppia_reason = "全显存常驻 + 0-VRAM Host PLE + SealKV（最高 1M 上下文）+ DFlash2 极限解码"

    # Strata (MIT license): wide CUDA sm_60-sm_120 coverage + --ple-io direct zero-RAM PLE streaming.
    strata_ok = False
    strata_reason = ""
    strata_spill_mib = max(0.0, primary_mib - usable_vram_mib) if (vram_free_mib > 0 and primary_mib > 0) else 0.0
    strata_needs_direct_ple = bool(
        profile["is_ple_hybrid"]
        and ple_mib > 0
        and eff_host_ram_mib > 0
        and (
            eff_host_ram_mib <= COLABONE_STRATA_DIRECT_PLE_RAM_CEILING_MIB
            or (not seppia_ple_fits_in_ram)
            or (eff_host_ram_mib - strata_spill_mib < ple_mib + 4096.0)
        )
    )
    if fmt != "gguf":
        strata_reason = "Strata 当前仅加载 GGUF 权重格式，当前为 Safetensors"
    elif not profile["strata_supported_model"]:
        strata_reason = "Strata 当前专精 Qwen4-35B-A3B、Qwen3.8-Flash-Next 与 Inkling-2-Mini 架构"
    elif compute_cap and cap_tuple < (7, 0):
        strata_reason = f"Strata CUDA 12 预编译核需 sm_70 及以上显卡，当前为 {format_colabone_sm_label(compute_cap)}"
    else:
        strata_ok = True
        if strata_needs_direct_ple:
            strata_reason = "MIT 开源 + --ple-io direct 零内存 PLE 直读（把宿主机内存 100% 留给 MoE 专家）+ 全架构 CUDA 热专家缓存"
        else:
            strata_reason = "MIT 开源 + 全显卡 CUDA 12 覆盖（含 T4 / A100 / L4 / H100 / G4）+ 自适应 MoE 热专家显存池"

    sglang_ok = False
    sglang_reason = ""
    if fmt != "safetensors":
        sglang_reason = "SGLang 需要 Safetensors (FP8 / NVFP4 / BF16 / AWQ) 权重格式，当前为 GGUF"
    elif is_exl3:
        sglang_reason = "SGLang 不支持 EXL3 格点量化权重，请使用 Seppia 原生 EXL3 快核"
    elif compute_cap and cap_tuple < (8, 0):
        sglang_reason = f"SGLang 需要 Ampere (sm_80) 及以上显卡，当前为 {format_colabone_sm_label(compute_cap)}"
    elif vram_total_mib > 0 and primary_mib > 0 and primary_mib * 1.05 > vram_total_mib:
        sglang_reason = "模型主干体积超出当前显存，SGLang 无法自动热专家卸载（请换大显存卡或使用 Seppia/Strata/GGUF）"
    else:
        sglang_ok = True
        sglang_reason = "RadixAttention 自动前缀缓存 + Continuous Batching + DFlash2 块并行验证，高并发与长会话最强"

    llama_ok = fmt == "gguf"
    if not llama_ok:
        llama_reason = "llama.cpp 仅装载 GGUF 格式权重，当前为 Safetensors"
    else:
        if profile["is_moe"] and vram_free_mib > 0 and primary_mib * 1.06 + 1536 > vram_free_mib:
            llama_reason = "全显卡通用 + 原生全格式 CUDA 核 + 自适应 MoE 热专家显存缓存（重度卸载自动规避投机抖动）"
        elif profile["has_native_mtp"]:
            llama_reason = "全显卡通用 + 原生 MTP 投机解码 + 高精度 KV 缓存"
        else:
            llama_reason = "全显卡与全社区 GGUF 通用主力引擎（FlashAttn + 智能显存装配）"

    # First-principles 4-engine automatic selection.
    if fmt == "safetensors":
        if is_exl3:
            # EXL3 is exclusively handled by Seppia; never misroute to SGLang when GPU is incompatible.
            recommended_engine: ColabOneConcreteEngine = "seppia"
        elif sglang_ok and (vram_total_mib >= 36000 or not seppia_auto_suitable):
            recommended_engine = "sglang"
        elif seppia_auto_suitable:
            recommended_engine = "seppia"
        elif sglang_ok:
            recommended_engine = "sglang"
        elif seppia_ok:
            recommended_engine = "seppia"
        else:
            recommended_engine = "sglang"
    else:
        # GGUF routing:
        # 1) Seppia when full-VRAM or fast-kernel + >=65% residency + PLE fits in RAM.
        # 2) Strata when Seppia cannot run cleanly AND host RAM is tight (--ple-io direct) or GPU VRAM spills.
        # 3) llama.cpp as universal GGUF engine (instant full-VRAM load on H100/A100 80G + safety fallback).
        strata_preferred_for_gguf = strata_ok and (
            (not seppia_auto_suitable)
            and (strata_needs_direct_ple or strata_spill_mib > 0)
        )
        if seppia_auto_suitable:
            recommended_engine = "seppia"
        elif strata_preferred_for_gguf:
            recommended_engine = "strata"
        else:
            recommended_engine = "llama_cpp"

    engine_ok_map: dict[ColabOneConcreteEngine, bool] = {
        "seppia": seppia_ok,
        "strata": strata_ok,
        "sglang": sglang_ok,
        "llama_cpp": llama_ok,
    }
    engine_reason_map: dict[ColabOneConcreteEngine, str] = {
        "seppia": seppia_reason,
        "strata": strata_reason,
        "sglang": sglang_reason,
        "llama_cpp": llama_reason,
    }

    override_rejected_reason = ""
    if req_engine == "auto":
        effective_engine: ColabOneConcreteEngine = recommended_engine
    else:
        chosen = req_engine  # type: ignore[assignment]
        if engine_ok_map.get(chosen, False):
            effective_engine = chosen
        else:
            override_rejected_reason = engine_reason_map.get(chosen, "所选引擎不兼容当前硬件或模型格式")
            effective_engine = recommended_engine

    effective_engine_available = bool(engine_ok_map.get(effective_engine, False))

    # Estimate non-Seppia MoE residency for llama.cpp / Strata speculative & cache gating.
    runtime_overhead_mib = _estimate_runtime_overhead_mib(primary_mib)
    # llama.cpp's llama_kv_cache_dsv4 (DeepSeek-V4 / V4.1) ignores --kv-unified and allocates
    # one independent KV stream per parallel slot (n_stream = n_seq_max). For dsv4 on llama.cpp,
    # size parallel slots up front so KV quant, MoE cache, residency, and spill reflect the true
    # multi-stream footprint; for all other engines/models (kv_stream_multiplier == 1), size
    # concurrency after final full_vram / estimated_vram_mib so there is zero estimation drift.
    kv_per_slot_dedicated = effective_engine == "llama_cpp" and profile["arch_family"] == "deepseek-v4"
    engine_max_parallel_map: dict[ColabOneConcreteEngine, int] = {
        "sglang": 64,
        "seppia": 64,
        "llama_cpp": 32,
        "strata": 1,
    }
    engine_max_parallel_slots = engine_max_parallel_map[effective_engine]
    recommended_parallel_slots = 1
    effective_parallel_slots = 1
    prelim_dsv4_full_vram = False
    if kv_per_slot_dedicated:
        prelim_kv_mode = (
            "bf16"
            if req_kv == "bf16"
            else ("q4_0" if req_kv in ("q4_0", "seal3", "seal2") else "q8_0")
        )
        prelim_single_kv_mib = _estimate_kv_mib(profile, ctx, prelim_kv_mode)
        prelim_est_vram_mib = (
            int(round(primary_mib)) + prelim_single_kv_mib + runtime_overhead_mib
            if primary_mib > 0
            else 0
        )
        prelim_dsv4_full_vram = (
            vram_free_mib > 0 and prelim_est_vram_mib > 0 and prelim_est_vram_mib <= vram_free_mib
        )
        prelim_spare_vram_mib = (
            max(0.0, usable_vram_mib - prelim_est_vram_mib) if usable_vram_mib > 0 else 0.0
        )
        if prelim_dsv4_full_vram:
            if vram_total_mib >= 75000:
                base_llama_rec = (
                    16
                    if prelim_spare_vram_mib >= 28000
                    else (8 if prelim_spare_vram_mib >= 12000 else 4)
                )
            elif vram_total_mib >= 36000:
                base_llama_rec = 8 if prelim_spare_vram_mib >= 12000 else 4
            elif vram_total_mib >= 20000:
                base_llama_rec = 4 if prelim_spare_vram_mib >= 4000 else 2
            else:
                base_llama_rec = 2
            if vram_free_mib > 0:
                dsv4_plan_kv_mode = (
                    "q8_0"
                    if req_kv in ("auto", "q8_0", "seal4")
                    else ("bf16" if req_kv == "bf16" else "q4_0")
                )
                dsv4_unit_kv = max(1, _estimate_kv_mib(profile, ctx, dsv4_plan_kv_mode))
                dsv4_vram_cap = max(
                    0.0, usable_vram_mib - primary_mib - runtime_overhead_mib - 6144.0
                )
                max_safe_dsv4 = max(1, int(dsv4_vram_cap // dsv4_unit_kv))
                recommended_parallel_slots = max(1, min(base_llama_rec, max_safe_dsv4))
            else:
                recommended_parallel_slots = base_llama_rec
        elif vram_free_mib > 0:
            # DeepSeek-V4/V4.1 hybrid offload: compute largest safe slot count whose
            # dedicated per-slot KV stays within <=28% VRAM and keeps CPU spill + Engram
            # comfortably inside host RAM (supports 6+ slots @ 1M via symmetric Q4_0 on G4 96G).
            dsv4_plan_kv_mode = (
                "q4_0"
                if req_kv in ("auto", "q4_0", "seal3", "seal2")
                else ("bf16" if req_kv == "bf16" else "q8_0")
            )
            dsv4_unit_kv = max(1, _estimate_kv_mib(profile, ctx, dsv4_plan_kv_mode))
            dsv4_vram_cap = usable_vram_mib * 0.28
            if eff_host_ram_mib > 0:
                base_spill_zero_kv = max(
                    0.0, primary_mib + runtime_overhead_mib - vram_free_mib
                )
                dsv4_ram_cap = max(
                    0.0, eff_host_ram_mib - ple_mib - 10240.0 - base_spill_zero_kv
                )
                dsv4_safe_kv_budget = min(dsv4_vram_cap, dsv4_ram_cap)
            else:
                dsv4_safe_kv_budget = dsv4_vram_cap
            max_safe_dsv4 = max(1, int(dsv4_safe_kv_budget // dsv4_unit_kv))
            tier_cap = (
                6
                if vram_total_mib >= 75000
                else (3 if vram_total_mib >= 36000 else (2 if vram_total_mib >= 20000 else 1))
            )
            recommended_parallel_slots = max(1, min(tier_cap, max_safe_dsv4))
        elif vram_total_mib >= 75000:
            recommended_parallel_slots = 4
        elif vram_total_mib >= 36000:
            recommended_parallel_slots = 3
        elif vram_total_mib >= 20000:
            recommended_parallel_slots = 2
        else:
            recommended_parallel_slots = 1
        effective_parallel_slots = (
            max(1, min(engine_max_parallel_slots, req_parallel))
            if req_parallel > 0
            else recommended_parallel_slots
        )

    kv_stream_multiplier = effective_parallel_slots if kv_per_slot_dedicated else 1

    # Large-context-first smooth KV cache resolution (bf16 -> q8_0 -> seal4 -> seal3 -> seal2 / q4_0).
    prelim_drafter_vram_mib = (
        760
        if (
            effective_engine in ("seppia", "sglang")
            and req_spec in ("auto", "dflash2")
            and profile["dflash2_drafter_id"]
            and (effective_engine == "sglang" or vram_free_mib <= 0 or seppia_full_vram_with_dflash2)
        )
        else 0
    )
    headroom_mib = max(0.0, vram_free_mib - primary_mib - prelim_drafter_vram_mib - runtime_overhead_mib)

    def _resolve_kv_for_ctx(target_ctx: int) -> str:
        if req_kv != "auto":
            chosen = req_kv
            if effective_engine in ("llama_cpp", "strata") and chosen in ("seal4", "seal3", "seal2"):
                chosen = "q8_0" if chosen == "seal4" else "q4_0"
            elif effective_engine == "sglang" and chosen in ("seal4", "seal3", "seal2", "q4_0"):
                chosen = "q8_0"
            elif effective_engine == "seppia" and chosen == "q4_0":
                chosen = "seal4"
            return chosen
        if effective_engine == "seppia":
            bf16_need = _estimate_kv_mib(profile, target_ctx, "bf16")
            q8_need = _estimate_kv_mib(profile, target_ctx, "q8_0")
            seal4_need = _estimate_kv_mib(profile, target_ctx, "seal4")
            seal3_need = _estimate_kv_mib(profile, target_ctx, "seal3")
            if headroom_mib >= bf16_need + 512.0 and target_ctx <= 65536:
                return "bf16"
            if headroom_mib >= q8_need + 512.0 and target_ctx <= 262144:
                return "q8_0"
            if headroom_mib >= seal4_need or target_ctx <= 262144:
                return "seal4"
            if headroom_mib >= seal3_need or target_ctx <= 524288:
                return "seal3"
            return "seal2"
        if effective_engine == "strata":
            bf16_need = _estimate_kv_mib(profile, target_ctx, "bf16")
            q8_need = _estimate_kv_mib(profile, target_ctx, "q8_0")
            if headroom_mib >= bf16_need and target_ctx <= 65536:
                return "bf16"
            if headroom_mib >= q8_need or target_ctx <= 262144:
                return "q8_0"
            return "q4_0"
        if effective_engine == "sglang":
            bf16_need = _estimate_kv_mib(profile, target_ctx, "bf16")
            return "bf16" if (headroom_mib >= bf16_need or cap_tuple < (8, 9)) else "q8_0"
        # llama_cpp: keep Q8_0 by default; auto-compact to symmetric Q4_0 when:
        # 1) non-MLA ultra-long context (>=256K) or VRAM headroom is tight (>=128K), OR
        # 2) DeepSeek-V4/V4.1 per-slot KV streams exceed the comfort VRAM budget (symmetric Q4_0/Q4_0
        #    is natively supported by llama.cpp MLA/dsv4 FlashAttention and cuts KV VRAM by ~47%).
        q8_need_single = _estimate_kv_mib(profile, target_ctx, "q8_0")
        if kv_per_slot_dedicated:
            q8_total_need = q8_need_single * kv_stream_multiplier
            if vram_free_mib > 0:
                if prelim_dsv4_full_vram:
                    kv_comfort_mib = max(
                        4096.0, usable_vram_mib - primary_mib - runtime_overhead_mib - 6144.0
                    )
                else:
                    kv_comfort_mib = max(4096.0, min(14336.0, usable_vram_mib * 0.16))
                if q8_total_need > kv_comfort_mib:
                    return "q4_0"
            return "q8_0"
        if (not profile.get("is_mla")) and (
            target_ctx >= 262144
            or (vram_free_mib > 0 and headroom_mib < q8_need_single and target_ctx >= 131072)
        ):
            return "q4_0"
        return "q8_0"

    effective_kv = _resolve_kv_for_ctx(ctx)
    per_stream_kv_mib = _estimate_kv_mib(profile, ctx, effective_kv)
    kv_mib = per_stream_kv_mib * kv_stream_multiplier
    base_kv_8k_mib = _estimate_kv_mib(profile, 8192, _resolve_kv_for_ctx(8192)) * kv_stream_multiplier
    kv_delta_from_8k_mib = max(0, kv_mib - base_kv_8k_mib) if ctx > 8192 else 0

    if vram_free_mib > 0 and moe_total_mib > 0:
        if primary_mib + kv_mib + runtime_overhead_mib <= vram_free_mib:
            generic_moe_residency = 1.0
        else:
            vram_for_generic_moe = max(
                0.0,
                vram_free_mib - dense_non_expert_mib - kv_mib - runtime_overhead_mib,
            )
            generic_moe_residency = min(1.0, vram_for_generic_moe / moe_total_mib)
    else:
        generic_moe_residency = 1.0

    # Speculative decoding resolution (consistent physics across ALL 4 engines):
    # - Seppia: Full VRAM -> DFlash2 (or MTP); offload >=65% -> native MTP (unless EXL3); heavy spill -> off.
    # - Strata: Native GGUF adapter currently runs plain `--spec 2` without an `--mtp` sidecar -> off.
    # - SGLang: DFlash2 or NEXTN MTP when full VRAM.
    # - llama.cpp: Native MTP ONLY when full VRAM or residency >=70%; heavy spill -> off (no 3.8x PCIe thrash!).
    drafter_id = ""
    if (not effective_engine_available) or req_spec == "off":
        effective_spec = "off"
    elif effective_engine == "seppia":
        if req_spec == "dflash2":
            if profile["dflash2_drafter_id"]:
                effective_spec = "dflash2"
                drafter_id = profile["dflash2_drafter_id"]
            elif profile["has_native_mtp"]:
                effective_spec = "mtp"
            else:
                effective_spec = "off"
        elif req_spec == "mtp":
            effective_spec = "mtp" if profile["has_native_mtp"] else "off"
        else:
            can_full_vram_dflash2 = vram_free_mib <= 0 or seppia_full_vram_with_dflash2
            if can_full_vram_dflash2 and profile["dflash2_drafter_id"]:
                effective_spec = "dflash2"
                drafter_id = profile["dflash2_drafter_id"]
            elif profile["has_native_mtp"] and (
                vram_free_mib <= 0
                or seppia_moe_residency_base >= COLABONE_SEPPIA_MIN_OFFLOAD_RESIDENCY
            ):
                effective_spec = "mtp"
            else:
                effective_spec = "off"
    elif effective_engine == "strata":
        effective_spec = "off"
    elif effective_engine == "sglang":
        if req_spec in ("auto", "dflash2") and profile["dflash2_drafter_id"]:
            effective_spec = "dflash2"
            drafter_id = profile["dflash2_drafter_id"]
        elif req_spec in ("auto", "mtp") and profile["has_native_mtp"]:
            effective_spec = "mtp"
        else:
            effective_spec = "off"
    else:
        # llama.cpp: never enable blind MTP×3 under heavy MoE CPU/PCIe offload.
        if not profile["has_native_mtp"]:
            effective_spec = "off"
        elif req_spec == "auto":
            if (not profile["is_moe"]) or vram_free_mib <= 0 or generic_moe_residency >= COLABONE_LLAMA_MTP_MIN_OFFLOAD_RESIDENCY:
                effective_spec = "mtp"
            else:
                effective_spec = "off"
        else:
            effective_spec = "mtp"

    drafter_vram_mib = 760 if effective_spec == "dflash2" else 0
    headroom_mib = max(0.0, vram_free_mib - primary_mib - drafter_vram_mib - runtime_overhead_mib)
    active_weight_mib = int(round(primary_mib))
    host_ple_mib = int(round(ple_mib))
    estimated_vram_mib = (
        active_weight_mib + kv_mib + drafter_vram_mib + runtime_overhead_mib
        if active_weight_mib > 0
        else 0
    )
    supports_ultra_long_ctx = (
        effective_engine in ("seppia", "strata", "sglang")
        or profile["arch_family"] in COLABONE_ULTRA_LONG_CTX_FAMILIES
        or bool(profile["is_ple_hybrid"])
    )
    full_vram = (
        (
            seppia_full_vram_with_dflash2
            if effective_spec == "dflash2"
            else seppia_init_full_vram
        )
        if effective_engine == "seppia"
        else (vram_free_mib > 0 and estimated_vram_mib > 0 and estimated_vram_mib <= vram_free_mib)
    )
    if effective_engine == "seppia" and vram_free_mib > 0 and moe_total_mib > 0 and not full_vram:
        vram_for_moe_eff = max(
            0.0,
            usable_vram_mib
            - dense_non_expert_mib
            - seppia_init_kv_mib
            - 768.0
            - (768.0 if effective_spec == "dflash2" else 0.0),
        )
        effective_moe_residency = min(1.0, vram_for_moe_eff / moe_total_mib)
    elif effective_engine in ("llama_cpp", "strata") and not full_vram and moe_total_mib > 0:
        effective_moe_residency = generic_moe_residency
    else:
        effective_moe_residency = 1.0 if full_vram else seppia_moe_residency_base

    moe_residency_pct = int(round(max(0.0, min(1.0, effective_moe_residency)) * 100))
    pinned_moe_mib = (
        0
        if (effective_engine != "seppia" or full_vram)
        else int(round(moe_total_mib))
    )
    base_llama_spill_mib = (
        max(0.0, float(estimated_vram_mib) - float(vram_free_mib))
        if (vram_free_mib > 0 and estimated_vram_mib > 0)
        else 0.0
    )
    # Only cap MoE LRU cache by host RAM when base spill + PLE actually fits in host RAM
    # (so shrinking MoE cache genuinely prevents host RAM overflow rather than disabling
    # small GPU caches on RAM-constrained GPUs like T4 12G running 56G models).
    moe_cache_ram_cap_mib = (
        eff_host_ram_mib - base_llama_spill_mib - ple_mib - 4096.0
        if (
            eff_host_ram_mib > 0
            and ple_mib > 0
            and (base_llama_spill_mib + ple_mib + 4096.0) < eff_host_ram_mib
        )
        else None
    )
    moe_cache_mib = 0
    if effective_engine == "llama_cpp" and profile["is_moe"] and not full_vram:
        moe_cache_mib = _compute_llama_moe_cache_mib(
            vram_total_mib,
            vram_free_mib,
            primary_mib,
            kv_mib,
            moe_residency=effective_moe_residency,
            host_ram_headroom_mib=moe_cache_ram_cap_mib,
        )
    llama_spill_mib = (
        max(0.0, float(estimated_vram_mib + moe_cache_mib) - float(vram_free_mib))
        if (vram_free_mib > 0 and estimated_vram_mib > 0)
        else 0.0
    )
    llama_host_ram_fits = (
        True
        if eff_host_ram_mib <= 0
        else (llama_spill_mib + ple_mib + 2048.0 <= eff_host_ram_mib)
    )
    if effective_engine == "strata" and strata_needs_direct_ple:
        ple_fits_in_ram = True
    elif ple_mib <= 0 or eff_host_ram_mib <= 0:
        ple_fits_in_ram = True
    elif effective_engine == "seppia":
        ple_fits_in_ram = eff_host_ram_mib - pinned_moe_mib - seppia_embed_pinned_mib >= ple_mib + 4096.0
    else:
        ple_fits_in_ram = llama_host_ram_fits

    if profile["is_moe"]:
        weight_residency = effective_moe_residency
    elif full_vram or vram_free_mib <= 0 or primary_mib <= 0:
        weight_residency = 1.0
    else:
        weight_residency = min(1.0, max(0.0, vram_free_mib - kv_mib - runtime_overhead_mib) / primary_mib)
    max_zero_eviction_ctx = _compute_max_zero_eviction_ctx(
        profile,
        usable_vram_mib,
        primary_mib,
        drafter_vram_mib,
        _resolve_kv_for_ctx,
    )

    # Recommended context length (large-context-first while respecting VRAM headroom).
    if effective_engine == "seppia":
        if full_vram:
            recommended_ctx = max(131072, min(262144, max_zero_eviction_ctx or 131072))
        else:
            recommended_ctx = 65536 if effective_moe_residency >= 0.80 else 32768
    elif effective_engine == "strata":
        recommended_ctx = 131072 if full_vram else (65536 if vram_total_mib >= 20000 else 32768)
    elif effective_engine == "sglang":
        recommended_ctx = 131072 if vram_total_mib >= 75000 else 32768
    else:
        if full_vram and vram_total_mib >= 36000:
            recommended_ctx = 65536
        elif full_vram and vram_total_mib >= 20000:
            recommended_ctx = 32768
        elif profile["is_ple_hybrid"] and vram_total_mib >= 20000:
            recommended_ctx = 32768
        else:
            recommended_ctx = 16384 if vram_total_mib >= 20000 else 8192

    if not effective_engine_available:
        speed_tier, estimated_tps = "hybrid", ""
    else:
        speed_tier, estimated_tps = _estimate_speed_band(
            effective_engine,
            effective_spec,
            compute_cap,
            vram_total_mib,
            full_vram,
            profile["is_moe"],
            gpu_name,
            seppia_fast_kernel=seppia_fast_kernel,
            seppia_moe_residency=effective_moe_residency,
            seppia_ple_fits_in_ram=ple_fits_in_ram,
            strata_ple_direct=strata_needs_direct_ple,
            primary_mib=primary_mib,
            weight_residency=weight_residency,
            host_ram_fits=llama_host_ram_fits,
        )

    if not effective_engine_available:
        precision_note = ""
    elif not full_vram and profile["is_moe"]:
        if effective_engine == "seppia":
            precision_note = (
                f"精度优先：保留原权重精度，Seppia 显存可常驻约 {moe_residency_pct}% MoE 专家并开启 0-VRAM PLE"
            )
        elif effective_engine == "strata":
            precision_note = (
                "小内存高精度：Strata 启用 --ple-io direct 零内存 PLE 直读，把宿主机内存全部留给 MoE 专家"
                if strata_needs_direct_ple
                else f"精度优先：Strata 热专家显存池（约 {moe_residency_pct}% 常驻）保留原权重精度"
            )
        elif moe_cache_mib > 0:
            precision_note = f"精度优先：保留高精度权重，启用 {moe_cache_mib} MiB MoE 热专家显存 LRU 缓存"
        else:
            precision_note = "精度优先：GPU 显存与宿主机内存混合装配，保留原权重精度"
    elif is_exl3 and effective_engine == "seppia":
        precision_note = "格点量化近无损：EXL3 核心权重全显存常驻（相比 BF16 困惑度仅 +0.07%），配合 0-VRAM PLE"
    else:
        precision_note = "精度优先：核心权重全显存常驻，配合高精度 KV 缓存"

    # Pre-load physics guardrail warnings (surfaced when manual overrides hit known bottlenecks).
    warnings: list[dict[str, Any]] = []
    preferred_offload_engine: ColabOneConcreteEngine | None = (
        "strata" if strata_ok else ("llama_cpp" if llama_ok else None)
    )
    preferred_offload_label = "切换为 Strata" if preferred_offload_engine == "strata" else "切换为 llama.cpp"

    if not effective_engine_available:
        warnings.append(
            {
                "code": "engine_unsupported_on_gpu",
                "severity": "error",
                "message": engine_reason_map[effective_engine],
            }
        )
    elif effective_engine == "seppia" and vram_free_mib > 0 and primary_mib > 0:
        if (not full_vram) and (not seppia_fast_kernel):
            warn_item: dict[str, Any] = {
                "code": "seppia_slow_quant_offload",
                "severity": "warning",
                "message": (
                    f"Seppia 对 {quant_label or '当前'} 量化缺少快速 CUDA 核且显存溢出（仅约 {moe_residency_pct}% 专家在显存），"
                    "首字与生成速度会显著下降；保留无损精度建议切用 Strata / llama.cpp，或改用 EXL3-24GB / UD-Q4_K_XL / UD-IQ4_XS。"
                ),
            }
            if preferred_offload_engine:
                warn_item["action"] = {
                    "label": preferred_offload_label,
                    "engine": preferred_offload_engine,
                }
            warnings.append(warn_item)
        if (
            (not full_vram)
            and seppia_fast_kernel
            and effective_moe_residency < COLABONE_SEPPIA_MIN_OFFLOAD_RESIDENCY
        ):
            warn_item = {
                "code": "seppia_heavy_offload",
                "severity": "warning",
                "message": (
                    f"Seppia 当前显存仅能常驻约 {moe_residency_pct}% MoE 专家，跨 PCIe 换入开销高，首字与生成速度会显著下降；"
                    "建议切换为 Strata / llama.cpp 混合装配或改选 EXL3-24GB / UD-Q4_K_XL / UD-IQ4_XS。"
                ),
            }
            if preferred_offload_engine:
                warn_item["action"] = {
                    "label": preferred_offload_label,
                    "engine": preferred_offload_engine,
                }
            warnings.append(warn_item)
        if (not full_vram) and (not ple_fits_in_ram) and pinned_moe_mib > 0:
            warn_item = {
                "code": "seppia_ple_ram_pressure",
                "severity": "warning",
                "message": (
                    f"Seppia 锁定约 {pinned_moe_mib / 1024:.1f} GB 宿主机内存存放 MoE 专家后，剩余内存不足以预热 "
                    f"{ple_mib / 1024:.1f} GB PLE 词表，长提示词首字可能触发频繁磁盘随机读取。"
                ),
            }
            if preferred_offload_engine:
                warn_item["action"] = {
                    "label": "切换为 Strata（零内存 PLE）" if preferred_offload_engine == "strata" else "切换为 llama.cpp",
                    "engine": preferred_offload_engine,
                }
            warnings.append(warn_item)
        if (not full_vram) and effective_spec == "dflash2":
            fallback_spec = (
                "mtp"
                if (
                    profile["has_native_mtp"]
                    and effective_moe_residency >= COLABONE_SEPPIA_MIN_OFFLOAD_RESIDENCY
                )
                else "off"
            )
            warnings.append(
                {
                    "code": "seppia_dflash2_offload_thrash",
                    "severity": "warning",
                    "message": (
                        f"当前专家未全显存常驻（约 {moe_residency_pct}%），开启 DFlash2 并行验证 8 个 token 会放大跨 PCIe 缓存缺失约 6 倍，拖慢出字速度。"
                    ),
                    "action": {
                        "label": "改为原生 MTP" if fallback_spec == "mtp" else "关闭投机解码",
                        "speculative_mode": fallback_spec,
                    },
                }
            )
        kv_exceeds_vram_headroom = (not full_vram) or (
            primary_mib + kv_mib + drafter_vram_mib + 768.0 > usable_vram_mib
        )
        if kv_exceeds_vram_headroom and effective_kv != "seal2" and kv_mib >= 2048:
            ctx_lbl = _format_ctx_label(ctx)
            # Large-context-first smooth SealKV step-down: bf16/q8_0 -> seal4 -> seal3 -> seal2.
            free_for_kv = max(0.0, usable_vram_mib - primary_mib - drafter_vram_mib - 768.0)
            if effective_kv in ("bf16", "q8_0"):
                if _estimate_kv_mib(profile, ctx, "seal4") <= free_for_kv:
                    next_kv = "seal4"
                elif _estimate_kv_mib(profile, ctx, "seal3") <= free_for_kv or ctx <= 524288:
                    next_kv = "seal3"
                else:
                    next_kv = "seal2"
            elif effective_kv == "seal4":
                next_kv = (
                    "seal3"
                    if (_estimate_kv_mib(profile, ctx, "seal3") <= free_for_kv or ctx <= 524288)
                    else "seal2"
                )
            else:
                next_kv = "seal2"
            next_kv_labels = {
                "seal4": "切换为 SealKV 4-bit",
                "seal3": "切换为 SealKV 3-bit",
                "seal2": "切换为 SealKV 2-bit",
            }
            kv_warn: dict[str, Any] = {
                "code": "seppia_kv_starves_moe_cache",
                "severity": "warning",
                "message": (
                    f"在显存紧张状态下配置 {ctx_lbl} 上下文与 KV {effective_kv.upper()}（峰值约 {kv_mib / 1024:.1f} GB），"
                    "对话变长后会自动挤占 MoE 热专家显存槽位导致越聊越慢。"
                ),
                "action": {
                    "label": next_kv_labels[next_kv],
                    "kv_cache_mode": next_kv,
                },
            }
            if max_zero_eviction_ctx >= 16384 and max_zero_eviction_ctx < ctx:
                kv_warn["secondary_action"] = {
                    "label": f"缩至 {_format_ctx_label(max_zero_eviction_ctx)}（零驱逐 + 自动压缩）",
                    "context_length": max_zero_eviction_ctx,
                }
            warnings.append(kv_warn)

    if (
        effective_engine_available
        and effective_engine == "llama_cpp"
        and profile["is_moe"]
        and (not full_vram)
        and effective_spec == "mtp"
        and effective_moe_residency < COLABONE_LLAMA_MTP_MIN_OFFLOAD_RESIDENCY
    ):
        warn_llama_mtp: dict[str, Any] = {
            "code": "llama_mtp_offload_thrash",
            "severity": "warning",
            "message": (
                f"当前 llama.cpp 仅约 {moe_residency_pct}% MoE 专家在显存，开启 MTP 并行验证会放大跨总线/CPU 专家读取约 3-4 倍，建议关闭投机或改用 Strata。"
            ),
            "action": {
                "label": "关闭投机解码",
                "speculative_mode": "off",
            },
        }
        if strata_ok:
            warn_llama_mtp["secondary_action"] = {
                "label": "切换为 Strata",
                "engine": "strata",
            }
        warnings.append(warn_llama_mtp)

    if not kv_per_slot_dedicated:
        spare_for_concurrency_mib = (
            max(0.0, usable_vram_mib - estimated_vram_mib) if usable_vram_mib > 0 else 0.0
        )
        if effective_engine == "sglang":
            if vram_total_mib >= 75000:
                recommended_parallel_slots = (
                    32
                    if spare_for_concurrency_mib >= 30000
                    else (16 if spare_for_concurrency_mib >= 14000 else 8)
                )
            elif vram_total_mib >= 36000:
                recommended_parallel_slots = 16 if spare_for_concurrency_mib >= 12000 else 8
            elif vram_total_mib >= 20000:
                recommended_parallel_slots = 8 if spare_for_concurrency_mib >= 4000 else 4
            else:
                recommended_parallel_slots = 4
        elif effective_engine == "seppia":
            if full_vram:
                if vram_total_mib >= 75000:
                    recommended_parallel_slots = 16 if spare_for_concurrency_mib >= 24000 else 8
                elif vram_total_mib >= 36000:
                    recommended_parallel_slots = 8 if spare_for_concurrency_mib >= 10000 else 4
                else:
                    recommended_parallel_slots = 4
            else:
                if vram_total_mib >= 75000:
                    recommended_parallel_slots = 4
                elif vram_total_mib >= 20000:
                    recommended_parallel_slots = 2
                else:
                    recommended_parallel_slots = 1
        elif effective_engine == "strata":
            recommended_parallel_slots = 1
        else:  # llama_cpp (--kv-unified + continuous batching)
            if full_vram:
                if vram_total_mib >= 75000:
                    recommended_parallel_slots = (
                        16
                        if spare_for_concurrency_mib >= 28000
                        else (8 if spare_for_concurrency_mib >= 12000 else 4)
                    )
                elif vram_total_mib >= 36000:
                    recommended_parallel_slots = 8 if spare_for_concurrency_mib >= 12000 else 4
                elif vram_total_mib >= 20000:
                    recommended_parallel_slots = 4 if spare_for_concurrency_mib >= 4000 else 2
                else:
                    recommended_parallel_slots = 2
            else:
                if vram_total_mib >= 75000:
                    recommended_parallel_slots = 4
                elif vram_total_mib >= 36000:
                    recommended_parallel_slots = 3
                elif vram_total_mib >= 20000:
                    recommended_parallel_slots = 2
                else:
                    recommended_parallel_slots = 1
        effective_parallel_slots = (
            max(1, min(engine_max_parallel_slots, req_parallel))
            if req_parallel > 0
            else recommended_parallel_slots
        )

    if (
        effective_engine_available
        and effective_engine == "llama_cpp"
        and kv_per_slot_dedicated
        and effective_parallel_slots > 1
        and vram_free_mib > 0
        and primary_mib > 0
    ):
        kv_vram_heavy = (
            ((not full_vram) or estimated_vram_mib > usable_vram_mib)
            and kv_mib >= usable_vram_mib * 0.28
        )
        ram_overflow_from_kv = (not full_vram) and (not llama_host_ram_fits) and kv_mib >= 4096
        if kv_vram_heavy or ram_overflow_from_kv:
            ctx_lbl = _format_ctx_label(ctx)
            q4_unit_kv = _estimate_kv_mib(profile, ctx, "q4_0")
            q4_cur_slots_kv = q4_unit_kv * kv_stream_multiplier
            q4_fixes_cur_slots = (
                effective_kv != "q4_0"
                and q4_cur_slots_kv < usable_vram_mib * 0.28
                and (
                    eff_host_ram_mib <= 0
                    or max(0.0, primary_mib + q4_cur_slots_kv + runtime_overhead_mib - vram_free_mib)
                    + ple_mib
                    + 6144.0
                    <= eff_host_ram_mib
                )
            )
            unit_for_safe = q4_unit_kv if req_kv in ("auto", "q4_0") else per_stream_kv_mib
            safe_slots = 1
            for cand_slots in (8, 6, 4, 2, 1):
                if cand_slots >= effective_parallel_slots:
                    continue
                cand_kv = unit_for_safe * cand_slots
                cand_spill = max(
                    0.0, primary_mib + cand_kv + runtime_overhead_mib - vram_free_mib
                )
                cand_ram_ok = (
                    eff_host_ram_mib <= 0
                    or cand_spill + ple_mib + 6144.0 <= eff_host_ram_mib
                )
                if cand_kv < usable_vram_mib * 0.28 and cand_ram_ok:
                    safe_slots = cand_slots
                    break
            warn_parallel: dict[str, Any] = {
                "code": "llama_parallel_kv_overflow",
                "severity": "warning",
                "message": (
                    f"DeepSeek-V4 / V4.1 在 llama.cpp 中每个并发槽位会分配独立 KV 缓存，当前 {effective_parallel_slots} 并发 × {ctx_lbl}（{effective_kv.upper()}）约占 {kv_mib / 1024:.1f} GB 显存，会挤出主干权重并触发宿主机磁盘频繁换页。"
                ),
            }
            if q4_fixes_cur_slots:
                warn_parallel["action"] = {
                    "label": "切换为 Q4_0 KV",
                    "kv_cache_mode": "q4_0",
                }
                if safe_slots < effective_parallel_slots:
                    warn_parallel["secondary_action"] = {
                        "label": f"降至 {safe_slots} 并发",
                        "parallel_slots": safe_slots,
                    }
            else:
                warn_parallel["action"] = {
                    "label": f"调整为 {safe_slots} 并发（推荐）",
                    "parallel_slots": safe_slots,
                }
                if effective_kv != "q4_0" and q4_unit_kv < per_stream_kv_mib:
                    warn_parallel["secondary_action"] = {
                        "label": "切换为 Q4_0 KV",
                        "kv_cache_mode": "q4_0",
                    }
                elif ctx > 262144:
                    next_ctx = 524288 if ctx > 524288 else 262144
                    warn_parallel["secondary_action"] = {
                        "label": f"缩至 {_format_ctx_label(next_ctx)} 上下文",
                        "context_length": next_ctx,
                    }
            warnings.append(warn_parallel)

    # Per-device peak-performance tuning parameters.
    is_hopper_gpu = cap_tuple == (9, 0) or "H100" in gpu_name.upper() or "H200" in gpu_name.upper()
    is_blackwell_gpu = cap_tuple >= (10, 0) or "PRO 6000" in gpu_name.upper() or bool(re.search(r"\bG4\b", gpu_name.upper()))
    is_l4_gpu = bool(re.search(r"\bL4\b", gpu_name.upper())) and "L40" not in gpu_name.upper()
    is_t4_gpu = cap_tuple == (7, 5) or bool(re.search(r"\bT4\b", gpu_name.upper()))

    if effective_engine == "sglang":
        attention_backend = "fa3" if is_hopper_gpu else "flashinfer"
    elif effective_engine == "seppia":
        attention_backend = "sealkv_tc"
    elif effective_engine == "strata":
        attention_backend = "strata_cuda"
    else:
        attention_backend = "flash_attn"

    if vram_total_mib >= 75000:
        sg_mem_frac = 0.90 if (is_hopper_gpu or is_blackwell_gpu) else 0.88
        sg_chunked = 16384 if (is_hopper_gpu or is_blackwell_gpu) else 8192
    elif vram_total_mib >= 36000:
        sg_mem_frac = 0.82 if effective_spec == "dflash2" else 0.86
        sg_chunked = 8192
    else:
        sg_mem_frac = 0.81 if effective_spec == "dflash2" else 0.85
        sg_chunked = 4096

    # For full-VRAM llama.cpp with generous spare VRAM, expand the unified KV pool
    # (up to 4x per-request ctx, capped by safe VRAM margin & 1M tokens) so multiple
    # concurrent full-context requests share the pool without premature KV exhaustion.
    # For hybrid offload or non-unified dsv4 streams, keep kv_pool_tokens == ctx.
    kv_pool_tokens = ctx
    if (
        effective_engine == "llama_cpp"
        and full_vram
        and (not kv_per_slot_dedicated)
        and effective_parallel_slots > 1
        and usable_vram_mib > 0
        and active_weight_mib > 0
    ):
        kv_budget_mib = (
            usable_vram_mib - active_weight_mib - drafter_vram_mib - runtime_overhead_mib - 4096.0
        )
        max_pool_cap = min(1048576, ctx * min(effective_parallel_slots, 4))
        if kv_budget_mib > kv_mib and max_pool_cap > ctx:
            best_pool = ctx
            for mult in (2, 3, 4):
                cand = min(1048576, ctx * mult)
                if cand > max_pool_cap:
                    break
                if _estimate_kv_mib(profile, cand, effective_kv) <= kv_budget_mib:
                    best_pool = cand
                else:
                    break
            kv_pool_tokens = best_pool

    if full_vram and vram_total_mib >= 75000 and headroom_mib >= 8192:
        llama_batch_size, llama_ubatch_size = 4096, 2048
    elif full_vram and vram_total_mib >= 20000 and headroom_mib >= 4096:
        llama_batch_size, llama_ubatch_size = 2048, 1024
    elif (not full_vram) and profile["is_moe"] and vram_total_mib >= 75000 and ctx >= 8192:
        llama_batch_size, llama_ubatch_size = 2048, 1024
    else:
        llama_batch_size, llama_ubatch_size = 0, 0

    # Reduce prefill burst stalls across active decode streams when running >= 4 parallel slots
    # on full-VRAM models (where weights live in HBM/GDDR). Keep ubatch=1024 on hybrid CPU-offloaded
    # MoE models so prefill does not double full CPU-RAM expert scans and cut prefill speed in half.
    if (
        effective_engine == "llama_cpp"
        and full_vram
        and effective_parallel_slots >= 4
        and llama_ubatch_size > 512
    ):
        llama_ubatch_size = 512

    if full_vram and vram_total_mib >= 75000:
        llama_mtp_draft_n = 4
    elif full_vram:
        llama_mtp_draft_n = 3
    elif effective_moe_residency >= COLABONE_LLAMA_MTP_MIN_OFFLOAD_RESIDENCY:
        llama_mtp_draft_n = 2
    else:
        llama_mtp_draft_n = 1

    seppia_embed_host = not (
        full_vram
        and vram_free_mib > 0
        and (usable_vram_mib - primary_mib - drafter_vram_mib - kv_mib >= 2048.0)
    )
    strata_ple_io = "direct" if strata_needs_direct_ple else "auto"

    peak_tip = ""
    if not effective_engine_available:
        peak_tip = ""
    elif fmt == "gguf" and effective_engine == "llama_cpp" and vram_total_mib >= 75000 and cap_tuple >= (8, 0):
        peak_tip = (
            "当前高端显卡支持 SGLang 原生 FP8/BF16 与 FA3/FlashInfer，若选用 Safetensors (FP8/NVFP4) 可进一步释放 350-900+ tok/s 极限吞吐与高并发"
            if (is_hopper_gpu or is_blackwell_gpu)
            else "当前 A100 80G 支持 SGLang + FlashInfer + 连续批处理，搭配 Safetensors 权重可大幅提升高并发与长会话吞吐"
        )
    elif is_l4_gpu and profile["arch_family"] == "qwen4-35b-a3b" and not full_vram:
        if effective_engine == "strata":
            peak_tip = (
                f"当前 L4 24G 运行 {quant_label or '高精度'} 已启用 Strata 零内存 PLE 直读保留完整精度；"
                "若追求 L4 全显存近无损满血速度（180-280 tok/s + DFlash2），推荐改选 EXL3-24GB（困惑度仅 +0.07%）或 UD-Q4_K_XL / UD-IQ4_XS"
            )
        elif effective_engine == "llama_cpp" and not seppia_fast_kernel:
            peak_tip = (
                f"当前 L4 24G 运行 {quant_label or '高精度'} 已选用 llama.cpp 保留无损精度并关闭重度卸载 MTP 抖动；"
                "若希望在 L4 上兼顾近无损画质与极速，推荐改选 EXL3-24GB / UD-IQ4_XS（全显存 + DFlash2）或 UD-Q4_K_XL / UD-Q5_K_M（Seppia 快核高常驻）"
            )
        elif effective_engine == "seppia":
            peak_tip = (
                "当前 L4 24G 已启用 Seppia 快核热专家池与原生 MTP；"
                "若追求 180-280 tok/s 全显存常驻与 DFlash2 极速，可选用 EXL3-24GB（近 BF16 无损）或 UD-IQ4_XS"
            )
    elif is_t4_gpu:
        if effective_engine == "strata":
            peak_tip = "T4 (sm_75 · 16G 显存 / 13G 内存) 已启用 Strata --ple-io direct 零内存 PLE 直读，避免 13G 宿主机内存被 PLE 词表打穿"
        else:
            peak_tip = "T4 (sm_75 · 16G 显存 / 13G 内存) 已启用轻量化 FlashAttn + Q8_0 KV 与内存保护，兼顾稳定与吞吐"

    fallback_engines: list[ColabOneConcreteEngine] = []
    if not effective_engine_available:
        fallback_engines = []
    elif effective_engine == "seppia":
        if strata_ok:
            fallback_engines.append("strata")
        if llama_ok:
            fallback_engines.append("llama_cpp")
    elif effective_engine == "strata":
        if seppia_ok and seppia_auto_suitable:
            fallback_engines.append("seppia")
        if llama_ok:
            fallback_engines.append("llama_cpp")
    elif effective_engine == "sglang" and seppia_ok:
        fallback_engines.append("seppia")

    engine_labels = {
        "seppia": "Seppia",
        "strata": "Strata",
        "sglang": "SGLang",
        "llama_cpp": "llama.cpp",
    }
    candidates = [
        {
            "id": eid,
            "name": engine_labels[eid],
            "available": engine_ok_map[eid],
            "recommended": eid == recommended_engine,
            "reason": engine_reason_map[eid],
        }
        for eid in COLABONE_CONCRETE_ENGINES
    ]

    return {
        "policy": "precision_first",
        "recommended_engine": recommended_engine,
        "effective_engine": effective_engine,
        "engine_label": engine_labels[effective_engine],
        "requested_engine": req_engine,
        "override_rejected_reason": override_rejected_reason,
        "speculative_mode": effective_spec,
        "drafter_id": drafter_id,
        "kv_cache_mode": effective_kv,
        "moe_cache_mib": moe_cache_mib,
        "full_vram": full_vram,
        "parallel_slots": effective_parallel_slots,
        "recommended_parallel_slots": recommended_parallel_slots,
        "requested_parallel_slots": req_parallel,
        "engine_max_parallel_slots": engine_max_parallel_slots,
        "kv_pool_tokens": kv_pool_tokens,
        "recommended_context_length": recommended_ctx,
        "speed_tier": speed_tier,
        "estimated_tps": estimated_tps,
        "reason": engine_reason_map[effective_engine],
        "precision_note": precision_note,
        "peak_tip": peak_tip,
        "tuning": {
            "attention_backend": attention_backend,
            "sglang_mem_fraction": sg_mem_frac,
            "sglang_chunked_prefill": sg_chunked,
            "sglang_max_running_requests": effective_parallel_slots if effective_engine == "sglang" else 0,
            "llama_batch_size": llama_batch_size,
            "llama_ubatch_size": llama_ubatch_size,
            "llama_parallel_slots": effective_parallel_slots if effective_engine == "llama_cpp" else 0,
            "llama_kv_pool_tokens": kv_pool_tokens if effective_engine == "llama_cpp" else 0,
            "llama_kv_per_slot_dedicated": kv_per_slot_dedicated,
            "llama_mtp_draft_n": llama_mtp_draft_n,
            "seppia_embed_host": seppia_embed_host,
            "seppia_max_batch": effective_parallel_slots if effective_engine == "seppia" else 0,
            "strata_ple_io": strata_ple_io,
        },
        "memory": {
            "active_weight_mib": active_weight_mib,
            "host_ple_mib": host_ple_mib,
            "kv_cache_mib": kv_mib,
            "kv_delta_from_8k_mib": kv_delta_from_8k_mib,
            "drafter_mib": drafter_vram_mib,
            "runtime_overhead_mib": runtime_overhead_mib,
            "estimated_vram_mib": estimated_vram_mib,
            "elastic_kv": effective_engine == "seppia",
            "supports_ultra_long_ctx": supports_ultra_long_ctx,
            "seppia_fast_kernel": seppia_fast_kernel,
            "moe_residency_pct": moe_residency_pct,
            "pinned_moe_mib": pinned_moe_mib,
            "ple_fits_in_ram": ple_fits_in_ram,
            "max_zero_eviction_ctx": max_zero_eviction_ctx,
        },
        "warnings": warnings,
        "fallback_engines": fallback_engines,
        "gpu": {
            "name": gpu_name,
            "compute_cap": compute_cap,
            "sm_label": format_colabone_sm_label(compute_cap),
            "vram_total_mib": vram_total_mib,
            "vram_free_mib": vram_free_mib,
            "host_ram_avail_mib": max(0, int(host_ram_avail_mib or 0)),
            "disk_free_mib": max(0, int(disk_free_mib or 0)),
        },
        "model_profile": {
            "format": fmt,
            "arch_family": profile["arch_family"],
            "is_moe": profile["is_moe"],
            "is_ple_hybrid": profile["is_ple_hybrid"],
            "is_exl3": is_exl3,
            "has_native_mtp": profile["has_native_mtp"],
            "quantization": profile["quantization"],
            "table_kind": profile["table_kind"],
            "primary_mib": round(primary_mib, 1),
            "ple_mib": round(ple_mib, 1),
            "total_mib": round(total_mib, 1),
        },
        "candidates": candidates,
    }
