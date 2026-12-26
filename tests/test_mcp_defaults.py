"""Exercise the saved-catalog example without a server."""

import json
import subprocess
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "examples" / "mcp-inspector"
SAMPLE = DEMO / "shipments.json"


def run(catalog, *args):
    return subprocess.run(
        [sys.executable, str(DEMO / "check_defaults.py"), str(catalog), "list_shipments", *args],
        capture_output=True, text=True, timeout=30,
    )


def test_shipment_defaults_and_repair(tmp_path):
    before = SAMPLE.read_bytes()
    result = run(SAMPLE)
    assert result.returncode == 1
    assert result.stdout.splitlines() == [
        "Original arguments valid", 'Fill "include_returns" invalid',
        'Fill "order" invalid', "Fill all omitted defaults invalid",
    ]
    assert SAMPLE.read_bytes() == before
    page = json.loads(before)["result"]
    props = page["tools"][0]["inputSchema"]["properties"]
    props["include_returns"]["default"] = False
    props["order"]["default"] = "newest"
    fixed = tmp_path / "fixed.json"
    fixed.write_text(json.dumps(page))
    result = run(fixed)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "Original arguments valid", 'Fill "include_returns" valid',
        'Fill "order" valid', "Fill all omitted defaults valid",
    ]


def test_combined_failure_and_explicit_values(tmp_path):
    page = json.loads(SAMPLE.read_bytes())
    schema = page["result"]["tools"][0]["inputSchema"]
    schema.update(properties={"left": {"default": None}, "right": {"default": False}},
                  maxProperties=1)
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(page))
    result = run(path)
    assert result.returncode == 1
    assert result.stdout.splitlines() == [
        "Original arguments valid", 'Fill "left" valid', 'Fill "right" valid',
        "Fill all omitted defaults invalid",
    ]
    args = tmp_path / "args.json"
    args.write_text('{"left":null}')
    result = run(path, "--arguments", str(args))
    assert result.returncode == 1
    assert result.stdout.splitlines() == [
        "Original arguments valid", 'Fill "right" invalid', "Fill all omitted defaults invalid",
    ]


def test_invalid_baseline_and_ambiguous_catalog_stop_without_results(tmp_path):
    args = tmp_path / "args.json"
    args.write_text('{"order":"private-example"}')
    result = run(SAMPLE, "--arguments", str(args))
    assert result.returncode == 2 and not result.stdout
    assert "private-example" not in result.stderr
    tool = json.loads(SAMPLE.read_bytes())["result"]["tools"][0]
    path = tmp_path / "catalog.json"
    for bad in [
        {"tools": []}, {"tools": [tool, tool]}, {"tools": [tool], "nextCursor": "more"},
        {"tools": [dict(tool, inputSchema={"type": "object"})]},
        {"tools": [dict(tool, inputSchema={"type": "object", "properties": []})]},
    ]:
        path.write_text(json.dumps(bad))
        result = run(path)
        assert result.returncode == 2 and not result.stdout
    path.write_text('{"tools": [], "tools": []}')
    assert "Duplicate JSON key" in run(path).stderr


def test_unavailable_reference_stops_before_printing_partial_results(tmp_path):
    page = json.loads(SAMPLE.read_bytes())
    schema = page["result"]["tools"][0]["inputSchema"]
    schema["properties"]["order"] = {"$ref": "urn:example:unknown", "default": "newest"}
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(page))
    result = run(path)
    assert result.returncode == 2 and not result.stdout
    assert "references" in result.stderr


def test_exact_decimal_defaults_and_arguments(tmp_path):
    path = tmp_path / "catalog.json"
    args = tmp_path / "args.json"
    args.write_text('{"step":0.3}')
    path.write_text("""{"tools":[{"name":"list_shipments","inputSchema":{
      "type":"object","properties":{
        "step":{"multipleOf":0.1},
        "copy":{"default":0.3,"multipleOf":0.1},
        "tiny":{"default":1e-400,"maximum":0},
        "count":{"default":1.0,"type":"integer"}
      }
    }}]}""")
    result = run(path, "--arguments", str(args))
    assert result.returncode == 1, result.stderr
    assert result.stdout.splitlines() == [
        "Original arguments valid", 'Fill "copy" valid', 'Fill "tiny" invalid',
        'Fill "count" valid', "Fill all omitted defaults invalid",
    ]
    for value in ("Infinity", "NaN", "1e999999999"):
        args.write_text('{"step":' + value + '}')
        result = run(path, "--arguments", str(args))
        assert result.returncode == 2 and not result.stdout
