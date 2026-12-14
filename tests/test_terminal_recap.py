"""Last-screen navigation for multi-file terminal scans."""

from lintlang.cli import main
from lintlang.models import Finding, Severity, SourceRegion
from lintlang.report import format_summary_table
from lintlang.scanner import input_error_result, scan_source


def test_recap_uses_filtered_findings_and_real_skill_line(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    skill = tmp_path / "SKILL.md"
    skill.write_text('---\nname: sample\ndescription: ""\n---\nReview the invoice.\n')
    (tmp_path / "other.md").write_text("Review the invoice.\n")
    args = ["scan", "SKILL.md", "other.md", "--fail-on", "review"]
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
