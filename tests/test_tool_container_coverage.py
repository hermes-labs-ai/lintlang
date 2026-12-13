"""Guard against silence on partially readable tool containers."""

import json
from pathlib import Path

import pytest

from lintlang.scanner import scan_file, scan_source


def inspect(tools):
    source = json.dumps({"system_prompt": "Return JSON.", "tools": tools})
    return scan_source(source, "agent.json", explicit=True)


@pytest.mark.parametrize("member", [
    None, True, 0, [], ["nested"], "", "  ", {"type": None}, {"type": []},
    {"type": "function", "function": None}, {"type": "custom"}, {"type": "  "},
])
def test_invalid_member_does_not_disappear_behind_inspected_prompt(member):
    result = inspect(["lookup", member, {"type": "web_search"}])
    assert result.input_error is None and result.inspected == {"system_prompt": 1}
    assert len(result.notes) == 1 and "tools[1]" in result.notes[0]
    assert not result.structural_findings


def test_references_and_named_flat_functions_remain_supported():
    for names in ([], ["lookup", "search"], [{"type": "web_search"}], [{"type": "file_search", "ids": []}]):
        result = inspect(names)
        assert not result.notes and not result.structural_findings
    result = inspect([{"type": "function", "name": "lookup", "description": "Handle"}])
    assert result.inspected["tools"] == 1 and not result.notes


def test_partial_coverage_fixture():
    result = scan_file(Path(__file__).resolve().parents[1] / "samples/discovery/partial-tool-list.json")
    assert result.inspected == {"system_prompt": 1}
    assert len(result.notes) == 1 and "tools[1]" in result.notes[0]
