import json
import os
import runpy
import shutil
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

CHECK = Path(__file__).resolve().parents[1] / "examples" / "skillevaluator" / "check.py"
runner = runpy.run_path(str(CHECK))
lint_skill = runner["lint_skill"]
main = runner["main"]


def test_lintlang_disabled_and_missing_are_distinct(monkeypatch, tmp_path):
    calls = []

    def which(command):
        calls.append(command)
        return None

    monkeypatch.setattr(shutil, "which", which)
    assert lint_skill(tmp_path, enabled=False)["status"] == "disabled"
    assert calls == []
    report = lint_skill(tmp_path, enabled=True)
    assert calls == ["lintlang"]
    assert report["status"] == "unavailable"
    assert report["verdict"] is None
    assert report["findings"] == []


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({}, "clean"),
        ({"inspected": {"skill_description": 1}}, "error"),
        ({"not_inspected": ["instructions"]}, "error"),
        ({"file": "elsewhere.md"}, "error"),
        ({"skipped": "empty"}, "error"),
        ({"input_error": "unreadable"}, "error"),
        ({"verdict": "REVIEW"}, "error"),
        (
            {
                "structural_findings": [
                    {"code": "H2", "line": 3, "severity": "low", "description": "d", "suggestion": "s"}
                ]
            },
            "findings",
        ),
    ],
)
def test_lintlang_advisory_requires_confirmed_instruction_coverage(monkeypatch, tmp_path, changes, status):
    source = tmp_path / "SKILL.md"
    source.write_text("# Skill\n", encoding="utf-8")
    row = {
        "file": str(source),
        "input_error": None,
        "skipped": None,
        "inspected": {"instructions": 1},
        "not_inspected": [],
        "verdict": "PASS",
        "structural_findings": [],
    } | changes

    def command(executable, *arguments):
        assert executable == "/local/bin/lintlang"
        if arguments == ("--version",):
            return "lintlang 0.10.0\n"
        assert arguments == ("scan", str(source), "--format", "json")
        return json.dumps([row])

    monkeypatch.setattr(shutil, "which", lambda _name: "/local/bin/lintlang")
    monkeypatch.setitem(lint_skill.__globals__, "lintlang_command", command)
    report = lint_skill(tmp_path, enabled=True)
    assert report["version"] == "0.10.0"
    assert report["status"] == status
    if status == "error":
        assert report["verdict"] is None
    if status == "findings":
        assert report["verdict"] == "PASS"
        assert report["findings"] == [{"file": "SKILL.md", **row["structural_findings"][0]}]


@pytest.mark.parametrize("terminal", ["ascii", "closed_pipe", "absent"])
def test_advisory_display_preserves_json_and_native_exit(monkeypatch, tmp_path, terminal):
    skill = tmp_path / "sample-skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("# Skill\n", encoding="utf-8")
    output = tmp_path / "reports"
    advisory = {
        "status": "findings",
        "version": "0.10.0",
        "verdict": "REVIEW",
        "findings": [
            {
                "file": "SKILL.md",
                "line": 2,
                "code": "H6",
                "severity": "medium",
                "description": "JSON — XML",
                "suggestion": "Choose one.",
            }
        ],
    }
    monkeypatch.setattr(sys, "argv", [str(CHECK), str(skill), "--output", str(output), "--lintlang"])
    monkeypatch.setattr(shutil, "which", lambda name: f"/local/bin/{name}")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=7))
    monkeypatch.setitem(main.__globals__, "lint_skill", lambda *args: advisory)

    terminal_output = tmp_path / "terminal.txt"
    if terminal == "ascii":
        stream = terminal_output.open("w", encoding="ascii", errors="strict")
    elif terminal == "closed_pipe":
        reader, writer = os.pipe()
        os.close(reader)
        stream = os.fdopen(writer, "w", encoding="utf-8")
    else:
        stream = nullcontext()
    with stream as stdout:
        monkeypatch.setattr(sys, "stdout", stdout)
        assert main() == 7
    assert json.loads((output / "lintlang-advisory.json").read_text(encoding="utf-8")) == advisory
    if terminal == "ascii":
        assert r"JSON \u2014 XML" in terminal_output.read_text(encoding="ascii")


@pytest.mark.parametrize("alias", ["direct", "case", "symlink"])
def test_report_directory_cannot_be_created_beneath_skill_alias(monkeypatch, tmp_path, capsys, alias):
    skill = tmp_path / "sample-skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("# Skill\n", encoding="utf-8")
    (skill / "assets").mkdir()
    target = skill
    if alias == "case":
        target = skill.with_name("SAMPLE-SKILL")
        if not target.exists():
            pytest.skip("A case-insensitive filesystem is required for this alias")
        assert target.samefile(skill)
    elif alias == "symlink":
        target = skill.with_name("linked-skill")
        try:
            target.symlink_to(skill, target_is_directory=True)
        except OSError:
            if os.name == "nt":
                pytest.skip("Directory symlinks are unavailable")
            raise
    output = target / "assets" / "new" / "reports"
    monkeypatch.setattr(sys, "argv", [str(CHECK), str(skill), "--output", str(output)])
    monkeypatch.setattr(shutil, "which", lambda name: f"/local/bin/{name}")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: pytest.fail("Unexpected native evaluation"))
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "Choose a new report directory outside the skill." in capsys.readouterr().err
    assert not output.parent.exists()


def test_advisory_write_failure_preserves_native_exit_and_leaves_no_report(monkeypatch, tmp_path):
    skill = tmp_path / "sample-skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("# Skill\n", encoding="utf-8")
    output = tmp_path / "reports"
    monkeypatch.setattr(sys, "argv", [str(CHECK), str(skill), "--output", str(output), "--lintlang"])
    monkeypatch.setattr(shutil, "which", lambda name: f"/local/bin/{name}")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0))
    advisory = {"status": "clean", "version": "0.10.0", "verdict": "PASS", "findings": []}
    monkeypatch.setitem(main.__globals__, "lint_skill", lambda *args: advisory)

    def fail_to_commit(pending, destination):
        assert destination == output / "lintlang-advisory.json"
        assert json.loads(pending.read_text(encoding="utf-8")) == advisory
        raise OSError("quota exceeded")

    monkeypatch.setattr(Path, "replace", fail_to_commit)
    stdout_path = tmp_path / "stdout.txt"
    stderr_path = tmp_path / "stderr.txt"
    with stdout_path.open("w", encoding="ascii") as stdout, stderr_path.open("w", encoding="ascii") as stderr:
        monkeypatch.setattr(sys, "stdout", stdout)
        monkeypatch.setattr(sys, "stderr", stderr)
        assert main() == 0
    assert not list(output.iterdir())
    assert stdout_path.read_text(encoding="ascii") == "LintLang 0.10.0 static advisory: clean (PASS)\n"
    assert (
        stderr_path.read_text(encoding="ascii") == "Could not write lintlang-advisory.json to the report directory.\n"
    )
