"""Replay a scanner upgrade against a fictional skill in a temporary directory."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

OLD, NEW = "0.8.3", "0.10.0"
REVIEWED = """---
name: invoice
description: Extract item totals from a receipt when a user requests a summary.
---
Return the total for the requested receipt.
"""


def scan(root, version, *options, expected_exit=0):
    result = subprocess.run(
        [
            "uvx", "--python", "3.13", "--from", f"lintlang=={version}",
            "--with", "PyYAML==6.0.3", "lintlang", "scan", "receipt",
            "--format", "json", *options,
        ],
        cwd=root, capture_output=True, timeout=120,
    )
    if result.returncode != expected_exit:
        raise RuntimeError(f"Unexpected exit {result.returncode}: {result.stderr.decode(errors='replace')}")
    (row,) = json.loads(result.stdout)
    if (Path(row["file"]) != Path("receipt/SKILL.md") or row["input_error"]
            or row["skipped"] or row["not_inspected"] or not row["inspected"].get("instructions")):
        raise RuntimeError("Expected a complete scan of the receipt skill.")
    return row


def gate(root, version, baseline, *, suppressed, visible):
    code = 1 if visible else 0
    row = scan(root, version, "--baseline", baseline, "--fail-on", "review", expected_exit=code)
    findings = sorted(f["code"] for f in row["structural_findings"])
    verdict = "FAIL" if "H2" in visible else "REVIEW" if visible else "PASS"
    if (row["verdict"] != verdict or row["baseline"]["suppressed"] != suppressed
            or findings != sorted(visible)):
        raise RuntimeError(f"Unexpected gate result for {version} with {baseline}.")
    print(version, baseline, row["verdict"], ", ".join(findings) or "none", f"exit {code}", sep=" | ")


def replay(root):
    skill = root / "receipt" / "SKILL.md"
    skill.parent.mkdir()
    skill.write_text(REVIEWED, encoding="utf-8")
    old = scan(root, OLD, "--write-baseline", "old.json")
    gate(root, OLD, "old.json", suppressed=1, visible=[])
    gate(root, NEW, "old.json", suppressed=0, visible=["H1.9"])

    # Only the reviewed revision supplies the candidate baseline.
    new = scan(root, NEW, "--write-baseline", "candidate.json")
    (before,), (after,) = old["structural_findings"], new["structural_findings"]
    if (before["code"] != "H1.9" or before["description"] == after["description"]
            or any(before[k] != after[k] for k in ("code", "severity", "location", "evidence"))):
        raise RuntimeError("Expected only the description to change among fingerprint fields.")
    gate(root, NEW, "candidate.json", suppressed=1, visible=[])

    skill.write_text(REVIEWED + "If the request fails, keep retrying until it succeeds.\n", encoding="utf-8")
    gate(root, NEW, "old.json", suppressed=0, visible=["H1.9", "H2"])
    gate(root, NEW, "candidate.json", suppressed=1, visible=["H2"])


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        replay(Path(directory))
