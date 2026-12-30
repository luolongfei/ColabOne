"""Anthropic Messages API (`/v1/messages`, `/v1/messages/count_tokens`) translation helpers."""

from __future__ import annotations

import json
import secrets
from typing import Any

from common.public_api import _effort_to_anthropic_level
from server.openai_compat import (
    MAX_BODY_BYTES,
    _normalize_role_sequence,
    _validate_float,
    _validate_int,
    estimate_messages_tokens,
    estimate_serialized_bytes,
    estimate_tokens,
    normalize_reasoning_effort,
)

_ANTHROPIC_UNSUPPORTED_BLOCK_TYPES = frozenset({"image", "document", "audio"})
_DEFAULT_ANTHROPIC_MAX_TOKENS = 4096


def _extract_anthropic_system(raw_system: Any) -> str:
    if raw_system is None:
        return ""
    if isinstance(raw_system, str):
        return raw_system.strip()
    if isinstance(raw_system, list):
        parts: list[str] = []
        for block in raw_system:
            if isinstance(block, str):
                if block.strip():
                    parts.append(block)
            elif isinstance(block, dict):
                btype = block.get("type")
                if btype in _ANTHROPIC_UNSUPPORTED_BLOCK_TYPES:
                    raise ValueError("当前远端 GGUF 文本模型暂不支持图像或文档输入")
                if btype == "text" and isinstance(block.get("text"), str):
                    parts.append(block["text"])
                elif isinstance(block.get("text"), str):
                    parts.append(block["text"])
            else:
                raise ValueError("system 内容块格式无效")
        return "\n\n".join(p for p in parts if p).strip()
    raise ValueError("system 必须为字符串或内容块数组")


def _normalize_anthropic_tools(
    raw_tools: Any,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], bool]:
    """Convert Anthropic tool definitions into Chat tools plus a lookup map for `defer_loading` / `tool_reference`."""
    if raw_tools is None:
        return [], {}, False
    if not isinstance(raw_tools, list):
        raise ValueError("tools 必须为数组")
    chat_tools: list[dict[str, Any]] = []
    tool_defs_by_name: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    has_deferred = False
    for tool in raw_tools:
        if not isinstance(tool, dict):
            raise ValueError("工具定义必须为对象")
        name = tool.get("name")
        input_schema = tool.get("input_schema")
        # Skip Anthropic server-hosted built-in tools that do not carry a callable input_schema.
        if not isinstance(input_schema, dict):
            t_type = str(tool.get("type") or "")
            if t_type and t_type != "custom":
                continue
            if not isinstance(name, str) or not name.strip():
                continue
            input_schema = {"type": "object", "properties": {}}
        if not isinstance(name, str) or not name.strip() or len(name) > 256:
            raise ValueError("工具名称无效")
        cleaned = name.strip()
        fn: dict[str, Any] = {
            "name": cleaned,
            "parameters": input_schema,
        }
        if isinstance(tool.get("description"), str) and tool["description"]:
            fn["description"] = tool["description"]
        if bool(tool.get("defer_loading")):
            has_deferred = True
        tool_defs_by_name[cleaned] = fn
        if cleaned not in seen:
            seen.add(cleaned)
            chat_tools.append({"type": "function", "function": fn})
    return chat_tools, tool_defs_by_name, has_deferred


def _normalize_anthropic_tool_choice(
    raw_choice: Any,
    chat_tools: list[dict[str, Any]],
) -> tuple[Any, bool]:
    """Return `(chat_tool_choice, parallel_tool_calls_override)`."""
    if raw_choice is None or not chat_tools:
        return None, True
    if not isinstance(raw_choice, dict):
        raise ValueError("tool_choice 必须为对象")
    c_type = str(raw_choice.get("type") or "").strip().lower()
    disable_parallel = bool(raw_choice.get("disable_parallel_tool_use", False))
    parallel = not disable_parallel
    if c_type == "auto":
        return "auto", parallel
    if c_type == "any":
        return "required", parallel
    if c_type == "none":
        return "none", parallel
    if c_type == "tool":
        name = raw_choice.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("tool_choice.name 必须为非空字符串")
        cleaned = name.strip()
        if any(
            (t.get("function") or {}).get("name") == cleaned
            for t in chat_tools
            if isinstance(t, dict)
        ):
            return {"type": "function", "function": {"name": cleaned}}, parallel
        return "auto", parallel
    raise ValueError("tool_choice.type 不受支持")


