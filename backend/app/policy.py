"""The policy layer: every tool request from the model passes through `check`.

Anything not explicitly allowed is refused. Decisions use only fixed rules and the user's
own message, never text from the model or from files.
"""

from collections.abc import Iterable
from typing import Any

from pydantic import ValidationError

from app.tools.base import Level, Tool, ToolArgs, ToolRefused, TurnContext

# Draft and approve tools need the approval screen, which doesn't exist yet (Phase 4).
ALLOWED_LEVELS = frozenset({Level.READ, Level.ROUTINE})
# Anyone in the room can speak after "Hey Jarvis", so a new tool is refused unless listed here.
HANDS_FREE_TOOLS = frozenset({"open_app"})
# Allowed as well while the "Hands-free search" switch is on. The tool's own guard still applies.
HANDS_FREE_SEARCH_TOOLS = HANDS_FREE_TOOLS | {"web_search"}


class ToolPolicy:
    def __init__(self, tools: Iterable[Tool]) -> None:
        self._tools = {tool.name: tool for tool in tools}

    def tool(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def schemas(self, *, hands_free: bool = False) -> list[dict[str, Any]]:
        """Only tools that could be allowed are offered to the model."""
        return [
            tool.schema()
            for tool in self._tools.values()
            if tool.for_model
            and tool.level in ALLOWED_LEVELS
            and (not hands_free or tool.name in HANDS_FREE_TOOLS)
        ]

    def check(self, name: str, arguments: Any, context: TurnContext) -> tuple[Tool, ToolArgs]:
        """Return the tool and its checked arguments, or raise ToolRefused."""
        if not context.provider_is_local:
            raise ToolRefused("local_only", "Tools only work with the local model.")
        tool = self._tools.get(name)
        if tool is None:
            raise ToolRefused("unknown_tool", "There is no such tool.")
        allowed = HANDS_FREE_SEARCH_TOOLS if context.hands_free_search else HANDS_FREE_TOOLS
        if context.hands_free and tool.name not in allowed:
            raise ToolRefused("hands_free", "Not allowed hands-free. Hold to talk or type instead.")
        if tool.level not in ALLOWED_LEVELS:
            raise ToolRefused("needs_approval", "That needs approval, which isn't available yet.")
        try:
            args = tool.args.model_validate(arguments)
        except ValidationError as exc:
            raise ToolRefused("bad_arguments", "The request had invalid arguments.") from exc
        if tool.guard is not None:
            tool.guard(args, context)
        return tool, args
