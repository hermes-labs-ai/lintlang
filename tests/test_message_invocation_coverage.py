"""Distinguish tool declarations from runtime arguments in transcripts."""
import json

import pytest

from lintlang.scanner import scan_source


@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize("kind, field", [("function", "arguments"), ("custom", "input")])
def test_calls_are_not_tool_definitions(wrapped, kind, field):
    call = {"type": kind, "id": "a", kind: {"name": "search", field: "{}"}}
    messages = [
        {"role": "assistant", "content": None, "tool_calls": [call]},
        {"role": "tool", "tool_call_id": "a", "content": "None found."},
    ]
    result = scan_source(json.dumps({"messages": messages} if wrapped else messages), "chat.json")
    assert result.inspected == {"messages": 2}
    assert not any(f.pattern_id == "H1" for f in result.structural_findings)


def test_real_declaration_next_to_invocation_keeps_its_finding():
    definition = {"type": "function", "function": {"name": "search", "parameters": {"type": "object"}}}
    invocation = {"id": "a", "type": "function", "function": {"name": "search", "arguments": "{}"}}
    data = {
        "tools": [definition],
        "messages": [{"role": "assistant", "content": None, "tool_calls": [invocation]}],
    }
    result = scan_source(json.dumps(data), "chat.json")
    assert result.inspected["tools"] == 1
    assert sum(f.code == "H1.1" for f in result.structural_findings) == 1
    other = scan_source(json.dumps({"tool_calls": [definition]}), "registry.json")
    assert other.inspected["tools"] == 1


def test_mixed_invocation_fixture_has_no_spurious_declarations():
    from pathlib import Path

    from lintlang.scanner import scan_file

    result = scan_file(Path(__file__).parents[1] / "samples/discovery/parallel-tool-messages.json")
    assert result.inspected == {"messages": 4}
    assert not result.structural_findings
