import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_opencode_adapter_is_bounded():
    plugin = (ROOT / "integrations/opencode/lintlang.js").read_text()
    assert '"tool.execute.after"' in plugin
    assert "MAX_FINDINGS = 8" in plugin


def test_opencode_adapter_reports_input_error_before_skipped_metadata():
    plugin = (ROOT / "integrations/opencode/lintlang.js").read_text()

    assert plugin.index("if (result.input_error)") < plugin.index("if (result.skipped)")


def test_opencode_v2_adapter(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("OpenCode V2 adapter checks require Node.js")
    harness = ROOT / "tests/test_opencode_plugin_v2.mjs"
    completed = subprocess.run([node, str(harness), str(tmp_path)], capture_output=True, text=True, timeout=35)
    assert completed.returncode == 0, completed.stdout + completed.stderr
