"""Tool activity for the panel. Kept in memory only: it can name private files."""

from collections import deque
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Literal

MAX_ENTRIES = 50
MAX_TARGET_CHARS = 120

Status = Literal["running", "ok", "refused", "error", "cancelled"]


@dataclass
class Activity:
    id: int
    ts: str
    tool: str
    level: str
    target: str
    status: Status = "running"
    code: str | None = None
    message: str = ""


class ActivityList:
    def __init__(self) -> None:
        self._items: deque[Activity] = deque(maxlen=MAX_ENTRIES)
        self._next_id = 1

    def start(self, tool: str, level: str, target: str) -> Activity:
        item = Activity(
            id=self._next_id,
            ts=datetime.now(UTC).isoformat(timespec="seconds"),
            tool=tool[:MAX_TARGET_CHARS],
            level=level,
            target=target[:MAX_TARGET_CHARS],
        )
        self._next_id += 1
        self._items.append(item)
        return item

    def recent(self) -> list[dict[str, Any]]:
        """Newest first."""
        return [asdict(item) for item in reversed(self._items)]

    def clear(self) -> None:
        self._items.clear()
