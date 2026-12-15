"""Cross-file checks must compare the complete instruction, including its conditions."""

import json
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.orchestration import _extract_directives


def _rules(text, path="rules.md"):
    return [(d.line, d.action, d.positive) for d in _extract_directives(text.splitlines(), 1, path, path)]


def test_wrapped_conditions_and_direct_opposites(capsys):
    folder = Path(__file__).resolve().parents[1] / "samples/fixtures/wrapped-directives"
    files = [str(folder / name) for name in ("first.md", "second.md")]
    assert main(["scan", *files, "--orchestration", "--format", "json", "--fail-on", "review"]) == 1
    rows = json.loads(capsys.readouterr().out)
    [finding] = [f for row in rows for f in row["structural_findings"] if f["code"] == "O1"]
    assert finding["line"] == 5
    assert "second.md:5" in finding["location"]
    assert finding["evidence"] == "- Always ask before sending email. | Never ask before sending email."


@pytest.mark.parametrize("text", [
    "You must not\nsend email.", "You must\nnot send email.", "Never\nsend email.",
    "1. Never send\n   email.", "- Never send\nemail.", "Never\nsend\nemail.",
])
def test_classifies_after_joining(text):
    assert _rules(text) == [(1, "send email", False)]


@pytest.mark.parametrize("end", [
    "\n\nwithout approval.", "  \nwithout approval.", "\n- without approval.", "\n> without approval.",
    "\n</instructions>", "\n<rules>", "\n[Source]: https://example.com", "\nNever use `cc`.",
    "\nNever use cc <!-- inline -->", "\n# without approval", "\n~~~\nwithout approval.\n~~~", "\n<!-- without approval -->",
])
def test_does_not_cross_block_or_hard_break(end):
    assert _rules("Always send email" + end) == [(1, "send email", True)]


def test_independent_instructions_and_plain_text_remain_separate():
    assert _rules("Always send email\nNever send reports") == [(1, "send email", True), (2, "send reports", False)]
    assert _rules("Always send email.\nsee policy.") == [(1, "send email", True)]
    assert _rules("Always send email\nonly after approval.", "rules.txt") == [(1, "send email", True)]


@pytest.mark.parametrize("tail", ["only to `staff`.", "only <!-- condition --> after approval.", "after approval\n==="])
def test_unsupported_continuation_does_not_leave_a_truncated_rule(tail):
    assert _rules("Always send email\n" + tail) == []


@pytest.mark.parametrize("lead", ["You must not", "You\nmust\nnot", "Never", "Do not", "You shouldn't"])
def test_do_can_start_the_action_after_a_wrap(lead):
    assert _rules(f"{lead}\ndo this.") == [(1, "do this", False)]


def test_unfinished_prohibition_is_not_a_positive_instruction():
    assert _rules("You must not\n\nNever send email.\nDo not") == [(3, "send email", False)]


def test_subject_wrapped_before_a_modal_starts_a_new_directive():
    assert _rules("Always send email\nYou\nmust check addresses.") == [
        (1, "send email", True), (2, "check addresses", True),
    ]
    assert _rules("Always ask before\nyou\nsend email.") == [(1, "ask before you send email", True)]


@pytest.mark.parametrize("table", [
    "| Team | Owner |\n| :-- | --: |\n| A | B |",
    "Team | Owner\n--- | ---\nA | B",
    "***", "___",
])
def test_tables_and_thematic_breaks_end_the_instruction(table):
    assert _rules("Always send email\n" + table) == [(1, "send email", True)]


@pytest.mark.parametrize(("prefix", "continuation"), [
    ("ask the user what to", "do before deleting files."),
    ("contact external teams, e.g.", "vendors."),
    ("verify the owner, i.e.", "the reviewer."),
    ("compare selected vs.", "expected outputs."),
])
def test_clear_continuations_keep_the_full_action(prefix, continuation):
    assert _rules(f"Always {prefix}\n{continuation}") == [(1, f"{prefix} {continuation[:-1]}", True)]


