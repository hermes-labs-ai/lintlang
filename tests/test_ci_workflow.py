"""Security contracts for the repository CI workflow."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import yaml

from tests.shell_helpers import bash

REPO_ROOT = Path(__file__).resolve().parent.parent
CI_WORKFLOW = yaml.safe_load(
    (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
)
LINTLANG_WORKFLOW = yaml.safe_load(
    (REPO_ROOT / ".github" / "workflows" / "lintlang.yml").read_text(encoding="utf-8")
)
LINTLANG_ADVISORY_WORKFLOW = yaml.safe_load(
    (REPO_ROOT / ".github" / "workflows" / "lintlang-advisory.yml").read_text(encoding="utf-8")
)

CHECKOUT_ACTION = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
LINTLANG_ACTION = "hermes-labs-ai/lintlang@cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9"
UPLOAD_SARIF_ACTION = "github/codeql-action/upload-sarif@cdf488f595d80d6e07e03d4674febd5ab45fa938"


def test_ci_checkout_credentials_are_not_available_to_repository_code():
    checkout_steps = [
        step
        for job in CI_WORKFLOW["jobs"].values()
        for step in job["steps"]
        if step.get("uses", "").startswith("actions/checkout@")
    ]

    assert len(checkout_steps) == 3
    assert all(step.get("with", {}).get("persist-credentials") is False for step in checkout_steps)


def test_lintlang_required_workflow_keeps_the_blocking_and_sarif_contract():
    job = LINTLANG_WORKFLOW["jobs"]["language-contract"]

    assert job["name"] == "language-contract / language-contract"
    assert LINTLANG_WORKFLOW["permissions"] == {
        "contents": "read",
        "security-events": "write",
    }
    checkout, scan, upload = job["steps"]
    assert checkout["uses"] == CHECKOUT_ACTION
    assert checkout["with"]["persist-credentials"] is False
    assert scan["uses"] == LINTLANG_ACTION
    assert scan["with"] == {"path": "AGENTS.md", "fail-on": "fail", "sarif-file": "lintlang.sarif"}
    assert upload["uses"] == UPLOAD_SARIF_ACTION
    assert upload["with"]["sarif_file"] == scan["with"]["sarif-file"]
    assert upload["if"] == (
        "always() && (github.event_name == 'push' || (github.actor != 'dependabot[bot]'"
        " && github.event.pull_request.head.repo.full_name == github.repository))"
    )


def test_lintlang_advisory_workflow_uses_the_release_without_a_finding_threshold():
    workflow = LINTLANG_ADVISORY_WORKFLOW
    checkout, scan, summary = workflow["jobs"]["inspect-instructions"]["steps"]

    assert workflow["permissions"] == {"contents": "read"}
    assert checkout["uses"] == CHECKOUT_ACTION
    assert checkout["with"]["persist-credentials"] is False
    assert scan["name"] == "Scan agent instructions"
    assert scan["id"] == "scan"
    assert scan["uses"] == LINTLANG_ACTION
    assert scan["with"] == {
        "path": "integrations/copilot-cli/skills/lintlang-audit/SKILL.md",
        "sarif-file": "${{ runner.temp }}/lintlang-advisory.sarif",
    }
    assert (REPO_ROOT / scan["with"]["path"]).is_file()
    assert summary["if"] == "${{ !cancelled() }}"
    assert summary["env"] == {
        "SCAN_OUTCOME": "${{ steps.scan.outcome }}",
        "SCAN_REPORT": scan["with"]["sarif-file"],
    }
    assert summary["shell"] == "bash"


def _run_advisory_summary(tmp_path, outcome, results=None):
    report = tmp_path / "report.sarif"
    summary = tmp_path / "summary.md"
    if results is not None:
        run = {"invocations": [{"executionSuccessful": True}], "results": results}
        report.write_text(json.dumps({"runs": [run]}), encoding="utf-8")
    script = LINTLANG_ADVISORY_WORKFLOW["jobs"]["inspect-instructions"]["steps"][-1]["run"]
    result = subprocess.run(
        [bash(), "-c", f"python3() {{ {shlex.quote(Path(sys.executable).as_posix())} \"$@\"; }}\n" + script],
        env=dict(os.environ, PYTHONUTF8="1", SCAN_OUTCOME=outcome, SCAN_REPORT=str(report), GITHUB_STEP_SUMMARY=str(summary)),
        check=False,
        capture_output=True,
        text=True, encoding="utf-8",
        timeout=10,
    )
    return result, summary.read_text(encoding="utf-8") if summary.is_file() else ""


def test_advisory_summary_lists_codes_and_lines_without_source_text(tmp_path):
    finding = {
        "ruleId": "H1.1",
        "message": {"text": "Fixture tool description"},
        "locations": [{"physicalLocation": {"region": {"startLine": 7}}}],
    }
    result, summary = _run_advisory_summary(tmp_path, "success", [finding] * 21)
    assert result.returncode == 0, result.stderr
    assert "Structural findings: **21**" in summary
    assert summary.count("- `H1.1` at line 7") == 20
    assert "Showing the first 20 findings." in summary
    assert "Fixture tool description" not in summary
    begin, *details, end, notice = result.stdout.splitlines()
    assert begin.startswith("::stop-commands::")
    token = begin.removeprefix("::stop-commands::")
    assert len(token) == 32
    assert end == f"::{token}::"
    assert details.count("H1.1 — Fixture tool description") == 21
    assert notice.startswith("::notice title=LintLang advisory scan::Structural findings: 21.")
    assert notice.count("H1.1 at line 7") == 4
    assert "Fixture tool description" not in notice


def test_advisory_summary_distinguishes_clean_output_from_a_failed_scan(tmp_path):
    result, summary = _run_advisory_summary(tmp_path, "failure")
    assert result.returncode == 0, result.stderr
    assert "The scan did not complete" in summary
    assert "Structural findings" not in summary
    assert result.stdout.startswith("::notice title=LintLang advisory scan::The scan did not complete.")

    (tmp_path / "summary.md").unlink()
    result, summary = _run_advisory_summary(tmp_path, "success", [])
    assert result.returncode == 0, result.stderr
    assert "Structural findings: **0**" in summary
    assert result.stdout.strip() == "::notice title=LintLang advisory scan::Structural findings: 0."


def test_precision_input_is_pinned_and_read_only_after_repository_tests():
    from tests.test_differentia_corpus import CORPUS_ENV, MARKETPLACE_REVISION

    steps = CI_WORKFLOW["jobs"]["test"]["steps"]
    checkout, check = steps[-2:]
    assert checkout["uses"] == CHECKOUT_ACTION
    assert checkout["with"] == {
        "repository": "anthropics/claude-plugins-official",
        "ref": MARKETPLACE_REVISION,
        "path": ".precision-input",
        "persist-credentials": False,
    }
    assert checkout["if"] == check["if"] == "matrix.python-version == '3.12'"
    assert "3.12" in CI_WORKFLOW["jobs"]["test"]["strategy"]["matrix"]["python-version"]
    assert check["env"] == {CORPUS_ENV: checkout["with"]["path"]}
    assert check["run"] == "python -m pytest -q tests/test_differentia_corpus.py"
