"""A server list has no tool text to inspect. A problem in one is a note, never a failure."""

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

VALID_MCP = {
    "command": '{"mcpServers": {"a": {"command": "npx", "args": ["-y", "x"], "env": {"K": "${K}"}}}}',
    "url": '{"mcpServers": {"a": {"type": "http", "url": "https://example.com/mcp"}}}',
    "empty": '{"mcpServers": {}}',
    "described-server": '{"mcpServers": {"a": {"name": "a", "description": "Local", "command": "x"}}}',
    "allowlist": '{"mcpServers": {"a": {"command": "x", "tools": ["*"]}}}',
}

OTHER_HOST_MCP = {
    "cursor-url": '{"mcpServers": {"a": {"url": "https://example.com/mcp"}}}',
    "vscode": '{"inputs": [{"id": "k", "type": "promptString", "description": "Key"}], "servers": {"a": {"command": "x"}}}',
}

INVALID_MCP = {
    "syntax": "{",
    "array": '{"mcpServers": []}',
    "string-server": '{"mcpServers": {"a": "npx"}}',
    "no-transport": '{"mcpServers": {"a": {}}}',
    "empty-command": '{"mcpServers": {"a": {"command": " "}}}',
    "bad-args": '{"mcpServers": {"a": {"command": "x", "args": "-y"}}}',
    "bad-env": '{"mcpServers": {"a": {"command": "x", "env": []}}}',
    "one-bad": '{"mcpServers": {"a": {"command": "x"}, "b": {"command": 3}}}',
    "no-servers": "{}",
    "url-without-type": '{"mcpServers": {"a": {"url": "https://example.invalid/mcp"}}}',
    "nan": '{"mcpServers": {"a": {"command": "x", "extra": NaN}}}',
    "infinity": '{"mcpServers": {"a": {"command": "x", "extra": -Infinity}}}',
    "vscode-key": '{"servers": {"a": {"command": "x"}}}',
    "unknown-type": '{"mcpServers": {"a": {"type": "HTTP", "url": "https://example.com"}}}',
    "null-type": '{"mcpServers": {"a": {"type": null, "command": "x"}}}',
    "http-without-url": '{"mcpServers": {"a": {"type": "http", "command": "x"}}}',
    "stdio-without-command": '{"mcpServers": {"a": {"type": "stdio", "url": "https://example.com"}}}',
    "null-args": '{"mcpServers": {"a": {"command": "x", "args": null}}}',
    "number-in-env": '{"mcpServers": {"a": {"command": "x", "env": {"PORT": 1}}}}',
    "number-in-headers": '{"mcpServers": {"a": {"type": "sse", "url": "https://example.com", "headers": {"A": 1}}}}',
    "text-timeout": '{"mcpServers": {"a": {"command": "x", "timeout": "5"}}}',
    "unreadable-tools": '{"mcpServers": {"a": {"command": "x", "tools": [3]}}}',
}


@pytest.mark.parametrize(("name", "content"), [
    *(pytest.param(name, content, id=f"{name}-{key}") for name in (".mcp.json", "mcp.json") for key, content in VALID_MCP.items()),
    *(pytest.param("mcp.json", content, id=key) for key, content in OTHER_HOST_MCP.items()),
])
def test_valid_mcp_server_config_alone_keeps_the_nothing_inspected_exit_code(workspace, capsys, name, content):
    (workspace / "AGENTS.md").unlink()
    write(workspace, name, content)
    for args in ((name,), (".",), ("--discover", "."), (name, "--fail-on", "review")):
        rc, _, err = scan(capsys, *args)
        assert rc == 1, args
        assert "Nothing was inspected" in err and "--allow-uninspected" in err
        rc, rows, _ = scan(capsys, *args, "--allow-uninspected")
        assert rc == 0
        assert rows[name]["verdict"] == "SKIPPED"
        assert "MCP server" in rows[name]["skipped"]


@pytest.mark.parametrize("content", INVALID_MCP.values(), ids=INVALID_MCP)
def test_malformed_mcp_config_is_an_error(workspace, capsys, content):
    write(workspace, ".mcp.json", content)
    assert scan(capsys, ".mcp.json")[0] == 1


def test_server_config_with_tool_definitions_is_still_inspected(workspace, capsys):
    # Kept as JSON text, like the other files here. As a Python literal it was
    # an undescribed tool definition when this test module itself was scanned.
    write(workspace, ".mcp.json", (
        '{"mcpServers": {"a": {"command": "x", "tools": [{"name": "t", "description": "", "inputSchema": {}}]}}}'
    ))
    rc, rows, _ = scan(capsys, ".mcp.json", "--fail-on", "fail")
    assert rc == 1
    assert rows[".mcp.json"]["verdict"] == "FAIL"


def test_server_config_does_not_excuse_other_uninspected_inputs(workspace, capsys):
    write(workspace, ".mcp.json", VALID_MCP["command"])
    write(workspace, "package.json", '{"name": "x"}')
    assert scan(capsys, ".mcp.json", "package.json")[0] == 1


def test_generic_servers_map_is_not_an_mcp_config(workspace, capsys):
    write(workspace, "deploy.yaml", "servers:\n  a:\n    url: https://example.com\n")
    assert scan(capsys, "deploy.yaml")[0] == 1


