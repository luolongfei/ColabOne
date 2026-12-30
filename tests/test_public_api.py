"""Offline public inference/Cloudflare, OpenAI Responses & Codex compaction contract tests."""

import asyncio
import base64
import io
import json
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from common.public_api import ColabOnePublicConfig, public_origin, tunnel_token
from conftest import wait_task
from server.app import create_colabone_app
from server.openai_compat import (
    COLABONE_COMPACTION_PREFIX,
    MAX_BODY_BYTES,
    decode_compaction_content,
    encode_compaction_content,
    estimate_messages_tokens,
    estimate_tokens,
)
from server.public_api import ColabOneChatRequest, create_colabone_public_app
from server.runtime import ColabOneConflictError, ColabOneTask
from server.tunnel import ensure_binary

KEY = "co_" + "k" * 48
AUTH = {"Authorization": "Bearer " + KEY}
TOKEN = base64.b64encode(
    json.dumps({"a": "account", "t": "tunnel", "s": "secret"}).encode()
).decode()


@pytest.fixture
def gateway(runtime):
    g = runtime.public_api
    g.key, g.enabled, g.phase = KEY, True, "ready"
    runtime.loaded = "test-model"
    return g


def chat(**kwargs):
    return {
        "model": "test-model",
        "messages": [{"role": "user", "content": "private prompt"}],
        "max_tokens": 20,
    } | kwargs


def parse_sse_events(text: str) -> list[tuple[str | None, dict]]:
    events: list[tuple[str | None, dict]] = []
    event_name: str | None = None
    for block in text.strip().split("\n\n"):
        event_name = None
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            raw = "\n".join(data_lines)
            if raw != "[DONE]":
                events.append((event_name, json.loads(raw)))
    return events


def test_gateway_never_exposes_control_or_credentials(gateway):
    with TestClient(create_colabone_public_app(gateway)) as client:
        for path in ("/api/v1/status", "/api/v1/snapshot", "/docs", "/openapi.json"):
            assert client.get(path, headers=AUTH).status_code == 404
        for removed in ("/v1/images/generations", "/v1/jobs"):
            assert client.post(removed, json={}, headers=AUTH).status_code == 404
        assert client.get("/v1/models").status_code == 401
        assert client.post("/v1/responses", json={"model": "test-model", "input": "hi"}).status_code == 401
        assert client.post("/v1/responses/compact", json={"model": "test-model", "input": []}).status_code == 401
        assert (
            client.get(
                "/v1/models", headers={"Authorization": "Bearer internal-control-key"}
            ).status_code
            == 401
        )
        health = client.get("/health").json()
        assert set(health) == {"service", "instance"}
        data = client.get("/v1/models", headers=AUTH).json()
        assert data["data"][0]["id"] == "test-model"
        detail = client.get("/v1/models/test-model", headers=AUTH)
        assert detail.status_code == 200 and detail.json()["id"] == "test-model"
        assert client.get("/v1/models/other-model", headers=AUTH).status_code == 404
        snap = gateway.snapshot()
        assert snap["mode"] == "named" and snap["streaming"] is True
        assert KEY not in json.dumps(snap)
        gateway.stop()
        assert client.get("/v1/models", headers=AUTH).status_code == 503


def test_control_api_protects_tunnel_configuration(runtime):
    with TestClient(
        create_colabone_app(runtime, "private-control-key-at-least-32-long")
    ) as client:
        assert (
            client.post("/api/v1/public-api/start", json={"api_key": KEY}).status_code
            == 401
        )
        assert client.post("/api/v1/public-api/stop").status_code == 401


def test_invalid_inputs_rejected_without_work_or_prompt_leak(gateway):
    with TestClient(create_colabone_public_app(gateway)) as client:
        for body in (
            chat(model="missing"),
            chat(tools="not-a-list"),
            chat(
                messages=[
                    {"role": "user", "content": [{"image_url": "http://internal"}]}
                ]
            ),
        ):
            response = client.post("/v1/chat/completions", json=body, headers=AUTH)
            assert response.status_code in (400, 409)
            assert "private prompt" not in response.text
        # Vision input is also rejected in /v1/responses.
        resp = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": [
                    {
                        "role": "user",
                        "content": [{"type": "input_image", "image_url": "http://internal"}],
                    }
                ],
            },
            headers=AUTH,
        )
        assert resp.status_code == 400 and "http://internal" not in resp.text
        assert (
            client.post(
                "/v1/chat/completions",
                content=b"x" * (MAX_BODY_BYTES + 1),
                headers=AUTH,
            ).status_code
            == 413
        )
        assert not gateway.runtime.tasks


def test_chat_proxy_usage_tools_developer_role_and_no_desktop_history(gateway):
    runtime = gateway.runtime
    before = runtime.last_active = time.time() - 200
    captured = []

    def upstream(request):
        captured.append(json.loads(request.content))
        assert runtime.busy()
        assert runtime.idle_status()["phase"] == "active"
        with pytest.raises(ColabOneConflictError):
            runtime.unload()
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "read_file",
                                        "arguments": '{"path":"README.md"}',
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                        "index": 0,
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
            },
        )

    runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        client.get("/health")
        client.get("/v1/models", headers=AUTH)
        assert runtime.last_active == before
        response = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [
                    {"role": "developer", "content": "Be concise."},
                    {
                        "role": "user",
                        "content": [{"type": "text", "text": "private prompt"}],
                    },
                ],
                "max_completion_tokens": 64,
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "read_file",
                            "description": "Read a file",
                            "parameters": {"type": "object"},
                        },
                    }
                ],
                "tool_choice": "auto",
                "store": False,
                "prompt_cache_key": "sess-1",
            },
            headers=AUTH,
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["usage"]["total_tokens"] == 20
        assert payload["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "read_file"
    assert captured[0]["max_tokens"] == 64
    assert captured[0]["messages"][0] == {"role": "system", "content": "Be concise."}
    assert captured[0]["messages"][1] == {"role": "user", "content": "private prompt"}
    assert captured[0]["tools"][0]["function"]["name"] == "read_file"
    assert not list(runtime.root.glob("conversation-*.json"))
    assert runtime.last_active > before and not runtime.busy()
    snapshot = gateway.snapshot()
    assert snapshot["completed"] == snapshot["requests"] == 1
    assert "private prompt" not in json.dumps(snapshot)


def test_stream_by_default_and_midstream_failure(gateway):
    assert gateway.mode == "named"
    gateway.runtime.chat_transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200,
            text='data: {"choices":[{"delta":{"content":"Hello"}}]}\n\ndata: [DONE]\n\n',
        )
    )
    with TestClient(create_colabone_public_app(gateway)) as client:
        response = client.post(
            "/v1/chat/completions", json=chat(stream=True), headers=AUTH
        )
        assert response.status_code == 200 and "[DONE]" in response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        gateway.runtime.chat_transport = httpx.MockTransport(
            lambda _: httpx.Response(200, text='data: {"choices":[]}\n\n')
        )
        response = client.post(
            "/v1/chat/completions", json=chat(stream=True), headers=AUTH
        )
        assert '"error"' in response.text and "提前中断" in response.text


def test_responses_api_non_streaming_tools_custom_tool_and_store(gateway):
    captured = []

    def upstream(request):
        body = json.loads(request.content)
        captured.append(body)
        if len(captured) == 1:
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-r1",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "reasoning_content": "Let me patch the file.",
                                "content": "Applying patch now.",
                                "tool_calls": [
                                    {
                                        "id": "call_fn_1",
                                        "type": "function",
                                        "function": {
                                            "name": "shell",
                                            "arguments": '{"command":"ls"}',
                                        },
                                    },
                                    {
                                        "id": "call_patch_1",
                                        "type": "function",
                                        "function": {
                                            "name": "apply_patch",
                                            "arguments": json.dumps(
                                                {"input": "*** Begin Patch\n*** End Patch"}
                                            ),
                                        },
                                    },
                                ],
                            },
                            "finish_reason": "tool_calls",
                        }
                    ],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 30, "total_tokens": 80},
                },
            )
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-r2",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Done!"},
                        "finish_reason": "length",
                    }
                ],
                "usage": {"prompt_tokens": 70, "completion_tokens": 10, "total_tokens": 80},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        r1 = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "instructions": "You are Codex.",
                "input": "Fix the bug in app.py",
                "tools": [
                    {
                        "type": "function",
                        "name": "shell",
                        "description": "Run shell command",
                        "parameters": {"type": "object"},
                    },
                    {
                        "type": "custom",
                        "name": "apply_patch",
                        "description": "Apply patch",
                    },
                    {"type": "web_search"},
                ],
                "tool_choice": "auto",
                "parallel_tool_calls": True,
                "service_tier": "default",
            },
            headers=AUTH,
        )
        assert r1.status_code == 200, r1.text
        data1 = r1.json()
        assert data1["object"] == "response"
        assert data1["status"] == "completed"
        assert data1["usage"]["input_tokens"] == 50
        assert data1["usage"]["output_tokens"] == 30
        assert [item["type"] for item in data1["output"]] == [
            "reasoning",
            "message",
            "function_call",
            "custom_tool_call",
        ]
        assert data1["output"][0]["summary"][0]["text"] == "Let me patch the file."
        assert data1["output"][1]["content"][0]["text"] == "Applying patch now."
        assert data1["output"][2]["name"] == "shell"
        assert data1["output"][2]["arguments"] == '{"command":"ls"}'
        assert data1["output"][3]["name"] == "apply_patch"
        assert data1["output"][3]["input"] == "*** Begin Patch\n*** End Patch"

        # Retrieve stored response via GET /v1/responses/{id}.
        fetched = client.get(f"/v1/responses/{data1['id']}", headers=AUTH)
        assert fetched.status_code == 200 and fetched.json()["id"] == data1["id"]

        # Continue via previous_response_id with tool outputs + orphan tool output.
        r2 = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "previous_response_id": data1["id"],
                "input": [
                    {
                        "type": "function_call_output",
                        "call_id": "call_fn_1",
                        "output": "app.py\nREADME.md",
                    },
                    {
                        "type": "custom_tool_call_output",
                        "call_id": "call_patch_1",
                        "output": [{"type": "input_text", "text": "Applied cleanly"}],
                    },
                    {
                        "type": "function_call_output",
                        "call_id": "",
                        "output": "background worker note",
                    },
                ],
                "max_output_tokens": 10,
            },
            headers=AUTH,
        )
        assert r2.status_code == 200, r2.text
        data2 = r2.json()
        assert data2["status"] == "incomplete"
        assert data2["incomplete_details"] == {"reason": "max_output_tokens"}
        assert data2["output"][0]["content"][0]["text"] == "Done!"

        # Check upstream saw paired tool outputs + safe fallback for orphan output.
        second_msgs = captured[1]["messages"]
        tool_msgs = [m for m in second_msgs if m["role"] == "tool"]
        assert {m["tool_call_id"] for m in tool_msgs} == {"call_fn_1", "call_patch_1"}
        assert any("background worker note" in (m.get("content") or "") for m in second_msgs)

        # DELETE /v1/responses/{id}.
        deleted = client.delete(f"/v1/responses/{data1['id']}", headers=AUTH)
        assert deleted.status_code == 200 and deleted.json()["deleted"] is True
        assert client.get(f"/v1/responses/{data1['id']}", headers=AUTH).status_code == 404


def test_responses_api_streaming_sse_lifecycle_and_custom_tools(gateway):
    chunks = [
        {"choices": [{"delta": {"reasoning_content": "Think..."}, "finish_reason": None}]},
        {"choices": [{"delta": {"content": "Hi "}, "finish_reason": None}]},
        {"choices": [{"delta": {"content": "there"}, "finish_reason": None}]},
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_sh",
                                "type": "function",
                                "function": {"name": "shell", "arguments": '{"cmd":'},
                            }
                        ]
                    },
                    "finish_reason": None,
                }
            ]
        },
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "function": {"arguments": '"pytest"}'},
                            },
                            {
                                "index": 1,
                                "id": "call_ap",
                                "type": "function",
                                "function": {
                                    "name": "apply_patch",
                                    "arguments": '{"input":"*** Begin Patch"}',
                                },
                            },
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        },
        {
            "choices": [],
            "usage": {"prompt_tokens": 40, "completion_tokens": 25, "total_tokens": 65},
        },
    ]
    sse_body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    gateway.runtime.chat_transport = httpx.MockTransport(
        lambda _: httpx.Response(200, text=sse_body)
    )
    with TestClient(create_colabone_public_app(gateway)) as client:
        response = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": "Run tests and patch",
                "tools": [
                    {"type": "function", "name": "shell", "parameters": {"type": "object"}},
                    {"type": "custom", "name": "apply_patch"},
                ],
                "stream": True,
                "store": False,
            },
            headers=AUTH,
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = parse_sse_events(response.text)
        types = [t for t, _ in events]
        seqs = [p["sequence_number"] for _, p in events]
        assert seqs == list(range(len(events)))
        assert types[0] == "response.created"
        assert types[1] == "response.in_progress"
        assert "response.reasoning_summary_text.delta" in types
        assert "response.output_text.delta" in types
        assert "response.output_text.done" in types
        assert "response.function_call_arguments.delta" in types
        assert "response.function_call_arguments.done" in types
        assert "response.custom_tool_call_input.delta" in types
        assert "response.custom_tool_call_input.done" in types
        assert types[-1] == "response.completed"

        final_resp = events[-1][1]["response"]
        assert final_resp["usage"]["input_tokens"] == 40
        assert final_resp["usage"]["output_tokens"] == 25
        assert [i["type"] for i in final_resp["output"]] == [
            "reasoning",
            "message",
            "function_call",
            "custom_tool_call",
        ]
        assert final_resp["output"][2]["arguments"] == '{"cmd":"pytest"}'
        assert final_resp["output"][3]["input"] == "*** Begin Patch"
        # store=False -> must not persist in gateway.responses cache.
        assert not gateway.responses


def test_codex_compaction_endpoint_chunking_and_stateless_replay(gateway):
    # Configure a tight context window so a large history exercises rolling multi-chunk compaction.
    gateway.runtime.active_options = {"context_length": 4096}
    captured_requests = []

    def upstream(request):
        body = json.loads(request.content)
        captured_requests.append(body)
        if any("Compact the following" in (m.get("content") or "") for m in body["messages"]):
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": "Summary part 1: edited foo.py"}}],
                    "usage": {"prompt_tokens": 1200, "completion_tokens": 40, "total_tokens": 1240},
                },
            )
        if any("Update the running continuation summary" in (m.get("content") or "") for m in body["messages"]):
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": "Final summary: edited foo.py and tests pass."}}],
                    "usage": {"prompt_tokens": 900, "completion_tokens": 50, "total_tokens": 950},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Continuing from foo.py summary!"}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 15, "total_tokens": 135},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    long_history = [
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Refactor foo.py cleanly."}]},
        {"type": "function_call", "call_id": "c1", "name": "read_file", "arguments": '{"path":"foo.py"}'},
        {"type": "function_call_output", "call_id": "c1", "output": "x" * 7000},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "a" * 7000}]},
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Also run pytest."}]},
    ]

    with TestClient(create_colabone_public_app(gateway)) as client:
        comp = client.post(
            "/v1/responses/compact",
            json={
                "model": "test-model",
                "instructions": "You are Codex.",
                "input": long_history,
                "service_tier": "default",
            },
            headers=AUTH,
        )
        assert comp.status_code == 200, comp.text
        body = comp.json()
        assert body["object"] == "response.compaction"
        assert body["id"].startswith("resp_")
        assert body["usage"]["input_tokens"] >= 2100
        assert body["usage"]["output_tokens"] >= 90
        assert (
            body["usage"]["total_tokens"]
            == body["usage"]["input_tokens"] + body["usage"]["output_tokens"]
        )
        # Multi-user retention preserves both opening and recent user messages before the compaction item.
        assert len(body["output"]) == 3
        assert body["output"][0]["type"] == "message"
        assert body["output"][0]["role"] == "user"
        assert body["output"][0]["content"][0]["text"] == "Refactor foo.py cleanly."
        assert body["output"][1]["type"] == "message"
        assert body["output"][1]["role"] == "user"
        assert body["output"][1]["content"][0]["text"] == "Also run pytest."
        comp_item = body["output"][2]
        assert comp_item["type"] == "compaction"
        assert comp_item["encrypted_content"].startswith(COLABONE_COMPACTION_PREFIX)
        assert (
            decode_compaction_content(comp_item["encrypted_content"])
            == "Final summary: edited foo.py and tests pass."
        )
        # Multi-chunk compaction triggered >= 2 summarization passes.
        assert len(captured_requests) >= 2

        # Simulate GPU restart / new gateway instance -> stateless compaction blob still decodes cleanly!
        gateway.instance = "brand-new-instance-id"
        # Also include a compaction_summary alias and an opaque external OpenAI Fernet token.
        next_turn = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "instructions": "You are Codex.",
                "input": [
                    *body["output"],
                    {"type": "compaction_summary", "encrypted_content": "gAAAAABexternal-opaque-token"},
                    {"role": "user", "content": "What is our next step?"},
                ],
                "stream": False,
            },
            headers=AUTH,
        )
        assert next_turn.status_code == 200, next_turn.text
        assert next_turn.json()["output"][0]["content"][0]["text"] == "Continuing from foo.py summary!"
        replayed_msgs = captured_requests[-1]["messages"]
        assert replayed_msgs[0]["role"] == "system"
        assert any(
            m["role"] == "assistant"
            and "Final summary: edited foo.py and tests pass." in (m.get("content") or "")
            for m in replayed_msgs
        )
        assert replayed_msgs[-1] == {"role": "user", "content": "What is our next step?"}


def test_responses_inline_context_management_compaction(gateway):
    calls = []

    def upstream(request):
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": "Compact state: auth fixed."}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 12, "total_tokens": 112},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Ready to deploy."}}],
                "usage": {"prompt_tokens": 40, "completion_tokens": 8, "total_tokens": 48},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        resp = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": [
                    {"role": "user", "content": "Fix auth bug " + ("details " * 40)},
                    {"role": "assistant", "content": "Fixed auth in login.py"},
                    {"role": "user", "content": "Can we deploy now?"},
                ],
                "context_management": [{"type": "compaction", "compact_threshold": 20}],
                "stream": False,
            },
            headers=AUTH,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["output"][0]["type"] == "compaction"
        assert decode_compaction_content(data["output"][0]["encrypted_content"]) == "Compact state: auth fixed."
        assert data["output"][1]["type"] == "message"
        assert data["output"][1]["content"][0]["text"] == "Ready to deploy."
        assert data["usage"]["input_tokens"] == 140
        assert data["usage"]["output_tokens"] == 20


def test_compaction_codec_bounds_decompression():
    encoded = encode_compaction_content("hello summary")
    assert decode_compaction_content(encoded) == "hello summary"
    assert decode_compaction_content("gAAAAABexternal") is None
    assert decode_compaction_content(COLABONE_COMPACTION_PREFIX + "!!!invalid!!!") is None


def test_api_stop_cancels_stalled_engine_and_keeps_loaded_model(gateway):
    arrived = threading.Event()

    class Slow(httpx.AsyncByteStream):
        async def __aiter__(self):
            arrived.set()
            await asyncio.sleep(60)
            yield b"unused"

    gateway.runtime.chat_transport = httpx.MockTransport(
        lambda _: httpx.Response(200, stream=Slow())
    )
    identity = gateway.chat(ColabOneChatRequest(**chat()))
    assert arrived.wait(2)
    gateway.stop()
    assert wait_task(gateway.runtime, {"id": identity}).state == "cancelled"
    assert not gateway.runtime.busy()
    assert gateway.runtime.loaded == "test-model"


def test_token_paste_domain_validation_and_key_redaction():
    assert tunnel_token("sudo cloudflared service install " + TOKEN) == TOKEN
    value = ColabOnePublicConfig(
        mode="named", domain="api.example.com/v1/", tunnel_token=TOKEN, api_key=KEY
    )
    assert value.domain == "https://api.example.com"
    assert value.mode == "named"

    # Quick mode and missing fixed domain/token are rejected.
    with pytest.raises(ValueError):
        ColabOnePublicConfig(mode="quick", api_key=KEY)
    with pytest.raises(ValueError):
        ColabOnePublicConfig(api_key=KEY)

    for invalid in (
        "http://example.com",
        "127.0.0.1",
        "https://user@evil.com",
        "localhost",
        "api.local",
        "api.example.com:7860",
        "api.example.com/path",
        "api.example.com?token=secret",
        "demo.trycloudflare.com",
        "https://DEMO.TRYCLOUDFLARE.COM",
        "trycloudflare.com",
    ):
        with pytest.raises(ValueError):
            public_origin(invalid)
    for invalid in ("", "exampletoken", TOKEN + " " + TOKEN[:-3] + "ZZZ"):
        with pytest.raises(ValueError):
            tunnel_token(invalid)


def test_job_memory_bounded_and_no_old_job_access(gateway):
    runtime = gateway.runtime
    for i in range(102):
        task = ColabOneTask("public_chat", "test-model")
        task.state = "completed"
        runtime.tasks[task.id] = task
        gateway.register({"id": task.id}, {"kind": "chat"})
    assert len(gateway.jobs) == len(runtime.tasks) == 100
    assert gateway.snapshot()["completed"] == 102


def test_connector_ready_only_after_probe_and_exact_process_stop(
    gateway, monkeypatch, tmp_path
):
    gateway.enabled = False
    monkeypatch.setattr(gateway, "serve", lambda: None)
    monkeypatch.setattr(
        "server.tunnel.ensure_binary", lambda *args: tmp_path / "cloudflared"
    )
    process = Mock()
    process.stdout = io.StringIO("connected to edge\n")
    process.poll.return_value = None
    process.wait.side_effect = lambda **kw: setattr(process.poll, "return_value", 0)
    popen = Mock(return_value=process)
    monkeypatch.setattr("server.tunnel.subprocess.Popen", popen)
    arrived = threading.Event()

    def probe(origin):
        assert origin == "https://api.example.com"
        assert gateway.phase == "starting"
        arrived.set()
        return True

    monkeypatch.setattr(gateway.tunnel, "probe", probe)
    gateway.start(
        {
            "api_key": KEY,
            "mode": "named",
            "domain": "api.example.com",
            "tunnel_token": TOKEN,
        }
    )
    assert arrived.wait(2)
    for _ in range(100):
        if gateway.phase == "ready":
            break
        time.sleep(0.01)
    assert gateway.phase == "ready"
    assert gateway.url == "https://api.example.com"
    args = popen.call_args.args[0]
    assert "--token-file" in args
    assert TOKEN not in str(popen.call_args) and KEY not in str(popen.call_args)
    gateway.stop()
    process.terminate.assert_called_once()
    assert not (gateway.runtime.root / ".cloudflared-token").exists()
    assert (
        not gateway.tunnel.thread.is_alive() and not gateway.enabled and not gateway.url
    )


def test_named_connector_token_is_file_only_and_removed(gateway, monkeypatch, tmp_path):
    gateway.enabled = False
    monkeypatch.setattr(gateway, "serve", lambda: None)
    monkeypatch.setattr(
        "server.tunnel.ensure_binary", lambda *args: tmp_path / "cloudflared"
    )
    process = Mock(stdout=io.StringIO("token must not be logged " + TOKEN))
    process.poll.return_value = 1
    popen = Mock(return_value=process)
    monkeypatch.setattr("server.tunnel.subprocess.Popen", popen)
    gateway.start(
        {
            "api_key": KEY,
            "mode": "named",
            "domain": "api.example.com",
            "tunnel_token": TOKEN,
        }
    )
    gateway.tunnel.thread.join(2)
    assert gateway.phase == "failed"
    assert "--token-file" in popen.call_args.args[0]
    assert TOKEN not in str(popen.call_args) and TOKEN not in json.dumps(
        gateway.snapshot()
    )
    assert not (gateway.runtime.root / ".cloudflared-token").exists()


def test_binary_wrong_hash_never_executed(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "cloudflared.json").write_text(
        json.dumps({"tag": "test", "sha256": {"amd64": "a" * 64}}), encoding="utf-8"
    )
    monkeypatch.setattr("server.tunnel.platform.system", lambda: "Linux")
    monkeypatch.setattr("server.tunnel.platform.machine", lambda: "x86_64")
    session, response = Mock(), Mock()
    session.__enter__ = Mock(return_value=session)
    session.__exit__ = Mock(return_value=False)
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.iter_content.return_value = [b"not a real binary"]
    session.get.return_value = response
    monkeypatch.setattr("server.tunnel.requests.Session", lambda: session)
    with pytest.raises(RuntimeError, match="校验失败"):
        ensure_binary(tmp_path, catalog, threading.Event(), lambda _: None)
    assert not list((tmp_path / "bin").iterdir())


def test_real_loopback_stream_disconnect_cancels_inference(gateway):
    class Slow(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\n'
            await asyncio.sleep(60)
            yield b"data: [DONE]\n\n"

    gateway.runtime.chat_transport = httpx.MockTransport(
        lambda _: httpx.Response(200, stream=Slow())
    )
    try:
        gateway.serve(port=0)
        with httpx.Client(trust_env=False, timeout=3) as client:
            with client.stream(
                "POST",
                f"http://127.0.0.1:{gateway.port}/v1/responses",
                json={"model": "test-model", "input": "hello", "stream": True},
                headers=AUTH,
            ) as response:
                assert response.status_code == 200
                lines = []
                for line in response.iter_lines():
                    lines.append(line)
                    if "Hello" in line:
                        break
                assert any("Hello" in l for l in lines)
        identity = next(iter(gateway.jobs))
        assert wait_task(gateway.runtime, {"id": identity}).state == "cancelled"
    finally:
        gateway.shutdown()
    assert not gateway.server_thread.is_alive()


def test_probe_checks_identity_before_sending_key(gateway, monkeypatch):
    monkeypatch.setattr("server.tunnel.public_addresses", lambda _: None)
    calls = []
    replies = [(200, {"instance": "another-runtime"})]

    class Response:
        def __init__(self, status, data):
            self.status_code, self.data = status, data

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def iter_content(self, size):
            yield json.dumps(self.data).encode()

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, url, **kwargs):
            calls.append(kwargs)
            assert kwargs["allow_redirects"] is False and kwargs["stream"] is True
            return Response(*replies.pop(0))

    monkeypatch.setattr("server.tunnel.requests.Session", Session)
    assert not gateway.tunnel.probe("https://api.example.com")
    assert len(calls) == 1 and calls[0]["headers"] is None
    calls.clear()
    replies.extend(
        [(200, {"instance": gateway.instance}), (401, {}), (200, {"object": "list"})]
    )
    assert gateway.tunnel.probe("https://api.example.com")
    assert len(calls) == 3 and calls[2]["headers"] == AUTH


