"""Ollama provider against fake HTTP responses."""

import json

import httpx
import pytest

from app.model.base import ChatMessage, ProviderError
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


def provider_with(handler) -> OllamaProvider:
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
        await provider_with(handler).check()
    assert info.value.code == "model_missing"
    assert "ollama pull qwen3:1.7b" in info.value.message


async def test_check_passes_when_model_present() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"name": MODEL}]})

    await provider_with(handler).check()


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
