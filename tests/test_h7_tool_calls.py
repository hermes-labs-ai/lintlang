"""H7 handling for function-call transcripts in both JSON shapes."""

import json

import pytest

from lintlang.scanner import scan_source


def call(call_id="call_1"):
    return {"id": call_id, "type": "function", "function": {"name": "weather", "arguments": "{}"}}


def assistant(calls):
    return {"role": "assistant", "content": None, "tool_calls": calls}


def response(call_id):
    return {"role": "tool", "tool_call_id": call_id, "content": "sunny"}


def findings(messages, wrapped):
    document = {"messages": messages} if wrapped else messages
    result = scan_source(json.dumps(document), "messages.json")
    assert result.inspected.get("messages") == len(messages)
    return [f for f in result.structural_findings if f.code == "H7"]


@pytest.mark.parametrize("wrapped", [False, True])
def test_openai_tool_calls_match_once_and_parallel(wrapped):
    messages = [
        {"role": "user", "content": "Weather?"},
        assistant([call("a"), call("b"), call("c")]),
        response("b"), response("a"), response("c"),
        {"role": "assistant", "content": "Sunny."},
    ]
    assert findings(messages, wrapped) == []


@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize(
    "messages, locations",
    [
        ([assistant([call()]), response("different")], ["messages[1]"]),
        ([assistant([call()]), {"role": "user", "content": "Interrupt"}, response("call_1")], ["messages[2]"]),
        ([assistant([call()]), response("call_1"), response("call_1")], ["messages[2]"]),
        ([assistant([call(), call()]), response("call_1")], ["messages[1]"]),
        ([assistant([{"id": "call_1", "type": "function"}]), response("call_1")], ["messages[1]"]),
        ([assistant([]), response("call_1")], ["messages[1]"]),
        ([{"role": "user", "content": "Hi"}, response("call_1")], ["messages[1]"]),
        ([assistant([call("a"), call("b")]), response("wrong"), response("a")], ["messages[1]"]),
    ],
)
def test_invalid_tool_responses_are_reported(wrapped, messages, locations):
    result = findings(messages, wrapped)
    assert [f.location for f in result] == locations
    assert all("Tool result message without" in f.description for f in result)


@pytest.mark.parametrize("wrapped", [False, True])
def test_existing_content_block_tool_use_and_role_checks(wrapped):
    legacy = [
        {"role": "assistant", "content": [{"type": "tool_use", "id": "x"}]},
        {"role": "tool", "content": "ok"},
    ]
    assert findings(legacy, wrapped) == []
    consecutive = [{"role": "user", "content": "one"}, {"role": "user", "content": "two"}]
    assert any("Consecutive" in f.description for f in findings(consecutive, wrapped))


def custom(call_id="c"):
    return {"id": call_id, "type": "custom", "custom": {"name": "run", "input": "print(1)"}}


@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize("omit_content", [False, True])
@pytest.mark.parametrize("calls", [[custom()], [call("a"), custom()]])
def test_custom_and_mixed_calls(wrapped, omit_content, calls):
    turn = assistant(calls)
    if omit_content:
        del turn["content"]
    messages = [turn, *[response(item["id"]) for item in calls]]
    assert findings(messages, wrapped) == []


@pytest.mark.parametrize("wrapped", [False, True])
def test_bad_result_does_not_invalidate_remaining_calls(wrapped):
    messages = [assistant([call("a"), custom("b")]), response("a"), response("a"), response("b")]
    assert [f.location for f in findings(messages, wrapped)] == ["messages[2]"]


@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize("bad", [
    {"id": "c", "type": "custom", "custom": {"name": "", "input": "x"}},
    {"id": "c", "type": "custom", "custom": {"name": "run", "input": None}},
    {"id": "c", "type": "unknown", "custom": {"name": "run", "input": "x"}},
    {"id": "c", "type": [], "custom": {"name": "run", "input": "x"}},
])
def test_malformed_custom_calls_are_reported(wrapped, bad):
    assert [f.location for f in findings([assistant([bad]), response("c")], wrapped)] == ["messages[1]"]


def test_root_nonmessages_are_not_recognized_as_messages():
    data = [{"name": "weather", "description": "Read weather."}]
    result = scan_source(json.dumps(data), "tools.json")
    assert result.inspected.get("messages", 0) == 0
    assert result.skipped
