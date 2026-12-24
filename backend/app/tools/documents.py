"""Turns file bytes into text. Complex formats are parsed in a process that can be killed."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from app.tools.base import ToolError

TEXT_TYPES = frozenset({".txt", ".md", ".markdown", ".csv"})
DOCUMENT_TYPES = frozenset({".pdf", ".docx", ".xlsx"})
SUPPORTED = TEXT_TYPES | DOCUMENT_TYPES
PARSE_SECONDS = 15.0

WORKER = Path(__file__).with_name("parse_worker.py")
MESSAGES = {
    "encrypted": "That document is password protected.",
    "too_large": "That document is too large once unpacked.",
    "damaged": "That document is damaged or isn't really this type of file.",
}


def decode_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    if b"\x00" in data:
        raise ToolError("damaged", "That file isn't plain text.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


async def extract_text(suffix: str, data: bytes, limit: int) -> tuple[str, bool]:
    """Return up to `limit` characters and whether anything was cut off."""
    suffix = suffix.lower()
    if suffix in TEXT_TYPES:
        text = decode_text(data).strip()
        return text[:limit], len(text) > limit
    if suffix not in DOCUMENT_TYPES:
        raise ToolError("unsupported", "Only PDF, DOCX, XLSX, CSV, TXT and Markdown can be read.")
    return await _parse(suffix.removeprefix("."), data, limit)


async def _parse(kind: str, data: bytes, limit: int) -> tuple[str, bool]:
    # A short environment: the parser gets nothing it doesn't need.
    env = {k: os.environ[k] for k in ("SystemRoot", "TEMP", "TMP") if k in os.environ}
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        str(WORKER),
        kind,
        str(limit),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        out, _ = await asyncio.wait_for(process.communicate(data), timeout=PARSE_SECONDS)
    except TimeoutError as exc:
        raise ToolError("too_slow", "That document took too long to read.") from exc
    finally:
        # Also reached when the user presses Stop.
        if process.returncode is None:
            process.kill()
            await process.wait()
    try:
        result = json.loads(out)
        if not result["ok"]:
            raise ToolError(result["code"], MESSAGES.get(result["code"], MESSAGES["damaged"]))
        return str(result["text"]), bool(result["truncated"])
    except (ValueError, KeyError, TypeError) as exc:
        raise ToolError("damaged", MESSAGES["damaged"]) from exc
