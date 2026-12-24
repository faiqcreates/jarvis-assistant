"""Reads one PDF, DOCX or XLSX. Run as a separate process by documents.py.

Usage: python -I parse_worker.py <pdf|docx|xlsx> <max characters>
The document arrives on stdin and JSON leaves on stdout. This process is given bytes, never
a path, so a document can't choose which file is read. It can be killed at any time.
"""

import io
import json
import sys
import zipfile
from collections.abc import Iterator

MAX_UNZIPPED = 50 * 1024 * 1024
MAX_ENTRIES = 2000
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class Unreadable(Exception):
    pass


def check_zip(data: bytes) -> zipfile.ZipFile:
    """Refuse zip bombs. zipfile never reads more than the declared size checked here."""
    archive = zipfile.ZipFile(io.BytesIO(data))
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_UNZIPPED:
        raise Unreadable("too_large")
    if any(e.flag_bits & 1 for e in entries):
        raise Unreadable("encrypted")
    return archive


def pdf(data: bytes) -> Iterator[str]:
    from pypdf import PdfReader
    from pypdf.errors import DependencyError

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except (DependencyError, NotImplementedError) as exc:
            raise Unreadable("encrypted") from exc
        if not unlocked:
            raise Unreadable("encrypted")
    for number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            yield f"[Page {number}]\n{text}\n"


def docx(data: bytes) -> Iterator[str]:
    from defusedxml.ElementTree import fromstring

    with check_zip(data) as archive:
        root = fromstring(archive.read("word/document.xml"), forbid_dtd=True)
    for node in root.iter():
        if node.tag == f"{WORD}t":
            yield node.text or ""
        elif node.tag == f"{WORD}tab":
            yield "\t"
        elif node.tag in (f"{WORD}p", f"{WORD}br"):
            yield "\n"


def xlsx(data: bytes) -> Iterator[str]:
    import openpyxl
    from openpyxl.xml import DEFUSEDXML

    if not DEFUSEDXML:
        raise Unreadable("damaged")  # never parse untrusted XML without it
    check_zip(data).close()
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    for sheet in book.worksheets:
        yield f"[Sheet {sheet.title}]\n"
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if value is None else str(value) for value in row]
            if any(cells):
                yield " | ".join(cells).rstrip(" |") + "\n"


READERS = {"pdf": pdf, "docx": docx, "xlsx": xlsx}


def extract(kind: str, data: bytes, limit: int) -> dict[str, object]:
    parts: list[str] = []
    size = 0
    try:
        for part in READERS[kind](data):
            parts.append(part)
            size += len(part)
            if size > limit:
                break
    except Unreadable as err:
        return {"ok": False, "code": str(err)}
    except Exception:  # any parser crash on untrusted input means "can't read this"
        return {"ok": False, "code": "damaged"}
    text = "".join(parts).strip()
    return {"ok": True, "text": text[:limit], "truncated": size > limit}


if __name__ == "__main__":
    result = extract(sys.argv[1], sys.stdin.buffer.read(), int(sys.argv[2]))
    sys.stdout.buffer.write(json.dumps(result).encode("ascii"))