def test_public_api_records_per_request_token_speed_for_chat_responses_and_compact(
    gateway,
):
    captured_upstream = []

    def upstream(request):
        body = json.loads(request.content)
        captured_upstream.append(body)
        if body.get("stream"):
            sse = (
                'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"lo"}}]}\n\n'
                'data: {"choices":[],"usage":{"prompt_tokens":32,"completion_tokens":16,"total_tokens":48},'
                '"timings":{"prompt_n":32,"prompt_per_second":920.5,"predicted_n":16,"predicted_per_second":54.2}}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, text=sse)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-speed",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Fast reply"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 12, "total_tokens": 32},
                "timings": {
                    "prompt_n": 20,
                    "prompt_ms": 25.0,
                    "prompt_per_second": 800.0,
                    "predicted_n": 12,
                    "predicted_ms": 300.0,
                    "predicted_per_second": 40.0,
                },
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        # 1. Non-streaming chat completion with llama.cpp timings.
        r1 = client.post("/v1/chat/completions", json=chat(), headers=AUTH)
        assert r1.status_code == 200

        # 2. Streaming chat completion WITHOUT client stream_options.include_usage:
        #    gateway asks llama-server for usage/timings internally and suppresses
        #    the synthetic usage-only chunk from the wire response.
        r2 = client.post(
            "/v1/chat/completions", json=chat(stream=True), headers=AUTH
        )
        assert r2.status_code == 200
        assert captured_upstream[1].get("stream_options") == {"include_usage": True}
        assert '"usage"' not in r2.text and "[DONE]" in r2.text

        # 3. Streaming chat completion WITH include_usage=True passes usage chunk through.
        r3 = client.post(
            "/v1/chat/completions",
            json=chat(stream=True, stream_options={"include_usage": True}),
            headers=AUTH,
        )
        assert r3.status_code == 200
        assert '"usage"' in r3.text

        # 4. Streaming /v1/responses records timings & TTFT.
        r4 = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": "private prompt", "stream": True},
            headers=AUTH,
        )
        assert r4.status_code == 200

        # 5. Compaction /v1/responses/compact aggregates timings.
        r5 = client.post(
            "/v1/responses/compact",
            json={
                "model": "test-model",
                "input": [{"role": "user", "content": "private prompt"}],
            },
            headers=AUTH,
        )
        assert r5.status_code == 200

    snap = gateway.snapshot()
    assert "private prompt" not in json.dumps(snap)
    assert KEY not in json.dumps(snap)
    recent = snap["recent_requests"]
    assert len(recent) == 5
    # Newest first: #5 compact, #4 responses stream, #3 chat stream, #2 chat stream, #1 chat non-stream.
    assert [r["seq"] for r in recent] == [5, 4, 3, 2, 1]
    assert [r["kind"] for r in recent] == [
        "compact",
        "responses",
        "chat",
        "chat",
        "chat",
    ]
    assert recent[0]["tokens_per_second"] == 40.0
    assert recent[1]["tokens_per_second"] == 54.2
    assert recent[1]["ttft_ms"] is not None
    assert recent[2]["tokens_per_second"] == 54.2
    assert recent[3]["tokens_per_second"] == 54.2
    assert recent[3]["prompt_tokens"] == 32
    assert recent[3]["completion_tokens"] == 16
    assert recent[3]["prompt_tokens_per_second"] == 920.5
    assert recent[3]["estimated"] is False
    assert recent[4]["tokens_per_second"] == 40.0
    assert snap["last_tokens_per_second"] == 40.0
    assert snap["avg_tokens_per_second"] == round((40.0 + 54.2 + 54.2 + 54.2 + 40.0) / 5, 1)
    # Completion logs include tokens/s for the right-side runtime log drawer.
    assert any("54.2 tokens/s" in entry["message"] for entry in snap["logs"])
    assert any("40.0 tokens/s" in entry["message"] for entry in snap["logs"])


def test_public_api_estimates_speed_without_upstream_usage_and_bounds_history(
    gateway,
):
    gateway.runtime.chat_transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200,
            text=(
                'data: {"choices":[{"delta":{"content":"one "}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"two "}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"three"}}]}\n\n'
                "data: [DONE]\n\n"
            ),
        )
    )
    with TestClient(create_colabone_public_app(gateway)) as client:
        resp = client.post(
            "/v1/chat/completions", json=chat(stream=True), headers=AUTH
        )
        assert resp.status_code == 200
    snap = gateway.snapshot()
    rec = snap["recent_requests"][0]
    assert rec["state"] == "completed"
    assert rec["completion_tokens"] == 3
    assert rec["estimated"] is True
    assert rec["tokens_per_second"] is not None and rec["tokens_per_second"] > 0
    assert any("≈" in entry["message"] and "tokens/s" in entry["message"] for entry in snap["logs"])
    from server.public_api import _compute_token_speed

    # Sub-tick completions (e.g. coarse Windows clocks) must still compute a positive speed estimate.
    assert _compute_token_speed(3, 0.0) == 3000.0
    from server.public_api import _compute_target_input_budget

    # Large 64K/128K windows must reserve generous output headroom (>10K / >20K) for thinking models.
    assert 65536 - _compute_target_input_budget(65536) >= 12000
    assert 131072 - _compute_target_input_budget(131072) >= 20000
    # Explicit small max_tokens can still use tighter reserve.
    assert _compute_target_input_budget(131072, 1024) > _compute_target_input_budget(131072)

    # Registering >50 requests stays bounded to MAX_REQUEST_HISTORY (50).
    for _ in range(60):
        t = ColabOneTask("public_chat", "test-model")
        t.state = "completed"
        gateway.runtime.tasks[t.id] = t
        gateway.register({"id": t.id}, {"kind": "chat"})
    assert len(gateway.snapshot()["recent_requests"]) == 50


def test_public_api_readable_model_id_auto_alias_legacy_compat_and_live_rename(
    gateway, spec
):
    runtime = gateway.runtime
    hf_spec = spec.model_copy(
        update={
            "id": "hf-82b42fca20f78bbf",
            "api_id": "",  # Legacy imported model without stored api_id
            "name": "Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF",
            "files": [
                spec.files[0].model_copy(
                    update={
                        "repo": "huihui-ai/Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF",
                        "path": "Qwen3.8-Flash-Next-UD-Q4_K_XL.gguf",
                    }
                )
            ],
        }
    )
    runtime.models[hf_spec.id] = hf_spec
    runtime.loaded = hf_spec.id

    captured_upstream = []

    def upstream(request):
        body = json.loads(request.content)
        captured_upstream.append(body)
        if body.get("stream"):
            return httpx.Response(
                200,
                text=(
                    f'data: {{"id":"cmpl-1","model":"{hf_spec.id}","choices":[{{"delta":{{"content":"Hi"}}}}]}}\n\n'
                    "data: [DONE]\n\n"
                ),
            )
        return httpx.Response(
            200,
            json={
                "id": "cmpl-2",
                "object": "chat.completion",
                "model": hf_spec.id,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Hello"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            },
        )

    runtime.chat_transport = httpx.MockTransport(upstream)

    with (
        TestClient(create_colabone_public_app(gateway)) as public_client,
        TestClient(
            create_colabone_app(runtime, "private-control-key-at-least-32-long")
        ) as control_client,
    ):
        ctrl_auth = {"Authorization": "Bearer private-control-key-at-least-32-long"}

        # /v1/models exposes clean readable colabone/* ID, colabone/auto alias,
        # HF owner, reasoning metadata, and Codex-compatible `models` catalog.
        listed_resp = public_client.get("/v1/models", headers=AUTH)
        assert listed_resp.status_code == 200
        assert len(listed_resp.content) < 8192
        listed = listed_resp.json()
        assert len(listed["data"]) == 2
        assert listed["data"][0]["id"] == "colabone/qwen3.8-flash-next"
        assert listed["data"][0]["owned_by"] == "huihui-ai"
        assert listed["data"][1]["id"] == "colabone/auto"
        assert listed["data"][1]["alias_of"] == "colabone/qwen3.8-flash-next"
        assert listed["data"][1]["owned_by"] == "huihui-ai"
        expected_efforts = ["none", "low", "medium", "high", "xhigh"]
        for entry in listed["data"]:
            assert entry["default_reasoning_level"] == "high"
            assert [
                lvl["effort"] for lvl in entry["supported_reasoning_levels"]
            ] == expected_efforts
            assert entry["supports_reasoning_summaries"] is True
            assert entry["capabilities"]["reasoning"] is True
        assert [m["slug"] for m in listed["models"]] == [
            "colabone/qwen3.8-flash-next",
            "colabone/auto",
        ]
        for codex_entry in listed["models"]:
            assert codex_entry["visibility"] == "list"
            assert codex_entry["supported_in_api"] is True
            assert codex_entry["default_reasoning_level"] == "high"
            assert [
                lvl["effort"] for lvl in codex_entry["supported_reasoning_levels"]
            ] == expected_efforts
            assert codex_entry["input_modalities"] == ["text"]

        # /v1/models/{model_id:path} resolves readable ID, legacy internal ID, and colabone/auto.
        for lookup in (
            "colabone/qwen3.8-flash-next",
            hf_spec.id,
        ):
            r = public_client.get(f"/v1/models/{lookup}", headers=AUTH)
            assert r.status_code == 200
            assert r.json()["id"] == "colabone/qwen3.8-flash-next"
        r_auto_detail = public_client.get("/v1/models/colabone/auto", headers=AUTH)
        assert r_auto_detail.status_code == 200
        assert r_auto_detail.json()["id"] == "colabone/auto"
        assert r_auto_detail.json()["alias_of"] == "colabone/qwen3.8-flash-next"
        assert [
            lvl["effort"]
            for lvl in r_auto_detail.json()["supported_reasoning_levels"]
        ] == expected_efforts
        assert (
            public_client.get("/v1/models/colabone/other", headers=AUTH).status_code
            == 404
        )

        # Non-streaming chat accepts readable ID, forwards internal ID to llama-server,
        # and rewrites response model to readable public ID.
        r_chat = public_client.post(
            "/v1/chat/completions",
            json=chat(model="colabone/qwen3.8-flash-next"),
            headers=AUTH,
        )
        assert r_chat.status_code == 200
        assert r_chat.json()["model"] == "colabone/qwen3.8-flash-next"
        assert captured_upstream[-1]["model"] == hf_spec.id

        # Streaming chat with colabone/auto routes cleanly and rewrites SSE chunk model.
        r_stream = public_client.post(
            "/v1/chat/completions",
            json=chat(model="colabone/auto", stream=True),
            headers=AUTH,
        )
        assert r_stream.status_code == 200
        sse_events = parse_sse_events(r_stream.text)
        assert sse_events[0][1]["model"] == "colabone/qwen3.8-flash-next"
        assert captured_upstream[-1]["model"] == hf_spec.id

        # Responses API accepts colabone/auto and legacy hf-* ID, returning readable ID.
        r_resp = public_client.post(
            "/v1/responses",
            json={"model": "colabone/auto", "input": "ping", "stream": False},
            headers=AUTH,
        )
        assert r_resp.status_code == 200
        assert r_resp.json()["model"] == "colabone/qwen3.8-flash-next"
        assert captured_upstream[-1]["model"] == hf_spec.id

        r_legacy = public_client.post(
            "/v1/chat/completions",
            json=chat(model=hf_spec.id),
            headers=AUTH,
        )
        assert r_legacy.status_code == 200
        assert r_legacy.json()["model"] == "colabone/qwen3.8-flash-next"

        # Live rename via control API takes effect immediately without unloading VRAM.
        r_rename = control_client.post(
            f"/api/v1/models/{hf_spec.id}/api-id",
            json={"api_id": "colabone/my-qwen"},
            headers=ctrl_auth,
        )
        assert r_rename.status_code == 200
        assert r_rename.json()["api_id"] == "colabone/my-qwen"
        assert runtime.loaded == hf_spec.id
        renamed_models = public_client.get("/v1/models", headers=AUTH).json()
        assert renamed_models["data"][0]["id"] == "colabone/my-qwen"
        assert renamed_models["data"][1]["id"] == "colabone/auto"
        assert renamed_models["data"][1]["alias_of"] == "colabone/my-qwen"
        assert renamed_models["models"][0]["slug"] == "colabone/my-qwen"
        assert renamed_models["models"][1]["slug"] == "colabone/auto"
        assert (
            public_client.post(
                "/v1/chat/completions",
                json=chat(model="colabone/my-qwen"),
                headers=AUTH,
            ).status_code
            == 200
        )
        # Old readable ID no longer matches once renamed (strict), while colabone/auto still routes.
        assert (
            public_client.post(
                "/v1/chat/completions",
                json=chat(model="colabone/qwen3.8-flash-next"),
                headers=AUTH,
            ).status_code
            == 409
        )
        assert (
            public_client.post(
                "/v1/chat/completions",
                json=chat(model="colabone/auto"),
                headers=AUTH,
            ).json()["model"]
            == "colabone/my-qwen"
        )

        # Empty api_id resets back to default readable ID.
        r_reset = control_client.post(
            f"/api/v1/models/{hf_spec.id}/api-id",
            json={"api_id": ""},
            headers=ctrl_auth,
        )
        assert r_reset.status_code == 200
        assert r_reset.json()["api_id"] == "colabone/qwen3.8-flash-next"

    # Gateway logs & history record the readable model ID rather than raw hf-<hash>.
    snap = gateway.snapshot()
    assert any(
        "colabone/qwen3.8-flash-next" in entry["message"] for entry in snap["logs"]
    )
    assert any(
        rec["model"] == "colabone/my-qwen" for rec in snap["recent_requests"]
    )


def test_cjk_token_estimator_and_compaction_self_heal_on_overflow(gateway):
    # CJK text should not be underestimated by 4x like naive len//4.
    zh_sample = "测试上下文压缩与中文分词估算" * 100  # 1400 Chinese chars
    en_sample = "hello world " * 100  # 1200 ASCII chars
    assert estimate_tokens(zh_sample) >= 1500
    assert 300 <= estimate_tokens(en_sample) <= 420
    with_tools = estimate_messages_tokens(
        [{"role": "user", "content": "hi"}],
        tools=[{"type": "function", "function": {"name": "shell", "description": "d" * 800}}],
    )
    without_tools = estimate_messages_tokens([{"role": "user", "content": "hi"}])
    assert with_tools > without_tools + 200

    # /v1/responses/compact self-heals via shrink-and-retry if a chunk still triggers llama-server 400.
    gateway.runtime.active_options = {"context_length": 4096}
    attempts = []

    def upstream(request):
        body = json.loads(request.content)
        attempts.append(body)
        if len(attempts) == 1:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": 400,
                        "type": "exceed_context_size_error",
                        "message": "request (4500 tokens) exceeds the available context size (4096 tokens)",
                        "n_prompt_tokens": 4500,
                        "n_ctx": 4096,
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "已压缩中文对话摘要。"}}],
                "usage": {"prompt_tokens": 1100, "completion_tokens": 24, "total_tokens": 1124},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        resp = client.post(
            "/v1/responses/compact",
            json={
                "model": "test-model",
                "instructions": "你是中文编程助手。",
                "input": [
                    {"role": "user", "content": "请帮我重构登录模块。" + ("细节说明" * 400)},
                    {"role": "assistant", "content": "好的，先检查代码。" + ("分析过程" * 400)},
                ],
            },
            headers=AUTH,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["object"] == "response.compaction"
        comp_item = next(i for i in data["output"] if i["type"] == "compaction")
        assert decode_compaction_content(comp_item["encrypted_content"]) == "已压缩中文对话摘要。"
        # First attempt hit 400 -> gateway shrunk the chunk and succeeded on retry.
        assert len(attempts) >= 2
        assert len(attempts[1]["messages"][1]["content"]) < len(attempts[0]["messages"][1]["content"])


def test_gateway_auto_compaction_three_stages_and_prefix_cache(gateway):
    gateway.runtime.active_options = {"context_length": 4096}
    captured = []

    def upstream(request):
        body = json.loads(request.content)
        captured.append(body)
        is_compact_call = any(
            "Compact the following conversation history" in (m.get("content") or "")
            or "Update the running continuation summary" in (m.get("content") or "")
            for m in body.get("messages") or []
        )
        if is_compact_call:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "Summary: investigated auth.py and found token expiry issue.",
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 900, "completion_tokens": 30, "total_tokens": 930},
                },
            )
        if body.get("stream"):
            sse = (
                'data: {"choices":[{"delta":{"content":"Auto-compacted reply!"}}]}\n\n'
                'data: {"choices":[],"usage":{"prompt_tokens":640,"completion_tokens":12,"total_tokens":652}}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, text=sse)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-compacted",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Pruned reply!"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 520, "completion_tokens": 10, "total_tokens": 530},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        # 1. Stage 1 (prune): huge older tool output + JSON tool args pruned with 0 extra GPU calls.
        stage1_msgs = [
            {"role": "system", "content": "Be concise."},
            {"role": "user", "content": "Inspect big log."},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_old",
                        "type": "function",
                        "function": {
                            "name": "write_file",
                            "arguments": json.dumps({"path": "a.py", "content": "z" * 6000}),
                        },
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call_old", "content": "log line\n" * 1800},
            {"role": "assistant", "content": "Checked the log."},
            {"role": "user", "content": "Now summarize the bug."},
        ]
        r1 = client.post(
            "/v1/chat/completions",
            json={"model": "test-model", "messages": stage1_msgs, "stream": False},
            headers=AUTH,
        )
        assert r1.status_code == 200, r1.text
        assert r1.json()["choices"][0]["message"]["content"] == "Pruned reply!"
        # Stage 1 solved it without needing any extra summarization call.
        assert len(captured) == 1
        pruned_sent = captured[0]["messages"]
        # Tool call arguments remain valid JSON and tool_call/tool pairing stays intact.
        pruned_tc_args = pruned_sent[2]["tool_calls"][0]["function"]["arguments"]
        assert isinstance(json.loads(pruned_tc_args), dict)
        assert pruned_sent[3]["role"] == "tool" and pruned_sent[3]["tool_call_id"] == "call_old"
        assert "pruned" in pruned_sent[3]["content"]
        rec1 = gateway.snapshot()["recent_requests"][0]
        assert rec1["compacted"] is True
        assert rec1["compaction_stage"] == "prune"
        assert rec1["original_prompt_tokens"] > rec1["prompt_tokens"]

        # 2. Stage 2 (summary + incremental prefix cache) on streaming /v1/responses:
        #    Wire usage.input_tokens reports real pre-compaction tokens (triggers Codex auto-compact),
        #    while desktop telemetry records actual GPU prompt_tokens + original_prompt_tokens.
        captured.clear()
        shared_prefix = [
            {"role": "user", "content": "Turn 1: " + ("alpha " * 900)},
            {"role": "assistant", "content": "Reply 1: " + ("beta " * 900)},
            {"role": "user", "content": "Turn 2: " + ("gamma " * 900)},
            {"role": "assistant", "content": "Reply 2: " + ("delta " * 900)},
        ]
        r2 = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "instructions": "You are Codex.",
                "input": [*shared_prefix, {"role": "user", "content": "What is the root cause?"}],
                "stream": True,
            },
            headers=AUTH,
        )
        assert r2.status_code == 200, r2.text
        events2 = parse_sse_events(r2.text)
        assert events2[-1][0] == "response.completed"
        wire_usage2 = events2[-1][1]["response"]["usage"]
        # Wire usage reports real pre-compaction context size so Codex hits auto_compact_limit.
        assert wire_usage2["input_tokens"] > 4096
        assert wire_usage2["total_tokens"] == wire_usage2["input_tokens"] + wire_usage2["output_tokens"]
        # Desktop telemetry reports actual compacted GPU tokens + original pre-compaction tokens.
        rec2 = gateway.snapshot()["recent_requests"][0]
        assert rec2["compacted"] is True
        assert rec2["compaction_stage"] == "summary"
        assert rec2["prompt_tokens"] == 640
        assert rec2["original_prompt_tokens"] > 4096
        summary_calls_turn1 = sum(
            1
            for req in captured
            if any("Compact the following" in (m.get("content") or "") or "Update the running" in (m.get("content") or "") for m in req["messages"])
        )
        assert summary_calls_turn1 >= 1

        # Turn 2 resends the exact same oversized prefix + a new trailing user message ->
        # exact prefix cache hit means ZERO new summarization GPU calls!
        captured.clear()
        r3 = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "instructions": "You are Codex.",
                "input": [*shared_prefix, {"role": "user", "content": "Apply the fix now."}],
                "stream": True,
            },
            headers=AUTH,
        )
        assert r3.status_code == 200, r3.text
        assert len(captured) == 1  # Directly hit prefix summary cache -> single inference call!
        assert any(
            "Compacted earlier conversation summary" in (m.get("content") or "")
            for m in captured[0]["messages"]
        )

        # 3. Stage 3 (extreme single-turn clamp): single 10K-token message fits cleanly into 4K window.
        captured.clear()
        r4 = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "giant paste " * 3000}],
                "stream": False,
            },
            headers=AUTH,
        )
        assert r4.status_code == 200, r4.text
        assert estimate_messages_tokens(captured[0]["messages"]) < 4096
        assert gateway.snapshot()["recent_requests"][0]["compaction_stage"] == "truncate"

    # Stopping public gateway clears in-memory compaction cache.
    assert len(gateway.compaction_cache) > 0
    gateway.stop()
    assert len(gateway.compaction_cache) == 0


def test_gateway_reactive_retry_and_openai_context_length_exceeded_errors(gateway):
    gateway.runtime.active_options = {"context_length": 8192}
    calls = []

    def upstream(request):
        body = json.loads(request.content)
        calls.append(body)
        # First call simulates llama-server returning exceed_context_size_error even though
        # local token estimate was below 8192 (e.g., dense special tokens / Jinja overhead).
        if len(calls) == 1:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": 400,
                        "type": "exceed_context_size_error",
                        "message": "request (9500 tokens) exceeds the available context size (8192 tokens), try increasing it",
                        "n_prompt_tokens": 9500,
                        "n_ctx": 8192,
                    }
                },
            )
        if body.get("stream"):
            sse = (
                'data: {"choices":[{"delta":{"content":"Recovered!"}}]}\n\n'
                'data: {"choices":[],"usage":{"prompt_tokens":1200,"completion_tokens":5,"total_tokens":1205}}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, text=sse)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Recovered!"}}],
                "usage": {"prompt_tokens": 1200, "completion_tokens": 5, "total_tokens": 1205},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        # /v1/models exposes active context_length.
        models_resp = client.get("/v1/models", headers=AUTH).json()
        assert models_resp["data"][0]["context_length"] == 8192

        # Reactive retry intercepts llama-server 400 exceed_context_size_error, compacts, and succeeds!
        r_ok = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": [
                    {"role": "user", "content": "Step 1 " + ("x" * 2000)},
                    {"role": "assistant", "content": "Done 1 " + ("y" * 2000)},
                    {"role": "user", "content": "Step 2"},
                ],
                "stream": True,
            },
            headers=AUTH,
        )
        assert r_ok.status_code == 200, r_ok.text
        evs = parse_sse_events(r_ok.text)
        assert evs[-1][0] == "response.completed"
        assert evs[-1][1]["response"]["usage"]["input_tokens"] == 9500
        assert gateway.snapshot()["recent_requests"][0]["compacted"] is True

        # With X-ColabOne-Auto-Compact: off, return exact OpenAI context_length_exceeded errors
        # (HTTP 400 for non-stream, SSE response.failed code=context_length_exceeded for stream).
        def always_overflow(_request):
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": 400,
                        "type": "exceed_context_size_error",
                        "message": "request (210528 tokens) exceeds the available context size (8192 tokens)",
                        "n_prompt_tokens": 210528,
                        "n_ctx": 8192,
                    }
                },
            )

        gateway.runtime.chat_transport = httpx.MockTransport(always_overflow)
        opt_out_headers = {**AUTH, "X-ColabOne-Auto-Compact": "off"}

        # Non-streaming /v1/responses -> HTTP 400 (NOT 502) with code=context_length_exceeded.
        r_nonstream = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": "secret oversized prompt", "stream": False},
            headers=opt_out_headers,
        )
        assert r_nonstream.status_code == 400
        err_json = r_nonstream.json()["error"]
        assert err_json["code"] == "context_length_exceeded"
        assert err_json["type"] == "invalid_request_error"
        assert err_json["param"] == "input"
        assert "210528" in err_json["message"] and "8192" in err_json["message"]
        assert "secret oversized prompt" not in r_nonstream.text

        # Non-streaming /v1/chat/completions -> HTTP 400 with param="messages".
        r_chat400 = client.post(
            "/v1/chat/completions",
            json=chat(stream=False),
            headers=opt_out_headers,
        )
        assert r_chat400.status_code == 400
        assert r_chat400.json()["error"]["code"] == "context_length_exceeded"
        assert r_chat400.json()["error"]["param"] == "messages"

        # Streaming /v1/responses -> spec-compliant response.failed with response.error.code=context_length_exceeded.
        r_stream_fail = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": "secret oversized prompt", "stream": True},
            headers=opt_out_headers,
        )
        assert r_stream_fail.status_code == 200
        fail_events = parse_sse_events(r_stream_fail.text)
        assert fail_events[-1][0] == "response.failed"
        failed_err = fail_events[-1][1]["response"]["error"]
        assert failed_err["code"] == "context_length_exceeded"
        assert "210528" in failed_err["message"]
        assert "secret oversized prompt" not in r_stream_fail.text


def test_reactive_retry_calibrates_single_turn_underestimation_and_prunes_tool_args(
    gateway,
):
    from server.openai_compat import (
        _prune_tool_call_arguments,
        estimate_messages_tokens,
        estimate_tokens,
        truncate_messages_to_budget,
    )
    from server.public_api import _format_request_finish_log

    # 1) _prune_tool_call_arguments must keep valid JSON and stay strictly within tiny budgets.
    tricky_json = json.dumps(
        {"patch": ('line with "quotes" and \\backslash\n' * 120)},
        ensure_ascii=False,
    )
    pruned_tight = _prune_tool_call_arguments(tricky_json, 32)
    assert isinstance(json.loads(pruned_tight), dict)
    assert estimate_tokens(pruned_tight) <= 32

    # 2) Stage 3c must shrink oversized parallel tool_call arguments as well as message content.
    parallel_calls = [
        {
            "id": f"call_{i}",
            "type": "function",
            "function": {
                "name": "apply_patch",
                "arguments": json.dumps({"input": ("x" * 2000)}, ensure_ascii=False),
            },
        }
        for i in range(6)
    ]
    atomic_msgs = [
        {"role": "user", "content": "Apply patches"},
        {"role": "assistant", "content": None, "tool_calls": parallel_calls},
        *[
            {"role": "tool", "tool_call_id": f"call_{i}", "content": "ok " + ("y" * 2000)}
            for i in range(6)
        ],
    ]
    clamped, changed = truncate_messages_to_budget(atomic_msgs, None, 900)
    assert changed is True
    assert estimate_messages_tokens(clamped, None) <= 900
    for tc in clamped[1]["tool_calls"]:
        assert isinstance(json.loads(tc["function"]["arguments"]), dict)

    # 3) _format_request_finish_log must never print nonsensical inverted compaction counts.
    log_inverted = _format_request_finish_log(
        {
            "seq": 9,
            "state": "completed",
            "duration_ms": 500,
            "compacted": True,
            "original_prompt_tokens": 5000,
            "prompt_tokens": 5200,
            "completion_tokens": 10,
        }
    )
    assert "自动压缩" not in log_inverted

    # 4) Reactive retry on a single-turn message where estimator underestimates (est ~3500 < 8192*0.72)
    #    must still calibrate downward from llama-server's n_prompt_tokens=9200 and succeed.
    gateway.runtime.active_options = {"context_length": 8192}
    sent_lengths: list[int] = []

    def upstream(request):
        body = json.loads(request.content)
        total_chars = sum(len(str(m.get("content") or "")) for m in body["messages"])
        sent_lengths.append(total_chars)
        if len(sent_lengths) == 1:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": 400,
                        "type": "exceed_context_size_error",
                        "message": "request (9200 tokens) exceeds the available context size (8192 tokens)",
                        "n_prompt_tokens": 9200,
                        "n_ctx": 8192,
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Calibrated OK"}}],
                "usage": {"prompt_tokens": 3100, "completion_tokens": 6, "total_tokens": 3106},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        # ~12,000 ASCII chars -> estimated ~3,500 tokens (< 8192 * 0.72 = 5898), single turn.
        resp = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": "Single huge turn: " + ("abcdefghij" * 1200),
                "stream": False,
            },
            headers=AUTH,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["output"][0]["content"][0]["text"] == "Calibrated OK"
        assert data["usage"]["input_tokens"] == 9200
        assert len(sent_lengths) == 2
        assert sent_lengths[1] < sent_lengths[0] * 0.75


