"""Protect the limits of the DAMAR workspace reader and the example it loads."""

import json
from pathlib import Path

from lintlang.cli import main

SKILL = Path(__file__).resolve().parents[1] / "integrations/damar/skills/lintlang-compact/SKILL.md"


def test_damar_workspace_preserves_instructions():
    text = SKILL.read_text(encoding="utf-8")
    prefix, header, body = text.split("---", 2)
    assert not prefix
    fields = dict(line.split(": ", 1) for line in header.strip().splitlines())
    assert fields["name"] == SKILL.parent.name == "lintlang-compact"
    # JavaScript String.slice counts UTF-16 code units, not Unicode code points.
    assert len(text.encode("utf-16-le")) <= 2 * 16384
    assert len(fields["description"].encode("utf-16-le")) <= 2 * 200
    assert len(body.strip().encode("utf-16-le")) <= 2 * 4000
    assert body.strip().endswith("follow the instructions.")


def test_damar_comparison(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for name, directive in [("AGENTS.md", "Always"), ("CLAUDE.md", "Never")]:
        Path(name).write_text(f"# Instructions\n\n{directive} ask before sending email.\n", encoding="utf-8")

    files = ["--", "AGENTS.md", "CLAUDE.md"]
    assert main(["scan", "--format", "json", *files]) == 0
    assert [row["verdict"] for row in json.loads(capsys.readouterr().out)] == ["PASS", "PASS"]

    assert main(["scan", "--format", "json", "--orchestration", *files]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert sorted(row["verdict"] for row in rows) == ["PASS", "REVIEW"]
    assert [f["code"] for row in rows for f in row["structural_findings"]] == ["O1"]
