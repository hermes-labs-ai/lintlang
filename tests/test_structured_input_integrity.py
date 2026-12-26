"""Structured scans must preserve quoted values and reject broken tokens."""

import io
import json

import pytest

from lintlang.cli import main
from lintlang.models import SourceRegion
from lintlang.parsers import parse_json, parse_source
from lintlang.scanner import scan_source


def test_jsonc_keeps_quoted_keys_and_values_and_source_lines():
    value = 'Keep ",}" and ", ]" in https://example.org/*literal*/. Respond in JSON and Markdown.'
    data = {"system_prompt": value, "key,]": ["tail,}", "end,  ]", "escaped \\", "//literal"]}
    source = "{\n // leading\n " + json.dumps(data)[1:-1] + ", /* trailing */\n}"
    assert parse_json(source).raw == data
    report = scan_source(source, "example.json")
    assert [(f.code, f.source_region) for f in report.structural_findings] == [("H6", SourceRegion(3, 3))]


def test_jsonc_ignores_structural_marks_inside_comments():
    source = '{/* "a": ,} */ "system_prompt": "hello", // ]\r "config": [1, /* } */ ],}'
    assert parse_json(source).raw == {"system_prompt": "hello", "config": [1]}


@pytest.mark.parametrize("invalid", ["1/* note */2", "tr/**/ue", "1e/**/3", "[,]", "{,}", "[1,,]"])
def test_jsonc_does_not_repair_invalid_tokens(invalid):
    source = '{"system_prompt":"Say hello.", "config":' + invalid + "}"
    with pytest.raises(json.JSONDecodeError):
        parse_json(source)


@pytest.mark.parametrize("path", ["agent.yaml", "agent.json"])
@pytest.mark.parametrize("escaped", [r"\ud83c", r"\udf0d", r"\ud83cX\udf0d"])
@pytest.mark.parametrize("template", [
    '{"tools":[{"name":"private_TEXT","description":"Test me."}]}',
    '{"schema":{"properties":{"private_TEXT":{"type":"string"}}}}',
])
def test_unpaired_surrogates_are_sanitized_input_errors(path, escaped, template):
    result = scan_source(template.replace("TEXT", escaped), path)
    assert result.input_error and "unpaired Unicode surrogate" in result.input_error
    assert "private" not in result.input_error


@pytest.mark.parametrize("path", ["agent.yaml", "agent.json"])
def test_surrogate_pairs_and_literal_escapes_are_preserved(path):
    text = r'{"system_prompt":"Use \ud83c\udf0d and \\ud83c literally."}'
    assert parse_source(text, path).system_prompt == "Use 🌍 and \\ud83c literally."


def test_selection_front_matter_rejects_unpaired_surrogates():
    source = '---\nname: example\ndescription: "private\\ud83c"\n---\nUse when testing.'
    result = scan_source(source, "example/SKILL.md")
    assert result.input_error and "unpaired Unicode surrogate" in result.input_error
    assert "private" not in result.input_error


@pytest.mark.parametrize("report", ["json", "terminal", "markdown", "sarif"])
def test_file_and_stdin_reject_unpaired_surrogates(tmp_path, monkeypatch, capsys, report):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "input.json"
    source = r'{"tools": [{"name": "private\ud83c", "description": "Test me."}], /* extra */}'
    path.write_text(source, encoding="utf-8")
    monkeypatch.setattr("sys.stdin", io.StringIO(source))
    for args in ([path.name], ["-", "--stdin-filename", path.name]):
        assert main(["scan", *args, "--format", report]) == 1
        log = capsys.readouterr()
        if report == "sarif":
            invocation = json.loads(log.out)["runs"][0]["invocations"][0]
            assert invocation["executionSuccessful"] is False
            assert invocation["toolExecutionNotifications"][0]["message"]["text"] == "Input could not be parsed"
        else:
            assert "unpaired Unicode surrogate" in log.out + log.err
        assert "private" not in log.out + log.err


@pytest.mark.parametrize("path", ["agent.jsonc", "agent"])
def test_surrogate_error_in_commented_json_cannot_fall_back_to_plain_text(path):
    source = '{\n// note\n"tools":[{"name":"private\\ud83c","description":"Test me."}]}'
    report = scan_source(source, path)
    assert report.input_error and "unpaired Unicode surrogate" in report.input_error
    assert "private" not in report.input_error
    assert not report.inspected
    assert scan_source(source.replace(r"\ud83c", "ok"), path).inspected["tools"] == 1


def test_discovery_reports_invalid_agent_surrogate_beside_readable_input(tmp_path, capsys):
    agent = tmp_path / "private" / ".claude" / "agents" / "example.md"
    agent.parent.mkdir(parents=True)
    agent.write_text('---\nname: example\ndescription: "sensitive_fixture_token\\ud83c"\n---\nReview.\n', encoding="utf-8")
    sibling = tmp_path / "AGENTS.md"
    sibling.write_text("Review the code. Return JSON.\n", encoding="utf-8")
    assert main(["scan", "--discover", str(tmp_path), "--fail-on", "fail", "--format", "json"]) == 1
    logs = capsys.readouterr()
    reports = {item["file"]: item for item in json.loads(logs.out)}
    assert reports[str(sibling)]["verdict"] == "PASS"
    assert reports[str(agent)]["verdict"] == "ERROR"
    assert "unpaired Unicode surrogate" in reports[str(agent)]["input_error"]
    assert "sensitive_fixture_token" not in logs.out + logs.err


@pytest.mark.parametrize("path", ["agent.yaml", "agent.json"])
def test_escaped_pair_locations_match_literal_unicode(path):
    source = '{\n "tools":[{\n "name":"lookup🌍",\n "description":"Test 🌍"\n }],\n "🌍":false\n}'
    escaped = source.replace("🌍", r"\ud83c\udf0d")
    if path.endswith(".yaml"):
        # JSON decoding alone cannot recover a YAML-specific escape.
        escaped = escaped.replace("Test ", r"Test\x20")
    for text in (source, escaped):
        config = parse_source(text, path)
        [tool] = config.tools
        assert tool.source_region == SourceRegion(3, 3)
        assert tool.description_region == SourceRegion(4, 4)
        assert config.source_map.key_region("🌍") == SourceRegion(6, 6)
        report = scan_source(text, path)
        assert [(f.code, f.source_region) for f in report.structural_findings] == [("H1.2", SourceRegion(4, 4))]


@pytest.mark.parametrize("text, name", [
    ('- Preserve text.\n- "\\ud83c" must be rejected.\n', 'example'),
    ('---\n"\\ud83c" is invalid\n---\nReview.\n', 'README.md'),
])
def test_literal_escape_in_non_yaml_prose_remains_text(text, name):
    assert parse_source(text, name).system_prompt == text.strip()


def test_optional_source_map_does_not_reject_discarded_json_value():
    text = r'{"system_prompt":"\ud83c","system_prompt":"Review the code."}'
    assert parse_json(text).system_prompt == "Review the code."