def test_compaction_log_ordering_deferred_until_register_and_skips_tiny_older_prefix(
    gateway,
):
    from server.runtime import ColabOneTask

    # 1) If _record_compaction_metric fires before register() (fast worker thread race),
    #    the warning log must be deferred and emitted AFTER the start log with the real #seq.
    metric, acc = gateway._init_slot_metric("responses", "test-model", False)
    slot = {
        "kind": "responses",
        "stream": False,
        "public_model": "test-model",
        "metric": metric,
        "acc": acc,
    }
    gateway._record_compaction_metric(
        slot,
        original_tokens=80000,
        compacted_tokens=12000,
        stage="prune",
        ctx_tokens=65536,
    )
    assert not any("上下文超限" in entry["message"] for entry in gateway.logs)
    task = ColabOneTask("public_responses", "test-model")
    gateway.runtime.tasks[task.id] = task
    gateway.register({"id": task.id}, slot)
    msgs = [entry["message"] for entry in gateway.logs]
    start_idx = next(i for i, m in enumerate(msgs) if m.startswith("API 请求 #1 ·"))
    comp_idx = next(
        i for i, m in enumerate(msgs) if m.startswith("API 请求 #1 上下文超限")
    )
    assert start_idx < comp_idx
    task.state = "completed"

    # 2) Tiny older prefix (<= 320 tokens) + huge newest message must skip Stage 2 LLM summary
    #    and go straight to Stage 3 truncation (exactly 1 upstream call, no summary round-trip).
    gateway.runtime.active_options = {"context_length": 4096}
    seen_calls: list[dict] = []

    def upstream(request):
        body = json.loads(request.content)
        seen_calls.append(body)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Direct truncate OK"}}],
                "usage": {"prompt_tokens": 2200, "completion_tokens": 5, "total_tokens": 2205},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        resp = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": [
                    {"role": "user", "content": "hi"},
                    {"role": "assistant", "content": "hello"},
                    {"role": "user", "content": "Big paste: " + ("z" * 20000)},
                ],
                "stream": False,
            },
            headers=AUTH,
        )
        assert resp.status_code == 200, resp.text
        # Must NOT have issued a separate summarization call for "hi" / "hello".
        assert len(seen_calls) == 1
        assert gateway.snapshot()["recent_requests"][0]["compaction_stage"] == "truncate"


def test_clip_text_to_token_budget_strictly_bounds_cjk_emoji_and_ascii():
    from server.openai_compat import clip_text_to_token_budget, estimate_tokens

    samples = [
        "中文上下文压缩测试" * 4,
        "中文上下文压缩测试" * 200,
        "🚀🔥✨🎉" * 100,
        "code_line_value = 12345;\n" * 400,
        "短中文" * 8,
    ]
    markers = [
        "\n[... omitted {omitted} chars ...]\n",
        "\n[... truncated {omitted} chars to fit context window ...]\n",
    ]
    for sample in samples:
        orig_toks = estimate_tokens(sample)
        for budget in (16, 24, 32, 48, 128, 512):
            for marker in markers:
                clipped = clip_text_to_token_budget(
                    sample, budget, marker_template=marker
                )
                clipped_toks = estimate_tokens(clipped)
                assert clipped_toks <= budget, (
                    f"budget={budget} got={clipped_toks} sample={sample[:20]!r}"
                )
                if orig_toks > budget:
                    assert clipped_toks < orig_toks
                    assert clipped != sample
                else:
                    assert clipped == sample.strip()


def test_gateway_auto_adapts_reasoning_tiers_large_max_tokens_and_model_metadata(gateway):
    from server.public_api import _compute_target_input_budget

    # High/xhigh/ultra reasoning tiers reserve extra output headroom on 64K and 128K windows.
    assert 65536 - _compute_target_input_budget(65536, reasoning_effort="xhigh") >= 18000
    assert 131072 - _compute_target_input_budget(131072, reasoning_effort="xhigh") >= 30000
    assert _compute_target_input_budget(131072, reasoning_effort="xhigh") < _compute_target_input_budget(131072)
    # Learned KV-exhaustion extra_reserve must still tighten budget even when explicit max_tokens is set.
    assert _compute_target_input_budget(131072, 8192, extra_reserve=16384) < _compute_target_input_budget(131072, 8192)

    gateway.runtime.active_options = {"context_length": 8192}
    seen_bodies: list[dict] = []

    def upstream(request):
        body = json.loads(request.content)
        seen_bodies.append(body)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 5, "total_tokens": 125},
            },
        )

    gateway.update_reasoning_policy({"default_effort": "auto", "override_client": False})
    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        models_payload = client.get("/v1/models", headers=AUTH).json()
        models = models_payload["data"]
        assert len(models) == 2
        assert models[0]["context_length"] == 8192
        assert models[0]["context_window"] == 8192
        assert models[0]["max_model_len"] == 8192
        assert models[1]["id"] == "colabone/auto"
        assert models[1]["alias_of"] == "test-model"
        assert models[1]["context_window"] == 8192
        assert models_payload["models"][1]["slug"] == "colabone/auto"
        assert models_payload["models"][1]["context_window"] == 8192

        # Client configured for a 256K model with xhigh reasoning & huge max_output_tokens must adapt cleanly.
        resp = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": "hello",
                "reasoning": {"effort": "xhigh", "summary": "auto"},
                "max_output_tokens": 262144,
                "stream": False,
            },
            headers=AUTH,
        )
        assert resp.status_code == 200, resp.text
        assert seen_bodies[0]["reasoning_effort"] == "high"
        assert seen_bodies[0]["max_tokens"] == 8192 - 256

        # Same for /v1/chat/completions with ultra effort and 400K max_completion_tokens.
        chat_resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "hi"}],
                "reasoning_effort": "ultra",
                "max_completion_tokens": 400000,
                "stream": False,
            },
            headers=AUTH,
        )
        assert chat_resp.status_code == 200, chat_resp.text
        assert seen_bodies[1]["reasoning_effort"] == "high"
        assert seen_bodies[1]["max_tokens"] == 8192 - 256

        # colabone/auto routes all reasoning effort tiers identically (including xhigh and none).
        auto_xhigh = client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "input": "hello auto",
                "reasoning": {"effort": "xhigh", "summary": "auto"},
                "stream": False,
            },
            headers=AUTH,
        )
        assert auto_xhigh.status_code == 200, auto_xhigh.text
        assert seen_bodies[2]["reasoning_effort"] == "high"
        assert "chat_template_kwargs" not in seen_bodies[2]

        auto_none_resp = client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "input": "no thinking",
                "reasoning": {"effort": "none"},
                "stream": False,
            },
            headers=AUTH,
        )
        assert auto_none_resp.status_code == 200, auto_none_resp.text
        assert seen_bodies[3]["reasoning_effort"] == "none"
        assert seen_bodies[3]["chat_template_kwargs"] == {"enable_thinking": False}

        auto_none_chat = client.post(
            "/v1/chat/completions",
            json={
                "model": "colabone/auto",
                "messages": [{"role": "user", "content": "fast answer"}],
                "reasoning_effort": "none",
                "stream": False,
            },
            headers=AUTH,
        )
        assert auto_none_chat.status_code == 200, auto_none_chat.text
        assert seen_bodies[4]["reasoning_effort"] == "none"
        assert seen_bodies[4]["chat_template_kwargs"] == {"enable_thinking": False}


def test_gateway_self_calibrates_tokenizer_underestimation_and_proactively_compacts(gateway):
    import asyncio
    from server.openai_compat import estimate_messages_tokens

    gateway.runtime.active_options = {"context_length": 8192}
    seen_prompt_ests: list[int] = []

    def upstream(request):
        body = json.loads(request.content)
        est = estimate_messages_tokens(body.get("messages") or [], body.get("tools"))
        seen_prompt_ests.append(est)
        # Simulate a dense-code/JSON tokenizer producing 1.8x more tokens than the heuristic.
        real_prompt = int(est * 1.8)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Calibrated OK"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": real_prompt, "completion_tokens": 20, "total_tokens": real_prompt + 20},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        # Turn 1: moderate prompt (~1000 est -> 1800 real) teaches the gateway scale ~= 1.8x.
        r1 = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": [{"role": "user", "content": "code_token_density_sample " * 140}],
                "stream": False,
            },
            headers=AUTH,
        )
        assert r1.status_code == 200, r1.text

        # Turn 2: raw estimate is ~4200 (< 6227 uncalibrated budget), but calibrated real size is ~7560 (> 6227).
        # Gateway must proactively compact BEFORE hitting llama-server.
        long_items = []
        for idx in range(6):
            long_items.append({"role": "user", "content": f"Step {idx}: inspect log"})
            long_items.append(
                {
                    "type": "function_call",
                    "call_id": f"call_{idx}",
                    "name": "read_file",
                    "arguments": json.dumps({"path": f"file_{idx}.py"}),
                }
            )
            long_items.append(
                {
                    "type": "function_call_output",
                    "call_id": f"call_{idx}",
                    "output": f"dense_output_{idx}:" + ("a=1;b=2;" * 280),
                }
            )
            long_items.append({"role": "assistant", "content": f"Reviewed step {idx}."})
        long_items.append({"role": "user", "content": "Summarize and continue."})

        r2 = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": long_items, "stream": False},
            headers=AUTH,
        )
        assert r2.status_code == 200, r2.text
        latest = gateway.snapshot()["recent_requests"][0]
        assert latest["compacted"] is True
        # Compacted raw estimate must have been scaled down by ~1.8x so real tokens fit safely inside 8192.
        assert seen_prompt_ests[-1] * 1.8 <= 6400

    # Also verify cold-start /tokenize probe helper works and fails open on errors.
    async def check_probe():
        ok_transport = httpx.MockTransport(
            lambda req: httpx.Response(200, json={"tokens": list(range(1500))})
            if req.url.path == "/tokenize"
            else httpx.Response(404)
        )
        async with httpx.AsyncClient(transport=ok_transport) as http:
            probed = await gateway._probe_exact_prompt_tokens(
                http, [{"role": "user", "content": "hello world"}], None
            )
            assert probed == 1500 + 20

        # Multi-MB text must be bounded to a <= 400K-char sample and proportionally scaled.
        seen_probe_lens: list[int] = []

        def bounded_handler(req):
            if req.url.path == "/tokenize":
                body = json.loads(req.content)
                seen_probe_lens.append(len(body["content"]))
                return httpx.Response(200, json={"tokens": list(range(100_000))})
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(bounded_handler)) as http:
            huge_text = "x" * 1_000_000
            probed_huge = await gateway._probe_exact_prompt_tokens(
                http, [{"role": "user", "content": huge_text}], None
            )
            assert seen_probe_lens and seen_probe_lens[0] <= 400_001
            assert probed_huge is not None and 240_000 <= probed_huge <= 260_000

        err_transport = httpx.MockTransport(lambda req: httpx.Response(500))
        async with httpx.AsyncClient(transport=err_transport) as http:
            assert (
                await gateway._probe_exact_prompt_tokens(
                    http, [{"role": "user", "content": "hello world"}], None
                )
                is None
            )

    asyncio.run(check_probe())


def test_gateway_recovers_from_kv_cache_exhaustion_length_stop(gateway):
    gateway.runtime.active_options = {"context_length": 4096}
    calls: list[dict] = []

    def upstream(request):
        body = json.loads(request.content)
        calls.append(body)
        # First non-stream call simulates hitting exact KV-cache limit (3100 + 996 = 4096 -> finish_reason="length").
        if len(calls) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"role": "assistant", "content": "Partial answer cut off..."},
                            "finish_reason": "length",
                        }
                    ],
                    "usage": {"prompt_tokens": 3100, "completion_tokens": 996, "total_tokens": 4096},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Complete answer after auto-compaction."},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 1200, "completion_tokens": 40, "total_tokens": 1240},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        items = []
        for idx in range(5):
            items.append({"role": "user", "content": f"Turn {idx} question"})
            items.append(
                {
                    "type": "function_call",
                    "call_id": f"c_{idx}",
                    "name": "exec",
                    "arguments": "{}",
                }
            )
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": f"c_{idx}",
                    "output": f"log_{idx} " + ("output_line " * 140),
                }
            )
            items.append({"role": "assistant", "content": f"Done {idx}"})
        items.append({"role": "user", "content": "Final task"})

        resp = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": items, "stream": False},
            headers=AUTH,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["status"] == "completed"
        assert data["incomplete_details"] is None
        assert "Complete answer" in data["output"][0]["content"][0]["text"]
        # Gateway must have retried once with tighter compaction AND boosted output reserve for subsequent turns.
        assert len(calls) >= 2
        cal_key = gateway._calibration_key("test-model", 4096)
        assert gateway._get_output_reserve_boost(cal_key) > 0

        # Meanwhile, an explicit small max_output_tokens hitting finish_reason='length' must still report incomplete
        # and must NOT falsely boost KV-exhaustion reserve.
        prev_boost = gateway._get_output_reserve_boost(cal_key)

        def explicit_cap_upstream(request):
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"role": "assistant", "content": "Short"},
                            "finish_reason": "length",
                        }
                    ],
                    "usage": {"prompt_tokens": 80, "completion_tokens": 16, "total_tokens": 96},
                },
            )

        gateway.runtime.chat_transport = httpx.MockTransport(explicit_cap_upstream)
        capped = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": "Write a poem",
                "max_output_tokens": 16,
                "stream": False,
            },
            headers=AUTH,
        )
        assert capped.status_code == 200
        capped_data = capped.json()
        assert capped_data["status"] == "incomplete"
        assert capped_data["incomplete_details"] == {"reason": "max_output_tokens"}
        assert gateway._get_output_reserve_boost(cal_key) == prev_boost


def test_compaction_hysteresis_immutable_system_non_thinking_and_downward_calibration(
    gateway,
):
    from server.openai_compat import estimate_messages_tokens

    gateway.runtime.active_options = {"context_length": 16384}
    summary_calls: list[dict] = []
    main_calls: list[dict] = []

    def upstream(request):
        body = json.loads(request.content)
        is_compact = any(
            "Compact the following conversation history" in (m.get("content") or "")
            or "Update the running continuation summary" in (m.get("content") or "")
            for m in body.get("messages") or []
        )
        if is_compact:
            summary_calls.append(body)
            is_update = any(
                "[RUNNING_SUMMARY]" in (m.get("content") or "")
                for m in body.get("messages") or []
            )
            content = (
                "Updated concise handoff summary after rolling delta."
                if is_update
                else "Initial concise handoff summary of older history."
            )
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": content}}],
                    "usage": {"prompt_tokens": 1200, "completion_tokens": 45, "total_tokens": 1245},
                },
            )
        main_calls.append(body)
        est = estimate_messages_tokens(body.get("messages") or [], body.get("tools"))
        # Simulate Qwen3 151K BPE where real tokens are ~0.84x the conservative heuristic.
        real_in = int(est * 0.84)
        sse = (
            'data: {"choices":[{"delta":{"content":"OK"}}]}\n\n'
            f'data: {{"choices":[],"usage":{{"prompt_tokens":{real_in},"completion_tokens":6,"total_tokens":{real_in + 6}}}}}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, text=sse)

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)

    static_instructions = "You are Codex. " + ("rule_clause " * 400)
    static_tools = [
        {
            "type": "function",
            "name": "exec_command",
            "description": "Run shell commands " + ("schema_detail " * 250),
            "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}},
        }
    ]
    # Build an oversized conversation history (~18K est tokens > 16K ctx).
    history: list[dict] = []
    for idx in range(22):
        history.append({"role": "user", "content": f"Step {idx}: inspect module_{idx} " + ("x" * 900)})
        history.append({"role": "assistant", "content": f"Checked module_{idx}: " + ("y" * 900)})
    history.append({"role": "user", "content": "Start turn 1"})

    with TestClient(create_colabone_public_app(gateway)) as client:
        # Turn 1: cold start -> triggers compaction once, disables thinking, avoids prompt-cache pollution,
        # and keeps messages[0] (system prompt) 100% immutable so Qwen3 # Tools prefix is preserved.
        r1 = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "instructions": static_instructions,
                "tools": static_tools,
                "input": history,
                "stream": True,
            },
            headers=AUTH,
        )
        assert r1.status_code == 200, r1.text
        assert len(summary_calls) >= 1
        assert len(main_calls) == 1
        for sc in summary_calls:
            assert sc["reasoning_effort"] == "none"
            assert sc["chat_template_kwargs"] == {"enable_thinking": False}
            assert sc["cache_prompt"] is False
            assert sc["max_tokens"] <= 1024
        turn1_msgs = main_calls[0]["messages"]
        assert turn1_msgs[0] == {"role": "system", "content": static_instructions.strip()}
        assert "Compacted earlier conversation summary" not in turn1_msgs[0]["content"]
        assert turn1_msgs[1]["role"] == "user"
        assert "Compacted earlier conversation summary" in turn1_msgs[1]["content"]

        # Turns 2..7: strictly APPEND new turns (simulating real Codex loop).
        # Pinned-checkpoint hysteresis must hold with ZERO new summarization calls
        # AND keep the entire compacted prefix byte-identical for ~99% KV cache hit!
        prev_summary_count = len(summary_calls)
        turn1_prefix_len = len(turn1_msgs)
        for step in range(2, 8):
            history.append({"role": "assistant", "content": f"Reply {step - 1}: " + ("ok " * 60)})
            history.append({"role": "user", "content": f"Follow-up {step}: " + ("details " * 60)})
            resp = client.post(
                "/v1/responses",
                json={
                    "model": "test-model",
                    "instructions": static_instructions,
                    "tools": static_tools,
                    "input": history,
                    "stream": True,
                },
                headers=AUTH,
            )
            assert resp.status_code == 200, resp.text
            assert len(summary_calls) == prev_summary_count, (
                f"Turn {step} unexpectedly re-triggered compaction inside hysteresis runway"
            )
            cur_msgs = main_calls[-1]["messages"]
            assert cur_msgs[:turn1_prefix_len] == turn1_msgs

        # Downward bidirectional calibration should have relaxed scale below 1.0 toward ~0.865
        # (respecting the 0.78 safety floor) after observing 0.84x real tokens across turns.
        cal_key = gateway._calibration_key("test-model", 16384)
        learned_scale = gateway._get_token_scale(cal_key)
        assert 0.78 <= learned_scale < 0.95

        # Push appended turns across the high-water mark -> triggers ONE incremental update
        # (with [RUNNING_SUMMARY]) while still keeping messages[0] byte-identical.
        for extra in range(12):
            history.append({"role": "assistant", "content": f"Big reply {extra}: " + ("log_line " * 260)})
            history.append({"role": "user", "content": f"Big ask {extra}: " + ("context " * 260)})
        r_over = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "instructions": static_instructions,
                "tools": static_tools,
                "input": history,
                "stream": True,
            },
            headers=AUTH,
        )
        assert r_over.status_code == 200, r_over.text
        assert len(summary_calls) > prev_summary_count
        assert any(
            "[RUNNING_SUMMARY]" in (m.get("content") or "")
            for m in summary_calls[-1]["messages"]
        )
        assert main_calls[-1]["messages"][0] == {"role": "system", "content": static_instructions.strip()}

        # Immediately following turn after reset must once again hit the new pinned checkpoint (0 summary calls).
        after_reset_count = len(summary_calls)
        history.append({"role": "assistant", "content": "Short ack"})
        history.append({"role": "user", "content": "One more small check"})
        r_post = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "instructions": static_instructions,
                "tools": static_tools,
                "input": history,
                "stream": True,
            },
            headers=AUTH,
        )
        assert r_post.status_code == 200, r_post.text
        assert len(summary_calls) == after_reset_count


def test_compaction_guards_thinking_leak_bloat_and_caches_intermediate_chunks(gateway):
    from server.openai_compat import (
        COMPACTED_SUMMARY_HEADER,
        assemble_compacted_chat_messages,
        chunk_grouped_transcript_blocks_by_tokens,
        estimate_messages_tokens,
        estimate_tokens,
        truncate_messages_to_budget,
    )

    # 1) Multi-block atomic tool group split mid-group MUST emit end_group_index=None
    #    (even before max_chunks truncation), and max_chunks=1 must not duplicate chunks.
    split_blocks = [
        (0, "short user turn"),
        *[(1, f"[TOOL_OUTPUT_{i}] " + ("data " * 120)) for i in range(6)],
        (2, "final user turn"),
    ]
    split_chunks = chunk_grouped_transcript_blocks_by_tokens(split_blocks, 350, max_chunks=6)
    assert len(split_chunks) >= 3
    # Chunk 0 contains complete group 0 only -> clean boundary 0.
    assert split_chunks[0][1] == 0
    # Intermediate chunks ending mid-group 1 must emit None, never partial group 1.
    assert split_chunks[1][1] is None
    # When chunk 0 itself ends mid-group and max_chunks drops middle chunks, chunk 0 stays None.
    giant_first_group = [(0, f"[BLOCK_{i}] " + ("z" * 1200)) for i in range(8)]
    truncated_chunks = chunk_grouped_transcript_blocks_by_tokens(
        giant_first_group, 400, max_chunks=2
    )
    assert len(truncated_chunks) == 2
    assert truncated_chunks[0][1] is None
    assert truncated_chunks[1][1] is None
    # max_chunks=1 clamps safely to >= 2 instead of slicing [-0:].
    min_chunks = chunk_grouped_transcript_blocks_by_tokens(giant_first_group, 400, max_chunks=1)
    assert len(min_chunks) == 2

    # 2) Stage 3a truncate_messages_to_budget MUST preserve the compacted summary block
    #    when the newest group is a giant [assistant(tool_calls), tool(huge_output)] pair.
    compacted_with_huge_tail = assemble_compacted_chat_messages(
        {"role": "system", "content": "You are Codex."},
        "Critical summary: fixed auth token refresh in login.py.",
        [
            [
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_big",
                            "type": "function",
                            "function": {"name": "exec", "arguments": '{"cmd":"cat big.log"}'},
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": "call_big", "content": "log line\n" * 4000},
            ]
        ],
    )
    clamped_msgs, clamped_changed = truncate_messages_to_budget(
        compacted_with_huge_tail, None, 900
    )
    assert clamped_changed is True
    assert estimate_messages_tokens(clamped_msgs, None) <= 900
    assert clamped_msgs[0] == {"role": "system", "content": "You are Codex."}
    assert any(
        COMPACTED_SUMMARY_HEADER in (m.get("content") or "")
        and "fixed auth token refresh" in (m.get("content") or "")
        for m in clamped_msgs
    )

    # 3) Clean multi-chunk cold compaction caches intermediate chunk checkpoints AND final checkpoint;
    #    a chunk returning empty content (thinking-only) stops checkpoint publishing so later hashes
    #    are NEVER poisoned with a stale summary.
    gateway.runtime.active_options = {"context_length": 4096}
    chunk_num = 0

    def empty_chunk2_upstream(request):
        nonlocal chunk_num
        body = json.loads(request.content)
        is_compact = any(
            "Compact the following conversation history" in (m.get("content") or "")
            or "Update the running continuation summary" in (m.get("content") or "")
            for m in body.get("messages") or []
        )
        if is_compact:
            chunk_num += 1
            if chunk_num == 1:
                return httpx.Response(
                    200,
                    json={
                        "choices": [{"message": {"role": "assistant", "content": "Clean chunk 1 summary."}}],
                        "usage": {"prompt_tokens": 1100, "completion_tokens": 20, "total_tokens": 1120},
                    },
                )
            # Chunk 2 simulates a model that ignored enable_thinking=False and returned only reasoning_content.
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "reasoning_content": "Internal monologue that must NOT overwrite clean summary...",
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 1100, "completion_tokens": 40, "total_tokens": 1140},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Done"}}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 5, "total_tokens": 905},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(empty_chunk2_upstream)
    history = [
        {"role": "user", "content": "Turn 1: " + ("alpha " * 900)},
        {"role": "assistant", "content": "Reply 1: " + ("beta " * 900)},
        {"role": "user", "content": "Turn 2: " + ("gamma " * 900)},
        {"role": "assistant", "content": "Reply 2: " + ("delta " * 900)},
        {"role": "user", "content": "Latest question"},
    ]
    with TestClient(create_colabone_public_app(gateway)) as client:
        resp = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": history, "stream": False},
            headers=AUTH,
        )
        assert resp.status_code == 200, resp.text
        assert chunk_num >= 2
        # Only Chunk 1's clean checkpoint was cached; Chunk 2's failed hash was NOT poisoned!
        assert len(gateway.compaction_cache) == 1
        cached_values = list(gateway.compaction_cache.values())
        assert all("Internal monologue" not in val for val in cached_values)
        assert cached_values == ["Clean chunk 1 summary."]

    # 4) Clean multi-chunk compaction caches BOTH intermediate and final checkpoints,
    #    and strips optional hints cleanly if upstream returns HTTP 400 on chat_template_kwargs.
    gateway.compaction_cache.clear()
    seen_hint_retry = False
    clean_chunks = 0

    def clean_multi_upstream(request):
        nonlocal seen_hint_retry, clean_chunks
        body = json.loads(request.content)
        is_compact = any(
            "Compact the following conversation history" in (m.get("content") or "")
            or "Update the running continuation summary" in (m.get("content") or "")
            for m in body.get("messages") or []
        )
        if is_compact:
            if not seen_hint_retry and "chat_template_kwargs" in body:
                seen_hint_retry = True
                return httpx.Response(
                    400,
                    json={"error": {"message": "unsupported chat_template_kwargs"}},
                )
            clean_chunks += 1
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": f"Clean summary chunk {clean_chunks}."}}],
                    "usage": {"prompt_tokens": 1100, "completion_tokens": 20, "total_tokens": 1120},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Done"}}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 5, "total_tokens": 905},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(clean_multi_upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        resp_clean = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": history, "stream": False},
            headers=AUTH,
        )
        assert resp_clean.status_code == 200, resp_clean.text
        assert seen_hint_retry is True
        assert clean_chunks >= 2
        assert len(gateway.compaction_cache) >= 2

    # 5) Bloated incremental summary is clamped so incremental compaction never causes net growth.
    gateway.compaction_cache.clear()
    bloat_calls = 0

    def bloat_upstream(request):
        nonlocal bloat_calls
        body = json.loads(request.content)
        is_compact = any(
            "Compact the following conversation history" in (m.get("content") or "")
            or "Update the running continuation summary" in (m.get("content") or "")
            for m in body.get("messages") or []
        )
        if is_compact:
            bloat_calls += 1
            if bloat_calls == 1:
                return httpx.Response(
                    200,
                    json={
                        "choices": [{"message": {"role": "assistant", "content": "Short initial summary."}}],
                        "usage": {"prompt_tokens": 1000, "completion_tokens": 10, "total_tokens": 1010},
                    },
                )
            # Return an absurdly verbose summary (~3000 est tokens) for a moderate incremental delta.
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": "verbose_bloat " * 1200}}],
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 1500, "total_tokens": 2500},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "OK"}}],
                "usage": {"prompt_tokens": 800, "completion_tokens": 5, "total_tokens": 805},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(bloat_upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        r_a = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": history, "stream": False},
            headers=AUTH,
        )
        assert r_a.status_code == 200, r_a.text
        # Append enough turns to cross high-water mark and trigger incremental update with bloated reply.
        extended = [
            *history,
            {"role": "assistant", "content": "Extra 1: " + ("work " * 700)},
            {"role": "user", "content": "Extra 2: " + ("more " * 700)},
            {"role": "assistant", "content": "Extra 3: " + ("done " * 700)},
            {"role": "user", "content": "Final check"},
        ]
        r_b = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": extended, "stream": False},
            headers=AUTH,
        )
        assert r_b.status_code == 200, r_b.text
        for cached_val in gateway.compaction_cache.values():
            assert estimate_tokens(cached_val) <= 1024