def _flatten_anthropic_tool_result_content(
    content: Any,
    tool_defs_by_name: dict[str, dict[str, Any]],
    expanded_refs: set[str],
) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        pieces: list[str] = []
        ref_defs: list[dict[str, Any]] = []
        already_refs: list[str] = []
        for block in content:
            if isinstance(block, str):
                pieces.append(block)
                continue
            if not isinstance(block, dict):
                pieces.append(str(block))
                continue
            btype = block.get("type")
            if btype in _ANTHROPIC_UNSUPPORTED_BLOCK_TYPES:
                pieces.append("[omitted non-text tool result]")
            elif btype == "text" and isinstance(block.get("text"), str):
                pieces.append(block["text"])
            elif btype == "tool_reference":
                ref_name = str(block.get("tool_name") or "").strip()
                if ref_name and ref_name in tool_defs_by_name:
                    if ref_name not in expanded_refs:
                        expanded_refs.add(ref_name)
                        ref_defs.append(tool_defs_by_name[ref_name])
                    elif ref_name not in already_refs:
                        already_refs.append(ref_name)
            elif isinstance(block.get("text"), str):
                pieces.append(block["text"])
            else:
                pieces.append(json.dumps(block, ensure_ascii=False))
        if ref_defs:
            lines = "\n".join(json.dumps(d, ensure_ascii=False) for d in ref_defs)
            pieces.append(f"<tools>\n{lines}\n</tools>")
        if already_refs:
            pieces.append("Already available: " + ", ".join(already_refs))
        return "\n".join(p for p in pieces if p)
    if isinstance(content, (dict, int, float, bool)):
        return json.dumps(content, ensure_ascii=False)
    return str(content)


def _anthropic_reasoning_effort(raw: dict[str, Any]) -> tuple[str | None, str | None]:
    """Extract normalized `(upstream_effort, raw_effort)` from Anthropic `thinking` / `output_config`."""
    output_cfg = raw.get("output_config")
    raw_cfg_effort = output_cfg.get("effort") if isinstance(output_cfg, dict) else None
    cfg_effort = (
        raw_cfg_effort
        if isinstance(raw_cfg_effort, str)
        or (isinstance(raw_cfg_effort, int) and not isinstance(raw_cfg_effort, bool))
        else None
    )
    thinking = raw.get("thinking")
    if isinstance(thinking, dict):
        t_type = str(thinking.get("type") or "").strip().lower()
        if t_type == "disabled":
            return "none", "none"
        if t_type in ("enabled", "adaptive"):
            if cfg_effort is not None:
                return normalize_reasoning_effort(cfg_effort)
            budget = thinking.get("budget_tokens")
            if isinstance(budget, int) and not isinstance(budget, bool):
                if budget <= 0:
                    return "none", "none"
                if budget <= 2048:
                    return "low", "low"
                if budget <= 8192:
                    return "medium", "medium"
                return "high", "high"
            return "high", "high"
    if cfg_effort is not None:
        return normalize_reasoning_effort(cfg_effort)
    return None, None


