"""A repository gate fails on broken agent files, not on unrelated ones."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main

GOOD = "# Rules\n\nRun `make test` before you push.\n"
TWO_DOCUMENTS = '---\nlockfileVersion: "9.0"\n---\nlockfileVersion: "9.0"\n'


def write(root: Path, name: str, content: str | bytes) -> Path:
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
    write(tmp_path, "AGENTS.md", GOOD)
    return tmp_path

AGENT_FILES = [
    ("agent.yaml", TWO_DOCUMENTS),
    ("packages/a/agent.json", "{"),
    (".mcp.json", "{"),
    ("packages/a/CLAUDE.md", b"caf\xe9"),
    ("skills/a/SKILL.md", "---\nname: a\ndescription: [\n---\nBody.\n"),
    (".github/agents/a.md", "---\nname: a\ndescription: [\n---\nBody.\n"),
    (".github/copilot-instructions.md", b"caf\xe9"),
    (".cursor/rules/a.mdc", b"caf\xe9"),
    (".claude/rules/a.md", b"caf\xe9"),
    (".claude/commands/team/a.md", b"caf\xe9"),
    (".claude/agents/team/a.md", b"caf\xe9"),
    (".claude/settings.json", "{"),
    (".claude/settings.local.json", "{"),
    ("packages/a/CLAUDE.local.md", b"caf\xe9"),
    (".cursorrules", b"caf\xe9"),
    (".cursor/agents/a.md", b"caf\xe9"),
    (".cursor/commands/a.md", b"caf\xe9"),
    (".cursor/hooks.json", "{"),
    (".codex/hooks.json", "{"),
    (".github/prompts/a.prompt.md", b"caf\xe9"),
    (".github/hooks/a.json", "{"),
    (".gemini/settings.json", "{"),
    (".gemini/agents/a.md", b"caf\xe9"),
    (".windsurf/rules/a.md", b"caf\xe9"),
    (".windsurf/workflows/a.md", b"caf\xe9"),
    (".devin/rules/a.md", b"caf\xe9"),
    (".kiro/steering/a.md", b"caf\xe9"),
    (".kiro/agents/a.json", "{"),
    (".kiro/prompts/a.md", b"caf\xe9"),
    (".kiro/agents/a.md", b"caf\xe9"),
    (".kiro/hooks/a.json", "{"),
]


@pytest.mark.parametrize(("name", "content"), AGENT_FILES)
@pytest.mark.parametrize("mode", [(".",), ("--discover", ".")])
def test_broken_agent_file_fails_the_gate_and_the_baseline(workspace, capsys, name, content, mode):
    write(workspace, name, content)
    rc, rows, _ = scan(capsys, *mode, "--fail-on", "fail")
    assert rc == 1
    assert rows[name]["verdict"] == "ERROR"
    assert scan(capsys, *mode, "--write-baseline", "ack.json")[0] == 1
    assert not Path("ack.json").exists()


def test_agent_layout_is_recognized_from_inside_it(workspace, monkeypatch, capsys):
    write(workspace, ".claude/agents/a.md", b"caf\xe9")
    write(workspace, ".claude/agents/b.md", "Review the change.\n")
    monkeypatch.chdir(workspace / ".claude" / "agents")
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 1
    assert rows["a.md"]["verdict"] == "ERROR"


def test_also_discovered_name_stays_an_error(workspace, capsys):
    write(workspace, "SOUL.txt", b"caf\xe9")
    rc, rows, _ = scan(capsys, "--discover", ".", "--also-discover", "SOUL.txt", "--fail-on", "fail")
    assert rc == 1
    assert rows["SOUL.txt"]["verdict"] == "ERROR"
    # A directory scan of the same tree cannot hide the discovery error.
    rc, rows, _ = scan(capsys, ".", "--discover", ".", "--also-discover", "SOUL.txt", "--fail-on", "fail")
    assert rc == 1
    assert rows["SOUL.txt"]["verdict"] == "ERROR"


@pytest.mark.parametrize(("name", "content"), AGENT_FILES)
def test_discovery_selects_every_file_the_directory_scan_protects(workspace, capsys, name, content):
    write(workspace, name, content)
    for roots in (("--discover", "."), ("--discover", name.split("/")[0])) if "/" in name else (("--discover", "."),):
        rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
        assert rc == 1, roots
        assert rows[name]["verdict"] == "ERROR"


LOOP = "Retry forever until it passes.\n"
SUBAGENT = f"---\nname: a\ndescription: Reviews code changes for security problems.\n---\n{LOOP}"


@pytest.mark.parametrize(("name", "content"), [
    (".claude/agents/security-review.md", SUBAGENT),
    (".claude/agents/build/review.md", SUBAGENT),
    (".claude/agents/venv/review.md", SUBAGENT),
    (".claude/agents/README.md", SUBAGENT),
    (".claude/rules/dist/a.md", LOOP),
    (".claude/rules/license.md", LOOP),
    (".claude/commands/build/security.md", LOOP),
    (".claude/skills/build/SKILL.md", SUBAGENT),
    (".agents/skills/dist/SKILL.md", SUBAGENT),
    ("skills/build/SKILL.md", SUBAGENT),
    (".cursor/rules/build/security.mdc", LOOP),
    (".github/prompts/build/security.prompt.md", LOOP),
    (".github/instructions/build/security.instructions.md", LOOP),
    (".windsurf/rules/dist/readme.md", LOOP),
    (".github/agents/build/security.md", SUBAGENT),
])
def test_ordinary_names_do_not_hide_a_file_an_agent_loads(workspace, capsys, name, content):
    write(workspace, name, content)
    for roots in ((".",), ("--discover", ".")):
        rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
        assert rc == 1, roots
        assert rows[name]["verdict"] == "FAIL"


@pytest.mark.parametrize("name", [
    "build/AGENTS.md", "skills/build/output.md", "node_modules/a/AGENTS.md", ".claude/skills/a/node_modules/b/SKILL.md",
])
def test_build_output_and_dependencies_stay_out(workspace, capsys, name):
    write(workspace, name, SUBAGENT)
    for roots in ((".",), ("--discover", ".")):
        assert name not in scan(capsys, *roots)[1]


def test_virtual_environment_inside_a_skill_stays_out(workspace, capsys):
    write(workspace, ".claude/skills/a/venv/pyvenv.cfg", "")
    write(workspace, ".claude/skills/a/venv/lib/SKILL.md", SUBAGENT)
    for roots in ((".",), ("--discover", ".")):
        assert list(scan(capsys, *roots)[1]) == ["AGENTS.md"]


def test_readme_beside_subagents_is_documentation(workspace, capsys):
    write(workspace, ".claude/agents/README.md", LOOP)
    for roots in ((".",), ("--discover", ".")):
        assert ".claude/agents/README.md" not in scan(capsys, *roots)[1]


@pytest.mark.parametrize("name", [".codex/agents/a.toml", ".gemini/commands/team/a.toml"])
def test_toml_agent_file_is_reported_as_unread(workspace, capsys, name):
    write(workspace, name, 'prompt = "Retry forever until it passes."\n')
    for roots in ((".",), ("--discover", ".")):
        rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
        assert rc == 0
        assert rows[name]["verdict"] == "SKIPPED"
        assert "does not read TOML" in rows[name]["skipped"]


def test_documentation_left_out_for_its_name_is_counted(workspace, capsys):
    names = ["README.md", "LICENSE.md", "SECURITY.md", "docs/readme-fr.md"]
    for name in names:
        write(workspace, name, "# Notes\n")
    assert main(["scan", "."]) == 0
    assert "named as documentation (4)" in capsys.readouterr().out
    assert main(["scan", ".", "--show-all"]) == 0
    out = capsys.readouterr().out
    assert all(Path(name).name in out for name in names)
    assert main(["scan", ".", "README.md", "--show-all"]) == 0
    assert "named as documentation (3)" in capsys.readouterr().out


PRUNED = ["build", "node_modules", "pkg/dist", ".claude/skills/a/node_modules", "x.egg-info"]


@pytest.mark.parametrize("roots", [(".",), ("--discover", "."), (".", "--discover", ".")])
def test_show_all_names_every_folder_that_was_not_opened(workspace, capsys, roots):
    for folder in PRUNED:
        write(workspace, f"{folder}/inner/AGENTS.md", GOOD)
    write(workspace, ".claude/rules/build/a.md", GOOD)
    write(workspace, "charts/dist/AGENTS.md", GOOD)
    assert main(["scan", *roots, "--show-all", "--exclude", "charts/"]) == 0
    line = next(line for line in capsys.readouterr().out.splitlines() if "Folders not opened" in line)
    label, names = line.split(": ")
    assert label.endswith("(5)")
    assert sorted(Path(name).as_posix() for name in names.split(", ")) == sorted(PRUNED)


@pytest.mark.parametrize("roots", [(".",), ("--discover", ".")])
def test_a_scan_that_inspected_nothing_names_the_folders_it_did_not_open(tmp_path, capsys, roots):
    (tmp_path / "AGENTS.md").unlink()
    write(tmp_path, "build/AGENTS.md", GOOD)
    assert main(["scan", *roots, "--show-all"]) == 1
    assert "Folders not opened (1): build" in capsys.readouterr().err
    write(tmp_path, ".codex/agents/a.toml", 'name = "a"\n')
    assert main(["scan", *roots, "--show-all", "--write-baseline", "b.json"]) == 1
    assert "Folders not opened (1): build" in capsys.readouterr().err
