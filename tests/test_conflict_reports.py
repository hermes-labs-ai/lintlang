"""Both sides of each O1 conflict must have valid CI artifact locations."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft4Validator

from lintlang.cli import main


@pytest.fixture
def docs(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    folder = root / "rules"
    folder.mkdir(parents=True)
    (root / ".git").mkdir()
    monkeypatch.chdir(folder)
    first = folder / "AGENTS.md"
    second = folder / "B vs C #2.md"
    third = folder / "D%3.md"
    first.write_text("Always run tests.\n", encoding="utf-8")
    second.write_text("\n\nNever run tests.\n", encoding="utf-8")
    third.write_text("\nNever run tests.\n", encoding="utf-8")
    return first, second, third


def _scan(capsys, output, paths, *options, expected=0):
    args = ["scan", *map(str, paths), "--orchestration", "--format", output, *options]
    assert main(args) == expected
    captured = capsys.readouterr()
    assert Path.cwd().as_posix() not in captured.out
    if expected:
        assert "output error" in captured.err
        assert "z-outside" not in captured.out + captured.err
        assert "must not" not in captured.out
    result = json.loads(captured.out)
    if output == "gitlab":
        return result
    [run] = result["runs"]
    assert run["invocations"][0]["executionSuccessful"] is (expected == 0)
    return run["results"]


def test_native_json_hosts_mixed_paths_on_the_first_resolved_file(docs, capsys):
    first, second, _ = docs
    assert main(["scan", str(second), first.name, "--orchestration", "--format", "json"]) == 0
    rows = {row["file"]: row for row in json.loads(capsys.readouterr().out)}
    [finding] = rows[first.name]["structural_findings"]
    assert finding["code"] == "O1"
    assert finding["location"] == f"{first.name}:1 vs {second.as_posix()}:3"
    assert "related_locations" not in finding
    assert rows[str(second)]["structural_findings"] == []


def test_sarif_distinguishes_identical_opposing_lines(docs, capsys):
    assert main(["scan", *map(str, docs), "--orchestration", "--format", "sarif"]) == 0
    document = json.loads(capsys.readouterr().out)
    schema = Path(__file__).parent / "schemas" / "sarif-schema-2.1.0.json"
    Draft4Validator(json.loads(schema.read_text(encoding="utf-8"))).validate(document)
    items = document["runs"][0]["results"]
    assert len(items) == 2
    for item, (name, line) in zip(items, [("B%20vs%20C%20%232.md", 3), ("D%253.md", 2)], strict=True):
        assert item["ruleId"] == "O1"
        assert item["locations"] == [{"physicalLocation": {
            "artifactLocation": {"uri": "rules/AGENTS.md"}, "region": {"startLine": 1},
        }}]
        assert item["relatedLocations"] == [{"id": 1, "physicalLocation": {
            "artifactLocation": {"uri": f"rules/{name}"}, "region": {"startLine": line},
        }}]


def test_gitlab_keeps_the_preexisting_file_pair_fingerprint(tmp_path, monkeypatch, capsys):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    files = ["AGENTS.md", "team vs cloud #2.md"]
    Path(files[0]).write_text("Always run tests.\n", encoding="utf-8")
    Path(files[1]).write_text("\n\nNever run tests.\n", encoding="utf-8")
    [entry] = _scan(capsys, "gitlab", files)
    # Captured for this input on f536259 before adding the displayed peer.
    assert entry["fingerprint"] == "0e093f179b97fb78edead75ae3c33460a93ba31f87db202b02c70b78e53a2962"
    assert "Opposing directive at team vs cloud #2.md:3." in entry["description"]


@pytest.mark.parametrize("output", ["sarif", "gitlab"])
def test_mixed_paths_and_baseline_do_not_move_the_primary(docs, capsys, output):
    first, second, third = docs
    expected = _scan(capsys, output, docs)
    assert len(expected) == 2
    mixed = [third, second.name, first.name]
    assert _scan(capsys, output, mixed) == expected
    assert _scan(capsys, output, mixed, "--write-baseline", "baseline.json") == expected
    assert _scan(capsys, output, docs, "--baseline", "baseline.json") == []


@pytest.mark.parametrize("output", ["sarif", "gitlab"])
def test_symlink_does_not_change_the_primary_or_peer(docs, capsys, output):
    first, second, third = docs
    alias = Path("0-alias.md")
    try:
        alias.symlink_to(third)
    except OSError as error:
        pytest.skip(f"Cannot create symlink: {error}")
    assert _scan(capsys, output, [alias, first.name, second.name]) == _scan(capsys, output, docs)


@pytest.mark.parametrize("output", ["sarif", "gitlab"])
def test_rejected_peer_cannot_contribute_text_to_a_report(docs, tmp_path, capsys, output):
    first, second, _ = docs
    outside = tmp_path / "z-outside.md"
    outside.write_text("You must not run tests.\n", encoding="utf-8")
    assert _scan(capsys, output, [first, outside], expected=1) == []
    valid = _scan(capsys, output, [first, second])
    assert len(valid) == 1
    assert _scan(capsys, output, [first, outside, second], expected=1) == valid
