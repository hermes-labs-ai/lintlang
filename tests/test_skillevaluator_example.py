import json
import runpy
import shutil
from pathlib import Path

import pytest

CHECK = Path(__file__).resolve().parents[1] / "examples" / "skillevaluator" / "check.py"
lint_skill = runpy.run_path(str(CHECK))["lint_skill"]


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
