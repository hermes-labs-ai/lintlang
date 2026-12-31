"""A subagent that Claude Code cannot load must not vanish from discovery."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main

GOOD = "# Rules\n\nRun `make test` before you push.\n"
TWO_DOCUMENTS = '---\nlockfileVersion: "9.0"\n---\nlockfileVersion: "9.0"\n'


def write(root: Path, name: str, content: str | bytes) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def scan(capsys, *args):
    rc = main(["scan", *args, "--format", "json"])
    captured = capsys.readouterr()
    return rc, {Path(row["file"]).as_posix(): row for row in json.loads(captured.out)}, captured.err


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write(tmp_path, "AGENTS.md", GOOD)
    return tmp_path


# Claude Code 2.1.358 rejects or skips each of these.
BROKEN_AGENTS = {
    "unterminated-quote": "---\nname: a\ndescription: \"Use when reviewing\n---\nReview code.\n",
    "nested-colon": "---\nname: a\ndescription: x\nhooks:\n  a: b: c\n---\nReview code.\n",
    "line-without-a-key": "---\nname: a\ndescription: x\nno key here\n---\nReview code.\n",
    "unclosed": "---\nname: a\ndescription: Use when reviewing code.\n\nReview code.\n",
    "dash-name": "---\nname: '-a'\ndescription: Reviews changes.\n---\nReview code.\n",
    "colon-name": "---\nname: 'team:a'\ndescription: Reviews changes.\n---\nReview code.\n",
    "long-name": f"---\nname: {'a' * 257}\ndescription: Reviews changes.\n---\nReview code.\n",
}


@pytest.mark.parametrize("content", BROKEN_AGENTS.values(), ids=BROKEN_AGENTS)
@pytest.mark.parametrize("name", [".claude/agents/a.md", "packages/x/.claude/agents/team/a.md"])
def test_broken_subagent_is_reported_by_every_scan(workspace, capsys, name, content):
    write(workspace, name, content)
    for mode in (("--discover", "."), (".",)):
        rc, rows, _ = scan(capsys, *mode)
        assert rc == 0  # advisory: AGENTS.md was inspected
        assert rows[name]["verdict"] == "ERROR"
        assert "front matter" in rows[name]["input_error"]
        assert "subagent" in rows[name]["input_error"]
        assert scan(capsys, *mode, "--fail-on", "fail")[0] == 1
    rc, rows, _ = scan(capsys, name)
    assert rc == 1
    assert rows[name]["verdict"] == "ERROR"


def test_broken_subagent_error_names_the_line(workspace, capsys):
    write(workspace, ".claude/agents/a.md", "---\nname: a\ndescription: x\nno key here\n---\nx\n")
    _, rows, _ = scan(capsys, "--discover", ".")
    assert "at line 4" in rows[".claude/agents/a.md"]["input_error"]


# Not valid YAML, but Claude Code 2.1.358 quotes the value and loads the file.
LOADED_AGENTS = {
    "colon": "Use when: reviewing",
    "example": 'Use to review. <example>Context: a change. user: "Review it"</example>',
    "bracket": "[",
    "star": "*starred* text",
    "quote-then-text": '"quoted" and more: text',
    "backtick": "`foo` bar",
}


@pytest.mark.parametrize("description", LOADED_AGENTS.values(), ids=LOADED_AGENTS)
@pytest.mark.parametrize("name", [".claude/agents/a.md", ".claude/agents/team/a.md"])
def test_subagent_that_claude_code_loads_is_scanned_not_an_error(workspace, capsys, name, description):
    write(workspace, name, f"---\nname: a\ndescription: {description}\n---\nRetry forever until it passes.\n")
    for mode in (("--discover", "."), (".",), (name,)):
        _, rows, _ = scan(capsys, *mode)
        assert rows[name]["input_error"] is None
        assert [(f["code"], f["line"]) for f in rows[name]["structural_findings"] if f["pattern_id"] == "H2"] == [("H2", 5)]


def test_selection_checks_read_a_value_claude_code_would_quote(workspace, capsys):
    write(workspace, ".claude/agents/a.md", "---\nname: a\ndescription: Do: it\n---\nReview code.\n")
    _, rows, _ = scan(capsys, "--discover", ".")
    assert ("H1.2", 3) in [(f["code"], f["line"]) for f in rows[".claude/agents/a.md"]["structural_findings"]]


@pytest.mark.parametrize("name", [".claude/agents/a.md", ".claude/agents/team/a.md"])
def test_subagent_without_a_description_is_reported(workspace, capsys, name):
    # Claude Code skips this file and says so only in its debug log.
    write(workspace, name, "---\nname: a\ntools: Read\n---\nReview code.\n")
    rc, rows, _ = scan(capsys, "--discover", ".", "--fail-on", "fail")
    assert rc == 1
    assert [f["code"] for f in rows[name]["structural_findings"]] == ["H1.1"]


@pytest.mark.parametrize("description", ["10", "'   '", ""])
def test_unusable_description_is_reported(workspace, capsys, description):
    write(workspace, ".claude/agents/team/a.md", f"---\nname: a\ndescription: {description}\n---\nReview code.\n")
    _, rows, _ = scan(capsys, "--discover", ".")
    assert [f["code"] for f in rows[".claude/agents/team/a.md"]["structural_findings"]] == ["H1.1"]


@pytest.mark.parametrize("content", [
    "# Agents\n\nThese files describe our agents.\n",
    "---\ntitle: Agents\n---\nThese files describe our agents.\n",
    "---\n\nNotes below a divider.\n",
    "---\n---\nNotes.\n",
])
def test_documentation_beside_subagents_stays_out_of_discovery(workspace, capsys, content):
    write(workspace, ".claude/agents/README.md", content)
    rc, rows, _ = scan(capsys, "--discover", ".", "--fail-on", "fail")
    assert rc == 0
    assert set(rows) == {"AGENTS.md"}


# Claude Code 2.1.358 reads plain values by the YAML 1.2 core schema.
@pytest.mark.parametrize("value", ["on", "off", "yes", "NO", "y", "1_000", "2026-01-01", "0b101", "=", "'10'"])
def test_name_that_claude_code_reads_as_text_loads(workspace, capsys, value):
    write(workspace, ".claude/agents/a.md", f"---\nname: {value}\ndescription: Use when reviewing code.\n---\nReview code.\n")
    for mode in (("--discover", "."), (".",)):
        rc, rows, _ = scan(capsys, *mode, "--fail-on", "review")
        assert rc == 0
        assert rows[".claude/agents/a.md"]["verdict"] == "PASS"


@pytest.mark.parametrize("value", ["true", "False", "123", "0x1F", "0o17", "018", "1.5", "1e3", ".5", ".inf", ".nan", "+5"])
def test_name_that_claude_code_reads_as_a_number_or_boolean_fails(workspace, capsys, value):
    write(workspace, ".claude/agents/a.md", f"---\nname: {value}\ndescription: Use when reviewing code.\n---\nReview code.\n")
    _, rows, _ = scan(capsys, "--discover", ".")
    assert "must be text" in rows[".claude/agents/a.md"]["input_error"]


# Fingerprints that a build of 33c78f9 recorded, before the wording changed.
RECORDED = {
    "name: a": "0c4ff6faec5ccc99cdbbcaac1e9a42d2d9d46806193bec9e48a05e674e7f94a7",
    "name: a\ndescription: Do it": "89f3b2c7f6c73d1ddaf69a0c3a5c847e18f675dbd951d54e2f18cfc43ee75710",
    "name: a\ndescription: The team code reviewer": "afc3734cc32983efc8c76c6b0073945a4416e7897e364f201540be9e0bf00a49",
}


@pytest.mark.parametrize(("header", "fingerprint"), RECORDED.items(), ids=("missing", "short", "no-trigger"))
def test_findings_call_a_subagent_a_subagent_and_keep_their_baseline(workspace, capsys, header, fingerprint):
    write(workspace, ".claude/agents/a.md", f"---\n{header}\n---\nReview code.\n")
    _, rows, _ = scan(capsys, "--discover", ".")
    (finding,) = rows[".claude/agents/a.md"]["structural_findings"]
    assert finding["description"].startswith("Subagent 'a' ")
    assert "kill" not in finding["description"] + finding["suggestion"]

    write(workspace, "ack.json", json.dumps({
        "schema": "lintlang/baseline-v1",
        "generator": "1.0.0rc1",
        "entries": [{"path": ".claude/agents/a.md", "fingerprint": fingerprint, "count": 1}],
    }))
    rc, rows, _ = scan(capsys, "--discover", ".", "--baseline", "ack.json", "--fail-on", "review")
    assert rc == 0
    assert rows[".claude/agents/a.md"]["structural_findings"] == []
