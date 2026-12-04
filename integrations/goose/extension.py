"""Serve a read-only LintLang tool for one bundled Goose example catalog."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

SAMPLES = Path(__file__).resolve().parent / "samples"
TOOL = {
    "name": "audit_catalog",
    "description": "Scan the selected bundled tool catalog and return its structural verdict and finding codes.",
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
}


def audit(catalog: Path) -> dict:
    source = catalog.read_bytes()
    scan = subprocess.run(
        [
            sys.executable,
            "-m",
            "lintlang",
            "scan",
            "-",
            "--stdin-filename",
            "catalog.json",
            "--format",
            "json",
            "--fail-on",
            "fail",
        ],
        input=source,
        capture_output=True,
        check=False,
        timeout=10,
    )
    scans = json.loads(scan.stdout)
    if len(scans) != 1 or scan.returncode not in (0, 1) or scans[0]["input_error"] is not None:
        raise ValueError("Expected one completed structural scan")
    result = scans[0]
    return {
        "sample": catalog.name,
        "sha256": hashlib.sha256(source).hexdigest(),
        "verdict": result["verdict"],
        "exit": scan.returncode,
        "inspected": result["inspected"],
        "findings": [finding["code"] for finding in result["structural_findings"]],
    }


def serve(catalog: Path) -> None:
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        reply = {"jsonrpc": "2.0", "id": request["id"]}
        params = request.get("params") or {}
        match request["method"]:
            case "initialize":
                reply["result"] = {
                    "protocolVersion": params["protocolVersion"],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "lintlang-catalog-audit-example", "version": "1"},
                }
            case "tools/list":
                reply["result"] = {"tools": [TOOL]}
            case "tools/call":
                if params.get("name") != TOOL["name"] or params.get("arguments", {}) != {}:
                    reply["error"] = {"code": -32602, "message": "Select audit_catalog with no arguments"}
                else:
                    try:
                        report = json.dumps(audit(catalog))
                        reply["result"] = {"content": [{"type": "text", "text": report}]}
                    except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError):
                        reply["result"] = {
                            "isError": True,
                            "content": [{"type": "text", "text": "LintLang did not complete the audit."}],
                        }
            case "ping":
                reply["result"] = {}
            case _:
                reply["error"] = {"code": -32601, "message": "Unsupported method"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sample", choices=("unclear", "clear"))
    selected = parser.parse_args().sample
    serve(SAMPLES / f"{selected}.json")