def test_calibration_safety_and_stage0_pinned_hold_prevents_stage1_pingpong(gateway):
    from server.public_api import _authoritative_prompt_tokens

    # 1) Authoritative prompt token helper: bare timings.prompt_n must disallow downward calibration,
    #    while usage.prompt_tokens and cache_n + prompt_n allow downward calibration (and bool is rejected).
    assert _authoritative_prompt_tokens(17000, {"prompt_n": 300}) == (17000, True)
    assert _authoritative_prompt_tokens(None, {"cache_n": 16700, "prompt_n": 300}) == (17000, True)
    assert _authoritative_prompt_tokens(None, {"prompt_n": 300}) == (300, False)
    assert _authoritative_prompt_tokens(True, None) == (None, False)

    cal_key = gateway._calibration_key("cal-test-model", 32768)
    # Bare prompt_n (allow_downward=False) or tiny prompts (<1024) or <0.50 outliers never push scale < 1.0.
    assert gateway._observe_real_prompt_tokens(cal_key, 15000, 300, allow_downward=False) == 1.0
    assert gateway._observe_real_prompt_tokens(cal_key, 500, 400, allow_downward=True) == 1.0
    assert gateway._observe_real_prompt_tokens(cal_key, 15000, 2000, allow_downward=True) == 1.0
    # Monotonic near 1.0: raw_ratio=0.99 must NOT jump above 1.0.
    assert gateway._observe_real_prompt_tokens(cal_key, 10000, 9900, allow_downward=True) == 1.0
    # Authoritative 0.84x observations on large prompts smoothly relax below 1.0 toward ~0.865.
    for _ in range(8):
        s = gateway._observe_real_prompt_tokens(cal_key, 20000, 16800, allow_downward=True)
    assert 0.85 <= s <= 0.90
    # Once converged < 1.0, short turns (<1024), bare timings.prompt_n, or <0.50 outliers must NOT snap back to 1.0.
    assert gateway._observe_real_prompt_tokens(cal_key, 400, 336, allow_downward=True) == s
    assert gateway._observe_real_prompt_tokens(cal_key, 20000, 300, allow_downward=False) == s
    assert gateway._observe_real_prompt_tokens(cal_key, 20000, 1000, allow_downward=True) == s
    # Once learned > 1.0 on a dense tokenizer, repeated bare timings.prompt_n (lower bound) must NEVER erode it!
    dense_key = gateway._calibration_key("dense-test-model", 32768)
    assert gateway._observe_real_prompt_tokens(dense_key, 10000, 14500, allow_downward=True) == 1.45
    for _ in range(5):
        assert gateway._observe_real_prompt_tokens(dense_key, 10000, 300, allow_downward=False) == 1.45
        assert gateway._observe_real_prompt_tokens(dense_key, 10000, 11000, allow_downward=False) == 1.45

    # 2) Stage 0 monotonic pinned-checkpoint hold beats Stage 1 prune AND sys_hash isolates
    #    sessions with identical instructions but different leading developer prompts.
    gateway.runtime.active_options = {"context_length": 4096}
    compact_calls = 0
    seen_main_msgs: list[list[dict]] = []

    def upstream(request):
        nonlocal compact_calls
        body = json.loads(request.content)
        is_compact = any(
            "Compact the following conversation history" in (m.get("content") or "")
            or "Update the running continuation summary" in (m.get("content") or "")
            for m in body.get("messages") or []
        )
        if is_compact:
            compact_calls += 1
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": f"Summary #{compact_calls}."}}],
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 12, "total_tokens": 1012},
                },
            )
        seen_main_msgs.append(body["messages"])
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "OK"}}],
                "usage": {"prompt_tokens": 1200, "completion_tokens": 5, "total_tokens": 1205},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    # Turn 1 puts the bulky tool output in the NEWEST group so Stage 1 cannot prune it
    # (keep_recent protects groups[-1]) -> Stage 2 creates a pinned summary checkpoint.
    # Older turns total ~1200 tokens; bulky newest tool output is ~1500 tokens -> total ~2750
    # vs 4K budget (~3114), so make older turns ~1900 tokens (total ~3450 > 3114, while
    # summary + bulky newest tool output = ~1550 <= 3114).
    pingpong_turn1 = [
        {"role": "developer", "content": "Project A strict rules."},
        {"role": "user", "content": "Older 1: " + ("a" * 3300)},
        {"role": "assistant", "content": "Older 2: " + ("b" * 3300)},
        {
            "type": "function_call",
            "call_id": "c_mid",
            "name": "exec",
            "arguments": '{"cmd":"ls"}',
        },
        {"type": "function_call_output", "call_id": "c_mid", "output": "entry " * 850},
    ]
    with TestClient(create_colabone_public_app(gateway)) as client:
        r_p1 = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "instructions": "Shared Codex base.",
                "input": pingpong_turn1,
                "stream": False,
            },
            headers=AUTH,
        )
        assert r_p1.status_code == 200, r_p1.text
        assert compact_calls == 1
        assert gateway.snapshot()["recent_requests"][0]["compaction_stage"] == "summary"

        # Turn 2 appends small follow-up turns so c_mid slides into Stage 1's prunable prefix.
        # Stage 1 *would* now fit by pruning c_mid (1900 + 160 + 40 < 3114), which would blow away
        # the active KV prefix! Stage 0 pinned-checkpoint hold must win monotonically (stage="summary",
        # 0 extra LLM calls, identical compacted prefix).
        pingpong_turn2 = [
            *pingpong_turn1,
            {"role": "user", "content": "Check entries"},
            {"role": "assistant", "content": "Looks good"},
            {"role": "user", "content": "Proceed"},
        ]
        r_p2 = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "instructions": "Shared Codex base.",
                "input": pingpong_turn2,
                "stream": False,
            },
            headers=AUTH,
        )
        assert r_p2.status_code == 200, r_p2.text
        assert compact_calls == 1
        rec_p2 = gateway.snapshot()["recent_requests"][0]
        assert rec_p2["compaction_stage"] == "cache_hold"
        assert rec_p2["compaction_cache_hit"] is True
        assert seen_main_msgs[1][: len(seen_main_msgs[0])] == seen_main_msgs[0]

        # Different leading developer prompt with SAME base instructions must NOT reuse Project A's summary!
        project_b_items = [
            {"role": "developer", "content": "Project B totally different rules."},
            *pingpong_turn1[1:],
        ]
        r_b = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "instructions": "Shared Codex base.",
                "input": project_b_items,
                "stream": False,
            },
            headers=AUTH,
        )
        assert r_b.status_code == 200, r_b.text
        assert compact_calls == 2


def test_stage3a_preserves_system_and_literal_markers_and_cold_failure_avoids_boilerplate(
    gateway,
):
    from server.openai_compat import (
        COMPACTED_SUMMARY_FOOTER,
        COMPACTED_SUMMARY_HEADER,
        _clip_sticky_summary_block,
        _extract_sticky_summary_block,
        assemble_compacted_chat_messages,
        estimate_messages_tokens,
        truncate_messages_to_budget,
    )

    # 1) Literal footer text quoted inside a summary never causes premature split,
    #    and clipping sticky summary preserves its header/footer framing.
    quoted_summary = (
        f"Fixed parsing of {COMPACTED_SUMMARY_FOOTER} marker in openai_compat.py."
    )
    assembled = assemble_compacted_chat_messages(
        {"role": "system", "content": "Immutable system prompt. " + ("rule " * 600)},
        quoted_summary,
        [[{"role": "user", "content": "Run tests now."}]],
    )
    ext_sum, ext_rem = _extract_sticky_summary_block(assembled[1]["content"])
    assert ext_sum is not None
    assert "openai_compat.py" in ext_sum
    assert ext_rem == "Run tests now."

    clipped_blk = _clip_sticky_summary_block(
        f"{COMPACTED_SUMMARY_HEADER}\n" + ("important fact " * 200) + f"\n{COMPACTED_SUMMARY_FOOTER}",
        90,
    )
    assert clipped_blk.startswith(COMPACTED_SUMMARY_HEADER)
    assert clipped_blk.endswith(COMPACTED_SUMMARY_FOOTER)

    # 2) Stage 3a re-checks budget when dropping from 2 -> 1 groups so leading_system stays
    #    100% untouched (preserving immutable KV cache prefix) once the remaining group fits.
    long_sys = "Immutable system prompt. " + ("policy_clause " * 250)  # ~1000 est tokens
    msgs_two_groups = assemble_compacted_chat_messages(
        {"role": "system", "content": long_sys},
        "Summary of older turns.",
        [
            [{"role": "user", "content": "Droppable older turn " + ("z" * 5000)}],
            [{"role": "user", "content": "Latest short question"}],
        ],
    )
    clamped, changed = truncate_messages_to_budget(msgs_two_groups, None, 2000)
    assert changed is True
    assert estimate_messages_tokens(clamped, None) <= 2000
    assert clamped[0]["content"] == long_sys.strip()
    assert COMPACTED_SUMMARY_HEADER in clamped[1]["content"]
    assert "Latest short question" in clamped[1]["content"]

    # 3) Cold-start compaction returning empty content (0 clean chunks) falls back to Stage 3
    #    truncation instead of replacing the entire history with "Prior conversation compacted.".
    gateway.runtime.active_options = {"context_length": 4096}
    seen_main: list[list[dict]] = []

    def empty_compact_upstream(request):
        body = json.loads(request.content)
        is_compact = any(
            "Compact the following conversation history" in (m.get("content") or "")
            or "Update the running continuation summary" in (m.get("content") or "")
            for m in body.get("messages") or []
        )
        if is_compact:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": ""}}],
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 0, "total_tokens": 1000},
                },
            )
        seen_main.append(body["messages"])
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Recovered"}}],
                "usage": {"prompt_tokens": 1100, "completion_tokens": 5, "total_tokens": 1105},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(empty_compact_upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        r = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": [
                    {"role": "user", "content": "Old turn 1 " + ("a" * 5000)},
                    {"role": "assistant", "content": "Old reply 1 " + ("b" * 5000)},
                    {"role": "user", "content": "Keep this latest request intact"},
                ],
                "stream": False,
            },
            headers=AUTH,
        )
        assert r.status_code == 200, r.text
        assert len(gateway.compaction_cache) == 0
        assert all(
            "Prior conversation compacted." not in (m.get("content") or "")
            for m in seen_main[0]
        )
        assert any(
            "Keep this latest request intact" in (m.get("content") or "")
            for m in seen_main[0]
        )

    # 4) Concise incremental delta (<= 256 tokens) is NOT silently dropped by Stage 3a when
    #    pruning cannot fit — it is summarized into the updated checkpoint instead.
    gateway.compaction_cache.clear()
    seen_main.clear()
    sum_calls = 0

    def delta_preserve_upstream(request):
        nonlocal sum_calls
        body = json.loads(request.content)
        is_compact = any(
            "Compact the following conversation history" in (m.get("content") or "")
            or "Update the running continuation summary" in (m.get("content") or "")
            for m in body.get("messages") or []
        )
        if is_compact:
            sum_calls += 1
            joined = "\n".join(str(m.get("content") or "") for m in body["messages"])
            summary = (
                "Summary including PostgreSQL requirement."
                if "PostgreSQL" in joined
                else "Initial summary."
            )
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": summary}}],
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 20, "total_tokens": 1020},
                },
            )
        seen_main.append(body["messages"])
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "OK"}}],
                "usage": {"prompt_tokens": 1500, "completion_tokens": 5, "total_tokens": 1505},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(delta_preserve_upstream)
    base_turns = [
        {"role": "user", "content": "Old 1: " + ("x" * 4000)},
        {"role": "assistant", "content": "Old 2: " + ("y" * 4000)},
        {"role": "user", "content": "CRITICAL: Use PostgreSQL, NEVER SQLite!"},
    ]
    with TestClient(create_colabone_public_app(gateway)) as client:
        r1 = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": base_turns, "stream": False},
            headers=AUTH,
        )
        assert r1.status_code == 200, r1.text
        prev_calls = sum_calls
        # Next turn adds a huge newest message pushing total over budget while the PostgreSQL turn
        # is a tiny <=256-token delta -> must summarize it instead of dropping it in Stage 3a!
        r2 = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": [
                    *base_turns,
                    {"role": "assistant", "content": "Giant analysis " + ("w" * 10000)},
                ],
                "stream": False,
            },
            headers=AUTH,
        )
        assert r2.status_code == 200, r2.text
        assert sum_calls > prev_calls
        assert any("PostgreSQL" in (m.get("content") or "") for m in seen_main[-1])


def test_openai_compat_tool_choice_empty_tool_calls_and_item_reference_validation():
    from server.openai_compat import normalize_chat_request, normalize_responses_request

    # 1. tool_choice with non-dict function or blank name must raise ValueError (not AttributeError).
    base_tool = {
        "type": "function",
        "function": {"name": "read_file", "parameters": {"type": "object"}},
    }
    for bad_choice in (
        {"type": "function", "function": "read_file"},
        {"type": "function", "function": 123},
        {"type": "function", "function": {"name": "   "}},
    ):
        with pytest.raises(ValueError, match="tool_choice"):
            normalize_chat_request(
                {
                    "model": "test-model",
                    "messages": [{"role": "user", "content": "hi"}],
                    "tools": [base_tool],
                    "tool_choice": bad_choice,
                }
            )

    # 2. Empty tool_calls: [] is normalized as a standard assistant message with string content.
    _, _, payload = normalize_chat_request(
        {
            "model": "test-model",
            "messages": [
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": None, "tool_calls": []},
                {"role": "user", "content": "next"},
            ],
        }
    )
    assert payload["messages"][1] == {"role": "assistant", "content": ""}
    assert "tool_calls" not in payload["messages"][1]

    # 3. item_reference requires non-empty string id and must not match items without id.
    store = {
        "resp_1": {
            "items": [
                {"type": "message", "role": "user", "content": "secret without id"},
                {"id": "msg_ok", "type": "message", "role": "user", "content": "referenced"},
            ]
        }
    }
    for bad_ref in (
        {"type": "item_reference"},
        {"type": "item_reference", "id": None},
        {"type": "item_reference", "id": "   "},
        {"type": "item_reference", "id": 123},
    ):
        with pytest.raises(ValueError, match="item_reference"):
            normalize_responses_request(
                {"model": "test-model", "input": [bad_ref]},
                response_store=store,
            )
    ok_spec = normalize_responses_request(
        {"model": "test-model", "input": [{"type": "item_reference", "id": "msg_ok"}]},
        response_store=store,
    )
    assert ok_spec["chat_payload"]["messages"][0]["content"] == "referenced"


def test_public_api_inline_compaction_single_turn_no_duplicate_and_non_dict_sse_chunk(
    gateway,
):
    seen_main: list[list[dict]] = []

    def upstream(request):
        body = json.loads(request.content)
        is_compact = any(
            "Compact the following conversation history" in (m.get("content") or "")
            for m in body.get("messages") or []
        )
        if is_compact:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": "Compact summary."}}],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60},
                },
            )
        seen_main.append(body["messages"])
        if body.get("stream"):
            # Include non-dict JSON chunks (null, []) before a valid delta chunk.
            sse = (
                "data: null\n\n"
                "data: []\n\n"
                'data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, text=sse)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Done"}}],
                "usage": {"prompt_tokens": 40, "completion_tokens": 5, "total_tokens": 45},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        # 1. Inline compaction on a single user turn must NOT duplicate that user message.
        single_prompt = "Unique single user prompt " + ("word " * 80)
        res = client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": [{"type": "message", "role": "user", "content": single_prompt}],
                "context_management": [{"type": "compaction", "compact_threshold": 10}],
                "stream": False,
            },
            headers=AUTH,
        )
        assert res.status_code == 200, res.text
        user_msgs = [
            m["content"]
            for m in seen_main[0]
            if m.get("role") == "user" and "Unique single user prompt" in (m.get("content") or "")
        ]
        assert len(user_msgs) == 1

        # 2. Streaming /v1/responses safely skips non-dict JSON chunks.
        stream_res = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": "hello", "stream": True},
            headers=AUTH,
        )
        assert stream_res.status_code == 200
        events = parse_sse_events(stream_res.text)
        assert any(name == "response.completed" for name, _ in events)


def test_public_api_keepalive_payload_release_stop_cleanup_and_stopping_guard(
    gateway, monkeypatch
):
    from server import public_api as public_api_mod

    monkeypatch.setattr(public_api_mod, "SSE_KEEPALIVE_INTERVAL_SECONDS", 0.05)

    def slow_upstream(request):
        body = json.loads(request.content)
        time.sleep(0.18)
        if body.get("stream"):
            return httpx.Response(
                200,
                text='data: {"choices":[{"delta":{"content":"Hi"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',
            )
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "choices": [{"message": {"role": "assistant", "content": "Hi"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(slow_upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        r_chat_stream = client.post(
            "/v1/chat/completions", json=chat(stream=True), headers=AUTH
        )
        assert r_chat_stream.status_code == 200
        assert ": keepalive\n\n" in r_chat_stream.text

        r_resp_stream = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": "hi", "stream": True},
            headers=AUTH,
        )
        assert r_resp_stream.status_code == 200
        assert ": keepalive\n\n" in r_resp_stream.text

        r_chat_sync = client.post(
            "/v1/chat/completions", json=chat(stream=False), headers=AUTH
        )
        assert r_chat_sync.status_code == 200
        assert r_chat_sync.json()["choices"][0]["message"]["content"] == "Hi"

    # Payloads released once HTTP handlers finish.
    assert len(gateway.jobs) == 3
    for slot in gateway.jobs.values():
        assert slot["result"] is None
        assert slot["queue"] is None
        assert slot.get("fail_event") is None

    # stop() clears key/caches and prunes finished jobs even if tunnel.stop() raises.
    gateway.compaction_cache["k1"] = "cached"
    monkeypatch.setattr(
        gateway.tunnel, "stop", lambda: (_ for _ in ()).throw(RuntimeError("tunnel stuck"))
    )
    with pytest.raises(RuntimeError, match="tunnel stuck"):
        gateway.stop()
    assert gateway.key == ""
    assert gateway.enabled is False
    assert gateway.responses == {}
    assert gateway.compaction_cache == {}
    assert gateway.jobs == {}
    assert gateway.completed == 3

    # start() rejects when runtime.stopping is set.
    gateway.runtime.stopping.set()
    with pytest.raises(ValueError, match="释放"):
        gateway.start(
            {
                "domain": "https://api.example.com",
                "api_key": KEY,
                "tunnel_token": TOKEN,
            }
        )


def test_tunnel_probe_validates_dict_deadline_cancel_and_token_nofollow(
    gateway, monkeypatch
):
    from server import tunnel as tunnel_mod

    monkeypatch.setattr(tunnel_mod, "public_addresses", lambda _origin: None)

    class _FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def iter_content(self, _n):
            yield self._body

    class _FakeSession:
        def __init__(self, handler):
            self._handler = handler
            self.trust_env = True

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, **kwargs):
            return self._handler(url, kwargs)

    # Non-dict JSON from /health returns False instead of AttributeError.
    monkeypatch.setattr(
        tunnel_mod.requests,
        "Session",
        lambda: _FakeSession(lambda _u, _kw: _FakeResp(200, b'["not-a-dict"]')),
    )
    assert gateway.tunnel.probe("https://api.example.com") is False

    # Non-dict JSON from authenticated /v1/models returns False.
    def _models_list_handler(url, kw):
        if url.endswith("/health"):
            return _FakeResp(
                200, json.dumps({"instance": gateway.instance}).encode("utf-8")
            )
        if kw.get("headers"):
            return _FakeResp(200, b'"not-a-dict"')
        return _FakeResp(401, b"{}")

    monkeypatch.setattr(
        tunnel_mod.requests,
        "Session",
        lambda: _FakeSession(_models_list_handler),
    )
    assert gateway.tunnel.probe("https://api.example.com") is False

    # Cancellation during probe stops early and returns False.
    def _cancel_mid_probe(url, kw):
        gateway.tunnel.cancel.set()
        return _FakeResp(
            200, json.dumps({"instance": gateway.instance}).encode("utf-8")
        )

    gateway.tunnel.cancel.clear()
    monkeypatch.setattr(
        tunnel_mod.requests,
        "Session",
        lambda: _FakeSession(_cancel_mid_probe),
    )
    assert gateway.tunnel.probe("https://api.example.com") is False
    gateway.tunnel.cancel.clear()

    # Pre-existing symlink at .cloudflared-token is rejected via O_NOFOLLOW.
    decoy = gateway.runtime.root / "decoy.txt"
    decoy.write_text("do-not-overwrite", encoding="utf-8")
    token_link = gateway.runtime.root / ".cloudflared-token"
    token_link.symlink_to(decoy)
    monkeypatch.setattr(
        tunnel_mod, "ensure_binary", lambda *_a, **_kw: gateway.runtime.root / "cf"
    )
    cfg = ColabOnePublicConfig(
        domain="https://api.example.com",
        api_key=KEY,
        tunnel_token=TOKEN,
    )
    gateway.tunnel.run(cfg)
    assert decoy.read_text(encoding="utf-8") == "do-not-overwrite"
    assert gateway.phase == "failed"


def test_streaming_completion_finalizes_before_terminal_frame_prevents_false_cancel(gateway):
    """Client disconnect immediately upon seeing [DONE] or response.completed must never mark the request cancelled."""

    def upstream(request):
        body = json.loads(request.content)
        assert body.get("stream") is True
        sse = (
            'data: {"choices":[{"delta":{"content":"Done"}}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":4,"total_tokens":14}}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, text=sse)

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    try:
        gateway.serve(port=0)
        with httpx.Client(trust_env=False, timeout=5) as client:
            with client.stream(
                "POST",
                f"http://127.0.0.1:{gateway.port}/v1/chat/completions",
                json=chat(stream=True),
                headers=AUTH,
            ) as resp:
                assert resp.status_code == 200
                for line in resp.iter_lines():
                    if "[DONE]" in line:
                        break
            # Wait briefly for request #1's server-side worker lease to release before sending #2
            # (prevents spurious 409 model_busy on slower runners when client closes right on [DONE]).
            slot_deadline = time.time() + 2.0
            while time.time() < slot_deadline:
                recent1 = gateway.snapshot()["recent_requests"]
                if not gateway.runtime.busy() and recent1 and recent1[0]["state"] != "running":
                    break
                time.sleep(0.02)
            with client.stream(
                "POST",
                f"http://127.0.0.1:{gateway.port}/v1/responses",
                json={"model": "test-model", "input": "hello", "stream": True},
                headers=AUTH,
            ) as resp2:
                assert resp2.status_code == 200
                for line in resp2.iter_lines():
                    if "response.completed" in line:
                        break
        # Poll briefly for server-side generator cleanup to finish.
        deadline = time.time() + 2.0
        while time.time() < deadline:
            recent = gateway.snapshot()["recent_requests"]
            if len(recent) >= 2 and all(r["state"] != "running" for r in recent[:2]):
                break
            time.sleep(0.02)
        recent = gateway.snapshot()["recent_requests"]
        assert len(recent) >= 2
        assert recent[0]["state"] == "completed"
        assert recent[1]["state"] == "completed"
    finally:
        gateway.shutdown()


def test_compaction_v2_semantic_pruning_middle_digest_multi_user_policy_and_details(
    gateway,
):
    from server.openai_compat import (
        COMPACTION_REPLAY_GUARD_NOTE,
        COMPACTION_SYSTEM_PROMPT,
        chunk_grouped_transcript_blocks_by_tokens,
        extract_retained_user_items_with_indices,
        extract_semantic_tool_output,
        prune_older_tool_outputs_with_stats,
        response_items_to_chat_messages,
    )

    # 1) Structured 6-section prompt contract.
    for section in (
        "## Primary Goal & Constraints",
        "## Active State & Modified Artifacts",
        "## Verified Findings & Decisions",
        "## Failed Attempts & Dead Ends",
        "## Open Issues & Risks",
        "## Exact Next Step",
    ):
        assert section in COMPACTION_SYSTEM_PROMPT

    # 2) Semantic tool pruning keeps error lines, file:line locations, exit codes, and JSON locator keys.
    noisy_test_log = "\n".join(
        [
            "pytest tests/test_auth.py -v",
            *[f"collecting item {i} ... ok" for i in range(180)],
            "FAILED tests/test_auth.py::test_refresh_token",
            "server/auth.py:142: AssertionError: expired token rejected",
            *[f"verbose debug line {i}" for i in range(180)],
            "Process exited with code 1 (1 failed, 24 passed)",
        ]
    )
    pruned_log = extract_semantic_tool_output(noisy_test_log, 160)
    assert "pruned" in pruned_log
    assert "FAILED tests/test_auth.py::test_refresh_token" in pruned_log
    assert "server/auth.py:142" in pruned_log
    assert "Process exited with code 1" in pruned_log

    msgs_with_tool = [
        {"role": "system", "content": "You are Codex."},
        {"role": "user", "content": "Check auth failure."},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_sem",
                    "type": "function",
                    "function": {
                        "name": "edit_file",
                        "arguments": json.dumps(
                            {
                                "path": "server/auth.py",
                                "content": "x" * 7000,
                            }
                        ),
                    },
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call_sem", "content": noisy_test_log},
        {"role": "assistant", "content": "Investigating."},
        {"role": "user", "content": "Fix it."},
    ]
    pruned_msgs, changed, prune_stats = prune_older_tool_outputs_with_stats(
        msgs_with_tool, None, 600
    )
    assert changed is True
    assert prune_stats["pruned_tool_outputs_count"] == 1
    assert prune_stats["pruned_tool_args_count"] == 1
    pruned_args_obj = json.loads(pruned_msgs[2]["tool_calls"][0]["function"]["arguments"])
    assert pruned_args_obj["path"] == "server/auth.py"
    assert pruned_args_obj["_pruned"] is True
    assert "server/auth.py:142" in pruned_msgs[3]["content"]

    # 3) Middle-history digest preserves key middle user/error signals when > max_chunks (6).
    many_blocks = [
        (0, "[USER]\nInitial project setup " + ("a " * 260)),
        (1, "[ASSISTANT]\nWorking step 1 " + ("b " * 260)),
        (2, "[USER]\nCritical middle constraint: never break auth.py " + ("c " * 240)),
        (3, "[TOOL_OUTPUT]\nserver/auth.py:99: ValueError: missing salt\n" + ("d " * 240)),
        (4, "[ASSISTANT]\nStep 4 " + ("e " * 260)),
        (5, "[ASSISTANT]\nStep 5 " + ("f " * 260)),
        (6, "[ASSISTANT]\nStep 6 " + ("g " * 260)),
        (7, "[ASSISTANT]\nStep 7 " + ("h " * 260)),
        (8, "[USER]\nFinal step 8 " + ("i " * 260)),
    ]
    condensed = chunk_grouped_transcript_blocks_by_tokens(many_blocks, 300, max_chunks=6)
    assert len(condensed) == 6
    assert condensed[0][1] == 0
    assert "[MIDDLE_HISTORY_DIGEST" in condensed[1][0]
    assert "Critical middle constraint: never break auth.py" in condensed[1][0]
    assert condensed[1][1] is None

    # 4) Multi-user retention keeps first + recent user messages in chronological order
    #    and attaches replay guard note when replaying compacted history.
    multi_items = [
        {"type": "message", "role": "user", "content": "Goal 1: migrate auth"},
        {"type": "message", "role": "assistant", "content": "Started migration"},
        {"type": "message", "role": "user", "content": "Goal 2: keep backwards compat"},
        {"type": "message", "role": "assistant", "content": "Noted"},
        {"type": "message", "role": "user", "content": "Goal 3: add unit tests"},
    ]
    retained_users, retained_idxs = extract_retained_user_items_with_indices(
        multi_items, max_tokens=1024
    )
    assert retained_idxs == [0, 2, 4]
    assert [u["content"][0]["text"] for u in retained_users] == [
        "Goal 1: migrate auth",
        "Goal 2: keep backwards compat",
        "Goal 3: add unit tests",
    ]
    replayed_msgs, _ = response_items_to_chat_messages(
        [
            *retained_users,
            {
                "type": "compaction",
                "encrypted_content": encode_compaction_content("## Exact Next Step\n- Run pytest"),
            },
            {"type": "message", "role": "user", "content": "Continue now"},
        ],
        "You are Codex.",
    )
    assert any(
        m["role"] == "assistant"
        and COMPACTION_REPLAY_GUARD_NOTE in (m.get("content") or "")
        and "Run pytest" in (m.get("content") or "")
        for m in replayed_msgs
    )

    # 5) Policy hot-update (prune_only / off / auto + trigger_pct) & on-demand detail inspection.
    gateway.runtime.active_options = {"context_length": 4096}
    captured_calls: list[dict] = []

    def upstream(request):
        body = json.loads(request.content)
        captured_calls.append(body)
        is_compact = any(
            "Compact the following conversation history" in (m.get("content") or "")
            or "Update the running continuation summary" in (m.get("content") or "")
            for m in body.get("messages") or []
        )
        if is_compact:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": (
                                    "## Primary Goal & Constraints\n- SecretGoalToken fix auth\n"
                                    "## Active State & Modified Artifacts\n- server/auth.py\n"
                                    "## Verified Findings & Decisions\n- None\n"
                                    "## Failed Attempts & Dead Ends\n- None\n"
                                    "## Open Issues & Risks\n- None\n"
                                    "## Exact Next Step\n- Apply patch"
                                ),
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 900, "completion_tokens": 60, "total_tokens": 960},
                },
            )
        if estimate_messages_tokens(body.get("messages") or []) > 4096:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": 400,
                        "type": "exceed_context_size_error",
                        "message": "request (5200 tokens) exceeds context size (4096 tokens)",
                        "n_prompt_tokens": 5200,
                        "n_ctx": 4096,
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Done!"}}],
                "usage": {"prompt_tokens": 680, "completion_tokens": 10, "total_tokens": 690},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    heavy_no_tools = [
        {"role": "user", "content": "Turn 1 SecretGoalToken " + ("alpha " * 1100)},
        {"role": "assistant", "content": "Reply 1 " + ("beta " * 1100)},
        {"role": "user", "content": "Turn 2 " + ("gamma " * 1100)},
    ]

    with TestClient(create_colabone_public_app(gateway)) as client:
        # Policy prune_only refuses LLM summarization on non-tool overflow -> returns 400.
        updated = gateway.update_compaction_policy({"mode": "prune_only", "trigger_pct": 70})
        assert updated["compaction_policy"] == {"mode": "prune_only", "trigger_pct": 70}
        r_prune_fail = client.post(
            "/v1/chat/completions",
            json={"model": "test-model", "messages": heavy_no_tools, "stream": False},
            headers=AUTH,
        )
        assert r_prune_fail.status_code == 400
        assert r_prune_fail.json()["error"]["code"] == "context_length_exceeded"

        # Per-request header X-ColabOne-Auto-Compact: auto overrides prune_only policy!
        r_override = client.post(
            "/v1/chat/completions",
            json={"model": "test-model", "messages": heavy_no_tools, "stream": False},
            headers={**AUTH, "X-ColabOne-Auto-Compact": "auto"},
        )
        assert r_override.status_code == 200, r_override.text
        snap = gateway.snapshot()
        assert snap["compaction_policy"] == {"mode": "prune_only", "trigger_pct": 70}
        assert snap["compaction_stats"]["total"] >= 1
        # Polled snapshot MUST NEVER leak summary text or prompt secrets!
        assert "SecretGoalToken" not in json.dumps(snap)
        rec = snap["recent_requests"][0]
        assert rec["compacted"] is True
        assert rec["compaction_stage"] == "summary"
        assert rec["has_compaction_detail"] is True
        detail = gateway.get_compaction_detail(rec["id"])
        assert detail["header_override"] is True
        assert detail["policy_mode"] == "auto"
        assert "## Primary Goal & Constraints" in detail["summary_text"]
        assert "SecretGoalToken" in detail["summary_text"]
        assert isinstance(detail["before_outline"], dict)
        assert detail["before_outline"]["total_messages"] == 3

        # Stopping gateway clears bounded compaction detail records while keeping policy,
        # AND dynamically clears has_compaction_detail on existing request_history entries.
        gateway.stop()
        assert len(gateway.compaction_records) == 0
        assert gateway.compaction_policy == {"mode": "prune_only", "trigger_pct": 70}
        assert gateway.snapshot()["recent_requests"][0]["has_compaction_detail"] is False


