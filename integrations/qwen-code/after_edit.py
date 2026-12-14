"""Report local LintLang diagnostics after a Qwen Code instruction edit."""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

MAX_FILE_BYTES = 256 * 1024
MAX_EVENT_BYTES = 1024 * 1024
MAX_FINDINGS = 5
SEVERITIES = {"critical", "high", "medium", "low", "info"}


def edited_instruction(event, root):
    if not isinstance(event, dict) or event.get("hook_event_name") != "PostToolUse":
        return None
    tool_input = event.get("tool_input")
    if event.get("tool_name") not in ("write_file", "edit") or not isinstance(tool_input, dict):
        return None
    raw_path = tool_input.get("file_path")
    if not isinstance(raw_path, str) or "\0" in raw_path:
        return None
    try:
        path = Path(raw_path).relative_to(root)
    except ValueError:
        return None
    if ".." in path.parts:
        return None
    if path.name in {"QWEN.md", "AGENTS.md", "SKILL.md"}:
        return path
    if path == Path(".qwen/QWEN.local.md"):
        return path
    if path.parts[:2] in {(".qwen", "rules"), (".qwen", "agents")} and path.suffix == ".md":
        return path
    return None


def read_instruction(root, relative):
    no_follow = os.O_NOFOLLOW | os.O_RDONLY
    directory_flags = no_follow | os.O_DIRECTORY
    with ExitStack() as opened:
        directory = os.open(root, directory_flags)
        opened.callback(os.close, directory)
        for part in relative.parts[:-1]:
            directory = os.open(part, directory_flags, dir_fd=directory)
            opened.callback(os.close, directory)
        descriptor = os.open(relative.name, no_follow | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(descriptor, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                return None
            data = source.read(MAX_FILE_BYTES + 1)
    return data if len(data) <= MAX_FILE_BYTES else None


def audit(relative, data):
    absolute_path = os.pathsep.join(part for part in os.get_exec_path() if os.path.isabs(part))
    executable = shutil.which("lintlang", path=absolute_path) if absolute_path else None
    if not executable:
        return "LintLang is unavailable. Put lintlang 0.10.0 on Qwen Code's PATH."
    try:
        scan = subprocess.run(
            [executable, "scan", "--format", "json", f"--stdin-filename={relative}", "-"],
            input=data, capture_output=True, timeout=5, check=True,
        )
        (report,) = json.loads(scan.stdout)
        findings = report["structural_findings"]
        if report.get("input_error") or report.get("skipped") or report.get("not_inspected"):
            return "LintLang did not fully inspect the edited instruction. Run lintlang scan on it directly."
        lines = []
        for finding in findings[:MAX_FINDINGS]:
            code, severity, line = (finding[key] for key in ("code", "severity", "line"))
            if re.fullmatch(r"(?:H[1-7]|P[12]|O1)(?:\.\d+)*", code) and severity in SEVERITIES:
                location = f" at line {line}" if type(line) is int and line > 0 else ""
                lines.append(f"{severity.upper()} {code}{location}")
        if lines:
            return f"LintLang found {len(findings)} issue(s) in the edited instruction: " + "; ".join(lines) + "."
    except (subprocess.SubprocessError, OSError, ValueError, AttributeError, KeyError, TypeError):
        return "LintLang could not scan the edited instruction. Run lintlang scan on it directly."
    return None


def main():
    message = None
    try:
        payload = sys.stdin.buffer.read(MAX_EVENT_BYTES + 1)
        root_text = os.environ.get("QWEN_PROJECT_DIR")
        if root_text and len(payload) <= MAX_EVENT_BYTES:
            root = Path(root_text)
            relative = edited_instruction(json.loads(payload), root)
            if relative is not None and root.is_absolute():
                try:
                    data = read_instruction(root, relative)
                except OSError:
                    data = None
                if data is not None:
                    message = audit(relative, data)
    except (OSError, ValueError):
        pass
    output = {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}} if message else {}
    print(json.dumps(output))


if __name__ == "__main__":
    main()
