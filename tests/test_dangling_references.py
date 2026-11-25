"""H4.5 path resolution: every directory from the document up to the repository root, never above it."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from lintlang import patterns
from lintlang.scanner import scan_file


def write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def h45(doc: Path) -> list[str]:
    return [f.location for f in scan_file(doc).structural_findings if f.code == "H4.5"]


def nested_repo(root: Path, body: str) -> Path:
    """`repo/pkg/.claude/CLAUDE.md` naming paths relative to `pkg/`; `repo/src/` exists but is empty."""
    (root / ".git").mkdir(parents=True)
    (root / "src").mkdir()
    write(root / "pkg" / "src" / "index.ts")
    return write(root / "pkg" / ".claude" / "CLAUDE.md", body)


def test_path_relative_to_an_intermediate_ancestor_is_found(tmp_path):
    doc = nested_repo(tmp_path.resolve(), "Entry point is `src/index.ts`.\n")
    assert h45(doc) == []


def test_path_missing_from_every_ancestor_is_still_reported(tmp_path):
    doc = nested_repo(tmp_path.resolve(), "Entry point is `src/index.ts`.\nRouting is in `src/gone.ts`.\n")
    assert h45(doc) == ["reference:src/gone.ts"]


def test_anchoring_stays_beside_the_document_or_at_the_repository_root(tmp_path):
    # `pkg/lib/` exists, but only `.claude/` and the repository root anchor a path.
    root = tmp_path.resolve()
    doc = nested_repo(root, "Utilities are in `lib/missing.ts`.\n")
    (root / "pkg" / "lib").mkdir()
    assert h45(doc) == []


def test_resolution_never_reads_above_the_repository_root(tmp_path, monkeypatch):
    parent = tmp_path.resolve()
    repo = parent / "repo"
    write(parent / "src" / "outside.ts")  # exists only above the repository root
    doc = nested_repo(repo, "Entry point is `src/index.ts`.\nShared code is in `src/outside.ts`.\n")

    probed: list[Path] = []
    for name in ("exists", "is_dir", "is_file"):
        original = getattr(Path, name)

        def spy(self, *args, _original=original, **kwargs):
            probed.append(Path(self))
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(Path, name, spy)

    assert h45(doc) == ["reference:src/outside.ts"]
    assert repo / "src" / "outside.ts" in probed
    outside = [p for p in probed if p.is_relative_to(parent) and not p.is_relative_to(repo)]
    assert outside == []


def test_accepted_risk_a_path_at_an_intermediate_ancestor_hides_a_missing_local_one(tmp_path):
    # `a/b/AGENTS.md` means `a/b/src/x.ts`, but `a/src/x.ts` exists: no finding, as with
    # repository-root resolution.
    root = tmp_path.resolve()
    (root / ".git").mkdir()
    (root / "a" / "b" / "src").mkdir(parents=True)
    write(root / "a" / "src" / "x.ts")
    doc = write(root / "a" / "b" / "AGENTS.md", "Main module is `src/x.ts`.\n")
    assert h45(doc) == []


def test_without_a_repository_only_the_document_directory_is_used(tmp_path, monkeypatch):
    # No `.git` anywhere: resolution and anchoring stay beside the document, as before.
    monkeypatch.setattr(patterns, "_repository_root", lambda start: None)
    root = tmp_path.resolve()
    write(root / "src" / "other.py")
    write(root / "docs" / "src" / "app.py")
    doc = write(root / "docs" / "AGENTS.md", "See `src/app.py`, `src/gone.py` and `src/other.py`.\n")
    assert h45(doc) == ["reference:src/gone.py", "reference:src/other.py"]


def placeholder_repo(root: Path, body: str) -> Path:
    (root / ".git").mkdir()
    (root / "src" / "lib" / "db").mkdir(parents=True)
    return write(root / "AGENTS.md", body)


@pytest.mark.parametrize("token", ["src/lib/db/yourModule.ts", "src/YourComponent.tsx"])
def test_camel_case_your_placeholder_is_not_reported(tmp_path, token):
    doc = placeholder_repo(tmp_path.resolve(), f"Put the code in `{token}`.\n")
    assert h45(doc) == []


@pytest.mark.parametrize("token", [
    "src/yourself.ts", "src/yours.ts", "src/barChart.tsx", "src/nameFormatter.ts", "src/sampleRate.ts",
    "src/MySQLClient.ts",
])
def test_real_file_names_near_the_placeholder_filter_are_still_reported(tmp_path, token):
    # Beside the evidenced placeholder, so only the narrow camelCase `your` check is exercised.
    doc = placeholder_repo(tmp_path.resolve(), f"The adapter is `src/lib/db/yourModule.ts`.\nSee `{token}`.\n")
    assert h45(doc) == [f"reference:{token}"]


def escape_repo(root: Path) -> Path:
    """`root/repo` with `src/`; `root/outside/present.txt` exists above it."""
    repo = root / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "src").mkdir()
    write(root / "outside" / "present.txt")
    return repo


def test_dot_dot_reference_does_not_report_on_files_outside_the_repository(tmp_path):
    # Reporting the absent file and not the present one would disclose what exists
    # outside the repository, e.g. on a CI runner, in the scan output.
    repo = escape_repo(tmp_path.resolve())
    doc = write(repo / "AGENTS.md", "Read `src/../../outside/present.txt`.\nRead `src/../../outside/absent.txt`.\n")
    assert h45(doc) == []


def test_dot_dot_reference_that_stays_inside_the_repository_is_still_reported(tmp_path):
    # Only a path whose resolved location leaves the repository is suppressed;
    # `docs/../src/...` never leaves it, so a missing target is still a finding.
    repo = escape_repo(tmp_path.resolve())
    (repo / "docs").mkdir()
    write(repo / "src" / "real.ts")
    doc = write(repo / "AGENTS.md", "Read `docs/../src/missing.ts`.\\nRead `docs/../src/real.ts`.\\n")
    assert h45(doc) == ["reference:docs/../src/missing.ts"]


def test_symlink_out_of_the_repository_does_not_report_on_files_outside_it(tmp_path):
    repo = escape_repo(tmp_path.resolve())
    (repo / "src" / "ext").symlink_to(tmp_path.resolve() / "outside", target_is_directory=True)
    doc = write(repo / "AGENTS.md", "Read `src/ext/present.txt`.\nRead `src/ext/absent.txt`.\n")
    assert h45(doc) == []


def test_symlink_inside_the_repository_still_resolves(tmp_path):
    repo = escape_repo(tmp_path.resolve())
    write(repo / "lib" / "real.ts")
    (repo / "src" / "alias").symlink_to(repo / "lib", target_is_directory=True)
    doc = write(repo / "AGENTS.md", "See `src/alias/real.ts`.\nSee `src/alias/gone.ts`.\n")
    assert h45(doc) == ["reference:src/alias/gone.ts"]


def test_a_very_long_reference_is_not_resolved_component_by_component(tmp_path):
    # A 40 KB backticked token of 20,000 segments took minutes when every
    # candidate was resolved for containment before its existence was checked.
    repo = escape_repo(tmp_path.resolve())
    doc = write(repo / "AGENTS.md", "See `src/" + "a/" * 20000 + "x.ts`.\n")
    started = time.monotonic()
    h45(doc)
    assert time.monotonic() - started < 10


def test_a_reference_through_a_symlink_loop_does_not_crash_the_scan(tmp_path):
    repo = escape_repo(tmp_path.resolve())
    (repo / "src" / "loop").symlink_to(repo / "src" / "loop")
    doc = write(repo / "AGENTS.md", "See `src/loop/x.ts`.\n")
    # Path.resolve() raises RuntimeError, not OSError, on a loop; a crash here
    # turned the whole document into an input error.
    result = scan_file(doc)
    assert result.input_error is None
    assert [f for f in result.structural_findings if f.code == "H4.5"] == []
