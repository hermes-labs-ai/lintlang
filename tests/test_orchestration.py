"""Tests for opt-in cross-file instruction checks."""

import json

import pytest

from lintlang.cli import main
from lintlang.orchestration import detect_cross_file_conflicts
from lintlang.scanner import scan_file


def _scan_documents(*paths):
    return {str(path): scan_file(path) for path in paths}


def test_finds_opposite_explicit_directives_across_files(tmp_path):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "sub" / "CLAUDE.md"
    second.parent.mkdir()
    first.write_text("# Instructions\n\nAlways ask before sending email.\n", encoding="utf-8")
    second.write_text("# Instructions\n\nNever ask before sending email.\n", encoding="utf-8")

    findings, errors = detect_cross_file_conflicts(_scan_documents(first, second))

    assert errors == []
    [(source, finding)] = findings
    assert source == str(first)
    assert finding.code == "O1"
    assert finding.location.endswith("AGENTS.md:3 vs " + str(second).replace("\\", "/") + ":3")
    assert finding.source_region.start_line == 3
    assert "Always ask before sending email" in finding.evidence
    assert "Never ask before sending email" in finding.evidence


def test_requires_the_same_action_and_different_polarity(tmp_path):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text("# Instructions\n\nAlways ask before sending email.\n", encoding="utf-8")
    second.write_text("# Instructions\n\nNever send email without asking.\n", encoding="utf-8")

    findings, errors = detect_cross_file_conflicts(_scan_documents(first, second))

    assert findings == []
    assert errors == []


def test_ignores_examples_quotes_comments_and_code(tmp_path):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text(
        "# Instructions\n\n"
        "Examples:\n"
        "Always ask before sending email.\n\n"
        "> Always ask before sending email.\n"
        "`Always ask before sending email.`\n"
        "<!--\nAlways ask before sending email.\n-->\n"
        "```text\nAlways ask before sending email.\n```\n",
        encoding="utf-8",
    )
    second.write_text("# Instructions\n\nNever ask before sending email.\n", encoding="utf-8")

    findings, errors = detect_cross_file_conflicts(_scan_documents(first, second))

    assert findings == []
    assert errors == []


def test_does_not_compare_directives_from_the_same_file(tmp_path):
    path = tmp_path / "AGENTS.md"
    path.write_text(
        "# Instructions\n\nAlways ask before sending email.\nNever ask before sending email.\n",
        encoding="utf-8",
    )

    findings, errors = detect_cross_file_conflicts(_scan_documents(path))

    assert findings == []
    assert errors == []


@pytest.mark.parametrize("emphasized", [
    "**Never ask before sending email.**",
    "**Never ask before sending email**.",
    "*Never ask before sending email.*",
    "__Never ask before sending email.__",
    "_Never ask before sending email._",
    "- **Never ask before sending email.**",
])
def test_emphasis_around_a_whole_rule_does_not_hide_a_conflict(tmp_path, emphasized):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text("# Instructions\n\nAlways ask before sending email.\n", encoding="utf-8")
    second.write_text(f"# Instructions\n\n{emphasized}\n", encoding="utf-8")

    findings, errors = detect_cross_file_conflicts(_scan_documents(first, second))

    assert errors == []
    [(source, finding)] = findings
    assert source == str(first)
    assert finding.code == "O1"
    assert finding.source_region.start_line == 3
    # The report quotes each file as written rather than the stripped action.
    assert emphasized.lstrip("- ") in finding.evidence


def test_emphasis_inside_an_action_still_distinguishes_rules(tmp_path):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text("# Instructions\n\nAlways ask before sending email.\n", encoding="utf-8")
    second.write_text("# Instructions\n\nNever ask before **sending email**.\n", encoding="utf-8")

    findings, errors = detect_cross_file_conflicts(_scan_documents(first, second))

    assert findings == []
    assert errors == []


def test_partial_emphasis_on_the_lead_is_not_a_directive(tmp_path):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text("# Instructions\n\nAlways ask before sending email.\n", encoding="utf-8")
    second.write_text(
        "# Instructions\n\n**Note:** never ask before sending email.\n", encoding="utf-8",
    )

    findings, errors = detect_cross_file_conflicts(_scan_documents(first, second))

    assert findings == []
    assert errors == []


def test_reports_a_read_failure_instead_of_silently_skipping_a_file(tmp_path):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text("# Instructions\n\nAlways ask before sending email.\n", encoding="utf-8")
    second.write_text("# Instructions\n\nNever ask before sending email.\n", encoding="utf-8")
    results = _scan_documents(first, second)
    second.unlink()

    findings, errors = detect_cross_file_conflicts(results)

    assert findings == []
    assert errors[0][0] == str(second)
    assert "Could not read for cross-file analysis" in errors[0][1]


def test_cli_orchestration_is_opt_in_and_emits_json_finding(tmp_path, capsys):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text("# Instructions\n\nAlways ask before sending email.\n", encoding="utf-8")
    second.write_text("# Instructions\n\nNever ask before sending email.\n", encoding="utf-8")

    assert main(["scan", str(first), str(second), "--format", "json"]) == 0
    unenabled = json.loads(capsys.readouterr().out)
    assert not any(
        finding["pattern_id"] == "O1"
        for result in unenabled
        for finding in result["structural_findings"]
    )

    assert main(["scan", str(first), str(second), "--orchestration", "--format", "json"]) == 0
    enabled = json.loads(capsys.readouterr().out)
    findings = [
        finding
        for result in enabled
        for finding in result["structural_findings"]
        if finding["pattern_id"] == "O1"
    ]
    assert len(findings) == 1
    assert findings[0]["severity"] == "medium"

    assert main(
        ["scan", str(first), str(second), "--orchestration", "--min-severity", "high", "--format", "json"]
    ) == 0
    filtered = json.loads(capsys.readouterr().out)
    assert not any(
        finding["pattern_id"] == "O1"
        for result in filtered
        for finding in result["structural_findings"]
    )


