"""The skill name contract applies regardless of how a directory is addressed."""

import io
import json
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.scanner import scan_source

SAMPLE = Path(__file__).resolve().parents[1] / "samples/fixtures/skill-location/ticket-triage/SKILL.md"


@pytest.fixture
def skill(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    target = tmp_path / SAMPLE.parent.name / SAMPLE.name
    target.parent.mkdir()
    target.write_bytes(SAMPLE.read_bytes())
    monkeypatch.chdir(target.parent)
    return target


@pytest.mark.parametrize("args", [["SKILL.md"], ["."], ["--discover", "."], ["-", "--stdin-filename", "SKILL.md"]])
def test_bare_skill_name_gets_the_same_directory_check_as_an_absolute_path(skill, args, monkeypatch, capsys):
    flags = ["--format", "json", "--fail-on", "review"]
    assert main(["scan", str(skill), *flags]) == 1
    [expected] = json.loads(capsys.readouterr().out)
    [finding] = expected["structural_findings"]
    assert finding["code"] == "H1.9" and finding["line"] == 2
    assert "'ticket-triage'" in finding["description"]

    monkeypatch.setattr("sys.stdin", io.StringIO(skill.read_text(encoding="utf-8")))
    assert main(["scan", *args, *flags]) == 1
    [actual] = json.loads(capsys.readouterr().out)
    assert actual["file"] == "SKILL.md"
    assert actual["structural_findings"] == [finding]


@pytest.mark.parametrize("args", [["SKILL.md"], ["."], ["--discover", "."], ["-", "--stdin-filename", "SKILL.md"]])
def test_duplicate_skill_front_matter_is_an_input_error(skill, args, monkeypatch, capsys):
    document = (
        "---\r\nname: ticket-triage\r\ndescription: Review incoming tickets.\r\n"
        "description: Use when the user asks for ticket triage.\r\n---\r\nReturn JSON.\r\n"
    )
    skill.write_bytes(document.encode("utf-8"))
    monkeypatch.setattr("sys.stdin", io.StringIO(document))

    assert main(["scan", *args, "--format", "json"]) == 1
    [report] = json.loads(capsys.readouterr().out)
    assert report["verdict"] == "ERROR"
    assert report["structural_findings"] == []
    assert report["input_error"] == (
        "Failed to parse: Duplicate YAML key in SKILL.md front matter at line 4, column 1"
    )


def test_baseline_created_from_bare_skill_matches_absolute_path(skill, capsys):
    assert main(["scan", "SKILL.md", "--write-baseline", "../baseline.json"]) == 0
    capsys.readouterr()
    assert main(["scan", str(skill), "--baseline", "../baseline.json", "--format", "json", "--fail-on", "review"]) == 0
    [row] = json.loads(capsys.readouterr().out)
    assert row["baseline"]["suppressed"] == 1
    assert row["structural_findings"] == []


def test_virtual_skill_parent_is_lexical_and_content_comes_from_stdin(skill):
    document = SAMPLE.read_text(encoding="utf-8")
    matching = document.replace("ticket-lookup", "ticket-triage")
    assert scan_source(matching, "SKILL.md").structural_findings == []
    assert scan_source(document, "ticket-lookup/SKILL.md").structural_findings == []
    assert scan_source(matching, "other/../SKILL.md").structural_findings == []
    [invalid] = scan_source(document.replace("ticket-lookup", "NOT_VALID"), "SKILL.md").structural_findings
    assert invalid.code == "H1.9" and "not a valid" in invalid.description


def test_virtual_skill_keeps_the_declared_directory_even_when_it_is_a_symlink(skill):
    alias = skill.parent.parent / "ticket-lookup"
    try:
        alias.symlink_to(skill.parent, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Cannot create a directory symlink on this host: {error}")
    result = scan_source(SAMPLE.read_text(encoding="utf-8"), alias / "SKILL.md")
    assert result.file == str(alias / "SKILL.md")
    assert result.input_error is None and not result.structural_findings


@pytest.mark.parametrize("directory", ["Ticket_Lookup", "bad--name", "a" * 65, "bad\n"])
def test_invalid_directory_only_suggests_renaming_it(directory):
    document = SAMPLE.read_text(encoding="utf-8")
    [finding] = scan_source(document, f"{directory}/SKILL.md").structural_findings
    assert finding.code == "H1.9"
    assert finding.suggestion == "Rename the directory to 'ticket-lookup'."
    assert scan_source(document, "ticket-lookup/SKILL.md").structural_findings == []


@pytest.mark.parametrize("directory", ["on", "no", "true", "null", "001", "2026-12-17", "pdf-tools"])
def test_suggested_skill_name_round_trips_as_yaml_text(directory):
    document = SAMPLE.read_text(encoding="utf-8")
    path = f"{directory}/SKILL.md"
    [finding] = scan_source(document, path).structural_findings
    assert finding.code == "H1.9"
    replacement = finding.suggestion.split("'")[1]
    fixed = document.replace("name: ticket-lookup", replacement)
    assert scan_source(fixed, path).structural_findings == []


def test_quoted_newline_is_not_part_of_a_valid_skill_name():
    document = SAMPLE.read_text(encoding="utf-8").replace("ticket-lookup", '"ticket-lookup\\n"')
    [finding] = scan_source(document, "ticket-triage/SKILL.md").structural_findings
    assert finding.code == "H1.9" and "not a valid" in finding.description