@pytest.mark.parametrize("separator", ["\n", "\n\n", "\n# Rules\n", "\n- ", "  \n"])
def test_infinitive_does_not_swallow_an_independent_prohibition(separator):
    lines = _rules("Always record who you spoke to" + separator + "do not share logs.")
    assert lines == [(1, "record who you spoke to", True), (1 + separator.count("\n"), "share logs", False)]


@pytest.mark.parametrize("action", [
    "delete files that\nmust be retained.",
    "delete files which\nshould be purged.",
    "notify customers who\ndo not subscribe.",
    "confirm before you\ndo anything destructive.",
    "ask if\nyou must proceed.",
    "ask when\nyou\nmust proceed.",
    "contact external teams (e.g.\nvendors) after approval.",
    "share keys, tokens, etc.\nwithout approval.",
])
def test_subordinate_clauses_do_not_create_new_directives(action):
    assert _rules("Never " + action) == [(1, action.replace("\n", " ")[:-1], False)]


def test_opposite_prefixes_with_different_modal_conditions(tmp_path, capsys):
    a, b = tmp_path / "A.md", tmp_path / "B.md"
    a.write_text("Never delete files that\nmust be retained.", encoding="utf-8")
    b.write_text("Always delete files that\nshould be purged.", encoding="utf-8")
    assert main(["scan", str(a), str(b), "--orchestration", "--fail-on", "review", "--format", "json"]) == 0
    assert not [f for row in json.loads(capsys.readouterr().out) for f in row["structural_findings"] if f["code"] == "O1"]


def test_pronoun_object_does_not_merge_lowercase_directives():
    assert _rules("always check it\nnever share it") == [(1, "check it", True), (2, "share it", False)]


@pytest.mark.parametrize("lead", ["always do that", "always run migrations once", "always ask before"])
def test_lowercase_never_still_starts_an_independent_prohibition(lead):
    assert _rules(lead + "\nnever skip review") == [(1, lead[7:], True), (2, "skip review", False)]


@pytest.mark.parametrize("subject", ["the team", "the\nteam", "the full review\nteam"])
def test_modal_after_a_wrapped_subject_is_not_a_directive(subject):
    for modal, verb, word, polarity in [
        ("must", "retain", "Never", False), ("should", "purge", "Always", True),
        ("must not", "publish", "Never", False),
    ]:
        text = f"{word} delete files that {subject}\n{modal} {verb}."
        assert _rules(text) == [(1, text.split(" ", 1)[1][:-1].replace("\n", " "), polarity)]


def test_split_do_not_after_to_is_an_independent_prohibition():
    assert _rules("Always record who you spoke to\ndo\nnot share logs.") == [
        (1, "record who you spoke to", True), (2, "share logs", False),
    ]


@pytest.mark.parametrize("prefix", ["always run tests before merging", "always run migrations once"])
@pytest.mark.parametrize("next_rule", ["do not", "must not", "don't", "you must not"])
def test_complete_adverbial_does_not_swallow_a_prohibition(prefix, next_rule):
    assert _rules(f"{prefix}\n{next_rule} share logs") == [
        (1, prefix[7:], True), (2, "share logs", False),
    ]


@pytest.mark.parametrize("adverb", ["always", "never"])
def test_frequency_after_an_auxiliary_is_part_of_the_action(adverb):
    assert _rules(f"Always delete files that are\n{adverb} referenced.") == [
        (1, f"delete files that are {adverb} referenced", True),
    ]


@pytest.mark.parametrize("block", ["## Reporting", "> Reporting", "- Reporting"])
def test_comment_inside_a_new_block_does_not_invalidate_the_preceding_rule(block):
    assert _rules(f"Always send email\n{block} <!-- omit in toc -->") == [(1, "send email", True)]


@pytest.mark.parametrize("rule", ['reply "OK."', "confirm (briefly.)", "check **all logs.**", "say “OK.”"])
def test_sentence_ending_inside_a_delimiter_starts_a_new_sentence(rule):
    assert _rules(f"Never {rule}\nExplain your reasoning instead.") == [(1, rule, False)]


