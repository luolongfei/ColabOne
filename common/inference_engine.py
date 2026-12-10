"""Hardware-aware, precision-first multi-engine inference advisor for ColabOne."""

from __future__ import annotations

import re
from typing import Any, Literal, Mapping

ColabOneEngineChoice = Literal["auto", "seppia", "sglang", "llama_cpp"]
ColabOneConcreteEngine = Literal["seppia", "sglang", "llama_cpp"]
ColabOneSpeculativeChoice = Literal["auto", "dflash2", "mtp", "off"]
ColabOneKvCacheChoice = Literal["auto", "bf16", "q8_0", "seal4", "seal2", "q4_0"]
ColabOneModelFormat = Literal["gguf", "safetensors"]

COLABONE_ENGINE_CHOICES = ("auto", "seppia", "sglang", "llama_cpp")
COLABONE_CONCRETE_ENGINES = ("seppia", "sglang", "llama_cpp")
COLABONE_SPECULATIVE_CHOICES = ("auto", "dflash2", "mtp", "off")
COLABONE_KV_CACHE_CHOICES = ("auto", "bf16", "q8_0", "seal4", "seal2", "q4_0")
COLABONE_MODEL_FORMATS = ("gguf", "safetensors")

COLABONE_SEPPIA_COMPUTE_CAPS = frozenset({"8.6", "8.9", "12.0"})
COLABONE_SEPPIA_MODEL_FAMILIES = frozenset({"qwen4-35b-a3b", "inkling-2-mini"})
COLABONE_ULTRA_LONG_CTX_FAMILIES = frozenset(
    {"qwen4-35b-a3b", "qwen4", "inkling-2-mini", "qwen3.8", "gemma-4", "deepseek-v4"}
)
COLABONE_DFLASH2_DRAFTER_BY_FAMILY = {
    "qwen4-35b-a3b": "qwen4-35b-a3b-dflash2",
}

_MOE_TOKEN_RE = re.compile(r"(?:^|[^a-z0-9])(moe|a\d+(?:\.\d+)?b)(?:[^a-z0-9]|$)", re.I)
_QWEN4_35B_RE = re.compile(r"qwen[-_.]?4[-_.\s]*35b[-_.\s]*a3b", re.I)
_INKLING_2_MINI_RE = re.compile(r"(?:inkling|caveling)[-_.\s]*2[-_.\s]*mini", re.I)
_COMPUTE_CAP_NUM_RE = re.compile(r"(\d+)\.(\d+)")
_SM_RE = re.compile(r"sm_(\d{1,2})(\d)(?!\d)", re.I)
_SPLIT_GGUF_RE = re.compile(r"^(.+)[-_](\d{5})-of-(\d{5})\.gguf$", re.I)
_SEPPIA_FAST_GGUF_RE = re.compile(
    r"(?:^|[^A-Z0-9])(?:UD-)?(?:IQ4_XS|Q[456]_K(?:_[A-Z0-9]+)?|NVFP4|MXFP8)(?:$|[^A-Z0-9])",
    re.I,
)
COLABONE_SEPPIA_MIN_OFFLOAD_RESIDENCY = 0.65


def is_colabone_seppia_fast_quant(fmt: str, quantization: str) -> bool:
    """Return True when Seppia v0.6.4 has a fast specialized MoE CUDA kernel (not generic fallback)."""
    if str(fmt or "").strip().lower() == "safetensors":
        return True
    return bool(_SEPPIA_FAST_GGUF_RE.search(str(quantization or "").strip().upper()))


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


