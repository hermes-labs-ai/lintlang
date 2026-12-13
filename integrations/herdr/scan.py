"""Display one offline LintLang scan in a Herdr popup."""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path
from typing import BinaryIO

LINTLANG_VERSION = "a stable LintLang release from 0.9.0 up to, but excluding, 2.0.0"


def supported_scanner(output: bytes) -> bool:
    """Check the stable CLI range without importing the scanner into the host."""
    match = re.fullmatch(rb"lintlang ([01])\.(0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", output.strip())
    # Canonical multi-digit minor versions are at least 10. Compare as
    # bytes to avoid parsing unbounded integers from an external command.
    return bool(match and (match[1] == b"1" or len(match[2]) > 1 or match[2] == b"9"))


@contextmanager
def open_instruction(context: str, environment: dict[str, str]) -> Iterator[tuple[Path, BinaryIO]]:
    invocation = json.loads(context)
    if not isinstance(invocation, dict):
        raise ValueError("Open the audit from a Herdr workspace.")
    working_directory = invocation.get("focused_pane_cwd") or invocation.get("workspace_cwd")
    if not isinstance(working_directory, str) or not Path(working_directory).is_absolute():
        raise ValueError("Open the audit from a Herdr workspace with a working directory.")

    git = shutil.which("git", path=environment["PATH"])
    if git is None:
        raise ValueError("Install Git on the Herdr server's PATH.")

    directory = Path(working_directory).resolve(strict=True)
    search_only = getattr(os, "O_SEARCH", getattr(os, "O_PATH", os.O_RDONLY))
    directory_flags = search_only | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as directories:
        parent = Path(directory.anchor)
        checkout = os.open(parent, directory_flags)
        directories.callback(os.close, checkout)
        ancestors = [(parent, checkout)]
        for part in directory.parts[1:]:
            checkout = os.open(part, directory_flags, dir_fd=checkout)
            directories.callback(os.close, checkout)
            parent /= part
            ancestors.append((parent, checkout))

        for parent, checkout in reversed(ancestors):
            try:
                marker = os.stat(".git", dir_fd=checkout, follow_symlinks=False).st_mode
            except FileNotFoundError:
                continue
            if not (stat.S_ISDIR(marker) or stat.S_ISREG(marker)):
                continue

            root = subprocess.run(
                [git, "-C", str(parent), "rev-parse", "--show-toplevel"],
                env=environment,
                check=False,
                capture_output=True,
            )
            if root.returncode or root.stdout.rstrip(b"\n") != os.fsencode(parent):
                continue
            if not os.path.samestat(parent.stat(follow_symlinks=False), os.fstat(checkout)):
                continue

            message = "This checkout needs a regular root AGENTS.md file to audit."
            try:
                descriptor = os.open("AGENTS.md", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=checkout)
            except OSError as error:
                raise ValueError(message) from error
            try:
                if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                    raise ValueError(message)
                with os.fdopen(descriptor, "rb", closefd=False) as source:
                    yield parent / "AGENTS.md", source
                    return
            finally:
                os.close(descriptor)
    raise ValueError("The current pane is outside a Git checkout.")


def terminal_text(value: str) -> str:
    return "".join(
        character
        if character == "\n" or character.isprintable()
        else character.encode("unicode_escape").decode("ascii")
        for character in value
    )


def run_scanner(
    command: list[str],
    environment: dict[str, str],
    source: BinaryIO | None = None,
    *,
    directory: str | None = None,
) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            command,
            cwd=directory if directory is not None else Path(__file__).resolve().parent,
            stdin=source,
            env=environment,
            check=False,
            capture_output=True,
        )
    except OSError as error:
        raise ValueError(f"Could not launch LintLang. Check the scanner on the Herdr server's PATH. {error}") from error


def audit(target: Path, source: BinaryIO, environment: dict[str, str]) -> int:
    scanner = shutil.which("lintlang", path=environment["PATH"])
    if scanner is None:
        print(f"Install {LINTLANG_VERSION} on the Herdr server's PATH.", file=sys.stderr)
        return 2

    version = run_scanner([scanner, "--version"], environment)
    if version.returncode:
        detail = (version.stderr or version.stdout).decode("utf-8", errors="replace").strip()
        print(f"LintLang version check exited with status {version.returncode}.", file=sys.stderr)
        if detail:
            print(terminal_text(detail), file=sys.stderr)
        return 2
    if not supported_scanner(version.stdout):
        print(f"Use {LINTLANG_VERSION} on the Herdr server's PATH.", file=sys.stderr)
        return 2

    print(f"LintLang static audit of {str(target)!r}\n", flush=True)
    with tempfile.TemporaryDirectory(prefix="herdr-lintlang-") as isolated_directory:
        result = run_scanner(
            [scanner, "scan", "--stdin-filename", target.name, "--", "-"],
            environment,
            source,
            directory=isolated_directory,
        )
    sys.stdout.write(terminal_text(result.stdout.decode("utf-8", errors="replace")))
    sys.stderr.write(terminal_text(result.stderr.decode("utf-8", errors="replace")))
    return result.returncode


def main() -> int:
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "PYTHON"))}
    environment["PATH"] = os.pathsep.join(entry for entry in os.get_exec_path() if os.path.isabs(entry))
    try:
        with open_instruction(os.environ.get("HERDR_PLUGIN_CONTEXT_JSON", "{}"), environment) as (
            target,
            source,
        ):
            return audit(target, source, environment)
    except (OSError, ValueError) as error:
        print(f"Audit unavailable. {terminal_text(str(error))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    status = main()
    if sys.stdin.isatty():
        with suppress(EOFError):
            input("\nPress Enter to close. ")
    sys.exit(status)
