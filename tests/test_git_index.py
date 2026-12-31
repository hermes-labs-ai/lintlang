"""Scan the complete staged instruction set independently of the working tree."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from lintlang.cli import main

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="requires Git")
ASK = "Always ask before sending email."
NEVER = "Never ask before sending email."
RULE = "Always escalate billing disputes to support."


def _git(*args, data=None):
    return subprocess.run(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", *args],
        input=data, check=True, capture_output=True, timeout=10,
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch, isolated_git):
    root = tmp_path / "sample project"
    root.mkdir()
    monkeypatch.chdir(root)
    _git("init", "--quiet", "--template=")
    return root


def _write(name, text):
    path = Path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")


def _scan(capsys, *args, expected=0):
    assert main(["scan", "--git-index", "--format", "json", *args]) == expected
    return json.loads(capsys.readouterr().out)


def _snapshot(root):
    # Include the index, refs and object database as well as working files.
    return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()}


def test_staged_conflict_with_unchanged_peer_survives_unstaged_repair(repo, capsys):
    _write("AGENTS.md", ASK)
    _write("team rules/CLAUDE.md", ASK)
    _git("add", ".")
    _git("commit", "-qm", "Matching instructions")
    _write("team rules/CLAUDE.md", NEVER)
    _git("add", "team rules/CLAUDE.md")
    _write("team rules/CLAUDE.md", ASK)
    assert _git("diff", "--cached", "--name-only") == b"team rules/CLAUDE.md"

    before = _snapshot(repo)
    rows = _scan(capsys, "--orchestration", "--fail-on", "review", expected=1)
    assert _snapshot(repo) == before
    assert sorted(Path(row["file"]).as_posix() for row in rows) == ["AGENTS.md", "team rules/CLAUDE.md"]
    [finding] = [finding for row in rows for finding in row["structural_findings"]]
    assert finding["code"] == "O1"
    assert ASK in finding["evidence"] and NEVER in finding["evidence"]
    assert str(repo) not in finding["location"]


def test_index_selection_honors_staged_ignore_and_extra_names(repo, capsys):
    _write("AGENTS.md", ASK)
    _write("nested/TOOLS.md", RULE)
    _write("vendor/CLAUDE.md", NEVER)
    _write("docs/AGENTS.md", NEVER)
    _write(".lintlangignore", "vendor/**")
    Path("README.md").write_bytes(b"\xff")
    _git("add", ".")
    _write(".lintlangignore", "nested/**")
    _write("AGENTS.md", RULE)
    _write("GEMINI.md", RULE)
    Path("nested/TOOLS.md").unlink()

    args = ("--require-directive", RULE, "--fail-on", "review", "--exclude", "docs/**")
    [missing] = _scan(capsys, *args, expected=1)
    assert missing["file"] == "AGENTS.md"
    assert [f["code"] for f in missing["structural_findings"]] == ["O4"]
    covered = _scan(capsys, "--also-discover", "TOOLS.md", *args)
    assert sorted(Path(row["file"]).as_posix() for row in covered) == ["AGENTS.md", "nested/TOOLS.md"]
    assert all(row["verdict"] == "PASS" for row in covered)
    assert not Path("nested/TOOLS.md").exists()


def test_intent_to_add_and_staged_instruction_symlinks_are_not_documents(repo, capsys):
    _write("AGENTS.md", ASK)
    _git("add", "AGENTS.md")
    _write("GEMINI.md", NEVER)
    _git("add", "-N", "GEMINI.md")
    # Use an index entry so this also works without Windows symlink privileges.
    _write("other.md", NEVER)
    target = _git("hash-object", "-w", "--stdin", data=b"other.md").decode()
    _git("update-index", "--add", "--cacheinfo", f"120000,{target},CLAUDE.md")
    before = _snapshot(repo)
    [row] = _scan(capsys, "--orchestration")
    assert row["file"] == "AGENTS.md" and row["verdict"] == "PASS"
    assert _snapshot(repo) == before


def test_staged_ignore_symlink_is_an_input_error(repo):
    _write("AGENTS.md", ASK)
    _git("add", "AGENTS.md")
    _write("ignore.txt", "vendor/**")
    target = _git("hash-object", "-w", "--stdin", data=b"ignore.txt").decode()
    _git("update-index", "--add", "--cacheinfo", f"120000,{target},.lintlangignore")
    before = _snapshot(repo)
    assert main(["scan", "--git-index", "--allow-empty"]) == 1
    assert _snapshot(repo) == before


def test_unmerged_entry_never_falls_back_to_working_file(repo):
    _write("AGENTS.md", ASK)
    _git("add", "AGENTS.md")
    _write("CLAUDE.md", ASK)
    ours = _git("hash-object", "-w", "--stdin", data=ASK.encode())
    theirs = _git("hash-object", "-w", "--stdin", data=NEVER.encode())
    entries = b"100644 " + ours + b" 2\tCLAUDE.md\n100644 " + theirs + b" 3\tCLAUDE.md\n"
    _git("update-index", "--index-info", data=entries)
    assert _git("ls-files", "--unmerged")
    before = _snapshot(repo)
    assert main(["scan", "--git-index", "--allow-empty"]) == 1
    assert _snapshot(repo) == before


@pytest.mark.parametrize("inside", [True, False])
def test_index_scan_requires_repository_root(repo, monkeypatch, inside):
    _write("AGENTS.md", ASK)
    _git("add", ".")
    folder = (repo if inside else repo.parent) / "other"
    folder.mkdir()
    monkeypatch.chdir(folder)
    assert main(["scan", "--git-index", "--allow-empty"]) == 1


@pytest.mark.parametrize("options", [
    ["AGENTS.md"], ["--discover"], ["--independent-roots", "."], ["--fix"],
    ["--baseline", "baseline.json"], ["--write-baseline", "baseline.json"],
])
def test_index_rejects_incompatible_inputs_without_writing(repo, options):
    _write("AGENTS.md", ASK)
    _git("add", ".")
    before = _snapshot(repo)
    assert main(["scan", "--git-index", *options]) == 2
    assert _snapshot(repo) == before


def test_references_use_indexed_names_even_for_non_instruction_files(repo, capsys):
    _write("nested/AGENTS.md", "Read `src/kept.ts`.\nRead `src/worker.ts`.")
    _write("src/kept.ts", "export const example = 1;")
    _write("src/worker.ts", "export const old = 2;")
    _git("add", ".")
    _git("rm", "--cached", "-q", "src/worker.ts")
    Path("src/kept.ts").unlink()

    [row] = _scan(capsys)
    [finding] = row["structural_findings"]
    assert finding["code"] == "H4.5"
    assert finding["location"] == "reference:src/worker.ts"


@pytest.mark.parametrize("name", [
    ".claude/settings.json", ".codex/hooks.json", ".github/hooks/a.json", "packages/a/.kiro/agents/a.json",
])
def test_broken_settings_fail_in_the_index_as_in_discovery(repo, capsys, name):
    _write("AGENTS.md", RULE)
    _write(name, "{")
    _git("add", "--force", ".")
    assert main(["scan", "--discover", ".", "--fail-on", "fail"]) == 1
    capsys.readouterr()
    rows = {Path(row["file"]).as_posix(): row for row in _scan(capsys, "--fail-on", "fail", expected=1)}
    assert rows[name]["verdict"] == "ERROR"


def test_the_index_and_discovery_select_the_same_listed_files(repo, capsys):
    from lintlang._agent_paths import CONFIGURATION, INSTRUCTION_TEXT, SUBAGENTS, UNSUPPORTED

    listed = (*INSTRUCTION_TEXT, *SUBAGENTS, *CONFIGURATION, *UNSUPPORTED)
    names = [pattern.replace("**/", "team/").replace("*", "a") for pattern in listed]
    for name in names:
        front = "---\nname: a\ndescription: Reviews code changes for security problems.\n---\n"
        _write(name, "{}" if name.endswith(".json") else "" if name.endswith(".toml") else front + RULE)
    _git("add", "--force", ".")
    main(["scan", "--discover", ".", "--format", "json"])
    discovered = {row["file"] for row in json.loads(capsys.readouterr().out)}
    assert {Path(name).as_posix() for name in discovered} == set(names)
    assert {row["file"] for row in _scan(capsys)} == discovered


def test_a_staged_codex_plugin_keeps_its_own_server_rules(repo, capsys):
    _write("AGENTS.md", RULE)
    _write("plugin/.mcp.json", '{"mcpServers": {"a": {"url": "https://example.invalid"}}}')
    _write("plugin/.codex-plugin/plugin.json", '{"name": "a"}')
    _git("add", "--force", ".")
    rows = {Path(row["file"]).as_posix(): row for row in _scan(capsys, "--fail-on", "fail")}
    assert set(rows) == {"AGENTS.md", "plugin/.mcp.json"}
