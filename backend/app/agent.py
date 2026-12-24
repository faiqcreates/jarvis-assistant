"""Answers one message with the local model, running the tools the policy allows."""

import asyncio
import json
import time
from dataclasses import replace
from typing import Any

from app.activity import Activity
from app.audit import AuditLog
from app.model.base import ChatMessage, ChatProvider, ChatResult, ToolCall, Usage
from app.policy import ToolPolicy
from app.session import Session
from app.tools.base import ToolError, ToolRefused, TurnContext

MAX_TOOL_CALLS = 4


def _target(call: ToolCall) -> str:
    """What the model asked for, even if the request turns out to be invalid."""
    if isinstance(call.arguments, dict):
        return ", ".join(str(v) for v in call.arguments.values())
    return ""


class Agent:
    def __init__(self, policy: ToolPolicy, audit: AuditLog) -> None:
        self.policy = policy
        self._audit = audit

    async def answer(
        self, provider: ChatProvider, messages: list[ChatMessage], text: str, session: Session
    ) -> ChatResult:
        context = TurnContext(user_message=text, provider_is_local=provider.is_local)
        messages = list(messages)
        prompt_tokens = completion_tokens = calls = 0
        while True:
            # Once the limit is reached the model gets no tools, so it has to answer.
            tools = self.policy.schemas() if calls < MAX_TOOL_CALLS else None
            result = await provider.chat(messages, tools=tools)
            prompt_tokens += result.usage.prompt_tokens
            completion_tokens += result.usage.completion_tokens
            if not result.tool_calls or tools is None:
                usage = Usage(prompt_tokens, completion_tokens)
                return replace(result, usage=usage, tool_calls=())
            wanted = result.tool_calls[: MAX_TOOL_CALLS - calls]
            messages.append(ChatMessage("assistant", result.text, tool_calls=wanted))
            for call in wanted:
                calls += 1
                data = await self._run(call, context, session)
                content = json.dumps(data, ensure_ascii=False)
                messages.append(ChatMessage("tool", content, tool_name=call.name))

    async def _run(self, call: ToolCall, context: TurnContext, session: Session) -> dict[str, Any]:
        known = self.policy.tool(call.name)
        level = known.level.value if known else "none"
        item = session.activity.start(call.name, level, _target(call))
        started = time.perf_counter()
        try:
            tool, args = self.policy.check(call.name, call.arguments, context)
            item.target = tool.target(args)[:120]
            result = await tool.run(args, context)
        except asyncio.CancelledError:
            item.message = "Stopped"
            self._finish(item, "cancelled", None, bool(known), session, started)
            raise
        except ToolError as err:
            status = "refused" if isinstance(err, ToolRefused) else "error"
            item.message = err.message
            self._finish(item, status, err.code, bool(known), session, started)
            return {"status": status, "message": err.message}
        except Exception:
            # A bug in a tool must not leave the entry "running" or leak details.
            item.message = "The tool failed."
            self._finish(item, "error", "tool_failed", bool(known), session, started)
            return {"status": "error", "message": item.message}
        context.untrusted_seen = context.untrusted_seen or result.untrusted
        item.message = result.summary
        self._finish(item, "ok", None, True, session, started)
        return result.data

    def _finish(
        self,
        item: Activity,
        status: Any,
        code: str | None,
        known: bool,
        session: Session,
        started: float,
    ) -> None:
        item.status = status
        item.code = code
        # Metadata only: no file names, search words or names invented by the model.
        self._audit.record(
            "tool",
            status,
            session=session.label,
            error_code=code,
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail=f"tool={item.tool if known else 'unknown'} level={item.level}",
        )
