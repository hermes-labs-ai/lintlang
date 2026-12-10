"""Display one offline LintLang scan in a Herdr popup."""

import json
import os
import shutil
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

LINTLANG_VERSION = "lintlang 0.9.0"


def instruction_path(context: str) -> Path:
    invocation = json.loads(context)
    if not isinstance(invocation, dict):
        raise ValueError("Open the audit from a Herdr workspace.")
    working_directory = invocation.get("focused_pane_cwd") or invocation.get("workspace_cwd")
    if not isinstance(working_directory, str) or not Path(working_directory).is_absolute():
        raise ValueError("Open the audit from a Herdr workspace with a working directory.")

    directory = Path(working_directory).resolve(strict=True)
    for parent in (directory, *directory.parents):
        marker = parent / ".git"
        if not marker.is_symlink() and (marker.is_dir() or marker.is_file()):
            target = parent / "AGENTS.md"
            if target.is_symlink() or not target.is_file():
                raise ValueError("This checkout needs a regular root AGENTS.md file to audit.")
            return target
    raise ValueError("The current pane is outside a Git checkout.")


def main() -> int:
    try:
        target = instruction_path(os.environ.get("HERDR_PLUGIN_CONTEXT_JSON", "{}"))
    except (OSError, ValueError) as error:
        print(f"Audit unavailable. {error}", file=sys.stderr)
        return 2

    absolute_path = os.pathsep.join(entry for entry in os.get_exec_path() if os.path.isabs(entry))
    scanner = shutil.which("lintlang", path=absolute_path)
    if scanner is None:
        print(f"Install {LINTLANG_VERSION} on the Herdr server's PATH.", file=sys.stderr)
        return 2

    plugin_directory = Path(__file__).resolve().parent
    environment = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
    version = subprocess.run(
        [scanner, "--version"],
        cwd=plugin_directory,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    if version.returncode or version.stdout.strip() != LINTLANG_VERSION:
        print(f"Use {LINTLANG_VERSION} on the Herdr server's PATH.", file=sys.stderr)
        return 2

    print(f"LintLang static audit of {str(target)!r}\n", flush=True)
    result = subprocess.run(
        [scanner, "scan", "--", str(target)],
        cwd=plugin_directory,
        env=environment,
        check=False,
    )
    return result.returncode


if __name__ == "__main__":
    status = main()
    if sys.stdin.isatty():
        with suppress(EOFError):
            input("\nPress Enter to close. ")
    sys.exit(status)
