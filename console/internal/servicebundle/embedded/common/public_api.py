"""Public API configuration shared by the desktop and remote service."""

import base64
import json
import math
import re
from urllib.parse import urlsplit
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

COLABONE_COMPACTION_MODES = ("auto", "prune_only", "off")
COLABONE_DEFAULT_COMPACTION_MODE = "auto"
COLABONE_MIN_COMPACTION_TRIGGER_PCT = 55
COLABONE_MAX_COMPACTION_TRIGGER_PCT = 90
COLABONE_DEFAULT_COMPACTION_TRIGGER_PCT = 75

COLABONE_LEGACY_REASONING_EFFORT_MODES = ("auto", "none", "low", "medium", "high")
COLABONE_REASONING_EFFORT_MODES = (
    "auto",
    "none",
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
    "max",
)
COLABONE_REASONING_EFFORT_NUMERIC_MIN = 1
COLABONE_REASONING_EFFORT_NUMERIC_MAX = 100
COLABONE_CUSTOM_REASONING_EFFORT_RE = re.compile(r"^[a-z][a-z0-9._-]{0,31}$")
COLABONE_DEFAULT_REASONING_EFFORT_MODE = "high"
COLABONE_DEFAULT_REASONING_EFFORT_OVERRIDE = True

_COLABONE_REASONING_OFF_ALIASES = frozenset({"none", "off", "disabled", "0"})
_COLABONE_HIGH_REASONING_TIERS = frozenset({"high", "xhigh", "max", "ultra", "persistent"})
_COLABONE_STANDARD_CODEX_LEVELS: tuple[dict[str, str], ...] = (
    {"effort": "none", "description": "No reasoning"},
    {"effort": "low", "description": "Light reasoning"},
    {"effort": "medium", "description": "Balanced reasoning"},
    {"effort": "high", "description": "Deep reasoning"},
    {"effort": "xhigh", "description": "Maximum reasoning"},
)
_COLABONE_LEVEL_DESCRIPTIONS: dict[str, str] = {
    "none": "No reasoning",
    "minimal": "Minimal reasoning",
    "low": "Light reasoning",
    "medium": "Balanced reasoning",
    "high": "Deep reasoning",
    "xhigh": "Extra high reasoning",
    "max": "Maximum reasoning",
}
_DEEPSEEK_V41_RE = re.compile(
    r"deepseek[-_.\s/]*v?4(?:[._-]1(?![0-9])|[-_.\s]*flash)|(?:^|[^a-z0-9])v4[._-]1[-_.\s]*flash(?=$|[^a-z0-9])",
    re.I,
)
_DEEPSEEK_V4_RE = re.compile(r"deepseek[-_.\s/]*v?4(?=$|[^a-z0-9])", re.I)
_DEEPSEEK_V3_THINKING_RE = re.compile(r"deepseek[-_.\s/]*v?3[._-][1-9](?![0-9])", re.I)
_DEEPSEEK_R1_RE = re.compile(
    r"deepseek[-_.\s/]*r1|(?:^|[^a-z0-9])(?:r1[-_.\s]*distill|qwq)(?=$|[^a-z0-9])", re.I
)
_GPT_OSS_RE = re.compile(r"(?:^|[^a-z0-9])gpt[-_.\s/]*oss(?=$|[^a-z0-9])", re.I)
_MULTI_TIER_FAMILY_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:qwen[-_.\s]*4|qwen[-_.\s]*3[._-]8|glm[-_.\s]*5|kimi[-_.\s]*k2(?:[._-]5|[-_.\s]*thinking)?|inkling[-_.\s]*2)(?=$|[^a-z0-9])",
    re.I,
)
_BINARY_THINKING_FAMILY_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:qwen[-_.\s]*3(?:[._-][0-79])?|gemma[-_.\s]*4|glm[-_.\s]*4[._-][5-9]|minimax[-_.\s]*m2|nemotron[-_.\s]*3)(?=$|[^a-z0-9])",
    re.I,
)
_NON_THINKING_EXPLICIT_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:llama[-_.\s]*[23](?:[._-]\d)?|mistral[-_.\s]*(?:7b|nemo|small[-_.\s]*24b)|mixtral|qwen[-_.\s]*2(?:[._-]5)?|gemma[-_.\s]*[23]|deepseek[-_.\s]*(?:v2|v3(?![._-][1-9])|coder))(?=$|[^a-z0-9])",
    re.I,
)
_QWEN3_INSTRUCT_ONLY_RE = re.compile(r"qwen[-_.\s]*3.*[-_.\s]instruct[-_.\s]*(?:25\d\d|26\d\d)", re.I)
_QWEN3_THINKING_ONLY_RE = re.compile(r"qwen[-_.\s]*3.*[-_.\s]thinking[-_.\s]*(?:25\d\d|26\d\d)", re.I)


