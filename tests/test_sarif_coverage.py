"""Expose incomplete inspection without turning it into a rule or an input failure."""

import json
from pathlib import Path

from jsonschema import Draft4Validator

from lintlang.cli import main
from lintlang.sarif import format_sarif
from lintlang.scanner import scan_source


def _scan(capsys, *args, exit_code=0):
    assert main(["scan", "--format", "sarif", *args]) == exit_code
    output = capsys.readouterr()
    report = json.loads(output.out)
    schema = Path(__file__).parent / "schemas" / "sarif-schema-2.1.0.json"
    Draft4Validator(json.loads(schema.read_bytes())).validate(report)
    [run] = report["runs"]
    return run


def _assert_partial(invocation):
    [warning] = [
        item for item in invocation["toolExecutionNotifications"]
        if item["descriptor"]["id"] == "LL_PARTIAL_INSPECTION"
    ]
    assert warning["level"] == "warning"
    assert "not_inspected" in warning["message"]["text"]


def test_cli_partial_inspection_with_no_findings_is_visible(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    source = Path("private.json")
    source.write_text('{"system_prompt":"Return JSON.","tools":[{}]}', encoding="utf-8")
    assert main(["scan", str(source), "--format", "json"]) == 0
    [item] = json.loads(capsys.readouterr().out)
    assert item["verdict"] == "PASS"
    assert "tools[0]" in item["not_inspected"][0]

    run = _scan(capsys, str(source), "--fail-on", "review")
    [invocation] = run["invocations"]
    assert invocation["executionSuccessful"] is True
    _assert_partial(invocation)
    assert run["results"] == run["tool"]["driver"]["rules"] == []
    assert "private.json" not in json.dumps(run)
    assert "tools[0]" not in json.dumps(run)


def test_cli_skips_and_input_errors_keep_their_semantics(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("clean.json").write_text('{"system_prompt":"Return JSON."}', encoding="utf-8")
    Path("ordinary.json").write_text("{}", encoding="utf-8")
    run = _scan(capsys, ".")
    assert run["invocations"] == [{"executionSuccessful": True}]

    Path("manifest.json").write_text('{"tools":[{}]}', encoding="utf-8")
    for args in ((".",), ("manifest.json", "--allow-uninspected")):
        [invocation] = _scan(capsys, *args)["invocations"]
        assert invocation["executionSuccessful"] is True
        _assert_partial(invocation)

    [failure] = _scan(capsys, "manifest.json", exit_code=1)["invocations"]
    assert failure["executionSuccessful"] is False
    [error] = failure["toolExecutionNotifications"]
    assert error["descriptor"]["id"] == "LL_INPUT_ERROR"


def test_coverage_warning_coexists_with_findings_and_other_input_errors(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("agent.json").write_text('{"tools":[{"name":"lookup","description":""},{}]}', encoding="utf-8")
    for args in (("--fail-on", "fail"), ("missing.yaml",)):
        run = _scan(capsys, "agent.json", *args, exit_code=1)
        [invocation] = run["invocations"]
        _assert_partial(invocation)
        assert any(item["ruleId"] == "H1.1" for item in run["results"])
        if args[0] == "missing.yaml":
            assert invocation["executionSuccessful"] is False
            assert invocation["toolExecutionNotifications"][0]["descriptor"]["id"] == "LL_INPUT_ERROR"
        else:
            assert invocation["executionSuccessful"] is True


def test_api_one_source_free_warning_for_multiple_coverage_gaps(tmp_path):
    results = {
        "server.py": scan_source(
            "tools = [Tool(name='private_operation', description='Read the full history of a project by ID', "
            "inputSchema=Project.schema())]", "server.py",
        ),
        "tools.json": scan_source('{"tools":[{"name":"log","description":"%private.message%"}]}', "tools.json"),
    }
    assert all(result.notes for result in results.values())
    report = format_sarif(results, repository_root=tmp_path)
    assert report == format_sarif(dict(reversed(results.items())), repository_root=tmp_path)
    [invocation] = json.loads(report)["runs"][0]["invocations"]
    _assert_partial(invocation)
    [warning] = invocation["toolExecutionNotifications"]
    assert "private" not in json.dumps(warning)
    assert "server.py" not in json.dumps(warning)
    assert "tools.json" not in json.dumps(warning)
