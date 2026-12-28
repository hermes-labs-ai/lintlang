"""Produce advisory SARIF from a fresh, single-file LintLang scan for Microsoft APM."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

from lintlang import __version__
from lintlang.parsers import parse_source

PINNED = "0.10.0"


def unique_mapping(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate key. Use each mapping key only once.")
        result[key] = value
    return result


def check_keys(text: str, path: Path) -> None:
    # Inspect authored pairs before the scanner can collapse duplicate keys.
    if path.suffix == ".json":
        json.loads(text, object_pairs_hook=unique_mapping)
        return

    # Match the pinned parser’s key normalization without constructing mappings.
    try:
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if getattr(event, "anchor", None) is not None or getattr(event, "tag", None) is not None:
                raise ValueError("Use plain YAML without anchors, aliases or explicit tags.")
        pending = [yaml.compose(text, Loader=yaml.SafeLoader)]
    except yaml.YAMLError as error:
        raise ValueError("Invalid YAML input.") from error
    while pending:
        node = pending.pop()
        if isinstance(node, yaml.MappingNode):
            pairs = []
            for key, value in node.value:
                if not isinstance(key, yaml.ScalarNode) or key.tag != "tag:yaml.org,2002:str":
                    raise ValueError("Use string keys without YAML merges.")
                # Escaped UTF-16 pairs and literal characters can denote the same key.
                normalized = key.value.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
                pairs.append((normalized, value))
            pending.extend(unique_mapping(pairs).values())
        elif isinstance(node, yaml.SequenceNode):
            pending.extend(node.value)


def scan_file(name: str, fmt: str):
    scan = subprocess.run(
        [sys.executable, "-I", "-m", "lintlang", "scan", "--format", fmt, "--", name],
        stdout=subprocess.PIPE,
        check=True,
        timeout=30,
        env={k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ},
    )
    return json.loads(scan.stdout)


def report(name: str) -> str:
    if __version__ != PINNED:
        raise ValueError(f"Install lintlang=={PINNED} for this example.")
    path = Path(name)
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\.(yaml|yml|json)", name) or path.is_symlink() or not path.is_file():
        raise ValueError("Use a local YAML or JSON filename without directories, spaces or symlinks.")

    if path.stat().st_size > 1024 * 1024:
        raise ValueError("Use an example of at most 1 MiB.")
    source = path.read_bytes()
    check_keys(source.decode("utf-8"), path)
    [coverage] = scan_file(name, "json")
    if coverage["not_inspected"]:
        raise ValueError("Incomplete inspection. Check the LintLang JSON report before importing.")
    # Use the pinned scanner's parser and compare the actual source paths.
    # One unrelated tool elsewhere in the file can give the right count.
    config = parse_source(source.decode("utf-8"), path)
    tools = config.raw.get("tools")
    if not isinstance(tools, list) or not tools or not all(
        isinstance(tool, dict) and isinstance(tool.get("name"), str) and tool["name"].strip() for tool in tools
    ):
        raise ValueError("Expected a top-level tools list with a name on each entry.")
    if coverage["inspected"].get("tools") != len(tools):
        raise ValueError("Tool count mismatch. Check the LintLang JSON report before importing.")

    expected = [(f"tools[{i}]", entry["name"]) for i, entry in enumerate(tools)]
    if len({name for _, name in expected}) != len(expected):
        raise ValueError("Use distinct tool names.")
    if [(tool.source_path, tool.name) for tool in config.tools] != expected:
        raise ValueError("Tool paths or names differ from the declared list.")

    # A literal key such as "tools[0]" can collide with a flattened list path.
    if set(config.raw) != {"tools"}:
        raise ValueError("Use only the tools list at the document root.")
    for tool in tools:
        if set(tool) - {"name", "description", "parameters"}:
            raise ValueError("Use plain tool entries with name, description and optional parameters.")
        if not isinstance(tool.get("description", ""), str) or not isinstance(tool.get("parameters", {}), dict):
            raise ValueError("Use a string description and a parameters object.")

    data = scan_file(name, "sarif")
    if path.read_bytes() != source:
        raise ValueError("The input changed during inspection.")
    [run] = data["runs"]
    [invocation] = run["invocations"]
    driver = run["tool"]["driver"]
    if (
        driver["name"] != "LintLang"
        or driver["semanticVersion"] != PINNED.replace("rc", "-rc.")
        or driver.get("version", PINNED) != PINNED
    ):
        raise ValueError(f"Install lintlang=={PINNED} for this example.")
    if invocation.get("executionSuccessful") is not True or invocation.get("toolExecutionNotifications"):
        raise ValueError("Incomplete inspection. Check the LintLang JSON report before importing.")

    # Only LintLang produced these results. Never process APM's combined report.
    for item in run["results"]:
        level = item["level"]
        item["message"]["text"] = f"LintLang {item['ruleId']} (original SARIF {level}) {item['message']['text']}"
        item["level"] = "note"
    return json.dumps(data, indent=2)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -I advisory.py tool.yaml")
    try:
        print(report(sys.argv[1]))
    except (OSError, ValueError, KeyError, TypeError, RecursionError, yaml.YAMLError, subprocess.SubprocessError) as error:
        sys.exit(f"No advisory report produced. {error}")
