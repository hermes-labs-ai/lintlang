"""Coverage failures must survive discovery, output and baseline creation."""

import json
import os
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.scanner import scan_directory


@pytest.fixture
def partial_tree(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("AGENTS.md").write_text("You are a helpful assistant. Return JSON.\n", encoding="utf-8")
    blocked = Path("blocked")
    blocked.mkdir()
    (blocked / "CLAUDE.md").write_text("You are a helpful assistant.\n", encoding="utf-8")
    # Deny enumeration even as root or on hosts without POSIX modes.
    scandir = os.scandir

    def deny_one(path):
        if not isinstance(path, int) and Path(path).absolute() == blocked.absolute():
            raise PermissionError(13, "Permission denied", os.fspath(path))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", deny_one)
    return blocked


@pytest.mark.parametrize("args", [[], ["--discover"]])
@pytest.mark.parametrize("gate", [[], ["--fail-on", "fail"], ["--write-baseline", "ack.json"]])
def test_partial_tree_preserves_readable_results_but_cannot_pass_a_gate(partial_tree, args, gate, capsys):
    rc = main(["scan", *args, ".", "--format", "json", *gate])
    output = capsys.readouterr()
    by_path = {item["file"]: item for item in json.loads(output.out)}
    assert by_path["AGENTS.md"]["verdict"] == "PASS"
    assert by_path[str(partial_tree)]["verdict"] == "ERROR"
    assert "Failed to traverse" in by_path[str(partial_tree)]["input_error"]
    assert "Permission denied" in output.err
    assert rc == int(bool(gate))
    assert not Path("ack.json").exists()


@pytest.mark.parametrize("args", [[], ["--discover"]])
@pytest.mark.parametrize("raw", [b"\xff", "AGENTS.md".encode("utf-16-le"), None])
def test_unusable_ignore_file_is_a_root_error_even_with_other_inputs(tmp_path, args, raw, capsys):
    root = tmp_path / "repo"
    root.mkdir()
    ignore = root / ".lintlangignore"
    if raw is None:
        ignore.mkdir()
    else:
        ignore.write_bytes(raw)
    (root / "CLAUDE.md").write_text("This file may be excluded.", encoding="utf-8")
    other = tmp_path / "AGENTS.md"
    other.write_text("You are a helpful assistant. Return JSON.\n", encoding="utf-8")
    rc = main(["scan", str(other), *args, str(root), "--format", "json", "--allow-empty"])
    output = capsys.readouterr()
    by_path = {item["file"]: item for item in json.loads(output.out)}
    assert set(by_path) == {str(root), str(other)}
    assert by_path[str(other)]["verdict"] == "PASS"
    assert by_path[str(root)]["verdict"] == "ERROR"
    assert ".lintlangignore" in by_path[str(root)]["input_error"]
    assert rc == 1
    assert "Traceback" not in output.err
    assert scan_directory(root)[str(root)].input_error


@pytest.mark.parametrize("args", [[], ["--discover"]])
def test_utf8_bom_ignore_first_rule_is_applied(tmp_path, args, capsys):
    (tmp_path / ".lintlangignore").write_bytes(b"\xef\xbb\xbfagent.json\r\n")
    (tmp_path / "agent.json").write_bytes(b"{")
    good = tmp_path / "AGENTS.md"
    good.write_text("You are a helpful assistant. Return JSON.\n", encoding="utf-8")
    assert main(["scan", *args, str(tmp_path), "--format", "json", "--fail-on", "fail"]) == 0
    assert [item["file"] for item in json.loads(capsys.readouterr().out)] == [str(good)]


@pytest.mark.parametrize("ancestor", ["build", "dist", ".venv", "project.egg-info"])
def test_scan_scope_does_not_depend_on_ancestors(tmp_path, ancestor, monkeypatch, capsys):
    checkout = tmp_path / ancestor / "checkout"
    checkout.mkdir(parents=True)
    (checkout / "agent.yaml").write_bytes(
        (Path(__file__).resolve().parents[1] / "samples" / "bad_tool_descriptions.yaml").read_bytes()
    )
    # Exclusions still apply below the selected root.
    (checkout / "build").mkdir()
    (checkout / "build" / "agent.json").write_bytes(b"{")
    monkeypatch.chdir(checkout)
    for root in (".", str(checkout)):
        assert main(["scan", root, "--format", "json", "--allow-empty", "--fail-on", "fail"]) == 1
        [result] = json.loads(capsys.readouterr().out)
        assert result["verdict"] == "FAIL"
        assert Path(result["file"]).resolve() == checkout / "agent.yaml"


def test_partial_tree_sarif_marks_execution_unsuccessful(partial_tree, capsys):
    assert main(["scan", "--discover", ".", "--format", "sarif", "--fail-on", "fail"]) == 1
    [invocation] = json.loads(capsys.readouterr().out)["runs"][0]["invocations"]
    assert invocation["executionSuccessful"] is False
    assert invocation["toolExecutionNotifications"][0]["message"]["text"] == "Input directory could not be traversed"


@pytest.mark.parametrize("args", [[], ["--discover"]])
@pytest.mark.parametrize("pattern", ["blocked/", "blocked/**", "/blocked/", "**/blocked/**", "blocked/**/*", "blocked/*.md"])
def test_only_whole_subtree_exclusions_allow_a_skipped_walk(partial_tree, args, pattern, capsys):
    Path(".lintlangignore").write_text(pattern + "\n", encoding="utf-8")
    rc = main(["scan", *args, ".", "--format", "json", "--fail-on", "fail"])
    paths = {item["file"] for item in json.loads(capsys.readouterr().out)}
    assert "AGENTS.md" in paths
    partial = pattern == "blocked/*.md"
    assert (str(partial_tree) in paths) == partial
    assert rc == int(partial)


def test_failed_discovery_root_remains_requested_when_parent_is_scanned(partial_tree, capsys):
    assert main(["scan", ".", "--discover", str(partial_tree), "--format", "json"]) == 1
    assert any(item["verdict"] == "ERROR" for item in json.loads(capsys.readouterr().out))


@pytest.mark.parametrize("args", [[], ["--discover"]])
def test_listable_tree_with_inaccessible_children(tmp_path, monkeypatch, args, capsys):
    monkeypatch.chdir(tmp_path)
    Path("AGENTS.md").write_text("You are a helpful assistant. Return JSON.\n", encoding="utf-8")
    child = Path("CLAUDE.md")
    child.touch()
    real_stat = Path.lstat

    def denied_stat(path, *args, **kwargs):
        if path == child:
            raise PermissionError(13, "Permission denied", str(child))
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", denied_stat)
    assert main(["scan", *args, ".", "--format", "json", "--fail-on", "fail"]) == 1
    by_path = {item["file"]: item for item in json.loads(capsys.readouterr().out)}
    assert by_path["AGENTS.md"]["verdict"] == "PASS"
    assert by_path[str(child)]["verdict"] == "ERROR"


@pytest.mark.parametrize("args", [[], ["--discover"]])
def test_missing_ignore_target_is_not_the_same_as_no_ignore_file(tmp_path, args, capsys):
    (tmp_path / "AGENTS.md").write_text("You are a helpful assistant. Return JSON.\n", encoding="utf-8")
    ignore = tmp_path / ".lintlangignore"
    try:
        ignore.symlink_to("shared-ignore")
    except OSError as error:
        pytest.skip(f"Cannot create a symlink on this host: {error}")
    argv = ["scan", *args, str(tmp_path), "--format", "json", "--fail-on", "fail"]
    assert main(argv) == 1
    [failure] = json.loads(capsys.readouterr().out)
    assert failure["verdict"] == "ERROR"
    assert ".lintlangignore" in failure["input_error"]
    (tmp_path / "shared-ignore").write_text("agent.json\n", encoding="utf-8")
    (tmp_path / "agent.json").write_bytes(b"{")
    assert main(argv) == 0
    [success] = json.loads(capsys.readouterr().out)
    assert success["verdict"] == "PASS"


def test_discovery_reports_disappearing_entry_only_when_requested(tmp_path, monkeypatch):
    from lintlang.instructions import discover_instruction_files

    vanished = tmp_path / "CLAUDE.md"
    vanished.touch()
    other = tmp_path / "AGENTS.md"
    other.touch()
    real_lstat = Path.lstat

    def racing_lstat(path):
        if path == vanished:
            raise FileNotFoundError(2, "No such file", str(path))
        return real_lstat(path)

    monkeypatch.setattr(Path, "lstat", racing_lstat)
    assert discover_instruction_files(tmp_path) == [other]
    errors = []
    assert discover_instruction_files(tmp_path, onerror=errors.append) == [other]
    assert [error.filename for error in errors] == [str(vanished)]
