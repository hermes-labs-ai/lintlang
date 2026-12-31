"""The 1,024-character limit belongs to Agent Skills, not to Claude Code subagents."""

import json

import pytest

from lintlang.cli import main

LONG = "Use when the user asks for a code review. " + "It checks one named change for errors. " * 40


def codes(capsys, *argv):
    main(["scan", *argv, "--format", "json"])
    (row,) = json.loads(capsys.readouterr().out)
    assert row["input_error"] is None
    return [finding["code"] for finding in row["structural_findings"]]


def definition(tmp_path, name, description=LONG):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nname: reviewer\ndescription: {description}\n---\nReport each error once.\n")


def test_long_subagent_description_is_within_the_host_contract(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert len(LONG) > 1024
    definition(tmp_path, ".claude/agents/reviewer.md")
    assert codes(capsys, ".claude/agents/reviewer.md") == []
    assert codes(capsys, "--discover", ".") == []
    assert codes(capsys, ".") == []
    monkeypatch.chdir(tmp_path / ".claude" / "agents")
    assert codes(capsys, "--discover", ".") == []


@pytest.mark.parametrize("name", [
    ".claude/skills/reviewer/SKILL.md", "reviewer/SKILL.md", ".claude/agents/reviewer/SKILL.md",
    ".claude/commands/reviewer.md",
])
def test_the_limit_still_applies_to_skills_and_commands(tmp_path, monkeypatch, capsys, name):
    monkeypatch.chdir(tmp_path)
    definition(tmp_path, name)
    assert "H1.7" in codes(capsys, name)


def test_other_description_checks_still_apply_to_subagents(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    definition(tmp_path, ".claude/agents/reviewer.md", "Reviews")
    assert "H1.2" in codes(capsys, ".claude/agents/reviewer.md")
