"""Model layer: streaming parsers, tool-call assembly, think splitting, errors, routing."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from maria.config import SecretStore, Settings
from maria.llm.client import DemoClient, ModelError, OllamaClient, OpenAICompatClient, classify_http
from maria.llm.router import ModelRouter, classify_task
from maria.llm.think import ThinkSplitter, strip_think
from maria.llm.tokens import estimate_tokens, truncate_to_tokens


def run(coro):
    return asyncio.run(coro)


def sse(*chunks: dict) -> bytes:
    lines = [": keep-alive\n\n"] + [f"data: {json.dumps(c)}\n\n" for c in chunks] + ["data: [DONE]\n\n"]
    return "".join(lines).encode()


async def collect(stream):
    return [event async for event in stream]


def test_think_splitter_handles_tags_split_across_chunks():
    splitter = ThinkSplitter()
    pieces = []
    for chunk in ["  <thi", "nk>Weighing", " options</th", "ink>\nThe answer", " is 42."]:
        pieces += splitter.feed(chunk)
    pieces += splitter.flush()
    reasoning = "".join(t for k, t in pieces if k == "reasoning")
    text = "".join(t for k, t in pieces if k == "text")
    assert reasoning == "Weighing options"
    assert text == "The answer is 42."
    assert strip_think("<think>x</think>Hello") == "Hello"
    assert strip_think("Plain <b>html</b> stays") == "Plain <b>html</b> stays"


def test_openai_stream_assembles_text_reasoning_and_tool_calls():
    body = sse(
        {"choices": [{"delta": {"reasoning_content": "hmm "}}]},
        {"choices": [{"delta": {"content": "Hello "}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "get_", "arguments": ""}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "datetime", "arguments": "{\"tz\":"}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "\"UTC\"}"}}]}, "finish_reason": "tool_calls"}]},
        {"usage": {"prompt_tokens": 10, "completion_tokens": 5}, "choices": []},
    )
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    client = OpenAICompatClient("http://localhost:1234/v1", "k-123", transport=httpx.MockTransport(handler), local=True)
    events = run(collect(client.stream("m", [{"role": "user", "content": "hi"}], tools=[{"type": "function"}])))
    kinds = [e["type"] for e in events]
    assert kinds[:2] == ["reasoning", "text"]
    calls = next(e for e in events if e["type"] == "tool_calls")["calls"]
    assert calls == [{"id": "c1", "name": "get_datetime", "arguments": '{"tz":"UTC"}'}]
    assert events[-1] == {"type": "done", "finish_reason": "tool_calls"}
    assert seen["body"]["tool_choice"] == "auto" and seen["auth"] == "Bearer k-123"


def test_openai_errors_are_classified_and_redacted():
    def handler(request):
        return httpx.Response(429, json={"error": {"message": "slow down sk-abcdefghijklmnopqrstuvwxyz"}})

    client = OpenAICompatClient("https://api.example.com/v1", "x", transport=httpx.MockTransport(handler))
    with pytest.raises(ModelError) as info:
        run(collect(client.stream("m", [{"role": "user", "content": "hi"}])))
    assert info.value.kind == "rate_limit" and info.value.retryable
    assert "sk-abcdef" not in str(info.value)
    error = classify_http(400, '{"error":{"message":"model does not support tools"}}', tools=True)
    assert error.kind == "tools_unsupported"
    assert classify_http(400, "maximum context length exceeded").kind == "context_length"
    assert classify_http(401, "bad key").kind == "auth"


def test_ollama_native_stream_and_message_translation():
    lines = [
        {"message": {"role": "assistant", "thinking": "plan"}, "done": False},
        {"message": {"role": "assistant", "content": "Hi"}, "done": False},
        {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "calc", "arguments": {"expression": "1+1"}}}]}, "done": False},
        {"done": True, "done_reason": "stop", "prompt_eval_count": 7, "eval_count": 3},
    ]
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, content="\n".join(json.dumps(l) for l in lines).encode())

    client = OllamaClient("http://localhost:11434/v1", transport=httpx.MockTransport(handler))
    history = [
        {"role": "user", "content": [{"type": "text", "text": "look"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}}]},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "t1", "function": {"name": "calc", "arguments": "{\"x\":1}"}}]},
        {"role": "tool", "tool_call_id": "t1", "content": "2"},
    ]
    events = run(collect(client.stream("qwen3", history, tools=[{"type": "function"}], num_ctx=16384)))
    assert client.base_url == "http://localhost:11434"
    body = captured["body"]
    assert body["options"]["num_ctx"] == 16384
    assert body["messages"][0]["images"] == ["QUJD"] and body["messages"][0]["content"] == "look"
    assert body["messages"][1]["tool_calls"][0]["function"]["arguments"] == {"x": 1}
    assert body["messages"][2]["tool_name"] == "calc"
    assert [e["type"] for e in events][:2] == ["reasoning", "text"]
    call = next(e for e in events if e["type"] == "tool_calls")["calls"][0]
    assert call["name"] == "calc" and json.loads(call["arguments"]) == {"expression": "1+1"}


def test_list_models_filters_free_openrouter_entries():
    payload = {"data": [
        {"id": "a/free-one:free", "context_length": 128000, "pricing": {"prompt": "0", "completion": "0"},
         "supported_parameters": ["tools"], "architecture": {"input_modalities": ["text", "image"]}},
        {"id": "b/paid", "context_length": 8000, "pricing": {"prompt": "0.001", "completion": "0.002"}},
    ]}
    client = OpenAICompatClient("https://openrouter.ai/api/v1", "k", discovery="openrouter", free_filter=True,
                                transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload)))
    models = run(client.list_models())
    assert [m["id"] for m in models] == ["a/free-one:free"]
    assert models[0]["tools"] and models[0]["vision"] and models[0]["context"] == 128000


def test_demo_client_streams_and_uses_time_tool():
    demo = DemoClient(delay=0)
    tools = [{"type": "function", "function": {"name": "get_datetime"}}]
    events = run(collect(demo.stream("maria-echo", [{"role": "user", "content": "What time is it?"}], tools=tools)))
    assert any(e["type"] == "tool_calls" for e in events)
    text = run(demo.complete("maria-echo", [{"role": "user", "content": "hello"}]))
    assert "Maria" in text or "visitor" in text


def test_router_routes_and_context(tmp_path):
    settings = Settings()
    settings.routing = "auto"
    settings.routes["agentic"] = ["ollama/qwen3", "openrouter/x:free"]
    settings.routes["general"] = ["ollama/llama3.2"]
    router = ModelRouter(lambda: settings, SecretStore(tmp_path / "s.json"))
    assert classify_task("Fix this Python traceback please") == "agentic"
    assert classify_task("hello there") == "fast"
    assert classify_task("Compare the trade-offs of two designs") == "reasoning"
    assert classify_task("x", has_images=True) == "vision"
    route, chain = router.candidates(text="write a python script")
    assert route == "agentic" and chain == ["ollama/qwen3", "openrouter/x:free"]
    route, chain = router.candidates(text="what is the capital of France")
    assert route == "general" and chain == ["ollama/llama3.2"]
    assert router.locality("ollama/qwen3") == "local"
    assert router.locality("openrouter/x:free") == "cloud"
    ok, reason = router.availability("openrouter/x:free")
    assert not ok and "API key" in reason
    settings.provider("ollama").model_info["qwen3"] = {"context": 40960}
    assert router.context_window("ollama/qwen3") == settings.context.ollama_num_ctx
    settings.routing = "manual"
    settings.active_model = "openrouter/x:free"
    assert router.candidates()[1] == ["openrouter/x:free"]


def test_token_estimates_are_monotonic():
    assert estimate_tokens("") == 0
    assert estimate_tokens("hello world " * 10) < estimate_tokens("hello world " * 20)
    assert estimate_tokens(truncate_to_tokens("word " * 1000, 50)) <= 50
