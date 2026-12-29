"""Web search status. The search itself is part of /api/chat (see app.web.tavily)."""

from typing import Any

from fastapi import APIRouter, Request

from app.security import SessionDep

router = APIRouter(prefix="/api/web")

LOCAL_ONLY = "Web search works only with the local model. Set LLM_PROVIDER=ollama in .env."


def web_problem(request: Request) -> tuple[int, str, str] | None:
    """Why web search can't be used: (HTTP status, code, message)."""
    state = request.app.state
    if not state.router.provider.is_local:
        return 403, "local_only", LOCAL_ONLY
    problem = state.web.problem()
    return (503, "web_not_ready", problem) if problem else None


def groq_problem(request: Request) -> str | None:
    """Why Groq can't write search answers. Never includes the key."""
    key = request.app.state.settings.groq_api_key.get_secret_value().strip()
    if request.app.state.web_writer is None or not key or not key.isascii() or " " in key:
        return "To use Groq for search answers, put GROQ_API_KEY in .env, then restart JARVIS."
    return None


@router.get("/status")
async def status(request: Request, session: SessionDep) -> dict[str, Any]:
    problem = web_problem(request)
    groq = groq_problem(request)
    return {
        "ready": problem is None,
        "problem": problem[2] if problem else None,
        "groq_ready": groq is None,
        "groq_problem": groq,
    }
