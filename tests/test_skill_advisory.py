"""Contract tests for the reusable skill advisory workflow."""

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import pytest
import yaml

from lintlang.cli import main

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github/workflows"
WORKFLOW = yaml.safe_load((WORKFLOWS / "skill-advisory.yml").read_text(encoding="utf-8"))
SMOKE = yaml.safe_load((WORKFLOWS / "test-skill-advisory.yml").read_text(encoding="utf-8"))
CHECKOUT, CHECK, SCAN, REPORT = WORKFLOW["jobs"]["skill-advisory"]["steps"]
RULES = "https://lintlang.ai/rules"


def _run(step, cwd, **env):
    assert step["shell"] == "python3 -I -X utf8 {0}"
    script = cwd.parent / "step.py"
    script.write_text(step["run"], encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-I", "-X", "utf8", str(script)],
        cwd=cwd, env=dict(os.environ, **env), capture_output=True, encoding="utf-8", timeout=10,
    )


def _report(cwd, sarif):
    report, summary = cwd.parent / "report.sarif", cwd.parent / "summary.md"
    report.write_text(sarif if isinstance(sarif, str) else json.dumps(sarif), encoding="utf-8")
    outputs = cwd.parent / "outputs"
    result = _run(REPORT, cwd, SCAN_REPORT=str(report), GITHUB_STEP_SUMMARY=str(summary), GITHUB_OUTPUT=str(outputs))
    if result.returncode:
        assert not outputs.exists()
    else:
        total = len(json.loads(report.read_text(encoding="utf-8"))["runs"][0]["results"])
        assert outputs.read_text(encoding="utf-8") == f"findings={total}\n"
    return result, summary.read_text(encoding="utf-8") if summary.is_file() else ""


def _finding(uri="SKILL.md", code="H1.1", **region):
    place = {"artifactLocation": {"uri": uri}}
    if region:
        place["region"] = region
    return {"ruleId": code, "message": {"text": "::error::raw text"}, "locations": [{"physicalLocation": place}]}


def _sarif(*findings, successful=True, **invocation):
    return {"runs": [{"invocations": [{"executionSuccessful": successful, **invocation}], "results": list(findings)}]}


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    (root / "SKILL.md").write_text("skill\n", encoding="utf-8")
    return root


def test_workflow_is_read_only_and_advisory():
    path = WORKFLOW[True]["workflow_call"]["inputs"]["path"]
    assert path["required"] is True and path["type"] == "string"
    assert WORKFLOW["permissions"] == SMOKE["permissions"] == {"contents": "read"}
    assert REPORT["id"] == "report"
    assert WORKFLOW["jobs"]["skill-advisory"]["outputs"] == {"findings": "${{ steps.report.outputs.findings }}"}
    output = WORKFLOW[True]["workflow_call"]["outputs"]["findings"]
    assert output["value"] == "${{ jobs.skill-advisory.outputs.findings }}"
    assert CHECKOUT["with"] == {"persist-credentials": False}
    # No fail-on input, so verdicts cannot fail the job.
    assert SCAN["with"] == {"path": "${{ inputs.path }}", "sarif-file": REPORT["env"]["SCAN_REPORT"]}
    assert REPORT["env"]["SCAN_REPORT"].startswith("${{ runner.temp }}/")
    for step in (CHECKOUT, CHECK, SCAN, REPORT):
        assert "if" not in step and "continue-on-error" not in step
        assert "${{" not in step.get("run", "")


