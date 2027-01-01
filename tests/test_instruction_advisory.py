"""Contract tests for the reusable cross-file instruction advisory."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from lintlang.cli import main

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/instruction-advisory.yml"
ACTION = "hermes-labs-ai/lintlang@ae37a92399350e66dcc2110d6d97373264a1a151"
REPEATED = "Always verify the private ledger."


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    root.mkdir()
    monkeypatch.chdir(root)
    Path("AGENTS.md").write_text(
        f"- Always ask before sending e-mail.\n- {REPEATED}\n- This file has highest priority.\n", encoding="utf-8",
    )
    Path("CLAUDE.md").write_text(
        f"# Rules\n\n- Never ask before sending e-mail.\n- {REPEATED}\n- This document has highest priority.\n",
        encoding="utf-8",
    )
    Path("team,copy #1%.md").write_text(REPEATED + "\n", encoding="utf-8")
    return root


def _run(workflow, checkout, index, **env):
    step = workflow["jobs"]["instruction-advisory"]["steps"][index]
    assert step["shell"] == "python3 -I -X utf8 {0}"
    script = checkout.parent / "step.py"
    script.write_text(step["run"], encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-I", "-X", "utf8", str(script)], cwd=checkout, env=dict(os.environ, **env),
        capture_output=True, encoding="utf-8", timeout=10,
    )


def _report(workflow, checkout, sarif):
    report = checkout.parent / "scan.sarif"
    summary = checkout.parent / "summary.md"
    outputs = checkout.parent / "outputs"
    report.write_text(json.dumps(sarif), encoding="utf-8")
    result = _run(
        workflow, checkout, -1, SCAN_REPORT=str(report), GITHUB_STEP_SUMMARY=str(summary), GITHUB_OUTPUT=str(outputs),
    )
    return (
        result,
        summary.read_text(encoding="utf-8") if summary.exists() else "",
        outputs.read_text(encoding="utf-8").splitlines() if outputs.exists() else [],
    )


def test_workflow_is_advisory_and_read_only(workflow):
    assert set(workflow[True]) == {"workflow_call"}
    call = workflow[True]["workflow_call"]
    paths = call["inputs"]["paths"]
    required = call["inputs"]["required-directives"]
    assert paths["required"] is True and paths["type"] == "string"
    assert required["type"] == "string" and required["default"] == "" and not required.get("required")
    assert workflow["permissions"] == {"contents": "read"}
    assert list(workflow["jobs"]) == ["instruction-advisory"]
    job = workflow["jobs"]["instruction-advisory"]
    assert job.get("permissions", workflow["permissions"]) == {"contents": "read"}
    clone, validate, scan, report = job["steps"]
    assert report["id"] == "report"
    for name in ("findings", "missing"):
        assert job["outputs"][name] == "${{ steps.report.outputs." + name + " }}"
        assert call["outputs"][name]["value"] == "${{ jobs.instruction-advisory.outputs." + name + " }}"
    assert clone["uses"] == "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
    assert clone["with"] == {"persist-credentials": False}
    assert validate["env"]["INSTRUCTION_PATHS"] == "${{ inputs.paths }}"
    assert scan["uses"] == ACTION
    assert scan["with"] == {
        "paths": "${{ inputs.paths }}", "required-directives": "${{ inputs.required-directives }}",
        "orchestration": "true", "repeated-directives": "true", "priority-claims": "true",
        "sarif-file": report["env"]["SCAN_REPORT"],
    }
    assert report["env"]["SCAN_REPORT"].startswith("${{ runner.temp }}/")
    for step in job["steps"]:
        assert "continue-on-error" not in step and "${{" not in step.get("run", "")


def test_published_caller_uses_the_workflow_pin_exercised_by_ci(workflow, checkout):
    example = ROOT / "examples/github-instruction-advisory.yml"
    caller = yaml.safe_load(example.read_text(encoding="utf-8"))
    smoke = yaml.safe_load(WORKFLOW.with_name("test-instruction-advisory.yml").read_text(encoding="utf-8"))
    assert set(caller[True]) == {"pull_request"}
    assert caller["permissions"] == {"contents": "read"}
    job = caller["jobs"]["check-instructions"]
    pin = "hermes-labs-ai/lintlang/.github/workflows/instruction-advisory.yml@21e18d311a52109623655229d8295f509ff93370"
    assert job["uses"] == smoke["jobs"]["pinned"]["uses"] == pin
    paths = job["with"]["paths"]
    assert paths.splitlines() == ["AGENTS.md", "CLAUDE.md"]
    result = _run(workflow, checkout, 1, INSTRUCTION_PATHS=paths)
    assert result.returncode == 0, result.stderr
    guide = (ROOT / "docs/github.md").read_text(encoding="utf-8")
    assert "(../examples/github-instruction-advisory.yml)" in guide
    assert f"/blob/{pin.split('@')[1]}/.github/workflows/instruction-advisory.yml" in guide


def test_validation_accepts_explicit_eligible_files(workflow, checkout):
    files = ["AGENTS.md", "team,copy #1%.md", "rules.mdc", "other.markdown", "rules.txt", "a.prompt", ".windsurfrules"]
    for name in files[2:]:
        Path(name).write_text("Use plain language.\n", encoding="utf-8")
    result = _run(workflow, checkout, 1, INSTRUCTION_PATHS="\r\n".join(files) + "\r\n")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("paths", [
    "", "AGENTS.md", "AGENTS.md\n./AGENTS.md", "AGENTS.md\nmissing.md", "AGENTS.md\nfolder.md",
    "AGENTS.md\nconfig.yaml", "AGENTS.md\n../outside.md", "AGENTS.md\n{absolute}",
])
def test_validation_requires_distinct_relative_instruction_files(workflow, checkout, paths):
    Path("folder.md").mkdir()
    Path("config.yaml").touch()
    (checkout.parent / "outside.md").touch()
    paths = paths.format(absolute=checkout / "CLAUDE.md")
    assert _run(workflow, checkout, 1, INSTRUCTION_PATHS=paths).returncode != 0


@pytest.mark.parametrize("content", ["", " \t\r\n"])
def test_validation_requires_content_in_every_file(workflow, checkout, content):
    Path("empty.txt").write_text(content, encoding="utf-8")
    paths = "AGENTS.md\nCLAUDE.md"
    assert _run(workflow, checkout, 1, INSTRUCTION_PATHS=paths).returncode == 0
    assert _run(workflow, checkout, 1, INSTRUCTION_PATHS=f"{paths}\nempty.txt").returncode != 0


def test_validation_rejects_linked_files_and_parent_directories(workflow, checkout):
    try:
        Path("alias.md").symlink_to("CLAUDE.md")
        Path("alias").symlink_to(checkout, target_is_directory=True)
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    for name in ("alias.md", "alias/CLAUDE.md"):
        assert _run(workflow, checkout, 1, INSTRUCTION_PATHS=f"AGENTS.md\n{name}").returncode != 0


def _scan(capsys, *files, rules=()):
    args = ["scan", "--format", "sarif", "--orchestration", "--repeated-directives", "--priority-claims"]
    for rule in rules:
        args.extend(["--require-directive", rule])
    assert main([*args, "--", *files]) == 0
    return json.loads(capsys.readouterr().out)


def test_real_findings_count_once_and_annotate_each_affected_line(workflow, checkout, capsys):
    files = ("AGENTS.md", "CLAUDE.md", "team,copy #1%.md")
    rules = (REPEATED, "Never store private records.", "Always check the private notes.")
    sarif = _scan(capsys, *files, rules=rules)
    result, summary, outputs = _report(workflow, checkout, sarif)
    assert result.returncode == 0, result.stderr
    assert sorted(outputs) == ["findings=5", "missing=2"]
    for code, count in [("O1", 1), ("O2", 1), ("O3", 1), ("O4", 2)]:
        assert f"| {code} | {count} |" in summary
    assert not any(name in summary for name in (*files, "team%2Ccopy"))
    for text in ("private", "ask before sending", "highest priority"):
        assert text not in summary + result.stdout + result.stderr

    notices = result.stdout.splitlines()
    assert len(notices) == 8
    assert sum(line.startswith("::notice title=LintLang O4::") for line in notices) == 1
    assert {line.split("::", 2)[1] for line in notices if line.startswith("::notice file=")} == {
        f"notice file={path},line={line},title=LintLang {code}"
        for path, line, code in [
            ("AGENTS.md", 1, "O1"), ("CLAUDE.md", 3, "O1"),
            ("AGENTS.md", 2, "O2"), ("CLAUDE.md", 4, "O2"), ("team%2Ccopy #1%25.md", 1, "O2"),
            ("AGENTS.md", 3, "O3"), ("CLAUDE.md", 5, "O3"),
        ]
    }


def test_clean_report_writes_zero_counts_without_notices(workflow, checkout, capsys):
    sarif = _scan(capsys, "AGENTS.md", "team,copy #1%.md", rules=(REPEATED,))
    result, summary, outputs = _report(workflow, checkout, sarif)
    assert result.returncode == 0, result.stderr
    assert not result.stdout.strip() and "Findings: **0**" in summary
    assert sorted(outputs) == ["findings=0", "missing=0"]


def test_notice_limit_preserves_missing_rule_and_warns_about_partial_inspection(workflow, checkout, capsys):
    names = [f"file-{n}.md" for n in range(12)]
    for name in names:
        Path(name).write_text(REPEATED + "\n", encoding="utf-8")
    sarif = _scan(capsys, *names, rules=("Check the private record.",))
    invocation = sarif["runs"][0]["invocations"][0]
    invocation["toolExecutionNotifications"] = [{"level": "warning", "message": {"text": "private note"}}]
    result, summary, outputs = _report(workflow, checkout, sarif)
    assert result.returncode == 0, result.stderr
    assert sorted(outputs) == ["findings=2", "missing=1"]
    assert len(result.stdout.splitlines()) == 10
    assert "::notice title=LintLang O4::" in result.stdout
    assert "could not be inspected" in summary and "10 of 13" in summary
    assert "private" not in summary + result.stdout


@pytest.mark.parametrize("invalid", ["results", "invocation", "rule", "peer", "line"])
def test_invalid_report_publishes_no_partial_results(workflow, checkout, capsys, invalid):
    sarif = _scan(capsys, "AGENTS.md", "CLAUDE.md")
    run = sarif["runs"][0]
    last = run["results"][-1]
    if invalid == "results":
        del run["results"]
    elif invalid == "invocation":
        run["invocations"][0]["executionSuccessful"] = False
    elif invalid == "rule":
        last["ruleId"] = "untrusted text"
    elif invalid == "peer":
        last["relatedLocations"][0]["physicalLocation"]["artifactLocation"]["uri"] = "missing.md"
    else:
        last["locations"][0]["physicalLocation"]["region"]["startLine"] = False
    result, summary, outputs = _report(workflow, checkout, sarif)
    assert result.returncode != 0
    assert not result.stdout and not summary and not outputs
    assert "untrusted text" not in result.stderr
