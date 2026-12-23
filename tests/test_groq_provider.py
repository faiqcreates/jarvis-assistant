"""Groq provider against fake HTTP responses (httpx.MockTransport)."""

import json

import httpx
import pytest
from pydantic import SecretStr

from app.model.base import ChatMessage, ProviderError
from app.model.groq import GroqProvider
from conftest import FAKE_KEY

pytestmark = pytest.mark.anyio

MODEL = "openai/gpt-oss-20b"
MODELS_OK = {"object": "list", "data": [{"id": MODEL}, {"id": "openai/gpt-oss-120b"}]}
CHAT_OK = {
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "model": MODEL,
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": " Hi there. "},
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
}
MESSAGES = [ChatMessage("system", "sys"), ChatMessage("user", "hello")]


def provider_with(handler, key: str = FAKE_KEY, model: str = MODEL) -> GroqProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return GroqProvider(SecretStr(key), model, client)


def router(chat_response: httpx.Response, seen: list[httpx.Request] | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if request.url.path == "/openai/v1/models":
            return httpx.Response(200, json=MODELS_OK)
        return chat_response

    return handler


async def test_success_returns_text_usage_and_rate_limit_headers() -> None:
    seen: list[httpx.Request] = []
    headers = {"x-ratelimit-remaining-requests": "99", "x-ratelimit-remaining-tokens": "7900"}
    provider = provider_with(router(httpx.Response(200, json=CHAT_OK, headers=headers), seen))

    result = await provider.chat(MESSAGES)

    assert result.text == "Hi there."
    assert (result.usage.prompt_tokens, result.usage.completion_tokens) == (12, 3)
    assert result.rate_limit == headers
    chat_request = seen[-1]
    assert str(chat_request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert chat_request.headers["authorization"] == f"Bearer {FAKE_KEY}"
    body = json.loads(chat_request.content)
    assert body["model"] == MODEL
    assert body["max_completion_tokens"] == 1024
    assert body["reasoning_effort"] == "low"
    assert body["messages"][1] == {"role": "user", "content": "hello"}


async def test_model_list_checked_before_first_chat_and_only_once() -> None:
    seen: list[httpx.Request] = []
    provider = provider_with(router(httpx.Response(200, json=CHAT_OK), seen))

    await provider.chat(MESSAGES)
    await provider.chat(MESSAGES)

    paths = [r.url.path for r in seen]
    assert paths == [
        "/openai/v1/models",
        "/openai/v1/chat/completions",
        "/openai/v1/chat/completions",
    ]


async def test_model_not_in_list_refuses_without_sending_chat() -> None:
    seen: list[httpx.Request] = []
    provider = provider_with(
        router(httpx.Response(200, json=CHAT_OK), seen), model="llama-3.1-8b-instant"
    )

    with pytest.raises(ProviderError) as info:
        await provider.chat(MESSAGES)

    assert info.value.code == "model_missing"
    assert "GROQ_MODEL" in info.value.message
    assert [r.url.path for r in seen] == ["/openai/v1/models"]


async def test_non_reasoning_model_has_no_reasoning_effort() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "some-other-model"}]})
        return httpx.Response(200, json=CHAT_OK)

    await provider_with(handler, model="some-other-model").chat(MESSAGES)
    assert "reasoning_effort" not in json.loads(seen[-1].content)


async def test_missing_key_fails_without_any_request() -> None:
    seen: list[httpx.Request] = []
    provider = provider_with(router(httpx.Response(200, json=CHAT_OK), seen), key="  ")

    with pytest.raises(ProviderError) as info:
        await provider.chat(MESSAGES)

    assert info.value.code == "auth"
    assert seen == []


async def test_invalid_or_expired_key_gives_clear_message_without_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "error": {"message": f"Invalid API Key {FAKE_KEY}", "type": "invalid_request_error"}
            },
        )

    with pytest.raises(ProviderError) as info:
        await provider_with(handler).chat(MESSAGES)

    assert info.value.code == "auth"
    assert "GROQ_API_KEY" in info.value.message
    assert FAKE_KEY not in info.value.message
    assert FAKE_KEY not in str(info.value)


async def test_rate_limit_uses_retry_after() -> None:
    limited = httpx.Response(
        429,
        headers={"retry-after": "7", "x-ratelimit-remaining-requests": "0"},
        json={"error": {"message": "Rate limit reached", "type": "requests"}},
    )
    with pytest.raises(ProviderError) as info:
        await provider_with(router(limited)).chat(MESSAGES)

    assert info.value.code == "rate_limited"
    assert info.value.retry_after == 7
    assert "7 seconds" in info.value.message


async def test_rate_limit_without_retry_after() -> None:
    with pytest.raises(ProviderError) as info:
        await provider_with(router(httpx.Response(429))).chat(MESSAGES)
    assert info.value.code == "rate_limited"
    assert info.value.retry_after is None
    assert "later" in info.value.message


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (413, "too_large"),
        (498, "server_error"),
        (500, "server_error"),
        (503, "server_error"),
        (400, "bad_request"),
    ],
)
async def test_error_statuses_map_to_codes(status: int, code: str) -> None:
    with pytest.raises(ProviderError) as info:
        await provider_with(router(httpx.Response(status, text="secret-ish body"))).chat(MESSAGES)
    assert info.value.code == code
    assert "secret-ish body" not in info.value.message


async def test_no_internet() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("getaddrinfo failed", request=request)

    with pytest.raises(ProviderError) as info:
        await provider_with(handler).chat(MESSAGES)
    assert info.value.code == "offline"
    assert "internet" in info.value.message


async def test_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(ProviderError) as info:
        await provider_with(handler).chat(MESSAGES)
    assert info.value.code == "timeout"


@pytest.mark.parametrize(
    "payload",
    [
        {"choices": []},
        {"choices": [{"message": {"content": None}}]},
        {"choices": [{"message": {"content": "   "}}]},
        {"unexpected": True},
    ],
)
async def test_bad_or_empty_reply(payload: dict) -> None:
    with pytest.raises(ProviderError) as info:
        await provider_with(router(httpx.Response(200, json=payload))).chat(MESSAGES)
    assert info.value.code == "bad_response"
