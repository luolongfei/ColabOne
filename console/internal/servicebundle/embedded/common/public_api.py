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

COLABONE_REASONING_EFFORT_MODES = ("auto", "none", "low", "medium", "high")
COLABONE_DEFAULT_REASONING_EFFORT_MODE = "auto"
COLABONE_DEFAULT_REASONING_EFFORT_OVERRIDE = False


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


class ColabOneReasoningPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_effort: Literal["auto", "none", "low", "medium", "high"] = (
        COLABONE_DEFAULT_REASONING_EFFORT_MODE
    )
    override_client: bool = COLABONE_DEFAULT_REASONING_EFFORT_OVERRIDE

    @field_validator("default_effort", mode="before")
    @classmethod
    def _clean_default_effort(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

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
        raw_effort = raw.get("default_effort")
        if isinstance(raw_effort, str):
            cleaned = raw_effort.strip().lower()
            if cleaned in COLABONE_REASONING_EFFORT_MODES:
                default_effort = cleaned
        raw_override = raw.get("override_client")
        if isinstance(raw_override, bool):
            override_client = raw_override
    return {
        "default_effort": default_effort,
        "override_client": override_client,
    }