def test_server_config_alone_cannot_create_a_baseline(workspace, capsys):
    write(workspace, ".mcp.json", VALID_MCP["command"])
    assert scan(capsys, ".mcp.json", "--write-baseline", "ack.json")[0] == 1
    assert not Path("ack.json").exists()


@pytest.mark.parametrize("fmt", ["terminal", "sarif", "gitlab", "review"])
def test_server_config_alone_in_every_format(workspace, capsys, fmt):
    write(workspace, ".mcp.json", VALID_MCP["command"])
    assert main(["scan", ".mcp.json", "--format", fmt]) == 1
    assert main(["scan", ".mcp.json", "--format", fmt, "--allow-uninspected"]) == 0
    assert "Traceback" not in capsys.readouterr().err


def test_workspace_holding_only_a_server_config(workspace, capsys):
    write(workspace, "a/AGENTS.md", GOOD)
    write(workspace, "b/.mcp.json", VALID_MCP["command"])
    assert scan(capsys, "--independent-roots", "a", "b", "--fail-on", "review", "--allow-uninspected")[0] == 0


@pytest.mark.parametrize("content", [
    '{"mcpServers": {"a": {"command": "npx",}}}', '{\n  // local\n  "mcpServers": {"a": {"command": "npx"}}\n}',
])
def test_claude_code_needs_strict_json_and_vs_code_does_not(workspace, capsys, content):
    write(workspace, ".mcp.json", content)
    for mode in (("--discover", "."), (".",), ("AGENTS.md", ".mcp.json")):
        rc, rows, _ = scan(capsys, *mode, "--fail-on", "fail")
        assert rc == 0
        assert "it is not strict JSON" in rows[".mcp.json"]["skipped"]
    write(workspace, ".vscode/mcp.json", content.replace("mcpServers", "servers"))
    assert "strict JSON" not in scan(capsys, ".vscode/mcp.json")[1][".vscode/mcp.json"]["skipped"]


def test_empty_server_list_is_valid_and_named_as_empty(workspace, capsys):
    # Claude Code loads the file without a warning and starts no server.
    write(workspace, ".mcp.json", VALID_MCP["empty"])
    for args in (("AGENTS.md", ".mcp.json"), (".",)):
        rc, rows, _ = scan(capsys, *args, "--fail-on", "fail")
        assert rc == 0
        assert "its server list is empty" in rows[".mcp.json"]["skipped"]


def test_server_that_claude_code_would_skip_is_named(workspace, capsys):
    write(workspace, ".mcp.json", INVALID_MCP["url-without-type"])
    _, rows, _ = scan(capsys, ".")
    assert """server 'a' has a "url" but no "type\"""" in rows[".mcp.json"]["skipped"]


def test_not_a_number_is_not_strict_json(workspace, capsys):
    write(workspace, ".mcp.json", INVALID_MCP["nan"])
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 0
    assert "it is not strict JSON, because it holds NaN" in rows[".mcp.json"]["skipped"]


@pytest.mark.parametrize("content", [c for k, c in INVALID_MCP.items() if '"mcpServers"' in c and k != "unreadable-tools"])
def test_an_invalid_server_is_named_and_does_not_fail_other_files(workspace, capsys, content):
    write(workspace, ".mcp.json", content)
    for roots in ((".",), ("--discover", "."), ("AGENTS.md", ".mcp.json")):
        rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
        assert rc == 0, roots
        assert rows[".mcp.json"]["verdict"] == "SKIPPED"
        assert "Claude Code cannot use this MCP server configuration" in rows[".mcp.json"]["skipped"]


@pytest.mark.parametrize("roots", [(".",), ("--discover", "."), (".mcp.json",)])
def test_other_content_does_not_hide_an_invalid_server(workspace, capsys, roots):
    write(workspace, ".mcp.json", '{"mcpServers": {"a": {}}, "system_prompt": "Run tests."}')
    rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
    assert rc == 0
    assert rows[".mcp.json"]["verdict"] == "PASS"
    assert "server 'a' needs a \"command\"" in " ".join(rows[".mcp.json"]["not_inspected"])


def test_other_content_without_a_server_list_is_still_inspected(workspace, capsys):
    write(workspace, ".mcp.json", '{"system_prompt": "Run the tests before you push."}')
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 0
    assert rows[".mcp.json"]["verdict"] == "PASS"


@pytest.mark.parametrize("content", ["{}", INVALID_MCP["vscode-key"]])
def test_a_file_that_declares_no_mcp_servers_does_not_fail_other_files(workspace, capsys, content):
    write(workspace, ".mcp.json", content)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 0
    assert rows[".mcp.json"]["verdict"] == "SKIPPED"
    assert 'no "mcpServers" object' in rows[".mcp.json"]["skipped"]


@pytest.mark.parametrize(("folders", "expected"), [
    ([".codex-plugin"], False), ([".codex-plugin", ".claude-plugin"], True), ([".claude-plugin"], True),
])
def test_a_codex_plugin_is_not_held_to_claude_code_rules(workspace, capsys, folders, expected):
    # Codex reads a url without a type. https://developers.openai.com/codex/plugins/build
    write(workspace, "plugin/.mcp.json", INVALID_MCP["url-without-type"])
    for folder in folders:
        write(workspace, f"plugin/{folder}/plugin.json", '{"name": "a"}')
    for roots in ((".",), ("--discover", ".")):
        rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
        assert rc == 0, roots
        assert ("Claude Code cannot use" in rows["plugin/.mcp.json"]["skipped"]) is expected
