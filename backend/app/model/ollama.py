"""Ollama provider (local model, used for private data).

API: https://docs.ollama.com/api/chat
"""

import httpx

from app.model.base import ChatMessage, ChatResult, ProviderError, Usage

MAX_COMPLETION_TOKENS = 1024
NOT_RUNNING = "Ollama isn't running. Start the Ollama app, then try again."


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
        response = await self._send("GET", "/api/tags")
        if response.status_code >= 400:
            raise ProviderError("server_error", f"Ollama returned HTTP {response.status_code}.")
        try:
            names = {m["name"] for m in response.json().get("models", [])}
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ProviderError("bad_response", "Ollama sent an unexpected model list.") from exc
        if self.model not in names:
            raise self._missing()

    async def chat(self, messages: list[ChatMessage]) -> ChatResult:
        body = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "think": False,  # thinking is slow on this CPU; we only want the answer
            "options": {"num_predict": MAX_COMPLETION_TOKENS},
        }
        response = await self._send("POST", "/api/chat", json=body)
        if response.status_code == 404:
            raise self._missing()
        if response.status_code >= 400:
            raise ProviderError("server_error", f"Ollama returned HTTP {response.status_code}.")
        try:
            data = response.json()
            text = data["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError("bad_response", "Ollama sent an unexpected reply.") from exc
        if not isinstance(text, str) or not text.strip():
            raise ProviderError("bad_response", "The local model sent an empty reply. Try again.")
        return ChatResult(
            text=text.strip(),
            provider=self.name,
            model=self.model,
            usage=Usage(
                prompt_tokens=int(data.get("prompt_eval_count", 0)),
                completion_tokens=int(data.get("eval_count", 0)),
            ),
        )
