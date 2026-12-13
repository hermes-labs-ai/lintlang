"""Run the JSONL reviewer shipped with the active Hermes Gate installation."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


def reviewer() -> Path:
    gate = shutil.which("hermes-gate")
    if gate is None:
        raise FileNotFoundError("hermes-gate is unavailable")
    # A standalone command of the same name earlier on PATH can dispatch
    # to another substrate. Resolve Gate's own installation, including uv links.
    name = "hermes-gate-claude-review" + (".exe" if os.name == "nt" else "")
    executable = Path(gate).resolve(strict=True).with_name(name)
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise FileNotFoundError(f"{name} is unavailable next to hermes-gate")
    return executable


def main() -> int:
    if sys.argv[1:] not in ([], ["--version"]):
        return 2
    try:
        # Leave the Gate request, the reviewer's JSONL and failure status intact.
        return subprocess.run([str(reviewer()), *sys.argv[1:]], check=False).returncode
    except (OSError, RuntimeError) as error:
        print(f"Maintainer review unavailable: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
