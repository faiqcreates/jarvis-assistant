"""Builds the FastAPI app."""

import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from app.agent import Agent
from app.api import activity as activity_api
from app.api import audit as audit_api
from app.api import chat as chat_api
from app.api import voice as voice_api
from app.api import wake as wake_api
from app.api import web as web_api
from app.audit import AuditLog
from app.config import PROJECT_ROOT, Settings
from app.model.base import ChatProvider
from app.model.groq import GroqProvider
from app.model.ollama import OllamaProvider
from app.model.router import ModelRouter
from app.policy import ToolPolicy
from app.security import (
    AUTH_COOKIE,
    LOGIN_HELP,
    SID_COOKIE,
    AccessPolicy,
    ApiError,
    error_response,
    install_security,
)
from app.session import MAX_MESSAGE_CHARS, SessionStore
from app.tools import apps
from app.tools.files import FileTools
from app.tools.paths import AllowedFolder
from app.voice.base import Transcriber
from app.voice.wake import HandsFree, model_folder
from app.voice.whisper import WhisperTranscriber
from app.web.tavily import WebSearch

FRONTEND_DIR = PROJECT_ROOT / "frontend"


def build_provider(settings: Settings, client: httpx.AsyncClient) -> ChatProvider:
    if settings.llm_provider == "ollama":
        return OllamaProvider(settings.ollama_url, settings.ollama_model, client)
    return GroqProvider(settings.groq_api_key, settings.groq_model, client)


def create_app(
    settings: Settings,
    *,
    token: str,
    provider: ChatProvider | None = None,
    audit: AuditLog | None = None,
    transcriber: Transcriber | None = None,
    launcher: Callable[[str], None] = apps.launch,
    hands_free: HandsFree | None = None,
    web_client: httpx.AsyncClient | None = None,
    web_writer: ChatProvider | None = None,
) -> FastAPI:
    owned_client: httpx.AsyncClient | None = None
    if provider is None:
        owned_client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.jarvis_request_timeout, connect=10.0)
        )
        provider = build_provider(settings, owned_client)
        web_writer = web_writer or GroqProvider(
            settings.groq_api_key, settings.groq_model, owned_client
        )
    # Cheap to create: the speech model loads on first use.
    transcriber = transcriber or WhisperTranscriber(
        settings.jarvis_data_dir, settings.stt_model, settings.stt_threads
    )
    audit_log = audit or AuditLog(settings.jarvis_data_dir / "jarvis.db")

    web = WebSearch(settings.tavily_api_key, audit_log, web_client)
    folder = AllowedFolder(settings.jarvis_allowed_folder)
    policy = ToolPolicy(
        [*FileTools(folder).tools(), *apps.AppTools(launcher).tools(), *web.tools()]
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        audit_log.record("server_start", "ok", provider=provider.name, model=provider.model)
        yield
        if owned_client is not None:
            await owned_client.aclose()
        await web.aclose()

    # No /docs or /openapi.json: less surface on a local server.
    app = FastAPI(
        title="JARVIS", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.settings = settings
    app.state.router = ModelRouter(provider)
    app.state.audit = audit_log
    app.state.agent = Agent(policy, audit_log)
    app.state.folder = folder
    app.state.transcriber = transcriber
    # Off until the user turns it on. The wake word model loads then.
    app.state.hands_free = hands_free or HandsFree(model_folder(settings.jarvis_data_dir))
    app.state.web = web
    # Groq. Used only to summarise a web search, and only while its own switch is on.
    app.state.web_writer = web_writer
    app.state.sessions = SessionStore()
    app.state.policy = AccessPolicy(token, settings.jarvis_port)
    app.state.last_rate_limit = {}

    install_security(app)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, err: ApiError) -> JSONResponse:
        return error_response(err)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, err: RequestValidationError) -> JSONResponse:
        return error_response(
            ApiError(422, "invalid", f"Messages must be 1 to {MAX_MESSAGE_CHARS} characters.")
        )

    app.include_router(chat_api.router)
    app.include_router(audit_api.router)
    app.include_router(activity_api.router)
    app.include_router(voice_api.router)
    app.include_router(wake_api.router)
    app.include_router(web_api.router)
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    @app.get("/", include_in_schema=False)
    async def index(request: Request, t: str | None = None) -> Response:
        policy: AccessPolicy = request.app.state.policy
        if t is not None:
            if not policy.token_ok(t):
                audit_log.record("access_denied", "refused", detail="bad_token")
                return HTMLResponse(LOGIN_HELP, status_code=401)
            # Swap the one-time link for cookies, then drop the token from the address bar.
            response = RedirectResponse("/", status_code=303)
            cookie = {"httponly": True, "samesite": "strict", "path": "/"}
            response.set_cookie(AUTH_COOKIE, t, **cookie)
            response.set_cookie(SID_COOKIE, secrets.token_urlsafe(24), **cookie)
            audit_log.record("login", "ok")
            return response
        if not policy.token_ok(request.cookies.get(AUTH_COOKIE)):
            return HTMLResponse(LOGIN_HELP, status_code=401)
        return FileResponse(FRONTEND_DIR / "index.html")

    return app
