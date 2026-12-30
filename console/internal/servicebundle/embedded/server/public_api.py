"""Authenticated inference gateway. Runs on the GPU, separate from its control API."""

import asyncio
import hashlib
import hmac
import json
import math
import queue
import re
import secrets
import threading
import time
from collections import OrderedDict, deque
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote as _url_quote

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict

from common.models import (
    COLABONE_AUTO_API_MODEL_ID,
    colabone_model_owner,
    resolve_colabone_api_model_id,
)
from common.public_api import (
    COLABONE_DEFAULT_COMPACTION_MODE,
    COLABONE_DEFAULT_COMPACTION_TRIGGER_PCT,
    COLABONE_DEFAULT_REASONING_EFFORT_MODE,
    COLABONE_DEFAULT_REASONING_EFFORT_OVERRIDE,
    COLABONE_REASONING_EFFORT_MODES,
    ColabOneCompactionPolicy,
    ColabOnePublicConfig,
    ColabOneReasoningPolicy,
    adapt_colabone_reasoning_effort,
    colabone_codex_default_reasoning_level,
    colabone_is_high_reasoning_effort,
    colabone_legacy_wire_reasoning_effort,
    normalize_colabone_compaction_policy,
    normalize_colabone_reasoning_policy,
    parse_colabone_reasoning_effort,
    resolve_colabone_reasoning_profile,
)
from server.anthropic_compat import (
    ColabOneAnthropicStreamTranslator,
    chat_completion_to_anthropic_message,
    estimate_anthropic_input_tokens,
    format_anthropic_sse,
    normalize_anthropic_request,
    prepare_native_anthropic_payload,
)
from server.openai_compat import (
    COMPACTION_SYSTEM_PROMPT,
    MAX_BODY_BYTES,
    MAX_RESPONSE_BYTES,
    ColabOneResponsesStreamTranslator,
    assemble_compacted_chat_messages,
    build_compaction_before_outline,
    build_compaction_response,
    chat_completion_to_response,
    chunk_grouped_transcript_blocks_by_tokens,
    chunk_transcript_blocks_by_tokens,
    clip_text_to_token_budget,
    encode_compaction_content,
    estimate_messages_tokens,
    estimate_serialized_bytes,
    estimate_tokens,
    extract_anchor_user_item,
    extract_anchor_user_item_with_index,
    extract_retained_user_items_with_indices,
    format_sse_event,
    group_chat_messages,
    hash_message_group,
    normalize_chat_request,
    normalize_compact_request,
    normalize_responses_request,
    prepare_native_responses_payload,
    prune_older_tool_outputs,
    prune_older_tool_outputs_with_stats,
    render_chat_messages_for_compaction,
    render_items_for_compaction,
    response_items_to_chat_messages,
    split_groups_for_summary,
    truncate_messages_to_budget,
)
from server.tunnel import ColabOneTunnel

MAX_STORED_RESPONSES = 64
MAX_SINGLE_STORED_RESPONSE_BYTES = 8 * 1024 * 1024
COLABONE_PUBLIC_API_MAX_QUEUE = 32
COLABONE_PUBLIC_API_QUEUE_TIMEOUT_SECONDS = 600.0
MAX_PUBLIC_API_JOBS = 100


class ColabOnePublicAPIError(Exception):
    """Structured API error carrying HTTP status, error code/type, and optional retry headers."""

    def __init__(self, info: dict[str, Any]):
        self.info = dict(info)
        super().__init__(str(info.get("message") or "请求失败"))

COLABONE_DEFAULT_REASONING_LEVEL = "medium"
COLABONE_SUPPORTED_REASONING_LEVELS: tuple[dict[str, str], ...] = (
    {"effort": "none", "description": "No reasoning"},
    {"effort": "low", "description": "Light reasoning"},
    {"effort": "medium", "description": "Balanced reasoning"},
    {"effort": "high", "description": "Deep reasoning"},
    {"effort": "xhigh", "description": "Maximum reasoning"},
)
COLABONE_SUPPORTED_REASONING_EFFORTS: tuple[str, ...] = tuple(
    item["effort"] for item in COLABONE_SUPPORTED_REASONING_LEVELS
)
COLABONE_SUPPORTED_PARAMETERS: tuple[str, ...] = (
    "reasoning",
    "include_reasoning",
    "reasoning_effort",
    "tools",
    "tool_choice",
    "parallel_tool_calls",
    "response_format",
    "temperature",
    "top_p",
    "max_tokens",
    "stop",
)


