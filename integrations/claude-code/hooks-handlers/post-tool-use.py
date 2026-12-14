#!/usr/bin/env python3
"""Claude Code PostToolUse adapter for LintLang."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SUPPORTED_SUFFIXES = {".json", ".md", ".prompt", ".py", ".txt", ".yaml", ".yml"}
MAX_FINDINGS = 8
PINNED_VERSION = "0.10.0"
# The installed runner is accepted at the pinned release or newer: a user who
# deliberately installed a newer lintlang must never be refused or told to
# downgrade. The strict `==` pin applies only to the fetch/install guidance
# (uvx / pip), never to an executable the user already has.
_MINIMUM_VERSION = tuple(int(part) for part in PINNED_VERSION.split("."))
VERSION_PROBE_TIMEOUT = 3

# Claude Code runs hooks with the user's project directory as the working
# directory, and `python3 -m lintlang` prepends the working directory to the
# child's sys.path. A file named lintlang.py (or a lintlang/ package) in the
# opened project would then run instead of the installed linter -- including
# during the `--version` probe, which happens before the pin is compared, so the
# pin cannot prevent it.
#
# Every LintLang subprocess therefore runs from this handler's own directory
# rather than the user's project. That works on every supported interpreter.
# `-P` and PYTHONSAFEPATH, available from 3.11, drop the entry outright and are
# applied as well where they exist.
NEUTRAL_CWD = Path(__file__).resolve().parent
SAFE_PATH_SUPPORTED = sys.version_info >= (3, 11)
SAFE_PATH_ARGS = ("-P",) if SAFE_PATH_SUPPORTED else ()


def _isolated_env() -> dict[str, str]:
    """Return the parent environment with no relative import path.

    `-P` and PYTHONSAFEPATH drop the implicit working-directory entry, but
    neither filters PYTHONPATH: an inherited relative entry such as `.` is
    resolved against the child's working directory and would put a directory
    back on `sys.path`. Absolute entries are the caller's deliberate choice and
    are preserved.
    """
    env = os.environ.copy()
    env["PYTHONSAFEPATH"] = "1"
    python_path = env.get("PYTHONPATH")
    if python_path:
        absolute = [
            entry for entry in python_path.split(os.pathsep) if entry and os.path.isabs(entry)
        ]
        if absolute:
            env["PYTHONPATH"] = os.pathsep.join(absolute)
        else:
            env.pop("PYTHONPATH")
    return env


def _emit(context: str | None = None) -> None:
    output: dict[str, Any] = {}
    if context:
        output["hookSpecificOutput"] = {
            "hookEventName": "PostToolUse",
            "additionalContext": context,
        }
    print(json.dumps(output))


def _parse_version(text: str) -> tuple[int, ...] | None:
    """Parse `lintlang X.Y.Z` into a version tuple, or None if unparseable."""
    version = re.fullmatch(r"lintlang ([0-9]+)\.([0-9]+)\.([0-9]+)", text.strip())
    if version is None:
        return None
    try:
        return tuple(int(part) for part in version.groups())
    except ValueError:
        return None


def _probe(command: list[str]) -> tuple[bool, str]:
    """Probe `command --version`; return (meets minimum, what was observed).

    A slow start on a loaded machine is not a missing install, and an old
    version is not a broken one, so the observation distinguishes them for
    the message the agent relays to the user (the FP-sprint dogfood fix,
    reconciled with the minimum-version gate).
    """
    try:
        completed = subprocess.run(
            [*command, "--version"],
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            timeout=VERSION_PROBE_TIMEOUT,
            cwd=NEUTRAL_CWD,
            env=_isolated_env(),
        )
    except subprocess.TimeoutExpired:
        return False, f"did not answer `--version` within {VERSION_PROBE_TIMEOUT:g} seconds"
    except OSError as error:
        return False, f"could not be run ({error.strerror or error})"
    if completed.returncode != 0:
        return False, f"exited with status {completed.returncode} on `--version`"
    version = _parse_version(completed.stdout)
    if version is None:
        return False, "returned an unrecognized `--version` response"
    normalized = ".".join(str(part) for part in version)
    return version >= _MINIMUM_VERSION, f"reported 'lintlang {normalized}'"


def _is_pinned(command: list[str]) -> bool:
    """True when the installed runner meets the minimum version (>= pinned).

    The name is kept for compatibility with the existing test that
    monkeypatches it; the semantics are a minimum-version gate, not an
    exact-match pin. The exact `==` pin lives only in the install/fetch
    guidance the hook emits when no usable runner is found.
    """
    return _probe(command)[0]


def _module_command() -> list[str] | None:
    """Return the `-m lintlang` command, isolated from the user's project."""
    if importlib.util.find_spec("lintlang") is None:
        return None
    return [sys.executable, *SAFE_PATH_ARGS, "-m", "lintlang"]