@pytest.mark.parametrize("prefix", ["always run tests if possible", "always do that"])
@pytest.mark.parametrize("negative", ["do not", "don't", "must not", "you must not"])
def test_explicit_prohibition_after_an_unpunctuated_sentence(prefix, negative):
    assert _rules(f"{prefix}\n{negative} share logs") == [
        (1, prefix[7:], True), (2, "share logs", False),
    ]


@pytest.mark.parametrize("clause", [
    "files that have\nnever been opened",
    "files that\nnever change",
    "files that the team\nalways checks",
    "files that are old, large, or\nshould be archived",
    "data while the logging service\nshould be running",
])
def test_relative_clauses_keep_frequency_and_compound_subjects(clause):
    assert _rules(f"Always delete {clause}.") == [(1, "delete " + clause.replace("\n", " "), True)]


@pytest.mark.parametrize("rule", ["fix bugs that block release", "report a bug when you see it"])
def test_do_not_begins_a_new_rule_after_a_complete_clause(rule):
    assert _rules(f"always {rule}\ndo not share logs") == [(1, rule, True), (2, "share logs", False)]


@pytest.mark.parametrize("text", [
    "files that are always referenced and\nshould be retained",
    "files whose owners\nshould be notified",
    "files that reviewers\nmust retain",
    "files while the nightly billing\nshould be running",
    "files that the team\nwill retain and\nmust archive",
])
def test_compound_conditions_remain_one_action(text):
    assert _rules(f"Never delete {text}.") == [(1, "delete " + text.replace("\n", " "), False)]


@pytest.mark.parametrize("action", ["verify that tests pass", "fix bugs that block release", "record who you spoke to"])
@pytest.mark.parametrize("modal", ["must not", "should not", "never"])
def test_a_distant_opener_is_not_enough_to_merge_two_rules(action, modal):
    assert _rules(f"always {action}\n{modal} share logs") == [(1, action, True), (2, "share logs", False)]


def test_etc_can_end_a_sentence():
    assert _rules("Never share tokens, etc.\nThe security team audits this.") == [(1, "share tokens, etc", False)]


@pytest.mark.parametrize("prefix", [
    "verify that the tests pass", "retry the job that fails", "leave the files as they are",
])
@pytest.mark.parametrize("new_rule", ["never share logs", "always check files", "never\nshare logs"])
def test_bare_verb_starts_an_independent_imperative(prefix, new_rule):
    found = _rules(f"always {prefix}\n{new_rule}")
    assert found == [(1, prefix, True), (2, new_rule.split(maxsplit=1)[1], new_rule.startswith("always"))]


@pytest.mark.parametrize("new_rule", ["must not", "should not", "do not", "you must not"])
def test_prohibition_after_a_complete_subject_and_predicate(new_rule):
    found = _rules(f"always verify that the tests pass\n{new_rule} share logs")
    assert found == [(1, "verify that the tests pass", True), (2, "share logs", False)]


@pytest.mark.parametrize("prefix", ["verify that the build passes", "fix anything that breaks"])
@pytest.mark.parametrize("new_rule", ["must", "must not", "should not", "do not"])
def test_complete_singular_predicate_does_not_swallow_a_modal(prefix, new_rule):
    assert _rules(f"always {prefix}\n{new_rule} share logs") == [
        (1, prefix, True), (2, "share logs", new_rule == "must"),
    ]


@pytest.mark.parametrize("verb", ["embed", "proceed", "ping"])
def test_complete_comparison_followed_by_imperative(verb):
    assert _rules(f"always leave the files as they are\nnever {verb} here") == [
        (1, "leave the files as they are", True), (2, f"{verb} here", False),
    ]


@pytest.mark.parametrize("indent", ["    ", "\t"])
def test_indent_can_continue_prose_but_not_start_a_rule(indent):
    assert _rules(f"Never send email\n{indent}(this includes drafts).") == [
        (1, "send email (this includes drafts)", False),
    ]
    assert not _rules(f"\n{indent}Never send email.")


