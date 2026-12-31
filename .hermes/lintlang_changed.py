"""Run LintLang on the changed files that match its own trigger paths.

Usage: lintlang_changed.py COMMAND... -- FILE...

The gate passes every changed file once one of them is an instruction file. A
changelog or test fixture that quotes a defect would then block the change.
"""

from __future__ import annotations

import fnmatch
import subprocess
import sys
from pathlib import Path

import tomllib


def matches(path: str, pattern: str) -> bool:
    # The same rule the gate uses to decide whether to start this step.
    return fnmatch.fnmatch(path, pattern) or (
        pattern.startswith("**/") and fnmatch.fnmatch(path, pattern[3:])
    )


def main(argv: list[str]) -> int:
    split = argv.index("--")
    policy = tomllib.loads(Path(__file__).with_name("gate.toml").read_text(encoding="utf-8"))
    patterns = policy["lintlang"]["trigger_globs"]
    files = [name for name in argv[split + 1 :] if any(matches(name, pattern) for pattern in patterns)]
    if not files:
        print("lintlang_changed: no changed file matches a trigger path", file=sys.stderr)
        return 2
    return subprocess.run([*argv[:split], *files], check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
