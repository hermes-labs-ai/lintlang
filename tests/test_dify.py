import io
import json
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.report import compute_verdict
from lintlang.scanner import scan_source

SAMPLE = Path(__file__).parents[1] / "samples/dify-order-status.yml"


def test_dify_draft_stdin_agrees_with_named_export_and_retains_line(monkeypatch, capsys):
    text = SAMPLE.read_text(encoding="utf-8")
    line = text.splitlines().index("                Retry until success.") + 1
    flags = ["scan", "--format", "json", "--fail-on", "fail"]
    assert main([*flags, str(SAMPLE)]) == 1
    [file_result] = json.loads(capsys.readouterr().out)
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    assert main([*flags, "--stdin-filename", str(SAMPLE), "--", "-"]) == 1
    [stdin_result] = json.loads(capsys.readouterr().out)
    assert file_result == stdin_result
    assert file_result["verdict"] == "FAIL"
    assert file_result["inspected"]["nested_prompts"] == 1
    [finding] = file_result["structural_findings"]
    assert (finding["code"], finding["location"], finding["line"]) == (
        "H2", "workflow.graph.nodes[1].data.prompt_template[0].text", line,
    )


def test_dify_prompt_edits_clear_the_finding_without_hiding_coverage():
    fixed = SAMPLE.read_text(encoding="utf-8").replace(
        "Retry until success.", "Retry at most three times. If all attempts fail, return an error."
    )
    result = scan_source(fixed, "order-status.yml", explicit=True)
    assert result.inspected["nested_prompts"] == 1
    assert compute_verdict(result) == "PASS"


def test_dify_sarif_points_to_the_workflow_yaml(monkeypatch, capsys):
    monkeypatch.chdir(SAMPLE.parents[1])
    expected_line = SAMPLE.read_text(encoding="utf-8").splitlines().index("                Retry until success.") + 1
    assert main(["scan", "--format", "sarif", "--", "samples/dify-order-status.yml"]) == 0
    [finding] = json.loads(capsys.readouterr().out)["runs"][0]["results"]
    [location] = finding["locations"]
    physical = location["physicalLocation"]
    assert physical["artifactLocation"]["uri"] == "samples/dify-order-status.yml"
    assert physical["region"]["startLine"] == expected_line


def test_dify_chatflow_keeps_prompt_boundaries_and_active_edition():
    text = """\
kind: app
version: 0.3.1
app: {mode: advanced-chat}
workflow:
  graph:
    nodes:
      - data:
          type: llm
          prompt_template:
            - role: system
              text: Return JSON.
            - role: user
              text: Retry until success.
      - data:
          type: llm
          memory:
            query_prompt_template: Repeat indefinitely without a retry bound or any fallback.
          prompt_template:
            text: Retry until success.
            edition_type: jinja2
            jinja2_text: |-
              Return a Markdown table for {{ entity }}.
              Retry until success.
      - data:
          type: template-transform
          prompt_template: {text: Retry until success.}
"""
    result = scan_source(text, "chatflow.yaml", explicit=True)
    assert result.inspected["nested_prompts"] == 2
    [finding] = result.structural_findings
    assert finding.code == "H2"
    assert finding.location == "workflow.graph.nodes[1].data.prompt_template.jinja2_text"
    assert finding.source_region is not None
    assert text.splitlines()[finding.source_region.start_line - 1].strip() == "Retry until success."
    assert finding.offset is not None and finding.offset > len("Return JSON.")


@pytest.mark.parametrize("graph", ["graph: {}", "graph: {nodes: false}"])
def test_dify_malformed_graph_is_an_input_error(graph):
    result = scan_source(
        f"kind: app\nversion: 0.3.1\napp: {{mode: workflow}}\nworkflow:\n  {graph}\n", "broken.yml", explicit=True
    )
    assert "workflow.graph.nodes list" in result.input_error
    assert compute_verdict(result) == "ERROR"


def test_dify_app_without_system_or_completion_prompts_has_no_coverage():
    doc = """\
kind: app
version: 0.3.1
app: {mode: workflow}
workflow:
  graph:
    nodes:
      - data:
          type: llm
          prompt_template:
            - {role: user, text: Retry until success.}
      - data: {type: start}
"""
    result = scan_source(doc, "user-only.yml", explicit=True)
    assert result.inspected == {}
    assert "no nonempty system or completion prompt" in result.skipped
