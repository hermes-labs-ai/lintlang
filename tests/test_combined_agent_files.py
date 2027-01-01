"""Where the shared list of agent files meets the missing-path check and O1."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main

SKILL = "---\nname: {}\ndescription: Use when the user asks for a review of a change.\n---\n"


def write(root: Path, name: str, text: str = "x\n") -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture(autouse=True)
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    write(tmp_path, "AGENTS.md", "# Rules\n\nRun `make test` before you push.\n")
    return tmp_path


def scan(capsys, *args):
    rc = main(["scan", *args, "--format", "json"])
    return rc, {Path(row["file"]).as_posix(): row for row in json.loads(capsys.readouterr().out)}


def missing(row):
    return [(f["severity"], f["line"]) for f in row["structural_findings"] if f["code"] == "H4.5"]


@pytest.mark.parametrize("host", [".claude", ".cursor", ".devin", ".kiro", ".windsurf"])
def test_every_listed_host_folder_belongs_to_the_project_around_it(repo, capsys, host):
    write(repo, "pkg/src/app.py")
    write(repo, "src/other.py")
    name = f"pkg/{host}/skills/review/SKILL.md"
    write(repo, name, SKILL.format("review") + "Read `src/app.py` first.\n")
    assert missing(scan(capsys, "--discover", ".")[1][name]) == []
    write(repo, name, SKILL.format("review") + "Read `src/gone.py` first.\n")
    assert missing(scan(capsys, "--discover", ".")[1][name]) == [("medium", 5)]


@pytest.mark.parametrize("name", ["skills/build/SKILL.md", ".claude/skills/dist/SKILL.md"])
def test_a_missing_script_is_found_in_a_skill_folder_named_like_output(repo, capsys, name):
    write(repo, f"{name.rpartition('/')[0]}/scripts/other.sh")
    write(repo, name, SKILL.format(Path(name).parent.name) + "Run `scripts/check.sh` first.\n")
    for roots in ((".",), ("--discover", ".")):
        assert missing(scan(capsys, *roots)[1][name]) == [("medium", 5)]


def test_local_instructions_are_discovered_with_their_imports(repo, capsys):
    write(repo, "CLAUDE.local.md", "Follow my notes.\n\n@docs/mine.md\n")
    for roots in ((".",), ("--discover", ".")):
        rc, rows = scan(capsys, *roots, "--fail-on", "review")
        assert rc == 1
        assert missing(rows["CLAUDE.local.md"]) == [("medium", 3)]


def test_a_subagent_with_yaml_only_claude_code_reads_is_checked_for_paths(repo, capsys):
    write(repo, "docs/a.md")
    name = ".claude/agents/on.md"
    write(repo, name, "---\nname: on\ndescription: Use when: a review is needed for a change.\n---\nRead `docs/gone.md` first.\n")
    assert missing(scan(capsys, "--discover", ".")[1][name]) == [("medium", 5)]


@pytest.mark.parametrize("folder", [
    ".claude/agents", ".cursor/agents", ".gemini/agents", ".kiro/agents", ".github/agents",
])
def test_two_subagents_are_never_compared(repo, capsys, folder):
    front = "---\nname: {}\ndescription: Use when a change needs a security review.\n---\n"
    write(repo, f"{folder}/a.md", front.format("a") + "Always run the tests.\n")
    write(repo, f"{folder}/b.md", front.format("b") + "Never run the tests.\n")
    args = ("--discover", ".", "--orchestration", "--fail-on", "review")
    assert scan(capsys, *args)[0] == 0
    # Each still loads next to the project's shared instructions.
    write(repo, "AGENTS.md", "Never run the tests.\n")
    rc, rows = scan(capsys, *args)
    assert rc == 1
    assert sum(f["code"] == "O1" for row in rows.values() for f in row["structural_findings"]) == 1


def test_two_subagent_memories_are_never_compared(repo, capsys):
    write(repo, ".claude/agent-memory/a/MEMORY.md", "Always run the tests.\n")
    write(repo, ".claude/agent-memory/b/MEMORY.md", "Never run the tests.\n")
    assert scan(capsys, "--discover", ".", "--orchestration", "--fail-on", "review")[0] == 0


@pytest.mark.parametrize("extra", [(), ("--fail-on", "review")])
@pytest.mark.parametrize("files", [1, 3])
def test_the_terminal_counts_the_low_findings_it_hides(repo, capsys, files, extra):
    for index in range(files):
        write(repo, f"docs/{index}/AGENTS.md", "Be concise. Try to be helpful.\n")
    rows = scan(capsys, "docs")[1]
    low = sum(f["severity"] == "low" for row in rows.values() for f in row["structural_findings"])
    assert low >= files
    assert main(["scan", "docs", *extra]) == 0
    out = capsys.readouterr().out
    assert f"{low} LOW finding{'s' if low > 1 else ''} not shown. Use --show-all to see" in out
    assert main(["scan", "docs", "--show-all", *extra]) == 0
    assert "not shown" not in capsys.readouterr().out


@pytest.mark.parametrize("host", [".claude", ".kiro"])
def test_a_host_folder_outside_git_still_reports_a_missing_file(repo, capsys, host):
    (repo / ".git").rmdir()
    write(repo, f"{host}/docs/other.md")
    name = f"{host}/CLAUDE.md"
    write(repo, name, "Read `docs/guide.md` first.\n")
    assert missing(scan(capsys, name)[1][name]) == [("medium", 1)]


def test_documentation_named_by_its_full_path_is_not_called_unscanned(repo, capsys):
    write(repo, "docs/README.md", "You are an agent. Run make.\n")
    assert main(["scan", ".", str(repo / "docs/README.md")]) == 0
    assert "Not scanned" not in capsys.readouterr().out
