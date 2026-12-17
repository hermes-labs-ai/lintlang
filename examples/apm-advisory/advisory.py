"""Produce advisory SARIF from a fresh, single-file LintLang scan for Microsoft APM."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path


def report(name: str) -> str:
    path = Path(name)
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\.(yaml|yml|json)", name) or path.is_symlink() or not path.is_file():
        raise ValueError("Use a local YAML or JSON filename without directories, spaces or symlinks.")

    scan = subprocess.run(
        [sys.executable, "-I", "-m", "lintlang", "scan", "--format", "sarif", "--", name],
        stdout=subprocess.PIPE,
        check=True,
        timeout=30,
        env={k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ},
    )
    data = json.loads(scan.stdout)
    [run] = data["runs"]
    [invocation] = run["invocations"]
    driver = run["tool"]["driver"]
    if driver["name"] != "LintLang" or driver["semanticVersion"] != "0.10.0":
        raise ValueError("Install lintlang==0.10.0 for this example.")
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
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f"No advisory report produced. {error}")
