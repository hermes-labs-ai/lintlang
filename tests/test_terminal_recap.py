"""First-screen triage and detailed terminal reports."""

from pathlib import Path

from lintlang.cli import main
from lintlang.models import Finding, Severity, SourceRegion
from lintlang.report import format_compact_terminal, format_summary_table
from lintlang.scanner import input_error_result, scan_source

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def test_default_ranks_findings_before_clean_files_and_keeps_details_available(tmp_path, capsys):
    for number in range(80):
        (tmp_path / f"{number:03}.md").write_text("You are a reviewer. Check the invoice.\n")
    (tmp_path / "medium.md").write_text("Respond in JSON and Markdown.\n")
    critical = tmp_path / "retry.md"
    critical.write_text("Retry until success.\n")
    args = ["scan", str(tmp_path), "--fail-on", "fail"]
    assert main(args) == 1
    output = capsys.readouterr().out
    assert "82 of 82 inputs inspected" in output and "80 PASS" in output
    assert "[CRITICAL]" in "\n".join(output.splitlines()[:10])
    assert output.index("[CRITICAL]") < output.index("[MEDIUM]")
    assert f"{critical}:1" in output
    assert "Confidence:" not in output and "000.md" not in output
    assert len(output.splitlines()) <= 40

    assert main([*args, "--show-all"]) == 1
    detailed = capsys.readouterr().out
    assert "Confidence:" in detailed and "000.md" in detailed and "Evidence:" in detailed


def test_short_output_counts_low_findings_and_respects_suggestion_filter(capsys):
    args = ["scan", str(SAMPLES / "bad_tool_descriptions.yaml"), "--no-suggestions"]
    assert main(args) == 0
    output = capsys.readouterr().out
    assert "3 LOW" in output and "[LOW]" not in output
    assert "→" not in output and "--show-all" in output
    assert main([*args, "--show-all"]) == 0
    detailed = capsys.readouterr().out
    assert detailed.count("[LOW]") == 3 and "→" not in detailed


def test_recap_uses_filtered_findings_and_real_skill_line(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    skill = tmp_path / "SKILL.md"
    skill.write_text('---\nname: sample\ndescription: ""\n---\nReview the invoice.\n')
    (tmp_path / "other.md").write_text("Review the invoice.\n")
    args = ["scan", "SKILL.md", "other.md", "--fail-on", "review", "--show-all"]
    assert main(args) == 1
    result = capsys.readouterr()
    assert "[HIGH] H1.1 (1)  SKILL.md:3" in result.out.split("┘")[-1]
    assert "--min-severity" not in result.err
    assert main([*args, "--min-severity", "critical"]) == 0
    assert capsys.readouterr().out.split("┘")[-1].strip() == ""


def test_recap_bounds_groups_and_prefers_a_located_example():
    def finding(code, severity, line=None):
        region = SourceRegion(line, line) if line else None
        return Finding(code, "Test", severity, "loc", "desc", "fix", source_region=region)

    one = scan_source("Review the invoice.", "one.md")
    two = scan_source("Review the invoice.", "two.md")
    one.structural_findings = [
        finding("H5", Severity.LOW),
        finding("H2", Severity.MEDIUM),
        finding("H2", Severity.HIGH),
        finding("H3", Severity.CRITICAL, 4),
    ]
    two.structural_findings = [finding("H2", Severity.HIGH, 2)]
    results = {"one.md": one, "two.md": two, "bad.md": input_error_result("bad.md", "unreadable")}
    recap = format_summary_table(results, 0).split("┘")[-1]
    assert recap.index("bad.md") < recap.index("[CRITICAL] H3 (1)  one.md:4")
    assert recap.index("[HIGH] H2 (2)  two.md:2") < recap.index("[MEDIUM] H2 (1)  one.md")
    assert "one.md:" not in recap.split("[MEDIUM]")[-1]
    assert "H5" not in recap and "1 more group" in recap


def test_low_findings_remain_advisory_and_paths_stay_on_one_line():
    path = "notes\npart.md"
    result = scan_source("Review the invoice.", path)
    result.structural_findings = [Finding("H5", "Test", Severity.LOW, "loc", "desc", "fix")]
    summary = format_summary_table({path: result, "clean.md": scan_source("Review this.", "clean.md")}, 0)
    assert "2 PASS" in summary
    assert summary.split("┘")[-1].strip().splitlines()[-1].strip() == r"[LOW] H5 (1)  'notes\npart.md'"


def test_compact_groups_coverage_notices_without_hiding_a_failed_input():
    results = {}
    for i in range(80):
        path = f"partial-{i}.md"
        partial = scan_source("Review the invoice.", path)
        partial.notes = ["No description", "No parameters"]
        results[path] = partial
        path = f"skip-{i}.md"
        skipped = scan_source("Review the invoice.", path)
        skipped.skipped = "No readable content"
        results[path] = skipped
        path = f"missing-{i}.md"
        results[path] = input_error_result(path, "Cannot read this file")
    text = format_compact_terminal(results, elapsed=1, show_suggestions=True, baseline_count=None)
    assert "80 ERROR, 80 SKIPPED, 80 PASS" in text
    assert "Input error: missing-0.md" in text and "Input error: 78 more" in text
    assert "SKIPPED: 78 more" in text and "Not inspected: 158 more" in text
    assert len(text.splitlines()) <= 14
    assert "--show-all" in text
