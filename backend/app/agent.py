"""Answers one message, running the tools the policy allows.

What a reply says about opening apps comes from the tool results (see app.claims).
"""

import asyncio
import json
import time
from dataclasses import dataclass, replace
from typing import Any

from app.activity import Activity
from app.audit import AuditLog
from app.claims import AppOutcome, check_reply
from app.model.base import (
    ChatMessage,
    ChatProvider,
    ChatResult,
    ProviderError,
    ToolCall,
    Usage,
)
from app.policy import ToolPolicy
from app.session import Session
from app.tools.base import ToolError, ToolRefused, TurnContext
from app.web.tavily import (
    HOW_TO_ASK,
    NO_SUMMARY,
    NOTHING_FOUND,
    WEB_TOOL,
    explain_search,
    summary_messages,
    without_links,
)

MAX_TOOL_CALLS = 4
APP_TOOL = "open_app"


@dataclass(frozen=True)
class Answer:
    result: ChatResult
    # What to remember after the user's message. App launches are kept as real tool steps:
    # with only "Notepad has been started" to go on, the model copies the sentence next time
    # and calls no tool. File results are never kept.
    history: tuple[ChatMessage, ...]
    from_files: bool = False  # the answer may contain file details


@dataclass(frozen=True)
class WebAnswer:
    result: ChatResult
    sent: str | None  # the words that went to Tavily, or None if nothing was sent
    sources: tuple[dict[str, Any], ...] = ()  # title, url, site and date, straight from Tavily
    cloud: bool = False  # the question and results were also sent to Groq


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
        self,
        provider: ChatProvider,
        messages: list[ChatMessage],
        text: str,
        session: Session,
        *,
        hands_free: bool = False,
        search_offered: bool = False,
    ) -> Answer:
        """Local models get tools. A cloud model gets none, but its claims are checked too."""
        outcomes: list[AppOutcome] = []
        steps: list[ChatMessage] = []
        context = TurnContext(text, provider_is_local=provider.is_local, hands_free=hands_free)
        if provider.is_local:
            result = await self._with_tools(provider, messages, context, session, outcomes, steps)
        else:
            result = await provider.chat(messages)
        checked = check_reply(text, result.text, outcomes, tools_available=provider.is_local)
        if provider.is_local:
            for name, code, message in checked.not_called:
                self._record_not_called(name, code, message, session)
        if checked.removed_claim:
            self._audit.record(
                "false_claim",
                "removed",
                session=session.label,
                provider=result.provider,
                model=result.model,
                detail="reply said an app was opened",
            )
        final = explain_search(checked.text) if search_offered else checked.text
        result = replace(result, text=final)
        # An answer can also repeat file details from an earlier answer it was shown.
        from_files = context.untrusted_seen or any(m.from_files for m in messages)
        return Answer(result, (*steps, ChatMessage("assistant", final)), from_files)

    async def web_answer(
        self,
        provider: ChatProvider,
        text: str,
        query: str | None,
        session: Session,
        writer: ChatProvider | None = None,
        explain: str = HOW_TO_ASK,
        *,
        hands_free: bool = False,
        hands_free_search: bool = False,
    ) -> WebAnswer:
        """Search for the user's words, then let the model summarise the results.

        The results are untrusted, so the model gets no tools, chat history or files here.
        Without a query nothing is sent and the reply is `explain`: the request was unclear, or
        hands-free without permission. A hands-free query needs the user's switch, and the policy
        layer checks it again.
        `writer` is the cloud model if the user chose it. It gets the same: the search words and
        the public results, nothing else.
        """
        fixed = ChatResult("", provider.name, provider.model)
        if query is None:
            return WebAnswer(replace(fixed, text=explain), None)
        context = TurnContext(
            text,
            provider_is_local=provider.is_local,
            hands_free=hands_free,
            hands_free_search=hands_free_search,
            web_query=query,
        )
        call = ToolCall(WEB_TOOL, {"query": query})
        data, item = await self._run(call, context, session)
        if item.status != "ok":
            sent = None if item.status == "refused" else query
            return WebAnswer(replace(fixed, text=item.message), sent)
        results = data["results"]
        if not results:
            return WebAnswer(replace(fixed, text=NOTHING_FOUND), query)
        sources = tuple({k: r[k] for k in ("title", "url", "site", "date")} for r in results)
        cloud = writer is not None
        try:
            result = await (writer or provider).chat(summary_messages(query, results))
        except ProviderError as err:
            return WebAnswer(
                replace(fixed, text=f"{NO_SUMMARY} {err.message}"), query, sources, cloud
            )
        summary = without_links(result.text) or NO_SUMMARY
        return WebAnswer(replace(result, text=summary, tool_calls=()), query, sources, cloud)

    def _record_not_called(self, name: str, code: str, message: str, session: Session) -> None:
        """The user asked for an app but the model called no tool: show that too."""
        known = self.policy.tool(APP_TOOL)
        item = session.activity.start(APP_TOOL, known.level.value if known else "none", name)
        item.message = message
        status = "refused" if code == "unknown_app" else "error"
        self._finish(item, status, code, bool(known), session, time.perf_counter())

    async def _with_tools(
        self,
        provider: ChatProvider,
        messages: list[ChatMessage],
        context: TurnContext,
        session: Session,
        outcomes: list[AppOutcome],
        steps: list[ChatMessage],
    ) -> ChatResult:
        messages = list(messages)
        prompt_tokens = completion_tokens = calls = 0
        while True:
            # Once the limit is reached the model gets no tools, so it has to answer.
            offered = self.policy.schemas(hands_free=context.hands_free)
            tools = offered if calls < MAX_TOOL_CALLS else None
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
                data, item = await self._run(call, context, session)
                content = json.dumps(data, ensure_ascii=False)
                answer = ChatMessage("tool", content, tool_name=call.name)
                messages.append(answer)
                if call.name == APP_TOOL:
                    ok = item.status == "ok"
                    outcomes.append(AppOutcome(item.target, ok, item.code, item.message))
                    if ok:
                        steps += [ChatMessage("assistant", "", tool_calls=(call,)), answer]

    async def _run(
        self, call: ToolCall, context: TurnContext, session: Session
    ) -> tuple[dict[str, Any], Activity]:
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
            return {"status": status, "message": err.message}, item
        except Exception:
            # A bug in a tool must not leave the entry "running" or leak details.
            item.message = "The tool failed."
            self._finish(item, "error", "tool_failed", bool(known), session, started)
            return {"status": "error", "message": item.message}, item
        context.untrusted_seen = context.untrusted_seen or result.untrusted
        item.message = result.summary
        self._finish(item, "ok", None, True, session, started)
        return result.data, item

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
