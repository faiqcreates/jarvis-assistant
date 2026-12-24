"""The one place that turns a requested path into a file, inside the allowed folder only."""

import os
import stat
from pathlib import Path, PureWindowsPath

from app.config import PROJECT_ROOT
from app.tools.base import ToolError, ToolRefused

MAX_PATH_CHARS = 400
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_WALK_ENTRIES = 5000
MAX_DEPTH = 10

OUTSIDE = "Only files inside the allowed folder can be used."
LINK_TAGS = {stat.IO_REPARSE_TAG_SYMLINK, stat.IO_REPARSE_TAG_MOUNT_POINT}


def is_link(info: os.stat_result) -> bool:
    """True for symbolic links and junctions. `info` must come from lstat."""
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) in LINK_TAGS


def _env_dirs(*names: str) -> list[Path]:
    return [Path(os.environ[n]).resolve() for n in names if os.environ.get(n)]


def folder_problem(value: str) -> str | None:
    """Why this folder can't be the allowed folder, or None if it is fine."""
    if not value.strip():
        return "No folder is set. Add JARVIS_ALLOWED_FOLDER to .env, then restart JARVIS."
    raw = PureWindowsPath(value.strip())
    if not raw.is_absolute() or raw.drive.startswith("\\\\"):
        return "JARVIS_ALLOWED_FOLDER must be a full path on this computer, like C:\\JarvisTest."
    path = Path(value.strip())
    try:
        if not path.is_dir():
            return "The allowed folder doesn't exist. Create it or change JARVIS_ALLOWED_FOLDER."
        root = path.resolve(strict=True)
    except OSError:
        return "The allowed folder can't be opened."
    if root.drive.startswith("\\\\"):  # a mapped drive or link that leads to the network
        return "The allowed folder must be on this computer, not on a network."
    system = _env_dirs("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "APPDATA")
    protected = [Path.home().resolve(), PROJECT_ROOT, *system]
    too_wide = any(p.is_relative_to(root) for p in protected)
    if too_wide or any(root.is_relative_to(p) for p in [PROJECT_ROOT, *system]):
        return "The allowed folder is too broad or a system folder. Choose a separate folder."
    return None


class AllowedFolder:
    def __init__(self, value: str) -> None:
        self._value = value.strip()

    @property
    def display(self) -> str:
        return self._value

    def problem(self) -> str | None:
        return folder_problem(self._value)

    def root(self) -> Path:
        problem = self.problem()
        if problem:
            raise ToolError("no_folder", problem)
        return Path(self._value).resolve(strict=True)

    def resolve(self, relative: str) -> Path:
        """Check a path from the model. Links are refused before anything follows them."""
        parts = self._safe_parts(relative)
        root = self.root()
        path = root
        for part in parts:
            path = path / part
            try:
                info = os.lstat(path)
            except (OSError, ValueError) as exc:
                raise ToolError("not_found", "That file isn't in the allowed folder.") from exc
            if is_link(info):
                raise ToolRefused("link", "Links and junctions can't be used.")
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise ToolRefused("outside_folder", OUTSIDE)
        return resolved

    @staticmethod
    def _safe_parts(relative: str) -> list[str]:
        text = relative.strip()
        if not text or len(text) > MAX_PATH_CHARS or any(ord(c) < 32 for c in text):
            raise ToolRefused("bad_path", "That isn't a valid file path.")
        path = PureWindowsPath(text)
        # A colon is a drive letter or a hidden "alternate data stream" (file.txt:secret).
        if ":" in text or path.drive or path.root or ".." in path.parts:
            raise ToolRefused("outside_folder", OUTSIDE)
        if not path.parts or path.is_reserved():
            raise ToolRefused("bad_path", "That isn't a valid file path.")
        # Windows silently drops trailing dots and spaces, so the name checked would differ.
        if any(p != p.rstrip(". ") or set(p) & set('*?"<>|') for p in path.parts):
            raise ToolRefused("bad_path", "That isn't a valid file path.")
        return list(path.parts)

    def read_bytes(self, relative: str) -> bytes:
        """Read one file. The opened file must be the file that was checked."""
        path = self.resolve(relative)
        try:
            with open(path, "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode):
                    raise ToolRefused("not_a_file", "That isn't a file.")
                if info.st_nlink > 1:
                    # A hard link can expose a file that lives outside the folder.
                    raise ToolRefused("link", "Files with hard links can't be used.")
                if not os.path.samestat(info, os.lstat(self.resolve(relative))):
                    raise ToolRefused("changed", "The file changed while it was being opened.")
                if info.st_size > MAX_FILE_BYTES:
                    limit = MAX_FILE_BYTES // (1024 * 1024)
                    raise ToolError("too_large", f"That file is over {limit} MB.")
                return handle.read(MAX_FILE_BYTES + 1)[:MAX_FILE_BYTES]
        except OSError as exc:
            if path.is_dir():
                raise ToolRefused("not_a_file", "That is a folder, not a file.") from exc
            raise ToolError("unreadable", "That file can't be opened.") from exc

    def files(self, extensions: frozenset[str]) -> tuple[list[str], bool]:
        """Relative paths of supported files, and whether the list is complete."""
        root = self.root()
        found: list[str] = []
        seen = 0
        complete = True
        pending: list[tuple[Path, int]] = [(root, 0)]
        while pending:
            folder, depth = pending.pop()
            try:
                entries = sorted(os.scandir(folder), key=lambda e: e.name.lower())
            except OSError:
                complete = False
                continue
            for entry in entries:
                seen += 1
                if seen > MAX_WALK_ENTRIES:
                    return found, False
                try:
                    if is_link(os.lstat(entry.path)):
                        continue
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    complete = False
                    continue
                if is_dir:
                    if depth < MAX_DEPTH:
                        pending.append((Path(entry.path), depth + 1))
                    else:
                        complete = False
                elif Path(entry.name).suffix.lower() in extensions:
                    found.append(Path(entry.path).relative_to(root).as_posix())
        return found, complete
