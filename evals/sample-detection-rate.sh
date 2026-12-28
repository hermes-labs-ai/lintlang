#!/bin/bash
# Regression check on bundled fixtures. These examples do not measure
# accuracy or the false-positive rate on external projects.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 - <<'PY'
import json
import subprocess

for fixture, verdict in (
    ("bad_agent_config.json", "FAIL"),
    ("bad_system_prompt.txt", "FAIL"),
    ("bad_tool_descriptions.yaml", "FAIL"),
    ("mixed_issues.yaml", "FAIL"),
    ("clean_config.yaml", "PASS"),
):
    path = f"samples/{fixture}"
    result = subprocess.run(
        ["lintlang", "scan", path, "--format", "json", "--fail-on", "fail"],
        capture_output=True, timeout=30,
    )
    try:
        [row] = json.loads(result.stdout)
    except (ValueError, TypeError) as exc:
        raise SystemExit(f"{path}: expected a single JSON result, exit {result.returncode}") from exc
    findings = row["structural_findings"]
    blocked = verdict == "FAIL"
    if (
        row["file"] != path or row["verdict"] != verdict or row["input_error"]
        or row["skipped"] or row["not_inspected"] or result.returncode != int(blocked)
        or any(f["severity"] in {"critical", "high"} for f in findings) != blocked
        or (not blocked and findings)
    ):
        raise SystemExit(f"{path}: expected full inspection, {verdict} and exit {int(blocked)}, "
                         f"got {row['verdict']} and exit {result.returncode}")
    print(f"{path}: {verdict} (exit {result.returncode})")
PY
