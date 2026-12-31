"""Keep advisory reporting within reviewdog's annotation limit."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

# Use the Bash found on PATH. Windows can otherwise start the system WSL launcher.
BASH = shutil.which("bash")
EXAMPLE = Path(__file__).resolve().parents[1] / "examples/github-reviewdog.yml"


@pytest.mark.skipif(not shutil.which("jq") or not BASH, reason="needs Bash and jq")
def test_reviewdog_report_caps_annotations_and_keeps_reports_unchanged(tmp_path, monkeypatch):
    workflow = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    step = workflow["jobs"]["review-instructions"]["steps"][-1]
    assert step["shell"] == "bash"
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    findings = [{"level": "note"}, *[{"level": "warning"}] * 9, {"level": "error"}]
    report = {"runs": [{"results": findings}]}
    path = tmp_path / "lintlang.sarif"
    path.write_text(json.dumps(report), encoding="utf-8")
    # Capture the actual YAML step's stream without needing a reviewdog installation.
    script = "reviewdog() { cat; }\n" + step["run"]
    command = [BASH, "-e", "-o", "pipefail", "-c", script]
    result = subprocess.run(command, capture_output=True, text=True, timeout=10, check=True)
    selected = json.loads(result.stdout)["runs"][0]["results"]
    assert [finding["level"] for finding in selected] == ["error", *(["warning"] * 8)]
    assert json.loads(path.read_text(encoding="utf-8")) == report
    assert "11 results" in summary.read_text(encoding="utf-8")

    path.write_text("invalid JSON", encoding="utf-8")
    result = subprocess.run(command, capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert result.stdout == ""
