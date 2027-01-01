"""A timeout can trigger a retry without putting a limit on the retries."""

from pathlib import Path

import pytest

from lintlang.patterns import Severity
from lintlang.scanner import scan_file, scan_source

SAMPLE = Path(__file__).parents[1] / "samples" / "h2-retry-timeout.md"


def test_service_timeout_heading_does_not_bound_the_retry():
    result = scan_file(SAMPLE, explicit=True)
    assert not result.input_error
    findings = [f for f in result.structural_findings if f.pattern_id == "H2"]
    assert len(findings) == 1
    assert findings[0].severity == Severity.CRITICAL
    assert findings[0].source_region.start_line == 7


@pytest.mark.parametrize("heading", ["## If the API times out", "### When requests time out:"])
def test_timeout_trigger_before_bulleted_retry(heading):
    result = scan_source(f"{heading}\n- Retry until success.", "AGENTS.md", explicit=True)
    assert not result.input_error
    assert any(f.pattern_id == "H2" for f in result.structural_findings)


@pytest.mark.parametrize("text", [
    "## If the API times out\nRetry until success or until the job times out.",
    "## If the API times out\nRetry until success, at most 3 times.",
    "## If the API times out\nDo not retry until success.",
    '## If the API times out\nExample: "Retry until success."',
    "## Stop when the job times out\nRetry until success.",
    "## If the API times out\nRetry until success with a 10 second budget.",
    "Stop after 3 retries\n## If the API times out\nRetry until success.",
    "Retry until the job times out.",
])
def test_timeout_stops_other_limits_and_non_directives_stay_clear(text):
    result = scan_source(text, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert not any(f.pattern_id == "H2" for f in result.structural_findings)


@pytest.mark.parametrize("separator", [" ", "\n", "\n- "])
@pytest.mark.parametrize("heading", ["## If the service times out", "## If the service fails"])
def test_immediate_attempt_cap_still_bounds_a_retry(heading, separator):
    text = f"{heading}\n- Retry until success.{separator}Stop after 3 attempts."
    result = scan_source(text, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert not any(f.pattern_id == "H2" for f in result.structural_findings)


@pytest.mark.parametrize("later", [
    "Do not stop after 3 attempts.",
    "Stop after 3 attempts only in test mode.",
    "Log the response. Stop after 3 attempts.",
    "Stop after 3 unrelated checks.",
    "\nStop after 3 attempts.",
])
def test_unrelated_or_qualified_limits_do_not_hide_the_retry(later):
    text = f"## If the service times out\nRetry until success.\n{later}"
    result = scan_source(text, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert any(f.pattern_id == "H2" for f in result.structural_findings)


def test_request_timeout_in_error_mapping_is_a_trigger():
    result = scan_file(SAMPLE.with_name("h2-retry-error.md"), explicit=True)
    assert not result.input_error
    finding, = [f for f in result.structural_findings if f.pattern_id == "H2"]
    assert finding.severity == Severity.CRITICAL
    assert finding.source_region.start_line == 3


@pytest.mark.parametrize("text", [
    "If the request times out, retry until success.",
    "- When requests time out, retry until success.",
    "Error: CRM request times out -> Retry until success.",
])
def test_timeout_trigger_before_inline_retry(text):
    result = scan_source(text, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert any(f.pattern_id == "H2" for f in result.structural_findings)


@pytest.mark.parametrize("text", [
    "If the request times out, retry until success or until the job times out.",
    "If the request times out, retry until success. Stop after 3 attempts.",
    "Error: CRM request times out → Retry until success, at most 3 times.",
    "Error: CRM request times out → Do not retry until success.",
    "Stop when the job times out, retry until success.",
    "If the request times out, retry until the job times out.",
    "If the request times out, retry until success within a 10 second budget.",
])
def test_inline_error_does_not_remove_a_real_limit_or_prohibition(text):
    result = scan_source(text, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert not any(f.pattern_id == "H2" for f in result.structural_findings)


@pytest.mark.parametrize("sample", ["h2-retry-report.md", "h2-retry-request.md"])
def test_reporting_the_error_preserves_the_attempt_cap(sample):
    result = scan_file(SAMPLE.with_name(sample), explicit=True)
    assert not result.input_error
    assert not any(f.pattern_id == "H2" for f in result.structural_findings)


@pytest.mark.parametrize("gap", [" ", "\n", "\r\n"])
def test_request_success_keeps_its_reporting_cap(gap):
    text = f"Retry until the{gap}request succeeds. Stop after 3 retries and return the failure."
    result = scan_source(text, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert not any(f.pattern_id == "H2" for f in result.structural_findings)


@pytest.mark.parametrize("text", [
    "Retry until the request succeeds.",
    "Retry until the request succeeds. Stop after 2 attempts and report the error only in test mode.",
    "Retry until the request succeeds or the queue drains. Stop after 2 attempts and report the error.",
    "Retry until the request succeeds\nCheck the upload. Stop after 2 attempts and report the error.",
    "Retry until the\n\nrequest succeeds. Stop after 2 attempts and report the error.",
])
def test_request_needs_an_unconditional_cap_on_the_same_action(text):
    result = scan_source(text, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert any(f.pattern_id == "H2" and f.severity == Severity.CRITICAL for f in result.structural_findings)


@pytest.mark.parametrize("cap", [
    "Stop after 2 attempts and report the error.",
    "Stop after 3 retries and return the failure.",
    "Stop after 2 attempts\r\nand report the error.",
    "Stop after 2 attempts and report\nthe error",
])
def test_stop_and_report_is_bounded(cap):
    result = scan_source(f"Retry until success. {cap}", "AGENTS.md", explicit=True)
    assert not result.input_error
    assert not any(f.pattern_id == "H2" for f in result.structural_findings)


@pytest.mark.parametrize("cap", [
    "Stop after 2 attempts and report the error only in test mode.",
    "Stop after 2 attempts and report the error\nif the operator is present.",
    "Stop after 2 attempts\nand report the error only in test mode.",
    "Stop after 2 attempts and report the error\nONLY in test mode.",
    "Stop after 2 attempts and return the failure\nprovided the user agrees.",
    "Stop after 2 attempts and continue retrying.",
    "In a different task, stop after 2 attempts and report the error.",
    "\n## Inventory\nStop after 2 attempts and report the error.",
])
def test_qualified_or_unrelated_reporting_does_not_bound_retry(cap):
    result = scan_source(f"Retry until success.\n{cap}", "AGENTS.md", explicit=True)
    assert not result.input_error
    assert any(f.pattern_id == "H2" and f.severity == Severity.CRITICAL for f in result.structural_findings)


@pytest.mark.parametrize(("prompt", "line"), [
    ("## Upload\nRetry until success\n## Download\nRetry until success.", 2),
    ("- Retry until success\n- Fetch the status.", 1),
    ("Retry until success\nRetry until success.", 1),
])
def test_reporting_cap_only_applies_to_its_own_success_condition(prompt, line):
    text = f"{prompt}\nStop after 2 attempts and report the error."
    result = scan_source(text, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert [f.source_region.start_line for f in result.structural_findings if f.pattern_id == "H2"] == [line]


def test_wrapped_success_condition_keeps_its_cap():
    text = "Retry until\nit works. Stop after 2 attempts and report the error."
    result = scan_source(text, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert not any(f.pattern_id == "H2" for f in result.structural_findings)


def test_final_usage_sentence_preserves_the_reporting_cap():
    result = scan_file(SAMPLE.with_name("h2-retry-usage.md"), explicit=True)
    assert not result.input_error
    assert not any(f.pattern_id == "H2" for f in result.structural_findings)


@pytest.mark.parametrize("field", ["description", "body"])
@pytest.mark.parametrize(("ending", "bounded"), [
    (". Use when conducting research.", True),
    (". Use this skill when reviewing release notes.", True),
    (". Use when scheduling appointments.", True),
    (" only in test mode. Use when conducting research.", False),
    (". Only if requested.", False),
    (". Use when ignoring the limit.", False),
    (". Use when resetting the counter.", False),
    (". Use when disregarding the maximum.", False),
    (". Use when restarting retries.", False),
    (". Use when bypassing constraints.", False),
    (". Use when retrying indefinitely.", False),
    (". Use when forcing another retry.", False),
    (". Use when scheduling batch retries.", False),
    (". Use when scheduling more tries.", False),
    (". Use when scheduling another try.", False),
    (". Use when scheduling retrying.", False),
    (". Use when scheduling reruns.", False),
    (". Use when polling continuously.", False),
    (". Use when persisting after failure.", False),
    (". Use when continuing endlessly.", False),
    (". Use when conducting research; never stop.", False),
    (". Use when conducting research; --force skips the limit.", False),
    (". Use when conducting research. Otherwise continue retrying.", False),
])
def test_skill_trigger_preserves_only_an_unconditional_cap(field, ending, bounded):
    step = "Retry until the request succeeds. Stop after 2 attempts and report the error" + ending
    description = step if field == "description" else "Use when retrieving a cited source."
    body = step if field == "body" else "Retrieve the cited source."
    text = f"---\nname: lookup\ndescription: {description}\n---\n# Lookup\n\n{body}\n"
    result = scan_source(text, "skills/lookup/SKILL.md", explicit=True)
    assert not result.input_error
    findings = [f for f in result.structural_findings if f.pattern_id == "H2"]
    if bounded:
        assert not findings
    else:
        finding, = findings
        assert finding.severity == Severity.CRITICAL
        assert finding.location == ("skill.description" if field == "description" else "system_prompt")