@pytest.mark.parametrize(("job", "notice"), [
    ("broken", f"line=3,title=LintLang H1.1::Missing description — {RULES}/h1.1"),
    ("fixed", None),
    ("retry-unbounded", f"line=12,title=LintLang H2::Missing Constraint Scaffolding — {RULES}/h2"),
    ("retry-bounded", None),
])
def test_smoke_fixtures_report_real_scan_results(job, notice, tmp_path, monkeypatch, capsys):
    call = SMOKE["jobs"][job]
    assert call["uses"] == "./.github/workflows/skill-advisory.yml"
    path = call["with"]["path"]
    fixture = ROOT / path
    skill = path if fixture.is_file() else f"{path}/SKILL.md"
    checkout = tmp_path / "checkout"
    (checkout / skill).parent.mkdir(parents=True)
    (checkout / skill).write_bytes((ROOT / skill).read_bytes())
    monkeypatch.chdir(checkout)

    assert _run(CHECK, checkout, SKILL_PATH=path).returncode == 0
    assert main(["scan", "--format", "sarif", "--", path]) == 0
    result, summary = _report(checkout, capsys.readouterr().out)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == (f"::notice file={skill},{notice}" if notice else "")
    assert f"Findings: **{int(bool(notice))}**" in summary and RULES in summary


def test_report_limits_notices_and_omits_finding_text(checkout):
    findings = [_finding(), *(_finding(startLine=line) for line in range(1, 8))]
    result, summary = _report(checkout, _sarif(*findings, toolExecutionNotifications=[{"level": "warning"}]))
    assert result.returncode == 0, result.stderr
    assert [line.split(",")[1] for line in result.stdout.splitlines()] == [f"line={n}" for n in range(1, 6)]
    assert "Findings: **8**. Line notices: **5**" in summary
    assert "could not be inspected" in summary
    assert summary.count(f"[H1.1 · Missing description]({RULES}/h1.1) | 8 |") == 1
    assert "raw text" not in result.stdout + result.stderr + summary


def test_summary_covers_unlocated_and_late_rules_without_trusting_sarif_links(checkout):
    findings = [_finding(startLine=n) for n in range(1, 7)]
    findings.extend([_finding(code="H4.5"), _finding(code="H1.10", startLine=9)])
    sarif = _sarif(*findings)
    sarif["runs"][0]["tool"] = {"driver": {"rules": [
        {"id": "H1.1", "helpUri": "https://invalid.example/private"},
    ]}}
    result, summary = _report(checkout, sarif)
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 5
    assert f"[H1.1 · Missing description]({RULES}/h1.1) | 6 |" in summary
    assert f"[H4.5 · Referenced project file is missing]({RULES}/h4.5) | 1 |" in summary
    assert f"[Other rules]({RULES}) | 1 |" in summary
    assert "SKILL.md" not in summary
    assert "invalid.example" not in result.stdout + summary
    assert "/h1.10" not in result.stdout + summary


def test_known_guides_match_sarif_and_unknown_notices_use_the_index(checkout):
    from lintlang.sarif import _RULE_HELP

    items = [_finding(code="H1.10", startLine=3)]
    items.extend(_finding(code=code) for code in _RULE_HELP)
    result, summary = _report(checkout, _sarif(*items))
    assert result.returncode == 0, result.stderr
    assert result.stdout.endswith(f"LintLang H1.10::H1.10: {RULES}\n")
    for code, url in _RULE_HELP.items():
        assert f"[{code} · " in summary
        assert summary.count(f"]({url})") == 1


@pytest.mark.skipif(os.name == "nt", reason="Windows filenames cannot contain these characters")
def test_report_escapes_decoded_paths(checkout):
    name = "a,line=9::b%0A\r\n::error::é.md"
    (checkout / name).write_text("skill\n", encoding="utf-8")
    result, _ = _report(checkout, _sarif(_finding(quote(name), startLine=2)))
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "::notice file=a%2Cline=9%3A%3Ab%250A%0D%0A%3A%3Aerror%3A%3Aé.md,line=2,"
        f"title=LintLang H1.1::Missing description — {RULES}/h1.1\n"
    )


