"""Explicit required text is checked once across the selected instruction documents."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "fixtures" / "required-directives"
FLAG = "--require-directive"
RULE = "Always escalate billing disputes to support."
OTHER = "Never promise a refund."


def _scan(capsys, *args, expected=0):
    assert main(["scan", "--format", "json", *args]) == expected
    return json.loads(capsys.readouterr().out)


def _gaps(rows):
    return [(row["file"], f) for row in rows for f in row["structural_findings"] if f["code"] == "O4"]


def test_sample_checks_the_selected_set_without_changing_herm(capsys):
    soul = str(SAMPLE / "SOUL.md")
    default = _scan(capsys, soul)
    assert not _gaps(_scan(capsys, soul, FLAG, "Use plain language when replying to customers."))
    assert default[0]["verdict"] == "PASS"
    rows = _scan(capsys, soul, FLAG, RULE)
    assert rows[0]["herm"] == default[0]["herm"]
    assert rows[0]["verdict"] == "REVIEW"
    [(source, finding)] = _gaps(rows)
    assert Path(source).name == "SOUL.md"
    assert finding["severity"] == "medium"
    assert finding.get("line") is None
    assert RULE in finding["evidence"]
    assert _scan(capsys, soul, FLAG, RULE, "--fail-on", "review", expected=1) == rows
    assert not _gaps(_scan(capsys, soul, FLAG, RULE, "--min-severity", "high"))
    assert [row["verdict"] for row in _scan(capsys, str(SAMPLE), FLAG, RULE)] == ["PASS", "PASS"]


@pytest.mark.parametrize("body", [
    RULE,
    f"- {RULE}",
    "1. Always   escalate billing\n   disputes to\tsupport.",
])
def test_discovery_matches_standalone_text_and_normalizes_whitespace(tmp_path, capsys, body):
    (tmp_path / "AGENTS.md").write_text(body + "\n", encoding="utf-8")
    rows = _scan(capsys, "--discover", str(tmp_path), FLAG, "  Always  escalate billing disputes to support. ")
    assert not _gaps(rows)


@pytest.mark.parametrize("body", [
    f"## Examples\n{RULE}",
    f"```text\n{RULE}\n```",
    f"> {RULE}",
    f"<!--\n{RULE}\n-->",
    f"If approved, {RULE}",
    RULE.replace("billing", "Billing"),
    RULE[:-1],
    RULE[:-1] + "\nwhen approved.",
    "Always escalate billing\n\ndisputes to support.",
])
def test_near_matches_and_non_instruction_text_do_not_satisfy_coverage(tmp_path, capsys, body):
    path = tmp_path / "AGENTS.md"
    path.write_text(f"# Instructions\n\nUse plain language.\n\n{body}\n", encoding="utf-8")
    assert len(_gaps(_scan(capsys, str(path), FLAG, RULE))) == 1


@pytest.mark.parametrize("marker", ["```", "~~~~"])
@pytest.mark.parametrize("info", ["text <!-- sample -->", "text <!--", "text -->"])
def test_fence_metadata_is_literal_and_does_not_hide_following_rules(tmp_path, capsys, marker, info):
    path = tmp_path / "AGENTS.md"
    path.write_text(f"- {marker}{info}\n  {RULE}\n  {marker}\n  {OTHER}\n", encoding="utf-8")
    rows = _scan(capsys, str(path), FLAG, RULE, FLAG, OTHER, "--fail-on", "review", expected=1)
    assert [gap["evidence"] for _, gap in _gaps(rows)] == [RULE]


@pytest.mark.parametrize("filename", ["rules.txt", "rules.prompt", ".windsurfrules"])
@pytest.mark.parametrize("opener", ["```text <!--", "~~~text <!-- sample -->"])
def test_literal_fence_metadata_in_plain_prompts(tmp_path, capsys, filename, opener):
    path = tmp_path / filename
    path.write_text(f"{opener}\n{RULE}\n{opener[:3]}\n{OTHER}\n", encoding="utf-8")
    rows = _scan(capsys, str(path), FLAG, RULE, FLAG, OTHER, "--fail-on", "review", expected=1)
    assert [gap["evidence"] for _, gap in _gaps(rows)] == [RULE]


def test_comment_marker_in_fence_metadata_does_not_disable_example_tags(tmp_path, capsys):
    path = tmp_path / "AGENTS.md"
    path.write_text(f"```text <!--\ncode\n```\n<example>\n{RULE}\n</example>\n{OTHER}\n", encoding="utf-8")
    rows = _scan(capsys, str(path), FLAG, RULE, FLAG, OTHER)
    assert [gap["evidence"] for _, gap in _gaps(rows)] == [RULE]


def test_missing_text_is_deduplicated_and_anchored_in_path_order(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("AGENTS.md").write_text("Always verify the output.\n", encoding="utf-8")
    Path("CLAUDE.md").write_text("Never verify the output.\n", encoding="utf-8")
    Path("A.yaml").write_text(f"system_prompt: {RULE}\n", encoding="utf-8")
    files = ("CLAUDE.md", "A.yaml", "AGENTS.md")
    args = (FLAG, RULE, FLAG, OTHER, FLAG, RULE.replace(" ", "  "), FLAG, "Always verify the output.")
    rows = _scan(capsys, *files, *args)
    gaps = _gaps(rows)
    assert [source for source, _ in gaps] == ["AGENTS.md", "AGENTS.md"]
    assert all(any(text in f["evidence"] for _, f in gaps) for text in (RULE, OTHER))
    assert all(f["code"] != "O1" for row in rows for f in row["structural_findings"])
    combined = _scan(capsys, *reversed(files), *args, "--orchestration", "--priority-claims", "--repeated-directives")
    assert _gaps(combined) == gaps
    assert any(f["code"] == "O1" for row in combined for f in row["structural_findings"])


def test_baseline_suppresses_only_the_acknowledged_requirement(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    Path("AGENTS.md").write_text("Use plain language.\n", encoding="utf-8")
    args = ("AGENTS.md", FLAG, RULE)
    assert len(_gaps(_scan(capsys, *args, "--write-baseline", "baseline.json"))) == 1
    rows = _scan(capsys, *args, FLAG, OTHER, "--baseline", "baseline.json")
    assert rows[0]["baseline"]["suppressed"] == 1
    [(_, finding)] = _gaps(rows)
    assert OTHER in finding["evidence"]


def test_unreadable_peer_prevents_a_claim_of_absence(tmp_path, capsys):
    path = tmp_path / "AGENTS.md"
    path.write_text("Use plain language.\n", encoding="utf-8")
    rows = _scan(capsys, str(path), str(tmp_path / "missing.md"), FLAG, RULE, expected=1)
    assert any(row["verdict"] == "ERROR" for row in rows)
    assert not _gaps(rows)


def test_missing_eligible_documents_is_an_input_error_even_with_allow_empty(tmp_path, capsys):
    config = tmp_path / "config.yaml"
    config.write_text(f"system_prompt: {RULE}\n", encoding="utf-8")
    for inputs in [(str(config),), ("--discover", str(tmp_path))]:
        rows = _scan(capsys, *inputs, FLAG, RULE, "--allow-empty", expected=1)
        assert any(row["verdict"] == "ERROR" for row in rows)
        assert not _gaps(rows)


@pytest.mark.parametrize("invalid", ["", " \t ", f"{RULE}\n{OTHER}", f"{RULE}\r{OTHER}"])
def test_requires_one_nonempty_line_per_option(capsys, invalid):
    with pytest.raises(SystemExit) as exc:
        main(["scan", str(SAMPLE), FLAG, invalid])
    assert exc.value.code == 2
    assert FLAG in capsys.readouterr().err


def test_stdin_and_fix_are_rejected_before_any_rewrite(tmp_path, capsys):
    assert main(["scan", "-", "--stdin-filename", "AGENTS.md", FLAG, RULE]) == 2
    assert FLAG in capsys.readouterr().err
    target = tmp_path / "AGENTS.md"
    original = b"# Instructions\nDon't be verbose.\n"
    target.write_bytes(original)
    assert main(["scan", str(target), "--fix", FLAG, RULE]) == 2
    assert "--fix" in capsys.readouterr().err
    assert target.read_bytes() == original


def test_ci_reports_do_not_invent_a_line_for_missing_text(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    Path("AGENTS.md").write_text("Use plain language.\n", encoding="utf-8")
    args = ["scan", "AGENTS.md", FLAG, RULE, "--format"]
    assert main([*args, "sarif"]) == 0
    [item] = json.loads(capsys.readouterr().out)["runs"][0]["results"]
    assert (item["ruleId"], item["level"]) == ("O4", "warning")
    assert item["locations"] == [{"physicalLocation": {"artifactLocation": {"uri": "AGENTS.md"}}}]
    assert main([*args, "gitlab"]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out) == []
    assert "omitted" in captured.err


def test_partial_discovery_cannot_certify_required_text(tmp_path, capsys):
    (tmp_path / "AGENTS.md").write_text("Use plain language.\n", encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_bytes(b"\xff")
    args = ("--discover", str(tmp_path))
    assert len(_scan(capsys, *args)) == 2
    rows = _scan(capsys, *args, FLAG, RULE, expected=1)
    assert sorted(row["verdict"] for row in rows) == ["ERROR", "PASS"]
    assert not _gaps(rows)


@pytest.mark.parametrize("marker", ["- ", "* ", "+ ", "2. ", "3) "])
def test_pasted_list_marker_matches_and_deduplicates(capsys, marker):
    rows = _scan(capsys, str(SAMPLE), FLAG, marker + RULE, FLAG, marker + OTHER, FLAG, OTHER)
    [(_, finding)] = _gaps(rows)
    assert finding["evidence"] == OTHER


def test_overlapping_inputs_count_missing_text_once(capsys):
    soul = str(SAMPLE / "SOUL.md")
    rows = _scan(capsys, soul, str(SAMPLE), soul, FLAG, RULE, FLAG, OTHER)
    [(source, finding)] = _gaps(rows)
    assert source == soul
    assert finding["evidence"] == OTHER
    assert ".windsurfrules" in finding["description"]
