"""SQLite audit log and usage counter.

Stores metadata only. Message text is never written here (SECURITY.md: no private
data in logs).
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    session TEXT,
    event TEXT NOT NULL,
    status TEXT NOT NULL,
    provider TEXT,
    model TEXT,
    error_code TEXT,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    latency_ms INTEGER,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS usage_daily (
    day TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    requests INTEGER NOT NULL DEFAULT 0,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, provider, model)
);
"""


def _now() -> datetime:
    return datetime.now(UTC)


class AuditLog:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._path = db_path
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open, commit (or roll back) and always close: Windows keeps open files locked."""
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def record(
        self,
        event: str,
        status: str,
        *,
        session: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        error_code: str | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        latency_ms: int | None = None,
        detail: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO audit_events (ts, session, event, status, provider, model,"
                " error_code, prompt_tokens, completion_tokens, latency_ms, detail)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _now().isoformat(timespec="seconds"),
                    session,
                    event,
                    status,
                    provider,
                    model,
                    error_code,
                    prompt_tokens,
                    completion_tokens,
                    latency_ms,
                    detail,
                ),
            )

    def add_usage(
        self, provider: str, model: str, prompt_tokens: int, completion_tokens: int
    ) -> None:
        day = _now().date().isoformat()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO usage_daily (day, provider, model, requests, prompt_tokens,"
                " completion_tokens) VALUES (?, ?, ?, 1, ?, ?)"
                " ON CONFLICT(day, provider, model) DO UPDATE SET"
                " requests = requests + 1,"
                " prompt_tokens = prompt_tokens + excluded.prompt_tokens,"
                " completion_tokens = completion_tokens + excluded.completion_tokens",
                (day, provider, model, prompt_tokens, completion_tokens),
            )

    def requests_today(self, provider: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(requests), 0) FROM usage_daily WHERE day = ? AND provider = ?",
                (_now().date().isoformat(), provider),
            ).fetchone()
        return int(row[0])

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def usage_today(self) -> list[dict[str, Any]]:
        day = _now().date().isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM usage_daily WHERE day = ? ORDER BY provider, model", (day,)
            ).fetchall()
        return [dict(r) for r in rows]