def test_cross_file_conflict_reaches_the_fail_on_review_gate(tmp_path, capsys):
    """O1 is a medium finding, so --fail-on review blocks on it and --fail-on fail does not."""
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text("# Instructions\n\nAlways verify the output.\n", encoding="utf-8")
    second.write_text("# Instructions\n\nNever verify the output.\n", encoding="utf-8")
    args = ["scan", str(first), str(second), "--orchestration", "--format", "json"]

    assert main(args + ["--fail-on", "review"]) == 1
    review = json.loads(capsys.readouterr().out)
    [finding] = [
        finding
        for result in review
        for finding in result["structural_findings"]
        if finding["pattern_id"] == "O1"
    ]
    assert finding["code"] == "O1"
    assert finding["severity"] == "medium"

    assert main(args + ["--fail-on", "fail"]) == 0
    failed_on_fail = json.loads(capsys.readouterr().out)
    assert any(
        finding["pattern_id"] == "O1"
        for result in failed_on_fail
        for finding in result["structural_findings"]
    )

    # Opt-in: without --orchestration the same files stay a passing review.
    assert main(["scan", str(first), str(second), "--format", "json", "--fail-on", "review"]) == 0
    unenabled = json.loads(capsys.readouterr().out)
    assert not any(
        finding["pattern_id"] == "O1"
        for result in unenabled
        for finding in result["structural_findings"]
    )

    # Control: matching directives produce no O1, so the gate stays green.
    second.write_text("# Instructions\n\nAlways verify the output.\n", encoding="utf-8")
    assert main(args + ["--fail-on", "review"]) == 0
    matching = json.loads(capsys.readouterr().out)
    assert not any(
        finding["pattern_id"] == "O1"
        for result in matching
        for finding in result["structural_findings"]
    )


def test_cli_rejects_orchestration_with_stdin(tmp_path, monkeypatch, capsys):
    from io import StringIO

    monkeypatch.setattr("sys.stdin", StringIO("# Instructions\n\nAlways ask.\n"))

    assert main(
        ["scan", "-", str(tmp_path / "other.md"), "--stdin-filename", "AGENTS.md", "--orchestration"]
    ) == 2
    assert "--orchestration requires on-disk input files" in capsys.readouterr().err


def test_patterns_command_lists_the_opt_in_check(capsys):
    assert main(["patterns"]) == 0
    output = capsys.readouterr().out
    assert "O1: Explicit opposite directives for the same action" in output
    assert "--orchestration" in output


@pytest.mark.parametrize(("text", "expected"), [
    ("## Examples\n### Nested example\nAlways verify the output.\n", 0),
    ("    Always verify the output.\n", 0),
    ("<!--\n```text\n-->\nAlways verify the output.\n", 1),
    ("## Examples\n### Nested\n## Requirements\nAlways verify the output.\n", 1),
])
def test_only_live_directives_conflict_with_shall_not(tmp_path, text, expected):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text("# Instructions\n\n" + text, encoding="utf-8")
    second.write_text("# Instructions\n\nYou shall not verify the output.\n", encoding="utf-8")

    findings, errors = detect_cross_file_conflicts(_scan_documents(first, second))

    assert errors == []
    assert len(findings) == expected


def test_ignores_front_matter_and_preserves_body_line_numbers(tmp_path):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text(
        "---\nexample: |\n  Always verify the output.\n---\n\nAlways review results.\n",
        encoding="utf-8",
    )
    second.write_text("Never verify the output.\nNever review results.\n", encoding="utf-8")

    findings, errors = detect_cross_file_conflicts(_scan_documents(first, second))

    assert errors == []
    [(_, finding)] = findings
    assert finding.source_region.start_line == 6
    assert "review results" in finding.evidence


def test_requires_same_case_in_the_action_text(tmp_path):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text("Always use environment variable API_KEY.\n", encoding="utf-8")
    second.write_text("Never use environment variable api_key.\n", encoding="utf-8")

    assert detect_cross_file_conflicts(_scan_documents(first, second)) == ([], [])


def test_baseline_matches_across_absolute_and_relative_invocations(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "CLAUDE.md"
    first.write_text("Always verify the output.\n", encoding="utf-8")
    second.write_text("Never verify the output.\n", encoding="utf-8")
    options = ["scan", "--orchestration", "--format", "json"]
    assert main([*options, "--write-baseline", "baseline.json", str(first), str(second)]) == 0
    entries = json.loads((tmp_path / "baseline.json").read_text(encoding="utf-8"))["entries"]
    assert len(entries) == 1
    capsys.readouterr()

    assert main([*options, "--baseline", "baseline.json", first.name, second.name]) == 0
    assert not any(
        finding["code"] == "O1"
        for result in json.loads(capsys.readouterr().out)
        for finding in result["structural_findings"]
    )
