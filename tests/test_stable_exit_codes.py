"""What blocked in 1.0.0 still blocks, unless the file has nothing to do with agents."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.scanner import scan_directory

LOOP = "Retry forever until it passes.\n"


def write(root: Path, name: str, content: str | bytes = "x\n") -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def scan(capsys, *args):
    rc = main(["scan", *args, "--format", "json"])
    captured = capsys.readouterr()
    return rc, {Path(row["file"]).as_posix(): row for row in json.loads(captured.out)}, captured.err


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    write(tmp_path, "AGENTS.md", "# Rules\n\nRun `make test` before you push.\n")
    return tmp_path


# 4. The Python interface


def test_an_explicit_extension_filter_is_respected(workspace):
    write(workspace, ".claude/rules/a.md")
    write(workspace, ".cursorrules")
    write(workspace, "a.py", "x = 1\n")
    assert [Path(key).name for key in scan_directory(workspace, extensions=(".py",))] == ["a.py"]


# 6. What a host loads


def test_windsurf_rules_are_scanned_with_the_directory(workspace, capsys):
    write(workspace, ".windsurfrules", LOOP)
    for roots in ((".",), ("--discover", ".")):
        rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
        assert (rc, rows[".windsurfrules"]["verdict"]) == (1, "FAIL")


@pytest.mark.parametrize("name", [
    ".gemini/system.md", ".claude/output-styles/a.md", ".claude/agent-memory/a/MEMORY.md",
    ".claude/agent-memory-local/a/MEMORY.md", ".windsurf/global_rules.md",
])
def test_a_file_that_may_not_load_does_not_block_discovery(workspace, capsys, name):
    write(workspace, ".devin/global_rules.md", "Run make.\n")
    write(workspace, name, LOOP)
    rc, rows, _ = scan(capsys, "--discover", ".", "--fail-on", "fail")
    assert rc == 0
    assert name not in rows
    # A directory scan reads all Markdown, as in 1.0.0.
    assert scan(capsys, ".", "--fail-on", "fail")[0] == 1


def test_a_host_folder_is_a_whole_path_component(workspace, capsys):
    write(workspace, "demo.windsurf/global_rules.md", LOOP)
    assert scan(capsys, "--discover", ".", "--fail-on", "fail")[0] == 0


@pytest.mark.parametrize("name", [".claude/settings.json", ".codex/config.toml"])
def test_settings_alone_keep_allow_empty(workspace, monkeypatch, capsys, name):
    write(workspace, f"a/{name}", "" if name.endswith("toml") else '{"permissions": {}}')
    write(workspace, "b/README.md")
    monkeypatch.chdir(workspace / "a")
    for args in (["--discover", "."], ["--independent-roots", ".", "../b"]):
        assert main(["scan", *args, "--allow-empty"]) == 0, args
        assert main(["scan", *args]) == 1, args
    # 1.0.0 read the settings, and not TOML, when it scanned the folder.
    assert main(["scan", ".", "--allow-empty"]) == int(name.endswith("json"))
    assert main(["scan", "--discover", ".", name, "--allow-empty"]) == 1
    capsys.readouterr()


def test_an_inspected_agent_file_still_counts_with_allow_empty(workspace, monkeypatch, capsys):
    write(workspace, "a/.kiro/agents/a.json", '{"name": "a", "prompt": "Review the change and list each problem."}')
    write(workspace, "a/agent.json", "{}")
    write(workspace, "b/README.md")
    monkeypatch.chdir(workspace / "a")
    for args in (["--discover", "."], ["--independent-roots", ".", "../b"]):
        assert main(["scan", *args, "--allow-empty"]) == 0, args
    capsys.readouterr()


def test_the_older_global_rules_load_when_the_newer_are_absent(workspace, capsys):
    write(workspace, ".windsurf/global_rules.md", LOOP)
    assert scan(capsys, "--discover", ".", "--fail-on", "fail")[0] == 1
