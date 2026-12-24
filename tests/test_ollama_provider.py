"""Ollama provider against fake HTTP responses."""

import json

import httpx
import pytest

from app.model.base import ChatMessage, ProviderError, ToolCall
from app.model.ollama import OllamaProvider

pytestmark = pytest.mark.anyio

BASE = "http://127.0.0.1:11434"
MODEL = "qwen3:1.7b"
MESSAGES = [ChatMessage("system", "sys"), ChatMessage("user", "hello")]
CHAT_OK = {
    "model": MODEL,
    "message": {"role": "assistant", "content": "Local hello."},
    "done": True,
    "prompt_eval_count": 11,
    "eval_count": 18,
    "eval_duration": 52479709,
}


def provider_with(handler, entry: dict | None = None) -> OllamaProvider:
    """`handler` answers /api/chat. The model list is answered here: chat checks it first."""

    def route(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODEL, **(entry or {})}]})
        return handler(request)

    return raw_provider(route)


def raw_provider(handler) -> OllamaProvider:
    return OllamaProvider(BASE, MODEL, httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_success_sends_think_false_and_reads_token_counts() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=CHAT_OK)

    result = await provider_with(handler).chat(MESSAGES)

    assert result.text == "Local hello."
    assert (result.usage.prompt_tokens, result.usage.completion_tokens) == (11, 18)
    assert str(seen[0].url) == f"{BASE}/api/chat"
    body = json.loads(seen[0].content)
    assert body["stream"] is False
    assert body["think"] is False
    assert body["model"] == MODEL


async def test_not_running() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ProviderError) as info:
        await provider_with(handler).chat(MESSAGES)
    assert info.value.code == "not_running"
    assert "Start the Ollama app" in info.value.message


async def test_check_reports_missing_model_with_pull_command() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"name": "qwen3:4b"}]})

    with pytest.raises(ProviderError) as info:
        await raw_provider(handler).check()
    assert info.value.code == "model_missing"
    assert "ollama pull qwen3:1.7b" in info.value.message


async def test_check_passes_when_model_present() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"name": MODEL}]})

    await raw_provider(handler).check()


@pytest.mark.parametrize(
    "remote", [{"remote_host": "https://ollama.com"}, {"remote_model": "big-model"}]
)
async def test_model_on_ollamas_cloud_gets_nothing(remote: dict) -> None:
    """Ollama on localhost can still forward to its cloud, so the message must not be sent."""
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json=CHAT_OK)

    with pytest.raises(ProviderError) as info:
        await provider_with(handler, entry=remote).chat(MESSAGES)
    assert info.value.code == "not_local"
    assert sent == []


async def test_tool_request_and_result_format() -> None:
    seen: list[dict] = []
    call = {"function": {"name": "read_file", "arguments": {"path": "a.txt"}}}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        message = {"role": "assistant", "content": "", "tool_calls": [call]}
        return httpx.Response(200, json={"message": message})

    tools = [{"type": "function", "function": {"name": "read_file"}}]
    history = [
        *MESSAGES,
        ChatMessage("assistant", "", tool_calls=(ToolCall("read_file", {"path": "a.txt"}),)),
        ChatMessage("tool", "{}", tool_name="read_file"),
    ]
    result = await provider_with(handler).chat(history, tools=tools)

    assert result.tool_calls == (ToolCall("read_file", {"path": "a.txt"}),)
    assert seen[0]["tools"] == tools
    assert seen[0]["options"]["num_ctx"] == 8192
    assert seen[0]["messages"][2]["tool_calls"] == [call]
    assert seen[0]["messages"][3] == {"role": "tool", "content": "{}", "tool_name": "read_file"}


async def test_malformed_tool_call_is_a_clear_error() -> None:
    bad = {"message": {"role": "assistant", "content": "", "tool_calls": [{"nope": 1}]}}
    with pytest.raises(ProviderError) as info:
        await provider_with(lambda r: httpx.Response(200, json=bad)).chat(MESSAGES)
    assert info.value.code == "bad_response"


async def test_chat_404_means_model_missing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": f"model '{MODEL}' not found"})

    with pytest.raises(ProviderError) as info:
        await provider_with(handler).chat(MESSAGES)
    assert info.value.code == "model_missing"


async def test_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ProviderError) as info:
        await provider_with(handler).chat(MESSAGES)
    assert info.value.code == "timeout"


async def test_server_error_and_empty_reply() -> None:
    with pytest.raises(ProviderError) as info:
        await provider_with(lambda r: httpx.Response(500)).chat(MESSAGES)
    assert info.value.code == "server_error"

    empty = {"message": {"role": "assistant", "content": ""}}
    with pytest.raises(ProviderError) as info:
        await provider_with(lambda r: httpx.Response(200, json=empty)).chat(MESSAGES)
    assert info.value.code == "bad_response"
