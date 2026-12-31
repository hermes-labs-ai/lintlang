"""Report local LintLang findings after a Factory Droid instruction edit."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_ROOTS = {(".factory", "skills"), (".agents", "skills"), (".agent", "skills")}
RULE_CODE = re.compile(r"[HOP][0-9]+(?:\.[0-9]+)?\Z")
SCAN_TIMEOUT = 8
HOOK_DIR = Path(__file__).absolute().parent


def instruction_file(event: object, root: Path) -> Path | None:
    if not isinstance(event, dict) or event.get("hook_event_name") != "PostToolUse":
        return None
    if event.get("tool_name") not in ("Create", "Edit"):
        return None
    params = event.get("tool_input")
    raw_path = params.get("file_path") if isinstance(params, dict) else None
    if not isinstance(raw_path, str) or not raw_path or "\0" in raw_path:
        return None

    try:
        canonical_root = root.resolve(strict=True)
        path = root / raw_path
        if path.is_relative_to(root):
            parts = path.relative_to(root).parts
        elif path.is_relative_to(canonical_root):
            parts = path.relative_to(canonical_root).parts
        else:
            return None
        if not parts or any(part in {"..", ".git"} or part.lower().endswith(".photoslibrary") for part in parts):
            return None
        if parts[-1] != "AGENTS.md" and not (parts[:2] in SKILL_ROOTS and len(parts) >= 4 and parts[-1] == "SKILL.md"):
            return None
        path = canonical_root.joinpath(*parts)
        if path.resolve(strict=True) == path and path.is_file():
            return path
    except (OSError, RuntimeError, UnicodeError):
        pass
    return None


def scan_notice(path: Path) -> str | None:
    directories = [part for part in os.get_exec_path() if os.path.isabs(part)]
    launcher = "lintlang.exe" if os.name == "nt" else "lintlang"
    executable = next(
        (match for directory in directories if (match := shutil.which(str(Path(directory) / launcher)))), None
    )
    if executable is None:
        return "LintLang could not check the edited instruction file. Install lintlang and put it on Droid's PATH."

    fallback = "LintLang could not inspect the edited instruction file. Run `lintlang scan` on that file for details."
    env = {key: value for key, value in os.environ.items() if key not in {"PYTHONPATH", "PYTHONHOME"}}
    env["PATH"] = os.pathsep.join(directories)
    env["PYTHONSAFEPATH"] = "1"
    try:
        process = subprocess.run(
            [executable, "scan", "--format", "json", "--", str(path)],
            cwd=HOOK_DIR,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=SCAN_TIMEOUT,
            check=False,
        )
        results = json.loads(process.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return fallback

    if process.returncode or not isinstance(results, list) or len(results) != 1:
        return fallback
    result = results[0]
    if not isinstance(result, dict) or result.get("verdict") not in ("PASS", "REVIEW", "FAIL"):
        return fallback
    findings = result.get("structural_findings")
    if not isinstance(findings, list):
        return fallback
    if not findings:
        return None
    codes = sorted(
        {
            code
            for item in findings
            if isinstance(item, dict) and isinstance(code := item.get("code"), str) and RULE_CODE.fullmatch(code)
        }
    )
    detail = f" ({', '.join(codes[:8])})" if codes else ""
    return (
        f"LintLang reported {result['verdict']} on the edited instruction file{detail}. "
        "Run `lintlang scan --show-all` on that file to see locations and suggested repairs."
    )


def main() -> None:
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (ValueError, OSError, RecursionError):
        event = None
    path = instruction_file(event, HOOK_DIR.parents[1])
    notice = scan_notice(path) if path else None
    print(json.dumps({"systemMessage": notice} if notice else {}))


if __name__ == "__main__":
    main()
