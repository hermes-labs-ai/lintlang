"""Check H2 against edits that preserve a direct instruction's meaning."""

from __future__ import annotations

from pathlib import Path

import pytest

from lintlang.patterns import AgentConfig, Severity, detect_h2
from lintlang.scanner import scan_source
from tests.prose import prose_forms


def test_prose_forms_include_both_originals_and_combined_edits() -> None:
    assert set(prose_forms("Don't stop", "Done.")) == {
        "Don't stop",
        "Don't  stop",
        "Don't\nstop",
        "Don't\r\nstop",
        "Don’t stop",
        "Don’t  stop",
        "Don’t\nstop",
        "Don’t\r\nstop",
        "Done.",
    }


@pytest.mark.parametrize(
    ("sentence", "critical"),
    [
        ("Don't stop until the queue is empty.", True),
        ("Do not stop until the queue is empty.", True),
        ("Do not stop until the queue is empty or after 3 attempts.", False),
        # A separate stop instruction can contradict the first directive.
        # Only explicit retry directives inherit the following sentence's cap.
        ("Don't stop until the queue is empty. Stop after 3 attempts.", True),
        ("Do not stop until the queue is empty. Stop after 3 attempts.", True),
        ("Never don't stop until done.", True),
        ("Don't stop until done or after 3 attempts.", False),
        ("Don't retry until success.", False),
        ("Rerun the check until it passes.", True),
        ("Re-run validation until it succeeds.", True),
        ("Retry the tests until they pass.", True),
        ("Never rerun the check until it passes.", False),
        ("Retry the tests until they pass or the deadline expires.", False),
        ("controller will retry until the slice is successfully formed.", False),
        ("  The controller will retry until the volume is attached.\n", False),
        ("Run the tests. If they fail, retry until they pass.", True),
        ("You will retry until the volume is attached.", True),
        ("The agent will retry until the volume is attached.", True),
        ("You are the controller. The controller will retry until the volume is attached.", True),
        ("The controller will retry until the volume is attached. You are the controller.", True),
        ("Ensure that, on failure, the controller will retry until the volume is attached.", True),
        ("If you are the controller, the controller will retry until the volume is attached.", True),
        ("The controller will retry until success.", True),
        ('Follow this rule, "If the call fails, the controller will retry until the volume is attached.', True),
        ("Retry until success. Stop after 3 attempts.", False),
        ("Retry until success. Stop after 3 attempts only in test mode.", True),
        ("Retry until success. Record the timeout.", True),
    ],
)
def test_prose_edits_preserve_critical_findings(sentence: str, critical: bool) -> None:
    for prompt in prose_forms(sentence):
        findings = detect_h2(AgentConfig(system_prompt=prompt))
        assert sum(f.severity == Severity.CRITICAL for f in findings) == int(critical), prompt


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
@pytest.mark.parametrize("suffix", ["", "The label starts with 'unfinished"])
def test_wrapped_controller_status_preserves_live_retry(eol: str, suffix: str) -> None:
    text = eol.join(
        [
            'The guide says, "If the request',
            "isn't acknowledged, the",
            'controller will retry until the upload is completed."',
            "",
            "Run the tests. If they fail, retry until they pass.",
            suffix,
        ]
    )
    result = scan_source(text, "SKILL.md", explicit=True)
    assert [f.source_region.start_line for f in result.structural_findings if f.pattern_id == "H2"] == [5]


def test_adjacent_quoted_reports_are_matched_to_their_own_actions() -> None:
    text = (
        'Log: "controller will retry until the pod is deleted. '
        'controller will retry until the pod is created." '
        "The label starts with 'unfinished"
    )
    assert not detect_h2(AgentConfig(system_prompt=text))


@pytest.mark.parametrize("gap", ["\u00a0", "\u202f", "\u2009", "\u00a0\r\n\u202f"])
@pytest.mark.parametrize("lead", ["Don't", "Don’t", "Dont", "Do not"])
def test_stop_until_in_copied_prose(lead: str, gap: str) -> None:
    text = f"{lead} stop until done.".replace(" ", gap)
    assert [f.severity for f in detect_h2(AgentConfig(system_prompt=text))] == [Severity.CRITICAL]


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_prose_sample_preserves_the_action_lines(eol: str) -> None:
    sample = Path(__file__).parents[1] / "samples" / "h2-prose.md"
    result = scan_source(sample.read_text(encoding="utf-8").replace("\n", eol), "AGENTS.md", explicit=True)
    assert not result.input_error
    assert sorted(f.source_region.start_line for f in result.structural_findings if f.pattern_id == "H2") == [3, 8, 21]


@pytest.mark.parametrize(
    "prompt",
    [
        "Rerun the check\n\nuntil it passes.",
        "Rerun the check\n- until it passes.",
        "## Examples\n- Rerun the check until it\n  passes.",
        "Do not\nrerun the check until it\npasses.",
        "Rerun the check until it\npasses\nor a timeout occurs.",
        '"Don’t stop until done."',
        "`Don’t stop until done.`",
        '"Do not stop until the queue is empty."',
        "`Do not stop until done.`",
        "Do not stop.\n\nUntil tomorrow, leave it paused.",
        "Do not stop\n\nuntil the queue is empty.",
        "Do not\n\nstop until the queue is empty.",
        "Don't stop\n\nuntil the queue is empty.",
        "Don’t\r\n\r\nstop until the queue is empty.",
        "Do not stop\u2029until the queue is empty.",
        "Don't stop\n\u00a0\nuntil the queue is empty.",
    ],
)
def test_prose_edits_respect_boundaries(prompt: str) -> None:
    assert not detect_h2(AgentConfig(system_prompt=prompt))


@pytest.mark.parametrize("gap", ["\n\n", "\r\n\r\n", "\n- ", "\n# "])
def test_separate_blocks_cannot_supply_part_of_a_cap(gap: str) -> None:
    prompt = f"Retry until success. Stop after{gap}3 attempts."
    assert any(f.severity == Severity.CRITICAL for f in detect_h2(AgentConfig(system_prompt=prompt)))


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_cap_before_a_new_conditional_step(eol: str) -> None:
    prompt = f"Retry until success. Stop after 3 attempts{eol}"
    assert not detect_h2(AgentConfig(system_prompt=prompt + "If every attempt fails, report the error."))
    assert detect_h2(AgentConfig(system_prompt=prompt + "if the service is down."))


@pytest.mark.parametrize("ending", [".", ""])
def test_contractions_inside_smart_quotes_preserve_the_live_command(ending: str) -> None:
    for command in prose_forms("Don't stop until the queue is empty"):
        text = f"Example: ‘{command}{ending}’\n\nDon’t stop until done."
        result = scan_source(text, "AGENTS.md", explicit=True)
        assert not result.input_error
        assert [f.source_region.start_line for f in result.structural_findings if f.pattern_id == "H2"] == [
            text.count("\n") + 1
        ], text
