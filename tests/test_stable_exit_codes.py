"""What blocked in 1.0.0 still blocks, unless the file has nothing to do with agents."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.scanner import scan_directory

LOOP = "Retry forever until it passes.\n"
TWO_DOCUMENTS = "kind: Service\nport: 1\n---\nkind: Ingress\nport: 2\n"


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


# 1. Files that cannot be parsed

MANIFEST = "apiVersion: v1\nkind: {}\n"
MANIFESTS = MANIFEST.format("Service") + "---\n" + MANIFEST.format("Ingress")

MAY_BE_AGENT_FILES = [
    ("tools.yaml", "tools: ["),
    ("config.json", "{"),
    ("chat.prompt", b"caf\xe9"),
    ("notes.txt", b"You are caf\xe9"),
    ("data.yaml", "a: 1\n---\nb: 2\n"),
    ("deploy.yaml", TWO_DOCUMENTS),
    ("deploy.yaml", MANIFEST.format("Service") + "---\nkind: Ingress\n"),
    ("deploy.yaml", MANIFEST.format("Service") + "---\napiVersion: [\n"),
    ("deploy.yaml", MANIFEST.format("Service") + "---\n- kind\n- apiVersion\n"),
    ("deploy.yaml", "apiVersion: v1\nkind: [\n"),
    ("crew.yaml", "goal: Refund orders\nbackstory: Ten years in support\n---\ngoal: x\n"),
    ("request.yaml", "response_format: json\n---\nmodel: a\n"),
    ("my-pnpm-lock.yaml", "a: 1\n---\nb: 2\n"),
    ("fixtures/functions.json", '{"functions": ['),
    ("testdata/a.json", "{"),
    ("tests/a.json", "{"),
    ("fixtures/tests/a.json", "{"),
    ("mytests/fixtures/a.json", "{"),
    ("templates/setup.py", "def {{ name }}(:\n"),
    # The scanner understands these files. Their mistakes are findings, not noise.
    ("functions.yaml", "functions: [{name: 42}]\n"),
    ("tests/fixtures/functions.yaml", "functions: [{name: 42}]\n"),
    ("tests/fixtures/CLAUDE.md", b"caf\xe9"),
]
UNRELATED = [
    ("pnpm-lock.yaml", 'lockfileVersion: "9.0"\n---\nlockfileVersion: "9.0"\n'),
    ("web/package-lock.json", "{"),
    ("deploy.yaml", MANIFESTS),
    ("tests/fixtures/broken.json", '{"name": '),
    ("pkg/__tests__/a/testdata/b/broken.json", "["),
    ("spec/fixtures/latin1.md", b"caf\xe9"),
    ("test/fixtures/a.yaml", "a: ["),
]


@pytest.mark.parametrize(("name", "content"), MAY_BE_AGENT_FILES)
def test_a_broken_file_without_evidence_still_fails(workspace, capsys, name, content):
    write(workspace, name, content)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert (rc, rows[name]["verdict"]) == (1, "ERROR")
    assert scan(capsys, ".", "--write-baseline", "ack.json")[0] == 1
    assert not Path("ack.json").exists()


def test_a_fixture_folder_above_the_scan_is_not_evidence(workspace, capsys):
    write(workspace, "tests/fixtures/repo/AGENTS.md", "Run make.\n")
    write(workspace, "tests/fixtures/repo/a.json", "{")
    assert scan(capsys, "tests/fixtures/repo", "--fail-on", "fail")[0] == 1


@pytest.mark.parametrize(("name", "content"), UNRELATED)
def test_a_skip_names_its_evidence_in_every_format(workspace, capsys, name, content):
    write(workspace, name, content)
    rc, rows, err = scan(capsys, ".", "--fail-on", "review")
    assert (rc, rows[name]["verdict"]) == (0, "SKIPPED")
    assert "could not be parsed" in rows[name]["skipped"]
    assert name in err
    assert main(["scan", ".", "--fail-on", "review"]) == 0
    assert f"SKIPPED, could not parse: {name}" in capsys.readouterr().out
    assert main(["scan", ".", "--format", "sarif", "--fail-on", "review"]) == 0
    run = json.loads(capsys.readouterr().out)["runs"][0]["invocations"][0]
    assert run["executionSuccessful"] is True
    [note] = run["toolExecutionNotifications"]
    assert note["descriptor"]["id"] == "LL_SKIPPED_UNPARSEABLE"
    assert note["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == name
    assert scan(capsys, ".", "--write-baseline", "ack.json")[0] == 0


@pytest.mark.parametrize("fmt", ["json", "sarif", "gitlab", "markdown", "review"])
def test_the_skip_warning_uses_relative_paths(workspace, capsys, fmt):
    write(workspace, "pnpm-lock.yaml", TWO_DOCUMENTS)
    assert main(["scan", str(workspace), "--format", fmt]) == 0
    err = capsys.readouterr().err
    assert "pnpm-lock.yaml" in err
    assert str(workspace) not in err


# 2 and 3. Nothing inspected, and MCP servers


@pytest.mark.parametrize("roots", [(".mcp.json",), (".",), ("--discover", ".")])
def test_a_server_list_alone_keeps_the_released_exit_code(workspace, capsys, roots):
    (workspace / "AGENTS.md").unlink()
    write(workspace, ".mcp.json", '{"mcpServers": {"a": {"command": "x"}}}')
    rc, _, err = scan(capsys, *roots)
    assert rc == 1
    assert "Nothing was inspected" in err
    assert "--allow-uninspected" in err
    assert scan(capsys, *roots, "--allow-uninspected")[0] == 0


def test_a_server_key_elsewhere_does_not_make_a_server_file(workspace, capsys):
    write(workspace, "deploy.yaml", "mcpServers: {}\n")
    assert "MCP" not in scan(capsys, ".")[1]["deploy.yaml"]["skipped"]


SERVERS = {
    "no-type": ('{"mcpServers": {"a": {"command": "x"}, "b": {"url": "https://x.invalid"}}}', "'b'"),
    "not-an-object": ('{"mcpServers": {"a": "npx"}}', "'a'"),
    "comment": ('{// c\n"mcpServers": {"a": {"command": "x"}}}', "strict JSON"),
    "comma": ('{"mcpServers": {"a": {"command": "x"},}}', "strict JSON"),
    "nan": ('{"mcpServers": {"a": {"command": "x", "y": NaN}}}', "strict JSON"),
}


@pytest.mark.parametrize(("content", "expected"), SERVERS.values(), ids=SERVERS)
@pytest.mark.parametrize("roots", [(".",), ("AGENTS.md", ".mcp.json")])
@pytest.mark.parametrize("gate", [(), ("--fail-on", "fail"), ("--fail-on", "review")])
def test_a_server_that_will_not_start_is_a_note(workspace, capsys, content, expected, roots, gate):
    write(workspace, ".mcp.json", content)
    rc, rows, _ = scan(capsys, *roots, *gate)
    assert rc == 0
    assert rows[".mcp.json"]["input_error"] is None
    assert any(expected in note for note in rows[".mcp.json"]["not_inspected"])


# 4. The Python interface


def test_an_explicit_extension_filter_is_respected(workspace):
    write(workspace, ".claude/rules/a.md")
    write(workspace, ".cursorrules")
    write(workspace, "a.py", "x = 1\n")
    assert [Path(key).name for key in scan_directory(workspace, extensions=(".py",))] == ["a.py"]


@pytest.mark.parametrize("name", ["agent.py", "fixtures/agent.py"])
@pytest.mark.parametrize("error", [RuntimeError, ValueError, UnicodeError])
def test_a_fault_in_a_check_is_an_error(workspace, monkeypatch, name, error):
    from lintlang import scanner

    write(workspace, name, 'PROMPT = "You are a helpful assistant that answers questions about orders."\n')

    def broken(config, patterns=None):
        raise error("detector fault")

    monkeypatch.setitem(scanner.PATTERNS["H2"], "detect", broken)
    row = next(r for key, r in scan_directory(workspace).items() if key.endswith("agent.py"))
    assert row.input_error and "detector fault" in row.input_error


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
