"""Regression checks for Kimi's bounded hook input and output."""

import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

HOOK = Path(__file__).resolve().parents[1] / "integrations" / "kimi-code" / "post_tool_use.py"
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Kimi hook targets macOS and Linux")
SPEC = importlib.util.spec_from_file_location("kimi_code_hook", HOOK)
assert SPEC and SPEC.loader
hook = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hook)


def event(root, filename="AGENTS.md"):
    return {
        "hook_event_name": "PostToolUse",
        "cwd": str(root),
        "tool_name": "Write",
        "tool_input": {"path": filename, "content": "PRIVATE_TASK_TEXT"},
        "tool_output": f"Wrote 17 bytes to {filename}",
    }


@pytest.mark.parametrize("filename", ["AGENTS.md", ".kimi-code/skills/example/SKILL.md"])
def test_advisory_preserves_kimi_output_without_echoing_report(tmp_path, monkeypatch, capsys, filename):
    tmp_path = tmp_path.resolve()
    file = tmp_path / filename
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("PRIVATE_FILE_TEXT")
    payload = event(tmp_path, filename)
    monkeypatch.setattr(hook.json, "load", lambda _stdin: payload)
    monkeypatch.setattr(hook.shutil, "which", lambda *args, **kwargs: "/trusted/lintlang")

    def scan(argv, **options):
        assert argv[-1] == "-"
        assert options["input"] == b"PRIVATE_FILE_TEXT"
        assert options["cwd"] == HOOK.parent
        return SimpleNamespace(returncode=0, stdout=b'''[{
          "verdict":"FAIL",
          "structural_findings":[{"code":"H1.1","line":3,"evidence":"PRIVATE_FILE_TEXT"}]
        }]''')

    monkeypatch.setattr(hook.subprocess, "run", scan)
    hook.main()
    stdout = capsys.readouterr().out
    assert "PRIVATE" not in stdout
    assert hook.json.loads(stdout)["hookSpecificOutput"]["updatedToolOutput"].startswith(
        f"Wrote 17 bytes to {filename}\n\nLintLang: FAIL: 1 structural finding(s) (H1.1 at line 3)."
    )


def test_skips_outside_paths_symlinks_and_unknown_output(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "AGENTS.md"
    outside.write_text("External instructions")
    (root / "AGENTS.md").symlink_to(outside)
    assert hook.read_instruction(root.resolve(), Path("AGENTS.md")) is None
    assert hook.result_path(event(root, str(outside))) is None
    assert hook.result_path(event(root, "../AGENTS.md")) is None

    file = root / "SKILL.md"
    file.touch()
    payload = event(root, "SKILL.md")
    payload["tool_output"] = "x" * 2000
    assert hook.result_path(payload) is None
    assert hook.result_path(event(root, "README.md")) is None


def test_clean_edit_stays_quiet(tmp_path, monkeypatch, capsys):
    tmp_path = tmp_path.resolve()
    (tmp_path / "AGENTS.md").write_text("Check the build after making edits.")
    payload = event(tmp_path)
    payload["tool_name"] = "Edit"
    payload["tool_output"] = "Replaced 1 occurrence in AGENTS.md"
    monkeypatch.setattr(hook.json, "load", lambda _stdin: payload)
    monkeypatch.setattr(hook, "review", lambda _file, _content: None)
    hook.main()
    assert capsys.readouterr().out == ""


def test_missing_lintlang_has_recovery_instruction(tmp_path, monkeypatch):
    monkeypatch.setattr(hook.shutil, "which", lambda *args, **kwargs: None)
    result = hook.review(tmp_path / "AGENTS.md", b"Instructions")
    assert "unavailable on PATH" in result
    assert "uv tool install 'lintlang==0.10.0'" in result


def test_open_checks_parent_at_read_time_and_skips_fifos(tmp_path):
    root = tmp_path.resolve() / "workspace"
    skill = root / "skill"
    outside = tmp_path / "outside"
    skill.mkdir(parents=True)
    outside.mkdir()
    (outside / "SKILL.md").write_text("Outside the workspace")
    payload = event(root, "skill/SKILL.md")
    checked_root, relative, _ = hook.result_path(payload)

    skill.rmdir()
    skill.symlink_to(outside, target_is_directory=True)
    assert hook.read_instruction(checked_root, relative) is None

    os.mkfifo(root / "AGENTS.md")
    assert hook.read_instruction(checked_root, Path("AGENTS.md")) is None
