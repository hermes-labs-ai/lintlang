"""Repository reports must preserve valid siblings when another location is unusable."""

import io
import json
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.gitlab import format_gitlab
from lintlang.sarif import format_sarif, prepare_sarif_results
from lintlang.scanner import scan_source

_SOURCE = "CONFIDENCE_THRESHOLD = 0.75\n"


@pytest.mark.parametrize("report", ["sarif", "gitlab"])
def test_unencodable_virtual_source_keeps_other_findings(tmp_path, monkeypatch, capsys, report):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin", io.StringIO(_SOURCE))
    # A surrogate-escaped filename can arrive from a POSIX command line.
    # It cannot be represented as a UTF-8 URI or GitLab's Unicode path.
    path = "private-\udcff.py"
    sibling = "有 #%.py"
    Path(sibling).write_text(_SOURCE, encoding="utf-8")

    assert main(["scan", sibling, "-", "--stdin-filename", path, "--format", report]) == 1
    captured = capsys.readouterr()
    assert "private-" not in captured.out + captured.err
    assert "output error" in captured.err
    doc = json.loads(captured.out)
    if report == "sarif":
        [run] = doc["runs"]
        [invocation] = run["invocations"]
        assert invocation["executionSuccessful"] is False
        [notification] = invocation["toolExecutionNotifications"]
        assert notification["level"] == "error"
        [result] = run["results"]
        location = result["locations"][0]["physicalLocation"]
        assert location["artifactLocation"]["uri"] == "%E6%9C%89%20%23%25.py"
    else:
        [finding] = doc
        assert finding["location"]["path"] == sibling


@pytest.mark.parametrize("error", [OSError("private path"), RuntimeError("private symlink loop")])
def test_unresolvable_location_returns_a_redacted_input_error(tmp_path, monkeypatch, error):
    monkeypatch.chdir(tmp_path)
    source = Path("broken.py")
    results = {str(source): scan_source(_SOURCE, source)}
    original = Path.resolve

    def resolve(path, *args, **kwargs):
        if path.name == source.name:
            raise error
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve)
    prepared, errors = prepare_sarif_results(results, repository_root=Path("."))
    [message] = errors
    assert "private" not in message and str(tmp_path) not in message
    assert prepared[str(source)].input_error == message
    assert format_gitlab(prepared, repository_root=Path(".")) == ("[]\n", 0)
    for data in (results, prepared):
        [run] = json.loads(format_sarif(data, repository_root=Path(".")))["runs"]
        assert not run["invocations"][0]["executionSuccessful"]
        assert run["results"] == []
