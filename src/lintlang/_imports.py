"""Find the files that a project's instruction files load with ``@path``."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from pathlib import Path

from .parsers import read_file_text

_IMPORT = re.compile(r"(?<!\S)@((?:\\ |\S)+)")
_CLAUDE_FILES = ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md")
ROOT_FILES = (*_CLAUDE_FILES, "AGENTS.md", "GEMINI.md")
_HOPS = 4
_SIZE_LIMIT = 1_000_000


def imported_files(paths: Iterable[Path], names: tuple[str, ...] = _CLAUDE_FILES) -> dict[Path, set[Path]]:
    """Map each imported file to the folders whose instruction file loads it.

    Reads the files called ``names`` beside ``paths`` and above them in the checkout.
    An ``@path`` in a code block counts too, so a doubtful case is never excused.
    """
    folders: set[Path] = set()
    for start in {Path(os.path.abspath(path)).parent for path in paths}:
        above = (start, *start.parents)
        root = next((index for index, folder in enumerate(above) if (folder / ".git").exists()), 0)
        folders.update(folder.resolve() for folder in above[: root + 1])
    found: dict[Path, set[Path]] = {}
    for folder in folders:
        level = {folder / name for name in names}
        for _ in range(_HOPS):
            level = {target for source in level for target in _targets(source)}
            for target in level:
                found.setdefault(target, set()).add(folder.parent if folder.name == ".claude" else folder)
    return found


def _targets(source: Path) -> Iterator[Path]:
    try:
        text = read_file_text(source) if source.is_file() and source.stat().st_size <= _SIZE_LIMIT else ""
    except (OSError, ValueError):
        return
    for match in _IMPORT.finditer(text):
        name = match.group(1).rstrip(".,;:!?)]}*_\"'").replace("\\ ", " ").split("#", 1)[0]
        try:
            target = (source.resolve().parent / name).resolve()
            if target.is_file():
                yield target
        except (OSError, RuntimeError, ValueError):
            continue
