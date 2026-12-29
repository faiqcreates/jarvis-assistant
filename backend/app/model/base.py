"""The provider interface shared by Groq, Ollama and the test fakes."""

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class ToolCall:
    """A request from the model. Untrusted until the policy layer has checked it."""

    name: str
    arguments: Any


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str
    tool_calls: tuple[ToolCall, ...] = ()  # assistant messages that ask for tools
    tool_name: str | None = None  # tool messages: which tool answered
    # May contain file details. Kept out of hands-free requests.
    from_files: bool = field(default=False, compare=False)


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass(frozen=True)
class ChatResult:
    text: str
    provider: str
    model: str
    usage: Usage = field(default_factory=Usage)
    # Groq's x-ratelimit-* response headers, if any. Never contains secrets.
    rate_limit: dict[str, str] = field(default_factory=dict)
    tool_calls: tuple[ToolCall, ...] = ()


class ProviderError(Exception):
    """A failure with a stable code and a message that is safe to show the user.

    Messages never include response bodies or secrets.
    """

    def __init__(self, code: str, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retry_after = retry_after


class ChatProvider(Protocol):
    name: str
    model: str
    is_local: bool

    async def check(self) -> None:
        """Confirm the provider is reachable and the model is available."""

    async def chat(
        self, messages: list[ChatMessage], tools: list[dict[str, Any]] | None = None
    ) -> ChatResult:
        """Send the conversation and return the reply. Only local models may get tools."""
