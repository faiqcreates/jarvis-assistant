"""Groq provider (free plan, synthetic data only).

Uses Groq's OpenAI-compatible REST API directly with httpx:
https://console.groq.com/docs/api-reference
"""

from typing import Any

import httpx
from pydantic import SecretStr

from app.model.base import ChatMessage, ChatResult, ProviderError, Usage

# Fixed, not configurable: the key is only ever sent to Groq.
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
MAX_COMPLETION_TOKENS = 1024
RATE_LIMIT_HEADERS = (
    "x-ratelimit-limit-requests",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-reset-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-tokens",
)

KEY_MESSAGE = "Groq key missing or invalid. Check GROQ_API_KEY in .env, then restart JARVIS."


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return float(response.headers["retry-after"])
    except (KeyError, ValueError):
        return None


def raise_for_groq_status(response: httpx.Response, model: str) -> None:
    """Turn an error status into a ProviderError with a safe message."""
    status = response.status_code
    if status < 400:
        return
    if status in (401, 403):
        raise ProviderError("auth", KEY_MESSAGE)
    if status == 404:
        raise ProviderError(
            "model_missing", f"Groq doesn't offer the model '{model}'. Change GROQ_MODEL in .env."
        )
    if status == 413:
        raise ProviderError("too_large", "That message is too long for Groq. Try a shorter one.")
    if status == 429:
        wait = _retry_after(response)
        when = f"in {wait:g} seconds" if wait is not None else "later"
        raise ProviderError(
            "rate_limited", f"Groq rate limit reached. Try again {when}.", retry_after=wait
        )
    if status == 498 or status >= 500:
        raise ProviderError("server_error", "Groq is having trouble right now. Try again later.")
    raise ProviderError("bad_request", f"Groq refused the request (HTTP {status}).")


class GroqProvider:
    name = "groq"
    is_local = False

    def __init__(self, api_key: SecretStr, model: str, client: httpx.AsyncClient) -> None:
        self._api_key = api_key
        self.model = model
        self._client = client
        self._model_checked = False

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key.get_secret_value()}"}

    async def _send(self, method: str, path: str, **kwargs: object) -> httpx.Response:
        if not self._api_key.get_secret_value().strip():
            raise ProviderError("auth", KEY_MESSAGE)
        try:
            return await self._client.request(
                method, f"{GROQ_BASE_URL}{path}", headers=self._headers(), **kwargs
            )
        except httpx.TimeoutException as exc:
            raise ProviderError("timeout", "Groq took too long to answer. Try again.") from exc
        except httpx.TransportError as exc:
            raise ProviderError(
                "offline", "Can't reach Groq. Check your internet connection."
            ) from exc

    async def check(self) -> None:
        """Confirm GROQ_MODEL is in Groq's current model list (done once per run)."""
        if self._model_checked:
            return
        response = await self._send("GET", "/models")
        raise_for_groq_status(response, self.model)
        try:
            ids = {item["id"] for item in response.json()["data"]}
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError("bad_response", "Groq sent an unexpected model list.") from exc
        if self.model not in ids:
            raise ProviderError(
                "model_missing",
                f"'{self.model}' isn't in Groq's current model list. Change GROQ_MODEL in .env.",
            )
        self._model_checked = True

    async def chat(
        self, messages: list[ChatMessage], tools: list[dict[str, Any]] | None = None
    ) -> ChatResult:
        if tools or any(m.role == "tool" for m in messages):
            # Tool results can hold file contents, which never go to a cloud model.
            raise ProviderError("privacy_blocked", "Tools only work with the local model.")
        await self.check()
        body: dict[str, object] = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_completion_tokens": MAX_COMPLETION_TOKENS,
            "stream": False,
        }
        if self.model.startswith("openai/gpt-oss"):
            # Reasoning models: keep thinking short so the answer fits and arrives fast.
            body["reasoning_effort"] = "low"
        response = await self._send("POST", "/chat/completions", json=body)
        raise_for_groq_status(response, self.model)
        rate_limit = {h: response.headers[h] for h in RATE_LIMIT_HEADERS if h in response.headers}
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("bad_response", "Groq sent an unexpected reply.") from exc
        if not isinstance(text, str) or not text.strip():
            raise ProviderError("bad_response", "Groq sent an empty reply. Try again.")
        return ChatResult(
            text=text.strip(),
            provider=self.name,
            model=self.model,
            usage=Usage(
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
            ),
            rate_limit=rate_limit,
        )
