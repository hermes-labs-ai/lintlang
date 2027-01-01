"""Which files an agent loads, and what a scan may skip or accept, in less common layouts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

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


LOADED = [
    "CLAUDE.local.md", ".claude/commands/fix.md", ".cursor/agents/dev.md", ".cursor/commands/fix.md",
    ".github/prompts/fix.prompt.md", ".gemini/agents/dev.md", ".windsurf/rules/a.md", ".windsurf/workflows/a.md",
    ".windsurf/global_rules.md", ".devin/rules/a.md", ".devin/workflows/a.md", ".devin/global_rules.md",
    ".kiro/steering/a.md", ".kiro/agents/dev.md", ".kiro/prompts/fix.md",
]
CHAT = "You are a customer support agent.\n\n"
# One text or more for each check that reads instruction text.
TEXTS = {
    "H2": CHAT + "Retry until successful.\n",
    "H2 loop": CHAT + "Loop until all tests pass.\n",
    "H4": CHAT + "Use the conversation history from all previous sessions.\nSummarize the ticket and explain the next step.\n" * 12,
    "H4 memory": CHAT + "Remember everything the user says.\n",
    "H5 order": GUIDE,
    "H5 negatives": CHAT + "".join(f"Do not use {word}.\n" for word in ("tables", "lists", "colors", "emoji", "bold")),
    "H5 vague": CHAT + "Be concise. Create the folder if needed.\n",
    "H6": CHAT + "Read the ticket and answer the customer.\n" * 20,
    "H6 version": CHAT + "Answer in JSON with the keys name and reason.\n" * 20,
    "H4.5": CHAT + "Read `docs/gone.md` first.\n",
}


@pytest.mark.parametrize("name", LOADED)
def test_an_agent_file_that_opens_like_a_chat_prompt_loses_only_two_h5_checks(tmp_path, name):
    write(tmp_path / "docs/a.md", "x\n")
    dropped = set()
    for text in TEXTS.values():
        plain = scan_file(write(tmp_path / "notes.md", text))
        loaded = scan_file(write(tmp_path / name, text))

        def rows(result):
            return [(f.code, f.severity, f.location, f.description, f.evidence, f.source_region) for f in result.structural_findings]

        gone = [row for row in rows(plain) if row not in rows(loaded)]
        assert [row for row in rows(plain) if row not in gone] == rows(loaded)
        assert {row[0] for row in gone} <= {"H5"}
        assert (loaded.inspected, loaded.notes, loaded.score) == (plain.inspected, plain.notes, plain.score)
        dropped.update(row[3].split(" has ")[0] + row[3].rsplit(" ", 2)[-1] for row in gone)
    assert len(dropped) == 2


def test_the_texts_above_reach_every_check(tmp_path):
    found = {
        finding.pattern_id for text in TEXTS.values()
        for finding in scan_file(write(tmp_path / "notes.md", text)).structural_findings
    }
    assert found == {"H2", "H4", "H5", "H6"}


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


@pytest.mark.parametrize("name", [
    "YYYY-MM-DD.md", "YYYY-MM-DDUTC.md", "YYYY-MM-DDReport.md", "YYYY-MM-DDZ.json", "YYYY-MM-DDTHHMM.json", "YYYYMMDD.md",
    "SUMMARY_YYYY_MM_DD.md", "LOGYYYYMMDD.md", "DD-MM-YYYY.md", "DDMMYYYY.md", "vYYYY_MM_DD.py", "notes-YYYY.md",
    "yyyy-mm-dd.md", "YY-MM-DD.md", "YYMMDD.md", "YY-MM-DDUTC.md", "MM-DD.md", "log_MMDD.md", "DD.MM.md", "YYYY/notes.md", "YYYY/MM/DD.md", "YYYY-Q1.md", "reportYYYYfinal.md",
])
def test_a_date_placeholder_stands_for_no_single_file(tmp_path, name):
    write(tmp_path / "docs/a.md", "x\n")
    path = write(tmp_path / "CLAUDE.md", f"Read `docs/{name}`.\n\n- docs/{name}\n\nSee [it](docs/{name}).\n\n@docs/{name}\n")
    assert scan_file(path).structural_findings == []


@pytest.mark.parametrize("name", [
    "SUMMARY.md", "ADDENDUM.md", "comm-ddl.md", "mm-dd.md", "2026-01-31.md", "HAMMER.md", "COMM_DDL.md", "DIMM_DDR4.md",
    "ADD_MMIO.md", "COMMAND.md", "ADDMM.md", "MMDDX.md",
])
def test_a_name_without_a_placeholder_is_still_checked(tmp_path, name):
    write(tmp_path / "docs/a.md", "x\n")
    path = write(tmp_path / "AGENTS.md", f"Read `docs/{name}`.\n")
    assert [f.code for f in scan_file(path).structural_findings] == ["H4.5"]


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
