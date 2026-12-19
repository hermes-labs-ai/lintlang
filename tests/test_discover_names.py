"""CLI coverage for repository-specific instruction basenames."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main

NAME = "--also-discover"
SAMPLE = Path(__file__).resolve().parents[1] / "samples/fixtures/required-directives"


def _scan(capsys, *args, expected=0):
    assert main(["scan", "--format", "json", *args]) == expected
    captured = capsys.readouterr()
    return json.loads(captured.out), captured.err


def _write(*names):
    for name in names:
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("Always verify the output.\n", encoding="utf-8")


def test_custom_names_extend_default_discovery_exactly_once_at_every_depth(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    normal = ["AGENTS.md", "rules.mdc", ".windsurfrules"]
    added = ["SOUL.md", "team/sub/SOUL.md", "team/TOOLS.markdown", "team/review rules.txt", "notes.prompt"]
    _write(*normal, *added, "other/soul.md", "upper/SOUL.MD", "not-SOUL.md", "README.md", "draft.txt", "notes.md")
    args = [NAME, "SOUL.md", NAME, "SOUL.md"]
    for name in ("TOOLS.markdown", "review rules.txt", "notes.prompt", "rules.mdc", ".windsurfrules"):
        args.extend([NAME, name])

    rows, _ = _scan(capsys, "--discover", *args)
    assert sorted(Path(row["file"]).as_posix() for row in rows) == sorted(normal + added)
    default, _ = _scan(capsys, "--discover")
    assert sorted(row["file"] for row in default) == sorted(normal)


def test_existing_discovery_abbreviation_still_selects_the_same_files(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _write("AGENTS.md", "SOUL.md")
    assert _scan(capsys, "--disc", ".") == _scan(capsys, "--discover", ".")


def test_required_rule_is_covered_only_when_its_file_is_selected(capsys):
    root = ("--discover", str(SAMPLE))
    assert _scan(capsys, *root, "--allow-empty")[0] == []
    args = (*root, NAME, "SOUL.md", "--require-directive", "Always escalate billing disputes to support.")
    missing, _ = _scan(capsys, *args, "--fail-on", "review", expected=1)
    assert [f["code"] for row in missing for f in row["structural_findings"]] == ["O4"]
    covered, _ = _scan(capsys, *args, NAME, "TOOLS.md", "--fail-on", "review")
    assert [Path(row["file"]).name for row in covered] == ["SOUL.md", "TOOLS.md"]
    assert all(row["verdict"] == "PASS" for row in covered)


def test_exclusions_apply_to_discovery_but_explicit_inputs_win(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _write("SOUL.md", "docs/SOUL.md", "vendor/SOUL.md", "node_modules/SOUL.md", "extra.md")
    Path(".lintlangignore").write_text("vendor/**\n", encoding="utf-8")
    args = ("--discover", ".", NAME, "SOUL.md", "--exclude", "docs/**")
    rows, _ = _scan(capsys, *args)
    assert [row["file"] for row in rows] == ["SOUL.md"]
    rows, _ = _scan(capsys, "extra.md", "docs/SOUL.md", "SOUL.md", *args)
    assert sorted(Path(row["file"]).as_posix() for row in rows) == ["SOUL.md", "docs/SOUL.md", "extra.md"]


def test_added_symlink_is_reported_only_when_selected(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _write("AGENTS.md", "notes.md")
    try:
        Path("SOUL.md").symlink_to("notes.md")
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    args = ("--discover", ".", NAME, "SOUL.md")
    rows, err = _scan(capsys, *args)
    assert [row["file"] for row in rows] == ["AGENTS.md"]
    assert "SOUL.md" in err and "symlink" in err
    assert "SOUL.md" not in _scan(capsys, "--discover")[1]
    assert "SOUL.md" not in _scan(capsys, *args, "--exclude", "SOUL.md")[1]


@pytest.mark.parametrize("name", [
    "", " SOUL.md", "SOUL.md ", "./SOUL.md", "team/SOUL.md", r"team\SOUL.md", "C:SOUL.md",
    "*.md", "SO?L.md", "[ST].md", "SO\nUL.md", "SO\tUL.md", "bad\x7f.md", "rules.yaml", "rules.json", "rules",
])
def test_discover_name_rejects_invalid_basename(tmp_path, capsys, name):
    with pytest.raises(SystemExit) as exc:
        main(["scan", "--discover", str(tmp_path), NAME, name])
    assert exc.value.code == 2
    assert NAME in capsys.readouterr().err


def test_discover_name_cannot_silently_enable_discovery(capsys):
    assert main(["scan", str(SAMPLE), NAME, "SOUL.md"]) == 2
    assert NAME in capsys.readouterr().err
