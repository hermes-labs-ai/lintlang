"""Execute the worked example in docs/baselines.md against a real Git repository.

The guide publishes the fixture files, the exit codes, and the H4.5 line; this
test reads them from the guide so the example cannot drift from the scanner.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from lintlang import patterns
from lintlang.cli import main as _cli_main

GUIDE = Path(__file__).resolve().parent.parent / "docs" / "baselines.md"
SECTION = "## Worked example: a refactor moves a referenced file"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git for the tracked tree")


def _section() -> str:
    """Return the worked-example section, ending at the next unfenced `## ` heading."""
    lines = GUIDE.read_text(encoding="utf-8").splitlines()
    start = lines.index(SECTION)
    fenced = False
    for end in range(start + 1, len(lines)):
        if lines[end].startswith("```"):
            fenced = not fenced
        elif not fenced and lines[end].startswith("## "):
            break
    else:
        end = len(lines)
    return "\n".join(lines[start:end])


def _fences(language: str) -> list[str]:
    return re.findall(rf"```{language}\n(.*?)\n```", _section(), re.DOTALL)


def main(argv: list[str]) -> int:
    # Each published command is a new process; drop the per-process tracked-tree
    # cache so a scan after `git mv` sees the repository as a fresh CLI run would.
    patterns._TRACKED_TREES.clear()
    return _cli_main(argv)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True,
        capture_output=True,
    )


def _gate(capsys) -> tuple[int, str]:
    capsys.readouterr()
    status = main(["scan", ".", "--baseline", ".lintlang-baseline.json", "--fail-on", "review"])
    return status, capsys.readouterr().out


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (agents,) = _fences("markdown")
    triage = _fences("text")[0]
    _git(tmp_path, "init", "-q")
    (tmp_path / "AGENTS.md").write_text(agents + "\n", encoding="utf-8")
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "triage.txt").write_text(triage + "\n", encoding="utf-8")
    (tmp_path / "docs" / "release").mkdir(parents=True)
    (tmp_path / "docs" / "release" / "checklist.md").write_text("# Release checklist\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "existing repository")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_guide_example_runs_as_published(repo, capsys):
    assert main(["scan", ".", "--fail-on", "review", "--format", "json"]) == 1
    before = json.loads(capsys.readouterr().out)
    codes = {Path(r["file"]).as_posix(): [f["code"] for f in r["structural_findings"]] for r in before}
    assert codes["prompts/triage.txt"] == ["H6"]
    assert "H4.5" not in codes["AGENTS.md"]

    assert main(["scan", ".", "--write-baseline", ".lintlang-baseline.json"]) == 0
    _git(repo, "add", ".lintlang-baseline.json")
    _git(repo, "commit", "-qm", "adopt baseline")
    assert _gate(capsys)[0] == 0

    _git(repo, "mv", "docs/release/checklist.md", "docs/releasing.md")
    _git(repo, "commit", "-qm", "docs: flatten release docs")
    status, out = _gate(capsys)
    assert status == 1
    published_line = _fences("text")[1]
    assert published_line in out
    assert "Baseline: 1 recorded finding(s) acknowledged" in out

    agents = repo / "AGENTS.md"
    agents.write_text(
        agents.read_text(encoding="utf-8").replace("docs/release/checklist.md", "docs/releasing.md"),
        encoding="utf-8",
    )
    assert _gate(capsys)[0] == 0


def test_plain_prose_path_is_not_checked(repo, capsys):
    agents = repo / "AGENTS.md"
    agents.write_text(
        agents.read_text(encoding="utf-8").replace("`docs/release/checklist.md`", "docs/release/checklist.md"),
        encoding="utf-8",
    )
    _git(repo, "commit", "-qam", "plain prose path")
    assert main(["scan", ".", "--write-baseline", ".lintlang-baseline.json"]) == 0
    _git(repo, "mv", "docs/release/checklist.md", "docs/releasing.md")
    _git(repo, "commit", "-qm", "docs: flatten release docs")
    status, out = _gate(capsys)
    assert status == 0
    assert "H4.5" not in out
