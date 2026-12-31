"""A skill description is not a system prompt that lacks task boundaries."""

import json

import pytest

from lintlang.cli import main

STATEFUL = (
    "Use when the user continues earlier work. It remembers the user across sessions and keeps their "
    "preferences from previous conversations for later tasks. " + "It then lists the open tasks in the project. " * 9
)


def findings(capsys, name, code="H4"):
    main(["scan", name, "--format", "json"])
    (row,) = json.loads(capsys.readouterr().out)
    return [(f["severity"], f["location"], f["description"]) for f in row["structural_findings"] if f["code"] == code]


def write(tmp_path, name, text):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.mark.parametrize("name", [
    ".claude/skills/memory/SKILL.md", ".claude/agents/memory.md", ".github/agents/memory.agent.md",
    ".cursor/rules/memory.mdc",
])
def test_long_description_is_not_reported_as_a_system_prompt(tmp_path, monkeypatch, capsys, name):
    monkeypatch.chdir(tmp_path)
    assert len(STATEFUL) > 500
    write(tmp_path, name, f"---\nname: memory\ndescription: {STATEFUL}\n---\nList the open tasks.\n")
    assert findings(capsys, name) == []


def test_the_same_text_as_a_system_prompt_is_still_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    write(tmp_path, "agent.yaml", f"system_prompt: '{STATEFUL}'\n")
    assert [f[0] for f in findings(capsys, "agent.yaml")] == ["medium"]


def test_unlimited_retention_in_a_description_is_still_high(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    name = ".claude/skills/memory/SKILL.md"
    write(tmp_path, name, "---\nname: memory\ndescription: Use when resuming work. Remember everything from the "
          "entire conversation history.\n---\nList the open tasks.\n")
    assert [f[:2] for f in findings(capsys, name)][:1] == [("high", "skill.description")]
