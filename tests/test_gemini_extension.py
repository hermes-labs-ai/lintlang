"""Contract tests for the root Gemini CLI extension."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from lintlang import __version__

ROOT = Path(__file__).parents[1]
HANDLER = ROOT / "hooks/lintlang_after_tool.py"
SCANNER_COMMAND = "uv run --quiet --no-project --with PyYAML==6.0.3 -- python"
# Gemini CLI runs hook commands with bash, or with PowerShell on Windows.
HOST_SHELLS = {
    "bash": ["-c"],
    "pwsh": ["-NoProfile", "-NonInteractive", "-Command"],
}


def _event(path: Path, *, tool_name: str = "replace", error: str | None = None) -> dict:
    return {
        "session_id": "test-session",
        "transcript_path": "/tmp/test-session.json",
        "cwd": str(path.parent),
        "hook_event_name": "AfterTool",
        "timestamp": "2026-09-03T00:00:00Z",
        "tool_name": tool_name,
        "tool_input": {"file_path": path.name},
        "tool_response": {"llmContent": "changed", "returnDisplay": "changed", "error": error},
    }


def _run_hook(path: Path, *, tool_name: str = "replace", error: str | None = None) -> dict:
    completed = subprocess.run(
        [sys.executable, str(HANDLER)],
        input=json.dumps(_event(path, tool_name=tool_name, error=error)),
        capture_output=True,
        check=True,
        text=True,
        env=os.environ.copy(),
    )
    return json.loads(completed.stdout)


def test_root_extension_declares_stable_bounded_hook_contract() -> None:
    manifest = json.loads((ROOT / "gemini-extension.json").read_text(encoding="utf-8"))
    config = json.loads((ROOT / "hooks/hooks.json").read_text(encoding="utf-8"))
    definition = config["hooks"]["AfterTool"][0]
    hook = definition["hooks"][0]

    assert manifest["name"] == "lintlang"
    assert manifest["version"] == __version__
    assert definition["matcher"] == "^(write_file|replace)$"
    assert hook["timeout"] == 30_000
    assert "${extensionPath}" in hook["command"]
    assert "PyYAML==6.0.3" in hook["command"]


def test_after_tool_returns_bounded_actionable_context(tmp_path: Path) -> None:
    target = tmp_path / "agent.yaml"
    target.write_text("tools:\n  - name: lookup\n    description: Get data\n", encoding="utf-8")

    output = _run_hook(target)

    specific = output["hookSpecificOutput"]
    assert specific["hookEventName"] == "AfterTool"
    assert "agent.yaml" in specific["additionalContext"]
    assert "Suggested repair:" in specific["additionalContext"]
    assert "evidence" not in specific["additionalContext"].lower()


def test_after_tool_is_silent_for_unsupported_file(tmp_path: Path) -> None:
    target = tmp_path / "module.js"
    target.write_text("export const value = 1;\n", encoding="utf-8")

    assert _run_hook(target, tool_name="write_file") == {}


def test_after_tool_is_silent_when_tool_failed(tmp_path: Path) -> None:
    target = tmp_path / "agent.yaml"
    target.write_text("tools: []\n", encoding="utf-8")

    assert _run_hook(target, error="write failed") == {}


def _configured_command() -> str:
    config = json.loads((ROOT / "hooks/hooks.json").read_text(encoding="utf-8"))
    command = config["hooks"]["AfterTool"][0]["hooks"][0]["command"]
    return command.replace("${extensionPath}", str(ROOT)).replace("${/}", os.sep)


def _start_configured_hook(shell: str, tmp_path: Path, uv: str | None) -> subprocess.Popen[str]:
    """Start the command from hooks.json as the host does, with only a stub uv on PATH."""
    executable = shutil.which(shell)
    if os.name == "nt" or executable is None:
        pytest.skip(f"needs {shell} on a POSIX host")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("bash", "sleep"):
        (bin_dir / tool).symlink_to(shutil.which(tool))
    if uv is not None:
        (bin_dir / "uv").write_text(f"#!{shutil.which('bash')}\n{uv}\n", encoding="utf-8")
        (bin_dir / "uv").chmod(0o755)
    command = _configured_command()
    if shell == "pwsh":
        command += "; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }"  # appended by the host
    return subprocess.Popen(
        [executable, *HOST_SHELLS[shell], command],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        env={"PATH": str(bin_dir), "HOME": str(tmp_path), "TMPDIR": str(tmp_path)},
    )


# Accepts exactly the scanner command, then runs the handler with the test interpreter.
WORKING_UV = "\n".join([
    f'[ "$*" = "{SCANNER_COMMAND.removeprefix("uv ")} $8" ] || exit 64',
    f"exec '{sys.executable}' \"$8\"",
])


@pytest.mark.parametrize("shell", HOST_SHELLS)
@pytest.mark.parametrize(
    ("uv", "reason"),
    [
        (None, "not found on PATH"),
        ("echo 'error: No interpreter found' >&2; exit 2", "could not run the scanner"),
        ("exit 1", "could not run the scanner"),
    ],
    ids=["uv-missing", "uv-exits-2", "uv-exits-1"],
)
def test_launcher_failure_keeps_the_edit_result_and_says_the_scan_was_skipped(
    tmp_path: Path, shell: str, uv: str | None, reason: str,
) -> None:
    target = tmp_path / "notes.md"
    target.write_text("Return the result as JSON and Markdown.\n", encoding="utf-8")
    before = target.read_bytes()

    process = _start_configured_hook(shell, tmp_path, uv)
    stdout, stderr = process.communicate(json.dumps(_event(target)), timeout=60)

    # Gemini CLI replaces the tool result unless the hook exits 0 or 1.
    assert process.returncode == 0, stderr
    output = json.loads(stdout)
    assert output.keys() == {"systemMessage", "hookSpecificOutput"}
    context = output["hookSpecificOutput"]["additionalContext"]
    assert output["hookSpecificOutput"]["hookEventName"] == "AfterTool"
    assert output["systemMessage"] == context
    assert context.startswith("LintLang did not check this file because uv ")
    assert reason in context
    assert target.read_bytes() == before


@pytest.mark.parametrize("shell", HOST_SHELLS)
def test_configured_command_returns_scanner_output_unchanged(tmp_path: Path, shell: str) -> None:
    target = tmp_path / "notes.md"
    target.write_text("Return the result as JSON and Markdown.\n", encoding="utf-8")

    process = _start_configured_hook(shell, tmp_path, WORKING_UV)
    stdout, stderr = process.communicate(json.dumps(_event(target)), timeout=60)

    assert process.returncode == 0, stderr
    assert json.loads(stdout) == _run_hook(target)
    assert "H6" in stdout


def test_host_timeout_stops_a_stuck_launcher(tmp_path: Path) -> None:
    process = _start_configured_hook("bash", tmp_path, ': > "$HOME/started"; exec sleep 60')
    deadline = time.monotonic() + 10
    while not (tmp_path / "started").exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert (tmp_path / "started").exists()

    # Gemini CLI signals only the shell, then waits until nothing holds the hook's pipes.
    process.send_signal(signal.SIGTERM)
    process.communicate(timeout=10)


def test_cancellation_immediately_after_uv_starts() -> None:
    bash = shutil.which("bash")
    if os.name == "nt" or bash is None:
        pytest.skip("needs bash on a POSIX host")

    # DEBUG runs before the next command, even before the shell can copy $! to a variable.
    probe = """
    python=$2
    uv() { exec "$python" -c 'import time; time.sleep(0.5); print("still running")'; }
    set -T
    trap 'if [[ -n $! ]]; then trap - DEBUG; kill -TERM "$$"; fi' DEBUG
    source "$1"
    """
    result = subprocess.run(
        [bash, "-c", probe, "bash", str(HANDLER.with_suffix(".sh")), sys.executable],
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode == 1, result.stderr
    assert result.stdout == ""


def test_both_launchers_run_the_same_pinned_scanner() -> None:
    assert SCANNER_COMMAND in (ROOT / "hooks/lintlang_after_tool.sh").read_text(encoding="utf-8")
    assert SCANNER_COMMAND in _configured_command()
