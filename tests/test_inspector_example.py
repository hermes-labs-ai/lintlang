"""Keep the paired tool descriptions and synthetic trace aligned, offline."""

import json
import subprocess
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "examples" / "mcp-inspector"


def test_only_descriptions_change_while_recorded_call_stays_declared():
    trace = json.loads((DEMO / "profile.otlp.json").read_text(encoding="utf-8"))
    span, = trace["resourceSpans"][0]["scopeSpans"][0]["spans"]
    attrs = {a["key"]: a["value"]["stringValue"] for a in span["attributes"]}
    assert attrs["gen_ai.tool.name"] == "get_user_info"
    assert json.loads(attrs["gen_ai.tool.call.result"]) == {"display_name": "Example"}

    catalogs = []
    for filename, code, verdict, findings in [
        ("ambiguous.json", 1, "REVIEW", ["H1.6"]),
        ("clear.json", 0, "PASS", []),
    ]:
        path = DEMO / filename
        tools = json.loads(path.read_text(encoding="utf-8"))["result"]["tools"]
        assert [t["name"] for t in tools] == ["get_user_info", "fetch_user_data"]
        catalogs.append([{k: v for k, v in t.items() if k != "description"} for t in tools])
        check = subprocess.run(
            [sys.executable, "-m", "lintlang", "scan", str(path), "--fail-on", "review", "--format", "json"],
            capture_output=True, text=True, timeout=30,
        )
        assert check.returncode == code, check.stderr
        report, = json.loads(check.stdout)
        assert report["verdict"] == verdict
        assert report["inspected"]["tools_with_schema"] == 2
        assert report["not_inspected"] == []
        assert [f["code"] for f in report["structural_findings"]] == findings
    assert catalogs[0] == catalogs[1]


def test_nullable_greeting_distinguishes_omission_from_null(tmp_path):
    example = DEMO / "nullable.json"
    catalog = json.loads(example.read_text(encoding="utf-8"))
    schema = catalog["result"]["tools"][0]["inputSchema"]
    for change in ("original", "description", "optional"):
        if change == "description":
            schema["properties"]["first_name"]["description"] = (
                "Always include first_name. Send null when the name is unknown."
            )
        if change == "optional":
            schema["required"].remove("first_name")
        path = tmp_path / "example.json"
        path.write_text(json.dumps(catalog), encoding="utf-8")
        check = subprocess.run(
            [sys.executable, "-m", "lintlang", "scan", str(path), "--format", "json"],
            capture_output=True, text=True, timeout=30, check=True,
        )
        report, = json.loads(check.stdout)
        assert report["verdict"] == "PASS"
        assert report["inspected"]["tools_with_schema"] == 1
        command = [sys.executable, str(DEMO / "check_greeting.py")]
        if change != "original":
            command.append(str(path))
        run = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=30, check=True)
        assert run.stdout.splitlines() == [
            "{} valid" if change == "optional" else "{} invalid",
            '{"first_name": null} valid',
            '{"first_name": "Sam"} valid',
        ]


def test_statement_example_separates_selection_result_and_answer(tmp_path):
    run = subprocess.run(
        [sys.executable, str(DEMO / "check_statement.py")],
        cwd=tmp_path, capture_output=True, text=True, timeout=10, check=True,
    )
    assert run.stdout.splitlines() == [
        "Directory lookup: check tool choice",
        "Total from billing: check tool result",
        "Total in reply: check final answer",
        "Swapped charges: check final answer",
        "Itemized reply: match",
    ]
