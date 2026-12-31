"""Project the Git index into a private directory for ordinary discovery."""

from __future__ import annotations

import os
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ._agent_paths import is_configuration, is_older_global_rules, is_unsupported
from .instructions import is_recognized_instruction_path
from .patterns import indexed_references

_GIT = ("git", "--no-replace-objects", "--no-optional-locks")


class IndexScanError(Exception):
    """The requested snapshot could not be read completely."""


def _git(*args: str) -> bytes:
    return subprocess.run(
        [*_GIT, *args], input=b"", capture_output=True, check=True,
        env=_environment(),
    ).stdout


def _environment() -> dict[str, str]:
    # Do not fetch missing blobs in partial clones, even on older Git.
    return {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""}


def _entries(additional: list[str], tracked: set[str]) -> Iterator[tuple[Path, bytes]]:
    if _git("rev-parse", "--is-inside-work-tree", "--show-prefix") != b"true\n\n":
        raise IndexScanError("Run --git-index from the root of a Git working tree.")
    # Against an empty tree even unchanged files appear as additions. Unlike
    # ls-files, this also omits intent-to-add placeholders. No object is written.
    empty = _git("hash-object", "-t", "tree", "--stdin").strip().decode("ascii")
    raw = _git(
        "diff", "--cached", "--raw", "-z", "--no-abbrev", "--no-renames",
        "--no-ext-diff", "--no-textconv", "--ita-invisible-in-index", empty, "--",
    )
    fields = iter(raw.split(b"\0")[:-1])
    for metadata, name in zip(fields, fields, strict=True):
        _, mode, _, oid, status = metadata.split()
        if status != b"A":
            raise IndexScanError("Cannot scan an unmerged Git index. Resolve conflicts first.")
        tracked.add(os.fsdecode(name))
        if mode == b"160000":
            continue
        path = Path(os.fsdecode(name))
        if mode == b"120000":
            if name == b".lintlangignore":
                raise IndexScanError("The indexed .lintlangignore must be a regular file.")
            continue
        if not (
            name == b".lintlangignore" or is_recognized_instruction_path(path)
            or is_configuration(path) or is_unsupported(path) or is_older_global_rules(path)
            or path.name in additional
            # These tell which host reads the .mcp.json beside them.
            or name.endswith((b".codex-plugin/plugin.json", b".claude-plugin/plugin.json"))
            or (name.endswith(b".md") and b"/.claude/agents/" in b"/" + name)
        ):
            continue
        if (
            mode not in {b"100644", b"100755"} or path.anchor or ".." in path.parts
            or path.as_posix() != name.decode("utf-8")
        ):
            raise IndexScanError("Cannot represent an instruction path from the Git index.")
        yield path, oid


def _materialize(root: Path, entries: list[tuple[Path, bytes]]) -> None:
    # Feed only object IDs. Never run checkout filters or interpret a filename
    # as a revision. A separate input stream avoids a full pipe in either direction.
    with tempfile.TemporaryFile() as requests:
        requests.writelines(oid + b"\n" for _, oid in entries)
        requests.seek(0)
        with subprocess.Popen(
            [*_GIT, "cat-file", "--batch"], stdin=requests, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=_environment(),
        ) as process:
            stream = process.stdout
            assert stream is not None
            for path, oid in entries:
                header = stream.readline().split()
                if len(header) != 3 or header[:2] != [oid, b"blob"]:
                    raise IndexScanError("Cannot read an indexed instruction blob locally.")
                remaining = int(header[2])
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as output:
                    while remaining:
                        block = stream.read(min(remaining, 65536))
                        if not block:
                            raise IndexScanError("Incomplete Git index blob.")
                        output.write(block)
                        remaining -= len(block)
                if stream.read(1) != b"\n":
                    raise IndexScanError("Incomplete Git index response.")
            if process.wait():
                raise IndexScanError("Git could not read the indexed instructions.")


@contextmanager
def index_workspace(additional: list[str]) -> Iterator[None]:
    """Give the CLI relative paths and the same filesystem view on both passes."""
    with tempfile.TemporaryDirectory(prefix="lintlang-index-") as directory:
        original = Path.cwd()
        try:
            tracked: set[str] = set()
            entries = list(_entries(additional, tracked))
            # Mark this unique directory as the root for SARIF and H4.5.
            (Path(directory) / ".git").mkdir()
            _materialize(Path(directory), entries)
            os.chdir(directory)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            raise IndexScanError(
                "Cannot read the Git index. Check Git, the repository root and local file availability."
            ) from error
        try:
            with indexed_references(Path.cwd(), frozenset(tracked), original):
                yield
        finally:
            os.chdir(original)
