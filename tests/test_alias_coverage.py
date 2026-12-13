"""An alias may select a different parser for the same bytes."""
import json
from pathlib import Path

import pytest

from lintlang.baseline import SCHEMA
from lintlang.cli import main


def link(name, target):
    try:
        Path(name).symlink_to(target)
    except OSError as error:
        pytest.skip(f"Cannot create symlink: {error}")


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path(".git").mkdir()
    Path("agent.yaml").write_text(
        "tools:\n  - name: order_status\n    description: Handle\n"
        "    parameters: {type: object, properties: {}}\n",
        encoding="utf-8",
    )
    Path("base.json").write_text(json.dumps({"schema": SCHEMA, "generator": "test", "entries": []}))
    return tmp_path


def scan(capsys, *args):
    gate = [] if "--write-baseline" in args else ["--fail-on", "review"]
    status = main(["scan", *args, *gate, "--format", "json"])
    return status, json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("option", [("--baseline", "base.json"), ("--write-baseline", "new.json")])
@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("kind", ["extension", "name"])
def test_baseline_refuses_ambiguous_aliases(project, capsys, option, reverse, kind):
    if kind == "extension":
        target, alias = "agent.yaml", "prompt.txt"
    else:
        target, alias = "SKILL.md", "AGENTS.md"
        Path(target).write_text("---\nname: lookup\ndescription: Handle\n---\n# Lookup\n", encoding="utf-8")
    link(alias, target)
    paths = [alias, target] if reverse else [target, alias]
    code, rows = scan(capsys, *paths, *option)
    assert code == 1
    assert any(row["verdict"] == "ERROR" and "alias" in row["input_error"].lower() for row in rows)
    assert not Path("new.json").exists()


def test_explicit_alias_does_not_hide_discovered_parser(project, capsys):
    link("prompt.txt", "agent.yaml")
    code, rows = scan(capsys, "prompt.txt", "--discover", ".")
    assert code == 1
    assert {r["file"]: r["verdict"] for r in rows} == {"prompt.txt": "PASS", "agent.yaml": "FAIL"}
    code, rows = scan(capsys, "prompt.txt", "--discover", ".", "--write-baseline", "new.json")
    assert code == 1 and not Path("new.json").exists()


@pytest.mark.parametrize("file", ["agent.yaml", "pipeline.py"])
def test_equivalent_views_keep_one_allowance(project, capsys, file):
    if file.endswith(".py"):
        Path(file).write_text("CONFIDENCE_THRESHOLD = 0.75\n")
    alias = "alias" + Path(file).suffix
    link(alias, file)
    code, rows = scan(capsys, alias, str(project / file), "--write-baseline", "new.json")
    assert code == 0 and len(rows) == 1
    size = len(rows[0]["structural_findings"])
    assert size > 0
    code, rows = scan(capsys, file, alias, "--baseline", "new.json")
    assert code == 0 and len(rows) == 1
    assert rows[0]["baseline"]["suppressed"] == size


@pytest.mark.parametrize("position", [None, 0, 1])
def test_discovery_keeps_one_row_for_equivalent_directory_alias(project, capsys, position):
    Path("real").mkdir()
    Path("agent.yaml").rename("real/agent.yaml")
    try:
        Path("link").symlink_to("real", target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Cannot create directory symlink: {error}")
    explicit = str(Path("link/agent.yaml"))
    inputs = [explicit]
    if position is not None:
        link("prompt.txt", "real/agent.yaml")
        inputs.insert(position, "prompt.txt")
    code, rows = scan(capsys, *inputs, "--discover", "real")
    assert code == 1
    assert [row["file"] for row in rows] == inputs