def infer_colabone_model_profile(model: Any) -> dict[str, Any]:
    """Extract normalized architecture, format, precision, and shard layout from a ModelSpec or dict."""
    mid = str(_attr_or_key(model, "id", "") or "")
    name = str(_attr_or_key(model, "name", "") or "")
    desc = str(_attr_or_key(model, "description", "") or "")
    explicit_fmt = str(_attr_or_key(model, "format", "") or "").strip().lower()
    cpu_moe_layers = int(_attr_or_key(model, "cpu_moe_layers", 0) or 0)
    raw_files = list(_attr_or_key(model, "files", None) or [])

    file_paths: list[str] = []
    repos: list[str] = []
    total_bytes = 0
    weight_sizes: list[tuple[str, int]] = []
    has_safetensors = False
    has_gguf = False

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
                weight_sizes.append((fp, sz))

    if total_bytes <= 0:
        total_bytes = int(_attr_or_key(model, "size", 0) or 0)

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

    is_moe = (
        cpu_moe_layers > 0
        or arch_family in ("qwen4-35b-a3b", "qwen4", "qwen3.8", "glm-5", "deepseek-v4", "deepseek-v3", "inkling-2-mini")
        or bool(_MOE_TOKEN_RE.search(arch_low))
        or any(tok in arch_low for tok in ("mixtral", "qwen3-next", "qwen3_next", "kimi-k2", "kimi_k2"))
    )
    is_mla = any(tok in arch_low for tok in ("deepseek", "glm-5", "glm5", "kimi", "mla"))
    is_ple_hybrid = arch_family in ("qwen4-35b-a3b", "qwen4", "qwen3.8", "deepseek-v4", "gemma-4") or any(
        tok in arch_low for tok in ("flash-next", "flash_next", "engram", "ple")
    )
    has_native_mtp = arch_family in ("qwen4-35b-a3b", "qwen4", "deepseek-v3", "deepseek-v4", "glm-5")
    dflash2_drafter_id = COLABONE_DFLASH2_DRAFTER_BY_FAMILY.get(arch_family, "")

    # Qwen4 2-shard GGUF layout stores backbone + MTP in shard 1 and 20.5B PLE n-gram table in shard 2.
    primary_bytes = total_bytes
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
    elif arch_family in ("qwen4-35b-a3b", "qwen4") and total_bytes > 0:
        # 2-shard Qwen4 GGUF summary (size-only) / multi-shard / Safetensors: ~35% is host-offloadable 20.5B PLE table.
        ple_bytes = int(round(total_bytes * 0.35))
        primary_bytes = max(1, total_bytes - ple_bytes)

    from common.hub import extract_quantization

    quant_hint = ""
    for candidate in (*file_paths, desc, name, *repos):
        q = extract_quantization(candidate)
        if q and q != "GGUF":
            quant_hint = q
            break
    if not quant_hint:
        if "nvfp4" in arch_low:
            quant_hint = "NVFP4"
        elif "fp8" in arch_low:
            quant_hint = "FP8"
        elif "bf16" in arch_low:
            quant_hint = "BF16"
        elif "awq" in arch_low:
            quant_hint = "AWQ"
        elif "gptq" in arch_low:
            quant_hint = "GPTQ"
        else:
            quant_hint = "SAFETENSORS" if fmt == "safetensors" else "GGUF"

    return {
        "format": fmt,
        "arch_family": arch_family,
        "is_moe": is_moe,
        "is_mla": is_mla,
        "is_ple_hybrid": is_ple_hybrid,
        "has_native_mtp": has_native_mtp,
        "dflash2_drafter_id": dflash2_drafter_id,
        "seppia_supported_model": arch_family in COLABONE_SEPPIA_MODEL_FAMILIES,
        "total_bytes": total_bytes,
        "primary_bytes": primary_bytes,
        "ple_bytes": ple_bytes,
        "quantization": quant_hint,
        "cpu_moe_layers": cpu_moe_layers,
    }