def _colabone_reasoning_levels_copy(
    profile: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    if isinstance(profile, dict):
        levels = profile.get("supported_reasoning_levels")
        if isinstance(levels, list) and levels:
            return [dict(item) for item in levels if isinstance(item, dict)]
    return [dict(item) for item in COLABONE_SUPPORTED_REASONING_LEVELS]


def _apply_reasoning_effort_to_payload(
    payload: dict[str, Any],
    effective_effort: str | None,
    *,
    forced_override: bool = False,
    profile: dict[str, Any] | None = None,
    from_policy: bool = False,
) -> dict[str, Any]:
    adapted = adapt_colabone_reasoning_effort(
        effective_effort, profile, from_policy=from_policy
    )
    upstream_effort = adapted.get("upstream_effort")
    if upstream_effort is None:
        return adapted
    payload["reasoning_effort"] = upstream_effort
    existing_kwargs = payload.get("chat_template_kwargs")
    tpl_updates = adapted.get("template_kwargs")
    prof_mode = str(profile.get("mode") or "generic") if isinstance(profile, dict) else "generic"
    clear_stale_effort = (
        forced_override
        or upstream_effort == "none"
        or prof_mode == "binary"
    )
    if isinstance(tpl_updates, dict) and tpl_updates:
        merged = dict(existing_kwargs) if isinstance(existing_kwargs, dict) else {}
        if clear_stale_effort:
            merged.pop("reasoning_effort", None)
        if forced_override or adapted.get("clear_disable_thinking"):
            if merged.get("enable_thinking") is False:
                merged.pop("enable_thinking", None)
        merged.update(tpl_updates)
        payload["chat_template_kwargs"] = merged
    elif (forced_override or adapted.get("clear_disable_thinking")) and isinstance(
        existing_kwargs, dict
    ):
        cleaned = {
            k: v
            for k, v in existing_kwargs.items()
            if not (k == "enable_thinking" and v is False)
            and not (clear_stale_effort and k == "reasoning_effort")
        }
        if cleaned:
            payload["chat_template_kwargs"] = cleaned
        else:
            payload.pop("chat_template_kwargs", None)
    return adapted


_STANDARD_RETRY_SAFE_EFFORTS = frozenset({"none", "minimal", "low", "medium", "high"})


def _degrade_reasoning_payload_on_4xx(
    payload: dict[str, Any],
    *,
    stripped_template_kwargs: bool,
    degraded_effort: bool,
) -> tuple[bool, bool, bool]:
    """Attempt one bounded reasoning compatibility downgrade on upstream 400/422.

    Returns ``(retried, next_stripped_template_kwargs, next_degraded_effort)``.
    """
    if not stripped_template_kwargs and "chat_template_kwargs" in payload:
        payload.pop("chat_template_kwargs", None)
        return True, True, degraded_effort
    if not degraded_effort and "reasoning_effort" in payload:
        cur = payload.get("reasoning_effort")
        if not (isinstance(cur, str) and cur in _STANDARD_RETRY_SAFE_EFFORTS):
            fallback = colabone_legacy_wire_reasoning_effort(str(cur or ""))
            if fallback == "auto":
                fallback = "high"
            payload["reasoning_effort"] = fallback
            return True, stripped_template_kwargs, True
    return False, stripped_template_kwargs, degraded_effort


def _colabone_codex_auto_compact_limit(
    ctx_len: int, *, mode: str, trigger_pct: int
) -> int:
    ratio = 0.75 if mode == "off" else max(0.5, (trigger_pct - 5) / 100.0)
    return min(ctx_len, max(2048, round(ctx_len * ratio)))


def _colabone_codex_model_info(
    *,
    slug: str,
    display_name: str,
    description: str,
    ctx_len: int,
    auto_compact_token_limit: int,
    priority: int,
    default_reasoning_level: str = COLABONE_DEFAULT_REASONING_LEVEL,
    supported_reasoning_levels: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    return {
        "slug": slug,
        "display_name": display_name[:80],
        "description": description,
        "default_reasoning_level": default_reasoning_level,
        "supported_reasoning_levels": (
            [dict(item) for item in supported_reasoning_levels]
            if supported_reasoning_levels
            else _colabone_reasoning_levels_copy()
        ),
        "shell_type": "shell_command",
        "visibility": "list",
        "supported_in_api": True,
        "priority": priority,
        "base_instructions": "You are a helpful coding assistant.",
        "supports_reasoning_summaries": True,
        "default_reasoning_summary": "auto",
        "supports_reasoning_effort_updates": True,
        "supports_reasoning_summary_parameter": True,
        "support_verbosity": False,
        "apply_patch_tool_type": "freeform",
        "prefer_websockets": False,
        "context_window": ctx_len,
        "effective_context_window_percent": 95,
        "auto_compact_token_limit": auto_compact_token_limit,
        "truncation_policy": {
            "mode": "tokens",
            "limit": min(10000, max(1024, ctx_len // 4)),
        },
        "supports_parallel_tool_calls": True,
        "experimental_supported_tools": [],
        "input_modalities": ["text"],
    }
MAX_REQUEST_HISTORY = 50
MAX_COMPACTION_CACHE = 64
MAX_COMPACTION_CACHE_BYTES = 2 * 1024 * 1024
MAX_COMPACTION_DETAILS = 30
MAX_COMPACTION_DETAILS_BYTES = 1 * 1024 * 1024
MAX_COMPACTION_SUMMARY_PREVIEW_BYTES = 16 * 1024
SSE_KEEPALIVE_INTERVAL_SECONDS = 15.0
_MIN_TOKEN_SCALE = 0.78


def _task_state_and_error(task) -> tuple[str, str]:
    t_lock = getattr(task, "lock", None)
    if t_lock is not None:
        with t_lock:
            return str(getattr(task, "state", "")), str(getattr(task, "error", "") or "")
    return str(getattr(task, "state", "")), str(getattr(task, "error", "") or "")


def _task_state(task) -> str:
    return _task_state_and_error(task)[0]


def _set_task_cancel_hook(task, hook) -> None:
    t_lock = getattr(task, "lock", None)
    if t_lock is not None:
        with t_lock:
            task.cancel_hook = hook
    else:
        task.cancel_hook = hook
_MAX_TOKEN_SCALE = 2.5
_ENDPOINT_BY_KIND = {
    "chat": "/v1/chat/completions",
    "responses": "/v1/responses",
    "compact": "/v1/responses/compact",
    "messages": "/v1/messages",
}
_STRATA_NATIVE_DIALECTS = frozenset({"responses", "messages"})


def _matches_colabone_api_key(
    api_key: str,
    *,
    authorization: str = "",
    x_api_key: str = "",
) -> bool:
    if not api_key:
        return False
    has_auth = bool(authorization)
    has_xkey = bool(x_api_key)
    if not has_auth and not has_xkey:
        return False
    scheme, sep, token = authorization.partition(" ")
    auth_ok = (
        sep == " "
        and scheme.lower() == "bearer"
        and hmac.compare_digest(token.encode("utf-8"), api_key.encode("utf-8"))
    )
    xkey_ok = hmac.compare_digest(
        x_api_key.encode("utf-8"), api_key.encode("utf-8")
    )
    if has_auth and has_xkey:
        return auth_ok and xkey_ok
    return auth_ok if has_auth else xkey_ok


_DOUBLED_POST_PREFIXES = (
    "/v1/chat/completions",
    "/chat/completions",
    "/v1/responses",
    "/responses",
    "/v1/messages",
    "/messages",
    "/backend-api/codex/responses",
)
_DOUBLED_POST_SUFFIXES = frozenset(
    {
        "/v1/chat/completions",
        "/chat/completions",
        "/v1/responses",
        "/responses",
        "/v1/responses/compact",
        "/responses/compact",
        "/v1/messages",
        "/messages",
        "/v1/messages/count_tokens",
        "/messages/count_tokens",
    }
)


def _normalize_public_api_path(method: str, path: str) -> str:
    """Normalize common client base_url mistakes (trailing slash, `/v1/v1/...`, doubled POST endpoint)."""
    if not path:
        return "/"
    norm = path
    while len(norm) > 1 and norm.endswith("/"):
        norm = norm[:-1]
    while norm == "/v1/v1" or norm.startswith("/v1/v1/"):
        norm = norm[3:]
    if norm.startswith("/backend-api/codex/v1/"):
        norm = "/backend-api/codex" + norm[len("/backend-api/codex/v1") :]
    if method == "POST":
        for prefix in _DOUBLED_POST_PREFIXES:
            if norm.startswith(prefix + "/"):
                suffix = norm[len(prefix) :]
                while suffix == "/v1/v1" or suffix.startswith("/v1/v1/"):
                    suffix = suffix[3:]
                if suffix in _DOUBLED_POST_SUFFIXES:
                    norm = suffix
                    break
    return norm or "/"


def _is_anthropic_path(path: str) -> bool:
    return path in (
        "/v1/messages",
        "/messages",
        "/v1/messages/count_tokens",
        "/messages/count_tokens",
    ) or path.startswith("/v1/messages/") or path.startswith("/messages/")


def _anthropic_error_type(status_code: int, fallback: str = "api_error") -> str:
    if status_code == 401:
        return "authentication_error"
    if status_code in (400, 408, 413, 422):
        return "invalid_request_error"
    if status_code == 404:
        return "not_found_error"
    if status_code == 429:
        return "rate_limit_error"
    if status_code in (409, 503, 529):
        return "overloaded_error"
    if fallback in (
        "invalid_request_error",
        "authentication_error",
        "permission_error",
        "not_found_error",
        "rate_limit_error",
        "api_error",
        "overloaded_error",
    ):
        return fallback
    return "api_error"


def _payload_has_strong_anthropic_signals(raw: dict[str, Any], headers: Any) -> bool:
    if headers is not None:
        if headers.get("anthropic-version") or headers.get("anthropic-beta"):
            return True
    if any(k in raw for k in ("system", "output_config", "stop_sequences")):
        return True
    tools = raw.get("tools")
    if isinstance(tools, list):
        for tool in tools:
            if isinstance(tool, dict) and "input_schema" in tool:
                return True
    tool_choice = raw.get("tool_choice")
    if isinstance(tool_choice, dict):
        tc_type = str(tool_choice.get("type") or "").strip().lower()
        if tc_type in ("auto", "any", "tool"):
            return True
    messages = raw.get("messages")
    if isinstance(messages, list):
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") in (
                        "tool_use",
                        "tool_result",
                        "thinking",
                        "redacted_thinking",
                        "tool_reference",
                    ):
                        return True
    return False


def _payload_has_anthropic_thinking_dict(raw: dict[str, Any]) -> bool:
    thinking = raw.get("thinking")
    return isinstance(thinking, dict) and str(thinking.get("type") or "").strip().lower() in (
        "enabled",
        "adaptive",
        "disabled",
    )


def _payload_has_openai_chat_only_signals(raw: dict[str, Any]) -> bool:
    if any(
        k in raw
        for k in (
            "max_completion_tokens",
            "n",
            "stream_options",
            "response_format",
            "reasoning_effort",
            "parallel_tool_calls",
            "frequency_penalty",
            "presence_penalty",
            "logprobs",
        )
    ):
        return True
    tools = raw.get("tools")
    if isinstance(tools, list):
        for tool in tools:
            if (
                isinstance(tool, dict)
                and tool.get("type") == "function"
                and isinstance(tool.get("function"), dict)
            ):
                return True
    messages = raw.get("messages")
    if isinstance(messages, list):
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            if msg.get("role") in ("system", "developer", "tool"):
                return True
            if "tool_calls" in msg or "tool_call_id" in msg:
                return True
    return False


def _resolve_request_dialect(
    default_dialect: str,
    request: Request,
    raw: Any,
) -> str:
    """Auto-detect whether the client sent OpenAI Chat, OpenAI Responses, or Anthropic Messages."""
    if not isinstance(raw, dict):
        return default_dialect if default_dialect != "auto" else "chat"
    has_input = "input" in raw or "previous_response_id" in raw
    has_messages = "messages" in raw
    has_strong_anthropic = _payload_has_strong_anthropic_signals(raw, request.headers)
    has_openai_chat_only = _payload_has_openai_chat_only_signals(raw)

    if default_dialect == "chat":
        if not has_messages and has_input:
            return "responses"
        if has_messages and has_strong_anthropic and not has_openai_chat_only:
            return "messages"
        return "chat"

    if default_dialect == "responses":
        if not has_input and has_messages:
            if has_strong_anthropic and not has_openai_chat_only:
                return "messages"
            return "chat"
        return "responses"

    if default_dialect == "messages":
        if not has_messages and has_input:
            return "responses"
        if has_messages and has_openai_chat_only and not has_strong_anthropic:
            return "chat"
        return "messages"

    # default_dialect == "auto" (POST / or POST /v1)
    if has_input:
        return "responses"
    if has_messages:
        if (has_strong_anthropic or _payload_has_anthropic_thinking_dict(raw)) and not has_openai_chat_only:
            return "messages"
        if (
            not has_openai_chat_only
            and bool(request.headers.get("x-api-key"))
            and not bool(request.headers.get("authorization"))
        ):
            return "messages"
        return "chat"
    if has_strong_anthropic:
        return "messages"
    if "instructions" in raw or "max_output_tokens" in raw:
        return "responses"
    return "chat"


def _rewrite_responses_event_model(
    ev_obj: dict[str, Any], public_model: str
) -> dict[str, Any]:
    resp = ev_obj.get("response")
    if isinstance(resp, dict) and resp.get("model") != public_model:
        patched = dict(ev_obj)
        patched_resp = dict(resp)
        patched_resp["model"] = public_model
        patched["response"] = patched_resp
        return patched
    return ev_obj


def _extract_responses_event_delta(ev_obj: dict[str, Any]) -> str:
    ev_type = str(ev_obj.get("type") or "")
    if ev_type in (
        "response.output_text.delta",
        "response.reasoning_text.delta",
        "response.reasoning_summary_text.delta",
        "response.function_call_arguments.delta",
        "response.custom_tool_call_input.delta",
    ):
        delta = ev_obj.get("delta")
        if isinstance(delta, str):
            return delta
    return ""


def _extract_anthropic_event_delta_and_usage(
    ev_obj: dict[str, Any],
) -> tuple[str, int | None, int | None, str | None]:
    ev_type = str(ev_obj.get("type") or "")
    delta_text = ""
    p_tok: int | None = None
    c_tok: int | None = None
    finish: str | None = None
    if ev_type == "message_start":
        msg = ev_obj.get("message")
        if isinstance(msg, dict):
            p_tok, raw_c = _extract_usage(msg)
            c_tok = raw_c if isinstance(raw_c, int) and raw_c > 0 else None
    elif ev_type == "content_block_delta":
        delta = ev_obj.get("delta")
        if isinstance(delta, dict):
            for key in ("text", "thinking", "partial_json"):
                val = delta.get(key)
                if isinstance(val, str) and val:
                    delta_text = val
                    break
    elif ev_type == "message_delta":
        p_tok, c_tok = _extract_usage(ev_obj)
        delta = ev_obj.get("delta")
        if isinstance(delta, dict) and isinstance(delta.get("stop_reason"), str):
            finish = delta["stop_reason"]
    return delta_text, p_tok, c_tok, finish


def _extract_native_completion_text(resp_obj: Any) -> str:
    """Extract emitted text/arguments from a Responses or Anthropic JSON object for fallback token estimation."""
    if not isinstance(resp_obj, dict):
        return ""
    parts: list[str] = []
    # OpenAI Responses `output` list
    for item in resp_obj.get("output") or ():
        if not isinstance(item, dict):
            continue
        for key in ("arguments", "input"):
            val = item.get(key)
            if isinstance(val, str) and val:
                parts.append(val)
            elif isinstance(val, dict):
                parts.append(json.dumps(val, ensure_ascii=False))
        for list_key in ("content", "summary"):
            for part in item.get(list_key) or ():
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    parts.append(part["text"])
    # Anthropic Messages `content` list
    for block in resp_obj.get("content") or ():
        if not isinstance(block, dict):
            continue
        for key in ("text", "thinking"):
            val = block.get(key)
            if isinstance(val, str) and val:
                parts.append(val)
        if block.get("type") == "tool_use" and isinstance(block.get("input"), dict):
            parts.append(json.dumps(block["input"], ensure_ascii=False))
    return "".join(parts)
_CTX_EXCEEDED_RE = re.compile(
    r"(\d+)\s*tokens?[^\d]{0,80}?(?:context\s*(?:size|length|window)|limit|n_ctx)[^\d]{0,40}?(\d+)",
    re.IGNORECASE,
)


class _ColabOnePublicClientError(RuntimeError):
    """Fixed, safe client-facing error raised intentionally by the public API gateway."""


class ColabOneEngineError(RuntimeError):
    """Structured upstream inference-engine error mapped to OpenAI-compatible wire codes."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        error_code: str = "server_error",
        error_type: str = "api_error",
        param: str | None = None,
        prompt_tokens: int | None = None,
        context_length: int | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.error_type = error_type
        self.param = param
        self.prompt_tokens = prompt_tokens
        self.context_length = context_length

    def to_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "status_code": self.status_code,
            "code": self.error_code,
            "type": self.error_type,
            "message": self.message,
        }
        if self.param:
            info["param"] = self.param
        return info


def _parse_compaction_mode_header(raw_value: str | None) -> str | None:
    """Parse X-ColabOne-Auto-Compact header into an optional per-request override mode.

    Returns ``None`` when omitted/blank (deferring to the gateway's configured policy), or
    one of ``"auto"``, ``"prune_only"``, ``"off"``.
    """
    if not isinstance(raw_value, str):
        return None
    cleaned = raw_value.strip().lower()
    if not cleaned:
        return None
    if cleaned in ("0", "false", "off", "no", "none", "disabled"):
        return "off"
    if cleaned in ("prune", "prune_only", "prune-only", "mask", "mask_only"):
        return "prune_only"
    if cleaned in ("1", "true", "on", "yes", "auto", "enabled"):
        return "auto"
    return None


def _parse_auto_compact_header(raw_value: str | None) -> bool:
    return _parse_compaction_mode_header(raw_value) != "off"


def _parse_llama_error(
    status_code: int,
    raw_body: bytes | str,
    *,
    default_ctx: int | None = None,
    param: str = "input",
) -> ColabOneEngineError:
    text = (
        raw_body.decode("utf-8", errors="replace")
        if isinstance(raw_body, (bytes, bytearray))
        else str(raw_body or "")
    ).strip()
    err_obj: dict[str, Any] = {}
    if text:
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                inner = parsed.get("error")
                err_obj = inner if isinstance(inner, dict) else parsed
        except ValueError:
            err_obj = {}

    raw_msg = str(err_obj.get("message") or text[:400]).strip()
    raw_type = str(err_obj.get("type") or "").strip().lower()
    raw_code = str(err_obj.get("code") or "").strip().lower()
    low_msg = raw_msg.lower()

    is_ctx_overflow = (
        raw_type == "exceed_context_size_error"
        or raw_code == "context_length_exceeded"
        or "exceeds the available context size" in low_msg
        or "exceed_context_size" in low_msg
        or "context_length_exceeded" in low_msg
        or "maximum context length" in low_msg
        or "maximum model length" in low_msg
        or "max_model_len" in low_msg
        or "exceeds context window" in low_msg
        or "exceeds max context" in low_msg
        or "prompt is too long" in low_msg
        or "input length exceeds" in low_msg
    )

    if is_ctx_overflow:
        n_prompt = _nonneg_int(err_obj.get("n_prompt_tokens"))
        n_ctx = _nonneg_int(err_obj.get("n_ctx"))
        if n_prompt is None or n_ctx is None:
            match = _CTX_EXCEEDED_RE.search(raw_msg)
            if match:
                if n_prompt is None:
                    n_prompt = int(match.group(1))
                if n_ctx is None:
                    n_ctx = int(match.group(2))
        if n_ctx is None and isinstance(default_ctx, int) and default_ctx > 0:
            n_ctx = default_ctx
        if n_prompt is not None and n_ctx is not None:
            msg = f"输入上下文过长（{n_prompt} tokens），超过当前模型上下文上限（{n_ctx} tokens）"
        elif n_ctx is not None:
            msg = f"输入上下文超过当前模型上限（{n_ctx} tokens）"
        else:
            msg = "输入上下文超过当前模型上限"
        return ColabOneEngineError(
            msg,
            status_code=400,
            error_code="context_length_exceeded",
            error_type="invalid_request_error",
            param=param,
            prompt_tokens=n_prompt,
            context_length=n_ctx,
        )

    return ColabOneEngineError(
        f"推理引擎返回 HTTP {status_code}",
        status_code=502,
        error_code="server_error",
        error_type="api_error",
    )


_HIGH_REASONING_EFFORTS = frozenset({"high", "xhigh", "ultra", "max", "persistent"})


def _compute_target_input_budget(
    ctx_tokens: int,
    max_tokens_opt: Any = None,
    *,
    reasoning_effort: str | None = None,
    extra_reserve: int = 0,
    trigger_pct: int | None = None,
) -> int:
    """Compute safe prompt token ceiling leaving ample headroom for reasoning/tool output and Jinja framing."""
    is_high_reasoning = colabone_is_high_reasoning_effort(reasoning_effort)
    output_reserve = (
        min(max(512, ctx_tokens // 4), 28672)
        if is_high_reasoning
        else min(max(512, ctx_tokens // 5), 24576)
    )
    if (
        isinstance(max_tokens_opt, int)
        and not isinstance(max_tokens_opt, bool)
        and 1 <= max_tokens_opt < output_reserve
    ):
        output_reserve = max(256, max_tokens_opt + 128)
    # Apply learned KV-exhaustion boost AFTER base/explicit cap so recovery pressure is never wiped out.
    if isinstance(extra_reserve, int) and extra_reserve > 0:
        output_reserve = min(max(output_reserve, ctx_tokens // 2), output_reserve + extra_reserve)
    # Also keep ~4% margin for tokenizer & chat-template differences.
    framing_margin = max(128, min(6144, ctx_tokens // 25))
    raw_budget = ctx_tokens - output_reserve - framing_margin
    if ctx_tokens >= 1024:
        safe_ceiling = max(256, min(ctx_tokens - 256, max(ctx_tokens // 3, raw_budget)))
    else:
        safe_ceiling = max(256, raw_budget)
    if isinstance(trigger_pct, int) and not isinstance(trigger_pct, bool):
        clamped_pct = max(55, min(90, trigger_pct))
        watermark = max(256, int(ctx_tokens * (clamped_pct / 100.0)))
        effective_ceiling = safe_ceiling
        # When the operator explicitly raises the trigger watermark above 75% (80-90%) under
        # standard reasoning effort with no learned KV-exhaustion boost, allow the watermark up
        # to a hard framing + minimum-generation safety cap (~91-92% of ctx) so 80%/85%/90% are
        # distinct, active settings rather than clamped flat at the 76% default ceiling.
        if (
            clamped_pct > 75
            and not is_high_reasoning
            and not (isinstance(extra_reserve, int) and extra_reserve > 0)
        ):
            min_gen_reserve = max(256, min(4096, ctx_tokens // 16))
            min_framing = max(128, min(2048, ctx_tokens // 50))
            high_raw = ctx_tokens - min_gen_reserve - min_framing
            high_ceiling = (
                max(256, min(ctx_tokens - 256, high_raw))
                if ctx_tokens >= 1024
                else max(256, high_raw)
            )
            effective_ceiling = max(safe_ceiling, high_ceiling)
        return min(effective_ceiling, watermark)
    return safe_ceiling


def _clamp_upstream_max_tokens(payload: dict[str, Any], ctx_tokens: int) -> int | None:
    """Record explicit client max_tokens and clamp oversized values so llama-server never rejects them."""
    raw_max = payload.get("max_tokens")
    if not isinstance(raw_max, int) or isinstance(raw_max, bool) or raw_max < 1:
        return None
    if raw_max >= ctx_tokens:
        payload["max_tokens"] = max(256, ctx_tokens - 256)
    return raw_max


def _extract_choice_finish_reason(obj: Any) -> str | None:
    if not isinstance(obj, dict):
        return None
    choices = obj.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return None
    reason = choices[0].get("finish_reason")
    return reason if isinstance(reason, str) and reason else None


def _is_context_exhausted_length_stop(
    finish_reason: str | None,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    ctx_tokens: int,
    explicit_max_tokens: int | None,
) -> bool:
    """Return True when llama-server hit finish_reason='length' due to KV-cache exhaustion, not a client cap."""
    if finish_reason != "length":
        return False
    if not isinstance(prompt_tokens, int) or not isinstance(completion_tokens, int):
        return False
    if explicit_max_tokens is not None and completion_tokens >= max(1, explicit_max_tokens - 16):
        return False
    return (prompt_tokens + completion_tokens) >= max(256, ctx_tokens - 64)


def _serialize_payload_for_tokenize(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
) -> tuple[str, int]:
    """Flatten chat messages + tools for an optional cold-start llama-server /tokenize probe."""
    parts: list[str] = []
    framing = 12
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        framing += 8
        content = msg.get("content")
        if isinstance(content, str) and content:
            parts.append(content)
        reasoning = msg.get("reasoning_content")
        if isinstance(reasoning, str) and reasoning:
            parts.append(reasoning)
        name = msg.get("name")
        if isinstance(name, str) and name:
            parts.append(name)
            framing += 2
        tool_call_id = msg.get("tool_call_id")
        if isinstance(tool_call_id, str) and tool_call_id:
            parts.append(tool_call_id)
            framing += 2
        tool_calls = msg.get("tool_calls")
        if isinstance(tool_calls, list):
            for tc in tool_calls:
                if not isinstance(tc, dict):
                    continue
                framing += 12
                fn = tc.get("function") or {}
                if isinstance(fn, dict):
                    if isinstance(fn.get("name"), str) and fn["name"]:
                        parts.append(fn["name"])
                    args = fn.get("arguments")
                    if isinstance(args, str) and args:
                        parts.append(args)
    if tools:
        framing += 32
        parts.append(json.dumps(tools, ensure_ascii=False, separators=(",", ":")))
    return "\n".join(parts), framing


def _compute_reactive_tight_budget(
    real_ctx: int,
    cur_est_prompt: int,
    real_prompt_tokens: int | None,
    max_tokens_opt: Any = None,
    *,
    reasoning_effort: str | None = None,
) -> int:
    """Compute a strictly tighter estimator-space budget after an engine context-overflow 400.

    Calibrates against llama-server's reported ``n_prompt_tokens`` when available so that
    tokenizer underestimation never causes reactive retry to no-op.
    """
    safe_real = min(
        int(real_ctx * 0.72),
        _compute_target_input_budget(
            real_ctx, max_tokens_opt, reasoning_effort=reasoning_effort
        ),
    )
    candidates = [safe_real]
    if cur_est_prompt > 0:
        candidates.append(int(cur_est_prompt * 0.65))
        if isinstance(real_prompt_tokens, int) and real_prompt_tokens > 0:
            calibrated = int(safe_real * (cur_est_prompt / real_prompt_tokens) * 0.90)
            candidates.append(calibrated)
    return max(256, min(candidates))


def _compute_prune_fit_budget(
    ctx_tokens: int,
    scale: float,
    min_budget: int,
    *,
    est_prompt: int | None = None,
    real_prompt: int | None = None,
) -> int:
    """Compute calibrated estimator-space ceiling that safely fits inside ctx_tokens for prune_only."""
    effective_scale = max(_MIN_TOKEN_SCALE, float(scale or 1.0))
    if (
        isinstance(est_prompt, int)
        and est_prompt > 0
        and isinstance(real_prompt, int)
        and real_prompt > 0
    ):
        effective_scale = max(effective_scale, real_prompt / est_prompt)
    headroom = max(256, min(2048, ctx_tokens // 8))
    fit_real = max(256, ctx_tokens - headroom)
    return max(min_budget, int(fit_real / effective_scale))


def _positive_float(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    if f != f or f <= 0 or f == float("inf"):
        return None
    return f


def _nonneg_int(val: Any) -> int | None:
    if isinstance(val, bool) or not isinstance(val, int):
        return None
    return val if val >= 0 else None


def _extract_timings(obj: Any) -> dict[str, Any]:
    if not isinstance(obj, dict):
        return {}
    raw = obj.get("timings")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for key in ("predicted_n", "prompt_n", "cache_n"):
        v = _nonneg_int(raw.get(key))
        if v is not None:
            out[key] = v
    for key in ("predicted_ms", "predicted_per_second", "prompt_ms", "prompt_per_second"):
        v = _positive_float(raw.get(key))
        if v is not None:
            out[key] = v
    return out


def _extract_seppia_stats_timings(
    data: Any,
    *,
    expected_prompt_tokens: int | None = None,
    expected_completion_tokens: int | None = None,
) -> dict[str, Any]:
    """Translate Seppia's native ``GET /v1/stats`` ``last_request`` block into gateway timings."""
    if not isinstance(data, dict):
        return {}
    last = data.get("last_request")
    if not isinstance(last, dict):
        return {}
    stat_prompt = _nonneg_int(last.get("prompt_tokens"))
    stat_gen = _nonneg_int(last.get("generated_tokens"))
    if expected_prompt_tokens is not None and expected_prompt_tokens > 0:
        if stat_prompt is None or abs(stat_prompt - expected_prompt_tokens) > 2:
            return {}
    if expected_completion_tokens is not None and expected_completion_tokens > 0:
        if stat_gen is None or abs(stat_gen - expected_completion_tokens) > 2:
            return {}

    out: dict[str, Any] = {}
    reused = _nonneg_int(last.get("reused_tokens"))
    if reused is not None:
        out["cache_n"] = reused
    if stat_prompt is not None:
        out["prompt_n"] = max(0, stat_prompt - (reused or 0))
    if stat_gen is not None:
        out["predicted_n"] = stat_gen
    prefill_s = _positive_float(last.get("prefill_s"))
    if prefill_s is not None:
        out["prompt_ms"] = prefill_s * 1000.0
    prefill_tok_s = _positive_float(last.get("prefill_tok_s"))
    if prefill_tok_s is not None:
        out["prompt_per_second"] = prefill_tok_s
    decode_s = _positive_float(last.get("decode_s"))
    if decode_s is not None:
        out["predicted_ms"] = decode_s * 1000.0
    decode_tok_s = _positive_float(last.get("decode_tok_s"))
    if decode_tok_s is not None:
        out["predicted_per_second"] = decode_tok_s
    ttft_s = _positive_float(last.get("ttft_s"))
    if ttft_s is not None:
        out["ttft_ms"] = ttft_s * 1000.0
    spec_tpr = _positive_float(last.get("spec_tokens_per_round"))
    if spec_tpr is not None:
        out["spec_tokens_per_round"] = spec_tpr
    if not any(
        k in out
        for k in (
            "prompt_per_second",
            "predicted_per_second",
            "prompt_ms",
            "predicted_ms",
            "ttft_ms",
        )
    ):
        return {}
    return out


def _authoritative_prompt_tokens(
    usage_prompt_tokens: int | None,
    timings: dict[str, Any] | None,
) -> tuple[int | None, bool]:
    """Return ``(prompt_tokens, allow_downward_calibration)``.

    ``usage.prompt_tokens`` (and ``timings.cache_n + timings.prompt_n`` when both are
    reported) reflects the full prompt length and is safe for bidirectional calibration.
    Bare ``timings.prompt_n`` excludes KV-cached prefix tokens, so it may only protect
    upward and must never drag calibration below 1.0.
    """
    usage_prompt = _nonneg_int(usage_prompt_tokens)
    if usage_prompt is not None:
        return usage_prompt, True
    if isinstance(timings, dict):
        prompt_n = _nonneg_int(timings.get("prompt_n"))
        cache_n = _nonneg_int(timings.get("cache_n"))
        if prompt_n is not None and cache_n is not None:
            return cache_n + prompt_n, True
        if prompt_n is not None:
            return prompt_n, False
    return None, False


def _extract_usage(obj: Any) -> tuple[int | None, int | None]:
    if not isinstance(obj, dict):
        return None, None
    usage = obj.get("usage")
    if not isinstance(usage, dict):
        return None, None
    prompt_tok = _nonneg_int(usage.get("prompt_tokens"))
    if prompt_tok is None:
        prompt_tok = _nonneg_int(usage.get("input_tokens"))
    comp_tok = _nonneg_int(usage.get("completion_tokens"))
    if comp_tok is None:
        comp_tok = _nonneg_int(usage.get("output_tokens"))
    return prompt_tok, comp_tok


def _extract_delta_text(chunk: Any) -> str:
    if not isinstance(chunk, dict):
        return ""
    choices = chunk.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return ""
    delta = choices[0].get("delta") or {}
    if not isinstance(delta, dict):
        return ""
    parts: list[str] = []
    for key in ("content", "reasoning_content", "reasoning"):
        text = delta.get(key)
        if isinstance(text, str) and text:
            parts.append(text)
    for tc in delta.get("tool_calls") or []:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        if isinstance(fn, dict):
            for key in ("name", "arguments"):
                text = fn.get(key)
                if isinstance(text, str) and text:
                    parts.append(text)
    return "".join(parts)


def _extract_completion_text(resp_json: Any) -> str:
    if not isinstance(resp_json, dict):
        return ""
    choices = resp_json.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return ""
    msg = choices[0].get("message") or {}
    if not isinstance(msg, dict):
        return ""
    parts: list[str] = []
    for key in ("content", "reasoning_content", "reasoning"):
        text = msg.get(key)
        if isinstance(text, str) and text:
            parts.append(text)
    for tc in msg.get("tool_calls") or []:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        if isinstance(fn, dict):
            for key in ("name", "arguments"):
                text = fn.get(key)
                if isinstance(text, str) and text:
                    parts.append(text)
    return "".join(parts)


def _compute_token_speed(
    completion_tokens: int | None,
    elapsed_sec: float,
    first_token_elapsed_sec: float | None = None,
    timings: dict[str, Any] | None = None,
) -> float | None:
    if timings:
        pps = _positive_float(timings.get("predicted_per_second"))
        if pps is not None:
            return round(pps, 2)
        pn = _nonneg_int(timings.get("predicted_n"))
        pms = _positive_float(timings.get("predicted_ms"))
        if pn and pms:
            return round(pn / (pms / 1000.0), 2)
    if completion_tokens is None or completion_tokens <= 0:
        return None
    if first_token_elapsed_sec is not None:
        decode_sec = elapsed_sec - first_token_elapsed_sec
        if completion_tokens > 1 and decode_sec >= 0.01:
            return round((completion_tokens - 1) / decode_sec, 2)
    if elapsed_sec >= 0:
        return round(completion_tokens / max(elapsed_sec, 0.001), 2)
    return None


def _format_duration_label(duration_ms: int) -> str:
    if duration_ms < 1000:
        return f"{max(0, duration_ms)}ms"
    return f"{duration_ms / 1000.0:.2f}s"


def _format_request_finish_log(rec: dict[str, Any]) -> str:
    seq = rec.get("seq", 0)
    state = rec.get("state")
    duration = _format_duration_label(int(rec.get("duration_ms") or 0))
    if state == "completed":
        parts = [f"API 请求 #{seq} 完成"]
        tps = rec.get("tokens_per_second")
        if isinstance(tps, (int, float)) and tps > 0:
            prefix = "≈" if rec.get("estimated") else ""
            parts.append(f"{prefix}{tps:.1f} tokens/s")
        comp = rec.get("completion_tokens")
        if isinstance(comp, int) and comp > 0:
            parts.append(f"输出 {comp} tokens")
        if rec.get("compacted"):
            orig_in = rec.get("original_prompt_tokens")
            after_in = (
                rec.get("compacted_prompt_tokens")
                if rec.get("kind") == "compact"
                else rec.get("prompt_tokens")
            )
            if (
                isinstance(orig_in, int)
                and isinstance(after_in, int)
                and orig_in > 0
                and after_in > 0
                and orig_in > after_in
            ):
                if rec.get("kind") == "compact":
                    parts.append(f"压缩 {orig_in} 至 {after_in} tokens")
                else:
                    parts.append(f"自动压缩 {orig_in} 至 {after_in} tokens")
        ttft = rec.get("ttft_ms")
        if isinstance(ttft, int) and ttft >= 0:
            parts.append(f"首字 {_format_duration_label(ttft)}")
        parts.append(f"耗时 {duration}")
        return " · ".join(parts)
    if state == "cancelled":
        return f"API 请求 #{seq} 已取消 · 耗时 {duration}"
    err = str(rec.get("error") or "").strip()[:120]
    suffix = f" · {err}" if err else ""
    return f"API 请求 #{seq} 失败 · 耗时 {duration}{suffix}"


class ColabOneChatRequest(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)
    model: str
    messages: list[dict[str, Any]]
    stream: bool = False


class ColabOnePublicGateway:
    def __init__(self, runtime):
        self.runtime = runtime
        self.enabled, self.key = False, ""
        self._retired_keys: list[str] = []
        self._active_http_handlers: int = 0
        self.phase, self.mode, self.url, self.error = "stopped", "named", "", ""
        self.instance = secrets.token_hex(16)
        self.checked_at = 0
        self.logs, self.log_seq = deque(maxlen=100), 0
        self.request_history: deque[dict[str, Any]] = deque(maxlen=MAX_REQUEST_HISTORY)
        self.jobs = {}
        self.responses: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.compaction_cache: OrderedDict[str, str] = OrderedDict()
        self.compaction_records: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.compaction_policy: dict[str, Any] = normalize_colabone_compaction_policy(
            {
                "mode": COLABONE_DEFAULT_COMPACTION_MODE,
                "trigger_pct": COLABONE_DEFAULT_COMPACTION_TRIGGER_PCT,
            }
        )
        self.reasoning_policy: dict[str, Any] = normalize_colabone_reasoning_policy(
            {
                "default_effort": COLABONE_DEFAULT_REASONING_EFFORT_MODE,
                "override_client": COLABONE_DEFAULT_REASONING_EFFORT_OVERRIDE,
            }
        )
        self.compaction_stats: dict[str, int] = {
            "total": 0,
            "cache_hits": 0,
            "saved_tokens_total": 0,
        }
        self._token_scale_by_model: dict[str, float] = {}
        self._output_reserve_boost_by_model: dict[str, int] = {}
        self._unsupported_native_dialects: set[tuple[str, int | None, str, str]] = set()
        self._reasoning_profile_cache: dict[tuple[str, str, int | None, str], dict[str, Any]] = {}
        self._reasoning_props_retry_at: dict[tuple[str, str, int | None, str], float] = {}
        self.completed, self.failed, self.total = 0, 0, 0
        self.last_request = 0
        self.max_queue_size: int = COLABONE_PUBLIC_API_MAX_QUEUE
        self.queue_timeout_seconds: float = COLABONE_PUBLIC_API_QUEUE_TIMEOUT_SECONDS
        self.lock = threading.RLock()
        self.control_lock = threading.Lock()
        self._sched_lock = threading.Lock()
        self._sched_cond = threading.Condition(self._sched_lock)
        self._sched_gen: int = 0
        self._active_slots: dict[str, dict[str, Any]] = {}
        self._wait_queue: deque[dict[str, Any]] = deque()
        self.tunnel = ColabOneTunnel(self)
        self.server = None
        self.server_thread = None

    def notify_scheduler(self) -> None:
        with self._sched_cond:
            self._sched_gen += 1
            self._sched_cond.notify_all()

    def _queue_position_map(self) -> dict[str, int]:
        with self._sched_lock:
            out: dict[str, int] = {}
            for idx, entry in enumerate(self._wait_queue, 1):
                tid = entry.get("task_id")
                if tid:
                    out[str(tid)] = idx
            return out

    def _active_kv_tokens_est(self) -> int:
        with self._sched_lock:
            return sum(int(entry.get("est_tokens") or 0) for entry in self._active_slots.values())

    def _scheduler_limits_locked(self, internal_model: str = "") -> tuple[int, int, bool]:
        """Compute `(max_parallel_slots, kv_pool_tokens, enforce_kv_budget)` under `runtime.lock`."""
        eng = getattr(self.runtime, "active_llm_engine", None) or {}
        opts = getattr(self.runtime, "active_options", None) or {}
        raw_slots = eng.get("parallel_slots")
        if isinstance(raw_slots, int) and raw_slots >= 1:
            max_slots = min(64, raw_slots)
        else:
            opt_slots = opts.get("parallel_slots")
            max_slots = max(1, min(64, int(opt_slots))) if isinstance(opt_slots, int) and opt_slots >= 1 else 1
        target_model = internal_model or getattr(self.runtime, "loaded", None) or ""
        ctx_tokens = self._active_context_length(target_model)
        raw_pool = eng.get("kv_pool_tokens")
        base_kv_pool = (
            max(ctx_tokens, int(raw_pool))
            if isinstance(raw_pool, int) and raw_pool >= 512
            else ctx_tokens
        )
        engine_id = str(eng.get("id") or "").strip().lower()
        kv_per_slot_dedicated = bool(eng.get("kv_per_slot_dedicated", False))
        # DeepSeek-V4 / V4.1 on llama.cpp allocates an independent `ctx_tokens` KV stream per
        # parallel slot (not a shared unified pool), so concurrent long prompts must NOT be
        # artificially queued against a single-slot KV token budget.
        kv_pool_tokens = (
            base_kv_pool * max_slots
            if (kv_per_slot_dedicated and max_slots > 1)
            else base_kv_pool
        )
        enforce_kv_budget = (
            engine_id == "llama_cpp" and max_slots > 1 and not kv_per_slot_dedicated
        )
        return max_slots, kv_pool_tokens, enforce_kv_budget

    def _scheduler_limits_snapshot(self, internal_model: str = "") -> tuple[int, int, bool]:
        with self.runtime.lock:
            return self._scheduler_limits_locked(internal_model)

    @staticmethod
    def _estimate_slot_kv_tokens(est_prompt_tokens: int, kv_pool_tokens: int) -> int:
        prompt = max(64, int(est_prompt_tokens or 0))
        gen_cushion = min(2048, max(512, int(kv_pool_tokens) // 16))
        return min(max(512, int(kv_pool_tokens)), prompt + gen_cushion)

    def _can_admit_locked(
        self,
        est_tokens: int,
        max_slots: int,
        kv_pool_tokens: int,
        enforce_kv_budget: bool,
    ) -> bool:
        active_count = len(self._active_slots)
        if active_count == 0:
            return True
        if active_count >= max_slots:
            return False
        if not enforce_kv_budget or kv_pool_tokens <= 0:
            return True
        active_kv = sum(int(e.get("est_tokens") or 0) for e in self._active_slots.values())
        budget_limit = max(512, int(kv_pool_tokens * 0.92))
        return (active_kv + max(64, int(est_tokens))) <= budget_limit

    def _reserve_slot_ticket(
        self,
        est_tokens: int,
        *,
        max_slots: int,
        kv_pool_tokens: int,
        enforce_kv_budget: bool,
    ) -> tuple[dict[str, Any], int]:
        now_mono = time.perf_counter()
        ticket: dict[str, Any] = {
            "id": secrets.token_hex(12),
            "task_id": "",
            "est_tokens": max(64, int(est_tokens)),
            "enqueued_mono": now_mono,
            "granted": False,
        }
        with self._sched_cond:
            if not self._wait_queue and self._can_admit_locked(
                ticket["est_tokens"], max_slots, kv_pool_tokens, enforce_kv_budget
            ):
                ticket["granted"] = True
                self._active_slots[ticket["id"]] = ticket
                return ticket, 0
            if len(self._wait_queue) >= self.max_queue_size:
                raise ColabOnePublicAPIError(
                    {
                        "status_code": 429,
                        "type": "rate_limit_error",
                        "code": "queue_full",
                        "message": f"请求排队已满（当前并发已满且等待队列达到上限 {self.max_queue_size}），请稍后重试",
                        "retry_after": 5,
                    }
                )
            self._wait_queue.append(ticket)
            return ticket, len(self._wait_queue)

    def _release_slot_ticket(self, ticket: dict[str, Any]) -> None:
        with self._sched_cond:
            self._active_slots.pop(ticket["id"], None)
            try:
                self._wait_queue.remove(ticket)
            except ValueError:
                pass
            self._sched_gen += 1
            self._sched_cond.notify_all()

    def _wait_for_slot_ticket(
        self,
        ticket: dict[str, Any],
        task,
        slot: dict[str, Any],
        internal_model: str,
    ) -> None:
        from server.runtime import ColabOneCancelledError

        def _record_wait_ms() -> int:
            wait_ms = max(
                0, int(round((time.perf_counter() - float(ticket["enqueued_mono"])) * 1000))
            )
            with self.lock:
                metric = slot.get("metric")
                if isinstance(metric, dict):
                    metric["queue_wait_ms"] = wait_ms
            return wait_ms

        _set_task_cancel_hook(task, self.notify_scheduler)
        try:
            while True:
                abort_kind = ""
                remaining = 0.25
                wait_gen = 0
                with self.runtime.lock, self.lock:
                    if task.cancel.is_set():
                        abort_kind = "cancelled"
                    elif (
                        not self.enabled
                        or self.runtime.quiescing
                        or self.runtime.resetting
                        or self.runtime.stopping.is_set()
                        or self.runtime.loaded != internal_model
                        or self.runtime.has_exclusive_busy()
                    ):
                        abort_kind = "model_busy"
                    else:
                        waited = time.perf_counter() - float(ticket["enqueued_mono"])
                        remaining = float(self.queue_timeout_seconds) - waited
                        if remaining <= 0:
                            abort_kind = "queue_timeout"
                        else:
                            max_slots, kv_pool_tokens, enforce_kv_budget = (
                                self._scheduler_limits_locked(internal_model)
                            )
                            promoted = False
                            with self._sched_cond:
                                if ticket.get("granted"):
                                    promoted = True
                                elif (
                                    self._wait_queue
                                    and self._wait_queue[0] is ticket
                                    and self._can_admit_locked(
                                        ticket["est_tokens"],
                                        max_slots,
                                        kv_pool_tokens,
                                        enforce_kv_budget,
                                    )
                                ):
                                    self._wait_queue.popleft()
                                    ticket["granted"] = True
                                    self._active_slots[ticket["id"]] = ticket
                                    self._sched_gen += 1
                                    self._sched_cond.notify_all()
                                    promoted = True
                                else:
                                    wait_gen = self._sched_gen
                            if promoted:
                                now_mono = time.perf_counter()
                                queue_wait_ms = max(
                                    0,
                                    int(round((now_mono - float(ticket["enqueued_mono"])) * 1000)),
                                )
                                if callable(getattr(task, "mark_running", None)):
                                    task.mark_running()
                                acc = slot.get("acc")
                                metric = slot.get("metric")
                                if isinstance(acc, dict):
                                    acc["started_mono"] = now_mono
                                if isinstance(metric, dict):
                                    metric["_started_mono"] = now_mono
                                    metric["state"] = "running"
                                    metric["queue_position"] = 0
                                    metric["queue_wait_ms"] = queue_wait_ms
                                return
                if abort_kind == "cancelled":
                    self._release_slot_ticket(ticket)
                    _record_wait_ms()
                    self._finalize_request(slot, state="cancelled", error="已取消")
                    raise ColabOneCancelledError("API 请求已取消")
                if abort_kind == "model_busy":
                    msg = "模型正在切换或实例繁忙，请稍后重试"
                    self._release_slot_ticket(ticket)
                    _record_wait_ms()
                    self._store_slot_payload(
                        slot,
                        "error_info",
                        {
                            "status_code": 409,
                            "type": "model_busy",
                            "code": "model_busy",
                            "message": msg,
                        },
                    )
                    self._finalize_request(slot, state="failed", error=msg)
                    raise RuntimeError(msg)
                if abort_kind == "queue_timeout":
                    msg = "请求排队等待超时，请稍后重试"
                    self._release_slot_ticket(ticket)
                    _record_wait_ms()
                    self._store_slot_payload(
                        slot,
                        "error_info",
                        {
                            "status_code": 429,
                            "type": "rate_limit_error",
                            "code": "queue_timeout",
                            "message": msg,
                            "retry_after": 5,
                        },
                    )
                    self._finalize_request(slot, state="failed", error=msg)
                    raise RuntimeError(msg)
                with self._sched_cond:
                    if self._sched_gen == wait_gen and not task.cancel.is_set():
                        self._sched_cond.wait(timeout=min(0.25, max(0.02, remaining)))
        finally:
            _set_task_cancel_hook(task, None)

    def _submit_scheduled_request(
        self,
        *,
        task_kind: str,
        model_req: str,
        slot: dict[str, Any],
        metric: dict[str, Any],
        est_prompt_tokens: int,
        inner_run,
        prepare_locked=None,
        acquire_handler: bool = False,
    ) -> tuple[str, str, str]:
        from server.runtime import ColabOneConflictError

        with self.runtime.lock, self.lock:
            internal_id, public_id = self.require_model(model_req)
            if not self.enabled or self.runtime.quiescing or self.runtime.stopping.is_set():
                raise ColabOneConflictError("API 服务已关闭或实例正在释放")
            if self.runtime.resetting:
                raise ColabOneConflictError("实例正在重置，请稍候")
            if self.runtime.has_exclusive_busy():
                raise ColabOneConflictError("请等待当前任务完成，或先停止它")
            self._ensure_job_capacity_locked()
            max_slots, kv_pool_tokens, enforce_kv_budget = self._scheduler_limits_locked(
                internal_id
            )
            ctx_tokens = self._active_context_length(internal_id)
            cal_scale = self._get_token_scale(self._calibration_key(internal_id, ctx_tokens))
            scaled_prompt_tokens = int(math.ceil(max(0, int(est_prompt_tokens or 0)) * cal_scale))
            req_kv_est = self._estimate_slot_kv_tokens(scaled_prompt_tokens, kv_pool_tokens)
            ticket, queue_pos = self._reserve_slot_ticket(
                req_kv_est,
                max_slots=max_slots,
                kv_pool_tokens=kv_pool_tokens,
                enforce_kv_budget=enforce_kv_budget,
            )
            try:
                slot["internal_model"] = internal_id
                slot["public_model"] = public_id
                slot["_ticket"] = ticket
                metric["model"] = public_id
                if queue_pos > 0:
                    metric["state"] = "queued"
                    metric["queue_position"] = queue_pos
                if callable(prepare_locked):
                    prepare_locked(internal_id, public_id)

                def scheduled_run(task):
                    try:
                        if not ticket.get("granted"):
                            self._wait_for_slot_ticket(ticket, task, slot, internal_id)
                        inner_run(task)
                    finally:
                        self._release_slot_ticket(ticket)

                result = self.runtime.submit(
                    task_kind,
                    internal_id,
                    scheduled_run,
                    initial_state="queued" if queue_pos > 0 else "running",
                )
                with self._sched_lock:
                    ticket["task_id"] = result["id"]
                try:
                    identity = self.register(result, slot, acquire_handler=acquire_handler)
                except BaseException:
                    orphan = self.runtime.tasks.get(result["id"])
                    if orphan is not None and callable(getattr(orphan, "request_cancel", None)):
                        orphan.request_cancel()
                    raise
            except BaseException:
                self._release_slot_ticket(ticket)
                raise
            return identity, internal_id, public_id

    def note(self, message, level="info"):
        with self.lock:
            self.log_seq += 1
            self.logs.append(
                {
                    "seq": self.log_seq,
                    "time": time.time(),
                    "message": message,
                    "level": level,
                }
            )

    def _serialize_request_history(
        self,
    ) -> tuple[list[dict[str, Any]], float | None, float | None, float | None]:
        now_mono = time.perf_counter()
        qpos_map = self._queue_position_map()
        recent: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        active_tps: float | None = None
        running_speeds: list[float] = []
        latest_completed_tps: float | None = None
        completed_speeds: list[float] = []

        def _append_record(rec: dict[str, Any]) -> None:
            nonlocal active_tps, latest_completed_tps
            item = {k: v for k, v in rec.items() if not k.startswith("_")}
            req_id = str(item.get("id") or "")
            if req_id:
                if req_id in seen_ids:
                    return
                seen_ids.add(req_id)
            item["has_compaction_detail"] = bool(
                req_id and req_id in self.compaction_records
            )
            if item["state"] == "queued":
                enqueued_mono = rec.get("_enqueued_mono")
                if isinstance(enqueued_mono, (int, float)):
                    item["queue_wait_ms"] = max(
                        0, int(round((now_mono - enqueued_mono) * 1000))
                    )
                item["queue_position"] = qpos_map.get(req_id, int(item.get("queue_position") or 0))
            elif item["state"] == "running":
                started_mono = rec.get("_started_mono")
                if isinstance(started_mono, (int, float)):
                    item["duration_ms"] = max(0, int(round((now_mono - started_mono) * 1000)))
                tps = item.get("tokens_per_second")
                if isinstance(tps, (int, float)) and tps > 0:
                    val = round(float(tps), 1)
                    if active_tps is None:
                        active_tps = val
                    running_speeds.append(float(tps))
            elif item["state"] == "completed":
                tps = item.get("tokens_per_second")
                if isinstance(tps, (int, float)) and tps > 0:
                    val = round(float(tps), 1)
                    if latest_completed_tps is None:
                        latest_completed_tps = val
                    completed_speeds.append(float(tps))
            recent.append(item)

        for rec in reversed(self.request_history):
            _append_record(rec)
        # Under >50 concurrent live requests, keep any still-running/queued jobs visible
        # and included in aggregate throughput even if older history slots rolled over.
        for slot in reversed(list(self.jobs.values())):
            task = slot.get("task")
            metric = slot.get("metric")
            if (
                task is not None
                and _task_state(task) in ("running", "queued")
                and isinstance(metric, dict)
                and metric.get("state") in ("running", "queued")
            ):
                _append_record(metric)
        last_tps = active_tps if active_tps is not None else latest_completed_tps
        avg_tps = (
            round(sum(completed_speeds) / len(completed_speeds), 1)
            if completed_speeds
            else None
        )
        aggregate_tps = (
            round(sum(running_speeds), 1) if running_speeds else None
        )
        return recent, last_tps, avg_tps, aggregate_tps

    def _read_model_chat_template(
        self,
        model_id: str,
        engine_id: str,
        *,
        pid: int | None = None,
    ) -> tuple[str | None, bool]:
        """Best-effort lookup of loaded model's Jinja chat template.

        Returns ``(template_text, cacheable)``. When ``llama-server`` is still booting
        and ``/props`` fails transiently, returns ``(None, False)`` so callers retry
        after a short cooldown instead of permanently caching an incomplete probe.
        """
        models_dir = getattr(self.runtime, "models_dir", None)
        if models_dir is not None and model_id:
            try:
                mdir = Path(models_dir) / model_id
                jinja_path = mdir / "chat_template.jinja"
                if jinja_path.is_file() and jinja_path.stat().st_size <= 262144:
                    return jinja_path.read_text(encoding="utf-8", errors="ignore"), True
                tok_cfg = mdir / "tokenizer_config.json"
                if tok_cfg.is_file() and tok_cfg.stat().st_size <= 1048576:
                    parsed = json.loads(tok_cfg.read_text(encoding="utf-8", errors="ignore"))
                    tpl = parsed.get("chat_template") if isinstance(parsed, dict) else None
                    if isinstance(tpl, str) and tpl.strip():
                        return tpl, True
                    if isinstance(tpl, list):
                        joined = "\n".join(
                            str(item.get("template") or "")
                            for item in tpl
                            if isinstance(item, dict)
                        )
                        if joined.strip():
                            return joined, True
            except Exception:
                pass
        # Query llama-server /props only when a live llama-server process is running.
        if (
            pid is not None
            and getattr(self.runtime, "chat_transport", None) is None
            and engine_id in ("", "llama_cpp")
        ):
            try:
                with httpx.Client(
                    trust_env=False, timeout=httpx.Timeout(0.25, connect=0.15)
                ) as client:
                    resp = client.get("http://127.0.0.1:8081/props")
                    if resp.status_code == 200:
                        data = resp.json()
                        if isinstance(data, dict) and isinstance(data.get("chat_template"), str):
                            return data["chat_template"], True
                        return None, True
                    if resp.status_code == 503:
                        return None, False
                    return None, True
            except Exception:
                return None, False
        return None, True

    def active_reasoning_profile(self, model_id: str | None = None) -> dict[str, Any]:
        """Resolve and cache the adaptive reasoning profile for the active chat model."""
        with self.runtime.lock:
            target_id = model_id or self.runtime.loaded or ""
            model = self.runtime.models.get(target_id) if target_id else None
        if not model or getattr(model, "kind", "chat") != "chat":
            return resolve_colabone_reasoning_profile()
        engine_id, pid, version = self._active_engine_session_key()
        cache_key = (target_id, engine_id, pid, version)
        now_mono = time.monotonic()
        with self.lock:
            cached = self._reasoning_profile_cache.get(cache_key)
            retry_at = self._reasoning_props_retry_at.get(cache_key, 0.0)
            if cached is not None and (retry_at == 0.0 or now_mono < retry_at):
                return json.loads(json.dumps(cached, ensure_ascii=False))
        files = [
            str(getattr(f, "path", "") or "")
            for f in (getattr(model, "files", None) or [])
        ]
        file_repos = [
            str(getattr(f, "repo", "") or "")
            for f in (getattr(model, "files", None) or [])
            if getattr(f, "repo", None)
        ]
        repo_hint = str(getattr(model, "repo", "") or "") or (
            file_repos[0] if file_repos else ""
        )
        chat_template, cacheable = self._read_model_chat_template(
            target_id, engine_id, pid=pid
        )
        profile = resolve_colabone_reasoning_profile(
            model_id=str(getattr(model, "id", "") or target_id),
            name=str(getattr(model, "name", "") or ""),
            repo=repo_hint,
            arch_family=str(getattr(model, "arch_family", "") or ""),
            files=files,
            chat_template=chat_template,
            llm_engine=engine_id or None,
        )
        with self.lock:
            if len(self._reasoning_profile_cache) >= 16:
                self._reasoning_profile_cache.clear()
                self._reasoning_props_retry_at.clear()
            self._reasoning_profile_cache[cache_key] = profile
            if cacheable:
                self._reasoning_props_retry_at.pop(cache_key, None)
            else:
                self._reasoning_props_retry_at[cache_key] = now_mono + 5.0
            return json.loads(json.dumps(profile, ensure_ascii=False))

    def snapshot(self):
        reasoning_profile = self.active_reasoning_profile()
        max_parallel, kv_pool_tokens, _ = self._scheduler_limits_snapshot()
        active_kv_tokens_est = self._active_kv_tokens_est()
        with self.lock:
            jobs = list(self.jobs.values())
            recent_requests, last_tps, avg_tps, aggregate_tps = self._serialize_request_history()
            return {
                "state": self.phase,
                "enabled": self.enabled,
                "mode": "named",
                "url": self.url if self.enabled else "",
                "error": self.error,
                "streaming": True,
                "checked_at": self.checked_at,
                "requests": self.total,
                "active": sum(_task_state(j["task"]) == "running" for j in jobs),
                "queued": sum(_task_state(j["task"]) == "queued" for j in jobs),
                "max_parallel": max_parallel,
                "max_queue": self.max_queue_size,
                "kv_pool_tokens": kv_pool_tokens,
                "active_kv_tokens_est": active_kv_tokens_est,
                "completed": self.completed
                + sum(_task_state(j["task"]) == "completed" for j in jobs),
                "failed": self.failed
                + sum(_task_state(j["task"]) in ("failed", "cancelled") for j in jobs),
                "last_request": self.last_request,
                "last_tokens_per_second": last_tps,
                "avg_tokens_per_second": avg_tps,
                "aggregate_tokens_per_second": aggregate_tps,
                "compaction_policy": dict(self.compaction_policy),
                "reasoning_policy": dict(self.reasoning_policy),
                "reasoning_profile": reasoning_profile,
                "compaction_stats": dict(self.compaction_stats),
                "recent_requests": recent_requests,
                "logs": list(self.logs),
            }

    def serve(self, port=7861):
        if self.server_thread and self.server_thread.is_alive():
            return
        import socket
        import uvicorn

        # Bind before starting the thread: a port collision must not be mistaken for readiness.
        sock = socket.socket()
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
            bound_port = sock.getsockname()[1]
            sock.listen(128)
        except BaseException:
            sock.close()
            raise
        self.port = bound_port
        config = uvicorn.Config(
            create_colabone_public_app(self),
            host="127.0.0.1",
            port=bound_port,
            access_log=False,
            log_level="warning",
            limit_concurrency=128,
            timeout_graceful_shutdown=5,
        )
        self.server = uvicorn.Server(config)
        self.server_thread = threading.Thread(
            target=self.server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        self.server_thread.start()
        deadline = time.monotonic() + 5
        while not self.server.started:
            if not self.server_thread.is_alive() or time.monotonic() > deadline:
                self.server.should_exit = True
                sock.close()
                raise RuntimeError("远端 API 网关未能启动")
            time.sleep(0.05)

    def start(self, value):
        from pydantic import ValidationError
        from server.runtime import _scrub_secret_text

        raw_secrets: list[str] = []
        if isinstance(value, dict):
            for key in ("api_key", "tunnel_token"):
                secret_val = value.get(key)
                if isinstance(secret_val, str) and secret_val:
                    raw_secrets.append(secret_val)
        elif hasattr(value, "api_key") or hasattr(value, "tunnel_token"):
            for key in ("api_key", "tunnel_token"):
                secret_val = getattr(value, key, "")
                if isinstance(secret_val, str) and secret_val:
                    raw_secrets.append(secret_val)
        try:
            config = ColabOnePublicConfig.model_validate(value)
        except ValidationError as exc:
            raw_msg = str(exc) or type(exc).__name__
            scrubbed = _scrub_secret_text(raw_msg, *raw_secrets)
            raise ValueError(scrubbed) from None
        with self.control_lock:
            with self.lock:
                already_enabled = self.enabled
            if already_enabled or (self.tunnel.thread and self.tunnel.thread.is_alive()):
                raise ValueError("请先关闭当前 API 服务，再更换配置")
            with self.runtime.lock:
                if self.runtime.quiescing or self.runtime.stopping.is_set():
                    raise ValueError("实例正在释放")
                self.runtime.touch(180)
            self.serve()
            with self.lock:
                self.key, self.mode = config.api_key, "named"
                self.enabled, self.phase, self.url, self.error = True, "starting", "", ""
            self.note("正在开启远端 API · 固定域名")
            self.tunnel.start(config)
        return self.snapshot()

    def cancel_jobs(self):
        with self.lock:
            live = [
                job["task"]
                for job in self.jobs.values()
                if _task_state(job["task"]) in ("running", "queued")
            ]
        for task in live:
            task.request_cancel()
        self.notify_scheduler()

    def stop(self):
        with self.control_lock:
            with self.lock:
                self.enabled, self.url, self.phase = False, "", "stopping"
            try:
                self.cancel_jobs()
                self.tunnel.stop()
            finally:
                with self.lock:
                    finished_ids = [
                        jid
                        for jid, slot in list(self.jobs.items())
                        if _task_state(slot["task"]) not in ("running", "queued")
                    ]
                    has_active_waiter = False
                    for jid in finished_ids:
                        slot = self.jobs.pop(jid)
                        t_state = _task_state(slot["task"])
                        self.completed += int(t_state == "completed")
                        self.failed += int(t_state in ("failed", "cancelled"))
                        if int(slot.get("active_handlers", 0) or 0) <= 0:
                            slot["result"] = None
                            slot["queue"] = None
                            slot["fail_event"] = None
                        else:
                            has_active_waiter = True
                    self.responses.clear()
                    self.compaction_cache.clear()
                    self.compaction_records.clear()
                    self._token_scale_by_model.clear()
                    self._output_reserve_boost_by_model.clear()
                    if self.key:
                        if (
                            self.jobs
                            or has_active_waiter
                            or self._active_http_handlers > 0
                        ):
                            if self.key not in self._retired_keys:
                                self._retired_keys.append(self.key)
                                if len(self._retired_keys) > 16:
                                    del self._retired_keys[:-16]
                        else:
                            self._retired_keys.clear()
                    self.key = ""
                    self.enabled = False
                    self.url = ""
            with self.lock:
                self.phase, self.error = "stopped", ""
            self.note("对外 API 已关闭，远端模型仍保留在显存中")
        return self.snapshot()

    def shutdown(self):
        try:
            self.stop()
        finally:
            if self.server:
                self.server.should_exit = True
            if self.server_thread:
                self.server_thread.join(timeout=7)

    def require_model(self, identity):
        from server.runtime import ColabOneConflictError

        with self.lock:
            enabled = self.enabled
        if not enabled or self.runtime.quiescing or self.runtime.stopping.is_set():
            raise ColabOneConflictError("API 服务已关闭或实例正在释放")
        loaded_id = self.runtime.loaded
        model = self.runtime.models.get(loaded_id) if loaded_id else None
        if not loaded_id or model is None:
            raise ColabOneConflictError("请先在 ColabOne 加载请求的模型；API 不会自动下载或切换模型")
        if getattr(model, "kind", "chat") != "chat":
            raise ColabOneConflictError("请先在 ColabOne 加载 GGUF 聊天模型")
        public_id = resolve_colabone_api_model_id(model)
        requested = (identity or "").strip()
        if (
            requested != public_id
            and requested != loaded_id
            and requested.lower() != COLABONE_AUTO_API_MODEL_ID
        ):
            raise ColabOneConflictError("请先在 ColabOne 加载请求的模型；API 不会自动下载或切换模型")
        return loaded_id, public_id

    def _active_context_length(self, model_id: str) -> int:
        with self.runtime.lock:
            opts = getattr(self.runtime, "active_options", None) or {}
            ctx = opts.get("context_length")
            if not ctx:
                model = self.runtime.models.get(model_id)
                ctx = getattr(model, "context_length", None) if model else None
            return int(ctx) if isinstance(ctx, int) and ctx >= 512 else 8192

    def _prune_retired_keys_locked(
        self, *, exclude_slot: dict[str, Any] | None = None
    ) -> None:
        if not self._retired_keys:
            return
        if self._active_http_handlers > 0:
            return
        if any(
            s is not exclude_slot
            and _task_state(s["task"]) in ("running", "queued")
            and (
                not isinstance(s.get("metric"), dict)
                or s["metric"].get("state") in ("running", "queued")
            )
            for s in self.jobs.values()
        ):
            return
        self._retired_keys.clear()

    def _scrub_error_text(self, text: Any, default: str) -> str:
        from server.runtime import _scrub_secret_text

        raw = str(text or "").strip()
        if not raw:
            return default
        with self.lock:
            secrets_to_scrub: list[str] = []
            if self.key:
                secrets_to_scrub.append(self.key)
            for old_key in self._retired_keys:
                if old_key and old_key not in secrets_to_scrub:
                    secrets_to_scrub.append(old_key)
        scrubbed = _scrub_secret_text(raw, *secrets_to_scrub).strip()
        return scrubbed or default

    def _store_response(
        self, response_obj: dict[str, Any], input_items: list[dict[str, Any]]
    ) -> None:
        rid = response_obj.get("id")
        if not rid:
            return
        combined_items = list(input_items) + list(response_obj.get("output") or [])
        payload_obj = {"response": response_obj, "items": combined_items}
        approx_bytes = estimate_serialized_bytes(
            payload_obj, MAX_SINGLE_STORED_RESPONSE_BYTES
        )
        if approx_bytes > MAX_SINGLE_STORED_RESPONSE_BYTES:
            return
        max_total_bytes = 32 * 1024 * 1024
        with self.lock:
            self.responses[rid] = {
                "response": response_obj,
                "items": combined_items,
                "_bytes": approx_bytes,
            }
            self.responses.move_to_end(rid)
            total_bytes = sum(
                int(v.get("_bytes") or 0) for v in self.responses.values()
            )
            while len(self.responses) > MAX_STORED_RESPONSES or (
                len(self.responses) > 1 and total_bytes > max_total_bytes
            ):
                _, evicted = self.responses.popitem(last=False)
                total_bytes -= int(evicted.get("_bytes") or 0)

    def get_response(self, response_id: str) -> dict[str, Any]:
        with self.lock:
            entry = self.responses.get(response_id)
            if not entry:
                raise KeyError(response_id)
            return entry["response"]

    def delete_response(self, response_id: str) -> dict[str, Any]:
        with self.lock:
            if response_id not in self.responses:
                raise KeyError(response_id)
            del self.responses[response_id]
        return {"id": response_id, "object": "response.deleted", "deleted": True}

    def _responses_snapshot(self) -> dict[str, dict[str, Any]]:
        with self.lock:
            return dict(self.responses)

    @staticmethod
    def _init_slot_metric(
        kind: str, model: str, stream: bool
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        now = time.time()
        started_mono = time.perf_counter()
        metric: dict[str, Any] = {
            "seq": 0,
            "id": "",
            "kind": kind,
            "endpoint": _ENDPOINT_BY_KIND.get(kind, f"/v1/{kind}"),
            "model": model,
            "stream": bool(stream),
            "state": "running",
            "queue_position": 0,
            "queue_wait_ms": 0,
            "started_at": now,
            "finished_at": None,
            "duration_ms": 0,
            "ttft_ms": None,
            "prompt_tokens": None,
            "original_prompt_tokens": None,
            "compacted_prompt_tokens": None,
            "compacted": False,
            "compaction_stage": "",
            "compaction_trigger": "",
            "compaction_cache_hit": False,
            "compaction_duration_ms": None,
            "has_compaction_detail": False,
            "completion_tokens": 0,
            "tokens_per_second": None,
            "prompt_tokens_per_second": None,
            "estimated": False,
            "error": "",
            "_started_mono": started_mono,
            "_enqueued_mono": started_mono,
            "_registered": False,
            "_finish_logged": False,
        }
        acc: dict[str, Any] = {
            "started_mono": started_mono,
            "first_token_mono": None,
            "delta_chunks": 0,
            "delta_chars": 0,
            "prompt_tokens": None,
            "completion_tokens": None,
            "finish_reason": None,
            "timings": {},
        }
        return metric, acc

    def _active_engine_session_key(self) -> tuple[str, int | None, str]:
        with self.runtime.lock:
            eng = getattr(self.runtime, "active_llm_engine", None) or {}
            engine_id = str(eng.get("id") or "").strip().lower()
            version = str(eng.get("version") or "").strip()
            proc = getattr(self.runtime, "proc", None)
            pid = getattr(proc, "pid", None) if proc is not None else None
            return engine_id, pid if isinstance(pid, int) else None, version

    def _supports_native_dialect(self, dialect: str) -> bool:
        engine_id, pid, version = self._active_engine_session_key()
        if engine_id != "strata" or dialect not in _STRATA_NATIVE_DIALECTS:
            return False
        with self.lock:
            return (engine_id, pid, version, dialect) not in self._unsupported_native_dialects

    def _mark_native_dialect_unsupported(self, dialect: str) -> None:
        engine_id, pid, version = self._active_engine_session_key()
        if not engine_id:
            return
        with self.lock:
            self._unsupported_native_dialects = {
                entry
                for entry in self._unsupported_native_dialects
                if entry[:3] == (engine_id, pid, version)
            }
            self._unsupported_native_dialects.add((engine_id, pid, version, dialect))

    def _record_raw_stream_progress(
        self,
        slot: dict[str, Any],
        now_mono: float,
        *,
        delta_text: str = "",
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        finish_reason: str | None = None,
        timings: dict[str, Any] | None = None,
    ) -> None:
        acc = slot.get("acc")
        metric = slot.get("metric")
        if not isinstance(acc, dict) or not isinstance(metric, dict):
            return
        started_mono = acc["started_mono"]
        if delta_text:
            if acc["first_token_mono"] is None:
                acc["first_token_mono"] = now_mono
            acc["delta_chunks"] += 1
            acc["delta_chars"] += len(delta_text)
        if finish_reason:
            acc["finish_reason"] = finish_reason
        if prompt_tokens is not None:
            acc["prompt_tokens"] = prompt_tokens
        if completion_tokens is not None and (
            completion_tokens > 0 or finish_reason is not None
        ):
            acc["completion_tokens"] = completion_tokens
        if timings:
            acc["timings"].update(timings)

        elapsed_sec = max(0.0, now_mono - started_mono)
        first_elapsed = (
            max(0.0, acc["first_token_mono"] - started_mono)
            if acc["first_token_mono"] is not None
            else None
        )
        exact_comp = acc["completion_tokens"]
        if exact_comp is None and "predicted_n" in acc["timings"]:
            exact_comp = acc["timings"]["predicted_n"]
        if exact_comp is not None:
            comp_tokens = exact_comp
            estimated = False
        elif acc["delta_chunks"] > 0:
            est_chars = (acc["delta_chars"] + 3) // 4
            comp_tokens = (
                max(acc["delta_chunks"], est_chars)
                if acc["delta_chunks"] == 1 and acc["delta_chars"] > 12
                else acc["delta_chunks"]
            )
            estimated = True
        else:
            comp_tokens = 0
            estimated = False

        tps = _compute_token_speed(
            comp_tokens if comp_tokens > 0 else None,
            elapsed_sec,
            first_elapsed,
            acc["timings"] or None,
        )
        prompt_tok = acc["prompt_tokens"]
        if prompt_tok is None and "prompt_n" in acc["timings"]:
            prompt_tok = acc["timings"]["prompt_n"]
        prompt_tps = _positive_float(acc["timings"].get("prompt_per_second"))
        if prompt_tps is not None:
            prompt_tps = round(prompt_tps, 1)

        with self.lock:
            metric["duration_ms"] = max(0, int(round(elapsed_sec * 1000)))
            if first_elapsed is not None:
                metric["ttft_ms"] = max(0, int(round(first_elapsed * 1000)))
            if prompt_tok is not None:
                metric["prompt_tokens"] = prompt_tok
            metric["completion_tokens"] = comp_tokens
            if tps is not None:
                metric["tokens_per_second"] = round(tps, 1)
            if prompt_tps is not None:
                metric["prompt_tokens_per_second"] = prompt_tps
            metric["estimated"] = estimated

    def _record_stream_delta(
        self, slot: dict[str, Any], chunk: dict[str, Any], now_mono: float
    ) -> None:
        acc = slot.get("acc")
        metric = slot.get("metric")
        if not isinstance(acc, dict) or not isinstance(metric, dict):
            return
        started_mono = acc["started_mono"]
        delta_text = _extract_delta_text(chunk)
        if delta_text:
            if acc["first_token_mono"] is None:
                acc["first_token_mono"] = now_mono
            acc["delta_chunks"] += 1
            acc["delta_chars"] += len(delta_text)
        finish_reason = _extract_choice_finish_reason(chunk)
        if finish_reason:
            acc["finish_reason"] = finish_reason
        p_tok, c_tok = _extract_usage(chunk)
        if p_tok is not None:
            acc["prompt_tokens"] = p_tok
        if c_tok is not None:
            acc["completion_tokens"] = c_tok
        timings = _extract_timings(chunk)
        if timings:
            acc["timings"].update(timings)

        elapsed_sec = max(0.0, now_mono - started_mono)
        first_elapsed = (
            max(0.0, acc["first_token_mono"] - started_mono)
            if acc["first_token_mono"] is not None
            else None
        )
        exact_comp = acc["completion_tokens"]
        if exact_comp is None and "predicted_n" in acc["timings"]:
            exact_comp = acc["timings"]["predicted_n"]
        if exact_comp is not None:
            comp_tokens = exact_comp
            estimated = False
        elif acc["delta_chunks"] > 0:
            est_chars = (acc["delta_chars"] + 3) // 4
            comp_tokens = max(acc["delta_chunks"], est_chars) if acc["delta_chunks"] == 1 and acc["delta_chars"] > 12 else acc["delta_chunks"]
            estimated = True
        else:
            comp_tokens = 0
            estimated = False

        tps = _compute_token_speed(
            comp_tokens if comp_tokens > 0 else None,
            elapsed_sec,
            first_elapsed,
            acc["timings"] or None,
        )
        prompt_tok = acc["prompt_tokens"]
        if prompt_tok is None and "prompt_n" in acc["timings"]:
            prompt_tok = acc["timings"]["prompt_n"]
        prompt_tps = _positive_float(acc["timings"].get("prompt_per_second"))
        if prompt_tps is not None:
            prompt_tps = round(prompt_tps, 1)

        with self.lock:
            metric["duration_ms"] = max(0, int(round(elapsed_sec * 1000)))
            if first_elapsed is not None:
                metric["ttft_ms"] = max(0, int(round(first_elapsed * 1000)))
            if prompt_tok is not None:
                metric["prompt_tokens"] = prompt_tok
            metric["completion_tokens"] = comp_tokens
            if tps is not None:
                metric["tokens_per_second"] = round(tps, 1)
            if prompt_tps is not None:
                metric["prompt_tokens_per_second"] = prompt_tps
            metric["estimated"] = estimated

    def _finalize_request(
        self,
        slot: dict[str, Any],
        *,
        state: str,
        error: str = "",
        response_obj: dict[str, Any] | None = None,
        usage_override: dict[str, int] | None = None,
        timings_override: dict[str, Any] | None = None,
        fallback_text: str = "",
        fallback_prompt_tokens: int | None = None,
    ) -> None:
        metric = slot.get("metric")
        acc = slot.get("acc")
        if not isinstance(metric, dict) or not isinstance(acc, dict):
            return
        now_mono = time.perf_counter()
        elapsed_sec = max(0.0, now_mono - acc["started_mono"])
        first_elapsed = (
            max(0.0, acc["first_token_mono"] - acc["started_mono"])
            if acc["first_token_mono"] is not None
            else None
        )

        timings = dict(acc.get("timings") or {})
        if response_obj is not None:
            timings.update(_extract_timings(response_obj))
        if timings_override:
            timings.update(timings_override)

        prompt_tok = acc.get("prompt_tokens")
        comp_tok = acc.get("completion_tokens")
        if response_obj is not None:
            rp, rc = _extract_usage(response_obj)
            if rp is not None:
                prompt_tok = rp
            if rc is not None:
                comp_tok = rc
        if usage_override:
            up, uc = _extract_usage({"usage": usage_override})
            if up is not None:
                prompt_tok = up
            if uc is not None:
                comp_tok = uc

        if prompt_tok is None and "prompt_n" in timings:
            prompt_tok = timings["prompt_n"] + (timings.get("cache_n") or 0)
        if prompt_tok is None and fallback_prompt_tokens is not None:
            prompt_tok = fallback_prompt_tokens

        estimated = False
        if comp_tok is None and "predicted_n" in timings:
            comp_tok = timings["predicted_n"]
        if comp_tok is None:
            if acc.get("delta_chunks", 0) > 0:
                est_chars = (acc.get("delta_chars", 0) + 3) // 4
                comp_tok = max(acc["delta_chunks"], est_chars) if acc["delta_chunks"] == 1 and acc.get("delta_chars", 0) > 12 else acc["delta_chunks"]
                estimated = True
            elif fallback_text:
                comp_tok = estimate_tokens(fallback_text)
                estimated = True
            elif state == "completed":
                comp_tok = 0

        tps = (
            _compute_token_speed(
                comp_tok,
                elapsed_sec,
                first_elapsed,
                timings or None,
            )
            if (comp_tok and comp_tok > 0) or timings
            else None
        )
        if timings and (
            _positive_float(timings.get("predicted_per_second")) is not None
            or (_nonneg_int(timings.get("predicted_n")) and _positive_float(timings.get("predicted_ms")))
        ):
            estimated = False

        prompt_tps = _positive_float(timings.get("prompt_per_second"))
        if prompt_tps is None:
            pn = _nonneg_int(timings.get("prompt_n"))
            pms = _positive_float(timings.get("prompt_ms"))
            if pn and pms:
                prompt_tps = pn / (pms / 1000.0)
        if prompt_tps is not None:
            prompt_tps = round(prompt_tps, 1)

        with self.lock:
            metric["state"] = state
            metric["queue_position"] = 0
            metric["finished_at"] = time.time()
            metric["duration_ms"] = max(0, int(round(elapsed_sec * 1000)))
            if first_elapsed is not None:
                metric["ttft_ms"] = max(0, int(round(first_elapsed * 1000)))
            elif _positive_float(timings.get("ttft_ms")) is not None:
                metric["ttft_ms"] = max(0, int(round(float(timings["ttft_ms"]))))
            metric["prompt_tokens"] = prompt_tok
            metric["completion_tokens"] = comp_tok
            metric["tokens_per_second"] = round(tps, 1) if tps is not None else None
            metric["prompt_tokens_per_second"] = prompt_tps
            metric["estimated"] = bool(estimated)
            metric["error"] = str(error or "")[:160] if state != "completed" else ""
            # Keep detail record & cumulative stats aligned with the actual GPU prompt_tokens
            # for auto-compacted chat/responses requests once upstream finishes.
            if (
                state == "completed"
                and metric.get("compacted")
                and metric.get("kind") != "compact"
                and isinstance(prompt_tok, int)
                and prompt_tok > 0
            ):
                req_id = str(metric.get("id") or "")
                detail = (
                    self.compaction_records.get(req_id)
                    if req_id
                    else metric.get("_pending_compaction_detail")
                )
                orig_tok = int(
                    metric.get("original_prompt_tokens")
                    or (detail.get("original_tokens") if isinstance(detail, dict) else 0)
                    or 0
                )
                if orig_tok > 0:
                    new_saved = max(0, orig_tok - prompt_tok)
                    prev_saved = int(metric.get("_compaction_saved_tokens") or 0)
                    if new_saved != prev_saved:
                        self.compaction_stats["saved_tokens_total"] = max(
                            0,
                            self.compaction_stats["saved_tokens_total"]
                            + (new_saved - prev_saved),
                        )
                        metric["_compaction_saved_tokens"] = new_saved
                    metric["compacted_prompt_tokens"] = prompt_tok
                    if isinstance(detail, dict):
                        detail["original_tokens"] = orig_tok
                        detail["compacted_tokens"] = prompt_tok
                        detail["saved_tokens"] = new_saved
                        detail["saved_pct"] = round(
                            (new_saved / max(1, orig_tok)) * 100.0, 1
                        )
            if metric.get("_registered") and not metric.get("_finish_logged"):
                metric["_finish_logged"] = True
                self.note(
                    _format_request_finish_log(metric),
                    level="error" if state == "failed" else "info",
                )
            self._prune_retired_keys_locked(exclude_slot=slot)

    def _ensure_job_capacity_locked(self) -> None:
        """Evict finished idle jobs so len(self.jobs) < MAX_PUBLIC_API_JOBS before spawning a runtime task."""
        with self.lock:
            while len(self.jobs) >= MAX_PUBLIC_API_JOBS:
                old = next(
                    (
                        k
                        for k, v in self.jobs.items()
                        if _task_state(v["task"]) not in ("running", "queued")
                        and int(v.get("active_handlers", 0) or 0) <= 0
                    ),
                    None,
                )
                if old is None:
                    raise HTTPException(503, "API 任务队列已满，请稍后重试")
                task = self.jobs.pop(old)["task"]
                t_state = _task_state(task)
                self.completed += t_state == "completed"
                self.failed += t_state in ("failed", "cancelled")
                self.runtime.tasks.pop(old, None)

    def register(self, result, slot, *, acquire_handler: bool = False):
        # Called under the runtime lock, making enable/model/task ownership atomic.
        from server.runtime import ColabOneConflictError

        self._ensure_job_capacity_locked()
        with self.lock:
            if not self.enabled or self.runtime.quiescing or self.runtime.stopping.is_set():
                raise ColabOneConflictError("API 服务已关闭或实例正在释放")
            slot["task"] = self.runtime.tasks[result["id"]]
            slot.setdefault("_released", False)
            if acquire_handler:
                slot["active_handlers"] = int(slot.get("active_handlers", 0) or 0) + 1
                self._active_http_handlers += 1
            else:
                slot.setdefault("active_handlers", 0)
            self.jobs[result["id"]] = slot
            self.total += 1
            self.last_request = time.time()
            display_model = slot.get("public_model") or slot["task"].model_id
            metric = slot.get("metric")
            if not isinstance(metric, dict):
                metric, acc = self._init_slot_metric(
                    slot["kind"], display_model, bool(slot.get("stream", False))
                )
                slot["metric"] = metric
                slot.setdefault("acc", acc)
            metric["seq"] = self.total
            metric["id"] = result["id"]
            metric["model"] = display_model
            metric["_registered"] = True
            self.request_history.append(metric)
            self.note(
                f"API 请求 #{self.total} · {slot['kind']} · 模型 {display_model}"
            )
            pending_notes = metric.pop("_pending_compaction_notes", None) or []
            for orig_toks, comp_toks, ctx_toks in pending_notes:
                self.note(
                    f"API 请求 #{self.total} 上下文超限（约 {orig_toks} / {ctx_toks} tokens），已自动压缩为约 {comp_toks} tokens",
                    level="warning",
                )
            pending_detail = metric.pop("_pending_compaction_detail", None)
            if isinstance(pending_detail, dict):
                pending_detail["request_id"] = result["id"]
                pending_detail["seq"] = self.total
                pending_detail["model"] = display_model
                self._store_compaction_detail_locked(result["id"], pending_detail)
                metric["has_compaction_detail"] = True
            if metric["state"] not in ("running", "queued") and not metric.get("_finish_logged"):
                metric["_finish_logged"] = True
                self.note(
                    _format_request_finish_log(metric),
                    level="error" if metric["state"] == "failed" else "info",
                )
        return result["id"]

    def _store_slot_payload(self, slot: dict[str, Any], key: str, value: Any) -> None:
        with self.lock:
            if slot.get("_released"):
                return
            slot[key] = value

    async def _enqueue(self, slot: dict[str, Any], task, chunk: bytes) -> None:
        while True:
            with self.lock:
                if slot.get("_released"):
                    task.check()
                    return
                q = slot.get("queue")
            if q is None:
                task.check()
                return
            try:
                q.put_nowait(chunk)
                return
            except queue.Full:
                task.check()
                await asyncio.sleep(0.02)

    @staticmethod
    async def _iter_sse_lines_bounded(
        response: httpx.Response,
        task,
        *,
        max_line_bytes: int = 2 * 1024 * 1024,
        max_total_bytes: int = MAX_RESPONSE_BYTES,
    ):
        buf = bytearray()
        total_bytes = 0
        async for chunk in response.aiter_bytes():
            task.check()
            if not chunk:
                continue
            total_bytes += len(chunk)
            if total_bytes > max_total_bytes:
                raise _ColabOnePublicClientError("推理响应超过大小限制")
            buf.extend(chunk)
            while True:
                nl = buf.find(b"\n")
                if nl < 0:
                    if len(buf) > max_line_bytes:
                        raise _ColabOnePublicClientError("推理响应超过大小限制")
                    break
                if nl > max_line_bytes:
                    raise _ColabOnePublicClientError("推理响应超过大小限制")
                raw_line = bytes(buf[:nl])
                del buf[: nl + 1]
                if raw_line.endswith(b"\r"):
                    raw_line = raw_line[:-1]
                yield raw_line.decode("utf-8", errors="replace")
        if buf:
            task.check()
            if len(buf) > max_line_bytes:
                raise _ColabOnePublicClientError("推理响应超过大小限制")
            raw_line = bytes(buf)
            if raw_line.endswith(b"\r"):
                raw_line = raw_line[:-1]
            yield raw_line.decode("utf-8", errors="replace")

    @staticmethod
    async def _read_error_body(response: httpx.Response, limit: int = 65536) -> bytes:
        buf = bytearray()
        async for chunk in response.aiter_bytes():
            buf.extend(chunk)
            if len(buf) >= limit:
                break
        return bytes(buf[:limit])

    def _has_compaction_cache(self) -> bool:
        with self.lock:
            return bool(self.compaction_cache)

    def _compaction_cache_get(self, key: str) -> str | None:
        with self.lock:
            val = self.compaction_cache.get(key)
            if val is not None:
                self.compaction_cache.move_to_end(key)
            return val

    def _compaction_cache_put(self, key: str, summary: str) -> None:
        if not key or not summary:
            return
        with self.lock:
            self.compaction_cache[key] = summary
            self.compaction_cache.move_to_end(key)
            total_bytes = sum(len(v.encode("utf-8")) for v in self.compaction_cache.values())
            while len(self.compaction_cache) > MAX_COMPACTION_CACHE or (
                len(self.compaction_cache) > 1 and total_bytes > MAX_COMPACTION_CACHE_BYTES
            ):
                _, evicted = self.compaction_cache.popitem(last=False)
                total_bytes -= len(evicted.encode("utf-8"))

    @staticmethod
    def _calibration_key(internal_model: str, ctx_tokens: int) -> str:
        return f"{internal_model}:{int(ctx_tokens)}"

    def _has_token_scale(self, cal_key: str) -> bool:
        with self.lock:
            return cal_key in self._token_scale_by_model

    def _get_token_scale(self, cal_key: str) -> float:
        with self.lock:
            return float(self._token_scale_by_model.get(cal_key, 1.0))

    def _observe_real_prompt_tokens(
        self,
        cal_key: str,
        est_tokens: int | None,
        real_prompt_tokens: int | None,
        *,
        allow_downward: bool = True,
    ) -> float:
        if (
            not isinstance(est_tokens, int)
            or isinstance(est_tokens, bool)
            or not isinstance(real_prompt_tokens, int)
            or isinstance(real_prompt_tokens, bool)
            or est_tokens < 256
            or real_prompt_tokens < 256
        ):
            return self._get_token_scale(cal_key)
        raw_ratio = real_prompt_tokens / est_tokens
        if not allow_downward:
            # Non-authoritative lower-bound sources (bare timings.prompt_n excluding cache_n,
            # or non-Jinja /tokenize cold probes) may ONLY push scale upward; they must never
            # erode an existing >1.0 calibration or snap a learned <1.0 calibration back to 1.0.
            upward_obs = min(_MAX_TOKEN_SCALE, raw_ratio)
            with self.lock:
                prev = self._token_scale_by_model.get(cal_key)
                if prev is None:
                    updated = round(max(1.0, upward_obs), 4)
                    if len(self._token_scale_by_model) >= 16:
                        self._token_scale_by_model.pop(next(iter(self._token_scale_by_model)))
                    self._token_scale_by_model[cal_key] = updated
                    return updated
                if upward_obs > prev:
                    updated = round(upward_obs, 4)
                    self._token_scale_by_model[cal_key] = updated
                    return updated
                return float(prev)

        # Authoritative full-prompt observation: ignore sub-1.0 samples from short turns
        # (< 1024 est tokens) or implausible outliers (< 0.50x) without overwriting a
        # previously learned scale.
        if raw_ratio < 1.0 and (est_tokens < 1024 or raw_ratio < 0.50):
            return self._get_token_scale(cal_key)

        adjusted = min(1.0, raw_ratio * 1.03) if raw_ratio < 1.0 else raw_ratio
        observed = max(_MIN_TOKEN_SCALE, min(_MAX_TOKEN_SCALE, adjusted))
        with self.lock:
            prev = self._token_scale_by_model.get(cal_key)
            if prev is None:
                # Jump immediately upward on underestimation; relax smoothly downward from 1.0
                # so a single unusually sparse turn cannot under-calibrate a dense follow-up.
                updated = (
                    observed
                    if observed >= 1.0
                    else max(_MIN_TOKEN_SCALE, 1.0 * 0.70 + observed * 0.30)
                )
                if len(self._token_scale_by_model) >= 16:
                    self._token_scale_by_model.pop(next(iter(self._token_scale_by_model)))
            elif observed >= prev:
                # Jump upward immediately on underestimation so the very next turn is protected.
                updated = observed
            else:
                # Relax smoothly downward toward the real tokenizer ratio.
                updated = max(_MIN_TOKEN_SCALE, prev * 0.70 + observed * 0.30)
            updated = round(updated, 4)
            self._token_scale_by_model[cal_key] = updated
            return updated

    def _get_output_reserve_boost(self, cal_key: str) -> int:
        with self.lock:
            return int(self._output_reserve_boost_by_model.get(cal_key, 0))

    def _record_context_exhaustion_pressure(self, cal_key: str, ctx_tokens: int) -> int:
        step = min(16384, max(2048, ctx_tokens // 8))
        cap = max(2048, ctx_tokens // 3)
        with self.lock:
            prev = int(self._output_reserve_boost_by_model.get(cal_key, 0))
            updated = min(cap, prev + step)
            if len(self._output_reserve_boost_by_model) >= 16 and cal_key not in self._output_reserve_boost_by_model:
                self._output_reserve_boost_by_model.pop(
                    next(iter(self._output_reserve_boost_by_model))
                )
            self._output_reserve_boost_by_model[cal_key] = updated
            self.note(
                f"检测到生成阶段耗尽上下文上限（{ctx_tokens} tokens），已自动提高后续请求预留输出空间（+{updated} tokens）",
                level="warning",
            )
            return updated

    async def _probe_exact_prompt_tokens(
        self,
        http: httpx.AsyncClient,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
    ) -> int | None:
        """Fail-open cold-start token count probe via llama-server's local /tokenize endpoint.

        Bounds the probed slice to 400K chars (head + tail) and scales proportionally on multi-MB
        payloads so /tokenize stays fast and bounded in memory. Skips engines without /tokenize.
        """
        active_engine_id = str(
            (getattr(self.runtime, "active_llm_engine", None) or {}).get("id") or ""
        ).lower()
        if active_engine_id in ("seppia", "strata", "sglang"):
            return None
        text, framing = _serialize_payload_for_tokenize(messages, tools)
        if not text:
            return None
        max_sample_chars = 400_000
        if len(text) > max_sample_chars:
            half = max_sample_chars // 2
            sample = text[:half] + "\n" + text[-half:]
            scale_factor = len(text) / len(sample)
        else:
            sample = text
            scale_factor = 1.0
        try:
            resp = await http.post(
                "http://127.0.0.1:8081/tokenize",
                json={"content": sample, "add_special": False},
                timeout=4.0,
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            tokens = data.get("tokens") if isinstance(data, dict) else None
            if isinstance(tokens, list):
                return int(round(len(tokens) * scale_factor)) + framing
        except Exception:
            return None
        return None

    async def _fetch_seppia_last_request_timings(
        self,
        http: httpx.AsyncClient,
        *,
        existing_timings: dict[str, Any] | None = None,
        expected_prompt_tokens: int | None = None,
        expected_completion_tokens: int | None = None,
    ) -> dict[str, Any] | None:
        """Fail-open query to Seppia's native ``GET /v1/stats`` for GPU prefill/decode timings."""
        active_engine_id = str(
            (getattr(self.runtime, "active_llm_engine", None) or {}).get("id") or ""
        ).lower()
        if active_engine_id != "seppia":
            return None
        if isinstance(existing_timings, dict) and (
            _positive_float(existing_timings.get("predicted_per_second")) is not None
            and _positive_float(existing_timings.get("prompt_per_second")) is not None
        ):
            return None
        try:
            resp = await http.get("http://127.0.0.1:8081/v1/stats", timeout=1.5)
            if resp.status_code != 200:
                return None
            parsed = _extract_seppia_stats_timings(
                resp.json(),
                expected_prompt_tokens=expected_prompt_tokens,
                expected_completion_tokens=expected_completion_tokens,
            )
            return parsed or None
        except Exception:
            return None

    def update_compaction_policy(self, raw: Any) -> dict[str, Any]:
        from pydantic import ValidationError

        try:
            policy = ColabOneCompactionPolicy.model_validate(raw)
        except ValidationError as exc:
            raise ValueError(str(exc)) from None
        updated = policy.model_dump()
        with self.lock:
            changed = self.compaction_policy != updated
            self.compaction_policy = dict(updated)
        if changed:
            mode_labels = {
                "auto": "自动压缩",
                "prune_only": "仅裁剪工具",
                "off": "关闭自动压缩",
            }
            mode_zh = mode_labels.get(updated["mode"], updated["mode"])
            if updated["mode"] == "off":
                self.note(f"已更新对外 API 上下文压缩策略：{mode_zh}")
            else:
                self.note(
                    f"已更新对外 API 上下文压缩策略：{mode_zh}（触发水位 {updated['trigger_pct']}%）"
                )
        return {"ok": True, "compaction_policy": dict(updated)}

    def update_reasoning_policy(self, raw: Any) -> dict[str, Any]:
        from pydantic import ValidationError

        try:
            policy = ColabOneReasoningPolicy.model_validate(raw)
        except ValidationError as exc:
            raise ValueError(str(exc)) from None
        updated = policy.model_dump()
        with self.lock:
            changed = self.reasoning_policy != updated
            self.reasoning_policy = dict(updated)
        if changed:
            effort_labels = {
                "auto": "跟随客户端",
                "none": "关闭思考",
                "minimal": "极低",
                "low": "低",
                "medium": "中",
                "high": "高",
                "xhigh": "极高",
                "max": "极限",
            }
            effort_zh = effort_labels.get(
                updated["default_effort"], updated["default_effort"]
            )
            if updated["default_effort"] == "auto":
                self.note(f"已更新对外 API 默认思考程度：{effort_zh}")
            elif updated["override_client"]:
                self.note(
                    f"已更新对外 API 默认思考程度：{effort_zh}（强制覆盖客户端参数）"
                )
            else:
                self.note(
                    f"已更新对外 API 默认思考程度：{effort_zh}（客户端未传时兜底）"
                )
        return {"ok": True, "reasoning_policy": dict(updated)}

    def _resolve_effective_reasoning_effort(
        self,
        client_upstream_effort: str | None,
        client_raw_effort: str | None,
    ) -> tuple[str | None, str | None, bool, bool]:
        with self.lock:
            policy = dict(self.reasoning_policy)
        default_effort = (
            parse_colabone_reasoning_effort(
                policy.get("default_effort"), allow_auto=True
            )
            or COLABONE_DEFAULT_REASONING_EFFORT_MODE
        )
        override_client = bool(
            policy.get("override_client", COLABONE_DEFAULT_REASONING_EFFORT_OVERRIDE)
        )
        if default_effort == "auto":
            return client_upstream_effort, client_raw_effort, False, False
        if override_client:
            return default_effort, default_effort, True, True
        if client_upstream_effort is not None or client_raw_effort is not None:
            return client_upstream_effort, client_raw_effort, False, False
        return default_effort, default_effort, True, False

    def _effective_default_reasoning_level(
        self, profile: dict[str, Any] | None = None
    ) -> str:
        with self.lock:
            policy = dict(self.reasoning_policy)
        default_effort = (
            parse_colabone_reasoning_effort(
                policy.get("default_effort"), allow_auto=True
            )
            or COLABONE_DEFAULT_REASONING_EFFORT_MODE
        )
        if default_effort != "auto":
            return colabone_codex_default_reasoning_level(
                default_effort,
                profile=profile,
                fallback=COLABONE_DEFAULT_REASONING_LEVEL,
            )
        prof_default = (
            str(profile.get("default_effort") or "").strip().lower()
            if isinstance(profile, dict)
            else ""
        )
        return colabone_codex_default_reasoning_level(
            prof_default or COLABONE_DEFAULT_REASONING_LEVEL,
            profile=profile,
            fallback=COLABONE_DEFAULT_REASONING_LEVEL,
        )

    def get_compaction_detail(self, request_id: str) -> dict[str, Any]:
        rid = str(request_id or "").strip()
        if not rid:
            raise KeyError("压缩详情不存在或已过期")
        with self.lock:
            record = self.compaction_records.get(rid)
            if record is None:
                raise KeyError("压缩详情不存在或已过期")
            self.compaction_records.move_to_end(rid)
            return json.loads(json.dumps(record, ensure_ascii=False))

    def _resolve_effective_compaction_policy(
        self,
        *,
        auto_compact: bool = True,
        compact_mode_override: str | None = None,
    ) -> tuple[str, int, bool]:
        with self.lock:
            policy = dict(self.compaction_policy)
        trigger_pct = int(policy.get("trigger_pct", COLABONE_DEFAULT_COMPACTION_TRIGGER_PCT))
        if compact_mode_override in ("auto", "prune_only", "off"):
            return compact_mode_override, trigger_pct, True
        if not auto_compact:
            return "off", trigger_pct, True
        mode = str(policy.get("mode", COLABONE_DEFAULT_COMPACTION_MODE))
        if mode not in ("auto", "prune_only", "off"):
            mode = COLABONE_DEFAULT_COMPACTION_MODE
        return mode, trigger_pct, False

    def _store_compaction_detail_locked(
        self, request_id: str, detail: dict[str, Any]
    ) -> None:
        if not request_id or not isinstance(detail, dict):
            return
        summary_text = str(detail.get("summary_text") or "")
        summary_bytes = summary_text.encode("utf-8")
        if len(summary_bytes) > MAX_COMPACTION_SUMMARY_PREVIEW_BYTES:
            clipped = summary_bytes[:MAX_COMPACTION_SUMMARY_PREVIEW_BYTES].decode(
                "utf-8", errors="ignore"
            )
            detail = {**detail, "summary_text": clipped + "\n[... truncated for preview ...]"}
        self.compaction_records[request_id] = detail
        self.compaction_records.move_to_end(request_id)

        def _entry_bytes(item: dict[str, Any]) -> int:
            return len(
                json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            )

        total_bytes = sum(_entry_bytes(v) for v in self.compaction_records.values())
        while len(self.compaction_records) > MAX_COMPACTION_DETAILS or (
            len(self.compaction_records) > 1 and total_bytes > MAX_COMPACTION_DETAILS_BYTES
        ):
            _, evicted = self.compaction_records.popitem(last=False)
            total_bytes -= _entry_bytes(evicted)

    def _record_compaction_metric(
        self,
        slot: dict[str, Any],
        *,
        original_tokens: int,
        compacted_tokens: int,
        stage: str,
        ctx_tokens: int,
        log_note: bool = True,
        trigger: str = "proactive",
        policy_mode: str = "auto",
        header_override: bool = False,
        trigger_budget_tokens: int | None = None,
        duration_ms: int | None = None,
        cache_hit: bool = False,
        pruned_tool_outputs_count: int = 0,
        summarized_groups_count: int = 0,
        retained_groups_count: int = 0,
        chunks_count: int = 0,
        summary_text: str = "",
        before_outline: dict[str, Any] | None = None,
    ) -> None:
        metric = slot.get("metric")
        emit_now = False
        seq = 0
        is_cache_hit = bool(cache_hit or stage == "cache_hold")
        with self.lock:
            prev_orig = (
                metric.get("original_prompt_tokens")
                if isinstance(metric, dict)
                else None
            )
            effective_orig = (
                max(prev_orig, int(original_tokens))
                if isinstance(prev_orig, int) and prev_orig > 0
                else int(original_tokens)
            )
            effective_compacted = max(0, int(compacted_tokens))
            saved_tokens = max(0, effective_orig - effective_compacted)
            saved_pct = (
                round((saved_tokens / max(1, effective_orig)) * 100.0, 1)
                if effective_orig > 0
                else 0.0
            )
            cumulative_duration_ms: int | None = None
            if isinstance(duration_ms, int):
                prev_dur = (
                    metric.get("compaction_duration_ms")
                    if isinstance(metric, dict)
                    else None
                )
                cumulative_duration_ms = (
                    max(0, int(prev_dur)) + max(0, int(duration_ms))
                    if isinstance(prev_dur, int)
                    else max(0, int(duration_ms))
                )
            detail_payload: dict[str, Any] = {
                "request_id": "",
                "seq": 0,
                "kind": str(slot.get("kind") or ""),
                "endpoint": _ENDPOINT_BY_KIND.get(str(slot.get("kind") or ""), ""),
                "model": str(slot.get("public_model") or ""),
                "created_at": time.time(),
                "trigger": trigger,
                "policy_mode": policy_mode,
                "header_override": bool(header_override),
                "stage": stage,
                "original_tokens": effective_orig,
                "compacted_tokens": effective_compacted,
                "saved_tokens": saved_tokens,
                "saved_pct": saved_pct,
                "context_length": int(ctx_tokens),
                "trigger_budget_tokens": (
                    int(trigger_budget_tokens)
                    if isinstance(trigger_budget_tokens, int) and trigger_budget_tokens > 0
                    else None
                ),
                "duration_ms": cumulative_duration_ms,
                "cache_hit": is_cache_hit,
                "pruned_tool_outputs_count": max(0, int(pruned_tool_outputs_count)),
                "summarized_groups_count": max(0, int(summarized_groups_count)),
                "retained_groups_count": max(0, int(retained_groups_count)),
                "chunks_count": max(0, int(chunks_count)),
                "summary_text": str(summary_text or "").strip(),
                "before_outline": before_outline if isinstance(before_outline, dict) else None,
            }
            already_counted = bool(isinstance(metric, dict) and metric.get("_compaction_counted"))
            if not already_counted:
                self.compaction_stats["total"] += 1
                if is_cache_hit:
                    self.compaction_stats["cache_hits"] += 1
                self.compaction_stats["saved_tokens_total"] += saved_tokens
            elif isinstance(metric, dict):
                prev_saved = int(metric.get("_compaction_saved_tokens") or 0)
                if saved_tokens != prev_saved:
                    self.compaction_stats["saved_tokens_total"] = max(
                        0,
                        self.compaction_stats["saved_tokens_total"]
                        + (saved_tokens - prev_saved),
                    )
                prev_hit = bool(metric.get("_compaction_cache_hit_counted"))
                if prev_hit and not is_cache_hit:
                    self.compaction_stats["cache_hits"] = max(
                        0, self.compaction_stats["cache_hits"] - 1
                    )
                elif not prev_hit and is_cache_hit:
                    self.compaction_stats["cache_hits"] += 1
            if isinstance(metric, dict):
                metric["_compaction_counted"] = True
                metric["_compaction_cache_hit_counted"] = is_cache_hit
                metric["_compaction_saved_tokens"] = saved_tokens
                metric["compacted"] = True
                metric["original_prompt_tokens"] = effective_orig
                metric["compacted_prompt_tokens"] = effective_compacted
                metric["compaction_stage"] = stage
                metric["compaction_trigger"] = trigger
                metric["compaction_cache_hit"] = is_cache_hit
                if cumulative_duration_ms is not None:
                    metric["compaction_duration_ms"] = cumulative_duration_ms
                if metric.get("_registered") and metric.get("id"):
                    detail_payload["request_id"] = str(metric["id"])
                    detail_payload["seq"] = int(metric.get("seq") or 0)
                    detail_payload["model"] = str(metric.get("model") or detail_payload["model"])
                    self._store_compaction_detail_locked(str(metric["id"]), detail_payload)
                    metric["has_compaction_detail"] = True
                else:
                    metric["_pending_compaction_detail"] = detail_payload
                    metric["has_compaction_detail"] = True
            ticket = slot.get("_ticket")
            if isinstance(ticket, dict) and effective_compacted > 0:
                new_est = self._estimate_slot_kv_tokens(effective_compacted, int(ctx_tokens))
                with self._sched_cond:
                    if new_est < int(ticket.get("est_tokens") or 0):
                        ticket["est_tokens"] = new_est
                        self._sched_gen += 1
                        self._sched_cond.notify_all()
            if isinstance(metric, dict):
                if log_note:
                    if metric.get("_registered"):
                        seq = int(metric.get("seq") or 0)
                        emit_now = True
                    else:
                        metric.setdefault("_pending_compaction_notes", []).append(
                            (effective_orig, effective_compacted, ctx_tokens)
                        )
            elif log_note:
                emit_now = True
            if emit_now:
                if seq > 0:
                    self.note(
                        f"API 请求 #{seq} 上下文超限（约 {effective_orig} / {ctx_tokens} tokens），已自动压缩为约 {effective_compacted} tokens",
                        level="warning",
                    )
                else:
                    self.note(
                        f"API 请求上下文超限（约 {effective_orig} / {ctx_tokens} tokens），已自动压缩为约 {effective_compacted} tokens",
                        level="warning",
                    )

    async def _post_chat_json(
        self,
        http: httpx.AsyncClient,
        task,
        payload: dict[str, Any],
        *,
        default_ctx: int | None = None,
        error_param: str = "input",
        retry_strip_template_kwargs: bool = False,
    ) -> dict[str, Any]:
        stripped_template_kwargs = False
        degraded_reasoning_effort = False
        while True:
            async with http.stream(
                "POST",
                "http://127.0.0.1:8081/v1/chat/completions",
                json=payload,
            ) as response:
                if response.status_code != 200:
                    err_body = await self._read_error_body(response)
                    err = _parse_llama_error(
                        response.status_code,
                        err_body,
                        default_ctx=default_ctx,
                        param=error_param,
                    )
                    if (
                        retry_strip_template_kwargs
                        and err.error_code != "context_length_exceeded"
                        and response.status_code in (400, 422)
                    ):
                        retried, stripped_template_kwargs, degraded_reasoning_effort = (
                            _degrade_reasoning_payload_on_4xx(
                                payload,
                                stripped_template_kwargs=stripped_template_kwargs,
                                degraded_effort=degraded_reasoning_effort,
                            )
                        )
                        if retried:
                            continue
                    raise err
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    task.check()
                    data.extend(chunk)
                    if len(data) > MAX_RESPONSE_BYTES:
                        raise _ColabOnePublicClientError("推理响应超过大小限制")
                return json.loads(data)

    async def _run_compaction_blocks(
        self,
        http: httpx.AsyncClient,
        task,
        model_id: str,
        blocks: list[str],
        instructions: str | None,
        *,
        prior_summary: str = "",
        ctx_tokens: int | None = None,
        max_output_tokens: int | None = None,
        keepalive_cb=None,
        grouped_blocks: list[tuple[int, str]] | None = None,
        on_checkpoint=None,
        status_out: dict[str, Any] | None = None,
    ) -> tuple[str, dict[str, int], dict[str, Any]]:
        if not blocks and not grouped_blocks:
            if status_out is not None:
                status_out["all_chunks_clean"] = True
                status_out["had_clean_update"] = False
                status_out["last_clean_checkpoint"] = None
            return (
                prior_summary.strip() or "No prior conversation history.",
                {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                {},
            )
        configured_ctx = self._active_context_length(model_id)
        effective_ctx = (
            min(configured_ctx, ctx_tokens)
            if isinstance(ctx_tokens, int) and ctx_tokens >= 512
            else configured_ctx
        )
        sys_prompt = COMPACTION_SYSTEM_PROMPT
        if isinstance(instructions, str) and instructions.strip() and effective_ctx >= 1536:
            inst_cap = min(450, max(64, effective_ctx // 12))
            trimmed_inst = clip_text_to_token_budget(instructions.strip(), inst_cap)
            sys_prompt += (
                "\n\nActive session instructions context (for reference, do not copy verbatim):\n"
                + trimmed_inst
            )

        if effective_ctx <= 16384:
            summary_max_tokens = min(1024, max(128, effective_ctx // 6))
        else:
            summary_max_tokens = min(2048, max(1024, effective_ctx // 16))
        if isinstance(max_output_tokens, int) and max_output_tokens >= 128:
            summary_max_tokens = min(summary_max_tokens, max_output_tokens)
        running_summary_cap = min(summary_max_tokens, max(128, effective_ctx // 8))
        reserved_tokens = (
            summary_max_tokens + running_summary_cap + estimate_tokens(sys_prompt) + 128
        )
        avail_tokens = max(128, effective_ctx - reserved_tokens)
        chunk_token_budget = max(128, int(avail_tokens * 0.85))
        if grouped_blocks is not None:
            chunk_pairs = chunk_grouped_transcript_blocks_by_tokens(
                grouped_blocks, chunk_token_budget
            )
        else:
            chunk_pairs = [
                (chunk_text, None)
                for chunk_text in chunk_transcript_blocks_by_tokens(
                    blocks, chunk_token_budget
                )
            ]
        if status_out is not None:
            status_out["chunks_count"] = len(chunk_pairs)

        running_summary = prior_summary.strip()
        total_in = 0
        total_out = 0
        pred_n = 0
        pred_ms = 0.0
        prompt_n = 0
        prompt_ms = 0.0
        use_optional_hints = True
        clean_prefix = True
        all_chunks_clean = True
        had_clean_update = False
        last_clean_checkpoint: int | None = None

        for idx, (chunk_text, checkpoint_idx) in enumerate(chunk_pairs):
            task.check()
            if keepalive_cb is not None:
                await keepalive_cb()
            cur_chunk = chunk_text
            cur_running = (
                clip_text_to_token_budget(running_summary, running_summary_cap)
                if running_summary
                else ""
            )
            cur_max_tokens = summary_max_tokens
            resp_json: dict[str, Any] | None = None
            user_prompt = ""
            shrink_attempts = 0
            while True:
                if not cur_running:
                    user_prompt = (
                        "Compact the following conversation history into a concise continuation "
                        "handoff summary using the six required Markdown sections:\n\n"
                        + cur_chunk
                    )
                else:
                    user_prompt = (
                        "Update the running continuation summary in place by incorporating the "
                        "next segment of conversation history. Preserve all six required Markdown "
                        "sections, keep still-relevant file paths, symbols, verified facts, and "
                        "failed attempts, move completed items out of Exact Next Step, and update "
                        "Exact Next Step.\n\n"
                        f"[RUNNING_SUMMARY]\n{cur_running}\n\n"
                        f"[NEXT_HISTORY_SEGMENT]\n{cur_chunk}"
                    )
                compact_payload: dict[str, Any] = {
                    "model": model_id,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "stream": False,
                    "temperature": 0.2,
                    "max_tokens": cur_max_tokens,
                }
                if use_optional_hints:
                    # Disable chain-of-thought on internal compaction calls and avoid
                    # polluting llama-server's host RAM prompt cache with one-off summaries.
                    compact_payload["reasoning_effort"] = "none"
                    compact_payload["chat_template_kwargs"] = {"enable_thinking": False}
                    compact_payload["cache_prompt"] = False
                try:
                    resp_json = await self._post_chat_json(
                        http,
                        task,
                        compact_payload,
                        default_ctx=effective_ctx,
                        error_param="input",
                    )
                    break
                except ColabOneEngineError as exc:
                    if exc.error_code != "context_length_exceeded":
                        # If a custom GGUF template or future engine rejects optional hints,
                        # fall back cleanly to the minimal OpenAI chat payload once.
                        if use_optional_hints and exc.status_code in (400, 422, 502):
                            use_optional_hints = False
                            continue
                        raise
                    if shrink_attempts >= 2:
                        raise
                    shrink_attempts += 1
                    # Self-heal if CJK/special tokens or smaller real n_ctx caused a chunk to overflow.
                    if (
                        isinstance(exc.context_length, int)
                        and exc.context_length >= 512
                        and exc.context_length < effective_ctx
                    ):
                        effective_ctx = exc.context_length
                    cur_max_tokens = max(128, min(cur_max_tokens // 2, effective_ctx // 6))
                    cur_toks = estimate_tokens(cur_chunk)
                    ratio = 0.55
                    if (
                        isinstance(exc.prompt_tokens, int)
                        and exc.prompt_tokens > 0
                        and effective_ctx > 0
                    ):
                        ratio = min(ratio, max(0.25, (effective_ctx * 0.65) / exc.prompt_tokens))
                    cur_chunk = clip_text_to_token_budget(
                        cur_chunk, max(96, int(cur_toks * ratio))
                    )
                    if cur_running:
                        cur_running = clip_text_to_token_budget(
                            cur_running, max(96, int(estimate_tokens(cur_running) * 0.65))
                        )

            assert resp_json is not None
            choices = resp_json.get("choices") or []
            msg = (choices[0] or {}).get("message") or {} if choices else {}
            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                running_summary = content.strip()
                had_clean_update = True
                if clean_prefix and checkpoint_idx is not None:
                    last_clean_checkpoint = checkpoint_idx
                    if on_checkpoint is not None:
                        on_checkpoint(checkpoint_idx, running_summary)
            else:
                # Model returned no clean summary content (e.g. exhausted tokens inside <think>).
                # Stop publishing checkpoints so we never poison compaction_cache with skipped turns.
                clean_prefix = False
                all_chunks_clean = False
                if not running_summary:
                    fallback = msg.get("reasoning_content") or msg.get("reasoning") or ""
                    if isinstance(fallback, str) and fallback.strip():
                        running_summary = clip_text_to_token_budget(
                            fallback.strip(),
                            min(cur_max_tokens, running_summary_cap),
                        )

            raw_usage = resp_json.get("usage") or {}
            in_tok = raw_usage.get("prompt_tokens")
            if not isinstance(in_tok, int) or in_tok < 0:
                in_tok = estimate_tokens(sys_prompt + user_prompt)
            out_tok = raw_usage.get("completion_tokens")
            if not isinstance(out_tok, int) or out_tok < 0:
                out_tok = estimate_tokens(running_summary)
            total_in += in_tok
            total_out += out_tok

            t = _extract_timings(resp_json)
            if t.get("predicted_n") and t.get("predicted_ms"):
                pred_n += int(t["predicted_n"])
                pred_ms += float(t["predicted_ms"])
            if t.get("prompt_n") and t.get("prompt_ms"):
                prompt_n += int(t["prompt_n"])
                prompt_ms += float(t["prompt_ms"])

        if not running_summary:
            running_summary = "Prior conversation compacted."
            all_chunks_clean = False
        if status_out is not None:
            status_out["all_chunks_clean"] = all_chunks_clean
            status_out["had_clean_update"] = had_clean_update
            status_out["last_clean_checkpoint"] = last_clean_checkpoint
        agg_timings: dict[str, Any] = {}
        if pred_n > 0 and pred_ms > 0:
            agg_timings["predicted_n"] = pred_n
            agg_timings["predicted_ms"] = pred_ms
            agg_timings["predicted_per_second"] = pred_n / (pred_ms / 1000.0)
        if prompt_n > 0 and prompt_ms > 0:
            agg_timings["prompt_n"] = prompt_n
            agg_timings["prompt_ms"] = prompt_ms
            agg_timings["prompt_per_second"] = prompt_n / (prompt_ms / 1000.0)
        return (
            running_summary,
            {
                "input_tokens": total_in,
                "output_tokens": total_out,
                "total_tokens": total_in + total_out,
            },
            agg_timings,
        )

    async def _run_compaction_summary(
        self,
        http: httpx.AsyncClient,
        task,
        model_id: str,
        items: list[dict[str, Any]],
        instructions: str | None,
        *,
        keepalive_cb=None,
        status_out: dict[str, Any] | None = None,
    ) -> tuple[str, dict[str, int], dict[str, Any]]:
        blocks = render_items_for_compaction(items)
        return await self._run_compaction_blocks(
            http,
            task,
            model_id,
            blocks,
            instructions,
            keepalive_cb=keepalive_cb,
            status_out=status_out,
        )

    async def _auto_compact_chat_payload(
        self,
        http: httpx.AsyncClient,
        task,
        model_id: str,
        chat_payload: dict[str, Any],
        *,
        ctx_tokens: int,
        target_input_budget: int,
        instructions: str | None = None,
        force: bool = False,
        keepalive_cb=None,
        allow_cache: bool = True,
        mode: str = "auto",
        max_fit_budget: int | None = None,
    ) -> dict[str, Any]:
        """Three-stage automatic context compactor with policy mode and structured telemetry:
        0. Monotonic pinned-checkpoint hysteresis hold (zero GPU overhead, ~99% KV cache hit).
        1. Semantic-aware pruning of bulky older tool outputs/arguments (zero GPU overhead).
        2. Rolling 6-section anchored semantic summary of older turns with incremental prefix cache.
        3. Extreme single-turn / tail safety clamp so messages always fit inside ctx_tokens.
        """
        comp_started = time.perf_counter()
        raw_msgs = list(chat_payload.get("messages") or [])
        tools = chat_payload.get("tools")
        orig_tokens = estimate_messages_tokens(raw_msgs, tools)

        def _elapsed_ms() -> int:
            return max(0, int(round((time.perf_counter() - comp_started) * 1000)))

        def _noop_result() -> dict[str, Any]:
            return {
                "compacted": False,
                "stage": "",
                "original_tokens": orig_tokens,
                "compacted_tokens": orig_tokens,
                "messages": raw_msgs,
                "extra_usage": None,
                "duration_ms": _elapsed_ms(),
                "cache_hit": False,
                "pruned_tool_outputs_count": 0,
                "summarized_groups_count": 0,
                "retained_groups_count": 0,
                "chunks_count": 0,
                "summary_text": "",
                "before_outline": None,
            }

        if mode == "off" or (not force and orig_tokens <= target_input_budget):
            return _noop_result()

        leading_system, groups = group_chat_messages(raw_msgs)
        sys_hint = instructions
        if not sys_hint and leading_system and isinstance(leading_system.get("content"), str):
            sys_hint = leading_system["content"]
        # Hash BOTH explicit instructions and merged leading_system content (which may contain
        # project-specific leading developer messages) so distinct sessions never collide.
        leading_sys_text = (
            leading_system["content"].strip()
            if leading_system and isinstance(leading_system.get("content"), str)
            else ""
        )
        sys_key_material = f"{(instructions or '').strip()}\n---\n{leading_sys_text}"
        sys_hash = hashlib.sha256(sys_key_material.encode("utf-8")).hexdigest()[:16]

        all_chain_hashes: list[str] = []
        pinned_idx = -1
        pinned_summary = ""

        def ensure_chain_hashes() -> None:
            nonlocal pinned_idx, pinned_summary
            if all_chain_hashes or len(groups) <= 1:
                return
            running_hash = hashlib.sha256(
                f"{model_id}:{ctx_tokens}:{sys_hash}".encode("utf-8")
            ).hexdigest()
            for grp in groups[:-1]:
                running_hash = hashlib.sha256(
                    f"{running_hash}:{hash_message_group(grp)}".encode("utf-8")
                ).hexdigest()
                all_chain_hashes.append(running_hash)
            if allow_cache:
                for i in range(len(all_chain_hashes) - 1, -1, -1):
                    hit = self._compaction_cache_get(all_chain_hashes[i])
                    if hit is not None:
                        pinned_idx = i
                        pinned_summary = hit
                        break

        # Stage 0: Monotonic pinned-checkpoint hysteresis hold BEFORE Stage 1 pruning.
        # If a conversation is already running under a cached summary checkpoint, hold it
        # monotonically while it fits so Stage 1 never bounces back to raw pruned turns and
        # destroys llama-server's KV prefix cache.
        if mode == "auto" and allow_cache and len(groups) > 1 and self._has_compaction_cache():
            ensure_chain_hashes()
            if pinned_idx >= 0 and pinned_summary:
                pinned_msgs = assemble_compacted_chat_messages(
                    leading_system, pinned_summary, groups[pinned_idx + 1 :]
                )
                pinned_tokens = estimate_messages_tokens(pinned_msgs, tools)
                if pinned_tokens <= target_input_budget and pinned_tokens < orig_tokens:
                    sum_cnt = pinned_idx + 1
                    ret_cnt = max(0, len(groups) - sum_cnt)
                    return {
                        "compacted": True,
                        "stage": "cache_hold",
                        "original_tokens": orig_tokens,
                        "compacted_tokens": pinned_tokens,
                        "messages": pinned_msgs,
                        "extra_usage": None,
                        "duration_ms": _elapsed_ms(),
                        "cache_hit": True,
                        "pruned_tool_outputs_count": 0,
                        "summarized_groups_count": sum_cnt,
                        "retained_groups_count": ret_cnt,
                        "chunks_count": 0,
                        "summary_text": pinned_summary,
                        "before_outline": build_compaction_before_outline(
                            raw_msgs,
                            summarized_groups_count=sum_cnt,
                            retained_groups_count=ret_cnt,
                            stage="cache_hold",
                        ),
                    }

        # Stage 1: semantic-aware tool output & locator-preserving argument pruning on older turns.
        pruned_msgs, pruned_changed, prune_stats = prune_older_tool_outputs_with_stats(
            raw_msgs, tools, target_input_budget
        )
        pruned_tokens = estimate_messages_tokens(pruned_msgs, tools)
        pruned_out_cnt = int(prune_stats.get("pruned_tool_outputs_count") or 0)
        pruned_arg_cnt = int(prune_stats.get("pruned_tool_args_count") or 0)
        pruned_tools_list = list(prune_stats.get("pruned_tools") or [])
        pruned_group_indices = list(prune_stats.get("pruned_group_indices") or [])
        # In prune_only mode, accept Stage 1 whenever semantic pruning shrinks the prompt enough to
        # safely fit inside ctx_tokens (in calibrated estimator space) even if above the proactive
        # watermark, so we never discard valid tool pruning and spuriously fail with 400.
        default_fit_limit = ctx_tokens - max(256, min(2048, ctx_tokens // 8))
        prune_accept_limit = (
            max(
                target_input_budget,
                int(max_fit_budget)
                if isinstance(max_fit_budget, int) and max_fit_budget > 0
                else default_fit_limit,
            )
            if mode == "prune_only"
            else target_input_budget
        )
        if (
            pruned_changed
            and pruned_tokens < orig_tokens
            and pruned_tokens <= prune_accept_limit
        ):
            prune_lines = [
                "## Semantic Tool Pruning (Zero-LLM Stage 1)",
                f"- Pruned {pruned_out_cnt} older tool outputs and {pruned_arg_cnt} oversized tool arguments while preserving recent turns verbatim.",
            ]
            for pt in pruned_tools_list[:8]:
                prune_lines.append(
                    f"- `{pt.get('name', 'tool')}`: ~{pt.get('orig_tokens', 0)} to ~{pt.get('pruned_tokens', 0)} tokens"
                )
            return {
                "compacted": True,
                "stage": "prune",
                "original_tokens": orig_tokens,
                "compacted_tokens": pruned_tokens,
                "messages": pruned_msgs,
                "extra_usage": None,
                "duration_ms": _elapsed_ms(),
                "cache_hit": False,
                "pruned_tool_outputs_count": pruned_out_cnt,
                "summarized_groups_count": 0,
                "retained_groups_count": len(groups),
                "chunks_count": 0,
                "summary_text": "\n".join(prune_lines),
                "before_outline": build_compaction_before_outline(
                    raw_msgs,
                    retained_groups_count=len(groups),
                    pruned_tools=pruned_tools_list,
                    pruned_group_indices=pruned_group_indices,
                    stage="prune",
                ),
            }

        # In prune_only mode, never fall through to LLM summarization or hard truncation.
        if mode == "prune_only":
            return _noop_result()

        # Stage 2: rolling 6-section anchored semantic summary of older atomic turn groups + hysteresis reset.
        candidate_msgs = pruned_msgs if pruned_changed else raw_msgs
        effective_pruned_out_cnt = pruned_out_cnt if pruned_changed else 0
        effective_pruned_tools = list(pruned_tools_list) if pruned_changed else []
        effective_pruned_group_indices: list[int] | None = (
            list(pruned_group_indices) if pruned_changed else None
        )
        extra_usage: dict[str, int] | None = None
        had_summary = False
        final_summary_text = ""
        final_summarized_groups = 0
        final_retained_groups = len(groups)
        final_chunks_count = 0
        final_cache_hit = False

        if len(groups) > 1:
            ensure_chain_hashes()
            # Hysteresis reset (or cold start): split back down to the low-water mark so the next
            # sequence of turns enjoys a wide append-only runway before compaction fires again.
            summary_reserve = (
                max(256, estimate_tokens(pinned_summary) + 64)
                if pinned_summary
                else None
            )
            older_groups, recent_groups = split_groups_for_summary(
                leading_system,
                groups,
                tools,
                target_input_budget,
                summary_reserve=summary_reserve,
            )
            split_at = len(older_groups)
            # Never step backward past an existing pinned checkpoint (would discard cache and trigger
            # a full cold re-summarization). If split_at <= pinned_idx + 1, advance smoothly past
            # pinned_idx + 1 only as far as needed to satisfy target_input_budget while keeping as
            # many recent turns verbatim as fit.
            if pinned_idx >= 0 and split_at <= pinned_idx + 1:
                tail_start = pinned_idx + 1
                if len(groups) - tail_start >= 2:
                    tools_and_sys = estimate_messages_tokens(
                        [leading_system] if leading_system else [], tools
                    )
                    base_toks = tools_and_sys + (summary_reserve or 512)
                    chosen_split = len(groups) - 1
                    for cand_split in range(tail_start + 1, len(groups)):
                        cand_tail_toks = estimate_messages_tokens(
                            [m for grp in groups[cand_split:] for m in grp], None
                        )
                        if base_toks + cand_tail_toks <= target_input_budget:
                            chosen_split = cand_split
                            break
                    split_at = chosen_split
                else:
                    split_at = tail_start
                older_groups = groups[:split_at]
                recent_groups = groups[split_at:]

            older_tokens = (
                estimate_messages_tokens([m for grp in older_groups for m in grp], None)
                if older_groups
                else 0
            )
            # Only invoke LLM summarization when older turns are substantial enough to benefit from compression.
            if older_groups and older_tokens > 320:
                chain_hashes = all_chain_hashes[:split_at]
                cached_idx = -1
                prior_summary = ""
                if allow_cache:
                    for i in range(len(chain_hashes) - 1, -1, -1):
                        hit = self._compaction_cache_get(chain_hashes[i])
                        if hit is not None:
                            cached_idx = i
                            prior_summary = hit
                            break

                summary_text = ""
                should_cache_final = False
                skip_stage2_summary = False
                if cached_idx == len(chain_hashes) - 1 and prior_summary:
                    summary_text = prior_summary
                    final_cache_hit = True
                else:
                    delta_groups = older_groups[cached_idx + 1 :]
                    grouped_blocks: list[tuple[int, str]] = []
                    delta_tokens = 0
                    for offset, grp in enumerate(delta_groups):
                        grp_idx = cached_idx + 1 + offset
                        delta_tokens += estimate_messages_tokens(grp, None)
                        for blk in render_chat_messages_for_compaction(grp):
                            grouped_blocks.append((grp_idx, blk))

                    # Only skip an incremental LLM round-trip for a tiny delta (<= 256 tokens)
                    # when fast tool-output pruning on prior_summary + full tail already fits
                    # target_input_budget with ZERO dropped turns. Otherwise summarize delta_groups
                    # so concise instructions in delta_groups are never silently dropped by Stage 3a.
                    shortcut_pruned_msgs: list[dict[str, Any]] | None = None
                    shortcut_stats: dict[str, Any] = {}
                    if prior_summary and delta_tokens <= 256:
                        candidate_tail_msgs = assemble_compacted_chat_messages(
                            leading_system, prior_summary, groups[cached_idx + 1 :]
                        )
                        pruned_cand, pruned_cand_changed, shortcut_stats = (
                            prune_older_tool_outputs_with_stats(
                                candidate_tail_msgs, tools, target_input_budget
                            )
                        )
                        if (
                            pruned_cand_changed
                            and estimate_messages_tokens(pruned_cand, tools) <= target_input_budget
                        ):
                            shortcut_pruned_msgs = pruned_cand

                    if shortcut_pruned_msgs is not None:
                        sum_cnt = cached_idx + 1
                        ret_cnt = max(0, len(groups) - sum_cnt)
                        return {
                            "compacted": True,
                            "stage": "cache_hold",
                            "original_tokens": orig_tokens,
                            "compacted_tokens": estimate_messages_tokens(shortcut_pruned_msgs, tools),
                            "messages": shortcut_pruned_msgs,
                            "extra_usage": None,
                            "duration_ms": _elapsed_ms(),
                            "cache_hit": True,
                            "pruned_tool_outputs_count": int(
                                shortcut_stats.get("pruned_tool_outputs_count") or 0
                            ),
                            "summarized_groups_count": sum_cnt,
                            "retained_groups_count": ret_cnt,
                            "chunks_count": 0,
                            "summary_text": prior_summary,
                            "before_outline": build_compaction_before_outline(
                                raw_msgs,
                                summarized_groups_count=sum_cnt,
                                retained_groups_count=ret_cnt,
                                pruned_tools=list(shortcut_stats.get("pruned_tools") or []),
                                stage="cache_hold",
                            ),
                        }

                    summary_ceiling = (
                        2048
                        if ctx_tokens >= 32768
                        else (1536 if ctx_tokens >= 24576 else 1024)
                    )
                    if prior_summary:
                        prior_toks = estimate_tokens(prior_summary)
                        summary_out_cap = min(
                            summary_ceiling,
                            max(256, prior_toks + min(512, max(128, delta_tokens // 3))),
                        )
                        if delta_tokens > 0:
                            summary_out_cap = min(
                                summary_out_cap,
                                max(256, prior_toks + max(0, delta_tokens - 128)),
                            )
                    else:
                        summary_out_cap = min(summary_ceiling, max(192, older_tokens // 2))

                    # Request slightly tighter real BPE output cap when cap is at ceiling so
                    # normal high-vocab (e.g. Qwen3 ~0.84x) summaries stay under heuristic clip.
                    if summary_out_cap >= 1920:
                        request_max_tokens = min(1792, summary_out_cap)
                    elif summary_out_cap >= 1440:
                        request_max_tokens = min(1344, summary_out_cap)
                    elif summary_out_cap >= 960:
                        request_max_tokens = min(896, summary_out_cap)
                    else:
                        request_max_tokens = summary_out_cap
                    hard_clip_limit = summary_out_cap

                    # Cumulative token count for each older_groups prefix so intermediate checkpoints
                    # are only cached when they provide genuine net compression over that prefix.
                    prefix_tokens_by_idx: list[int] = []
                    cum_prefix_toks = 0
                    for grp in older_groups:
                        cum_prefix_toks += estimate_messages_tokens(grp, None)
                        prefix_tokens_by_idx.append(cum_prefix_toks)

                    def bound_summary(text: str) -> str:
                        if estimate_tokens(text) > hard_clip_limit:
                            return clip_text_to_token_budget(text, hard_clip_limit)
                        return text

                    def cache_intermediate(grp_idx: int, partial_summary: str) -> None:
                        # Cache strict intermediate checkpoints immediately when they strictly
                        # compress the covered prefix; the final checkpoint chain_hashes[-1]
                        # is cached only after all_clean and net-savings checks pass below.
                        if allow_cache and 0 <= grp_idx < len(chain_hashes) - 1:
                            bounded = bound_summary(partial_summary)
                            prefix_toks = prefix_tokens_by_idx[grp_idx]
                            if prefix_toks > 320 and estimate_tokens(bounded) < prefix_toks:
                                self._compaction_cache_put(chain_hashes[grp_idx], bounded)

                    compact_status: dict[str, Any] = {}
                    summary_text, extra_usage, _ = await self._run_compaction_blocks(
                        http,
                        task,
                        model_id,
                        [blk for _, blk in grouped_blocks],
                        sys_hint,
                        prior_summary=prior_summary,
                        ctx_tokens=ctx_tokens,
                        max_output_tokens=request_max_tokens,
                        keepalive_cb=keepalive_cb,
                        grouped_blocks=grouped_blocks,
                        on_checkpoint=cache_intermediate,
                        status_out=compact_status,
                    )
                    final_chunks_count = int(compact_status.get("chunks_count") or 0)
                    all_clean = bool(compact_status.get("all_chunks_clean"))
                    had_clean_update = bool(compact_status.get("had_clean_update"))
                    last_clean_ckpt = compact_status.get("last_clean_checkpoint")
                    if not prior_summary and not had_clean_update:
                        # Cold-start compaction produced zero clean summaries (only boilerplate or
                        # raw CoT fallback): fall through to Stage 3 truncation on raw/pruned turns
                        # instead of replacing the entire history with empty boilerplate.
                        skip_stage2_summary = True
                    elif not all_clean:
                        # Partial failure: preserve every unsummarized group after the last clean
                        # checkpoint (or prior_summary's cached_idx) so no turns are silently dropped.
                        if isinstance(last_clean_ckpt, int) and last_clean_ckpt > cached_idx:
                            summary_text = bound_summary(summary_text)
                            recent_groups = groups[last_clean_ckpt + 1 :]
                        elif prior_summary:
                            summary_text = prior_summary
                            recent_groups = groups[cached_idx + 1 :]
                        else:
                            skip_stage2_summary = True
                    else:
                        summary_text = bound_summary(summary_text)
                        should_cache_final = allow_cache

                if not skip_stage2_summary:
                    summarized_msgs = assemble_compacted_chat_messages(
                        leading_system, summary_text, recent_groups
                    )
                    sum_tokens = estimate_messages_tokens(summarized_msgs, tools)
                    if sum_tokens < orig_tokens:
                        if should_cache_final:
                            self._compaction_cache_put(chain_hashes[-1], summary_text)
                        had_summary = True
                        final_summary_text = summary_text
                        final_retained_groups = len(recent_groups)
                        final_summarized_groups = max(0, len(groups) - len(recent_groups))
                        candidate_msgs = summarized_msgs
                        effective_pruned_out_cnt = 0
                        effective_pruned_tools = []
                        effective_pruned_group_indices = None
                        resolved_stage = "cache_hold" if final_cache_hit else "summary"
                        if sum_tokens <= target_input_budget:
                            return {
                                "compacted": True,
                                "stage": resolved_stage,
                                "original_tokens": orig_tokens,
                                "compacted_tokens": sum_tokens,
                                "messages": summarized_msgs,
                                "extra_usage": extra_usage,
                                "duration_ms": _elapsed_ms(),
                                "cache_hit": final_cache_hit,
                                "pruned_tool_outputs_count": 0,
                                "summarized_groups_count": final_summarized_groups,
                                "retained_groups_count": final_retained_groups,
                                "chunks_count": final_chunks_count,
                                "summary_text": final_summary_text,
                                "before_outline": build_compaction_before_outline(
                                    raw_msgs,
                                    summarized_groups_count=final_summarized_groups,
                                    retained_groups_count=final_retained_groups,
                                    stage=resolved_stage,
                                ),
                            }
                        # Before dropping entire recent turns in Stage 3, prune bulky tool outputs inside recent_groups.
                        pruned_sum_msgs, pruned_sum_changed, tail_prune_stats = (
                            prune_older_tool_outputs_with_stats(
                                summarized_msgs, tools, target_input_budget
                            )
                        )
                        if pruned_sum_changed:
                            pruned_sum_tokens = estimate_messages_tokens(pruned_sum_msgs, tools)
                            candidate_msgs = pruned_sum_msgs
                            effective_pruned_out_cnt = int(
                                tail_prune_stats.get("pruned_tool_outputs_count") or 0
                            )
                            effective_pruned_tools = list(
                                tail_prune_stats.get("pruned_tools") or []
                            )
                            if pruned_sum_tokens <= target_input_budget:
                                return {
                                    "compacted": True,
                                    "stage": resolved_stage,
                                    "original_tokens": orig_tokens,
                                    "compacted_tokens": pruned_sum_tokens,
                                    "messages": pruned_sum_msgs,
                                    "extra_usage": extra_usage,
                                    "duration_ms": _elapsed_ms(),
                                    "cache_hit": final_cache_hit,
                                    "pruned_tool_outputs_count": effective_pruned_out_cnt,
                                    "summarized_groups_count": final_summarized_groups,
                                    "retained_groups_count": final_retained_groups,
                                    "chunks_count": final_chunks_count,
                                    "summary_text": final_summary_text,
                                    "before_outline": build_compaction_before_outline(
                                        raw_msgs,
                                        summarized_groups_count=final_summarized_groups,
                                        retained_groups_count=final_retained_groups,
                                        pruned_tools=effective_pruned_tools,
                                        stage=resolved_stage,
                                    ),
                                }

        # Stage 3: extreme clamp for oversized single messages / system prompts / final tool outputs.
        clamped_msgs, clamped_changed = truncate_messages_to_budget(
            candidate_msgs, tools, target_input_budget
        )
        if not (clamped_changed or had_summary or pruned_changed):
            return _noop_result()
        clamped_tokens = estimate_messages_tokens(clamped_msgs, tools)
        final_stage = (
            "truncate"
            if clamped_changed
            else (("cache_hold" if final_cache_hit else "summary") if had_summary else "prune")
        )
        if final_summary_text:
            fallback_summary_text = final_summary_text
        elif final_stage == "prune":
            prune_lines = [
                "## Semantic Tool Pruning (Zero-LLM Stage 1)",
                f"- Pruned {effective_pruned_out_cnt} older tool outputs while preserving recent turns verbatim.",
            ]
            for pt in effective_pruned_tools[:8]:
                prune_lines.append(
                    f"- `{pt.get('name', 'tool')}`: ~{pt.get('orig_tokens', 0)} to ~{pt.get('pruned_tokens', 0)} tokens"
                )
            fallback_summary_text = "\n".join(prune_lines)
        else:
            fallback_summary_text = (
                "## Safety Clamp Truncation (Stage 3)\n"
                f"- Reduced oversized payload from ~{orig_tokens} to ~{clamped_tokens} tokens to fit active context window."
            )
        return {
            "compacted": True,
            "stage": final_stage,
            "original_tokens": orig_tokens,
            "compacted_tokens": clamped_tokens,
            "messages": clamped_msgs,
            "extra_usage": extra_usage,
            "duration_ms": _elapsed_ms(),
            "cache_hit": final_cache_hit,
            "pruned_tool_outputs_count": effective_pruned_out_cnt,
            "summarized_groups_count": final_summarized_groups,
            "retained_groups_count": final_retained_groups,
            "chunks_count": final_chunks_count,
            "summary_text": fallback_summary_text,
            "before_outline": build_compaction_before_outline(
                raw_msgs,
                summarized_groups_count=final_summarized_groups,
                retained_groups_count=final_retained_groups,
                pruned_tools=effective_pruned_tools,
                pruned_group_indices=effective_pruned_group_indices,
                stage=final_stage,
            ),
        }

    def chat(
        self,
        body,
        *,
        auto_compact: bool = True,
        compact_mode_override: str | None = None,
        _return_slot: bool = False,
    ):
        raw = body.model_dump(exclude_none=True) if hasattr(body, "model_dump") else body
        model, stream, payload = normalize_chat_request(raw)
        client_upstream_effort = (
            payload.get("reasoning_effort")
            if isinstance(payload.get("reasoning_effort"), str)
            else None
        )
        raw_effort_val = None
        if isinstance(raw, dict):
            if raw.get("reasoning_effort") is not None:
                raw_effort_val = raw.get("reasoning_effort")
            elif isinstance(raw.get("reasoning"), dict):
                raw_effort_val = raw["reasoning"].get("effort")
        raw_effort_in = parse_colabone_reasoning_effort(
            raw_effort_val, allow_auto=False
        )
        if raw_effort_in is None and isinstance(raw_effort_val, str) and raw_effort_val.strip():
            raw_effort_in = raw_effort_val.strip().lower()
        client_raw_effort = (
            raw_effort_in if raw_effort_in is not None else client_upstream_effort
        )
        client_wants_usage = bool(
            stream
            and isinstance(raw, dict)
            and isinstance(raw.get("stream_options"), dict)
            and raw["stream_options"].get("include_usage") is True
        )
        upstream_payload = dict(payload)
        if stream:
            upstream_payload["stream_options"] = {"include_usage": True}
        est_prompt_tokens = estimate_messages_tokens(
            payload.get("messages") or [], payload.get("tools")
        )
        metric, acc = self._init_slot_metric("chat", model, stream)
        slot: dict[str, Any] = {
            "kind": "chat",
            "stream": stream,
            "result": None,
            "error_info": None,
            "queue": queue.Queue(maxsize=256),
            "metric": metric,
            "acc": acc,
        }

        def run(task):
            async def consume():
                from server.runtime import ColabOneCancelledError

                loop, current = asyncio.get_running_loop(), asyncio.current_task()
                _set_task_cancel_hook(
                    task, lambda: loop.call_soon_threadsafe(current.cancel)
                )
                cur_est_prompt = est_prompt_tokens
                cal_key = ""
                try:
                    task.check()
                    async with asyncio.timeout(600 if stream else 300):
                        async with httpx.AsyncClient(
                            trust_env=False,
                            transport=self.runtime.chat_transport,
                            timeout=httpx.Timeout(300, connect=10),
                        ) as http:
                            internal_model = slot.get("internal_model") or model
                            active_profile = self.active_reasoning_profile(internal_model)
                            ctx_tokens = self._active_context_length(internal_model)
                            effective_ctx = ctx_tokens
                            cal_key = self._calibration_key(internal_model, effective_ctx)
                            (
                                eff_upstream_effort,
                                raw_reasoning_effort,
                                reasoning_policy_applied,
                                reasoning_forced_override,
                            ) = self._resolve_effective_reasoning_effort(
                                client_upstream_effort, client_raw_effort
                            )
                            adapt_target_effort = (
                                eff_upstream_effort
                                if reasoning_policy_applied
                                else (raw_reasoning_effort or eff_upstream_effort)
                            )
                            if reasoning_policy_applied or adapt_target_effort is not None:
                                _apply_reasoning_effort_to_payload(
                                    upstream_payload,
                                    adapt_target_effort,
                                    forced_override=reasoning_forced_override,
                                    profile=active_profile,
                                    from_policy=reasoning_policy_applied,
                                )
                            explicit_max_tokens = _clamp_upstream_max_tokens(
                                upstream_payload, effective_ctx
                            )
                            effective_mode, effective_trigger_pct, header_override = (
                                self._resolve_effective_compaction_policy(
                                    auto_compact=auto_compact,
                                    compact_mode_override=compact_mode_override,
                                )
                            )
                            compaction_enabled = effective_mode != "off"
                            target_budget = _compute_target_input_budget(
                                effective_ctx,
                                explicit_max_tokens,
                                reasoning_effort=raw_reasoning_effort,
                                extra_reserve=self._get_output_reserve_boost(cal_key),
                                trigger_pct=effective_trigger_pct,
                            )

                            if (
                                compaction_enabled
                                and self.runtime.chat_transport is None
                                and not self._has_token_scale(cal_key)
                                and cur_est_prompt >= int(target_budget * 0.45)
                            ):
                                probed = await self._probe_exact_prompt_tokens(
                                    http,
                                    upstream_payload.get("messages") or [],
                                    upstream_payload.get("tools"),
                                )
                                task.check()
                                if probed is not None:
                                    self._observe_real_prompt_tokens(
                                        cal_key,
                                        cur_est_prompt,
                                        probed,
                                        allow_downward=False,
                                    )

                            scale = self._get_token_scale(cal_key)
                            calibrated_prompt = int(math.ceil(cur_est_prompt * scale))
                            chat_auto_compacted = False

                            async def send_keepalive():
                                if stream:
                                    await self._enqueue(slot, task, b": compacting\n\n")

                            if compaction_enabled and calibrated_prompt > target_budget:
                                est_target_budget = max(256, int(target_budget / scale))
                                est_fit_budget = _compute_prune_fit_budget(
                                    effective_ctx, scale, est_target_budget
                                )
                                comp_res = await self._auto_compact_chat_payload(
                                    http,
                                    task,
                                    internal_model,
                                    upstream_payload,
                                    ctx_tokens=effective_ctx,
                                    target_input_budget=est_target_budget,
                                    keepalive_cb=send_keepalive,
                                    mode=effective_mode,
                                    max_fit_budget=est_fit_budget,
                                )
                                if comp_res["compacted"]:
                                    upstream_payload["messages"] = comp_res["messages"]
                                    cur_est_prompt = comp_res["compacted_tokens"]
                                    chat_auto_compacted = True
                                    self._record_compaction_metric(
                                        slot,
                                        original_tokens=max(
                                            calibrated_prompt,
                                            int(math.ceil(comp_res["original_tokens"] * scale)),
                                        ),
                                        compacted_tokens=int(math.ceil(cur_est_prompt * scale)),
                                        stage=comp_res["stage"],
                                        ctx_tokens=ctx_tokens,
                                        trigger="proactive",
                                        policy_mode=effective_mode,
                                        header_override=header_override,
                                        trigger_budget_tokens=target_budget,
                                        duration_ms=comp_res.get("duration_ms"),
                                        cache_hit=bool(comp_res.get("cache_hit")),
                                        pruned_tool_outputs_count=int(
                                            comp_res.get("pruned_tool_outputs_count") or 0
                                        ),
                                        summarized_groups_count=int(
                                            comp_res.get("summarized_groups_count") or 0
                                        ),
                                        retained_groups_count=int(
                                            comp_res.get("retained_groups_count") or 0
                                        ),
                                        chunks_count=int(comp_res.get("chunks_count") or 0),
                                        summary_text=str(comp_res.get("summary_text") or ""),
                                        before_outline=comp_res.get("before_outline"),
                                    )

                            if stream:
                                reactive_retried = False
                                stripped_template_kwargs = False
                                degraded_reasoning_effort = False
                                while True:
                                    async with http.stream(
                                        "POST",
                                        "http://127.0.0.1:8081/v1/chat/completions",
                                        json=upstream_payload,
                                    ) as response:
                                        if response.status_code != 200:
                                            err_body = await self._read_error_body(response)
                                            err = _parse_llama_error(
                                                response.status_code,
                                                err_body,
                                                default_ctx=ctx_tokens,
                                                param="messages",
                                            )
                                            if (
                                                err.error_code != "context_length_exceeded"
                                                and response.status_code in (400, 422)
                                            ):
                                                (
                                                    retried,
                                                    stripped_template_kwargs,
                                                    degraded_reasoning_effort,
                                                ) = _degrade_reasoning_payload_on_4xx(
                                                    upstream_payload,
                                                    stripped_template_kwargs=stripped_template_kwargs,
                                                    degraded_effort=degraded_reasoning_effort,
                                                )
                                                if retried:
                                                    continue
                                            if err.error_code == "context_length_exceeded":
                                                real_ctx = err.context_length or effective_ctx
                                                if real_ctx != effective_ctx:
                                                    effective_ctx = real_ctx
                                                    cal_key = self._calibration_key(
                                                        internal_model, effective_ctx
                                                    )
                                                self._observe_real_prompt_tokens(
                                                    cal_key, cur_est_prompt, err.prompt_tokens
                                                )
                                            if (
                                                compaction_enabled
                                                and not reactive_retried
                                                and err.error_code == "context_length_exceeded"
                                            ):
                                                reactive_retried = True
                                                real_ctx = effective_ctx
                                                real_in = err.prompt_tokens or int(
                                                    math.ceil(
                                                        cur_est_prompt
                                                        * self._get_token_scale(cal_key)
                                                    )
                                                )
                                                tight_budget = _compute_reactive_tight_budget(
                                                    real_ctx,
                                                    cur_est_prompt,
                                                    err.prompt_tokens,
                                                    explicit_max_tokens,
                                                    reasoning_effort=raw_reasoning_effort,
                                                )
                                                reactive_scale = self._get_token_scale(cal_key)
                                                reactive_fit_budget = _compute_prune_fit_budget(
                                                    real_ctx,
                                                    reactive_scale,
                                                    tight_budget,
                                                    est_prompt=cur_est_prompt,
                                                    real_prompt=err.prompt_tokens,
                                                )
                                                comp_res = await self._auto_compact_chat_payload(
                                                    http,
                                                    task,
                                                    internal_model,
                                                    upstream_payload,
                                                    ctx_tokens=real_ctx,
                                                    target_input_budget=tight_budget,
                                                    force=True,
                                                    keepalive_cb=send_keepalive,
                                                    allow_cache=not chat_auto_compacted,
                                                    mode=effective_mode,
                                                    max_fit_budget=reactive_fit_budget,
                                                )
                                                if comp_res["compacted"]:
                                                    upstream_payload["messages"] = comp_res["messages"]
                                                    cur_est_prompt = comp_res["compacted_tokens"]
                                                    chat_auto_compacted = True
                                                    new_scale = self._get_token_scale(cal_key)
                                                    self._record_compaction_metric(
                                                        slot,
                                                        original_tokens=max(
                                                            real_in,
                                                            int(
                                                                math.ceil(
                                                                    comp_res["original_tokens"]
                                                                    * new_scale
                                                                )
                                                            ),
                                                        ),
                                                        compacted_tokens=int(
                                                            math.ceil(cur_est_prompt * new_scale)
                                                        ),
                                                        stage=comp_res["stage"],
                                                        ctx_tokens=real_ctx,
                                                        trigger="reactive_overflow",
                                                        policy_mode=effective_mode,
                                                        header_override=header_override,
                                                        trigger_budget_tokens=int(
                                                            math.ceil(tight_budget * new_scale)
                                                        ),
                                                        duration_ms=comp_res.get("duration_ms"),
                                                        cache_hit=bool(comp_res.get("cache_hit")),
                                                        pruned_tool_outputs_count=int(
                                                            comp_res.get("pruned_tool_outputs_count")
                                                            or 0
                                                        ),
                                                        summarized_groups_count=int(
                                                            comp_res.get("summarized_groups_count")
                                                            or 0
                                                        ),
                                                        retained_groups_count=int(
                                                            comp_res.get("retained_groups_count")
                                                            or 0
                                                        ),
                                                        chunks_count=int(
                                                            comp_res.get("chunks_count") or 0
                                                        ),
                                                        summary_text=str(
                                                            comp_res.get("summary_text") or ""
                                                        ),
                                                        before_outline=comp_res.get(
                                                            "before_outline"
                                                        ),
                                                    )
                                                    continue
                                            raise err

                                        finished = False
                                        done_frame: bytes | None = None
                                        async for line in self._iter_sse_lines_bounded(response, task):
                                            task.check()
                                            if not line.startswith("data:"):
                                                continue
                                            raw_data = line[5:].strip()
                                            if raw_data == "[DONE]":
                                                finished = True
                                                done_frame = (line + "\n\n").encode("utf-8")
                                                break
                                            suppress_chunk = False
                                            out_line = line
                                            if raw_data:
                                                try:
                                                    chunk = json.loads(raw_data)
                                                except ValueError:
                                                    chunk = None
                                                if isinstance(chunk, dict):
                                                    self._record_stream_delta(
                                                        slot, chunk, time.perf_counter()
                                                    )
                                                    if (
                                                        not client_wants_usage
                                                        and not (chunk.get("choices") or [])
                                                        and (
                                                            chunk.get("usage") is not None
                                                            or chunk.get("timings") is not None
                                                        )
                                                    ):
                                                        suppress_chunk = True
                                                    elif (
                                                        "model" in chunk
                                                        and slot.get("public_model")
                                                        and chunk.get("model") != slot["public_model"]
                                                    ):
                                                        rewritten = dict(chunk)
                                                        rewritten["model"] = slot["public_model"]
                                                        out_line = "data: " + json.dumps(
                                                            rewritten, ensure_ascii=False
                                                        )
                                            if not suppress_chunk:
                                                await self._enqueue(
                                                    slot, task, (out_line + "\n\n").encode("utf-8")
                                                )
                                        if not finished:
                                            raise _ColabOnePublicClientError("推理连接提前中断")
                                    break
                                real_in, allow_downward = _authoritative_prompt_tokens(
                                    acc.get("prompt_tokens"),
                                    acc.get("timings"),
                                )
                                real_out = acc.get("completion_tokens")
                                if real_out is None:
                                    real_out = acc.get("timings", {}).get("predicted_n")
                                self._observe_real_prompt_tokens(
                                    cal_key,
                                    cur_est_prompt,
                                    real_in,
                                    allow_downward=allow_downward,
                                )
                                if _is_context_exhausted_length_stop(
                                    acc.get("finish_reason"),
                                    real_in,
                                    real_out,
                                    effective_ctx,
                                    explicit_max_tokens,
                                ):
                                    self._record_context_exhaustion_pressure(
                                        cal_key, effective_ctx
                                    )
                                seppia_timings = (
                                    await self._fetch_seppia_last_request_timings(
                                        http,
                                        existing_timings=acc.get("timings"),
                                        expected_prompt_tokens=acc.get("prompt_tokens"),
                                        expected_completion_tokens=acc.get(
                                            "completion_tokens"
                                        ),
                                    )
                                )
                                self._finalize_request(
                                    slot,
                                    state="completed",
                                    timings_override=seppia_timings,
                                    fallback_prompt_tokens=int(
                                        math.ceil(cur_est_prompt * self._get_token_scale(cal_key))
                                    ),
                                )
                                with self.lock:
                                    slot["terminal_emitted"] = True
                                if done_frame is not None:
                                    await self._enqueue(slot, task, done_frame)
                            else:
                                try:
                                    result_json = await self._post_chat_json(
                                        http,
                                        task,
                                        upstream_payload,
                                        default_ctx=effective_ctx,
                                        error_param="messages",
                                        retry_strip_template_kwargs=True,
                                    )
                                except ColabOneEngineError as err:
                                    if err.error_code == "context_length_exceeded":
                                        real_ctx = err.context_length or effective_ctx
                                        if real_ctx != effective_ctx:
                                            effective_ctx = real_ctx
                                            cal_key = self._calibration_key(
                                                internal_model, effective_ctx
                                            )
                                        self._observe_real_prompt_tokens(
                                            cal_key, cur_est_prompt, err.prompt_tokens
                                        )
                                    if compaction_enabled and err.error_code == "context_length_exceeded":
                                        real_ctx = effective_ctx
                                        real_in = err.prompt_tokens or int(
                                            math.ceil(
                                                cur_est_prompt * self._get_token_scale(cal_key)
                                            )
                                        )
                                        tight_budget = _compute_reactive_tight_budget(
                                            real_ctx,
                                            cur_est_prompt,
                                            err.prompt_tokens,
                                            explicit_max_tokens,
                                            reasoning_effort=raw_reasoning_effort,
                                        )
                                        reactive_scale = self._get_token_scale(cal_key)
                                        reactive_fit_budget = _compute_prune_fit_budget(
                                            real_ctx,
                                            reactive_scale,
                                            tight_budget,
                                            est_prompt=cur_est_prompt,
                                            real_prompt=err.prompt_tokens,
                                        )
                                        comp_res = await self._auto_compact_chat_payload(
                                            http,
                                            task,
                                            internal_model,
                                            upstream_payload,
                                            ctx_tokens=real_ctx,
                                            target_input_budget=tight_budget,
                                            force=True,
                                            allow_cache=not chat_auto_compacted,
                                            mode=effective_mode,
                                            max_fit_budget=reactive_fit_budget,
                                        )
                                        if not comp_res["compacted"]:
                                            raise
                                        upstream_payload["messages"] = comp_res["messages"]
                                        cur_est_prompt = comp_res["compacted_tokens"]
                                        chat_auto_compacted = True
                                        new_scale = self._get_token_scale(cal_key)
                                        self._record_compaction_metric(
                                            slot,
                                            original_tokens=max(
                                                real_in,
                                                int(
                                                    math.ceil(
                                                        comp_res["original_tokens"] * new_scale
                                                    )
                                                ),
                                            ),
                                            compacted_tokens=int(
                                                math.ceil(cur_est_prompt * new_scale)
                                            ),
                                            stage=comp_res["stage"],
                                            ctx_tokens=real_ctx,
                                            trigger="reactive_overflow",
                                            policy_mode=effective_mode,
                                            header_override=header_override,
                                            trigger_budget_tokens=int(
                                                math.ceil(tight_budget * new_scale)
                                            ),
                                            duration_ms=comp_res.get("duration_ms"),
                                            cache_hit=bool(comp_res.get("cache_hit")),
                                            pruned_tool_outputs_count=int(
                                                comp_res.get("pruned_tool_outputs_count") or 0
                                            ),
                                            summarized_groups_count=int(
                                                comp_res.get("summarized_groups_count") or 0
                                            ),
                                            retained_groups_count=int(
                                                comp_res.get("retained_groups_count") or 0
                                            ),
                                            chunks_count=int(comp_res.get("chunks_count") or 0),
                                            summary_text=str(comp_res.get("summary_text") or ""),
                                            before_outline=comp_res.get("before_outline"),
                                        )
                                        result_json = await self._post_chat_json(
                                            http,
                                            task,
                                            upstream_payload,
                                            default_ctx=real_ctx,
                                            error_param="messages",
                                            retry_strip_template_kwargs=True,
                                        )
                                    else:
                                        raise
                                usage_in, real_out = _extract_usage(result_json)
                                res_timings = _extract_timings(result_json)
                                real_in, allow_downward = _authoritative_prompt_tokens(
                                    usage_in, res_timings
                                )
                                if real_out is None:
                                    real_out = res_timings.get("predicted_n")
                                self._observe_real_prompt_tokens(
                                    cal_key,
                                    cur_est_prompt,
                                    real_in,
                                    allow_downward=allow_downward,
                                )
                                if _is_context_exhausted_length_stop(
                                    _extract_choice_finish_reason(result_json),
                                    real_in,
                                    real_out,
                                    effective_ctx,
                                    explicit_max_tokens,
                                ):
                                    new_boost = self._record_context_exhaustion_pressure(
                                        cal_key, effective_ctx
                                    )
                                    if compaction_enabled:
                                        new_scale = self._get_token_scale(cal_key)
                                        retry_target = _compute_target_input_budget(
                                            effective_ctx,
                                            explicit_max_tokens,
                                            reasoning_effort=raw_reasoning_effort,
                                            extra_reserve=new_boost,
                                            trigger_pct=effective_trigger_pct,
                                        )
                                        est_retry_target = max(
                                            256,
                                            min(
                                                int(retry_target / new_scale),
                                                int(cur_est_prompt * 0.72),
                                            ),
                                        )
                                        comp_res = await self._auto_compact_chat_payload(
                                            http,
                                            task,
                                            internal_model,
                                            upstream_payload,
                                            ctx_tokens=effective_ctx,
                                            target_input_budget=est_retry_target,
                                            force=True,
                                            allow_cache=not chat_auto_compacted,
                                            mode=effective_mode,
                                            max_fit_budget=est_retry_target,
                                        )
                                        if comp_res["compacted"]:
                                            upstream_payload["messages"] = comp_res["messages"]
                                            cur_est_prompt = comp_res["compacted_tokens"]
                                            chat_auto_compacted = True
                                            self._record_compaction_metric(
                                                slot,
                                                original_tokens=max(
                                                    real_in or 0,
                                                    int(
                                                        math.ceil(
                                                            comp_res["original_tokens"]
                                                            * new_scale
                                                        )
                                                    ),
                                                ),
                                                compacted_tokens=int(
                                                    math.ceil(cur_est_prompt * new_scale)
                                                ),
                                                stage=comp_res["stage"],
                                                ctx_tokens=effective_ctx,
                                                trigger="reactive_kv_exhausted",
                                                policy_mode=effective_mode,
                                                header_override=header_override,
                                                trigger_budget_tokens=retry_target,
                                                duration_ms=comp_res.get("duration_ms"),
                                                cache_hit=bool(comp_res.get("cache_hit")),
                                                pruned_tool_outputs_count=int(
                                                    comp_res.get("pruned_tool_outputs_count") or 0
                                                ),
                                                summarized_groups_count=int(
                                                    comp_res.get("summarized_groups_count") or 0
                                                ),
                                                retained_groups_count=int(
                                                    comp_res.get("retained_groups_count") or 0
                                                ),
                                                chunks_count=int(
                                                    comp_res.get("chunks_count") or 0
                                                ),
                                                summary_text=str(
                                                    comp_res.get("summary_text") or ""
                                                ),
                                                before_outline=comp_res.get("before_outline"),
                                            )
                                            result_json = await self._post_chat_json(
                                                http,
                                                task,
                                                upstream_payload,
                                                default_ctx=effective_ctx,
                                                error_param="messages",
                                                retry_strip_template_kwargs=True,
                                            )
                                            retry_usage_in, _ = _extract_usage(result_json)
                                            retry_in, retry_allow_down = (
                                                _authoritative_prompt_tokens(
                                                    retry_usage_in,
                                                    _extract_timings(result_json),
                                                )
                                            )
                                            self._observe_real_prompt_tokens(
                                                cal_key,
                                                cur_est_prompt,
                                                retry_in,
                                                allow_downward=retry_allow_down,
                                            )
                                if (
                                    isinstance(result_json, dict)
                                    and "model" in result_json
                                    and slot.get("public_model")
                                ):
                                    result_json["model"] = slot["public_model"]
                                stat_p, stat_c = _extract_usage(result_json)
                                seppia_timings = (
                                    await self._fetch_seppia_last_request_timings(
                                        http,
                                        existing_timings=_extract_timings(result_json),
                                        expected_prompt_tokens=stat_p,
                                        expected_completion_tokens=stat_c,
                                    )
                                )
                                self._store_slot_payload(slot, "result", result_json)
                                self._finalize_request(
                                    slot,
                                    state="completed",
                                    response_obj=result_json,
                                    timings_override=seppia_timings,
                                    fallback_text=_extract_completion_text(result_json),
                                    fallback_prompt_tokens=int(
                                        math.ceil(cur_est_prompt * self._get_token_scale(cal_key))
                                    ),
                                )
                    task.note("外部 API 聊天生成完成")
                except (asyncio.CancelledError, ColabOneCancelledError):
                    self._finalize_request(
                        slot,
                        state="cancelled",
                        error="API 请求已取消",
                        fallback_prompt_tokens=int(
                            math.ceil(cur_est_prompt * self._get_token_scale(cal_key))
                        ),
                    )
                    raise ColabOneCancelledError("API 请求已取消") from None
                except (TimeoutError, httpx.TimeoutException):
                    msg = "推理超时；请减少 max_tokens，或开启流式调用（stream=true）"
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=msg,
                        fallback_prompt_tokens=int(
                            math.ceil(cur_est_prompt * self._get_token_scale(cal_key))
                        ),
                    )
                    raise RuntimeError(msg) from None
                except httpx.HTTPError:
                    msg = "无法连接远端推理引擎"
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=msg,
                        fallback_prompt_tokens=int(
                            math.ceil(cur_est_prompt * self._get_token_scale(cal_key))
                        ),
                    )
                    raise RuntimeError(msg) from None
                except ColabOneEngineError as exc:
                    slot["error_info"] = exc.to_info()
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=exc.message,
                        fallback_prompt_tokens=exc.prompt_tokens
                        or int(
                            math.ceil(cur_est_prompt * self._get_token_scale(cal_key))
                        ),
                    )
                    raise
                except _ColabOnePublicClientError as exc:
                    msg = str(exc) or "推理失败"
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=msg,
                        fallback_prompt_tokens=int(
                            math.ceil(cur_est_prompt * self._get_token_scale(cal_key))
                        ),
                    )
                    raise RuntimeError(msg) from None
                except Exception as exc:
                    safe_err = self._scrub_error_text(str(exc), "推理失败")
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=safe_err,
                        fallback_prompt_tokens=int(
                            math.ceil(cur_est_prompt * self._get_token_scale(cal_key))
                        ),
                    )
                    raise RuntimeError("推理失败") from None
                finally:
                    _set_task_cancel_hook(task, None)

            asyncio.run(consume())

        def _prepare_chat(internal_id: str, _public_id: str) -> None:
            upstream_payload["model"] = internal_id

        identity, _, _ = self._submit_scheduled_request(
            task_kind="public_chat",
            model_req=model,
            slot=slot,
            metric=metric,
            est_prompt_tokens=est_prompt_tokens,
            inner_run=run,
            prepare_locked=_prepare_chat,
            acquire_handler=_return_slot,
        )
        return (identity, slot) if _return_slot else identity

    def respond(
        self,
        raw_body: Any,
        *,
        auto_compact: bool = True,
        compact_mode_override: str | None = None,
        _return_slot: bool = False,
    ):
        spec = normalize_responses_request(raw_body, self._responses_snapshot())
        stream = spec["stream"]
        metric, acc = self._init_slot_metric("responses", spec["model"], stream)
        slot: dict[str, Any] = {
            "kind": "responses",
            "stream": stream,
            "result": None,
            "error_info": None,
            "queue": queue.Queue(maxsize=512),
            "fail_event": None,
            "metric": metric,
            "acc": acc,
        }

        def run(task):
            async def consume():
                from server.runtime import ColabOneCancelledError

                loop, current = asyncio.get_running_loop(), asyncio.current_task()
                _set_task_cancel_hook(
                    task, lambda: loop.call_soon_threadsafe(current.cancel)
                )
                translator: ColabOneResponsesStreamTranslator | None = None
                est_in: int | None = None
                cal_key = ""
                try:
                    task.check()
                    async with asyncio.timeout(600 if stream else 300):
                        async with httpx.AsyncClient(
                            trust_env=False,
                            transport=self.runtime.chat_transport,
                            timeout=httpx.Timeout(300, connect=10),
                        ) as http:
                            internal_model = slot.get("internal_model") or spec["model"]
                            active_profile = self.active_reasoning_profile(internal_model)
                            chat_payload = dict(spec["chat_payload"])
                            client_resp_upstream_effort = (
                                chat_payload.get("reasoning_effort")
                                if isinstance(chat_payload.get("reasoning_effort"), str)
                                else None
                            )
                            (
                                eff_resp_upstream_effort,
                                eff_resp_raw_effort,
                                resp_policy_applied,
                                resp_forced_override,
                            ) = self._resolve_effective_reasoning_effort(
                                client_resp_upstream_effort,
                                spec.get("raw_reasoning_effort"),
                            )
                            resp_adapt_target = (
                                eff_resp_upstream_effort
                                if resp_policy_applied
                                else (eff_resp_raw_effort or eff_resp_upstream_effort)
                            )
                            if resp_policy_applied or resp_adapt_target is not None:
                                _apply_reasoning_effort_to_payload(
                                    chat_payload,
                                    resp_adapt_target,
                                    forced_override=resp_forced_override,
                                    profile=active_profile,
                                    from_policy=resp_policy_applied,
                                )
                            if resp_policy_applied:
                                spec["raw_reasoning_effort"] = eff_resp_raw_effort
                                prev_echo = (
                                    spec.get("reasoning_echo")
                                    if isinstance(spec.get("reasoning_echo"), dict)
                                    else {}
                                )
                                spec["reasoning_echo"] = {
                                    "summary": prev_echo.get("summary"),
                                    **prev_echo,
                                    "effort": eff_resp_raw_effort,
                                }
                            ctx_tokens = self._active_context_length(internal_model)
                            raw_est_in = estimate_messages_tokens(
                                chat_payload["messages"], chat_payload.get("tools")
                            )
                            est_in = raw_est_in
                            prefix_output: list[dict[str, Any]] = []
                            extra_usage: dict[str, int] | None = None
                            stored_input_items = list(spec["input_items"])
                            min_wire_input_tokens: int | None = None
                            gateway_auto_compacted = False

                            async def send_keepalive():
                                if stream:
                                    await self._enqueue(slot, task, b": compacting\n\n")

                            should_compact = bool(spec["trigger_compaction"]) or (
                                spec["compact_threshold"] is not None
                                and est_in >= spec["compact_threshold"]
                            )
                            if should_compact and spec["input_items"]:
                                inline_started = time.perf_counter()
                                inline_status: dict[str, Any] = {}
                                raw_pre_inline_msgs = list(chat_payload["messages"])
                                summary, extra_usage, _ = await self._run_compaction_summary(
                                    http,
                                    task,
                                    internal_model,
                                    spec["input_items"],
                                    spec["instructions"],
                                    keepalive_cb=send_keepalive,
                                    status_out=inline_status,
                                )
                                inline_dur_ms = max(
                                    0, int(round((time.perf_counter() - inline_started) * 1000))
                                )
                                user_budget = min(4096, max(1024, ctx_tokens // 10))
                                retained_users, retained_indices = (
                                    extract_retained_user_items_with_indices(
                                        spec["input_items"], max_tokens=user_budget
                                    )
                                )
                                comp_item = {
                                    "id": f"cmp_{secrets.token_hex(12)}",
                                    "type": "compaction",
                                    "encrypted_content": encode_compaction_content(
                                        summary,
                                        stats={
                                            "retained_users": len(retained_users),
                                            "input_items": len(spec["input_items"]),
                                        },
                                    ),
                                }
                                prefix_output.append(comp_item)
                                last_idx = len(spec["input_items"]) - 1
                                last_item = spec["input_items"][last_idx]
                                last_is_user = (
                                    last_item.get("role") == "user"
                                    and last_item.get("type") in (None, "message")
                                )
                                # Keep trailing user turn AFTER compaction item so the model answers it
                                # directly, while earlier retained user turns sit before compaction item.
                                pre_comp_users = [
                                    u_item
                                    for u_item, u_idx in zip(retained_users, retained_indices)
                                    if not (last_is_user and u_idx == last_idx)
                                ]
                                compacted_items: list[dict[str, Any]] = list(pre_comp_users)
                                compacted_items.append(comp_item)
                                if last_is_user:
                                    compacted_items.append(last_item)
                                compacted_msgs, _ = response_items_to_chat_messages(
                                    compacted_items, spec["instructions"]
                                )
                                if (
                                    compacted_msgs
                                    and compacted_msgs[-1].get("role") == "assistant"
                                ):
                                    compacted_msgs.append(
                                        {
                                            "role": "user",
                                            "content": "Continue with the task based on the compacted summary above.",
                                        }
                                    )
                                chat_payload["messages"] = compacted_msgs
                                stored_input_items = compacted_items
                                est_in = estimate_messages_tokens(
                                    compacted_msgs, chat_payload.get("tools")
                                )
                                _, pre_groups = group_chat_messages(raw_pre_inline_msgs)
                                self._record_compaction_metric(
                                    slot,
                                    original_tokens=raw_est_in,
                                    compacted_tokens=est_in,
                                    stage="inline",
                                    ctx_tokens=ctx_tokens,
                                    log_note=False,
                                    trigger="inline",
                                    policy_mode="inline",
                                    duration_ms=inline_dur_ms,
                                    summarized_groups_count=len(pre_groups),
                                    retained_groups_count=len(pre_comp_users) + int(last_is_user),
                                    chunks_count=int(inline_status.get("chunks_count") or 0),
                                    summary_text=summary,
                                    before_outline=build_compaction_before_outline(
                                        raw_pre_inline_msgs,
                                        summarized_groups_count=len(pre_groups),
                                        retained_groups_count=len(pre_comp_users)
                                        + int(last_is_user),
                                        stage="inline",
                                    ),
                                )

                            effective_ctx = ctx_tokens
                            cal_key = self._calibration_key(internal_model, effective_ctx)
                            raw_reasoning_effort = spec.get("raw_reasoning_effort")
                            explicit_max_tokens = _clamp_upstream_max_tokens(
                                chat_payload, effective_ctx
                            )
                            effective_mode, effective_trigger_pct, header_override = (
                                self._resolve_effective_compaction_policy(
                                    auto_compact=auto_compact,
                                    compact_mode_override=compact_mode_override,
                                )
                            )
                            compaction_enabled = effective_mode != "off"
                            target_budget = _compute_target_input_budget(
                                effective_ctx,
                                explicit_max_tokens,
                                reasoning_effort=raw_reasoning_effort,
                                extra_reserve=self._get_output_reserve_boost(cal_key),
                                trigger_pct=effective_trigger_pct,
                            )

                            if (
                                compaction_enabled
                                and self.runtime.chat_transport is None
                                and not self._has_token_scale(cal_key)
                                and est_in >= int(target_budget * 0.45)
                            ):
                                probed = await self._probe_exact_prompt_tokens(
                                    http,
                                    chat_payload.get("messages") or [],
                                    chat_payload.get("tools"),
                                )
                                task.check()
                                if probed is not None:
                                    self._observe_real_prompt_tokens(
                                        cal_key,
                                        est_in,
                                        probed,
                                        allow_downward=False,
                                    )

                            scale = self._get_token_scale(cal_key)
                            calibrated_est_in = int(math.ceil(est_in * scale))
                            calibrated_raw_in = int(math.ceil(raw_est_in * scale))
                            if compaction_enabled and calibrated_est_in > target_budget:
                                est_target_budget = max(256, int(target_budget / scale))
                                est_fit_budget = _compute_prune_fit_budget(
                                    effective_ctx, scale, est_target_budget
                                )
                                comp_res = await self._auto_compact_chat_payload(
                                    http,
                                    task,
                                    internal_model,
                                    chat_payload,
                                    ctx_tokens=effective_ctx,
                                    target_input_budget=est_target_budget,
                                    instructions=spec["instructions"],
                                    keepalive_cb=send_keepalive,
                                    mode=effective_mode,
                                    max_fit_budget=est_fit_budget,
                                )
                                if comp_res["compacted"]:
                                    chat_payload["messages"] = comp_res["messages"]
                                    est_in = comp_res["compacted_tokens"]
                                    gateway_auto_compacted = True
                                    orig_toks = max(
                                        calibrated_raw_in,
                                        int(math.ceil(comp_res["original_tokens"] * scale)),
                                    )
                                    # Report uncompacted context pressure on the wire so Codex CLI
                                    # sees last_token_usage >= auto_compact_limit and triggers native compaction.
                                    min_wire_input_tokens = orig_toks
                                    self._record_compaction_metric(
                                        slot,
                                        original_tokens=orig_toks,
                                        compacted_tokens=int(math.ceil(est_in * scale)),
                                        stage=comp_res["stage"],
                                        ctx_tokens=ctx_tokens,
                                        trigger="proactive",
                                        policy_mode=effective_mode,
                                        header_override=header_override,
                                        trigger_budget_tokens=target_budget,
                                        duration_ms=comp_res.get("duration_ms"),
                                        cache_hit=bool(comp_res.get("cache_hit")),
                                        pruned_tool_outputs_count=int(
                                            comp_res.get("pruned_tool_outputs_count") or 0
                                        ),
                                        summarized_groups_count=int(
                                            comp_res.get("summarized_groups_count") or 0
                                        ),
                                        retained_groups_count=int(
                                            comp_res.get("retained_groups_count") or 0
                                        ),
                                        chunks_count=int(comp_res.get("chunks_count") or 0),
                                        summary_text=str(comp_res.get("summary_text") or ""),
                                        before_outline=comp_res.get("before_outline"),
                                    )

                            native_handled = False
                            if (
                                self._supports_native_dialect("responses")
                                and not should_compact
                                and not gateway_auto_compacted
                            ):
                                (
                                    native_handled,
                                    effective_ctx,
                                    cal_key,
                                    est_in,
                                    gateway_auto_compacted,
                                    min_wire_input_tokens,
                                ) = await self._execute_native_responses(
                                    http=http,
                                    task=task,
                                    slot=slot,
                                    acc=acc,
                                    spec=spec,
                                    chat_payload=chat_payload,
                                    stored_input_items=stored_input_items,
                                    internal_model=internal_model,
                                    effective_ctx=effective_ctx,
                                    cal_key=cal_key,
                                    est_in=est_in,
                                    raw_est_in=raw_est_in,
                                    explicit_max_tokens=explicit_max_tokens,
                                    raw_reasoning_effort=raw_reasoning_effort,
                                    eff_resp_upstream_effort=(
                                        eff_resp_raw_effort or eff_resp_upstream_effort
                                    ),
                                    resp_policy_applied=resp_policy_applied,
                                    compaction_enabled=compaction_enabled,
                                    effective_mode=effective_mode,
                                    header_override=header_override,
                                    send_keepalive=send_keepalive,
                                    min_wire_input_tokens=min_wire_input_tokens,
                                    stream=stream,
                                )

                            if native_handled:
                                pass
                            elif stream:
                                translator = ColabOneResponsesStreamTranslator(
                                    spec,
                                    fallback_input_tokens=int(
                                        math.ceil(est_in * self._get_token_scale(cal_key))
                                    ),
                                    prefix_output=prefix_output,
                                    extra_usage=extra_usage,
                                    min_input_tokens=min_wire_input_tokens,
                                )
                                for ev in translator.start():
                                    await self._enqueue(slot, task, ev)
                                reactive_retried = False
                                stripped_template_kwargs = False
                                degraded_reasoning_effort = False
                                while True:
                                    async with http.stream(
                                        "POST",
                                        "http://127.0.0.1:8081/v1/chat/completions",
                                        json=chat_payload,
                                    ) as response:
                                        if response.status_code != 200:
                                            err_body = await self._read_error_body(response)
                                            err = _parse_llama_error(
                                                response.status_code,
                                                err_body,
                                                default_ctx=ctx_tokens,
                                                param="input",
                                            )
                                            if (
                                                err.error_code != "context_length_exceeded"
                                                and response.status_code in (400, 422)
                                            ):
                                                (
                                                    retried,
                                                    stripped_template_kwargs,
                                                    degraded_reasoning_effort,
                                                ) = _degrade_reasoning_payload_on_4xx(
                                                    chat_payload,
                                                    stripped_template_kwargs=stripped_template_kwargs,
                                                    degraded_effort=degraded_reasoning_effort,
                                                )
                                                if retried:
                                                    continue
                                            if err.error_code == "context_length_exceeded":
                                                real_ctx = err.context_length or effective_ctx
                                                if real_ctx != effective_ctx:
                                                    effective_ctx = real_ctx
                                                    cal_key = self._calibration_key(
                                                        internal_model, effective_ctx
                                                    )
                                                self._observe_real_prompt_tokens(
                                                    cal_key, est_in, err.prompt_tokens
                                                )
                                            if (
                                                compaction_enabled
                                                and not reactive_retried
                                                and err.error_code == "context_length_exceeded"
                                            ):
                                                reactive_retried = True
                                                real_ctx = effective_ctx
                                                new_scale = self._get_token_scale(cal_key)
                                                real_in = max(
                                                    int(math.ceil(raw_est_in * new_scale)),
                                                    err.prompt_tokens
                                                    or int(math.ceil(est_in * new_scale)),
                                                )
                                                tight_budget = _compute_reactive_tight_budget(
                                                    real_ctx,
                                                    est_in,
                                                    err.prompt_tokens,
                                                    explicit_max_tokens,
                                                    reasoning_effort=raw_reasoning_effort,
                                                )
                                                reactive_fit_budget = _compute_prune_fit_budget(
                                                    real_ctx,
                                                    new_scale,
                                                    tight_budget,
                                                    est_prompt=est_in,
                                                    real_prompt=err.prompt_tokens,
                                                )
                                                comp_res = await self._auto_compact_chat_payload(
                                                    http,
                                                    task,
                                                    internal_model,
                                                    chat_payload,
                                                    ctx_tokens=real_ctx,
                                                    target_input_budget=tight_budget,
                                                    instructions=spec["instructions"],
                                                    force=True,
                                                    keepalive_cb=send_keepalive,
                                                    allow_cache=not gateway_auto_compacted,
                                                    mode=effective_mode,
                                                    max_fit_budget=reactive_fit_budget,
                                                )
                                                if comp_res["compacted"]:
                                                    chat_payload["messages"] = comp_res["messages"]
                                                    est_in = comp_res["compacted_tokens"]
                                                    gateway_auto_compacted = True
                                                    min_wire_input_tokens = max(
                                                        min_wire_input_tokens or 0, real_in
                                                    )
                                                    compacted_disp = int(
                                                        math.ceil(est_in * new_scale)
                                                    )
                                                    translator.fallback_input_tokens = compacted_disp
                                                    translator.min_input_tokens = (
                                                        min_wire_input_tokens
                                                    )
                                                    self._record_compaction_metric(
                                                        slot,
                                                        original_tokens=real_in,
                                                        compacted_tokens=compacted_disp,
                                                        stage=comp_res["stage"],
                                                        ctx_tokens=real_ctx,
                                                        trigger="reactive_overflow",
                                                        policy_mode=effective_mode,
                                                        header_override=header_override,
                                                        trigger_budget_tokens=int(
                                                            math.ceil(tight_budget * new_scale)
                                                        ),
                                                        duration_ms=comp_res.get("duration_ms"),
                                                        cache_hit=bool(comp_res.get("cache_hit")),
                                                        pruned_tool_outputs_count=int(
                                                            comp_res.get("pruned_tool_outputs_count")
                                                            or 0
                                                        ),
                                                        summarized_groups_count=int(
                                                            comp_res.get("summarized_groups_count")
                                                            or 0
                                                        ),
                                                        retained_groups_count=int(
                                                            comp_res.get("retained_groups_count")
                                                            or 0
                                                        ),
                                                        chunks_count=int(
                                                            comp_res.get("chunks_count") or 0
                                                        ),
                                                        summary_text=str(
                                                            comp_res.get("summary_text") or ""
                                                        ),
                                                        before_outline=comp_res.get(
                                                            "before_outline"
                                                        ),
                                                    )
                                                    continue
                                            raise err

                                        finished = False
                                        async for line in self._iter_sse_lines_bounded(response, task):
                                            task.check()
                                            if not line.startswith("data:"):
                                                continue
                                            raw_data = line[5:].strip()
                                            if not raw_data:
                                                continue
                                            if raw_data == "[DONE]":
                                                finished = True
                                                break
                                            try:
                                                chunk = json.loads(raw_data)
                                            except ValueError:
                                                continue
                                            if isinstance(chunk, dict):
                                                self._record_stream_delta(
                                                    slot, chunk, time.perf_counter()
                                                )
                                                for ev in translator.feed_chunk(chunk):
                                                    await self._enqueue(slot, task, ev)
                                        if not finished:
                                            raise _ColabOnePublicClientError("推理连接提前中断")
                                    break
                                usage_in, raw_out = _extract_usage(
                                    {"usage": translator.raw_usage}
                                    if isinstance(translator.raw_usage, dict)
                                    else {}
                                )
                                raw_in, allow_downward = _authoritative_prompt_tokens(
                                    usage_in, acc.get("timings")
                                )
                                if raw_out is None:
                                    raw_out = acc.get("timings", {}).get("predicted_n")
                                self._observe_real_prompt_tokens(
                                    cal_key,
                                    est_in,
                                    raw_in,
                                    allow_downward=allow_downward,
                                )
                                if _is_context_exhausted_length_stop(
                                    translator.finish_reason,
                                    raw_in,
                                    raw_out,
                                    effective_ctx,
                                    explicit_max_tokens,
                                ):
                                    self._record_context_exhaustion_pressure(
                                        cal_key, effective_ctx
                                    )
                                terminal_events = list(translator.finish())
                                if spec["store"] and translator.final_response:
                                    self._store_response(
                                        translator.final_response, stored_input_items
                                    )
                                final_usage = (
                                    translator.final_response.get("usage")
                                    if isinstance(translator.final_response, dict)
                                    else None
                                )
                                # Keep GPU-side post-compaction prompt_tokens accurate in desktop telemetry
                                # while reporting uncompacted input_tokens on the wire for Codex auto-compact.
                                metric_usage = (
                                    translator.raw_usage
                                    if gateway_auto_compacted and isinstance(translator.raw_usage, dict)
                                    else (
                                        None
                                        if gateway_auto_compacted
                                        else (final_usage if isinstance(final_usage, dict) else None)
                                    )
                                )
                                seppia_timings = (
                                    await self._fetch_seppia_last_request_timings(
                                        http,
                                        existing_timings=acc.get("timings"),
                                        expected_prompt_tokens=acc.get("prompt_tokens"),
                                        expected_completion_tokens=acc.get(
                                            "completion_tokens"
                                        ),
                                    )
                                )
                                self._finalize_request(
                                    slot,
                                    state="completed",
                                    usage_override=metric_usage,
                                    timings_override=seppia_timings,
                                    fallback_prompt_tokens=int(
                                        math.ceil(est_in * self._get_token_scale(cal_key))
                                    ),
                                )
                                with self.lock:
                                    slot["terminal_emitted"] = True
                                for ev in terminal_events:
                                    await self._enqueue(slot, task, ev)
                            else:
                                try:
                                    chat_json = await self._post_chat_json(
                                        http,
                                        task,
                                        chat_payload,
                                        default_ctx=effective_ctx,
                                        error_param="input",
                                        retry_strip_template_kwargs=True,
                                    )
                                except ColabOneEngineError as err:
                                    if err.error_code == "context_length_exceeded":
                                        real_ctx = err.context_length or effective_ctx
                                        if real_ctx != effective_ctx:
                                            effective_ctx = real_ctx
                                            cal_key = self._calibration_key(
                                                internal_model, effective_ctx
                                            )
                                        self._observe_real_prompt_tokens(
                                            cal_key, est_in, err.prompt_tokens
                                        )
                                    if compaction_enabled and err.error_code == "context_length_exceeded":
                                        real_ctx = effective_ctx
                                        new_scale = self._get_token_scale(cal_key)
                                        real_in = max(
                                            int(math.ceil(raw_est_in * new_scale)),
                                            err.prompt_tokens
                                            or int(math.ceil(est_in * new_scale)),
                                        )
                                        tight_budget = _compute_reactive_tight_budget(
                                            real_ctx,
                                            est_in,
                                            err.prompt_tokens,
                                            explicit_max_tokens,
                                            reasoning_effort=raw_reasoning_effort,
                                        )
                                        reactive_fit_budget = _compute_prune_fit_budget(
                                            real_ctx,
                                            new_scale,
                                            tight_budget,
                                            est_prompt=est_in,
                                            real_prompt=err.prompt_tokens,
                                        )
                                        comp_res = await self._auto_compact_chat_payload(
                                            http,
                                            task,
                                            internal_model,
                                            chat_payload,
                                            ctx_tokens=real_ctx,
                                            target_input_budget=tight_budget,
                                            instructions=spec["instructions"],
                                            force=True,
                                            allow_cache=not gateway_auto_compacted,
                                            mode=effective_mode,
                                            max_fit_budget=reactive_fit_budget,
                                        )
                                        if not comp_res["compacted"]:
                                            raise
                                        chat_payload["messages"] = comp_res["messages"]
                                        est_in = comp_res["compacted_tokens"]
                                        gateway_auto_compacted = True
                                        min_wire_input_tokens = max(
                                            min_wire_input_tokens or 0, real_in
                                        )
                                        self._record_compaction_metric(
                                            slot,
                                            original_tokens=real_in,
                                            compacted_tokens=int(math.ceil(est_in * new_scale)),
                                            stage=comp_res["stage"],
                                            ctx_tokens=real_ctx,
                                            trigger="reactive_overflow",
                                            policy_mode=effective_mode,
                                            header_override=header_override,
                                            trigger_budget_tokens=int(
                                                math.ceil(tight_budget * new_scale)
                                            ),
                                            duration_ms=comp_res.get("duration_ms"),
                                            cache_hit=bool(comp_res.get("cache_hit")),
                                            pruned_tool_outputs_count=int(
                                                comp_res.get("pruned_tool_outputs_count") or 0
                                            ),
                                            summarized_groups_count=int(
                                                comp_res.get("summarized_groups_count") or 0
                                            ),
                                            retained_groups_count=int(
                                                comp_res.get("retained_groups_count") or 0
                                            ),
                                            chunks_count=int(comp_res.get("chunks_count") or 0),
                                            summary_text=str(comp_res.get("summary_text") or ""),
                                            before_outline=comp_res.get("before_outline"),
                                        )
                                        chat_json = await self._post_chat_json(
                                            http,
                                            task,
                                            chat_payload,
                                            default_ctx=real_ctx,
                                            error_param="input",
                                            retry_strip_template_kwargs=True,
                                        )
                                    else:
                                        raise
                                usage_in, real_out = _extract_usage(chat_json)
                                chat_timings = _extract_timings(chat_json)
                                real_in, allow_downward = _authoritative_prompt_tokens(
                                    usage_in, chat_timings
                                )
                                if real_out is None:
                                    real_out = chat_timings.get("predicted_n")
                                self._observe_real_prompt_tokens(
                                    cal_key,
                                    est_in,
                                    real_in,
                                    allow_downward=allow_downward,
                                )
                                if _is_context_exhausted_length_stop(
                                    _extract_choice_finish_reason(chat_json),
                                    real_in,
                                    real_out,
                                    effective_ctx,
                                    explicit_max_tokens,
                                ):
                                    new_boost = self._record_context_exhaustion_pressure(
                                        cal_key, effective_ctx
                                    )
                                    if compaction_enabled:
                                        new_scale = self._get_token_scale(cal_key)
                                        retry_target = _compute_target_input_budget(
                                            effective_ctx,
                                            explicit_max_tokens,
                                            reasoning_effort=raw_reasoning_effort,
                                            extra_reserve=new_boost,
                                            trigger_pct=effective_trigger_pct,
                                        )
                                        est_retry_target = max(
                                            256,
                                            min(
                                                int(retry_target / new_scale),
                                                int(est_in * 0.72),
                                            ),
                                        )
                                        comp_res = await self._auto_compact_chat_payload(
                                            http,
                                            task,
                                            internal_model,
                                            chat_payload,
                                            ctx_tokens=effective_ctx,
                                            target_input_budget=est_retry_target,
                                            instructions=spec["instructions"],
                                            force=True,
                                            allow_cache=not gateway_auto_compacted,
                                            mode=effective_mode,
                                            max_fit_budget=est_retry_target,
                                        )
                                        if comp_res["compacted"]:
                                            chat_payload["messages"] = comp_res["messages"]
                                            est_in = comp_res["compacted_tokens"]
                                            gateway_auto_compacted = True
                                            orig_toks = max(
                                                real_in or 0,
                                                int(math.ceil(raw_est_in * new_scale)),
                                            )
                                            min_wire_input_tokens = max(
                                                min_wire_input_tokens or 0, orig_toks
                                            )
                                            self._record_compaction_metric(
                                                slot,
                                                original_tokens=orig_toks,
                                                compacted_tokens=int(
                                                    math.ceil(est_in * new_scale)
                                                ),
                                                stage=comp_res["stage"],
                                                ctx_tokens=effective_ctx,
                                                trigger="reactive_kv_exhausted",
                                                policy_mode=effective_mode,
                                                header_override=header_override,
                                                trigger_budget_tokens=retry_target,
                                                duration_ms=comp_res.get("duration_ms"),
                                                cache_hit=bool(comp_res.get("cache_hit")),
                                                pruned_tool_outputs_count=int(
                                                    comp_res.get("pruned_tool_outputs_count") or 0
                                                ),
                                                summarized_groups_count=int(
                                                    comp_res.get("summarized_groups_count") or 0
                                                ),
                                                retained_groups_count=int(
                                                    comp_res.get("retained_groups_count") or 0
                                                ),
                                                chunks_count=int(
                                                    comp_res.get("chunks_count") or 0
                                                ),
                                                summary_text=str(
                                                    comp_res.get("summary_text") or ""
                                                ),
                                                before_outline=comp_res.get("before_outline"),
                                            )
                                            chat_json = await self._post_chat_json(
                                                http,
                                                task,
                                                chat_payload,
                                                default_ctx=effective_ctx,
                                                error_param="input",
                                                retry_strip_template_kwargs=True,
                                            )
                                            retry_usage_in, _ = _extract_usage(chat_json)
                                            retry_in, retry_allow_down = (
                                                _authoritative_prompt_tokens(
                                                    retry_usage_in,
                                                    _extract_timings(chat_json),
                                                )
                                            )
                                            self._observe_real_prompt_tokens(
                                                cal_key,
                                                est_in,
                                                retry_in,
                                                allow_downward=retry_allow_down,
                                            )
                                fallback_in_disp = int(
                                    math.ceil(est_in * self._get_token_scale(cal_key))
                                )
                                resp_obj = chat_completion_to_response(
                                    chat_json,
                                    spec,
                                    prefix_output=prefix_output,
                                    extra_usage=extra_usage,
                                    fallback_input_tokens=fallback_in_disp,
                                    min_input_tokens=min_wire_input_tokens,
                                )
                                if spec["store"]:
                                    self._store_response(resp_obj, stored_input_items)
                                stat_p, stat_c = _extract_usage(chat_json)
                                seppia_timings = (
                                    await self._fetch_seppia_last_request_timings(
                                        http,
                                        existing_timings=_extract_timings(chat_json),
                                        expected_prompt_tokens=stat_p,
                                        expected_completion_tokens=stat_c,
                                    )
                                )
                                self._store_slot_payload(slot, "result", resp_obj)
                                metric_usage = (
                                    None
                                    if gateway_auto_compacted
                                    else (
                                        resp_obj.get("usage")
                                        if isinstance(resp_obj.get("usage"), dict)
                                        else None
                                    )
                                )
                                self._finalize_request(
                                    slot,
                                    state="completed",
                                    response_obj=chat_json,
                                    usage_override=metric_usage,
                                    timings_override=seppia_timings,
                                    fallback_text=_extract_completion_text(chat_json),
                                    fallback_prompt_tokens=fallback_in_disp,
                                )
                    task.note("外部 API Responses 生成完成")
                except (asyncio.CancelledError, ColabOneCancelledError):
                    if stream:
                        if translator is None:
                            translator = ColabOneResponsesStreamTranslator(spec)
                        self._store_slot_payload(slot, "fail_event", translator.fail("API 请求已取消"))
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="cancelled",
                        error="API 请求已取消",
                        fallback_prompt_tokens=cal_fallback,
                    )
                    raise ColabOneCancelledError("API 请求已取消") from None
                except (TimeoutError, httpx.TimeoutException):
                    msg = "推理超时；请减少 max_output_tokens，或开启流式调用（stream=true）"
                    if stream:
                        if translator is None:
                            translator = ColabOneResponsesStreamTranslator(spec)
                        self._store_slot_payload(slot, "fail_event", translator.fail(msg))
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=msg,
                        fallback_prompt_tokens=cal_fallback,
                    )
                    raise RuntimeError(msg) from None
                except httpx.HTTPError:
                    msg = "无法连接远端推理引擎"
                    if stream:
                        if translator is None:
                            translator = ColabOneResponsesStreamTranslator(spec)
                        self._store_slot_payload(slot, "fail_event", translator.fail(msg))
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=msg,
                        fallback_prompt_tokens=cal_fallback,
                    )
                    raise RuntimeError(msg) from None
                except ColabOneEngineError as exc:
                    slot["error_info"] = exc.to_info()
                    if stream and not slot.get("fail_event"):
                        if translator is None:
                            translator = ColabOneResponsesStreamTranslator(spec)
                        self._store_slot_payload(
                            slot,
                            "fail_event",
                            translator.fail(exc.message, code=exc.error_code),
                        )
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=exc.message,
                        fallback_prompt_tokens=exc.prompt_tokens or cal_fallback,
                    )
                    raise
                except _ColabOnePublicClientError as exc:
                    msg = str(exc) or "推理失败"
                    if stream:
                        if translator is None:
                            translator = ColabOneResponsesStreamTranslator(spec)
                        self._store_slot_payload(slot, "fail_event", translator.fail(msg))
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=msg,
                        fallback_prompt_tokens=cal_fallback,
                    )
                    raise RuntimeError(msg) from None
                except Exception as exc:
                    safe_err = self._scrub_error_text(str(exc), "推理失败")
                    if stream:
                        if translator is None:
                            translator = ColabOneResponsesStreamTranslator(spec)
                        self._store_slot_payload(slot, "fail_event", translator.fail("推理失败"))
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=safe_err,
                        fallback_prompt_tokens=cal_fallback,
                    )
                    raise RuntimeError("推理失败") from None
                finally:
                    _set_task_cancel_hook(task, None)

            asyncio.run(consume())

        est_resp_prompt = estimate_messages_tokens(
            spec["chat_payload"].get("messages") or [],
            spec["chat_payload"].get("tools"),
        )

        def _prepare_resp(internal_id: str, public_id: str) -> None:
            spec["model"] = public_id
            spec["chat_payload"]["model"] = internal_id

        identity, _, _ = self._submit_scheduled_request(
            task_kind="public_responses",
            model_req=spec["model"],
            slot=slot,
            metric=metric,
            est_prompt_tokens=est_resp_prompt,
            inner_run=run,
            prepare_locked=_prepare_resp,
            acquire_handler=_return_slot,
        )
        return (identity, stream, slot) if _return_slot else (identity, stream)

    def compact(self, raw_body: Any, *, _return_slot: bool = False):
        spec = normalize_compact_request(raw_body, self._responses_snapshot())
        metric, acc = self._init_slot_metric("compact", spec["model"], False)
        slot: dict[str, Any] = {
            "kind": "compact",
            "stream": False,
            "result": None,
            "error_info": None,
            "queue": queue.Queue(maxsize=4),
            "metric": metric,
            "acc": acc,
        }

        def run(task):
            async def consume():
                from server.runtime import ColabOneCancelledError

                loop, current = asyncio.get_running_loop(), asyncio.current_task()
                _set_task_cancel_hook(
                    task, lambda: loop.call_soon_threadsafe(current.cancel)
                )
                try:
                    task.check()
                    async with asyncio.timeout(300):
                        async with httpx.AsyncClient(
                            trust_env=False,
                            transport=self.runtime.chat_transport,
                            timeout=httpx.Timeout(300, connect=10),
                        ) as http:
                            internal_model = slot.get("internal_model") or spec["model"]
                            ctx_tokens = self._active_context_length(internal_model)
                            explicit_started = time.perf_counter()
                            explicit_status: dict[str, Any] = {}
                            pre_msgs, _ = response_items_to_chat_messages(
                                spec["items"], spec["instructions"]
                            )
                            orig_est = estimate_messages_tokens(pre_msgs, None)
                            summary, usage, timings = await self._run_compaction_summary(
                                http,
                                task,
                                internal_model,
                                spec["items"],
                                spec["instructions"],
                                status_out=explicit_status,
                            )
                            explicit_dur_ms = max(
                                0, int(round((time.perf_counter() - explicit_started) * 1000))
                            )
                            compact_payload = build_compaction_response(
                                spec["items"],
                                summary,
                                usage,
                                context_length=ctx_tokens,
                                stats={"chunks": int(explicit_status.get("chunks_count") or 0)},
                            )
                            post_msgs, _ = response_items_to_chat_messages(
                                compact_payload["output"], spec["instructions"]
                            )
                            comp_est = estimate_messages_tokens(post_msgs, None)
                            _, pre_groups = group_chat_messages(pre_msgs)
                            retained_user_cnt = max(0, len(compact_payload["output"]) - 1)
                            cal_key = self._calibration_key(internal_model, ctx_tokens)
                            scale = self._get_token_scale(cal_key)
                            self._record_compaction_metric(
                                slot,
                                original_tokens=int(math.ceil(orig_est * scale)),
                                compacted_tokens=int(math.ceil(comp_est * scale)),
                                stage="explicit",
                                ctx_tokens=ctx_tokens,
                                log_note=False,
                                trigger="explicit_compact",
                                policy_mode="explicit",
                                duration_ms=explicit_dur_ms,
                                summarized_groups_count=len(pre_groups),
                                retained_groups_count=retained_user_cnt,
                                chunks_count=int(explicit_status.get("chunks_count") or 0),
                                summary_text=summary,
                                before_outline=build_compaction_before_outline(
                                    pre_msgs,
                                    summarized_groups_count=len(pre_groups),
                                    retained_groups_count=retained_user_cnt,
                                    stage="explicit",
                                ),
                            )
                            self._store_slot_payload(
                                slot,
                                "result",
                                compact_payload,
                            )
                            self._finalize_request(
                                slot,
                                state="completed",
                                usage_override=usage,
                                timings_override=timings or None,
                            )
                    task.note("外部 API 上下文压缩完成")
                except (asyncio.CancelledError, ColabOneCancelledError):
                    self._finalize_request(
                        slot, state="cancelled", error="上下文压缩请求已取消"
                    )
                    raise ColabOneCancelledError("上下文压缩请求已取消") from None
                except (TimeoutError, httpx.TimeoutException):
                    msg = "上下文压缩超时，请稍后重试"
                    self._finalize_request(slot, state="failed", error=msg)
                    raise RuntimeError(msg) from None
                except httpx.HTTPError:
                    msg = "无法连接远端推理引擎"
                    self._finalize_request(slot, state="failed", error=msg)
                    raise RuntimeError(msg) from None
                except ColabOneEngineError as exc:
                    slot["error_info"] = exc.to_info()
                    self._finalize_request(
                        slot, state="failed", error=exc.message
                    )
                    raise
                except ValueError as exc:
                    msg = str(exc) or "请求参数不受支持"
                    slot["error_info"] = {
                        "message": "请求参数不受支持，请查看 ColabOne「对外 API」中的接口列表与限制",
                        "type": "invalid_request_error",
                        "code": "invalid_request_error",
                        "status_code": 400,
                    }
                    self._finalize_request(
                        slot, state="failed", error=msg
                    )
                    raise RuntimeError(msg) from None
                except _ColabOnePublicClientError as exc:
                    msg = str(exc) or "上下文压缩失败"
                    self._finalize_request(
                        slot, state="failed", error=msg
                    )
                    raise RuntimeError(msg) from None
                except Exception as exc:
                    safe_err = self._scrub_error_text(str(exc), "上下文压缩失败")
                    self._finalize_request(
                        slot, state="failed", error=safe_err
                    )
                    raise RuntimeError("推理失败") from None
                finally:
                    _set_task_cancel_hook(task, None)

            asyncio.run(consume())

        pre_compact_msgs, _ = response_items_to_chat_messages(
            spec["items"], spec["instructions"]
        )
        est_compact_prompt = estimate_messages_tokens(pre_compact_msgs, None)
        identity, _, _ = self._submit_scheduled_request(
            task_kind="public_compact",
            model_req=spec["model"],
            slot=slot,
            metric=metric,
            est_prompt_tokens=est_compact_prompt,
            inner_run=run,
            acquire_handler=_return_slot,
        )
        return (identity, slot) if _return_slot else identity

    async def _execute_native_responses(
        self,
        *,
        http: httpx.AsyncClient,
        task,
        slot: dict[str, Any],
        acc: dict[str, Any],
        spec: dict[str, Any],
        chat_payload: dict[str, Any],
        stored_input_items: list[dict[str, Any]],
        internal_model: str,
        effective_ctx: int,
        cal_key: str,
        est_in: int,
        raw_est_in: int,
        explicit_max_tokens: int | None,
        raw_reasoning_effort: str | None,
        eff_resp_upstream_effort: str | None,
        resp_policy_applied: bool,
        compaction_enabled: bool,
        effective_mode: str,
        header_override: str | None,
        send_keepalive: Callable[[], Any],
        min_wire_input_tokens: int | None,
        stream: bool,
    ) -> tuple[bool, int, str, int, bool, int | None]:
        """Forward a Responses request natively to Strata's `/v1/responses` endpoint.

        Returns `(handled, effective_ctx, cal_key, est_in, gateway_auto_compacted, min_wire_input_tokens)`.
        When the engine returns 404/405/501 or triggers reactive context compaction before streaming,
        returns `handled=False` so the caller transparently falls back to Tier 2 chat translation.
        """
        native_payload = prepare_native_responses_payload(
            spec,
            internal_model=internal_model,
            effective_effort=eff_resp_upstream_effort,
            policy_applied=resp_policy_applied,
            effective_ctx=effective_ctx,
        )

        async def _handle_native_overflow(
            err: ColabOneEngineError,
        ) -> tuple[bool, int, str, int, bool, int | None]:
            nonlocal effective_ctx, cal_key, est_in, min_wire_input_tokens
            real_ctx = err.context_length or effective_ctx
            if real_ctx != effective_ctx:
                effective_ctx = real_ctx
                cal_key = self._calibration_key(internal_model, effective_ctx)
            self._observe_real_prompt_tokens(cal_key, est_in, err.prompt_tokens)
            if not compaction_enabled:
                raise err
            new_scale = self._get_token_scale(cal_key)
            real_in = max(
                int(math.ceil(raw_est_in * new_scale)),
                err.prompt_tokens or int(math.ceil(est_in * new_scale)),
            )
            tight_budget = _compute_reactive_tight_budget(
                effective_ctx,
                est_in,
                err.prompt_tokens,
                explicit_max_tokens,
                reasoning_effort=raw_reasoning_effort,
            )
            reactive_fit_budget = _compute_prune_fit_budget(
                effective_ctx,
                new_scale,
                tight_budget,
                est_prompt=est_in,
                real_prompt=err.prompt_tokens,
            )
            comp_res = await self._auto_compact_chat_payload(
                http,
                task,
                internal_model,
                chat_payload,
                ctx_tokens=effective_ctx,
                target_input_budget=tight_budget,
                instructions=spec["instructions"],
                force=True,
                keepalive_cb=send_keepalive if stream else None,
                allow_cache=True,
                mode=effective_mode,
                max_fit_budget=reactive_fit_budget,
            )
            if not comp_res["compacted"]:
                raise err
            chat_payload["messages"] = comp_res["messages"]
            est_in = comp_res["compacted_tokens"]
            min_wire_input_tokens = max(min_wire_input_tokens or 0, real_in)
            self._record_compaction_metric(
                slot,
                original_tokens=real_in,
                compacted_tokens=int(math.ceil(est_in * new_scale)),
                stage=comp_res["stage"],
                ctx_tokens=effective_ctx,
                trigger="reactive_overflow",
                policy_mode=effective_mode,
                header_override=header_override,
                trigger_budget_tokens=int(math.ceil(tight_budget * new_scale)),
                duration_ms=comp_res.get("duration_ms"),
                cache_hit=bool(comp_res.get("cache_hit")),
                pruned_tool_outputs_count=int(
                    comp_res.get("pruned_tool_outputs_count") or 0
                ),
                summarized_groups_count=int(
                    comp_res.get("summarized_groups_count") or 0
                ),
                retained_groups_count=int(
                    comp_res.get("retained_groups_count") or 0
                ),
                chunks_count=int(comp_res.get("chunks_count") or 0),
                summary_text=str(comp_res.get("summary_text") or ""),
                before_outline=comp_res.get("before_outline"),
            )
            return False, effective_ctx, cal_key, est_in, True, min_wire_input_tokens

        if stream:
            async with http.stream(
                "POST",
                "http://127.0.0.1:8081/v1/responses",
                json=native_payload,
            ) as response:
                if response.status_code in (404, 405, 501):
                    self._mark_native_dialect_unsupported("responses")
                    return (
                        False,
                        effective_ctx,
                        cal_key,
                        est_in,
                        False,
                        min_wire_input_tokens,
                    )
                if response.status_code != 200:
                    err_body = await self._read_error_body(response)
                    err = _parse_llama_error(
                        response.status_code,
                        err_body,
                        default_ctx=effective_ctx,
                        param="input",
                    )
                    if err.error_code == "context_length_exceeded":
                        return await _handle_native_overflow(err)
                    raise err

                current_event_name = ""
                saw_terminal = False
                async for line in self._iter_sse_lines_bounded(response, task):
                    task.check()
                    if not line:
                        current_event_name = ""
                        continue
                    if line.startswith(":"):
                        await self._enqueue(slot, task, (line + "\n\n").encode("utf-8"))
                        continue
                    if line.startswith("event:"):
                        current_event_name = line[6:].strip()
                        continue
                    if not line.startswith("data:"):
                        continue
                    raw_data = line[5:].strip()
                    if not raw_data or raw_data == "[DONE]":
                        continue
                    try:
                        ev_obj = json.loads(raw_data)
                    except ValueError:
                        continue
                    if not isinstance(ev_obj, dict):
                        continue
                    ev_obj = _rewrite_responses_event_model(ev_obj, spec["model"])
                    ev_type = str(ev_obj.get("type") or current_event_name or "")
                    delta_txt = _extract_responses_event_delta(ev_obj)
                    if (
                        not delta_txt
                        and ev_type == "response.output_item.done"
                        and acc.get("first_token_mono") is None
                    ):
                        item_ev = ev_obj.get("item")
                        if isinstance(item_ev, dict) and item_ev.get("type") in (
                            "message",
                            "function_call",
                            "custom_tool_call",
                            "tool_search_call",
                            "reasoning",
                        ):
                            acc["first_token_mono"] = time.perf_counter()
                    resp_obj_ev = (
                        ev_obj.get("response")
                        if isinstance(ev_obj.get("response"), dict)
                        else None
                    )
                    ev_p, ev_c = (
                        _extract_usage(resp_obj_ev)
                        if resp_obj_ev is not None
                        else (None, None)
                    )
                    ev_timings = (
                        _extract_timings(resp_obj_ev)
                        if resp_obj_ev is not None
                        else None
                    )
                    ev_finish = (
                        "length"
                        if ev_type == "response.incomplete"
                        else ("stop" if ev_type == "response.completed" else None)
                    )
                    if delta_txt or ev_p is not None or ev_c is not None or ev_finish:
                        self._record_raw_stream_progress(
                            slot,
                            time.perf_counter(),
                            delta_text=delta_txt,
                            prompt_tokens=ev_p,
                            completion_tokens=ev_c,
                            finish_reason=ev_finish,
                            timings=ev_timings or None,
                        )
                    if ev_type == "response.failed":
                        self._store_slot_payload(
                            slot, "fail_event", format_sse_event("response.failed", ev_obj)
                        )
                        err_dict = (
                            (resp_obj_ev or {}).get("error")
                            if isinstance(resp_obj_ev, dict)
                            else {}
                        )
                        raise ColabOneEngineError(
                            str((err_dict or {}).get("message") or "推理失败"),
                            status_code=502,
                            error_code=str((err_dict or {}).get("code") or "server_error"),
                        )
                    if ev_type in ("response.completed", "response.incomplete"):
                        saw_terminal = True
                        final_resp = resp_obj_ev or {}
                        raw_in, allow_downward = _authoritative_prompt_tokens(
                            ev_p, acc.get("timings")
                        )
                        self._observe_real_prompt_tokens(
                            cal_key, est_in, raw_in, allow_downward=allow_downward
                        )
                        if _is_context_exhausted_length_stop(
                            "length" if ev_type == "response.incomplete" else "stop",
                            raw_in,
                            ev_c,
                            effective_ctx,
                            explicit_max_tokens,
                        ):
                            self._record_context_exhaustion_pressure(
                                cal_key, effective_ctx
                            )
                        if spec["store"] and final_resp:
                            self._store_response(final_resp, stored_input_items)
                        final_usage = (
                            final_resp.get("usage")
                            if isinstance(final_resp.get("usage"), dict)
                            else None
                        )
                        self._finalize_request(
                            slot,
                            state="completed",
                            usage_override=final_usage,
                            fallback_text=_extract_native_completion_text(final_resp),
                            fallback_prompt_tokens=int(
                                math.ceil(est_in * self._get_token_scale(cal_key))
                            ),
                        )
                        with self.lock:
                            slot["terminal_emitted"] = True
                        await self._enqueue(
                            slot, task, format_sse_event(ev_type, ev_obj)
                        )
                        break
                    elif ev_type:
                        await self._enqueue(
                            slot, task, format_sse_event(ev_type, ev_obj)
                        )
                if not saw_terminal:
                    raise _ColabOnePublicClientError("推理连接提前中断")
                return True, effective_ctx, cal_key, est_in, False, min_wire_input_tokens

        resp = await http.post(
            "http://127.0.0.1:8081/v1/responses",
            json=native_payload,
        )
        task.check()
        if resp.status_code in (404, 405, 501):
            self._mark_native_dialect_unsupported("responses")
            return False, effective_ctx, cal_key, est_in, False, min_wire_input_tokens
        if resp.status_code != 200:
            err = _parse_llama_error(
                resp.status_code,
                resp.content[:65536],
                default_ctx=effective_ctx,
                param="input",
            )
            if err.error_code == "context_length_exceeded":
                return await _handle_native_overflow(err)
            raise err
        if len(resp.content) > MAX_RESPONSE_BYTES:
            raise _ColabOnePublicClientError("推理响应超过大小限制")
        resp_obj = resp.json()
        if not isinstance(resp_obj, dict):
            raise _ColabOnePublicClientError("推理返回了无效 JSON")
        resp_obj["model"] = spec["model"]
        usage_in, real_out = _extract_usage(resp_obj)
        chat_timings = _extract_timings(resp_obj)
        real_in, allow_downward = _authoritative_prompt_tokens(usage_in, chat_timings)
        self._observe_real_prompt_tokens(
            cal_key, est_in, real_in, allow_downward=allow_downward
        )
        if _is_context_exhausted_length_stop(
            "length" if resp_obj.get("status") == "incomplete" else "stop",
            real_in,
            real_out,
            effective_ctx,
            explicit_max_tokens,
        ):
            new_boost = self._record_context_exhaustion_pressure(cal_key, effective_ctx)
            if compaction_enabled:
                new_scale = self._get_token_scale(cal_key)
                retry_target = _compute_target_input_budget(
                    effective_ctx,
                    explicit_max_tokens,
                    reasoning_effort=raw_reasoning_effort,
                    extra_reserve=new_boost,
                )
                est_retry_target = max(
                    256,
                    min(int(retry_target / new_scale), int(est_in * 0.72)),
                )
                comp_res = await self._auto_compact_chat_payload(
                    http,
                    task,
                    internal_model,
                    chat_payload,
                    ctx_tokens=effective_ctx,
                    target_input_budget=est_retry_target,
                    instructions=spec["instructions"],
                    force=True,
                    allow_cache=True,
                    mode=effective_mode,
                    max_fit_budget=est_retry_target,
                )
                if comp_res["compacted"]:
                    chat_payload["messages"] = comp_res["messages"]
                    est_in = comp_res["compacted_tokens"]
                    orig_toks = max(
                        real_in or 0, int(math.ceil(raw_est_in * new_scale))
                    )
                    min_wire_input_tokens = max(min_wire_input_tokens or 0, orig_toks)
                    self._record_compaction_metric(
                        slot,
                        original_tokens=orig_toks,
                        compacted_tokens=int(math.ceil(est_in * new_scale)),
                        stage=comp_res["stage"],
                        ctx_tokens=effective_ctx,
                        trigger="reactive_kv_exhausted",
                        policy_mode=effective_mode,
                        header_override=header_override,
                        trigger_budget_tokens=retry_target,
                        duration_ms=comp_res.get("duration_ms"),
                        cache_hit=bool(comp_res.get("cache_hit")),
                        pruned_tool_outputs_count=int(
                            comp_res.get("pruned_tool_outputs_count") or 0
                        ),
                        summarized_groups_count=int(
                            comp_res.get("summarized_groups_count") or 0
                        ),
                        retained_groups_count=int(
                            comp_res.get("retained_groups_count") or 0
                        ),
                        chunks_count=int(comp_res.get("chunks_count") or 0),
                        summary_text=str(comp_res.get("summary_text") or ""),
                        before_outline=comp_res.get("before_outline"),
                    )
                    return False, effective_ctx, cal_key, est_in, True, min_wire_input_tokens
        if spec["store"]:
            self._store_response(resp_obj, stored_input_items)
        fallback_in_disp = int(math.ceil(est_in * self._get_token_scale(cal_key)))
        self._store_slot_payload(slot, "result", resp_obj)
        self._finalize_request(
            slot,
            state="completed",
            response_obj=resp_obj,
            usage_override=(
                resp_obj.get("usage")
                if isinstance(resp_obj.get("usage"), dict)
                else None
            ),
            fallback_text=_extract_native_completion_text(resp_obj),
            fallback_prompt_tokens=fallback_in_disp,
        )
        return True, effective_ctx, cal_key, est_in, False, min_wire_input_tokens

    async def _execute_native_anthropic(
        self,
        *,
        http: httpx.AsyncClient,
        task,
        slot: dict[str, Any],
        acc: dict[str, Any],
        spec: dict[str, Any],
        chat_payload: dict[str, Any],
        internal_model: str,
        effective_ctx: int,
        cal_key: str,
        est_in: int,
        raw_est_in: int,
        explicit_max_tokens: int | None,
        raw_reasoning_effort: str | None,
        eff_upstream_effort: str | None,
        policy_applied: bool,
        forced_override: bool,
        compaction_enabled: bool,
        effective_mode: str,
        header_override: str | None,
        send_keepalive: Callable[[], Any],
        stream: bool,
    ) -> tuple[bool, int, str, int, bool]:
        """Forward an Anthropic `/v1/messages` request natively to Strata's `/v1/messages` endpoint."""
        native_payload = prepare_native_anthropic_payload(
            spec,
            internal_model=internal_model,
            effective_effort=eff_upstream_effort,
            policy_applied=policy_applied,
            forced_override=forced_override,
            effective_ctx=effective_ctx,
        )

        async def _handle_native_overflow(
            err: ColabOneEngineError,
        ) -> tuple[bool, int, str, int, bool]:
            nonlocal effective_ctx, cal_key, est_in
            real_ctx = err.context_length or effective_ctx
            if real_ctx != effective_ctx:
                effective_ctx = real_ctx
                cal_key = self._calibration_key(internal_model, effective_ctx)
            self._observe_real_prompt_tokens(cal_key, est_in, err.prompt_tokens)
            if not compaction_enabled:
                raise err
            new_scale = self._get_token_scale(cal_key)
            real_in = max(
                int(math.ceil(raw_est_in * new_scale)),
                err.prompt_tokens or int(math.ceil(est_in * new_scale)),
            )
            tight_budget = _compute_reactive_tight_budget(
                effective_ctx,
                est_in,
                err.prompt_tokens,
                explicit_max_tokens,
                reasoning_effort=raw_reasoning_effort,
            )
            reactive_fit_budget = _compute_prune_fit_budget(
                effective_ctx,
                new_scale,
                tight_budget,
                est_prompt=est_in,
                real_prompt=err.prompt_tokens,
            )
            comp_res = await self._auto_compact_chat_payload(
                http,
                task,
                internal_model,
                chat_payload,
                ctx_tokens=effective_ctx,
                target_input_budget=tight_budget,
                instructions=None,
                force=True,
                keepalive_cb=send_keepalive if stream else None,
                allow_cache=True,
                mode=effective_mode,
                max_fit_budget=reactive_fit_budget,
            )
            if not comp_res["compacted"]:
                raise err
            chat_payload["messages"] = comp_res["messages"]
            est_in = comp_res["compacted_tokens"]
            self._record_compaction_metric(
                slot,
                original_tokens=real_in,
                compacted_tokens=int(math.ceil(est_in * new_scale)),
                stage=comp_res["stage"],
                ctx_tokens=effective_ctx,
                trigger="reactive_overflow",
                policy_mode=effective_mode,
                header_override=header_override,
                trigger_budget_tokens=int(math.ceil(tight_budget * new_scale)),
                duration_ms=comp_res.get("duration_ms"),
                cache_hit=bool(comp_res.get("cache_hit")),
                pruned_tool_outputs_count=int(
                    comp_res.get("pruned_tool_outputs_count") or 0
                ),
                summarized_groups_count=int(
                    comp_res.get("summarized_groups_count") or 0
                ),
                retained_groups_count=int(
                    comp_res.get("retained_groups_count") or 0
                ),
                chunks_count=int(comp_res.get("chunks_count") or 0),
                summary_text=str(comp_res.get("summary_text") or ""),
                before_outline=comp_res.get("before_outline"),
            )
            return False, effective_ctx, cal_key, est_in, True

        if stream:
            async with http.stream(
                "POST",
                "http://127.0.0.1:8081/v1/messages",
                json=native_payload,
            ) as response:
                if response.status_code in (404, 405, 501):
                    self._mark_native_dialect_unsupported("messages")
                    return False, effective_ctx, cal_key, est_in, False
                if response.status_code != 200:
                    err_body = await self._read_error_body(response)
                    err = _parse_llama_error(
                        response.status_code,
                        err_body,
                        default_ctx=effective_ctx,
                        param="messages",
                    )
                    if err.error_code == "context_length_exceeded":
                        return await _handle_native_overflow(err)
                    raise err

                current_event_name = ""
                saw_terminal = False
                last_usage: dict[str, Any] = {}
                async for line in self._iter_sse_lines_bounded(response, task):
                    task.check()
                    if not line:
                        current_event_name = ""
                        continue
                    if line.startswith(":"):
                        await self._enqueue(slot, task, (line + "\n\n").encode("utf-8"))
                        continue
                    if line.startswith("event:"):
                        current_event_name = line[6:].strip()
                        continue
                    if not line.startswith("data:"):
                        continue
                    raw_data = line[5:].strip()
                    if not raw_data:
                        continue
                    try:
                        ev_obj = json.loads(raw_data)
                    except ValueError:
                        continue
                    if not isinstance(ev_obj, dict):
                        continue
                    ev_type = str(ev_obj.get("type") or current_event_name or "")
                    if ev_type == "message_start" and isinstance(ev_obj.get("message"), dict):
                        patched_msg = dict(ev_obj["message"])
                        patched_msg["model"] = spec["model"]
                        ev_obj = {**ev_obj, "message": patched_msg}
                    delta_txt, ev_p, ev_c, ev_finish = (
                        _extract_anthropic_event_delta_and_usage(ev_obj)
                    )
                    if ev_p is not None:
                        last_usage["input_tokens"] = ev_p
                    if ev_c is not None:
                        last_usage["output_tokens"] = ev_c
                    if delta_txt or ev_p is not None or ev_c is not None or ev_finish:
                        self._record_raw_stream_progress(
                            slot,
                            time.perf_counter(),
                            delta_text=delta_txt,
                            prompt_tokens=ev_p,
                            completion_tokens=ev_c,
                            finish_reason=ev_finish,
                        )
                    if ev_type == "error":
                        self._store_slot_payload(
                            slot, "fail_event", format_anthropic_sse("error", ev_obj)
                        )
                        err_dict = (
                            ev_obj.get("error")
                            if isinstance(ev_obj.get("error"), dict)
                            else {}
                        )
                        raise ColabOneEngineError(
                            str(err_dict.get("message") or "推理失败"),
                            status_code=502,
                            error_code=str(err_dict.get("type") or "api_error"),
                        )
                    if ev_type == "message_stop":
                        saw_terminal = True
                        raw_in, allow_downward = _authoritative_prompt_tokens(
                            acc.get("prompt_tokens"), acc.get("timings")
                        )
                        self._observe_real_prompt_tokens(
                            cal_key, est_in, raw_in, allow_downward=allow_downward
                        )
                        if _is_context_exhausted_length_stop(
                            "length" if acc.get("finish_reason") == "max_tokens" else "stop",
                            raw_in,
                            acc.get("completion_tokens"),
                            effective_ctx,
                            explicit_max_tokens,
                        ):
                            self._record_context_exhaustion_pressure(
                                cal_key, effective_ctx
                            )
                        self._finalize_request(
                            slot,
                            state="completed",
                            usage_override=last_usage or None,
                            fallback_prompt_tokens=int(
                                math.ceil(est_in * self._get_token_scale(cal_key))
                            ),
                        )
                        with self.lock:
                            slot["terminal_emitted"] = True
                        await self._enqueue(
                            slot, task, format_anthropic_sse(ev_type, ev_obj)
                        )
                        break
                    elif ev_type:
                        await self._enqueue(
                            slot, task, format_anthropic_sse(ev_type, ev_obj)
                        )
                if not saw_terminal:
                    raise _ColabOnePublicClientError("推理连接提前中断")
                return True, effective_ctx, cal_key, est_in, False

        resp = await http.post(
            "http://127.0.0.1:8081/v1/messages",
            json=native_payload,
        )
        task.check()
        if resp.status_code in (404, 405, 501):
            self._mark_native_dialect_unsupported("messages")
            return False, effective_ctx, cal_key, est_in, False
        if resp.status_code != 200:
            err = _parse_llama_error(
                resp.status_code,
                resp.content[:65536],
                default_ctx=effective_ctx,
                param="messages",
            )
            if err.error_code == "context_length_exceeded":
                return await _handle_native_overflow(err)
            raise err
        if len(resp.content) > MAX_RESPONSE_BYTES:
            raise _ColabOnePublicClientError("推理响应超过大小限制")
        resp_obj = resp.json()
        if not isinstance(resp_obj, dict):
            raise _ColabOnePublicClientError("推理返回了无效 JSON")
        resp_obj["model"] = spec["model"]
        usage_in, real_out = _extract_usage(resp_obj)
        real_in, allow_downward = _authoritative_prompt_tokens(
            usage_in, _extract_timings(resp_obj)
        )
        self._observe_real_prompt_tokens(
            cal_key, est_in, real_in, allow_downward=allow_downward
        )
        if _is_context_exhausted_length_stop(
            "length" if resp_obj.get("stop_reason") == "max_tokens" else "stop",
            real_in,
            real_out,
            effective_ctx,
            explicit_max_tokens,
        ):
            new_boost = self._record_context_exhaustion_pressure(cal_key, effective_ctx)
            if compaction_enabled:
                new_scale = self._get_token_scale(cal_key)
                retry_target = _compute_target_input_budget(
                    effective_ctx,
                    explicit_max_tokens,
                    reasoning_effort=raw_reasoning_effort,
                    extra_reserve=new_boost,
                )
                est_retry_target = max(
                    256,
                    min(int(retry_target / new_scale), int(est_in * 0.72)),
                )
                comp_res = await self._auto_compact_chat_payload(
                    http,
                    task,
                    internal_model,
                    chat_payload,
                    ctx_tokens=effective_ctx,
                    target_input_budget=est_retry_target,
                    instructions=None,
                    force=True,
                    allow_cache=True,
                    mode=effective_mode,
                    max_fit_budget=est_retry_target,
                )
                if comp_res["compacted"]:
                    chat_payload["messages"] = comp_res["messages"]
                    est_in = comp_res["compacted_tokens"]
                    orig_toks = max(
                        real_in or 0, int(math.ceil(raw_est_in * new_scale))
                    )
                    self._record_compaction_metric(
                        slot,
                        original_tokens=orig_toks,
                        compacted_tokens=int(math.ceil(est_in * new_scale)),
                        stage=comp_res["stage"],
                        ctx_tokens=effective_ctx,
                        trigger="reactive_kv_exhausted",
                        policy_mode=effective_mode,
                        header_override=header_override,
                        trigger_budget_tokens=retry_target,
                        duration_ms=comp_res.get("duration_ms"),
                        cache_hit=bool(comp_res.get("cache_hit")),
                        pruned_tool_outputs_count=int(
                            comp_res.get("pruned_tool_outputs_count") or 0
                        ),
                        summarized_groups_count=int(
                            comp_res.get("summarized_groups_count") or 0
                        ),
                        retained_groups_count=int(
                            comp_res.get("retained_groups_count") or 0
                        ),
                        chunks_count=int(comp_res.get("chunks_count") or 0),
                        summary_text=str(comp_res.get("summary_text") or ""),
                        before_outline=comp_res.get("before_outline"),
                    )
                    return False, effective_ctx, cal_key, est_in, True
        fallback_in_disp = int(math.ceil(est_in * self._get_token_scale(cal_key)))
        self._store_slot_payload(slot, "result", resp_obj)
        self._finalize_request(
            slot,
            state="completed",
            response_obj=resp_obj,
            usage_override=(
                resp_obj.get("usage")
                if isinstance(resp_obj.get("usage"), dict)
                else None
            ),
            fallback_text=_extract_native_completion_text(resp_obj),
            fallback_prompt_tokens=fallback_in_disp,
        )
        return True, effective_ctx, cal_key, est_in, False

    def messages(
        self,
        raw_body: Any,
        *,
        auto_compact: bool = True,
        compact_mode_override: str | None = None,
        _return_slot: bool = False,
    ):
        spec = normalize_anthropic_request(raw_body)
        stream = spec["stream"]
        metric, acc = self._init_slot_metric("messages", spec["model"], stream)
        slot: dict[str, Any] = {
            "kind": "messages",
            "stream": stream,
            "result": None,
            "error_info": None,
            "queue": queue.Queue(maxsize=512),
            "fail_event": None,
            "metric": metric,
            "acc": acc,
        }

        def run(task):
            async def consume():
                from server.runtime import ColabOneCancelledError

                loop, current = asyncio.get_running_loop(), asyncio.current_task()
                _set_task_cancel_hook(
                    task, lambda: loop.call_soon_threadsafe(current.cancel)
                )
                translator: ColabOneAnthropicStreamTranslator | None = None
                est_in: int | None = None
                cal_key = ""
                try:
                    task.check()
                    async with asyncio.timeout(600 if stream else 300):
                        async with httpx.AsyncClient(
                            trust_env=False,
                            transport=self.runtime.chat_transport,
                            timeout=httpx.Timeout(300, connect=10),
                        ) as http:
                            internal_model = slot.get("internal_model") or spec["model"]
                            active_profile = self.active_reasoning_profile(internal_model)
                            chat_payload = dict(spec["chat_payload"])
                            client_upstream_effort = (
                                chat_payload.get("reasoning_effort")
                                if isinstance(chat_payload.get("reasoning_effort"), str)
                                else None
                            )
                            (
                                eff_upstream_effort,
                                eff_raw_effort,
                                policy_applied,
                                forced_override,
                            ) = self._resolve_effective_reasoning_effort(
                                client_upstream_effort,
                                spec.get("raw_reasoning_effort"),
                            )
                            msg_adapt_target = (
                                eff_upstream_effort
                                if policy_applied
                                else (eff_raw_effort or eff_upstream_effort)
                            )
                            if policy_applied or msg_adapt_target is not None:
                                _apply_reasoning_effort_to_payload(
                                    chat_payload,
                                    msg_adapt_target,
                                    forced_override=forced_override,
                                    profile=active_profile,
                                    from_policy=policy_applied,
                                )
                            if policy_applied:
                                spec["raw_reasoning_effort"] = eff_raw_effort
                            ctx_tokens = self._active_context_length(internal_model)
                            raw_est_in = estimate_messages_tokens(
                                chat_payload["messages"], chat_payload.get("tools")
                            )
                            est_in = raw_est_in
                            gateway_auto_compacted = False

                            async def send_keepalive():
                                if stream:
                                    await self._enqueue(slot, task, b": compacting\n\n")

                            effective_ctx = ctx_tokens
                            cal_key = self._calibration_key(internal_model, effective_ctx)
                            raw_reasoning_effort = spec.get("raw_reasoning_effort")
                            explicit_max_tokens = _clamp_upstream_max_tokens(
                                chat_payload, effective_ctx
                            )
                            effective_mode, effective_trigger_pct, header_override = (
                                self._resolve_effective_compaction_policy(
                                    auto_compact=auto_compact,
                                    compact_mode_override=compact_mode_override,
                                )
                            )
                            compaction_enabled = effective_mode != "off"
                            target_budget = _compute_target_input_budget(
                                effective_ctx,
                                explicit_max_tokens,
                                reasoning_effort=raw_reasoning_effort,
                                extra_reserve=self._get_output_reserve_boost(cal_key),
                                trigger_pct=effective_trigger_pct,
                            )
                            if (
                                compaction_enabled
                                and self.runtime.chat_transport is None
                                and not self._has_token_scale(cal_key)
                                and est_in >= int(target_budget * 0.45)
                            ):
                                probed = await self._probe_exact_prompt_tokens(
                                    http,
                                    chat_payload.get("messages") or [],
                                    chat_payload.get("tools"),
                                )
                                task.check()
                                if probed is not None:
                                    self._observe_real_prompt_tokens(
                                        cal_key,
                                        est_in,
                                        probed,
                                        allow_downward=False,
                                    )
                            scale = self._get_token_scale(cal_key)
                            calibrated_est_in = int(math.ceil(est_in * scale))
                            calibrated_raw_in = int(math.ceil(raw_est_in * scale))
                            if compaction_enabled and calibrated_est_in > target_budget:
                                est_target_budget = max(256, int(target_budget / scale))
                                est_fit_budget = _compute_prune_fit_budget(
                                    effective_ctx, scale, est_target_budget
                                )
                                comp_res = await self._auto_compact_chat_payload(
                                    http,
                                    task,
                                    internal_model,
                                    chat_payload,
                                    ctx_tokens=effective_ctx,
                                    target_input_budget=est_target_budget,
                                    instructions=None,
                                    keepalive_cb=send_keepalive,
                                    mode=effective_mode,
                                    max_fit_budget=est_fit_budget,
                                )
                                if comp_res["compacted"]:
                                    chat_payload["messages"] = comp_res["messages"]
                                    est_in = comp_res["compacted_tokens"]
                                    gateway_auto_compacted = True
                                    orig_toks = max(
                                        calibrated_raw_in,
                                        int(math.ceil(comp_res["original_tokens"] * scale)),
                                    )
                                    self._record_compaction_metric(
                                        slot,
                                        original_tokens=orig_toks,
                                        compacted_tokens=int(math.ceil(est_in * scale)),
                                        stage=comp_res["stage"],
                                        ctx_tokens=ctx_tokens,
                                        trigger="proactive",
                                        policy_mode=effective_mode,
                                        header_override=header_override,
                                        trigger_budget_tokens=target_budget,
                                        duration_ms=comp_res.get("duration_ms"),
                                        cache_hit=bool(comp_res.get("cache_hit")),
                                        pruned_tool_outputs_count=int(
                                            comp_res.get("pruned_tool_outputs_count") or 0
                                        ),
                                        summarized_groups_count=int(
                                            comp_res.get("summarized_groups_count") or 0
                                        ),
                                        retained_groups_count=int(
                                            comp_res.get("retained_groups_count") or 0
                                        ),
                                        chunks_count=int(comp_res.get("chunks_count") or 0),
                                        summary_text=str(comp_res.get("summary_text") or ""),
                                        before_outline=comp_res.get("before_outline"),
                                    )

                            native_handled = False
                            if (
                                self._supports_native_dialect("messages")
                                and not gateway_auto_compacted
                            ):
                                (
                                    native_handled,
                                    effective_ctx,
                                    cal_key,
                                    est_in,
                                    gateway_auto_compacted,
                                ) = await self._execute_native_anthropic(
                                    http=http,
                                    task=task,
                                    slot=slot,
                                    acc=acc,
                                    spec=spec,
                                    chat_payload=chat_payload,
                                    internal_model=internal_model,
                                    effective_ctx=effective_ctx,
                                    cal_key=cal_key,
                                    est_in=est_in,
                                    raw_est_in=raw_est_in,
                                    explicit_max_tokens=explicit_max_tokens,
                                    raw_reasoning_effort=raw_reasoning_effort,
                                    eff_upstream_effort=eff_upstream_effort,
                                    policy_applied=policy_applied,
                                    forced_override=forced_override,
                                    compaction_enabled=compaction_enabled,
                                    effective_mode=effective_mode,
                                    header_override=header_override,
                                    send_keepalive=send_keepalive,
                                    stream=stream,
                                )

                            if native_handled:
                                pass
                            elif stream:
                                translator = ColabOneAnthropicStreamTranslator(
                                    spec,
                                    fallback_input_tokens=int(
                                        math.ceil(est_in * self._get_token_scale(cal_key))
                                    ),
                                )
                                for ev in translator.start():
                                    await self._enqueue(slot, task, ev)
                                reactive_retried = False
                                stripped_template_kwargs = False
                                degraded_reasoning_effort = False
                                while True:
                                    async with http.stream(
                                        "POST",
                                        "http://127.0.0.1:8081/v1/chat/completions",
                                        json=chat_payload,
                                    ) as response:
                                        if response.status_code != 200:
                                            err_body = await self._read_error_body(response)
                                            err = _parse_llama_error(
                                                response.status_code,
                                                err_body,
                                                default_ctx=effective_ctx,
                                                param="messages",
                                            )
                                            if (
                                                err.error_code != "context_length_exceeded"
                                                and response.status_code in (400, 422)
                                            ):
                                                (
                                                    retried,
                                                    stripped_template_kwargs,
                                                    degraded_reasoning_effort,
                                                ) = _degrade_reasoning_payload_on_4xx(
                                                    chat_payload,
                                                    stripped_template_kwargs=stripped_template_kwargs,
                                                    degraded_effort=degraded_reasoning_effort,
                                                )
                                                if retried:
                                                    continue
                                            if err.error_code == "context_length_exceeded":
                                                real_ctx = err.context_length or effective_ctx
                                                if real_ctx != effective_ctx:
                                                    effective_ctx = real_ctx
                                                    cal_key = self._calibration_key(
                                                        internal_model, effective_ctx
                                                    )
                                                self._observe_real_prompt_tokens(
                                                    cal_key, est_in, err.prompt_tokens
                                                )
                                            if (
                                                compaction_enabled
                                                and not reactive_retried
                                                and err.error_code == "context_length_exceeded"
                                            ):
                                                reactive_retried = True
                                                new_scale = self._get_token_scale(cal_key)
                                                real_in = max(
                                                    int(math.ceil(raw_est_in * new_scale)),
                                                    err.prompt_tokens
                                                    or int(math.ceil(est_in * new_scale)),
                                                )
                                                tight_budget = _compute_reactive_tight_budget(
                                                    effective_ctx,
                                                    est_in,
                                                    err.prompt_tokens,
                                                    explicit_max_tokens,
                                                    reasoning_effort=raw_reasoning_effort,
                                                )
                                                reactive_fit_budget = _compute_prune_fit_budget(
                                                    effective_ctx,
                                                    new_scale,
                                                    tight_budget,
                                                    est_prompt=est_in,
                                                    real_prompt=err.prompt_tokens,
                                                )
                                                comp_res = await self._auto_compact_chat_payload(
                                                    http,
                                                    task,
                                                    internal_model,
                                                    chat_payload,
                                                    ctx_tokens=effective_ctx,
                                                    target_input_budget=tight_budget,
                                                    instructions=None,
                                                    force=True,
                                                    keepalive_cb=send_keepalive,
                                                    allow_cache=not gateway_auto_compacted,
                                                    mode=effective_mode,
                                                    max_fit_budget=reactive_fit_budget,
                                                )
                                                if comp_res["compacted"]:
                                                    chat_payload["messages"] = comp_res["messages"]
                                                    est_in = comp_res["compacted_tokens"]
                                                    gateway_auto_compacted = True
                                                    translator.fallback_input_tokens = int(
                                                        math.ceil(est_in * new_scale)
                                                    )
                                                    self._record_compaction_metric(
                                                        slot,
                                                        original_tokens=real_in,
                                                        compacted_tokens=int(
                                                            math.ceil(est_in * new_scale)
                                                        ),
                                                        stage=comp_res["stage"],
                                                        ctx_tokens=effective_ctx,
                                                        trigger="reactive_overflow",
                                                        policy_mode=effective_mode,
                                                        header_override=header_override,
                                                        trigger_budget_tokens=int(
                                                            math.ceil(tight_budget * new_scale)
                                                        ),
                                                        duration_ms=comp_res.get("duration_ms"),
                                                        cache_hit=bool(comp_res.get("cache_hit")),
                                                        pruned_tool_outputs_count=int(
                                                            comp_res.get("pruned_tool_outputs_count")
                                                            or 0
                                                        ),
                                                        summarized_groups_count=int(
                                                            comp_res.get("summarized_groups_count")
                                                            or 0
                                                        ),
                                                        retained_groups_count=int(
                                                            comp_res.get("retained_groups_count")
                                                            or 0
                                                        ),
                                                        chunks_count=int(
                                                            comp_res.get("chunks_count") or 0
                                                        ),
                                                        summary_text=str(
                                                            comp_res.get("summary_text") or ""
                                                        ),
                                                        before_outline=comp_res.get(
                                                            "before_outline"
                                                        ),
                                                    )
                                                    continue
                                            raise err

                                        finished = False
                                        async for line in self._iter_sse_lines_bounded(
                                            response, task
                                        ):
                                            task.check()
                                            if not line.startswith("data:"):
                                                continue
                                            raw_data = line[5:].strip()
                                            if not raw_data:
                                                continue
                                            if raw_data == "[DONE]":
                                                finished = True
                                                break
                                            try:
                                                chunk = json.loads(raw_data)
                                            except ValueError:
                                                continue
                                            if isinstance(chunk, dict):
                                                self._record_stream_delta(
                                                    slot, chunk, time.perf_counter()
                                                )
                                                for ev in translator.feed_chunk(chunk):
                                                    await self._enqueue(slot, task, ev)
                                        if not finished:
                                            raise _ColabOnePublicClientError("推理连接提前中断")
                                    break
                                usage_in, raw_out = _extract_usage(
                                    {"usage": translator.raw_usage}
                                    if isinstance(translator.raw_usage, dict)
                                    else {}
                                )
                                raw_in, allow_downward = _authoritative_prompt_tokens(
                                    usage_in, acc.get("timings")
                                )
                                if raw_out is None:
                                    raw_out = acc.get("timings", {}).get("predicted_n")
                                self._observe_real_prompt_tokens(
                                    cal_key, est_in, raw_in, allow_downward=allow_downward
                                )
                                if _is_context_exhausted_length_stop(
                                    translator.finish_reason,
                                    raw_in,
                                    raw_out,
                                    effective_ctx,
                                    explicit_max_tokens,
                                ):
                                    self._record_context_exhaustion_pressure(
                                        cal_key, effective_ctx
                                    )
                                terminal_events = list(translator.finish())
                                seppia_timings = (
                                    await self._fetch_seppia_last_request_timings(
                                        http,
                                        existing_timings=acc.get("timings"),
                                        expected_prompt_tokens=acc.get("prompt_tokens"),
                                        expected_completion_tokens=acc.get(
                                            "completion_tokens"
                                        ),
                                    )
                                )
                                self._finalize_request(
                                    slot,
                                    state="completed",
                                    usage_override=(
                                        translator.raw_usage
                                        if isinstance(translator.raw_usage, dict)
                                        else None
                                    ),
                                    timings_override=seppia_timings,
                                    fallback_prompt_tokens=int(
                                        math.ceil(est_in * self._get_token_scale(cal_key))
                                    ),
                                )
                                with self.lock:
                                    slot["terminal_emitted"] = True
                                for ev in terminal_events:
                                    await self._enqueue(slot, task, ev)
                            else:
                                try:
                                    chat_json = await self._post_chat_json(
                                        http,
                                        task,
                                        chat_payload,
                                        default_ctx=effective_ctx,
                                        error_param="messages",
                                        retry_strip_template_kwargs=True,
                                    )
                                except ColabOneEngineError as err:
                                    if err.error_code == "context_length_exceeded":
                                        real_ctx = err.context_length or effective_ctx
                                        if real_ctx != effective_ctx:
                                            effective_ctx = real_ctx
                                            cal_key = self._calibration_key(
                                                internal_model, effective_ctx
                                            )
                                        self._observe_real_prompt_tokens(
                                            cal_key, est_in, err.prompt_tokens
                                        )
                                    if compaction_enabled and err.error_code == "context_length_exceeded":
                                        new_scale = self._get_token_scale(cal_key)
                                        real_in = max(
                                            int(math.ceil(raw_est_in * new_scale)),
                                            err.prompt_tokens
                                            or int(math.ceil(est_in * new_scale)),
                                        )
                                        tight_budget = _compute_reactive_tight_budget(
                                            effective_ctx,
                                            est_in,
                                            err.prompt_tokens,
                                            explicit_max_tokens,
                                            reasoning_effort=raw_reasoning_effort,
                                        )
                                        reactive_fit_budget = _compute_prune_fit_budget(
                                            effective_ctx,
                                            new_scale,
                                            tight_budget,
                                            est_prompt=est_in,
                                            real_prompt=err.prompt_tokens,
                                        )
                                        comp_res = await self._auto_compact_chat_payload(
                                            http,
                                            task,
                                            internal_model,
                                            chat_payload,
                                            ctx_tokens=effective_ctx,
                                            target_input_budget=tight_budget,
                                            instructions=None,
                                            force=True,
                                            allow_cache=not gateway_auto_compacted,
                                            mode=effective_mode,
                                            max_fit_budget=reactive_fit_budget,
                                        )
                                        if not comp_res["compacted"]:
                                            raise
                                        chat_payload["messages"] = comp_res["messages"]
                                        est_in = comp_res["compacted_tokens"]
                                        gateway_auto_compacted = True
                                        self._record_compaction_metric(
                                            slot,
                                            original_tokens=real_in,
                                            compacted_tokens=int(
                                                math.ceil(est_in * new_scale)
                                            ),
                                            stage=comp_res["stage"],
                                            ctx_tokens=effective_ctx,
                                            trigger="reactive_overflow",
                                            policy_mode=effective_mode,
                                            header_override=header_override,
                                            trigger_budget_tokens=int(
                                                math.ceil(tight_budget * new_scale)
                                            ),
                                            duration_ms=comp_res.get("duration_ms"),
                                            cache_hit=bool(comp_res.get("cache_hit")),
                                            pruned_tool_outputs_count=int(
                                                comp_res.get("pruned_tool_outputs_count") or 0
                                            ),
                                            summarized_groups_count=int(
                                                comp_res.get("summarized_groups_count") or 0
                                            ),
                                            retained_groups_count=int(
                                                comp_res.get("retained_groups_count") or 0
                                            ),
                                            chunks_count=int(comp_res.get("chunks_count") or 0),
                                            summary_text=str(
                                                comp_res.get("summary_text") or ""
                                            ),
                                            before_outline=comp_res.get("before_outline"),
                                        )
                                        chat_json = await self._post_chat_json(
                                            http,
                                            task,
                                            chat_payload,
                                            default_ctx=effective_ctx,
                                            error_param="messages",
                                            retry_strip_template_kwargs=True,
                                        )
                                    else:
                                        raise
                                usage_in, real_out = _extract_usage(chat_json)
                                chat_timings = _extract_timings(chat_json)
                                real_in, allow_downward = _authoritative_prompt_tokens(
                                    usage_in, chat_timings
                                )
                                if real_out is None:
                                    real_out = chat_timings.get("predicted_n")
                                self._observe_real_prompt_tokens(
                                    cal_key, est_in, real_in, allow_downward=allow_downward
                                )
                                if _is_context_exhausted_length_stop(
                                    _extract_choice_finish_reason(chat_json),
                                    real_in,
                                    real_out,
                                    effective_ctx,
                                    explicit_max_tokens,
                                ):
                                    new_boost = self._record_context_exhaustion_pressure(
                                        cal_key, effective_ctx
                                    )
                                    if compaction_enabled:
                                        new_scale = self._get_token_scale(cal_key)
                                        retry_target = _compute_target_input_budget(
                                            effective_ctx,
                                            explicit_max_tokens,
                                            reasoning_effort=raw_reasoning_effort,
                                            extra_reserve=new_boost,
                                            trigger_pct=effective_trigger_pct,
                                        )
                                        est_retry_target = max(
                                            256,
                                            min(
                                                int(retry_target / new_scale),
                                                int(est_in * 0.72),
                                            ),
                                        )
                                        comp_res = await self._auto_compact_chat_payload(
                                            http,
                                            task,
                                            internal_model,
                                            chat_payload,
                                            ctx_tokens=effective_ctx,
                                            target_input_budget=est_retry_target,
                                            instructions=None,
                                            force=True,
                                            allow_cache=not gateway_auto_compacted,
                                            mode=effective_mode,
                                            max_fit_budget=est_retry_target,
                                        )
                                        if comp_res["compacted"]:
                                            chat_payload["messages"] = comp_res["messages"]
                                            est_in = comp_res["compacted_tokens"]
                                            gateway_auto_compacted = True
                                            orig_toks = max(
                                                real_in or 0,
                                                int(math.ceil(raw_est_in * new_scale)),
                                            )
                                            self._record_compaction_metric(
                                                slot,
                                                original_tokens=orig_toks,
                                                compacted_tokens=int(
                                                    math.ceil(est_in * new_scale)
                                                ),
                                                stage=comp_res["stage"],
                                                ctx_tokens=effective_ctx,
                                                trigger="reactive_kv_exhausted",
                                                policy_mode=effective_mode,
                                                header_override=header_override,
                                                trigger_budget_tokens=retry_target,
                                                duration_ms=comp_res.get("duration_ms"),
                                                cache_hit=bool(comp_res.get("cache_hit")),
                                                pruned_tool_outputs_count=int(
                                                    comp_res.get("pruned_tool_outputs_count") or 0
                                                ),
                                                summarized_groups_count=int(
                                                    comp_res.get("summarized_groups_count") or 0
                                                ),
                                                retained_groups_count=int(
                                                    comp_res.get("retained_groups_count") or 0
                                                ),
                                                chunks_count=int(comp_res.get("chunks_count") or 0),
                                                summary_text=str(
                                                    comp_res.get("summary_text") or ""
                                                ),
                                                before_outline=comp_res.get("before_outline"),
                                            )
                                            chat_json = await self._post_chat_json(
                                                http,
                                                task,
                                                chat_payload,
                                                default_ctx=effective_ctx,
                                                error_param="messages",
                                                retry_strip_template_kwargs=True,
                                            )
                                            usage_in, real_out = _extract_usage(chat_json)
                                            chat_timings = _extract_timings(chat_json)
                                            retry_in, retry_allow_down = (
                                                _authoritative_prompt_tokens(
                                                    usage_in, chat_timings
                                                )
                                            )
                                            self._observe_real_prompt_tokens(
                                                cal_key,
                                                est_in,
                                                retry_in,
                                                allow_downward=retry_allow_down,
                                            )
                                fallback_in_disp = int(
                                    math.ceil(est_in * self._get_token_scale(cal_key))
                                )
                                msg_obj = chat_completion_to_anthropic_message(
                                    chat_json,
                                    spec,
                                    fallback_input_tokens=fallback_in_disp,
                                )
                                seppia_timings = (
                                    await self._fetch_seppia_last_request_timings(
                                        http,
                                        existing_timings=chat_timings,
                                        expected_prompt_tokens=usage_in,
                                        expected_completion_tokens=real_out,
                                    )
                                )
                                self._store_slot_payload(slot, "result", msg_obj)
                                self._finalize_request(
                                    slot,
                                    state="completed",
                                    response_obj=chat_json,
                                    usage_override=(
                                        msg_obj.get("usage")
                                        if isinstance(msg_obj.get("usage"), dict)
                                        else None
                                    ),
                                    timings_override=seppia_timings,
                                    fallback_text=_extract_completion_text(chat_json),
                                    fallback_prompt_tokens=fallback_in_disp,
                                )
                    task.note("外部 API Messages 生成完成")
                except (asyncio.CancelledError, ColabOneCancelledError):
                    if stream:
                        if translator is None:
                            translator = ColabOneAnthropicStreamTranslator(spec)
                        self._store_slot_payload(
                            slot, "fail_event", translator.fail("API 请求已取消")
                        )
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="cancelled",
                        error="API 请求已取消",
                        fallback_prompt_tokens=cal_fallback,
                    )
                    raise ColabOneCancelledError("API 请求已取消") from None
                except (TimeoutError, httpx.TimeoutException):
                    msg = "推理超时；请减少 max_tokens，或开启流式调用（stream=true）"
                    if stream:
                        if translator is None:
                            translator = ColabOneAnthropicStreamTranslator(spec)
                        self._store_slot_payload(slot, "fail_event", translator.fail(msg))
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=msg,
                        fallback_prompt_tokens=cal_fallback,
                    )
                    raise RuntimeError(msg) from None
                except httpx.HTTPError:
                    msg = "无法连接远端推理引擎"
                    if stream:
                        if translator is None:
                            translator = ColabOneAnthropicStreamTranslator(spec)
                        self._store_slot_payload(slot, "fail_event", translator.fail(msg))
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=msg,
                        fallback_prompt_tokens=cal_fallback,
                    )
                    raise RuntimeError(msg) from None
                except ColabOneEngineError as exc:
                    slot["error_info"] = exc.to_info()
                    if stream and not slot.get("fail_event"):
                        if translator is None:
                            translator = ColabOneAnthropicStreamTranslator(spec)
                        self._store_slot_payload(
                            slot,
                            "fail_event",
                            translator.fail(exc.message, error_type=exc.error_type),
                        )
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=exc.message,
                        fallback_prompt_tokens=exc.prompt_tokens or cal_fallback,
                    )
                    raise
                except _ColabOnePublicClientError as exc:
                    msg = str(exc) or "推理失败"
                    if stream:
                        if translator is None:
                            translator = ColabOneAnthropicStreamTranslator(spec)
                        self._store_slot_payload(slot, "fail_event", translator.fail(msg))
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=msg,
                        fallback_prompt_tokens=cal_fallback,
                    )
                    raise RuntimeError(msg) from None
                except Exception as exc:
                    safe_err = self._scrub_error_text(str(exc), "推理失败")
                    if stream:
                        if translator is None:
                            translator = ColabOneAnthropicStreamTranslator(spec)
                        self._store_slot_payload(
                            slot, "fail_event", translator.fail("推理失败")
                        )
                    cal_fallback = (
                        int(math.ceil(est_in * self._get_token_scale(cal_key)))
                        if isinstance(est_in, int)
                        else None
                    )
                    self._finalize_request(
                        slot,
                        state="failed",
                        error=safe_err,
                        fallback_prompt_tokens=cal_fallback,
                    )
                    raise RuntimeError("推理失败") from None
                finally:
                    _set_task_cancel_hook(task, None)

            asyncio.run(consume())

        est_msg_prompt = estimate_messages_tokens(
            spec["chat_payload"].get("messages") or [],
            spec["chat_payload"].get("tools"),
        )

        def _prepare_messages(internal_id: str, public_id: str) -> None:
            spec["model"] = public_id
            spec["chat_payload"]["model"] = internal_id

        identity, _, _ = self._submit_scheduled_request(
            task_kind="public_messages",
            model_req=spec["model"],
            slot=slot,
            metric=metric,
            est_prompt_tokens=est_msg_prompt,
            inner_run=run,
            prepare_locked=_prepare_messages,
            acquire_handler=_return_slot,
        )
        return (identity, stream, slot) if _return_slot else (identity, stream)

    async def count_tokens(self, raw_body: Any) -> dict[str, int]:
        """Handle `POST /v1/messages/count_tokens` using Strata natively when available, else calibrated estimate."""
        model_req, est = estimate_anthropic_input_tokens(raw_body)
        with self.runtime.lock:
            internal_id, _ = self.require_model(model_req)
            ctx_tokens = self._active_context_length(internal_id)
        if self._supports_native_dialect("messages") and isinstance(raw_body, dict):
            native_body = {**raw_body, "model": internal_id}
            try:
                async with httpx.AsyncClient(
                    trust_env=False,
                    transport=self.runtime.chat_transport,
                    timeout=httpx.Timeout(10, connect=3),
                ) as http:
                    resp = await http.post(
                        "http://127.0.0.1:8081/v1/messages/count_tokens",
                        json=native_body,
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        if isinstance(data, dict):
                            exact = _nonneg_int(data.get("input_tokens"))
                            if exact is not None:
                                return {"input_tokens": exact}
            except Exception:
                pass
        cal_key = self._calibration_key(internal_id, ctx_tokens)
        return {"input_tokens": max(1, int(math.ceil(est * self._get_token_scale(cal_key))))}

    def _acquire_slot_for_http(self, identity: str) -> dict[str, Any]:
        with self.lock:
            slot = self.jobs[identity]
            slot["active_handlers"] = int(slot.get("active_handlers", 0) or 0) + 1
            self._active_http_handlers += 1
            return slot


class ColabOneBodyLimit:
    _ZERO_BODY_METHODS = frozenset({"GET", "DELETE", "HEAD", "OPTIONS"})
    _BODY_READ_TIMEOUT_SECONDS = 30.0

    def __init__(self, app, *, gateway=None, max_bytes: int = MAX_BODY_BYTES):
        self.app = app
        self.gateway = gateway
        self.max_bytes = max(1, int(max_bytes))

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        method = str(scope.get("method") or "GET").upper()
        raw_path = str(scope.get("path") or "")
        path = _normalize_public_api_path(method, raw_path)
        if path != raw_path:
            scope = {**scope, "path": path}
            if "raw_path" in scope:
                scope["raw_path"] = _url_quote(
                    path, safe="/:@!$&'()*+,;=-._~"
                ).encode("ascii")
        is_health_probe = path == "/health" and method in ("GET", "HEAD")
        forbid_body = method in self._ZERO_BODY_METHODS or path == "/health"
        auth_values: list[str] = []
        x_api_key_values: list[str] = []
        cl_values: list[str] = []
        has_anthropic_header = False
        for raw_name, raw_val in scope.get("headers") or ():
            name = raw_name.lower()
            if name == b"authorization":
                auth_values.append(raw_val.decode("latin-1"))
            elif name == b"x-api-key":
                x_api_key_values.append(raw_val.decode("latin-1"))
            elif name in (b"anthropic-version", b"anthropic-beta"):
                has_anthropic_header = True
            elif name == b"content-length":
                cl_values.append(raw_val.decode("latin-1").strip())
        anthropic_errors = _is_anthropic_path(path) or (
            has_anthropic_header
            and path
            not in (
                "/v1/chat/completions",
                "/chat/completions",
                "/v1/responses",
                "/responses",
                "/v1/responses/compact",
                "/responses/compact",
                "/backend-api/codex/responses",
                "/backend-api/codex/responses/compact",
            )
        )

        def _err_resp(status: int, message: str, err_type: str = "api_error", code: int | None = None):
            if anthropic_errors:
                body: dict[str, Any] = {
                    "type": "error",
                    "error": {
                        "type": _anthropic_error_type(status, err_type),
                        "message": message,
                    },
                }
                return JSONResponse(body, status_code=status)
            err_inner: dict[str, Any] = {"message": message}
            if err_type:
                err_inner["type"] = err_type
            if code is not None:
                err_inner["code"] = code
            return JSONResponse({"error": err_inner}, status_code=status)

        if self.gateway is not None and not is_health_probe and method != "OPTIONS":
            with self.gateway.lock:
                enabled = bool(self.gateway.enabled)
                api_key = str(self.gateway.key or "")
            if not enabled or not api_key:
                return await _err_resp(503, "API 服务未开启", "api_error", 503)(
                    scope, receive, send
                )
            if len(auth_values) > 1 or len(x_api_key_values) > 1:
                return await _err_resp(401, "无效的 API Key", "api_error", 401)(
                    scope, receive, send
                )
            auth_header = auth_values[0] if auth_values else ""
            x_api_key_header = x_api_key_values[0] if x_api_key_values else ""
            if not _matches_colabone_api_key(
                api_key,
                authorization=auth_header,
                x_api_key=x_api_key_header,
            ):
                return await _err_resp(401, "无效的 API Key", "api_error", 401)(
                    scope, receive, send
                )

        if cl_values:
            parsed_lengths: set[int] = set()
            for raw_cl in cl_values:
                try:
                    val = int(raw_cl)
                except ValueError:
                    val = -1
                if val < 0:
                    return await _err_resp(
                        400, "无效的 Content-Length 请求头", "invalid_request_error"
                    )(scope, receive, send)
                parsed_lengths.add(val)
            if len(parsed_lengths) != 1:
                return await _err_resp(
                    400, "冲突的 Content-Length 请求头", "invalid_request_error"
                )(scope, receive, send)
            declared_len = next(iter(parsed_lengths))
            if forbid_body and declared_len > 0:
                return await _err_resp(
                    400, "该请求方法不允许携带请求体", "invalid_request_error"
                )(scope, receive, send)
            if declared_len > self.max_bytes:
                return await _err_resp(
                    413,
                    f"请求体最大 {self.max_bytes // (1024 * 1024)} MB",
                    "",
                )(scope, receive, send)

        chunks: list[bytes] = []
        total = 0
        err_resp_obj: JSONResponse | None = None
        try:
            async with asyncio.timeout(self._BODY_READ_TIMEOUT_SECONDS):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    if chunk:
                        if forbid_body:
                            err_resp_obj = _err_resp(
                                400,
                                "该请求方法不允许携带请求体",
                                "invalid_request_error",
                            )
                            break
                        total += len(chunk)
                        if total > self.max_bytes:
                            err_resp_obj = _err_resp(
                                413,
                                f"请求体最大 {self.max_bytes // (1024 * 1024)} MB",
                                "",
                            )
                            break
                        chunks.append(chunk)
                    if not message.get("more_body"):
                        break
        except TimeoutError:
            err_resp_obj = _err_resp(408, "读取请求体超时", "invalid_request_error")

        if err_resp_obj is not None:
            return await err_resp_obj(scope, receive, send)

        if not chunks:
            payload = b""
        elif len(chunks) == 1:
            payload = chunks[0]
        else:
            payload = b"".join(chunks)
        chunks.clear()
        sent = False

        async def replay():
            nonlocal sent, payload
            if not sent:
                sent = True
                data = payload
                payload = b""
                return {"type": "http.request", "body": data, "more_body": False}
            return await receive()

        return await self.app(scope, replay, send)


class _ColabOneGuardedStreamingResponse(StreamingResponse):
    """StreamingResponse that guarantees on_close runs even if client disconnects pre-body."""

    def __init__(
        self,
        *args: Any,
        on_close: Callable[[], None] | None = None,
        **kwargs: Any,
    ):
        super().__init__(*args, **kwargs)
        self._on_close = on_close

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            if self._on_close is not None:
                self._on_close()


def create_colabone_public_app(g):
    from server.runtime import ColabOneConflictError

    app = FastAPI(
        title="ColabOne Inference",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(ColabOneBodyLimit, gateway=g)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
        allow_credentials=False,
    )

    async def authorize(
        authorization: str = Header(default=""),
        x_api_key: str = Header(default="", alias="x-api-key"),
    ):
        with g.lock:
            enabled = g.enabled
            api_key = g.key
        if not enabled or not api_key:
            raise HTTPException(503, "API 服务未开启")
        if not _matches_colabone_api_key(
            api_key,
            authorization=authorization,
            x_api_key=x_api_key,
        ):
            raise HTTPException(401, "无效的 API Key")

    auth = [Depends(authorize)]

    def _is_anthropic_request(request: Request) -> bool:
        resolved = getattr(request.state, "colabone_dialect", None)
        if resolved is not None:
            return resolved == "messages"
        if _is_anthropic_path(request.url.path):
            return True
        if request.headers.get("anthropic-version") or request.headers.get("anthropic-beta"):
            return request.url.path not in (
                "/v1/chat/completions",
                "/chat/completions",
                "/v1/responses",
                "/responses",
                "/v1/responses/compact",
                "/responses/compact",
                "/backend-api/codex/responses",
                "/backend-api/codex/responses/compact",
            )
        return False

    ColabOneAPIError = ColabOnePublicAPIError

    @app.exception_handler(ColabOnePublicAPIError)
    async def api_error(request: Request, exc: ColabOnePublicAPIError):
        info = exc.info
        status = int(info.get("status_code") or 502)
        headers: dict[str, str] = {}
        retry_after = info.get("retry_after")
        if isinstance(retry_after, (int, float)) and retry_after > 0:
            headers["Retry-After"] = str(int(math.ceil(retry_after)))
        if _is_anthropic_request(request):
            return JSONResponse(
                {
                    "type": "error",
                    "error": {
                        "type": _anthropic_error_type(
                            status, str(info.get("type") or "api_error")
                        ),
                        "message": str(info.get("message") or "请求失败"),
                    },
                },
                status_code=status,
                headers=headers or None,
            )
        err_body: dict[str, Any] = {
            "message": str(info.get("message") or "请求失败"),
            "type": str(info.get("type") or "api_error"),
            "code": str(info.get("code") or "server_error"),
        }
        if info.get("param"):
            err_body["param"] = str(info["param"])
        return JSONResponse({"error": err_body}, status_code=status, headers=headers or None)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc):
        if _is_anthropic_request(request):
            return JSONResponse(
                {
                    "type": "error",
                    "error": {
                        "type": _anthropic_error_type(exc.status_code),
                        "message": str(exc.detail),
                    },
                },
                status_code=exc.status_code,
            )
        return JSONResponse(
            {
                "error": {
                    "message": str(exc.detail),
                    "type": "api_error",
                    "code": exc.status_code,
                }
            },
            status_code=exc.status_code,
        )

    @app.exception_handler(ColabOneConflictError)
    async def conflict(request: Request, exc):
        if _is_anthropic_request(request):
            return JSONResponse(
                {
                    "type": "error",
                    "error": {"type": "overloaded_error", "message": str(exc)},
                },
                status_code=409,
            )
        return JSONResponse(
            {"error": {"message": str(exc), "type": "model_busy"}}, status_code=409
        )

    @app.exception_handler(ValueError)
    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc):
        # Do not echo request bodies, prompts or secrets in validation errors.
        msg = "请求参数不受支持，请查看 ColabOne「对外 API」中的接口列表与限制"
        if _is_anthropic_request(request):
            return JSONResponse(
                {
                    "type": "error",
                    "error": {"type": "invalid_request_error", "message": msg},
                },
                status_code=400,
            )
        return JSONResponse(
            {"error": {"message": msg, "type": "invalid_request_error"}},
            status_code=400,
        )

    @app.exception_handler(KeyError)
    async def missing(request: Request, exc):
        if _is_anthropic_request(request):
            return JSONResponse(
                {
                    "type": "error",
                    "error": {"type": "not_found_error", "message": "结果不存在或已删除"},
                },
                status_code=404,
            )
        return JSONResponse(
            {"error": {"message": "结果不存在或已删除"}}, status_code=404
        )

    def _reject_json_constant(token: str) -> Any:
        raise ValueError(f"JSON 不允许非标准常量：{token}")

    async def read_json(request: Request) -> Any:
        try:
            raw_bytes = await request.body()
            return json.loads(
                raw_bytes.decode("utf-8"), parse_constant=_reject_json_constant
            )
        except Exception:
            raise ValueError("请求体必须为合法 JSON") from None

    @app.get("/health")
    def health():
        return {"service": "ColabOne inference", "instance": g.instance}

    def _loaded_model_cards_and_id() -> tuple[
        dict[str, Any] | None,
        dict[str, Any] | None,
        list[dict[str, Any]],
        str | None,
    ]:
        comp_mode, comp_trigger_pct, _ = g._resolve_effective_compaction_policy()
        active_profile = g.active_reasoning_profile()
        effective_default_reasoning = g._effective_default_reasoning_level(
            profile=active_profile
        )
        supported_levels = _colabone_reasoning_levels_copy(active_profile)
        codex_supported_levels = [
            item
            for item in supported_levels
            if item.get("effort") in ("none", "minimal", "low", "medium", "high", "xhigh")
        ] or _colabone_reasoning_levels_copy()
        codex_supported_efforts = [
            str(item["effort"]) for item in codex_supported_levels if item.get("effort")
        ] or list(COLABONE_SUPPORTED_REASONING_EFFORTS)
        is_reasoning_model = active_profile.get("mode") != "none_native"
        with g.runtime.lock:
            identity = g.runtime.loaded
            model = g.runtime.models.get(identity)
            if not model or getattr(model, "kind", "chat") != "chat":
                return None, None, [], None
            ctx_len = g._active_context_length(identity)
            public_id = resolve_colabone_api_model_id(model)
            owner = colabone_model_owner(model)
            display_name = str(getattr(model, "name", "") or "").strip() or public_id
            codex_compact_limit = _colabone_codex_auto_compact_limit(
                ctx_len, mode=comp_mode, trigger_pct=comp_trigger_pct
            )
            short_display_name = display_name[:80]
            primary_card: dict[str, Any] = {
                "id": public_id,
                "name": short_display_name,
                "object": "model",
                "created": 0,
                "owned_by": owner,
                "kind": "chat",
                "context_length": ctx_len,
                "context_window": ctx_len,
                "max_model_len": ctx_len,
                "effective_context_window_percent": 95,
                "reasoning": is_reasoning_model,
                "thinking": is_reasoning_model,
                "reasoning_effort": effective_default_reasoning,
                "default_reasoning_level": effective_default_reasoning,
                "supported_reasoning_levels": codex_supported_levels,
                "supported_reasoning_efforts": codex_supported_efforts,
                "reasoning_profile": active_profile,
                "supports_reasoning_summaries": True,
                "default_reasoning_summary": "auto",
                "supports_reasoning_effort_updates": True,
                "supports_reasoning_summary_parameter": True,
                "supported_parameters": list(COLABONE_SUPPORTED_PARAMETERS),
                "capabilities": {
                    "reasoning": is_reasoning_model,
                    "thinking": is_reasoning_model,
                    "tools": True,
                    "structured_outputs": True,
                },
            }
            auto_card: dict[str, Any] = {
                **primary_card,
                "id": COLABONE_AUTO_API_MODEL_ID,
                "name": COLABONE_AUTO_API_MODEL_ID,
                "alias_of": public_id,
                "root": public_id,
                "supported_reasoning_levels": [dict(x) for x in codex_supported_levels],
                "supported_reasoning_efforts": list(codex_supported_efforts),
                "reasoning_profile": json.loads(json.dumps(active_profile, ensure_ascii=False)),
                "supported_parameters": list(COLABONE_SUPPORTED_PARAMETERS),
                "capabilities": dict(primary_card["capabilities"]),
            }
            codex_models = [
                _colabone_codex_model_info(
                    slug=public_id,
                    display_name=display_name,
                    description="Active ColabOne model",
                    ctx_len=ctx_len,
                    auto_compact_token_limit=codex_compact_limit,
                    priority=0,
                    default_reasoning_level=effective_default_reasoning,
                    supported_reasoning_levels=codex_supported_levels,
                ),
                _colabone_codex_model_info(
                    slug=COLABONE_AUTO_API_MODEL_ID,
                    display_name=COLABONE_AUTO_API_MODEL_ID,
                    description="Auto-routes to active ColabOne model",
                    ctx_len=ctx_len,
                    auto_compact_token_limit=codex_compact_limit,
                    priority=1,
                    default_reasoning_level=effective_default_reasoning,
                    supported_reasoning_levels=codex_supported_levels,
                ),
            ]
            return primary_card, auto_card, codex_models, identity

    @app.get("/v1/models", dependencies=auth)
    @app.get("/models", dependencies=auth)
    @app.get("/backend-api/codex/models", dependencies=auth)
    def models():
        primary_card, auto_card, codex_models, _ = _loaded_model_cards_and_id()
        if not primary_card or not auto_card:
            return {"object": "list", "data": [], "models": []}
        return {
            "object": "list",
            "data": [primary_card, auto_card],
            "models": codex_models,
        }

    @app.get("/v1/models/{model_id:path}", dependencies=auth)
    @app.get("/models/{model_id:path}", dependencies=auth)
    @app.get("/backend-api/codex/models/{model_id:path}", dependencies=auth)
    def model_detail(model_id: str):
        primary_card, auto_card, _, loaded_id = _loaded_model_cards_and_id()
        if not primary_card or not auto_card:
            raise KeyError(model_id)
        lookup = (model_id or "").strip()
        if lookup.lower() == COLABONE_AUTO_API_MODEL_ID:
            return auto_card
        if lookup in (primary_card["id"], loaded_id):
            return primary_card
        raise KeyError(model_id)

    def _release_slot_payloads(slot: dict[str, Any]) -> None:
        with g.lock:
            cur_handlers = int(slot.get("active_handlers", 0) or 0)
            if cur_handlers > 0:
                slot["active_handlers"] = cur_handlers - 1
            if g._active_http_handlers > 0:
                g._active_http_handlers -= 1
            if int(slot.get("active_handlers", 0) or 0) <= 0:
                slot["_released"] = True
                slot["result"] = None
                slot["queue"] = None
                slot["fail_event"] = None
            g._prune_retired_keys_locked()

    async def wait(slot: dict[str, Any], request, timeout_seconds: int = 305):
        task = slot["task"]
        try:
            queue_wait_cap = max(30.0, float(getattr(g, "queue_timeout_seconds", 600.0)) + 15.0)
            if _task_state(task) == "queued":
                async with asyncio.timeout(queue_wait_cap):
                    while _task_state(task) == "queued":
                        if await request.is_disconnected():
                            raise asyncio.CancelledError()
                        await asyncio.sleep(0.05)
            async with asyncio.timeout(timeout_seconds):
                while _task_state(task) in ("running", "queued"):
                    if await request.is_disconnected():
                        raise asyncio.CancelledError()
                    await asyncio.sleep(0.05)
        except TimeoutError:
            task.request_cancel()
            g.notify_scheduler()
            raise HTTPException(
                504,
                "等待超时或调用已断开；若为生成接口，可减小输出长度上限或开启流式调用（stream=true）",
            ) from None
        except asyncio.CancelledError:
            task.request_cancel()
            g.notify_scheduler()
            raise
        state, err_text = _task_state_and_error(task)
        if state != "completed":
            err_info = slot.get("error_info")
            if isinstance(err_info, dict) and err_info.get("code"):
                raise ColabOneAPIError(err_info)
            raise HTTPException(502, err_text or "任务已取消")

    async def _handle_chat(request: Request, raw: Any):
        compact_mode_override = _parse_compaction_mode_header(
            request.headers.get("x-colabone-auto-compact")
        )
        _, slot = g.chat(
            raw,
            auto_compact=(compact_mode_override != "off"),
            compact_mode_override=compact_mode_override,
            _return_slot=True,
        )
        is_stream = bool(isinstance(raw, dict) and raw.get("stream"))
        if not is_stream:
            try:
                await wait(slot, request)
                return slot["result"]
            finally:
                _release_slot_payloads(slot)

        release_lock = threading.Lock()
        released = False

        def release_once() -> None:
            nonlocal released
            with release_lock:
                if released:
                    return
                released = True
            t = slot.get("task")
            with g.lock:
                terminal_emitted = bool(slot.get("terminal_emitted"))
            if t is not None and _task_state(t) in ("running", "queued") and not terminal_emitted:
                t.request_cancel()
                g.notify_scheduler()
            _release_slot_payloads(slot)

        async def stream():
            task = slot["task"]
            q = slot["queue"]
            last_emit = time.monotonic()
            try:
                while _task_state(task) in ("running", "queued") or (q is not None and not q.empty()):
                    try:
                        chunk = q.get_nowait()
                        last_emit = time.monotonic()
                        yield chunk
                    except queue.Empty:
                        now_mono = time.monotonic()
                        if (
                            _task_state(task) in ("running", "queued")
                            and (now_mono - last_emit) >= SSE_KEEPALIVE_INTERVAL_SECONDS
                        ):
                            last_emit = now_mono
                            yield b": keepalive\n\n"
                        else:
                            await asyncio.sleep(0.05)
                state, err_text = _task_state_and_error(task)
                if state != "completed":
                    err_info = slot.get("error_info")
                    err_payload: dict[str, Any] = {
                        "message": err_text or "API 请求已取消"
                    }
                    if isinstance(err_info, dict):
                        if err_info.get("type"):
                            err_payload["type"] = err_info["type"]
                        if err_info.get("code"):
                            err_payload["code"] = err_info["code"]
                        if err_info.get("param"):
                            err_payload["param"] = err_info["param"]
                    yield (
                        "data: "
                        + json.dumps({"error": err_payload}, ensure_ascii=False)
                        + "\n\n"
                    ).encode("utf-8")
            finally:
                release_once()

        try:
            return _ColabOneGuardedStreamingResponse(
                stream(),
                on_close=release_once,
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
        except BaseException:
            release_once()
            raise

    async def _handle_responses(request: Request, raw: Any):
        compact_mode_override = _parse_compaction_mode_header(
            request.headers.get("x-colabone-auto-compact")
        )
        _, is_stream, slot = g.respond(
            raw,
            auto_compact=(compact_mode_override != "off"),
            compact_mode_override=compact_mode_override,
            _return_slot=True,
        )
        if not is_stream:
            try:
                await wait(slot, request)
                return slot["result"]
            finally:
                _release_slot_payloads(slot)

        release_lock = threading.Lock()
        released = False

        def release_once() -> None:
            nonlocal released
            with release_lock:
                if released:
                    return
                released = True
            t = slot.get("task")
            with g.lock:
                terminal_emitted = bool(slot.get("terminal_emitted"))
            if t is not None and _task_state(t) in ("running", "queued") and not terminal_emitted:
                t.request_cancel()
                g.notify_scheduler()
            _release_slot_payloads(slot)

        async def stream():
            task = slot["task"]
            q = slot["queue"]
            last_emit = time.monotonic()
            try:
                while _task_state(task) in ("running", "queued") or (q is not None and not q.empty()):
                    try:
                        chunk = q.get_nowait()
                        last_emit = time.monotonic()
                        yield chunk
                    except queue.Empty:
                        now_mono = time.monotonic()
                        if (
                            _task_state(task) in ("running", "queued")
                            and (now_mono - last_emit) >= SSE_KEEPALIVE_INTERVAL_SECONDS
                        ):
                            last_emit = now_mono
                            yield b": keepalive\n\n"
                        else:
                            await asyncio.sleep(0.05)
                state, err_text = _task_state_and_error(task)
                if state != "completed":
                    if slot.get("fail_event"):
                        yield slot["fail_event"]
                    else:
                        err_info = slot.get("error_info") or {}
                        err_code = str(err_info.get("code") or "server_error")
                        err_msg = str(
                            err_info.get("message") or err_text or "API 请求已取消"
                        )
                        yield (
                            "event: response.failed\n"
                            "data: "
                            + json.dumps(
                                {
                                    "type": "response.failed",
                                    "response": {
                                        "status": "failed",
                                        "error": {
                                            "code": err_code,
                                            "message": err_msg,
                                        },
                                    },
                                },
                                ensure_ascii=False,
                            )
                            + "\n\n"
                        ).encode("utf-8")
            finally:
                release_once()

        try:
            return _ColabOneGuardedStreamingResponse(
                stream(),
                on_close=release_once,
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
        except BaseException:
            release_once()
            raise

    async def _handle_messages(request: Request, raw: Any):
        compact_mode_override = _parse_compaction_mode_header(
            request.headers.get("x-colabone-auto-compact")
        )
        _, is_stream, slot = g.messages(
            raw,
            auto_compact=(compact_mode_override != "off"),
            compact_mode_override=compact_mode_override,
            _return_slot=True,
        )
        if not is_stream:
            try:
                await wait(slot, request)
                return slot["result"]
            finally:
                _release_slot_payloads(slot)

        release_lock = threading.Lock()
        released = False

        def release_once() -> None:
            nonlocal released
            with release_lock:
                if released:
                    return
                released = True
            t = slot.get("task")
            with g.lock:
                terminal_emitted = bool(slot.get("terminal_emitted"))
            if t is not None and _task_state(t) in ("running", "queued") and not terminal_emitted:
                t.request_cancel()
                g.notify_scheduler()
            _release_slot_payloads(slot)

        async def stream():
            task = slot["task"]
            q = slot["queue"]
            last_emit = time.monotonic()
            try:
                while _task_state(task) in ("running", "queued") or (q is not None and not q.empty()):
                    try:
                        chunk = q.get_nowait()
                        last_emit = time.monotonic()
                        yield chunk
                    except queue.Empty:
                        now_mono = time.monotonic()
                        if (
                            _task_state(task) in ("running", "queued")
                            and (now_mono - last_emit) >= SSE_KEEPALIVE_INTERVAL_SECONDS
                        ):
                            last_emit = now_mono
                            yield b": keepalive\n\n"
                        else:
                            await asyncio.sleep(0.05)
                state, err_text = _task_state_and_error(task)
                if state != "completed":
                    if slot.get("fail_event"):
                        yield slot["fail_event"]
                    else:
                        err_info = slot.get("error_info") or {}
                        err_type = _anthropic_error_type(
                            int(err_info.get("status_code") or 502),
                            str(err_info.get("type") or "api_error"),
                        )
                        err_msg = str(
                            err_info.get("message") or err_text or "API 请求已取消"
                        )
                        yield format_anthropic_sse(
                            "error",
                            {
                                "type": "error",
                                "error": {
                                    "type": err_type,
                                    "message": err_msg,
                                },
                            },
                        )
            finally:
                release_once()

        try:
            return _ColabOneGuardedStreamingResponse(
                stream(),
                on_close=release_once,
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
        except BaseException:
            release_once()
            raise

    async def _dispatch_generation(default_dialect: str, request: Request):
        raw = await read_json(request)
        dialect = _resolve_request_dialect(default_dialect, request, raw)
        request.state.colabone_dialect = dialect
        if dialect == "responses":
            return await _handle_responses(request, raw)
        if dialect == "messages":
            return await _handle_messages(request, raw)
        return await _handle_chat(request, raw)

    @app.post("/v1/chat/completions", dependencies=auth)
    @app.post("/chat/completions", dependencies=auth)
    async def chat(request: Request):
        return await _dispatch_generation("chat", request)

    @app.post("/v1/responses/compact", dependencies=auth)
    @app.post("/responses/compact", dependencies=auth)
    @app.post("/backend-api/codex/responses/compact", dependencies=auth)
    async def compact_responses(request: Request):
        request.state.colabone_dialect = "responses"
        raw = await read_json(request)
        _, slot = g.compact(raw, _return_slot=True)
        try:
            await wait(slot, request)
            return slot["result"]
        finally:
            _release_slot_payloads(slot)

    @app.post("/v1/responses", dependencies=auth)
    @app.post("/responses", dependencies=auth)
    @app.post("/backend-api/codex/responses", dependencies=auth)
    async def responses(request: Request):
        return await _dispatch_generation("responses", request)

    @app.get("/v1/responses/{response_id}", dependencies=auth)
    @app.get("/responses/{response_id}", dependencies=auth)
    @app.get("/backend-api/codex/responses/{response_id}", dependencies=auth)
    def get_response(response_id: str):
        return g.get_response(response_id)

    @app.delete("/v1/responses/{response_id}", dependencies=auth)
    @app.delete("/responses/{response_id}", dependencies=auth)
    @app.delete("/backend-api/codex/responses/{response_id}", dependencies=auth)
    def delete_response(response_id: str):
        return g.delete_response(response_id)

    @app.post("/v1/messages/count_tokens", dependencies=auth)
    @app.post("/messages/count_tokens", dependencies=auth)
    async def count_message_tokens(request: Request):
        request.state.colabone_dialect = "messages"
        raw = await read_json(request)
        return await g.count_tokens(raw)

    @app.post("/v1/messages", dependencies=auth)
    @app.post("/messages", dependencies=auth)
    async def anthropic_messages(request: Request):
        return await _dispatch_generation("messages", request)

    @app.post("/v1", dependencies=auth)
    @app.post("/", dependencies=auth)
    async def universal_entrypoint(request: Request):
        return await _dispatch_generation("auto", request)

    return app
