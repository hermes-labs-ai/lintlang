"""An unreadable properties map must not hide the rest of an MCP catalog."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, SchemaError

from lintlang.cli import main

SAMPLE = Path(__file__).resolve().parents[1] / "samples/mcp_invalid_properties.json"


@pytest.fixture
def tools():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))["tools"]


@pytest.fixture
def scan(tmp_path, capsys):
    def run(tools, code, *, envelope=False):
        data = {"tools": tools}
        if envelope:
            data = {"jsonrpc": "2.0", "id": 1, "result": data}
        path = tmp_path / "tools.json"
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        status = main(["scan", str(path), "--format", "json", "--fail-on", "fail"])
        streams = capsys.readouterr()
        assert status == code, streams.err
        (row,) = json.loads(streams.out)
        assert row["input_error"] is None
        assert row["inspected"]["tools_with_schema"] == len(tools)
        assert row["verdict"] == ("FAIL" if code else "PASS")
        return row["structural_findings"], path.read_text(encoding="utf-8").splitlines()

    return run


@pytest.mark.parametrize("properties", ["not-an-object", None, False, True, [], ["x"], 0])
def test_bad_tool_does_not_hide_a_healthy_sibling(tools, scan, properties):
    schema = tools[1]["inputSchema"]
    schema["properties"] = properties
    with pytest.raises(SchemaError):
        Draft202012Validator.check_schema(schema)
    findings, lines = scan(tools, 1)
    (finding,) = findings
    assert (finding["code"], finding["severity"]) == ("H3", "high")
    assert finding["location"] == "tool:list_pickup_points.parameters.properties"
    assert finding["line"] == max(i for i, line in enumerate(lines, 1) if '"properties":' in line)
    assert "not-an-object" not in json.dumps(finding)


@pytest.mark.parametrize(
    "properties",
    [{}, {"accept": True, "decline": False}, {"properties": {"type": "object", "description": "Location attributes."}}],
)
def test_object_maps_and_boolean_property_schemas_remain_valid(tools, scan, properties):
    schema = tools[1]["inputSchema"]
    schema["properties"] = properties
    Draft202012Validator.check_schema(schema)
    assert scan(tools, 0)[0] == []
    del schema["properties"]
    assert scan(tools, 0)[0] == []


def test_nested_shape_error_keeps_the_next_tools_finding(tools, scan):
    tools[0]["inputSchema"]["properties"] = {
        "region": {"type": "object", "description": "Delivery area.", "properties": None}
    }
    tools[1]["inputSchema"] = {"type": "object", "required": ["missing"]}
    findings, lines = scan(tools, 1, envelope=True)
    assert [f["location"] for f in findings] == [
        "tool:parcel_status.parameters.region.properties",
        "tool:list_pickup_points.parameters.required",
    ]
    assert '"properties": null' in lines[findings[0]["line"] - 1]


def test_schema_error_does_not_imply_missing_required_fields(tools, scan):
    tools[1]["inputSchema"]["required"] = ["region"]
    findings, _ = scan(tools, 1)
    assert [f["location"] for f in findings] == ["tool:list_pickup_points.parameters.properties"]
