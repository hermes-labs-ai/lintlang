"""Find the files that a project's instruction files load with ``@path``."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from pathlib import Path

from . import _reference_text as wording
from .parsers import read_file_text

_IMPORT = re.compile(r"(?<!\S)@((?:\\ |\S)+)")
_CLAUDE_FILES = ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md")
ROOT_FILES = (*_CLAUDE_FILES, "AGENTS.md", "GEMINI.md")
_HOPS = 4
_SIZE_LIMIT = 1_000_000


def imported_files(
    paths: Iterable[Path], names: tuple[str, ...] = _CLAUDE_FILES, *, in_code: bool = False,
) -> dict[Path, set[Path]]:
    """Map each imported file to the folders whose instruction file loads it.

    Reads the files called ``names`` beside ``paths`` and above them in the checkout.
    An agent does not load an ``@path`` in code or in a comment. ``in_code`` counts it too,
    for a caller that must not excuse a doubtful case.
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
            level = {target for source in level for target in _targets(source, in_code)}
            for target in level:
                found.setdefault(target, set()).add(folder.parent if folder.name == ".claude" else folder)
    return found


def _targets(source: Path, in_code: bool) -> Iterator[Path]:
    try:
        text = read_file_text(source) if source.is_file() and source.stat().st_size <= _SIZE_LIMIT else ""
    except (OSError, ValueError):
        return
    if not in_code and "@" in text:
        text = _without_code(text)
    for match in _IMPORT.finditer(text):
        name = match.group(1).rstrip(".,;:!?)]}*_\"'").replace("\\ ", " ").split("#", 1)[0]
        try:
            target = (source.resolve().parent / name).resolve()
            if target.is_file():
                yield target
        except (OSError, RuntimeError, ValueError):
            continue


def _without_code(text: str) -> str:
    """Leave out comments and code blocks, and put a mark that no path has over code spans."""
    lines = text.split("\n")
    fenced = wording.code_map(lines)
    lines = wording.without_comments(lines, fenced, wording.code_spans(lines, fenced))
    kept = []
    for line, code, spans in zip(lines, fenced, wording.code_spans(lines, fenced), strict=True):
        for span in spans:
            line = line[: span.start] + "`" * (span.end - span.start) + line[span.end :]
        kept.append("" if code else line)
    return "\n".join(kept)
