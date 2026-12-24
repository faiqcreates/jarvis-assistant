"""SQLite audit log and usage counter."""

import sqlite3

from app.audit import AuditLog


def test_creates_database_and_records_newest_first(tmp_path) -> None:
    db = tmp_path / "nested" / "jarvis.db"
    log = AuditLog(db)
    log.record("chat", "ok", provider="groq", model="m", prompt_tokens=1, completion_tokens=2)
    log.record("chat", "error", provider="groq", model="m", error_code="offline")

    assert db.exists()
    events = log.recent()
    assert [e["status"] for e in events] == ["error", "ok"]
    assert events[0]["error_code"] == "offline"
    assert events[0]["ts"].endswith("+00:00")


def test_recent_limit(tmp_path) -> None:
    log = AuditLog(tmp_path / "a.db")
    for _ in range(5):
        log.record("stop", "ok")
    assert len(log.recent(limit=3)) == 3


def test_usage_adds_up_per_provider_and_model(tmp_path) -> None:
    log = AuditLog(tmp_path / "a.db")
    log.add_usage("groq", "openai/gpt-oss-20b", 10, 5)
    log.add_usage("groq", "openai/gpt-oss-20b", 3, 2)
    log.add_usage("ollama", "qwen3:1.7b", 1, 1)

    rows = {(r["provider"], r["model"]): r for r in log.usage_today()}
    groq = rows[("groq", "openai/gpt-oss-20b")]
    assert (groq["requests"], groq["prompt_tokens"], groq["completion_tokens"]) == (2, 13, 7)
    assert rows[("ollama", "qwen3:1.7b")]["requests"] == 1


def test_schema_has_no_message_text_column(tmp_path) -> None:
    db = tmp_path / "a.db"
    AuditLog(db)
    with sqlite3.connect(db) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(audit_events)")}
    assert not cols & {"message", "content", "text", "prompt", "reply"}


def test_file_is_released_after_each_write(tmp_path) -> None:
    """On Windows an open handle would block deleting the file."""
    db = tmp_path / "a.db"
    log = AuditLog(db)
    log.record("chat", "ok")
    db.unlink()
    assert not db.exists()
