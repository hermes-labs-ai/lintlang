"""Exercise real process streams under legacy encodings, with no UTF-8 mode."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("encoding", ["cp1252", "ascii"])
@pytest.mark.parametrize("report", ["terminal", "markdown", "json"])
def test_redirected_scan_survives_a_legacy_code_page(tmp_path, report, encoding):
    path = tmp_path / "工具.yaml"
    source = Path(__file__).resolve().parents[1]
    path.write_bytes((source / "samples/bad_tool_descriptions.yaml").read_bytes())
    env = dict(os.environ, PYTHONPATH=str(source / "src"), PYTHONUTF8="0", PYTHONIOENCODING=encoding)
    completed = subprocess.run(
        [sys.executable, "-m", "lintlang", "scan", path.name, "--format", report, "--fail-on", "fail"],
        cwd=tmp_path, env=env, capture_output=True, check=False,
    )
    assert completed.returncode == 1
    diagnostic = completed.stderr.decode("utf-8")
    assert "Traceback" not in diagnostic
    assert path.name in diagnostic
    output = completed.stdout.decode("utf-8")
    if report == "json":
        [item] = json.loads(output)
        assert item["verdict"] == "FAIL" and item["file"] == path.name
    else:
        assert path.name in output and "FAIL" in output


def test_programmatic_scan_restores_original_legacy_streams(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"), PYTHONIOENCODING="cp1252")
    code = """
import sys
from lintlang.cli import main
before = [(s.encoding, s.errors) for s in (sys.stdout, sys.stderr)]
assert main(["patterns"]) == 0
assert [(s.encoding, s.errors) for s in (sys.stdout, sys.stderr)] == before
"""
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert "─" in result.stdout.decode("utf-8")
