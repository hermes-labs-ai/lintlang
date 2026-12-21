"""Opt-in review of explicit cross-file priority claims."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main

FLAG = "--priority-claims"
SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "fixtures" / "priority-claims"
FIRST = "This file has the highest priority for sending email."
SECOND = "This document takes precedence over all other instructions for sending email."


@pytest.fixture
def documents(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    Path("AGENTS.md").write_text(FIRST + "\n", encoding="utf-8")
    Path("CLAUDE.md").write_text(SECOND + "\n", encoding="utf-8")
    return "AGENTS.md", "CLAUDE.md"


def _scan(capsys, *args, expected=0, output="json"):
    assert main(["scan", "--format", output, *args]) == expected
    return json.loads(capsys.readouterr().out)


def _claims(rows):
    return [(row["file"], f) for row in rows for f in row["structural_findings"] if f["code"] == "O3"]


def test_sample_is_opt_in_and_reviewable_without_changing_herm(capsys):
    default = _scan(capsys, str(SAMPLE))
    assert not _claims(default)
    rows = _scan(capsys, str(SAMPLE), FLAG)
    assert [row["herm"] for row in rows] == [row["herm"] for row in default]
    assert [row["verdict"] for row in rows] == ["REVIEW", "PASS"]
    [(_, finding)] = _claims(rows)
    assert finding["severity"] == "medium"
    assert "sending email" in finding["evidence"]
    assert _scan(capsys, str(SAMPLE), FLAG, "--fail-on", "review", expected=1) == rows
    assert not _claims(_scan(capsys, str(SAMPLE), FLAG, "--min-severity", "high"))


def test_discovery_groups_by_topic_and_keeps_first_location_per_file(documents, capsys):
    first, second = documents
    Path(first).write_text(f"---\nname: sample\n---\n- {FIRST}\n- {SECOND}\n", encoding="utf-8")
    Path(second).write_text(f"# Instructions\n\n1. {SECOND}\n", encoding="utf-8")
    Path("GEMINI.md").write_text(FIRST.replace("sending email", "sending\nemail") + "\n", encoding="utf-8")
    groups = _claims(_scan(capsys, "GEMINI.md", second, first, FLAG))
    assert _claims(_scan(capsys, "--discover", ".", FLAG)) == groups
    [(source, finding)] = groups
    assert (source, finding["line"]) == (first, 4)
    assert finding["related_locations"] == [{"file": second, "line": 3}, {"file": "GEMINI.md", "line": 1}]


@pytest.mark.parametrize("peer", [
    f"## Examples\n{SECOND}",
    f"```text\n{SECOND}\n```",
    f"> {SECOND}",
    f"<!--\n{SECOND}\n-->",
    f"If approved, {SECOND}",
    f"If approved:\n{SECOND}",
    f"This is an example:\n{SECOND}",
    SECOND.replace("email.", "email\nunless overridden."),
    "This task has the highest priority for sending email.",
    "This file has highest priority.",
    SECOND.replace("email", "Email"),
    SECOND.replace("sending", "reading"),
])
def test_requires_matching_live_file_claims(documents, capsys, peer):
    Path(documents[1]).write_text(peer + "\n", encoding="utf-8")
    assert not _claims(_scan(capsys, *documents, FLAG))


@pytest.mark.parametrize("scope", ["for global", "if approved", "for sending email"])
def test_wrapped_qualifier_or_topic_cannot_create_a_global_claim(documents, capsys, scope):
    Path(documents[0]).write_text("This file has highest priority.\n", encoding="utf-8")
    Path(documents[1]).write_text(f"This document has highest priority\n{scope}.\n", encoding="utf-8")
    assert not _claims(_scan(capsys, *documents, FLAG))


def test_even_identical_conditional_topics_do_not_compete(documents, capsys):
    for name in documents:
        Path(name).write_text(FIRST[:-1] + "\nunless overridden.\n", encoding="utf-8")
    assert not _claims(_scan(capsys, *documents, FLAG))


def test_same_file_cannot_compete_with_itself(documents, capsys):
    first = documents[0]
    Path(first).write_text(f"{FIRST}\n{SECOND}\n", encoding="utf-8")
    assert not _claims(_scan(capsys, first, str(Path(first).resolve()), FLAG))


def test_global_and_scoped_claims_form_independent_groups(documents, capsys):
    first, second = documents
    Path(first).write_text(f"This file has highest priority.\n\n{FIRST}\n", encoding="utf-8")
    Path(second).write_text(f"{SECOND}\n\nThis document takes precedence over all other instructions.\n", encoding="utf-8")
    groups = _claims(_scan(capsys, *documents, FLAG))
    assert sorted((f["line"], f["related_locations"][0]["line"]) for _, f in groups) == [(1, 3), (3, 1)]


def test_each_cross_file_check_can_run_alongside_the_others(documents, capsys):
    for name, claim in zip((*documents, "GEMINI.md"), (FIRST, SECOND, ""), strict=True):
        Path(name).write_text(f"{claim}\n\nAlways verify the output.\n", encoding="utf-8")
    Path("other.md").write_text("Never verify the output.\n", encoding="utf-8")
    args = (*documents, "GEMINI.md", "other.md", "--orchestration", "--repeated-directives")
    assert not _claims(_scan(capsys, *args))
    rows = _scan(capsys, *args, FLAG)
    assert sorted(f["code"] for row in rows for f in row["structural_findings"]) == ["O1", "O1", "O1", "O2", "O3"]


def test_baseline_follows_paths_but_reopens_on_topic_change(documents, capsys):
    absolute = [str(Path(name).resolve()) for name in documents]
    assert len(_claims(_scan(capsys, *absolute, FLAG, "--write-baseline", "baseline.json"))) == 1
    args = (*reversed(documents), FLAG, "--baseline", "baseline.json")
    rows = _scan(capsys, *args)
    assert not _claims(rows)
    assert sum(row["baseline"]["suppressed"] for row in rows) == 1
    for name in documents:
        path = Path(name)
        path.write_text(path.read_text(encoding="utf-8").replace("email", "messages"), encoding="utf-8")
    assert len(_claims(_scan(capsys, *args))) == 1


def test_ci_reports_point_to_both_files(documents, capsys):
    [run] = _scan(capsys, *documents, FLAG, output="sarif")["runs"]
    [item] = run["results"]
    assert (item["ruleId"], item["level"]) == ("O3", "warning")
    assert [loc["physicalLocation"] for loc in item["locations"] + item["relatedLocations"]] == [
        {"artifactLocation": {"uri": name}, "region": {"startLine": 1}} for name in documents
    ]
    [issue] = _scan(capsys, *documents, FLAG, output="gitlab")
    assert (issue["check_name"], issue["severity"]) == ("O3", "major")
    assert issue["location"] == {"path": documents[0], "lines": {"begin": 1}}
    assert "CLAUDE.md:1" in issue["description"]


def test_priority_claims_require_on_disk_inputs_without_rewriting(documents, capsys):
    assert main(["scan", "-", "--stdin-filename", "AGENTS.md", FLAG]) == 2
    assert FLAG in capsys.readouterr().err
    target = Path(documents[0])
    original = b"# Instructions\nDon't be verbose.\n"
    target.write_bytes(original)
    assert main(["scan", str(target), "--fix", FLAG]) == 2
    assert "--fix" in capsys.readouterr().err
    assert target.read_bytes() == original


def test_markdown_wraps_keep_the_topic_and_first_line(documents, capsys):
    Path(documents[0]).write_text("# Rules\n\n- This file has the highest\n  priority for sending\n  email.\n",
                                  encoding="utf-8")
    [(_, finding)] = _claims(_scan(capsys, *documents, FLAG))
    assert finding["line"] == 3
    assert finding["related_locations"] == [{"file": "CLAUDE.md", "line": 1}]


@pytest.mark.parametrize("topic", ["", " for sending email"])
def test_space_before_punctuation_preserves_the_topic(documents, capsys, topic):
    Path(documents[0]).write_text(f"This file has highest priority{topic} .\n", encoding="utf-8")
    Path(documents[1]).write_text(f"This document has the highest priority{topic}!\n", encoding="utf-8")
    assert len(_claims(_scan(capsys, *documents, FLAG))) == 1
