"""Chat endpoint: success, history, errors, rate limits and audit entries."""

import logging
import sqlite3

import pytest

from app.api.chat import SYSTEM_PROMPT
from app.model.base import ProviderError
from app.model.groq import KEY_MESSAGE
from conftest import FAKE_KEY, FakeProvider, build_app, open_client

pytestmark = pytest.mark.anyio


async def test_chat_success_logs_metadata_and_counts_usage(tmp_path) -> None:
    provider = FakeProvider(rate_limit={"x-ratelimit-remaining-requests": "42"})
    app, audit = build_app(tmp_path, provider)
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "  Hello JARVIS  "})
        usage = (await client.get("/api/usage")).json()
        log = (await client.get("/api/audit")).json()["events"]

    assert r.status_code == 200
    body = r.json()
    assert body == {
        "status": "ok",
        "reply": "Hello from the fake model.",
        "provider": "groq",
        "model": "fake-model",
        "usage": {"prompt_tokens": 5, "completion_tokens": 7},
        "offer": None,
        "web": None,
    }
    sent = provider.calls[0]
    assert sent[0].role == "system" and sent[0].content == SYSTEM_PROMPT
    assert sent[-1].role == "user" and sent[-1].content == "Hello JARVIS"

    assert usage["today"][0]["requests"] == 1
    assert usage["today"][0]["completion_tokens"] == 7
    assert usage["rate_limit"] == {"x-ratelimit-remaining-requests": "42"}

    chat_event = next(e for e in log if e["event"] == "chat")
    assert chat_event["status"] == "ok"
    assert chat_event["provider"] == "groq"
    assert chat_event["prompt_tokens"] == 5
    assert chat_event["latency_ms"] >= 0


async def test_history_is_sent_and_reset_clears_it(tmp_path) -> None:
    provider = FakeProvider()
    app, _ = build_app(tmp_path, provider)
    async with open_client(app) as client:
        await client.post("/api/chat", json={"message": "first"})
        await client.post("/api/chat", json={"message": "second"})
        assert [m.content for m in provider.calls[1][1:]] == [
            "first",
            "Hello from the fake model.",
            "second",
        ]
        assert (await client.post("/api/reset")).json() == {"status": "ok"}
        await client.post("/api/chat", json={"message": "third"})
    assert [m.content for m in provider.calls[2][1:]] == ["third"]


async def test_rate_limit_is_handled(tmp_path) -> None:
    """Phase 1 'done when': a rate-limit response is handled."""
    error = ProviderError("rate_limited", "Groq rate limit reached. Try again in 7 seconds.", 7.0)
    app, audit = build_app(tmp_path, FakeProvider(error=error))
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "hi"})

    assert r.status_code == 429
    assert r.headers["retry-after"] == "7"
    assert r.json() == {
        "status": "error",
        "code": "rate_limited",
        "message": "Groq rate limit reached. Try again in 7 seconds.",
        "retry_after": 7.0,
    }
    event = next(e for e in audit.recent() if e["event"] == "chat")
    assert (event["status"], event["error_code"], event["detail"]) == (
        "error",
        "rate_limited",
        "retry_after=7",
    )
    assert audit.usage_today() == []  # failed requests are not counted as usage


async def test_failed_reply_not_added_to_history(tmp_path) -> None:
    provider = FakeProvider(error=ProviderError("offline", "Can't reach Groq."))
    app, _ = build_app(tmp_path, provider)
    async with open_client(app) as client:
        await client.post("/api/chat", json={"message": "lost"})
        provider.error = None
        await client.post("/api/chat", json={"message": "next"})
    assert [m.content for m in provider.calls[1][1:]] == ["next"]


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("offline", 502),
        ("timeout", 502),
        ("server_error", 502),
        ("not_running", 502),
        ("model_missing", 502),
        ("too_large", 413),
        ("auth", 502),
    ],
)
async def test_provider_errors_become_clear_responses(tmp_path, code: str, status: int) -> None:
    app, _ = build_app(tmp_path, FakeProvider(error=ProviderError(code, f"message for {code}")))
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "hi"})
    assert r.status_code == status
    assert r.json()["code"] == code
    assert r.json()["message"] == f"message for {code}"


async def test_expired_key_never_leaks(tmp_path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    app, _ = build_app(tmp_path, FakeProvider(error=ProviderError("auth", KEY_MESSAGE)))
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "hi"})
        status = await client.get("/api/status")
        log = await client.get("/api/audit")
        usage = await client.get("/api/usage")

    assert r.json()["message"] == KEY_MESSAGE
    for text in (r.text, status.text, log.text, usage.text, caplog.text):
        assert FAKE_KEY not in text
    with sqlite3.connect(tmp_path / "jarvis.db") as conn:
        dump = "\n".join(conn.iterdump())
    assert FAKE_KEY not in dump


@pytest.mark.parametrize("message", ["", "x" * 4001])
async def test_message_length_validated(tmp_path, message: str) -> None:
    provider = FakeProvider()
    app, _ = build_app(tmp_path, provider)
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": message})
    assert r.status_code == 422
    assert r.json()["code"] == "invalid"
    assert provider.calls == []


async def test_whitespace_only_message_rejected(tmp_path) -> None:
    provider = FakeProvider()
    app, _ = build_app(tmp_path, provider)
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "   "})
    assert r.status_code == 422
    assert provider.calls == []


async def test_message_text_is_not_stored_in_audit_db(tmp_path) -> None:
    secret_text = "my synthetic marker 7f3a9c"
    app, _ = build_app(tmp_path, FakeProvider(reply="reply marker 0b1d2e"))
    async with open_client(app) as client:
        await client.post("/api/chat", json={"message": secret_text})
    with sqlite3.connect(tmp_path / "jarvis.db") as conn:
        dump = "\n".join(conn.iterdump())
    assert secret_text not in dump
    assert "reply marker 0b1d2e" not in dump


async def test_status_reports_provider_and_badge(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider(name="ollama", is_local=True))
    async with open_client(app) as client:
        data = (await client.get("/api/status")).json()
    assert data["provider"] == "ollama"
    assert data["badge"] == "Local (Ollama)"
    assert data["ready"] is True


async def test_status_shows_problem_when_check_fails(tmp_path) -> None:
    provider = FakeProvider()

    async def failing_check() -> None:
        raise ProviderError("not_running", "Ollama isn't running.")

    provider.check = failing_check  # type: ignore[method-assign]
    app, _ = build_app(tmp_path, provider)
    async with open_client(app) as client:
        data = (await client.get("/api/status")).json()
    assert data["ready"] is False
    assert data["problem"] == "Ollama isn't running."
    assert data["badge"] == "Cloud (Groq): synthetic data only"
