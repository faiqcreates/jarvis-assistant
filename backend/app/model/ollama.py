"""Ollama provider (local model, used for private data).

API: https://docs.ollama.com/api/chat
"""

from typing import Any

import httpx

from app.model.base import ChatMessage, ChatResult, ProviderError, ToolCall, Usage

MAX_COMPLETION_TOKENS = 1024
# Ollama's default (about 4,000 tokens) is too small for a chat plus file text, and it drops
# the start of the conversation without an error.
CONTEXT_TOKENS = 8192
NOT_RUNNING = "Ollama isn't running. Start the Ollama app, then try again."


def _message(message: ChatMessage) -> dict[str, Any]:
    data: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        data["tool_calls"] = [
            {"function": {"name": c.name, "arguments": c.arguments}} for c in message.tool_calls
        ]
    if message.tool_name is not None:
        data["tool_name"] = message.tool_name
    return data


def _tool_calls(message: dict[str, Any]) -> tuple[ToolCall, ...]:
    calls = []
    for item in message.get("tool_calls") or []:
        function = item["function"]
        calls.append(ToolCall(str(function["name"]), function.get("arguments")))
    return tuple(calls)


class OllamaProvider:
    name = "ollama"
    is_local = True

    def __init__(self, base_url: str, model: str, client: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self.model = model
        self._client = client

    def _missing(self) -> ProviderError:
        return ProviderError(
            "model_missing",
            f"The local model '{self.model}' isn't downloaded. Run: ollama pull {self.model}",
        )

    async def _send(self, method: str, path: str, **kwargs: object) -> httpx.Response:
        try:
            return await self._client.request(method, f"{self._base_url}{path}", **kwargs)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                "timeout", "The local model took too long. Try a shorter message."
            ) from exc
        except httpx.TransportError as exc:
            raise ProviderError("not_running", NOT_RUNNING) from exc

    async def check(self) -> None:
        """Confirm the model is downloaded and runs here, not on Ollama's cloud."""
        response = await self._send("GET", "/api/tags")
        if response.status_code >= 400:
            raise ProviderError("server_error", f"Ollama returned HTTP {response.status_code}.")
        try:
            models = {m["name"]: m for m in response.json().get("models", [])}
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ProviderError("bad_response", "Ollama sent an unexpected model list.") from exc
        if self.model not in models:
            raise self._missing()
        if models[self.model].get("remote_host") or models[self.model].get("remote_model"):
            raise ProviderError(
                "not_local",
                f"'{self.model}' runs on Ollama's cloud, not on this computer. "
                "Choose a downloaded model for OLLAMA_MODEL in .env.",
            )

    async def chat(
        self, messages: list[ChatMessage], tools: list[dict[str, Any]] | None = None
    ) -> ChatResult:
        await self.check()  # every time: a name can be re-pointed while JARVIS runs
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [_message(m) for m in messages],
            "stream": False,
            "think": False,  # thinking is slow on this CPU; we only want the answer
            "options": {"num_predict": MAX_COMPLETION_TOKENS, "num_ctx": CONTEXT_TOKENS},
        }
        if tools:
            body["tools"] = tools
        response = await self._send("POST", "/api/chat", json=body)
        if response.status_code == 404:
            raise self._missing()
        if response.status_code >= 400:
            raise ProviderError("server_error", f"Ollama returned HTTP {response.status_code}.")
        try:
            data = response.json()
            text = data["message"].get("content") or ""
            tool_calls = _tool_calls(data["message"])
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ProviderError("bad_response", "Ollama sent an unexpected reply.") from exc
        if not isinstance(text, str) or not (text.strip() or tool_calls):
            raise ProviderError("bad_response", "The local model sent an empty reply. Try again.")
        return ChatResult(
            text=text.strip(),
            provider=self.name,
            model=self.model,
            usage=Usage(
                prompt_tokens=int(data.get("prompt_eval_count", 0)),
                completion_tokens=int(data.get("eval_count", 0)),
            ),
            tool_calls=tool_calls,
        )
