"""CI reports must locate the real file even through a Windows path alias."""

import ctypes
import json
import os
import subprocess
from pathlib import Path
from urllib.parse import quote

import pytest

from lintlang.cli import main


def _source(folder):
    folder.mkdir()
    source = folder / "agent.py"
    source.write_text("CONFIDENCE_THRESHOLD = 0.75\n", encoding="utf-8")
    return source


def _reports(source, capsys, expected):
    """Check both report formats against a known finding and its source line."""
    def scan(fmt, status):
        assert main(["scan", str(source), "--format", fmt]) == status
        captured = capsys.readouterr()
        if status:
            assert "inside the repository root" in captured.err
        return json.loads(captured.out)

    # Distinguish rejecting the location from a skipped or unreadable source.
    [row] = scan("json", 0)
    assert [finding["code"] for finding in row["structural_findings"]] == ["P1"]
    status = 1 if expected is None else 0
    [run] = scan("sarif", status)["runs"]
    gitlab = scan("gitlab", status)
    assert run["invocations"][0]["executionSuccessful"] is (expected is not None)
    if expected is None:
        assert run["results"] == [] and gitlab == []
        return

    [result] = run["results"]
    assert result["ruleId"] == "P1"
    location = result["locations"][0]["physicalLocation"]
    assert location["artifactLocation"]["uri"] == quote(expected)
    assert location["region"]["startLine"] == 1
    [issue] = gitlab
    assert issue["check_name"] == "P1"
    assert issue["location"] == {"path": expected, "lines": {"begin": 1}}


@pytest.mark.parametrize("outside", [False, True], ids=["inside", "outside"])
@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_report_link_target(tmp_path, monkeypatch, capsys, kind, outside):
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    monkeypatch.chdir(root)
    target = _source((tmp_path if outside else root) / "real folder")
    expected = None if outside else "real folder/agent.py"
    if kind == "symlink":
        alias = root / "link.py"
        try:
            alias.symlink_to(target)
        except OSError as exc:
            pytest.skip(f"symlink unavailable: {exc}")
        assert alias.samefile(target)
        _reports(alias, capsys, expected)
        return

    if os.name != "nt":
        pytest.skip("requires a native Windows junction")
    link = root / "junction"
    subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", link.name, os.path.relpath(target.parent, root)],
        check=True, capture_output=True, timeout=20,
    )
    try:
        alias = link / target.name
        assert alias.samefile(target)
        _reports(alias, capsys, expected)
    finally:
        link.rmdir()


@pytest.mark.skipif(os.name != "nt", reason="requires Windows short names")
def test_short_path_report(tmp_path, monkeypatch, capsys):
    root = tmp_path / "long repository name"
    (root / ".git").mkdir(parents=True)
    monkeypatch.chdir(root)
    target = _source(root / "real folder")
    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetShortPathNameW(str(target), buffer, len(buffer))
    assert 0 < length < len(buffer)
    short = Path(buffer.value)
    if short == target:
        pytest.skip("no distinct short name on this volume")
    assert short.samefile(target)
    _reports(short, capsys, "real folder/agent.py")
