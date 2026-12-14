"""GitLab must retain the findings of every interpretation of an artifact."""

import json
from itertools import permutations
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.gitlab import format_gitlab
from lintlang.models import Finding, Severity, SourceRegion
from lintlang.scanner import input_error_result


def test_clean_text_alias_cannot_hide_yaml_findings(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path(".git").mkdir()
    Path("agent.yaml").write_text(
        "tools:\n  - name: order_status\n    description: Handle\n"
        "    parameters: {type: object, properties: {}}\n", encoding="utf-8",
    )
    try:
        Path("prompt.txt").symlink_to("agent.yaml")
    except OSError as error:
        pytest.skip(f"Cannot create symlink: {error}")

    def scan(*args):
        assert main(["scan", *args, "--format", "gitlab", "--fail-on", "review"]) == 1
        return json.loads(capsys.readouterr().out)

    expected = scan("agent.yaml")
    assert expected and all(item["location"]["path"] == "agent.yaml" for item in expected)
    assert scan("prompt.txt", "agent.yaml") == scan("agent.yaml", "prompt.txt") == expected
    assert scan("prompt.txt", "--discover", ".") == expected


def test_overlapping_views_preserve_repeats_and_omissions(tmp_path):
    def view(*lines):
        result = input_error_result(tmp_path / "agent.md", "fixture")
        result.input_error = None
        result.structural_findings = [
            Finding("H2", "Constraints", Severity.HIGH, "prompt", "Missing bound", "Set a limit",
                    source_region=SourceRegion(line, line) if line else None)
            for line in lines
        ]
        return result

    views = {"a": view(1, 1, 4), "b": view(4, 9, None), "c": view(1, None, None)}
    expected = format_gitlab({"all": view(1, 1, 4, 9, None, None)}, repository_root=tmp_path)
    assert expected[1] == 2
    assert len({item["fingerprint"] for item in json.loads(expected[0])}) == 4
    for order in permutations(views.items()):
        assert format_gitlab(dict(order), repository_root=tmp_path) == expected


def test_swept_input_error_cannot_be_represented_in_gitlab(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path(".git").mkdir()
    Path("valid.yaml").write_text("system_prompt: Return JSON.")
    Path("broken.json").write_text("{")
    assert main(["scan", ".", "--format", "gitlab"]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out) == []
    assert "Input error" in captured.err and "broken.json" in captured.err
