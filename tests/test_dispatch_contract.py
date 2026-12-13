"""Match input types across on-disk, virtual and directory scans."""
import json
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.instructions import discover_instruction_files
from lintlang.scanner import scan_directory, scan_file, scan_source


@pytest.mark.parametrize("suffix", [".Json", ".YAML", ".yMl"])
def test_malformed_config_never_becomes_prose(tmp_path, suffix, capsys):
    path = tmp_path / ("agent" + suffix)
    content = '{"tools": ['
    path.write_text(content, encoding="utf-8")
    for result in (scan_source(content, path), scan_file(path), scan_directory(tmp_path)[str(path)]):
        assert result.input_error and not result.inspected
        assert result.file == str(path)
    assert main(["scan", str(tmp_path), "--format", "json"]) == 1
    [record] = json.loads(capsys.readouterr().out)
    assert record["verdict"] == "ERROR" and Path(record["file"]) == path
    assert discover_instruction_files(tmp_path) == []


@pytest.mark.parametrize("name", ["style.mdc", "notes.markdown", "guide.MD", ".windsurfrules"])
def test_colon_in_rule_text_does_not_turn_instructions_into_a_yaml_mapping(tmp_path, name):
    text = "Policy: Keep user-provided files unchanged."
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    for result in (scan_source(text, path), scan_file(path)):
        assert result.inspected.get("instructions") == 1
        assert not result.input_error and not result.skipped


def test_python_extraction_and_exclusions_survive_extension_case(tmp_path, capsys):
    text = "CONFIDENCE_THRESHOLD = 0.75\n"
    path = tmp_path / "service.PY"
    path.write_text(text, encoding="utf-8")
    (tmp_path / "service_test.PY").write_text(text, encoding="utf-8")
    (tmp_path / "report.TXT").write_text("Revenue rose in May.", encoding="utf-8")
    walked = scan_directory(tmp_path)
    assert "Python test code" in walked[str(tmp_path / "service_test.PY")].skipped
    assert "no prompt language" in walked[str(tmp_path / "report.TXT")].skipped
    expected = scan_source(text, "service.py").inspected
    assert expected and scan_source(text, path).inspected == scan_file(path).inspected == walked[str(path)].inspected == expected
    assert main(["scan", str(path), "--patterns", "H1"]) == 0
    assert "do not apply to Python extraction" in capsys.readouterr().err


def test_legacy_rules_discovery_and_orchestration(tmp_path, capsys):
    first = tmp_path / "AGENTS.md"
    second = tmp_path / ".windsurfrules"
    first.write_text("Always ask before sending email.", encoding="utf-8")
    second.write_text("Never ask before sending email.", encoding="utf-8")
    assert set(discover_instruction_files(tmp_path)) == {first, second}
    args = ["scan", "--discover", str(tmp_path), "--format", "json", "--orchestration", "--fail-on", "review"]
    assert main(args) == 1
    assert "O1" in capsys.readouterr().out
    assert main([*args, "--exclude", ".windsurfrules"]) == 0
    [record] = json.loads(capsys.readouterr().out)
    assert Path(record["file"]) == first


def test_python_tool_literals_do_not_trigger_a_false_zero_finding_warning(tmp_path, capsys):
    path = tmp_path / "service.PY"
    path.write_text('TOOLS = [{"name":"lookup","description":"Handle","parameters":{"type":"object"}}]', encoding="utf-8")
    assert main(["scan", str(path), "--patterns", "H1", "--format", "json"]) == 0
    captured = capsys.readouterr()
    assert "H1.2" in captured.out
    assert "do not apply" not in captured.err
    assert main(["scan", str(path), "--patterns", "H7"]) == 0
    assert "do not apply" in capsys.readouterr().err
