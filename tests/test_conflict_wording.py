"""O1 compares actions through formatting, not through guesses about meaning."""

import pytest

from lintlang.orchestration import detect_cross_file_conflicts
from lintlang.scanner import scan_file


def conflicts(tmp_path, first, second, names=("AGENTS.md", "CLAUDE.md")):
    paths = [tmp_path / name for name in names]
    for path, text in zip(paths, (first, second), strict=True):
        path.write_text(text, encoding="utf-8")
    findings, errors = detect_cross_file_conflicts({str(p): scan_file(p) for p in paths})
    assert errors == []
    assert {finding.code for _, finding in findings} <= {"O1"}
    return [finding for _, finding in findings]


@pytest.mark.parametrize(("first", "second"), [
    ("Always run the tests", "Never run tests"),
    ("Always run the tests.", "NEVER RUN TESTS!"),
    ("Always run TESTS.", "Never run tests."),
    ("Always run Tests.", "Never run TESTS."),
    ("Always run npm test.", "Never run the npm test."),
    ("- **Always** run the tests", "- **Never** run tests."),
    ("**Always run the tests.**", "_Never_ run tests."),
    ("Always run the *tests*.", "You must **not** run the tests."),
    ("***Always*** run the tests.", "Do __not__ run tests."),
    ("Always run `pytest`.", "Never run pytest."),
    ("Always run `npm test`.", "Never run ``npm test``."),
    ("Always run a test.", "Never run the tests."),
    ("Always Update the Changelog", "Don't update changelog"),
    ("Always clear the cache.", "Never clear caches."),
    ("Always delete the cookies.", "Never delete a cookie."),
    ("Always commit dependencies.", "Never commit a dependency."),
    ("Always push the branches.", "Never push a branch."),
    ("Always squash the PRs.", "Never squash a PR."),
    ("Always run the\ntests.", "Never run\n**tests**."),
    ("Always run the\n`lint` job.", "Never run the lint job."),
])
def test_formatting_does_not_hide_an_opposite(tmp_path, first, second):
    (finding,) = conflicts(tmp_path, f"# Rules\n\n{first}\n", f"# Rules\n\n{second}\n")
    assert finding.source_region.start_line == 3
    # The report quotes the files, not the compared form.
    assert " ".join(first.split()).removeprefix("- ") in finding.evidence
    assert " ".join(second.split()).removeprefix("- ") in finding.evidence


@pytest.mark.parametrize(("first", "second"), [
    ("Always run the tests.", "Never run tests before a commit."),
    ("Always run the tests.", "Never run the slow tests."),
    ("Always run the tests.", "Never skip the tests."),
    ("Always run the tests.", "Never execute the tests."),
    ("Always run the tests.", "Never run any tests."),
    ("Always run the tests.", "Always run tests."),
    ("Always use API_KEY.", "Never use api_key."),
    ("Always run npm test.", "Never run npm tests."),
    ("Always run make check.", "Never run make checks."),
    ("Always run go test.", "Never run Go test."),
    ("Always run cargo test.", "Never run cargo Test."),
    ("Always set the PATH.", "Never set the path."),
    ("Always change PATH.", "Never change path."),
    ("Always change the HOME directory.", "Never change the home directory."),
    ("Always set the TOKEN.", "Never set the token."),
    ("Always use Black.", "Never use black."),
    ("Always use the widget.", "Never use the widgets."),
    ("ALWAYS SET PATH", "Never set path"),
    ("Always use `API_KEY`.", "Never use `api_key`."),
    ("Always run `test`.", "Never run `tests`."),
    ("Always run `test`.", "Never run tests."),
    ("Always import `Client`.", "Never import `client`."),
    ("Always use MyClient.", "Never use myclient."),
    ("Always tell IT.", "Never tell it."),
    ("Always choose plan A.", "Never choose plan."),
    ("Always read the news.", "Never read the new."),
    ("Always check the status.", "Never check the statu."),
    ("Always use HTTPS.", "Never use HTTP."),
    ("Always use https.", "Never use http."),
    ("Always use mqtts.", "Never use mqtt."),
    ("ALWAYS USE HTTPS", "NEVER USE HTTP"),
    ("Always use FTPS links.", "Never use FTP links."),
    ("Always set the ALIAS.", "Never set the ALIA."),
    ("Always format **/*.ts and **/*.js files.", "Never format /*.ts and /*.js files."),
    ("Always edit __init__ files.", "Never edit init files."),
    ("Always use v1.2.", "Never use v12."),
    ("`Always run the tests.`", "Never run tests."),
    ("- `Always run the tests` is an example.", "Never run tests is an example."),
    ("## Always run the tests", "Never run tests."),
    ("> **Always** run the tests.", "Never run tests."),
    ("```\nAlways run the tests.\n```", "Never run tests."),
    ("Always run `unclosed tests.", "Never run unclosed tests."),
])
def test_different_or_quoted_actions_do_not_conflict(tmp_path, first, second):
    assert conflicts(tmp_path, f"# Rules\n\n{first}\n", f"# Rules\n\n{second}\n") == []


def locations(findings):
    return [tuple(int(part.rsplit(":", 1)[1]) for part in f.location.split(" vs ")) for f in findings]


def test_one_disagreement_is_reported_once(tmp_path):
    first = "Always run the tests.\n\n**Always** run `tests`.\n\nAlways run a test.\n"
    assert locations(conflicts(tmp_path, first, "Never run tests.\n")) == [(1, 1)]


def test_an_exact_match_keeps_the_location_existing_baselines_record(tmp_path):
    first = "Always run tests.\n\nAlways run the tests.\n"
    second = "**Never** run tests.\n\nNever run the tests.\n"
    assert locations(conflicts(tmp_path, first, second)) == [(3, 3)]


def test_repeated_directives_still_compare_exact_wording(tmp_path):
    texts = {"a.md": "Always run the tests.\n", "b.md": "**Always** run the tests.\n", "c.md": "Always run tests.\n"}
    for name, text in texts.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    results = {name: scan_file(tmp_path / name) for name in texts}
    assert detect_cross_file_conflicts(results, conflicts=False, repetitions=True) == ([], [])


def test_an_ambiguous_wrap_does_not_repeat_an_exact_conflict(tmp_path):
    first = "Always check the notes and\nalways run tests.\n\nAlways run tests.\n"
    text = "Never check the notes and\nalways run tests.\n\nNever run tests.\n"
    found = locations(conflicts(tmp_path, first, text))
    assert len(found) == len(set(found)) == 2


def test_two_commands_that_differ_only_in_code_are_both_reported(tmp_path):
    first = "**Always** run `test`.\n\n**Always** run `tests`.\n"
    assert locations(conflicts(tmp_path, first, "Never run `test`.\n\nNever run `tests`.\n")) == [(1, 1), (3, 3)]


def test_private_use_characters_in_a_file_are_plain_text(tmp_path):
    text = "Always use \ue0000\ue001 and `code`.\n\nAlways use \ue0000\ue001.\n"
    assert conflicts(tmp_path, text, "Never run tests.\n") == []
