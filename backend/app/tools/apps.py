"""Opens allow-listed Windows apps: a fixed path, no arguments and no shell."""

import asyncio
import ctypes
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import Field

from app.tools.base import Level, Tool, ToolArgs, ToolError, ToolRefused, ToolResult, TurnContext


@dataclass(frozen=True)
class App:
    title: str
    exe: str  # full path, or a file name inside the Windows system folder
    spoken: tuple[str, ...]  # how the user may name it


APPS = {
    "notepad": App("Notepad", "notepad.exe", ("notepad", "note pad")),
    "calculator": App("Calculator", "calc.exe", ("calculator", "calc")),
    "chrome": App(
        "Google Chrome",
        # The normal install for all users. Only administrators can change files there. The
        # per-user install is not accepted, because any program could replace that file.
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        ("google chrome", "chrome"),
    ),
}
BY_NAME = {name: app for app in APPS.values() for name in app.spoken}


def titles(last: str = "and") -> str:
    """The allowed apps as text, for example "Notepad, Calculator and Google Chrome"."""
    *first, final = [app.title for app in APPS.values()]
    return f"{', '.join(first)} {last} {final}"


class OpenAppArgs(ToolArgs):
    app: str = Field(
        min_length=1, max_length=100, description=f"One of: {', '.join(sorted(APPS))}."
    )


def _find(name: str) -> App:
    app = BY_NAME.get(name.strip().lower())
    if app is None:
        raise ToolRefused("unknown_app", f"That app is not allowed. Allowed apps: {titles()}.")
    return app


def _names(message: str, name: str) -> bool:
    """True if the message names the app itself, not a web address, path or "Notepad++"."""
    return bool(re.search(rf"(?<![\w./\\-]){re.escape(name)}(?![\w+/\\-]|\.\w|:/)", message))


def guard(args: OpenAppArgs, context: TurnContext) -> None:
    app = _find(args.app)
    if context.untrusted_seen:
        raise ToolRefused(
            "after_file_content", "Apps can't be opened after reading files in the same message."
        )
    message = context.user_message.lower()
    if not any(_names(message, name) for name in app.spoken):
        raise ToolRefused("not_requested", f"Your message didn't ask for {app.title}.")


def system_folder() -> Path:
    """Ask Windows, not an environment variable that another program could change."""
    buffer = ctypes.create_unicode_buffer(260)
    if not ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer)):
        raise OSError("system folder not found")
    return Path(buffer.value)


def launch(exe: str) -> None:
    path = Path(exe) if Path(exe).is_absolute() else system_folder() / exe
    subprocess.Popen(  # noqa: S603 - fixed path from APPS, no arguments, no shell
        [str(path)],
        cwd=path.parent,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        # Ctrl+C in the JARVIS terminal must not close the app.
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )


class AppTools:
    def __init__(self, launcher: Callable[[str], None] = launch) -> None:
        self._launch = launcher

    async def open(self, args: OpenAppArgs, context: TurnContext) -> ToolResult:
        app = _find(args.app)
        try:
            await asyncio.to_thread(self._launch, app.exe)
        except OSError as exc:
            raise ToolError("not_started", f"{app.title} couldn't be started.") from exc
        return ToolResult(
            data={"status": "started", "app": app.title}, summary=f"{app.title} started"
        )

    def tools(self) -> list[Tool]:
        return [
            Tool(
                name="open_app",
                description="Open an app on the user's computer, only if the user asks for it.",
                level=Level.ROUTINE,
                args=OpenAppArgs,
                run=self.open,
                target=lambda a: a.app,
                guard=guard,
            )
        ]
