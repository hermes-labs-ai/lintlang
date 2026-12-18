"""CLI contract for exact repetitions across instruction files."""

import json
import os
from pathlib import Path

import pytest

from lintlang.cli import main

RULE = "Always verify the output."
REPEATED = "--repeated-directives"


@pytest.fixture
def documents(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    names = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
    for name in names:
        Path(name).write_text(RULE + "\n", encoding="utf-8")
    return names


def _scan(capsys, *args, expected=0):
    assert main(["scan", "--format", "json", *args]) == expected
    return json.loads(capsys.readouterr().out)


def _findings(rows, code="O2"):
    return [
        (row["file"], finding)
        for row in rows
        for finding in row["structural_findings"]
        if finding["code"] == code
    ]


def test_group_lists_the_first_line_in_each_file_once_in_path_order(documents, capsys):
    Path("AGENTS.md").write_text(
        f"---\nexample: |\n  {RULE}\n---\n\n- {RULE}\n{RULE}\n", encoding="utf-8",
    )
    Path("CLAUDE.md").write_text(f"# Instructions\n\n1. {RULE}  \n", encoding="utf-8")
    rows = _scan(capsys, *reversed(documents), REPEATED, "--fail-on", "review")
    assert [row["verdict"] for row in rows] == ["PASS"] * 3
    [(source, finding)] = _findings(rows)
    assert source == "AGENTS.md"
    assert finding["line"] == 6
    assert finding["severity"] == "info"
    assert finding["evidence"] == RULE
    assert finding["related_locations"] == [
        {"file": "CLAUDE.md", "line": 3},
        {"file": "GEMINI.md", "line": 1},
    ]
    location = finding["location"]
    assert location.index("AGENTS.md:6") < location.index("CLAUDE.md:3") < location.index("GEMINI.md:1")
    assert location.count("AGENTS.md") == 1
    assert _findings(_scan(capsys, "--discover", ".", REPEATED)) == [(source, finding)]


def test_emphasized_repetitions_keep_the_original_markers(documents, capsys):
    for name in documents[:2]:
        Path(name).write_text(f"**{RULE}**\n", encoding="utf-8")
    assert _findings(_scan(capsys, *documents, REPEATED)) == []
    Path(documents[2]).write_text(f"**{RULE}**\n", encoding="utf-8")
    [(_, finding)] = _findings(_scan(capsys, *documents, REPEATED))
    assert finding["evidence"] == f"**{RULE}**"


def test_separate_opt_ins_and_severity_filters(documents, capsys):
    Path("other.md").write_text("Never verify the output.\n", encoding="utf-8")
    files = (*documents, "other.md")
    for flags, conflicts, groups, status in [
        ([], 0, 0, 0),
        ([REPEATED], 0, 1, 0),
        (["--orchestration"], 3, 0, 1),
        (["--orchestration", REPEATED], 3, 1, 1),
        (["--orchestration", REPEATED, "--min-severity", "low"], 3, 0, 1),
    ]:
        rows = _scan(capsys, *files, *flags, "--fail-on", "review", expected=status)
        assert len(_findings(rows, "O1")) == conflicts
        assert all("related_locations" not in finding for _, finding in _findings(rows, "O1"))
        assert len(_findings(rows)) == groups


def test_terminal_shows_one_rule_and_each_location_once_in_the_finding(documents, capsys):
    assert main(["scan", *documents, REPEATED]) == 0
    detail = capsys.readouterr().out.partition("SUMMARY")[0]
    assert detail.count("O2:") == 1
    assert detail.count(RULE) == 1
    for name in documents:
        assert detail.count(f"{name}:1") == 1


@pytest.mark.parametrize("third", [
    "Must verify the output.",
    "Always verify the Output.",
    "Always verify the output!",
    "Always verify  the output.",
    "Always verify\tthe output.",
    "Never verify the output.",
    f"> {RULE}",
    f"## Examples\n{RULE}",
    f"<!--\n{RULE}\n-->",
    f"```text\n{RULE}\n```",
])
def test_requires_three_matching_live_directives(documents, capsys, third):
    Path("GEMINI.md").write_text(third + "\n", encoding="utf-8")
    assert not _findings(_scan(capsys, *documents, REPEATED))


def test_repeated_lines_and_aliases_cannot_manufacture_a_third_file(documents, capsys):
    first, second, _ = documents
    Path(first).write_text((RULE + "\n") * 3, encoding="utf-8")
    rows = _scan(capsys, first, second, str(Path(first).resolve()), REPEATED)
    assert not _findings(rows)


def test_mixed_input_paths_preserve_the_same_primary_and_peer_order(documents, capsys):
    first, second, third = documents
    absolute = Path(third).resolve()
    [(source, group)] = _findings(_scan(capsys, str(absolute), second, first, REPEATED))
    assert source == first
    assert group["related_locations"] == [
        {"file": second, "line": 1},
        {"file": absolute.as_posix(), "line": 1},
    ]


def test_independent_groups_keep_exact_modalities_and_all_peers(documents, capsys):
    weaker = "Should verify the output."
    for name in documents:
        Path(name).write_text(f"{RULE}\n{weaker}\n", encoding="utf-8")
    Path("other.md").write_text(weaker + "\n", encoding="utf-8")
    groups = _findings(_scan(capsys, "other.md", *documents, REPEATED))
    assert len(groups) == 2
    by_line = {finding["line"]: finding for _, finding in groups}
    assert RULE in by_line[1]["evidence"]
    assert "other.md" not in by_line[1]["location"]
    assert weaker in by_line[2]["evidence"]
    assert "other.md:1" in by_line[2]["location"]


def test_baseline_is_portable_but_changing_a_peer_reopens_the_group(documents, capsys):
    absolute = [str(Path(name).resolve()) for name in documents]
    baseline = "baseline.json"
    assert len(_findings(_scan(capsys, *absolute, REPEATED, "--write-baseline", baseline))) == 1
    flags = [REPEATED, "--baseline", baseline]
    rows = _scan(capsys, *reversed(documents), *flags)
    assert not _findings(rows)
    assert sum(row["baseline"]["suppressed"] for row in rows) == 1

    Path("GEMINI.md").rename("other.md")
    assert len(_findings(_scan(capsys, "AGENTS.md", "CLAUDE.md", "other.md", *flags))) == 1


@pytest.mark.skipif(os.name == "nt", reason="Windows filenames cannot contain a colon")
def test_delimiters_in_filenames_cannot_hide_a_changed_group(documents, capsys):
    # Joining either pair as unquoted path:line strings yields exactly
    # "B.md:1, C.md:1, D.md:1" despite both peers having changed.
    before = ("B.md", "C.md:1, D.md")
    after = ("B.md:1, C.md", "D.md")
    for name in (*before, *after):
        Path(name).write_text(RULE + "\n", encoding="utf-8")
    baseline = "baseline.json"
    primary = documents[0]
    [(_, old)] = _findings(_scan(capsys, primary, *before, REPEATED, "--write-baseline", baseline))
    [(_, new)] = _findings(_scan(capsys, primary, *after, REPEATED, "--baseline", baseline))
    assert old["location"] != new["location"]


def test_stdin_and_fix_are_rejected_before_reading_or_rewriting(tmp_path, capsys):
    assert main(["scan", "-", "--stdin-filename", "AGENTS.md", REPEATED]) == 2
    assert REPEATED in capsys.readouterr().err
    target = tmp_path / "AGENTS.md"
    original = b"# Instructions\nDon't be verbose.\n"
    target.write_bytes(original)
    assert main(["scan", str(target), "--fix", REPEATED]) == 2
    assert "--fix" in capsys.readouterr().err
    assert target.read_bytes() == original


def test_soft_wraps_preserve_exact_content_and_first_lines(documents, capsys):
    first, second, third = map(Path, documents)
    first.write_text("---\nname: review\n---\n1. Always verify\n   the output.\n", encoding="utf-8")
    second.write_text("- Always verify the\n  output.\n", encoding="utf-8")
    [(_, group)] = _findings(_scan(capsys, *documents, REPEATED))
    assert group["evidence"] == RULE
    assert group["line"] == 4
    assert [p["line"] for p in group["related_locations"]] == [1, 1]
    for separator in ["  ", "\t"]:
        third.write_text(f"Always verify\nthe{separator}output.\n", encoding="utf-8")
        assert not _findings(_scan(capsys, *documents, REPEATED))


def test_matching_prefixes_are_not_repeated_directives(documents, capsys):
    for name, target in zip(documents, ("syntax", "formatting", "permissions"), strict=True):
        Path(name).write_text(f"Always check\n{target}.\n", encoding="utf-8")
    assert not _findings(_scan(capsys, *documents, REPEATED))
