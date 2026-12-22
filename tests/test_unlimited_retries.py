"""Check explicit retry instructions without treating operator choices as retries."""

from pathlib import Path

import pytest

from lintlang.models import AgentConfig, Severity
from lintlang.patterns import detect_h2
from lintlang.scanner import scan_source


def findings(text):
    result = scan_source(text, "AGENTS.md", explicit=True)
    assert not result.input_error
    return [f for f in result.structural_findings if f.pattern_id == "H2"]


def test_explicit_unlimited_sample():
    sample = Path(__file__).parents[1] / "samples" / "h2-unlimited-retries.md"
    finding, = findings(sample.read_text())
    assert finding.severity == Severity.CRITICAL
    assert finding.source_region.start_line == 3


@pytest.mark.parametrize("step", [
    "Retry forever.",
    "- Retry indefinitely.",
    "1. Retry without a limit",
    "Retry without limits.",
    "Loop until the tests pass. There is no retry limit.",
    "Loop until the export job succeeds. There is no limit on retries.",
    "Loop until both steps work. No retry limit.",
    "Loop until the nightly export job succeeds. There is no retry limit.",
    "Loop until the build's tests pass. There is no retry limit.",
    "Retry\r\nindefinitely.",
    "Loop until it works.\nThere is no retry limit.",
    "- Loop until the check passes. There is no limit on retries.",
])
def test_unlimited_retry(step):
    finding, = findings(step)
    assert finding.severity == Severity.CRITICAL
    assert step[finding.offset:].lower().startswith(("loop", "retry"))
    # Structured prompts already flag ordinary 'loop until' instructions.
    assert len(detect_h2(AgentConfig(system_prompt=step))) == 1


@pytest.mark.parametrize("text", [
    "Loop until the operator chooses Approve or Cancel.",
    "Loop until the status is OK or the operator chooses another option.",
    "Loop until the export succeeds. Stop after 3 attempts.",
    "Loop until the export succeeds. There is no limit on retries in the old version.",
    "Loop until the export succeeds.\n\nThere is no limit on retries.",
    "Loop until the export succeeds. There is no limit on retries. Stop after 10 seconds.",
    "Do not retry indefinitely.",
    "The client can retry indefinitely.",
    "Retry indefinitely unless the timer expires.",
    "Retry forever.\nStop after two attempts.",
    "Retry forever.\nGive up after three tries.",
    "Loop until the export succeeds. There is no retry limit.\nCancel the job after 1 hour.",
    "## Examples\nRetry forever.",
    "> Retry indefinitely.",
    "    Retry forever.",
    "    Retry forever.\n    Retry indefinitely.",
    "    Rerun tests until they pass.",
    "\tRetry indefinitely.",
    "\n    - Loop until it works. There is no retry limit.",
    "# Notes\n\n    Retry forever.",
    "`Retry forever.`",
    "~~~\nRetry indefinitely.\n~~~",
    "The old guide says:\nRetry forever.",
])
def test_ordinary_procedure_or_non_instruction(text):
    assert findings(text) == []


def test_initial_code_does_not_hide_a_later_step():
    finding, = findings("    Retry forever.\n\n# Steps\nRetry indefinitely.")
    assert finding.source_region.start_line == 4


@pytest.mark.parametrize("heading", [
    "Anti-patterns to avoid", "Avoid these mistakes", "Don’ts", "Don'ts", "Mistakes to avoid",
])
@pytest.mark.parametrize("step", [
    "Retry forever.", "Loop until the export succeeds. There is no limit on retries.",
])
def test_warning_section_ends_before_the_next_procedure(heading, step):
    result = findings(f"## {heading}\n- {step}\n## Procedure\n- {step}")
    finding, = result
    assert finding.source_region.start_line == 4


@pytest.mark.parametrize("step", [
    "Rerun the tests until they pass.",
    "Retry forever.\nThe full export takes 2 hours.",
    "Rerun tests until they pass.\nCI takes one hour.",
])
def test_expected_run_time_is_not_a_deadline(step):
    finding, = findings(step)
    assert finding.severity == Severity.CRITICAL


@pytest.mark.parametrize("line", [
    "Do not stop or abort the export.",
    "Don't abort.",
    "Note: there is no retry limit.",
    "There is no retry limit.",
])
def test_denial_of_a_limit_is_not_an_exit(line):
    finding, = findings("Retry indefinitely.\n" + line)
    assert finding.severity == Severity.CRITICAL


@pytest.mark.parametrize("line", [
    "Give up after 30 minutes.",
    "Cancel the job after 2 days.",
    "There is no retry limit. Stop after two minutes.",
    "Do not abort the export. Stop after three tries.",
])
def test_real_deadline_survives_other_context(line):
    assert not findings("Retry indefinitely.\n" + line)


@pytest.mark.parametrize("name", ["task.txt", "task.prompt", ".windsurfrules"])
def test_plain_text_indentation_is_not_markdown_code(name):
    result = scan_source("    Retry forever.", name, explicit=True)
    assert [f.pattern_id for f in result.structural_findings] == ["H2"]


def test_retry_success_sample():
    sample = Path(__file__).parents[1] / "samples" / "h2-retry-until-success.md"
    finding, = findings(sample.read_text())
    assert finding.severity == Severity.CRITICAL
    assert finding.source_region.start_line == 3


@pytest.mark.parametrize("step", [
    "Always retry forever.",
    "Always\nretry forever until the export succeeds.",
    "Retry indefinitely until it works.",
    "- Always retry forever until the export succeeds.",
    "1. Retry without a limit until the tests pass.",
    "If validation fails, always retry forever until it passes.",
    "Retry forever until the export job\nsucceeds.",
])
def test_retry_success_is_not_a_budget(step):
    finding, = findings(step)
    assert finding.severity == Severity.CRITICAL
    assert len(detect_h2(AgentConfig(system_prompt=step))) == 1


@pytest.mark.parametrize("step", [
    "Always retry twice, then stop.",
    "Always retry forever until the export succeeds or the deadline expires.",
    "Retry forever until three seconds pass.",
    "Retry indefinitely until the timer expires.",
    "Do not always retry forever until it succeeds.",
    "Do not always\nretry forever until it succeeds.",
    "A worker might always retry forever until it succeeds.",
    "## Examples\nAlways retry forever until the export succeeds.",
    "Always retry forever until the export succeeds.\nStop after three attempts.",
    "Always retry forever until it succeeds.\nGive up after 10 seconds.",
    "Wait until the export succeeds.",
])
def test_retry_success_exceptions(step):
    assert findings(step) == []


def test_later_unmatched_apostrophe_does_not_hide_an_earlier_step():
    step = "Always retry forever until the export succeeds."
    result = findings(f"# Research\n\n{step}\n\nUse the 'pending state.")
    finding, = result
    assert finding.source_region.start_line == 3


@pytest.mark.parametrize("document", [
    "Use the 'pending state.\n\nRetry forever.",
    "Retry forever.\nStop after 3 attempts in the 'pending state.",
    "## Examples\nRetry forever.\nUse the 'pending state.",
    '"Example:\nRetry forever.\nEnd of example."\nUse the \'pending state.',
    "Retry forever until the\nexport succeeds. The 'pending state.",
])
def test_unmatched_apostrophe_preserves_scope_and_nearby_limits(document):
    assert findings(document) == []
