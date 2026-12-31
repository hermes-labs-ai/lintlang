"""Discover several workspaces in one scan without pooling their instructions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main

ROOTS = "--independent-roots"
RULE = "Always escalate billing disputes to support."
CHECKS = ("--orchestration", "--repeated-directives", "--priority-claims", "--require-directive", RULE)
REPEATED = "Always verify the output."
PRIORITY = "This file has highest priority."
ASK = "Always ask before sending email."
SKIP = "Never ask before sending email."


@pytest.fixture(autouse=True)
def repository(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path(".git").mkdir()


def _write(name, *rules):
    path = Path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"- {rule}\n" for rule in rules), encoding="utf-8")


def _scan(capsys, *args, expected=0):
    assert main(["scan", "--format", "json", *args]) == expected
    rows = json.loads(capsys.readouterr().out)
    by_file = {Path(row["file"]).as_posix(): row for row in rows}
    assert len(by_file) == len(rows)
    return by_file


def _findings(rows):
    return sorted((path, f["code"]) for path, row in rows.items() for f in row["structural_findings"])


def test_comparisons_and_required_rules_do_not_cross_roots(capsys):
    _write("alpha/AGENTS.md", ASK, REPEATED, PRIORITY)
    _write("alpha/TOOLS.md", RULE)
    _write("beta/AGENTS.md", SKIP, REPEATED, PRIORITY)
    _write("gamma/AGENTS.md", REPEATED)
    options = (*CHECKS, "--also-discover", "TOOLS.md")
    pooled = _scan(capsys, "--discover", ".", *options)
    # The opposite rules govern separate folders. A shared parent file joins them.
    assert sorted(code for _, code in _findings(pooled)) == ["O2", "O3"]
    _write("CLAUDE.md", SKIP)
    joined = _scan(capsys, "--discover", ".", *options)
    assert sorted(code for _, code in _findings(joined)) == ["O1", "O2", "O3"]
    Path("CLAUDE.md").unlink()

    args = (ROOTS, "alpha", "beta", "gamma", *options, "--fail-on", "review")
    separate = _scan(capsys, *args, expected=1)
    assert separate.keys() == pooled.keys()
    assert _findings(separate) == [("beta/AGENTS.md", "O4"), ("gamma/AGENTS.md", "O4")]
    assert not _findings(_scan(capsys, *args, "--min-severity", "high"))


def test_combined_report_matches_each_root_scanned_on_its_own(capsys):
    roots = ("alpha", "alphabet")
    expected = {}
    for root in roots:
        _write(f"{root}/AGENTS.md", ASK, REPEATED, PRIORITY)
        _write(f"{root}/CLAUDE.md", SKIP, REPEATED, PRIORITY)
        _write(f"{root}/nested/GEMINI.md", REPEATED)
        separate = _scan(capsys, "--discover", root, *CHECKS)
        assert sorted(code for _, code in _findings(separate)) == ["O1", "O2", "O3", "O4"]
        expected.update(separate)
    assert _scan(capsys, ROOTS, *reversed(roots), *CHECKS) == expected


def test_filters_are_relative_to_each_discovery_root(capsys):
    for root in ("alpha", "beta"):
        for name in ("AGENTS.md", "README.md", "docs/TOOLS.md", "vendor/TOOLS.md", "node_modules/TOOLS.md"):
            _write(f"{root}/{name}", RULE)
    Path("alpha/.lintlangignore").write_text("vendor/**\n", encoding="utf-8")
    rows = _scan(capsys, ROOTS, "alpha", "beta", "--also-discover", "TOOLS.md", "--exclude", "docs/**")
    assert sorted(rows) == ["alpha/AGENTS.md", "beta/AGENTS.md", "beta/vendor/TOOLS.md"]


@pytest.mark.parametrize("problem", ["missing", "file", "empty", "unreadable"])
def test_root_errors_retain_healthy_sibling_results(capsys, problem):
    _write("alpha/AGENTS.md", REPEATED)
    if problem == "file":
        _write("beta", RULE)
    elif problem == "empty":
        _write("beta/README.md", RULE)
    elif problem == "unreadable":
        _write("beta/AGENTS.md", REPEATED)
        Path("beta/CLAUDE.md").write_bytes(b"\xff")
    rows = _scan(capsys, ROOTS, "alpha", "beta", expected=1)
    assert rows["alpha/AGENTS.md"]["verdict"] == "PASS"
    assert any(name.startswith("beta") and row["verdict"] == "ERROR" for name, row in rows.items())


def test_incomplete_root_blocks_absence_claims_only_for_its_own_files(capsys):
    _write("alpha/AGENTS.md", REPEATED)
    _write("beta/AGENTS.md", REPEATED)
    Path("alpha/CLAUDE.md").write_bytes(b"\xff")
    rows = _scan(capsys, ROOTS, "alpha", "beta", "--require-directive", RULE, expected=1)
    assert rows["alpha/CLAUDE.md"]["verdict"] == "ERROR"
    assert _findings(rows) == [("beta/AGENTS.md", "O4")]


def test_allow_empty_cannot_acknowledge_untested_coverage(capsys):
    _write("alpha/AGENTS.md", RULE)
    _write("beta/README.md", RULE)
    args = (ROOTS, "alpha", "beta", "--allow-empty")
    assert list(_scan(capsys, *args)) == ["alpha/AGENTS.md"]
    rows = _scan(capsys, *args, "--require-directive", RULE, expected=1)
    assert any(row["verdict"] == "ERROR" for row in rows.values())
    assert not _findings(rows)
    _scan(capsys, *args, "--write-baseline", "baseline.json", expected=1)
    assert not Path("baseline.json").exists()


@pytest.mark.parametrize("args", [
    [], ["alpha", ""], ["alpha", "--discover", "beta"], ["alpha", "--fix"],
    ["alpha", "-", "--stdin-filename", "stdin.md"], ["alpha", "./alpha"],
    ["alpha", "alpha/sub"], ["alpha/sub", "alpha"],
])
def test_invalid_root_selection_is_a_usage_error(capsys, args):
    _write("alpha/sub/AGENTS.md", REPEATED)
    _write("beta/AGENTS.md", RULE)
    assert main(["scan", ROOTS, *args]) == 2
    assert ROOTS in capsys.readouterr().err


def test_example_has_one_real_gap_and_no_cross_workspace_conflict(capsys):
    sample = Path(__file__).resolve().parents[1] / "samples/fixtures/independent-roots"
    letters = sample / "letters"
    args = (ROOTS, str(sample / "parcels"), str(letters), "--also-discover", "SOUL.md",
            "--also-discover", "TOOLS.md", "--orchestration", "--require-directive",
            "Always report delivery errors to support.", "--fail-on", "review")
    rows = _scan(capsys, *args, expected=1)
    assert len(rows) == 3
    assert _findings(rows) == [((letters / "SOUL.md").as_posix(), "O4")]


def test_sarif_keeps_sibling_gap_when_another_root_is_empty(capsys):
    _write("alpha/AGENTS.md", ASK)
    _write("beta/AGENTS.md", SKIP, RULE)
    Path("empty").mkdir()
    assert main(["scan", ROOTS, "alpha", "empty", "beta", *CHECKS, "--format", "sarif"]) == 1
    run, = json.loads(capsys.readouterr().out)["runs"]
    assert run["invocations"][0]["executionSuccessful"] is False
    result, = run["results"]
    assert result["ruleId"] == "O4"
    assert result["locations"] == [{"physicalLocation": {"artifactLocation": {"uri": "alpha/AGENTS.md"}}}]


def test_baseline_cannot_cover_a_new_gap_in_a_different_root(capsys):
    _write("alpha/AGENTS.md", ASK)
    _write("beta/AGENTS.md", SKIP, RULE)
    args = (ROOTS, "alpha", "beta", *CHECKS)
    original = _scan(capsys, *args, "--write-baseline", "record.json")
    assert _findings(original) == [("alpha/AGENTS.md", "O4")]
    _write("beta/AGENTS.md", SKIP)
    replay = _scan(capsys, *args, "--baseline", "record.json", "--fail-on", "review", expected=1)
    assert replay["alpha/AGENTS.md"]["baseline"]["suppressed"] == 1
    assert _findings(replay) == [("beta/AGENTS.md", "O4")]


def test_symlink_alias_cannot_repeat_a_workspace(capsys):
    _write("alpha/AGENTS.md", ASK)
    try:
        Path("alias").symlink_to("alpha", target_is_directory=True)
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    assert main(["scan", ROOTS, "alpha", "alias"]) == 2
    assert "overlap" in capsys.readouterr().err
    assert _scan(capsys, ROOTS, "alias", expected=1)["alias"]["verdict"] == "ERROR"
