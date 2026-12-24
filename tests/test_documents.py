"""Reading each file type, and damaged, protected, huge or slow documents."""

import asyncio
import sys

import pytest

import docs
from app.tools import documents
from app.tools.base import ToolError
from app.tools.documents import extract_text

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("suffix", "data", "expected"),
    [
        (".txt", "Rent is 40 £".encode(), "Rent is 40 £"),
        (".txt", b"\xef\xbb\xbfplain", "plain"),
        (".txt", "wide".encode("utf-16"), "wide"),
        (".txt", b"caf\xe9", "café"),
        (".md", b"# Title", "# Title"),
        (".csv", b"name,total\nAda,3", "name,total\nAda,3"),
        (".PDF", docs.pdf("Budget 2026"), "Budget 2026"),
        (".docx", docs.docx("First line", "Second line"), "First line\nSecond line"),
        (".xlsx", docs.xlsx([["Item", "Cost"], ["Tea", 3]]), "Item | Cost\nTea | 3"),
    ],
)
async def test_reads_type(suffix: str, data: bytes, expected: str) -> None:
    text, truncated = await extract_text(suffix, data, 1000)
    assert expected in text
    assert truncated is False


@pytest.mark.parametrize(
    ("suffix", "data"), [(".txt", b"abcdefghij"), (".docx", docs.docx("abcdefghij"))]
)
async def test_long_text_is_cut_and_reported(suffix: str, data: bytes) -> None:
    assert await extract_text(suffix, data, 4) == ("abcd", True)


ENTITY = '<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]>'
EXTERNAL = '<!DOCTYPE x [<!ENTITY a SYSTEM "file:///C:/Windows/win.ini">]>'


@pytest.mark.parametrize(
    ("suffix", "data", "code"),
    [
        (".pdf", b"not a pdf", "damaged"),
        (".docx", b"not a zip", "damaged"),
        (".xlsx", b"PK\x03\x04broken", "damaged"),
        (".txt", b"MZ\x00\x01binary", "damaged"),
        (".pdf", docs.encrypted_pdf("private"), "encrypted"),
        (".docx", docs.zip_bomb(), "too_large"),
        (".docx", docs.docx("&b;", prolog=ENTITY), "damaged"),
        (".docx", docs.docx("&a;", prolog=EXTERNAL), "damaged"),
        (".exe", b"MZ", "unsupported"),
    ],
)
async def test_bad_document_is_a_clear_error(suffix: str, data: bytes, code: str) -> None:
    with pytest.raises(ToolError) as info:
        await extract_text(suffix, data, 1000)
    assert info.value.code == code


@pytest.fixture
def slow_parser(tmp_path, monkeypatch):
    """A parser that never finishes, and a list of the processes started."""
    script = tmp_path / "slow.py"
    script.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    monkeypatch.setattr(documents, "WORKER", script)
    started = []
    real = asyncio.create_subprocess_exec

    async def spy(*args, **kwargs):
        assert args[0] == sys.executable
        process = await real(*args, **kwargs)
        started.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    return started


async def test_slow_document_is_stopped(slow_parser, monkeypatch) -> None:
    monkeypatch.setattr(documents, "PARSE_SECONDS", 0.3)
    with pytest.raises(ToolError) as info:
        await extract_text(".pdf", b"x", 10)
    assert info.value.code == "too_slow"
    assert slow_parser[0].returncode is not None


async def test_cancelling_ends_the_parser(slow_parser) -> None:
    task = asyncio.create_task(extract_text(".pdf", b"x", 10))
    while not slow_parser:
        await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert slow_parser[0].returncode is not None