def test_compaction_v2_review_regression_guards(gateway):
    from pydantic import ValidationError
    from common.public_api import ColabOneCompactionPolicy
    from server.openai_compat import (
        build_compaction_before_outline,
        extract_retained_user_items_with_indices,
        extract_semantic_tool_output,
    )

    # 1) Strict Python policy validation matches Go: reject str, bool, non-integral float.
    for bad in (
        {"mode": "auto", "trigger_pct": "75"},
        {"mode": "auto", "trigger_pct": True},
        {"mode": "auto", "trigger_pct": 72.5},
    ):
        with pytest.raises(ValidationError):
            ColabOneCompactionPolicy.model_validate(bad)
    assert ColabOneCompactionPolicy.model_validate({"mode": "auto", "trigger_pct": 80.0}).trigger_pct == 80

    # 2) Tight-budget semantic pruning preserves error & exit-code lines ahead of bulky diff headers.
    heavy_diff_and_error = "\n".join(
        [
            "running long build command with lots of flags --verbose --strict --all-targets",
            *[f"diff --git a/src/module_{i}.py b/src/module_{i}.py" for i in range(15)],
            "src/auth.py:88: AssertionError: invalid signature",
            "Process exited with code 1",
        ]
    )
    tight_pruned = extract_semantic_tool_output(heavy_diff_and_error, 72)
    assert "AssertionError: invalid signature" in tight_pruned
    assert "Process exited with code 1" in tight_pruned

    # 3) Retained user items filter out synthetic continuation notes.
    retained, _ = extract_retained_user_items_with_indices(
        [
            {"type": "message", "role": "user", "content": "Real task 1"},
            {"type": "message", "role": "user", "content": "Continue with the task based on the compacted summary above."},
            {"type": "message", "role": "user", "content": "Continue."},
            {"type": "message", "role": "user", "content": "Real task 2"},
        ]
    )
    assert [u["content"][0]["text"] for u in retained] == ["Real task 1", "Real task 2"]

    # 4) Pre-compaction outline strictly enforces <= 8 KiB even on CJK-heavy previews.
    cjk_msgs = [
        {"role": "user", "content": "中文测试上下文内容" * 300}
        for _ in range(20)
    ]
    outline = build_compaction_before_outline(
        cjk_msgs,
        pruned_tools=[
            {"name": "tool", "orig_tokens": 900, "pruned_tokens": 80, "preview": "中文预览" * 200}
            for _ in range(12)
        ],
        stage="prune",
    )
    assert len(json.dumps(outline, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= 8 * 1024

    # 5) Idempotent update_compaction_policy emits no duplicate log note when unchanged.
    gateway.update_compaction_policy({"mode": "prune_only", "trigger_pct": 60})
    logs_after_first = len(gateway.snapshot()["logs"])
    gateway.update_compaction_policy({"mode": "prune_only", "trigger_pct": 60})
    assert len(gateway.snapshot()["logs"]) == logs_after_first

    # 6) prune_only accepts Stage 1 tool pruning that fits safely inside ctx_tokens even when
    #    post-prune tokens remain slightly above the proactive trigger_pct watermark (60%).
    gateway.runtime.active_options = {"context_length": 4096}
    seen_calls: list[dict] = []

    def upstream(request):
        body = json.loads(request.content)
        seen_calls.append(body)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Prune-only succeeded!"}}],
                "usage": {"prompt_tokens": 2700, "completion_tokens": 12, "total_tokens": 2712},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    # 60% of 4096 = 2457 watermark; hard fit limit = 4096 - 512 = 3584.
    # Older tool output is huge (~4500 tokens); non-tool turns are ~2750 tokens (between 2457 and 3584).
    # Stage 1 prunes total from ~7250 down to ~2850: > 2457 watermark, <= 3584 hard fit limit -> must succeed!
    prune_only_msgs = [
        {"role": "system", "content": "You are Codex."},
        {"role": "user", "content": "Base context " + ("word " * 1000)},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_big_po",
                    "type": "function",
                    "function": {"name": "shell", "arguments": '{"cmd":"pytest"}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call_big_po", "content": "verbose line\n" * 1200},
        {"role": "assistant", "content": "Reviewed " + ("detail " * 600)},
        {"role": "user", "content": "Proceed with fix."},
    ]
    with TestClient(create_colabone_public_app(gateway)) as client:
        resp = client.post(
            "/v1/chat/completions",
            json={"model": "test-model", "messages": prune_only_msgs, "stream": False},
            headers=AUTH,
        )
        assert resp.status_code == 200, resp.text
        assert len(seen_calls) == 1
        snap = gateway.snapshot()
        rec = snap["recent_requests"][0]
        assert rec["compacted"] is True
        assert rec["compaction_stage"] == "prune"
        # Finalized detail record synced to actual GPU prompt_tokens (2700).
        detail = gateway.get_compaction_detail(rec["id"])
        assert detail["compacted_tokens"] == 2700
        assert detail["saved_tokens"] == detail["original_tokens"] - 2700
        # Only the actually pruned tool group is labeled 'pruned' in before_outline.
        pruned_segs = [
            s for s in (detail["before_outline"] or {}).get("segments", [])
            if s.get("disposition") == "pruned"
        ]
        assert len(pruned_segs) == 1

    # 7) normalize_colabone_compaction_policy matches Go/Pydantic for integral floats.
    from common.public_api import normalize_colabone_compaction_policy
    from server.openai_compat import (
        COMPACTION_REPLAY_GUARD_NOTE,
        encode_compaction_content,
        prune_older_tool_outputs_with_stats,
        response_items_to_chat_messages,
    )
    from server.public_api import _compute_prune_fit_budget

    assert normalize_colabone_compaction_policy({"mode": "prune_only", "trigger_pct": 80.0}) == {
        "mode": "prune_only",
        "trigger_pct": 80,
    }
    assert normalize_colabone_compaction_policy({"mode": "auto", "trigger_pct": 80.5}) == {
        "mode": "auto",
        "trigger_pct": 75,
    }

    # 8) Multi-user /compact replay merges consecutive user items so strict GGUF Jinja templates
    #    always see alternating system -> user -> assistant -> user roles while keeping replay guard.
    replayed_alt, _ = response_items_to_chat_messages(
        [
            {"type": "message", "role": "user", "content": "Opening goal A"},
            {"type": "message", "role": "user", "content": "Follow-up constraint B"},
            {"type": "message", "role": "user", "content": "Recent directive C"},
            {
                "type": "compaction",
                "encrypted_content": encode_compaction_content("## Exact Next Step\n- Verify Jinja"),
            },
            {"type": "message", "role": "user", "content": "Proceed now"},
        ],
        "You are Codex.",
    )
    assert [m["role"] for m in replayed_alt] == ["system", "user", "assistant", "user"]
    assert "Opening goal A" in replayed_alt[1]["content"]
    assert "Follow-up constraint B" in replayed_alt[1]["content"]
    assert "Recent directive C" in replayed_alt[1]["content"]
    assert COMPACTION_REPLAY_GUARD_NOTE in replayed_alt[2]["content"]

    # 9) Exact pruned_group_indices leaves short untouched tool groups labeled 'kept',
    #    and truncate outline handles single-group + post-summary dispositions accurately.
    mixed_tool_msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "start"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "c_short", "type": "function", "function": {"name": "ls", "arguments": "{}"}}
            ],
        },
        {"role": "tool", "tool_call_id": "c_short", "content": "ok"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "c_huge", "type": "function", "function": {"name": "pytest", "arguments": "{}"}}
            ],
        },
        {"role": "tool", "tool_call_id": "c_huge", "content": "line\n" * 800},
        {"role": "user", "content": "latest question"},
    ]
    _, changed_m, pstats = prune_older_tool_outputs_with_stats(mixed_tool_msgs, None, 200)
    assert changed_m is True
    assert pstats["pruned_group_indices"] == [2]  # group 0=user, 1=short tool, 2=huge tool, 3=user
    exact_outline = build_compaction_before_outline(
        mixed_tool_msgs,
        pruned_tools=pstats["pruned_tools"],
        pruned_group_indices=pstats["pruned_group_indices"],
        stage="prune",
    )
    seg_by_idx = {s["index"]: s["disposition"] for s in exact_outline["segments"]}
    assert seg_by_idx[2] == "kept"  # short untouched tool group (g_idx=1 + system offset=1)
    assert seg_by_idx[3] == "pruned"  # huge pruned tool group (g_idx=2 + system offset=1)

    single_trunc = build_compaction_before_outline(
        [{"role": "user", "content": "giant single message " * 500}],
        stage="truncate",
    )
    assert single_trunc["segments"][0]["disposition"] == "truncated"
    post_sum_trunc = build_compaction_before_outline(
        [{"role": "user", "content": f"turn {i}"} for i in range(4)],
        summarized_groups_count=2,
        retained_groups_count=2,
        stage="truncate",
    )
    assert [s["disposition"] for s in post_sum_trunc["segments"]] == [
        "summarized",
        "summarized",
        "truncated",
        "kept",
    ]

    # 10) _compute_prune_fit_budget scales down properly under high real-token ratios (CJK/code)
    #     so reactive prune_only never accepts a pruned payload that still overflows real_ctx.
    fit_high_ratio = _compute_prune_fit_budget(
        4096, 1.2, 1200, est_prompt=2600, real_prompt=4680
    )
    # 4680 / 2600 = 1.8x -> (4096 - 512) / 1.8 = 1991 estimator tokens (<= 3584 real tokens).
    assert 1900 <= fit_high_ratio <= 2050
    assert int(fit_high_ratio * (4680 / 2600)) <= 4096 - 512

    # 11) Explicit /v1/responses/compact original_tokens uses calibrated conversation size,
    #     not inflated multi-chunk summarizer billing input_tokens.
    def compact_inflated_usage(request):
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "## Primary Goal & Constraints\n- Done"}}],
                "usage": {"prompt_tokens": 9999, "completion_tokens": 20, "total_tokens": 10019},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(compact_inflated_usage)
    with TestClient(create_colabone_public_app(gateway)) as client:
        cres = client.post(
            "/v1/responses/compact",
            json={
                "model": "test-model",
                "input": [{"type": "message", "role": "user", "content": "Short question about auth."}],
            },
            headers=AUTH,
        )
        assert cres.status_code == 200, cres.text
        c_rec = gateway.snapshot()["recent_requests"][0]
        assert c_rec["kind"] == "compact"
        assert c_rec["original_prompt_tokens"] < 500  # NOT 9999 summarizer billing tokens!

    # 12) High trigger_pct steps (80%, 85%, 90%) stay strictly monotonic (no dead zone at 76% default)
    #     while preserving learned KV-exhaustion extra_reserve tightening.
    from server.public_api import _compute_target_input_budget

    budgets = [
        _compute_target_input_budget(32768, trigger_pct=p)
        for p in (55, 60, 65, 70, 75, 80, 85, 90)
    ]
    assert budgets == sorted(budgets)
    assert len(set(budgets)) == len(budgets)
    assert budgets[4] == 24576  # 75% unchanged
    assert budgets[5] == 26214  # 80%
    assert budgets[6] == 27852  # 85%
    assert budgets[7] == 29491  # 90%
    assert _compute_target_input_budget(32768, extra_reserve=4096, trigger_pct=90) < budgets[4]

    # 13) Mid-stream developer/system items between consecutive user items still fold into a single
    #     user turn so strict alternating GGUF Jinja templates never see adjacent user messages.
    replayed_mid_dev, _ = response_items_to_chat_messages(
        [
            {"type": "message", "role": "user", "content": "Goal 1"},
            {"type": "message", "role": "developer", "content": "Workspace rule"},
            {"type": "message", "role": "user", "content": "Goal 2"},
            {
                "type": "compaction",
                "encrypted_content": encode_compaction_content("## Exact Next Step\n- Continue"),
            },
            {"type": "message", "role": "user", "content": "Next action"},
        ],
        "System root.",
    )
    assert [m["role"] for m in replayed_mid_dev] == ["system", "user", "assistant", "user"]
    assert "Goal 1" in replayed_mid_dev[1]["content"]
    assert "Workspace rule" in replayed_mid_dev[1]["content"]
    assert "Goal 2" in replayed_mid_dev[1]["content"]


def test_reasoning_none_strips_chat_template_kwargs_on_upstream_rejection(gateway):
    """When an inference engine rejects injected chat_template_kwargs (400/422), retry cleanly once."""
    seen_bodies: list[dict] = []

    def upstream(request):
        body = json.loads(request.content)
        seen_bodies.append(body)
        if "chat_template_kwargs" in body:
            status = 422 if body.get("stream") else 400
            return httpx.Response(
                status,
                json={"error": {"message": "unknown field: chat_template_kwargs"}},
            )
        if body.get("reasoning_effort") == "high":
            return httpx.Response(
                400,
                json={"error": {"message": "synthetic bad request"}},
            )
        if body.get("stream"):
            return httpx.Response(
                200,
                text=(
                    'data: {"id":"cmpl-1","object":"chat.completion.chunk","model":"test-model",'
                    '"choices":[{"index":0,"delta":{"role":"assistant","content":"Fast!"},"finish_reason":null}]}\n\n'
                    'data: {"id":"cmpl-1","object":"chat.completion.chunk","model":"test-model",'
                    '"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],'
                    '"usage":{"prompt_tokens":10,"completion_tokens":2,"total_tokens":12}}\n\n'
                    "data: [DONE]\n\n"
                ),
            )
        return httpx.Response(
            200,
            json={
                "id": "cmpl-2",
                "object": "chat.completion",
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Fast!"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
            },
        )

    gateway.update_reasoning_policy({"default_effort": "auto", "override_client": False})
    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    with TestClient(create_colabone_public_app(gateway)) as client:
        # 1. Non-streaming chat with colabone/auto + reasoning_effort=none retries without chat_template_kwargs.
        r1 = client.post(
            "/v1/chat/completions",
            json=chat(model="colabone/auto", reasoning_effort="none", stream=False),
            headers=AUTH,
        )
        assert r1.status_code == 200, r1.text
        assert len(seen_bodies) == 2
        assert seen_bodies[0]["chat_template_kwargs"] == {"enable_thinking": False}
        assert "chat_template_kwargs" not in seen_bodies[1]
        assert seen_bodies[1]["reasoning_effort"] == "none"

        # 2. Streaming chat with colabone/auto + reasoning_effort=none retries cleanly.
        r2 = client.post(
            "/v1/chat/completions",
            json=chat(model="colabone/auto", reasoning_effort="none", stream=True),
            headers=AUTH,
        )
        assert r2.status_code == 200, r2.text
        assert "Fast!" in r2.text
        assert len(seen_bodies) == 4
        assert "chat_template_kwargs" not in seen_bodies[3]
        assert seen_bodies[3]["reasoning_effort"] == "none"

        # 3. Non-streaming responses with colabone/auto + effort=none retries cleanly.
        r3 = client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "input": "hi",
                "reasoning": {"effort": "none"},
                "stream": False,
            },
            headers=AUTH,
        )
        assert r3.status_code == 200, r3.text
        assert len(seen_bodies) == 6
        assert "chat_template_kwargs" not in seen_bodies[5]
        assert seen_bodies[5]["reasoning_effort"] == "none"

        # 4. Streaming responses with colabone/auto + effort=none retries cleanly.
        r4 = client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "input": "hi",
                "reasoning": {"effort": "none"},
                "stream": True,
            },
            headers=AUTH,
        )
        assert r4.status_code == 200, r4.text
        evs = parse_sse_events(r4.text)
        assert evs[-1][0] == "response.completed"
        assert len(seen_bodies) == 8
        assert "chat_template_kwargs" not in seen_bodies[7]
        assert seen_bodies[7]["reasoning_effort"] == "none"

        # 5. Genuine 400 without chat_template_kwargs does NOT spuriously retry.
        r5 = client.post(
            "/v1/chat/completions",
            json=chat(model="colabone/auto", reasoning_effort="high", stream=False),
            headers=AUTH,
        )
        assert r5.status_code != 200
        assert len(seen_bodies) == 9


def test_models_endpoint_unloaded_long_id_and_tunnel_probe_compat(gateway, spec, monkeypatch):
    """Unloaded state returns empty lists; 120-char IDs stay bounded and pass tunnel.probe()."""
    import server.tunnel as tunnel_mod

    runtime = gateway.runtime
    with TestClient(create_colabone_public_app(gateway)) as client:
        # Unloaded model state returns empty data and models lists, and 404 on colabone/auto detail.
        prev_loaded = runtime.loaded
        runtime.loaded = None
        empty_resp = client.get("/v1/models", headers=AUTH)
        assert empty_resp.status_code == 200
        assert empty_resp.json() == {"object": "list", "data": [], "models": []}
        assert client.get("/v1/models/colabone/auto", headers=AUTH).status_code == 404
        runtime.loaded = prev_loaded

        # Max-length 120-char custom API ID + 110-char display name stays cleanly bounded and passes probe.
        long_api_id = "colabone/" + ("q" * 111)
        assert len(long_api_id) == 120
        long_spec = spec.model_copy(
            update={
                "id": "long-model-internal",
                "api_id": long_api_id,
                "name": "VeryLongModelDisplayName-" + ("X" * 95),
            }
        )
        runtime.models[long_spec.id] = long_spec
        runtime.loaded = long_spec.id
        runtime.active_options = {"context_length": 32768}
        gateway.update_compaction_policy({"mode": "auto", "trigger_pct": 80})

        resp = client.get("/v1/models", headers=AUTH)
        assert resp.status_code == 200
        assert len(resp.content) < 8192
        body = resp.json()
        assert body["data"][0]["id"] == long_api_id
        assert body["data"][1]["id"] == "colabone/auto"
        assert body["data"][1]["alias_of"] == long_api_id
        assert len(body["models"][0]["display_name"]) <= 80
        # 80% trigger -> 75% Codex stagger = 24576
        assert body["models"][0]["auto_compact_token_limit"] == 24576
        assert body["models"][1]["auto_compact_token_limit"] == 24576

        # Mixed-case COLABONE/AUTO detail resolves cleanly to canonical colabone/auto card.
        mixed = client.get("/v1/models/COLABONE/AUTO", headers=AUTH)
        assert mixed.status_code == 200
        assert mixed.json()["id"] == "colabone/auto"
        assert mixed.json()["alias_of"] == long_api_id

        # Real /v1/models payload passes ColabOneTunnel.probe() cleanly.
        health_bytes = client.get("/health").content
        models_bytes = resp.content

        class _FakeResp:
            def __init__(self, status_code: int, raw: bytes):
                self.status_code = status_code
                self._raw = raw

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_content(self, n):
                for idx in range(0, len(self._raw), n):
                    yield self._raw[idx : idx + n]

        class _FakeSession:
            def __init__(self):
                self.trust_env = True

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def get(self, url, **kwargs):
                if url.endswith("/health"):
                    return _FakeResp(200, health_bytes)
                if kwargs.get("headers"):
                    return _FakeResp(200, models_bytes)
                return _FakeResp(401, b"{}")

        monkeypatch.setattr(tunnel_mod, "public_addresses", lambda _origin: None)
        monkeypatch.setattr(tunnel_mod.requests, "Session", _FakeSession)
        assert gateway.tunnel.probe("https://api.example.com") is True


