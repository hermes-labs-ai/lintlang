import importlib.util
import io
import json
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "integrations/factory-droid/hooks/lintlang_post_tool.py"
SPEC = importlib.util.spec_from_file_location("lintlang_post_tool", HOOK)
assert SPEC is not None and SPEC.loader is not None
hook = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hook)


def edit(file_path: str, *, tool: str = "Edit") -> dict:
    return {"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": {"file_path": file_path}}


def test_changed_file_scope(tmp_path):
    project = tmp_path / "project with spaces"
    project.mkdir()
    project_alias = tmp_path / "project symlink"
    project_alias.symlink_to(project, target_is_directory=True)
    outside = tmp_path / "AGENTS.md"
    outside.touch()
    skills = project / ".factory" / "skills" / "review"
    skills.mkdir(parents=True)
    instruction = skills / "SKILL.md"
    instruction.touch()
    ordinary = project / "project-notes.md"
    ordinary.touch()
    (project / "AGENTS.md").symlink_to(outside)

    assert hook.instruction_file(edit(str(instruction), tool="Create"), project) == instruction
    assert hook.instruction_file(edit(str(instruction.relative_to(project))), project) == instruction
    assert (
        hook.instruction_file(edit(str(project_alias / instruction.relative_to(project))), project_alias) == instruction
    )
    assert hook.instruction_file(edit(str(instruction), tool="ApplyPatch"), project) is None
    for target in (outside, ordinary, "../AGENTS.md", "AGENTS.md", "missing/AGENTS.md", "bad\0name/AGENTS.md"):
        assert hook.instruction_file(edit(str(target)), project) is None
    assert hook.instruction_file({"tool_input": None}, project) is None


def test_hook_reads_utf8_even_when_console_uses_a_different_encoding(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(hook, "HOOK_DIR", tmp_path / ".factory" / "hooks")
    path = tmp_path / "AGENTS.md"
    path.touch()
    event = edit(str(path))
    event["tool_input"]["new_str"] = "Example with a curly quotation mark ”"
    payload = json.dumps(event, ensure_ascii=False).encode("utf-8")
    monkeypatch.setattr(hook.sys, "stdin", io.TextIOWrapper(io.BytesIO(payload), encoding="cp1252"))

    def scan(target):
        assert target == path
        return "Example warning"

    monkeypatch.setattr(hook, "scan_notice", scan)
    hook.main()
    assert json.loads(capsys.readouterr().out) == {"systemMessage": "Example warning"}


@pytest.mark.parametrize(
    "verdict,returncode,expect_warning", [("PASS", 0, False), ("FAIL", 0, True), ("ERROR", 2, True)]
)
def test_scan_publishes_verdict_and_codes_only(monkeypatch, tmp_path, verdict, returncode, expect_warning):
    filename = tmp_path / "input with spaces" / "AGENTS.md"
    findings = (
        [{"code": "H1.1", "evidence": "RAW_PROBE_SECRET"}, {"code": "RAW_PROBE_SECRET"}] if verdict == "FAIL" else []
    )
    result = {"verdict": verdict, "structural_findings": findings}

    installed = tmp_path / "installed"
    monkeypatch.setenv("PATH", f".{hook.os.pathsep}{installed}")
    monkeypatch.setattr(hook.shutil, "which", lambda executable: executable)
    launcher = "lintlang.exe" if hook.os.name == "nt" else "lintlang"

    def mock_scan(args, **kwargs):
        assert args == [str(installed / launcher), "scan", "--format", "json", "--", str(filename)]
        assert kwargs["env"]["PATH"] == str(installed)
        assert "PYTHONPATH" not in kwargs["env"]
        return subprocess.CompletedProcess(args, returncode, json.dumps([result]), "RAW_PROBE_SECRET")

    monkeypatch.setattr(hook.subprocess, "run", mock_scan)
    warning = hook.scan_notice(filename)

    assert bool(warning) == expect_warning
    if warning:
        assert "RAW_PROBE_SECRET" not in warning
        assert str(filename) not in warning
        assert ("H1.1" in warning) == (verdict == "FAIL")
