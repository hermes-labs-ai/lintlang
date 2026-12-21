"""Shared arguments for scan discovery and GitHub workflow generation."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from .parsers import is_instruction_text_path

# POSIX can expose undecodable directory entries and argv as lone surrogates.
# Neither a Unicode report nor a portable baseline can identify those paths.
UNENCODABLE_PATH = re.compile(r"[\ud800-\udfff]")


def discovery_name(value: str) -> str:
    if (
        not value.isprintable() or value != value.strip()
        or any(char in value for char in '/\\:*?"<>|[]')
        or not is_instruction_text_path(Path(value))
    ):
        raise argparse.ArgumentTypeError(
            "expected one literal text filename such as SOUL.md, without paths or globs"
        )
    return value


def overlapping_roots(names: list[str]) -> bool:
    """Reject both lexical aliases and nested roots, including through links."""
    roots: set[tuple[int, int]] = set()
    ancestors: set[tuple[int, int]] = set()
    identities: dict[Path, tuple[int, int]] = {}

    def identity(path: Path) -> tuple[int, int]:
        if path not in identities:
            info = path.stat()
            identities[path] = (info.st_dev, info.st_ino)
        return identities[path]

    for name in names:
        if UNENCODABLE_PATH.search(name):
            continue
        try:
            path = Path(name).resolve(strict=True)
            key = identity(path)
            if key in roots or key in ancestors:
                return True
            roots.add(key)
            for parent in path.parents:
                parent_key = identity(parent)
                if parent_key in roots:
                    return True
                ancestors.add(parent_key)
        except (OSError, RuntimeError):
            # Missing or unreadable roots are reported as input errors by discovery.
            continue
    return False
