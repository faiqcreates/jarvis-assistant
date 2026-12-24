"""In-memory conversation state per browser session. Nothing here is written to disk."""

import asyncio
import hashlib
from dataclasses import dataclass, field

from app.activity import ActivityList
from app.model.base import ChatMessage

MAX_MESSAGE_CHARS = 4000
MAX_HISTORY_MESSAGES = 20
MAX_HISTORY_CHARS = 16000


@dataclass
class Session:
    id: str
    history: list[ChatMessage] = field(default_factory=list)
    task: asyncio.Task | None = None
    activity: ActivityList = field(default_factory=ActivityList)

    @property
    def label(self) -> str:
        """Short, non-reversible label for the audit log (never the raw id)."""
        return hashlib.sha256(self.id.encode()).hexdigest()[:8]

    def busy(self) -> bool:
        return self.task is not None and not self.task.done()

    def add(self, message: ChatMessage) -> None:
        self.history.append(message)
        while self.history and (
            len(self.history) > MAX_HISTORY_MESSAGES
            or sum(len(m.content) for m in self.history) > MAX_HISTORY_CHARS
        ):
            self.history.pop(0)
        while self.history and self.history[0].role == "tool":
            self.history.pop(0)  # its request was just dropped

    def reset(self) -> None:
        self.history.clear()
        self.activity.clear()

    def cancel(self) -> bool:
        task = self.task
        if task is not None and not task.done():
            task.cancel()
            return True
        return False


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    def get(self, session_id: str) -> Session:
        if session_id not in self._sessions:
            self._sessions[session_id] = Session(id=session_id)
        return self._sessions[session_id]
