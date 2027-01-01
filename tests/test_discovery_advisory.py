"""Check the standalone repository discovery example without contacting PyPI."""

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = "examples/github-discovery-advisory.yml"


@pytest.fixture(scope="module")
def recipe():
    workflow = yaml.safe_load((ROOT / EXAMPLE).read_text(encoding="utf-8"))
    assert workflow[True] == "pull_request"  # PyYAML reads the key "on" as true.
    assert workflow["permissions"] == {"contents": "read"}
    checkout, scan = workflow["jobs"]["lintlang"]["steps"]
    assert checkout["uses"] == "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
    assert checkout["with"]["persist-credentials"] is False
    assert scan["shell"] == "bash"
    cli, formatter = scan["run"].strip().split(" 2>/dev/null |", 1)
    assert shlex.split(cli) == [
        "pipx", "run", "--spec", "lintlang==1.0.1", "lintlang", "scan", "--discover", ".",
        "--allow-empty", "--min-severity", "medium", "--format", "json",
    ]
    python, isolated, flag, source, append, dest = shlex.split(formatter)
    assert (python, isolated, flag, append, dest) == ("python3", "-I", "-c", ">>", "$GITHUB_STEP_SUMMARY")
    return source


@pytest.mark.parametrize(("verdicts", "expected", "exit_code"), [
    ([], "No matching files", 0),
    (["PASS"], "PASS 1", 0),
    (["REVIEW"], "REVIEW 1", 0),
    (["FAIL"], "FAIL 1", 0),
    (["PASS", "SKIPPED"], "PASS 1, SKIPPED 1", 0),
    (["FAIL", "REVIEW", "FAIL"], "FAIL 2, REVIEW 1", 0),
    (["PASS", "ERROR"], "ERROR 1, PASS 1", 1),
])
def test_summary_keeps_evidence_local(recipe, verdicts, expected, exit_code):
    records = [{"verdict": v, "file": "private", "evidence": "local-only"} for v in verdicts]
    result = subprocess.run(
        [sys.executable, "-I", "-c", recipe], input=json.dumps(records), text=True,
        capture_output=True, timeout=10, check=False,
    )
    assert result.returncode == exit_code
    first, _, guidance = result.stdout.partition("\n")
    assert first == f"LintLang — {expected}"
    assert "private" not in result.stdout
    assert "local-only" not in result.stdout
    if not verdicts:
        assert "Nothing was inspected" in guidance
        assert "#review-several-instruction-files-on-pull-requests" in guidance
        assert "pipx" not in guidance
    elif set(verdicts) == {"PASS"}:
        assert not guidance
    else:
        assert guidance.splitlines()[-1].startswith("    pipx ")
        command = guidance.splitlines()[-1].strip()
        assert command in (ROOT / "docs/github.md").read_text(encoding="utf-8")
        assert shlex.split(command) == [
            "pipx", "run", "--spec", "lintlang==1.0.1", "lintlang", "scan", "--discover", ".",
            "--allow-empty", "--min-severity", "medium", "--show-all",
        ]
    assert not result.stderr


def test_single_source():
    assert f"(../{EXAMPLE})" in (ROOT / "docs/github.md").read_text(encoding="utf-8")
    assert f"/main/{EXAMPLE})" in (ROOT / "README.md").read_text(encoding="utf-8")