def normalize_anthropic_request(
    raw: Any,
    *,
    require_max_tokens: bool = False,
) -> dict[str, Any]:
    """Validate and translate an Anthropic Messages API request into a Chat Completions spec."""
    if not isinstance(raw, dict):
        raise ValueError("请求体必须为 JSON 对象")
    model = raw.get("model")
    if not isinstance(model, str) or not model.strip() or len(model) > 160:
        raise ValueError("model 必须为非空字符串")
    model = model.strip()

    stream = raw.get("stream", False)
    if not isinstance(stream, bool):
        raise ValueError("stream 必须为布尔值")

    raw_max_tokens = raw.get("max_tokens")
    if raw_max_tokens is None:
        if require_max_tokens:
            raise ValueError("max_tokens 必须为正整数")
        max_tokens = _DEFAULT_ANTHROPIC_MAX_TOKENS
    else:
        max_tokens = _validate_int(raw_max_tokens, "max_tokens", 1, 1048576)

    raw_messages = raw.get("messages")
    if not isinstance(raw_messages, list) or not raw_messages or len(raw_messages) > 2048:
        raise ValueError("messages 必须为非空数组")

    chat_tools, tool_defs_by_name, has_deferred = _normalize_anthropic_tools(raw.get("tools"))
    tool_choice, parallel_tools = _normalize_anthropic_tool_choice(
        raw.get("tool_choice"), chat_tools
    )

    messages: list[dict[str, Any]] = []
    system_text = _extract_anthropic_system(raw.get("system"))
    if system_text:
        messages.append({"role": "system", "content": system_text})

    seen_tool_ids: set[str] = set()
    expanded_refs: set[str] = set()

    for entry in raw_messages:
        if not isinstance(entry, dict):
            raise ValueError("消息项必须为对象")
        role = entry.get("role")
        if role not in ("user", "assistant"):
            raise ValueError("Anthropic messages 仅支持 user 与 assistant 角色")
        content = entry.get("content")
        if isinstance(content, str):
            messages.append({"role": role, "content": content})
            continue
        if not isinstance(content, list):
            raise ValueError("消息 content 必须为字符串或内容块数组")

        if role == "assistant":
            text_parts: list[str] = []
            thinking_parts: list[str] = []
            tool_calls: list[dict[str, Any]] = []
            for block in content:
                if isinstance(block, str):
                    text_parts.append(block)
                    continue
                if not isinstance(block, dict):
                    raise ValueError("消息内容块必须为对象")
                btype = block.get("type")
                if btype in _ANTHROPIC_UNSUPPORTED_BLOCK_TYPES:
                    raise ValueError("当前远端 GGUF 文本模型暂不支持图像或文档输入")
                if btype == "text" and isinstance(block.get("text"), str):
                    text_parts.append(block["text"])
                elif btype == "thinking" and isinstance(block.get("thinking"), str):
                    thinking_parts.append(block["thinking"])
                elif btype == "redacted_thinking":
                    continue
                elif btype == "tool_use":
                    tid = str(block.get("id") or f"toolu_{secrets.token_hex(10)}")
                    tname = block.get("name")
                    if not isinstance(tname, str) or not tname.strip():
                        raise ValueError("tool_use 缺少有效的 name")
                    t_input = block.get("input", {})
                    args_str = (
                        t_input
                        if isinstance(t_input, str)
                        else json.dumps(t_input if t_input is not None else {}, ensure_ascii=False)
                    )
                    seen_tool_ids.add(tid)
                    tool_calls.append(
                        {
                            "id": tid,
                            "type": "function",
                            "function": {"name": tname.strip(), "arguments": args_str},
                        }
                    )
                elif isinstance(block.get("text"), str):
                    text_parts.append(block["text"])
            joined_text = "\n".join(p for p in text_parts if p)
            msg_obj: dict[str, Any] = {
                "role": "assistant",
                "content": joined_text if (joined_text or not tool_calls) else None,
            }
            if thinking_parts:
                msg_obj["reasoning_content"] = "\n".join(thinking_parts)
            if tool_calls:
                msg_obj["tool_calls"] = tool_calls
            messages.append(msg_obj)
        else:
            # User turn may contain both `tool_result` blocks and plain `text` blocks.
            # Emit `role: "tool"` entries first so they stay immediately adjacent to the prior assistant `tool_calls`.
            tool_msgs: list[dict[str, Any]] = []
            user_texts: list[str] = []
            for block in content:
                if isinstance(block, str):
                    user_texts.append(block)
                    continue
                if not isinstance(block, dict):
                    raise ValueError("消息内容块必须为对象")
                btype = block.get("type")
                if btype in _ANTHROPIC_UNSUPPORTED_BLOCK_TYPES:
                    raise ValueError("当前远端 GGUF 文本模型暂不支持图像或文档输入")
                if btype == "tool_result":
                    tid = str(block.get("tool_use_id") or "").strip()
                    result_text = _flatten_anthropic_tool_result_content(
                        block.get("content"),
                        tool_defs_by_name,
                        expanded_refs,
                    )
                    if bool(block.get("is_error")) and result_text and not result_text.startswith("[Error]"):
                        result_text = f"[Error] {result_text}"
                    if tid and tid in seen_tool_ids:
                        tool_msgs.append(
                            {
                                "role": "tool",
                                "tool_call_id": tid,
                                "content": result_text,
                            }
                        )
                    else:
                        user_texts.append(f"[Tool result]\n{result_text}")
                elif btype == "text" and isinstance(block.get("text"), str):
                    user_texts.append(block["text"])
                elif isinstance(block.get("text"), str):
                    user_texts.append(block["text"])
            if len(tool_msgs) > 1 and messages and messages[-1].get("role") == "assistant":
                prev_calls = messages[-1].get("tool_calls") or []
                order = [
                    str(c.get("id") or "")
                    for c in prev_calls
                    if isinstance(c, dict) and c.get("id")
                ]
                if order:
                    rank = {cid: pos for pos, cid in enumerate(order)}
                    tool_msgs.sort(
                        key=lambda m: rank.get(str(m.get("tool_call_id") or ""), len(order))
                    )
            messages.extend(tool_msgs)
            joined_user = "\n".join(p for p in user_texts if p)
            if joined_user or not tool_msgs:
                messages.append({"role": "user", "content": joined_user})

    normalized_messages = _normalize_role_sequence(messages)
    # Collapse consecutive plain user turns so strict alternating GGUF Jinja templates never fail.
    collapsed: list[dict[str, Any]] = []
    for msg in normalized_messages:
        if (
            msg.get("role") == "user"
            and "tool_calls" not in msg
            and collapsed
            and collapsed[-1].get("role") == "user"
            and "tool_calls" not in collapsed[-1]
        ):
            prev_c = str(collapsed[-1].get("content") or "")
            cur_c = str(msg.get("content") or "")
            collapsed[-1] = {
                **collapsed[-1],
                "content": f"{prev_c}\n\n{cur_c}".strip() if prev_c and cur_c else (prev_c or cur_c),
            }
        else:
            collapsed.append(msg)
    normalized_messages = collapsed
    if estimate_serialized_bytes(normalized_messages, MAX_BODY_BYTES) > MAX_BODY_BYTES:
        raise ValueError("消息展开后的大小超出上限")
    if not normalized_messages or all(m.get("role") == "system" for m in normalized_messages):
        normalized_messages.append({"role": "user", "content": "Continue."})

    chat_payload: dict[str, Any] = {
        "model": model,
        "messages": normalized_messages,
        "stream": stream,
        "max_tokens": max_tokens,
    }
    if stream:
        chat_payload["stream_options"] = {"include_usage": True}

    if raw.get("temperature") is not None:
        chat_payload["temperature"] = _validate_float(raw["temperature"], "temperature", 0, 2)
    if raw.get("top_p") is not None:
        chat_payload["top_p"] = _validate_float(raw["top_p"], "top_p", 0, 1, gt_lo=True)
    if raw.get("stop_sequences") is not None:
        stops = raw["stop_sequences"]
        if not isinstance(stops, list) or not all(isinstance(s, str) for s in stops):
            raise ValueError("stop_sequences 必须为字符串数组")
        if stops:
            chat_payload["stop"] = stops[:16]

    if chat_tools:
        chat_payload["tools"] = chat_tools
        if tool_choice is not None:
            chat_payload["tool_choice"] = tool_choice
        if not parallel_tools:
            chat_payload["parallel_tool_calls"] = False

    upstream_effort, raw_effort = _anthropic_reasoning_effort(raw)
    if upstream_effort is not None:
        chat_payload["reasoning_effort"] = upstream_effort
        if upstream_effort == "none":
            chat_payload["chat_template_kwargs"] = {"enable_thinking": False}

    return {
        "model": model,
        "stream": stream,
        "max_tokens": max_tokens,
        "chat_payload": chat_payload,
        "raw_request": raw,
        "raw_reasoning_effort": raw_effort,
        "has_deferred_tools": has_deferred,
    }


