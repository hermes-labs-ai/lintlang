"""Regression tests for ambiguous baseline inputs and publication failures."""

import io
import json
from pathlib import Path

import pytest

from lintlang.baseline import SCHEMA, load_baseline
from lintlang.cli import main


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path(".git").mkdir()
    Path("agent.yaml").write_text("system_prompt: You are a helpful assistant.\n", encoding="utf-8")
    Path("base.json").write_text(json.dumps({"schema": SCHEMA, "generator": "test", "entries": []}))
    monkeypatch.setattr("sys.stdin", io.StringIO('{"system_prompt":"Keep trying until it works."}'))
    return tmp_path


@pytest.mark.parametrize("disk", ["agent.yaml", "."])
@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("options", [[], ["--baseline", "base.json"], ["--write-baseline", "new.json"]])
def test_stdin_cannot_be_hidden_by_disk_input_or_hide_it(project, capsys, options, first, disk):
    args = ["-", disk] if first else [disk, "-"]
    rc = main(["scan", *args, "--stdin-filename", "agent.yaml", *options, "--format", "json"])
    [error] = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert error["verdict"] == "ERROR" and "--stdin-filename" in error["input_error"]
    assert not Path("new.json").exists()


@pytest.mark.parametrize("flag,name", [("--baseline", "base.json"), ("--write-baseline", "new.json")])
def test_stdin_is_not_excluded_as_the_active_baseline(project, capsys, flag, name):
    original = Path("base.json").read_bytes()
    rc = main(["scan", "agent.yaml", "-", "--stdin-filename", str(project / name),
               flag, name, "--format", "json", "--fail-on", "review"])
    [error] = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert error["verdict"] == "ERROR" and "--stdin-filename" in error["input_error"]
    assert not Path("new.json").exists()
    assert Path("base.json").read_bytes() == original


def test_distinct_stdin_and_disk_inputs_remain_visible_under_baseline(project, capsys):
    rc = main(["scan", ".", "-", "--stdin-filename", "virtual.json",
               "--baseline", "base.json", "--format", "json", "--fail-on", "review"])
    assert rc == 1
    rows = json.loads(capsys.readouterr().out)
    assert {row["file"]: row["verdict"] for row in rows} == {"agent.yaml": "PASS", "virtual.json": "FAIL"}


def test_explicit_symlink_loop_preserves_machine_report(project, capsys):
    try:
        Path("loop.yaml").symlink_to("loop.yaml")
    except OSError as error:
        pytest.skip(f"Cannot create symlinks on this host: {error}")
    rc = main(["scan", "agent.yaml", "loop.yaml", "--format", "json", "--write-baseline", "new.json"])
    assert rc == 1
    rows = json.loads(capsys.readouterr().out)
    assert {row["file"]: row["verdict"] for row in rows} == {"agent.yaml": "PASS", "loop.yaml": "ERROR"}
    assert not Path("new.json").exists()


@pytest.mark.parametrize("destination", ["base.json", "new.json"])
def test_cleanup_error_reports_whether_publication_succeeded(project, capsys, monkeypatch, destination):
    original = Path("base.json").read_bytes()

    def fail_unlink(path, **kwargs):
        raise PermissionError("temporary cleanup denied")

    monkeypatch.setattr(Path, "unlink", fail_unlink)
    rc = main(["scan", "agent.yaml", "--write-baseline", destination, "--format", "json"])
    report = capsys.readouterr()
    assert rc == 1 and "temporary cleanup denied" in report.err
    assert Path("base.json").read_bytes() == original
    if destination == "new.json":
        assert load_baseline(Path(destination))["entries"] == []
        assert "was written" in report.err
        assert "was not written" not in report.err
    else:
        assert "was not written" in report.err and "Cannot write baseline" in report.err


def test_invalid_baseline_cannot_suppress_findings_or_mutate_files(project, capsys):
    broken = b'{"schema":"lintlang/baseline-v1","generator":"test","entries":[],"entries":[]}'
    Path("base.json").write_bytes(broken)
    before = Path("agent.yaml").read_bytes()
    rc = main(["scan", "agent.yaml", "--baseline", "base.json", "--format", "json"])
    [error] = json.loads(capsys.readouterr().out)
    assert rc == 1 and error["verdict"] == "ERROR" and "duplicate object key" in error["input_error"]
    assert Path("base.json").read_bytes() == broken
    assert Path("agent.yaml").read_bytes() == before


def test_symlink_to_disk_input_cannot_hide_stdin(project, capsys):
    try:
        Path("alias.yaml").symlink_to("agent.yaml")
    except OSError as error:
        pytest.skip(f"Cannot create symlinks on this host: {error}")
    rc = main(["scan", "alias.yaml", "-", "--stdin-filename", "agent.yaml",
               "--baseline", "base.json", "--format", "json", "--fail-on", "review"])
    [error] = json.loads(capsys.readouterr().out)
    assert rc == 1 and error["verdict"] == "ERROR" and "--stdin-filename" in error["input_error"]