def _lintlang_command(observed: list[str] | None = None) -> list[str] | None:
    """Return a usable LintLang command, recording each rejected candidate.

    When `observed` is given, every candidate that was probed and rejected
    appends what the probe saw, so the unavailable message can say why.
    """
    # The installed executable is preferred: its sys.path[0] is its own
    # directory, never the project the hook was invoked in.
    # Each candidate is probed exactly once: the same probe decides and, on
    # rejection, supplies the observation for the message. Probing twice
    # would double the worst-case wait on a loaded machine and could report
    # a different result than the one that decided.
    executable = shutil.which("lintlang")
    if executable:
        meets, report = _probe([executable])
        if meets:
            return [executable]
        if observed is not None:
            observed.append(f"the installed `lintlang` executable {report}")
    module_command = _module_command()
    if module_command is not None:
        meets, report = _probe(module_command)
        if meets:
            return module_command
        if observed is not None:
            observed.append(f"the Python module route {report}")
    return None


def _unavailable_message(observed: list[str]) -> str:
    if not observed:
        return (
            f"LintLang could not check the changed file because no lintlang {PINNED_VERSION} or newer is available. "
            f"Install it with `pipx install lintlang=={PINNED_VERSION}`, then retry the edit or run "
            "`lintlang scan <file>`."
        )
    return (
        f"LintLang could not check the changed file: this hook requires lintlang {PINNED_VERSION} or newer, and "
        f"{'; '.join(observed)}. If a probe was only slow, retry the edit or run `lintlang scan <file>`; "
        f"otherwise install the pinned version with `pipx install lintlang=={PINNED_VERSION}`."
    )


def _format_result(path: Path, result: dict[str, Any]) -> str | None:
    input_error = result.get("input_error")
    if input_error:
        return f"LintLang could not scan {path}: {input_error}"
    if result.get("skipped"):
        return None  # nothing agent-facing in the edited file: nothing to say

    findings = result.get("structural_findings") or []
    if not findings:
        return None

    lines = [
        f"LintLang found {len(findings)} issue(s) in {path} (verdict: {result.get('verdict', 'unknown')}).",
        "Repair the applicable findings, then keep the user's requested behavior intact:",
    ]
    for finding in findings[:MAX_FINDINGS]:
        code = finding.get("code") or finding.get("pattern_id") or "LintLang"
        severity = str(finding.get("severity", "unknown")).upper()
        location = finding.get("location") or "file"
        description = finding.get("description") or "Issue detected."
        suggestion = finding.get("suggestion")
        line = f"- [{severity} {code}] {location}: {description}"
        if suggestion:
            line += f" Suggested repair: {suggestion}"
        lines.append(line)
    if len(findings) > MAX_FINDINGS:
        lines.append(
            f"- {len(findings) - MAX_FINDINGS} additional finding(s) omitted; "
            f"run `lintlang scan -- {shlex.quote(str(path))}` for all details."
        )
    return "\n".join(lines)


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError):
        _emit()
        return 0

    tool_input = event.get("tool_input") or {}
    raw_path = tool_input.get("file_path")
    if not isinstance(raw_path, str):
        raw_path = (event.get("tool_response") or {}).get("filePath")
    if not isinstance(raw_path, str):
        _emit()
        return 0

    # Resolved before the neutral working directory is applied below, so a
    # relative path from the event still names the file the user just edited.
    path = Path(raw_path).resolve()
    if path.suffix.lower() not in SUPPORTED_SUFFIXES or not path.is_file():
        _emit()
        return 0

    observed: list[str] = []
    command = _lintlang_command(observed)
    if command is None:
        _emit(_unavailable_message(observed))
        return 0

    try:
        completed = subprocess.run(
            [*command, "scan", "--format", "json", "--", str(path)],
            capture_output=True,
            check=False,
            text=True,
            timeout=20,
            cwd=NEUTRAL_CWD,
            env=_isolated_env(),
        )
        payload = json.loads(completed.stdout)
        result = payload[0] if isinstance(payload, list) and payload else None
        if not isinstance(result, dict):
            raise ValueError("LintLang returned no file result")
    except (json.JSONDecodeError, OSError, subprocess.TimeoutExpired, ValueError) as error:
        _emit(
            f"LintLang could not check {path}: {error}. "
            f"Run `lintlang scan -- {shlex.quote(str(path))}` directly for diagnostics."
        )
        return 0

    _emit(_format_result(path, result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