def test_public_api_reasoning_policy_fallback_override_and_codex_metadata(gateway):
    from common.public_api import (
        ColabOneReasoningPolicy,
        normalize_colabone_reasoning_policy,
    )

    # 1. Shared schema validation & normalization.
    assert normalize_colabone_reasoning_policy(None) == {
        "default_effort": "high",
        "override_client": True,
    }
    assert normalize_colabone_reasoning_policy(
        {"default_effort": " LOW ", "override_client": False}
    ) == {"default_effort": "low", "override_client": False}
    assert normalize_colabone_reasoning_policy(
        {"default_effort": "invalid effort!", "override_client": "yes"}
    ) == {"default_effort": "high", "override_client": True}

    ok_pol = ColabOneReasoningPolicy.model_validate(
        {"default_effort": " LOW ", "override_client": True}
    )
    assert ok_pol.model_dump() == {"default_effort": "low", "override_client": True}
    for bad in (
        {"default_effort": "", "override_client": False},
        {"default_effort": "101", "override_client": False},
        {"default_effort": 123, "override_client": False},
        {"default_effort": "bad value!", "override_client": False},
        {"default_effort": "medium", "override_client": "true"},
        {"default_effort": "medium", "override_client": 1},
        {"default_effort": "medium", "extra": 1},
    ):
        with pytest.raises(Exception):
            ColabOneReasoningPolicy.model_validate(bad)

    seen_bodies: list[dict] = []
    reject_template_kwargs = {"enabled": False}

    def upstream(request):
        body = json.loads(request.content)
        seen_bodies.append(body)
        if reject_template_kwargs["enabled"] and "chat_template_kwargs" in body:
            return httpx.Response(
                400,
                json={"error": {"message": "unsupported field: chat_template_kwargs"}},
            )
        return httpx.Response(
            200,
            json={
                "id": "cmpl-rp",
                "object": "chat.completion",
                "model": body.get("model", "test-model"),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "OK"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 4, "total_tokens": 24},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    ctrl_auth = {"Authorization": "Bearer private-control-key-at-least-32-long"}
    with (
        TestClient(create_colabone_public_app(gateway)) as public_client,
        TestClient(
            create_colabone_app(gateway.runtime, "private-control-key-at-least-32-long")
        ) as control_client,
    ):
        # 2. Default policy is high / force-override; /v1/models advertises Codex Desktop & cross-gateway fields.
        assert gateway.snapshot()["reasoning_policy"] == {
            "default_effort": "high",
            "override_client": True,
        }
        m_default = public_client.get("/v1/models", headers=AUTH).json()
        auto_card = m_default["data"][1]
        assert auto_card["id"] == "colabone/auto"
        assert auto_card["root"] == auto_card["alias_of"]
        assert auto_card["reasoning"] is True
        assert auto_card["thinking"] is True
        assert auto_card["default_reasoning_level"] == "high"
        assert auto_card["reasoning_effort"] == "high"
        assert auto_card["supported_reasoning_efforts"] == [
            "none",
            "low",
            "medium",
            "high",
            "xhigh",
        ]
        assert auto_card["supports_reasoning_effort_updates"] is True
        assert auto_card["supports_reasoning_summary_parameter"] is True
        assert auto_card["effective_context_window_percent"] == 95
        assert auto_card["capabilities"]["thinking"] is True
        assert "include_reasoning" in auto_card["supported_parameters"]
        codex_auto = m_default["models"][1]
        assert codex_auto["slug"] == "colabone/auto"
        assert codex_auto["default_reasoning_level"] == "high"
        assert codex_auto["supports_reasoning_effort_updates"] is True
        assert codex_auto["supports_reasoning_summary_parameter"] is True
        assert codex_auto["effective_context_window_percent"] == 95

        # Default high/override policy forces high even when client omits or passes none.
        r_default = public_client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "input": "default forced high",
                "reasoning": {"effort": "none"},
                "stream": False,
            },
            headers=AUTH,
        )
        assert r_default.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "high"
        assert "chat_template_kwargs" not in seen_bodies[-1]
        assert r_default.json()["reasoning"]["effort"] == "high"

        # Switching to auto leaves omitted reasoning_effort untouched and advertises medium fallback.
        r_auto = control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "auto", "override_client": False},
            headers=ctrl_auth,
        )
        assert r_auto.status_code == 200
        m_auto = public_client.get("/v1/models", headers=AUTH).json()
        assert m_auto["data"][1]["default_reasoning_level"] == "medium"
        assert m_auto["models"][1]["default_reasoning_level"] == "medium"
        r0 = public_client.post(
            "/v1/responses",
            json={"model": "colabone/auto", "input": "hi", "stream": False},
            headers=AUTH,
        )
        assert r0.status_code == 200
        assert "reasoning_effort" not in seen_bodies[-1]
        assert r0.json()["reasoning"]["effort"] is None

        # 3. Control API updates policy live to high (fallback mode): applies when omitted, respects explicit client.
        r_set = control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "high", "override_client": False},
            headers=ctrl_auth,
        )
        assert r_set.status_code == 200
        assert r_set.json()["reasoning_policy"] == {
            "default_effort": "high",
            "override_client": False,
        }
        # /v1/models reflects live default_reasoning_level="high".
        m_high = public_client.get("/v1/models", headers=AUTH).json()
        assert m_high["data"][1]["default_reasoning_level"] == "high"
        assert m_high["models"][1]["default_reasoning_level"] == "high"

        # Omitted reasoning on /v1/responses -> injects high and echoes effort="high".
        r1 = public_client.post(
            "/v1/responses",
            json={"model": "colabone/auto", "input": "solve hard problem", "stream": False},
            headers=AUTH,
        )
        assert r1.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "high"
        assert r1.json()["reasoning"]["effort"] == "high"

        # Omitted reasoning on /v1/chat/completions -> injects high.
        r2 = public_client.post(
            "/v1/chat/completions",
            json=chat(model="colabone/auto"),
            headers=AUTH,
        )
        assert r2.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "high"

        # Explicit client reasoning="low" is preserved when override_client=False.
        r3 = public_client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "input": "quick answer",
                "reasoning": {"effort": "low"},
                "stream": False,
            },
            headers=AUTH,
        )
        assert r3.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "low"
        assert r3.json()["reasoning"]["effort"] == "low"

        # 4. Force override=True with default_effort="high" overrides explicit client "none" and clears enable_thinking=False.
        r_set2 = control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "high", "override_client": True},
            headers=ctrl_auth,
        )
        assert r_set2.status_code == 200
        r4 = public_client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "input": "forced high",
                "reasoning": {"effort": "none"},
                "stream": False,
            },
            headers=AUTH,
        )
        assert r4.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "high"
        assert "chat_template_kwargs" not in seen_bodies[-1]
        assert r4.json()["reasoning"]["effort"] == "high"

        r5 = public_client.post(
            "/v1/chat/completions",
            json=chat(model="colabone/auto", reasoning_effort="none"),
            headers=AUTH,
        )
        assert r5.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "high"
        assert "chat_template_kwargs" not in seen_bodies[-1]

        # 5. Force override=True with default_effort="none" injects enable_thinking=False and retries cleanly if rejected.
        r_set3 = control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "none", "override_client": True},
            headers=ctrl_auth,
        )
        assert r_set3.status_code == 200
        reject_template_kwargs["enabled"] = True
        before_count = len(seen_bodies)
        r6 = public_client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "input": "forced none",
                "reasoning": {"effort": "high"},
                "stream": False,
            },
            headers=AUTH,
        )
        assert r6.status_code == 200
        assert len(seen_bodies) == before_count + 2
        assert seen_bodies[-2]["reasoning_effort"] == "none"
        assert seen_bodies[-2]["chat_template_kwargs"] == {"enable_thinking": False}
        assert seen_bodies[-1]["reasoning_effort"] == "none"
        assert "chat_template_kwargs" not in seen_bodies[-1]
        assert r6.json()["reasoning"]["effort"] == "none"

        # 6. Nested `reasoning: {"effort": ...}` on /v1/chat/completions is respected in fallback mode
        #    and overridden in force-override mode.
        reject_template_kwargs["enabled"] = False
        control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "high", "override_client": False},
            headers=ctrl_auth,
        )
        r7 = public_client.post(
            "/v1/chat/completions",
            json={**chat(model="colabone/auto"), "reasoning": {"effort": "low"}},
            headers=AUTH,
        )
        assert r7.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "low"

        control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "medium", "override_client": True},
            headers=ctrl_auth,
        )
        r8 = public_client.post(
            "/v1/chat/completions",
            json={**chat(model="colabone/auto"), "reasoning": {"effort": "none"}},
            headers=AUTH,
        )
        assert r8.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "medium"
        assert "chat_template_kwargs" not in seen_bodies[-1]

        # 7. Streaming /v1/responses echoes the gateway-injected effort in SSE lifecycle events.
        def stream_upstream(request):
            body = json.loads(request.content)
            seen_bodies.append(body)
            return httpx.Response(
                200,
                text=(
                    'data: {"id":"cmpl-s","model":"test-model","choices":[{"delta":{"content":"Hi"}}]}\n\n'
                    'data: {"id":"cmpl-s","model":"test-model","choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":2,"total_tokens":12}}\n\n'
                    "data: [DONE]\n\n"
                ),
            )

        gateway.runtime.chat_transport = httpx.MockTransport(stream_upstream)
        r9 = public_client.post(
            "/v1/responses",
            json={"model": "colabone/auto", "input": "stream test", "stream": True},
            headers=AUTH,
        )
        assert r9.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "medium"
        sse = parse_sse_events(r9.text)
        created = next(payload for ev, payload in sse if ev == "response.created")
        completed = next(payload for ev, payload in sse if ev == "response.completed")
        assert created["response"]["reasoning"]["effort"] == "medium"
        assert completed["response"]["reasoning"]["effort"] == "medium"


def test_public_api_adaptive_reasoning_profiles_and_manual_effort(gateway, tmp_path):
    from common.models import ModelFile, ModelSpec
    from common.public_api import (
        ColabOneReasoningPolicy,
        adapt_colabone_reasoning_effort,
        colabone_is_high_reasoning_effort,
        resolve_colabone_reasoning_profile,
    )
    from server.public_api import _compute_target_input_budget

    # 1. Extended presets, 1..100 numeric, 0->none, and custom token validation.
    assert ColabOneReasoningPolicy.model_validate(
        {"default_effort": 85, "override_client": True}
    ).model_dump() == {"default_effort": "85", "override_client": True}
    assert ColabOneReasoningPolicy.model_validate(
        {"default_effort": "0", "override_client": False}
    ).model_dump() == {"default_effort": "none", "override_client": False}
    assert ColabOneReasoningPolicy.model_validate(
        {"default_effort": "MAX", "override_client": True}
    ).model_dump() == {"default_effort": "max", "override_client": True}
    assert ColabOneReasoningPolicy.model_validate(
        {"default_effort": "think_hard", "override_client": True}
    ).model_dump() == {"default_effort": "think_hard", "override_client": True}
    assert colabone_is_high_reasoning_effort("85") is True
    assert colabone_is_high_reasoning_effort("50") is False
    assert _compute_target_input_budget(131072, reasoning_effort="85") < _compute_target_input_budget(131072, reasoning_effort="50")

    # 2. Adaptive profile & chat template introspection.
    v41_profile = resolve_colabone_reasoning_profile(
        model_id="deepseek-v4.1-flash-1214",
        name="DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        repo="AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
    )
    assert v41_profile["mode"] == "numeric"
    assert v41_profile["supports_numeric"] is True
    assert v41_profile["rejects_medium"] is True
    # Medium is safely mapped to integer 62 and never passed as "medium" to DeepSeek-V4.1.
    adapted_med = adapt_colabone_reasoning_effort("medium", v41_profile)
    assert adapted_med["upstream_effort"] == "high"
    assert adapted_med["template_kwargs"] == {
        "enable_thinking": True,
        "reasoning_effort": 62,
    }
    adapted_85 = adapt_colabone_reasoning_effort("85", v41_profile)
    assert adapted_85["upstream_effort"] == "high"
    assert adapted_85["template_kwargs"] == {
        "enable_thinking": True,
        "reasoning_effort": 85,
    }
    adapted_max = adapt_colabone_reasoning_effort("max", v41_profile)
    assert adapted_max["upstream_effort"] == "max"
    assert adapted_max["template_kwargs"] == {
        "enable_thinking": True,
        "reasoning_effort": 100,
    }

    # Live chat_template.jinja detection for unknown future model.
    custom_tpl_profile = resolve_colabone_reasoning_profile(
        model_id="future-model-9b",
        name="Future-Model-9B",
        chat_template="{% if reasoning_effort is integer and reasoning_effort <= 100 %}<think>{% endif %}{% if enable_thinking == false %}{% endif %}",
    )
    assert custom_tpl_profile["mode"] == "numeric"
    assert custom_tpl_profile["source"] == "chat_template"

    # GPT-OSS does not support "none"; maps cleanly to "low".
    gpt_oss_profile = resolve_colabone_reasoning_profile(
        model_id="gpt-oss-120b",
        name="GPT-OSS 120B",
        repo="openai/gpt-oss-120b",
    )
    assert gpt_oss_profile["mode"] == "multi_tier"
    assert gpt_oss_profile["supports_disable"] is False
    assert adapt_colabone_reasoning_effort("none", gpt_oss_profile)["upstream_effort"] == "low"

    # 3. End-to-end gateway test with DeepSeek-V4.1-Flash loaded.
    ds_model = ModelSpec(
        id="deepseek-v4-1-flash-uncensored",
        name="DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
        files=[
            ModelFile(
                repo="AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF",
                revision="a" * 40,
                path="DeepSeek-V4.1-Flash-1214-DSpark.gguf",
                size=1024,
                sha256="b" * 64,
            )
        ],
        context_length=65536,
    )
    with gateway.runtime.lock:
        gateway.runtime.models[ds_model.id] = ds_model
        gateway.runtime.loaded = ds_model.id

    seen_bodies: list[dict] = []
    reject_custom_effort = {"enabled": False}

    def upstream(request):
        body = json.loads(request.content)
        seen_bodies.append(body)
        if reject_custom_effort["enabled"] and body.get("reasoning_effort") not in (
            "none",
            "minimal",
            "low",
            "medium",
            "high",
        ):
            return httpx.Response(
                400,
                json={"error": {"message": "unsupported reasoning_effort"}},
            )
        return httpx.Response(
            200,
            json={
                "id": "cmpl-adapt",
                "object": "chat.completion",
                "model": body.get("model", ds_model.id),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "OK"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 4, "total_tokens": 24},
            },
        )

    gateway.runtime.chat_transport = httpx.MockTransport(upstream)
    ctrl_auth = {"Authorization": "Bearer private-control-key-at-least-32-long"}
    with (
        TestClient(create_colabone_public_app(gateway)) as public_client,
        TestClient(
            create_colabone_app(gateway.runtime, "private-control-key-at-least-32-long")
        ) as control_client,
    ):
        snap = gateway.snapshot()
        assert snap["reasoning_profile"]["family"] == "deepseek-v4.1"
        assert snap["reasoning_profile"]["mode"] == "numeric"

        # /v1/models advertises DeepSeek-V4.1 adaptive supported efforts (Codex-safe without medium) & full profile.
        models_resp = public_client.get("/v1/models", headers=AUTH).json()
        assert models_resp["data"][0]["reasoning_profile"]["family"] == "deepseek-v4.1"
        assert models_resp["data"][0]["supported_reasoning_efforts"] == [
            "none",
            "low",
            "high",
            "xhigh",
        ]
        assert "max" in models_resp["data"][0]["reasoning_profile"]["supported_efforts"]
        assert models_resp["data"][0]["reasoning_profile"]["supports_numeric"] is True

        # Manual numeric effort "85" via control API -> injects chat_template_kwargs.reasoning_effort = 85.
        r_set = control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "85", "override_client": True},
            headers=ctrl_auth,
        )
        assert r_set.status_code == 200
        assert r_set.json()["reasoning_policy"] == {
            "default_effort": "85",
            "override_client": True,
        }
        r_num = public_client.post(
            "/v1/chat/completions",
            json=chat(model="colabone/auto"),
            headers=AUTH,
        )
        assert r_num.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "high"
        assert seen_bodies[-1]["chat_template_kwargs"] == {
            "enable_thinking": True,
            "reasoning_effort": 85,
        }

        # Auto mode with client sending integer reasoning_effort: 62 directly -> preserved as integer 62!
        control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "auto", "override_client": False},
            headers=ctrl_auth,
        )
        r_client_int = public_client.post(
            "/v1/chat/completions",
            json={**chat(model="colabone/auto"), "reasoning_effort": 62},
            headers=AUTH,
        )
        assert r_client_int.status_code == 200
        assert seen_bodies[-1]["chat_template_kwargs"] == {
            "enable_thinking": True,
            "reasoning_effort": 62,
        }

        # Auto mode with Codex client sending "medium" -> adapted to 62 so DeepSeek-V4.1 never 400s!
        r_client_med = public_client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "input": "hello",
                "reasoning": {"effort": "medium"},
                "stream": False,
            },
            headers=AUTH,
        )
        assert r_client_med.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "high"
        assert seen_bodies[-1]["chat_template_kwargs"] == {
            "enable_thinking": True,
            "reasoning_effort": 62,
        }

        # Custom effort token + upstream 400 rejection degrades cleanly on retry!
        control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "think_hard", "override_client": True},
            headers=ctrl_auth,
        )
        reject_custom_effort["enabled"] = True
        before_len = len(seen_bodies)
        r_custom_retry = public_client.post(
            "/v1/chat/completions",
            json=chat(model="colabone/auto"),
            headers=AUTH,
        )
        assert r_custom_retry.status_code == 200
        assert len(seen_bodies) > before_len + 1
        assert seen_bodies[-1]["reasoning_effort"] == "high"
        reject_custom_effort["enabled"] = False

        # 4. Self-review regression guards:
        # 4a. Forced override to "none" clears stale client numeric chat_template_kwargs.reasoning_effort.
        control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "none", "override_client": True},
            headers=ctrl_auth,
        )
        r_override_none = public_client.post(
            "/v1/chat/completions",
            json={**chat(model="colabone/auto"), "reasoning_effort": 85},
            headers=AUTH,
        )
        assert r_override_none.status_code == 200
        assert seen_bodies[-1]["reasoning_effort"] == "none"
        assert seen_bodies[-1]["chat_template_kwargs"] == {"enable_thinking": False}

        # 4b. /v1/models default_reasoning_level is ALWAYS a member of supported_reasoning_efforts
        #     (e.g. DeepSeek-V4.1 omits "medium", so "62" or "medium" snaps to "high").
        control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "62", "override_client": True},
            headers=ctrl_auth,
        )
        m_v41_62 = public_client.get("/v1/models", headers=AUTH).json()
        assert m_v41_62["data"][0]["default_reasoning_level"] in m_v41_62["data"][0]["supported_reasoning_efforts"]
        assert m_v41_62["data"][0]["default_reasoning_level"] == "high"

        # 4c. Underscore/hyphenated model IDs & non-numeric Jinja template with unrelated `| int`.
        assert resolve_colabone_reasoning_profile(model_id="deepseek-v4-1-flash")["family"] == "deepseek-v4.1"
        assert resolve_colabone_reasoning_profile(model_id="qwen3_30b_a3b")["mode"] == "binary"
        assert resolve_colabone_reasoning_profile(model_id="gpt_oss_120b")["family"] == "gpt-oss"
        assert resolve_colabone_reasoning_profile(model_id="llama3_70b_instruct")["mode"] == "none_native"
        multi_tpl = resolve_colabone_reasoning_profile(
            model_id="custom-multi",
            chat_template="{% set n = loop.index | int %}{% if reasoning_effort == 'low' %}L{% elif reasoning_effort == 'high' %}H{% endif %}{% if n < 100 %}{% endif %}",
        )
        assert multi_tpl["mode"] == "multi_tier"
        assert multi_tpl["supports_numeric"] is False

        # 4d. Binary model clears stale client numeric reasoning_effort from chat_template_kwargs
        #     and keeps /v1/models default_reasoning_level inside ["none", "high"].
        v32_model = ModelSpec(
            id="deepseek-v3-2-exp",
            name="DeepSeek-V3.2-Exp",
            files=[
                ModelFile(
                    repo="deepseek-ai/DeepSeek-V3.2-Exp",
                    revision="c" * 40,
                    path="DeepSeek-V3.2.gguf",
                    size=1024,
                    sha256="d" * 64,
                )
            ],
            context_length=65536,
        )
        with gateway.runtime.lock:
            gateway.runtime.models[v32_model.id] = v32_model
            gateway.runtime.loaded = v32_model.id
        control_client.post(
            "/api/v1/public-api/reasoning",
            json={"default_effort": "medium", "override_client": False},
            headers=ctrl_auth,
        )
        m_v32 = public_client.get("/v1/models", headers=AUTH).json()
        assert m_v32["data"][0]["supported_reasoning_efforts"] == ["none", "high"]
        assert m_v32["data"][0]["default_reasoning_level"] == "high"
        r_v32_int = public_client.post(
            "/v1/chat/completions",
            json={**chat(model="colabone/auto"), "reasoning_effort": 85},
            headers=AUTH,
        )
        assert r_v32_int.status_code == 200
        assert seen_bodies[-1]["chat_template_kwargs"] == {"enable_thinking": True}


def test_responses_tier2_codex_namespace_tool_search_additional_tools_and_reasoning_replay(
    gateway,
):
    from server.openai_compat import encode_reasoning_content

    seen_bodies: list[dict] = []

    def upstream(request):
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        seen_bodies.append(body)
        if body.get("stream"):
            return httpx.Response(
                200,
                text=(
                    'data: {"id":"cmpl-ns","model":"test-model","choices":[{"delta":{"reasoning_content":"Inspect binary first."}}]}\n\n'
                    'data: {"id":"cmpl-ns","model":"test-model","choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_open","type":"function","function":{"name":"mcp__rea__open_binary","arguments":"{\\"path\\":\\"/bin/ls\\"}"}}]}}]}\n\n'
                    'data: {"id":"cmpl-ns","model":"test-model","choices":[{"delta":{"tool_calls":[{"index":1,"id":"call_search","type":"function","function":{"name":"tool_search","arguments":"{\\"query\\":\\"decompile\\"}"}}]}}]}\n\n'
                    'data: {"id":"cmpl-ns","model":"test-model","choices":[{"delta":{},"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":80,"completion_tokens":20,"total_tokens":100}}\n\n'
                    "data: [DONE]\n\n"
                ),
            )
        return httpx.Response(
            200,
            json={
                "id": "cmpl-ns-sync",
                "model": "test-model",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "reasoning_content": "Need open_binary and tool_search.",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_bare_alias",
                                    "type": "function",
                                    "function": {
                                        "name": "open_binary",
                                        "arguments": '{"path":"/tmp/a"}',
                                    },
                                },
                                {
                                    "id": "call_ts_1",
                                    "type": "function",
                                    "function": {
                                        "name": "tool_search",
                                        "arguments": '{"query":"xrefs"}',
                                    },
                                },
                                {
                                    "id": "call_patch_1",
                                    "type": "function",
                                    "function": {
                                        "name": "apply_patch",
                                        "arguments": '{"input":"*** Begin Patch\\n*** End Patch"}',
                                    },
                                },
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {
                    "prompt_tokens": 90,
                    "completion_tokens": 25,
                    "total_tokens": 115,
                },
            },
        )

    gateway.runtime.active_llm_engine = {"id": "seppia", "name": "Seppia"}
    gateway.runtime.chat_transport = httpx.MockTransport(upstream)

    payload = {
        "model": "test-model",
        "include": ["reasoning.encrypted_content"],
        "tools": [
            {
                "type": "tool_search",
                "execution": "client",
                "description": "Search deferred tools",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            },
            {
                "type": "namespace",
                "name": "mcp__rea",
                "description": "Reverse engineering tools",
                "tools": [
                    {
                        "type": "function",
                        "name": "open_binary",
                        "description": "Open a binary file",
                        "parameters": {
                            "type": "object",
                            "properties": {"path": {"type": "string"}},
                            "required": ["path"],
                        },
                    }
                ],
            },
            {
                "type": "custom",
                "name": "apply_patch",
                "description": "Apply a freeform patch",
                "format": {"type": "grammar", "syntax": "lark", "definition": "start: /.+/"},
            },
        ],
        "additional_tools": [
            {
                "type": "function",
                "name": "exec_command",
                "description": "Run shell command",
                "parameters": {
                    "type": "object",
                    "properties": {"cmd": {"type": "string"}},
                    "required": ["cmd"],
                },
            }
        ],
        "input": [
            {"role": "user", "content": "Analyze /bin/ls"},
            {
                "type": "reasoning",
                "summary": [{"type": "summary_text", "text": "Look up deferred tools."}],
                "encrypted_content": encode_reasoning_content(
                    "First search for list_procedures in mcp__rea."
                ),
            },
            {
                "type": "tool_search_call",
                "call_id": "ts_0",
                "execution": "client",
                "arguments": {"query": "list_procedures"},
            },
            {
                "type": "tool_search_output",
                "call_id": "ts_0",
                "execution": "client",
                "status": "completed",
                "tools": [
                    {
                        "type": "namespace",
                        "name": "mcp__rea",
                        "tools": [
                            {
                                "type": "function",
                                "name": "list_procedures",
                                "description": "List procedures in binary",
                                "parameters": {"type": "object", "properties": {}},
                            }
                        ],
                    }
                ],
            },
            {
                "type": "additional_tools",
                "tools": [
                    {
                        "type": "function",
                        "name": "read_memory",
                        "description": "Read memory region",
                        "parameters": {"type": "object", "properties": {}},
                    }
                ],
            },
            {
                "type": "agent_message",
                "content": "Proceeding with inspection.",
            },
        ],
    }

    with TestClient(create_colabone_public_app(gateway)) as client:
        r_sync = client.post("/v1/responses", json=payload, headers=AUTH)
        assert r_sync.status_code == 200
        body_sent = seen_bodies[-1]
        tool_names = [t["function"]["name"] for t in body_sent["tools"]]
        assert "tool_search" in tool_names
        assert "mcp__rea.open_binary" in tool_names
        assert "mcp__rea.list_procedures" in tool_names
        assert "apply_patch" in tool_names
        assert "exec_command" in tool_names
        assert "read_memory" in tool_names

        # Reasoning replay must attach reasoning_content to the paired assistant turn.
        assistant_turns = [m for m in body_sent["messages"] if m.get("role") == "assistant"]
        assert any(
            "First search for list_procedures" in str(m.get("reasoning_content") or "")
            for m in assistant_turns
        )
        # tool_search_output must be rendered into a tool message with discovered tools.
        tool_turns = [m for m in body_sent["messages"] if m.get("role") == "tool"]
        assert len(tool_turns) == 1
        assert tool_turns[0]["tool_call_id"] == "ts_0"
        assert "list_procedures" in tool_turns[0]["content"]

        # Response items preserve namespace, tool_search_call, custom_tool_call, and encrypted_content.
        out = r_sync.json()["output"]
        reasoning_item = next(it for it in out if it["type"] == "reasoning")
        assert reasoning_item["encrypted_content"].startswith("colabone.r1:")
        assert reasoning_item["content"][0]["text"] == "Need open_binary and tool_search."
        fn_item = next(it for it in out if it["type"] == "function_call")
        assert fn_item["namespace"] == "mcp__rea"
        assert fn_item["name"] == "open_binary"
        ts_item = next(it for it in out if it["type"] == "tool_search_call")
        assert ts_item["execution"] == "client"
        assert ts_item["arguments"] == {"query": "xrefs"}
        custom_item = next(it for it in out if it["type"] == "custom_tool_call")
        assert custom_item["name"] == "apply_patch"
        assert "*** Begin Patch" in custom_item["input"]

        # Streaming mode emits tool_search_call and namespaced function_call cleanly.
        r_stream = client.post(
            "/v1/responses", json={**payload, "stream": True}, headers=AUTH
        )
        assert r_stream.status_code == 200
        sse = parse_sse_events(r_stream.text)
        completed = next(p for ev, p in sse if ev == "response.completed")
        s_out = completed["response"]["output"]
        s_fn = next(it for it in s_out if it["type"] == "function_call")
        assert s_fn["namespace"] == "mcp__rea"
        assert s_fn["name"] == "open_binary"
        s_ts = next(it for it in s_out if it["type"] == "tool_search_call")
        assert s_ts["execution"] == "client"
        assert s_ts["arguments"] == {"query": "decompile"}


