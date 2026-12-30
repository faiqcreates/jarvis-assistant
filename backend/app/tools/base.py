"""What a tool is, and the ways it can fail."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict


class Level(StrEnum):
    """Permission levels from SECURITY.md."""

    READ = "read"
    DRAFT = "draft"
    APPROVE = "approve"
    ROUTINE = "routine"


class ToolError(Exception):
    """A tool failed. The message is safe to show to the user and the model."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ToolRefused(ToolError):
    """The request is not allowed. Nothing was done."""


class ToolArgs(BaseModel):
    """Arguments come from the model, so extra fields and loose types are rejected."""

    model_config = ConfigDict(extra="forbid", strict=True)


@dataclass
class TurnContext:
    """What the policy knows about the message being answered."""

    user_message: str
    provider_is_local: bool
    # Asked with "Hey Jarvis", so it may be a TV or another person speaking.
    hands_free: bool = False
    # The "Hands-free search" switch is on, so a clear hands-free request may search the web.
    hands_free_search: bool = False
    # The words the user asked to search the web for. None: not a web search.
    web_query: str | None = None
    # Set once file names or contents have reached the model in this turn.
    untrusted_seen: bool = False
    # Characters of file text that may still go to the model in this turn.
    content_budget: int = 8000


@dataclass(frozen=True)
class ToolResult:
    data: dict[str, Any]  # goes to the model as JSON
    summary: str  # shown in the activity panel
    untrusted: bool = False  # contains file names or contents


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    level: Level
    args: type[ToolArgs]
    run: Callable[[Any, TurnContext], Awaitable[ToolResult]]
    target: Callable[[Any], str]  # what the call is about, for the activity panel
    # Extra rule for this tool. Raises ToolRefused.
    guard: Callable[[Any, TurnContext], None] | None = None
    for_model: bool = True  # False: started by the user's message, never offered to the model

    def schema(self) -> dict[str, Any]:
        params = self.args.model_json_schema()
        properties = {
            key: {k: v for k, v in value.items() if k != "title"}
            for key, value in params.get("properties", {}).items()
        }
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": params.get("required", []),
                },
            },
        }
