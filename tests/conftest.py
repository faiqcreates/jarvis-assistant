"""Shared test helpers. Tests never use real keys, the network or Ollama."""

import asyncio
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from app.audit import AuditLog
from app.config import Settings
from app.main import create_app
from app.model.base import ChatMessage, ChatProvider, ChatResult, ProviderError, ToolCall, Usage
from app.voice.base import VoiceError
from app.voice.wake import HandsFree

TOKEN = secrets.token_urlsafe(32)
FAKE_KEY = "gsk_FAKE_test_key_not_real_0123456789abcdef"
BASE = "http://127.0.0.1:8765"
ORIGIN = BASE

ENV_VARS = (
    "LLM_PROVIDER",
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "TAVILY_API_KEY",
    "OLLAMA_URL",
    "OLLAMA_MODEL",
    "JARVIS_PORT",
    "JARVIS_DATA_DIR",
    "JARVIS_REQUEST_TIMEOUT",
    "STT_MODEL",
    "STT_THREADS",
    "JARVIS_ALLOWED_FOLDER",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure a developer's real environment can't leak into tests."""
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def make_settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {"groq_api_key": FAKE_KEY, "jarvis_data_dir": tmp_path}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # never read the real .env


class FakeProvider:
    """Stands in for Groq or Ollama. Records what it was sent."""

    def __init__(
        self,
        *,
        name: str = "groq",
        is_local: bool = False,
        reply: str = "Hello from the fake model.",
        error: ProviderError | None = None,
        block: bool = False,
        rate_limit: dict[str, str] | None = None,
        script: list[ToolCall | list[ToolCall]] | None = None,
    ) -> None:
        self.name = name
        self.model = "fake-model"
        self.is_local = is_local
        self.reply = reply
        self.error = error
        self.block = block
        self.rate_limit = rate_limit or {}
        self.script = list(script or [])  # tool requests to make, one step at a time
        self.offered: list[list[str]] = []  # names of the tools offered in each call
        self.calls: list[list[ChatMessage]] = []
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.was_cancelled = False

    async def check(self) -> None:
        return None

    async def chat(self, messages: list[ChatMessage], tools: list | None = None) -> ChatResult:
        self.calls.append(list(messages))
        self.offered.append([t["function"]["name"] for t in tools or []])
        self.started.set()
        if self.block:
            try:
                await self.release.wait()
            except asyncio.CancelledError:
                self.was_cancelled = True
                raise
        if self.error is not None:
            raise self.error
        wanted: tuple[ToolCall, ...] = ()
        if self.script and tools:
            step = self.script.pop(0)
            wanted = (step,) if isinstance(step, ToolCall) else tuple(step)
        return ChatResult(
            text="" if wanted else self.reply,
            tool_calls=wanted,
            provider=self.name,
            model=self.model,
            usage=Usage(prompt_tokens=5, completion_tokens=7),
            rate_limit=self.rate_limit,
        )


class FakeTranscriber:
    """Stands in for faster-whisper. Records the audio it was sent."""

    model = "fake-stt"

    def __init__(
        self,
        *,
        text: str = "What is on my list today?",
        error: VoiceError | None = None,
        problem: VoiceError | None = None,
        block: bool = False,
    ) -> None:
        self.text = text
        self.error = error
        self._problem = problem
        self.block = block
        self.calls: list[bytes] = []
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    def problem(self) -> VoiceError | None:
        return self._problem

    async def transcribe(self, pcm: bytes) -> str:
        self.calls.append(pcm)
        self.started.set()
        if self.block:
            await self.release.wait()
        if self.error or self._problem:
            raise self.error or self._problem
        return self.text


class FakeDetector:
    """The score is taken from a list, then 0. Records the sound it was given."""

    def __init__(self, scores: list[float] | None = None) -> None:
        self.scores = scores or []
        self.heard: list[bytes] = []
        self.resets = 0

    def reset(self) -> None:
        self.resets += 1

    def score(self, pcm: bytes) -> float:
        self.heard.append(pcm)
        return self.scores.pop(0) if self.scores else 0.0


def no_launch(exe: str) -> None:
    raise AssertionError(f"a test tried to start {exe}")


def build_app(
    tmp_path: Path,
    provider: FakeProvider,
    transcriber: FakeTranscriber | None = None,
    launcher: Callable[[str], None] | None = None,
    hands_free: HandsFree | None = None,
    web_client: httpx.AsyncClient | None = None,
    web_writer: ChatProvider | None = None,
    **settings: object,
) -> tuple[FastAPI, AuditLog]:
    audit = AuditLog(tmp_path / "jarvis.db")
    app = create_app(
        make_settings(tmp_path, **settings),
        token=TOKEN,
        provider=provider,
        audit=audit,
        transcriber=transcriber or FakeTranscriber(),
        launcher=launcher or no_launch,
        hands_free=hands_free,
        web_client=web_client,
        web_writer=web_writer,
    )
    return app, audit


@asynccontextmanager
async def open_client(
    app: FastAPI, *, login: bool = True, origin: str | None = ORIGIN
) -> AsyncIterator[httpx.AsyncClient]:
    headers = {"Origin": origin} if origin else {}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=BASE, headers=headers) as client:
        if login:
            response = await client.get(f"/?t={TOKEN}")
            assert response.status_code == 303
        yield client