def test_responses_tier1_strata_native_fast_path_and_transparent_fallback(gateway):
    seen_paths: list[str] = []
    seen_payloads: list[dict] = []
    mode = {"behavior": "native"}

    def upstream(request):
        seen_paths.append(request.url.path)
        body = json.loads(request.content)
        seen_payloads.append(body)

        if request.url.path == "/v1/responses":
            if mode["behavior"] == "404":
                return httpx.Response(404, json={"error": {"message": "Not Found"}})
            if mode["behavior"] == "overflow":
                mode["behavior"] = "native"
                return httpx.Response(
                    400,
                    json={
                        "error": {
                            "type": "exceed_context_size_error",
                            "message": "request (4000 tokens) exceeds the available context size (1024 tokens)",
                            "n_prompt_tokens": 4000,
                            "n_ctx": 1024,
                        }
                    },
                )
            if body.get("stream"):
                return httpx.Response(
                    200,
                    text=(
                        'event: response.created\ndata: {"type":"response.created","response":{"id":"resp_strata_s1","object":"response","status":"in_progress","model":"test-model","output":[]}}\n\n'
                        'event: response.output_item.done\ndata: {"type":"response.output_item.done","output_index":0,"item":{"id":"fc_1","type":"function_call","status":"completed","call_id":"call_1","namespace":"mcp__rea","name":"open_binary","arguments":"{\\"path\\":\\"/a\\"}"}}\n\n'
                        'event: response.completed\ndata: {"type":"response.completed","response":{"id":"resp_strata_s1","object":"response","status":"completed","model":"test-model","output":[{"id":"fc_1","type":"function_call","status":"completed","call_id":"call_1","namespace":"mcp__rea","name":"open_binary","arguments":"{\\"path\\":\\"/a\\"}"}],"usage":{"input_tokens":50,"output_tokens":12,"total_tokens":62}}}\n\n'
                    ),
                )
            return httpx.Response(
                200,
                json={
                    "id": "resp_strata_1",
                    "object": "response",
                    "status": "completed",
                    "model": "test-model",
                    "output": [
                        {
                            "id": "msg_1",
                            "type": "message",
                            "status": "completed",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": "Strata native OK"}],
                        }
                    ],
                    "usage": {"input_tokens": 20, "output_tokens": 5, "total_tokens": 25},
                },
            )

        # Tier 2 fallback or compaction summarization hits /v1/chat/completions
        return httpx.Response(
            200,
            json={
                "id": "cmpl-fallback",
                "model": "test-model",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Tier2 fallback OK"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 18, "completion_tokens": 6, "total_tokens": 24},
            },
        )

    gateway.runtime.active_llm_engine = {"id": "strata", "name": "Strata"}
    gateway.runtime.chat_transport = httpx.MockTransport(upstream)

    with TestClient(create_colabone_public_app(gateway)) as client:
        # 1. Native non-streaming forwards namespace/tool_search untouched and stores response.
        r1 = client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "input": "hello native",
                "tools": [
                    {
                        "type": "namespace",
                        "name": "mcp__rea",
                        "tools": [{"type": "function", "name": "open_binary", "parameters": {"type": "object"}}],
                    }
                ],
            },
            headers=AUTH,
        )
        assert r1.status_code == 200
        assert seen_paths[-1] == "/v1/responses"
        assert seen_payloads[-1]["model"] == "test-model"
        assert seen_payloads[-1]["tools"][0]["type"] == "namespace"
        data1 = r1.json()
        assert data1["id"] == "resp_strata_1"
        assert data1["model"] == "test-model"
        assert client.get("/v1/responses/resp_strata_1", headers=AUTH).status_code == 200

        # 2. Chaining previous_response_id expands history into native input automatically.
        r2 = client.post(
            "/v1/responses",
            json={
                "model": "colabone/auto",
                "previous_response_id": "resp_strata_1",
                "input": "follow up",
                "stream": True,
            },
            headers=AUTH,
        )
        assert r2.status_code == 200
        assert seen_paths[-1] == "/v1/responses"
        assert "previous_response_id" not in seen_payloads[-1]
        assert len(seen_payloads[-1]["input"]) >= 3
        sse = parse_sse_events(r2.text)
        completed = next(p for ev, p in sse if ev == "response.completed")
        assert completed["response"]["output"][0]["namespace"] == "mcp__rea"

        # 3. Context overflow on native /v1/responses compacts and transparently falls back to Tier 2.
        mode["behavior"] = "overflow"
        long_input = [
            {"role": "user", "content": f"turn {i}: " + ("x" * 200)}
            for i in range(8)
        ]
        r3 = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": long_input},
            headers=AUTH,
        )
        assert r3.status_code == 200
        assert seen_paths[-1] == "/v1/chat/completions"
        assert "Tier2 fallback OK" in json.dumps(r3.json())

        # 4. 404 on native /v1/responses marks dialect unsupported and falls back cleanly.
        mode["behavior"] = "404"
        r4 = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": "after 404"},
            headers=AUTH,
        )
        assert r4.status_code == 200
        assert seen_paths[-2:] == ["/v1/responses", "/v1/chat/completions"]
        # Subsequent request skips /v1/responses directly until engine changes.
        r5 = client.post(
            "/v1/responses",
            json={"model": "test-model", "input": "cached fallback"},
            headers=AUTH,
        )
        assert r5.status_code == 200
        assert seen_paths[-1] == "/v1/chat/completions"


def test_anthropic_messages_api_tier2_tier1_streaming_tools_and_count_tokens(gateway):
    seen_requests: list[tuple[str, dict]] = []

    def upstream(request):
        body = json.loads(request.content)
        seen_requests.append((request.url.path, body))
        if request.url.path == "/v1/messages/count_tokens":
            return httpx.Response(200, json={"input_tokens": 123})
        if request.url.path == "/v1/messages":
            if body.get("stream"):
                return httpx.Response(
                    200,
                    text=(
                        'event: message_start\ndata: {"type":"message_start","message":{"id":"msg_strata_s","type":"message","role":"assistant","model":"test-model","content":[],"stop_reason":null,"usage":{"input_tokens":30,"output_tokens":0}}}\n\n'
                        'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}\n\n'
                        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Strata Claude OK"}}\n\n'
                        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n'
                        'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn","stop_sequence":null},"usage":{"output_tokens":4}}\n\n'
                        'event: message_stop\ndata: {"type":"message_stop"}\n\n'
                    ),
                )
            return httpx.Response(
                200,
                json={
                    "id": "msg_strata_1",
                    "type": "message",
                    "role": "assistant",
                    "model": "test-model",
                    "content": [{"type": "text", "text": "Strata native anthropic"}],
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 22, "output_tokens": 5},
                },
            )
        # Tier 2 /v1/chat/completions
        if body.get("stream"):
            return httpx.Response(
                200,
                text=(
                    'data: {"id":"cmpl-a","model":"test-model","choices":[{"delta":{"reasoning_content":"Check file"}}]}\n\n'
                    'data: {"id":"cmpl-a","model":"test-model","choices":[{"delta":{"content":"Reading now."}}]}\n\n'
                    'data: {"id":"cmpl-a","model":"test-model","choices":[{"delta":{"tool_calls":[{"index":0,"id":"toolu_1","type":"function","function":{"name":"read_file","arguments":"{\\"path\\":\\"a.py\\"}"}}]}}]}\n\n'
                    'data: {"id":"cmpl-a","model":"test-model","choices":[{"delta":{},"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":44,"completion_tokens":16,"total_tokens":60}}\n\n'
                    "data: [DONE]\n\n"
                ),
            )
        return httpx.Response(
            200,
            json={
                "id": "cmpl-a-sync",
                "model": "test-model",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "reasoning_content": "Let us call read_file.",
                            "content": "Calling tool.",
                            "tool_calls": [
                                {
                                    "id": "toolu_sync_1",
                                    "type": "function",
                                    "function": {
                                        "name": "read_file",
                                        "arguments": '{"path":"README.md"}',
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 40, "completion_tokens": 14, "total_tokens": 54},
            },
        )

    gateway.runtime.active_llm_engine = {"id": "seppia", "name": "Seppia"}
    gateway.runtime.chat_transport = httpx.MockTransport(upstream)

    anthropic_headers = {
        "x-api-key": KEY,
        "anthropic-version": "2023-06-01",
    }
    anthropic_body = {
        "model": "colabone/auto",
        "max_tokens": 512,
        "system": [{"type": "text", "text": "You are Claude Code."}],
        "thinking": {"type": "enabled", "budget_tokens": 1024},
        "stop_sequences": ["</end>"],
        "tools": [
            {
                "name": "read_file",
                "description": "Read a file from disk",
                "input_schema": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
                "defer_loading": True,
            }
        ],
        "tool_choice": {"type": "auto", "disable_parallel_tool_use": True},
        "messages": [
            {"role": "user", "content": "Inspect README.md"},
            {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "Need to search tool"},
                    {
                        "type": "tool_use",
                        "id": "toolu_prev",
                        "name": "tool_search",
                        "input": {"query": "read_file"},
                    },
                ],
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "toolu_prev",
                        "content": [{"type": "tool_reference", "tool_name": "read_file"}],
                    }
                ],
            },
        ],
    }

    with TestClient(create_colabone_public_app(gateway)) as client:
        # 1. Auth checks with Anthropic error envelope.
        bad_auth = client.post(
            "/v1/messages",
            json=anthropic_body,
            headers={"x-api-key": "wrong-key", "anthropic-version": "2023-06-01"},
        )
        assert bad_auth.status_code == 401
        assert bad_auth.json()["type"] == "error"
        assert bad_auth.json()["error"]["type"] == "authentication_error"

        # Conflicting Authorization + x-api-key must be rejected.
        conflict_auth = client.post(
            "/v1/messages",
            json=anthropic_body,
            headers={"Authorization": "Bearer wrong", "x-api-key": KEY},
        )
        assert conflict_auth.status_code == 401

        # 2. Tier 2 non-streaming Anthropic Messages.
        r1 = client.post("/v1/messages", json=anthropic_body, headers=anthropic_headers)
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["type"] == "message"
        assert d1["model"] == "test-model"
        assert d1["stop_reason"] == "tool_use"
        assert [b["type"] for b in d1["content"]] == ["thinking", "text", "tool_use"]
        assert d1["content"][2]["name"] == "read_file"
        assert d1["content"][2]["input"] == {"path": "README.md"}
        last_path, last_body = seen_requests[-1]
        assert last_path == "/v1/chat/completions"
        assert last_body["parallel_tool_calls"] is False
        assert last_body["stop"] == ["</end>"]
        assert any(
            m.get("role") == "tool" and "read_file" in str(m.get("content") or "")
            for m in last_body["messages"]
        )

        # 3. Tier 2 streaming Anthropic Messages SSE sequence.
        r2 = client.post(
            "/v1/messages",
            json={**anthropic_body, "stream": True},
            headers=anthropic_headers,
        )
        assert r2.status_code == 200
        sse = parse_sse_events(r2.text)
        ev_names = [name for name, _ in sse]
        assert ev_names[0] == "message_start"
        assert ev_names[-2:] == ["message_delta", "message_stop"]
        delta_types = [
            p["delta"]["type"]
            for name, p in sse
            if name == "content_block_delta"
        ]
        assert delta_types == ["thinking_delta", "text_delta", "input_json_delta"]
        msg_delta = next(p for name, p in sse if name == "message_delta")
        assert msg_delta["delta"]["stop_reason"] == "tool_use"

        # 4. Tier 2 count_tokens returns calibrated estimate.
        c_tier2 = client.post(
            "/v1/messages/count_tokens",
            json={"model": "test-model", "messages": [{"role": "user", "content": "hello"}]},
            headers=anthropic_headers,
        )
        assert c_tier2.status_code == 200
        assert c_tier2.json()["input_tokens"] >= 1

        # 5. Tier 1 Strata native /v1/messages & /v1/messages/count_tokens.
        gateway.runtime.active_llm_engine = {"id": "strata", "name": "Strata"}
        r3 = client.post("/v1/messages", json=anthropic_body, headers=anthropic_headers)
        assert r3.status_code == 200
        assert seen_requests[-1][0] == "/v1/messages"
        assert r3.json()["content"][0]["text"] == "Strata native anthropic"

        r4 = client.post(
            "/v1/messages",
            json={**anthropic_body, "stream": True},
            headers=anthropic_headers,
        )
        assert r4.status_code == 200
        assert seen_requests[-1][0] == "/v1/messages"
        assert "Strata Claude OK" in r4.text

        c_tier1 = client.post(
            "/v1/messages/count_tokens",
            json={"model": "colabone/auto", "messages": [{"role": "user", "content": "hello"}]},
            headers=anthropic_headers,
        )
        assert c_tier1.status_code == 200
        assert c_tier1.json() == {"input_tokens": 123}

        # Telemetry tracks messages requests cleanly.
        snap = gateway.snapshot()
        assert any(
            req["kind"] == "messages" and req["endpoint"] == "/v1/messages"
            for req in snap["recent_requests"]
        )


def test_public_api_url_normalization_and_auto_dialect_detection(gateway):
    def upstream(request):
        return httpx.Response(
            200,
            json={
                "id": "cmpl-auto",
                "object": "chat.completion",
                "model": "test-model",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Auto OK"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13},
            },
        )

    gateway.runtime.active_llm_engine = {"id": "seppia", "name": "Seppia"}
    gateway.runtime.chat_transport = httpx.MockTransport(upstream)

    with TestClient(create_colabone_public_app(gateway)) as client:
        # 1. Models aliases: prefix-free, duplicate /v1, Codex backend prefix.
        for path in (
            "/models",
            "/v1/models/",
            "/v1/v1/models",
            "/backend-api/codex/models",
        ):
            r = client.get(path, headers=AUTH)
            assert r.status_code == 200, path
            assert r.json()["data"][0]["id"] == "test-model"

        # 2. Prefix-free, duplicate /v1, trailing slash, Codex prefix, and doubled POST rescue.
        for path in (
            "/responses",
            "/v1/responses/",
            "/v1/v1/responses",
            "/backend-api/codex/responses",
            "/v1/responses/responses",
        ):
            r = client.post(
                path,
                json={"model": "test-model", "input": "hi"},
                headers=AUTH,
            )
            assert r.status_code == 200, path
            assert r.json()["object"] == "response"

        for path in (
            "/chat/completions",
            "/v1/chat/completions/",
            "/v1/v1/chat/completions",
            "/v1/chat/completions/chat/completions",
        ):
            r = client.post(
                path,
                json={"model": "test-model", "messages": [{"role": "user", "content": "hi"}]},
                headers=AUTH,
            )
            assert r.status_code == 200, path
            assert r.json()["object"] == "chat.completion"

        for path in (
            "/messages",
            "/v1/messages/",
            "/v1/v1/messages",
            "/v1/messages/messages",
        ):
            r = client.post(
                path,
                json={
                    "model": "test-model",
                    "max_tokens": 128,
                    "messages": [{"role": "user", "content": "hi"}],
                },
                headers={"x-api-key": KEY},
            )
            assert r.status_code == 200, path
            assert r.json()["type"] == "message"

        # 3. Cross-dialect auto-detection on explicit endpoints.
        # Responses payload sent to /v1/chat/completions returns Responses object.
        r_cross_1 = client.post(
            "/v1/chat/completions",
            json={"model": "test-model", "input": "cross responses"},
            headers=AUTH,
        )
        assert r_cross_1.status_code == 200
        assert r_cross_1.json()["object"] == "response"

        # Chat payload sent to /v1/responses returns Chat Completion object.
        r_cross_2 = client.post(
            "/v1/responses",
            json={"model": "test-model", "messages": [{"role": "user", "content": "cross chat"}]},
            headers=AUTH,
        )
        assert r_cross_2.status_code == 200
        assert r_cross_2.json()["object"] == "chat.completion"

        # Anthropic payload sent to /v1/chat/completions returns Anthropic Message object.
        r_cross_3 = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "max_tokens": 128,
                "system": "Be brief.",
                "messages": [{"role": "user", "content": "cross anthropic"}],
            },
            headers={"x-api-key": KEY, "anthropic-version": "2023-06-01"},
        )
        assert r_cross_3.status_code == 200
        assert r_cross_3.json()["type"] == "message"

        # Chat payload with x-api-key on /v1/chat/completions stays OpenAI Chat (no false positive).
        r_no_fp = client.post(
            "/v1/chat/completions",
            json={"model": "test-model", "messages": [{"role": "user", "content": "stay chat"}]},
            headers={"x-api-key": KEY},
        )
        assert r_no_fp.status_code == 200
        assert r_no_fp.json()["object"] == "chat.completion"

        # 4. Universal auto-detect roots POST /v1 and POST /.
        for root_path in ("/v1", "/"):
            rr = client.post(
                root_path,
                json={"model": "test-model", "input": "auto resp"},
                headers=AUTH,
            )
            assert rr.status_code == 200 and rr.json()["object"] == "response"

            rc = client.post(
                root_path,
                json={"model": "test-model", "messages": [{"role": "user", "content": "auto chat"}]},
                headers=AUTH,
            )
            assert rc.status_code == 200 and rc.json()["object"] == "chat.completion"

            rm = client.post(
                root_path,
                json={
                    "model": "test-model",
                    "max_tokens": 64,
                    "messages": [{"role": "user", "content": "auto claude"}],
                },
                headers={"x-api-key": KEY},
            )
            assert rm.status_code == 200 and rm.json()["type"] == "message"

        # 5. Unknown/control paths still strictly 404.
        for bad_path in ("/api/v1/status", "/v1/images/generations", "/v1/jobs"):
            assert client.post(bad_path, json={}, headers=AUTH).status_code == 404


def test_review_regression_guards_anthropic_strata_and_auto_compat(gateway):
    from server.anthropic_compat import ColabOneAnthropicStreamTranslator
    from server.openai_compat import (
        normalize_responses_request,
        prepare_native_responses_payload,
        response_items_to_chat_messages,
    )

    # 1. Assistant text + reasoning + function_call must not emit consecutive assistant turns.
    chat_msgs, _ = response_items_to_chat_messages(
        [
            {"role": "user", "content": "run"},
            {"type": "message", "role": "assistant", "content": "Checking..."},
            {"type": "reasoning", "summary": [{"type": "summary_text", "text": "Need tool"}]},
            {"type": "function_call", "call_id": "c1", "name": "exec", "arguments": "{}"},
        ]
    )
    roles = [m["role"] for m in chat_msgs]
    assert roles == ["user", "assistant"]
    assert chat_msgs[1]["reasoning_content"] == "Need tool"
    assert len(chat_msgs[1]["tool_calls"]) == 1

    # 2. Foreign encrypted_content + summary converts to reasoning_text for Strata; xhigh stays xhigh.
    spec = normalize_responses_request(
        {
            "model": "test-model",
            "input": [
                {"role": "user", "content": "hi"},
                {
                    "type": "reasoning",
                    "summary": [{"type": "summary_text", "text": "Plan A"}],
                    "encrypted_content": "gAAAAABforeign_cloud_token",
                },
            ],
        }
    )
    native_p = prepare_native_responses_payload(
        spec,
        internal_model="test-model",
        effective_effort="xhigh",
        policy_applied=True,
        effective_ctx=8192,
    )
    assert native_p["reasoning"]["effort"] == "xhigh"
    r_item = next(it for it in native_p["input"] if it.get("type") == "reasoning")
    assert r_item["content"] == [{"type": "reasoning_text", "text": "Plan A"}]
    assert "encrypted_content" not in r_item

    # 3. Anthropic stream translator enforces strict single-open-block nesting even if thinking interleaves.
    tr = ColabOneAnthropicStreamTranslator({"model": "test-model"})
    raw_evs = []
    raw_evs.extend(tr.start())
    raw_evs.extend(tr.feed_chunk({"choices": [{"delta": {"content": "A"}}]}))
    raw_evs.extend(tr.feed_chunk({"choices": [{"delta": {"reasoning_content": "T"}}]}))
    raw_evs.extend(tr.feed_chunk({"choices": [{"delta": {"content": "B"}}]}))
    raw_evs.extend(tr.finish())
    parsed = parse_sse_events(b"".join(raw_evs).decode("utf-8"))
    open_indices: set[int] = set()
    for ev_name, payload in parsed:
        if ev_name == "content_block_start":
            assert not open_indices, f"Nested block opened while {open_indices} still open"
            open_indices.add(payload["index"])
        elif ev_name == "content_block_stop":
            open_indices.remove(payload["index"])
    assert not open_indices

    seen_bodies: list[tuple[str, dict]] = []
    fail_mode = {"fail_stream": False, "native_404": False}

    def upstream(request):
        body = json.loads(request.content)
        seen_bodies.append((request.url.path, body))
        if request.url.path == "/v1/responses" and fail_mode["native_404"]:
            return httpx.Response(404, json={"error": {"message": "old strata"}})
        if request.url.path == "/v1/responses":
            return httpx.Response(
                200,
                json={
                    "id": "resp_ok_v2",
                    "object": "response",
                    "status": "completed",
                    "model": "test-model",
                    "output": [
                        {
                            "id": "m1",
                            "type": "message",
                            "status": "completed",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": "Upgraded Strata OK"}],
                        }
                    ],
                },
            )
        if request.url.path == "/v1/messages":
            if fail_mode["fail_stream"]:
                return httpx.Response(500, json={"error": {"message": "upstream boom"}})
            return httpx.Response(
                200,
                text=(
                    'event: message_start\ndata: {"type":"message_start","message":{"id":"msg_s1","type":"message","role":"assistant","model":"test-model","content":[],"stop_reason":null,"usage":{"input_tokens":42,"output_tokens":0}}}\n\n'
                    'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}\n\n'
                    'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Hello live speed"}}\n\n'
                    'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n'
                    'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn","stop_sequence":null},"usage":{"output_tokens":7}}\n\n'
                    'event: message_stop\ndata: {"type":"message_stop"}\n\n'
                ),
            )
        if fail_mode["fail_stream"]:
            return httpx.Response(500, json={"error": {"message": "upstream boom"}})
        return httpx.Response(
            200,
            json={
                "id": "cmpl-r",
                "object": "chat.completion",
                "model": "test-model",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "OK"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16},
            },
        )

    gateway.runtime.active_llm_engine = {"id": "seppia", "name": "Seppia", "version": "0.6.4"}
    gateway.runtime.chat_transport = httpx.MockTransport(upstream)

    with TestClient(create_colabone_public_app(gateway)) as client:
        # 4. Non-Latin-1 Unicode URL path with trailing slash returns 404 cleanly (no 500 UnicodeEncodeError).
        r_uni = client.get("/v1/models/%E4%B8%AD%E6%96%87%E6%A8%A1%E5%9E%8B/", headers=AUTH)
        assert r_uni.status_code == 404

        # 5. OpenAI-compat wrapper sending `thinking` to /v1/chat/completions stays Chat Completions.
        r_chat_think = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "hi"}],
                "thinking": {"type": "disabled"},
            },
            headers=AUTH,
        )
        assert r_chat_think.status_code == 200
        assert r_chat_think.json()["object"] == "chat.completion"

        # 6. Anthropic tool_choice=none preserves tools[] in chat_payload, aligns parallel tool_results,
        #    merges consecutive user turns, and handles repeated tool_reference without empty content.
        r_anth = client.post(
            "/v1/messages",
            json={
                "model": "test-model",
                "max_tokens": 256,
                "tools": [
                    {
                        "name": "tool_a",
                        "input_schema": {"type": "object", "properties": {}},
                    }
                ],
                "tool_choice": {"type": "none"},
                "messages": [
                    {"role": "user", "content": "first"},
                    {"role": "user", "content": "second"},
                    {
                        "role": "assistant",
                        "content": [
                            {"type": "tool_use", "id": "tu_1", "name": "tool_a", "input": {}},
                            {"type": "tool_use", "id": "tu_2", "name": "tool_a", "input": {}},
                        ],
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": "tu_2",
                                "content": [{"type": "tool_reference", "tool_name": "tool_a"}],
                            },
                            {
                                "type": "tool_result",
                                "tool_use_id": "tu_1",
                                "content": [{"type": "tool_reference", "tool_name": "tool_a"}],
                            },
                        ],
                    },
                ],
            },
            headers={"x-api-key": KEY, "anthropic-version": "2023-06-01"},
        )
        assert r_anth.status_code == 200
        _, anth_body = seen_bodies[-1]
        assert anth_body["tool_choice"] == "none"
        assert len(anth_body["tools"]) == 1
        assert anth_body["messages"][0]["role"] == "user"
        assert "first" in anth_body["messages"][0]["content"]
        assert "second" in anth_body["messages"][0]["content"]
        tool_msgs = [m for m in anth_body["messages"] if m["role"] == "tool"]
        assert [m["tool_call_id"] for m in tool_msgs] == ["tu_1", "tu_2"]
        assert any("Already available: tool_a" in m["content"] for m in tool_msgs)

        # 7. Streaming /v1/messages failure emits valid Anthropic SSE error without NameError.
        fail_mode["fail_stream"] = True
        r_fail = client.post(
            "/v1/messages",
            json={
                "model": "test-model",
                "max_tokens": 64,
                "stream": True,
                "messages": [{"role": "user", "content": "boom"}],
            },
            headers={"x-api-key": KEY, "anthropic-version": "2023-06-01"},
        )
        assert r_fail.status_code == 200
        fail_sse = parse_sse_events(r_fail.text)
        assert any(ev == "error" and p.get("type") == "error" for ev, p in fail_sse)
        fail_mode["fail_stream"] = False

        # 8. Engine version change invalidates unsupported native dialect cache.
        gateway.runtime.active_llm_engine = {"id": "strata", "name": "Strata", "version": "0.2.28"}
        fail_mode["native_404"] = True
        r_old = client.post(
            "/v1/responses", json={"model": "test-model", "input": "old"}, headers=AUTH
        )
        assert r_old.status_code == 200
        assert seen_bodies[-1][0] == "/v1/chat/completions"

        fail_mode["native_404"] = False
        gateway.runtime.active_llm_engine = {"id": "strata", "name": "Strata", "version": "0.2.29"}
        r_new = client.post(
            "/v1/responses", json={"model": "test-model", "input": "new"}, headers=AUTH
        )
        assert r_new.status_code == 200
        assert seen_bodies[-1][0] == "/v1/responses"
        assert "Upgraded Strata OK" in json.dumps(r_new.json())

        # 9. Live streaming on Strata /v1/messages records exact completion_tokens without getting stuck at 0.
        r_live = client.post(
            "/v1/messages",
            json={
                "model": "test-model",
                "max_tokens": 64,
                "stream": True,
                "messages": [{"role": "user", "content": "stream"}],
            },
            headers={"x-api-key": KEY, "anthropic-version": "2023-06-01"},
        )
        assert r_live.status_code == 200
        latest_msg_metric = next(
            req for req in gateway.snapshot()["recent_requests"] if req["kind"] == "messages"
        )
        assert latest_msg_metric["prompt_tokens"] == 42
        assert latest_msg_metric["completion_tokens"] == 7


