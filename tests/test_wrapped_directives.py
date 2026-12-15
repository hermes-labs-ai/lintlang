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
