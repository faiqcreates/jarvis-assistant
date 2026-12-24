"""Only files inside the allowed folder can be reached, whatever path is asked for."""

import os
import subprocess
from pathlib import Path

import pytest

from app.config import PROJECT_ROOT
from app.tools.base import ToolError, ToolRefused
from app.tools.paths import MAX_FILE_BYTES, AllowedFolder

SECRET = "outside-secret"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "allowed"
    (folder / "sub").mkdir(parents=True)
    (folder / "notes.txt").write_text("inside", encoding="utf-8")
    (folder / "sub" / "deep.txt").write_text("deep", encoding="utf-8")
    (tmp_path / "secret.txt").write_text(SECRET, encoding="utf-8")
    (tmp_path / "allowed-other").mkdir()
    (tmp_path / "allowed-other" / "x.txt").write_text(SECRET, encoding="utf-8")
    return folder


def junction(link: Path, target: Path) -> None:
    subprocess.run(  # noqa: S603 - test paths only
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],  # noqa: S607
        check=True,
        capture_output=True,
    )


@pytest.mark.parametrize("path", ["notes.txt", " notes.txt ", "NOTES.TXT", ".\\notes.txt"])
def test_reads_inside(root: Path, path: str) -> None:
    assert AllowedFolder(str(root)).read_bytes(path) == b"inside"


@pytest.mark.parametrize("path", ["sub/deep.txt", "sub\\deep.txt"])
def test_reads_subfolder(root: Path, path: str) -> None:
    assert AllowedFolder(str(root)).read_bytes(path) == b"deep"


@pytest.mark.parametrize(
    "path",
    [
        "../secret.txt",
        "..\\secret.txt",
        "sub/../../secret.txt",
        "sub/../notes.txt",
        "../allowed-other/x.txt",
        "C:\\Windows\\win.ini",
        "C:/Windows/win.ini",
        "C:notes.txt",
        "\\Windows\\win.ini",
        "/Windows/win.ini",
        "\\\\server\\share\\x.txt",
        "//server/share/x.txt",
        "\\\\?\\C:\\Windows\\win.ini",
        "\\\\.\\C:",
        "file:///C:/Windows/win.ini",
        "notes.txt:hidden",
        "notes.txt::$DATA",
        "",
        ".",
        "a\x00b.txt",
        "a\nb.txt",
        "CON",
        "NUL.txt",
        "sub/COM1",
        "notes.txt.",
        "sub /deep.txt",
        ".. /secret.txt",
        ".../secret.txt",
        "*.txt",
        "x" * 401,
    ],
)
def test_path_tricks_refused(root: Path, path: str) -> None:
    folder = AllowedFolder(str(root))
    with pytest.raises(ToolRefused):
        folder.resolve(path)
    with pytest.raises(ToolRefused):
        folder.read_bytes(path)


def test_absolute_path_inside_the_folder_is_still_refused(root: Path) -> None:
    with pytest.raises(ToolRefused):
        AllowedFolder(str(root)).resolve(str(root / "notes.txt"))


def test_junction_refused_and_not_searched(root: Path, tmp_path: Path) -> None:
    junction(root / "way-out", tmp_path / "allowed-other")
    assert (root / "way-out" / "x.txt").read_text(encoding="utf-8") == SECRET  # it does work
    folder = AllowedFolder(str(root))
    with pytest.raises(ToolRefused) as info:
        folder.read_bytes("way-out/x.txt")
    assert info.value.code == "link"
    assert folder.files(frozenset({".txt"}))[0] == ["notes.txt", "sub/deep.txt"]


def test_symlink_refused(root: Path, tmp_path: Path) -> None:
    try:
        (root / "link.txt").symlink_to(tmp_path / "secret.txt")
    except OSError:
        pytest.skip("Windows needs Developer Mode or admin rights to create symbolic links")
    folder = AllowedFolder(str(root))
    with pytest.raises(ToolRefused) as info:
        folder.read_bytes("link.txt")
    assert info.value.code == "link"
    assert "link.txt" not in folder.files(frozenset({".txt"}))[0]


def test_hard_link_refused(root: Path, tmp_path: Path) -> None:
    os.link(tmp_path / "secret.txt", root / "hard.txt")
    with pytest.raises(ToolRefused) as info:
        AllowedFolder(str(root)).read_bytes("hard.txt")
    assert info.value.code == "link"


def test_file_swapped_while_opening_is_refused(root: Path, monkeypatch) -> None:
    folder = AllowedFolder(str(root))
    results = iter([root / "notes.txt", root / "sub" / "deep.txt"])
    monkeypatch.setattr(folder, "resolve", lambda _: next(results))
    with pytest.raises(ToolRefused) as info:
        folder.read_bytes("notes.txt")
    assert info.value.code == "changed"


def test_folder_missing_file_and_large_file(root: Path) -> None:
    folder = AllowedFolder(str(root))
    with pytest.raises(ToolRefused) as info:
        folder.read_bytes("sub")
    assert info.value.code == "not_a_file"
    with pytest.raises(ToolError) as missing:
        folder.read_bytes("nope.txt")
    assert missing.value.code == "not_found"
    with open(root / "big.txt", "wb") as handle:
        handle.truncate(MAX_FILE_BYTES + 1)
    with pytest.raises(ToolError) as large:
        folder.read_bytes("big.txt")
    assert large.value.code == "too_large"


def test_good_folder(root: Path) -> None:
    assert AllowedFolder(str(root)).problem() is None


@pytest.mark.parametrize(
    "value",
    [
        "",
        "  ",
        "relative",
        "C:\\",
        "C:\\Windows",
        "C:\\Windows\\System32",
        "C:\\Users",
        str(Path.home()),
        str(PROJECT_ROOT),
        str(PROJECT_ROOT / "docs"),
        "\\\\server\\share",
        "C:\\does-not-exist-jarvis",
    ],
)
def test_unsafe_or_missing_allowed_folder(value: str) -> None:
    folder = AllowedFolder(value)
    assert folder.problem()
    with pytest.raises(ToolError) as info:
        folder.read_bytes("notes.txt")
    assert info.value.code == "no_folder"
