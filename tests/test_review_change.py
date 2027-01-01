"""Exercise the documented checkout comparison against the checked-out CLI."""

import os
import subprocess
import venv
from pathlib import Path

import pytest
import yaml

SCRIPT = Path(__file__).resolve().parents[1] / "examples/review_change.py"


@pytest.fixture(scope="module")
def review(tmp_path_factory):
    # The source-only gate never installs LintLang. The example deliberately
    # uses -I, so expose this checkout and PyYAML in a private test environment.
    root = tmp_path_factory.mktemp("comparison")
    venv.EnvBuilder(with_pip=False, symlinks=os.name != "nt").create(root)
    python = root / ("Scripts/python.exe" if (root / "Scripts").exists() else "bin/python")
    site = subprocess.check_output(
        [str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
        text=True,
    ).strip()
    sources = [SCRIPT.parents[1] / "src", Path(yaml.__file__).resolve().parents[1]]
    (Path(site) / "comparison.pth").write_text("".join(f"{path}\n" for path in sources), encoding="utf-8")

    def run(before, after):
        return subprocess.run(
            [str(python), str(SCRIPT), str(before), str(after)], capture_output=True, text=True,
        )

    return run


def test_change_across_an_untouched_file(tmp_path, review):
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


def test_no_comparison_on_missing_coverage(tmp_path, review):
    populated = tmp_path / "populated"
    populated.mkdir()
    (populated / "AGENTS.md").write_text("Always run tests.\n")
    empty = tmp_path / "empty"
    empty.mkdir()
    missing = review(empty, populated)
    assert missing.returncode == 2
    assert "No comparison made" in missing.stderr
    assert review(populated, empty).returncode != 0


def test_nested_checkouts_cannot_create_a_phantom_conflict(tmp_path, review):
    nested = tmp_path / "base"
    nested.mkdir()
    (nested / "AGENTS.md").write_text("Always run tests.\n")
    (tmp_path / "AGENTS.md").write_text("Never run tests.\n")
    for before, after in ((nested, tmp_path), (tmp_path, nested), (nested, nested)):
        result = review(before, after)
        assert result.returncode == 2
        assert "non-overlapping" in result.stderr
        assert not result.stdout


def test_sibling_exports_need_independent_baseline_roots(tmp_path, review):
    (tmp_path / ".git").mkdir()
    left, right = tmp_path / "left", tmp_path / "right"
    for tree in (left, right):
        tree.mkdir()
        (tree / "AGENTS.md").write_text("Always run tests.\n")
        (tree / "CLAUDE.md").write_text("Never run tests.\n")
    assert review(left, right).returncode == 2
    (left / ".git").mkdir()
    assert review(left, right).returncode == 2
    (right / ".git").write_text("gitdir: ../.git/worktrees/right\n")
    result = review(left, right)
    assert result.returncode == 0, result.stderr
    assert "Findings suppressed: 1." in result.stdout


@pytest.mark.skipif(os.name == "nt", reason="Creating symlinks may require elevated privileges")
def test_reference_warning_stays_on_stderr(tmp_path, review):
    left, right = tmp_path / "left", tmp_path / "right"
    for tree in (left, right):
        tree.mkdir()
        (tree / "AGENTS.md").write_text("Always run tests.\n")
    (left / "GEMINI.md").symlink_to("AGENTS.md")
    result = review(left, right)
    assert result.returncode == 0
    assert "GEMINI.md" in result.stderr
    assert "GEMINI.md" not in result.stdout
