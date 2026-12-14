"""Qwen Code hook regressions for file scope and model-visible output."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "integrations/qwen-code/after_edit.py"
RULE = {"code": "H1.1", "severity": "high", "line": 3, "description": "private source excerpt"}
pytestmark = pytest.mark.skipif(os.name != "posix", reason="The Qwen hook uses POSIX file descriptors.")


@pytest.fixture
def workspace(tmp_path):
    project = tmp_path / "project with spaces"
    project.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    scanner = bin_dir / "lintlang"
    scanner_source = bin_dir / "scanner.py"
    scanner_source.write_text(
        "import json, sys\n"
        "assert sys.argv[1:4] == ['scan', '--format', 'json']\n"
        "assert sys.argv[4].startswith('--stdin-filename=') and sys.argv[5:] == ['-']\n"
        "assert sys.stdin.read() == 'instruction bytes'\n"
        f"print(json.dumps([{{'structural_findings': [{RULE!r}]}}]))\n",
        encoding="utf-8",
    )
    scanner.write_text(
        f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(scanner_source))} \"$@\"\n",
        encoding="utf-8",
    )
    scanner.chmod(0o700)
    return project, bin_dir


def run_hook(workspace, path, event_name="PostToolUse"):
    project, bin_dir = workspace
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT)],
        env={**os.environ, "PATH": str(bin_dir), "QWEN_PROJECT_DIR": str(project)},
        input=json.dumps({
            "hook_event_name": event_name, "tool_name": "write_file", "tool_input": {"file_path": str(path)},
        }),
        text=True, capture_output=True, check=True, timeout=10,
    )
    return json.loads(result.stdout)


def test_review_only_exposes_rule_metadata(workspace):
    project, _ = workspace
    skill = project / ".qwen/skills/draft/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("instruction bytes", encoding="utf-8")

    feedback = run_hook(workspace, skill)["hookSpecificOutput"]
    assert feedback == {
        "hookEventName": "PostToolUse",
        "additionalContext": "LintLang found 1 issue(s) in the edited instruction: HIGH H1.1 at line 3.",
    }


def test_skips_unrelated_and_out_of_scope_sources(workspace):
    project, _ = workspace
    outside = project.parent / "outside"
    outside.mkdir()
    (outside / "SKILL.md").write_text("instruction bytes", encoding="utf-8")
    (project / "QWEN.md").symlink_to(outside / "SKILL.md")
    (project / "other-skills").symlink_to(outside, target_is_directory=True)
    ordinary = project / "README.md"
    ordinary.write_text("instruction bytes", encoding="utf-8")

    for rejected in (
        outside / "SKILL.md", project / ".." / "outside" / "SKILL.md",
        project / "QWEN.md", project / "other-skills" / "SKILL.md", ordinary,
    ):
        assert run_hook(workspace, rejected) == {}


def test_skips_oversized_files_and_failed_edits(workspace):
    project, _ = workspace
    rules = project / "QWEN.md"
    rules.write_bytes(b"x" * (256 * 1024 + 1))
    assert run_hook(workspace, rules) == {}
    rules.write_text("instruction bytes", encoding="utf-8")
    assert run_hook(workspace, rules, "PostToolUseFailure") == {}