def _estimate_kv_mib(profile: dict[str, Any], ctx_tokens: int, kv_mode: str) -> int:
    """First-principles VRAM footprint (MiB) of KV cache + constant linear-attention state.

    Physical equations:
    - Qwen4-35B-A3B (40 layers = 30 Gated DeltaNet + 10 QSA, 2 KV heads x 256 head_dim + block-4 indexer):
      ~20.6 KiB/token in BF16 (~165 MiB / 8K) + ~32 MiB O(1) linear-attention state.
      SealKV 4-bit (~4.41 bit/val) -> ~1.5 GiB @ 256K, ~2.9 GiB @ 512K.
      SealKV 2-bit (~2.41 bit/val) -> ~1.7 GiB @ 512K, ~3.3 GiB @ 1M.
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
    elif arch in ("qwen3.8", "deepseek-v4", "deepseek-v3", "glm-5"):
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
        "q4_0": 0.29,
        "seal2": 0.16,
    }.get(kv_mode, 0.53)
    return max(32, int(round(const_state_mib + (ctx / 8192.0) * bf16_per_8k * scale)))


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
) -> int:
    """Compute a dynamic GPU LRU MoE expert cache budget (MiB) scaled to device VRAM."""
    if vram_free_mib <= 0 or primary_mib <= 0:
        return 0
    # Full residency does not need a host-to-GPU MoE LRU cache.
    if primary_mib * 1.06 + kv_mib + 1280 <= vram_free_mib:
        return 0

    def _round_gib(mib: float) -> int:
        return max(1024, int(round(mib / 1024.0)) * 1024)

    if vram_total_mib >= 90000:
        return min(24576, max(12288, _round_gib(vram_free_mib * 0.28)))
    if vram_total_mib >= 75000:
        return min(20480, max(12288, _round_gib(vram_free_mib * 0.25)))
    if vram_total_mib >= 36000:
        return min(8192, max(6144, _round_gib(vram_free_mib * 0.22)))
    if vram_total_mib >= 20000:
        return min(4096, max(3072, _round_gib(vram_free_mib * 0.18)))
    if vram_total_mib >= 12000:
        return 1536
    return 0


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
            # Fast k-quant light/moderate MoE offload (e.g. Q5_K_M / Q6_K) with PLE in RAM.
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
            return ("ultra" if spec_mode == "mtp" else "fast", "180-320 tok/s" if spec_mode == "mtp" else "110-190 tok/s")
        if is_a100:
            return ("fast", "110-190 tok/s" if spec_mode == "mtp" else "75-130 tok/s")
        if is_l4:
            return ("fast" if spec_mode == "mtp" else "balanced", "105-165 tok/s" if spec_mode == "mtp" else "75-115 tok/s")
        if is_t4:
            return ("balanced", "40-75 tok/s")
        return ("fast", "80-150 tok/s")

    # Hybrid / CPU-offloaded llama_cpp (now accelerated by --moe-cache-mib + MTP)
    if is_moe:
        if is_blackwell or is_hopper or is_a100:
            return ("balanced", "55-110 tok/s" if spec_mode == "mtp" else "40-80 tok/s")
        if is_l4:
            return ("balanced", "45-85 tok/s" if spec_mode == "mtp" else "35-60 tok/s")
    return ("hybrid", "15-40 tok/s")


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
) -> dict[str, Any]:
    """Compute precision-first hardware-aware inference architecture recommendation."""
    gpu_map = dict(gpu or {})
    gpu_name = str(gpu_map.get("name") or "")
    vram_total_mib = max(0, int(gpu_map.get("total_mib") or 0))
    vram_used_mib = max(0, int(gpu_map.get("used_mib") or 0))
    vram_free_mib = max(0, vram_total_mib - vram_used_mib) if vram_total_mib > 0 else 0
    compute_cap = normalize_colabone_compute_cap(gpu_map.get("compute_cap"), gpu_name)
    cap_tuple = compute_cap_tuple(compute_cap)

    profile = infer_colabone_model_profile(model)
    fmt: ColabOneModelFormat = profile["format"]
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

    # First-principles 3-tier storage + operator fast-path evaluation for Seppia.
    quant_label = str(profile.get("quantization") or "")
    seppia_fast_kernel = is_colabone_seppia_fast_quant(fmt, quant_label)
    eff_host_ram_mib = (
        max(0, int(host_ram_avail_mib or 0))
        if int(host_ram_avail_mib or 0) > 0
        else _infer_default_host_ram_avail_mib(vram_total_mib)
    )
    usable_vram_mib = max(0.0, vram_free_mib - 512.0) if vram_free_mib > 0 else 0.0
    seppia_init_kv_mode = (
        req_kv
        if req_kv in ("bf16", "q8_0", "seal4", "seal2")
        else (
            "seal2"
            if ctx > 262144
            else ("seal4" if primary_mib + 1536.0 > usable_vram_mib else "q8_0")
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
    seppia_embed_pinned_mib = 970 if profile["is_ple_hybrid"] else 0
    seppia_ple_fits_in_ram = (
        True
        if (ple_mib <= 0 or eff_host_ram_mib <= 0)
        else (
            eff_host_ram_mib - seppia_pinned_moe_base_mib - seppia_embed_pinned_mib
            >= ple_mib + 4096.0
        )
    )

    # Evaluate each engine's compatibility against hardware + model.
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
                        f"Seppia 对 {quant_label or '当前'} 量化缺少快核且显存溢出（约 {int(round(seppia_moe_residency_base * 100))}% 常驻），当前显卡更适合 llama.cpp 保留精度"
                    )
                elif not seppia_ple_fits_in_ram:
                    seppia_reason = "Seppia 锁定 MoE 专家后会挤占 PLE 词表内存触发磁盘缺页，当前显卡更适合 llama.cpp"
                else:
                    seppia_reason = (
                        f"显存仅能常驻约 {int(round(seppia_moe_residency_base * 100))}% MoE 专家，Seppia 跨 PCIe 搬运开销过大，建议换 llama.cpp 或 Q5_K_M / Q6_K"
                    )
            else:
                seppia_reason = (
                    f"0-VRAM Host PLE + Seppia 快核热专家显存池（约 {int(round(seppia_moe_residency_base * 100))}% 常驻）+ 原生 MTP，近无损且避免 PCIe 抖动"
                )
        elif not seppia_fast_kernel and fmt == "gguf":
            seppia_reason = "全显存常驻 + 0-VRAM Host PLE + SealKV（最高 1M 上下文）+ DFlash2 极速解码"
        else:
            seppia_reason = "全显存常驻 + 0-VRAM Host PLE + SealKV（最高 1M 上下文）+ DFlash2 极限解码"

    sglang_ok = False
    sglang_reason = ""
    if fmt != "safetensors":
        sglang_reason = "SGLang 需要 Safetensors (FP8 / NVFP4 / BF16 / AWQ) 权重格式，当前为 GGUF"
    elif compute_cap and cap_tuple < (8, 0):
        sglang_reason = f"SGLang 需要 Ampere (sm_80) 及以上显卡，当前为 {format_colabone_sm_label(compute_cap)}"
    elif vram_total_mib > 0 and primary_mib > 0 and primary_mib * 1.05 > vram_total_mib:
        # SGLang does not do dynamic CPU MoE expert spilling like Seppia/llama.cpp.
        sglang_reason = "模型主干体积超出当前显存，SGLang 无法自动热专家卸载（请换大显存卡或使用 Seppia/GGUF）"
    else:
        sglang_ok = True
        sglang_reason = "RadixAttention 自动前缀缓存 + Continuous Batching + DFlash2 块并行验证，高并发与长会话最强"

    llama_ok = fmt == "gguf"
    if not llama_ok:
        llama_reason = "llama.cpp 仅装载 GGUF 格式权重，当前为 Safetensors"
    else:
        if profile["is_moe"] and vram_free_mib > 0 and primary_mib * 1.06 + 1536 > vram_free_mib:
            llama_reason = "全显卡通用 + 原生全格式 CUDA 核 + 原生 MTP 投机解码 + --moe-cache-mib 热专家显存 LRU 缓存"
        elif profile["has_native_mtp"]:
            llama_reason = "全显卡通用 + 原生 MTP 投机解码 + 高精度 KV 缓存"
        else:
            llama_reason = "全显卡与全社区 GGUF 通用主力引擎（FlashAttn + 智能显存装配）"

    # First-principles hardware-aware automatic engine selection.
    if fmt == "safetensors":
        if sglang_ok and (vram_total_mib >= 36000 or not seppia_ok):
            recommended_engine: ColabOneConcreteEngine = "sglang"
        elif seppia_ok:
            recommended_engine = "seppia"
        elif sglang_ok:
            recommended_engine = "sglang"
        else:
            recommended_engine = "sglang"
    else:
        if seppia_auto_suitable:
            recommended_engine = "seppia"
        else:
            recommended_engine = "llama_cpp"

    engine_ok_map: dict[ColabOneConcreteEngine, bool] = {
        "seppia": seppia_ok,
        "sglang": sglang_ok,
        "llama_cpp": llama_ok,
    }
    engine_reason_map: dict[ColabOneConcreteEngine, str] = {
        "seppia": seppia_reason,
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

    # Speculative decoding resolution:
    # Full VRAM resident -> uniformly enable DFlash2 when available;
    # When experts spill off VRAM -> auto degrades to native MTP (light/moderate spill) or off (heavy spill).
    drafter_id = ""
    if req_spec == "off":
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
            # auto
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
    elif effective_engine == "sglang":
        if req_spec in ("auto", "dflash2") and profile["dflash2_drafter_id"]:
            effective_spec = "dflash2"
            drafter_id = profile["dflash2_drafter_id"]
        elif req_spec in ("auto", "mtp") and profile["has_native_mtp"]:
            effective_spec = "mtp"
        else:
            effective_spec = "off"
    else:
        # llama.cpp: Qwen4 DFlash2 GGUF hc_mixed is not executed by upstream llama.cpp yet -> use native MTP!
        if profile["has_native_mtp"] and req_spec in ("auto", "mtp", "dflash2"):
            effective_spec = "mtp"
        else:
            effective_spec = "off"

    # Precision-first KV cache resolution.
    runtime_overhead_mib = _estimate_runtime_overhead_mib(primary_mib)
    drafter_vram_mib = 760 if effective_spec == "dflash2" else 0
    headroom_mib = max(0.0, vram_free_mib - primary_mib - drafter_vram_mib - runtime_overhead_mib)

    def _resolve_kv_for_ctx(target_ctx: int) -> str:
        if req_kv != "auto":
            chosen = req_kv
            if effective_engine == "llama_cpp" and chosen in ("seal4", "seal2"):
                chosen = "q8_0" if chosen == "seal4" else "q4_0"
            elif effective_engine == "sglang" and chosen in ("seal4", "seal2", "q4_0"):
                chosen = "q8_0"
            return chosen
        if effective_engine == "seppia":
            bf16_need = _estimate_kv_mib(profile, target_ctx, "bf16")
            q8_need = _estimate_kv_mib(profile, target_ctx, "q8_0")
            if headroom_mib >= bf16_need and target_ctx <= 65536:
                return "bf16"
            if headroom_mib >= q8_need and target_ctx <= 262144:
                return "q8_0"
            if target_ctx <= 262144:
                return "seal4"
            return "seal2"
        if effective_engine == "sglang":
            bf16_need = _estimate_kv_mib(profile, target_ctx, "bf16")
            return "bf16" if (headroom_mib >= bf16_need or cap_tuple < (8, 9)) else "q8_0"
        # llama_cpp: keep Q8_0 by default; auto-compact to Q4_0 on ultra-long non-MLA contexts when VRAM is tight.
        q8_need = _estimate_kv_mib(profile, target_ctx, "q8_0")
        if (not profile.get("is_mla")) and (
            target_ctx >= 262144
            or (vram_free_mib > 0 and headroom_mib < q8_need and target_ctx >= 131072)
        ):
            return "q4_0"
        return "q8_0"

    effective_kv = _resolve_kv_for_ctx(ctx)
    kv_mib = _estimate_kv_mib(profile, ctx, effective_kv)
    base_kv_8k_mib = _estimate_kv_mib(profile, 8192, _resolve_kv_for_ctx(8192))
    kv_delta_from_8k_mib = max(0, kv_mib - base_kv_8k_mib) if ctx > 8192 else 0
    active_weight_mib = int(round(primary_mib))
    host_ple_mib = int(round(ple_mib))
    estimated_vram_mib = (
        active_weight_mib + kv_mib + drafter_vram_mib + runtime_overhead_mib
        if active_weight_mib > 0
        else 0
    )
    supports_ultra_long_ctx = (
        effective_engine in ("seppia", "sglang")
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
        seppia_moe_residency_eff = min(1.0, vram_for_moe_eff / moe_total_mib)
    else:
        seppia_moe_residency_eff = 1.0 if full_vram else seppia_moe_residency_base
    moe_residency_pct = int(round(max(0.0, min(1.0, seppia_moe_residency_eff)) * 100))
    pinned_moe_mib = (
        0
        if (effective_engine != "seppia" or full_vram)
        else int(round(moe_total_mib))
    )
    ple_fits_in_ram = (
        True
        if (effective_engine != "seppia" or ple_mib <= 0 or eff_host_ram_mib <= 0)
        else (eff_host_ram_mib - pinned_moe_mib - seppia_embed_pinned_mib >= ple_mib + 4096.0)
    )
    moe_cache_mib = 0
    if effective_engine == "llama_cpp" and profile["is_moe"] and not full_vram:
        moe_cache_mib = _compute_llama_moe_cache_mib(vram_total_mib, vram_free_mib, primary_mib, kv_mib)

    # Recommended context length (avoid forcing Codex 24K prompts into 8K compaction!).
    if effective_engine == "seppia":
        recommended_ctx = 131072 if full_vram else 32768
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

    speed_tier, estimated_tps = _estimate_speed_band(
        effective_engine,
        effective_spec,
        compute_cap,
        vram_total_mib,
        full_vram,
        profile["is_moe"],
        gpu_name,
        seppia_fast_kernel=seppia_fast_kernel,
        seppia_moe_residency=seppia_moe_residency_eff,
        seppia_ple_fits_in_ram=ple_fits_in_ram,
    )

    if not full_vram and profile["is_moe"]:
        if effective_engine == "seppia":
            precision_note = (
                f"精度优先：保留原权重精度，Seppia 显存可常驻约 {moe_residency_pct}% MoE 专家并开启 0-VRAM PLE"
            )
        elif moe_cache_mib > 0:
            precision_note = f"精度优先：保留高精度权重，启用 {moe_cache_mib} MiB MoE 热专家显存 LRU 缓存"
        else:
            precision_note = "精度优先：GPU 显存与宿主机内存混合装配，保留原权重精度"
    else:
        precision_note = "精度优先：核心权重全显存常驻，配合高精度 KV 缓存"

    # Pre-load physics guardrail warnings (surfaced when manual overrides hit known bottlenecks).
    warnings: list[dict[str, Any]] = []
    if effective_engine == "seppia" and vram_free_mib > 0 and primary_mib > 0:
        if (not full_vram) and (not seppia_fast_kernel):
            warn_item: dict[str, Any] = {
                "code": "seppia_slow_quant_offload",
                "severity": "warning",
                "message": (
                    f"Seppia 对 {quant_label or '当前'} 量化缺少快速 CUDA 核且显存溢出（仅约 {moe_residency_pct}% 专家在显存），"
                    "首字与生成速度会显著下降；保留无损精度建议切用 llama.cpp，或改用 Q6_K / Q5_K_M / Q4_K_M。"
                ),
            }
            if llama_ok:
                warn_item["action"] = {
                    "label": "切换为 llama.cpp",
                    "engine": "llama_cpp",
                }
            warnings.append(warn_item)
        if (
            (not full_vram)
            and seppia_fast_kernel
            and seppia_moe_residency_eff < COLABONE_SEPPIA_MIN_OFFLOAD_RESIDENCY
        ):
            warn_item = {
                "code": "seppia_heavy_offload",
                "severity": "warning",
                "message": (
                    f"Seppia 当前显存仅能常驻约 {moe_residency_pct}% MoE 专家，跨 PCIe 换入开销高，首字与生成速度会显著下降；"
                    "建议切换为 llama.cpp 混合装配或改选更小量化。"
                ),
            }
            if llama_ok:
                warn_item["action"] = {
                    "label": "切换为 llama.cpp",
                    "engine": "llama_cpp",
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
            if llama_ok:
                warn_item["action"] = {
                    "label": "切换为 llama.cpp",
                    "engine": "llama_cpp",
                }
            warnings.append(warn_item)
        if (not full_vram) and effective_spec == "dflash2":
            fallback_spec = (
                "mtp"
                if (
                    profile["has_native_mtp"]
                    and seppia_moe_residency_eff >= COLABONE_SEPPIA_MIN_OFFLOAD_RESIDENCY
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
            ctx_lbl = "1M" if ctx >= 1048576 else f"{round(ctx / 1024)}K"
            warnings.append(
                {
                    "code": "seppia_kv_starves_moe_cache",
                    "severity": "warning",
                    "message": (
                        f"在显存紧张状态下配置 {ctx_lbl} 上下文与 KV {effective_kv.upper()}（峰值约 {kv_mib / 1024:.1f} GB），"
                        "对话变长后会自动挤占 MoE 热专家显存槽位导致越聊越慢。"
                    ),
                    "action": {
                        "label": "切换为 SealKV 2-bit",
                        "kv_cache_mode": "seal2",
                    },
                }
            )

    # Per-device peak-performance tuning parameters.
    is_hopper_gpu = cap_tuple == (9, 0) or "H100" in gpu_name.upper() or "H200" in gpu_name.upper()
    is_blackwell_gpu = cap_tuple >= (10, 0) or "PRO 6000" in gpu_name.upper() or bool(re.search(r"\bG4\b", gpu_name.upper()))
    is_l4_gpu = bool(re.search(r"\bL4\b", gpu_name.upper())) and "L40" not in gpu_name.upper()
    is_t4_gpu = cap_tuple == (7, 5) or bool(re.search(r"\bT4\b", gpu_name.upper()))

    if effective_engine == "sglang":
        attention_backend = "fa3" if is_hopper_gpu else "flashinfer"
    elif effective_engine == "seppia":
        attention_backend = "sealkv_tc"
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

    if full_vram and vram_total_mib >= 75000 and headroom_mib >= 8192:
        llama_batch_size, llama_ubatch_size = 4096, 2048
    elif full_vram and vram_total_mib >= 20000 and headroom_mib >= 4096:
        llama_batch_size, llama_ubatch_size = 2048, 1024
    elif (not full_vram) and profile["is_moe"] and vram_total_mib >= 75000 and ctx >= 8192:
        llama_batch_size, llama_ubatch_size = 2048, 1024
    else:
        llama_batch_size, llama_ubatch_size = 0, 0
    llama_mtp_draft_n = 4 if (full_vram and vram_total_mib >= 75000) else 3

    peak_tip = ""
    if fmt == "gguf" and effective_engine == "llama_cpp" and vram_total_mib >= 75000 and cap_tuple >= (8, 0):
        peak_tip = (
            "当前高端显卡支持 SGLang 原生 FP8/BF16 与 FA3/FlashInfer，若选用 Safetensors (FP8/NVFP4) 可进一步释放 350-900+ tok/s 极限吞吐与高并发"
            if (is_hopper_gpu or is_blackwell_gpu)
            else "当前 A100 80G 支持 SGLang + FlashInfer + 连续批处理，搭配 Safetensors 权重可大幅提升高并发与长会话吞吐"
        )
    elif is_l4_gpu and profile["arch_family"] == "qwen4-35b-a3b" and not full_vram:
        if effective_engine == "llama_cpp" and not seppia_fast_kernel:
            peak_tip = (
                f"当前 L4 24G 运行 {quant_label or '高精度'} 已自动选用 llama.cpp 原生核保留无损精度；"
                "若希望在 L4 上兼顾近无损画质与 Seppia 极速，推荐改选 Q6_K / Q5_K_M（快核热专家池）或 Q4_K_M / UD-IQ4_XS（24G 全显存 + DFlash2）"
            )
        elif effective_engine == "seppia":
            peak_tip = (
                "当前 L4 24G 已启用 Seppia 快核热专家池与原生 MTP；"
                "若追求 180-280 tok/s 全显存常驻与 DFlash2 极速，可选用 Qwen4 Q4_K_M 或 UD-IQ4_XS"
            )
    elif is_t4_gpu:
        peak_tip = "T4 (sm_75 · 16G 显存 / 13G 内存) 已启用轻量化 FlashAttn + Q8_0 KV 与内存保护，兼顾稳定与吞吐"

    fallback_engines: list[ColabOneConcreteEngine] = []
    if effective_engine == "seppia" and llama_ok:
        fallback_engines.append("llama_cpp")
    elif effective_engine == "sglang" and seppia_ok:
        fallback_engines.append("seppia")

    engine_labels = {
        "seppia": "Seppia",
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
            "llama_batch_size": llama_batch_size,
            "llama_ubatch_size": llama_ubatch_size,
            "llama_mtp_draft_n": llama_mtp_draft_n,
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
            "has_native_mtp": profile["has_native_mtp"],
            "quantization": profile["quantization"],
            "primary_mib": round(primary_mib, 1),
            "ple_mib": round(ple_mib, 1),
            "total_mib": round(total_mib, 1),
        },
        "candidates": candidates,
    }
