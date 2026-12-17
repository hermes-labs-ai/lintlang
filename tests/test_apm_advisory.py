"""Exercise the standalone example with the repository CLI, without installing APM."""

import json
import runpy
import subprocess
from pathlib import Path

import pytest
from jsonschema import Draft4Validator

from lintlang import __version__
from lintlang.cli import main

EXAMPLE = Path(__file__).parents[1] / "examples" / "apm-advisory"
report = runpy.run_path(str(EXAMPLE / "advisory.py"))["report"]


@pytest.fixture
def scan(tmp_path, monkeypatch, capsys, request):
    monkeypatch.chdir(tmp_path)
    # Test the actual repository output, even after the CLI moves beyond this recipe.
    assert report.__globals__["PINNED"] == "0.10.0"
    if __version__ != "0.10.0":
        monkeypatch.setitem(report.__globals__, "PINNED", __version__)
    if hasattr(request, "param"):
        monkeypatch.setitem(report.__globals__, "__version__", request.param)

    def invoke(args, *, stdout, check, timeout, env):
        assert set(env) <= {"SYSTEMROOT", "WINDIR"}
        assert args[6] in ("json", "sarif")
        assert args[1:] == ["-I", "-m", "lintlang", "scan", "--format", args[6], "--", "tool.yaml"]
        assert stdout == subprocess.PIPE and check and timeout == 30
        status = main(args[4:])
        output = capsys.readouterr().out
        if status:
            raise subprocess.CalledProcessError(status, args)
        return subprocess.CompletedProcess(args, status, stdout=output.encode())

    monkeypatch.setattr(subprocess, "run", invoke)
    return tmp_path / "tool.yaml"


@pytest.mark.parametrize("scan", ["0.9.0"], indirect=True)
def test_reject_other_scanner_versions(scan):
    scan.write_bytes((EXAMPLE / "tool.yaml").read_bytes())
    with pytest.raises(ValueError, match="Install lintlang=="):
        report(scan.name)


def test_advisory_levels_locations_and_repair(scan):
    source = (EXAMPLE / "tool.yaml").read_text(encoding="utf-8")
    scan.write_text(source, encoding="utf-8")
    data = json.loads(report(scan.name))
    schema = Path(__file__).parent / "schemas" / "sarif-schema-2.1.0.json"
    Draft4Validator(json.loads(schema.read_bytes())).validate(data)
    items = data["runs"][0]["results"]
    assert [(i["ruleId"], i["level"]) for i in items] == [("H1.1", "note"), ("H3", "note")]
    for item, line, level in zip(items, [2, 7], ["error", "warning"], strict=True):
        location = item["locations"][0]["physicalLocation"]
        assert location["artifactLocation"]["uri"] == scan.name
        assert location["region"]["startLine"] == line
        assert f"original SARIF {level}" in item["message"]["text"]

    repaired = source.replace('""', "Look up the current temperature in a city.").replace(
        "type: string", "type: string\n          description: City name for the weather query."
    )
    scan.write_text(repaired, encoding="utf-8")
    assert json.loads(report(scan.name))["runs"][0]["results"] == []


@pytest.mark.parametrize("source", ["tools: [", "unrelated: true"])
def test_no_import_for_failed_or_uninspected_input(scan, source):
    scan.write_text(source, encoding="utf-8")
    with pytest.raises(subprocess.CalledProcessError):
        report(scan.name)


def test_reject_partial_coverage_even_when_scan_exits_zero(scan):
    scan.write_text('{"system_prompt":"Return JSON.","tools":[{}]}', encoding="utf-8")
    with pytest.raises(ValueError, match="Incomplete inspection"):
        report(scan.name)


@pytest.mark.parametrize("name", ["../tool.yaml", "*.yaml", "-a.yaml", "missing.yaml", "tool.txt"])
def test_only_named_local_files(scan, name):
    with pytest.raises(ValueError, match="local YAML"):
        report(name)


def test_reject_keyed_tool_when_only_prompt_was_inspected(scan):
    scan.write_text('{"system_prompt":"Return JSON.","tools":{"lookup":{"description":""}}}', encoding="utf-8")
    with pytest.raises(ValueError, match="top-level tools list|Incomplete inspection"):
        report(scan.name)


def test_check_declared_count_against_actual_inspection(scan):
    scan.write_text("tools: [{name: lookup}]\nfunctions: [{name: another}]", encoding="utf-8")
    with pytest.raises(ValueError, match="Tool count mismatch"):
        report(scan.name)


def test_same_count_but_wrong_tool_paths(scan):
    scan.write_text(
        'name: lookup\ndescription: Look up a city.\nparameters: {}\ntools: [{name: lookup, description: ""}]',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Tool paths or names"):
        report(scan.name)


def test_literal_key_cannot_stand_in_for_a_list_entry(scan):
    scan.write_text(
        'tools: [{name: lookup, description: "", functionDeclarations: []}]\n'
        '"tools[0]": {name: lookup, description: Look up a city., parameters: {}}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="only the tools list|Incomplete inspection|Tool count mismatch"):
        report(scan.name)


def test_two_plain_entries_are_accepted(scan):
    scan.write_text('tools: [{name: one, description: ""}, {name: two, description: ""}]', encoding="utf-8")
    items = json.loads(report(scan.name))["runs"][0]["results"]
    assert len([item for item in items if item["ruleId"] == "H1.1"]) == 2
