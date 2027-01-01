"""Which files an agent loads, and what a scan may skip or accept, in less common layouts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from lintlang._reference_text import dated_name
from lintlang.report import compute_verdict
from lintlang.scanner import scan_directory, scan_file, scan_source

GUIDE = "# Instructions\n\nYou are the repository maintainer.\n\n" + "".join(
    f"- Use tool number {number} for task {number}.\n" for number in range(12)
)
ALWAYS, NEVER = "Always run the tests.\n", "Never run tests.\n"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def conflicts(root: Path, *paths: str, home: Path | None = None) -> int:
    env = {**os.environ, **({"HOME": str(home), "USERPROFILE": str(home)} if home else {})}
    done = subprocess.run(
        [sys.executable, "-m", "lintlang", "scan", *paths, "--orchestration", "--format", "json"],
        cwd=root, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    return sum(f["code"] == "O1" for row in json.loads(done.stdout) for f in row["structural_findings"])


@pytest.mark.parametrize("name", [
    "CLAUDE.md", "CLAUDE.local.md", ".claude/commands/fix.md", ".cursor/agents/dev.md", ".cursor/commands/fix.md",
    ".github/prompts/fix.prompt.md", ".gemini/agents/dev.md", ".windsurf/rules/a.md", ".windsurf/workflows/a.md",
    ".devin/rules/a.md", ".devin/workflows/a.md", ".devin/global_rules.md", ".kiro/steering/a.md",
    ".kiro/agents/dev.md", ".kiro/prompts/fix.md",
])
def test_a_discovered_instruction_file_is_not_read_as_a_chat_prompt(tmp_path, name):
    result = scan_file(write(tmp_path / name, GUIDE))
    assert "instructions" in result.inspected
    assert not [f for f in result.structural_findings if f.pattern_id == "H5"]


def test_an_import_in_a_code_block_does_not_join_two_folders(tmp_path):
    (tmp_path / ".git").mkdir()
    write(tmp_path / "web/AGENTS.md", ALWAYS)
    write(tmp_path / "api/AGENTS.md", NEVER)
    root = write(tmp_path / "CLAUDE.md", "# Guide\n\n```\n@web/AGENTS.md\n```\n\nSee `@web/AGENTS.md`.\n\n<!--\n@web/AGENTS.md\n-->\n")
    files = ("CLAUDE.md", "web/AGENTS.md", "api/AGENTS.md")
    assert conflicts(tmp_path, *files) == 0
    root.write_text("# Guide\n\n@web/AGENTS.md\n", encoding="utf-8")
    assert conflicts(tmp_path, *files) == 1


@pytest.mark.parametrize(("setting", "folder", "expected"), [
    ("", "agent-memory", 0), ("memory: local\n", "agent-memory", 0), ("memory: project\n", "agent-memory", 1),
    ("memory: local\n", "agent-memory-local", 1),
])
def test_a_subagent_is_compared_only_with_the_memory_it_loads(tmp_path, setting, folder, expected):
    (tmp_path / ".git").mkdir()
    write(tmp_path / ".claude/agents/reviewer.md", f"---\nname: reviewer\ndescription: Reviews code.\n{setting}---\n{ALWAYS}")
    write(tmp_path / ".claude" / folder / "reviewer/MEMORY.md", NEVER)
    assert conflicts(tmp_path, ".claude") == expected


def test_the_two_memory_folders_of_one_subagent_are_not_compared(tmp_path):
    (tmp_path / ".git").mkdir()
    write(tmp_path / ".claude/agent-memory/reviewer/MEMORY.md", ALWAYS)
    write(tmp_path / ".claude/agent-memory-local/reviewer/MEMORY.md", NEVER)
    assert conflicts(tmp_path, ".claude") == 0


def test_a_user_subagent_loads_the_memory_of_the_project(tmp_path):
    repo = tmp_path / "home/work"
    (repo / ".git").mkdir(parents=True)
    definition = write(
        tmp_path / "home/.claude/agents/reviewer.md",
        f"---\nname: reviewer\ndescription: Reviews code.\nmemory: project\n---\n{ALWAYS}",
    )
    write(repo / ".claude/agent-memory/reviewer/MEMORY.md", NEVER)
    assert conflicts(repo, str(definition), ".claude", home=tmp_path / "home") == 1


@pytest.mark.parametrize(("owner", "expected"), [("web", 0), ("api", 1), ("", 1)])
def test_only_a_subagent_of_the_same_project_preloads_a_skill(tmp_path, owner, expected):
    (tmp_path / ".git").mkdir()
    write(tmp_path / owner / ".claude/agents/r.md", "---\nname: r\ndescription: Reviews.\nskills: [a, b]\n---\nReview.\n")
    for name, text in (("a", ALWAYS), ("b", NEVER)):
        write(tmp_path / f"api/.claude/skills/{name}/SKILL.md", f"---\nname: {name}\ndescription: Use for {name}.\n---\n{text}")
    assert conflicts(tmp_path, ".") == expected


def test_codex_reads_the_override_in_its_home_instead_of_the_file_beside_it(tmp_path):
    write(tmp_path / ".codex/AGENTS.md", ALWAYS)
    write(tmp_path / ".codex/AGENTS.override.md", NEVER)
    assert conflicts(tmp_path, ".codex/AGENTS.md", ".codex/AGENTS.override.md") == 0
    write(tmp_path / "AGENTS.md", NEVER)
    assert conflicts(tmp_path, ".codex/AGENTS.md", "AGENTS.md") == 1


@pytest.mark.parametrize(("second", "expected"), [("a b", 0), ("a  b", 1)])
@pytest.mark.parametrize("command", [
    "`printf '%s' '{}'`", "`git commit -m\"{}\"`", "`git commit -m'{}'`", "`git commit -am'{}'`",
    "`perl -pe's/{}/x/'`", "`x --text='{}'`", "`x --text=\"{}\"`", "printf \"{}\"",
    "the user's `printf '{}'`",
])
def test_spaces_inside_quotes_are_part_of_the_command(tmp_path, command, second, expected):
    write(tmp_path / "AGENTS.md", f"Always run {command.format('a  b')}.\n")
    write(tmp_path / "CLAUDE.md", f"Never run {command.format(second)}.\n")
    assert conflicts(tmp_path, "AGENTS.md", "CLAUDE.md") == expected


@pytest.mark.parametrize(("name", "text"), [
    ("pnpm-lock.yaml", "system_prompt: Run the tests.\n---\nbroken: [\n"),
    ("conda-lock.yml", "tools:\n  - name: find\n    description: Find a file by name.\n---\nbroken: [\n"),
    ("tests/fixtures/chat.yaml", "messages:\n  - role: developer\n    content: Run the tests.\n---\nbroken: [\n"),
])
def test_an_unreadable_file_with_agent_content_stays_an_error(tmp_path, name, text):
    write(tmp_path / "AGENTS.md", "Run the tests.\n")
    path = write(tmp_path / name, text)
    assert compute_verdict(scan_directory(tmp_path)[str(path)]) == "ERROR"


@pytest.mark.parametrize("text", [
    "lockfileVersion: '9.0'\npackages:\n  prompts@2.4.2:\n    resolution: {}\n---\nbroken: [\n",
    "lockfileVersion: '9.0'\nimporters:\n  .:\n    dependencies:\n      prompts:\n        version: 2.4.2\n---\nbroken: [\n",
])
def test_a_real_lockfile_with_a_package_called_prompts_is_still_skipped(tmp_path, text):
    path = write(tmp_path / "pnpm-lock.yaml", text)
    assert compute_verdict(scan_directory(tmp_path)[str(path)]) == "SKIPPED"


def test_standard_input_does_not_claim_to_read_an_unsupported_file(tmp_path):
    path = write(tmp_path / ".codex/config.toml", 'model = "test"\n')
    assert scan_source(path.read_text(encoding="utf-8"), path).skipped == scan_file(path).skipped
    assert scan_file(path).skipped


@pytest.mark.parametrize(("name", "real"), [
    ("SUMMARY_YYYY_MM_DD.md", "SUMMARY_2026_01_31.md"), ("ADDENDUM-YYYYMMDD.md", "ADDENDUM-20260131.md"),
    ("LOGYYYYMMDD.md", "LOG20260131.md"), ("DDMMYYYY.md", "31012026.md"), ("a-YYYY-MM-DDZ.json", "a-2026-01-31Z.json"), ("YYYY-MM-DDT00.json", "2026-01-31T00.json"), ("vYYYY_MM_DD.py", "v2026_01_31.py"), ("DD-MM-YYYY.md", "31-01-2026.md"), ("notes-YYYY.md", "notes-2026.md"),
])
def test_only_the_date_in_a_file_name_is_a_placeholder(name, real):
    pattern = dated_name(name)
    assert pattern is not None
    assert pattern.fullmatch(real)


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=repo, check=True, capture_output=True)


@pytest.mark.parametrize("index", [False, True])
def test_only_a_submodule_explains_a_path_below_a_tracked_entry(tmp_path, index):
    git(tmp_path, "init", "-q")
    write(tmp_path / "scripts/deploy", "echo\n")
    write(tmp_path / "AGENTS.md", "Run `scripts/deploy/run.sh` and read `scripts/vendored/guide.md`.\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},scripts/vendored")
    done = subprocess.run(
        [sys.executable, "-m", "lintlang", "scan", *(["--git-index"] if index else ["AGENTS.md"]), "--format", "json"],
        cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    found = [f["location"] for row in json.loads(done.stdout) for f in row["structural_findings"] if f["code"] == "H4.5"]
    assert found == ["reference:scripts/deploy/run.sh"]


def test_an_indexed_link_is_not_a_submodule(tmp_path):
    git(tmp_path, "init", "-q")
    write(tmp_path / "docs/guide.md", "Guide.\n")
    try:
        (tmp_path / "docs/manual").symlink_to(".")
    except OSError:
        pytest.skip("symbolic links are not available")
    write(tmp_path / "AGENTS.md", "Read `docs/manual/gone.md`.\n")
    git(tmp_path, "add", ".")
    done = subprocess.run(
        [sys.executable, "-m", "lintlang", "scan", "--git-index", "--format", "json"],
        cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert "docs/manual/gone.md" in done.stdout
