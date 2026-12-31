import json
from pathlib import Path

import pytest

from lintlang.cli import main


def coverage(capsys, root, *options, harness="codex"):
    assert main(["coverage", str(root), "--harness", harness, "--format", "json", *options]) == 0
    output = capsys.readouterr()
    assert not output.err
    return json.loads(output.out)


def test_advisory_and_control(capsys):
    root = Path("samples/fixtures/startup")
    args = ["--cwd", "docs", "--require", "AGENTS.md", "docs/decisions.md",
            "--require", "docs/AGENTS.md", "Never edit"]
    report = coverage(capsys, root, *args, "--max-bytes", "66")
    assert report["result"] == "REVIEW"
    assert report["included_bytes"] == 66
    assert report["guides"][1]["first_omitted_line"] == 2
    assert [c["status"] for c in report["checks"]] == ["covered", "outside"]
    assert "Never edit" not in json.dumps(report)
    assert coverage(capsys, root, *args)["result"] == "PASS"
    assert main(["coverage", str(root), "--harness", "codex", *args, "--max-bytes", "40"]) == 0
    out = capsys.readouterr().out
    assert "docs/AGENTS.md:2  outside" in out and "Never edit" not in out


def test_scope_and_precedence(tmp_path, capsys):
    (tmp_path / "AGENTS.md").write_bytes(b"root")
    (tmp_path / "AGENTS.override.md").write_bytes(b"   ")
    (tmp_path / "app").mkdir()
    (tmp_path / "app/team").mkdir()
    (tmp_path / "app/team/TEAM.md").write_bytes(b"nested")
    (tmp_path / "app/AGENTS.md").write_bytes(b"app")
    args = ["--fallback", "TEAM.md", "--require", "AGENTS.md", "root",
            "--require", "app/team/TEAM.md", "nested"]
    report = coverage(capsys, tmp_path, *args)
    assert report["included_bytes"] == 0 and report["result"] == "REVIEW"
    assert [g["path"] for g in report["guides"]] == ["AGENTS.override.md"]
    assert all(c["status"] == "not-selected" for c in report["checks"])
    report = coverage(capsys, tmp_path, *args, "--cwd", "app/team", "--max-bytes", "9")
    assert [g["status"] for g in report["guides"]] == ["blank", "full", "full"]
    assert report["checks"][1]["status"] == "covered"


@pytest.mark.parametrize("budget,used,child,marker", [
    (0, 0, "omitted", "outside"), (4, 4, "omitted", "outside"),
    (6, 6, "partial", "outside"), (7, 7, "partial", "covered"), (9, 9, "full", "covered"),
])
def test_raw_bytes_and_complete_line(tmp_path, capsys, budget, used, child, marker):
    (tmp_path / "AGENTS.md").write_bytes(b"ok\r\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub/AGENTS.md").write_bytes("Aé\r\n".encode())
    report = coverage(capsys, tmp_path, "--cwd", "sub", "--max-bytes", str(budget),
                      "--require", "sub/AGENTS.md", "A")
    assert report["included_bytes"] == used
    assert report["guides"][1]["status"] == child
    assert report["checks"][0]["status"] == marker


def test_no_guide_missing_and_duplicate(tmp_path, capsys):
    assert coverage(capsys, tmp_path)["result"] == "REVIEW"
    (tmp_path / "AGENTS.md").write_bytes(b"rule\nrule\n")
    report = coverage(capsys, tmp_path, "--require", "AGENTS.md", "rule", "--require", "AGENTS.md", "other")
    assert [c["status"] for c in report["checks"]] == ["ambiguous", "missing"]
    assert report["result"] == "REVIEW"


def test_claude_selection_is_chain_wide(tmp_path, capsys):
    (tmp_path / "AGENTS.md").write_bytes(b"a" * 32768)
    (tmp_path / "app").mkdir()
    (tmp_path / "app/.claude").mkdir()
    (tmp_path / "app/.claude/AGENTS.md").write_bytes(b"nested")
    args = ["--cwd", "app", "--warn-bytes", "32768"]
    report = coverage(capsys, tmp_path, *args, harness="claude-code")
    assert report["included_bytes"] == 32774 and report["over_warning"] and report["result"] == "REVIEW"
    assert report["max_bytes"] is None
    (tmp_path / "app/CLAUDE.local.md").write_bytes(b"local")
    report = coverage(capsys, tmp_path, *args, harness="claude-code")
    assert report["result"] == "PASS" and report["included_bytes"] == 5
    assert [g["path"] for g in report["guides"]] == ["app/CLAUDE.local.md"]


def test_claude_file_limit(tmp_path, capsys):
    (tmp_path / "CLAUDE.md").write_bytes(b"x" * (4 * 1024 * 1024 + 1))
    report = coverage(capsys, tmp_path, "--require", "CLAUDE.md", "x", harness="claude-code")
    assert report["checks"][0]["status"] == "oversize"
    assert report["result"] == "REVIEW" and report["included_bytes"] == 0


def test_alias_and_escape(tmp_path, capsys):
    root = tmp_path / "project"
    root.mkdir()
    (root / "AGENTS.md").write_bytes(b"guide")
    try:
        (root / "CLAUDE.md").symlink_to("AGENTS.md")
    except OSError:
        pytest.skip("symlinks unavailable")
    assert coverage(capsys, root, harness="claude-code")["included_bytes"] == 5
    (tmp_path / "other.md").write_bytes(b"private")
    link = root / "AGENTS.override.md"
    link.symlink_to(Path("..") / "other.md")
    assert link.samefile(tmp_path / "other.md")
    assert main(["coverage", str(root), "--harness", "codex"]) == 1
    assert "outside" in capsys.readouterr().err


@pytest.mark.parametrize("options,code", [
    (["--cwd", ".."], 1), (["--cwd", "absent"], 1), (["--require", "../file", "rule"], 1),
    (["--require", "AGENTS.md", ""], 1), (["--max-bytes", "-1"], 2),
    (["--harness", "claude-code", "--max-bytes", "1"], 2),
])
def test_bad_arguments(tmp_path, options, code):
    assert main(["coverage", str(tmp_path), "--harness", "codex", *options]) == code


def test_inner_repository_and_comment(tmp_path, capsys):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/.git").touch()
    assert main(["coverage", str(tmp_path), "--harness", "codex", "--cwd", "docs"]) == 1
    assert "inner project" in capsys.readouterr().err
    (tmp_path / ".claude").touch()
    (tmp_path / "CLAUDE.md").write_bytes(b"<!--\nGo here.\n-->\nStay here.")
    report = coverage(capsys, tmp_path, "--require", "CLAUDE.md", "Go here.",
                      "--require", "CLAUDE.md", "Stay here.", harness="claude-code")
    assert [c["status"] for c in report["checks"]] == ["comment", "covered"]
    assert report["result"] == "REVIEW"


def test_marker_checks_the_original_span(tmp_path, capsys):
    (tmp_path / "AGENTS.md").write_text(
        "Give feed<!-- editorial note -->back.\n"
        "<!-- feedback -->Visible<!--> afterward.\n"
    )
    report = coverage(capsys, tmp_path, "--require", "AGENTS.md", "feedback",
                      "--require", "AGENTS.md", "Visible", "--require", "AGENTS.md", "afterward.")
    assert [(c["line"], c["status"]) for c in report["checks"]] == [
        (2, "comment"), (2, "covered"), (2, "covered")
    ]
    assert report["result"] == "REVIEW"
