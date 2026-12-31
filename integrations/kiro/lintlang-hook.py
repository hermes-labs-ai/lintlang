"""Report a local LintLang scan for one Kiro steering file or skill."""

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

_SUPPORTED_PATH = re.compile(r"\.kiro/(?:steering/.+\.md|skills/[^/]+/SKILL\.md)\Z")
_FINDING_ID = re.compile(r"(?:H[1-7]|P[12])(?:\.\d+)?\Z")
_SEVERITIES = {"critical", "high", "medium", "low", "info"}
_LIMIT = 6


def instruction_path(event: object, root: Path) -> Path | None:
    if not isinstance(event, dict) or event.get("hook_event_name") not in ("PostFileCreate", "PostFileSave"):
        raise ValueError("Expected a Kiro file-create or file-save event.")
    raw_path = event.get("file_path")
    if not isinstance(raw_path, str) or not raw_path or "\x00" in raw_path:
        raise ValueError("The Kiro event did not name a valid file.")
    path = Path(raw_path)
    if ".." in path.parts:
        return None
    if path.is_absolute():
        # Kiro can retain a logical prefix, such as /tmp on macOS. Resolve
        # only the workspace prefix. The scanner opens all components below it.
        for index, part in enumerate(path.parts):
            if part == ".kiro" and Path(*path.parts[:index]).resolve() == root:
                path = Path(*path.parts[index:])
                break
    return path if _SUPPORTED_PATH.fullmatch(path.as_posix()) else None


def scan(path: Path, scanner: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    # Open every path component without following symlinks, then keep the
    # opened file attached to the scanner so it never reopens a workspace path.
    with ExitStack() as stack:
        parent = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
        stack.callback(os.close, parent)
        for component in path.parts[:-1]:
            parent = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            stack.callback(os.close, parent)
        target = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        stack.callback(os.close, target)
        if not stat.S_ISREG(os.fstat(target).st_mode):
            raise ValueError("LintLang scans regular files only.")
        return subprocess.run(
            [scanner, "scan", "--format", "json", "--stdin-filename", path.as_posix(), "--", "-"],
            stdin=target,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )


def report(result: subprocess.CompletedProcess[str]) -> None:
    if result.returncode:
        raise ValueError("LintLang could not scan this edit. Run `lintlang scan -- <file>` for details.")
    payload = json.loads(result.stdout)
    if not isinstance(payload, list) or len(payload) != 1 or not isinstance(payload[0], dict):
        raise ValueError("Unexpected LintLang report. Check `lintlang --version` and try version 1.0.1.")
    verdict = payload[0].get("verdict")
    findings = payload[0].get("structural_findings")
    if verdict not in ("PASS", "REVIEW", "FAIL") or not isinstance(findings, list):
        raise ValueError("LintLang returned no complete scan. Run `lintlang scan -- <file>` for details.")

    # Kiro sends stdout to the agent. Emit bounded identifiers and locations,
    # never matched text, evidence, suggestions, file names, or the input event.
    summary = []
    for finding in findings[:_LIMIT]:
        if not isinstance(finding, dict):
            continue
        code, severity, line = (finding.get(key) for key in ("code", "severity", "line"))
        if not isinstance(code, str) or not _FINDING_ID.fullmatch(code):
            continue
        if not isinstance(severity, str) or severity not in _SEVERITIES:
            continue
        location = f" at line {line}" if type(line) is int and line > 0 else ""
        summary.append(f"{code} ({severity}{location})")
    detail = f". {', '.join(summary)}" if summary else ""
    noun = "finding" if len(findings) == 1 else "findings"
    print(f"LintLang {verdict}. {len(findings)} {noun}{detail}.")
    if findings:
        print("For repair guidance, run `lintlang scan --show-all -- <edited file>` locally.")


def main() -> int:
    try:
        path = instruction_path(json.load(sys.stdin), Path.cwd())
        if path is None:
            return 0
        # Ignore relative search directories and Python import overrides.
        env = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
        env["PATH"] = os.pathsep.join(entry for entry in os.get_exec_path() if os.path.isabs(entry))
        scanner = shutil.which("lintlang", path=env["PATH"])
        if scanner is None:
            raise ValueError("Install LintLang 1.0.1 on Kiro's PATH, then retry the edit.")
        report(scan(path, scanner, env))
        return 0
    except (json.JSONDecodeError, UnicodeError):
        print("LintLang could not read the Kiro event or the scanner report.", file=sys.stderr)
    except (OSError, subprocess.TimeoutExpired):
        print("LintLang could not open or scan this file. Check the file, permissions, and CLI.", file=sys.stderr)
    except ValueError as error:
        print(error, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
