"""Exercise the published two-file summary recipe without downloading a package."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from lintlang.cli import main

# Use the Bash found on PATH. Windows can otherwise start the system WSL launcher.
BASH = shutil.which("bash")
DOC = Path(__file__).resolve().parents[1] / "docs/compatibility.md"
pytestmark = pytest.mark.skipif(not shutil.which("jq") or not BASH, reason="needs Bash and jq")


def test_joint_report_example(tmp_path, monkeypatch, capsys):
    section = DOC.read_text(encoding="utf-8").split("## Compare reports without pasting source")[1]
    command = re.search(r"```bash\n(.*?)\n```", section, re.S)[1]
    args = ["scan", "--orchestration", "AGENTS.md", "CLAUDE.md", "--format", "json"]
    assert "uvx --isolated lintlang==0.10.0 " + " ".join(args) in command
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    a, b = tmp_path / "AGENTS.md", tmp_path / "CLAUDE.md"
    a.write_text("Always run privatecheck.", encoding="utf-8")
    b.write_text("Never run privatecheck.", encoding="utf-8")

    def scan():
        assert main(args) == 0
        return json.loads(capsys.readouterr().out)

    def render(rows, *, status=0):
        return subprocess.run(
            [BASH, "-c", f"uvx() {{ cat; return {status}; }}\n" + command],
            input=json.dumps(rows),
            text=True,
            capture_output=True,
            timeout=10,
        )

    rows = scan()
    assert "privatecheck" in rows[0]["structural_findings"][0]["description"]
    result = render(rows)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        {
            "label": "A",
            "verdict": "REVIEW",
            "inspected": {"instructions": 1},
            "not_inspected": [],
            "structural_findings": [{"code": "O1", "severity": "medium", "location": "A vs B"}],
        },
        {
            "label": "B",
            "verdict": "PASS",
            "inspected": {"instructions": 1},
            "not_inspected": [],
            "structural_findings": [],
        },
    ]
    for bad in ([], rows[:1], rows[:1] * 2):
        result = render(bad)
        assert result.returncode != 0 and not result.stdout
    for field, value in (
        ("input_error", "privatecheck"),
        ("skipped", "privatecheck"),
        ("verdict", "ERROR"),
        ("not_inspected", ["privatecheck"]),
        ("inspected", {}),
    ):
        result = render([rows[0], {**rows[1], field: value}])
        assert result.returncode != 0 and not result.stdout and "privatecheck" not in result.stderr
    failed = render(rows, status=1)
    assert failed.returncode != 0 and not failed.stdout
    b.unlink()
    missing = render(rows)
    assert missing.returncode != 0 and not missing.stdout
    b.hardlink_to(a)
    alias = render(rows)
    assert alias.returncode != 0 and not alias.stdout
    b.unlink()
    b.write_bytes(a.read_bytes())
    fixed = render(scan())
    assert fixed.returncode == 0
    assert [r["verdict"] for r in json.loads(fixed.stdout)] == ["PASS", "PASS"]
