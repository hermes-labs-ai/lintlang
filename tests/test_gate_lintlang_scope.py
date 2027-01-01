"""The repository gate gives LintLang the changed files that are instructions."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
GATE = REPO_ROOT / ".hermes/gate.toml"
LOOP = "Retry forever until it passes.\n"

pytestmark = pytest.mark.skipif(
    sys.version_info < (3, 11) or not GATE.is_file(), reason="the gate needs its policy file and Python 3.11",
)


def policy_text():
    """The policy of this revision. CI puts the base branch's copy in the working tree."""
    done = subprocess.run(["git", "show", ":./.hermes/gate.toml"], cwd=REPO_ROOT, capture_output=True, check=False)
    return done.stdout if done.returncode == 0 else GATE.read_bytes()


def policy():
    import tomllib

    return tomllib.loads(policy_text().decode("utf-8"))["lintlang"]


def run_gate_step(root, *files):
    """Run the configured command as the gate does, with this checkout's CLI."""
    argv = [part for part in policy()["argv"] if part != "{files}"]
    position = argv.index("lintlang")
    argv[position : position + 1] = [sys.executable, "-m", "lintlang"]
    (root / ".hermes").mkdir(exist_ok=True)
    (root / ".hermes/gate.toml").write_bytes(policy_text())
    helper = ".hermes/lintlang_changed.py"
    (root / helper).write_bytes((REPO_ROOT / helper).read_bytes())
    return subprocess.run([sys.executable, *argv[1:], *files], cwd=root, capture_output=True, text=True, timeout=60)


def write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_changelog_that_quotes_a_problem_does_not_fail_beside_an_instruction_file(tmp_path):
    write(tmp_path, "AGENTS.md", "# Rules\n\nRun `make test` before you push.\n")
    write(tmp_path, "CHANGELOG.md", LOOP)
    done = run_gate_step(tmp_path, "AGENTS.md", "CHANGELOG.md")
    assert done.returncode == 0, done.stdout + done.stderr
    assert [row["file"] for row in json.loads(done.stdout)] == ["AGENTS.md"]


@pytest.mark.parametrize("name", [
    "AGENTS.md", "docs/CLAUDE.md", ".claude/rules/a.md", "prompts/a.txt", ".agents/skills/a/SKILL.md",
    "skills/lintlang/SKILL.md", "integrations/claude-code/skills/lintlang-audit/SKILL.md",
])
def test_unlimited_retries_in_an_instruction_file_still_fail(tmp_path, name):
    front = "---\nname: a\ndescription: Use when the user asks for a review of a change.\n---\n"
    write(tmp_path, name, (front if name.endswith("SKILL.md") else "You are a build agent.\n") + LOOP)
    write(tmp_path, "CHANGELOG.md", "Fixed a typo.\n")
    done = run_gate_step(tmp_path, "CHANGELOG.md", name)
    assert done.returncode == 1
    assert "H2" in {finding["code"] for finding in json.loads(done.stdout)[0]["structural_findings"]}


def test_every_instruction_file_this_project_uses_is_checked(tmp_path):
    from lintlang.instructions import discover_instruction_files

    # Samples and examples hold deliberate defects. Everything else is live.
    live = [
        path.relative_to(REPO_ROOT).as_posix() for path in discover_instruction_files(REPO_ROOT)
        if path.relative_to(REPO_ROOT).parts[0] not in {"examples", "samples", "tests"}
    ]
    assert "AGENTS.md" in live and "skills/lintlang/SKILL.md" in live
    for name in live:
        write(tmp_path, name, "# Rules\n\nRun `make test` before you push.\n")
    done = run_gate_step(tmp_path, *live)
    assert {row["file"] for row in json.loads(done.stdout)} == set(live)


def test_a_change_without_instruction_files_is_not_a_pass(tmp_path):
    write(tmp_path, "CHANGELOG.md", LOOP)
    done = run_gate_step(tmp_path, "CHANGELOG.md")
    assert done.returncode == 2
    assert "no changed file" in done.stderr
