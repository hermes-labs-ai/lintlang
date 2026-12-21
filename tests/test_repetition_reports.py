"""Repository report contracts for repeated instruction groups."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft4Validator

from lintlang.cli import main


@pytest.fixture
def documents(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    docs = tmp_path / "docs"
    docs.mkdir()
    monkeypatch.chdir(docs)
    files = [docs / folder / "AGENTS.md" for folder in ("a", "b #1", "c%2")]
    for index, path in enumerate(files):
        path.parent.mkdir()
        path.write_text("\n" * index + "Always run tests.\n", encoding="utf-8")
    return files


def _report(capsys, output, files, *options):
    assert main(["scan", *map(str, files), "--repeated-directives", "--format", output, *options]) == 0
    captured = capsys.readouterr()
    if "--write-baseline" in options:
        assert "Baseline written" in captured.err
    else:
        assert not captured.err
    assert Path.cwd().as_posix() not in captured.out
    return json.loads(captured.out)


def test_sarif_links_every_repeated_directive_to_its_repository_line(documents, capsys):
    report = _report(capsys, "sarif", documents)
    schema = Path(__file__).parent / "schemas" / "sarif-schema-2.1.0.json"
    Draft4Validator(json.loads(schema.read_text(encoding="utf-8"))).validate(report)
    [run] = report["runs"]
    assert run["invocations"][0]["executionSuccessful"]
    [item] = run["results"]
    assert item["ruleId"] == "O2"
    assert item["level"] == "note"
    assert "Always run tests." in item["message"]["text"]
    assert [entry["id"] for entry in item["relatedLocations"]] == [1, 2]
    assert [entry["physicalLocation"] for entry in item["locations"] + item["relatedLocations"]] == [
        {"artifactLocation": {"uri": f"docs/{folder}/AGENTS.md"}, "region": {"startLine": line}}
        for line, folder in enumerate(("a", "b%20%231", "c%252"), start=1)
    ]
    first, second, third = documents
    assert _report(capsys, "sarif", [third, second, first.relative_to(Path.cwd())]) == report


def test_gitlab_tracks_the_group_independently_of_spelling_and_line_numbers(documents, capsys):
    local = [path.relative_to(Path.cwd()) for path in documents]
    [item] = _report(capsys, "gitlab", local)
    assert item["check_name"] == "O2"
    assert item["severity"] == "info"
    assert item["location"] == {"path": "docs/a/AGENTS.md", "lines": {"begin": 1}}
    assert "docs/b #1/AGENTS.md:2" in item["description"]
    assert "docs/c%2/AGENTS.md:3" in item["description"]
    assert _report(capsys, "gitlab", reversed(documents)) == [item]
    assert _report(capsys, "gitlab", local, "--write-baseline", "baseline.json") == [item]

    for path in documents:
        path.write_text("\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    first, second, third = documents
    [moved] = _report(capsys, "gitlab", [third, second, local[0]], "--no-suggestions")
    assert moved["fingerprint"] == item["fingerprint"]
    assert moved["location"]["lines"]["begin"] == 2
    assert "docs/b #1/AGENTS.md:3" in moved["description"]
    assert "docs/c%2/AGENTS.md:4" in moved["description"]
    assert "Suggested action" not in moved["description"]

    other = third.with_name("CLAUDE.md")
    other.write_text(third.read_text(encoding="utf-8"), encoding="utf-8")
    [different] = _report(capsys, "gitlab", [first, second, other], "--no-suggestions")
    assert different["fingerprint"] != moved["fingerprint"]


@pytest.mark.parametrize("output", ["gitlab", "sarif"])
def test_invalid_peer_rejects_the_group_without_disclosing_paths(tmp_path, monkeypatch, capsys, output):
    root = tmp_path / "a-repo"
    root.mkdir()
    (root / ".git").mkdir()
    monkeypatch.chdir(root)
    files = [root / "AGENTS.md", root / "CLAUDE.md", tmp_path / "z-outside.md"]
    for path in files:
        path.write_text("Always run tests.\n", encoding="utf-8")
    assert main(["scan", *map(str, files), "--repeated-directives", "--format", output]) == 1
    captured = capsys.readouterr()
    assert "output error" in captured.err
    assert "z-outside" not in captured.out + captured.err
    report = json.loads(captured.out)
    if output == "sarif":
        [run] = report["runs"]
        assert not run["invocations"][0]["executionSuccessful"]
        assert run["results"] == []
    else:
        assert report == []