@pytest.mark.parametrize("sarif", [
    "",
    "{}",
    {"runs": []},
    {"runs": [{"invocations": [{"executionSuccessful": True}]}]},
    _sarif(successful=False),
    _sarif(_finding(startLine=1), successful=False),
    _sarif(_finding(startLine=0)),
    _sarif(_finding(startLine=True)),
    _sarif(_finding(startLine="1\n::error::x")),
    _sarif(_finding(code="H1\n::error::x", startLine=1)),
    _sarif(_finding(startLine=1), _finding("../outside.md", startLine=1)),
    _sarif(_finding("%2E%2E/outside.md", startLine=1)),
    _sarif(_finding("/etc/hosts", startLine=1)),
    _sarif(_finding("file:///etc/hosts", startLine=1)),
    _sarif(_finding("./SKILL.md", startLine=1)),
    _sarif(_finding("missing.md", startLine=1)),
    _sarif(_finding("%FF.md", startLine=1)),
    _sarif(_finding("%00", startLine=1)),
])
def test_incomplete_or_unsafe_reports_fail_without_output(checkout, sarif):
    (checkout.parent / "outside.md").write_text("outside\n", encoding="utf-8")
    result, summary = _report(checkout, sarif)
    assert result.returncode == 1
    assert (result.stdout, summary) == ("", "")
    assert result.stderr == "::error title=LintLang::The scan report is incomplete or unsafe.\n"


def test_path_check_accepts_only_a_skill_inside_the_checkout(checkout):
    (checkout / "README.md").write_text("readme\n", encoding="utf-8")
    (checkout / "skills").mkdir()
    (checkout.parent / "SKILL.md").write_text("outside\n", encoding="utf-8")
    for path in (".", "SKILL.md"):
        assert _run(CHECK, checkout, SKILL_PATH=path).returncode == 0, path
    rejected = ["", " ", str(checkout), "skills/../SKILL.md", "README.md", "skills", "missing/SKILL.md", "..", "../SKILL.md", "x\n::error::y"]
    if os.name != "nt":
        (checkout / "skills/SKILL.md").symlink_to(checkout.parent / "SKILL.md")
        (checkout / "alias").symlink_to(checkout, target_is_directory=True)
        rejected.extend(["alias", "alias/SKILL.md"])
    for path in rejected:
        result = _run(CHECK, checkout, SKILL_PATH=path)
        assert (result.returncode, result.stdout) == (1, ""), path
        assert result.stderr.startswith("::error title=LintLang::Set path") and result.stderr.count("\n") == 1, path


def test_published_caller_scopes_the_trigger_to_the_scanned_file():
    example = ROOT / "examples/github-skill-advisory.yml"
    caller = yaml.safe_load(example.read_text(encoding="utf-8"))
    job = caller["jobs"]["inspect-instructions"]
    assert job == {
        "uses": "hermes-labs-ai/lintlang/.github/workflows/skill-advisory.yml@21e18d311a52109623655229d8295f509ff93370",
        "with": {"path": "skills/release-notes-drafter/SKILL.md"},
    }
    assert caller["permissions"] == {"contents": "read"}
    assert caller[True] == {"pull_request": {"paths": [
        ".github/workflows/lintlang-advisory.yml", job["with"]["path"],
    ]}}
    pin = job["uses"].split("@")[1]
    guide = (ROOT / "docs/github.md").read_text(encoding="utf-8")
    assert "(../examples/github-skill-advisory.yml)" in guide
    assert f"/blob/{pin}/.github/workflows/skill-advisory.yml" in guide
    assert SMOKE["jobs"]["pinned"] == {
        "uses": job["uses"],
        "with": {"path": SMOKE["jobs"]["broken"]["with"]["path"] + "/SKILL.md"},
    }
    for event in ("pull_request", "push"):
        assert "examples/github-skill-advisory.yml" in SMOKE[True][event]["paths"]
    verify = SMOKE["jobs"]["check-outputs"]
    assert "pinned" in verify["needs"]
    step, = verify["steps"]
    assert step["env"]["PINNED"] == "${{ needs.pinned.outputs.findings }}"
    assert 'test "$PINNED" = 1' in step["run"]
