"""Overlapping roots must not make explicit checks or errors disappear."""

import json
from itertools import permutations
from pathlib import Path

import pytest

from lintlang.cli import main


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path(".git").mkdir()
    Path("other.yaml").write_text("system_prompt: Return JSON.", encoding="utf-8")
    Path("tests").mkdir()
    Path("tests/pipeline.py").write_text("CONFIDENCE_THRESHOLD = 0.75\n", encoding="utf-8")


def scan(capsys, *args, output="json"):
    code = main(["scan", *args, "--format", output])
    captured = capsys.readouterr()
    return code, json.loads(captured.out), captured.err


@pytest.mark.parametrize("output", ["json", "sarif", "gitlab"])
def test_explicit_error_survives_directory(project, capsys, output):
    Path("agent.json").write_text('{"tools":[{}]}', encoding="utf-8")
    for paths in permutations(["agent.json", "."]):
        status, report, err = scan(capsys, *paths, output=output)
        assert status == 1
        if output == "sarif":
            assert report["runs"][0]["invocations"][0]["executionSuccessful"] is False
        else:
            assert "agent.json" in err and "none of it could be inspected" in err
            if output == "json":
                assert {r["file"]: r["verdict"] for r in report}["agent.json"] == "ERROR"
        status, _, _ = scan(capsys, *paths, "--write-baseline", "base.json", output=output)
        assert status == 1 and not Path("base.json").exists()
        assert scan(capsys, *paths, "--allow-uninspected", output=output)[0] == 0


@pytest.mark.parametrize("selected", ["tests/pipeline.py", "tests"])
@pytest.mark.parametrize("output", ["json", "sarif", "gitlab"])
def test_inspection_beats_test_directory_skip(project, capsys, selected, output):
    for paths in permutations([selected, "."]):
        status, report, _ = scan(capsys, *paths, "--fail-on", "review", output=output)
        assert status == 1
        if output == "json":
            rows = [r for r in report if r["file"] == str(Path("tests/pipeline.py"))]
            assert [r["verdict"] for r in rows] == ["REVIEW"]
        elif output == "sarif":
            assert [r["ruleId"] for r in report["runs"][0]["results"]] == ["P1"]
        else:
            assert [r["check_name"] for r in report] == ["P1"]
    assert scan(capsys, ".", "--fail-on", "review", output=output)[0] == 0


def test_baseline_records_actual_selected_coverage(project, capsys):
    for i, paths in enumerate(permutations(["tests/pipeline.py", ".", "tests"])):
        name = Path(f"base-{i}.json")
        status, _, _ = scan(capsys, *paths, "--write-baseline", str(name))
        assert status == 0
        [entry] = json.loads(name.read_text(encoding="utf-8"))["entries"]
        assert entry["path"] == "tests/pipeline.py" and entry["count"] == 1


@pytest.mark.parametrize("selected", ["other.yaml", "."])
def test_invalid_discovery_root_cannot_be_replaced_by_success(project, capsys, selected):
    status, rows, err = scan(capsys, selected, "--discover", "other.yaml")
    assert status == 1
    assert "Discovery root is not a directory" in err
    assert {r["file"]: r["verdict"] for r in rows}["other.yaml"] == "ERROR"