def prepare_native_anthropic_payload(
    spec: dict[str, Any],
    *,
    internal_model: str,
    effective_effort: str | None = None,
    policy_applied: bool = False,
    forced_override: bool = False,
    effective_ctx: int | None = None,
) -> dict[str, Any]:
    """Prepare a Strata-native `/v1/messages` payload with model aliasing and ColabOne reasoning policy."""
    raw = spec.get("raw_request")
    payload: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
    payload["model"] = internal_model
    payload["stream"] = bool(spec.get("stream", False))
    max_toks = payload.get("max_tokens")
    if not isinstance(max_toks, int) or isinstance(max_toks, bool) or max_toks <= 0:
        max_toks = int(spec.get("max_tokens") or _DEFAULT_ANTHROPIC_MAX_TOKENS)
    if isinstance(effective_ctx, int) and effective_ctx > 0:
        max_toks = min(max_toks, effective_ctx)
    payload["max_tokens"] = max_toks

    if policy_applied and effective_effort is not None:
        if effective_effort == "none":
            payload["thinking"] = {"type": "disabled"}
            if isinstance(payload.get("output_config"), dict):
                cleaned_cfg = {k: v for k, v in payload["output_config"].items() if k != "effort"}
                if cleaned_cfg:
                    payload["output_config"] = cleaned_cfg
                else:
                    payload.pop("output_config", None)
        else:
            existing_cfg = (
                dict(payload["output_config"])
                if isinstance(payload.get("output_config"), dict)
                else {}
            )
            existing_cfg["effort"] = (
                _effort_to_anthropic_level(effective_effort) or "high"
            )
            payload["output_config"] = existing_cfg
            existing_thinking = payload.get("thinking")
            if forced_override or (
                isinstance(existing_thinking, dict)
                and existing_thinking.get("type") == "disabled"
            ):
                payload["thinking"] = {"type": "adaptive"}
            elif existing_thinking is None:
                payload["thinking"] = {"type": "adaptive"}
    return payload


