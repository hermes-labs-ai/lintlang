#!/usr/bin/env python3
"""Check agent instructions from the Git index before committing."""

import os
import shutil
import subprocess
import sys

INSTRUCTION_NAMES = {b"AGENTS.md", b"CLAUDE.md", b"GEMINI.md", b"SKILL.md"}
REGULAR_FILE_MODES = {b"100644", b"100755"}
GIT = ["git", "--no-replace-objects"]


def staged_instructions() -> list[tuple[str, str]]:
    """Return staged instruction paths and their exact Git blob IDs."""
    output = subprocess.check_output(
        [
            *GIT,
            "diff",
            "--cached",
            "--raw",
            "-z",
            "--no-abbrev",
            "--no-renames",
            "--ita-invisible-in-index",
            "--diff-filter=AMT",
            "--",
        ]
    )
    records = output.split(b"\0")
    files = []
    for metadata, path in zip(records[0:-1:2], records[1::2], strict=True):
        _, new_mode, _, blob, _ = metadata.split()
        if new_mode in REGULAR_FILE_MODES and path.rsplit(b"/", 1)[-1] in INSTRUCTION_NAMES:
            files.append((os.fsdecode(path), blob.decode("ascii")))
    return files


def main() -> int:
    try:
        files = staged_instructions()
        if not files:
            return 0

        lintlang = shutil.which("lintlang")
        if lintlang is None:
            print("Install LintLang and put it on PATH before committing agent instructions.", file=sys.stderr)
            return 2

        failed = False
        for path, blob in files:
            content = subprocess.check_output([*GIT, "cat-file", "blob", blob])
            scan = subprocess.run(
                [lintlang, "scan", f"--stdin-filename={path}", "--fail-on", "fail", "--", "-"],
                input=content,
                check=False,
            )
            if scan.returncode:
                failed = True
        return int(failed)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"Could not check staged instructions. {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
