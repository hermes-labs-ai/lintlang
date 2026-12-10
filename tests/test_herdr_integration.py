"""Keep the Herdr wrapper's input and popup boundaries explicit."""

import json
import os
import runpy
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Herdr plugin targets macOS and Linux")
PLUGIN = Path(__file__).resolve().parents[1] / "integrations/herdr/scan.py"


@pytest.fixture
def checkout(tmp_path):
    directory = tmp_path.resolve() / "checkout with spaces"
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    subprocess.run(["git", "init", "-q", str(directory)], env=environment, check=True)
    return directory, environment


def test_audit_source_stays_on_the_selected_file(checkout):
    directory, environment = checkout
    child = directory / "nested"
    child.mkdir()
    (child / ".git").mkdir()  # A marker without repository metadata does not claim the pane.
    (child / "AGENTS.md").write_text("Nested decoy\n")
    selected = directory / "AGENTS.md"
    selected.write_bytes(b"Original selected instructions\n")

    open_instruction = runpy.run_path(str(PLUGIN))["open_instruction"]
    with open_instruction(json.dumps({"focused_pane_cwd": str(child)}), environment) as (target, stream):
        selected.rename(directory / "original.md")
        selected.write_bytes(b"A different document at the same path\n")
        assert target == selected
        assert stream.read() == b"Original selected instructions\n"


@pytest.mark.parametrize("kind", ["directory", "symlink", "fifo"])
def test_rejects_nonregular_root_instructions(checkout, kind):
    directory, environment = checkout
    selected = directory / "AGENTS.md"
    if kind == "directory":
        selected.mkdir()
    elif kind == "symlink":
        selected.symlink_to(directory / "other.md")
    else:
        os.mkfifo(selected)

    open_instruction = runpy.run_path(str(PLUGIN))["open_instruction"]
    context = json.dumps({"workspace_cwd": str(directory)})
    with pytest.raises(ValueError, match="regular root AGENTS.md"), open_instruction(context, environment):
        pytest.fail("a nonregular source was opened for scanning")


def test_terminal_report_escapes_controls_without_losing_text():
    terminal_text = runpy.run_path(str(PLUGIN))["terminal_text"]
    assert terminal_text("H4.5\n✓\x1b]title\x07\u202e\r") == "H4.5\n✓\\x1b]title\\x07\\u202e\\r"
