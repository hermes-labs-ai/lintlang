"""Exercise the documented checkout comparison against the installed CLI."""

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "examples/review_change.py"


def review(before, after):
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(before), str(after)], capture_output=True, text=True,
    )


def test_change_across_an_untouched_file(tmp_path):
    before, after = tmp_path / "before", tmp_path / "proposed change"
    for tree in (before, after):
        tree.mkdir()
        (tree / "AGENTS.md").write_text("Always run tests.\nAlways publish reports.\n")
        (tree / "CLAUDE.md").write_text("Never run tests.\n")
    original = review(before, after)
    assert original.returncode == 0, original.stderr
    assert "Findings suppressed: 1." in original.stdout
    (after / "CLAUDE.md").write_text("Never run tests.\nNever publish reports.\n")
    changed = review(before, after)
    assert changed.returncode == 1, changed.stderr
    assert "Findings suppressed: 1." in changed.stdout
    assert "| O1 · Opposite directives | medium | 1 |" in changed.stdout
    assert "publish reports" not in changed.stdout
    assert str(tmp_path) not in changed.stdout
    for tree in (before, after):
        assert sorted(p.name for p in tree.iterdir()) == ["AGENTS.md", "CLAUDE.md"]


def test_no_comparison_on_missing_coverage(tmp_path):
    populated = tmp_path / "populated"
    populated.mkdir()
    (populated / "AGENTS.md").write_text("Always run tests.\n")
    empty = tmp_path / "empty"
    empty.mkdir()
    assert review(populated, populated).returncode == 2
    assert review(empty, populated).returncode == 2
    assert review(populated, empty).returncode != 0


def test_nested_checkouts_cannot_create_a_phantom_conflict(tmp_path):
    nested = tmp_path / "base"
    nested.mkdir()
    (nested / "AGENTS.md").write_text("Always run tests.\n")
    (tmp_path / "AGENTS.md").write_text("Never run tests.\n")
    for before, after in ((nested, tmp_path), (tmp_path, nested)):
        result = review(before, after)
        assert result.returncode == 2
        assert "non-overlapping" in result.stderr
        assert not result.stdout