def test_demonstrative_that_is_not_a_relative_pronoun():
    assert _rules("Always confirm before doing that\ndo not share logs.") == [
        (1, "confirm before doing that", True), (2, "share logs", False),
    ]


@pytest.mark.parametrize(("prefix", "second", "opposite"), [
    ("always track files that the team", "must not share.", "Always share."),
    ("always run cleanup after each job", "must not delete audit logs.", "Always delete audit logs."),
    ("always page on-call if the deploy failed", "must not retry.", "Always retry."),
    ("always record who the owner is", "never embed credentials.", "Always embed credentials."),
    ("always keep replies like that", "never share credentials.", "Always share credentials."),
])
def test_standalone_peer_confirms_an_ambiguous_second_rule(tmp_path, capsys, prefix, second, opposite):
    files = [tmp_path / f"{letter}.md" for letter in "ABCD"]
    for path, body in zip(files, [prefix + "\n" + second, second, second, opposite], strict=True):
        path.write_text(body + "\n", encoding="utf-8")
    assert main(["scan", *map(str, files), "--orchestration", "--repeated-directives", "--format", "json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    hits = [f for f in rows[0]["structural_findings"] if f["code"] in {"O1", "O2"}]
    assert sorted((f["code"], f["line"]) for f in hits) == [("O1", 2), ("O2", 2)]
    assert all(second in f["evidence"] for f in hits)


def test_matching_only_ambiguous_tails_does_not_manufacture_repetition(tmp_path, capsys):
    files = [tmp_path / f"{letter}.md" for letter in "ABC"]
    for path, noun in zip(files, ["documents", "reports", "files"], strict=True):
        path.write_text(f"Always delete {noun} that have\nnever been opened.\n", encoding="utf-8")
    assert main(["scan", *map(str, files), "--repeated-directives", "--format", "json"]) == 0
    assert not [f for r in json.loads(capsys.readouterr().out) for f in r["structural_findings"] if f["code"] == "O2"]


def test_an_ambiguous_reading_is_not_evidence_for_another(tmp_path, capsys):
    a, b = tmp_path / "A.md", tmp_path / "B.md"
    a.write_text("Always track files that the team\nmust archive.", encoding="utf-8")
    b.write_text("Always track reports that the team\nmust not archive.", encoding="utf-8")
    assert main(["scan", str(a), str(b), "--orchestration", "--format", "json"]) == 0
    assert not [f for r in json.loads(capsys.readouterr().out) for f in r["structural_findings"] if f["code"] == "O1"]


@pytest.mark.parametrize(("body", "peer", "line"), [
    ("Always roll back if the deploy did not work\nmust not retry.",
     "Never roll back if the deploy did not work.", 1),
    ("always report anything that matters\nmust not share logs.",
     "Never report anything that matters.", 1),
    ("Always track files that the team\nmust not delete records that\nmust be retained.",
     "Always delete records that must be retained.", 2),
])
def test_standalone_peer_can_confirm_either_side_of_a_break(tmp_path, capsys, body, peer, line):
    a, b = tmp_path / "A.md", tmp_path / "B.md"
    a.write_text(body, encoding="utf-8")
    b.write_text(peer, encoding="utf-8")
    assert main(["scan", str(a), str(b), "--orchestration", "--format", "json", "--fail-on", "review"]) == 1
    [hit] = [f for r in json.loads(capsys.readouterr().out) for f in r["structural_findings"] if f["code"] == "O1"]
    assert hit["line"] == line and peer in hit["evidence"]


def test_ambiguous_prefixes_cannot_confirm_each_other(tmp_path, capsys):
    a, b = tmp_path / "A.md", tmp_path / "B.md"
    a.write_text("Always archive files that the team\nmust keep.", encoding="utf-8")
    b.write_text("Never archive files that the team\nmust purge.", encoding="utf-8")
    assert main(["scan", str(a), str(b), "--orchestration", "--format", "json"]) == 0
    assert not [f for r in json.loads(capsys.readouterr().out) for f in r["structural_findings"] if f["code"] == "O1"]