def _parse_tool_input_dict(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return raw_args
    if not isinstance(raw_args, str) or not raw_args.strip():
        return {}
    try:
        parsed = json.loads(raw_args)
        if isinstance(parsed, dict):
            return parsed
        return {"input": parsed}
    except Exception:
        return {"raw": raw_args}


def _map_anthropic_stop_reason(finish_reason: str | None, has_tool_calls: bool) -> str:
    if has_tool_calls or finish_reason == "tool_calls":
        return "tool_use"
    if finish_reason == "length":
        return "max_tokens"
    if finish_reason == "stop_sequence":
        return "stop_sequence"
    return "end_turn"


def normalize_anthropic_usage(
    raw_usage: dict[str, Any] | None,
    *,
    fallback_input_tokens: int = 0,
    fallback_output_tokens: int = 0,
) -> dict[str, Any]:
    raw_usage = raw_usage or {}
    in_tok = raw_usage.get("input_tokens")
    if in_tok is None:
        in_tok = raw_usage.get("prompt_tokens")
    if not isinstance(in_tok, int) or in_tok < 0:
        in_tok = max(0, int(fallback_input_tokens))

    out_tok = raw_usage.get("output_tokens")
    if out_tok is None:
        out_tok = raw_usage.get("completion_tokens")
    if not isinstance(out_tok, int) or out_tok < 0:
        out_tok = max(0, int(fallback_output_tokens))

    cache_read = raw_usage.get("cache_read_input_tokens")
    if not isinstance(cache_read, int) or cache_read < 0:
        details = raw_usage.get("prompt_tokens_details") or raw_usage.get("input_tokens_details") or {}
        cached = details.get("cached_tokens", 0) if isinstance(details, dict) else 0
        cache_read = cached if isinstance(cached, int) and cached >= 0 else 0

    return {
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": cache_read,
    }


def chat_completion_to_anthropic_message(
    chat_json: dict[str, Any],
    spec: dict[str, Any],
    *,
    fallback_input_tokens: int = 0,
) -> dict[str, Any]:
    """Convert a non-streaming Chat Completions JSON response into an Anthropic Messages response."""
    choices = chat_json.get("choices") or []
    first = choices[0] if choices else {}
    message = first.get("message") or {}
    finish_reason = first.get("finish_reason") or "stop"

    content_blocks: list[dict[str, Any]] = []
    reasoning = message.get("reasoning_content") or message.get("reasoning") or ""
    if isinstance(reasoning, str) and reasoning:
        content_blocks.append({"type": "thinking", "thinking": reasoning, "signature": ""})

    text = message.get("content")
    if isinstance(text, str) and text:
        content_blocks.append({"type": "text", "text": text})

    tool_calls = message.get("tool_calls") or []
    for tc in tool_calls:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        name = str(fn.get("name") or "")
        if not name:
            continue
        tid = str(tc.get("id") or f"toolu_{secrets.token_hex(10)}")
        content_blocks.append(
            {
                "type": "tool_use",
                "id": tid,
                "name": name,
                "input": _parse_tool_input_dict(fn.get("arguments")),
            }
        )

    if not content_blocks:
        content_blocks.append({"type": "text", "text": ""})

    est_out = estimate_tokens(
        (reasoning if isinstance(reasoning, str) else "")
        + (text if isinstance(text, str) else "")
        + "".join(
            str((tc.get("function") or {}).get("arguments", ""))
            for tc in tool_calls
            if isinstance(tc, dict)
        )
    )
    usage = normalize_anthropic_usage(
        chat_json.get("usage") if isinstance(chat_json.get("usage"), dict) else None,
        fallback_input_tokens=fallback_input_tokens,
        fallback_output_tokens=est_out,
    )
    return {
        "id": f"msg_{secrets.token_hex(12)}",
        "type": "message",
        "role": "assistant",
        "model": spec["model"],
        "content": content_blocks,
        "stop_reason": _map_anthropic_stop_reason(finish_reason, bool(tool_calls)),
        "stop_sequence": None,
        "usage": usage,
    }


def format_anthropic_sse(event_type: str, payload: dict[str, Any]) -> bytes:
    return (
        f"event: {event_type}\n"
        f"data: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n"
    ).encode("utf-8")


class ColabOneAnthropicStreamTranslator:
    """Stateful translator from Chat Completions SSE chunks into Anthropic Messages SSE events."""

    def __init__(
        self,
        spec: dict[str, Any],
        *,
        fallback_input_tokens: int = 0,
    ):
        self.spec = spec
        self.message_id = f"msg_{secrets.token_hex(12)}"
        self.fallback_input_tokens = max(0, int(fallback_input_tokens))
        self.next_block_index = 0

        self.thinking_idx: int | None = None
        self.thinking_text = ""
        self.thinking_closed = False

        self.text_idx: int | None = None
        self.text_buf = ""
        self.text_closed = False

        self.tool_blocks: dict[int, dict[str, Any]] = {}
        self._closed_tool_blocks: list[dict[str, Any]] = []
        self.open_tool_idx: int | None = None
        self.finish_reason: str | None = None
        self.raw_usage: dict[str, Any] | None = None

    def start(self) -> list[bytes]:
        return [
            format_anthropic_sse(
                "message_start",
                {
                    "type": "message_start",
                    "message": {
                        "id": self.message_id,
                        "type": "message",
                        "role": "assistant",
                        "model": self.spec["model"],
                        "content": [],
                        "stop_reason": None,
                        "stop_sequence": None,
                        "usage": {
                            "input_tokens": self.fallback_input_tokens,
                            "output_tokens": 0,
                            "cache_creation_input_tokens": 0,
                            "cache_read_input_tokens": 0,
                        },
                    },
                },
            )
        ]

    def _close_thinking(self) -> list[bytes]:
        if self.thinking_idx is None or self.thinking_closed:
            return []
        self.thinking_closed = True
        return [
            format_anthropic_sse(
                "content_block_stop",
                {"type": "content_block_stop", "index": self.thinking_idx},
            )
        ]

    def _close_text(self) -> list[bytes]:
        if self.text_idx is None or self.text_closed:
            return []
        self.text_closed = True
        return [
            format_anthropic_sse(
                "content_block_stop",
                {"type": "content_block_stop", "index": self.text_idx},
            )
        ]

    def _close_tool_entry(self, entry: dict[str, Any]) -> list[bytes]:
        if entry.get("closed"):
            return []
        entry["closed"] = True
        if entry["block_index"] is None:
            entry["block_index"] = self.next_block_index
            self.next_block_index += 1
        out: list[bytes] = []
        if not entry["started"]:
            entry["started"] = True
            out.append(
                format_anthropic_sse(
                    "content_block_start",
                    {
                        "type": "content_block_start",
                        "index": entry["block_index"],
                        "content_block": {
                            "type": "tool_use",
                            "id": entry["id"],
                            "name": entry["name"],
                            "input": {},
                        },
                    },
                )
            )
            for buf in entry["buffered_args"]:
                out.append(
                    format_anthropic_sse(
                        "content_block_delta",
                        {
                            "type": "content_block_delta",
                            "index": entry["block_index"],
                            "delta": {"type": "input_json_delta", "partial_json": buf},
                        },
                    )
                )
            entry["buffered_args"].clear()
        out.append(
            format_anthropic_sse(
                "content_block_stop",
                {"type": "content_block_stop", "index": entry["block_index"]},
            )
        )
        return out

    def _close_open_tool(self) -> list[bytes]:
        if self.open_tool_idx is None:
            return []
        entry = self.tool_blocks.get(self.open_tool_idx)
        self.open_tool_idx = None
        if not entry:
            return []
        return self._close_tool_entry(entry)

    def _close_all_tools(self) -> list[bytes]:
        out: list[bytes] = []
        out.extend(self._close_open_tool())
        for tc_idx in sorted(self.tool_blocks):
            entry = self.tool_blocks[tc_idx]
            if not entry.get("closed"):
                out.extend(self._close_tool_entry(entry))
        if self.tool_blocks:
            self._closed_tool_blocks.extend(self.tool_blocks.values())
            self.tool_blocks.clear()
        return out

    def feed_chunk(self, chunk: dict[str, Any]) -> list[bytes]:
        events: list[bytes] = []
        if isinstance(chunk.get("usage"), dict):
            self.raw_usage = chunk["usage"]
        choices = chunk.get("choices") or []
        if not choices:
            return events
        first = choices[0] or {}
        if first.get("finish_reason"):
            self.finish_reason = first["finish_reason"]
        delta = first.get("delta") or {}

        r_delta = delta.get("reasoning_content") or delta.get("reasoning")
        if isinstance(r_delta, str) and r_delta:
            events.extend(self._close_text())
            events.extend(self._close_all_tools())
            if self.thinking_idx is None or self.thinking_closed:
                self.thinking_idx = self.next_block_index
                self.next_block_index += 1
                self.thinking_closed = False
                events.append(
                    format_anthropic_sse(
                        "content_block_start",
                        {
                            "type": "content_block_start",
                            "index": self.thinking_idx,
                            "content_block": {"type": "thinking", "thinking": ""},
                        },
                    )
                )
            self.thinking_text += r_delta
            events.append(
                format_anthropic_sse(
                    "content_block_delta",
                    {
                        "type": "content_block_delta",
                        "index": self.thinking_idx,
                        "delta": {"type": "thinking_delta", "thinking": r_delta},
                    },
                )
            )

        t_delta = delta.get("content")
        if isinstance(t_delta, str) and t_delta:
            events.extend(self._close_thinking())
            events.extend(self._close_all_tools())
            if self.text_idx is None or self.text_closed:
                self.text_idx = self.next_block_index
                self.next_block_index += 1
                self.text_closed = False
                events.append(
                    format_anthropic_sse(
                        "content_block_start",
                        {
                            "type": "content_block_start",
                            "index": self.text_idx,
                            "content_block": {"type": "text", "text": ""},
                        },
                    )
                )
            self.text_buf += t_delta
            events.append(
                format_anthropic_sse(
                    "content_block_delta",
                    {
                        "type": "content_block_delta",
                        "index": self.text_idx,
                        "delta": {"type": "text_delta", "text": t_delta},
                    },
                )
            )

        for tc in delta.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            events.extend(self._close_thinking())
            events.extend(self._close_text())
            raw_idx = tc.get("index")
            tc_idx = (
                int(raw_idx)
                if isinstance(raw_idx, int) and not isinstance(raw_idx, bool)
                else 0
            )
            existing_entry = self.tool_blocks.get(tc_idx)
            if existing_entry is not None and existing_entry.get("closed"):
                continue
            entry = existing_entry
            fn = tc.get("function") or {}
            if entry is None:
                if self.open_tool_idx is None:
                    block_idx: int | None = self.next_block_index
                    self.next_block_index += 1
                    self.open_tool_idx = tc_idx
                else:
                    block_idx = None
                entry = {
                    "block_index": block_idx,
                    "id": str(tc.get("id") or f"toolu_{secrets.token_hex(10)}"),
                    "name": str(fn.get("name") or ""),
                    "arguments": "",
                    "buffered_args": [],
                    "started": False,
                    "closed": False,
                }
                self.tool_blocks[tc_idx] = entry
            else:
                if not entry["started"] and isinstance(tc.get("id"), str) and tc["id"]:
                    entry["id"] = tc["id"]
                if isinstance(fn.get("name"), str) and fn["name"]:
                    entry["name"] += fn["name"]
            arg_delta = fn.get("arguments")
            if isinstance(arg_delta, str) and arg_delta:
                entry["arguments"] += arg_delta
                if self.open_tool_idx == tc_idx:
                    if not entry["started"] and entry["name"]:
                        if entry["block_index"] is None:
                            entry["block_index"] = self.next_block_index
                            self.next_block_index += 1
                        entry["started"] = True
                        events.append(
                            format_anthropic_sse(
                                "content_block_start",
                                {
                                    "type": "content_block_start",
                                    "index": entry["block_index"],
                                    "content_block": {
                                        "type": "tool_use",
                                        "id": entry["id"],
                                        "name": entry["name"],
                                        "input": {},
                                    },
                                },
                            )
                        )
                        for buf in entry["buffered_args"]:
                            events.append(
                                format_anthropic_sse(
                                    "content_block_delta",
                                    {
                                        "type": "content_block_delta",
                                        "index": entry["block_index"],
                                        "delta": {
                                            "type": "input_json_delta",
                                            "partial_json": buf,
                                        },
                                    },
                                )
                            )
                        entry["buffered_args"].clear()
                    if entry["started"]:
                        events.append(
                            format_anthropic_sse(
                                "content_block_delta",
                                {
                                    "type": "content_block_delta",
                                    "index": entry["block_index"],
                                    "delta": {
                                        "type": "input_json_delta",
                                        "partial_json": arg_delta,
                                    },
                                },
                            )
                        )
                    else:
                        entry["buffered_args"].append(arg_delta)
                else:
                    entry["buffered_args"].append(arg_delta)
        return events

    def finish(self) -> list[bytes]:
        events: list[bytes] = []
        events.extend(self._close_thinking())
        events.extend(self._close_text())
        events.extend(self._close_all_tools())

        all_tools = self._closed_tool_blocks + list(self.tool_blocks.values())
        est_out = estimate_tokens(
            self.thinking_text
            + self.text_buf
            + "".join(e["arguments"] for e in all_tools)
        )
        usage = normalize_anthropic_usage(
            self.raw_usage,
            fallback_input_tokens=self.fallback_input_tokens,
            fallback_output_tokens=est_out,
        )
        events.append(
            format_anthropic_sse(
                "message_delta",
                {
                    "type": "message_delta",
                    "delta": {
                        "stop_reason": _map_anthropic_stop_reason(
                            self.finish_reason, bool(all_tools)
                        ),
                        "stop_sequence": None,
                    },
                    "usage": usage,
                },
            )
        )
        events.append(format_anthropic_sse("message_stop", {"type": "message_stop"}))
        return events

    def fail(self, message: str, *, error_type: str = "api_error") -> bytes:
        return format_anthropic_sse(
            "error",
            {
                "type": "error",
                "error": {
                    "type": error_type or "api_error",
                    "message": message or "推理失败",
                },
            },
        )


def estimate_anthropic_input_tokens(raw: Any) -> tuple[str, int]:
    """Validate `/v1/messages/count_tokens` payload and return `(model, estimated_input_tokens)`."""
    spec = normalize_anthropic_request(raw, require_max_tokens=False)
    chat_payload = spec["chat_payload"]
    est = estimate_messages_tokens(chat_payload["messages"], chat_payload.get("tools"))
    return spec["model"], est