def tunnel_token(text):
    matches = list(dict.fromkeys(re.findall(r"eyJ[A-Za-z0-9_+/=-]{20,}", text.strip())))
    if len(matches) != 1:
        raise ValueError("请粘贴 Cloudflare 的完整安装命令或唯一的 Tunnel Token")
    value = matches[0]
    try:
        data = json.loads(
            base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_")
        )
        if not all(isinstance(data.get(k), str) and data[k] for k in ("a", "t", "s")):
            raise ValueError()
    except Exception:
        raise ValueError("未识别到有效的 Cloudflare Tunnel Token") from None
    return value


def public_origin(value):
    value = value.strip().rstrip("/")
    if not value.startswith("https://"):
        value = "https://" + value
    url = urlsplit(value)
    host = (url.hostname or "").lower()
    if (
        url.scheme != "https"
        or url.username
        or url.password
        or url.port
        or url.path not in ("", "/v1")
        or url.query
        or url.fragment
        or not re.fullmatch(
            r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}", host
        )
        or host == "trycloudflare.com"
        or host.endswith(
            (
                ".localhost",
                ".local",
                ".internal",
                ".test",
                ".invalid",
                ".trycloudflare.com",
            )
        )
    ):
        raise ValueError(
            "请填写公网 HTTPS 固定域名，例如 api.example.com（不含端口或其他路径，不支持 trycloudflare.com 临时域名）"
        )
    return "https://" + host


class ColabOnePublicConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    mode: Literal["named"] = "named"
    domain: str = Field(default="", max_length=300)
    tunnel_token: str = Field(default="", max_length=8000, repr=False)
    api_key: str = Field(pattern=r"^co_[a-zA-Z0-9_-]{40,100}$", repr=False)

    @model_validator(mode="after")
    def valid(self):
        self.domain = public_origin(self.domain)
        self.tunnel_token = tunnel_token(self.tunnel_token)
        return self


class ColabOneCompactionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["auto", "prune_only", "off"] = COLABONE_DEFAULT_COMPACTION_MODE
    trigger_pct: int = Field(
        default=COLABONE_DEFAULT_COMPACTION_TRIGGER_PCT,
        ge=COLABONE_MIN_COMPACTION_TRIGGER_PCT,
        le=COLABONE_MAX_COMPACTION_TRIGGER_PCT,
    )

    @field_validator("mode", mode="before")
    @classmethod
    def _clean_mode(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("trigger_pct", mode="before")
    @classmethod
    def _validate_trigger_pct(cls, value: Any) -> Any:
        if isinstance(value, bool) or isinstance(value, (str, bytes, bytearray)):
            raise ValueError("trigger_pct 必须为整数百分比")
        if isinstance(value, float):
            if not math.isfinite(value) or not value.is_integer():
                raise ValueError("trigger_pct 必须为整数百分比")
            return int(value)
        if not isinstance(value, int):
            raise ValueError("trigger_pct 必须为整数百分比")
        return value


def normalize_colabone_compaction_policy(raw: Any = None) -> dict[str, Any]:
    """Normalize a compaction policy dict safely with bounded defaults."""
    mode = COLABONE_DEFAULT_COMPACTION_MODE
    trigger_pct = COLABONE_DEFAULT_COMPACTION_TRIGGER_PCT
    if isinstance(raw, dict):
        raw_mode = raw.get("mode")
        if isinstance(raw_mode, str):
            cleaned = raw_mode.strip().lower()
            if cleaned in COLABONE_COMPACTION_MODES:
                mode = cleaned
        raw_pct = raw.get("trigger_pct")
        parsed_pct: int | None = None
        if isinstance(raw_pct, int) and not isinstance(raw_pct, bool):
            parsed_pct = raw_pct
        elif (
            isinstance(raw_pct, float)
            and math.isfinite(raw_pct)
            and raw_pct.is_integer()
        ):
            parsed_pct = int(raw_pct)
        if parsed_pct is not None:
            trigger_pct = max(
                COLABONE_MIN_COMPACTION_TRIGGER_PCT,
                min(COLABONE_MAX_COMPACTION_TRIGGER_PCT, parsed_pct),
            )
    return {"mode": mode, "trigger_pct": trigger_pct}


def colabone_reasoning_effort_to_int(value: Any) -> int | None:
    """Return integer 1..100 if value represents a numeric reasoning effort, else None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return (
            value
            if COLABONE_REASONING_EFFORT_NUMERIC_MIN
            <= value
            <= COLABONE_REASONING_EFFORT_NUMERIC_MAX
            else None
        )
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.isascii() and cleaned.isdigit():
            parsed = int(cleaned)
            if (
                COLABONE_REASONING_EFFORT_NUMERIC_MIN
                <= parsed
                <= COLABONE_REASONING_EFFORT_NUMERIC_MAX
            ):
                return parsed
    return None


def parse_colabone_reasoning_effort(
    value: Any, *, allow_auto: bool = True
) -> str | None:
    """Validate and canonicalize a reasoning effort value.

    Accepts preset tiers (auto/none/minimal/low/medium/high/xhigh/max),
    integers 0..100 (0 normalizes to 'none', 1..100 to canonical decimal strings),
    and custom lowercase identifiers matching ``^[a-z][a-z0-9._-]{0,31}$``.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        if value == 0:
            return "none"
        if (
            COLABONE_REASONING_EFFORT_NUMERIC_MIN
            <= value
            <= COLABONE_REASONING_EFFORT_NUMERIC_MAX
        ):
            return str(value)
        return None
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return None
        ival = int(value)
        if ival == 0:
            return "none"
        if (
            COLABONE_REASONING_EFFORT_NUMERIC_MIN
            <= ival
            <= COLABONE_REASONING_EFFORT_NUMERIC_MAX
        ):
            return str(ival)
        return None
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    if not cleaned:
        return None
    if cleaned == "auto":
        return "auto" if allow_auto else None
    if cleaned in _COLABONE_REASONING_OFF_ALIASES:
        return "none"
    if cleaned in COLABONE_REASONING_EFFORT_MODES:
        return cleaned
    if cleaned.isascii() and cleaned.isdigit():
        parsed = int(cleaned)
        if parsed == 0:
            return "none"
        if (
            COLABONE_REASONING_EFFORT_NUMERIC_MIN
            <= parsed
            <= COLABONE_REASONING_EFFORT_NUMERIC_MAX
        ):
            return str(parsed)
        return None
    if COLABONE_CUSTOM_REASONING_EFFORT_RE.fullmatch(cleaned):
        return cleaned
    return None


def colabone_legacy_wire_reasoning_effort(value: str | None) -> str:
    """Map an adaptive/custom reasoning effort to legacy 5-value enum for older remotes."""
    parsed = parse_colabone_reasoning_effort(value, allow_auto=True)
    if not parsed:
        return COLABONE_DEFAULT_REASONING_EFFORT_MODE
    if parsed in COLABONE_LEGACY_REASONING_EFFORT_MODES:
        return parsed
    if parsed == "minimal":
        return "low"
    if parsed in ("xhigh", "max"):
        return "high"
    num = colabone_reasoning_effort_to_int(parsed)
    if num is not None:
        if num <= 35:
            return "low"
        if num <= 65:
            return "medium"
        return "high"
    return "high"


def colabone_is_high_reasoning_effort(value: Any) -> bool:
    """Return True when reasoning effort warrants extra generation reserve."""
    parsed = parse_colabone_reasoning_effort(value, allow_auto=False)
    if not parsed:
        return False
    if parsed in _COLABONE_HIGH_REASONING_TIERS:
        return True
    num = colabone_reasoning_effort_to_int(parsed)
    return num is not None and num >= 70


class ColabOneReasoningPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_effort: str = COLABONE_DEFAULT_REASONING_EFFORT_MODE
    override_client: bool = COLABONE_DEFAULT_REASONING_EFFORT_OVERRIDE

    @field_validator("default_effort", mode="before")
    @classmethod
    def _clean_default_effort(cls, value: Any) -> str:
        parsed = parse_colabone_reasoning_effort(value, allow_auto=True)
        if parsed is None:
            raise ValueError(
                "默认思考程度无效，请填写预设档位（auto、none、minimal、low、medium、high、xhigh、max）、1 至 100 的整数或自定义英文标识"
            )
        return parsed

    @field_validator("override_client", mode="before")
    @classmethod
    def _validate_override_client(cls, value: Any) -> Any:
        if not isinstance(value, bool):
            raise ValueError("override_client 必须为布尔值")
        return value


def normalize_colabone_reasoning_policy(raw: Any = None) -> dict[str, Any]:
    """Normalize a reasoning effort policy dict safely with bounded defaults."""
    default_effort = COLABONE_DEFAULT_REASONING_EFFORT_MODE
    override_client = COLABONE_DEFAULT_REASONING_EFFORT_OVERRIDE
    if isinstance(raw, dict):
        parsed = parse_colabone_reasoning_effort(
            raw.get("default_effort"), allow_auto=True
        )
        if parsed is not None:
            default_effort = parsed
        raw_override = raw.get("override_client")
        if isinstance(raw_override, bool):
            override_client = raw_override
    return {
        "default_effort": default_effort,
        "override_client": override_client,
    }


def _build_reasoning_levels(efforts: tuple[str, ...] | list[str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for eff in efforts:
        if eff in seen:
            continue
        seen.add(eff)
        out.append(
            {
                "effort": eff,
                "description": _COLABONE_LEVEL_DESCRIPTIONS.get(
                    eff, f"Reasoning effort: {eff}"
                ),
            }
        )
    return out


def _detect_template_reasoning_signals(chat_template: str | None) -> dict[str, Any] | None:
    """Inspect a Jinja chat template string for native reasoning control variables."""
    if not isinstance(chat_template, str):
        return None
    tpl = chat_template.strip()
    if not tpl:
        return None
    has_effort_var = bool(re.search(r"\breasoning_effort\b", tpl))
    has_enable_thinking = bool(
        re.search(r"\b(?:enable_thinking|thinking_mode|is_thinking)\b", tpl)
    )
    has_think_tags = bool(
        re.search(r"<think>|</think>|reasoning_content|thought\s*process", tpl, re.I)
    )
    if has_effort_var:
        is_numeric = bool(
            re.search(
                r"\breasoning_effort[^%;\n{}]{0,64}(?:is\s+(?:integer|number)|\|\s*int\b|<=|>=|<|>)"
                r"|\bint\s*\(\s*reasoning_effort\b"
                r"|(?:<=|>=|<|>)\s*reasoning_effort\b",
                tpl,
            )
        )
        tiers = [
            tier
            for tier in ("minimal", "low", "medium", "high", "xhigh", "max")
            if re.search(rf"""['"]{tier}['"]""", tpl)
        ]
        supports_disable = has_enable_thinking or bool(
            re.search(r"""['"](?:none|off)['"]""", tpl)
        )
        return {
            "mode": "numeric" if is_numeric else "multi_tier",
            "tiers": tiers,
            "supports_disable": supports_disable,
            "has_enable_thinking": has_enable_thinking,
            "has_effort_var": True,
        }
    if has_enable_thinking:
        return {
            "mode": "binary",
            "tiers": [],
            "supports_disable": True,
            "has_enable_thinking": True,
            "has_effort_var": False,
        }
    if has_think_tags:
        return {
            "mode": "fixed_on",
            "tiers": [],
            "supports_disable": False,
            "has_enable_thinking": False,
            "has_effort_var": False,
        }
    return {
        "mode": "none_native",
        "tiers": [],
        "supports_disable": False,
        "has_enable_thinking": False,
        "has_effort_var": False,
    }


def resolve_colabone_reasoning_profile(
    *,
    model_id: str = "",
    name: str = "",
    repo: str = "",
    arch_family: str = "",
    files: list[str] | tuple[str, ...] | None = None,
    chat_template: str | None = None,
    llm_engine: str | None = None,
) -> dict[str, Any]:
    """Infer an adaptive reasoning profile from model identity and optional chat template."""
    parts = [str(model_id or ""), str(name or ""), str(repo or ""), str(arch_family or "")]
    if files:
        parts.extend(str(f or "") for f in files[:4])
    haystack = " ".join(p for p in parts if p).strip()
    model_label = str(name or model_id or repo or "").strip()[:80]
    tpl_sig = _detect_template_reasoning_signals(chat_template)

    # 1. Model-family knowledge base (authoritative even before template loads).
    family = "generic"
    mode = "generic"
    supports_disable = True
    supports_numeric = False
    numeric_min = COLABONE_REASONING_EFFORT_NUMERIC_MIN
    numeric_max = COLABONE_REASONING_EFFORT_NUMERIC_MAX
    numeric_default = 75
    default_effort = "medium"
    rejects_medium = False
    template_effort_key = "reasoning_effort"
    template_toggle_key = "enable_thinking"
    presets: list[dict[str, Any]] = [
        {"value": "auto"},
        {"value": "none"},
        {"value": "low"},
        {"value": "medium"},
        {"value": "high"},
        {"value": "max"},
    ]
    supported_efforts: list[str] = ["none", "low", "medium", "high", "xhigh"]

    if _DEEPSEEK_V41_RE.search(haystack):
        family = "deepseek-v4.1"
        mode = "numeric"
        supports_disable = True
        supports_numeric = True
        numeric_default = 75
        default_effort = "high"
        rejects_medium = True
        presets = [
            {"value": "auto"},
            {"value": "none"},
            {"value": "low", "numeric": 50},
            {"value": "high", "numeric": 75},
            {"value": "max", "numeric": 100},
        ]
        supported_efforts = ["none", "low", "high", "xhigh", "max"]
    elif _GPT_OSS_RE.search(haystack):
        family = "gpt-oss"
        mode = "multi_tier"
        supports_disable = False
        default_effort = "medium"
        presets = [
            {"value": "auto"},
            {"value": "low"},
            {"value": "medium"},
            {"value": "high"},
        ]
        supported_efforts = ["low", "medium", "high"]
    elif _DEEPSEEK_R1_RE.search(haystack) or _QWEN3_THINKING_ONLY_RE.search(haystack):
        family = "deepseek-r1" if "r1" in haystack.lower() else "thinking-only"
        mode = "fixed_on"
        supports_disable = False
        default_effort = "high"
        presets = [
            {"value": "auto"},
            {"value": "none"},
            {"value": "low"},
            {"value": "medium"},
            {"value": "high"},
            {"value": "max"},
        ]
        supported_efforts = ["none", "low", "medium", "high", "xhigh"]
    elif _QWEN3_INSTRUCT_ONLY_RE.search(haystack):
        family = "qwen3-instruct"
        mode = "none_native"
        supports_disable = False
        default_effort = "none"
        presets = [
            {"value": "auto"},
            {"value": "none"},
            {"value": "low"},
            {"value": "medium"},
            {"value": "high"},
            {"value": "max"},
        ]
        supported_efforts = ["none", "low", "medium", "high", "xhigh"]
    elif _DEEPSEEK_V4_RE.search(haystack) or _MULTI_TIER_FAMILY_RE.search(haystack):
        if "qwen" in haystack.lower():
            family = "qwen4"
        elif "glm" in haystack.lower():
            family = "glm-5"
        elif "kimi" in haystack.lower():
            family = "kimi-k2"
        elif "inkling" in haystack.lower():
            family = "inkling-2"
        else:
            family = "deepseek-v4"
        mode = "multi_tier"
        supports_disable = True
        default_effort = "high"
        presets = [
            {"value": "auto"},
            {"value": "none"},
            {"value": "low"},
            {"value": "medium"},
            {"value": "high"},
            {"value": "max"},
        ]
        supported_efforts = ["none", "low", "medium", "high", "xhigh", "max"]
    elif _DEEPSEEK_V3_THINKING_RE.search(haystack) or _BINARY_THINKING_FAMILY_RE.search(
        haystack
    ):
        if "deepseek" in haystack.lower():
            family = "deepseek-v3-thinking"
        elif "gemma" in haystack.lower():
            family = "gemma-4"
        elif "qwen" in haystack.lower():
            family = "qwen3"
        else:
            family = "binary-thinking"
        mode = "binary"
        supports_disable = True
        default_effort = "high"
        presets = [
            {"value": "auto"},
            {"value": "none"},
            {"value": "high", "label_kind": "on"},
        ]
        supported_efforts = ["none", "high"]
    elif _NON_THINKING_EXPLICIT_RE.search(haystack):
        family = "non-reasoning"
        mode = "none_native"
        supports_disable = False
        default_effort = "none"
        presets = [
            {"value": "auto"},
            {"value": "none"},
            {"value": "low"},
            {"value": "medium"},
            {"value": "high"},
            {"value": "max"},
        ]
        supported_efforts = ["none", "low", "medium", "high", "xhigh"]

    source = "model_family" if family != "generic" else "generic"

    # 2. Live chat-template introspection refines unknown/generic models (and upgrades binary/fixed models
    #    if a community repack patched a richer template). Never downgrade deepseek-v4.1 native mode.
    if tpl_sig is not None:
        tpl_mode = tpl_sig["mode"]
        if tpl_mode == "numeric":
            mode = "numeric"
            supports_numeric = True
            supports_disable = bool(tpl_sig["supports_disable"]) or supports_disable
            source = "chat_template"
            if family != "deepseek-v4.1":
                tiers = tpl_sig["tiers"] or ["low", "medium", "high", "max"]
                presets = [{"value": "auto"}]
                if supports_disable:
                    presets.append({"value": "none"})
                for t_name in tiers:
                    presets.append({"value": t_name})
                supported_efforts = (["none"] if supports_disable else []) + list(tiers)
                if "xhigh" not in supported_efforts and "max" in supported_efforts:
                    supported_efforts.append("xhigh")
        elif tpl_mode == "multi_tier" and family != "deepseek-v4.1":
            mode = "multi_tier"
            supports_disable = bool(tpl_sig["supports_disable"])
            source = "chat_template"
            tiers = tpl_sig["tiers"] or ["low", "medium", "high"]
            presets = [{"value": "auto"}]
            if supports_disable:
                presets.append({"value": "none"})
            for t_name in tiers:
                presets.append({"value": t_name})
            supported_efforts = (["none"] if supports_disable else []) + list(tiers)
        elif tpl_mode == "binary" and family in ("generic", "non-reasoning", "deepseek-r1", "thinking-only"):
            mode = "binary"
            supports_disable = True
            supports_numeric = False
            source = "chat_template"
            presets = [
                {"value": "auto"},
                {"value": "none"},
                {"value": "high", "label_kind": "on"},
            ]
            supported_efforts = ["none", "high"]
        elif tpl_mode == "fixed_on" and family == "generic":
            mode = "fixed_on"
            supports_disable = False
            source = "chat_template"
        elif tpl_mode == "none_native" and family == "generic":
            mode = "none_native"
            supports_disable = False
            source = "chat_template"

    if mode == "generic":
        supports_numeric = True

    return {
        "model_id": str(model_id or "").strip(),
        "family": family,
        "mode": mode,
        "source": source,
        "supports_disable": supports_disable,
        "supports_numeric": supports_numeric,
        "numeric_min": numeric_min,
        "numeric_max": numeric_max,
        "numeric_default": numeric_default,
        "default_effort": default_effort,
        "presets": presets,
        "supported_efforts": supported_efforts,
        "supported_reasoning_levels": _build_reasoning_levels(supported_efforts),
        "template_effort_key": template_effort_key,
        "template_toggle_key": template_toggle_key,
        "rejects_medium": rejects_medium,
        "model_label": model_label,
        "llm_engine": str(llm_engine or "").strip().lower() or None,
    }


def _numeric_to_standard_tier(num: int) -> str:
    if num <= 20:
        return "minimal"
    if num <= 45:
        return "low"
    if num <= 68:
        return "medium"
    if num <= 88:
        return "high"
    return "max"


def _effort_to_codex_level(effort: str | None, fallback: str = "medium") -> str:
    parsed = parse_colabone_reasoning_effort(effort, allow_auto=False)
    if not parsed:
        return fallback
    if parsed in ("none", "minimal", "low", "medium", "high", "xhigh"):
        return parsed
    if parsed in ("max", "ultra", "persistent"):
        return "xhigh"
    num = colabone_reasoning_effort_to_int(parsed)
    if num is not None:
        if num <= 20:
            return "minimal"
        if num <= 45:
            return "low"
        if num <= 68:
            return "medium"
        if num <= 88:
            return "high"
        return "xhigh"
    return "high"


def colabone_codex_default_reasoning_level(
    effort: str | None,
    profile: dict[str, Any] | None = None,
    *,
    fallback: str = "medium",
) -> str:
    """Resolve a Codex-valid default_reasoning_level guaranteed to exist in supported_reasoning_levels."""
    codex_allowed = ("none", "minimal", "low", "medium", "high", "xhigh")
    supported: list[str] = []
    if isinstance(profile, dict):
        for raw in profile.get("supported_efforts") or []:
            s = str(raw or "").strip().lower()
            if s in codex_allowed and s not in supported:
                supported.append(s)
    if not supported:
        supported = ["none", "low", "medium", "high", "xhigh"]

    candidate = _effort_to_codex_level(effort, fallback=fallback)
    if candidate in supported:
        return candidate

    # Snap cleanly to nearest supported Codex tier so default_reasoning_level is always a valid member.
    order = ["none", "minimal", "low", "medium", "high", "xhigh"]
    if candidate == "none":
        # Model cannot disable reasoning (e.g. GPT-OSS): pick lowest active tier.
        for tier in ("minimal", "low", "medium", "high", "xhigh"):
            if tier in supported:
                return tier
    elif candidate == "medium":
        # Models like DeepSeek-V4.1 or binary models omit medium: prefer high, else low.
        for tier in ("high", "low", "xhigh", "minimal"):
            if tier in supported:
                return tier
    elif candidate in ("minimal", "low"):
        for tier in ("low", "minimal", "medium", "high", "xhigh"):
            if tier in supported:
                return tier
    else:
        for tier in ("high", "xhigh", "medium", "low", "minimal"):
            if tier in supported:
                return tier
    for tier in order:
        if tier in supported:
            return tier
    return supported[0]


def _effort_to_anthropic_level(effort: str | None) -> str | None:
    parsed = parse_colabone_reasoning_effort(effort, allow_auto=False)
    if not parsed or parsed == "none":
        return None
    if parsed in ("low", "medium", "high", "max"):
        return parsed
    if parsed == "minimal":
        return "low"
    if parsed in ("xhigh", "ultra", "persistent"):
        return "max"
    num = colabone_reasoning_effort_to_int(parsed)
    if num is not None:
        if num <= 35:
            return "low"
        if num <= 65:
            return "medium"
        if num <= 85:
            return "high"
        return "max"
    return "high"


def adapt_colabone_reasoning_effort(
    effort: str | None,
    profile: dict[str, Any] | None = None,
    *,
    from_policy: bool = False,
) -> dict[str, Any]:
    """Translate a canonical reasoning effort into upstream payload fields for the loaded model."""
    parsed = parse_colabone_reasoning_effort(effort, allow_auto=False)
    if not parsed:
        return {
            "upstream_effort": None,
            "template_kwargs": None,
            "codex_effort": None,
            "anthropic_effort": None,
            "effective_display": "",
            "clear_disable_thinking": False,
        }

    prof = profile if isinstance(profile, dict) else resolve_colabone_reasoning_profile()
    mode = str(prof.get("mode") or "generic")
    supports_disable = bool(prof.get("supports_disable", True))
    rejects_medium = bool(prof.get("rejects_medium", False))
    effort_key = str(prof.get("template_effort_key") or "reasoning_effort")
    toggle_key = str(prof.get("template_toggle_key") or "enable_thinking")
    num = colabone_reasoning_effort_to_int(parsed)
    codex_effort = _effort_to_codex_level(parsed)
    anthropic_effort = _effort_to_anthropic_level(parsed)

    if parsed == "none":
        if mode == "multi_tier" and not supports_disable:
            # Models like GPT-OSS only support low/medium/high and reject "none".
            return {
                "upstream_effort": "low",
                "template_kwargs": {effort_key: "low"},
                "codex_effort": "low",
                "anthropic_effort": "low",
                "effective_display": "low",
                "clear_disable_thinking": True,
            }
        return {
            "upstream_effort": "none",
            "template_kwargs": {toggle_key: False},
            "codex_effort": "none",
            "anthropic_effort": None,
            "effective_display": "none",
            "clear_disable_thinking": False,
        }

    # Numeric-native models (e.g. DeepSeek-V4.1-Flash: supports 1..100 + low/high/xhigh/max, rejects medium/minimal).
    if mode == "numeric":
        tier_to_num = {
            "minimal": 25,
            "low": 50,
            "medium": 62,
            "high": 75,
            "xhigh": 90,
            "max": 100,
            "ultra": 100,
            "persistent": 100,
        }
        if num is not None:
            tpl_val: Any = num
            top_effort = "low" if num <= 50 else ("high" if num <= 85 else "max")
            display = str(num)
        elif parsed in tier_to_num:
            mapped_num = tier_to_num[parsed]
            tpl_val = mapped_num
            if rejects_medium and parsed in ("minimal", "medium"):
                top_effort = "low" if parsed == "minimal" else "high"
            elif parsed in ("low", "high", "xhigh", "max"):
                top_effort = parsed
            else:
                top_effort = "max"
            display = str(mapped_num)
        else:
            # Custom user string (e.g. future template token): forward verbatim.
            tpl_val = parsed
            top_effort = parsed
            display = parsed
        return {
            "upstream_effort": top_effort,
            "template_kwargs": {toggle_key: True, effort_key: tpl_val},
            "codex_effort": codex_effort,
            "anthropic_effort": anthropic_effort,
            "effective_display": display,
            "clear_disable_thinking": True,
        }

    # Binary toggle models (e.g. DeepSeek-V3.1/V3.2, Qwen3, Gemma-4).
    if mode == "binary":
        top_effort = (
            _numeric_to_standard_tier(num)
            if num is not None
            else (
                "high"
                if parsed in ("xhigh", "max", "ultra", "persistent")
                else parsed
            )
        )
        if top_effort == "max":
            top_effort = "high"
        return {
            "upstream_effort": top_effort,
            "template_kwargs": {toggle_key: True},
            "codex_effort": codex_effort,
            "anthropic_effort": anthropic_effort,
            "effective_display": f"{toggle_key}=true",
            "clear_disable_thinking": True,
        }

    # Multi-tier models (e.g. Qwen4, GLM-5, Kimi-K2, GPT-OSS, DeepSeek-V4).
    if mode == "multi_tier":
        supported = [str(s) for s in (prof.get("supported_efforts") or []) if s != "none"]
        if num is not None:
            mapped = _numeric_to_standard_tier(num)
            if supported and mapped not in supported:
                if mapped == "max" and "high" in supported:
                    mapped = "high"
                elif mapped == "minimal" and "low" in supported:
                    mapped = "low"
            tpl_kwargs: dict[str, Any] = {effort_key: mapped}
            if supports_disable:
                tpl_kwargs[toggle_key] = True
            return {
                "upstream_effort": mapped,
                "template_kwargs": tpl_kwargs,
                "codex_effort": codex_effort,
                "anthropic_effort": anthropic_effort,
                "effective_display": mapped,
                "clear_disable_thinking": True,
            }
        mapped = parsed
        if supported and mapped not in supported:
            if mapped in ("max", "xhigh", "ultra", "persistent") and "max" in supported:
                mapped = "max"
            elif mapped in ("max", "xhigh", "ultra", "persistent") and "high" in supported:
                mapped = "high"
            elif mapped == "minimal" and "low" in supported:
                mapped = "low"
        tpl_kwargs = {effort_key: mapped}
        if supports_disable:
            tpl_kwargs[toggle_key] = True
        return {
            "upstream_effort": mapped,
            "template_kwargs": tpl_kwargs,
            "codex_effort": codex_effort,
            "anthropic_effort": anthropic_effort,
            "effective_display": mapped,
            "clear_disable_thinking": True,
        }

    # Generic / fixed_on / none_native fallback:
    # Keep standard low/medium/high (and client-sent xhigh/ultra/persistent in auto mode)
    # compatible with standard OpenAI-only servers, while passing explicit numeric 1..100,
    # explicit policy xhigh/max, and custom tokens through chat_template_kwargs as well.
    if parsed in ("minimal", "low", "medium", "high"):
        return {
            "upstream_effort": parsed,
            "template_kwargs": None,
            "codex_effort": parsed,
            "anthropic_effort": anthropic_effort,
            "effective_display": parsed,
            "clear_disable_thinking": True,
        }
    if not from_policy and parsed in ("xhigh", "ultra", "persistent"):
        return {
            "upstream_effort": "high",
            "template_kwargs": None,
            "codex_effort": codex_effort,
            "anthropic_effort": anthropic_effort,
            "effective_display": "high",
            "clear_disable_thinking": True,
        }
    if num is not None:
        bucket = _numeric_to_standard_tier(num)
        if bucket == "max":
            bucket = "high"
        elif bucket == "minimal":
            bucket = "low"
        return {
            "upstream_effort": bucket,
            "template_kwargs": {effort_key: num},
            "codex_effort": codex_effort,
            "anthropic_effort": anthropic_effort,
            "effective_display": str(num),
            "clear_disable_thinking": True,
        }
    return {
        "upstream_effort": parsed,
        "template_kwargs": {effort_key: parsed},
        "codex_effort": codex_effort,
        "anthropic_effort": anthropic_effort,
        "effective_display": parsed,
        "clear_disable_thinking": True,
    }