def test_public_api_parallel_execution_fifo_queue_and_aggregate_telemetry(gateway):
    runtime = gateway.runtime
    runtime.active_options = {"context_length": 32768, "parallel_slots": 2}
    runtime.active_llm_engine = {
        "id": "llama_cpp",
        "parallel_slots": 2,
        "kv_pool_tokens": 32768,
    }
    both_entered = threading.Event()
    release_first_two = threading.Event()
    state_lock = threading.Lock()
    in_flight = 0
    max_observed = 0
    order: list[str] = []

    def upstream(request):
        nonlocal in_flight, max_observed
        body = json.loads(request.content)
        tag = body["messages"][-1]["content"]
        with state_lock:
            order.append(tag)
            in_flight += 1
            max_observed = max(max_observed, in_flight)
            if in_flight >= 2:
                both_entered.set()
        if tag in ("req-1", "req-2"):
            assert release_first_two.wait(timeout=5.0)
        with state_lock:
            in_flight -= 1
        return httpx.Response(
            200,
            json={
                "id": f"chatcmpl-{tag}",
                "object": "chat.completion",
                "choices": [
                    {"message": {"role": "assistant", "content": f"ok:{tag}"}, "finish_reason": "stop", "index": 0}
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
                "timings": {"predicted_n": 10, "predicted_ms": 200.0},
            },
        )

    runtime.chat_transport = httpx.MockTransport(upstream)
    results: dict[str, tuple[int, dict]] = {}

    def _call(client, tag):
        r = client.post(
            "/v1/chat/completions",
            json=chat(model="test-model", messages=[{"role": "user", "content": tag}]),
            headers=AUTH,
        )
        results[tag] = (r.status_code, r.json())

    with TestClient(create_colabone_public_app(gateway)) as client:
        t1 = threading.Thread(target=_call, args=(client, "req-1"))
        t2 = threading.Thread(target=_call, args=(client, "req-2"))
        t1.start()
        t2.start()
        assert both_entered.wait(timeout=5.0), "Two requests must execute genuinely in parallel"
        t3 = threading.Thread(target=_call, args=(client, "req-3"))
        t3.start()
        deadline = time.monotonic() + 5.0
        snap_mid = gateway.snapshot()
        while time.monotonic() < deadline:
            snap_mid = gateway.snapshot()
            if snap_mid["active"] == 2 and snap_mid["queued"] == 1:
                break
            time.sleep(0.02)
        assert snap_mid["active"] == 2
        assert snap_mid["queued"] == 1
        assert snap_mid["max_parallel"] == 2
        assert snap_mid["max_queue"] == 32
        release_first_two.set()
        t1.join(timeout=5.0)
        t2.join(timeout=5.0)
        t3.join(timeout=5.0)

    assert max_observed == 2
    assert results["req-1"][0] == 200 and results["req-2"][0] == 200 and results["req-3"][0] == 200
    assert order[-1] == "req-3"
    snap_end = gateway.snapshot()
    assert snap_end["active"] == 0 and snap_end["queued"] == 0
    assert snap_end["completed"] == 3


def test_public_api_queue_full_429_kv_admission_and_exclusive_drain(gateway):
    runtime = gateway.runtime
    runtime.active_options = {"context_length": 8192, "parallel_slots": 4}
    runtime.active_llm_engine = {
        "id": "llama_cpp",
        "parallel_slots": 4,
        "kv_pool_tokens": 8192,
    }
    gateway.max_queue_size = 1

    first_entered = threading.Event()
    release_first = threading.Event()
    in_flight_big = 0
    max_big = 0
    big_lock = threading.Lock()

    def upstream(request):
        nonlocal in_flight_big, max_big
        body = json.loads(request.content)
        txt = body["messages"][-1]["content"]
        is_big = len(txt) > 1000
        if is_big:
            with big_lock:
                in_flight_big += 1
                max_big = max(max_big, in_flight_big)
                first_entered.set()
            assert release_first.wait(timeout=5.0)
            with big_lock:
                in_flight_big -= 1
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-kv",
                "object": "chat.completion",
                "choices": [{"message": {"role": "assistant", "content": "done"}, "finish_reason": "stop", "index": 0}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 8, "total_tokens": 108},
            },
        )

    runtime.chat_transport = httpx.MockTransport(upstream)
    big_prompt = "token " * 3800  # ~4500+ est tokens -> 2 concurrent would exceed 92% of 8192 KV pool
    statuses: dict[str, tuple[int, dict, str | None]] = {}

    def _post(client, key, text):
        r = client.post(
            "/v1/chat/completions",
            json=chat(model="test-model", messages=[{"role": "user", "content": text}]),
            headers=AUTH,
        )
        statuses[key] = (r.status_code, r.json(), r.headers.get("retry-after"))

    with TestClient(create_colabone_public_app(gateway)) as client:
        t1 = threading.Thread(target=_post, args=(client, "big1", big_prompt))
        t1.start()
        assert first_entered.wait(timeout=5.0)
        # Second large prompt must queue due to KV pool admission even though max_parallel == 4!
        t2 = threading.Thread(target=_post, args=(client, "big2", big_prompt))
        t2.start()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and gateway.snapshot()["queued"] < 1:
            time.sleep(0.02)
        assert gateway.snapshot()["queued"] == 1
        # Third request hits max_queue_size == 1 -> HTTP 429 with Retry-After!
        _post(client, "overflow", big_prompt)
        assert statuses["overflow"][0] == 429
        assert statuses["overflow"][1]["error"]["code"] == "queue_full"
        assert statuses["overflow"][2] == "5"

        # Exclusive load with wait_for_public_api=True drains running big1 and immediately aborts queued big2.
        load_started = threading.Event()
        load_done = threading.Event()

        def _fake_load(_t):
            load_started.set()
            load_done.set()

        runtime.submit("load", "test-model", _fake_load, wait_for_public_api=True)
        t2.join(timeout=5.0)
        assert statuses["big2"][0] == 409
        assert not load_started.is_set()
        release_first.set()
        t1.join(timeout=5.0)
        assert load_done.wait(timeout=5.0)

    assert max_big == 1
    assert statuses["big1"][0] == 200


def test_public_api_cancel_queued_task_releases_slot_and_records_wait_ms(gateway):
    """Cancelling a queued Public API task via runtime.cancel_task must wake the worker,
    record queue_wait_ms, emit a single clean cancellation, and promote the next waiter."""
    runtime = gateway.runtime
    runtime.active_options = {"context_length": 8192, "parallel_slots": 1}
    runtime.active_llm_engine = {
        "id": "llama_cpp",
        "parallel_slots": 1,
        "kv_pool_tokens": 8192,
    }
    first_entered = threading.Event()
    release_first = threading.Event()
    executed: list[str] = []

    def upstream(request):
        body = json.loads(request.content)
        tag = body["messages"][-1]["content"]
        executed.append(tag)
        if tag == "first":
            first_entered.set()
            assert release_first.wait(timeout=5.0)
        return httpx.Response(
            200,
            json={
                "id": f"chatcmpl-{tag}",
                "object": "chat.completion",
                "choices": [{"message": {"role": "assistant", "content": tag}, "finish_reason": "stop", "index": 0}],
                "usage": {"prompt_tokens": 8, "completion_tokens": 4, "total_tokens": 12},
            },
        )

    runtime.chat_transport = httpx.MockTransport(upstream)
    results: dict[str, int] = {}

    def _post(client, tag):
        r = client.post(
            "/v1/chat/completions",
            json=chat(model="test-model", messages=[{"role": "user", "content": tag}]),
            headers=AUTH,
        )
        results[tag] = r.status_code

    with TestClient(create_colabone_public_app(gateway)) as client:
        t1 = threading.Thread(target=_post, args=(client, "first"))
        t1.start()
        assert first_entered.wait(timeout=5.0)

        t2 = threading.Thread(target=_post, args=(client, "second-cancel"))
        t3 = threading.Thread(target=_post, args=(client, "third-promote"))
        t2.start()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and gateway.snapshot()["queued"] < 1:
            time.sleep(0.02)
        t3.start()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and gateway.snapshot()["queued"] < 2:
            time.sleep(0.02)

        snap_q = gateway.snapshot()
        queued_items = [r for r in snap_q["recent_requests"] if r["state"] == "queued"]
        pos1_item = next(r for r in queued_items if r["queue_position"] == 1)
        pos1_id = pos1_item["id"]
        time.sleep(0.06)

        # Cancel queued task via runtime.cancel_task (same path as DELETE /api/v1/tasks/{id}).
        runtime.cancel_task(pos1_id)
        t2.join(timeout=5.0)
        assert not t2.is_alive()
        assert results["second-cancel"] == 502

        snap_after_cancel = gateway.snapshot()
        cancelled_rec = next(r for r in snap_after_cancel["recent_requests"] if r["id"] == pos1_id)
        assert cancelled_rec["state"] == "cancelled"
        assert cancelled_rec["queue_wait_ms"] >= 30
        assert snap_after_cancel["queued"] == 1

        # Releasing first must promote third cleanly (second must never hit upstream).
        release_first.set()
        t1.join(timeout=5.0)
        t3.join(timeout=5.0)

    assert results["first"] == 200
    assert results["third-promote"] == 200
    assert executed == ["first", "third-promote"]
    snap_final = gateway.snapshot()
    assert snap_final["active"] == 0 and snap_final["queued"] == 0


def test_public_api_history_retains_all_live_jobs_beyond_50_for_aggregate_tps(gateway):
    """When >50 concurrent live jobs exist, snapshot recent_requests and aggregate_tokens_per_second
    must retain every live running/queued job without losing older running streams."""
    from server.runtime import ColabOneTask

    with gateway.lock:
        for idx in range(55):
            task = ColabOneTask("public_chat", "test-model", initial_state="running")
            metric, acc = gateway._init_slot_metric("chat", "test-model", True)
            metric["seq"] = idx + 1
            metric["id"] = task.id
            metric["state"] = "running"
            metric["tokens_per_second"] = 10.0
            metric["_registered"] = True
            gateway.jobs[task.id] = {
                "kind": "chat",
                "task": task,
                "metric": metric,
                "acc": acc,
            }
            gateway.request_history.append(metric)

    snap = gateway.snapshot()
    assert snap["active"] == 55
    assert len(snap["recent_requests"]) == 55
    assert snap["aggregate_tokens_per_second"] == pytest.approx(550.0, abs=0.1)


def test_public_api_dedicated_per_slot_kv_disables_shared_pool_budget_queueing(gateway):
    """DeepSeek-V4 / V4.1 on llama.cpp allocates an independent KV stream per parallel slot,
    so two concurrent 500K-token requests on 1M x 6 slots must run in parallel without false queueing."""
    runtime = gateway.runtime
    runtime.active_options = {"context_length": 1048576, "parallel_slots": 6}
    runtime.active_llm_engine = {
        "id": "llama_cpp",
        "parallel_slots": 6,
        "kv_pool_tokens": 1048576,
        "kv_per_slot_dedicated": True,
    }
    max_slots, kv_pool, enforce_kv = gateway._scheduler_limits_snapshot("test-model")
    assert max_slots == 6
    assert kv_pool == 1048576 * 6
    assert enforce_kv is False

    t1, q1 = gateway._reserve_slot_ticket(
        600_000, max_slots=max_slots, kv_pool_tokens=kv_pool, enforce_kv_budget=enforce_kv
    )
    t2, q2 = gateway._reserve_slot_ticket(
        600_000, max_slots=max_slots, kv_pool_tokens=kv_pool, enforce_kv_budget=enforce_kv
    )
    try:
        assert q1 == 0 and t1["granted"] is True
        assert q2 == 0 and t2["granted"] is True
    finally:
        gateway._release_slot_ticket(t2)
        gateway._release_slot_ticket(t1)

    # Control: unified KV architecture (kv_per_slot_dedicated=False) MUST still queue 2nd 600K request on 1M pool.
    runtime.active_llm_engine = {
        "id": "llama_cpp",
        "parallel_slots": 6,
        "kv_pool_tokens": 1048576,
        "kv_per_slot_dedicated": False,
    }
    max_slots_u, kv_pool_u, enforce_kv_u = gateway._scheduler_limits_snapshot("test-model")
    assert max_slots_u == 6
    assert kv_pool_u == 1048576
    assert enforce_kv_u is True
    u1, uq1 = gateway._reserve_slot_ticket(
        600_000, max_slots=max_slots_u, kv_pool_tokens=kv_pool_u, enforce_kv_budget=enforce_kv_u
    )
    u2, uq2 = gateway._reserve_slot_ticket(
        600_000, max_slots=max_slots_u, kv_pool_tokens=kv_pool_u, enforce_kv_budget=enforce_kv_u
    )
    try:
        assert uq1 == 0 and u1["granted"] is True
        assert uq2 == 1 and u2["granted"] is False
    finally:
        gateway._release_slot_ticket(u2)
        gateway._release_slot_ticket(u1)


def test_reasoning_content_compaction_tokenize_and_chat_normalization():
    from server.openai_compat import (
        estimate_messages_tokens,
        normalize_chat_request,
        prune_older_tool_outputs_with_stats,
        truncate_messages_to_budget,
    )
    from server.public_api import _serialize_payload_for_tokenize

    # 1. normalize_chat_request preserves reasoning_content (and fallback reasoning)
    #    as well as assistant name even when tool_calls are present.
    _, _, payload_tc = normalize_chat_request(
        {
            "model": "test-model",
            "messages": [
                {"role": "user", "content": "Inspect main.py"},
                {
                    "role": "assistant",
                    "name": "planner",
                    "content": None,
                    "reasoning_content": "Let me inspect main.py first.",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "read_file", "arguments": '{"path":"main.py"}'},
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": "call_1", "content": "print(1)"},
                {
                    "role": "assistant",
                    "name": "planner",
                    "content": "Done.",
                    "reasoning": "Fallback reasoning field.",
                },
            ],
        }
    )
    a1 = payload_tc["messages"][1]
    assert a1["reasoning_content"] == "Let me inspect main.py first."
    assert a1["name"] == "planner"
    a2 = payload_tc["messages"][3]
    assert a2["reasoning_content"] == "Fallback reasoning field."
    assert a2["name"] == "planner"

    # 2. _serialize_payload_for_tokenize includes reasoning_content.
    big_reasoning = "thinking-step " * 6000
    serialized, _ = _serialize_payload_for_tokenize(
        [{"role": "assistant", "content": "ok", "reasoning_content": big_reasoning}],
        None,
    )
    assert big_reasoning in serialized

    # 3. Stage 1 strips reasoning_content from older turns (including turns with tool_calls)
    #    while preserving reasoning_content on the newest turn.
    msgs_stage1 = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "turn 1"},
        {
            "role": "assistant",
            "content": "ans 1",
            "reasoning_content": "old-thought " * 200,
            "tool_calls": [
                {
                    "id": "call_old",
                    "type": "function",
                    "function": {"name": "read_file", "arguments": '{"path":"a.py"}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call_old", "content": "file content"},
        {"role": "user", "content": "turn 2"},
        {"role": "assistant", "content": "ans 2", "reasoning_content": "recent-thought"},
    ]
    pruned_s1, changed_s1, _ = prune_older_tool_outputs_with_stats(
        msgs_stage1, None, target_tokens=120
    )
    assert changed_s1 is True
    assert "reasoning_content" not in pruned_s1[2]
    assert pruned_s1[-1]["reasoning_content"] == "recent-thought"

    # 4. Stage 3 safety clamp drops huge reasoning_content first and preserves content intact.
    msgs_stage3 = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "latest user prompt"},
        {
            "role": "assistant",
            "content": "concise final answer",
            "reasoning_content": big_reasoning,
        },
    ]
    assert estimate_messages_tokens(msgs_stage3, None) > 10000
    clamped, changed_s3 = truncate_messages_to_budget(msgs_stage3, None, target_tokens=1000)
    assert changed_s3 is True
    assert estimate_messages_tokens(clamped, None) <= 1000
    assert all("reasoning_content" not in m for m in clamped)
    assert any(m.get("content") == "concise final answer" for m in clamped)


def test_responses_stream_translator_interleaved_phases_and_call_id_lock():
    from server.openai_compat import ColabOneResponsesStreamTranslator

    def _parse_sse(raw_events: list[bytes]) -> list[tuple[str, dict]]:
        out: list[tuple[str, dict]] = []
        for raw in raw_events:
            text = raw.decode("utf-8")
            ev_name = ""
            ev_data = {}
            for ln in text.splitlines():
                if ln.startswith("event:"):
                    ev_name = ln[6:].strip()
                elif ln.startswith("data:"):
                    ev_data = json.loads(ln[5:].strip())
            out.append((ev_name, ev_data))
        return out

    spec = {"model": "test-model", "include": [], "custom_tool_names": set(), "tool_map": {}}
    tr = ColabOneResponsesStreamTranslator(spec)
    raw: list[bytes] = []
    raw.extend(tr.start())
    # Interleaved: text then reasoning must close the open message first.
    raw.extend(tr.feed_chunk({"choices": [{"delta": {"content": "hello"}}]}))
    raw.extend(tr.feed_chunk({"choices": [{"delta": {"reasoning_content": "hmm"}}]}))
    # Tool call with initial id, then late conflicting id after output_item.added, then text.
    raw.extend(
        tr.feed_chunk(
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_orig",
                                    "function": {"name": "read_file", "arguments": '{"a":'},
                                }
                            ]
                        }
                    }
                ]
            }
        )
    )
    raw.extend(
        tr.feed_chunk(
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_mutated_late",
                                    "function": {"arguments": "1}"},
                                }
                            ]
                        }
                    }
                ]
            }
        )
    )
    # Text arriving after tool call must close open tool call before starting new message.
    raw.extend(
        tr.feed_chunk(
            {"choices": [{"delta": {"content": "after tool"}, "finish_reason": "stop"}]}
        )
    )
    raw.extend(tr.finish())

    parsed = _parse_sse(raw)
    names = [n for n, _ in parsed]
    # Message 1 closed before reasoning item added.
    first_msg_done = next(
        i
        for i, (n, d) in enumerate(parsed)
        if n == "response.output_item.done" and d["item"]["type"] == "message"
    )
    rs_added = next(
        i
        for i, (n, d) in enumerate(parsed)
        if n == "response.output_item.added" and d["item"]["type"] == "reasoning"
    )
    assert first_msg_done < rs_added

    # Function call closed before second message added, and call_id is consistent.
    fc_added_ev = next(
        d
        for n, d in parsed
        if n == "response.output_item.added" and d["item"]["type"] == "function_call"
    )
    fc_done_idx, fc_done_ev = next(
        (i, d)
        for i, (n, d) in enumerate(parsed)
        if n == "response.output_item.done" and d["item"]["type"] == "function_call"
    )
    msg_added_indices = [
        i
        for i, (n, d) in enumerate(parsed)
        if n == "response.output_item.added" and d["item"]["type"] == "message"
    ]
    assert len(msg_added_indices) == 2
    assert fc_done_idx < msg_added_indices[1]
    assert fc_added_ev["item"]["call_id"] == "call_orig"
    assert fc_done_ev["item"]["call_id"] == "call_orig"
    assert names[-1] == "response.completed"


def test_anthropic_stream_translator_parallel_and_interleaved_tool_calls():
    from server.anthropic_compat import ColabOneAnthropicStreamTranslator

    def _parse_anthropic_sse(raw_events: list[bytes]) -> list[tuple[str, dict]]:
        out: list[tuple[str, dict]] = []
        for raw in raw_events:
            text = raw.decode("utf-8")
            ev_name = ""
            ev_data = {}
            for ln in text.splitlines():
                if ln.startswith("event:"):
                    ev_name = ln[6:].strip()
                elif ln.startswith("data:"):
                    ev_data = json.loads(ln[5:].strip())
            out.append((ev_name, ev_data))
        return out

    # 1. Multi-header + interleaved parallel tool calls preserve all arguments in monotonic blocks.
    tr = ColabOneAnthropicStreamTranslator({"model": "claude-test"}, fallback_input_tokens=10)
    raw: list[bytes] = []
    raw.extend(tr.start())
    raw.extend(
        tr.feed_chunk(
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "id": "t0", "function": {"name": "read_file", "arguments": ""}},
                                {"index": 1, "id": "t1", "function": {"name": "list_dir", "arguments": ""}},
                            ]
                        }
                    }
                ]
            }
        )
    )
    raw.extend(
        tr.feed_chunk(
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "function": {"arguments": '{"path":'}},
                                {"index": 1, "function": {"arguments": '{"dir":'}},
                            ]
                        }
                    }
                ]
            }
        )
    )
    raw.extend(
        tr.feed_chunk(
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "function": {"arguments": '"foo.py"}'}},
                                {"index": 1, "function": {"arguments": '"src"}'}},
                            ]
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            }
        )
    )
    raw.extend(tr.finish())

    parsed = _parse_anthropic_sse(raw)
    starts = [(d["index"], d["content_block"]) for n, d in parsed if n == "content_block_start"]
    stops = [d["index"] for n, d in parsed if n == "content_block_stop"]
    assert [idx for idx, _ in starts] == [0, 1]
    assert stops == [0, 1]
    assert starts[0][1]["name"] == "read_file"
    assert starts[1][1]["name"] == "list_dir"

    args_by_idx: dict[int, str] = {}
    for n, d in parsed:
        if n == "content_block_delta" and d["delta"]["type"] == "input_json_delta":
            args_by_idx[d["index"]] = args_by_idx.get(d["index"], "") + d["delta"]["partial_json"]
    assert json.loads(args_by_idx[0]) == {"path": "foo.py"}
    assert json.loads(args_by_idx[1]) == {"dir": "src"}

    # Verify strict sequential block lifecycle (block 0 stops before block 1 starts).
    stop0_pos = next(
        i for i, (n, d) in enumerate(parsed) if n == "content_block_stop" and d["index"] == 0
    )
    start1_pos = next(
        i for i, (n, d) in enumerate(parsed) if n == "content_block_start" and d["index"] == 1
    )
    assert stop0_pos < start1_pos

    # 2. Phase transition (parallel tools then text) flushes buffered tool calls before text,
    #    and bool index is rejected (normalized to 0).
    tr2 = ColabOneAnthropicStreamTranslator({"model": "claude-test"}, fallback_input_tokens=5)
    raw2: list[bytes] = []
    raw2.extend(tr2.start())
    raw2.extend(
        tr2.feed_chunk(
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": True, "id": "t_bool", "function": {"name": "a_tool", "arguments": '{"k":1}'}},
                                {"index": 2, "id": "t_two", "function": {"name": "b_tool", "arguments": '{"m":2}'}},
                            ]
                        }
                    }
                ]
            }
        )
    )
    raw2.extend(tr2.feed_chunk({"choices": [{"delta": {"content": "done"}, "finish_reason": "stop"}]}))
    raw2.extend(tr2.finish())

    parsed2 = _parse_anthropic_sse(raw2)
    starts2 = [(d["index"], d["content_block"]["type"]) for n, d in parsed2 if n == "content_block_start"]
    assert starts2 == [(0, "tool_use"), (1, "tool_use"), (2, "text")]


def test_anthropic_error_type_429_and_case_insensitive_bearer_auth(gateway):
    from server.public_api import (
        _anthropic_error_type,
        _matches_colabone_api_key,
        create_colabone_public_app,
    )

    assert _anthropic_error_type(429, "rate_limit_error") == "rate_limit_error"
    assert _anthropic_error_type(429) == "rate_limit_error"
    assert _anthropic_error_type(409) == "overloaded_error"
    assert _anthropic_error_type(503) == "overloaded_error"
    assert _anthropic_error_type(529) == "overloaded_error"

    key = "co-secret-case-key"
    assert _matches_colabone_api_key(key, authorization=f"Bearer {key}") is True
    assert _matches_colabone_api_key(key, authorization=f"bearer {key}") is True
    assert _matches_colabone_api_key(key, authorization=f"BEARER {key}") is True
    assert _matches_colabone_api_key(key, authorization=f"Bearer  {key}") is False
    assert _matches_colabone_api_key(key, authorization=f"Basic {key}") is False
    assert _matches_colabone_api_key(key, authorization=f"bearer {key}", x_api_key="wrong") is False
    assert _matches_colabone_api_key(key, authorization=f"bearer {key}", x_api_key=key) is True

    gateway.key = key
    gateway.enabled = True
    app = create_colabone_public_app(gateway)
    client = TestClient(app)
    ok_resp = client.get("/v1/models", headers={"Authorization": f"bearer {key}"})
    assert ok_resp.status_code == 200
    conflict_resp = client.get(
        "/v1/models",
        headers={"Authorization": f"bearer {key}", "x-api-key": "wrong-key"},
    )
    assert conflict_resp.status_code == 401


def test_tier2_streaming_messages_records_context_exhaustion_pressure(gateway, monkeypatch):
    from types import SimpleNamespace
    from server.public_api import create_colabone_public_app

    gateway.key = "co-stream-pressure-key"
    gateway.enabled = True
    gateway.runtime.active_options = {"context_length": 4096}
    # Force Tier 2 translation path.
    gateway._mark_native_dialect_unsupported("messages")

    class _FakeStreamResp:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def aiter_bytes(self):
            yield (
                b'data: {"id":"chatcmpl-1","choices":[{"index":0,"delta":{"content":"partial"},"finish_reason":null}]}\n\n'
                b'data: {"id":"chatcmpl-1","choices":[{"index":0,"delta":{},"finish_reason":"length"}],"usage":{"prompt_tokens":3900,"completion_tokens":196}}\n\n'
                b"data: [DONE]\n\n"
            )

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def stream(self, method, url, **kwargs):
            return _FakeStreamResp()

        async def post(self, url, **kwargs):
            return SimpleNamespace(status_code=404, content=b"{}", json=lambda: {})

        async def get(self, url, **kwargs):
            return SimpleNamespace(status_code=404, content=b"{}", json=lambda: {})

    monkeypatch.setattr("server.public_api.httpx.AsyncClient", _FakeAsyncClient)
    cal_key = gateway._calibration_key("test-model", 4096)
    before_boost = gateway._get_output_reserve_boost(cal_key)

    client = TestClient(create_colabone_public_app(gateway))
    resp = client.post(
        "/v1/messages",
        headers={
            "x-api-key": gateway.key,
            "anthropic-version": "2023-06-01",
        },
        json={
            "model": "test-model",
            "max_tokens": 1024,
            "stream": True,
            "messages": [{"role": "user", "content": "write a long essay"}],
        },
    )
    assert resp.status_code == 200
    assert "message_stop" in resp.text
    after_boost = gateway._get_output_reserve_boost(cal_key)
    assert after_boost > before_boost


def test_public_api_serve_socket_cleanup_and_wait_reraises_cancelled(gateway, monkeypatch):
    import asyncio
    import socket
    from types import SimpleNamespace
    from server.public_api import create_colabone_public_app

    # 1. serve() closes the newly created socket when bind fails.
    closed_sockets: list[bool] = []
    real_socket = socket.socket

    class _SpySocket:
        def __init__(self):
            self._closed = False

        def setsockopt(self, *args, **kwargs):
            pass

        def bind(self, addr):
            raise OSError("address already in use")

        def close(self):
            self._closed = True
            closed_sockets.append(True)

    monkeypatch.setattr(socket, "socket", lambda *a, **kw: _SpySocket())
    with pytest.raises(OSError, match="address already in use"):
        gateway.serve(port=7861)
    assert closed_sockets == [True]
    monkeypatch.setattr(socket, "socket", real_socket)

    # 2. serve(port=0) passes actual bound_port to uvicorn.Config instead of hardcoded 7861.
    captured_ports: list[int] = []

    class _FakeServer:
        def __init__(self, config):
            self.config = config
            self.started = False
            self.should_exit = False
            captured_ports.append(config.port)

        def run(self, sockets=None):
            self.started = True
            if sockets:
                for s in sockets:
                    s.close()

    import uvicorn

    monkeypatch.setattr(uvicorn, "Server", _FakeServer)
    gateway.serve(port=0)
    assert gateway.port > 0
    assert captured_ports == [gateway.port]

    # 3. Non-streaming wait() cancels task and re-raises asyncio.CancelledError cleanly
    #    instead of converting cancellation to HTTPException(504).
    from server.runtime import ColabOneTask

    app = create_colabone_public_app(gateway)
    chat_endpoint = next(
        route.endpoint
        for route in app.routes
        if getattr(route, "path", None) == "/v1/chat/completions"
    )
    cancel_called = {"flag": False}
    task = ColabOneTask("public_chat", "test-model", initial_state="running")
    orig_cancel = task.request_cancel

    def _spy_cancel():
        cancel_called["flag"] = True
        orig_cancel()

    task.request_cancel = _spy_cancel
    slot = {"task": task, "result": None, "active_handlers": 1}
    monkeypatch.setattr(gateway, "chat", lambda *a, **kw: ("id", slot))

    class _DummyReq:
        headers = {}
        state = SimpleNamespace()

        async def is_disconnected(self):
            return False

        async def body(self):
            return b'{"model":"test-model","messages":[{"role":"user","content":"hi"}]}'

    async def _run_and_cancel():
        coro_task = asyncio.create_task(chat_endpoint(_DummyReq()))
        await asyncio.sleep(0.08)
        coro_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await coro_task

    asyncio.run(_run_and_cancel())
    assert cancel_called["flag"] is True












