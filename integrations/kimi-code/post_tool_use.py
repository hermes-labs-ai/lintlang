#!/usr/bin/env python3
"""Add a local LintLang advisory to Kimi Code's successful Write/Edit result."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Any

INSTRUCTION_NAMES = {"AGENTS.md", "SKILL.md"}
INSTALL = "uv tool install 'lintlang==1.0.1'"
FINDING_CODE = re.compile(r"[HPO][1-9](?:\.[0-9]+)?")
MAX_WRITE_RESULT = 2000  # Kimi Code 2.10 sends at most this many characters.
MAX_FILE_BYTES = 512 * 1024


def result_path(payload: dict[str, Any]) -> tuple[Path, Path, str] | None:
    tool = payload.get("tool_name")
    if payload.get("hook_event_name") != "PostToolUse" or tool not in ("Write", "Edit"):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    filename = tool_input.get("path")
    original = payload.get("tool_output")
    cwd = payload.get("cwd")
    if not all(isinstance(value, str) and value for value in (filename, original, cwd)):
        return None
    # Kimi provides a bounded text projection. Only extend the known full results
    # of these local text tools. Other shapes may be truncated or contain parts.
    prefix = r"(?:Wrote|Appended) [0-9]+ bytes to " if tool == "Write" else r"Replaced [0-9]+ occurrences? in "
    if len(original) >= MAX_WRITE_RESULT or not re.fullmatch(prefix + re.escape(filename), original):
        return None
    path = Path(filename)
    root = Path(cwd)
    if not root.is_absolute() or ".." in root.parts:
        return None
    if path.name not in INSTRUCTION_NAMES or ".." in path.parts or filename.startswith("~"):
        return None
    try:
        relative = (root / path).relative_to(root)
    except ValueError:
        return None
    return root, relative, original


def read_instruction(root: Path, relative: Path) -> bytes | None:
    # Walk from the filesystem root using directory descriptors, as in the
    # Herdr integration. A replaced workspace or parent cannot turn the next
    # open into a traversal of an unrelated symlink.
    search_only = getattr(os, "O_SEARCH", getattr(os, "O_PATH", os.O_RDONLY))
    directory_flags = search_only | os.O_DIRECTORY | os.O_NOFOLLOW
    file_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        with ExitStack() as stack:
            directory = os.open(root.anchor, directory_flags)
            stack.callback(os.close, directory)
            for part in (*root.parts[1:], *relative.parts[:-1]):
                directory = os.open(part, directory_flags, dir_fd=directory)
                stack.callback(os.close, directory)
            descriptor = os.open(relative.name, file_flags, dir_fd=directory)
            stack.callback(os.close, descriptor)
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                return None
            with os.fdopen(descriptor, "rb", closefd=False) as source:
                return source.read(MAX_FILE_BYTES + 1)
    except (OSError, ValueError):
        return None


def review(file: Path, content: bytes) -> str | None:
    if len(content) > MAX_FILE_BYTES:
        return "Skipped because the file exceeds 512 KiB. Run LintLang manually to inspect it."
    fixed_path = os.pathsep.join(path for path in os.get_exec_path() if os.path.isabs(path))
    executable = shutil.which("lintlang", path=fixed_path)
    if executable is None:
        return f"Skipped because lintlang is unavailable on PATH. Run `{INSTALL}` and restart Kimi."
    try:
        environment = os.environ.copy()
        environment["PATH"] = fixed_path
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment["PYTHONSAFEPATH"] = "1"
        result = subprocess.run(
            [executable, "scan", "--format", "json", "--stdin-filename", str(file), "-"],
            input=content,
            capture_output=True,
            timeout=5,
            check=False,
            cwd=Path(__file__).resolve().parent,
            env=environment,
        )
        reports = json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return "Could not complete the scan. Run `lintlang --version` and scan the file in the terminal."
    if result.returncode != 0 or not isinstance(reports, list) or len(reports) != 1:
        return "Could not complete the scan. Run LintLang on the file in the terminal."
    report = reports[0]
    if not isinstance(report, dict) or report.get("input_error") or report.get("skipped"):
        return "Could not inspect the file. Run LintLang on the file in the terminal."
    findings = report.get("structural_findings", [])
    if not isinstance(findings, list) or report.get("verdict") not in ("PASS", "REVIEW", "FAIL"):
        return "Could not read the scan report. Check that LintLang 0.10.0 or newer is installed."
    if not findings:
        return None
    codes = []
    for finding in findings[:5]:
        if not isinstance(finding, dict):
            continue
        code = finding.get("code")
        line = finding.get("line")
        if isinstance(code, str) and FINDING_CODE.fullmatch(code):
            codes.append(f"{code} at line {line}" if type(line) is int and line > 0 else code)
    details = f" ({', '.join(codes)})" if codes else ""
    return f"{report['verdict']}: {len(findings)} structural finding(s){details}. Run `lintlang scan --show-all` on the file for details."


def main() -> None:
    if os.name != "posix":
        return
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return
    target = result_path(payload) if isinstance(payload, dict) else None
    if target is None:
        return
    root, relative, original = target
    content = read_instruction(root, relative)
    if content is None:
        return
    advisory = review(root / relative, content)
    if advisory:
        updated = f"{original}\n\nLintLang: {advisory}"
        print(json.dumps({"hookSpecificOutput": {"updatedToolOutput": updated}}))


if __name__ == "__main__":
    main()
